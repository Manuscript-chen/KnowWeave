"""Ticket 19 vertical-slice TDD tests:
8 fine appearance & interaction prefs, Primary-4 + Collapsed-4 + Dev Lab,
mobile custom touch-friendly HSV color picker, and mobile first-launch static motion=0.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError


# =====================================================================
# Slice 1 (Seam S1): Backend Pydantic schema & /api/system/preferences
# =====================================================================
def test_slice1_preferences_schema_and_api_support_all_eight_prefs_and_mobile_motion(client):
    """Seam S1: theme='system'、density='spacious'、mobile_motion、以及全部 8 项外观与交互偏好通过严格校验并完整持久化。"""
    from app.config import AppPreferencesSchema, AppearancePrefs, InteractionPrefs

    # 1) Schema defaults
    cfg = AppPreferencesSchema()
    assert cfg.appearance.theme == "light"
    assert cfg.appearance.font_size == 15
    assert cfg.appearance.math_scale == 1.04
    assert cfg.appearance.density == "comfortable"
    assert cfg.appearance.motion == 2
    assert cfg.appearance.mobile_motion is None
    assert cfg.interaction.send_on_enter is True
    assert cfg.interaction.slash_autocomplete is True
    assert cfg.interaction.auto_open_inspector is True
    assert cfg.interaction.sound_cue is False

    # 2) New valid values accepted alongside legacy values
    ap_sys = AppearancePrefs(theme="system", density="spacious", font_size=17, math_scale=1.25, mobile_motion=0)
    assert ap_sys.theme == "system"
    assert ap_sys.density == "spacious"
    assert ap_sys.mobile_motion == 0
    assert AppearancePrefs(theme="auto").theme == "auto"

    # 3) Out-of-bounds / invalid values strictly rejected (including bool & NaN on math_scale / mobile_motion)
    for bad in (
        {"theme": "oled"},
        {"density": "dense"},
        {"font_size": True},
        {"math_scale": True},
        {"math_scale": float("nan")},
        {"mobile_motion": -1},
        {"mobile_motion": 4},
        {"mobile_motion": True},
    ):
        with pytest.raises(ValidationError):
            AppearancePrefs(**bad)

    assert InteractionPrefs(send_on_enter=False, slash_autocomplete=False, auto_open_inspector=False, sound_cue=True).sound_cue is True

    # 4) Public HTTP PUT/GET /api/system/preferences round-trip for all 8 prefs + mobile_motion
    r_put = client.put(
        "/api/system/preferences",
        json={
            "appearance": {
                "font_size": 17,
                "math_scale": 1.25,
                "density": "spacious",
                "theme": "system",
                "palette": "custom",
                "custom_accent": "#2E7D6B",
                "mobile_motion": 1,
            },
            "interaction": {
                "send_on_enter": False,
                "slash_autocomplete": False,
                "auto_open_inspector": False,
                "sound_cue": True,
            },
        },
    )
    assert r_put.status_code == 200, r_put.text
    saved = r_put.json()
    assert saved["appearance"]["font_size"] == 17
    assert saved["appearance"]["math_scale"] == 1.25
    assert saved["appearance"]["density"] == "spacious"
    assert saved["appearance"]["theme"] == "system"
    assert saved["appearance"]["palette"] == "custom"
    assert saved["appearance"]["custom_accent"] == "#2E7D6B"
    assert saved["appearance"]["mobile_motion"] == 1
    assert saved["interaction"]["send_on_enter"] is False
    assert saved["interaction"]["slash_autocomplete"] is False
    assert saved["interaction"]["auto_open_inspector"] is False
    assert saved["interaction"]["sound_cue"] is True

    # GET returns identical persisted values
    r_get = client.get("/api/system/preferences")
    assert r_get.status_code == 200
    got = r_get.json()
    assert got["appearance"]["theme"] == "system"
    assert got["appearance"]["density"] == "spacious"
    assert got["appearance"]["mobile_motion"] == 1
    assert got["interaction"]["sound_cue"] is True
    assert got["interaction"]["send_on_enter"] is False
    assert got["interaction"]["slash_autocomplete"] is False
    assert got["interaction"]["auto_open_inspector"] is False

    # 5) Invalid payloads rejected with 422 without clamping or corrupting stored prefs; Ticket 21 ERR_* preserved
    r_bad_bool = client.put("/api/system/preferences", json={"appearance": {"mobile_motion": True}})
    assert r_bad_bool.status_code == 422
    assert "ERR_CONFIG_BOOL_NOT_INT" in r_bad_bool.text

    r_bad_density = client.put("/api/system/preferences", json={"appearance": {"density": "tight"}})
    assert r_bad_density.status_code == 422

    r_bad_theme = client.put("/api/system/preferences", json={"appearance": {"theme": "sepia"}})
    assert r_bad_theme.status_code == 422

    # Stored prefs remain intact after rejected requests
    after_bad = client.get("/api/system/preferences").json()
    assert after_bad["appearance"]["theme"] == "system"
    assert after_bad["appearance"]["density"] == "spacious"
    assert after_bad["appearance"]["mobile_motion"] == 1


# =====================================================================
# Slice 2 (Seam S2): font_size, math_scale, density, theme='system' live
# =====================================================================
def _dismiss_onboarding(page):
    skip_btn = page.locator("#btnObSkip")
    if skip_btn.is_visible():
        skip_btn.click()
        page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)


def test_slice2_font_size_math_scale_density_and_system_theme_live():
    """Seam S2: 全局字号、公式单独缩放、界面三档密度、深浅色跟随系统均在真机 Chromium 产生独立可观测效果并跨刷新持久化。"""
    from playwright.sync_api import sync_playwright
    from tests.test_css_layer_and_tokens_expand import _launch_chromium, _start_isolated_uvicorn

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                ctx = browser.new_context(
                    viewport={"width": 1440, "height": 900},
                    locale="zh-CN",
                    color_scheme="light",
                )
                page = ctx.new_page()
                errs: list[str] = []
                page.on("console", lambda m: errs.append(f"console:{m.text}") if m.type == "error" else None)
                page.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))
                page.on("response", lambda r: errs.append(f"http:{r.status}:{r.url}") if r.status >= 400 else None)

                page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#mainNav", timeout=10000)
                _dismiss_onboarding(page)

                # Open Settings overlay
                page.click('#mainNav button[data-view="studio"]')
                page.wait_for_selector("#apThemeSeg", state="visible", timeout=8000)

                # 1) Measure baseline body font size + KaTeX math font size (mount a real KaTeX formula probe in prose)
                def _measure_typo():
                    return page.evaluate(
                        """() => {
                            let host = document.getElementById('kwTestTypoProbe');
                            if (!host) {
                                host = document.createElement('div');
                                host.id = 'kwTestTypoProbe';
                                host.className = 'prose';
                                host.innerHTML = '<p id="kwProbeBody">正文测验</p><span class="katex" id="kwProbeMath">E=mc^2</span>';
                                document.body.appendChild(host);
                            }
                            const setLbl = document.querySelector('#kwPrefsPrimary4 .kw-set-lbl');
                            const tinyEl = document.querySelector('#kwPrefsPrimary4 .tiny');
                            const navEl = document.querySelector('#mainNav .nav-btn');
                            const prevEl = document.getElementById('apFontSizePreview');
                            const rangeEl = document.getElementById('apFontSizeRange');
                            return {
                                bodyFs: parseFloat(getComputedStyle(document.body).fontSize),
                                proseFs: parseFloat(getComputedStyle(host).fontSize),
                                mathFs: parseFloat(getComputedStyle(document.getElementById('kwProbeMath')).fontSize),
                                setLblFs: setLbl ? parseFloat(getComputedStyle(setLbl).fontSize) : 0,
                                tinyFs: tinyEl ? parseFloat(getComputedStyle(tinyEl).fontSize) : 0,
                                navFs: navEl ? parseFloat(getComputedStyle(navEl).fontSize) : 0,
                                previewFs: prevEl ? parseFloat(getComputedStyle(prevEl).fontSize) : 0,
                                rangePct: rangeEl ? rangeEl.style.getPropertyValue('--range-pct').trim() : '',
                                cssBodyVar: getComputedStyle(document.documentElement).getPropertyValue('--font-size-body').trim(),
                                cssMathVar: getComputedStyle(document.documentElement).getPropertyValue('--math-scale').trim(),
                            };
                        }"""
                    )

                base_t = _measure_typo()
                assert abs(base_t["bodyFs"] - 15.0) < 0.6, base_t
                assert base_t["rangePct"] == "40.00%", f"Expected 15px slider rangePct=40.00%, got {base_t}"

                # Change font_size via real UI range slider -> 18px
                page.locator("#apFontSizeRange").fill("18")
                page.locator("#apFontSizeRange").dispatch_event("input")
                page.locator("#apFontSizeRange").dispatch_event("change")
                page.wait_for_timeout(120)
                big_font_t = _measure_typo()
                assert abs(big_font_t["bodyFs"] - 18.0) < 0.5, f"font_size did not scale body: {big_font_t}"
                assert abs(big_font_t["proseFs"] - 18.0) < 0.5, f"font_size did not scale prose: {big_font_t}"
                assert big_font_t["setLblFs"] > base_t["setLblFs"] + 1.5, f"Settings label did not scale: {base_t} -> {big_font_t}"
                assert big_font_t["tinyFs"] > base_t["tinyFs"] + 1.2, f"Caption .tiny did not scale: {base_t} -> {big_font_t}"
                assert big_font_t["navFs"] > base_t["navFs"] + 1.5, f"Sidebar .nav-btn did not scale: {base_t} -> {big_font_t}"
                assert abs(big_font_t["previewFs"] - 18.0) < 0.5, f"Preview line did not scale: {big_font_t}"
                assert big_font_t["rangePct"] == "100.00%", f"Range fill pct did not sync to 100%: {big_font_t}"

                # 2) Open adjacent folded 4-item <details> (#kwPrefsMore4) and change math_scale independently
                assert page.evaluate("() => !document.getElementById('kwPrefsMore4')?.open"), (
                    "#kwPrefsMore4 must be collapsed by default"
                )
                page.click("#kwPrefsMore4 > summary")
                page.wait_for_selector("#apMathScaleRange", state="visible", timeout=5000)

                page.locator("#apMathScaleRange").fill("1.35")
                page.locator("#apMathScaleRange").dispatch_event("input")
                page.locator("#apMathScaleRange").dispatch_event("change")
                page.wait_for_timeout(120)
                big_math_t = _measure_typo()
                # Body stays 18px, while .katex scales to ~18 * 1.35 = 24.3px!
                assert abs(big_math_t["bodyFs"] - 18.0) < 0.5, f"math_scale mutated body fontSize: {big_math_t}"
                assert big_math_t["mathFs"] > big_font_t["mathFs"] + 4.0, (
                    f"math_scale=1.35 did not scale .katex independently: before={big_font_t}, after={big_math_t}"
                )
                assert abs((big_math_t["mathFs"] / big_math_t["proseFs"]) - 1.35) < 0.06, big_math_t

                # Shrink math_scale to 0.85 while body stays 18px
                page.locator("#apMathScaleRange").fill("0.85")
                page.locator("#apMathScaleRange").dispatch_event("input")
                page.locator("#apMathScaleRange").dispatch_event("change")
                page.wait_for_timeout(120)
                small_math_t = _measure_typo()
                assert abs(small_math_t["bodyFs"] - 18.0) < 0.5, small_math_t
                assert abs((small_math_t["mathFs"] / small_math_t["proseFs"]) - 0.85) < 0.06, small_math_t

                # 3) Density: toggle compact -> comfortable -> spacious and verify html[data-density] + computed spacing
                def _measure_density_spacing():
                    return page.evaluate(
                        """() => {
                            const nav = document.querySelector('#mainNav .nav-btn');
                            const row = document.querySelector('.kw-set-row');
                            let card = document.getElementById('kwProbeCard');
                            if (!card) {
                                card = document.createElement('div');
                                card.id = 'kwProbeCard';
                                card.className = 'card';
                                card.textContent = 'card';
                                document.body.appendChild(card);
                            }
                            let msgHost = document.getElementById('kwProbeMsgs');
                            if (!msgHost) {
                                msgHost = document.createElement('div');
                                msgHost.id = 'kwProbeMsgs';
                                msgHost.className = 'messages-inner';
                                msgHost.innerHTML = '<div class="msg-row user"><div class="msg-user-bubble" id="kwProbeUserBubble">密度验证消息</div></div>';
                                document.body.appendChild(msgHost);
                            }
                            const bubble = document.getElementById('kwProbeUserBubble');
                            return {
                                attr: document.documentElement.dataset.density || '',
                                cardPadTop: parseFloat(getComputedStyle(card).paddingTop),
                                navHeight: nav ? parseFloat(getComputedStyle(nav).height) : 0,
                                rowPadTop: row ? parseFloat(getComputedStyle(row).paddingTop) : 0,
                                msgRowGap: parseFloat(getComputedStyle(msgHost).rowGap),
                                msgBubblePadTop: bubble ? parseFloat(getComputedStyle(bubble).paddingTop) : 0,
                                bodyFs: parseFloat(getComputedStyle(document.body).fontSize),
                            };
                        }"""
                    )

                page.click('#apDensitySeg button[data-v="compact"]')
                page.wait_for_timeout(100)
                d_compact = _measure_density_spacing()
                assert d_compact["attr"] == "compact", d_compact
                # Density must NOT clobber user's chosen font_size (18px)!
                assert abs(d_compact["bodyFs"] - 18.0) < 0.5, f"compact density overwrote font_size: {d_compact}"

                page.click('#apDensitySeg button[data-v="comfortable"]')
                page.wait_for_timeout(100)
                d_comfort = _measure_density_spacing()
                assert d_comfort["attr"] == "comfortable", d_comfort

                page.click('#apDensitySeg button[data-v="spacious"]')
                page.wait_for_timeout(100)
                d_spacious = _measure_density_spacing()
                assert d_spacious["attr"] == "spacious", d_spacious

                assert d_compact["cardPadTop"] < d_comfort["cardPadTop"] < d_spacious["cardPadTop"], (
                    f"Card padding did not scale with density: {d_compact} / {d_comfort} / {d_spacious}"
                )
                assert d_compact["navHeight"] < d_comfort["navHeight"] < d_spacious["navHeight"], (
                    f"Nav height did not scale with density: {d_compact} / {d_comfort} / {d_spacious}"
                )
                assert d_compact["rowPadTop"] < d_comfort["rowPadTop"] < d_spacious["rowPadTop"], (
                    f"Settings row padding did not scale with density: {d_compact} / {d_comfort} / {d_spacious}"
                )
                assert d_compact["msgRowGap"] < d_comfort["msgRowGap"] < d_spacious["msgRowGap"], (
                    f"Chat message row-gap did not scale with density: {d_compact} / {d_comfort} / {d_spacious}"
                )
                assert d_compact["msgBubblePadTop"] < d_comfort["msgBubblePadTop"] < d_spacious["msgBubblePadTop"], (
                    f"Chat message bubble padding did not scale with density: {d_compact} / {d_comfort} / {d_spacious}"
                )

                # 4) Theme: 'system' follows OS prefers-color-scheme live (light -> dark -> light)
                page.click('#apThemeSeg button[data-v="system"]')
                page.wait_for_timeout(100)
                assert page.evaluate("() => document.documentElement.dataset.themePref") == "system"
                assert page.evaluate("() => document.documentElement.dataset.theme") == "light"

                # Emulate OS dark mode switch live -> html[data-theme] must immediately become 'dark'
                page.emulate_media(color_scheme="dark")
                page.wait_for_timeout(150)
                assert page.evaluate("() => document.documentElement.dataset.theme") == "dark", (
                    "theme='system' did not react live to prefers-color-scheme: dark"
                )
                assert page.evaluate("() => document.documentElement.dataset.themePref") == "system"

                # Emulate OS back to light -> html[data-theme] immediately flips back to 'light'
                page.emulate_media(color_scheme="light")
                page.wait_for_timeout(150)
                assert page.evaluate("() => document.documentElement.dataset.theme") == "light", (
                    "theme='system' did not react live to prefers-color-scheme: light"
                )

                # Wait for debounced save and confirm persistence across reload (with dark OS scheme)
                page.wait_for_timeout(550)
                page.emulate_media(color_scheme="dark")
                page.reload(wait_until="networkidle")
                page.wait_for_selector("#mainNav", timeout=10000)
                page.wait_for_timeout(200)

                after_reload = page.evaluate(
                    """() => ({
                        themePref: document.documentElement.dataset.themePref || '',
                        theme: document.documentElement.dataset.theme || '',
                        density: document.documentElement.dataset.density || '',
                        bodyFs: parseFloat(getComputedStyle(document.body).fontSize),
                        mathScale: getComputedStyle(document.documentElement).getPropertyValue('--math-scale').trim(),
                    })"""
                )
                assert after_reload["themePref"] == "system", after_reload
                assert after_reload["theme"] == "dark", after_reload
                assert after_reload["density"] == "spacious", after_reload
                assert abs(after_reload["bodyFs"] - 18.0) < 0.5, after_reload
                assert abs(float(after_reload["mathScale"]) - 0.85) < 0.02, after_reload

                # Verify mobile viewport (390x844) does NOT override font_size or math_scale!
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(150)
                mob_t = _measure_typo()
                assert abs(mob_t["bodyFs"] - 18.0) < 0.5, f"Mobile CSS clobbered font_size: {mob_t}"
                assert abs((mob_t["mathFs"] / mob_t["proseFs"]) - 0.85) < 0.06, f"Mobile CSS clobbered math_scale: {mob_t}"

                assert errs == [], f"Errors during Slice 2: {errs}"
                ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


# =====================================================================
# Slice 3 (Seam S3): send_on_enter + isComposing, slash_autocomplete,
#                    auto_open_inspector, sound_cue
# =====================================================================
def test_slice3_interaction_prefs_send_on_enter_ime_slash_inspector_and_sound_cue():
    """Seam S3: 回车发送与 IME 合成态保护、/ 快捷命令、自动弹右侧图解/参考栏及微操作提示音全部真实可启停并持久化。"""
    from playwright.sync_api import sync_playwright
    from tests.test_css_layer_and_tokens_expand import _launch_chromium, _start_isolated_uvicorn

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
                page = ctx.new_page()
                errs: list[str] = []
                page.on("console", lambda m: errs.append(f"console:{m.text}") if m.type == "error" else None)
                page.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))
                page.on("response", lambda r: errs.append(f"http:{r.status}:{r.url}") if r.status >= 400 else None)

                # Instrument AudioContext cleanly at boundary to observe real Web Audio API synthesis calls
                page.add_init_script(
                    """(() => {
                        window.__kwTestOscCalls = 0;
                        const OrigAC = window.AudioContext || window.webkitAudioContext;
                        if (OrigAC) {
                            const origCreateOsc = OrigAC.prototype.createOscillator;
                            OrigAC.prototype.createOscillator = function () {
                                window.__kwTestOscCalls += 1;
                                return origCreateOsc.apply(this, arguments);
                            };
                        }
                    })();"""
                )

                page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#mainNav", timeout=10000)
                _dismiss_onboarding(page)

                # Create a fresh chat session
                page.click('#mainNav button[data-view="chat"]')
                page.wait_for_selector("#input-0", state="visible", timeout=8000)

                # --- 1) IME composition protection even when send_on_enter=true ---
                page.fill("#input-0", "拼音选词测试")
                sent_before = page.locator("#msgs-0 .msg-row.user").count()
                page.evaluate(
                    """() => {
                        const inp = document.getElementById('input-0');
                        inp.focus();
                        inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true, cancelable: true }));
                        const ev229 = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true });
                        Object.defineProperty(ev229, 'keyCode', { value: 229 });
                        inp.dispatchEvent(ev229);
                    }"""
                )
                page.wait_for_timeout(150)
                assert page.input_value("#input-0") == "拼音选词测试", "IME Enter accidentally sent message!"
                assert page.locator("#msgs-0 .msg-row.user").count() == sent_before

                # --- 2) slash_autocomplete ON -> typing '/' shows #slash-0 ---
                page.fill("#input-0", "/")
                page.locator("#input-0").dispatch_event("input")
                page.wait_for_timeout(100)
                assert page.evaluate("() => getComputedStyle(document.getElementById('slash-0')).display !== 'none'"), (
                    "slash_autocomplete ON did not show #slash-0 popover"
                )
                assert page.locator("#slash-0 .pop-item[data-cmd]").count() >= 1

                # --- 3) sound_cue OFF by default -> zero WebAudio oscillator calls ---
                sound_off_res = page.evaluate(
                    """async () => {
                        const { playSoundCue } = await import('/assets/js/ui.js?v=84');
                        const played = playSoundCue('tap');
                        return {
                            played,
                            oscCalls: window.__kwTestOscCalls,
                            count: Number(document.documentElement.dataset.soundCueCount || 0),
                        };
                    }"""
                )
                assert sound_off_res["played"] is False, sound_off_res
                assert sound_off_res["oscCalls"] == 0, sound_off_res
                assert sound_off_res["count"] == 0, sound_off_res

                # --- 4) Open Settings: toggle send_on_enter OFF, slash_autocomplete OFF, auto_open_inspector OFF, sound_cue ON ---
                page.click('#mainNav button[data-view="studio"]')
                page.wait_for_selector("#kwPrefsPrimary4", state="visible", timeout=8000)

                page.click("label.switch:has(#apSendOnEnter)")
                page.click("#kwPrefsMore4 > summary")
                page.wait_for_selector("#apSlashAutocomplete", state="attached", timeout=5000)
                page.click("label.switch:has(#apSlashAutocomplete)")
                page.click("label.switch:has(#apAutoOpenInspector)")
                page.click("label.switch:has(#apSoundCue)")
                page.wait_for_timeout(200)

                # Toggling sound_cue ON must have synthesized a soft chime via Web Audio API with 0 errors
                sound_on_res = page.evaluate(
                    """async () => {
                        const { playSoundCue } = await import('/assets/js/ui.js?v=84');
                        const played = playSoundCue('send');
                        return {
                            played,
                            oscCalls: window.__kwTestOscCalls,
                            count: Number(document.documentElement.dataset.soundCueCount || 0),
                            last: document.documentElement.dataset.soundCueLast || '',
                        };
                    }"""
                )
                assert sound_on_res["played"] is True, sound_on_res
                assert sound_on_res["oscCalls"] >= 1, f"Expected Web Audio createOscillator call: {sound_on_res}"
                assert sound_on_res["count"] >= 1 and sound_on_res["last"] == "send", sound_on_res

                # Close Settings and return to Chat
                page.click("#btnStudioDeskExitChat")
                page.wait_for_selector("#input-0", state="visible", timeout=8000)

                # --- 5) slash_autocomplete OFF -> typing '/' MUST NOT show #slash-0 ---
                page.fill("#input-0", "/")
                page.locator("#input-0").dispatch_event("input")
                page.wait_for_timeout(100)
                assert page.evaluate(
                    """() => {
                        const el = document.getElementById('slash-0');
                        return !el || getComputedStyle(el).display === 'none';
                    }"""
                ), "slash_autocomplete OFF still showed #slash-0!"

                # --- 6) send_on_enter OFF -> Enter inserts newline, Ctrl+Enter sends ---
                page.fill("#input-0", "第一行")
                page.focus("#input-0")
                page.keyboard.press("Enter")
                page.keyboard.type("第二行")
                page.wait_for_timeout(120)
                val_after_enter = page.input_value("#input-0")
                assert "\n" in val_after_enter and "第一行" in val_after_enter and "第二行" in val_after_enter, (
                    f"Expected newline when send_on_enter=false, got {val_after_enter!r}"
                )
                assert page.locator("#msgs-0 .msg-row.user").count() == sent_before

                # Ensure inspector is closed before sending with auto_open_inspector=false
                page.evaluate("() => { window.KWApp.chat.inspectorOpen = false; window.KWApp.chat.render(); }")
                page.fill("#input-0", "请用分步白板推导傅里叶级数的正交性原理")
                page.focus("#input-0")
                page.keyboard.press("Control+Enter")
                page.wait_for_selector("#msgs-0 .msg-row.ai", timeout=15000)
                page.wait_for_function("() => !document.querySelector('[data-stop-run]')", timeout=15000)
                page.wait_for_timeout(250)

                # auto_open_inspector=false -> #chatInspector must remain CLOSED after reply with stepboard/logic!
                assert page.evaluate("() => window.KWApp.chat.inspectorOpen") is False, (
                    "auto_open_inspector=false still auto-opened #chatInspector!"
                )

                # --- 7) Toggle auto_open_inspector ON and send another study question -> MUST auto-open #chatInspector ---
                page.click('#mainNav button[data-view="studio"]')
                page.wait_for_selector("#kwPrefsMore4", state="visible", timeout=8000)
                page.click("#kwPrefsMore4 > summary")
                page.click("label.switch:has(#apAutoOpenInspector)")
                page.wait_for_timeout(150)
                page.click("#btnStudioDeskExitChat")
                page.wait_for_selector("#input-0", state="visible", timeout=8000)

                # Explicitly start with inspector closed, then trigger reply containing stepboard/sources/logic
                page.evaluate("() => { window.KWApp.chat.inspectorOpen = false; window.KWApp.chat.render(); }")
                prev_ai_cnt = page.locator("#msgs-0 .msg-row.ai").count()
                page.fill("#input-0", "请分步推导拉格朗日中值定理并给出可视化图解")
                page.click("[data-send-btn]")
                page.wait_for_function(
                    f"() => document.querySelectorAll('#msgs-0 .msg-row.ai').length > {prev_ai_cnt} && !document.querySelector('[data-stop-run]')",
                    timeout=15000,
                )
                page.wait_for_timeout(250)

                insp_state = page.evaluate(
                    """() => ({
                        inspectorOpen: Boolean(window.KWApp.chat.inspectorOpen),
                        collapsed: Boolean(window.KWApp.chat.inspectorDesktopCollapsed),
                        visible: Boolean(document.getElementById('chatInspector') && getComputedStyle(document.getElementById('chatInspector')).display !== 'none'),
                    })"""
                )
                assert insp_state["inspectorOpen"] is True and insp_state["collapsed"] is False and insp_state["visible"] is True, (
                    f"auto_open_inspector=true did not auto-open inspector: {insp_state}"
                )

                # Wait for save & reload to verify interaction prefs persisted
                page.wait_for_timeout(450)
                page.reload(wait_until="networkidle")
                page.wait_for_selector("#mainNav", timeout=10000)
                page.wait_for_timeout(150)
                persisted = page.evaluate("() => window.KWApp.interactionPrefs")
                assert persisted["send_on_enter"] is False, persisted
                assert persisted["slash_autocomplete"] is False, persisted
                assert persisted["auto_open_inspector"] is True, persisted
                assert persisted["sound_cue"] is True, persisted

                assert errs == [], f"Errors during Slice 3: {errs}"
                ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


# =====================================================================
# Slice 4 (Seam S4): Primary-4 + Adjacent Collapsed-4 & Dev Lab V0-V5
# =====================================================================
def test_slice4_settings_primary4_more4_hierarchy_and_dev_lab_v0_v5_hidden():
    """Seam S4: 双端严格按首屏高频 4 项 + 紧邻折叠 4 项组织；V0–V5 实验对比与底层工程参数全部收进默认折叠的开发者实验室。"""
    from playwright.sync_api import sync_playwright
    from tests.test_css_layer_and_tokens_expand import _launch_chromium, _start_isolated_uvicorn

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
                page = ctx.new_page()
                errs: list[str] = []
                page.on("console", lambda m: errs.append(f"console:{m.text}") if m.type == "error" else None)
                page.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))
                page.on("response", lambda r: errs.append(f"http:{r.status}:{r.url}") if r.status >= 400 else None)

                page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#mainNav", timeout=10000)
                _dismiss_onboarding(page)

                # 1) Desktop Settings: Primary 4 visibly mounted + immediately adjacent collapsed <details> More 4
                page.click('#mainNav button[data-view="studio"]')
                page.wait_for_selector("#kwPrefsPrimary4", state="visible", timeout=8000)

                desk_layout = page.evaluate(
                    """() => {
                        const p4 = document.getElementById('kwPrefsPrimary4');
                        const m4 = document.getElementById('kwPrefsMore4');
                        const p4Rect = p4?.getBoundingClientRect();
                        return {
                            p4Rows: p4 ? p4.querySelectorAll('.kw-set-row').length : 0,
                            m4IsNextSibling: Boolean(p4 && p4.nextElementSibling === m4),
                            m4Tag: m4 ? m4.tagName : '',
                            m4Open: Boolean(m4 && m4.open),
                            m4Rows: m4 ? m4.querySelectorAll('.kw-set-row').length : 0,
                            p4InFirstFold: Boolean(p4Rect && p4Rect.top >= 0 && p4Rect.bottom <= window.innerHeight),
                            hasSystemThemeBtn: Boolean(p4?.querySelector('#apThemeSeg button[data-v="system"]')),
                            hasFontSlider: Boolean(p4?.querySelector('#apFontSizeRange')),
                            hasDensitySeg: Boolean(p4?.querySelector('#apDensitySeg button[data-v="spacious"]')),
                            hasSendToggle: Boolean(p4?.querySelector('#apSendOnEnter')),
                            hasMathInFold: Boolean(m4?.querySelector('#apMathScaleRange')),
                            hasSlashInFold: Boolean(m4?.querySelector('#apSlashAutocomplete')),
                            hasAutoInspInFold: Boolean(m4?.querySelector('#apAutoOpenInspector')),
                            hasSoundInFold: Boolean(m4?.querySelector('#apSoundCue')),
                        };
                    }"""
                )
                assert desk_layout == {
                    "p4Rows": 4,
                    "m4IsNextSibling": True,
                    "m4Tag": "DETAILS",
                    "m4Open": False,
                    "m4Rows": 4,
                    "p4InFirstFold": True,
                    "hasSystemThemeBtn": True,
                    "hasFontSlider": True,
                    "hasDensitySeg": True,
                    "hasSendToggle": True,
                    "hasMathInFold": True,
                    "hasSlashInFold": True,
                    "hasAutoInspInFold": True,
                    "hasSoundInFold": True,
                }, desk_layout

                # 2) Long-term memory (memlab): daily V6 visible; V0-V5 comparison & switcher strictly inside collapsed Developer Lab <details>
                page.click('#studioNavBar [data-st-grp-id="g_data"]')
                page.wait_for_selector('#studioSubTabsHost [data-st-subtab="memlab"]', state="visible", timeout=8000)
                page.click('#studioSubTabsHost [data-st-subtab="memlab"]')
                page.wait_for_selector("#kwMemV6IsoBanner", state="visible", timeout=8000)

                mem_dev_lab = page.evaluate(
                    """() => {
                        const fold = document.getElementById('kwMemDevLabFold');
                        const cmpA = document.getElementById('cmpA');
                        const cmpB = document.getElementById('cmpB');
                        const inspSel = document.getElementById('inspMemSel');
                        const runEval = document.getElementById('btnRun30dEval');
                        const isVisible = (el) => {
                            if (!el) return false;
                            const r = el.getBoundingClientRect();
                            return r.width > 0 && r.height > 0 && getComputedStyle(el).display !== 'none';
                        };
                        return {
                            foldExists: Boolean(fold && fold.tagName === 'DETAILS'),
                            foldOpen: Boolean(fold && fold.open),
                            cmpAInsideFold: Boolean(fold && cmpA && fold.contains(cmpA)),
                            cmpBInsideFold: Boolean(fold && cmpB && fold.contains(cmpB)),
                            inspSelInsideFold: Boolean(fold && inspSel && fold.contains(inspSel)),
                            evalInsideFold: Boolean(fold && runEval && fold.contains(runEval)),
                            cmpAVisibleBeforeExpand: isVisible(cmpA),
                            inspSelVisibleBeforeExpand: isVisible(inspSel),
                            v6InputVisible: isVisible(document.getElementById('manualMemInp')),
                        };
                    }"""
                )
                assert mem_dev_lab == {
                    "foldExists": True,
                    "foldOpen": False,
                    "cmpAInsideFold": True,
                    "cmpBInsideFold": True,
                    "inspSelInsideFold": True,
                    "evalInsideFold": True,
                    "cmpAVisibleBeforeExpand": False,
                    "inspSelVisibleBeforeExpand": False,
                    "v6InputVisible": True,
                }, f"V0-V5 memory lab not tucked inside collapsed Developer Lab: {mem_dev_lab}"

                # Expanding Developer Lab reveals comparison controls cleanly
                page.click("#kwMemDevLabFold > summary")
                page.wait_for_selector("#btnRunCompare", state="visible", timeout=5000)
                assert page.evaluate("() => Boolean(document.getElementById('kwMemDevLabFold')?.open)") is True

                # 3) Context/Harness settings: low-level engineering params tucked inside collapsed Developer Lab <details>
                page.click('#studioNavBar [data-st-grp-id="g_teach"]')
                page.wait_for_selector('#studioSubTabsHost [data-st-subtab="context"]', state="visible", timeout=8000)
                page.click('#studioSubTabsHost [data-st-subtab="context"]')
                page.wait_for_selector("#btnSaveHs", state="visible", timeout=8000)

                ctx_dev_lab = page.evaluate(
                    """() => {
                        const fold = document.getElementById('kwHarnessDevLabFold');
                        const ids = ['hsBudget', 'hsSteps', 'hsFilter', 'hsCompress', 'hsVerify', 'extHops', 'extBranches', 'extTerms', 'hsInterleave'];
                        const insideAll = ids.every((id) => Boolean(fold && document.getElementById(id) && fold.contains(document.getElementById(id))));
                        const budgetRect = document.getElementById('hsBudget')?.getBoundingClientRect();
                        return {
                            foldExists: Boolean(fold && fold.tagName === 'DETAILS'),
                            foldOpen: Boolean(fold && fold.open),
                            insideAll,
                            budgetHiddenWhenClosed: !budgetRect || (budgetRect.width === 0 && budgetRect.height === 0),
                            dailyLimitVisible: Boolean(document.getElementById('hsDailyUsd')?.getBoundingClientRect().height > 0),
                        };
                    }"""
                )
                assert ctx_dev_lab == {
                    "foldExists": True,
                    "foldOpen": False,
                    "insideAll": True,
                    "budgetHiddenWhenClosed": True,
                    "dailyLimitVisible": True,
                }, f"Low-level harness engineering params not collapsed in Developer Lab: {ctx_dev_lab}"

                # 3b) Skills tab: low-level A/B/C mounting protocol card tucked inside collapsed Developer Lab <details>
                page.click('#studioNavBar [data-st-grp-id="g_ext"]')
                page.wait_for_selector('#studioSubTabsHost [data-st-subtab="skills"]', state="visible", timeout=8000)
                page.click('#studioSubTabsHost [data-st-subtab="skills"]')
                page.wait_for_selector("#kwProtocolDevLabFold", state="visible", timeout=8000)
                proto_dev_lab = page.evaluate(
                    """() => {
                        const fold = document.getElementById('kwProtocolDevLabFold');
                        const card = document.getElementById('harnessProtocolCard');
                        const rect = card?.getBoundingClientRect();
                        return {
                            foldExists: Boolean(fold && fold.tagName === 'DETAILS'),
                            foldOpen: Boolean(fold && fold.open),
                            cardInside: Boolean(fold && card && fold.contains(card)),
                            cardHiddenWhenClosed: !rect || (rect.width === 0 && rect.height === 0),
                        };
                    }"""
                )
                assert proto_dev_lab == {
                    "foldExists": True,
                    "foldOpen": False,
                    "cardInside": True,
                    "cardHiddenWhenClosed": True,
                }, f"Skill/Tool A/B/C protocol card not collapsed in Developer Lab: {proto_dev_lab}"

                # 4) Mobile viewport (390x844) Settings home uses ChatGPT-style grouped single-line list + Customize Hero + collapsed Dev Lab in memlab
                page.set_viewport_size({"width": 390, "height": 844})
                page.goto(f"{base_url}/?view=studio&lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#view-studio .st-mob-index-page", state="visible", timeout=8000)
                mob_layout = page.evaluate(
                    """() => {
                        const hero = document.getElementById('btnMobCustomizeHero');
                        const heroRect = hero?.getBoundingClientRect();
                        const groups = document.querySelectorAll('#view-studio [data-st-group]').length;
                        const rows = document.querySelectorAll('#view-studio .kw-cg-row[data-open-st-tab]').length;
                        const searchInp = document.getElementById('mobSettingsSearch');
                        return {
                            heroVisible: Boolean(heroRect && heroRect.width > 0 && heroRect.height > 0 && heroRect.top >= 0 && heroRect.bottom <= window.innerHeight),
                            groups,
                            rows,
                            hasSearch: Boolean(searchInp),
                        };
                    }"""
                )
                assert mob_layout["heroVisible"] is True, mob_layout
                assert mob_layout["groups"] >= 4 and mob_layout["rows"] >= 12, mob_layout
                assert mob_layout["hasSearch"] is True, mob_layout

                # Verify mobile memlab subpage also keeps Developer Lab collapsed by default
                page.click('#view-studio [data-open-st-tab="memlab"]')
                page.wait_for_selector("#kwMemDevLabFold", state="visible", timeout=8000)
                assert page.evaluate("() => Boolean(document.getElementById('kwMemDevLabFold')?.open)") is False

                assert errs == [], f"Errors during Slice 4: {errs}"
                ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


# =====================================================================
# Slice 5 (Seam S5): Mobile Custom Touch-Friendly HSV Color Picker
# =====================================================================
def test_slice5_mobile_custom_hsv_picker_replaces_native_color_input_with_44px_targets():
    """Seam S5: 手机端彻底移除原生 <input type="color">，提供 2D 饱和度-明度方盘 + 色相滑条 + 预览 + 预设色自定义 HSV 调色盘，全部触控热区 >= 44×44px 并跨刷新持久化。"""
    import re
    from pathlib import Path
    from playwright.sync_api import sync_playwright
    from tests.test_css_layer_and_tokens_expand import _launch_chromium, _start_isolated_uvicorn

    wt_root = Path(__file__).resolve().parents[2]
    # 1) Static contract: zero native <input type="color"> across frontend JS & index.html
    color_input_re = re.compile(r'type\s*=\s*["\']color["\']', re.I)
    for p in list((wt_root / "frontend" / "js").rglob("*.js")) + [wt_root / "frontend" / "index.html"]:
        txt = p.read_text(encoding="utf-8")
        assert not color_input_re.search(txt), f"Native <input type='color'> still exists in {p.relative_to(wt_root)}"

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN", has_touch=True)
                page = ctx.new_page()
                errs: list[str] = []
                page.on("console", lambda m: errs.append(f"console:{m.text}") if m.type == "error" else None)
                page.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))
                page.on("response", lambda r: errs.append(f"http:{r.status}:{r.url}") if r.status >= 400 else None)

                page.goto(f"{base_url}/?view=studio&lang=zh-CN", wait_until="networkidle")
                _dismiss_onboarding(page)
                page.wait_for_selector('#view-studio [data-open-st-tab="set_theme"]', state="visible", timeout=10000)
                page.click('#view-studio [data-open-st-tab="set_theme"]')
                page.wait_for_selector("#apPaletteGrid", state="visible", timeout=10000)

                # Zero <input type="color"> in live mobile DOM
                assert page.locator('input[type="color"]').count() == 0

                # Trigger button itself must be >= 44x44px on mobile
                trig_box = page.locator("#apCustomColorBtn").bounding_box()
                assert trig_box is not None and trig_box["width"] >= 44.0 and trig_box["height"] >= 44.0, (
                    f"Mobile custom color trigger too small: {trig_box}"
                )

                # Open custom HSV picker modal
                page.click("#apCustomColorBtn")
                page.wait_for_selector('.kw-cp-wrap[data-hsv-picker="1"]', state="visible", timeout=6000)
                assert page.locator('input[type="color"]').count() == 0

                # Exact hex fidelity on initial open (#9A521E must not drift via integer HSV rounding) and preset click
                assert page.input_value("#kwCpHexInp") == "#9A521E"
                assert page.locator('#kwCpQuickGrid .kw-cp-quick-dot[data-cp-hex="#9A521E"].on').count() == 1
                page.click('#kwCpQuickGrid .kw-cp-quick-dot[data-cp-hex="#1F6E54"]')
                assert page.input_value("#kwCpHexInp") == "#1F6E54"
                assert page.locator('#kwCpQuickGrid .kw-cp-quick-dot[data-cp-hex="#1F6E54"].on').count() == 1

                # Verify 2D SV pad, Hue slider, preset swatches, and action buttons ALL meet >= 44x44px touch targets
                geom = page.evaluate(
                    """() => {
                        const rect = (sel) => {
                            const el = document.querySelector(sel);
                            if (!el) return null;
                            const r = el.getBoundingClientRect();
                            return { w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10 };
                        };
                        const dots = Array.from(document.querySelectorAll('#kwCpQuickGrid .kw-cp-quick-dot')).map((el) => {
                            const r = el.getBoundingClientRect();
                            return { w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10 };
                        });
                        return {
                            svPad: rect('#kwCpSvPad'),
                            hueSlider: rect('#kwCpHue'),
                            confirmBtn: rect('#kwCpConfirmBtn'),
                            cancelBtn: rect('#kwCpCancelBtn'),
                            dotsCount: dots.length,
                            minDotW: dots.length ? Math.min(...dots.map((d) => d.w)) : 0,
                            minDotH: dots.length ? Math.min(...dots.map((d) => d.h)) : 0,
                            overflowX: document.documentElement.scrollWidth - window.innerWidth,
                        };
                    }"""
                )
                assert geom["svPad"] and geom["svPad"]["w"] >= 200 and geom["svPad"]["h"] >= 120, geom
                assert geom["hueSlider"] and geom["hueSlider"]["w"] >= 200 and geom["hueSlider"]["h"] >= 44, geom
                assert geom["confirmBtn"] and geom["confirmBtn"]["w"] >= 44 and geom["confirmBtn"]["h"] >= 44, geom
                assert geom["cancelBtn"] and geom["cancelBtn"]["w"] >= 44 and geom["cancelBtn"]["h"] >= 44, geom
                assert geom["dotsCount"] >= 8 and geom["minDotW"] >= 44 and geom["minDotH"] >= 44, geom
                assert geom["overflowX"] <= 1, f"Horizontal overflow on mobile HSV modal: {geom}"

                # Interact: adjust Hue to 192 deg, tap 2D SV pad, verify live --accent & hex preview
                page.locator("#kwCpHue").fill("192")
                page.locator("#kwCpHue").dispatch_event("input")
                sv_box = page.locator("#kwCpSvPad").bounding_box()
                assert sv_box is not None
                page.mouse.move(sv_box["x"] + sv_box["width"] * 0.72, sv_box["y"] + sv_box["height"] * 0.36)
                page.mouse.down()
                page.mouse.move(sv_box["x"] + sv_box["width"] * 0.78, sv_box["y"] + sv_box["height"] * 0.42)
                page.mouse.up()
                page.wait_for_timeout(120)

                live_pick = page.evaluate(
                    """() => ({
                        hex: document.getElementById('kwCpHexInp')?.value || '',
                        liveAccent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(),
                    })"""
                )
                assert re.match(r"^#[0-9A-F]{6}$", live_pick["hex"]), live_pick
                assert live_pick["hex"] != "#9A521E", f"HSV drag did not change color: {live_pick}"
                assert live_pick["liveAccent"].upper() == live_pick["hex"].upper(), (
                    f"HSV picker did not preview --accent live: {live_pick}"
                )

                # Confirm and verify persistence across reload + /api/system/preferences
                chosen_hex = live_pick["hex"]
                page.click("#kwCpConfirmBtn")
                page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)
                page.wait_for_timeout(450)

                srv_prefs = page.evaluate("() => fetch('/api/system/preferences').then((r) => r.json())")
                assert srv_prefs["appearance"]["palette"] == "custom", srv_prefs["appearance"]
                assert srv_prefs["appearance"]["custom_accent"].upper() == chosen_hex.upper(), srv_prefs["appearance"]

                page.reload(wait_until="networkidle")
                page.wait_for_selector('#view-studio [data-open-st-tab="set_theme"]', state="visible", timeout=10000)
                page.click('#view-studio [data-open-st-tab="set_theme"]')
                page.wait_for_selector("#apPaletteGrid", state="visible", timeout=10000)
                reloaded = page.evaluate(
                    """() => ({
                        palette: document.documentElement.dataset.palette || '',
                        accent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(),
                        overflowX: document.documentElement.scrollWidth - window.innerWidth,
                    })"""
                )
                assert reloaded["palette"] == "custom", reloaded
                assert reloaded["accent"].upper() == chosen_hex.upper(), reloaded
                assert reloaded["overflowX"] <= 1, reloaded

                assert errs == [], f"Errors during Slice 5: {errs}"
                ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


# =====================================================================
# Slice 6 (Seam S6): Mobile First-Launch Static Background (motion=0)
#                    + Explicit Opt-In Persistence
# =====================================================================
def test_slice6_mobile_first_launch_static_motion_zero_and_explicit_opt_in():
    """Seam S6: 手机首次启动背景着色器默认静止低耗（motion=0，零常驻 rAF 循环）；用户手动开启流动后跨刷新持久保留，桌面端默认 motion=2 不受影响。"""
    from playwright.sync_api import sync_playwright
    from tests.test_css_layer_and_tokens_expand import _launch_chromium, _start_isolated_uvicorn

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                # 1) Clean blank mobile first launch (390x844, fresh DB, empty localStorage)
                ctx_mob = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN", has_touch=True)
                p_mob = ctx_mob.new_page()
                errs: list[str] = []
                p_mob.on("console", lambda m: errs.append(f"console:{m.text}") if m.type == "error" else None)
                p_mob.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))
                p_mob.on("response", lambda r: errs.append(f"http:{r.status}:{r.url}") if r.status >= 400 else None)

                p_mob.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                p_mob.wait_for_selector("#shell", timeout=10000)
                p_mob.wait_for_timeout(500)
                _dismiss_onboarding(p_mob)

                init_mob = p_mob.evaluate(
                    """() => ({
                        dataMotion: document.documentElement.dataset.motion || '',
                        shader: window.KWApp?.shader?.getDebugState?.() || null,
                    })"""
                )
                assert init_mob["dataMotion"] == "0", f"Mobile first launch not motion=0: {init_mob}"
                assert init_mob["shader"] is not None, init_mob
                assert init_mob["shader"]["mobile"] is True, init_mob
                assert init_mob["shader"]["configuredMotion"] == 0, init_mob
                assert init_mob["shader"]["effectiveMotion"] == 0, init_mob
                assert init_mob["shader"]["loopRunning"] is False, (
                    f"Mobile first launch unexpectedly started continuous rAF GPU loop: {init_mob}"
                )

                # 2) Open mobile Settings -> Background & Motion subpage -> verify '静止' (data-v="0") is active with zero continuous rAF GPU loop
                p_mob.goto(f"{base_url}/?view=studio&lang=zh-CN", wait_until="networkidle")
                p_mob.wait_for_selector('#view-studio [data-open-st-tab="set_bg"]', state="visible", timeout=10000)
                p_mob.click('#view-studio [data-open-st-tab="set_bg"]')
                p_mob.wait_for_selector("#apMotionSeg", state="visible", timeout=10000)
                assert p_mob.locator('#apMotionSeg button[data-v="0"].on').count() == 1
                p_mob.wait_for_timeout(180)
                prev_snap1 = p_mob.evaluate(
                    """() => ({
                        shaderLoop: Boolean(window.KWApp?.shader?.getDebugState?.()?.loopRunning),
                        effMotion: window.KWApp?.shader?.getDebugState?.()?.effectiveMotion ?? -1,
                    })"""
                )
                p_mob.wait_for_timeout(320)
                prev_snap2 = p_mob.evaluate(
                    """() => ({
                        shaderLoop: Boolean(window.KWApp?.shader?.getDebugState?.()?.loopRunning),
                        effMotion: window.KWApp?.shader?.getDebugState?.()?.effectiveMotion ?? -1,
                    })"""
                )
                assert prev_snap1["shaderLoop"] is False and prev_snap2["shaderLoop"] is False, (prev_snap1, prev_snap2)
                assert prev_snap1["effMotion"] == 0 and prev_snap2["effMotion"] == 0, (prev_snap1, prev_snap2)

                p_mob.click('#apMotionSeg button[data-v="1"]')
                p_mob.wait_for_timeout(450)
                opted_in = p_mob.evaluate(
                    """() => ({
                        dataMotion: document.documentElement.dataset.motion || '',
                        shader: window.KWApp?.shader?.getDebugState?.() || null,
                    })"""
                )
                assert opted_in["dataMotion"] == "1", opted_in
                assert opted_in["shader"]["effectiveMotion"] == 1, opted_in

                srv_after_optin = p_mob.evaluate("() => fetch('/api/system/preferences').then((r) => r.json())")
                assert srv_after_optin["appearance"]["mobile_motion"] == 1, srv_after_optin["appearance"]

                # 3) Reload mobile -> explicit opt-in persists!
                p_mob.reload(wait_until="networkidle")
                p_mob.wait_for_selector('#view-studio [data-open-st-tab="set_bg"]', state="visible", timeout=10000)
                p_mob.click('#view-studio [data-open-st-tab="set_bg"]')
                p_mob.wait_for_selector("#apMotionSeg", state="visible", timeout=10000)
                p_mob.wait_for_timeout(300)
                after_reload_optin = p_mob.evaluate(
                    """() => ({
                        dataMotion: document.documentElement.dataset.motion || '',
                        shader: window.KWApp?.shader?.getDebugState?.() || null,
                        btn1On: Boolean(document.querySelector('#apMotionSeg button[data-v="1"].on')),
                    })"""
                )
                assert after_reload_optin["dataMotion"] == "1", after_reload_optin
                assert after_reload_optin["shader"]["effectiveMotion"] == 1, after_reload_optin
                assert after_reload_optin["btn1On"] is True, after_reload_optin

                # 4) Switch back to '静止' (0) -> returns to static low-power mode and persists
                p_mob.click('#apMotionSeg button[data-v="0"]')
                p_mob.wait_for_timeout(450)
                p_mob.reload(wait_until="networkidle")
                p_mob.wait_for_selector('#view-studio [data-open-st-tab="set_bg"]', state="visible", timeout=10000)
                p_mob.click('#view-studio [data-open-st-tab="set_bg"]')
                p_mob.wait_for_selector("#apMotionSeg", state="visible", timeout=10000)
                p_mob.wait_for_timeout(200)
                after_back_static = p_mob.evaluate(
                    """() => ({
                        dataMotion: document.documentElement.dataset.motion || '',
                        shader: window.KWApp?.shader?.getDebugState?.() || null,
                    })"""
                )
                assert after_back_static["dataMotion"] == "0", after_back_static
                assert after_back_static["shader"]["effectiveMotion"] == 0, after_back_static
                assert after_back_static["shader"]["loopRunning"] is False, after_back_static
                assert errs == [], f"Errors during Slice 6 mobile: {errs}"
                ctx_mob.close()

                # 5) Clean desktop context (1440x900) keeps default desktop motion=2 unaffected by mobile_motion=0
                ctx_desk = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
                p_desk = ctx_desk.new_page()
                p_desk.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                p_desk.wait_for_selector("#mainNav", timeout=10000)
                p_desk.wait_for_timeout(400)
                desk_mo = p_desk.evaluate(
                    """() => ({
                        dataMotion: document.documentElement.dataset.motion || '',
                        shader: window.KWApp?.shader?.getDebugState?.() || null,
                    })"""
                )
                assert desk_mo["dataMotion"] == "2", f"Desktop default motion was affected by mobile static setting: {desk_mo}"
                assert desk_mo["shader"]["effectiveMotion"] == 2, desk_mo
                ctx_desk.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)

