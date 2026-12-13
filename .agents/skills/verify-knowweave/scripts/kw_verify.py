"""KnowWeave isolated live-verification harness (Playwright + HTTP + Vault checks).

Runs KnowWeave on an ephemeral high port (>=18765, never 8765 or 8767) with disposable
KW_DATA and KW_VAULT directories under system TEMP, isolates credentials away from
Windows Credential Manager, drives the real web UI with Playwright Chromium, captures
proof artifacts in `.scratch/verify-knowweave/<run-id>/`, and tears down only the PID
tree and temp runtime directory it created.
"""
from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import os
import pathlib
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any

import httpx

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
BACKEND_DIR = REPO_ROOT / "backend"
PYTHON_EXE = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
DEFAULT_ARTIFACTS_ROOT = REPO_ROOT / ".scratch" / "verify-knowweave"
FORBIDDEN_PORTS = {8765, 8767}
MIN_PORT = 18765
MAX_PORT = 28765
EXPECTED_ROUTERS = [
    "system",
    "notes",
    "kb",
    "graph",
    "learn",
    "memory",
    "chat",
    "harness",
    "sync",
    "media",
    "store",
]
VIEWPORTS = {
    "desktop": (1440, 900),
    "mobile": (390, 844),
}


def _runtime_dir(run_id: str) -> pathlib.Path:
    return pathlib.Path(tempfile.gettempdir()) / f"kw-verify-{run_id}"


def _state_file(run_id: str) -> pathlib.Path:
    return _runtime_dir(run_id) / "instance.json"


def _load_state(run_id: str) -> dict[str, Any]:
    sf = _state_file(run_id)
    if not sf.exists():
        raise SystemExit(
            json.dumps(
                {"ok": False, "error": f"Unknown or already cleaned run_id: {run_id}", "state_file": str(sf)},
                ensure_ascii=False,
            )
        )
    return json.loads(sf.read_text(encoding="utf-8"))


def _is_port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.25)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _pick_free_port(requested: int | None) -> int:
    if requested is not None and requested != 0:
        if requested in FORBIDDEN_PORTS:
            raise ValueError(f"Port {requested} is reserved/live and forbidden for verification.")
        if requested < MIN_PORT:
            raise ValueError(f"Verification port must be >= {MIN_PORT} (got {requested}).")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", requested))
        return requested
    for _ in range(80):
        cand = MIN_PORT + secrets.randbelow(MAX_PORT - MIN_PORT + 1)
        if cand in FORBIDDEN_PORTS:
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", cand))
            return cand
        except OSError:
            continue
    raise RuntimeError("Could not allocate a free ephemeral verification port.")


def _git_head() -> str:
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5,
            check=False,
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def _pid_info(pid: int) -> tuple[bool, str]:
    """Return (alive, process_image_name) without external dependencies."""
    if pid <= 0:
        return False, ""
    if os.name == "nt":
        still_active = False
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if handle:
            try:
                exit_code = ctypes.c_ulong()
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    still_active = exit_code.value == 259
            finally:
                kernel32.CloseHandle(handle)
        if not still_active:
            return False, ""
        r = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
        line = r.stdout.strip().splitlines()[0] if r.stdout.strip() else ""
        if line.startswith('"'):
            img = line.split('"', 2)[1]
            return True, img
        return True, ""
    try:
        os.kill(pid, 0)
        return True, "python"
    except OSError:
        return False, ""


def _kill_pid_tree(pid: int) -> None:
    if pid <= 0:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    else:
        import signal

        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            pass


def _http_client(timeout: float = 10.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, trust_env=False)


def _read_json_arg(raw: str) -> Any:
    if raw == "-":
        data = sys.stdin.buffer.read()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode(sys.stdin.encoding or "gb18030", errors="strict")
        return json.loads(text)
    p = pathlib.Path(raw)
    if p.exists() and p.is_file():
        return json.loads(p.read_text(encoding="utf-8-sig"))
    return json.loads(raw.lstrip("\ufeff"))


def _parse_viewport(spec: str) -> tuple[int, int]:
    key = spec.strip().lower()
    if key in VIEWPORTS:
        return VIEWPORTS[key]
    if "x" in key:
        w_s, h_s = key.split("x", 1)
        return int(w_s), int(h_s)
    raise ValueError(f"Unsupported viewport spec: {spec} (use desktop, mobile, or WxH)")


def cmd_launch(args: argparse.Namespace) -> int:
    run_id = args.run_id or (dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2))
    rt_dir = _runtime_dir(run_id)
    if rt_dir.exists():
        raise SystemExit(
            json.dumps(
                {"ok": False, "error": f"Runtime directory already exists for run_id={run_id}: {rt_dir}"},
                ensure_ascii=False,
            )
        )
    port = _pick_free_port(args.port)
    kw_data = rt_dir / "data"
    kw_vault = rt_dir / "vault"
    kw_data.mkdir(parents=True, exist_ok=True)
    kw_vault.mkdir(parents=True, exist_ok=True)

    artifacts_dir = pathlib.Path(args.artifacts).resolve() if args.artifacts else (DEFAULT_ARTIFACTS_ROOT / run_id)
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    target_root = (
        pathlib.Path(args.worktree).resolve()
        if getattr(args, "worktree", "")
        else pathlib.Path(os.environ.get("KW_WORKTREE_ROOT") or REPO_ROOT).resolve()
    )
    target_backend = target_root / "backend"
    py_exe = str(PYTHON_EXE) if PYTHON_EXE.exists() else sys.executable
    stdout_log = rt_dir / "server.stdout.log"
    stderr_log = rt_dir / "server.stderr.log"

    env = {
        **os.environ,
        "KW_DATA": str(kw_data),
        "KW_VAULT": str(kw_vault),
        "NO_PROXY": "127.0.0.1,localhost",
        "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring",
        "PYTHONUTF8": "1",
    }
    cmd = [
        py_exe,
        "-m",
        "uvicorn",
        "app.main:app",
        "--app-dir",
        str(target_backend),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--no-access-log",
    ]
    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW

    with open(stdout_log, "wb") as f_out, open(stderr_log, "wb") as f_err:
        proc = subprocess.Popen(
            cmd,
            cwd=str(target_root),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=f_out,
            stderr=f_err,
            creationflags=creationflags,
            start_new_session=(os.name != "nt"),
        )

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + float(args.timeout)
    health_data: dict[str, Any] = {}
    ready = False
    last_err = ""

    with _http_client(timeout=3.0) as client:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                last_err = f"uvicorn exited early with code {proc.returncode}"
                break
            try:
                rh = client.get(f"{base_url}/api/health")
                if rh.status_code == 200:
                    hd = rh.json()
                    routers = hd.get("routers") or []
                    missing = [r for r in EXPECTED_ROUTERS if r not in routers]
                    if hd.get("ok") and not missing:
                        rp = client.get(f"{base_url}/api/system/preferences")
                        ri = client.get(f"{base_url}/")
                        if rp.status_code == 200 and ri.status_code == 200 and "KnowWeave" in ri.text:
                            health_data = hd
                            ready = True
                            break
                        last_err = f"prefs={rp.status_code}, index={ri.status_code}"
                    else:
                        last_err = f"health incomplete: missing routers={missing}"
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
            time.sleep(0.25)

    if not ready:
        _kill_pid_tree(proc.pid)
        stderr_tail = stderr_log.read_text(encoding="utf-8", errors="replace")[-2000:] if stderr_log.exists() else ""
        shutil.rmtree(rt_dir, ignore_errors=True)
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": f"Server failed readiness check: {last_err}",
                    "stderr_tail": stderr_tail,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1

    seeded_info: dict[str, Any] | None = None
    if args.seed_demo:
        with _http_client(timeout=30.0) as client:
            rs = client.post(f"{base_url}/api/system/seed-demo")
            if rs.status_code != 200 or not rs.json().get("ok"):
                _kill_pid_tree(proc.pid)
                shutil.rmtree(rt_dir, ignore_errors=True)
                print(
                    json.dumps(
                        {"ok": False, "error": f"seed-demo failed ({rs.status_code}): {rs.text[:400]}"},
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 1
            seeded_info = rs.json()

    state = {
        "run_id": run_id,
        "pid": proc.pid,
        "launcher_pid": os.getpid() if args.foreground else None,
        "foreground": bool(args.foreground),
        "port": port,
        "base_url": base_url,
        "kw_data": str(kw_data),
        "kw_vault": str(kw_vault),
        "runtime_dir": str(rt_dir),
        "artifacts_dir": str(artifacts_dir),
        "server_stdout_log": str(stdout_log),
        "server_stderr_log": str(stderr_log),
        "version": health_data.get("version", ""),
        "routers": health_data.get("routers", []),
        "git_head": _git_head(),
        "seeded_demo": bool(args.seed_demo),
        "seed_result": seeded_info,
        "started_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    _state_file(run_id).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, **state}, ensure_ascii=False, indent=2), flush=True)
    if args.foreground:
        print(f"KW_VERIFY_READY run_id={run_id} base_url={base_url} pid={proc.pid}", flush=True)
        try:
            proc.wait()
        except KeyboardInterrupt:
            _kill_pid_tree(proc.pid)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    st = _load_state(args.run_id)
    errors: list[str] = []
    checks: dict[str, Any] = {}

    port = int(st["port"])
    if port in FORBIDDEN_PORTS or port < MIN_PORT:
        errors.append(f"Unsafe port recorded: {port}")

    alive, img = _pid_info(int(st["pid"]))
    checks["process_alive"] = alive
    checks["process_image"] = img
    if not alive:
        errors.append(f"Recorded PID {st['pid']} is not running.")
    elif img and "python" not in img.lower():
        errors.append(f"Recorded PID {st['pid']} image is {img!r}, expected python.")

    db_file = pathlib.Path(st["kw_data"]) / "kw.sqlite"
    checks["isolated_db_exists"] = db_file.exists()
    if not db_file.exists():
        errors.append(f"Isolated database missing at {db_file}")

    repo_data = (BACKEND_DIR / "data").resolve()
    if pathlib.Path(st["kw_data"]).resolve() == repo_data:
        errors.append("KW_DATA points to repo backend/data (not isolated).")

    base_url = st["base_url"]
    health: dict[str, Any] = {}
    prefs: dict[str, Any] = {}
    counts: dict[str, Any] = {}
    try:
        with _http_client(timeout=5.0) as client:
            rh = client.get(f"{base_url}/api/health")
            if rh.status_code != 200:
                errors.append(f"/api/health returned HTTP {rh.status_code}")
            else:
                health = rh.json()
                missing = [r for r in EXPECTED_ROUTERS if r not in (health.get("routers") or [])]
                if not health.get("ok") or missing:
                    errors.append(f"/api/health incomplete: ok={health.get('ok')} missing={missing}")
                if st.get("version") and health.get("version") != st.get("version"):
                    errors.append(f"Version drift: expected {st.get('version')}, got {health.get('version')}")

            rp = client.get(f"{base_url}/api/system/preferences")
            if rp.status_code != 200:
                errors.append(f"/api/system/preferences returned HTTP {rp.status_code}")
            else:
                prefs = rp.json()

            rn = client.get(f"{base_url}/api/notes/list")
            rg = client.get(f"{base_url}/api/graph")
            rs = client.get(f"{base_url}/api/chat/sessions")
            counts["notes"] = len(rn.json()) if rn.status_code == 200 else None
            counts["concepts"] = len((rg.json() or {}).get("nodes", [])) if rg.status_code == 200 else None
            counts["sessions"] = len(rs.json()) if rs.status_code == 200 else None
    except Exception as exc:
        errors.append(f"HTTP probe failed: {type(exc).__name__}: {exc}")

    out = {
        "ok": len(errors) == 0,
        "run_id": st["run_id"],
        "pid": st["pid"],
        "base_url": base_url,
        "version": health.get("version") or st.get("version"),
        "git_head": st.get("git_head"),
        "kw_data": st["kw_data"],
        "kw_vault": st["kw_vault"],
        "artifacts_dir": st["artifacts_dir"],
        "onboarded": bool((prefs.get("profile") or {}).get("onboarded", False)),
        "language": (prefs.get("appearance") or {}).get("language"),
        "counts": counts,
        "checks": checks,
        "errors": errors,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1


def _resolve_locator(page: Any, step: dict[str, Any]) -> Any:
    root = page.locator(step["within"]) if step.get("within") else page
    if "selector" in step:
        loc = root.locator(step["selector"])
    elif "role" in step:
        kwargs: dict[str, Any] = {}
        if "name" in step:
            kwargs["name"] = step["name"]
        if "exact" in step:
            kwargs["exact"] = bool(step["exact"])
        loc = root.get_by_role(step["role"], **kwargs)
    elif "label" in step:
        loc = root.get_by_label(step["label"], exact=bool(step.get("exact", False)))
    elif "placeholder" in step:
        loc = root.get_by_placeholder(step["placeholder"], exact=bool(step.get("exact", False)))
    elif "text" in step:
        loc = root.get_by_text(step["text"], exact=bool(step.get("exact", False)))
    else:
        loc = root.locator("body")
    if "nth" in step:
        loc = loc.nth(int(step["nth"]))
    return loc


def _launch_browser(pw: Any) -> tuple[Any, str]:
    attempts = [
        ("chrome", {"channel": "chrome"}),
        ("msedge", {"channel": "msedge"}),
        ("bundled", {}),
    ]
    last_exc: Exception | None = None
    for label, kw in attempts:
        try:
            return pw.chromium.launch(headless=True, **kw), label
        except Exception as exc:
            last_exc = exc
    raise RuntimeError(f"Unable to launch Playwright Chromium (chrome/msedge/bundled): {last_exc}")


def cmd_drive(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    st = _load_state(args.run_id)
    base_url = st["base_url"]
    artifacts_dir = pathlib.Path(st["artifacts_dir"])
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    vault_dir = pathlib.Path(st["kw_vault"])

    raw_actions = _read_json_arg(args.actions)
    steps = raw_actions.get("steps") if isinstance(raw_actions, dict) else raw_actions
    if not isinstance(steps, list) or not steps:
        raise ValueError("Actions JSON must be a non-empty list of steps (or object with 'steps' list).")

    vp_w, vp_h = _parse_viewport(args.viewport)
    default_timeout = int(args.timeout_ms)
    prefix = args.evidence_prefix

    console_errors: list[str] = []
    page_errors: list[str] = []
    http_errors: list[dict[str, Any]] = []
    step_logs: list[dict[str, Any]] = []
    saved_artifacts: list[str] = []
    allow_http_current = False

    with sync_playwright() as pw:
        browser, browser_channel = _launch_browser(pw)
        ctx_kwargs: dict[str, Any] = {
            "viewport": {"width": vp_w, "height": vp_h},
            "locale": args.lang,
            "is_mobile": vp_w <= 860,
            "has_touch": vp_w <= 860,
        }
        if args.storage_state and pathlib.Path(args.storage_state).exists():
            ctx_kwargs["storage_state"] = str(args.storage_state)
        context = browser.new_context(**ctx_kwargs)
        context.set_default_timeout(default_timeout)
        page = context.new_page()

        def on_console(msg: Any) -> None:
            if msg.type == "error":
                console_errors.append(msg.text)

        def on_pageerror(err: Any) -> None:
            page_errors.append(str(err))

        def on_response(resp: Any) -> None:
            if resp.status >= 400 and not allow_http_current:
                http_errors.append({"status": resp.status, "url": resp.url})

        page.on("console", on_console)
        page.on("pageerror", on_pageerror)
        page.on("response", on_response)

        ok = True
        failure_detail = ""
        try:
            for idx, step in enumerate(steps, start=1):
                action = str(step.get("action") or "").strip().lower()
                label = step.get("label") or f"step-{idx}:{action}"
                t0 = time.perf_counter()
                allow_http_current = bool(step.get("allow_http_errors", False))
                step_timeout = int(step.get("timeout_ms", default_timeout))
                note = ""

                if action == "goto":
                    rel = str(step.get("path") or "/")
                    url = rel if rel.startswith("http") else f"{base_url}{rel}"
                    page.goto(url, wait_until=step.get("wait_until", "domcontentloaded"), timeout=step_timeout)
                    page.locator("#shell").wait_for(state="visible", timeout=step_timeout)
                    note = url
                elif action == "reload":
                    page.reload(wait_until="domcontentloaded", timeout=step_timeout)
                    page.locator("#shell").wait_for(state="visible", timeout=step_timeout)
                elif action == "click":
                    loc = _resolve_locator(page, step)
                    loc.wait_for(state="visible", timeout=step_timeout)
                    loc.click(force=bool(step.get("force", False)), timeout=step_timeout)
                elif action == "fill":
                    loc = _resolve_locator(page, step)
                    loc.wait_for(state="visible", timeout=step_timeout)
                    loc.fill(str(step.get("value", "")), timeout=step_timeout)
                elif action == "type":
                    loc = _resolve_locator(page, step)
                    loc.wait_for(state="visible", timeout=step_timeout)
                    loc.type(str(step.get("value", "")), delay=int(step.get("delay_ms", 10)), timeout=step_timeout)
                elif action == "press":
                    key = str(step["key"])
                    if any(k in step for k in ("selector", "role", "label", "placeholder")):
                        loc = _resolve_locator(page, step)
                        loc.press(key, timeout=step_timeout)
                    else:
                        page.keyboard.press(key)
                elif action == "check":
                    _resolve_locator(page, step).check(timeout=step_timeout)
                elif action == "uncheck":
                    _resolve_locator(page, step).uncheck(timeout=step_timeout)
                elif action == "wait_visible":
                    _resolve_locator(page, step).wait_for(state="visible", timeout=step_timeout)
                elif action == "wait_hidden":
                    _resolve_locator(page, step).wait_for(state="hidden", timeout=step_timeout)
                elif action == "wait_text":
                    wanted = str(step["text"])
                    scope_step = {k: v for k, v in step.items() if k != "text"}
                    loc = _resolve_locator(page, scope_step) if any(k in scope_step for k in ("selector", "role", "within")) else page.locator("body")
                    end = time.monotonic() + step_timeout / 1000.0
                    found = False
                    while time.monotonic() < end:
                        txt = loc.inner_text()
                        if wanted in txt:
                            found = True
                            break
                        time.sleep(0.15)
                    if not found:
                        raise AssertionError(f"Timed out waiting for text {wanted!r}")
                elif action == "wait_not_text":
                    unwanted = str(step["text"])
                    scope_step = {k: v for k, v in step.items() if k != "text"}
                    loc = _resolve_locator(page, scope_step) if any(k in scope_step for k in ("selector", "role", "within")) else page.locator("body")
                    end = time.monotonic() + step_timeout / 1000.0
                    cleared = False
                    while time.monotonic() < end:
                        txt = loc.inner_text()
                        if unwanted not in txt:
                            cleared = True
                            break
                        time.sleep(0.15)
                    if not cleared:
                        raise AssertionError(f"Timed out waiting for text {unwanted!r} to clear")
                elif action == "wait_value":
                    loc = _resolve_locator(page, step)
                    expected = str(step["value"])
                    use_contains = bool(step.get("contains", False))
                    end = time.monotonic() + step_timeout / 1000.0
                    matched = False
                    last_val = ""
                    while time.monotonic() < end:
                        last_val = loc.input_value()
                        if (expected in last_val) if use_contains else (last_val == expected):
                            matched = True
                            break
                        time.sleep(0.15)
                    if not matched:
                        raise AssertionError(f"Timed out waiting for input value {expected!r} (last={last_val[:120]!r})")
                elif action == "wait_ms":
                    page.wait_for_timeout(int(step.get("ms", 300)))
                elif action == "assert_visible":
                    loc = _resolve_locator(page, step)
                    if not loc.is_visible():
                        raise AssertionError(f"Expected target to be visible: {step}")
                elif action == "assert_hidden":
                    loc = _resolve_locator(page, step)
                    if loc.is_visible():
                        raise AssertionError(f"Expected target to be hidden: {step}")
                elif action == "assert_text":
                    wanted = str(step["text"])
                    scope_step = {k: v for k, v in step.items() if k != "text"}
                    loc = _resolve_locator(page, scope_step) if any(k in scope_step for k in ("selector", "role", "within")) else page.locator("body")
                    actual = loc.inner_text()
                    if wanted not in actual:
                        raise AssertionError(f"Expected text {wanted!r} not found. Snippet: {actual[:300]!r}")
                elif action == "assert_not_text":
                    unwanted = str(step["text"])
                    scope_step = {k: v for k, v in step.items() if k != "text"}
                    loc = _resolve_locator(page, scope_step) if any(k in scope_step for k in ("selector", "role", "within")) else page.locator("body")
                    actual = loc.inner_text()
                    if unwanted in actual:
                        raise AssertionError(f"Unexpected text {unwanted!r} was present.")
                elif action == "assert_value":
                    loc = _resolve_locator(page, step)
                    actual = loc.input_value()
                    expected = str(step["value"])
                    if step.get("contains"):
                        if expected not in actual:
                            raise AssertionError(f"Expected input value containing {expected!r}, got {actual!r}")
                    elif actual != expected:
                        raise AssertionError(f"Expected input value {expected!r}, got {actual!r}")
                elif action == "assert_attr":
                    loc = _resolve_locator(page, step)
                    actual = loc.get_attribute(str(step["attr"]))
                    if "value" in step and actual != str(step["value"]):
                        raise AssertionError(f"Attr {step['attr']}={actual!r}, expected {step['value']!r}")
                    if "contains" in step and str(step["contains"]) not in str(actual or ""):
                        raise AssertionError(f"Attr {step['attr']}={actual!r} missing {step['contains']!r}")
                elif action == "assert_count":
                    loc = _resolve_locator(page, step)
                    cnt = loc.count()
                    if "equals" in step and cnt != int(step["equals"]):
                        raise AssertionError(f"Count {cnt} != {step['equals']}")
                    if "min" in step and cnt < int(step["min"]):
                        raise AssertionError(f"Count {cnt} < min {step['min']}")
                    if "max" in step and cnt > int(step["max"]):
                        raise AssertionError(f"Count {cnt} > max {step['max']}")
                    note = f"count={cnt}"
                elif action == "aria_snapshot":
                    name = str(step.get("name") or f"{prefix}-{idx}")
                    scope_step = {k: v for k, v in step.items() if k not in ("action", "name", "label")}
                    loc = _resolve_locator(page, scope_step) if scope_step else page.locator("body")
                    snap = loc.aria_snapshot()
                    out_path = artifacts_dir / f"{name}.aria.txt"
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_text(snap, encoding="utf-8")
                    saved_artifacts.append(str(out_path))
                    note = str(out_path)
                elif action == "screenshot":
                    name = str(step.get("name") or f"{prefix}-{idx}")
                    out_path = artifacts_dir / f"{name}.png"
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    scope_step = {k: v for k, v in step.items() if k in ("selector", "role", "within", "nth")}
                    if scope_step:
                        _resolve_locator(page, scope_step).screenshot(path=str(out_path))
                    else:
                        page.screenshot(path=str(out_path), full_page=bool(step.get("full_page", False)))
                    saved_artifacts.append(str(out_path))
                    note = str(out_path)
                elif action == "api_check":
                    method = str(step.get("method", "GET")).upper()
                    path = str(step["path"])
                    expected_status = int(step.get("expected_status", 200))
                    with _http_client(timeout=10.0) as client:
                        resp = client.request(method, f"{base_url}{path}", json=step.get("json"))
                    if resp.status_code != expected_status:
                        raise AssertionError(f"API {method} {path} returned {resp.status_code}, expected {expected_status}")
                    body_txt = resp.text
                    if "contains" in step and str(step["contains"]) not in body_txt:
                        raise AssertionError(f"API {path} body missing {step['contains']!r}")
                    if step.get("save_as"):
                        out_path = artifacts_dir / str(step["save_as"])
                        out_path.parent.mkdir(parents=True, exist_ok=True)
                        out_path.write_text(body_txt, encoding="utf-8")
                        saved_artifacts.append(str(out_path))
                    note = f"{method} {path} -> {resp.status_code}"
                elif action == "vault_check":
                    rel_path = str(step["rel_path"]).lstrip("/\\")
                    target = (vault_dir / rel_path).resolve()
                    if not target.is_relative_to(vault_dir.resolve()):
                        raise AssertionError(f"vault_check escaped vault: {rel_path}")
                    want_exists = bool(step.get("exists", True))
                    if target.exists() != want_exists:
                        raise AssertionError(f"Vault file {rel_path} exists={target.exists()}, expected {want_exists}")
                    if want_exists and "contains" in step:
                        txt = target.read_text(encoding="utf-8")
                        if str(step["contains"]) not in txt:
                            raise AssertionError(f"Vault file {rel_path} missing {step['contains']!r}")
                    note = str(target)
                else:
                    raise ValueError(f"Unknown step action: {action}")

                ms = int((time.perf_counter() - t0) * 1000)
                step_logs.append({"index": idx, "label": label, "action": action, "ok": True, "ms": ms, "note": note})
        except Exception as exc:
            ok = False
            failure_detail = f"Step {len(step_logs) + 1} failed: {type(exc).__name__}: {exc}"
            step_logs.append({"index": len(step_logs) + 1, "ok": False, "error": failure_detail})
            try:
                fail_png = artifacts_dir / f"{prefix}.failure.png"
                page.screenshot(path=str(fail_png), full_page=True)
                saved_artifacts.append(str(fail_png))
                fail_aria = artifacts_dir / f"{prefix}.failure.aria.txt"
                fail_aria.write_text(page.locator("body").aria_snapshot(), encoding="utf-8")
                saved_artifacts.append(str(fail_aria))
            except Exception:
                pass
        finally:
            if args.save_storage:
                pathlib.Path(args.save_storage).parent.mkdir(parents=True, exist_ok=True)
                context.storage_state(path=str(args.save_storage))
            context.close()
            browser.close()

    if page_errors:
        ok = False
        failure_detail = failure_detail or f"Uncaught page errors: {page_errors}"
    if console_errors and not args.allow_console_errors:
        ok = False
        failure_detail = failure_detail or f"Console errors: {console_errors}"
    if http_errors and not args.allow_http_errors:
        ok = False
        failure_detail = failure_detail or f"HTTP >=400 responses: {http_errors}"

    transcript = {
        "ok": ok,
        "run_id": st["run_id"],
        "feature": args.feature or "",
        "entry_point": args.entry_point or "",
        "base_url": base_url,
        "viewport": f"{vp_w}x{vp_h}",
        "browser_channel": browser_channel,
        "lang": args.lang,
        "steps": step_logs,
        "console_errors": console_errors,
        "page_errors": page_errors,
        "http_errors": http_errors,
        "artifacts": saved_artifacts,
        "error": failure_detail,
        "recorded_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    tr_path = artifacts_dir / f"{prefix}.transcript.json"
    tr_path.write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8")
    transcript["transcript_path"] = str(tr_path)
    print(json.dumps(transcript, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def cmd_api(args: argparse.Namespace) -> int:
    st = _load_state(args.run_id)
    url = f"{st['base_url']}{args.path}"
    payload = _read_json_arg(args.json) if args.json else None
    with _http_client(timeout=15.0) as client:
        resp = client.request(args.method.upper(), url, json=payload)
    try:
        parsed: Any = resp.json()
    except Exception:
        parsed = resp.text
    saved_to = ""
    if args.save:
        out_path = pathlib.Path(st["artifacts_dir"]) / args.save
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(resp.text, encoding="utf-8")
        saved_to = str(out_path)
    out = {
        "ok": 200 <= resp.status_code < 300,
        "status": resp.status_code,
        "url": url,
        "saved_to": saved_to,
        "body": parsed,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1


def cmd_cleanup(args: argparse.Namespace) -> int:
    st = _load_state(args.run_id)
    pid = int(st["pid"])
    port = int(st["port"])
    rt_dir = pathlib.Path(st["runtime_dir"]).resolve()
    artifacts_dir = pathlib.Path(st["artifacts_dir"]).resolve()

    if artifacts_dir == rt_dir or artifacts_dir.is_relative_to(rt_dir):
        raise SystemExit(
            json.dumps(
                {"ok": False, "error": f"Refusing cleanup: artifacts_dir {artifacts_dir} is inside runtime_dir {rt_dir}"},
                ensure_ascii=False,
            )
        )

    _kill_pid_tree(pid)
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and _is_port_open(port):
        time.sleep(0.15)

    removed_runtime = False
    rm_error = ""
    for _ in range(15):
        if not rt_dir.exists():
            removed_runtime = True
            break
        try:
            shutil.rmtree(rt_dir)
            removed_runtime = True
            break
        except OSError as exc:
            rm_error = str(exc)
            time.sleep(0.2)

    proof_files = sorted(str(p) for p in artifacts_dir.rglob("*") if p.is_file()) if artifacts_dir.exists() else []
    port_closed = not _is_port_open(port)
    out = {
        "ok": port_closed and removed_runtime and artifacts_dir.exists(),
        "run_id": st["run_id"],
        "killed_pid": pid,
        "port_closed": port_closed,
        "runtime_dir_removed": removed_runtime,
        "runtime_remove_error": rm_error,
        "artifacts_dir": str(artifacts_dir),
        "artifacts_preserved": artifacts_dir.exists(),
        "artifact_count": len(proof_files),
        "artifacts": proof_files,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1


def cmd_list(_args: argparse.Namespace) -> int:
    tmp = pathlib.Path(tempfile.gettempdir())
    items: list[dict[str, Any]] = []
    for d in sorted(tmp.glob("kw-verify-*")):
        sf = d / "instance.json"
        if not sf.exists():
            continue
        try:
            st = json.loads(sf.read_text(encoding="utf-8"))
            alive, img = _pid_info(int(st.get("pid", 0)))
            items.append(
                {
                    "run_id": st.get("run_id"),
                    "pid": st.get("pid"),
                    "alive": alive,
                    "image": img,
                    "port": st.get("port"),
                    "base_url": st.get("base_url"),
                    "started_at": st.get("started_at"),
                    "artifacts_dir": st.get("artifacts_dir"),
                }
            )
        except Exception as exc:
            items.append({"dir": str(d), "error": str(exc)})
    print(json.dumps({"ok": True, "instances": items}, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="KnowWeave isolated live-verification harness")
    sub = p.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("launch", help="Launch isolated KnowWeave backend + frontend on an ephemeral high port")
    pl.add_argument("--run-id", default="", help="Optional run identifier")
    pl.add_argument("--port", type=int, default=None, help="Optional port >= 18765 (never 8765/8767)")
    pl.add_argument("--seed-demo", action="store_true", help="Call POST /api/system/seed-demo after readiness")
    pl.add_argument("--foreground", action="store_true", help="Stay attached to uvicorn until cleanup stops it (use with IsDaemon=true)")
    pl.add_argument("--artifacts", default="", help="Evidence output directory (default: .scratch/verify-knowweave/<run-id>)")
    pl.add_argument("--worktree", default="", help="Optional isolated git worktree root to serve instead of main repo")
    pl.add_argument("--timeout", type=float, default=25.0, help="Readiness timeout in seconds")
    pl.set_defaults(func=cmd_launch)

    pd = sub.add_parser("doctor", help="Read-only health, ownership, and isolation check for an instance")
    pd.add_argument("--run-id", required=True)
    pd.set_defaults(func=cmd_doctor)

    pr = sub.add_parser("drive", help="Drive the real web UI with Playwright and record evidence")
    pr.add_argument("--run-id", required=True)
    pr.add_argument("--actions", required=True, help="JSON steps string, JSON file path, or '-' for stdin")
    pr.add_argument("--feature", default="", help="Feature ID recorded in transcript")
    pr.add_argument("--entry-point", default="", help="User entry point recorded in transcript")
    pr.add_argument("--evidence-prefix", default="run", help="Filename prefix for transcript and failure captures")
    pr.add_argument("--viewport", default="desktop", help="desktop (1440x900), mobile (390x844), or WxH")
    pr.add_argument("--lang", default="zh-CN", help="Browser locale (zh-CN or en)")
    pr.add_argument("--timeout-ms", type=int, default=15000)
    pr.add_argument("--storage-state", default="", help="Optional Playwright storage state JSON to load")
    pr.add_argument("--save-storage", default="", help="Optional path to save Playwright storage state JSON")
    pr.add_argument("--allow-console-errors", action="store_true")
    pr.add_argument("--allow-http-errors", action="store_true")
    pr.set_defaults(func=cmd_drive)

    pa = sub.add_parser("api", help="Send a direct HTTP request against the isolated instance")
    pa.add_argument("--run-id", required=True)
    pa.add_argument("method", choices=["GET", "POST", "PUT", "DELETE", "get", "post", "put", "delete"])
    pa.add_argument("path", help="API path starting with /")
    pa.add_argument("--json", default="", help="Optional JSON body string, file path, or '-'")
    pa.add_argument("--save", default="", help="Optional filename inside artifacts_dir to save response body")
    pa.set_defaults(func=cmd_api)

    pc = sub.add_parser("cleanup", help="Stop only this run's PID tree and remove temp runtime dir (keeps evidence)")
    pc.add_argument("--run-id", required=True)
    pc.set_defaults(func=cmd_cleanup)

    pls = sub.add_parser("list", help="List tracked verification instances in system TEMP")
    pls.set_defaults(func=cmd_list)

    return p


def main() -> int:
    args = build_parser().parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
