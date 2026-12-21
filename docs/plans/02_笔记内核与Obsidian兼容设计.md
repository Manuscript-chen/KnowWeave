# 专项子方案 02：笔记内核与 Obsidian 兼容资产库设计

| 文档属性 | 内容说明 |
|---|---|
| **隶属总框架** | [知络总架构与板块规划书](../总架构与板块规划书.md) |
| **分工定位** | 负责笔记板块（`notes`）的本地磁盘唯一真相源存储核、Obsidian 双向兼容解析与无损多编码读取、增量双链与标题标签互查索引、默认 `deep_logic` 的 8 套深度笔记风格与全 AI 产物统一草稿箱闸门、`watchfiles` 外部改盘热监听与未保存脏草稿优先保护、先问理解再纠偏融合、笔记与知识网双轨联动，以及收归 `VaultStore` 单一入口的私密与内部目录物理隔离墙 |
| **当前状态** | `[已落地]`（磁盘唯一真相源存储、无损多编码解码、Obsidian 语法解析与公式化学式加固、双链与标题标签互查、多级文件夹、无损归档与三键永久删除、默认 `deep_logic` 的 8 风格体系与全 AI 产物统一 `study_drafts` 草稿箱闸门、`watchfiles` 外部改盘热监听配合 `2.0` 秒自写回声抑制与 `#externalConflictModal` 脏草稿保护、精读融合、双轨掌握度与脉络叠览，以及 `VaultStore.is_isolated_path()` 统一隔离墙均已落地，并通过全仓 510 项测试、33 项离线评测与四层体检；剩余少量界面微调与 Phase 5 远期扩展见第 11 节） |
| **后端核心代码** | [store.py](../../backend/app/vault/store.py)、[parser.py](../../backend/app/vault/parser.py)、[watcher.py](../../backend/app/vault/watcher.py)、[drafts.py](../../backend/app/learn/drafts.py)、[config.py](../../backend/app/config.py)、[preferences.py](../../backend/app/preferences.py)、[api/notes.py](../../backend/app/api/notes.py)、[main.py](../../backend/app/main.py)、[session_end.py](../../backend/app/harness/session_end.py)、[seed.py](../../backend/app/harness/seed.py)、[tools.py](../../backend/app/harness/tools.py)、[checkpoints.py](../../backend/app/harness/checkpoints.py)、[auto_link.py](../../backend/app/graph/auto_link.py) |
| **前端核心代码** | [notes_view.js](../../frontend/js/notes_view.js)、[notes_panels.js](../../frontend/js/notes_panels.js)、[note_understand.js](../../frontend/js/note_understand.js)、[chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js)、[learn_view.js](../../frontend/js/learn_view.js)、[markdown.js](../../frontend/js/markdown.js) |
| **最后核验日期** | 2026-12-14（基于全仓四层 `scripts/preflight.py` 门禁：后端共 100 个 Python 文件与 88 个业务模块、11 个路由器与 305 条 OpenAPI 路由、52 张 SQLite 表且迁移版本为 4、前端含 47 个 ESM 模块且 `sync_web.mjs` 核验 48 项、63 个测试文件共 510 项测试、`eval_suite` 33 项全过、179 个双端网页资源文件 SHA-256 一致；工单 01 至 25 与 27 已关闭，工单 26 待人工签名打包与真机冒烟） |
| **关联子方案** | [00 编写规范](./00_计划书编写规范与统一模板.md)、[01 今日与对话联动](./01_今日与对话双向联动设计.md)、[03 知识网图谱](./03_知识网图谱与双证据真相源设计.md)、[04 练习测评](./04_练习测评、错题闭环与代码沙箱设计.md)、[05 资料商城](./05_资料商城与开放内容包生态设计.md)、[06 记忆上下文](./06_记忆系统与上下文工程设计.md)、[07 知识库路由与 RAG](./07_知识库选择、零Token路由与可信RAG设计.md)、[10 Harness 内核](./10_Agent_Harness工程内核与项目实战设计.md)、[11 预设与表达](./11_AI_Agent预设、分学科习惯与文字表达规范.md)、[18 跨端同步](./18_跨设备加密同步与备份还原设计.md)、[19 参数总字典](./19_全站可调参数总字典与场景调优手册.md)、[20 安全隐私与门禁](./20_安全隐私纵深、测试评测与工程质量门禁设计.md)、[21 问题汇总](./21_项目问题与错误全量汇总.md) |

---

## 1. 目标与验收效果

在长期学习与知识沉淀场景中，学习者既希望借助 AI 自动整理对话推导、反哺知识网并安排复习节奏，又不愿把多年积累的个人笔记锁死在私有数据库里。一旦学习者同时用 Obsidian 或外部编辑器修改本地文件，传统的数据库优先方案就会立刻面临三类典型冲突：其一是数据库副本与硬盘原稿脱节，外部编辑无法及时感知，甚至在热重载时把浏览器里尚未保存的长篇草稿静默冲掉；其二是 AI 生成总结、闪卡或大纲若未经审核直接落盘，容易以幻觉覆盖手写原稿；其三是私密笔记、记忆档案与跨端同步冲突副本若缺少统一物理隔离墙，就会沿着检索、图谱、附件或云端精读链路意外外泄。

基于上述矛盾，本方案确立本地磁盘 Markdown 文件夹为唯一真相源（File-SSOT），将 SQLite 严格限定为可随时无损重建的派生索引层。在此基础上，系统在存储内核层补齐原子写入、无损多编码读取、`watchfiles` 外部热监听与 `VaultStore` 统一隔离墙，在业务应用层建立全 AI 产物统一 `study_drafts` 草稿箱闸门、费曼精读融合闭环与前后端安全富文本渲染链路，从而兼顾零数据锁定、Obsidian 双向互通与资产安全可控。

为了使上述设计可量化、可验证，本模块确立以下 5 项核心验收指标：

1. **零数据锁定与可无损重建**：全部用户笔记以标准 UTF-8 Markdown（`.md`）与 JSON Canvas 1.0（`.canvas`）保存在 `vault_path` 磁盘目录。清空 SQLite 中的 `notes`、`note_links`、`notes_fts` 与 `note_embeddings` 四张派生表并执行 `POST /api/notes/reindex` 后，全部正文、YAML frontmatter、双链、标题大纲与标签索引必须 100% 恢复，且 500 篇中等篇幅笔记的全量重建耗时不超过 `2000ms`。
2. **Obsidian 互操作、热监听与脏草稿优先保护**：完整解析 YAML frontmatter、ATX 标题、层级 `#标签`、`[[目标#标题|别名]]`、`[[目标#^块id]]`、`![[附件]]`、可折叠 Callout、`$100-$200` 与 `$HOME` 严格公式豁免、`\ce{...}` 化学式以及裸 `\begin{aligned}` 环境。重命名或跨多级文件夹移动任意笔记后，全库正文引用同步重写且断链数为 `0`；外部 GBK、GB18030、UTF-16 与 UTF-32 文件无损读取且绝不改写原磁盘字节。后台 `watchfiles` 监听器以 `2.0` 秒自写回声抑制与 `(rel_path, disk_sha256)` 去重运行，在 Windows NTFS 下于 `1` 秒内推送 `GET /api/notes/events` SSE 通知，碰撞前端 `sessionStorage['kw_note_unsaved_v1']` 未保存草稿时无条件保稿并弹出 `#externalConflictModal` 三选一对比仲裁弹窗。
3. **全 AI 产物草稿箱统一闸门与 `deep_logic` 默认风格**：[seed.py](../../backend/app/harness/seed.py#L24) 将 `default_note_style` 锁定为深度逻辑推导 `deep_logic`，支持单篇原地 `restyle` 切换其余 7 套风格；会话总结、单条回答转存、AI 闪卡、AI 出题与工具建提纲四类 AI 产物全部统一经 [drafts.py](../../backend/app/learn/drafts.py) 的 `study_drafts` 审核闸门，用户批准前正式磁盘、闪卡与题库增量均为 `0`。笔记精读走先答 2 至 3 道理解题、逐题纠偏并保留个人表述、用户确认后追加或另存的完整流程；防误删采用无损归档加三键永久删除确认弹窗，AI 写工具受 `confirm_note_write` 审批与 `run_checkpoints` 一键撤销双重保护。
4. **`VaultStore` 统一隔离墙与双独立隐私锁**：[store.py](../../backend/app/vault/store.py#L1373) 的 `is_isolated_path()` 将 `_private`（受默认开启的独立开关 `privacy.private_vault_enabled` 与 `privacy.private_folders` 控制）、`_inbox`、`_memories/` 与 `.conflict-*.md` 同步冲突副本统一收归单一入口，配合独立纯断网开关 `privacy.airgapped_offline`（默认关闭），在知识库导入、笔记精读、Agent 读写工具、知识网同步与三级图谱导出、跨端同步、全文与语义检索、外部热监听、今日复习队列及附件接口实现 100% 物理拦截。
5. **双端一致体验与富文本零脚本执行**：桌面端（`>= 861px`）提供左侧目录树、中央分栏实时 KaTeX 渲染、右侧大纲与双链同标签三栏及右下角脉络叠览窗；手机端（`<= 860px`）默认纯屏阅读模式、抽屉目录与离线本地暂存。全站阅读视图零裸露内部 frontmatter 键，经 `DOMPurify.sanitize()` 配合 DOM `Text` 节点 `TreeWalker` 随机 nonce 槽位展开与 Mermaid `strict` 模式彻底杜绝 XSS，且电脑端与手机端全部 179 个网页资源文件 SHA-256 哈希完全一致。

---

## 2. 子架构、核心函数与源码讲解

### 2.1 子架构总览与数据流向

笔记内核围绕硬盘文件权威性展开设计，共分为四层：最底层是磁盘 `vault_path` 唯一真相源；第二层是由 [parser.py](../../backend/app/vault/parser.py)、[store.py](../../backend/app/vault/store.py) 与 [watcher.py](../../backend/app/vault/watcher.py) 组成的纯函数解析、原子落盘、派生索引与热监听内核；第三层是由 [drafts.py](../../backend/app/learn/drafts.py)、[session_end.py](../../backend/app/harness/session_end.py)、[tools.py](../../backend/app/harness/tools.py) 与 [checkpoints.py](../../backend/app/harness/checkpoints.py) 组成的 AI 精炼草稿闸门与快照守卫层；最上层则是 [notes_view.js](../../frontend/js/notes_view.js)、[notes_panels.js](../../frontend/js/notes_panels.js)、[note_understand.js](../../frontend/js/note_understand.js) 与 [markdown.js](../../frontend/js/markdown.js) 承载的桌面与手机笔记工作台。

具体而言，每当笔记写入、新建、重命名或删除发生时，后端首先经过 `_norm_rel()` 阻断越界路径与 Windows 保留设备名，再向 `VaultWatcher` 登记自写哈希并以同目录 `.kw-*.tmp` 临时文件调用 `os.replace()` 原子写盘，随后在单个数据库事务内刷新 `notes`、`note_links` 与 `notes_fts` 派生索引，并向知识网发射 `note_written` 事件。与之相对，当外部编辑器如 Obsidian 修改磁盘文件时，`VaultWatcher` 通过 `watchfiles.awatch` 捕获变更，先剔除隔离目录与两秒窗口内的应用自写回声，再按 `(rel_path, disk_sha256)` 去重并无损解码更新索引，最后通过 `GET /api/notes/events` SSE 推送给前端。前端收到通知后，会先核对当前编辑器内容与 `sessionStorage['kw_note_unsaved_v1']` 脏草稿状态：若当前窗口干净则无缝静默同步；若存在未保存草稿，则立即冻结静默覆盖并弹出 `#externalConflictModal` 交由学习者仲裁。

#### 子系统整体架构图

```mermaid
flowchart LR
    subgraph Disk["磁盘唯一真相源 vault_path"]
        MD["标准 Markdown 文件与附件资源"]
        CV["开放 JSON Canvas 画布文件"]
        PR["隔离区 _private _inbox _memories 与冲突副本"]
    end

    subgraph Kernel["解析索引与热监听核"]
        SAFE["路径规范化与无损多编码解码<br/>store.py"]
        ATOM["同目录临时文件原子写入<br/>_atomic_write"]
        PARSE["Frontmatter 标题 标签与双链解析<br/>parser.py"]
        SQL[("SQLite 派生索引<br/>notes note_links notes_fts note_embeddings")]
        GATE["VaultStore 统一隔离墙<br/>is_isolated_path"]
        WATCH["外部改盘热监听与回声抑制<br/>watcher.py"]
    end

    subgraph AI["AI 精炼与统一草稿箱闸门"]
        DRAFT["全 AI 产物草稿箱<br/>study_drafts"]
        UND["精读检验 T2 与融合改写 T3<br/>api/notes.py"]
        CKPT["AI 写工具审批与快照回滚<br/>tools.py 与 checkpoints.py"]
    end

    subgraph UI["笔记工作台界面层"]
        WORK["三模编辑器与脏草稿冲突仲裁<br/>notes_view.js"]
        IDX["多级目录 右侧三栏互查与混合检索<br/>notes_panels.js"]
        RENDER["公式化学式加固与 Nonce 净化渲染<br/>markdown.js"]
        OVL["知识脉络叠览窗与四态排期"]
    end

    MD <--> SAFE --> ATOM --> PARSE --> SQL
    MD -.->|"外部改盘事件"| WATCH -->|"SSE 推送变更"| WORK
    CV <--> SAFE
    PR -.->|"单一入口物理隔离"| GATE
    SQL --> IDX
    SQL --> WORK
    WORK -->|"保存写盘"| ATOM
    WORK --> RENDER
    DRAFT -->|"用户确认入库"| ATOM
    WORK --> UND -->|"用户确认追加或另存"| ATOM
    CKPT -->|"记录变更前快照"| ATOM
    ATOM -->|"图谱同步与 note_written"| G["知识网双轨真相源"]
    G -->|"局部子图查询"| OVL
    GATE -->|"过滤后提供原文证据"| RAG["知识库 RAG 与跨端同步"]
```

#### 应用自写抑制与外部改盘碰撞草稿时序图

```mermaid
sequenceDiagram
    participant U as "用户工作台"
    participant F as "前端笔记控制器"
    participant A as "笔记路由与存储核"
    participant W as "VaultWatcher 监听器"
    participant O as "外部编辑器 Obsidian"

    U->>F: 编辑笔记并点击保存
    F->>A: PUT /api/notes/write
    A->>W: 登记自写 SHA-256 与 2.0 秒 TTL
    A->>A: 同目录临时文件原子替换并刷新索引
    A-->>F: 返回最新正文与文件哈希
    W-->>W: 捕获两次 NTFS 替换事件均命中自写窗口并丢弃

    U->>F: 继续输入草稿但暂未保存
    F->>F: 实时写入内存与 sessionStorage 草稿槽
    O->>O: 外部修改同一磁盘文件并保存
    W->>W: 校验非隔离且非自写且哈希未派发过
    W->>W: 无损解码刷新派生索引
    W-->>F: 通过 SSE 推送 external_note_changed
    F->>F: 比对 liveContent 与 _savedContent 判定存在脏草稿
    F-->>U: 无条件保住草稿并弹出 #externalConflictModal 三选一仲裁
```

上述架构与时序清晰体现了两项核心工程取舍：一方面，所有派生表与缓存均围绕磁盘文件构建，任何索引损坏都可通过一次全量扫描彻底自愈；另一方面，热监听状态机在后端与前端各设一道防线，后端用不弹出的 TTL 窗口吸收操作系统原子替换产生的多次文件系统事件，前端用实时草稿基线比对与对比弹窗兜底，既杜绝应用内保存时的误报打扰，又保证外部并发编辑绝不静默覆盖用户手写内容。

---

### 2.2 核心业务流程图

为了直观呈现笔记内核中最关键的三条分支逻辑，下文分别给出写盘索引与编码守恒流程、外部改盘热重载仲裁流程以及全 AI 产物统一草稿箱审核与隔离拦截流程。

#### 流程图 1：安全写盘、原子替换与增量双链索引

```mermaid
flowchart TD
    S(["接收笔记写入请求"]) --> NORM["调用 _norm_rel 规范路径"]
    NORM --> SAFE_CHK{"路径是否越界 隐藏<br/>或命中 Windows 保留名"}
    SAFE_CHK -->|"违规"| ERR400(["抛出 DomainValueError 返回 400"])
    SAFE_CHK -->|"通过"| MERGE["按 content 或 frontmatter 与 body 组装原文"]
    MERGE --> MARK1["写前登记 VaultWatcher 自写哈希"]
    MARK1 --> ATOM["写入同目录 .kw-*.tmp 并执行 os.replace"]
    ATOM --> MARK2["写后刷新自写哈希延续 2.0 秒窗口"]
    MARK2 --> ISO{"是否命中隔离墙路径"}
    ISO -->|"是"| IDX_MIN["仅写 notes 表并清除 FTS 双链与向量"]
    ISO -->|"否"| IDX_FULL["事务内刷新 notes note_links 与 notes_fts"]
    IDX_MIN --> RET(["返回剥离内部键后的笔记对象"])
    IDX_FULL --> RELINK{"属于新建文件或别名变化"}
    RELINK -->|"是"| RELINK_ALL["全库重算 note_links.dst_path"]
    RELINK -->|"否"| RELINK_ONE["仅重算当前文件出链目标"]
    RELINK_ALL --> RET
    RELINK_ONE --> RET
```

该流程在写前与写后各调用一次 `_notify_self_write()`，原因是大文件原子写盘本身会消耗数十毫秒，写前登记能拦截替换瞬间到达的早期事件，写后刷新则确保完整的 `2.0` 秒回声抑制窗口从落盘完成那一刻起算。同时，隔离路径虽然保留在 `notes` 基础表以支持目录展示或显式打开，但不会写入 `notes_fts`、`note_links` 与 `note_embeddings`，从索引源头切断了泄露路径。

#### 流程图 2：外部改盘热监听与前端脏草稿仲裁

```mermaid
flowchart TD
    FS(["watchfiles 捕获磁盘变更"]) --> WATCHABLE{"属于受监听公开 Markdown"}
    WATCHABLE -->|"非公开或隔离路径"| DROP1(["静默丢弃"])
    WATCHABLE -->|"通过"| EXIST{"磁盘文件是否仍存在"}
    EXIST -->|"已删除"| DEL_CHK{"命中自写删除窗口或索引不存在"}
    DEL_CHK -->|"是"| DROP2(["忽略瞬态或自删事件"])
    DEL_CHK -->|"否"| EMIT_DEL["清理索引并推送 external_note_deleted"]
    EXIST -->|"存在"| READ["最多两次读取字节并算 SHA-256"]
    READ --> SELF_CHK{"命中自写 TTL 窗口<br/>或该哈希已派发过"}
    SELF_CHK -->|"是"| DROP3(["抑制回声与重复通知"])
    SELF_CHK -->|"否"| DEC["无损多编码解码并刷新派生索引"]
    DEC --> SSE["SSE 推送 external_note_changed"]
    SSE --> CUR{"是否当前正打开的笔记"}
    CUR -->|"否"| SIDEBAR["无输入焦点时后台静默刷新目录树"]
    CUR -->|"是"| DIRTY{"编辑器存在未保存脏草稿"}
    DIRTY -->|"窗口干净"| SYNC_OK["平滑替换为磁盘新版并轻提示"]
    DIRTY -->|"存在脏草稿"| PROTECT["锁定草稿写回 sessionStorage<br/>弹出 #externalConflictModal 三选一"]
```

这一设计刻意区分了三类容易引发误伤的边缘场景：如果外部修改的不是当前打开的笔记，前端仅在用户未聚焦编辑框时静默刷新目录树，绝不打断中文拼音输入法；如果外部改盘后的文本恰好与当前窗口一致，则直接清空脏标记静默收敛；只有当磁盘新版与未保存草稿真正产生分歧时，才交由学习者在保留本地草稿、另存磁盘副本与载入磁盘最新版之间做出显式选择。

#### 流程图 3：全 AI 产物统一草稿箱闸门与审批入库

```mermaid
flowchart LR
    SRC1["对话结课总结<br/>默认 deep_logic"] --> GATE
    SRC2["单条回答转存<br/>默认 deep_logic"] --> GATE
    SRC3["AI 生成闪卡与题目<br/>或工具建提纲"] --> GATE
    GATE["统一暂存 study_drafts 表<br/>正式库增量为 0"] --> REVIEW["审阅弹窗与草稿工作台<br/>支持编辑与 8 风格原地 restyle"]
    REVIEW --> ACT{"学习者操作决策"}
    ACT -->|"仅保存修改"| KEEP["更新草稿记录继续留存"]
    ACT -->|"丢弃"| DISCARD["标记丢弃不触碰磁盘"]
    ACT -->|"亲自批准入库"| COMMIT["写入正式 Markdown 与溯源 frontmatter<br/>同步图谱并发射 note_written 双证据事件"]
```

将全部四类 AI 生成入口统一收束到 `study_drafts` 单一表后，无论用户在对话页、笔记页还是练习页触发 AI 整理，系统都拥有完全一致的预览、原地换风格、溯源与批量确认体验，同时从架构上彻底封死了模型未经允许静默改写个人资产库的通道。

---

### 2.3 实现本模块编写的核心函数

为了支撑上述四层架构与核心流程，后端与前端分别沉淀了 20 个关键函数，其所在文件、职责与输入输出契约如下两表所示。

#### 后端核心函数清单

| 所在文件 | 函数名 | 功能说明 | 输入与输出 |
|---|---|---|---|
| [store.py](../../backend/app/vault/store.py#L82) | `_norm_rel()` | 统一规范相对 POSIX 路径，拦截空字节、盘符、`..`、隐藏段、非法尾字符、22 个 Windows 保留设备名及根目录逃逸 | 输入原始路径、可选扩展名与允许为空标志；输出安全相对路径或抛 `DomainValueError` |
| [store.py](../../backend/app/vault/store.py#L142) | `decode_markdown_bytes()` | 按 UTF-32、UTF-16、UTF-8 BOM、无 BOM UTF-16 启发式、UTF-8、`gb18030` 与 `cp1252` 顺序无损解码外部文件，绝不回写磁盘 | 输入原始字节流 `data`；输出 `(解码正文, 编码名称)` 二元组 |
| [store.py](../../backend/app/vault/store.py#L227) | `_atomic_write()` | 在目标同目录创建 `.kw-*.tmp` 临时文件并调用 `os.replace()` 原子替换，异常时自动清理残余临时文件 | 输入目标绝对路径 `full` 与字节流 `data`；无返回值，失败时原样抛出异常 |
| [store.py](../../backend/app/vault/store.py#L428) | `_index_file()` | 在单事务内更新 `notes` 表，并对非隔离文件刷新 `note_links` 与 `notes_fts` 索引，隔离文件则清理搜索与向量表 | 输入相对路径 `rel`、可选来源与字节数据；输出 `{new, aliases_changed}` 字典 |
| [store.py](../../backend/app/vault/store.py#L479) | `scan()` | 扫描全库非隐藏 Markdown 文件；增量模式先比 `mtime` 与 `size`，变化时再比 `SHA-1`，同步清理已删除孤儿记录 | 输入全量重建标志 `full`；输出 `{added, updated, removed}` 统计字典 |
| [store.py](../../backend/app/vault/store.py#L560) | `read_note()` | 直接读取磁盘文件并无损解码，结合 `_Resolver` 解析双链目标并剥离 6 个系统内部 frontmatter 键生成 `visible_frontmatter` | 输入笔记相对路径 `path`；输出完整笔记字典（含 `sha256`、`encoding`）或 `None` |
| [store.py](../../backend/app/vault/store.py#L591) | `write_note()` | 校验并组合笔记正文，写前后双重登记自写回声抑制、原子落盘、增量索引并按需全库或单篇重算双链目标 | 输入 `path`、`content` 或 `frontmatter` 与 `body` 及 `origin`；输出最新笔记字典 |
| [store.py](../../backend/app/vault/store.py#L741) | `rename_note()` | 移动或重命名笔记，全库扫描并逆序替换所有通过路径或文件名命中的双链目标（保留锚点、别名与代码块），同步迁移向量与图谱绑定 | 输入旧路径 `old` 与新路径 `new`；输出迁移后的笔记字典 |
| [store.py](../../backend/app/vault/store.py#L1373) | `is_isolated_path()` | 收归 `VaultStore` 单一入口的物理隔离总闸，统一拦截 `.conflict-` 冲突副本、`_memories/`、`_inbox/` 与启用保护中的私密目录 | 输入相对路径与可选 `include_private`、`include_internal` 标志；输出布尔拦截结果 |
| [store.py](../../backend/app/vault/store.py#L1598) | `hybrid_search()` | 组合 FTS5 与短词 `LIKE` 全文检索和语义检索（无真实嵌入模型时零伪向量回退本地关键词）并执行 RRF 融合排序 | 输入查询词 `query`、条数 `k` 与 `include_private`；输出融合排序结果列表 |
| [store.py](../../backend/app/vault/store.py#L1706) | `resolve_vault_asset()` | 解析 `![[img.png]]` 附件引用，校验 15 种安全后缀并强制拦截 `..`、隐藏段、`.trash`、隔离目录与符号链接逃逸 | 输入附件相对路径或短文件名 `rel_path`；输出安全磁盘 `Path` 或 `None` |
| [parser.py](../../backend/app/vault/parser.py#L563) | `parse_markdown()` | 零第三方重依赖纯函数解析器，提取 YAML frontmatter、标题、层级 `#标签`、双链、嵌入与 `^block-id` 块引用 | 输入原始文本 `text` 与路径 `path`；输出结构化解析结果字典 |
| [watcher.py](../../backend/app/vault/watcher.py#L210) | `VaultWatcher.process_fs_path()` | 处理单条文件系统变更：执行隔离墙过滤、2.0 秒自写不弹出抑制、`(rel_path, disk_sha256)` 去重、无损解码建索引并广播 SSE | 输入绝对或相对磁盘路径 `abs_path`；输出已广播事件字典或 `None` |
| [drafts.py](../../backend/app/learn/drafts.py#L392) | `commit_draft()` | 统一草稿箱审核通过入库入口，将已审阅的笔记、闪卡、题目或图谱补丁原子提交至正式库并记录溯源元数据 | 输入草稿编号 `draft_id` 与可选覆盖字段；输出提交结果与落库对象 |

#### 前端核心函数清单

| 所在文件 | 函数名 | 功能说明 | 输入与输出 |
|---|---|---|---|
| [notes_view.js](../../frontend/js/notes_view.js#L11) | `resolveWikilinkCreationTarget()` | 解析未创建双链目标路径，支持 `./` 与 `../` 相对路径、显式目录以及默认落入当前笔记目录 | 输入目标名 `rawTarget`、当前路径 `currentPath` 与默认目录；输出 `{title, folder}` |
| [notes_view.js](../../frontend/js/notes_view.js#L58) | `sortNotesEntriesByLang()` | 跟随当前界面语种 `getUiLang()` 执行自然数字序与大小写不敏感排序，消除硬编码中文字序 | 输入条目数组、标签提取器与可选语言；输出排序后的新数组 |
| [notes_view.js](../../frontend/js/notes_view.js#L232) | `_handleExternalNoteChanged()` | 消费 SSE 外部改盘事件，完成回声兜底、大文件补拉竞态拦截、干净窗口静默同步以及脏草稿绝对保护与弹窗触发 | 输入 SSE 事件对象 `ev`；异步更新侧栏、当前正文或唤起 `#externalConflictModal` |
| [notes_view.js](../../frontend/js/notes_view.js#L561) | `loadNote()` | 携带递增序号并发拉取正文、反链与局部图谱，自动恢复 `sessionStorage` 未保存草稿，离线时回退本地同步笔记 | 输入笔记路径 `path`；异步更新编辑器状态并滚动至待跳锚点 |
| [notes_panels.js](../../frontend/js/notes_panels.js#L398) | `confirmDeleteNoteByPath()` | 展示三键永久删除确认弹窗，引导优先选择无损归档保留，确认后直接物理删除并支持离线同步队列记账 | 输入目标路径与标题；根据用户选择触发归档或永久删除 |
| [notes_panels.js](../../frontend/js/notes_panels.js#L508) | `_attachEditorAutocomplete()` | 监听编辑区光标前文本并弹出 `#kwNoteAcMenu`，支持双链、小标题锚点与内联 `#标签` 三类键盘补全 | 输入源码文本框 `srcArea`；绑定实时补全与快捷键回填行为 |
| [notes_panels.js](../../frontend/js/notes_panels.js#L664) | `openExternalConflictModal()` | 渲染左右分栏对比的 `#externalConflictModal` 仲裁窗口，提供保留本地草稿、另存磁盘副本与载入磁盘最新版三项动作 | 输入外部事件 `ev` 与当前草稿 `draftContent`；打开对比模态窗并执行所选仲裁 |
| [markdown.js](../../frontend/js/markdown.js#L900) | `_expandSlotsInDomFragment()` | 在 `DOMPurify.sanitize()` 净化后的模板片段内，仅通过 DOM `Text` 节点 `TreeWalker` 按随机 nonce 安全展开受保护槽位并净化属性 | 输入文档片段 `rootFrag`、HTML 槽表、原文槽表与 `nonce`；原地完成安全展开 |

---

### 2.4 关键源码的分步逻辑推演（读完即可照写实现）

为了使工程读者读完后即可照着写出同等完整度的核心实现，本节选取 2 组核心后端代码与 2 个核心前端函数，按真实执行顺序拆步推演。每一步都先讲清子问题、变量设计与每一条 `if`、`elif` 与 `else` 拦截的现实情形，随后直接贴出仓库中对应的原样源码。

---

#### 后端源码推演 1：收归 `VaultStore` 的统一隔离墙与双登记原子写盘

对应源码：[backend/app/vault/store.py](../../backend/app/vault/store.py#L1354-L1382) 中的 `is_private_path()` 与 `is_isolated_path()`，以及 [backend/app/vault/store.py](../../backend/app/vault/store.py#L591-L622) 中的 `write_note()` 与 [L227-L241](../../backend/app/vault/store.py#L227-L241) 中的 `_atomic_write()`。

**输入与输出契约**：隔离墙入口 `is_isolated_path()` 接收相对路径及两个可选显式放行参数，返回该路径是否应被所有公共通道物理拦截；写盘入口 `write_note()` 接收相对路径及整篇原文或 `frontmatter` 与 `body` 组合，完成安全校验、自写抑制、原子落盘与增量索引后返回最新笔记字典。

**第 1 步：以单一总闸收敛四类隔离路径，并按开关独立控制私密目录**。过去不同模块各自拼写前缀判断，极易漏掉子目录嵌套或跨端同步产生的 `.conflict-*.md` 副本。因此 `is_private_path()` 首先查询 `config.is_private_vault_enabled()`，如果用户显式关闭私密保护则直接返回 `False`（此时绝不影响独立的纯断网开关）；开启保护时将路径统一转为正斜杠并切分小写目录段，逐一对照 `private_folders()`，同时检查精确匹配、前缀目录匹配与任意中间父段命中（`pnorm in parts[:-1]`），防止用户把私密目录嵌套在二级目录下绕过检查。紧接着 `is_isolated_path()` 按严格优先级依次判断：同步冲突副本永远返回 `True`；除非调用方显式传 `include_internal=True`（例如内部记忆模块显式读取 `_memories`），否则 `_inbox` 与 `_memories` 一律拦截；除非显式传 `include_private=True`，否则私密目录一律拦截。

```python
def is_private_path(rel_path: str | None) -> bool:
    """判断笔记相对路径是否落入任一启用保护的私密文件夹（如 _private/Secret.md）。"""
    if not config.is_private_vault_enabled():
        return False
    clean = str(rel_path or "").strip().replace("\\", "/").lstrip("/")
    if not clean:
        return False
    parts = [p.lower() for p in clean.split("/") if p]
    if not parts:
        return False
    for pf in private_folders():
        pnorm = pf.replace("\\", "/").strip("/").lower()
        if not pnorm:
            continue
        if clean.lower() == pnorm or clean.lower().startswith(pnorm + "/") or pnorm in parts[:-1]:
            return True
    return False


def is_isolated_path(rel_path: str | None, *, include_private: bool = False, include_internal: bool = False) -> bool:
    """统一隔离判断：始终排除 .conflict- 冲突副本；默认排除 _memories/_inbox 与开启中的私密目录。"""
    if is_conflict_path(rel_path):
        return True
    if not include_internal and _is_internal_path(rel_path):
        return True
    if not include_private and is_private_path(rel_path):
        return True
    return False
```

**第 2 步：在 `write_note()` 入口完成路径归一化、局部字段无损合并与目标防误覆检查**。写入开始时，先经 `_norm_rel()` 校验并自动补齐 `.md` 后缀，再经 `_canonical()` 在 Windows 与 macOS 等大小写不敏感文件系统上对齐索引已有大小写，防止出现两份仅大小写不同的重复索引行。当调用方没有提供整篇 `content`（`if content is None:`）时，说明调用方只想单独修改 frontmatter 或正文：此时先拦截两者同时为空与非字典 frontmatter 异常，再读取旧文件保留未修改的那一半内容，经 `P.render_note(fm, bd)` 重新拼装，确保例如置顶或归档操作绝不丢失正文。最后一条 `if full.exists() and not full.is_file():` 防止调用方传入恰好与某个文件夹同名的路径导致写入报错。

```python
def write_note(path: str, content: str | None = None, *, frontmatter: dict | None = None,
               body: str | None = None, origin: str = "user") -> dict:
    """写入笔记并立即重建该文件索引，返回 read_note 结果；自动创建目录。

    - 提供 ``content``：整篇覆盖写入；
    - 否则用 ``frontmatter`` / ``body`` 组合（未提供的部分沿用现有文件内容）。
    - 索引中的 origin：frontmatter.origin 优先，其次参数 ``origin``。
    """
    rel = _canonical(_norm_rel(path, NOTE_EXT))
    full = _abs(rel)
    if content is None:
        if frontmatter is None and body is None:
            raise DomainValueError("ERR_VAULT_CONTENT_REQUIRED")
        if frontmatter is not None and not isinstance(frontmatter, dict):
            raise DomainValueError("ERR_VAULT_FRONTMATTER_NOT_DICT")
        existing = P.parse_markdown(_read_text(full), rel) if full.is_file() else None
        fm = frontmatter if frontmatter is not None else (existing["frontmatter"] if existing else {})
        bd = body if body is not None else (existing["body"] if existing else "")
        content = P.render_note(fm, bd)
    if not isinstance(content, str):
        raise DomainValueError("ERR_VAULT_CONTENT_NOT_STRING")
    if full.exists() and not full.is_file():
        raise DomainValueError("ERR_VAULT_TARGET_IS_DIR", params={"path": rel})
```

**第 3 步：双次自写登记、同目录原子替换与按需范围重连双链**。正文编码为 UTF-8 字节后，刻意在 `_atomic_write()` 前后各调用一次 `_notify_self_write(rel, raw_bytes)`：写前登记保证磁盘事件瞬间抵达时已被识别，写后登记把两秒有效期从替换完成时重新对齐。`_atomic_write()` 先确保父目录存在，再在**同一个父目录**下创建以 `.kw-` 开头的隐藏临时文件（避免跨盘符导致 `os.replace()` 失去原子性，且 `.` 开头可被扫描器与监听器自然忽略），写完关闭文件描述符后再原子替换；若中途发生任何异常（`except BaseException:`），立刻清理残余临时文件再原样抛出。落盘成功后，`_index_file()` 传入内存已有 `raw_bytes` 避免二次读盘，并根据返回标记决定双链重算范围：只有新建笔记或 `aliases` 变化才可能影响全库旧双链指向，因此传 `None` 全量 `_relink(None)`；常规正文保存只需重算当前文件 `_relink([rel])`。

```python
    raw_bytes = content.encode("utf-8")
    _notify_self_write(rel, raw_bytes)
    _atomic_write(full, raw_bytes)
    _notify_self_write(rel, raw_bytes)
    info = _index_file(rel, origin=origin or "user", data=raw_bytes)
    _relink(None if (info["new"] or info["aliases_changed"]) else [rel])
    note = read_note(rel)
    assert note is not None
    return note
```

```python
def _atomic_write(full: Path, data: bytes) -> None:
    """原子写入：先写同目录临时文件（以 . 开头，扫描会忽略）再 os.replace。"""
    full.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(full.parent), prefix=".kw-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, full)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            log.warning("Failed to remove temporary vault file after atomic write error: %s", tmp, exc_info=True)
        raise
```

---

#### 后端源码推演 2：外部改盘热监听、两秒不弹出自写抑制与去重广播

对应源码：[backend/app/vault/watcher.py](../../backend/app/vault/watcher.py#L112-L129) 中的 `_is_self_write()` 与 `_dedup_and_mark()`，以及 [L210-L288](../../backend/app/vault/watcher.py#L210-L288) 中的 `process_fs_path()`。

**输入与输出契约**：`process_fs_path()` 接收 `watchfiles` 回调的磁盘路径，完成隔离过滤、存在性分流、自写抑制、内容去重、索引同步与 SSE 广播；若事件被抑制或忽略则返回 `None`，否则返回已广播的事件字典。

**第 1 步：不弹出式 TTL 自写匹配与按哈希去重双核心守卫**。在 Windows NTFS 上，一次原子写盘往往会连续触发 2 条文件系统通知。如果像直觉那样在命中第 1 条事件后就把 `self_writes[key]` 弹掉，第 2 条通知就会立刻被误判成外部修改并把用户的编辑框弹窗打断。因此 `_is_self_write()` 严格只做过期清理和只读比对（`now <= expires_at and disk_sha256 == expected_sha`），绝不执行 `pop`。与此同时，当真正的外部编辑器（如 Obsidian）同样用原子替换写盘时，也会连发两条通知，于是 `_dedup_and_mark()` 在锁内检查 `_last_emitted.get(key) == disk_sha256`，仅在哈希首次出现时返回 `True` 放行，第 2 条完全相同哈希的事件直接返回 `False` 吸收。

```python
    def _is_self_write(self, key: str, disk_sha256: str, now: float) -> bool:
        """判断当前盘面状态是否属于应用自身写入窗口内回声（绝不 pop 命中记录）。"""
        with self._lock:
            self._purge_expired_locked(now)
            rec = self.self_writes.get(key)
            if rec is None:
                return False
            expected_sha, expires_at = rec
            return now <= expires_at and disk_sha256 == expected_sha

    def _dedup_and_mark(self, key: str, disk_sha256: str) -> bool:
        """返回 True 表示应派发新通知并更新去重记录；False 表示该 (rel_path, disk_sha256) 已派发过。"""
        with self._lock:
            if self._last_emitted.get(key) == disk_sha256:
                return False
            self._last_emitted[key] = disk_sha256
            return True
```

**第 2 步：路径受监听过滤与外部删除分支的瞬态文件防误报**。进入 `process_fs_path()` 后，先经 `_rel_if_watchable()` 一次性挡掉越界路径、隐藏目录、非 `.md` 文件及所有命中 `store.is_isolated_path()` 的隔离目录。随后分支 `if not full.is_file():` 处理文件不存在的情形：先检查是否属于应用刚执行的删除（`self._is_self_write(key, _DELETED_SENTINEL, now)`）；接着查询 `notes` 表确认该路径此前确实存在于索引中（在 Windows 与 macOS 下按 `lower(path)` 大小写不敏感匹配以取出规范路径 `canon_rel`）。查不到索引直接返回 `None`，专门拦截外部编辑器创建后旋即删掉的瞬态临时文件。确认真实删除并通过去重后，先清理索引与重连双链，再广播 `external_note_deleted`。

```python
    def process_fs_path(self, abs_path: Path | str) -> dict[str, Any] | None:
        """处理单条文件系统变更路径：执行隔离过滤、自写抑制、SHA-256 去重、索引同步与广播。"""
        rel = self._rel_if_watchable(abs_path)
        if rel is None:
            return None

        full = store.vault_root() / rel
        key = _norm_key(rel)
        now = time.monotonic()

        if not full.is_file():
            if self._is_self_write(key, _DELETED_SENTINEL, now):
                return None
            # 仅对索引中确实存在的笔记派发删除事件，忽略瞬态临时文件（大小写不敏感文件系统对齐规范路径）
            if _CASE_INSENSITIVE_FS:
                idx_row = db.q1("SELECT path FROM notes WHERE lower(path)=lower(?)", (rel,))
            else:
                idx_row = db.q1("SELECT path FROM notes WHERE path=?", (rel,))
            if not idx_row:
                return None
            canon_rel = str(idx_row["path"] or rel)
            if not self._dedup_and_mark(key, _DELETED_SENTINEL):
                return None
            try:
                store._remove_index(canon_rel)
                store._relink()
            except Exception as exc:  # noqa: BLE001
                log.warning("外部删除索引同步失败 %s: %s", canon_rel, exc)
            ev = {
                "type": "external_note_deleted",
                "path": canon_rel,
                "sha256": _DELETED_SENTINEL,
                "ts": time.time(),
            }
            self._broadcast(ev)
            return ev
```

**第 3 步：双次防共享锁读取、双守卫过滤与无损解码增量入库**。当目标文件存在时，外部软件在 Windows 上刚写完句柄尚未完全释放的瞬间读盘可能遇到短暂 `OSError`（共享冲突），因此采用最多 2 次尝试并在第 1 次失败后休眠 `25ms` 重试的轻量策略。读到原始字节后计算 `disk_sha256`，连续通过 `_is_self_write()` 与 `_dedup_and_mark()` 两道守卫。确认属于真正的新外部版本后，调用 `store.decode_markdown_bytes(data)` 无损解码（完整兼容 GBK 与 UTF-16 且绝不改写原盘字节），同步更新 `notes` 派生索引与双链，最后构造 SSE 载荷并按 `_MAX_INLINE_CONTENT_CHARS`（`262144` 字符）裁决是否内联正文：常规笔记直接随事件下发实现零二次请求，超大文件则将 `content` 置 `None` 交由前端按需拉取，避免堵死 SSE 队列。

```python
        data: bytes | None = None
        st = None
        for attempt in range(2):
            try:
                data = full.read_bytes()
                st = full.stat()
                break
            except OSError:
                if attempt == 0:
                    time.sleep(0.025)
                else:
                    return None
        if data is None or st is None:
            return None

        disk_sha256 = _sha256_bytes(data)
        if self._is_self_write(key, disk_sha256, now):
            return None
        if not self._dedup_and_mark(key, disk_sha256):
            return None

        text, encoding_name = store.decode_markdown_bytes(data)
        parsed = P.parse_markdown(text, rel)
        try:
            info = store._index_file(rel, data=data)
            store._relink(None if (info["new"] or info["aliases_changed"]) else [rel])
        except Exception as exc:  # noqa: BLE001
            log.warning("外部修改索引同步失败 %s: %s", rel, exc)

        ev = {
            "type": "external_note_changed",
            "path": rel,
            "sha256": disk_sha256,
            "mtime": st.st_mtime,
            "size": st.st_size,
            "encoding": encoding_name,
            "title": parsed["title"],
            "content": text if len(text) <= _MAX_INLINE_CONTENT_CHARS else None,
            "ts": time.time(),
        }
        self._broadcast(ev)
        return ev
```

---

#### 前端源码推演 3：外部改盘事件消费、切篇竞态拦截与未保存脏草稿优先保护

对应源码：[frontend/js/notes_view.js](../../frontend/js/notes_view.js#L232-L322) 中的 `NotesController._handleExternalNoteChanged()`。

**输入与输出契约**：接收 SSE `external_note_changed` 事件载荷 `ev`；按前端去重、非当前篇静默刷新、超大文件补拉与脏草稿仲裁四级逻辑处理，保证编辑器未保存内容零丢失且无多余冲突弹窗。

**第 1 步：前端哈希去重、本地近期自写兜底与非当前篇静默刷新**。即使后端已经做了去重，SSE 断线重连仍可能重放同一哈希事件，因此前端用 `this._lastExternalShaByPath` 做第二道去重；同时在应用刚点完保存后的短暂窗口内，再核对 `this._recentSelfSave` 作为前端兜底防线，双保险消除误报。随后通过 `if (path !== this.currentPath || !this.currentNote)` 判断变动文件是否为当前正在编辑的笔记：若不是当前笔记，只调用 `this._refreshSidebarOnly()`（该函数内部还会检查焦点是否在 `#noteSourceArea`，避免打断正在输入的拼音组合），绝不惊扰当前编辑窗。

```js
 async _handleExternalNoteChanged(ev) {
  const path = String(ev?.path || '').trim();
  if (!path) return;
  const sha256 = String(ev?.sha256 || '').trim();
  if (sha256 && this._lastExternalShaByPath.get(path) === sha256) return;

  // 应用自身刚保存完的回声兜底屏蔽
  if (
   this._recentSelfSave &&
   this._recentSelfSave.path === path &&
   Date.now() <= this._recentSelfSave.until &&
   (!this._recentSelfSave.sha256 || !sha256 || this._recentSelfSave.sha256 === sha256)
  ) {
   return;
  }
  if (sha256) {
   this._lastExternalShaByPath.set(path, sha256);
  }

  // 非当前打开的笔记：后台静默刷新目录树与索引，绝不打扰当前窗口
  if (path !== this.currentPath || !this.currentNote) {
   await this._refreshSidebarOnly();
   return;
  }
```

**第 2 步：超大文件按需补拉与异步等待后的切篇竞态防呆**。当后端因正文超过 `262144` 字符而将 `ev.content` 置 `null` 时，前端补发一次 `GET /api/notes/read`。关键在于 `await` 返回之后必须立即再做一次 `if (path !== this.currentPath || !this.currentNote)` 检查：因为在网络等待期间，用户可能已经点开了另一篇笔记，若不做这道二次校验，旧笔记的磁盘正文就会错写进新笔记窗口。

```js
  // 获取磁盘最新正文（若事件过大未内联则补拉 /api/notes/read）
  let diskContent = typeof ev?.content === 'string' ? ev.content : null;
  if (diskContent === null) {
   try {
    const fresh = await api.get(`/api/notes/read?path=${encodeURIComponent(path)}`);
    diskContent = String(fresh?.content ?? '');
   } catch {
    return;
   }
   // 异步等待期间若用户已切换到另一篇笔记，中止对新窗口的写回
   if (path !== this.currentPath || !this.currentNote) {
    await this._refreshSidebarOnly();
    return;
   }
  }
```

**第 3 步：三路状态精确判定（一致收敛、干净静默同步、脏草稿绝对保护）**。这里同时读取实时输入框值 `liveContent`、上次保存基线 `savedBaseline` 与 `sessionStorage` 映射，合成三重判据 `isDirty`。随后的三个 `if` 各自守住一种现实情形：
1. `if (diskContent === liveContent)`：磁盘新版恰好与当前编辑器内容一字不差（例如用户在两边粘贴了同一段内容），直接清空草稿并推进保存基线，零打扰收敛。
2. `if (!isDirty)`：当前窗口没有任何未保存修改，安全替换为磁盘新版；若用户当前停留在笔记视图，则立即重绘并弹出多语种轻提示。
3. 落入末尾脏草稿分支：此时窗口内容与磁盘新版真正产生分歧，程序第一时间把 `liveContent` 重新锁进 `this.currentNote` 与 `sessionStorage` 草稿槽，绝不覆盖一字；紧接着检查 `this.app.currentView !== 'notes'`：如果用户正切去了对话或设置页，先把冲突记录挂在 `this._pendingExternalConflict` 上等切回笔记页再弹出，避免在其他板块突然跳出笔记弹窗；若正在笔记页，则立即调用 `this.openExternalConflictModal()` 展开左右对比仲裁窗。

```js
  const srcArea = this.root?.querySelector?.('#noteSourceArea');
  const liveContent = srcArea ? String(srcArea.value ?? '') : String(this.currentNote.content ?? '');
  const savedBaseline = String(this.currentNote._savedContent ?? '');
  const isDirty = Boolean(this.currentNote._hasUnsavedDraft) || liveContent !== savedBaseline || this._unsavedDrafts.has(path);

  if (diskContent === liveContent) {
   this._clearUnsavedDraft(path);
   this.currentNote._savedContent = diskContent;
   this.currentNote._hasUnsavedDraft = false;
   if (sha256) this.currentNote.sha256 = sha256;
   return;
  }

  if (!isDirty) {
   // 窗口干净无未保存修改：平滑同步磁盘新版，0 冲突弹窗
   this.currentNote = {
    ...this.currentNote,
    content: diskContent,
    body: this._stripFrontmatter(diskContent),
    _savedContent: diskContent,
    _hasUnsavedDraft: false,
    sha256: sha256 || this.currentNote.sha256 || '',
    mtime: ev?.mtime ?? this.currentNote.mtime,
   };
   if (this.app?.currentView === 'notes') {
    this.render();
    const lang = (getUiLang?.() || 'zh-CN').toLowerCase();
    const syncMsg = lang.startsWith('en')
     ? `External edit synced for ${path}`
     : lang.startsWith('ja')
     ? `外部変更を同期しました：${path}`
     : `外部编辑器已更新 ${path}，已自动同步`;
    toast(syncMsg, '◎', 2400);
   }
   return;
  }

  // 窗口存在未保存脏草稿：绝对优先保住窗口草稿，弹出改前改后对比选择弹窗（绝不静默覆盖）
  this.currentNote.content = liveContent;
  this.currentNote.body = this._stripFrontmatter(liveContent);
  this.currentNote._hasUnsavedDraft = true;
  this._setUnsavedDraft(path, liveContent);

  const normalizedEv = { ...ev, path, sha256, content: diskContent };
  if (this.app && this.app.currentView && this.app.currentView !== 'notes') {
   this._pendingExternalConflict = { path, event: normalizedEv };
   return;
  }
  this.openExternalConflictModal(normalizedEv, liveContent);
 }
```

---

#### 前端源码推演 4：富文本防 XSS 的随机 Nonce 文本节点槽位展开

对应源码：[frontend/js/markdown.js](../../frontend/js/markdown.js#L900-L1006) 中的 `_expandSlotsInDomFragment()`。

**输入与输出契约**：接收经过 `DOMPurify.sanitize()` 净化后挂载到 `<template>` 的文档片段 `rootFrag`、受保护 HTML 片段数组 `slots`、原始纯文本数组 `slotRaw` 与本次渲染现生成的随机十六进制令牌 `nonce`；原地完成最多 4 轮安全展开，并净化所有元素属性中残留的槽位令牌与危险 URL 协议。

**第 1 步：构造本次渲染独享的 Nonce 正则、先清高危原始文本标签再收集文本节点**。如果直接用字符串正则把公式、代码块或 Callout 槽位替换回 `DOMPurify` 输出的 HTML 字符串，攻击者就可以在 Markdown 里构造诸如 `<a href="@@SLOT_0@@">` 或 `<textarea>@@SLOT_0@@</textarea>` 借槽位展开逃逸属性上下文或触发 mXSS。为此，系统为每次渲染生成不可预测的随机 `nonce`，并在真实 DOM 树上仅用 `document.createTreeWalker(rootFrag, NodeFilter.SHOW_TEXT)` 遍历纯文本节点。每轮循环开始前先执行 `rootFrag.querySelectorAll(_RAW_TEXT_REMOVE_SELECTOR).forEach(...)` 兜底删净任何残余 `script`、`style`、`iframe` 等高危容器；若本轮未找到任何含令牌的文本节点（`if (!textNodes.length) break;`）则提前结束。

```js
function _expandSlotsInDomFragment(rootFrag, slots, slotRaw, nonce) {
 const escNonce = nonce.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
 const tokenRe = new RegExp(`@@KWSLOT_${escNonce}_(\\d+)@@`, 'g');
 const singleTokenRe = new RegExp(`^\\s*@@KWSLOT_${escNonce}_(\\d+)@@\\s*$`);

 for (let pass = 0; pass < 4; pass++) {
  // Defense-in-depth: remove any raw-text element before walking text nodes rather than restoring raw text into it
  rootFrag.querySelectorAll(_RAW_TEXT_REMOVE_SELECTOR).forEach((badEl) => badEl.remove());

  let replacedAny = false;
  const walker = document.createTreeWalker(rootFrag, NodeFilter.SHOW_TEXT);
  const textNodes = [];
  let cur;
  while ((cur = walker.nextNode())) {
   if (cur.nodeValue && cur.nodeValue.includes(`@@KWSLOT_${nonce}_`)) {
    textNodes.push(cur);
   }
  }
  if (!textNodes.length) break;
```

**第 2 步：针对原始文本容器与 RCDATA 容器分流防 mXSS，再安全拆包块级 `<p>` 容器**。逐个处理文本节点时，先拦截两类高危祖先上下文：若祖先属于 `_RAW_TEXT_REMOVE_SELECTOR`，直接移除整个危险祖先容器；若祖先属于 `_RCDATA_SKIP_SELECTOR`（如 `<textarea>`、`<title>`、`<option>`），绝不往里插入 HTML 节点，而是仅通过 `tn.nodeValue` 还原惰性纯文本 `slotRaw`，彻底封堵二次 `innerHTML` 序列化时的变异 XSS。通过安全检查后，再处理一项 Markdown 常见排版细节：`marked.parse()` 会把单独成段的槽位包在 `<p>@@KWSLOT_...@@</p>` 里，如果槽位内容本身是 `<div>`、`<details>` 或 `<figure>` 块级元素，浏览器会强行拆碎 `<p>` 导致结构异常，因此检测到独占 `<p>` 且槽位为块级标签时，直接用 `<template>` 解析后的片段替换整个 `<p>` 节点。

```js
  for (const tn of textNodes) {
   const val = tn.nodeValue || '';
   const parent = tn.parentNode;
   if (!parent) continue;

   // Never restore raw text into raw-text elements; remove the container completely
   const rawTextAncestor = tn.parentElement && tn.parentElement.closest(_RAW_TEXT_REMOVE_SELECTOR);
   if (rawTextAncestor) {
    rawTextAncestor.remove();
    continue;
   }

   // Never inject HTML elements inside RCDATA containers (prevents <textarea>/<title> mXSS on innerHTML serialization)
   if (tn.parentElement && tn.parentElement.closest(_RCDATA_SKIP_SELECTOR)) {
    tokenRe.lastIndex = 0;
    tn.nodeValue = val.replace(tokenRe, (_, idx) => slotRaw[Number(idx)] ?? '');
    continue;
   }

   // Unwrap <p> when it solely wraps a block-level slot (<div>, <details>, <figure>)
   const singleM = val.match(singleTokenRe);
   if (
    singleM &&
    parent.nodeType === 1 &&
    parent.tagName === 'P' &&
    parent.childNodes.length === 1 &&
    parent.parentNode
   ) {
    const slotHtml = slots[Number(singleM[1])] ?? '';
    if (/^\s*<(?:div|details|figure)\b/i.test(slotHtml)) {
     const slotTpl = document.createElement('template');
     slotTpl.innerHTML = slotHtml;
     parent.parentNode.replaceChild(slotTpl.content, parent);
     replacedAny = true;
     continue;
    }
   }
```

**第 3 步：普通文本节点切片重建与元素属性协议净化**。对于混排行内公式、双链与正文的普通文本节点，用 `DocumentFragment` 按匹配区间逐段拼装普通 `TextNode` 与经独立 `<template>` 解析的受保护片段，再一次性 `parent.replaceChild(frag, tn)` 替换。4 轮文本展开结束后，再执行最后一道属性级 `TreeWalker`（`NodeFilter.SHOW_ELEMENT`）：绝不在任何属性里展开 HTML，仅把属性中残留的令牌还原回原始纯文本 `slotRaw`，而且一旦属性名落入 `_URL_ATTR_NAMES`（`href`、`src`、`action`、`formaction` 等），就先剥离控制符与空白再校验 `_DISALLOWED_SCHEME_RE`（拦截 `javascript:`、`vbscript:` 与 `data:`），命中直接删除整条属性，堵死借双链或公式槽位走私恶意协议链接的最后一公里。

```js
   tokenRe.lastIndex = 0;
   const frag = document.createDocumentFragment();
   let lastIdx = 0;
   let m;
   while ((m = tokenRe.exec(val)) !== null) {
    if (m.index > lastIdx) {
     frag.appendChild(document.createTextNode(val.slice(lastIdx, m.index)));
    }
    const slotHtml = slots[Number(m[1])] ?? '';
    const slotTpl = document.createElement('template');
    slotTpl.innerHTML = slotHtml;
    frag.appendChild(slotTpl.content);
    lastIdx = m.index + m[0].length;
    replacedAny = true;
   }
   if (lastIdx < val.length) {
    frag.appendChild(document.createTextNode(val.slice(lastIdx)));
   }
   parent.replaceChild(frag, tn);
  }
  if (!replacedAny) break;
 }
 rootFrag.querySelectorAll(_RAW_TEXT_REMOVE_SELECTOR).forEach((badEl) => badEl.remove());

 // Never expand HTML slots inside element attributes; restore inert plain text via DOM setAttribute
 // and strip URL-bearing attributes if restored value smuggles a disallowed scheme (javascript:/vbscript:/data:).
 const elWalker = document.createTreeWalker(rootFrag, NodeFilter.SHOW_ELEMENT);
 let el;
 while ((el = elWalker.nextNode())) {
  if (!el.attributes) continue;
  const attrs = Array.from(el.attributes);
  for (let i = 0; i < attrs.length; i++) {
   const attr = attrs[i];
   if (attr.value && attr.value.includes(`@@KWSLOT_${nonce}_`)) {
    tokenRe.lastIndex = 0;
    const restored = attr.value.replace(tokenRe, (_, idx) => slotRaw[Number(idx)] ?? '');
    const attrNameLower = attr.name.toLowerCase();
    if (_URL_ATTR_NAMES.has(attrNameLower)) {
     const compact = restored.replace(/[\u0000-\u0020]+/g, '');
     if (_DISALLOWED_SCHEME_RE.test(compact)) {
      el.removeAttribute(attr.name);
      continue;
     }
    }
    el.setAttribute(attr.name, restored);
   }
  }
 }
}
```

---

## 3. 功能规格与运行流程

### 3.1 Obsidian 兼容磁盘存储、无损多编码与 `watchfiles` 外部改盘热监听 `[已落地]`

为了保证磁盘 Markdown 文件随时脱离应用独立可读，同时提供低延迟的派生索引与外部并发编辑保护，后端启动时由 [main.py](../../backend/app/main.py) 的 `lifespan()` 自动调用 `vault.store.on_startup()` 完成增量扫描，并拉起 `vault.watcher.get_watcher().start()`（在 `KW_TESTING=1` 下默认关闭，显式设置 `KW_VAULT_WATCH=1` 可在测试中启用）。根目录由 [config.py](../../backend/app/config.py#L424-L435) 的 `vault_dir()` 按优先级定位：环境变量 `KW_VAULT` 优先（测试环境下未设置则 fail-closed 直接拒绝触碰生产库），其次读取 `settings.vault_path`，默认落于 `data_dir() / "vault"`。

在文件读写与编码兼容层面，[store.py](../../backend/app/vault/store.py) 依次落实现实工程中常见的四道护栏：路径经过 `_norm_rel()` 与 `_is_safe_vault_entry()`（[store.py](../../backend/app/vault/store.py#L243-L278)）阻断目录穿越、隐藏段、符号链接、NTFS Junction 重解析点与 22 个 Windows 保留设备名；外部历史笔记通过 `decode_markdown_bytes()`（[store.py](../../backend/app/vault/store.py#L142-L201)）按 UTF-32 BOM、UTF-16 LE 与 BE（含无 BOM 启发式识别）、UTF-8 BOM、无 BOM UTF-8、`gb18030`（覆盖 GBK）与 `cp1252` 顺序无损解码，绝不擅自改写原磁盘字节，并在 `read_note()` 回传 `sha256` 与 `encoding`；写盘经 `_atomic_write()` 原子替换并刷新 `notes`、`note_links` 与 `notes_fts`；启动及手动 `POST /api/notes/reindex` 经 `scan(full=False)` 比对 `mtime`、`size` 与 `SHA-1` 增量校验并清理已删除孤儿记录。

在外部热监听层面，[watcher.py](../../backend/app/vault/watcher.py)（在 `backend/requirements.txt` 显式锁定 `watchfiles>=1.0.0`）持续监控 `vault_root()`，应用内写盘在完整 `SELF_WRITE_TTL_SECONDS = 2.0` 秒窗口内保持匹配且绝不在首条事件弹出，对外通过 [api/notes.py](../../backend/app/api/notes.py#L105-L140) 暴露的 `GET /api/notes/events` SSE 通道按 `(rel_path, disk_sha256)` 去重推送，并严格遵守 `store.is_isolated_path()` 隔离墙。前端 [notes_view.js](../../frontend/js/notes_view.js#L137-L165) 维护单例 `EventSource`，当外部修改碰撞 `sessionStorage['kw_note_unsaved_v1']` 未保存草稿时无条件保稿并唤起 `#externalConflictModal` 左右对比仲裁窗。

**验收标准**：写入 `../escape.md`、`CON.md`、`数学/NUL.md` 或 `.obsidian/a.md` 均返回 HTTP 400；清空派生表并调用 `POST /api/notes/reindex {"full": true}` 后 `added` 等于磁盘 Markdown 总数且反链完全恢复；GBK、无 BOM UTF-16-LE 与 UTF-8-SIG 笔记无损读取且原磁盘字节 SHA-256 不变；外部改盘撞脏草稿在 `1` 秒内触发且仅触发 `1` 次 `#externalConflictModal`，草稿零丢失，应用内保存触发 `0` 次误报。

---

### 3.2 Obsidian 语法解析、公式化学式加固、双链导航与安全附件 `[已落地]`

为了让知络与 Obsidian Vault 保持语法、链接解析、标题锚点、公式化学式与附件展示的高度一致，前后端分别采用零重依赖纯函数解析器与分层安全渲染管线。在后端，[parser.py](../../backend/app/vault/parser.py#L563) 的 `parse_markdown()` 先通过 `split_frontmatter()` 与内置 YAML 子集解析器 `parse_yaml()` 提取头信息，再经 `content_lines()` 屏蔽围栏代码块、行内代码与 `%%注释%%`，精确抽取 `headings`（含 1 起始行号）、`links`（区分普通双链与嵌入、拆分目标锚点别名并兼容表格内 `\|` 转义和 `^block-id`）、合并正文与 frontmatter 的层级 `tags`（排除纯数字与 URL）、`aliases` 以及行尾或独占行 `blocks`。标题回退顺序为 `frontmatter.title`、去扩展名文件名、首个一级标题与默认未命名。多候选双链由 [store.py](../../backend/app/vault/store.py#L320-L387) 的 `_Resolver.resolve()` 按完整路径、当前目录相对路径、路径后缀、大小写不敏感文件名与别名顺序解析，并由 `_shortest()` 优先最短路径；同时 `store.read_note()` 自动过滤 `session_id`、`session_title`、`origin`、`source`、`last_reviewed` 与 `next_review` 六个内部键生成 `visible_frontmatter`，避免系统字段外露。

在前端渲染层，[markdown.js](../../frontend/js/markdown.js#L615-L1314) 依次执行代码块保护、行内代码保护、表达洁净清洗、KaTeX 公式与化学式渲染、15 类可折叠 Obsidian Callout 净化、嵌入式图片与双链标签转换，最后经 `DOMPurify.sanitize()` 配合第 2.4 节推演的 `_expandSlotsInDomFragment()` 随机 nonce 展开与 Mermaid `strict` 渲染。其中行内 `$` 扫描器 `replaceInlineDollarMath()`（[markdown.js](../../frontend/js/markdown.js#L631-L720)）采用令牌感知策略，严格豁免 `$100-$200`、`$5 and $10` 等同行多货币与 `$HOME`、`$PATH`、`$JAVA_HOME`、`$ANDROID_HOME` 等 Shell 变量，同时内置 IUPAC `\ce{...}` 化学式宏展开 `expandChemistryMacros()`、裸 `\begin{aligned}...\end{aligned}` 提取与末尾截断公式自愈。

在附件与跳转交互上，[main.py](../../backend/app/main.py#L362) 暴露 `GET /api/vault/asset?path=...`，委托 `store.resolve_vault_asset()`（[store.py](../../backend/app/vault/store.py#L1706-L1752)）校验 15 种安全媒体与文档后缀并执行隔离墙与符号链接防护，图片缺失时优雅降级显示纯文本占位。用户点击双链时，[notes_view.js](../../frontend/js/notes_view.js#L11) 的 `resolveWikilinkCreationTarget()` 与 `openByTitle()` 支持相对路径与标题锚点定位（平滑滚动并触发 `.kw-heading-flash` 高亮闪烁），若目标尚未创建则默认落在当前笔记所在目录新建笔记。

**验收标准**：`test_parse_markdown_features`、`test_v5_and_v6_consolidation_and_visible_frontmatter`、`test_notes_permanent_delete_and_pin_and_vault_asset`、`test_vault_watch_dirty_draft_and_obsidian.py` 与 `test_audit1_frontend_xss_css_and_native.py` 全部通过；恶意注入 `<img src=x onerror=alert(1)>` 零脚本执行；请求 `../../etc/passwd` 与 `_private/shot.png` 附件均返回 HTTP 404。

---

### 3.3 分栏编辑、自动补全、草稿防丢与交互逻辑链嵌入 `[已落地]`

笔记工作台针对桌面深度写作与手机轻量阅读提供了差异化默认形态：[notes_view.js](../../frontend/js/notes_view.js) 在宽屏（`> 860px`）默认开启 `split` 双栏实时预览，在窄屏（`<= 860px`）默认开启 `preview` 阅读，并支持经顶栏 `#vaultModeSeg` 在分栏、阅读与源码三种形态间即时切换。为了防止切换视图或意外刷新造成内容丢失，编辑框 `#noteSourceArea` 的每次输入都会实时同步到内存 `this._unsavedDrafts` 与 `sessionStorage['kw_note_unsaved_v1']`（最多保留最近 12 篇），保存按钮随即切换为 `保存 •` 提示；再次打开该笔记时，`loadNote()` 自动比对保存基线 `_savedContent` 并无损恢复未保存正文。

当外部热监听推送变更且当前窗口处于脏草稿状态时，前端冻结静默覆盖并由 [notes_panels.js](../../frontend/js/notes_panels.js#L664-L820) 的 `openExternalConflictModal()` 弹出 `#externalConflictModal` 左右对比窗口（内置大文件异步竞态守卫与设置覆盖层挂起回流机制），提供三项明确仲裁动作：

| 仲裁按钮 | 对应元素编号 | 执行语义与安全保证 |
|---|---|---|
| 保留本地草稿 | `#btnExtKeepDraft` | 维持编辑器与 `sessionStorage` 中的当前草稿不动，学习者可随时按 `Ctrl+S` 覆写磁盘 |
| 另存磁盘副本 | `#btnExtSaveDiskCopy` | 将外部磁盘最新版另存为独立副本文件以保全双方内容，内置防双击并发保护 |
| 载入磁盘最新版 | `#btnExtUseDisk` | 经显式点击确认后放弃本地草稿并载入磁盘最新正文，同时清空对应脏标记 |

在高效写作辅助方面，[notes_panels.js](../../frontend/js/notes_panels.js#L508) 的 `_attachEditorAutocomplete()` 监听光标前文本并弹出 `#kwNoteAcMenu`（上限 10 条候选，支持方向键、`Enter`、`Tab` 与 `Escape`），覆盖 `[[笔记#小标题]]`、`[[笔记名]]` 与非行首 `#标签` 三类补全。保存操作调用 `PUT /api/notes/write` 并刷新索引与图谱，后端离线时自动回退至 `saveLocalDraftNoteForSync()` 写入本地同步草稿队列。此外，更多菜单提供复制纯正文（`#btnCopyNoteText`）与复制完整原始 LaTeX 源码（`#btnCopyRawLatex`）双轨复制，以及一键扫描章节要点生成 `logicdag` 交互画布并经 `safeMathSlice` 防截断插入正文首部（`#btnInsertNoteLogicDag`）。

**验收标准**：单篇 3000 字内实时预览耗时低于 `50ms`；未保存切页再返回文字一字不丢且保存按钮维持 `•` 提示；外部改盘撞脏草稿 `1` 秒内仅弹出 `1` 次仲裁窗且零覆盖；输入 `[[` 选定条目后光标正确落在闭合括号之后；复制源码完整保留原始 `$...$` 与 `$$...$$` 公式。

---

### 3.4 多级文件夹收纳、批量智能整理与置顶归档及永久删除 `[已落地]`

为了满足按学科层级组织资产的需求并消除旧版回收站与归档并存的语义冗余，系统围绕多级目录、自动重链与三键防误删构建了完整的资产管理流程。新建多级目录经 `POST /api/notes/folders` 调用 `store.create_folder()`（[store.py](../../backend/app/vault/store.py#L928)），创建后自动展开目录并聚焦行内新建笔记输入框；目录树与笔记列表统一经 [notes_view.js](../../frontend/js/notes_view.js#L58) 的 `sortNotesEntriesByLang()` 跟随当前界面语种排序，消除旧版硬编码中文字序。

移动或重命名笔记走 `POST /api/notes/move` 与 `store.rename_note()`（[store.py](../../backend/app/vault/store.py#L741)，跨目录重名自动追加 `-2`、`-3` 后缀）：流程先执行 `scan()` 对齐索引，定位所有 `note_links.dst_path = old_rel` 的引用源，仅改写通过路径或文件名命中的双链目标（完整保留 `#小标题` 锚点、`|别名` 以及通过 `aliases` 命中的链接，自动跳过代码块内文本），随后迁移 `note_embeddings` 与知识网 `concepts.note_path` 及 `concept_notes` 绑定并触发 `_relink()` 与图谱同步。当根目录积累大量散乱笔记时，用户可点击整理按钮调用 `POST /api/notes/organize-plan`（`store.suggest_organization()`），系统优先读取 frontmatter 中的 `subject` 或 `category`，其次用内置学科正则匹配标题、标签与正文前 1200 字并在弹窗提供勾选预览与快捷目录芯片，确认后经 `POST /api/notes/organize-apply` 批量收纳并自动同步全库双链。

在生命周期管理上，置顶（`POST /api/notes/pin`）与无损归档（`POST /api/notes/archive`）仅增删 `frontmatter.pinned` 与 `frontmatter.archived`（归档自动清除置顶，原路径与全部双链保持完好并在目录底部可折叠区一键恢复）。删除操作统一经 [notes_panels.js](../../frontend/js/notes_panels.js#L398) 的 `confirmDeleteNoteByPath()` 弹出三键确认框，引导非归档笔记优先选择改为归档保留；用户确认永久删除后调用 `DELETE /api/notes?path=...` 执行 `store.delete_note()` 直接物理移除文件与派生索引（离线时记入 `recordLocalDeletedNoteForSync()`）。早期的 `GET /api/notes/trash` 与 `POST /api/notes/trash/restore` 仅作为 `[已废弃]` 历史兼容接口保留，前端无任何入口。

**验收标准**：`test_store_crud_links_and_rename`、`test_notes_folder_creation_move_and_batch_organize`、`test_note_archive_unarchive_and_rename` 与 `test_notes_permanent_delete_and_pin_and_vault_asset` 全部通过；永久删除后磁盘与 `.trash/` 下零残余副本，归档笔记仍可无损读取且反链不断。

---

### 3.5 全文 FTS5、语义与混合检索及三栏 Obsidian 互查索引 `[部分落地]`

为了兼顾中文短词精确查找、跨词语义召回以及 Obsidian 式交叉导航，后端提供三类检索与两类全库互查接口，其分工如下表所示：

| 检索或互查通道 | 后端接口与实现 | 核心算法与约束 |
|---|---|---|
| **全文检索** | `GET /api/notes/search?mode=fts` 与 `store.search()` | 长度不小于 `3` 字符的词走 SQLite FTS5 `trigram` 与 `-bm25(notes_fts, 0.0, 5.0, 1.0)` 排序（标题权重 `5.0`、正文 `1.0`）；短于 `3` 字符的词（如中文两字词 `内积`）自动由 `LIKE` 补齐，返回 `120` 字符上下文窗口 `snippet` |
| **语义检索** | `GET /api/notes/search?mode=semantic` 与 `store.semantic_search()` | 仅在配置真实嵌入模型时按内容 `hash` 与维度增量补算 `note_embeddings`（每批 `32` 篇、单篇上限 `512` tokens）；未配置真实模型或调用失败时严禁写入伪向量，自动记入 `_enqueue_note_backfill()` 并回退 `_keyword_fallback_search()` 本地多词检索 |
| **混合检索** | `GET /api/notes/search?mode=hybrid` 与 `store.hybrid_search()` | 各取 `max(k * 3, 20)` 候选池做 RRF 融合排序，片段优先保留 FTS 命中句，全程经 `is_isolated_path()` 过滤，单次上限 `200` 条 |
| **全库标签与标题索引** | `GET /api/notes/index` 与 `GET /api/notes/by-tag` | 汇总非归档非隔离笔记的全部层级 `#标签`、按路径分组标题、`all_headings`（上限 `1200` 条）与带锚点出链 `heading_links`（上限 `400` 条）；按标签查询支持父前缀命中子标签并返回 `subtags` |
| **单篇三栏互查** | `GET /api/notes/backlinks?path=...` | 聚合返回反向链接（含锚点与 `200` 字上下文）、本篇出链、未链接提及（忽略短于 `2` 字名称及代码块与 URL 内部，上限 `100` 条）、本篇大纲、标签与共享层级标签的关联笔记 `same_tag_notes`（上限 `24` 篇） |

前端在左侧提供搜索框 `#vaultSearchInp` 与可点击标签云，在右侧提供大纲、双链与同标签三页签面板，支持一键复制 `[[标题#小标题]]` 与跨笔记直达任意小标题。当前前端发起搜索仍固定携带 `mode=hybrid`，在搜索框旁接入 `this.searchMode` 三模式紧凑切换保留在第 11 节 `P2-1` 微调项中。

**验收标准**：`test_search_and_security`、`test_obsidian_heading_index_tag_cross_query_and_section_links` 与 `test_clean_rag_and_v6_memory.py` 全部通过；搜索两字中文词与长词均准确命中，查父标签 `#算法` 同步命中 `#算法/图论` 并返回子标签列表。

---

### 3.6 8 套深度笔记风格（默认 `deep_logic`）与全 AI 产物草稿箱统一审核闸门 `[已落地]`

为了让 AI 沉淀的笔记具备清晰的因果推导骨架，同时把正式资产库的写入主权牢牢交还给学习者，[seed.py](../../backend/app/harness/seed.py#L24) 已将 `DEFAULT_SETTINGS["default_note_style"]` 与 `prompts.note_style(None)` 统一锁定为深度逻辑推导风格 `deep_logic`，并内置简明结构化大纲 `outline`、康奈尔笔记双栏表 `cornell`、原子卡片 `atomic`、问答式 `qa`、教科书式 `textbook`、一页纸速记 `onepage` 与语言学习 `vocab` 共 8 套体例。用户可在草稿复审弹窗或统一草稿工作台调用 `POST /api/chat/drafts/{did}/restyle` 或 `POST /api/learn/drafts/{id}/restyle`（`session_end.restyle_note_draft()`）原地切换风格，保留既有手工微调且不产生重复草稿。

在入口收敛上，[drafts.py](../../backend/app/learn/drafts.py) 以 `study_drafts` 作为统一草稿真相源（覆盖 `note`、`card`、`question` 与 `graph_patch` 四类产物并透明兼容旧 `drafts` 表），全量拦截四路 AI 生成入口，确保用户批准前正式磁盘、闪卡与题库增量均为 `0`：

| AI 生成入口 | 对应路由或工具 | 草稿类别与默认策略 |
|---|---|---|
| **会话结课总结** | `POST /api/chat/sessions/{sid}/end` | 生成 `kind="note"` 草稿，默认 `deep_logic`，经 `T3` 白名单（预算 `13200` tokens）生成并写入 `sessions.meta.draft_refs` |
| **单条回答转存** | `POST /api/chat/sessions/{sid}/message-draft` | 生成 `kind="note"` 草稿，默认 `deep_logic`，同步挂入会话草稿箱索引 |
| **AI 复习闪卡** | `POST /api/learn/ai-arrange` 与 `POST /api/learn/goals/ai-plan` | 生成 `kind="card"` 草稿，返回 `created_cards=0` 与 `staged=True` |
| **AI 出题与工具建提纲** | `POST /api/learn/generate`、`POST /api/learn/search-classic`、`create_quiz` 与 `write_note_outline(action="create")` | 分别生成 `kind="question"` 与 `kind="note"` 草稿，严禁跳过审核直写正式表或磁盘 |

前端通过 [chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js#L76-L346) 的 `showDraftReviewModal()` 提供等高双栏编辑预览、可编辑的知识脉络关联与风格切换，并在 [learn_view.js](../../frontend/js/learn_view.js) 提供统一草稿工作台支持按类型筛选、行内预览与批量审批。用户确认入库时调用 `POST /api/chat/drafts/{did}/accept`（`session_end.accept_draft()`）或 `POST /api/learn/drafts/{id}/commit`（`drafts.commit_draft()`），写入携带 `draft_id`、`note_style`、`source_type` 与 `origin: ai` 溯源头的正式 Markdown 文件，同步知识网关系边并通过 `graph.record_concept_event(..., "note_written")` 严守双证据门控（单边封顶 `0.72`），若来自网课随堂笔记还自动回写 `media_lessons.notes_path`。

**验收标准**：`test_drafts_staging_gate.py`、`test_message_draft_editable_links_and_session_draft_index` 与 `test_arch_deepening_c1_and_bugfixes.py` 全部通过；四类入口批准前正式库增量均为 `0`；口语标题经 `_BAD_CONCEPT_RE` 过滤绝不污染 `concepts` 表。

---

### 3.7 先问理解、纠偏说明与个人表述融合笔记（精读闭环） `[已落地]`

单纯被动浏览笔记难以真正内化，因此笔记顶栏提供理解自测与梳理入口（`#btnUnderstandNote`），由 [note_understand.js](../../frontend/js/note_understand.js) 与 [api/notes.py](../../backend/app/api/notes.py#L471-L629) 共同驱动三步式费曼精读闭环：

1. **第一步 `T2` 理解出题**：前端请求 `POST /api/notes/understand/questions`。后端先校验 `is_private_path()`（命中立即返回 HTTP 403），再用 `assembler.build_scenario_prompt("note_understand", ...)`（`T2` 模板，`learner_task_kind="quiz"`，预算 `5500` tokens，物理屏蔽口头习惯与闲聊记忆）调用 `llm_for("quiz")` 生成 2 至 3 道考查机制与边界前提的问答题，经 `expression.sanitize_learner_text()` 清洗返回；网络或模型异常时前后端均提供 2 题结构化兜底。
2. **第二步作答与 `T3` 融合改写**：学习者在 `820px` 宽模态窗至少作答 1 题后提交至 `POST /api/notes/understand/synthesize`。后端再次校验私密目录后，经 `T3` 模板（预算 `7500` tokens）调用 `llm_for("summarize")`（`temperature=0.35`、`max_tokens=4096`、`json_mode=True`），输出逐题纠偏卡片 `corrections`（清晰区分准确之处、需修正与补充以及修正原因）与保留个人表述的深度因果 Markdown `synthesis_markdown`；同时调用 `graph.record_event_by_name(title, "dialogue_understood", ...)` 记录主动理解事件。前后端双重兜底确保成稿必然保留我的理解与对答记录段落，并由 `stripThinkingText()` 剥离思考标签。
3. **第三步微调与用户显式写回**：模态窗上半区展示逐题核对卡片，下半区展示左右双栏源码与实时预览。未由用户主动点击保存前磁盘零写入；底部提供返回修改、追加到当前笔记（`POST /api/notes/append`）、另存为新笔记（`POST /api/notes/create`，若附带已定稿逻辑链则前置嵌入 `logicdag` 块）以及存成笔记并开新对话接着聊四种去向，保存成功后同步上报 `dialogue_understood` 与 `note_written` 双事件推进掌握度。

**验收标准**：`test_note_understand_questions_and_synthesis` 与 `test_private_folder_isolation_across_all_channels` 通过；全空提交在前端拦截提示，有效提交成稿必含学习者原话与纠偏理由，落盘后笔记列表立即可见。

---

### 3.8 笔记与知识网双向同步、局部脉络叠览与双轨掌握度排期 `[已落地]`

写笔记是知识网生长与双证据掌握度判定的一等公民事件。每当公开笔记执行写入、新建、追加或移动操作后，[api/notes.py](../../backend/app/api/notes.py#L143-L220) 自动调用 `graph.auto_link.sync_note_to_graph(path)`（经 `store.is_isolated_path()` 严格跳过隔离路径），将笔记标签与层级结构同步为知识网概念、父子 `part` 边与双链 `extend` 边，再由 `_emit_note_written_event()` 发射 `note_written` 行为事件（单边被动封顶 `AUTO_PASSIVE_CAP = 0.72`，与主动验证配齐且无错题债务时自动晋级 `mastered`）。草稿入库 `session_end.accept_draft()` 同样走唯一写入口 `record_concept_event()`，全仓实现零生产 `set_mastery()` 绕过；同时知识网 `export_graph(enriched=True)` 增量导出严格隐私隔离的 `note_nodes`、`note_links` 与 `unresolved_links`，支撑学科、分支与具体笔记三级拓扑。

阅读笔记时，前端并行请求 `GET /api/graph/for-note?path=...`（`auto_link.subgraph_for_note()`，附带隐私过滤后的入链 `in_notes` 与出链 `out_notes`），并通过 [notes_panels.js](../../frontend/js/notes_panels.js#L38) 的 `mountMiniGraphOverlay()` 在右下角绘制最多 `14` 个节点的局部 Canvas 2D 脉络叠览窗，支持悬停高亮、收窄放大、点击带笔记节点直跳原文以及一键切入知识网全屏聚焦。点击顶栏掌握状态按钮（`#btnNoteReviewToggle`）可展开 `#noteReviewStrip` 排期条，调用 `POST /api/notes/review`（统一使用 `config.logical_today()` 更新 `last_reviewed`、`status` 与 `next_review`）：显式点击标为已掌握时写入 `user_manual_mastery` 独立来源立即生效并保留后续真题答错温和回调提醒（对齐 [ADR 0002](../adr/0002-dual-track-mastery-and-explicit-manual-override.md)），仅设置 `+1`、`+3`、`+7` 或 `+30` 天排期时发射 `deferred` 且不突破 `0.72` 封顶；点击生成复习卡（`#btnNoteForgotCard`）则打包为带 `source_ref` 的卡片草稿提交至 `POST /api/learn/drafts`（离线时写入 `localStorage['kw_study_drafts_v1']`）。

**验收标准**：`test_notes_and_kb_auto_generate_graph_and_overlay_sources`、`test_graph_includes_note_nodes_and_wikilink_order`、`test_dual_track_mastery_and_graph.py`、`test_arch_deepening_c1_and_bugfixes.py` 与 `test_graph_three_tier_and_obsidian_parity.py` 全部通过。

---

### 3.9 开放 JSON Canvas 1.0 读写互通 `[部分落地]`

为了与 Obsidian Canvas 无缝读写同一 `.canvas` 文件，后端暴露 `GET /api/notes/canvas`（无参列举全部画布，带 `path` 读取单个画布）与 `PUT /api/notes/canvas`，并在 `GET /api/notes/tree` 自动纳入 `.canvas` 文件。读取时，[store.py](../../backend/app/vault/store.py#L1619-L1696) 的 `read_canvas()` 经 `_norm_rel(path, ".canvas")` 安全校验并多编码解码 JSON，自动补齐默认 `nodes` 与 `edges` 数组；写入前由 `_validate_canvas()` 严格验证 `text`、`file`、`link` 与 `group` 四类节点类型、节点与边 `id` 唯一性、几何坐标数值化、`file` 节点路径防穿越、边端点存在性以及方向枚举（`top`、`right`、`bottom`、`left`），同时透传未知扩展字段以保持前向兼容，最终以制表符缩进（`indent="\t"`）原子写盘。前端原生 `.canvas` 可视化编辑器当前规划于 Phase 5（见第 11 节 `P2-4`）。

**验收标准**：`test_notes_api_and_canvas` 通过；提交重复节点 `id`、悬空边端点或 `file: "../secret.md"` 均返回 HTTP 400，正常写入的 `.canvas` 文件可直接在原生 Obsidian 中无损打开。

---

### 3.10 收归 `VaultStore` 的全隔离墙、双独立隐私锁与 AI 写入快照回滚 `[已落地]`

为了彻底杜绝私密笔记、记忆档案与同步冲突副本经任意业务渠道意外外泄，系统在配置层与存储层实施双重收口。在配置层，[config.py](../../backend/app/config.py#L144-L155) 提供两把彼此独立且数据库异常时 Fail-Closed 的隐私主锁：`privacy.private_vault_enabled`（默认开启，设置页 `#prPrivateVaultEnabled`）与 `privacy.airgapped_offline`（默认关闭，设置页 `#prAirgappedOffline`，[studio_view.js](../../frontend/js/studio_view.js#L1995-L2009)）。开启私密保护且关闭纯断网时，普通笔记照常使用云端对话与同步，私密目录保持绝对物理隔离。在存储层，[store.py](../../backend/app/vault/store.py#L1319-L1382) 将四类路径统一收归 `is_isolated_path()` 单一入口，并在全站七条数据通道实施强制拦截：

| 拦截通道 | 涉及模块与接口 | 物理隔离行为 |
|---|---|---|
| **通道 1：知识库导入** | `api/kb.py`（`POST /api/kb/from-notes` 与单文档上传） | 自动跳过隔离路径，直接上传 `vault:_private/...` 或冲突副本返回 HTTP 403 |
| **通道 2：笔记精读分析** | `api/notes.py`（`understand/questions` 与 `synthesize`） | 命中私密目录直接返回 HTTP 403（`ERR_PRIVATE_VAULT_ISOLATED`），正文不出本机 |
| **通道 3：Agent 读写工具** | `harness/tools.py` 与 `harness/code_runner.py` | `read_note` 校验私密目录，`_is_ai_note_write_blocked()` 覆盖 `create_note`、`update_note`、`append_note` 与 `write_note_outline` 全部写工具 |
| **通道 4：知识网与三级图谱** | `graph/auto_link.py` 与 `graph/graph.py` | 同步、`subgraph_for_note` 与 `_enrich_graph_export()` 全面过滤隔离路径与私密标题 |
| **通道 5：跨端同步出站与入站** | `api/sync.py` 与 `sync/{bundle,merge}.py` | 双向阻断私密目录出站与入站覆写，冲突副本以 `.conflict-*.md` 保留但在常规视图隔离 |
| **通道 6：检索、互查、热监听与附件** | `store.py` 全部检索与索引函数、`watcher.py`、`resolve_vault_asset()` | 均强制执行 `is_isolated_path()` 与符号链接守卫，绝不建索引、不广播、不外发附件 |
| **通道 7：复习队列与学习统计** | `daily_plan.get_today_queue()` 与 `learner.learning_stats()` | 只读扫描时统一排除隔离目录，避免私密笔记出现在今日队列或月历账单 |

针对 Agent 修改普通笔记的场景，[preferences.py](../../backend/app/preferences.py#L120-L135) 的 `apply_preferences_tx_side_effects()` 将 `interaction.confirm_note_write`（默认 `True`）联动至四个 AI 笔记写工具，开启时自动置为 `ask` 审批态（绝不覆盖用户已设定的 `deny`，并禁止远控补丁将其降级为 `auto`）；每次写工具执行前均由 [checkpoints.py](../../backend/app/harness/checkpoints.py) 在 `run_checkpoints` 表留存字节级快照，支持经 `POST /api/chat/runs/{run_id}/revert` 一键撤销还原。

**验收标准**：`test_privacy_dual_locks.py`、`test_private_folder_isolation_across_all_channels`、`test_private_vault_folder_hidden_from_search_and_read_note`、`test_privacy_local_only_redact_traces_and_confirm_note_write` 与 `test_audit1_backend_security_and_isolation.py` 全部通过。

---

## 4. 用户使用路径

### 4.1 首次冷启动路径

当用户以全新空 Vault 首次进入笔记板块时，左侧目录区展示标题、新建文件夹与新建笔记按钮、搜索框及暂无笔记提示；主内容区居中展示诚实空态引导卡（桌面端提示“还没有笔记”，手机端提示“手机里还没有笔记”），提供新建笔记主按钮、跨端同步次按钮以及资料商城开放讲义入口，绝不塞入虚假示例笔记。用户点击新建笔记弹出 `500px` 表单后，目标文件夹默认预填由学段与专业推断的 `defaultNoteFolder()` 并附快捷目录芯片，输入标题提交后立刻落盘并切入对应设备的默认编辑或阅读视图。

### 4.2 日常使用闭环路径

在日常学习中，笔记板块与对话、知识网、练习形成连贯闭环：首先，用户在对话页点击单条回答下方的存草稿箱或顶栏总结入库，AI 按默认 `deep_logic` 体裁生成草稿并挂入会话草稿箱索引；打开双栏复审弹窗微调正文、切换风格或编辑知识脉络后点击确认入库，正式文件落盘并自动跳转打开。随后，用户在桌面分栏视图实时编辑并借助 `[[` 与 `#` 自动补全串联旧知，经右侧三栏按小标题、双链与共享标签交叉查阅，并通过理解自测与梳理完成 2 至 3 题费曼精读融合，将纠偏后的个人表述追加或另存。最后，当散乱笔记增多时使用批量智能整理一键归类并自动重写全库双链，打开右下角知识脉络叠览窗检视局部拓扑，并通过顶栏掌握状态条设置复习排期或提取闪卡草稿。

### 4.3 断网与异常兜底路径

面对网络中断、并发改盘或误操作等异常场景，系统按四条确定性规则兜底：其一，当后端离线或手机未连电脑时，笔记列表自动降级读取 `sync_manager.js` 本机已同步缓存并展示已同步徽标，新建、编辑保存与删除均自动落入本地同步队列并弹出明确的分端提示，重连后自动合并；其二，编辑区未保存改动在切页或刷新前实时镜像至 `sessionStorage['kw_note_unsaved_v1']`，切回原篇自动恢复，若外部编辑器同时修改磁盘同一文件则绝对保住本地草稿并弹出 `#externalConflictModal` 三选一对比仲裁窗；其三，搜索零命中、坏图附件与无标题大纲均有明确友好占位（缺失图片降级为纯文本附图占位）；其四，删除始终经三键确认引导优先无损归档，对 `_private/` 内笔记发起云端精读分析则明确返回 HTTP 403 且正文绝不离开本机。

---

## 5. 模块间通信契约

下表仅列出允许的跨模块接口、事件与数据流向；全部越界禁则收口于第 7 节并在末列以 `L-xx` 编号关联。

| 通信方向 | 允许的接口、事件与载荷 | 数据内容与生效语义 | 关联约束 |
|---|---|---|---|
| **对话与草稿箱 → 笔记存储核** | `POST /api/chat/sessions/{sid}/end`、`POST /api/chat/sessions/{sid}/message-draft`、`POST /api/chat/drafts/{did}/restyle`、`POST /api/chat/drafts/{did}/accept`、`/api/learn/drafts*` | 全 AI 产物经 `T3` 白名单暂存 `study_drafts`（默认 `deep_logic`，支持原地重排），用户亲自批准后由 `store.create_note()` 落盘并写入溯源 frontmatter | `L-01`、`L-05`、`L-06` |
| **外部热监听 → 前端笔记工作台** | `GET /api/notes/events`（SSE `external_note_changed` 与 `external_note_deleted`） | `2.0` 秒 TTL 自写回声抑制、`(rel_path, disk_sha256)` 去重与隔离墙过滤；碰撞未保存草稿时保稿并弹出 `#externalConflictModal` | `L-04`、`L-16` |
| **Agent Harness ↔ 笔记存储核** | 读：`search_notes`、`read_note`、`list_user_files`、`read_user_file`；写：`create_note`、`update_note`、`append_note`、`write_note_outline` 及 `checkpoints.record_note_*` | 全部读写走 `VaultStore` 统一隔离墙；新建提纲走草稿箱，修改既有笔记服从 `confirm_note_write` 审批并写 `run_checkpoints` 支持撤销 | `L-04`、`L-05`、`L-10` |
| **笔记接口 → 知识网模块** | `sync_note_to_graph(path)`、`record_concept_event()`（`note_written`、`user_manual_mastery`、`deferred`）、`record_event_by_name()`（`dialogue_understood`）、`reconcile_note_rename()` | 写盘后同步标签层级与双链至图谱，自动保存发射 `note_written` 严守 `0.72` 封顶，显式手标发射 `user_manual_mastery`，重命名同步迁移绑定路径 | `L-03`、`L-07`、`L-08` |
| **知识网模块 → 笔记工作台** | `GET /api/graph/for-note?path=...`、`GET /api/graph`（`note_nodes`、`note_links`、`unresolved_links`） | 只读查询当前笔记直连节点、1 至 2 跳局部子图与隐私过滤后的入出链笔记，供叠览窗与三级拓扑使用 | `L-07`、`L-12` |
| **笔记存储核 → 知识库 RAG** | `POST /api/kb/from-notes`、`store.hybrid_search(include_private=False)` | 仅向知识库提供经 `is_isolated_path()` 过滤后的公开笔记正文；无真实嵌入模型时零伪向量回退本地多词检索 | `L-04`、`L-09` |
| **笔记工作台 → 练习模块** | `POST /api/learn/drafts`（离线回退 `localStorage['kw_study_drafts_v1']`）；`daily_plan.get_today_queue()` | 将笔记要点包装为带 `source_ref` 的复习卡草稿进草稿箱审阅；今日复习队列只读扫描公开笔记的 `next_review` | `L-04`、`L-08` |
| **笔记存储核 ↔ 跨端同步** | `api/sync.py` 读写公开 `.md` 与追加 `.conflict-*.md`；前端离线调用 `getLocalSyncedNotes`、`saveLocalDraftNoteForSync` 与 `recordLocalDeletedNoteForSync` | 双向 AEAD 加密信封同步公开笔记，`_private` 与 `_memories/` 双向阻断，冲突副本交由 `VaultStore` 统一隔离 | `L-04`、`L-13`、`L-14`、`L-16` |
| **系统设置 → 笔记存储核** | `settings.vault_path`、`KW_VAULT`、`privacy.private_vault_enabled`、`privacy.airgapped_offline`、`privacy.private_folders`、`interaction.confirm_note_write`、`harness.default_note_style` | 下发笔记库目录、双独立隐私主锁、私密目录清单、AI 写确认策略与默认 `deep_logic` 结课体裁 | `L-01`、`L-04`、`L-05` |

---

## 6. 可调参数清单

下表参数均核对至 2026-12-14 现行代码精确位置，暴露层级如实反映当前实码状态。

| 参数名 | 定义位置（文件与行号） | 默认值与范围 | 暴露层级 | 调整后的实际影响 |
|---|---|---|---|---|
| `vault_path` | [config.py:424-435](../../backend/app/config.py#L424-L435)、[api/system.py:383](../../backend/app/api/system.py#L383)、[preferences.py:117-118](../../backend/app/preferences.py#L117-L118) | 默认 `data_dir() / "vault"`；`KW_VAULT` 优先级最高（`KW_TESTING=1` 下未设则 fail-closed） | API 与环境变量（`PUT /api/system/preferences`，设置表单 UI 见 `P2-1`） | 指向已有 Obsidian Vault 目录实现零拷贝互通；切换后需触发 `POST /api/notes/reindex` |
| `default_note_style` | [seed.py:24,45-87](../../backend/app/harness/seed.py#L24) | 默认 `"deep_logic"`（内置 `deep_logic`、`outline`、`cornell`、`atomic`、`qa`、`textbook`、`onepage`、`vocab` 共 8 套及自定义模板） | 复审弹窗与草稿工作台原地切换，默认项走 `PUT /api/harness/settings` | 决定 AI 新建笔记与对话总结草稿的默认版式结构与深度推导密度 |
| `private_vault_enabled` 与 `airgapped_offline` | [config.py:147-148,285-295](../../backend/app/config.py#L147-L148)、[studio_view.js:2000,2008](../../frontend/js/studio_view.js#L2000) | 双独立主锁：默认 `private_vault_enabled = True`、`airgapped_offline = False`（数据库异常 fail-closed） | 设置隐私与数据页独立开关（`#prPrivateVaultEnabled` 与 `#prAirgappedOffline`） | 分别独立控制私密目录隔离与全应用纯断网模式，互不绑架 |
| `private_folders` 与 `VaultStore` 隔离墙 | [config.py:153](../../backend/app/config.py#L153)、[store.py:1319-1382](../../backend/app/vault/store.py#L1319-L1382) | `private_folders` 默认 `["_private"]`；`is_isolated_path()` 统一拦截 `_private`、`_inbox`、`_memories/` 与 `.conflict-*.md` | API（`PUT /api/system/preferences` `privacy.private_folders`，自定义输入 UI 见 `P2-1`） | 决定收归 `VaultStore` 单一入口的全通道物理隔离边界 |
| `SELF_WRITE_TTL_SECONDS` 与 `_MAX_INLINE_CONTENT_CHARS` | [watcher.py:36-38](../../backend/app/vault/watcher.py#L36-L38) | 自写回声抑制 TTL `2.0` 秒（绝不在首事件弹出）；SSE 内联正文上限 `262144` 字符 | 内核常量（代码层） | 吸收 Windows NTFS 原子替换双事件确保应用内保存零误报，并防止超大文件堵死 SSE 队列 |
| `confirm_note_write` | [config.py:140](../../backend/app/config.py#L140)、[preferences.py:120-135](../../backend/app/preferences.py#L120-L135)、[tools.py:65,109](../../backend/app/harness/tools.py#L65) | 默认 `True`（布尔值） | API（`PUT /api/system/preferences` `interaction.confirm_note_write`，远控补丁禁降级为 `auto`；全局 UI 见 `P2-1`） | 开启时强制将 4 个 AI 笔记写工具置为 `ask` 审批态且不覆盖用户已有 `deny` |
| `mode` | [notes_view.js:88](../../frontend/js/notes_view.js#L88) | 视口 `> 860px` 默认 `split`，`<= 860px` 默认 `preview`；可选 `split`、`preview`、`source` | 笔记顶栏常驻分段切换器 `#vaultModeSeg` | 切换桌面双栏精编、纯屏阅读与纯源码编辑形态 |
| `searchMode` | [notes_view.js:93,2095](../../frontend/js/notes_view.js#L93)、[api/notes.py:374](../../backend/app/api/notes.py#L374) | 前端默认 `hybrid`（当前请求固定 `hybrid`）；后端默认 `fts`，可选 `fts`、`semantic`、`hybrid` | 后端 Query 参数 `mode`（前端三模式切换见 `P2-1`） | 权衡精确字面匹配、跨词向量召回与 RRF 混合排序 |
| `limit`（搜索条数） | [api/notes.py:374](../../backend/app/api/notes.py#L374)、[store.py:1392,1402](../../backend/app/vault/store.py#L1392) | API 默认 `20`，范围 `1` 至 `200`；底层 `store.search()` 封顶 `500` | API Query 参数 | 影响单次检索返回的候选条数与排序耗时 |
| `_EMBED_BATCH` 与 `_EMBED_MAX_TOKENS` | [store.py:52-53](../../backend/app/vault/store.py#L52-L53) | 每批 `32` 篇；单篇截断上限 `512` tokens | 内核常量（代码层） | 控制语义检索补算真实嵌入的批大小与截断长度，无真实模型时零伪向量写入 |
| `_SNIPPET_WIDTH` | [store.py:54,1306](../../backend/app/vault/store.py#L54) | `120` 字符（反链与未链接提及上下文上限 `200` 字符） | 内核常量（代码层） | 决定检索结果摘要与反链上下文的截断宽度 |
| `kw_note_unsaved_v1` 槽位上限 | [notes_view.js:106,353](../../frontend/js/notes_view.js#L106) | 最多保留最近 `12` 篇未保存草稿 | 前端常量（`sessionStorage`） | 控制浏览器会话级未保存正文缓存占用，防止超出存储配额 |
| `vault_index` 返回上限 | [store.py:1133-1202](../../backend/app/vault/store.py#L1133) | `all_headings <= 1200`、`heading_links <= 400`、`same_tag_notes <= 24` | 内核常量（代码层） | 防止万级标题规模下前端右侧三栏 DOM 渲染卡顿 |
| `auto_link` 提取上限 | [auto_link.py:278](../../backend/app/graph/auto_link.py#L278) | 单篇最多提取 `5` 个章节子概念、`8` 个双链概念 | 内核常量（代码层） | 防止单篇长笔记在知识网中制造过密星型噪声节点 |
| 精读与总结模型预算 | [assembler.py:115-154](../../backend/app/harness/assembler.py#L115-L154)、[api/notes.py:567-573](../../backend/app/api/notes.py#L567-L573)、[session_end.py:267](../../backend/app/harness/session_end.py#L267) | `note_understand` 预算 `5500` tokens（`T2`）；`note_synthesize` 预算 `7500` tokens（`T3`）；`session_summary` 预算 `13200` tokens（`T3`）；输出 `max_tokens=4096`，`temperature=0.35` | 场景白名单契约（代码层） | 平衡长笔记因果推导完整度与单次调用 Token 成本 |

---

## 7. 设计限制与工程红线

本节集中归口笔记模块的全部禁区、反例后果、安全边界与已定稿产品决策（编号 `L-01` 至 `L-16`），供实现与代码审查逐条核验：

- **`L-01` 磁盘唯一真相源与零数据锁定**：禁止将用户笔记正文仅存于 SQLite 或私有二进制格式；所有正式笔记必须以标准 Markdown 文件落盘至 `vault_path`，SQLite 仅保存可随时由 `POST /api/notes/reindex` 无损重建的派生索引，严禁强行锁死私有语法导致原生 Obsidian 无法阅读。原因在于保障学习资产长期归属权与双端互通。检查方式为清空四张派生表后执行全量重建并核验 100% 恢复。
- **`L-02` 路径安全与 Windows 文件系统边界（对应 `KW-024`）**：严禁任何相对路径越出 `vault_root()`；禁止访问或写入绝对路径、盘符路径、`..` 父段、空字节、以 `.` 开头的隐藏段、末尾含空格或点的路径段、越界符号链接及 22 个 Windows 保留设备名；禁止跳过同目录临时文件原子替换而直接覆写磁盘。原因在于防目录穿越、防系统保留名 I/O 异常以及防崩溃产生半截损坏文件。检查方式为运行 `test_search_and_security` 与 `test_accel_batch_cosine_dimension_validation_and_vault_windows_reserved`。
- **`L-03` 取消多余回收站、统一无损归档与三键永久删除（对应 `KW-022`）**：禁止新增或恢复 `.trash/` 软删除流程与双套回收站界面；日常防误删统一采用 `frontmatter.archived` 无损归档（保留原路径与全部双链），永久删除必须经三键确认弹窗并直接物理移除文件与索引；英文文案严禁出现误导性回收站字样。原因在于消除归档与回收站语义冗余。检查方式为运行 `test_notes_permanent_delete_and_pin_and_vault_asset` 与 `test_note_archive_unarchive_and_rename`。
- **`L-04` 隔离目录统一门禁与零明文敏感信息（对应 `KW-167`）**：`_private`、`_inbox`、`_memories/` 与 `.conflict-*.md` 同步冲突副本的隔离门禁必须收归 `VaultStore.is_isolated_path()` 单一入口，严禁流入知识库导入、云端精读、Agent 读写工具、知识网同步与导出、跨端同步、默认检索与互查索引、热监听广播、今日队列及附件接口；代码、日志、截图、诊断包与安装包中严禁出现明文 API Key、Token、密码或局域网与回环地址。原因在于杜绝隐私外泄与跨端污染。检查方式为运行 `test_privacy_dual_locks.py` 与 `test_audit1_backend_security_and_isolation.py`。
- **`L-05` 全 AI 笔记统一草稿箱审核与 `confirm_note_write` 写权限约束（对应 `KW-020`）**：所有 AI 新建笔记（含对话结课总结、单条回答转存、精读整理、网课笔记与工具新建提纲）严禁跳过 `study_drafts` 草稿箱用户确认而静默入库；Agent 修改既有笔记调用 `_NOTE_WRITE_TOOLS` 时严禁绕过 `interaction.confirm_note_write` 审批，切换该开关严禁覆盖用户已显式设置的 `deny` 策略，且写前必须记录 `run_checkpoints` 快照支持一键撤销。原因在于守住用户对个人笔记库的最终编辑主权。检查方式为运行 `test_drafts_staging_gate.py` 与 `test_privacy_local_only_redact_traces_and_confirm_note_write`。
- **`L-06` `T2` 与 `T3` 物理白名单隔离与口语问句过滤（对应 `KW-017`、`KW-020`）**：笔记精读出题必须走 `T2` 白名单，精读融合与结课总结必须走 `T3` 白名单，严禁私拼提示词混入口头讲课习惯或闲聊记忆；严禁编造学习者未说过的话、裸露 `<think>` 标签或使用彩色 Emoji 与装饰括号，且严禁将口语问句原句写入 `concepts` 表。原因在于保障沉淀笔记的推导纯净度与概念干净度。检查方式为核查 `assembler.py` 映射、`sanitize_learner_text()` 调用与 `_BAD_CONCEPT_RE` 单测。
- **`L-07` 掌握度双轨真相源与禁止越权改写图谱状态（[ADR 0002](../adr/0002-dual-track-mastery-and-explicit-manual-override.md)）**：自动保存与 AI 草稿入库发射 `note_written` 时严守单边封顶 `0.72` 的双证据门控，严禁仅浏览点击即抬高掌握度，严禁绕过 `record_concept_event()` 直接执行裸 `UPDATE concepts SET mastery=...`；仅用户显式点击标为学会等手动控制时允许经 `user_manual_mastery` 立即生效，且不豁免后续真题答错温和回调提醒。原因在于保证全站掌握度口径唯一真实。检查方式为运行 `test_dual_track_mastery_and_graph.py` 与 `test_zero_production_set_mastery_bypasses`。
- **`L-08` 内部 Frontmatter 零外露与前端富文本 XSS 零容忍（对应 `KW-021`、`KW-164`）**：阅读预览与附件弹窗严禁暴露 `session_id`、`session_title`、`origin`、`source`、`last_reviewed` 与 `next_review` 等内部键；Markdown 与 Callout 渲染必须经 `DOMPurify.sanitize()` 配合 DOM `Text` 节点 `TreeWalker` 随机 nonce 槽位展开与 `esc()` 转义，Mermaid 必须锁定 `securityLevel: 'strict'`，禁止直接拼接未转义 HTML。原因在于防止系统字段干扰阅读并彻底封堵恶意 Markdown 脚本执行。检查方式为运行 `test_v5_and_v6_consolidation_and_visible_frontmatter`、`test_audit1_frontend_xss_css_and_native.py` 与 `scripts/preflight.py` Layer `3F-2`。
- **`L-09` 渲染边界保护与数学公式零裸露（对应 `KW-025`）**：全站数学公式统一经 KaTeX 渲染与 `safeMathSlice` 安全截断，禁止在逻辑链卡片或正文预览裸露 `$...$` 源码；行内 `$` 扫描严格豁免 `$100-$200` 多货币与 `$HOME`、`$JAVA_HOME` 等 Shell 变量，支持 `\ce{...}` 化学式与裸 `\begin{aligned}`；Mermaid 容错重试严禁全局删除尖括号破坏箭头语法。原因在于避免截断崩溃与误解析货币或环境变量文本。检查方式为运行 `test_vault_watch_dirty_draft_and_obsidian.py` 中的真实 Node ESM KaTeX 用例。
- **`L-10` 外部文件编码守恒与附件白名单边界（对应 `KW-023`、`KW-024`）**：`GET /api/vault/asset` 仅允许返回 `_SAFE_ASSET_EXTS` 白名单内的 15 种安全后缀且经隔离墙与符号链接校验，严禁返回 `.py`、`.exe`、`.sqlite`、`.env`、`.md` 或任何隔离目录资源；外部非 UTF-8 笔记读取必须经 `decode_markdown_bytes()` 无损探测，严禁擅自覆写原磁盘字节。原因在于防止任意文件读取与破坏历史文件编码。检查方式为验证非法路径返回 HTTP 404 及运行磁盘字节 SHA-256 守恒单测。
- **`L-11` 国际化排序与非硬编码默认目录约束（对应 `KW-023`）**：禁止在未建双链新建或新建笔记时将默认目录硬编码为单一学科，必须由 `resolveWikilinkCreationTarget()` 优先当前笔记目录并回退 `defaultNoteFolder()`；目录与列表排序统一经 `sortNotesEntriesByLang()` 跟随当前 `getUiLang()`。原因在于适配全学段多学科与多语界面。检查方式为运行 `test_vault_watch_dirty_draft_and_obsidian.py` 双链落点与多语排序断言。
- **`L-12` 性能与索引规模上限**：单次目录与索引构建禁止在主线程全量加载全部笔记正文；`vault_index()` 硬限 `all_headings <= 1200`、`heading_links <= 400`、`same_tag_notes <= 24`；脉络叠览窗单次绘制不超过 `14` 个节点；真实嵌入增量批大小不超过 `32`、单篇截断不超过 `512` tokens；`sessionStorage` 最多留存 `12` 篇未保存草稿；热监听 SSE 内联正文上限 `262144` 字符，增量响应目标不超过 `1` 秒。原因在于确保千篇级笔记库流畅不卡顿。检查方式为 500 篇模拟库基准测试切笔记耗时低于 `300ms`。
- **`L-13` 双端独立人体工学与资产同步一致性（对应 `KW-144`）**：手机窄屏（`<= 860px`）默认以阅读模式启动，目录与右侧索引采用抽屉形态，禁止出现横向溢出且底部保留不少于 `96px` 的功能球安全净空；修改 `frontend/` 下任意文件后必须运行 `node mobile/scripts/sync_web.mjs` 并经 `scripts/preflight.py` Layer `3B` 核验 179 个网页文件哈希完全一致。原因在于杜绝移动端排版错乱与双端代码漂移。检查方式为运行四层门禁 `Layer 3B` 与 `Layer 4`。
- **`L-14` 离线优先与无障碍动效尊重**：后端不可达时笔记读写建删必须平滑降级至本地同步缓存并展示诚实提示，禁止白屏或静默丢稿；标题闪烁与折叠动效尊重 `prefers-reduced-motion`，展开箭头遵循全站镜像指向规则，视觉严格限定在 `classic`、`pure` 与 `atelier` 三套皮肤令牌内（零活跃 `backdrop-filter`、零业务 `!important`、零彩色 Emoji）。原因在于保障无网连续性与全站视觉一致。检查方式为断网手测与 `Layer 3E`、`Layer 3F-1` 静态扫描。
- **`L-15` 工程协作与测试隔离红线**：开发与测试文件限定在工作区内，自动化测试严禁占用正式端口 `8765` 与保留端口 `8767`，必须设置 `KW_TESTING=1` 与隔离 `KW_DATA`、`KW_VAULT` 及高位端口（`18765+` 或 `0`）。原因在于隔离真实用户笔记库与运行中进程。检查方式为核查 `conftest.py` 临时夹具与 `config.py` fail-closed 防护。
- **`L-16` 外部改盘热重载草稿绝对保护与自写回声抑制禁则（工单 11 定稿）**：`VaultWatcher` 必须维持 `2.0` 秒不弹出自写回声抑制与 `(rel_path, disk_sha256)` 去重，保证应用内保存零误报；外部改盘碰撞 `sessionStorage['kw_note_unsaved_v1']` 或 `this._unsavedDrafts` 未保存草稿时严禁静默覆盖或丢稿，必须无条件保稿并弹出 `#externalConflictModal` 三选一对比仲裁弹窗。原因在于防止用户长篇推导草稿被外部软件或同步工具意外冲毁。检查方式为运行 `test_vault_watch_dirty_draft_and_obsidian.py` 与双视口实机验收。

---

## 8. 测试方法与真实测试代码解析

### 8.1 测试体系与设计思路

笔记内核同时涉及底层磁盘文件 I/O、多字节编码探测、操作系统文件系统通知、六通道隐私隔离、双栏富文本安全渲染以及 AI 草稿闸门，因此项目组合了五类互补的自动化验证手段：

1. **字节级编码守恒与路径安全单测**：把真实的 GB18030、无 BOM UTF-16-LE、UTF-16-BE 与 UTF-8-SIG 字节流直接写入隔离临时磁盘，先后通过 `store.read_note()` 与 HTTP 接口验证无乱码、无空字节，最后直接比对原盘 `read_bytes()` 证明字节零篡改。
2. **真实 NTFS 文件监听状态机与 ASGI SSE 联调测试**：既在单元层直接驱动 `VaultWatcher.process_fs_path()` 验证双次自写回声抑制与外部哈希去重，又在真实临时目录拉起 `watchfiles.awatch` 并用 `os.replace()` 模拟外部编辑器原子替换，配合 ASGI 内存协程直连 `GET /api/notes/events` 验证端到端 `1` 秒内送达。
3. **全通道隐私隔离与重加锁防缓存泄露测试**：同时构造公开笔记、`_private`、`.conflict-`、`_inbox` 与 `_memories` 五类文件，串联验证列表、FTS5、语义检索、知识库导入、对话上下文装配以及关闭保护后再重新加锁时的索引与缓存即时清理。
4. **Node ESM 真实前端公式与 XSS 沙箱测试**：通过 Python 子进程直接调用 Node ESM 加载真实前端模块，运行真实 KaTeX 与 `DOMPurify` 校验货币豁免、化学式展开以及恶意载荷零脚本逃逸。
5. **四层门禁与双视口无头浏览器冒烟**：由 [scripts/preflight.py](../../scripts/preflight.py) 统一校验 179 个双端网页文件哈希、48 个 ESM 模块语法、305 条路由对齐、`Layer 3F-2` XSS 防护规则以及桌面与手机双视口实机页面。

#### 常用测试执行命令

```powershell
# 1. 运行本模块核心回归测试集（严格隔离 KW_TESTING=1，不触碰正式笔记库）
$env:KW_TESTING="1"; $env:NO_PROXY="127.0.0.1,localhost"
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_vault.py backend\tests\test_vault_watch_dirty_draft_and_obsidian.py backend\tests\test_drafts_staging_gate.py backend\tests\test_privacy_dual_locks.py backend\tests\test_dual_track_mastery_and_graph.py backend\tests\test_clean_rag_and_v6_memory.py backend\tests\test_graph_three_tier_and_obsidian_parity.py backend\tests\test_arch_deepening_c1_and_bugfixes.py -q

# 2. 日常迭代只读快检（约 15 秒，不改动工作区文件）
backend\.venv\Scripts\python.exe scripts\preflight.py --fast --check-only

# 3. 交卷前完整四层门禁（包含全仓 510 项 pytest、33 项离线评测与双视口冒烟）
backend\.venv\Scripts\python.exe scripts\preflight.py
```

#### 仓库现有回归测试文件对照表

| 测试文件 | 核心验证覆盖范围 |
|---|---|
| [test_vault.py](../../backend/tests/test_vault.py) | `parse_markdown` 全语法、CRUD 与别名反链、重命名全库双链重写、FTS5 与短词 `LIKE` 及 RRF 混合检索、路径穿越拦截、JSON Canvas 1.0 读写 |
| [test_vault_watch_dirty_draft_and_obsidian.py](../../backend/tests/test_vault_watch_dirty_draft_and_obsidian.py) | 真实 Windows NTFS `watchfiles.awatch`、`2.0` 秒不弹出自写抑制、`(rel_path, disk_sha256)` 去重、ASGI SSE `/api/notes/events`、GBK 与 UTF-16 无损解码字节守恒、同目录未建双链与多语排序、Node ESM 真 KaTeX 公式豁免与化学式、前端脏草稿冲突守卫 |
| [test_drafts_staging_gate.py](../../backend/tests/test_drafts_staging_gate.py) | 四类 AI 产物统一 `study_drafts` 草稿箱闸门（批准前正式库增量 `0`）、`default_note_style="deep_logic"`、原地 `restyle` 保留编辑与溯源 frontmatter 落盘 |
| [test_privacy_dual_locks.py](../../backend/tests/test_privacy_dual_locks.py) | `private_vault_enabled` 与 `airgapped_offline` 双独立锁、`VaultStore.is_isolated_path()` 全通道拦截及重加锁清缓存防回漏 |
| [test_dual_track_mastery_and_graph.py](../../backend/tests/test_dual_track_mastery_and_graph.py) | `note_viewed` 与 `note_written` 被动封顶 `0.72`、`POST /api/notes/review` 显式手标 `user_manual_mastery` 即时生效与错题温和回调 |
| [test_clean_rag_and_v6_memory.py](../../backend/tests/test_clean_rag_and_v6_memory.py) | 无真实嵌入模型时零伪向量写入并平滑回退本地多词关键词检索、`_memories/` 物理隔离 |
| [test_graph_three_tier_and_obsidian_parity.py](../../backend/tests/test_graph_three_tier_and_obsidian_parity.py) | `export_graph(enriched=True)` 输出隐私隔离的 `note_nodes`、`note_links` 与 `unresolved_links`，以及 `subgraph_for_note` 返回 `in_notes` 与 `out_notes` |
| [test_arch_deepening_c1_and_bugfixes.py](../../backend/tests/test_arch_deepening_c1_and_bugfixes.py) | 全仓零生产 `set_mastery` 绕过守卫、跨路由草稿链接统一清洗 |
| [test_audit1_backend_security_and_isolation.py](../../backend/tests/test_audit1_backend_security_and_isolation.py) 与 [test_audit1_frontend_xss_css_and_native.py](../../backend/tests/test_audit1_frontend_xss_css_and_native.py) | 隐私隔离与符号链接防护、`DOMPurify` 配合 DOM `Text` 节点 `TreeWalker` 随机 nonce 槽位防 XSS |
| [test_audit_report_fixes.py](../../backend/tests/test_audit_report_fixes.py)、[test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py)、[test_new_features.py](../../backend/tests/test_new_features.py)、[test_final_batch.py](../../backend/tests/test_final_batch.py) 与 [test_rag.py](../../backend/tests/test_rag.py) | Windows 保留名、`confirm_note_write` 联动与保留 `deny`、置顶归档与永久删除无 `.trash`、`/api/notes/index` 与 `#标签` 互查、精读 `T2` 与 `T3`、批量智能整理、`visible_frontmatter` 与笔记并入 RAG |

---

### 8.2 真实测试代码的分步推演（读完即可照写测试）

下文按构造前置基线、触发目标动作与逐条断言的执行顺序，拆解两条最能代表本模块工程难点的真实回归测试，每步紧跟仓库原样源码。

#### 真实测试 1：两秒不弹出自写抑制、外部双事件去重与 GBK 字节守恒验证

对应测试：[backend/tests/test_vault_watch_dirty_draft_and_obsidian.py](../../backend/tests/test_vault_watch_dirty_draft_and_obsidian.py#L76-L120)。

**第 1 步：重置监听器并验证应用内写入连收两次 NTFS 事件均零误报**。用例先重置全局单例监听器并订阅队列 `q`，再调用正式入口 `store.write_note()` 写入一篇测试笔记。随后刻意**连续两次**调用 `w.process_fs_path(full)` 模拟 Windows NTFS 原子替换连发两条文件通知，断言两次都返回 `None` 且订阅队列 `q.empty()` 保持为空。如果实现者错把自写记录在第一次命中后就弹出，第 2 条断言会立刻暴露缺陷。

```python
def test_watcher_self_write_ttl_does_not_pop_on_first_event_and_dedups_external():
    from app.vault import store, watcher

    watcher.reset_watcher()
    w = watcher.get_watcher()
    q = w.subscribe()
    try:
        # 1) App-internal write records self_write with TTL (2.0s); two NTFS FS events MUST emit 0 alerts
        store.write_note("数学/热监听状态机.md", "# 初始\n\n应用内保存内容。\n")
        full = store.vault_root() / "数学/热监听状态机.md"

        assert w.process_fs_path(full) is None
        assert w.process_fs_path(full) is None  # 2nd NTFS atomic-replace event MUST ALSO be suppressed!
        assert q.empty()
```

**第 2 步：模拟外部编辑器 UTF-8 改盘，验证两条连续事件只派发一次**。直接通过 `full.write_bytes(ext_bytes)` 绕过应用写入通道模拟外部 Obsidian 改盘，再连续两次调用 `w.process_fs_path(full)`。此时第 1 次必须产出 `external_note_changed` 并携带正确路径与正文，第 2 次因 `(rel_path, disk_sha256)` 命中去重必须返回 `None`，队列内严格只有 `1` 条消息且哈希一致。

```python
        # 2) External editor writes new content -> 2 consecutive NTFS FS events emit EXACTLY 1 event
        ext_bytes = "# 初始\n\n外部 Obsidian 改写第一版。\n".encode("utf-8")
        full.write_bytes(ext_bytes)

        ev1 = w.process_fs_path(full)
        ev2 = w.process_fs_path(full)
        assert ev1 is not None
        assert ev1["type"] == "external_note_changed"
        assert ev1["path"] == "数学/热监听状态机.md"
        assert "外部 Obsidian 改写第一版" in ev1["content"]
        assert ev2 is None  # deduplicated by (rel_path, disk_sha256)
        assert q.qsize() == 1
        assert q.get_nowait()["sha256"] == ev1["sha256"]
```

**第 3 步：模拟外部编辑器以 GB18030 二次改盘，同时验收增量识别与原盘字节守恒**。把第二版中文内容按 `gb18030` 编码写回磁盘，再次连续触发两次路径处理：断言新哈希与上一版不同、解码内容无 `U+FFFD` 乱码替换符、二次通知依旧去重，并且最后 `assert full.read_bytes() == ext_bytes_2` 验证热监听与索引过程绝没有擅自把用户的 GBK 原文件转写成 UTF-8；`finally` 块负责退订并重置监听器确保测试间零污染。

```python
        # 3) External editor saves a second distinct revision -> emits 1 new event
        ext_bytes_2 = "# 初始\n\n外部 Obsidian 改写第二版。\n".encode("gb18030")
        full.write_bytes(ext_bytes_2)
        ev3 = w.process_fs_path(full)
        ev4 = w.process_fs_path(full)
        assert ev3 is not None
        assert ev3["sha256"] != ev1["sha256"]
        assert "外部 Obsidian 改写第二版" in ev3["content"]
        assert "\ufffd" not in ev3["content"]
        assert ev4 is None
        # Disk GBK bytes must remain untouched by watcher indexing
        assert full.read_bytes() == ext_bytes_2
        assert q.qsize() == 1
    finally:
        w.unsubscribe(q)
        watcher.reset_watcher()
```

---

#### 真实测试 2：`VaultStore` 全通道隔离墙与重加锁防缓存回漏验证

对应测试：[backend/tests/test_privacy_dual_locks.py](../../backend/tests/test_privacy_dual_locks.py#L97-L170) 与 [L287-L328](../../backend/tests/test_privacy_dual_locks.py#L287-L328)。

**第 1 步：构造五类样本笔记并同步全量索引，验证路径总闸与列表和 FTS5 拦截**。用例先显式确认双独立锁处于默认态（私密目录开启、纯断网关闭），随后一次性写入普通公开笔记、`_private` 私密日记、`.conflict-` 冲突副本、`_inbox` 暂存草稿与 `_memories` 学习档案，并嵌入五组互不重叠的唯一探针词（如 `PRIVATE_SECRET_OMEGA`）。全量扫描后，先逐条核对 `is_private_path()`、`is_conflict_path()` 与 `is_isolated_path()` 的判定边界，再核对常规 `list_notes()` 排除全部四类隔离文件但显式查 `list_notes("_memories")` 仍保持兼容，最后直查数据库 `notes_fts` 表并调用 `store.search()` 确认全部四组隔离探针词返回空列表。

```python
def test_vault_isolation_blocks_private_and_conflict_across_all_paths(client, monkeypatch):
    from app import config, db
    from app.harness import context as ctxeng, seed, sessions
    from app.providers import registry
    from app.rag import kb
    from app.vault import store

    # 确保默认双锁状态：private_vault_enabled=True, airgapped_offline=False
    r_pref = client.put(
        "/api/system/preferences",
        json={"privacy": {"private_vault_enabled": True, "airgapped_offline": False}},
    )
    assert r_pref.status_code == 200
    assert config.is_private_vault_enabled() is True
    assert config.is_airgapped_offline() is False

    # 写入普通笔记、私密目录笔记、冲突副本笔记、_inbox、_memories
    store.write_note(
        "数学/傅里叶投影.md",
        "# 傅里叶投影\n普通公开内容 ORDINARY_FOURIER_ALPHA 正交基展开。",
    )
    store.write_note(
        "_private/绝密日记.md",
        "# 绝密日记\n私密口令 PRIVATE_SECRET_OMEGA 银行卡密码。",
    )
    store.write_note(
        "数学/傅里叶投影.conflict-phone-20261213.md",
        "# 冲突副本\n冲突标记内容 CONFLICT_COPY_SIGMA 同步冲突。",
    )
    store.write_note(
        "_inbox/暂存草稿.md",
        "# 暂存草稿\n草稿内容 INBOX_DRAFT_TAU。",
    )
    store.write_note(
        "_memories/学习档案.md",
        "# 学习档案\n记忆内容 MEM_FILE_KAPPA。",
    )

    # 触发全量索引同步
    store.sync_index(full=True)

    # 1) 路径判定与 list_notes
    assert store.is_private_path("_private/绝密日记.md") is True
    assert store.is_private_path("数学/傅里叶投影.md") is False
    assert store.is_conflict_path("数学/傅里叶投影.conflict-phone-20261213.md") is True
    assert store.is_isolated_path("_private/绝密日记.md") is True
    assert store.is_isolated_path("数学/傅里叶投影.conflict-phone-20261213.md") is True
    assert store.is_isolated_path("_inbox/暂存草稿.md") is True
    assert store.is_isolated_path("_memories/学习档案.md") is True
    assert store.is_isolated_path("数学/傅里叶投影.md") is False

    listed_paths = {n["path"] for n in store.list_notes()}
    assert "数学/傅里叶投影.md" in listed_paths
    assert "_private/绝密日记.md" not in listed_paths
    assert "数学/傅里叶投影.conflict-phone-20261213.md" not in listed_paths
    assert "_inbox/暂存草稿.md" not in listed_paths
    assert "_memories/学习档案.md" not in listed_paths
    # V2 显式查询 _memories 目录仍需兼容
    mem_paths = {n["path"] for n in store.list_notes("_memories")}
    assert "_memories/学习档案.md" in mem_paths

    # 2) FTS5 表与索引搜索 store.search
    fts_paths = {r["path"] for r in db.q("SELECT path FROM notes_fts")}
    assert "数学/傅里叶投影.md" in fts_paths
    assert "_private/绝密日记.md" not in fts_paths
    assert "数学/傅里叶投影.conflict-phone-20261213.md" not in fts_paths
    assert "_inbox/暂存草稿.md" not in fts_paths
    assert "_memories/学习档案.md" not in fts_paths

    assert any(h["path"] == "数学/傅里叶投影.md" for h in store.search("ORDINARY_FOURIER_ALPHA"))
    assert store.search("PRIVATE_SECRET_OMEGA") == []
    assert store.search("CONFLICT_COPY_SIGMA") == []
    assert store.search("INBOX_DRAFT_TAU") == []
    assert store.search("MEM_FILE_KAPPA") == []
```

**第 2 步：验证关闭私密锁后仅放行 `_private` 且重加锁立刻清洗索引与上下文缓存**。用例中段验证完语义检索、知识库导入与对话上下文拦截后，在收尾阶段专门测试了一类隐蔽回漏漏洞：先把 `private_vault_enabled` 设为 `False`，确认 `_private` 可被搜到且 `.conflict-`、`_inbox` 与 `_memories` 依旧硬隔离，接着刻意开启 `use_cache=True` 构建一份包含私密正文的上下文缓存；随后立即重新把 `private_vault_enabled` 锁回 `True`，断言 `notes_fts` 与 `note_embeddings` 里的私密条目被立刻清除，且再次带 `use_cache=True` 装配上下文时绝不会从旧缓存中吐出 `PRIVATE_SECRET_OMEGA`。

```python
    # 6) 关闭 private_vault_enabled 后：_private 可见，但 .conflict- / _inbox / _memories 仍保持隔离；
    #    重新开启 private_vault_enabled 后立即清除索引与上下文缓存，防止回漏
    r_unlock = client.put("/api/system/preferences", json={"privacy": {"private_vault_enabled": False}})
    assert r_unlock.status_code == 200
    assert store.is_private_path("_private/绝密日记.md") is False
    store.sync_index(full=True)
    assert any(h["path"] == "_private/绝密日记.md" for h in store.search("PRIVATE_SECRET_OMEGA"))
    assert store.search("CONFLICT_COPY_SIGMA") == []
    assert store.search("INBOX_DRAFT_TAU") == []
    assert store.search("MEM_FILE_KAPPA") == []

    # 先构建一次带 _private 的缓存上下文，再重新加锁验证不会从缓存泄露
    ctx_unlocked = asyncio.run(
        ctxeng.build(
            sess_priv,
            "请读取 [[_private/绝密日记]] 里的 PRIVATE_SECRET_OMEGA",
            mode="chat",
            hs=hs,
            model_window=16000,
            use_cache=True,
        )
    )
    assert "PRIVATE_SECRET_OMEGA" in ctx_unlocked.dynamic

    r_relock = client.put("/api/system/preferences", json={"privacy": {"private_vault_enabled": True}})
    assert r_relock.status_code == 200
    store.sync_index(full=False)
    assert store.search("PRIVATE_SECRET_OMEGA") == []
    assert "_private/绝密日记.md" not in {r["path"] for r in db.q("SELECT path FROM notes_fts")}
    assert "_private/绝密日记.md" not in {r["path"] for r in db.q("SELECT path FROM note_embeddings")}

    ctx_relocked = asyncio.run(
        ctxeng.build(
            sess_priv,
            "请读取 [[_private/绝密日记]] 里的 PRIVATE_SECRET_OMEGA",
            mode="chat",
            hs=hs,
            model_window=16000,
            use_cache=True,
        )
    )
    assert "PRIVATE_SECRET_OMEGA" not in ctx_relocked.dynamic
```

#### 后续规划增量用例（对应第 11 节体验微调与 Phase 5 扩展）

1. **`test_notes_search_mode_toggle_and_unsaved_tree_badge`**：在笔记界面切换混合、全文与语义搜索模式并编辑未保存笔记，验证请求 `mode` 参数随 `this.searchMode` 精确变化，目录树行展示未保存角标并支持右键放弃草稿。
2. **`test_obsidian_compat_export_downgrades_private_fences`**：笔记包含 `logicdag`、`stepboard` 与 `plot` 围栏时调用兼容导出接口，验证输出标准 Markdown 且私有围栏降级为可读 Mermaid 或折叠 Callout，原文件保持不变。
3. **`test_markdown_highlight_section_embed_and_block_scroll`**：渲染含 `==高亮==`、`![[note#heading]]` 与 `[[note#^block]]` 的笔记，验证输出 `<mark>`、内联展开目标章节以及点击块引用精准滚动定位。

---

### 8.3 人工验收、故障注入与排查技巧

#### 桌面端与手机端核心手测步骤

在桌面视口（`1440×900` 或 `1280×800`）验收时，应依次核对以下八项场景：进入笔记板块确认三栏无横向溢出且默认进入分栏模式；新建多级目录 `嵌入式/STM32` 确认展开并自动聚焦行内建篇框；新建笔记 `NVIC中断优先级` 并键入二级标题、公式 `$2^4=16$`、折叠 Callout、`#嵌入式/中断` 与 `[[` 补全后按 `Ctrl+S`，验证实时预览、补全与保存按钮圆点消失；打开右侧大纲与索引三页签测试全库小标题搜索跳转闪烁与一键复制锚点双链；发起理解自测与梳理完成 2 题作答并追加至当前笔记，确认保留学习者对答记录；打开右下角脉络叠览窗验证节点悬停高亮与全屏跳转；右键依次测试重命名同步双链、无损归档恢复以及三键永久删除彻底移除；最后修改正文但不保存，先切往知识网再切回确认草稿完整恢复，接着在存在脏草稿时用外部编辑器修改同一磁盘文件，确认 `1` 秒内仅弹出 `1` 次 `#externalConflictModal` 左右对比窗且草稿零丢失。

在手机视口（`390×844` 或 `360×780`）验收时，重点确认四项体验：进入笔记默认落地纯屏阅读单栏模式，顶栏无挤压且底部留足不少于 `96px` 的功能球安全净空；打开左侧目录抽屉浏览多级目录、草稿箱与资料商城入口，点击笔记或遮罩平滑收起；打开更多菜单核验各项入口热区不小于 `44px`，且打开反向链接抽屉时目录抽屉互斥关闭；切至源码模式修改一句话并在断网状态下保存，确认无白屏报错且弹出离线入队提示。

#### 边界与故障注入对照表

| 场景类别 | 故障或边界注入方法 | 预期系统表现 |
|---|---|---|
| **空 Vault 启动** | 设置 `KW_VAULT` 指向空目录后启动并进入笔记板块 | `GET /api/notes/list` 返回 `[]`，呈现空态引导卡，控制台零报错 |
| **大规模笔记压测** | 临时脚本生成 500 篇各含 10 标题、5 双链与 3 标签的 `.md` 文件 | 全量重建 `< 2s`，`/api/notes/index` 满足 `all_headings <= 1200`，切篇 `< 300ms` |
| **断网与后端宕机** | 浏览器勾选 Offline 或停止测试后端后执行读写建删 | 读取降级至 `getLocalSyncedNotes()`，写建删落本地同步队列并弹诚实离线提示 |
| **精读模型超时异常** | 注入不可达模型地址或走离线模拟回退 | 出题退回 2 道兜底理解题，融合退回保留用户作答的结构化 Markdown，弹窗不卡死 |
| **并发写入竞态** | 并发发送 5 个 `PUT /api/notes/write` 写同一路径 | `_atomic_write()` 与 `db._lock` 串行保护，磁盘无半截文件、SQLite 无锁表报错 |
| **路径穿越与保留名** | 传入 `../a.md`、`CON`、`.obsidian/x.md` 与附件口 `test.md` | 全部返回 HTTP 400 或 404，磁盘零越界读写 |
| **恶意 Markdown XSS** | 写入带 `<script>` 的 Callout 与 `<img src=x onerror=alert(1)>` | `DOMPurify` 与 nonce 文本节点槽位彻底剥离脚本，零弹窗零异常 |
| **非 UTF-8 外部文件** | 外部写入 GB18030、无 BOM UTF-16-LE 与 UTF-8-SIG 文件并扫描 | `decode_markdown_bytes()` 无损解码中文，原磁盘字节 SHA-256 保持不变 |
| **多语切换与减少动效** | 切换英文或日文界面并开启 `prefers-reduced-motion: reduce` | 静态文案随语种切换，动效降级，正文带 `data-no-i18n="1"` 不被误译 |

#### 调试与排障技巧

排障时建议按接口、数据库与浏览器三层定位：首先访问 `/docs` 在 `notes`、`learn` 与 `chat` 分组直接核验 `/api/notes/index`、`/api/notes/backlinks`、`/api/notes/organize-plan` 与草稿箱接口；其次在本地 SQLite 数据库（`PRAGMA user_version = 4`）只读检查 `notes`、`note_links`（查询 `dst_path IS NULL` 定位断链）、`notes_fts`、`study_drafts` 与 `run_checkpoints` 表；最后在浏览器开发者工具中过滤 `/api/notes/`（含 `/api/notes/events` SSE 通道）与 `/api/graph/for-note`，在 Session Storage 核对 `kw_note_unsaved_v1` 键，或在控制台检查 `window.__kwApp?.notes` 下的 `currentNote._hasUnsavedDraft`、`vaultIndex` 与 `noteSubgraph`。后端日志重点关注 `kw.vault` 与 `kw.vault.watcher`；构造复现数据时务必设置 `KW_TESTING=1` 与独立临时目录，结束时先停 uvicorn 进程再删临时目录避免 Windows SQLite 句柄占用（见 `KW-173`）。

---

## 9. 参考项目与借鉴思路

下表汇总本方案在 Obsidian 语法、开放画布标准、本地优先索引、编辑器演进与文件热监听等方面参考的 8 项公开资料，全部链接均已核验可达。

| 名称 | 类型 | 公开链接 | 具体借鉴点 | 对应章节 |
|---|---|---|---|---|
| **Obsidian Help 与 OFM 规范** | 标杆产品与规范文档 | https://help.obsidian.md/ | Obsidian Flavored Markdown 权威语法（双链最短路径解析、`[[note#heading]]`、`^block-id`、可折叠 Callout、`==高亮==`、`%%注释%%` 与 Properties 属性约定） | 3.2、3.5、第 11 节 |
| **JSON Canvas Spec 1.0** | 开放标准与开源仓库 | https://jsoncanvas.org/ 与 https://github.com/obsidianmd/jsoncanvas | `.canvas` 四类节点（`text`、`file`、`link`、`group`）、边端点方向、前向兼容保留未知字段与制表符缩进规范 | 3.9 |
| **Quartz 4** | 开源项目（MIT） | https://github.com/jackyzha0/quartz | `ObsidianFlavoredMarkdown` 与 `CrawlLinks` 转换管线、大小写不敏感最近路径解析、单篇局部图谱交互与私有扩展静态降级导出思路 | 3.2、3.8、第 11 节 |
| **SilverBullet** | 开源项目（MIT） | https://github.com/silverbulletmd/silverbullet | 本地优先标准 Markdown 文件夹即真相源、按需可重建派生索引数据库、实时预览与双链自动补全架构 | 第 2 节、3.1、3.3 |
| **Foam** | 开源项目（MIT） | https://github.com/foambubble/foam | 无厂商锁定的纯文本双链管理、点击占位链接即时建篇、连接面板行级上下文与层级 `#标签` 组织方式 | 3.2、3.5 |
| **CodeMirror 6** | 开源编辑器与演示站 | https://codemirror.net/ | 语法树感知补全、光标跟随浮层与多步撤销历史，作为阶段 5 渐进替代 `<textarea>` 的标准演进路线 | 3.3、第 11 节 |
| **watchfiles** | 开源项目（MIT） | https://github.com/samuelcolvin/watchfiles | 基于 Rust `notify` 的跨平台原生目录事件监听（Windows `ReadDirectoryChangesW`）、防抖批处理与 `asyncio` 原生 `awatch()` 接口 | 2.4、3.1、第 11 节 |
| **SQLite FTS5 Extension** | 官方技术规范文档 | https://www.sqlite.org/fts5.html | `tokenize='trigram'` 支持 CJK 无分词子串检索、`bm25()` 列权重配置（标题 `5.0`、正文 `1.0`）与负分排序语义 | 3.5 |

---

## 10. 历史问题与踩坑复盘

本模块直接与关联的历史问题均已全量登记于 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md)，核心踩坑与长效防护措施汇总如下：

| 问题编号 | 问题概要 | 实码核验状态 | 沉淀教训与防回归手段 |
|---|---|---|---|
| `KW-020` | 早期缺少先问理解再纠偏生成闭环、缺多级目录收纳与原始 LaTeX 复制；总结弹窗左栏留白、脉络只读，单条回答绕过草稿箱直存正式库 | 已修复 | 坚持先草稿箱复审再落盘；`understand/*` 双步弹窗保留学习者原始表述并打通草稿箱索引，由 `test_note_understand_questions_and_synthesis` 与 `test_notes_folder_creation_move_and_batch_organize` 守护 |
| `KW-021` | 笔记阅读预览与 `.md` 附件弹窗泄露 `session_id` 与 `session_title` 等内部 YAML frontmatter 键；手机端精读表格错位 | 已修复 | 在 `store.read_note()` 维护 `_internal_fm` 过滤列表并在预览管线统一使用 `body`，由 `test_v5_and_v6_consolidation_and_visible_frontmatter` 守护 |
| `KW-022` | 笔记侧栏回收站与归档双重冗余、重命名字段失配、缺 Obsidian 小标题锚点与标签互查 | 已修复 | 移除多余 `.trash` 写路径，统一为置顶、无损归档与三键永久删除；补齐 `/api/notes/index`、`/api/notes/by-tag` 与 `backlinks.anchor`，由 `test_obsidian_heading_index_tag_cross_query_and_section_links` 守护 |
| `KW-023` | 早期缺图片附件接口、未建双链硬编码落入单一学科目录、英文删除文案误写回收站、目录排序硬编码 `'zh-CN'` | 已修复 | `GET /api/vault/asset`（含隔离墙）、英文永久删除文案、`resolveWikilinkCreationTarget()` 同目录默认落点与 `sortNotesEntriesByLang()` 跟随 `getUiLang()` 均已落地验收（工单 11） |
| `KW-024` | 外部编辑索引滞后、非 UTF-8 编码风险、Windows 保留名漏拦与 Obsidian 扩展语法残缺 | 大部分已修复 | Windows 保留名防护、`decode_markdown_bytes()` 无损多编码、`VaultWatcher`（`2.0` 秒自写回声抑制与 `#externalConflictModal`）及折叠 Callout 均已落地（工单 11）；仅高亮、章节内联嵌入、块锚滚动与兼容导出留作 Phase 5 `P2-2` |
| `KW-025` | Mermaid 曾仅显源码且容错误删箭头、截断行内公式裸露、同行多货币 `$100-$200` 与化学式 `\ce{}` 误判 | 已修复 | Mermaid `strict` 渲染、令牌感知 `$` 扫描器严格豁免 `$100-$200` 与 `$HOME`、`$JAVA_HOME`、`expandChemistryMacros()` 内置 IUPAC `\ce{...}` 与裸 `\begin{aligned}` 均已通过真 KaTeX 测试验收（工单 11） |
| `KW-017` | 总结入库口径反复且口语会话标题污染图谱概念 | 已修复 | `session_end.py` `_BAD_CONCEPT_RE` 清洗标题与概念名，合并总结动作并统一经 `study_drafts` 草稿箱 |
| `KW-019` | 笔记编辑区未保存修改在切换视图或遇外部改盘时静默丢失 | 已修复 | `notes_view.js` 落地 `sessionStorage['kw_note_unsaved_v1']` 切页保稿配合 `VaultWatcher` 触发 `#externalConflictModal` 三选一对比保护（工单 11）；目录树行内角标归入 `P2-1` |
| `KW-164` | Obsidian Callout 绕过 `DOMPurify`、Mermaid `loose` 模式与弹窗标题未转义引发 XSS 风险 | 已修复 | `DOMPurify.sanitize()` 配合 DOM `Text` 节点 `TreeWalker` 随机 nonce 槽位展开（`_expandSlotsInDomFragment`）、Mermaid `strict` 及 `scripts/preflight.py` Layer `3F-2` 门禁守护 |
| `KW-167` | `_private` 多通道泄密与 `confirm_note_write` 误读配置分组失效 | 已修复 | `VaultStore.is_isolated_path()` 收归单一隔离入口，全面封堵四个 AI 笔记写工具、`resolve_vault_asset()`、`VaultWatcher` 与同步双端，配合双独立隐私主锁（工单 05） |
| `KW-144` | `frontend/` 与 `mobile/www/` 双端网页资产漂移 | 已修复并受门禁守护 | `node mobile/scripts/sync_web.mjs` 与 `scripts/preflight.py` Layer `3B` 强制校验 179 个网页文件 SHA-256 100% 一致（工单 01 与 26） |

---

## 11. 计划与实码差异及后续待办

### 11.1 已收口校准记录（2026-12-14）

前期盘点的全部 P0 与核心 P1 差异均已完成代码落地、回归测试覆盖与四层 `preflight` 门禁验收：

| 原编号 | 收口内容与实码落点 | 对应工单与重构 | 验收证据 |
|---|---|---|---|
| `P0-1` | `session_end.accept_draft()` 改走 `record_concept_event(..., "note_written")` 严守被动封顶 `0.72`；`POST /api/notes/review` 显式手标改走 `user_manual_mastery` 即时生效并保留错题回调；全仓零生产 `set_mastery` 绕过 | 工单 `09` 与 C1 | `test_dual_track_mastery_and_graph.py`、`test_arch_deepening_c1_and_bugfixes.py` |
| `P0-2` 与 `P0-4` | [store.py:1319-1382](../../backend/app/vault/store.py#L1319-L1382) 建立 `is_isolated_path()` 单一隔离墙，封堵四个 AI 笔记写工具与 `resolve_vault_asset()`；`config.py` 与 `studio_view.js` 落地双独立隐私主锁；`preferences.py` 统一联动 `confirm_note_write` | 工单 `05`、`07` 与 C2 | `test_privacy_dual_locks.py`、`test_clean_rag_and_v6_memory.py`、`test_audit1_backend_security_and_isolation.py` |
| `P0-3` | 经 [sync_web.mjs](../../mobile/scripts/sync_web.mjs) 与 `scripts/preflight.py` Layer `3B` 彻底消除 `chat_summary_kb_panel.js` 等全部双端资产漂移 | 工单 `01` 与 `26` | 179 个网页文件 SHA-256 100% 一致，48 个 ESM 模块语法校验全过 |
| `P1-1` | `backend/requirements.txt` 锁定 `watchfiles>=1.0.0`；新增 [watcher.py](../../backend/app/vault/watcher.py)（`2.0` 秒自写回声抑制、`(rel_path, disk_sha256)` 去重与隔离墙）与 `GET /api/notes/events` SSE；前端落地 `#externalConflictModal` 三选一对比保护与切页保稿 | 工单 `11` | `test_vault_watch_dirty_draft_and_obsidian.py`、双视口真实 NTFS `os.replace` 验收（约 `200ms` 响应，应用内保存零误报） |
| `P1-4`（多语与公式部分） | [notes_view.js:11,58](../../frontend/js/notes_view.js#L11) 落地 `resolveWikilinkCreationTarget()` 与 `sortNotesEntriesByLang()`；[markdown.js:615+](../../frontend/js/markdown.js#L615) 补齐 `$100-$200` 与 `$HOME` 豁免、`\ce{...}` 化学式与裸 `\begin{aligned}`；`decode_markdown_bytes()` 覆盖 GBK、UTF-16 与 UTF-32 无损读取 | 工单 `11` | `test_vault_watch_dirty_draft_and_obsidian.py`（含 Node ESM 真 KaTeX 断言与磁盘字节 SHA-256 守恒） |
| `P1-5` | [seed.py:24](../../backend/app/harness/seed.py#L24) 锁定 `default_note_style = "deep_logic"`；新建 [drafts.py](../../backend/app/learn/drafts.py) 统一 `study_drafts` 草稿箱闸门，全量拦截四类 AI 入口（批准前正式库增量 `0`），支持单篇原地 `restyle` 与 `learn_view.js` 统一审阅台 | 工单 `08` | `test_drafts_staging_gate.py`、`eval_suite` 33 项全过 |
| 三级图谱联动 | `export_graph(enriched=True)` 输出隐私隔离的 `note_nodes`、`note_links` 与 `unresolved_links`，`subgraph_for_note()` 补齐 `in_notes` 与 `out_notes`，打通 Obsidian 专业图谱工作台 | 工单 `27` | `test_graph_three_tier_and_obsidian_parity.py` |

### 11.2 跨文档口径对齐记录

本文第 6 节可调参数已与 [19_全站可调参数总字典与场景调优手册.md](./19_全站可调参数总字典与场景调优手册.md) 同步；第 10 节历史问题状态已与 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md) 对齐；双轨掌握度口径、全 AI 草稿箱闸门与 `VaultStore` 物理隔离红线均与 [ADR 0002](../adr/0002-dual-track-mastery-and-explicit-manual-override.md) 及顶层架构文档保持完全一致。

### 11.3 剩余待办清单（仅保留真实未落地体验微调与 Phase 5 远期扩展）

| 优先级 | 编号 | 待办事项 | 对应位置 | 可测量验收标准 |
|---|---|---|---|---|
| **P2** | `P2-1` | 轻量设置与工作台界面补齐：在设置隐私与数据区补充自定义 `vault_path`（配一键重建索引）、自定义 `private_folders` 与全局 `confirm_note_write` 表单控件；在 `notes_view.js` 打开 `_private/` 笔记时显示私密提示条；在搜索框旁暴露混合、全文与语义三模式切换接入 `this.searchMode`（替换第 2095 行固定传 `mode=hybrid`）；目录树行展示未保存圆点角标与放弃草稿操作 | [studio_view.js:1990-2023](../../frontend/js/studio_view.js#L1990-L2023)、[notes_view.js:2095](../../frontend/js/notes_view.js#L2095) | 设置项修改刷新保持生效；打开 `_private/test.md` 展示私密提示条；切换三搜索模式请求 `mode` 参数同步变化；未保存笔记目录行显角标且可放弃恢复 |
| **P2** | `P2-2` | Phase 5 Obsidian 扩展渲染与兼容降级导出：前端 `markdown.js` 补齐 `==高亮==`（`<mark>`）、章节内联展开 `![[note#heading]]` 与块引用跳转滚动 `[[note#^id]]`；新增标准 Obsidian 兼容导出接口将 `logicdag`、`stepboard` 与 `plot` 降级为标准 Mermaid 或折叠 Callout | [markdown.js:1243-1265](../../frontend/js/markdown.js#L1243-L1265)、[notes_view.js:508](../../frontend/js/notes_view.js#L508)、[api/notes.py](../../backend/app/api/notes.py) | `test_obsidian_compat_export_downgrades_private_fences` 与 `test_markdown_highlight_section_embed_and_block_scroll` 通过；导出文件在原生 Obsidian 中零报错完整可读 |
| **P2** | `P2-3` | Phase 5 编辑器渐进升级至 CodeMirror 6：以无构建 ESM Bundle 替换 `#noteSourceArea` `<textarea>`，提供 Markdown 与 LaTeX 语法高亮、光标跟随补全与多步撤销栈 | [notes_view.js](../../frontend/js/notes_view.js)、[notes_panels.js](../../frontend/js/notes_panels.js) | 在 `1440×900` 与 `390×844` 视口下中文输入法流畅无重影，前端包增量小于 `250KB`（GZip） |
| **P2** | `P2-4` | Phase 5 开放 JSON Canvas 1.0 前端可视化画布：复用知识网双线程画布引擎与已有 `GET` 和 `PUT /api/notes/canvas`，支持直接拖拽编辑 `.canvas` 四类节点与连边 | [store.py:1619-1696](../../backend/app/vault/store.py#L1619-L1696) | 前端创建的 `.canvas` 保存后经原生 Obsidian 打开，节点坐标、分组与连边 100% 还原 |
