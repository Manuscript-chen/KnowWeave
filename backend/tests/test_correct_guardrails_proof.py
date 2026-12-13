"""Negative-probe proof suite for every `/correct` deterministic guardrail in `scripts/preflight.py`.

Every test constructs a synthetic copy of a REAL past mistake from Tickets 01–26 or Audit Pass 1
and proves the corresponding preflight guardrail goes RED (`SystemExit`) with an actionable error
message naming the exact replacement file, function, or rule — plus verifies non-regression on the
`pyramid.summaries_for` unrouted-embedding guard.
"""
from __future__ import annotations

import asyncio
import importlib.util
import subprocess
from pathlib import Path

import numpy as np
import pytest

WT_ROOT = Path(__file__).resolve().parents[2]


def _load_preflight():
    pf_path = WT_ROOT / "scripts" / "preflight.py"
    spec = importlib.util.spec_from_file_location("kw_preflight_correct_proof", pf_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _copy_core_css(dst_dir: Path) -> None:
    dst_dir.mkdir(parents=True, exist_ok=True)
    src_dir = WT_ROOT / "frontend" / "css"
    for name in ("tokens.css", "app.css", "spiro.css", "skins.css"):
        (dst_dir / name).write_text((src_dir / name).read_text(encoding="utf-8"), encoding="utf-8")


# =====================================================================
# 1. Layer 3I-1: Data-path isolation (past catalog_store.py mistake)
# =====================================================================
def test_proof01_hardcoded_backend_data_path_fails_layer3i(tmp_path):
    pf = _load_preflight()

    # 1a) Path division `_project_root() / "backend" / "data"`
    bad_dir1 = tmp_path / "case_binop"
    bad_dir1.mkdir()
    (bad_dir1 / "catalog_store.py").write_text(
        'from pathlib import Path\n'
        'def _dir():\n'
        '    return Path(__file__).resolve().parents[2] / "backend" / "data" / "downloaded_kbs"\n',
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc1:
        pf.check_layer3_backend_architecture_contracts(app_dir=bad_dir1)
    assert "config.data_dir()" in str(exc1.value)

    # 1b) Hardcoded string literal `"backend/vault"`
    bad_dir2 = tmp_path / "case_str"
    bad_dir2.mkdir()
    (bad_dir2 / "leak_vault.py").write_text(
        'DEFAULT_VAULT = "backend/vault"\n',
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc2:
        pf.check_layer3_backend_architecture_contracts(app_dir=bad_dir2)
    assert "config.vault_dir()" in str(exc2.value)

    # 1c) Module docstring mentioning backend/data must NOT false-positive
    ok_dir = tmp_path / "case_docstring"
    ok_dir.mkdir()
    (ok_dir / "clean_mod.py").write_text(
        '"""Stores files via config.data_dir() (previously backend/data)."""\n'
        'def ok() -> int:\n'
        '    return 1\n',
        encoding="utf-8",
    )
    res = pf.check_layer3_backend_architecture_contracts(app_dir=ok_dir)
    assert res["ok"] is True


# =====================================================================
# 2. Layer 3I-2: Single outbound HTTP gateway (past mcp_client / exercises mistake)
# =====================================================================
def test_proof02_bare_httpx_and_urlopen_fail_layer3i(tmp_path):
    pf = _load_preflight()

    # 2a) Past mistake: bare `async with httpx.AsyncClient() as client: await client.post(...)`
    bad_bare = tmp_path / "bare_async"
    bad_bare.mkdir()
    (bad_bare / "mcp_client.py").write_text(
        "import httpx\n"
        "async def call(url):\n"
        "    async with httpx.AsyncClient() as client:\n"
        "        return await client.post(url)\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_bare:
        pf.check_layer3_backend_architecture_contracts(app_dir=bad_bare)
    assert "net_guard.safe_request()" in str(exc_bare.value)

    # 2b) Even with follow_redirects=False, direct `client.get(url)` bypassing net_guard.safe_request MUST fail
    bad_direct = tmp_path / "direct_get"
    bad_direct.mkdir()
    (bad_direct / "exercises.py").write_text(
        "import httpx\n"
        "async def fetch(url):\n"
        "    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:\n"
        "        return await client.get(url)\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_direct:
        pf.check_layer3_backend_architecture_contracts(app_dir=bad_direct)
    assert "net_guard.safe_request()" in str(exc_direct.value)

    # 2c) Bare urllib.request.urlopen and top-level httpx.get MUST fail
    bad_url = tmp_path / "urlopen_case"
    bad_url.mkdir()
    (bad_url / "bad_fetch.py").write_text(
        "import urllib.request\n"
        "def grab(u):\n"
        "    return urllib.request.urlopen(u)\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_url:
        pf.check_layer3_backend_architecture_contracts(app_dir=bad_url)
    assert "net_guard.safe_request()" in str(exc_url.value)

    # 2d) Safe pattern (`follow_redirects=False` + `net_guard.safe_request`) and explicit `# kw-net-allow:` pass
    ok_dir = tmp_path / "safe_http"
    ok_dir.mkdir()
    (ok_dir / "good.py").write_text(
        "import httpx\n"
        "from app import net_guard\n"
        "async def ok_fetch(url):\n"
        "    async with httpx.AsyncClient(timeout=5, follow_redirects=False) as cli:\n"
        "        return await net_guard.safe_request(cli, 'GET', url)\n"
        "def allowlisted(u):\n"
        "    return httpx.get(u)  # kw-net-allow: loopback self-check\n",
        encoding="utf-8",
    )
    assert pf.check_layer3_backend_architecture_contracts(app_dir=ok_dir)["ok"] is True


# =====================================================================
# 3. Layer 3G: Backend hardcoded CJK in raise / HTTPException / error_payload / notice_payload
# =====================================================================
def test_proof03_backend_hardcoded_cjk_raise_and_http_fail_layer3g(tmp_path):
    pf = _load_preflight()

    # 3a) Past accel.py mistake: `raise ValueError("矩阵维度不匹配")`
    bad_raise = tmp_path / "bad_raise"
    bad_raise.mkdir()
    (bad_raise / "accel.py").write_text(
        'def bad_dim():\n    raise ValueError("矩阵维度不匹配")\n',
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc1:
        pf.check_layer3_backend_zero_cjk_errors(app_dir=bad_raise)
    msg1 = str(exc1.value)
    assert "errors.py" in msg1 and "i18n_errors.js" in msg1

    # 3b) Hardcoded CJK inside HTTPException(detail=...)
    bad_http = tmp_path / "bad_http"
    bad_http.mkdir()
    (bad_http / "route.py").write_text(
        'from fastapi import HTTPException\n'
        'def boom():\n'
        '    return HTTPException(status_code=400, detail="参数不合法")\n',
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc2:
        pf.check_layer3_backend_zero_cjk_errors(app_dir=bad_http)
    assert "errors.py" in str(exc2.value) and "i18n_errors.js" in str(exc2.value)

    # 3c) Hardcoded CJK inside error_payload(...) / notice_payload(...)
    bad_sse = tmp_path / "bad_sse"
    bad_sse.mkdir()
    (bad_sse / "sse.py").write_text(
        'def ev():\n    return notice_payload("正在切换模型")\n',
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc3:
        pf.check_layer3_backend_zero_cjk_errors(app_dir=bad_sse)
    assert "errors.py" in str(exc3.value) and "i18n_errors.js" in str(exc3.value)


# =====================================================================
# 4. Layer 3G: Pinned i18n_phrases.js SHA-256 & frontend ERR_* parity
# =====================================================================
def test_proof04_mutated_i18n_phrases_and_unmapped_frontend_err_fail_layer3g(tmp_path):
    pf = _load_preflight()

    # 4a) Even a committed mutation to i18n_phrases.js fails pinned SHA-256 naming i18n_ui_en.js
    mutated = tmp_path / "i18n_phrases.js"
    orig = (WT_ROOT / "frontend" / "js" / "i18n_phrases.js").read_text(encoding="utf-8")
    mutated.write_text(orig + "\n// accidental edit\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_sha:
        pf.check_layer3_error_code_bilingual_parity(phrases_path=mutated)
    msg_sha = str(exc_sha.value)
    assert "i18n_ui_en.js" in msg_sha and "i18n_errors.js" in msg_sha

    # 4b) Unmapped frontend ERR_* literal fails Layer 3G naming i18n_errors.js
    bad_js = tmp_path / "bad_fe_err"
    bad_js.mkdir()
    (bad_js / "bad_view.js").write_text("export const CODE = 'ERR_UNMAPPED_FE_PROOF_42';\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_fe:
        pf.check_layer3_error_code_bilingual_parity(js_dir=bad_js)
    assert "i18n_errors.js" in str(exc_fe.value) and "ERR_UNMAPPED_FE_PROOF_42" in str(exc_fe.value)


# =====================================================================
# 5. Layer 3A: Broad secrets, personal paths in .md, and .gitignore guard
# =====================================================================
def test_proof05_broad_secrets_md_paths_and_gitignore_fail_layer3a(tmp_path):
    pf = _load_preflight()

    # Build all synthetic secrets & desktop paths dynamically at runtime so this test file stays 100% clean
    secret_samples = {
        "sk_proj.py": 'KEY = "' + "sk-" + "proj-" + "AbCdEfGhIjKlMnOpQrStUvWx0123"\
        + '"\n',
        "gemini.py": 'KEY = "' + "AI" + "zaSyDemoSyntheticKey0123456789abcdefg"\
        + '"\n',
        "github.py": 'KEY = "' + "gh" + "o_" + "DemoSyntheticOauthToken0123456789"\
        + '"\n',
        "aws.py": 'KEY = "' + "AK" + "IA" + "IOSFODNN7EXAMPLE"\
        + '"\n',
        "pem.md": "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIE...\n",
    }
    for fname, content in secret_samples.items():
        d = tmp_path / f"sec_{fname.replace('.', '_')}"
        d.mkdir()
        (d / fname).write_text(content, encoding="utf-8")
        with pytest.raises(SystemExit) as exc:
            pf.check_repo_hygiene(scan_root=d, check_gitignore=False)
        assert "secret-pattern" in str(exc.value), f"Expected secret-pattern for {fname}, got {exc.value}"

    # Personal desktop paths inside .md (Windows backslash, forward-slash, and macOS paths)
    win_leak = "C:" + "\\Users\\" + "Alice" + "\\Desktop\\knowweave-repo"
    win_slash_leak = "file:///C:" + "/Users/" + "Alice" + "/Desktop/knowweave-repo"
    mac_leak = "/Users/" + "bob" + "/Desktop/knowweave-repo"
    for label, leaked in (("win_md", win_leak), ("win_slash_md", win_slash_leak), ("mac_md", mac_leak)):
        d = tmp_path / label
        d.mkdir()
        (d / "plan.md").write_text(f"Workspace is `{leaked}`.\n", encoding="utf-8")
        with pytest.raises(SystemExit) as exc:
            pf.check_repo_hygiene(scan_root=d, check_gitignore=False)
        assert "leaked-machine-path" in str(exc.value) and "<REPO_ROOT>" in str(exc.value)

    # Non-false-positive checks: `desk-settings-primary4.png` and `# kw-fixture-path` line pass cleanly
    clean_d = tmp_path / "clean_hygiene"
    clean_d.mkdir()
    (clean_d / "notes.md").write_text(
        "- Visual proof: `desk-settings-primary4.png`\n"
        f"# kw-fixture-path {win_leak}\n",
        encoding="utf-8",
    )
    assert pf.check_repo_hygiene(scan_root=clean_d, check_gitignore=False)["ok"] is True

    # .gitignore bare `vault/` disaster (commit a2a740d) must fail Layer 3A EVEN WHEN store.py is ALREADY tracked!
    gi_repo = tmp_path / "gi_disaster"
    gi_repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=gi_repo, check=True)
    (gi_repo / "backend" / "app" / "vault").mkdir(parents=True)
    (gi_repo / "backend" / "app" / "vault" / "store.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "backend/app/vault/store.py"], cwd=gi_repo, check=True)
    (gi_repo / ".gitignore").write_text("vault/\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_gi:
        pf.check_gitignore_source_visibility(root=gi_repo)
    assert "/vault/" in str(exc_gi.value) and "backend/app/vault/store.py" in str(exc_gi.value)


# =====================================================================
# 6. Layer 3E: Multiline backdrop-filter, unlayered CSS, undefined var(--*), bare z-index, banned controls
# =====================================================================
def test_proof06_css_multiline_blur_unlayered_undef_var_zindex_and_banned_ui_fail_layer3e(tmp_path):
    pf = _load_preflight()

    # 6a) Multiline backdrop-filter:\n  blur(8px);
    d_blur = tmp_path / "css_ml_blur"
    _copy_core_css(d_blur)
    with (d_blur / "app.css").open("a", encoding="utf-8") as fh:
        fh.write("\n@layer components {\n  .ml-glass {\n    backdrop-filter:\n      blur(8px);\n  }\n}\n")
    with pytest.raises(SystemExit) as exc_blur:
        pf.check_layer3_css_contracts(css_dir=d_blur)
    assert "backdrop-filter" in str(exc_blur.value)

    # 6b) Unlayered ordinary CSS rule
    d_unlayered = tmp_path / "css_unlayered"
    _copy_core_css(d_unlayered)
    with (d_unlayered / "app.css").open("a", encoding="utf-8") as fh:
        fh.write("\n.unlayered-leak { color: var(--ink); }\n")
    with pytest.raises(SystemExit) as exc_ul:
        pf.check_layer3_css_contracts(css_dir=d_unlayered)
    assert "@layer" in str(exc_ul.value) and "tokens.css" in str(exc_ul.value)

    # 6c) Undefined var(--shadow-lg) without fallback
    d_var = tmp_path / "css_undef_var"
    _copy_core_css(d_var)
    with (d_var / "app.css").open("a", encoding="utf-8") as fh:
        fh.write("\n@layer components { .bad-shadow { box-shadow: var(--shadow-lg); } }\n")
    with pytest.raises(SystemExit) as exc_var:
        pf.check_layer3_css_contracts(css_dir=d_var)
    assert "--shadow-lg" in str(exc_var.value) and "tokens.css" in str(exc_var.value)

    # 6d) Bare numeric z-index: 230 (and mid-range new z-index: 80) outside tokens.css
    for z_val in (230, 80):
        d_z = tmp_path / f"css_z_{z_val}"
        _copy_core_css(d_z)
        with (d_z / "app.css").open("a", encoding="utf-8") as fh:
            fh.write(f"\n@layer components {{ .bad-z-{z_val} {{ z-index: {z_val}; }} }}\n")
        with pytest.raises(SystemExit) as exc_z:
            pf.check_layer3_css_contracts(css_dir=d_z)
        assert "tokens.css" in str(exc_z.value) and "--z-*" in str(exc_z.value)

    # 6e) Forbidden <input type="color"> and #mobileTabbar
    d_fe = tmp_path / "fe_banned_ui"
    _copy_core_css(d_fe / "css")
    (d_fe / "js").mkdir(parents=True)
    (d_fe / "index.html").write_text('<!doctype html><html><body><input type="color" id="c"></body></html>', encoding="utf-8")
    with pytest.raises(SystemExit) as exc_col:
        pf.check_layer3_css_contracts(css_dir=d_fe / "css", frontend_dir=d_fe)
    assert "studio_view.js" in str(exc_col.value)

    (d_fe / "index.html").write_text('<!doctype html><html><body><nav id="mobileTabbar"></nav></body></html>', encoding="utf-8")
    with pytest.raises(SystemExit) as exc_tab:
        pf.check_layer3_css_contracts(css_dir=d_fe / "css", frontend_dir=d_fe)
    assert "spiro_floating.js" in str(exc_tab.value)


# =====================================================================
# 7. Layer 3F: Frontend XSS & fail-closed native secret guards
# =====================================================================
def test_proof07_frontend_xss_and_native_secret_fallbacks_fail_layer3f(tmp_path):
    pf = _load_preflight()

    # 7a) markdown.js raw post-DOMPurify @@KWSLOT .replace(
    d_md = tmp_path / "sec_md"
    d_md.mkdir()
    (d_md / "markdown.js").write_text(
        "export function render(clean, slots) {\n"
        "  return clean.replace(/@@KWSLOT(\\d+)X@@/g, (_, i) => slots[Number(i)] || '');\n"
        "}\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_md:
        pf.check_layer3_frontend_security_contracts(js_dir=d_md)
    assert "TreeWalker" in str(exc_md.value)

    # 7b) <script type="text/plain"> injection risk
    d_sp = tmp_path / "sec_script_plain"
    d_sp.mkdir()
    (d_sp / "chat_view.js").write_text(
        'export const tpl = `<script type="text/plain" class="raw">${x}</script>`;\n',
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_sp:
        pf.check_layer3_frontend_security_contracts(js_dir=d_sp)
    assert "<template>" in str(exc_sp.value) and "esc()" in str(exc_sp.value)

    # 7c) mobile_direct_llm.js unguarded kw_sec_fb_ & !savedNative btoa(unescape( fallback
    d_mob1 = tmp_path / "sec_mob_fb"
    d_mob1.mkdir()
    (d_mob1 / "mobile_direct_llm.js").write_text(
        "export function nativeSecretSet(key, clean) {\n"
        "  try { if (window.KnowWeaveNative?.setSecret) return Boolean(window.KnowWeaveNative.setSecret(key, clean)); } catch {}\n"
        "  localStorage.setItem(`kw_sec_fb_${key}`, clean);\n"
        "  return true;\n"
        "}\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_m1:
        pf.check_layer3_frontend_security_contracts(js_dir=d_mob1)
    assert "KnowWeaveNative.setSecret" in str(exc_m1.value)

    d_mob2 = tmp_path / "sec_mob_btoa"
    d_mob2.mkdir()
    (d_mob2 / "mobile_direct_llm.js").write_text(
        "export function saveModelSecretKey(id, clean) {\n"
        "  let savedNative = false;\n"
        "  if (!savedNative) { localStorage.setItem(id, btoa(unescape(encodeURIComponent(clean)))); }\n"
        "}\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_m2:
        pf.check_layer3_frontend_security_contracts(js_dir=d_mob2)
    assert "KnowWeaveNative.setSecret" in str(exc_m2.value)

    # 7c-ii) Unclosed if(nativeShell) bypass + top-level arrow-function duplicate call bypass
    d_mob3 = tmp_path / "sec_mob_unclosed"
    d_mob3.mkdir()
    (d_mob3 / "mobile_direct_llm.js").write_text(
        "export function nativeSecretSet(key, clean) {\n"
        "  if (nativeShell) {\n"
        "    if (!clean) return false;\n"
        "    localStorage.setItem(`kw_sec_fb_${key}`, clean);\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_m3:
        pf.check_layer3_frontend_security_contracts(js_dir=d_mob3)
    assert "KnowWeaveNative.setSecret" in str(exc_m3.value)

    d_mob4 = tmp_path / "sec_mob_arrow"
    d_mob4.mkdir()
    (d_mob4 / "mobile_direct_llm.js").write_text(
        "export function nativeSecretSet(key, clean) {\n"
        "  if (nativeShell) { return false; }\n"
        "  localStorage.setItem(`kw_sec_fb_${key}`, clean);\n"
        "  return true;\n"
        "}\n"
        "const sneak = (key, clean) => localStorage.setItem(`kw_sec_fb_${key}`, clean);\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_m4:
        pf.check_layer3_frontend_security_contracts(js_dir=d_mob4)
    assert "KnowWeaveNative.setSecret" in str(exc_m4.value)

    # 7d) store_view.js unvalidated href="${esc(detail.source_url)}" AND completely unescaped href="${detail.source_url}"
    for label, snippet in (
        ("esc_only", 'export const h = (detail) => `<a href="${esc(detail.source_url)}">link</a>`;\n'),
        ("raw_only", 'export const h = (detail) => `<a href="${detail.source_url}">link</a>`;\n'),
    ):
        d_sv = tmp_path / f"sec_sv_{label}"
        d_sv.mkdir()
        (d_sv / "store_view.js").write_text(snippet, encoding="utf-8")
        with pytest.raises(SystemExit) as exc_sv:
            pf.check_layer3_frontend_security_contracts(js_dir=d_sv)
        assert "safeHttpUrl" in str(exc_sv.value) and "ui.js" in str(exc_sv.value)


# =====================================================================
# 8. Layer 3C ESM imports, Layer 3D multiline/fetch/api.js cache, Layer 3B --check-only
# =====================================================================
def test_proof08_broken_esm_import_dead_api_routes_and_check_only_drift(tmp_path):
    pf = _load_preflight()

    # 8a) Broken ESM named import fails Layer 3C naming missing symbol + target module
    d_esm = tmp_path / "esm_broken"
    d_esm.mkdir()
    (d_esm / "provider.js").write_text("export function realFn() { return 1; }\n", encoding="utf-8")
    (d_esm / "consumer.js").write_text("import { missingSymbol } from './provider.js?v=84';\nconsole.log(missingSymbol);\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_esm:
        pf.check_esm_import_export_integrity(js_dir=d_esm)
    assert "missingSymbol" in str(exc_esm.value) and "provider.js" in str(exc_esm.value)

    # 8b) Layer 3D catches multiline api.\npost, streamTurn, fetch wrong verb, and dead /api/daily in api.js
    for name, code in (
        ("ml.js", "export const f = () => api\n  .get('/api/dead/multiline-route');\n"),
        ("st.js", "export const f = (sid) => streamTurn(sid, '/api/chat/dead-stream', {});\n"),
        ("ft.js", "export const f = () => fetch('/api/health', { method: 'DELETE' });\n"),
        ("api.js", "function synthesizeOfflineFallback(m, p) { if (pathname === '/api/daily') return {}; }\n"),
    ):
        d_api = tmp_path / f"oa_{name}"
        d_api.mkdir()
        (d_api / name).write_text(code, encoding="utf-8")
        with pytest.raises(SystemExit):
            pf.check_layer3_openapi_frontend_contract(js_dir=d_api)

    # 8c) Layer 3B --check-only fails on drift naming sync_web.mjs WITHOUT mutating mobile_www_dir
    fe_d = tmp_path / "fe_sync"
    mw_d = tmp_path / "mw_sync"
    fe_d.mkdir()
    mw_d.mkdir()
    (fe_d / "app.js").write_text("export const v = 2;\n", encoding="utf-8")
    (mw_d / "app.js").write_text("export const v = 1;\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_sync:
        pf.check_mobile_web_parity(check_only=True, frontend_dir=fe_d, mobile_www_dir=mw_d)
    assert "sync_web.mjs" in str(exc_sync.value)
    assert (mw_d / "app.js").read_text(encoding="utf-8") == "export const v = 1;\n", "--check-only must not mutate mobile/www"


# =====================================================================
# 9. Layer 3H: Unregistered Android cleartext domain (`evil.net`)
# =====================================================================
def test_proof09_unregistered_android_cleartext_domain_fails_layer3h(tmp_path):
    pf = _load_preflight()
    bad_nsc = tmp_path / "network_security_config.xml"
    bad_nsc.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<network-security-config>\n"
        '  <base-config cleartextTrafficPermitted="false" />\n'
        '  <domain-config cleartextTrafficPermitted="true">\n'
        '    <domain includeSubdomains="false">localhost</domain>\n'
        '    <domain includeSubdomains="false">127.0.0.1</domain>\n'
        '    <domain includeSubdomains="true">evil.net</domain>\n'
        "  </domain-config>\n"
        "</network-security-config>\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc:
        pf.check_layer3_android_security_contracts(nsc_path=bad_nsc)
    assert "evil.net" in str(exc.value) and "allowlist" in str(exc.value).lower()


# =====================================================================
# 10. Layer 3I-3: Bare `except:` and silent `except Exception: pass` ratchet
# =====================================================================
def test_proof10_bare_and_silent_except_fail_layer3i(tmp_path):
    pf = _load_preflight()

    d_bare = tmp_path / "bare_ex"
    d_bare.mkdir()
    (d_bare / "db.py").write_text("def f():\n    try:\n        return 1\n    except:\n        return 0\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_bare:
        pf.check_layer3_backend_architecture_contracts(app_dir=d_bare)
    assert "log.warning" in str(exc_bare.value)

    d_silent = tmp_path / "silent_ex"
    d_silent.mkdir()
    (d_silent / "db.py").write_text("def f():\n    try:\n        return 1\n    except Exception:\n        pass\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_sil:
        pf.check_layer3_backend_architecture_contracts(app_dir=d_silent)
    assert "log.warning" in str(exc_sil.value)


# =====================================================================
# 11. Regression proof: graph/pyramid.py guards `qv is not None and v is not None`
# =====================================================================
def test_proof11_pyramid_summaries_for_handles_unrouted_embed_model_with_existing_vectors(monkeypatch):
    from app import db
    from app.graph import graph, pyramid
    from app.util import to_blob

    c = asyncio.run(graph.upsert_concept("傅里叶变换", "信号与系统", "时域与频域的积分变换", status="learning"))
    vec = np.ones(8, dtype=np.float32)
    db.update("concepts", "id", c["id"], {"embedding": to_blob(vec)})
    asyncio.run(pyramid.build_pyramid())

    async def _no_embed(texts):
        return [None for _ in texts]

    async def _noop_ensure():
        return 0

    monkeypatch.setattr(graph, "_embed", _no_embed)
    monkeypatch.setattr(graph, "ensure_embeddings", _noop_ensure)

    # Must NOT raise TypeError/AttributeError when qv is None while concept already has a stored embedding
    res = asyncio.run(pyramid.summaries_for("请讲讲傅里叶变换的直觉", budget_tokens=200))
    assert any(item["key"] == c["id"] for item in res)
