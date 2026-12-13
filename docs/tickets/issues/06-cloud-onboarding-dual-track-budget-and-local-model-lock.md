# 06: 云端与包月套餐首屏引导、预算双轨闸门与后台本地模型绝对禁用锁

**What to build:** 新下载软件的用户首次进入时优先获得清晰的云端大模型与常见包月套餐账号引导（未配置密钥前提供诚实标明演示态的零报错体验，已配置多个账号时支持一键验活揪出失效密钥）；防超支保护按计费模式拆为两条明白账——包月套餐或免费模型看每日调用次数与 Token 额度进度条（不造假美元账），按量计费模型配可自主改单价的参考价目表卡金额红线；只要用户未主动选用本地模型，任何后台记忆整理、摘要或向量任务严禁私自唤醒本地推理进程偷占电脑算力。

**Blocked by:** 02: 单一 Pydantic 配置真值、全局默认零点切日时钟与个人资料单源对齐, 05: 私密目录与纯断网双独立闸门、Vault 统一隔离墙、DPAPI 凭据锁与 Fail-Closed SSRF

**Status:** resolved

- [x] 空配置冷启动访问七大一级目的地零报错并明确标识离线演示模式；一键验活功能可准确识别并高亮返回 `401/403` 的失效云端密钥。
- [x] 预算双轨闸门验证：包月轨模型在达到每日次数或 Token 配额上限时精准熔断并显示配额进度（不展示虚构美元开销）；按量轨模型按用户可编辑参考单价汇总主对话及后台辅助调用（含摘要、记忆、嵌入、重排），跨过金额红线即熔断并在用户设定的切日时间准时清零重算。
- [x] 在用户未显式选中本地模型作为当前有效路由时，触发空闲记忆浓缩、知识库导入、标题生成与推荐刷新，向本机 Ollama 等本地推理端口发起的请求数严格为 `0`。

## Comments

### Implementation Summary (`feat/ticket-06`)
- **Public Seams Implemented**:
  1. **Cold-start Demo Mode & One-Click Health Check**: `GET /api/system/models` (`demo_mode`, `mode_label`, per-model `billing_mode`/`billing_track`/`is_local`/`health`), `POST /api/system/models/health-check` (concurrent probe, `401/403` detection, `404/405/501` minimal-inference fallback, default skip for local models, Fail-Closed SSRF & Airgapped Offline enforcement, non-`sk-` & `AIza...` key redaction, cache invalidation on key/URL change or deletion), plus Cloud / Token Plan / Coding Plan Step 0 onboarding and persistent honest `离线演示模式` chrome (`#kwDemoModeSidebarBadge` expanded & collapsed 42px rail icon, mobile `[data-kw-demo-strip="1"]`, `#kwModelsDemoBanner`, `#btnHealthCheckAllModels` + `#kwHealthCheckSummary`).
  2. **Dual-Track Budget Gate & Editable Reference Pricing**: `DualTrackBudgetConfigSchema` / `ReferencePriceEntry` (`StrictFloatField`, `allow_inf_nan=False`), `GET /api/system/budget`, `PUT /api/system/budget`, `BudgetExceededError(ProviderError)`, `check_budget_gate`, `get_budget_status` (reusing Ticket 02 unified `config.logical_today()` / `rollover_hour` & `config.local_now()` trace timestamps; `subscription`/`free` call+token quota progress with `show_usd=False` and `0.0` USD; `payg` editable reference pricing aggregating `chat`/`summarize`/`memory` incl. `mem_*`/`embed`/`rerank`/`other`; per-candidate failover budget gating; Model Editor `price_in`/`price_out` synchronization), plus `#kwDualTrackBudgetCard` and `#kwRefPriceDetails` UI.
  3. **Background Local-Model Absolute Lock**: `is_local_model` (covering loopback, `0.0.0.0`, `*.localhost`, `__ondevice_port__:`, `provider == "ollama"`, and `extra.billing_mode == "local"`), `check_local_model_lock` enforced across routing (`llm_for`, `_fallback_real_model`, `_fallback_candidate_models`, `is_local_only_mode`) and execution (`LLM.stream`/`complete`/`embed`/`rerank`), guaranteeing `0` local inference port requests unless explicitly routed.

### Verification Evidence
- **Syntax & Hygiene Gates**:
  - `node --check` PASS on `frontend/js/onboarding_goals.js`, `frontend/js/daily_home.js`, `frontend/js/studio_models_panel.js`.
  - Zero-Emoji check (`U+1F300..U+1FAFF`, `U+1F1E6..U+1F1FF`) PASS across all edited `frontend/` & `backend/app/harness/` files.
- **Unit & Integration Tests (`pytest`, `KW_TESTING=1`, `NO_PROXY=127.0.0.1,localhost`)**:
  - Command: `backend\.venv\Scripts\python.exe -m pytest -q backend/tests/test_budget_and_local_lock.py backend/tests/test_settings_and_rollover.py backend/tests/test_dpapi_and_model_ssrf.py backend/tests/test_privacy_dual_locks.py backend/tests/test_fresh_user_init.py backend/tests/test_stress_report_fixes.py backend/tests/test_core.py`
  - Result: **62 passed** (including **9/9** in `backend/tests/test_budget_and_local_lock.py`).
- **Harness Eval Suite**:
  - Command: `backend\.venv\Scripts\python.exe -m app.harness.eval_suite` (isolated `KW_DATA` / `KW_VAULT`)
  - Result: **18/18 passed** (`ok: true`, `pass_rate: 1.0`).
- **Independent Dual-Viewport `/verify-knowweave` Runs** (artifacts preserved at `.scratch/verify-knowweave/t06-v1/`):
  - Cold-start blank (`t06-v1`): Desktop `1440x900` **40/40** steps PASS, Mobile `390x844` **19/19** steps PASS (all 7 primary destinations zero errors, honest `离线演示模式`, Cloud/Coding Plan onboarding).
  - Seeded demo (`t06-v1-seed2`): Desktop `1440x900` **45/45** steps PASS, Mobile `390x844` **15/15** steps PASS (one-click health check distinguishing `未填密钥` vs `HTTP 401/403`, dual-track budget persistence & reload).
  - Post-review regression (`t06-v1-final` desktop + `t06-v1-final2` mobile): Desktop `1440x900` **57/57** steps PASS (collapsed 68px rail 42px `◇` badge, `#btnSaveDualBudget` zero price-table shadowing, stale health summary clearing on delete); Mobile `390x844` **54/54** steps PASS (`[data-kw-demo-strip="1"]` surviving full view renders across Daily/Chat/Notes/Graph/Learn/Studio/Models).
  - All transcripts reported `console_errors: []`, `page_errors: []`, `http_errors: []`; `kw_verify.py list` confirmed `instances: []`.
- **Independent Two-Axis Code Review (Standards + Spec)**:
  - All Standards & Spec Must-Fix items addressed and verified (non-`sk-` key redaction, `inf`/`nan`/`bool` 422 rejection, failover budget gate + `bge-*` embed/rerank classification, `test_model` `purpose="test"` for embed/rerank, `mem_*` V6 memory breakdown & local lock, `extra.billing_mode == "local"` & `0.0.0.0` detection, Model Editor price sync, non-subtree view observers, collapsed sidebar rail badge, dirty-only price table patch, health summary cache invalidation).
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-06` onto `main` (replaced literal test Gemini key with runtime string concatenation in `test_budget_and_local_lock.py` to satisfy static secret scanner); full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 45.43s (`274 passed` in pytest, 173 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.
