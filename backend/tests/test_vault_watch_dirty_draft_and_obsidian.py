"""Ticket 11: External file watch, self-write echo suppression, dirty draft protection & Obsidian compat."""
from __future__ import annotations

import pytest


# =====================================================================
# Slice 1: Lossless GBK (gb18030) and UTF-16 (BOM & BOM-less) decoding
# =====================================================================
@pytest.mark.parametrize(
    "filename,encoding,text",
    [
        (
            "外部/GBK笔记.md",
            "gb18030",
            "# 傅里叶变换（GBK）\n\n中文正交基与能量守恒，包含标点：，。！？\n",
        ),
        (
            "外部/UTF16_BOM笔记.md",
            "utf-16",
            "# 电磁学公式（UTF-16 BOM）\n\n麦克斯韦方程组与高斯定理。\n",
        ),
        (
            "外部/UTF16LE无BOM.md",
            "utf-16-le",
            "# 热力学定律（UTF-16-LE）\n\n熵增原理：dS >= dQ / T\n",
        ),
        (
            "外部/UTF16BE无BOM.md",
            "utf-16-be",
            "# 量子力学（UTF-16-BE）\n\n薛定谔方程与波函数归一化。\n",
        ),
        (
            "外部/UTF8_BOM笔记.md",
            "utf-8-sig",
            "---\ntitle: UTF8带BOM\n---\n# 正文\n\n保持首行 frontmatter 正常解析。\n",
        ),
    ],
)
def test_external_gbk_and_utf16_markdown_decode_losslessly_without_corrupting_disk(
    client, filename, encoding, text
):
    from app.vault import store

    raw_bytes = text.encode(encoding)
    disk_file = store.vault_root() / filename
    disk_file.parent.mkdir(parents=True, exist_ok=True)
    disk_file.write_bytes(raw_bytes)

    # Scan + read via store and HTTP API must decode losslessly with zero U+FFFD or NUL
    scan_res = store.scan(full=True)
    assert scan_res["added"] >= 1

    note = store.read_note(filename)
    assert note is not None
    assert "\ufffd" not in note["content"]
    assert "\x00" not in note["content"]
    assert note["content"] == text

    # HTTP seam /api/notes/read
    resp = client.get("/api/notes/read", params={"path": filename})
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["content"] == text
    assert "\ufffd" not in payload["content"]
    assert "\x00" not in payload["content"]
    assert payload.get("encoding")

    # Original file bytes on disk MUST remain completely untouched (never rewritten/corrupted)
    assert disk_file.read_bytes() == raw_bytes


# =====================================================================
# Slice 2: Windows NTFS VaultWatcher self-write suppression, dedup & privacy isolation
# =====================================================================
def test_watcher_self_write_ttl_does_not_pop_on_first_event_and_dedups_external():
    from app.vault import store, watcher

    watcher.reset_watcher()
    w = watcher.get_watcher()
    q = w.subscribe()
    try:
        # 1) App-internal write records self_write with TTL (2.0s); two NTFS FS events MUST emit 0 alerts
        store.write_note("数学/热监听状态机.md", "# 初始\n\n应用内保存内容。\n")
        full = store.vault_root() / "数学/热监听状态机.md"

        assert w.process_fs_path(full) is None
        assert w.process_fs_path(full) is None  # 2nd NTFS atomic-replace event MUST ALSO be suppressed!
        assert q.empty()

        # 2) External editor writes new content -> 2 consecutive NTFS FS events emit EXACTLY 1 event
        ext_bytes = "# 初始\n\n外部 Obsidian 改写第一版。\n".encode("utf-8")
        full.write_bytes(ext_bytes)

        ev1 = w.process_fs_path(full)
        ev2 = w.process_fs_path(full)
        assert ev1 is not None
        assert ev1["type"] == "external_note_changed"
        assert ev1["path"] == "数学/热监听状态机.md"
        assert "外部 Obsidian 改写第一版" in ev1["content"]
        assert ev2 is None  # deduplicated by (rel_path, disk_sha256)
        assert q.qsize() == 1
        assert q.get_nowait()["sha256"] == ev1["sha256"]

        # 3) External editor saves a second distinct revision -> emits 1 new event
        ext_bytes_2 = "# 初始\n\n外部 Obsidian 改写第二版。\n".encode("gb18030")
        full.write_bytes(ext_bytes_2)
        ev3 = w.process_fs_path(full)
        ev4 = w.process_fs_path(full)
        assert ev3 is not None
        assert ev3["sha256"] != ev1["sha256"]
        assert "外部 Obsidian 改写第二版" in ev3["content"]
        assert "\ufffd" not in ev3["content"]
        assert ev4 is None
        # Disk GBK bytes must remain untouched by watcher indexing
        assert full.read_bytes() == ext_bytes_2
        assert q.qsize() == 1
    finally:
        w.unsubscribe(q)
        watcher.reset_watcher()


def test_watcher_respects_privacy_and_isolation_wall():
    from app.vault import store, watcher

    watcher.reset_watcher()
    w = watcher.get_watcher()
    q = w.subscribe()
    try:
        isolated_rel_paths = [
            "_private/绝密笔记.md",
            "数学/傅里叶.conflict-20261213.md",
            "_memories/v6_mem.md",
            "_inbox/ai_draft.md",
            ".obsidian/workspace.md",
            "数学/.kw-temp.md",
        ]
        for rel in isolated_rel_paths:
            fp = store.vault_root() / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text("# secret\n\nisolated payload", encoding="utf-8")
            assert w.process_fs_path(fp) is None
        assert q.empty()
    finally:
        w.unsubscribe(q)
        watcher.reset_watcher()


def test_watcher_live_ntfs_watchfiles_self_write_zero_and_external_once():
    import asyncio
    import os
    import tempfile
    import time

    from app.vault import store, watcher

    async def _run():
        watcher.reset_watcher()
        w = watcher.get_watcher()
        q = w.subscribe()
        await w.start()
        try:
            # Give watchfiles a brief moment to arm the Windows directory handle
            await asyncio.sleep(0.15)

            # A) App-internal write (atomic replace on NTFS) -> MUST emit 0 external events
            store.write_note("数学/实时NTFS测试.md", "# 实时测试\n\n应用内写入版本 1。\n")
            await asyncio.sleep(0.45)
            assert q.empty(), f"App self-write leaked unexpected watcher events: {q.qsize()}"

            # B) Real external editor atomic replace on NTFS -> MUST emit EXACTLY 1 event in <= 1.0s
            full = store.vault_root() / "数学/实时NTFS测试.md"
            t0 = time.monotonic()
            fd, tmp = tempfile.mkstemp(dir=str(full.parent), prefix=".ext-", suffix=".tmp")
            with os.fdopen(fd, "wb") as f:
                f.write("# 实时测试\n\n外部编辑器原子替换版本 2。\n".encode("utf-8"))
            os.replace(tmp, full)

            ev = await asyncio.wait_for(q.get(), timeout=1.0)
            elapsed = time.monotonic() - t0
            assert elapsed <= 1.0
            assert ev["type"] == "external_note_changed"
            assert ev["path"] == "数学/实时NTFS测试.md"
            assert "外部编辑器原子替换版本 2" in ev["content"]

            # Wait briefly to prove the 2nd NTFS atomic-replace event was deduped (0 extra events)
            await asyncio.sleep(0.35)
            assert q.empty(), "Duplicate external_note_changed emitted for single atomic replace!"
        finally:
            w.unsubscribe(q)
            await w.stop()
            watcher.reset_watcher()

    asyncio.run(_run())


# =====================================================================
# Slice 3: HTTP SSE /api/notes/events & lifespan watcher control
# =====================================================================
def test_notes_events_sse_streams_external_change_and_respects_kw_testing(monkeypatch):
    import asyncio
    import json
    from app.main import app, lifespan
    from app.vault import store, watcher

    # 1) Default KW_TESTING=1 must NOT leak a running background watcher during TestClient lifespan
    async def _check_disabled_under_testing():
        watcher.reset_watcher()
        async with lifespan(app):
            assert watcher.get_watcher().running is False

    asyncio.run(_check_disabled_under_testing())

    # 2) Explicit KW_VAULT_WATCH=1 starts watcher in lifespan, streams SSE external_note_changed, and stops cleanly
    monkeypatch.setenv("KW_VAULT_WATCH", "1")

    async def _check_sse_live():
        watcher.reset_watcher()
        async with lifespan(app):
            assert watcher.get_watcher().running is True
            store.write_note("数学/SSE监听测试.md", "# 初始版本\n\n应用内保存。\n")
            await asyncio.sleep(0.2)

            disconnect_ev = asyncio.Event()
            sent_q: asyncio.Queue = asyncio.Queue()

            async def _receive():
                await disconnect_ev.wait()
                return {"type": "http.disconnect"}

            async def _send(message):
                await sent_q.put(message)

            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": "/api/notes/events",
                "raw_path": b"/api/notes/events",
                "query_string": b"",
                "headers": [(b"accept", b"text/event-stream")],
                "client": ("127.0.0.1", 50000),
                "server": ("127.0.0.1", 18888),
            }

            req_task = asyncio.create_task(app(scope, _receive, _send))
            try:
                start_msg = await asyncio.wait_for(sent_q.get(), timeout=1.5)
                assert start_msg["type"] == "http.response.start"
                assert start_msg["status"] == 200
                hdrs = {k.lower(): v.decode("latin1") for k, v in start_msg.get("headers", [])}
                assert "text/event-stream" in hdrs.get(b"content-type", "")

                ready_chunk = await asyncio.wait_for(sent_q.get(), timeout=1.5)
                ready_text = (ready_chunk.get("body") or b"").decode("utf-8")
                assert "event: ready" in ready_text

                # Trigger real external disk edit while SSE is connected
                full = store.vault_root() / "数学/SSE监听测试.md"
                full.write_text("# 初始版本\n\n外部编辑器通过 SSE 推送的新版。\n", encoding="utf-8")

                ev_payload = None
                deadline = asyncio.get_running_loop().time() + 1.5
                buf = ""
                while asyncio.get_running_loop().time() < deadline:
                    rem = max(0.05, deadline - asyncio.get_running_loop().time())
                    msg = await asyncio.wait_for(sent_q.get(), timeout=rem)
                    if msg.get("type") != "http.response.body":
                        continue
                    buf += (msg.get("body") or b"").decode("utf-8")
                    if "event: external_note_changed" in buf and "\n\n" in buf:
                        for block in buf.split("\n\n"):
                            if "event: external_note_changed" in block:
                                for ln in block.splitlines():
                                    if ln.startswith("data:"):
                                        ev_payload = json.loads(ln.split(":", 1)[1].strip())
                                        break
                        if ev_payload is not None:
                            break

                assert ev_payload is not None
                assert ev_payload["path"] == "数学/SSE监听测试.md"
                assert "外部编辑器通过 SSE 推送的新版" in (ev_payload.get("content") or "")
            finally:
                disconnect_ev.set()
                watcher.get_watcher().close_subscribers()
                await asyncio.wait_for(req_task, timeout=2.0)

        assert watcher.get_watcher().running is False

    asyncio.run(_check_sse_live())


# =====================================================================
# Slice 4: Markdown/KaTeX boundaries ($100-$200, $HOME, \ce{...}, bare \begin{aligned})
# =====================================================================
def _run_node_esm(script: str) -> str:
    import os
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent.parent
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ},
    )
    assert proc.returncode == 0, f"Node ESM failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return proc.stdout.strip()


def test_markdown_katex_boundaries_currency_shell_chemistry_and_bare_aligned():
    import json

    raw = _run_node_esm(
        r"""
        import { createRequire } from 'node:module';
        const req = createRequire(import.meta.url);
        const katex = req('./frontend/vendor/katex/katex.min.js');
        globalThis.addEventListener = () => {};
        globalThis.HTMLSelectElement = class {};
        globalThis.localStorage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
        globalThis.sessionStorage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
        globalThis.document = {
          compatMode: 'CSS1Compat',
          documentElement: { dataset: {} },
          body: null,
          addEventListener: () => {},
          removeEventListener: () => {},
          querySelectorAll: () => [],
          getElementById: () => null,
        };
        globalThis.window = {
          katex,
          document: globalThis.document,
          location: { search: '', href: 'http://localhost/' },
          innerWidth: 1440,
          innerHeight: 900,
          addEventListener: () => {},
          removeEventListener: () => {},
        };

        const { default: DOMPurify } = await import('./frontend/vendor/purify.es.mjs');
        if (typeof DOMPurify.sanitize !== 'function') {
          DOMPurify.sanitize = (html) => html;
        }
        const { renderMarkdown, renderInlineMath } = await import('./frontend/js/markdown.js');

        const cases = {
          currencyRange: renderMarkdown('预算在 $100-$200 之间，或者 $50 到 $80。'),
          currencyAnd: renderMarkdown('Items cost $5 and $10 respectively, or $19.99-$29.99.'),
          currencyWithMath: renderMarkdown('价格$100到$200，同时满足公式 $x^2 + y^2 = 1$。'),
          currencyInline: renderInlineMath('预算 $100-$200 与 $5 and $10'),
          shellVars: renderMarkdown('检查 $HOME 和 $PATH 环境变量，以及 $HOME/bin:$PATH。'),
          shellWithMath: renderMarkdown('在 $HOME 目录下推导 $E = mc^2$。'),
          shellInline: renderInlineMath('查看 $HOME 和 $PATH'),
          chemInline: renderMarkdown('反应式：$\\ce{H2O + CO2 -> H2CO3}$'),
          chemDisplay: renderMarkdown('$$\\ce{2H2 + O2 -> 2H2O}$$'),
          chemEquil: renderMarkdown('可逆电离：$\\ce{CH3COOH <=> CH3COO- + H+}$'),
          chemCondition: renderMarkdown('加热分解：$\\ce{CaCO3 ->[\\Delta] CaO + CO2 ^}$'),
          chemIonPrecip: renderMarkdown('沉淀反应：$\\ce{Fe^{2+} + 2OH^- -> Fe(OH)2 v}$'),
          chemBare: renderMarkdown('裸化学式：\\ce{H2O + CO2 -> H2CO3}'),
          bareAligned: renderMarkdown('推导如下：\n\n\\begin{aligned}\na &= b + c \\\\\nd &= e + f\n\\end{aligned}\n'),
          inlinePmatrix: renderMarkdown('单位矩阵：$A = \\begin{pmatrix}1 & 0 \\\\ 0 & 1\\end{pmatrix}$'),
          inlineAligned: renderMarkdown('行内对齐：$\\begin{aligned}a &= b\\end{aligned}$'),
          underscoredShell: renderMarkdown('Set $JAVA_HOME then $x=1$ and check $ANDROID_HOME'),
          parenCurrencyMath: renderMarkdown('Cost $100-$200 ($x=1$)'),
          codeAligned: renderMarkdown('```latex\n\\begin{aligned}\nx &= 1\n\\end{aligned}\n```'),
        };
        console.log(JSON.stringify(cases));
        """
    )
    out = json.loads(raw)

    # 1) Currency MUST NOT trigger false math parsing
    for key in ("currencyRange", "currencyAnd", "currencyInline"):
        html = out[key]
        assert "katex" not in html, f"{key} falsely triggered KaTeX: {html}"
        assert "kw-math-fallback" not in html, f"{key} falsely triggered math fallback: {html}"
    assert "$100-$200" in out["currencyRange"]
    assert "$50" in out["currencyRange"] and "$80" in out["currencyRange"]
    assert "$5 and $10" in out["currencyAnd"]
    assert "$19.99-$29.99" in out["currencyAnd"]
    assert "$100-$200" in out["currencyInline"] and "$5 and $10" in out["currencyInline"]

    # Currency + real math in same paragraph: currency stays text, math renders cleanly
    assert "$100" in out["currencyWithMath"] and "$200" in out["currencyWithMath"]
    assert 'class="katex"' in out["currencyWithMath"]
    assert "katex-error" not in out["currencyWithMath"]

    # 2) Shell variables MUST NOT trigger false math parsing or strip '$'
    for key in ("shellVars", "shellInline"):
        html = out[key]
        assert "katex" not in html, f"{key} falsely triggered KaTeX: {html}"
        assert "kw-math-fallback" not in html, f"{key} falsely triggered math fallback: {html}"
        assert "$HOME" in html and "$PATH" in html, f"{key} lost shell variable prefix: {html}"
    assert "$HOME/bin:$PATH" in out["shellVars"]
    assert "$HOME" in out["shellWithMath"]
    assert 'class="katex"' in out["shellWithMath"]
    assert "katex-error" not in out["shellWithMath"]

    # 3) Chemistry \ce{...} MUST render cleanly via KaTeX with zero error/fallback
    for key in ("chemInline", "chemDisplay", "chemEquil", "chemCondition", "chemIonPrecip", "chemBare"):
        html = out[key]
        assert 'class="katex"' in html, f"{key} did not render with KaTeX: {html}"
        assert "katex-error" not in html, f"{key} produced katex-error: {html}"
        assert "kw-math-fallback" not in html, f"{key} fell back instead of KaTeX: {html}"
        assert "\\ce{" not in html, f"{key} leaked raw \\ce{{}}: {html}"

    # 4) Bare \begin{aligned}...\end{aligned} renders cleanly; inline envs & fenced code stay intact
    assert 'class="math-display"' in out["bareAligned"]
    assert 'class="katex"' in out["bareAligned"]
    assert "katex-error" not in out["bareAligned"]
    assert "\\begin{aligned}" not in out["bareAligned"]
    assert "code-wrap" in out["codeAligned"] and 'class="math-display"' not in out["codeAligned"]

    # 5) Review regression edge cases: inline \begin{...}, underscored $JAVA_HOME/$ANDROID_HOME, paren currency
    for key in ("inlinePmatrix", "inlineAligned"):
        assert 'class="katex"' in out[key], f"{key} missing KaTeX: {out[key]}"
        assert "katex-error" not in out[key], f"{key} had katex-error: {out[key]}"
        assert "$" not in out[key], f"{key} leaked raw $: {out[key]}"
    assert "$JAVA_HOME" in out["underscoredShell"] and "$ANDROID_HOME" in out["underscoredShell"]
    assert 'class="katex"' in out["underscoredShell"] and "katex-error" not in out["underscoredShell"]
    assert "$100-$200" in out["parenCurrencyMath"]
    assert 'class="katex"' in out["parenCurrencyMath"] and "katex-error" not in out["parenCurrencyMath"]


# =====================================================================
# Slice 5: Wikilink same-folder default, UI-language locale sorting & dirty-draft conflict state
# =====================================================================
def test_wikilink_same_folder_default_locale_sort_and_dirty_conflict_guard():
    import json

    raw = _run_node_esm(
        r"""
        globalThis.addEventListener = () => {};
        globalThis.HTMLSelectElement = class {};
        const _ls = new Map();
        const _ss = new Map();
        globalThis.localStorage = {
          getItem: (k) => (_ls.has(k) ? _ls.get(k) : null),
          setItem: (k, v) => _ls.set(k, String(v)),
          removeItem: (k) => _ls.delete(k),
        };
        globalThis.sessionStorage = {
          getItem: (k) => (_ss.has(k) ? _ss.get(k) : null),
          setItem: (k, v) => _ss.set(k, String(v)),
          removeItem: (k) => _ss.delete(k),
        };
        globalThis.document = {
          compatMode: 'CSS1Compat',
          documentElement: { dataset: {}, lang: 'zh-CN' },
          body: null,
          addEventListener: () => {},
          removeEventListener: () => {},
          querySelectorAll: () => [],
          getElementById: () => null,
        };
        globalThis.window = {
          document: globalThis.document,
          location: { search: '', href: 'http://localhost/' },
          innerWidth: 1440,
          innerHeight: 900,
          addEventListener: () => {},
          removeEventListener: () => {},
        };

        const {
          resolveWikilinkCreationTarget,
          sortNotesEntriesByLang,
          NotesController,
        } = await import('./frontend/js/notes_view.js');

        // 1) Wikilink creation target defaults to current note's folder
        const sameFolder = resolveWikilinkCreationTarget('新双链', '数学/傅里叶级数.md', '学习笔记');
        const rootNote = resolveWikilinkCreationTarget('根目录双链', '独立笔记.md', '学习笔记');
        const noOpenNote = resolveWikilinkCreationTarget('孤立双链', '', '学习笔记');
        const explicitSub = resolveWikilinkCreationTarget('物理/电磁学', '数学/傅里叶级数.md', '学习笔记');
        const relSibling = resolveWikilinkCreationTarget('./同级推导', '数学/分析/微积分.md', '学习笔记');
        const relParent = resolveWikilinkCreationTarget('../代数/矩阵', '数学/分析/微积分.md', '学习笔记');

        // 2) Locale-aware sorting follows UI language (zh-CN vs en)
        const zhSorted = sortNotesEntriesByLang(
          [{ title: '笔记10' }, { title: '笔记2' }, { title: '阿尔法' }, { title: '贝塔' }],
          (x) => x.title,
          'zh-CN'
        ).map((x) => x.title);
        const enSorted = sortNotesEntriesByLang(
          [{ title: 'Topic 10' }, { title: 'Topic 2' }, { title: 'beta' }, { title: 'Alpha' }],
          (x) => x.title,
          'en'
        ).map((x) => x.title);

        // 3) Dirty draft conflict guard: dedups by (path, sha256) and never silently overwrites dirty draft
        const modalCalls = [];
        const ctrl = new NotesController({ currentView: 'notes' });
        ctrl.currentPath = '数学/傅里叶级数.md';
        ctrl.currentNote = {
          path: '数学/傅里叶级数.md',
          title: '傅里叶级数',
          content: '# 傅里叶级数\n\n我的未保存草稿内容',
          body: '# 傅里叶级数\n\n我的未保存草稿内容',
          _savedContent: '# 傅里叶级数\n\n原始内容',
          _hasUnsavedDraft: true,
          sha256: 'sha-orig',
        };
        ctrl.openExternalConflictModal = (ev, draftText) => {
          modalCalls.push({ path: ev.path, sha256: ev.sha256, draftText, diskContent: ev.content });
        };

        const extEv = {
          type: 'external_note_changed',
          path: '数学/傅里叶级数.md',
          sha256: 'sha-ext-v2',
          content: '# 傅里叶级数\n\n外部修改新版',
        };
        await ctrl._handleExternalNoteChanged(extEv);
        await ctrl._handleExternalNoteChanged(extEv); // duplicate same (path, sha256)
        // Reverting back to an earlier revision sha-orig MUST trigger a fresh notification (not dropped!)
        const revertEv = {
          type: 'external_note_changed',
          path: '数学/傅里叶级数.md',
          sha256: 'sha-orig',
          content: '# 傅里叶级数\n\n外部回退到最初版本',
        };
        await ctrl._handleExternalNoteChanged(revertEv);

        console.log(JSON.stringify({
          sameFolder,
          rootNote,
          noOpenNote,
          explicitSub,
          relSibling,
          relParent,
          zhSorted,
          enSorted,
          modalCalls,
          draftAfterExternal: ctrl.currentNote.content,
        }));
        """
    )
    out = json.loads(raw)

    assert out["sameFolder"] == {"title": "新双链", "folder": "数学"}
    assert out["rootNote"] == {"title": "根目录双链", "folder": ""}
    assert out["noOpenNote"] == {"title": "孤立双链", "folder": "学习笔记"}
    assert out["explicitSub"] == {"title": "电磁学", "folder": "物理"}
    assert out["relSibling"] == {"title": "同级推导", "folder": "数学/分析"}
    assert out["relParent"] == {"title": "矩阵", "folder": "数学/代数"}

    # Numeric + locale sorting
    assert out["zhSorted"].index("笔记2") < out["zhSorted"].index("笔记10")
    assert out["enSorted"] == ["Alpha", "beta", "Topic 2", "Topic 10"]

    # Dirty draft preserved: duplicate (path, sha-ext-v2) deduped to 1, and revert to sha-orig triggers 2nd
    assert len(out["modalCalls"]) == 2
    assert [m["sha256"] for m in out["modalCalls"]] == ["sha-ext-v2", "sha-orig"]
    assert out["draftAfterExternal"] == "# 傅里叶级数\n\n我的未保存草稿内容"




