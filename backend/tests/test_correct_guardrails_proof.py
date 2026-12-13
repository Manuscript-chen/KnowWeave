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

    # 1b-ii) joinpath("backend", "data") and Path(__file__) ancestor chain / "data" or .joinpath("vault")
    for label, code in (
        ("joinpath_backend_data", 'from pathlib import Path\ndef f(): return Path(".").joinpath("backend", "data")\n'),
        ("file_parents_data", 'from pathlib import Path\ndef f(): return Path(__file__).resolve().parents[1] / "data"\n'),
        ("file_parent_vault", 'from pathlib import Path\ndef f(): return Path(__file__).parent.parent / "vault"\n'),
        ("file_joinpath_data", 'from pathlib import Path\ndef f(): return Path(__file__).resolve().parent.joinpath("data")\n'),
    ):
        d_bad = tmp_path / f"case_{label}"
        d_bad.mkdir()
        (d_bad / "leak.py").write_text(code, encoding="utf-8")
        with pytest.raises(SystemExit) as exc_p:
            pf.check_layer3_backend_architecture_contracts(app_dir=d_bad)
        assert "config." in str(exc_p.value), f"Expected Layer 3I-1 failure for {label}, got {exc_p.value}"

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

    # 2c-ii) Aliased imports (httpx as hx, from httpx import get/Client, http.client, requests, aiohttp) and providers/
    for label, rel_path, code in (
        ("httpx_alias", "a.py", "import httpx as hx\ndef f(u): return hx.get(u)\n"),
        ("httpx_from_get", "b.py", "from httpx import get\ndef f(u): return get(u)\n"),
        ("httpx_from_client", "c.py", "from httpx import Client as C\ndef f(): return C()\n"),
        ("http_client_https", "d.py", "import http.client\ndef f(h): return http.client.HTTPSConnection(h)\n"),
        ("requests_get", "e.py", "import requests\ndef f(u): return requests.get(u)\n"),
        ("aiohttp_session", "f.py", "import aiohttp\nasync def f(): return aiohttp.ClientSession()\n"),
        (
            "providers_missing_fr",
            "providers/custom.py",
            "import httpx\nasync def call(u):\n    async with httpx.AsyncClient() as c:\n        return await c.post(u)\n",
        ),
        (
            "providers_top_get",
            "providers/custom_get.py",
            "import httpx\ndef call(u):\n    return httpx.get(u)\n",
        ),
    ):
        d_http = tmp_path / f"http_{label}"
        target_file = d_http / rel_path
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_text(code, encoding="utf-8")
        with pytest.raises(SystemExit) as exc_h:
            pf.check_layer3_backend_architecture_contracts(app_dir=d_http)
        assert "Layer 3I-2" in str(exc_h.value), f"Expected Layer 3I-2 failure for {label}, got {exc_h.value}"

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

    # 3d) Single-function (including nested def inside if) local CJK variable assigned then passed to raise
    for label, code in (
        (
            "flat_fn",
            'def boom(flag):\n'
            '    msg = "本地变量中文报错"\n'
            '    if flag:\n'
            '        raise ValueError(msg)\n',
        ),
        (
            "nested_fn_in_if",
            'def outer(flag):\n'
            '    if flag:\n'
            '        def inner():\n'
            '            msg = "嵌套函数中文报错"\n'
            '            raise ValueError(msg)\n',
        ),
    ):
        bad_local = tmp_path / f"bad_local_cjk_{label}"
        bad_local.mkdir()
        (bad_local / "local_err.py").write_text(code, encoding="utf-8")
        with pytest.raises(SystemExit) as exc4:
            pf.check_layer3_backend_zero_cjk_errors(app_dir=bad_local)
        assert "errors.py" in str(exc4.value) and "i18n_errors.js" in str(exc4.value)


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

    # 4b) Unmapped frontend ERR_* literal (including backtick template literal!) fails Layer 3G naming i18n_errors.js
    bad_js = tmp_path / "bad_fe_err"
    bad_js.mkdir()
    (bad_js / "bad_view.js").write_text("export const CODE = 'ERR_UNMAPPED_FE_PROOF_42';\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_fe:
        pf.check_layer3_error_code_bilingual_parity(js_dir=bad_js)
    assert "i18n_errors.js" in str(exc_fe.value) and "ERR_UNMAPPED_FE_PROOF_42" in str(exc_fe.value)

    bad_js_bt = tmp_path / "bad_fe_err_bt"
    bad_js_bt.mkdir()
    (bad_js_bt / "bt_view.js").write_text("export const CODE = `ERR_UNMAPPED_BACKTICK_99`;\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_bt:
        pf.check_layer3_error_code_bilingual_parity(js_dir=bad_js_bt)
    assert "i18n_errors.js" in str(exc_bt.value) and "ERR_UNMAPPED_BACKTICK_99" in str(exc_bt.value)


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

    # 5a-ii) Forbidden .env.*, secrets.dpapi, .sqlite-wal, .sqlite-shm (while .env.example passes)
    for bad_name in (".env.local", ".env.production", "secrets.dpapi", "kw.sqlite-wal", "kw.sqlite-shm"):
        d_f = tmp_path / f"forbid_{bad_name.replace('.', '_')}"
        d_f.mkdir()
        (d_f / bad_name).write_text("dummy\n", encoding="utf-8")
        with pytest.raises(SystemExit) as exc_f:
            pf.check_repo_hygiene(scan_root=d_f, check_gitignore=False)
        assert bad_name in str(exc_f.value), f"Expected forbidden file {bad_name}, got {exc_f.value}"

    d_env_ex = tmp_path / "allow_env_example"
    d_env_ex.mkdir()
    (d_env_ex / ".env.example").write_text("KW_PORT=8765\n", encoding="utf-8")
    assert pf.check_repo_hygiene(scan_root=d_env_ex, check_gitignore=False)["ok"] is True

    # 5a-iii) Expanded TEXT_SCAN_EXTS (.sh, .txt, .cpp, .kt, .toml, .githooks/pre-commit) catch secrets
    for rel_sub in ("deploy.sh", "notes.txt", "native.cpp", "Helper.kt", "pyproject.toml", ".githooks/custom-hook"):
        d_ext = tmp_path / f"ext_{rel_sub.replace('/', '_').replace('.', '_')}"
        fp_ext = d_ext / rel_sub
        fp_ext.parent.mkdir(parents=True, exist_ok=True)
        fp_ext.write_text('TOKEN = "' + "sk-" + "proj-" + "AbCdEfGhIjKlMnOpQrStUvWx0123" + '"\n', encoding="utf-8")
        with pytest.raises(SystemExit) as exc_ext:
            pf.check_repo_hygiene(scan_root=d_ext, check_gitignore=False)
        assert "secret-pattern" in str(exc_ext.value), f"Expected secret scan on {rel_sub}, got {exc_ext.value}"

    # Personal host paths inside .md (Windows backslash, forward-slash, non-Desktop, and macOS paths)
    win_leak = "C:" + "\\Users\\" + "Alice" + "\\Desktop\\knowweave-repo"
    win_slash_leak = "file:///C:" + "/Users/" + "Alice" + "/Desktop/knowweave-repo"
    win_nondesk_leak = "C:" + "\\Users\\" + "Alice" + "\\Documents\\secret_notes"
    mac_leak = "/Users/" + "bob" + "/Desktop/knowweave-repo"
    mac_nondesk_leak = "/Users/" + "bob" + "/Projects/knowweave"
    for label, leaked in (
        ("win_md", win_leak),
        ("win_slash_md", win_slash_leak),
        ("win_nondesk_md", win_nondesk_leak),
        ("mac_md", mac_leak),
        ("mac_nondesk_md", mac_nondesk_leak),
    ):
        d = tmp_path / label
        d.mkdir()
        (d / "plan.md").write_text(f"Workspace is `{leaked}`.\n", encoding="utf-8")
        with pytest.raises(SystemExit) as exc:
            pf.check_repo_hygiene(scan_root=d, check_gitignore=False)
        assert "leaked-machine-path" in str(exc.value) and "<REPO_ROOT>" in str(exc.value)

    # Non-false-positive checks: `desk-settings-primary4.png`, synthetic Demo/Test paths, and `# kw-fixture-path` line pass cleanly
    clean_d = tmp_path / "clean_hygiene"
    clean_d.mkdir()
    (clean_d / "notes.md").write_text(
        "- Visual proof: `desk-settings-primary4.png`\n"
        "- Synthetic doc example: `C:\\Users\\Demo\\a.py` and `C:\\Users\\Test\\b.py`\n"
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

    # 6f) Space before important (`! important`), nested css/sub/*.css via rglob, JS arbitrary *.textContent,
    #     inline style="...backdrop-filter...", .style.backdropFilter, and @layer/var(--*)/z-index in JS/HTML <style>
    d_sp_imp = tmp_path / "css_space_imp"
    _copy_core_css(d_sp_imp)
    with (d_sp_imp / "app.css").open("a", encoding="utf-8") as fh:
        fh.write("\n@layer components { .sp-imp { color: red ! important; } }\n")
    with pytest.raises(SystemExit) as exc_si:
        pf.check_layer3_css_contracts(css_dir=d_sp_imp)
    assert "!important" in str(exc_si.value)

    d_nested = tmp_path / "css_nested_rglob"
    _copy_core_css(d_nested)
    (d_nested / "sub").mkdir()
    (d_nested / "sub" / "extra.css").write_text("@layer components { .n-blur { backdrop-filter: blur(6px); } }\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_nr:
        pf.check_layer3_css_contracts(css_dir=d_nested)
    assert "backdrop-filter" in str(exc_nr.value)

    for label, js_code, expected in (
        ("arbitrary_tc_unlayered", "const cssTag = document.createElement('style');\ncssTag.textContent = `.leak { color: var(--ink); }`;\n", "@layer"),
        ("arbitrary_tc_undef_var", "const cssTag = document.createElement('style');\ncssTag.textContent = `@layer views { .x { color: var(--no-such-tok); } }`;\n", "--no-such-tok"),
        ("arbitrary_tc_bare_z", "const cssTag = document.createElement('style');\ncssTag.textContent = `@layer views { .x { z-index: 250; } }`;\n", "--z-*"),
        ("inline_style_blur", 'export const h = () => `<div style="backdrop-filter: blur(8px)">x</div>`;\n', "backdrop-filter"),
        ("dom_style_blur", "export function apply(el) { el.style.backdropFilter = 'blur(8px)'; }\n", "backdrop-filter"),
    ):
        d_jfe = tmp_path / f"fe_js_{label}"
        _copy_core_css(d_jfe / "css")
        (d_jfe / "js").mkdir(parents=True)
        (d_jfe / "index.html").write_text("<!doctype html><html><body></body></html>", encoding="utf-8")
        (d_jfe / "js" / "mod.js").write_text(js_code, encoding="utf-8")
        with pytest.raises(SystemExit) as exc_j:
            pf.check_layer3_css_contracts(css_dir=d_jfe / "css", frontend_dir=d_jfe)
        assert expected in str(exc_j.value), f"Expected {expected!r} for {label}, got {exc_j.value}"

    d_html_style = tmp_path / "fe_html_unlayered_style"
    _copy_core_css(d_html_style / "css")
    (d_html_style / "js").mkdir(parents=True)
    (d_html_style / "index.html").write_text(
        "<!doctype html><html><head><style>.raw-html-rule { z-index: 260; }</style></head><body></body></html>",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_hs:
        pf.check_layer3_css_contracts(css_dir=d_html_style / "css", frontend_dir=d_html_style)
    assert "@layer" in str(exc_hs.value) or "--z-*" in str(exc_hs.value)


# =====================================================================
# 7. Layer 3F: Frontend XSS & fail-closed native secret guards
# =====================================================================
def test_proof07_frontend_xss_and_native_secret_fallbacks_fail_layer3f(tmp_path):
    pf = _load_preflight()

    # 7a) markdown.js raw post-DOMPurify @@KWSLOT .replace(, .replaceAll(, regex var, and @@KWBLANK_ helper
    for label, md_src, extra_kw in (
        (
            "inline_replace",
            "export function render(clean, slots) {\n"
            "  return clean.replace(/@@KWSLOT(\\d+)X@@/g, (_, i) => slots[Number(i)] || '');\n"
            "}\n",
            {},
        ),
        (
            "replace_all",
            "export function render(clean) {\n"
            "  const _tw = document.createTreeWalker;\n"
            "  return clean.replaceAll('@@KWSLOT_0@@', '<b>x</b>');\n"
            "}\n",
            {},
        ),
        (
            "regex_var",
            "export function render(clean, slots) {\n"
            "  const _tw = document.createTreeWalker;\n"
            "  const slotRe = /@@KWSLOT(\\d+)@@/g;\n"
            "  return clean.replace(slotRe, (_, i) => slots[Number(i)] || '');\n"
            "}\n",
            {},
        ),
        (
            "kwblank_replace",
            "export function renderBlanks(html, blanks) {\n"
            "  const _tw = document.createTreeWalker;\n"
            "  return html.replace(/@@KWBLANK_(\\d+)@@/g, (_, i) => blanks[Number(i)] || '');\n"
            "}\n",
            {"enforce_kwblank": True},
        ),
    ):
        d_md = tmp_path / f"sec_md_{label}"
        d_md.mkdir()
        (d_md / "markdown.js").write_text(md_src, encoding="utf-8")
        with pytest.raises(SystemExit) as exc_md:
            pf.check_layer3_frontend_security_contracts(js_dir=d_md, **extra_kw)
        assert "TreeWalker" in str(exc_md.value), f"Expected TreeWalker error for {label}, got {exc_md.value}"

    # 7b) <script type="text/plain"> AND unquoted <script type=text/plain> in JS and index.html
    d_sp = tmp_path / "sec_script_plain"
    d_sp.mkdir()
    (d_sp / "chat_view.js").write_text(
        'export const tpl = `<script type="text/plain" class="raw">${x}</script>`;\n',
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_sp:
        pf.check_layer3_frontend_security_contracts(js_dir=d_sp)
    assert "<template>" in str(exc_sp.value) and "esc()" in str(exc_sp.value)

    d_sp_unq = tmp_path / "sec_script_plain_unquoted"
    d_sp_unq.mkdir()
    (d_sp_unq / "chat_view.js").write_text(
        "export const tpl = `<script type=text/plain>${x}</script>`;\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_sp_unq:
        pf.check_layer3_frontend_security_contracts(js_dir=d_sp_unq)
    assert "<template>" in str(exc_sp_unq.value)

    d_sp_html_root = tmp_path / "sec_script_plain_html"
    (d_sp_html_root / "js").mkdir(parents=True)
    (d_sp_html_root / "js" / "ok.js").write_text("export const ok = 1;\n", encoding="utf-8")
    idx_bad = d_sp_html_root / "index.html"
    idx_bad.write_text("<!doctype html><html><body><script type=text/plain>raw</script></body></html>", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_sp_html:
        pf.check_layer3_frontend_security_contracts(js_dir=d_sp_html_root / "js", index_html_path=idx_bad)
    assert "<template>" in str(exc_sp_html.value) and "index.html" in str(exc_sp_html.value)

    # 7c) mobile_direct_llm.js unguarded secret fallbacks (incl. conditional return, two-statement btoa, helper key)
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

    # 7c-ii) Unclosed if(nativeShell), conditional final return, two-statement btoa, keyFor(id), and arrow bypass
    for label, mob_src in (
        (
            "unclosed",
            "export function nativeSecretSet(key, clean) {\n"
            "  if (nativeShell) {\n"
            "    if (!clean) return false;\n"
            "    localStorage.setItem(`kw_sec_fb_${key}`, clean);\n"
            "  }\n"
            "}\n",
        ),
        (
            "conditional_final_return",
            "export function saveModelSecretKey(id, clean) {\n"
            "  const secKey = `kw_direct_key:${id}`;\n"
            "  if (nativeShell) {\n"
            "    if (!clean) return false;\n"
            "    if (savedNative) return true;\n"
            "  }\n"
            "  localStorage.setItem(secKey, btoa(unescape(encodeURIComponent(clean))));\n"
            "}\n",
        ),
        (
            "two_stmt_btoa",
            "export function saveModelSecretKey(id, clean) {\n"
            "  const secKey = `kw_direct_key:${id}`;\n"
            "  const enc = btoa(unescape(encodeURIComponent(clean)));\n"
            "  localStorage.setItem(secKey, enc);\n"
            "}\n",
        ),
        (
            "keyfor_helper",
            "export function saveModelSecretKey(id, clean) {\n"
            "  localStorage.setItem(keyFor(id), clean);\n"
            "}\n",
        ),
        (
            "nested_if_native_shell",
            "export function saveModelSecretKey(id, clean) {\n"
            "  const secKey = `kw_direct_key:${id}`;\n"
            "  if (someOtherFlag) {\n"
            "    if (nativeShell) { return false; }\n"
            "  }\n"
            "  localStorage.setItem(secKey, btoa(unescape(encodeURIComponent(clean))));\n"
            "}\n",
        ),
        (
            "external_two_stmt_secret",
            "export function sneakHelper(id, clean) {\n"
            "  const k = 'kw_sec_fb_' + id;\n"
            "  localStorage.setItem(k, clean);\n"
            "}\n",
        ),
        (
            "arrow_sneak",
            "export function nativeSecretSet(key, clean) {\n"
            "  if (nativeShell) { return false; }\n"
            "  localStorage.setItem(`kw_sec_fb_${key}`, clean);\n"
            "  return true;\n"
            "}\n"
            "const sneak = (key, clean) => localStorage.setItem(`kw_sec_fb_${key}`, clean);\n",
        ),
    ):
        d_m = tmp_path / f"sec_mob_{label}"
        d_m.mkdir()
        (d_m / "mobile_direct_llm.js").write_text(mob_src, encoding="utf-8")
        with pytest.raises(SystemExit) as exc_m:
            pf.check_layer3_frontend_security_contracts(js_dir=d_m)
        assert "KnowWeaveNative.setSecret" in str(exc_m.value), f"Expected fail-closed error for {label}, got {exc_m.value}"

    # 7d) store_view.js unvalidated href (quoted, unquoted, source_url, license_url, download_url)
    for label, snippet in (
        ("esc_only", 'export const h = (detail) => `<a href="${esc(detail.source_url)}">link</a>`;\n'),
        ("raw_only", 'export const h = (detail) => `<a href="${detail.source_url}">link</a>`;\n'),
        ("unquoted_source", "export const h = (d) => `<a href=${esc(d.source_url)}>link</a>`;\n"),
        ("download_url", 'export const h = (d) => `<a href="${esc(d.download_url)}">dl</a>`;\n'),
        ("unquoted_license", "export const h = (d) => `<a href=${d.license_url}>lic</a>`;\n"),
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

    # 8a-ii) Node 24 ES module syntax check: syntax-broken ESM fails with SyntaxError; valid ESM with top-level await passes
    d_syn_bad = tmp_path / "esm_syntax_bad"
    d_syn_bad.mkdir()
    (d_syn_bad / "broken.js").write_text("export function oops( {\n  return 1;\n}\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_syn:
        pf.check_js_syntax(js_dir=d_syn_bad)
    assert "SyntaxError" in str(exc_syn.value)

    d_syn_ok = tmp_path / "esm_syntax_tla"
    d_syn_ok.mkdir()
    (d_syn_ok / "tla.js").write_text("export const ready = await Promise.resolve(42);\n", encoding="utf-8")
    assert pf.check_js_syntax(js_dir=d_syn_ok)["ok"] is True

    # 8a-iii) Template literal fake export must NOT satisfy named import
    d_tpl = tmp_path / "esm_tpl_fake"
    d_tpl.mkdir()
    (d_tpl / "provider.js").write_text(
        "export const doc = `\nexport function fakeExport() { return 1; }\n`;\n",
        encoding="utf-8",
    )
    (d_tpl / "consumer.js").write_text("import { fakeExport } from './provider.js';\nconsole.log(fakeExport);\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_tpl:
        pf.check_esm_import_export_integrity(js_dir=d_tpl)
    assert "fakeExport" in str(exc_tpl.value)

    # 8a-iv) Default, namespace, side-effect imports and re-exports validate target module & re-exported symbols
    for label, code in (
        ("default_missing", "import foo from './nope_default.js';\nconsole.log(foo);\n"),
        ("ns_missing", "import * as ns from './nope_ns.js';\nconsole.log(ns);\n"),
        ("side_missing", "import './nope_side.js';\n"),
        ("reexport_missing_mod", "export { a } from './nope_re.js';\n"),
        ("reexport_missing_sym", "export { ghostSym } from './provider.js';\n"),
    ):
        d_imp = tmp_path / f"esm_{label}"
        d_imp.mkdir()
        (d_imp / "provider.js").write_text("export const real = 1;\n", encoding="utf-8")
        (d_imp / "entry.js").write_text(code, encoding="utf-8")
        with pytest.raises(SystemExit) as exc_imp:
            pf.check_esm_import_export_integrity(js_dir=d_imp)
        assert "Layer 3C" in str(exc_imp.value), f"Expected Layer 3C failure for {label}, got {exc_imp.value}"

    # 8b) Layer 3D catches multiline api.\npost, streamTurn (incl. nested call args), fetch backtick/nested-headers, and dead /api/daily
    for name, code in (
        ("ml.js", "export const f = () => api\n  .get('/api/dead/multiline-route');\n"),
        ("st.js", "export const f = (sid) => streamTurn(sid, '/api/chat/dead-stream', {});\n"),
        ("st_nested.js", "export const f = (a, b) => streamTurn(pickSid(a, b), '/api/chat/dead-nested-arg', {});\n"),
        ("ft.js", "export const f = () => fetch('/api/health', { method: 'DELETE' });\n"),
        ("ft_bt.js", "export const f = () => fetch('/api/health', { method: `DELETE` });\n"),
        ("ft_nested_hdr.js", "export const f = () => fetch('/api/system/seed-demo', { headers: { method: 'POST' } });\n"),
        ("api.js", "function synthesizeOfflineFallback(m, p) { if (pathname === '/api/daily') return {}; }\n"),
    ):
        d_api = tmp_path / f"oa_{name}"
        d_api.mkdir()
        (d_api / name).write_text(code, encoding="utf-8")
        with pytest.raises(SystemExit):
            pf.check_layer3_openapi_frontend_contract(js_dir=d_api)

    # Commented-out dead route must NOT false-positive in Layer 3D
    d_api_cmt = tmp_path / "oa_commented_dead"
    d_api_cmt.mkdir()
    (d_api_cmt / "ok.js").write_text(
        "// api.get('/api/commented-out-dead-route');\n"
        "/* fetch('/api/also-commented-dead', { method: 'DELETE' }); */\n"
        "export const ok = () => api.get('/api/health');\n",
        encoding="utf-8",
    )
    assert pf.check_layer3_openapi_frontend_contract(js_dir=d_api_cmt)["ok"] is True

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

    # 10b) contextlib.suppress(Exception/BaseException) and non-logging continue/const/discarded-assignment
    for label, code in (
        ("suppress_exc", "import contextlib\ndef f():\n    with contextlib.suppress(Exception):\n        pass\n"),
        ("suppress_alias", "from contextlib import suppress as sup\ndef f():\n    with sup(BaseException):\n        pass\n"),
        ("except_continue", "def f(xs):\n    for x in xs:\n        try:\n            return x\n        except Exception:\n            continue\n"),
        ("except_const", "def f():\n    try:\n        return 1\n    except Exception:\n        None\n"),
        ("except_discard", "def f():\n    try:\n        return 1\n    except Exception as e:\n        _ = e\n"),
    ):
        d_s = tmp_path / f"sil_{label}"
        d_s.mkdir()
        (d_s / "mod.py").write_text(code, encoding="utf-8")
        with pytest.raises(SystemExit) as exc_s:
            pf.check_layer3_backend_architecture_contracts(app_dir=d_s)
        assert "Layer 3I-3" in str(exc_s.value), f"Expected Layer 3I-3 failure for {label}, got {exc_s.value}"

    # 10c) Public-seam test exercising use_legacy_ceilings=True on a zero-tolerance module vs a legacy-ceiling module
    ratchet_root = tmp_path / "ratchet_repo"
    (ratchet_root / "backend" / "app" / "api").mkdir(parents=True)
    # Zero-tolerance module (backend/app/db.py) fails on 1 silent except even with use_legacy_ceilings=True
    (ratchet_root / "backend" / "app" / "db.py").write_text(
        "def f():\n    try:\n        return 1\n    except Exception:\n        pass\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_zt:
        pf.check_layer3_backend_architecture_contracts(
            app_dir=ratchet_root / "backend" / "app", label_root=ratchet_root, use_legacy_ceilings=True
        )
    assert "backend/app/db.py" in str(exc_zt.value)

    # Legacy-ceiling module (backend/app/api/media.py, ceiling=1) passes at 1 and fails at 2
    (ratchet_root / "backend" / "app" / "db.py").write_text("X = 1\n", encoding="utf-8")
    media_py = ratchet_root / "backend" / "app" / "api" / "media.py"
    media_py.write_text(
        "def f():\n    try:\n        return 1\n    except Exception:\n        pass\n",
        encoding="utf-8",
    )
    res_ok = pf.check_layer3_backend_architecture_contracts(
        app_dir=ratchet_root / "backend" / "app", label_root=ratchet_root, use_legacy_ceilings=True
    )
    assert res_ok["ok"] is True and res_ok["silent_except_legacy"] == 1

    media_py.write_text(
        "def f():\n"
        "    try:\n        return 1\n    except Exception:\n        pass\n"
        "    try:\n        return 2\n    except Exception:\n        pass\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_over:
        pf.check_layer3_backend_architecture_contracts(
            app_dir=ratchet_root / "backend" / "app", label_root=ratchet_root, use_legacy_ceilings=True
        )
    assert "backend/app/api/media.py" in str(exc_over.value)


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


# =====================================================================
# 12. Layer 3I-4: Wall-clock date drift guard (`date.today()` / `datetime.today()`)
# =====================================================================
def test_proof12_wall_clock_date_today_fails_layer3i4(tmp_path):
    pf = _load_preflight()

    # 12a) Backend app using date.today() fails Layer 3I-4 naming backend/app/config.py and config.logical_today()
    bad_app = tmp_path / "app_date_today"
    bad_app.mkdir()
    (bad_app / "notes.py").write_text(
        "from datetime import date\n"
        "def review_due():\n"
        "    return date.today().isoformat()\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_app:
        pf.check_layer3_backend_architecture_contracts(app_dir=bad_app)
    msg_app = str(exc_app.value)
    assert "backend/app/config.py" in msg_app and "config.logical_today()" in msg_app

    # 12b) Aliased datetime.today() in backend app also fails
    bad_alias = tmp_path / "app_dt_alias"
    bad_alias.mkdir()
    (bad_alias / "learn.py").write_text(
        "import datetime as dt\n"
        "def now_day():\n"
        "    return dt.datetime.today()\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_alias:
        pf.check_layer3_backend_architecture_contracts(app_dir=bad_alias)
    assert "config.logical_today()" in str(exc_alias.value)

    # 12c) Tests directory using date.today() fails unless annotated with `# kw-clock-allow: <reason>`
    clean_app = tmp_path / "clean_app"
    clean_app.mkdir()
    (clean_app / "ok.py").write_text("X = 1\n", encoding="utf-8")

    bad_tests = tmp_path / "bad_tests"
    bad_tests.mkdir()
    (bad_tests / "test_daily_due.py").write_text(
        "from datetime import date\n"
        "def test_due():\n"
        "    assert date.today().isoformat()\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_tst:
        pf.check_layer3_backend_architecture_contracts(app_dir=clean_app, tests_dir=bad_tests)
    assert "backend/app/config.py" in str(exc_tst.value) and "config.logical_today()" in str(exc_tst.value)

    # 12d) `# kw-clock-allow:` is honored ONLY in tests (production app cannot bypass), and config.py passes cleanly
    bad_app_bypass = tmp_path / "app_clock_bypass"
    bad_app_bypass.mkdir()
    (bad_app_bypass / "sneaky.py").write_text(
        "from datetime import date\n"
        "def today_str():\n"
        "    return date.today().isoformat()  # kw-clock-allow: not allowed in app\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc_byp:
        pf.check_layer3_backend_architecture_contracts(app_dir=bad_app_bypass)
    assert "config.logical_today()" in str(exc_byp.value)

    ok_tests = tmp_path / "ok_tests"
    ok_tests.mkdir()
    (ok_tests / "test_clock_ok.py").write_text(
        "from datetime import date\n"
        "def test_clock():\n"
        "    _ = date.today()  # kw-clock-allow: explicit wall-clock boundary test\n",
        encoding="utf-8",
    )
    ok_app_cfg = tmp_path / "app_cfg_only"
    ok_app_cfg.mkdir()
    (ok_app_cfg / "config.py").write_text(
        "from datetime import date\n"
        "def logical_today():\n"
        "    return date.today()\n",
        encoding="utf-8",
    )
    assert pf.check_layer3_backend_architecture_contracts(app_dir=ok_app_cfg, tests_dir=ok_tests)["ok"] is True


# =====================================================================
# 13. Layer 3F-1: Parameterized zero colorful Emoji negative probe
# =====================================================================
def test_proof13_zero_color_emoji_negative_probe_fails_layer3f1(tmp_path):
    pf = _load_preflight()
    bad_file = tmp_path / "bad_ui.js"
    # Construct U+1F680 (rocket) at runtime so this test file itself remains 0-emoji
    bad_file.write_text('export const label = "' + chr(0x1F680) + ' Launch";\n', encoding="utf-8")
    with pytest.raises(SystemExit) as exc_e:
        pf.check_zero_color_emoji(scan_paths=[bad_file])
    assert "U+1F680" in str(exc_e.value) and "SVG" in str(exc_e.value)

    good_file = tmp_path / "good_ui.js"
    good_file.write_text('export const sym = "\\u222e \\u2297 \\u25c7";\n', encoding="utf-8")
    assert pf.check_zero_color_emoji(scan_paths=[good_file])["ok"] is True
