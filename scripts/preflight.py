"""KnowWeave v6.0 零端口冲突自动化预检门禁（Preflight Gate）。

用法：
  backend\\.venv\\Scripts\\python.exe scripts\\preflight.py
  backend\\.venv\\Scripts\\python.exe scripts\\preflight.py --fast   # 跳过全量 pytest，仅跑秒级静态/哈希/评测门禁

门禁约束（对齐 AGENTS.md 与 G-11 / G-15）：
- 绝不触碰或占用本机 8765（正式运行端口）与 8767（保留端口）；
- 校验仓库无密钥/私有数据库/编译二进制/构建机绝对路径泄漏；
- 自动同步并校验 frontend/ 与 mobile/www/ SHA-256 零漂移；
- 校验全部前端与构建脚本 ES Module 语法（node --check）；
- 校验前端与提示词零彩色系统 Emoji；
- 跑通 Agent Harness 离线确定性评测集（eval_suite）与全量隔离 pytest（零 PySocks 缺失告警）。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"
MOBILE_WWW_DIR = ROOT / "mobile" / "www"
SYNC_SCRIPT = ROOT / "mobile" / "scripts" / "sync_web.mjs"

FORBIDDEN_EXTS = {".sqlite", ".sqlite3", ".db", ".exe", ".dll", ".apk", ".aab", ".jks", ".keystore", ".pem", ".key"}
FORBIDDEN_NAMES = {"secrets.json", ".env"}
SECRET_RE = re.compile(r"(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z\-_]{30,})")
LEAKED_PATH_RE = re.compile(r"/workspace/kw-supervise", re.IGNORECASE)
# 彩色系统 Emoji Unicode 区间（保留几何与数学单色符号 U+2000..U+2BFF）
COLOR_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\U0001F1E6-\U0001F1FF]")
TEXT_SCAN_EXTS = {".py", ".js", ".mjs", ".css", ".html", ".json", ".yml", ".yaml", ".bat", ".ps1", ".cs"}


def _step(title: str) -> float:
    print(f"\n==> {title}", flush=True)
    return time.perf_counter()


def _ok(t0: float, detail: str = "") -> None:
    ms = int((time.perf_counter() - t0) * 1000)
    suffix = f" ({detail})" if detail else ""
    print(f"    [PASS] {ms}ms{suffix}", flush=True)


def check_repo_hygiene() -> None:
    t0 = _step("1/6 Git 追踪边界、密钥与构建机路径卫生检查")
    res = subprocess.run(
        ["git", "-c", "core.quotepath=false", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    candidates = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    bad_files: list[str] = []
    secret_hits: list[str] = []
    for rel in candidates:
        p = ROOT / rel
        if not p.exists() or not p.is_file():
            continue
        norm = rel.replace("\\", "/")
        if norm.startswith("mobile/www/") or norm.startswith("mobile/android/app/src/main/assets/public/"):
            bad_files.append(f"derived-bundle-tracked:{norm}")
            continue
        if p.name in FORBIDDEN_NAMES or p.suffix.lower() in FORBIDDEN_EXTS:
            bad_files.append(norm)
            continue
        if p.suffix.lower() in TEXT_SCAN_EXTS and not norm.startswith("frontend/vendor/"):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if SECRET_RE.search(txt):
                secret_hits.append(f"secret-pattern:{norm}")
            if norm != "scripts/preflight.py" and LEAKED_PATH_RE.search(txt):
                secret_hits.append(f"leaked-machine-path:{norm}")
    if bad_files or secret_hits:
        raise SystemExit(f"[FAIL] Hygiene violations: {bad_files + secret_hits}")
    _ok(t0, f"audited {len(candidates)} clean repo files")


def check_mobile_web_parity() -> None:
    t0 = _step("2/6 双端 Web 静态资产同步与 SHA-256 零漂移检查")
    subprocess.run(["node", str(SYNC_SCRIPT)], cwd=ROOT, check=True, capture_output=True, text=True)
    skip = {"FRONTEND_SPEC.md"}
    fe_files = {
        p.relative_to(FRONTEND_DIR).as_posix(): p
        for p in FRONTEND_DIR.rglob("*")
        if p.is_file() and p.name not in skip
    }
    mw_files = {p.relative_to(MOBILE_WWW_DIR).as_posix(): p for p in MOBILE_WWW_DIR.rglob("*") if p.is_file()}
    if set(fe_files) != set(mw_files):
        only_fe = sorted(set(fe_files) - set(mw_files))
        only_mw = sorted(set(mw_files) - set(fe_files))
        raise SystemExit(f"[FAIL] File set mismatch: only_fe={only_fe}, only_mw={only_mw}")
    drifted: list[str] = []
    for rel, fp in sorted(fe_files.items()):
        b1 = fp.read_bytes()
        b2 = mw_files[rel].read_bytes()
        if rel == "index.html":
            b1 = b1.decode("utf-8").replace("/assets/", "./").encode("utf-8")
        if hashlib.sha256(b1).hexdigest() != hashlib.sha256(b2).hexdigest():
            drifted.append(rel)
    if drifted:
        raise SystemExit(f"[FAIL] SHA-256 drift detected in: {drifted}")
    _ok(t0, f"{len(fe_files)} files SHA-256 identical")


def check_js_syntax() -> None:
    t0 = _step("3/6 零构建 ES Modules 语法检查 (node --check)")
    targets = list((FRONTEND_DIR / "js").rglob("*.js")) + list((ROOT / "mobile" / "scripts").rglob("*.mjs"))
    failed: list[str] = []
    for f in sorted(targets):
        r = subprocess.run(["node", "--check", str(f)], cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            failed.append(f"{f.relative_to(ROOT).as_posix()}: {r.stderr.strip()}")
    if failed:
        raise SystemExit("[FAIL] JS syntax errors:\n" + "\n".join(failed))
    _ok(t0, f"{len(targets)} modules valid")


def check_zero_color_emoji() -> None:
    t0 = _step("4/6 界面与提示词零彩色系统 Emoji 静态门禁")
    scan_paths = (
        [FRONTEND_DIR / "index.html"]
        + list((FRONTEND_DIR / "js").rglob("*.js"))
        + list((FRONTEND_DIR / "css").rglob("*.css"))
        + list((ROOT / "backend" / "app" / "harness").rglob("*.py"))
    )
    hits: list[str] = []
    for p in sorted(scan_paths):
        if not p.exists():
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        m = COLOR_EMOJI_RE.search(txt)
        if m:
            hits.append(f"{p.relative_to(ROOT).as_posix()} (U+{ord(m.group(0)):04X})")
    if hits:
        raise SystemExit(f"[FAIL] Colorful system Emoji found: {hits}")
    _ok(t0, f"{len(scan_paths)} UI/harness files clean")


def check_eval_suite() -> None:
    t0 = _step("5/6 Agent Harness 离线确定性评测集 (eval_suite)")
    with tempfile.TemporaryDirectory(prefix="kw-preflight-eval-") as td:
        td_path = pathlib.Path(td)
        env = {
            **os.environ,
            "PYTHONPATH": str(ROOT / "backend"),
            "KW_TESTING": "1",
            "KW_DATA": str(td_path / "data"),
            "KW_VAULT": str(td_path / "vault"),
            "NO_PROXY": "127.0.0.1,localhost",
            "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring",
        }
        r = subprocess.run(
            [sys.executable, "-m", "app.harness.eval_suite"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    if r.returncode != 0:
        raise SystemExit(f"[FAIL] eval_suite exited {r.returncode}:\n{r.stdout}\n{r.stderr}")
    _ok(t0, "deterministic harness cases passed")


def check_pytest() -> None:
    t0 = _step("6/6 后端隔离全量回归测试 (pytest, 零 PySocks 缺失告警)")
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "backend"),
        "KW_TESTING": "1",
        "NO_PROXY": "127.0.0.1,localhost",
    }
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(ROOT / "backend" / "tests"),
            "-q",
            "-W",
            "error::urllib3.exceptions.DependencyWarning",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if r.returncode != 0:
        raise SystemExit(f"[FAIL] pytest failed:\n{r.stdout}\n{r.stderr}")
    summary = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()][-1]
    _ok(t0, summary)


def main() -> None:
    ap = argparse.ArgumentParser(description="KnowWeave preflight verification gate")
    ap.add_argument("--fast", action="store_true", help="Skip full pytest run")
    args = ap.parse_args()

    t_all = time.perf_counter()
    check_repo_hygiene()
    check_mobile_web_parity()
    check_js_syntax()
    check_zero_color_emoji()
    check_eval_suite()
    if not args.fast:
        check_pytest()
    total_s = round(time.perf_counter() - t_all, 2)
    print(f"\n[PREFLIGHT OK] All KnowWeave release gates passed in {total_s}s.", flush=True)


if __name__ == "__main__":
    main()
