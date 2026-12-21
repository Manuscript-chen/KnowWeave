# 专项子方案 07：知识库选择、零 Token 路由与可信 RAG 设计

| 文档属性 | 内容说明 |
|---|---|
| **隶属总框架** | [知络总架构与板块规划书](../总架构与板块规划书.md) |
| **分工定位** | 负责多知识库全生命周期管理、轻量化零伪向量冷启动（纯本地 FTS5 与 BM25 兜底加后台防饥饿安全补算队列）、多格式本地文档与公开网页及 PDF 文献参考箱经草稿箱溯源入库、S7 零 Token 两阶段级联自动选库路由、日常问答零额外大模型极速直排与精读按需精筛压缩、三路混合检索、三级隐私感知语义重排、三档引用严格度与事后断言核查，以及移动端离线参考库检索 |
| **当前状态** | `[部分落地]`（核心多格式入库、轻量化零伪向量冷启动与 `GET /api/kb/embed-status`、`POST /api/kb/embed-backfill` 安全补算队列、独立深模块 [recommender.py](../../backend/app/rag/recommender.py) 与改名删库自动清缓存、日常问答零额外大模型直排默认档位与 `#kbDeepReadingToggle` 精读切换、`GET` 与 `POST /api/kb/search` 零 404 对齐、RRF 混合检索与三级重排、`private_vault_enabled` 与 `airgapped_offline` 双隐私锁及同步通道 `allow_cloud=False` 隔离保真、公开网页与 PDF 经 `study_drafts` 草稿箱确认门禁、前端 `citations.out_of_range` 与 `verify.supported_ratio` 消费及双端 179 份文件 SHA-256 一致门禁均已落地；前端单库 `allow_cloud`、`contextual`、`chunk_size` 编辑控件、`agent.py` 核查结果持久化、主链路接入独立 `routes["rerank"]`、会话级推荐屏蔽持久化与中长期 OCR 及 `sqlite-vec` 演进待收口，详见第 11 节） |
| **后端核心代码** | [rag/kb.py](../../backend/app/rag/kb.py)、[rag/recommender.py](../../backend/app/rag/recommender.py)、[rag/ingest.py](../../backend/app/rag/ingest.py)、[rag/verify.py](../../backend/app/rag/verify.py)、[rag/catalog.py](../../backend/app/rag/catalog.py)、[api/kb.py](../../backend/app/api/kb.py)、[config.py](../../backend/app/config.py)、[net_guard.py](../../backend/app/net_guard.py)、[vault/store.py](../../backend/app/vault/store.py)、[store/public_extractor.py](../../backend/app/store/public_extractor.py)、[learn/drafts.py](../../backend/app/learn/drafts.py)、[store/catalog_store.py](../../backend/app/store/catalog_store.py)、[providers/registry.py](../../backend/app/providers/registry.py)、[providers/mock.py](../../backend/app/providers/mock.py)、[harness/context.py](../../backend/app/harness/context.py)、[harness/seed.py](../../backend/app/harness/seed.py)、[sync/bundle.py](../../backend/app/sync/bundle.py)、[sync/merge.py](../../backend/app/sync/merge.py) |
| **前端核心代码** | [offline_api.js](../../frontend/js/offline_api.js)、[chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js)、[chat_view.js](../../frontend/js/chat_view.js)、[chat_inspector_panel.js](../../frontend/js/chat_inspector_panel.js)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)、[studio_view.js](../../frontend/js/studio_view.js)、[sync_manager.js](../../frontend/js/sync_manager.js)、[mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js) |
| **最后核验日期** | 2026-12-14（基于全仓 100 个 Python 文件、305 条 OpenAPI 路由、52 张 SQLite 表迁移版本 4、63 个测试文件 510 项收集用例、`eval_suite` 33 项全通、179 份双端网页资产 SHA-256 零漂移，以及工单 `05`、`07`、`08`、`12` 与架构深化 `C3` 至 `C7` 实码核验） |
| **关联子方案** | [00 编写规范](./00_计划书编写规范与统一模板.md)、[02 笔记内核](./02_笔记内核与Obsidian兼容设计.md)、[03 知识网图谱](./03_知识网图谱与双证据真相源设计.md)、[05 资料商城](./05_资料商城与开放内容包生态设计.md)、[06 记忆与上下文](./06_记忆系统与上下文工程设计.md)、[08 联网搜索与抓取](./08_联网搜索与网页内容抓取引擎设计.md)、[09 模型路由与预算](./09_模型服务、任务路由与Token预算控制设计.md)、[10 Agent Harness](./10_Agent_Harness工程内核与项目实战设计.md)、[18 跨设备同步](./18_跨设备加密同步与备份还原设计.md)、[19 全站参数字典](./19_全站可调参数总字典与场景调优手册.md)、[20 安全隐私与质量门禁](./20_安全隐私纵深、测试评测与工程质量门禁设计.md)、[21 问题全量汇总](./21_项目问题与错误全量汇总.md) |

---

## 1. 目标与验收效果

在个人长期学习环境中，用户往往同时维护数十套跨学科课程教材、公开教育文献与个人笔记。如果为了实现语义检索而在安装包中捆绑数百 MB 的本地向量模型权重，会导致安装体积臃肿并拉高普通笔记本的资源开销；而如果在未配置真实嵌入模型时退而写入随机哈希伪向量，则会严重污染向量表与路由质心，在历史实测中曾直接引发高达 `85.7%` 的误推荐与续聊全败。此外，倘若日常每一轮轻问答都要先串行调用辅助小模型执行精筛与压缩，又会明显拖慢首字响应；一旦缺乏清晰的内容隔离与引用核查机制，本地保密课件可能被误发云端，模型的回答也难以逐句查证出处。

基于上述痛点，本方案将知识库与检索增强链路确立为轻量化冷启动、零 Token 选库路由、日常极速直排与可信溯源核查四位一体的架构。具体而言，公开安装包坚持零大型向量模型捆绑，在未配置真实嵌入模型或发生瞬时异常时，彻底禁止写入 `mock_embed` 伪向量，直接依靠纯本地 SQLite FTS5 与 BM25 加短词 LIKE 稳定工作，并将待算切块登记至持久化补算队列；在数十个多学科库并存时，通过独立深模块 [recommender.py](../../backend/app/rag/recommender.py) 以纯算法两阶段级联方式在毫秒级完成零 Token 选库路由；日常对话默认关闭额外辅助小模型直排检索，仅在精读模式或用户显式开启深度精读开关时才按需启用精筛与定向压缩；全程由单库 `allow_cloud`、私密目录开关 `private_vault_enabled` 与全局纯断网 `airgapped_offline` 正交守门，同时确保公开网页与 PDF 抽取条目 100% 先停靠 `study_drafts` 草稿箱确认溯源后再入正式库。

为了使上述目标可量化、可验证，本模块确立以下 5 项核心验收指标：

1. **轻量化安装包冷启动与零伪向量污染（ADR 0005）**：公开安装包不捆绑数百 MB 本地向量权重；在未配置真实嵌入模型或嵌入请求发生瞬态失败时，向 `chunks`、`note_embeddings`、`memory_items` 与 `concepts` 写入 `mock_embed` 256 维伪向量的条数严格为 `0`（启动与检索同步自动清理历史残留伪向量），由零体积纯本地 FTS5（trigram）、BM25 加短词 LIKE 稳定兜底；接入云端或主动启用本地嵌入模型后进入持久化后台安全补算队列（`settings.embed_backfill_queue`）。
2. **零 Token 自动选库路由与日常极速检索档位**：在 31 至 32 个多学科知识库、约 2.36 万切块规模下，由独立深模块 [recommender.py](../../backend/app/rag/recommender.py) 承担选库路由，全程零大模型 Token 消耗，热查询均值不超过 `10ms`（实测 `4.40ms`），112 道标准评测集实测 `Hit@1 >= 95%`（实测 `98.3%`）、`Hit@3 = 100%`、`FPR = 0%`。日常 `chat`、`tutor` 与 `quiz` 问答默认关闭 `ai_filter`、`ai_compress` 与 `deep_reading`，检索构建耗时低于 `50ms` 且额外小模型调用次数为 `0`，与精读模式或显式开启 `#kbDeepReadingToggle` 的深度精筛清晰分档。
3. **三路混合检索与居中滑窗证据保真**：融合 BM25（FTS5 trigram 加短词 LIKE）、已配真实维度向量的 C++17 批量余弦以及本地笔记三路 `RRF(k=60)`，单库锁定检索耗时不超过 `20ms`（实测 `5.40ms`，全 31 库热页缓存 `105ms` 至 `229ms`）；长切块经 `excerpt_around_query()` 按查询词密集锚点居中取窗，公式与核心词切丢率不超过 `3%`（实测由 `15.3%` 降至 `2.4%`）。
4. **私有库隔离、纯断网双控与草稿箱溯源门禁**：单库 `allow_cloud=False`、`privacy.private_vault_enabled` 与全局 `privacy.airgapped_offline`（兼容别名 `local_only`）正交分治；`allow_cloud=False` 知识库在上下文化、向量补算、语义重排、精筛压缩、主对话、`search_kb` 及非本地备份跨端同步全链路保持零云端外发；免登录公开教育网页与公开 PDF 抽取条目 100% 先进入 `study_drafts` 草稿箱并保留来源网址与许可署名，经人工确认后方写入正式库。
5. **可信引用核查与双端一致可用**：三档引用严格度（`strict`、`balanced` 与 `free`）在中、英、日三语对话中完整生效；点击正文 `[n]` 徽标在桌面与手机双端均能直达高亮出处切块；`strict` 模式或开启 `verify_answers` 自动运行断言核查并回显越界编号与支撑率；桌面（`1440×900` 与 `1280×800`）与手机（`390×844` 与 `360×780`）双端离线可用，且 `scripts/preflight.py` `Layer 3B` 保障电脑端与手机端 179 份网页资产 SHA-256 完全一致。

---

## 2. 子架构、核心函数与源码讲解

### 2.1 子架构总览与数据流向

多知识库检索系统同时横跨离线存储、毫秒级路由、隐私感知重排与交互式溯源四个阶段。为了避免单一文件膨胀并保证每个子系统独立可测，后端在架构深化 `C7` 中将原 `kb.py` 内的零 Token 选库路由引擎下沉为独立深模块 [recommender.py](../../backend/app/rag/recommender.py)（`kb.py` 保留兼容重导出并在改名或删库时主动失效路由缓存），同时在前端 `C3` 重构中将移动端离线参考库桥接拆入 [offline_api.js](../../frontend/js/offline_api.js)，整体形成入库与补算、零 Token 级联路由、混合检索与分级重排以及可信核查四层流水线。

具体而言，在底层存储与入库层，所有知识库元数据、文档、切块、真实 float32 向量与全文倒排表统一存储在 SQLite（`knowledge_bases`、`documents`、`chunks` 与 `chunks_fts`），并保持与个人知识网解耦，绝不在安装官方精选库或手动刷新时向 `concepts` 强灌未学教材目录节点。在路由层，`recommender.py` 维护受数据库结构签名守护的内存路由索引 `_CENTROID_CACHE`，结合草稿词、会话主题、逻辑链活跃命题与去噪历史在 `10ms` 内完成多通道共识选库，仅在弱命中或显式搜索时惰性触发 CRCS FTS5 正文验证。在检索与核查层，`kb.search()` 按 `RRF(k=60)` 合并 BM25、真实向量（仅已配真模型时启用）与公开笔记，再按内容隔离与纯断网双隐私闸门分流至独立 Cross-Encoder API、精读 LLM 打分或日常极速本地重排；对话回复末尾经 `hooks.py` 与 `agent.py` 调用 [verify.py](../../backend/app/rag/verify.py) 完成规则引用扫描与逐断言核对，并将事件推送至前端实现点击 `[n]` 定位高亮。

#### 子系统整体架构图

```mermaid
flowchart TB
    subgraph Ingest["轻量化入库、草稿溯源与向量安全补算层"]
        DOC["本地九种格式文档与公开网页 PDF 抽取<br/>ingest.py 与 public_extractor.py"]
        DRAFT["统一草稿箱人工确认门禁<br/>study_drafts 与 drafts.py"]
        CHK["体积与防炸弹校验加保尾切块<br/>chunk_text 保尾逻辑"]
        EMB["零伪向量嵌入与后台防饥饿补算<br/>_embed_for_kb 与 process_embed_backfill"]
        DB[("SQLite 知识库存储<br/>knowledge_bases documents chunks chunks_fts")]
    end

    subgraph Route["S7 零 Token 两阶段级联路由层"]
        GATE["信号来源门控与前置去噪<br/>续聊识别、剥套话、去否定与代码识别"]
        S1["第一阶段亚十毫秒三通道<br/>BM25F、C++17 PPR 聚合与语料 IDF"]
        S2["第二阶段惰性正文验证<br/>规模归一化 CRCS FTS5"]
        FUSE["多通道共识加权与绝对相对阈值截断<br/>recommender.py"]
    end

    subgraph Retrieve["混合检索、双隐私闸门重排与可信核查层"]
        RRF["三路 RRF 倒数排名融合<br/>BM25、真实向量余弦与公开笔记"]
        PRIV{"双隐私闸门校验<br/>allow_cloud、private_vault 与 airgapped"}
        RR1["第一级 独立 Cross-Encoder API<br/>net_guard 单一出网网关"]
        RR2["第二级 精读模型精筛压缩<br/>仅 reading 或显式开启 deep_reading"]
        RR3["第三级 日常零模型本地重排<br/>local_rerank_score 毫秒直排"]
        CTX["上下文装配与居中抽窗<br/>excerpt_around_query 与 L4 严格度"]
        VER["事后引用与断言核查<br/>citation_check 与 verify_answer"]
    end

    DOC -->|"公开网页与 PDF 先审后入"| DRAFT --> CHK
    DOC -->|"本地文件直接入库"| CHK
    CHK --> EMB --> DB
    GATE --> S1
    S1 -->|"置信度不足或搜索模式"| S2
    S1 --> FUSE
    S2 --> FUSE
    FUSE -->|"推荐或挂载知识库编号"| RRF
    DB --> RRF --> PRIV
    PRIV -->|"允许上云且配置独立重排"| RR1 --> CTX
    PRIV -->|"允许上云且开启精读精筛"| RR2 --> CTX
    PRIV -->|"日常极速档、私有隔离或纯断网"| RR3 --> CTX
    CTX --> VER
```

#### 从草稿自动推荐到混合检索与点击引文溯源的完整时序图

```mermaid
sequenceDiagram
    participant U as "用户终端"
    participant KBP as "参考库面板 chat_summary_kb_panel.js"
    participant REC as "零 Token 路由 recommender.py"
    participant KB as "混合检索与核查 kb.py 与 verify.py"
    participant CV as "对话视图与检查器 chat_view.js"

    U->>KBP: 在输入框键入专业问题草稿
    Note over KBP: 经 460ms 防抖并生成递增序号 mySeq
    KBP->>REC: 静默请求 POST /api/kb/recommend
    REC->>REC: 前置去噪、三通道打分与按需 CRCS 验证
    REC-->>KBP: 返回高置信候选库与匹配原因（零 LLM 耗时小于 10ms）
    KBP->>KBP: 核对当前会话未切换且序号最新后展示推荐条
    U->>KBP: 点击推荐按钮一键挂载并发送问题
    KBP->>KB: 对话上下文携带 sessions.kb_ids 调用 kb.search
    KB->>KB: 执行 BM25、真向量与笔记三路 RRF 并按隐私闸门排序
    KB-->>CV: 注入编号来源生成回复并推送 sources、citations 与 verify
    U->>CV: 点击回答正文中的内联徽标 [1]
    CV->>CV: 展开右侧参考来源标签并以强调色高亮对应卡片
```

从上述架构图与时序图可以看出，本模块在两条关键路径上做好了职责分离：选库与日常检索全部建立在确定性本地算法和 SQLite 倒排索引之上，不消耗额外模型费用也不依赖笨重安装包；而凡涉及外发云端的上下文化、向量补算、语义重排与事后核查，均先经过隐私双闸门与单一出网网关 `net_guard` 过滤，任何失败都能平滑回退到本地等价实现，保证主对话零中断。

---

### 2.2 核心业务流程图

为了展示最核心的工程决策与边界分支，下文给出轻量化入库与防饥饿补算、S7 零 Token 路由信号门控、以及混合检索与引用核查三张业务流程图。

#### 流程图 1：轻量化文档入库、零伪向量保护与防饥饿后台安全补算

```mermaid
flowchart TD
    I1(["接收上传文件、粘贴文本或公开抽取请求"]) --> PUB{"来源是否为公开网页或公开 PDF"}
    PUB -->|"是"| STG["经 net_guard 抓取后先入 study_drafts 草稿箱<br/>保留来源网址与许可署名等待确认"]
    PUB -->|"否"| ISO{"来源路径命中私密、记忆或冲突目录"}
    STG -->|"用户审阅确认"| ISO
    ISO -->|"命中隔离路径"| REJ(["返回 403 禁止入库"])
    ISO -->|"放行"| PARSE["格式白名单校验、50MB 与 200MB 防炸弹解析"]
    PARSE --> CHUNK["按 chunk_size 与保尾逻辑切块写入 chunks_fts"]
    CHUNK --> HAS_E{"是否配置真实嵌入模型且允许上云"}
    HAS_E -->|"未配置真实模型"| KW_ONLY["记录 keyword_only 保持向量为空<br/>登记入 embed_backfill_queue"]
    HAS_E -->|"allow_cloud 为假遇云端模型"| DEF_NC["记录 deferred_no_cloud 保持向量为空"]
    HAS_E -->|"允许且配置真实模型"| CALL_E["分批调用真实嵌入模型写入 float32 向量"]
    CALL_E -->|"瞬态失败或长度不符"| DEF_ERR["记录 deferred_error 零伪向量写入并入补算队列"]
    CALL_E -->|"成功"| OK_E(["记录 route 向量就绪"])
    KW_ONLY --> BF["后续配置真实模型后触发 process_embed_backfill"]
    DEF_ERR --> BF
    BF --> SQL_F["云端嵌入在 SQL 层过滤 allow_cloud 公开库防饥饿<br/>受后台本地模型锁管控分批补算"]
```

这一流程解决了轻量化冷启动与长期混合检索之间的矛盾：在尚未配置嵌入模型时，用户上传任何课程 PDF 或讲义都能瞬间完成全文建索并立即用于问答，数据库里不会混入一颗假向量；待日后接入云端嵌入接口并点击补算时，SQL 层的 `AND k.allow_cloud = 1` 预过滤确保了大量保密库切块不会排在队头把公开库饿死。

#### 流程图 2：S7 零 Token 两阶段级联选库路由与信号源优先级门控

```mermaid
flowchart TD
    R1(["收到 recommend_kbs 请求"]) --> EMPTY{"知识库总数为零"}
    EMPTY -->|"是"| RET_E(["返回 source 为 empty 与空列表"])
    EMPTY -->|"否"| MODE{"请求模式为 search 还是 recommend"}
    MODE -->|"search 模式"| S_SRC["严格仅取当前搜索词<br/>零混入会话历史与画像"]
    MODE -->|"recommend 模式"| Q_CHK["去除否定从句并提取草稿领域术语"]
    Q_CHK --> Q_HIT{"草稿含明确学科或代码术语"}
    Q_HIT -->|"是"| USE_Q["信号源定为 query 支持中途秒切主题"]
    Q_HIT -->|"否"| SESS_CHK{"当前会话含主题、逻辑链或去噪消息"}
    SESS_CHK -->|"是"| USE_S["信号源定为 session 续聊无缝承接"]
    SESS_CHK -->|"否"| BLANK{"输入草稿是否为空白"}
    BLANK -->|"是"| USE_P["信号源定为 profile 读专业目标兜底"]
    BLANK -->|"否"| NONE_R(["纯闲聊无信号诚实返回 source 为 none"])
    S_SRC --> STAGE1
    USE_Q --> STAGE1
    USE_S --> STAGE1
    USE_P --> STAGE1
    STAGE1["Stage 1 亚十毫秒三通道并行打分<br/>BM25F、C++17 PPR 聚合与语料 IDF"] --> NEED2{"search 弱命中或 Stage 1 置信度不足"}
    NEED2 -->|"触发"| STAGE2["Stage 2 惰性执行规模归一化 CRCS FTS5 正文验证"]
    NEED2 -->|"跳过"| CONS
    STAGE2 --> CONS["接地证据门控加多通道共识加权"]
    CONS --> CUT["按绝对阈值与相对 top1 阈值截断返回"]
```

该路由设计最关键的工程取舍在于将搜索模式与自动推荐模式彻底分流，并为自动推荐设定了严格的信号优先级：只要用户输入了新的学科术语或代码堆栈，路由立刻切换到新主题避免串台；输入“我们继续”等口语续聊词时则自然回落至当前会话主题与逻辑链命题；遇到纯闲聊则依靠接地证据门控诚实返回空列表，彻底消除为了凑数而硬推无关库的烦人误报。

#### 流程图 3：三路 RRF 混合检索、隐私分级重排与事后引用核查

```mermaid
flowchart TD
    Q1(["发起 kb.search 或对话上下文检索"]) --> POOL["校验参数并展开召回池"]
    POOL --> B_PATH["路径一 BM25 FTS5 全文加短词 LIKE"]
    POOL --> V_PATH{"路径二 是否已配真实嵌入模型"}
    V_PATH -->|"是"| VEC["按维度分组调用 C++17 批量余弦<br/>云端嵌入剔除私有库"]
    V_PATH -->|"否"| V_EMPTY["返回空列表零伪向量回退"]
    POOL --> N_PATH{"路径三 是否开启笔记融合"}
    N_PATH -->|"是"| NOTE["读取公开笔记并二次过滤隔离路径"]
    N_PATH -->|"否"| N_SKIP["跳过笔记路"]
    B_PATH --> RRF["按 k 为 60 执行 RRF 倒数排名融合"]
    VEC --> RRF
    V_EMPTY --> RRF
    NOTE --> RRF
    N_SKIP --> RRF
    RRF --> RR_CHK{"是否启用语义重排"}
    RR_CHK -->|"否（日常极速档）"| EX["居中滑窗摘录并注入带编号来源"]
    RR_CHK -->|"是"| TIER["依隐私闸门分流 Cross-Encoder、LLM 或本地四维重排"]
    TIER --> EX
    EX --> GEN["按 L4 三档严格度约束模型生成回复"]
    GEN --> VER["执行 citation_check 规则扫描<br/>strict 或 verify_answers 追加 verify_answer 逐断言核查"]
```

通过把 `RRF(k=60)` 作为多路合并底座，系统无需费力对齐 BM25 负对数分值与向量余弦的量纲差异，且在没有向量模型的冷启动环境下依然能依靠第一路与第三路平稳输出。回复生成后的双层核查则兼顾速度与严谨：所有带来源回复都先走零耗时的正则与公式剥离规则检查，高严谨考证场景再开启大模型逐断言核对并在异常时降级至本地重合度算法。

---

### 2.3 实现本模块编写的核心函数

为了支撑上述全链路能力，后端与前端分别构建了 17 个核心函数，其文件位置、职责及输入输出如下两表所示。

#### 后端核心函数清单

| 所在文件 | 函数名 | 功能说明 | 输入与输出 |
|---|---|---|---|
| [kb.py](../../backend/app/rag/kb.py#L310) | `has_real_embed_model()` | 判定当前 `embed` 路由是否显式配置了真实可用嵌入模型，严禁将 `mock` 当作真实模型，并按 `allow_cloud` 校验云端模型可用性 | 输入 `allow_cloud` 布尔参数；输出布尔值 |
| [kb.py](../../backend/app/rag/kb.py#L690) | `_embed_for_kb()` | 文档入库时的安全嵌入封装；未配真模型、私密库遇云端或接口瞬态失败时返回全 `None` 向量列表与状态码，零写入 `mock_embed` | 输入 `kb` 字典与待嵌入文本列表；输出 `(vecs, embed_mode)` 二元组 |
| [kb.py](../../backend/app/rag/kb.py#L717) | `add_document()` | 文档入库总控；完成隔离路径拒写、9 格式抽取、保尾切块、可选 `allow_cloud` 门控上下文化、安全嵌入、写入 `chunks_fts` 与登记补算队列 | 输入 `kb_id`、`title`、正文或文件字节流与来源；输出含 `chunk_count` 与 `meta` 的文档字典 |
| [kb.py](../../backend/app/rag/kb.py#L498) | `cleanup_mock_embeddings()` | 扫描并清空历史残留的 256 维 `mock_embed` 伪向量（覆盖 `chunks`、`note_embeddings`、`memory_items` 与 `concepts` 四表）并转入补算队列 | 无入参；输出清理与入队统计字典 |
| [kb.py](../../backend/app/rag/kb.py#L532) | `process_embed_backfill()` | 防饥饿受控向量补算器；仅在配置真实模型时按 `EMBED_BATCH=64` 补算切块与公开笔记，云端嵌入直接在 SQL 层过滤 `k.allow_cloud = 1` | 输入单次补算上限 `limit`（`1` 至 `256`）；输出处理数、跳过数、错误数与最新队列状态 |
| [kb.py](../../backend/app/rag/kb.py#L1113) | `search()` | 三路混合检索总入口；校验查询与参数，并发组装 BM25、真实向量余弦与笔记排序列表，经 `RRF(k=60)` 融合并按需触发 `_rerank()` | 输入 `query`、`kb_ids`、`k`、`include_notes` 与 `rerank`；输出带分值与出处字段的片段列表 |
| [kb.py](../../backend/app/rag/kb.py#L973) | `local_rerank_score()` 与 `_rerank()`（[kb.py:1018](../../backend/app/rag/kb.py#L1018)） | 实现独立 Cross-Encoder API、LLM 打分与四维本地启发式重排三级降级，确保 `allow_cloud=False` 切块始终走本地重排零外发 | 输入查询词、候选列表与知识库字典；输出附 `rerank_score` 与 `rerank_backend` 的重排列表 |
| [kb.py](../../backend/app/rag/kb.py#L211) | `update_kb()` 与 `delete_kb()`（[kb.py:236](../../backend/app/rag/kb.py#L236)） | 更新知识库属性或单事务级联删除 `chunks_fts`、`chunks`、`documents` 与库记录，并主动调用 `invalidate_router_cache()` 清空路由缓存 | 输入 `kb_id` 与字段字典；输出更新后的库对象或删除布尔状态 |
| [recommender.py](../../backend/app/rag/recommender.py#L236) | `_build_router_cache()` | 按数据库路径、库数、切块数与图谱规模签名缓存概念到库映射、动态词表、无监督语料 TF-IDF 稀疏向量与低频专词表 | 输入 `kbs` 与 `doc_titles_by_kb`；输出内存路由索引状态字典 |
| [recommender.py](../../backend/app/rag/recommender.py#L794) | `recommend_kbs()` | S7 零 Token 两阶段级联选库路由总入口；含信号源优先级门控、去噪消歧、三通道打分、惰性 CRCS 正文验证、共识融合与双阈值截断 | 输入 `query`、`session_id`、`limit` 与 `mode`；输出 `{query, source, context_label, recommendations}` |
| [verify.py](../../backend/app/rag/verify.py#L220) | `verify_answer()` | 将回答拆分为最多 `40` 条事实断言并调 `llm_for("verify")` 逐条比对来源，异常或空返回自动降级至 `heuristic_verify()` 计算 `supported_ratio` | 输入回答文本 `answer` 与来源列表 `sources`；输出 `{claims, supported_ratio}` |
| [verify.py](../../backend/app/rag/verify.py#L254) | `citation_check()` | 剥离代码块、行内代码、LaTeX 公式与 URL 后扫描全部 `[n]` 编号，统计越界、未使用、缺引用、无依据句与覆盖率 | 输入回答文本 `answer` 与来源总数 `n_sources`；输出结构化规则核查报告字典 |

#### 前端核心函数清单

| 所在文件 | 函数名 | 功能说明 | 输入与输出 |
|---|---|---|---|
| [chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js#L781) | `scheduleDraftKbRecommend()` | 监听对话草稿变化，经 `460ms` 防抖静默调用推荐接口，内置会话一致性与序号竞态拦截，高置信度时展示轻提示条与一键挂载 | 输入会话 `sid`、槽位 `slot` 与草稿文本 `draftText`；按需渲染 `#kb-rec-strip-{slot}` 并保存挂载 |
| [chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js#L455) | `openKbMountPopover()` | 打开对话工具栏参考库挂载浮窗，同时承载自动推荐区、纯搜索区（`180ms` 防抖、`session_id=null`）与会话级深度精读开关 `#kbDeepReadingToggle` | 输入触发锚点、会话 `sid` 与分栏槽位 `slot`；渲染浮窗并同步 `sessions.kb_ids` 与 `deep_reading` |
| [chat_view.js](../../frontend/js/chat_view.js#L3751) | 内联引用 `[data-cite]` 点击监听器 | 拦截正文 `[n]` 徽标点击，记录目标编号与消息 ID，强制展开右侧检查器并切换至 `sources` 标签 | 监听点击事件；更新 `_highlightCiteNum`、`inspectorTab` 并触发界面重绘 |
| [chat_inspector_panel.js](../../frontend/js/chat_inspector_panel.js#L317) | 参考来源高亮渲染分支 | 根据 `_highlightCiteNum` 匹配目标来源卡片，附加 `is-cite-highlighted` 强调边框与 `aria-current="true"`，并支持空态上传引导 | 读取 `allSrc` 与 `_highlightCiteNum`；输出右侧检查器来源面板 HTML |
| [studio_view.js](../../frontend/js/studio_view.js#L3391) 与 [studio_harness_panel.js](../../frontend/js/studio_harness_panel.js#L1943) | `#kwKbEmbedStatusBanner` 与 `renderKB()` | 并发拉取知识库列表、精选目录与嵌入状态，展示当前检索内核横幅、一键触发 `POST /api/kb/embed-backfill` 补算与混合检索测试 | 挂载至设置页参考资料库容器；驱动建库、上传、刷新、补算与搜索测试 |

---

### 2.4 关键源码的分步逻辑推演（读完即可照写实现）

本节按真实执行顺序拆步解析本模块最关键的 4 段后端核心代码与 2 段前端交互代码，每一步先讲清子问题、关键变量及全部 `if`、`elif`、`else` 与 `except` 分支语义，再紧跟仓库原样源码。

---

#### 后端源码推演 1：零伪向量保护与防饥饿后台安全向量补算

对应源码：[backend/app/rag/kb.py](../../backend/app/rag/kb.py#L690-L714) 中的 `_embed_for_kb()` 与 [backend/app/rag/kb.py](../../backend/app/rag/kb.py#L532-L636) 中的 `process_embed_backfill()`。

**输入与输出契约**：`_embed_for_kb()` 在文档入库时根据真实模型配置与知识库隐私属性决定是否调用嵌入接口，确保任何降级或异常下返回全 `None` 向量与清晰状态码；`process_embed_backfill()` 在后续具备真实嵌入模型时按 `limit` 批次安全补算缺失向量，同时彻底避免私有库切块排在队首饿死公开库。

**第 1 步：入库安全嵌入的四重分支拦截（`_embed_for_kb`）**。面对任意待嵌入切块列表 `texts`，函数先后处理四类现实情形：空文本直接返回 `([], "keyword_only")`；`llm_for("embed")` 指向默认 `mock` 占位模型时直接返回 `[None] * len(texts)` 与 `"keyword_only"`，彻底阻断伪向量写入；当该知识库标记 `allow_cloud=False` 而当前嵌入模型是云端服务（`_is_cloud(llm.model)`）时，立刻返回 `"deferred_no_cloud"` 保护机密不外发；真正进入分批 `llm.embed(batch)` 后，若返回长度与批大小不符或抛出任何网络与服务异常，记日志后整体回退 `[None] * len(texts)` 与 `"deferred_error"`，交由上层仅写全文索引并将切块记入待补算队列。

```python
async def _embed_for_kb(kb: dict, texts: list[str]) -> tuple[list[np.ndarray | None], str]:
    """按知识库隐私与真实模型配置计算嵌入；未配置真实嵌入模型或请求失败时严禁写入 mock_embed 伪向量。"""
    if not texts:
        return [], "keyword_only"
    llm = llm_for("embed")
    prov = str((llm.model or {}).get("provider") or "").strip().lower()
    if llm.id == "mock" or prov == "mock":
        return [None] * len(texts), "keyword_only"
    if not kb["allow_cloud"] and _is_cloud(llm.model):
        return [None] * len(texts), "deferred_no_cloud"
    vecs: list[np.ndarray] = []
    try:
        for i in range(0, len(texts), EMBED_BATCH):
            batch = texts[i:i + EMBED_BATCH]
            raw = await llm.embed(batch)
            if not raw or len(raw) != len(batch):
                log.warning("嵌入模型返回向量数量不符（期望 %d 实际 %d），转入关键词降级与待补算队列", len(batch), len(raw or []))
                return [None] * len(texts), "deferred_error"
            vecs.extend(np.asarray(v, dtype=np.float32) for v in raw)
    except Exception as e:  # noqa: BLE001
        log.warning("嵌入模型调用失败（%s），零伪向量写入并转入关键词检索与待补算队列", e)
        return [None] * len(texts), "deferred_error"
    if len(vecs) != len(texts):
        return [None] * len(texts), "deferred_error"
    return vecs, "route"
```

**第 2 步：补算入口的真实模型锁与 SQL 层防饥饿过滤（`process_embed_backfill`）**。补算器首先把 `limit` 钳位在 `1` 至 `256`，紧接着用 `if not has_real_embed_model(allow_cloud=True):` 守门：只要当前未显式配置真实嵌入模型（即便本地库里装了未选中的 Ollama 模型），立刻返回 `processed_chunks=0` 与 `"no_real_embed_model"`，杜绝后台私自唤醒本地模型。确定模型可用后，判断是否云端嵌入 `cloud_emb = _is_cloud(llm.model)`：若为云端模型，一方面单独统计 `skipped_no_cloud` 让界面诚实呈现被隔离保护的私密切块数，另一方面拼出 `cloud_cond = " AND k.allow_cloud = 1"` 直接下推至 SQL `WHERE` 子句。如果不把过滤下推到 SQL 而在 Python 侧先取前 `cap` 条再跳过，一旦用户先导入了 500 条私有库切块，公开库就永远排不到队首而被彻底饿死。

```python
async def process_embed_backfill(limit: int = 32) -> dict[str, Any]:
    """受控向量补算器：仅在已显式配置真实嵌入模型时补算待算切块与笔记，严格遵守 allow_cloud 与后台本地模型锁（防饥饿）。"""
    cap = max(1, min(int(limit or 32), 256))
    if not has_real_embed_model(allow_cloud=True):
        return {
            "ok": True,
            "processed_chunks": 0,
            "processed_notes": 0,
            "skipped_no_cloud": 0,
            "errors": 0,
            "reason": "no_real_embed_model",
            "status": embed_backfill_status(),
        }

    llm = llm_for("embed")
    cloud_emb = _is_cloud(llm.model)
    q = _load_backfill_queue()
    processed_chunks = 0
    processed_notes = 0
    errors = 0
    done_cids: set[str] = set()
    done_notes: set[str] = set()

    # 1) 补算知识库切块：云端模型时直接在 SQL 过滤 k.allow_cloud=1，彻底杜绝私密库饿死公开库；并优先消费队列 ID
    skipped_no_cloud = 0
    if cloud_emb:
        skipped_no_cloud = int(
            (
                db.q1(
                    "SELECT COUNT(*) n FROM chunks c JOIN knowledge_bases k ON k.id = c.kb_id "
                    "WHERE c.embedding IS NULL AND k.allow_cloud = 0"
                )
                or {}
            ).get("n")
            or 0
        )

    cloud_cond = " AND k.allow_cloud = 1" if cloud_emb else ""
    eligible_chunks: list[dict] = []
    seen_cids: set[str] = set()
```

**第 3 步：优先消费队列 ID 并补齐历史空洞，再分批写入并仅在整篇补齐后翻转文档元数据**。选片分两段：先按顺序消费 `q["chunks"]` 中登记的待算 ID，若凑不够 `cap` 条再全表扫描 `WHERE c.embedding IS NULL` 按文档顺序补齐，并用 `seen_cids` 去重。随后的嵌入循环每批处理 `EMBED_BATCH = 64` 条，单批成功即在 `with db.tx()` 事务中写入 `float32` BLOB，失败则累加 `errors` 并继续下一批。循环结束后，对涉及的文档逐一核查 `SELECT COUNT(*) n FROM chunks WHERE doc_id=? AND embedding IS NULL`，只有当整篇文档剩余空向量为 `0` 时，才把 `documents.meta` 的 `embed` 标记升级为 `"route"` 并写明实际向量维度 `dim`，保证文档状态与真实切块严格一致。

```python
    queued_ids = q["chunks"][:cap * 2]
    if queued_ids:
        q_rows = db.q(
            f"SELECT c.id, c.doc_id, c.kb_id, c.text, c.context, k.allow_cloud "
            f"FROM chunks c JOIN knowledge_bases k ON k.id = c.kb_id "
            f"WHERE c.embedding IS NULL AND c.id IN ({_placeholders(len(queued_ids))}){cloud_cond}",
            queued_ids,
        )
        by_cid = {r["id"]: r for r in q_rows}
        for cid in queued_ids:
            row = by_cid.get(cid)
            if row and cid not in seen_cids:
                eligible_chunks.append(row)
                seen_cids.add(cid)
                if len(eligible_chunks) >= cap:
                    break

    if len(eligible_chunks) < cap:
        need = cap - len(eligible_chunks)
        extra_rows = db.q(
            f"SELECT c.id, c.doc_id, c.kb_id, c.text, c.context, k.allow_cloud "
            f"FROM chunks c JOIN knowledge_bases k ON k.id = c.kb_id "
            f"WHERE c.embedding IS NULL{cloud_cond} ORDER BY c.doc_id, c.ord LIMIT ?",
            (need + len(seen_cids),),
        )
        for r in extra_rows:
            if r["id"] not in seen_cids:
                eligible_chunks.append(r)
                seen_cids.add(r["id"])
                if len(eligible_chunks) >= cap:
                    break

    touched_docs: dict[str, int] = {}
    for i in range(0, len(eligible_chunks), EMBED_BATCH):
        batch = eligible_chunks[i:i + EMBED_BATCH]
        texts = [f"{r['context']}\n{r['text']}" if r.get("context") else (r.get("text") or "") for r in batch]
        try:
            vecs = await llm.embed(texts)
            if not vecs or len(vecs) != len(batch):
                errors += len(batch)
                continue
            with db.tx() as c:
                for r, v in zip(batch, vecs):
                    arr = np.asarray(v, dtype=np.float32)
                    c.execute("UPDATE chunks SET embedding=? WHERE id=?", (to_blob(arr), r["id"]))
                    done_cids.add(r["id"])
                    processed_chunks += 1
                    touched_docs[r["doc_id"]] = int(len(arr))
        except Exception as e:  # noqa: BLE001
            log.warning("切块补算嵌入失败：%s", e)
            errors += len(batch)

    if touched_docs:
        with db.tx() as c:
            for did, dim in touched_docs.items():
                rem = c.execute("SELECT COUNT(*) n FROM chunks WHERE doc_id=? AND embedding IS NULL", (did,)).fetchone()
                if rem and int(rem["n"]) == 0:
                    drow = c.execute("SELECT meta FROM documents WHERE id=?", (did,)).fetchone()
                    if drow:
                        dm = config.loads(drow["meta"], {}) or {}
                        dm["embed"] = "route"
                        dm["dim"] = dim
                        c.execute("UPDATE documents SET meta=? WHERE id=?", (config.dumps(dm), did))
```

---

#### 后端源码推演 2：三路 RRF 混合检索与隐私感知重排汇总

对应源码：[backend/app/rag/kb.py](../../backend/app/rag/kb.py#L1113-L1163) 中的 `search()` 与 [backend/app/rag/kb.py](../../backend/app/rag/kb.py#L1091-L1110) 中的 `_rerank()` 统一打分汇总段。

**输入与输出契约**：接收检索词 `query`、可选知识库 ID 列表 `kb_ids`（`None` 表示全库、`[]` 表示跳过知识库仅搜笔记）、返回条数 `k`、是否融合笔记 `include_notes` 及是否启用重排 `rerank`；返回经过 `RRF(k=60)` 融合与可选三级隐私重排的标准化证据列表。

**第 1 步：入口防呆校验与有效知识库池展开**。函数对所有外部输入做严格领域校验：空白或非字符串查询抛出 `ERR_KB_QUERY_EMPTY` 并截断至 `2000` 字符防止恶意超长输入；`k` 必须为正整数并钳位至 `MAX_K`（`50`）；`kb_ids` 若非空则校验元素全为字符串，并利用 `dict.fromkeys()` 保序去重同时自动忽略已删除或未知 ID。召回池大小取 `max(k * 4, RERANK_TOP, 30)`，确保后续 RRF 交集与 Top 20 重排拥有充足候选。

```python
async def search(query: str, kb_ids: list[str] | None = None, k: int = 8, *, include_notes: bool = False,
                 rerank: bool = False) -> list[dict]:
    """混合检索。

    返回 `[{id, kb_id, kb_name, doc_id, title, text, page, score, source_type: "kb"|"note", path?, ...}]`，
    score 为 RRF 分（重排时为重排分/10，同时附 rrf_score / rerank_score）。
    `kb_ids=None` 表示全部知识库，`[]` 表示不检索知识库（可仅检索笔记）；未知 id 被忽略。
    """
    if not isinstance(query, str) or not query.strip():
        raise DomainValueError("ERR_KB_QUERY_EMPTY")
    query = query.strip()[:2000]
    try:
        k = int(k)
    except (TypeError, ValueError) as e:
        raise DomainValueError("ERR_KB_K_NOT_INT") from e
    if k < 1:
        raise DomainValueError("ERR_KB_K_MIN", params={"min": 1})
    k = min(k, MAX_K)
    if kb_ids is not None and (not isinstance(kb_ids, (list, tuple)) or
                               not all(isinstance(i, str) for i in kb_ids)):
        raise DomainValueError("ERR_KB_IDS_NOT_STR_LIST")

    kbs = {kb["id"]: kb for kb in list_kbs()}
    ids = list(kbs) if kb_ids is None else [i for i in dict.fromkeys(kb_ids) if i in kbs]
    pool = max(k * 4, RERANK_TOP, 30)
```

**第 2 步：三路并行召回、RRF 倒数排名融合与按需加载正文**。只要 `ids` 非空，同时将 `_bm25()` 与 `_vector()`（未配真模型时透明返回空列表）加入 `rankings`；若开启 `include_notes`，再追加公开笔记召回列表。这里特意只把非空列表传给 `rrf([r for r in rankings if r], k=RRF_K)`，保证单路无结果时不会稀释其他路径。融合之后，若开启 `rerank` 则保留 `max(k, RERANK_TOP)` 条送入重排，否则直接截断至 `k` 条；紧接着仅对非笔记 ID 执行一次批量 `_load_chunks()` 回表查询，避免对所有候选做无谓的大正文 IO。

```python
    rankings: list[list[str]] = []
    notes: dict[str, dict] = {}
    if ids:
        rankings.append(_bm25(query, ids, pool))
        rankings.append(await _vector(query, ids, pool))
    if include_notes:
        hits = await _note_hits(query, max(k, 10))
        notes = {h["id"]: h for h in hits}
        rankings.append(list(notes))
    fused = rrf([r for r in rankings if r], k=RRF_K)
    limit = max(k, RERANK_TOP) if rerank else k
    fused = fused[:limit]
    chunks = _load_chunks([i for i, _ in fused if i not in notes])

    results: list[dict] = []
    for cid, score in fused:
        item = notes.get(cid) or chunks.get(cid)
        if not item:
            continue
        item = dict(item)
        item["score"] = item["rrf_score"] = round(score, 6)
        results.append(item)
    if rerank and results:
        results = await _rerank(query, results[:RERANK_TOP], kbs) + results[RERANK_TOP:]
    return results[:k]
```

**第 3 步：隐私感知重排的统一分值合并与稳定排序（`_rerank` 汇总段）**。当混合检索同时包含公开库切块与 `allow_cloud=False` 私有库切块时，上游的独立 Cross-Encoder API 或云端 LLM 打分仅会收到公开切块，因此 `scores` 字典里私有切块对应的下标必然为 `None`。本段代码统一遍历所有候选：有外部重排分的标记 `rerank_backend = "rerank_api"` 或 `"llm"`；缺失外部得分（包括被隐私墙拦截、纯断网或上游超时）的条目一律自动由 `local_rerank_score()` 按正文覆盖度、术语命中、标题元数据覆盖与短语加分合成 `[0, 10]` 分值并标注 `"local"`；最终把 `rerank_score` 归一化至 `[0, 1]` 写入 `score`，并以 `(-rerank_score, -rrf_score, orig_idx)` 三级键稳定排序，使公开与私有结果能够同榜公平竞争而不泄露一个私密字符。

```python
    # backend/app/rag/kb.py:1091-1110
    # 3) 汇总打分（缺失或禁止上云片段由多信号本地重排补齐）
    ranked = []
    for i, c in enumerate(cands):
        c = dict(c)
        s = scores.get(i)
        if s is not None:
            c["rerank_score"] = s
            c["rerank_backend"] = "rerank_api" if used_reranker_api else "llm"
        else:
            c["rerank_score"] = local_rerank_score(
                query,
                c.get("text") or "",
                title=c.get("title") or "",
                context=c.get("context") or "",
            )
            c["rerank_backend"] = "local"
        c["score"] = round(c["rerank_score"] / 10.0, 4)
        ranked.append((i, c))
    ranked.sort(key=lambda x: (-x[1]["rerank_score"], -float(x[1].get("rrf_score") or 0.0), x[0]))
    return [c for _, c in ranked]
```

---

#### 后端源码推演 3：S7 零 Token 两阶段级联自动选库路由

对应源码：[backend/app/rag/recommender.py](../../backend/app/rag/recommender.py#L794-L878)（信号源门控与继承）与 [backend/app/rag/recommender.py](../../backend/app/rag/recommender.py#L1040-L1113)（惰性 Stage 2 CRCS 与共识融合截断）。

**输入与输出契约**：接收草稿或搜索词 `query`、可选 `session_id`、条数上限 `limit` 与模式 `mode`（`"recommend"` 或 `"search"`）；全程零大模型调用，返回包含 `source`（`empty`、`none`、`query`、`session`、`profile`）、`context_label` 与按共识分降序排列的 `recommendations` 字典。

**第 1 步：空库快退、长文本头尾保真截断、否定从句清洗与签名索引命中**。当数据库尚无任何知识库时直接返回 `source="empty"`。为了应对用户粘贴上千字报错日志或题目却把真正提问写在最后一行的问题，超过 `1600` 字符时保留头 `1000` 字加尾 `600` 字；在自动推荐模式下用 `_NEGATION_CLAUSE_RE` 剥离类似 `不是机器学习，我想学操作系统` 中的否定对象，而搜索模式则原样保留搜索词。随后调用 `_build_router_cache()` 按数据库路径、库数、切块数与图谱规模签名获取内存缓存索引，热查询可直接跳过全库扫表。

```python
def recommend_kbs(query: str = "", session_id: str | None = None, limit: int = 4, mode: str = "recommend") -> dict:
    """零 Token 级联多知识库路由引擎（信息量门控 + 丰富会话上下文 + BM25F + C++17 知识网 PPR + 语料 IDF + 惰性 CRCS FTS5）。

    - mode="search"：严格按用户搜索词检索，绝不混入当前会话旧消息。
    - mode="recommend"：
      1) 若输入框草稿含明确学科术语/代码特征 → 按草稿路由（支持中途切题，防串台）；
      2) 若草稿为空或仅含续聊口语（如「我们继续」「下一步」「举个例子」）→ 自动继承当前会话的
         topic / title / Logic DAG 活跃命题 / last_report.seeds / summary / 去噪历史消息；
      3) 若草稿与会话均为空白 → 按学习者画像兜底；
      4) 若仅含闲聊无学科信号 → 诚实返回 source="none" 与空列表，绝不硬凑无关库。
    """
    kbs = list_kbs()
    if not kbs:
        return {"query": query or "", "source": "empty", "context_label": "", "recommendations": []}
    limit = max(1, min(int(limit or 4), 12))
    is_search = str(mode or "recommend").lower() == "search"

    raw_q = (query or "").strip()
    # 超长粘贴保留头尾，避免关键词埋在末尾被截断
    q_clean = (raw_q[:1000] + "\n" + raw_q[-600:]) if len(raw_q) > 1600 else raw_q
    q_eff = _NEGATION_CLAUSE_RE.sub(" ", q_clean).strip() if not is_search else q_clean

    # 预加载文档标题 & 缓存多库路由索引（概念映射 + 词表 + 无监督语料 IDF）
    doc_titles_by_kb: dict[str, list[str]] = {}
    for dr in db.q("SELECT kb_id, title FROM documents"):
        doc_titles_by_kb.setdefault(dr["kb_id"], []).append(str(dr.get("title") or ""))
    state = _build_router_cache(kbs, doc_titles_by_kb)
    vocab = state["vocab"]
    rare_terms = state["rare_corpus_terms"]
    kb_by_id = {k["id"]: k for k in kbs}
```

**第 2 步：搜索与推荐彻底分流，并按四级优先级锁定信号来源**。若 `is_search` 为真，直接锁定 `source_kind = "query"` 且绝不读取 `session_id`，确保在弹窗搜索 `数据库` 时不会混进当前 Python 会话历史。在自动推荐模式下，严格按四级分支判断：第一优先级 `if q_terms:`（草稿抽取到领域词或代码特征），即刻切为 `"query"` 支持中途切题，同时把会话主题并入 `disambig_ctx` 辅助消歧；第二优先级 `elif sess["has_content"]:`（草稿为空或仅含 `我们继续` 等续聊口语），自动继承当前会话的 `topic`、`title`、种子概念与去噪后的最近用户消息（物理排除助手回复）；第三优先级 `elif not q_clean:`（空会话刚点开弹窗），读取学习者专业目标画像作为 `"profile"` 兜底；第四优先级 `else:`（输入了无学科信号的纯闲聊或乱码），直接诚实返回 `source="none"` 与空列表。

```python
    # ---------- 信号来源门控与上下文继承
    sess: dict[str, Any] | None = None
    if is_search:
        source_kind = "query"
        effective = q_clean
        primary_text = q_clean
        title_boost_text = q_clean
        disambig_ctx = q_clean
        terms = _extract_domain_terms(q_clean, vocab, rare_corpus_terms=rare_terms, allow_short_raw=True, allow_oov_tech=True)
        primary_terms = set(terms)
        context_label = q_clean[:20]
    else:
        q_terms = _extract_domain_terms(q_eff, vocab, rare_corpus_terms=rare_terms, allow_short_raw=False, allow_oov_tech=True) if q_eff else []
        sess = _extract_session_topic(session_id or "")
        if q_terms:
            source_kind = "query"
            effective = q_eff
            primary_text = q_eff
            title_boost_text = q_eff
            sess_hint = f"{sess['title']} {sess['topic']} {sess['summary']}" if sess["has_content"] else ""
            disambig_ctx = f"{q_eff} {sess_hint}".strip()
            terms = q_terms
            primary_terms = set(q_terms)
            context_label = q_clean[:20]
        elif sess["has_content"]:
            source_kind = "session"
            primary_text = " ".join(p for p in (sess["topic"], sess["title"], " ".join(sess["seeds"]), " ".join(sess["user_msgs"])) if p).strip()
            secondary_text = " ".join(p for p in (" ".join(sess["propositions"]), sess["summary"]) if p).strip()
            effective = f"{primary_text} {secondary_text}".strip()
            if not primary_text:
                primary_text = effective
            title_boost_text = f"{sess['topic']} {sess['title']} {' '.join(sess['seeds'])}".strip()
            disambig_ctx = effective
            p_terms = _extract_domain_terms(primary_text, vocab, rare_corpus_terms=rare_terms, allow_short_raw=False, allow_oov_tech=True)
            terms = _extract_domain_terms(effective, vocab, rare_corpus_terms=rare_terms, allow_short_raw=False, allow_oov_tech=True)
            primary_terms = set(p_terms)
            lbl = sess["topic"] or sess["title"] or (sess["seeds"][0] if sess["seeds"] else "")
            context_label = lbl[:20]
        elif not q_clean:
            source_kind = "profile"
            prof_txt = _load_profile_hint_text()
            effective = prof_txt
            primary_text = prof_txt
            title_boost_text = prof_txt
            disambig_ctx = prof_txt
            terms = _extract_domain_terms(prof_txt, vocab, rare_corpus_terms=rare_terms, allow_short_raw=False, allow_oov_tech=False)
            primary_terms = set(terms)
            context_label = ""
        else:
            return {"query": q_clean, "source": "none", "context_label": "", "recommendations": []}

    has_session_seeds = bool(source_kind == "session" and sess and sess.get("seeds"))
    if not effective or (not terms and not has_session_seeds):
        return {"query": q_clean, "source": "none", "context_label": "", "recommendations": []}
```

**第 3 步：惰性 Stage 2 CRCS 正文触发与多通道接地共识融合**。完成 Stage 1 的 BM25F、C++17 PPR 与语料 IDF 三通道打分后，系统通过 `need_fts` 决定是否触发较重的正文全文扫描：只有搜索模式弱命中（`max_bm < 12.0`）、BM25F 过低（`< 6.0`）或缺乏 PPR 佐证（`max_bm < 9.5 and max_ppr <= 0.0`）时，才调用 `_crcs_fts_router_scores(top_k_chunks=32)` 查正文（从而保障常见查询亚 `10ms` 返回，同时让深藏正文的专业词如 `瓦尔登翻转` 与 `华法林` 精准召回）。随后在多路融合循环中设置了一道关键接地证据门控：推荐模式下若四路分值均未过接地门槛（`b_v <= 0 and p_v < 2.2 and f_v < 2.0 and t_v < 2.8`），直接跳过，杜绝微弱统计噪音产生误报；通过门控的库按激活通道数乘以共识加成 `1 + 0.14 * (channels_active - 1)`，对受消歧抑制的库（如问控制 PID 时的抽象代数库）乘以 `0.12` 强衰减。

```python
    # backend/app/rag/recommender.py:1040-1079
    # ---------- 通道 4（惰性 Stage 2）：仅在 search 弱命中或 Stage 1 缺乏高置信命中时触发 CRCS FTS5
    need_fts = (is_search and max_bm < 12.0) or (max_bm < 6.0) or (max_bm < 9.5 and max_ppr <= 0.0)
    ft_scores, ft_reasons = (
        _crcs_fts_router_scores(terms, source_kind, kbs, kb_by_id, suppress_kbs, suppressed_triggers, top_k_chunks=32)
        if need_fts
        else ({}, {})
    )
    max_ft = max(ft_scores.values()) if ft_scores else 0.0

    # ---------- 多路共识融合 + 接地证据门控
    scores: dict[str, float] = {}
    reasons: dict[str, str] = {}
    fts_scale = 8.5 if (max_bm < 2.0 and max_ppr <= 0.0) else 5.8

    for k in kbs:
        kid = k["id"]
        b_v = bm_scores.get(kid, 0.0)
        p_v = (ppr_scores.get(kid, 0.0) / max_ppr * 8.2) if max_ppr > 0 else 0.0
        f_v = (ft_scores.get(kid, 0.0) / max_ft * fts_scale) if max_ft > 0 else 0.0
        tv = tf_scores.get(kid, 0.0)
        z_tf = (tv - mean_tf) / std_tf
        t_v = min(5.2, tv * 14.0 + max(0.0, z_tf - 0.85) * 1.3) if (tv >= 0.08 and (z_tf >= 0.75 or n_kbs <= 4)) else 0.0

        # 必须至少具备一项接地证据（BM25F / 知识网 PPR / CRCS 正文 / 强语料主题），杜绝弱统计噪音
        if b_v <= 0 and p_v < 2.2 and f_v < 2.0 and t_v < 2.8 and not is_search:
            continue

        channels_active = sum(1 for x in (b_v >= 2.5, p_v >= 2.0, f_v >= 2.0, t_v >= 1.8) if x)
        consensus = 1.0 + 0.14 * max(0, channels_active - 1)
        sc = (b_v + p_v + f_v + t_v) * consensus
        if kid in suppress_kbs:
            sc *= 0.12

        if sc > 0:
            scores[kid] = sc
            if ppr_reasons.get(kid) and source_kind == "session" and b_v > 0:
                reasons[kid] = ppr_reasons[kid]
            else:
                reasons[kid] = bm_reasons.get(kid) or ppr_reasons.get(kid) or ft_reasons.get(kid) or "语料主题高相关"
```

**第 4 步：双阈值截断与结构化推荐载荷组装**。按总分降序（同分时文档数少的专库优先避免大库霸榜）排好序后，同时施加绝对阈值 `min_abs`（推荐 `3.4`、搜索 `1.2`）和相对首位阈值 `min_rel`（推荐 `0.28 * top1`、搜索 `0.18 * top1`）。这样当第 1 名得分遥遥领先时，尾部勉强蹭词的无关库会被自动裁掉，只向前端返回真正值得展示的精炼候选列表。

```python
    # backend/app/rag/recommender.py:1080-1113
    pos_sorted = sorted(
        [(kid, sc) for kid, sc in scores.items() if sc > 0],
        key=lambda x: (-x[1], int(kb_by_id[x[0]].get("doc_count") or 0)),
    )
    if not pos_sorted:
        return {"query": q_clean, "source": "none", "context_label": "", "recommendations": []}

    top1_score = pos_sorted[0][1]
    min_abs = 1.2 if is_search else 3.4
    min_rel = top1_score * (0.18 if is_search else 0.28)
    filtered = [(kid, sc) for kid, sc in pos_sorted if sc >= min_abs and sc >= min_rel][:limit]

    if not filtered:
        return {"query": q_clean, "source": "none", "context_label": "", "recommendations": []}

    recs = []
    for kid, sc in filtered:
        k = kb_by_id[kid]
        recs.append({
            "id": kid,
            "name": k["name"],
            "description": k.get("description") or "",
            "doc_count": k["doc_count"],
            "chunk_count": k["chunk_count"],
            "score": round(sc, 2),
            "reason": reasons.get(kid) or f"收录 {k['doc_count']} 篇资料",
            "matched_terms": matched_map.get(kid, []),
        })
    return {
        "query": q_clean,
        "source": source_kind,
        "context_label": context_label,
        "recommendations": recs,
    }
```

---

#### 后端源码推演 4：事后断言核查降级与规则引用校验

对应源码：[backend/app/rag/verify.py](../../backend/app/rag/verify.py#L220-L284) 中的 `verify_answer()` 与 `citation_check()`。

**输入与输出契约**：`verify_answer()` 接收回复正文与来源列表，输出逐条断言核查结果与支撑率 `supported_ratio`；`citation_check()` 接收回复正文与来源总数，输出零大模型延迟的越界编号、未使用编号、缺引用标志及句子引用覆盖率。

**第 1 步：空断言与无来源边界判定，随后走大模型核查并内置本地启发式兜底（`verify_answer`）**。函数先用 `split_claims(answer)` 过滤提问句与引导语抽出事实断言：若没有事实断言，直接返回 `supported_ratio = 1.0`；若存在事实断言但全部来源为空白，则明确将每条断言标为无依据（`supported=False`），绝不蒙混过关。有来源时，每条来源截断至 `SOURCE_TOKENS = 500` tok 送入 `llm_for("verify")`，再用 `_normalize_claims()` 把模型输出的 1 基编号安全转为 0 基并剔除越界编号。一旦模型调用失败、超时或返回非法 JSON 导致 `claims` 为空，立即落入 `if not claims: claims = heuristic_verify(local_claims, texts)`，以本地字符重合度（阈值 `0.5`）完成确定性核查。

```python
async def verify_answer(answer: str, sources: list[dict]) -> dict:
    """拆分断言并逐条核对来源。

    返回 `{claims: [{text, supported: bool, source_index: int|None, note}], supported_ratio: float}`；
    source_index 为 sources 的 0 基下标；没有断言时 supported_ratio=1.0。
    """
    if not isinstance(answer, str):
        raise DomainValueError("ERR_RAG_VERIFY_ANSWER_NOT_STRING")
    if sources is None:
        sources = []
    if not isinstance(sources, (list, tuple)):
        raise DomainValueError("ERR_RAG_VERIFY_SOURCES_NOT_LIST")
    texts = [_source_text(s) for s in sources]
    local_claims = split_claims(answer)
    if not local_claims:
        return {"claims": [], "supported_ratio": 1.0}
    if not any(t.strip() for t in texts):
        claims = [{"text": c, "supported": False, "source_index": None, "note": "没有可核对的来源"}
                  for c in local_claims]
        return {"claims": claims, "supported_ratio": _ratio(claims)}

    src_block = "\n".join(f"[{i + 1}] " + truncate_tokens(t.strip(), SOURCE_TOKENS) for i, t in enumerate(texts))
    claims: list[dict] = []
    try:
        data = await llm_for("verify").json(VERIFY_PROMPT.format(sources=src_block, answer=answer.strip()),
                                            purpose="verify", default={})
        claims = _normalize_claims(data, len(texts))
    except Exception as e:  # noqa: BLE001
        log.warning("核查模型调用失败，使用本地启发式：%s", e)
    if not claims:
        claims = heuristic_verify(local_claims, texts)
    return {"claims": claims, "supported_ratio": _ratio(claims)}
```

**第 2 步：剥离非正文干扰项后精准盘点越界与漏引（`citation_check`）**。数学与编程回答里常出现区间 `$[0, 1]$`、数组下标 `` `a[5]` `` 与年份范围 `[2024-2026]`，直接对原文跑正则会产生大量误报。因此，函数先调用 `_strip_non_prose(answer)` 剔除代码块、行内代码、LaTeX 公式与链接 URL，再解析全部有效 `[n]` 引用，将其划分为合法集 `valid`、越界集 `out_of_range` 与未用来源集 `unused`。紧接着逐句切分事实断言计算引用覆盖率 `coverage`，并定义 `missing = n > 0 and not valid`（有参考来源却一个有效引用都没标），最终当且仅当零越界且不缺引用时 `ok` 为真。

```python
def citation_check(answer: str, n_sources: int) -> dict:
    """规则检查 `[n]` 引用（1 基）：

    返回 `{ok, citations, cited, out_of_range, unused, missing, uncited_sentences, coverage, n_sources}`：
    - out_of_range：越界编号（<1 或 >n_sources）
    - unused：未被引用的来源编号
    - missing：有来源但回答中没有任何有效引用
    - uncited_sentences：没有引用的事实性句子；coverage：带引用的句子比例
    代码块、行内代码、LaTeX 公式中的方括号不计为引用。
    """
    if not isinstance(answer, str):
        raise DomainValueError("ERR_RAG_VERIFY_ANSWER_NOT_STRING")
    try:
        n = int(n_sources)
    except (TypeError, ValueError) as e:
        raise DomainValueError("ERR_RAG_VERIFY_NSOURCES_NOT_INT") from e
    if n < 0:
        raise DomainValueError("ERR_RAG_VERIFY_NSOURCES_NEGATIVE")
    prose = _strip_non_prose(answer)
    allc = find_citations(prose)
    cited = sorted(set(allc))
    out_of_range = [c for c in cited if c < 1 or c > n]
    valid = [c for c in cited if 1 <= c <= n]
    unused = [i for i in range(1, n + 1) if i not in set(valid)]
    sentences = split_claims(prose)
    uncited = [s for s in sentences if not CITE_RE.search(s)]
    coverage = round((len(sentences) - len(uncited)) / len(sentences), 4) if sentences else 1.0
    missing = n > 0 and not valid
    return {"ok": not out_of_range and not missing, "citations": len(allc), "cited": cited,
            "out_of_range": out_of_range, "unused": unused, "missing": missing,
            "uncited_sentences": uncited[:20], "coverage": coverage, "n_sources": n}
```

---

#### 前端源码推演 5：输入框防抖自动推荐、切会话竞态拦截与一键挂载

对应源码：[frontend/js/chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js#L781-L869) 中的 `scheduleDraftKbRecommend()`。

**输入与输出契约**：接收会话 ID `sid`、分栏槽位 `slot` 与当前输入框草稿 `draftText`；在静默不打扰的前提下，经 `460ms` 防抖调用后端零 Token 路由，并通过三重竞态拦截防止切会话后旧推荐串台，仅在满足高置信门槛时展示最多 2 颗一键挂载按钮。

**第 1 步：输入前置早退过滤与递增请求序号防抖**。每次键入先清除该槽位的旧定时器 `clearTimeout(this._kbRecTimers[slot])`。随后用两组 `if` 拦截无需请求的低价值情形：清空输入框（`if (!txt)`）时重置本槽位关闭标记并隐藏推荐条；已被用户点叉关闭、字数不足 `4` 字、以斜杠 `/` 开头（快捷命令）或当前尚无任何知识库时直接返回（且在字数不足或斜杠命令下同步收起旧条）。通过过滤后递增本槽位序号 `mySeq`，启动 `460ms` 定时器。

```js
 scheduleDraftKbRecommend(sid, slot, draftText) {
  this._kbRecTimers = this._kbRecTimers || {};
  this._kbRecSeq = this._kbRecSeq || {};
  this._kbRecDismissed = this._kbRecDismissed || {};
  clearTimeout(this._kbRecTimers[slot]);

  const strip = this.root?.querySelector(`#kb-rec-strip-${slot}`);
  if (!strip) return;
  const txt = String(draftText || '').trim();
  if (!txt) {
   this._kbRecDismissed[slot] = false;
   strip.classList.add('hidden');
   strip.innerHTML = '';
   return;
  }
  if (this._kbRecDismissed[slot] || txt.length < 4 || txt.startsWith('/') || !(this.meta?.kbs || []).length) {
   if (txt.length < 4 || txt.startsWith('/')) {
    strip.classList.add('hidden');
    strip.innerHTML = '';
   }
   return;
  }

  const mySeq = (this._kbRecSeq[slot] = (this._kbRecSeq[slot] || 0) + 1);
  this._kbRecTimers[slot] = setTimeout(async () => {
```

**第 2 步：回调三重竞态守门与高置信克制筛选**。异步请求 `/api/kb/recommend` 返回后，用户在等待期间可能已经切换了会话、继续打字触发了新请求、点叉关闭了推荐条或者清空了输入框。为此回调内连设三道检查：`liveSlotSid !== curSid` 拦截切会话串台（兼容主栏 `activeSid` 与双栏 `splitSid`）、`mySeq !== this._kbRecSeq[slot]` 丢弃过期慢响应、`liveInput.value.trim().length < 4` 防止刚清空又冒出推荐条。随后只保留同时满足 `res.source === 'query'`、得分不低于 `6.5` 且尚未挂载的候选，并上限截取 `2` 颗按钮，无满足条件项则静默收起。

```js
   const s = this.getSession(sid);
   if (!s) return;
   const curSid = s.id || sid;
   const res = await this.fetchKbRecommendations(txt, curSid, 3, 'recommend');
   const liveSlotSid = slot === 1 ? this.splitSid : this.activeSid;
   if (liveSlotSid !== curSid || mySeq !== this._kbRecSeq[slot] || this._kbRecDismissed[slot]) return;
   const pane = this.root?.querySelector(`.chat-pane[data-slot="${slot}"]`) || this.root;
   const liveInput = pane?.querySelector(`#input-${slot}`);
   if (!liveInput || String(liveInput.value || '').trim().length < 4) return;

   const mounted = new Set(s.kb_ids || []);
   const picks = (res.recommendations || [])
    .filter((r) => res.source === 'query' && Number(r.score || 0) >= 6.5 && !mounted.has(r.id))
    .slice(0, 2);

   if (!picks.length) {
    strip.classList.add('hidden');
    strip.innerHTML = '';
    return;
   }
```

**第 3 步：渲染轻提示条并以事件委托处理关闭、展开全部与一键挂载**。组装好推荐按钮与关闭叉号后，通过单次 `strip.onclick` 事件委托处理三类动作：点击 `[data-rec-dismiss]` 记入本槽位屏蔽标记并隐藏；点击 `[data-rec-open-all]` 在原参考库按钮位置弹出完整挂载浮窗；点击 `[data-rec-mount-kb]` 将目标库 ID 去重追加进 `s.kb_ids`，调用 `saveSessionKbIds()` 持久化到会话、移除已点按钮并弹出轻提示，当条内所有按钮均被挂载完毕后自动收起提示条。

```js
   strip.innerHTML = `
    <span class="kb-rec-strip-lbl">${ICONS.kb}<span>自动推荐参考库：</span></span>
    ${picks
     .map(
      (r) =>
       `<button type="button" class="kb-rec-add-btn" data-rec-mount-kb="${esc(r.id)}" title="${esc(r.reason || r.name)}"><span>+ ${esc(r.name)}</span></button>`
     )
     .join('')}
    <button type="button" class="kb-rec-more-btn" data-rec-open-all="1">搜索全部</button>
    <button type="button" class="kb-rec-dismiss" data-rec-dismiss="1" title="暂不推荐" aria-label="关闭推荐">×</button>
   `;
   strip.classList.remove('hidden');

   strip.onclick = async (ev) => {
    const dis = ev.target.closest('[data-rec-dismiss]');
    if (dis) {
     this._kbRecDismissed[slot] = true;
     strip.classList.add('hidden');
     strip.innerHTML = '';
     return;
    }
    const more = ev.target.closest('[data-rec-open-all]');
    if (more) {
     const anchor = pane?.querySelector(`#btnKbPick-${slot}`) || more;
     this.openKbMountPopover(anchor, curSid, slot);
     return;
    }
    const addBtn = ev.target.closest('[data-rec-mount-kb]');
    if (addBtn) {
     const kid = addBtn.dataset.recMountKb;
     const target = picks.find((x) => x.id === kid);
     const nextIds = Array.from(new Set([...(s.kb_ids || []), kid]));
     await this.saveSessionKbIds(curSid, slot, nextIds);
     toast(`已挂载「${target?.name || '参考库'}」`, '✓', 2200);
     addBtn.remove();
     if (!strip.querySelector('[data-rec-mount-kb]')) {
      strip.classList.add('hidden');
      strip.innerHTML = '';
     }
    }
   };
  }, 460);
 }
```

---

#### 前端源码推演 6：内联 `[n]` 引用点击定位与右侧参考来源卡片高亮

对应源码：[frontend/js/chat_view.js](../../frontend/js/chat_view.js#L3751-L3766) 与 [frontend/js/chat_inspector_panel.js](../../frontend/js/chat_inspector_panel.js#L317-L348)。这两段代码无缝接力，将回答正文里的引用徽标与右侧检查器的来源摘录打通。

**第 1 步：捕获 `[data-cite]` 点击、同步双栏焦点并强制展开检查器切换来源页**。用户点击正文中的 `[1]` 徽标时，先阻止冒泡以免触发消息行其他点击逻辑；紧接着把 `this.focusedSlot` 切换到点击所在的会话槽位（解决桌面双栏模式下右侧面板停留在另一栏的问题），把解析出的引用编号写入 `this._highlightCiteNum` 并记住所属消息 ID，最后同时解除桌面与手机双端检查器折叠锁，将 `this.inspectorTab` 切为 `'sources'` 并重绘。

```js
  // frontend/js/chat_view.js:3751-3766
  container.querySelectorAll('[data-cite]').forEach((citeEl) => {
   citeEl.onclick = (e) => {
    e.preventDefault();
    e.stopPropagation();
    const rowEl = citeEl.closest('[data-mid]');
    this.focusedSlot = this.slotOf(sid);
    this._highlightCiteNum = Number(citeEl.dataset.cite || 0) || null;
    this._highlightCiteMid = rowEl?.dataset?.mid || null;
    this.inspectorOpen = true;
    this.inspectorDesktopCollapsed = false;
    this.inspectorMobileCollapsed = false;
    this._inspUserExpanded = true;
    this.inspectorTab = 'sources';
    this.render();
   };
  });
```

**第 2 步：右侧检查器按编号精确匹配高亮并兼顾零来源引导空态**。重绘进入 `sources` 分支后，读取 `hiNum = this._highlightCiteNum` 在顶部提示当前已定位编号，并提供一键返回逻辑链按钮。遍历本轮所有来源 `allSrc` 时，以 `srcNum === Number(hiNum)` 判定目标卡片，为其叠加 `.is-cite-highlighted` 类、`aria-current="true"` 无障碍属性及强调色边框与底色；若当前会话尚未挂载任何资料导致 `allSrc` 为空，则渲染清晰空态说明卡并给出上传教材与打开笔记两个直达按钮。

```js
  // frontend/js/chat_inspector_panel.js:317-348
  } else if (this.inspectorTab === 'sources') {
   const hiNum = this._highlightCiteNum;
   body = `
    <div data-insp-sources-panel="1">
     <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px">
      <span class="tiny">点击引用来源可查看摘录${hiNum ? ` · 已定位到 [${hiNum}]` : ''}</span>
      <button type="button" class="btn sm ghost" data-insp-tab="logic">返回逻辑链</button>
     </div>
     ${
      allSrc.length
       ? allSrc
         .map((src, idx) => {
          const srcNum = Number(src.n || idx + 1);
          const isHi = Boolean(hiNum && srcNum === Number(hiNum));
          return `<div class="card ${isHi ? 'is-cite-highlighted' : ''}" data-source-num="${srcNum}" ${isHi ? 'aria-current="true"' : ''} style="padding:10px 12px;margin-bottom:8px;${isHi ? 'border-color:var(--accent);background:var(--accent-soft)' : ''}">
           <div style="font-weight:500"><span class="mono" style="color:var(--accent)">[${srcNum}]</span> ${esc(src.title || '参考来源')}</div>
           <div class="tiny" style="margin-top:4px;line-height:1.6">${esc(src.text || '')}</div>
          </div>`;
         })
         .join('')
       : `<div class="card" style="padding:16px">
          <div style="font-weight:600;margin-bottom:6px">当前对话未引用外部资料</div>
          <div class="tiny" style="line-height:1.7;margin-bottom:12px">
           你可以把课程讲义、教材章节或个人笔记加入知识库，然后在输入框上方点击<b>知识库</b>绑定到当前会话，回答就会附带可溯源的出处编号。
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
           <button type="button" class="btn sm primary" id="btnInspGoKB">上传教材或讲义</button>
           <button type="button" class="btn sm" id="btnInspGoNotes">打开笔记</button>
          </div>
         </div>`
     }
    </div>`;
```

---

## 3. 功能规格与运行流程

### 3.1 知识库全生命周期管理、官方精选库与手动刷新 `[部分落地]`

本模块为用户提供统一的参考资料库建库、官方学科起步包安装、个人笔记一键转库、手动刷新同步与级联删除能力。入口分布在设置页参考资料库面板（[studio_harness_panel.js:1943](../../frontend/js/studio_harness_panel.js#L1943) `renderKB`）、对话工具栏参考库浮窗顶部刷新图标，以及资料商城安装后的直达定位入口（携带 `targetId` 平滑滚至对应卡片并原地展开前 `8` 篇文档清单）。进入管理页时，前端并发请求 `GET /api/kb`、`GET /api/kb/catalog`（手机离线态自动跳过目录请求）与 `GET /api/kb/embed-status`，在顶部渲染检索内核状态横幅 `#kwKbEmbedStatusBanner`（[studio_view.js:3391-3443](../../frontend/js/studio_view.js#L3391-L3443)），直观告知当前运行于纯净本地 FTS5 与 BM25 模式还是真实向量混合模式，并在已配真实模型且存在待补算项时提供一键补算按钮。

在数据写入侧，新建与编辑接口支持 `name`（1 至 100 字）、`description`、`allow_cloud`、`contextual` 与 `chunk_size`（100 至 4000 tok），`kb.update_kb()` 与 `kb.delete_kb()` 在事务提交后均会主动调用 `invalidate_router_cache()` 清空路由缓存。安装官方精选库走 `POST /api/kb/catalog/install`（覆盖 `kb_embedded`、`kb_ds_algo`、`kb_math` 与 `kb_code_sql` 共 4 套 12 篇讲义，`chunk_size=620`），按库名复用或新建并严格保持与个人知识网解耦（绝不向 `concepts` 强灌未学教材目录节点）。从笔记建库（`POST /api/kb/from-notes`）与手动刷新（`POST /api/kb/refresh`）统一经 `vault.store.is_isolated_path()` 排除 `_memories/`、`_inbox/`、`.conflict-*` 与启用中的私密路径，空笔记库点击建库时返回 HTTP 400（`ERR_KB_VAULT_EMPTY`）；刷新同时执行 `context.invalidate_all()` 清理对话检索缓存并返回含 `kb_count`、`doc_count`、`chunk_count`、`notes_synced` 与 `graph_synced=0` 的统计回执。当前局部缺口为设置页建库弹窗与卡片设置区（[studio_harness_panel.js:2263-2307](../../frontend/js/studio_harness_panel.js#L2263-L2307)）尚未露出单库 `allow_cloud`、`contextual` 与 `chunk_size` 编辑控件，已登记在第 11 节 P1 待办。

**验收标准**：建库、安装精选库、从笔记建库并新增公开笔记后点击刷新，`notes_synced >= 1` 且 `_private` 入库数为 `0`；删文档或删库后 `chunks` 与 `chunks_fts` 零残留；补齐单库编辑项后前端可切换 `allow_cloud=False`、`contextual=True` 与 `chunk_size` 并持久生效。

### 3.2 多格式文档入库、保尾切块与零伪向量冷启动 `[已落地]`

本地教材入库（`POST /api/kb/{kb_id}/documents`，兼容 `multipart/form-data` 与 `application/json`）与公开网页及 PDF 文献参考箱抽取（`POST /api/store/extract/public-web` 与 `POST /api/store/extract/public-pdf`）统一遵守四道安全与质量防线。首先，入口校验 `kb_id` 并以 `_is_isolated_vault_source()` 拦截私密与内部路径（返回 HTTP 403 `ERR_PRIVATE_VAULT_ISOLATED`），流式限读 `MAX_BYTES + 1`（上限 `50MB`），单文件出错返 HTTP 400 结构化错误码，多文件混合上传按文件容错返回 `{documents, errors}`。其次，[ingest.py](../../backend/app/rag/ingest.py) 的 `extract_text()` 支持 9 种白名单扩展名（`.md`、`.markdown`、`.txt`、`.html`、`.htm`、`.pdf`、`.docx`、`.csv` 与 `.json`）：PDF 经 `pypdf.PdfReader` 检测加密文件并抛 `ERR_INGEST_PDF_ENCRYPTED`；DOCX 实行双层防 ZIP 炸弹校验，既核对头信息 `info.file_size <= 200MB`，又在流式读取时硬上限 `fp.read(MAX_DOCX_XML + 1)` 拦截伪造文件头体积的畸形压缩包（[ingest.py:223-231](../../backend/app/rag/ingest.py#L223-L231)）；文本类格式依次按 `utf-16`、`utf-8-sig`、`gb18030` 与 `latin-1` 解码并剥离 HTML 脚本样式、展平 CSV 与限制 JSON 30 层深度。

解析后的正文经 [util.py](../../backend/app/util.py) 的 `chunk_text()` 按库属性 `chunk_size`（默认 `600` tok）与 `overlap = min(80, size // 5)` 切块，利用 `has_new` 标记确保文档尾部残块完整保留不丢失。若库开启了 `contextual=True`，`_contextualize()` 读取 `llm_for("filter")` 并受 `allow_cloud` 门控（私有库遇云端跳过返回 `"skipped_no_cloud"`），否则以并发度 `4` 为每块生成不超过 `65` 字的全文定位前缀（全文上限 `6000` tok）。向量阶段严格执行第 2.4 节推演 1 的零伪向量保护与 `cleanup_mock_embeddings()` 历史残留清理以及 `process_embed_backfill()` 防饥饿补算队列。而对于免登录公共教育网页与公开 PDF 文献参考箱，[public_extractor.py](../../backend/app/store/public_extractor.py) 统一走 `net_guard.safe_request(allow_lan=False)`，拒绝含凭据 URL、401、402、403、451、登录墙、验证码与付费墙，全部抽取条目 100% 先写 [drafts.py](../../backend/app/learn/drafts.py) 的 `study_drafts`（`status="pending"`，保留 `source_url` 与许可署名，`formal_writes == 0`），经学习者审阅确认后再正式入库。

**验收标准**：9 种支持格式全部抽取非空，加密 PDF、伪造体积 DOCX 炸弹与 `.exe` 单上传均返 HTTP 400，混合上传 1 份 `.docx` 与 1 份 `.exe` 返回合法 1 篇加错误 1 项；`allow_cloud=False` 开启 `contextual` 遇云端路由时返回 `"skipped_no_cloud"` 且云端调用为 `0`；未配真实模型或嵌入失败时 `chunks.embedding`、`note_embeddings`、`memory_items` 与 `concepts` 新增 `mock_embed` 伪向量数为 `0`；公开抽取未经确认前正式库新增为 `0`；长文档尾句在末块可被完整检索命中。

### 3.3 零 Token 两阶段级联多库自动选择路由（S7 级联快融合） `[部分落地]`

在多库并存场景中，用户既不希望每次发问都手动翻找几十个知识库，也不能接受选库过程产生额外大模型延迟和费用。为此，[recommender.py](../../backend/app/rag/recommender.py) 提供了 `GET` 与 `POST /api/kb/recommend` 双方法支持的零 Token 两阶段级联路由引擎，并服务于两处前端交互：输入框键入不少于 `4` 字非斜杠草稿经 `460ms` 防抖触发自动推荐条（`mode="recommend"`、`limit=3`），以及点开参考库挂载浮窗时的自动推荐（`limit=4`）与弹窗内搜索框经 `180ms` 防抖触发的纯搜索（`mode="search"`、`limit=8`、`session_id=null`）。

后端内存缓存 `_CENTROID_CACHE` 按数据库路径、库数、切块数、文档数与图谱节点边数自动失效（改名删库也会主动失效），汇总了 39 组 `_DOMAIN_HINTS` 领域词典、库名、简介、文档标题、抽样切块 Markdown 标题与知识网概念名形成动态词表，并自动构造无监督语料 TF-IDF 稀疏向量与低频专词表，从而对未硬编码的自定义非计算机学科库（如药理学、有机化学）实现零配置泛化。前置清洗涵盖超长粘贴保留头尾、`_CONTINUATION_RE` 续聊识别、`_NEGATION_CLAUSE_RE` 否定从句剥离、`_BOILERPLATE_STRIP_RE` 去引导套话、4 组 `_CODE_SIGNALS` 堆栈代码特征识别以及 `_DISAMBIG_HINTS` 多义词上下文消歧（如 `pid` 遇超调、闭环或 PWM 时加权嵌入式控制库并抑制抽象代数库，遇整环、UFD 或理想时反向抑制）。核心打分与共识融合机制分列如下：

| 阶段与通道 | 算法细节与权重设计 | 工程作用 |
|---|---|---|
| **Stage 1 通道 1：BM25F 与领域消歧** | 库名 `6.8`、文档标题 `5.4 × tf_sat`、简介 `3.4`，叠加标题角色 `1.65`、主词 `1.15`、次词 `0.30` 及 39 组领域词加权；被抑制库乘 `0.12` | 高精度命中显式学科词与多义词上下文消歧 |
| **Stage 1 通道 2：HippoRAG 风格 C++17 PPR** | 取 Top 8 种子概念调用 `graph.ppr(k=28, alpha=0.28)`（底层走 `accel.ppr_power`），每库最多取 `4` 概念并按 `1 / (1 + 0.22 ln c_cnt)` 规模归一化至 `8.2` 标度 | 利用个人知识网连接关系实现隐式多跳关联 |
| **Stage 1 通道 3：无监督语料 IDF 稀疏向量** | 计算 `primary_text` 与各库 TF-IDF 余弦与 Z-score，满足 `tv >= 0.08` 且 `z_tf >= 0.75`（或总库数不超过 `4`）时贡献最高 `5.2` 分 | 保障全新非预设学科自定义库零硬编码泛化 |
| **Stage 2 通道 4：惰性 CRCS FTS5 正文验证** | 仅在 `is_search` 弱命中或 Stage 1 置信不足时取 BM25 前 `32` 切块，每库最多 `4` 票、指数秩衰减 `exp(-0.08 * rank)` 与规模阻尼 `1 / (1 + 0.45 log10(chunk_count + 10))` | 兼顾常态亚 `10ms` 延迟与深藏正文的专词召回，防止超大库碾压小专项库 |

四路经过接地证据门控后，按激活通道数 $c_{\text{active}}$ 执行共识加权：

$$\text{score}(k) = (b_v + p_v + f_v + t_v) \times \big(1 + 0.14 \times \max(0, c_{\text{active}} - 1)\big)$$

最后按绝对与相对双阈值截断返回。当前剩余两项非阻塞优化：点击推荐条关闭叉号目前仍按前端槽位内存标记 `_kbRecDismissed[slot]` 尚未持久化为会话级屏蔽库集合（`KW-071`），以及可选的回合内高置信自动只读检索开关（`KW-070`），均保留在第 11 节 P1 待办。

**验收标准**：5 组跨学科热查询平均延迟不超过 `15ms`；续聊输入 `我们继续` 继承当前会话返回 `source="session"`；中途切题立刻返回 `source="query"` 命中新库；纯闲聊与空会话返 `source="none"` 与空列表；控制 PID 与主理想整环 PID 双向准确消歧；快切会话零串台。

### 3.4 三路混合检索（BM25、真实向量与笔记）与空库自动回退 `[已落地]`

混合检索统一由 [kb.py:1113](../../backend/app/rag/kb.py#L1113) 的 `kb.search()` 承担，同时服务于对话上下文构建（[context.py:540](../../backend/app/harness/context.py#L540) 取 `k=8`）、Agent 工具 `search_kb`（[tools.py:1056](../../backend/app/harness/tools.py#L1056) 支持 `kb_name` 定向取 `k=5`）以及设置页检索测试和外部调用的 `GET`、`POST /api/kb/search`（双方法对齐，彻底根除历史 404）。第一路 BM25 经 `_query_terms()` 剥离常见疑问词，专门保留带符号技术词（`C++`、`C#`、`.NET`）、中文三元组（上限 `40` 个）与不足 3 字符短词（上限 `10` 个），主查 `chunks_fts MATCH ... ORDER BY bm25(chunks_fts)` 并在不足时由 `_like_search()` 补齐。第二路真实向量检索先查 `has_real_embed_model(allow_cloud=True)`，未配真模型或失败时直接返回空列表（零 `mock_embed` 回退），云端嵌入自动排除 `allow_cloud=False` 切块，并按向量维度分组调用 C++17 `accel.batch_cosine()` 降序合并。第三路在 `include_notes=True` 时读取公开笔记并二次校验 `_is_isolated_vault_source()`。

三路非空列表按 `RRF_K = 60` 执行倒数排名融合：

$$\text{RRF}(d) = \sum_{r \in R} \frac{1}{60 + \text{rank}_r(d)}$$

在 [api/kb.py:127-202](../../backend/app/api/kb.py#L127-L202) 的 `_run_kb_search` 中，如果检测到当前没有任何知识库（`len(kbs) == 0`），自动置 `fallback_mode=True` 并强制开启 `include_notes=True`；若仍不足 `k` 条，则仅扫描日常唯一生效的 V6 混合记忆（`memory_items WHERE valid_to IS NULL AND strategy='v6'`，上限 `80` 条，严禁混入实验室 `V0` 至 `V5`），同时返回 `retrieval_mode`（`"hybrid"` 或 `"keyword_fts5"`）。所有命中正文在注入对话前统一经 `excerpt_around_query(text, query, 220)`（工具路径为 `280`）围绕查询词密集区居中抽窗，确保长切块尾部公式不被截断。

**验收标准**：含 `C++`、`.NET`、二字专业词 `吗啡` 及长块尾部公式的 4 类测试查询均准确召回且公式完整保留；RRF 单测验证两路共同靠前条目得分等于 $1/62 + 1/61$ 并居首位；空知识库调用检索返回 `fallback_mode: true` 并命中笔记或 V6 记忆。

### 3.5 三级隐私感知语义重排（Cross-Encoder、LLM 与多信号本地重排） `[部分落地]`

当调用方显式传 `rerank=True` 时，系统对 RRF 粗排前 `RERANK_TOP = 20` 条候选进入 `kb._rerank(query, cands, kbs)` 执行三级隐私感知重排。第一级优先检查独立的 Cross-Encoder 路由 `llm_for("rerank")`（注册于 [providers/registry.py:33-45](../../backend/app/providers/registry.py#L33-L45) 的 11 项路由之一）：若非 `mock` 且未命中 `privacy.airgapped_offline`（纯断网立即抛 `ERR_AIRGAPPED_RERANK_BLOCKED`）或日度预算熔断，则在云端模型下先过滤剔除 `allow_cloud=False` 切块，将允许外发片段截断至 `380` tok 后经单一出网网关 [net_guard.py](../../backend/app/net_guard.py) `safe_request()` 调用 `rerank_documents()`（兼容 SiliconFlow、Jina、Cohere、vLLM、DashScope 与 TEI 返回格式，并强制 Fail-Closed SSRF、禁止自动重定向与跨源剥离认证头），将 `[0, 1]` 归一化至 `[0, 10]` 并记录脱敏 `traces`。

若未配置独立重排服务或其调用失败，显式 `rerank=True` 路径进入第二级，读取 `llm_for("filter")` 按相同云端隐私墙过滤后请求 `0` 至 `10` JSON 分数并钳位；而在日常对话主链路（[context.py:577-666](../../backend/app/harness/context.py#L577-L666)）中，由于默认关闭了 `ai_filter`、`ai_compress` 与 `deep_reading`，日常问答直接走零额外大模型的第三级本地排序，仅在 `reading` 模式或显式开启 `#kbDeepReadingToggle` 时触发 `filter` 精筛。所有被 `allow_cloud=False` 拦截、日常极速直排或上游异常缺失得分的片段，统一由 `local_rerank_score()`（[kb.py:973-1015](../../backend/app/rag/kb.py#L973-L1015)）按四维公式计算：

$$\text{local\_score} = \operatorname{clip}_{[0,10]}\!\Big(10 \times \big(0.35\,\text{cov}_{\text{body}} + 0.42\,\text{hit}_{\text{terms}} + 0.23\,\text{cov}_{\text{meta}} + b_{\text{phrase}}\big)\Big)$$

其中对中文长问句自动执行 2 至 4 字去停用词切分并设有效分母 `max(1, min(len(terms), 6))`，完整短语命中加 `0.16`、多实词命中加 `0.12`、3 字符以上英文专词命中加 `0.18`。当前局部缺口为 `context.py:540`、`tools.py:1056` 与设置页检索按钮仍默认传 `rerank=False`，尚未把用户已配置的独立 `routes["rerank"]` 直接接入主对话与 `search_kb` 链路，列为第 11 节 P1 待办。

**验收标准**：`test_wave3_reranker_api_privacy_and_local_multi_signal` 通过，云端重排请求零包含 `allow_cloud=False` 片段，公开片段标注 `"rerank_api"` 而私有片段标注 `"local"`；配置云元数据地址 `http://169.254.169.254/v1` 或未开局域网开关传私网 IP 立即抛出 `ProviderError` 或 `UnsafeOutboundUrlError`；纯断网开启时云端重排被彻底拦截。

### 3.6 三档引用严格度、内联溯源与事后断言核查 `[部分落地]`

为了按学习严谨程度分层约束模型对资料的忠实度，系统在 L4 客观资料边界内提供了三档引用严格度，由 [prompts.py](../../backend/app/harness/prompts.py) 按中、英、日回复语种动态注入，用户可在对话调参弹窗 `#tuneStrictSel`（会话级）或设置页全局切换：

| 档位取值 | 界面符号与文案（[ui.js:178-180](../../frontend/js/ui.js#L178-L180)） | 提示词约束与核查行为 | 适用场景 |
|---|---|---|---|
| `strict` | `⊢ 只看所选资料` | 仅依据 `<sources>` 回答并逐句标 `[n]`，未覆盖点直接声明资料未覆盖；关闭同主题增量瘦身并自动触发 `verify_answer` | 考前核对、教材逐字查证与严谨推导 |
| `balanced`（默认） | `≈ 资料优先并适当补充` | 优先引用 `<sources>` 并标 `[n]`，补充通用知识时明确标注；按 `verify_answers` 开关决定是否执行逐断言核查 | 日常深度学习与知识体系建构 |
| `free` | `∞ 自由拓展讲解` | 自由结合通用知识与跨学科视角展开，命中资料时仍保留 `[n]` 溯源 | 跨学科发散与灵感探讨 |

每轮回复结束后，[hooks.py:247-256](../../backend/app/harness/hooks.py#L247-L256) 的 `after_turn` 钩子运行 `verify.citation_check()` 并推送 SSE `citations` 事件；当存在 `tctx.sources` 且处于 `strict` 模式或开启 `verify_answers` 时，[agent.py:2479-2487](../../backend/app/harness/agent.py#L2479-L2487) 调用 `verify.verify_answer()` 并推送 SSE `verify` 事件（独立接口 `POST /api/kb/verify` 同步返回两项结果）。前端 [markdown.js:1278](../../frontend/js/markdown.js#L1278) 将正文 `[n]` 渲染为可点击 `.cite-ref`，点击后经第 2.4 节前端推演 6 在右侧检查器高亮定位对应来源卡片并支持点击 `GET /api/kb/chunks/{chunk_id}` 查看完整切块；[chat_view.js:4975-4995](../../frontend/js/chat_view.js#L4975-L4995) 已消费 `citations.out_of_range` 越界提示、布尔 `ev.missing` 缺引用提醒与 `verify.supported_ratio`（低于 `80%` 时在阶段条警示）。当前剩余待收口缺口为三项：`agent.py:2547` 尚未将 `citations` 与 `verify` 持久化进 `messages.meta`、前端消息底部与来源面板尚未渲染逐条断言核查明细与无依据句标注，以及双栏模式下偶发右侧面板锁定逻辑链视图（`KW-016`）需回归加固，均已纳入第 11 节 P1。

**验收标准**：`POST /api/kb/verify` 对有依据句返回 `supported_ratio == 1.0` 且 `citations.ok == True`，对 `[99]` 越界引用返 `out_of_range == [99]` 且 `ok == False`；点击 `[n]` 在桌面与手机双端均能展开并高亮对应来源卡片；补齐持久化与逐条展示后，严格模式核查通过率与无依据句标注刷新不丢。

### 3.7 移动端离线参考资料库与跨端同步检索 `[部分落地]`

当 Android 手机端脱离电脑局域网处于无后端离线状态（`isMobileUnconfigured() === true`）时，系统依然提供完整的参考库查阅、纯文本导入与本地检索增强体验。经架构深化 `C3` 拆分后的 [offline_api.js:58-120](../../frontend/js/offline_api.js#L58-L120) 从 IndexedDB 的同步快照 `kw_sync_bundle`（`latest`）直接组装 `/api/kb`（实时聚合 `doc_count`、`chunk_count` 与 `total_chars`）和 `/api/kb/{id}/documents`（含完整正文供阅读原文弹窗渲染）；[sync_manager.js:2567-2660](../../frontend/js/sync_manager.js#L2567-L2660) 提供 `createLocalKbOffline()`、`addLocalKbDocOffline()`（按 600 字估算切块数）、`deleteLocalKbOffline()`、`deleteLocalKbDocOffline()` 与 `searchLocalKbOffline()`（空格加中文双字切分打分并居中截取 240 字摘录）。

在跨端同步隐私防线上，后端 [sync/bundle.py:168-181](../../backend/app/sync/bundle.py#L168-L181) 在非本地备份同步且启用 `private_vault_enabled` 时自动跳过 `allow_cloud=False` 知识库，而 [sync/merge.py:904,1084-1095](../../backend/app/sync/merge.py#L904) 合并恢复时完整保留 `allow_cloud` 原值（不再硬编码覆写为 `True`）。手机离线直连对话时，`chat_summary_kb_panel.js` 的 `_localFallbackRecommendKbs()` 按本地标题与简介排序推荐，[mobile_direct_llm.js:1272-1357](../../frontend/js/mobile_direct_llm.js#L1272-L1357) 的 `retrieveLocalStudyContext(query, kbIds)` 检索公开同步笔记（排除 `_private`）与挂载库文档取 Top 3 注入系统上下文。界面上，离线态诚实标注手机离线可用并将上传按钮文案适配为导入 MD 或 TXT（点击 PDF 或 Office 时清晰提示需在电脑端解析后同步）。当前仅剩一项纵深防御加固：[mobile_direct_llm.js:1325-1344](../../frontend/js/mobile_direct_llm.js#L1325-L1344) 在读取本地备份同步包时尚未显式跳过单库 `allow_cloud === false`，列为第 11 节 P1 待办。

**验收标准**：手机 `360×780` 与 `390×844` 离线态跑通刷新、新建库、粘贴文本入库、搜索命中、阅读原文与删除全流程零控制台报错；执行 `sync_web.mjs` 与 `preflight.py --check-only` 后 179 份双端网页资产哈希完全一致；外部同步包零夹带 `allow_cloud=False` 切块，本地备份恢复后原属性保真。

### 3.8 日常极速问答默认直排、后台向量安全补算与中长期演进 `[部分落地]`

为了把日常轻量问答的响应速度与深度精读的高精度检索清晰分层，[seed.py:13-15,249-250](../../backend/app/harness/seed.py#L13-L15) 将默认配置统一收口为 `ai_filter=False`、`ai_compress=False` 与 `deep_reading=False`（并对存量老库执行一次性迁移），同时 [context.py:358-375,577-666](../../backend/app/harness/context.py#L358-L375) 将 `strict_mode`、`deep_reading`、`enable_ai_filter` 与 `enable_ai_compress` 全部纳入 `cache_scope`。由此一来，日常 `chat`、`tutor` 与 `quiz` 挂载知识库提问时默认走零额外小模型的本地直排；用户需要逐字精筛时，切入 `reading` 模式或在挂载弹窗打开会话级深度精读开关 `#kbDeepReadingToggle`（[chat_summary_kb_panel.js:494-532](../../frontend/js/chat_summary_kb_panel.js#L494-L532)）即可按需切换。

对于冷启动未配向量模型的设备，系统通过 `GET /api/kb/embed-status` 与 `POST /api/kb/embed-backfill` 及顶部横幅 `#kwKbEmbedStatusBanner` 提供透明可控的补算能力，单批失败只重排队绝不写入假向量。面向中长期演进（Phase 5 及以后，当前 `[规划中]`），一是当 `ingest._extract_pdf()` 检测到页数大于 `0` 但每页有效字符极低（例如均页不足 `30` 字符的影印扫描教材）时，按用户开关调用本地可选 RapidOCR（ONNX）识别文本并同步扩展 `.pptx` 讲义解析；二是当单机知识库规模突破 10 万切块时，评估以单文件 C 扩展 `sqlite-vec`（`vec0` 虚拟表）按嵌入模型与维度分表替代内存 NumPy 扫描。

**验收标准**：日常模式挂载参考库且候选超过 `6` 条时，默认配置下 `context.build()` 额外 `filter` 与 `compress` 调用次数为 `0`；冷启动与瞬态失败期零 `mock_embed` 写入，配置真实模型后补算完成率 `100%`；中长期演进目标为 10 页扫描 PDF 开启本地 OCR 后可被关键词检索命中 Top 3，10 万切块基线下 `sqlite-vec` 检索耗时低于 `40ms`。

---

## 4. 用户使用路径

### 4.1 首次冷启动路径

新用户初次启动处于零知识库状态时，对话工具栏的参考库浮窗会诚实显示当前共有 `0` 个库，并附带一键跳转管理与上传知识库的按钮。进入设置页参考资料库后，顶部清晰呈现当前检索内核横幅（冷启动未配嵌入模型时标注纯净本地 FTS5 与 BM25 关键词检索、零伪向量、日常零额外模型精筛），下方直接提供 4 套官方精选学科起步包（数字电路与嵌入式、数据结构与核心算法、高等数学与工程数学、C++、Python 与 SQL 实战）以及前往资料商城下载开放讲义的主按钮；中部空态卡片提供新建资料库与从个人笔记一键建库入口。即便用户此时一个库也没建，直接在混合检索测试框发起查询，系统也会自动切入 `fallback_mode` 从个人笔记与 V6 长期记忆中召回相关片段并引导建库。

### 4.2 日常使用闭环

当本地积累了多套跨学科参考资料后，日常学习形成一条低干扰的高效闭环。用户在对话输入框键入具体专业问题（例如询问 STM32 NVIC 抢占优先级如何配置）停顿约 `460ms` 后，输入框上方会平滑浮现克制的自动推荐条，点击加号即可一键挂载对应知识库并点亮工具栏计数。同一会话继续追问 `再讲细一点` 或 `举个例子` 时，参考库弹窗的自动推荐稳定承接当前主题；一旦用户在会话中途切问抽象代数 Sylow 定理，推荐条会毫秒级切换为新学科参考库而绝不串台。模型作答后，正文中的 `[1]`、`[2]` 上标徽标支持一键点击，立即展开右侧参考来源面板并以强调色高亮对应摘录与页码；进入考前复习时，在调参弹窗切至 `⊢ 只看所选资料` 即可启用严格出处约束与事后逐断言核查。平时在笔记库增写公开笔记或在商城装完新讲义后，轻点刷新按钮即可增量同步并更新计数。

### 4.3 断网与异常兜底路径

遇到格式损坏、模型断连、隐私限制或移动端离线时，系统遵循事务回滚、诚实降级与零隐私外泄原则。上传加密 PDF、损坏 DOCX、伪造解压体积的恶意压缩包、超 `50MB` 文件或未支持扩展名时，入库事务完整回滚并弹出结构化错误说明，多文件上传中合法文件照常入库而异常文件汇总在错误清单里。未配置真实嵌入模型或嵌入接口突发超时、返回非 JSON 时，系统跳过向量计算保持 `chunks.embedding` 为空，走零体积 FTS5 与 BM25 关键词检索稳定作答并将缺失切块写入待补算队列；云端重排或核查服务断连、触达预算上限或命中 `allow_cloud=False`、`airgapped_offline=True` 时，依次平滑回退至 `local_rerank_score` 与 `heuristic_verify`，且后台未显式选中本地模型时绝对不私自唤醒本机 Ollama。当 Android 手机离开电脑局域网进入离线态时，参考库页顶部标注手机离线可用，保留已同步教材查阅、全文搜索与纯文本导入，仅对依赖电脑解析的二进制大文件操作给出清晰的配对同步引导。

---

## 5. 模块间通信契约

本节仅列出允许的跨模块接口、函数与载荷方向，所有越界禁区与工程红线统一集中于第 7 节并按 `L-xx` 编号对应。

| 通信方向 | 允许的接口、函数与事件 | 传递载荷与方向 | 关联约束编号 |
|---|---|---|---|
| **对话前端往返知识库路由接口** | `POST` 与 `GET /api/kb/recommend`、`GET /api/kb`、`GET` 与 `POST /api/kb/search`、`GET /api/kb/embed-status`、`POST /api/kb/embed-backfill`、`POST /api/kb/refresh`、`PUT /api/chat/sessions/{sid}` | 前端传 `{query, session_id, limit, mode}`，后端由 `rag/recommender.py` 返回 `{source, context_label, recommendations}`；挂载动作仅写回 `sessions.kb_ids` | `L-03`、`L-08`、`L-12` |
| **对话上下文引擎至知识库检索** | `context.py` 调用 `kb.list_kbs()` 与 `kb.search(query, eff_kb_ids, k=8)`；经 `excerpt_around_query()` 组装 `<sources>` | 纯只读查询；按 `is_cloud_chat` 预先过滤 `allow_cloud=True` 知识库；向前端推送 SSE `sources` 事件 | `L-01`、`L-06`、`L-10`、`L-14` |
| **Agent 工具至知识库检索** | `tools.py` `search_kb` 调用 `kb.search(query, target_kb_ids, k, include_notes)` | 纯只读查询；依 `active_model` 过滤 `allow_cloud=False` 库并支持可选 `kb_name` 过滤，将编号出处追加进 `ToolContext.sources` | `L-01`、`L-06` |
| **回合后置钩子与 Agent 至可信核查** | `hooks.py` `after_turn` 调用 `verify.citation_check()`；`agent.py` 调用 `verify.verify_answer()` | 推送 SSE `citations` 与 `verify`；`verify_answer` 经 `llm_for("verify")` 调用并在失败时回退本地启发式核查 | `L-06`、`L-10`、`L-11` |
| **知识库往返知识网（只读解耦）** | `recommender.py` 只读查询 `concepts`、`concept_links` 并调用 `graph.ppr()` | 路由仅只读个人知识网；精选库安装与 `/api/kb/refresh`（`graph_synced=0`）绝不向个人知识网强灌未学教材节点 | `L-05` |
| **笔记库至知识库** | `api/kb.py` `/from-notes`、`/refresh` 读取 `vault.store.list_notes()`、`read_note()` 与 `is_isolated_path()`；`kb._note_hits()` 只读 `vault.store.hybrid_search()` | 仅同步非 `_memories/`、非 `_inbox/`、非 `.conflict-*` 且非私密路径笔记，对磁盘 `vault/*.md` 保持只读 | `L-02` |
| **资料商城与公开抽取经草稿箱至知识库** | `store/public_extractor.py` 与 `store/catalog_store.py` 抽取条目 100% 先写 `study_drafts`；用户确认后再调 `kb.create_kb()`、`add_document()`、`delete_document()` 与 `delete_kb()`，记录 `created_container` 所有权 | 公开网页与 PDF 抽取先停靠 `study_drafts` 保留来源网址、作者署名与许可协议，确认前正式库零写入；卸载仅删除本包导入条目，复用同名库时保留用户容器 | `L-07`、`L-13` |
| **知识库往返模型路由、出网网关与预算** | 调用 `providers.registry.llm_for("filter"\|"embed"\|"rerank"\|"verify")`、`embed_texts()`、`rerank_documents()` 与 `is_cloud_model()`；全外发统一走 `net_guard.safe_request()` | 全部外部模型调用受 `allow_cloud`、`airgapped_offline`、Fail-Closed SSRF 校验、后台本地模型锁、双轨预算熔断与脱敏 `traces` 管辖；未配真模型严禁写 `mock_embed` | `L-01`、`L-04`、`L-11`、`L-14` |
| **知识库往返跨端同步与手机离线** | `sync/bundle.py` 与 `sync/merge.py` 导出合并 `kbs`、`kb_docs`；前端 `offline_api.js`、`sync_manager.js` 与 `mobile_direct_llm.js` 读写 IndexedDB 同步包 | 非本地备份同步在 `private_vault_enabled` 开启时排除 `allow_cloud=False` 资料，本地备份与合并恢复完整保留 `allow_cloud` 原值；手机离线检索公开同步资料 | `L-01`、`L-02`、`L-09` |

---

## 6. 可调参数清单

以下全部参数、行号与默认值均已于 2026-12-14 对照仓库实码逐行核验：

| 参数名 | 定义位置 | 默认值与合法范围 | 暴露层级 | 调整后的实际影响 |
|---|---|---|---|---|
| `allow_cloud` | [kb.py:48,184](../../backend/app/rag/kb.py#L48) | `True`（布尔值，逐库可设 `False`） | 后端接口已就绪；前端卡片控件待补（第 11 节 P1） | 内容级云端隔离开关：设为 `False` 后跳过云端上下文化、云端嵌入与补算、云端重排、云端精筛、云端主对话与非本地备份同步 |
| `privacy.private_vault_enabled` 与 `privacy.airgapped_offline`（兼容别名 `local_only`） | [config.py:147-149](../../backend/app/config.py#L147-L149)、[net_guard.py:91-113](../../backend/app/net_guard.py#L91-L113)、[studio_view.js:2000-2008](../../frontend/js/studio_view.js#L2000-L2008) | `True` 与 `False`（双独立布尔开关） | 日常设置（设置页隐私与数据） | `private_vault_enabled` 控制私密目录与 `allow_cloud=False` 隔离；`airgapped_offline` 切断全站云端模型、嵌入重排与外网抓取，二者完全正交 |
| `contextual` | [kb.py:48,184](../../backend/app/rag/kb.py#L48) | `False`（布尔值，逐库开启） | 后端接口已就绪；前端控件待补（P1） | 开启后入库为每块生成全文定位句前缀，提升长教材召回但增加入库模型耗时与费用 |
| `chunk_size` | [kb.py:37-38,185](../../backend/app/rag/kb.py#L37-L38) | `600`（`CHUNK_MIN=100` 至 `CHUNK_MAX=4000` tok；精选库 `620`） | 后端接口已就绪；前端控件待补（P1） | 推导类长教材宜设为 `800` 至 `1200`，词条定义类宜设为 `300` 至 `500`；变更仅影响后续入库文档 |
| `strictness` | [seed.py:17](../../backend/app/harness/seed.py#L17)、[ui.js:178-180](../../frontend/js/ui.js#L178-L180) | `"balanced"`（`strict`、`balanced` 或 `free`） | 日常（对话调参弹窗与全局设置） | 控制 L4 资料约束力度；`strict` 关闭增量瘦身并自动触发 `verify_answer` 逐断言核查 |
| `verify_answers` | [seed.py:18](../../backend/app/harness/seed.py#L18) | `False`（布尔值） | 进阶开发者折叠 | 开启后在 `balanced` 与 `free` 模式下每轮带来源回复同样执行 `verify_answer`，增加 1 次 `verify` 调用 |
| `ai_filter`、`ai_compress`、`deep_reading` 与 `filter_threshold` | [seed.py:13-16](../../backend/app/harness/seed.py#L13-L16)、[context.py:358-360](../../backend/app/harness/context.py#L358-L360)、[chat_summary_kb_panel.js:467-532](../../frontend/js/chat_summary_kb_panel.js#L467-L532) | `False`、`False`、`False` 与 `6`（日常极速默认值） | 参考库挂载弹窗 `#kbDeepReadingToggle` 与进阶折叠 | 日常 `chat`、`tutor`、`quiz` 零额外辅助模型；进入 `reading` 或开启精读后仅当候选超 `filter_threshold` 时触发精筛压缩 |
| `BACKFILL_SETTING_KEY`（`embed_backfill_queue`） | [kb.py:46](../../backend/app/rag/kb.py#L46)、[api/kb.py:61-85](../../backend/app/api/kb.py#L61-L85)、[studio_view.js:3396-3434](../../frontend/js/studio_view.js#L3396-L3434) | 单次补算 `limit` 范围 `1` 至 `256`（接口默认 `32`，界面按钮传 `64`） | 日常参考库顶部横幅 `#kwKbEmbedStatusBanner` | 仅在已配置真实嵌入模型时分批补算空向量切块与待算公开笔记，云端嵌入自动跳过 `allow_cloud=False` 库 |
| `RERANK_TOP`、`RRF_K` 与 `MAX_K` | [kb.py:39-41](../../backend/app/rag/kb.py#L39-L41) | `20`、`60` 与 `50` | 内核常量（代码层） | 控制重排候选池上限、RRF 排名平滑常数与单次检索最大返回条数 |
| `EMBED_BATCH`、`CONTEXT_CONCURRENCY` 与 `CONTEXT_DOC_TOKENS` | [kb.py:42-44](../../backend/app/rag/kb.py#L42-L44) | `64`、`4` 与 `6000` tok | 内核常量（代码层） | 控制入库与补算批量向量化大小、上下文化并发度与供模型参考的全文截断上限 |
| `MAX_BYTES` 与 `MAX_DOCX_XML` | [ingest.py:27-29](../../backend/app/rag/ingest.py#L27-L29) | `50MB` 与 `200MB` | 内核常量（代码层） | 限制单文件上传体积与 DOCX 流式解压 XML 防炸弹上限 |
| `MAX_CLAIMS`、`SOURCE_TOKENS` 与 `SUPPORT_THRESHOLD` | [verify.py:23-25](../../backend/app/rag/verify.py#L23-L25) | `40` 条、`500` tok 与 `0.5` | 内核常量（代码层） | 控制单次事后核查断言上限、单条来源送检长度与离线启发式覆盖度阈值 |
| `routes["embed"]`、`routes["rerank"]`、`routes["filter"]` 与 `routes["verify"]` | [registry.py:33-45](../../backend/app/providers/registry.py#L33-L45) | 11 项独立任务槽位（默认继承或 `mock`） | 日常设置（设置页模型服务） | 支持将 `embed` 与 `rerank` 独立绑定云端或显式选定的本地 Ollama、TEI 以控成本和延迟 |
| 前端推荐防抖与展示门槛 | [chat_summary_kb_panel.js:745,781-868](../../frontend/js/chat_summary_kb_panel.js#L781-L868) | 草稿防抖 `460ms`、搜索防抖 `180ms`、最短 `4` 字、展示阈值 `score >= 6.5` | 前端常量（代码层） | 调节输入框自动推荐灵敏度与界面打扰频次 |
| 路由截断阈值 `min_abs`、`min_rel` 与 CRCS `beta` | [recommender.py:733-790,1088-1090](../../backend/app/rag/recommender.py#L1088-L1090) | 推荐 `3.4` 与 `0.28×top1`；搜索 `1.2` 与 `0.18×top1`；`beta=0.08` | 内核常量（代码层） | 调高可进一步压低多库误报，调低可扩大跨学科联想召回 |

---

## 7. 设计限制与工程红线

本节集中列明知识库与可信 RAG 模块的全部禁止项、反事实后果以及自动化核验方式：

- **`L-01` 私有知识库（`allow_cloud=False`）物理禁出云端与纯断网正交分治**：凡 `allow_cloud=False` 的知识库切块，严禁发送给任何云端大模型（对话主模型、精筛、压缩、上下文化与核查）、云端嵌入模型及云端重排 API；非本地备份跨端同步与手机直连云端模型时严禁夹带 `allow_cloud=False` 切块，同步合并恢复后严禁将其覆写为 `allow_cloud=True`。内容隔离（`allow_cloud=False` 与 `private_vault_enabled`）严禁与全局纯断网（`airgapped_offline`）混为一谈，后者开启时禁止一切云端模型与外网访问。原因：违背本地优先保密承诺或将隐私保护误当整机断网（`KW-167`）。核验方式：运行 `test_rag.py`（`test_no_cloud_kb_skips_contextualize`）、`test_clean_rag_and_v6_memory.py`、`test_privacy_dual_locks.py`、`test_ssrf_fail_closed.py` 与 `test_audit2_security_and_reliability.py`。
- **`L-02` `_private` 与系统内部笔记目录隔离红线**：`/api/kb/from-notes`、`/api/kb/refresh`、`kb.add_document()`、`kb._note_hits()`、`VaultStore` 索引及移动端 `retrieveLocalStudyContext()` 严禁索引、导入或检索 `_private`、用户配置私密文件夹、`_memories/`、`_inbox/` 与 `.conflict-*` 下的笔记。原因：防止私密日记、独立记忆档案与未确认草稿污染公开知识库或意外流出（`KW-167`、ADR 0004）。核验方式：运行 `test_privacy_dual_locks.py`、`test_clean_rag_and_v6_memory.py` 与 `test_audit_report_fixes.py -k private_folder_isolation`。
- **`L-03` 零 Token 路由严禁调用大模型，且严禁写入 `mock_embed` 伪向量（ADR 0005）**：`GET` 与 `POST /api/kb/recommend` 不得引入任何大模型调用，也不得混入助手（`role='assistant'`）历史回复文本；未配置真实嵌入模型或瞬态失败时严禁向 `note_embeddings`、`chunks`、`memory_items` 与 `concepts` 写入 `mock_embed` 256 维伪向量，也不得在公开安装包内置数百 MB 本地向量模型，必须走零体积 FTS5 与 BM25 兜底并登记 `settings.embed_backfill_queue`（未主动启用本地模型时后台补算严禁私自唤醒本地 Ollama）。原因：`mock_embed` 假向量会严重污染语义质心与索引（曾致 `85.7%` 误报与续聊全败，`KW-069`），捆绑大模型会令包体失控且私唤会拉满设备风扇。核验方式：运行 `test_rag.py -k recommend_kbs`、`test_clean_rag_and_v6_memory.py`、`test_audit1_backend_security_and_isolation.py` 与 `test_budget_and_local_lock.py`。
- **`L-04` 独立重排器与外部接口单一网关 `net_guard`、Fail-Closed SSRF 及密钥脱敏红线**：`LLM.rerank()` 与全仓外部 HTTP 调用统一经过 `net_guard.safe_request()` 并强制 `follow_redirects=False`（`scripts/preflight.py` `Layer 3I-2` AST 门禁强制保障全仓零未受控出网），默认严禁访问私网 RFC1918、回环、CGNAT 与云元数据 IP（`169.254.169.254`），跨源重定向剥离认证头，DNS 失败一律 Fail-Closed 拒连；仅在对应局域网显式开关开启后受控放行局域网私有服务；日志、`traces`、诊断包、前端配置与同步包中严禁出现明文 API Key、Token 或本机绝对路径。原因：防止借自定义重排器地址探测内网服务或泄露用户凭据（`KW-166`）。核验方式：运行 `scripts/preflight.py` `Layer 3A` 与 `3I-2`、`test_ssrf_fail_closed.py`、`test_dpapi_and_model_ssrf.py`、`test_audit1_backend_security_and_isolation.py` 与 `test_audit2_security_and_reliability.py`。
- **`L-05` 模块职责与单一真相源解耦红线**：知识库模块严禁直接执行 `UPDATE concepts SET mastery=...` 篡改掌握度、严禁修改 `plans` 与 `goals`，也严禁在精选库安装或 `/api/kb/refresh` 时向个人知识网强灌未学教材目录节点，或覆盖用户磁盘 `vault/*.md` 笔记文件；选库路由仅只读 `concepts`、`concept_links` 与 `graph.ppr()`。原因：防止跨模块写冲突导致掌握度多口径打架与未学教材节点污染个人知识脉络（工单 09）。核验方式：静态审查 `backend/app/rag/` 确认零写入相关表与笔记文件，并运行 `test_dual_track_mastery_and_graph.py`。
- **`L-06` 遵循四层正交规则与 `T1` 至 `T5` 模板边界**：RAG 证据与引用严格度严格属于 L4 客观资料边界，不得覆盖 L1 场景模式硬规则；严禁在无 `<sources>` 时伪造 `[1]` 引用编号（包括 `mock.py` 离线模型），未覆盖内容必须诚实声明资料未覆盖。原因：防止模型假造出处破坏学习者对溯源系统的信任（`KW-086`、`KW-102`）。核验方式：运行 `test_mock_provider_zero_sources_never_fabricates_citation` 与 `test_t1_to_t5_assembler_whitelist_contracts`。
- **`L-07` 资料商城卸载不得误删用户自有同名知识库**：通过资料商城复用已有同名知识库导入文档时，安装记录 `created_container` 必须为 `False`，卸载严禁删除容器本身，仅允许移除本包导入条目（`KW-048`）。原因：防止卸载开放内容包连带销毁用户手工上传的个人教材。核验方式：运行 `pytest backend/tests/test_store_mall.py -k "b3 or b4"` 校验卸载后用户原有库与文档 100% 留存。
- **`L-08` 无打扰推荐与模式分流约束**：`mode="search"` 严禁混入当前会话旧消息或画像，保证搜索纯净；`mode="recommend"` 在草稿变化时仅展示轻提示条，不得在未获授权前篡改用户已手动勾选的 `sessions.kb_ids`；切会话回调必须校验当前槽位会话 ID 与递增请求序号。原因：避免旧会话污染搜索结果或异步竞态将推荐库误挂到其他会话（`KW-069`、`KW-070`）。核验方式：运行 `test_recommend_kbs_continuation_decay_pivot_and_fpr` 与前端快切会话手工验收。
- **`L-09` 平台解析边界与双端资产同步约束**：移动端离线无后端状态下不得伪称支持本地 PDF、DOCX 或 PPTX 二进制解析，必须诚实标注支持 MD 与 TXT 并引导连接电脑同步；修改 `frontend/` 下任意脚本后必须运行 `node mobile/scripts/sync_web.mjs` 并通过 `scripts/preflight.py` `Layer 3B` 校验。原因：避免手机端假报可用或重演双端逻辑漂移（`KW-144`、`KW-071`）。核验方式：运行 `scripts/preflight.py --check-only` `Layer 3B` 校验全量 179 份双端网页资产哈希完全一致。
- **`L-10` 性能、体积与成本上限**：单文件上传不得超过 `50MB`；DOCX 流式解压 `word/document.xml` 不得超过 `200MB`；单次 `kb.search()` 返回 `k` 上限 `50`、重排候选上限 `20`；单次 `verify_answer()` 断言上限 `40` 条；`filter`、`rerank` 与 `verify` 均纳入 `_AUX_BG_TASKS`，受 `daily_usd_limit`、`daily_call_limit` 与 `aux_use_paid_model` 预算熔断护栏约束，超日预算后严禁继续调用付费云模型（`KW-087`）。核验方式：运行 `test_extract_text_formats` 与 `test_wave2_budget_guard_anthropic_cache_write_and_usage_api`。
- **`L-11` 全站界面文案与视觉规范约束**：参考库与溯源界面的全部可见文案严禁出现彩色 Emoji、装饰括号或生硬工单腔；展开与收起箭头严格遵循镜像指向规则；禁止毛玻璃与不可点击伪胶囊（`KW-097`）。核验方式：前端静态词表扫描（`Layer 3E` 与 `3F`）与双视口视觉走查。
- **`L-12` 环境与端口隔离约束**：自动化验证与排障严禁影响宿主机 `8765` 正式服务与 `8767` 保留端口，严禁在测试中触碰真实 `backend/data/kw.sqlite` 或调用破坏隔离的 `monkeypatch.undo()`（`KW-033`、`KW-175`）。核验方式：全测试通过 `KW_TESTING=1`、临时 `KW_DATA` 目录与高位隔离端口运行。
- **`L-13` 公开网页与 PDF 文献参考箱接入草稿箱与合规抓取红线（ADR 0007）**：严禁绕过登录、验证码、防盗链或付费墙抓取受保护站点或商业闭源教材；通过公共教育网页与公开 PDF 抽取的讲义摘要、笔记与自编题，在获得用户于 `study_drafts` 草稿箱审阅确认前严禁静默写入正式知识库、题库或掌握度真值，且入库条目必须完整保留 `source_url` 与开源许可署名。核验方式：运行 `test_content_store_translation_and_split.py` 与 `test_drafts_staging_gate.py`。
- **`L-14` 日常问答极速档与后台本地模型禁止唤醒锁（ADR 0005）**：`chat`、`tutor` 与 `quiz` 日常问答默认路径严禁触发串行小模型精筛与压缩；向量补算与后台精筛在用户未显式选中本地模型时严禁私自唤醒本地 Ollama。核验方式：运行 `test_clean_rag_and_v6_memory.py`（`test_daily_zero_llm_retrieval_deep_reading_toggle_and_zero_404_search_api`）与 `test_budget_and_local_lock.py`。

---

## 8. 测试方法与真实测试代码解析

### 8.1 测试体系与设计思路

本模块同样依托 [scripts/preflight.py](../../scripts/preflight.py) 的五类自动化测试手段实现多层质量防护：

1. **源码级静态契约与 AST 体检（`Layer 3B`、`3D`、`3I`）**：自动校验电脑端与手机端 179 份网页文件 SHA-256 零漂移、全部 20 个 `/api/kb/*` 端点在内共 305 条 OpenAPI 路由与 HTTP 方法精确对齐，以及全仓零未受控出网 HTTP 调用（强制经 `net_guard.safe_request()`）。
2. **隔离数据库单元测试与内存接口测试（`pytest`，`Layer 1B`）**：在 `KW_TESTING=1` 临时目录中全面验证 9 格式抽取、防 ZIP 炸弹、零伪向量写入、防饥饿补算队列、S7 零 Token 路由、RRF 融合、三级隐私重排、规则引用扫描及草稿箱门禁。
3. **函数替换阻断与故障注入探针（`monkeypatch`）**：将 `registry.LLM.embed` 与 `registry.LLM.json` 替换为抛错或计次探针，用硬断言验证嵌入瞬态失败零假向量写入、日常问答零额外大模型精筛、以及私有库零发云端。
4. **离线确定性代理评测（`eval_suite.py`，`Layer 2`，33 项）**：验证对话与工具链调用 `search_kb`、草稿箱门禁与严格度引用在确定性模拟模型下的端到端稳定行为。
5. **双视口无头浏览器冒烟（Playwright，`Layer 4`）**：在桌面与手机视口下巡检参考资料库面板、挂载弹窗、推荐条与点击 `[n]` 高亮来源卡片，确保零控制台报错与零横向溢出。

常用执行命令如下（PowerShell 5.1 规范）：

```powershell
# 1. 定向运行知识库、零 Token 路由、零伪向量、隐私双锁与安全审计回归
$env:KW_TESTING="1"; $env:NO_PROXY="127.0.0.1,localhost"; $env:PYTHONPATH="backend"
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_rag.py backend\tests\test_clean_rag_and_v6_memory.py backend\tests\test_arch_deepening_c3_to_c7.py backend\tests\test_privacy_dual_locks.py backend\tests\test_ssrf_fail_closed.py backend\tests\test_drafts_staging_gate.py backend\tests\test_content_store_translation_and_split.py backend\tests\test_audit2_security_and_reliability.py -q

# 2. 日常只读静态与离线评测快检（校验 179 文件哈希、305 路由与 AST 护栏）
backend\.venv\Scripts\python.exe scripts\preflight.py --fast --check-only

# 3. 交卷前完整四层门禁（全仓 63 文件 510 项测试 + eval_suite 33 项 + 双视口冒烟）
backend\.venv\Scripts\python.exe scripts\preflight.py
```

#### 已有回归测试文件对照表（2026-12-14 全绿）

| 测试文件与门禁入口 | 核心测试覆盖范围 |
|---|---|
| [test_rag.py](../../backend/tests/test_rag.py)（16 项） | 9 格式抽取与加密 PDF 拦截、知识库 CRUD 与级联删除、保尾切块、Anthropic 上下文化前缀、`allow_cloud=False` 跳过云端上下文化与降级本地重排、BM25 与向量混合检索、RRF `k=60` 融合、三级重排、笔记融合、`verify_answer` 与 `citation_check`、混合多文件上传，以及 `test_recommend_kbs_continuation_decay_pivot_and_fpr`（S7 零 Token 路由全场景回归） |
| [test_clean_rag_and_v6_memory.py](../../backend/tests/test_clean_rag_and_v6_memory.py)（10 项） | `test_zero_mock_embed_writes_on_unconfigured_and_failed_embed_with_keyword_fallback`、`test_historical_mock_embed_auto_cleanup_and_controlled_backfill`、`test_daily_zero_llm_retrieval_deep_reading_toggle_and_zero_404_search_api` 与 `test_review_regressions_long_note_cleanup_backfill_starvation_and_cloud_embed_privacy`（长笔记清理、防饥饿补算与云端嵌入隔离）等 |
| [test_arch_deepening_c3_to_c7.py](../../backend/tests/test_arch_deepening_c3_to_c7.py)（7 项） | `test_c3_frontend_bridge_and_offline_seams_structure`（`offline_api.js` 离线桥接）与 `test_c7_seams_behavior_and_zero_silent_excepts`（`rag/recommender.py` 深模块边界、兼容重导出与零静默异常） |
| [test_privacy_dual_locks.py](../../backend/tests/test_privacy_dual_locks.py) 与 [test_ssrf_fail_closed.py](../../backend/tests/test_ssrf_fail_closed.py)（7 项） | `private_vault_enabled` 与 `airgapped_offline` 双锁解耦、`_private` 全通道隔离、跨端同步出入站隔离与 `net_guard` Fail-Closed SSRF 防护 |
| [test_drafts_staging_gate.py](../../backend/tests/test_drafts_staging_gate.py) 与 [test_content_store_translation_and_split.py](../../backend/tests/test_content_store_translation_and_split.py)（16 项） | 公开教育网页与公开 PDF 抽取 100% 先落 `study_drafts` 草稿箱、确认前正式库零写入与防登录付费墙绕过 |
| [test_audit_report_fixes.py](../../backend/tests/test_audit_report_fixes.py)、[test_audit1_backend_security_and_isolation.py](../../backend/tests/test_audit1_backend_security_and_isolation.py) 与 [test_audit2_security_and_reliability.py](../../backend/tests/test_audit2_security_and_reliability.py) | 5 项 RAG 专项回归、伪造 `file_size` DOCX ZIP 炸弹拦截、`concepts` 表残留伪向量清理与私有库拦截云端嵌入 |
| [scripts/preflight.py](../../scripts/preflight.py)（`Layer 3B`、`3D`、`3I` 与 `Layer 4`） | 179 份双端资产 SHA-256 零漂移、305 条 OpenAPI 路由契约、AST 单一出网网关与双视口无头浏览器冒烟 |

---

### 8.2 真实测试代码的分步推演（读完即可照写测试）

下文按前置构造、探针埋设与逐条断言的执行顺序，拆步解析仓库中最核心的两条回归测试，每步直接紧跟原样源码。

#### 真实测试 1：未配置与瞬态失败场景零伪向量写入及关键词兜底验证

对应测试：[backend/tests/test_clean_rag_and_v6_memory.py](../../backend/tests/test_clean_rag_and_v6_memory.py#L23-L92)。

**第 1 步：验证默认冷启动（未配置真实嵌入模型）入库零伪向量且知识库与笔记关键词双双命中**。用例先断言 `kb.has_real_embed_model() is False`，随后建库并入库微积分讲义，依次核实文档元数据 `embed == "keyword_only"`、`chunks.embedding` 全为 `NULL`、关键词检索能将目标文档排在首位；紧接着创建一篇普通笔记并直接调用 `store.semantic_search()`，验证未配真模型时也能经关键词回退准确找到该笔记，同时 `note_embeddings` 表新增记录数为 `0`。

```python
def test_zero_mock_embed_writes_on_unconfigured_and_failed_embed_with_keyword_fallback(client, monkeypatch):
    """未配置真实嵌入模型或嵌入请求瞬态失败时：向量表新增 mock_embed 伪向量数为 0，且资料与笔记查找走本地关键词检索平滑命中。"""
    # 1) 默认环境（未配置真实 embed 模型，routes['embed'] == 'mock'）
    assert kb.has_real_embed_model() is False

    k = kb.create_kb("微积分讲义", "纯本地关键词冷启动测试", allow_cloud=True)
    doc = _run(
        kb.add_document(
            k["id"],
            title="拉格朗日中值定理",
            text="拉格朗日中值定理指出闭区间连续、开区间可导的函数必存在切线平行于弦的介点。\n\n柯西中值定理是其参数化推广。",
        )
    )
    assert doc["chunk_count"] >= 1
    assert doc["meta"]["embed"] == "keyword_only"

    # chunks.embedding 必须全部为 NULL（0 条伪向量写入）
    chunk_rows = db.q("SELECT id, embedding FROM chunks WHERE doc_id=?", (doc["id"],))
    assert chunk_rows and all(r["embedding"] is None for r in chunk_rows)

    # 关键词检索仍能准确命中
    hits = _run(kb.search("拉格朗日中值定理 切线", [k["id"]], k=4))
    assert hits and hits[0]["doc_id"] == doc["id"]

    # 笔记 semantic_search / hybrid_search 也不得写入伪向量到 note_embeddings，且仍能平滑命中笔记
    store.create_note("牛顿莱布尼茨公式", "微积分基本定理将定积分与原函数联系起来，记为 F(b)-F(a)。", folder="数学")
    note_sem = _run(store.semantic_search("定积分 原函数 牛顿莱布尼茨", k=3))
    assert note_sem and any("牛顿莱布尼茨" in h["title"] for h in note_sem)
    assert db.q1("SELECT COUNT(*) n FROM note_embeddings")["n"] == 0
```

**第 2 步：配置真实云端嵌入模型并注入 503 超时故障探针**。仅测默认冷启动还不够，现实中更隐蔽的漏洞是已配真实云端模型后偶发网络抖动。因此用例注册并路由了一个云端嵌入模型，先验证 `has_real_embed_model(allow_cloud=True)` 为真而 `allow_cloud=False` 为假（体现内容隔离边界），再使用 `monkeypatch.setattr(registry.LLM, "embed", _boom_embed)` 强制注入 `ProviderError("503 upstream timeout")`。

```python
    # 2) 配置了真实云端嵌入模型但请求瞬态失败时：同样 0 条伪向量写入，并自动进入待补算队列
    saved_emb = registry.save_model(
        {
            "name": "Flaky Cloud Embed",
            "provider": "openai",
            "base_url": "https://api.openai.com/v1",
            "model": "text-embedding-3-small",
            "api_key": "test-" + "key-embed-flaky",
            "enabled": 1,
        },
        model_id="emb_flaky_test",
    )
    registry.set_route("embed", saved_emb["id"])
    assert kb.has_real_embed_model(allow_cloud=True) is True
    assert kb.has_real_embed_model(allow_cloud=False) is False

    async def _boom_embed(self, texts):
        raise ProviderError("503 upstream timeout")

    monkeypatch.setattr(registry.LLM, "embed", _boom_embed)
```

**第 3 步：故障期继续入库与检索，断言零假向量写入且待补算队列精确入账**。在故障探针生效期间入库第二篇文档并再次搜索笔记：断言新文档标记 `embed == "deferred_error"`、`chunks.embedding` 全为 `NULL`、笔记表仍零写入且搜索照常命中，最后调用 `kb.embed_backfill_status()` 确证两篇文档切块与待算笔记全部登记进了补算队列，且全库 `mock_vectors_remaining == 0`。

```python
    doc2 = _run(
        kb.add_document(
            k["id"],
            title="泰勒公式余项",
            text="皮亚诺余项刻画局部渐近行为，拉格朗日余项给出全局误差估计。",
        )
    )
    assert doc2["meta"]["embed"] == "deferred_error"
    chunk_rows2 = db.q("SELECT embedding FROM chunks WHERE doc_id=?", (doc2["id"],))
    assert chunk_rows2 and all(r["embedding"] is None for r in chunk_rows2)

    note_sem2 = _run(store.semantic_search("牛顿莱布尼茨 原函数", k=3))
    assert note_sem2 and any("牛顿莱布尼茨" in h["title"] for h in note_sem2)
    assert db.q1("SELECT COUNT(*) n FROM note_embeddings")["n"] == 0

    status = kb.embed_backfill_status()
    assert status["pending_chunks"] >= len(chunk_rows) + len(chunk_rows2)
    assert status["pending_notes"] >= 1
    assert status["mock_vectors_remaining"] == 0
```

---

#### 真实测试 2：S7 零 Token 路由续聊继承、中途切题、歧义消歧与非 CS 泛化验证

对应测试：[backend/tests/test_rag.py](../../backend/tests/test_rag.py#L487-L595)（分步呈现核心基线、续聊切题、歧义消歧、自定义学科泛化与接口往返段）。

**第 1 步：验证空库边界并搭建 8 个混合学科库（含两个未硬编码非计算机库与知识网 PPR 节点）**。用例先清路由缓存并断言零库时返回 `source="empty"`；接着建立 6 个计算机、数学与笔记库（其中故意在机器学习库正文里埋入含 `我们继续` 与 `好的明白` 的干扰句以复现历史误匹配陷阱），再额外建立有机化学与临床药理学两个完全不在内置领域词典里的自定义库，并在知识网写入概念边以覆盖 C++17 PPR 通道。

```python
def test_recommend_kbs_continuation_decay_pivot_and_fpr(kb_client):
    """覆盖续聊继承（我们继续）、多轮衰减、中途切题、闲聊/元问题零误报、代码识别、消歧、图谱 PPR 与自定义学科泛化。"""
    kb.invalidate_router_cache()
    # 空库边界
    empty_res = kb.recommend_kbs("我们继续")
    assert empty_res["source"] == "empty" and empty_res["recommendations"] == []

    # 搭建混合多库（含 CS/数学/笔记 + 全新无硬编码自定义非 CS 学科库）
    k_py = kb.create_kb("C/C++、Python 与 SQL 实战知识库", "涵盖 C/C++ RAII 指针、Python 可变默认参数与生成器、SQL B+ 树最左前缀索引")["id"]
    k_db = kb.create_kb("数据库系统与SQL教材库", "MVCC 事务并发、B+ 树索引、查询优化与 InnoDB 间隙锁")["id"]
    k_alg = kb.create_kb("抽象代数与群论教材库", "群论、Sylow 定理、环论、主理想整环 PID 与 UFD")["id"]
    k_os = kb.create_kb("操作系统与编译原理扩展库", "进程调度、死锁、虚拟内存页表与 TLB")["id"]
    k_ml = kb.create_kb("机器学习理论与现代密码学教材库", "深度学习、反向传播、注意力机制与 AES 加密")["id"]
    k_note = kb.create_kb("我的笔记知识库", "个人学习笔记：PID 控制、傅里叶级数与信息熵")["id"]
    k_chem = kb.create_kb("有机化学反应机理讲义", "亲核取代、消除反应与立体化学")["id"]
    k_pharm = kb.create_kb("临床药理学核心笔记", "药物代谢动力学、血药浓度半衰期与受体拮抗剂")["id"]

    run(kb.add_document(k_py, "Python 可变默认参数陷阱", text="Python def f(x=[]) 可变默认参数与深浅拷贝机制。"))
    run(kb.add_document(k_db, "CMU 15-445 B+树索引与事务", text="B+ 树复合索引最左前缀匹配、MVCC 快照读与间隙锁防止幻读。"))
    run(kb.add_document(k_alg, "Sylow 定理与主理想整环", text="有限群 Sylow 定理、正规子群与主理想整环 PID 必为 UFD。"))
    run(kb.add_document(k_os, "OSTEP 虚拟内存与调度", text="页表、TLB 缺失、死锁银行家算法与进程调度算法。"))
    run(kb.add_document(k_ml, "动手学深度学习 D2L", text="我们继续讨论神经网络反向传播与 Transformer 注意力机制，好的明白。"))
    run(kb.add_document(k_note, "PID控制", text="PID 控制器比例积分微分闭环调参，减小超调与稳态误差。"))
    run(kb.add_document(k_chem, "亲核取代 SN1 与 SN2 机理", text="# 亲核取代反应\nSN2 背面进攻导致瓦尔登构型翻转；SN1 经由碳正离子重排与外消旋化。"))
    run(kb.add_document(k_pharm, "药代动力学与受体作用", text="# 药物代谢动力学\n肝药酶 CYP450 诱导剂加速华法林代谢，竞争性拮抗剂使量效曲线右移。"))

    # 同步少量知识网节点以验证 HippoRAG C++17 PPR 路径
    from app.graph import graph as G
    c_py = run(G.upsert_concept("可变默认参数陷阱", subject="C/C++、Python 与 SQL 实战", summary="Python 默认参数只在定义时求值一次"))
    c_copy = run(G.upsert_concept("深浅拷贝", subject="C/C++、Python 与 SQL 实战", summary="浅拷贝共享可变子对象引用"))
    G.add_link(c_py["id"], c_copy["id"], "similar", reason="同属 Python 对象引用机制")
```

**第 2 步：验证 4 轮口语续聊稳定继承会话主题，以及中途切题瞬间切换**。构造带有逻辑链活跃命题与连续四句口语续聊（`好的`、`再讲细一点`、`举个例子`、`我们继续`）的 Python 会话。此时输入 `我们继续`，断言路由绝不被机器学习正文里的干扰词骗走，而是以 `source="session"` 把 Python 实战库排在第 1 位；随后在同一会话中发问 `顺便讲一下 Sylow 定理怎么证明`，断言立刻切至 `source="query"` 并将抽象代数库排首位。

```python
    # 1. 构造含 4 轮连续口语续聊的 Python 会话（验证 Logic DAG + topic + 历史回溯）
    db.insert("sessions", {
        "id": "sess_py", "title": "Python基础讲解", "mode": "chat", "topic": "Python 可变默认参数",
        "created": db.now(), "updated": db.now(),
        "summary": "讲解 Python 变量引用模型与可变默认参数陷阱。",
        "meta": json.dumps({"logic_dag_state": {"computed_active_propositions": [
            "- [核心基石] 变量与类型 · 容器（数据结构） → 控制流",
            "- [逻辑推进 #2] Python 可变默认参数陷阱与深浅拷贝",
        ]}}, ensure_ascii=False),
    })
    for idx, msg in enumerate(["请你给我讲解一下 Python 基础和可变默认参数", "好的", "再讲细一点", "举个例子", "我们继续"]):
        db.insert("messages", {"id": f"mp{idx}", "session_id": "sess_py", "role": "user", "content": msg, "created": f"2026-12-11T10:00:0{idx}+00:00"})

    # 核心回归：输入「我们继续」不能拿去搜 D2L 正文，必须回退到当前 Python 会话！
    r_cont = kb.recommend_kbs("我们继续", session_id="sess_py", limit=4, mode="recommend")
    assert r_cont["source"] == "session"
    assert "Python" in r_cont["context_label"]
    assert r_cont["recommendations"], r_cont
    assert r_cont["recommendations"][0]["id"] == k_py
    assert all(r["id"] != k_ml for r in r_cont["recommendations"])
    assert all("语义质心高相关" not in r["reason"] for r in r_cont["recommendations"])

    # 2. 中途切题：在 Python 会话里输入新学科，必须立刻切到 query 防止串台
    r_pivot = kb.recommend_kbs("顺便讲一下 Sylow 定理怎么证明", session_id="sess_py", limit=4, mode="recommend")
    assert r_pivot["source"] == "query"
    assert r_pivot["recommendations"][0]["id"] == k_alg
```

**第 3 步：验证多义词双向消歧、否定从句剥离、代码堆栈识别、零硬编码学科泛化与 FTS5 注入防护**。依次验证 `PID 控制器调参` 与 `主理想整环 PID` 双向准确分流、`不是机器学习，我想学操作系统` 成功剥离被否定学科、Python Traceback 自动命中代码库、完全不在领域词典里的药理学（华法林与 CYP450）和有机化学（外消旋化与瓦尔登翻转）借无监督 IDF 与惰性 CRCS 精准排首位，最后通过 `kb_client.post("/api/kb/recommend")` 验证 FTS5 操作符与标点噪声零报错且正常接口往返。

```python
    # 4. 歧义消歧与否定从句
    r_pid_ctrl = kb.recommend_kbs("PID 控制器调参怎么减小超调和稳态误差", limit=4)
    assert r_pid_ctrl["recommendations"][0]["id"] == k_note
    assert all(r["id"] != k_alg for r in r_pid_ctrl["recommendations"][:2])

    r_pid_alg = kb.recommend_kbs("为什么主理想整环 PID 一定是 UFD", limit=4)
    assert r_pid_alg["recommendations"][0]["id"] == k_alg

    r_neg = kb.recommend_kbs("不是机器学习，我想学操作系统里的调度算法", limit=4)
    assert r_neg["recommendations"][0]["id"] == k_os
    assert all(r["id"] != k_ml for r in r_neg["recommendations"][:2])

    # 5. 代码堆栈粘贴识别
    r_tb = kb.recommend_kbs("Traceback (most recent call last):\n  File 'a.py', line 3\ndef foo(x=[]):\n    return x", limit=4)
    assert r_tb["source"] == "query" and r_tb["recommendations"][0]["id"] == k_py

    # 6. 全新非 CS 自定义库零硬编码泛化（含深正文术语：华法林、外消旋化、CYP450、瓦尔登）
    r_pharm = kb.recommend_kbs("华法林代谢变快和 CYP450 诱导剂有什么关系", limit=4)
    assert r_pharm["recommendations"] and r_pharm["recommendations"][0]["id"] == k_pharm

    r_chem = kb.recommend_kbs("为什么会出现外消旋化现象", limit=4)
    assert r_chem["recommendations"] and r_chem["recommendations"][0]["id"] == k_chem

    # 7. 搜索模式极端字符防护（FTS5 操作符/标点不崩溃、零误报） + API 往返
    for junk in ('"""%%%***((()))', "AND OR NOT NEAR"):
        rj = kb_client.post("/api/kb/recommend", json={"query": junk, "mode": "search"}).json()
        assert rj["recommendations"] == [], f"Search FP for {junk!r}: {rj}"

    r_api = kb_client.post("/api/kb/recommend", json={"query": "瓦尔登", "mode": "search"}).json()
    assert r_api["recommendations"] and r_api["recommendations"][0]["id"] == k_chem
```

#### 规划新增增量自动化用例（对应第 11 节未落地项）

| 用例名 | 输入 | 预期结果 |
|---|---|---|
| `test_verify_and_citations_persisted_in_message_meta` | `strictness="strict"` 会话挂载知识库发问，生成含 `[1]` 与越界 `[9]` 的回复 | SSE 推送 `citations.out_of_range == [9]` 与 `verify.claims`，结束后 `GET /api/chat/sessions/{sid}/messages` 的 `meta` 保留完整 `citations` 与 `verify` |
| `test_mobile_direct_llm_skips_allow_cloud_false_backup_docs` | 在本地备份同步包中注入 `allow_cloud: false` 知识库文档并调用 `retrieveLocalStudyContext()` 发往云端直连模型 | 直连云端上下文零包含 `allow_cloud === false` 切块原文 |
| `test_kb_recommend_session_dismiss_persists` | 前端推荐条点击某库叉号屏蔽后，清空重打同主题并打开挂载弹窗 | 同会话内该库降权或不再弹条推荐，切换新会话后自动恢复 |
| `test_rerank_api_integrated_in_context_and_search_kb` | 配置非 `mock` 的 `routes["rerank"]` 与公开和私有两库，触发 `context.build()` 与 `search_kb` | 公开片段经独立重排器排序，隐私片段走 `local_rerank_score`，云端请求体零私密原文 |
| `test_rag_30_probe_mrr_and_hallucination_regression` | 30 道覆盖高数、线代、408 与嵌入式的标准探针跑 `recommend_kbs`、`search` 与 `verify_answer` | 路由 `Hit@1 >= 93%`、检索 `MRR@5 >= 0.85`、公式保留率不低于 `97%` |

---

### 8.3 人工验收、故障注入与排查技巧

#### 桌面端与手机端核心手测步骤

在桌面视口（`1440×900` 或 `1280×800`）验收时，应依次走完六项核查：进入设置页参考资料库安装数字电路与嵌入式开发知识库，在混合检索测试框点击示例词验证 `300ms` 内返回高相关切块并附编号 `#1`；新建自定义库，分别上传合法 `.md` 与加密 `.pdf`，确认合法文件切块递增而加密 PDF 弹出明确解密提示且切块数不变；进入对话页输入抽象代数 PID 问题停顿 `500ms` 确认推荐条命中抽象代数库，并在 `200ms` 内快切另一会话确认新会话零残留旧推荐条；在讨论过 Python 的会话中输入 `我们继续` 打开参考库弹窗核对自动推荐承接 Python 主题，再在弹窗搜索框输入 `数据库` 确认未混入 Python 旧历史；挂载参考库发问待回复带 `[1]` 后点击徽标确认右侧展开高亮出处，再切换 `⊢ 只看所选资料` 问库外冷门问题确认诚实声明未覆盖；最后在笔记库新建普通笔记与 `_private` 机密笔记，回到参考资料库点击刷新确认仅新增同步普通笔记且检索机密词返回 `0` 条。

在手机视口（`390×844` 或 `360×780`）验收时，重点验证三项：在对话页输入专业词与打开参考库浮窗，确认推荐条与弹窗卡片宽度不超过 `360px` 零横向滚动条且与底部圆形功能球保持安全净空；点击回复内联 `[1]` 徽标确认检查器抽屉滑出高亮来源卡片且关闭后恢复可视高度；断开电脑后端进入手机离线态，在参考资料库确认展示手机离线可用横幅，依次跑通新建库、粘贴文本入库、检索命中、查看资料列表与阅读原文弹窗，以及点击上传 PDF 时提示需电脑解析同步，全程控制台零报错。

#### 边界与故障注入对照表

| 场景类别 | 构造方式 | 预期系统行为 |
|---|---|---|
| **空数据冷启动** | 空 SQLite 库（零库、零文档、零笔记）执行 `/api/kb/recommend`、`/api/kb/search` 与 `/api/kb/from-notes` | `recommend` 返回 `source="empty"`；`search` 返回 `fallback_mode=true` 与空结果；`from-notes` 返回 HTTP 400 可读提示 |
| **大数据量与大文件防爆** | 31 库 23641 切块并发查询；上传 `51MB` 文件或伪造头体积的 `201MB` 膨胀 DOCX | 31 库热推荐低于 `15ms`、单库检索低于 `20ms`；超限与恶意压缩包返回 HTTP 400 且内存无暴涨 |
| **断网与手机离线** | 断开外网或停止本地后端服务 | 路由与 BM25 全文完全离线可用；手机端走 IndexedDB `searchLocalKbOffline()` 兜底 |
| **未配向量、模型超时与畸形返回** | 未配真实 `embed` 或模拟 `embed` 抛 `ConnectError`、`rerank` 返回 HTTP 500、`verify` 返回非 JSON 文本 | 零写入 `mock_embed` 并走 FTS5 与 BM25 兜底登记补算队列；`_rerank` 回退 `local_rerank_score`；`verify_answer` 回退 `heuristic_verify`，全程零 500 崩溃 |
| **并发写与跨端竞争** | 并发执行文档入库、`/api/kb/refresh` 与对话只读检索 | SQLite WAL、`busy_timeout=5000` 与 `db.tx()` 嵌套保存点防锁库 |
| **隐私双锁与 SSRF 防护** | 设单库 `allow_cloud=False` 或开启 `airgapped_offline=True`；将重排器地址指向 `169.254.169.254` 或私网 IP | `allow_cloud=False` 仅隔离该库出云与非本地备份同步；`airgapped_offline=True` 切断全站云端外发；SSRF 地址由 `net_guard` 立即拒连并记脱敏 `traces` |
| **中、英、日三语切换** | 回复语种依次切换为 `zh`、`en` 与 `ja` 并以 `strict` 模式提问 | 注入对应语种严格度指令，英文与日文查询可召回中文教材切块并以目标语种附 `[n]` 回答 |
| **减少动态效果** | 系统开启 `prefers-reduced-motion: reduce` 后开关推荐条、参考库浮窗与来源抽屉 | 控件即时显隐无弹性位移闪烁，焦点与滚动定位正常 |

#### 现场排查与调试技巧

当选库不准、检索漏命中或引用定位异常时，可从接口直测、只读 SQLite 诊断与浏览器 DevTools 三层排查。首先，在运行期访问 `/docs` 展开 `kb` 分组，直接对比 `/api/kb/recommend` 在 `mode="recommend"` 与 `"search"` 下的 `source`、`score`、`reason` 与 `matched_terms`，或调用 `/api/kb/search` 切换 `rerank` 对比 `rrf_score` 与 `rerank_backend`，亦可在 `/api/kb/chunks/{chunk_id}` 与 `/api/kb/verify` 上单步验证切块与核查算法。其次，使用只读 URI 方式连接 SQLite（绝不影响运行库）快速核对库、文档、切块总量与最近重排、核查、嵌入轨迹耗时：

```powershell
backend\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('file:backend/data/kw.sqlite?mode=ro', uri=True); print('kbs/docs/chunks:', c.execute('SELECT (SELECT COUNT(*) FROM knowledge_bases),(SELECT COUNT(*) FROM documents),(SELECT COUNT(*) FROM chunks)').fetchone()); print('recent_traces:', c.execute(\"SELECT name, model_id, latency_ms, error FROM traces WHERE name IN ('rerank','verify','embed','contextualize') ORDER BY created DESC LIMIT 10\").fetchall())"
```

在浏览器侧，打开 Network 面板过滤 `/api/kb/recommend` 检查请求体是否携带真实 `session_id`（确认非 `null` 或 `local-*`）及响应 `score` 是否达到 `6.5` 展示门槛，并查看 SSE 流中的 `sources`、`citations` 与 `verify` 原始载荷；排查切会话竞态时可在 `chat_summary_kb_panel.js` 的 `scheduleDraftKbRecommend` 回调处打断点核对 `liveSlotSid === curSid`；手机离线态则在 Application 面板的 IndexedDB 中检查 `latest` 同步包里的 `kbs` 与 `kb_docs` 计数。构造复现数据时可复用 [test_rag.py](../../backend/tests/test_rag.py) 中的 `make_docx()` 内存生成夹具与自定义非计算机学科微库，并始终配合临时 `KW_DATA` 目录避免污染正式库。

---

## 9. 参考项目与借鉴思路

下表汇总本方案在上下文化检索、图谱多跳选库、联邦集合选择、倒数排名融合、跨语言重排、轻量向量索引与交互式溯源方面借鉴的 8 项公开资料，全部链接均已核实可访问。

| 名称 | 类型 | 验证链接 | 具体借鉴点 | 对应本方案章节 |
|---|---|---|---|---|
| **Anthropic Contextual Retrieval** | 官方技术文档 | https://www.anthropic.com/news/contextual-retrieval | 上下文化切块、BM25、向量 RRF 与重排组合架构，将长文档检索失败率降低 49% 至 67%，直接启发本方案 `contextual` 并发前缀生成与混合重排管线 | 3.2、3.4、3.5 |
| **OSU-NLP-Group / HippoRAG** | 开源项目 | https://github.com/OSU-NLP-Group/HippoRAG | 利用知识图谱实体种子加 Personalized PageRank 扩散实现零 Token 多跳关联聚合，直接启发 Stage 1 通道 2 的 `_graph_ppr_router_scores` 与 C++17 PPR 加速 | 3.3 |
| **Shokouhi CRCS（ECIR 2007）** | 标准论文 | https://doi.org/10.1007/978-3-540-71496-5_17 | 联邦检索中心排序集合选择，以指数秩衰减 `exp(-beta * rank)` 与集合规模归一化解决大库碾压小库问题，对应 Stage 2 `_crcs_fts_router_scores` | 3.3 |
| **Cormack, Clarke & Büttcher RRF（SIGIR 2009）** | 标准论文 | https://doi.org/10.1145/1571941.1572114 | 倒数排名融合 `1 / (k + r)`，无需对齐 BM25 与余弦相似度量纲即可稳健合并多路召回结果，对应 `util.rrf(..., k=60)` | 3.4 |
| **FlagOpen FlagEmbedding（BGE Reranker）** | 开源项目 | https://github.com/FlagOpen/FlagEmbedding | 中英多语言 Cross-Encoder 重排标杆模型族与统一 `/rerank` 接口范式，对应 `routes["rerank"]` 与 `LLM.rerank()` 适配 | 3.5 |
| **asg017 / sqlite-vec** | 开源项目 | https://github.com/asg017/sqlite-vec | 单文件纯 C 零依赖 SQLite 向量检索扩展（`vec0` 虚拟表），支持事务化增删与多维隔离，作为大库演进替代全量内存 NumPy 扫描的候选方案 | 3.8 |
| **Google NotebookLM** | 标杆产品 | https://notebook.google.com | 多来源资料库按需勾选挂载、内联数字徽标 `[n]` 点击联动原文高亮摘录及资料未覆盖诚实提示的交互心智标杆 | 3.6、第 4 节 |
| **ChunkViz** | 动画与交互站 | https://github.com/gkamradt/ChunkViz 与 https://chunkviz.up.railway.app/ | 交互式文本切块与重叠边界可视化演示工具，可直观评估不同 `chunk_size` 与 `overlap` 对公式与段落截断的影响 | 3.2、第 6 节、8.3 |

---

## 10. 历史问题与踩坑复盘

本模块完整问题明细与跨模块关联索引见 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md)，其中直接归属本专项共 9 条（`KW-065` 至 `KW-073`），强关联跨模块 6 条：

| 问题编号 | 归属与状态 | 核心问题摘要 | 沉淀教训与长效防线 |
|---|---|---|---|
| [`KW-065`](./21_项目问题与错误全量汇总.md) | `07` 部分修复 | 无外部库时检索静默空白；早期教材漏科、下载遇 403、404 或损坏 PDF 与 3 份跨库重复 | 空库强制走笔记与 V6 记忆回退并引导建库；批量建库脚本内置 PDF 魔数页数校验、多镜像重试与 SHA-256 跨库去重 |
| [`KW-066`](./21_项目问题与错误全量汇总.md) | `07` 已修复 | 早期引文核查比例偏离与混合多文件上传契约断言失败 | 固化混合格式上传合法入 `documents`、异常入 `errors` 契约与离线核查单测 |
| [`KW-067`](./21_项目问题与错误全量汇总.md) | `07` 已修复 | 分块丢尾、二字医学词与 `C++`、`.NET` 丢失、加密 PDF 未拦截及头部硬截断切丢 `15.3%` 公式 | `chunk_text` 增 `has_new` 保尾、分词保留符号词与短词 LIKE 兜底、`ingest` 拦加密 PDF、全链路统一采用 `excerpt_around_query()` 居中抽窗（丢词率降至 `2.4%`） |
| [`KW-068`](./21_项目问题与错误全量汇总.md) | `07` 已修复 | 2026-12-10 体检记录到对话侧发 `GET /api/kb/search` 报 404（早期仅注册 `POST`） | `api/kb.py` 同时注册 `GET` 与 `POST /api/kb/search` 零 404 对齐（工单 07），且 `scripts/preflight.py` `Layer 3D` 自动巡检 305 条路由与 HTTP 方法防回退 |
| [`KW-069`](./21_项目问题与错误全量汇总.md) | `07` 已修复 | 智能自动推荐多轮失准：旧会话污染、续聊全败、`mock_embed` 假质心致 `85.7%` 误报与 6 类误判 | 彻底分流 `search` 与 `recommend`，上线 S7 零 Token 级联快融合并下沉为深模块 `rag/recommender.py`（停用伪向量质心、隔离助手回复、PID 消歧、C++17 PPR 与惰性 CRCS），112 用例实测 `Hit@1 98.3%`、`FPR 0%` |
| [`KW-070`](./21_项目问题与错误全量汇总.md) | `07` 部分修复 | `goals.status` 列名错写 SQL 静默吞错、`_CENTROID_CACHE` 缺 `db_path`、切会话竞态与未接入回合内自动检索 | 已修 `WHERE active=1`、补 `db_path` 签名、`update_kb` 与 `delete_kb` 自动清路由缓存及前端补齐 `liveSlotSid === curSid` 校验；仅剩可选回合内自动只读检索 |
| [`KW-071`](./21_项目问题与错误全量汇总.md) | `07` 部分修复 | 推荐弹窗刷新漏同步来源标签、草稿推荐漏传 `session_id`、点叉屏蔽同会话复推 | 双端网页资产前两项已同步收口（`Layer 3B` 零漂移）；仅剩会话级推荐屏蔽持久化 |
| [`KW-072`](./21_项目问题与错误全量汇总.md) | `07` 已修复 | 参考库缺手动刷新入口、手机离线缺 `chunk_count` 与检索、阅读、CRUD 报错 | 新增 `POST /api/kb/refresh` 与全套手机离线参考库 CRUD、检索及阅读原文能力（离线桥接已拆分至 `offline_api.js`） |
| [`KW-073`](./21_项目问题与错误全量汇总.md) | `07` 已修复 | 缺独立 Cross-Encoder 重排路由与隐私态高质量本地重排 | 上线 `routes["rerank"]`、`LLM.rerank()`（统一走 `net_guard` SSRF 防护）与四维 `local_rerank_score()` 三级回退 |
| [`KW-016`](./21_项目问题与错误全量汇总.md) 与 [`KW-059`](./21_项目问题与错误全量汇总.md) | `01` 与 `06` 部分修复 | 点击 `[1]` 溯源偶发被逻辑链面板锁死；记忆归因弹窗曾错取 RAG 片段 | 引用点击显式解除逻辑链锁定；严格区分记忆归因与 RAG `sources` 数据槽 |
| [`KW-062`](./21_项目问题与错误全量汇总.md) 与 [`KW-064`](./21_项目问题与错误全量汇总.md) | `06` 已修复 | 次轮动态上下文去重曾误清空 `<sources>`；日常轻问答默认串行 `ai_filter` 与 `ai_compress` 拖慢首字 | 补全 `cache_scope`（含 `strict_mode`、`deep_reading` 与 `private_vault_enabled`），且 `seed.DEFAULT_SETTINGS` 已切换为日常零额外大模型极速默认档位并配 `#kbDeepReadingToggle` |
| [`KW-144`](./21_项目问题与错误全量汇总.md) 与 [`KW-167`](./21_项目问题与错误全量汇总.md) | `17` 与 `20` 已修复 | `frontend/` 与 `mobile/www/` 资产漂移；早期 `allow_cloud=False` 与 `_private` 存在绕过 | `scripts/preflight.py` `Layer 3B` 强制 179 份双端资产哈希一致；双隐私锁与 `sync/bundle.py`、`sync/merge.py` `allow_cloud` 隔离保真已收口 |

---

## 11. 计划与实码差异及后续待办

### 11.1 已收口落地项汇总（2026-12-14 核验闭环）

| 收口主题 | 落地代码与门禁证据 | 状态 |
|---|---|---|
| **零 `mock_embed` 伪向量写入、自动清理与防饥饿后台补算队列（工单 07）** | [kb.py:310-715](../../backend/app/rag/kb.py#L310-L715)、[store.py:1503-1545](../../backend/app/vault/store.py#L1503-L1545)、[api/kb.py:77-86](../../backend/app/api/kb.py#L77-L86)（`GET /api/kb/embed-status` 与 `POST /api/kb/embed-backfill`）、[studio_view.js:3391-3443](../../frontend/js/studio_view.js#L3391-L3443) `#kwKbEmbedStatusBanner`；覆盖 `chunks`、`note_embeddings`、`memory_items` 与 `concepts` 四表（`test_clean_rag_and_v6_memory.py` 10 项全通） | `[已落地]` |
| **日常问答零额外大模型极速默认档位与显式精读开关（工单 07 与 `KW-064`）** | [seed.py:13-15,249-250](../../backend/app/harness/seed.py#L13-L15)（默认关闭 `ai_filter`、`ai_compress` 与 `deep_reading` 加老库迁移）、[context.py:358-375,577-666](../../backend/app/harness/context.py#L358-L375)、[chat_summary_kb_panel.js:467-532](../../frontend/js/chat_summary_kb_panel.js#L467-L532) `#kbDeepReadingToggle` | `[已落地]` |
| **零 Token 路由下沉为深模块与元数据缓存自动失效（架构深化 C7）** | [recommender.py](../../backend/app/rag/recommender.py) 独立成模块（`kb.py:1166-1174` 兼容重导出）；`kb.update_kb()`（[kb.py:232](../../backend/app/rag/kb.py#L232)）与 `kb.delete_kb()`（[kb.py:244](../../backend/app/rag/kb.py#L244)）自动调用 `invalidate_router_cache()` | `[已落地]` |
| **隐私双锁拆解与同步通道 `allow_cloud=False` 隔离保真（工单 05）** | [config.py:144-155](../../backend/app/config.py#L144-L155) 拆分 `private_vault_enabled` 与 `airgapped_offline`；[sync/bundle.py:168-181](../../backend/app/sync/bundle.py#L168-L181) 非本地备份自动排除 `allow_cloud=False`；[sync/merge.py:904,1091](../../backend/app/sync/merge.py#L904) 保留原值 | `[已落地]` |
| **公开网页与 PDF 抽取 100% 经 `study_drafts` 草稿箱确认（工单 08 与 12）** | [public_extractor.py](../../backend/app/store/public_extractor.py) 与 [drafts.py](../../backend/app/learn/drafts.py) 强制 `net_guard.safe_request(allow_lan=False)`、防登录验证码付费墙绕过且确认前 `formal_writes == 0` | `[已落地]` |
| **`GET` 与 `POST /api/kb/search` 零 404、前端 SSE 契约修复与双端零漂移门禁** | [api/kb.py:180-202](../../backend/app/api/kb.py#L180-L202) 双方法对齐；[chat_view.js:4975-4995](../../frontend/js/chat_view.js#L4975-L4995) 修复 `out_of_range`、布尔 `missing` 与 `supported_ratio` 消费；[scripts/preflight.py](../../scripts/preflight.py) `Layer 3B`、`3D` 与 `3I` 全面生效 | `[已落地]` |
| **知识库与个人知识网解耦及安全防爆加固（工单 09 与安全审计 1、2）** | `catalog.py` 与 `/api/kb/refresh`（`graph_synced=0`）不再强灌未学教材节点；`ingest.py:223-231` 流式防伪造体积 DOCX ZIP 炸弹；`api/kb.py` 空库回退严格限定 V6 记忆（`strategy='v6'`） | `[已落地]` |

### 11.2 跨文档口径对齐记录

本文第 6 节可调参数已与 [19_全站可调参数总字典与场景调优手册.md](./19_全站可调参数总字典与场景调优手册.md) 保持一致，第 10 节问题台账状态已与 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md) 同步，轻量化零伪向量策略（[ADR 0005](../adr/0005-dual-track-quota-and-background-local-model-lock.md)）及公开网页与 PDF 草稿箱确认边界（[ADR 0007](../adr/0007-compliant-media-store-and-drafts-staging-gate.md)）均与顶层架构治理文档对齐。

### 11.3 剩余待办清单（仅保留真实未落地项）

| 优先级 | 编号 | 待办事项 | 涉及代码位置 | 可测量验收标准 |
|---|---|---|---|---|
| **P1** | `P1-1` | **前端暴露单库属性与手机本地备份防御过滤**：在建库弹窗与卡片设置区露出 `allow_cloud`（仅本地徽标）日常开关及折叠进阶选项（`contextual` 与 `chunk_size`）；同时在 `mobile_direct_llm.js:1325-1344` 增加显式 `allow_cloud === false` 跳过防御，防止本地备份包导入手机后误入云端直连上下文 | [studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)、[mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js) | 桌面与手机端均可在界面切换单库 `allow_cloud=False` 并刷新持久化；本地备份包测试中手机直连云模型请求体零包含 `allow_cloud === false` 片段 |
| **P1** | `P1-2` | **事后核查与引用报告持久化至 `messages.meta` 并落地逐条断言展示**：在 `agent.py:2547` 将 `citations` 与 `verify` 一并写入 `messages.meta`；在前端消息底部与右侧参考来源面板渲染 `supported_ratio` 与逐条断言核查状态（含无依据句高亮与双栏 `KW-016` 回归校验） | [agent.py](../../backend/app/harness/agent.py)、[chat_inspector_panel.js](../../frontend/js/chat_inspector_panel.js)、[chat_view.js](../../frontend/js/chat_view.js) | `strict` 模式下回答生成后展示核查通过率与逐条依据，刷新页面后核查结果完整保留 |
| **P1** | `P1-3` | **主对话 `context.py` 与 `search_kb` 按需接入独立 `routes["rerank"]` Cross-Encoder API**：当用户显式配置非 `mock` 的独立重排路由时，在 `context.py` 与 `tools.py:search_kb` 接入 `rerank_documents()`，继续对 `allow_cloud=False` 片段保持 `local_rerank_score` 隔离 | [context.py](../../backend/app/harness/context.py)、[tools.py](../../backend/app/harness/tools.py)、[kb.py](../../backend/app/rag/kb.py) | `test_rerank_api_integrated_in_context_and_search_kb` 验证公开片段走 Cross-Encoder 重排、隐私片段零外发 |
| **P1** | `P1-4` | **会话级推荐屏蔽持久化与可选回合内自动只读检索（`KW-070`、`KW-071`）**：将推荐条点叉屏蔽的库 ID 由内存槽位标志升级为会话级屏蔽集合（同会话不再复推，新会话恢复）；新增默认关闭的可选开关以按高置信推荐执行单轮自动只读检索 | [chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js)、[api/chat.py](../../backend/app/api/chat.py) | 点叉后同会话重输同主题零复弹，新会话恢复；开启自动只读开关后不改动手动 `kb_ids` 即可当轮检索高置信库 |
| **P2** | `P2-1` | **扫描版 PDF 本地轻量 OCR 与 `.pptx` 讲义抽取支持（Phase 5+）**：在 `ingest.py` 接入可选本地 RapidOCR 应对纯图片影印教材，并扩展 `.pptx` 幻灯片文本与备注抽取 | [ingest.py](../../backend/app/rag/ingest.py) | 10 页纯图片扫描 PDF 与标准 `.pptx` 讲义入库后均可命中关键词 Top 3 |
| **P2** | `P2-2` | **超大规模向量索引向 `sqlite-vec` 演进与版本化 30 至 50 题 RAG 评测基准（Phase 5+）**：面向 10 万以上切块评估并落地 `sqlite-vec`（`vec0` 虚拟表）按嵌入维度事务化存储；建设覆盖数学、计算机与嵌入式的标准检索与核查探针集固化进回归门禁 | [kb.py](../../backend/app/rag/kb.py)、[db.py](../../backend/app/db.py) | 10 万切块基线向量检索耗时低于 `40ms`，基准集 MRR@5 与事实核查准确率产出版本化趋势报表 |
