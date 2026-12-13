# 专项子方案 09：模型服务、任务路由与 Token 预算控制设计

| 文档属性 | 内容说明 |
|---|---|
| **隶属总框架** | [知络总架构与板块规划书](../总架构与板块规划书.md)（v6.0） |
| **分工定位** | 负责多厂商大模型协议适配、桌面与移动端强密钥隔离（系统钥匙串/Windows DPAPI 与 Android `minSdk 23+` Keystore）、24 家预置平台接入与 Fail-Closed SSRF 模型发现、11 类前后台任务路由、严格后台本地模型锁、双轨 Token 预算控制（包月配额与按量参考价表）、`rollover_hour=0` 本地日切及内容隔离与 `airgapped_offline_mode` 分治 |
| **当前状态** | `[部分落地]`（后端 3 类协议适配、24 家预置、11 槽路由表、瞬态重试降级、Anthropic 缓存读写计费、日预算框架与移动端 Keystore 直连已落地；`kw.sqlite` 7 模型单价全 `0.0` 与双轨配额/内置参考价表、`seed.py` 预算默认键补全、`"memory"`/`embed`/`rerank` 全口径计费、`rollover_hour=0` 对齐、严格后台本地模型锁、`secrets.json` 明文兜底退场与 Android `minSdk 23+`、Fail-Closed SSRF 与局域网显式开关及 `airgapped_offline_mode` 拆分解耦待收口，详见第 11 节） |
| **核心代码范围** | [registry.py](../../backend/app/providers/registry.py)、[base.py](../../backend/app/providers/base.py)、[openai_compat.py](../../backend/app/providers/openai_compat.py)、[anthropic.py](../../backend/app/providers/anthropic.py)、[mock.py](../../backend/app/providers/mock.py)、[system.py](../../backend/app/api/system.py)、[seed.py](../../backend/app/harness/seed.py)、[main.py](../../backend/app/main.py)、[agent.py](../../backend/app/harness/agent.py)、[context.py](../../backend/app/harness/context.py)、[studio_models_panel.js](../../frontend/js/studio_models_panel.js)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)、[mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js)、[reasoning_context_panel.js](../../frontend/js/reasoning_context_panel.js)、[chat_view.js](../../frontend/js/chat_view.js)、[MainActivity.java](../../mobile/android/app/src/main/java/ai/knowweave/app/MainActivity.java)、[variables.gradle](../../mobile/android/variables.gradle) |
| **最后核验日期** | 2026-12-13（基于 2026-12-12 实码与 `kw.sqlite` 实库核验；后端回归 `210 passed`，覆盖 22 个测试文件；并依据 2026-12-13 v6.0 总控及 ADR 0001/0005 完成目标态校准） |
| **关联子方案** | [06 记忆与上下文](./06_记忆系统与上下文工程设计.md)、[07 知识库与 RAG](./07_知识库选择、零Token路由与可信RAG设计.md)、[08 联网搜索](./08_联网搜索与网页内容抓取引擎设计.md)、[10 Harness 内核](./10_Agent_Harness工程内核与项目实战设计.md)、[17 多客户端架构](./17_多客户端适配与多端口运行架构设计.md)、[18 跨设备同步](./18_跨设备加密同步与备份还原设计.md)、[19 全站参数字典](./19_全站可调参数总字典与场景调优手册.md)、[20 安全与质量门禁](./20_安全隐私纵深、测试评测与工程质量门禁设计.md)、[21 问题全量汇总](./21_项目问题与错误全量汇总.md) |

---

## 1. 目标与验收效果

**一句话目标**：通过统一任务句柄、分端密钥隔离、多协议弹性降级与可观测 Token 预算护栏，让学习者在桌面端、手机端和纯离线环境下都能低延迟、低成本且安全地使用任意合规大模型。

**可测量验收效果**：

1. **公开版零门槛引导与零写死清单**：未配置真实 Key 前提供零报错离线演示体验，首屏引导优先面向云端强模型与包月套餐（Token Plan / Coding Plan）；内置 24 家已验证官方预置（国内 13 家拆开按量与 Token Plan / Coding Plan + 国外 10 家 + 本机/端侧离线 1 家），全部预置 `model=""` 且 `consoleUrl !== baseUrl`；调用 `POST /api/system/models/discover`（14s 超时）实时拉取可用模型目录并自动推断上下文窗口，单组 API 支持批量改密、改址与一键删除。
2. **双轨预算控制、全口径计费与严格本地模型锁（ADR 0005）**：通过 `task_routes` 表独立管理 11 类任务槽位；针对包月/本地零费率模型按「每日调用次数 + Token 配额进度条」管控，针对按量付费模型自动匹配可改内置参考价目表按金额熔断；将 `"memory"`、`embed`、`rerank` 全额计入消费并统一按可定制 `rollover_hour`（默认 `0` / `00:00`）日切；未获用户显式选定本地模型时严格锁定后台跳过本地 Ollama，保障主对话（`chat`/`tutor`/`quiz`）连续可用。
3. **高可用容错与低延迟缓存**：首包前遇到 408/429/5xx/超时/断连时，按 `(0.55s, 1.35s)` 抖动重试最多 2 次并自动切换最多 2 个真实备选模型（发出 `notice` 提示）；已吐出任意正文或工具调用后保持单次流语义，避免重复拼接。静态前缀冻结配合三断点缓存（Anthropic）或 `prompt_cache_key`（OpenAI）使多轮对话缓存命中率达到 75%–85%（历史实测第 3 轮 80.6%，5,120/6,349 tokens）。
4. **硬件级密钥安全、隐私双轨与 Fail-Closed SSRF（ADR 0001）**：桌面端优先写入 OS 钥匙串（`keyring` 服务名 `knowweave`），目标态禁用明文 `secrets.json` 降级而改用 Windows DPAPI 硬件加密或仅驻留会话内存并弹窗提示；Android 端升至 `minSdkVersion 23+` 强制使用 `AndroidKeyStore` 的 `AES-256-GCM` 密钥并移除 `b64:` 兼容分支；配置导出、跨端同步包与诊断包中明文密钥出现次数为 0；独立拆分「`_private`/`allow_cloud=False` 内容隔离」与「全局 `airgapped_offline_mode` 纯断网模式」；模型发现与 Rerank 接口采用 Fail-Closed SSRF 校验，默认拦截私网与 DNS 失败地址，仅在「允许连接局域网服务」显式开关开启后放行本地/局域网模型端口。
5. **移动端离线直连与双端路由协同**：手机端配置直连云模型或本机 GGUF 端口（默认 `8080` / Ollama `11434`）后，即使离开局域网也能独立流式对话；手机连上电脑且本机已有直连模型时优先走手机直连，电脑连接波动时自动无缝回退手机直连。

---

## 2. 子架构与数据流

```mermaid
flowchart LR
    subgraph Clients["双端交互与业务调用方"]
        PC["桌面业务模块 (chat / learn / notes / rag / memory)"]
        MOB["手机端前端 (chat_view.js + mobile_direct_llm.js)"]
        UI["设置与调节面板 (studio_models_panel / studio_harness_panel / reasoning_context_panel)"]
    end

    subgraph Gate["模型注册表、双轨预算与隐私安全闸门 (providers/registry.py)"]
        PRIV{"内容隔离 vs airgapped_offline_mode"}
        BUD{"双轨预算闸门 + 后台本地模型锁 (rollover_hour=0)"}
        ROUTE["task_routes 11类任务映射 + 前台主力继承"]
        RETRY["LLM 句柄: 瞬态重试 (0.55s/1.35s) + 最多2个真实备选降级"]
        KEY["密钥隔离层: keyring / 目标态 Windows DPAPI 或会话内存"]
    end

    subgraph BackendAdapt["后端 3 类协议适配层 (backend/app/providers/)"]
        OAI["OpenAICompatProvider (OpenAI/千问/DeepSeek/GLM/Kimi/Gemini兼容/Ollama)"]
        ANT["AnthropicProvider (原生 /v1/messages + 三断点 ephemeral 缓存)"]
        MOCK["MockProvider (零报错演示兜底 / 256维仅内存离线能力)"]
    end

    subgraph MobilePath["移动端独立直连通道 (minSdk 23+ 硬件强制)"]
        KS["AndroidKeyStore AES-256-GCM (MainActivity.java · 零b64降级)"]
        NHTTP["KnowWeaveNative 原生流式桥 (OpenAI / Anthropic / Gemini / 本机GGUF)"]
    end

    subgraph Store["持久化与可观测存储"]
        SQL[("SQLite: models / task_routes / traces / settings(seed补齐)")]
    end

    PC -->|"llm_for(task) / llm_by_id()"| PRIV
    PRIV -->|"纯断网: 仅已显式选定本地或mock"| ROUTE
    PRIV -->|"允许联网"| BUD
    BUD -->|"后台触顶或未选本地锁"| MOCK
    BUD -->|"预算正常"| ROUTE --> RETRY --> KEY
    KEY --> OAI & ANT & MOCK
    OAI & ANT & MOCK -->|"record_trace (含memory/embed/rerank)"| SQL
    UI <-->|"/api/system/models、routes、usage、discover(Fail-Closed SSRF)"| Gate
    MOB -->|"已配直连优先 / 电脑掉线兜底"| KS --> NHTTP
    MOB -.->|"未配直连时经局域网委托电脑"| PC
```

**架构说明**：

1. **统一抽象句柄**：桌面端全部上层模块只通过 `llm_for(task)`、`llm_by_id(model_id, task)`、`embed_texts(texts)`、`rerank_documents(query, docs)` 访问模型能力，按职责解耦业务与厂商 SDK。
2. **三层前置守卫**：请求在离开进程前依次经过内容隔离/纯断网闸门（目标态由 `airgapped_offline_mode` 与 `_private`/`allow_cloud=False` 分治，过渡实码对应 `is_local_only_mode()`）、双轨预算熔断器与后台本地模型锁（`get_budget_status()` + `rollover_hour=0` 本地切日）及 Fail-Closed SSRF 与主机同源校验（`_validate_discover_url()` / `find_stored_api_key()` + 局域网显式开关）。
3. **双轨执行引擎**：桌面端与局域网代调走 Python 后端 3 类适配层（`openai` / `anthropic` / `mock`）并落库 `traces`；手机端内置独立直连引擎，通过 `AndroidKeyStore` 加密读取密钥并经 `KnowWeaveNative` 原生 HTTP 流直连 3 种云协议或本机 GGUF 端口。
4. **缓存与思考协同**：后端与直连客户端统一采用静态系统前缀置顶、动态上下文挂尾部用户消息的布局，配合有序工具表、思考预算上限与输出余量预留，兼顾长回复完整度与高 KV 缓存命中率。

---

## 3. 功能规格与情节流程

### 3.1 双入口模型接入、24 家官方预置与实时模型发现 `[已落地]`

目的：让学习者通过紧凑模态小窗在 60 秒内完成主流平台或自定义网关接入，并始终从上游实时获取最新模型 ID。

- **触发**：用户在「设置 → 模型服务」点击顶部 `+ 接入主流平台`（`#btnOpenThirdPartyModal`）或 `自定义接口`（`#btnOpenCustomApiModal`），或点击已配供应商卡上的 `查找模型`（`[data-grp-discover]` / `[data-discover-direct-prov]`）。
- **流程**：
  1. **前端弹窗渲染**：[studio_models_panel.js](../../frontend/js/studio_models_panel.js) 调用 `openProviderSetupModal(mode, id, opts)` 弹出顶部双标签模态窗（`第三方模型提供商` 24 家分组下拉：国内 13 家拆开按量与 Token Plan / Coding Plan、国外 10 家、本机/端侧离线 1 家；`自定义模型 API` 支持协议选 `openai`/`anthropic`/`gemini`）。弹窗内严格分列 `访问官网（获取 Key）`（`consoleUrl`）、`接入教程`（`docsUrl`）与只读 `API 地址`（`baseUrl`），本地离线项切换为端口输入框（预设 `8080` 与 `Ollama 11434` 快捷芯片）并隐藏密钥输入框。
  2. **实时模型发现**：用户粘贴密钥（或留空继承同分组已存密钥）后点击「查找模型」，[mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js) 的 `fetchProviderAvailableModels()` 在桌面端或已连电脑时调用 `POST /api/system/models/discover`，在纯手机直连态下走原生桥直接请求上游目录接口。
  3. **后端安全探测与解析**：[system.py](../../backend/app/api/system.py) 转发至 [registry.py](../../backend/app/providers/registry.py) `discover_available_models()`：
     - `main.py` 中间件 `_guard_sensitive_local_origins` 校验来源为本机回环；
     - `_validate_discover_url()` 校验仅 `http/https`、拦截 `169.254.169.254` / `metadata.google.internal` / `metadata` 及链路本地/多播/保留 IP。**现状与目标态差异**：当前实码（[registry.py:290-328](../../backend/app/providers/registry.py#L290-L328)）未封堵 RFC1918 私网且在 `except OSError: pass` 处存在 DNS Fail-Open 放行；按 **ADR 0001** 目标态，`_validate_discover_url()` 须升级为 **Fail-Closed SSRF 校验**——默认拦截全部 RFC1918 私网、回环、CGNAT 及 DNS 解析失败主机，仅当用户在设置页显式开启「允许连接局域网服务（如本地 Ollama）」开关时才放行局域网与本机地址；
     - 显式 `api_key` 为空时调用 `find_stored_api_key()`，按 `_url_host_port()` 校验目标与源模型同主机同端口后才复用已存密钥；
     - 使用 `httpx.AsyncClient(timeout=Timeout(14.0, connect=8.0), follow_redirects=False)` 探测：Anthropic 调 `GET {root}/v1/models`（携带 `x-api-key` 与 `anthropic-version: 2023-06-01`），Gemini 调 `GET {root}/models?key=...` 并过滤 `supportedGenerationMethods` 含 `generateContent`，OpenAI 兼容探测 `/models` 与 `/v1/models`，本机端点空列表时追加探测 Ollama `GET {origin}/api/tags`；
     - 返回去重列表并为每项通过 `_infer_model_context_window()` 推断上下文窗口（识别 `2m`/`200k`/`gemini`/`claude` → `200000`、`deepseek` → `64000`、`0.5b..3b`/`gguf` → `16000`，默认 `128000`）。
  4. **勾选与双端落库**：用户勾选模型或手动输入接入点 ID（如火山方舟 `ep-...` / Azure 部署名）并保存，`persistProviderWithModels()` 先写入前端直连存储，再于桌面/已连电脑态调用 `POST /api/system/models-batch/sync-provider` 同步登记到后端 `models` 表与系统钥匙串。
- **用户可见效果**：弹窗在 100ms 内打开；点击「查找模型」后按钮呈加载态，1–4s 内弹出多选模型勾选框（带搜索过滤与推断窗口标签）；若上游返回鉴权错误或未公开目录，弹出脱敏中文警告（密钥自动替换为 `[REDACTED_KEY]`）并引导直接手动输入模型 ID；保存后供应商卡片即时刷新并显示「密钥已保存」绿色标签。
- **数据写回**：后端写入 SQLite `models` 表（同 `(provider, base_url, model)` 幂等原地更新并经 `cleanup_and_normalize_models()` 清理冗余标签与重复项）、系统 `keyring`（服务 `knowweave`）；移动端写入 `kw_direct_providers_v2` 及 `AndroidKeyStore`。
- **验收标准**：24 家预置全部满足 `model=""` 且 `consoleUrl !== baseUrl`；向 `/api/system/models/discover` 传跨主机 `inherit_from_model_id` 返回 `ok=False` 且抓包 `Authorization` 头为空；传 `http://169.254.169.254/latest/meta-data` 返回 `ok=False`；同 API 新增第 2 个模型无需重填密钥且在对话选择器中各自独立显示。

---

### 3.2 按供应商分组管理、单模型测速与批量运维 `[部分落地]`

目的：将同一 API 下的多个模型归组展示，支持统一改密改址、快捷追加、批量删除、重复项清理与单点连通性测速。

- **触发**：用户进入「设置 → 模型服务」展开「服务端模型与路由」，对任一供应商分组卡点击 `+ 新增模型`、`统一修改`、`统一删除`、`清理 N 个重复项`，或对单模型点击 `测速`、`编辑`、`删除`。
- **流程**：
  1. **分组聚合与筛选**：[studio_models_panel.js](../../frontend/js/studio_models_panel.js) `renderModels()` 调用 `GET /api/system/models`，按 `(sourceKind, provider, normBaseUrl)` 聚合成 `allServerGroups`，置顶包含默认 `routes.chat` 的分组，支持 `全部 / 主流平台 / 自定义` 分段过滤；对内网地址调用 `maskPrivateUrl()` 脱敏展示。
  2. **同 API 快捷追加**：点击 `+ 新增模型` 展开内联单行输入（模型 ID、可选显示名、窗口长度），提交 `POST /api/system/models`，后端 `save_model()` 通过 `find_stored_api_key()` 自动继承同组密钥。
  3. **分组批量修改与删除**：
     - 「统一修改」提交 `PUT /api/system/models-batch/group`（后端 `registry.batch_update_group()` 批量更新同组 `base_url`、`provider`、`extra.provider_label`、`extra.source_kind` 及 `api_key`，并执行去重归一化）；
     - 「统一删除」经二次确认模态框提交 `POST /api/system/models-batch/delete`（后端 `registry.batch_delete_models()` 跳过 `mock`，逐项级联将引用该模型的 `task_routes` 复位 `mock`、清空 `sessions.model_id` 并删除 `keyring` 凭据）；
     - 兼容未重启旧后端进程时前端遇 HTTP 404 自动降级逐条调用单模型 `PUT/DELETE /api/system/models/{id}`。
  4. **单模型测速**：点击 `测速` 触发 `POST /api/system/models/{model_id}/test`，后端 `registry.test_model()` 按模型类型分流探测：含 `embed` 调 `llm.embed(["测试"])` 返回向量维度 `dim`；含 `rerank` 调 `llm.rerank(...)` 返回 `scored` 条数；对话模型发送 `只回复两个字：你好`（`max_tokens=128`, `purpose="test"`, 关闭自动主备降级）返回真实 `latency_ms` 与回复样本。
- **用户可见效果**：快捷追加按 Enter 在 300ms 内完成并刷新卡片；单模型测速行内展开状态条，成功显示绿底 `连接正常 (XXX ms)`，失败显示红底脱敏错误（如 `HTTP 401`）；批量删除后同组卡片整体移除且受影响会话平滑回退默认路由。
- **数据写回**：更新 `models`、`task_routes`、`sessions` 表及系统钥匙串。
- **验收标准**：分组批量改密后组内全部模型 `has_key=True`；分组批量删除后数据库零孤儿 `task_routes` 引用且内置 `mock` 完好保留；`test_model` 对 `embed` 返回 `dim>0`、对 `rerank` 返回 `scored>=1`、对故障模型直报真实错误而不静默回退备选模型。
- **当前缺口（登记于第 11 节）**：尚缺分组级「批量验活 + 401 高亮标红」按钮（`KW-082`）、模型单价 `price_in`/`price_out` 编辑字段与可改内置参考价目表（实查 `backend/data/kw.sqlite` 现存 7 个模型单价全为 `0.0`），以及旧式单模型编辑弹窗 `openModelEditor` 仅展示了前 14 家预置（`presets.slice(0, 14)`）。

---

### 3.3 11 类前后台任务路由与默认主力继承 `[部分落地]`

目的：将前台高质量教学与后台轻量辅助、向量检索、重排解耦到 11 个独立槽位，实现成本与延迟的精准分工。

- **触发**：
  - 业务调用时由各模块调用 `llm_for(task)` / `llm_by_id(session.model_id, task)` / `embed_texts()` / `rerank_documents()`；
  - 配置变更时用户在模型卡片点击「设为默认」（`data-set-main-m`）或调用 `PUT /api/system/routes`。
- **流程**：
  1. **11 槽任务目录**（[registry.py](../../backend/app/providers/registry.py#L26-L38) `TASKS`）：
     | 类别 | 任务槽位（`task`） | 默认行为与实码继承策略 | 典型业务调用点 |
     |---|---|---|---|
     | 前台主力（4） | `chat`、`tutor`、`quiz`、`summarize` | 属于 `_REAL_MODEL_FALLBACK_TASKS`；槽位为 `mock` 时自动继承已启用的真实主力模型（`summarize` 同时受后台预算护栏约束） | `agent.py`、`api/learn.py`、`api/notes.py`、`session_end.py`、`web_engine.py`、`catalog_store.py` |
     | 后台辅助（5） | `extract`、`title`、`verify`、`filter`、`memory` | `extract`/`title`/`verify` 在 `_REAL_MODEL_FALLBACK_TASKS` 且在 `_AUX_BG_TASKS`；`filter` 在 `_AUX_BG_TASKS` 且保持不自动继承付费主模型；当前 `_AUX_BG_TASKS`（`registry.py:1191`）尚未纳入 `"memory"`，目标态统一将 `"memory"` 计入后台熔断并受「严格后台本地模型禁用锁」约束 | `session_end.py`、`hooks.py`、`rag/verify.py`、`context.py`、`memory/strategies.py` |
     | 检索专用（2） | `embed`、`rerank` | 当前实码 `embed` 失败时仍降级调用 256 维 `mock_embed`；`rerank` 在 `_AUX_BG_TASKS`；按 **ADR 0005** 目标态，`embed` 与 `rerank` 均纳入消费统计与后台本地模型禁用锁，未配置真实向量模型时跳过落盘伪向量写入并回退 FTS5/BM25（见 07 号方案） | `rag/kb.py`、`vault/store.py`、`graph/graph.py`、`context.py` |
  2. **路由解析顺序**（`registry.llm_for(task)`）：
     - 从 `task_routes` 读取 `route_id`，校验对应模型存在且 `enabled=1`，否则回退 `mock`；
     - 检查离线隐私闸门（当前实码 `is_local_only_mode()`；目标态拆分为仅在 `airgapped_offline_mode=True` 或命中 `_private`/`allow_cloud=False` 内容隔离时拦截云端模型，且严格遵守**后台本地模型禁用锁**：仅当用户显式将对应槽位或主路由配置为本地模型时才允许调度本地 Ollama/GGUF，否则直接回退 `mock` 而跳过私自唤醒本地模型）；
     - 若 `task in _AUX_BG_TASKS`（目标态含 `memory`、`embed`、`rerank` 管控），调用 `get_budget_status()`；若 `bg_throttled=True`（或包月配额/按量金额超限），云端后台任务直接降级至 `mock` 并返回（同时遵守后台本地模型锁）；
     - 若 `task in _REAL_MODEL_FALLBACK_TASKS` 且当前为 `mock`，在未被 `aux_use_paid_model=False` 或 `bg_throttled=True` 阻断时，调用 `_fallback_real_model(routes)` 按 `chat → tutor → quiz → 首个已启用非 embed/rerank 真实模型` 顺序自动继承。
  3. **会话级模型覆盖**：`agent.py` 使用 `llm_by_id(session.get("model_id"), task)`；对话模式下 `mode in ("tutor", "feynman", "quiz", "reading")` 映射为 `task="tutor"`，其余映射为 `task="chat"`；若 `airgapped_offline_mode=True`（当前过渡实码 `is_local_only_mode()`）或内容上下文含 `allow_cloud=False` 且会话所选为云端模型，自动强制回退 `llm_for(task)`。
  4. **前端一键默认**：点击「设为默认」调用 `PUT /api/system/routes`，一次性将 `chat`、`tutor`、`quiz`、`summarize`、`extract`、`title`、`verify` 7 槽设为所选模型，保留 `filter`、`memory`、`embed`、`rerank` 原配置。
- **用户可见效果**：设为主力模型后弹出提示「已设为对话、导师、刷题与深度笔记默认主力模型」，卡片高亮绿色 `默认` 标签；对话顶栏模型选择器同步显示「智能跟随默认」指向该模型。
- **数据写回**：写入 SQLite `task_routes` 表（单会话切换写入 `sessions.model_id`）。
- **验收标准**：`GET /api/system/models` 返回完整 11 项 `tasks` 与 `routes`；仅配置 `chat` 路由后 `llm_for("summarize")` 继承该真实模型而 `llm_for("filter")` 保持 `mock`；开启纯断网模式且用户未显式启用本地模型时，后台记忆与摘要任务零 Ollama 唤醒并稳定回退 `mock`。
- **当前缺口（登记于第 11 节）**：`studio_models_panel.js:1022-1031` 虽有 `#btnSaveRoutes` 事件监听，但尚未在页面渲染 11 槽独立下拉分工表及「省钱 / 质量 / 纯本地」三档一键路由预设；后端 `_AUX_BG_TASKS` 尚未包含 `"memory"`，且 `local_only` 与后台本地模型禁用锁待收口。

---

### 3.4 多协议流式适配、瞬态重试与主备自动降级 `[部分落地]`

目的：屏蔽 OpenAI 兼容、Anthropic 原生、Mock 与 Cross-Encoder Rerank 接口差异，并在上游限流、超时、参数不兼容或上下文超限时自动自愈。

- **触发**：上层调用 `llm.stream(...)`、`llm.complete(...)`、`llm.text(...)`、`llm.json(...)`、`llm.embed(...)` 或 `llm.rerank(...)`。
- **流程**：
  1. **协议转换与线缆工具名清洗**：
     - `OpenAICompatProvider`（[openai_compat.py](../../backend/app/providers/openai_compat.py)）请求 `POST {base}/chat/completions`（流超时 `300s` / 连接 `20s`，`stream_options: {"include_usage": True}`），聚合 `reasoning_content` 包装为 `<think>...</think>\n\n`（仅限交互式对话用途），批量向量 `embed()` 按每批 `64` 条请求 `POST {base}/embeddings`（超时 `60s`）；
     - `AnthropicProvider`（[anthropic.py](../../backend/app/providers/anthropic.py)）请求 `POST {base}/v1/messages`（流超时 `180s` / 连接 `15s`，`anthropic-version: 2023-06-01`），转换 `tool` 为 `tool_result` 块并解析 `input_json_delta` 增量 JSON；
     - 两类适配器统一用 `_to_wire_tool_name()` 将内部 `mcp:{sid}:{tool}` 转义为符合 `^[a-zA-Z0-9_-]+$`（上限 64 字符）的 `mcp__{sid}__{tool}`，收包后经 `wire_to_internal` 无损还原；
     - `LLM.rerank()` 请求 `POST {base}/rerank`（超时 `25s` / 连接 `8s`、`follow_redirects=False`、前置 Fail-Closed SSRF 校验并受局域网显式开关门控），兼容 `results` / `output.results` / `data` 并归一化分值至 `[0, 10]`。
  2. **协议层 4xx 自动自愈**（[openai_compat.py](../../backend/app/providers/openai_compat.py#L253-L332)）：
     - 非视觉模型收到图片报 400/422：剥离 `images` 并附注文字说明后重发；
     - 上下文超长报 400/413/422（命中 `context_length_exceeded` 等 9 类特征）：调用 `_trim_oldest_messages_safely()` 保留 `<conversation_checkpoint>` 与配对 `tool_calls`、截去前半段旧历史并钳制 `max_tokens <= 2048` 后重试 1 次；
     - 不支持的参数报 400/422（命中 `response_format`/`stream_options`/`temperature`/`enable_thinking`/`thinking_budget`/`reasoning_effort`）：动态写入实例 `extra` 禁用标记并重试 1 次；
     - 流尾部网关断连（`RemoteProtocolError`/`ReadError`）：若已产出 `>=60` 字符正文，自动闭合 `</think>` 并追加续写提示，保留已输出内容。
  3. **句柄层瞬态重试与主备自动切换**（[registry.py](../../backend/app/providers/registry.py#L849-L1076)）：
     - `_is_transient_llm_error()` 识别超时、连接重置及 HTTP `408/429/500/502/503/504/529`（对 `401/403/400` 立即抛出，不作无效重试）；
     - `_fallback_candidate_models(primary_id, task)` 按「`settings.model_fallbacks[task]` → `settings.model_fallbacks["*"]` → `chat`/`tutor`/`quiz` 路由 → 其他已配密钥或本地真实模型」顺序选出最多 `2` 个备选真实模型（排除 `mock` 与 `embed`/`rerank` 模型，并受 `local_only` 约束）；
     - 每个候选模型最多尝试 `3` 次（间隔 `_RETRY_DELAYS=(0.55, 1.35)` 乘以 `0.85..1.15` 随机抖动）；
     - 一旦 `emitted_any=True`（已发出任何正文或工具调用），发生异常立即上抛，避免前端重复拼接半截文本；首包前主模型重试耗尽切入备选模型时，流式产出 `{"type": "notice", "message": "主模型暂时繁忙，已自动切换至备选模型 {name} 继续响应"}`。
  4. **追踪记录**：无论成功或失败，在 `finally` 块通过 `record_trace()` 将 `tokens_in`、`tokens_out`、`tokens_cached`、`cost`、`latency_ms`、脱敏后 `input`/`output`/`error` 写入 `traces` 表。
- **用户可见效果**：主接口偶发 429 时约 0.6–2.0s 内无感重试成功；主接口持续 503 时自动切换备选模型并在屏幕右上角弹出轻提示，正文流畅生成；长回复偶遇上游断流时保留已生成段落并提示可继续追问。
- **数据写回**：写入 SQLite `traces` 表（每条记录含 `session_id`、`run_id`、`kind`、`name`、`model_id`、Token 与耗时）。
- **验收标准**：`test_llm_transient_retry_and_fallback` 验证 429 重试成功、503 三次失败切备选并发 `notice`、已吐字断流仅调用 1 次不重发；`test_mcp_stdio_env_sanitization_and_wire_tool_name` 验证含冒号工具名线缆转义与回译准确无误。
- **当前缺口（登记于第 11 节）**：降级成功记账时 `registry.py:1018,1075` 仍调用主模型 `self.cost(usage)` 而未按实际服务模型 `active_model`/`used_model` 单价核算；`AnthropicProvider.stream()` 未转发 `thinking_delta`；前端无 `model_fallbacks` 配置入口且模态窗保存的 `retryPolicy` 未被执行层消费。

---

### 3.5 KV 提示缓存前缀稳定性、思考预算与输出余量控制 `[已落地]`

目的：通过字节级稳定的静态前缀最大化云端 KV 提示缓存命中率，同时约束思考模型的隐藏推理开销并预留足够正文输出空间。

- **触发**：每轮对话进入 [agent.py](../../backend/app/harness/agent.py) `run_turn()` 构建提示词与调用 `llm.stream()` 时自动执行。
- **流程**：
  1. **静态前缀冻结与静动分离**：
     - [agent.py](../../backend/app/harness/agent.py#L1462-L1491) 将 `persona` + `mode` + 规则提示词 + 首轮冻结的 `<learner>` 与 `<frozen_memory>`（上限 `frozen_memory_chars=1800`）合入 `req.system`；将 `tool_specs` 按工具名严格字典序排序（保证多轮 JSON 字节序恒定）；
     - 所有易变段（`<turn_skills>`、`<visual_continuity>`、`<sources>`、`<knowledge_graph>`、`<wrong_questions>` 等）统一放入 `req.system_dynamic`，由 Provider 附加到本轮用户消息尾部；
     - `AnthropicProvider` 在 `tools[-1]`、`system[0]`、`conv_msgs[-2]` 三处挂载 `cache_control: {"type": "ephemeral"}`，并通过 `_is_pure_tool_result_user_msg()` 将 `<turn_context>` 锚定在最后一条真实用户消息上，防止多步工具调用时动态上下文漂移到 `tool_result` 击穿步间缓存；
     - `OpenAICompatProvider` 在 `api.openai.com` 端点下发送 `prompt_cache_key: "kw-{session_id[:24]}"` 将同会话请求路由至同一热缓存节点，并统一解析 4 种缓存读取字段（`prompt_tokens_details.cached_tokens` / `prompt_cache_hit_tokens` / `cache_read_input_tokens` / `cached_content_token_count`）。
  2. **按模型家族映射思考深度与默认封顶**：
     - [openai_compat.py](../../backend/app/providers/openai_compat.py#L175-L227) 先合并模型静态 `extra.body`，再由本轮 `req.reasoning_effort` 精准覆盖；
     - 后台辅助任务（`title`/`compact`/`summarize`/`ctx_filter`/`ctx_compress`/`verify`/`extract` 或 `json_mode=True`）自动设 `enable_thinking=False`（GLM-5 及标记 `thinking_restricted_true` 除外）；
     - 交互对话按 `EFFORT_BUDGET_MAP`（`minimal=1024`, `low=2048`, `medium=6144`, `high=16384`, `max=32768`）为 Qwen3/QwQ 设置 `enable_thinking=True` + `thinking_budget`；用户未手动指定档位时为 Qwen3/QwQ 自动施加默认上限 `1024`（`tutor`）/ `768`（`chat`），防止云端无上限思考消耗 3,000–5,000 隐藏 tokens；
     - GLM-5 遇到 `off` 自动转换为 `reasoning_effort="minimal"` 并移除 `enable_thinking`；
     - `AnthropicProvider` 对 `low/medium/high/max` 映射 `thinking: {"type": "enabled", "budget_tokens": 2048|6144|16000|24000}` 并设 `temperature=1.0`。
  3. **思考预算 + 正文输出余量硬保障**：
     - Provider 层预估输入 Token 后按 `avail_out = win_limit - est_in - 256` 动态钳制 `max_tokens`；
     - 当启用 `thinking_budget` 时强制保证 `max_tokens >= min(thinking_budget + 4096, avail_out)`；
     - 命中分步白板（`visual` 技能或费曼复述对比）时，`agent.py:1497-1504` 自动将未关闭思考的档位提升至至少 `medium` 且将 `eff_max_output` 提升至 `>=16384`，避免思考耗尽总上限腰斩白板 SVG。
- **用户可见效果**：多轮对话第 2–3 轮响应耗时显著缩短，上下文圆环面板的「服务商提示缓存」显示绿色 `命中 · X.XK`；开关「分步白板」等快捷技能不破坏前缀复用；白板与长推导回复完整闭合。
- **数据写回**：每轮结束将 `usage_payload`（含 `provider_cached`、`prefix_reused`、`delta_saved_tokens`、`frozen_prefix_reused`、`breakdown`）写入 `messages.meta.usage` 与 `sessions.meta.context_usage`，并通过 SSE `usage` 事件推送前端。
- **验收标准**：`test_two_turn_kv_cache_prefix_reuse_openai_and_anthropic` 断言两轮 `system` 与 `tools` 字节级一致；`test_qwen3_default_thinking_budget_capped_when_unset` 断言默认上限 `1024`/`768`；`test_thinking_budget_reserves_output_headroom` 断言 `max_tokens >= thinking_budget + 4096`；`test_pinned_visual_skill_kv_cache_safe_and_triggers_stepboard` 断言开启白板后静态前缀字节哈希不变。

---

### 3.6 双轨 Token 预算模型、内置参考价表、全口径计费与本地日切 `[部分落地]`

目的：针对国内包月 Coding Plan / Token Plan 与按量付费并存、当前 `kw.sqlite` 模型单价全零的现实，建立「包月/本地按次数与 Token 配额控制 + 按量按参考价目表金额熔断」的双轨预算体制，并将 `"memory"`/`embed`/`rerank` 全部纳入消费统计与可定制 `rollover_hour`（默认 `00:00`）日切护栏。

- **触发**：每次模型调用（含对话、辅助、记忆与检索嵌入/重排）结束自动计费落库；后台辅助任务路由前自动调用 `get_budget_status()` 与本地模型锁校验；用户打开模型服务面板或预算护栏时拉取 `GET /api/system/usage`。
- **流程**：
  1. **精确非负费用公式与内置参考价表**（[registry.py](../../backend/app/providers/registry.py#L927-L934) `LLM.cost(u)`）：

     $$\text{uncached} = \max(0,\ u.\text{input} - u.\text{cached} - u.\text{cache\_write})$$

     $$\text{cost} = \max\left(0.0,\ \frac{\text{uncached}\cdot p_{\text{in}} + u.\text{cached}\cdot 0.1\,p_{\text{in}} + u.\text{cache\_write}\cdot 1.25\,p_{\text{in}} + u.\text{output}\cdot p_{\text{out}}}{10^6}\right)$$

     其中 Anthropic 适配器在 `message_start` 事件中完整累入 `input_tokens + cache_read_input_tokens + cache_creation_input_tokens` 为 `usage.input`，并分别记录 `usage.cached` 与 `usage.cache_write`。**实码现状与目标态**：实查当前 `backend/data/kw.sqlite` 全部 7 个模型（`mock`、`glm-54-tp`、`glm-53-tp`、`qwen3.8-flash`、`deepseek-v4-flash-0731`、`qwen4-max`、`qwen3.5:4b`）的 `price_in` / `price_out` 均为 `0.0`，且 UI 无单价录入；目标态为按量付费模型自动匹配「可改内置参考价目表」填充 `price_in`/`price_out`，同时支持按用户实付改写单价。
  2. **双轨预算熔断与全口径消费（ADR 0005）**：
     - **现状基线**（[registry.py](../../backend/app/providers/registry.py#L1191-L1268)、[seed.py](../../backend/app/harness/seed.py#L7-L31,L246)）：当前 `get_budget_status()` 读取 `settings.harness` 中的 `daily_usd_limit`、`daily_call_limit` 与 `aux_use_paid_model`，但 `seed.py` 的 `DEFAULT_SETTINGS` 缺失这 3 个默认键（且 `seed.update_settings()` L246 按 `k in DEFAULT_SETTINGS` 过滤，导致经 `/api/harness/settings` 提交的预算键会被静默滤除）；统计日期使用 SQLite UTC `date('now')`（L1208/1213）；`_AUX_BG_TASKS`（L1191）缺少 `"memory"`；且 `embed`/`rerank` 未纳入日预算计数。
     - **目标双轨策略**：
       - **轨道 A（包月 Token Plan / Coding Plan / 本地零费率模型）**：以「每日调用次数上限 + Token 配额进度条（日/周/月配额及百分比）」进行控制与预警；
       - **轨道 B（按量付费模型）**：结合可改内置参考价目表精确累加美元/人民币估算费用，触及 `daily_usd_limit` 自动熔断；
       - **统一日切与全口径计入**：将 `"memory"`、`embed`、`rerank` 全部计入消费与后台熔断范围，日切边界统一对齐全局可定制 `rollover_hour`（默认 `0` / 本地 `00:00`）；
       - **严格后台本地模型禁用锁**：触发 `bg_throttled=True` 或未授权后台借用付费模型时，仅当用户显式将对应后台槽位（或主路由明确授权）选定为本地模型时才调用本地 Ollama，其余场景统一安全切换至零 CPU 开销的 `mock` 占位或暂缓非必需重算，避免后台任务私自唤醒本地 Ollama 跑满算力。
  3. **用量接口与前端展示**：
     - `GET /api/system/usage?days=30` 返回 `daily`（按日与模型聚合）、`total`、`today`/`budget`（同构 `get_budget_status()`）及 `by_purpose`（近 N 日按 `name` 分组 Top 12）；
     - [studio_harness_panel.js](../../frontend/js/studio_harness_panel.js#L1563-L1597) 展示「模型费用可见性与每日预算熔断」卡片（`预算正常` / `已触发今日后台熔断` 状态徽章、今日/累计估算花费、今日主对话与后台辅助次数，以及 3 项阈值输入框），保存调 `PUT /api/harness/settings`；
     - [studio_view.js](../../frontend/js/studio_view.js#L2850-L2854) 在「运行状态与调用追踪」页展示累计调度次数、累计费用、今日费用/后台次数及总输入输出 Token。
- **用户可见效果**：包月/本地模型用户直接查看「今日次数与 Token 配额进度条」，按量用户直接查看真实参考单价估算账单；调整预算门槛或开启 `aux_use_paid_model` 后即时生效，触顶时状态徽章切换橙色「已触发今日后台熔断」，前台主对话零中断，电脑风扇也不会因后台任务私自启动本地模型而啸叫。
- **数据写回**：补齐默认键后写入 `settings.harness`、`models.price_in/price_out`、模型计费模式标记（`billing_mode: payg | quota | local`）及 `traces` 表（含 `memory`/`embed`/`rerank`）。
- **验收标准**：`test_wave2_budget_guard_anthropic_cache_write_and_usage_api` 验证 `1.25×` 缓存写计费、`aux_use_paid_model=False` 与超限 `bg_throttled=True`；目标态补齐 `seed.py` 键后 `PUT /api/harness/settings` 持久化往返一致，`"memory"`/`embed`/`rerank` 全额计入消费，本地 `rollover_hour=0` 零点日切准确，未显式选择本地模型时后台触发熔断零 Ollama 进程请求。
- **当前缺口（登记于第 11 节）**：`kw.sqlite` 7 模型单价全 `0.0`、`seed.py` 缺 3 个预算默认键、`_AUX_BG_TASKS` 缺 `"memory"`、`embed`/`rerank` 未计入预算、日切仍用 UTC `date('now')`、缺双轨配额进度条与可改内置参考价目表、缺严格后台本地模型禁用锁，且 `studio_models_panel.js` 尚未接入账单汇总看板。

---

### 3.7 会话级上下文窗口与思考深度调节面板 `[已落地]`

目的：在对话输入脚行提供零拥挤的 28×28px 圆形入口，实时透视本会话上下文占比、缓存命中状态，并支持磁吸滑块调节单会话窗口上限与思考强度。

- **触发**：用户在对话输入框脚行（固定单行顺序 `+ · 输入框 · 上下文/思考圆环 · 语音 · 发送/停止`）点击语音键紧左侧的上下文/思考圆环按钮。
- **流程**：
  1. **打开底部锚定浮窗**：[reasoning_context_panel.js](../../frontend/js/reasoning_context_panel.js) `openReasoningAndContextPopover()` 根据当前激活模型调用 `detectModelFamily()` 识别 7 大模型家族（`qwen`/`deepseek`/`glm`/`claude`/`gemini`/`kimi`/`openai`），通过 `getSupportedEffortLevels()` 匹配该家族合法思考档位（如 GLM-5 为 `minimal/low/medium/high`，OpenAI 推理系列为 `low/medium/high`，其余为 `off/low/medium/high/max`），通过 `getContextStops()` 生成 `16K/32K/64K/128K[/200K][/1M]` 刻度。
  2. **五分段占比与三项缓存状态**：调用 `chat.computeContextMetrics()` 结合最新 `usage` 计算并渲染 5 色分段进度条（系统提示词、可用工具、对话消息、知识库与记忆、技能与逻辑链）及 3 行缓存指标（服务商提示缓存 `命中/未命中`、本地上下文缓存、静态前缀复用）。移动端（`<=860px`）默认收起明细抽屉并支持手势上下轻扫展开。
  3. **窗口与思考双磁吸滑块提交**：
     - 拖动或点击上下文窗口刻度时实时预览比例重算，释放后写入 `s.settings.context_window = picked.tokens` 与 `s.settings.context_budget = Math.round(picked.tokens * 0.65)`，在线会话调 `PUT /api/chat/sessions/{sid}` 持久化；
     - 拖动或点击思考深度滑块时支持 16 帧双向角色伴跑（经 `import.meta.url` 相对路径加载精灵图）或极简纯白圆点模式切换，释放后通过 `rememberModelEffort()` 按模型 ID 记入 `localStorage` 并写入 `s.settings.reasoning_effort`；
     - 点击「压缩早期对话」（`#btnKwceCompact`，消息数 `>=4` 可用）调用 `POST /api/chat/sessions/{sid}/compact`（离线会话执行本地摘要折叠）。
- **用户可见效果**：浮窗底部锚定向上平滑展开，抽屉显隐不引起窗体上下跳动；底栏圆环仅呈现纯净 28×28px 进度环（无百分比文字堆叠）；调整窗口后弹出「已切换为 64K 上下文窗口」，调整思考深度后同步更新档位标签并弹出提示。
- **数据写回**：写入 `sessions.settings`（在线）或 `kw_offline_sessions_v1`（离线），以及 `localStorage` 键 `kw_effort_mem_v1:{modelId}`、`kw_dsh_runner_mode_v1`。
- **验收标准**：桌面 1280×800 与手机 360×780 下打开面板零横向溢出、展开抽屉锚点零跳变；切档后刷新页面档位保持；发送消息时网络抓包确认 `context_window` 与 `reasoning_effort` 实际透传至上游请求体；面板文案统称「缓存命中 / 未命中」。

---

### 3.8 移动端独立直连（BYOK / Android Keystore）与端侧离线 GGUF `[部分落地]`

目的：让手机端在无电脑、无局域网甚至完全断网环境下独立调用云端大模型或本机 GGUF 推理服务，并保证密钥硬件级本地驻留。

- **触发**：用户在手机端（Android APK 或 `<=860px` 视口）打开「设置 → 模型服务」配置直连平台或本机 GGUF 端口，随后在对话页发送消息。
- **流程**：
  1. **硬件加密密钥存储（向 `minSdk 23+` 强制收敛）**：[mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js) 调用 `saveProviderSecretKey()` → `window.KnowWeaveNative.setSecret(secKey, clean)`。[MainActivity.java](../../mobile/android/app/src/main/java/ai/knowweave/app/MainActivity.java#L398-L436,L550-L616) 使用 `AndroidKeyStore` 中别名 `kw_keystore_aes_v1` 的 256 位 `AES/GCM/NoPadding` 密钥加密，将 `gcm:{base64(iv)}.{base64(ciphertext)}` 写入应用私有 `SharedPreferences`（`knowweave_native_store_v1`），前端 `localStorage` 仅留占位符 `'__keystore__'`；若密钥条因系统恢复损坏，自动触发 `forceRegenerate=true` 自愈重建。**现状与目标态差异**：当前 [variables.gradle:2](../../mobile/android/variables.gradle#L2) `minSdkVersion` 尚为 `22` 且 `MainActivity.java:569,610-613` 保留了 `b64:` 降级分支；按 **ADR 0001** 目标态，将 `minSdkVersion` 升至 `23+` 并彻底移除 `b64:` 降级代码，硬件 Keystore 不可用时报错阻断而跳过明文写入。
  2. **端侧离线 GGUF 免密接入**：选择预置 `ondevice_gguf` 时，`baseUrl` 内部编码为 `__ondevice_port__:{port}`（默认 `8080`，支持快捷切换 Ollama `11434`，界面与日志零明文回环 IP），通过 `buildOnDevicePortUrl()` 在请求瞬间构造本机端口地址并免 API Key 校验保存。
  3. **手机优先路由与电脑掉线兜底**：[chat_view.js](../../frontend/js/chat_view.js#L1630-L1679) `resolveSessionModel()` 判定移动端存在已配直连模型时优先走手机直连（零电脑中转延迟），若旧会话绑定了电脑同款模型 ID 也自动映射到手机同款直连模型；若用户显式走电脑代调但遇局域网波动中断（[chat_view.js](../../frontend/js/chat_view.js#L4164-L4198)），自动弹出轻提示并无感切回手机直连模型完成本轮回答。
  4. **原生流式 HTTP 通道**：[mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js#L1220-L1275,L1839-L2250) `streamDirectChatTurn()` 先执行本地笔记与同步知识库检索（显式过滤 `_private` 路径）、拼装三语静态前缀与 `<turn_context>` 动态尾块，随后经 `KnowWeaveNative.startStream()` 在后台线程池发起原生 `HttpURLConnection` 流式请求（连接超时 `15s`、读取超时 `95s`、绕过浏览器 CORS），按行经 `window.__kwOnNativeStream` 回调驱动 OpenAI / Anthropic / Gemini 三协议解析并实时流式渲染，支持点击停止时调 `cancelStream(reqId)` 在工作线程安全断开连接。
- **用户可见效果**：手机配置完成后顶部徽章显示 `手机直连默认：{model}`；断电脑或开飞行模式（连本机 GGUF 服务）仍可流畅打字流式出字、自动生成首轮标题、统计单轮 Token 与命中缓存、生长本地逻辑链；点击停止按钮 100ms 内中止流式输出。
- **数据写回**：提供商配置写 `kw_direct_providers_v2`、默认模型写 `kw_direct_active_model_v1`（双写 `localStorage` 与原生 `KnowWeaveNative.setItem`），密钥写入 `AndroidKeyStore` 加密项，对话与单轮 `usage` 写入本地离线会话缓存。
- **验收标准**：Android APK 断网/关电脑后选择已配云模型可完整流式对话且杀进程重开密钥不丢失；选择 `ondevice_gguf` 免填 Key 保存成功且全界面 DOM 零明文 `127.0.0.1` 或局域网数字 IP；连电脑后默认直连低延迟，断电脑连接自动无感兜底至手机直连。
- **当前缺口（登记于第 11 节）**：2026-12-12 实测 `frontend/js/mobile_direct_llm.js`（85,384 字符）与 `mobile/www/js/mobile_direct_llm.js`（84,879 字符）存在资产漂移，需重跑 `mobile/build_apk.bat` 同步；移动端直连的 `retrieveLocalDirectRag()`（L1395-1414）尚仅过滤 `_private` 路径而未按 `allow_cloud=False` 拦截非授权本地库片段入云，且 Qwen3 `thinking_budget` 表（`256..4096`）与后端 `EFFORT_BUDGET_MAP` 未对齐、`max_tokens >= thinking_budget + 4096` 与 GLM-5 `off -> minimal` 转换待同步；`minSdkVersion 23+` 与移除 `b64:` 降级分支列为 P0 安全项。

---

## 4. 用户引导路径

### 4.1 冷启动路径（首次安装、零 API Key，优先云端强模型与包月套餐）

1. **零报错离线演示首屏**：系统启动 `ensure_defaults()` 自动写入内置 `mock`（显示名「离线模拟模型」），全部 11 槽路由指向 `mock`。首页与对话页清晰标注「离线演示模式 · 接入云端强模型或包月套餐 →」，用户在尚未填写任何真实 Key 前即可零报错走完提问、白板、笔记与复习演示体验（未私自要求安装数百 MB 本地模型，也跳过后台本地模型拉起）。
2. **主推云端与包月套餐引导**：点击引导胶囊进入「设置 → 模型服务」，首屏引导优先推荐接入云端强模型与国内高性价比包月套餐（如「阿里云百炼 Token Plan」「智谱 Coding Plan」「DeepSeek」「Anthropic Claude」等），右上角并列提供 `自定义接口` 与实心主按钮 `+ 接入主流平台`；本地 Ollama/GGUF 入口收纳在分组列表「本机/端侧离线」中供进阶离线用户按需开启。
3. **三步完成首配**：点击 `+ 接入主流平台` 弹出模态小窗 → 下拉选择常用云端或包月平台（如需办 Key 点击独立外链「访问官网（获取 Key）」与「接入教程」） → 粘贴 API Key 后点击「查找模型」勾选 1 个主力模型并保存（按量模型自动带出内置参考单价，包月套餐自动启用次数+Token 配额条）。
4. **自动接管常用任务**：在服务端分组卡点击「设为默认」（手机端点击模型胶囊即可设为默认），系统一键将 `chat`/`tutor`/`quiz`/`summarize`/`extract`/`title`/`verify` 7 槽切至该模型，同时保持 `filter`/`memory`/`embed` 在未明确配置本地模型时不私自唤醒 Ollama；切回对话即可直接开始高质量教学问答。

### 4.2 日常使用路径（多模型分工、窗口调节与成本可控）

1. **按需切模型与调深度**：日常问答直接跟随默认主力；遇到复杂证明或长白板时，点击对话输入脚行上下文圆环，将上下文窗口拖至 `64K`/`128K`、思考程度滑块拖至 `深度思考`；遇到简单概念速查则调回 `关闭直出` 或 `轻量思考`，档位按模型自动记忆。
2. **多 API 组合与批量维护**：同 API 下需追加新模型时，直接在分组卡点 `+ 新增模型` 或 `查找模型` 即可自动复用已存密钥；轮换密钥或更换代理网关地址时，点分组卡 `统一修改` 一次性更新整组模型。
3. **查看账单与设置日熔断**：进入「设置 → 上下文与护栏」查看今日估算花费、主对话次数与后台辅助调用次数，按需设置 `每日费用上限 (USD)` 与 `每日后台辅助调用上限`，或关闭「允许后台辅助任务借用付费主模型」以锁定零后台云开销。
4. **跨端移动学习**：手机端独立配置常用云 Key（或本机 GGUF 端口），外出时直连低延迟问答；回到桌边连电脑按需同步聊天与图谱，且手机仍优先直连本机密钥不增加局域网中转延迟。

### 4.3 异常与空态路径

1. **API Key 失效（HTTP 401/403）**：单模型测速立即返回红色脱敏错误提示，不触发无效重试；引导用户点分组卡「统一修改」替换新密钥。
2. **上游限流或服务波动（HTTP 429/502/503/超时）**：首包前后端自动执行最多 2 次抖动重试；仍失败时无缝切至最多 2 个已配置真实备选模型并弹出轻提示「主模型暂时繁忙，已自动切换至备选模型 XXX 继续响应」；全部候选均不可用时给出可重试中文错误提示并引导前往「设置 → 模型服务」切换。
3. **长对话触顶上下文窗口**：后端遇到 400/413 超长错误自动安全裁剪前半段旧历史并重试 1 次；用户也可随时在上下文圆环点击「压缩早期对话」手动释放空间。
4. **预算熔断、内容隔离与纯断网模式**：触发 `daily_usd_limit`/`daily_call_limit` 或包月配额上限时，后台总结/抽取/命名/核查/筛选/记忆/重排自动安全回退（若用户未显式配置本地模型，则走零耗费 `mock` 而跳过唤醒本机 Ollama），设置页徽章切橙色「已触发今日后台熔断」，当前主对话零中断；仅 `_private` 目录或 `allow_cloud=False` 知识库触发局部上云隔离时，其余公共问答仍正常使用云端模型；开启全局「纯断网模式（`airgapped_offline_mode=True`）」后，所有云端路由统一冻结并切换至用户显式启用的本机 Ollama/GGUF 或零报错离线演示模型。
5. **配置重置保留模型与密钥**：在设置页点击「恢复默认状态（保留 API / Token Plan）」（`POST /api/system/reset-user-data`），系统清空个人学习数据、对话、笔记与 `traces` 表，同时完整保留 `models`、`task_routes`、系统钥匙串密钥与手机端直连配置。

---

## 5. 耦合契约

下表仅列出本模块对外允许的接口、事件与数据方向；全部越界约束见第 7 节对应 `L-xx` 条目。

| 交互方向 | 允许的契约（函数 / 接口 / 事件 / 数据表） | 数据流向与语义说明 | 越界限制引用 |
|---|---|---|---|
| **全站业务模块 → 模型服务** | `llm_for(task)`、`llm_by_id(model_id, task)`、`embed_texts(texts)`、`rerank_documents(query, docs, top_n)` | 上层模块声明 `task`（11 槽之一）获取统一 `LLM` 句柄，经内容隔离/纯断网闸门、双轨预算与后台本地模型锁、重试降级后发往协议适配层 | `L-01`、`L-05`、`L-07`、`L-13`、`L-14` |
| **前端设置/对话 → 系统 API** | `GET/POST/PUT/DELETE /api/system/models*`、`POST /api/system/models/discover`、`PUT /api/system/models-batch/group`、`POST /api/system/models-batch/delete`、`POST /api/system/models-batch/sync-provider`、`PUT /api/system/routes`、`GET /api/system/usage` | 管理模型分组（含按量参考单价与包月配额）、Fail-Closed SSRF 探测上游目录、更新 11 槽路由（含显式本地槽位）与读取双轨用量统计；返回模型对象仅含 `has_key: bool` | `L-02`、`L-03`、`L-04`、`L-13` |
| **前端预算/隐私控制 → 系统与 Harness API** | `GET/PUT /api/harness/settings`（`daily_usd_limit`、`daily_call_limit`、`aux_use_paid_model`、`context_budget`、`rollover_hour`）、`GET/PUT /api/system/preferences`（`privacy.airgapped_offline_mode`、`allow_lan_services`、`privacy.redact_traces`）、`PUT /api/chat/sessions/{sid}`（`model_id`、`settings.context_window`、`settings.reasoning_effort`） | 持久化双轨预算阈值（需补齐 `seed.py` 默认键）、本地日切点（默认 `0` 点）、纯断网与局域网开关及单会话模型覆写 | `L-03`、`L-05`、`L-06`、`L-08`、`L-13`、`L-14` |
| **Agent Harness ↔ Provider 适配层** | `ChatRequest`（`system` / `system_dynamic` / `tools` / `messages` / `reasoning_effort` / `context_window_override` / `session_id`） → 流式事件 `{text, tool_call, usage, notice, done}` | 严格分离可缓存静态前缀与易变动态上下文；适配层向 Agent 回传 `Usage(input, output, cached, cache_write)` 与主备切换 `notice` | `L-06`、`L-07`、`L-09` |
| **模型服务 → SQLite 与追踪面板** | `record_trace(...)` 写 `traces` 表；`GET /api/harness/traces`、`GET /api/system/usage` 只读聚合 | 每次调用（含 `memory`、`embed`、`rerank` 及报错）经 `_redact_trace_value()` 脱敏后落库，供双轨账单看板与排障消费 | `L-02`、`L-08`、`L-14` |
| **移动端前端 ↔ Android 原生桥** | `KnowWeaveNative.setSecret/getSecret`、`setItem/getItem`、`startStream/cancelStream` → `window.__kwOnNativeStream(reqId, kind, payload)` | 目标态 `minSdk 23+` 强制原生 `AndroidKeyStore` 加解密（移除 `b64:` 降级），在原生线程池执行无 CORS 限制流式请求，过滤 `_private` 与 `allow_cloud=False` 库 | `L-02`、`L-03`、`L-05`、`L-11` |
| **模型服务 ↔ 配置导出 / 跨端同步 / 重置** | `GET/POST /api/system/export-config|import-config`、`POST /api/system/reset-user-data`、[sync.py](../../backend/app/api/sync.py) | 配置导出/导入覆盖 `routes`、`harness_settings` 与偏好；重置保留 `models`、`task_routes` 与密钥；跨端同步完全跳过密钥与模型凭据 | `L-02`、`L-11` |

---

## 6. 可调参数

| 参数名 | 定义位置（文件:行） | 默认值与范围 | 暴露层级 | 调整影响 |
|---|---|---|---|---|
| `models[]` 核心字段（`provider`/`base_url`/`model`/`context_window`/`max_output`/`supports_tools`/`supports_vision`/`supports_cache`/`price_in`/`price_out`/`extra`/`enabled`） | [db.py](../../backend/app/db.py#L30-L34)、[registry.py](../../backend/app/providers/registry.py#L202-L203) | 内置 `mock`（`32000`/`2048`）+ 用户自定义；实查 `kw.sqlite` 现存 7 模型单价均 `0.0`；目标态增 `billing_mode`（`payg`/`quota`/`local`）、Token 配额上限与可改内置参考价目表 | Tier 3（日常模型服务；单价与配额表待透出前端） | 控制窗口缩放、能力标签、按量参考单价计费与包月 Token 配额进度统计 |
| `task_routes`（11 任务映射） | [db.py](../../backend/app/db.py#L35)、[registry.py](../../backend/app/providers/registry.py#L26-L38) | 11 槽默认全 `mock`；可选任意已启用 `model_id`；后台本地推理仅响应显式选定的本地槽位 | Tier 3（当前前端仅一键设 7 槽，11 槽表待补） | 实现主力推导模型与低价/显式本地后台小模型、专用向量/重排模型的成本与延迟分工 |
| `daily_usd_limit` | [registry.py](../../backend/app/providers/registry.py#L1199)、待补 [seed.py:7-31](../../backend/app/harness/seed.py#L7-L31) | `0.0`（`>=0.0`，`0` 表示不限；当前 `seed.py` 缺该键会触发 `update_settings` L246 过滤） | Tier 3（设置「上下文与护栏」及模型面板） | 按量模型（自动匹配参考价表）今日估算费用达上限时置 `bg_throttled=True` |
| `daily_call_limit` | [registry.py](../../backend/app/providers/registry.py#L1200)、待补 [seed.py:7-31](../../backend/app/harness/seed.py#L7-L31) | `0`（`>=0` 整数，`0` 表示不限；当前 `seed.py` 缺该键） | Tier 3（设置「上下文与护栏」及模型面板） | 包月/本地零费率及全量后台调用次数达上限时置 `bg_throttled=True` |
| `aux_use_paid_model` | [registry.py](../../backend/app/providers/registry.py#L1201)、待补 [seed.py:7-31](../../backend/app/harness/seed.py#L7-L31) | `True`（`True` / `False`；当前 `seed.py` 缺该键） | Tier 3（设置「上下文与护栏」及模型面板） | 关闭后未单配模型的辅助任务保持 `mock` 占位（跳过私自唤醒本地 Ollama） |
| `rollover_hour` `[规划对齐]` | 目标态：[registry.py:1208](../../backend/app/providers/registry.py#L1208)（对齐 [api/learn.py:1111](../../backend/app/api/learn.py#L1111)）；当前预算实码用 UTC `date('now')` | 默认 `0`（本地 `00:00` 日切，可定制 `0–23` 小时） | Tier 3（全局学习日配置） | 统一双轨预算日次数、Token 配额与估算花费的本地切日清零时点 |
| `privacy.airgapped_offline_mode` `[规划中]` | 目标态：[system.py:221](../../backend/app/api/system.py#L221)、[registry.py:811-813](../../backend/app/providers/registry.py#L811-L813)（过渡实码为 `privacy.local_only=False`） | `False`（布尔；与 `_private`/`allow_cloud=False` 内容隔离解耦） | Tier 1（设置「隐私与离线」） | 开启后全部云端模型与外网访问冻结，仅保留用户显式启用的本地 Ollama/GGUF 或 `mock` 演示 |
| `allow_lan_services` `[规划中]` | 目标态：[system.py](../../backend/app/api/system.py)、[registry.py:290-328](../../backend/app/providers/registry.py#L290-L328)（当前 `_validate_discover_url` 默认放行私网/回环） | `False`（默认全闭 Fail-Closed） | Tier 3（进阶局域网模型开关） | 仅开启后允许模型发现与 Rerank 接口访问本地 Ollama（`11434`）或局域网私有模型端口 |
| `mobile.minSdkVersion` `[规划升级]` | [variables.gradle:2](../../mobile/android/variables.gradle#L2)、[MainActivity.java:569,610](../../mobile/android/app/src/main/java/ai/knowweave/app/MainActivity.java#L569) | 实码 `22`（含 `b64:` 兼容） → 目标态 `23+`（强制 Keystore，零 `b64:`） | 平台工程基线 | 确保 Android 端密钥硬件加密与系统备份隔离，彻底退场明文降级 |
| `privacy.redact_traces` | [system.py](../../backend/app/api/system.py#L223)、[registry.py](../../backend/app/providers/registry.py#L828-L834) | `True`（`True` / `False`） | Tier 1（设置「隐私」） | 写入 `traces` 表前自动正则脱敏 `sk-*`、Bearer Token、邮箱与手机号并截断至 4,000 字符 |
| `model_fallbacks` | [registry.py](../../backend/app/providers/registry.py#L871-L881)（存 `settings.model_fallbacks`） | `{}`（形如 `{"chat": [id1], "*": [id2]}`） | Tier 5（源码/设置接口支持，前端编排 UI 待补） | 自定义主模型遇 429/5xx 瞬态失败时的真实备选切换优先级（最多取 2 个） |
| `LLM._RETRY_DELAYS` | [registry.py](../../backend/app/providers/registry.py#L912) | `(0.55, 1.35)` 秒（附 `0.85..1.15` 随机抖动） | Tier 5（后端常量） | 控制首包前瞬态故障的退避重试次数（共最多 3 次尝试）与等待节奏 |
| `context_budget` / `history_budget_ratio` / `compact_threshold` | [seed.py](../../backend/app/harness/seed.py#L9-L10,L23)、[context.py](../../backend/app/harness/context.py#L98-L103,L235) | `16000`（受 `min(raw, eff_win * 0.72)` 与 `>=2048` 约束）/ `0.35` / `0.8` | Tier 4（设置「上下文与护栏」） | 决定每轮动态上下文与历史槽位配额以及自动压缩触发线 |
| `sessions.settings.context_window` / `context_budget` | [reasoning_context_panel.js](../../frontend/js/reasoning_context_panel.js#L80-L97,L650-L654)、[agent.py](../../backend/app/harness/agent.py#L1433) | 跟随模型窗口；离散档 `16K/32K/64K/128K[/200K][/1M]`，联动 `context_budget = round(win * 0.65)` | Tier 2（对话圆环浮窗） | 仅覆盖当前会话有效窗口上限与动态预算，平衡长文连贯性与输入费用 |
| `sessions.settings.reasoning_effort` | [reasoning_context_panel.js](../../frontend/js/reasoning_context_panel.js#L26-L51)、[openai_compat.py](../../backend/app/providers/openai_compat.py#L24-L30,L223) | 默认自动（Qwen3 自动上限 `1024` 导师 / `768` 对话）；可选 `off`/`minimal`/`low`/`medium`/`high`/`max` | Tier 2（对话圆环浮窗） | 控制思考链预算（后端 `1024..32768`；Anthropic `2048..24000`；移动端 Qwen3 `256..4096`），直接影响推理深度、首字延迟与输出 Token |
| `EFFORT_BUDGET_MAP` 与思考输出余量 | [openai_compat.py](../../backend/app/providers/openai_compat.py#L24-L30,L230-L237)、[agent.py](../../backend/app/harness/agent.py#L1499-L1504) | 余量 `>= thinking_budget + 4096`；白板场景 `eff_max_output >= 16384` | Tier 5（后端常量） | 保证深度思考后仍有充裕正文空间输出完整长推导与 `stepboard` SVG |
| 协议超时配置（OpenAI / Anthropic / Embed / Rerank / Discover / Android Native） | [openai_compat.py](../../backend/app/providers/openai_compat.py#L249,L407)、[anthropic.py](../../backend/app/providers/anthropic.py#L148)、[registry.py](../../backend/app/providers/registry.py#L678,L1133)、[MainActivity.java](../../mobile/android/app/src/main/java/ai/knowweave/app/MainActivity.java#L658-L659) | OpenAI `300s/20s`、Anthropic `180s/15s`、Embed `60s`、Rerank `25s/8s`、Discover `14s/8s`、Android `95s/15s` | Tier 5（源码常量） | 平衡长思维链等待耐受度与断网快速失败体验 |
| `onDevicePort`（端侧离线 GGUF 端口） | [mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js#L448,L457-L458) | 默认 `8080`（范围 `1024–65535`，快捷 `8080`/`11434`） | Tier 3（移动端模型设置） | 连接手机或电脑本机运行的 SmolChat / llama.cpp / Ollama 服务，免 Key 全离线推理 |

---

## 7. 限制与约束

本节集中收敛全部禁止项、反例、安全隐私红线、性能上限、平台边界与用户定稿决策。

- **L-01 统一句柄与禁止跨层私连**：所有业务模块与引擎一律经由 `providers/registry.py` 暴露的 `llm_for(task)` / `llm_by_id()` / `embed_texts()` / `rerank_documents()` 发起模型调用；严禁任何上层模块直接读取 `keyring`/`secrets.json` 或绕过注册表自拼厂商 HTTP 请求。
  - **原因**：绕过注册表会同时击穿 `local_only` 隐私锁、预算熔断、脱敏追踪与重试降级。
  - **检查方式**：静态扫描 `backend/app/`（排除 `providers/`）零 `keyring` / `secrets.json` / `api.openai.com` / `api.anthropic.com` 直连引用。
- **L-02 零明文凭据外泄、禁用 `secrets.json` 明文兜底与 Android `minSdk 23+`（ADR 0001）**：代码、界面 DOM、输入框回显、日志、截图、`traces`（脱敏开启时）、配置导出包、跨端同步包、诊断包与安装包中严禁出现明文 API Key、Token 或密码；`/api/system/models` 仅返回布尔字段 `has_key`。桌面端严禁继续使用 [registry.py:160-198](../../backend/app/providers/registry.py#L160-L198) 的明文 `secrets.json` 持久化兜底：当 OS `keyring` 不可用时，仅允许采用 Windows DPAPI（`CryptProtectData`）硬件绑定加密存储或仅驻留进程会话内存并明确弹窗警告。Android 端强制升至 `minSdkVersion 23+` 并彻底禁止保留 [MainActivity.java:569,610-613](../../mobile/android/app/src/main/java/ai/knowweave/app/MainActivity.java#L569) 中的 `b64:` 降级编码写入。
  - **原因**：防止凭据在同步、分享诊断包、无钥匙串机器或低版本系统备份时以明文或弱 Base64 形式泄露。
  - **检查方式**：屏蔽 `keyring` 单测断言零明文 `secrets.json` 落盘（Windows 下为 DPAPI 密文或仅会话内存并触发告警标志）；检查 `variables.gradle` `minSdkVersion >= 23` 且 `MainActivity.java` 零 `b64:` 分支；`/api/system/models` 与导出 JSON 零 `api_key` 明文。
- **L-03 模型发现与 Reranker 的 Fail-Closed SSRF 校验及局域网显式开关（ADR 0001）**：严禁将已存 `Authorization` / `x-api-key` 发送到不同主机（`host[:port]` 不一致）的探测地址；严禁开启外联自动重定向（`follow_redirects=False`）；模型发现（`_validate_discover_url`）与 `LLM.rerank()` 严禁在 DNS 解析失败时放行（必须移除 `registry.py:322` `except OSError: pass` 并实行 Fail-Closed 拒连）；默认状态下严禁命中任何 RFC1918 私网（`10/8`、`172.16/12`、`192.168/16`）、本机回环（`127/8`、`::1`、`localhost`）、CGNAT（`100.64/10`）、云元数据（`169.254.169.254` / `metadata.google.internal`）、`.local/.internal/.lan` 及非 `http/https` 协议，仅当用户显式开启「允许连接局域网服务（如本地 Ollama）」开关后才允许受控放行局域网/回环模型端口；`/api/system/models/discover` 仅允许本机回环调用。
  - **原因**：防止局域网攻击者或恶意输入利用 `inherit_from_model_id` 窃取存量密钥，或利用 DNS 故障/SSRF 探测宿主机端口、内网 NAS 及云元数据。
  - **检查方式**：运行 `test_models_discover_blocks_cross_host_key_theft_and_metadata_ssrf`、`test_sensitive_local_middleware_blocks_remote_lan_rce_and_admin`、`test_wave3_reranker_api_privacy_and_local_multi_signal` 及新增 Fail-Closed DNS 与局域网显式开关单测。
- **L-04 零硬编码推荐/回退模型清单、云端引导优先与三类地址严格分离（2026-12-08 / ADR 0005 决策）**：预置平台清单中严禁写死具体模型 ID（`PRESETS[i]["model"] == ""`，且 `DIRECT_PROVIDER_PRESETS` 无默认/推荐/回退模型数组）；严禁将 API 接口地址填作官网链接，界面必须分离「访问官网（获取 Key）」「接入教程」与只读「API 地址」；国内按量接口与 Token Plan / Coding Plan 必须拆分独立预置项（两类 Key 不可混用）；严禁在模型显示名保留 `(Token Plan)`、`均衡主力`、`极速轻量` 等冗余标签，全站默认助手称呼统一为可自定义的「AI 导师」（2026-12-07 决策）；公开版开箱引导优先指引云端强模型与包月套餐及零报错离线演示，禁止默认误导初学者下载本地大模型。
  - **原因**：模型迭代极快，写死模型名会导致开箱即 404；混用官网与 API 地址或混用按量/套餐端点会高频触发 401/404；本地小模型受硬件限制且下载门槛高。
  - **检查方式**：单测校验全部 24 家预置 `consoleUrl !== baseUrl` 且 `model == ""`；运行 `test_model_dedup_and_token_plan_tag_cleanup`。
- **L-05 内容隔离（`_private`/`allow_cloud=False`）与全局纯断网模式（`airgapped_offline_mode`）双轨约束**：禁止将知识库级内容隔离与全局纯断网开关混为一谈；开启全局 `airgapped_offline_mode=True` 时，严禁向任何云端模型发送对话、嵌入或重排请求；仅标记 `allow_cloud=False` 的本地知识库切块及 `_private/` 目录笔记严禁送入任何云端模型、云端精筛、云端重排或移动端 `retrieveLocalDirectRag()` 云端直连上下文（同时允许用户对非私密材料继续使用云端主模型）。
  - **原因**：既履行「私密与受控知识零泄露上云」承诺，又避免用户只设置局部私密库时整机误锁断网。
  - **检查方式**：运行 `test_privacy_local_only_redact_traces_and_confirm_note_write`、`test_allow_cloud_false_kb_blocked_for_cloud_chat_context`、`test_wave3_reranker_api_privacy_and_local_multi_signal` 及拆分后的双开关对照单测。
- **L-06 主对话不中断与禁止自动降级至假模板**：预算触顶（`bg_throttled=True`）仅允许熔断云端后台辅助任务，严禁中断正在进行的前台主对话（`chat`/`tutor`/`quiz`）；真实模型遇 429/5xx 故障转移时，仅允许在真实已配模型间切换，严禁静默降级至 `mock` 伪造回复；已向前端吐出正文或工具调用后（`emitted_any=True`）严禁重复重发请求。
  - **原因**：主对话中断损害学习体验；静默回退 `mock` 会让用户误把模板话术当真实推理；中途重发会造成双倍正文拼接。
  - **检查方式**：运行 `test_wave2_budget_guard_anthropic_cache_write_and_usage_api` 与 `test_llm_transient_retry_and_fallback`。
- **L-07 静态前缀不变性与费用非负约束**：多轮对话中严禁将易变动态块（`<turn_context>`、`<turn_skills>`、单轮检索片段）塞入 `req.system` 静态前缀，工具表必须按名称稳定排序，Anthropic 多步工具调用时动态上下文必须锚定在真实用户消息而非 `tool_result` 上；`LLM.cost()` 结果严禁为负值，Anthropic 缓存写入必须按 `1.25×` 单价计入。
  - **原因**：静态前缀任何字节抖动都会击穿 KV 缓存导致未缓存输入暴涨；漏算缓存写入或负成本会令预算熔断失真。
  - **检查方式**：运行 `test_two_turn_kv_cache_prefix_reuse_openai_and_anthropic`、`test_mock_provider_dict_extra_and_cost_non_negative`、`test_memory_hermes_upgrades.py`。
- **L-08 思考预算与输出余量硬下限**：所有支持思考预算的模型在交互对话中必须保证 `max_tokens >= thinking_budget + 4096`（受窗口余量钳制），白板场景 `eff_max_output >= 16384`；周报、总结、标题等非对话后台输出必须剥离 `<think>` 推理链且默认关闭深度思考；GLM-5 系列严禁发送 `enable_thinking=False`（须转为 `reasoning_effort="minimal"`）。
  - **原因**：防止隐藏思考耗尽 `max_tokens` 腰斩白板 SVG、防止周报暴露内部思维链、防止 GLM-5 返回 HTTP 400。
  - **检查方式**：运行 `test_thinking_budget_reserves_output_headroom`、`test_strip_thinking_and_ordered_weekly_report`、`test_reasoning_effort_context_window_and_safe_compaction`。
- **L-09 非法工具名线缆拦截与 `test` 探测诚实性**：发往 OpenAI 与 Anthropic 的工具名必须符合 `^[a-zA-Z0-9_-]+$`（长度 `<=64`），禁止原样发送含冒号的内部 MCP 名称；`purpose="test"` 连通性测速严禁启用自动备选降级，必须如实暴露被测模型自身故障。
  - **原因**：含冒号工具名会被主流模型网关直接 400 拒收；测速若降级到备用模型会掩盖目标 Key 失效。
  - **检查方式**：运行 `test_mcp_stdio_env_sanitization_and_wire_tool_name` 与手动测速失效模型确认返回 HTTP 401。
- **L-10 开源许可与参考项目合规边界（2026-12-08 决策）**：对 AGPL/GPL 及所有外部参考项目仅允许借鉴产品范式与架构思路，严禁复制代码、资源或混入竞品参考仓品牌名（如曾混入的 `DeepStudent`）。
  - **原因**：规避开源传染性协议风险与品牌污染。
  - **检查方式**：仓库全文检索竞品品牌名返回 0 命中。
- **L-11 双端隐私文案、端口隔离与重置保护（2026-12-07 / 12-08 / 12-10 决策）**：界面、占位符、报错提示、日志与 APK 资产中严禁明文展示局域网数字 IP 及 `127.0.0.1` 回环地址（统一使用「手机本机 / 这台电脑本机 / 本机端口」等中性描述）；工作区严禁触碰 `8767` 保留端口；执行「恢复默认状态（保留 API / Token Plan）」时严禁清空 `models`、`task_routes`、系统钥匙串及移动端直连密钥；内置 `mock` 模型严禁被删除（`delete_model("mock")` 抛出 `ValueError`）。
  - **原因**：保护用户内网隐私、隔离宿主机保留服务，并避免学习者重置学习进度时被迫重配全部 API Key。
  - **检查方式**：检查 `mobile_direct_llm.js` `sanitizeProviderError()` 与 `studio_models_panel.js` `maskPrivateUrl()`；执行 `POST /api/system/reset-user-data` 断言 `preserved_models` 非空。
- **L-12 桌面前端与 Android 壳资产一致性**：修改 `frontend/js/studio_models_panel.js`、`mobile_direct_llm.js`、`reasoning_context_panel.js` 等任何前端文件后，发版前必须执行 `mobile/build_apk.bat`（同步 `mobile/www/` 并重打 APK），禁止携带未同步资产发布 Android 包。
  - **原因**：避免桌面端修复的协议与路由逻辑未同步进 APK（当前 2026-12-12 实测 `mobile_direct_llm.js` 已出现漂移）。
  - **检查方式**：逐文件比对 `frontend/js/` 与 `mobile/www/js/` 的 SHA-256 哈希一致。
- **L-13 严格后台本地模型禁用锁（ADR 0005）**：在用户未显式将主路由或对应后台任务槽位配置为本地模型（如 Ollama / 本机 GGUF）的前提下，严禁任何后台归纳、标题、抽取、记忆提取/压缩、向量补算或校验任务私自唤醒本地 Ollama 服务；严禁公开版安装包捆绑数百 MB 本地权重文件。
  - **原因**：后台私自拉起本地大模型会瞬间跑满轻薄本 CPU/GPU、导致发热掉帧与电池耗竭；捆绑重模型权重破坏安装包轻量化原则。
  - **检查方式**：在已注册但未在 `task_routes` 中选用的本地 Ollama 实例下运行记忆提取、摘要生成与预算熔断，断言对本地 Ollama 端口的请求数为 `0`。
- **L-14 双轨预算全口径计费、`seed.py` 键完整性与本地零点日切（ADR 0005）**：严禁将 `"memory"`、`"embed"`、`"rerank"` 排除在模型消费统计与预算闸门之外；严禁在 `seed.py` `DEFAULT_SETTINGS` 缺失预算默认键的情况下导致 `update_settings()` 静默过滤丢弃用户预算阈值；严禁在日预算切日口径中使用 SQLite UTC `date('now')`，必须统一采用可定制 `rollover_hour`（默认 `0` / 本地 `00:00`）；按量付费模型严禁长期使用全 `0.0` 默认单价绕过金额核算（须匹配可改内置参考价目表），包月/本地零费率模型必须配套每日调用次数与 Token 配额进度条。
  - **原因**：`kw.sqlite` 实测 7 模型单价全为 `0.0` 且包月套餐本身按次数与 Token 计额，若缺乏双轨计量、漏算记忆/检索或凌晨时区错位，预算护栏会沦为空设。
  - **检查方式**：单测校验 `seed.DEFAULT_SETTINGS` 包含 3 个预算键、`"memory"`/`embed`/`rerank` 均纳入 `get_budget_status()`、`rollover_hour=0` 本地 `00:00` 边界精确清零，且双轨配额进度条与按量参考价表均可实测触发阈值。

---

## 8. 测试方法与技巧

### 8.1 自动化测试

#### 已有回归用例（位于 `backend/tests/`，2026-12-12 全量 `210 passed`）

| 测试文件 | 关键用例名 | 验证范围 |
|---|---|---|
| [test_core.py](../../backend/tests/test_core.py) | `test_mock_chat_and_tool`、`test_embed_similarity`、`test_routes`、`test_same_api_add_and_discover` | Mock 对话与 `/tool`、256 维嵌入、路由读写、同 API 新增免重填密钥与 `/models/discover` |
| [test_audit_report_fixes.py](../../backend/tests/test_audit_report_fixes.py) | `test_sensitive_local_middleware_blocks_remote_lan_rce_and_admin`、`test_models_discover_blocks_cross_host_key_theft_and_metadata_ssrf`、`test_privacy_local_only_redact_traces_and_confirm_note_write`、`test_mock_provider_dict_extra_and_cost_non_negative`、`test_mcp_stdio_env_sanitization_and_wire_tool_name`、`test_wave2_budget_guard_anthropic_cache_write_and_usage_api`、`test_wave3_reranker_api_privacy_and_local_multi_signal` | 回环 403 拦截、跨主机窃密与元数据 SSRF、`local_only` 与脱敏、非负费用、MCP 工具名转义、Anthropic `1.25×` 缓存写计费与日预算熔断、Reranker 隐私与多信号回退 |
| [test_harness_upgrades.py](../../backend/tests/test_harness_upgrades.py) | `test_llm_transient_retry_and_fallback` | 429 重试、503 耗尽切真实备选并发 `notice`、已吐字断流不重发 |
| [test_new_features.py](../../backend/tests/test_new_features.py) | `test_model_dedup_and_token_plan_tag_cleanup`、`test_strip_thinking_and_ordered_weekly_report`、`test_chat_logic_chain_and_context_usage_cache_metrics`、`test_reasoning_effort_context_window_and_safe_compaction` | 重复模型合并与冗余标签清洗、思考链剥离、缓存命中指标、GLM-5 与思考强度覆盖及超长安全裁剪 |
| [test_final_batch.py](../../backend/tests/test_final_batch.py) | `test_mock_tutor_matches_topic_not_fourier`、`test_two_turn_kv_cache_prefix_reuse_openai_and_anthropic` | Mock 分学科不串题、OpenAI 与 Anthropic 两轮 KV 前缀字节复用 |
| [test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py) | `test_mock_provider_zero_sources_never_fabricates_citation`、`test_llm_for_inherits_real_model_for_summarize_but_keeps_filter_fast`、`test_qwen3_default_thinking_budget_capped_when_unset` | 零来源不造假 `[1]`、7 类任务继承而 `filter` 保持本地极速、Qwen3 默认思考预算封顶 |
| [test_vibe_learning_integration.py](../../backend/tests/test_vibe_learning_integration.py) | `test_pinned_visual_skill_kv_cache_safe_and_triggers_stepboard`、`test_thinking_budget_reserves_output_headroom` | 白板技能静态前缀字节不变、思考预算之上预留 `>=4096` 正文空间 |

运行专项子集命令：

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_core.py tests/test_audit_report_fixes.py tests/test_harness_upgrades.py tests/test_stress_report_fixes.py tests/test_vibe_learning_integration.py -k "model or route or budget or cache or think or discover or rerank or mock or retry or fallback" -q
```

#### 建议新增自动化用例（用例名 · 输入 · 预期）

1. `test_fallback_cost_uses_active_model_price` · 主模型单价 `(10.0, 30.0)` 模拟 503 耗尽后切至备选模型单价 `(0.5, 1.5)`，消耗 `1,000` 输入与 `1,000` 输出 · `traces` 记录的 `model_id` 为备选模型且 `cost` 等于 `$0.0020`（按备选模型单价计算）。
2. `test_dual_track_budget_memory_embed_rerank_and_rollover_zero` · 开启可改参考价表与包月次数/Token 配额，并写入 `"memory"`、`"embed"`、`"rerank"` 追踪记录（含本地 23:55 与 00:05 两笔样本，`rollover_hour=0`），通过 `PUT /api/harness/settings` 下发 `daily_usd_limit`/`daily_call_limit`/`aux_use_paid_model` · `seed.py` 完整持久保存 3 项阈值；`memory`/`embed`/`rerank` 全额计入今日消费并在 `00:00` 精准切日，`bg_throttled=True` 准确熔断云端后台任务。
3. `test_bg_local_model_lock_never_wakes_unselected_ollama` · 注册一个本地 Ollama 模型（仅在 `models` 表启用但主路由与 `memory`/`summarize`/`title` 路由均指向云端或 `mock`），模拟预算熔断与后台记忆提取 · 本地 Ollama 端口收到请求数恒为 `0`，后台平滑退回 `mock` 占位。
4. `test_secrets_bans_plaintext_and_android_minsdk23` · Monkeypatch `keyring` 抛出异常后调用 `set_api_key` / `get_api_key`；并静态校验 `variables.gradle` 与 `MainActivity.java` · 磁盘零明文 `secrets.json` 写入（Windows 走 DPAPI 密文或仅会话内存并产生前端告警标识）；Android `minSdkVersion >= 23` 且源码零 `b64:` 降级逻辑。
5. `test_ssrf_fail_closed_and_allow_lan_opt_in` · 默认关闭 `allow_lan_services` 时对 `_validate_discover_url()` 与 `LLM.rerank()` 传入 RFC1918 私网、回环地址或模拟 DNS `OSError`；再打开 `allow_lan_services=True` 访问本地 Ollama · 默认态一律 Fail-Closed 拦截（包括 DNS 异常）；开启显式开关后受控放行本地 Ollama。
6. `test_airgapped_mode_vs_allow_cloud_false_split` · 分别测试「仅 `allow_cloud=False` 内容隔离且关闭纯断网」与「开启 `airgapped_offline_mode=True`」下的后端 `llm_for()` 与移动端 `retrieveLocalDirectRag()` · 内容隔离态拦下受控知识库切块但保留公共对话走云端模型；纯断网态云端请求数恒为 `0`。
7. `test_anthropic_stream_emits_thinking_delta_and_respects_effort_order` · 模型 `extra.body` 含旧参数，会话传 `reasoning_effort="medium"` 且模拟上游返回 `thinking_delta` + `text_delta` · 请求体保留用户思考档位且流式输出完整包装 `<think>...</think>\n\n正文`。
8. `test_preset_integrity_and_zero_hardcoded_models` · 遍历 `registry.PRESETS`（24 家）与解析 `mobile_direct_llm.js` `DIRECT_PROVIDER_PRESETS`（24 家） · 每条预置满足 `model == ""`、`consoleUrl !== baseUrl`、零竞品参考仓名称、国内按量与套餐端点互异。
9. `test_batch_group_update_delete_and_cascade_cleanup` · 同 `base_url` 下建 3 个模型并把其中 1 个绑定 `chat` 路由与某会话 `model_id`，先调 `PUT /api/system/models-batch/group` 换密再调 `POST /api/system/models-batch/delete` · 换密后 3 模型均返回新密钥有效，删除后 `task_routes.chat == "mock"`、会话 `model_id == ""`、钥匙串凭据全部清零。
10. `test_reset_user_data_preserves_models_routes_and_keys` · 预置真实模型、自定义路由与 `traces` 记录后调 `POST /api/system/reset-user-data` · `traces` 清空、`preserved_models` 包含原模型且 `get_api_key(mid)` 与原密钥一致。

### 8.2 手工验收脚本

#### A. 桌面视口（1280×800）

1. **打开模型服务面板**：访问 `http://127.0.0.1:8765`，进入「设置 → 模型服务」。预期：顶部清晰显示「模型服务与供应商」、当前默认模型徽章、`自定义接口` 与 `+ 接入主流平台` 按钮，零横向溢出。
2. **验证预置与三类地址分离**：点击 `+ 接入主流平台`，在下拉框依次切换「阿里云百炼（按量）」「阿里云百炼 Token Plan」「智谱开放平台（按量）」「智谱 Coding Plan」「Anthropic / Claude（原生）」「这台电脑的 Ollama / 本地离线模型」。预期：总计 24 家按国内/国外/本机三组呈现；「访问官网（获取 Key）」「接入教程」为独立外链且与只读「API 地址」不同；选本机离线时隐藏 API Key 框并露出 `8080` / `11434` 端口芯片。
3. **同 API 查找与追加模型**：选择已配平台填入有效密钥，点「查找模型」勾选 2 个模型保存；返回列表点击分组卡右上角 `+ 新增模型` 展开行内表单，仅填新模型 ID 按 Enter。预期：自动复用同组密钥无需重填，分组卡片数量加 1，刷新页面仍保留。
4. **单模型测速与批量运维**：分别点击有效模型与故意改错 Key 的分组模型的「测速」；点分组卡「统一修改」改分组标签并保存；对临时测试分组点「统一删除」并确认。预期：有效模型显示绿底耗时（ms），错误 Key 显示红底脱敏 HTTP 401；批量修改即时同步组内全部模型；批量删除清空整组且不影响「离线模拟模型」。
5. **上下文窗口与思考圆环验证**：切至「对话」，点击语音键紧左侧的 28×28px 圆形图标。预期：向上弹出底部锚定浮窗，顶部显「缓存命中 / 未命中」，展开明细可见 5 色分段条与 3 行缓存指标；拖动窗口滑块至 `64K`、思考滑块至 `深度思考`，关闭后重开及刷新页面，档位保持不变。
6. **日预算熔断验证**：进入「设置 → 上下文与护栏」，查看「模型费用可见性与每日预算熔断」卡片，将「每日后台辅助调用上限」设为 `1` 并关闭「允许后台辅助任务借用付费主模型」，保存后发起 2 轮对话。预期：徽章状态按实况刷新，主对话持续流畅输出。

#### B. 手机视口（360×780，DevTools 模拟 + Android 真机）

1. **手机独立直连配置**：以 360×780 打开「设置 → 模型服务」，核对标题显示「手机模型设置」，点击 `+ 接入主流平台` 填入有效云端 Key 并勾选 1 个长 ID 模型（如 `accounts/fireworks/models/deepseek-v3`）保存。预期：模态窗与分组卡片在 360px 宽下零横向滚动条，超长模型 ID 自动折行不破格，顶部显示 `手机直连默认：...`。
2. **GGUF 端侧免密保存**：在平台下拉选「手机本机 Ollama / 端侧 GGUF」，点击 `Ollama 11434` 芯片，手动输入模型名 `qwen2.5:3b` 直接保存（不填任何密钥）。预期：保存成功，卡片显示绿色「本机免密」标签，全页 DOM 检索零明文 `127.0.0.1`。
3. **无电脑离线直连对话与杀进程复开**：在 Android 真机断开电脑局域网（仅保留蜂窝/Wi-Fi 连云，或飞行模式连本机 GGUF），发送提问并验证流式出字；点击发送/停止按钮中止生成；划掉后台杀进程重开 App 再次提问。预期：无需重新填 Key 即可直接流式回答（Keystore 持久化生效），停止按钮即时断流。
4. **手机端圆环浮窗手势与安全区**：点击输入脚行圆环按钮，验证明细抽屉默认收起且不遮挡对话框，上滑抽屉标题栏平滑展开，面板不压盖中下方圆形功能球。

### 8.3 边界与故障注入

| 故障 / 边界场景 | 注入方法 | 预期系统表现 |
|---|---|---|
| 空库冷启动（0 用户模型） | 使用全新 `KW_DATA` 临时目录启动 | 自动创建 `mock` 与 11 槽默认路由，前端标注「离线模拟模型 · 去配置」，全部页面零报错 |
| 大数据量 `traces`（10,000+ 行） | 脚本批量插入 10,000 条 `traces` 后调 `GET /api/system/usage` 与 `get_budget_status()` | SQL 聚合在 `<100ms` 内完成，无全表 Python 扫描 OOM |
| 断网 / 上游超时 | 指向不可达测试端口或 monkeypatch `httpx.TimeoutException` | 首包前按 `(0.55s, 1.35s)` 重试 2 次再切备选模型；全部失败返回可读中文可重试报错，不卡死主线程 |
| API Key 失效（401/403） | 修改测试模型密钥为无效字符串 | `_is_transient_llm_error` 判定非瞬态，立即返回 HTTP 401 脱敏错误，不浪费退避重试时间 |
| 并发多标签页写模型与路由 | 两个并发请求同时调 `POST /api/system/models` 与 `PUT /api/system/routes` | SQLite WAL + `PRAGMA busy_timeout=5000` 下无 `database is locked` 失败，同签名模型幂等去重 |
| 跨主机窃密、DNS 失败与内网 SSRF | 传 `inherit_from_model_id` 指向他域 URL，或关闭 `allow_lan_services` 时传私网/回环/元数据/DNS 失败主机调 `/models/discover` 或 `rerank()` | 跨主机不附带 `Authorization`、DNS 异常与未开局域网开关的内网目标一律 Fail-Closed 拦截返回 `ok=False`、非回环返回 HTTP 403 |
| 后台触顶与本地模型锁 | 注册本地 Ollama 但未绑定主/辅路由，设置 `daily_call_limit=1` 触发后台熔断后运行记忆抽取与摘要 | 后台自动退回 `mock`，本地 Ollama 零唤醒、CPU 零额外算力占用 |
| 系统钥匙串失效场景 | 测试环境变量屏蔽 `keyring` 后保存 API Key | 桌面端转入 Windows DPAPI 密文保存或纯会话内存态并清晰告警，零明文 `secrets.json` 落盘 |
| 三语切换（`zh-CN` / `en` / `ja`） | 在设置切换界面语种后观察模型面板与 Mock/直连回复 | 界面按钮、圆环面板缓存标签及 Mock/移动端直连系统提示词同步切语种 |
| 系统开启「减少动态效果」 | 在 OS 或 DevTools 开启 `prefers-reduced-motion: reduce` 后操作思考滑块 | 角色伴跑与滑块阻尼动效降级为瞬时切换，核心档位读写完全不受影响 |

### 8.4 调试与排障技巧

1. **查看实时预算与追踪原始记录**：
   - `GET http://127.0.0.1:8765/api/system/models` 检查全部模型 `has_key`、`supports_cache`、`extra` 与 11 槽 `routes`；
   - `GET http://127.0.0.1:8765/api/system/usage?days=7` 检查 `today.bg_throttled`、`usd_exceeded`、`calls_exceeded`、`by_purpose`；
   - `GET http://127.0.0.1:8765/api/harness/traces?limit=50` 检查每轮 `model_id`、`tokens_in`、`tokens_out`、`tokens_cached`、`cost`、`latency_ms`、`error`。
2. **离线线缆请求体无损抓包（零付费消耗）**：使用 [replay.py](../../backend/app/harness/replay.py) 的 `ReplayCaptureProvider` 截获发往 OpenAI/Anthropic 适配器的真实 `ChatRequest`，核对 `system`、`system_dynamic`、`tools` 排序与 `reasoning_effort` 是否按预期组装。
3. **验证桌面端密钥安全路径**：目标态屏蔽明文 `secrets.json` 兜底；排障核验 `keyring` / DPAPI / 会话内存状态仅输出布尔存在状态（遵循 `L-02` 脱敏约束）。
4. **前端 DevTools 排障**：
   - Network 面板过滤 `/api/chat/stream`（EventStream 选项卡）逐条查看 `context`、`notice`、`usage` 事件中的 `provider_cached`、`prefix_reused`、`cost` 与 `breakdown`；
   - Application → Local Storage 检查 `kw_direct_providers_v2`、`kw_direct_active_model_v1`、`kw_effort_mem_v1:*`；在 Android Chrome Remote Debugging（`chrome://inspect`）的 Console 检查 `typeof window.KnowWeaveNative?.setSecret`。
5. **快速构造熔断复现数据**：在独立临时库（设置 `KW_DATA` 指向临时目录、绑定 `18765` 以上隔离端口，遵循 `L-11` 端口与数据隔离约束）调用 `PUT /api/harness/settings` 设 `daily_call_limit: 1`，再写入 1 条 `name='title'` 的 `traces` 记录即可立即观测 `bg_throttled=True` 全链路表现及 `rollover_hour=0` 切日复位效果。

---

## 9. 参考项目与可借鉴点

| 名称 | 类型 | 真实链接 | 具体借鉴点 | 对应本方案章节 |
|---|---|---|---|---|
| **LiteLLM（`BerriAI/litellm`）** | 开源项目 | https://github.com/BerriAI/litellm 与 https://github.com/BerriAI/litellm/blob/main/model_prices_and_context_window.json | 操作级故障转移（`fallbacks`）与预算级降级（`budget_fallbacks`）解耦；降级后按实际提供服务的模型核算费用；百余模型的结构化单价与上下文窗口映射表 | 第 3.3、3.4、3.6、11 节 |
| **Portkey AI Gateway（`Portkey-AI/gateway`）** | 开源项目 | https://github.com/Portkey-AI/gateway | 声明式错误码驱动重试（指数退避）、优先级链式主备切换及基于会话标识的粘性路由策略 | 第 3.4、6 节 |
| **OpenRouter API & Routing** | 标杆产品 | https://openrouter.ai/docs/quickstart | 双层解耦路由（模型选择 × 供应商容灾）、数组化 `models` 回退链、失败主请求零计费与统一实时目录检索体验 | 第 3.1、3.3、3.4 节 |
| **RouteLLM（`lm-sys/RouteLLM` / arXiv:2406.18665）** | 标准论文与开源项目 | https://arxiv.org/abs/2406.18665 与 https://github.com/lm-sys/RouteLLM | 基于人类偏好数据在强弱模型间动态路由，实现最高 2× 以上成本压降同时保持高回复质量，指导知络从静态 11 槽路由向复杂度自适应路由演进 | 第 3.3、11 节 |
| **Anthropic Prompt Caching 官方文档** | 标准文档 | https://docs.anthropic.com/en/docs/build-with-claude/prompt-caching | `tools -> system -> messages` 三断点 `cache_control: {"type": "ephemeral"}` 缓存顺序、5 分钟 TTL、`1.25×` 缓存写加价与 `0.1×` 缓存读折扣精确计费模型 | 第 3.5、3.6 节 |
| **OpenAI Prompt Caching 官方指南** | 标准文档 | https://platform.openai.com/docs/guides/prompt-caching | 静态前缀 `>=1024` tokens 自动触发缓存、`prompt_cache_key` 会话级热缓存副本路由及 `prompt_tokens_details.cached_tokens` 命中遥测 | 第 3.5、3.7 节 |
| **Tiktokenizer** | 动画与交互站 | https://tiktokenizer.vercel.app/ | 实时分段 Token 高亮、结构化占比展示与单次提示词成本即时可视化，启发知络上下文圆环 5 色分段条与费用明细看板 | 第 3.6、3.7 节 |
| **SmolChat-Android / Keyquill / DSH Reasoning Effort** | 开源项目与交互组件 | https://github.com/shubham0204/SmolChat-Android 、 https://github.com/R-Okauchi/keyquill 、 https://github.com/HanaAyane/dsh-reasoning-effort | 手机端侧 GGUF 本地免密推理接入、BYOK 密钥端侧加密不上传服务端架构、以及模型家族自适应磁吸思考滑块交互（遵守 `L-10` 仅借鉴架构与交互思路，零代码与品牌照搬） | 第 3.7、3.8 节 |

---

## 10. 历史问题与踩坑记录

本模块完整历史问题归档于 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md)（其中 `09` 模块直属 11 条：`KW-077` 至 `KW-087`，跨模块强关联 9 条）。核心踩坑与教训提炼如下：

| 问题编号 | 摘要 | 当前状态 | 核心教训与固化防线 |
|---|---|---|---|
| `KW-077` | 模型改名重复堆叠、残留套餐/主力/轻量标签、选择器误高亮与越界、缺按供应商批量运维 | 已修复 | 种子与合并严格按 `(provider, base_url, model)` 与稳定 `id` 锚定；落地分组批量改删 API 与自定义限高下拉 |
| `KW-078` | 写死过时推荐/回退模型、把 API 地址当官网、混入竞品参考仓品牌名、国内外与套餐未拆分 | 已修复 | 彻底清零硬编码模型清单与竞品名，拆分为 24 家官方预置并严格分离「访问官网」「接入教程」「API 地址」 |
| `KW-079` | 同 API 无法直接加模型、前端跨域 `fetch /models` 被 CORS 拦截且无法复用后端钥匙串密钥 | 已修复 | 桌面端探测一律走后端代理 `POST /api/system/models/discover`，并按同 API 继承已存密钥 |
| `KW-080` | 手机强依赖电脑局域网无法独立问答；端侧 GGUF 首版字段错位无法免 Key 保存 | 已修复 | 落地 Android `KnowWeaveNative`（`AndroidKeyStore` AES-256-GCM + 原生 SSE 桥）与 `ondevice_gguf` 免密端口接入 |
| `KW-081` | 手机连电脑默认绕经电脑中转延迟高、双端默认标签冲突、长模型 ID 在 360px 破格 | 已修复 | 确立「手机已配直连优先、电脑掉线自动回退手机直连」策略，网格改 `minmax(0, 1fr)` + 自动折词 |
| `KW-082` | 本地多个已配云端 Key 失效返 HTTP 401，界面缺少分组级一键验活与 401 高亮标红 | **未修复** | 已排入本方案第 11 节 P1 待办：在分组卡新增「一键验活」，遇 401 自动高亮并暂移出降级候选 |
| `KW-083` | 固定提示开销过重、Qwen3 无上限隐藏思考拖慢 30–55s、KV 缓存命中率低、浮窗文案含糊 | 已修复 | 固定开销压减 41%、配 Qwen3 默认思考上限 `1024/768`、对齐三断点缓存，浮窗统称「缓存命中 / 未命中」 |
| `KW-084` | 思考预算耗尽 `max_tokens` 腰斩 `stepboard` 围栏导致裸 SVG 变黑 | 已修复 | Provider 层强制 `max_tokens >= thinking_budget + 4096`，白板场景强制 `>=16384`，前端自愈未闭合围栏 |
| `KW-085` | 设主模型仅改前台 3 槽，导致 `summarize`/`extract`/`title`/`verify` 停留在 `mock` 生成空洞笔记 | **部分修复** | 后端已自动继承 7 类任务；前端仍需补齐 11 槽独立分工表（含 `memory`/`embed`/`rerank` 配置入口） |
| `KW-086` | Mock 串题答傅里叶、零来源造假 `[1]`、`extra` 为 `dict` 崩 `TypeError`、工具续轮丢教学模式 | **部分修复** | 分学科响应、零造假与 `dict` 兼容已修；多步工具续轮透传 `tutor`/`feynman` 模拟处理器待补 |
| `KW-087` | 单轮后台隐式触发 10–16+ 次调用、静默借用付费主力、Anthropic 缓存写漏计费、`kw.sqlite` 单价全 `0.0`、缺预算键与 UTC 日切 | **部分修复（双轨体制待收口）** | 1.25× 缓存写与预算框架已入码；2026-12-13 核查发现 `kw.sqlite` 7 模型单价全为 `0.0`、`seed.py` 缺 3 个预算键导致保存过滤、`memory`/`embed`/`rerank` 未纳入消费且缺包月次数+Token 配额轨，列入第 11 节 P0 整改 |
| `KW-054` / `KW-063` / `KW-073` / `KW-091` / `KW-144` / `KW-162` / `KW-163` / `KW-166` / `KW-167` | 跨模块关联问题：GLM-5 与思考覆盖、Anthropic 多步工具漂移、独立 Reranker 路由、MCP 工具名转义、双端资产漂移、禁露内网 IP、明文 Key 轮换、SSRF 与 `local_only` 混淆、`secrets.json`/`b64:` 弱兜底 | **部分修复（4 项升级入 P0）** | `KW-144`（`mobile_direct_llm.js` 等漂移）、`secrets.json` 明文降级与 Android `minSdk 22`/`b64:`、`discover`/`rerank` DNS Fail-Open SSRF、以及 `local_only` 拆分为内容隔离与 `airgapped_offline_mode` 均纳入第 11 节 P0 强制收口 |

---

## 11. 计划与实码差异及待办

### 11.1 计划目标态与 2026-12-12 实码基线（含 2026-12-13 校准）对照表

| 维度 | 2026-12-12 实码与实库现状（文件:行） | 2026-12-13 目标态结论（v6.0 & ADR 0001/0005） |
|---|---|---|
| **协议适配层数量** | 后端 `registry.py:40` `PROVIDERS` 为 **3 类**（`openai`/`anthropic`/`mock`）；`discover` 支持 3 协议 + Ollama；移动端直连支持 3 云协议（含原生 `gemini`）+ 端侧 `GGUF` | 统一口径为「后端 3 类适配类 + 移动端 3 云协议与端侧 GGUF」 |
| **路由存储表名** | 实码为独立 SQLite 表 `task_routes`（`db.py:35`、`registry.py:781`） | 维持 `task_routes` 11 槽结构并补齐前端分工配置 UI |
| **桌面密钥存储与 Android 最低版本** | [registry.py:160-198](../../backend/app/providers/registry.py#L160-L198) 在 `keyring` 失效时落盘明文 `secrets.json`；[variables.gradle:2](../../mobile/android/variables.gradle#L2) `minSdkVersion=22` 且 [MainActivity.java:569,610](../../mobile/android/app/src/main/java/ai/knowweave/app/MainActivity.java#L569) 保留 `b64:` 降级分支 | **列为 P0（ADR 0001）**：停用明文 `secrets.json`（改 Windows DPAPI 或纯会话内存告警）；Android 升至 `minSdkVersion 23+` 并移除 `b64:` |
| **模型发现与 Rerank SSRF 校验** | `_validate_discover_url()`（[registry.py:290-328](../../backend/app/providers/registry.py#L290-L328)）未封堵 RFC1918 私网/回环且 `except OSError: pass` 允许 DNS 失败穿透 | **列为 P0（ADR 0001）**：全链路实行 Fail-Closed SSRF（DNS 异常直接拒连），仅在「允许连接局域网服务」显式开关开启后放行本地 Ollama 与局域网服务 |
| **隐私开关与移动端隔离** | [api/system.py:221](../../backend/app/api/system.py#L221) 混用 `privacy.local_only=False`；[mobile_direct_llm.js:1395-1414](../../frontend/js/mobile_direct_llm.js#L1395-L1414) 仅过滤 `_private` 而未按 `allow_cloud=False` 拦截 | **列为 P0**：拆分为「`_private`/`allow_cloud=False` 内容隔离」与「全局 `airgapped_offline_mode` 纯断网锁」，同步堵住移动端 `allow_cloud=False` 缺口 |
| **双轨预算、参考价表与 `seed.py` 缺口** | 实查 `kw.sqlite` 全库 7 模型 `price_in`/`price_out` 均为 `0.0`；[seed.py:7-31,246](../../backend/app/harness/seed.py#L7-L31) `DEFAULT_SETTINGS` 缺 `daily_usd_limit`/`daily_call_limit`/`aux_use_paid_model` 致 `update_settings` 过滤；包月套餐无配额进度条；`studio_models_panel.js` 零用量看板 | **列为 P0（ADR 0005）**：补齐 `seed.py` 3 键；按量模型自动匹配可改内置参考价表，包月/本地零费率模型按每日调用次数+Token 配额条控制；账单看板并入 `studio_models_panel.js` |
| **全口径计费、切日时间与后台本地模型锁** | [registry.py:1191,1208,1213](../../backend/app/providers/registry.py#L1191) `_AUX_BG_TASKS` 缺 `"memory"`、`embed`/`rerank` 未计预算、日切用 UTC `date('now')`；无后台唤醒本地 Ollama 硬锁 | **列为 P0（ADR 0005）**：`"memory"`、`embed`、`rerank` 全额计入消费；日切对齐可定制 `rollover_hour`（默认 `0` / `00:00`）；未显式配置本地模型时锁定后台跳过唤醒 Ollama（见 §7 `L-13`） |
| **公开版开箱引导与 11 槽路由 UI** | `studio_models_panel.js:1022` 仅存死监听 `#btnSaveRoutes`；旧版冷启动引导侧重不足以突出云端强模型与包月套餐 | **列为 P0（ADR 0005）**：首屏优先引导云端强模型与包月套餐 + 零报错离线演示；落地 11 槽路由分工表与三档预设 |
| **主备自动降级** | `registry.py:849-1076` 已落地瞬态重试与最多 2 个备选切换，但降级按主模型单价记账（L1018/L1075）、缺前端 `model_fallbacks` UI 与 `retryPolicy` 未消费 | 降级主链路标 `[已落地]`，3 处细化缺口列为 P1 待办 |
| **双端思考协议与资产同步** | `anthropic.py:169` 未转发 `thinking_delta`；`mobile_direct_llm.js` 存在与 `mobile/www/` 字符数漂移且 `thinking_budget` 表与后端未对齐；`openModelEditor` 仅截断前 14 家预置 | 资产同步重打 APK 列入 P0（`KW-144`），双端协议与全预置展示列入 P1 |

### 11.2 优先级待办清单（P0 / P1 / P2）

#### P0（安全合规、双轨预算与高优阻断核心链路）

1. **P0-1：凭据安全加固与 Fail-Closed SSRF 闭环（ADR 0001）**
   - **范围**：[registry.py:160-198,290-328](../../backend/app/providers/registry.py#L160-L198)、[variables.gradle:2](../../mobile/android/variables.gradle#L2)、[MainActivity.java:569,610-613](../../mobile/android/app/src/main/java/ai/knowweave/app/MainActivity.java#L569)、[system.py](../../backend/app/api/system.py)
   - **内容**：桌面端彻底移除 `secrets.json` 明文兜底，`keyring` 失效时切换 Windows DPAPI（`CryptProtectData`）加密或仅会话内存驻留并显式弹窗告警；Android 升至 `minSdkVersion 23+` 并删除 `b64:` 降级逻辑；`_validate_discover_url()` 与 `LLM.rerank()` 改为 Fail-Closed SSRF（DNS 异常直接阻断），默认拦截 RFC1918 与回环，仅在显式开启「允许连接局域网服务」开关后放行本地 Ollama/局域网模型端口。
   - **验收标准**：`test_secrets_bans_plaintext_and_android_minsdk23` 与 `test_ssrf_fail_closed_and_allow_lan_opt_in` 全绿。
2. **P0-2：拆分内容隔离与 `airgapped_offline_mode` 纯断网开关并补全移动端拦截**
   - **范围**：[system.py:221](../../backend/app/api/system.py#L221)、[registry.py:811-813](../../backend/app/providers/registry.py#L811-L813)、[mobile_direct_llm.js:1395-1414](../../frontend/js/mobile_direct_llm.js#L1395-L1414)
   - **内容**：将 `privacy.local_only` 拆解为「`_private` / `allow_cloud=False` 内容隔离」与「全局 `airgapped_offline_mode` 纯断网模式」；移动端 `retrieveLocalDirectRag()` 同步对 `allow_cloud=False` 知识库片段执行云端直连阻断。
   - **验收标准**：`test_airgapped_mode_vs_allow_cloud_false_split` 通过，纯断网下零云端调用，仅局部私密库隔离时非私密云端对话正常。
3. **P0-3：落地双轨预算体制、内置参考价表、补全 `seed.py` 键、`rollover_hour=0` 切日与后台本地模型锁（ADR 0005）**
   - **范围**：[seed.py:7-31,246](../../backend/app/harness/seed.py#L7-L31)、[registry.py:1191-1268](../../backend/app/providers/registry.py#L1191-L1268)、[studio_models_panel.js](../../frontend/js/studio_models_panel.js)
   - **内容**：在 `seed.py` `DEFAULT_SETTINGS` 补全 `daily_usd_limit`、`daily_call_limit`、`aux_use_paid_model`；为按量模型内置可改参考价目表（解决 `kw.sqlite` 7 模型全 `0.0` 问题），为包月 Token Plan / Coding Plan 与本地零费率模型提供「每日调用次数 + Token 配额进度条」控制轨道；将 `"memory"`、`embed`、`rerank` 全口径计入消费；日切边界对齐可定制 `rollover_hour`（默认 `0` / `00:00`）；全面落实施加「严格后台本地模型禁用锁」，未显式将主/辅路由设为本地模型时跳过唤醒本地 Ollama。
   - **验收标准**：`test_dual_track_budget_memory_embed_rerank_and_rollover_zero` 与 `test_bg_local_model_lock_never_wakes_unselected_ollama` 全绿；`PUT /api/harness/settings` 保存预算阈值不丢失。
4. **P0-4：公开版引导优先云端/包月、落地 11 槽路由 UI 与同步 Android 资产（`KW-144`）**
   - **范围**：[studio_models_panel.js](../../frontend/js/studio_models_panel.js)、`frontend/js/mobile_direct_llm.js`、`mobile/www/`、`mobile/build_apk.bat`
   - **内容**：首屏与引导流优先引导云端强模型与包月套餐，并提供零报错离线演示模式；在模型服务页渲染 11 槽任务分工表（接通 `#btnSaveRoutes` 与 `[data-route-task]`）及三档预设；执行 `mobile/build_apk.bat` 同步全量漂移文件并重打 APK。
   - **验收标准**：`frontend/js/` 与 `mobile/www/js/` 全量文件 SHA-256 100% 一致，桌面 `1280×800` 与手机 `360×780` 可独立配置全部 11 槽位。

#### P1（体验深化与工程加固）

5. **P1-1：在「设置 → 模型服务」顶部收口双轨用量看板与 `by_purpose` 明细**
   - **范围**：[studio_models_panel.js](../../frontend/js/studio_models_panel.js)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)
   - **内容**：将包月/本地配额进度条、按量估算账单进度条、今日缓存节省量（`today_tcached`）、主对话 vs 后台辅助拆分（含 `memory`/`embed`/`rerank`）及 `by_purpose` 明细直接展示在模型服务面板顶部，并与「上下文与护栏」页共享单一数据源（消除 `24000` vs `16000` 离线回退默认值不一致）。
   - **验收标准**：模型服务页直接可见双轨预算进度条与全口径 `by_purpose` 明细，修改日预算上限后双页面实时同步。
6. **P1-2：修复降级后费用归属与主备切换计费准确性**
   - **范围**：[registry.py:1018,1075](../../backend/app/providers/registry.py#L1018)
   - **内容**：降级切至备选模型后按 `active_model`/`used_model` 自身单价或配额核算消费。
   - **验收标准**：新增单测 `test_fallback_cost_uses_active_model_price` 全绿。
7. **P1-3：供应商分组「一键验活」与 401 失效高亮隔离（`KW-082`）**
   - **范围**：[registry.py](../../backend/app/providers/registry.py)、[system.py](../../backend/app/api/system.py)、[studio_models_panel.js](../../frontend/js/studio_models_panel.js)
   - **内容**：按供应商分组提供一个「批量验活」动作（每组仅发 1 次轻量探测避免多模型重复扣费），对 401/403 鉴权失效分组在卡片标红提示并自动暂移出自动降级候选池。
   - **验收标准**：3 组中 1 组 Key 失效时，点击批量验活 `<5s` 内准确标红失效分组，对话降级自动跳过该失效分组。
8. **P1-4：对齐双端思考协议、补齐 Anthropic `thinking_delta`、消费 `retryPolicy`、扩展 24 预置与 `model_fallbacks` 编排**
   - **范围**：[anthropic.py](../../backend/app/providers/anthropic.py)、[mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js)、[studio_models_panel.js](../../frontend/js/studio_models_panel.js)
   - **内容**：`AnthropicProvider` 改为先合并 `extra.body` 再应用会话 `reasoning_effort` 并在 `stream()` 转发 `thinking_delta`；移动端直连同步 `max_tokens >= thinking_budget + 4096` 与 GLM-5 `off -> minimal` 适配；落地 `retryPolicy`（`none`/`transient`/`aggressive`）到移动端直连与后端同步参数；移除 `openModelEditor` 的 `presets.slice(0, 14)` 截断；提供前端 `model_fallbacks` 编排入口；Mock 续轮透传 `tutor`/`feynman` 处理器（`KW-086`）。
   - **验收标准**：Anthropic 扩展思考流正常在纯灰折叠区展示思考过程；`retryPolicy="none"` 时模拟 429 仅请求 1 次不重发；单模型编辑弹窗展示全部 24 家预置。

#### P2（中长期演进方向）

9. **P2-1：跨端按需合并移动端直连脱敏用量与订阅周期多级预警**
   - **内容**：扩展月度/周度套餐配额多档提醒线，并通过 IndexedDB 汇总移动端直连调用 `usage`（零密钥、全脱敏）在跨端同步时并入全局账单。
   - **验收标准**：手机离线直连 3 轮后同步电脑，电脑端 `/api/system/usage` 准确合并计入该 3 轮 Token 与次数消耗。
10. **P2-2：零额外 LLM 的启发式复杂度轻路由（RouteLLM 轻量演进）**
    - **内容**：在 `chat` 槽位内提供可选的规则级强弱模型轻路由（短查询/格式转换自动分流高性价比快模型，长证明/代码/白板走旗舰模型），仍严格遵守本地模型锁。
    - **验收标准**：开启轻路由后在 50 条混杂难易度的测试集上额外路由延迟 `<5ms`、总估算费用降低 `>=30%`。
