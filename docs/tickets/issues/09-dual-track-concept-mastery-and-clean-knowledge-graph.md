# 09: 概念掌握度双轨状态机（双证据从严 + 用户手标掌握 + 错题温和回落）与清爽知识网

**What to build:** 让“算不算学会”既有严格规矩又尊重本人判断——平时随便点开笔记浏览只算看过大概，受双证据评估（`Dual-Evidence`）约束不直接拉高概念掌握度（`Concept Mastery`），须经答题或口述检验才自动晋升；但学习者在任意界面明确点击“标为学会”或拖动调整掌握度滑块触发用户手标掌握（`Manual Mastery Override`）时当场认账生效，同时若日后在真题练习里又把同一知识点做错，系统温和下调掌握度、拉回错题提醒查漏补缺并写明原因（觉得手滑随时可再手动调回）；知识网默认干干净净只呈现已学笔记与关联（隐藏未规划节点 `Unplanned Graph Nodes`，配一键展开全部开关），彻底甩掉暗边迷雾遮罩，并在每次写成新笔记或解锁新概念节点时给出轻盈的成就动效反馈。

**Blocked by:** 04: 移除业务模块运行时动态建表并修复全表备份与配置导入无损往返（Contract）, 08: 全 AI 产物草稿箱统一审核闸门与深度逻辑默认笔记风格

**Status:** resolved

- [x] 单纯重复打开浏览概念关联笔记而无测验答题或费曼口述通过证据时，概念掌握度严格封顶于 `<= 0.72` 且不自动标为已掌握。
- [x] 用户显式触发“标为学会”或手动调节掌握度滑块时，概念掌握度立即按设定值生效并记录手动归因来源；随后在练习中答错绑定该概念的真题时，系统自动记录错题债务事件、温和回调掌握度并附带清晰可读的回落原因（连续答对毕业后自动解除错题债务，用户亦可再次手动覆盖）；练习页取消勾选学习任务时准确回写未完成状态。
- [x] 打开知识网标准视图时默认隐藏未规划节点且无黑边迷雾遮罩，点击显示开关可一键展开与收起全部节点，新笔记落库或新概念解锁时触发可见的节点成就反馈动效。

## Comments

### Implementation & Verification Evidence (Branch `feat/ticket-09`)

- **Public Seams Locked & Verified (TDD):**
  1. `GET /api/notes/read` / `POST /api/graph/concepts/{cid}/events` (`note_viewed` / `touched` / `note_written`): passive viewing strictly capped at `AUTO_PASSIVE_CAP = 0.72` (`status != "mastered"`); auto-mastery requires dual evidence (`active_verified` + `note_written`, `MASTERED_AT = 0.80`) and zero active `wrong_debt`.
  2. `PUT /api/graph/concepts/{cid}/mastery`, `PUT /api/graph/concepts/{cid}` (with `mastery`), and `POST /api/notes/review` (explicit manual state/mastery): routed through `record_concept_event(..., "user_manual_mastery")` with attribution source; immune to `note_viewed` clamping/spam eviction and immune to `touched`/`note_viewed` snap-back after manual lowering; `find_primary_concept_for_note()` targets the main note concept rather than alphabetical H2 sub-concepts.
  3. `POST /api/learn/grade`: wrong answers emit `wrong_debt` via `record_concept_event()` with readable `decay_reason` (gentle decay to `<= 0.45`, zero-mastery stays `0.0`); 3-streak graduation emits `debt_cleared` once to lift debt (subsequent correct answers emit `quiz_passed`); manual re-override lifts debt immediately.
  4. `POST /api/learn/plan/complete` & `GET /api/learn/plan` (+ `/plan/adjust`, `/plan/insert-prereq`): `_apply_manual_uncheck_guard()` persists `done=false` across reloads even for already-attempted `practice` blocks; out-of-range index returns HTTP `400`.
  5. `GET /api/graph` / `frontend/js/graph_view.js` / `notes_view.js` / `learn_view.js`: clean light canvas with zero dark fog-of-war overlay, hides unplanned `new` nodes by default with one-click toggle (`#btnGraphToggleUnlearned` / `#gShowUnlearnedChk`), visible reduced-motion-aware achievement feedback (`#graphAchievementBadge` + double-ring canvas pulse) on new note / new concept unlock, `_private/` notes excluded from graph export & synthetic `note_*` lookup, and `delete_concept`/`merge_concepts` sync `concept_behavior_events`.

- **Automated Checks:**
  - `pytest` (7 suites, isolated cache/tmp): `71 passed` (`test_dual_track_mastery_and_graph.py` 9/9, `test_graph.py`, `test_learn.py`, `test_drafts_staging_gate.py`, `test_stress_report_fixes.py`, `test_core.py`, `test_vault.py`).
    - Command: `$env:PYTHONPATH="<WT_DIR>\backend"; $env:KW_TESTING="1"; $env:NO_PROXY="127.0.0.1,localhost"; backend\.venv\Scripts\python.exe -m pytest backend\tests\test_dual_track_mastery_and_graph.py backend\tests\test_graph.py backend\tests\test_learn.py backend\tests\test_drafts_staging_gate.py backend\tests\test_stress_report_fixes.py backend\tests\test_core.py backend\tests\test_vault.py -o cache_dir=<WT_DIR>\.pytest_cache --basetemp=<WT_DIR>\.pytest_tmp -q`
  - `eval_suite`: `18/18` passed (`435ms`).
    - Command: `$env:PYTHONPATH="<WT_DIR>\backend"; $env:KW_TESTING="1"; backend\.venv\Scripts\python.exe -m app.harness.eval_suite`
  - `node --check`: OK on `frontend/js/graph_view.js`, `frontend/js/graph_worker.js`, `frontend/js/learn_view.js`, `frontend/js/notes_view.js`.
  - Hygiene: `ZERO_EMOJI_OK`, `ZERO_IMPORTANT_ADDED_OK` in `frontend/css/app.css`.

- **Independent Dual-Viewport `/verify-knowweave` Acceptance (`--run-id t09-v1 --seed-demo`):**
  - Proof directory: `.scratch/verify-knowweave/t09-v1/`
  - Desktop (`1440x900`) & Mobile (`390x844`) transcripts: `0 console_errors`, `0 page_errors`, `0 http_errors` across Pass 1, Pass 2, and Pass 3 (`desktop-graph-mastery.transcript.json`, `desktop-practice-uncheck.transcript.json`, `desktop-pass2-verify.transcript.json`, `desktop-pass3-list-reentry.transcript.json`, `mobile-t09.transcript.json`, `mobile-pass2-verify.transcript.json`, `mobile-pass3.transcript.json`).
  - Visually inspected screenshots confirming clean UI with zero overlaps, zero fog-of-war, working list-mode re-entry, and working mobile `.gms-badge` specificity hiding: `desktop-graph-default.png`, `desktop-graph-expanded.png`, `desktop-graph-manual-mastered.png`, `desktop-graph-wrong-decay.png`, `desktop-graph-note-achieved.png`, `desktop-pass3-tree-canvas.png`, `mobile-graph-default.png`, `mobile-graph-list-reentry.png`, `mobile-practice-uncheck.png`.
  - Cleanup verified: `kw_verify.py cleanup --run-id t09-v1` -> `instances: []`.
- **Root Merge Integrator Gate**: Merged `feat/ticket-09` onto `main`; full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 50.95s (`283 passed` in pytest, 173 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.

