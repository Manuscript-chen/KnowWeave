"""KnowWeave v6.0 零端口冲突四层公开发版自动化总门禁（Four-Layer Release Preflight Gate）。

用法：
  backend\\.venv\\Scripts\\python.exe scripts\\preflight.py          # 一次性完整跑通全部四层门禁
  backend\\.venv\\Scripts\\python.exe scripts\\preflight.py --fast   # 跳过全量 pytest 与无头浏览器，仅跑静态/DB/评测门禁

四层门禁（对齐 AGENTS.md、Ticket 26 与 G-06 / G-11 / G-15）：
- Layer 1 (后端与数据库完整性): 隔离 SQLite 迁移 + PRAGMA quick_check == 'ok' + 全量隔离 pytest（零 PySocks 告警）；
- Layer 2 (Agent Harness 离线评测): 隔离运行 eval_suite（>= 28 项确定性评测 100% 通过）；
- Layer 3 (静态契约与资产卫生): Git 边界/密钥/路径卫生、Android minSdk 23+ 安全契约、frontend/ <-> mobile/www/ SHA-256 零漂移、
  ES Modules node --check、OpenAPI <-> 前端 API 客户端路由/方法契约、零生效毛玻璃、零业务 !important（仅 7 项减动效备案）、
  零彩色系统 Emoji、后端 ERR_* 与前端中英双语词典 100% 映射且 i18n_phrases.js 冻结；
- Layer 4 (双视口无头浏览器冒烟): 隔离随机高端口 (>=18765，绝不触碰 8765/8767) 在桌面 (1280x800) 与手机 (360x780)
  双视口走通全部 7 项一级目的地核心交互，零控制台报错、零页面异常、零 HTTP>=400、零横向溢出。
"""
from __future__ import annotations

import argparse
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

FORBIDDEN_EXTS = {".sqlite", ".sqlite3", ".db", ".exe", ".dll", ".apk", ".aab", ".jks", ".keystore", ".pem", ".key"}
FORBIDDEN_NAMES = {"secrets.json", ".env", "keystore.properties"}
MIN_EVAL_CASES = 28
SECRET_RE = re.compile(r"(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z\-_]{30,})")
LEAKED_PATH_RE = re.compile(r"/workspace/kw-supervise", re.IGNORECASE)
# 彩色系统 Emoji Unicode 区间（保留几何与数学单色符号 U+2000..U+2BFF）
COLOR_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\U0001F1E6-\U0001F1FF]")
TEXT_SCAN_EXTS = {".py", ".js", ".mjs", ".css", ".html", ".json", ".yml", ".yaml", ".bat", ".ps1", ".cs", ".java", ".gradle", ".xml", ".properties"}


def _step(title: str) -> float:
    print(f"\n==> {title}", flush=True)
    return time.perf_counter()


def _ok(t0: float, detail: str = "") -> None:
    ms = int((time.perf_counter() - t0) * 1000)
    suffix = f" ({detail})" if detail else ""
    print(f"    [PASS] {ms}ms{suffix}", flush=True)


def check_repo_hygiene() -> None:
    t0 = _step("Layer 3A: Git 追踪边界、密钥与构建机路径卫生检查")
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
    t0 = _step("Layer 3B: 双端 Web 静态资产同步与 SHA-256 零漂移检查")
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
    android_checked = 0
    if MOBILE_ANDROID_PUBLIC_DIR.exists():
        android_drifted: list[str] = []
        cap_runtime_files = {"cordova.js", "cordova_plugins.js", "capacitor-runtime.js"}
        ap_files = {
            p.relative_to(MOBILE_ANDROID_PUBLIC_DIR).as_posix(): p
            for p in MOBILE_ANDROID_PUBLIC_DIR.rglob("*")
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
            raise SystemExit(f"[FAIL] SHA-256 drift between mobile/www and android assets/public: {android_drifted}")
    extra = f" + {android_checked} android assets/public identical" if android_checked else ""
    _ok(t0, f"{len(fe_files)} files SHA-256 identical{extra}")


def check_js_syntax() -> None:
    t0 = _step("Layer 3C: 零构建 ES Modules 语法检查 (node --check)")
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
    t0 = _step("Layer 3F: 界面与提示词零彩色系统 Emoji 静态门禁")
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
    cleaned = _strip_css_comments_preserve_newlines(css_text)
    hits: list[tuple[int, str]] = []
    for line_no, line in enumerate(cleaned.splitlines(), 1):
        for m in re.finditer(r"(?:^|[;{\s])((?:-webkit-)?backdrop-filter\s*:\s*([^;}\n]+))", line, flags=re.I):
            val = re.sub(r"!important\b", "", m.group(2), flags=re.I).strip().lower()
            if val != "none":
                hits.append((line_no, m.group(1).strip()))
    return hits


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
        if not re.search(r"!important\b", raw_decl, flags=re.I):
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


def check_layer3_css_contracts(css_dir: pathlib.Path | None = None) -> dict[str, Any]:
    t0 = _step("Layer 3E: 零生效毛玻璃 (backdrop-filter) 与零业务 !important 静态契约")
    target_css_dir = css_dir or (FRONTEND_DIR / "css")
    blur_hits: list[str] = []
    biz_hits: list[str] = []
    allowed_counts: dict[str, int] = {}

    for name in CORE_CSS_FILES:
        fp = target_css_dir / name
        if not fp.is_file():
            raise SystemExit(f"[FAIL] Missing core stylesheet: {fp}")
        txt = fp.read_text(encoding="utf-8")
        for ln, decl in _find_active_backdrop_filters(txt):
            blur_hits.append(f"{name}:{ln} {decl}")
        biz, allowed = _audit_important_declarations(txt)
        for item in biz:
            biz_hits.append(f"{name}:{item['line']} {item['decl']}")
        if allowed:
            allowed_counts[name] = len(allowed)

    if css_dir is None:
        index_html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
        for ln, decl in _find_active_backdrop_filters(index_html):
            blur_hits.append(f"index.html:{ln} {decl}")
        for m_st in re.finditer(r"<style[^>]*>(.*?)</style>", index_html, flags=re.S | re.I):
            biz, st_allowed = _audit_important_declarations(m_st.group(1))
            for item in biz + st_allowed:
                biz_hits.append(f"index.html:<style>:{item['line']} {item['decl']}")
        store_js = (FRONTEND_DIR / "js" / "store_view.js").read_text(encoding="utf-8")
        for ln, decl in _find_active_backdrop_filters(store_js):
            blur_hits.append(f"store_view.js:{ln} {decl}")
        m_style = re.search(r"st\.textContent\s*=\s*`(.*?)`;", store_js, flags=re.S)
        if m_style:
            sv_biz, sv_all = _audit_important_declarations(m_style.group(1))
            for item in sv_biz + sv_all:
                biz_hits.append(f"store_view.js:{item['line']} {item['decl']}")

    if blur_hits:
        raise SystemExit(f"[FAIL] Active backdrop-filter detected: {blur_hits[:10]}")
    if biz_hits:
        raise SystemExit(f"[FAIL] Business !important detected: {biz_hits[:10]}")

    expected_allowed = {"app.css": 5, "skins.css": 2}
    if allowed_counts != expected_allowed:
        raise SystemExit(f"[FAIL] Unexpected @layer a11y reduced-motion !important inventory: got {allowed_counts}, expected {expected_allowed}")

    total_allowed = sum(allowed_counts.values())
    _ok(t0, f"0 active blur, 0 business !important ({total_allowed} inventoried @layer a11y reduced-motion)")
    return {
        "ok": True,
        "active_blur": 0,
        "business_important": 0,
        "allowed_reduced_motion": total_allowed,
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

    # Balanced template literal parser: converts top-level ${...} into {expr} placeholders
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


def _extract_js_api_calls(js_text: str) -> list[tuple[int, str | None, str, str]]:
    """Return list of (line_no, http_verb_or_None, normalized_path, raw_literal) for /api/... client calls."""
    method_map = {
        "get": "GET",
        "post": "POST",
        "put": "PUT",
        "patch": "PATCH",
        "del": "DELETE",
        "upload": "POST",
        "streamSSE": "POST",
    }
    call_re = re.compile(r"\b(?:api\.(get|post|put|patch|del|upload|streamSSE)|fetch|apiUrl)\s*\(")
    out: list[tuple[int, str | None, str, str]] = []
    for m in call_re.finditer(js_text):
        lit = _read_js_literal_arg(js_text, m.end())
        if lit is None:
            continue
        raw, _ = lit
        # Handle `${base}/api/...` or direct `/api/...`
        api_idx = raw.find("/api/")
        if api_idx < 0:
            continue
        prefix = raw[:api_idx]
        if prefix and not re.fullmatch(r"\$\{EXPR\}", prefix):
            continue
        tail = raw[api_idx:]
        # Strip literal query string
        path_only = tail.split("?", 1)[0]
        # Strip trailing query interpolation e.g. `/api/chat/sessions${EXPR}` (not preceded by `/`)
        path_only = re.sub(r"(?<!/)\$\{EXPR\}$", "", path_only)
        # Replace path parameter interpolations with `{param}`
        norm = path_only.replace("${EXPR}", "{param}").rstrip("/")
        if not norm.startswith("/api/"):
            continue
        line_no = js_text.count("\n", 0, m.start()) + 1
        verb = method_map.get(m.group(1)) if m.group(1) else None
        out.append((line_no, verb, norm, raw))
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
    t0 = _step("Layer 3D: OpenAPI 与前端 API 客户端路由/方法契约校验")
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
        for line_no, verb, norm, raw in _extract_js_api_calls(txt):
            checked += 1
            test_p = norm.replace("{param}", "PARAM")
            matches = [(p, verbs) for p, verbs, rx in compiled if rx.match(test_p)]
            if not matches:
                mismatches.append(f"{rel}:{line_no} {verb or 'FETCH'} {norm} (raw={raw})")
            elif verb is not None:
                allowed_verbs = set().union(*(v for _, v in matches))
                if verb not in allowed_verbs:
                    mismatches.append(f"{rel}:{line_no} {verb} {norm} not in {sorted(allowed_verbs)}")
    if mismatches:
        raise SystemExit(f"[FAIL] OpenAPI <-> Frontend contract mismatches ({len(mismatches)}):\n" + "\n".join(mismatches[:20]))
    _ok(t0, f"{checked} frontend API calls matched against {len(openapi_routes)} OpenAPI routes")
    return {
        "ok": True,
        "openapi_paths": len(openapi_routes),
        "checked_calls": checked,
        "mismatches": [],
    }


def check_layer3_error_code_bilingual_parity(extra_backend_codes: set[str] | None = None) -> dict[str, Any]:
    t0 = _step("Layer 3G: 后端 ERR_* 错误码与前端中英双语词典 100% 映射校验")
    err_re = re.compile(r"""["'](ERR_[A-Z0-9_]+)["']""")
    backend_codes: set[str] = set()
    app_dir = ROOT / "backend" / "app"
    for p in sorted(app_dir.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        for code in err_re.findall(p.read_text(encoding="utf-8", errors="ignore")):
            # Exclude bare prefix "ERR_" and Node.js permission-model error string "ERR_ACCESS_DENIED" in code_runner.py
            if code not in ("ERR_", "ERR_ACCESS_DENIED"):
                backend_codes.add(code)
    if extra_backend_codes:
        backend_codes.update(extra_backend_codes)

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
    missing = sorted(backend_codes - zh_set)
    if missing:
        raise SystemExit(f"[FAIL] Backend ERR_* codes missing in frontend/js/i18n_errors.js: {missing}")
    if rep["phMismatches"]:
        raise SystemExit(f"[FAIL] Error code placeholder mismatches: {rep['phMismatches'][:10]}")
    if rep["enCjk"]:
        raise SystemExit(f"[FAIL] CJK leaked in rendered EN error codes: {rep['enCjk'][:10]}")
    if rep["unresolved"]:
        raise SystemExit(f"[FAIL] Unresolved placeholders in rendered error codes: {rep['unresolved'][:10]}")

    diff_unstaged = subprocess.run(
        ["git", "diff", "--name-only", "frontend/js/i18n_phrases.js"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout.strip()
    diff_staged = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "frontend/js/i18n_phrases.js"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout.strip()
    phrases_frozen = (diff_unstaged == "" and diff_staged == "")
    if not phrases_frozen:
        raise SystemExit("[FAIL] Frozen file frontend/js/i18n_phrases.js was modified!")

    _ok(t0, f"{len(backend_codes)} backend ERR_* codes 100% aligned across zh-CN/en ({len(zh_set)} total keys)")
    return {
        "ok": True,
        "backend_codes": len(backend_codes),
        "frontend_keys": len(zh_set),
        "phrases_frozen": phrases_frozen,
    }


def check_layer3_android_security_contracts() -> dict[str, Any]:
    t0 = _step("Layer 3H: Android minSdk 23+、零 b64: 回退、分域网络安全与签名配置静态校验")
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
        raise SystemExit("[FAIL] AndroidManifest.xml must replace global usesCleartextTraffic=\"true\" with @xml/network_security_config")

    nsc_path = ROOT / "mobile" / "android" / "app" / "src" / "main" / "res" / "xml" / "network_security_config.xml"
    if not nsc_path.is_file():
        raise SystemExit(f"[FAIL] Missing {nsc_path.relative_to(ROOT).as_posix()}")
    nsc_root = ET.fromstring(nsc_path.read_text(encoding="utf-8"))
    base_cfgs = nsc_root.findall("base-config")
    if len(base_cfgs) != 1 or base_cfgs[0].attrib.get("cleartextTrafficPermitted") != "false":
        raise SystemExit("[FAIL] network_security_config.xml <base-config> must set cleartextTrafficPermitted=\"false\"")
    scoped_domains: set[str] = set()
    for dc in nsc_root.findall("domain-config"):
        if dc.attrib.get("cleartextTrafficPermitted") == "true":
            for dom in dc.findall("domain"):
                if dom.text:
                    d = dom.text.strip().lower()
                    if "*" in d or d.endswith(".com") or d.endswith(".org"):
                        raise SystemExit(f"[FAIL] Overly broad cleartext domain in network_security_config.xml: {d}")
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

    _ok(t0, f"minSdk={m_min.group(1)}, 0 b64:, XML-verified network_security_config, fail-closed release signing")
    return {"ok": True, "min_sdk": int(m_min.group(1))}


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
    try:
        with tempfile.TemporaryDirectory(prefix="kw-preflight-pytest-") as td:
            td_path = pathlib.Path(td).resolve()
            env = _isolated_backend_env(td_path)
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

    t0 = _step("Layer 4: 桌面 (1280×800) 与手机 (360×780) 双视口全 7 项一级目的地无头浏览器冒烟")
    port = _pick_ephemeral_port()
    base_url = f"http://127.0.0.1:{port}"
    viewport_reports: dict[str, Any] = {}

    with tempfile.TemporaryDirectory(prefix="kw-preflight-l4-") as td:
        td_path = pathlib.Path(td).resolve()
        kw_data = td_path / "data"
        kw_vault = td_path / "vault"
        kw_data.mkdir(parents=True, exist_ok=True)
        kw_vault.mkdir(parents=True, exist_ok=True)

        env = {
            **os.environ,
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
                        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                        page.on("pageerror", lambda e: page_errors.append(str(e)))
                        page.on("response", lambda r: http_errors.append(f"{r.status}:{r.url}") if r.status >= 400 else None)

                        page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                        page.wait_for_selector("#shell", state="visible", timeout=12000)
                        if page.locator("#btnObSkip").is_visible():
                            page.click("#btnObSkip")
                            page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                        visited: list[str] = []
                        max_overflow_x = 0

                        for dest in PRIMARY_DESTINATIONS:
                            if not is_mob:
                                if page.evaluate('() => Boolean(document.getElementById("view-studio")?.classList.contains("is-modal-overlay"))'):
                                    page.keyboard.press("Escape")
                                    page.wait_for_timeout(140)
                                page.click(f'#mainNav button[data-view="{dest}"]')
                            else:
                                dial_id = "nav_dialogue" if dest == "chat" else f"nav_{dest}"
                                page.wait_for_selector("#spiroCoreHit", state="visible", timeout=8000)
                                page.click("#spiroCoreHit")
                                dial_sel = f'.spiro-dial-item[data-dial-id="{dial_id}"]'
                                page.wait_for_selector(dial_sel, state="visible", timeout=8000)
                                page.click(dial_sel)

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

                            # Core interactive checks on ALL 7 destinations across BOTH desktop (1280x800) & mobile (360x780)
                            if dest == "daily":
                                has_daily_ctl = page.evaluate("() => document.querySelectorAll('#homeDailyLayer button').length > 0")
                                if not has_daily_ctl:
                                    raise SystemExit(f"[FAIL] Layer 4 [{vp_key}] daily destination missing interactive buttons")
                            elif dest == "chat":
                                chat_input = page.locator("#chatInput, #view-chat textarea").first
                                chat_input.wait_for(state="visible", timeout=6000)
                                chat_input.click()
                                chat_input.blur()
                                page.wait_for_timeout(160)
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
                                wrong_tab = page.locator('#learnTabSeg button[data-t="wrong"]')
                                if wrong_tab.count() and wrong_tab.first.is_visible():
                                    wrong_tab.first.click()
                                    page.wait_for_timeout(180)
                                    prac_tab = page.locator('#learnTabSeg button[data-t="practice"]')
                                    if prac_tab.count() and prac_tab.first.is_visible():
                                        prac_tab.first.click()
                                        page.wait_for_timeout(150)
                            elif dest == "media":
                                imp_btn = page.locator("#btnMediaImportModal")
                                if imp_btn.count() and imp_btn.first.is_visible():
                                    imp_btn.first.click()
                                    page.wait_for_selector("#modalRoot:not(.hidden)", state="visible", timeout=5000)
                                    page.keyboard.press("Escape")
                                    page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)
                            elif dest == "studio":
                                if not is_mob:
                                    page.wait_for_selector("#studioContent", state="visible", timeout=6000)
                                    page.keyboard.press("Escape")
                                    page.wait_for_timeout(140)
                                else:
                                    page.locator("#view-studio .st-mob-index-page, #view-studio button").first.wait_for(state="visible", timeout=6000)
                                    # Verify mobile dial navigates cleanly back out of Settings to Today
                                    page.click("#spiroCoreHit")
                                    page.wait_for_selector('.spiro-dial-item[data-dial-id="nav_daily"]', state="visible", timeout=6000)
                                    page.click('.spiro-dial-item[data-dial-id="nav_daily"]')
                                    page.wait_for_timeout(200)

                            visited.append(dest)

                        if console_errors or page_errors or http_errors:
                            raise SystemExit(
                                f"[FAIL] Layer 4 [{vp_key}] runtime errors: console={console_errors} page={page_errors} http={http_errors}"
                            )
                        viewport_reports[vp_key] = {
                            "destinations": visited,
                            "console_errors": len(console_errors),
                            "page_errors": len(page_errors),
                            "http_errors": len(http_errors),
                            "max_overflow_x": max_overflow_x,
                        }
                        ctx.close()
                finally:
                    browser.close()
        finally:
            _kill_pid_tree(proc.pid)
            try:
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass

    # Confirm ephemeral port closed cleanly
    stop_deadline = time.monotonic() + 5.0
    while _is_port_open(port) and time.monotonic() < stop_deadline:
        time.sleep(0.1)
    server_stopped = not _is_port_open(port)
    if not server_stopped:
        raise SystemExit(f"[FAIL] Layer 4 ephemeral server port {port} remained open after teardown")

    _ok(t0, f"port={port}, 1280x800 (7/7) & 360x780 (7/7) clean, 0 errors, 0px overflow")
    return {
        "ok": True,
        "port": port,
        "server_stopped": server_stopped,
        "viewports": viewport_reports,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="KnowWeave four-layer preflight verification gate")
    ap.add_argument("--fast", action="store_true", help="Run Layer 1A (DB quick_check), Layer 2 (eval_suite), and Layer 3 (static contracts), skipping full pytest and Layer 4 browser smoke")
    args = ap.parse_args()

    t_all = time.perf_counter()
    # Layer 3: Static contracts & hygiene
    check_repo_hygiene()
    check_layer3_android_security_contracts()
    check_mobile_web_parity()
    check_js_syntax()
    check_layer3_openapi_frontend_contract()
    check_layer3_css_contracts()
    check_zero_color_emoji()
    check_layer3_error_code_bilingual_parity()

    # Layer 1A: Isolated DB schema + PRAGMA quick_check
    check_layer1_db_quick_check()

    # Layer 2: Agent Harness deterministic offline eval (>= 28 cases, 100% pass)
    check_layer2_eval_suite()

    if not args.fast:
        # Layer 1B: Full isolated pytest regression suite
        check_layer1_pytest()
        # Layer 4: Dual-viewport headless Chromium smoke (1280x800 & 360x780 across all 7 primary destinations)
        check_layer4_dual_viewport_smoke()

    total_s = round(time.perf_counter() - t_all, 2)
    mode_label = "fast (Layers 1A/2/3)" if args.fast else "full 4-layer release gate"
    print(f"\n[PREFLIGHT OK] All KnowWeave {mode_label} checks passed in {total_s}s.", flush=True)


if __name__ == "__main__":
    main()
