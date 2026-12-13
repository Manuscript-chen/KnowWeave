# 专项子方案 07：知识库选择、零 Token 路由与可信 RAG 设计

| 文档属性 | 内容说明 |
|---|---|
| **隶属总框架** | [知络总架构与板块规划书](../总架构与板块规划书.md)（v6.0） |
| **分工定位** | 负责多知识库全生命周期管理、轻量化无伪向量冷启动（纯本地 FTS5/BM25 兜底 + 后台安全补算队列）、多格式文档与公共网页/PDF 文献参考箱经草稿箱溯源入库、零 Token 两阶段级联自动选库路由（S7 级联快融合）、日常极速零额外 LLM 直排检索（vs 精读按需精筛压缩）、三路混合检索、三级隐私感知语义重排、三档引用严格度与事后断言核查，以及移动端离线参考库检索 |
| **当前状态** | `[部分落地]`（核心入库、S7 零 Token 路由、RRF 混合检索、三级重排与核查引擎已通过回归；轻量化冷启动停用 `mock_embed` 写入 `note_embeddings`/`chunks` 与后台补算队列、日常问答零额外 LLM 极速默认档位、`allow_cloud=False` 与 `airgapped_offline_mode` 双开关解耦、同步端与手机直连 `allow_cloud=False` 硬拦截、公开网页/PDF 文献参考箱接入草稿箱门禁、前端单库编辑与核查持久化待收口，详见第 11 节） |
| **核心代码范围** | [kb.py](../../backend/app/rag/kb.py)、[ingest.py](../../backend/app/rag/ingest.py)、[verify.py](../../backend/app/rag/verify.py)、[catalog.py](../../backend/app/rag/catalog.py)、[api/kb.py](../../backend/app/api/kb.py)、[store.py](../../backend/app/vault/store.py)、[catalog_store.py](../../backend/app/store/catalog_store.py)、[registry.py](../../backend/app/providers/registry.py)、[mock.py](../../backend/app/providers/mock.py)、[context.py](../../backend/app/harness/context.py)、[api/sync.py](../../backend/app/api/sync.py)、[chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js)、[sync_manager.js](../../frontend/js/sync_manager.js)、[mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js) |
| **最后核验日期** | 2026-12-13（基于 2026-12-12 后端全量 `pytest -q` 210/210 通过基线、实测 31 库 / 199 篇文档 / 23,641 切块快照，以及 2026-12-13 v6.0 公开版需求与 ADR 0005/0007 全面校准） |
| **关联子方案** | [02 笔记内核](./02_笔记内核与Obsidian兼容设计.md)、[03 知识网图谱](./03_知识网图谱与双证据真相源设计.md)、[05 资料商城](./05_资料商城与开放内容包生态设计.md)、[06 记忆与上下文](./06_记忆系统与上下文工程设计.md)、[08 联网搜索与抓取](./08_联网搜索与网页内容抓取引擎设计.md)、[09 模型路由与预算](./09_模型服务、任务路由与Token预算控制设计.md)、[10 Agent Harness](./10_Agent_Harness工程内核与项目实战设计.md)、[18 跨设备同步](./18_跨设备加密同步与备份还原设计.md)、[19 全站参数字典](./19_全站可调参数总字典与场景调优手册.md)、[20 安全隐私与质量门禁](./20_安全隐私纵深、测试评测与工程质量门禁设计.md) |

---

## 1. 目标与验收效果

**一句话目标**：在数十套跨学科教材、公开文献参考箱与个人笔记并存的本地知识库规模下，实现「安装包轻量化冷启动与零伪向量污染、日常问答极速零额外小模型直排、零 Token 毫秒级选库、内容隔离与纯断网正交分治、回答逐句可点击溯源与草稿箱人工确认入库」的可信检索增强底座。

可测量的最终验收效果：

1. **轻量化安装包冷启动与零伪向量污染（ADR 0005）**：公开安装包保持轻量体积（不捆绑数百 MB 本地向量模型权重）；在未配置真实 Embedding 模型或发生瞬时嵌入失败时，停用向 `note_embeddings` 与 `chunks` 写入 `mock_embed` 256 维伪向量，改由零体积纯本地 FTS5（trigram）/ BM25 + 短词 LIKE 关键词检索稳定兜底，待接入云端或主动启用本地嵌入模型后进入后台安全补算队列。
2. **零 Token 自动选库路由与日常极速检索档位**：在 31–32 个多学科知识库、约 2.36 万切块规模下，选库路由全程零 LLM Token 消耗（热查询均值 ≤ 10ms，2026-12-12 实测 `4.40ms`，112 道评测集 `Hit@1 ≥ 95%`、`Hit@3 = 100%`、`FPR = 0%`）；`chat` / `tutor` / `quiz` 日常问答默认走零额外 LLM 开销的极速检索档位（BM25 + 真实向量 RRF + 轻重排，检索构建 `< 50ms`），并与耗时增加 1–2s 的深度精读（`reading` 或手动启用 `ai_filter`/`ai_compress`）清晰区隔。
3. **单库混合检索与滑窗证据保真**：BM25（FTS5 trigram + 短词 LIKE）+ 真实向量余弦（C++17 批量加速，已配置时启用）+ 本地笔记三路 `RRF(k=60)` 融合，单库锁定检索耗时 ≤ 20ms（2026-12-12 实测 `5.40ms`，全 31 库热页缓存 `105–229ms`）；长切块经 `excerpt_around_query()` 按查询词居中抽窗，公式与核心词切丢率 ≤ 3%（实测由 15.3% 降至 2.4%）。
4. **私有库隔离、纯断网双控与草稿箱溯源门禁**：单库 `allow_cloud=False` 内容隔离与全局 `airgapped_offline_mode` 纯断网正交分治；`allow_cloud=False` 知识库在上下文化入库、向量补算、语义重排、精筛压缩、主对话、`search_kb` 及跨端云同步/手机直连云模型全链路保持零外发；通过公开教育网页或公开 PDF 文献参考箱抽取的知识条目先停靠 `drafts` 草稿箱并保留来源 URL 与许可证署名，经用户确认后方正式写入个人仓库。
5. **可信引用核查与双端一致**：三档引用严格度（`strict` / `balanced` / `free`）在中/英/日三语对话中完整生效；点击 `[n]` 直达高亮出处切块；`strict` 或 `verify_answers` 自动运行核查并持久化展示；桌面 `1280×800` 与手机 `360×780` 离线可用且 `frontend/` 与 `mobile/www/` 资产哈希完全一致。

---

## 2. 子架构与数据流

```mermaid
flowchart TB
    subgraph Ingest["轻量化入库、草稿溯源与向量安全补算管线 (ingest.py + kb.py + catalog.py)"]
        DOC["支持 9 种本地格式 + 公开网页/PDF 文献参考箱 (先入 drafts 草稿箱确认溯源)"]
        CHK["格式校验（50MB 上限 / 加密 PDF / DOCX 200MB 防炸弹）+ chunk_text 保尾切块"]
        CTX["可选上下文化 (allow_cloud 门控) + 真实向量嵌入 (未配或瞬时失败走纯 BM25 并入后台补算队列)"]
        DB["SQLite: knowledge_bases / documents / chunks / chunks_fts + 联动 sync_kb_to_graph"]
    end

    subgraph Route["零 Token 两阶段级联路由（POST /api/kb/recommend）"]
        GATE["前置门控: 续聊识别 / 剥套话 / 清洗否定从句 / 代码堆栈 / 多义词消歧"]
        S1["Stage 1（热查询 < 10ms）: BM25F 字段打分 + C++17 PPR 图谱聚合 + 语料 IDF 稀疏向量"]
        S2["Stage 2（惰性触发）: 置信不足或 search 模式触发规模归一化 CRCS FTS5 正文验证"]
        FUSE["多通道共识加权 + 接地证据门控 + 绝对/相对阈值截断"]
    end

    subgraph Retrieve["混合检索、极速/精读分档重排与可信核查（kb.py + context.py + verify.py）"]
        RRF["BM25 (FTS5 trigram + LIKE) + 真实向量余弦 (已配时) + 笔记三路 RRF (k=60)"]
        RR{"allow_cloud 内容隔离与 airgapped_offline_mode 纯断网双闸门"}
        RR1["级 1: 独立 Cross-Encoder API（routes rerank）"]
        RR2["级 2: LLM 精筛/打分（仅 reading 精读或显式开启时启用）"]
        RR3["级 3: 日常极速本地重排（local_rerank_score · 0 额外 LLM）"]
        CTXE["上下文装配: excerpt_around_query 居中窗 + L4 严格度提示 + 证据槽位"]
        VER["事后核查: citation_check 规则检查 + verify_answer 逐断言比对"]
    end

    DOC --> CHK --> CTX --> DB
    GATE --> S1
    S1 -->|"置信度不足或 search 模式"| S2
    S1 --> FUSE
    S2 --> FUSE
    FUSE -->|"推荐或挂载 kb_ids"| RRF
    DB --> RRF --> RR
    RR -->|"允许上云且配置 rerank"| RR1 --> CTXE
    RR -->|"允许上云且精读开启 ai_filter"| RR2 --> CTXE
    RR -->|"日常极速档 / 本地隐私 / 纯断网回退"| RR3 --> CTXE
    CTXE --> VER
```

架构说明：

1. **轻量化存储与无伪向量索引层**：所有知识库元数据、文档、切块、真实向量（float32 小端 BLOB）与全文倒排表统一存储在 SQLite（`knowledge_bases` / `documents` / `chunks` / `chunks_fts`），入库与刷新同步触发 [auto_link.py](../../backend/app/graph/auto_link.py) 接入知识网。公开安装包保持轻量不内嵌大型向量模型，未配真实 Embedding 或瞬时失败时仅写 FTS5 全文并登记后台安全补算队列（停用向 `chunks` / `note_embeddings` 写入 `mock_embed` 256 维伪向量）；公开网页或 PDF 文献参考箱抽取条目均先经 `drafts` 草稿箱保留来源 URL 与许可证署名，由用户确认后正式入库。
2. **零 Token 路由层**：`recommend_kbs()` 在内存中维护按数据库签名自动失效的路由索引 `_CENTROID_CACHE`，结合会话状态（主题、Logic DAG 命题、上下文种子、去噪历史）实现常态 5ms 级路由，仅在弱命中或显式搜索时惰性回查 CRCS FTS5 正文。
3. **日常极速档位与隐私双闸门**：`kb.search()` 融合 BM25、已配置真实维度向量的 C++17 批量余弦检索与笔记检索；日常问答默认采用零额外小模型开销的 `local_rerank_score`（或独立轻量 `routes["rerank"]`）毫秒直排，而在深度精读（`reading`）或手动启用精筛压缩时明示耗时增量走 `filter` LLM；全程受单库 `allow_cloud` 内容隔离与全局 `airgapped_offline_mode` 纯断网开关双重门控。
4. **对话消费与可信核查层**：[context.py](../../backend/app/harness/context.py) 与 [tools.py](../../backend/app/harness/tools.py) 消费挂载知识库产出编号 `[n]` 证据，[prompts.py](../../backend/app/harness/prompts.py) 按 L4 严格度约束生成，回合结束后由 [hooks.py](../../backend/app/harness/hooks.py) 与 [agent.py](../../backend/app/harness/agent.py) 执行引用与断言核查。

---

## 3. 功能规格与情节流程

### 3.1 知识库全生命周期管理、官方精选库与手动刷新 `[部分落地]`

目的：为用户提供统一的参考资料库建库、官方学科起步包安装、个人笔记一键转库、手动刷新同步与清理能力。

- 触发：
  - 入口 A：「设置 → 参考资料库」面板（[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js) `renderKB`），提供「刷新」「去资料商城下载开放讲义」「安装全部官方库」「从笔记建库」「+ 新建知识库」及每张库卡片上的「查看资料列表」「在脉络中查看」「删除」按钮。
  - 入口 B：对话输入工具栏「参考库」弹窗顶部刷新图标（[chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js) `openKbMountPopover`）与底部「管理与上传知识库」按钮。
  - 入口 C：资料商城安装知识库后点击「去使用」带 `targetId` 跳转聚焦对应库卡片。
- 流程：
  1. **读取列表与精选目录**：前端并发调用 `GET /api/kb` 与 `GET /api/kb/catalog`（手机离线态跳过目录请求），后端 [api/kb.py](../../backend/app/api/kb.py) 调 `kb.list_kbs()`（含 `doc_count` / `chunk_count` 子查询）与 `catalog.list_catalog()`（返回 4 套内置精选库：`kb_embedded`、`kb_ds_algo`、`kb_math`、`kb_code_sql`，每套 3 篇共 12 篇）。
  2. **新建/修改/删除知识库**：前端弹窗收集名称与简介调用 `POST /api/kb`（后端支持 `name` / `description` / `allow_cloud` / `contextual` / `chunk_size`，校验名称 1–100 字、`chunk_size` 100–4000）；更新走 `PUT /api/kb/{kb_id}`（白名单 `KB_FIELDS`）；删除走 `DELETE /api/kb/{kb_id}`，在单事务中级联删除 `chunks_fts`、`chunks`、`documents` 与 `knowledge_bases`。
  3. **一键安装官方精选库**：调用 `POST /api/kb/catalog/install`（`catalog_id` 为单项 ID 或 `"all"`），[catalog.py](../../backend/app/rag/catalog.py) 按库名复用或新建库（`chunk_size=620`、`allow_cloud=True`、`contextual=False`），按文档标题去重调用 `kb.add_document()`，完成后调 `sync_kb_to_graph(kb_id)` 写入知识脉络。
  4. **从笔记库一键建库**：点击「从笔记建库」调用 `POST /api/kb/from-notes`，读取 `vault.store.list_notes()`，跳过 `_memories/`、`_inbox/` 与 `store.is_private_path()` 命中的私密路径，按名称复用或新建「我的笔记知识库」，增量导入未收录标题并联动知识网。
  5. **手动刷新参考库**：点击「刷新」调用 `POST /api/kb/refresh`（[api/kb.py](../../backend/app/api/kb.py) L176–229），自动向「我的笔记知识库」补同步新增公开笔记、遍历各库执行 `sync_kb_to_graph()`、调用 `context.invalidate_all()` 清理对话检索缓存，并返回汇总 `{ok, kbs, kb_count, doc_count, chunk_count, notes_synced, graph_synced, refreshed_at}`。
- 用户可见效果：
  - 点击「刷新」时按钮临时置灰防连点，约 0.3–1.5s 后弹出提示「参考库已刷新：N 个库 · M 篇文档（新增同步 K 篇笔记）」，列表统计数字与对话参考库弹窗同步更新。
  - 从资料商城点「去使用」进入时，目标知识库卡片自动平滑滚动居中，呈现强调色边框与「当前定位」标签，并在卡片下方原地展开前 8 篇文档清单。
  - 笔记库为空时点击「从笔记建库」，后端返回 HTTP 400，前端提示「笔记库当前为空，请先新建或导入笔记」。
  - 缺口说明：当前建库弹窗与卡片设置区尚未露出 `allow_cloud`、`contextual`、`chunk_size` 控件（仅后端 API 支持），且 `update_kb()` 改名后需补充调用 `kb.invalidate_router_cache()`，待按第 11 节 P0/P1 补齐。
- 数据写回：SQLite 表 `knowledge_bases`、`documents`、`chunks`、`chunks_fts`；联动表 `concepts`、`concept_links`；清理内存缓存 `context._CACHE` 与 `context._DELIVERED`。
- 验收标准：
  - 建库 → 安装 1 套官方精选库 → 从笔记建库 → 新增 1 篇非私密笔记后点击「刷新」，`notes_synced ≥ 1` 且 `_private` 笔记入库数为 `0`；
  - 删除文档或知识库后对应 `chunks` 与 `chunks_fts` 残留记录数为 `0`；
  - 补齐单库编辑项后，用户可在 UI 切换 `allow_cloud=False`、`contextual=True` 与 `chunk_size`，刷新页面后状态持久化。

---

### 3.2 多格式文档入库、保尾切块与上下文化嵌入 `[已落地]`

目的：将本地多格式课程教材与讲义安全抽取、保尾切块并建立全文与向量双索引，兼顾长教材上下文完整性与隐私隔离。

- 触发：
  - 「设置 → 参考资料库」卡片点击「上传 PDF/DOCX/MD」选择单/多文件，或点击「粘贴文本入库」提交标题与正文；
  - 后端调用 `POST /api/kb/{kb_id}/documents`（支持 `multipart/form-data` 与 `application/json` 两种载荷）。
- 流程：
  1. **入口接收与防爆校验**：[api/kb.py](../../backend/app/api/kb.py) L273–336 校验 `kb_id` 存在；`multipart` 读取 `file` 或 `files` 字段，流式限读 `MAX_BYTES + 1`（上限 `50MB`），对单文件直接返回文档对象（失败返回 HTTP 400），对多文件逐个容错返回 `{documents, errors}`。
  2. **多格式文本抽取**：[ingest.py](../../backend/app/rag/ingest.py) `extract_text()` 校验扩展名白名单 `SUPPORTED_EXTS`（9 种扩展名：`.md`、`.markdown`、`.txt`、`.html`、`.htm`、`.pdf`、`.docx`、`.csv`、`.json`）：
     - `.pdf`：用 `pypdf.PdfReader` 检测 `is_encrypted`（尝试空密码解密失败即抛出可读错误），逐页提取并返回 `page` 1 基页码；
     - `.docx`：检查 `word/document.xml` 解压大小 ≤ `MAX_DOCX_XML`（`200MB` 防 ZIP 炸弹），将标题样式还原为 Markdown `#` 层级；
     - `.md`/`.txt`/`.html`/`.csv`/`.json`：按 `utf-16(BOM) → utf-8-sig → gb18030 → latin-1` 解码，HTML 去 `script/style/svg` 保留块级分段，CSV 转「列: 值 | 列: 值」，JSON 深度限 30 层展平。
  3. **保尾切块**：[kb.py](../../backend/app/rag/kb.py) L338–345 按库属性 `size = kb["chunk_size"]`（默认 `600` tok）与 `overlap = min(80, size // 5)` 逐页调用 [util.py](../../backend/app/util.py) `chunk_text()`，按段落与句末标点切分，并用 `has_new` 标记确保文档尾部残块完整保留。
  4. **可选 Anthropic 上下文化**：当 `kb["contextual"] == True` 时调用 `_contextualize()`，读取 `llm_for("filter")`；若 `allow_cloud=False` 且模型为云端，直接跳过并返回状态 `"skipped_no_cloud"`；否则以 `CONTEXT_CONCURRENCY = 4` 并发，为每块生成不超过 60 字的全文定位前缀（输入全文上限 `CONTEXT_DOC_TOKENS = 6000` tok，单块失败记告警继续入库）。
  5. **隐私感知与无伪向量嵌入（现状与 ADR 0005 目标态）**：当前实码 `_embed_for_kb()`（`kb.py:297-306`）与 `store.semantic_search()`（`store.py:1170-1196`）在 `allow_cloud=False` 或 `embed_texts()` 异常时会回退写入 `mock_embed` 256 维伪向量；按 **ADR 0005** 校准目标态，发布安装包保持轻量化不内置重型本地向量模型，未配置真实 Embedding 或遭遇瞬时失败时，停用写入 `mock_embed` 伪向量（保持 `chunks.embedding` / `note_embeddings` 为 `NULL` 或延后状态），仅写入并依赖零体积 `chunks_fts` / `notes_fts` 极速关键词检索，将缺失向量的切块与公开笔记登记进后台安全补算队列，待用户接入云端 Embedding 或主动启用本地嵌入模型后再安全分批补算（同样遵循后台本地模型锁与 `allow_cloud` 门控）。随后按 `EMBED_BATCH = 64` 批量入库并调用 `sync_kb_to_graph(kb_id)`。
  6. **公开网页 / PDF 文献参考箱经草稿箱溯源边界（ADR 0007）**：从资料商城「基础文献参考箱」目录及免登录公开教育网页 / 公开 PDF 抽取的章节讲义或参考卡片，须附带原始 `source_url`、`attribution` 与开源许可证，先写入 `drafts` 草稿箱并保留溯源锚点，经学习者点击审阅确认后再调用 `kb.add_document()` 进入个人参考资料库（未确认前停留在缓冲区，不污染正式检索集）。
- 用户可见效果：
  - 选择文件后顶部弹出进度提示「正在解析切块：文件名…」，若已配真实向量模型则同步计算向量，未配向量模型时直接提示「已建立关键词索引，可随时配置向量模型开启语义检索」，卡片文档数与切块数即时递增。
  - 从公开网页或 PDF 文献参考箱导入时，先在草稿箱展示来源网址、许可署名与分节预览，确认后一键入库并带完整 `[n]` 溯源。
  - 上传加密 PDF、损坏 DOCX、超 50MB 文件或 `.exe` 等未支持扩展名时，顶部明确提示中文失败原因（如「PDF 已加密，请先解密后再导入」），单批多文件混合上传时合法文件正常入库、异常文件收集于 `errors`。
- 数据写回：SQLite 表 `documents`（含 `meta.contextual` / `meta.embed` / `meta.dim` / `meta.pages` / `meta.source_url`）、`chunks`（真实向量或 `NULL` 待补算）、`chunks_fts`（trigram 全文索引）、`drafts`（文献参考箱待确认缓冲区）；联动更新 `concepts`、`concept_links`。
- 验收标准：
  - 9 种支持格式全部抽取非空；加密 PDF 与 `.exe` 单文件上传均返回 HTTP 400；混合上传 1 个 `.docx` + 1 个 `.exe` 返回 `len(documents) == 1` 且 `errors[0].filename == "病毒.exe"`；
  - `allow_cloud=False` 且 `contextual=True` 遇云端路由时，`doc["meta"]["contextual"] == "skipped_no_cloud"`，云端请求调用次数为 `0`；
  - 未配置真实 `embed` 模型或模拟 `embed` 抛出瞬时异常后入库文档与搜索笔记，`chunks.embedding` 与 `note_embeddings` 中出现 `mock_embed` 伪向量的记录数为 `0`，而 FTS5 关键词检索命中率保持完整；
  - 公开网页 / PDF 文献参考箱抽取条目先落 `drafts`（`status="pending"`），未经确认前 `kb.search()` 召回数为 `0`，确认入库后切块保留完整 `source_url`；
  - 长文本末句在最终切块中可被完整检索命中。

---

### 3.3 零 Token 两阶段级联多库自动选择路由（S7 级联快融合） `[部分落地]`

目的：在多库场景下以零 LLM 费用、毫秒级延迟自动识别当前问题或对话所属知识库，提供克制的挂载建议，并在搜索模式与自动推荐模式间保持语义隔离。

- 触发：
  - **自动草稿推荐**：用户在对话输入框键入 ≥ 4 字非斜杠草稿，[chat_view.js](../../frontend/js/chat_view.js) L5116 触发 `scheduleDraftKbRecommend(liveSid, slot, input.value)`，经 `460ms` 防抖后静默请求 `POST /api/kb/recommend`（`mode="recommend"`, `limit=3`）。
  - **挂载浮窗打开与搜索**：点击对话工具栏「参考库」按钮触发 `openKbMountPopover()`，打开即请求 `mode="recommend"`（`limit=4`）；在弹窗搜索框输入 ≥ 2 字经 `180ms` 防抖请求 `mode="search"`（`limit=8`, `session_id=null`）。
  - **编程接口调用**：支持 `GET /api/kb/recommend` 与 `POST /api/kb/recommend`。
- 流程：
  1. **内存索引与缓存签名**：[kb.py](../../backend/app/rag/kb.py) `_build_router_cache()` 按 `(db_path, len(kbs), total_chunks, total_docs, concept_count, link_count)` 构造签名缓存 `_CENTROID_CACHE`：自动建立知识网 `concepts` → `kb_id` 映射；聚合 39 组 `_DOMAIN_HINTS`、库名/简介/文档标题、每库抽样 40 条切块前 360 字的 Markdown 标题及概念名形成动态词表 `vocab`；构建无监督语料 TF-IDF 稀疏向量与低频专词表 `rare_corpus_terms`（对自定义非预设学科库实现零硬编码泛化）。
  2. **前置去噪与上下文门控**：
     - 超长粘贴超 `1600` 字符保留头 `1000` + 尾 `600` 字符；
     - `mode="recommend"` 下使用 `_CONTINUATION_RE` 拦截「我们继续」「举个例子」「没听懂」「你好」等续聊/寒暄短句，使用 `_NEGATION_CLAUSE_RE` 剥离「不是 XX、别讲 YY」否定从句，使用 `_BOILERPLATE_STRIP_RE` 清除引导套话；
     - `_CODE_SIGNALS`（4 组正则：Python Traceback、`std::`/`nullptr`、SQL `SELECT...FROM`/`EXPLAIN`、Verilog/STM32 `HAL_GPIO`/`NVIC_`）自动注入编程语言术语；
     - `_DISAMBIG_HINTS`（如 `pid` 遇「超调/闭环/PWM」加权嵌入式控制库并抑制抽象代数库，遇「整环/UFD/理想」反向抑制）执行上下文消歧；
     - 信号来源优先级：① 草稿含领域/代码术语 → `source="query"`（支持中途切题）；② 否则若当前会话含实质内容（`topic` / `title` / `summary` / `logic_dag_state.computed_active_propositions` / `last_report.seeds` / 过滤续聊与助手回复的最近 4 条用户消息）→ `source="session"`；③ 否则若草稿为空 → 读 `user_preferences.profile` / `learner` / 活跃 `goals` 返回 `source="profile"`；④ 纯闲聊无信号 → 诚实返回 `source="none"` 与空列表。
  3. **Stage 1（常态亚 10ms 三通道打分）**：
     - 通道 1 **BM25F 字段长度归一化 + 集合级 IDF + 消歧同义表**：库名权重 `6.8`、文档标题 `5.4 × tf_sat`、简介 `3.4`，叠加标题角色倍率 `1.65` / 主词 `1.15` / 次词 `0.30`，以及 39 组 `_DOMAIN_HINTS` 递减加权；受抑制库得分乘 `0.12`。
     - 通道 2 **HippoRAG 风格 C++17 PPR 聚合**：取 Top 8 种子概念调用 [graph.py](../../backend/app/graph/graph.py) `ppr(top_seeds, k=28, alpha=0.28)`（底层走 [accel.py](../../backend/app/accel.py) `ppr_power`），按每库最多取 4 个概念、秩衰减与规模归一化 `1 / (1 + 0.22 ln c_cnt)` 聚合，归一化至 `8.2` 标度。
     - 通道 3 **无监督语料 IDF 稀疏向量**：计算 `primary_text` 与各库 TF-IDF 向量余弦点积及 Z-score，满足 `tv >= 0.08` 且 `z_tf >= 0.75`（或总库数 ≤ 4）时贡献最高 `5.2` 分。
  4. **Stage 2（惰性触发 CRCS FTS5 正文验证）**：仅当 `(is_search and max_bm < 12.0)` 或 `max_bm < 6.0` 或 `(max_bm < 9.5 and max_ppr <= 0.0)` 时，触发 `_crcs_fts_router_scores(top_k_chunks=32)`：使用 BM25 取前 32 切块，按每库最多 4 票、词边界校验、指数秩衰减 `exp(-0.08 * rank)`、多词覆盖倍率与规模阻尼 `1 / (1 + 0.45 log10(chunk_count + 10))` 打分，防止超大体积库碾压小专项库。
  5. **共识融合与阈值截断**：要求至少满足一项接地证据（`b_v > 0` / `p_v >= 2.2` / `f_v >= 2.0` / `t_v >= 2.8`，搜索模式放宽）；按激活通道数计算共识系数：

$$\text{score}(k) = (b_v + p_v + f_v + t_v) \times \big(1 + 0.14 \times \max(0, c_{\text{active}} - 1)\big)$$

     最终过滤 `score >= min_abs`（推荐 `3.4` / 搜索 `1.2`）且 `score >= top1 * min_rel`（推荐 `0.28` / 搜索 `0.18`），截取 `limit` 条并附人类可读 `reason` 返回。
  6. **前端竞态保护与展示**：`chat_summary_kb_panel.js` L754–763 校验回调时 `liveSlotSid === curSid`、`mySeq === this._kbRecSeq[slot]` 且输入框仍 ≥ 4 字，仅对 `source === 'query'` 且 `score >= 6.5` 的未挂载库展示最多 2 颗推荐按钮。
- 用户可见效果：
  - 输入专业问题约 `460ms` 后，输入框上方平滑出现轻提示条 `#kb-rec-strip-{slot}`：「自动推荐参考库：`+ 知识库名` · 搜索全部 · ×」；点击 `+ 知识库名` 即刻挂载并弹出「已挂载『库名』」，工具栏更新为「参考库 (N)」。
  - 输入「我们继续」「今天中午吃什么」等闲聊或续聊词时，提示条保持隐藏；点开「参考库」弹窗可见「自动推荐 · 基于『会话主题』」分区及「一键挂载推荐」按钮（最多一次追加 2 个）。
  - 缺口说明：点击推荐条 `×` 当前仅按 `slot` 置内存标记并在清空草稿后复位，尚未记录会话级屏蔽库集合（`KW-071`）；可选开关「回合内高置信自动只读检索」及 `mobile/www` 资产同步待补齐（见第 11 节）。
- 数据写回：用户点击挂载后调用 `PUT /api/chat/sessions/{sid}` 更新 `sessions.kb_ids`，同时更新前端离线会话缓存与上下文圆环估算。
- 验收标准：
  - 热查询 5 组跨学科问题平均延迟 ≤ 15ms；
  - 续聊「我们继续」继承当前会话学科且返回 `source="session"`；
  - 中途切题立即返回 `source="query"` 并命中新学科；
  - 闲聊与空会话返回 `source="none"`、`recommendations=[]`；
  - `PID 控制器调参` 与 `主理想整环 PID` 正确双向消歧；快速切换会话时推荐条零串挂到新会话。

---

### 3.4 三路混合检索（BM25 + 向量 + 笔记）与空库自动回退 `[已落地]`

目的：在选定或全部知识库中同时兼顾精确术语（含符号词与短词）与语义召回，无缝叠加个人笔记，并在用户尚未建库时自动回退至笔记与学习记忆。

- 触发：
  - 对话上下文构建：[context.py](../../backend/app/harness/context.py) L339 在会话挂载 `kb_ids` 或开启 `use_all_kb` 时调用 `kb.search(query, eff_kb_ids, k=8)`；
  - Agent 工具调用：[tools.py](../../backend/app/harness/tools.py) L428 `search_kb` 调用 `kb.search(query, target_kb_ids, k=5, include_notes=not ctx.kb_ids)`；
  - 「设置 → 参考资料库」混合检索测试卡片点击「检索证据 →」或示例标签，调用 `POST /api/kb/search`。
- 流程：
  1. **参数校验与候选池**：[kb.py](../../backend/app/rag/kb.py) `search()` 校验非空 `query`（截断至 2000 字符）、`1 <= k <= MAX_K(50)`，过滤有效 `kb_ids`，设定召回池 `pool = max(k * 4, RERANK_TOP, 30)`。
  2. **第一路 · BM25 全文召回**：`_query_terms()` 剥离常见疑问词，保留带符号技术词（`C++`、`C#`、`.NET`）与中文三元组（最多 40 个）及不足 3 字符短词（如「吗啡」「矩阵」等，最多 10 个）；优先查询 `chunks_fts MATCH ... ORDER BY bm25(chunks_fts)`；不足 `limit` 或 FTS 异常时用 `_like_search()` 补齐并按命中词数与频次排序。
  3. **第二路 · 真实向量余弦召回（已配真向量时激活）**：`_vector()` 从 `chunks` 读取 `embedding`（按目标态在未配真实向量或瞬时失败时仅跳过向量路而直接走第一路 FTS5/BM25 关键词检索，当前实码 `kb.py:445` 仍兼容历史 `mock_embed` **256 维**（`mock.py:22`），改造后清除历史伪向量且停用回退伪向量生成），按向量维度 `dim` 自动分组并对各维度矩阵调用 [util.py](../../backend/app/util.py) `top_k_cosine()`（底层走 C++17 `accel.batch_cosine()`），取 `sim > 0` 结果降序合并。
  4. **第三路 · 本地笔记融合**：`include_notes=True` 时延迟加载 `app.vault.store.hybrid_search(query, k=max(k, 10))`，转换为统一结构（`id="note:{path}"`, `kb_name="笔记库"`, `source_type="note"`）。
  5. **RRF 倒数排名融合**：将非空排序列表传入 `util.rrf(rankings, k=RRF_K)`（`RRF_K = 60`）：

$$\text{RRF}(d) = \sum_{r \in R} \frac{1}{60 + \text{rank}_r(d)}$$

  6. **空库自动回退与居中滑窗**：在 [api/kb.py](../../backend/app/api/kb.py) L111–143 中，若当前 `len(kbs) == 0`，自动置 `fallback_mode=True`、强制启用 `include_notes=True`，结果不足 `k` 条时继续扫描 `memory_items WHERE valid_to IS NULL`（最多 80 条）补充 `source_type="memory"` 条目；在对话注入（`context.py:418`、`tools.py:437-438`）中统一调用 `excerpt_around_query(text, query, 220/280)` 按查询词密集锚点居中截断，保留前 22% 上下文语境与段落边界。
- 用户可见效果：
  - 「设置 → 参考资料库」点击示例词或「检索证据 →」，约 `50–250ms` 内在 `#kbSearchOut` 展示编号 `#1`…`#6` 卡片，含标题、来源类型标签（资料 / 笔记 / 学习记忆）与高亮摘要；笔记结果附「打开笔记 →」、记忆结果附「查看记忆 →」。
  - 空库状态下自动显示顶部提示卡「未配置资料知识库，已在笔记/记忆中找到 N 条相关内容」并附「导入讲义」「从笔记库一键建库」快捷按钮。
- 数据写回：纯只读检索，无数据库写回；工具检索命中的片段会写入当轮 `ToolContext.sources` 并随回复写入 `messages.meta.sources`。
- 验收标准：
  - 含 `C++`、`.NET`、二字专业词「吗啡」与长切块尾部公式的 4 类测试查询均能召回对应切块且公式保留在 `excerpt_around_query` 输出中；
  - `RRF` 单测验证两路共同靠前条目得分等于 $1/62 + 1/61$ 并排首位；
  - 空知识库时调用 `POST /api/kb/search` 返回 `fallback_mode: true` 且命中笔记或记忆条目。

---

### 3.5 三级隐私感知语义重排（Cross-Encoder / LLM / 多信号本地重排） `[部分落地]`

目的：对 RRF 粗排 Top 20 候选片段执行精细语义重排提升首位相关性，同时确保本地私密资料全程物理隔离于云端重排服务。

- 触发：调用 `kb.search(..., rerank=True)` 或 `POST /api/kb/search` 传 `rerank: true`，当 RRF 候选非空时对前 `RERANK_TOP = 20` 条进入 `kb._rerank(query, cands, kbs)`。
- 流程：
  1. **第一级 · 独立 Cross-Encoder Reranker API**：检查 `llm_for("rerank")`（在 [providers/registry.py](../../backend/app/providers/registry.py) 定义为 11 项路由之一），若非 `mock` 且未触发 `airgapped_offline_mode`（实码现状为 `local_only`）或预算熔断，过滤出允许发送的片段（当 `is_cloud_model(rerank_llm.model)` 为真时排除 `allow_cloud=False` 知识库切块），每条拼接标题、上下文与正文并截断至 `380` tok，调用 `rerank_documents()` → `LLM.rerank()`（校验 Fail-Closed SSRF 地址、`follow_redirects=False`、超时 `25s`/连接 `8s`，兼容 SiliconFlow / Jina / Cohere / vLLM / DashScope / TEI 返回格式，将 `[0, 1]` 归一化至 `[0, 10]`，结果记入 `traces`）。
  2. **第二级 · LLM 打分重排降级（精读 / 显式精筛档）**：若未配置独立 Reranker 且处于「深度精读（`reading`）」或用户手动开启精筛压缩时，读取 `llm_for("filter")`，同样按 `_is_cloud()` 与 `allow_cloud` 过滤可发送片段（每条截断至 `300` tok），使用 `RERANK_PROMPT`（`purpose="rerank"`）请求 `0–10` JSON 分数并钳位；日常问答（`chat`/`tutor`/`quiz`）默认跳过此级直接走第三级极速本地直排。
  3. **第三级 · 多信号本地启发式重排**：所有 `allow_cloud=False` 拦截片段、本地模型或上游异常缺失得分的片段，均自动调用 `local_rerank_score(query, text, title=..., context=...)`（[kb.py](../../backend/app/rag/kb.py) L518–545）：

$$\text{local\_score} = \operatorname{clip}_{[0,10]}\!\Big(10 \times \big(0.45\,\text{cov}_{\text{body}} + 0.30\,\text{hit}_{\text{terms}} + 0.25\,\text{cov}_{\text{meta}} + b_{\text{phrase}}\big)\Big)$$

     其中完整短语命中加 `0.14`，前 3 核心词全命中加 `0.08`。
  4. **统一排序与标注**：每条结果附加 `rerank_score`、`rerank_backend`（`"rerank_api"` / `"llm"` / `"local"`）与归一化 `score = round(rerank_score / 10.0, 4)`，按 `(-rerank_score, -rrf_score, orig_idx)` 排序。
- 用户可见效果：
  - 开启重排检索时，直接命中标题与核心短语的精准切块排至第 1 位；配置云端 Reranker 且混查公开库与本地隐私库时，两类结果同榜排序而私密内容零外发。
  - 缺口说明：当前主对话 `context.py:339`、`tools.py:428` 与设置页测试按钮 `studio_harness_panel.js:2310` 调用 `kb.search()` 均默认 `rerank=False`（`context.py` 走的是 Stage 3 `ai_filter` LLM 精筛 + 余弦回退），尚未将独立 `routes["rerank"]` 接入主对话链路，待按第 11 节 P1 统一收口。
- 数据写回：调用独立 Reranker 或 `filter` LLM 时写入 `traces` 表（`kind="rerank"` 或 `"llm"`, `name="rerank"`，经 `_redact_trace_value` 脱敏）。
- 验收标准：
  - `test_wave3_reranker_api_privacy_and_local_multi_signal` 通过：云端 Reranker 收到的 `documents` 中零包含 `allow_cloud=False` 片段，公开片段标注 `rerank_backend="rerank_api"`，隐私片段标注 `rerank_backend="local"`；
  - 配置云元数据 URL `http://169.254.169.254/v1` 或未开局域网开关传私网 IP 立即抛出 `ProviderError`；
  - `airgapped_offline_mode=True`（现代码 `local_only=True`）时 `llm_for("rerank").id == "mock"`。

---

### 3.6 三档引用严格度、内联溯源与事后断言核查 `[部分落地]`

目的：按学习场景分层约束模型对资料的忠实度，提供一键定位原文切块的交互溯源，并在高严谨场景下执行逐断言事后核查。

- 触发：
  - **档位切换**：对话右侧设置/调参弹窗 `#tuneStrictSel`（会话级 `sessions.settings.strictness`）或「设置 → 开发者实验室」全局默认 `strictness` 与「回答后逐句执行事后防幻觉核查」开关 `#hsVerify`（`verify_answers`）。
  - **自动核查**：每轮回复结束后，[hooks.py](../../backend/app/harness/hooks.py) L210–219 触发内置 `after_turn` 钩子 `citation_check` 推送 SSE `citations`；当存在 `tctx.sources` 且 `(strict == "strict" or hs.get("verify_answers"))` 时，[agent.py](../../backend/app/harness/agent.py) L2001–2008 调用 `verify.verify_answer()` 推送 SSE `verify`。
  - **溯源点击**：用户点击对话正文中的内联引用徽标 `[1]`、`[2]`（`<span class="cite-ref" data-cite="n">`）。
  - **独立核查 API**：`POST /api/kb/verify` 同时返回 `verify_answer` 断言列表与 `citation_check` 规则报告。
- 流程：
  1. **三档严格度生成约束**：按 4 层正交规则中 L4 客观资料边界，[prompts.py](../../backend/app/harness/prompts.py) 根据回复语种（中/英/日）注入对应约束段落：

| 档位取值 | 界面符号与文案（`frontend/js/ui.js:177-181`） | 提示词约束与核查行为 | 适用场景 |
|---|---|---|---|
| `strict` | `⊢ 只看所选资料` | 仅依据 `<sources>` 回答并逐句标 `[n]`，未覆盖点直接说明资料未覆盖；关闭同主题增量瘦身并自动触发 `verify_answer` | 考前核对、教材逐字查证、严谨推导 |
| `balanced`（默认） | `≈ 资料优先并适当补充` | 优先引用 `<sources>` 并标 `[n]`，补充外部通用知识时明确标注「（通用知识）」；按 `verify_answers` 开关决定是否核查 | 日常深度学习与体系建构 |
| `free` | `∞ 自由拓展讲解` | 自由结合通用知识与跨学科视角展开，命中资料时仍标 `[n]` 保留溯源 | 跨学科发散与灵感探讨 |

  2. **规则引用检查（`citation_check`）**：[verify.py](../../backend/app/rag/verify.py) L252–282 先剥离代码块、行内代码、LaTeX 公式与链接 URL（跳过 `[0, 1]` 闭区间与 `[2024-2026]` 年份范围），解析全部 `[n]` 编号，返回 `{ok, citations, cited, out_of_range, unused, missing, uncited_sentences, coverage, n_sources}`。
  3. **事后逐断言核查（`verify_answer`）**：[verify.py](../../backend/app/rag/verify.py) L218–249 先用 `split_claims()` 抽取最多 `MAX_CLAIMS = 40` 条事实断言（过滤提问句与冒号引导语），每条来源截断至 `SOURCE_TOKENS = 500` tok，调用 `llm_for("verify")`（`purpose="verify"`）返回每条断言的 `{text, supported, source_index, note}` 并计算 `supported_ratio`；若模型失败或返回空，自动降级至 `heuristic_verify()`（按 `ingest.overlap_ratio >= SUPPORT_THRESHOLD(0.5)` 判定）。
  4. **前端点击溯源定位**：[markdown.js](../../frontend/js/markdown.js) L772–774 将 `[n]` 渲染为带来源标题提示的 `.cite-ref`；[chat_view.js](../../frontend/js/chat_view.js) L3064–3073 监听点击事件，设置 `this._highlightCiteNum = n` 并展开右侧检查器切换至 `sources` 标签，[chat_inspector_panel.js](../../frontend/js/chat_inspector_panel.js) L303–319 以强调色边框高亮编号 `[n]` 卡片与摘录全文（并支持点 `GET /api/kb/chunks/{chunk_id}` 查看完整切块）。
- 用户可见效果：
  - 点击正文 `[1]` 后，右侧检查器立即切至「参考来源 · 已定位到 `[1]`」，对应来源卡片高亮显示文档标题、页码与摘录文本；若当轮无外部引用，右侧展示空态引导与「上传教材或讲义」「打开笔记」按钮。
  - 缺口说明（2026-12-12 实码核查）：① [chat_view.js](../../frontend/js/chat_view.js) L4051 将 `ev.missing`（布尔值）当作数组判断，遗漏了 `ev.out_of_range` 越界提示；② L4056 读取了 `verify_answer` 中不存在的 `ev.ok`/`ev.note`，且前端尚未在消息区或右侧面板渲染逐条断言核查清单；③ [agent.py](../../backend/app/harness/agent.py) L2063 仅将 `sources` 与 `usage` 写入 `messages.meta`，尚未持久化 `citations` 与 `verify`；④ 已知 `KW-016` 报告双栏模式下偶发右侧面板锁在逻辑链视图，以上 4 项均列为第 11 节 P0/P1 待办。
- 数据写回：`messages.meta.sources`（当前已落库）；`traces` 表（`name="verify"`）；待补写入 `messages.meta.citations` 与 `messages.meta.verify`。
- 验收标准：
  - `POST /api/kb/verify` 对有依据句返回 `supported_ratio == 1.0` 且 `citations.ok == True`，对 `[99]` 越界引用返回 `out_of_range == [99]` 且 `ok == False`；
  - 点击任意 `[n]` 徽标在桌面与手机双端均能展开并高亮对应来源卡片；
  - 修复前端契约后，越界引用即时提示具体编号，严格模式回答底部展示核查通过率与无依据句子标注，刷新后不丢失。

---

### 3.7 移动端离线参考资料库与跨端同步检索 `[部分落地]`

目的：让 Android 手机端在脱离电脑局域网与无后端状态下，仍能查阅同步教材、新建/导入纯文本资料并在离线直连云端/端侧模型对话中执行本地检索增强。

- 触发：
  - 手机端处于未连接电脑后端态（`isMobileUnconfigured() === true`），访问「设置 → 参考资料库」、对话工具栏「参考库」弹窗，或发起手机直连 AI 对话。
- 流程：
  1. **离线列表与目录兜底**：[api.js](../../frontend/js/api.js) L250–314 从同步包 `kw_sync_bundle`（IndexedDB `latest`）组装 `/api/kb`（聚合 `doc_count`/`chunk_count`/`total_chars`）与 `/api/kb/{id}/documents`（带完整 `text` 供「阅读原文」弹窗预览）。
  2. **离线 CRUD 与本地检索**：[sync_manager.js](../../frontend/js/sync_manager.js) L1600–1715 提供 `createLocalKbOffline()`、`addLocalKbDocOffline()`（按 600 字符估算切块数）、`deleteLocalKbOffline()`、`deleteLocalKbDocOffline()` 与 `searchLocalKbOffline()`（基于空格分词与中文双字切分打分：标题全命中 `+20`、正文全命中 `+14`、词项标题 `+6`/正文 `+4`、双字 `+1`，居中截取 240 字摘录）。
  3. **离线推荐与直连对话 RAG**：`chat_summary_kb_panel.js` `_localFallbackRecommendKbs()` 在无后端时按本地标题与简介匹配或按切块数排序推荐；[mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js) L1346–1427 `retrieveLocalStudyContext(query, kbIds)` 检索同步包内的公开笔记（排除 `_private`）与挂载库文档，取 Top 3 注入系统上下文并推送 `sources` 事件。
- 用户可见效果：
  - 手机离线进入参考资料库顶部显示「手机离线可用」与「从电脑同步资料」按钮，上传按钮文案自动适配为「导入 MD/TXT」（选择 PDF/Office 时诚实提示需在电脑端解析后同步）；支持查看资料列表并弹窗渲染 Markdown 原文。
  - 缺口说明（2026-12-13 实码核查）：① [api/sync.py](../../backend/app/api/sync.py) L408–430 打包同步时未按策略过滤 `allow_cloud=False` 库（外部云端同步应排除该类库，局域网配对同步应保留 `allow_cloud` 原值），且恢复时（L983）硬编码 `allow_cloud=True`；② [mobile_direct_llm.js](../../frontend/js/mobile_direct_llm.js) L1395–1414 尚未过滤 `allow_cloud === false` 文档后再发往云端直连模型；③ `mobile/www/js/chat_summary_kb_panel.js` 落后于 `frontend/`（仍存在漏传 `curSid` 与刷新漏同步来源标签问题），均已列入第 11 节 P0。
- 数据写回：浏览器/WebView IndexedDB（`latest` 同步包）与 `localStorage` 元信息快照；与电脑端配对同步时经 `/api/sync/lan-sync` 加密信封双向流转。
- 验收标准：
  - 360×780 离线模式下完成「刷新参考库 → 新建库 → 粘贴文本入库 → 搜索命中 → 阅读原文 → 删除」，控制台 0 报错；
  - 执行 `mobile/build_apk.bat` 后，`frontend/js/chat_summary_kb_panel.js` 与 `mobile/www/js/chat_summary_kb_panel.js` SHA-256 完全一致；
  - 补齐隐私拦截后，外部云端同步包与手机直连云端模型上下文中 `allow_cloud=False` 知识库片段数为 `0`，局域网同步恢复后 `allow_cloud` 保持 `False`。

---

### 3.8 日常极速问答默认直排、后台向量安全补算与中长期演进 `[规划中]`

目的：确保日常 `chat`/`tutor`/`quiz` 问答保持零额外小模型延迟，并在轻量化无向量冷启动、精读耗时分档提示、扫描版 PDF OCR 与大规模向量演进之间建立清晰体验边界。

- 触发：
  - 日常轻问答（`chat`/`tutor`/`quiz`）挂载参考库时默认启用零额外 LLM 直排路径；用户切入「精读溯源（`reading`）」或手动开启精筛压缩开关时按需进入深度精筛；用户接入云端或主动启用本地嵌入模型时触发后台安全补算队列；上传纯图片扫描 PDF 时触发本地可选 OCR；库规模超过 10 万切块时启用 `sqlite-vec`。
- 流程：
  1. **日常问答默认极速档位与耗时分档提示（对应 `KW-064`）**：将 `context.py` 中 `chat`/`tutor`/`quiz` 默认路径调整为「BM25 + 真实向量（已配时）RRF + `local_rerank_score` / 独立 `routes["rerank"]` 毫秒直排（0 额外 `filter`/`compress` 小模型）+ 同主题 Delta 瘦身」；在设置与对话调参界面清晰区隔**「极速问答（默认 · 零额外小模型，<50ms 检索）」**与**「深度精读压缩（`reading` 模式或显式开启 `ai_filter`/`ai_compress`，提示约增 1–2s 辅助模型耗时与 Token）」**两档。
  2. **后台安全向量补算队列（ADR 0005）**：当用户从冷启动无向量态接入云端 Embedding 或主动启用本地嵌入模型后，后台调度器按批次对 `chunks WHERE embedding IS NULL` 与公开 `notes` 补算真实向量；补算队列严格遵守 `allow_cloud`、`airgapped_offline_mode` 与「未主动选中本地模型时绝对锁定不唤醒本地 Ollama」三重门控，单批失败只重排队而不写入 `mock_embed` 伪向量。
  3. **扫描版 PDF 本地轻量 OCR 与 `sqlite-vec` 演进**：在 `ingest._extract_pdf()` 检测到页数 > 0 但提取有效字符密度过低（如均页 < 30 字符）时，按用户开关调用本地可选 RapidOCR（ONNX 推理）提取文本与基础版面分栏；后续超大规模场景以 `vec0` 虚拟表按 `(embed_model_id, dim)` 分表替代全量内存 NumPy 扫描。
- 用户可见效果：
  - 日常挂载知识库提问时首字响应减少 1–2 秒串行等待，知识包面板显示「极速检索直排（0 额外小模型调用）」；主动开启深度精读压缩时明确展示预期耗时提示。
  - 新配好向量模型后设置页显示「后台正在安全补算 N 条资料向量索引（不影响当前检索）」，期间关键词检索持续可用。
  - 导入影印扫描教材时出现「检测到扫描页，启用本地 OCR 识别」提示并在完成后支持全文检索。
- 数据写回：`seed.py` 默认配置、`chunks.embedding`（真实向量补算）、`note_embeddings`、`documents.meta.ocr` 标记、`vec0` 向量虚拟表（演进后）。
- 验收标准：
  - 日常 `chat`/`tutor`/`quiz` 挂载参考库且候选 > 6 条时，默认配置下 `context.build()` 额外 `filter`/`compress` 调用次数为 `0` 且检索阶段耗时 `< 50ms`；
  - 冷启动无向量模型及瞬时失败期间 `chunks.embedding` 与 `note_embeddings` 写入 `mock_embed` 数量为 `0`，配置好真实模型后后台安全补算完成率 `100%`；
  - 10 页纯图片扫描 PDF 开启本地 OCR 后可被关键词检索召回 Top 3；10 万切块基线下 `sqlite-vec` 向量召回耗时 `< 40ms`。

---

## 4. 用户引导路径

### 4.1 冷启动路径（0 个知识库）

1. **对话入口空态**：用户打开新对话点击工具栏「参考库」，浮窗展示「共 0 库」与提示「尚未创建知识库，点击下方即可上传教材或讲义」，点击底部「管理与上传知识库」一键切至「设置 → 参考资料库」。
2. **参考资料库空态卡片**：页面上方展示「官方精选学科库」4 张卡片（数字电路与嵌入式、数据结构与核心算法、高等数学与工程数学、C/C++·Python 与 SQL 实战）和「去资料商城下载开放讲义」主按钮；中部空态卡片提供「新建资料库」与「从笔记库一键建库 →」。
3. **无库检索兜底**：用户在混合检索测试框直接点击「检索证据 →」，系统自动进入 `fallback_mode`，从现有笔记与学习记忆召回证据并在顶部显示快捷建库引导条。

### 4.2 日常使用路径（多库并存深度学习）

1. **静默推荐与零干扰挂载**：用户在对话输入框输入专业问题（如「STM32 NVIC 抢占优先级怎么配」），停顿 `460ms` 后输入框上方出现克制推荐条「自动推荐参考库：`+ 数字电路与嵌入式开发知识库` · 搜索全部 · ×」；点击 `+` 一键挂载，工具栏亮起「参考库 (1)」。
2. **续聊无缝承接与切题秒切**：同一会话继续追问「再讲细一点」「举个例子」，弹窗推荐维持当前主题库；突然切问「顺便讲下 Sylow 定理」，推荐条即时切换为「抽象代数与群论教材库」。
3. **点击引用直达原文**：AI 回复带 `[1]`、`[2]` 上标徽标，点击任意徽标自动展开右侧「参考来源」高亮对应摘录与页码；进入考前复习时在对话调参切换 `⊢ 只看所选资料`，开启严谨出处核对。
4. **增补资料后即时生效**：用户在笔记库写了新笔记或在资料商城装了新讲义，点击「参考库」浮窗或设置页顶部的「刷新」按钮，增量同步并刷新计数。

### 4.3 异常与空态路径

1. **格式或加密异常**：上传加密 PDF、损坏 DOCX 或未支持格式时，入库事务完整回滚，顶部 Toast 展示可读中文原因，原有知识库文档与切块保持完整。
2. **未配向量模型、云端异常或触发隐私边界**：轻量化安装包未配置真实 Embedding 模型或发生瞬时失败时，系统跳过向量计算并直接以零体积极速 FTS5/BM25 关键词检索稳定作答，缺失向量的切块登记进后台补算队列（无 `mock_embed` 伪向量写入）；当配置了云端 Embedding / Reranker / Verify 模型但断网、超时、返回非 JSON 或命中 `allow_cloud=False` 内容隔离 / `airgapped_offline_mode=True` 纯断网时，系统依次自动降级为关键词检索、`local_rerank_score` 本地重排与 `heuristic_verify` 字面重合度核查，对话主链路保持连续不中断（未主动选中本地模型时后台锁定跳过本地 Ollama）。
3. **手机离线无后端**：离开电脑 Wi-Fi 后，参考库面板顶部自动标注「手机离线可用」，保留已同步资料查阅、本地全文搜索与 MD/TXT 导入；点击依赖电脑端解析的操作（PDF/DOCX 上传、官方大库下载）时弹出清晰说明并引导前往「同步」页配对。

---

## 5. 耦合契约

下表列出本模块允许的跨模块接口、事件与数据流向；所有越界约束与边界条款统一集中于第 7 节，并在末列以 `L-xx` 编号引用。

| 通信方向 | 允许的接口 / 函数 / 事件 | 传递载荷与方向 | 关联约束编号 |
|---|---|---|---|
| **对话前端 ↔ 知识库路由 API** | `POST/GET /api/kb/recommend`、`GET /api/kb`、`POST /api/kb/refresh`、`PUT /api/chat/sessions/{sid}` | 前端传 `{query, session_id, limit, mode}`，后端返回 `{source, context_label, recommendations[]}`；挂载结果只写回 `sessions.kb_ids` | `L-03`、`L-08`、`L-12` |
| **对话上下文引擎 → 知识库检索** | `context.py` 调用 `kb.list_kbs()` 与 `kb.search(query, eff_kb_ids, k=8)`；经 `excerpt_around_query()` 组装 `<sources>` 证据槽位 | 只读查询；按 `is_cloud_chat` 预先过滤 `allow_cloud=True` 知识库；向前端推送 SSE `sources` | `L-01`、`L-06`、`L-10` |
| **Agent 工具 → 知识库检索** | `tools.py` `search_kb` 调用 `kb.search(query, target_kb_ids, k, include_notes)` | 只读查询；依 `active_model` 过滤 `allow_cloud=False` 库，将编号来源追加进 `ToolContext.sources` | `L-01`、`L-06` |
| **回合后置钩子 / Agent → 可信核查** | `hooks.py` `after_turn` 调用 `verify.citation_check()`；`agent.py` 调用 `verify.verify_answer()` | 推送 SSE `citations` 与 `verify`；`verify_answer` 经 `llm_for("verify")` 调用并失败退回本地启发式 | `L-06`、`L-10`、`L-11` |
| **知识库入库/刷新 → 知识网** | `api/kb.py` 与 `catalog.py` 在入库/刷新后调用 `graph.auto_link.sync_kb_to_graph(kb_id)`；路由只读调用 `graph.ppr()` | 入库只通过 `auto_link` 经图谱官方接口建节点；路由仅只读 `concepts`/`concept_links` 与 `graph.ppr()` | `L-05` |
| **笔记库 → 知识库** | `api/kb.py` `/from-notes`、`/refresh` 读取 `vault.store.list_notes()`、`read_note()`、`is_private_path()`；`kb._note_hits()` 只读 `vault.store.hybrid_search()` | 仅同步非 `_memories/`、非 `_inbox/` 且非私密路径笔记，对磁盘 `vault/*.md` 保持只读 | `L-02` |
| **资料商城 / 公开网页 PDF 参考箱 → 草稿箱 → 知识库** | `store/catalog_store.py` 与网页/PDF 参考箱抽取写入 `drafts`；用户确认后再调 `kb.create_kb()`、`kb.add_document()`、`kb.delete_document()`、`kb.delete_kb()`，记录 `created_container` 所有权 | 公开网页/PDF 抽取条目先行进入 `drafts` 缓冲区保留来源 URL、作者署名与许可协议，确认后正式入库；卸载仅删除本包导入条目，复用既有同名库时保留用户自有知识库容器 | `L-07`、`L-13` |
| **知识库 ↔ 模型路由与预算** | 调用 `providers.registry.llm_for("filter"|"embed"|"rerank"|"verify")`、`embed_texts()`、`rerank_documents()`、`is_cloud_model()` | 所有外部模型调用受 `allow_cloud`、纯断网 `airgapped_offline_mode`、Fail-Closed SSRF 校验、后台本地模型锁、双轨预算熔断与 `traces` 脱敏记录管辖；未配真向量时停用 `mock_embed` 写入 | `L-01`、`L-04`、`L-11`、`L-14` |
| **知识库 ↔ 跨端同步与手机离线** | `api/sync.py` 导出 `kbs` / `kb_docs`；前端 `api.js` / `sync_manager.js` / `mobile_direct_llm.js` 读写 IndexedDB 同步包 | 局域网加密同步保留 `allow_cloud` 原值，外部云同步与手机直连云端模型过滤排除 `allow_cloud=False` 资料；手机离线读取并检索公开同步资料 | `L-01`、`L-02`、`L-09` |

---

## 6. 可调参数

以下全部参数均已于 2026-12-13 对照仓库源码与目标校准口径逐行核验：

| 参数名 | 定义位置（文件:行） | 默认值与范围 | 暴露层级 | 调整影响 |
|---|---|---|---|---|
| `allow_cloud` | [kb.py](../../backend/app/rag/kb.py#L46)、[kb.py](../../backend/app/rag/kb.py#L174) | `True`（`bool`，逐库可设 `False`） | 计划暴露于日常（参考资料库）；当前仅 API | 内容级云端隔离开关：设为 `False` 后跳过云端上下文化、云端嵌入、云端重排、云端精筛、云端主对话、外部云同步与手机直连云模型 |
| `airgapped_offline_mode`（拆自 `privacy.local_only`） | [api/system.py](../../backend/app/api/system.py#L221) | `False`（`bool`；实码现状为 `privacy.local_only=False`） | Tier 1（设置「隐私与离线」） | 系统级纯断网总开关：开启后切断全部云端模型、云端嵌入/重排及联网抓取，与单库 `allow_cloud=False` 内容隔离正交分治 |
| `contextual` | [kb.py](../../backend/app/rag/kb.py#L46)、[kb.py](../../backend/app/rag/kb.py#L174) | `False`（`bool`，逐库开启） | 计划暴露于进阶/建库选项；当前仅 API | 开启后入库为每块生成全文定位句前缀，提升长教材召回但增加入库 LLM 耗时与费用 |
| `chunk_size` | [kb.py](../../backend/app/rag/kb.py#L36-L37)、[kb.py](../../backend/app/rag/kb.py#L175) | `600`（`CHUNK_MIN=100` 至 `CHUNK_MAX=4000` tok；精选库 `620`） | 计划暴露于进阶/建库选项；当前仅 API | 推导类长教材宜设为 `800–1200`，词条定义类宜设为 `300–500`；变更仅影响后续入库文档 |
| `strictness` | [seed.py](../../backend/app/harness/seed.py#L14)、[ui.js](../../frontend/js/ui.js#L177-L181) | `"balanced"`（`strict` / `balanced` / `free`） | 日常（对话调参弹窗 + 全局设置） | 控制 L4 资料约束力度；`strict` 会关闭增量瘦身并自动执行 `verify_answer` |
| `verify_answers` | [seed.py](../../backend/app/harness/seed.py#L15)、[studio_harness_panel.js](../../frontend/js/studio_harness_panel.js#L1529) | `False`（`bool`） | 进阶/开发者折叠 | 开启后在 `balanced`/`free` 模式下每轮带来源回复同样执行 `verify_answer`，增加 1 次 `verify` 模型调用 |
| `ai_filter` / `ai_compress` / `filter_threshold` | [seed.py](../../backend/app/harness/seed.py#L11-L13)、[context.py](../../backend/app/harness/context.py#L366-L406) | 实码 `True / True / 6`；目标态日常 `chat`/`tutor`/`quiz` 默认走零 LLM 极速直排，仅 `reading` 或手动开启精读精筛时生效 | 进阶/开发者折叠（界面明示极速 vs 精读耗时差） | 开启后候选超 `filter_threshold` 触发 `filter` LLM 精筛（约增 1–2s）；日常极速直排保持 0 额外辅助调用 |
| `RERANK_TOP` / `RRF_K` / `MAX_K` | [kb.py](../../backend/app/rag/kb.py#L38-L40) | `20` / `60` / `50` | 内核常量（代码层） | 控制重排候选池上限、RRF 排名平滑常数与单次检索最大返回条数 |
| `EMBED_BATCH` / `CONTEXT_CONCURRENCY` / `CONTEXT_DOC_TOKENS` | [kb.py](../../backend/app/rag/kb.py#L41-L43) | `64` / `4` / `6000` tok | 内核常量（代码层） | 控制入库批量向量化大小、上下文化并发度与供模型参考的全文截断上限 |
| `MAX_BYTES` / `MAX_DOCX_XML` | [ingest.py](../../backend/app/rag/ingest.py#L25-L27) | `50MB` / `200MB` | 内核常量（代码层） | 限制单文件上传体积与 DOCX 解压 XML 防炸弹上限 |
| `MAX_CLAIMS` / `SOURCE_TOKENS` / `SUPPORT_THRESHOLD` | [verify.py](../../backend/app/rag/verify.py#L22-L24) | `40` 条 / `500` tok / `0.5` | 内核常量（代码层） | 控制单次事后核查断言数、单条来源送检长度与离线启发式覆盖度阈值 |
| `routes["embed"]` / `routes["rerank"]` / `routes["filter"]` / `routes["verify"]` | [registry.py](../../backend/app/providers/registry.py#L26-L38) | 独立任务槽位（默认继承/mock） | 日常（设置 → 模型服务） | 可将 `embed`/`rerank` 单独绑定本地 Ollama/TEI 或低价专用接口以降低成本与延迟 |
| 前端推荐防抖与展示门槛 | [chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js#L689)、[chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js#L740-L812) | 草稿防抖 `460ms` / 搜索防抖 `180ms` / 最短 `4` 字 / 展示阈值 `score >= 6.5` | 前端常量（代码层） | 调节输入框自动推荐灵敏度与打扰频次 |
| 路由截断阈值 `min_abs` / `min_rel` / CRCS `beta` | [kb.py](../../backend/app/rag/kb.py#L1441)、[kb.py](../../backend/app/rag/kb.py#L1760-L1761) | 推荐 `3.4` & `0.28×top1`；搜索 `1.2` & `0.18×top1`；`beta=0.08` | 内核常量（代码层） | 调高可进一步压低多库误报，调低可扩大跨学科联想召回 |

---

## 7. 限制与约束

本节集中收敛本模块的禁止事项、反例、性能上限、平台边界与相关用户定稿决策：

- **L-01 · 私有知识库（`allow_cloud=False`）物理禁出云端与纯断网正交分治**：凡 `allow_cloud=False` 的知识库切块，严禁发送给任何云端 LLM（对话主模型、`filter` 精筛/压缩/上下文化、`verify` 核查）、云端 Embedding 模型与云端 Reranker API；外部云同步（WebDAV / Supabase / Turso / REST KV / 账号同步）与手机直连云端模型时严禁夹带 `allow_cloud=False` 切块，局域网配对同步恢复后严禁将其覆盖改写为 `allow_cloud=True`。内容隔离（`allow_cloud=False` / `_private`）严禁与全局纯断网模式（`airgapped_offline_mode`）混为一谈，后者开启时禁止一切云端模型与外网访问。
  - 原因：违背本地优先与私有教材保密承诺，会导致用户机密课件泄露或将隐私保护误当整机断网（历史问题 `KW-167`）。
  - 检查方式：`pytest tests/test_rag.py -k no_cloud`、`pytest tests/test_audit_report_fixes.py -k "allow_cloud or reranker_api_privacy"` 及 `test_sync_and_mobile_direct_exclude_allow_cloud_false`。
- **L-02 · `_private` 与系统内部笔记目录隔离红线**：`/api/kb/from-notes`、`/api/kb/refresh`、`kb._note_hits()`、`VaultStore` 索引及移动端 `retrieveLocalStudyContext()` 严禁索引、导入或检索 `_private`、用户配置私密文件夹、`_memories/` 与 `_inbox/` 下的笔记。
  - 原因：防止私密日记、AI 记忆文件与未确认草稿污染公开知识库或意外流出（`KW-167`、ADR 0004）。
  - 检查方式：`pytest tests/test_audit_report_fixes.py -k private_folder_isolation` 验证全通道隔离。
- **L-03 · 零 Token 路由严禁调用 LLM，且严禁向 `note_embeddings`/`chunks` 写入 `mock_embed` 伪向量（ADR 0005）**：`POST /api/kb/recommend` 不得引入任何 LLM 调用，也不得混入助手（`role='assistant'`）历史回复文本；同时停用并严格禁止在未配置真实 Embedding 模型或瞬时失败时向 `note_embeddings` 与 `chunks.embedding` 写入 `mock_embed` 256 维伪向量，也不得在公开安装包内置数百 MB 本地向量模型，必须改用零体积极速 FTS5/BM25 关键词检索兜底并入后台安全补算队列（未主动启用本地模型时后台补算严禁私自唤醒本地 Ollama）。
  - 原因：`mock_embed` 假向量会严重污染语义质心与持久索引（曾致 85.7% 误报与续聊 `0/6` 全败，`KW-069`），捆绑大型向量模型会令公开安装包体积失控且后台私唤会拉满设备风扇。
  - 检查方式：`pytest tests/test_rag.py -k recommend_kbs` 校验 0 LLM 调用与闲聊零误报；新增 `test_no_mock_embed_written_to_chunks_or_note_embeddings` 校验缺真实向量或失败时写入伪向量记录数为 `0`。
- **L-04 · 独立 Reranker 与外部接口 Fail-Closed SSRF 及明文密钥红线**：`LLM.rerank()` 与一切模型代理默认严禁访问私网 RFC1918、环回、CGNAT 与云元数据 IP（`169.254.169.254`）、非法协议或自动跟随重定向（强制 `follow_redirects=False`），DNS 解析失败时一律 fail-closed 拒连（仅在“允许连接局域网服务”显式开关开启后方允许放行局域网私有服务）；日志、`traces`、诊断包、前端配置与同步包中严禁出现明文 API Key、Token 或局域网回环明文地址（2026-12-07/08 定稿）。
  - 原因：防止通过自定义 Reranker 地址探测内网敏感服务或泄露用户密钥（`KW-166`）。
  - 检查方式：`pytest tests/test_audit_report_fixes.py -k "reranker_api_privacy or ssrf or redact_traces"`。
- **L-05 · 模块职责与单一真相源（SSOT）解耦红线**：知识库模块严禁直接 `UPDATE concepts SET mastery=...` 篡改掌握度、严禁修改学习计划 `plans`/`goals`，也严禁介入教学风格、L1–L3 规则裁决或直接覆盖用户 `vault/*.md` 笔记文件；仅通过 `graph.auto_link.sync_kb_to_graph()` 联动概念节点，且仅对带递增章节编号文档建立 `prereq` 边（`KW-035`）。
  - 原因：防止跨模块写冲突导致掌握度口径打架与伪先修边污染图谱（总架构红线 2）。
  - 检查方式：静态扫描 `backend/app/rag/` 确认零写入 `concepts.mastery`/`plans`/`goals`/`vault` 文件；运行 `test_wave2_planner_dedup_today_private_filter_graph_prereq_and_asr_lang`。
- **L-06 · 遵循 4 层正交规则与 `T1–T5` 模板边界**：RAG 证据与引用严格度严格属于 L4 客观资料边界，不得覆盖 L1 场景模式硬规则；严禁在无 `<sources>` 时伪造 `[1]` 引用编号（包括 `mock.py` 离线模型），未覆盖内容必须诚实声明资料未覆盖（2026-12-11 定稿）。
  - 原因：防止模型假造出处破坏学习者对溯源系统的信任（`KW-086`、`KW-102`）。
  - 检查方式：运行 `test_mock_provider_zero_sources_never_fabricates_citation` 与 `test_t1_to_t5_assembler_whitelist_contracts`。
- **L-07 · 资料商城卸载不得误删用户自有同名知识库**：通过资料商城复用已有同名知识库导入文档时，安装记录 `created_container` 必须为 `False`，卸载严禁删除容器本身，仅允许移除本包导入条目（2026-12-09 定稿、`KW-048`）。
  - 原因：防止卸载开放内容包连带销毁用户手工上传的个人教材。
  - 检查方式：`pytest tests/test_store_mall.py -k "b3 or b4"` 校验卸载后用户原有库与文档 100% 留存。
- **L-08 · 无打扰推荐与模式分流约束**：`mode="search"` 严禁混入当前会话旧消息或画像，确保搜索纯净；`mode="recommend"` 在输入框草稿变化时仅展示轻提示条，不得在未获用户授权前强制篡改已手动勾选的 `sessions.kb_ids`；切会话回调必须校验当前 `activeSid`/`splitSid` 与请求序号。
  - 原因：避免旧会话污染搜索结果或异步竞态将推荐库误挂到其他会话（`KW-069`、`KW-070`）。
  - 检查方式：`test_recommend_kbs_continuation_decay_pivot_and_fpr` 与前端快速切会话手工验收脚本。
- **L-09 · 平台解析边界与双端资产同步约束**：移动端离线无后端状态下不得伪称支持本地 PDF/DOCX/PPTX 二进制解析，须诚实标注支持 MD/TXT 并引导连接电脑同步（2026-12-08/11 定稿）；修改 `frontend/` 下任意参考库相关脚本后必须执行 `mobile/build_apk.bat`（内置 `npm run sync:web`）同步 `mobile/www/`。
  - 原因：避免手机端假报可用或重演 `KW-144` / `KW-071` 双端逻辑漂移。
  - 检查方式：比较 `frontend/js/chat_summary_kb_panel.js`、`studio_harness_panel.js`、`api.js`、`sync_manager.js`、`mobile_direct_llm.js` 与 `mobile/www/js/` 下同名文件的 SHA-256 哈希。
- **L-10 · 性能、体积与成本上限**：单文件上传不得超过 `50MB`；DOCX 解压 `word/document.xml` 不得超过 `200MB`；单次 `kb.search()` 返回 `k` 上限 `50`、重排候选上限 `20`；单次 `verify_answer()` 断言上限 `40` 条；`filter` / `rerank` / `verify` 均纳入 `_AUX_BG_TASKS`，受 `daily_usd_limit`、`daily_call_limit` 与 `aux_use_paid_model` 预算熔断护栏约束，超过日预算后不得继续调用付费云模型（`KW-087`）。
  - 原因：防止大文件 ZIP 炸弹拖垮本地服务或隐式后台调用引发费用膨胀。
  - 检查方式：`test_extract_text_formats` 体积超限单测、`test_wave2_budget_guard_anthropic_cache_write_and_usage_api`。
- **L-11 · 全站 UI 文案与视觉规范约束**：参考库与溯源界面的全部可见文案严禁出现彩色 Emoji、`【】`/`「」`/`［］` 等装饰括号或「审计/赋能/抓手」等工单腔；展开/收起箭头严格遵循镜像指向规则（向上开控件未展开 `⌄` → 展开 `⌃`；向下开控件未展开 `⌃` → 展开 `⌄`）；禁止毛玻璃与不可点击伪胶囊（2026-12-07/09/11 定稿）。
  - 原因：维护知络「Line & Inversion」视觉一致性与自然口语中文体验（`KW-097`）。
  - 检查方式：前端静态词表扫描与 1280×800 / 360×780 视觉走查。
- **L-12 · 环境与端口隔离约束**：自动化验证与排障严禁影响宿主机 `8765` 正式服务与 `8767` 保留端口，也严禁在测试中直接写入用户真实 `backend/data/kw.sqlite` 或调用破坏隔离的 `monkeypatch.undo()`（2026-12-07 定稿、`KW-033`、`KW-175`）。
  - 原因：保护用户真实 31 库数据资产与常驻运行环境。
  - 检查方式：所有测试通过临时 `KW_DATA` 目录与隔离高位端口运行。
- **L-13 · 公开网页 / PDF 文献参考箱接入草稿箱与合规爬虫红线（ADR 0007 / G-13）**：严禁绕过登录、验证码、防盗链或付费墙抓取受保护站点或商业闭源教材；通过公共教育网页与公开 PDF 文献参考箱抽取的讲义摘要、笔记与自编题，在获得用户于 `drafts` 草稿箱审阅确认前严禁静默写入正式知识库、题库或掌握度真值，且入库条目必须完整保留 `source_url` 与开源许可署名。
  - 原因：防止未核验网络抽取污染个人知识资产与触发版权/风控合规风险。
  - 检查方式：检查抽取接口落库目标为 `drafts`（`status="pending"`），未经确认时 `kb.list_documents()` 零新增。
- **L-14 · 日常问答极速档与后台本地模型禁止唤醒锁（ADR 0005）**：`chat` / `tutor` / `quiz` 日常问答默认路径严禁触发串行小模型精筛与压缩；向量补算与后台精筛在用户未显式选中本地模型时严禁私自唤醒本地 Ollama。
  - 原因：保障日常问答首字响应速度与设备算力可控，防止后台偷跑拉满 CPU/风扇。
  - 检查方式：运行 `test_daily_chat_zero_llm_fast_rag_mode` 与后台本地模型锁单测验证唤醒次数为 `0`。

---

## 8. 测试方法与技巧

### 8.1 自动化测试

#### 已有回归测试（2026-12-12 实测全量通过）

1. [backend/tests/test_rag.py](../../backend/tests/test_rag.py)（16 项用例）：
   - `test_extract_text_formats`（md / txt / html / docx / csv / json 抽取、坏格式/超限/加密拦截）
   - `test_extract_pdf_pages`（PDF 分页页码抽取与加密 PDF 拦截）
   - `test_kb_crud_and_cascade`（知识库增删改查与级联清理 `chunks`/`chunks_fts`）
   - `test_add_document_chunks_and_embeddings`（文档切块、保尾、嵌入与 `meta` 字段）
   - `test_contextual_prefix`（Anthropic 上下文化前缀写入 `chunks.context` 与 `chunks_fts`）
   - `test_no_cloud_kb_skips_contextualize`（`allow_cloud=False` 跳过云端上下文化/嵌入与降级本地重排）
   - `test_hybrid_search_basic`（BM25 + 向量基础检索、短词 LIKE 回退、非法参数 400）
   - `test_rrf_fusion`（BM25 与向量 RRF `k=60` 精确分值融合验证）
   - `test_rerank`（LLM 重排、得分翻转与异常输出回退本地重排）
   - `test_include_notes` / `test_include_notes_without_vault`（笔记三路融合与缺模块优雅降级）
   - `test_verify_answer` / `test_verify_fallback_and_normalize`（断言核查、1 基转 0 基归一化与启发式回退）
   - `test_citation_check`（越界 `[n]`、未使用来源、代码块与 `[0, 1]` 数学区间豁免）
   - `test_api_flow`（全套 REST API 往返、混合多文件上传部分成功与 `errors` 收集）
   - `test_recommend_kbs_continuation_decay_pivot_and_fpr`（S7 零 Token 路由全场景回归：续聊、切题、闲聊零误报、PID 消歧、否定从句、代码堆栈、自定义非 CS 学科泛化与 FTS5 极端字符防护）
2. [backend/tests/test_audit_report_fixes.py](../../backend/tests/test_audit_report_fixes.py)（5 项 RAG/KB 专项用例）：
   - `test_private_folder_isolation_across_all_channels`（`_private` 六通道隔离含 `/api/kb/from-notes`）
   - `test_allow_cloud_false_kb_blocked_for_cloud_chat_context`（云端主对话上下文与 `search_kb` 拦截 `allow_cloud=False`）
   - `test_api_contracts_skills_graph_summaries_memory_delete_and_kb_recommend`（`/api/kb/recommend` 路由与契约验证）
   - `test_wave3_reranker_api_privacy_and_local_multi_signal`（独立 Cross-Encoder API、SSRF 拦截、`allow_cloud=False` 隐私隔离与 `local_rerank_score`）
   - `test_kb_refresh_and_sync_rich_kb_and_graph`（`POST /api/kb/refresh` 增量补同步笔记与同步包 `chunk_count` 校验）

运行命令：

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest tests/test_rag.py tests/test_audit_report_fixes.py -q
```

#### 建议新增自动化用例（三元组：用例名 · 输入 · 预期）

| 用例名 | 输入 | 预期 |
|---|---|---|
| `test_update_kb_name_invalidates_router_cache` | 新建库 A 触发一次 `recommend_kbs()` 预热缓存，随后调用 `PUT /api/kb/{id}` 将库名改为「量子力学导论」并立即查「量子力学」 | `recommend_kbs()` 首次即命中更名后的库 A，验证路由缓存随元数据改动失效 |
| `test_no_mock_embed_written_to_chunks_or_note_embeddings` | 未配置真实 `embed` 模型或模拟 `embed_texts()` 抛瞬时异常时入库文档与执行笔记检索 | `chunks.embedding` 与 `note_embeddings` 中写入 `mock_embed` 伪向量的记录数为 `0`；FTS5/BM25 关键词检索正常命中，且文档进入后台安全补算队列 |
| `test_background_embed_backfill_skips_unselected_ollama` | 存在本地 Ollama 模型但未显式选定为主路由或 `embed` 路由，触发缺失向量后台补算任务 | 本地 Ollama 请求次数为 `0`；用户主动选中真实云端或本地 `embed` 模型后补算完成率 `100%` |
| `test_web_pdf_reference_box_stages_drafts_with_provenance` | 从公共教育网页或公开 PDF 文献参考箱解析讲义卡片 | 抽取条目写入 `drafts`（`status="pending"`）且保留 `source_url` 与署名；确认前 `kb.search()` 召回数为 `0`，确认入库后可追溯原文出处 |
| `test_sync_and_mobile_direct_exclude_allow_cloud_false` | 创建 `allow_cloud=False` 库与 `allow_cloud=True` 库，调用外部云端同步导出及手机直连上下文装配 | 外部云同步包与云端直连上下文均零包含 `allow_cloud=False` 切块原文，局域网配对同步恢复后 `allow_cloud` 仍为 `False` |
| `test_airgapped_mode_decoupled_from_allow_cloud_false` | 分别单独设置单库 `allow_cloud=False` 与全局 `airgapped_offline_mode=True` 执行检索与重排 | 仅设单库 `allow_cloud=False` 时其它公开库仍可正常使用云端 Reranker/Embed；设 `airgapped_offline_mode=True` 后全部云端出网归 `0` |
| `test_verify_and_citations_persisted_in_message_meta` | `strictness="strict"` 会话挂载知识库发问，生成含 `[1]` 与越界 `[9]` 的回复 | SSE 推送 `citations.out_of_range == [9]` 与 `verify.claims`，结束后 `GET /api/chat/sessions/{sid}/messages` 的 `meta` 保留完整 `citations` 与 `verify` |
| `test_context_cache_busts_on_strictness_change` | 同会话相同问题先以 `balanced` 调 `context.build()`，再切为 `strict` 再次调用 | 第 2 次 `report["cached"]` 为 `False` 且 `delta_mode` 为 `False` |
| `test_daily_chat_zero_llm_fast_rag_mode` | 挂载 2 个库且候选 > 6 条，默认日常 `chat`/`tutor`/`quiz` 模式运行 `context.build()` | 额外辅助 LLM 调用次数为 `0`，粗筛与本地直排耗时 `< 50ms`；切入 `reading` 模式后按精读开关执行精筛并提示耗时 |
| `test_kb_recommend_session_dismiss_persists` | 前端推荐条点击某库 `×` 屏蔽后，清空重打同主题并打开挂载弹窗 | 同会话内该库降权或不再弹条推荐，切换新会话后恢复 |
| `test_rerank_api_integrated_in_context_and_search_kb` | 配置非 mock `routes["rerank"]` 与公开/隐私两库，触发 `context.build()` 与 `search_kb` | 公开片段经 Reranker 排序，隐私片段走 `local_rerank_score`，云端请求体零私密原文 |
| `test_rag_30_probe_mrr_and_hallucination_regression` | 30 道覆盖高数/线代/408/嵌入式的标准探针跑 `recommend_kbs` + `search` + `verify_answer` | 路由 `Hit@1 ≥ 93%`、检索 `MRR@5 ≥ 0.85`、公式保留率 `≥ 97%` |

### 8.2 手工验收脚本

#### 桌面视口（`1280×800`）

1. **安装与检索测试**：打开「设置 → 参考资料库」，点击安装「数字电路与嵌入式开发知识库」；在下方混合检索框点击示例词 `STM32 NVIC 抢占优先级与 BSRR` → **预期**：安装提示成功、卡片显示 3 篇文档且检索在 300ms 内返回带 `#1` 编号的高相关切块。
2. **文件入库与异常拦截**：新建自定义库，先上传一个合法 `.md` 与一个加密 `.pdf` → **预期**：`.md` 正常入库并递增切块数，加密 `.pdf` 弹出「PDF 已加密，请先解密后再导入」且切块数不变。
3. **草稿自动推荐与切会话防竞态**：进入「对话」，输入「为什么主理想整环 PID 一定是 UFD」，停顿 500ms 观察输入框上方 → **预期**：出现 `#kb-rec-strip-0` 推荐「抽象代数与群论教材库」；输入后 200ms 内快速切换到另一会话 → **预期**：新会话输入框上方零残留旧会话推荐条。
4. **续聊承接与搜索纯净度**：在挂载或讨论过 Python 的会话中输入「我们继续」，点击工具栏「参考库」弹窗 → **预期**：弹窗顶部展示「自动推荐 · 基于『Python…』」；在弹窗搜索框输入「数据库」→ **预期**：仅展示数据库相关库，未混入 Python 会话主题。
5. **点击引用溯源与严格度切换**：挂载参考库发问，待回复含 `[1]` 后点击 `[1]` → **预期**：右侧检查器自动展开并切至「参考来源」，`[1]` 卡片呈强调色高亮并显示原文摘录；打开调参弹窗切换为 `⊢ 只看所选资料` 问库外冷门问题 → **预期**：回复明确提示资料未覆盖。
6. **手动刷新同步**：在「笔记」新建一篇普通笔记与一篇 `_private/机密.md`，回到参考资料库点击「刷新」→ **预期**：提示新增同步 1 篇笔记，检索「机密」返回 0 条结果。

#### 手机视口（`360×780`）

1. **窄屏弹窗与推荐条布局**：在 `360×780` 打开对话页输入专业关键词，点击工具栏「参考库」→ **预期**：推荐条与弹窗卡片宽度 `<= 360px` 零横向滚动条，按钮与切块计数无折行溢出，与中下方圆形功能球保持安全净空。
2. **窄屏引用溯源**：点击回复中的 `[1]` 徽标 → **预期**：右侧/底部检查器抽屉滑出显示「参考来源」高亮卡片，关闭抽屉后对话区恢复完整可视高度。
3. **手机离线无后端参考库**：断开后端进入手机离线态，打开「设置 → 参考资料库」→ **预期**：显示「手机离线可用」与「刷新」「从电脑同步资料」按钮；点击「新建知识库」→「粘贴文本入库」→ 点击「检索证据 →」→ 点击「查看资料列表」与「阅读原文」→ **预期**：全流程无报错，可完整预览 Markdown 正文；点击上传 `.pdf` 时提示需在电脑端导入后同步。

### 8.3 边界与故障注入

| 场景类别 | 构造方式 | 预期系统行为 |
|---|---|---|
| **空数据** | 空 SQLite 库（0 KB、0 文档、0 笔记）执行 `/api/kb/recommend`、`/api/kb/search`、`/api/kb/from-notes` | `recommend` 返回 `source="empty"`；`search` 返回 `fallback_mode=true, results=[]`；`from-notes` 返回 HTTP 400 可读提示 |
| **大数据量与大文件** | 31 库 23,641 切块并发查询；上传 51MB 文件或 201MB 恶意膨胀 DOCX | 31 库热推荐 `< 15ms`、单库检索 `< 20ms`；超限文件返回 HTTP 400 且内存无暴涨 |
| **断网 / 手机离线** | 断开外网或关闭本地后端服务 | 路由与 BM25/本地向量完全离线可用；手机端走 IndexedDB `searchLocalKbOffline()` 兜底 |
| **模型超时、未配向量与畸形返回** | 未配置真实 `embed` 或 Mock `embed` 抛 `ConnectError`、`rerank` 返回 HTTP 500、`verify` 返回非 JSON 文本 | 停用 `mock_embed` 写入并走零体积 FTS5/BM25 关键词检索且登记补算队列；`_rerank` 退回 `local_rerank_score`；`verify_answer` 退回 `heuristic_verify`，全程零 500 崩溃 |
| **并发写与跨端竞争** | 并发执行文档入库 + `/api/kb/refresh` + 对话读取检索 | SQLite `WAL` + `busy_timeout=5000` + `db.tx()` 嵌套保存点保障无 `database is locked` 错误 |
| **权限、隐私与纯断网双开关** | 设单库 `allow_cloud=False` 或开启 `airgapped_offline_mode=True`；将 Reranker `base_url` 指向 `169.254.169.254` 或私网 IP | `allow_cloud=False` 仅拦截该库进云端及云同步/手机直连云模型；`airgapped_offline_mode=True` 切断全站云端外发；SSRF 地址立即抛 `ProviderError` 并记入脱敏 `traces` |
| **中/英/日三语切换** | 将回复语种依次切为 `zh` / `en` / `ja` 并以 `strict` 模式提问 | 系统按三语注入对应严格度指令，且英文/日文查询可召回中文教材切块并以目标语种附 `[n]` 回答 |
| **减少动态效果** | 系统开启 `prefers-reduced-motion: reduce` 后开关推荐条、参考库浮窗与来源抽屉 | 控件即时显隐无弹性位移闪烁，焦点与滚动定位正常 |

### 8.4 调试与排障技巧

1. **OpenAPI 与接口直测**：服务运行后访问 `http://127.0.0.1:8765/docs` 展开 `kb` 分组，直接调用 `/api/kb/recommend`（可切换 `mode="recommend"` 与 `"search"` 对比 `source`、`score`、`reason`、`matched_terms`）、`/api/kb/search`（切换 `rerank: true/false` 对比 `rrf_score` 与 `rerank_backend`）、`/api/kb/chunks/{chunk_id}` 与 `/api/kb/verify`。
2. **只读 SQLite 诊断命令**：排查切块数量、向量维度混用与 `traces` 耗时（只读打开，不影响运行库）：
   ```powershell
   cd backend; .\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('file:data/kw.sqlite?mode=ro', uri=True); print('kbs/docs/chunks:', c.execute('SELECT (SELECT COUNT(*) FROM knowledge_bases),(SELECT COUNT(*) FROM documents),(SELECT COUNT(*) FROM chunks)').fetchone()); print('recent_rerank_verify:', c.execute(\"SELECT name, model_id, latency_ms, error FROM traces WHERE name IN ('rerank','verify','embed','contextualize') ORDER BY created DESC LIMIT 10\").fetchall())"
   ```
3. **浏览器 DevTools 排障**：
   - **Network 面板**：过滤 `/api/kb/recommend` 检查 `Request Payload` 是否携带真实 `session_id`（确认非 `null` 或 `local-*`）及响应 `score` 是否达到 `6.5` 展示门槛；过滤 SSE 流检查 `sources`、`citations`、`verify` 事件载荷；
   - **Console / Breakpoints**：在 `chat_summary_kb_panel.js` `scheduleDraftKbRecommend` 回调行打断点核对 `liveSlotSid === curSid`；手机离线态在 Application → IndexedDB 检查 `latest` 同步包中的 `kbs` 与 `kb_docs` 条数。
4. **测试数据构造技巧**：参考 [test_rag.py](../../backend/tests/test_rag.py) 中的 `make_docx()` 内存生成 DOCX 夹具与多学科微库构造（含 1 个未硬编码非 CS 自定义库如药理学/有机化学验证零配置泛化）；使用独立临时 `KW_DATA` 目录复现，避免污染正式数据库。

---

## 9. 参考项目与可借鉴点

| 名称 | 类型 | 真实链接 | 具体借鉴点 | 对应本方案章节 |
|---|---|---|---|---|
| **Anthropic Contextual Retrieval** | 官方技术文档 | https://www.anthropic.com/news/contextual-retrieval | 「上下文化切块 + BM25 + 向量 RRF + Rerank」组合架构，将长文档检索失败率降低 49%–67%，直接启发本方案 `contextual` 并发前缀生成与混合重排管线 | 第 3.2、3.4、3.5 节 |
| **OSU-NLP-Group / HippoRAG** | 开源项目 | https://github.com/OSU-NLP-Group/HippoRAG | 利用知识图谱实体种子 + Personalized PageRank 扩散实现零 Token 多跳关联聚合，直接启发 Stage 1 通道 2 的 `_graph_ppr_router_scores` 与 C++17 PPR 加速 | 第 3.3 节 |
| **Shokouhi (ECIR 2007) CRCS** | 标准论文 | https://doi.org/10.1007/978-3-540-71496-5_17 | 联邦检索中心排序集合选择（Central-Rank-Based Collection Selection），以指数秩衰减 `exp(-beta*rank)` 与集合规模归一化解决大库碾压小库问题，对应 Stage 2 `_crcs_fts_router_scores` | 第 3.3 节 |
| **Cormack, Clarke & Büttcher (SIGIR 2009) RRF** | 标准论文 | https://doi.org/10.1145/1571941.1572114 | 倒数排名融合 `1/(k+r)`，无需对齐 BM25 与余弦相似度量纲即可稳健合并多路召回结果，对应 `util.rrf(..., k=60)` | 第 3.4 节 |
| **FlagOpen / FlagEmbedding (BGE Reranker)** | 开源项目 | https://github.com/FlagOpen/FlagEmbedding | 中英多语言 Cross-Encoder 重排标杆模型族（如 `bge-reranker-v2-m3`）与统一 `/rerank` 接口范式，对应 `routes["rerank"]` 与 `LLM.rerank()` 适配 | 第 3.5 节 |
| **asg017 / sqlite-vec** | 开源项目 | https://github.com/asg017/sqlite-vec | 单文件纯 C 零依赖 SQLite 向量检索扩展（`vec0` 虚拟表），支持事务化增删与多维隔离，作为大库演进替代全量内存 NumPy 扫描的候选方案 | 第 3.8 节 |
| **Google NotebookLM** | 标杆产品 | https://notebook.google.com | 多来源资料库按需勾选挂载、内联数字徽标 `[n]` 点击联动原文高亮摘录、资料未覆盖诚实提示的交互心智标杆 | 第 3.6、4 节 |
| **ChunkViz** | 动画与交互站 | https://github.com/gkamradt/ChunkViz | 交互式文本切块与重叠边界可视化演示工具（在线站 https://chunkviz.up.railway.app/ ），可直观评估不同 `chunk_size` 与 `overlap` 对公式与段落截断的影响 | 第 3.2、6、8.4 节 |

---

## 10. 历史问题与踩坑记录

本模块完整问题明细与跨模块关联索引见 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md)（其中 `07` 专项直接归属 9 条：`KW-065`–`KW-073`，强关联跨模块 6 条）：

| 问题编号 | 归属与状态 | 核心问题摘要 | 沉淀教训与工程防线 |
|---|---|---|---|
| [`KW-065`](./21_项目问题与错误全量汇总.md) | `07` · 部分修复 | 无外部库时检索静默空白；早期教材漏科、下载遇 403/404/损坏 PDF 与 3 份跨库重复 | 空库强制走笔记/记忆回退并引导建库；批量建库脚本内置 PDF 魔数/页数校验、多镜像重试与 SHA-256 跨库去重 |
| [`KW-066`](./21_项目问题与错误全量汇总.md) | `07` · 已修复 | 早期引文核查比例偏离与混合多文件上传契约断言失败 | 固化混合格式上传「合法入 `documents` + 异常入 `errors`」契约与离线核查单测 |
| [`KW-067`](./21_项目问题与错误全量汇总.md) | `07` · 已修复 | 分块丢尾、二字医学词与 `C++`/`.NET` 丢失、加密 PDF 未拦截及头部硬截断切丢 15.3% 公式 | `chunk_text` 增 `has_new` 保尾、分词保留符号词与短词 LIKE 兜底、`ingest` 拦加密 PDF、全链路统一用 `excerpt_around_query()` 居中抽窗（丢词率降至 2.4%） |
| [`KW-068`](./21_项目问题与错误全量汇总.md) | `07` · 待核销 | 2026-12-10 体检记录到对话侧发 `GET /api/kb/search` 报 404（后端仅注册 `POST /api/kb/search`） | 2026-12-12 全仓核查前端现存调用点（`studio_harness_panel.js:2310`）均已走 `POST`；需建立 OpenAPI 路径与方法自动巡检防回退 |
| [`KW-069`](./21_项目问题与错误全量汇总.md) | `07` · 已修复 | 智能自动推荐多轮失准：旧会话污染、续聊 `0/6` 全败、`mock_embed` 假质心致 85.7% 误报与 6 类误判 | 彻底分流 `search` 与 `recommend`，上线 S7 零 Token 级联快融合（停用 `mock_embed` 质心、隔离助手回复、PID 消歧、C++17 PPR、惰性 CRCS），112 用例实测 `Hit@1 98.3%`、`FPR 0%` |
| [`KW-070`](./21_项目问题与错误全量汇总.md) | `07` · 部分修复 | `goals.status` 列名错写 SQL 静默吞错、`_CENTROID_CACHE` 缺 `db_path`、切会话竞态与未接入回合内自动检索 | 已修 `WHERE active=1`、补 `db_path` 签名且前端补齐 `liveSlotSid === curSid` 校验；仍需补充 `update_kb` 改名清缓存与可选回合内自动只读检索 |
| [`KW-071`](./21_项目问题与错误全量汇总.md) | `07` · 部分修复 | 推荐弹窗刷新漏同步来源标签、草稿推荐漏传 `session_id`、点 `×` 屏蔽同会话复推 | 桌面 `frontend/` 已修前两项；需同步至 `mobile/www/` 并补齐会话级屏蔽集合 |
| [`KW-072`](./21_项目问题与错误全量汇总.md) | `07` · 已修复 | 参考库缺手动刷新入口、手机离线缺 `chunk_count` 与检索/阅读/CRUD 报错 | 新增 `POST /api/kb/refresh` 与全套手机离线参考库 CRUD/检索/阅读原文能力 |
| [`KW-073`](./21_项目问题与错误全量汇总.md) | `07` · 已修复 | 缺独立 Cross-Encoder Reranker 路由与隐私态高质量本地重排 | 上线 `routes["rerank"]`、`LLM.rerank()`（带 SSRF 防护）与四维 `local_rerank_score()` 三级回退 |
| [`KW-016`](./21_项目问题与错误全量汇总.md) / [`KW-059`](./21_项目问题与错误全量汇总.md) | `01`/`06` · 部分修复 | 点击 `[1]` 溯源偶发被逻辑链面板锁死；记忆归因弹窗曾错取 RAG 片段 | 引用点击显式解除逻辑链锁定；严格区分记忆归因与 RAG `sources` 数据槽 |
| [`KW-062`](./21_项目问题与错误全量汇总.md) / [`KW-064`](./21_项目问题与错误全量汇总.md) | `06` · 已修复/未修复 | 次轮动态上下文去重曾误清空 `<sources>`；日常轻问答默认串行 `ai_filter`+`ai_compress` 拖慢首字 | 已取消次轮置空并补全 `cache_scope` 大部分维度；日常轻问答切换零 LLM 直排排入后续收口 |
| [`KW-144`](./21_项目问题与错误全量汇总.md) / [`KW-167`](./21_项目问题与错误全量汇总.md) | `17`/`20` · 未修复/已修复 | `frontend/` 与 `mobile/www/` 7 个文件漂移（含 `chat_summary_kb_panel.js`）；早期 `allow_cloud=False` 与 `_private` 存在绕过 | 发版强制经 `mobile/build_apk.bat` 同步资产；同步通道与手机直连需补齐 `allow_cloud=False` 过滤 |

---

## 11. 计划与实码差异及待办

### 11.1 计划与实码差异对照表（2026-12-13 校准核验）

| 核验项 | 现状（2026-12-12 实码与旧版描述） | 目标校准态（2026-12-13 v6.0 & ADR 0005/0007） | 处理结论 |
|---|---|---|---|
| **冷启动向量与 `mock_embed` 落库** | 实码 [kb.py:29,300,305](../../backend/app/rag/kb.py#L29)、[registry.py:1285](../../backend/app/providers/registry.py#L1285) 与 [store.py:1170-1196](../../backend/app/vault/store.py#L1170-L1196) 在无真向量或异常时回退写入 `mock_embed`（256 维，`mock.py:22`；原 07 误写 384 维）至 `chunks` / `note_embeddings` | 安装包保持轻量化零内置大模型；停用写入 `mock_embed` 伪向量至 `note_embeddings` 与 `chunks`，改用纯本地 FTS5/BM25 关键词检索兜底并入后台安全补算队列（受本地模型锁门控） | 修正维数为 256 维并列入 §11.2 P0 改造 |
| **日常问答检索默认档位** | [seed.py:11-12](../../backend/app/harness/seed.py#L11-L12) 默认 `ai_filter=True, ai_compress=True`，`context.py` 在日常对话候选 `>6` 时串行调用 `filter` 小模型（`KW-064`） | `chat` / `tutor` / `quiz` 日常问答默认启用零额外 LLM 直排极速档位（BM25 + 真实向量 RRF + 轻重排 `<50ms`），界面清晰区隔「极速日常问答」与「深度精读（`reading` / 手动精筛压缩）耗时提示」 | 列入 §11.2 P0/P1 收口 |
| **`allow_cloud=False` 与 `local_only` 分治** | [api/system.py:221](../../backend/app/api/system.py#L221) 将内容隐私与整机断网混为 `privacy.local_only`；[api/sync.py:408-430,983](../../backend/app/api/sync.py#L408-L430) 导出全库且恢复硬编码 `allow_cloud=True`；[mobile_direct_llm.js:1395-1414](../../frontend/js/mobile_direct_llm.js#L1395-L1414) 未过滤 `allow_cloud === false` | 明确拆分单库 `allow_cloud=False` 内容隔离与全局 `airgapped_offline_mode` 纯断网；外部云同步与手机直连云模型拦截 `allow_cloud=False` 切块，局域网加密同步保留原值 | 列入 §11.2 P0 安全待办 |
| **公开网页 / PDF 文献参考箱入库边界** | 早期缺少公共教育网页与公开 PDF 文献参考箱入库草稿箱审核溯源路径约定 | 新增公共教育网页/公开 PDF 文献参考箱入口（免登录、合规抽取），抽取结果统一先入 `drafts` 草稿箱保留 `source_url` 与署名，确认后再入库 | 已写入 §1、§3.2、§7 `L-13` 并列入待办 |
| **支持入库格式** | Mermaid 图曾写作 `PPT`，实际不支持 `.ppt`/`.pptx` | [ingest.py:29-39](../../backend/app/rag/ingest.py#L29-L39) `SUPPORTED_EXTS` 为 9 种扩展名（含 HTML/CSV/JSON），`.pptx` 作为 P2 选配 | 本文已按实码对齐，`.pptx` 保留 P2 |
| **重排第 2 级模型路由** | 早期文档写第 2 级用 `rerank` LLM 打分 | [kb.py:558-605](../../backend/app/rag/kb.py#L558-L605) 第 1 级 `rerank` API → 第 2 级 `filter` LLM → 第 3 级 `local_rerank_score` | 本文第 2、3.5 节已对齐三级架构 |
| **严格度界面文案** | 早期文档写 `⊢ 严格公理` 等术语 | [ui.js:177-181](../../frontend/js/ui.js#L177-L181) 实为 `⊢ 只看所选资料` / `≈ 资料优先并适当补充` / `∞ 自由拓展讲解` | 本文第 3.6 节已对齐实码 |
| **单库属性前端暴露** | 建库弹窗仅暴露 `name` 与 `description`，卡片缺 `allow_cloud`/`contextual`/`chunk_size` 编辑项 | 在 `studio_harness_panel.js` 补齐单库编辑与建库 `allow_cloud` 开关及进阶切片配置 | 列入 §11.2 P0 待办 |
| **核查与引用事件前端消费** | [chat_view.js:4049-4059](../../frontend/js/chat_view.js#L4049-L4059) 错读 `ev.missing`、`ev.ok`/`ev.note`；[agent.py:2063](../../backend/app/harness/agent.py#L2063) 未持久化 `citations`/`verify` | 修复前后端字段契约，将 `citations` 与 `verify` 写入 `messages.meta` 并在 UI 呈现断言核查清单 | 列入 §11.2 P0 待办 |
| **草稿推荐竞态与双端漂移** | 桌面 `chat_summary_kb_panel.js:754` 已修 `liveSlotSid !== curSid`，但 `mobile/www/js/chat_summary_kb_panel.js` 仍落后 | 执行 `mobile/build_apk.bat` 消除包含该文件在内的 7 处资产漂移 | 列入 §11.2 P0 待办 |
| **缓存失效与指标口径** | `kb.update_kb()` 改名未调 `invalidate_router_cache()`；`context.py` `cache_scope` 缺 `strictness`；实测 31 库热推荐 `4.40ms`、单库 `5.40ms` | 补齐改名缓存失效与 `strictness` 缓存键 | 列入 §11.2 P1 待办 |

### 11.2 优先级待办清单

#### P0（高优修复 · 轻量化无伪向量、隐私双控、契约与双端一致）

1. **停用 `mock_embed` 写入 `note_embeddings`/`chunks` 并建立后台安全补算队列（ADR 0005）**：
   - 修改 `backend/app/rag/kb.py`（`_embed_for_kb` 与 `_vector`）、`backend/app/vault/store.py`（`semantic_search`）与 `backend/app/providers/registry.py`（`embed_texts`）：未配置真实 Embedding 模型或遭遇瞬时失败时，停止写入 `mock_embed` 256 维伪向量并清理存量伪向量，改由零体积 FTS5/BM25 关键词检索稳定作答；待接入真实云端或主动启用本地模型后按批安全补算向量（遵循 `allow_cloud`、`airgapped_offline_mode` 与后台本地模型锁）。
   - **验收标准**：新增 `test_no_mock_embed_written_to_chunks_or_note_embeddings` 与 `test_background_embed_backfill_skips_unselected_ollama` 全部通过。
2. **补齐同步通道、手机直连 `allow_cloud=False` 硬拦截与 `airgapped_offline_mode` 拆解**：
   - 拆分 `privacy.local_only` 为单库/单目录内容隔离与全局 `airgapped_offline_mode`；修改 `backend/app/api/sync.py` 恢复逻辑保留 `allow_cloud` 原值（外部云同步排除 `allow_cloud=False` 库正文），并在 `frontend/js/mobile_direct_llm.js` `retrieveLocalStudyContext()` 中对云端直连模型跳过 `allow_cloud === false` 知识库文档。
   - **验收标准**：新增用例验证外部云同步与手机直连云模型请求体中 `allow_cloud=False` 切块原文出现次数为 `0`，局域网同步恢复后 `allow_cloud` 保持 `False`，双开关解耦测试通过。
3. **日常问答切换极速零 LLM 直排默认档位并区分精读耗时提示（`KW-064`）**：
   - 在 `context.py`、`tools.py` 与 `seed.py` 中将 `chat`/`tutor`/`quiz` 默认路径收口为「BM25 + 真实向量 RRF + `local_rerank_score` / 独立 `routes["rerank"]` 毫秒直排（0 额外聊天/过滤小模型）」，仅在 `reading` 模式或显式开启精读精筛压缩时调用 `ai_filter`/`ai_compress` 并在界面清晰标注预期耗时增加。
   - **验收标准**：`test_daily_chat_zero_llm_fast_rag_mode` 验证日常问答挂载多库且候选 `>6` 条时，额外小模型调用次数为 `0` 且总耗时 `< 50ms`。
4. **修复前端 SSE `citations` / `verify` 字段失配并落地核查持久化与展示**：
   - 在 `backend/app/harness/agent.py` 将 `citations` 与 `verify` 写入 `messages.meta`；修正 `frontend/js/chat_view.js` 监听 `ev.out_of_range` 越界提示，并在消息底部与右侧「参考来源」面板展示 `supported_ratio` 与逐条断言核查状态（含无依据句高亮提示）。
   - **验收标准**：`strict` 模式下回答生成后显示核查通过率与逐条依据，越界 `[99]` 触发明确 Toast 警告，刷新页面后核查结果完整保留。
5. **参考资料库前端暴露 `allow_cloud` / `contextual` / `chunk_size` 配置项与公开网页/PDF 参考箱草稿门禁**：
   - 在 `frontend/js/studio_harness_panel.js` 补齐单库「允许云端模型读取（`allow_cloud`）」日常开关（关闭后卡片显示「仅本地」徽标）及折叠进阶选项（`contextual`、`chunk_size`）；建立公共网页/公开 PDF 文献参考箱入库先停靠 `drafts` 草稿箱保留 `source_url` 与署名再由用户确认写库的流水线。
   - **验收标准**：桌面与手机端均可在 UI 切换单库 `allow_cloud=False` 并持久化；公开网页/PDF 抽取条目先落 `drafts` 经用户确认后再入 `documents`。
6. **同步 `frontend/` 与 `mobile/www/` 双端资产**：
   - 执行 `mobile/build_apk.bat`（内部调用 `npm run sync:web`）同步包含 `chat_summary_kb_panel.js` 在内的 7 个漂移文件。
   - **验收标准**：`frontend/js/` 与 `mobile/www/js/` 中本模块涉及的 5 个 JS 文件 SHA-256 哈希 100% 一致，手机端草稿推荐携带真实 `session_id`。

#### P1（体验与性能深化）

7. **修复元数据缓存盲区与 `strictness` 缓存键**：
   - 在 `kb.update_kb()` 变更 `name`/`description` 时主动调用 `invalidate_router_cache()`；在 `context.py` `cache_scope` 中补入 `strictness`。
   - **验收标准**：改名后首次推荐即命中新名称；同会话由 `balanced` 切 `strict` 重复同问触发重算（`cached: false`）。
8. **会话级推荐屏蔽持久化与可选回合内自动只读挂载（`KW-070`、`KW-071`）**：
   - 将推荐条点击 `×` 的屏蔽库 ID 存入当前会话级映射（同会话重开弹窗或续输入不再复推）；新增默认关闭的可选开关「自动按高置信推荐只读检索」。
   - **验收标准**：点击 `×` 后同会话重输同主题 0 复弹，新会话恢复；开启自动只读开关后不修改手动 `kb_ids` 即可在当轮检索高置信库。
9. **核销 `KW-068` 并建立 OpenAPI 前后端方法契约巡检**：
   - 将 `/api/kb/*` 前后端路径与 HTTP 方法一致性纳入自动巡检脚本，确保全仓零残留 `GET /api/kb/search`。
   - **验收标准**：巡检脚本运行退出码为 `0`，覆盖全部 15 个 `/api/kb/*` 端点。

#### P2（中长期演进）

10. **扫描版 PDF 本地轻量 OCR 与 `.pptx` 讲义抽取支持**：
    - 在 `ingest.py` 中接入可选本地 RapidOCR 应对纯图片影印教材，并扩展 `.pptx` 幻灯片文本与备注抽取。
    - **验收标准**：10 页纯图片扫描 PDF 与标准 `.pptx` 讲义入库后均可命中关键词 Top 3。
11. **向量索引向 `sqlite-vec` 演进与 30–50 题 RAG 评测基准**：
    - 评估并落地 `sqlite-vec` 按嵌入维度事务化存储；建设 30–50 道覆盖数学/计算机/嵌入式的标准检索与核查探针集固化进回归门禁。
    - **验收标准**：10 万切块基线向量检索 `< 40ms`，基准集 MRR@5 与事实核查准确率有版本化趋势报表。
