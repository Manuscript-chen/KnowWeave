# 15: 计划状态机（Plan State）末尾断点锚点接线与 Harness 离线评测集扩充

**What to build:** 为复杂长周期学习或实战任务装上不打扰人的“断点进度条”——平时随口一两句轻巧问答时，计划状态机（`Plan State`）完全隐身，不拖慢首字响应也不多烧半点缓存额度；只有当学习者让导师带着推进 3 步以上的多步骤大任务（如系统啃完整章、带做综合实战）时，对话顶部才挂出一条可自由收折的任务进度清单，哪怕中途退出软件、跨好几天回来、触发长对话自动精简压缩、或者换用手机接手，系统依然清楚记得刚才走到哪一步、接下来干什么；同时接通超长工具输出溢写保护与全场景只读边界，并将离线确定性评测集扩充至 28 项以上。

**Blocked by:** 14: 分步白板去锁多能力协奏、对话忠实逻辑链与聊天内嵌可运行代码题

**Status:** resolved

- [x] 单轮或 1–2 步轻巧问答时计划状态机保持隐身不渲染；3 步及以上复杂任务激活顶部可折叠进度清单，且状态锚点严格挂载于会话流末尾检查点——跨多轮更新进度及执行上下文压缩前后，会话冻结静态系统前缀的 SHA-256 哈希保持 100% 不变（零缓存击穿）。
- [x] 中途关闭重开会话或跨设备同步拉取该会话后，断点进度条精确还原已完成步骤、当前焦点步骤与待办步骤；超长工具返回自动溢写存盘并按 `spill_id` 分段按需读取不断尾；精读等只读教学场景物理阻断一切写盘工具。
- [x] Agent Harness 离线确定性评测集用例数扩充至 `>= 28` 项（新增断点续跑、白板多技能融合、前缀哈希零偏移、草稿箱拦截等专项断言）并 100% 通过。

## Comments

### Verification & Acceptance Evidence (`feat/ticket-15`)
- **Vertical-Slice TDD & Regression Pytest (`79 passed, 0 failed`)**:
  - Command: `$env:PYTHONPATH="<WT>\backend"; $env:KW_TESTING="1"; $env:NO_PROXY="127.0.0.1,localhost"; backend\.venv\Scripts\python.exe -m pytest backend/tests/test_plan_state_and_spill.py backend/tests/test_harness.py backend/tests/test_harness_upgrades.py backend/tests/test_harness_report_optimizations.py backend/tests/test_stepboard_synergy_and_code_cards.py backend/tests/test_context_architecture.py backend/tests/test_drafts_staging_gate.py backend/tests/test_stress_report_fixes.py backend/tests/test_core.py -q`
  - New Ticket 15 suite (`backend/tests/test_plan_state_and_spill.py`): `7/7 passed` (Plan State stealth `<3` vs active `>=3` & REST API; tail `<plan_state_checkpoint>` anchoring & `static_prefix_sha256` zero drift across progress updates & compaction; `run_checkpoints(kind='plan_state')` isolation & cross-device sync restoration; oversized tool output auto-spill to `KW_DATA/tool_outputs/<spill_id>.txt` + lossless chunk read + path traversal rejection; physical write-disk tool blocking in `reading`/`feynman`/`quiz`/`exam` including `v6` `memory` write commands; `eval_suite` `>= 28` 100% pass; clear-plan SSE + Node.js summary marker round-trip).
- **Offline Deterministic Agent Harness Eval Suite (`30 / 30 passed`, `100%`, `515 ms`)**:
  - Command: `$env:PYTHONPATH="<WT>\backend"; $env:KW_TESTING="1"; backend\.venv\Scripts\python.exe -m app.harness.eval_suite` (on isolated `KW_DATA` / `KW_VAULT`).
  - Live endpoint `POST /api/system/harness/eval` (`{"live": false}`): `ok=true, passed=30, total=30, pass_rate=1.0`.
- **JS Syntax & Hygiene**:
  - `node --check frontend/js/chat_view.js` -> PASS.
  - Zero colorful system Emoji & zero fake secret patterns across all 11 touched/added code & test files -> `HYGIENE_OK 11`.
- **Independent Dual-Viewport `/verify-knowweave` (`--run-id t15-v1`, `--seed-demo`, offline mock provider)**:
  - Proof artifacts: `.scratch/verify-knowweave/t15-v1/` (`desktop-t15.transcript.json` 53/53 steps PASS, `mobile-t15.transcript.json` 17/17 steps PASS, `mobile-overflow-check.json` 0px overflow collapsed & expanded, `api-harness-eval.json` 30/30, `api-chat-sessions.json`, `desktop-stealth-qa.png`, `desktop-plan-active.png`, `desktop-plan-progressed.png`, `desktop-plan-collapsed.png`, `desktop-plan-reloaded.png`, `mobile-plan-state.png`, `mobile-plan-collapsed.png` + ARIA snapshots).
  - Console errors: `0`, page errors: `0`, HTTP errors (`>=400`): `0`, zero lingering backend processes after `cleanup --run-id t15-v1`.
- **Two-Axis Code Review (Standards + Spec)**:
  - Fixed all genuine findings: blocked `v6` `memory` disk-write commands (`create`/`str_replace`/`insert`/`delete`/`rename`) in read-only modes while keeping `view` allowed; deduplicated `WRITE_DISK_TOOLS` across `permissions.py` & `prompts.py` and summary re-embed via `preserve_plan_in_summary`; sanitized `session.summary` before `streamDirectChatTurn` to prevent raw marker leak into mobile direct `staticSystem`; emitted SSE `plan_state` on plan clear; upgraded UI rows to `DESIGN.md` `renderStatusMark`, thin-line hairline dividers, `tabular-nums`, and `>= 12px` floor legibility; re-verified with pytest (`79/79`) and fresh dual-viewport Playwright run.
  - Cross-track note for Merge Integrator: `backend/app/api/sync.py` (forbidden/owned by sibling Team 18) currently updates only `title, updated` on existing sessions in `_merge_chat_sessions` (`sync.py:846`); adding `summary` / `meta` merge there post-rebase will extend cross-device sync to already-existing sessions in addition to newly synced sessions and `POST /api/chat/sessions/{sid}/plan/restore`.
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-15` onto `main` (hardened `scripts/preflight.py:check_eval_suite` with isolated temp `KW_DATA`/`KW_VAULT` + `eval_suite.py` factory `DEFAULT_SETTINGS["default_note_style"]` assertion so preflight never touches live `backend/data/`); full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 133.20s (`364 passed` in pytest, `30/30` `eval_suite`, 174 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji). Ticket closed as `resolved`.
