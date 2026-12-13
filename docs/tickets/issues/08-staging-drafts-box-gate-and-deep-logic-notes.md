# 08: 全 AI 产物草稿箱统一审核闸门与深度逻辑默认笔记风格

**What to build:** 用草稿箱（`Staging Drafts Box`）卡死所有 AI 生成内容——无论是对话归纳出的新笔记（默认采用讲透深层来龙去脉的默认笔记风格 `deep_logic` 推导长文，单篇可随时切换简明结构化大纲）、AI 帮忙提炼的复习闪卡、还是 AI 自动编写或从公开资料抽取的练习题，一律只能先存进草稿箱排队，必须由学习者亲自预览、按需修改并点击确认后才真正写入正式笔记仓库与题库；同时移除插件工坊中未实装沙箱的虚假通过提示。

**Blocked by:** 04: 移除业务模块运行时动态建表并修复全表备份与配置导入无损往返（Contract）, 05: 私密目录与纯断网双独立闸门、Vault 统一隔离墙、DPAPI 凭据锁与 Fail-Closed SSRF

**Status:** resolved

- [x] 触发对话总结生成笔记、单条回答转存笔记、AI 生成复习闪卡、AI 自动出题四类操作后，在用户执行草稿批准动作前，正式笔记磁盘目录、正式复习卡表与正式题库表的新增条数均为 `0`，所有产物完整暂存在草稿箱中。
- [x] 学习者可在草稿箱界面预览全部待审笔记/闪卡/题目、自由编辑正文或题干答案、对单篇笔记草稿切换深度逻辑推导（`deep_logic`，默认）与简明大纲体裁，支持单条或批量批准入库及丢弃；批准后数据准确写入对应正式库并保留溯源关联。

## Comments

### Implementation & Verification Summary (`feat/ticket-08`)
- **Unified Staging Drafts Box (`study_drafts`, no `db.py` schema change)**:
  - Added [`backend/app/learn/drafts.py`](../../../backend/app/learn/drafts.py) as the single source of truth over `study_drafts` for `note`, `card`, and `question` drafts (with transparent read/migration fallback for legacy `drafts` rows).
  - Routed all 4 AI generation seams into `study_drafts` with `0` formal writes before approval:
    1. Chat session summary (`POST /api/chat/sessions/{sid}/end`) -> `kind="note"`, default `style:deep_logic`.
    2. Single chat message save (`POST /api/chat/sessions/{sid}/message-draft`) -> `kind="note"`, default `style:deep_logic`.
    3. AI flashcard generation (`POST /api/learn/ai-arrange` `kind="review"`, `POST /api/learn/goals/ai-plan`) -> `kind="card"`, `created_cards=0`, `staged=True`.
    4. AI auto-generate questions & classic search (`POST /api/learn/generate`, `POST /api/learn/search-classic`, `create_quiz` tool, `write_note_outline(action="create")` tool) -> `kind="question"` / `kind="note"`, `0` rows written to `questions`/`question_sets`/vault disk before approval.
  - Switched `DEFAULT_SETTINGS["default_note_style"]` and `prompts.note_style(None)` to `deep_logic`; added in-place single-note restyling (`POST /api/learn/drafts/{id}/restyle` and `POST /api/chat/drafts/{id}/restyle`) preserving user edits without creating duplicate drafts.
  - Upgraded `frontend/js/learn_view.js` unified Drafts Box (`全部`/`笔记`/`闪卡`/`题目` filters, inline editing, live Markdown/KaTeX preview, in-place `deep_logic` <-> `outline` toggle, selective & full batch approve/discard with unsaved-edit flushing, provenance click-through, and persistent `#btnOverviewAiFlash` button in `间隔复习记忆卡` header), `chat_summary_kb_panel.js`, `notes_view.js`, `chat_view.js`, and `app.css`.
  - Removed fake unimplemented sandbox pass prompts in Plugin Workshop (`frontend/js/studio_harness_panel.js`), added honest static validation (`backend/app/harness/plugins.py::validate_plugin_manifest`, `POST /api/harness/plugins/validate`) reporting `sandbox_available: false` and enforcing static checks on Tier-2/Tier-3 installs.
- **Automated Tests & Gates**:
  - `pytest`: `58 passed` (`backend/tests/test_drafts_staging_gate.py` [8/8], `test_learn.py`, `test_harness.py`, `test_stress_report_fixes.py`, `test_context_architecture.py`, `test_ddl_contract_and_roundtrip.py`, `test_db_migrations.py`) via `backend\.venv\Scripts\python.exe -m pytest -q ... -o cache_dir=.pytest_cache --basetemp=.pytest_tmp`.
  - `eval_suite`: `18/18` passed (`python -m app.harness.eval_suite`).
  - `node --check`: passed on all 5 edited JS files; zero colorful system Emoji check: `0` hits.
- **Independent Dual-Viewport `/verify-knowweave` Acceptance**:
  - Initial run `t08-v1` (`.scratch/verify-knowweave/t08-v1/`) proved all 4 staging gates (`notes/cards/questions` delta `0` before approve) and surfaced 3 frontend UX findings in `learn_view.js` (fixed).
  - Post-fix run `t08-v2` (`.scratch/verify-knowweave/t08-v2/`) passed 100% on both desktop (`1440x900`) and mobile (`390x844`) with `0` console/page/HTTP errors across all 5 transcripts, proving `#btnOverviewAiFlash` visibility with due cards, user-edit preservation on in-place restyle, cross-filter selection isolation, unsaved-edit flushing on `#btnDraftCommitAll`, reload persistence, vault frontmatter provenance (`draft_id`, `note_style`, `source_type`), and blocked unsafe Tier-2 plugin install. (Note: built-in offline `mock` provider was used in isolated verification.)
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-08` onto `main`; full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 44.98s (`265 passed` in pytest, 173 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.

