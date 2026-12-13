# 11: 外部改盘热监听、窗口未保存脏草稿优先保护与 Obsidian 编码及公式兼容加固

**What to build:** 坚守“学习者在窗口里写的字比天大”——在笔记窗口写了一半还没点保存时，无论切去其他板块再切回来，还是同时用电脑上的外部笔记软件直接改了硬盘上的同一篇文件，系统无条件优先保住窗口里写到一半的草稿（切页自动暂存不丢字，撞上外部改盘时弹出改前改后对比提醒让本人挑选合并，绝不静默覆盖丢失心血）；同时无损识别外部非 UTF-8 编码笔记、让点击未建双链跟随当前笔记目录与界面语言，并补齐多货币符号 `$100-$200`、Shell 变量 `$HOME` 与化学式渲染边界。

**Blocked by:** 05: 私密目录与纯断网双独立闸门、Vault 统一隔离墙、DPAPI 凭据锁与 Fail-Closed SSRF

**Status:** resolved

- [x] 磁盘热监听采用经 Windows NTFS 原型验证的自写回声抑制与去重状态机（源自隔离原型实测结论：Windows 原子替换单次保存会连续派发 2 条文件系统事件）：
  ```python
  # Prototype-verified invariant (Windows NTFS watchfiles):
  # 1. Record app self-writes as self_writes[rel_path] = (content_sha256, monotonic_now + 2.0)
  #    and keep matching throughout the TTL window (never pop on first event).
  # 2. Deduplicate outbound external_note_changed notifications by (rel_path, disk_sha256).
  ```
  应用内点击保存笔记触发 `0` 次外部冲突弹窗；当窗口存在未保存修改（切换一级目的地再返回一字不丢）且外部编辑器修改硬盘同名文件时，`<=1s` 内仅弹出 `1` 次保留窗口草稿的对比选择弹窗。
- [x] 读取外部 GBK 或 UTF-16 编码 Markdown 文件不发生乱码替换写坏；点击未创建双链默认落在当前笔记所在目录并按当前界面语言排序；同一段落出现 `$100-$200` 或 `$HOME` 不误触发公式解析，化学式 `\ce{...}` 与裸 `\begin{aligned}` 正常渲染。

## Comments

- **Track C-Vault TDD + Independent Verification + Two-Axis Code Review Evidence (2026-12-13)**:
  - **Implemented Seams**:
    - `backend/app/vault/watcher.py` (`VaultWatcher`, 2.0s TTL `self_writes` without pop on 1st match, `(rel_path, disk_sha256)` dedup, strict `store.is_isolated_path` wall excluding `_private/`, `.conflict-`, `_memories/`, `_inbox/`, hidden paths).
    - `backend/app/vault/store.py` (`decode_markdown_bytes` lossless UTF-8 / UTF-8-BOM / GBK·GB18030 / UTF-16 LE·BE with & without BOM / UTF-32 BOM decoding without rewriting disk bytes; `read_note` returns `sha256` & `encoding`; self-write/self-delete hooks in `write_note`, `delete_note`, `rename_note`, `restore_from_trash`).
    - `backend/app/api/notes.py` (`GET /api/notes/events` SSE stream) & `backend/app/main.py` (lifespan watcher auto-enabled in live server and disabled under `KW_TESTING=1` unless `KW_VAULT_WATCH=1`).
    - `frontend/js/notes_view.js` & `frontend/js/notes_panels.js` (singleton `EventSource('/api/notes/events')`, `_lastExternalShaByPath` per-path dedup preserving external reverts, dirty-draft buffer + `body` sync across Primary Destination & mode switches, `#externalConflictModal` side-by-side comparison modal with `#btnExtKeepDraft` / `#btnExtSaveDiskCopy` / `#btnExtUseDisk`, `resolveWikilinkCreationTarget` same-folder default + relative path resolution, `sortNotesEntriesByLang` using `getUiLang()`).
    - `frontend/js/markdown.js` (token-aware inline `$` scanner rejecting `$100-$200` / `$5 and $10` / `$HOME` / `$PATH` / `$JAVA_HOME` / `$ANDROID_HOME`, built-in `\ce{...}` IUPAC chemistry macro expansion via `expandChemistryMacros`, bare `\begin{aligned}...\end{aligned}` support ordered after inline math so `$A=\begin{pmatrix}...\end{pmatrix}$` stays intact).
  - **Automated Tests & Gates**:
    - `node --check frontend/js/markdown.js frontend/js/notes_view.js frontend/js/notes_panels.js`: PASS (0 syntax errors).
    - Zero colorful Emoji scan (`U+1F300..U+1FAFF`, `U+1F1E6..U+1F1FF`): `0` hits; `frontend/js/i18n_phrases.js` untouched.
    - `PYTHONPATH=<WT>\backend KW_TESTING=1 python -m app.harness.eval_suite`: `18/18` passed (`1.0`, `504ms`).
    - `pytest` (`test_vault_watch_dirty_draft_and_obsidian.py` + `test_vault.py` + `test_privacy_dual_locks.py` + `test_clean_rag_and_v6_memory.py` + `test_dual_track_mastery_and_graph.py` + `test_stress_report_fixes.py` + `test_core.py`): **`65 passed`** (11 new Ticket 11 tests including real Windows NTFS `watchfiles.awatch`, ASGI SSE, Node ESM real bundled KaTeX 0.19.1, and frontend dirty-conflict guard).
  - **Independent Dual-Viewport `/verify-knowweave` Proof (`run_id=t11-v1`, `.scratch/verify-knowweave/t11-v1/`)**:
    - Desktop `1440x900` (`t11-desktop.transcript.json`): `ok: true`, `77/77` steps passed, `0` console/page/HTTP errors; real NTFS `os.replace` triggered `#externalConflictModal` in `205ms` (`equals: 1` before & after 500ms dedup wait), app self-save triggered `0` modals, GBK & BOM-less UTF-16-LE read losslessly with byte-identical disk SHA-256 (`t11-encoded-verify.json`), uncreated `[[新双链验证]]` created `数学/新双链验证.md`, KaTeX `.katex-error: 0` / `.kw-math-fallback: 0` across `$100-$200`, `Cost $100-$200 ($x=1$)`, `$HOME`/`$PATH`/`$JAVA_HOME`/`$ANDROID_HOME`, `$A=\begin{pmatrix}...\end{pmatrix}$`, `\ce{...}`, and bare `\begin{aligned}`.
    - Mobile `390x844` (`t11-mobile.transcript.json`): `ok: true`, `43/43` steps passed, `0` console/page/HTTP errors; Spiro dial `notes -> daily -> notes` preserved unsaved draft verbatim, real NTFS `os.replace` triggered `#externalConflictModal` in `202ms` (`equals: 1`), `#btnExtKeepDraft` preserved draft cleanly.
    - Cleanup verified via `kw_verify.py cleanup --run-id t11-v1` + `list` (`instances: []`).
  - **Two-Axis Code Review**: Standards + Spec reviews executed in parallel subagents; all genuine defects fixed (worker-thread queue guard, case-insensitive external delete, `_lastExternalShaByPath` revert tracking, >256KB async note-switch race guard, desktop studio-overlay pending conflict flush, inline `\begin{...}` ordering, underscored `$JAVA_HOME` & parenthesized currency guards, relative `./`/`../` lookup, DESIGN.md `13px`/`tabular-nums`/`--ink-3`/skin-token diff styles, `#btnExtSaveDiskCopy` double-click guard, shared `\ce` scanner & review-update helper) and re-verified on both pytest and live `/verify-knowweave`.
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-11` onto `main`; full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 81.30s (`319 passed` in pytest, 173 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.
