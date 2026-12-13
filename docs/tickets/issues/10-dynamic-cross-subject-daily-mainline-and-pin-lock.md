# 10: 今日主线跨专业实时改道、主线锁定图钉与首页闪卡闭环修复

**What to build:** 彻底解决“换专业不更新”的顽疾——无论学习者当初设定的是什么专业，只要今天在对话、笔记、网课或刷题中开始学习全新领域或具体子方向，首页的今日主线（`Daily Mainline`）和当天尚未完成的学习任务当场跟着切换到正在学的内容上来（当天已经打勾完成的打卡记录原样保留；旁边提供小图钉让不想被打乱当日安排的人手动锁住今日主线）；发现前置基础薄弱自动插到最前面先补，快遗忘的旧知识按时端出提醒复习，兴趣延伸与跨学科关联完全围绕真实已学和正在学的知识往外生长，绝不拿死模板充数；同时修通首页生成复习卡弹窗按钮与快速刷闪卡评分实时刷新闭环。

**Blocked by:** 02: 单一 Pydantic 配置真值、全局默认零点切日时钟与个人资料单源对齐, 09: 概念掌握度双轨状态机（双证据从严 + 用户手标掌握 + 错题温和回落）与清爽知识网

**Status:** resolved

- [x] 预设「计算机」目标并完成 1 项当日打卡后，在对话或笔记中开展跨专业新主题（如外语或数学新专题）实质学习：今日主线与未完成计划块立即清除旧缓存并切换至新主题（已完成打卡项保留不丢，且不调用额外小模型重读聊天原文）；点亮「锁定今日主线」图钉后，跨科探索仅记录真实学习时长与概念事件而不改写当日剩余计划块。
- [x] 全新空库未产生真实学习行为时不输出死模板推荐；产生真实已学/在学概念后，前置补漏、到期复习、纵向延伸与跨学科关联 100% 源自真实概念图谱邻域与遗忘曲线。
- [x] 首页详情弹窗点击生成新复习卡按钮可正常触发生成并送入草稿箱；首页快速闪卡评 `1` 分（没想起来）自动重排入本轮尾部，且每次评分后上方今日已复习计数与计划进度即时同步刷新。

## Comments

### 2026-12-13 — Track C-Daily (`feat/ticket-10`) 实现与独立验证证据

- **公有 TDD 接缝（Seams S1–S4）与核心改动**：
  - **S1/S2（实时跨专业主线改道 + Pin Lock）**：`backend/app/learn/planner.py` 新增单调 `rowid` 双流焦点检测（`_detect_today_live_focus` + `plan_goal_epoch.<date>` + `_is_isolated_note_path` 隐私目录隔离）、`_reroute_plan_to_focus`（严格保留全部 `done=True` 打卡块、清除旧缓存未完成块、0 额外 LLM 调用）、`get_mainline_pin` / `set_mainline_pin`（持久化于 `learner` 表 `plan_pin.<date>` 并同步 `plans.payload`，无需改动 `db.py`）与 `POST /api/learn/plan/pin`；`record_chat_activity` 在锁定主线时仅记录真实学习时长、`actual_explore` 与概念行为事件，在未锁定且针对已完成块追问时保留其余未完成块。
  - **S3（零死模板空态 + 100% 真实图谱/FSRS 推荐）**：`backend/app/learn/learner.py` 新增 `_has_real_learning_behavior()`（严格遵守 `vault.store.is_isolated_path`，默认 `_private` 与自定义 `private_folders` 均不计入）并向 `adaptive-home` 暴露 `has_real_learning` / `recommendations_source` / `recommendations`；`planner.recommendations()` 批量计算前置可提取率并用 `due_cards(limit=80)` 后置过滤防止错题卡饿死概念闪卡；`planner.vertical_extensions()` 优先锚定当前实时改道主线学科大类；`frontend/js/daily_home.js` 移除空库死模板推荐卡与写死跨学科正则兜底。
  - **S4（弹窗生成闪卡草稿箱 + 快速闪卡评 1 分重排与进度同步 + 跨轨衔接）**：`backend/app/api/learn.py` 在 `POST /api/learn/cards/{id}/review` 中持久化并返回 `today_reviews`、`plan_progress` 与 `plan`，`POST /api/learn/ai-arrange {kind: "review"}` 不再误触发 `regenerate=True`；`planner._hydrate_plan_metrics` 按非错题 `review_logs` 统计 `today_reviews` 并原生合入 Ticket 09 `manual_unchecked` 保护；`frontend/js/daily_home.js` 抽取共享 `_triggerAiGenFlashCards`（弹窗与卡片入口统一送入 `study_drafts` 并展示「已暂存至草稿箱待审阅」+ `#btnModalOpenDrafts`）、弹窗按卡 `id` 去重、快速闪卡评 `1` 分自动排入本轮尾部（`data-requeued="1"` / `本轮重现`）并基于逻辑日 `plan.date` 即时同步 `#dailyTodayReviewsBadge` 与顶部进度环。

- **自动化测试与静态门禁**：
  - `pytest`（10 个核心及回归测试文件，含新建 `backend/tests/test_daily_mainline_and_pin.py` 8 个用例）：**90 passed in 17.86s**（`test_daily_mainline_and_pin.py`, `test_learn.py`, `test_daily_dynamic_engine.py`, `test_fresh_user_init.py`, `test_dual_track_mastery_and_graph.py`, `test_drafts_staging_gate.py`, `test_clean_rag_and_v6_memory.py`, `test_settings_and_rollover.py`, `test_stress_report_fixes.py`, `test_core.py`）。
  - `node --check frontend/js/daily_home.js` & `node --check frontend/js/today_rec_store.js`：**OK**。
  - Zero-Emoji 扫描（`[\U0001F300-\U0001FAFF\U0001F1E6-\U0001F1FF]`）：**0 hits**。
  - `python -m app.harness.eval_suite`：**18/18 passed (`pass_rate: 1.0`)**。

- **独立双视口 `/verify-knowweave` 实机验收（0 console / 0 page / 0 HTTP errors，进程零残留）**：
  - **空库冷启动 (`t10-v1-blank`)**：`.scratch/verify-knowweave/t10-v1/blank/blank-desktop.transcript.json`（19/19 PASS），验证 `#btnObSkip` 后零死模板卡片、`#dailyEmptyHonestHint` 可见、全部推荐接口诚实空态。
  - **演示数据全流程 (`t10-v1`，desktop `1440x900` + mobile `390x844`)**：`.scratch/verify-knowweave/t10-v1/` 共 8 份 transcript（137/137 PASS），覆盖预设 CS 目标打卡 -> 跨科数学/笔记实时主线切换（已完成打卡保留）-> Pin Lock 锁定与跨刷新持久化 -> 锁定时跨科探索仅记录事件与时长不改写计划块 -> 详情弹窗生成新复习卡暂存草稿箱（正式 `review_cards` 零新增）-> 快速闪卡评 `1` 分重排尾部与计数/进度环同步 -> 移动端无横向溢出与解锁持久化。
  - **Code Review 修复后终验 (`t10-v2`，desktop `1440x900` + mobile `390x844`)**：`.scratch/verify-knowweave/t10-v2/` 共 4 份 transcript（85/85 PASS），重点复验重复排队状态下弹窗卡列表去重（`共 3 张`）、`#btnModalGenCards` -> `#btnModalOpenDrafts` 草稿箱分流、`0 -> 1 -> 2 -> 3 -> 4` 实时复习计数与 `review` 块自动勾选、Pin Lock 双端持久化及移动端 `scrollWidth=390 <= clientWidth=390`。

- **独立双轴 Code Review（Standards + Spec）修复闭环**：
  - 修复全部 8 项 MAJOR 与多项 MINOR：统一使用 `vault.store.is_isolated_path` 守卫隐私目录、拆分双流焦点水位防同秒覆盖、修复已完成块追问误清未完成块、`due_cards(limit=80)` 防止错题卡饿死概念闪卡、`vertical_extensions()` 优先实时主线学科、批量化前置可提取率避免 N+1、合入 `plan.date` 切日时钟与共享 `_triggerAiGenFlashCards`/弹窗卡片去重，并补充 2 条专项回归测试。
- **Root Merge Integrator Gate**: Rebased and merged `feat/ticket-10` onto `main` (and updated `.agents/skills/verify-knowweave/features/daily-and-onboarding.md` with new Daily Mainline/Pin Lock/Flashcard selectors); full `backend\.venv\Scripts\python.exe scripts\preflight.py` passed 6/6 gates in 78.95s (`327 passed` in pytest, 173 frontend/mobile files SHA-256 identical, 43 JS modules valid, zero color Emoji, `eval_suite` passed). Ticket closed as `resolved`.
