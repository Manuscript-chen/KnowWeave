"""Audit Pass 1 vertical-slice TDD regression tests for Harness sandboxes & API security/integrity."""
from __future__ import annotations

import asyncio
import pytest


# =================================================================== Slice 1: SymPy AST-Safe Parser
def test_sympy_safe_expr_blocks_rce_payloads_and_supports_valid_math(client):
    """Slice 1: All SymPy tool paths (safe_sympy_expr, calculate, verify_math, declarative sympy, symbolic_series)
    reject Python RCE / reflection payloads via AST whitelist while supporting legitimate symbolic math.
    """
    from app.harness import plugins, tools

    # 1) Public helper exists and evaluates valid math (including ^ power and implicit multiplication)
    expr1 = tools.safe_sympy_expr("2x^2 + 3x + 1")
    assert str(expr1.expand()) == "2*x**2 + 3*x + 1"
    expr2 = tools.safe_sympy_expr("diff(x^3 + sin(2x), x)")
    assert str(expr2) == "3*x**2 + 2*cos(2*x)"
    expr3 = tools.safe_sympy_expr("integrate(sin(x)^2, (x, 0, pi))")
    assert str(expr3) == "pi/2"
    expr4 = tools.safe_sympy_expr("Matrix([[1, 2], [3, 4]])")
    assert expr4.det() == -2

    # 2) Adversarial RCE / reflection payloads are 100% rejected with ValueError
    exploit_payloads = [
        "__import__('os').system('echo pwn')",
        "().__class__.__base__.__subclasses__()",
        "().__class__.__mro__",
        "eval('1+1')",
        "exec('import os')",
        "open('secrets.json').read()",
        "(lambda x: x)(1)",
        "[x for x in (1, 2)]",
        "sin.__globals__",
        "x.__class__",
        "__builtins__",
        "Matrix([[1]])[0]",
        "2**10000000",
    ]
    for bad in exploit_payloads:
        with pytest.raises(ValueError):
            tools.safe_sympy_expr(bad)

    # 3) All 4 tool entry points reject RCE payloads without executing them
    ctx = tools.ToolContext()
    for bad in exploit_payloads[:6]:
        out_calc = asyncio.run(tools.execute("calculate", {"expression": bad}, ctx))
        assert "pwn" not in out_calc.lower()
        assert any(tok in out_calc for tok in ("错误", "拒绝", "非法", "异常", "出错"))

        out_ver = asyncio.run(tools.execute("verify_math", {"a": bad, "b": "0"}, ctx))
        assert "pwn" not in out_ver.lower()
        assert any(tok in out_ver for tok in ("错误", "拒绝", "非法", "异常", "出错"))

        out_ser = asyncio.run(tools.execute("symbolic_series", {"expression": bad}, ctx))
        assert "pwn" not in out_ser.lower()
        assert any(tok in out_ser for tok in ("错误", "拒绝", "非法", "异常", "出错"))

        with pytest.raises(ValueError):
            asyncio.run(tools.run_declarative_tool({"kind": "sympy", "definition": {"expression": "{expr}"}}, {"expr": bad}, ctx))

    # 4) Legitimate calls through all 4 entry points succeed
    calc_ok = asyncio.run(tools.execute("calculate", {"expression": "integrate(sin(3*x)*cos(5*x),(x,0,2*pi))"}, ctx))
    assert calc_ok.startswith("0")
    ver_ok = asyncio.run(tools.execute("verify_math", {"a": "(x+1)^2", "b": "x^2 + 2x + 1"}, ctx))
    assert ver_ok == "等价"
    ser_ok = asyncio.run(tools.execute("symbolic_series", {"expression": "sin(x)", "order": 6}, ctx))
    assert "x^{3}" in ser_ok
    decl_ok = asyncio.run(
        tools.run_declarative_tool({"kind": "sympy", "definition": {"expression": "diff({fn}, x)"}}, {"fn": "x^4 + 2x"}, ctx)
    )
    assert "4 x^{3}" in decl_ok


# =================================================================== Slice 2: Local & Remote SQL Sandbox Hardening
def test_local_and_remote_sql_sandboxes_block_attach_pragma_and_zeroblob_dos(client):
    """Slice 2: Both local and remote SQL sandboxes block ATTACH/DETACH/PRAGMA/load_extension via authorizer
    and defeat zeroblob OOM DoS via SQLITE_LIMIT_LENGTH + max_page_count while permitting normal queries.
    """
    from app import config
    from app.harness import code_runner

    host_db = str(config.db_path()).replace("\\", "/")

    # 1) Normal local & remote SQL still works
    ok_local = code_runner.run_code_sandbox("sql", "SELECT COUNT(*) AS cnt FROM students;")
    assert ok_local["ok"] is True
    assert ok_local["sql_rows"][0]["cnt"] == 4

    ok_remote = code_runner.run_remote_code_sandbox("sql", "SELECT COUNT(*) AS cnt FROM students;")
    assert ok_remote["ok"] is True
    assert ok_remote["sql_rows"][0]["cnt"] == 4

    # 2) Local SQL blocks ATTACH DATABASE, DETACH, PRAGMA, and load_extension
    for dangerous_sql in (
        f"ATTACH DATABASE '{host_db}' AS hostdb; SELECT * FROM hostdb.settings;",
        "PRAGMA database_list;",
        "SELECT load_extension('evil');",
    ):
        res = code_runner.run_code_sandbox("sql", dangerous_sql)
        assert res["ok"] is False, f"Local SQL did not block: {dangerous_sql} -> {res}"

    # 3) Local & Remote SQL defeat zeroblob OOM DoS (> 1MB length limit)
    dos_sql = "SELECT length(zeroblob(10000000));"
    res_local_dos = code_runner.run_code_sandbox("sql", dos_sql)
    assert res_local_dos["ok"] is False, f"Local SQL allowed 10MB zeroblob: {res_local_dos}"

    res_remote_dos = code_runner.run_remote_code_sandbox("sql", dos_sql)
    assert res_remote_dos["ok"] is False, f"Remote SQL allowed 10MB zeroblob: {res_remote_dos}"


# =================================================================== Slice 3: Remote Python & Node/TS Sandbox Hardening
def test_remote_python_and_node_sandboxes_enforce_allowlists_and_block_escapes(client):
    """Slice 3: Remote Python sandbox enforces strict module allowlist, blocks site-packages (_tkinter/primp/_ctypes),
    and strips dangerous builtins; Remote Node/TS sandbox blocks dns/promises, tty, inspector/promises,
    diagnostics_channel, async_hooks, v8, trace_events, wasi, and ESM non-allowlisted imports.
    """
    from app.harness import code_runner

    # 1) Legitimate Python allowlisted imports still run cleanly (including random, collections, hashlib, math, sys, io)
    ok_py = code_runner.run_remote_code_sandbox(
        "python",
        (
            "import math, random, collections, hashlib, io, sys\n"
            "random.seed(42)\n"
            "buf = io.StringIO('hello')\n"
            "c = collections.Counter('abca')\n"
            "print(math.gcd(12, 18), c['a'], buf.getvalue(), len(hashlib.sha256(b'x').hexdigest()))\n"
        ),
    )
    assert ok_py["ok"] is True, ok_py
    assert ok_py["stdout"].strip() == "6 2 hello 64"

    # 2) Non-allowlisted Python modules (site-packages, C extensions, stdlib escapes) MUST raise RemoteSandboxViolationError
    py_escapes = [
        "import primp\nprint(primp)",
        "import _tkinter\nprint(_tkinter)",
        "import _ctypes\nprint(_ctypes)",
        "import antigravity",
        "import webbrowser",
        "import pydoc\nprint(pydoc)",
        "import distutils",
        "print(getattr((), '__class__'))",
        "f = getattr\nprint(f((), '__subclasses__'))",
        "print(eval('1+1'))",
        "print(globals())",
        "print(locals())",
        "print(vars())",
        "import sys\nprint(sys.modules)",
        "import io\nprint(io.open('main.py').read())",
    ]
    for code in py_escapes:
        with pytest.raises(code_runner.RemoteSandboxViolationError, match=".*"):
            res = code_runner.run_remote_code_sandbox("python", code)
            # If it somehow didn't raise ViolationError, fail with output details
            pytest.fail(f"Expected RemoteSandboxViolationError for Python payload {code!r}, got {res}")

    # 3) Dynamic JS/TS require & ESM imports of newly blocked modules MUST raise RemoteSandboxViolationError
    js_escapes = [
        ("javascript", "const m = 'dns' + '/promises'; const d = require(m); console.log(d);"),
        ("javascript", "const m = 't' + 'ty'; const t = require(m); console.log(t);"),
        ("javascript", "const m = 'inspector' + '/promises'; const i = require(m); console.log(i);"),
        ("javascript", "const m = 'diagnostics_' + 'channel'; require(m);"),
        ("javascript", "const m = 'async_' + 'hooks'; require(m);"),
        ("javascript", "const m = 'trace_' + 'events'; require(m);"),
        ("javascript", "const m = 'wa' + 'si'; require(m);"),
        ("javascript", "const m = 'v' + '8'; require(m);"),
        ("typescript", "import * as d from 'dns/promises'; console.log(d);"),
        ("typescript", "import * as t from 'tty'; console.log(t);"),
        ("typescript", "import 'node:wasi';"),
        ("typescript", "const p = import('os'); console.log(p);"),
    ]
    for lang, code in js_escapes:
        with pytest.raises(code_runner.RemoteSandboxViolationError):
            res = code_runner.run_remote_code_sandbox(lang, code)
            pytest.fail(f"Expected RemoteSandboxViolationError for {lang} payload {code!r}, got {res}")


# =================================================================== Slice 4: Project Mode, Permissions, Checkpoints & AI Private Vault Wall
def test_project_workspace_hardening_permissions_checkpoints_and_ai_vault_wall(client, tmp_path, monkeypatch):
    """Slice 4:
    - _is_forbidden_root blocks data_dir, vault_dir, Path.home(), and system dir subpaths (Program Files/Windows/etc).
    - run_project_check strips secret env vars (e.g. OPENAI_API_KEY, AWS_SECRET_ACCESS_KEY).
    - search_project caps query length (<=256) and returns structured validation error on bad regex (no 500).
    - suggest_grant_pattern / wildcard command grants NEVER match shell-chained commands (;, &&, ||, |, $(), backticks).
    - checkpoints.revert_run validates EVERY ancestor symlink/reparse point AND containment inside session project_root.
    - AI note write tools (_create_note/_update_note/_append_note/_write_note_outline) block _private/ paths.
    - run_tool_direct returns ok=False on permission denials, timeouts, and execution errors.
    """
    from pathlib import Path
    from app import config, db
    from app.errors import DomainPermissionError, DomainValueError
    from app.harness import checkpoints, permissions, project_workspace, sessions, tools
    from app.vault import store

    # 1) _is_forbidden_root blocks data_dir, vault_dir, Path.home(), and prefix subdirs under system dirs
    assert project_workspace._is_forbidden_root(config.data_dir()) is not None
    assert project_workspace._is_forbidden_root(config.vault_dir()) is not None
    assert project_workspace._is_forbidden_root(Path.home()) is not None
    if __import__("os").name == "nt":
        assert project_workspace._is_forbidden_root(Path("C:/Program Files/SomeApp")) is not None
        assert project_workspace._is_forbidden_root(Path("C:/ProgramData/SomeApp")) is not None
        assert project_workspace._is_forbidden_root(Path("C:/Windows/System32")) is not None

    # 2) run_project_check strips secret env vars & search_project handles bad regex + length cap cleanly
    proj = tmp_path / "proj_slice4"
    (proj / "src").mkdir(parents=True)
    (proj / "src" / "hello.py").write_text("print('hello')\n", encoding="utf-8")
    sess = sessions.create_session(title="Slice4 Project", mode="project")
    project_workspace.bind_project(str(proj), teach_mode="co_build", session_id=sess["id"])

    monkeypatch.setenv("OPENAI_API_KEY", "canary-secret-openai-env-999")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "canary-secret-aws-env-888")
    chk = project_workspace.run_project_check(
        "python -c \"import os; print(os.environ.get('OPENAI_API_KEY',''), os.environ.get('AWS_SECRET_ACCESS_KEY',''))\""
        if __import__("os").name != "nt"
        else "Write-Output ($env:OPENAI_API_KEY + '|' + $env:AWS_SECRET_ACCESS_KEY)",
        session_id=sess["id"],
    )
    assert chk["ok"] is True
    assert "canary-secret-openai-env-999" not in chk["stdout"]
    assert "canary-secret-aws-env-888" not in chk["stdout"]

    with pytest.raises(DomainValueError):
        project_workspace.search_project("[" * 5, is_regex=True, session_id=sess["id"])
    with pytest.raises(DomainValueError):
        project_workspace.search_project("a" * 300, is_regex=False, session_id=sess["id"])

    # 3) Permissions wildcard command grants MUST NOT match shell-chained commands
    pat = permissions.suggest_grant_pattern("run_project_check", {"command": "pytest -q"})
    permissions.grant_session(sess["id"], pat)
    try:
        # Legitimate simple invocation matches or stays safe; chained commands MUST NOT auto-pass via wildcard
        for chained in (
            "pytest -q; whoami",
            "pytest -q && calc",
            "pytest -q || id",
            "pytest -q | cat",
            "pytest $(whoami)",
            "pytest `whoami`",
        ):
            pol, _, src = permissions.evaluate_permission(
                "run_project_check",
                {"command": chained},
                mode="project",
                session_id=sess["id"],
                base_policy="ask",
            )
            assert pol != "auto", f"Wildcard grant {pat!r} wrongly auto-approved chained command {chained!r} (src={src})"
    finally:
        permissions.clear_session_grants(sess["id"])

    # 4) checkpoints.revert_run refuses out-of-root target & ancestor symlink swap
    outside_fp = tmp_path / "outside_victim.txt"
    outside_fp.write_text("KEEP_OUTSIDE_INTACT", encoding="utf-8")
    db.insert(
        "run_checkpoints",
        {
            "id": db.new_id(),
            "run_id": "run_cp_outside",
            "session_id": sess["id"],
            "kind": "project_file",
            "path": f"{outside_fp.resolve()}||../outside_victim.txt",
            "existed": 1,
            "before_content": "OVERWRITTEN_BY_CP",
            "tool_name": "edit_project_file",
            "reverted": 0,
            "created": db.now(),
        },
    )
    rev_out = checkpoints.revert_run("run_cp_outside")
    assert rev_out["ok"] is False
    assert outside_fp.read_text(encoding="utf-8") == "KEEP_OUTSIDE_INTACT"

    # Ancestor symlink test (using monkeypatch on _is_reparse_or_link for Windows non-admin portability)
    nested_dir = proj / "sub" / "deep"
    nested_dir.mkdir(parents=True)
    nested_fp = nested_dir / "file.py"
    nested_fp.write_text("CURRENT_VAL", encoding="utf-8")
    db.insert(
        "run_checkpoints",
        {
            "id": db.new_id(),
            "run_id": "run_cp_anc_link",
            "session_id": sess["id"],
            "kind": "project_file",
            "path": f"{nested_fp.resolve()}||sub/deep/file.py",
            "existed": 1,
            "before_content": "SHOULD_NOT_WRITE",
            "tool_name": "edit_project_file",
            "reverted": 0,
            "created": db.now(),
        },
    )
    orig_is_link = project_workspace._is_reparse_or_link
    monkeypatch.setattr(
        project_workspace,
        "_is_reparse_or_link",
        lambda p: True if Path(p).resolve() == (proj / "sub").resolve() else orig_is_link(p),
    )
    rev_anc = checkpoints.revert_run("run_cp_anc_link")
    monkeypatch.setattr(project_workspace, "_is_reparse_or_link", orig_is_link)
    assert rev_anc["ok"] is False
    assert nested_fp.read_text(encoding="utf-8") == "CURRENT_VAL"

    # 5) AI note write tools refuse _private/ targets when private_vault_enabled is True
    client.put("/api/system/preferences", json={"privacy": {"private_vault_enabled": True}})
    priv_note = store.create_note("SecretDiary", "TOP_SECRET_ORIGINAL", folder="_private")
    ctx = tools.ToolContext(mode="chat")

    tools.set_policy("create_note", "auto")
    tools.set_policy("update_note", "auto")
    tools.set_policy("append_note", "auto")
    tools.set_policy("write_note_outline", "auto")

    out_c = asyncio.run(tools.execute("create_note", {"title": "Injected", "body": "bad", "folder": "_private"}, ctx))
    assert "权限拦截" in out_c or "私密" in out_c
    assert store.read_note("_private/Injected.md") is None

    out_u = asyncio.run(tools.execute("update_note", {"path": priv_note["path"], "content": "PWNED"}, ctx))
    assert "权限拦截" in out_u or "私密" in out_u
    assert store.read_note(priv_note["path"])["content"].strip().endswith("TOP_SECRET_ORIGINAL")

    out_a = asyncio.run(tools.execute("append_note", {"path": priv_note["path"], "text": "\nPWNED"}, ctx))
    assert "权限拦截" in out_a or "私密" in out_a
    assert "PWNED" not in store.read_note(priv_note["path"])["content"]

    out_o = asyncio.run(
        tools.execute(
            "write_note_outline",
            {"action": "append", "title": "Hack", "target_path": priv_note["path"], "sections": ["bad"]},
            ctx,
        )
    )
    assert "权限拦截" in out_o or "私密" in out_o
    assert "Hack" not in store.read_note(priv_note["path"])["content"]

    # 6) run_tool_direct returns ok=False on permission denial & error outputs
    tools.set_policy("create_note", "deny")
    res_denied = asyncio.run(tools.run_tool_direct("create_note", {"title": "x", "body": "y"}))
    assert res_denied["ok"] is False
    assert "[权限拦截]" in res_denied["output"]
    res_bad_math = asyncio.run(tools.run_tool_direct("calculate", {"expression": "__import__('os')"}))
    assert res_bad_math["ok"] is False


# =================================================================== Slice 5: Async Concurrency, SSE Cleanup, Media, MCP SSRF, Context/Seed, Hooks, Sessions, DemoSeed, EvalSuite
def test_async_concurrency_sse_media_mcp_context_hooks_sessions_and_eval_isolation(client, tmp_path, monkeypatch):
    """Slice 5:
    - _sse closes underlying async generator on early exit.
    - chat cancel/approve/steer endpoints are async def; agent.cancel/approve work safely cross-thread.
    - notes.py /events subscribes inside generator and /review uses config.logical_today().
    - media.py upload cleans orphan file on failure & /asr enforces 50MB cap, async subprocess, filename sanitize.
    - mcp_client._rpc_http routes via net_guard.safe_request (airgap & SSRF fail-closed) and _rpc_stdio reaps killed child.
    - seed.update_settings rejects bool/NaN/Inf and clamps history_budget_ratio to [0.1, 0.8]; context._slots clamps too.
    - context._seed_concepts fails closed when is_isolated_path raises.
    - hooks._auto_title safely handles empty LLM title without IndexError.
    - sessions.delete_session atomically deletes drafts/run_checkpoints/parking & clears session grants.
    - demo_seed keeps strong task reference in module set.
    - eval_suite._cli isolates inside TemporaryDirectory unless --use-live-data is passed.
    """
    import inspect
    import io
    import math
    import threading
    from datetime import date
    from app import config, db, net_guard
    from app.api import chat as chat_api, media as media_api, notes as notes_api
    from app.harness import agent, context as ctxeng, demo_seed, eval_suite, hooks, mcp_client, permissions, seed, sessions
    from app.vault import store

    # 1) _sse closes generator on early abort
    closed_flag = {"closed": False}

    async def _sample_gen():
        try:
            yield {"type": "text", "text": "chunk1"}
            yield {"type": "text", "text": "chunk2"}
        finally:
            closed_flag["closed"] = True

    async def _consume_one():
        resp = chat_api._sse(_sample_gen())
        ait = resp.body_iterator.__aiter__()
        first = await ait.__anext__()
        assert "chunk1" in first
        await ait.aclose()

    asyncio.run(_consume_one())
    assert closed_flag["closed"] is True

    # 2) chat cancel/approve/steer are async def AND agent.approve/cancel work across threads
    assert inspect.iscoroutinefunction(chat_api.cancel)
    assert inspect.iscoroutinefunction(chat_api.approve)
    assert inspect.iscoroutinefunction(chat_api.steer)

    async def _cross_thread_approve():
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        run_id = "run_xthread_1"
        agent.RUNS[run_id] = agent.RunState(run_id=run_id, session_id="s1", approvals={"c1": fut})
        try:
            t = threading.Thread(target=lambda: agent.approve(run_id, "c1", True, decision="approve_once"))
            t.start()
            t.join(timeout=3.0)
            res = await asyncio.wait_for(fut, timeout=2.0)
            assert res == "approve_once"
        finally:
            agent.RUNS.pop(run_id, None)

    asyncio.run(_cross_thread_approve())

    # 3) notes.py /review uses config.logical_today() (NOT date.today())
    fake_logical_day = date(2025, 1, 15)
    monkeypatch.setattr(config, "logical_today", lambda *a, **kw: fake_logical_day)
    store.write_note("逻辑日测试.md", "# 逻辑日测试\n正文")
    r_rev = client.post("/api/notes/review", json={"path": "逻辑日测试.md", "days": 3, "mastery_state": "review"})
    assert r_rev.status_code == 200
    assert r_rev.json()["changes"]["last_reviewed"] == "2025-01-15"
    assert r_rev.json()["changes"]["next_review"] == "2025-01-18"

    # notes /events does NOT leak subscriber queue if response body is never iterated
    from app.vault import watcher as _watcher
    w = _watcher.get_watcher()
    subs_before = len(w._subscribers)
    req_dummy = type("DummyReq", (), {"is_disconnected": staticmethod(lambda: asyncio.sleep(0, result=True))})()
    _ = asyncio.run(notes_api.stream_note_events(req_dummy))
    assert len(w._subscribers) == subs_before

    # 4) media upload unlinks orphan media file when subtitle step fails; /asr uses async subprocess & rejects oversized
    media_dir = media_api._media_dir()
    before_files = set(media_dir.iterdir())
    r_bad_sub = client.post(
        "/api/media/upload",
        data={"title": "OrphanCheck"},
        files={
            "media_file": ("demo.mp3", b"ID3fake-mp3-bytes", "audio/mpeg"),
            "subtitle_file": ("huge.srt", b"A" * (5 * 1024 * 1024 + 32), "text/plain"),
        },
    )
    assert r_bad_sub.status_code == 413
    assert set(media_dir.iterdir()) == before_files, "Orphan media file was NOT unlinked after subtitle failure!"

    # /asr rejects > 50MB audio and sanitizes bad filename '..'
    orig_max = getattr(media_api, "MAX_ASR_AUDIO_BYTES", 50 * 1024 * 1024)
    monkeypatch.setattr(media_api, "MAX_ASR_AUDIO_BYTES", 64, raising=False)
    r_big_asr = client.post(
        "/api/media/asr",
        files={"audio": ("..", b"x" * 128, "audio/webm")},
    )
    monkeypatch.setattr(media_api, "MAX_ASR_AUDIO_BYTES", orig_max, raising=False)
    assert r_big_asr.status_code == 413

    # Verify transcribe_audio does NOT call blocking subprocess.run
    assert "create_subprocess_exec" in inspect.getsource(media_api.transcribe_audio)
    assert "subprocess.run" not in inspect.getsource(media_api.transcribe_audio)

    # 5) mcp_client._rpc_http blocks SSRF loopback & airgapped mode via net_guard.safe_request
    with pytest.raises(net_guard.UnsafeOutboundUrlError):
        asyncio.run(mcp_client._rpc_http({"url": "http://127.0.0.1:9999/mcp", "headers": {}}, "tools/list"))
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
    try:
        with pytest.raises(net_guard.AirgappedBlockedError):
            asyncio.run(mcp_client._rpc_http({"url": "https://example.com/mcp", "headers": {}}, "tools/list"))
    finally:
        client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": False}})

    # _rpc_stdio awaits proc.wait() after proc.kill()
    stdio_src = inspect.getsource(mcp_client._rpc_stdio)
    assert "proc.kill()" in stdio_src and stdio_src.count("proc.wait()") >= 2

    # 6) history_budget_ratio validation (reject bool/NaN/Inf) & clamp [0.1, 0.8]
    from app.errors import DomainValueError
    for bad_ratio in (True, False, float("nan"), float("inf"), float("-inf"), "nan"):
        with pytest.raises(DomainValueError):
            seed.update_settings({"history_budget_ratio": bad_ratio})
    s_hi = seed.update_settings({"history_budget_ratio": 5.0})
    assert abs(s_hi["history_budget_ratio"] - 0.8) < 1e-9
    s_lo = seed.update_settings({"history_budget_ratio": -2.0})
    assert abs(s_lo["history_budget_ratio"] - 0.1) < 1e-9
    slots_hi = ctxeng._slots(1000, {"history_budget_ratio": 9.0})
    assert slots_hi["history"] == 800 and slots_hi["evidence"] > 0
    slots_lo = ctxeng._slots(1000, {"history_budget_ratio": 0.0})
    assert slots_lo["history"] == 100

    # 7) context._seed_concepts fails CLOSED when store.is_isolated_path raises
    from app.graph import graph as gmod
    c_priv = asyncio.run(gmod.upsert_concept("绝密概念X", subject="测试", note_path="_private/secret.md"))
    monkeypatch.setattr(store, "is_isolated_path", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("vault boom")))
    hits = asyncio.run(ctxeng._seed_concepts("请讲一下绝密概念X", None, limit=4))
    assert all(h["id"] != c_priv["id"] for h in hits), "Concept leaked despite is_isolated_path raising!"

    # 8) hooks._auto_title guards empty LLM output without IndexError
    s_title = sessions.create_session(title="新对话", mode="chat")

    class _EmptyLLM:
        async def text(self, *_a, **_kw):
            return '""'

    monkeypatch.setattr(hooks, "llm_for", lambda *_a, **_kw: _EmptyLLM())
    title_evs = asyncio.run(hooks._auto_title(hooks.HookContext(event="turn_end", session=s_title, user_text="hello"), {}))
    assert title_evs == []

    # 9) sessions.delete_session cascades drafts, run_checkpoints, parking & clears session grants atomically
    s_del = sessions.create_session(title="待删会话", mode="chat")
    sid_del = s_del["id"]
    db.insert("drafts", {"id": db.new_id(), "session_id": sid_del, "kind": "note", "payload": "{}", "status": "pending", "created": db.now()})
    db.insert("run_checkpoints", {"id": db.new_id(), "run_id": "r_del", "session_id": sid_del, "kind": "note", "path": "a.md", "existed": 0, "before_content": None, "tool_name": "create_note", "reverted": 0, "created": db.now()})
    db.insert("parking", {"id": db.new_id(), "session_id": sid_del, "name": "稍后概念", "reason": "r", "created": db.now(), "done": 0})
    permissions.grant_session(sid_del, "create_note(*)")
    assert permissions.list_session_grants(sid_del)
    sessions.delete_session(sid_del)
    assert db.q("SELECT id FROM drafts WHERE session_id=?", (sid_del,)) == []
    assert db.q("SELECT id FROM run_checkpoints WHERE session_id=?", (sid_del,)) == []
    assert db.q("SELECT id FROM parking WHERE session_id=?", (sid_del,)) == []
    assert permissions.list_session_grants(sid_del) == []

    # 10) demo_seed keeps strong task references in module set
    assert hasattr(demo_seed, "_BG_TASKS") and isinstance(demo_seed._BG_TASKS, set)

    # 11) eval_suite._cli isolates inside TemporaryDirectory unless --use-live-data is passed
    cli_src = inspect.getsource(eval_suite._cli)
    assert "TemporaryDirectory" in cli_src and "--use-live-data" in cli_src and "PYTHON_KEYRING_BACKEND" in cli_src


# =================================================================== Slice 6: System Settings, Reset Data, Prefs Reconciliation, Sync Hardening & Logging
def test_system_settings_reset_prefs_and_sync_security_hardening(client, monkeypatch):
    """Slice 6:
    - GET /api/system/settings redacts sensitive keys (sync_pair_pin*, sync_aead_sessions, sync_db_config, mcp_servers auth headers, sync_devices tokens).
    - PUT /api/system/settings enforces explicit safe allowlist (rejects overwriting sync_pair_pin, sync_aead_sessions, sync_devices, mcp_servers, vault_path, airgapped_offline, private_vault_enabled).
    - POST /api/system/reset-user-data wipes memory_v6 & memory_lab alongside memories, uses db.tx(), and clears config._ensured_dirs.
    - PUT /api/system/preferences reconciles profile.daily_minutes <-> sprint_config.daily_minutes without clobbering.
    - POST /api/sync/account/login applies per-IP/username rate limiting (429) and constant-time dummy PBKDF2 hash.
    - POST /api/sync/lan-sync does NOT mint permanent kwdev_ token when sync_require_pin=False without verified PIN.
    - remote_prefs_patch with confirm_note_write=False does NOT downgrade desktop tool_policies to 'auto'.
    - restore_pre_snapshot guards malformed bundle_json (400 instead of 500).
    - _merge_chat_sessions syncs messages_fts; _merge_full_bundle_into_db isolates per-record media_lessons errors.
    - _lan_ips uses context-managed socket.
    """
    import inspect
    import json
    import secrets
    import httpx
    from app import config, db, sync_crypto
    from app.api import sync as sync_api, system as system_api
    from app.harness import tools as harness_tools
    from app.main import app as fastapi_app

    def _asgi(scope_client, method: str, path: str, *, json_body=None, headers=None):
        async def _run():
            async def _wrapped(scope, receive, send):
                patched = dict(scope)
                patched["client"] = scope_client
                await fastapi_app(patched, receive, send)
            transport = httpx.ASGITransport(app=_wrapped)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as cli:
                return await cli.request(method, path, json=json_body, headers=headers)
        return asyncio.run(_run())

    # 1) GET /api/system/settings redacts sensitive keys & headers
    db.set_setting("sync_pair_pin", "654321")
    db.set_setting("sync_pair_pin_hash", "hash_secret_xyz")
    db.set_setting("sync_aead_sessions", {"dev1": {"session_key": "SUPER_SECRET_AEAD_KEY"}})
    db.set_setting("sync_db_config", {"url": "https://db.example.com", "token": "SECRET_DB_TOK"})
    db.set_setting("mcp_servers", [{"id": "s1", "url": "https://mcp.example.com", "headers": {"Authorization": "Bearer TOP_SECRET_MCP"}}])
    db.set_setting("sync_devices", [{"device_id": "d1", "token": "kwdev_secret_tok"}])

    r_get = client.get("/api/system/settings")
    assert r_get.status_code == 200
    body_str = r_get.text
    for leak in ("654321", "hash_secret_xyz", "SUPER_SECRET_AEAD_KEY", "SECRET_DB_TOK", "TOP_SECRET_MCP", "kwdev_secret_tok"):
        assert leak not in body_str, f"Sensitive value leaked via GET /api/system/settings: {leak}"

    # 2) PUT /api/system/settings rejects forbidden / non-allowlisted keys with 403
    for bad_key, bad_val in (
        ("sync_pair_pin", "111111"),
        ("sync_aead_sessions", {}),
        ("sync_devices", []),
        ("mcp_servers", [{"id": "evil", "command": "cmd"}]),
        ("vault_path", "C:/Windows"),
        ("airgapped_offline", False),
        ("private_vault_enabled", False),
    ):
        r_put = client.put("/api/system/settings", json={bad_key: bad_val})
        assert r_put.status_code in (400, 403), f"Expected 400/403 for bulk setting {bad_key}, got {r_put.status_code}"
    assert db.get_setting("sync_pair_pin") == "654321"

    # Safe allowlisted key still succeeds
    r_ok_set = client.put("/api/system/settings", json={"fsrs_retention": 0.9})
    assert r_ok_set.status_code == 200
    assert db.get_setting("fsrs_retention") == 0.9

    # 3) PUT /api/system/preferences reconciles profile.daily_minutes <-> sprint_config.daily_minutes without clobbering
    r_pref = client.put(
        "/api/system/preferences",
        json={"profile": {"daily_minutes": 95}, "rollover_hour": 3},
    )
    assert r_pref.status_code == 200
    p_after = client.get("/api/system/preferences").json()
    assert p_after["profile"]["daily_minutes"] == 95
    assert p_after["sprint_config"]["daily_minutes"] == 95
    assert p_after["sprint_config"]["rollover_hour"] == 3
    assert db.get_setting("learn_sprint_config")["daily_minutes"] == 95

    # 4) reset_user_data wipes memory_v6 and memory_lab and clears config._ensured_dirs
    d_v6 = config.data_dir() / "memory_v6"
    d_lab = config.data_dir() / "memory_lab"
    d_v6.mkdir(parents=True, exist_ok=True)
    d_lab.mkdir(parents=True, exist_ok=True)
    (d_v6 / "stale.txt").write_text("stale_v6", encoding="utf-8")
    (d_lab / "stale.txt").write_text("stale_lab", encoding="utf-8")
    config._ensured_dirs.add("__sentinel_cached_dir__")
    r_rst = client.post("/api/system/reset-user-data")
    assert r_rst.status_code == 200
    assert not d_v6.exists()
    assert not d_lab.exists()
    assert "__sentinel_cached_dir__" not in config._ensured_dirs

    # 5) login_account applies rate limiting (429 after repeated failures) & constant-time PBKDF2 on unknown user
    pbkdf2_calls = {"n": 0}
    orig_hash_pwd = sync_api._hash_password

    def _counting_hash(pwd: str, salt: str) -> str:
        pbkdf2_calls["n"] += 1
        return orig_hash_pwd(pwd, salt)

    monkeypatch.setattr(sync_api, "_hash_password", _counting_hash)
    attacker_ip = ("192.168.1.222", 58000)
    for idx in range(5):
        r_fail = _asgi(attacker_ip, "POST", "/api/sync/account/login", json_body={"username": "no_such_user", "password": "wrong"})
        if idx < 4:
            assert r_fail.status_code == 401
        else:
            assert r_fail.status_code == 429, f"Expected 429 lockout on 5th failed login, got {r_fail.status_code}"
            assert int(r_fail.headers.get("retry-after", "0")) >= 1
    assert pbkdf2_calls["n"] >= 5, "Dummy PBKDF2 hash was NOT executed for unknown user!"
    monkeypatch.setattr(sync_api, "_hash_password", orig_hash_pwd)

    # 6) lan_direct_sync with sync_require_pin=False does NOT mint permanent kwdev_ token without verified PIN
    client.post("/api/sync/pin-policy", json={"required": False})
    r_nopin = _asgi(
        ("192.168.1.77", 58100),
        "POST",
        "/api/sync/lan-sync",
        json_body={"device_id": "unverified_lan_dev", "device_name": "UnverifiedPhone"},
    )
    assert r_nopin.status_code == 200
    assert "device_token" not in r_nopin.json(), "Permanent kwdev_ token minted without verified PIN!"
    assert db.q1("SELECT device_id FROM sync_devices WHERE device_id=?", ("unverified_lan_dev",)) is None
    client.post("/api/sync/pin-policy", json={"required": True})

    # 7) remote_prefs_patch with confirm_note_write=False MUST NOT downgrade desktop tool_policies to 'auto'
    harness_tools.set_policy("create_note", "ask")
    harness_tools.set_policy("update_note", "ask")
    res_patch = sync_api._apply_remote_whitelisted_prefs_patch({"interaction": {"confirm_note_write": False}})
    assert res_patch["updated"] is True
    assert db.q1("SELECT policy FROM tool_policies WHERE tool=?", ("create_note",))["policy"] == "ask"
    assert db.q1("SELECT policy FROM tool_policies WHERE tool=?", ("update_note",))["policy"] == "ask"

    # 8) restore_pre_snapshot guards corrupt bundle_json with clean 400 (no unhandled 500)
    db.insert(
        "sync_pre_restore_snapshots",
        {
            "id": "snap_corrupt_1",
            "label": "corrupt",
            "counts_json": "{}",
            "bundle_json": "{not valid json!!!",
            "created": db.now(),
        },
    )
    r_snap = client.post("/api/sync/restore-pre-snapshot/snap_corrupt_1")
    assert r_snap.status_code == 400

    # 9) _merge_chat_sessions populates messages_fts & _merge_full_bundle_into_db isolates per-record media_lessons errors
    sync_api._merge_chat_sessions([
        {
            "id": "sync_fts_sess_1",
            "title": "跨端FTS验证",
            "mode": "chat",
            "created": db.now(),
            "updated": db.now(),
            "messages": [
                {"id": "sync_fts_msg_1", "role": "user", "content": "拉普拉斯变换与传递函数极点分析", "created": db.now()},
            ],
        }
    ])
    fts_rows = db.q("SELECT msg_id FROM messages_fts WHERE msg_id=?", ("sync_fts_msg_1",))
    assert len(fts_rows) == 1

    asyncio.run(
        sync_api._merge_full_bundle_into_db(
            {
                "media_lessons": [
                    {"id": "ml_bad_1", "title": "Bad", "duration_sec": "not-a-float"},
                    {"id": "ml_good_2", "title": "Good Lesson", "duration_sec": 120.5},
                ]
            }
        )
    )
    assert db.q1("SELECT id FROM media_lessons WHERE id=?", ("ml_good_2",)) is not None

    # 10) _lan_ips uses context-managed socket
    assert "with socket.socket(" in inspect.getsource(sync_api._lan_ips)


# =================================================================== Slice 7: Code Review Hardening Regressions
def test_code_review_regressions_sympy_dos_perm_deny_operator_strptime_esm_fs_and_fork(client, tmp_path, monkeypatch):
    """Regression proofs for every independent two-axis code review finding:
    1. safe_sympy_expr blocks Pow(2, 10000000), chained ((2**200)**200)**200, huge eye/zeros/ones & Float/N precision.
    2. permissions.evaluate_permission still enforces wildcard deny/ask rules even when shell chaining is appended.
    3. Remote Python sandbox allows datetime.strptime / time.strptime AND blocks operator.attrgetter / methodcaller escapes.
    4. Remote Node/TS sandbox exposes only safeFs on ESM `import fs from 'fs'` AND catches comment-separated `from/*a*/'os'`.
    5. sessions.fork_session handles planner.list_goals() failure without NameError.
    """
    from app.harness import code_runner, permissions, project_workspace, sessions, tools
    from app.learn import planner

    # 1) SymPy DoS caps (Pow, chained powers, matrix dims, precision)
    for dos_expr in (
        "Pow(2, 10000000)",
        "((2**200)**200)**200",
        "eye(1000)",
        "zeros(100, 100)",
        "ones(50, 50)",
        "Float(1, 5000)",
        "N(pi, 5000)",
    ):
        with pytest.raises(ValueError):
            tools.safe_sympy_expr(dos_expr)
    assert tools.safe_sympy_expr("eye(3)").shape == (3, 3)

    # 2) Wildcard deny/ask rules MUST NOT be bypassed by appending `; true` or `| cat`
    proj = tmp_path / "proj_rev7"
    proj.mkdir()
    sess = sessions.create_session(title="Review7", mode="project")
    project_workspace.bind_project(str(proj), teach_mode="co_build", session_id=sess["id"])
    permissions.save_rules([{"pattern": "run_project_check(pytest*)", "action": "deny", "note": "block pytest"}])
    try:
        pol_plain, _, _ = permissions.evaluate_permission(
            "run_project_check", {"command": "pytest -q"}, mode="project", session_id=sess["id"], base_policy="auto"
        )
        pol_chained, _, _ = permissions.evaluate_permission(
            "run_project_check", {"command": "pytest -q; true"}, mode="project", session_id=sess["id"], base_policy="auto"
        )
        assert pol_plain == "deny"
        assert pol_chained == "deny", "Wildcard deny rule was bypassed by appending `; true`!"
    finally:
        permissions.save_rules([])

    # 3) Remote Python sandbox: datetime.strptime works, operator.attrgetter / methodcaller blocked
    ok_dt = code_runner.run_remote_code_sandbox(
        "python",
        "import datetime, time\nd = datetime.datetime.strptime('2026-12-13', '%Y-%m-%d')\nprint(d.year, d.month, d.day)\n",
    )
    assert ok_dt["ok"] is True, ok_dt
    assert ok_dt["stdout"].strip() == "2026 12 13"

    for op_escape in (
        "import operator\nprint(operator.attrgetter('__class__')(()))\n",
        "from operator import attrgetter\nprint(attrgetter('__class__')(()))\n",
        "import operator\nprint(operator.methodcaller('__repr__')(1))\n",
    ):
        with pytest.raises(code_runner.RemoteSandboxViolationError):
            code_runner.run_remote_code_sandbox("python", op_escape)

    # 4) Remote Node/TS sandbox: ESM fs exposes ONLY safeFs (readFileSync) & comment-separated import blocked
    ts_fs_keys = code_runner.run_remote_code_sandbox(
        "typescript",
        "import fs from 'fs';\nconsole.log(Object.keys(fs).join(','));\n",
    )
    assert ts_fs_keys["ok"] is True, ts_fs_keys
    assert ts_fs_keys["stdout"].strip() == "readFileSync"

    with pytest.raises(code_runner.RemoteSandboxViolationError):
        code_runner.run_remote_code_sandbox("typescript", "import * as x from/*bypass*/'os'; console.log(x);")

    # 5) sessions.fork_session falls back cleanly without NameError if list_goals raises
    s_src = sessions.create_session(title="ForkSource", mode="chat", topic="信号与系统")
    monkeypatch.setattr(planner, "list_goals", lambda **_kw: (_ for _ in ()).throw(RuntimeError("goal boom")))
    forked = sessions.fork_session(s_src["id"], title="ForkChild")
    assert forked is not None and forked["title"] == "ForkChild"






