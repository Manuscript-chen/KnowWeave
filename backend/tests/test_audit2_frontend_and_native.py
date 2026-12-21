"""Audit Pass 2 Wave C2: Frontend XSS, Android WebView Isolation, Fail-Closed Secrets, Outbox Race, Mobile Legibility, and Windows Native TDD Suite."""
from __future__ import annotations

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
def _chromium_browser():
    """Shared headless Chromium instance (no shared DB state)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = _launch_chromium(pw)
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture
def live_browser(_chromium_browser):
    """Per-test isolated uvicorn server bound to kw_env's temp KW_DATA/KW_VAULT + shared Chromium browser."""
    server, thread, base_url = _start_isolated_uvicorn()
    try:
        yield _chromium_browser, base_url
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_slice1_markdown_complete_xss_closure(live_browser):
    """Seam C2-1: markdown.js closes Step 5b FORBID_TAGS bypass, strips raw-text tags in slot expansion, uses nonced DOM TreeWalker for renderStemWithInlineBlanks, and enforces strict case-insensitive url(#kwsb_*) allowlist in sanitizeStepboardSvg."""
    browser, base_url = live_browser
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="zh-CN")
    page = ctx.new_page()
    try:
        page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
        page.wait_for_selector("#mainNav", state="attached", timeout=10000)

        res = page.evaluate(
            r"""async () => {
                window.__audit2Xss = 0;
                const md = await import('/assets/js/markdown.js?v=84');

                // 1) Step 5b (**标准答案：**) MUST apply FORBID_TAGS (blocks <textarea>/<style>/<noscript> mXSS via nested slots)
                const stdAnsPayload = [
                    '**标准答案：** <textarea>`</textarea><img src=x onerror=window.__audit2Xss++>`</textarea>',
                    '**参考答案：** <style>`</style><img src=x onerror=window.__audit2Xss++>`</style>',
                    '**最终答案：** <noscript>`</noscript><img src=x onerror=window.__audit2Xss++>`</noscript>',
                    '**标准答案：** 正确答案是 $x = 2$ 与 **重要结论**',
                ].join('\n\n');
                const htmlAns = md.renderMarkdown(stdAnsPayload);
                const hostAns = document.createElement('div');
                hostAns.innerHTML = htmlAns;
                document.body.appendChild(hostAns);
                await new Promise((r) => setTimeout(r, 80));

                const ansBadTags = hostAns.querySelectorAll('textarea, style, noscript, xmp, iframe, img, [onerror]').length;
                const ansHasKatex = Boolean(hostAns.querySelector('.qa-answer-box .katex'));
                const ansHasBold = Boolean(hostAns.querySelector('.qa-answer-box strong'));

                // 2) renderStemWithInlineBlanks: attribute breakout <a title="__"> and smuggled @@KWBLANK_0@@ / @@KWPROTECT0X@@
                const blankPayload = '<a title="__" href="https://example.com">link</a> literal @@KWBLANK_0@@ and @@KWPROTECT0X@@ and `code __` then real blank ____ and ( )';
                const blankRes = md.renderStemWithInlineBlanks(blankPayload, { qid: 'q-xss', placeholder: '作答' });
                const hostBlank = document.createElement('div');
                hostBlank.innerHTML = blankRes.html;
                document.body.appendChild(hostBlank);
                await new Promise((r) => setTimeout(r, 60));

                const blankLink = hostBlank.querySelector('a');
                const blankLinkTitle = blankLink ? blankLink.getAttribute('title') : null;
                const blankInputs = Array.from(hostBlank.querySelectorAll('input.inline-blank-inp')).map((el) => ({
                    forQ: el.dataset.blankFor,
                    idx: el.dataset.blankIdx,
                    ph: el.placeholder,
                }));
                const blankCodeInputs = hostBlank.querySelectorAll('code input, pre input').length;
                const blankBrokenAttr = hostBlank.innerHTML.includes('<input') && blankLink && blankLink.outerHTML.includes('<input');
                const blankLiteralPreserved = hostBlank.textContent.includes('@@KWBLANK_0@@') && hostBlank.textContent.includes('@@KWPROTECT0X@@');

                // 3) sanitizeStepboardSvg via renderMarkdown + hydrateInteractiveBlocks:
                //    Rejects root <svg> style/filter URLs, uppercase URL(https://...), spaced url (https://...),
                //    CSS comment url(/*c*/https://...), CSS escape \75 rl(...), image-set(...), unmapped <use href="#hostDomElement">,
                //    file:/data: URLs, and non-local url(#unknown), while keeping local url(#arr) -> url(#kwsb_...)!
                const evilSvg = [
                    '<svg viewBox="0 0 240 120" xmlns="http://www.w3.org/2000/svg" style="background-image: URL(https://evil.example/root.svg)" filter="URL(https://evil.example/rootf.svg#x)">',
                    '  <defs><marker id="arr" markerWidth="6" markerHeight="6" refX="3" refY="3"><path d="M0,0 L6,3 L0,6 Z"/></marker></defs>',
                    '  <line id="goodLine" x1="10" y1="20" x2="100" y2="20" stroke="var(--accent)" marker-end="url(#arr)"/>',
                    '  <rect id="badUpper" x="10" y="30" width="20" height="20" fill="URL(https://evil.example/a.svg#x)"/>',
                    '  <rect id="badSpace" x="40" y="30" width="20" height="20" fill="url (https://evil.example/b.svg#x)"/>',
                    '  <rect id="badComment" x="70" y="30" width="20" height="20" style="fill: url(/*comment*/https://evil.example/c.svg#x)"/>',
                    '  <rect id="badEscape" x="100" y="30" width="20" height="20" style="fill: \\75 rl(https://evil.example/d.svg#x)"/>',
                    '  <rect id="badImageSet" x="115" y="30" width="20" height="20" style="background: image-set(\'https://evil.example/set.png\' 1x)"/>',
                    '  <rect id="badRel" x="130" y="30" width="20" height="20" fill="url(external.svg#leak)"/>',
                    '  <rect id="badFilter" x="160" y="30" width="20" height="20" filter="URL(data:image/svg+xml;base64,PHN2Zz4=)"/>',
                    '  <rect id="badUnknownRef" x="190" y="30" width="20" height="20" fill="url(#not_in_defs)"/>',
                    '  <use id="badHostUse" href="#hostDomElement"/>',
                    '</svg>',
                ].join('\n');
                const sbHtml = md.renderMarkdown('```stepboard\n' + evilSvg + '\n```');
                const hostSb = document.createElement('div');
                hostSb.innerHTML = sbHtml;
                document.body.appendChild(hostSb);
                md.hydrateInteractiveBlocks(hostSb, {});
                await new Promise((r) => setTimeout(r, 80));

                const svgEl = hostSb.querySelector('svg');
                const svgHtml = svgEl ? svgEl.outerHTML : '';
                const goodMarkerEnd = svgEl?.querySelector('[id$="_goodLine"]')?.getAttribute('marker-end') || '';
                const badAttrsRemaining = svgEl
                    ? [svgEl, ...svgEl.querySelectorAll('*')].flatMap((el) =>
                        Array.from(el.attributes)
                            .filter((a) => /evil\.example|external\.svg|data:|not_in_defs|hostDomElement|\\75|image-set/i.test(a.value))
                            .map((a) => `${el.id || el.tagName}:${a.name}=${a.value}`)
                    )
                    : ['NO_SVG'];

                hostAns.remove();
                hostBlank.remove();
                hostSb.remove();

                return {
                    xss: window.__audit2Xss,
                    ansBadTags,
                    ansHasKatex,
                    ansHasBold,
                    blankCount: blankRes.blankCount,
                    blankLinkTitle,
                    blankInputs,
                    blankCodeInputs,
                    blankBrokenAttr,
                    blankLiteralPreserved,
                    goodMarkerEnd,
                    badAttrsRemaining,
                    svgHasEvil: /evil\.example|external\.svg|not_in_defs/i.test(svgHtml),
                };
            }"""
        )

        assert res["xss"] == 0, f"XSS executed! {res}"
        assert res["ansBadTags"] == 0, f"Step 5b (**标准答案：**) allowed forbidden tags or injected img: {res}"
        assert res["ansHasKatex"] and res["ansHasBold"], f"Valid Step 5b math/bold rendering broke: {res}"
        assert res["blankLinkTitle"] == "__", f"<a title=\"__\"> was corrupted by blank replacement: {res}"
        assert not res["blankBrokenAttr"], f"Blank input broke out of link attribute: {res}"
        assert res["blankCodeInputs"] == 0, f"Blank input injected inside <code>: {res}"
        assert res["blankLiteralPreserved"], f"Literal @@KWBLANK_0@@ or @@KWPROTECT0X@@ was erroneously expanded: {res}"
        assert res["blankCount"] == 2 and len(res["blankInputs"]) == 2, f"Expected exactly 2 real inline blanks: {res}"
        assert [b["idx"] for b in res["blankInputs"]] == ["0", "1"], f"Blank indices should be 0, 1: {res['blankInputs']}"
        assert res["goodMarkerEnd"].startswith("url(#kwsb_") and res["goodMarkerEnd"].endswith("_arr)"), (
            f"Valid local marker-end url(#arr) was broken: {res['goodMarkerEnd']!r}"
        )
        assert res["badAttrsRemaining"] == [], f"Unsafe SVG url() bypassed sanitizeStepboardSvg: {res['badAttrsRemaining']}"
        assert not res["svgHasEvil"], f"Evil URL survived in sanitized stepboard SVG: {res}"
    finally:
        ctx.close()


def test_slice2_media_view_native_iframe_isolation_and_ip_hardening(live_browser):
    """Seam C2-2: media_view.js disables third-party iframes on native mobile shell (shows external-open button) & hardens _isSafeHttpUrl against trailing dot, ::, ::ffff:*, RFC1918, and link-local; Android MainActivity adds BridgeWebViewClient subframe 403 isolation & origin helper."""
    browser, base_url = live_browser
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN")
    page = ctx.new_page()
    try:
        page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
        page.wait_for_selector("#mainNav", state="attached", timeout=10000)

        res = page.evaluate(
            """async () => {
                const mv = await import('/assets/js/media_view.js?v=84');
                const fakeApp = { currentView: 'media', openNoteByTitle: () => {}, switchView: () => {} };
                const ctrl = new mv.MediaController(fakeApp);

                const urlChecks = {
                    trailingDotLocalhost: ctrl._isSafeHttpUrl('http://localhost.:8000/'),
                    trailingDotSubLocalhost: ctrl._isSafeHttpUrl('http://a.localhost./'),
                    ipv6Unspecified: ctrl._isSafeHttpUrl('http://[::]:8765/'),
                    ipv4MappedLoopback: ctrl._isSafeHttpUrl('http://[::ffff:127.0.0.1]/'),
                    ipv4MappedPrivate: ctrl._isSafeHttpUrl('http://[::ffff:192.168.1.10]/'),
                    ipv4MappedMetadata: ctrl._isSafeHttpUrl('http://[::ffff:169.254.169.254]/'),
                    rfc1918_10: ctrl._isSafeHttpUrl('http://10.0.0.1/admin'),
                    rfc1918_172_16: ctrl._isSafeHttpUrl('http://172.16.0.1/'),
                    rfc1918_172_31: ctrl._isSafeHttpUrl('http://172.31.255.254/'),
                    rfc1918_192: ctrl._isSafeHttpUrl('http://192.168.1.5:8765/'),
                    linkLocalV4: ctrl._isSafeHttpUrl('http://169.254.169.254/latest/meta-data/'),
                    linkLocalV6: ctrl._isSafeHttpUrl('http://[fe80::1]/'),
                    zeroBlockV4: ctrl._isSafeHttpUrl('http://0.1.2.3/'),
                    cgnatV4: ctrl._isSafeHttpUrl('http://100.64.0.1/'),
                    ipv4CompatV6: ctrl._isSafeHttpUrl('http://[::127.0.0.1]/'),
                    public172_15: ctrl._isSafeHttpUrl('https://172.15.0.1/'),
                    public172_32: ctrl._isSafeHttpUrl('https://172.32.0.1/'),
                    publicHttps: ctrl._isSafeHttpUrl('https://ocw.mit.edu/courses/18-06/'),
                };

                // Render split companion under native mobile shell -> MUST NOT mount <iframe id="mediaSplitWebFrame">
                const tmpRoot = document.createElement('div');
                document.body.appendChild(tmpRoot);
                ctrl.root = tmpRoot;
                ctrl.splitCompanionOpen = true;
                ctrl.activeLesson = {
                    id: 'l-split',
                    title: 'MIT 18.06',
                    source_type: 'split_companion',
                    source_url: 'https://ocw.mit.edu/courses/18-06/',
                    transcript: [],
                    chapters: [],
                    slides: [],
                };

                window.Capacitor = { isNativePlatform: () => true };
                ctrl.render();
                const nativeIframeCount = tmpRoot.querySelectorAll('iframe').length;
                const nativeExternalLinks = Array.from(tmpRoot.querySelectorAll('a[target="_blank"]'))
                    .map((a) => a.getAttribute('href'));

                // Pre-Capacitor startup window: KnowWeaveNative attached before Capacitor ready -> ALSO disables iframe
                delete window.Capacitor;
                window.KnowWeaveNative = { getItem: () => '' };
                ctrl.render();
                const preCapBridgeIframeCount = tmpRoot.querySelectorAll('iframe').length;
                delete window.KnowWeaveNative;

                // Render split companion on desktop web (non-native) -> iframe still renders cleanly
                ctrl.render();
                const desktopIframeSrc = tmpRoot.querySelector('#mediaSplitWebFrame')?.getAttribute('src') || '';

                tmpRoot.remove();
                return { urlChecks, nativeIframeCount, preCapBridgeIframeCount, nativeExternalLinks, desktopIframeSrc };
            }"""
        )

        uc = res["urlChecks"]
        for blocked_key in (
            "trailingDotLocalhost",
            "trailingDotSubLocalhost",
            "ipv6Unspecified",
            "ipv4MappedLoopback",
            "ipv4MappedPrivate",
            "ipv4MappedMetadata",
            "rfc1918_10",
            "rfc1918_172_16",
            "rfc1918_172_31",
            "rfc1918_192",
            "linkLocalV4",
            "linkLocalV6",
            "zeroBlockV4",
            "cgnatV4",
            "ipv4CompatV6",
        ):
            assert uc[blocked_key] is False, f"_isSafeHttpUrl MUST reject {blocked_key}: {uc}"
        assert uc["public172_15"] is True and uc["public172_32"] is True and uc["publicHttps"] is True, (
            f"_isSafeHttpUrl falsely rejected public URL: {uc}"
        )
        assert res["nativeIframeCount"] == 0, f"Native mobile shell MUST NOT render third-party iframe: {res}"
        assert res["preCapBridgeIframeCount"] == 0, f"Pre-Capacitor KnowWeaveNative window MUST NOT render third-party iframe: {res}"
        assert "https://ocw.mit.edu/courses/18-06/" in res["nativeExternalLinks"], (
            f"Native mobile shell must show external-open link button: {res}"
        )
        assert res["desktopIframeSrc"] == "https://ocw.mit.edu/courses/18-06/", (
            f"Desktop split companion iframe broke: {res}"
        )
    finally:
        ctx.close()

    # Android MainActivity second defense layer contract
    android_dir = WT_ROOT / "mobile" / "android" / "app" / "src"
    main_act = (android_dir / "main" / "java" / "ai" / "knowweave" / "app" / "MainActivity.java").read_text(encoding="utf-8")
    sec_test = (android_dir / "test" / "java" / "ai" / "knowweave" / "app" / "SecurityContractTest.java").read_text(encoding="utf-8")
    assert "BridgeWebViewClient" in main_act, "MainActivity must wrap Capacitor BridgeWebViewClient"
    assert "setWebViewClient(" in main_act, "MainActivity must register custom BridgeWebViewClient on bridge"
    assert "isAllowedWebViewFrameOrigin" in main_act, "MainActivity must expose testable isAllowedWebViewFrameOrigin helper"
    assert "403" in main_act and "WebResourceResponse" in main_act, "MainActivity must return 403 WebResourceResponse for blocked cross-origin subframes"
    assert "isAllowedWebViewFrameOrigin" in sec_test, "SecurityContractTest must test MainActivity.isAllowedWebViewFrameOrigin"


def test_slice3_sync_credentials_keystore_checks_and_outbox_inflight_race(live_browser):
    """Seam C2-3: syncToken stored exclusively in nativeSecretSet('sync_account_token') (never meta/localStorage); KeyStore failure aborts savePeerAeadSession/savePeerDeviceToken/registerOrLoginAccount/saveDirectProvider without orphaned metadata; in-flight outbox entries survive connectAndSyncLan/runCloudDbSync/runAccountSync."""
    browser, base_url = live_browser
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN")
    page = ctx.new_page()
    try:
        page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
        page.wait_for_selector("#mainNav", state="attached", timeout=10000)

        res = page.evaluate(
            """async () => {
                localStorage.clear();
                const origFetch = window.fetch.bind(window);
                const secStore = {};
                const kvStore = {};
                let failSecret = false;

                window.Capacitor = { isNativePlatform: () => true };
                window.KnowWeaveNative = {
                    setItem: (k, v) => { kvStore[k] = String(v ?? ''); },
                    getItem: (k) => kvStore[k] || '',
                    setSecret: (k, v) => {
                        if (failSecret && v) return false;
                        secStore[k] = String(v ?? '');
                        return true;
                    },
                    getSecret: (k) => secStore[k] || '',
                };

                const sm = await import('/assets/js/sync_manager.js?v=84');
                const llm = await import('/assets/js/mobile_direct_llm.js?v=84');
                const apiMod = await import('/assets/js/api.js?v=84');

                try {
                    // 1) syncToken exclusively in nativeSecretSet('sync_account_token'), stripping legacy meta.syncToken
                    localStorage.setItem('kw_sync_meta_v2', JSON.stringify({ syncToken: 'legacy-plain-leak' }));
                    kvStore['kw_sync_meta_v2'] = JSON.stringify({ syncToken: 'legacy-plain-leak' });

                    window.fetch = async (url, init) => {
                        const u = String(url || '');
                        if (u.includes('/api/sync/account/login')) {
                            return new Response(
                                JSON.stringify({ username: 'alice', account_id: 'acc-1', sync_token: 'tok-secret-xyz', revision: 3 }),
                                { status: 200, headers: { 'Content-Type': 'application/json' } }
                            );
                        }
                        return origFetch(url, init);
                    };

                    await sm.registerOrLoginAccount({
                        action: 'login',
                        username: 'alice',
                        password: 'pw',
                        endpoint: 'https://sync.example.com',
                    });
                    const secretSaved = secStore['sync_account_token'] || '';
                    const lsMetaAfterLogin = localStorage.getItem('kw_sync_meta_v2') || '';
                    const kvMetaAfterLogin = kvStore['kw_sync_meta_v2'] || '';
                    const statusTokenAfterLogin = sm.getSyncStatus().syncToken;

                    sm.logoutSyncAccount();
                    const secretAfterLogout = secStore['sync_account_token'] || '';
                    const statusTokenAfterLogout = sm.getSyncStatus().syncToken;

                    // 2) Fail-closed boolean return checks when Android KeyStore returns false
                    failSecret = true;
                    localStorage.removeItem('kw_sync_aead_meta_v1');
                    delete kvStore['kw_sync_aead_meta_v1'];
                    localStorage.removeItem('kw_direct_providers_v2');
                    delete kvStore['kw_direct_providers_v2'];

                    let aeadThrew = false;
                    try {
                        sm.savePeerAeadSession({ sessionKeyB64u: 'AAAA', hostDeviceId: 'host-1', keyId: 'kid1' }, 'MyPC', 'http://192.168.1.9:8765');
                    } catch { aeadThrew = true; }
                    const orphanedAeadMeta = localStorage.getItem('kw_sync_aead_meta_v1') || '';

                    // Non-destructive rollback: pre-existing valid encrypted key MUST NOT be wiped if 2nd key write fails transiently!
                    failSecret = false;
                    sm.savePeerAeadSession({ sessionKeyB64u: 'PRIOR_VALID_KEY', hostDeviceId: 'host-1', keyId: 'kid0' }, 'MyPC', '');
                    let partialWriteCalls = 0;
                    const origSetSec = window.KnowWeaveNative.setSecret;
                    window.KnowWeaveNative.setSecret = (k, v) => {
                        if (v) {
                            partialWriteCalls += 1;
                            if (partialWriteCalls === 2) return false;
                        }
                        secStore[k] = String(v ?? '');
                        return true;
                    };
                    let partialAeadThrew = false;
                    try {
                        sm.savePeerAeadSession({ sessionKeyB64u: 'NEW_KEY_FAILS_2ND', hostDeviceId: 'host-1', keyId: 'kid2' }, 'MyPC', 'http://192.168.1.9:8765');
                    } catch { partialAeadThrew = true; }
                    const preservedPriorKey = secStore['sync_aead_key_mypc'] || '';
                    window.KnowWeaveNative.setSecret = origSetSec;
                    failSecret = true;

                    let devTokThrew = false;
                    try {
                        sm.savePeerDeviceToken('devtok-123', 'MyPC', 'http://192.168.1.9:8765');
                    } catch { devTokThrew = true; }

                    let loginThrewOnKeystoreFail = false;
                    try {
                        await sm.registerOrLoginAccount({
                            action: 'login',
                            username: 'bob',
                            password: 'pw',
                            endpoint: 'https://sync.example.com',
                        });
                    } catch { loginThrewOnKeystoreFail = true; }
                    const metaAfterFailedLogin = JSON.parse(localStorage.getItem('kw_sync_meta_v2') || '{}');

                    let directProvThrew = false;
                    try {
                        llm.saveDirectProvider({
                            id: 'deepseek',
                            apiKey: 'kw-test-provider-secret-value-999',
                            models: ['deepseek-chat'],
                        });
                    } catch { directProvThrew = true; }
                    const providersAfterFail = llm.listDirectProviders();

                    // 3) In-flight outbox race across runAccountSync, connectAndSyncLan, and runCloudDbSync
                    failSecret = false;
                    const readOutbox = () => JSON.parse(localStorage.getItem('kw_sync_outbox_v1') || '{}');
                    const resetOutbox = () => {
                        const empty = JSON.stringify({
                            deleted_notes: [], card_reviews: [], attempts: [], review_logs: [],
                            concept_behavior_events: [], goals: [], plan_completions: [], prefs_dirty: false,
                        });
                        localStorage.setItem('kw_sync_outbox_v1', empty);
                        kvStore['kw_sync_outbox_v1'] = empty;
                    };

                    // 3A. runAccountSync race
                    resetOutbox();
                    await sm.registerOrLoginAccount({
                        action: 'login', username: 'alice', password: 'pw', endpoint: 'https://sync.example.com',
                    });
                    await sm.recordLocalCardReviewForSync('card-pre-acc', 3);
                    await sm.recordLocalAttemptForSync({ id: 'att-pre-acc', question_id: 'q1', answer: 'A', correct: true });
                    await sm.recordLocalDeletedNoteForSync('pre-acc.md');
                    await sm.recordLocalGoalForSync({ id: 'goal-unsent-acc', title: 'Unsent Goal' });
                    await sm.saveLocalUserPreferencesForSync({ appearance: { theme: 'dark' } });
                    let accAuthHeader = '';
                    window.fetch = async (url, init) => {
                        const u = String(url || '');
                        if (u.includes('/api/sync/account/sync')) {
                            accAuthHeader = (init?.headers && (init.headers.Authorization || init.headers.authorization)) || '';
                            // Simulate user actions occurring WHILE sync HTTP request is in flight!
                            await sm.recordLocalCardReviewForSync('card-inflight-acc', 4);
                            await sm.recordLocalAttemptForSync({ id: 'att-inflight-acc', question_id: 'q2', answer: 'B', correct: false });
                            await sm.recordLocalDeletedNoteForSync('inflight-acc.md');
                            return new Response(
                                JSON.stringify({ ok: true, revision: 4, bundle: { notes: [], learn: {} }, conflicts: [] }),
                                { status: 200, headers: { 'Content-Type': 'application/json' } }
                            );
                        }
                        return origFetch(url, init);
                    };
                    await sm.runAccountSync();
                    const obAfterAcc = readOutbox();

                    // 3B. connectAndSyncLan race (legacy lan-sync path via 404 on pair/exchange)
                    resetOutbox();
                    await sm.recordLocalCardReviewForSync('card-pre-lan', 3);
                    await sm.recordLocalAttemptForSync({ id: 'att-pre-lan', question_id: 'q1', answer: 'A', correct: true });
                    await sm.recordLocalDeletedNoteForSync('pre-lan.md');
                    await sm.recordLocalGoalForSync({ id: 'goal-pre-lan', title: 'Pre LAN Goal' });
                    await sm.saveLocalUserPreferencesForSync({ appearance: { theme: 'dark' } });
                    window.fetch = async (url, init) => {
                        const u = String(url || '');
                        if (u.includes('/api/sync/ping') || u.includes('/api/health')) {
                            return new Response(
                                JSON.stringify({ ok: true, app: 'knowweave', server_name: 'TestPC', lan_urls: [] }),
                                { status: 200, headers: { 'Content-Type': 'application/json' } }
                            );
                        }
                        if (u.includes('/api/sync/pair/exchange')) {
                            return new Response(JSON.stringify({ detail: 'not found' }), { status: 404, headers: { 'Content-Type': 'application/json' } });
                        }
                        if (u.includes('/api/sync/lan-sync')) {
                            await sm.recordLocalCardReviewForSync('card-inflight-lan', 4);
                            await sm.recordLocalAttemptForSync({ id: 'att-inflight-lan', question_id: 'q2', answer: 'B', correct: false });
                            await sm.recordLocalDeletedNoteForSync('inflight-lan.md');
                            await sm.recordLocalGoalForSync({ id: 'goal-inflight-lan', title: 'Inflight LAN Goal' });
                            return new Response(
                                JSON.stringify({ ok: true, server_name: 'TestPC', bundle: { notes: [], learn: {} }, conflicts: [] }),
                                { status: 200, headers: { 'Content-Type': 'application/json' } }
                            );
                        }
                        return origFetch(url, init);
                    };
                    await sm.connectAndSyncLan('http://192.168.1.44:8765');
                    const obAfterLan = readOutbox();

                    // 3C. runCloudDbSync race (native mobile direct WebDAV pull + push)
                    resetOutbox();
                    apiMod.disconnectLanPeer();
                    sm.saveMobileCloudSyncConfig({
                        provider: 'webdav',
                        endpoint_url: 'https://dav.example.com/kw',
                        namespace: 'testns',
                        username: 'u',
                        secret: 'p',
                        encrypt_envelope: false,
                    });
                    await sm.recordLocalCardReviewForSync('card-pre-cloud', 3);
                    await sm.recordLocalAttemptForSync({ id: 'att-pre-cloud', question_id: 'q1', answer: 'A', correct: true });
                    await sm.recordLocalDeletedNoteForSync('pre-cloud.md');
                    await sm.recordLocalGoalForSync({ id: 'goal-pre-cloud', title: 'Pre Cloud Goal' });
                    await sm.saveLocalUserPreferencesForSync({ appearance: { theme: 'light' } });
                    window.fetch = async (url, init) => {
                        const u = String(url || '');
                        if (u.includes('dav.example.com') && (init?.method || 'GET').toUpperCase() === 'GET') {
                            return new Response('', { status: 404 });
                        }
                        if (u.includes('dav.example.com') && (init?.method || '').toUpperCase() === 'PUT') {
                            await sm.recordLocalCardReviewForSync('card-inflight-cloud', 4);
                            await sm.recordLocalAttemptForSync({ id: 'att-inflight-cloud', question_id: 'q2', answer: 'B', correct: false });
                            await sm.recordLocalDeletedNoteForSync('inflight-cloud.md');
                            await sm.recordLocalGoalForSync({ id: 'goal-inflight-cloud', title: 'Inflight Cloud Goal' });
                            return new Response('ok', { status: 200 });
                        }
                        return origFetch(url, init);
                    };
                    await sm.runCloudDbSync('both');
                    const obAfterCloud = readOutbox();

                    return {
                        secretSaved,
                        lsMetaAfterLogin,
                        kvMetaAfterLogin,
                        statusTokenAfterLogin,
                        secretAfterLogout,
                        statusTokenAfterLogout,
                        aeadThrew,
                        orphanedAeadMeta,
                        partialAeadThrew,
                        preservedPriorKey,
                        devTokThrew,
                        loginThrewOnKeystoreFail,
                        metaUsernameAfterFailedLogin: metaAfterFailedLogin.username || '',
                        directProvThrew,
                        providersAfterFailLen: providersAfterFail.length,
                        accAuthHeader,
                        obAfterAcc,
                        obAfterLan,
                        obAfterCloud,
                    };
                } finally {
                    window.fetch = origFetch;
                    delete window.Capacitor;
                    delete window.KnowWeaveNative;
                }
            }"""
        )

        # 1) syncToken secret isolation
        assert res["secretSaved"] == "tok-secret-xyz", f"syncToken must be persisted via nativeSecretSet('sync_account_token'): {res}"
        assert "tok-secret-xyz" not in res["lsMetaAfterLogin"], f"Plaintext syncToken leaked into localStorage meta: {res['lsMetaAfterLogin']}"
        assert "tok-secret-xyz" not in res["kvMetaAfterLogin"], f"Plaintext syncToken leaked into native SharedPreferences meta: {res['kvMetaAfterLogin']}"
        assert "legacy-plain-leak" not in res["lsMetaAfterLogin"], f"Legacy meta.syncToken was not stripped by saveMeta: {res['lsMetaAfterLogin']}"
        assert res["statusTokenAfterLogin"] == "tok-secret-xyz"
        assert res["secretAfterLogout"] == "" and res["statusTokenAfterLogout"] == "", f"logoutSyncAccount must clear sync_account_token: {res}"
        assert res["accAuthHeader"] == "Bearer tok-secret-xyz", f"runAccountSync must read syncToken from nativeSecretGet: {res['accAuthHeader']}"

        # 2) KeyStore fail-closed boolean checks
        assert res["aeadThrew"] is True, "savePeerAeadSession must abort/throw when nativeSecretSet returns false"
        assert "host-1" not in res["orphanedAeadMeta"], f"savePeerAeadSession persisted orphaned metadata on KeyStore failure: {res['orphanedAeadMeta']}"
        assert res["partialAeadThrew"] is True, "Partial failure on 2nd key must abort savePeerAeadSession"
        assert res["preservedPriorKey"] == "PRIOR_VALID_KEY", (
            f"Transient failure MUST NOT wipe pre-existing valid encrypted key! Got {res['preservedPriorKey']!r}"
        )
        assert res["devTokThrew"] is True, "savePeerDeviceToken must abort/throw when nativeSecretSet returns false"
        assert res["loginThrewOnKeystoreFail"] is True, "registerOrLoginAccount must abort/throw when nativeSecretSet returns false"
        assert res["metaUsernameAfterFailedLogin"] == "", f"registerOrLoginAccount persisted orphaned username on KeyStore failure: {res['metaUsernameAfterFailedLogin']!r}"
        assert res["directProvThrew"] is True, "saveDirectProvider must throw when saveProviderSecretKey returns false"
        assert res["providersAfterFailLen"] == 0, f"saveDirectProvider persisted broken provider metadata on KeyStore failure: {res}"

        # 3) Outbox in-flight race across all 3 sync paths
        for label, ob, suffix in (
            ("runAccountSync", res["obAfterAcc"], "acc"),
            ("connectAndSyncLan", res["obAfterLan"], "lan"),
            ("runCloudDbSync", res["obAfterCloud"], "cloud"),
        ):
            cr_cards = [x["card_id"] for x in ob.get("card_reviews", [])]
            att_ids = [x["id"] for x in ob.get("attempts", [])]
            del_paths = [x["path"] for x in ob.get("deleted_notes", [])]
            assert f"card-pre-{suffix}" not in cr_cards, f"{label} failed to flush pre-sync card review: {ob}"
            assert f"att-pre-{suffix}" not in att_ids, f"{label} failed to flush pre-sync attempt: {ob}"
            assert f"pre-{suffix}.md" not in del_paths, f"{label} failed to flush pre-sync delete: {ob}"
            assert f"card-inflight-{suffix}" in cr_cards, f"{label} WIPED in-flight card review created during sync! {ob}"
            assert f"att-inflight-{suffix}" in att_ids, f"{label} WIPED in-flight attempt created during sync! {ob}"
            assert f"inflight-{suffix}.md" in del_paths, f"{label} WIPED in-flight deleted note created during sync! {ob}"
        # runAccountSync does NOT transmit goals/prefs_dirty on mobile -> must NOT flush unsent goals or prefs_dirty
        assert any(g.get("id") == "goal-unsent-acc" for g in res["obAfterAcc"].get("goals", [])), (
            f"runAccountSync flushed unsent local goals: {res['obAfterAcc']}"
        )
        assert res["obAfterAcc"].get("prefs_dirty") is True, (
            f"runAccountSync flushed unsent prefs_dirty: {res['obAfterAcc']}"
        )
        # connectAndSyncLan & runCloudDbSync DO transmit goals & prefs_dirty -> MUST flush pre-sync ones while preserving in-flight ones
        for label, ob, suffix in (
            ("connectAndSyncLan", res["obAfterLan"], "lan"),
            ("runCloudDbSync", res["obAfterCloud"], "cloud"),
        ):
            goal_ids = [g.get("id") for g in ob.get("goals", [])]
            assert f"goal-pre-{suffix}" not in goal_ids, f"{label} left pre-sync goal stuck in outbox: {ob}"
            assert f"goal-inflight-{suffix}" in goal_ids, f"{label} dropped in-flight goal: {ob}"
            assert ob.get("prefs_dirty") is False, f"{label} left pre-sync prefs_dirty stuck true: {ob}"
    finally:
        ctx.close()


def test_slice4_mobile_legibility_floor_13px_and_canonical_7_destinations(live_browser):
    """Seam C2-4: Default mobile ≡ drawer #mainNav AND opt-in spiro petals + mini-store tabs enforce DESIGN.md 13px legibility floor, canonical 7 EN destinations ('Practice', not 'Quiz'), and zero clipping/overflow at both 390x844 and 360x780."""
    browser, base_url = live_browser
    expected_labels = ["Today", "Chat", "Notes", "Graph", "Practice", "Courses", "Settings"]

    for vw, vh in ((390, 844), (360, 780)):
        ctx = browser.new_context(viewport={"width": vw, "height": vh}, locale="en-US")
        page = ctx.new_page()
        try:
            # Part A: Default Scheme 2 (floating_ball=false) -> #mainNav drawer carries canonical 7 EN labels >= 13px
            r_off = page.request.put(
                f"{base_url}/api/system/preferences",
                data={"interaction": {"floating_ball": False}},
            )
            assert r_off.ok
            page.goto(f"{base_url}/?lang=en", wait_until="networkidle")
            page.wait_for_selector("#shell", state="visible", timeout=10000)
            if page.locator("#btnObSkip").is_visible():
                page.click("#btnObSkip")
                page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

            menu_btn = page.locator(".kw-mob-menu-btn >> visible=true").first
            menu_btn.wait_for(state="visible", timeout=8000)
            menu_btn.click()
            page.wait_for_selector("#sidebar.mob-open", state="visible", timeout=8000)
            page.wait_for_timeout(200)

            drawer_audit = page.evaluate(
                """() => {
                    const items = Array.from(document.querySelectorAll('#sidebar.mob-open #mainNav button[data-view]')).map((btn) => {
                        const lbl = btn.querySelector('.nav-lbl') || btn;
                        const r = btn.getBoundingClientRect();
                        return {
                            view: btn.dataset.view,
                            text: (lbl.textContent || '').trim(),
                            fontSize: parseFloat(getComputedStyle(lbl).fontSize),
                            clipped: lbl.scrollWidth > lbl.clientWidth + 1,
                            left: Math.round(r.left),
                            right: Math.round(r.right),
                        };
                    });
                    const ballRoot = document.querySelector('.spiro-float-root');
                    const ballHidden = !ballRoot || ballRoot.classList.contains('is-hidden') || getComputedStyle(ballRoot).visibility === 'hidden' || getComputedStyle(ballRoot).pointerEvents === 'none';
                    return { items, ballHidden };
                }"""
            )
            assert drawer_audit["ballHidden"], f"Viewport {vw}x{vh}: floating ball must default hidden"
            drawer_labels = [it["text"] for it in drawer_audit["items"]]
            assert drawer_labels == expected_labels, f"Viewport {vw}x{vh}: expected canonical 7 EN drawer labels {expected_labels}, got {drawer_labels}"
            assert "Quiz" not in drawer_labels
            for it in drawer_audit["items"]:
                assert it["fontSize"] >= 13.0, f"Viewport {vw}x{vh}: drawer item {it['view']} fontSize < 13px: {it}"
                assert not it["clipped"], f"Viewport {vw}x{vh}: drawer item {it['view']} text clipped: {it}"
                assert it["left"] >= 0 and it["right"] <= vw, f"Viewport {vw}x{vh}: drawer item {it['view']} overflows viewport: {it}"

            # Part B: Explicitly enable optional floating_ball=true -> verify all 7 EN spiro petals >= 13px and zero clipping
            r_on = page.request.put(
                f"{base_url}/api/system/preferences",
                data={"interaction": {"floating_ball": True}},
            )
            assert r_on.ok
            # Clear localStorage cache from Part A so reload cleanly hydrates server interaction.floating_ball=true
            page.evaluate("() => localStorage.clear()")
            page.goto(f"{base_url}/?lang=en", wait_until="networkidle")
            page.wait_for_selector("#spiroCoreHit", state="visible", timeout=10000)
            if page.locator("#btnObSkip").is_visible():
                page.click("#btnObSkip")
                page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

            page.click("#spiroCoreHit")
            page.wait_for_timeout(320)

            audit = page.evaluate(
                """async () => {
                    const { StoreController } = await import('/assets/js/store_view.js?v=84');
                    const tmpStore = Object.create(StoreController.prototype);
                    tmpStore._ensureScopedStyles();

                    const petals = Array.from(document.querySelectorAll('.spiro-dial-item')).map((btn) => {
                        const lbl = btn.querySelector('.dial-lbl-short');
                        const r = btn.getBoundingClientRect();
                        return {
                            id: btn.dataset.dialId,
                            text: lbl ? lbl.textContent.trim() : '',
                            fontSize: lbl ? parseFloat(getComputedStyle(lbl).fontSize) : 0,
                            clipped: lbl ? (lbl.scrollWidth > lbl.clientWidth + 1) : false,
                            left: Math.round(r.left),
                            right: Math.round(r.right),
                        };
                    });

                    // Probe computed font-size of all 6 mobile mini-store toolbar tabs
                    const probe = document.createElement('div');
                    probe.className = 'kw-mini-store-host';
                    probe.innerHTML = '<div class="kw-mini-store-panel"><div class="kw-mini-store-toolbar"><div class="kw-store-tabs"><button type="button">All</button><button type="button">Quiz</button><button type="button">Code</button><button type="button">Notes</button><button type="button">Links</button><button type="button">Saved</button></div></div></div>';
                    document.body.appendChild(probe);
                    const storeTabFs = Math.min(...Array.from(probe.querySelectorAll('.kw-store-tabs > button')).map((b) => parseFloat(getComputedStyle(b).fontSize)));
                    probe.remove();

                    return { petals, storeTabFs };
                }"""
            )

            labels = [p["text"] for p in audit["petals"]]
            assert labels == expected_labels, f"Viewport {vw}x{vh}: expected canonical 7 EN labels {expected_labels}, got {labels}"
            assert "Quiz" not in labels, f"Divergent 'Quiz' label found on {vw}x{vh}: {labels}"
            for p in audit["petals"]:
                assert p["fontSize"] >= 13.0, f"Viewport {vw}x{vh}: petal {p['id']} fontSize < 13px: {p}"
                assert not p["clipped"], f"Viewport {vw}x{vh}: petal {p['id']} text clipped: {p}"
                assert p["left"] >= 0 and p["right"] <= vw, f"Viewport {vw}x{vh}: petal {p['id']} overflows viewport: {p}"
            assert audit["storeTabFs"] >= 13.0, f"Viewport {vw}x{vh}: mini-store mobile tab fontSize < 13px: {audit['storeTabFs']}"
        finally:
            page.request.put(
                f"{base_url}/api/system/preferences",
                data={"interaction": {"floating_ball": False}},
            )
            ctx.close()


def test_slice5_windows_native_loopback_url_and_download_only_script(tmp_path):
    """Seam C2-5: launcher.cs compiles with csc.exe and strictly restricts --url to loopback hosts at runtime; build_desktop.ps1 supports -DownloadOnly exiting 0 without compiling the desktop exe."""
    import json
    import shutil
    import subprocess
    from tests.test_release_packaging_and_four_layer_gate import _find_webview2_dir

    native_dir = WT_ROOT / "backend" / "native"
    csc = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
    assert csc.is_file(), f"Missing .NET Framework compiler: {csc}"
    wv2_dir = _find_webview2_dir()
    assert wv2_dir is not None, "Missing cached backend/native/webview2 DLLs"

    # 1) Compile launcher.cs cleanly and execute runtime reflection harness against Program.ParseArgs("--url", ...)
    launcher_exe = tmp_path / "launcher_c2.exe"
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

    # Runtime probe via reflection against compiled launcher_c2.exe
    probe_cs = tmp_path / "probe_url.cs"
    probe_cs.write_text(
        r"""
using System;
using System.Collections.Generic;
using System.Reflection;
using System.Web.Script.Serialization;

public static class Probe {
    public static int Main(string[] args) {
        var asm = Assembly.LoadFrom(args[0]);
        var progType = asm.GetType("KnowWeaveLauncher.Program", true);
        var parseArgs = progType.GetMethod("ParseArgs", BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public);
        var cases = new[] {
            "https://evil.example/",
            "http://169.254.169.254/latest/meta-data/",
            "http://192.168.1.5:8765/",
            "http://localhost.evil.example:8765/",
            "http://localhost@evil.example:8765/",
            "http://127.0.0.1:18765",
            "http://localhost:8765/",
            "http://[::1]:8765/"
        };
        var results = new Dictionary<string, string>();
        foreach (var c in cases) {
            var opts = parseArgs.Invoke(null, new object[] { new[] { "--url", c } });
            var field = opts.GetType().GetField("ExplicitUrl");
            results[c] = (string)field.GetValue(opts);
        }
        Console.WriteLine(new JavaScriptSerializer().Serialize(results));
        return 0;
    }
}
""",
        encoding="utf-8",
    )
    probe_exe = tmp_path / "probe_url.exe"
    res_p_compile = subprocess.run(
        [
            str(csc),
            "/nologo",
            "/utf8output",
            "/target:exe",
            "/platform:x64",
            f"/out:{probe_exe}",
            "/r:System.dll",
            "/r:System.Web.Extensions.dll",
            str(probe_cs),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_p_compile.returncode == 0, f"probe compile failed:\n{res_p_compile.stdout}\n{res_p_compile.stderr}"
    res_p_run = subprocess.run(
        [str(probe_exe), str(launcher_exe)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert res_p_run.returncode == 0, f"probe execution failed:\n{res_p_run.stdout}\n{res_p_run.stderr}"
    parsed_urls = json.loads(res_p_run.stdout.strip())

    for blocked in (
        "https://evil.example/",
        "http://169.254.169.254/latest/meta-data/",
        "http://192.168.1.5:8765/",
        "http://localhost.evil.example:8765/",
        "http://localhost@evil.example:8765/",
    ):
        assert parsed_urls[blocked] is None, f"launcher.cs --url MUST reject non-loopback URL {blocked!r}, got {parsed_urls[blocked]!r}"

    for allowed in (
        "http://127.0.0.1:18765",
        "http://localhost:8765/",
        "http://[::1]:8765/",
    ):
        assert parsed_urls[allowed] == allowed, f"launcher.cs --url MUST accept loopback URL {allowed!r}, got {parsed_urls[allowed]!r}"

    # 2) build_desktop.ps1 -DownloadOnly exits 0 cleanly without compiling desktop exe
    build_src = (native_dir / "build_desktop.ps1").read_text(encoding="utf-8")
    assert "[switch]$DownloadOnly" in build_src, "build_desktop.ps1 must declare [switch]$DownloadOnly parameter"

    sandbox_root = tmp_path / "sandbox_build"
    sandbox_native = sandbox_root / "backend" / "native"
    sandbox_wv2 = sandbox_native / "webview2"
    sandbox_wv2.mkdir(parents=True)
    shutil.copy2(native_dir / "build_desktop.ps1", sandbox_native / "build_desktop.ps1")
    for dll_name in ("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll"):
        shutil.copy2(wv2_dir / dll_name, sandbox_wv2 / dll_name)

    res_ps = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(sandbox_native / "build_desktop.ps1"),
            "-DownloadOnly",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert res_ps.returncode == 0, f"build_desktop.ps1 -DownloadOnly failed:\n{res_ps.stdout}\n{res_ps.stderr}"
    for dll_name in ("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll"):
        assert (sandbox_wv2 / dll_name).is_file(), f"Missing extracted WebView2 DLL: {dll_name}"
    assert not (sandbox_root / "知络 KnowWeave.exe").exists(), "build_desktop.ps1 -DownloadOnly must NOT compile desktop exe"




