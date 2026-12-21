# 专项子方案 10：Agent Harness 工程内核与本地项目实战设计

| 文档属性 | 内容说明 |
|---|---|
| **隶属总框架** | [知络总架构与板块规划书](../总架构与板块规划书.md) |
| **分工定位** | 负责四层正交规则裁决、`T1` 至 `T5` 物理白名单模板、工具与技能四协议及程序性技能老化治理、有状态 ReAct 主循环（并发只读、步间插话、长思考轨迹持久化、代码沙箱反思、专家子会话与单轮字节级快照回滚）、对话忠实逻辑链（`logic_chain.py`）、分步白板去锁多能力协奏、对话内嵌隔离沙箱代码题与配对 AEAD 加密远控防爆沙箱、三层扩展工坊、单会话工程项目模式红绿差异审批工作台，以及 `plan_state.py` 末尾锚点、`diagnostics.py` 超长输出溢写、`permissions.py` 四层安全硬墙与 33 项离线确定性评测门禁 |
| **当前状态** | `[核心已落地]`（ReAct 主循环、四层规则与只读教学模式物理写盘锁、`T1` 至 `T5` 模板含 `media/lessons.py` 纳管与日语分支、`plan_state.py` 末尾锚点与跨端同步、`diagnostics.py` `spill_id` 溢写与无损分片回读、`permissions.py` 四层引擎与敏感文件及目录硬墙、单会话 `mode=='project'` 物理隔离与红绿差异三档审批加 TOCTOU SHA-256 复核及 BOM 与 CRLF 字节级撤回、分步白板去 4 句锁多技能协奏与内嵌 `<iframe sandbox="allow-scripts">` Blob Worker 代码卡、架构深化 C5 独立 `logic_chain.py` 只读查询、32,000 字思考轨迹与 `thinking_ms` 持久化、两轮安全审计沙箱与 SymPy 加固、工单 24 AEAD `remote_code_check` 远控沙箱、`KW-092` 与 `KW-094` 修复以及 `eval_suite` 33 项离线评测全绿均已落地；仅留少量增量接线与 Phase 5 按需项，详见第 11 节） |
| **后端核心代码** | [agent.py](../../backend/app/harness/agent.py)、[assembler.py](../../backend/app/harness/assembler.py)、[prompts.py](../../backend/app/harness/prompts.py)、[protocol.py](../../backend/app/harness/protocol.py)、[tools.py](../../backend/app/harness/tools.py)、[plugins.py](../../backend/app/harness/plugins.py)、[hooks.py](../../backend/app/harness/hooks.py)、[mcp_client.py](../../backend/app/harness/mcp_client.py)、[logic_chain.py](../../backend/app/harness/logic_chain.py)、[project_workspace.py](../../backend/app/harness/project_workspace.py)、[code_runner.py](../../backend/app/harness/code_runner.py)、[checkpoints.py](../../backend/app/harness/checkpoints.py)、[seed.py](../../backend/app/harness/seed.py)、[instructions.py](../../backend/app/harness/instructions.py)、[diagnostics.py](../../backend/app/harness/diagnostics.py)、[permissions.py](../../backend/app/harness/permissions.py)、[plan_state.py](../../backend/app/harness/plan_state.py)、[eval_suite.py](../../backend/app/harness/eval_suite.py)、[replay.py](../../backend/app/harness/replay.py)、[main.py](../../backend/app/main.py)、[api/harness.py](../../backend/app/api/harness.py)、[api/chat.py](../../backend/app/api/chat.py)、[api/system.py](../../backend/app/api/system.py)、[api/sync.py](../../backend/app/api/sync.py)、[media/lessons.py](../../backend/app/media/lessons.py) |
| **前端核心代码** | [project_panel.js](../../frontend/js/project_panel.js)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)、[chat_inspector_panel.js](../../frontend/js/chat_inspector_panel.js)、[code_ide.js](../../frontend/js/code_ide.js)、[code_practice_deck.js](../../frontend/js/code_practice_deck.js)、[markdown.js](../../frontend/js/markdown.js)、[chat_view.js](../../frontend/js/chat_view.js) |
| **最后核验日期** | 2026-12-14（对照实码与 `scripts/preflight.py` 全量四层门禁核验：后端 100 个 Python 文件与 305 条路由，数据库 52 张表且迁移版本为 4，前端 47 个 ESM 模块，63 个测试文件共 510 项用例与 `eval_suite` 33 项离线评测全绿，179 份双端静态资源哈希零漂移；工单 07、13、14、15、16、24 与架构深化 C5 及两轮安全审计均已收口） |
| **关联子方案** | [01 今日与对话联动](./01_今日与对话双向联动设计.md)、[04 练习与代码沙箱](./04_练习测评、错题闭环与代码沙箱设计.md)、[06 记忆与上下文工程](./06_记忆系统与上下文工程设计.md)、[08 联网搜索与抓取](./08_联网搜索与网页内容抓取引擎设计.md)、[09 模型与预算控制](./09_模型服务、任务路由与Token预算控制设计.md)、[11 预设习惯与表达规范](./11_AI_Agent预设、分学科习惯与文字表达规范.md)、[19 全站可调参数字典](./19_全站可调参数总字典与场景调优手册.md)、[20 安全隐私与质量门禁](./20_安全隐私纵深、测试评测与工程质量门禁设计.md)、[21 问题全量汇总](./21_项目问题与错误全量汇总.md) |

---

## 1. 目标与验收效果

在多模式 AI 教学与本地工程实战并存的系统中，代理内核必须同时化解四对尖锐冲突：首先，日常问答追求界面轻量、响应极速与高缓存命中率，若把全部工具与本地工程定义常驻塞进系统提示，既烧费用又干扰学习；其次，多步复杂学习或代码排错需要持久化的任务清单与完整报错回溯，但直接硬截断超长工具输出会丢失最关键的尾部异常栈，而把动态进度写进系统前缀则会击穿 KV 缓存；再次，当 AI 具备读写本地项目文件的能力时，普通教学模式、只读精读模式与敏感凭证文件（如 `.env`、私钥与 `.git` 目录）必须受到不可绕过的物理隔离与写前审批保护；最后，随着策略、钩子与扩展不断叠加，整个代理行为必须具备离线确定性评测与字节级可逆回滚兜底。基于上述诉求，本方案设计了以四层正交规则、冷热渐进披露、末尾动态计划锚点、工具溢写保尾、四层安全硬墙与单会话工程隔离为核心的 Agent Harness 工程内核。

围绕上述工程目标，本模块确立以下 6 项可量化验收指标：

1. **规则裁决、只读物理写锁与白名单模板确定性**：全站辅助 AI 调用（含 `media/lessons.py`）均收口至 `assembler.build_scenario_prompt()`（覆盖中、英、日三语分支与 `T1` 至 `T5` 物理槽位隔离）；`permissions.py` 在 `reading`、`feynman`、`quiz`、`exam` 与 `quiz_readonly` 只读教学模式下物理阻断全部 `WRITE_DISK_TOOLS` 及 v6 `memory` 写命令（仅放行 `view`），并在非 `project` 会话下 100% 拦截一切工程目录读写。
2. **静态前缀冻结与 `plan_state` 末尾锚点零偏移**：默认协议 `hybrid_bc` 常驻核心工具不超过 `10` 项（日常运行时总常驻低于 `12` 项），30 项冷工具与全部外部 MCP 工具经 `discover_extra_tools` 按需解锁；[plan_state.py](../../backend/app/harness/plan_state.py) 严格执行少于 3 步轻巧问答完全隐身、满 3 步激活顶部可折叠清单，且 `format_plan_tail_anchor()` 仅挂载于尾部动态上下文 `<plan_state_checkpoint>`，跨多轮进度更新与历史压缩前后 `static_prefix_sha256` 保持逐字节一致并支持跨端同步续跑。
3. **工具并发提速、超长溢写保尾与长思考轨迹留存**：26 项只读白名单工具（含 `read_tool_spill`）在连续调用且策略为 `auto` 时按批通过 `asyncio.gather` 并发执行；全部工具受分级超时护栏保护（默认 `15s`、联网 `18s`、MCP 与沙箱 `20s`、项目检查 `45s`、子会话 `60s`）；输出超过 `2400` Tokens 或 `9600` 字符时经 `diagnostics.spill_if_large()` 自动落盘 `tool_outputs/<spill_id>.txt`，保留头尾预览并支持分段无损回读；完整持久化长达 `32,000` 字思考轨迹与 `thinking_ms` 耗时。
4. **单会话工程隔离、红绿差异三档审批与字节级一键撤回**：工程挂载以 `session.mode == "project"` 为唯一真源存于 `sessions.settings.project_workspace`（彻底移除全局回退），上传项目隔离于 `data_dir/project_uploads/<sid>/<name>`；`edit_project_file` 写盘前展示红绿差异对比卡并支持 `approve_once`、`allow_session`、`reject` 三档审批与写前 TOCTOU SHA-256 复核，自动留存 `run_checkpoints` 首态字节快照（与 `kind='plan_state'` 物理隔离），`POST /api/chat/runs/{run_id}/revert` 在 `200ms` 内无损还原 UTF-8 BOM 与 CRLF 并清理新建文件。
5. **白板多能力协奏、忠实逻辑链、隔离代码卡与配对 AEAD 防爆沙箱**：移除分步白板 4 句截断锁并注入 `<stepboard_synergy>` 与不低于 `20480` 输出余量；独立抽离 [logic_chain.py](../../backend/app/harness/logic_chain.py)（`GET /logic-chain` 严格只读且日常闲聊零幽灵节点）；前端内嵌代码卡改用无 `allow-same-origin` 的 `<iframe sandbox="allow-scripts">` 加 Blob Web Worker；`permissions.py` 不可绕过硬墙拦死 `.env`、`.env.*`、`secrets.*`、私钥、`.git/**`、`.ssh/**`、NTFS 备用数据流 `:$DATA`、符号链接与危险命令；非回环直连默认返 `403`，已配对手机经 `POST /api/sync/envelope`（`action="remote_code_check"`）在防爆隔离沙箱内代跑。
6. **离线确定性评测与四层总门禁快速收敛**：[eval_suite.py](../../backend/app/harness/eval_suite.py) 离线确定性回归覆盖 `33` 项高危与核心契约（另含 2 项真模型共 35 项），在 `1.5s` 内全部通过并纳入 [scripts/preflight.py](../../scripts/preflight.py) 四层门禁；[replay.py](../../backend/app/harness/replay.py) 支持 JSONL 录制回放并输出双协议线缆快照。

---

## 2. 子架构、核心函数与源码讲解

### 2.1 子架构总览与数据流向

Agent Harness 的核心架构思想是把易变上下文、不可绕过的安全红线以及有副作用的执行动作彻底分层隔离。具体而言，系统自上而下由四层协同运作：第一层为四层正交规则与 `T1` 至 `T5` 白名单装配层（[prompts.py](../../backend/app/harness/prompts.py)、[assembler.py](../../backend/app/harness/assembler.py)），按 `L1 > L2 > L3 > L4` 确定性优先级生成静态冻结系统前缀，防止不同教学模式与辅助业务互相串味；第二层为协议与扩展发现池（[protocol.py](../../backend/app/harness/protocol.py)、[plugins.py](../../backend/app/harness/plugins.py)、[mcp_client.py](../../backend/app/harness/mcp_client.py)），以渐进披露将常驻工具压在 `10` 项以内并管理程序性技能老化；第三层为有状态 ReAct 主循环与运行护栏内核（[agent.py](../../backend/app/harness/agent.py)、[plan_state.py](../../backend/app/harness/plan_state.py)、[diagnostics.py](../../backend/app/harness/diagnostics.py)、[permissions.py](../../backend/app/harness/permissions.py)、[checkpoints.py](../../backend/app/harness/checkpoints.py)、[logic_chain.py](../../backend/app/harness/logic_chain.py)），统一调度并发只读、串行写审批、超长输出溢写保尾、步间插话与单轮字节快照；第四层为单会话工程工作区与防爆远控沙箱（[project_workspace.py](../../backend/app/harness/project_workspace.py)、[code_runner.py](../../backend/app/harness/code_runner.py)、[api/sync.py](../../backend/app/api/sync.py)），将高风险磁盘改造与多语言编译执行牢牢关在隔离笼中。

#### 子系统整体架构图

```mermaid
flowchart TB
    subgraph Ortho["四层正交规则与 T1 至 T5 物理白名单"]
        L1["L1 场景模式最高权<br/>chat tutor feynman quiz reading project"]
        L2["L2 分学科习惯<br/>有界槽位与写前代码硬闸"]
        L3["L3 纯语气人设<br/>仅管表达口吻受 L1 约束"]
        L4["L4 客观边界<br/>三语规范与断流 SVG 闭合"]
        WL["T1 至 T5 白名单裁剪<br/>assembler.py 纳管全站任务"]
    end

    subgraph Proto["工具与技能协议及扩展池"]
        CORE["核心常驻工具<br/>hybrid_bc 不超过 10 项"]
        COLD["冷工具延迟发现池<br/>30 项冷工具与插件及 MCP"]
        SKILL["程序性技能库<br/>白板去锁协奏与老化归档"]
    end

    subgraph Loop["有状态 ReAct 主循环与护栏内核"]
        CTX["静态冻结前缀与动态尾部<br/>static_prefix_sha256 零漂移"]
        PLAN["多步计划状态机<br/>plan_state.py 末尾检查点"]
        REACT["流式推理与 32K 思考留存<br/>表达清洗与步间插话"]
        EXEC["工具执行调度器<br/>26 项只读并发 四层权限与溢写保尾"]
        LOGIC["忠实逻辑链深模块<br/>logic_chain.py 严格只读查询"]
        CKP["字节级撤回检查点<br/>run_checkpoints 隔离计划快照"]
    end

    subgraph Proj["单会话工程隔离与防爆远控沙箱"]
        BOUND["单会话项目隔离<br/>sessions.settings 与敏感路径硬墙"]
        DIFF["红绿差异三档审批<br/>TOCTOU 复核与字节级撤回"]
        REMOTE["配对 AEAD 远控沙箱<br/>remote_code_check 与非回环 403"]
    end

    L1 --> L2 --> L3 --> L4 --> WL --> CTX
    CORE <--> COLD
    SKILL --> CORE --> CTX
    CTX --> REACT --> EXEC --> CKP
    PLAN -.->|"仅挂动态尾部零击穿缓存"| REACT
    REACT -.->|"忠实脉络提炼"| LOGIC
    EXEC -.->|"仅 project 会话升热"| BOUND --> DIFF --> CKP
    REACT -.->|"内嵌隔离代码卡"| REMOTE
```

#### 工程项目模式单轮改盘审批、TOCTOU 复核与字节级一键撤回时序图

```mermaid
sequenceDiagram
    participant U as "用户终端"
    participant CV as "对话前端 chat_view.js"
    participant AG as "主循环 agent.py"
    participant PM as "权限引擎 permissions.py"
    participant PW as "工程工作区与检查点"

    U->>CV: 在工程项目会话要求修复源码缺陷
    CV->>AG: 发起流式对话并装载单会话项目上下文
    AG->>AG: 冻结静态前缀并按需追加 plan_state 尾锚点
    AG->>PM: 调用 evaluate_permission 校验 edit_project_file
    PM-->>AG: 通过硬墙与单会话隔离返回 ask 策略
    AG->>PW: 调用 preview_project_edit 生成红绿 Diff 与改前哈希
    Note over PW: 此时硬盘目标文件保持零改动
    AG-->>CV: 推送 permission SSE 事件并挂起 Future 等待审批
    CV-->>U: 渲染红绿差异对比卡、修改理由与三档审批按钮
    U->>CV: 点击批准本次或本场免重复确认
    CV->>AG: 提交 POST /api/chat/runs/{run_id}/approve 唤醒 Future
    AG->>PW: 写前复核 TOCTOU SHA-256 并登记字节级首态快照
    PW-->>AG: 写入磁盘并返回修改结果
    AG-->>CV: 推送 tool_result 与 run_checkpoints 事件
    CV-->>U: 回答底部展示一键撤回胶囊按钮
    U->>CV: 点击一键撤回本轮修改
    CV->>PW: 调用 POST /api/chat/runs/{run_id}/revert
    PW-->>CV: 逆序无损还原 BOM 与 CRLF 或删除新建文件
```

从架构与时序两图可以看出，所有高风险状态变迁都被卡在了明确的代码接缝上：计划状态机永不侵入静态前缀，工具大输出永不截丢尾部堆栈，敏感凭证路径永不受会话临时授权豁免，本地源码写盘前永远先经过红绿差异预览与并发哈希复核并自动留存字节级撤回点。

---

### 2.2 核心业务流程图

下文给出工具分批调度、四层权限裁决与计划状态机生命周期三张核心业务流程图。

#### 流程图 1：ReAct 主循环工具并发分批、循环刹车与超长溢写保尾

```mermaid
flowchart TD
    T0(["模型本轮产出 tool_calls 列表"]) --> T1["逐条计算参数签名并累加 dup_cnt<br/>即时评估有效权限策略"]
    T1 --> T2{"属于 26 项只读工具<br/>且策略为 auto 且重复少于 3 次"}
    T2 -->|"连续至少两项满足"| PAR["先逐条执行 before_tool 钩子<br/>通过项经 asyncio.gather 并发执行"]
    T2 -->|"单项或写操作或 ask 审批"| SER["严格串行执行并重新评估策略"]

    SER --> S_DUP{"同参重复满 3 次"}
    S_DUP -->|"是"| S_LOOP["拦截执行并推送 loop_detected"]
    S_DUP -->|"否"| S_POL{"策略判定"}
    S_POL -->|"deny"| S_DENY["直接返回拒绝原因"]
    S_POL -->|"ask"| S_ASK["工程编辑先生成红绿 Diff<br/>挂起 300 秒 Future 等待三档审批"]
    S_POL -->|"auto"| S_EXEC["过 before_tool 钩子并执行工具"]
    S_ASK -->|"approve_once 或 allow_session"| S_EXEC
    S_ASK -->|"reject 或超时"| S_REJ["跳过写盘保持硬盘零改动"]

    PAR --> FIN["经 _finalize_tool_output 统一收口<br/>超 2400 Token 自动溢写 spill_id 保尾"]
    S_EXEC --> FIN
    FIN --> POST["写入工具消息、触发 after_tool 钩子<br/>按需热更新 plan_state 尾锚点"]
    POST --> STEER{"步间检查 steer_queue 存在插话"}
    STEER -->|"是"| INJ["注入最新要求进入下一步推理"]
    STEER -->|"否"| NEXT(["进入下一轮流式生成"])
```

这套调度器兼顾了检索效率与写盘安全：多个只读搜索和文件读取并行完成大幅压缩等待耗时，而任何写盘、审批与循环检测都严格退回串行队列，并在执行前再次重算策略，从而让用户刚点的 `allow_session` 立刻对同批后续合法编辑生效，同时丝毫不放松敏感路径硬墙校验。

#### 流程图 2：四层细粒度权限引擎 `evaluate_permission()` 裁决漏斗

```mermaid
flowchart TD
    P0(["进入 evaluate_permission"]) --> P1["第一层 不可绕过安全硬墙<br/>检查敏感路径、ADS、穿越与高危命令"]
    P1 --> P1C{"命中硬墙"}
    P1C -->|"是"| D1(["强制返回 deny safety_guard"])
    P1C -->|"否"| P2{"属于工程项目工具"}

    P2 -->|"是"| P2A["校验单会话 mode 工程隔离与绑定目录<br/>检查只看只教限制与符号链接边界"]
    P2A --> P2C{"越界或未绑定或只读模式"}
    P2C -->|"是"| D2(["强制返回 deny 隔离拦截"])
    P2C -->|"否"| P3
    P2 -->|"否"| P3

    P3{"处于只读教学模式<br/>且属于写盘工具或 memory 写命令"}
    P3 -->|"是"| D3(["强制返回 deny 只读物理写锁"])
    P3 -->|"否"| P4{"基础策略或用户规则命中 deny"}
    P4 -->|"是"| D4(["返回 deny 显式禁止"])
    P4 -->|"否"| P5{"命中当前会话 allow_session 授权"}
    P5 -->|"是"| A1(["返回 auto 会话放行"])
    P5 -->|"否"| P6{"属于工程文件编辑工具"}
    P6 -->|"是"| K1(["强制返回 ask 红绿差异审批"])
    P6 -->|"否"| P7["依次匹配参数级 ask 规则、allow 规则<br/>否则回退基础默认策略"]
```

这一漏斗最关键的工程保证在于层序不可倒置：无论用户配置了多宽松的全局 `allow` 规则还是点击了 `allow_session`，第一层敏感路径与高危命令硬墙、单会话工程物理隔离以及只读教学模式写盘锁都在授权判断之前执行，因此绝不存在任何授权提权后门。

#### 流程图 3：`plan_state` 隐身阈值、末尾锚点挂载与跨端续跑闭环

```mermaid
flowchart LR
    PS0(["新轮次进入 agent.run_turn"]) --> PS1["读取会话已有计划<br/>含 summary 同步标记与检查点兜底"]
    PS1 --> PS2{"当前已有活跃计划"}
    PS2 -->|"否"| PS3["调用 detect_multi_step_task 检测提问"]
    PS3 --> PS4{"识别出至少 3 个步骤"}
    PS4 -->|"少于 3 步"| PS_HIDE(["保持 active 为假 零注入零事件"])
    PS4 -->|"满 3 步"| PS5["持久化至 meta、summary 便携标记<br/>与 run_checkpoints 并推 plan_state SSE"]
    PS2 -->|"是"| PS6
    PS5 --> PS6["调用 format_plan_tail_anchor<br/>仅追加至 dynamic 尾部上下文"]
    PS6 --> PS7["static_prefix_sha256 保持零偏移<br/>压缩与跨端同步无损还原进度"]
```

通过设立 `MIN_ACTIVE_PLAN_STEPS = 3` 隐身门槛与尾部动态检查点挂载，日常 1 至 2 步轻巧问答既不会被多余进度条打扰也不消耗额外 Token，而 3 步以上复杂学习或项目改造则能在长对话压缩与电脑手机跨端接续后稳稳记住当前焦点。

---

### 2.3 实现本模块编写的核心函数

本模块后端与前端共构建了 20 个核心函数，其文件定位与职责契约如下两表所示。

#### 后端核心函数清单

| 所在文件 | 函数名 | 功能说明 | 输入与输出 |
|---|---|---|---|
| [permissions.py](../../backend/app/harness/permissions.py#L143) | `check_sensitive_path_detail()` | 规范化并逐段扫描路径，无条件拦截空字节、NTFS 备用数据流 `:`、`.git`、`.ssh`、`.env` 与 `.env.*` 及全部私钥证书文件名模式 | 输入原始路径字符串；命中返回 `(error_code, params)`，安全返回 `None` |
| [permissions.py](../../backend/app/harness/permissions.py#L319) | `check_immutable_safety()` | 第一层不可绕过安全硬墙：组合敏感路径检查、工程路径越界与绝对路径阻断以及高危破坏与敏感路径命令行正则检测 | 输入工具名与参数字典；命中返回中文拦截文案，安全返回 `None` |
| [permissions.py](../../backend/app/harness/permissions.py#L443) | `evaluate_permission()` | 四层权限评估总入口：依次执行硬墙、单会话工程隔离与边界校验、只读教学模式写盘锁、显式拒绝、会话授权与参数级规则匹配 | 输入工具名、参数、模式、会话 ID 与基础策略；输出 `(policy, reason, matched_source)` |
| [plan_state.py](../../backend/app/harness/plan_state.py#L95) | `format_plan_tail_anchor()` | 将 3 步及以上活跃计划渲染为紧凑 `<plan_state_checkpoint>` 尾部检查点文本；隐身态返回空串保证零开销 | 输入计划状态字典；输出尾部锚点字符串或 `""` |
| [plan_state.py](../../backend/app/harness/plan_state.py#L227) | `embed_plan_in_summary()` 与 `extract_plan_from_summary()` | 将活跃计划编码为长度受控（上限 `1000` 字）的 `<!--kw_plan:...-->` 便携标记随 `sessions.summary` 跨端同步并无损解码 | 输入摘要文本与计划状态；输出嵌标摘要或解码后的计划字典 |
| [plan_state.py](../../backend/app/harness/plan_state.py#L306) | `set_plan()`、`update_step()` 与 `detect_multi_step_task()` | 严格执行少于 3 步隐身规则、完成步自动推进下一焦点、同步写入 `meta` 与独立 `plan_state` 检查点并确定性识别复杂任务 | 输入会话 ID 与步骤列表；输出规范化计划字典 |
| [diagnostics.py](../../backend/app/harness/diagnostics.py#L44) | `spill_if_large()` 与 `read_spill_output()` | 工具输出超限时全文落盘 `tool_outputs/<spill_id>.txt`（滚动留 200 份）并返回头 66% 加尾 28% 预览；按 `spill_id` 校验正则后分段无损回读 | 输入长输出或 `spill_id` 与偏移；输出 `(preview, spill_id)` 或分片字典 |
| [diagnostics.py](../../backend/app/harness/diagnostics.py#L187) | `diagnose_code()` | 零外部依赖的毫秒级写后语法诊断（Python AST、JSON、XML 与 SVG、跳过字符串注释的 C 族与 JS 括号配对） | 输入路径与源码；输出含 `ok`、`issues` 与最多 3 条行列摘要的字典 |
| [tools.py](../../backend/app/harness/tools.py#L803) | `_finalize_tool_output()` 与 `read_tool_spill_chunk()` | 统一收口全部工具返回触发自动溢写保尾，并向 `read_tool_spill` 工具与 HTTP 接口提供受正则校验的分片读取 | 输入工具名、原始输出与 `ToolContext`；输出受控预览或分片字典 |
| [agent.py](../../backend/app/harness/agent.py#L1948) | `run_turn()` 计划锚点与工具分批循环 | 负责单轮静态前缀冻结、末尾 `plan_state` 注入、26 项只读并发与串行红绿差异审批挂起、步间插话与 32K 思考持久化 | 输入会话 ID 与用户提问；异步产出全套 SSE 事件流 |
| [checkpoints.py](../../backend/app/harness/checkpoints.py#L23) | `record_*_before()` 与 `revert_run()` | 写盘前按首态去重保存二进制字节快照（保留 BOM 与 CRLF，与 `kind='plan_state'` 隔离），逆序无损还原并清理新建文件 | 输入运行 ID 与文件路径；输出 `{ok, restored, deleted}` 还原报告 |
| [project_workspace.py](../../backend/app/harness/project_workspace.py#L131) | `get_session_project_guard()` 与 `preview_project_edit()` | 校核 `session.mode == "project"` 单会话真源边界，写前生成红绿 Unified Diff 与改前 SHA-256 供审批卡与 TOCTOU 复核 | 输入会话 ID 与目标改动参数；输出守卫字典或差异预览载荷 |
| [logic_chain.py](../../backend/app/harness/logic_chain.py#L1) | 忠实逻辑链构建入口 | 从 `api/chat.py` 独立抽离的对话逻辑链深模块，确保 `GET /logic-chain` 严格 `persist=False` 零写副作用并杜绝 2 字幽灵概念节点 | 输入会话与消息流；输出只读逻辑链节点与边集合 |

#### 前端核心函数清单

| 所在文件 | 函数名 | 功能说明 | 输入与输出 |
|---|---|---|---|
| [project_panel.js](../../frontend/js/project_panel.js#L41) | `isSensitiveRelPath()` | 前端导入文件夹与本地离线文件树浏览时的第一道敏感路径预过滤，与后端 `.env`、私钥、`.git`、`.ssh` 硬墙口径完全同步 | 输入相对路径字符串；输出是否敏感的布尔值 |
| [project_panel.js](../../frontend/js/project_panel.js#L164) | `openProjectWorkspaceModal()` | 渲染单会话隔离的工程项目工作区弹窗，支持原生选目录、导入源码、切换协作教学模式与写盘审批档位、文件树勾选与带行号预览 | 接收 `sessionId` 与回调集合；调用 `/api/harness/project*` 或离线本地暂存 |
| [chat_view.js](../../frontend/js/chat_view.js#L4820) | `permission` 红绿差异审批卡渲染与提交 | 解析后端 SSE `permission` 载荷，绘制带旧新行号与红绿着色的 Diff 预览、修改理由及三档决策按钮并提交 `/approve` | 消费 SSE `permission` 事件；POST `/api/chat/runs/{runId}/approve` |
| [chat_view.js](../../frontend/js/chat_view.js#L6116) | `[data-revert-run]` 一键字节撤回绑定 | 响应消息底部一键撤回胶囊按钮点击，防双击调用 `/revert` 还原磁盘并同步更新前端检查点状态与重绘 | 响应按钮点击；POST `/api/chat/runs/{runId}/revert` 并弹窗反馈 |
| [code_ide.js](../../frontend/js/code_ide.js#L1) | `runSandboxedJsInIframe()` | 使用不含 `allow-same-origin` 的 `<iframe sandbox="allow-scripts">` 加 Blob Web Worker 隔离执行轻量 JS，彻底替代同源 `new Function` | 输入用户代码与测试用例；通过 `postMessage` 返回沙箱输出与超时控制 |
| [studio_harness_panel.js](../../frontend/js/studio_harness_panel.js#L171) | 扩展工坊三层面板与协议设置 | 展示三层扩展工坊（Layer 2 对接 `POST /api/harness/plugins/validate` 诚实标明规则静态校验）、协议切换与 MCP 脱敏探测 | 对接 `/api/harness/*` 与 `/api/system/mcp-servers`；渲染扩展管理界面 |

---

### 2.4 关键源码的分步逻辑推演（读完即可照写实现）

下文按四层安全权限与硬墙、计划末尾锚点与工具溢写保尾、ReAct 主循环分批审批调度以及前端敏感预过滤与红绿差异撤回四条主线，逐段推演原样源码。

---

#### 后端源码推演 1：不可绕过敏感路径硬墙与四层细粒度权限裁决

对应源码：[backend/app/harness/permissions.py](../../backend/app/harness/permissions.py#L143-L180) 中的 `check_sensitive_path_detail()` 与 [backend/app/harness/permissions.py](../../backend/app/harness/permissions.py#L443-L526) 中的 `evaluate_permission()`。

**输入与输出契约**：`check_sensitive_path_detail(raw_path)` 对任意待检测路径返回 `(error_code, params)` 或 `None`；`evaluate_permission()` 按不可绕过的四层优先级输出最终策略三元组 `(policy, reason, matched_source)`，其中 `policy` 严格属于 `auto`、`ask` 或 `deny`。

**第 1 步：在 `check_sensitive_path_detail()` 中防范空字节、斜杠混写、Windows 末尾点变形与 NTFS 备用数据流**。恶意路径常常借助 `src\..\.ENV.` 或 `.env::$DATA` 绕过朴素字符串匹配。为此，函数先拦截空字节 `\x00`，再把反斜杠统一转成 `/` 并同时检查原始形态与 `posixpath.normpath()` 归一化形态（两者都要检，避免规约后漏掉中间隐藏段）。逐段扫描时，先识别非首段 Windows 盘符的冒号（`if ":" in seg_low and not is_drive_prefix:`），只要命中即按流前缀精确归类为 `.git`、`.ssh`、`.env` 或通用 NTFS 备用数据流 `ERR_PROJECT_SENSITIVE_ADS`；随后剥离 Windows 文件系统会静默忽略的末尾点与空格（`seg_low.rstrip(". ")`），再与 `.git`、`.ssh`、`.env` 及全部私钥证书通配模式 `_SENSITIVE_PATH_PATTERNS` 逐项比对。

```python
def check_sensitive_path_detail(raw_path: str | Any) -> tuple[str, dict[str, Any]] | None:
    """Return structured `(error_code, params)` when a path touches sensitive files/dirs."""
    import posixpath

    s = str(raw_path or "").strip()
    if not s:
        return None
    if "\x00" in s:
        return "ERR_PROJECT_PATH_NULL_BYTE", {}
    slashed = s.replace("\\", "/")
    candidates = [slashed, posixpath.normpath(slashed)]
    for cand in candidates:
        parts = [seg for seg in cand.split("/") if seg and seg != "."]
        for idx, seg in enumerate(parts):
            seg_low = seg.strip().lower()
            is_drive_prefix = idx == 0 and bool(re.match(r"^[a-z]:$", seg_low))
            if ":" in seg_low and not is_drive_prefix:
                seg_ads_base = seg_low.split(":", 1)[0].rstrip(". ")
                if seg_ads_base == ".git":
                    return "ERR_PROJECT_SENSITIVE_GIT", {}
                if seg_ads_base == ".ssh":
                    return "ERR_PROJECT_SENSITIVE_SSH", {}
                if seg_ads_base == ".env" or seg_ads_base.startswith(".env."):
                    return "ERR_PROJECT_SENSITIVE_ENV", {"path": seg}
                return "ERR_PROJECT_SENSITIVE_ADS", {"path": seg}
            seg_clean = seg_low.rstrip(". ")
            if not seg_clean:
                continue
            if seg_clean == ".git" or seg_low == ".git":
                return "ERR_PROJECT_SENSITIVE_GIT", {}
            if seg_clean == ".ssh" or seg_low == ".ssh":
                return "ERR_PROJECT_SENSITIVE_SSH", {}
            if seg_clean == ".env" or seg_clean.startswith(".env."):
                return "ERR_PROJECT_SENSITIVE_ENV", {"path": seg}
            for pat in _SENSITIVE_PATH_PATTERNS:
                if fnmatch.fnmatchcase(seg_clean, pat) or fnmatch.fnmatchcase(seg_low, pat):
                    return "ERR_PROJECT_SENSITIVE_SECRET", {"path": seg}
    return None
```

**第 2 步：在 `evaluate_permission()` 中落实前三道不可绕过物理隔离层（Layer 1、1.25 与 1.5）**。函数入口先把全部调用送进 `_check_immutable_safety()`，命中即返回 `("deny", safety_err, "safety_guard")`。紧接着若是工程项目工具（`if is_project_tool(tool_name):`），立即校验单会话工程模式守卫 `get_session_project_guard()`：非 `project` 会话或未绑定目录直接拒绝；处于只看只教 `explain_only` 且调用写工具直接拒绝；存在绑定根目录时，再逐一调用 `check_project_path_boundary()` 在真实文件系统层解析符号链接与 NTFS Junction，堵死借助目录软链穿透至 `.git` 或项目外目录的漏洞。随后的 Layer 1.5 在只读教学模式（精读、费曼、出题、考测）下物理封杀一切写盘工具与 v6 `memory` 写命令。

```python
def evaluate_permission(
    tool_name: str,
    args: dict[str, Any] | None = None,
    *,
    mode: str | None = None,
    session_id: str | None = None,
    base_policy: str = "auto",
    base_deny_reason: str | None = None,
) -> tuple[str, str | None, str]:
    """分层评估最终权限策略，返回 `(policy, reason, matched_source)`，policy ∈ {auto, ask, deny}。"""
    # Layer 1: 不可绕过的硬安全护栏
    safety_err = _check_immutable_safety(tool_name, args)
    if safety_err:
        return "deny", safety_err, "safety_guard"

    # Layer 1.25: 单会话工程项目模式物理隔离（不可被全局规则或会话授权绕过）
    norm_mode = str(mode or "").strip().lower()
    proj_guard: dict[str, Any] | None = None
    if is_project_tool(tool_name):
        from . import project_workspace
        proj_guard = project_workspace.get_session_project_guard(session_id, mode=norm_mode or None)
        if not proj_guard.get("allowed"):
            return (
                "deny",
                str(proj_guard.get("reason") or "当前会话未开启工程项目模式或未绑定有效本地目录，已拒绝访问工程工具。"),
                str(proj_guard.get("source") or "project_mode_isolation"),
            )
        if is_project_write_tool(tool_name) and proj_guard.get("teach_mode") == "explain_only":
            return (
                "deny",
                "当前工程项目会话处于「只看只教」只读模式，禁止直接修改本地项目文件或执行命令。",
                "project_explain_only",
            )
        # 结合真实绑定根目录进行符号链接与越界硬墙校验（不可被 allow_session 绕过）
        bound_root = (proj_guard.get("project") or {}).get("root_path")
        if bound_root:
            for cand in _extract_all_path_candidates(tool_name, args):
                bound_err = project_workspace.check_project_path_boundary(bound_root, cand)
                if bound_err:
                    return "deny", bound_err, "safety_guard"

    # Layer 1.5: 只读教学场景（精读/费曼/出题/考测）物理阻断一切写盘工具，不可被会话授权或 allow 规则绕过
    if is_read_only_teaching_mode(norm_mode) and is_write_disk_tool(tool_name, args):
        lbl = _MODE_CN_LABELS.get(norm_mode, norm_mode)
        reason = (
            base_deny_reason
            or f"当前处于「{lbl}」只读教学场景，已物理阻断写盘工具 `{tool_name}`；如需写入笔记或修改文件请切换至「自由对话」模式。"
        )
        return "deny", reason, f"readonly_mode_block:{norm_mode}"
```

**第 3 步：依次裁决显式拒绝、严格单会话授权、工程默认审批墙与参数级规则**。闯过前三道物理硬墙后，Layer 2 先检查基础策略与用户持久化的 `deny` 规则（拒绝永远优先于允许）。Layer 3 仅在当前 `session_id` 范围内匹配 `_SESSION_GRANTS`（传入 `reject_chained_wildcard=True` 防止通配符授权被 `;`、`&&`、`|`、`$()` 等 Shell 链式注入利用）以及本工程会话的 `approval_tier == "allow_session"`。紧接着一道极易被忽略但至关重要的守卫：`if is_project_edit_tool(tool_name): return "ask", None, "project_edit_confirm"` 被特意放在 Layer 4 之前，确保即便用户配了全局 `edit_project_file(*)` 放行规则，每个新工程会话首次改盘也必须先经过红绿差异确认。最后在 Layer 4 中，`ask` 规则优先于 `allow` 规则，均未命中则回退工具基础策略。

```python
    # Layer 2: 显式 Deny（工具/模式级 deny + 参数级 deny）
    if base_policy == "deny":
        return "deny", base_deny_reason or "该工具已被策略禁止。", "base_deny"
    rules = list_rules()
    for r in rules:
        if r["action"] == "deny" and _pattern_matches(r["pattern"], tool_name, args):
            reason = r.get("note") or f"命中用户禁止规则 `{r['pattern']}`。"
            return "deny", reason, f"rule_deny:{r['pattern']}"

    # Layer 3: 会话级临时授权（allow_session，严格限定于当前 session_id）
    if session_id:
        for pat in _SESSION_GRANTS.get(session_id) or ():
            if _pattern_matches(pat, tool_name, args, reject_chained_wildcard=True):
                return "auto", None, f"session_grant:{pat}"
        if (
            proj_guard is not None
            and is_project_edit_tool(tool_name)
            and proj_guard.get("approval_tier") == "allow_session"
        ):
            return "auto", None, "session_approval_tier:allow_session"

    # 工程项目写文件工具默认必须经当前会话红绿差异审批（绝不因全局 allow 规则静默绕过）
    if is_project_edit_tool(tool_name):
        return "ask", None, "project_edit_confirm"

    # Layer 4: 细粒度参数规则（ask 优先于 allow 以偏安全，或按显式配置生效）
    for r in rules:
        if r["action"] == "ask" and _pattern_matches(r["pattern"], tool_name, args):
            return "ask", r.get("note") or None, f"rule_ask:{r['pattern']}"
    for r in rules:
        if r["action"] == "allow" and _pattern_matches(r["pattern"], tool_name, args, reject_chained_wildcard=True):
            return "auto", None, f"rule_allow:{r['pattern']}"

    return base_policy, base_deny_reason, "base"
```

---

#### 后端源码推演 2：`plan_state` 末尾检查点锚点与超长工具输出溢写保尾

对应源码：[backend/app/harness/plan_state.py](../../backend/app/harness/plan_state.py#L95-L121) 中的 `format_plan_tail_anchor()`，以及 [backend/app/harness/diagnostics.py](../../backend/app/harness/diagnostics.py#L44-L101) 中的 `spill_if_large()` 与 `read_spill_output()`。

**输入与输出契约**：`format_plan_tail_anchor(plan)` 在计划活跃时输出紧凑 `<plan_state_checkpoint>` 尾部文本，隐身态返回 `""`；`spill_if_large()` 对超限输出落盘并返回头尾摘要及 `spill_id`；`read_spill_output()` 校验 ID 后安全返回任意偏移分片。

**第 1 步：生成仅挂载于动态尾部的 `<plan_state_checkpoint>` 锚点，保住静态前缀零漂移**。函数首行调用 `is_plan_active(plan)` 严格把关少于 `3` 步直接返回空串，确保简单问答零额外 Token。确认活跃后，函数分别归纳已完成、进行中与待办或失败三组步骤标题，并用固定 ASCII 状态图标拼出最多 `MAX_PLAN_STEPS`（12）行的编号步骤清单，尾行显式叮嘱模型承接当前焦点而不要重复已完成步骤；整个块只由 `agent.py` 挂入 `dynamic` 末尾，绝不触碰静态前缀 `req.system`。

```python
def format_plan_tail_anchor(plan: dict[str, Any] | None) -> str:
    """生成严格挂载于会话流末尾动态检查点的 `<plan_state_checkpoint>` 锚点；隐身态返回空串。"""
    if not is_plan_active(plan):
        return ""
    steps = [s for s in (plan.get("steps") or []) if isinstance(s, dict) and str(s.get("title") or "").strip()]
    focus = str(plan.get("focus") or "").strip() or _infer_focus(steps)
    done_titles = [s["title"] for s in steps if s.get("status") == "done"]
    cur_titles = [s["title"] for s in steps if s.get("status") == "in_progress"]
    pending_titles = [s["title"] for s in steps if s.get("status") in ("pending", "failed")]
    icons = {"done": "[✓]", "in_progress": "[→]", "pending": "[ ]", "skipped": "[-]", "failed": "[!]"}
    step_lines = [
        f"{idx}. {icons.get(s.get('status', 'pending'), '[ ]')} {s['title']}"
        + (f"（{s['note']}）" if str(s.get("note") or "").strip() else "")
        for idx, s in enumerate(steps[:MAX_PLAN_STEPS], 1)
    ]
    lines = [
        "<plan_state_checkpoint>",
        f"当前焦点：{focus}" if focus else "当前焦点：按步骤清单推进",
        f"已完成（{len(done_titles)}/{len(steps)}）：{'、'.join(done_titles) if done_titles else '尚无'}",
        f"进行中：{'、'.join(cur_titles) if cur_titles else '待开始下一步'}",
        f"待办：{'、'.join(pending_titles) if pending_titles else '全部完成'}",
        "步骤清单：",
        *step_lines,
        "提示：请严格承接当前焦点与未完成步骤继续推进，切勿退回已完成的步骤。",
        "</plan_state_checkpoint>",
    ]
    return "\n".join(lines)
```

**第 2 步：在 `spill_if_large()` 中落盘全文、滚动清理旧文件并按 66% 头与 28% 尾保住关键异常栈**。过去简单从头部截断会在跑完大型编译或测试日志时丢掉最末尾的报错总结。现在函数在 `count_tokens(text) > max_tokens` 时，先对 `tool_name` 与 `run_id` 做字符清洗拼出安全的 `spill_id`，将完整原文 UTF-8 落盘至 `KW_DATA/tool_outputs/<spill_id>.txt` 并调用 `_prune_old_spills(d)` 维持磁盘文件数不超过 `200` 份；随后按 Token 与字符比例换算目标保留长度 `target_chars`，划出头部 66%（至少 `320` 字）与尾部 28%（至少 `180` 字），中间插入携带 `spill_id` 与建议偏移量的提示标记，让模型既一眼看到尾部报错摘要，又能按需精读中段。

```python
def spill_if_large(
    output: str,
    *,
    run_id: str | None = None,
    tool_name: str = "tool",
    max_tokens: int = SPILL_TOKEN_THRESHOLD,
) -> tuple[str, str | None]:
    """若工具输出超过预算，落盘完整原文并返回「头 62% + 尾 26% + spill_id 提示」；否则原样返回。"""
    text = str(output or "")
    if not text or count_tokens(text) <= max_tokens:
        return text, None

    d = _spill_dir()
    safe_tool = re.sub(r"[^a-zA-Z0-9_-]+", "_", tool_name or "tool")[:20] or "tool"
    prefix = (re.sub(r"[^a-zA-Z0-9_-]+", "", str(run_id or ""))[:10] or "run")
    spill_id = f"{prefix}_{safe_tool}_{db.new_id()[:8]}"
    fp = (d / f"{spill_id}.txt").resolve()
    fp.write_text(text, encoding="utf-8")
    _prune_old_spills(d)

    # 按字符近似换算头尾窗口（尽量保留头部结构与尾部报错栈/测试汇总）
    total_chars = len(text)
    ratio = max_tokens / max(1, count_tokens(text))
    target_chars = max(600, int(total_chars * ratio * 0.88))
    head_n = max(320, int(target_chars * 0.66))
    tail_n = max(180, int(target_chars * 0.28))
    if head_n + tail_n >= total_chars:
        return text, None
    omitted = total_chars - head_n - tail_n
    marker = (
        f"\n\n...[工具 `{tool_name}` 输出过长，中间已省略 {omitted} 字；"
        f"完整原文（共 {total_chars} 字）已安全落盘 spill_id={spill_id}，"
        f"需要中间细节请调用 read_tool_output(spill_id=\"{spill_id}\", offset={head_n}, limit=3200)]...\n\n"
    )
    return text[:head_n] + marker + text[-tail_n:], spill_id
```

**第 3 步：在 `read_spill_output()` 中用正则加 `is_relative_to()` 双重堵死目录穿越**。回读接口先用 `_SPILL_ID_RE`（`^[a-zA-Z0-9_-]{4,64}$`）拦掉任何斜杠、点号与空格，再用 `fp.resolve()` 核对 `fp.is_relative_to(d)` 与 `fp.is_file()`；切片窗口被钳制在 `200` 至 `6000` 字之间，返回精确起止位置与剩余字数 `remaining` 支撑客户端循环无损拼回全文。

```python
def read_spill_output(spill_id: str, offset: int = 0, limit: int = 3200) -> dict[str, Any] | None:
    sid = str(spill_id or "").strip()
    if not _SPILL_ID_RE.match(sid):
        return None
    d = _spill_dir()
    fp = (d / f"{sid}.txt").resolve()
    if not fp.is_relative_to(d) or not fp.is_file():
        return None
    full = fp.read_text(encoding="utf-8", errors="replace")
    total = len(full)
    start = max(0, int(offset or 0))
    span = min(6000, max(200, int(limit or 3200)))
    end = min(total, start + span)
    return {
        "spill_id": sid,
        "total": total,
        "start": start,
        "end": end,
        "chunk": full[start:end],
        "remaining": max(0, total - end),
    }
```

---

#### 后端源码推演 3：ReAct 主循环工具并发分批、红绿差异审批挂起与热更新计划锚点

对应源码：[backend/app/harness/agent.py](../../backend/app/harness/agent.py#L2210-L2277)、[backend/app/harness/agent.py](../../backend/app/harness/agent.py#L2330-L2385) 与 [backend/app/harness/agent.py](../../backend/app/harness/agent.py#L2440-L2446)。

**输入与输出契约**：在单步推理产出 `calls` 之后，将连续只读免审批工具并批并发，将写盘与 `ask` 审批工具串行挂起等待前端决策，并在执行后动态同步 `plan_state` 尾锚点。

**第 1 步：统计同参重复次数、识别可并发只读批并经 `asyncio.gather` 保序执行**。循环先对每条 `call` 按排序 JSON 拼出签名 `sig_key` 计数 `dup_cnt`，只有同时满足属于 26 项 `READ_ONLY_TOOLS`、策略为 `auto` 且重复次数小于 `3` 的调用才标记 `can_parallel = True`。主循环扫描连续的 `can_parallel` 区间，当批长至少为 `2` 时，先逐个推送 `tool_call(parallel=True)` 并串行跑完 `before_tool` 钩子（保留钩子否决权），再对未否决项用 `asyncio.gather(..., return_exceptions=True)` 并发执行并按原序收割结果与耗时；若某条恰好是第 `2` 次重复调用（`bi["dup_cnt"] == 2`），则在末尾追加温和提示引导模型推进而不要陷入死循环。

```python
            # 将连续的只读 auto 工具归为并发批，写操作 / ask 审批 / 循环拦截保持严格串行
            planned: list[dict[str, Any]] = []
            for call in calls:
                sig_key = f"{call.name}:{json.dumps(call.arguments or {}, sort_keys=True, ensure_ascii=False)}"
                tool_call_counts[sig_key] = tool_call_counts.get(sig_key, 0) + 1
                dup_cnt = tool_call_counts[sig_key]
                if call.name in memory_tool_names:
                    policy, deny_reason = tools.get_effective_policy(call.name, mode=mode, args=call.arguments, session_id=session_id)
                    if policy != "deny":
                        policy, deny_reason = "auto", None
                else:
                    policy, deny_reason = tools.get_effective_policy(call.name, mode=mode, args=call.arguments, session_id=session_id)
                can_parallel = (
                    tools.is_read_only(call.name)
                    and policy == "auto"
                    and dup_cnt < 3
                )
                planned.append({
                    "call": call,
                    "dup_cnt": dup_cnt,
                    "policy": policy,
                    "deny_reason": deny_reason,
                    "can_parallel": can_parallel,
                })

            idx_p = 0
            while idx_p < len(planned):
                item = planned[idx_p]
                # 收集连续可并发只读批（长度 >= 2 走 asyncio.gather）
                if item["can_parallel"]:
                    j = idx_p
                    while j < len(planned) and planned[j]["can_parallel"]:
                        j += 1
                    batch = planned[idx_p:j]
                    idx_p = j
                    if len(batch) >= 2:
                        ready: list[dict[str, Any]] = []
                        for bi in batch:
                            call = bi["call"]
                            yield {"type": "tool_call", "id": call.id, "name": call.name, "args": call.arguments, "policy": "auto", "parallel": True}
                            bctx = hooks.HookContext("before_tool", session, run_id, tool={"name": call.name, "args": call.arguments})
                            for ev in await hooks.run("before_tool", bctx):
                                yield ev
                            if bctx.veto:
                                bi["result"] = f"工具调用被钩子拦截：{bctx.veto}"
                            else:
                                ready.append(bi)

                        async def _run_one_ro(bi_item: dict[str, Any]) -> tuple[str, int]:
                            c_obj = bi_item["call"]
                            t_s = time.perf_counter()
                            res_s = await tools.execute(c_obj.name, c_obj.arguments, tctx)
                            return res_s, int((time.perf_counter() - t_s) * 1000)

                        if ready:
                            raw_batch_res = await asyncio.gather(*(_run_one_ro(bi) for bi in ready), return_exceptions=True)
                            for bi, b_out in zip(ready, raw_batch_res):
                                if isinstance(b_out, Exception):
                                    bi["result"] = f"工具并发执行异常：{b_out}"
                                    bi["latency_ms"] = 0
                                else:
                                    bi["result"], bi["latency_ms"] = b_out
                                if bi["dup_cnt"] == 2:
                                    bi["result"] = (
                                        f"{bi['result']}\n\n[提示：你已用相同参数调用过一次 `{bi['call'].name}`，"
                                        "若信息已足够请直接结合现有结果推进讲解，避免重复调用。]"
                                    )
```

**第 2 步：串行 `ask` 分支先生成红绿差异预览、挂起 300 秒 Future，并根据三档决策更新会话授权与计划锚点**。进入 `elif policy == "ask":` 时，如果属于工程文件编辑工具，先在内存里调用 `preview_project_edit()` 算出红绿行差异与 `before_sha256`（硬盘此时零写入，若遇越权或定位失败直接回传错误而不弹空确认卡）；随后创建异步 `Future` 登记进 `st.approvals[call.id]` 并下发含 `decisions: ["approve_once", "allow_session", "reject"]` 与 `preview` 的 `permission` SSE 事件。等待上限 `300s`，超时自动按 `reject` 收尾并在 `finally` 清理挂起句柄；若用户选择 `allow_session`，同步写入单会话授权 `_perms.grant_session()` 与工程审批档位 `set_session_approval_tier()` 并推送事件刷新徽章。批准后写盘前还会将 `before_sha256` 传入 `tctx.extra["expected_project_edit"]` 供 TOCTOU 复核；若工具是 `update_plan_state`，则立即重算 `plan_tail_anchor` 刷新 `dynamic` 尾部并向前端推送最新 `plan_state` 事件，全程不触碰静态前缀 `static`。

```python
                elif policy == "ask":
                    from . import permissions as _perms, project_workspace as _pw
                    if _perms.is_project_edit_tool(call.name):
                        try:
                            c_args = call.arguments or {}
                            preview_payload = _pw.preview_project_edit(
                                str(c_args.get("path") or ""),
                                content=c_args.get("content"),
                                target=c_args.get("target"),
                                replacement=c_args.get("replacement"),
                                reason=str(c_args.get("reason") or ""),
                                session_id=session_id,
                            )
                        except PermissionError as pe:
                            result = f"[权限拦截] {pe}"
                        except (ValueError, FileNotFoundError) as ve:
                            result = f"工具执行出错：{ve}"
                    if result is None:
                        fut = asyncio.get_event_loop().create_future()
                        st.approvals[call.id] = fut
                        perm_ev: dict[str, Any] = {
                            "type": "permission",
                            "id": call.id,
                            "run_id": run_id,
                            "session_id": session_id,
                            "name": call.name,
                            "args": call.arguments,
                            "decisions": ["approve_once", "allow_session", "reject"],
                        }
                        if preview_payload is not None:
                            perm_ev["preview"] = preview_payload
                            perm_ev["reason"] = preview_payload.get("reason") or ""
                        yield perm_ev
                        try:
                            raw_dec = await asyncio.wait_for(fut, timeout=300)
                        except asyncio.TimeoutError:
                            raw_dec = "reject"
                        finally:
                            st.approvals.pop(call.id, None)
                        dec = (
                            raw_dec
                            if isinstance(raw_dec, str)
                            else ("approve_once" if bool(raw_dec) else "reject")
                        )
                        if dec == "reject":
                            result = "用户拒绝了这次工具调用，目标文件保持零改动。"
                        elif dec == "allow_session":
                            _perms.grant_session(session_id, f"{call.name}(*)")
                            if _perms.is_project_edit_tool(call.name):
                                _pw.set_session_approval_tier(session_id, "allow_session")
                                yield {
                                    "type": "project_approval_tier",
                                    "session_id": session_id,
                                    "tier": "allow_session",
                                }
```

```python
                if call.name == "update_plan_state" and "plan_state_updated" in tctx.extra:
                    upd_plan = tctx.extra.pop("plan_state_updated")
                    if isinstance(upd_plan, dict):
                        active_plan = upd_plan
                        plan_tail_anchor = _plan_state.format_plan_tail_anchor(active_plan)
                        dynamic = f"{dynamic_base}\n\n{plan_tail_anchor}" if (dynamic_base and plan_tail_anchor) else (plan_tail_anchor or dynamic_base)
                        yield {"type": "plan_state", "plan": active_plan}
```

---

#### 前端源码推演 4：工程面板敏感路径预过滤、红绿差异三档审批卡与一键字节撤回

对应源码：[frontend/js/project_panel.js](../../frontend/js/project_panel.js#L41-L67)、[frontend/js/chat_view.js](../../frontend/js/chat_view.js#L4820-L4920) 与 [frontend/js/chat_view.js](../../frontend/js/chat_view.js#L6116-L6140)。

**输入与输出契约**：在浏览器端前置过滤敏感导入文件，收到 `permission` SSE 时渲染红绿对比三档确认卡提交审批，并在消息底部响应一键撤回按钮调用后端字节级还原。

**第 1 步：客户端与服务端口径一致的 `isSensitiveRelPath()` 预过滤**。当用户在浏览器中通过 `<input webkitdirectory>` 导入项目文件夹或在手机离线态检索暂存文件时，该函数在文件甚至还没被读入内存之前就逐段剥离末尾点与空格并拦截 `.git`、`.ssh`、`.env`、`.env.*`、`secrets.json`、`secrets.dpapi`、`credentials.json`、常见 SSH 私钥及 6 类证书扩展名，构筑客户端第一道防泄密网。

```js
// frontend/js/project_panel.js:41-67
export function isSensitiveRelPath(relPath) {
  const s = String(relPath || '').trim().replace(/\\/g, '/');
  if (!s) return false;
  const segs = s.split('/').filter(Boolean);
  for (const rawSeg of segs) {
    const clean = rawSeg.trim().toLowerCase().replace(/[. ]+$/, '');
    if (!clean) continue;
    if (clean === '.git' || clean === '.ssh') return true;
    if (clean === '.env' || clean.startsWith('.env.')) return true;
    if (
      clean === 'secrets.json' ||
      clean === 'secrets.dpapi' ||
      clean === 'credentials.json' ||
      clean === '.netrc' ||
      clean === '.npmrc' ||
      clean === '.pypirc' ||
      clean === 'id_rsa' ||
      clean.startsWith('id_rsa.') ||
      clean === 'id_ed25519' ||
      clean.startsWith('id_ed25519.')
    ) {
      return true;
    }
    if (/\.(pem|key|p12|pfx|jks|keystore)$/i.test(clean)) return true;
  }
  return false;
}
```

**第 2 步：在 `chat_view.js` 中绘制红绿差异对比卡并处理三档决策与失败恢复**。收到 `type === 'permission'` 事件时，先检测载荷是否携带结构化 `pv.diff_lines`：若有，则过滤掉元信息行，按 `del`（红底删行）、`add`（绿底增行）、`hunk`（区块头）与上下文行四列栅格（旧行号、新行号、符号、代码文本，全程经 `esc()` 转义防 XSS）绘制差异预览、修改理由与三档按钮；若为普通工具审批则渲染通用确认卡。点击任一按钮时立刻禁用整组三个按钮防重复提交，发往 `POST /api/chat/runs/${st.streaming.runId}/approve`；服务端明确返 `res.ok === false` 或网络异常时恢复按钮可点态并提示重试，成功则原地替换为彩色终态结果文字。

```js
     // frontend/js/chat_view.js:4820-4920
     } else if (type === 'permission') {
      const permEl = document.getElementById(`stream-perm-${slotIdx}`);
      if (permEl) {
       const pDiv = document.createElement('div');
       pDiv.className = 'perm-card';
       pDiv.dataset.callId = String(ev.id || '');
       const pv = ev.preview && typeof ev.preview === 'object' ? ev.preview : null;
       const hasDiffPreview = Boolean(pv && Array.isArray(pv.diff_lines));
       if (hasDiffPreview) {
        pDiv.dataset.diffApprovalCard = '1';
        const diffRowsHTML = (pv.diff_lines || [])
         .filter((ln) => ln.kind !== 'meta')
         .map((ln) => {
          const isDel = ln.kind === 'del';
          const isAdd = ln.kind === 'add';
          const isHunk = ln.kind === 'hunk';
          const rowStyle = isDel
           ? 'background:color-mix(in srgb,var(--danger) 14%,transparent);color:var(--danger);'
           : isAdd
           ? 'background:color-mix(in srgb,var(--ok) 15%,transparent);color:var(--ok);'
           : isHunk
           ? 'background:var(--bg-subtle);color:var(--accent);font-weight:600;'
           : 'color:var(--ink-2);';
          const sign = isDel ? '-' : isAdd ? '+' : isHunk ? '@' : ' ';
          const oldNum = ln.old_line != null ? String(ln.old_line) : '';
          const newNum = ln.new_line != null ? String(ln.new_line) : '';
          return `<div class="kw-diff-line is-${esc(ln.kind)}" data-diff-kind="${esc(ln.kind)}" style="display:grid;grid-template-columns:34px 34px 16px minmax(0,1fr);gap:4px;padding:1px 8px;font-family:var(--font-mono);font-size:12px;line-height:1.55;white-space:pre;font-variant-numeric:tabular-nums;${rowStyle}"><span style="opacity:0.65;text-align:right;user-select:none">${esc(oldNum)}</span><span style="opacity:0.65;text-align:right;user-select:none">${esc(newNum)}</span><span style="text-align:center;font-weight:700;user-select:none">${esc(sign)}</span><span>${esc(ln.text || '')}</span></div>`;
         })
         .join('');
        pDiv.innerHTML = `
         <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:6px">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0">
           <span class="chip accent">${pv.created ? '新建文件审批' : '红绿差异审批'}</span>
           <b class="mono kw-break-anywhere" style="font-size:12.5px">${esc(pv.path || ev.args?.path || '')}</b>
          </div>
          <div class="mono tiny" style="display:flex;gap:8px;flex:none;font-variant-numeric:tabular-nums">
           <span style="color:var(--ok);font-weight:600">+${Number(pv.added_lines || 0)}</span>
           <span style="color:var(--danger);font-weight:600">-${Number(pv.removed_lines || 0)}</span>
          </div>
         </div>
         <div data-diff-reason="1" style="margin-bottom:8px;padding:6px 10px;border-radius:6px;background:var(--bg-subtle);font-size:12.5px;line-height:1.55;color:var(--ink)">
          <span style="font-weight:600;color:var(--ink-2)">修改理由：</span>${esc(pv.reason || ev.reason || '按当前工程对话需求精准修改源码')}
         </div>
         <div data-diff-preview="1" style="max-height:260px;max-width:100%;overflow:auto;border-radius:6px;background:var(--bg-elev);margin-bottom:8px;padding:4px 0">
          ${diffRowsHTML || `<div class="tiny" style="padding:8px 10px">（内容无文本行差异）</div>`}
         </div>
         <div class="tiny" style="margin-bottom:8px;color:var(--ink-2)">
          未经批准前，硬盘目标文件保持零改动；批准后系统将自动保存字节级快照，支持一键撤回。
         </div>
         <div class="perm-actions-row" style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
          <button type="button" class="btn sm primary" data-decision="approve_once" data-allow="1">批准本次</button>
          <button type="button" class="btn sm" data-decision="allow_session" data-allow="1" title="仅对当前工程会话免重复确认（绝不影响其他会话，.env / 私钥 / .git 仍永久拦截）">本场免重复确认</button>
          <button type="button" class="btn sm ghost danger" data-decision="reject" data-allow="0">拒绝</button>
         </div>`;
       } else {
        pDiv.innerHTML = `<div style="font-weight:600;margin-bottom:4px">工具权限确认：${esc(ev.name)}</div>
         <div class="tiny mono kw-break-anywhere" style="margin-bottom:8px">${esc(JSON.stringify(ev.args || {}))}</div>
         <div class="perm-actions-row" style="display:flex;gap:6px;flex-wrap:wrap">
          <button type="button" class="btn sm primary" data-decision="approve_once" data-allow="1">批准本次</button>
          <button type="button" class="btn sm" data-decision="allow_session" data-allow="1">本场免重复确认</button>
          <button type="button" class="btn sm ghost danger" data-decision="reject" data-allow="0">拒绝</button>
         </div>`;
       }
       pDiv.querySelectorAll('[data-decision]').forEach((b) => {
        b.onclick = async () => {
         const decision = b.dataset.decision || (b.dataset.allow === '1' ? 'approve_once' : 'reject');
         const allow = decision !== 'reject';
         const btns = pDiv.querySelectorAll('[data-decision]');
         btns.forEach((x) => { x.disabled = true; });
         try {
          const res = await api.post(`/api/chat/runs/${st.streaming.runId}/approve`, {
           call_id: ev.id,
           allow,
           decision,
          });
          if (res && res.ok === false) {
           btns.forEach((x) => { x.disabled = false; });
           toast(res.error || '权限确认已过期或失败，请重试', '△');
           return;
          }
          const statusMsg =
           decision === 'allow_session'
            ? '✓ 已批准并开启本场免重复确认（仅限当前会话）'
            : decision === 'approve_once'
            ? hasDiffPreview
              ? '✓ 已批准本次修改并写入磁盘（已留存字节级撤回快照）'
              : '✓ 已批准本次工具执行'
            : hasDiffPreview
            ? '✕ 已拒绝本次修改，硬盘目标文件保持零改动'
            : '✕ 已拒绝本次工具执行';
          const actRow = pDiv.querySelector('.perm-actions-row');
          if (actRow) {
           actRow.innerHTML = `<span class="tiny" data-diff-decision-result="${esc(decision)}" style="font-weight:600;color:${allow ? 'var(--ok)' : 'var(--danger)'}">${statusMsg}</span>`;
          } else {
           pDiv.innerHTML = `<span class="tiny">${statusMsg}</span>`;
          }
         } catch (err) {
          btns.forEach((x) => { x.disabled = false; });
          toast(err.message || '提交权限确认失败，请重试', '△');
         }
        };
```

**第 3 步：点击消息底部一键撤回胶囊，提交字节级还原并同步隐藏已撤回按钮**。通过事件委托捕获 `[data-revert-run]` 点击，禁用按钮后调用 `POST /api/chat/runs/${rId}/revert`；还原成功后把当前会话缓存 `stR.runCheckpoints[rId]` 全部标为 `reverted: true` 并重绘（按钮随之自动收起），同时优先用 `formatApiError()` 按当前界面语言格式化后端返回的通知码。

```js
    // frontend/js/chat_view.js:6116-6140
    const revertBtn = ev.target.closest('[data-revert-run]');
    if (revertBtn) {
     const rId = revertBtn.dataset.revertRun;
     if (!rId) return;
     revertBtn.disabled = true;
     try {
      const res = await api.post(`/api/chat/runs/${rId}/revert`, {});
      const revMsg = (res?.notice_code || res?.error_code) ? formatApiError(res, getUiLang()) : res?.message;
      if (res?.ok) {
       const stR = this.slotState(s?.id || sid);
       if (stR.runCheckpoints?.[rId]) {
        stR.runCheckpoints[rId] = stR.runCheckpoints[rId].map((x) => ({ ...x, reverted: true }));
       }
       toast(revMsg || '已撤回本轮修改', '✓', 2600);
       this.render();
      } else {
       toast(revMsg || '无可撤回项', '◎', 2400);
      }
     } catch (e) {
      toast(`撤回失败：${e?.message || '请稍后重试'}`, '✕', 2800);
     } finally {
      revertBtn.disabled = false;
     }
     return;
    }
```

---

## 3. 功能规格与运行流程

### 3.1 四层正交规则裁决、只读物理写锁与 `T1` 至 `T5` 白名单模板 `[已落地]`

为了保证不同教学模式流程、分学科习惯、人设口吻与全站各类辅助 AI 任务互不污染，系统确立严格的 `L1 > L2 > L3 > L4` 规则优先级矩阵。在主对话场景中，用户通过模式选择器调用 `PUT /api/chat/sessions/{sid}` 切换模式（`chat`、`tutor`、`feynman`、`quiz`、`reading`、`project`）时，后端将旧模式暂存至 `session.meta.pending_mode_switch`，并在下一轮 `agent.run_turn()` 中消费该标记生成一次性作废与切换公告，推送 `mode_switched` 事件。四层规则的分工边界如下表所示：

| 规则层级 | 职责范围与优先级 | 关键代码落点与物理护栏 |
|---|---|---|
| **L1 场景模式（最高权）** | 管控 6 种模式的对话流与工具开关 | [prompts.py](../../backend/app/harness/prompts.py#L322-L445) 与 [permissions.py](../../backend/app/harness/permissions.py#L74-L106) 共享 `WRITE_DISK_TOOLS` 与只读教学模式集，物理拦截一切写盘与 v6 `memory` 写命令；非 `project` 会话全拒工程工具；`feynman` 锁死 `create_quiz` 与全部子代理、`reading` 锁死 `solver`、`tutor` 锁死 `write_practice_file` |
| **L2 分学科习惯** | 注入有界学习习惯与真实统计画像 | [learner.py](../../backend/app/learn/learner.py) 融合真实学习统计并限制在 `240` Token 以内；在 `feynman`、`quiz`、`reading` 屏蔽冲突项；`adapt_teaching_habit` 与记忆写入口全链路设立代码级写前拦截硬闸（`KW-094`） |
| **L3 纯语气人设** | 仅控制说话口吻与节奏 | 只读教学模式下自动追加 L1 优先声明，防止人设越权打破教学流程 |
| **L4 客观边界** | 三语表达规范、资料严格度与防编造 | 装配 `zh-CN`、`en`、`ja` 语言规范、`SYSTEM_EXPRESSION_RULES` 与断流 SVG 自动闭合守卫 `close_unclosed_stepboard_blocks` |

对于非主对话的全站 16 类辅助业务（出题、批改、笔记精读、深度总结、目标拆解、周报点评、网课伴学与工具提取，含已收口至 [media/lessons.py](../../backend/app/media/lessons.py#L590) 的网课任务），系统统一调用 `assembler.build_scenario_prompt()`（[assembler.py](../../backend/app/harness/assembler.py#L340-L459)，支持中、英、日三语）映射到 `T1` 至 `T5` 模板（`T1` 放行 6 槽、`T2` 仅 `learner` 与 `evidence`、`T3` 加 `logic_dag`、`T4` 仅 `learner` 与 `summary` 与 `evidence`、`T5` 仅 `evidence` 并省略表达规范），未授权槽位物理丢弃并记录于 `blocked_slots`。

**验收标准**：`test_context_architecture.py`、`test_plan_state_and_spill.py`（Slice 5）、`test_clean_rag_and_v6_memory.py`、日语分支装配单测以及离线评测 `readonly_modes_physical_write_block` 全部通过。

---

### 3.2 工具与技能四协议、白板去锁多能力协奏与技能老化治理 `[已落地]`

系统通过渐进披露控制常驻工具体积，在默认 `hybrid_bc` 协议下仅向模型暴露不超过 `10` 项带 `additionalProperties: false` 严格校验的核心工具与精简技能目录（覆盖 SQLite 启用技能、`skills/<id>/SKILL.md` 开放格式及插件技能），将 30 项冷工具、`read_tool_spill` 与外部 MCP 工具留在发现池中由 `discover_extra_tools` 按需解锁（`web_search` 与 `web_fetch` 自动配对），用户也可通过 `/tool <工具名>` 直接提前升热；`baseline_a`、`progressive_b` 与 `strict_schema_c` 收折在开发者实验室供对照评测。

针对早期分步白板被 4 句截断锁死且无法与其他技能共存的痛点（工单 14），系统全面清除前后端旧截断限制并对旧库自定义指令做正则兜底清洗；启用 `visual` 技能时在 `<turn_skills>` 注入 `<stepboard_synergy>` 协奏规范，自动将未手动关闭思考的档位提至 `medium`、将输出余量提至 `>=16384`（协同其他技能或 RAG 出处时 `>=20480`），并经 `close_unclosed_stepboard_blocks()` 自动闭合断流单帧或多帧 SVG，保证单条回答内同流呈现白板图解、长推导、`[n]` 原文引文与代码题卡片。在技能治理方面，`manage_skill` 强制 `SKILL_MAX_CHARS = 2400` 字上限并锁定内置技能；应用启动或 `POST /api/harness/skills/curate` 运行 `curate_stale_skills()`，14 天未用标为 `stale`、30 天自动归档 `archived`。

**验收标准**：`test_stepboard_synergy_and_code_cards.py`（7 项）、技能老化治理测试与离线评测 `protocol_core_tool_cap`、`stepboard_multiskill_synergy_no_cap` 全绿。

---

### 3.3 有状态 ReAct 主循环、只读并发、长思考留存与忠实逻辑链 `[已落地]`

每轮对话在 `agent.run_turn()` 中创建 `RunState` 注册至内存 `RUNS[run_id]`，先展开斜杠命令与附件 `<uploaded_file>`、首次运行触发 `session_start` 钩子，调用 `ctxeng.build()` 生成静态冻结前缀（输出 `static_prefix_sha256`）与动态块，并按 `keep_tool_results=2`、`65%` 微压缩门槛与 `compact_threshold=0.8` 装载历史和 6 栏检查点摘要；随后调用 `plan_state` 对 3 步及以上任务激活或续接进度并仅将 `<plan_state_checkpoint>` 追加至 `dynamic` 尾部。

推理循环上限默认 `max_steps=6`，完整捕获双家族推理流并将高达 `32,000` 字思考轨迹与 `thinking_ms` 持久化至 `messages.meta`。工具执行阶段落实 26 项只读并发、同参 3 次循环刹车、四层权限评估、超长输出 `spill_id` 溢写保尾以及生成期间随时经 `POST /api/chat/runs/{run_id}/steer` 写入 `st.steer_queue`（上限 `1,200` 字）的步间插话纠偏。对话知识逻辑链引擎经架构深化 C5 独立抽离为 [logic_chain.py](../../backend/app/harness/logic_chain.py)，`GET /api/chat/sessions/{sid}/logic-chain` 严格执行 `persist=False` 只读语义（零读时写库），结合 `_GENERIC_CONCEPT_TERMS` 与严格词匹配根除 2 字子串幽灵前置节点，纯日常闲聊返回 `is_empty: true` 留白，用户拖拽连线通过 `PUT /logic-chain` 显式落盘。轮次末尾推送 `sources`、`run_checkpoints`，执行 `after_turn` 钩子与零额外模型状态回写 `_sync_chat_to_daily_and_graph()`，最后下发 `usage`、`daily_dirty`、`habit_updated` 与 `done`。

**验收标准**：只读并发与超时测试、步间插话测试、32K 思考持久化测试、`logic-chain` 只读与闲聊零幽灵节点测试全绿。

---

### 3.4 写操作单轮字节级快照检查点与一键回滚 `[已落地]`

为了给所有由 AI 触发的磁盘写入提供无损撤销安全网，每当调用 `create_note`、`update_note`、`append_note`、`write_note_outline`、`write_practice_file` 或 `edit_project_file`（含对称项目编辑别名）时，[checkpoints.py](../../backend/app/harness/checkpoints.py#L23-L140) 在写盘前先用 `_already_recorded(run_id, kind, path)` 确保同轮同一路径多次修改仅保留首次写入前原态，将文件类型、路径、`existed` 标志与原始字节快照插入 `run_checkpoints` 表，完整保留 UTF-8 BOM 与 CRLF 行尾。计划状态机使用独立类型 `kind='plan_state'`，所有文件撤回查询与还原均以 `kind != 'plan_state'` 物理隔离，绝不互相污染。

轮次结束后推送 `run_checkpoints` 事件，刷新页面后通过 `GET /api/chat/sessions/{sid}/checkpoints` 持久恢复回答底部撤回胶囊按钮。点击一键撤回调用 `POST /api/chat/runs/{run_id}/revert` 时，`revert_run()` 按 `created DESC` 逆序还原未撤回项：先经敏感路径与目录边界校验防止篡改覆盖，随后对 `existed=1` 字节级写回原态、对 `existed=0` 删除新建文件并置 `reverted=1`，全程在 `200ms` 内完成。

**验收标准**：单轮检查点回滚测试、`test_project_mode_isolation_diff_and_rollback.py`（BOM 与 CRLF SHA-256 逐字节相等及新建文件删除）以及离线评测 `plan_checkpoint_isolated_from_file_undo` 与 `project_diff_approval_and_byte_rollback` 全绿。

---

### 3.5 代码沙箱反思、内嵌隔离代码卡与配对 AEAD 防爆远控沙箱 `[已落地]`

在编程教学与实操中，系统串联了四类安全执行能力：

1. **有限代码沙箱反思闭环**：当轮无工具调用且回答含可执行代码围栏，在满足测试样例配置、本轮失败复检或开启 `auto_code_reflection` 且 `verify_code_snippet` 策略为 `auto` 时，`agent.py` 提取最后一个受支持代码围栏执行 `code_runner.run_code_sandbox()`；若运行失败（且非缺少运行时）则在 `min(2, max_code_reflections)` 与步数余量内把沙箱报错注入历史自修，耗尽次数则输出教学引导并停机。
2. **深度锁定的专家子会话**：模型解锁 `delegate_subsession(role, task)` 后，硬锁 `MAX_SUBAGENT_DEPTH = 1` 按 `solver`、`researcher`、`critic`、`quizmaster` 四类角色创建子会话，强制输出结论、依据与不确定处三小节。
3. **对话内嵌代码卡与浏览器不透明源沙箱**：[code_ide.js](../../frontend/js/code_ide.js) 彻底清除同源 `new Function` 与 `eval(`，改用不含 `allow-same-origin` 的 `<iframe sandbox="allow-scripts">` 并在不透明独立源内派生 Blob Web Worker（`worker-src blob:; connect-src 'none'`）加硬超时终止，物理阻断脚本访问宿主 DOM、`localStorage`、设备令牌与网络；桌面端多语言编译走 `POST /api/harness/code/check`（已加固 SQL 禁用 `ATTACH`、`PRAGMA`、`zeroblob` DoS 以及 SymPy 安全求值护栏）。
4. **配对手机 AEAD 防爆远控沙箱**：[main.py](../../backend/app/main.py#L262-L272) 对全部非回环直接请求（含 `/api/harness/code/check`、`/hooks`、`/tools/*/run`、`/mcp-servers`、`/project/pick`）一律返 `403`；已扫码配对手机仅能经 `POST /api/sync/envelope`（验证 `kwdev_*` 设备会话与单调 `seq`）触发 `action="remote_code_check"`，转发至加固版 `run_remote_code_sandbox()`，仅放行 `python`、`javascript`、`typescript`、`sql` 四语言（Python 闭包 `sys.addaudithook` 零写打开与防逃逸、Node 22 开启 `--permission` 与 `--disallow-code-generation-from-strings`、SQLite 内存授权器），任何原生编译器、Shell 或越权逃逸一律失效关闭返 `403`。

**验收标准**：`test_stepboard_synergy_and_code_cards.py`、`test_sync_append_only_conflicts_and_remote_terminal.py` 与两轮安全审计测试全绿。

---

### 3.6 三层扩展工坊、6 事件有序钩子与轻量 MCP 客户端 `[已落地]`

在设置页的扩展能力与开发者实验室（[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)），系统按技术门槛分层提供扩展能力：第一层为零代码学习包（3 个内置包存于 `kw_zero_code_packs_v1`）；第二层为自然语言小工具提案，已正式接入 `POST /api/harness/plugins/validate`（`KW-092` 收口）并在界面诚实标明当前执行规则静态检查而非独立运行时沙箱，批准后调用 `POST /api/harness/skills` 落库；第三层为开发者插件（7 个内置插件）与声明式自定义工具（`sympy` 经安全求值与 DoS 加固、`http` 统一走失效关闭式 `net_guard.py` 且禁用自动重定向、`template`）。

在生命周期扩展上，[hooks.py](../../backend/app/harness/hooks.py) 管理 `session_start`、`before_tool`、`after_tool`、`after_turn`、`session_end`、`note_saved` 6 事件与 9 个内置动作（`webhook` 统一收口 `net_guard.py`），按 `ord` 升序执行且 `before_tool` 置 `ctx.veto` 立即阻断工具；非回环请求一律返 `403`。轻量 MCP 客户端 [mcp_client.py](../../backend/app/harness/mcp_client.py) 支持协议版本 `2024-11-05` 的 `http`（Streamable HTTP JSON-RPC 2.0，受 SSRF 校验）与 `stdio`（`_sanitized_stdio_env()` 剥离全部宿主机敏感环境变量），探测后工具注册为 `mcp:<server_id>:<tool_name>` 进入冷工具池，由适配层转义为 `mcp__<sid>__<tool>`（上限 64 字符），且认证 Header 脱敏显示为 `***`。

**验收标准**：插件与自定义工具测试、MCP `stdio` 端到端与环境变量清洗测试、Webhook SSRF 收口测试及非回环 `403` 测试全绿。

---

### 3.7 单会话工程项目模式、红绿差异审批与字节级撤回 `[已落地]`

为了让学习者在源码阅读或项目改造时既能得到贴身带教又不危及日常学习与本机凭证，[project_workspace.py](../../backend/app/harness/project_workspace.py#L131-L224) 以 `session.mode == "project"` 为唯一权威真源（ADR 0003），将根目录绑定、勾选文件 `mounted_files` 与审批档位 `approval_tier`（`ask` 或 `allow_session`）严格隔离于单会话 `sessions.settings.project_workspace`，彻底清除历史全局 `settings.active_project_workspace` 回退。全部工程接口（`GET`、`PUT`、`DELETE /api/harness/project`、`POST /project/import`、`GET /project/{tree,file,search}`）强制要求 `session_id` 并过守卫校验，普通教学与只读会话隐藏工程控件且接口返回 `403`。上传导入的项目隔离存放在 `data_dir/project_uploads/<sid>/<name>`（与练习代码工作区 `code_runner.workspace_root()` 彻底分离）；`recent_project_workspaces` 仅作快捷列表（至多 8 项），绝不作为隐式回退。

安全边界上，`_is_forbidden_root()` 拒绝绑定磁盘根、用户主目录、Vault、`data_dir`（仅豁免本会话专属上传目录）与系统目录；目录扫描跳过 30 个噪声目录与 45 类二进制及密钥扩展（上限 `1200` 文件）。仅绑定成功的 `project` 会话向 `dynamic` 注入 `<active_project>` 并按协作模式升热工具：`co_build`（边做边教，默认）与 `direct` 升热 5 项工具，`explain_only` 仅升热 3 项只读工具并拒绝写盘与命令。写盘前经红绿差异审批、TOCTOU SHA-256 复核与 `run_checkpoints` 首态字节留存；命令校验 `run_project_check`（超时 `2` 至 `45s`，默认 `20s`，stdout 上限 `5000` 字、stderr 上限 `4000` 字）全程受高危命令、PowerShell 子表达式与敏感路径正则拦截。

**验收标准**：[test_project_mode_isolation_diff_and_rollback.py](../../backend/tests/test_project_mode_isolation_diff_and_rollback.py) 全部 6 项纵切测试与 `eval_suite` 用例 31 至 33 全绿。

---

### 3.8 Harness 工程护栏体系收口状态 `[部分落地]`

目前四大核心护栏（`D.2` 超长溢写 `spill_id`、`D.4` 四层权限引擎与不可绕过硬墙、`D.5` 33 项离线确定性评测与四层总门禁、`D.6` 持久化多步计划状态机 `plan_state.py`）均已正式接入主循环并通过全量验收。其余增量强化与按需项已清晰边界化并归入第 11 节待办：增量 P1 包括接入已编写完成的 [instructions.py](../../backend/app/harness/instructions.py) 分层规则发现（`D.1`）与 `diagnostics.diagnose_code()` 写后即时语法提示（`D.2`）、补齐 `D.3` 末步 `step == max_steps - 1` 剥离 `tools` 优雅收尾及连续报错与乒乓循环刹车、以及 `D.4` 持久化规则 UI 与 `D.5` 运行时 `GET /api/harness/doctor`；Phase 5 按需保留 `D.7` 回合内结构化澄清 `ask_user_question` 与 `D.8` 并行专家子代理及任务取消接口。

**验收标准**：已落地四大护栏由 `test_plan_state_and_spill.py`（7 项）与 `test_project_mode_isolation_diff_and_rollback.py`（6 项）及 `eval_suite` `33` 项持续守护；增量 P1 合入时需补齐第 8.2 节列明的对应专项用例。

---

## 4. 用户使用路径

### 4.1 首次冷启动路径

新用户在全新空库完成入驻或跳过向导进入对话页时，系统默认处于轻量学习态：`chat` 模式、通用导师人设、`hybrid_bc` 协议（不超过 `10` 项核心工具）与空历史状态。输入框上方仅展示教学模式、知识库、快捷技能与分步白板等核心学习控件，普通会话不暴露工程项目与权限开关，`plan_state` 在日常单问下完全隐身。用户输入首个概念提问（例如询问 Dijkstra 为什么对负权边失效）后，系统仅注入冻结静态前缀、10 项核心工具与 8 项内置技能精简目录，零项目或冷工具膨胀；首轮结束后 `auto_title` 自动命名会话，`memory_ingest` 与 `expression_guard` 后台完成记忆归档与表达护栏抽检。

### 4.2 日常使用闭环

1. **模式切换、多步 `plan_state` 与步间插话**：用户在顶栏切至引导式教学或费曼互换后，下一句自动触发 `mode_switched` 事件宣告旧约束作废并启用新模式写盘锁；发起 3 步及以上复杂学习或项目改造任务时，对话顶部展开轻量可折叠步骤清单实时跟踪焦点，并在历史压缩或跨端同步后无缝延续；AI 生成期间若想改方向，直接发送短句即可触发步间插话平滑纠偏。
2. **多技能协奏与对话内嵌代码题**：同时勾选分步白板、数学推导、资料精读与代码讲解，单条回答流内同屏呈现闭合白板 SVG、多段推导、可点击溯源 `[n]` 角标以及可展开试跑的隔离沙箱代码题卡片，并支持一键请 AI 看代码。
3. **显式开启单会话工程项目模式与红绿审批**：用户开启单场 `project` 会话绑定本地目录并勾选核心文件，配置严守单会话隔离不外泄至其他学习对话；AI 提出改盘时先弹出红绿差异卡与修改理由，由用户决策单次批准、本场免重复确认或拒绝，写盘后可直接运行测试并随时点击回答底部一键撤回还原字节原貌。
4. **配对手机远控防爆沙箱与开发者实验室**：已扫码配对的手机端在代码题卡片中经加密信封调用桌面防爆隔离沙箱验算 Python、JS、TS 或 SQL；进阶用户可在设置页开发者实验室管理三层扩展、MCP 服务与一键运行 33 项离线确定性评测。

### 4.3 断网或异常兜底路径

1. **未绑定项目调用工程工具**：返回明确中文引导要求先开启工程项目模式并绑定目录，绝不抛出未捕获异常。
2. **绑定非法系统目录、越界路径或触及敏感凭证**：输入磁盘根目录、系统目录、上级越界路径（如 `../../etc/passwd`）或要求读写 `.env`、私钥、`.git/` 时，后端在第一层硬墙立即返回 HTTP `400` 或拦截说明，保护宿主凭证与版本库零改动。
3. **工具超时或上游瞬态波动**：单工具超时熔断后返回可读降级提示引导换轻量方式；上游出现 `429`、`502`、`503` 自动抖动重试并尝试安全切换备选模型；遇 `401` 鉴权错误立即中止并指引核对密钥。
4. **红绿差异审批超时或用户拒绝**：挂起 `Future` 满 `300s` 超时或用户点拒绝时，跳过写盘并把原因反馈模型，本地目标文件保持零改动。
5. **手机离线无后端态**：项目面板自动切换为单会话本地暂存模式（`kw_local_project_cache_v2:`），允许导入源码预览与引用提问直连云模型，同时诚实告知非 JS 编译需回连配对电脑在隔离沙箱执行。

---

## 5. 模块间通信契约

本节仅声明允许的跨模块接口、事件与权威数据归属；全部越界禁令集中于第 7 节。

| 通信方向 | 允许的接口、函数或事件契约 | 数据流向与权威归属 | 越界限制引用 |
|---|---|---|---|
| **对话前端 ↔ Harness 运行时** | `/api/chat/sessions/{sid}/{send,regenerate,edit}`（SSE 含 `plan_state` 与红绿 diff `permission`）、`/plan*`、`/logic-chain`（`GET` 只读）、`/runs/{run_id}/{cancel,approve,steer,revert}`、`/checkpoints`、`/api/harness/tool-spills/{spill_id}`、`/api/harness/code/check` | 前端消费事件流、红绿审批卡、隔离代码卡与 32K 思考轨迹；运行态由后端 `RUNS`、`sessions.meta.plan_state`、`sessions.settings.project_workspace` 与 `run_checkpoints` 权威管理 | `L-03`、`L-05`、`L-06`、`L-08` |
| **Harness ↔ 全站 AI 任务** | `assembler.build_scenario_prompt()`（含中、英、日三语）、`prompts.build_static()`、`expression.sanitize_learner_text()` 与 `close_unclosed_stepboard_blocks()` | 全站含 [media/lessons.py](../../backend/app/media/lessons.py) 均经 `T1` 至 `T5` 白名单装配并记录 `blocked_slots` | `L-01`、`L-02`、`L-12` |
| **Harness ↔ 记忆与上下文（06）** | `context.build()` 输出静态与动态块及记忆工具；`hooks.memory_ingest` 写事件并失效缓存 | 记忆策略与反压归专项 06；Harness 守住静态前缀冻结、`static_prefix_sha256`、末尾 `plan_state` 锚点及只读模式写命令物理拦截 | `L-03`、`L-04`、`L-07` |
| **Harness ↔ 知识库与联网（07、08）** | 冷工具 `search_kb`、`web_search`、`web_fetch`；命中经 `ToolContext.add_source()` 统一编号 | 检索与抓取策略归专项 07 与 08；Harness 管控云端 `allow_cloud` 过滤、超时、单一出网网关与配对解锁 | `L-03`、`L-10`、`L-13` |
| **Harness ↔ 模型与预算（09）** | `providers.registry.llm_by_id()`、`llm_for()`、`record_trace()`；`providers.budget` 双轨预算与本地模型锁 | 模型连接、双轨预算与本地锁归专项 09；Harness 提供字典序工具表、静态前缀与 32K 思考留存 | `L-03`、`L-09`、`L-16` |
| **Harness ↔ 今日与知识网（01、03）** | 轮末 `_sync_chat_to_daily_and_graph()` 经公开函数写入并推送 `daily_dirty`；冷工具 `adjust_today_plan` 与 `add_to_parking` | 掌握度真相源归知识网，计划真相源归 `planner`；Harness 仅走公开函数回写 | `L-01`、`L-11` |
| **Harness ↔ 笔记与代码沙箱（02、04）** | `vault.store`（含隐私校验）与草稿箱接口；`code_runner.run_code_sandbox` 与 `run_remote_code_sandbox`；写前必登 `checkpoints` | 笔记真相源在磁盘 `vault/`，沙箱执行归 `code_runner`，Harness 管控写前字节快照与四层权限 | `L-05`、`L-08`、`L-10`、`L-14` |
| **Harness ↔ 跨端加密互联（17、18）** | `knowweave-sync-v4` 同步 `session.summary` 与 `plan_state`；配对设备经 `POST /api/sync/envelope`（`remote_code_check`）代跑 | 跨端仅经 AEAD 加密信封传白名单设置与防爆沙箱代码校验，非回环直连与沙箱外本机命令一律 `403` | `L-03`、`L-09`、`L-16` |
| **设置工坊前端 ↔ 配置接口** | `/api/harness/{settings,protocols,presets,personas,templates,skills,hooks,tools,tool-spills/*,plugins,plugins/validate,commands,traces,project*}`、`/api/system/{mcp-servers*,harness/eval,budget}` | 持久化于 SQLite 配置表，敏感本地路由受 `main.py` 默认拒绝非回环中间件保护 | `L-06`、`L-08`、`L-09`、`L-15` |

---

## 6. 可调参数清单

以下全部 16 项参数均已核对自 2026-12-14 仓库源码：

| 参数名 | 定义位置 | 默认值与范围 | 暴露层级 | 调整后的实际影响 |
|---|---|---|---|---|
| `max_steps` | [seed.py](../../backend/app/harness/seed.py#L10)、[agent.py](../../backend/app/harness/agent.py#L2035) | 默认 `6`（建议范围 `1` 至 `16`，强钳位待补） | 开发者实验室上下文护栏 | 单轮 ReAct 工具循环最大步数；调高支持深度排错，调低压缩耗时与费用 |
| `harness_protocol` | [seed.py](../../backend/app/harness/seed.py#L30)、[protocol.py](../../backend/app/harness/protocol.py#L48) | 默认 `hybrid_bc`（另支持 `baseline_a`、`progressive_b`、`strict_schema_c`） | 开发者实验室技能与协议 | 切换暴露核心工具数、严格 JSON Schema 与技能披露方式，直接影响缓存命中与首轮开销 |
| `context_budget` 与 `history_budget_ratio` | [seed.py](../../backend/app/harness/seed.py#L11-L12)、[agent.py](../../backend/app/harness/agent.py#L2015) | `16000`（按模型窗口 `0.72` 倍上限自动缩放）与 `0.35`（校验钳位 `0.1` 至 `0.8`） | 上下文护栏设置 | 决定单轮输入总 Token 预算与历史留存占比 |
| `compact_threshold` 与 `keep_tool_results` | [seed.py](../../backend/app/harness/seed.py#L26-L27)、[agent.py](../../backend/app/harness/agent.py) | `0.8`（微压缩 `0.65`）与 `2` 轮 | 后端配置与开发者参数 | 控制旧工具输出预修剪与 6 栏全量历史压缩阈值，平衡长对话保真与缓存稳定 |
| `auto_code_reflection` 与 `max_code_reflections` | [seed.py](../../backend/app/harness/seed.py#L31-L32)、[agent.py](../../backend/app/harness/agent.py#L2115) | `False` 与 `2`（硬上限 `min(2, max(0, v))`） | 开发者配置与会话级设置 | 控制代码围栏运行失败后是否自动喂回报错重修及最大重试次数 |
| `thinking` 持久化上限 | [agent.py](../../backend/app/harness/agent.py#L2154) | 最长 `32,000` 字符加 `thinking_ms` 毫秒耗时 | 自动持久化于 `messages.meta` | 完整保留长思维链推理过程与耗时，刷新不丢失且不污染正文 |
| `SKILL_MAX_CHARS`、`SKILL_STALE_DAYS` 与 `SKILL_ARCHIVE_DAYS` | [protocol.py](../../backend/app/harness/protocol.py#L17-L19) | `2400` 字、`14` 天、`30` 天 | 代码常量（整理接口可传天数） | 限制单条程序性技能长度与自动标陈旧、归档周期，防止技能库膨胀 |
| `TOOL_TIMEOUTS` 与 `READ_ONLY_TOOLS` | [tools.py](../../backend/app/harness/tools.py#L68-L102) | 默认 `15s`、math `12s`、web `18s`、code 与 MCP `20s`、project check `45s`、subsession `60s`；只读并发白名单 `26` 项 | 代码常量 | 防止慢工具拖死对话流，保障只读并发提速与写工具严格串行 |
| `MAX_SUBAGENT_DEPTH` | [tools.py](../../backend/app/harness/tools.py#L1314) | `1`（不可调高） | 硬编码安全常量 | 限制专家子会话最大委派深度，防止递归嵌套与费用失控 |
| `sessions.settings.project_workspace` | [project_workspace.py](../../backend/app/harness/project_workspace.py#L131-L224) | 严格绑定 `session.mode == "project"`；含 `teach_mode`（`co_build`、`explain_only`、`direct`）、`approval_tier`（`ask`、`allow_session`）与 `mounted_files`（上限 `200`） | 工程项目模式弹窗（普通会话隐藏） | 实现单会话工程物理隔离、红绿差异三档审批与零全局污染 |
| `MAX_READ_FILE_BYTES`、`MAX_SEARCH_FILE_BYTES` 与 `MAX_TREE_FILES` | [project_workspace.py](../../backend/app/harness/project_workspace.py#L49-L51) | `512KB`、`384KB`、`1200` 文件 | 代码常量 | 限制本地项目单文件读取、全文检索体积与目录树上限，保护内存与响应速度 |
| `SPILL_TOKEN_THRESHOLD`、`SPILL_CHAR_THRESHOLD` 与 `MAX_SPILL_FILES` | [diagnostics.py](../../backend/app/harness/diagnostics.py#L20-L21)、[tools.py](../../backend/app/harness/tools.py#L77) | `2400` Tokens、`9600` 字符（留头 66% 加尾 28%）、`200` 份（已接入主循环） | 代码常量 | 控制超长工具输出触发落盘溢写保尾的门槛与滚动保留份数 |
| `MIN_ACTIVE_PLAN_STEPS` 与 `MAX_PLAN_STEPS` | [plan_state.py](../../backend/app/harness/plan_state.py#L21-L22) | `3` 步激活（少于 3 步隐身）与上限 `12` 步（已接入主循环） | 对话顶部可折叠进度条 | 保持轻巧问答零干扰，保障复杂多步任务跨端与压缩不断链且静态前缀零击穿 |
| `permission_rules` | [permissions.py](../../backend/app/harness/permissions.py#L18) | 默认 `[]`（四层评估与硬墙已接入，规则面板 UI 待补） | 权限引擎与开发者配置 | 在不可绕过安全底线之下支持参数级通配符放行或拦截 |
| `MAX_TOTAL_INSTRUCTION_CHARS` 与 `MAX_SINGLE_FILE_CHARS` | [instructions.py](../../backend/app/harness/instructions.py#L20-L21) | `1600` 字与 `900` 字（D.1 模块已编写，待接线） | 开发者常量 | 限制分层规则文件总长度，防止挤占静态前缀预算 |
| `dual_track_budget` | [config.py](../../backend/app/config.py#L75-L84)、[budget.py](../../backend/app/providers/budget.py) | 统一收口于 `GET` 与 `PUT /api/system/budget`（Pydantic 单一真值并同步历史键） | 模型服务双轨预算看板 | 双轨控制包月配额与按量红线，详见 [09 号子方案](./09_模型服务、任务路由与Token预算控制设计.md) |

---

## 7. 设计限制与工程红线

本节集中收敛 Agent Harness 与本地项目实战相关的全部禁止事项与工程红线（编号 `L-01` 至 `L-16`）：

- **`L-01` 模板先于功能与四层正交优先级**：全站所有大模型调用必须声明归属 `T1` 至 `T5` 白名单模板并经 `assembler.py` 装配（含 `media/lessons.py` 与中、英、日三语分支），严禁向 `T2`、`T3`、`T5` 泄露聊天记忆与口头习惯；规则裁决严守 `L1 > L2 > L3 > L4`，只读教学模式在权限层物理阻断全部写盘工具与 v6 `memory` 写命令。由 `test_context_architecture.py`、`test_plan_state_and_spill.py` 与 `eval_suite.py` 核验。
- **`L-02` 表达规范统一与零装饰符号**：非 `T5` 场景统一加载 `SYSTEM_EXPRESSION_RULES` 并经 `sanitize_learner_text()` 清洗，禁止输出彩色 Emoji、审计腔或工单腔、装饰括号与模型商硬编码称呼；非对话输出剥离 `<think>`，对话内思考（最长 32K 加 `thinking_ms`）与工具执行合并进纯灰折叠区。由 `eval_suite.py` 与 `preflight.py` Layer 3F-1 核验。
- **`L-03` 协议工具上限、`plan_state` 末尾锚点与 KV 缓存前缀不变性（ADR 0006）**：默认协议锁定 `hybrid_bc`，核心常驻工具严控少于 `12` 项（协议核心不超过 `10` 项）；禁止会话中途改写静态系统前缀、禁止将 `plan_state` 动态进度塞入冻结前缀或少于 3 步轻巧问答顶部。由 `eval_suite` `static_prefix_sha256_zero_drift` 与 `test_plan_state_and_spill.py` 核验。
- **`L-04` AI 自治写配置代码级硬闸（`KW-094`）**：`adapt_teaching_habit`、V6 与 V2 `memory` 工具、`V6Hybrid.ingest()`、`V3.call_tool()` 与 `calibrate_learning_habits()` 全链路设立失效关闭式代码级写前拦截硬闸，严禁绕过 `pinned` 锁、学科隔离或只读 L1 模式篡改教学规则。由 `test_clean_rag_and_v6_memory.py` 核验。
- **`L-05` 写操作字节级可逆性与并发安全边界**：凡涉及磁盘写入、外部副作用或审批的工具，严禁加入 26 项 `READ_ONLY_TOOLS` 并发白名单，必须严格串行执行；所有写工具写入前必须登记 `run_checkpoints` 首态字节快照（保留 BOM 与 CRLF，并与 `kind='plan_state'` 物理隔离）。由 `eval_suite` 并发与撤回用例核验。
- **`L-06` 单会话工程项目模式物理隔离与视觉降噪（ADR 0003）**：严禁使用全局 `settings.active_project_workspace` 回退；工程绑定严格以 `session.mode == "project"` 为唯一真源存于 `sessions.settings.project_workspace`，普通学习与只读教学会话隐藏工程控件且权限层 100% 拒绝全部工程读写；记忆实验室、协议对照与 MCP 管理收折于开发者实验室。由 `test_project_mode_isolation_diff_and_rollback.py` 核验。
- **`L-07` 不引入无限制宿主机 Shell 与重型蜂群**：严禁引入不受项目目录或代码沙箱约束的宿主机全权限 Shell 工具或递归自主蜂群；专家子会话严格锁死 `MAX_SUBAGENT_DEPTH = 1`。由子会话深度单测与工具清单审计核验。
- **`L-08` 本地项目路径、红绿确认写盘、TOCTOU 复核与敏感路径硬墙（ADR 0003）**：严禁绑定磁盘根、用户主目录、Vault、`data_dir`（本会话上传目录除外）及系统目录；工程写盘前严禁跳过红绿差异审批与 TOCTOU SHA-256 复核；第一层硬墙不可绕过，即使开启 `allow_session` 也 100% 拦截 `.env`、`.env.*`、`secrets.json`、`secrets.dpapi`、私钥证书、`.git/**`、`.ssh/**`、NTFS 备用数据流 `:$DATA`、`..` 穿越、符号链接与 NTFS Junction、高危命令、PowerShell 子表达式及解释器通配符授权绕过。由 `test_project_mode_isolation_diff_and_rollback.py` 与 `test_audit2_security_and_reliability.py` 核验。
- **`L-09` 本机敏感执行接口、配对 AEAD 防爆沙箱边界与凭证零泄露（ADR 0001 与 ADR 0003）**：代码、界面、日志、诊断包与安装包中严禁出现明文密钥、局域网 IP 或 `127.0.0.1`；MCP `stdio` 剥离宿主敏感环境变量并脱敏认证 Header；[main.py](../../backend/app/main.py#L262-L272) 对全部非回环非同步白名单路由一律返 `403`；已配对手机仅能经 `POST /api/sync/envelope`（`remote_code_check`）触发受限 4 语言防爆隔离沙箱，沙箱外本机命令一律返 `403`。
- **`L-10` 隐私通道硬拦截与浏览器沙箱隔离**：`read_note` 与 Vault 通道严禁泄漏 `_private` 与冲突副本；云端 `search_kb` 物理过滤 `allow_cloud=False`；自定义 `http` 工具与 `webhook` 钩子统一经失效关闭式 `net_guard.py` 且禁用自动重定向；前端轻量脚本运行器严禁使用同源 `new Function` 或 `eval(`，必须使用无 `allow-same-origin` 的 `<iframe sandbox="allow-scripts">` 加 Blob Web Worker。
- **`L-11` 工具命名、线缆合规与隔离测试回放约束**：外部 MCP 工具下发前必须转义为 `^[a-zA-Z0-9_-]{1,64}$`；全部测试、回放与 `eval_suite` 在 `KW_TESTING=1` 下强制使用隔离 `KW_DATA` 与 `KW_VAULT`（缺失时 `config.py` 失效关闭抛错），严禁污染正式库。
- **`L-12` 分步白板去锁多能力协奏与输出余量硬底线（ADR 0006）**：严禁恢复 4 句截断锁或技能互斥；激活 `visual` 或费曼双图复述时未关思考自动升至 `medium`，单白板输出余量不低于 `16384`，协同其他技能或 RAG 时不低于 `20480`，断流 SVG 自动闭合保留正文、引文与代码题。
- **`L-13` 反虚假安全背书与诚实降级（`KW-092`）**：扩展工坊 Layer 2 已对接真实 `POST /api/harness/plugins/validate` 并诚实标注仅执行规则静态校验（非独立运行时沙箱）；手机离线无本地编译器时诚实提示需配对电脑或由 AI 批改。
- **`L-14` 代码反思与死循环资源上限**：单轮代码沙箱自动反思硬上限 `2` 次且前置校验 `verify_code_snippet` 策略；同参工具调用第 3 次硬拦截，单工具受 `TOOL_TIMEOUTS` 熔断，审批 `Future` 上限 `300s`。
- **`L-15` 开源参考合规与协作落盘纪律**：AGPL、GPL 等参考项目仅借鉴架构思想，零代码与品牌照搬；核心孤立草稿（`plan_state.py`、`diagnostics.py` 溢写与 `permissions.py`）均已正式接入主循环（余留 `instructions.py` 与 `diagnose_code` 登记在第 11 节待接线）；严禁触碰保留端口 `8767` 或用户正式 `8765` 服务。
- **`L-16` 双端前端资产一致性约束（`KW-144`）**：凡修改 `frontend/` 脚本或样式，必须执行 `node mobile/scripts/sync_web.mjs` 同步至 `mobile/www/` 与 Android 资产目录，并经 `scripts/preflight.py` Layer 3B 校验全部 179 文件哈希零漂移。

---

## 8. 测试方法与真实测试代码解析

### 8.1 测试体系与设计思路

Agent Harness 涉及提示词装配、异步流式主循环、并发权限审批、磁盘字节回滚与离线跨端同步五个高耦合维度，项目通过五类相互补位的自动化测试锁死所有工程契约：

1. **脚本化 `ReplayCaptureProvider` 双线缆回放测试**：在不消耗真实云端费用的前提下，注入确定性多轮对话与工具调用剧本，直接捕获发往 OpenAI 与 Anthropic 适配器的完整 `ChatRequest`，对每轮 `static_prefix_sha256`、工具表排序与 `<plan_state_checkpoint>` 尾部挂载位置做逐字节断言。
2. **真文件系统 + 实时审批并发纵切测试**：在 `pytest` 提供的临时目录里创建含 UTF-8 BOM、CRLF 行尾、`.env`、私钥、`.git`、NTFS 备用数据流、符号链接及 Windows NTFS Junction 的真实项目树，驱动完整 `agent.run_turn()` 与 HTTP `/approve`、`/revert` 接口，验证写前硬盘零改动、TOCTOU 冲突拦截、字节级 SHA-256 无损还原与硬墙零绕过。
3. **跨进程 Node.js 真实执行对拍测试**：在 Python 测试中直接拉起真实 `node` 进程加载 [chat_view.js](../../frontend/js/chat_view.js) 的 `_stripPlanSummaryMarker` 与 `_decodePlanFromSummary` 原函数，与后端 `plan_state.embed_plan_in_summary()` 做端到端字节对拍。
4. **33 项离线确定性代理评测（`eval_suite.py`）**：内嵌隔离临时目录在 `1.5s` 内完整覆盖模式只读锁、白名单装配、工具上限、联网 SSRF、计划隐身与尾锚点、溢写保尾、白板去锁、忠实逻辑链与工程三档审批，直接作为 `scripts/preflight.py` Layer 2 门禁。
5. **防爆沙箱越权与四层全仓门禁**：专项测试 SymPy RCE 与 DoS、SQLite 内存授权器、Python 审计钩子、Node `--permission` 以及非回环 `403` 隔离，并由 `preflight.py` 统一校验全仓 510 项测试、179 份双端资源一致与双视口 Chromium 冒烟。

#### 常用测试执行命令

```powershell
# 1. 运行 Harness 与工程项目模式核心回归测试（严格隔离环境变量）
$env:KW_TESTING="1"; $env:NO_PROXY="127.0.0.1,localhost"
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_plan_state_and_spill.py backend\tests\test_project_mode_isolation_diff_and_rollback.py backend\tests\test_stepboard_synergy_and_code_cards.py backend\tests\test_audit1_harness_sandbox_and_api_integrity.py backend\tests\test_audit2_security_and_reliability.py backend\tests\test_arch_deepening_c3_to_c7.py backend\tests\test_five_ux_fixes_regression.py -q

# 2. 单独运行 33 项离线确定性代理评测（<1.5 秒）
$env:PYTHONPATH="backend"; backend\.venv\Scripts\python.exe -m app.harness.eval_suite

# 3. 日常快速只读门禁与完整四层总门禁
backend\.venv\Scripts\python.exe scripts\preflight.py --fast --check-only
backend\.venv\Scripts\python.exe scripts\preflight.py
```

#### 仓库现有回归测试文件对照表

| 测试文件 | 关键用例名 | 覆盖核心能力 |
|---|---|---|
| [test_plan_state_and_spill.py](../../backend/tests/test_plan_state_and_spill.py) | `test_slice1_plan_state_stealth_on_lt3_and_active_on_ge3_with_api`、`test_slice2_tail_checkpoint_anchor_and_static_prefix_sha256_zero_drift_across_progress_and_compact`、`test_slice3_plan_state_resume_across_checkpoints_and_cross_device_sync_bundle`、`test_slice4_oversized_tool_output_auto_spills_with_lossless_chunk_read_and_traversal_guard`、`test_slice5_readonly_teaching_modes_physically_block_all_write_disk_tools` 等 7 项 | `plan_state` 隐身与尾锚点、`static_prefix_sha256` 零漂移、检查点与跨端续跑、`spill_id` 溢写与穿越拦截、只读模式写盘及 v6 `memory` 写命令物理阻断、`eval_suite` 33 项与 Node 对拍 |
| [test_project_mode_isolation_diff_and_rollback.py](../../backend/tests/test_project_mode_isolation_diff_and_rollback.py) | `test_slice1_per_session_project_mode_isolation_and_zero_global_fallback`、`test_slice2_red_green_diff_staging_three_tier_approval_and_byte_exact_rollback`、`test_slice3_unbypassable_sensitive_path_hard_wall_even_under_allow_session`、`test_slice4_windows_junction_and_symlink_hard_wall_plus_eval_suite`、`test_slice5_ntfs_ads_and_command_hard_wall_plus_edit_tool_symmetry`、`test_slice6_uploaded_project_isolation_mode_switch_toctou_and_presets_compat` | 单会话隔离零全局回退、红绿差异三档审批加 BOM 与 CRLF 字节级撤回、`allow_session` 下硬墙（含 Junction、符号链接与 `:$DATA`）、上传隔离与 TOCTOU 复核 |
| [test_stepboard_synergy_and_code_cards.py](../../backend/tests/test_stepboard_synergy_and_code_cards.py) | 白板去 4 句锁与协奏、断流多帧 SVG 闭合、忠实逻辑链零幽灵节点、内嵌隔离 `<iframe sandbox="allow-scripts">` 零 `new Function`（7 项） | 分步白板多技能协奏、逻辑链防幻觉与浏览器端代码沙箱隔离 |
| [test_audit1_harness_sandbox_and_api_integrity.py](../../backend/tests/test_audit1_harness_sandbox_and_api_integrity.py) 与 [test_audit2_security_and_reliability.py](../../backend/tests/test_audit2_security_and_reliability.py) | SymPy RCE 与 DoS、SQL 与 Python 与 Node 防爆沙箱、PowerShell 子表达式与解释器通配符拦截、检查点与 Vault 墙 | 两轮安全审计全链路防逃逸与防注入加固 |
| [test_arch_deepening_c3_to_c7.py](../../backend/tests/test_arch_deepening_c3_to_c7.py) 与 [test_five_ux_fixes_regression.py](../../backend/tests/test_five_ux_fixes_regression.py) | `test_c5_logic_chain_get_is_strictly_read_only_and_put_persists`、`test_c5_japanese_assembler_branch_and_util_extract_topic`、`test_agent_persists_long_thinking_trace_and_thinking_ms` | 独立 `logic_chain.py` 只读契约、日语装配分支与 32K 思考轨迹持久化 |
| [test_clean_rag_and_v6_memory.py](../../backend/tests/test_clean_rag_and_v6_memory.py) 与 [test_sync_append_only_conflicts_and_remote_terminal.py](../../backend/tests/test_sync_append_only_conflicts_and_remote_terminal.py) | V6 记忆与习惯写前硬闸、AEAD 信封 `remote_code_check` 防爆沙箱与越权 `403` | `KW-094` 记忆越权阻断、配对远程沙箱与非授权 `403` 边界 |
| [test_harness.py](../../backend/tests/test_harness.py)、[test_harness_upgrades.py](../../backend/tests/test_harness_upgrades.py)、[test_context_architecture.py](../../backend/tests/test_context_architecture.py)、[test_plugins_and_e2e.py](../../backend/tests/test_plugins_and_e2e.py) 等 | ReAct 主循环、只读并发、步间插话、MCP `stdio`、双轮压缩前缀不变、代码反思上限、子会话深度 1、L1 至 L4 正交与技能老化 | 核心 Harness 基线全量回归 |

---

### 8.2 真实测试代码的分步推演（读完即可照写测试）

下文拆解两条真实核心测试，分别覆盖超长工具输出溢写保尾以及红绿差异审批加 BOM 与 CRLF 字节级无损撤回。

#### 真实测试 1：超长工具输出自动溢写、分段无损回读与目录穿越防护

对应测试：[backend/tests/test_plan_state_and_spill.py](../../backend/tests/test_plan_state_and_spill.py#L328-L409) 中的 `test_slice4_oversized_tool_output_auto_spills_with_lossless_chunk_read_and_traversal_guard()`。

**第 1 步：构造超过 20,000 字且头、中、尾带唯一哨兵标记的超大工具输出，验证保尾截断与隔离落盘**。测试注册一个临时探针工具 `_t15_huge_probe`，在第 0 行、第 160 行与最后一行分别埋下三个唯一标记。调用 `tools.execute()` 后立即验证四项契约：返回长度被压缩到原文一半以内、头标记与尾报错总结均完整保留（证明不断尾）、中段标记被安全省略、提取出的 `spill_id` 确实原封不动落盘在隔离目录 `config.data_dir() / "tool_outputs"` 下。

```python
def test_slice4_oversized_tool_output_auto_spills_with_lossless_chunk_read_and_traversal_guard(client):
    """Slice 4:
    - Oversized tool output automatically spills verbatim to KW_DATA/tool_outputs/<spill_id>.txt,
      returning bounded head+tail preview with `spill_id` (zero tail loss).
    - `read_tool_output(spill_id=...)`, `read_tool_spill(spill_id=...)`, and `GET /api/harness/tool-spills/{spill_id}`
      read arbitrary offset/limit chunks reconstructing 100% of original output.
    - Malicious path-traversal spill_ids are strictly rejected.
    """
    import re
    from app import config
    from app.harness import tools

    big_chunks = [f"LINE_{i:04d}: " + ("abcdef0123456789" * 4) for i in range(320)]
    big_chunks[0] = "SPILL_HEAD_0001_START"
    big_chunks[160] = "SPILL_MID_UNIQUE_7788_EXACT_PAYLOAD"
    big_chunks[-1] = "SPILL_TAIL_9999_ERROR_SUMMARY"
    full_payload = "\n".join(big_chunks)
    assert len(full_payload) > 20000

    async def _huge_tool(args, ctx):
        return full_payload

    tools._TOOLS["_t15_huge_probe"] = tools.Tool(
        tools.ToolSpec("_t15_huge_probe", "huge probe", {"type": "object", "properties": {}}),
        _huge_tool,
        category="eval",
    )
    try:
        tctx = tools.ToolContext(run_id="run_spill_t15")
        out = asyncio.run(tools.execute("_t15_huge_probe", {}, tctx))
        # Bounded head+tail preview preserving both head and tail error summary
        assert len(out) < len(full_payload) * 0.5
        assert "SPILL_HEAD_0001_START" in out
        assert "SPILL_TAIL_9999_ERROR_SUMMARY" in out
        assert "SPILL_MID_UNIQUE_7788_EXACT_PAYLOAD" not in out

        m_sid = re.search(r"spill_id=([a-zA-Z0-9_-]{4,64})", out)
        assert m_sid is not None, f"Missing spill_id in output: {out[:400]}"
        spill_id = m_sid.group(1)

        # Stored strictly inside isolated KW_DATA
        spill_file = (config.data_dir() / "tool_outputs" / f"{spill_id}.txt").resolve()
        assert spill_file.is_file()
        assert spill_file.read_text(encoding="utf-8") == full_payload
```

**第 2 步：循环分段无损重构全文，并用 5 类恶意穿越 ID 验证工具层与 HTTP 层双重拦截**。先确认 `read_tool_output` 与 `read_tool_spill` 均归属只读白名单；随后以 `limit=4000` 循环调用 `GET /api/harness/tool-spills/{spill_id}` 直到 `remaining <= 0`，断言拼回的字符串与 `full_payload` 一字不差，同时验证两个工具都能精确定位并读回中段哨兵。最后遍历 `../secrets`、`..\\config`、`sub/dir`、`a` 与含特殊字符的 5 类非法 ID，断言工具层返回标准错误码且 HTTP 接口一律返 `400` 或 `404`，并在 `finally` 中安全卸载临时探针工具。

```python
        # Read-only classification
        assert tools.is_read_only("read_tool_output") is True
        assert tools.is_read_only("read_tool_spill") is True

        # Lossless chunked reconstruction via HTTP API seam
        reconstructed = []
        offset = 0
        while True:
            r_ch = client.get(f"/api/harness/tool-spills/{spill_id}", params={"offset": offset, "limit": 4000})
            assert r_ch.status_code == 200
            data = r_ch.json()
            reconstructed.append(data["chunk"])
            if data["remaining"] <= 0:
                break
            offset = data["end"]
        assert "".join(reconstructed) == full_payload

        # Mid-offset read via read_tool_output(spill_id=...) and read_tool_spill(spill_id=...)
        mid_idx = full_payload.index("SPILL_MID_UNIQUE_7788_EXACT_PAYLOAD")
        via_rto = asyncio.run(
            tools.execute("read_tool_output", {"spill_id": spill_id, "offset": max(0, mid_idx - 20), "limit": 300}, tctx)
        )
        assert "SPILL_MID_UNIQUE_7788_EXACT_PAYLOAD" in via_rto

        via_rts = asyncio.run(
            tools.execute("read_tool_spill", {"spill_id": spill_id, "offset": max(0, mid_idx - 20), "limit": 120}, tctx)
        )
        assert "SPILL_MID_UNIQUE_7788_EXACT_PAYLOAD" in via_rts

        # Path traversal & invalid spill_id strictly rejected
        for bad_id in ("../secrets", "..\\config", "sub/dir", "a", "bad id!@#"):
            res_bad = asyncio.run(tools.execute("read_tool_spill", {"spill_id": bad_id, "offset": 0, "limit": 200}, tctx))
            assert "ERR_TOOL_SPILL_ID_INVALID" in res_bad or "ERR_TOOL_SPILL_NOT_FOUND" in res_bad
            r_http_bad = client.get(f"/api/harness/tool-spills/{bad_id}")
            assert r_http_bad.status_code in (400, 404)
    finally:
        tools._TOOLS.pop("_t15_huge_probe", None)
```

---

#### 真实测试 2：红绿差异写前零改盘、三档审批隔离与 BOM 加 CRLF 字节级撤回

对应测试：[backend/tests/test_project_mode_isolation_diff_and_rollback.py](../../backend/tests/test_project_mode_isolation_diff_and_rollback.py#L186-L356) 中的 `test_slice2_red_green_diff_staging_three_tier_approval_and_byte_exact_rollback()`。

**第 1 步：构造带 UTF-8 BOM 与 CRLF 行尾的真实源码文件，并搭建流式审批辅助器**。为了把字节级撤回逼到最苛刻的编码边界，测试刻意把 `\xef\xbb\xbf`（UTF-8 BOM）与 `\r\n`（Windows CRLF）写进 `src/calc.py` 并记住原始 SHA-256，同时创建两个并行工程会话 `sess_a` 与 `sess_c` 绑定同一目录以验证会话授权互不串味。辅助函数 `_run_edit_turn()` 通过 `/tool edit_project_file` 触发真实 `agent.run_turn()`，在捕获 `permission` SSE 帧的瞬间先运行前置断言回调，再模拟前端向 `/api/chat/runs/{run_id}/approve` 提交三档决策。

```python
def test_slice2_red_green_diff_staging_three_tier_approval_and_byte_exact_rollback(client, tmp_path):
    """Seam 3: Before approval disk is byte-unchanged; permission event carries red-green diff
    preview & rationale; Approve Once / Allow Session (strictly per-session) / Reject all work;
    one-click rollback restores exact pre-edit bytes (including BOM+CRLF and deleting new files).
    """
    import hashlib
    import json
    from app.harness import agent

    seed.seed()
    proj = tmp_path / "proj_diff_rollback"
    (proj / "src").mkdir(parents=True)
    calc_fp = proj / "src" / "calc.py"
    orig_bytes = b"\xef\xbb\xbfdef add(a, b):\r\n    return a - b  # bug\r\n"
    calc_fp.write_bytes(orig_bytes)
    orig_sha = hashlib.sha256(orig_bytes).hexdigest()

    sess_a = client.post("/api/chat/sessions", json={"title": "项目 A", "mode": "project"}).json()
    sess_c = client.post("/api/chat/sessions", json={"title": "项目 C", "mode": "project"}).json()
    assert client.put("/api/harness/project", json={"session_id": sess_a["id"], "root_path": str(proj)}).status_code == 200
    assert client.put("/api/harness/project", json={"session_id": sess_c["id"], "root_path": str(proj)}).status_code == 200

    def _run_edit_turn(sid: str, args_obj: dict, decision: str | None = None, on_perm=None) -> list[dict]:
        prompt = "/tool edit_project_file " + json.dumps(args_obj, ensure_ascii=False)

        async def _go():
            evs: list[dict] = []
            run_id = None
            async for ev in agent.run_turn(sid, prompt):
                evs.append(ev)
                if ev.get("type") == "run":
                    run_id = ev["run_id"]
                elif ev.get("type") == "permission":
                    if on_perm is not None:
                        on_perm(ev, run_id)
                    if decision is not None:
                        r_app = client.post(
                            f"/api/chat/runs/{run_id}/approve",
                            json={"call_id": ev["id"], "allow": decision != "reject", "decision": decision},
                        )
                        assert r_app.status_code == 200 and r_app.json()["ok"] is True
            return evs

        return asyncio.run(_go())
```

**第 2 步：依次验证 `reject` 零改盘与 `approve_once` 落盘后字节级无损还原且不扩大授权**。在 `reject` 分支的 `on_perm` 回调里，首先断言等待审批瞬间 `calc_fp.read_bytes() == orig_bytes`，并核对载荷携带 `reason`、增删行数、红绿 `del` 与 `add` 行类型以及三档 `decisions`；点拒绝后文件仍一字节未变。接着走 `approve_once` 分支，确认写入成功、检查点接口持久化可查询，调用 `POST /api/chat/runs/{run_once}/revert` 后断言文件字节流与原始 SHA-256 完全相等（BOM 与 CRLF 丝毫不损）；随后紧接再发一次编辑确认 `approve_once` 绝不会让下次写盘免审批。

```python
    # 2a. Reject -> zero disk mutations before & after
    seen_perm: list[dict] = []

    def _verify_before_reject(ev, _rid):
        seen_perm.append(ev)
        # Disk MUST remain byte-for-byte unchanged before user approval
        assert calc_fp.read_bytes() == orig_bytes
        pv = ev.get("preview") or {}
        assert pv.get("path") == "src/calc.py"
        assert pv.get("reason") == "修复加法符号写反的逻辑错误"
        assert pv.get("added_lines") == 1 and pv.get("removed_lines") == 1
        kinds = [ln["kind"] for ln in pv.get("diff_lines") or []]
        assert "del" in kinds and "add" in kinds
        assert ev.get("decisions") == ["approve_once", "allow_session", "reject"]

    evs_rej = _run_edit_turn(
        sess_a["id"],
        {
            "path": "src/calc.py",
            "target": "    return a - b  # bug",
            "replacement": "    return a + b",
            "reason": "修复加法符号写反的逻辑错误",
        },
        decision="reject",
        on_perm=_verify_before_reject,
    )
    assert len(seen_perm) == 1
    assert calc_fp.read_bytes() == orig_bytes
    assert "拒绝" in next(e for e in evs_rej if e["type"] == "tool_result")["result"]

    # 2b. Approve Once -> applies edit, persists checkpoint, byte-exact rollback restores BOM+CRLF
    evs_once = _run_edit_turn(
        sess_a["id"],
        {
            "path": "src/calc.py",
            "target": "    return a - b  # bug",
            "replacement": "    return a + b",
            "reason": "单次批准修复加法",
        },
        decision="approve_once",
        on_perm=lambda ev, _rid: assert_bytes_eq(calc_fp, orig_bytes),
    )
    run_once = next(e["run_id"] for e in evs_once if e["type"] == "run")
    assert b"return a + b" in calc_fp.read_bytes()
    cp_ev = next((e for e in evs_once if e["type"] == "run_checkpoints"), None)
    assert cp_ev is not None and cp_ev["items"][0]["display_path"] == "src/calc.py"

    # Session checkpoints endpoint persists across reloads
    sess_cps = client.get(f"/api/chat/sessions/{sess_a['id']}/checkpoints").json()
    assert run_once in sess_cps["by_run"]
    assert sess_cps["by_run"][run_once][0]["reverted"] is False

    # Byte-exact rollback
    rev_once = client.post(f"/api/chat/runs/{run_once}/revert").json()
    assert rev_once["ok"] is True
    assert "src/calc.py" in rev_once["restored"]
    restored_bytes = calc_fp.read_bytes()
    assert restored_bytes == orig_bytes
    assert hashlib.sha256(restored_bytes).hexdigest() == orig_sha

    # Approve Once MUST NOT auto-approve the next edit in Session A
    evs_still_ask = _run_edit_turn(
        sess_a["id"],
        {
            "path": "src/calc.py",
            "target": "    return a - b  # bug",
            "replacement": "    return a + b",
            "reason": "确认批准一次不会自动放行下次",
        },
        decision="reject",
    )
    assert any(e["type"] == "permission" for e in evs_still_ask)
    assert calc_fp.read_bytes() == orig_bytes
```

**第 3 步：验证新建文件撤回清除、本场免重复确认生效且严守单会话隔离不泄漏至并行会话 C**。在 `sess_a` 新建 `src/helper.py` 并选 `allow_session`，断言撤回后新文件从磁盘彻底删除；紧接着在 `sess_a` 再次修改 `src/calc.py` 确认免弹审批卡但依然支持撤回；最后在并行绑定同一目录的 `sess_c` 发起修改，断言依然弹出 `permission` 审批卡，以硬证据证明 `allow_session` 绝不跨会话泄漏。

```python
    # 2c. Allow Session on new file -> deletes cleanly on rollback, auto-approves Session A, NEVER leaks to Session C
    helper_fp = proj / "src" / "helper.py"
    evs_allow_sess = _run_edit_turn(
        sess_a["id"],
        {
            "path": "src/helper.py",
            "content": "def mul(a, b):\n    return a * b\n",
            "reason": "新建乘法辅助模块",
        },
        decision="allow_session",
        on_perm=lambda ev, _rid: assert_not_exists(helper_fp),
    )
    run_new = next(e["run_id"] for e in evs_allow_sess if e["type"] == "run")
    assert helper_fp.is_file() and "def mul" in helper_fp.read_text(encoding="utf-8")

    # Rollback newly created file cleanly removes it from disk
    rev_new = client.post(f"/api/chat/runs/{run_new}/revert").json()
    assert rev_new["ok"] is True
    assert "src/helper.py" in rev_new["deleted"]
    assert not helper_fp.exists()

    # Subsequent edit in Session A is auto-approved (0 permission prompt) and still rollbackable
    evs_auto_a = _run_edit_turn(
        sess_a["id"],
        {
            "path": "src/calc.py",
            "target": "    return a - b  # bug",
            "replacement": "    return a + b",
            "reason": "本场免重复确认自动写盘",
        },
        decision=None,
    )
    assert not any(e["type"] == "permission" for e in evs_auto_a)
    assert b"return a + b" in calc_fp.read_bytes()
    run_auto = next(e["run_id"] for e in evs_auto_a if e["type"] == "run")
    assert client.post(f"/api/chat/runs/{run_auto}/revert").json()["ok"] is True
    assert calc_fp.read_bytes() == orig_bytes

    # Parallel Project Mode Session C MUST STILL require approval (zero cross-session leak!)
    evs_c = _run_edit_turn(
        sess_c["id"],
        {
            "path": "src/calc.py",
            "target": "    return a - b  # bug",
            "replacement": "    return a + b",
            "reason": "验证会话 C 未受会话 A 授权影响",
        },
        decision="reject",
    )
    assert any(e["type"] == "permission" for e in evs_c)
    assert calc_fp.read_bytes() == orig_bytes
```

#### 增量护栏规划新增的回归用例（对应第 11 节未接线 P1 项）

1. **`test_instructions_discovery_order_truncation_and_symlink_escape`**：在临时目录放置 7 个分层规则文件与 1 个越界符号链接，验证接入 `D.1` 后按序拼接、忽略越界链接、子规则最多读 6 个且总字数不超过 `1600` 并冻结进前缀。
2. **`test_post_edit_lsp_lite_diagnoses_syntax_errors`**：分别写入缺冒号 `.py`、非法 `.json` 与漏闭合花括号的 `.cpp`，验证接入 `D.2` `diagnose_code()` 后自动附回精确行列提示且合法代码零告警。
3. **`test_graceful_wrap_up_and_three_pattern_loop_brake`**：脚本化模拟到达末步 `max_steps - 1` 仍欲调工具、同工具连续报错 3 次以及 `A -> B -> A -> B` 乒乓循环，验证接入 `D.3` 后优雅收尾与中断死循环。
4. **`test_harness_doctor_and_session_diagnostics_endpoints`**：调用规划中的 `GET /api/harness/doctor` 与单会话诊断接口，断言返回运行时组件体检项、缓存命中率与工具耗时均值。

---

### 8.3 人工验收、故障注入与排查技巧

#### 桌面端与手机端核心手测步骤

在桌面端（`1440×900` 或 `1280×800`）验收时，应依次核对四项主流程：发送日常单问确认零工程控件与零步骤条，切换至费曼模式要求新建笔记确认触发模式锁，随后发起 4 步复杂任务确认顶部浮现折叠进度条且刷新与压缩后延续；同时勾选分步白板与代码讲解确认单流并排呈现闭合白板、长推导与可展开代码题卡；开启单会话工程模式绑定目录并新建普通会话 B 对照确认零共享，发起修改确认弹出红绿差异卡、批准落盘与底部一键撤回恢复原貌，且读 `.env` 与切回 `tutor` 改盘均被拦截；最后进入开发者实验室检验三层扩展工坊、MCP 探测与脱敏 Header，整页零横向溢出。

在手机端（`390×844` 或 `360×780`）验收时，重点验证三项体验：通过输入栏加号菜单打开工程弹窗，确认原生桌面选文件夹按钮自动隐藏、主按钮显示导入源码文件、顶部步骤条单行折叠且零横向滚动条；离线态展开内嵌代码题卡直跑轻量 JS 并对非 JS 提示回连电脑，扫码配对后通过加密信封调用电脑防爆沙箱验算 Python 或 SQL；窄屏触发红绿差异确认卡与撤回胶囊时按钮热区高度不低于 `44px` 且文字无溢出。

#### 常见边界与故障注入对照

| 场景类别 | 模拟注入方法 | 预期系统表现 |
|---|---|---|
| **空数据冷启动** | 新建空临时目录后立即调逻辑链、项目列表与追踪接口 | 返回清晰中文空态，零 500 报错、零幽灵逻辑链或假项目 |
| **超大数据与长输出** | 绑定超过 `1500` 文件含 `node_modules` 的项目；工具返回超过 `5000` Tokens 日志 | 自动跳过噪声目录按 `1200` 文件截断标 `truncated=True`；单文件超 `512KB` 安全截断；超 `2400` Token 自动溢写保尾 |
| **断网与上游超时** | 断网或模型地址指黑洞端口 | 首包前按 `0.55s`、`1.35s` 重试并安全降级，全失败推 `error(retryable=True)`；联网工具 `18s` 内熔断 |
| **密钥失效（401）** | 配置无效密钥发起对话 | 判定非瞬态故障立即中止零无效重试并提示核对模型密钥 |
| **并发只读与并发写** | 单轮触发 3 个只读工具，或双标签页同时写同一会话 | 3 个只读工具经 `asyncio.gather` 并行；SQLite WAL 与 `busy_timeout=5000` 防锁表；写工具串行并保首态快照 |
| **权限否决与非回环 403** | 非回环 IP 请求 `/code/check`、`/hooks`、`/tools/*/run`、`/mcp-servers`、`/project/pick` | 全部返回 HTTP `403`；工具策略为 `deny` 或用户拒批时零落地 |
| **三语切换与减少动效** | 切换 `zh-CN`、`en`、`ja` 并开启 `prefers-reduced-motion: reduce` | 静态提示、技能目录与切换公告同步切语种；弹窗与折叠区瞬时切换无持续动画 |

#### 现场排障常用检查点

1. **快捷接口与离线评测**：通过 `POST /api/system/harness/eval`（`{"live": false}`）秒级跑完 33 项离线确定性评测；通过 `GET /api/harness/traces?session_id=<sid>&limit=100` 排查工具、钩子与模型耗时；通过 `/api/harness/tool-spills/<spill_id>` 查看溢写全文；通过 `/api/chat/sessions/<sid>/checkpoints`、`/plan`、`/logic-chain` 与 `/context` 逐层检查快照、进度、只读逻辑链与上下文装配；启动后端后访问 `/docs` 查看全部 305 条 OpenAPI 路由。
2. **离线双线缆回放**：使用 [replay.py](../../backend/app/harness/replay.py) 的 `replay_recorded_session()` 无损比对 OpenAI 与 Anthropic 静态前缀、工具排序及压缩锚点位置，零真实 Token 消耗。
3. **浏览器开发者工具**：在 Network 筛选 `/send` EventStream 帧核对 `context`、`plan_state`、`skills_active`、`tool_call`、`permission`（含 `diff_lines`）、`tool_result`、`run_checkpoints`、`usage`（含 `static_prefix_sha256`）与 `done` 完整时序；在 Console 查 `kw_local_project_cache_v2:` 检查手机离线暂存，并借 `boot_guard.js` 导出脱敏异常日志。
4. **隔离复现环境**：使用 `KW_TESTING=1`、`NO_PROXY=127.0.0.1,localhost`、临时 `KW_DATA` 与 `KW_VAULT` 及 `18765` 以上高位端口拉起临时实例，测完即清，零污染用户正式数据与 `8765` 服务。

---

## 9. 参考项目与借鉴思路

| 名称 | 类型 | 公开链接 | 具体借鉴点 | 对应本方案章节 |
|---|---|---|---|---|
| **Model Context Protocol（MCP）** | 标准协议与仓库 | https://github.com/modelcontextprotocol/modelcontextprotocol 与 https://modelcontextprotocol.io | JSON-RPC 2.0 握手、Streamable HTTP SSE 与 Stdio 行协议、工具 Schema 发现与统一调用契约 | 3.6、第 5 节、第 7 节（`L-09`、`L-11`） |
| **Agent Skills（`agentskills.io`）** | 开放规范与仓库 | https://github.com/agentskills/agentskills | `skills/<id>/SKILL.md` YAML frontmatter 目录格式与发现、激活、执行三级渐进披露机制 | 3.2、第 6 节 |
| **OpenCode（`anomalyco/opencode`）** | 开源项目 | https://github.com/anomalyco/opencode | `build` 与 `plan` 模式权限分层、参数级通配符 `allow`、`ask`、`deny` 规则评估与工具审批工作流 | 3.1、3.8、第 7 节（`L-08`） |
| **Aider（`Aider-AI/aider`）** | 开源项目 | https://github.com/Aider-AI/aider | 紧凑项目文件映射、精确局部替换编辑格式、错配反馈自修与每次改盘自动留回滚点 | 3.4、3.7、3.8 |
| **Inspect AI（`UKGovernmentBEIS/inspect_ai`）** | 开源评测框架 | https://github.com/UKGovernmentBEIS/inspect_ai | 代码优先的确定性 Agent 评测任务定义、多步轨迹日志录制检查、步数与时间上限及沙箱隔离范式 | 3.8、8.1、8.3 |
| **Anthropic Engineering 代理与上下文指南** | 标杆工程文档 | https://www.anthropic.com/engineering/building-effective-agents 与 https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents | 按需选择确定性工作流与自治循环；上下文工程四大支柱（规则文件、按需工具发现、压缩与子代理隔离）及防上下文腐化 | 第 2 节、3.1、3.2、3.5、3.8 |
| **Monaco Diff Editor Playground** | 交互演示站 | https://microsoft.github.io/monaco-editor/playground.html#creating-the-diffeditor-hello-diff-world | 本地源码修改的内联红绿 Diff 视觉呈现、双行号锚定与修改前后对照交互参考 | 2.4、3.7、4.2 |
| **ReAct（ICLR 2023）** | 标准论文 | https://arxiv.org/abs/2210.03629 | 推理、工具动作与观察交替闭环，通过外部事实检索与沙箱验算抑制纯语言推理幻觉 | 第 2 节、3.3 |

---

## 10. 历史问题与踩坑复盘

本模块历史故障与架构教训完整归档于 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md)，核心关联复盘如下表所示：

| 问题编号 | 历史故障摘要 | 当前核验状态 | 工程教训与长效防护 |
|---|---|---|---|
| `KW-088` | 早期缺多模态上传且工坊 CRUD 使用浏览器原生 `prompt()` | 已修复 | 统一页面内联表单与附件上传接口，静态检查拦截 `window.prompt(` |
| `KW-089` | 协议全量暴露烧 Token、正则误触发及部分模式裁剪与触发词缝隙 | 部分修复 | 锁定 `hybrid_bc` 为默认协议并建 4 协议乘 5 模式工具快照单测；待收口可选字段合规与 `assembler` 协议读取 |
| `KW-090` | 核心升级期发生 `delegate_subsession` 误拦、`checkpoints` 键名错读及评测未剥 `<think>` | 已修复 | 内部返回体统一明确键名，全部消费模型输出的评测与后处理强制先调 `strip_thinking` |
| `KW-091` | MCP 工具名含冒号被云厂商拒收、`stdio` 继承宿主全量环境变量、每次调用重建连接 | 部分修复 | 适配层映射 `mcp__sid__tool` 与 `stdio` 环境变量剥离已验证；待补 MCP 长连接会话池 |
| `KW-092` | 工坊 Layer 2 沙箱试跑验证曾为纯前端硬编码假通过 | 已修复 | [studio_harness_panel.js](../../frontend/js/studio_harness_panel.js#L171-L397) 正式对接 `POST /api/harness/plugins/validate` 并诚实标注仅执行规则静态校验 |
| `KW-093` | 缺少本地代码项目直接读取与边做边教协同工作流 | 已修复 | 升级为单会话 `mode=='project'` 物理隔离、红绿差异三档审批、TOCTOU 复核、字节级撤回与敏感路径硬墙 |
| `KW-094` | 真模型对抗暴露 `adapt_teaching_habit` 不可发现，且 `memory` 工具成为绕过锁定与 L1 模式的后门 | 已修复 | `adapt_teaching_habit`、V6 与 V2 `memory`、`V6Hybrid.ingest()`、`V3.call_tool()`、`calibrate_learning_habits()` 与 `permissions.py` 全链路落地代码级写前拦截硬闸 |
| `KW-095` | Harness 工程缺口（丢尾截断、无写后语法自检、末步断尾、死循环单一、粗粒度权限、`plan_state` 未接） | 核心已修复 | `plan_state.py` 末尾锚点、`diagnostics.spill_if_large`、`permissions.evaluate_permission` 四层硬墙与 `eval_suite` 33 项均已接入主循环；余留项归入第 11 节增量 P1 |
| `KW-061`、`KW-062`、`KW-063` | 压缩破坏 KV 缓存、动态签名误清空次轮上下文、Anthropic 多步工具漂移 | 已修复 | 静态前缀会话级冻结（附 `static_prefix_sha256` 校验），压缩摘要与计划锚点全移至动态尾部，常驻 CI 断言零漂移 |
| `KW-084` 与 `KW-087` | 思考预算耗尽 `max_tokens` 腰斩白板围栏；单轮隐式调用过多且缺预算熔断 | 已修复 | 单白板余量不低于 `16384`、协同不低于 `20480` 且自动闭合断流 SVG；预算收口至 `GET` 与 `PUT /api/system/budget` |
| `KW-165` 与 `KW-167` | 局域网敏感接口无鉴权、自动代码复检绕过策略与私密隔离 | 已修复 | `main.py` 默认拒绝非回环直连返回 `403`；配对手机仅经 AEAD 加密信封调用防爆隔离沙箱 |
| `KW-181` | 未等确认抢跑落盘 4 个未接入草稿文件 | 核心已收口 | `plan_state.py`、`diagnostics.py` 溢写与 `permissions.py` 已全部接入主循环并通过 33 项评测；仅 `instructions.py` 与 `diagnose_code` 留作轻量增量项 |

---

## 11. 计划与实码差异及后续待办

### 11.1 2026-12-14 已收口校准记录

| 收口维度 | 历史差异 | 2026-12-14 实码收口结果 | 核验依据 |
|---|---|---|---|
| **计划状态机 `plan_state.py`（ADR 0006）** | 独立未导入，与旧文档归属冲突 | 正式接入 `agent.py`（末尾 `<plan_state_checkpoint>` 锚点使 `static_prefix_sha256` 零漂移）、5 个 REST 接口、`run_checkpoints(kind='plan_state')` 隔离、跨端同步与前端折叠条 | `test_plan_state_and_spill.py` 7 项、`eval_suite` 用例 19 至 23 |
| **超长工具输出溢写（`spill_id`）** | `tools.py` 硬截断丢尾部异常栈 | `_finalize_tool_output()` 接入 `diagnostics.spill_if_large()`，新增 `read_tool_spill`、HTTP 分片端点与目录穿越防护 | `test_plan_state_and_spill.py` Slice 4、`eval_suite` 用例 24 至 25 |
| **单会话工程隔离、红绿差异审批与字节级撤回（ADR 0003）** | 全局共享工作区、缺红绿差异预览与 `.git` 及 ADS 防护 | 迁入 `sessions.settings.project_workspace`（`mode=='project'` 单一真源，零全局回退），上传隔离于 `project_uploads/<sid>/`；红绿 Diff 三档审批加 TOCTOU 复核及 BOM 与 CRLF 字节级撤回；不可绕过硬墙覆盖全部敏感凭证、目录链接与危险命令 | `test_project_mode_isolation_diff_and_rollback.py` 6 项、`test_audit2_security_and_reliability.py`、`eval_suite` 用例 31 至 33 |
| **分步白板去锁协奏、忠实逻辑链与隔离代码卡** | 白板 4 句锁互斥、2 字撞词冒幽灵节点、同源 `new Function` | 清除 4 句锁并加协奏指令与余量及 SVG 闭合；架构深化 C5 独立抽离 [logic_chain.py](../../backend/app/harness/logic_chain.py) 且 `GET` 严格只读；`code_ide.js` 改用 `<iframe sandbox="allow-scripts">` 加 Blob Worker | `test_stepboard_synergy_and_code_cards.py` 7 项、C5 回归、`eval_suite` 用例 28 至 29 |
| **只读物理写锁、`KW-094` 记忆硬闸、`media` 纳管与日语分支** | `media.py` 旁路、`memory` 绕过锁定、写锁不全 | `media/lessons.py` 纳入 `assembler.build_scenario_prompt()` 并新增 `ja` 分支；只读模式物理阻断全写盘与 v6 `memory` 写命令；`KW-094` 全链路代码硬闸闭环 | `test_clean_rag_and_v6_memory.py`、Slice 5、C5 回归 |
| **32K 思考留存与 `KW-092` 去假沙箱** | 思考过程截断丢耗时；Layer 2 假通过 | `agent.py` 持久化 32K 思考轨迹与 `thinking_ms`；Layer 2 接入 `POST /api/harness/plugins/validate` 并诚实标注静态校验 | `test_five_ux_fixes_regression.py`、`studio_harness_panel.js` |
| **配对 AEAD 防爆远控沙箱与两轮安全加固** | 非回环缺远控沙箱隔离、SymPy 与 SQL 待加固 | `main.py` 默认拒绝非回环直连返 `403`；配对手机经加密信封调用 4 语言防爆沙箱；SymPy DoS 与 RCE 及检查点墙全量加固 | 远控终端测试与两轮安全审计测试全绿 |
| **`eval_suite` 扩充至 33 项与双端资产归零** | 18 项离线评测、7 份前端资产漂移 | 离线评测扩至 33 项全绿纳入 `preflight.py` Layer 2；179 份双端资源哈希零漂移 | 四层总门禁全绿（63 文件 510 项测试） |

### 11.2 跨文档唯一权威口径（2026-12-14 实码锁定）

| 对齐主题 | 唯一权威口径 |
|---|---|
| **`plan_state.py` 锚点与显隐规则** | 少于 3 步轻巧问答保持完全隐身（`active=False`、零锚点开销）；满 3 步激活顶部折叠条，仅以 `format_plan_tail_anchor()` 挂载于动态尾部 `<plan_state_checkpoint>`，保障 `static_prefix_sha256` 零偏移并支持跨端续跑 |
| **`eval_suite.py` 用例规模** | 实码为 `33` 项离线确定性用例（全绿且耗时小于 `1.5s`）加 `2` 项真模型用例（共 35 项），由 `scripts/preflight.py` Layer 2 强制门控 |
| **工程工作区作用域** | 以 `session.mode == "project"` 为唯一权威真源存于 `sessions.settings.project_workspace`（零全局回退），红绿差异三档审批加 TOCTOU SHA-256 复核、字节级撤回与敏感路径不可绕过硬墙 |
| **配对远控防爆沙箱边界** | 未认证非回环请求及沙箱外本机命令一律 HTTP `403`；已配对手机通过 `POST /api/sync/envelope`（`action="remote_code_check"`）在受限 4 语言防爆隔离沙箱内代跑 |
| **`hybrid_bc` 工具数上限** | 基础协议核心工具不超过 `10` 项，日常学习态含记忆工具总常驻少于 `12` 项；单会话开启 `project` 模式时按需升热 3 至 5 项项目工具 |
| **双端前端资产一致性** | 每次前端改动经 `node mobile/scripts/sync_web.mjs` 同步并由 `scripts/preflight.py` Layer 3B 校验全部 `179` 份文件哈希零漂移 |

### 11.3 当前剩余待办清单（仅保留未闭环项）

| 优先级 | 编号 | 待办事项 | 涉及文件 | 可测量验收标准 |
|---|---|---|---|---|
| **P1 增量深化** | `P1-1` | 接入 `D.1` [instructions.py](../../backend/app/harness/instructions.py) 分层规则发现至 `context.py` 冻结前缀（含 `GET /api/harness/instructions`）与 `D.2` `diagnostics.diagnose_code()` 写后即时语法诊断至 `edit_project_file` 与 `write_practice_file` | [instructions.py](../../backend/app/harness/instructions.py)、[diagnostics.py](../../backend/app/harness/diagnostics.py)、[context.py](../../backend/app/harness/context.py)、[tools.py](../../backend/app/harness/tools.py)、[api/harness.py](../../backend/app/api/harness.py) | `test_instructions_discovery_order_truncation_and_symlink_escape` 与 `test_post_edit_lsp_lite_diagnoses_syntax_errors` 全绿 |
| **P1 增量深化** | `P1-2` | 补齐 `D.3`（末步 `step == max_steps - 1` 剥离 `tools` 优雅收尾、同工具连续报错 3 次与乒乓循环三模式刹车）、`D.4` `GET` 与 `PUT /api/harness/permission-rules` 持久化规则 UI 与 `D.5` `GET /api/harness/doctor` 及单会话诊断端点 | [agent.py](../../backend/app/harness/agent.py)、[api/harness.py](../../backend/app/api/harness.py)、[api/chat.py](../../backend/app/api/chat.py)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js) | `test_graceful_wrap_up_and_three_pattern_loop_brake` 与 `test_harness_doctor_and_session_diagnostics_endpoints` 全绿 |
| **P1 边角收口** | `P1-3` | 补齐 `max_steps` 前后端 `1` 至 `16` 强钳位、将遗留 [studio_harness_panel.js](../../frontend/js/studio_harness_panel.js#L1608) 预算表单统一改调 `PUT /api/system/budget`（对齐 `context_budget: 16000`）、在 `assembler.SCENARIO_SPECS` 显式注册 `tutor`、`feynman`、`reading` 消除回退 `chat` 并校验 `_strict_schema` 可选字段合规 | [seed.py](../../backend/app/harness/seed.py)、[assembler.py](../../backend/app/harness/assembler.py)、[protocol.py](../../backend/app/harness/protocol.py)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js) | `max_steps` 越界自动钳位 `1..16`；`SCENARIO_SPECS` 全场景显式命中；预算双入口同源无回退值漂移 |
| **P2 Phase 5 按需** | `P2-1` | 为 MCP `stdio` 连接引入轻量进程复用池与空闲回收机制，降低高频多步调用握手延迟（`KW-091` 剩余优化） | [mcp_client.py](../../backend/app/harness/mcp_client.py) | 同一 `stdio` 服务器连续 2 次调用第 2 次免重复握手，延迟下降不少于 50%，空闲自动回收无僵尸进程 |
| **P2 Phase 5 按需** | `P2-2` | Phase 5 按需落地 `D.7` `ask_user_question` 回合内结构化澄清与 `D.8` `subagents.py` 并行专家子代理（硬限 `max_depth=1`）及任务取消接口 | [agent.py](../../backend/app/harness/agent.py)、`backend/app/harness/subagents.py`（规划新建）、[api/harness.py](../../backend/app/api/harness.py) | 并发 3 个隔离角色子会话耗时小于串行 60%，支持取消且 `max_depth=1` 嵌套测试拦截率 100% |
