# 专项子方案 09：模型服务、任务路由与 Token 预算控制设计

| 文档属性 | 内容说明 |
|---|---|
| **隶属总框架** | [知络总架构与板块规划书](../总架构与板块规划书.md)（v6.0） |
| **分工定位** | 负责多厂商大模型协议适配、桌面与移动端硬件级密钥隔离（系统钥匙串、Windows DPAPI 带元数据缓存与 Android `minSdk 23+` Keystore）、24 家预置平台接入与失效关闭式 SSRF 模型发现、一键账号验活、11 类前后台任务路由、后台本地模型绝对禁用锁、双轨 Token 预算闸门（包月配额与可编辑按量参考价表）、全局 `rollover_hour=0` 逻辑日切及内容隔离与 `airgapped_offline` 双独立开关 |
| **当前状态** | `[核心已落地]`（后端 3 类协议适配、架构深化 C4 抽离 `providers/budget.py` 与 `providers/secrets.py`、硬件级 `keyring` 与 Windows DPAPI 零明文 `secrets.json`、Android `minSdkVersion 23` 与 `SecretVaultCodec.java` 零 `b64:` 降级、失效关闭式 SSRF 与 `allow_lan_services` 及 `allow_lan_ollama` 显式开关、私密目录与 `airgapped_offline` 双独立锁、云端优先首屏引导与诚实演示态、一键批量验活、双轨预算闸门与 20 项可改参考价表、`memory` 与 `embed` 与 `rerank` 全口径计费、统一 `rollover_hour=0` 逻辑日切、后台本地模型绝对禁用锁、11 槽路由前端分工表、Anthropic `thinking_delta` 透传、降级按实际服务模型计费以及双端 179 文件零漂移均已落地；仅留工单 26 人工真机发布签收及少量体验细化项，详见第 11 节） |
| **后端核心代码** | [registry.py](../../backend/app/providers/registry.py)、[budget.py](../../backend/app/providers/budget.py)、[secrets.py](../../backend/app/providers/secrets.py)、[base.py](../../backend/app/providers/base.py)、[openai_compat.py](../../backend/app/providers/openai_compat.py)、[anthropic.py](../../backend/app/providers/anthropic.py)、[mock.py](../../backend/app/providers/mock.py)、[config.py](../../backend/app/config.py)、[net_guard.py](../../backend/app/net_guard.py)、[api/system.py](../../backend/app/api/system.py)、[seed.py](../../backend/app/harness/seed.py)、[main.py](../../backend/app/main.py)、[agent.py](../../backend/app/harness/agent.py)、[context.py](../../backend/app/harness/context.py) |
| **前端核心代码** | [studio_models_panel.js](../../frontend/js/studio_models_panel.js)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)、[onboarding_goals.js](../../frontend/js/onboarding_goals.js)、[mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js)、[reasoning_context_panel.js](../../frontend/js/reasoning_context_panel.js)、[chat_view.js](../../frontend/js/chat_view.js)、[MainActivity.java](../../mobile/android/app/src/main/java/ai/knowweave/app/MainActivity.java)、[SecretVaultCodec.java](../../mobile/android/app/src/main/java/ai/knowweave/app/SecretVaultCodec.java)、[network_security_config.xml](../../mobile/android/app/src/main/res/xml/network_security_config.xml)、[variables.gradle](../../mobile/android/variables.gradle) |
| **最后核验日期** | 2026-12-14（对照实码与 `scripts/preflight.py` 全量四层门禁核验：后端含 100 个 Python 文件与 305 条路由，数据库 52 张表且迁移版本为 4，前端 47 个 ESM 模块，63 个测试文件共 510 项用例与 33 项离线评测全绿，179 份双端静态资源哈希零漂移；工单 05、06 及架构深化 C4 与两轮安全审计均已收口，工单 26 为待人工签收状态） |
| **关联子方案** | [06 记忆与上下文](./06_记忆系统与上下文工程设计.md)、[07 知识库与 RAG](./07_知识库选择、零Token路由与可信RAG设计.md)、[08 联网搜索](./08_联网搜索与网页内容抓取引擎设计.md)、[10 Harness 内核](./10_Agent_Harness工程内核与项目实战设计.md)、[17 多客户端架构](./17_多客户端适配与多端口运行架构设计.md)、[18 跨设备同步](./18_跨设备加密同步与备份还原设计.md)、[19 全站参数字典](./19_全站可调参数总字典与场景调优手册.md)、[20 安全与质量门禁](./20_安全隐私纵深、测试评测与工程质量门禁设计.md)、[21 问题全量汇总](./21_项目问题与错误全量汇总.md) |

---

## 1. 目标与验收效果

大模型是整个学习系统的算力中枢，但在真实使用中往往面临四重工程难题：第一，厂商协议繁多且模型 ID 迭代极快，写死推荐清单极易开箱报错；第二，国内高性价比包月套餐（Token Plan 与 Coding Plan）与按量计费长期并存，若只用单一美元预算管控，包月用户会看到虚构账单，按量用户则可能因初始单价为零或漏算记忆、嵌入与重排而预算失控；第三，在未获授权的情况下若后台任务私自拉起本机 Ollama，会瞬间打满轻薄本处理器与风扇；第四，桌面端与手机端均需保管高价值 API 密钥，任何明文落盘或跨源探测泄露都会带来严重安全事故。为此，本方案采用统一抽象句柄、三层前置守卫与分端硬件级密钥隔离架构，将路由解析、双轨预算熔断、后台本地模型绝对禁用锁、多协议流式降级与 KV 提示词缓存稳定性收敛为可观测、可测试的深模块。

围绕上述目标，本模块确立以下 5 项可量化验收指标：

1. **零门槛冷启动引导、一键验活与零写死清单**：未配置真实密钥前以诚实标注离线演示模式的零报错体验开放全部七大一级页面，首屏引导优先面向云端强模型与包月套餐；内置 24 家已验证官方预置（国内 13 家拆开按量与套餐通道、国外 10 家与本机端侧离线 1 家），全部预置满足 `model=""` 且 `consoleUrl !== baseUrl`；支持 `POST /api/system/models/discover`（14s 超时）实时拉取目录与 `POST /api/system/models/health-check` 并发一键验活（精准检出 `401` 与 `403` 失效密钥），单组 API 支持批量改密、改址与级联删除。
2. **双轨预算闸门、全口径计费与后台本地模型绝对禁用锁（ADR 0005）**：通过 `task_routes` 表管理 11 类任务槽位；经 [budget.py](../../backend/app/providers/budget.py) 与 `DualTrackBudgetConfigSchema`（`GET` 与 `PUT /api/system/budget`）实行分轨控制，包月、免费与本地轨（`quota`）按每日调用次数与 Token 配额进度条管控（`show_usd=False`，绝不造假美元账），按量轨（`payg`）自动匹配 20 项可编辑 `DEFAULT_REFERENCE_PRICING` 参考价目表按金额红线熔断；将 `memory`（含 `mem_*` V6 记忆）、`embed`、`rerank` 全额计入消费并统一按全局 `config.logical_today()`（默认 `rollover_hour=0`）精准日切；未显式将后台任务路由至本地模型时，经 `check_local_model_lock()` 绝对锁死零本地 Ollama 唤醒，同时保障前台主对话连续可用。
3. **高可用容错与低延迟缓存**：首包前遇到 `408`、`429`、`5xx`、超时或断连时，按 `(0.55s, 1.35s)` 抖动重试最多 2 次并自动切换最多 2 个真实备选模型（推送 `ERR_MODEL_FALLBACK_SWITCHED`，切入前复核预算、本地锁与 SSRF，并按实际服务模型单价计费）；一旦已吐出任意正文或工具调用则维持单次流语义，杜绝重复拼接。静态前缀冻结（附 `static_prefix_sha256` 校验）配合 Anthropic 三断点缓存或 OpenAI `prompt_cache_key` 使多轮缓存命中率达 75% 至 85%，同时完整透传 OpenAI `reasoning_content` 与 `reasoning` 以及 Anthropic `thinking_delta` 推理流，持久化长达 `32,000` 字思考轨迹与 `thinking_ms`。
4. **硬件级密钥安全、隐私双独立锁与失效关闭式 SSRF（ADR 0001）**：桌面端由 [secrets.py](../../backend/app/providers/secrets.py) 优先写入系统钥匙串（服务名 `knowweave`），不可用时在 Windows 上走 `CryptProtectData` DPAPI 硬件加密（`secrets.dpapi`，带 `(path, mtime_ns, size)` 进程内缓存且损坏失效关闭），非 Windows 或 `KW_TESTING=1` 下仅驻留会话内存并自动迁移销毁历史明文 `secrets.json`；Android 端固定 `minSdkVersion = 23` 并经 [SecretVaultCodec.java](../../mobile/android/app/src/main/java/ai/knowweave/app/SecretVaultCodec.java) 强制 `AndroidKeyStore` `AES/GCM/NoPadding`（零 `b64:` 降级）与分域 [network_security_config.xml](../../mobile/android/app/src/main/res/xml/network_security_config.xml)；独立拆分 `private_vault_enabled` 与 `airgapped_offline` 双隐私锁；模型发现、运行态与重排全部经 [net_guard.py](../../backend/app/net_guard.py) 执行失效关闭式 SSRF 校验，仅在开启 `allow_lan_services` 或 `allow_lan_ollama` 后放行受控局域网与本机模型端口。
5. **移动端离线直连与双端路由协同**：手机端配置直连云模型或本机 GGUF 端口（默认 `8080` 或 Ollama `11434`）后，脱离局域网仍可独立流式对话；手机连接电脑且本机已有直连模型时优先走手机直连降低中转延迟，电脑连接波动时自动无缝回退手机直连。

---

## 2. 子架构、核心函数与源码讲解

### 2.1 子架构总览与数据流向

早期版本把模型注册表、密钥读写、预算核算与故障转移全部堆在 `registry.py` 中，导致安全边界与计费边界混杂。经过架构深化重构（C4），系统将核心职责下沉为三个正交深模块，同时在 [registry.py](../../backend/app/providers/registry.py) 保留统一的对外句柄与兼容出口：

1. [secrets.py](../../backend/app/providers/secrets.py) 专职跨平台硬件凭据隔离，屏蔽系统钥匙串、带元数据缓存的 Windows DPAPI 与测试隔离内存差异，彻底消除明文 `secrets.json`。
2. [budget.py](../../backend/app/providers/budget.py) 专职双轨预算闸门、20 项可编辑参考价目表、统一逻辑日切聚合以及后台本地模型绝对禁用锁。
3. [registry.py](../../backend/app/providers/registry.py) 专职 11 槽任务路由、模型实时发现、并发一键验活、瞬态重试与安全主备切换，并把上层调用分发至 `OpenAICompatProvider`、`AnthropicProvider` 或 `MockProvider`。

在此基础上，桌面端每一次模型调用在离开进程前必须依次闯过三道前置守卫：首先由隐私双独立锁拦截纯断网态下的云端调用与私密库越界；其次由 `check_local_model_lock()` 与 `check_budget_gate()` 拦截未显式路由的本地 Ollama 唤醒及超限计费轨；最后由 `net_guard.py` 与同源密钥校验阻断内网 SSRF 与跨主机窃密。在移动端，前端 [mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js) 结合 Android 原生桥 `KnowWeaveNative` 形成对等直连通道，经 `AndroidKeyStore` 加解密密钥并绕过 WebView CORS 直接流式对接上游。

#### 子系统整体架构图

```mermaid
flowchart LR
    subgraph Clients["双端交互与业务调用方"]
        PC["桌面业务模块<br/>chat learn notes rag memory"]
        MOB["手机端直连前端<br/>chat_view.js 与 mobile_direct_llm.js"]
        UI["设置与调节面板<br/>studio_models_panel 与 reasoning_context_panel"]
    end

    subgraph Gate["注册表、双轨预算与安全守卫"]
        PRIV{"双独立隐私锁<br/>private_vault 与 airgapped"}
        BUD{"双轨预算与本地锁<br/>budget.py 逻辑日切"}
        ROUTE["11 类任务路由<br/>task_routes 与主力继承"]
        RETRY["LLM 统一句柄<br/>瞬态重试与双备选降级"]
        KEY["硬件密钥隔离层<br/>secrets.py 零明文落盘"]
    end

    subgraph BackendAdapt["后端三类协议适配层"]
        OAI["OpenAICompatProvider<br/>兼容云厂商与 Ollama"]
        ANT["AnthropicProvider<br/>三断点缓存与思考流"]
        MOCK["MockProvider<br/>诚实演示与离线兜底"]
    end

    subgraph MobilePath["移动端独立直连通道"]
        KS["SecretVaultCodec<br/>AndroidKeyStore 硬件加密"]
        NHTTP["KnowWeaveNative 原生桥<br/>三协议流式与本机 GGUF"]
    end

    subgraph Store["持久化与可观测存储"]
        SQL[("SQLite 数据库<br/>models task_routes traces settings")]
    end

    PC -->|"llm_for 与 llm_by_id"| PRIV
    PRIV -->|"纯断网仅放行显式本地或 mock"| ROUTE
    PRIV -->|"允许联网"| BUD
    BUD -->|"后台触顶或未选本地锁"| MOCK
    BUD -->|"预算正常"| ROUTE --> RETRY --> KEY
    KEY --> OAI
    KEY --> ANT
    KEY --> MOCK
    OAI -->|"record_trace 全口径计费"| SQL
    ANT -->|"record_trace 全口径计费"| SQL
    MOCK -->|"record_trace 记账"| SQL
    UI <-->|"models routes budget usage health-check"| Gate
    MOB -->|"已配直连优先与掉线兜底"| KS --> NHTTP
    MOB -.->|"未配直连经局域网委托电脑"| PC
```

#### 从业务请求到路由守卫、容灾降级与全口径记账的完整时序图

```mermaid
sequenceDiagram
    participant B as "业务调用方"
    participant R as "模型注册表 registry.py"
    participant G as "预算与本地锁 budget.py"
    participant S as "密钥层 secrets.py"
    participant P as "上游协议适配器"
    participant DB as "SQLite traces 表"

    B->>R: 调用 llm_for 获取目标任务句柄
    R->>G: 校验纯断网锁与后台轨道是否熔断
    G-->>R: 返回有效模型或熔断退回 mock
    B->>R: 发起 stream 或 complete 请求
    R->>G: 执行 check_local_model_lock 与 check_budget_gate
    R->>S: 按模型编号读取硬件隔离密钥
    S-->>R: 返回内存解密密钥
    R->>P: 发出主模型流式请求
    alt 首包前遇 429 或 5xx 瞬态故障
        R->>R: 抖动退避重试最多两次
        R->>G: 复核备选模型本地锁与预算闸门
        R->>P: 切入真实备选模型并推送降级提示
    end
    P-->>B: 透传正文、思考流与精确 usage
    R->>DB: 按实际服务模型单价写入 traces 账单
```

由两张图可见，路由层与执行层形成了双保险：路由层 `llm_for()` 在分发前先把已熔断或受纯断网约束的后台任务安全引流至 `mock`；即便上层绕过路由直接构造 `LLM` 实例或触发故障转移，执行层仍会再次强制运行本地锁、双轨预算闸门与运行时 SSRF 校验，从而彻底消除旁路漏洞。

---

### 2.2 核心业务流程图

下文通过三张核心流程图，分别展示 11 类任务路由解析、双轨预算熔断与后台本地锁以及流式瞬态容灾的精确分支。

#### 流程图 1：`llm_for(task)` 11 类任务路由与前台主力安全继承

```mermaid
flowchart TD
    L0(["调用 llm_for(task)"]) --> L1["读取 task_routes 并取模型记录<br/>未启用则回退 mock"]
    L1 --> L2{"处于纯断网模式"}
    L2 -->|"是"| L3{"当前属于云端模型"}
    L3 -->|"是"| L_MOCK1(["强切 mock 返回"])
    L3 -->|"否"| L_OK1(["返回显式本地或 mock"])

    L2 -->|"否"| L4{"属于 8 类后台辅助任务"}
    L4 -->|"是"| L5{"当前模型所属计费轨已熔断"}
    L5 -->|"是"| L_MOCK2(["后台安全降级 mock"])
    L5 -->|"否"| L6
    L4 -->|"否"| L6

    L6{"属于 7 类可继承任务<br/>且当前槽位为 mock"}
    L6 -->|"否"| L_RET(["返回当前模型句柄"])
    L6 -->|"是"| L7{"属于后台任务<br/>且关闭借用云端主力"}
    L7 -->|"是"| L_RET
    L7 -->|"否"| L8["查找 chat tutor quiz 已启用云端主力<br/>严格排除本地模型"]
    L8 --> L9{"找到主力且该主力未熔断"}
    L9 -->|"是"| L_INH(["继承该云端主力并返回"])
    L9 -->|"否"| L_RET
```

该路由设计解决了两类经典体验问题：一方面，`summarize`、`extract`、`title` 与 `verify` 在预算充裕且用户允许时自动继承前台已配云端主力，避免聊天走强模型、生成笔记却退回模拟模板（`KW-085`）；另一方面，`filter`、`memory`、`embed` 与 `rerank` 绝不隐式继承付费主力，且 `_fallback_real_model()` 显式排除所有本地模型，堵死了后台悄悄唤醒本机 Ollama 的通道。

#### 流程图 2：双轨预算硬闸门与后台本地模型绝对禁用锁

```mermaid
flowchart TD
    B0(["执行前进入双守卫"]) --> B1{"属于本地模型<br/>且非 test 测速"}
    B1 -->|"是"| B2{"命中后台任务或 mem 前缀"}
    B2 -->|"是"| B3{"routes 对应后台槽显式等于本模型"}
    B3 -->|"否"| B_DENY1(["抛出 ERR_PROVIDER_LOCAL_LOCK_BG"])
    B3 -->|"是"| B4
    B2 -->|"否"| B3B{"非会话显式覆写且未路由"}
    B3B -->|"是"| B_DENY2(["抛出 ERR_PROVIDER_LOCAL_LOCK_UNROUTED"])
    B3B -->|"否"| B4
    B1 -->|"否"| B4

    B4{"属于 mock 或 test 测速"}
    B4 -->|"是"| B_PASS(["放行请求"])
    B4 -->|"否"| B5["按全局逻辑日拉取双轨今日消耗"]
    B5 --> B6{"判定计费轨道"}
    B6 -->|"包月免费本地 quota 轨"| B7{"单模型或全局次数与 Token 超限"}
    B7 -->|"超限"| B_ERR1(["抛出包月配额 BudgetExceededError"])
    B7 -->|"正常"| B_PASS
    B6 -->|"按量 payg 轨"| B8{"六分类累计参考美元超红线"}
    B8 -->|"超限"| B_ERR2(["抛出按量红线 BudgetExceededError"])
    B8 -->|"正常"| B_PASS
```

通过将本地模型锁前置在网络发包之前，系统确保只要用户没有亲手把某个后台槽位指派给 Ollama，无论记忆浓缩、文档嵌入还是自动命名都不会向本机推理端口发出哪怕 1 个字节；同时，预算闸门严格放行 `purpose="test"`，让用户在预算熔断状态下依然能够通过测速准确排查 `401` 密钥故障。

#### 流程图 3：`LLM.stream()` 瞬态抖动重试、安全主备切换与单流语义保证

```mermaid
flowchart TD
    ST0(["进入 LLM.stream"]) --> ST1["前置校验纯断网、本地锁、预算与基址"]
    ST1 --> ST2["组装候选链<br/>主模型加最多两个健康云端备选"]
    ST2 --> ST3["遍历候选模型<br/>备选切入前二次复核本地锁预算与 SSRF"]
    ST3 --> ST4["单模型最多尝试三次<br/>记录 emitted_any 标记"]
    ST4 --> ST5["消费流式事件<br/>遇文本或工具置 emitted_any 为真"]
    ST5 --> ST6{"发生异常"}
    ST6 -->|"无异常"| ST_FIN(["在 finally 按实际模型单价写 traces"])
    ST6 -->|"已吐出内容或非瞬态错误"| ST_RAISE(["立即上抛严禁重发拼接"])
    ST6 -->|"首包前瞬态错误"| ST7{"本模型尚有重试次数"}
    ST7 -->|"有"| ST8["按 0.55 秒与 1.35 秒抖动退避重试"] --> ST4
    ST7 -->|"耗尽"| ST9{"还有下一个备选模型"}
    ST9 -->|"有"| ST10["推送降级通知事件切入下一候选"] --> ST3
    ST9 -->|"无"| ST_RAISE
```

这一容错机制兼顾了可用性与成本诚实度：重试与切备选严格被锁死在首包之前，避免半截回答重复拼接；每个备选模型切入前都会重新通过预算与本地锁复核，并在 `finally` 中传入 `model_override=active_model`，确保账单永远按真正完成推理的模型准确核算。

---

### 2.3 实现本模块编写的核心函数

本模块在后端与前端共构建了 20 个核心函数，文件定位与职责契约如下两表所示。

#### 后端核心函数清单

| 所在文件 | 函数名 | 功能说明 | 输入与输出 |
|---|---|---|---|
| [registry.py](../../backend/app/providers/registry.py#L1428) | `_fallback_candidate_models()` | 按自定义回退表、前台三槽与已配密云端模型顺序筛选最多 2 个真实备选，严格剔除 `mock`、本地模型、嵌入重排与已熔断模型 | 输入主模型编号与任务名；输出候选模型字典列表（至多 2 项） |
| [registry.py](../../backend/app/providers/registry.py#L1542) | `LLM.stream()` 与 `LLM.complete()` | 统一流式与同步推理入口：执行三层前置守卫、首包前抖动重试、安全备选切换、思考流透传与按实际服务模型写 `traces` | 输入消息列表、上下文与运行参数；产出流式事件字典或 `ChatResult` |
| [registry.py](../../backend/app/providers/registry.py#L1738) | `LLM.rerank()` | 标准 Cross-Encoder 重排调用，串联纯断网锁、本地锁、预算闸门、失效关闭式 SSRF 与 `3xx` 重定向拦截，并写 `kind="rerank"` 消费追踪 | 输入查询词、文档列表与 `top_n`；输出归一化 `[0, 10]` 分值列表 |
| [registry.py](../../backend/app/providers/registry.py#L1835) | `_fallback_real_model()` 与 `llm_for()` | 解析 11 类任务槽位路由，执行纯断网降级、后台预算熔断与云端主力安全继承（严禁自动继承本地模型） | 输入任务槽位字符串 `task`；输出封装好的 `LLM` 句柄 |
| [registry.py](../../backend/app/providers/registry.py#L1912) | `test_model()` 与 `health_check_models()` | 单模型诚实测速（按对话、嵌入、重排分流且穿透预算熔断）与 `Semaphore(5)` 并发一键验活（精准检出 `401` 与 `403` 且默认跳过本地） | 输入模型编号或列表；输出延迟、健康状态与脱敏错误回执 |
| [budget.py](../../backend/app/providers/budget.py#L86) | `check_local_model_lock()` | 后台本地模型绝对禁用锁：核验本地模型是否已在 `task_routes` 中被用户显式指定为对应任务路由，否则抛出 403 `ProviderError` | 输入模型字典、任务名、用途与显式覆盖标志；不合规则抛出异常 |
| [budget.py](../../backend/app/providers/budget.py#L158) | `save_budget_config()` | 经 `DualTrackBudgetConfigSchema` 严格校验双轨限额与参考价目表，并在同一事务中同步回写 `settings.dual_track_budget` 与 `settings.harness` | 输入变更字典 `changes`；输出规范化持久化后的预算配置字典 |
| [budget.py](../../backend/app/providers/budget.py#L237) | `resolve_model_pricing()` 与 `compute_usage_cost_for_model()` | 按计费轨与 6 级优先级解析参考单价并计算精确非负费用（含缓存读 `0.1×` 与缓存写 `1.25×`），非按量轨恒返回 `0.0` | 输入模型字典、`Usage` 与调用类型；输出单价明细或美元参考费用 |
| [budget.py](../../backend/app/providers/budget.py#L312) | `get_budget_status()` | 基于全局逻辑日边界聚合 `traces` 中 `llm`、`embed`、`rerank` 全口径消耗，分别核算 `subscription` 与 `payg` 轨道进度与 6 分类明细 | 无入参；输出含逻辑日、下次重置时刻与双轨完整状态的字典 |
| [budget.py](../../backend/app/providers/budget.py#L487) | `check_budget_gate()` | 每次上游请求前的双轨预算硬闸门：按轨道核验单模型上限、包月全局次数与 Token 上限或按量美元红线，越线抛出 `BudgetExceededError` | 输入模型字典与用途 `purpose`；越线抛出结构化异常 |
| [secrets.py](../../backend/app/providers/secrets.py#L141) | `_read_dpapi_map()` 与 `_write_dpapi_map()` | 读写 Windows DPAPI 加密凭据文件 `secrets.dpapi`，以 `(path, mtime_ns, size)` 进程内缓存消除枚举重复解密，并采用临时文件原子替换与损坏失效关闭 | 读入密文返回键值映射副本，写入时先加密再 `os.replace` 原子落盘 |
| [secrets.py](../../backend/app/providers/secrets.py#L220) | `_store_secret_no_migrate()` 与 `_migrate_legacy_secrets()` | 分层路由至测试内存、系统钥匙串或 Windows DPAPI，零明文 `secrets.json` 落盘，并在首次读写时自动迁移销毁历史明文文件 | 输入 `model_id` 与密钥字符串；返回实际落盘后端名称 |

#### 前端核心函数清单

| 所在文件 | 函数名 | 功能说明 | 输入与输出 |
|---|---|---|---|
| [studio_models_panel.js](../../frontend/js/studio_models_panel.js#L498) | `renderModels()` 双轨看板与 11 槽路由渲染 | 并行拉取模型列表与双轨预算状态，渲染 `#kwDualTrackBudgetCard`、可编辑参考价目表、供应商分组卡与 `#kwTaskRoutesDetails` 11 槽分工表 | 接收面板容器 `box`；渲染完整配置界面并挂载全部交互监听 |
| [studio_models_panel.js](../../frontend/js/studio_models_panel.js#L833) | `#btnHealthCheckAllModels` 一键验活监听 | 禁用按钮发起 `POST /api/system/models/health-check`（默认 `include_local: false`），按失活密钥数弹出分类提示并重绘标红状态 | 响应按钮点击；更新 `_lastHealthSummary` 并刷新分组列表 |
| [studio_models_panel.js](../../frontend/js/studio_models_panel.js#L869) | `#btnSaveDualBudget` 与 `#chkAllowLanOllama` 监听 | 仅增量收集改动过的价目表行与新增条目提交 `PUT /api/system/budget`，并安全切换局域网模型放行开关（失败自动回滚勾选框） | 响应保存与开关事件；同步持久化至后端预算与隐私配置 |
| [reasoning_context_panel.js](../../frontend/js/reasoning_context_panel.js#L26) | `openReasoningAndContextPopover()` | 识别 7 大模型家族合法思考档位与上下文刻度，渲染五分段占比条、三项缓存指标与双磁吸滑块并持久化单会话配置 | 接收对话控制器与锚点按钮；更新 `sessions.settings` 与本地记忆 |
| [mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js#L448) | `fetchProviderAvailableModels()` 与 `streamDirectChatTurn()` | 移动端原生直连模型目录探测与三协议（OpenAI、Anthropic、Gemini 及本机 GGUF）流式推理通道，走 `AndroidKeyStore` 加密读取密钥 | 接收供应商配置与对话上下文；通过原生回调驱动实时流式输出 |
| [chat_view.js](../../frontend/js/chat_view.js#L4780) | `resolveSessionModel()` | 协调移动端直连优先与电脑端代调协同，当电脑连接中断时自动无缝回退手机端已配直连模型 | 输入当前会话对象；返回生效通道类型与目标模型元数据 |

---

### 2.4 关键源码的分步逻辑推演（读完即可照写实现）

下文按后端路由、双轨预算与本地锁、硬件级凭据缓存以及前端运维看板四条主脉络，逐段推演现行仓库原样源码。

---

#### 后端源码推演 1：11 类任务路由解析与前台主力云端安全继承

对应源码：[backend/app/providers/registry.py](../../backend/app/providers/registry.py#L1835-L1880) 中的 `_fallback_real_model()` 与 `llm_for()`。

**输入与输出契约**：`llm_for(task)` 接收 11 个任务槽位名之一，综合当前路由表、启用标志、纯断网锁、双轨预算状态与后台借用开关，返回唯一确定的 `LLM` 句柄；`_fallback_real_model(routes)` 负责安全寻找可继承的云端主力模型。

**第 1 步：限定主力继承范围并显式排除本地模型**。在 `_fallback_real_model()` 中，循环固定按 `("chat", "tutor", "quiz")` 顺位查找用户已配主力模型。判断条件 `if m and m.get("enabled", 1) and m.get("provider") != "mock" and not is_local_model(m):` 承担了关键防线：最后一项 `not is_local_model(m)` 明确堵死了当用户仅把前台 `chat` 指派给本机 Ollama 时，后台摘要或命名任务顺着继承链私自拉起本地推理服务的风险。

```python
def _fallback_real_model(routes: dict[str, str]) -> dict | None:
    """当辅助文本任务（如总结笔记/抽取概念/命名/核查）仍指向 mock 但用户已将主对话路由到真实云端模型时，自动继承该云端模型；严禁自动唤醒本地模型或未路由模型。"""
    for pref_task in ("chat", "tutor", "quiz"):
        mid = routes.get(pref_task)
        if mid and mid != "mock":
            m = get_model(mid)
            if m and m.get("enabled", 1) and m.get("provider") != "mock" and not is_local_model(m):
                return m
    return None
```

**第 2 步：依次通过路由读取、纯断网硬拦、后台预算熔断与按需主力继承四道关卡**。进入 `llm_for()` 后，先取出槽位对应模型，若记录缺失或已禁用（`not model.get("enabled", 1)`）立即安全退回内置 `mock`。接着判断 `if is_local_only_mode():`（即纯断网开关）：只要当前模型是云端模型，立刻强制切回 `mock` 并提前返回，绝不进入后续云端主力继承分支。通过纯断网检查后，仅当任务属于 8 类后台辅助任务（`is_aux = task in _AUX_BG_TASKS`）时才按需查询一次 `get_budget_status()` 避免前台热路径产生额外开销；若该模型所属计费轨已触发熔断，直接降级 `mock` 保护主对话额度。最后，当任务属于 7 类用户可见质量任务且当前槽位仍为 `mock` 时，检查用户未关闭 `aux_use_paid_model`、调用 `_fallback_real_model(routes)` 并再次确认继承来的云端主力自身也没有超预算，全部满足后才完成无缝继承。

```python
def llm_for(task: str) -> LLM:
    routes = get_routes()
    route_id = routes.get(task) or "mock"
    model = get_model(route_id) or get_model("mock")
    if not model.get("enabled", 1):
        model = get_model("mock")
    # 隐私设置“仅本地模式”：禁止路由到任何云端模型
    if is_local_only_mode():
        if is_cloud_model(model):
            model = get_model("mock")
        return LLM(model, task)
    # 预算双轨防护：若后台辅助任务所在计费轨已触发今日熔断，则退回 mock，不静默消耗主对话额度
    is_aux = task in _AUX_BG_TASKS
    budget = get_budget_status() if is_aux else None
    if is_aux and budget and _is_model_track_throttled(model, budget):
        model = get_model("mock")
        return LLM(model, task)
    # 笔记生成/重排、概念关联抽取、自动命名、事实核查与对话类任务若仍指向默认 mock，
    # 自动沿用用户已启用的真实对话模型，避免“对话走真模型、生成笔记却退回假模板”；
    # filter / memory / embed 保持轻量快速，避免每轮对话前额外串行请求拖慢首字延迟。
    if task in _REAL_MODEL_FALLBACK_TASKS and (model.get("id") == "mock" or model.get("provider") == "mock"):
        if not (is_aux and budget and not budget["aux_use_paid_model"]):
            real_m = _fallback_real_model(routes)
            if real_m is not None and not (is_aux and budget and _is_model_track_throttled(real_m, budget)):
                model = real_m
    return LLM(model, task)
```

---

#### 后端源码推演 2：后台本地模型绝对禁用锁与双轨预算硬闸门

对应源码：[backend/app/providers/budget.py](../../backend/app/providers/budget.py#L86-L116) 中的 `check_local_model_lock()` 与 [backend/app/providers/budget.py](../../backend/app/providers/budget.py#L487-L577) 中的 `check_budget_gate()`。

**输入与输出契约**：两个守卫函数均在发起真实上游请求前被调用，接收模型字典、任务名或用途标识；放行时静默返回 `None`，触发安全或预算红线时立即抛出带标准错误码的 `ProviderError` 或 `BudgetExceededError`。

**第 1 步：在 `check_local_model_lock()` 中把用途归一到后台槽位并严格校验显式路由**。函数开头用两道快速退出减少无关路径开销：非本地模型直接返回，`purpose == "test"` 人工主动测速直接放行。随后通过三元表达式提取 `bg_task`：优先查 `_PURPOSE_TO_BG_TASK` 映射表，其次匹配所有以 `mem_` 开头的 V6 记忆用途归一到 `"memory"`，最后回看 `task` 是否落在 `_AUX_BG_TASKS`。只要命中任一后台槽位（`if bg_task:`），不管 `explicit_override` 是否为真，都铁律要求 `routes.get(bg_task) == mid`，不匹配即抛 403 `ERR_PROVIDER_LOCAL_LOCK_BG`；只有纯前台交互请求且属于会话显式覆写（`if explicit_override:`）或已显式路由至前台槽位时才予以放行。

```python
def check_local_model_lock(
    model: dict | None,
    *,
    task: str | None = None,
    purpose: str | None = None,
    explicit_override: bool = False,
) -> None:
    """后台本地模型绝对禁用锁：未显式路由本地模型时，禁止向本机 Ollama 等推理端口发起任何请求。"""
    from . import registry as _reg
    if not _reg.is_local_model(model):
        return
    p_low = str(purpose or "").strip().lower()
    if p_low == "test":
        return
    t_low = str(task or "").strip().lower()
    bg_task = _PURPOSE_TO_BG_TASK.get(p_low) or ("memory" if p_low.startswith("mem_") else "") or (t_low if t_low in _AUX_BG_TASKS else "")
    mid = str((model or {}).get("id") or "")
    routes = _reg.get_routes()
    if bg_task:
        if routes.get(bg_task) != mid:
            raise ProviderError(
                "ERR_PROVIDER_LOCAL_LOCK_BG",
                status_code=403,
                params={"task": bg_task},
            )
        return
    if explicit_override:
        return
    if not is_local_model_explicitly_routed(mid, t_low or "chat", routes=routes):
        raise ProviderError("ERR_PROVIDER_LOCAL_LOCK_UNROUTED", status_code=403)
```

**第 2 步：在 `check_budget_gate()` 中区分配额轨与按量轨并分项精准熔断**。函数先放行空对象、`mock` 与 `purpose == "test"`，随后读取基于统一逻辑日聚合的 `st = get_budget_status()` 并判断目标模型计费模式与轨道。当 `track == "quota"`（覆盖包月套餐、免费与本地模型）时，执行两级检查：第一级读取模型自身 `extra` 中的单模型次数与 Token 上限，越线分别抛 `ERR_BUDGET_MODEL_CALL_LIMIT` 或 `ERR_BUDGET_MODEL_TOKEN_LIMIT`；第二级对 `subscription` 与 `free` 检查全局配额超限状态 `sub.get("exceeded")`，按超限原因分流抛出 `ERR_BUDGET_SUB_CALL_LIMIT` 或 `ERR_BUDGET_SUB_TOKEN_LIMIT`，且附带精确的换日时间参数 `rollover`。当进入 `else`（按量付费 `payg` 轨）时，仅校验 `payg.get("exceeded")`，越线抛出 `ERR_BUDGET_PAYG_USD_LIMIT`，从而保证按量轨与包月轨彻底隔离、互不牵连。

```python
def check_budget_gate(model: dict | None, *, purpose: str | None = None) -> None:
    """预算双轨硬闸门：在发出任何上游网络请求前校验包月轨配额或按量轨金额红线，越线即抛 BudgetExceededError。"""
    from . import registry as _reg
    if not model:
        return
    mid = str(model.get("id") or "")
    if mid == "mock" or str(model.get("provider") or "").lower() == "mock":
        return
    if (purpose or "").strip().lower() == "test":
        return

    st = get_budget_status()
    mode = _reg.infer_model_billing_mode(model)
    track = _reg.model_billing_track(model)

    if track == "quota":
        ex = model.get("extra")
        if isinstance(ex, str):
            ex = config.loads(ex, {}) or {}
        pm = (st.get("per_model") or {}).get(mid) or {}
        if isinstance(ex, dict):
            m_call_lim = max(0, int(ex.get("daily_call_limit") or 0))
            m_tok_lim = max(0, int(ex.get("daily_token_limit") or 0))
            if m_call_lim > 0 and int(pm.get("calls") or 0) >= m_call_lim:
                raise BudgetExceededError(
                    "ERR_BUDGET_MODEL_CALL_LIMIT",
                    track="subscription",
                    reason="model_call_limit",
                    budget_status=st,
                    params={
                        "model": str(model.get("name") or mid),
                        "used": int(pm.get("calls", 0)),
                        "limit": m_call_lim,
                        "rollover": f"{st['rollover_hour']:02d}:00",
                    },
                )
            if m_tok_lim > 0 and int(pm.get("tokens_total") or 0) >= m_tok_lim:
                raise BudgetExceededError(
                    "ERR_BUDGET_MODEL_TOKEN_LIMIT",
                    track="subscription",
                    reason="model_token_limit",
                    budget_status=st,
                    params={
                        "model": str(model.get("name") or mid),
                        "used": int(pm.get("tokens_total", 0)),
                        "limit": m_tok_lim,
                        "rollover": f"{st['rollover_hour']:02d}:00",
                    },
                )
        if mode in ("subscription", "free"):
            sub = st.get("subscription") or {}
            if sub.get("exceeded"):
                rsn = sub.get("reason") or "quota_limit"
                if rsn == "call_limit":
                    raise BudgetExceededError(
                        "ERR_BUDGET_SUB_CALL_LIMIT",
                        track="subscription",
                        reason=rsn,
                        budget_status=st,
                        params={
                            "used": int(sub.get("calls", 0)),
                            "limit": int(sub.get("call_limit", 0)),
                            "rollover": f"{st['rollover_hour']:02d}:00",
                        },
                    )
                raise BudgetExceededError(
                    "ERR_BUDGET_SUB_TOKEN_LIMIT",
                    track="subscription",
                    reason=rsn,
                    budget_status=st,
                    params={
                        "used": int(sub.get("tokens", 0)),
                        "limit": int(sub.get("token_limit", 0)),
                        "rollover": f"{st['rollover_hour']:02d}:00",
                    },
                )
    else:
        payg = st.get("payg") or {}
        if payg.get("exceeded"):
            raise BudgetExceededError(
                "ERR_BUDGET_PAYG_USD_LIMIT",
                track="payg",
                reason="usd_limit",
                budget_status=st,
                params={
                    "used": f"{payg.get('cost', 0.0):.4f}",
                    "limit": f"{payg.get('usd_limit', 0.0):.4f}",
                    "rollover": f"{st['rollover_hour']:02d}:00",
                },
            )
```

---

#### 后端源码推演 3：Windows DPAPI 元数据缓存、损坏失效关闭与分层密钥落盘

对应源码：[backend/app/providers/secrets.py](../../backend/app/providers/secrets.py#L141-L188) 中的 `_read_dpapi_map()` 与 [backend/app/providers/secrets.py](../../backend/app/providers/secrets.py#L220-L265) 中的 `_store_secret_no_migrate()`。

**输入与输出契约**：`_read_dpapi_map()` 在进程锁保护下返回 `secrets.dpapi` 密文解码后的字典浅拷贝，文件缺失时返回空字典，文件截断或密文损坏时按失效关闭原则抛出 `DomainOSError`；`_store_secret_no_migrate(model_id, key)` 按环境分层持久化密钥并返回落盘后端标识（`ephemeral`、`keyring` 或 `dpapi`）。

**第 1 步：用 `(resolved_path, mtime_ns, size)` 三元组缓存消除枚举 `O(N)` 重复解密，并在损坏时清缓存抛错**。过去每次调用 `GET /api/system/models` 枚举 20 个模型时都会把同一个加密文件重复解密 20 遍；引入三元组 `cache_key` 后，文件未改时直接返回 `dict(_DPAPI_CACHE_DATA)` 副本（防止调用方原地修改污染缓存），一旦外部改写或目录切换，三元组立即失配重读。当遇到空文件（`if not blob:`）、密文解密失败或解码非 JSON 对象时，必须先将全局缓存变量复位为 `None` 再上抛 `ERR_DPAPI_UNPROTECT_FAILED`，绝不静默返回空字典导致后续写入覆盖掉尚未恢复的损坏密文库。

```python
def _read_dpapi_map() -> dict[str, str]:
    global _DPAPI_CACHE_KEY, _DPAPI_CACHE_DATA
    with _SECRET_LOCK:
        f = _dpapi_secrets_file()
        if not f.exists():
            _DPAPI_CACHE_KEY = None
            _DPAPI_CACHE_DATA = None
            return {}
        try:
            st = f.stat()
            cache_key = (str(f.resolve()), int(st.st_mtime_ns), int(st.st_size))
            if _DPAPI_CACHE_KEY == cache_key and _DPAPI_CACHE_DATA is not None:
                return dict(_DPAPI_CACHE_DATA)
            blob = f.read_bytes()
            if not blob:
                raise DomainOSError(
                    "ERR_DPAPI_UNPROTECT_FAILED",
                    status_code=500,
                    params={"winerror": 0},
                    detail="DPAPI secrets file is empty or truncated",
                )
            plain = _dpapi_unprotect(blob).decode("utf-8")
            obj = json.loads(plain)
            if not isinstance(obj, dict):
                raise DomainOSError(
                    "ERR_DPAPI_UNPROTECT_FAILED",
                    status_code=500,
                    params={"winerror": 0},
                    detail="DPAPI secrets payload is not a JSON object",
                )
            _DPAPI_CACHE_KEY = cache_key
            _DPAPI_CACHE_DATA = dict(obj)
            return dict(obj)
        except DomainOSError:
            _DPAPI_CACHE_KEY = None
            _DPAPI_CACHE_DATA = None
            raise
        except Exception as exc:  # noqa: BLE001
            _DPAPI_CACHE_KEY = None
            _DPAPI_CACHE_DATA = None
            log.warning("failed to read DPAPI secrets map %s: %s", f, exc)
            raise DomainOSError(
                "ERR_DPAPI_UNPROTECT_FAILED",
                status_code=500,
                params={"winerror": 0},
                detail=f"failed to read DPAPI secrets map: {type(exc).__name__}",
            ) from exc
```

**第 2 步：在 `_store_secret_no_migrate()` 中实现四级安全存储降级，彻底消除明文 `secrets.json`**。按顺序先判定测试隔离态（`if _use_ephemeral_secrets():`），将密钥按 `data_key` 隔离在内存字典里，避免自动化测试污染宿主机真实钥匙串。常规桌面环境下优先写入 OS `keyring`，并顺手清理 `secrets.dpapi` 中残留的同名旧条目保证单一存储源；若钥匙串不可用或写入抛异常，在 Windows（`if os.name == "nt":`）平滑降级至 DPAPI 原子加密文件；在非 Windows 且无可用钥匙串的环境下，坚决不写明文文件，而是退回进程内临时字典 `ephemeral`。

```python
def _store_secret_no_migrate(model_id: str, key: str | None) -> str:
    with _SECRET_LOCK:
        data_key = str(config.data_dir())
        if _use_ephemeral_secrets():
            bucket = _EPHEMERAL_SECRETS.setdefault(data_key, {})
            if key:
                bucket[model_id] = key
            else:
                bucket.pop(model_id, None)
            return "ephemeral"

        if _keyring_is_usable():
            try:
                import keyring
                if key:
                    keyring.set_password(_SERVICE, model_id, key)
                else:
                    try:
                        keyring.delete_password(_SERVICE, model_id)
                    except Exception as exc:  # noqa: BLE001
                        log.debug("keyring delete_password skipped for %s: %s", model_id, exc)
                if _dpapi_secrets_file().exists():
                    dp_map = _read_dpapi_map()
                    if model_id in dp_map:
                        dp_map.pop(model_id, None)
                        _write_dpapi_map(dp_map)
                return "keyring"
            except Exception as exc:  # noqa: BLE001
                log.warning("keyring secret write failed for %s, falling back: %s", model_id, exc)

        if os.name == "nt":
            dp_map = _read_dpapi_map()
            if key:
                dp_map[model_id] = key
            else:
                dp_map.pop(model_id, None)
            _write_dpapi_map(dp_map)
            return "dpapi"

        # 非 Windows 且系统钥匙串不可用时，绝不落盘明文 secrets.json，退回进程内临时存储
        bucket = _EPHEMERAL_SECRETS.setdefault(data_key, {})
        if key:
            bucket[model_id] = key
        else:
            bucket.pop(model_id, None)
        return "ephemeral"
```

---

#### 前端源码推演 4：一键批量验活、双轨预算增量保存与局域网模型开关

对应源码：[frontend/js/studio_models_panel.js](../../frontend/js/studio_models_panel.js#L833-L930)。

**输入与输出契约**：分别承接设置页顶部一键验活按钮 `#btnHealthCheckAllModels`、双轨预算与参考单价保存按钮 `#btnSaveDualBudget` 以及局域网 Ollama 放行开关 `#chkAllowLanOllama` 的点击与变更事件，完成防连点锁定、增量构造载荷、失败状态回滚与页面刷新。

**第 1 步：一键并发验活默认跳过本地模型，按失活数量差异化提示**。点击按钮后立即保存原始文案并禁用按钮，请求 `POST /api/system/models/health-check` 时显式传入 `{ include_local: false }`，与后端后台本地模型禁用锁严格一致。收到汇总结果后根据三个分支给出直观反馈：发现 `401` 或 `403` 失效密钥时弹出橙色告警，未配置云模型时提示离线演示态，全绿时报告健康比例，并主动展开服务端模型列表重绘高亮标红行；请求失败时则在 `catch` 中还原按钮可点态与原文字。

```js
  box.querySelector('#btnHealthCheckAllModels')?.addEventListener('click', async (e) => {
   const btn = e.currentTarget;
   const origTxt = btn.textContent;
   btn.disabled = true;
   btn.textContent = '正在验活全部账号…';
   try {
    const res = await api.post('/api/system/models/health-check', { include_local: false });
    this._lastHealthSummary = res;
    if (res.invalid_key_count > 0) {
     toast(`验活完成：发现 ${res.invalid_key_count} 个 401/403 失效云端密钥，已高亮标出`, '△', 4600);
    } else if (res.checked === 0) {
     toast('当前尚未配置云端模型账号（离线演示模式）', '◇', 3200);
    } else {
     toast(`验活完成：${res.healthy_count}/${res.checked} 个云端账号连接正常`, '✓', 3400);
    }
    this._serverModelsOpen = true;
    await this.renderModels(box);
   } catch (err) {
    toast(err?.message || '一键验活失败', '✕');
    btn.disabled = false;
    btn.textContent = origTxt;
   }
  });
```

**第 2 步：双轨预算与参考价目表增量收集脏行，避免把未修改默认行误锁死为自定义覆写**。价目表容器先用事件委托记录每一行是否被用户编辑过（`tr.dataset.ptDirty = '1'`）。点击保存时，循环用 `if (tr.dataset.ptDirty !== '1' && tr.dataset.ptSaved !== '1') return;` 精准过滤掉未改动过的内置参考行，只提交真正改写过、已保存过或通过 `#ptNewKey` 新增的条目，同时对各项数值做非负清洗后发往 `PUT /api/system/budget`。紧随其后的 `#chkAllowLanOllama` 开关在处理关闭动作时，若全局 `allowLanServices` 原先为真也会一并安全关闭，确保关闭即恢复失效关闭拦截；一旦网络失败则在 `catch` 中把复选框恢复原状并在 `finally` 解除禁用。

```js
  box.querySelector('#kwRefPriceTableWrap')?.addEventListener('input', (e) => {
   const tr = e.target?.closest?.('[data-pt-row]');
   if (tr) tr.dataset.ptDirty = '1';
  });

  box.querySelector('#btnSaveDualBudget')?.addEventListener('click', async (e) => {
   const btn = e.currentTarget;
   btn.disabled = true;
   try {
    const priceTablePatch = {};
    box.querySelectorAll('[data-pt-row]').forEach((tr) => {
     if (tr.dataset.ptDirty !== '1' && tr.dataset.ptSaved !== '1') return;
     const k = tr.dataset.ptRow;
     const lbl = tr.dataset.ptLabel || k;
     const pin = Number(tr.querySelector('[data-pt-in]')?.value || 0);
     const pout = Number(tr.querySelector('[data-pt-out]')?.value || 0);
     const paux = Number(tr.querySelector('[data-pt-aux]')?.value || 0);
     if (k) {
      priceTablePatch[k] = {
       label: lbl,
       price_in: Math.max(0, pin),
       price_out: Math.max(0, pout),
       price_embed: Math.max(0, paux),
       price_rerank: Math.max(0, paux),
      };
     }
    });
    const newK = (box.querySelector('#ptNewKey')?.value || '').trim();
    if (newK) {
     const newIn = Math.max(0, Number(box.querySelector('#ptNewIn')?.value || 0));
     const newOut = Math.max(0, Number(box.querySelector('#ptNewOut')?.value || 0));
     priceTablePatch[newK] = { label: newK, price_in: newIn, price_out: newOut, price_embed: newIn, price_rerank: newIn };
    }
    await api.put('/api/system/budget', {
     subscription_daily_call_limit: Math.max(0, Math.round(Number(box.querySelector('#budSubCallLimit')?.value || 0))),
     subscription_daily_token_limit: Math.max(0, Math.round(Number(box.querySelector('#budSubTokenLimit')?.value || 0))),
     payg_daily_usd_limit: Math.max(0, Number(box.querySelector('#budPaygUsdLimit')?.value || 0)),
     aux_daily_call_limit: Math.max(0, Math.round(Number(box.querySelector('#budAuxCallLimit')?.value || 0))),
     aux_use_paid_model: Boolean(box.querySelector('#budAuxPaid')?.checked),
     price_table: priceTablePatch,
    });
    toast('已保存预算双轨上限与可编辑参考单价', '✓');
    await this.renderModels(box);
   } catch (err) {
    toast(err?.message || '保存双轨预算失败', '✕');
    btn.disabled = false;
   }
  });

  box.querySelector('#chkAllowLanOllama')?.addEventListener('change', async (e) => {
   const chk = e.currentTarget;
   const nextVal = Boolean(chk.checked);
   chk.disabled = true;
   try {
    const patch = { allow_lan_ollama: nextVal };
    if (!nextVal && allowLanServices) patch.allow_lan_services = false;
    await api.put('/api/system/preferences', { privacy: patch });
    allowLanOllama = nextVal;
    if (!nextVal) allowLanServices = false;
    toast(nextVal ? '已开启本机 / 局域网模型服务放行' : '已关闭局域网模型服务放行（恢复 Fail-Closed 拦截）', '✓');
   } catch (err) {
    chk.checked = !nextVal;
    toast(err?.message || '更新局域网模型服务开关失败', '✕');
   } finally {
    chk.disabled = false;
   }
  });
```

---

## 3. 功能规格与运行流程

### 3.1 双入口模型接入、24 家官方预置与实时模型发现 `[已落地]`

为了让学习者在 60 秒内完成任意主流云平台或自定义网关配置，同时杜绝硬编码模型名导致的开箱 404，前端 [studio_models_panel.js](../../frontend/js/studio_models_panel.js) 在设置页顶部提供接入主流平台与自定义接口双入口，打开双标签紧凑模态窗 `openProviderSetupModal()`。主流平台内置 24 家已验证官方预置（国内 13 家拆开按量计费与 Token Plan 及 Coding Plan 独立条目、国外 10 家、本机端侧离线 1 家），弹窗内严格分列访问官网（`consoleUrl`）、接入教程（`docsUrl`）与只读 API 地址（`baseUrl`）；选择本机离线项时自动隐藏密钥框并切换为端口输入框（预设 `8080` 与 `Ollama 11434` 快捷芯片）。

粘贴密钥或留空继承同组已存密钥后点击查找模型，桌面端或连电脑态走 `POST /api/system/models/discover`，纯手机直连态走原生桥探测。后端 [registry.py](../../backend/app/providers/registry.py#L528-L645) 的 `discover_available_models()` 依次落实四重安全控制：首先由 `main.py` 拦截非本机回环调用；其次由 `_validate_discover_url_code()` 与 `_safe_discover_get()` 委托 [net_guard.py](../../backend/app/net_guard.py) 执行失效关闭式 SSRF 校验与逐跳重定向凭据剥离，默认拦下全部私网、回环、云元数据、CGNAT、DNS 失败主机与 `*.internal`，仅在开启 `allow_lan_services` 或 `allow_lan_ollama` 后受控放行局域网与本机模型端口，纯断网下立即返 `ERR_AIRGAPPED_OFFLINE`；再次在显式密钥为空时由 `find_stored_api_key()` 严格比对 `(scheme, host, port)` 同源三元组才复用已存密钥，修改基址跨源时自动清空旧密钥；最后以 `14s` 超时按协议探测目录（Anthropic 查 `/v1/models`、Gemini 查 `/models?key=...` 并过滤 `generateContent`、OpenAI 兼容查 `/models` 与 `/v1/models`、本机端点空列表追加查 Ollama `/api/tags`），并通过 `_infer_model_context_window()` 推断上下文窗口（如 `2m`、`200k`、`gemini`、`claude` 推断 `200000`，`deepseek` 推断 `64000`，小尺寸或 `gguf` 推断 `16000`，默认 `128000`）。报错信息中所有密钥（含非 `sk-` 凭据与 `AIza...`）均自动脱敏为 `[REDACTED_KEY]`。勾选保存后经 `POST /api/system/models-batch/sync-provider` 幂等写入 `models` 表，并在事务提交后落盘至硬件凭据层。

**验收标准**：24 家预置全部满足 `model=""`、`consoleUrl !== baseUrl` 且显式携带 `billing_mode`；跨主机继承密钥、云元数据、CGNAT、DNS 失败主机或 `302` 内网跳转均返 `ok=False` 且零内网套接字连接；同 API 新增第 2 个模型无需重填密钥且在对话选择器中独立呈现。

---

### 3.2 按供应商分组管理、一键批量验活与批量运维 `[已落地]`

在 [studio_models_panel.js](../../frontend/js/studio_models_panel.js) 的 `renderModels()` 中，系统按 `(sourceKind, provider, normBaseUrl)` 将服务端模型聚合成供应商分组卡，置顶包含默认 `routes.chat` 的分组，支持全部分类、主流平台与自定义三档过滤，并对内网地址调用 `maskPrivateUrl()` 脱敏展示。模型编辑器同时支持维护 `price_in` 与 `price_out` 单价并在保存时同步覆写 `dual_track_budget.price_table`，避免被旧价目表遮蔽。

针对多账号失效密钥难排查的历史痛点（`KW-082`），顶部一键验活调用 `POST /api/system/models/health-check`（[registry.py](../../backend/app/providers/registry.py#L1982-L2237)），以 `asyncio.Semaphore(5)` 并发探测云模型：优先轻探 `/models` 目录精准检出 `401` 与 `403`（标为 `status="auth_invalid", auth_invalid=True`）以及缺密项 `missing_key`；遇到不开放目录的网关返回 `404`、`405` 或 `501` 时自动回退 `test_model()` 最小推理探测；默认跳过本地模型（`skipped_local`）且遵守纯断网与 SSRF 护栏；结果脱敏存入 `settings.model_health_cache`，一旦换密、改址或删模型即自动清除旧状态。同组运维支持内联快速追加（`POST /api/system/models`）、统一修改（`PUT /api/system/models-batch/group`）、二次确认统一删除（`POST /api/system/models-batch/delete`，跳过 `mock` 并级联复位路由、会话绑定、凭据与健康缓存）以及单模型测速（`POST /api/system/models/{model_id}/test`，按对话、嵌入、重排分流并绕过预算熔断与降级以如实暴露故障）。传统单模型编辑弹窗快捷胶囊截断前 14 家（`presets.slice(0, 14)`）的细化遗留已登记在第 11 节 P1。

**验收标准**：一键验活精准检出 `401` 与 `403`、默认零唤醒本地 Ollama 并在换密后清除失效缓存；分组批量删除后零孤儿路由引用且内置 `mock` 完好保留。

---

### 3.3 11 类前后台任务路由与后台本地模型禁用锁 `[已落地]`

为了将高质量交互教学与后台轻量辅助、向量检索和重排彻底解耦，后端 `task_routes` 表维护 11 个独立任务槽位，前端设置页提供一键设为默认（同步切前台与常用辅助 7 槽）以及 `#kwTaskRoutesDetails` 全部 11 槽独立下拉分工表。各槽位策略与调用分布如下表所示：

| 类别 | 任务槽位 | 默认行为与实码继承策略 | 典型业务调用点 |
|---|---|---|---|
| **前台主力（4 槽）** | `chat`、`tutor`、`quiz`、`summarize` | 属于 `_REAL_MODEL_FALLBACK_TASKS`；槽位为 `mock` 时自动继承已启用云端主力（严禁自动继承本地模型；`summarize` 同时在 `_AUX_BG_TASKS` 受双轨预算熔断约束） | `agent.py`、`api/learn.py`、`api/notes.py`、`session_end.py`、`web_engine.py`、`catalog_store.py` |
| **后台辅助（5 槽）** | `extract`、`title`、`verify`、`filter`、`memory` | 全部纳入 `_AUX_BG_TASKS`、双轨熔断与 `check_local_model_lock()`（覆盖全部 `mem_*` V6 记忆用途）；`extract`、`title`、`verify` 仅在预算正常且开启 `aux_use_paid_model` 时继承云端主力；`filter` 与 `memory` 不自动继承付费主模型 | `session_end.py`、`hooks.py`、`rag/verify.py`、`context.py`、`memory/strategies.py` |
| **检索专用（2 槽）** | `embed`、`rerank` | 全部纳入 `_AUX_BG_TASKS`、全口径计费与本地禁用锁；未配真实向量模型时业务层零伪向量落盘并走 FTS5 关键词检索；`rerank` 未配置或熔断时回退本地多信号重排 | `rag/kb.py`、`vault/store.py`、`graph/graph.py`、`context.py` |

会话级覆盖由 `agent.py` 调用 `llm_by_id(session.get("model_id"), task)` 完成（教学、费曼、出题、精读映射为 `task="tutor"`，其余映射为 `task="chat"`）；开启纯断网时会话所选云端模型自动回退 `llm_for(task)`。执行层所有方法强制运行 `check_local_model_lock()`，凡命中本地地址特征（`localhost`、`127.0.0.1`、`::1`、`0.0.0.0`、`*.localhost`、`:11434`、`__ondevice_port__:`、`provider == "ollama"` 或 `billing_mode == "local"`）且对应后台槽位未被显式指派时，立即抛出 403 `ERR_PROVIDER_LOCAL_LOCK_BG`，确保未授权本机推理请求数严格为 `0`。

**验收标准**：未显式路由本地模型时，依次触发空闲记忆浓缩、知识库导入、自动标题生成、推荐刷新与故障转移对本机 Ollama 请求数严格为 `0`；11 槽路由往返读写完全一致。

---

### 3.4 多协议流式适配、自愈重试与主备自动降级 `[已落地]`

后端适配器层统一屏蔽三种主流模型协议与重排接口差异，并在协议层与句柄层构筑两级容错：

| 适配组件 | 协议端点、超时与关键能力 | 4xx 自愈与安全护栏 |
|---|---|---|
| [openai_compat.py](../../backend/app/providers/openai_compat.py) | `POST {base}/chat/completions`（流 `300s`、连 `20s`）与 `/embeddings`（每批 `64` 条、`60s`）；聚合 `reasoning_content` 与 `reasoning` 包装为 `<think>...</think>`（仅交互对话） | 非视觉模型收图片自动剥离重试；上下文超长保留检查点与配对工具调用裁剪旧历史；动态禁用不支持参数重试 1 次；流尾断连已吐满 60 字自动闭合思考并附续写提示 |
| [anthropic.py](../../backend/app/providers/anthropic.py) | `POST {base}/v1/messages`（流 `180s`、连 `15s`，版本 `2023-06-01`）；支持三断点缓存、增量 JSON 工具参数与 `thinking_delta` 推理流透传 | 禁用自动跳转并前置 `validate_runtime_provider_url(resolve_dns=True)`；将动态尾块锚定在最后真实用户消息防止步间缓存击穿 |
| `LLM.rerank()`（[registry.py](../../backend/app/providers/registry.py#L1738)） | `POST {base}/rerank`（`25s`、连 `8s`），兼容 `results`、`output.results` 与 `data` 并归一化至 `[0, 10]` | 前置纯断网、本地锁、预算闸门、实时 DNS SSRF 与 `3xx` 重定向拦截，写入 `kind="rerank"` 全口径账单 |

两类对话适配器统一经 `_to_wire_tool_name()` 将内部 `mcp:{sid}:{tool}` 转义为符合 `^[a-zA-Z0-9_-]{1,64}$` 的 `mcp__{sid}__{tool}` 并无损还原。在句柄层，`_is_transient_llm_error()` 仅对超时、连接重置及 HTTP `408`、`429`、`500`、`502`、`503`、`504`、`529` 触发抖动重试与备选切换（`401`、`403`、`400` 立即上抛）。所有调用无论成败均经 `record_trace()` 以统一本地时区归一化 UTC 时间戳落盘 `traces` 表，并在降级成功时传入 `model_override=active_model` 按实际服务模型单价精确计费。关于 `AnthropicProvider._body()` 中 `extra.body` 合并次序以及前端 `model_fallbacks` 可视化编排的细化项已登记在第 11 节 P1。

**验收标准**：瞬态重试与备选降级单测、降级预算守卫单测、长思考轨迹持久化单测与线缆工具名转义单测全部通过。

---

### 3.5 KV 提示缓存前缀稳定性、思考预算与输出余量控制 `[已落地]`

为了最大化云端 KV 提示缓存命中率，[agent.py](../../backend/app/harness/agent.py#L1808-L1836) 严格执行静动分离：将人设、模式、规则与首轮冻结的 `<learner>`、`<frozen_memory>`（上限 `1800` 字）合入 `req.system`，计算 `static_prefix_sha256` 随 `usage` 事件回传用于端到端零偏移核验，同时对 `tool_specs` 按工具名严格字典序排序；所有易变段（包括 `<turn_skills>`、`<stepboard_synergy>`、`<sources>`、`<knowledge_graph>`、`<wrong_questions>` 与 `<plan_state_checkpoint>` 末尾锚点）均放入 `req.system_dynamic` 由适配器挂载至本轮用户消息尾部。`AnthropicProvider` 在 `tools[-1]`、`system[0]`、`conv_msgs[-2]` 三处挂载临时缓存断点并跳过纯 `tool_result` 消息；`OpenAICompatProvider` 在官方端点附加 `prompt_cache_key: "kw-{session_id[:24]}"` 并统一解析 4 种缓存读取字段。

在思考深度与输出余量控制上，后台辅助任务与 JSON 模式默认关闭深度思考（GLM-5 及受限标记除外）；交互对话按 `EFFORT_BUDGET_MAP`（`1024` 至 `32768`）配置 Qwen3 与 QwQ，用户未指定档位时施加默认上限 `1024`（导师）或 `768`（普通对话）防止隐藏思考耗尽响应时间；GLM-5 遇到 `off` 自动转 `reasoning_effort="minimal"`；Anthropic 按档位映射 `2048` 至 `24000` 并设 `temperature=1.0`。Provider 层动态保证 `max_tokens >= min(thinking_budget + 4096, avail_out)`，命中分步白板时 `agent.py` 自动将未关思考的档位提至 `medium`、单白板输出上限提至 `>=16384`、多技能或 RAG 协同提至 `>=20480` 防止腰斩白板 SVG。此外，`agent.py` 完整捕获双家族思考流并将长达 `32,000` 字符的思考过程与实测 `thinking_ms` 持久化至 `messages.meta`，刷新不丢失。

**验收标准**：双协议两轮缓存复用测试、Qwen3 默认上限测试、思考输出余量测试、白板协同零缓存击穿测试、长思考持久化测试及离线评测 `static_prefix_sha256_zero_drift` 全绿。

---

### 3.6 双轨 Token 预算闸门、可编辑参考价表与统一逻辑日切 `[已落地]`

面对包月套餐与按量付费共存的场景，[budget.py](../../backend/app/providers/budget.py) 实现了全口径非负计费与双轨硬闸门。按量轨单次模型调用的参考费用公式定义如下：

$$\text{uncached} = \max(0,\ u.\text{input} - u.\text{cached} - u.\text{cache\_write})$$

$$\text{cost} = \max\left(0.0,\ \frac{\text{uncached}\cdot p_{\text{in}} + u.\text{cached}\cdot 0.1\,p_{\text{in}} + u.\text{cache\_write}\cdot 1.25\,p_{\text{in}} + u.\text{output}\cdot p_{\text{out}}}{10^6}\right)$$

其中 `embed` 按 `tokens_in * price_embed / 1e6` 核算、`rerank` 按 `tokens_in * price_rerank / 1e6` 核算，Anthropic 在 `message_start` 中将未缓存输入、缓存读取与缓存写入完整累入 `usage.input`。轨道识别函数 `infer_model_billing_mode()` 与 `model_billing_track()` 自动划分 `quota`（包月、免费、本地，单价与美元消耗恒返回 `0.0`，`show_usd=False`）与 `payg`（按量轨）；`payg` 轨严格按 6 级优先级解析单价：用户价表 `model_id`、用户价表精确模型名、模型自身单价、用户价表前缀匹配、内置 20 项 `DEFAULT_REFERENCE_PRICING`、用户兜底项 `default_payg`，根治按量模型初始单价全零导致红线形同虚设的隐患。

配置校验由 [config.py](../../backend/app/config.py#L65-L84) 的 `DualTrackBudgetConfigSchema` 与 `ReferencePriceEntry` 担任单一真值（严格浮点与整数校验，拒绝 `bool`、`NaN`、`Inf` 返回 `422`），保存时在事务内同步至 `settings.dual_track_budget` 与历史键 `settings.harness`。统计聚合彻底淘汰 SQLite UTC `date('now')`，改用 `config.logical_today()` 与 `config.logical_day_bounds_utc()` 遵循全局 `rollover_hour`（默认 `0` 点，可调 `0` 至 `12`）精准日切并输出 `next_reset_at`。前端 `#kwDualTrackBudgetCard` 直观展示包月次数与 Token 双进度条、按量六大分类明细（`chat`、`summarize`、`memory`、`embed`、`rerank`、`other`）、绿色后台本地锁生效徽标与可展开参考价目表。传统设置页签（[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js#L1608)）遗留向旧接口提交的去重收口已登记在第 11 节 P1。

**验收标准**：[test_budget_and_local_lock.py](../../backend/tests/test_budget_and_local_lock.py) 全部 9 项、逻辑日切测试 9 项与架构深化 C4 预算接缝测试全绿。

---

### 3.7 会话级上下文窗口与思考深度调节面板 `[已落地]`

为了在单行输入脚行（加号按钮、输入框、上下文与思考圆环、语音、发送停止）提供不拥挤的实时观测与精细调参入口，[reasoning_context_panel.js](../../frontend/js/reasoning_context_panel.js) 在用户点击 `28×28px` 圆环后打开底部锚定浮窗。控制器根据当前模型调用 `detectModelFamily()` 识别 7 大模型家族（`qwen`、`deepseek`、`glm`、`claude`、`gemini`、`kimi`、`openai`），动态匹配该家族合法思考档位与上下文窗口刻度（`16K`、`32K`、`64K`、`128K` 及按需 `200K` 与 `1M`）。

浮窗内部结合最新 `usage` 渲染五色分段进度条（系统提示词、可用工具、对话消息、知识库与记忆、技能与逻辑链）及三行缓存状态（服务商提示缓存、本地上下文缓存、静态前缀复用），移动端（宽度不超过 `860px`）默认收起明细抽屉并支持手势上滑展开。拖动上下文滑块会同步写入 `sessions.settings.context_window` 与 `context_budget = round(tokens * 0.65)` 并落库；拖动思考滑块支持 16 帧双向角色伴跑或极简圆点样式并按模型 ID 记入 `kw_effort_mem_v1:{modelId}`；消息数满 4 条即可点击压缩早期对话调用 `POST /api/chat/sessions/{sid}/compact` 释放空间。

**验收标准**：桌面与手机视口零横向溢出且抽屉显隐锚点零跳变；切档刷新后持久保持；抓包确认新档位真实透传至上游请求体；面板缓存文案统一表述为缓存命中与未命中。

---

### 3.8 移动端独立直连与端侧离线 GGUF `[已落地]`

为了让手机在脱离电脑、无局域网甚至飞行模式下仍能安全对话，Android 工程已将 [variables.gradle](../../mobile/android/variables.gradle#L2) 升至 `minSdkVersion = 23`，并抽离 [SecretVaultCodec.java](../../mobile/android/app/src/main/java/ai/knowweave/app/SecretVaultCodec.java) 强制使用 `AndroidKeyStore` 256 位 `AES/GCM/NoPadding`（`gcm:<iv_b64>.<cipher_b64>`）加解密密钥，彻底清除历史 `b64:` 弱降级分支；瞬态 Keystore 异常按失效关闭拒写且绝不误删原密钥，前端 `localStorage` 仅保留占位符 `'__keystore__'`；[network_security_config.xml](../../mobile/android/app/src/main/res/xml/network_security_config.xml) 禁用全局明文流量，仅对本机回环与局域网白名单放行。

选择端侧离线 GGUF 预置时，`baseUrl` 内部编码为 `__ondevice_port__:{port}`（默认 `8080`，支持快捷切 `11434`），请求瞬间构造地址且界面零明文回环 IP，免填密钥即可保存。路由协同上，`chat_view.js` 判定手机端存在已配直连模型时优先走手机直连以消除局域网中转延迟，连电脑波动中断时自动无缝回退手机直连。流式推理经 `KnowWeaveNative.startStream()` 在原生线程池发起（连接 `15s`、读取 `95s`、绕过 CORS），按行回调 `window.__kwOnNativeStream` 驱动三协议流式渲染，点停止即时调用 `cancelStream(reqId)` 断流。移动端直连本地检索补齐 `kb_docs` 的 `allow_cloud === false` 过滤、Qwen3 思考映射对齐后端以及工单 26 真机签名发布均已登记在第 11 节。

**验收标准**：Android 安全契约单测与 Gradle `testDebugUnitTest`（8 项）全绿，`scripts/preflight.py` Layer 3B 与 3H 校验 179 份双端资源零漂移且零 `b64:` 回退；手机离网或杀进程重开后无需重填密钥即可直接流式问答。

---

## 4. 用户使用路径

### 4.1 首次冷启动路径

新装应用启动时，`ensure_defaults()` 自动写入内置 `mock` 离线模拟模型并将全部 11 槽路由指向 `mock`，`GET /api/system/models` 显式返回 `demo_mode: true` 与 `mode_label: "offline_demo"`。桌面侧栏、手机顶条与模型服务横幅持续诚实标注离线演示模式，用户无需任何密钥即可零报错体验全部七大页面，系统既不误导初学者下载庞大本地权重，也绝不私自拉起后台本地模型。入驻向导与模型横幅优先推荐接入云端强模型或国内高性价比包月套餐；点击接入主流平台弹出小窗，三步即可完成首配：选平台（可分别点独立外链前往官网取密钥或看教程）、粘贴密钥点查找模型勾选 1 个主力并保存（按量自动匹配参考单价，包月自动启用次数与 Token 配额条）、点击设为默认一键接管常用 7 槽。

### 4.2 日常使用闭环

日常问答默认跟随主力模型流畅推进；遇到复杂推导或分步白板时，点击输入脚行上下文圆环即可用双滑块按需调高窗口与思考深度，档位按模型自动记忆。需要同平台追加新模型时，直接在分组卡点新增模型或查找模型即可免填密钥自动复用；轮换密钥或更换代理地址时点统一修改一次生效；排查多账号失效密钥时点顶部一键验活即可并发标红 `401` 与 `403` 项。想核对成本与配额时，直接在模型服务顶部双轨看板查看逻辑日切点、包月双进度条、按量六分类账单及后台本地模型禁用锁状态，展开参考价目表即可按真实账单调整任意单价，或展开 11 槽路由表精细分配每个后台任务。外出学习时手机端直接以硬件加密密钥直连云模型或本机 GGUF，回桌边连电脑按需同步记录而继续保持低延迟直连体验。

### 4.3 断网或异常兜底路径

1. **API 密钥失效（HTTP `401` 或 `403`）**：单模型测速与一键验活立即返回红色脱敏错误提示，不触发无效退避重试，引导用户点击分组卡统一修改换密并自动刷新健康缓存。
2. **上游限流或服务波动（HTTP `429`、`502`、`503` 或超时）**：首包前后端自动抖动重试最多 2 次，仍失败时无缝切换至最多 2 个健康且预算未超限的真实备选模型并推送 `ERR_MODEL_FALLBACK_SWITCHED` 轻提示，按备选模型真实单价记账；全部失败则返回可重试中文提示。
3. **长对话触顶上下文窗口**：后端遇到超长 `400` 或 `413` 报错自动保留检查点与配对工具调用安全裁剪旧历史并重试 1 次；用户也可在圆环浮窗手动触发压缩早期对话。
4. **双轨预算熔断与双隐私锁**：触发包月配额或按量红线时，`check_budget_gate()` 精准拦下超限请求并将后台任务安全退回 `mock`（零本地 Ollama 唤醒）；仅开私密目录隔离且关纯断网时，私密笔记与禁止上云库零入云，普通云对话不受影响；开启全局纯断网后，一切云端模型、发现与验活请求零外连本地拦截。
5. **恢复默认保护模型与密钥**：在设置页点击恢复默认状态（保留 API）调用 `POST /api/system/reset-user-data` 时，仅清空学习数据、对话、笔记与 `traces`，完整保留 `models`、`task_routes`、硬件钥匙串密钥与移动端直连配置。

---

## 5. 模块间通信契约

下表仅列明本模块对外允许的接口、事件与数据流向；所有安全红线与越界禁止项集中收纳于第 7 节。

| 交互方向 | 允许的契约（函数、接口、事件或数据表） | 数据流向与语义说明 | 越界限制引用 |
|---|---|---|---|
| **全站业务模块 → 模型服务** | `llm_for(task)`、`llm_by_id(model_id, task)`、`embed_texts(texts)`、`rerank_documents(query, docs, top_n)` | 上层声明 11 槽任务获取统一 `LLM` 句柄，经隐私双独立锁、[budget.py](../../backend/app/providers/budget.py) 双轨预算与本地模型锁、[net_guard.py](../../backend/app/net_guard.py) SSRF 守卫及容灾重试发往适配层 | `L-01`、`L-05`、`L-07`、`L-13`、`L-14` |
| **前端设置与对话 → 系统接口** | `/api/system/models*`、`/models/discover`、`/models/health-check`、`/models-batch/{group,delete,sync-provider}`、`PUT /api/system/routes`、`GET` 与 `PUT /api/system/budget`、`GET /api/system/usage` | 管理模型分组、并发验活、失效关闭式目录发现、11 槽分工、Pydantic 严校验双轨预算与参考价目表；响应仅含 `has_key` 与 `key_storage` | `L-02`、`L-03`、`L-04`、`L-13`、`L-14` |
| **前端隐私、日切与会话 → 系统及对话接口** | `GET` 与 `PUT /api/system/preferences`（双隐私锁、局域网显式开关、`redact_traces`、`rollover_hour`）、`/api/harness/settings`、`PUT /api/chat/sessions/{sid}` | 经 `AppPreferencesSchema` 持久化隐私策略与全局逻辑日切时点（默认 `0` 点，范围 `0` 至 `12`），以及单会话模型与思考强度覆写 | `L-03`、`L-05`、`L-06`、`L-08`、`L-13`、`L-14` |
| **Agent Harness ↔ 协议适配层** | `ChatRequest`（`system`、`system_dynamic`、`tools`、`messages`、`reasoning_effort`、`context_window_override`、`session_id`）返回 `{text, tool_call, usage, notice, done}` 流事件 | 严格分离冻结静态前缀（附 `static_prefix_sha256`）与动态尾部；透传双家族思考流、精确 `Usage` 与备选降级通知 | `L-06`、`L-07`、`L-09` |
| **模型服务 → 数据库与追踪面板** | `record_trace(...)` 写 `traces` 表；`/api/harness/traces`、`/api/system/usage`、`/api/system/budget` 只读聚合 | 每次调用（含 `memory`、`mem_*`、`embed`、`rerank` 及报错）以统一逻辑时钟时间戳与脱敏文本落库供看板消费 | `L-02`、`L-08`、`L-14` |
| **移动端前端 ↔ Android 原生桥** | `KnowWeaveNative.setSecret`、`getSecret`、`setItem`、`getItem`、`startStream`、`cancelStream` 回调 `window.__kwOnNativeStream` | `minSdkVersion = 23` 下由 [SecretVaultCodec.java](../../mobile/android/app/src/main/java/ai/knowweave/app/SecretVaultCodec.java) 强制 `AndroidKeyStore` AES-256-GCM 加解密（零 `b64:` 降级）与原生流式连接 | `L-02`、`L-03`、`L-05`、`L-11`、`L-12` |
| **模型服务 ↔ 配置导出、同步与重置** | `/api/system/export-config`、`/api/system/import-config`、`/api/system/reset-user-data`、[sync.py](../../backend/app/api/sync.py) | 配置备份含路由、双轨预算与非敏感偏好；重置保留模型、路由与硬件密钥；跨端同步完全跳过密钥与模型凭据 | `L-02`、`L-11` |

---

## 6. 可调参数清单

以下全部 17 项核心参数均已核对自 2026-12-14 仓库源码：

| 参数名 | 定义位置 | 默认值与范围 | 暴露层级 | 调整后的实际影响 |
|---|---|---|---|---|
| `models[]` 核心字段（`provider`、`base_url`、`model`、`context_window`、`max_output`、`supports_tools`、`supports_vision`、`supports_cache`、`price_in`、`price_out`、`extra`、`enabled`） | [db.py](../../backend/app/db.py#L30-L34)、[registry.py](../../backend/app/providers/registry.py#L299-L367) | 内置 `mock`（`32000` 与 `2048`）加用户自定义；动态返回 `billing_mode`、`billing_track`、`is_local`、`key_storage`、`health` | Tier 3（模型服务与模型编辑器） | 控制窗口缩放、能力标签、按量单价覆盖（同步更新 `price_table`）与单模型配额上限（`extra.daily_call_limit`、`daily_token_limit`） |
| `task_routes`（11 任务映射） | [db.py](../../backend/app/db.py#L35)、[registry.py](../../backend/app/providers/registry.py#L33-L45)、[studio_models_panel.js](../../frontend/js/studio_models_panel.js#L801-L822) | 11 槽默认全 `mock`；可选任意已启用 `model_id`；后台本地推理受禁用锁仅响应显式选定槽位 | Tier 3（`#kwTaskRoutesDetails` 11 槽分工表） | 实现主力推导模型与后台轻量、显式本地及专用向量重排模型的成本与延迟分工 |
| `dual_track_budget`（`subscription_daily_call_limit`、`subscription_daily_token_limit`、`payg_daily_usd_limit`、`aux_daily_call_limit`、`aux_use_paid_model`、`price_table`） | [config.py](../../backend/app/config.py#L65-L84)、[budget.py](../../backend/app/providers/budget.py#L37-L58)、[api/system.py](../../backend/app/api/system.py#L252-L277) | 限额默认 `0`（不限，`ge=0`，禁用 `NaN` 与 `Inf`），`aux_use_paid_model=True`，内置 20 项可改参考价表；保存同步回写 `harness` 历史键 | Tier 3（`#kwDualTrackBudgetCard` 与 `#kwRefPriceDetails`） | 分轨管控包月次数与 Token 配额（零假美元）以及按量全口径红线，越线触发熔断 |
| `sprint_config.rollover_hour` | [config.py](../../backend/app/config.py#L37-L39)、[budget.py](../../backend/app/providers/budget.py#L323-L325) | 默认 `0`（本地 `00:00` 换日，校验范围 `0` 至 `12` 小时） | Tier 3（全局学习日设置） | 统一双轨预算日次数、Token 配额、按量消费、用量统计与学习计划的本地逻辑日切点 |
| `privacy.private_vault_enabled` 与 `privacy.airgapped_offline`（兼容别名 `local_only`） | [config.py](../../backend/app/config.py#L144-L195)、[registry.py](../../backend/app/providers/registry.py#L1345-L1354) | `private_vault_enabled=True`、`airgapped_offline=False`（异常时失效关闭全部锁紧） | Tier 1（隐私与数据卡片） | 前者隔离 `_private` 与禁止上云库而不影响公共云对话；后者切断全部云端模型与外网出站 |
| `privacy.allow_lan_services`、`allow_lan_ollama` 与 `allow_lan_webdav` | [config.py](../../backend/app/config.py#L150-L152)、[registry.py](../../backend/app/providers/registry.py#L528-L593) | 默认全 `False`（失效关闭） | Tier 3（隐私与模型面板开关） | 默认拦全部 RFC1918 私网与回环；仅开启后放行本机或局域网模型发现、重排与同步，云元数据始终阻断 |
| `mobile.minSdkVersion` 与原生凭据编解码 | [variables.gradle](../../mobile/android/variables.gradle#L2)、[SecretVaultCodec.java](../../mobile/android/app/src/main/java/ai/knowweave/app/SecretVaultCodec.java)、[MainActivity.java](../../mobile/android/app/src/main/java/ai/knowweave/app/MainActivity.java#L803-L850) | `minSdkVersion = 23`（强制 `AndroidKeyStore` AES-GCM，零 `b64:` 降级，分域网络安全配置） | 平台工程基线（Layer 3H 强制校验） | 保障 Android 端密钥硬件加密、无弱明文回退并禁用全局明文流量 |
| `secrets` 凭据存储后端（`keyring`、`dpapi`、`ephemeral`） | [secrets.py](../../backend/app/providers/secrets.py#L21-L338) | 桌面优先 OS `keyring`（`knowweave`），Windows 回退带元数据缓存的 DPAPI（损坏失效关闭），测试态走 `ephemeral` | 系统安全底层（接口仅露 `key_storage`） | 消灭明文 `secrets.json`，消除列表枚举重复解密并自动迁移销毁遗留明文文件 |
| `privacy.redact_traces` | [config.py](../../backend/app/config.py#L154)、[registry.py](../../backend/app/providers/registry.py#L1370-L1380) | `True`（布尔开关） | Tier 1（隐私设置） | 写入 `traces` 前正则脱敏密钥、Bearer Token、邮箱与手机号并截断至 `4,000` 字 |
| `model_fallbacks` | [registry.py](../../backend/app/providers/registry.py#L1447-L1456) | `{}`（存 `settings.model_fallbacks`，形如 `{"chat": [id1], "*": [id2]}`） | Tier 5（后端设置支持，前端编排待补） | 自定义主模型遇 `429` 或 `5xx` 瞬态故障时的备选切换顺位（最多 2 个，排除本地与已熔断模型） |
| `LLM._RETRY_DELAYS` | [registry.py](../../backend/app/providers/registry.py#L1495) | `(0.55, 1.35)` 秒（乘以 `0.85` 至 `1.15` 随机抖动） | Tier 5（后端常量） | 控制首包前瞬态故障的退避重试次数（共最多 3 次尝试）与节奏 |
| `context_budget`、`history_budget_ratio` 与 `compact_threshold` | [seed.py](../../backend/app/harness/seed.py#L11-L12)、[context.py](../../backend/app/harness/context.py) | `16000`（受 `min(raw, eff_win * 0.72)` 与下限 `2048` 约束）、`0.35`（钳位 `0.1` 至 `0.8`）、`0.8` | Tier 4（上下文与护栏设置） | 决定每轮动态上下文与历史配额以及自动压缩触发阈值 |
| `sessions.settings.context_window` 与 `context_budget` | [reasoning_context_panel.js](../../frontend/js/reasoning_context_panel.js#L80-L97)、[agent.py](../../backend/app/harness/agent.py#L1779) | 跟随模型窗口；离散刻度 `16K` 至 `1M`，联动 `context_budget = round(win * 0.65)` | Tier 2（对话圆环浮窗） | 仅覆写当前会话有效窗口上限与动态预算，平衡长文连贯性与费用 |
| `sessions.settings.reasoning_effort` | [reasoning_context_panel.js](../../frontend/js/reasoning_context_panel.js#L26-L51)、[openai_compat.py](../../backend/app/providers/openai_compat.py#L24-L30) | 默认自动（Qwen3 自动封顶 `1024` 导师与 `768` 对话）；可选 `off`、`minimal`、`low`、`medium`、`high`、`max` | Tier 2（对话圆环浮窗） | 控制思考链预算（后端 `1024` 至 `32768`；Anthropic `2048` 至 `24000`；移动端 Qwen3 `256` 至 `4096`）与 32K 思考留存 |
| `EFFORT_BUDGET_MAP` 与思考输出余量 | [openai_compat.py](../../backend/app/providers/openai_compat.py#L24-L30)、[agent.py](../../backend/app/harness/agent.py#L1845-L1854) | 余量不低于 `thinking_budget + 4096`；单白板 `>= 16384`，协同其他技能或 RAG `>= 20480` | Tier 5（后端常量） | 保证深度思考后仍有充裕正文空间完整输出长推导、引文与白板 SVG |
| 协议超时配置（OpenAI、Anthropic、Embed、Rerank、Discover、HealthCheck、Android Native） | [openai_compat.py](../../backend/app/providers/openai_compat.py#L252)、[anthropic.py](../../backend/app/providers/anthropic.py#L151)、[registry.py](../../backend/app/providers/registry.py#L1771) | OpenAI `300s` 与连 `20s`、Anthropic `180s` 与连 `15s`、Embed `60s`、Rerank `25s` 与连 `8s`、Discover `14s` 与连 `8s`、HealthCheck `10s` 与连 `6s`、Android `95s` 与连 `15s` | Tier 5（源码常量） | 平衡长思维链等待耐受度与断网快速失败体验 |
| `onDevicePort`（端侧离线 GGUF 端口） | [mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js#L448) | 默认 `8080`（范围 `1024` 至 `65535`，快捷 `8080` 与 `11434`） | Tier 3（移动端模型设置） | 连接本机运行的 SmolChat、llama.cpp 或 Ollama 服务，实现免密钥全离线推理 |

---

## 7. 设计限制与工程红线

本节集中收敛模型服务、路由、密钥与预算控制相关的全部禁止项与工程红线（编号 `L-01` 至 `L-14`）：

- **`L-01` 统一句柄与禁止跨层私连**：所有业务模块与引擎一律经 [registry.py](../../backend/app/providers/registry.py) 暴露的 `llm_for(task)`、`llm_by_id()`、`embed_texts()`、`rerank_documents()` 发起调用；严禁任何上层模块直接读钥匙串或绕过注册表自拼厂商 HTTP 请求，避免击穿隐私锁、预算熔断、脱敏追踪与重试降级。通过静态扫描 `backend/app/`（排除 `providers/`）零直连引用核验。
- **`L-02` 零明文凭据外泄、硬件级 DPAPI 与 Keystore 以及 Android `minSdk 23+`（ADR 0001）**：代码、界面、日志、截图、脱敏追踪、配置导出、跨端同步、诊断包与安装包中严禁出现明文 API Key、Token 或密码；模型列表接口仅返回 `has_key` 与 `key_storage`。桌面端由 [secrets.py](../../backend/app/providers/secrets.py) 强制零明文 `secrets.json` 持久化（OS `keyring`、带元数据缓存且损坏失效关闭的 Windows DPAPI 或测试内存，自动迁移清除遗留明文）；Android 端固定 `minSdkVersion = 23` 并经 [SecretVaultCodec.java](../../mobile/android/app/src/main/java/ai/knowweave/app/SecretVaultCodec.java) 强制 AES-256-GCM 零 `b64:` 降级。由 `preflight.py` Layer 3A 与 3H、`test_dpapi_and_model_ssrf.py`、`test_arch_deepening_c3_to_c7.py` 与 `test_release_packaging_and_four_layer_gate.py` 核验。
- **`L-03` 模型发现与重排的失效关闭式 SSRF 校验及局域网显式开关（ADR 0001）**：严禁将已存认证头发送到不同源（`(scheme, host, port)` 不一致）的探测地址；严禁开启自动重定向（必须 `follow_redirects=False` 并经 [net_guard.py](../../backend/app/net_guard.py) 逐跳校验与剥离跨源凭据）；模型发现、运行态与 `LLM.rerank()` 一律实行 DNS 失败失效关闭拒连，默认拦截全部私网、回环、CGNAT、云元数据与 `*.internal`、`.local`、`.lan`，仅显式开启 `allow_lan_services` 或 `allow_lan_ollama` 后受控放行局域网与本机模型端口（云元数据与 `*.internal` 始终阻断）；`/api/system/models/discover` 仅允许本机回环调用。由 `test_dpapi_and_model_ssrf.py`、`test_ssrf_fail_closed.py` 与 `test_audit2_security_and_reliability.py` 核验。
- **`L-04` 零硬编码推荐或回退模型清单、云端引导优先与三类地址严格分离**：预置平台清单严禁写死具体模型 ID（`PRESETS[i]["model"] == ""`，且移动端预置无硬编码模型数组）；严禁把 API 地址填作官网链接，界面必须分列访问官网、接入教程与只读 API 地址；国内按量接口与包月套餐必须拆分为独立预置项；严禁在模型显示名保留冗余套餐或档位后缀，全站默认助手称呼统一为可自定义的 AI 导师；公开版开箱引导优先云端强模型、包月套餐与诚实离线演示模式，禁止误导初学者下载本地权重。由 `test_budget_and_local_lock.py` 与去重单测核验。
- **`L-05` 双独立隐私开关（`private_vault_enabled` 与 `airgapped_offline`）**：禁止将私密目录内容隔离与全局纯断网混为一谈；开启 `airgapped_offline=True` 后严禁向任何云端模型发送对话、发现、验活、嵌入或重排请求（零出站套接字）；开启 `private_vault_enabled=True` 且关闭纯断网时，`_private/` 笔记与 `allow_cloud=False` 本地知识库切块严禁进入任何云端模型、云端向量或同步通道，同时允许非私密学习照常使用云端强模型。由 `test_privacy_dual_locks.py` 与 `test_ssrf_fail_closed.py` 核验。
- **`L-06` 主对话不中断与禁止自动降级至假模板**：后台预算熔断仅允许降级后台辅助任务至 `mock`，严禁中断正在进行的前台主对话；真实模型遇 `429` 或 `5xx` 故障转移时，仅允许在健康且预算未超限的真实云模型间切换，严禁静默降级至 `mock` 伪造回复，且降级成功按实际服务模型单价计费；已向前端吐出正文或工具调用后严禁重复重发请求。由 `test_budget_and_local_lock.py` 与 `test_harness_upgrades.py` 核验。
- **`L-07` 静态前缀不变性与费用非负约束**：多轮对话严禁将易变动态块（`<turn_context>`、`<turn_skills>`、`<plan_state_checkpoint>`、单轮检索片段）塞入 `req.system` 静态前缀，工具表必须按名称字典序稳定排序，Anthropic 多步工具调用时动态上下文必须锚定在真实用户消息上；计费函数结果严禁为负，非按量轨恒返回 `0.0`，Anthropic 缓存写入必须按 `1.25×` 计入。由双协议缓存单测与 `test_plan_state_and_spill.py` 核验。
- **`L-08` 思考预算与输出余量硬下限**：交互对话必须保证 `max_tokens >= thinking_budget + 4096`（受窗口余量钳制），单白板场景 `eff_max_output >= 16384`，白板与技能或 RAG 协同时 `>= 20480`；非对话后台输出必须剥离 `<think>` 推理链且默认关闭深度思考；GLM-5 严禁发送 `enable_thinking=False`（须转为 `reasoning_effort="minimal"`）。由输出余量与白板协同单测核验。
- **`L-09` 非法工具名线缆拦截与 `test` 探测诚实性**：发往上游的工具名必须符合 `^[a-zA-Z0-9_-]{1,64}$`，禁止原样发送含冒号的内部 MCP 名称；`purpose="test"` 连通性测速严禁启用自动备选降级或被预算闸门静默拦下，必须如实暴露被测模型自身故障。由 MCP 线缆转义单测与降级预算守卫单测核验。
- **`L-10` 开源许可与参考项目合规边界**：对 AGPL、GPL 及所有外部参考项目仅允许借鉴产品范式与架构思路，严禁复制代码、资源或混入竞品品牌名。通过全仓检索零命中核验。
- **`L-11` 双端隐私文案、端口隔离与重置保护**：界面、占位符、报错、日志与 APK 资产中严禁明文展示局域网数字 IP 及 `127.0.0.1` 回环地址（统一使用本机端口等中性表述）；严禁触碰 `8767` 保留端口；执行恢复默认状态（保留 API）时严禁清空 `models`、`task_routes`、硬件钥匙串与手机端直连密钥；内置 `mock` 严禁删除（抛出 `ERR_PROVIDER_MOCK_DELETE_FORBIDDEN`）。
- **`L-12` 桌面前端与 Android 壳资产一致性**：修改 `frontend/` 下任何脚本或样式后，必须经 `node mobile/scripts/sync_web.mjs` 同步至 `mobile/www/` 与 Android 资产目录，并由 `scripts/preflight.py` Layer 3B 校验全部 179 文件 SHA-256 零漂移。
- **`L-13` 严格后台本地模型禁用锁（ADR 0005）**：未显式将对应后台任务槽位路由至本地模型的前提下，严禁任何后台归纳、标题、抽取、记忆浓缩（含 `mem_*`）、向量补算、重排、验活或故障转移私自唤醒本机 Ollama；严禁公开版安装包捆绑数百 MB 本地模型权重。由 `test_budget_and_local_lock.py` 断言零 Ollama 请求核验。
- **`L-14` 双轨预算全口径计费、Pydantic 严校验与统一逻辑日切（ADR 0005）**：严禁将 `memory`（含 `mem_*`）、`embed`、`rerank` 排除在消费统计与预算闸门之外；预算配置一律经 `DualTrackBudgetConfigSchema` 校验，拒绝 `NaN`、`Inf`、`bool`；严禁在预算统计中使用 SQLite UTC `date('now')` 或裸 `date.today()`，必须统一走 `config.logical_today()` 与 `rollover_hour`；包月、免费、本地轨严禁虚构美元账单，按量轨自动匹配可编辑参考价目表。由 `test_budget_and_local_lock.py`、`test_settings_and_rollover.py` 与 Layer 3I-4 核验。

---

## 8. 测试方法与真实测试代码解析

### 8.1 测试体系与设计思路

模型路由、硬件密钥隔离与双轨预算控制牵涉多厂商协议细节、跨日时钟、Windows DPAPI 与 Android Keystore，因此本模块围绕五个层面构建自动化回归体系：

1. **可控时钟与协议替身全链路接口测试**：在 `TestClient` 隔离临时库下，通过 `monkeypatch` 锁定 `config.local_now`（如 `03:55` 跨越 `04:00` 换日线）并替换上游适配器的 `complete`、`stream`、`embed` 或 `httpx.AsyncClient` 响应，零费用精确复现包月配额熔断、按量六分类红线、逻辑日切清零与降级预算复核。
2. **本机端口零唤醒探针测试**：把 `httpx.AsyncClient.stream`、`post`、`get` 全部挂上针对 `11434`、`localhost`、`127.0.0.1`、`[::1]` 的监听探针，连续触发空闲记忆浓缩、知识库导入、自动标题生成、推荐刷新与故障转移，用零命中硬证据锁死后台本地模型禁用锁。
3. **DPAPI 与密钥安全边界测试**：分别在 `KW_TESTING=1` 隔离内存态、真实 Windows DPAPI 加解密路径、损坏空密文与遗留 `secrets.json` 迁移场景下验证零明文落盘、元数据缓存命中与损坏失效关闭；在 Android 侧通过 Gradle `SecurityContractTest` 校验 `minSdkVersion = 23` 与零 `b64:` 回退。
4. **离线线缆抓包与静态前缀零漂移测试**：借助 `ReplayCaptureProvider` 截获发往 OpenAI 与 Anthropic 的真实请求体，比对跨轮与压缩前后的 `static_prefix_sha256`、`tools` 排序与思考预算余量。
5. **全仓四层门禁扫描**：由 [scripts/preflight.py](../../scripts/preflight.py) 的 Layer 3A、3B、3H、3I 统一守住零密钥泄露、179 文件零漂移、Android 安全契约与零裸 `date.today()`。

#### 常用测试执行命令

```powershell
# 1. 运行本模块核心专项回归测试（隔离临时目录，零污染正式数据）
$env:KW_TESTING="1"; $env:NO_PROXY="127.0.0.1,localhost"
$env:KW_DATA="$env:TEMP\kw_p09_data"; $env:KW_VAULT="$env:TEMP\kw_p09_vault"
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_budget_and_local_lock.py backend\tests\test_dpapi_and_model_ssrf.py backend\tests\test_privacy_dual_locks.py backend\tests\test_ssrf_fail_closed.py backend\tests\test_settings_and_rollover.py backend\tests\test_arch_deepening_c3_to_c7.py backend\tests\test_five_ux_fixes_regression.py -q

# 2. 全仓快速只读门禁（约 15 秒）与提交前完整四层门禁
backend\.venv\Scripts\python.exe scripts\preflight.py --fast --check-only
backend\.venv\Scripts\python.exe scripts\preflight.py
```

#### 仓库现有回归测试文件对照表

| 测试文件 | 关键用例名 | 验证覆盖范围 |
|---|---|---|
| [test_budget_and_local_lock.py](../../backend/tests/test_budget_and_local_lock.py) | `test_cold_start_reports_offline_demo_mode_and_presets_billing_tracks`、`test_one_click_health_check_detects_401_403_invalid_keys_skips_local_and_persists`、`test_subscription_quota_track_enforces_call_and_token_limits_without_fake_usd`、`test_payg_editable_pricing_aggregates_all_calls_breaks_at_redline_and_resets_at_rollover`、`test_background_local_model_absolute_lock_zero_ollama_requests` 等 9 项 | 冷启动诚实演示态、24 预置计费轨、并发验活与 `404` 降级、包月零假美元熔断、按量全口径含 `memory` 与 `embed` 与 `rerank` 及 `rollover_hour` 清零、后台本地锁零 Ollama 请求、严格浮点 422 与降级预算守卫 |
| [test_dpapi_and_model_ssrf.py](../../backend/tests/test_dpapi_and_model_ssrf.py) | `test_kw_testing_uses_ephemeral_store_never_writes_secrets_json_or_keyring`、`test_windows_dpapi_fallback_encrypts_secrets_and_never_writes_plaintext`、`test_legacy_plaintext_secrets_json_migrated_and_purged`、`test_ssrf_blocks_internal_cgnat_ipv6_dns_fail_and_redirects_by_default` 等 8 项 | 测试内存隔离、Windows DPAPI 加密零明文落盘、遗留明文自动迁移清除、纯断网零套接字、失效关闭式 SSRF 与 `allow_lan_ollama` 受控放行 |
| [test_privacy_dual_locks.py](../../backend/tests/test_privacy_dual_locks.py) 与 [test_ssrf_fail_closed.py](../../backend/tests/test_ssrf_fail_closed.py) | `test_privacy_dual_locks_schema_and_preferences_api`、`test_net_guard_validate_outbound_url_fail_closed`、`test_airgapped_offline_blocks_all_outbound_clients_with_zero_network_calls` | 私密目录与纯断网双独立锁、统一 `net_guard` 逐跳防重定向与全客户端离线零出站 |
| [test_settings_and_rollover.py](../../backend/tests/test_settings_and_rollover.py) | `test_schema_defaults_and_bounds`、`test_rollover_hour_0_vs_4_consistency_across_plan_queue_calendar_usage` | Pydantic 配置边界校验以及 `rollover_hour` 为 0 与 4 跨用量与计划日切一致性 |
| [test_arch_deepening_c3_to_c7.py](../../backend/tests/test_arch_deepening_c3_to_c7.py) 与 [test_five_ux_fixes_regression.py](../../backend/tests/test_five_ux_fixes_regression.py) | `test_c4_dpapi_secrets_cache_hits_invalidates_and_fails_closed`、`test_c4_budget_seam_and_dead_ssrf_cleanup`、`test_agent_persists_long_thinking_trace_and_thinking_ms` | 架构深化 C4 DPAPI 元数据缓存命中、失效与损坏失效关闭；32K 思考轨迹与 `thinking_ms` 持久化 |
| [test_audit1_backend_security_and_isolation.py](../../backend/tests/test_audit1_backend_security_and_isolation.py) 与 [test_audit2_security_and_reliability.py](../../backend/tests/test_audit2_security_and_reliability.py) | `test_slice5_dpapi_corrupt_fails_closed_and_legacy_migration_preserves_on_failure`、`test_slice5_model_base_url_ssrf_and_cross_host_key_clearing`、`test_slice6_providers_3xx_discover_ssrf_redaction_default_origin_and_post_tx_keys` | DPAPI 损坏阻断、跨源改址清密钥、`3xx` 发现 SSRF、凭据脱敏与事务外落盘密钥 |
| [test_release_packaging_and_four_layer_gate.py](../../backend/tests/test_release_packaging_and_four_layer_gate.py) | `test_slice1_android_minsdk23_keystore_network_and_signing_contract`、`test_slice4_preflight_layer3_static_contracts_and_negative_probes` | Android `minSdkVersion=23`、`SecretVaultCodec` 零 `b64:`、分域 XML 与四层门禁负向探针 |
| [test_core.py](../../backend/tests/test_core.py)、[test_audit_report_fixes.py](../../backend/tests/test_audit_report_fixes.py)、[test_harness_upgrades.py](../../backend/tests/test_harness_upgrades.py) 等 | `test_same_api_add_and_discover`、`test_wave2_budget_guard_anthropic_cache_write_and_usage_api`、`test_llm_transient_retry_and_fallback`、`test_two_turn_kv_cache_prefix_reuse_openai_and_anthropic`、`test_qwen3_default_thinking_budget_capped_when_unset` | 同 API 复用、Anthropic 缓存写 `1.25×` 计费、瞬态重试降级、双协议 KV 缓存字节复用与 Qwen3 默认思考封顶 |

---

### 8.2 真实测试代码的分步推演（读完即可照写测试）

下文选取两条核心真实回归测试，分别拆解包月配额双限额熔断与隐私双独立锁的完整断言链。

#### 真实测试 1：包月配额轨次数与 Token 双上限熔断及零虚构美元账验证

对应测试：[backend/tests/test_budget_and_local_lock.py](../../backend/tests/test_budget_and_local_lock.py#L145-L242) 中的 `test_subscription_quota_track_enforces_call_and_token_limits_without_fake_usd()`。

**第 1 步：构造刻意填有美元单价的包月套餐模型并验证非法限额返回 `422`**。这里故意给智谱 Coding Plan 端点模型填上 `price_in: 5.0` 与 `price_out: 15.0`，目的是从反面验证系统认出包月轨后依然坚守 `show_usd=False` 且不造假美元消费。随后立即向 `PUT /api/system/budget` 提交负数 `-1` 与布尔值 `True`，断言 Pydantic 严格返回 `422` 而不是静默钳位，再配置每日 2 次与 5000 Token 的合法上限。

```python
def test_subscription_quota_track_enforces_call_and_token_limits_without_fake_usd(client, monkeypatch):
    """包月轨模型按每日次数与 Token 额度熔断并展示进度，严禁展示或累计虚构美元开销。"""
    import asyncio
    from app.providers import registry
    from app.providers.base import ChatResult, Message, ProviderError, Usage

    sub_m = registry.save_model({
        "name": "Zhipu Coding Plan GLM",
        "provider": "openai",
        "base_url": "https://open.bigmodel.cn/api/coding/paas/v4",
        "model": "glm-4.5-air",
        "api_key": "sk-coding-plan-key",
        "price_in": 5.0,  # 即使误填了单价，包月轨也绝不能造假美元开销
        "price_out": 15.0,
    })
    assert sub_m["id"]
    models_map = {m["id"]: m for m in client.get("/api/system/models").json()["models"]}
    assert models_map[sub_m["id"]]["billing_mode"] == "subscription"
    assert models_map[sub_m["id"]]["billing_track"] == "quota"
    registry.set_route("chat", sub_m["id"])

    # 非法负数或布尔值配置必须返回 422（不静默钳位）
    bad_r = client.put("/api/system/budget", json={"subscription_daily_call_limit": -1})
    assert bad_r.status_code == 422
    bad_b = client.put("/api/system/budget", json={"subscription_daily_token_limit": True})
    assert bad_b.status_code == 422

    # 配置包月轨上限：每日 2 次、Token 上限 5000
    cfg_r = client.put("/api/system/budget", json={
        "subscription_daily_call_limit": 2,
        "subscription_daily_token_limit": 5000,
    })
    assert cfg_r.status_code == 200
    assert cfg_r.json()["config"]["subscription_daily_call_limit"] == 2
    assert cfg_r.json()["config"]["subscription_daily_token_limit"] == 5000
```

**第 2 步：用计数替身跑满 2 次调用触发次数熔断，并验证上游零越界与后台自动退回 `mock`**。测试把 `OpenAICompatProvider.complete` 替换为每次固定返回 `300` 输入与 `150` 输出的确定性函数，连续发起两次问答后核对进度比 `0.5` 到满额 `2/2`、触发原因 `call_limit` 且 `today_cost == 0.0`；发起第 3 次时断言在发包前就抛出 `BudgetExceededError`（`len(upstream_calls)` 严格维持 `2`），同时后台任务 `title` 与 `summarize` 路由自动退回 `mock`。

```python
    upstream_calls = []

    async def fake_complete(self, req):
        upstream_calls.append(req.purpose or "chat")
        return ChatResult(text="你好", tool_calls=[], usage=Usage(input=300, output=150, cached=0), stop_reason="stop")

    monkeypatch.setattr("app.providers.openai_compat.OpenAICompatProvider.complete", fake_complete)

    llm = registry.llm_for("chat")
    assert llm.id == sub_m["id"]

    # 第 1、2 次调用正常通过
    asyncio.run(llm.complete([Message("user", "第一问")], purpose="chat"))
    st1 = client.get("/api/system/budget").json()["status"]
    assert st1["subscription"]["show_usd"] is False
    assert st1["subscription"]["calls"] == 1
    assert st1["subscription"]["call_limit"] == 2
    assert abs(st1["subscription"]["call_ratio"] - 0.5) < 1e-6
    assert st1["subscription"]["tokens"] == 450
    assert st1["subscription"]["exceeded"] is False
    assert st1["payg"]["cost"] == 0.0
    assert st1["today_cost"] == 0.0

    asyncio.run(llm.complete([Message("user", "第二问")], purpose="chat"))
    st2 = client.get("/api/system/budget").json()["status"]
    assert st2["subscription"]["calls"] == 2
    assert st2["subscription"]["tokens"] == 900
    assert st2["subscription"]["calls_exceeded"] is True
    assert st2["subscription"]["exceeded"] is True
    assert st2["subscription"]["reason"] == "call_limit"
    assert st2["today_cost"] == 0.0

    # 第 3 次调用触发次数熔断：抛出 BudgetExceededError 且上游请求数严格保持 2
    with pytest.raises(registry.BudgetExceededError) as exc_info:
        asyncio.run(llm.complete([Message("user", "第三问")], purpose="chat"))
    assert isinstance(exc_info.value, ProviderError)
    assert len(upstream_calls) == 2
    # 后台辅助任务同步自动熔断到 mock
    assert registry.llm_for("title").id == "mock"
    assert registry.llm_for("summarize").id == "mock"
```

**第 3 步：放开次数上限转测 Token 配额熔断，验证两把闸门独立精准生效**。随后把次数上限改回 `0`（不限）并将 Token 上限设为 `1000`（当前已用 `900`），确认熔断立刻解除；再完成第 3 次问答使总 Token 升至 `1350` 后，断言 `tokens_exceeded is True`、`reason == "token_limit"`、`today_cost == 0.0`，且第 4 次请求被硬拦截使上游调用数严格止步于 `3`。

```python
    # 放开次数上限（0=不限），改测 Token 配额上限（900 已用，设 1000，再跑一次 +450=1350 -> 触发 Token 熔断）
    cfg_tok = client.put("/api/system/budget", json={
        "subscription_daily_call_limit": 0,
        "subscription_daily_token_limit": 1000,
    })
    assert cfg_tok.status_code == 200
    assert cfg_tok.json()["status"]["subscription"]["exceeded"] is False

    asyncio.run(llm.complete([Message("user", "放开后一问")], purpose="chat"))
    assert len(upstream_calls) == 3
    st3 = client.get("/api/system/budget").json()["status"]
    assert st3["subscription"]["tokens"] == 1350
    assert st3["subscription"]["tokens_exceeded"] is True
    assert st3["subscription"]["exceeded"] is True
    assert st3["subscription"]["reason"] == "token_limit"
    assert st3["subscription"]["show_usd"] is False
    assert st3["today_cost"] == 0.0

    with pytest.raises(registry.BudgetExceededError):
        asyncio.run(llm.complete([Message("user", "超 Token 限额")], purpose="chat"))
    assert len(upstream_calls) == 3
```

---

#### 真实测试 2：隐私双独立锁、旧别名双向兼容与局域网细粒度开关契约

对应测试：[backend/tests/test_privacy_dual_locks.py](../../backend/tests/test_privacy_dual_locks.py#L10-L92) 中的 `test_privacy_dual_locks_schema_and_preferences_api()`。

**第 1 步：核对出厂默认安全基线与只读接口完整返回**。首先校验 `PrivacyPrefs` 默认实例与后端单一真值辅助函数：私密目录保护默认开启、纯断网模式与全部三项局域网放行开关默认关闭，再通过 `GET /api/system/preferences` 确认接口对外投影与内部配置严丝合缝。

```python
def test_privacy_dual_locks_schema_and_preferences_api(client):
    from app import config

    # 1) 默认值检查：私密目录保护默认开启，纯断网模式默认关闭，局域网放行默认关闭
    defaults = config.PrivacyPrefs()
    assert defaults.private_vault_enabled is True
    assert defaults.airgapped_offline is False
    assert defaults.local_only is False
    assert defaults.allow_lan_services is False
    assert defaults.allow_lan_ollama is False
    assert defaults.allow_lan_webdav is False
    assert defaults.private_folders == ["_private"]

    assert config.is_private_vault_enabled() is True
    assert config.is_airgapped_offline() is False
    assert config.is_lan_allowed() is False
    assert config.is_lan_allowed("ollama") is False
    assert config.is_lan_allowed("webdav") is False

    # GET /api/system/preferences 返回完整双锁字段
    r0 = client.get("/api/system/preferences")
    assert r0.status_code == 200
    pr0 = r0.json()["privacy"]
    assert pr0["private_vault_enabled"] is True
    assert pr0["airgapped_offline"] is False
    assert pr0["local_only"] is False
    assert pr0["allow_lan_services"] is False
```

**第 2 步：交叉拨动两把隐私锁及历史 `local_only` 别名，证明彻底解耦且向后兼容**。先单独关闭 `private_vault_enabled` 确认 `airgapped_offline` 不受影响；再开启 `airgapped_offline` 确认既不会私自把 `private_vault_enabled` 翻回 `True`，又能把旧字段 `local_only` 同步为 `True`；最后用旧别名 `local_only: False` 与 `True` 反向驱动，确认旧客户端升级期间行为完全兼容。

```python
    # 2) 两把锁严格独立：关闭 private_vault_enabled 不影响 airgapped_offline
    r1 = client.put("/api/system/preferences", json={"privacy": {"private_vault_enabled": False}})
    assert r1.status_code == 200
    pr1 = r1.json()["privacy"]
    assert pr1["private_vault_enabled"] is False
    assert pr1["airgapped_offline"] is False
    assert pr1["local_only"] is False
    assert config.is_private_vault_enabled() is False
    assert config.is_airgapped_offline() is False

    # 3) 开启 airgapped_offline 不强制改写 private_vault_enabled，且同步 local_only 别名
    r2 = client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
    assert r2.status_code == 200
    pr2 = r2.json()["privacy"]
    assert pr2["private_vault_enabled"] is False
    assert pr2["airgapped_offline"] is True
    assert pr2["local_only"] is True
    assert config.is_private_vault_enabled() is False
    assert config.is_airgapped_offline() is True

    # 4) 恢复 private_vault_enabled=True，并通过 legacy local_only=False 关闭断网
    r3 = client.put("/api/system/preferences", json={"privacy": {"private_vault_enabled": True}})
    assert r3.status_code == 200
    assert r3.json()["privacy"]["airgapped_offline"] is True

    r4 = client.put("/api/system/preferences", json={"privacy": {"local_only": False}})
    assert r4.status_code == 200
    pr4 = r4.json()["privacy"]
    assert pr4["private_vault_enabled"] is True
    assert pr4["airgapped_offline"] is False
    assert pr4["local_only"] is False
    assert config.is_private_vault_enabled() is True
    assert config.is_airgapped_offline() is False

    # 5) 再次用 legacy local_only=True 开启断网
    r5 = client.put("/api/system/preferences", json={"privacy": {"local_only": True}})
    assert r5.status_code == 200
    pr5 = r5.json()["privacy"]
    assert pr5["airgapped_offline"] is True
    assert pr5["local_only"] is True
    assert pr5["private_vault_enabled"] is True
    assert config.is_airgapped_offline() is True
```

**第 3 步：验证细粒度 `allow_lan_ollama` 与全局 `allow_lan_services` 的最小权限边界**。单独开启 `allow_lan_ollama` 时，`is_lan_allowed("ollama")` 为真，但 `webdav` 与全局查询依然保持 `False`，绝不扩大攻击面；仅当用户显式开启总开关 `allow_lan_services` 后，全局与 `webdav` 才同步放行。

```python
    # 6) 局域网服务放行开关（细粒度 + 全局）
    r6 = client.put("/api/system/preferences", json={"privacy": {"allow_lan_ollama": True}})
    assert r6.status_code == 200
    assert config.is_lan_allowed("ollama") is True
    assert config.is_lan_allowed("webdav") is False
    assert config.is_lan_allowed() is False

    r7 = client.put("/api/system/preferences", json={"privacy": {"allow_lan_services": True}})
    assert r7.status_code == 200
    assert config.is_lan_allowed() is True
    assert config.is_lan_allowed("webdav") is True
```

#### 后续规划补充的专项回归用例

1. **`test_fallback_cost_uses_active_model_price`**：主模型单价 `(10.0, 30.0)` 模拟 `503` 耗尽后切至备选模型单价 `(0.5, 1.5)`，消耗 `1,000` 输入与 `1,000` 输出，断言 `traces` 记录的 `model_id` 为备选模型且 `cost` 等于 `0.0020` USD。
2. **`test_preset_integrity_and_zero_hardcoded_models`**：遍历前后端各 24 家预置，断言每条满足 `model == ""`、`consoleUrl !== baseUrl`、零竞品参考仓名称且国内按量与套餐端点互异。
3. **`test_batch_group_update_delete_and_cascade_cleanup`**：同 `base_url` 下建 3 个模型并绑定路由与会话，批量换密再批量删除后断言路由复位 `mock`、会话解绑、凭据与健康缓存全清。
4. **`test_reset_user_data_preserves_models_routes_and_keys`**：预置真实模型、自定义路由与追踪记录后调用重置接口，断言 `traces` 清空且模型、路由与密钥完整保留。

---

### 8.3 人工验收、故障注入与排查技巧

#### 桌面端与手机端核心手测步骤

在桌面端（`1440×900` 或 `1280×800`）验收时，应依次核验六项闭环：进入设置页模型服务面板确认零横向溢出；点击接入主流平台依次切换按量、包月、Anthropic 原生与本机离线，确认 24 家分三组呈现、官网与教程和只读 API 地址分离、选本机离线隐藏密钥框并显示端口芯片；填入有效密钥点击查找模型勾选 2 个模型保存，再点分组卡新增模型确认自动复用同组密钥；点击顶部一键验活并分别对有效与错误密钥模型点测速、测试批量修改与删除，确认失效密钥标红且跳过本地模型、批量删除不影响 `mock`；切至对话点圆环浮窗验证缓存标签、五分段占比条与双滑块刷新持久化；最后在模型服务顶部核对双轨预算看板的逻辑日切点、包月无假美元进度条、参考价目表编辑、11 槽路由展开及设置后台调用上限为 `1` 后后台平滑熔断退回 `mock` 零 Ollama 唤醒。

在手机端（`390×844` 或 `360×780` 及 Android 真机）验收时，重点检查四项：打开手机模型设置接入一个超长 ID 模型确认 360px 宽度下自动折行零溢出；选择手机本机端侧 GGUF 免填密钥保存成功，且全页 DOM 零明文回环或局域网数字 IP；在真机脱离电脑局域网流式问答、中途点击停止立即断流，杀进程重开后验证 Keystore 持久化无需重填密钥；在对话页点圆环按钮验证明细抽屉默认收起且上滑平滑展开，不压盖底部圆形功能球。

#### 常见边界与故障注入对照

| 故障或边界场景 | 模拟注入方法 | 预期系统表现 |
|---|---|---|
| **空库冷启动** | 使用全新隔离 `KW_DATA` 启动 | 自动写入 `mock` 与 11 槽默认路由，界面标注离线演示模式，全部页面零报错 |
| **大表 `traces` 聚合** | 批量写入 10,000 条追踪记录后请求 `/api/system/usage` 与 `get_budget_status()` | SQL 聚合耗时小于 `100ms`，无全表内存暴涨 |
| **断网或上游超时** | 指向不可达测试端口或模拟 `httpx.TimeoutException` | 首包前按 `(0.55s, 1.35s)` 重试 2 次并切备选模型，全失败返回可重试中文报错 |
| **密钥失效（`401` 或 `403`）** | 将测试模型密钥改为无效串 | 判定非瞬态故障立即返回脱敏报错，不浪费退避重试时间 |
| **并发多标签写模型与路由** | 并发提交 `POST /api/system/models` 与 `PUT /api/system/routes` | SQLite WAL 与 `busy_timeout=5000` 下无锁表报错，同签名模型幂等去重 |
| **跨主机窃密、DNS 失败与内网 SSRF** | 传跨源 `inherit_from_model_id` 或关局域网开关传私网、回环、元数据与 DNS 失败地址 | 跨主机不附带密钥，内网与 DNS 异常均失效关闭拦截返回 `ok=False`，非回环返 `403` |
| **后台触顶与本地模型锁** | 注册本地 Ollama 但不绑定后台路由，触顶后运行记忆浓缩与摘要 | 后台自动退回 `mock`，本机 Ollama 零唤醒、处理器零额外占用 |
| **系统钥匙串不可用** | 环境变量屏蔽 `keyring` 后保存密钥 | Windows 转入 DPAPI 密文库，非 Windows 退回进程内存，零明文 `secrets.json` 落盘 |
| **三语切换与减少动效** | 切换 `zh-CN`、`en`、`ja` 与开启 `prefers-reduced-motion: reduce` | 面板按钮、缓存标签与直连提示同步切语种；角色伴跑与阻尼动效降级为瞬时切换 |

#### 现场排障常用检查点

1. **实时接口速查**：访问 `/api/system/models` 核查 `has_key`、`billing_mode`、`billing_track`、`is_local`、`key_storage`、`health` 与 11 槽 `routes`；访问 `/api/system/budget` 检查双轨配置、实时进度与默认参考价表；访问 `/api/system/usage?days=7` 核对 `today.bg_throttled`、`usd_exceeded`、`calls_exceeded` 与 `by_purpose`；访问 `/api/harness/traces?limit=50` 检查单次模型、Token、费用与脱敏报错。
2. **离线线缆无损抓包**：借助 [replay.py](../../backend/app/harness/replay.py) 的 `ReplayCaptureProvider` 截获发往 OpenAI 与 Anthropic 适配器的 `ChatRequest`，零花费核对静态前缀、工具排序与思考档位。
3. **凭据后端核验**：依据 `GET /api/system/models` 中的 `key_storage`（`keyring`、`dpapi` 或 `ephemeral`）与 `has_key` 定位存储路径，严守 `L-02` 不导出明文。
4. **浏览器与真机 DevTools**：在 Network 过滤对话 EventStream 帧查看 `context`、`notice`、`usage` 中的 `provider_cached`、`prefix_reused`、`static_prefix_sha256` 与 `cost`；在 Local Storage 核查 `kw_direct_providers_v2`、`kw_direct_active_model_v1` 与 `kw_effort_mem_v1:*`；Android 真机通过 `chrome://inspect` 确认原生桥 `window.KnowWeaveNative.setSecret` 可用。
5. **隔离复现熔断**：在 `KW_TESTING=1`、独立 `KW_DATA` 与 `18765` 以上端口调用 `PUT /api/system/budget` 设置限额为 `1` 并写入 1 条追踪，即可立即可视化复现熔断与 `rollover_hour=0` 日切清零。

---

## 9. 参考项目与借鉴思路

| 名称 | 类型 | 公开链接 | 具体借鉴点 | 对应本方案章节 |
|---|---|---|---|---|
| **LiteLLM** | 开源项目 | https://github.com/BerriAI/litellm 与 https://github.com/BerriAI/litellm/blob/main/model_prices_and_context_window.json | 操作级故障转移与预算级降级解耦；降级后按实际提供服务的模型核算费用；结构化模型单价与上下文窗口映射表 | 3.3、3.4、3.6、第 11 节 |
| **Portkey AI Gateway** | 开源项目 | https://github.com/Portkey-AI/gateway | 声明式错误码驱动指数退避重试、优先级链式主备切换及基于会话标识的粘性路由策略 | 3.4、第 6 节 |
| **OpenRouter API & Routing** | 标杆产品 | https://openrouter.ai/docs/quickstart | 模型选择与供应商容灾双层解耦、数组化回退链、失败主请求零计费与统一实时目录检索体验 | 3.1、3.3、3.4 |
| **RouteLLM（arXiv:2406.18665）** | 论文与开源项目 | https://arxiv.org/abs/2406.18665 与 https://github.com/lm-sys/RouteLLM | 基于人类偏好数据在强弱模型间动态分流，指导知络从静态 11 槽路由向复杂度轻路由演进 | 3.3、第 11 节 |
| **Anthropic Prompt Caching 官方文档** | 标准文档 | https://docs.anthropic.com/en/docs/build-with-claude/prompt-caching | `tools`、`system`、`messages` 三断点临时缓存顺序、5 分钟 TTL、`1.25×` 缓存写加价与 `0.1×` 缓存读折扣计费模型 | 3.5、3.6 |
| **OpenAI Prompt Caching 官方指南** | 标准文档 | https://platform.openai.com/docs/guides/prompt-caching | 静态前缀满 `1024` Tokens 自动触发缓存、`prompt_cache_key` 会话级热缓存路由及缓存命中遥测字段 | 3.5、3.7 |
| **Tiktokenizer** | 交互工具站 | https://tiktokenizer.vercel.app/ | 实时分段 Token 高亮、结构化占比展示与提示词成本即时可视化，启发上下文圆环五分段进度条与费用明细看板 | 3.6、3.7 |
| **SmolChat-Android、Keyquill 与 DSH Reasoning Effort** | 开源项目与组件 | https://github.com/shubham0204/SmolChat-Android 、https://github.com/R-Okauchi/keyquill 与 https://github.com/HanaAyane/dsh-reasoning-effort | 手机端侧 GGUF 免密推理接入、BYOK 端侧加密密钥架构与模型家族自适应磁吸思考滑块交互（遵守 `L-10` 仅借鉴思路，零代码与品牌照搬） | 3.7、3.8 |

---

## 10. 历史问题与踩坑复盘

本模块完整历史问题归档于 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md)（直属 `KW-077` 至 `KW-087` 共 11 条与跨模块强关联 9 条）。核心复盘与固化防线如下表所示：

| 问题编号 | 历史故障摘要 | 当前核验状态 | 工程教训与长效防护 |
|---|---|---|---|
| `KW-077` | 模型改名重复堆叠、残留套餐或档位标签、选择器误高亮越界、缺按供应商批量运维 | 已修复 | 合并严格按 `(provider, base_url, model)` 与稳定 `id` 锚定；落地分组批量改删接口与限高下拉 |
| `KW-078` | 写死过时推荐模型、把 API 地址当官网、混入竞品品牌名、按量与套餐未拆分 | 已修复 | 清零硬编码模型清单与竞品名，拆分为 24 家官方预置并严格分离官网、教程与只读 API 地址 |
| `KW-079` | 同 API 无法直接加模型、前端跨域请求 `/models` 被 CORS 拦截且无法复用后端密钥 | 已修复 | 桌面端目录探测一律走后端代理 `/api/system/models/discover` 并按同源三元组继承密钥 |
| `KW-080` | 手机强依赖电脑局域网无法独立问答；端侧 GGUF 首版字段错位无法免密保存 | 已修复 | 落地 Android 原生桥（`AndroidKeyStore` AES-256-GCM 与原生流式通道）及 `ondevice_gguf` 免密端口接入 |
| `KW-081` | 手机连电脑默认绕经中转延迟高、双端默认标签冲突、长模型 ID 在 360px 破格 | 已修复 | 确立手机已配直连优先与电脑掉线自动回退手机直连策略，布局改 `minmax(0, 1fr)` 与自动折词 |
| `KW-082` | 多个已配云端密钥失效返 `401`，界面缺少分组级一键验活与高亮标红 | 已修复 | 落地 `/api/system/models/health-check` 与 `#btnHealthCheckAllModels`，并发标红失效项、跳过本地并在换密后清缓存 |
| `KW-083` | 固定提示开销重、Qwen3 无上限隐藏思考拖慢 30 至 55 秒、KV 缓存命中率低、文案含糊 | 已修复 | 压减固定开销 41%、为 Qwen3 施加默认思考封顶 `1024` 与 `768`、对齐三断点缓存并统称缓存命中与未命中 |
| `KW-084` | 思考预算耗尽 `max_tokens` 腰斩 `stepboard` 围栏导致裸 SVG 变黑 | 已修复 | 适配层强制余量 `thinking_budget + 4096`，白板场景提至 `>=16384`（协同技能或 RAG 时 `>=20480`）并自动闭合断流围栏 |
| `KW-085` | 设主模型仅改前台 3 槽，导致总结、抽取、命名与核查停留在 `mock` 生成空洞笔记 | 已修复 | 后端自动继承 7 类任务并在设置页落地全部 11 槽独立分工表（`#kwTaskRoutesDetails`） |
| `KW-086` | 模拟模型串题、零来源造假 `[1]`、`extra` 为 `dict` 崩溃、工具续轮丢教学模式 | 部分修复 | 分学科响应、零造假与 `dict` 兼容已修；多步工具续轮透传教学处理器留作轻量 P1 |
| `KW-087` | 单轮后台隐式调用过多、静默借用付费主力、Anthropic 缓存写漏计费、单价全零、缺预算键与 UTC 日切 | 已修复 | 抽离 [budget.py](../../backend/app/providers/budget.py) 与 `DualTrackBudgetConfigSchema`，落地双轨预算、20 项参考价表、全口径计费、逻辑日切与后台本地模型绝对禁用锁 |
| `KW-054`、`KW-063`、`KW-073`、`KW-091`、`KW-144`、`KW-162`、`KW-163`、`KW-166`、`KW-167` | 跨模块关联故障：GLM-5 思考覆盖、Anthropic 多步漂移、独立重排路由、MCP 工具名转义、双端资产漂移、禁露内网 IP、明文密钥与弱兜底、SSRF 与 `local_only` 混淆 | 已修复 | 全部 P0 项已收口：DPAPI 零明文落盘、`minSdk 23` 零 `b64:`、失效关闭式 SSRF、隐私双独立锁与 179 份双端资源零漂移 |

---

## 11. 计划与实码差异及后续待办

### 11.1 2026-12-14 已收口校准记录

| 收口维度 | 历史差异 | 2026-12-14 实码收口结果 | 核验依据 |
|---|---|---|---|
| **桌面凭据与 DPAPI 缓存** | `keyring` 不可用时写明文 `secrets.json` | 抽离 [secrets.py](../../backend/app/providers/secrets.py)：OS `keyring`、带 `(path, mtime_ns, size)` 缓存且损坏失效关闭的 Windows DPAPI 与进程内存，自动迁移清除历史明文 | `test_dpapi_and_model_ssrf.py`、`test_arch_deepening_c3_to_c7.py`、Layer 3A |
| **Android `minSdk 23+` 与零 `b64:`** | `minSdk=22`、保留 `b64:` 与全局明文流量 | 升至 `minSdkVersion = 23`，抽离 [SecretVaultCodec.java](../../mobile/android/app/src/main/java/ai/knowweave/app/SecretVaultCodec.java) 强制 AES-256-GCM 零 `b64:`，落地分域 `network_security_config.xml` 与失效关闭签名 | `test_release_packaging_and_four_layer_gate.py`、Gradle 单测 8 项、Layer 3H |
| **失效关闭式 SSRF 与局域网开关** | 模型发现 DNS 失效放行且默认放行私网 | 发现、运行态与重排统一委托 [net_guard.py](../../backend/app/net_guard.py)（拦截 `*.internal`、元数据、CGNAT、DNS 失败与 `3xx` 跳转），仅显式开关后放行受控局域网 | `test_dpapi_and_model_ssrf.py`、`test_ssrf_fail_closed.py`、`test_audit2_security_and_reliability.py` |
| **隐私双独立锁** | 混用单一 `privacy.local_only` | `PrivacyPrefs` 拆分 `private_vault_enabled`（默认 `True`）与 `airgapped_offline`（默认 `False`，兼容 `local_only`），异常时失效关闭 | `test_privacy_dual_locks.py`、`test_audit1_backend_security_and_isolation.py` |
| **双轨预算、参考价表与逻辑日切** | 单价全零、缺预算键、UTC 日切、漏算记忆与检索 | 抽离 [budget.py](../../backend/app/providers/budget.py) 与 `DualTrackBudgetConfigSchema`，落地 20 项可编辑参考价表、包月零假美元进度条、全口径汇总、`logical_today()` 与 `#kwDualTrackBudgetCard` | `test_budget_and_local_lock.py` 9 项、`test_settings_and_rollover.py` 9 项、Layer 3I-4 |
| **后台本地模型绝对禁用锁** | 无硬锁防止后台私自拉起本机 Ollama | `check_local_model_lock()` 覆盖路由、降级、执行与一键验活，未显式路由本地模型时请求数恒为 `0` | `test_budget_and_local_lock.py` |
| **云端首屏引导、一键验活与 11 槽界面** | 缺云端引导、`KW-082` 缺验活、缺 11 槽界面 | 落地 Step 0 云端与包月引导、诚实离线演示标牌、并发验活接口、`#kwTaskRoutesDetails` 11 槽分工表与模型编辑器单价同步 | 工单 06 双视口实测全绿 |
| **降级计费归属、Anthropic 思考流与思考持久化** | 降级按主模型计费、Anthropic 未透传 `thinking_delta` | 流式与同步入口改传 `model_override=active_model`；Anthropic 完整透传 `thinking_delta`；`agent.py` 持久化 32K 思考轨迹与 `thinking_ms` | `test_five_ux_fixes_regression.py`、[registry.py](../../backend/app/providers/registry.py#L1627)、[anthropic.py](../../backend/app/providers/anthropic.py#L177-L192) |
| **双端静态资源同步（`KW-144`）** | `frontend/` 与 `mobile/www/` 存在 7 文件漂移 | 同步后 179 份文件 SHA-256 完全一致，并由 `scripts/preflight.py` Layer 3B 强制门控 | Layer 3B 全绿 |

### 11.2 当前剩余待办清单（仅保留未闭环项）

#### 人工发版签收（工单 26）

1. **`H-01` Android 正式版 `.jks` 签名与物理真机冒烟**：涉及本地私有 `mobile/android/keystore.properties`（严禁入库）与 `mobile\build_apk.bat release`。受当前宿主机未配置正式发版签名库与未连接物理 Android 手机限制，待发版负责人配置签名执行正式打包，并在 Android 6.0 及以上真机完成 `AndroidKeyStore` 密钥持久读写与局域网配对实测。

#### P1（体验与边缘一致性细化）

2. **`P1-1` 统一遗留预算表单与 24 预置展示**：将 [studio_harness_panel.js](../../frontend/js/studio_harness_panel.js#L1605-L1687) 旧版预算保存按钮由 `PUT /api/harness/settings` 统一改调 `PUT /api/system/budget` 并修正离线回退 `context_budget` 由 `24000` 对齐至 `16000`；移除 [studio_models_panel.js](../../frontend/js/studio_models_panel.js#L1257-L1260) 中 `openModelEditor` 快捷胶囊的 `presets.slice(0, 14)` 截断以展示全部 24 家预置。验收标准为双设置入口完全同源持久无漂移，单模型编辑器可直选全部 24 家。
3. **`P1-2` 双端思考参数细节、移动端知识库 `allow_cloud` 与回退策略补齐**：调整 [anthropic.py](../../backend/app/providers/anthropic.py#L138) 使会话 `reasoning_effort` 优先于静态 `extra.body`；在 [mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js#L1325-L1344) 的 `retrieveLocalDirectRag()` 中补齐 `d.allow_cloud === false` 过滤，并将移动端 Qwen3 映射与 GLM-5 转换对齐后端；消费弹窗已保存的 `retryPolicy` 字段并补充前端 `model_fallbacks` 编排入口；补齐 `KW-086` 模拟模型工具续轮透传教学模式处理器。验收标准为移动端直连零泄漏禁上云库片段、`retryPolicy="none"` 模拟 429 仅请求 1 次且 Anthropic 静态参数不覆盖用户滑块。

#### P2（Phase 5 中长期按需演进）

4. **`P2-1` 跨端合并移动端直连脱敏用量与订阅周期多级预警**：扩展周度与月度套餐配额多档提醒线，通过 IndexedDB 汇总移动端直连调用脱敏 `usage`（零密钥）并在跨端同步时并入全局账单。验收标准为手机离线直连 3 轮后同步电脑，电脑端 `/api/system/usage` 准确合并计入该 3 轮消耗。
5. **`P2-2` 零额外模型的启发式复杂度轻路由与三档路由预设**：在 `chat` 槽位内提供可选规则级强弱模型轻路由（短查询走高性价比快模型，长证明、代码与白板走旗舰模型），并在 `#kwTaskRoutesDetails` 提供省钱、质量与显式本地一键预设，继续严格遵守后台本地模型禁用锁。验收标准为在 50 条混杂难易度样本上额外路由延迟小于 `5ms`、总估算费用降低不少于 30%。
