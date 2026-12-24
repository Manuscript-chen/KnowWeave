"""Ticket 18: 清零样式表 !important 与生效毛玻璃及模态弹窗/移动抽屉无障碍收口（Contract）TDD 契约测试。"""
from __future__ import annotations

import re
from pathlib import Path

from tests.test_css_layer_and_tokens_expand import (
    _find_unlayered_top_level_rules,
    _launch_chromium,
    _parse_rgb,
    _start_isolated_uvicorn,
    _strip_comments_preserve_newlines,
    _wcag_contrast_rgb,
)

WT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = WT_ROOT / "frontend"
CSS_DIR = FRONTEND_DIR / "css"
CORE_CSS_FILES = ("tokens.css", "app.css", "spiro.css", "skins.css")


def _find_active_backdrop_filters(css_text: str) -> list[tuple[int, str]]:
    """Return list of (line_no, declaration) for any non-none backdrop-filter."""
    cleaned = _strip_comments_preserve_newlines(css_text)
    hits: list[tuple[int, str]] = []
    for line_no, line in enumerate(cleaned.splitlines(), 1):
        for m in re.finditer(r"(?:^|[;{\s])((?:-webkit-)?backdrop-filter\s*:\s*([^;}\n]+))", line, flags=re.I):
            val = re.sub(r"!important\b", "", m.group(2), flags=re.I).strip().lower()
            if val != "none":
                hits.append((line_no, m.group(1).strip()))
    return hits


def test_slice1_zero_active_backdrop_filter_static_and_computed_matte_contrast():
    """Seam S1: 全站样式表与运行时注入样式零生效 backdrop-filter，无头 Chromium 计算样式零毛玻璃且面板对比度 >= 4.5:1。"""
    # 1) Static CSS check across all 4 core stylesheets, index.html, and store_view.js
    for name in CORE_CSS_FILES:
        css_text = (CSS_DIR / name).read_text(encoding="utf-8")
        hits = _find_active_backdrop_filters(css_text)
        assert hits == [], f"{name} still has active backdrop-filter declarations: {hits}"

    index_html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    assert _find_active_backdrop_filters(index_html) == [], "index.html must have 0 active backdrop-filter"

    store_js = (FRONTEND_DIR / "js" / "store_view.js").read_text(encoding="utf-8")
    assert _find_active_backdrop_filters(store_js) == [], "store_view.js must have 0 active backdrop-filter"

    # 2) Computed-style check in headless Chromium across all 6 skin x theme combos and visible overlays
    from playwright.sync_api import sync_playwright

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                ctx = browser.new_context(viewport={"width": 1360, "height": 860}, locale="zh-CN")
                page = ctx.new_page()
                console_errors: list[str] = []
                page_errors: list[str] = []
                page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: page_errors.append(str(e)))

                page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#mainNav", timeout=10000)
                if page.locator("#btnObSkip").is_visible():
                    page.click("#btnObSkip")
                    page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                # Probe all previously blurred component classes + live page elements across 6 skin x theme combos
                probe_classes = [
                    "kw-petal-bloom-backdrop",
                    "kw-petal-bloom-panel",
                    "pill-select",
                    "popover",
                    "daily-topbar",
                    "session-tabs-bar",
                    "chat-header",
                    "msg-ai-body",
                    "scroll-bottom-pill",
                    "inspector",
                    "vault-graph-overlay",
                    "graph-note-overlay",
                    "card",
                    "logic-canvas-topbar",
                    "ldag-node",
                    "logic-empty-card",
                    "popover kw-ctx-effort-pop",
                    "ldag-minimap-pill",
                ]
                for skin in ("classic", "pure", "atelier"):
                    for theme in ("light", "dark"):
                        audit = page.evaluate(
                            """([skin, theme, probeClasses]) => {
                                document.documentElement.dataset.skin = skin;
                                document.documentElement.dataset.theme = theme;
                                const activeBlur = [];
                                const checkEl = (el, label) => {
                                    const cs = getComputedStyle(el);
                                    const bf = (cs.backdropFilter || 'none').trim().toLowerCase();
                                    const wbf = (cs.webkitBackdropFilter || 'none').trim().toLowerCase();
                                    if (bf !== 'none' || wbf !== 'none') {
                                        activeBlur.push({ label, bf, wbf });
                                    }
                                };
                                for (const el of document.querySelectorAll('*')) {
                                    checkEl(el, el.tagName + (el.id ? '#' + el.id : '') + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\\s+/).slice(0, 2).join('.') : ''));
                                }
                                const holder = document.createElement('div');
                                document.body.appendChild(holder);
                                for (const cls of probeClasses) {
                                    const d = document.createElement('div');
                                    d.className = cls;
                                    holder.appendChild(d);
                                    checkEl(d, 'probe.' + cls);
                                }
                                const panelProbe = document.createElement('div');
                                panelProbe.style.backgroundColor = 'var(--panel)';
                                holder.appendChild(panelProbe);
                                const readFg = (v) => { panelProbe.style.color = `var(${v})`; return getComputedStyle(panelProbe).color; };
                                const panelBg = getComputedStyle(panelProbe).backgroundColor;
                                const panelInks = { ink: readFg('--ink'), ink2: readFg('--ink-2'), ink3: readFg('--ink-3') };
                                holder.remove();
                                return { activeBlur, panelBg, panelInks };
                            }""",
                            [skin, theme, probe_classes],
                        )
                        assert audit["activeBlur"] == [], (
                            f"[{skin}/{theme}] Computed active backdrop-filter found: {audit['activeBlur']}"
                        )
                        # --panel must be opaque matte (no alpha < 1) with >= 4.5:1 WCAG AA across all 3 ink tiers
                        assert not audit["panelBg"].startswith("rgba("), (
                            f"[{skin}/{theme}] --panel should be solid matte without translucent glass blur, got {audit['panelBg']}"
                        )
                        for ink_k, ink_rgb in audit["panelInks"].items():
                            ratio = _wcag_contrast_rgb(_parse_rgb(audit["panelBg"]), _parse_rgb(ink_rgb))
                            assert ratio >= 4.5, f"[{skin}/{theme}] --panel vs {ink_k} contrast {ratio:.2f}:1 < 4.5:1"

                assert console_errors == [], f"Console errors: {console_errors}"
                assert page_errors == [], f"Page errors: {page_errors}"
                ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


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


def _audit_important_declarations(css_text: str) -> tuple[list[dict], list[dict]]:
    """Parse CSS blocks and classify every `!important` declaration.

    Returns (business_violations, allowed_a11y_reduced_motion).
    Only declarations inside `@layer a11y` AND `@media (prefers-reduced-motion: reduce)`
    for standard reduced-motion properties are allowed.
    """
    cleaned = _strip_comments_preserve_newlines(css_text)
    n = len(cleaned)
    i = 0
    line = 1
    in_str: str | None = None
    stack: list[str] = []
    buf: list[str] = []
    stmt_line = 1
    business: list[dict] = []
    allowed: list[dict] = []

    def _record_decl(raw_decl: str, decl_line: int) -> None:
        if not re.search(r"!important\b", raw_decl, flags=re.I):
            return
        prop = raw_decl.split(":", 1)[0].strip().lower() if ":" in raw_decl else ""
        layers = [h for h in stack if h.lower().startswith("@layer")]
        medias = [h for h in stack if h.lower().startswith("@media")]
        in_a11y = any(re.match(r"@layer\s+a11y\b", h, flags=re.I) for h in layers)
        in_rm = any(re.search(r"prefers-reduced-motion\s*:\s*reduce", h, flags=re.I) for h in medias)
        item = {
            "line": decl_line,
            "prop": prop,
            "decl": " ".join(raw_decl.split())[:120],
            "layers": layers,
            "medias": medias,
        }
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
            hdr = " ".join("".join(buf).split())
            stack.append(hdr)
            buf = []
            i += 1
            continue
        if ch == ";":
            _record_decl("".join(buf), stmt_line)
            buf = []
            i += 1
            continue
        if ch == "}":
            _record_decl("".join(buf), stmt_line)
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


def test_slice2_zero_business_important_and_layer_cascade_integrity():
    """Seam S2: 业务选择器 !important 清零为 0（仅允许 @layer a11y 减动效备案项），且级联与视觉关键样式无退化。"""
    # 1) Static CSS AST audit across all 4 core stylesheets, index.html, and store_view.js runtime CSS
    allowed_inventory: dict[str, list[dict]] = {}
    for name in CORE_CSS_FILES:
        css_text = (CSS_DIR / name).read_text(encoding="utf-8")
        violations, errors = _find_unlayered_top_level_rules(css_text)
        assert not errors and not violations, f"{name} layer errors: {errors + violations}"
        business, allowed = _audit_important_declarations(css_text)
        assert business == [], (
            f"{name} still has {len(business)} business !important declarations "
            f"(first 10: {business[:10]})"
        )
        if allowed:
            allowed_inventory[name] = allowed

    # Verify exact inventoried @layer a11y prefers-reduced-motion !important count (5 in app.css, 2 in skins.css)
    assert set(allowed_inventory.keys()) == {"app.css", "skins.css"}, allowed_inventory
    assert len(allowed_inventory["app.css"]) == 5, allowed_inventory["app.css"]
    assert len(allowed_inventory["skins.css"]) == 2, allowed_inventory["skins.css"]
    for fname, items in allowed_inventory.items():
        for it in items:
            assert it["prop"] in ALLOWED_REDUCED_MOTION_IMPORTANT_PROPS, (f"{fname}: unexpected prop {it}")

    # Zero !important in index.html <style> and store_view.js injected <style>
    index_html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    for m_st in re.finditer(r"<style[^>]*>(.*?)</style>", index_html, flags=re.S | re.I):
        biz, _ = _audit_important_declarations(m_st.group(1))
        assert biz == [], f"index.html <style> has business !important: {biz}"

    store_js = (FRONTEND_DIR / "js" / "store_view.js").read_text(encoding="utf-8")
    m_style = re.search(r"st\.textContent\s*=\s*`(.*?)`;", store_js, re.S)
    assert m_style is not None, "Expected runtime style block in store_view.js"
    sv_biz, sv_allowed = _audit_important_declarations(m_style.group(1))
    assert sv_biz == [] and sv_allowed == [], f"store_view.js injected style still has !important: {sv_biz + sv_allowed}"

    # 2) Live Chromium verification that key cascade rules still win cleanly without !important
    from playwright.sync_api import sync_playwright

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                ctx = browser.new_context(viewport={"width": 1360, "height": 860}, locale="zh-CN")
                page = ctx.new_page()
                page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#mainNav", timeout=10000)
                if page.locator("#btnObSkip").is_visible():
                    page.click("#btnObSkip")
                    page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                desk = page.evaluate(
                    """() => {
                        const root = document.documentElement;
                        root.dataset.skin = 'atelier';
                        root.dataset.theme = 'light';
                        // 1. span.chip stays transparent borderless text
                        const spChip = document.createElement('span');
                        spChip.className = 'chip';
                        spChip.textContent = 'meta';
                        document.body.appendChild(spChip);
                        const chipCs = getComputedStyle(spChip);
                        const chipBg = chipCs.backgroundColor;
                        const chipBorder = chipCs.borderTopWidth;
                        spChip.remove();

                        // 2. vsc-ide-card secondary button keeps high-contrast dark surface in light skin
                        const ide = document.createElement('div');
                        ide.className = 'vsc-ide-card';
                        ide.innerHTML = '<div class="vsc-action-left"><button type="button" class="btn vsc-act-btn">Run</button><div class="vsc-traffic"></div></div>';
                        document.body.appendChild(ide);
                        const vscBtn = ide.querySelector('.vsc-act-btn');
                        const vscBg = getComputedStyle(vscBtn).backgroundColor;
                        const vscFg = getComputedStyle(vscBtn).color;
                        const trafficDisp = getComputedStyle(ide.querySelector('.vsc-traffic')).display;
                        ide.remove();

                        // 3. Font switching serif vs sans on .prose
                        const prose = document.createElement('div');
                        prose.className = 'prose';
                        prose.textContent = 'Math';
                        document.body.appendChild(prose);
                        document.body.dataset.font = 'serif';
                        const serifFont = getComputedStyle(prose).fontFamily;
                        document.body.dataset.font = 'sans';
                        const sansFont = getComputedStyle(prose).fontFamily;
                        prose.remove();

                        // 4. .kw-native-hidden
                        const sel = document.createElement('select');
                        sel.className = 'kw-native-hidden';
                        document.body.appendChild(sel);
                        const nativeHiddenDisp = getComputedStyle(sel).display;
                        sel.remove();

                        return { chipBg, chipBorder, vscBg, vscFg, trafficDisp, serifFont, sansFont, nativeHiddenDisp };
                    }"""
                )
                assert desk["chipBg"] == "rgba(0, 0, 0, 0)" and desk["chipBorder"] == "0px", desk
                assert desk["trafficDisp"] == "none", desk
                assert desk["nativeHiddenDisp"] == "none", desk
                assert desk["serifFont"] != desk["sansFont"], desk
                vsc_btn_ratio = _wcag_contrast_rgb(_parse_rgb(desk["vscBg"]), _parse_rgb(desk["vscFg"]))
                assert vsc_btn_ratio >= 7.0, f"VS Code IDE button contrast regressed: {desk} ({vsc_btn_ratio:.2f}:1)"

                # Mobile viewport (390x844) cascade checks without !important (Scheme 2: #mainNav visible in shared mobile drawer)
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(150)
                mob = page.evaluate(
                    """() => {
                        const navDisp = getComputedStyle(document.getElementById('mainNav')).display;
                        const hideEl = document.querySelector('.hide-on-mobile');
                        const hideMobDisp = hideEl ? getComputedStyle(hideEl).display : 'missing';
                        const btn = document.createElement('button');
                        btn.className = 'btn';
                        btn.textContent = 'Tap';
                        document.body.appendChild(btn);
                        const btnMinH = parseFloat(getComputedStyle(btn).minHeight);
                        btn.remove();
                        return { navDisp, hideMobDisp, btnMinH };
                    }"""
                )
                assert mob["navDisp"] in ("grid", "flex", "block"), f"Mobile drawer #mainNav must be visible in Scheme 2: {mob}"
                assert mob["hideMobDisp"] == "none", f".hide-on-mobile must remain hidden on mobile: {mob}"
                assert 32.0 <= mob["btnMinH"] <= 35.0, f"Mobile .btn min-height must override desktop (30px) within calibrated 32-35px range: {mob}"

                ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def test_slice3_golden_spiral_reload_direct_studio_url_and_860px_drawer_cleanup():
    """Seam S3: 黄金螺线切换刷新不白屏、直达 ?view=studio 双端非空且可正常关闭、跨 860px 缩放自动清除抽屉与遮罩。"""
    from playwright.sync_api import sync_playwright

    # Static guard: GLSL shader must not call unguarded atan(q.y, q.x) at exact origin (0,0)
    frag_src = (FRONTEND_DIR / "shaders" / "mathematical_field.frag").read_text(encoding="utf-8")
    assert "atan(q.y, q.x)" not in frag_src, "golden_spiral atan(q.y, q.x) needs zero-origin NaN guard"
    assert "atan(qp.y, qp.x)" not in frag_src, "polar atan(qp.y, qp.x) needs zero-origin NaN guard"

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                # --- Part A: Narrow drawer (#sidebar.mobile-open) auto-clears across 860px resize ---
                ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN")
                page = ctx.new_page()
                errs: list[str] = []
                page.on("console", lambda m: errs.append(f"console:{m.text}") if m.type == "error" else None)
                page.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))
                page.on("response", lambda r: errs.append(f"http:{r.status}:{r.url}") if r.status >= 400 else None)

                page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#shell", timeout=10000)
                if page.locator("#btnObSkip").is_visible():
                    page.click("#btnObSkip")
                    page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                # Open mobile sidebar drawer
                page.evaluate('() => document.getElementById("sidebar")?.classList.add("mobile-open")')
                page.wait_for_timeout(120)
                open_state = page.evaluate(
                    """() => ({
                        sbOpen: document.getElementById('sidebar').classList.contains('mobile-open'),
                        bdDisp: getComputedStyle(document.getElementById('sbBackdrop')).display,
                    })"""
                )
                assert open_state == {"sbOpen": True, "bdDisp": "block"}, open_state

                # Resize across 860px to desktop -> must clear .mobile-open immediately
                page.set_viewport_size({"width": 1360, "height": 860})
                page.wait_for_timeout(200)
                desk_after = page.evaluate(
                    """() => {
                        const sb = document.getElementById('sidebar');
                        const bd = document.getElementById('sbBackdrop');
                        const hit = document.elementFromPoint(680, 420);
                        return {
                            sbOpen: sb.classList.contains('mobile-open'),
                            bdDisp: getComputedStyle(bd).display,
                            hitId: hit ? hit.id : '',
                        };
                    }"""
                )
                assert desk_after["sbOpen"] is False, f"#sidebar.mobile-open leaked onto desktop: {desk_after}"
                assert desk_after["bdDisp"] == "none", f"#sbBackdrop remained visible on desktop: {desk_after}"
                assert desk_after["hitId"] != "sbBackdrop", f"#sbBackdrop blocked desktop clicks: {desk_after}"

                # Resize BACK to mobile -> drawer must stay closed, never resurrecting #sbBackdrop
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(200)
                mob_back = page.evaluate(
                    """() => {
                        const sb = document.getElementById('sidebar');
                        const bd = document.getElementById('sbBackdrop');
                        const hit = document.elementFromPoint(320, 420);
                        return {
                            sbOpen: sb.classList.contains('mobile-open'),
                            bdDisp: getComputedStyle(bd).display,
                            hitId: hit ? hit.id : '',
                        };
                    }"""
                )
                assert mob_back["sbOpen"] is False, f"#sidebar.mobile-open resurrected on narrow resize: {mob_back}"
                assert mob_back["bdDisp"] == "none", f"#sbBackdrop resurrected blocking mobile clicks: {mob_back}"
                assert mob_back["hitId"] != "sbBackdrop", f"#sbBackdrop blocked mobile clicks: {mob_back}"

                # --- Part B: Golden-spiral switch + fast reload + settled reload (no white screen) ---
                page.set_viewport_size({"width": 1360, "height": 860})
                page.wait_for_timeout(200)
                page.click('#mainNav button[data-view="studio"]')
                page.wait_for_selector('#apMotifGrid [data-motif="golden_spiral"]', state="visible", timeout=8000)
                page.click('#apMotifGrid [data-motif="golden_spiral"]')
                # Also switch motion to 3 (follow pointer) and reload quickly (< 120ms)
                follow_btn = page.locator('#apMotionSeg button[data-v="3"]')
                if follow_btn.is_visible():
                    follow_btn.click()
                page.wait_for_timeout(80)
                page.reload(wait_until="networkidle")
                page.wait_for_selector("#shell", timeout=10000)
                page.wait_for_timeout(500)
                after_fast = page.evaluate(
                    """() => ({
                        motif: window.KWApp?.shader?.motif,
                        shellTextLen: (document.getElementById('shell')?.innerText || '').trim().length,
                        activeViews: Array.from(document.querySelectorAll('.stage > .view.active')).map((e) => e.id),
                        safeMode: document.documentElement.dataset.safeMode || '',
                    })"""
                )
                assert after_fast["motif"] == "golden_spiral", f"golden_spiral lost after fast reload: {after_fast}"
                assert after_fast["shellTextLen"] > 80, f"White screen after golden_spiral reload: {after_fast}"
                assert after_fast["activeViews"], f"No active view after golden_spiral reload: {after_fast}"
                assert after_fast["safeMode"] == "", f"Unexpected safeMode after golden_spiral reload: {after_fast}"

                # Second reload confirms steady-state persistence without white screen
                page.reload(wait_until="networkidle")
                page.wait_for_selector("#shell", timeout=10000)
                page.wait_for_timeout(300)
                assert page.evaluate("() => window.KWApp?.shader?.motif") == "golden_spiral"
                assert page.evaluate("() => (document.getElementById('shell')?.innerText || '').trim().length") > 80
                assert errs == [], f"Errors during drawer/golden_spiral flow: {errs}"
                ctx.close()

                # --- Part C: Direct /?view=studio on desktop (1360x860) and mobile (360x780), plus close & resize ---
                for vp, expect_overlay in (((1360, 860), True), ((360, 780), False)):
                    ctx_s = browser.new_context(viewport={"width": vp[0], "height": vp[1]}, locale="zh-CN")
                    p_s = ctx_s.new_page()
                    s_errs: list[str] = []
                    p_s.on("console", lambda m: s_errs.append(f"console:{m.text}") if m.type == "error" else None)
                    p_s.on("pageerror", lambda e: s_errs.append(f"pageerror:{e}"))
                    p_s.on("response", lambda r: s_errs.append(f"http:{r.status}:{r.url}") if r.status >= 400 else None)

                    p_s.goto(f"{base_url}/?view=studio&lang=zh-CN", wait_until="networkidle")
                    p_s.wait_for_selector("#view-studio.active", timeout=10000)
                    p_s.wait_for_timeout(400)
                    if p_s.locator("#btnObSkip").is_visible():
                        p_s.click("#btnObSkip")
                        p_s.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                    st_info = p_s.evaluate(
                        """() => {
                            const st = document.getElementById('view-studio');
                            const r = st.getBoundingClientRect();
                            return {
                                currentView: window.KWApp?.currentView,
                                isOverlay: st.classList.contains('is-modal-overlay'),
                                hasMobIndex: Boolean(st.querySelector('.st-mob-index-page')),
                                hasDeskLayout: Boolean(st.querySelector('.studio-layout')),
                                textLen: (st.innerText || '').trim().length,
                                w: Math.round(r.width),
                                h: Math.round(r.height),
                            };
                        }"""
                    )
                    assert st_info["currentView"] == "studio", st_info
                    assert st_info["isOverlay"] is expect_overlay, st_info
                    assert st_info["textLen"] > 80 and st_info["w"] >= vp[0] - 2 and st_info["h"] >= 300, st_info
                    if expect_overlay:
                        assert st_info["hasDeskLayout"] is True, st_info
                        # Close desktop Studio overlay via close button -> must cleanly dismiss overlay
                        p_s.click("#btnStudioDeskExitChat")
                        p_s.wait_for_timeout(150)
                        assert p_s.evaluate('() => !document.getElementById("view-studio").classList.contains("is-modal-overlay")')
                        assert p_s.evaluate("() => window.KWApp?.currentView") != "studio"
                        # Re-open Studio, then resize desktop -> 360x780 -> must become mobile index (not blank)
                        p_s.click('#mainNav button[data-view="studio"]')
                        p_s.wait_for_selector("#view-studio.is-modal-overlay", timeout=5000)
                        p_s.set_viewport_size({"width": 360, "height": 780})
                        p_s.wait_for_timeout(300)
                        mob_after = p_s.evaluate(
                            """() => ({
                                isOverlay: document.getElementById('view-studio').classList.contains('is-modal-overlay'),
                                hasMobIndex: Boolean(document.querySelector('#view-studio .st-mob-index-page')),
                                textLen: (document.getElementById('view-studio')?.innerText || '').trim().length,
                            })"""
                        )
                        assert mob_after["isOverlay"] is False and mob_after["hasMobIndex"] is True and mob_after["textLen"] > 80, mob_after
                    else:
                        assert st_info["hasMobIndex"] is True, st_info

                    assert s_errs == [], f"Errors on direct ?view=studio {vp}: {s_errs}"
                    ctx_s.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def test_slice4_modal_focus_trap_and_lifo_stacked_esc_closing():
    """Seam S4: 模态框与设置大面板具备完整 Tab/Shift+Tab 键盘焦点陷阱，多叠层弹窗按 Esc 严格遵循 LIFO 逐层关闭并归还焦点。"""
    from playwright.sync_api import sync_playwright

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                ctx = browser.new_context(viewport={"width": 1360, "height": 860}, locale="zh-CN")
                page = ctx.new_page()
                errs: list[str] = []
                page.on("console", lambda m: errs.append(f"console:{m.text}") if m.type == "error" else None)
                page.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))

                page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#btnRailStudio", timeout=10000)
                if page.locator("#btnObSkip").is_visible():
                    page.click("#btnObSkip")
                    page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                # 1) Open Layer 1: Desktop Settings overlay (#view-studio.is-modal-overlay)
                page.focus("#btnRailStudio")
                page.click("#btnRailStudio")
                page.wait_for_selector("#view-studio.is-modal-overlay", timeout=8000)
                page.wait_for_selector("#btnStDeskRepair", state="visible", timeout=8000)

                studio_a11y = page.evaluate(
                    """() => {
                        const st = document.getElementById('view-studio');
                        return { role: st.getAttribute('role'), modal: st.getAttribute('aria-modal') };
                    }"""
                )
                assert studio_a11y == {"role": "dialog", "modal": "true"}, f"Studio overlay missing dialog semantics: {studio_a11y}"

                # Focus trap check on Layer 1 (Settings overlay): immediate Shift+Tab first (tests container-focus edge case!), then 12 Tab + 4 Shift+Tab
                page.keyboard.press("Shift+Tab")
                assert page.evaluate("() => document.getElementById('view-studio').contains(document.activeElement)"), (
                    "Initial Shift+Tab escaped #view-studio overlay from container focus!"
                )
                for _ in range(12):
                    page.keyboard.press("Tab")
                    inside = page.evaluate("() => document.getElementById('view-studio').contains(document.activeElement)")
                    assert inside, f"Tab escaped #view-studio overlay to {page.evaluate('() => document.activeElement?.outerHTML?.slice(0, 80)')}"
                for _ in range(4):
                    page.keyboard.press("Shift+Tab")
                    inside = page.evaluate("() => document.getElementById('view-studio').contains(document.activeElement)")
                    assert inside, "Shift+Tab escaped #view-studio overlay"

                # 2) Open Layer 2: Repair modal on top of Settings overlay
                page.focus("#btnStDeskRepair")
                page.click("#btnStDeskRepair")
                page.wait_for_selector("#modalRoot:not(.hidden) .modal-box", timeout=5000)
                page.wait_for_timeout(120)

                # Immediate Shift+Tab on Layer 2 must wrap to last focusable inside #modalRoot (never escape!)
                page.keyboard.press("Shift+Tab")
                assert page.evaluate("() => document.querySelector('#modalRoot .modal-box').contains(document.activeElement)"), (
                    "Initial Shift+Tab escaped Layer 2 #modalRoot from .modal-box focus!"
                )

                # Focus trap check on Layer 2 (#modalRoot): Tab & Shift+Tab wrap strictly inside #modalRoot
                seen_in_l2: list[str] = []
                for _ in range(12):
                    page.keyboard.press("Tab")
                    info = page.evaluate(
                        """() => {
                            const box = document.querySelector('#modalRoot .modal-box');
                            const act = document.activeElement;
                            return { inside: Boolean(box && box.contains(act)), id: act?.id || act?.tagName || '' };
                        }"""
                    )
                    assert info["inside"], f"Tab escaped Layer 2 modal: {info}"
                    seen_in_l2.append(info["id"])
                assert len(set(seen_in_l2)) >= 3, f"Tab did not cycle across focusables in Layer 2: {seen_in_l2}"
                for _ in range(4):
                    page.keyboard.press("Shift+Tab")
                    assert page.evaluate("() => document.querySelector('#modalRoot .modal-box').contains(document.activeElement)")

                # 3) Open Layer 3: Nested openModal on top of Layer 2 (true stacked dialog!)
                page.evaluate(
                    """async () => {
                        const { openModal } = await import('/assets/js/ui.js?v=84');
                        openModal({
                            title: 'Nested Confirm',
                            width: 380,
                            bodyHTML: '<button type="button" class="btn" id="nestedBtnA">A</button><button type="button" class="btn primary" id="nestedBtnB">B</button>',
                        });
                    }"""
                )
                page.wait_for_selector("#nestedBtnA", state="visible", timeout=5000)
                page.wait_for_timeout(100)

                stack_info = page.evaluate(
                    """() => {
                        const openModals = Array.from(document.querySelectorAll('.modal-backdrop:not(.hidden)'));
                        const zs = openModals.map((el) => parseInt(getComputedStyle(el).zIndex, 10));
                        return {
                            count: openModals.length,
                            zs,
                            l2StillPresent: Boolean(document.getElementById('btnRepResetUi')),
                            l3Present: Boolean(document.getElementById('nestedBtnA')),
                            studioOpen: document.getElementById('view-studio').classList.contains('is-modal-overlay'),
                        };
                    }"""
                )
                assert stack_info["count"] == 2, f"Expected 2 simultaneous stacked modals, got {stack_info}"
                assert stack_info["zs"][1] > stack_info["zs"][0], f"Stacked modal z-index not ascending: {stack_info}"
                assert stack_info["l2StillPresent"] and stack_info["l3Present"] and stack_info["studioOpen"], stack_info

                # Immediate Shift+Tab + forward Tab trap strictly inside Layer 3 (nested dialog)
                for key in ("Shift+Tab", "Shift+Tab", "Tab", "Tab", "Tab", "Tab", "Shift+Tab"):
                    page.keyboard.press(key)
                    in_l3 = page.evaluate(
                        """() => {
                            const topLayer = Array.from(document.querySelectorAll('.modal-backdrop:not(.hidden)')).pop();
                            return Boolean(topLayer && topLayer.contains(document.activeElement));
                        }"""
                    )
                    assert in_l3, f"{key} escaped topmost nested Layer 3 modal"

                # LIFO Esc #1 -> closes ONLY Layer 3; Layer 2 & Layer 1 remain open
                page.keyboard.press("Escape")
                page.wait_for_timeout(120)
                after_esc1 = page.evaluate(
                    """() => ({
                        openModals: document.querySelectorAll('.modal-backdrop:not(.hidden)').length,
                        l3Gone: !document.getElementById('nestedBtnA'),
                        l2StillOpen: Boolean(document.getElementById('btnRepResetUi')) && !document.getElementById('modalRoot').classList.contains('hidden'),
                        studioStillOpen: document.getElementById('view-studio').classList.contains('is-modal-overlay'),
                        focusInL2: document.getElementById('modalRoot').contains(document.activeElement),
                    })"""
                )
                assert after_esc1 == {
                    "openModals": 1,
                    "l3Gone": True,
                    "l2StillOpen": True,
                    "studioStillOpen": True,
                    "focusInL2": True,
                }, f"Esc #1 did not follow LIFO: {after_esc1}"

                # LIFO Esc #2 -> closes ONLY Layer 2; Layer 1 (Settings overlay) remains open & receives restored focus
                page.keyboard.press("Escape")
                page.wait_for_timeout(120)
                after_esc2 = page.evaluate(
                    """() => ({
                        openModals: document.querySelectorAll('.modal-backdrop:not(.hidden)').length,
                        studioStillOpen: document.getElementById('view-studio').classList.contains('is-modal-overlay'),
                        activeId: document.activeElement?.id || '',
                    })"""
                )
                assert after_esc2["openModals"] == 0, f"Esc #2 failed to close Layer 2: {after_esc2}"
                assert after_esc2["studioStillOpen"] is True, f"Esc #2 erroneously closed Layer 1 Settings too: {after_esc2}"
                assert after_esc2["activeId"] == "btnStDeskRepair", f"Focus not restored to trigger in Layer 1: {after_esc2}"

                # LIFO Esc #3 -> closes Layer 1 (Settings overlay) & restores focus to #btnRailStudio
                page.keyboard.press("Escape")
                page.wait_for_timeout(120)
                after_esc3 = page.evaluate(
                    """() => ({
                        studioOpen: document.getElementById('view-studio').classList.contains('is-modal-overlay'),
                        currentView: window.KWApp?.currentView,
                        activeId: document.activeElement?.id || '',
                    })"""
                )
                assert after_esc3["studioOpen"] is False, f"Esc #3 failed to close Settings overlay: {after_esc3}"
                assert after_esc3["currentView"] != "studio", after_esc3
                assert after_esc3["activeId"] == "btnRailStudio", f"Focus not restored to #btnRailStudio: {after_esc3}"

                # 4) Command Palette (Ctrl+K): focus inside list + Esc closes cleanly
                page.keyboard.press("Control+k")
                page.wait_for_selector("#cmdPalFilter", state="visible", timeout=5000)
                page.keyboard.press("Tab")
                assert page.evaluate("() => document.getElementById('modalRoot').contains(document.activeElement)")
                page.keyboard.press("Escape")
                page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                assert errs == [], f"Errors during modal focus trap / LIFO Esc test: {errs}"
                ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def test_slice5_four_viewports_seven_destinations_zero_overflow_zero_blur_zero_click_block():
    """Seam S5: 四视口（1360×860、880×800、390×844、360×780）遍历全部 7 项一级目的地，零横向溢出、零遮罩阻断、零生效毛玻璃、零报错。"""
    from playwright.sync_api import sync_playwright

    viewports = (
        (1360, 860, False),
        (880, 800, False),
        (390, 844, True),
        (360, 780, True),
    )
    destinations = ("daily", "chat", "notes", "graph", "learn", "media", "studio")

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                for vw, vh, is_mob in viewports:
                    ctx = browser.new_context(viewport={"width": vw, "height": vh}, locale="zh-CN")
                    page = ctx.new_page()
                    errs: list[str] = []
                    page.on("console", lambda m: errs.append(f"console:{m.text}") if m.type == "error" else None)
                    page.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))
                    page.on("response", lambda r: errs.append(f"http:{r.status}:{r.url}") if r.status >= 400 else None)

                    page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                    page.wait_for_selector("#shell", timeout=10000)
                    if page.locator("#btnObSkip").is_visible():
                        page.click("#btnObSkip")
                        page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                    if is_mob:
                        # Scheme 2 default: floating ball hidden & pointer-events:none so bottom taps are never blocked
                        ball_ok = page.evaluate(
                            """([vw, vh]) => {
                                const root = document.querySelector('.spiro-float-root');
                                const hit = document.getElementById('spiroCoreHit');
                                const rcs = root ? getComputedStyle(root) : null;
                                const hcs = hit ? getComputedStyle(hit) : null;
                                const corner = document.elementFromPoint(Math.max(8, vw - 36), Math.max(8, vh - 36));
                                return {
                                    hidden: !root || root.classList.contains('is-hidden') || rcs.visibility === 'hidden' || rcs.pointerEvents === 'none' || !hit || hcs.visibility === 'hidden',
                                    blocksCorner: Boolean(corner && (corner.id === 'spiroCoreHit' || corner.closest?.('.spiro-float-root'))),
                                };
                            }""",
                            [vw, vh],
                        )
                        assert ball_ok["hidden"] and not ball_ok["blocksCorner"], f"[{vw}x{vh}] Default mobile floating ball should be hidden/non-blocking: {ball_ok}"

                    for dest in destinations:
                        if not is_mob:
                            # If Studio overlay is open from prior step, close it first
                            if page.evaluate('() => document.getElementById("view-studio")?.classList.contains("is-modal-overlay")'):
                                page.keyboard.press("Escape")
                                page.wait_for_timeout(120)
                            page.click(f'#mainNav button[data-view="{dest}"]')
                        else:
                            # Target ONLY the currently active view/layer's ≡ menu button (avoids picking an inactive layer's button)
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
                            menu_btn.wait_for(state="visible", timeout=6000)
                            menu_btn.click()
                            page.wait_for_selector("#sidebar.mob-open", state="visible", timeout=6000)
                            nav_sel = f'#sidebar.mob-open #mainNav button[data-view="{dest}"]'
                            page.wait_for_selector(nav_sel, state="visible", timeout=6000)
                            page.click(nav_sel)
                        page.wait_for_timeout(480)

                        # Confirm the exact requested destination actually rendered active!
                        active_ok = page.evaluate(
                            """(dest) => {
                                if (dest === 'daily') return Boolean(document.querySelector('#view-chat.active #homeDailyLayer.active'));
                                if (dest === 'chat') return Boolean(document.querySelector('#view-chat.active #homeChatLayer.active'));
                                return Boolean(document.getElementById('view-' + dest)?.classList.contains('active'));
                            }""",
                            dest,
                        )
                        assert active_ok, f"[{vw}x{vh}] Destination {dest!r} did not become active!"

                        metrics = page.evaluate(
                            """([vw, vh, dest]) => {
                                const doc = document.documentElement;
                                const overflowX = Math.max(0, doc.scrollWidth - doc.clientWidth);
                                const bodyOverflowX = Math.max(0, document.body.scrollWidth - doc.clientWidth);
                                const sbBd = document.getElementById('sbBackdrop');
                                const sbBdDisp = sbBd ? getComputedStyle(sbBd).display : 'none';
                                const modalVisible = document.querySelectorAll('.modal-backdrop:not(.hidden)').length;
                                const vaultBdVisible = document.querySelectorAll('.vault-drawer-backdrop.show').length;
                                const centerHit = document.elementFromPoint(Math.round(vw * 0.5), Math.round(vh * 0.5));
                                const centerBlockedByBackdrop = Boolean(
                                    centerHit && (
                                        centerHit.id === 'sbBackdrop' ||
                                        centerHit.classList.contains('vault-drawer-backdrop') ||
                                        centerHit.classList.contains('modal-backdrop')
                                    )
                                );
                                // Check active backdrop-filter across all rendered elements
                                const activeBlurs = [];
                                for (const el of document.querySelectorAll('*')) {
                                    const cs = getComputedStyle(el);
                                    const bf = (cs.backdropFilter || 'none').trim().toLowerCase();
                                    const wbf = (cs.webkitBackdropFilter || 'none').trim().toLowerCase();
                                    if (bf !== 'none' || wbf !== 'none') {
                                        activeBlurs.push({ tag: el.tagName, id: el.id, cls: String(el.className || '').slice(0, 40), bf, wbf });
                                    }
                                }
                                // Find any visible element jutting right past viewport
                                const offenders = [];
                                if (overflowX > 0 || bodyOverflowX > 0) {
                                    for (const el of document.querySelectorAll('body *')) {
                                        const r = el.getBoundingClientRect();
                                        if (r.width > 0 && r.height > 0 && r.right > vw + 1) {
                                            const cs = getComputedStyle(el);
                                            if (cs.visibility !== 'hidden' && cs.display !== 'none') {
                                                offenders.push({
                                                    tag: el.tagName,
                                                    id: el.id,
                                                    cls: String(el.className || '').slice(0, 50),
                                                    right: Math.round(r.right),
                                                    w: Math.round(r.width),
                                                });
                                                if (offenders.length >= 6) break;
                                            }
                                        }
                                    }
                                }
                                return {
                                    dest,
                                    overflowX,
                                    bodyOverflowX,
                                    sbBdDisp,
                                    modalVisible,
                                    vaultBdVisible,
                                    centerBlockedByBackdrop,
                                    activeBlurs,
                                    offenders,
                                };
                            }""",
                            [vw, vh, dest],
                        )
                        assert metrics["overflowX"] == 0 and metrics["bodyOverflowX"] == 0, (
                            f"[{vw}x{vh} {dest}] Horizontal overflow detected: {metrics}"
                        )
                        assert metrics["sbBdDisp"] == "none", f"[{vw}x{vh} {dest}] Stuck #sbBackdrop: {metrics}"
                        assert metrics["modalVisible"] == 0, f"[{vw}x{vh} {dest}] Unexpected modal backdrop: {metrics}"
                        assert metrics["vaultBdVisible"] == 0, f"[{vw}x{vh} {dest}] Stuck vault backdrop: {metrics}"
                        assert metrics["centerBlockedByBackdrop"] is False, (
                            f"[{vw}x{vh} {dest}] Backdrop blocking center clicks: {metrics}"
                        )
                        assert metrics["activeBlurs"] == [], f"[{vw}x{vh} {dest}] Computed active blur: {metrics}"

                    assert errs == [], f"[{vw}x{vh}] Console/page/HTTP errors: {errs}"
                    ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)




