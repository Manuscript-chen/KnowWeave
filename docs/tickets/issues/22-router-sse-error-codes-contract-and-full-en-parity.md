# 22: 全部 API 路由与流式通知英文错误码收口及全站英文模式零中文残留门禁（Contract）

**What to build:** 完成全部 11 个 API 路由与对话 Harness 实时流式通知的英文错误码收口，补齐英文界面下所有板块、弹窗、空状态与提示条的漏翻词条（日语维持轻量前端兼容壳不设重门禁），正式跑通完整地道的中英双语体验。

**Blocked by:** 16: 单会话「工程项目模式对话」物理隔离、红绿差异审批与一键撤回, 19: 八项精细外观与交互手感全量真接线、手机自定义 HSV 调色盘与省电静态默认, 21: 核心领域与存储服务层英文错误码批量迁移与关键路径去吞错（Migrate Batch 1）

**Status:** resolved

- [x] 全部 11 个后端路由与对话 Harness 流式事件中，对外返回的 HTTP 错误与状态通知硬编码中文字符串清零为 `0`，后端发出的所有 `error_code` 与前端中英词典映射对齐率达 `100%`。
- [x] 将应用界面语言切换为英文（`en`），通过无头浏览器遍历全部 7 项一级目的地、资料商城小窗、设置各级面板及典型报错提示，非用户自有内容区域的界面 DOM 中文残留字符数为 `0`。

## Comments

### 2026-12-14 · Track E-i18n Verification Closure (`feat/ticket-22`)
- **Public Seams Locked & Automated TDD (`backend/tests/test_router_sse_error_contract_and_en_parity.py`, 6/6 passed):**
  - Static AST contract across `main.py`, all 11 routers (`api/{chat,graph,harness,kb,learn,media,memory,notes,store,sync,system}.py`), `sync_crypto.py`, `media/companion.py`, and Harness SSE/error modules (`0` hardcoded CJK errors/notices; `100%` backend `ERR_*` -> `frontend/js/i18n_errors.js` symmetric `zh-CN`/`en` alignment; `0` unresolved placeholders; `frontend/js/i18n_phrases.js` 0 diff).
  - Runtime HTTP error & SSE notification contract tests across all 11 routers + Chat Harness SSE (`notice_code`/`error_code` + `params` + frontend `formatApiError` localization).
  - Headless Chromium full-site `en` zero-CJK gate covering Onboarding, all 6 desktop Settings groups / 14 subtabs (incl. Plugins Tier 1–3 & Safe Repair modal), all 7 primary destinations (`Today`, `Chat` + Context & Reasoning popover + `+` popover + Project Mode modal, `Notes`, `Graph`, `Practice` + 4 tabs + Content Store full & mini-window, `Courses` + Import Local/URL modal, `Settings`), real backend error toasts, and mobile (`390x844`) Today / drawer / Settings tabs.
- **Pre-Merge Gates (inside `.scratch/wt/t22`):**
  - `node --check frontend/js/*.js`: **42/42 OK**
  - Frozen files (`frontend/js/i18n_phrases.js`, `backend/app/db.py`): **0 diff**; Zero colorful Emoji: **OK**; Zero literal secrets: **OK**
  - Isolated `python -m app.harness.eval_suite`: **33/33 passed (1.0)**
  - Full non-DLL `pytest`: **393 passed, 0 failed, 3 deselected (gitignored `kw_accel.dll`)**
- **Independent Dual-Viewport `/verify-knowweave` (`--run-id t22-v3`, `--seed-demo`):**
  - Desktop (`1440x900`, 128 steps, 36 surfaces) & Mobile (`390x844`, 57 steps, 13 surfaces): **PASS** (`console_errors: 0`, `page_errors: 0`, `http_errors: 0`, `0` horizontal overflow, `0` UI chrome/attribute CJK leaks in `en`, reload persistence verified, `zh-CN` restore verified, 13/13 backend API error payloads verified with `error_code` & `0` CJK, all 12 PNGs visually inspected, `kw_verify.py cleanup` + empty `list` verified).
  - Proof artifacts: `.scratch/verify-knowweave/t22-v3/` (`desktop.transcript.json`, `mobile.transcript.json`, `deep_audit_report.json`, `desktop_*_en.png`, `desktop_today_zh.png`, `mobile_*_en.png`, `*.aria.txt`).
- **Root Integrator Preflight Gate (2026-12-14):** Fast-forward merged onto `main` (`b7dc1fb`). Main-tree preflight caught 6 additional main-only CJK strings rendered only when local `backend/native/kw_accel.dll` and `backend/data/downloaded_kbs/` exist; added matching translations in `frontend/js/i18n_ui_en.js` & `frontend/js/store_view.js`, then re-verified full 6-gate `backend\.venv\Scripts\python.exe scripts\preflight.py` (`1039` repo files clean, `175` web assets SHA-256 identical, `44` ES modules valid, `73` UI/harness files zero-Emoji, `eval_suite` `33/33` passed, `pytest` `396 passed`). Status flipped to `resolved`.
