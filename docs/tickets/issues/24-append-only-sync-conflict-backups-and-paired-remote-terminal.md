# 24: 双端离线流水无损合并、笔记冲突备份副本与配对远程终端（白名单调参 + 防爆沙箱代跑）

**What to build:** 兑现“双端断网各干各的、重连一字不丢”与“配对后秒变远程小遥控”——手机和电脑离线期间各自产生的做题记录、闪卡复习与学习日志在重连时逐条合并累加，手动标定的概念掌握度听最近那次操作；万一两端同时离线修改了同一篇笔记，保留新版的同时必定另存一份完整冲突备份副本提醒用户从容合并，绝不覆盖丢字；完成扫码配对后的手机作为配对远程终端（`Paired Remote Terminal`），可直接通过加密信封帮家里电脑修改白名单常用设置、点一下触发电脑在隔离防爆测试箱内代跑教学代码并传回运行结果，但永远看不见电脑里的明文云端密钥，也绝无权限抹库或执行沙箱外系统命令。

**Blocked by:** 09: 概念掌握度双轨状态机（双证据从严 + 用户手标掌握 + 错题温和回落）与清爽知识网, 14: 分步白板去锁多能力协奏、对话忠实逻辑链与聊天内嵌可运行代码题, 23: 同 Wi-Fi mDNS 自动发现、扫码安全配对与应用层 AEAD 端到端加密信封

**Status:** resolved

- [x] 模拟手机与电脑断网各自产生做题、闪卡复习与手标掌握度后执行双向同步：学习行为流水完整取并集零丢失，同一概念的手标掌握度按最新操作时间戳收敛；模拟两端基于同一基准版本并发修改同一篇笔记，同步后保留较新正文并在同目录自动生成完整保留另一方全文的 `.conflict-<device>-<timestamp>.md` 备份副本（冲突副本不重复污染公用检索索引）。
- [x] 已配对手机经加密信封调整白名单配置项及触发防爆沙箱教学代码检查均成功返回结果；同一已配对手机尝试读取电脑端明文 API 密钥、调用全量抹库重置、导入覆盖整库、修改 MCP 宿主命令或触碰沙箱外文件时 100% 返回 `403`。

## Comments

### Implementation & Verification Evidence (`feat/ticket-24`)
- **Public Seams Locked & Implemented:**
  - Append-only lossless union & LWW manual mastery convergence: `backend/app/api/sync.py` (`_build_sync_bundle`, `_merge_attempts`, `_merge_review_logs`, `_recompute_card_fsrs_from_logs`, `_merge_concept_behavior_events`, `_recompute_concept_mastery_from_events`, `_merge_plans`, `_merge_notes_into_store`, `_merge_full_bundle_into_db`, `_merge_chat_sessions` with Ticket 15 `summary`/`meta` propagation, `GET /api/sync/conflicts`, `POST /api/sync/resolve-conflict` with `keep_as_note`).
  - Hardened Paired Remote Terminal sandbox & whitelisted preferences: `backend/app/harness/code_runner.py` (`REMOTE_ALLOWED_LANGUAGES = {"python", "javascript", "typescript", "sql"}`, `RemoteSandboxViolationError`, `run_remote_code_sandbox` with closure-isolated Python `sys.addaudithook` + zero write opens + separate launcher dir, Node >= 22 C++ `--permission` + `--disallow-code-generation-from-strings` + `_kw_node_guard.cjs` + native `--experimental-strip-types`, SQLite memory authorizer, fail-closed `403` for native compilers & shells) and `backend/app/api/sync.py` (`_apply_remote_whitelisted_prefs_patch` with `AppPreferencesSchema` validation, mixed privileged key `403`, and `interaction.confirm_note_write` -> `tool_policies` sync).
  - Frontend sync & Paired Remote Terminal UI: `frontend/js/sync_manager.js` (`mergeBundlesClientSide` ADR-0002 `wrong_debt`/`debt_cleared` replay, serialized `_postEncryptedEnvelope`, deduplicated `getPendingOutboxCount`, `hasPairedRemoteTerminal`, `getRemoteDesktopPreferences`, `patchRemoteDesktopPreferences`, `runRemoteSandboxedCodeCheck`), `frontend/js/studio_sync_panel.js` (`#syncConflictPanel` unambiguous conflict controls, `#syncRemoteTerminalCard`, responsive `390px` `#syncDeviceList` chips), `frontend/js/code_ide.js` (paired AEAD remote sandbox execution & runtime badges).
- **Automated Tests & Static Gates:**
  - `pytest` (8 suites, 50/50 passed in 12.00s):
    `$env:PYTHONPATH="<WT_DIR>\backend"; $env:KW_TESTING="1"; $env:NO_PROXY="127.0.0.1,localhost"; backend\.venv\Scripts\python.exe -m pytest backend/tests/test_sync_append_only_conflicts_and_remote_terminal.py backend/tests/test_sync_pairing_and_aead.py backend/tests/test_ssrf_fail_closed.py backend/tests/test_dual_track_mastery_and_graph.py backend/tests/test_stepboard_synergy_and_code_cards.py backend/tests/test_ddl_contract_and_roundtrip.py backend/tests/test_core.py backend/tests/test_privacy_dual_locks.py -v` -> **50 passed** (including all 8 TDD slices in `test_sync_append_only_conflicts_and_remote_terminal.py`).
  - `eval_suite`: `backend\.venv\Scripts\python.exe -m app.harness.eval_suite` -> **18/18 passed** (400ms).
  - `node --check` on `sync_manager.js`, `studio_sync_panel.js`, `code_ide.js` -> **PASS**; zero colorful Emoji & zero fake secrets hygiene check -> **HYGIENE_OK**.
- **Independent Dual-Viewport `/verify-knowweave` Acceptance (`t24-v2`):**
  - Proof artifacts: `.scratch/verify-knowweave/t24-v2/` (`live_api_proof.json`, `desktop.transcript.json`, `mobile.transcript.json`, `dom_audit.json`, `doctor.json`, `cleanup.json`, plus 9 desktop/mobile PNG screenshots and ARIA snapshots).
  - Live HTTP + Vault + Sandbox proof: **15/15 check groups PASS** (offline union merge + LWW manual mastery + idempotency, same-folder `.conflict-<device>-<ts>.md` with 0 FTS/list/manifest pollution, whitelisted AEAD prefs patch + mixed privileged key `403` + invalid `ui_skin` `422`, valid Python/JS/TS/SQL `200` `remote_hardened`, 12/12 adversarial sandbox escapes `403` with zero canary leak, 8/8 privileged endpoint hard wall `403`, zero raw LAN IP).
  - Desktop (`1440x900`): **36/36 steps PASS**, 0 console/page/HTTP errors, UI conflict resolution (`keep_both` -> promoted independent sibling note, `/api/sync/conflicts` -> `0`) persisted cleanly across reload.
  - Mobile (`390x844`): **19/19 steps PASS**, 0 console/page/HTTP errors, 0px horizontal overflow (`scrollWidth == clientWidth == 390`), visually verified clean chip wrapping with zero clipping. Cleanup verified (`kw_verify.py list` empty).
- **Independent Two-Axis Code Review (Round 2 Post-Hardening):**
  - **Standards:** PASS (0 Must-Fix blockers, lock table & hygiene clean).
  - **Spec:** PASS (100% of Ticket 24 acceptance bullets & cross-track Ticket 15 session `summary`/`meta` sync verified).
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-24` onto `main`; full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 139.69s (`372 passed` in pytest, `30/30` `eval_suite`, 174 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji). Ticket closed as `resolved`.

