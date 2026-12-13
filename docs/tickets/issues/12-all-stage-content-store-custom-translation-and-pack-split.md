# 12: 全学段开源资料商城、任意目标语言无毒化翻译与历史 794 篇长包安全拆卡

**What to build:** 在练习板块顶部常驻入口与各处可唤出的紧凑小窗中完善资料商城（`Content Store`）：目录覆盖幼儿园、小学、初中、高中、大学、考研一直到竞赛全阶段的经典开源教材、学科知识点、真题与基础文献参考箱（主仓保留 `<=8 MB` 轻量离线种子包，大规模扩充包通过开放内容仓索引与哈希校验按需获取），并支持从免登录公共教育网页与公开试卷 PDF 合法抽题送入草稿箱核对（支持插件扩展合规公开源，绝不夹带绕过登录、破解验证码或盗爬商业付费站代码）；碰到外国真题或外文资料，既可默认跟随当前界面语言翻译，也可随手指定翻成任意目标语言（仅缓存真实成功译文免反复花钱，彻底杜绝缓存出错假译文）；软件升级时自动把老版本糊成巨长合集的 794 篇旧资料包安全拆成带独立许可证署名的按小节卡片，同时保护结构化单课讲义不被误拆。

**Blocked by:** 05: 私密目录与纯断网双独立闸门、Vault 统一隔离墙、DPAPI 凭据锁与 Fail-Closed SSRF, 08: 全 AI 产物草稿箱统一审核闸门与深度逻辑默认笔记风格

**Status:** resolved

- [x] 资料商城完整检索与筛选覆盖幼儿园至考研竞赛 7 大学段与基础文献参考箱，直达链接与 6 标签紧凑小窗在桌面和窄屏手机下均无错行或关闭按钮遮挡；公共免登录网页与公开 PDF 抽题结果 100% 存入草稿箱待用户确认，全仓零绕过登录/验证码/付费墙抓取逻辑。
- [x] 支持跟随偏好语言及任意自定义目标语言翻译题目与资料：在线模型真实译文二次请求实现 100% 缓存命中（`0` 额外调用），离线或异常回退态绝不持久化写入译文缓存表（并自动清理历史 `mock_fallback=1` 毒化记录）；未缓存批量翻译超过 5 题时先弹出预估额度确认并接入预算双轨闸门。
- [x] 版本化拆包升级遵循原型验证的围栏与单课保护规则（源自隔离原型实测结论）：
  ```text
  Prototype-verified split rule:
  - Track code-fence state (``` / ~~~) so `#` or `##` inside code blocks never triggers a split.
  - Only split legacy monolithic compilation packs (pack_version < 2 / local-kb-downloaded-cs-core 794-doc structure),
    preserving SPDX attribution and existing concept/review links; leave structured single-lesson notes intact.
  ```

## Comments

### Track C-Store Delivery & Verification Evidence (`feat/ticket-12`)

- **Public Seams Locked & Implemented**:
  - `GET /api/store/catalog` & git-tracked `knowweave-content-packs/store_catalog_index.json` (total `knowweave-content-packs/` = `5,563,001 bytes` / `5.305 MB <= 8 MB`), covering all 7 stages (`幼儿园` / `小学` / `初中` / `高中` / `大学` / `考研` / `竞赛`) + `基础文献参考箱`, preserving `seed_questions == 451`, enforcing SHA-256 integrity (`422` on mismatch) for remote expansion packs (including single-URL `download_url` entries).
  - `GET /api/store/extract/plugins`, `POST /api/store/extract/public-web`, `POST /api/store/extract/public-pdf` (`backend/app/store/public_extractor.py`): Fail-Closed SSRF (`net_guard.safe_request(allow_lan=False)`), Airgapped Offline `503` block, embedded-credential URL block, 401/402/403/451 + login/CAPTCHA/paywall wall rejection (zero bypass), compliant runtime-dispatched `ExtractorPlugin` registry, Kuphaldt/general PDF Q&A extractor, 100% staging into `study_drafts` via `app.learn.drafts` (`formal_writes == 0`).
  - `POST /api/store/packs/{pack_id}/translate/estimate` & `POST /api/store/packs/{pack_id}/translate` (`backend/app/store/catalog_store.py`): follows `appearance.language` or arbitrary custom `target_lang` for questions & materials, `100%` DB cache hit (`0` extra LLM calls) for real online translations, auto-purges legacy `mock_fallback != 0` poisoned rows, never persists offline/error/option-mismatch fallbacks to `store_question_translations`, pops up `> 5` uncached batch confirmation (`confirm_batch`) and enforces dual-track budget gates (`providers.registry`, `aux_use_paid_model`, `aux_daily_call_limit`, subscription quota track, PAYG USD track).
  - `GET /api/store/packs/upgrade-status` & `POST /api/store/packs/upgrade-split` (`backend/app/store/pack_splitter.py`): CommonMark code-fence state machine (` ``` ` / ` ~~~ ` / nested longer fences), preamble + intermediate higher-heading carry-over, scoped strictly to legacy monolithic packs (`pack_version < 2` / `local-kb-downloaded-cs-core`), preserving per-book SPDX attribution, `kb_id`, `concepts`, `concept_links`, and `review_cards` FSRS state (`legacy_doc_id_map`), leaving structured single-lesson notes and non-legacy KB packs intact.
  - `frontend/js/store_view.js`: 6-tab compact mini-window (`1440x900` & `390x844` single-row 6 tabs, unobstructed `#btnMiniStoreClose`, 7-stage + reference chips), `openPublicExtractModal()`, `openTranslatePackModal()` with custom language input + `#kwBatchTranslateConfirmBox` >5 confirmation, legacy split upgrade banner, zero colorful Emoji, zero `【】`.

- **Automated Test & Hygiene Gates**:
  - Pytest (`$env:KW_TESTING='1'; $env:NO_PROXY='127.0.0.1,localhost'; $env:PYTHONPATH='<WT_DIR>\backend'; backend\.venv\Scripts\python.exe -m pytest -o cache_dir=<WT_DIR>\.pytest_cache --basetemp=<WT_DIR>\.pytest_tmp backend\tests\test_content_store_translation_and_split.py backend\tests\test_store_mall.py backend\tests\test_final_batch.py backend\tests\test_ssrf_fail_closed.py backend\tests\test_drafts_staging_gate.py backend\tests\test_fresh_user_init.py backend\tests\test_db_migrations.py backend\tests\test_ddl_contract_and_roundtrip.py -q`): **`58 passed`** (`8/8` new vertical-slice tests in `test_content_store_translation_and_split.py` + `50/50` related regression tests).
  - JS syntax: `node --check frontend/js/store_view.js` -> PASS (exit 0).
  - Hygiene & size: `0` colorful Emoji (`U+1F300..U+1FAFF`, `U+1F1E6..U+1F1FF`), `0` lenticular brackets (`【】`), `knowweave-content-packs/` = `5.305 MB <= 8 MB`.
  - Harness eval suite (`backend\.venv\Scripts\python.exe -m app.harness.eval_suite`): **`18/18 passed (1.0)`**.

- **Independent Dual-Viewport `/verify-knowweave` Acceptance**:
  - Initial full run (`run-id: t12-v1`, `--seed-demo`, desktop `1440x900` + mobile `390x844`): doctor PASS, all 4 transcripts PASS (`0` console/page/HTTP errors), cleanup PASS; artifacts at `.scratch/verify-knowweave/t12-v1/`.
  - Post-fix re-verification (`run-id: t12-v2`, `--seed-demo`, desktop `1440x900` + mobile `390x844`): doctor PASS, `desktop-postfix.transcript.json` (`38/38`), `desktop-drafts-reload.transcript.json` (`16/16`), `mobile-postfix.transcript.json` (`21/21`), and `t12-v2-audit.json` (`29/29`) all PASS with `0` console/page/HTTP errors; desktop & mobile mini-store 6 tabs single-row with `closeHitOk: true`, `refbox-research-reading-guide` displaying `文献参考箱 · 2 篇 · 知络原创` with notes icon, `kup_gates.pdf` staging `8` real Kuphaldt logic-gate Q&As with `formal_writes: 0` persisting across reload, `>5` translation confirmation dialog + `0` poisoned SQLite cache rows, cleanup PASS (`instances: []`); visually inspected all PNGs at `.scratch/verify-knowweave/t12-v2/`.

- **Independent Two-Axis Code Review**:
  - Parallel `Standards` and `Spec` subagent reviews completed on `git diff main` + untracked files; all genuine findings (plugin runtime dispatch, mid-batch `aux_daily_call_limit` + `aux_use_paid_model`, option-mismatch non-persistence, `download_url` SHA-256 propagation, preamble/chapter-heading carry-over + upgrade lock, mini-tab i18n preservation, terminology cleanup) fixed, covered by `test_slice8_post_review_hardening_regressions`, and re-verified.
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-12` onto `main`; full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 74.62s (`301 passed` in pytest, 173 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.
