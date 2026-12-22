"""KnowWeave v6.0 零端口冲突四层公开发版自动化总门禁（Four-Layer Release Preflight Gate）。

用法：
  backend\\.venv\\Scripts\\python.exe scripts\\preflight.py                # 一次性完整跑通全部四层门禁
  backend\\.venv\\Scripts\\python.exe scripts\\preflight.py --fast         # 跳过全量 pytest 与无头浏览器，仅跑静态/DB/评测门禁
  backend\\.venv\\Scripts\\python.exe scripts\\preflight.py --check-only   # 仅校验 frontend/ <-> mobile/www/ SHA-256 零漂移，不修改工作树

四层门禁（对齐 AGENTS.md、Ticket 26、Audit Pass 1 与 /correct 确定性护栏）：
- Layer 1 (后端与数据库完整性): 隔离 SQLite 迁移 + PRAGMA quick_check == 'ok' + 全量隔离 pytest（零 PySocks 告警，透传 KW_INSIDE_PREFLIGHT=1）；
- Layer 2 (Agent Harness 离线评测): 隔离运行 eval_suite（>= 28 项确定性评测 100% 通过）；
- Layer 3 (静态契约与资产卫生):
  - 3A: Git 追踪边界、广谱密钥（sk-/gh[opsu]_/AIza/AKIA/PEM）、本机/桌面路径（含 .md）与 .gitignore 源码可见性；
  - 3B: frontend/ <-> mobile/www/ (与 Android assets/public) SHA-256 零漂移（支持 --check-only 零写入检查）；
  - 3C: ES Modules `node --input-type=module --check` + 字符串/模板脱敏后静态 import/re-export 完整性校验；
  - 3D: OpenAPI <-> 前端注释剥离后多行 api.* / streamTurn / fetch(top-level method) / api.js 离线缓存路由契约校验；
  - 3E: 全量 CSS 递归发现、多行/内联/DOM backdrop-filter 零生效、零业务 !important、零未分层规则、零未定义 var(--*)、z-index token 护栏、零 <input type="color"> / #mobileTabbar；
  - 3F: 3F-1 零彩色系统 Emoji + 3F-2 前端 XSS/TreeWalker/原生凭据 Fail-Closed 静态安全护栏；
  - 3G: 冻结文件 i18n_phrases.js SHA-256 锁定 + 全后端 AST（含局部字符串变量）零硬编码 CJK 异常/HTTP/SSE + 前后端 ERR_* 100% 双语对齐；
  - 3H: Android minSdk 23+、零 b64: 回退、白名单制 network_security_config.xml 与 Fail-Closed 签名配置；
  - 3I: 后端 AST 架构护栏（3I-1 禁止硬编码 backend/data|vault 与 `Path(__file__)` 祖先路径、3I-2 单一出网网关 `net_guard.safe_request` 含别名解析与 `providers/` 约束、3I-3 零裸 except/`contextlib.suppress`/静默吞错棘轮、3I-4 禁止 `date.today()`/`datetime.today()` 墙钟漂移）。
- Layer 4 (双视口无头浏览器冒烟): 隔离随机高端口 (>=18765，绝不触碰 8765/8767) 在桌面 (1280x800) 与手机 (360x780)
  双视口走通全部 7 项一级目的地核心交互 + 英文界面 (?lang=en) 零 CJK UI 壳检查，零控制台报错、零页面异常、零请求失败、零 HTTP>=400、零横向溢出。
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import pathlib
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"
MOBILE_WWW_DIR = ROOT / "mobile" / "www"
MOBILE_ANDROID_PUBLIC_DIR = ROOT / "mobile" / "android" / "app" / "src" / "main" / "assets" / "public"
SYNC_SCRIPT = ROOT / "mobile" / "scripts" / "sync_web.mjs"
CORE_CSS_FILES = ("tokens.css", "app.css", "spiro.css", "skins.css")
ALLOWED_REDUCED_MOTION_IMPORTANT_PROPS = frozenset(
    {
        "animation-duration",
        "animation-iteration-count",
        "transition-duration",
        "transition",
        "transform",
        "scroll-behavior",
    }
)

FORBIDDEN_EXTS = {
    ".sqlite",
    ".sqlite3",
    ".sqlite-wal",
    ".sqlite-shm",
    ".sqlite3-wal",
    ".sqlite3-shm",
    ".db",
    ".db-wal",
    ".db-shm",
    ".exe",
    ".dll",
    ".apk",
    ".aab",
    ".jks",
    ".keystore",
    ".pem",
    ".key",
}
FORBIDDEN_NAMES = {"secrets.json", "secrets.dpapi", ".env", "keystore.properties"}
MIN_EVAL_CASES = 28

# Broad secret scanner (anchors prevent false positives like "desk-settings-primary4.png")
SECRET_RE = re.compile(
    r"(?:"
    r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}"
    r"|(?<![A-Za-z0-9_])gh[opsu]_[A-Za-z0-9]{20,}"
    r"|(?<![A-Za-z0-9_])AIza[0-9A-Za-z\-_]{30,}"
    r"|(?<![A-Za-z0-9_])AKIA[0-9A-Z]{16}\b"
    r"|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
    r")"
)
# Build-host & personal host path scanner (excludes f-string {var}, synthetic placeholder names Demo/Test/Example/User, & # kw-fixture-path lines)
LEAKED_PATH_RE = re.compile(
    r"(?:/workspace/kw-supervise"  # kw-fixture-path
    r"|[A-Za-z]:[/\\]{1,2}Users[/\\]{1,2}(?!(?:demo|test|example|user|username|yourname)[/\\])[^/\\\s\"'<>`{}]+[/\\]{1,2}"  # kw-fixture-path
    r"|/Users/(?!(?:demo|test|example|user|username|yourname)/)[^/\s\"'<>`{}]+/)",  # kw-fixture-path
    re.IGNORECASE,
)
# 彩色系统 Emoji Unicode 区间（保留几何与数学单色符号 U+2000..U+2BFF）
COLOR_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\U0001F1E6-\U0001F1FF]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
TEXT_SCAN_EXTS = {
    ".py",
    ".js",
    ".mjs",
    ".css",
    ".html",
    ".json",
    ".yml",
    ".yaml",
    ".bat",
    ".ps1",
    ".sh",
    ".txt",
    ".cpp",
    ".h",
    ".cs",
    ".java",
    ".kt",
    ".gradle",
    ".xml",
    ".properties",
    ".toml",
    ".ini",
    ".cfg",
    ".md",
}

# Pinned LF-normalized SHA-256 of frozen frontend/js/i18n_phrases.js
PINNED_I18N_PHRASES_SHA256 = "dbb5da81de67a10cc3cf71942a85f99072af112b77c7477e276a750183287f5c"

# Explicit allowlist for Android cleartext domains in network_security_config.xml
ALLOWED_ANDROID_CLEARTEXT_DOMAINS = frozenset({"localhost", "127.0.0.1", "10.0.2.2", "local", "lan", "home.arpa"})

# Grandfathered legacy offline-cache aliases in frontend/js/api.js (never allow /api/daily or new dead routes!)
_LEGACY_API_OFFLINE_CACHE_ROUTES = frozenset({"/api/learn/due", "/api/memory/items", "/api/memory/inspect"})

# Grandfathered legacy bare z-index entries in [50, 149] (non-increasing ratchet; N >= 150 is strictly 0 everywhere)
_LEGACY_MID_ZINDEX_CEILINGS: dict[tuple[str, int], int] = {
    ("app.css", 65): 1,
    ("app.css", 112): 1,
    ("app.css", 115): 1,
    ("app.css", 116): 1,
    ("app.css", 118): 1,
    ("app.css", 136): 1,
    ("spiro.css", 145): 1,
}

# Zero-tolerance modules for silent `except Exception: pass` (plus every unlisted/new module defaults to 0!)
ZERO_TOLERANCE_SILENT_EXCEPT_MODULES = frozenset(
    {
        "backend/app/db.py",
        "backend/app/config.py",
        "backend/app/net_guard.py",
        "backend/app/crash_bundle.py",
        "backend/app/vault/store.py",
        "backend/app/providers/registry.py",
        "backend/app/api/notes.py",
        "backend/app/api/kb.py",
        "backend/app/api/learn.py",
        "backend/app/harness/checkpoints.py",
        "backend/app/harness/permissions.py",
    }
)

# Strict per-file non-increasing legacy ratchet for existing silent `except Exception: pass` sites
_LEGACY_SILENT_EXCEPT_CEILINGS: dict[str, int] = {
    "backend/app/api/chat.py": 4,
    "backend/app/api/media.py": 1,
    "backend/app/api/memory.py": 1,
    "backend/app/api/sync.py": 10,
    "backend/app/api/system.py": 2,
    "backend/app/harness/agent.py": 10,
    "backend/app/harness/assembler.py": 1,
    "backend/app/harness/code_runner.py": 4,
    "backend/app/harness/context.py": 7,
    "backend/app/harness/diagnostics.py": 1,
    "backend/app/harness/eval_suite.py": 4,
    "backend/app/harness/hooks.py": 2,
    "backend/app/harness/instructions.py": 1,
    "backend/app/harness/mcp_client.py": 4,
    "backend/app/harness/project_workspace.py": 4,
    "backend/app/harness/prompts.py": 4,
    "backend/app/harness/protocol.py": 3,
    "backend/app/harness/seed.py": 1,
    "backend/app/harness/session_end.py": 5,
    "backend/app/harness/sessions.py": 1,
    "backend/app/harness/tools.py": 5,
    "backend/app/harness/web_engine.py": 4,
    "backend/app/main.py": 1,
    "backend/app/mdns_discovery.py": 3,
    "backend/app/media/companion.py": 1,
    "backend/app/memory/strategies.py": 1,
}
# Grandfathered non-increasing ceiling for pre-existing `except Exception: continue` in registry.py
# (pass/.../const/discard/contextlib.suppress in registry.py remains strictly 0!)
_LEGACY_SILENT_CONTINUE_CEILINGS: dict[str, int] = {
    "backend/app/providers/registry.py": 2,
}


def _step(title: str) -> float:
    print(f"\n==> {title}", flush=True)
    return time.perf_counter()


def _ok(t0: float, detail: str = "") -> None:
    ms = int((time.perf_counter() - t0) * 1000)
    suffix = f" ({detail})" if detail else ""
    print(f"    [PASS] {ms}ms{suffix}", flush=True)


def check_gitignore_source_visibility(root: pathlib.Path | None = None) -> dict[str, Any]:
    """Verify `.gitignore` never hides tracked/existing backend/app/ or frontend/{js,css}/ source files."""
    repo_root = (root or ROOT).resolve()
    source_paths: list[str] = []
    for sub in (repo_root / "backend" / "app", repo_root / "frontend" / "js", repo_root / "frontend" / "css"):
        if not sub.exists():
            continue
        for p in sorted(sub.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                source_paths.append(p.relative_to(repo_root).as_posix())
    if not source_paths:
        return {"ok": True, "checked": 0, "ignored": []}
    proc = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin"],
        cwd=repo_root,
        input="\n".join(source_paths) + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode not in (0, 1):
        raise SystemExit(
            f"[FAIL] git check-ignore failed (exit {proc.returncode}): {proc.stderr.strip()}"
        )
    ignored = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if ignored:
        raise SystemExit(
            "[FAIL] .gitignore matches real source files under backend/app/ or frontend/{js,css}/: "
            f"{ignored[:10]} — anchor root-only runtime dirs (e.g., use '/vault/' instead of bare 'vault/' in .gitignore)"
        )
    return {"ok": True, "checked": len(source_paths), "ignored": []}


def check_repo_hygiene(
    scan_root: pathlib.Path | None = None,
    file_list: list[str] | None = None,
    *,
    check_gitignore: bool = True,
) -> dict[str, Any]:
    t0 = _step("Layer 3A: Git 追踪边界、广谱密钥、本机路径（含 .md）与 .gitignore 源码可见性检查")
    repo_root = (scan_root or ROOT).resolve()
    if file_list is not None:
        candidates = list(file_list)
    elif scan_root is None:
        res = subprocess.run(
            ["git", "-c", "core.quotepath=false", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        candidates = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    else:
        candidates = [
            p.relative_to(repo_root).as_posix()
            for p in sorted(repo_root.rglob("*"))
            if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts
        ]

    bad_files: list[str] = []
    secret_hits: list[str] = []
    for rel in candidates:
        p = repo_root / rel
        if not p.exists() or not p.is_file():
            continue
        norm = rel.replace("\\", "/")
        if norm.startswith("mobile/www/") or norm.startswith("mobile/android/app/src/main/assets/public/"):
            bad_files.append(f"derived-bundle-tracked:{norm}")
            continue
        if (
            p.name in FORBIDDEN_NAMES
            or (p.name.startswith(".env") and p.name != ".env.example")
            or p.suffix.lower() in FORBIDDEN_EXTS
        ):
            bad_files.append(norm)
            continue
        if (p.suffix.lower() in TEXT_SCAN_EXTS or norm.startswith(".githooks/")) and not norm.startswith("frontend/vendor/"):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for ln_no, ln in enumerate(txt.splitlines(), 1):
                if SECRET_RE.search(ln):
                    secret_hits.append(
                        f"secret-pattern:{norm}:{ln_no} (remove literal credentials; use runtime concat in tests or OS keystore in production)"
                    )
                    break
            for ln_no, ln in enumerate(txt.splitlines(), 1):
                if "# kw-fixture-path" in ln:
                    continue
                if LEAKED_PATH_RE.search(ln):
                    secret_hits.append(
                        f"leaked-machine-path:{norm}:{ln_no} (replace personal/build-host path with <REPO_ROOT> or relative path)"
                    )
                    break

    if bad_files or secret_hits:
        raise SystemExit(f"[FAIL] Layer 3A Hygiene violations ({len(bad_files) + len(secret_hits)}):\n" + "\n".join((bad_files + secret_hits)[:20]))

    gi_res = {"ok": True, "checked": 0, "ignored": []}
    if check_gitignore and (scan_root is None or (repo_root / ".git").exists()):
        gi_res = check_gitignore_source_visibility(repo_root)

    _ok(t0, f"audited {len(candidates)} clean repo files, .gitignore verified against {gi_res['checked']} sources")
    return {"ok": True, "audited_files": len(candidates), "gitignore_checked": gi_res["checked"]}


def check_mobile_web_parity(
    check_only: bool = False,
    *,
    frontend_dir: pathlib.Path | None = None,
    mobile_www_dir: pathlib.Path | None = None,
    android_public_dir: pathlib.Path | None = None,
) -> dict[str, Any]:
    mode_tag = "只读 --check-only " if check_only else "同步与 "
    t0 = _step(f"Layer 3B: 双端 Web 静态资产{mode_tag}SHA-256 零漂移检查")
    fe_dir = (frontend_dir or FRONTEND_DIR).resolve()
    mw_dir = (mobile_www_dir or MOBILE_WWW_DIR).resolve()
    ap_dir = (android_public_dir if android_public_dir is not None else (MOBILE_ANDROID_PUBLIC_DIR if frontend_dir is None else None))

    if not check_only and frontend_dir is None and mobile_www_dir is None:
        subprocess.run(["node", str(SYNC_SCRIPT)], cwd=ROOT, check=True, capture_output=True, text=True)

    if not mw_dir.exists():
        raise SystemExit(
            f"[FAIL] Missing derived mobile web bundle at {mw_dir} — run `node mobile/scripts/sync_web.mjs` to resync frontend/ -> mobile/www/"
        )

    skip = {"FRONTEND_SPEC.md"}
    fe_files = {
        p.relative_to(fe_dir).as_posix(): p
        for p in fe_dir.rglob("*")
        if p.is_file() and p.name not in skip
    }
    mw_files = {p.relative_to(mw_dir).as_posix(): p for p in mw_dir.rglob("*") if p.is_file()}
    if set(fe_files) != set(mw_files):
        only_fe = sorted(set(fe_files) - set(mw_files))
        only_mw = sorted(set(mw_files) - set(fe_files))
        raise SystemExit(
            f"[FAIL] frontend/ <-> mobile/www/ file set mismatch (only_fe={only_fe[:10]}, only_mw={only_mw[:10]}) "
            "— run `node mobile/scripts/sync_web.mjs` to resync"
        )
    drifted: list[str] = []
    for rel, fp in sorted(fe_files.items()):
        b1 = fp.read_bytes()
        b2 = mw_files[rel].read_bytes()
        if rel == "index.html":
            b1 = b1.decode("utf-8").replace("/assets/", "./").encode("utf-8")
        if hashlib.sha256(b1).hexdigest() != hashlib.sha256(b2).hexdigest():
            drifted.append(rel)
    if drifted:
        raise SystemExit(
            f"[FAIL] SHA-256 drift detected between frontend/ and mobile/www/ in: {drifted[:15]} "
            "— run `node mobile/scripts/sync_web.mjs` to resync"
        )
    android_checked = 0
    if ap_dir is not None and ap_dir.exists():
        android_drifted: list[str] = []
        cap_runtime_files = {"cordova.js", "cordova_plugins.js", "capacitor-runtime.js"}
        ap_files = {
            p.relative_to(ap_dir).as_posix(): p
            for p in ap_dir.rglob("*")
            if p.is_file()
        }
        stray_ap = sorted(set(ap_files) - set(mw_files) - cap_runtime_files)
        for rel in stray_ap:
            android_drifted.append(f"stray:{rel}")
        for rel, fp in sorted(mw_files.items()):
            ap = ap_files.get(rel)
            if ap is None:
                android_drifted.append(f"missing:{rel}")
                continue
            if hashlib.sha256(fp.read_bytes()).hexdigest() != hashlib.sha256(ap.read_bytes()).hexdigest():
                android_drifted.append(rel)
            android_checked += 1
        if android_drifted:
            raise SystemExit(
                f"[FAIL] SHA-256 drift between mobile/www and android assets/public: {android_drifted[:15]} "
                "— run `node mobile/scripts/sync_web.mjs` to resync"
            )
    extra = f" + {android_checked} android assets/public identical" if android_checked else ""
    _ok(t0, f"{len(fe_files)} files SHA-256 identical{extra}")
    return {"ok": True, "checked_files": len(fe_files), "android_checked": android_checked, "check_only": check_only}


_JS_REGEX_PREV_CHARS = frozenset({"", "(", "[", "{", ",", ";", ":", "=", "!", "&", "|", "?", "+", "-", "*", "%", "^", "~", "<", ">"})
_JS_REGEX_PREV_KEYWORDS = frozenset(
    {"return", "case", "throw", "in", "of", "typeof", "void", "delete", "await", "yield", "else", "do", "new"}
)


def _strip_js_comments_preserve_strings(src: str) -> str:
    """Strip // and /* */ comments from JS while accurately preserving quotes, template `${...}`, regex literals, and newlines."""
    out: list[str] = []
    i = 0
    n = len(src)
    mode = "code"  # "code" | "str" | "tpl" | "regex"
    str_quote = ""
    regex_in_class = False
    tpl_brace_stack: list[int] = []
    prev_sig = ""
    prev_word = ""

    while i < n:
        ch = src[i]

        if mode == "str":
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(src[i + 1])
                i += 2
                continue
            if ch == str_quote or ch == "\n":
                mode = "code"
                prev_sig = ")"
                prev_word = ""
            i += 1
            continue

        if mode == "tpl":
            if ch == "\\" and i + 1 < n:
                out.append(ch)
                out.append(src[i + 1])
                i += 2
                continue
            if ch == "`":
                out.append(ch)
                mode = "code"
                prev_sig = ")"
                prev_word = ""
                i += 1
                continue
            if ch == "$" and i + 1 < n and src[i + 1] == "{":
                out.append("${")
                tpl_brace_stack.append(1)
                mode = "code"
                prev_sig = "{"
                prev_word = ""
                i += 2
                continue
            out.append(ch)
            i += 1
            continue

        if mode == "regex":
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(src[i + 1])
                i += 2
                continue
            if ch == "[":
                regex_in_class = True
            elif ch == "]":
                regex_in_class = False
            elif (ch == "/" and not regex_in_class) or ch == "\n":
                mode = "code"
                regex_in_class = False
                prev_sig = ")"
                prev_word = ""
            i += 1
            continue

        # mode == "code"
        if ch in ('"', "'"):
            mode = "str"
            str_quote = ch
            out.append(ch)
            i += 1
            continue

        if ch == "`":
            mode = "tpl"
            out.append(ch)
            i += 1
            continue

        if ch == "/" and i + 1 < n and src[i + 1] == "/":
            i += 2
            while i < n and src[i] != "\n":
                i += 1
            continue

        if ch == "/" and i + 1 < n and src[i + 1] == "*":
            i += 2
            while i < n and not (src[i] == "*" and i + 1 < n and src[i + 1] == "/"):
                if src[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
            continue

        if ch == "/" and (prev_sig in _JS_REGEX_PREV_CHARS or prev_word in _JS_REGEX_PREV_KEYWORDS):
            # Look ahead on current line to verify a closing `/` exists before treating as regex literal
            j = i + 1
            in_cc = False
            found_close = False
            while j < n and src[j] != "\n":
                c2 = src[j]
                if c2 == "\\" and j + 1 < n:
                    j += 2
                    continue
                if c2 == "[":
                    in_cc = True
                elif c2 == "]":
                    in_cc = False
                elif c2 == "/" and not in_cc:
                    found_close = True
                    break
                j += 1
            if found_close:
                mode = "regex"
                regex_in_class = False
                out.append(ch)
                i += 1
                continue

        if ch == "{" and tpl_brace_stack:
            tpl_brace_stack[-1] += 1
        elif ch == "}" and tpl_brace_stack:
            tpl_brace_stack[-1] -= 1
            if tpl_brace_stack[-1] == 0:
                tpl_brace_stack.pop()
                out.append(ch)
                mode = "tpl"
                i += 1
                continue

        out.append(ch)
        if ch.isalpha() or ch in ("_", "$"):
            w_start = i
            i += 1
            while i < n and (src[i].isalnum() or src[i] in ("_", "$")):
                out.append(src[i])
                i += 1
            prev_word = src[w_start:i]
            prev_sig = "ID"
            continue
        if not ch.isspace():
            prev_sig = ch
            prev_word = ""
        i += 1

    return "".join(out)


def _mask_js_literals_preserve_layout(cleaned_src: str) -> str:
    """Mask contents of JS strings, template literals, and regex literals with spaces while preserving exact indices & newlines."""
    out: list[str] = []
    i = 0
    n = len(cleaned_src)
    mode = "code"  # "code" | "str" | "tpl" | "regex"
    str_quote = ""
    regex_in_class = False
    tpl_brace_stack: list[int] = []
    prev_sig = ""
    prev_word = ""

    while i < n:
        ch = cleaned_src[i]

        if mode == "str":
            if ch == "\\" and i + 1 < n:
                out.append(" ")
                out.append("\n" if cleaned_src[i + 1] == "\n" else " ")
                i += 2
                continue
            if ch == str_quote:
                out.append(" " if tpl_brace_stack else ch)
                mode = "code"
                prev_sig = ")"
                prev_word = ""
                i += 1
                continue
            if ch == "\n":
                out.append("\n")
                mode = "code"
                prev_sig = ")"
                prev_word = ""
                i += 1
                continue
            out.append(" ")
            i += 1
            continue

        if mode == "tpl":
            if ch == "\\" and i + 1 < n:
                out.append(" ")
                out.append("\n" if cleaned_src[i + 1] == "\n" else " ")
                i += 2
                continue
            if ch == "`":
                out.append(ch if not tpl_brace_stack else " ")
                mode = "code"
                prev_sig = ")"
                prev_word = ""
                i += 1
                continue
            if ch == "$" and i + 1 < n and cleaned_src[i + 1] == "{":
                out.append(" ")
                out.append(" ")
                tpl_brace_stack.append(1)
                mode = "code"
                prev_sig = "{"
                prev_word = ""
                i += 2
                continue
            out.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        if mode == "regex":
            if ch == "\\" and i + 1 < n:
                out.append(" ")
                out.append("\n" if cleaned_src[i + 1] == "\n" else " ")
                i += 2
                continue
            if ch == "[":
                regex_in_class = True
                out.append(" ")
            elif ch == "]":
                regex_in_class = False
                out.append(" ")
            elif ch == "/" and not regex_in_class:
                out.append(ch if not tpl_brace_stack else " ")
                mode = "code"
                regex_in_class = False
                prev_sig = ")"
                prev_word = ""
            elif ch == "\n":
                out.append("\n")
                mode = "code"
                regex_in_class = False
                prev_sig = ")"
                prev_word = ""
            else:
                out.append(" ")
            i += 1
            continue

        # mode == "code" (possibly inside template `${...}` interpolation)
        in_tpl_expr = bool(tpl_brace_stack)
        if ch in ('"', "'"):
            mode = "str"
            str_quote = ch
            out.append(" " if in_tpl_expr else ch)
            i += 1
            continue

        if ch == "`":
            mode = "tpl"
            out.append(" " if in_tpl_expr else ch)
            i += 1
            continue

        if ch == "/" and (prev_sig in _JS_REGEX_PREV_CHARS or prev_word in _JS_REGEX_PREV_KEYWORDS):
            j = i + 1
            in_cc = False
            found_close = False
            while j < n and cleaned_src[j] != "\n":
                c2 = cleaned_src[j]
                if c2 == "\\" and j + 1 < n:
                    j += 2
                    continue
                if c2 == "[":
                    in_cc = True
                elif c2 == "]":
                    in_cc = False
                elif c2 == "/" and not in_cc:
                    found_close = True
                    break
                j += 1
            if found_close:
                mode = "regex"
                regex_in_class = False
                out.append(" " if in_tpl_expr else ch)
                i += 1
                continue

        if ch == "{" and tpl_brace_stack:
            tpl_brace_stack[-1] += 1
            out.append(" ")
            prev_sig = ch
            prev_word = ""
            i += 1
            continue
        if ch == "}" and tpl_brace_stack:
            tpl_brace_stack[-1] -= 1
            out.append(" ")
            if tpl_brace_stack[-1] == 0:
                tpl_brace_stack.pop()
                mode = "tpl"
            else:
                prev_sig = ch
                prev_word = ""
            i += 1
            continue

        if in_tpl_expr:
            out.append("\n" if ch == "\n" else " ")
            if ch.isalpha() or ch in ("_", "$"):
                w_start = i
                i += 1
                while i < n and (cleaned_src[i].isalnum() or cleaned_src[i] in ("_", "$")):
                    out.append(" ")
                    i += 1
                prev_word = cleaned_src[w_start:i]
                prev_sig = "ID"
                continue
            if not ch.isspace():
                prev_sig = ch
                prev_word = ""
            i += 1
            continue

        out.append(ch)
        if ch.isalpha() or ch in ("_", "$"):
            w_start = i
            i += 1
            while i < n and (cleaned_src[i].isalnum() or cleaned_src[i] in ("_", "$")):
                out.append(cleaned_src[i])
                i += 1
            prev_word = cleaned_src[w_start:i]
            prev_sig = "ID"
            continue
        if not ch.isspace():
            prev_sig = ch
            prev_word = ""
        i += 1

    return "".join(out)


def _parse_js_named_exports_from_cleaned(cleaned: str, masked: str) -> tuple[set[str], list[str]]:
    """Return (exported_symbol_names, star_reexport_specifiers) from pre-cleaned & literal-masked ES module text."""
    exported: set[str] = set()
    # Direct declarations: export [async] function[*]|const|let|var|class NAME
    for m in re.finditer(
        r"(?:^|[\n;])\s*export\s+(?:async\s+)?(?:function\*?|const|let|var|class)\s+([A-Za-z_$][A-Za-z0-9_$]*)",
        masked,
    ):
        exported.add(m.group(1))
    # Default export: export default ...
    if re.search(r"(?:^|[\n;])\s*export\s+default\b", masked):
        exported.add("default")
    # Named export lists: export { a, b as c } [from '...']
    for m in re.finditer(r"(?:^|[\n;])\s*export\s*\{([^}]*)\}", masked, flags=re.S):
        for raw_item in m.group(1).split(","):
            item = raw_item.strip()
            if not item:
                continue
            parts = re.split(r"\s+as\s+", item)
            exported.add(parts[-1].strip())
    # Namespace re-exports: export * as ns from '...'
    for m in re.finditer(
        r"(?:^|[\n;])\s*export\s*\*\s+as\s+([A-Za-z_$][A-Za-z0-9_$]*)\s+from\s+(['\"])([^'\"]+)\2",
        masked,
    ):
        exported.add(m.group(1))
    reexports: list[str] = []
    for m in re.finditer(r"""(?:^|[\n;])\s*export\s*\*\s*from\s*(['"])([^'"]+)\1""", masked):
        reexports.append(cleaned[m.start(2) : m.end(2)])
    return exported, reexports


def _parse_js_named_exports(js_text: str) -> tuple[set[str], list[str]]:
    """Return (exported_symbol_names, star_reexport_specifiers) from an ES module (string/template literals masked)."""
    cleaned = _strip_js_comments_preserve_strings(js_text)
    masked = _mask_js_literals_preserve_layout(cleaned)
    return _parse_js_named_exports_from_cleaned(cleaned, masked)


def check_esm_import_export_integrity(js_dir: pathlib.Path | None = None) -> dict[str, Any]:
    """Statically verify ESM imports (named, default, namespace, side-effect) and re-exports against target modules."""
    target_dir = (js_dir or (FRONTEND_DIR / "js")).resolve()
    js_files = sorted(target_dir.rglob("*.js"))
    exports_map: dict[pathlib.Path, set[str]] = {}
    reexport_map: dict[pathlib.Path, list[str]] = {}
    cleaned_map: dict[pathlib.Path, str] = {}
    masked_map: dict[pathlib.Path, str] = {}

    for f in js_files:
        raw = f.read_text(encoding="utf-8", errors="ignore")
        cleaned = _strip_js_comments_preserve_strings(raw)
        masked = _mask_js_literals_preserve_layout(cleaned)
        fp = f.resolve()
        cleaned_map[fp] = cleaned
        masked_map[fp] = masked
        ex, rxs = _parse_js_named_exports_from_cleaned(cleaned, masked)
        exports_map[fp] = ex
        reexport_map[fp] = rxs

    # Resolve transitive `export * from './...'` (ESM spec: `export *` never propagates `default`)
    for _ in range(5):
        changed = False
        for fp, rxs in reexport_map.items():
            for spec in rxs:
                clean_spec = spec.split("?", 1)[0]
                if clean_spec.startswith("./") or clean_spec.startswith("../"):
                    tgt = (fp.parent / clean_spec).resolve()
                    if tgt in exports_map:
                        before = len(exports_map[fp])
                        exports_map[fp] |= exports_map[tgt] - {"default"}
                        if len(exports_map[fp]) != before:
                            changed = True
        if not changed:
            break

    errors: list[str] = []
    checked_symbols = 0

    def _resolve_local_target(fp: pathlib.Path, raw_spec: str) -> tuple[pathlib.Path, str] | None:
        spec = raw_spec.split("?", 1)[0]
        if not (spec.startswith("./") or spec.startswith("../")):
            return None
        tgt = (fp.parent / spec).resolve()
        try:
            tgt_rel = tgt.relative_to(target_dir).as_posix()
        except ValueError:
            # External vendor bundle (e.g. ../vendor/marked.esm.js)
            return None
        return tgt, tgt_rel

    named_import_re = re.compile(
        r"""(?:^|[\n;])\s*import\s+(?:[A-Za-z_$][A-Za-z0-9_$]*\s*,\s*)?\{([^}]*)\}\s*from\s*(['"])([^'"]+)\2""",
        flags=re.S,
    )
    default_or_ns_import_re = re.compile(
        r"""(?:^|[\n;])\s*import\s+(?:\*\s+as\s+[A-Za-z_$][A-Za-z0-9_$]*|[A-Za-z_$][A-Za-z0-9_$]*(?:\s*,\s*\*\s+as\s+[A-Za-z_$][A-Za-z0-9_$]*)?)\s+from\s*(['"])([^'"]+)\1""",
        flags=re.S,
    )
    side_effect_import_re = re.compile(
        r"""(?:^|[\n;])\s*import\s*(['"])([^'"]+)\1""",
    )
    named_reexport_re = re.compile(
        r"""(?:^|[\n;])\s*export\s*\{([^}]*)\}\s*from\s*(['"])([^'"]+)\2""",
        flags=re.S,
    )
    star_reexport_re = re.compile(
        r"""(?:^|[\n;])\s*export\s*\*(?:\s+as\s+[A-Za-z_$][A-Za-z0-9_$]*)?\s+from\s*(['"])([^'"]+)\1""",
    )

    for f in js_files:
        fp = f.resolve()
        rel = fp.relative_to(target_dir).as_posix()
        cleaned = cleaned_map[fp]
        masked = masked_map[fp]

        for m in named_import_re.finditer(masked):
            raw_spec = cleaned[m.start(3) : m.end(3)]
            resolved = _resolve_local_target(fp, raw_spec)
            if resolved is None:
                continue
            tgt, tgt_rel = resolved
            line_no = masked.count("\n", 0, m.start()) + 1
            if tgt not in exports_map:
                errors.append(f"{rel}:{line_no} imports from missing module '{tgt_rel}' — verify module path")
                continue
            for raw_item in m.group(1).split(","):
                item = raw_item.strip()
                if not item:
                    continue
                sym = re.split(r"\s+as\s+", item)[0].strip()
                checked_symbols += 1
                if sym not in exports_map[tgt]:
                    errors.append(
                        f"{rel}:{line_no} imports '{sym}' which is not exported by '{tgt_rel}' "
                        f"— add `export` for '{sym}' in {tgt_rel} or fix the import"
                    )

        for m in default_or_ns_import_re.finditer(masked):
            raw_spec = cleaned[m.start(2) : m.end(2)]
            resolved = _resolve_local_target(fp, raw_spec)
            if resolved is None:
                continue
            tgt, tgt_rel = resolved
            line_no = masked.count("\n", 0, m.start()) + 1
            if tgt not in exports_map:
                errors.append(f"{rel}:{line_no} imports from missing module '{tgt_rel}' — verify module path")

        for m in side_effect_import_re.finditer(masked):
            raw_spec = cleaned[m.start(2) : m.end(2)]
            resolved = _resolve_local_target(fp, raw_spec)
            if resolved is None:
                continue
            tgt, tgt_rel = resolved
            line_no = masked.count("\n", 0, m.start()) + 1
            if tgt not in exports_map:
                errors.append(f"{rel}:{line_no} side-effect import from missing module '{tgt_rel}' — verify module path")

        for m in named_reexport_re.finditer(masked):
            raw_spec = cleaned[m.start(3) : m.end(3)]
            resolved = _resolve_local_target(fp, raw_spec)
            if resolved is None:
                continue
            tgt, tgt_rel = resolved
            line_no = masked.count("\n", 0, m.start()) + 1
            if tgt not in exports_map:
                errors.append(f"{rel}:{line_no} re-exports from missing module '{tgt_rel}' — verify module path")
                continue
            for raw_item in m.group(1).split(","):
                item = raw_item.strip()
                if not item:
                    continue
                sym = re.split(r"\s+as\s+", item)[0].strip()
                checked_symbols += 1
                if sym not in exports_map[tgt]:
                    errors.append(
                        f"{rel}:{line_no} re-exports '{sym}' which is not exported by '{tgt_rel}' "
                        f"— add `export` for '{sym}' in {tgt_rel} or fix the re-export"
                    )

        for m in star_reexport_re.finditer(masked):
            raw_spec = cleaned[m.start(2) : m.end(2)]
            resolved = _resolve_local_target(fp, raw_spec)
            if resolved is None:
                continue
            tgt, tgt_rel = resolved
            line_no = masked.count("\n", 0, m.start()) + 1
            if tgt not in exports_map:
                errors.append(f"{rel}:{line_no} re-exports from missing module '{tgt_rel}' — verify module path")

    if errors:
        raise SystemExit(f"[FAIL] Layer 3C Broken ESM imports/re-exports ({len(errors)}):\n" + "\n".join(errors[:20]))
    return {"ok": True, "checked_modules": len(js_files), "checked_symbols": checked_symbols}


def check_js_syntax(js_dir: pathlib.Path | None = None) -> dict[str, Any]:
    t0 = _step("Layer 3C: 零构建 ES Modules 语法 (node --input-type=module --check) 与 import/export 完整性检查")
    if js_dir is not None:
        targets = sorted(js_dir.rglob("*.js"))
    else:
        targets = sorted(list((FRONTEND_DIR / "js").rglob("*.js")) + list((ROOT / "mobile" / "scripts").rglob("*.mjs")))
    failed: list[str] = []
    for f in targets:
        r = subprocess.run(
            ["node", "--input-type=module", "--check"],
            cwd=ROOT,
            input=f.read_text(encoding="utf-8"),
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if r.returncode != 0:
            label = f.name if js_dir is not None else f.relative_to(ROOT).as_posix()
            failed.append(f"{label}: {r.stderr.strip()}")
    if failed:
        raise SystemExit("[FAIL] Layer 3C JS syntax errors:\n" + "\n".join(failed))
    esm_res = check_esm_import_export_integrity(js_dir=js_dir)
    _ok(t0, f"{len(targets)} modules valid, {esm_res['checked_symbols']} ESM named imports verified")
    return {"ok": True, "modules": len(targets), "checked_symbols": esm_res["checked_symbols"]}


def check_zero_color_emoji(scan_paths: list[pathlib.Path] | None = None) -> dict[str, Any]:
    t0 = _step("Layer 3F-1: 界面与提示词零彩色系统 Emoji 静态门禁")
    if scan_paths is None:
        targets = (
            [FRONTEND_DIR / "index.html"]
            + list((FRONTEND_DIR / "js").rglob("*.js"))
            + list((FRONTEND_DIR / "css").rglob("*.css"))
            + list((ROOT / "backend" / "app" / "harness").rglob("*.py"))
        )
    else:
        targets = list(scan_paths)
    hits: list[str] = []
    for p in sorted(targets):
        if not p.exists():
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        m = COLOR_EMOJI_RE.search(txt)
        if m:
            try:
                lbl = p.resolve().relative_to(ROOT).as_posix()
            except ValueError:
                lbl = p.name
            hits.append(f"{lbl} (U+{ord(m.group(0)):04X})")
    if hits:
        raise SystemExit(
            f"[FAIL] Colorful system Emoji found: {hits} — replace with inline monochrome SVG or geometric symbols (U+2000..U+2BFF)"
        )
    _ok(t0, f"{len(targets)} UI/harness files clean")
    return {"ok": True, "checked_files": len(targets)}


def _scan_js_balanced_block_end(cleaned_src: str, open_end: int) -> tuple[int, bool]:
    """Scan comment-stripped JS from right after `{` to matching `}`. Returns (end_pos, closed)."""
    n = len(cleaned_src)
    pos = open_end
    depth = 1
    mode = "code"
    str_quote = ""
    regex_in_class = False
    tpl_stack: list[int] = []
    prev_sig = "{"
    prev_word = ""

    while pos < n and depth > 0:
        ch = cleaned_src[pos]
        if mode == "str":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == str_quote or ch == "\n":
                mode = "code"
                prev_sig = ")"
                prev_word = ""
            pos += 1
            continue
        if mode == "tpl":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == "`":
                mode = "code"
                prev_sig = ")"
                prev_word = ""
                pos += 1
                continue
            if ch == "$" and pos + 1 < n and cleaned_src[pos + 1] == "{":
                tpl_stack.append(1)
                mode = "code"
                prev_sig = "{"
                prev_word = ""
                pos += 2
                continue
            pos += 1
            continue
        if mode == "regex":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == "[":
                regex_in_class = True
            elif ch == "]":
                regex_in_class = False
            elif (ch == "/" and not regex_in_class) or ch == "\n":
                mode = "code"
                regex_in_class = False
                prev_sig = ")"
                prev_word = ""
            pos += 1
            continue

        if ch in ('"', "'"):
            mode = "str"
            str_quote = ch
            pos += 1
            continue
        if ch == "`":
            mode = "tpl"
            pos += 1
            continue
        if ch == "/" and (prev_sig in _JS_REGEX_PREV_CHARS or prev_word in _JS_REGEX_PREV_KEYWORDS):
            j = pos + 1
            in_cc = False
            found_close = False
            while j < n and cleaned_src[j] != "\n":
                c2 = cleaned_src[j]
                if c2 == "\\" and j + 1 < n:
                    j += 2
                    continue
                if c2 == "[":
                    in_cc = True
                elif c2 == "]":
                    in_cc = False
                elif c2 == "/" and not in_cc:
                    found_close = True
                    break
                j += 1
            if found_close:
                mode = "regex"
                regex_in_class = False
                pos += 1
                continue

        if ch == "{":
            if tpl_stack:
                tpl_stack[-1] += 1
            else:
                depth += 1
        elif ch == "}":
            if tpl_stack:
                tpl_stack[-1] -= 1
                if tpl_stack[-1] == 0:
                    tpl_stack.pop()
                    mode = "tpl"
                    pos += 1
                    continue
            else:
                depth -= 1
        if ch.isalpha() or ch in ("_", "$"):
            w_start = pos
            pos += 1
            while pos < n and (cleaned_src[pos].isalnum() or cleaned_src[pos] in ("_", "$")):
                pos += 1
            prev_word = cleaned_src[w_start:pos]
            prev_sig = "ID"
            continue
        if not ch.isspace():
            prev_sig = ch
            prev_word = ""
        pos += 1

    return pos, (depth == 0)


def _extract_js_function_bodies(cleaned_src: str) -> list[tuple[str, int, int, int, str]]:
    """Extract top-level/exported JS function declarations as (name, start_line, body_start, body_end, body_text)."""
    out: list[tuple[str, int, int, int, str]] = []
    fn_re = re.compile(r"(?:^|\n)\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\([^)]*\)\s*\{")
    for m in fn_re.finditer(cleaned_src):
        name = m.group(1)
        start_line = cleaned_src.count("\n", 0, m.start()) + 1
        body_start = m.end()
        body_end, _ = _scan_js_balanced_block_end(cleaned_src, body_start)
        out.append((name, start_line, body_start, body_end, cleaned_src[body_start:body_end]))
    return out


# Enforce @@KWBLANK_ raw .replace( ban in markdown.js (active after TreeWalker migration)
_ENFORCE_KWBLANK_RAW_REPLACE = True


def _split_top_level_js_statements(code: str) -> list[str]:
    """Split comment-stripped JS code into top-level statements, respecting nested braces/parens/brackets and strings."""
    stmts: list[str] = []
    n = len(code)
    pos = 0
    start = 0
    brace_d = 0
    paren_d = 0
    brack_d = 0
    mode = "code"
    str_quote = ""
    regex_in_class = False
    tpl_stack: list[int] = []
    prev_sig = ""
    prev_word = ""

    def _flush(end_idx: int) -> None:
        nonlocal start
        chunk = code[start:end_idx].strip()
        if chunk:
            stmts.append(chunk)
        start = end_idx

    while pos < n:
        ch = code[pos]
        if mode == "str":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == str_quote or ch == "\n":
                mode = "code"
                prev_sig = ")"
                prev_word = ""
            pos += 1
            continue
        if mode == "tpl":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == "`":
                mode = "code"
                prev_sig = ")"
                prev_word = ""
                pos += 1
                continue
            if ch == "$" and pos + 1 < n and code[pos + 1] == "{":
                tpl_stack.append(1)
                mode = "code"
                prev_sig = "{"
                prev_word = ""
                pos += 2
                continue
            pos += 1
            continue
        if mode == "regex":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == "[":
                regex_in_class = True
            elif ch == "]":
                regex_in_class = False
            elif (ch == "/" and not regex_in_class) or ch == "\n":
                mode = "code"
                regex_in_class = False
                prev_sig = ")"
                prev_word = ""
            pos += 1
            continue

        if ch in ('"', "'"):
            mode = "str"
            str_quote = ch
            pos += 1
            continue
        if ch == "`":
            mode = "tpl"
            pos += 1
            continue
        if ch == "/" and (prev_sig in _JS_REGEX_PREV_CHARS or prev_word in _JS_REGEX_PREV_KEYWORDS):
            j = pos + 1
            in_cc = False
            found_close = False
            while j < n and code[j] != "\n":
                c2 = code[j]
                if c2 == "\\" and j + 1 < n:
                    j += 2
                    continue
                if c2 == "[":
                    in_cc = True
                elif c2 == "]":
                    in_cc = False
                elif c2 == "/" and not in_cc:
                    found_close = True
                    break
                j += 1
            if found_close:
                mode = "regex"
                regex_in_class = False
                pos += 1
                continue

        if ch == "{":
            if tpl_stack:
                tpl_stack[-1] += 1
            else:
                brace_d += 1
            prev_sig = ch
            prev_word = ""
            pos += 1
            continue
        if ch == "}":
            if tpl_stack:
                tpl_stack[-1] -= 1
                if tpl_stack[-1] == 0:
                    tpl_stack.pop()
                    mode = "tpl"
                pos += 1
                continue
            brace_d = max(0, brace_d - 1)
            prev_sig = ch
            prev_word = ""
            pos += 1
            if brace_d == 0 and paren_d == 0 and brack_d == 0:
                m_cont = re.match(r"\s*(catch|finally|else)\b", code[pos:])
                if not m_cont:
                    _flush(pos)
            continue
        if ch == "(" and not tpl_stack:
            paren_d += 1
            prev_sig = ch
            prev_word = ""
            pos += 1
            continue
        if ch == ")" and not tpl_stack:
            paren_d = max(0, paren_d - 1)
            prev_sig = ch
            prev_word = ""
            pos += 1
            continue
        if ch == "[" and not tpl_stack:
            brack_d += 1
            prev_sig = ch
            prev_word = ""
            pos += 1
            continue
        if ch == "]" and not tpl_stack:
            brack_d = max(0, brack_d - 1)
            prev_sig = ch
            prev_word = ""
            pos += 1
            continue
        if ch == ";" and not tpl_stack and brace_d == 0 and paren_d == 0 and brack_d == 0:
            prev_sig = ch
            prev_word = ""
            pos += 1
            _flush(pos)
            continue

        if ch.isalpha() or ch in ("_", "$"):
            w_start = pos
            pos += 1
            while pos < n and (code[pos].isalnum() or code[pos] in ("_", "$")):
                pos += 1
            prev_word = code[w_start:pos]
            prev_sig = "ID"
            continue
        if not ch.isspace():
            prev_sig = ch
            prev_word = ""
        pos += 1

    _flush(n)
    return stmts


def _extract_js_call_args(cleaned_src: str, open_paren_end: int) -> tuple[list[str], int]:
    """Extract balanced top-level argument strings starting right after `(`. Returns (args, end_after_close_paren)."""
    n = len(cleaned_src)
    pos = open_paren_end
    arg_start = pos
    args: list[str] = []
    paren_d = 1
    brace_d = 0
    brack_d = 0
    mode = "code"
    str_quote = ""
    regex_in_class = False
    tpl_stack: list[int] = []
    prev_sig = "("
    prev_word = ""

    while pos < n and paren_d > 0:
        ch = cleaned_src[pos]
        if mode == "str":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == str_quote or ch == "\n":
                mode = "code"
                prev_sig = ")"
                prev_word = ""
            pos += 1
            continue
        if mode == "tpl":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == "`":
                mode = "code"
                prev_sig = ")"
                prev_word = ""
                pos += 1
                continue
            if ch == "$" and pos + 1 < n and cleaned_src[pos + 1] == "{":
                tpl_stack.append(1)
                mode = "code"
                prev_sig = "{"
                prev_word = ""
                pos += 2
                continue
            pos += 1
            continue
        if mode == "regex":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == "[":
                regex_in_class = True
            elif ch == "]":
                regex_in_class = False
            elif (ch == "/" and not regex_in_class) or ch == "\n":
                mode = "code"
                regex_in_class = False
                prev_sig = ")"
                prev_word = ""
            pos += 1
            continue

        if ch in ('"', "'"):
            mode = "str"
            str_quote = ch
            pos += 1
            continue
        if ch == "`":
            mode = "tpl"
            pos += 1
            continue
        if ch == "/" and (prev_sig in _JS_REGEX_PREV_CHARS or prev_word in _JS_REGEX_PREV_KEYWORDS):
            j = pos + 1
            in_cc = False
            found_close = False
            while j < n and cleaned_src[j] != "\n":
                c2 = cleaned_src[j]
                if c2 == "\\" and j + 1 < n:
                    j += 2
                    continue
                if c2 == "[":
                    in_cc = True
                elif c2 == "]":
                    in_cc = False
                elif c2 == "/" and not in_cc:
                    found_close = True
                    break
                j += 1
            if found_close:
                mode = "regex"
                regex_in_class = False
                pos += 1
                continue

        if ch == "{":
            if tpl_stack:
                tpl_stack[-1] += 1
            else:
                brace_d += 1
        elif ch == "}":
            if tpl_stack:
                tpl_stack[-1] -= 1
                if tpl_stack[-1] == 0:
                    tpl_stack.pop()
                    mode = "tpl"
                    pos += 1
                    continue
            else:
                brace_d = max(0, brace_d - 1)
        elif ch == "(" and not tpl_stack:
            paren_d += 1
        elif ch == ")" and not tpl_stack:
            paren_d -= 1
            if paren_d == 0:
                seg = cleaned_src[arg_start:pos].strip()
                if seg or args:
                    args.append(seg)
                return args, pos + 1
        elif ch == "[" and not tpl_stack:
            brack_d += 1
        elif ch == "]" and not tpl_stack:
            brack_d = max(0, brack_d - 1)
        elif ch == "," and not tpl_stack and paren_d == 1 and brace_d == 0 and brack_d == 0:
            args.append(cleaned_src[arg_start:pos].strip())
            arg_start = pos + 1

        if ch.isalpha() or ch in ("_", "$"):
            w_start = pos
            pos += 1
            while pos < n and (cleaned_src[pos].isalnum() or cleaned_src[pos] in ("_", "$")):
                pos += 1
            prev_word = cleaned_src[w_start:pos]
            prev_sig = "ID"
            continue
        if not ch.isspace():
            prev_sig = ch
            prev_word = ""
        pos += 1

    return args, pos


def _has_fail_closed_native_shell_guard(pre_body: str) -> bool:
    """Return True iff pre_body contains a TOP-LEVEL CLOSED `if (nativeShell) { ... }` whose final top-level statement is an unconditional `return`."""
    for stmt in _split_top_level_js_statements(pre_body):
        m = re.match(r"^if\s*\(\s*nativeShell\s*\)\s*\{", stmt)
        if not m:
            continue
        end_pos, closed = _scan_js_balanced_block_end(stmt, m.end())
        if not closed:
            continue
        inner = stmt[m.end() : end_pos - 1].strip()
        if not re.search(r"\breturn\s+false\s*;", inner):
            continue
        inner_stmts = _split_top_level_js_statements(inner)
        if inner_stmts and re.match(r"^return\b", inner_stmts[-1]):
            return True
    return False


def _is_keystore_sentinel_setitem(args: list[str]) -> bool:
    """Return True only when localStorage.setItem(k, '__keystore__') writes the non-secret sentinel marker."""
    if len(args) < 2:
        return False
    val = args[1].strip()
    return val in ("'__keystore__'", '"__keystore__"', "`__keystore__`")


def check_layer3_frontend_security_contracts(
    js_dir: pathlib.Path | None = None,
    *,
    index_html_path: pathlib.Path | None = None,
    enforce_kwblank: bool | None = None,
) -> dict[str, Any]:
    """Layer 3F-2: Static frontend XSS & fail-closed native secret guardrails."""
    t0 = _step("Layer 3F-2: 前端 XSS 防护、DOM Text-node TreeWalker 与移动端凭据 Fail-Closed 静态安全门禁")
    target_dir = (js_dir or (FRONTEND_DIR / "js")).resolve()
    check_kwblank = _ENFORCE_KWBLANK_RAW_REPLACE if enforce_kwblank is None else enforce_kwblank
    violations: list[str] = []

    script_plain_re = re.compile(
        r"""<script\b[^>]*\btype\s*=\s*(?:['"]\s*text/plain\s*['"]|text/plain(?=\s|>|/))""",
        re.I,
    )
    slot_raw_replace_re = re.compile(
        r"""\.replace(?:All)?\(\s*(?:/[^/\n]*@@KWSLOT|['"`][^'"`\n]*@@KWSLOT)"""
    )
    slot_regex_var_re = re.compile(
        r"""\b(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*/[^/\n]*@@KWSLOT"""
    )
    kwblank_raw_replace_re = re.compile(
        r"""\.replace(?:All)?\(\s*(?:/[^/\n]*@@KWBLANK_|['"`][^'"`\n]*@@KWBLANK_)"""
    )
    kwblank_regex_var_re = re.compile(
        r"""\b(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*/[^/\n]*@@KWBLANK_"""
    )
    unguarded_store_href_re = re.compile(
        r"""\bhref\s*=\s*(?:["']\s*)?\$\{(?!\s*(?:esc\(\s*)?safeHttpUrl\()[^}]*(?:source_url|license_url|download_url)[^}]*\}"""
    )
    secret_hint_re = re.compile(r"(?:\bsecKey\b|kw_sec_fb_|kw_direct_key|\bbtoa\s*\()")
    secret_var_assign_re = re.compile(
        r"\b(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*[^;\n]*(?:kw_sec_fb_|kw_direct_key|\bbtoa\s*\()"
    )
    ls_setitem_re = re.compile(r"\blocalStorage\s*\.\s*setItem\s*\(")

    def _call_references_secret(call_txt: str, tainted_vars: set[str]) -> bool:
        if secret_hint_re.search(call_txt):
            return True
        for tv in tainted_vars:
            if re.search(rf"\b{re.escape(tv)}\b", call_txt):
                return True
        return False

    # 0) Scan index.html for forbidden <script type="text/plain"> / <script type=text/plain>
    idx_path: pathlib.Path | None = index_html_path
    if idx_path is None:
        if js_dir is None:
            idx_path = FRONTEND_DIR / "index.html"
        elif (target_dir.parent / "index.html").is_file():
            idx_path = target_dir.parent / "index.html"
    if idx_path is not None and idx_path.is_file():
        idx_raw = idx_path.read_text(encoding="utf-8", errors="ignore")
        idx_no_cmt = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), idx_raw, flags=re.S)
        m_idx_sp = script_plain_re.search(idx_no_cmt)
        if m_idx_sp:
            ln = idx_no_cmt.count("\n", 0, m_idx_sp.start()) + 1
            violations.append(
                f"index.html:{ln} forbids `<script type=\"text/plain\">` (HTML breakout XSS risk) — use `<template>` + `esc()` instead"
            )

    js_files = sorted(target_dir.rglob("*.js"))
    for jf in js_files:
        raw = jf.read_text(encoding="utf-8", errors="ignore")
        cleaned = _strip_js_comments_preserve_strings(raw)
        rel = jf.name if js_dir is not None else jf.relative_to(ROOT).as_posix()

        # 1) Ban <script type="text/plain"> / <script type=text/plain> across frontend/js/
        m_sp = script_plain_re.search(cleaned)
        if m_sp:
            ln = cleaned.count("\n", 0, m_sp.start()) + 1
            violations.append(
                f"{rel}:{ln} forbids `<script type=\"text/plain\">` (HTML breakout XSS risk) — use `<template>` + `esc()` instead"
            )

        # 2) Ban raw post-DOMPurify @@KWSLOT (and optionally @@KWBLANK_) .replace/.replaceAll and regex-variable replace in markdown.js
        if jf.name == "markdown.js":
            m_slot = slot_raw_replace_re.search(cleaned)
            if m_slot:
                ln = cleaned.count("\n", 0, m_slot.start()) + 1
                violations.append(
                    f"{rel}:{ln} forbids raw post-DOMPurify `@@KWSLOT` string `.replace`/`.replaceAll` (mXSS risk) "
                    "— expand slots strictly via DOM Text-node `TreeWalker` (`document.createTreeWalker`)"
                )
            for m_rv in slot_regex_var_re.finditer(cleaned):
                vname = m_rv.group(1)
                m_use = re.search(rf"\.replace(?:All)?\(\s*{re.escape(vname)}\b", cleaned)
                if m_use:
                    ln = cleaned.count("\n", 0, m_use.start()) + 1
                    violations.append(
                        f"{rel}:{ln} forbids raw post-DOMPurify `@@KWSLOT` regex variable `{vname}` in `.replace`/`.replaceAll` (mXSS risk) "
                        "— expand slots strictly via DOM Text-node `TreeWalker` (`document.createTreeWalker`)"
                    )
            if check_kwblank:
                m_kb = kwblank_raw_replace_re.search(cleaned)
                if m_kb:
                    ln = cleaned.count("\n", 0, m_kb.start()) + 1
                    violations.append(
                        f"{rel}:{ln} forbids raw post-DOMPurify `@@KWBLANK_` string `.replace`/`.replaceAll` (mXSS risk) "
                        "— expand blanks strictly via DOM Text-node `TreeWalker` (`document.createTreeWalker`)"
                    )
                for m_rv in kwblank_regex_var_re.finditer(cleaned):
                    vname = m_rv.group(1)
                    m_use = re.search(rf"\.replace(?:All)?\(\s*{re.escape(vname)}\b", cleaned)
                    if m_use:
                        ln = cleaned.count("\n", 0, m_use.start()) + 1
                        violations.append(
                            f"{rel}:{ln} forbids raw post-DOMPurify `@@KWBLANK_` regex variable `{vname}` in `.replace`/`.replaceAll` (mXSS risk) "
                            "— expand blanks strictly via DOM Text-node `TreeWalker` (`document.createTreeWalker`)"
                        )
            if "@@KWSLOT" in cleaned and "createTreeWalker" not in cleaned:
                violations.append(
                    f"{rel}: uses `@@KWSLOT` placeholders without DOM Text-node `TreeWalker` (`document.createTreeWalker`)"
                )

        # 3) Ban unguarded localStorage.setItem secret fallbacks in mobile_direct_llm.js (and everywhere else!)
        tainted_secret_vars = set(secret_var_assign_re.findall(cleaned))
        if jf.name == "mobile_direct_llm.js":
            fns = _extract_js_function_bodies(cleaned)
            fn_spans: list[tuple[int, int]] = []
            secret_fn_names = {"saveModelSecretKey", "nativeSecretSet"}
            for fn_name, fn_line, b_start, b_end, body in fns:
                fn_spans.append((b_start, b_end))
                is_secret_fn = fn_name in secret_fn_names
                fn_tainted = set(secret_var_assign_re.findall(body))
                for m_ls in ls_setitem_re.finditer(body):
                    args, end_pos = _extract_js_call_args(body, m_ls.end())
                    call_txt = body[m_ls.start() : end_pos]
                    if _is_keystore_sentinel_setitem(args):
                        continue
                    if not is_secret_fn and not _call_references_secret(call_txt, fn_tainted):
                        continue
                    pre = body[: m_ls.start()]
                    hit_ln = fn_line + body.count("\n", 0, m_ls.start())
                    has_fail_closed_native_guard = _has_fail_closed_native_shell_guard(pre)
                    in_saved_native_fallback = bool(re.search(r"if\s*\(\s*!\s*savedNative\s*\)\s*\{[^}]*$", pre))
                    if (not has_fail_closed_native_guard) or in_saved_native_fallback:
                        violations.append(
                            f"{rel}:{hit_ln} in `{fn_name}`: unguarded `localStorage.setItem` secret fallback "
                            "— native shell must fail-closed via `KnowWeaveNative.setSecret` and unconditionally return without localStorage fallback"
                        )
            # Also catch arrow-function / top-level (outside named function spans) unguarded localStorage secret fallbacks
            for m_ls in ls_setitem_re.finditer(cleaned):
                if any(s <= m_ls.start() < e for s, e in fn_spans):
                    continue
                args, end_pos = _extract_js_call_args(cleaned, m_ls.end())
                call_txt = cleaned[m_ls.start() : end_pos]
                if _is_keystore_sentinel_setitem(args):
                    continue
                if _call_references_secret(call_txt, tainted_secret_vars):
                    ln = cleaned.count("\n", 0, m_ls.start()) + 1
                    violations.append(
                        f"{rel}:{ln} unguarded top-level/arrow `localStorage.setItem` secret fallback "
                        "— use fail-closed `KnowWeaveNative.setSecret`"
                    )
        else:
            for m_ls in ls_setitem_re.finditer(cleaned):
                args, end_pos = _extract_js_call_args(cleaned, m_ls.end())
                call_txt = cleaned[m_ls.start() : end_pos]
                if _is_keystore_sentinel_setitem(args):
                    continue
                if _call_references_secret(call_txt, tainted_secret_vars):
                    ln = cleaned.count("\n", 0, m_ls.start()) + 1
                    violations.append(
                        f"{rel}:{ln} forbids `localStorage.setItem` secret fallback (`secKey`/`kw_sec_fb_`/`kw_direct_key`/`btoa(`) "
                        "— use fail-closed `KnowWeaveNative.setSecret`"
                    )

        # 4) Ban unvalidated href (quoted or unquoted) for source_url / license_url / download_url without safeHttpUrl(
        for m_href in unguarded_store_href_re.finditer(cleaned):
            ln = cleaned.count("\n", 0, m_href.start()) + 1
            violations.append(
                f"{rel}:{ln} unvalidated URL href sink `{m_href.group(0)[:80]}` — wrap URL with `safeHttpUrl(...)` from `frontend/js/ui.js`"
            )

    if violations:
        raise SystemExit(
            f"[FAIL] Layer 3F Frontend security violations ({len(violations)}):\n" + "\n".join(violations[:20])
        )
    _ok(t0, f"{len(js_files)} JS modules passed XSS, TreeWalker, safeHttpUrl & fail-closed secret guards")
    return {"ok": True, "checked_files": len(js_files), "violations": []}


def _strip_css_comments_preserve_newlines(css: str) -> str:
    out: list[str] = []
    i = 0
    n = len(css)
    in_str: str | None = None
    while i < n:
        ch = css[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(css[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and css[i + 1] == "*":
            i += 2
            while i < n and not (css[i] == "*" and i + 1 < n and css[i + 1] == "/"):
                if css[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _find_active_backdrop_filters(css_text: str) -> list[tuple[int, str]]:
    """Scan full comment-stripped text (including multiline declarations!) for active backdrop-filter."""
    cleaned = _strip_css_comments_preserve_newlines(css_text)
    hits: list[tuple[int, str]] = []
    for m in re.finditer(r"(?:^|[;{\s])((?:-webkit-)?backdrop-filter\s*:\s*([^;}]+))", cleaned, flags=re.I | re.S):
        raw_decl = m.group(1)
        val = re.sub(r"!\s*important\b", "", m.group(2), flags=re.I)
        val = " ".join(val.split()).strip().lower()
        if val and val != "none":
            line_no = cleaned.count("\n", 0, m.start(1)) + 1
            hits.append((line_no, " ".join(raw_decl.split())[:120]))
    return hits


def _find_unlayered_css_rules(css_text: str) -> list[tuple[int, str]]:
    """Return top-level CSS rule blocks not wrapped inside @layer (excluding @keyframes/@font-face/@property/@counter-style)."""
    cleaned = _strip_css_comments_preserve_newlines(css_text)
    depth = 0
    in_str: str | None = None
    buf: list[str] = []
    unlayered: list[tuple[int, str]] = []
    line = 1
    stmt_line = 1
    i = 0
    n = len(cleaned)
    allowed_top_at = ("@layer", "@keyframes", "@-webkit-keyframes", "@font-face", "@property", "@counter-style")

    while i < n:
        ch = cleaned[i]
        if ch == "\n":
            line += 1
        if in_str:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                if cleaned[i + 1] == "\n":
                    line += 1
                buf.append(cleaned[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
            if not "".join(buf).strip():
                stmt_line = line
            buf.append(ch)
            i += 1
            continue
        if ch == "{":
            hdr = " ".join("".join(buf).split())
            if depth == 0:
                low = hdr.lower()
                if not any(low.startswith(prefix) for prefix in allowed_top_at):
                    unlayered.append((stmt_line, hdr[:100]))
            depth += 1
            buf = []
            i += 1
            continue
        if ch == "}":
            depth = max(0, depth - 1)
            buf = []
            i += 1
            continue
        if ch == ";" and depth == 0:
            buf = []
            i += 1
            continue
        if not "".join(buf).strip() and not ch.isspace():
            stmt_line = line
        buf.append(ch)
        i += 1
    return unlayered


def _audit_important_declarations(css_text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cleaned = _strip_css_comments_preserve_newlines(css_text)
    n = len(cleaned)
    i = 0
    line = 1
    in_str: str | None = None
    stack: list[str] = []
    buf: list[str] = []
    stmt_line = 1
    business: list[dict[str, Any]] = []
    allowed: list[dict[str, Any]] = []

    def _record(raw_decl: str, decl_line: int) -> None:
        if not re.search(r"!\s*important\b", raw_decl, flags=re.I):
            return
        prop = raw_decl.split(":", 1)[0].strip().lower() if ":" in raw_decl else ""
        layers = [h for h in stack if h.lower().startswith("@layer")]
        medias = [h for h in stack if h.lower().startswith("@media")]
        in_a11y = any(re.match(r"@layer\s+a11y\b", h, flags=re.I) for h in layers)
        in_rm = any(re.search(r"prefers-reduced-motion\s*:\s*reduce", h, flags=re.I) for h in medias)
        item = {"line": decl_line, "prop": prop, "decl": " ".join(raw_decl.split())[:120]}
        if in_a11y and in_rm and prop in ALLOWED_REDUCED_MOTION_IMPORTANT_PROPS:
            allowed.append(item)
        else:
            business.append(item)

    while i < n:
        ch = cleaned[i]
        if ch == "\n":
            line += 1
        if in_str:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                if cleaned[i + 1] == "\n":
                    line += 1
                buf.append(cleaned[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
            if not "".join(buf).strip():
                stmt_line = line
            buf.append(ch)
            i += 1
            continue
        if ch == "{":
            stack.append(" ".join("".join(buf).split()))
            buf = []
            i += 1
            continue
        if ch == ";":
            _record("".join(buf), stmt_line)
            buf = []
            i += 1
            continue
        if ch == "}":
            _record("".join(buf), stmt_line)
            buf = []
            if stack:
                stack.pop()
            i += 1
            continue
        if not "".join(buf).strip() and not ch.isspace():
            stmt_line = line
        buf.append(ch)
        i += 1

    return business, allowed


def _audit_embedded_css_block(
    css_block: str,
    origin: str,
    defined_vars: set[str],
    *,
    blur_hits: list[str],
    biz_hits: list[str],
    unlayered_hits: list[str],
    undef_var_hits: list[str],
    bare_z_hits: list[str],
) -> None:
    """Apply full CSS contract (backdrop-filter, !important, @layer, var(--*), bare z-index>=50) to embedded HTML/JS style blocks."""
    cl = _strip_css_comments_preserve_newlines(css_block)
    for ln, decl in _find_active_backdrop_filters(css_block):
        blur_hits.append(f"{origin}:{ln} {decl}")
    jbiz, jall = _audit_important_declarations(css_block)
    for item in jbiz + jall:
        biz_hits.append(f"{origin}:{item['line']} {item['decl']}")
    for ln, hdr in _find_unlayered_css_rules(css_block):
        unlayered_hits.append(f"{origin}:{ln} `{hdr}` (wrap inside `@layer ...` declared in frontend/css/tokens.css)")
    for m_var in re.finditer(r"var\(\s*(--[A-Za-z0-9_-]+)\s*([,)])", cl):
        vname, delim = m_var.group(1), m_var.group(2)
        if delim == ")" and vname not in defined_vars:
            ln = cl.count("\n", 0, m_var.start()) + 1
            undef_var_hits.append(
                f"{origin}:{ln} undefined `var({vname})` without fallback — define `{vname}` in frontend/css/tokens.css"
            )
    for m_z in re.finditer(r"(?<![A-Za-z0-9_-])z-index\s*:\s*(\d+)\b", cl, flags=re.I):
        z_val = int(m_z.group(1))
        if z_val >= 50:
            ln = cl.count("\n", 0, m_z.start()) + 1
            bare_z_hits.append(
                f"{origin}:{ln} bare `z-index: {z_val}` (>= 50) — use `--z-*` token scale in frontend/css/tokens.css"
            )


def _looks_like_css_text_content(body: str) -> bool:
    """Return True if a JS `.textContent = ...` string contains CSS stylesheet rules/declarations (ignoring `${...}` interpolations)."""
    stripped = re.sub(r"\$\{[^{}]*\}", "", body)
    if re.search(r"(?:@layer\s+[A-Za-z0-9_-]+\s*\{|(?:-webkit-)?backdrop-filter\s*:|!\s*important\b|z-index\s*:\s*\d+)", stripped, re.I):
        return True
    return bool(re.search(r"(?:^|[\n;}])\s*(?:[.#@][A-Za-z0-9_-][^{};]*)\{[^{}]*:[^{}]*;\s*[^{}]*\}", stripped))


def check_layer3_css_contracts(
    css_dir: pathlib.Path | None = None,
    *,
    frontend_dir: pathlib.Path | None = None,
) -> dict[str, Any]:
    t0 = _step("Layer 3E: 全量 CSS 静态契约（多行毛玻璃、!important、@layer、var(--*)、z-index、禁用旧控件）")
    target_css_dir = (css_dir or ((frontend_dir or FRONTEND_DIR) / "css")).resolve()
    fe_root = (frontend_dir or FRONTEND_DIR).resolve()

    for req_name in CORE_CSS_FILES:
        if not (target_css_dir / req_name).is_file():
            raise SystemExit(f"[FAIL] Missing core stylesheet: {target_css_dir / req_name}")

    # Dynamically discover ALL *.css files recursively under target_css_dir
    css_files = sorted(target_css_dir.rglob("*.css"))
    blur_hits: list[str] = []
    biz_hits: list[str] = []
    unlayered_hits: list[str] = []
    undef_var_hits: list[str] = []
    bare_z_hits: list[str] = []
    legacy_ui_hits: list[str] = []
    allowed_counts: dict[str, int] = {}

    # Pass 1: Collect full defined --* token inventory across all stylesheets
    cleaned_css: dict[str, str] = {}
    defined_vars: set[str] = set()
    for fp in css_files:
        rel_css = fp.relative_to(target_css_dir).as_posix()
        txt = fp.read_text(encoding="utf-8")
        cl = _strip_css_comments_preserve_newlines(txt)
        cleaned_css[rel_css] = cl
        for m in re.finditer(r"(--[A-Za-z0-9_-]+)\s*:", cl):
            defined_vars.add(m.group(1))

    # Pass 2: Audit every stylesheet
    mid_z_seen: dict[tuple[str, int], int] = {}
    for fp in css_files:
        name = fp.relative_to(target_css_dir).as_posix()
        txt = fp.read_text(encoding="utf-8")
        cl = cleaned_css[name]

        for ln, decl in _find_active_backdrop_filters(txt):
            blur_hits.append(f"{name}:{ln} {decl}")

        biz, allowed = _audit_important_declarations(txt)
        for item in biz:
            biz_hits.append(f"{name}:{item['line']} {item['decl']}")
        if allowed:
            allowed_counts[name] = len(allowed)

        for ln, hdr in _find_unlayered_css_rules(txt):
            unlayered_hits.append(f"{name}:{ln} `{hdr}` (wrap inside `@layer ...` declared in frontend/css/tokens.css)")

        for m_var in re.finditer(r"var\(\s*(--[A-Za-z0-9_-]+)\s*([,)])", cl):
            vname, delim = m_var.group(1), m_var.group(2)
            if delim == ")" and vname not in defined_vars:
                ln = cl.count("\n", 0, m_var.start()) + 1
                undef_var_hits.append(f"{name}:{ln} undefined `var({vname})` without fallback — define `{vname}` in frontend/css/tokens.css")

        if name != "tokens.css":
            for m_z in re.finditer(r"(?<![A-Za-z0-9_-])z-index\s*:\s*(\d+)\b", cl, flags=re.I):
                z_val = int(m_z.group(1))
                if z_val < 50:
                    continue
                ln = cl.count("\n", 0, m_z.start()) + 1
                if z_val >= 150:
                    bare_z_hits.append(
                        f"{name}:{ln} bare `z-index: {z_val}` (>= 150) — use `--z-*` token scale in frontend/css/tokens.css"
                    )
                else:
                    key = (name, z_val)
                    mid_z_seen[key] = mid_z_seen.get(key, 0) + 1
                    limit = _LEGACY_MID_ZINDEX_CEILINGS.get(key, 0)
                    if mid_z_seen[key] > limit:
                        bare_z_hits.append(
                            f"{name}:{ln} bare `z-index: {z_val}` (>= 50) — use `--z-*` token scale in frontend/css/tokens.css"
                        )

        if "#mobileTabbar" in cl:
            legacy_ui_hits.append(f"{name}: forbidden `#mobileTabbar` — use Spiro radial dial in frontend/js/spiro_floating.js")

    # Pass 3: Scan index.html and ALL JS <style> / *.textContent / inline style / .style.backdropFilter + banned UI elements
    inline_style_attr_re = re.compile(r"""\bstyle\s*=\s*(?:"([^"]*)"|'([^']*)'|`([^`]*)`)""", re.I | re.S)
    dom_backdrop_re = re.compile(
        r"""\.style\.(?:webkit)?[Bb]ackdropFilter\s*=\s*(['"`])([^'"`\n]*)\1"""
        r"""|\.style\.setProperty\(\s*['"`](?:-webkit-)?backdrop-filter['"`]\s*,\s*['"`]([^'"`\n]*)['"`]""",
        re.I,
    )
    style_elem_var_re = re.compile(r"""\b(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*document\.createElement\(\s*['"`]style['"`]\s*\)""")
    tc_assign_re = re.compile(r"""\b([A-Za-z_$][A-Za-z0-9_$]*)\.textContent\s*=\s*(?:`([^`]*)`|"([^"\n]*)"|'([^'\n]*)')""", re.S)

    scan_fe = (css_dir is None) or (frontend_dir is not None)
    if scan_fe:
        idx_path = fe_root / "index.html"
        if idx_path.is_file():
            index_html = idx_path.read_text(encoding="utf-8")
            idx_no_cmt = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), index_html, flags=re.S)
            for ln, decl in _find_active_backdrop_filters(idx_no_cmt):
                blur_hits.append(f"index.html:{ln} {decl}")
            for m_st in re.finditer(r"<style[^>]*>(.*?)</style>", idx_no_cmt, flags=re.S | re.I):
                _audit_embedded_css_block(
                    m_st.group(1),
                    "index.html:<style>",
                    defined_vars,
                    blur_hits=blur_hits,
                    biz_hits=biz_hits,
                    unlayered_hits=unlayered_hits,
                    undef_var_hits=undef_var_hits,
                    bare_z_hits=bare_z_hits,
                )
            if re.search(r"""<input[^>]*type\s*=\s*['"]color['"]""", idx_no_cmt, flags=re.I):
                legacy_ui_hits.append("index.html: forbidden `<input type=\"color\">` — use custom HSV picker in frontend/js/studio_view.js")
            if "#mobileTabbar" in idx_no_cmt or 'id="mobileTabbar"' in idx_no_cmt or "id='mobileTabbar'" in idx_no_cmt:
                legacy_ui_hits.append("index.html: forbidden `#mobileTabbar` — use Spiro radial dial in frontend/js/spiro_floating.js")

        js_root = fe_root / "js"
        if js_root.is_dir():
            for jf in sorted(js_root.rglob("*.js")):
                jtxt = jf.read_text(encoding="utf-8", errors="ignore")
                jclean = _strip_js_comments_preserve_strings(jtxt)
                jrel = jf.relative_to(fe_root).as_posix()
                style_vars = set(style_elem_var_re.findall(jclean))

                for m_st in re.finditer(r"<style[^>]*>(.*?)</style>", jclean, flags=re.S | re.I):
                    _audit_embedded_css_block(
                        m_st.group(1),
                        f"{jrel}:<style>",
                        defined_vars,
                        blur_hits=blur_hits,
                        biz_hits=biz_hits,
                        unlayered_hits=unlayered_hits,
                        undef_var_hits=undef_var_hits,
                        bare_z_hits=bare_z_hits,
                    )
                for m_tc in tc_assign_re.finditer(jclean):
                    vname = m_tc.group(1)
                    body = next((g for g in m_tc.groups()[1:] if g is not None), "")
                    if vname in style_vars or _looks_like_css_text_content(body):
                        _audit_embedded_css_block(
                            body,
                            f"{jrel}:{vname}.textContent",
                            defined_vars,
                            blur_hits=blur_hits,
                            biz_hits=biz_hits,
                            unlayered_hits=unlayered_hits,
                            undef_var_hits=undef_var_hits,
                            bare_z_hits=bare_z_hits,
                        )
                for m_is in inline_style_attr_re.finditer(jclean):
                    attr_val = next((g for g in m_is.groups() if g is not None), "")
                    if "backdrop-filter" in attr_val.lower():
                        ln_base = jclean.count("\n", 0, m_is.start()) + 1
                        for _, decl in _find_active_backdrop_filters(attr_val):
                            blur_hits.append(f"{jrel}:{ln_base} inline style `{decl}`")
                for m_db in dom_backdrop_re.finditer(jclean):
                    raw_val = (m_db.group(2) if m_db.group(2) is not None else m_db.group(3)) or ""
                    norm_val = raw_val.strip().lower()
                    if norm_val and norm_val != "none":
                        ln = jclean.count("\n", 0, m_db.start()) + 1
                        blur_hits.append(f"{jrel}:{ln} DOM backdropFilter=`{raw_val[:80]}`")
                if re.search(r"""<input[^>]*type\s*=\s*['"]color['"]""", jclean, flags=re.I):
                    legacy_ui_hits.append(f"{jrel}: forbidden `<input type=\"color\">` — use custom HSV picker in frontend/js/studio_view.js")
                if "#mobileTabbar" in jclean or 'id="mobileTabbar"' in jclean or "id='mobileTabbar'" in jclean:
                    legacy_ui_hits.append(f"{jrel}: forbidden `#mobileTabbar` — use Spiro radial dial in frontend/js/spiro_floating.js")

    if blur_hits:
        raise SystemExit(
            f"[FAIL] Layer 3E Active backdrop-filter detected ({len(blur_hits)}): {blur_hits[:10]} — use solid surfaces via tokens.css"
        )
    if biz_hits:
        raise SystemExit(
            f"[FAIL] Layer 3E Business !important detected ({len(biz_hits)}): {biz_hits[:10]} — use @layer cascade order in frontend/css/tokens.css"
        )
    if unlayered_hits:
        raise SystemExit(f"[FAIL] Layer 3E Unlayered CSS rules detected ({len(unlayered_hits)}):\n" + "\n".join(unlayered_hits[:10]))
    if undef_var_hits:
        raise SystemExit(f"[FAIL] Layer 3E Undefined CSS custom properties ({len(undef_var_hits)}):\n" + "\n".join(undef_var_hits[:10]))
    if bare_z_hits:
        raise SystemExit(f"[FAIL] Layer 3E Bare numeric z-index >= 50 outside tokens.css ({len(bare_z_hits)}):\n" + "\n".join(bare_z_hits[:10]))
    if legacy_ui_hits:
        raise SystemExit(f"[FAIL] Layer 3E Forbidden legacy UI elements ({len(legacy_ui_hits)}):\n" + "\n".join(legacy_ui_hits[:10]))

    expected_allowed = {"app.css": 5, "skins.css": 2}
    if allowed_counts != expected_allowed:
        raise SystemExit(
            f"[FAIL] Unexpected @layer a11y reduced-motion !important inventory: got {allowed_counts}, expected {expected_allowed}"
        )

    total_allowed = sum(allowed_counts.values())
    _ok(
        t0,
        f"{len(css_files)} CSS files: 0 active blur, 0 business !important ({total_allowed} a11y), "
        f"0 unlayered, 0 undefined var(--*) ({len(defined_vars)} tokens), 0 new bare z-index>=50",
    )
    return {
        "ok": True,
        "css_files": len(css_files),
        "defined_vars": len(defined_vars),
        "active_blur": 0,
        "business_important": 0,
        "allowed_reduced_motion": total_allowed,
        "unlayered_rules": 0,
        "undefined_vars": 0,
        "bare_zindex_violations": 0,
    }


def _read_js_literal_arg(src: str, pos: int) -> tuple[str, int] | None:
    """Read a single/double-quoted string or balanced template literal starting at src[pos]."""
    n = len(src)
    while pos < n and src[pos].isspace():
        pos += 1
    if pos >= n or src[pos] not in ("'", '"', "`"):
        return None
    quote = src[pos]
    pos += 1
    if quote != "`":
        buf: list[str] = []
        while pos < n:
            ch = src[pos]
            if ch == "\\" and pos + 1 < n:
                buf.append(src[pos : pos + 2])
                pos += 2
                continue
            if ch == quote:
                return "".join(buf), pos + 1
            if ch in ("\r", "\n"):
                return None
            buf.append(ch)
            pos += 1
        return None

    # Balanced template literal parser: converts top-level ${...} into ${EXPR} placeholders
    buf = []
    while pos < n:
        ch = src[pos]
        if ch == "\\" and pos + 1 < n:
            buf.append(src[pos : pos + 2])
            pos += 2
            continue
        if ch == "`":
            return "".join(buf), pos + 1
        if ch == "$" and pos + 1 < n and src[pos + 1] == "{":
            pos += 2
            depth = 1
            inner_q: str | None = None
            while pos < n and depth > 0:
                c2 = src[pos]
                if inner_q:
                    if c2 == "\\" and pos + 1 < n:
                        pos += 2
                        continue
                    if c2 == inner_q:
                        inner_q = None
                    pos += 1
                    continue
                if c2 in ("'", '"', "`"):
                    inner_q = c2
                    pos += 1
                    continue
                if c2 == "{":
                    depth += 1
                elif c2 == "}":
                    depth -= 1
                pos += 1
            buf.append("${EXPR}")
            continue
        buf.append(ch)
        pos += 1
    return None


def _normalize_api_literal(raw: str) -> str | None:
    """Extract normalized `/api/...` path from a raw JS literal/template string."""
    api_idx = raw.find("/api/")
    if api_idx < 0:
        return None
    prefix = raw[:api_idx]
    if prefix and not re.fullmatch(r"\$\{EXPR\}", prefix):
        return None
    tail = raw[api_idx:]
    path_only = tail.split("?", 1)[0]
    path_only = re.sub(r"(?<!/)\$\{EXPR\}$", "", path_only)
    norm = path_only.replace("${EXPR}", "{param}").rstrip("/")
    return norm if norm.startswith("/api/") else None


def _split_top_level_js_object_entries(obj_body: str) -> list[str]:
    """Split top-level comma-separated entries inside a JS object literal `{ ... }` (ignoring nested braces/brackets/parens/strings/regexes)."""
    entries: list[str] = []
    n = len(obj_body)
    pos = 0
    start = 0
    brace_d = 0
    paren_d = 0
    brack_d = 0
    mode = "code"
    str_quote = ""
    regex_in_class = False
    tpl_stack: list[int] = []
    prev_sig = "{"
    prev_word = ""
    while pos < n:
        ch = obj_body[pos]
        if mode == "str":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == str_quote or ch == "\n":
                mode = "code"
                prev_sig = ")"
                prev_word = ""
            pos += 1
            continue
        if mode == "tpl":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == "`":
                mode = "code"
                prev_sig = ")"
                prev_word = ""
                pos += 1
                continue
            if ch == "$" and pos + 1 < n and obj_body[pos + 1] == "{":
                tpl_stack.append(1)
                mode = "code"
                prev_sig = "{"
                prev_word = ""
                pos += 2
                continue
            pos += 1
            continue
        if mode == "regex":
            if ch == "\\" and pos + 1 < n:
                pos += 2
                continue
            if ch == "[":
                regex_in_class = True
            elif ch == "]":
                regex_in_class = False
            elif (ch == "/" and not regex_in_class) or ch == "\n":
                mode = "code"
                regex_in_class = False
                prev_sig = ")"
                prev_word = ""
            pos += 1
            continue
        if ch in ('"', "'"):
            mode = "str"
            str_quote = ch
            pos += 1
            continue
        if ch == "`":
            mode = "tpl"
            pos += 1
            continue
        if ch == "/" and (prev_sig in _JS_REGEX_PREV_CHARS or prev_word in _JS_REGEX_PREV_KEYWORDS):
            j = pos + 1
            in_cc = False
            found_close = False
            while j < n and obj_body[j] != "\n":
                c2 = obj_body[j]
                if c2 == "\\" and j + 1 < n:
                    j += 2
                    continue
                if c2 == "[":
                    in_cc = True
                elif c2 == "]":
                    in_cc = False
                elif c2 == "/" and not in_cc:
                    found_close = True
                    break
                j += 1
            if found_close:
                mode = "regex"
                regex_in_class = False
                pos += 1
                continue
        if ch == "{":
            if tpl_stack:
                tpl_stack[-1] += 1
            else:
                brace_d += 1
        elif ch == "}":
            if tpl_stack:
                tpl_stack[-1] -= 1
                if tpl_stack[-1] == 0:
                    tpl_stack.pop()
                    mode = "tpl"
                    pos += 1
                    continue
            else:
                brace_d = max(0, brace_d - 1)
        elif ch == "(" and not tpl_stack:
            paren_d += 1
        elif ch == ")" and not tpl_stack:
            paren_d = max(0, paren_d - 1)
        elif ch == "[" and not tpl_stack:
            brack_d += 1
        elif ch == "]" and not tpl_stack:
            brack_d = max(0, brack_d - 1)
        elif ch == "," and not tpl_stack and brace_d == 0 and paren_d == 0 and brack_d == 0:
            chunk = obj_body[start:pos].strip()
            if chunk:
                entries.append(chunk)
            start = pos + 1
        if ch.isalpha() or ch in ("_", "$"):
            w_start = pos
            pos += 1
            while pos < n and (obj_body[pos].isalnum() or obj_body[pos] in ("_", "$")):
                pos += 1
            prev_word = obj_body[w_start:pos]
            prev_sig = "ID"
            continue
        if not ch.isspace():
            prev_sig = ch
            prev_word = ""
        pos += 1
    tail = obj_body[start:].strip()
    if tail:
        entries.append(tail)
    return entries


def _extract_fetch_method_arg(src: str, pos: int) -> str | None:
    """Given src[pos:] right after the 1st arg of fetch(...), extract HTTP verb from top-level `method:` of inline 2nd arg object."""
    n = len(src)
    while pos < n and src[pos].isspace():
        pos += 1
    if pos < n and src[pos] == ")":
        return "GET"
    if pos >= n or src[pos] != ",":
        return None
    pos += 1
    while pos < n and src[pos].isspace():
        pos += 1
    if pos >= n or src[pos] != "{":
        return None
    end_pos, closed = _scan_js_balanced_block_end(src, pos + 1)
    if not closed:
        return None
    obj_body = src[pos + 1 : end_pos - 1]
    entries = _split_top_level_js_object_entries(obj_body)
    has_spread = False
    for entry in entries:
        if entry.startswith("..."):
            has_spread = True
            continue
        m_key = re.match(r"""^(?:['"]method['"]|method)\s*:\s*(.*)$""", entry, re.S)
        if m_key:
            val = m_key.group(1).strip()
            m_lit = re.match(r"""^['"`]([A-Za-z]+)['"`]$""", val)
            if m_lit:
                return m_lit.group(1).upper()
            return None
        if re.fullmatch(r"method", entry):
            return None
    return None if has_spread else "GET"


def _extract_js_api_calls(js_text: str, filename: str = "") -> list[tuple[int, str | None, str, str]]:
    """Return list of (line_no, http_verb_or_None, normalized_path, raw_literal) for /api/... client calls (comments stripped)."""
    js_text = _strip_js_comments_preserve_strings(js_text)
    method_map = {
        "get": "GET",
        "post": "POST",
        "put": "PUT",
        "patch": "PATCH",
        "del": "DELETE",
        "upload": "POST",
        "streamSSE": "POST",
    }
    out: list[tuple[int, str | None, str, str]] = []
    seen_verb_lines: set[tuple[int, str]] = set()

    # 1) Multiline api.<method>(...) calls
    api_re = re.compile(r"\bapi\s*\.\s*(get|post|put|patch|del|upload|streamSSE)\s*\(")
    for m in api_re.finditer(js_text):
        lit = _read_js_literal_arg(js_text, m.end())
        if lit is None:
            continue
        raw, _ = lit
        norm = _normalize_api_literal(raw)
        if not norm:
            continue
        line_no = js_text.count("\n", 0, m.start()) + 1
        verb = method_map[m.group(1)]
        out.append((line_no, verb, norm, raw))
        seen_verb_lines.add((line_no, norm))

    # 2) streamTurn(sid, '/api/...', payload) -> POST (parenthesis-balanced arg splitting)
    st_re = re.compile(r"\bstreamTurn\s*\(")
    for m in st_re.finditer(js_text):
        args, _ = _extract_js_call_args(js_text, m.end())
        if len(args) < 2:
            continue
        lit = _read_js_literal_arg(args[1], 0)
        if lit is None:
            continue
        raw, _ = lit
        norm = _normalize_api_literal(raw)
        if not norm:
            continue
        line_no = js_text.count("\n", 0, m.start()) + 1
        out.append((line_no, "POST", norm, raw))
        seen_verb_lines.add((line_no, norm))

    # 3) fetch('/api/...', { method: '...' }) and fetch(apiUrl('/api/...'), { method: '...' })
    fetch_re = re.compile(r"\bfetch\s*\(")
    for m in fetch_re.finditer(js_text):
        pos = m.end()
        while pos < len(js_text) and js_text[pos].isspace():
            pos += 1
        lit: tuple[str, int] | None = None
        after_first_arg = pos
        if js_text.startswith("apiUrl", pos):
            m_au = re.match(r"apiUrl\s*\(", js_text[pos:])
            if m_au:
                lit = _read_js_literal_arg(js_text, pos + m_au.end())
                if lit is not None:
                    p2 = lit[1]
                    while p2 < len(js_text) and js_text[p2].isspace():
                        p2 += 1
                    if p2 < len(js_text) and js_text[p2] == ")":
                        after_first_arg = p2 + 1
        else:
            lit = _read_js_literal_arg(js_text, pos)
            if lit is not None:
                after_first_arg = lit[1]
        if lit is None:
            continue
        raw, _ = lit
        norm = _normalize_api_literal(raw)
        if not norm:
            continue
        line_no = js_text.count("\n", 0, m.start()) + 1
        verb = _extract_fetch_method_arg(js_text, after_first_arg)
        out.append((line_no, verb, norm, raw))
        seen_verb_lines.add((line_no, norm))

    # 4) Standalone apiUrl('/api/...') not already captured by fetch(apiUrl(...))
    au_re = re.compile(r"\bapiUrl\s*\(")
    for m in au_re.finditer(js_text):
        lit = _read_js_literal_arg(js_text, m.end())
        if lit is None:
            continue
        raw, _ = lit
        norm = _normalize_api_literal(raw)
        if not norm:
            continue
        line_no = js_text.count("\n", 0, m.start()) + 1
        if (line_no, norm) in seen_verb_lines:
            continue
        out.append((line_no, None, norm, raw))

    # 5) Offline cache route handlers in api.js (catches dead routes like `/api/daily`)
    if filename == "api.js" or "synthesizeOfflineFallback" in js_text:
        cache_re = re.compile(r"""pathname\s*===\s*['"](/api/[^'"]+)['"]""")
        for m in cache_re.finditer(js_text):
            raw = m.group(1)
            norm = raw.split("?", 1)[0].rstrip("/")
            if norm in _LEGACY_API_OFFLINE_CACHE_ROUTES:
                continue
            line_no = js_text.count("\n", 0, m.start()) + 1
            out.append((line_no, "GET", norm, raw))

    return out


def _load_openapi_routes() -> dict[str, dict[str, Any]]:
    probe_code = (
        "import json, re\n"
        "from app.main import app\n"
        "schema = app.openapi()\n"
        "raw_path_conv = {getattr(r, 'path', '') for r in app.routes if ':path' in getattr(r, 'path', '')}\n"
        "paths = {}\n"
        "for p, ops in schema.get('paths', {}).items():\n"
        "    verbs = sorted({m.upper() for m in ops.keys() if m.upper() in {'GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS'}})\n"
        "    has_path_conv = any(re.sub(r':path\\}', '}', rp) == p for rp in raw_path_conv)\n"
        "    paths[p] = {'methods': verbs, 'has_path_conv': has_path_conv}\n"
        "print(json.dumps(paths))\n"
    )
    with tempfile.TemporaryDirectory(prefix="kw-preflight-oa-") as td:
        env = _isolated_backend_env(pathlib.Path(td).resolve())
        r = subprocess.run(
            [sys.executable, "-c", probe_code],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    if r.returncode != 0:
        raise SystemExit(f"[FAIL] Unable to load FastAPI OpenAPI schema:\n{r.stdout}\n{r.stderr}")
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    return json.loads(lines[-1])


def check_layer3_openapi_frontend_contract(js_dir: pathlib.Path | None = None) -> dict[str, Any]:
    t0 = _step("Layer 3D: OpenAPI 与前端 API 客户端（多行 api.*/streamTurn/fetch/离线缓存）路由与方法契约校验")
    openapi_routes = _load_openapi_routes()
    compiled: list[tuple[str, set[str], re.Pattern[str]]] = []
    for p, info in openapi_routes.items():
        segs = p.split("/")
        rx_parts = []
        for idx, seg in enumerate(segs):
            if seg.startswith("{") and seg.endswith("}"):
                rx_parts.append(".+" if (info.get("has_path_conv") and idx == len(segs) - 1) else "[^/]+")
            else:
                rx_parts.append(re.escape(seg))
        rx = "/".join(rx_parts)
        compiled.append((p, set(info["methods"]), re.compile("^" + rx + "$")))

    target_js_dir = js_dir or (FRONTEND_DIR / "js")
    mismatches: list[str] = []
    checked = 0
    for jf in sorted(target_js_dir.rglob("*.js")):
        txt = jf.read_text(encoding="utf-8", errors="ignore")
        rel = jf.name if js_dir is not None else jf.relative_to(ROOT).as_posix()
        for line_no, verb, norm, raw in _extract_js_api_calls(txt, filename=jf.name):
            checked += 1
            test_p = norm.replace("{param}", "PARAM")
            matches = [(p, verbs) for p, verbs, rx in compiled if rx.match(test_p)]
            if not matches:
                mismatches.append(f"{rel}:{line_no} {verb or 'FETCH'} {norm} (raw={raw}) — route not found in FastAPI OpenAPI")
            elif verb is not None:
                allowed_verbs = set().union(*(v for _, v in matches))
                if verb not in allowed_verbs:
                    mismatches.append(f"{rel}:{line_no} {verb} {norm} not in OpenAPI methods {sorted(allowed_verbs)}")
    if mismatches:
        raise SystemExit(f"[FAIL] Layer 3D OpenAPI <-> Frontend contract mismatches ({len(mismatches)}):\n" + "\n".join(mismatches[:20]))
    _ok(t0, f"{checked} frontend API calls matched against {len(openapi_routes)} OpenAPI routes")
    return {
        "ok": True,
        "openapi_paths": len(openapi_routes),
        "checked_calls": checked,
        "mismatches": [],
    }


def _extract_pure_str_cjk(expr: ast.AST) -> str | None:
    """Return CJK sample if expr is a pure string expression (Constant, JoinedStr, or string `+` concat) containing CJK."""
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return expr.value.strip()[:60] if CJK_RE.search(expr.value) else None
    if isinstance(expr, ast.JoinedStr):
        for v in expr.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str) and CJK_RE.search(v.value):
                return v.value.strip()[:60]
        return None
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return _extract_pure_str_cjk(expr.left) or _extract_pure_str_cjk(expr.right)
    return None


def _first_cjk_in_ast(node: ast.AST, local_cjk_vars: dict[str, tuple[int, str]] | None = None, *, use_lineno: int = 0) -> str | None:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and CJK_RE.search(sub.value):
            return sub.value.strip()[:60]
        if local_cjk_vars and isinstance(sub, ast.Name) and sub.id in local_cjk_vars:
            assign_ln, sample = local_cjk_vars[sub.id]
            if assign_ln <= use_lineno:
                return sample
    return None


def _collect_local_pure_cjk_vars(scope_node: ast.AST) -> dict[str, tuple[int, str]]:
    """Collect local variable names assigned pure CJK string literals/f-strings inside a single function/module scope."""
    cjk_vars: dict[str, tuple[int, str]] = {}

    def _visit(stmts: list[ast.stmt]) -> None:
        for st in stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(st, ast.Assign):
                sample = _extract_pure_str_cjk(st.value)
                if sample:
                    for tgt in st.targets:
                        if isinstance(tgt, ast.Name) and tgt.id not in cjk_vars:
                            cjk_vars[tgt.id] = (st.lineno, sample)
            elif isinstance(st, ast.AnnAssign) and st.value is not None and isinstance(st.target, ast.Name):
                sample = _extract_pure_str_cjk(st.value)
                if sample and st.target.id not in cjk_vars:
                    cjk_vars[st.target.id] = (st.lineno, sample)
            for child_body in ("body", "orelse", "finalbody"):
                sub = getattr(st, child_body, None)
                if isinstance(sub, list):
                    _visit(sub)
            if isinstance(st, ast.Try):
                for h in st.handlers:
                    _visit(h.body)

    body = getattr(scope_node, "body", None)
    if isinstance(body, list):
        _visit(body)
    return cjk_vars


def check_layer3_backend_zero_cjk_errors(app_dir: pathlib.Path | None = None) -> dict[str, Any]:
    """AST scan ALL backend/app/**/*.py for hardcoded CJK (incl. single-function/nested local string vars) in raise / HTTPException / error_payload / notice_payload."""
    target_dir = (app_dir or (ROOT / "backend" / "app")).resolve()
    hits: list[str] = []
    scanned = 0

    class _CjkErrorVisitor(ast.NodeVisitor):
        def __init__(self, rel_path: str, module_vars: dict[str, tuple[int, str]]) -> None:
            self.rel = rel_path
            self.module_vars = module_vars
            self.active_vars: dict[str, tuple[int, str]] = dict(module_vars)

        def _visit_fn(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
            param_names = {
                a.arg
                for a in (
                    list(node.args.posonlyargs)
                    + list(node.args.args)
                    + list(node.args.kwonlyargs)
                    + ([node.args.vararg] if node.args.vararg else [])
                    + ([node.args.kwarg] if node.args.kwarg else [])
                )
            }
            prev = self.active_vars
            inherited = {k: v for k, v in self.module_vars.items() if k not in param_names}
            self.active_vars = {**inherited, **_collect_local_pure_cjk_vars(node)}
            try:
                for st in node.body:
                    self.visit(st)
            finally:
                self.active_vars = prev

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            self._visit_fn(node)

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            self._visit_fn(node)

        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            prev = self.active_vars
            self.active_vars = {**self.module_vars, **_collect_local_pure_cjk_vars(node)}
            try:
                for st in node.body:
                    self.visit(st)
            finally:
                self.active_vars = prev

        def visit_Raise(self, node: ast.Raise) -> None:
            if node.exc is not None:
                cjk = _first_cjk_in_ast(node.exc, self.active_vars, use_lineno=node.lineno)
                if cjk:
                    hits.append(
                        f"{self.rel}:{node.lineno} raise contains hardcoded CJK {cjk!r} "
                        "— raise structured ERR_* via backend/app/errors.py and map copy in frontend/js/i18n_errors.js"
                    )
            self.generic_visit(node)

        def visit_Call(self, node: ast.Call) -> None:
            fn_name = ""
            if isinstance(node.func, ast.Name):
                fn_name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                fn_name = node.func.attr
            if fn_name == "HTTPException":
                detail_nodes: list[ast.AST] = [kw.value for kw in node.keywords if kw.arg == "detail"]
                if len(node.args) >= 2:
                    detail_nodes.append(node.args[1])
                for dn in detail_nodes:
                    cjk = _first_cjk_in_ast(dn, self.active_vars, use_lineno=node.lineno)
                    if cjk:
                        hits.append(
                            f"{self.rel}:{node.lineno} HTTPException(detail=...) contains hardcoded CJK {cjk!r} "
                            "— use error_payload('ERR_...') from backend/app/errors.py & frontend/js/i18n_errors.js"
                        )
            elif fn_name in ("error_payload", "notice_payload"):
                cjk = _first_cjk_in_ast(node, self.active_vars, use_lineno=node.lineno)
                if cjk:
                    hits.append(
                        f"{self.rel}:{node.lineno} {fn_name}(...) contains hardcoded CJK {cjk!r} "
                        "— pass structured ERR_* code via backend/app/errors.py & frontend/js/i18n_errors.js"
                    )
            self.generic_visit(node)

    for pyf in sorted(target_dir.rglob("*.py")):
        if "__pycache__" in pyf.parts:
            continue
        scanned += 1
        rel = pyf.relative_to(ROOT).as_posix() if app_dir is None else pyf.relative_to(target_dir).as_posix()
        tree = ast.parse(pyf.read_text(encoding="utf-8"), filename=str(pyf))
        mod_vars = _collect_local_pure_cjk_vars(tree)
        _CjkErrorVisitor(rel, mod_vars).visit(tree)
    if hits:
        raise SystemExit(
            f"[FAIL] Layer 3G Hardcoded CJK found in backend raises/HTTPException/SSE payloads ({len(hits)}):\n"
            + "\n".join(hits[:20])
        )
    return {"ok": True, "scanned_files": scanned, "cjk_hits": 0}


def check_layer3_error_code_bilingual_parity(
    extra_backend_codes: set[str] | None = None,
    *,
    app_dir: pathlib.Path | None = None,
    js_dir: pathlib.Path | None = None,
    phrases_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    t0 = _step("Layer 3G: i18n_phrases.js SHA-256 锁定、后端全库零 CJK 异常与前后端 ERR_* 双语 100% 对齐校验")
    err_re = re.compile(r"""["'](ERR_[A-Z0-9_]+)["']""")
    js_err_re = re.compile(r"""["'`](ERR_[A-Z0-9_]+)["'`]""")
    backend_codes: set[str] = set()
    target_app_dir = (app_dir or (ROOT / "backend" / "app")).resolve()
    for p in sorted(target_app_dir.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        for code in err_re.findall(p.read_text(encoding="utf-8", errors="ignore")):
            # Exclude bare prefix "ERR_" and Node.js permission-model error string "ERR_ACCESS_DENIED" in code_runner.py
            if code not in ("ERR_", "ERR_ACCESS_DENIED"):
                backend_codes.add(code)
    if extra_backend_codes:
        backend_codes.update(extra_backend_codes)

    # Scan frontend ERR_* literals too (including backtick template literals!)
    target_js_dir = (js_dir or (FRONTEND_DIR / "js")).resolve()
    frontend_err_codes: set[str] = set()
    for jf in sorted(target_js_dir.rglob("*.js")):
        if jf.name == "i18n_errors.js":
            continue
        for code in js_err_re.findall(jf.read_text(encoding="utf-8", errors="ignore")):
            if code != "ERR_":
                frontend_err_codes.add(code)

    i18n_errors_js = FRONTEND_DIR / "js" / "i18n_errors.js"
    js_url = i18n_errors_js.resolve().as_uri()
    node_script = (
        f"import {{ ERROR_MESSAGES, formatErrorCode }} from {json.dumps(js_url)};\n"
        "const zh = ERROR_MESSAGES['zh-CN'];\n"
        "const en = ERROR_MESSAGES.en;\n"
        "const zhKeys = Object.keys(zh);\n"
        "const enKeys = Object.keys(en);\n"
        "const phRe = /\\{([A-Za-z0-9_.-]+)\\}/g;\n"
        "const cjkRe = /[\\u4e00-\\u9fff]/;\n"
        "const phMismatches = [];\n"
        "const enCjk = [];\n"
        "const unresolved = [];\n"
        "for (const k of zhKeys) {\n"
        "  const zPh = [...new Set([...String(zh[k]).matchAll(phRe)].map(m => m[1]))].sort();\n"
        "  const ePh = [...new Set([...String(en[k] || '').matchAll(phRe)].map(m => m[1]))].sort();\n"
        "  if (JSON.stringify(zPh) !== JSON.stringify(ePh)) phMismatches.push({ code: k, zh: zPh, en: ePh });\n"
        "  const params = Object.fromEntries(ePh.map(p => [p, 'v_' + p]));\n"
        "  const rEn = formatErrorCode(k, params, 'en');\n"
        "  const rZh = formatErrorCode(k, params, 'zh-CN');\n"
        "  if (!rEn || cjkRe.test(rEn)) enCjk.push({ code: k, rendered: rEn });\n"
        "  if (phRe.test(rEn)) unresolved.push({ code: k, lang: 'en', rendered: rEn });\n"
        "  phRe.lastIndex = 0;\n"
        "  if (phRe.test(rZh)) unresolved.push({ code: k, lang: 'zh-CN', rendered: rZh });\n"
        "  phRe.lastIndex = 0;\n"
        "}\n"
        "console.log(JSON.stringify({ zhKeys, enKeys, phMismatches, enCjk, unresolved }));\n"
    )
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", node_script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise SystemExit(f"[FAIL] Node i18n_errors.js audit failed:\n{proc.stdout}\n{proc.stderr}")
    rep = json.loads(proc.stdout)
    zh_set, en_set = set(rep["zhKeys"]), set(rep["enKeys"])
    if zh_set != en_set:
        raise SystemExit(
            f"[FAIL] i18n_errors.js key asymmetry: zh-en={sorted(zh_set - en_set)}, en-zh={sorted(en_set - zh_set)}"
        )
    missing_backend = sorted(backend_codes - zh_set)
    if missing_backend:
        raise SystemExit(f"[FAIL] Backend ERR_* codes missing in frontend/js/i18n_errors.js: {missing_backend}")
    missing_frontend = sorted(frontend_err_codes - zh_set)
    if missing_frontend:
        raise SystemExit(f"[FAIL] Frontend ERR_* literals missing in frontend/js/i18n_errors.js: {missing_frontend}")
    if rep["phMismatches"]:
        raise SystemExit(f"[FAIL] Error code placeholder mismatches: {rep['phMismatches'][:10]}")
    if rep["enCjk"]:
        raise SystemExit(f"[FAIL] CJK leaked in rendered EN error codes: {rep['enCjk'][:10]}")
    if rep["unresolved"]:
        raise SystemExit(f"[FAIL] Unresolved placeholders in rendered error codes: {rep['unresolved'][:10]}")

    # Pinned SHA-256 verification on frozen frontend/js/i18n_phrases.js (detects both uncommitted & committed edits!)
    target_phrases = (phrases_path or (FRONTEND_DIR / "js" / "i18n_phrases.js")).resolve()
    if not target_phrases.is_file():
        raise SystemExit(f"[FAIL] Missing frozen file: {target_phrases}")
    actual_sha = hashlib.sha256(target_phrases.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    phrases_frozen = actual_sha == PINNED_I18N_PHRASES_SHA256
    if not phrases_frozen:
        raise SystemExit(
            f"[FAIL] Frozen file frontend/js/i18n_phrases.js SHA-256 mismatch: got {actual_sha}, "
            f"expected {PINNED_I18N_PHRASES_SHA256} — NEVER edit i18n_phrases.js; add new UI translations in "
            "frontend/js/i18n_ui_en.js (or frontend/js/i18n.js) and error codes in frontend/js/i18n_errors.js"
        )

    # Whole-repo backend AST zero-CJK check on raises / HTTPException / error_payload / notice_payload
    cjk_res = check_layer3_backend_zero_cjk_errors(app_dir=target_app_dir)

    _ok(
        t0,
        f"{len(backend_codes)} backend + {len(frontend_err_codes)} frontend ERR_* aligned ({len(zh_set)} keys), "
        f"0 backend CJK raises ({cjk_res['scanned_files']} py files), i18n_phrases.js SHA-256 verified",
    )
    return {
        "ok": True,
        "backend_codes": len(backend_codes),
        "frontend_err_codes": len(frontend_err_codes),
        "frontend_keys": len(zh_set),
        "phrases_frozen": phrases_frozen,
        "phrases_sha256": actual_sha,
        "backend_cjk_hits": 0,
    }


def check_layer3_android_security_contracts(nsc_path: pathlib.Path | None = None) -> dict[str, Any]:
    t0 = _step("Layer 3H: Android minSdk 23+、零 b64: 回退、白名单制分域网络安全与签名配置静态校验")
    vars_txt = (ROOT / "mobile" / "android" / "variables.gradle").read_text(encoding="utf-8")
    m_min = re.search(r"minSdkVersion\s*=\s*(\d+)", vars_txt)
    if not m_min or int(m_min.group(1)) < 23:
        raise SystemExit(f"[FAIL] Android minSdkVersion must be >= 23, got {m_min.group(1) if m_min else 'missing'}")
    java_root = ROOT / "mobile" / "android" / "app" / "src" / "main" / "java"
    for jf in sorted(java_root.rglob("*.java")) + sorted(java_root.rglob("*.kt")):
        if "b64:" in jf.read_text(encoding="utf-8", errors="ignore"):
            raise SystemExit(f"[FAIL] Plaintext b64: fallback found in {jf.relative_to(ROOT).as_posix()}")
    manifest_txt = (ROOT / "mobile" / "android" / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
    if 'usesCleartextTraffic="true"' in manifest_txt or 'networkSecurityConfig="@xml/network_security_config"' not in manifest_txt:
        raise SystemExit('[FAIL] AndroidManifest.xml must replace global usesCleartextTraffic="true" with @xml/network_security_config')

    target_nsc = (
        nsc_path
        if nsc_path is not None
        else (ROOT / "mobile" / "android" / "app" / "src" / "main" / "res" / "xml" / "network_security_config.xml")
    )
    if not target_nsc.is_file():
        raise SystemExit(f"[FAIL] Missing {target_nsc}")
    nsc_root = ET.fromstring(target_nsc.read_text(encoding="utf-8"))
    base_cfgs = nsc_root.findall("base-config")
    if len(base_cfgs) != 1 or base_cfgs[0].attrib.get("cleartextTrafficPermitted") != "false":
        raise SystemExit('[FAIL] network_security_config.xml <base-config> must set cleartextTrafficPermitted="false"')
    scoped_domains: set[str] = set()
    for dc in nsc_root.iter("domain-config"):
        if dc.attrib.get("cleartextTrafficPermitted") == "true":
            for dom in dc.iter("domain"):
                if dom.text:
                    d = dom.text.strip().lower()
                    if d not in ALLOWED_ANDROID_CLEARTEXT_DOMAINS:
                        raise SystemExit(
                            f"[FAIL] Unregistered cleartext domain '{d}' in network_security_config.xml — "
                            f"only explicit loopback/LAN allowlist {sorted(ALLOWED_ANDROID_CLEARTEXT_DOMAINS)} is permitted"
                        )
                    scoped_domains.add(d)
    if not {"localhost", "127.0.0.1"}.issubset(scoped_domains):
        raise SystemExit(f"[FAIL] network_security_config.xml must scope cleartext for localhost & 127.0.0.1, got {scoped_domains}")

    cap_cfg = json.loads((ROOT / "mobile" / "capacitor.config.json").read_text(encoding="utf-8"))
    if cap_cfg.get("server", {}).get("cleartext") is True:
        raise SystemExit("[FAIL] mobile/capacitor.config.json must not set server.cleartext=true")
    if cap_cfg.get("android", {}).get("webContentsDebuggingEnabled") is True:
        raise SystemExit("[FAIL] mobile/capacitor.config.json must not hardcode android.webContentsDebuggingEnabled=true")

    app_gradle = (ROOT / "mobile" / "android" / "app" / "build.gradle").read_text(encoding="utf-8")
    if "signingConfigs" not in app_gradle or "keystore.properties" not in app_gradle or "GradleException" not in app_gradle:
        raise SystemExit("[FAIL] mobile/android/app/build.gradle must configure fail-closed keystore.properties release signing")

    _ok(t0, f"minSdk={m_min.group(1)}, 0 b64:, allowlist-verified network_security_config ({len(scoped_domains)} domains), fail-closed release signing")
    return {"ok": True, "min_sdk": int(m_min.group(1)), "cleartext_domains": sorted(scoped_domains)}


def _collect_docstring_constant_ids(tree: ast.AST) -> set[int]:
    """Return id()s of ast.Constant nodes that are module/class/function docstrings."""
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                ids.add(id(node.body[0].value))
    return ids


def _is_file_ancestor_path_expr(node: ast.AST) -> bool:
    """Return True if node is a Path(__file__) ancestor expression (`.parent`, `.parents[N]`, `.resolve()`)."""
    cur: ast.AST = node
    saw_ancestor = False
    while True:
        if isinstance(cur, ast.Subscript):
            if isinstance(cur.value, ast.Attribute) and cur.value.attr == "parents":
                saw_ancestor = True
                cur = cur.value.value
                continue
            return False
        if isinstance(cur, ast.Attribute):
            if cur.attr == "parent":
                saw_ancestor = True
                cur = cur.value
                continue
            return False
        if isinstance(cur, ast.Call):
            if isinstance(cur.func, ast.Attribute) and cur.func.attr in ("resolve", "absolute"):
                cur = cur.func.value
                continue
            fn_name = cur.func.attr if isinstance(cur.func, ast.Attribute) else (cur.func.id if isinstance(cur.func, ast.Name) else "")
            if fn_name in ("Path", "PurePath", "PosixPath", "WindowsPath"):
                has_dunder_file = any(isinstance(a, ast.Name) and a.id == "__file__" for a in cur.args)
                return bool(has_dunder_file and saw_ancestor)
            return False
        return False


def _audit_backend_data_paths(app_dir: pathlib.Path, *, label_root: pathlib.Path | None = None) -> list[str]:
    """AST scan banning hardcoded backend/data, backend/vault, or Path(__file__) ancestor / data|vault outside config.py."""
    hits: list[str] = []
    for pyf in sorted(app_dir.rglob("*.py")):
        if "__pycache__" in pyf.parts:
            continue
        rel = pyf.relative_to(label_root or app_dir).as_posix()
        if pyf.name == "config.py" and (rel == "backend/app/config.py" or rel == "config.py"):
            continue
        src = pyf.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(pyf))
        doc_ids = _collect_docstring_constant_ids(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc_ids:
                low = node.value.replace("\\", "/").lower()
                if "backend/data" in low or "backend/vault" in low:
                    hits.append(
                        f"{rel}:{node.lineno} hardcoded `{node.value[:60]}` — use `config.data_dir()` / `config.vault_dir()`"
                    )
            elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
                if isinstance(node.right, ast.Constant) and node.right.value in ("data", "vault"):
                    left = node.left
                    is_backend_left = (
                        isinstance(left, ast.BinOp)
                        and isinstance(left.op, ast.Div)
                        and isinstance(left.right, ast.Constant)
                        and left.right.value == "backend"
                    ) or (
                        isinstance(left, ast.Constant)
                        and isinstance(left.value, str)
                        and left.value.replace("\\", "/").rstrip("/").endswith("backend")
                    )
                    if is_backend_left:
                        hits.append(
                            f'{rel}:{node.lineno} hardcoded `"backend" / "{node.right.value}"` — use `config.data_dir()` / `config.vault_dir()`'
                        )
                    elif _is_file_ancestor_path_expr(left):
                        hits.append(
                            f'{rel}:{node.lineno} hardcoded `Path(__file__)` ancestor / "{node.right.value}" — use `config.data_dir()` / `config.vault_dir()`'
                        )
            elif isinstance(node, ast.Call):
                fn_attr = node.func.attr if isinstance(node.func, ast.Attribute) else (node.func.id if isinstance(node.func, ast.Name) else "")
                if fn_attr in ("join", "joinpath", "Path", "PurePath", "PosixPath", "WindowsPath"):
                    str_args = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                    for idx in range(len(str_args) - 1):
                        if str_args[idx].replace("\\", "/").rstrip("/").endswith("backend") and str_args[idx + 1] in ("data", "vault"):
                            hits.append(
                                f'{rel}:{node.lineno} hardcoded {fn_attr}(..., "backend", "{str_args[idx + 1]}") '
                                "— use `config.data_dir()` / `config.vault_dir()`"
                            )
                    if (
                        fn_attr == "joinpath"
                        and isinstance(node.func, ast.Attribute)
                        and _is_file_ancestor_path_expr(node.func.value)
                        and any(s in ("data", "vault") for s in str_args)
                    ):
                        hits.append(
                            f"{rel}:{node.lineno} hardcoded `Path(__file__)` ancestor `.joinpath(...)` targeting data/vault "
                            "— use `config.data_dir()` / `config.vault_dir()`"
                        )
    return hits


def _dotted_call_name(func: ast.AST) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        parts = [func.attr]
        cur = func.value
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
        return ".".join(reversed(parts))
    return ""


def _audit_backend_outbound_http(app_dir: pathlib.Path, *, label_root: pathlib.Path | None = None) -> list[str]:
    """AST scan enforcing single outbound HTTP gateway (`net_guard.safe_request()`), import alias resolution, and providers/ follow_redirects=False."""
    hits: list[str] = []
    banned_top_calls = frozenset(
        {
            "httpx.Client",
            "httpx.get",
            "httpx.post",
            "httpx.put",
            "httpx.delete",
            "httpx.patch",
            "httpx.head",
            "httpx.request",
            "httpx.stream",
            "urllib.request.urlopen",
            "request.urlopen",
            "urlopen",
            "http.client.HTTPConnection",
            "http.client.HTTPSConnection",
            "requests.get",
            "requests.post",
            "requests.put",
            "requests.delete",
            "requests.patch",
            "requests.head",
            "requests.request",
            "requests.Session",
            "requests.session",
            "aiohttp.ClientSession",
            "aiohttp.request",
        }
    )
    async_client_names = frozenset({"httpx.AsyncClient", "AsyncClient"})
    direct_http_verbs = frozenset({"get", "post", "put", "delete", "patch", "head", "request", "send"})

    for pyf in sorted(app_dir.rglob("*.py")):
        if "__pycache__" in pyf.parts:
            continue
        rel = pyf.relative_to(label_root or app_dir).as_posix()
        norm_rel = rel.replace("\\", "/")
        if norm_rel in ("backend/app/net_guard.py", "net_guard.py"):
            continue
        is_provider_mod = "/providers/" in f"/{norm_rel}"
        src = pyf.read_text(encoding="utf-8")
        lines = src.splitlines()
        tree = ast.parse(src, filename=str(pyf))
        aliases = _collect_python_import_aliases(tree)

        def _has_allow_comment(lineno: int) -> bool:
            if 1 <= lineno <= len(lines):
                m = re.search(r"#\s*kw-net-allow:\s*\S", lines[lineno - 1])
                return bool(m)
            return False

        # Track AsyncClient calls that are properly bound inside `async with httpx.AsyncClient(...) as var:`
        managed_async_client_ids: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.AsyncWith):
                for item in node.items:
                    c = item.context_expr
                    if isinstance(c, ast.Call) and _resolve_dotted_call_name(c.func, aliases) in async_client_names:
                        managed_async_client_ids.add(id(c))
                        if _has_allow_comment(c.lineno):
                            continue
                        fr_false = any(
                            kw.arg == "follow_redirects" and isinstance(kw.value, ast.Constant) and kw.value.value is False
                            for kw in c.keywords
                        )
                        if not fr_false:
                            hits.append(
                                f"{rel}:{c.lineno} `httpx.AsyncClient(...)` missing `follow_redirects=False` "
                                "— route outbound HTTP through `net_guard.safe_request()` with `follow_redirects=False`"
                            )
                        if is_provider_mod:
                            # Providers validate endpoints via validate_runtime_provider_url() and stream/post directly with follow_redirects=False
                            continue
                        var_name = item.optional_vars.id if isinstance(item.optional_vars, ast.Name) else None
                        if var_name:
                            has_url_validator = any(
                                isinstance(sub, ast.Call)
                                and _resolve_dotted_call_name(sub.func, aliases).split(".")[-1]
                                in ("validate_public_url", "validate_outbound_url", "validate_outbound_url_detail")
                                for sub in ast.walk(node)
                            )
                            for sub in ast.walk(node):
                                if (
                                    isinstance(sub, ast.Call)
                                    and isinstance(sub.func, ast.Attribute)
                                    and isinstance(sub.func.value, ast.Name)
                                    and sub.func.value.id == var_name
                                ):
                                    if sub.func.attr in direct_http_verbs and not _has_allow_comment(sub.lineno):
                                        hits.append(
                                            f"{rel}:{sub.lineno} direct `{var_name}.{sub.func.attr}(...)` bypasses SSRF/airgap checks "
                                            "— route outbound HTTP through `net_guard.safe_request()`"
                                        )
                                    elif sub.func.attr == "stream" and not has_url_validator and not _has_allow_comment(sub.lineno):
                                        hits.append(
                                            f"{rel}:{sub.lineno} `{var_name}.stream(...)` without explicit URL validation "
                                            "— route outbound HTTP through `net_guard.safe_request()` or validate every hop via `net_guard.validate_outbound_url()`"
                                        )

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            resolved = _resolve_dotted_call_name(node.func, aliases)
            if resolved in banned_top_calls and not _has_allow_comment(node.lineno):
                hits.append(
                    f"{rel}:{node.lineno} bare outbound HTTP call `{resolved}(...)` — route through `net_guard.safe_request()` "
                    "(or annotate justified exception with `# kw-net-allow: <reason>`)"
                )
            elif resolved in async_client_names and id(node) not in managed_async_client_ids and not _has_allow_comment(node.lineno):
                hits.append(
                    f"{rel}:{node.lineno} unmanaged `httpx.AsyncClient(...)` — use `async with httpx.AsyncClient(follow_redirects=False)` + `net_guard.safe_request()`"
                )
    return hits


def _is_silent_except_stmt(stmt: ast.stmt) -> bool:
    """Return True if stmt does not log/re-raise/handle the exception (pass, ..., continue, constant, or `_ = ...`)."""
    if isinstance(stmt, (ast.Pass, ast.Continue)):
        return True
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
        return True
    if isinstance(stmt, ast.Assign) and stmt.targets and all(isinstance(t, ast.Name) and t.id == "_" for t in stmt.targets):
        return True
    return False


def _audit_backend_silent_excepts(
    app_dir: pathlib.Path,
    *,
    label_root: pathlib.Path | None = None,
    use_legacy_ceilings: bool = True,
) -> tuple[list[str], list[str], dict[str, int]]:
    """AST scan counting bare `except:` (must be 0), `contextlib.suppress(Exception|BaseException)`, and silent broad `except` against per-file non-increasing ratchet."""
    bare_hits: list[str] = []
    silent_violations: list[str] = []
    legacy_counts: dict[str, int] = {}

    for pyf in sorted(app_dir.rglob("*.py")):
        if "__pycache__" in pyf.parts:
            continue
        rel = pyf.relative_to(label_root or app_dir).as_posix()
        tree = ast.parse(pyf.read_text(encoding="utf-8"), filename=str(pyf))
        aliases = _collect_python_import_aliases(tree)
        file_silent_lines: list[int] = []
        file_continue_only_lines: list[int] = []

        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                resolved = _resolve_dotted_call_name(node.func, aliases)
                if resolved in ("contextlib.suppress", "suppress"):
                    catches_broad_sup = any(
                        isinstance(a, ast.Name) and a.id in ("Exception", "BaseException")
                        for a in node.args
                    )
                    if catches_broad_sup:
                        file_silent_lines.append(node.lineno)
                continue

            if not isinstance(node, ast.ExceptHandler):
                continue
            if node.type is None:
                bare_hits.append(f"{rel}:{node.lineno} bare `except:` forbidden — catch specific exception and log via `log.warning(..., exc_info=True)`")
            catches_broad = node.type is None or (
                isinstance(node.type, ast.Name) and node.type.id in ("Exception", "BaseException")
            ) or (
                isinstance(node.type, ast.Tuple)
                and any(isinstance(e, ast.Name) and e.id in ("Exception", "BaseException") for e in node.type.elts)
            )
            if catches_broad and node.body and all(_is_silent_except_stmt(s) for s in node.body):
                is_continue_only = len(node.body) == 1 and isinstance(node.body[0], ast.Continue)
                if is_continue_only and use_legacy_ceilings and rel in _LEGACY_SILENT_CONTINUE_CEILINGS:
                    file_continue_only_lines.append(node.lineno)
                else:
                    file_silent_lines.append(node.lineno)

        if file_continue_only_lines:
            cont_ceiling = _LEGACY_SILENT_CONTINUE_CEILINGS.get(rel, 0)
            if len(file_continue_only_lines) > cont_ceiling:
                silent_violations.append(
                    f"{rel}: {len(file_continue_only_lines)} silent `except Exception: continue` exceeds ceiling {cont_ceiling} "
                    f"(lines {file_continue_only_lines}) — log failures via `log.warning(..., exc_info=True)` instead of swallowing"
                )
            else:
                legacy_counts[rel] = legacy_counts.get(rel, 0) + len(file_continue_only_lines)

        if file_silent_lines:
            ceiling = _LEGACY_SILENT_EXCEPT_CEILINGS.get(rel, 0) if use_legacy_ceilings else 0
            if rel in ZERO_TOLERANCE_SILENT_EXCEPT_MODULES:
                ceiling = 0
            if len(file_silent_lines) > ceiling:
                silent_violations.append(
                    f"{rel}: {len(file_silent_lines)} silent exception swallows exceed ceiling {ceiling} "
                    f"(lines {file_silent_lines}) — log failures via `log.warning(..., exc_info=True)` instead of swallowing"
                )
            else:
                legacy_counts[rel] = legacy_counts.get(rel, 0) + len(file_silent_lines)

    return bare_hits, silent_violations, legacy_counts


def _collect_python_import_aliases(tree: ast.AST) -> dict[str, str]:
    """Map local imported identifier -> fully-qualified module/symbol path from ast.Import / ast.ImportFrom."""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".", 1)[0]
                target = alias.name if alias.asname else alias.name.split(".", 1)[0]
                aliases[local] = target
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                aliases[local] = f"{mod}.{alias.name}" if mod else alias.name
    return aliases


def _resolve_dotted_call_name(func: ast.AST, aliases: dict[str, str]) -> str:
    dotted = _dotted_call_name(func)
    if not dotted:
        return ""
    head, sep, tail = dotted.partition(".")
    mapped = aliases.get(head)
    if mapped:
        return f"{mapped}.{tail}" if sep else mapped
    return dotted


def _audit_backend_date_drift(
    app_dir: pathlib.Path,
    *,
    tests_dir: pathlib.Path | None = None,
    label_root: pathlib.Path | None = None,
) -> list[str]:
    """Layer 3I-4: AST scan banning `date.today()` / `datetime.today()` across backend/app & backend/tests."""
    hits: list[str] = []
    banned_today = frozenset({"date.today", "datetime.today", "datetime.date.today", "datetime.datetime.today"})

    def _scan_dir(base_dir: pathlib.Path, *, is_tests: bool) -> None:
        if not base_dir.is_dir():
            return
        for pyf in sorted(base_dir.rglob("*.py")):
            if "__pycache__" in pyf.parts:
                continue
            rel = pyf.relative_to(label_root or base_dir).as_posix()
            if not is_tests and pyf.name == "config.py" and (rel == "backend/app/config.py" or rel == "config.py"):
                continue
            if is_tests and pyf.name == "test_correct_guardrails_proof.py":
                continue
            src = pyf.read_text(encoding="utf-8")
            lines = src.splitlines()
            tree = ast.parse(src, filename=str(pyf))
            aliases = _collect_python_import_aliases(tree)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                resolved = _resolve_dotted_call_name(node.func, aliases)
                if resolved in banned_today:
                    ln_txt = lines[node.lineno - 1] if 1 <= node.lineno <= len(lines) else ""
                    if is_tests and re.search(r"#\s*kw-clock-allow:\s*\S", ln_txt):
                        continue
                    hits.append(
                        f"{rel}:{node.lineno} forbids wall-clock `{resolved}()` — use `config.logical_today()` "
                        f"from `backend/app/config.py` (tests may annotate explicit clock boundary assertions with `# kw-clock-allow: <reason>`)"
                    )

    _scan_dir(app_dir, is_tests=False)
    if tests_dir is not None:
        _scan_dir(tests_dir, is_tests=True)
    return hits


def check_layer3_backend_architecture_contracts(
    app_dir: pathlib.Path | None = None,
    *,
    tests_dir: pathlib.Path | None = None,
    use_legacy_ceilings: bool | None = None,
    label_root: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Layer 3I: Backend AST architecture guardrails (data-path isolation, single HTTP gateway, silent-except ratchet, logical date)."""
    t0 = _step("Layer 3I: 后端 AST 架构护栏（数据路径隔离、单一出网网关 net_guard、零裸 except/静默吞错棘轮与逻辑日期）")
    target_dir = (app_dir or (ROOT / "backend" / "app")).resolve()
    target_tests_dir = (
        tests_dir.resolve()
        if tests_dir is not None
        else ((ROOT / "backend" / "tests").resolve() if app_dir is None else None)
    )
    eff_label_root = label_root.resolve() if label_root is not None else (ROOT if app_dir is None else target_dir)
    eff_use_legacy = (app_dir is None) if use_legacy_ceilings is None else use_legacy_ceilings

    data_hits = _audit_backend_data_paths(target_dir, label_root=eff_label_root)
    if data_hits:
        raise SystemExit(f"[FAIL] Layer 3I-1 Hardcoded backend data/vault paths ({len(data_hits)}):\n" + "\n".join(data_hits[:20]))

    http_hits = _audit_backend_outbound_http(target_dir, label_root=eff_label_root)
    if http_hits:
        raise SystemExit(f"[FAIL] Layer 3I-2 Outbound HTTP gateway violations ({len(http_hits)}):\n" + "\n".join(http_hits[:20]))

    bare_hits, silent_violations, legacy_counts = _audit_backend_silent_excepts(
        target_dir,
        label_root=eff_label_root,
        use_legacy_ceilings=eff_use_legacy,
    )
    if bare_hits:
        raise SystemExit(f"[FAIL] Layer 3I-3 Bare except: violations ({len(bare_hits)}):\n" + "\n".join(bare_hits[:20]))
    if silent_violations:
        raise SystemExit(
            f"[FAIL] Layer 3I-3 Silent `except Exception: pass` ratchet exceeded ({len(silent_violations)}):\n"
            + "\n".join(silent_violations[:20])
        )

    date_hits = _audit_backend_date_drift(
        target_dir,
        tests_dir=target_tests_dir,
        label_root=ROOT if (app_dir is None and tests_dir is None) else None,
    )
    if date_hits:
        raise SystemExit(f"[FAIL] Layer 3I-4 Wall-clock date drift violations ({len(date_hits)}):\n" + "\n".join(date_hits[:20]))

    legacy_total = sum(legacy_counts.values())
    ceiling_total = (
        sum(_LEGACY_SILENT_EXCEPT_CEILINGS.values()) + sum(_LEGACY_SILENT_CONTINUE_CEILINGS.values())
        if eff_use_legacy
        else 0
    )
    _ok(
        t0,
        f"0 hardcoded data/vault paths, 0 unguarded outbound HTTP calls, 0 bare except:, "
        f"silent-except ratchet {legacy_total}/{ceiling_total} (0 in {len(ZERO_TOLERANCE_SILENT_EXCEPT_MODULES)} zero-tolerance modules), "
        f"0 date.today() drift",
    )
    return {
        "ok": True,
        "data_path_hits": 0,
        "outbound_http_hits": 0,
        "bare_except_hits": 0,
        "date_drift_hits": 0,
        "silent_except_legacy": legacy_total,
        "silent_except_ceiling": ceiling_total,
    }


check_layer3_repo_hygiene = check_repo_hygiene
check_layer3_mobile_web_parity = check_mobile_web_parity
check_layer3_js_syntax = check_js_syntax
check_layer3_zero_color_emoji = check_zero_color_emoji


def _isolated_backend_env(td_path: pathlib.Path) -> dict[str, str]:
    return {
        **os.environ,
        "PYTHONPATH": str(ROOT / "backend"),
        "KW_TESTING": "1",
        "KW_DATA": str(td_path / "data"),
        "KW_VAULT": str(td_path / "vault"),
        "NO_PROXY": "127.0.0.1,localhost",
        "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring",
        "PYTHONUTF8": "1",
    }


def check_layer1_db_quick_check() -> dict[str, Any]:
    t0 = _step("Layer 1A: 隔离 SQLite 迁移与 PRAGMA quick_check 完整性校验")
    probe_code = (
        "import asyncio, json, pathlib, sqlite3\n"
        "from app import config, db, main as app_main\n"
        "asyncio.run(app_main.startup())\n"
        "db_path = (config.data_dir() / 'kw.sqlite').resolve()\n"
        "con = sqlite3.connect(str(db_path))\n"
        "try:\n"
        "    qc = [r[0] for r in con.execute('PRAGMA quick_check').fetchall()]\n"
        "    uv = int(con.execute('PRAGMA user_version').fetchone()[0])\n"
        "finally:\n"
        "    con.close()\n"
        "print(json.dumps({'db_path': str(db_path), 'quick_check': ','.join(qc), 'user_version': uv}))\n"
    )
    with tempfile.TemporaryDirectory(prefix="kw-preflight-db-") as td:
        td_path = pathlib.Path(td).resolve()
        env = _isolated_backend_env(td_path)
        r = subprocess.run(
            [sys.executable, "-c", probe_code],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if r.returncode != 0:
            raise SystemExit(f"[FAIL] Layer 1A DB quick_check probe failed:\n{r.stdout}\n{r.stderr}")
        lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
        payload = json.loads(lines[-1])
        db_path = pathlib.Path(payload["db_path"]).resolve()
        repo_data = (ROOT / "backend" / "data").resolve()
        isolated = (td_path in db_path.parents) and (db_path.parent != repo_data)
        if not isolated:
            raise SystemExit(f"[FAIL] Layer 1A DB path was not isolated: {db_path}")
        if payload.get("quick_check") != "ok":
            raise SystemExit(f"[FAIL] Layer 1A PRAGMA quick_check != 'ok': {payload}")
        if int(payload.get("user_version", 0)) < 1:
            raise SystemExit(f"[FAIL] Layer 1A PRAGMA user_version < 1: {payload}")
        result = {
            "quick_check": payload["quick_check"],
            "user_version": int(payload["user_version"]),
            "isolated": isolated,
        }
    _ok(t0, f"PRAGMA quick_check=ok, user_version={result['user_version']}")
    return result


def check_layer2_eval_suite() -> dict[str, Any]:
    t0 = _step(f"Layer 2: Agent Harness 离线确定性评测集 (eval_suite >= {MIN_EVAL_CASES} 项全绿)")
    with tempfile.TemporaryDirectory(prefix="kw-preflight-eval-") as td:
        td_path = pathlib.Path(td).resolve()
        env = _isolated_backend_env(td_path)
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
    res = json.loads(r.stdout)
    passed = int(res.get("passed", 0))
    total = int(res.get("total", 0))
    pass_rate = float(res.get("pass_rate", 0.0))
    if not res.get("ok") or total < MIN_EVAL_CASES or passed != total or pass_rate != 1.0:
        raise SystemExit(
            f"[FAIL] eval_suite gate unmet: ok={res.get('ok')} passed={passed}/{total} pass_rate={pass_rate} (min={MIN_EVAL_CASES})"
        )
    _ok(t0, f"{passed}/{total} cases passed (pass_rate={pass_rate})")
    return {"ok": True, "passed": passed, "total": total, "pass_rate": pass_rate}


def check_eval_suite() -> dict[str, Any]:
    return check_layer2_eval_suite()


def check_layer1_pytest(test_target: str | None = None) -> dict[str, Any]:
    t0 = _step("Layer 1B: 后端隔离全量回归测试 (pytest, 零 PySocks 缺失告警)")
    target = test_target or str(ROOT / "backend" / "tests")
    accel_dll = ROOT / "backend" / "native" / "kw_accel.dll"
    accel_script = ROOT / "backend" / "native" / "build_accel.ps1"
    built_temp_dll = False
    if test_target is None and os.name == "nt" and not accel_dll.is_file() and accel_script.is_file():
        b_res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(accel_script), "-SkipVerify"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if b_res.returncode == 0 and accel_dll.is_file():
            built_temp_dll = True
        elif b_res.returncode != 0:
            err_detail = (b_res.stderr or b_res.stdout or "").strip()
            print(
                f"    [WARN] build_accel.ps1 exited {b_res.returncode}: {err_detail[:600]}",
                file=sys.stderr,
                flush=True,
            )
    try:
        with tempfile.TemporaryDirectory(prefix="kw-preflight-pytest-") as td:
            td_path = pathlib.Path(td).resolve()
            env = _isolated_backend_env(td_path)
            env["KW_INSIDE_PREFLIGHT"] = "1"
            r = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    target,
                    "-q",
                    "-W",
                    "error::urllib3.exceptions.DependencyWarning",
                    "-o",
                    f"cache_dir={td_path / 'pytest_cache'}",
                    f"--basetemp={td_path / 'pytest_tmp'}",
                ],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
    finally:
        if built_temp_dll:
            try:
                accel_dll.unlink(missing_ok=True)
            except OSError:
                pass
    if r.returncode != 0:
        raise SystemExit(f"[FAIL] pytest failed:\n{r.stdout}\n{r.stderr}")
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    summary = lines[-1] if lines else "ok"
    _ok(t0, summary)
    return {"ok": True, "returncode": r.returncode, "summary": summary}


def check_pytest() -> dict[str, Any]:
    return check_layer1_pytest()


FORBIDDEN_PORTS = {8765, 8767}
MIN_EPHEMERAL_PORT = 18765
MAX_EPHEMERAL_PORT = 28765
EXPECTED_ROUTERS = (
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
)
PRIMARY_DESTINATIONS = ("daily", "chat", "notes", "graph", "learn", "media", "studio")


def _is_port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.25)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _pick_ephemeral_port() -> int:
    for _ in range(80):
        cand = MIN_EPHEMERAL_PORT + secrets.randbelow(MAX_EPHEMERAL_PORT - MIN_EPHEMERAL_PORT + 1)
        if cand in FORBIDDEN_PORTS:
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", cand))
            return cand
        except OSError:
            continue
    raise SystemExit("[FAIL] Could not allocate free ephemeral port >= 18765")


def _kill_pid_tree(pid: int) -> None:
    if pid <= 0:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False, timeout=10)
    else:
        import signal

        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            pass


def _launch_chromium(pw: Any) -> Any:
    last_exc: Exception | None = None
    for kw in ({"channel": "chrome"}, {"channel": "msedge"}, {}):
        try:
            return pw.chromium.launch(headless=True, **kw)
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
    raise SystemExit(f"[FAIL] Unable to launch headless Playwright Chromium: {last_exc}")


def check_layer4_dual_viewport_smoke() -> dict[str, Any]:
    import httpx
    from playwright.sync_api import sync_playwright

    probes_dir = str((ROOT / ".agents" / "skills" / "verify-knowweave" / "scripts").resolve())
    if probes_dir not in sys.path:
        sys.path.insert(0, probes_dir)
    from ui_probes import (  # type: ignore[import-not-found]
        probe_collapsed_sidebar_tooltip,
        probe_multiline_composer,
        probe_tab_click_stability,
        run_ui_audit,
    )

    t0 = _step("Layer 4: 桌面 (1280×800) 与手机 (360×780) 双视口全 7 项一级目的地 + U1–U12 感官巡检 + EN 零 CJK UI 壳冒烟")
    port = _pick_ephemeral_port()
    base_url = f"http://127.0.0.1:{port}"
    viewport_reports: dict[str, Any] = {}
    en_chrome_checked: list[str] = []

    with tempfile.TemporaryDirectory(prefix="kw-preflight-l4-", ignore_cleanup_errors=True) as td:
        td_path = pathlib.Path(td).resolve()
        kw_data = td_path / "data"
        kw_vault = td_path / "vault"
        kw_data.mkdir(parents=True, exist_ok=True)
        kw_vault.mkdir(parents=True, exist_ok=True)

        env = {
            **os.environ,
            "KW_TESTING": "1",
            "KW_DATA": str(kw_data),
            "KW_VAULT": str(kw_vault),
            "NO_PROXY": "127.0.0.1,localhost",
            "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring",
            "PYTHONUTF8": "1",
        }
        cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--app-dir",
            str(ROOT / "backend"),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--no-access-log",
        ]
        creationflags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == "nt" else 0
        stdout_log = td_path / "uvicorn.stdout.log"
        stderr_log = td_path / "uvicorn.stderr.log"

        with open(stdout_log, "wb") as f_out, open(stderr_log, "wb") as f_err:
            proc = subprocess.Popen(
                cmd,
                cwd=str(ROOT),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=f_out,
                stderr=f_err,
                creationflags=creationflags,
                start_new_session=(os.name != "nt"),
            )

        try:
            # 1) Wait for server readiness & seed demo content on isolated temp DB/vault
            deadline = time.monotonic() + 30.0
            ready = False
            last_err = ""
            with httpx.Client(timeout=5.0, trust_env=False) as client:
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        last_err = f"uvicorn exited early with code {proc.returncode}"
                        break
                    try:
                        rh = client.get(f"{base_url}/api/health")
                        if rh.status_code == 200:
                            hd = rh.json()
                            missing_r = [r for r in EXPECTED_ROUTERS if r not in (hd.get("routers") or [])]
                            if hd.get("ok") and not missing_r:
                                rp = client.get(f"{base_url}/api/system/preferences")
                                if rp.status_code == 200:
                                    ready = True
                                    break
                                last_err = f"prefs={rp.status_code}"
                            else:
                                last_err = f"missing_routers={missing_r}"
                    except Exception as exc:  # noqa: BLE001
                        last_err = f"{type(exc).__name__}: {exc}"
                    time.sleep(0.25)

                if not ready:
                    err_tail = stderr_log.read_text(encoding="utf-8", errors="replace")[-1500:] if stderr_log.exists() else ""
                    raise SystemExit(f"[FAIL] Layer 4 server failed readiness ({last_err}):\n{err_tail}")

                rs = client.post(f"{base_url}/api/system/seed-demo", timeout=30.0)
                if rs.status_code != 200 or not rs.json().get("ok"):
                    raise SystemExit(f"[FAIL] Layer 4 seed-demo failed ({rs.status_code}): {rs.text[:300]}")

            # 2) Drive Desktop (1280x800) and Mobile (360x780) across all 7 primary destinations
            with sync_playwright() as pw:
                browser = _launch_chromium(pw)
                try:
                    for vw, vh, is_mob in ((1280, 800, False), (360, 780, True)):
                        vp_key = f"{vw}x{vh}"
                        ctx = browser.new_context(
                            viewport={"width": vw, "height": vh},
                            locale="zh-CN",
                            is_mobile=is_mob,
                            has_touch=is_mob,
                        )
                        ctx.set_default_timeout(12000)
                        page = ctx.new_page()
                        console_errors: list[str] = []
                        page_errors: list[str] = []
                        http_errors: list[str] = []
                        request_failures: list[str] = []

                        def _on_req_failed(req: Any, bucket: list[str] = request_failures) -> None:
                            err_txt = str(req.failure or "")
                            url_txt = str(req.url or "")
                            # Ignore benign Chromium navigation/SSE teardown aborts only when not an API failure
                            if "ERR_ABORTED" in err_txt and "/api/" not in url_txt:
                                return
                            bucket.append(f"{err_txt}:{url_txt}")

                        page.on("console", lambda m, b=console_errors: b.append(m.text) if m.type == "error" else None)
                        page.on("pageerror", lambda e, b=page_errors: b.append(str(e)))
                        page.on("response", lambda r, b=http_errors: b.append(f"{r.status}:{r.url}") if r.status >= 400 else None)
                        page.on("requestfailed", _on_req_failed)

                        page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                        page.wait_for_selector("#shell", state="visible", timeout=12000)
                        if page.locator("#btnObSkip").is_visible():
                            page.click("#btnObSkip")
                            page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                        visited: list[str] = []
                        max_overflow_x = 0
                        ui_audit_errors: list[dict[str, Any]] = []

                        if is_mob:
                            # Scheme 2 contract: mobile floating ball is OFF by default and MUST NOT block bottom taps
                            spiro_state = page.evaluate(
                                """([vw, vh]) => {
                                    const root = document.querySelector('.spiro-float-root');
                                    const hit = document.getElementById('spiroCoreHit');
                                    const rootCs = root ? getComputedStyle(root) : null;
                                    const hitCs = hit ? getComputedStyle(hit) : null;
                                    const hitRect = hit ? hit.getBoundingClientRect() : null;
                                    const cornerEl = document.elementFromPoint(Math.max(8, vw - 36), Math.max(8, vh - 36));
                                    const blocksCorner = Boolean(
                                        cornerEl && (
                                            cornerEl.id === 'spiroCoreHit' ||
                                            cornerEl.closest?.('.spiro-float-root') ||
                                            cornerEl.closest?.('#kwSpiroSwitchDock')
                                        )
                                    );
                                    const rootHidden = !root || root.classList.contains('is-hidden') || rootCs.display === 'none' || rootCs.visibility === 'hidden' || rootCs.pointerEvents === 'none';
                                    const hitHidden = !hit || hitCs.display === 'none' || hitCs.visibility === 'hidden' || hitCs.pointerEvents === 'none' || (hitRect && hitRect.width === 0 && hitRect.height === 0);
                                    return { rootHidden, hitHidden, blocksCorner };
                                }""",
                                [vw, vh],
                            )
                            if not (spiro_state["rootHidden"] or spiro_state["hitHidden"]) or spiro_state["blocksCorner"]:
                                raise SystemExit(
                                    f"[FAIL] Layer 4 [{vp_key}] default mobile floating ball must be hidden and non-blocking: {spiro_state}"
                                )

                        for dest in PRIMARY_DESTINATIONS:
                            if not is_mob:
                                if page.evaluate('() => Boolean(document.getElementById("view-studio")?.classList.contains("is-modal-overlay"))'):
                                    page.keyboard.press("Escape")
                                    page.wait_for_timeout(140)
                                page.click(f'#mainNav button[data-view="{dest}"]')
                            else:
                                # Scheme 2: open shared mobile drawer via currently active view/layer's ≡ button, then click #mainNav destination
                                active_menu_sel = (
                                    "#view-chat.active #homeDailyLayer.active .kw-mob-menu-btn, "
                                    "#view-chat.active #homeChatLayer.active .kw-mob-menu-btn, "
                                    "#view-notes.active .kw-mob-menu-btn, "
                                    "#view-graph.active .kw-mob-menu-btn, "
                                    "#view-learn.active .kw-mob-menu-btn, "
                                    "#view-media.active .kw-mob-menu-btn, "
                                    "#view-studio.active .kw-mob-menu-btn"
                                )
                                menu_btn = page.locator(active_menu_sel).locator("visible=true").first
                                menu_btn.wait_for(state="visible", timeout=8000)
                                menu_btn.click()
                                page.wait_for_selector("#sidebar.mob-open", state="visible", timeout=8000)
                                nav_sel = f'#sidebar.mob-open #mainNav button[data-view="{dest}"]'
                                page.wait_for_selector(nav_sel, state="visible", timeout=8000)
                                page.click(nav_sel)

                            page.wait_for_timeout(380)

                            probe = page.evaluate(
                                """(dest) => {
                                    let activeEl = null;
                                    if (dest === 'daily') activeEl = document.querySelector('#view-chat.active #homeDailyLayer.active');
                                    else if (dest === 'chat') activeEl = document.querySelector('#view-chat.active #homeChatLayer.active');
                                    else activeEl = document.querySelector('#view-' + dest + '.active');
                                    const doc = document.documentElement;
                                    const overflowX = Math.max(0, doc.scrollWidth - doc.clientWidth, document.body.scrollWidth - doc.clientWidth);
                                    const textLen = activeEl ? (activeEl.innerText || '').trim().length : 0;
                                    return { active: Boolean(activeEl), overflowX, textLen };
                                }""",
                                dest,
                            )
                            if not probe["active"]:
                                raise SystemExit(f"[FAIL] Layer 4 [{vp_key}] destination '{dest}' did not become active")
                            if probe["textLen"] < 10:
                                raise SystemExit(f"[FAIL] Layer 4 [{vp_key}] destination '{dest}' rendered empty content (len={probe['textLen']})")
                            if probe["overflowX"] > 0:
                                raise SystemExit(f"[FAIL] Layer 4 [{vp_key}] destination '{dest}' horizontal overflow={probe['overflowX']}px")
                            max_overflow_x = max(max_overflow_x, int(probe["overflowX"]))

                            # Core interactive checks + perceptual UI audit (U1-U12) on ALL 7 destinations
                            audit_res = run_ui_audit(page, view=dest)
                            ui_audit_errors.extend(f for f in (audit_res.get("findings") or []) if f.get("severity") == "error")

                            if dest == "daily":
                                has_daily_ctl = page.evaluate("() => document.querySelectorAll('#homeDailyLayer button').length > 0")
                                if not has_daily_ctl:
                                    raise SystemExit(f"[FAIL] Layer 4 [{vp_key}] daily destination missing interactive buttons")
                                if not is_mob:
                                    ui_audit_errors.extend(
                                        f for f in probe_collapsed_sidebar_tooltip(page, view="daily") if f.get("severity") == "error"
                                    )
                            elif dest == "chat":
                                chat_input = page.locator("#input-0, #view-chat textarea").first
                                chat_input.wait_for(state="visible", timeout=6000)
                                chat_input.click()
                                chat_input.blur()
                                page.wait_for_timeout(160)
                                ui_audit_errors.extend(
                                    f for f in probe_multiline_composer(page, view="chat") if f.get("severity") == "error"
                                )
                            elif dest == "notes":
                                if not is_mob:
                                    page.locator("#btnNewNote").wait_for(state="visible", timeout=6000)
                                else:
                                    has_note_ui = page.evaluate(
                                        """() => {
                                            const v = document.getElementById('view-notes');
                                            if (!v) return false;
                                            return Array.from(v.querySelectorAll('button, textarea, .prose')).some((el) => {
                                                const r = el.getBoundingClientRect();
                                                return r.width > 0 && r.height > 0;
                                            });
                                        }"""
                                    )
                                    if not has_note_ui:
                                        raise SystemExit(f"[FAIL] Layer 4 [{vp_key}] notes destination missing visible interactive UI")
                            elif dest == "graph":
                                has_graph_ui = page.evaluate(
                                    """() => {
                                        const v = document.getElementById('view-graph');
                                        if (!v) return false;
                                        return Array.from(v.querySelectorAll('canvas, svg, button')).some((el) => {
                                            const r = el.getBoundingClientRect();
                                            return r.width > 0 && r.height > 0;
                                        });
                                    }"""
                                )
                                if not has_graph_ui:
                                    raise SystemExit(f"[FAIL] Layer 4 [{vp_key}] graph destination missing visible interactive UI")
                            elif dest == "learn":
                                ui_audit_errors.extend(
                                    f for f in probe_tab_click_stability(page, "#learnTabSeg", view="learn") if f.get("severity") == "error"
                                )
                                wrong_tab = page.locator('#learnTabSeg button[data-t="wrong"]').first
                                wrong_tab.wait_for(state="visible", timeout=6000)
                                wrong_tab.click()
                                page.wait_for_timeout(180)
                                prac_tab = page.locator('#learnTabSeg button[data-t="practice"]').first
                                prac_tab.wait_for(state="visible", timeout=6000)
                                prac_tab.click()
                                page.wait_for_timeout(150)
                            elif dest == "media":
                                imp_btn = page.locator("#btnMediaImportModal").first
                                imp_btn.wait_for(state="visible", timeout=6000)
                                imp_btn.click()
                                page.wait_for_selector("#modalRoot:not(.hidden)", state="visible", timeout=5000)
                                modal_audit = run_ui_audit(page, view="media:import_modal")
                                ui_audit_errors.extend(f for f in (modal_audit.get("findings") or []) if f.get("severity") == "error")
                                page.keyboard.press("Escape")
                                page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)
                            elif dest == "studio":
                                if not is_mob:
                                    page.wait_for_selector("#studioContent", state="visible", timeout=6000)
                                    bg_sub = page.locator("#studioSubTabsHost [data-st-subtab='set_bg']").first
                                    if bg_sub.count() and bg_sub.is_visible():
                                        bg_sub.click()
                                        page.wait_for_timeout(320)
                                        bg_audit = run_ui_audit(page, view="studio:set_bg")
                                        ui_audit_errors.extend(f for f in (bg_audit.get("findings") or []) if f.get("severity") == "error")
                                    page.keyboard.press("Escape")
                                    page.wait_for_timeout(140)
                                else:
                                    page.locator("#view-studio .st-mob-index-page, #view-studio button").first.wait_for(state="visible", timeout=6000)
                                    # Verify mobile Settings detail switch alignment & live BG canvas
                                    bg_row = page.locator("#view-studio button, #view-studio [role='button']", has_text="背景纹理与动效").first
                                    if bg_row.count() and bg_row.is_visible():
                                        bg_row.click()
                                        page.wait_for_timeout(380)
                                        mbg_audit = run_ui_audit(page, view="studio:mob_bg")
                                        ui_audit_errors.extend(f for f in (mbg_audit.get("findings") or []) if f.get("severity") == "error")
                                        page.evaluate(
                                            """() => {
                                              const b = Array.from(document.querySelectorAll('#view-studio button')).find(x => {
                                                const r = x.getBoundingClientRect();
                                                return r.left < 80 && r.top < 80 && r.width > 0;
                                              });
                                              if (b) b.click();
                                            }"""
                                        )
                                        page.wait_for_timeout(260)
                                    # Verify unified mobile ≡ drawer navigates cleanly back out of Settings to Today
                                    menu_btn = page.locator("#view-studio .kw-mob-menu-btn >> visible=true").first
                                    menu_btn.wait_for(state="visible", timeout=6000)
                                    menu_btn.click()
                                    page.wait_for_selector("#sidebar.mob-open", state="visible", timeout=6000)
                                    page.click('#sidebar.mob-open #mainNav button[data-view="daily"]')
                                    page.wait_for_timeout(200)

                            visited.append(dest)

                        if ui_audit_errors:
                            raise SystemExit(
                                f"[FAIL] Layer 4 [{vp_key}] perceptual UI audit (U1-U12) detected {len(ui_audit_errors)} defects: {ui_audit_errors[:5]}"
                            )
                        if console_errors or page_errors or http_errors or request_failures:
                            raise SystemExit(
                                f"[FAIL] Layer 4 [{vp_key}] runtime errors: console={console_errors} "
                                f"page={page_errors} http={http_errors} requestfailed={request_failures}"
                            )
                        viewport_reports[vp_key] = {
                            "destinations": visited,
                            "console_errors": len(console_errors),
                            "page_errors": len(page_errors),
                            "http_errors": len(http_errors),
                            "request_failures": len(request_failures),
                            "max_overflow_x": max_overflow_x,
                        }
                        ctx.close()

                    # 3) English (/?lang=en) zero-CJK UI chrome check across key views
                    en_ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="en-US")
                    en_ctx.set_default_timeout(12000)
                    en_page = en_ctx.new_page()
                    en_console_errors: list[str] = []
                    en_page_errors: list[str] = []
                    en_http_errors: list[str] = []
                    en_req_failures: list[str] = []

                    def _on_en_req_failed(req: Any) -> None:
                        err_txt = str(req.failure or "")
                        url_txt = str(req.url or "")
                        if "ERR_ABORTED" in err_txt and "/api/" not in url_txt:
                            return
                        en_req_failures.append(f"{err_txt}:{url_txt}")

                    en_page.on("console", lambda m: en_console_errors.append(m.text) if m.type == "error" else None)
                    en_page.on("pageerror", lambda e: en_page_errors.append(str(e)))
                    en_page.on("response", lambda r: en_http_errors.append(f"{r.status}:{r.url}") if r.status >= 400 else None)
                    en_page.on("requestfailed", _on_en_req_failed)

                    en_page.goto(f"{base_url}/?lang=en", wait_until="networkidle")
                    en_page.wait_for_selector("#shell", state="visible", timeout=12000)
                    if en_page.locator("#btnObSkip").is_visible():
                        en_page.click("#btnObSkip")
                        en_page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                    en_cjk_leaks: list[str] = []
                    en_views = (
                        ("nav", None, "#mainNav button, #btnRailBrand .brand-text, #btnNewChat"),
                        ("learn", "learn", "#learnTabSeg button"),
                        ("media", "media", "#btnMediaImportModal"),
                        ("studio", "studio", "#studioNavBar button, #studioSubTabs button"),
                    )
                    for tag, dest_to_click, selector in en_views:
                        if dest_to_click:
                            if en_page.evaluate('() => Boolean(document.getElementById("view-studio")?.classList.contains("is-modal-overlay"))'):
                                en_page.keyboard.press("Escape")
                                en_page.wait_for_timeout(120)
                            en_page.click(f'#mainNav button[data-view="{dest_to_click}"]')
                            en_page.wait_for_timeout(320)
                        texts = en_page.evaluate(
                            """(sel) => Array.from(document.querySelectorAll(sel))
                                .map((el) => (el.innerText || el.textContent || '').trim())
                                .filter(Boolean)""",
                            selector,
                        )
                        if not texts:
                            en_cjk_leaks.append(f"{tag}: selector `{selector}` matched 0 visible labels")
                        for lbl in texts:
                            if CJK_RE.search(lbl):
                                en_cjk_leaks.append(f"{tag}: CJK leaked in EN chrome `{lbl}`")
                        en_chrome_checked.append(tag)

                    if en_console_errors or en_page_errors or en_http_errors or en_req_failures:
                        raise SystemExit(
                            f"[FAIL] Layer 4 [en] runtime errors: console={en_console_errors} "
                            f"page={en_page_errors} http={en_http_errors} requestfailed={en_req_failures}"
                        )
                    if en_cjk_leaks:
                        raise SystemExit(
                            f"[FAIL] Layer 4 [/?lang=en] UI chrome CJK leaks ({len(en_cjk_leaks)}): {en_cjk_leaks[:10]} "
                            "— add missing EN translations in frontend/js/i18n_ui_en.js (NEVER edit frozen i18n_phrases.js)"
                        )
                    en_ctx.close()
                finally:
                    browser.close()
        finally:
            _kill_pid_tree(proc.pid)
            try:
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
            # Wait for port & OS file handles to close cleanly before TemporaryDirectory teardown (avoids Windows WinError 32 on kw.sqlite)
            stop_deadline = time.monotonic() + 5.0
            while _is_port_open(port) and time.monotonic() < stop_deadline:
                time.sleep(0.1)
            time.sleep(0.15)

    # Confirm ephemeral port closed cleanly
    server_stopped = not _is_port_open(port)
    if not server_stopped:
        raise SystemExit(f"[FAIL] Layer 4 ephemeral server port {port} remained open after teardown")

    _ok(t0, f"port={port}, 1280x800 (7/7) & 360x780 (7/7) + EN chrome ({len(en_chrome_checked)} views) clean, 0 errors, 0px overflow")
    return {
        "ok": True,
        "port": port,
        "server_stopped": server_stopped,
        "viewports": viewport_reports,
        "en_chrome_checked": en_chrome_checked,
    }


def check_layer3_version_ssot() -> dict[str, Any]:
    """Layer 3A-2: Verify single-source version.json matches Python, C# launcher/installer, and Android Gradle."""
    t0 = _step("Layer 3A-2: 单一版本真源 (version.json) 跨端一致性校验")
    sync_script = ROOT / "scripts" / "sync_version.py"
    if not sync_script.is_file():
        raise SystemExit(f"[FAIL] Layer 3A-2 Missing {sync_script}")
    res = subprocess.run(
        [sys.executable, str(sync_script), "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if res.returncode != 0:
        raise SystemExit(f"[FAIL] Layer 3A-2 Version SSOT drift:\n{res.stdout}\n{res.stderr}")
    msg = (res.stdout or "aligned").strip().splitlines()[-1]
    _ok(t0, msg.replace("[OK] ", ""))
    return {"ok": True, "detail": msg}


def main() -> None:
    ap = argparse.ArgumentParser(description="KnowWeave four-layer preflight verification gate")
    ap.add_argument(
        "--fast",
        action="store_true",
        help="Run Layer 1A (DB quick_check), Layer 2 (eval_suite), and Layer 3 (static contracts), skipping full pytest and Layer 4 browser smoke",
    )
    ap.add_argument(
        "--check-only",
        action="store_true",
        help="Verify frontend/ <-> mobile/www/ SHA-256 parity without mutating the working tree (fails if drifted, naming sync_web.mjs)",
    )
    args = ap.parse_args()

    t_all = time.perf_counter()
    # Layer 3: Static contracts, security & architecture guardrails
    check_repo_hygiene()
    check_layer3_version_ssot()
    check_layer3_android_security_contracts()
    check_mobile_web_parity(check_only=args.check_only)
    check_js_syntax()
    check_layer3_openapi_frontend_contract()
    check_layer3_css_contracts()
    check_zero_color_emoji()
    check_layer3_frontend_security_contracts()
    check_layer3_error_code_bilingual_parity()
    check_layer3_backend_architecture_contracts()

    # Layer 1A: Isolated DB schema + PRAGMA quick_check
    check_layer1_db_quick_check()

    # Layer 2: Agent Harness deterministic offline eval (>= 28 cases, 100% pass)
    check_layer2_eval_suite()

    if not args.fast:
        # Layer 1B: Full isolated pytest regression suite
        check_layer1_pytest()
        # Layer 4: Dual-viewport headless Chromium smoke (1280x800 & 360x780 across all 7 primary destinations + EN zero-CJK chrome)
        check_layer4_dual_viewport_smoke()

    total_s = round(time.perf_counter() - t_all, 2)
    mode_label = "fast (Layers 1A/2/3)" if args.fast else "full 4-layer release gate"
    print(f"\n[PREFLIGHT OK] All KnowWeave {mode_label} checks passed in {total_s}s.", flush=True)


if __name__ == "__main__":
    main()
