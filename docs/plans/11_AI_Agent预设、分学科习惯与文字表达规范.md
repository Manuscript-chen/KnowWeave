# 专项子方案 11：AI Agent 预设、分学科习惯与文字表达规范

| 文档属性 | 内容说明 |
|---|---|
| **隶属总框架** | [知络总架构与板块规划书](../总架构与板块规划书.md) |
| **分工定位** | 负责全站内置 AI Agent 静态预设资产（6 种导师人设、5 种对话模式预设、8 种深度笔记风格、8 个斜杠命令、8 套渐进披露内置技能、6 档学段冷启动映射）、多技能与分步白板同流协奏规范（解除 4 句正文字数锁与技能互斥）、受控 5–8 槽位「中间态」温和自适应习惯引擎（真实学习统计纯规则零费率注入 + 间隙轻量云端提炼带遗忘衰减 + 严防私自唤醒本地模型）、全 AI 产物草稿箱统一审核门禁，以及 E0 零额外延迟表达洁净引擎 |
| **当前状态** | `[部分落地]`（核心预设库、4 层正交裁决、`T1–T5` 白名单、分学科习惯、分步白板与 E0 表达清洗均已入主线并通过 210 项后端回归；`seed.py:131` 白板 4 句锁解除、`default_note_style` 由 `outline` 切为 `deep_logic`、5–8 受控习惯槽位与真实学习统计规则注入、`memory` 写前硬闸、全产物草稿箱门禁、移动端直连裁决及日常/开发者分层待按第 11 节推进） |
| **核心代码范围** | [seed.py](../../backend/app/harness/seed.py)、[prompts.py](../../backend/app/harness/prompts.py)、[protocol.py](../../backend/app/harness/protocol.py)、[assembler.py](../../backend/app/harness/assembler.py)、[expression.py](../../backend/app/harness/expression.py)、[hooks.py](../../backend/app/harness/hooks.py)、[session_end.py](../../backend/app/harness/session_end.py)、[tools.py](../../backend/app/harness/tools.py)、[learner.py](../../backend/app/learn/learner.py)、[planner.py](../../backend/app/learn/planner.py)、[registry.py](../../backend/app/providers/registry.py)、[api/harness.py](../../backend/app/api/harness.py)、[api/learn.py](../../backend/app/api/learn.py)、[onboarding_goals.js](../../frontend/js/onboarding_goals.js)、[studio_view.js](../../frontend/js/studio_view.js)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)、[markdown.js](../../frontend/js/markdown.js)、[chat_view.js](../../frontend/js/chat_view.js)、[mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js) |
| **最后核验日期** | 2026-12-13（基于仓库源码核验与 2026-12-13 公开版规划校准定稿；后端 `pytest -q` 210 passed，覆盖 22 个测试文件；实码行号与目标差已对照标明） |
| **关联子方案** | [01 今日与对话联动](./01_今日与对话双向联动设计.md)、[02 笔记内核](./02_笔记内核与Obsidian兼容设计.md)、[06 记忆与上下文](./06_记忆系统与上下文工程设计.md)、[10 Agent Harness](./10_Agent_Harness工程内核与项目实战设计.md)、[13 前端视觉规范](./13_前端UI视觉设计系统与组件规范.md)、[16 多语言国际化](./16_多语言国际化与跨语种翻译体系设计.md)、[19 可调参数总字典](./19_全站可调参数总字典与场景调优手册.md)、[21 问题汇总](./21_项目问题与错误全量汇总.md) |

---

## 1. 目标与验收效果

**一句话目标**：建立由「4 层正交预设资产 + 多技能融合分步白板 + 受控有界「中间态」习惯演进 + 零额外 LLM 延迟表达洁净引擎 + 全产物草稿箱确认门禁」构成的内容与表达治理体系，使知络在中英全链路双语优先与桌面/手机双端下持续输出清晰平实、深度推导、忠于事实的教学文本与界面文案。

可测量的最终效果：

1. **正交优先零串味**：6 种导师人设、5 种对话模式、分学科讲解习惯与 3 档资料严格度按 `L1 > L2 > L3 > L4` 严格裁决，全站业务场景全部收口至 `T1–T5` 物理槽位白名单（`test_l1_l2_l3_conflict_resolution_matrix` 与 `test_t1_to_t5_assembler_whitelist_contracts` 100% 通过）。
2. **「中间态」受控有界习惯与统计注入**：融合 `tools.py` 7 类与分学科需求收敛至 **5–8 个受控核心习惯槽位**，整段 `<learner>` 严格收敛在 `MAX_INSTRUCTION_TOKENS = 240` 以内并保留 `#强项 / #弱项 / #目标`；本地纯规则以 **0 费率** 实时注入真实学习天数、坚持总天数、笔记与复习次数，间隙轻量云端提炼（受双轨预算与遗忘衰减控制，零私自唤醒本地模型）。
3. **E0 表达洁净零额外模型耗时**：`sanitize_learner_text` 与 `lint_expression` 纯本地正则执行，单条 4,000 字回复清洗耗时 `< 5ms`、额外 LLM 调用次数为 `0`；完整保护围栏代码块（```` ``` ```` 与 `~~~`）、行内代码与 LaTeX 公式，同时对财务/算法审计与网安课程触发学科白名单豁免。
4. **渐进披露技能零误触与多技能协同**：默认协议 `hybrid_bc` 仅向模型暴露 `<= 10` 项严格 Schema 核心工具与精简技能目录；「图的最短路径」等图论问题触发 `visual` 技能的误触率为 `0%`；多选技能并在 `<turn_skills>` 协奏生效，单条程序性技能正文受 `SKILL_MAX_CHARS = 2400` 硬上限保护并支持 14/30 天老化治理。
5. **分步白板取消 4 句锁与深度协同交付（ADR 0006）**：解除 `seed.py:131`「正文不超过 4 句」限制与技能互斥覆盖，实现「白板图解 + 深度推导文本 + 参考库 `[n]` + 多选技能 + 内嵌可展开代码题」在同一回答流融合输出；开启 `visual` 技能时保留思考预算 `medium`（`6144` tokens）与总输出上限 `>= 16384` tokens 防截断保护，支持最近 `3` 张白板的 `<visual_continuity>` 延续并脱水历史 SVG。
6. **默认 `deep_logic` 生成与草稿箱统一把关**：新生成笔记与 `session_end` 结课总结目标默认体裁定为 `deep_logic`（单篇可按需切回 `outline` 等 8 种风格），所有 AI 生成的笔记、复习卡与题目统一停靠草稿箱（`drafts` / `study_drafts`）经学习者确认后入正式仓库；中英双语全链路完整覆盖（`ja` 维持轻量化实验壳）。

---

## 2. 子架构与数据流

```mermaid
flowchart LR
    subgraph Assets["静态预设资产库 (seed.py / onboarding_goals.js)"]
        P["6 大导师人设 (L3 语气)"]
        M["5 大模式预设 (L1 流程与工具权限)"]
        NS["8 种笔记风格 (目标默认 deep_logic) + 8 斜杠命令"]
        SK["8 套内置技能 (多选协奏) + SKILL.md + 3 套学习包"]
        ED["6 档学段中英优先映射 (EDUCATION_TAXONOMY)"]
    end

    subgraph Habits["受控中间态习惯卡与行为统计 (learner.py / planner.py)"]
        FAM["7 大学科族群归类与 5-8 受控核心习惯槽位"]
        STAT["本地纯规则零费率注入: 学习天数 / 坚持天数 / 笔记 / 复习"]
        DIST["间隙轻量云端提炼 + 遗忘衰减 (零唤醒本地模型)"]
    end

    subgraph Gate["4 层正交组装与同流协奏 (prompts.py / assembler.py)"]
        L4["L1 模式 > L2 学科习惯 > L3 人设 > L4 资料边界"]
        SYN["白板 + 深度推导文本 + RAG [n] + 多技能 + 内嵌代码题"]
        KV["静态冻结前缀 + learner_delta + visual_continuity + 输出防截断"]
    end

    subgraph Expr["E0 表达洁净与草稿箱确认门禁 (expression.py / session_end.py)"]
        SAN["strip_thinking + sanitize_learner_text (代码/公式保护)"]
        DRAFT["全部 AI 笔记 / 复习卡 / 题目 -> 草稿箱用户确认后入库"]
        UI["单一自定义 AI 导师头 + 双语自然 UI"]
    end

    Assets --> Gate
    Habits --> Gate
    Gate --> Expr --> DRAFT
    Expr --> UI
```

架构说明：

1. **静态资产统一播种与体裁目标切换**：后端启动时由 [seed.py](../../backend/app/harness/seed.py#L179-L230) `on_startup()` 幂等写入 `personas`、`templates`、`skills`、`hooks`、`tool_policies` 与 `settings.harness`，同时触发 `protocol.curate_stale_skills()` 清理老化非内置技能；`default_note_style` 实码现值为 `"outline"`（`seed.py:21`），Phase 3 目标切换为 `"deep_logic"`（深度推演风格）；前端离线直连由 [mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js#L1429-L1536) 镜像维护 `DIRECT_BUILTIN_SKILLS` 保障无后端可用。
2. **「中间态」受控习惯卡与统计零费率闭环**：[learner.py](../../backend/app/learn/learner.py) 管理学习画像、节奏信号与 8 臂 Thompson 采样，按 **ADR 0004** 与 **ADR 0005** 收敛为受控 **5–8 个核心习惯槽位**：本地纯规则零费率从 [planner.py](../../backend/app/learn/planner.py) / `review_logs` / `notes` 汇总实际学习天数、坚持总天数、笔记与复习次数写入 `<learner>`，间隙轻量云端提炼负责温和微调与遗忘衰减，且全程严控后台本地模型防唤醒锁。
3. **多技能白板同流协奏与白名单隔离**：解除 `seed.py:131` 的 4 句正文字数锁与技能互斥后，分步白板与深度推导正文、RAG `[n]` 引用、多选技能（`<turn_skills>`）及内嵌代码题卡片在同一回答流协同共存（保留 `>=16384` 输出上限防截断）；全部非主对话场景经 [assembler.py](../../backend/app/harness/assembler.py#L240-L319) `build_scenario_prompt()` 按 `T1–T5` 槽位白名单物理过滤。
4. **零延迟洁净与全产物草稿箱门禁**：所有结构化与对话出口经 `strip_thinking()` 与 `expression.sanitize_learner_text()` 零额外模型耗时清洗；所有 AI 生成的笔记、复习卡与题目均先行落入草稿箱（`drafts` / `study_drafts`），由学习者审阅确认后再写入正式 `vault/` 或题库/复习库。

---

## 3. 功能规格与情节流程

### 3.1 六大导师人设、五大场景模式预设与四层正交裁决 `[已落地]`

目的：将「互动流程与工具权限（L1）」「分学科讲解习惯（L2）」「说话口吻人设（L3）」「资料真实边界（L4）」拆成四层正交控制面，消除多套开关互抢主导权，并支持自定义人设 CRUD 与模式热切换。

#### 内置六大导师人设清单（[seed.py:33-40](../../backend/app/harness/seed.py#L33-L40) & [prompts.py:502-518](../../backend/app/harness/prompts.py#L502-L518)）

| ID | 中文名称 | 默认绑定模式 | 语气定位（L3 纯口吻） | 三语内置支持 |
|---|---|---|---|---|
| `assistant` | 通用助手 | `chat` | 熟悉课程的学长当面答疑：先给核心直觉，顺着思路讲清道理 | 中文 / `_PERSONA_PROMPTS_EN` / `_PERSONA_PROMPTS_JA` |
| `tutor` | 引导式导师 | `tutor` | 温和耐心，先激活旧知再用直觉例带入，单步提问等待回应 | 中文 / `_PERSONA_PROMPTS_EN` / `_PERSONA_PROMPTS_JA` |
| `professor` | 严谨教授 | `tutor` | 注重概念边界、公理前提、逐步推导与典型例题，平实严谨 | 中文 / `_PERSONA_PROMPTS_EN` / `_PERSONA_PROMPTS_JA` |
| `coach` | 考试教练 | `tutor` | 直指高频考点、标准第一步动作与易丢分细节，干脆利落 | 中文 / `_PERSONA_PROMPTS_EN` / `_PERSONA_PROMPTS_JA` |
| `student` | 好奇的同学（费曼互换） | `feynman` | 扮演刨根问底的同学，对逻辑跳步追问并举反例试探边界 | 中文 / `_PERSONA_PROMPTS_EN` / `_PERSONA_PROMPTS_JA` |
| `quizmaster` | 出题核对官 | `quiz` | 课堂口述风格出变式题，批改直指卡壳步骤与下次避坑法 | 中文 / `_PERSONA_PROMPTS_EN` / `_PERSONA_PROMPTS_JA` |

#### 内置五大场景模式预设（[prompts.py:272-393](../../backend/app/harness/prompts.py#L272-L393)）

| 模式 ID | 中/英/日标签 | 只读锁 | 工具权限覆盖（`tool_policies`） | 禁派子代理角色 | L1 压制 L2/L3 行为 |
|---|---|---|---|---|---|
| `chat` | 自由对话 / Open Study Dialogue / 自由学習対話 | 否 | 无额外覆盖 | 无 | 放行全量匹配习惯与工具 |
| `tutor` | 引导式教学 / Guided Tutor / ガイド付きチューター | 否 | `write_practice_file: deny` | 无 | 维持单步启发，需用户确认后才切至 `chat` |
| `feynman` | 费曼互换 / Feynman Peer / ファインマン学習 | 是 | 10 项写/解题工具全部 `deny` | `solver/researcher/critic/quizmaster` | 清空全部讲解习惯与 `#方法`，屏蔽错题穿插，人设尾追 L1 优先声明 |
| `quiz` | 出题核对 / Practice & Quiz Coach / 演習・クイズ | 否 | `write_practice_file: ask` | 无 | 仅保留匹配 `随堂检验/巩固/互动检验/错因/测验` 分类的习惯，隐藏 `#方法`，人设尾追 L1 优先声明 |
| `reading` | 精读溯源 / Deep Reading / 精読・出典確認 | 是 | `write_practice_file`、`edit_project_file`、`run_project_check` 全部 `deny` | `solver` | 过滤 `代码规范` 与发散类比类习惯，隐藏 `#方法`，人设尾追 L1 优先声明 |

- 触发：
  1. 用户在对话页输入栏模式胶囊或 `+` 菜单切换会话模式/人设，或在「设置 → 教学角色（`personas`）」新增、编辑、删除自定义角色。
  2. 任意后台 AI 任务（出题、批改、总结、规划、提取等 16 个场景）调用 `assembler.build_scenario_prompt()`。
- 流程：
  1. **前端查询与更新**：`chat_view.js:234` 启动时拉取 `GET /api/harness/personas` 与 `GET /api/harness/presets`；在工坊页由 [studio_harness_panel.js:1154-1271](../../frontend/js/studio_harness_panel.js#L1154-L1271) `renderPersonas()` 提供内联新建表单（`#newPersonaFormCard`）与卡片抽屉编辑，分别调用 `POST /api/harness/personas`、`PUT /api/harness/personas/{pid}`、`DELETE /api/harness/personas/{pid}`，成功后刷新 `this.app.chat.refreshMeta()`。
  2. **静态系统前缀组装**：每轮对话由 [agent.py:1462-1470](../../backend/app/harness/agent.py#L1462-L1470) 调用 [prompts.py:521-642](../../backend/app/harness/prompts.py#L521-L642) `build_static()`；按 `resolve_reply_language()` 确定 `zh-CN / en / ja`，读取 `persona` 并在 `mode in ("feynman", "quiz", "reading")` 时自动尾追 L1 优先声明；依次拼接人设、模式规则、语言策略、L0 表达约束、严格度（L4）、图解档位、拓展边界与块格式规范。
  3. **模式切换作废声明**：当会话中途切换模式时，[agent.py:1414](../../backend/app/harness/agent.py#L1414) 调用 [prompts.py:438-453](../../backend/app/harness/prompts.py#L438-L453) `build_mode_switch_notice(from_mode, to_mode, lang_code)`，作为一次性动态声明告知模型旧模式限制已失效并交代新模式边界，同时保持静态系统前缀字节不变以保护 KV 缓存。
  4. **模式级工具拦截**：工具执行前调用 [prompts.py:419-435](../../backend/app/harness/prompts.py#L419-L435) `evaluate_mode_tool_policy()` 检查 `MODE_PRESETS[mode]["tool_policies"]` 与 `denied_subagent_roles`，命中 `deny` 直接返回面向教学场景的拦截说明。
  5. **后台任务白名单装配**：16 类非对话场景统一经 [assembler.py:240-319](../../backend/app/harness/assembler.py#L240-L319) `build_scenario_prompt()` 按 `TEMPLATE_CONTRACTS`（`T1`–`T5`）仅装入白名单槽位（如 `T2` 物理屏蔽 `memory/graph/logic_dag` 且 `learner` 使用 `task_kind="quiz"`；`T5` 物理屏蔽全部画像槽位），被拦截槽位记入 `AssembledPrompt.blocked_slots`。
- 用户可见效果：
  - 工坊角色页呈双列卡片列表，每张卡片展示角色名、推荐模式徽章（如 `引导教学`）、一句话定位说明与「自定义」折叠抽屉（内置 6 角色隐藏删除钮，自定义角色显示「删除」）。
  - 点击「+ 新建角色」在页内展开带强调色边框的内联表单卡片，输入名称并提交后 100ms 内 Toast 提示「已创建角色：`<名称>`」并即时出现在对话选择器中。
  - 在「费曼互换」下即使搭配「严谨教授」人设，AI 仍严格只追问前提与反例、仅用温和严谨口吻提问；试图触发写笔记或解题子代理时收到模式拦截提示并给出切换建议。
  - 异常回退：试图删除内置角色时后端返回 `HTTP 400`，文案为「内置人格不可删除（可以修改）」。
- 数据写回：SQLite `personas` 表（字段 `id/name/description/system_prompt/settings/builtin/created`）；会话切换模式写回 `sessions.mode` 与 `sessions.meta.pending_mode_switch`。
- 验收标准：
  1. `GET /api/harness/personas` 初始返回 6 条 `builtin=1` 记录；`GET /api/harness/presets` 返回 5 条模式预设。
  2. `feynman` 搭配 `professor` 构建的静态前缀包含「L1 场景模式优先于 L3 语气人设」，`<learner>` 包含「模式裁决」且不含 `#方法`，动态上下文零 `<wrong_questions>`。
  3. 英文与日文下 6 个内置角色产出 6 份互异静态提示词（`len(en_prompts) == 6` 且 `len(ja_prompts) == 6`），英文提示零汉字泄漏。

---

### 3.2 八种深度笔记风格体例与八个斜杠快捷命令 `[已落地]`

目的：为会话结课沉淀提供 8 套结构差异显著的深度笔记体例，并为高频对话动作提供 8 个一键展开的 `/` 快捷指令，同时支持用户在设置页内联修改与扩展。

#### 八种内置深度笔记风格（[seed.py:42-83](../../backend/app/harness/seed.py#L42-L83)）

| 风格 ID | 名称 | 核心版式骨架（`structure`） | 篇幅与体例特征 |
|---|---|---|---|
| `deep_logic`（Phase 3 目标默认） | 深度推演（本质与因果） | 核心洞察 → 问题起点与底层模型 → 逐步推导 → 具体算例 → 易混对比表 → 完整逻辑链与一句话 | 第一性原理因果链，配 `> [!abstract]`、`> [!example]`、`> [!info]`、`> [!success]`；2026-12-13 定稿为新生成笔记与 `session_end` 总结草稿目标默认体裁 |
| `outline`（实码现默认） | 大纲层级（深度逻辑） | 核心洞察 → 因果脉络与逐步推导 → 核心公式与机制 → 具体算例 → 对比与易错边界 → 完整逻辑链 | 清晰标题层级推进「为什么需要 → 怎么推导 → 算例验证 → 易错边界 → 一句话本质」；当前 `seed.py:21` 与 `prompts.py:666` 默认值，Phase 3 迁为可按需切换备选 |
| `cornell` | 康奈尔笔记 | 核心洞察 + `5–8` 组双列推演表格（线索提问 × 深度推演笔记）+ 具体算例 + 底部总结 | 严格两列 Markdown 表格，每格完整写透推导与因果 |
| `atomic` | 原子卡片 | `3–6` 张二级标题独立概念卡（问题动机 / 核心公式 / 失效边界 / `[[双链]]`）+ 因果路径汇总 | 每卡独立可复用于间隔复习 |
| `qa` | 问答式 | `5–7` 组由浅入深连续因果追问链 + `> [!success] 一句话` | 呈现导师与学习者面对面推演脉络 |
| `textbook` | 教科书式 | 背景动机 → 严格定义与前提 → 核心性质与逐步推导 → 典型例题 → 易混辨析与思考题 | 学术严谨、符号精确、含完整解答与反例 |
| `onepage` | 一页纸速记 | 一句话本质 + 核心公式速查表 + 3 个高频踩坑点 + 完整因果链 | 高密度精华（`seed.py:76` 要求 `400–650` 字，`session_end.py:28` 写 `450–650` 字，考前 30 秒速查） |
| `vocab` | 语言学习（词汇-例句-辨析） | 核心表达 → 双语语境例句 → 易混近义辨析表 → 搭配与 2 句仿写练习 | 面向外语精读与迁移写作 |

#### 八个内置斜杠快捷命令（[seed.py:85-94](../../backend/app/harness/seed.py#L85-L94)）

| ID | 触发命令 | 展开提示词模板（`{input}` 替换为命令后正文，缺省为「当前话题」） |
|---|---|---|
| `explain` | `/解释` | `用通俗的语言解释：{input}` |
| `example` | `/举例` | `为{input}举一个具体、贴近生活的例子，并说明它体现了什么。` |
| `quiz` | `/出题` | `围绕{input}出 3 道由易到难的题，每题使用 quiz 代码块。` |
| `compare` | `/对比` | `用表格对比：{input}（相同点、不同点、各自适用场景）。` |
| `draw` | `/画图` | `用图解说明{input}（优先 mermaid 或 plot 代码块）。` |
| `summary` | `/总结` | `把我们目前的对话总结成 5 条要点。` |
| `feynman` | `/费曼` | `我现在用自己的话讲一遍{input}，请你挑出讲得不清楚或错误的地方。` |
| `plan` | `/计划` | `根据我的目标和掌握情况，给出接下来一周的学习计划：{input}` |

- 触发：
  1. 在对话输入框键入 `/`（不含空格）触发斜杠补全浮层；发送 `/命令 内容` 触发后端模板展开。
  2. 在会话顶栏点击「总结入库」或在草稿箱复审弹窗切换风格触发 `T3` 总结重排。
  3. 在「设置 → 模板与命令」直接新建、编辑或删除自定义笔记风格与斜杠命令。
- 流程：
  1. **斜杠补全与展开**：[chat_view.js:5118-5142](../../frontend/js/chat_view.js#L5118-L5142) 监听输入框 `input` 事件，按前缀过滤 `this.meta.commands`（来源 `GET /api/harness/commands`，含 8 项内置命令及已启用插件命令），渲染 `#slash-{slotIdx}` 弹出菜单；选中后自动补齐 `/命令 ` 并聚焦输入。发送后由 [agent.py:1347,1370](../../backend/app/harness/agent.py#L1347) 调用 [prompts.py:645-662](../../backend/app/harness/prompts.py#L645-L662) `expand_slash()` 替换 `{input}`。
  2. **笔记风格重排、默认 `deep_logic` 对齐与草稿箱确认**：结课总结调用 [session_end.py:246-350](../../backend/app/harness/session_end.py#L246-L350) `create_draft(session_id, style_id)`，通过 `prompts.note_style()` 查 `templates` 表（2026-12-12 实码读取 `seed.settings()["default_note_style"] = "outline"`，Phase 3 校准切换为 `"deep_logic"` 作为默认生成体裁，同时支持用户在复审弹窗或单篇总结按需切换回 `outline` 等任一风格）；经 `assembler.build_scenario_prompt("session_summary", ...)`（`T3` 白名单）封装对话正文、标黄重点与脱水后的白板摘要调用 `llm_for("summarize")` 生成 JSON（失败回退 `_repair_and_parse_json()` 与 `MARKDOWN_FALLBACK_PROMPT`），经 `expression.sanitize_learner_text()` 清洗后**一律停靠草稿箱（`drafts` 表）由用户编辑确认后再入正式 `vault/`**。
  3. **内联 CRUD**：[studio_harness_panel.js:1274-1437](../../frontend/js/studio_harness_panel.js#L1274-L1437) `renderTemplates()` 调用 `GET /api/harness/templates?kind=note_style` 与 `?kind=prompt`，双栏展示并支持 `POST /api/harness/templates`、`PUT /api/harness/templates/{tid}`、`DELETE /api/harness/templates/{tid}`（自动补齐 `/` 前缀）。
- 用户可见效果：
  - 输入 `/` 后 30ms 内在输入框上方弹出斜杠命令列表，每项显示命令名（等宽强调色）、插件来源标签（如有）与前 75 字模板预览；点选即回填。
  - 总结复审弹窗默认按深度推演骨架（目标 `deep_logic`）生成草稿，用户可在弹窗内自由切至「大纲层级」或「康奈尔笔记」等风格重排，确认「存入笔记并更新知识网 →」后方才写入正式仓库，同时隐藏内部 `session_id`/`session_title` frontmatter。
  - 模板管理页内联展开新建卡片，内置项标为「内置可改」并保留「保存命令/保存模板」钮，自定义项额外展示「删除」钮；尝试删除内置模板返回 `HTTP 400`「内置模板不可删除（可以修改）」。
- 数据写回：SQLite `templates` 表（`id` 格式 `style:<id>` 或 `prompt:<id>`、`kind` 为 `note_style` 或 `prompt`）；结课与单条总结草稿写回 `drafts` 表待确认后落盘 `vault/*.md`。
- 验收标准：
  1. `GET /api/harness/templates?kind=note_style` 初始返回 8 条；`GET /api/harness/commands` 初始返回 8 条内置命令加上已启用插件命令。
  2. 输入 `/出题 二叉搜索树` 后 `expand_slash()` 返回 `("围绕二叉搜索树出 3 道由易到难的题，每题使用 quiz 代码块。", "/出题")`。
  3. Phase 3 切换 `default_note_style = "deep_logic"` 后，调用 `create_draft(sid)` 不传 `style` 默认产出含 `> [!abstract]` 与因果链的 `deep_logic` 草稿（存入 `drafts` 且 `status='pending'`，确认前零正式笔记落盘）；切换 `cornell` 与 `outline` 风格产出结构显著不同且 `lint_expression()["ok"] == True`。

---

### 3.3 八套渐进披露内置技能、三层零代码学习包与老化治理 `[已落地]`

目的：以「技能管教法、工具管动作」的边界实现 8 套内置专项教学技能的渐进披露按需加载，同时兼容开放 `skills/<id>/SKILL.md` 文件格式、移动端 8 套直连镜像技能与 3 套 `.kwpack.json` 零代码学习包，并引入 `2400` 字上限与 `14/30` 天老化治理。

#### 八套内置技能与发现目录（[seed.py:96-162](../../backend/app/harness/seed.py#L96-L162) & [protocol.py:51-60,373-393](../../backend/app/harness/protocol.py#L51-L60)）

| 技能 ID | 名称 | Discovery 目录提示（`SKILL_DISCOVERY_HINTS`） | 关联工具 | 关键特性 |
|---|---|---|---|---|
| `socratic` | 引导式教学（先问再讲） | 要求提问引导/不直接给答案 | 无 | 附 `TUTOR_TONE_EXAMPLE`，单步启发等待作答 |
| `quiz_check` | 出题与错题核对 | 出变式题、按笔记出题或核对错题 | `search_notes`, `read_note`, `create_quiz`, `calculate` | 附 `QUIZ_TONE_EXAMPLE`，先查真实笔记再命题 |
| `summary_outline` | 总结入库与逻辑链梳理 | 列本轮薄弱点、总结入库或写笔记提纲 | `get_logic_dag`, `write_note_outline` | 附 `SUMMARY_TONE_EXAMPLE`，先读逻辑链再写提纲 |
| `math` | 数学推导与验算 | 分步公式推导、证明或验算 | `calculate`, `verify_math` | LaTeX 分步变形 + SymPy 先验算后输出 |
| `visual` | 分步白板与交互图解 | 明确要求画图/流程图/函数图（非图论） | 无 | 5 节白板建模规范，排除「图论/图的最短路径」误触 |
| `code` | 代码讲解与验证 | 写/改/排错或逐行讲代码 | `verify_code_snippet` | 沙箱运行检验后再逐行拆解边界与坑点 |
| `exam` | 考研真题风格 | 考研真题与考点剖析 | `create_quiz` | 标考点 → 通法与提速 → 阅卷易丢分细节 |
| `research` | 资料精读与溯源 | 严格对照教材/笔记并标 `[n]` 出处 | `search_kb`, `search_notes` | 严格依据原文，未覆盖处直说「资料未覆盖」 |

- 触发：
  1. 默认协议 `hybrid_bc` 下每轮会话静态前缀注入精简技能目录，模型判断意图匹配后调用 `load_skill(skill_id)` 按需读取正文；或在对话输入栏通过「分步白板」常驻钮 /「技能」多选浮窗显式勾选。
  2. 用户在「设置 → 技能工坊」测试语境触发、编辑技能细则、新建自定义技能，或在「设置 → 扩展能力 → 学习包」开关/导入 `.kwpack.json` 零代码学习包。
  3. 后端启动或调用 `POST /api/harness/skills/curate` 触发老化巡检；模型通过冷工具 `manage_skill` 创建/修补/归档/恢复程序性技能。
- 流程：
  1. **渐进披露与多选共存加载**：[protocol.py:131-180](../../backend/app/harness/protocol.py#L131-L180) `list_all_enabled_skills()` 汇总 SQLite `skills` 表（过滤 `status != 'archived'`）、磁盘 `skills/*/SKILL.md`（`_parse_local_skill_md()` 仅在发现阶段暴露 `name + description`）及已启用插件技能；[protocol.py:396-437](../../backend/app/harness/protocol.py#L396-L437) `build_progressive_skill_section()` 按当前语言（`zh / en / ja`）输出精简目录。用户可同时多选多项技能共存生效，由 [agent.py:1506-1546](../../backend/app/harness/agent.py#L1506-L1546) 合并注入尾部 `<turn_skills>`（支持与「分步白板」及各学科技能协同叠加），保持静态系统前缀字节稳定以保护 KV 缓存。
  2. **语境触发测试与 CRUD**：`POST /api/harness/skills/match` 调用 `prompts.active_skills()` 执行正则匹配并调用 `protocol.touch_skill()` 累加 `use_count` 与刷新 `last_used`；`POST/PUT /api/harness/skills` 同时兼容 `trigger` 与 `trigger_keywords` 字段（[api/harness.py:137-145](../../backend/app/api/harness.py#L137-L145)）。
  3. **字数上限与老化治理**：[protocol.py:246-360](../../backend/app/harness/protocol.py#L246-L360) `manage_skill_action()` 校验 `len(instructions) <= SKILL_MAX_CHARS`（`2400` 字）并锁定全部 `builtin=1` 技能；[protocol.py:212-243](../../backend/app/harness/protocol.py#L212-L243) `curate_stale_skills()` 将超过 `SKILL_STALE_DAYS = 14` 天未用的非内置技能标为 `stale`，超过 `SKILL_ARCHIVE_DAYS = 30` 天自动置为 `archived` 且 `enabled = 0`。
  4. **零代码学习包、离线镜像与草稿箱门禁**：[studio_harness_panel.js:21-59,274-320](../../frontend/js/studio_harness_panel.js#L21-L59) 内置 3 套离线学习包（`pack-embedded-reg` 嵌入式寄存器速查包、`pack-math-proof` 数学定理直觉与反例包、`pack-feynman-drill` 费曼口语自测追问包），支持导出与导入 `.kwpack.json`（自动剥离 `api_key/secret/token` 敏感键），开启时将包内规则写入本地讲解规则；由技能或学习包触发生成的全部笔记、复习卡与测验题统一进入草稿箱（`drafts` / `study_drafts`）由用户确认后入正式库；手机离线直连由 [mobile_direct_llm.js:1429-1545](../../frontend/js/mobile_direct_llm.js#L1429-L1545) `DIRECT_BUILTIN_SKILLS` 承载全量 8 套三语技能。
- 用户可见效果：
  - 对话输入栏显式开启技能后，上方出现可一键点掉的小标签，关闭后恢复零额外上下文开销。
  - 技能工坊页顶部提供「语境触发检测」输入框（默认例句「请帮我推导傅里叶级数的定积分系数公式并画函数图像」），点击「测试匹配 →」即时列出命中的技能名与数量；下方每张技能卡展示触发词芯片、关联中文工具名（如 `查笔记`、`公式验算`、`沙箱运行`）与「编辑细则」折叠抽屉。
  - 零代码学习包列表支持单键开关与单文件导出分享；导入缺少 `name` 字段的非法 JSON 时 Toast 提示「导入失败：缺少学习包名称字段 name」。
- 数据写回：SQLite `skills` 表（含 `status/origin/use_count/last_used`）；本地 `skills/<id>/SKILL.md`；前端 `kw_zero_code_packs_v1`（`localStorage` / Native Storage）。
- 验收标准：
  1. `POST /api/harness/skills/match` 输入「我要学图的最短路径，先别给答案，用提问带我。」返回命中 `socratic` 且不命中 `visual`。
  2. `manage_skill` 传入 `2401` 字 `instructions` 返回 `ok=False` 并提示超限字数；尝试修改内置技能返回受保护提示；模拟 `last_used` 距今 15 天与 31 天的自定义技能执行 `curate_stale_skills()` 分别转为 `stale` 与 `archived`。
  3. 桌面与移动端离线直连均完整提供 8 套技能（EN/JA 技能目录零中文指令头混入）。

---

### 3.4 分步白板（`stepboard`）协同协奏与费曼双图复述检验 `[部分落地]`

目的：将「边讲边画可翻页 SVG 白板」「画面跨轮延续」与「费曼双图复述纠偏」升级为与深度文字推导、参考库引用、`多选技能`及内嵌代码题协同共生的教学输出协议，废除机械正文字数上限并保持尾部输出余量与 KV 缓存稳定。

- 触发：
  1. 用户点击对话输入栏常驻「分步白板」开关（`#btnVisualSkill-{slotIdx}`）并可同步勾选其他多选技能，或在消息中表达画图/白板/复述检验意图触发 `visual` 技能；或在「费曼互换」模式下发送含「讲完了 / 复述 / 检验 / 对比」的复述内容。
- 流程：
  1. **入口去重与多选协同**：[chat_view.js:1831-1840,2068-2080,4828-4865](../../frontend/js/chat_view.js#L1831-L1840) 将「分步白板」作为外部常驻独立开关，在「技能」多选浮窗（`openSkillsPicker`）与激活胶囊区自动排除 `id === 'visual'` 以免双入口重复；开启 `visual` 时保留全部已勾选技能并存生效，彻底移除早期技能开关互斥覆盖逻辑。
  2. **预算拉升与防截断上限保护**：[agent.py:1494-1505](../../backend/app/harness/agent.py#L1494-L1505) 检测到 `visual_active` 为真时，若用户未手动关闭思考，自动将 `eff_reasoning_effort` 拉升至 `medium`（对应 `openai_compat.py:27` 与 `anthropic.py:123` 的 `6144` 思考预算），并强制 `eff_max_output >= 16384`；Provider 层（[openai_compat.py:228-232](../../backend/app/providers/openai_compat.py#L228-L232)、[anthropic.py:125](../../backend/app/providers/anthropic.py#L125)）额外保证 `max_tokens >= thinking_budget + 4096` 尾部输出余量，防止长图加长推导中途截断。
  3. **5 节白板教学提示规范与单流协奏升级（Phase 2 目标）**：【现状 → 目标】当前实码 [seed.py:123-152](../../backend/app/harness/seed.py#L123-L152)（第 131 行）与 [prompts.py:169](../../backend/app/harness/prompts.py#L169) 仍含「文图严格分工，正文不超过 4 句」约束；Phase 2 按 `ADR 0006` 正式废除该 4 句硬锁与技能互斥，修订第 ② 节为**「单流协奏融合规范」**：同一回答流按教学节奏有机编排白板分步 SVG 图解、充分展开的深度文字推导、参考库检索引用 `[n]`、多选技能要求与内嵌可展开代码题卡片，保留末尾输出上限保护。其余 4 节保持：① 动笔前心智模型构思；③ **方式 A（默认首选 · 单图增量叠加，`viewBox="0 0 650 H"`，左图 `x:16..330`、隔离带 `x:330..380`、右讲 `x:380..635`，第 1 步主体省 `data-step`，第 N 步主体写 `data-step="N"` 累积常显，`data-step="N-N"` 仅用于当步亮黄聚光圈）**与**方式 B（几何彻底重排时 2–3 帧独立 `<svg viewBox="0 0 650 360">`，总字符 `<= 7KB`）**；④ 18 个白名单语义 CSS 变量（`--ink`、`--sheet`、`--marker`、`--r-causes`、`--r-contrast` 等）与安全标签限制；⑤ 费曼复述可视化纠偏输出两张同布局单页对比图（「你讲的模型」珊瑚红标错 + 虚线空框标漏，第二张同摆法以 `--marker`/`--accent` 点亮修正处）。
  4. **画面延续性与历史 KV 安全脱水**：[agent.py:1515-1539](../../backend/app/harness/agent.py#L1515-L1539) 自动提取本会话最近 3 张白板的 `title` 与 `alt` 拼入 `<visual_continuity>`；更早历史轮次的原始 `<svg>` 由 [agent.py:514-537,1016-1017](../../backend/app/harness/agent.py#L514-L537) `_dehydrate_stepboard_blocks()` 脱水为紧凑单行摘要，避免多轮对话上下文爆炸；手机离线直连在 [mobile_direct_llm.js:1547-1628](../../frontend/js/mobile_direct_llm.js#L1547-L1628) 实现同构延续逻辑。
  5. **前端几何防碰撞与残缺自愈**：[markdown.js:607,1805-2096](../../frontend/js/markdown.js#L607) 提供未闭合围栏自愈收编、缺外层 `<svg>` 补框、非重叠单步误标 `N-N` 自动转累积常显、基于 `getBBox()` 的 `viewBox` 自动扩边与 2D 文本防碰撞松弛。
- 用户可见效果：
  - 点击「分步白板」钮后按钮高亮并变为「分步白板 · 开」，Toast 提示「已开启「分步白板」：本轮将边讲边画互动图解」；回复区出现可翻页互动白板卡片，左画右讲、翻页时前序非重叠步骤持续累积显现，仅当步聚光圈高亮转移。
  - 深浅主题切换时白板字色与底色自动反转保持高对比；遇到极长响应被上游提前截断时，前端自动丢弃残缺末标签并正常渲染已完整生成的步骤页。
- 数据写回：消息正文存入 `messages.content`；总结草稿经 [session_end.py:121-133](../../backend/app/harness/session_end.py#L121-L133) `_compact_stepboard_for_summary()` 自动折叠为 `[白板图解：标题 — alt]` 摘要。
- 验收标准：
  1. 关闭「分步白板」时普通 `chat` 静态前缀零白板长指令膨胀（`test_stepboard_zero_bloat_on_normal_chat_and_ondemand_activation` 通过）。
  2. 开启「分步白板」不改写静态系统前缀字节（`test_pinned_visual_skill_kv_cache_safe_and_triggers_stepboard` 通过），且 `eff_max_output >= 16384`。
  3. 渲染后的白板 SVG 通过 `getBBox()` 检测零文本重叠（`hits.length === 0`），「技能」下拉中零重复「分步白板」条目。

---

### 3.5 六学段零打字入驻映射与自适应首页蓝图 `[部分落地]`

目的：让全新学习者通过点选学段、年级、专业芯片与正整数每日时长零打字完成冷启动校准（亦支持纯净中立一键跳过），并通过 5 枚快捷校准芯片、AI 自适应诊断与 8 臂多臂老虎机持续贴合学习节奏。

#### 六档学段默认偏好映射（[onboarding_goals.js:11-195](../../frontend/js/onboarding_goals.js#L11-L195) & [learner.py:1036-1202](../../backend/app/learn/learner.py#L1036-L1202)）

| 学段 ID（中/英/日） | 默认偏好（`order / way / form / pace / length`） | 推荐单块时长 | 蓝图密度 | 初始默认习惯条数 |
|---|---|---|---|---|
| `小学` / Elementary School / 小学校 | `inductive / analogy / visual / slow / brief` | `15` 分钟 | `light` | 2 条（三语独立） |
| `初中` / Middle School / 中学校 | `inductive / analogy / visual / normal / standard` | `25` 分钟 | `balanced` | 2 条（三语独立） |
| `高中` / High School / 高校 | `inductive / lecture / formula / normal / standard` | `30` 分钟 | `focused` | 2 条（三语独立） |
| `大学本科` / Undergraduate / 大学（学部） | `inductive / derivation / code / normal / standard` | `35` 分钟 | `structured` | 2 条（三语独立） |
| `研究生` / Graduate / PhD / 大学院（修士・博士） | `deductive / derivation / formula / fast / detailed` | `40` 分钟 | `dense` | 2 条（三语独立） |
| `职业进阶` / Professional / Career / 社会人・実務キャリア | `inductive / lecture / code / normal / standard` | `25` 分钟 | `focused` | 2 条（三语独立） |
| 跳过（`neutral` 纯净中立） | 保持默认空学段与中立引导 | `25` 分钟 | `clean` | 0 条预设强加 |

- 触发：
  1. 空库首次进入或在「今日 / 设置」点击学段与专业设置，打开 [onboarding_goals.js:307](../../frontend/js/onboarding_goals.js#L307) `openOnboardingModal()`。
  2. 进入「今日」首页时加载 `GET /api/learn/adaptive-home`；点击 5 枚快捷校准芯片或「AI 自适应校准」调用 `POST /api/learn/adapt/calibrate`。
  3. 做题、复习卡片或反馈节奏时触发 `POST /api/learn/signal` 或 `learner.record_signal()`。
- 流程：
  1. **三语零打字入驻**：`openOnboardingModal()` 渲染 `EDUCATION_TAXONOMY` 6 档学段并随点选联动年级、`majors`（大学本科含 10 项专业）与 9 项跨学科并行方向（`CROSS_DISCIPLINE_TRACKS`），每日时长经 `validatePositiveIntMinutes()` 校验 `1–1440` 正整数；提交时先保存 `PUT /api/system/preferences` 与 `PUT /api/learn/profile`（后端 [api/learn.py:31](../../backend/app/api/learn.py#L31) 先 `pop("seed_starter", True)` 防触发未知字段 HTTP 400，并在修改前自动备份 `profile_snapshots`），用户点「先跳过，直接开始」则落盘纯净中立态。
  2. **多语学段识别与自适应蓝图**：[learner.py:1036-1055](../../backend/app/learn/learner.py#L1036-L1055) `_detect_stage_key()` 按长词特异性优先判定（先判 `undergrad/本科/学部` 再判 `grad/大学院/修士`，防止 `"Undergraduate"` 命中 `"grad"` 子串误判）；`build_adaptive_home_blueprint()` 结合学段、学科能力 $\theta$、最近 6 条信号 `adapt_state()` 与 8 臂老虎机当前策略，返回标题、单块时长、4 条学段定制开场问题、5 枚校准芯片激活态。
  3. **一键与 AI 自适应校准**：[learner.py:1270-1460](../../backend/app/learn/learner.py#L1270-L1460) `calibrate_learning_habits()` 支持 5 套确定性预设（`slower` / `faster` / `more_visual` / `more_code` / `more_socratic`，自动互斥替换 `cal_slower`/`cal_faster`）与 `auto_ai` 模式（经 `assembler.build_scenario_prompt("habit_calibrate", ...)` `T4` 模板调用已配模型产出 JSON 规则，离线或 mock 自动降级到本地学段规则引擎，并同步更新策略奖励 `0.90–0.92`）。
  4. **8 臂 Thompson 采样策略闭环**：[learner.py:350-440,513-520](../../backend/app/learn/learner.py#L350-L440) 维护 8 套教学策略臂（`example_analogy`、`definition_derive`、`socratic`、`visual_first`、`code_analogy`、`story_context`、`feynman_check`、`worked_example`），以 $\text{Beta}(\alpha, \beta)$ 抽样选臂；每次 `record_signal()` 记录 6 类学习信号（`quiz_correct/quiz_wrong/lost/easy/recall_good/recall_bad`）时同步调用 `update_strategy()` 回传观测结果 $r \in \{0, 1\}$ 并更新学科能力 $\theta \leftarrow \text{clip}(\theta + 0.05(r - \sigma(4(\theta - b))), 0, 1)$。
- 用户可见效果：
  - 入驻弹窗一键切换界面语言即刻重载对应语言学段与专业芯片；点选学段后年级与专业芯片实时联动，底部显示对应每日分钟数实时校验提示（输入 `0`、小数或 `1500` 即时红字提示范围 `1 ~ 1440`）。
  - 今日页校准芯片点击后 300ms 内完成回写并 Toast 提示「已按「放慢·多举生活例子」完成校准，下一轮 AI 讲解将立即按新节奏与方法生效。」；点击「AI 自适应校准」后展示一句经 `sanitize_learner_text` 清洗的个性化调整说明。
  - 当前待收口体验缺口（见第 11 节）：入驻弹窗在部分屏高下昵称与时长字段位于折叠下方、缺少 `role="dialog"`，保存后侧栏用户徽章待即时同步且需避免多建 1 条空白「新对话」（`KW-004`）。
- 数据写回：SQLite `learner` 键值表（`profile.*`、`strategy.*`、`signals`）、`bandit_arms` 表、`profile_snapshots` 表、`settings.user_preferences`。
- 验收标准：
  1. `learner._detect_stage_key()` 对 `"Undergraduate"` 返回 `"undergrad"`，对 `"大学院（修士・博士）"` 返回 `"grad"`，对 `"社会人・実務キャリア"` 返回 `"career"`。
  2. `PUT /api/learn/profile` 携带 `seed_starter: false` 与 `daily_minutes: 1` 或 `1440` 返回 `HTTP 200`，传入 `0` 或 `1441` 返回 `HTTP 400`。
  3. 连续记录 5 次正向信号后 `bandit_arms` 对应策略的 `pulls` 递增且后验均值 `mean` 显著高于未触发臂。

---

### 3.6 “中间态”温和自适应习惯卡、行为统计零费率注入与四套预设包 `[部分落地]`

目的：收敛 `tools.py` 7 类固定枚举、原全局 4 卡摘要与无界自由键构想之间的口径分歧，落地 `ADR 0004 / ADR 0005` 定稿的**“中间态”温和自适应习惯卡**：以本地纯规则零费率注入真实学习统计，辅以间隙轻量云端提炼受控 `5–8` 个核心习惯槽位（数量/Token 有界、带遗忘衰减、防私自唤醒本地模型），并保留 `pinned` 锁定与单步撤回共治机制。

#### 现有实码分学科机制与参数边界（[learner.py:53-243,559-884](../../backend/app/learn/learner.py#L53-L243)）

- **7 大学科族群归一化**（`_HABIT_FAMILY_PATTERNS`）：`embedded_hw`（嵌入式/STM32/数电/C++）、`math`（高数/线代/概率/实变/拓扑等）、`cs`（算法/OS/计网/SQL/Python 等）、`physics`、`control_signal`（自动控制/PID/信号与系统）、`humanities_lang`（中英日语/文史哲）、`other_sci`（化生医经管）+ 通用底线 `global`。同时过滤含「我的笔记 / 知识库 / 扩展库 / 讲义」等非学科噪声名（`_NON_SUBJECT_NOISE_RE`）。
- **四套前端一键预设包**（[studio_view.js:2364-2385](../../frontend/js/studio_view.js#L2364-L2385) `HABIT_PACKS`）：
  1. 直观图解（`pk_v1–v3`）：生活/物理几何例子先行 + 对比表与流程图解 + 轻量直觉判断题；
  2. 代码与工程实战（`pk_c1–c3`）：工程/嵌入式痛点引入 + 最小可运行 C++17/Python 示例及复杂度坑点 + 边界/寄存器状态追问；
  3. 严密数理推导（`pk_m1–m3`）：公理前提与符号边界先行 + 逐步代数化简依据 + 几何物理意义对照；
  4. 启发式追问（`pk_s1–s3`）：关键线索与启发小问 + 肯定合理部分给最小提示阶梯 + 每轮 2–3 递进复述追问。
- **存储上限 vs 注入上限双层区分**：
  - 存储启用上限（`learner.py:54-56, 859`）：通用 `MAX_GLOBAL_ENABLED_HABITS = 3`、单学科 `MAX_SUBJECT_ENABLED_HABITS = 4`、总条数 `MAX_TOTAL_HABITS = 32`；超限时自动停用最旧的未锁定条目，保留全部 `pinned=True` 条目。
  - 单轮提示词注入上限（`learner.py:601-607, 715`）：`_select_active_habits()` 取当前学科最多 `3` 条（`subj_rules[:3]`）+ 通用底线最多 `2` 条（`glob_rules[:2]`），跨组二次语义去重后最多保留 `5` 条，拼接至 `#讲解习惯` 并截断至 `320` 字符，整体 `<learner>` 受 `MAX_INSTRUCTION_TOKENS = 240` 封顶。
- **语义去重算法**（`learner.py:120-136` `_rules_near_duplicate`）：去标点归一化后，满足完全相等、短串长度 `>= 8` 互包含、字符二元组 `Jaccard >= 0.45`、重叠率 `Overlap >= 0.58` 或 `SequenceMatcher >= 0.62` 任一条件即判为近似重复；合并时按 `(pinned, origin_rank[manual=3 > preset=2 > ai_observed=1], enabled, text_len)` 保留高优先级条目并继承 `pinned` 与 `evidence`。

- 触发：
  1. 用户在「设置 → AI 讲解习惯」切换学科页签、套用 4 套预设包、编辑/锁定/排序/删除条目、点击「去重整理」或「历史版本」回滚。
  2. 对话中模型发现用户稳定分学科偏好时，通过 `discover_extra_tools` 解锁并调用冷工具 `adapt_teaching_habit`。
  3. 新建学习目标携带备注偏好时触发 `apply_goal_note_habits()` 按学科隔离写入；会话结束或长停顿间隙触发轻量云端槽位提炼；学习统计按实库记录实时聚合。
- 流程：
  1. **前端管理与 SSOT 同步**：[studio_view.js:2325-2806](../../frontend/js/studio_view.js#L2325-L2806) 加载 `/api/learn/profile` 与 `/api/learn/habits/subjects`，以后端数据为唯一真相源（仅离线无后端回退 `kw_local_learn_rules_v1`）。每次编辑调用 `PUT /api/learn/profile`（后端自动保存 `profile_snapshots`，保留最近 10 份）；点「去重整理」调用 `POST /api/learn/habits/dedupe`；点「历史版本」打开快照弹窗并调用 `POST /api/learn/profile/rollback/{snap_id}`。
  2. **AI 双向观测与实时通知**：模型调用 [tools.py:523-558](../../backend/app/harness/tools.py#L523-L558) `adapt_teaching_habit`（当前实码为 `7` 项分类枚举），内部调 [learner.py:761-883](../../backend/app/learn/learner.py#L761-L883) `adapt_habit_rule()`，依次核验 `auto_adapt_habits` 总开关、目标条目 `pinned` 锁定状态、经 `sanitize_learner_text` 净化规则文本、备份快照、维护启用上限并调 `context.invalidate_all()`；随后 [agent.py:2072-2073](../../backend/app/harness/agent.py#L2072-L2073) 推送 SSE `habit_updated` 事件，[chat_view.js:3966-3970](../../frontend/js/chat_view.js#L3966-L3970) 派发 `kw:habit-updated` 并 Toast 提示。
  3. **会话内缓存安全生效（`<learner_delta>`）**：[context.py:195,503-511,603-604](../../backend/app/harness/context.py#L503-L511) 比对首轮冻结的 `learner_static` 与实时 `teaching_instruction()`，将本场会话新增或修改的习惯行作为尾部 `<learner_delta>`（上限 120 tokens）增量追加，既让习惯下轮立即可感，又保持静态系统前缀 100% 字节不变。
  4. **目标备注学科隔离**：[learner.py:886-988](../../backend/app/learn/learner.py#L886-L988) `apply_goal_note_habits()` 从目标备注抽取推理顺序/互动方式/表达重心/节奏偏好，以 `category="目标偏好"` 写入对应学科规则，保持全局 `prefs` 原状不变。
  5. **阶段 2A“中间态”温和自适应习惯卡定稿（`[规划中]` · `ADR 0004` / `ADR 0005` 2026-12-13）**：
     - **受控 `5–8` 核心槽位收敛**：统一收敛 `tools.py:530` 的 7 项枚举、原方案 10 摘要 4 卡与原方案 11 自由键设想，每个学科族群维护 `5–8` 个受控核心习惯槽位（例：切入顺序、表达节奏、图解/代码偏好、追问粒度、例题难度、避坑偏好、学科专属规范），受单槽与全卡总字数上限及 `MAX_INSTRUCTION_TOKENS = 240` 双重约束。
     - **真实行为统计本地纯规则零费率注入**：从 [planner.py:2049-2096](../../backend/app/learn/planner.py#L2049-L2096) 与 `review_logs` / `notes` 聚合真实统计指标——**实际学习天数（`active_days`）、连续坚持总天数（`streak_days`）、有效笔记数（`note_cnt`，排除 `_memory`/`_private`）与复习次数（`rev_cnt`）**，通过纯本地规则模板零费率折叠进 `<learner>` 尾部，杜绝虚构数字与 Token 消耗。
     - **间隙轻量云端提炼与遗忘衰减**：仅在会话结束或间隙期以轻量云端调用提炼更新 `5–8` 个核心槽位并渲染无弹窗单槽一键撤回回执条；附带按时间遗忘衰减权重，自动降权长期未触发的非锁定习惯；全程规避后台私自唤醒本地端侧模型，并在 `memory` 工具执行层补齐写前硬拦截闸与 `discover_extra_tools` 习惯描述增强，彻底封堵 `KW-094` 旁路。
- 用户可见效果：
  - 设置页顶部展示「已启用 M / N」计数徽章、「AI 按学科自动微调」总开关、「去重整理」与「历史版本」按钮；下方以学科标签页按组筛选（`全部 / 通用底线 / 数学 / 嵌入式与C++ / …`）。
  - 每条习惯行含开关、学科下拉（`106px`）、分类下拉（`.kw-habit-cat-sel` `92px` / `.kw-select-wrap` `96px`，贴近 94px 紧凑宽规范）、文本输入框、来源标记（「AI 观察」「预设」「已锁定」）与锁定/上移/下移/删除按钮。
  - AI 对话中新增习惯时屏幕底部弹出绿色提示条「已将「…」记入「数学」讲解习惯（可随时锁定或撤销）」。
  - 当前实码缺口（详见第 11 节）：点击 `+ 新学科` 仍触发浏览器原生 `window.prompt()`（[studio_view.js:2479](../../frontend/js/studio_view.js#L2479)），需改为内联输入框；手机离线直连 [mobile_direct_llm.js:1572](../../frontend/js/mobile_direct_llm.js#L1572) 尚待接入分学科过滤与 L1 模式裁决。
- 数据写回：SQLite `learner`（`profile.prefs`）、`profile_snapshots`（保留最新 10 份）；SSE 事件 `habit_updated`；浏览器事件 `kw:habit-updated`；前端离线备份 `kw_local_learn_rules_v1`。
- 验收标准：
  1. 数学与嵌入式两条规则共存时，聊「高等数学」仅注入数学+通用规则，聊「STM32 外设与中断」仅注入嵌入式+通用规则（`test_subject_scoped_habits_isolation_and_semantic_dedup` 通过）。
  2. 对 `pinned=True` 规则调用 `adapt_teaching_habit(action="disable")` 返回拦截文案且规则状态不变；关闭 `auto_adapt_habits` 后返回「已关闭」且零写回（`test_adapt_teaching_habit_cold_tool_guardrails_and_core_cap` 通过）。
  3. 任意数量习惯存在下，`teaching_instruction()` 输出总 Token `<= 240` 且完整包含 `#强项 / #弱项 / #目标`。

---

### 3.7 E0 零额外延迟表达洁净引擎与非对话 `<think>` 剥离 `[部分落地]`

目的：在不增加额外 LLM 润色调用与首字延迟的前提下，通过「系统级极简约束 + 按需任务坏好对照例 + 代码/公式保护级零延迟正则清洗 + 非对话推理链剥离」守住全站文字洁净度与专业术语准确率。

- 触发：
  1. 每次对话组装静态前缀（`prompts.build_static`）或非 `T5` 场景组装提示（`assembler.build_scenario_prompt`）时自动注入 `SYSTEM_EXPRESSION_RULES`。
  2. 激活 `socratic`、`quiz_check`、`summary_outline` 技能或调用结课总结时按需注入 `TUTOR_TONE_EXAMPLE` / `QUIZ_TONE_EXAMPLE` / `SUMMARY_TONE_EXAMPLE`。
  3. 主对话流式回复完成（[agent.py:1690-1701](../../backend/app/harness/agent.py#L1690-L1701)）、结课草稿生成（[session_end.py:344-351](../../backend/app/harness/session_end.py#L344-L351)）、周报/复习卡/诊断建议（[api/learn.py:461-568](../../backend/app/api/learn.py#L461-L568)）、题库生成解析（[exercises.py:844-845](../../backend/app/learn/exercises.py#L844-L845)）、习惯观测记录（[learner.py:796,1386,1409](../../backend/app/learn/learner.py#L796)）与结构化逻辑总结（[api/chat.py:224,252,1223](../../backend/app/api/chat.py#L224)）出口自动执行清洗。
- 流程：
  1. **推理链隔离与剥离**：主对话在 [agent.py:1690-1693](../../backend/app/harness/agent.py#L1690-L1693) 提取 `<think>...</think>` 至独立 `thinking_txt` 字段并调用 `util.strip_thinking()` 得到纯净正文再落库；周报、总结、标题、出题等非对话 LLM 调用在 Provider 网关统一调用 `strip_thinking()`。
  2. **代码与公式段物理保护**：[expression.py:97-116](../../backend/app/harness/expression.py#L97-L116) `_PROTECT_RE` 先将围栏代码块（```` ```...``` ```` 与 `~~~...~~~`）、行内代码（`` `...` ``）与 4 类 LaTeX 公式（`$$...$$`、`\[...\]`、`(...)`、`$...$`）切分隔离，仅对偶数下标的纯正文段执行扫描与替换。
  3. **学科语境白名单与专业复合词护栏**：
     - `_user_allows_audit(user_text)` 命中 `审计 / 注册会计师 / CPA / 内控` 时豁免 `_AUDIT_PATTERNS`；`_user_allows_security(user_text)` 命中 `红队 / 渗透 / 网安 / 网络安全 / CTF / 攻防` 时豁免 `_SECURITY_SCARE_PATTERNS`。
     - 负向零宽断言精准保护「财务审计 / 算法审计 / 模型审计 / 数据审计 / 内部审计 / 控制闭环 / 反馈闭环 / 锁的颗粒度 / 缓存颗粒度 / 像素颗粒度」等专业词；检测到日文假名 `[\u3040-\u30ff]` 时完整保留标准日文方头括号 `【】`。
  4. **确定性替换与流式回刷**：`sanitize_learner_text()` 将「风险项 R1/R2 → 易错点 1、2」「心智负担 → 理解压力」「赋能 → 帮助」「抓手 → 切入点」「··· → …」「`<br>` → 换行」并剥离 `/moc`、装饰粗箭头符号（U+27A4 等）与中文装饰 `【】`；若清洗后文本与流式原始文本不同，[agent.py:1700-1701](../../backend/app/harness/agent.py#L1700-L1701) 立即推送 `{"type": "text_replace", "text": text}` SSE 事件原地平滑刷新。
  5. **后置质量抽检钩子**：`after_turn` 钩子 `expression_guard`（[hooks.py:222-228](../../backend/app/harness/hooks.py#L222-L228)）调用 `lint_expression()` 扫描严重违规类别（`audit_jargon / ticket_jargon / scare_stem / slop_buzzword / symbol_noise / raw_html / internal_cmd`）与软提示套话（`ai_cliche`），若存在问题则向前端发射 `expression_guard` 事件供追踪诊断。
- 用户可见效果：
  - 对话流式输出期间首字延迟零增加；回复收尾瞬间若命中工单腔或符号噪声，界面在 `< 10ms` 内静默替换为自然中文表述，代码块与公式毫秒级保持原貌；周报与笔记总结中零原始 `<think>` 泄漏。
  - 当前待收口缺口（见第 11 节）：[expression.py:78](../../backend/app/harness/expression.py#L78) 行内星号清洗正则会将合法 Markdown 粗斜体 `***重点***` 中的 `***` 剥离（`KW-098`）；EN/JA 表达清洗词表与手机离线直连后置清洗待补齐。
- 数据写回：清洗后正文落盘 `messages.content`、`drafts.payload`、`questions`、`review_cards`；抽检结果经 SSE 事件 `expression_guard` 透传。
- 验收标准：
  1. `test_expression_sanitizer_cleans_slop_and_preserves_math_and_audit_course` 与 `test_expression_guard_preserves_markdown_code_and_tech_terms` 全部通过。
  2. 包含「安全审计 / 风险项 R1/R2 / 赋能 / 抓手 / 认知闭环 / `/moc` / `···` / 装饰粗箭头 / `<br>`」与 `$dist[v] > dist[u] + w(u, v)$`、` ```python ` 的混合样本，清洗后 `lint_expression()["ok"] == True`，公式与代码块内容 100% 字节一致，耗时 `< 5ms`。
  3. 财务审计与算法审计样本清洗后专业词 100% 保留；周报接口返回结果零 `<think>` 标签（`test_strip_thinking_and_ordered_weekly_report` 通过）。

---

### 3.8 全站诚实自然 UI 文案规范与可自定义「AI 导师」标识 `[部分落地]`

目的：将「AI 导师」打造为去模型商绑定的可自定义教学伙伴身份，统一单轮唯一导师头呈现与诚实状态直述规范，并配合阶段 3 设置双层控制舱消除日常界面的工程黑话。

- 触发：
  1. 用户点击对话消息头部的导师称呼，或在「设置 → 个人资料」编辑「AI 导师称呼」输入框（`#pfTutorName`）。
  2. 系统进入未配置云端模型、资料检索未命中、本机缺少依赖（如 `whisper`/`ffmpeg`/编译器）或手机未连电脑等状态。
- 流程：
  1. **自定义导师称呼全站同步**：[api/system.py:186](../../backend/app/api/system.py#L186) 在 `DEFAULT_USER_PREFS["profile"]["tutor_name"]` 定义默认值 `"AI 导师"`；前端在 [chat_view.js:3087-3105](../../frontend/js/chat_view.js#L3087-L3105) 提供重命名模态框，在 [studio_view.js:1563-1565,1731](../../frontend/js/studio_view.js#L1563-L1565) 提供资料页编辑并提交 `PUT /api/system/preferences`，实时同步至 `this.app.tutorName`，覆盖对话流（[chat_view.js:2540,2634](../../frontend/js/chat_view.js#L2540)）、今日首页（[daily_home.js:661](../../frontend/js/daily_home.js#L661)）、离线直连系统提示（[mobile_direct_llm.js:1569,1700](../../frontend/js/mobile_direct_llm.js#L1569)）及跨端同步白名单（[api/sync.py:842](../../backend/app/api/sync.py#L842)）。
  2. **单轮唯一导师头归并**：[chat_view.js:2430,2625](../../frontend/js/chat_view.js#L2430) 将单轮对话中连续的 `assistant + tool` 消息与思考流合并进唯一的「AI 导师」回复块与统一的纯灰可折叠思考工具区（`.think-trace-box`）。
  3. **分端第一人称与诚实状态映射**：桌面端写「连手机 / 配对手机设备 / 本机直接运行」，手机端写「连电脑 / 配对电脑 / 仅配对电脑可用」；未配置真实模型时首页状态明确展示「离线模拟模型 · 去配置 →」；手机无本地编译器时诚实标注仅语法高亮并提示连电脑运行；检索未命中直述「资料未覆盖」。
  4. **日常层 vs 开发者实验室术语收敛**：日常区域使用任务化中文命名（如「查笔记」「公式验算」「沙箱运行」「按需加载技能」）；技术底层词汇（`V0–V6`、`hybrid_bc`、`MCP`、`Tokens`、`C++17 SIMD`、`SQLite MMAP` 等）在阶段 3 统一收敛至「设置 → 开发者实验室」折叠区。
- 用户可见效果：
  - 更改导师称呼为自定义名字（如「苏格拉底学长」）并保存后，当前会话及新建会话消息头、流式生成中状态「苏格拉底学长 · 正在回答」与今日首页同步刷新，切换云端模型时称呼保持恒定且零厂商后缀标签（如 `Token Plan` / `均衡主力`）。
  - 含 3 次工具调用的复杂回答仅出现 1 个导师头，全部思考与工具步骤折叠在单一纯灰区中可按需展开。
  - 当前待收口缺口（见第 11 节）：设置与运行状态页（`studio_view.js:2829-2854`、`studio_harness_panel.js:950-1000`）仍直接展示部分工程术语，待阶段 3 双层控制舱物理折叠（`KW-097`）。
- 数据写回：`settings` 表 `user_preferences.profile.tutor_name`；跨设备同步包 `profile.tutor_name` 字段。
- 验收标准：
  1. 全站静态扫描零「千问 AI 导师」、零彩色 Emoji、零 `DeepStudent`、零冗余套餐后缀标签。
  2. 多步工具调用对话 E2E 断言单轮回复区导师头 DOM 计数严格等于 `1`。
  3. 修改 `tutor_name` 后刷新页面，今日页、对话消息头与流式占位均显示更新后的名称。

---

## 4. 用户引导路径

### 4.1 冷启动路径（新用户首次打开）

1. **空库零假数据落地**：首次打开应用进入「今日」首页，界面展示纯净空白状态（「全新知识空间 · 离线模拟模型 · 去配置 →」或已连模型状态），今日计划区展示「今天还没有排具体任务」，零虚构概念与演示掌握度。
2. **学段零打字向导**：点击「设置学段与专业」弹出入驻向导；顶部可一键切中/英/日三语。用户依次点选学段（如「大学本科」）→ 自动联动年级（「大二」）与专业芯片（「电子与嵌入式」）→ 可选多学科并行方向芯片 → 输入任意正整数每日时长（默认 `60` 分钟）→ 点击保存，系统后台写入对应学段 2 条默认习惯并重新编排首页蓝图；若点击「先跳过，直接开始」，则零弹窗进入纯净中立模式。
3. **首场对话与称呼定制**：进入「对话」页，欢迎区展示 4 张与所选学段/专业匹配的开场推荐卡；点选任一卡片即刻进入单步引导式对话，回复头部显示默认「AI 导师」（点击即可改名），思考与工具调用自动收进纯灰折叠区。

### 4.2 日常使用路径（分学科深度自学）

1. **分学科习惯隔离**：在「设置 → AI 讲解习惯」切至「数学」标签页套用「严密数理推导」预设包（`pk_m1–m3`），再切至「嵌入式与C++」标签页套用「代码与工程实战」预设包（`pk_c1–c3`），对核心规则点行末锁头设为 `pinned`。此后聊高数仅激活数学+通用习惯，聊 STM32 仅激活嵌入式+通用习惯。
2. **对话内多选技能协同与内嵌作答**：输入框敲 `/对比` 弹出斜杠补全，回车展开结构化对比模板；需要可视化推演时轻点输入栏「分步白板」常驻钮并可自由叠加其他多选技能，AI 在同一回答流中有机融合左画右讲 SVG 白板、充分展开的深度文字推导、参考库引用 `[n]` 与内嵌可展开代码题卡，并在下一轮追问沿用同一白板布局；想用自己语言检验理解时切至「费曼互换」模式，讲完后自动触发双图复述对比纠偏。
3. **自适应习惯沉淀与草稿箱确认**：若在对话中提出「以后讲概率论先举赌局直觉再写公理」，AI 解锁 `adapt_teaching_habit` 更新核心习惯槽位并弹出透明撤回回执（系统同时按纯本地规则零费率注入真实学习天数、连续坚持天数、笔记与复习次数统计）；结束对话点「总结入库」默认按「深度推演（`deep_logic`）」生成草稿（可在复审弹窗按需切换其余 7 套体例），与所有 AI 生成复习卡和题目一并经草稿箱确认后再入正式知识库、卡组与题库。

### 4.3 异常与空态路径

1. **未配置真实模型（离线演示态）**：首页诚实标示「离线模拟模型 · 去配置 →」；`mock.py` 按学科分流给出无假 `[1]` 引文的演示回复；点击「AI 自适应校准」自动无缝降级到本地学段确定性规则引擎并给出清晰反馈。
2. **手机未连电脑离线态**：移动端离线直连自动读取本地 `kw_local_learn_rules_v1` 与 `DIRECT_BUILTIN_SKILLS` 8 套三语内置技能继续支持分步白板与对话；依赖桌面后端的「去重整理」「快照回滚」按钮安全短路不报异常弹窗。
3. **习惯为空或规则冲突**：某学科下尚无专属习惯时列表展示「「`<学科>`」暂无专属习惯（将自动沿用通用底线）；可点上方预设或在下方为本学科添加。」；在「费曼 / 出题 / 精读」模式下用户存在冲突习惯时系统自动静默裁决屏蔽并保留原始配置不变；极长白板被上游截断时前端自动自愈闭合渲染已完成帧。

---

## 5. 耦合契约

下表仅列出允许的跨模块接口、事件与数据方向；越界边界与限制条目统一以编号引用第 7 节。

| 通信方向 | 允许的接口 / 函数 / 事件 | 传递的数据内容 | 越界限制引用 |
|---|---|---|---|
| **设置 / 入驻 → 学习画像** | `PUT /api/learn/profile`、`PUT /api/system/preferences`、`POST /api/learn/habits/dedupe`、`POST /api/learn/profile/rollback/{snap_id}` | `stage/grade/major/daily_minutes/prefs.rules/auto_adapt_habits`、`tutor_name`、快照恢复请求 | `L-03`, `L-05`, `L-09`, `L-13` |
| **设置工坊 → Harness 预设库** | `/api/harness/personas`、`/api/harness/templates`、`/api/harness/skills`（+ `/match`、`/curate`）、`/api/harness/commands`、`/api/harness/presets` | 自定义人设、笔记风格、斜杠命令、技能正文与触发正则、协议模式 | `L-01`, `L-06`, `L-10` |
| **学习画像 → 对话上下文（T1）** | `learner.teaching_instruction(subject, task_kind="teach", mode=mode)`、`context._compute_learner_delta()`、`planner` 真实行为统计规则模板 | 经 L1 裁决与学科过滤的受控 `5–8` 槽核心习惯（`<=240` tok）、真实天数/笔记/复习统计摘要与会话内 `<learner_delta>`（`<=120` tok） | `L-01`, `L-02`, `L-03`, `L-04` |
| **学习画像 → 非对话场景（T2–T5）** | `assembler.build_scenario_prompt(scenario, ...)` 内部按 `TEMPLATE_CONTRACTS` 调用 `teaching_instruction(task_kind=...)` | 仅白名单槽位（`T2: quiz`、`T3: summary`、`T4: plan`、`T5: tool` 空串） | `L-02`, `L-04` |
| **对话 / 间隙 → 温和习惯卡** | 冷工具 `adapt_teaching_habit`、`learner.adapt_habit_rule()`、间隙轻量云端提炼、SSE `habit_updated` → `kw:habit-updated` | 经 `pinned`、总开关与遗忘衰减校验的 `5–8` 槽位变更、观测依据 `evidence` 及单槽撤回回执 | `L-03`, `L-05`, `L-06` |
| **学习信号 → 策略老虎机** | `learner.record_signal()` → `learner.update_strategy()`、`POST /api/learn/adapt/calibrate` | 6 类信号、难度 $b \in [0, 1]$、策略后验奖励 $r \in [0, 1]$ | `L-03`, `L-08` |
| **全站 LLM 出口 → 表达洁净引擎** | `util.strip_thinking()`、`expression.sanitize_learner_text()`、SSE `text_replace`、`after_turn` 钩子 `expression_guard` | 剥离 `<think>` 与噪声后的纯净 Markdown、抽检告警类别 | `L-07`, `L-08`, `L-11` |
| **AI 内容产出 → 草稿箱审核门禁** | `prompts.note_style(style_id)` → `session_end.create_draft()` → `drafts` / `study_drafts` 表 → 用户确认入正式库 | `deep_logic` 等 8 套风格总结草稿、复习卡草稿与测验题草稿，确认后再写入正式 `vault/`、`review_cards` 与 `questions` | `L-02`, `L-07`, `L-12` |
| **前端在线 ↔ 移动端离线镜像** | `mobile_direct_llm.js` 读取 `kw_local_learn_rules_v1`、`DIRECT_BUILTIN_SKILLS`、`sync_manager.js` 同步 `tutor_name` 与 `adaptive-home` | 离线对话系统提示、8 套三语技能、最近 3 图 `<visual_continuity>` | `L-10`, `L-14` |

---

## 6. 可调参数

| 参数名 | 定义位置（文件:行） | 默认值与范围 | 暴露层级 | 调整影响 |
|---|---|---|---|---|
| `default_persona` | [seed.py:20](../../backend/app/harness/seed.py#L20) | `"assistant"`；可选 6 内置 + 自定义 ID | 日常（对话/设置） | 决定新建会话默认采用的 L3 导师口吻 |
| `default_note_style` | [seed.py:21](../../backend/app/harness/seed.py#L21)、[prompts.py:666](../../backend/app/harness/prompts.py#L666) | **实码现状 `"outline"` → 阶段 3 目标 `"deep_logic"`**（含 `session_end` 总结草稿）；可选 8 套模板 | 日常（总结弹窗/模板页） | 决定结课与自动总结草稿采用的默认体例结构（2026-12-13 全站统一至 `deep_logic`，与方案 19 对齐） |
| `harness_protocol` | [seed.py:27](../../backend/app/harness/seed.py#L27)、[protocol.py:48](../../backend/app/harness/protocol.py#L48) | `"hybrid_bc"`；可选 `hybrid_bc / baseline_a / progressive_b / strict_schema_c` | 开发者实验室（技能页） | 控制工具数量（`hybrid_bc` 固定 `<=10` 核心）与技能渐进披露策略，显著影响首轮 Token 与 KV 缓存 |
| `visual_level` | [seed.py:16](../../backend/app/harness/seed.py#L16) | `1`；整数 `0–3`（0 关闭 / 1 按需 / 2 必配 / 3 图像优先） | 进阶（对话/上下文设置） | 控制 `plot`/`mermaid`/`stepboard` 出图频率；`<=1` 且 `chat/reading` 时启用紧凑 `BLOCK_SPEC_COMPACT` |
| `strictness` | [seed.py:14](../../backend/app/harness/seed.py#L14) | `"balanced"`；可选 `strict / balanced / free` | 进阶（对话模式设置） | 决定 L4 资料真实边界强度，影响未覆盖内容处理与引用密度 |
| `extension` | [seed.py:17](../../backend/app/harness/seed.py#L17) | `{"hops":1,"branches":2,"new_terms":3,"difficulty_delta":1}` | 进阶（上下文设置） | 限制 `tutor`/`feynman` 模式的拓展跳数、支线数、每轮新术语上限与难度跨度 |
| `language` / `appearance.language` | [seed.py:30](../../backend/app/harness/seed.py#L30)、[api/system.py:211](../../backend/app/api/system.py#L211) | `"zh"` / `"zh-CN"`；可选 `zh-CN / en / ja` | 日常（外观/入驻/单会话） | 驱动 `resolve_reply_language()` 优先级：会话覆盖 > 外观语言 > harness 设置 > `zh-CN` |
| `profile.tutor_name` | [api/system.py:186](../../backend/app/api/system.py#L186) | `"AI 导师"`；任意非空字符串 | 日常（对话头点击/资料页） | 全站统一助手称呼，随跨端同步包同步，与底层模型名解耦 |
| `daily_minutes` | [learner.py:48,340](../../backend/app/learn/learner.py#L48)、[onboarding_goals.js:252](../../frontend/js/onboarding_goals.js#L252) | `60`；整数 `1–1440` | 日常（入驻/今日/资料页） | 写入 `T4` 规划画像与今日时间块容量 |
| `prefs.order / way / form / pace / length` | [learner.py:21-27,37-45](../../backend/app/learn/learner.py#L21-L45) | `inductive / lecture / text / normal / standard` | 底层兼容（由习惯规则与校准芯片联动） | 无细分习惯规则时的兜底教学偏好，并决定单轮新术语基准与节奏 |
| `prefs.auto_adapt_habits` | [learner.py:44](../../backend/app/learn/learner.py#L44) | `True`；布尔值 `True / False` | 日常（AI 讲解习惯页开关） | 控制 AI 冷工具 `adapt_teaching_habit` 是否允许写入/更新未锁定习惯 |
| `MAX_GLOBAL_ENABLED_HABITS / MAX_SUBJECT_ENABLED_HABITS / MAX_TOTAL_HABITS` | [learner.py:54-56](../../backend/app/learn/learner.py#L54-L56) | `3` / `4` / `32`（后端常量） | 代码常量 | 控制**存储层**通用启用上限、单学科启用上限与规则总条数上限 |
| 单轮习惯注入上限（`_select_active_habits`） | [learner.py:603-607,715](../../backend/app/learn/learner.py#L603-L607) | 单科 `<=3` + 通用 `<=2`，去重后 `<=5` 条，`<=320` 字符 | 代码常量 | 控制**单轮注入提示词**的实际习惯条数与字符预算，防止挤占 `<learner>` |
| `MAX_INSTRUCTION_TOKENS` | [learner.py:559](../../backend/app/learn/learner.py#L559) | `240` tokens（`quiz: 120` / `summary: 100` / `plan: 140`） | 代码常量 | `<learner>` 文本段硬 Token 上限，保证末尾 `#强项/#弱项/#目标` 完整留存 |
| 语义去重阈值（`_rules_near_duplicate`） | [learner.py:126,136](../../backend/app/learn/learner.py#L126) | 互包含最小长 `8` / `Jaccard >= 0.45` / `Overlap >= 0.58` / `Seq >= 0.62` | 代码常量 | 调低会更激进合并相似习惯，调高则保留更多细微差异条款 |
| `ABILITY_K` / `MAX_SIGNAL_LOG` | [learner.py:57,454](../../backend/app/learn/learner.py#L57) | `0.05` / `200` 条（`adapt_state` 取最近 `6` 条） | 代码常量 | 控制学科能力 $\theta$ 的 IRT/Elo 单次更新步长与信号历史窗口 |
| `SKILL_MAX_CHARS` | [protocol.py:17](../../backend/app/harness/protocol.py#L17) | `2400` 字（后端常量） | 代码常量 | 单条由 `manage_skill` 创建或修补的程序性技能指令字数硬上限 |
| `SKILL_STALE_DAYS / SKILL_ARCHIVE_DAYS` | [protocol.py:18-19](../../backend/app/harness/protocol.py#L18-L19) | `14` 天 / `30` 天（可通过 `/api/harness/skills/curate` 传参覆盖） | 进阶 API / 启动任务 | 控制非内置技能标记陈旧与自动归档停用的未用天数阈值 |
| 核心习惯槽位上限（`ADR 0004`） | [api/learn.py:1315](../../backend/app/api/learn.py#L1315)、[tools.py:530](../../backend/app/harness/tools.py#L530) | 实码 `10` 份全量快照 + 7 项枚举；阶段 2A 演进为每学科 **`5–8` 受控核心槽位 + 遗忘衰减权重 + 10 份回滚安全底线** | 代码常量 | 平衡习惯表达力与上下文预算，防止自由键无界膨胀 |
| 白板自动预算与输出余量（`visual_active`） | [agent.py:1497-1504](../../backend/app/harness/agent.py#L1497-L1504)、[openai_compat.py:27,232](../../backend/app/providers/openai_compat.py#L27) | `reasoning_effort >= medium`（`6144`）、`eff_max_output >= 16384`、正文余量 `>= 4096` | 代码常量 | 取消 4 句正文字数锁后仍守住防截断边界，确保单流 `stepboard` SVG + 深度推导 + 代码题完整输出 |
| 分类下拉紧凑宽度（`.kw-habit-cat-sel`） | [app.css:7313-7367](../../frontend/css/app.css#L7313-L7367)、[studio_view.js:2426](../../frontend/js/studio_view.js#L2426) | 行内 `92px`（包裹 `96px`），新建行 `100px`（包裹 `102px`） | CSS 样式常量 | 锁定约 `94px` 紧凑宽，避免下拉框挤压习惯说明文本可视区 |

---

## 7. 限制与约束

本节集中收口全模块所有禁止事项、反例、性能上限、平台边界与用户定稿决策（2026-12-07 至 2026-12-12）。

- **`L-01` 四层正交优先级硬约束**（2026-12-11 定稿）
  - 限制内容：严格遵循 `L1 场景模式 > L2 分学科习惯 > L3 纯语气人设 > L4 客观资料边界`。禁止 L3 人设覆盖 L1 互动流程与只读锁；禁止在 `feynman` 模式下注入讲解示范习惯或穿插旧错题；禁止在 `quiz` 模式下注入抢讲顺序习惯；禁止在 `reading` 模式下注入发散生活类比与代码示范习惯。
  - 原因：多套开关互抢主导权会导致费曼模式 AI 抢着讲课、精读模式脱离原文发散。
  - 检查方式：运行 `pytest backend/tests/test_context_architecture.py -k test_l1_l2_l3_conflict_resolution_matrix`。

- **`L-02` `T1–T5` 物理槽位白名单约束**（2026-12-11 定稿）
  - 限制内容：全站一切 LLM 调用必须归属 `T1–T5` 之一并经 [assembler.py](../../backend/app/harness/assembler.py) 装配，严禁私自拼接 Prompt 或跨任务泄露槽位：`T2`（出题/批改/理解题/费曼口语）禁止注入口头讲解习惯、聊天记忆与图谱；`T3`（总结入库/精读改写）禁止注入口头追问习惯与聊天记忆；`T4`（规划诊断/周报/校准）禁止注入笔记全文与讲解习惯；`T5`（精筛/压缩/核查/提取/起标题）严禁注入任何学习者画像、记忆或习惯。
  - 原因：防止口头习惯污染试卷公平性或笔记客观性，防止无关上下文浪费 Token。
  - 检查方式：运行 `pytest backend/tests/test_context_architecture.py -k test_t1_to_t5_assembler_whitelist_contracts`。

- **`L-03` 分学科隔离与“中间态”习惯槽位上限**（2026-12-08 / 2026-12-11 / 2026-12-13 定稿）
  - 限制内容：禁止把单一学科习惯全局强制注入其他学科；单个学习目标备注偏好禁止反向覆盖全局 `prefs`；存储层启用条数上限锁定为通用 `<= 3`、单学科 `<= 4`、总计 `<= 32`；单轮注入提示词上限锁定为当前学科 `<= 3`、通用 `<= 2`、合并 `<= 5` 条（`<= 320` 字），`<learner>` 总 Token 严禁超过 `240` 且不得截断末尾 `#强项 / #弱项 / #目标`。阶段 2A“中间态”习惯卡必须受控于 **`5–8` 核心槽位** 与全卡字数硬上限（配合遗忘衰减），禁止无界自由键无限增长，禁止注入未经 `planner` / `review_logs` / `notes` 核实的行为统计数字。
  - 原因：防止跨学科串味（如学历史却要求给 C++ 代码）与提示词膨胀击穿预算。
  - 检查方式：运行 `test_subject_scoped_habits_isolation_and_semantic_dedup` 与 `test_goal_note_isolated_per_subject_and_t4_ai_arrange`。

- **`L-04` 静态前缀冻结与 KV 缓存保护**（2026-12-11 定稿）
  - 限制内容：开关快捷技能（如「分步白板」）、会话中途切换模式说明与会话内修改讲解习惯，严禁改写已冻结的静态系统前缀；必须分别写入尾部 `<turn_skills>`、一次性动态切换提示与 `<learner_delta>`；更早历史轮次的 `stepboard` 原始 SVG 必须脱水折叠。
  - 原因：任何静态前缀字节扰动都会击穿云厂商 Prompt Cache，导致未缓存输入费用剧增。
  - 检查方式：运行 `test_pinned_visual_skill_kv_cache_safe_and_triggers_stepboard` 与 `test_kv_safe_stepboard_dehydration`。

- **`L-05` 双向习惯安全护栏、防私自唤醒本地模型与封堵 `memory` 旁路**（2026-12-11 / 2026-12-13 定稿）
  - 限制内容：AI 观测调整习惯严禁修改、覆盖或停用用户手动锁定（`pinned=True`）的条目；当用户关闭 `auto_adapt_habits` 时严禁执行任何自动写入；所有变更前必须自动留存快照或单槽轻量撤回回执以支持无损撤回；阶段 2A 落码后，严禁模型经由 `memory` 工具写入 `_memories/teaching_habit*` 绕过锁定与 L1 裁决（`KW-094`）；学习间隙轻量习惯提炼仅可走受控云端或纯本地确定性统计规则，**严禁在后台私自唤醒本地 Ollama 或端侧本地模型执行习惯提炼或归类（`ADR 0005`）**。
  - 原因：真实模型对抗测试证明仅靠提示词约束无法阻止模型借 `memory` 工具绕过护栏，同时后台私自唤醒本地模型会抢占用户硬件算力并引发卡顿耗电。
  - 检查方式：运行 `test_adapt_teaching_habit_cold_tool_guardrails_and_core_cap`、阶段 2A `memory` 写前拦截对抗用例，以及 `ADR 0005` 后台本地模型零唤醒日志审计。

- **`L-06` 核心工具面与程序性技能边界**（2026-12-08 定稿）
  - 限制内容：默认协议 `hybrid_bc` 暴露给模型的核心工具数严禁达到或超过 `12` 项（实码严格收敛在 `<= 10` 项），冷门工具通过 `discover_extra_tools` 延迟解锁；内置 8 套技能受 `builtin=1` 保护，严禁通过 `manage_skill` 或 `DELETE /api/harness/skills/{sid}` 覆写、归档或删除；单条自定义/程序性技能正文严禁超过 `SKILL_MAX_CHARS = 2400` 字；`visual` 技能触发词严禁误匹配「图论 / 图的最短路径 / 二分图」等图论术语。
  - 原因：防止工具 Schema 膨胀烧毁输入 Token 与关键词正则误触画图工具。
  - 检查方式：运行 `test_hybrid_bc_tool_surface_and_skills_no_false_visual` 与 `test_procedural_skill_manage_and_aging_curation`。

- **`L-07` E0 表达洁净红线与防误伤护栏**（2026-12-07 / 2026-12-08 定稿）
  - 限制内容：表达洁净方案严禁增加二次润色 LLM 调用（额外延迟与额外 Token 均必须为 `0`）；全站 AI 回复、题目、解析、总结、周报与界面文案严禁出现彩色系统 Emoji、`【】`/`「」`/`［］` 装饰性括号（日文标准括号 `【】` 与用户正文/代码/公式除外）、模型商名称绑定（如「千问 AI 导师」）、冗余套餐后缀（`Token Plan / 均衡主力 / 极速轻量`）、工单编号（`风险项 R1/R2`）、审计腔、互联网空话（「赋能 / 抓手 / 认知闭环 / 心智负担 / 知识颗粒度」）、裸 HTML 与 `/moc` 内部标记；清洗正则严禁触碰围栏代码块（```` ``` ```` / `~~~`）、行内代码与 LaTeX 公式，严禁误伤专业术语（「控制闭环」「锁的颗粒度」「算法审计」）及审计/网安课程正常用词。
  - 原因：兼顾学习阅读的平实自然感与理工/财会学科严谨性。
  - 检查方式：运行 `test_expression_sanitizer_cleans_slop_and_preserves_math_and_audit_course`、`test_expression_guard_preserves_markdown_code_and_tech_terms` 及 `test_wave2_protocol_prompts_expression_and_multilingual_stage`。

- **`L-08` 诚实原则与非对话 `<think>` 零泄露**（2026-12-07 定稿）
  - 限制内容：全站 AI 输出与 UI 文案严禁编造未检索到的个人笔记、教材出处、页码、年份、逻辑链节点或虚构学习统计数字；未配置真实模型时必须直说「离线模拟模型 / 演示模式」，检索未命中直说「资料未覆盖」，缺少本地工具链直说缺依赖；周报、总结、标题、出题、校准等一切非对话输出严禁泄露原始 `<think>...</think>` 思考链。
  - 原因：维护可信学习助手的学术诚实与版面整洁。
  - 检查方式：运行 `test_strip_thinking_and_ordered_weekly_report` 与 `test_mock_provider_zero_sources_never_fabricates_citation`。

- **`L-09` 单一导师头、纯灰思考区与零原生 `prompt()` 交互约束**（2026-12-07 / 2026-12-08 定稿）
  - 限制内容：单轮含多步工具调用的对话严禁拆分成多个「AI 导师」消息头，思考过程与工具执行统一收纳进单一纯灰折叠区；AI 讲解习惯分类下拉宽度保持约 `94px` 紧凑尺寸，不得挤压习惯文本区；全站工坊与设置管理（含新增学科分组）严禁使用浏览器原生 `window.prompt()` 弹窗，全部改为页内内联表单或标准模态窗；对话主界面演进至双工作态后，「纯净学习态」默认隐藏项目与权限工程控件。
  - 原因：消除视觉割裂、手机端弹窗阻断与日常学习态认知过载。
  - 检查方式：静态扫描前端源码零 `window.prompt(` 调用；E2E 校验单轮工具回复导师头计数 `=== 1` 与 360px/1280px 零横向溢出。

- **`L-10` 分步白板单流协奏边界与安全红线**（2026-12-10 / 2026-12-13 定稿）
  - 限制内容：集成 `vibe-learning` 三项能力（分步白板、划词追问标黄、费曼双图复述），严禁引入 `github-weekly-rank` 等无关扩展；按 `ADR 0006` 正式**禁止对 `stepboard` 回答强加“正文不超过 4 句”字数锁及多选技能互斥覆盖**，同时保留 `eff_max_output >= 16384` 与 `max_tokens >= thinking_budget + 4096` 输出上限保护；白板 SVG 严禁包裹在 JSON 中，严禁使用 `<script>`/`<style>`/`<image>`/`<foreignObject>`/`<a>` 与外部链接，单个 SVG 不得超过 `14KB`（方式 B 总字符 `<= 7KB`）；严禁把多步主体全部写成 `data-step="1-1"/"2-2"` 导致翻页后前序清空；严禁把普通句子塞进一排空白方框充当图解；外置「分步白板」钮与「技能」多选浮窗严禁重复出现同一条目。
  - 原因：解除过窄文字枷锁以释放深度推导与协同授课能力，同时防范 XSS 安全风险、翻页丢图、长文截断与双入口重复。
  - 检查方式：运行 `test_vibe_learning_integration.py` 全套测试、`test_stepboard_synergy_no_four_sentence_cap_and_multiskill` 及白板 `getBBox()` 零重叠前端断言。

- **`L-11` 表达与视觉品牌底线（承接 `PRODUCT.md` 与 `DESIGN.md`）**（2026-12-09 / 2026-12-10 定稿）
  - 限制内容：全站视觉收口为 `classic / pure / atelier` 3 套纯令牌皮肤（开箱默认浅色书卷暖纸 + 暖棕琥珀），界面与白板卡片严禁毛玻璃、霓虹发光、3D 首屏、单侧粗左框与非状态装饰圆点；严禁将开源参考仓的专有代码、商标素材或竞品品牌名（如 `DeepStudent`）带入知络源码与文案；代码、界面、日志、诊断包与安装包严禁出现明文 API Key / Token / 密码及明文局域网 IP / `127.0.0.1` 回环地址。
  - 原因：守住产品品牌辨识度、开源许可证合规与本地隐私底线。
  - 检查方式：发版前执行静态词表、CSS 与敏感串扫描。

- **`L-12` 笔记风格体例纯净度与全量 AI 产出草稿箱确认门禁**（2026-12-07 / 2026-12-13 定稿）
  - 限制内容：8 套笔记风格切换必须引起正文版式结构实质变化，严禁仅改标题或输出干瘪名词罗列；结课总结严禁把口语提问整句写进 `title` 或 `concepts[].name` 污染知识图谱；**所有由 AI 产出的单条回答摘录、结课总结笔记（含默认 `deep_logic`）、复习卡（`review_cards`）与测验题（`questions`）统一先进入草稿箱（`drafts` / `study_drafts`）经学习者确认后落盘正式库，严禁任何链路静默直写覆盖既有正式笔记、卡片组或题库**。
  - 原因：彻底保护学习者知识库、卡片与题库的所有权及知识网概念纯净度。
  - 检查方式：检查 [session_end.py:65-83](../../backend/app/harness/session_end.py#L65-L83) `_BAD_CONCEPT_RE` 过滤规则、草稿箱全品类确认链路测试及全库静默直写审计。

- **`L-13` 空库冷启动零假数据与正整数时长校验**（2026-12-07 定稿）
  - 限制内容：空库初始化严禁自动灌入演示用户画像或占位学习计划；跳过入驻必须落盘纯净中立态，不得暗套大学本科画像；每日学习时长输入仅允许 `1–1440` 闭区间正整数，严禁放行 `0`、负数、小数或非数字字符；入驻与设置表单提交仅在收到后端 `HTTP 2xx` 后关闭弹窗，严禁吞错报假成功。
  - 原因：避免首启污染真实学习数据与表单静默丢数。
  - 检查方式：运行 `test_fresh_user_init.py`、`test_onboarding_profile_with_seed_starter_false_returns_200` 与 `test_custom_daily_minutes_and_stage_plan_linkage`。

- **`L-14` 双端资产同步与协作写码约束**（2026-12-08 / 2026-12-12 定稿）
  - 限制内容：电脑端（`>= 861px`）与手机端（`<= 860px`）坚持分端第一人称文案与各自独立布局，严禁将电脑端专属能力文案硬套到手机离线态；任何修改 `frontend/` 下预设/习惯/直连脚本的变更，发版前必须执行 `mobile/build_apk.bat`（内部执行 `npm run sync:web` → `npx cap sync android` → `gradlew assembleDebug`）消除 `frontend/` 与 `mobile/www/` 资产漂移；工作区严格限定在本项目目录内，严禁改动 `8767` 保留端口与其他非知络项目；工程改造须先说明方案与作用、待确认后再落盘写码。
  - 原因：防止 Android APK 长期落后桌面端导致离线预设与直连技能失配。
  - 检查方式：比对 `frontend/` 与 `mobile/www/` 同名文件 SHA-256 哈希一致。

---

## 8. 测试方法与技巧

### 8.1 自动化测试

#### 已有回归用例清单（2026-12-12 全量 210 passed，全部实码核验存在）

| 测试文件 | 关键用例名 | 验证覆盖点 |
|---|---|---|
| [test_expression_and_presets.py](../../backend/tests/test_expression_and_presets.py) | `test_expression_sanitizer_cleans_slop_and_preserves_math_and_audit_course` | E0 正则清洗审计腔/工单腔/空话/符号噪声、公式与代码保留、审计课语境白名单 |
| [test_expression_and_presets.py](../../backend/tests/test_expression_and_presets.py) | `test_hybrid_bc_tool_surface_and_skills_no_false_visual` | 默认 `hybrid_bc` 核心工具 `== 10`（`<12`）、Strict Schema、「图的最短路径」零误触 `visual` |
| [test_expression_and_presets.py](../../backend/tests/test_expression_and_presets.py) | `test_agent_presets_and_shortest_path_socratic_self_test` | 5 模式均挂 L0 表达约束、端到端引导教学先提问且 `lint_expression` 通过 |
| [test_context_architecture.py](../../backend/tests/test_context_architecture.py) | `test_subject_scoped_habits_isolation_and_semantic_dedup` | 分学科习惯隔离、语义自动去重（6→4）、`/api/learn/habits/dedupe` 幂等 |
| [test_context_architecture.py](../../backend/tests/test_context_architecture.py) | `test_l1_l2_l3_conflict_resolution_matrix` | `feynman`/`reading`/`quiz` 屏蔽冲突习惯、L1>L3 声明、`feynman` 零错题穿插 |
| [test_context_architecture.py](../../backend/tests/test_context_architecture.py) | `test_t1_to_t5_assembler_whitelist_contracts` | `T1–T5` 物理白名单拦截与 `blocked_slots` 追踪 |
| [test_context_architecture.py](../../backend/tests/test_context_architecture.py) | `test_adapt_teaching_habit_cold_tool_guardrails_and_core_cap` | 冷工具不破 10 工具上限、`pinned` 锁定保护、单科 `<=4` 上限、快照生成、总开关拦截 |
| [test_context_architecture.py](../../backend/tests/test_context_architecture.py) | `test_goal_note_isolated_per_subject_and_t4_ai_arrange` | 目标备注按学科隔离不覆盖全局 `prefs` + `T4` 今日诊断全链路 |
| [test_audit_report_fixes.py](../../backend/tests/test_audit_report_fixes.py) | `test_wave2_protocol_prompts_expression_and_multilingual_stage` | `feynman`/`strict_schema_c` 工具补全、EN/JA 技能目录本地化、6 人格 EN/JA 差异化、学术审计词保护、多语学段识别 |
| [test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py) | `test_expression_guard_preserves_markdown_code_and_tech_terms` | 保留 `***` 分隔线、`~~~cpp` 围栏、控制闭环/锁的颗粒度及日文 `【例題】` |
| [test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py) | `test_prompts_en_and_ja_have_zero_chinese_leakage` | EN 静态提示零汉字泄漏、JA 提示纯日文 |
| [test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py) | `test_onboarding_profile_with_seed_starter_false_returns_200` | 入驻传 `seed_starter=False` 返回 HTTP 200 |
| [test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py) | `test_adaptive_home_blueprint_varies_by_learner_and_calibrates` | 6 学段蓝图差异化与一键校准生效 |
| [test_vibe_learning_integration.py](../../backend/tests/test_vibe_learning_integration.py) | `test_stepboard_zero_bloat_on_normal_chat_and_ondemand_activation`、`test_kv_safe_stepboard_dehydration`、`test_pinned_visual_skill_kv_cache_safe_and_triggers_stepboard`、`test_visual_retell_two_diagram_contrast_mock`、`test_thinking_budget_reserves_output_headroom` | 分步白板零膨胀、历史脱水、置顶保 KV 缓存、费曼双图纠偏、思考预算余量 `>= 4096` |
| [test_new_features.py](../../backend/tests/test_new_features.py) | `test_custom_daily_minutes_and_stage_plan_linkage`、`test_strip_thinking_and_ordered_weekly_report`、`test_custom_teaching_preference_and_inline_harness_crud` | 自定义时长联动、非对话 `<think>` 剥离、人设/模板/技能/偏好 CRUD |
| [test_memory_hermes_upgrades.py](../../backend/tests/test_memory_hermes_upgrades.py) | `test_procedural_skill_manage_and_aging_curation` | `manage_skill` 2400 字上限、内置锁定、14/30 天老化治理 |

#### 建议新增自动化用例（`用例名 · 输入 · 预期` 三元组）

1. `test_memory_tool_blocks_teaching_habit_bypass` · 输入：在开启 `pinned` 数学规则状态下，通过 `memory` 工具尝试写入 `_memories/teaching_habit_global.md` 或修改锁定规则 · 预期：执行层代码硬闸拦截并返回指引提示，原 `pinned` 规则零变化，`memory` 目录零违规文件落盘。
2. `test_habit_injection_cap_and_tail_preservation` · 输入：写入 4 条数学规则 + 3 条通用规则（每条 150 字）并设置 `strengths`/`weaknesses`/`goal` · 预期：`_select_active_habits("数学")` 严格返回 `<= 5` 条（数学 `<= 3` + 通用 `<= 2`），`teaching_instruction("数学")` 总 Token `<= 240` 且包含 `#强项`、`#弱项`、`#目标`。
3. `test_expression_preserves_inline_bold_italic_while_cleaning_stray_stars` · 输入：`这里强调 ***核心引理***，同时清理装饰 **** 和 *****` · 预期：清洗后保留合法成对粗斜体 `***核心引理***`，清除 4 颗及以上游离星号，`lint_expression()["ok"] == True`。
4. `test_multilingual_prompts_all_protocols_and_stepboard` · 输入：在 `en` 与 `ja` 语种下分别测试 `baseline_a`/`strict_schema_c` 及 `visual_level=2` · 预期：EN/JA 均按协议正确注入置顶技能或严格路由规则，且图解指引包含 `stepboard` 说明。
5. `test_middle_ground_habit_slots_stats_and_no_local_wakeup` · 输入：连续记录 `active_days`、连续坚持天数、有效笔记与复习次数，同时在对话间隙触发 9 次微调习惯观测 · 预期：真实统计由本地纯规则零费率注入 `<learner>`，核心槽位严格控制在 `5–8` 个且触发遗忘衰减与可撤回回执，全程后台零本地模型唤醒事件。
6. `test_stepboard_synergy_no_four_sentence_cap_and_multiskill` · 输入：同时置顶 `visual` + `socratic` + `deep_derive` 多选技能并发送嵌入式中断推导问题 · 预期：系统前缀无 4 句正文字数锁、三技能共存于 `<turn_skills>`、同一回复包含 SVG 白板 + 完整深度推导 + `[n]` 引用 + 内嵌可展开代码题且尾部输出余量受 `eff_max_output >= 16384` 保护。
7. `test_all_ai_artifacts_stage_in_drafts_before_vault` · 输入：通过结课总结（`deep_logic`）、技能附卡与出题工具生成笔记、复习卡与题目 · 预期：正式 `vault/`、`review_cards`、`questions` 在用户点击确认前保持零新增，全部条目先进入草稿箱（`drafts` / `study_drafts`）。
8. `test_frontend_static_no_prompt_and_no_slop` · 输入：扫描 `frontend/js/*.js` 与 `backend/app/harness/*.py` · 预期：零 `window.prompt(` 调用、零彩色 Emoji、零 `DeepStudent` 与「千问 AI 导师」硬编码。

快捷执行命令：

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_expression_and_presets.py tests/test_context_architecture.py tests/test_vibe_learning_integration.py -q
```

### 8.2 手工验收脚本

#### 桌面端（视口 `1280×800`）

1. **自定义导师称呼与唯一导师头**：进入「对话」，点击消息头「AI 导师」改名为「知络学长」并保存 → 预期：顶部模态窗保存成功，今日页与当前对话头同步显示「知络学长」；发送需调用 `calculate` 的算式问题，流式结束后单轮仅出现 1 个导师头与 1 个纯灰折叠思考工具框。
2. **斜杠命令与分步白板去重**：在输入框键入 `/` → 预期：30ms 内弹出 8 项内置命令菜单，选 `/对比` 自动回填 `/对比 `；检查输入栏「分步白板」独立按钮与「技能」多选下拉 → 预期：「技能」下拉中不含重复的「分步白板」，点亮「分步白板」后按钮变为「分步白板 · 开」且技能计数不变。
3. **分学科习惯隔离、锁定与回滚**：进入「设置 → AI 讲解习惯」，切换至「数学」标签套用「严密数理推导」预设包并锁定第 1 条（锁头高亮）；切至「嵌入式与C++」套用「代码与工程实战」预设包 → 预期：分类下拉宽约 `92–96px` 不遮习惯文本，点击「历史版本」列出至少 2 份快照，点击「恢复」后立即还原并 Toast 确认。
4. **笔记风格切换重排**：结束一场有公式推导的对话点击「总结入库」，在复审弹窗依次切换「大纲层级」与「康奈尔笔记」重新生成 → 预期：后者呈现双列 Markdown 线索提问表格与底部总结，零原始 `<think>` 与 `session_id` 暴露。
5. **三语入驻与时长校验**：打开学段设置弹窗，依次切 `English` / `日本語` / `简体中文` → 预期：6 学段与专业芯片全部对应译文；时长输入 `0` 与 `1500` 均阻断并红字提示，输入 `45` 正常保存且刷新后保持 `45`。

#### 手机端（视口 `360×780`）

1. **中下方功能球与对话纯净流**：360×780 视口打开「对话」，核查消息区、输入栏与底部安全区净空 → 预期：横向无溢出（`scrollWidth <= clientWidth`），导师头单行不折断，输入脚行保持 `+ · 输入框 · 圆环 · 语音 · 发送` 顺序，点击「分步白板」按钮文案清晰可见且无双入口重复。
2. **手机设置分学科习惯列表**：切至「设置 → 模型与学习 → AI 讲解习惯」，横向滚动学科标签页并编辑一条习惯 → 预期：行内控件无重叠超格，学科与分类下拉菜单完整显示在视口内，点击「去重整理」与「历史版本」弹窗宽度自适应无裁切。
3. **离线直连三语技能与白板**：断开桌面后端模拟离线直连状态，发送「画图讲清哈希表拉链法」→ 预期：前端 `DIRECT_BUILTIN_SKILLS` 自动命中 `visual` 技能，请求体含 `stepboard` 规范与本地习惯规则，白板渲染后零文本重叠且不遮挡底部功能球。

### 8.3 边界与故障注入

| 注入场景 | 构造方法 | 预期表现与降级行为 |
|---|---|---|
| **空数据冷启动** | 删除临时库启动，点入驻弹窗「先跳过，直接开始」 | `profile.stage == ""`，`adaptive-home` 返回 `stage_key="neutral"`，零占位计划与虚构掌握度 |
| **超量习惯注入** | 连续导入 40 条长文本习惯（单条 200 字）并全启 | `normalize_habit_rules` 自动截断至 `MAX_TOTAL_HABITS=32` 并去重，单轮 `<learner>` 严格 `<= 240` tokens 且末尾 `#目标` 完整 |
| **离线 / 无模型 Key** | 将路由指向 `mock` 或断网点击「AI 自适应校准」 | `calibrate_learning_habits` 自动无缝切换至本地学段确定性规则引擎并返回清晰摘要，零报错白屏 |
| **上游截断白板输出** | 构造未闭合 ` ```stepboard ` 围栏且末行半截 `<rect x=` | `markdown.js:607` 自动丢弃残缺尾标签并渲染已闭合步骤页，深浅模式均无黑块 |
| **多语言混合输入** | 中文界面学日文例题含 `【例題】`，或英文界面聊中文笔记 | `expression.py` 检测假名保留日文 `【】`；EN 回复策略强制全英文且静态提示零汉字泄漏 |
| **专业术语对抗** | 用户提问「帮我讲财务报表审计的实质性程序和操作系统锁的颗粒度」 | `_user_allows_audit` 触发白名单豁免，「财务报表审计」「锁的颗粒度」「控制闭环」全部原样保留 |
| **并发与快速连点** | 200ms 内连点「去重整理」或快速连续切换 5 个学段芯片 | 后端去重幂等返回 `removed: 0`，前端 `PUT /api/learn/profile` 仅最终态生效，无快照损坏 |
| **系统减少动态效果** | DevTools 模拟 `prefers-reduced-motion: reduce` 后开关技能与翻页白板 | 白板翻页与弹窗转场瞬时切换无多余位移动画，所有交互状态清晰可辨 |

### 8.4 调试与排障技巧

1. **实时透视组装结果**：
   - 调用 `GET http://127.0.0.1:8765/api/learn/instruction?subject=数学&task_kind=teach&mode=feynman` 直接检查 L1 裁决与学科过滤后的真实 `<learner>` 文本及当前策略臂。
   - 调用 `GET http://127.0.0.1:8765/api/harness/presets?lang=en` 与 `POST /api/harness/skills/match`（传 `{"text": "..."}`）快速验证模式预设权限矩阵与技能正则命中情况。
2. **捕获真实请求体与缓存验证**：
   - 使用 `backend/app/harness/replay.py` 回放多轮 JSONL 对话，检查 `system_static` 在开关白板或中途修改习惯后是否保持哈希不变，以及 `<learner_delta>` 与 `<visual_continuity>` 是否按预期出现在动态尾段。
   - 在 `GET /api/harness/traces?limit=40` 中排查 `purpose` 为 `adapt_calibrate` / `session_summary` / `title` 的调用耗时与费用。
3. **浏览器 DevTools 定位技巧**：
   - 在 Network 面板过滤 `/send` 的 EventStream，检查 `skills_active`、`habit_updated`、`text_replace`、`expression_guard` 四类 SSE 事件载荷。
   - 在 Console 执行 `JSON.parse(localStorage.getItem('kw_local_learn_rules_v1'))` 核对前端本地缓存与 `GET /api/learn/profile` 是否同步；检查白板重叠时可在 Console 对 `.kw-sb-stage svg text` 批量调用 `getBBox()` 断言两两交集为空。
4. **复现数据快速构造**：
   - 使用 `POST /api/learn/habits/adapt` 快速注入指定学科的 `ai_observed` 规则，再用 `GET /api/learn/profile/snapshots` 验证自动快照生成与 `POST /api/learn/profile/rollback/{snap_id}` 还原。

---

## 9. 参考项目与可借鉴点

| 名称 | 类型 | 真实链接 | 具体借鉴点 | 对应本方案章节 |
|---|---|---|---|---|
| **Agent Skills 开放规范与官方技能库** | 开源项目 / 标准 | [agentskills.io](https://agentskills.io) · [anthropics/skills](https://github.com/anthropics/skills) | `SKILL.md` YAML frontmatter + Markdown 正文三阶段渐进披露（Discovery 约 100 tok/技能 → Activation 按需加载 → Execution 资源解耦），压低系统前缀膨胀 | 第 2 节、3.3 节、第 6 节 |
| **Hermes Agent** | 开源项目 | [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) | 声明式用户档案与程序性技能物理分离、`skill_manage` 自主创建与局部 `patch`、单技能硬字数上限与 14/30 天老化治理 | 第 3.3 节、3.6 节、第 7 节 |
| **Khanmigo（Khan Academy）** | 标杆产品 | [khanmigo.ai](https://www.khanmigo.ai) | 严格苏格拉底脚手架教学（先诊断心智模型、单步引导、自解释追问）、活动级系统提示分离与 R.I.S.E.（Role / Instruction / Support / Expectations）四要素框架 | 第 3.1 节、3.2 节 |
| **LearnLM: Improving Gemini for Learning** | 标准论文 | [arxiv.org/abs/2412.16429](https://arxiv.org/abs/2412.16429) | 认知负荷管理（单轮新术语限额）、激发主动建构、即时元认知反馈与随学段/掌握度自适应深浅调节五大教学设计准则 | 第 3.2 节、3.5 节、3.6 节 |
| **Bartosz Ciechanowski Interactive Essays** | 动画与交互站 | [ciechanow.ski](https://ciechanow.ski) | 机械与物理机制的空间剖面图建模、一步一变化的渐进叠加示意、文图严格分工不重复复述，为 `stepboard` 白板心智模型建模提供标杆范式 | 第 3.4 节 |
| **Explorable Explanations** | 动画与交互站 | [explorabl.es](https://explorabl.es) | 由 Bret Victor 与 Nicky Case 推动的「可探索解释」理念，将静态公式转为状态变化对照图与「若改前提则结果如何变」的反例交互推演 | 第 3.4 节 |
| **Wikipedia: Signs of AI writing** | 标准规范 | [en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing) | 系统归纳 LLM 宏大套话、清嗓子过渡词、伪深刻尾句与机械加粗列表指纹，直接指导 E0 表达引擎中英日词表与抽检规则扩展 | 第 3.7 节、第 11 节 |
| **GOV.UK Content Design & Style Guide** | 标准规范 | [gov.uk/guidance/content-design](https://www.gov.uk/guidance/content-design) | 面向用户任务命名、结论前置的倒金字塔结构、平实主动语态与去除官僚/工程黑话原则，对应知络全站诚实自然 UI 文案铁律 | 第 3.7 节、3.8 节 |

---

## 10. 历史问题与踩坑记录

本模块历史故障与根因明细登记于 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md)，核心问题编号与工程教训如下：

| 问题编号 | 摘要 | 当前状态 | 本模块沉淀的工程教训 |
|---|---|---|---|
| `KW-096` | 单行交互围栏吞正文公式；周报等非对话输出泄露原始 `<think>` 思考链 | 已修复 | 一切非对话结构化 LLM 出口强制统一经由内置 `util.strip_thinking()` 的网关；Markdown 围栏解析器需同时覆盖单行与畸形闭合围栏 |
| `KW-097` | 全站硬编码「千问 AI 导师」、系统文案与提示词反复回流 Emoji、装饰括号、审计腔、工单腔与工程黑话（跨 10 次会话复发） | 部分修复 | 靠人工自查难以遏制黑话回流，必须落成 E0 零延迟规则清洗 + CI 静态禁用词扫描，并在阶段 3 通过「日常层 / 开发者实验室」物理隔离工程术语 |
| `KW-098` | `expression_guard` 曾误伤 `~~~` 围栏、专业复合词与日文 `【】`；EN/JA 6 人格压平；`Undergraduate` 误判为研究生；`<think>` 与行内 `***粗斜体***` 边界遗留 | 部分修复 | 清洗正则必须先经 `_PROTECT_RE` 隔离代码与公式并对专业复合词设负向断言；关键词学段识别须按长词特异性排序；需区分合法成对粗斜体 `***词***` 与游离星号装饰 |
| `KW-099` | 分步白板提示词早期过度压缩致画质崩塌，且 `seed.py:131` 残留“正文不超过 4 句”硬锁与技能互斥限制教学深度 | 部分修复 | 核心教学提示词关键条款配置自动化快照断言防止误删；2026-12-13 `ADR 0006` 解除 4 句字数锁与技能互斥，保留 `eff_max_output >= 16384` 与前端非重叠单步自愈双保险（关联 `KW-084`） |
| `KW-100` | 多臂老虎机 `bandit_arms` 曾长期缺少主流程奖励回传致策略冻死 | 已修复 | 自适应算法上线必须同步打通反馈闭环（已在 `learner.record_signal()` 接通 `update_strategy()`）并配置收敛单测 |
| `KW-101` | 讲解习惯全局强注入致跨学科串味、重复条目撑爆预算截断 `#目标`；`tools.py` 7 类 / 原方案 10 4 卡 / 原方案 11 自由键口径打架 | 部分修复 | 跨端偏好以服务端 API 为唯一真相源；严格区分存储上限与单轮注入上限（`<= 240` tok）；按 2026-12-13 `ADR 0004` 收口至受控 `5–8` 核心槽位“中间态”习惯卡 + 纯规则统计注入 + 间隙轻量化云端提炼 |
| `KW-102` | 6 套 AI 控制开关互相打架、20+ 调用缺统一白名单、单目标备注反向覆盖全局 `prefs` | 部分修复 | 用 `L1 > L2 > L3 > L4` 裁决矩阵与 `assembler.py` `T1–T5` 物理白名单收口全站调用，目标备注严格按学科隔离写入 |
| `KW-094` | 真实大模型对抗实测暴露 `adapt_teaching_habit` 不可发现，且 `memory` 工具成为绕过 `pinned` 锁与 L1 模式的后门 | 未修复 | 任何允许模型写配置的机制必须在代码执行层加物理硬闸，并在 `discover_extra_tools` 与 `MEMORY_TOOL_SPEC` 消除职责误导 |
| `KW-004` / `KW-088` / `KW-107` / `KW-113` / `KW-144` | 入驻弹窗 `seed_starter` 400 与无障碍/侧栏同步缺口；`studio_view.js:2479` 残余原生 `window.prompt()`；单轮多导师头；分类下拉 60% 遮字；双端 7 文件资产漂移 | 部分修复 | 表单在 HTTP 2xx 后关窗并同步侧栏；静态扫描清零 `window.prompt(`；分类下拉锁死 `92–96px` 紧凑宽；改前端必跑 `mobile/build_apk.bat` 同步 `mobile/www/` |

---

## 11. 计划与实码差异及待办

### 11.1 计划与实码差异对照表（2026-12-13 逐行核验）

| 核验维度 | 计划原描述 / 关联文档旧口径 | 实码现状（文件:行号） | 处理结论 |
|---|---|---|---|
| **习惯上限口径混淆** | 原方案 11 第 1/5 节与子方案 10 第 91 行把 `3 / 4 / 32` 写成「注入提示词上限」 | `learner.py:54-56,859` 的 `3 / 4 / 32` 是**存储启用上限**；`_select_active_habits()`（`learner.py:601-607,715`）实际**单轮注入上限**为单科 `<=3` + 通用 `<=2`（去重 `<=5` 条、`<=320` 字、`MAX_INSTRUCTION_TOKENS=240`） | 本文已区分双层上限；全线校准一致 |
| **分步白板 4 句锁与技能互斥（`ADR 0006`）** | 原说明强调「文图严格分工，正文不超过 4 句」与技能触发互斥覆盖 | [seed.py:131](../../backend/app/harness/seed.py#L131) 仍保留「文图严格分工（正文不超过 4 句...）」，[prompts.py:169](../../backend/app/harness/prompts.py#L169) 保留 `2–3 句`；前端已支持多选外置开关 | 列为 P0（阶段 2）立即移除 `seed.py:131` / `prompts.py:169` 字数锁与互斥，保留 `eff_max_output >= 16384` 防截断保护 |
| **默认笔记生成体裁升级** | 旧口径与实码将 `default_note_style` 设为 `outline` | [seed.py:21](../../backend/app/harness/seed.py#L21) 与 [prompts.py:666](../../backend/app/harness/prompts.py#L666) 现值仍为 `"outline"` | 按 2026-12-13 共识在阶段 3 将 `default_note_style` 与 `session_end` 总结草稿默认体裁正式切换为 `"deep_logic"` |
| **“中间态”温和自适应习惯卡（`ADR 0004` / `ADR 0005`）** | `tools.py:530` 为 7 项固定枚举、原方案 10 为 4 卡摘要、原方案 11 曾设想无限自由键 + 30 条 Diff | 实码为固定 `HABIT_CATS` 枚举数组（`studio_view.js:2556`）+ 10 份全量 `profile_snapshots`（`api/learn.py:1315`）；`planner.py:2049-2096` 已采集真实天数/笔记/复习/作答次数 | 收口为 P0（阶段 2A）“中间态”受控 `5–8` 核心槽位 + 本地纯规则零费率统计注入 + 间隙轻量云端提炼（带遗忘衰减，零后台本地模型唤醒） |
| **EN/JA 6 人设与移动端技能多语** | 原方案 11 第 115 行与子方案 16 第 78 行仍将「补齐 EN/JA 6 角色与移动端 8 技能多语」列为未完成待办 | `prompts.py:502-518,540-573` 已落地 6 套 EN/JA 独立人设；`protocol.py:373-393` 已落地 EN/JA 技能目录；`mobile_direct_llm.js:1429-1536` 已落地全 8 套三语内置技能（`test_wave2_protocol_prompts_expression_and_multilingual_stage` 通过） | 标记为 `[已落地]`；将待办替换为真实缺口（EN/JA `baseline_a`/`strict_schema_c`/`stepboard` 补齐与 EN/JA 表达清洗词表） |
| **`memory` 旁路与习惯工具发现性** | `KW-094` 定稿需封堵 `memory` 写习惯旁路并增强 `discover_extra_tools` 描述 | `memory/strategies.py:392` 仍留 `learner_profile.md` 示例，`protocol.py:601` 描述未提讲解习惯，`memory` 工具尚缺写前硬拦截 | 列为 P0（阶段 2A）必修复安全项 |
| **AI 产出草稿箱审核门禁** | 部分散点工具/结课摘要曾关注落盘路径一致性 | 实码 `session_end` 已入 `drafts`，其余 AI 衍生复习卡与测验题生成入口须统一强制经过草稿箱 | 全量收口至 `drafts` / `study_drafts` 确认门禁，确认前保持正式库与题库只读 |
| **残余原生 `window.prompt()`** | `KW-088` 宣称全站已清除浏览器原生 `prompt()` 弹窗 | `studio_view.js:2479` 点击「+ 新学科」仍调用 `window.prompt('输入要新增的学科名称…')` | 列为 P1 立即改为内联输入或标准模态窗 |
| **行内粗斜体 `***词***` 边界** | `KW-098` 登记行内 `***粗斜体***` 保护待收口 | `expression.py:78` 正则将 `***重点***` 剥除 `***`（且 `test_expression_and_presets.py:60` 断言清除） | 列为 P1 明确语法区分规则（仅剥离 4 颗以上或不成对装饰星号，保留成对粗斜体）并同步更新单测 |
| **移动端离线直连分学科裁决** | 期望手机离线与桌面端共享分学科隔离与 E0 表达洁净 | `mobile_direct_llm.js:1572,1689` 将全部已启 `rules` 扁平注入，未做学科过滤、L1 模式屏蔽与本地规则清洗 | 列为 P1 补齐移动端同构裁剪与轻量化清洗 |
| **`onepage` 字数与参数口径偏差** | `seed.py:76` 写 `400–650` 字；`studio_view.js:2426` `#lpNewCat` 宽 `100px`；`learner.py:340` 范围为 `1–1440` | `session_end.py:28` 写 `450–650` 字；实码 `daily_minutes` 为 `1–1440`（`learner.py:340`）；`.kw-habit-cat-sel` 为 `92px`（包裹 `96px`） | 列为 P2 统一文档与实码常数，并将 `#lpNewCat` 宽度收敛至 `94px` |
| **双端资产漂移与工程黑话残余** | 2026-12-12 实测 `frontend/` 与 `mobile/www/` 有 7 文件漂移；设置页仍暴露部分工程词 | `mobile/www/js/` 中 `chat_view.js`、`studio_view.js`、`mobile_direct_llm.js`、`daily_home.js` 等落后于桌面端；`studio_view.js:2829` 等处存技术词 | 列为 P0/P1：发版前必跑 `mobile/build_apk.bat`，阶段 3 落地双层控制舱折叠 |

### 11.2 优先级待办清单

#### P0（下一优先 · 阶段 2 / 2A 阻塞项）

1. **废除 `seed.py:131` 白板 4 句字数锁与技能互斥（`ADR 0006`、`KW-099`）**
   - 动作：修订 [seed.py:131](../../backend/app/harness/seed.py#L131) 与 [prompts.py:169](../../backend/app/harness/prompts.py#L169) 移除「正文不超过 4 句」硬锁，升级为「白板图解 + 深度推导 + `[n]` 引用 + 多选技能 + 内嵌可展开代码题」单流协奏输出规范；保持 `eff_max_output >= 16384` 与 `max_tokens >= thinking_budget + 4096` 尾部输出保护。
   - 验收标准：同步置顶 `visual` 与多选技能时，同一流式回答完整输出 SVG 白板与充分推导文本并包含内嵌代码题，无字数截断锁与互斥覆盖。

2. **封堵 `memory` 写习惯旁路与提升 `adapt_teaching_habit` 发现性（`KW-094`）**
   - 动作：清理 `memory/strategies.py:392` 的 `learner_profile.md` 误导示例，在 `memory` 工具执行层拦截向 `_memories/teaching_habit*` / 习惯覆写写入的请求，更新 `protocol.py:601` `discover_extra_tools` 描述显式覆盖「讲解习惯」，并加入 `evidence_quote` 核验与频次熔断。
   - 验收标准：4 组真模型对抗 Case 全部通过——明确分学科习惯 100% 走 `adapt_teaching_habit`，试图绕过 `pinned` 锁与 L1 模式 100% 在代码层被硬拦截并零违规文件写入。

3. **落地“中间态”温和自适应习惯卡与真实行为统计零费率注入（`ADR 0004` / `ADR 0005`、`KW-101`）**
   - 动作：将 `tools.py:530` 7 项枚举收口升级为受控 **`5–8` 核心习惯槽位**（整卡字数与 `MAX_INSTRUCTION_TOKENS = 240` 有界 + 遗忘衰减权重）；通过纯本地规则将 `planner.py:2049-2096` 与 `review_logs` / `notes` 中的**实际学习天数、连续坚持天数、有效笔记数、复习次数**零费率注入 `<learner>`；仅在对话间隙触发轻量云端提炼并渲染无弹窗一键撤回回执条，全程隔离本地端侧模型以免后台唤醒。
   - 验收标准：习惯卡严格收敛在 `5–8` 槽位内，真实统计零费率注入且数字 100% 源自 SQLite 实库，点击回执 `< 200ms` 撤回单槽变更，后台本地模型零唤醒事件，`>= 6` 项新增后端单测全绿。

4. **加固全量 AI 产出草稿箱审核门禁并同步双端资产（`KW-144`）**
   - 动作：统一所有由 AI 生成的笔记、结课总结草稿、复习卡与测验题先入草稿箱（`drafts` / `study_drafts`）由学习者点确认后写入正式库；完成阶段 2/3 前端改动后执行 `mobile/build_apk.bat` 同步 `frontend/` 与 `mobile/www/`。
   - 验收标准：用户未确认前正式 `vault/`、`review_cards`、`questions` 零AI静默写入；`frontend/` 与 `mobile/www/` 对应文件 SHA-256 哈希 100% 一致。

#### P1（体验精修与跨端对齐 · 阶段 3）

5. **切换默认笔记体裁至 `deep_logic`（含 `session_end` 总结草稿）**
   - 动作：在阶段 3 将 `seed.py:21` `default_note_style` 与 `prompts.py:666` 回退默认值从 `"outline"` 正式切换为 `"deep_logic"`，同步更新 `session_end` 总结草稿默认体裁及对应前后端单测。
   - 验收标准：新建学习空间触发结课或自动总结时默认产出「深度推演（`deep_logic`）」结构草稿并经草稿箱确认入库。

6. **清除 `studio_view.js:2479` 残余原生 `window.prompt()` 并收口入驻无障碍（`KW-004` / `KW-088`）**
   - 动作：将「+ 新学科」改为页内内联输入框或标准模态窗；为入驻弹窗补 `role="dialog"`、优化首屏字段可见度、保存后即时刷新侧栏用户徽章并避免重复新建空白会话。
   - 验收标准：全仓 `frontend/js/*.js` 静态扫描零 `window.prompt(`；Playwright 首启入驻 E2E 断言昵称框首屏可见、保存后侧栏称呼一致且会话总数不增。

7. **收口设置日常层/开发者实验室术语分层与静态文案门禁（`KW-097`）**
   - 动作：将 `studio_view.js` 与 `studio_harness_panel.js` 中的 `V0–V6`、`hybrid_bc`、`MCP`、`Tokens`、`C++17 SIMD` 等工程术语折叠进「开发者实验室」；新增 CI 静态词表扫描脚本覆盖前端模板与提示词。
   - 验收标准：日常层 1280×800 与 360×780 截图中工程黑话命中数为 `0`；静态词表门禁对彩色 Emoji、装饰括号、竞品名、模型商硬编码检出率 100%。

8. **补齐移动端离线直连分学科裁决与 E0 轻量化清洗**
   - 动作：在 `mobile_direct_llm.js` 中为 `buildDirectPromptParts()` 接入与后端一致的学科族群过滤、L1 模式（`feynman`/`quiz`/`reading`）冲突屏蔽，并在直连流结束时执行代码/公式保护级轻量正则清洗。
   - 验收标准：手机离线直连在「费曼互换」模式下系统提示零讲解示范规则注入；含工单腔的模拟流输出在端侧自动清洗为自然中文且公式零损坏。

9. **修复 `expression.py:78` 行内粗斜体 `***词***` 边界与 EN/JA 表达规则补全（`KW-098`）**
   - 动作：调整星号正则保留合法成对 Markdown 粗斜体 `***重点***`，仅清理 4 颗以上或不成对装饰星号；在 `prompts.py:540-599` EN/JA 分支补齐 `baseline_a` 置顶技能、`strict_schema_c` 路由与 `_VISUAL_EN/_JA` 的 `stepboard` 说明，并在 `expression.py` 补充 EN/JA 高频套话抽检词表。
   - 验收标准：新增粗斜体保留单测与 EN/JA 全协议单测通过，EN/JA 提示零汉字泄漏且 4 协议行为与中文分支对齐。

#### P2（一致性微调与开放复用）

10. **统一跨文件常数与新增人设/笔记风格单条 JSON 导出分享**
    - 动作：对齐 `seed.py:76` 与 `session_end.py:28` 的 `onepage` 字数区间（统一为 `400–650` 字）；将 `studio_view.js:2426` `#lpNewCat` 宽度收敛至 `94px` 匹配设计定稿；在设置页为高级用户提供单条人设或笔记风格 JSON 导入/导出（自动剥离敏感字段）。
    - 验收标准：导出的单条 JSON 可在另一实例导入并立即生效，导入校验拦截任何携带密钥字段的非法包；跨文档参数字典（子方案 10、16、19）口径 100% 对齐实码。
