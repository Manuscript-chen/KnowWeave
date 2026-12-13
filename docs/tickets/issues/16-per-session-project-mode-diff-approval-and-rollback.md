# 16: 单会话「工程项目模式对话」物理隔离、红绿差异审批与一键撤回

**What to build:** 把“带着改电脑里的真实项目代码”严格关进按场次隔离的安全笼子里——日常背书、做题或精读对话界面保持清爽，默认隐藏工程挂载控件且底层绝不允许 AI 翻动用户本地项目文件夹；只有当用户明确开启一场工程项目模式对话（`Project Mode Session`）并亲自选中本地项目目录后，AI 才允许协同查阅文件，且每次准备修改代码前必须先亮出一张像红笔批改一样的红绿改前改后对比卡片讲清修改理由，经用户看懂并亲自点确认（或开启仅限本场对话有效的免重复确认权限）才真正写进硬盘，万一改错支持一键撤回还原，而 `.env` 密码配置、私钥与 `.git` 核心隐藏目录永久锁在门外绝不可触碰。

**Blocked by:** 15: 计划状态机（Plan State）末尾断点锚点接线与 Harness 离线评测集扩充

**Status:** resolved

- [x] 本地工程目录挂载从全局共享设置改为单次会话独立绑定：当会话 A 开启工程项目模式挂载某代码目录时，并行的普通教学/刷题/精读会话 B 界面不显示工程工具栏，且会话 B 调用任何工程目录读写工具均被权限层 100% 拒绝。
- [x] 在工程项目模式对话中触发文件修改工具时：未经批准前硬盘目标文件内容保持零改动，界面清晰展示改前改后红绿差异预览卡及「批准本次 / 本场免重复确认 / 拒绝」选项；批准写盘后点击「一键撤回」可将硬盘文件字节级无损恢复至修改前快照。
- [x] 无论会话处于何种审批档位，针对 `.env`、`secrets.json`、私钥证书（`*.pem`/`*.key`）及 `.git/**` 版本库核心目录的读取与修改请求 100% 被硬规则拒绝。

## Comments

### 2026-12-13 — Track D Verification & Review Record

- **Public Seams Locked & Tested:**
  - Per-session project isolation (`GET/PUT/DELETE /api/harness/project`, `POST /api/harness/project/import`, `GET /api/harness/project/{tree,file,search}`, `permissions.evaluate_permission`, `project_workspace.get_session_project_guard` / `is_project_mode_session`, zero legacy global fallback, uploaded projects isolated under `data_dir/project_uploads/<sid>/<name>` outside `code_runner.workspace_root()`).
  - Red-green diff preview, three-tier approval (`approve_once` / `allow_session` / `reject` via `POST /api/chat/runs/{run_id}/approve`), TOCTOU SHA-256 verification before write, and byte-exact (UTF-8 BOM + CRLF + new-file removal) one-click rollback (`GET /api/chat/sessions/{sid}/checkpoints`, `POST /api/chat/runs/{run_id}/revert`).
  - Unbypassable sensitive-path hard wall across read/write/tree/search/command/rollback (`permissions.check_sensitive_path`, `permissions.check_immutable_safety`, `project_workspace.check_project_path_boundary`), covering `.env`, `.env.*`, `secrets.json`, `secrets.dpapi`, `*.pem`/`*.key`/`*.p12`/`*.pfx`/`*.jks`/`*.keystore`, `.git/**`, `.ssh/**`, mixed slashes, case variations, trailing dots, Windows NTFS Alternate Data Streams (`:$DATA`), `..` traversal, symlinks, and NTFS junctions even under `allow_session`.
- **Automated Verification Commands & Results:**
  - `pytest backend/tests/test_project_mode_isolation_diff_and_rollback.py backend/tests/test_harness_report_optimizations.py backend/tests/test_plan_state_and_spill.py backend/tests/test_audit_report_fixes.py -k "not test_wave3_cpp_accel_portable_abi_and_numerical_parity"`: **43 passed, 0 failed** (including 6 Ticket 16 vertical slices; full non-DLL worktree suite 379 passed with 0 Ticket 16 regressions).
  - Isolated `python -m app.harness.eval_suite`: **33/33 passed (100%)** including `project_mode_per_session_isolation`, `project_diff_approval_and_byte_rollback`, and `project_sensitive_path_hard_wall`.
  - `node --check` on `frontend/js/{chat_view,chat_inspector_panel,project_panel}.js`: **ALL OK**; zero colorful Emoji and zero literal secrets across all touched files.
- **Independent Dual-Viewport `/verify-knowweave` Acceptance (`run_id: t16-v2`):**
  - Artifacts: `.scratch/verify-knowweave/t16-v2/` (all 5 transcripts `ok: true`, 0 console/page/HTTP errors; desktop `1440x900` + mobile `390x844` screenshots & ARIA snapshots visually inspected; offline `mock` model used for deterministic `/tool` SSE proof).
  - Proved: Project Mode modal binding + file tree filtering + mount checkbox, parallel normal session UI hidden & HTTP 403 isolation, pre-approval zero disk mutation + red-green diff card + post-reload byte-exact BOM+CRLF SHA-256 rollback on desktop & mobile (zero mobile overlap), and 12/12 hard-wall blocks (including `.env::$DATA`) under `allow_session` with 0 canary leaks and 0 disk mutations.
- **Two-Axis Code Review:** Independent Standards + Spec reviewers identified NTFS ADS bypass, uploaded-project `workspace_root()` leak, mode-switch split-truth, TOCTOU gap, `DESIGN.md` single-CTA/single-border/tabular-nums/chip-vs-pill polish, and `sid` escaping — all resolved via TDD (Slices 5–6) and re-verified in `t16-v2`.
- **Root Integrator Preflight Gate (2026-12-14):** Fast-forward merged onto `main` and verified full 6-gate `backend\.venv\Scripts\python.exe scripts\preflight.py` (`1035` repo files clean, `174` web assets SHA-256 identical, `43` ES modules valid, `72` UI/harness files zero-Emoji, `eval_suite` `33/33` passed, `pytest` `384 passed`). Status flipped to `resolved`.

