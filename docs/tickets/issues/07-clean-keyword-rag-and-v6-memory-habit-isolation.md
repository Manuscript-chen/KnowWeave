# 07: 轻纯净零伪向量 RAG 冷启动与 V6 混合记忆及有界习惯卡物理隔离

**What to build:** 保持安装包轻巧干净、不捆绑笨重本地向量模型——在用户未配置真实云端向量服务或网络瞬时中断时，直接走毫秒级本地全文关键词与 BM25 检索找资料，绝不往数据库写入伪随机假向量把后续搜索搅乱（日常问答默认极速零额外大模型精筛，提供显式深度精读开关）；将混合记忆与习惯卡（`Hybrid Memory & Habit Cards`）彻底存放在普通笔记仓库之外的独立空间，用本地零成本规则精算学习天数、坚持天数、笔记与复习次数，等对话告一段落再温和浓缩有分寸的个人偏好条文，并封堵提示词越权改写锁定习惯的后门。

**Blocked by:** 05: 私密目录与纯断网双独立闸门、Vault 统一隔离墙、DPAPI 凭据锁与 Fail-Closed SSRF, 06: 云端与包月套餐首屏引导、预算双轨闸门与后台本地模型绝对禁用锁

**Status:** resolved

- [x] 未配置真实嵌入模型或嵌入请求失败时，数据库向量表中新增 `mock_embed` 伪向量记录数为 `0`（历史残留伪向量自动清理并转入待补算队列），资料查找平滑走本地 FTS5/BM25 关键词检索且日常默认检索阶段零额外 LLM 调用；前端引用检索与后端搜索接口契约完全对齐零 `404`。
- [x] 记忆存储物理迁出普通笔记 Vault 目录：在笔记列表、全文搜索、知识网节点及笔记同步清单中零记忆内部文件混入；实验室基线策略的评测或清理操作与日常唯一生效的 V6 混合记忆完全隔离、互不污染。
- [x] 个人讲解习惯档案严格受控于有界结构化槽位与总字数上限，准确融合真实活跃天数、连击天数、笔记产出与复习频次；当对话内容或工具调用试图越权解锁用户已锁定的习惯或篡改顶层教学模式时，代码级写前护栏 100% 拦截。

## Comments

### Track B Implementation & Verification Evidence (`feat/ticket-07`)
- **Automated Tests (pytest):**
  - Command: `$env:KW_TESTING='1'; $env:NO_PROXY='127.0.0.1,localhost'; $env:PYTHONPATH='<WT_DIR>\backend'; backend\.venv\Scripts\python.exe -m pytest backend\tests\test_clean_rag_and_v6_memory.py backend\tests\test_rag.py backend\tests\test_memory.py backend\tests\test_memory_hermes_upgrades.py backend\tests\test_privacy_dual_locks.py backend\tests\test_context_architecture.py backend\tests\test_vault.py backend\tests\test_stress_report_fixes.py backend\tests\test_budget_and_local_lock.py backend\tests\test_core.py -q`
  - Result: **87 passed, 0 failed** (`test_clean_rag_and_v6_memory.py`: 10/10 passed covering zero `mock_embed` writes across `chunks`/`note_embeddings`/`memory_items`, >512-token auto-cleanup & anti-starvation backfill queue, `allow_cloud=False` cloud-embed privacy lock in `context.build()`, daily 0-LLM retrieval + explicit `deep_reading` toggle, `GET/POST /api/kb/search` zero-404 alignment, physical `KW_DATA/memory_v6/` & `KW_DATA/memory_lab/v2/` isolation + collision-safe legacy migration + `note_links.dst_path`/`concepts` cleanup, `V0–V5` vs `V6` complete isolation across `api`/`hooks`/`lab`/`context`, real SQLite `learning_stats`, bounded slots/chars + `<=240` token priority packing, and 100% Fail-Closed code-level pre-write guardrails across `adapt_teaching_habit`, `V6`/`V2` `memory` tool, `V6Hybrid.ingest()`, `V3.call_tool()`, and `calibrate_learning_habits()`).
- **Harness Eval Suite & Static Checks:**
  - `python -m app.harness.eval_suite`: **18/18 passed (100%)**.
  - `node --check` on `frontend/js/{studio_view,chat_view,chat_summary_kb_panel,chat_inspector_panel}.js`: **PASS (0 syntax errors)**.
  - Zero-Emoji check (`U+1F300..U+1FAFF`, `U+1F1E6..U+1F1FF`) across `frontend/` & `backend/app/harness/`: **PASS (0 hits)**.
  - `node mobile/scripts/sync_web.mjs`: **Synced & SHA-256 identical**.
- **Independent Dual-Viewport `/verify-knowweave` Proof (`--seed-demo`, Desktop `1440x900` + Mobile `390x844`):**
  - Pass 1 (`t07-v1`): `.scratch/verify-knowweave/t07-v1/` (`desktop-t07.transcript.json`: 72/72 steps, 0 console/page/HTTP errors; `mobile-t07.transcript.json`: 30/30 steps, 0 errors; `side-effects-report.json` proving `chunks` non-null embeddings = `0`, `note_embeddings` = `0`, `mock_vectors_remaining` = `0`, `KW_VAULT/_memories` absent, zero leaks in notes/tree/sync manifest). Found & fixed `#lpNewSubj` `kwEnhanced` dataset bug.
  - Pass 2 (`t07-v2`, post-fix confirmation): `.scratch/verify-knowweave/t07-v2/` (`desktop-t07-v2.transcript.json`: 86/86 steps, 0 console/page/HTTP errors; `mobile-t07-v2.transcript.json`: 29/29 steps, 0 errors, 0px horizontal overflow; `t07-v2-checks.json`; PNGs `desktop-habits-fixed.png`, `desktop-kb-fixed.png`, `desktop-memlab-fixed.png`, `desktop-chat-tune-v6.png`, `mobile-habits-fixed.png`, `mobile-kb-fixed.png` all visually inspected).
- **Independent Two-Axis Code Review (Standards + Spec):**
  - Round 1 caught 4 Blockers & 9 Majors (all resolved); Round 2 returned **APPROVE (0 Blockers, 0 Majors)**.
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-07` onto `main`; full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 166.95s (`293 passed` in pytest, 173 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.

