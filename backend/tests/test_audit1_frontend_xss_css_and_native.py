"""Audit Pass 1 Wave A3: Frontend XSS, Fail-Closed Secrets, Async Races, CSS/A11y, i18n, and Android/Windows Native Hardening TDD Suite."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.test_css_layer_and_tokens_expand import (
    _launch_chromium,
    _start_isolated_uvicorn,
)

WT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = WT_ROOT / "frontend"
JS_DIR = FRONTEND_DIR / "js"
CSS_DIR = FRONTEND_DIR / "css"


@pytest.fixture(scope="module")
def live_browser():
    """Shared isolated uvicorn server + headless Chromium browser for frontend behavioral seams."""
    from playwright.sync_api import sync_playwright

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                yield browser, base_url
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_slice1_markdown_xss_slot_nonce_precheck_and_vault_img(live_browser):
    """Seam F1: markdown.js prevents attribute breakout, smuggled slot replay, script breakout in precheck seed, and inline onerror on vault images."""
    browser, base_url = live_browser
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="zh-CN")
    page = ctx.new_page()
    try:
        page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
        page.wait_for_selector("#mainNav", state="attached", timeout=10000)

        res = page.evaluate(
            """async () => {
                window.__xssTriggered = 0;
                const md = await import('/assets/js/markdown.js?v=84');

                // 1) Attribute breakout via wikilink inside title attribute + event-handler breakout + smuggled @@KWSLOT0X@@
                //    + RCDATA <textarea> mXSS + post-DOMPurify javascript: URL smuggling via inline code/math slots
                const payload1 = [
                    '<a title="[[x]]<img src=x onerror=window.__xssTriggered++>">hi</a>',
                    '<a title="[[x]] onmouseover=window.__xssTriggered++ data-x=">hover</a>',
                    '<textarea>[[</textarea><img src=x onerror=window.__xssTriggered++>|hi]]</textarea>',
                    '[click](java`x`script:window.__xssTriggered++)',
                    '<a href="java$x$script:window.__xssTriggered++">smuggle</a>',
                    '@@KWSLOT0X@@',
                    'Real [[TargetNote|Alias]] and $a^2+b^2$',
                ].join('\\n\\n');
                const html1 = md.renderMarkdown(payload1);
                const host1 = document.createElement('div');
                host1.innerHTML = html1;
                document.body.appendChild(host1);
                await new Promise((r) => setTimeout(r, 80));

                const imgs1 = host1.querySelectorAll('img').length;
                const onerr1 = host1.querySelectorAll('[onerror],[onmouseover]').length;
                const jsHref1 = Array.from(host1.querySelectorAll('a[href]')).filter((a) =>
                    /^\\s*(?:javascript|vbscript|data):/i.test(a.getAttribute('href') || '')
                ).length;
                const realWl = host1.querySelector('.wikilink[data-note-target="TargetNote"]');
                const katexEl = host1.querySelector('.katex');
                const smuggledLiteralKept = host1.textContent.includes('@@KWSLOT0X@@');

                // 2) Code precheck seed breakout with </script ><img onerror=...>
                const maliciousCode = 'print(1)\\n</script ><img src=x onerror=window.__xssTriggered++>';
                const html2 = md.buildCodePrecheckHTML({ uid: 't1', lang: 'python', starterCode: maliciousCode });
                const host2 = document.createElement('div');
                host2.innerHTML = html2;
                document.body.appendChild(host2);
                await new Promise((r) => setTimeout(r, 80));

                const hasScriptTag = host2.querySelectorAll('script').length;
                const tplSeed = host2.querySelector('template[data-precheck-seed]');
                const seedText = tplSeed && tplSeed.content ? tplSeed.content.textContent : '';
                const imgs2 = host2.querySelectorAll('img').length;

                // 3) Obsidian vault image embed must have zero inline onerror, and delegated capture error listener hides broken img + reveals caption
                const html3 = md.renderMarkdown('![[definitely_missing_audit1_img.png|Diagram]]');
                const hasInlineOnerror = /\\bonerror\\s*=/i.test(html3);
                const host3 = document.createElement('div');
                host3.innerHTML = html3;
                document.body.appendChild(host3);
                md.hydrateInteractiveBlocks(host3, {});
                const img3 = host3.querySelector('.kw-obsidian-embed img');
                const cap3 = host3.querySelector('.kw-obsidian-embed figcaption');
                if (img3) {
                    img3.dispatchEvent(new Event('error', { bubbles: false }));
                }
                const img3Hidden = img3 ? img3.style.display === 'none' : false;
                const cap3Shown = cap3 ? cap3.style.display === 'inline-block' : false;

                host1.remove();
                host2.remove();
                host3.remove();

                return {
                    xssTriggered: window.__xssTriggered,
                    imgs1,
                    onerr1,
                    jsHref1,
                    realWlText: realWl ? realWl.textContent : '',
                    hasKatex: Boolean(katexEl),
                    smuggledLiteralKept,
                    hasScriptTag,
                    hasTplSeed: Boolean(tplSeed),
                    seedText,
                    imgs2,
                    hasInlineOnerror,
                    img3Hidden,
                    cap3Shown,
                };
            }"""
        )

        assert res["xssTriggered"] == 0, f"XSS executed! {res}"
        assert res["imgs1"] == 0 and res["onerr1"] == 0, f"Attribute/RCDATA breakout injected img/event handler: {res}"
        assert res["jsHref1"] == 0, f"Post-DOMPurify javascript: URL smuggling bypassed sanitizer: {res}"
        assert res["realWlText"] == "Alias", f"Real wikilink broken: {res}"
        assert res["hasKatex"], f"KaTeX rendering broken: {res}"
        assert res["smuggledLiteralKept"], f"Smuggled @@KWSLOT0X@@ was erroneously expanded as a slot: {res}"
        assert res["hasScriptTag"] == 0, f"buildCodePrecheckHTML still emits <script> tag: {res}"
        assert res["hasTplSeed"], f"buildCodePrecheckHTML must emit <template data-precheck-seed>: {res}"
        assert "</script ><img src=x onerror=window.__xssTriggered++>" in res["seedText"], f"Seed content mangled: {res}"
        assert res["imgs2"] == 0, f"Precheck seed broke out and injected <img>: {res}"
        assert not res["hasInlineOnerror"], f"Vault image still contains inline onerror attribute: {res}"
        assert res["img3Hidden"] and res["cap3Shown"], f"Delegated vault image error fallback did not run: {res}"
    finally:
        ctx.close()


def test_slice2_media_view_treewalker_linkify_and_safe_iframe_url(live_browser):
    """Seam F2: media_view.js linkifies timestamps strictly in DOM Text nodes (zero attribute breakout) and rejects same-origin/loopback URLs for split-screen iframe."""
    browser, base_url = live_browser
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="zh-CN")
    page = ctx.new_page()
    try:
        page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
        page.wait_for_selector("#mainNav", state="attached", timeout=10000)

        res = page.evaluate(
            """async () => {
                window.__mediaXss = 0;
                const mv = await import('/assets/js/media_view.js?v=84');
                const fakeApp = { currentView: 'media', openNoteByTitle: () => {}, switchView: () => {} };
                const ctrl = new mv.MediaController(fakeApp);

                // 1) _isSafeHttpUrl must reject same-origin, localhost, 127.0.0.1, [::1], javascript:, data:, and allow external https://
                const urlChecks = {
                    sameOrigin: ctrl._isSafeHttpUrl(window.location.origin + '/?x=1'),
                    loopbackIp: ctrl._isSafeHttpUrl('http://127.0.0.1:8765/api/health'),
                    localhost: ctrl._isSafeHttpUrl('http://localhost:8000/page'),
                    ipv6Loopback: ctrl._isSafeHttpUrl('http://[::1]:8765/'),
                    jsScheme: ctrl._isSafeHttpUrl('javascript:alert(1)'),
                    dataScheme: ctrl._isSafeHttpUrl('data:text/html,<script>alert(1)</script>'),
                    externalHttps: ctrl._isSafeHttpUrl('https://ocw.mit.edu/courses/18-06/'),
                };

                // 2) Render notes with attribute-breakout payload + valid [01:23] + skipped <code>/[02:34]</code> and <a>[03:45]</a>
                const tmpRoot = document.createElement('div');
                document.body.appendChild(tmpRoot);
                ctrl.root = tmpRoot;
                ctrl.panelTab = 'notes';
                ctrl.activeLesson = {
                    id: 'l-xss',
                    title: 'Test Lesson',
                    notes_markdown: '<a title="a > [01:23]<img src=x onerror=window.__mediaXss++>">x</a>\\n\\nJump at [01:23] and skip `[02:34]` and [link [03:45]](https://example.com)',
                    transcript: [],
                    chapters: [],
                    slides: [],
                };
                ctrl.render();
                await new Promise((r) => setTimeout(r, 80));

                const notesEl = tmpRoot.querySelector('#mediaNotesRender');
                const imgs = notesEl ? notesEl.querySelectorAll('img').length : -1;
                const onerr = notesEl ? notesEl.querySelectorAll('[onerror]').length : -1;
                const chips = notesEl ? Array.from(notesEl.querySelectorAll('button.media-ts-chip')).map((b) => ({
                    sec: b.dataset.jumpSec,
                    txt: b.textContent,
                })) : [];
                const codeChips = notesEl ? notesEl.querySelectorAll('code button.media-ts-chip').length : -1;
                const linkChips = notesEl ? notesEl.querySelectorAll('a button.media-ts-chip').length : -1;
                const stillHasRegexFn = typeof mv.linkifyTimestampsInDOM === 'function';

                tmpRoot.remove();
                return {
                    xss: window.__mediaXss,
                    urlChecks,
                    imgs,
                    onerr,
                    chips,
                    codeChips,
                    linkChips,
                    stillHasRegexFn,
                };
            }"""
        )

        assert res["xss"] == 0, f"Media timestamp linkifier triggered XSS: {res}"
        assert res["imgs"] == 0 and res["onerr"] == 0, f"Attribute breakout injected img/onerror: {res}"
        assert res["urlChecks"]["sameOrigin"] is False, f"Same-origin URL must be rejected: {res['urlChecks']}"
        assert res["urlChecks"]["loopbackIp"] is False, f"127.0.0.1 URL must be rejected: {res['urlChecks']}"
        assert res["urlChecks"]["localhost"] is False, f"localhost URL must be rejected: {res['urlChecks']}"
        assert res["urlChecks"]["ipv6Loopback"] is False, f"[::1] URL must be rejected: {res['urlChecks']}"
        assert res["urlChecks"]["jsScheme"] is False
        assert res["urlChecks"]["dataScheme"] is False
        assert res["urlChecks"]["externalHttps"] is True, f"Valid external https URL rejected: {res['urlChecks']}"
        assert res["chips"] == [{"sec": "83", "txt": "01:23"}], f"Expected exact single [01:23] chip, got {res['chips']}"
        assert res["codeChips"] == 0 and res["linkChips"] == 0, f"Timestamps inside <code>/<a> must not be linkified: {res}"
    finally:
        ctx.close()


def test_slice3_ui_esc_safe_url_qsattr_store_sinks_and_code_ide_guard(live_browser):
    """Seam F3: ui.js exports esc (including single-quote), safeHttpUrl, qsAttr; store_view gates all 5 href sinks; attribute escapes and code_ide ev.source+one-shot guard hold."""
    browser, base_url = live_browser
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="zh-CN")
    page = ctx.new_page()
    try:
        page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
        page.wait_for_selector("#mainNav", state="attached", timeout=10000)

        res = page.evaluate(
            r"""async () => {
                const ui = await import('/assets/js/ui.js?v=84');
                const sv = await import('/assets/js/store_view.js?v=84');

                const escSingle = ui.esc("a'b\"c<d>&e");
                const hasSafeHttpUrl = typeof ui.safeHttpUrl === 'function';
                const hasQsAttr = typeof ui.qsAttr === 'function';

                let urlResults = null;
                if (hasSafeHttpUrl) {
                    urlResults = {
                        js: ui.safeHttpUrl('javascript:alert(1)'),
                        jsUpper: ui.safeHttpUrl('  JaVaScRiPt:alert(1)'),
                        data: ui.safeHttpUrl('data:text/html,<h1>x</h1>'),
                        vb: ui.safeHttpUrl('vbscript:msgbox(1)'),
                        rel: ui.safeHttpUrl('/local/path'),
                        http: ui.safeHttpUrl('http://example.com/a?b=1'),
                        https: ui.safeHttpUrl('https://mit.edu/doc'),
                    };
                }

                let qsCount = -1;
                if (hasQsAttr) {
                    const box = document.createElement('div');
                    const el = document.createElement('span');
                    const trickyId = 'sid"with]brackets\\and\'quote';
                    el.setAttribute('data-pane-sid', trickyId);
                    box.appendChild(el);
                    qsCount = ui.qsAttr(box, 'data-pane-sid', trickyId).length;
                }

                // Test store_view card + mini row rendering with malicious javascript: source_url
                const fakeStore = Object.create(sv.StoreController.prototype);
                fakeStore.busyPackIds = new Set();
                fakeStore._miniExpandedId = '';
                const evilItem = {
                    id: 'evil-link',
                    title: 'Evil Pack',
                    kind: 'link-only',
                    delivery: 'link-only',
                    origin: 'link-only',
                    source_url: 'javascript:alert(1)',
                    license: 'MIT',
                    stages: [],
                    subjects: [],
                    tags: [],
                };
                const cardHtml = fakeStore._renderCardHTML(evilItem);
                const miniHtml = fakeStore._renderMiniRowHTML(evilItem, 0, false);

                return {
                    escSingle,
                    hasSafeHttpUrl,
                    hasQsAttr,
                    urlResults,
                    qsCount,
                    cardHasJsHref: /href\s*=\s*["']\s*javascript:/i.test(cardHtml),
                    miniHasJsHref: /href\s*=\s*["']\s*javascript:/i.test(miniHtml),
                };
            }"""
        )

        assert "&#39;" in res["escSingle"], f"esc() must escape single quotes to &#39;: {res['escSingle']}"
        assert res["hasSafeHttpUrl"], "ui.js must export safeHttpUrl()"
        assert res["hasQsAttr"], "ui.js must export qsAttr()"
        assert res["urlResults"]["js"] == ""
        assert res["urlResults"]["jsUpper"] == ""
        assert res["urlResults"]["data"] == ""
        assert res["urlResults"]["vb"] == ""
        assert res["urlResults"]["rel"] == ""
        assert res["urlResults"]["http"].startswith("http://example.com/")
        assert res["urlResults"]["https"].startswith("https://mit.edu/")
        assert res["qsCount"] == 1, f"qsAttr failed on special characters: {res['qsCount']}"
        assert not res["cardHasJsHref"], "store_view card rendered unsafe javascript: href"
        assert not res["miniHasJsHref"], "store_view mini row rendered unsafe javascript: href"

        # Static contract assertions for remaining attribute sinks & code_ide sandbox message guard
        store_src = (JS_DIR / "store_view.js").read_text(encoding="utf-8")
        assert 'href="${esc(detail.license_url)}"' not in store_src
        assert 'href="${esc(detail.source_url)}"' not in store_src
        assert 'href="${esc(detail.source_url || \'#\')}"' not in store_src

        harness_src = (JS_DIR / "studio_harness_panel.js").read_text(encoding="utf-8")
        assert '<option value="${s.id}">' not in harness_src

        insp_src = (JS_DIR / "chat_inspector_panel.js").read_text(encoding="utf-8")
        assert 'data-insp-sub="${sub.id}"' not in insp_src

        spiro_src = (JS_DIR / "spiro_floating.js").read_text(encoding="utf-8")
        assert 'data-dial-id="${a.id}"' not in spiro_src
        assert 'title="${a.label}"' not in spiro_src

        chat_src = (JS_DIR / "chat_view.js").read_text(encoding="utf-8")
        for raw_attr in (
            'data-files-for="${s.id}"',
            'data-sid="${s.id}"',
            'data-tab-sid="${tid}"',
            'data-close-tab="${tid}"',
            'data-pane-sid="${sid}"',
            'data-send-btn="${sid}"',
            'data-ctx-ring="${sid}"',
            'querySelectorAll(`[data-pane-sid="${oldId}"]`)',
        ):
            assert raw_attr not in chat_src, f"Unescaped attribute/selector in chat_view.js: {raw_attr}"

        ide_src = (JS_DIR / "code_ide.js").read_text(encoding="utf-8")
        assert "ev.source !== window.parent" in ide_src, "code_ide sandbox must verify ev.source === window.parent"
        assert "started" in ide_src and "if (started)" in ide_src, "code_ide sandbox must enforce one-shot started guard"
    finally:
        ctx.close()


def test_slice4_mobile_direct_llm_fail_closed_secret_storage(live_browser):
    """Seam F4: On native mobile shell, saveModelSecretKey & nativeSecretSet fail closed (return false, zero localStorage fallback) when KnowWeaveNative.setSecret fails or throws."""
    browser, base_url = live_browser
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN")
    page = ctx.new_page()
    try:
        page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
        page.wait_for_selector("#mainNav", state="attached", timeout=10000)

        res = page.evaluate(
            """async () => {
                localStorage.clear();
                window.Capacitor = { isNativePlatform: () => true };
                const llm = await import('/assets/js/mobile_direct_llm.js?v=84');
                const fakeSecret = 'kw-test-device-secret-value-999';

                // Case 1: KnowWeaveNative.setSecret returns false
                window.KnowWeaveNative = { setSecret: () => false, getSecret: () => '' };
                const rModelFalse = llm.saveModelSecretKey('m_false', fakeSecret);
                const lsModelFalse = localStorage.getItem('kw_direct_key:m_false');
                const rNatFalse = llm.nativeSecretSet('s_false', fakeSecret);
                const lsNatFalse = localStorage.getItem('kw_sec_fb_s_false');

                // Case 2: KnowWeaveNative.setSecret throws
                window.KnowWeaveNative = {
                    setSecret: () => { throw new Error('KeyStore unavailable'); },
                    getSecret: () => '',
                };
                const rModelThrow = llm.saveModelSecretKey('m_throw', fakeSecret);
                const lsModelThrow = localStorage.getItem('kw_direct_key:m_throw');
                const rNatThrow = llm.nativeSecretSet('s_throw', fakeSecret);
                const lsNatThrow = localStorage.getItem('kw_sec_fb_s_throw');

                // Case 3: KnowWeaveNative.setSecret succeeds -> returns true and never stores plaintext/b64
                const store = {};
                window.KnowWeaveNative = {
                    setSecret: (k, v) => { store[k] = v; return true; },
                    getSecret: (k) => store[k] || '',
                };
                const rModelOk = llm.saveModelSecretKey('m_ok', fakeSecret);
                const lsModelOk = localStorage.getItem('kw_direct_key:m_ok');
                const rNatOk = llm.nativeSecretSet('s_ok', fakeSecret);
                const lsNatOk = localStorage.getItem('kw_sec_fb_s_ok');

                delete window.Capacitor;
                delete window.KnowWeaveNative;

                return {
                    rModelFalse,
                    lsModelFalse,
                    rNatFalse,
                    lsNatFalse,
                    rModelThrow,
                    lsModelThrow,
                    rNatThrow,
                    lsNatThrow,
                    rModelOk,
                    lsModelOk,
                    rNatOk,
                    lsNatOk,
                };
            }"""
        )

        assert res["rModelFalse"] is False, f"saveModelSecretKey must return false on native failure: {res}"
        assert res["lsModelFalse"] is None, f"saveModelSecretKey leaked to localStorage on false: {res}"
        assert res["rNatFalse"] is False, f"nativeSecretSet must return false on native failure: {res}"
        assert res["lsNatFalse"] is None, f"nativeSecretSet leaked to localStorage on false: {res}"
        assert res["rModelThrow"] is False, f"saveModelSecretKey must return false on native throw: {res}"
        assert res["lsModelThrow"] is None, f"saveModelSecretKey leaked to localStorage on throw: {res}"
        assert res["rNatThrow"] is False, f"nativeSecretSet must return false on native throw: {res}"
        assert res["lsNatThrow"] is None, f"nativeSecretSet leaked to localStorage on throw: {res}"
        assert res["rModelOk"] is True and res["lsModelOk"] == "__keystore__"
        assert res["rNatOk"] is True and res["lsNatOk"] is None
    finally:
        ctx.close()


def test_slice5_async_races_cmd_palette_and_dead_bindings(live_browser):
    """Seam F5: Monotonic sequence guards prevent out-of-order overwrites in notes/studio/learn/media/project_panel; Command Palette supports ArrowDown/Up/Enter; dead /api/daily and orphan bindings pruned."""
    browser, base_url = live_browser
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="zh-CN")
    page = ctx.new_page()
    try:
        page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
        page.wait_for_selector("#mainNav", state="attached", timeout=10000)

        # 1) Behavioral test of out-of-order races in NotesController, StudioController, LearnController, MediaController
        race_res = page.evaluate(
            """async () => {
                const { api } = await import('/assets/js/api.js?v=84');
                const { NotesController } = await import('/assets/js/notes_view.js?v=84');
                const { StudioController } = await import('/assets/js/studio_view.js?v=84');
                const { LearnController } = await import('/assets/js/learn_view.js?v=84');
                const { MediaController } = await import('/assets/js/media_view.js?v=84');

                const origGet = api.get.bind(api);
                let resolveSlowNote, resolveSlowSet, resolveSlowMedia;
                const slowNoteP = new Promise((r) => { resolveSlowNote = r; });
                const slowSetP = new Promise((r) => { resolveSlowSet = r; });
                const slowMediaP = new Promise((r) => { resolveSlowMedia = r; });

                api.get = async (url) => {
                    if (url.includes('/api/notes/read?path=slow.md')) return slowNoteP;
                    if (url.includes('/api/notes/read?path=fast.md')) return { path: 'fast.md', title: 'Fast', content: '# Fast' };
                    if (url.includes('/api/notes/backlinks')) return { backlinks: [], unlinked: [], outlinks: [] };
                    if (url.includes('/api/graph/for-note')) return { nodes: [], links: [] };
                    if (url.includes('/api/learn/sets/set-slow')) return slowSetP;
                    if (url.includes('/api/learn/sets/set-fast')) return { id: 'set-fast', name: 'Fast Set', questions: [] };
                    if (url.includes('/api/media/capabilities')) return { split_screen_companion: true };
                    if (url.includes('/api/media/lessons')) return slowMediaP;
                    return origGet(url);
                };

                try {
                    // A. NotesController.loadNote race
                    const nc = new NotesController({ switchView: () => {} });
                    nc.render = () => {};
                    const pNoteSlow = nc.loadNote('slow.md');
                    const pNoteFast = nc.loadNote('fast.md');
                    await pNoteFast;
                    resolveSlowNote({ path: 'slow.md', title: 'Slow', content: '# Slow' });
                    await pNoteSlow;
                    const notesWinner = nc.currentPath;

                    // B. StudioController.loadTab race
                    const scRoot = document.createElement('div');
                    scRoot.innerHTML = '<div id="studioContent"></div>';
                    document.body.appendChild(scRoot);
                    const sc = Object.create(StudioController.prototype);
                    sc.root = scRoot;
                    sc._isMobileTarget = () => false;
                    sc._getSectionLabel = (s) => s?.label || '';
                    let resolveSlowTab;
                    sc.renderPrefs = async (box) => {
                        await new Promise((r) => { resolveSlowTab = r; });
                        box.innerHTML = '<div data-tab-winner="prefs">SLOW</div>';
                    };
                    sc.renderHabits = async (box) => {
                        box.innerHTML = '<div data-tab-winner="habits">FAST</div>';
                    };
                    const pTabSlow = sc.loadTab('prefs');
                    const pTabFast = sc.loadTab('habits');
                    await pTabFast;
                    resolveSlowTab();
                    await pTabSlow;
                    const studioWinner = scRoot.querySelector('[data-tab-winner]')?.dataset.tabWinner || '';
                    scRoot.remove();

                    // C. LearnController.loadSetQuestions race
                    const lcRoot = document.createElement('div');
                    lcRoot.innerHTML = '<div id="questionArena"></div>';
                    document.body.appendChild(lcRoot);
                    const lc = Object.create(LearnController.prototype);
                    lc.root = lcRoot;
                    lc._qShowTranslated = new Set();
                    lc._qTranslations = new Map();
                    lc._needsTranslation = () => false;
                    const pSetSlow = lc.loadSetQuestions('set-slow');
                    const pSetFast = lc.loadSetQuestions('set-fast');
                    await pSetFast;
                    resolveSlowSet({ id: 'set-slow', name: 'Slow Set', questions: [] });
                    await pSetSlow;
                    const learnWinner = lcRoot.querySelector('#questionArena b')?.textContent || '';
                    lcRoot.remove();

                    // D. MediaController.show race + currentView !== 'media' bindEvents guard
                    const mcRoot = document.createElement('div');
                    document.body.appendChild(mcRoot);
                    const fakeApp = { currentView: 'media', openNoteByTitle: () => {}, switchView: () => {} };
                    const mc = new MediaController(fakeApp);
                    mc.root = mcRoot;
                    let bindCount = 0;
                    mc.bindEvents = () => { bindCount += 1; };
                    const pMedia = mc.show();
                    fakeApp.currentView = 'chat';
                    resolveSlowMedia([]);
                    await pMedia;
                    mcRoot.remove();

                    return { notesWinner, studioWinner, learnWinner, mediaBindCount: bindCount };
                } finally {
                    api.get = origGet;
                }
            }"""
        )

        assert race_res["notesWinner"] == "fast.md", f"Notes loadNote stale response overwrote winner: {race_res}"
        assert race_res["studioWinner"] == "habits", f"Studio loadTab stale response overwrote winner: {race_res}"
        assert race_res["learnWinner"] == "Fast Set", f"Learn loadSetQuestions stale response overwrote winner: {race_res}"
        assert race_res["mediaBindCount"] == 0, f"Media show bound events after view switched away: {race_res}"

        # 2) Command Palette keyboard navigation (ArrowDown / ArrowUp / Enter)
        if page.locator("#btnObSkip").is_visible():
            page.click("#btnObSkip")
            page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

        page.evaluate("() => window.KWApp.openCommandPalette()")
        page.wait_for_selector("#cmdPalFilter", state="visible", timeout=5000)
        page.keyboard.press("ArrowDown")
        active_idx_after_down = page.evaluate(
            """() => {
                const items = Array.from(document.querySelectorAll('#cmdPalList .pop-item'));
                return items.findIndex((el) => el.classList.contains('active') || el.getAttribute('aria-selected') === 'true');
            }"""
        )
        assert active_idx_after_down == 1, f"ArrowDown should move selection to index 1, got {active_idx_after_down}"
        page.keyboard.press("ArrowUp")
        active_idx_after_up = page.evaluate(
            """() => {
                const items = Array.from(document.querySelectorAll('#cmdPalList .pop-item'));
                return items.findIndex((el) => el.classList.contains('active') || el.getAttribute('aria-selected') === 'true');
            }"""
        )
        assert active_idx_after_up == 0, f"ArrowUp should move selection back to index 0, got {active_idx_after_up}"
        page.keyboard.press("Enter")
        page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

        # 3) Dead /api/daily cache route removed & dead orphaned DOM ID bindings pruned & project_panel debounced seq guard
        api_src = (JS_DIR / "api.js").read_text(encoding="utf-8")
        assert "pathname === '/api/daily'" not in api_src, "Dead /api/daily offline cache route must be removed"

        daily_src = (JS_DIR / "daily_home.js").read_text(encoding="utf-8")
        for dead_id in ("#btnToggleTqDrawer", "#btnToggleHomeMore", "#tqFilterSeg", "#btnDailyNewChat", "#btnAiGenFlash", "#btnEmptyAiFlash", "#btnAiQuizReview", "#btnTqOpenGraph"):
            assert dead_id not in daily_src, f"Dead orphaned binding {dead_id} remains in daily_home.js"

        assert "#btnModelsBackToChat" not in (JS_DIR / "studio_models_panel.js").read_text(encoding="utf-8")
        assert "#btnSwitchStandaloneMob" not in (JS_DIR / "studio_sync_panel.js").read_text(encoding="utf-8")
        assert "#stDeskSearch" not in (JS_DIR / "studio_view.js").read_text(encoding="utf-8")

        proj_src = (JS_DIR / "project_panel.js").read_text(encoding="utf-8")
        assert "180" in proj_src and "clearTimeout" in proj_src, "project_panel #inpProjFileFilter must debounce 180ms"
        assert "filterSeq" in proj_src, "project_panel #inpProjFileFilter must use monotonic sequence guard"
    finally:
        ctx.close()


def test_slice6_css_zindex_wcag_tokens_mobile_shell_and_a11y(live_browser):
    """Seam F6: Tokenized z-index hierarchy (no inversions), WCAG AA >= 4.5:1 on cite/quiz/trash badges in all 6 skin x theme combos, zero undefined CSS vars, mobile shell clearance & EN petal fit, and A11y button types/aria-labels."""
    from tests.test_css_layer_and_tokens_expand import _parse_rgb, _wcag_contrast_rgb

    app_css = (CSS_DIR / "app.css").read_text(encoding="utf-8")
    index_html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")

    # 1) Static CSS token & hygiene checks
    assert "var(--radius-md)" not in app_css, "Undefined var(--radius-md) remains in app.css"
    assert "var(--shadow-lg)" not in app_css, "Undefined var(--shadow-lg) remains in app.css"
    assert "border-left: 3px solid var(--accent)" not in app_css, "DESIGN.md No-Side-Tab violation on .composer-quote-bar"

    # A11y: index.html #btnNewChat and #btnNewModeMenu must have type="button"
    assert '<button type="button" class="new-chat-main" id="btnNewChat"' in index_html
    assert '<button type="button" class="new-chat-mode" id="btnNewModeMenu"' in index_html

    # A11y: visible icon-only buttons have aria-label
    chat_src = (JS_DIR / "chat_view.js").read_text(encoding="utf-8")
    assert 'class="att-remove-btn" data-rm-att="${idx}">' not in chat_src, "att-remove-btn missing aria-label"
    graph_src = (JS_DIR / "graph_view.js").read_text(encoding="utf-8")
    assert 'id="btnCloseGno">✕</button>' not in graph_src, "graph_view btnCloseGno missing aria-label"
    ob_src = (JS_DIR / "onboarding_goals.js").read_text(encoding="utf-8")
    assert 'data-pv-del="${i}">×</button>' not in ob_src, "onboarding_goals preview buttons missing aria-label"
    bg_src = (JS_DIR / "boot_guard.js").read_text(encoding="utf-8")
    assert 'id="btnSwDismiss"' in bg_src and "width:24px" not in bg_src, "#btnSwDismiss must be >= 36px"

    # 2) Live Chromium computed-style verification (z-index hierarchy, WCAG AA across 6 skin x theme, modal dismisses floating popovers)
    browser, base_url = live_browser
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
    page = ctx.new_page()
    try:
        page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
        page.wait_for_selector("#mainNav", state="attached", timeout=10000)

        audit = page.evaluate(
            """async () => {
                const { openModal } = await import('/assets/js/ui.js?v=84');
                const probe = document.createElement('div');
                probe.innerHTML = `
                    <div class="kw-guard-banner" id="_pGuard"></div>
                    <div class="kw-model-picker-overlay" id="_pModelPick"></div>
                    <div class="kw-sel-bar" id="_pSelBar"></div>
                    <div class="kw-note-ac-menu" id="_pNoteAc"></div>
                    <div class="ldag-sel-floating" id="_pLdagFloat"></div>
                    <div class="ctx-usage-popover" id="_pCtxPop"></div>
                    <div class="kw-morph-portal" id="_pMorph"></div>
                    <span class="tree-trash-badge" id="_pTrash">3</span>
                    <div class="quiz-opt selected"><span class="opt-key" id="_pQuizSel">A</span></div>
                    <div class="quiz-opt correct"><span class="opt-key" id="_pQuizOk">B</span></div>
                    <select id="_pSel"><option>One</option></select>
                `;
                document.body.appendChild(probe);

                const zOf = (id) => parseInt(getComputedStyle(document.getElementById(id)).zIndex, 10);
                const rootCs = getComputedStyle(document.documentElement);
                const zModal = parseInt(rootCs.getPropertyValue('--z-modal'), 10);
                const zPopover = parseInt(rootCs.getPropertyValue('--z-popover'), 10);
                const zVals = {
                    zModal,
                    zPopover,
                    guard: zOf('_pGuard'),
                    modelPick: zOf('_pModelPick'),
                    selBar: zOf('_pSelBar'),
                    noteAc: zOf('_pNoteAc'),
                    ldagFloat: zOf('_pLdagFloat'),
                    ctxPop: zOf('_pCtxPop'),
                    morph: zOf('_pMorph'),
                };

                const trashFs = parseFloat(getComputedStyle(document.getElementById('_pTrash')).fontSize);

                const contrasts = [];
                for (const skin of ['classic', 'pure', 'atelier']) {
                    for (const theme of ['light', 'dark']) {
                        document.documentElement.dataset.skin = skin;
                        document.documentElement.dataset.theme = theme;
                        for (const id of ['_pQuizSel', '_pQuizOk', '_pTrash', '_pSel']) {
                            const cs = getComputedStyle(document.getElementById(id));
                            contrasts.push({ skin, theme, id, fg: cs.color, bg: cs.backgroundColor });
                        }
                    }
                }

                // Opening modal must auto-dismiss floating popovers (.kw-sel-bar, .ldag-sel-floating, .ctx-usage-popover, .kw-note-ac-menu)
                let closeFn = null;
                openModal({ title: 'Test Modal', bodyHTML: '<p>hi</p>', onMount: (_r, c) => { closeFn = c; } });
                const popoversAfterModal = {
                    selBarGone: !document.getElementById('_pSelBar'),
                    ldagGone: !document.getElementById('_pLdagFloat'),
                    ctxGone: !document.getElementById('_pCtxPop'),
                    noteAcHidden: document.getElementById('_pNoteAc')?.classList.contains('hidden') || false,
                };
                if (closeFn) closeFn({ skipAnim: true });
                probe.remove();
                return { zVals, trashFs, contrasts, popoversAfterModal };
            }"""
        )

        zv = audit["zVals"]
        assert zv["guard"] < zv["zModal"], f".kw-guard-banner ({zv['guard']}) must sit below --z-modal ({zv['zModal']})"
        assert zv["modelPick"] == zv["zModal"], f".kw-model-picker-overlay ({zv['modelPick']}) must use --z-modal ({zv['zModal']})"
        for k in ("selBar", "noteAc", "ldagFloat", "ctxPop", "morph"):
            assert zv[k] == zv["zPopover"], f"{k} ({zv[k]}) must use --z-popover ({zv['zPopover']})"
        assert audit["trashFs"] >= 12.0, f".tree-trash-badge font-size must be >= 12px, got {audit['trashFs']}"
        assert all(audit["popoversAfterModal"].values()), f"openModal did not auto-dismiss floating popovers: {audit['popoversAfterModal']}"

        for item in audit["contrasts"]:
            ratio = _wcag_contrast_rgb(_parse_rgb(item["fg"]), _parse_rgb(item["bg"]))
            assert ratio >= 4.5, f"WCAG AA contrast failure on {item}: ratio={ratio:.2f}"
    finally:
        ctx.close()

    # 3) Mobile 390x844 EN check: default floating_ball=false hides ball, and when explicitly enabled via prefs,
    #    vault-graph-overlay clearance + EN spiro petals fit cleanly without clipping
    mob_ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="en-US")
    mob_page = mob_ctx.new_page()
    try:
        # Enable optional mobile floating ball via preferences API before verifying petal layout
        pref_on = mob_page.request.put(
            f"{base_url}/api/system/preferences",
            data={"interaction": {"floating_ball": True}},
        )
        assert pref_on.ok, f"Failed enabling optional floating_ball pref: {pref_on.status}"
        mob_page.goto(f"{base_url}/?lang=en", wait_until="networkidle")
        mob_page.wait_for_selector("#spiroCoreHit", state="visible", timeout=10000)
        if mob_page.locator("#btnObSkip").is_visible():
            mob_page.click("#btnObSkip")
            mob_page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

        mob_page.click("#spiroCoreHit")
        mob_page.wait_for_timeout(320)

        mob_audit = mob_page.evaluate(
            """() => {
                const probe = document.createElement('div');
                probe.className = 'vault-graph-overlay';
                document.body.appendChild(probe);
                const vgoBottom = parseFloat(getComputedStyle(probe).bottom);
                probe.remove();

                const petals = Array.from(document.querySelectorAll('.spiro-dial-item')).map((btn) => {
                    const lbl = btn.querySelector('.dial-lbl-short');
                    const r = btn.getBoundingClientRect();
                    return {
                        id: btn.dataset.dialId,
                        text: lbl ? lbl.textContent.trim() : '',
                        clipped: lbl ? (lbl.scrollWidth > lbl.clientWidth + 1) : false,
                        left: Math.round(r.left),
                        right: Math.round(r.right),
                    };
                });
                return { vgoBottom, petals };
            }"""
        )

        assert mob_audit["vgoBottom"] >= 90.0, f".vault-graph-overlay mobile bottom ({mob_audit['vgoBottom']}) collides with Function Ball"
        assert len(mob_audit["petals"]) == 7, f"Expected 7 EN mobile petals, got {mob_audit['petals']}"
        for p in mob_audit["petals"]:
            assert not p["clipped"], f"EN mobile petal label clipped: {p}"
            assert p["left"] >= 0 and p["right"] <= 390, f"EN mobile petal out of 390px viewport: {p}"
    finally:
        mob_page.request.put(
            f"{base_url}/api/system/preferences",
            data={"interaction": {"floating_ball": False}},
        )
        mob_ctx.close()


def test_slice7_i18n_no_chinglish_en_translations_and_project_prompts(live_browser):
    """Seam F7: Composite ' / ' split never outputs half-translated Chinglish; high-visibility EN modal titles/toasts/errors/placeholders/aria-labels translate with zero CJK; project_panel quick prompts localize by getUiLang(); i18n_phrases.js untouched."""
    import re
    import subprocess

    cjk_re = re.compile(r"[\u4e00-\u9fff]")

    # Verify i18n_phrases.js is strictly untouched
    diff_res = subprocess.run(
        ["git", "-C", str(WT_ROOT), "diff", "--", "frontend/js/i18n_phrases.js"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert diff_res.stdout.strip() == "", "FROZEN frontend/js/i18n_phrases.js must have 0 diff!"

    browser, base_url = live_browser
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="en-US")
    page = ctx.new_page()
    try:
        page.goto(f"{base_url}/?lang=en", wait_until="networkidle")
        page.wait_for_selector("#mainNav", state="attached", timeout=10000)

        res = page.evaluate(
            """async () => {
                const i18n = await import('/assets/js/i18n.js?v=84');

                // 1) Half-translated ' / ' guard: known / unknown MUST NOT produce half-translated Chinglish in EN,
                //    while Japanese ('ja') Kanji translations like 'ノート / 設定' must continue working cleanly!
                const halfSlash = i18n.translateUiString('设置 / 未定义专属术语xyz', 'en');
                const cleanSlash = i18n.translateUiString('笔记 / 设置', 'en');
                const jaSlash = i18n.translateUiString('笔记 / 设置', 'ja');

                // 2) High-visibility EN translations
                const samples = [
                    '重命名会话',
                    '确认永久删除此会话？',
                    '接入 MCP 外部工具服务器',
                    '新建自定义参考知识库',
                    '考前冲刺与每日换日设置',
                    '代码已复制到剪贴板',
                    '已删除会话',
                    '保存失败',
                    '删除失败',
                    '一句话说明（选填）',
                    '在此编写代码（支持自动换行与 Tab 缩进）…',
                    '移除附件',
                    '上移节点',
                    '下移节点',
                    '删除节点',
                    '关闭叠览窗',
                    '整理笔记',
                    '更多图谱操作',
                    '更多笔记操作',
                ];
                const translated = Object.fromEntries(samples.map((s) => [s, i18n.translateUiString(s, 'en')]));
                return { halfSlash, cleanSlash, jaSlash, translated };
            }"""
        )

        # halfSlash must NOT be half-translated ("Settings / 未定义专属术语xyz")
        assert not (res["halfSlash"].startswith("Settings") and cjk_re.search(res["halfSlash"])), (
            f"Composite ' / ' split produced half-translated Chinglish: {res['halfSlash']!r}"
        )
        assert not cjk_re.search(res["cleanSlash"]), f"Clean ' / ' phrase failed to translate: {res['cleanSlash']!r}"
        assert res["jaSlash"] != "笔记 / 设置" and "ノート" in res["jaSlash"], f"JA ' / ' Kanji translation broken: {res['jaSlash']!r}"

        for zh, en_val in res["translated"].items():
            assert not cjk_re.search(en_val), f"Untranslated CJK leaked for {zh!r}: {en_val!r}"

        # 3) project_panel.js localizes quick prompts by getUiLang()
        proj_src = (JS_DIR / "project_panel.js").read_text(encoding="utf-8")
        assert "getUiLang" in proj_src, "project_panel.js must import and branch quick prompts on getUiLang()"
        assert "Walk me through the architecture" in proj_src or "Please explore the current project structure" in proj_src, (
            "project_panel.js must provide localized English quick prompts"
        )
    finally:
        ctx.close()


def test_slice8_android_native_security_hardening():
    """Seam N1: Android MainActivity KeyStore/stream hardening, SecretVaultCodec IV/tag length bounds, capacitor allowMixedContent=false, data_extraction_rules.xml, and scoped file_paths.xml."""
    import json
    import xml.etree.ElementTree as ET

    mobile_dir = WT_ROOT / "mobile"
    android_main = mobile_dir / "android" / "app" / "src" / "main"
    java_dir = android_main / "java" / "ai" / "knowweave" / "app"

    # 1) SecretVaultCodec asserts iv.length == 12 && enc.length >= 16 before GCMParameterSpec
    codec_src = (java_dir / "SecretVaultCodec.java").read_text(encoding="utf-8")
    assert "iv.length != 12" in codec_src or "iv.length == 12" in codec_src, "SecretVaultCodec must enforce 12-byte GCM IV length"
    assert "enc.length < 16" in codec_src or "enc.length >= 16" in codec_src, "SecretVaultCodec must enforce >= 16-byte GCM ciphertext+tag length"

    # 2) MainActivity KeyStore non-destructive transient error handling & startStream hardening
    main_act = (java_dir / "MainActivity.java").read_text(encoding="utf-8")
    assert "KeyPermanentlyInvalidatedException" in main_act, "MainActivity must only delete KEY_ALIAS on KeyPermanentlyInvalidatedException"
    assert "Initial KeyStore AES-GCM encryption failed; regenerating key alias" not in main_act, (
        "MainActivity must NOT blindly regenerate/wipe KEY_ALIAS on generic transient errors"
    )
    assert "setInstanceFollowRedirects(false)" in main_act, "startStream must disable automatic redirects"
    assert "16384" in main_act or "16 * 1024" in main_act, "startStream must cap error body read to 16 KB"
    assert "\\r" in main_act and "\\n" in main_act, "startStream must reject CR/LF in header names/values"
    assert "activeStreams.put(reqId, conn)" in main_act
    assert "prev != null" in main_act, "startStream must disconnect previous connection when overwriting reqId"
    assert "ConcurrentHashMap<String, HttpURLConnection> activeStreams" in main_act, (
        "activeStreams must use static ConcurrentHashMap type so 2-arg remove(reqId, conn) works on Android API 23"
    )
    assert "status >= 200 && status < 300" in main_act, "startStream must treat 3xx redirects as non-2xx errors when redirects are disabled"

    # 3) capacitor.config.json sets allowMixedContent = false
    cap_cfg = json.loads((mobile_dir / "capacitor.config.json").read_text(encoding="utf-8"))
    assert cap_cfg.get("android", {}).get("allowMixedContent") is False, f"allowMixedContent must be false: {cap_cfg}"

    # 4) data_extraction_rules.xml + AndroidManifest.xml android:dataExtractionRules
    rules_path = android_main / "res" / "xml" / "data_extraction_rules.xml"
    assert rules_path.is_file(), f"Missing {rules_path}"
    rules_root = ET.fromstring(rules_path.read_text(encoding="utf-8"))
    assert rules_root.tag == "data-extraction-rules"
    for section in ("cloud-backup", "device-transfer"):
        sec_el = rules_root.find(section)
        assert sec_el is not None, f"Missing <{section}> in data_extraction_rules.xml"
        excluded = {ex.attrib.get("domain") for ex in sec_el.findall("exclude")}
        assert {"sharedpref", "database"}.issubset(excluded), f"<{section}> must exclude sharedpref & database, got {excluded}"

    manifest_src = (android_main / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'android:dataExtractionRules="@xml/data_extraction_rules"' in manifest_src

    # 5) file_paths.xml scoped strictly to share/ cache, updates/ APK cache & Pictures/ camera subdirectories (zero root ".")
    fp_root = ET.fromstring((android_main / "res" / "xml" / "file_paths.xml").read_text(encoding="utf-8"))
    entries = [(child.tag, child.attrib.get("name"), child.attrib.get("path")) for child in fp_root]
    assert entries == [
        ("cache-path", "share_cache", "share/"),
        ("cache-path", "apk_updates", "updates/"),
        ("external-files-path", "camera_pictures", "Pictures/"),
    ], f"file_paths.xml must be strictly scoped to share/, updates/, and Pictures/, got {entries}"
    assert all(p and p.strip("/") not in ("", ".") for _, _, p in entries), f"file_paths.xml must never expose root '.': {entries}"


def test_slice9_windows_native_launcher_installer_and_build_hardening(tmp_path):
    """Seam N2: Windows launcher.cs, installer.cs, and build_installer.ps1 compile with csc.exe and enforce host/url/profile/origin/port/uninstall-marker/reparse-point/timeout/secret-exclusion hardening."""
    import subprocess
    import zipfile
    from tests.test_release_packaging_and_four_layer_gate import _find_webview2_dir

    native_dir = WT_ROOT / "backend" / "native"
    launcher_src = (native_dir / "launcher.cs").read_text(encoding="utf-8")
    installer_src = (native_dir / "installer.cs").read_text(encoding="utf-8")
    build_ps1 = (native_dir / "build_installer.ps1").read_text(encoding="utf-8")

    # 1) launcher.cs hardening contracts
    assert "--host 0.0.0.0" not in launcher_src, "launcher.cs must NOT unconditionally bind --host 0.0.0.0"
    assert '"127.0.0.1"' in launcher_src and "--lan" in launcher_src, "launcher.cs must default to 127.0.0.1 and gate 0.0.0.0 behind --lan"
    assert "IsAllowedExternalUrl" in launcher_src, "launcher.cs must validate --url and external URLs via IsAllowedExternalUrl"
    assert "^[A-Za-z0-9_-]{1,32}$" in launcher_src, "launcher.cs must sanitize --profile with ^[A-Za-z0-9_-]{1,32}$"
    assert "e.Source" in launcher_src, "OnWebMessageReceived must validate e.Source origin & port"
    assert 'uriStr.StartsWith("data:"' not in launcher_src, "IsLocalAppUri must reject data: URIs"
    assert "GetProcessesByName(self.ProcessName)" not in launcher_src, (
        "KillOtherInstances must NOT blindly iterate/kill unrelated instances bound to other ports"
    )

    # 2) installer.cs RunCmd timeout kill + build_installer.ps1 secret exclusions
    assert "p.Kill()" in installer_src.split("private static int RunCmd(")[1].split("RunUninstall(")[0], (
        "installer.cs RunCmd must kill timed-out child process on -2"
    )
    for secret_pat in (".env", "secrets.json", ".sqlite", ".db", ".pem", ".key", ".jks", ".keystore"):
        assert secret_pat in build_ps1, f"build_installer.ps1 must exclude {secret_pat}"

    # 3) Compile BOTH launcher.cs and installer.cs cleanly via csc.exe
    csc = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
    assert csc.is_file(), f"Missing .NET Framework compiler: {csc}"
    wv2_dir = _find_webview2_dir()
    assert wv2_dir is not None, "Missing cached backend/native/webview2 DLLs"

    launcher_exe = tmp_path / "launcher_hardened.exe"
    core_dll = wv2_dir / "Microsoft.Web.WebView2.Core.dll"
    wf_dll = wv2_dir / "Microsoft.Web.WebView2.WinForms.dll"
    loader_dll = wv2_dir / "WebView2Loader.dll"
    res_l = subprocess.run(
        [
            str(csc),
            "/nologo",
            "/utf8output",
            "/target:winexe",
            "/platform:x64",
            f"/out:{launcher_exe}",
            "/r:System.dll",
            "/r:System.Core.dll",
            "/r:System.Drawing.dll",
            "/r:System.Windows.Forms.dll",
            "/r:System.Web.Extensions.dll",
            f"/r:{core_dll}",
            f"/r:{wf_dll}",
            f"/resource:{core_dll},kw.Microsoft.Web.WebView2.Core.dll",
            f"/resource:{wf_dll},kw.Microsoft.Web.WebView2.WinForms.dll",
            f"/resource:{loader_dll},kw.WebView2Loader.dll",
            str(native_dir / "launcher.cs"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_l.returncode == 0, f"launcher.cs compile failed:\n{res_l.stdout}\n{res_l.stderr}"

    payload_zip = tmp_path / "payload.zip"
    with zipfile.ZipFile(payload_zip, "w") as zf:
        zf.writestr("README.md", "KnowWeave payload\n")
        zf.writestr("frontend/index.html", "<html>ok</html>\n")
    installer_exe = tmp_path / "installer_hardened.exe"
    res_i = subprocess.run(
        [
            str(csc),
            "/nologo",
            "/utf8output",
            "/target:winexe",
            "/platform:x64",
            f"/out:{installer_exe}",
            "/r:System.dll",
            "/r:System.Core.dll",
            "/r:System.Drawing.dll",
            "/r:System.Windows.Forms.dll",
            "/r:System.IO.Compression.dll",
            "/r:System.IO.Compression.FileSystem.dll",
            "/r:Microsoft.CSharp.dll",
            f"/resource:{payload_zip},kw.payload.zip",
            str(native_dir / "installer.cs"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_i.returncode == 0, f"installer.cs compile failed:\n{res_i.stdout}\n{res_i.stderr}"

    # 4) Runtime proof: RunUninstall refuses directories without KnowWeave marker & rejects drive roots / C:\Windows
    no_marker_dir = tmp_path / "unrelated_user_dir"
    (no_marker_dir / "frontend").mkdir(parents=True)
    sentinel = no_marker_dir / "frontend" / "precious.txt"
    sentinel.write_text("DO_NOT_DELETE", encoding="utf-8")

    r_uninst_nomarker = subprocess.run(
        [str(installer_exe), "/UNINSTALL", "/VERYSILENT", "/NOSHORTCUTS", "/NOREGISTRY", f"/DIR={no_marker_dir}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert r_uninst_nomarker.returncode != 0, "RunUninstall MUST refuse directory lacking KnowWeave install marker"
    assert sentinel.is_file(), "RunUninstall deleted files inside directory without KnowWeave marker!"

    for bad_root in (r"C:\\", r"C:\Windows", r"C:\Program Files"):
        r_bad = subprocess.run(
            [str(installer_exe), "/UNINSTALL", "/VERYSILENT", "/NOSHORTCUTS", "/NOREGISTRY", f"/DIR={bad_root}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        assert r_bad.returncode != 0, f"RunUninstall MUST reject protected system/root path {bad_root!r}"

    # 5) Runtime proof: RunInstall rejects pre-existing NTFS reparse point (junction) along extraction target
    victim_dir = tmp_path / "victim_outside"
    victim_dir.mkdir()
    junc_install = tmp_path / "junc_install"
    junc_install.mkdir()
    junc_frontend = junc_install / "frontend"
    mkj = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junc_frontend), str(victim_dir)],
        capture_output=True,
        text=True,
    )
    assert mkj.returncode == 0, f"Failed to create test junction: {mkj.stdout} {mkj.stderr}"
    try:
        r_junc = subprocess.run(
            [str(installer_exe), "/VERYSILENT", "/NOSHORTCUTS", "/NOVENV", "/NOLAUNCH", "/NOREGISTRY", f"/DIR={junc_install}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        assert r_junc.returncode != 0, "RunInstall MUST reject NTFS reparse point along extraction target"
        assert not (victim_dir / "index.html").exists(), "RunInstall wrote through NTFS junction into outside directory!"
    finally:
        subprocess.run(["cmd", "/c", "rmdir", str(junc_frontend)], capture_output=True, check=False)








