"""Ticket 17: 单一设计令牌源与三样式表同步包裹原生 CSS @layer 级联基座（Expand）TDD 契约测试。"""
from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path

WT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = WT_ROOT / "frontend"
CSS_DIR = FRONTEND_DIR / "css"
MOBILE_WWW_DIR = WT_ROOT / "mobile" / "www"
SYNC_SCRIPT = WT_ROOT / "mobile" / "scripts" / "sync_web.mjs"

CANONICAL_LAYER_ORDER = [
    "vendor",
    "tokens",
    "reset",
    "base",
    "layout",
    "components",
    "views",
    "spiro",
    "skins",
    "utilities",
    "a11y",
]
CANONICAL_LAYER_DECL = "@layer " + ", ".join(CANONICAL_LAYER_ORDER) + ";"
COLOR_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\U0001F1E6-\U0001F1FF]")


def _strip_comments_preserve_newlines(css: str) -> str:
    """Remove CSS block comments while preserving line numbers and string literals."""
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


def _parse_top_level_css(css: str) -> tuple[list[tuple[int, str, str]], list[str]]:
    """Parse top-level CSS statements/blocks.

    Returns (items, errors) where each item is (line_no, kind, prelude):
      kind in {"statement", "block"}.
    """
    cleaned = _strip_comments_preserve_newlines(css)
    items: list[tuple[int, str, str]] = []
    errors: list[str] = []
    n = len(cleaned)
    i = 0
    line = 1
    depth = 0
    in_str: str | None = None
    buf: list[str] = []
    buf_start_line = 1

    while i < n:
        ch = cleaned[i]
        if ch == "\n":
            line += 1
        if in_str:
            if depth == 0:
                buf.append(ch)
            if ch == "\\" and i + 1 < n:
                if cleaned[i + 1] == "\n":
                    line += 1
                if depth == 0:
                    buf.append(cleaned[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue

        if ch in ('"', "'"):
            in_str = ch
            if depth == 0:
                if not "".join(buf).strip():
                    buf_start_line = line
                buf.append(ch)
            i += 1
            continue

        if ch == "{":
            if depth == 0:
                prelude = " ".join("".join(buf).split())
                items.append((buf_start_line, "block", prelude))
                buf = []
            depth += 1
            i += 1
            continue

        if ch == "}":
            depth -= 1
            if depth < 0:
                errors.append(f"Unmatched closing brace at line {line}")
                depth = 0
            i += 1
            continue

        if ch == ";" and depth == 0:
            prelude = " ".join("".join(buf).split())
            if prelude:
                items.append((buf_start_line, "statement", prelude))
            buf = []
            i += 1
            continue

        if depth == 0:
            if not "".join(buf).strip() and not ch.isspace():
                buf_start_line = line
            buf.append(ch)
        i += 1

    if in_str is not None:
        errors.append("Unterminated string literal at EOF")
    if depth != 0:
        errors.append(f"Unbalanced braces at EOF (remaining depth={depth})")
    tail = " ".join("".join(buf).split())
    if tail:
        errors.append(f"Trailing top-level tokens at line {buf_start_line}: {tail[:80]}")
    return items, errors


def _find_unlayered_top_level_rules(css: str) -> tuple[list[str], list[str]]:
    """Return (unlayered_violations, parse_errors) for a stylesheet."""
    items, errors = _parse_top_level_css(css)
    violations: list[str] = []
    allowed_top_at_blocks = ("@layer", "@keyframes", "@-webkit-keyframes", "@font-face")
    allowed_top_at_stmts = ("@layer", "@charset", "@import", "@namespace")
    for line_no, kind, prelude in items:
        low = prelude.lower()
        if kind == "statement":
            if not any(low.startswith(prefix) for prefix in allowed_top_at_stmts):
                violations.append(f"L{line_no} unlayered statement: {prelude[:90]}")
        else:
            if not any(low.startswith(prefix) for prefix in allowed_top_at_blocks):
                violations.append(f"L{line_no} unlayered block: {prelude[:90]}")
    return violations, errors


def test_slice1_canonical_layer_order_zero_unlayered_rules_and_tokens_link_sync(tmp_path):
    """Seam S1: tokens.css 独立加载并同步至 mobile/www；四张核心样式表全部声明规范 @layer 顺序且零游离业务规则。"""
    index_html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    tokens_path = CSS_DIR / "tokens.css"
    assert tokens_path.exists(), "frontend/css/tokens.css must exist as single DTCG design-token source"

    # 1) index.html links tokens.css BEFORE app.css, spiro.css, skins.css and declares canonical @layer order
    assert CANONICAL_LAYER_DECL in index_html, "index.html must declare canonical @layer order before stylesheets"
    pos_tokens = index_html.find("/assets/css/tokens.css")
    pos_app = index_html.find("/assets/css/app.css")
    pos_spiro = index_html.find("/assets/css/spiro.css")
    pos_skins = index_html.find("/assets/css/skins.css")
    assert 0 < pos_tokens < pos_app < pos_spiro < pos_skins, (
        f"Expected stylesheet order tokens < app < spiro < skins in index.html, got "
        f"{pos_tokens}, {pos_app}, {pos_spiro}, {pos_skins}"
    )

    # 2) All 4 core stylesheets declare canonical layer order, parse cleanly with balanced braces,
    #    have ZERO unlayered ordinary rules, and ZERO colorful system Emoji.
    important_total = 0
    backdrop_total = 0
    for name in ("tokens.css", "app.css", "spiro.css", "skins.css"):
        css_text = (CSS_DIR / name).read_text(encoding="utf-8")
        assert CANONICAL_LAYER_DECL in css_text, f"{name} must declare canonical @layer order"
        violations, errors = _find_unlayered_top_level_rules(css_text)
        assert not errors, f"{name} CSS syntax/brace errors: {errors}"
        assert not violations, f"{name} has unlayered top-level rules: {violations[:10]}"
        assert not COLOR_EMOJI_RE.search(css_text), f"Colorful system Emoji found in {name}"

        no_cmt = _strip_comments_preserve_newlines(css_text)
        imp_cnt = len(re.findall(r"!important\b", no_cmt, flags=re.I))
        bf_cnt = len(re.findall(r"(?:^|[;{\s])(?:-webkit-)?backdrop-filter\s*:\s*(?!none\b)", no_cmt, flags=re.I))
        if name == "tokens.css":
            assert imp_cnt == 0, f"tokens.css must have 0 !important, got {imp_cnt}"
            assert bf_cnt == 0, f"tokens.css must have 0 backdrop-filter, got {bf_cnt}"
        important_total += imp_cnt
        backdrop_total += bf_cnt

    # Expand ticket invariant: must NOT add any new !important or active backdrop-filter above pre-T17 baseline
    assert important_total <= 396, f"Must not add new !important declarations (baseline=396, got {important_total})"
    assert backdrop_total <= 53, f"Must not add new active backdrop-filter declarations (baseline=53, got {backdrop_total})"

    # 3) Runtime-injected stylesheet in store_view.js must also be wrapped inside @layer views (never unlayered)
    store_js = (FRONTEND_DIR / "js" / "store_view.js").read_text(encoding="utf-8")
    m_style = re.search(r"st\.textContent\s*=\s*`(.*?)`;", store_js, re.S)
    assert m_style is not None, "Expected runtime style block in store_view.js"
    sv_violations, sv_errors = _find_unlayered_top_level_rules(m_style.group(1))
    assert not sv_errors and not sv_violations, f"store_view.js injected style must be layered: {sv_errors + sv_violations}"

    # 4) Verify mobile/scripts/sync_web.mjs syncs tokens.css identically inside isolated tmp_path (never mutating live mobile/www/)
    iso_fe = tmp_path / "frontend"
    (iso_fe / "css").mkdir(parents=True)
    (iso_fe / "index.html").write_text(index_html, encoding="utf-8")
    (iso_fe / "css" / "tokens.css").write_bytes(tokens_path.read_bytes())
    iso_script_dir = tmp_path / "mobile" / "scripts"
    iso_script_dir.mkdir(parents=True)
    iso_sync_script = iso_script_dir / "sync_web.mjs"
    iso_sync_script.write_text(SYNC_SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")

    r = subprocess.run(["node", str(iso_sync_script)], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert r.returncode == 0, f"sync_web.mjs failed in isolated workspace: {r.stderr}"
    iso_synced_tokens = tmp_path / "mobile" / "www" / "css" / "tokens.css"
    assert iso_synced_tokens.exists(), "sync_web.mjs must copy frontend/css/tokens.css to mobile/www/css/tokens.css"
    assert hashlib.sha256(tokens_path.read_bytes()).hexdigest() == hashlib.sha256(iso_synced_tokens.read_bytes()).hexdigest()

    # If live mobile/www/css/tokens.css already exists, verify read-only SHA-256 parity without rewriting it
    live_synced_tokens = MOBILE_WWW_DIR / "css" / "tokens.css"
    if live_synced_tokens.is_file():
        assert hashlib.sha256(tokens_path.read_bytes()).hexdigest() == hashlib.sha256(live_synced_tokens.read_bytes()).hexdigest()


def _extract_selector_block(css_text: str, selector: str) -> dict[str, str]:
    """Extract property -> value declarations from a block whose selector list includes `selector`."""
    cleaned = _strip_comments_preserve_newlines(css_text)
    target = " ".join(selector.split())
    for m in re.finditer(r"([^{};]+)\{([^{}]*)\}", cleaned, re.S):
        sels = [" ".join(part.split()) for part in m.group(1).split(",")]
        if target in sels:
            decls: dict[str, str] = {}
            for raw in m.group(2).split(";"):
                raw = raw.strip()
                if not raw or ":" not in raw:
                    continue
                prop, val = raw.split(":", 1)
                decls[prop.strip()] = val.strip()
            return decls
    raise AssertionError(f"Missing selector block: {selector}")


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.strip().lstrip("#")
    assert len(h) == 6, f"Expected 6-digit hex color, got {hex_color!r}"
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _wcag_contrast_rgb(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int]) -> float:
    def _lum(rgb: tuple[int, int, int]) -> float:
        def _lin(ch: int) -> float:
            s = ch / 255.0
            return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

        return 0.2126 * _lin(rgb[0]) + 0.7152 * _lin(rgb[1]) + 0.0722 * _lin(rgb[2])

    l1, l2 = _lum(rgb1), _lum(rgb2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _wcag_contrast_ratio(c1: str, c2: str) -> float:
    return _wcag_contrast_rgb(_hex_to_rgb(c1), _hex_to_rgb(c2))


def test_slice2_single_token_source_completeness_z_index_and_wcag_aa():
    """Seam S2: tokens.css 完备定义 3 皮肤 × 亮/暗 6 组合与 7 色板令牌、规范 z-index 阶梯，并全量通过 WCAG AA 4.5:1。"""
    tokens_css = (CSS_DIR / "tokens.css").read_text(encoding="utf-8")
    app_css = (CSS_DIR / "app.css").read_text(encoding="utf-8")
    skins_css = (CSS_DIR / "skins.css").read_text(encoding="utf-8")
    spiro_css = (CSS_DIR / "spiro.css").read_text(encoding="utf-8")

    # 1) All 6 skin × theme blocks exist and define complete semantic token set
    required_skin_tokens = (
        "--bg",
        "--bg-elev",
        "--bg-subtle",
        "--bg-hover",
        "--panel",
        "--ink",
        "--ink-2",
        "--ink-3",
        "--line",
        "--line-2",
        "--ok",
        "--warn",
        "--err",
        "--idea",
        "--danger",
        "--think-bg",
        "--think-border",
        "--think-ink",
        "--shadow-sm",
        "--shadow-pop",
        "color-scheme",
    )
    skin_blocks: dict[tuple[str, str], dict[str, str]] = {}
    for skin in ("classic", "pure", "atelier"):
        for theme in ("light", "dark"):
            sel = f'html[data-skin="{skin}"]' if theme == "light" else f'html[data-skin="{skin}"][data-theme="dark"]'
            decls = _extract_selector_block(tokens_css, sel)
            missing = [k for k in required_skin_tokens if k not in decls]
            assert not missing, f"{sel} missing semantic tokens: {missing}"
            assert decls["color-scheme"] == theme
            skin_blocks[(skin, theme)] = decls

            # WCAG AA >= 4.5:1 across all surface × ink pairings (bg, bg-elev, bg-subtle vs ink, ink-2, ink-3)
            for surf in ("--bg", "--bg-elev", "--bg-subtle"):
                for ink in ("--ink", "--ink-2", "--ink-3"):
                    ratio = _wcag_contrast_ratio(decls[surf], decls[ink])
                    assert ratio >= 4.5, (
                        f"WCAG AA contrast failure for {skin}/{theme} {surf}({decls[surf]}) vs "
                        f"{ink}({decls[ink]}): {ratio:.2f}:1 < 4.5:1"
                    )

    # 2) All 7 palettes × 2 themes pass WCAG AA >= 4.5:1 against accent-ink and every skin bg
    for theme in ("light", "dark"):
        for pal in ("amber", "indigo", "emerald", "cyan", "violet", "rose", "graphite"):
            sel = f':root[data-palette="{pal}"]' if theme == "light" else f':root[data-theme="dark"][data-palette="{pal}"]'
            p_decls = _extract_selector_block(tokens_css, sel)
            for k in ("--accent", "--accent-soft", "--accent-ink"):
                assert k in p_decls, f"{sel} missing {k}"
            btn_ratio = _wcag_contrast_ratio(p_decls["--accent"], p_decls["--accent-ink"])
            assert btn_ratio >= 4.5, f"Palette {theme}/{pal} button contrast {btn_ratio:.2f}:1 < 4.5:1"
            for skin in ("classic", "pure", "atelier"):
                bg_hex = skin_blocks[(skin, theme)]["--bg"]
                bg_ratio = _wcag_contrast_ratio(bg_hex, p_decls["--accent"])
                assert bg_ratio >= 4.5, f"Palette {skin}/{theme}/{pal} accent-on-bg contrast {bg_ratio:.2f}:1 < 4.5:1"

    # 3) Canonical monotonic z-index hierarchy (--z-drawer-backdrop < --z-drawer < --z-modal)
    root_decls = _extract_selector_block(tokens_css, ":root")
    z_order = [
        "--z-base",
        "--z-sticky",
        "--z-sidebar",
        "--z-sheet",
        "--z-ball",
        "--z-overlay",
        "--z-drawer-backdrop",
        "--z-drawer",
        "--z-modal",
        "--z-popover",
        "--z-toast",
    ]
    z_vals = [int(root_decls[k]) for k in z_order]
    assert z_vals == sorted(z_vals) and len(set(z_vals)) == len(z_vals), (
        f"z-index tokens must be strictly ascending: {dict(zip(z_order, z_vals))}"
    )
    assert int(root_decls["--z-drawer-backdrop"]) < int(root_decls["--z-drawer"]) < int(root_decls["--z-modal"])

    # Drawer, vault drawer, modal, and function ball selectors bind to canonical z-index tokens
    assert "z-index: var(--z-drawer, 200);" in app_css
    assert "z-index: var(--z-drawer-backdrop, 195);" in app_css
    assert "z-index: var(--z-modal, 220);" in app_css
    assert "z-index: calc(var(--z-sheet, 100) - 8);" in app_css
    assert "z-index: calc(var(--z-sheet, 100) - 4);" in app_css
    assert "z-index: var(--z-ball, 140);" in spiro_css

    # 4) Single source of truth: no core surface/ink/accent/z-index definitions duplicated outside tokens.css
    dup_re = re.compile(
        r"(?:^|[\s;{])--(bg|bg-elev|bg-subtle|ink|ink-2|ink-3|line|line-2|accent|z-drawer|z-modal|z-ball|z-overlay)\s*:"
    )
    for fname, raw_css in (("app.css", app_css), ("skins.css", skins_css), ("spiro.css", spiro_css)):
        no_cmt = _strip_comments_preserve_newlines(raw_css)
        assert not dup_re.search(no_cmt), f"Core token definition duplicated outside tokens.css in {fname}"


OWNED_NON_CHAT_JS = (
    "frontend/js/main.js",
    "frontend/js/ui.js",
    "frontend/js/studio_view.js",
    "frontend/js/daily_home.js",
    "frontend/js/notes_view.js",
    "frontend/js/learn_view.js",
    "frontend/js/graph_view.js",
    "frontend/js/media_view.js",
    "frontend/js/store_view.js",
    "frontend/js/spiro_floating.js",
    "frontend/js/onboarding_goals.js",
)


def test_slice3_non_chat_js_visibility_uses_hidden_utility_class():
    """Seam S3: 非对话脚本零散内联 .style.display 与 style=\"display:none\" 全部收敛为 .hidden 工具类切换，语法零报错。"""
    app_css = (CSS_DIR / "app.css").read_text(encoding="utf-8")
    m_util = re.search(r"@layer\s+utilities\s*\{(.*?)\n\}", app_css, re.S)
    assert m_util is not None, "@layer utilities block must exist in app.css"
    util_body = m_util.group(1)
    assert ".hidden" in util_body and "[hidden]" in util_body and "display: none;" in util_body
    assert "!important" not in util_body, "@layer utilities must not rely on !important"

    style_display_re = re.compile(r"\.style\.display\b")
    inline_display_none_re = re.compile(r'style\s*=\s*["\x27`][^"\x27`]*display\s*:\s*none', re.I)

    for rel in OWNED_NON_CHAT_JS:
        js_path = WT_ROOT / rel
        assert js_path.exists(), f"Expected JS file {rel}"
        txt = js_path.read_text(encoding="utf-8")
        assert not COLOR_EMOJI_RE.search(txt), f"Colorful system Emoji found in {rel}"

        sd_hits = [i for i, ln in enumerate(txt.splitlines(), 1) if style_display_re.search(ln)]
        assert not sd_hits, f"{rel} still uses inline .style.display at lines {sd_hits}"

        in_hits = [i for i, ln in enumerate(txt.splitlines(), 1) if inline_display_none_re.search(ln)]
        assert not in_hits, f"{rel} still uses inline style=\"...display:none...\" at lines {in_hits}"

        chk = subprocess.run(["node", "--check", str(js_path)], cwd=WT_ROOT, capture_output=True, text=True, check=False)
        assert chk.returncode == 0, f"node --check failed on {rel}: {chk.stderr}"


def _parse_rgb(css_color: str) -> tuple[int, int, int]:
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", css_color.strip())
    assert m is not None, f"Unexpected computed RGB color: {css_color!r}"
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _launch_chromium(pw):
    last_exc = None
    for kw in ({"channel": "chrome"}, {"channel": "msedge"}, {}):
        try:
            return pw.chromium.launch(headless=True, **kw)
        except Exception as exc:
            last_exc = exc
    raise RuntimeError(f"Unable to launch Chromium: {last_exc}")


def _start_isolated_uvicorn():
    import socket
    import threading
    import time
    import urllib.request
    import uvicorn
    from app.main import app

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False)
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None
    t = threading.Thread(target=server.run, daemon=True)
    t.start()

    base_url = f"http://127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            with opener.open(f"{base_url}/api/health", timeout=1.5) as resp:
                if resp.status == 200:
                    return server, t, base_url
        except Exception:
            time.sleep(0.15)
    server.should_exit = True
    raise RuntimeError("Isolated uvicorn server did not become healthy in time")


def test_slice4_chromium_cssom_six_skin_theme_wcag_and_z_index():
    """Seam S4: 真机无头 Chromium 校验 CSSOM 零游离规则、6 皮肤×明暗组合 WCAG AA >= 4.5:1 及移动抽屉层级 < 模态弹窗。"""
    from playwright.sync_api import sync_playwright

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
                page = ctx.new_page()
                console_errors: list[str] = []
                page_errors: list[str] = []
                http_errors: list[str] = []
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.on(
                    "response",
                    lambda r: http_errors.append(f"{r.status} {r.url}") if r.status >= 400 else None,
                )

                page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#mainNav", timeout=10000)

                # 1) Verify real Chromium CSSOM across all 4 core stylesheets
                cssom = page.evaluate(
                    """() => {
                        const targets = ['tokens.css', 'app.css', 'spiro.css', 'skins.css'];
                        const out = {};
                        for (const sheet of Array.from(document.styleSheets)) {
                            const href = sheet.href || '';
                            const name = targets.find((t) => href.includes('/css/' + t));
                            if (!name) continue;
                            const rules = Array.from(sheet.cssRules || []);
                            const layerStmts = [];
                            const layerBlocks = [];
                            const unlayered = [];
                            for (const r of rules) {
                                const ctor = r.constructor ? r.constructor.name : '';
                                if (ctor === 'CSSLayerStatementRule') {
                                    layerStmts.push(Array.from(r.nameList || []));
                                } else if (ctor === 'CSSLayerBlockRule') {
                                    layerBlocks.push({ name: r.name, count: r.cssRules ? r.cssRules.length : 0 });
                                } else if (ctor === 'CSSKeyframesRule' || ctor === 'CSSFontFaceRule' || ctor === 'CSSImportRule') {
                                    // permitted top-level at-rules
                                } else {
                                    unlayered.push(ctor + ': ' + (r.cssText || '').slice(0, 80));
                                }
                            }
                            out[name] = {
                                totalRules: rules.length,
                                layerStmts,
                                layerBlocks,
                                unlayered,
                            };
                        }
                        return out;
                    }"""
                )
                for name in ("tokens.css", "app.css", "spiro.css", "skins.css"):
                    assert name in cssom, f"Stylesheet {name} not loaded in Chromium CSSOM: {list(cssom.keys())}"
                    info = cssom[name]
                    assert info["totalRules"] >= 2, f"{name} unexpectedly empty in CSSOM"
                    assert CANONICAL_LAYER_ORDER in info["layerStmts"], (
                        f"{name} missing canonical CSSLayerStatementRule: {info['layerStmts']}"
                    )
                    assert info["unlayered"] == [], f"{name} has unlayered CSSOM rules: {info['unlayered']}"
                    assert any(b["count"] > 0 for b in info["layerBlocks"]), f"{name} has no populated CSSLayerBlockRule"

                # 2) Verify all 6 skin × theme computed WCAG AA >= 4.5:1 & distinct grounds
                grounds: dict[tuple[str, str], str] = {}
                for skin in ("classic", "pure", "atelier"):
                    for theme in ("light", "dark"):
                        computed = page.evaluate(
                            """([skin, theme]) => {
                                const root = document.documentElement;
                                root.dataset.skin = skin;
                                root.dataset.theme = theme;
                                const bodyCs = getComputedStyle(document.body);
                                const probe = document.createElement('div');
                                probe.style.position = 'fixed';
                                probe.style.visibility = 'hidden';
                                document.body.appendChild(probe);
                                const readBg = (v) => { probe.style.backgroundColor = `var(${v})`; return getComputedStyle(probe).backgroundColor; };
                                const readFg = (v) => { probe.style.color = `var(${v})`; return getComputedStyle(probe).color; };
                                const res = {
                                    bodyBg: bodyCs.backgroundColor,
                                    bodyColor: bodyCs.color,
                                    bg: readBg('--bg'),
                                    bgElev: readBg('--bg-elev'),
                                    bgSubtle: readBg('--bg-subtle'),
                                    ink: readFg('--ink'),
                                    ink2: readFg('--ink-2'),
                                    ink3: readFg('--ink-3'),
                                };
                                probe.remove();
                                return res;
                            }""",
                            [skin, theme],
                        )
                        grounds[(skin, theme)] = computed["bodyBg"]
                        body_ratio = _wcag_contrast_rgb(
                            _parse_rgb(computed["bodyBg"]), _parse_rgb(computed["bodyColor"])
                        )
                        assert body_ratio >= 4.5, (
                            f"Chromium body WCAG AA fail on {skin}/{theme}: {computed['bodyBg']} vs "
                            f"{computed['bodyColor']} = {body_ratio:.2f}:1"
                        )
                        for surf_k in ("bg", "bgElev", "bgSubtle"):
                            for ink_k in ("ink", "ink2", "ink3"):
                                ratio = _wcag_contrast_rgb(
                                    _parse_rgb(computed[surf_k]), _parse_rgb(computed[ink_k])
                                )
                                assert ratio >= 4.5, (
                                    f"Chromium token WCAG AA fail on {skin}/{theme} {surf_k}({computed[surf_k]}) "
                                    f"vs {ink_k}({computed[ink_k]}): {ratio:.2f}:1"
                                )

                # Confirm the 3 skins genuinely resolve to distinct paper/dark grounds
                assert len({grounds[(s, "light")] for s in ("classic", "pure", "atelier")}) == 3
                assert len({grounds[(s, "dark")] for s in ("classic", "pure", "atelier")}) == 3

                # 3) Verify mobile viewport (390x844) computed z-index contract: drawer < modal
                page.set_viewport_size({"width": 390, "height": 844})
                z_audit = page.evaluate(
                    """() => {
                        const rootCs = getComputedStyle(document.documentElement);
                        const sb = document.getElementById('sidebar');
                        const sbBd = document.getElementById('sbBackdrop');
                        const modal = document.getElementById('modalRoot');
                        sb.classList.add('mobile-open');
                        const sbBackdropDisplayOpen = getComputedStyle(sbBd).display;
                        sb.classList.remove('mobile-open');
                        const sbBackdropDisplayClosed = getComputedStyle(sbBd).display;
                        return {
                            tokBall: parseInt(rootCs.getPropertyValue('--z-ball'), 10),
                            tokDrawerBackdrop: parseInt(rootCs.getPropertyValue('--z-drawer-backdrop'), 10),
                            tokDrawer: parseInt(rootCs.getPropertyValue('--z-drawer'), 10),
                            tokModal: parseInt(rootCs.getPropertyValue('--z-modal'), 10),
                            sbBackdropZ: parseInt(getComputedStyle(sbBd).zIndex, 10),
                            sidebarZ: parseInt(getComputedStyle(sb).zIndex, 10),
                            modalZ: parseInt(getComputedStyle(modal).zIndex, 10),
                            sbBackdropDisplayOpen,
                            sbBackdropDisplayClosed,
                        };
                    }"""
                )
                assert z_audit["tokBall"] < z_audit["tokDrawerBackdrop"] < z_audit["tokDrawer"] < z_audit["tokModal"], z_audit
                assert z_audit["sbBackdropZ"] < z_audit["sidebarZ"] < z_audit["modalZ"], z_audit
                assert z_audit["sbBackdropDisplayOpen"] == "block", z_audit
                assert z_audit["sbBackdropDisplayClosed"] == "none", z_audit

                # 4) Verify vendor hljs styles are inside @layer vendor so .vsc-hl-layer code.hljs keeps crisp light-on-dark contrast
                hljs_audit = page.evaluate(
                    """() => {
                        document.documentElement.dataset.theme = 'light';
                        document.documentElement.dataset.skin = 'atelier';
                        const hlLight = document.getElementById('hljsLight');
                        const hlDark = document.getElementById('hljsDark');
                        const impRule = hlLight?.sheet?.cssRules?.[0];
                        const card = document.createElement('div');
                        card.className = 'vsc-ide-card';
                        card.innerHTML = '<div class="vsc-hl-layer"><code class="hljs">const x = 1;</code></div>';
                        document.body.appendChild(card);
                        const codeEl = card.querySelector('code.hljs');
                        const fg = getComputedStyle(codeEl).color;
                        const bg = getComputedStyle(card).backgroundColor;
                        card.remove();
                        return {
                            lightLayer: impRule?.layerName || null,
                            darkMedia: hlDark?.media || null,
                            fg,
                            bg,
                        };
                    }"""
                )
                assert hljs_audit["lightLayer"] == "vendor", hljs_audit
                assert hljs_audit["darkMedia"] == "not all", hljs_audit
                vsc_ratio = _wcag_contrast_rgb(_parse_rgb(hljs_audit["bg"]), _parse_rgb(hljs_audit["fg"]))
                assert vsc_ratio >= 10.0, f"VS Code IDE plain code contrast broken by unlayered hljs: {hljs_audit} ({vsc_ratio:.2f}:1)"

                # 5) Verify prefers-reduced-motion: reduce is NOT inverted by !important across layers
                page.emulate_media(reduced_motion="reduce")
                rm_audit = page.evaluate(
                    """() => {
                        document.documentElement.dataset.skin = 'atelier';
                        const btn = document.createElement('button');
                        btn.className = 'btn';
                        btn.textContent = 'Test';
                        document.body.appendChild(btn);
                        const trans = getComputedStyle(btn).transitionProperty;
                        btn.remove();
                        return { transitionProperty: trans };
                    }"""
                )
                assert "transform" not in rm_audit["transitionProperty"], (
                    f"prefers-reduced-motion transition rule defeated by !important layer inversion: {rm_audit}"
                )
                page.emulate_media(reduced_motion="no-preference")

                assert console_errors == [], f"Console errors: {console_errors}"
                assert page_errors == [], f"Page errors: {page_errors}"
                assert http_errors == [], f"HTTP errors: {http_errors}"
                ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def test_slice5_chromium_hidden_utility_and_attr_never_defeated_across_skins():
    """Seam S5: 真机 Chromium 验证 .hidden / [hidden] 在三皮肤高权重组件下绝不被击穿，且取消隐藏后恢复原布局 display。"""
    from playwright.sync_api import sync_playwright

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
                page = ctx.new_page()
                console_errors: list[str] = []
                page_errors: list[str] = []
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                page.on("pageerror", lambda err: page_errors.append(str(err)))

                page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#mainNav", timeout=10000)

                # Dismiss onboarding modal if open on blank DB
                skip_btn = page.locator("#btnObSkip")
                if skip_btn.is_visible():
                    skip_btn.click()
                    page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                # 1) Verify .hidden and [hidden] across high-specificity components in all 3 skins
                cases = [
                    ("div", "modal-backdrop", "grid"),
                    ("div", "graph-drawer", "block"),
                    ("div", "graph-note-overlay", "flex"),
                    ("div", "graph-mastery-strip", "flex"),
                    ("span", "chip", "inline-flex"),
                    ("div", "kw-u-grid", "grid"),
                    ("div", "kw-u-flex", "flex"),
                    ("span", "tiny kw-u-inline", "inline"),
                    ("div", "spiro-dismiss-layer", "block"),
                    ("button", "spiro-corner-close", "grid"),
                ]
                for skin in ("classic", "pure", "atelier"):
                    results = page.evaluate(
                        """([skin, cases]) => {
                            document.documentElement.dataset.skin = skin;
                            const out = [];
                            for (const [tag, cls, expectedShown] of cases) {
                                const el = document.createElement(tag);
                                el.className = cls + ' hidden';
                                document.body.appendChild(el);
                                const dClassHidden = getComputedStyle(el).display;
                                el.classList.remove('hidden');
                                const dShown = getComputedStyle(el).display;
                                el.setAttribute('hidden', '');
                                const dAttrHidden = getComputedStyle(el).display;
                                el.remove();
                                out.push({ cls, expectedShown, dClassHidden, dShown, dAttrHidden });
                            }
                            return out;
                        }""",
                        [skin, cases],
                    )
                    for row in results:
                        assert row["dClassHidden"] == "none", (
                            f"[{skin}] .hidden defeated on .{row['cls']}: got display={row['dClassHidden']}"
                        )
                        assert row["dAttrHidden"] == "none", (
                            f"[{skin}] [hidden] defeated on .{row['cls']}: got display={row['dAttrHidden']}"
                        )
                        assert row["dShown"] == row["expectedShown"], (
                            f"[{skin}] .{row['cls']} unhidden display mismatch: "
                            f"expected {row['expectedShown']}, got {row['dShown']}"
                        )

                # 2) Real interactive click flow: Media -> Import Modal -> switch local/url tabs without inline style.display
                def _read_media_import_panes():
                    return page.evaluate(
                        """() => {
                            const ids = ['mediaImportLocalPane', 'mediaImportUrlPane', 'btnDoMediaUpload', 'btnDoMediaUrlImport'];
                            const res = {};
                            for (const id of ids) {
                                const el = document.getElementById(id);
                                res[id] = { display: getComputedStyle(el).display, inline: el.style.display };
                            }
                            return res;
                        }"""
                    )

                page.click('#mainNav button[data-view="media"]')
                page.wait_for_selector("#btnMediaImportModal", state="visible", timeout=8000)
                page.click("#btnMediaImportModal")
                page.wait_for_selector("#mediaImportModeTabs", state="visible", timeout=5000)

                state_local = _read_media_import_panes()
                assert state_local["mediaImportLocalPane"] == {"display": "grid", "inline": ""}, state_local
                assert state_local["mediaImportUrlPane"] == {"display": "none", "inline": ""}, state_local
                assert state_local["btnDoMediaUpload"]["display"] != "none" and state_local["btnDoMediaUpload"]["inline"] == ""
                assert state_local["btnDoMediaUrlImport"] == {"display": "none", "inline": ""}, state_local

                page.click('#mediaImportModeTabs [data-imode="url"]')
                state_url = _read_media_import_panes()
                assert state_url["mediaImportLocalPane"] == {"display": "none", "inline": ""}, state_url
                assert state_url["mediaImportUrlPane"] == {"display": "grid", "inline": ""}, state_url
                assert state_url["btnDoMediaUpload"] == {"display": "none", "inline": ""}, state_url
                assert state_url["btnDoMediaUrlImport"]["display"] != "none" and state_url["btnDoMediaUrlImport"]["inline"] == ""

                assert console_errors == [], f"Console errors: {console_errors}"
                assert page_errors == [], f"Page errors: {page_errors}"
                ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)




