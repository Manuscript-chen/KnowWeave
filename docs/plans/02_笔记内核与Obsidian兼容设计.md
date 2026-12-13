# 专项子方案 02：笔记内核与 Obsidian 兼容资产库设计

| 文档属性 | 内容说明 |
|---|---|
| **隶属总框架** | [知络总架构与板块规划书](../总架构与板块规划书.md) |
| **分工定位** | 负责「板块 3：笔记（`notes`）」的本地 File-SSOT 磁盘存储核、Obsidian 双向兼容解析、增量双链与标题/标签互查索引、8 套深度笔记风格（目标默认 `deep_logic`）与全 AI 产物草稿箱统一门槛、`watchfiles` 外部改盘热重载草稿保护、先问理解再纠偏融合、笔记与知识网双轨联动，以及收归 `VaultStore` 单一入口的 `_private`/`_inbox`/`_memories/`/`.conflict-*.md` 物理隔离 |
| **当前状态** | `[部分落地]`（核心存储、解析、双链/标题/标签互查、多级文件夹、无损归档与永久删除、8 风格草稿箱、精读融合、脉络叠览与后端七通道 `_private` 隔离均已落地并经自动化测试验证；`default_note_style` 升格 `deep_logic`、全 AI 笔记统一草稿箱审核、`watchfiles` 外部监听与 `sessionStorage` 脏草稿对比保护、`VaultStore` 统一隔离入口、写工具/附件补漏与双轨掌握度对齐见第 11 节待办） |
| **核心代码范围** | [store.py](../../backend/app/vault/store.py)、[parser.py](../../backend/app/vault/parser.py)、[notes.py](../../backend/app/api/notes.py)、[main.py](../../backend/app/main.py)、[session_end.py](../../backend/app/harness/session_end.py)、[seed.py](../../backend/app/harness/seed.py)、[tools.py](../../backend/app/harness/tools.py)、[checkpoints.py](../../backend/app/harness/checkpoints.py)、[auto_link.py](../../backend/app/graph/auto_link.py)、[notes_view.js](../../frontend/js/notes_view.js)、[notes_panels.js](../../frontend/js/notes_panels.js)、[note_understand.js](../../frontend/js/note_understand.js)、[chat_summary_kb_panel.js](../../frontend/js/chat_summary_kb_panel.js)、[markdown.js](../../frontend/js/markdown.js) |
| **最后核验日期** | 2026-12-13（基于 2026-12-12 后端回归 `210 passed` 基线与 v6.0 架构及 ADR 0002/0004/0007 口径校准；完成行号级实码核验） |
| **关联子方案** | [00_计划书编写规范与统一模板.md](./00_计划书编写规范与统一模板.md)、[01_今日与对话双向联动设计.md](./01_今日与对话双向联动设计.md)、[03_知识网图谱与双证据真相源设计.md](./03_知识网图谱与双证据真相源设计.md)、[04_练习测评、错题闭环与代码沙箱设计.md](./04_练习测评、错题闭环与代码沙箱设计.md)、[05_资料商城与开放内容包生态设计.md](./05_资料商城与开放内容包生态设计.md)、[06_记忆系统与上下文工程设计.md](./06_记忆系统与上下文工程设计.md)、[07_知识库选择、零Token路由与可信RAG设计.md](./07_知识库选择、零Token路由与可信RAG设计.md)、[10_Agent_Harness工程内核与项目实战设计.md](./10_Agent_Harness工程内核与项目实战设计.md)、[11_AI_Agent预设、分学科习惯与文字表达规范.md](./11_AI_Agent预设、分学科习惯与文字表达规范.md)、[18_跨设备加密同步与备份还原设计.md](./18_跨设备加密同步与备份还原设计.md)、[19_全站可调参数总字典与场景调优手册.md](./19_全站可调参数总字典与场景调优手册.md)、[20_安全隐私纵深、测试评测与工程质量门禁设计.md](./20_安全隐私纵深、测试评测与工程质量门禁设计.md)、[21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md) |

---

## 1. 目标与验收效果

**一句话目标**：构建以本地标准 Markdown 文件夹为唯一真相源、与 Obsidian 生态双向互通、支撑「对话理解 → 纠偏梳理 → 草稿复审 → 结构化落盘 → 图谱与复习反哺」闭环的个人学习资产库内核。

可测量的最终验收效果：

1. **零数据锁定与可无损重建**：全部用户笔记以标准 UTF-8 Markdown（`.md`）与 JSON Canvas 1.0（`.canvas`）保存在 `vault_path` 磁盘目录；删除 SQLite 数据库中的 `notes`、`note_links`、`notes_fts`、`note_embeddings` 表数据并执行 `POST /api/notes/reindex` 后，全部正文、frontmatter、双链、标题大纲与标签索引 100% 恢复，500 篇中等篇幅笔记全量重建耗时 `<= 2000ms`（以 `pytest` 压测脚本计时）。
2. **Obsidian 互操作、热重载与脏草稿保护**：支持 YAML frontmatter、ATX 标题、层级 `#标签`、`[[目标#标题|别名]]`、`[[目标#^块id]]`、`![[附件]]` 及折叠 Callout；重命名或跨多级文件夹移动任意笔记后，全库正文引用（排除代码块与别名命中）同步重写，断链数为 `0`；外部编辑通过多编码探测与 `watchfiles` 监听（目标 `<= 2s`）同步索引，碰撞前端 `sessionStorage` 未保存草稿时无条件保留草稿并弹窗提供「左右对比 / 保留本地 / 载入磁盘」自主仲裁。
3. **全 AI 产物草稿箱审核与 `deep_logic` 默认风格**：目标默认 `default_note_style` 锁定为 `deep_logic`（含会话总结草稿，单篇仍可按需切换为大纲等其他 7 套风格）；全部 AI 生成的笔记（对话总结草稿、单条摘录、精读融合整理、网课伴学笔记及 Agent 起草内容）均先入 `drafts` 草稿箱经用户亲自确认后落盘入库；笔记精读走「先作答 2–3 道理解题 → 逐题指出准确处与修正原因 → 保留学习者表述生成深度笔记」闭环；笔记默认采用无损归档保护，永久删除经过三键确认弹窗，AI 写工具受 `confirm_note_write` 与单轮 `run_checkpoints` 一键撤销双重保护。
4. **`VaultStore` 统一隔离门禁**：将 `_private`（`privacy.private_folders`）、`_inbox`、`_memories/`（V6 混合记忆物理隔离）与 `.conflict-*.md` 同步冲突副本门禁统一收归 `VaultStore` 单一入口，在知识库导入、笔记精读、Agent 读写工具、图谱同步、跨端同步、全文/语义搜索与互查索引、今日复习队列及附件接口实现 100% 物理拦截。
5. **双端一致体验与高可读性**：桌面端（`>= 861px`）提供左侧目录树 + 中央分栏实时 KaTeX 渲染 + 右侧大纲/双链/同标签三栏 + 右下角脉络叠览窗；手机端（`<= 860px`）默认阅读模式、抽屉目录与离线本地暂存，全站阅读视图零裸露内部 frontmatter 键与零脚本执行（DOMPurify + Mermaid `strict`）。

---

## 2. 子架构与数据流

笔记内核采用「磁盘 File-SSOT 存储层 → 纯函数解析与增量索引层 → 多通道隐私与快照守卫层 → 工作台交互与 AI 精炼应用层」四层架构，SQLite 仅保存可随时重建的派生索引。

```mermaid
flowchart LR
    subgraph Disk["磁盘 Vault 唯一真相源 (backend/data/vault 或自定义 Obsidian 库)"]
        MD["标准 Markdown 文件 (.md) 与附件资源"]
        CV["开放 JSON Canvas 文件 (.canvas)"]
        PR["隔离区 (_private / _inbox / _memories/ / .conflict-*.md)"]
    end

    subgraph Kernel["解析与派生索引核 (vault/parser.py + VaultStore 单一入口)"]
        SAFE["路径规范化 + Windows 保留名防护 + 多编码解码"]
        ATOM["同目录临时文件原子写入 (.kw-*.tmp -> os.replace)"]
        PARSE["YAML Frontmatter / 标题 / #标签 / 双链 / 块 ID 纯函数解析"]
        SQL["SQLite 派生索引 (notes / note_links / notes_fts / note_embeddings)"]
        GATE["VaultStore 统一隔离闸门 (is_private / _inbox / _memories / .conflict-)"]
        WATCH["watchfiles 热重载与脏草稿仲裁 (无条件保本地草稿)"]
    end

    subgraph AI["AI 精炼与统一草稿箱门禁 (api/notes.py + session_end.py + harness)"]
        DRAFT["全 AI 笔记草稿箱 (T3 -> drafts 表 · 目标默认 deep_logic)"]
        UND["精读检验 T2 (understand/questions) -> 融合改写 T3 (synthesize)"]
        CKPT["AI 写工具审批 (confirm_note_write) 与快照回滚 (run_checkpoints)"]
    end

    subgraph UI["笔记工作台 (notes_view.js + notes_panels.js + note_understand.js)"]
        WORK["三模编辑器 (分栏/阅读/源码) + [[双链]]/#标签 补全 + sessionStorage 防丢"]
        IDX["左侧多级目录与标签云 + 右侧大纲/双链/同标签三栏 + 混合检索"]
        OVL["右下角知识脉络叠览窗 (Canvas 2D) 与 4 态复习排期"]
    end

    MD <--> SAFE --> ATOM --> PARSE --> SQL
    MD -.->|"外部改盘"| WATCH -->|"比对 sessionStorage 草稿"| WORK
    CV <--> SAFE
    PR -.->|"单一入口物理隔离拦截"| GATE
    SQL --> IDX & WORK
    WORK -->|"PUT /api/notes/write"| ATOM
    DRAFT -->|"用户亲自确认入库"| ATOM
    WORK --> UND -->|"入草稿箱/确认写盘"| DRAFT
    CKPT -->|"记录变更前快照"| ATOM
    ATOM -->|"sync_note_to_graph + note_written"| G["知识网 SSOT (双证据 + 手标双轨)"]
    G -->|"GET /api/graph/for-note"| OVL
    GATE -->|"过滤后提供原文证据"| RAG["知识库 RAG 与跨端同步"]
```

架构说明：

1. **单一真相源与热重载保护**：磁盘 `.md` 与 `.canvas` 是唯一权威数据源，SQLite 中 `notes`、`note_links`、`notes_fts`、`note_embeddings` 四表均由 `_index_file()` 与 `scan()` 派生，启动时经 `on_startup()` 增量校验（先比 `mtime` + `size`，变动再比 `SHA-1`）；`watchfiles` 监听外部改盘时若遇前端 `sessionStorage` 未保存草稿，无条件保住草稿并弹窗仲裁。
2. **原子与安全落盘**：所有写盘先经 `_norm_rel()` 校验相对 POSIX 路径、防 `..` 与符号链接逃逸、拦截隐藏段与 Windows 保留设备名，再经 `_atomic_write()` 写同目录 `.kw-*.tmp` 临时文件并调用 `os.replace()` 替换目标。
3. **统一草稿箱审核与双轨写回**：用户手动保存走 `api/notes.py`；AI 生成的全部笔记（含默认 `deep_logic` 会话总结草稿、单条摘录、精读融合与网课/Agent 起草）统一先落 `drafts` 表待用户确认入库；Agent 工具改写笔记走 `tools.py` 经 `confirm_note_write` 审批并写 `run_checkpoints` 快照。
4. **`VaultStore` 统一隔离与图谱联动**：将 `_private`、`_inbox`、`_memories/`（V6 记忆独立隔离）与 `.conflict-*.md` 同步冲突副本门禁收归 `VaultStore` 单一入口；公开笔记落盘后自动触发 `sync_note_to_graph()` 与 `note_written` 事件反哺知识网（遵循自动双证据封顶 `0.72` 与显式手标 `user_manual_mastery` 双轨）。

---

## 3. 功能规格与情节流程

### 3.1 Obsidian 兼容磁盘存储与增量索引 `[部分落地]`

目的：保证磁盘 Markdown 文件随时脱离应用独立可读，同时提供低延迟的派生索引与外部编辑同步能力。

- 触发：后端启动 `main.py:startup()` 自动调用 `vault.store.on_startup()`；用户手动调用 `POST /api/notes/reindex`；任意笔记读写/移动/删除操作后自动增量触发；（规划阶段 3）桌面端后台 `watchfiles.awatch` 监听 `vault_root()` 磁盘变动。
- 流程：
  1. 路径解析：`config.vault_dir()`（`backend/app/config.py:32-41`）按 `KW_VAULT` 环境变量优先、其次 `settings.vault_path`、默认 `backend/data/vault` 定位根目录。
  2. 安全校验：`_norm_rel()`（`vault/store.py:63-106`）将反斜杠转正斜杠，拦截空字节、盘符、绝对路径、`..`、以 `.` 开头的隐藏段、非法字符、末尾空格或点、以及 22 个 Windows 保留名（`CON`/`PRN`/`AUX`/`NUL`/`COM1`–`COM9`/`LPT1`–`LPT9`），并调用 `Path.resolve().is_relative_to(root)` 阻断符号链接逃逸；大小写不敏感系统（Windows/macOS）经 `_canonical()` 对齐索引既有大小写。
  3. 多编码解码：`_decode()`（`vault/store.py:123-139`）按 `UTF-16 BOM` → `UTF-8`（自动剥除 `\ufeff` BOM）→ `gb18030` → `cp1252` → `utf-8(errors="replace")` 顺序无损解码外部文件。
  4. 原子写入与索引：`_atomic_write()`（`vault/store.py:146-159`）以 UTF-8 写入同目录 `.kw-*.tmp` 并 `os.replace()`；`_index_file()`（`vault/store.py:293-322`）在 `db.tx()` 事务内更新 `notes`、`note_links`、`notes_fts` 三表并计算 `SHA-1` 内容哈希；新增文件或 `aliases` 变更时调用 `_relink(None)` 全量重算 `dst_path`，其余场景仅重算当前文件 `_relink([rel])`。
  5. 启动与手动重扫：`scan(full=False)`（`vault/store.py:333-366`）遍历全部非隐藏 `.md` 文件，增量模式先比对 `mtime` 与 `size`，变动时比对 `SHA-1`（内容一致仅刷新元数据），清理已删除孤儿记录并返回 `{added, updated, removed}`。
  6. **外部改盘热重载与脏草稿仲裁 `[规划中]`（Phase 3）**：桌面端 `main.py` `lifespan` 启动 `watchfiles.awatch(vault_root())` 协程（过滤 `.kw-*.tmp` 与 `.obsidian/` 等隐藏目录，防抖 `400ms`），触发增量索引刷新与 SSE 推送；当前端检测到该路径在 `sessionStorage['kw_note_unsaved_v1']` 存在未保存草稿时，**无条件保住未保存草稿**，立即弹出三选一仲裁对比弹窗（「左右对比差异 / 保留本地草稿 / 载入磁盘最新版」），全面消除热重载静默覆盖未保存内容风险（约束口径见第 7 节 L-16）。
- 用户可见效果：应用启动后笔记目录树立即可用；当外部 Obsidian 修改文件后，调用 `POST /api/notes/reindex`（或 Phase 3 接入 `watchfiles` 后自动在 `<= 2s` 内）界面目录与正文刷新为最新内容（若当前正编辑同一篇且有未保存改动，画面弹出保护提示与对比框，原编辑内容分毫不动）；磁盘断电不会产生半截损坏文件。
- 数据写回：磁盘 `vault/<rel>.md`；SQLite `notes`、`note_links`、`notes_fts`、`note_embeddings` 表。
- 验收标准：
  - 写入 `../escape.md`、`CON.md`、`数学/NUL.md`、`.obsidian/a.md` 均返回 HTTP 400。
  - 删除 `notes`、`notes_fts`、`note_links` 全部行后调用 `POST /api/notes/reindex {"full": true}`，返回 `added` 等于磁盘 `.md` 文件总数，全部正文与反链完整恢复。
  - 以 GBK（`gb18030`）与 UTF-8-SIG 编码保存的外部笔记可正常读取且中文无乱码；外部改盘遇 `sessionStorage` 未保存草稿时 100% 触发保留与对比弹窗。

### 3.2 Obsidian 语法解析、双链导航与安全附件 `[部分落地]`

目的：在零第三方重量级依赖的前提下，让知络与 Obsidian Vault 保持语法、链接解析、标题/块引用与附件展示的高度一致。

- 触发：读写与索引笔记时自动执行 `parser.parse_markdown()`；前端渲染正文时调用 `markdown.js:renderMarkdown()`；用户在预览区点击 `[[双链]]`、`[[笔记#小标题]]`、`#标签` 或加载 `![[图片]]` 时触发交互。
- 流程：
  1. 纯函数解析：`vault/parser.py:561-629` 的 `parse_markdown(text, path)` 先经 `split_frontmatter()` 与自研 YAML 子集解析器 `parse_yaml()` 提取 frontmatter（支持标量、引号、块列表、流式 `[a,b]`/`{k:v}`、嵌套字典与 `|`/`>` 块标量）；经 `content_lines()` 跳过 frontmatter、围栏代码块（`` ``` `` / `~~~`）、行内代码与 `%%注释%%`，精确提取 `headings`（含 1 起始行号）、`links`（区分 `link`/`embed`，拆分 `target`/`anchor`/`alias`，支持表格内 `\|` 转义与 `^block-id`/`#^block-id`）、`tags`（合并 frontmatter `tags`/`tag` 与正文 `#标签`/`#父/子`，排除纯数字与 URL）、`aliases`、`blocks`（行尾或独占行 `^block-id`）；标题回退链为 `frontmatter.title > 文件名(去.md) > 首个 H1 > "未命名"`。
  2. 三级链接解析：`vault/store.py:189-255` 的 `_Resolver.resolve()` 按「完整路径 → 当前目录相对路径 → 路径后缀 → 文件名去扩展名（大小写不敏感）→ `aliases`」顺序解析，多候选命中时 `_shortest()` 取路径层级最少、长度最短者。
  3. 内部元数据剥离：`store.read_note()`（`vault/store.py:398-402`）过滤 `session_id`、`session_title`、`origin`、`source`、`last_reviewed`、`next_review` 生成 `visible_frontmatter`，前端渲染始终使用正文 `body` 避免系统头信息外露。
  4. 富文本渲染与安全净化：`frontend/js/markdown.js:685-795` 依次保护代码块、行内代码、表达洁净清洗、`$$...$$`/`\[...\]`/`$...$`/`\(...\)` KaTeX 渲染（含末尾截断公式 `$u` 自愈）、15 类 Obsidian Callout（支持 `+`/`-` 折叠并通过 `DOMPurify.sanitize` 净化）、`![[file.png]]` 映射到 `/api/vault/asset?path=...`、`[[目标#锚点|别名]]`、`#标签` 可点击按钮（排除十六进制色码），Mermaid 采用 `securityLevel: 'strict'`，所有标题注入 `data-heading-text` 属性供锚点定位。
  5. 安全附件读取：`main.py:154-161` 暴露 `GET /api/vault/asset?path=...`，调用 `store.resolve_vault_asset()`（`vault/store.py:1311-1338`）校验 15 种安全后缀（`.png/.jpg/.jpeg/.gif/.webp/.svg/.bmp/.ico/.pdf/.mp3/.wav/.m4a/.ogg/.mp4/.webm`），支持相对路径或 Obsidian 短名全库查找并阻断 `..` 与 `.trash`。
  6. 点击双链与自动新建：`notes_view.js:120-153` `openByTitle(target, anchor)` 命中现有笔记则打开并调用 `scrollToHeading(anchor)` 滚动高亮；目标未创建时自动在当前笔记所在目录（根目录回退 `app.defaultNoteFolder()`）新建笔记并生成 `# 标题` 与可选 `## 锚点`。
- 用户可见效果：阅读区完整渲染数学公式、折叠 Callout、Mermaid 图表、内嵌图片、可点击 `#标签` 与双链；点击 `[[Dijkstra算法#松弛条件]]` 后跳转目标笔记并将「松弛条件」标题平滑滚动到视口居中并短暂高亮闪烁（`.kw-heading-flash`）；图片缺失时降级显示「附图：<文件名>」文字占位。
- 数据写回：读取与跳转无写入；点击未创建双链时调用 `POST /api/notes/create` 写入新 `.md` 文件并更新索引与图谱。
- 验收标准：
  - `test_parse_markdown_features`、`test_v5_and_v6_consolidation_and_visible_frontmatter`、`test_notes_permanent_delete_and_pin_and_vault_asset` 全部通过。
  - Callout 内嵌入 `<img src=x onerror=alert(1)>` 经 `DOMPurify` 剥离，零脚本执行；`GET /api/vault/asset?path=../../etc/passwd` 返回 HTTP 404。
  - 待补齐项（见第 11 节）：前端 `==高亮==`、章节嵌入 `![[note#heading]]`、块引用跳转 `[[note#^id]]`、同行多货币 `$100-$200` 与 `\ce{}` 化学式及标准 Obsidian 兼容降级导出。

### 3.3 分栏编辑、自动补全、草稿防丢（含热重载保护）与逻辑链嵌入 `[部分落地]`

目的：为电脑端深度写作与手机端轻量编辑提供无卡顿的实时预览、Obsidian 快捷补全、防意外丢失暂存（含外部改盘热重载撞脏草稿保护）与结构化逻辑链可视化。

- 触发：在笔记视图打开任意笔记；点击顶栏 `分栏 / 阅读 / 源码` 切换器（`#vaultModeSeg`）；在编辑框输入 `[[`、`[[笔记#` 或 `#`；按 `Ctrl+S`（macOS `Cmd+S`）或点击「保存」；点击顶栏「AI 助学 → 嵌入交互逻辑链」或更多菜单「复制纯正文 / 复制 Markdown 源码」；外部编辑器修改当前正在编辑的笔记触发热重载。
- 流程：
  1. 模式适配：`notes_view.js:30` 默认视口 `> 860px` 为 `split` 分栏、`<= 860px` 为 `preview` 阅读，支持三模即时切换。
  2. 实时渲染与未保存防丢：`notes_view.js:1002-1015` 监听 `#noteSourceArea` 的 `input` 事件，将修改实时同步进 `this._unsavedDrafts` 与 `sessionStorage['kw_note_unsaved_v1']`（最多保留最近 12 篇），保存按钮文本变为 `保存 •`，并剥离 frontmatter 后即时刷新 `#noteLivePreview` 与交互块水合。再次加载该笔记时（L241-247）自动比对 `_savedContent` 并恢复未保存内容。
  3. **外部改盘热重载脏草稿保护仲裁 `[规划中]`**：当后台 `watchfiles` 推送文件变更通知且当前编辑路径在 `this._unsavedDrafts` 或 `sessionStorage['kw_note_unsaved_v1']` 中存在未保存草稿时，前端冻结静默刷新管线并无条件保留草稿内容，同时弹出对比仲裁弹窗提供三项选择：
     - **左右对比**：高亮展示「本地未保存草稿」与「磁盘最新版本」差异行；
     - **保留本地**：继续保留编辑器与 `sessionStorage` 中的草稿内容，用户可随时 `Ctrl+S` 覆写磁盘或另存副本；
     - **载入磁盘**：显式确认丢弃本地草稿并载入磁盘最新版。
  4. 编辑器自动补全：`notes_panels.js:478-632` `_attachEditorAutocomplete()` 监听光标前文本，弹出 `#kwNoteAcMenu` 支持三类补全（最多 10 条候选，`ArrowUp`/`ArrowDown`/`Enter`/`Tab`/`Escape` 控制）：`[[笔记#小标题]]` 或 `[[#本篇小标题]]`、`[[笔记名]]`、以及非行首内联 `#标签`。
  5. 保存与离线兜底：`notes_view.js:1018-1037` 点击保存或 `Ctrl+S` 调用 `PUT /api/notes/write`，成功后清草稿并刷新目录与图谱；当后端离线或手机未连电脑时，自动回退 `sync_manager.js:saveLocalDraftNoteForSync()` 写入本地同步草稿队列并显示分端诚实提示（手机提示「手机现在没连电脑，已先存进手机里，下次连电脑会自动同步过去」）。
  6. 双轨复制与交互逻辑链嵌入：`#btnCopyNoteText` 复制去除 frontmatter 的纯正文，`#btnCopyRawLatex` 复制含完整 raw LaTeX 与 frontmatter 的原始源码；`#btnInsertNoteLogicDag`（`notes_view.js:1165-1274`）扫描 `##`/`###`/要点/段落（经 `safeMathSlice` 防行内 `$...$` 中途截断），自动组装 ` ```logicdag ` 交互画布围栏并插入正文首部写回磁盘。
- 用户可见效果：左侧打字时右侧预览实时更新（单篇 3000 字内单次渲染耗时 `< 50ms`）；输入 `[[` 立即弹出笔记候选浮层；未保存时保存按钮出现圆点 `保存 •`；若外部 Obsidian 在此时修改并保存该文件，屏幕上本地未保存文字丝毫不动并弹出对比选择弹窗；点击「嵌入交互逻辑链」后正文顶部出现可拖拽缩放的知识逻辑链画布卡片，点击节点可直接发往对话深讲。
- 数据写回：`sessionStorage['kw_note_unsaved_v1']`（暂存）；`PUT /api/notes/write` 写入磁盘 `.md`、SQLite 索引及图谱节点；离线时写入浏览器/移动端同步缓存。
- 验收标准：
  - 编辑正文未保存，切换到知识网再切回原笔记，未保存文字完整保留且按钮仍显示 `保存 •`；按 `Ctrl+S` 后 `•` 消失，刷新页面内容保持最新。
  - 编辑正文未保存时外部修改磁盘同一 `.md` 文件，触发热重载后 `#noteSourceArea` 与 `sessionStorage` 草稿零丢失，界面弹出含「对比 / 保留本地 / 载入磁盘」按钮的仲裁框。
  - 在编辑框输入 `[[` 选定目标并按 `Enter`，光标处正确插入 `[[目标笔记]]` 且光标落于闭合括号后。
  - 点击「复制 Markdown 源码」粘贴后保留原始 `$...$` / `$$...$$` 公式源码。

### 3.4 多级文件夹收纳、批量智能整理与置顶/归档/永久删除 `[已落地]`

目的：支持学习者按学科自由组织多级文件夹，并通过「置顶 + 无损归档 + 永久删除三键确认」防范误删同时彻底消除旧回收站冗余。

- 触发：左侧目录顶栏点击「文件夹」（`#btnToggleNewFolder`）或「笔记」（`#btnNewNote`）、文件夹行右侧 `+`、顶部整理按钮（`#btnOrganizeNotes`）；对目录项或当前笔记执行置顶、归档、重命名、移动或永久删除（含鼠标右键菜单）。
- 流程：
  1. 多级目录与就地新建：`POST /api/notes/folders` 调用 `store.create_folder()`（`vault/store.py:681-690`）支持多级路径（如 `嵌入式/STM32`）；前端创建成功后自动展开该目录并聚焦行内新建笔记输入框。
  2. 移动与全库双链重写：`POST /api/notes/move` 调用 `store.move_note_to_folder()`（`vault/store.py:693-717`，目标重名自动加 `-2`、`-3` 后缀）→ `store.rename_note()`（`vault/store.py:550-611`）。重命名流程先 `scan()` 对齐索引，查找全部 `note_links.dst_path = old_rel` 的引用源，仅改写通过 `path` 或 `name` 命中的链接（保留锚点 `#heading`、别名 `|alias` 及通过 `aliases` 命中的链接，忽略代码块内文本），同步迁移 `note_embeddings` 与 `concepts.note_path`，最后 `_relink()` 并对移动后笔记触发 `sync_note_to_graph()`。
  3. 批量智能整理预览与应用：`POST /api/notes/organize-plan` 调用 `store.suggest_organization(only_root)`（`vault/store.py:720-791`），优先读取 frontmatter 的 `subject`/`category`，其次按 5 组内置 `_SUBJECT_RULES` 正则（数字电路与嵌入式 / 数据结构与算法 / 编程与数据库 / 高等与工程数学 / 学习梳理与复盘）匹配标题、标签与正文前 1200 字，复用已有同名目录；前端 `notes_panels.js:131-251` 以弹窗呈现勾选列表、快捷目录芯片、「仅勾选根目录散乱笔记」「勾选需调整项」按钮，确认后调 `POST /api/notes/organize-apply` 批量执行。
  4. 置顶与无损归档：`POST /api/notes/pin` 写入/移除 `frontmatter.pinned`（归档笔记自动清除置顶）；`POST /api/notes/archive` 写入/移除 `frontmatter.archived`（保留磁盘原路径与全部双链），目录树将其收入底部可折叠的「已归档」区并提供「恢复」按钮。
  5. 永久删除三键确认：`notes_panels.js:368-436` `confirmDeleteNoteByPath()` 弹出三键确认框（非归档笔记提供「取消」「改为归档保留」「确认永久删除」三键；已归档笔记提供「取消」「确认永久删除」）。点击永久删除后调 `DELETE /api/notes?path=...` 执行 `store.delete_note()`（`vault/store.py:526-536` 直接 `full.unlink()` + `_remove_index()` + `_relink()` + 清上下文缓存）；离线时记录至 `recordLocalDeletedNoteForSync()`。
- 用户可见效果：新建多级文件夹后目录树立即出现并可直接回车建笔记；重命名或批量收纳后弹出 Toast 提示「已整理收纳 N 篇笔记，双链已自动同步」；归档后底部「已归档」自动展开显示条目；永久删除弹窗显著提示「如果只是暂时不看，可以先选 归档保留」。
- 数据写回：磁盘目录与 `.md` 文件移动/改名/删改、`frontmatter.pinned` / `frontmatter.archived`；SQLite `notes`、`note_links`、`notes_fts`、`note_embeddings`、`concepts.note_path`。
- 验收标准：
  - `test_store_crud_links_and_rename`、`test_notes_folder_creation_move_and_batch_organize`、`test_note_archive_unarchive_and_rename`、`test_notes_permanent_delete_and_pin_and_vault_asset` 全部通过。
  - 删除笔记后磁盘与 `.trash/` 下均不残留该文件副本；归档笔记仍可通过 `GET /api/notes/read` 无损读取且反链不断。
  - 注记：`GET /api/notes/trash` 与 `POST /api/notes/trash/restore`（`api/notes.py:166-184`、`store.py:1341-1390`）标记为 `[已废弃]` 历史兼容端点，仅用于恢复早期遗留在 `.trash/` 中的旧文件，前端无入口。

### 3.5 全文 FTS5、语义与混合检索及三栏 Obsidian 互查索引 `[部分落地]`

目的：在中英日混排与概念跨词表达场景下实现快速定位，并提供与 Obsidian 一致的 `#小标题`、`[[双链]]` 与层级 `#标签` 交叉导航。

- 触发：在左侧搜索框 `#vaultSearchInp` 输入关键词并回车；点击左侧 `# 标签索引` 标签芯片；点击顶栏「# 大纲 · 索引」（`#btnToggleObsidianPanel`）或右侧三页签 `大纲 / 双链 / 同标签`。
- 流程：
  1. 全文检索 `store.search()`（`vault/store.py:1112-1156`）：按空白切分查询词；长度 `>= 3` 的词走 SQLite FTS5 `trigram` 虚拟表 `MATCH` 并按 `-bm25(notes_fts, 0.0, 5.0, 1.0)` 排序（标题权重 5.0、正文 1.0）；短于 3 字符的词（如中文两字词「内积」）走 `LIKE` 补齐（标题命中 ×5 + 正文命中 ×1）；默认过滤 `is_private_path`，返回含 120 字符上下文窗口的 `snippet`。
  2. 语义与混合检索：`store.semantic_search()`（`vault/store.py:1163-1209`）按内容 `hash` 与向量维度增量补算缺失或过期的 `note_embeddings`（每批 32 篇、单篇截断至 512 tokens），清孤儿嵌入后用 `top_k_cosine` 计算余弦 top-k；`store.hybrid_search()`（`vault/store.py:1212-1222`）取 `max(k*3, 20)` 候选池，对 FTS 与语义结果执行 RRF 融合排序，片段优先取 FTS 命中句。接口 `GET /api/notes/search` 支持 `mode ∈ {fts, semantic, hybrid}`（接口默认 `fts`，上限 `limit=200`）。
  3. Obsidian 全库索引与层级标签互查：`GET /api/notes/index`（`store.vault_index()` L882-950）汇总非归档、非私密、非 `_memories/`/`_inbox/` 笔记的全部 `#标签`（按篇数降序）、按路径分组的 `headings`、`all_headings`（上限 1200 条）与带锚点出链 `heading_links`（上限 400 条）；`GET /api/notes/by-tag?tag=...`（`store.notes_by_tag()` L953-998）支持前缀层级匹配（查 `#算法` 同时命中 `#算法/图论` 并列出 `subtags`）。
  4. 单篇三栏索引：`GET /api/notes/backlinks?path=...`（`api/notes.py:265-276`）聚合返回 `backlinks`（含 `anchor` 与 200 字上下文）、`outlinks`、`unlinked`（未链接提及，自动忽略长度 `< 2` 的名称及代码块/URL/已有链接内匹配，上限 100 条）、`headings`、`tags` 与 `same_tag_notes`（共享精确或父子层级标签的关联笔记，按共享标签数降序上限 24 篇）。
  5. 前端展示：`notes_view.js:620-744` 在右侧三页签展示本篇大纲（带「跳行」与一键复制 `[[标题#小标题]]` 按钮）+ 全库 `#小标题` 实时输入框、反向链接/本篇出链/未链接提及、以及共享标签卡片。
- 用户可见效果：搜索框回车后在目录上方展开检索结果卡片，点击立即加载笔记；点击左侧 `#算法` 芯片后目录树即时按标签过滤并展示命中数与子标签快捷切换；在右侧大纲输入关键词即可跨笔记直达任意 `#小标题`。
- 数据写回：`semantic_search` 与 `hybrid_search` 按需将新增/变更笔记的嵌入向量写入 `note_embeddings` 表；其余查询操作纯只读。
- 验收标准：
  - `test_search_and_security` 与 `test_obsidian_heading_index_tag_cross_query_and_section_links` 通过。
  - 搜索 2 字中文词（如「内积」）与 3 字以上词（如「傅里叶系数」）均能精准命中；查父标签 `#算法` 返回带 `#算法/图论` 的笔记并在 `subtags` 中列出子标签。
  - 待补齐项（见第 11 节）：前端 `notes_view.js:1529` 当前硬编码 `mode=hybrid`，需接入 `this.searchMode` 并在搜索框旁暴露 `混合 / 全文 / 语义` 切换。

### 3.6 8 套深度笔记风格（目标默认 `deep_logic`）与全 AI 产物草稿箱统一审核门禁 `[部分落地]`

目的：确立深度逻辑推导风格 `deep_logic` 为 AI 新建笔记与会话总结的默认体裁，并确保所有 AI 生成笔记均经 `drafts` 草稿箱由学习者审阅确认后方能正式落盘入库，保障正式笔记库干净可控（约束口径见第 7 节 L-05）。

- 触发：在对话页点击「总结入库」（调用 `POST /api/chat/sessions/{sid}/end`）；在单条 AI 回答底部点击「存草稿箱」（调用 `POST /api/chat/sessions/{sid}/message-draft`）；精读合成、网课伴学记笔记或 Agent 辅助起草新笔记；点击会话顶部或消息下方「草稿箱索引」芯片或笔记左侧栏「AI 待确认草稿箱」条目。
- 流程：
  1. 8 套结构化笔记风格与默认升级：`backend/app/harness/seed.py:42-83` 内置 8 套体例（存入 `templates` 表 `kind='note_style'`）：`deep_logic`（深度推演）、`outline`（大纲层级）、`cornell`（康奈尔笔记双栏表）、`atomic`（原子卡片 3–6 张）、`qa`（5–7 组问答式）、`textbook`（教科书式）、`onepage`（一页纸速记 400–650 字）、`vocab`（语言学习）。**当前代码现状**：`seed.py:21` `default_note_style` 默认值为 `"outline"`（`session_end.py:251` 读取）；**Phase 3 目标升级**：默认笔记风格 `default_note_style` 确立为 **`"deep_logic"`**（涵盖 AI 新建笔记与会话总结草稿），单篇生成与重排仍支持按需切换其余 7 套或通过 `POST /api/harness/templates` 自定义。
  2. `T3` 总结生成与双层容错：`session_end.py:246-403` `create_draft()` 脱水对话中的原始 `stepboard` SVG 并纳入用户标黄重点与附件文本（上限 11000 tokens），通过 `assembler.build_scenario_prompt("session_summary", ...)`（`T3` 模板，预算 13200 tokens，物理屏蔽口头追问习惯）调用 `llm_for("summarize")`（`temperature=0.35`, `max_tokens=4096`, `json_mode=True`），经 `_repair_and_parse_json()` 修复 LaTeX 反斜杠转义；若 JSON 解析仍失败且非 mock 模型，自动回退 `MARKDOWN_FALLBACK_PROMPT` 纯 Markdown 生成。随后执行 `expression.sanitize_learner_text()` 清洗与 `_is_valid_concept_name()` 过滤口语问句污染概念，并结合向量相似候选概念通过 `llm_for("extract")` 生成关联建议，落库 `drafts` 表（`status='pending'`）并在会话 `meta.draft_refs` 写入最多 16 条草稿索引。
  3. **统一草稿箱审核门槛 `[部分落地 → 目标]`**：单条解答摘录（`session_end.py:593-643` `create_message_draft()`）已直落 `drafts`；**Phase 2 目标收口（`ADR 0007` / `G-02`）**：将精读融合草稿、网课卡点伴学笔记及 Agent 笔记起草全部纳入 `drafts` 草稿箱缓冲入口（Agent 改写既有笔记走 `confirm_note_write` 审批 + `run_checkpoints`），确保**所有 AI 生成的新笔记一律须经用户在草稿箱亲自审阅确认后方能正式落盘写入个人 `vault/` 仓库**。
  4. 等高双栏复审与可编辑脉络：`chat_summary_kb_panel.js:147-346` `showDraftReviewModal()` 打开 1080px 宽模态窗，左侧为 Markdown 源码编辑框，右侧上部为实时 KaTeX 预览、下部为可逐行增删改的知识脉络关联列表（起点、关系类型、终点、理由）；顶部提供 8 风格下拉框与「按此风格重排」按钮（再次调 `/end` 按新风格实质性重构版式）。
  5. 暂存或正式入库：点「先放草稿箱」调 `PUT /api/chat/drafts/{did}` 持久化修改；点「存入笔记并更新知识网」调 `POST /api/chat/drafts/{did}/accept`（`session_end.py:707-835`），经 `store.create_note()` 写入正式 `.md`（带 `status`/`mastery`/`subject`/`source`/`origin: ai` frontmatter）、同步概念与已选关系边、发射 `note_written` 事件按双证据状态机演进掌握度、生成 FSRS 闪卡草稿/条目、更新草稿状态为 `accepted` 并自动打开新笔记。
- 用户可见效果：总结与 AI 新建草稿默认以深度逻辑推演体裁（`deep_logic`）呈现，左右双栏等高对齐，可切换「康奈尔笔记」或「一页纸速记」实质重排；确认入库后弹出 Toast 显示写入路径、连入关系数与新增闪卡数，并自动切入笔记视图打开成稿；点击会话内「草稿箱索引」芯片可直达对应草稿或滚动高亮笔记栏 `#notesDraftsSection`。
- 数据写回：`drafts` 表、`sessions.meta.draft_refs`；用户确认入库后写入磁盘 `vault/<folder>/<title>.md`、`notes`/`note_links`/`notes_fts`、`concepts`/`concept_links`、`review_cards`、`parking`、`memory_items`。
- 验收标准：
  - `test_message_draft_editable_links_and_session_draft_index` 通过；`default_note_style` 升格后新建总结草稿默认为 `deep_logic` 结构。
  - 在弹窗手动新增 1 条知识脉络并点击「先放草稿箱」，重新打开该草稿时手动新增的关联完整保留；点击「存入笔记并更新知识网」后磁盘生成 `.md` 文件且草稿从待确认列表移出；未点确认前磁盘零新增 AI 笔记文件。
  - 会话口语标题（如「我现在想问你一些关于补码的问题」）经 `_BAD_CONCEPT_RE` 过滤，不进入 `concepts` 表。

### 3.7 先问理解、纠偏说明与个人表述融合笔记（精读闭环） `[已落地]`

目的：将学习者从被动阅读笔记转化为「主动复述 → 识别偏差与因果原因 → 融合个人表述沉淀长期复习笔记」的费曼式精读闭环。

- 触发：在笔记视图点击顶栏「AI 助学 → 理解自测与梳理」（`#btnUnderstandNote`）；或在对话页点击「总结梳理」入口触发 `openUnderstandSynthesisModal()`。
- 流程：
  1. 第一步 · `T2` 理解出题：`note_understand.js:31-43` 调用 `POST /api/notes/understand/questions`（`api/notes.py:389-441`）。后端先校验 `is_private_path()`（命中返回 HTTP 403），再用 `assembler.build_scenario_prompt("note_understand", ...)`（`T2` 模板，`learner_task_kind="quiz"`，预算 5500 tokens，物理屏蔽口头习惯与聊天记忆）调 `llm_for("quiz")` 生成 2–3 道考查机制与边界前提的问答题，经 `expression.sanitize_learner_text()` 清洗返回；网络或模型失败时前后端均有 2 题结构化兜底。
  2. 第二步 · 作答与 `T3` 融合改写：学习者在模态窗作答后点击「提交我的理解，生成整理笔记」（至少填写 1 题），调用 `POST /api/notes/understand/synthesize`（`api/notes.py:444-547`）。后端校验私密目录后，经 `assembler.build_scenario_prompt("note_synthesize", ...)`（`T3` 模板，预算 7500 tokens）调 `llm_for("summarize")`（`temperature=0.35`, `max_tokens=4096`, `json_mode=True`），输出逐题 `corrections`（`what_was_right` / `need_correction` / `why_correct`）与深度因果 Markdown `synthesis_markdown`；后端（L529-530）与前端（`note_understand.js:141-146`）双重兜底确保成稿必然保留「我的理解与对答记录」，同时后端调用 `graph.record_event_by_name(title, "dialogue_understood", ...)` 记录对话理解事件。
  3. 第三步 · 微调与写回：`note_understand.js:147-265` 上半区展示逐题核对卡片（绿字准确之处、橙字需修正/补充、灰字原因），下半区呈现左右双栏源码编辑与实时预览；底部支持「← 回去改改回答」「追加到当前笔记 →」（`POST /api/notes/append`）、「另存为新笔记 / 存进笔记库」（`POST /api/notes/create`，若附带已定稿逻辑链则前置嵌入 ` ```logicdag ` 块）及「存成笔记并开新对话接着聊 →」。保存成功后前端补充调用 `recordConceptBehaviorEvent()` 上报 `dialogue_understood` 与 `note_written` 双事件。
- 用户可见效果：820px 宽弹窗三步流畅演进，步骤切换无需刷新页面；生成结果清晰区分「准确之处」「需修正/补充」「为什么这样改」，且所有 `<think>` 标签由 `stripThinkingText()` 清除；保存后 Toast 提示文件路径及「本节掌握进度已更新」。
- 数据写回：`concept_behavior_events`（`dialogue_understood`、`note_written`）；磁盘追加或新建 `.md` 文件及 SQLite 索引、图谱节点。
- 验收标准：
  - `test_note_understand_questions_and_synthesis` 与 `test_private_folder_isolation_across_all_channels`（针对 `_private` 返回 403）通过。
  - 全空提交时被前端拦截并提示「请至少写出对其中一题的理解，再生成梳理」；提交有效回答后生成的 Markdown 必含学习者原话与修正要点，且落盘后笔记列表立即可见。

### 3.8 笔记 ⇄ 知识网双向同步、局部脉络叠览与掌握度排期 `[部分落地]`

目的：让写笔记本身成为知识网长出节点与推进掌握度双证据的一等公民动作，同时在阅读笔记时可就地俯瞰局部知识关联并安排复习节奏。

- 触发：笔记执行写入（`PUT /api/notes/write`）、新建（`POST /api/notes/create`）、追加（`POST /api/notes/append`）、移动/批量整理后自动触发图谱同步；在笔记顶栏「⋯ → 知识脉络叠览窗」打开局部画布；点击顶栏掌握状态按钮（`#btnNoteReviewToggle`）展开排期条。
- 流程：
  1. 自动图谱生成与双证据事件：`api/notes.py:106-156` 在写/建/追后先调用 `graph.auto_link.sync_note_to_graph(path)`（`backend/app/graph/auto_link.py:97-172`），跳过 `_memories/`、`_inbox/`、`.conflict-*` 与 `is_private_path`，将笔记标题生成主概念（绑定 `note_path`）、提取最多 5 个非泛化 `##`/`###` 章节建 `part` 边、提取最多 8 个 `[[双链]]` 建 `extend` 边；随后 `_emit_note_written_event()` 匹配 `note_path` 或标题发射 `note_written` 行为事件（单边完成掌握度封顶 `0.72`，与 `dialogue_understood` 双证据齐备且无 `wrong_debt` 时由图谱状态机自动晋级 `mastered`）。
  2. 知识脉络叠览窗：加载笔记时并行请求 `GET /api/graph/for-note?path=...`（`api/graph.py:339-342` → `auto_link.subgraph_for_note()`，返回本笔记直连节点与 1–2 跳邻居，不足 8 节点时补充同学科概念）；前端 `notes_panels.js:8-128` `mountMiniGraphOverlay()` 在右下角 Canvas 2D 绘制最多 14 个节点（中心高亮当前笔记节点，外圈排布关联节点），支持悬停连边高亮、收窄/放大、点击带 `note_path` 节点直跳目标笔记、点击无笔记节点或「全屏脉络 →」切入知识网聚焦。
  3. 掌握状态、复习排期与提取闪卡：`notes_view.js:532-554,1040-1112` 展开 `#noteReviewStrip`，点击 4 态按钮或 `+1天/+3天/+7天/+30天` 调用 `POST /api/notes/review`（`api/notes.py:556-582`）更新 frontmatter `last_reviewed`/`status`/`next_review` 并同步关联概念；点击「生成复习卡」（`#btnNoteForgotCard`）将笔记摘要包装为带 `source_ref: path` 的卡片草稿提交 `POST /api/learn/drafts`（离线时写入 `localStorage['kw_study_drafts_v1']`）。
- 用户可见效果：保存一篇包含 2 个二级标题和 1 条 `[[双链]]` 的笔记后，打开右下角脉络叠览窗即可看到当前节点与关联节点及连边；点击「+3天」后排期条立即显示 `下次复习（YYYY-MM-DD）`；点击「生成复习卡」弹出成功提示并可去练习区确认。
- 数据写回：`concepts`、`concept_links`、`concept_behavior_events`；笔记 frontmatter `status`/`last_reviewed`/`next_review`；复习卡草稿表或 `localStorage['kw_study_drafts_v1']`。
- 验收标准：
  - `test_notes_and_kb_auto_generate_graph_and_overlay_sources` 与 `test_graph_includes_note_nodes_and_wikilink_order` 通过。
  - 已知待收口差异（见第 11 节与 [ADR 0002](../adr/0002-dual-track-mastery-and-explicit-manual-override.md)）：`accept_draft`（`session_end.py:755`）当前调用 `g.set_mastery()` 未传 `enforce_requirements=True`，需改为发射 `note_written` 并严格受双证据（单边封顶 `0.72`）约束；`POST /api/notes/review`（`api/notes.py:578`）当用户显式点击「已掌握 / 标为学会」时需改走 `record_concept_event(..., "user_manual_mastery")` 写入独立来源标签立即生效并保留后续真题答错回调提醒。

### 3.9 开放 JSON Canvas 1.0 读写互通 `[部分落地]`

目的：遵循开放标准 JSON Canvas 1.0，使知络与 Obsidian Canvas 无缝读写同一 `.canvas` 文件。

- 触发：调用 `GET /api/notes/canvas`（无参返回列表，带 `path` 读取单个画布）或 `PUT /api/notes/canvas` 写入画布；文件树接口 `GET /api/notes/tree` 自动纳入 `.canvas` 节点。
- 流程：
  1. 列举与读取：`store.list_canvases()` 遍历 Vault 非隐藏 `.canvas` 文件；`store.read_canvas()`（`vault/store.py:1235-1250`）经 `_norm_rel(path, ".canvas")` 安全校验并多编码读取 JSON，补齐默认 `nodes: []`、`edges: []`，非法 JSON 抛 `ValueError`（HTTP 400）。
  2. 强 Schema 校验与写入：`store._validate_canvas()`（`vault/store.py:1253-1299`）校验 4 种节点类型（`text`/`file`/`link`/`group`）、节点与边 `id` 唯一性、几何字段数值化（`x`/`y`/`width`/`height`）、`file` 节点路径再经 `_norm_rel()` 防穿越、边端点节点存在性与 `fromSide`/`toSide ∈ {top, right, bottom, left}`，同时透传保留未知扩展字段（前向兼容）；`store.write_canvas()` 以制表符缩进（`indent="\t"`，对齐 Obsidian 习惯）原子写盘。
- 用户可见效果：后端 API 写入的 `.canvas` 文件可直接在 Obsidian 中打开并保持完整节点坐标、连边方向与中文内容，反向在 Obsidian 编辑后知络读取无损。
- 数据写回：磁盘 `vault/<rel>.canvas`。
- 验收标准：
  - `test_notes_api_and_canvas` 通过；提交重复节点 `id`、指向不存在节点的边或 `file: "../secret.md"` 均返回 HTTP 400。
  - 说明：前端原生 `.canvas` 可视化编辑器当前处于 `[规划中]`，归入阶段 5 演进项。

### 3.10 收归 `VaultStore` 的全隔离门禁（`_private` / `_inbox` / `_memories/` / `.conflict-`）与 AI 写入快照回滚 `[部分落地]`

目的：将 `_private`、`_inbox`、`_memories/`（V6 记忆隔离）与 `.conflict-*.md` 同步冲突副本全部门禁统一收归 `VaultStore` 单一入口，保证私人内容、记忆工作区与同步冲突副本在全数据链路物理隔离，同时让 AI 工具对普通笔记的任何写操作均可经草稿箱/审批卡确认并一键撤销。

- 触发：任何跨模块读取、列举、检索、精读、图谱同步、复习排期、附件读取或跨端同步接触 Vault 路径时自动触发 `VaultStore` 隔离校验；Agent 调用 `_NOTE_WRITE_TOOLS` 时触发 `tools.get_policy()` 与 `checkpoints.record_note_*()`；用户点击撤销触发 `POST /api/chat/runs/{run_id}/revert`。
- 流程：
  1. **隔离目录与路径判定（`VaultStore` 单一入口目标收口）**：
     - 私密目录：`store.private_folders()`（`vault/store.py:1068-1085`）读取 `settings.user_preferences.privacy.private_folders`（默认 `["_private"]`）；`is_private_path()`（L1087-1101）大小写不敏感匹配前缀或任意父目录段。
     - **统一门禁收归 `[规划中]`（Phase 2 `T2-2`）**：当前 `_memories/`、`_inbox/` 与 `.conflict-` 的过滤分散在 `api/kb.py`、`api/learn.py`、`auto_link.py`、`code_runner.py` 与 `context.py` 等外围调用点。目标将 **`_private`、`_inbox`、`_memories/`（V6 独立隔离，见 [ADR 0004](../adr/0004-v6-memory-isolation-and-bounded-hybrid-habits.md)）与 `.conflict-*.md` 同步冲突副本**全部门禁收归 `VaultStore` 单一入口（如 `store.is_isolated_path()` 与 `list_notes(include_private=False, include_system=False, include_conflicts=False)` 默认屏蔽，专用记忆引擎与同步接口显式传参访问），确保普通笔记目录树、检索、图谱、RAG 与今日队列从底层零泄漏。
  2. 后端七通道拦截（补漏待办纳入 P0）：
     - 通道 1（知识库导入）：`api/kb.py:152,187` `POST /api/kb/from-notes` 跳过 `_private`、`_memories/`、`_inbox/`；
     - 通道 2（笔记精读）：`api/notes.py:391,399,446,454` `understand/questions` 与 `synthesize` 命中返回 HTTP 403；
     - 通道 3（Agent 读写工具）：`harness/tools.py:369,374` `read_note` 与 `harness/code_runner.py:765,812,816` 过滤私密与系统目录；**P0 待补齐 `update_note`（L390-397）、`append_note`（L400-407）与 `write_note_outline`（L990-1021）的 `is_private_path()` / 隔离目录前置拦截**；
     - 通道 4（知识网同步）：`graph/auto_link.py:99,249` `sync_note_to_graph` 与全量同步跳过 `_private`、`_memories/`、`_inbox/`、`.conflict-`；
     - 通道 5（跨端同步与导出）：`api/sync.py:367,669,1873` 排除私密笔记，仅对普通笔记双向传递同步与保留 `.conflict-*.md` 冲突备份；
     - 通道 6（检索、互查与附件）：`vault/store.py:895,967,1022,1152,1172,1176` 默认搜索、`vault_index`、`notes_by_tag`、`related_notes_for` 均排除私密与系统路径；**P0 待补齐 `store.resolve_vault_asset()`（L1317-1338）的 `is_private_path()` 拦截**；
     - 通道 7（每日复习队列）：`api/learn.py:1226` `today-queue` 排除 `_private`/`_memories`/`_inbox`。
  3. 写前审批与快照回滚：`api/system.py:217,313-323` 与 `harness/tools.py:58,98-106` 将 `interaction.confirm_note_write`（默认 `True`）联动至 4 个笔记写工具 `_NOTE_WRITE_TOOLS = {"create_note", "update_note", "append_note", "write_note_outline"}`（开启时返回 `ask` 强制弹窗确认，且保持既有 `deny` 策略不被覆盖）。每次写工具执行前，`harness/checkpoints.py:43-89` 写入 `run_checkpoints` 表（保留该轮首次修改前原文或 `existed=0` 新建标记），支持 `POST /api/chat/runs/{run_id}/revert` 一键恢复原文件或删除该轮新建文件。
- 用户可见效果：私密笔记、V6 记忆文件（`_memories/`）、收件箱与同步冲突副本均在常规视图与检索/图谱/RAG 中保持隔离；AI 生成新笔记先经草稿箱审阅，AI 请求修改既有笔记默认弹出审批卡且支持单轮一键撤回。
- 数据写回：`settings.user_preferences.privacy` / `interaction`、`tool_policies`、`run_checkpoints`。
- 验收标准：
  - `test_private_folder_isolation_across_all_channels`、`test_private_vault_folder_hidden_from_search_and_read_note`、`test_privacy_local_only_redact_traces_and_confirm_note_write`、`test_wave2_planner_dedup_today_private_filter_graph_prereq_and_asr_lang` 全部通过。
  - 待收口项（见第 11 节）：将 `_private`、`_inbox`、`_memories/`、`.conflict-*.md` 收归 `VaultStore` 单一入口，补齐 `update_note`/`append_note`/`write_note_outline` 与 `resolve_vault_asset` 拦截，并在设置页暴露 `private_folders` / `confirm_note_write` / `vault_path` 控件及在笔记顶栏渲染 `_private/` 私密提示条。

---

## 4. 用户引导路径

### 4.1 冷启动路径（空 Vault 首次进入笔记板块）

1. **屏幕呈现**：左侧目录区显示「笔记」标题、「+ 文件夹」「+ 笔记」按钮、搜索框与「暂无笔记」提示；主区域居中呈现空态卡片（桌面端标题「还没有笔记」、手机端标题「手机里还没有笔记」），提供「+ 新建笔记」主按钮与「⇄ 连接手机同步笔记 / ⇄ 连接电脑同步笔记」次按钮；桌面顶栏常驻「资料商城」按钮，手机抽屉顶部提供「去资料商城下载开放讲义 →」入口。
2. **第一篇笔记建立**：点击「+ 新建笔记」弹出 500px 对话框，文件夹输入框预填由学段/专业推断的 `defaultNoteFolder()`（如「电子与嵌入式」「计算机与软件」或「学习笔记」）及快捷目录芯片，输入标题点击「创建笔记 →」后立即落盘并进入分栏/阅读视图。
3. **阶段 3 引导增强**：在空态卡片内增设「从对话结课总结生成」与「去资料商城导入开放讲义」直达按钮，与新建/同步形成完整冷启动分流。

### 4.2 日常使用路径（对话沉淀 → 精读内化 → 整理成网）

1. **对话沉淀进草稿箱**：学习者在对话中点击单条回答下方「存草稿箱」或会话顶栏「总结入库」，生成草稿后在会话顶部与消息底部出现可点击的「草稿箱索引」芯片；打开复审弹窗可切换 8 套笔记风格重排、编辑知识脉络、点击「存入笔记并更新知识网 →」直接跳转打开成稿。
2. **阅读与精读检验**：打开笔记后，桌面端默认 `split` 分栏实时渲染 KaTeX 与 Mermaid，手机端默认 `preview` 纯屏阅读；点击顶栏「# 大纲 · 索引」展开右侧三栏按 `#小标题`、`[[双链]]`、`#标签` 互查；点击「AI 助学 → 理解自测与梳理」完成 2–3 题理解作答与纠偏融合，将个人理解追加或另存为深度梳理笔记。
3. **收纳整理与局部俯瞰**：散乱笔记增多时点击搜索框右侧整理图标弹出批量智能归类弹窗，先一键勾选根目录笔记并预览学科建议，确认后全库双链自动重写；点击「⋯ → 知识脉络叠览窗」在右下角检视关联概念并可点选跳转，配合顶栏掌握度条设置 `+1/+3/+7/+30` 天复习排期或提取复习卡草稿。

### 4.3 异常与空态路径

1. **后端离线或手机未连电脑**：打开笔记板块自动降级读取 `sync_manager.js` 缓存的本地已同步笔记并显示「已同步」徽标；新建、编辑保存或删除操作自动落入本地同步队列，弹出分端第一人称提示（如「手机现在没连电脑，已先存进手机里，下次连电脑会自动同步过去」），待下次瞬时同步自动合并。
2. **未保存草稿与外部改盘碰撞保护**：编辑区修改后未按 `Ctrl+S` 即切换其他笔记或板块，修改已镜像存入 `sessionStorage['kw_note_unsaved_v1']`，切回原笔记时自动恢复并保持按钮显示 `保存 •`；当后台 `watchfiles` 监听到外部软件修改了磁盘同一文件时，无条件保住 `sessionStorage` 中的未保存草稿并弹出对比选择窗口（「左右对比 / 保留本地 / 载入磁盘」）。
3. **搜索无结果、坏图与空大纲**：混合搜索返回 0 条时在目录顶部展示「混合检索结果 (0)」；`![[缺失图片.png]]` 加载失败自动隐藏破图并显示 `附图：<文件名>`；无标题或无标签笔记在右侧三栏给出标准 Markdown 语法提示（如 `# 标题`、`[[笔记#`、`#算法/图论`）。
4. **误删防护与私密拦截**：点击删除始终弹出三键确认框引导优先选择「改为归档保留」；对 `_private/` 内笔记调用精读分析时收到 HTTP 403 明确提示并保持原文不离开本机。

---

## 5. 耦合契约

下表仅列出允许的跨模块接口、事件与数据方向；全部越界边界统一收口于第 7 节并在表中以 `L-xx` 引用。

| 通信方向 | 允许的耦合接口 / 事件 | 数据内容与生效语义 | 关联约束 |
|---|---|---|---|
| **对话 (`session_end.py`) → 笔记 (`vault/store.py`)** | `POST /api/chat/sessions/{sid}/end`、`POST /api/chat/sessions/{sid}/message-draft`、`PUT /api/chat/drafts/{did}`、`POST /api/chat/drafts/{did}/accept` | 全部 AI 生成笔记经 `T3` 白名单存入 `drafts` 表与 `sessions.meta.draft_refs`（目标默认风格 `deep_logic`），经用户亲自确认后由 `store.create_note()` 落盘并标 `origin="ai"` | `L-01`, `L-05`, `L-06` |
| **Agent Harness (`tools.py`) ↔ 笔记 (`vault/store.py` / `checkpoints.py`)** | 读：`search_notes`、`read_note`、`list_user_files`、`read_user_file`；写：`create_note`、`update_note`、`append_note`、`write_note_outline` + `checkpoints.record_note_*` | 读工具走 `VaultStore` 统一隔离门禁；写工具服从 `confirm_note_write` 策略、隔离校验与 `drafts` 入口（新建），并写 `run_checkpoints` 支持回滚 | `L-04`, `L-05`, `L-10` |
| **笔记 (`api/notes.py`) → 知识网 (`graph/auto_link.py` / `graph.py`)** | `sync_note_to_graph(path)`、`record_concept_event(cid, "note_written" \| "user_manual_mastery", ...)`、`record_event_by_name(title, "dialogue_understood", ...)`、`UPDATE concepts SET note_path`（仅限 `rename_note` 路径迁移） | 写/建/追/移动后同步标题、二级/三级章节与 `[[双链]]` 为图谱节点与边；自动保存发射 `note_written` 走双证据，显式手标走 `user_manual_mastery` | `L-03`, `L-07`, `L-08` |
| **知识网 (`api/graph.py`) → 笔记 (`notes_view.js`)** | `GET /api/graph/for-note?path=...` | 只读查询当前笔记直连节点与 1–2 跳局部子图（渲染上限 14 节点），供右下角叠览窗绘制与双向跳转 | `L-07`, `L-12` |
| **笔记 (`vault/store.py`) → 知识库 RAG (`api/kb.py` / `rag/kb.py`)** | `POST /api/kb/from-notes`、`store.hybrid_search(include_private=False)` | 仅提供经 `VaultStore` 统一门禁（过滤 `_private`/`_inbox`/`_memories/`/`.conflict-*`）后的公开笔记正文作为检索证据 | `L-04`, `L-09` |
| **笔记 (`notes_view.js`) → 练习 (`api/learn.py`)** | `POST /api/learn/drafts`（离线回退 `localStorage['kw_study_drafts_v1']`）；`api/learn.py` 只读查询 `store.list_notes()` 走 `VaultStore` 隔离过滤 | 将笔记要点打包为附带 `source_ref` 的复习卡草稿经草稿箱审核；今日复习队列只读扫描公开笔记的 `next_review` | `L-04`, `L-08` |
| **笔记 (`vault/store.py`) ↔ 跨端同步 (`api/sync.py` / `sync_manager.js`)** | `sync.py` 读写 Vault 公开 `.md` 与冲突文件 `.conflict-*.md`；前端离线读写 `getLocalSyncedNotes` / `saveLocalDraftNoteForSync` / `recordLocalDeletedNoteForSync` | 双向加密信封同步公开笔记，`_memories/` 与 `_private` 物理隔离，冲突文件由 `VaultStore` 统一管理并在常规树中隔离 | `L-04`, `L-13`, `L-14`, `L-16` |
| **设置 (`api/system.py` / `config.py`) → 笔记 (`vault/store.py`)** | `settings.vault_path` / `KW_VAULT`、`user_preferences.privacy.private_folders`、`user_preferences.interaction.confirm_note_write`、`harness.default_note_style` | 下发 Vault 路径、私密目录清单、写确认开关与默认结课风格 | `L-01`, `L-04`, `L-05` |

---

## 6. 可调参数

以下参数全部核对至仓库精确文件与行号，暴露层级如实标注当前实码状态。

| 参数名 | 定义位置（文件:行） | 默认值与范围 | 暴露层级（实码现状） | 调整影响 |
|---|---|---|---|---|
| `vault_path` | `backend/app/config.py:32-41`、`backend/app/api/system.py:248,311-312` | 默认 `backend/data/vault`；可设任意本机目录路径，环境变量 `KW_VAULT` 优先级最高 | API / 环境变量（`PUT /api/system/preferences`，前端设置页 UI 待补） | 指向已有 Obsidian Vault 目录实现双向零拷贝互通；切换后需触发 `POST /api/notes/reindex` |
| `default_note_style` | `backend/app/harness/seed.py:21,42-83` | **实码现状**：`seed.py:21` 默认 `"outline"`；**v6.0 目标（Phase 3 升级）**：默认 **`"deep_logic"`**（含会话总结草稿）；可选 8 套内置（`deep_logic`/`outline`/`cornell`/`atomic`/`qa`/`textbook`/`onepage`/`vocab`）及自定义模板 | 总结确认弹窗切换（`chat_summary_kb_panel.js:156`）与设置模板管理（`studio_harness_panel.js:1276`）；默认项走 `PUT /api/harness/settings` | 决定 AI 新建笔记与对话结课生成草稿的默认版式结构与深度推导密度 |
| `private_folders` / `VaultStore` 隔离门禁 | `backend/app/api/system.py:222`、`backend/app/vault/store.py:1068-1085` | `private_folders` 默认 `["_private"]`；`VaultStore` 统一隔离 `_private`、`_inbox`、`_memories/`（V6）与 `.conflict-*.md` `[规划中]` | API（`PUT /api/system/preferences` `privacy.private_folders`，前端设置页 UI 待补） | 决定收归 `VaultStore` 单一入口的全通道物理隔离边界 |
| `confirm_note_write` | `backend/app/api/system.py:217,313-323`、`backend/app/harness/tools.py:58,98-106` | 默认 `True`（布尔值） | API（`PUT /api/system/preferences` `interaction.confirm_note_write`，前端可在工具策略逐项调，全局开关 UI 待补） | 为 `True` 时强制将 4 个 AI 笔记写工具设为 `ask` 审批态（不覆盖 `deny`），为 `False` 时切为 `auto` |
| `mode` | `frontend/js/notes_view.js:30,489-493` | 视口 `> 860px` 默认 `split`，`<= 860px` 默认 `preview`；可选 `split` / `preview` / `source` | 笔记顶栏常驻分段切换器（`#vaultModeSeg`） | 切换电脑双栏精编、纯屏阅读与纯源码编辑形态 |
| `searchMode` | `frontend/js/notes_view.js:35,1529`、`backend/app/api/notes.py:292` | 前端默认 `hybrid`（当前请求硬编码 `hybrid`）；后端接口默认 `fts`，可选 `fts` / `semantic` / `hybrid` | 后端 Query 参数 `mode`（前端搜索框切换控件待补） | 权衡精确字面匹配（`fts`）、跨词向量召回（`semantic`）与 RRF 混合排序（`hybrid`） |
| `limit`（搜索条数） | `backend/app/api/notes.py:293`、`backend/app/vault/store.py:1112,1122` | API 默认 `20`，范围 `1–200`；底层 `store.search` 封顶 `500` | API Query 参数 | 影响单次检索返回的候选条数与排序耗时 |
| `_EMBED_BATCH` / `_EMBED_MAX_TOKENS` | `backend/app/vault/store.py:48-49` | `32` 篇/批；单篇上限 `512` tokens | 内核常量（代码层） | 控制语义搜索首次补算嵌入的批大小与单篇截断长度 |
| `_SNIPPET_WIDTH` | `backend/app/vault/store.py:50,1055` | `120` 字符（反链与未链接上下文上限 `200` 字符，见 L808、L870） | 内核常量（代码层） | 决定检索结果摘要与反链上下文截断宽度 |
| `kw_note_unsaved_v1` 槽位上限 | `frontend/js/notes_view.js:57,66` | 最多保留最近 `12` 篇未保存草稿 | 前端常量（`sessionStorage`） | 控制浏览器会话级未保存正文缓存占用，防止超出存储配额 |
| `vault_index` 返回上限 | `backend/app/vault/store.py:948-949,1050` | `all_headings <= 1200`、`heading_links <= 400`、`same_tag_notes <= 24` | 内核常量（代码层） | 防止万级标题规模下前端右侧三栏 DOM 渲染卡顿 |
| `auto_link` 提取上限 | `backend/app/graph/auto_link.py:64,140,169` | 单篇最多提取 `5` 个章节子概念、`8` 个 `[[双链]]` 概念 | 内核常量（代码层） | 防止单篇长笔记在知识网中制造过密星型噪声节点 |
| 精读与总结模型预算 | `backend/app/harness/assembler.py:120-153`、`api/notes.py:490`、`session_end.py:286` | `note_understand` 5500 tokens（`T2`）；`note_synthesize` 7500 tokens（`T3`）；`session_summary` 13200 tokens（`T3`）；输出 `max_tokens=4096`，`temperature=0.35` | 场景白名单契约（代码层） | 平衡长笔记因果推导完整度与单次调用 Token 成本 |

---

## 7. 限制与约束

本节集中归口全部禁止项、反例、安全红线、性能上限、平台边界与已定稿的用户产品决策，供实现与审查逐条核查。

- **L-01 磁盘 File-SSOT 与零数据锁定**（定稿基准）
  - 限制内容：禁止将用户笔记正文仅存于 SQLite 或私有二进制格式；所有正式笔记必须以标准 Markdown 文件落盘至 `vault_path`，SQLite 仅存可随时由 `POST /api/notes/reindex` 无损重建的派生索引，严禁把应用内部私有语法强行锁死导致原生 Obsidian 无法阅读。
  - 原因：保障学习资产长期归属权与 Obsidian 双向互通，避免数据库损坏或换工具造成知识丢失。
  - 检查方式：清空 `notes`/`note_links`/`notes_fts`/`note_embeddings` 四表后执行 `POST /api/notes/reindex`，核验正文与反链 100% 恢复。

- **L-02 路径安全与 Windows 文件系统边界**（对应 `KW-024`）
  - 限制内容：严禁任何相对路径越出 `vault_root()`；禁止访问或写入绝对路径、盘符路径、`..` 父段、空字节、以 `.` 开头的隐藏文件/目录（如 `.obsidian`）、末尾含空格或点的路径段、符号链接逃逸目标以及 Windows 22 个保留设备名（`CON`/`PRN`/`AUX`/`NUL`/`COM1`–`COM9`/`LPT1`–`LPT9`）；禁止直接覆盖写盘而不走同目录临时文件原子替换。
  - 原因：防止目录穿越读写宿主机敏感文件、Windows 保留名引发系统 I/O 异常以及崩溃产生半截损坏文件。
  - 检查方式：运行 `test_search_and_security` 与 `test_accel_batch_cosine_dimension_validation_and_vault_windows_reserved`。

- **L-03 取消多余回收站、统一无损归档与三键永久删除**（2026-12-10 用户定稿，对应 `KW-022`）
  - 限制内容：禁止新增或恢复 `.trash/` 软删除流程与双套回收站 UI；日常防误删统一采用 `frontmatter.archived` 无损归档（保留原路径与全部双链），永久删除必须经过三键确认弹窗（取消 / 改为归档保留 / 确认永久删除）并直接物理移除文件与索引；英文界面文案严禁出现 `Move to Trash` 误导描述。
  - 原因：消除归档与回收站双重语义冗余，对齐会话侧栏操作范式。
  - 检查方式：运行 `test_notes_permanent_delete_and_pin_and_vault_asset` 与 `test_note_archive_unarchive_and_rename`，检查 `.trash/` 无新建文件。

- **L-04 `_private` / `_inbox` / `_memories/` / `.conflict-` 统一门禁与零明文敏感信息**（2026-12-07 / 2026-12-13 定稿，对应 `KW-167`、`ADR 0004`）
  - 限制内容：`_private`（`privacy.private_folders`）、`_inbox`、`_memories/`（V6 混合记忆独立目录）与 `.conflict-*.md` 同步冲突副本的隔离门禁必须收归 `VaultStore` 单一入口；匹配路径严禁流入知识库导入（`kb/from-notes`）、云端精读分析（`understand/*`）、Agent 读写工具（含 `update_note`/`append_note`/`write_note_outline`）、知识网同步、跨端笔记树与导出快照、默认搜索与 Obsidian 互查索引、今日复习队列及附件外发（`resolve_vault_asset`）；代码、日志、截图、诊断包与安装包中严禁出现明文 API Key、Token、密码、局域网私网 IP 或 `127.0.0.1` 回环地址。
  - 原因：防止私人笔记、记忆库与同步冲突副本污染通用检索/图谱或经云端模型与同步链路泄露。
  - 检查方式：运行 `test_private_folder_isolation_across_all_channels`、`test_private_vault_folder_hidden_from_search_and_read_note`、`test_vaultstore_single_gate_blocks_private_inbox_memories_and_conflicts` 与写工具/附件隔离单测。

- **L-05 全 AI 笔记统一草稿箱审核门槛与 `confirm_note_write` 写权限硬约束**（2026-12-10 / 2026-12-13 定稿，对应 `KW-020`、`ADR 0007`）
  - 限制内容：所有 AI 生成的新笔记（包括对话结课总结草稿、单条回答摘录、精读融合整理、网课伴学笔记与 Agent 辅助新建笔记）均严禁跳过 `drafts` 草稿箱用户亲自确认而直接静默落盘入库；Agent 工具改写既有笔记调用 `_NOTE_WRITE_TOOLS` 时严禁绕过 `interaction.confirm_note_write`（默认 `True` → `ask`）静默修改用户笔记，且切换该开关时严禁覆盖用户已显式设置的 `deny` 策略；所有 AI 写工具执行前必须落库 `run_checkpoints` 以便一键撤销。
  - 原因：守住用户对个人笔记库的最终编辑主权，防止模型幻觉或误操作破坏手写笔记。
  - 检查方式：运行 `test_privacy_local_only_redact_traces_and_confirm_note_write`、`test_message_draft_editable_links_and_session_draft_index` 及草稿箱必经审核单测。

- **L-06 `T2`/`T3` 物理白名单隔离与口语问句过滤**（2026-12-11 / 2026-12-07 定稿，对应 `KW-017`、`KW-020`）
  - 限制内容：笔记精读出题（`note_understand`）必须经 `T2` 白名单装配，精读融合（`note_synthesize`）与结课总结（`session_summary`）必须经 `T3` 白名单装配，严禁私拼 Prompt 混入口头讲课习惯、聊天历史记忆或无关全局上下文；严禁在总结与精读输出中编造学生未说过的话、裸露 `<think>` 思考过程、使用彩色 Emoji 或 `【】`/`「」`/`［］` 装饰括号，且严禁将口语问句原句写入 `concepts` 表。
  - 原因：保障沉淀笔记的因果推导纯净度与知识网概念干净度。
  - 检查方式：检查 `assembler.py` 模板映射、`expression.sanitize_learner_text()` 调用与 `session_end._BAD_CONCEPT_RE` 过滤单测。

- **L-07 掌握度双轨真相源与禁止越权改写图谱状态**（2026-12-08 / 2026-12-13 定稿，[ADR 0002](../adr/0002-dual-track-mastery-and-explicit-manual-override.md)）
  - 限制内容：自动保存与 AI 草稿入库发射 `note_written` 时严守双证据门控（单边完成封顶 `0.72`，须同时具备 `dialogue_understood` 与 `note_written` 且无未清 `wrong_debt` 方可自动晋级 `mastered`）；禁止仅浏览点击笔记卡片即抬高掌握度，禁止任何模块绕过 `record_concept_event()` 直接执行裸 `UPDATE concepts SET mastery=...`；仅当学习者在界面显式点击「标为学会 / 已掌握」等手动控制时允许经 `user_manual_mastery` 独立事件立即设定掌握度（且不豁免后续真题答错触发温和回调提醒）。
  - 原因：保证全站掌握度口径唯一真实，兼顾防自欺与前置基础学习者自主标定体验。
  - 检查方式：在 `record_concept_event` 双轨单测与 `accept_draft` 单测中验证 `note_written` 单边封顶 `0.72` 及 `user_manual_mastery` 独立归因与错题回调。

- **L-08 内部 Frontmatter 零外露与前端富文本 XSS 零容忍**（对应 `KW-021`、`KW-164`）
  - 限制内容：阅读预览与 `.md` 附件弹窗严禁展示 `session_id`、`session_title`、`origin`、`source`、`last_reviewed`、`next_review` 等系统内部 frontmatter 键；前端渲染 Obsidian Callout、Markdown 正文与弹窗标题必须经 `DOMPurify.sanitize` 或 `esc()` 转义，Mermaid 必须锁定 `securityLevel: 'strict'`，禁止 `innerHTML` 直接拼接未转义用户输入或笔记内容。
  - 原因：防止内部字段干扰阅读并彻底封堵恶意外部 Markdown 文件触发 XSS 脚本执行。
  - 检查方式：运行 `test_v5_and_v6_consolidation_and_visible_frontmatter`，并在浏览器注入 Callout/Mermaid/标题 XSS 向量验证零告警弹窗。

- **L-09 渲染边界保护与数学公式零裸露**（2026-12-08 定稿，对应 `KW-025`）
  - 限制内容：全站数学公式统一经 KaTeX 渲染与 `safeMathSlice` 安全截断，禁止在逻辑链卡片或正文预览裸露 `$...$` 源码；Mermaid 容错重试严禁全局删除 `<`/`>` 破坏箭头语法，仅允许清理双引号标签内的尖括号；代码块保持按语言空行排版且仅提供复制源码，不混入非公式货币区间误判。
  - 原因：防止公式与图表在高频编辑和总结截断时渲染崩溃。
  - 检查方式：验证含 `$u` 截断、`-->` 箭头与多行公式的 Markdown 渲染快照。

- **L-10 外部文件编码与附件白名单边界**（对应 `KW-023`、`KW-024`）
  - 限制内容：`GET /api/vault/asset` 仅允许返回 `_SAFE_ASSET_EXTS` 白名单内的 15 种媒体/文档扩展名，严禁返回 `.py`/`.exe`/`.sqlite`/`.env`/`.md` 等非媒体文件；外部非 UTF-8 笔记读取必须走多编码回退探测，禁止在未探测情况下直接破坏性覆写原文件。
  - 原因：防止通过附件接口任意读取 Vault 源码/配置或写坏外部历史笔记编码。
  - 检查方式：请求 `/api/vault/asset?path=test.md` 与 `../kw.sqlite` 验证均返回 HTTP 404。

- **L-11 国际化排序与非硬编码默认目录约束**（2026-12-10 定稿，对应 `KW-023`）
  - 限制内容：禁止在未建双链创建或新建笔记时将默认目录硬编码为单一学科（如 `'数学'`），必须优先当前笔记目录并回退 `defaultNoteFolder()`；目录列表排序不得硬编码 `'zh-CN'` 区域，须读取当前 `getUiLang()`（待收口项见第 11 节 P1-4）。
  - 原因：适配全学段多学科用户及中/英/日三语界面。
  - 检查方式：切换界面语言至 `en`/`ja` 后新建目录与点击未创建双链核验归属与排序。

- **L-12 性能与索引规模上限**
  - 限制内容：单次笔记目录与索引构建禁止在主线程全量加载全部笔记正文；`vault_index()` 输出硬限 `all_headings <= 1200`、`heading_links <= 400`、`same_tag_notes <= 24`；脉络叠览窗单次绘制不超过 `14` 个节点；语义嵌入增量批大小不超过 `32`、单篇输入截断 `<= 512` tokens；`sessionStorage` 未保存缓存最多留存 `12` 篇；外部文件监听防抖合并窗口保持 `300–500ms`，增量索引延迟目标 `<= 2s`。
  - 原因：确保千篇级 Vault 下切换笔记、右侧三栏检索与实时预览维持流畅响应且不打爆浏览器存储配额。
  - 检查方式：构造 500 篇模拟笔记测试 `GET /api/notes/list`、`/api/notes/index` 与切笔记耗时均 `< 300ms`。

- **L-13 双端独立人体工学与资产同步一致性**（2026-12-08 / 2026-12-10 定稿，对应 `KW-144`）
  - 限制内容：手机窄屏（`<= 860px`）默认以阅读模式启动，目录与右侧索引采用抽屉形态，禁止桌面双栏硬压导致横向溢出（`scrollWidth <= clientWidth`），且底部需遵守功能球安全区留空（`>= 96px`）；修改 `frontend/` 下任意笔记或草稿弹窗文件后，发版前必须运行 `mobile/build_apk.bat` 同步 `mobile/www/`，禁止双端脚本哈希漂移。
  - 原因：防止手机端出现排版溢出、按钮被功能球遮挡或草稿弹窗行为落后桌面端。
  - 检查方式：校验 360×780 视口零横向滚动条，并比对 `frontend/js/` 与 `mobile/www/js/` 中笔记与草稿模块 SHA-256 哈希一致。

- **L-14 离线优先与无障碍动效尊重**（2026-12-07 / 2026-12-10 定稿）
  - 限制内容：手机与桌面在后端不可达时，笔记读取、编辑保存、新建与删除必须优雅降级至本地同步缓存并展示诚实状态提示，禁止出现白屏或静默丢数据；标题跳转闪烁与目录折叠动效必须尊重系统「减少动态效果」（`prefers-reduced-motion`），展开/收起箭头遵循全站镜像指向规则，视觉体系严格限定在 `classic`/`pure`/`atelier` 三套皮肤令牌内，禁止毛玻璃、霓虹发光与彩色 Emoji。
  - 原因：保障无网离线阅读写作连续性及全站视觉无障碍一致。
  - 检查方式：断网环境下测试笔记读写删，并在系统开启减少动态效果后复测目录折叠与标题定位。

- **L-15 工程协作与工作区安全红线**（2026-12-07 / 2026-12-12 定稿）
  - 限制内容：全部开发与测试文件严格限定在工作区 `c:\Users\Lenovo\Desktop\智能ai嵌入式知识库app` 内；自动化测试禁止占用正式服务端口 `8765` 与保留端口 `8767`，须使用隔离临时目录 `KW_DATA` / `KW_VAULT` 与高位临时端口。
  - 原因：隔离用户真实笔记库与运行中正式进程，杜绝测试污染生产数据。
  - 检查方式：核查 `backend/tests/conftest.py` 临时夹具与测试命令环境变量。

- **L-16 外部改盘热重载草稿绝对保护禁则**（2026-12-13 v6.0 定稿）
  - 限制内容：`watchfiles` 监听到外部磁盘修改触发热重载时，若前端 `sessionStorage['kw_note_unsaved_v1']` 或 `this._unsavedDrafts` 存在该路径的未保存草稿，严禁静默覆盖或丢弃编辑器与 `sessionStorage` 中的未保存内容；必须无条件保住草稿并弹出三选一对比仲裁窗口（「左右对比差异 / 保留本地草稿 / 载入磁盘最新版」）。
  - 原因：防止用户在界面辛勤撰写的长篇推导草稿因外部软件（如 Obsidian）或同步工具触碰磁盘文件而瞬间被覆盖丢失。
  - 检查方式：编辑笔记不保存并外部写入同一 `.md` 触发热重载，断言 `sessionStorage` 与编辑器文本零丢失且对比仲裁弹窗必然出现。

---

## 8. 测试方法与技巧

### 8.1 自动化测试

#### 已有自动化测试（2026-12-12 全量 `210 passed` 已覆盖）

| 测试文件 | 关键用例名 | 覆盖核心能力 |
|---|---|---|
| [test_vault.py](../../backend/tests/test_vault.py) | `test_parse_markdown_features` | frontmatter、层级标签、别名、双链/嵌入/块引用、代码块屏蔽 |
| [test_vault.py](../../backend/tests/test_vault.py) | `test_store_crud_links_and_rename` | 读写、别名解析、反链、未链接提及、重命名全库双链重写 |
| [test_vault.py](../../backend/tests/test_vault.py) | `test_search_and_security` | FTS5 长词、短词 LIKE、语义搜索、RRF 混合搜索、`..` 路径穿越拦截 |
| [test_vault.py](../../backend/tests/test_vault.py) | `test_notes_api_and_canvas` | 笔记 CRUD API、frontmatter 局部更新、JSON Canvas 读写 |
| [test_audit_report_fixes.py](../../backend/tests/test_audit_report_fixes.py) | `test_private_folder_isolation_across_all_channels` | `_private` 在 `kb/from-notes`、`understand/*`、`read_user_file`、图谱同步与同步包五路拦截 |
| [test_audit_report_fixes.py](../../backend/tests/test_audit_report_fixes.py) | `test_privacy_local_only_redact_traces_and_confirm_note_write` | `confirm_note_write` 联动 `_NOTE_WRITE_TOOLS` 且保留 `deny` |
| [test_audit_report_fixes.py](../../backend/tests/test_audit_report_fixes.py) | `test_accel_batch_cosine_dimension_validation_and_vault_windows_reserved` | Windows 保留文件名（`CON`/`NUL`/`COM1` 等）拦截 |
| [test_audit_report_fixes.py](../../backend/tests/test_audit_report_fixes.py) | `test_wave2_planner_dedup_today_private_filter_graph_prereq_and_asr_lang` | `today-queue` 排除 `_private` 目录 |
| [test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py) | `test_private_vault_folder_hidden_from_search_and_read_note` | `_private` 在 FTS/混合搜索与 `read_note` 工具中隔离 |
| [test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py) | `test_notes_permanent_delete_and_pin_and_vault_asset` | 置顶、永久删除无 `.trash` 残留、`/api/vault/asset` 安全返回与 `..` 拦截 |
| [test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py) | `test_note_archive_unarchive_and_rename` | frontmatter 无损归档/恢复与 `/api/notes/rename` (`old`/`new`) 契约 |
| [test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py) | `test_graph_includes_note_nodes_and_wikilink_order` | 笔记自动进知识网、双链顺序与来源反查 |
| [test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py) | `test_obsidian_heading_index_tag_cross_query_and_section_links` | `/api/notes/index`、`/api/notes/by-tag` 层级匹配、`backlinks.anchor` 与同标签关联 |
| [test_stress_report_fixes.py](../../backend/tests/test_stress_report_fixes.py) | `test_message_draft_editable_links_and_session_draft_index` | 单条回答入草稿箱、`PUT /api/chat/drafts/{did}` 编辑脉络与会话草稿索引 |
| [test_new_features.py](../../backend/tests/test_new_features.py) | `test_note_understand_questions_and_synthesis` | 精读理解出题 `T2` 与融合改写 `T3` 全流程 |
| [test_new_features.py](../../backend/tests/test_new_features.py) | `test_notes_and_kb_auto_generate_graph_and_overlay_sources` | 笔记自动建图谱与 `GET /api/graph/for-note` 叠览子图 |
| [test_new_features.py](../../backend/tests/test_new_features.py) | `test_notes_folder_creation_move_and_batch_organize` | 多级目录创建、移动与 `organize-plan` / `organize-apply` 批量整理 |
| [test_final_batch.py](../../backend/tests/test_final_batch.py) | `test_v5_and_v6_consolidation_and_visible_frontmatter` | `visible_frontmatter` 剥离内部保留键 |
| [test_rag.py](../../backend/tests/test_rag.py) | `test_include_notes` / `test_include_notes_without_vault` | 笔记库正文并入 RAG 检索与空库安全处理 |

快速定向运行命令：

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest tests/test_vault.py tests/test_audit_report_fixes.py tests/test_stress_report_fixes.py -k "vault or note or obsidian or private or draft or frontmatter" -q
```

#### 计划新增自动化用例（用例名 · 输入 · 预期）

1. `test_notes_review_manual_override_vs_accept_draft_dual_evidence` · （a）对仅有 `note_written` 而无 `dialogue_understood` 的草稿执行 `POST /api/chat/drafts/{did}/accept`（模型返回 `mastery: 0.9`）；（b）用户显式点击笔记「标为学会」调用 `POST /api/notes/review {"path": p, "mastery_state": "mastered"}` · 预期（a）`accept_draft` 发射 `note_written` 且概念掌握度被双证据封顶 `<= 0.72`；（b）显式手标写入 `user_manual_mastery` 立即生效为 `mastered` 且保留后续真题答错可回调。
2. `test_vaultstore_single_gate_and_write_asset_private_blocked` · 在 `_private/secret.md`、`_private/shot.png`、`_inbox/t.md`、`_memories/m.md` 与 `a.conflict-1.md` 写入测试文件，分别调用 `store.list_notes()`、`store.search()`、`update_note`、`append_note`、`write_note_outline` 及 `GET /api/vault/asset?path=_private/shot.png` · 预期常规列举与搜索均自动屏蔽四类隔离文件，写工具返回隐私拦截且磁盘零改写，附件接口返回 HTTP 403/404。
3. `test_vault_decode_gb18030_utf16_and_utf8_bom` · 直接向 `vault_root()` 写入 UTF-16 LE BOM、UTF-8-SIG 与 GB18030 三份含中文标题的 `.md` 文件并调用 `store.scan(full=True)` 与 `store.read_note()` · 预期三篇标题与正文 100% 正确解码，无 `\ufffd` 替换符。
4. `test_watchfiles_external_edit_triggers_reindex_and_preserves_unsaved_draft` · 启动 Vault watcher，前端 `sessionStorage['kw_note_unsaved_v1']` 存在某笔记未保存改动时外部写盘修改该文件并等待 `<= 2s` · 预期后端索引增量刷新且忽略 `.kw-*.tmp`/`.obsidian/`，前端无条件保住未保存草稿并弹出「对比 / 保留本地 / 载入磁盘」仲裁弹窗。
5. `test_obsidian_compat_export_downgrades_private_fences` · 笔记内包含 ` ```logicdag `、` ```stepboard `、` ```plot ` 围栏，调用兼容导出接口 · 预期输出标准 Markdown，私有围栏降级为可读 Mermaid 或折叠 Callout 块，原文件保持不变。
6. `test_default_note_style_deep_logic_and_all_ai_notes_draft_gate` · 校验默认配置下生成会话总结、精读梳理与 Agent 新建笔记草稿 · 预期默认体裁为 `deep_logic`，在用户未于 `drafts` 确认前磁盘 `vault/` 零新增 AI 正式文件。

### 8.2 手工验收脚本

#### 桌面视口（1280×800）

1. 打开知络桌面端，切换一级导航至「笔记」 → 预期：三栏布局正常无横向溢出（`scrollWidth <= clientWidth`），左侧显示目录树与标签索引，中央默认 `分栏` 模式。
2. 点击左侧「文件夹」输入 `嵌入式/STM32` 回车 → 预期：目录树立即生成并展开 `嵌入式/STM32`，下方自动聚焦行内新建笔记输入框。
3. 输入标题 `NVIC中断优先级` 回车，在源码区键入含 `## 抢占与响应优先级`、行内公式 `$2^4=16$`、`> [!note]- 折叠注记`、`#嵌入式/中断` 与 `[[` 触发补全后选定一篇笔记，按 `Ctrl+S` → 预期：输入 `[[` 时弹出补全菜单可键盘选定；打字时右侧实时渲染公式与可折叠 Callout；按 `Ctrl+S` 后 `保存 •` 恢复为 `保存` 并 Toast 提示已保存。
4. 点击顶栏「# 大纲 · 索引」分别切换 `大纲 / 双链 / 同标签` 三页签，在全库小标题搜索框输入 `抢占` 并点击结果 → 预期：大纲列出小节并可一键复制 `[[NVIC中断优先级#抢占与响应优先级]]`；点击目标标题平滑滚动并高亮闪烁。
5. 点击顶栏「AI 助学 → 理解自测与梳理」，在弹窗作答 2 题后提交并点击「追加到当前笔记 →」 → 预期：弹窗分步呈现「准确之处 / 需修正 / 原因」及双栏预览，追加后当前笔记末尾保留「我的理解与对答记录」。
6. 点击「⋯ → 知识脉络叠览窗」 → 预期：右下角出现 Canvas 2D 局部图谱，中心高亮当前笔记节点，悬停连边变主题色，点击「全屏脉络 →」跳转知识网聚焦。
7. 右键当前笔记分别测试「重命名」「归档保留」「恢复」「永久删除」 → 预期：重命名后引用它的笔记双链自动同步；归档移入底部「已归档」区且可一键恢复；永久删除弹出三键确认框，点「确认永久删除」后文件与索引彻底移除。
8. 修改正文但不保存，切到「知识网」再切回「笔记」；随后在编辑器仍有未保存修改时由外部文本编辑器修改同一磁盘文件 → 预期：切页返回后未保存内容自动恢复且保存按钮带 `•` 提示；外部改盘触发热重载后，本地草稿完整保留且弹窗提供「左右对比 / 保留本地 / 载入磁盘」三个选项。

#### 手机视口（360×780）

1. 在 DevTools 360×780 模拟或 Android 真机打开「笔记」 → 预期：默认进入 `阅读` 单栏模式，顶部仅显示「目录」、笔记短标题、`阅读/源码` 切换、掌握状态、`保存`、`⋯`，无按钮挤出屏外，底部保留 `>= 96px` 功能球安全区净空。
2. 点击左上角「目录」打开左侧抽屉，浏览多级文件夹、草稿箱与「去资料商城下载开放讲义 →」 → 预期：抽屉平滑滑出并带遮罩，点击任意笔记或遮罩自动收起抽屉。
3. 点击右上角 `⋯` 打开更多菜单，依次检查「AI 分步深讲」「理解自测与梳理」「嵌入交互逻辑链」「知识脉络叠览窗」「反向链接与提及」「永久删除」 → 预期：所有按钮热区 `>= 44px`，打开反向链接抽屉时目录抽屉自动互斥关闭。
4. 切至「源码」编辑一句话并断网（或停止后端）点击「保存」 → 预期：界面不报错不白屏，弹出第一人称离线提示并将修改存入本地同步队列。

### 8.3 边界与故障注入

| 场景类别 | 故障/边界注入方法 | 预期系统表现 |
|---|---|---|
| 空 Vault 启动 | 设置 `KW_VAULT` 指向空目录后启动并访问「笔记」 | `GET /api/notes/list` 返回 `[]`，呈现空态引导卡，零 JS 报错 |
| 大规模笔记压测 | 临时脚本生成 500 篇各含 10 个标题、5 个双链、3 个标签的 `.md` 文件 | `POST /api/notes/reindex` 完成 `< 2s`；`/api/notes/index` 返回 `all_headings <= 1200`；切笔记 `< 300ms` |
| 断网与后端宕机 | 在 DevTools 勾选 Offline 或停止测试端口后端后读写删笔记 | 读取降级至 `getLocalSyncedNotes()`；写/建/删落本地同步队列并弹出诚实离线提示 |
| 精读模型超时/异常 | 注入不可达模型地址或清空真实 Key（走 mock / fallback） | `understand/questions` 退回 2 道兜底理解题；`understand/synthesize` 退回保留用户作答的结构化 Markdown，弹窗不卡死 |
| 并发写与重命名竞态 | 并发发送 5 个 `PUT /api/notes/write` 写同一路径 | `_atomic_write` 与 `db._lock` 串行保护，磁盘无半截文件、SQLite 无 `database is locked`（`busy_timeout=5000`） |
| 路径穿越与保留名 | 对读写/重命名/建目录/附件接口传入 `../a.md`、`CON`、`.obsidian/x.md`、`test.md`（附件口） | 全部返回 HTTP 400 或 404，磁盘零越界读写 |
| 恶意 Markdown XSS | 笔记写入 `> [!note] <script>alert(1)</script>` 与 `<img src=x onerror=alert(1)>` | `DOMPurify` 与 `esc()` 彻底剥离脚本属性，控制台零异常、零弹窗 |
| 非 UTF-8 外部文件 | 外部写入 GB18030 / UTF-16 LE BOM 笔记并扫描 | `_decode()` 正常识别并展示中文，无乱码 |
| 语言切换与减少动态效果 | 切换 `en`/`ja` 并开启系统 `prefers-reduced-motion: reduce` | 静态按钮与提示文案随语种切换，标题闪烁与折角过渡降级，笔记正文带 `data-no-i18n="1"` 不被误翻译 |

### 8.4 调试与排障技巧

- **OpenAPI 实时核验**：启动后端后访问本机 `/docs` 页面，在 `notes` 与 `chat` 分组直接调试 `/api/notes/index`、`/api/notes/backlinks`、`/api/notes/organize-plan` 与 `/api/chat/drafts`。
- **索引与数据库直查**：使用 SQLite 命令行查询 `kw.sqlite` 中的 `notes`、`note_links`（检查 `dst_path IS NULL` 定位断链）、`notes_fts` 与 `run_checkpoints`（检查 AI 写笔记快照记录）。
- **DevTools 排查技巧**：
  - 在 Network 面板过滤 `/api/notes/` 与 `/api/graph/for-note`，确认重命名请求体为 `{old, new}`、精读 `_private` 返回 `403`。
  - 在 Application → Session Storage 检查 `kw_note_unsaved_v1` 键，验证未保存草稿缓存与保存后自动清除。
  - 在 Console 调用 `window.__kwApp?.notes`（或在 `notes_view.js` 的 `loadNote` / `bindEvents` 下条件断点）实时检查 `currentNote._hasUnsavedDraft`、`vaultIndex` 与 `noteSubgraph`。
- **脱敏诊断包与日志**：前端故障可通过设置内 `boot_guard.js` 导出脱敏运行时错误；后端 `kw.vault` logger 输出索引失败与 FTS 回退 LIKE 告警。
- **隔离测试数据构造**：始终通过 `KW_DATA` 与 `KW_VAULT` 环境变量指向临时目录运行复现脚本，测试结束后先关闭临时 uvicorn 进程再清理临时目录（避免 Windows 下 SQLite 句柄占用，见 `KW-173`）。

---

## 9. 参考项目与可借鉴点

| 名称 | 类型 | 真实链接 | 具体借鉴点 | 对应本方案章节 |
|---|---|---|---|---|
| **Obsidian Help / OFM 规范** | 标杆产品与规范文档 | https://help.obsidian.md/ | Obsidian Flavored Markdown 权威语法（双链最短路径解析、`[[note#heading]]`、`^block-id`、可折叠 Callout `+`/`-`、`==高亮==`、`%%注释%%` 与 Properties 属性约定） | 3.2、3.5、第 11 节 |
| **JSON Canvas Spec 1.0** | 开放标准与开源仓库 | https://jsoncanvas.org/ （仓库：https://github.com/obsidianmd/jsoncanvas ） | `.canvas` 四类节点（`text`/`file`/`link`/`group`）、边端点方向、前向兼容保留未知字段与制表符缩进规范 | 3.9 |
| **Quartz 4** | 开源项目（MIT） | https://github.com/jackyzha0/quartz | `ObsidianFlavoredMarkdown` 与 `CrawlLinks` 转换管线、大小写不敏感与最近路径解析、单篇局部图谱与全库图谱交互、将私有扩展降级为标准静态呈现的导出思路 | 3.2、3.8、第 11 节 |
| **SilverBullet** | 开源项目（MIT） | https://github.com/silverbulletmd/silverbullet | 本地优先标准 Markdown 文件夹即真相源、按需可重建派生索引数据库、实时预览与斜杠/双链自动补全架构 | 2、3.1、3.3 |
| **Foam** | 开源项目（MIT） | https://github.com/foambubble/foam | 无厂商锁定的纯文本 WikiLink 管理、点击占位链接即时建笔记、连接面板（出链/反链带行级上下文）与层级 `#标签` 组织方式 | 3.2、3.5 |
| **CodeMirror 6** | 开源编辑器与交互演示站 | https://codemirror.net/ | `@codemirror/lang-markdown` 语法树感知补全、`@codemirror/autocomplete` 光标跟随弹窗与 `@codemirror/commands` 多步撤销历史，作为中期替代 `<textarea>` 的标准路线 | 3.3、第 11 节 |
| **watchfiles** | 开源项目（MIT） | https://github.com/samuelcolvin/watchfiles | 基于 Rust `notify` 的跨平台原生事件监听（Windows `ReadDirectoryChangesW`）、原生防抖批处理与 `asyncio` 原生 `awatch()` 协程接口 | 3.1、第 11 节 |
| **SQLite FTS5 Extension** | 官方技术规范文档 | https://www.sqlite.org/fts5.html | `tokenize='trigram'` 支持 CJK 无分词子串检索、`bm25()` 列权重配置（标题 5.0 / 正文 1.0）与负分排序语义 | 3.5 |

---

## 10. 历史问题与踩坑记录

本模块直接与关联的历史问题均已汇总登记于 [21_项目问题与错误全量汇总.md](./21_项目问题与错误全量汇总.md)，核心踩坑与教训如下：

| 问题编号 | 问题概要 | 实码核验状态 | 沉淀教训与防回归手段 |
|---|---|---|---|
| `KW-020` | 早期缺「先问理解 → 纠偏 → 生成笔记」闭环、缺多级文件夹收纳与 raw LaTeX 复制；总结弹窗左栏留白、脉络只读，单条回答绕过草稿箱直存正式库 | 已修复 | 坚持先草稿箱复审再落盘；`understand/*` 双步弹窗保留学习者原始表述并打通「草稿箱索引」；由 `test_note_understand_questions_and_synthesis` 与 `test_notes_folder_creation_move_and_batch_organize` 守护 |
| `KW-021` | 笔记阅读预览与 `.md` 附件弹窗泄露 `session_id`/`session_title` 等内部 YAML frontmatter 键；手机端精读表格错位 | 已修复 | 在 `store.read_note()` 维护 `_internal_fm` 过滤列表并在预览管线统一使用 `body`，由 `test_v5_and_v6_consolidation_and_visible_frontmatter` 守护 |
| `KW-022` | 笔记侧栏回收站与归档双重冗余、重命名字段失配（非 `old`/`new`）、缺 Obsidian `#小标题` 锚点与 `#标签` 互查 | 已修复 | 移除多余 `.trash` 写路径，统一为「置顶 + 无损归档 + 永久删除三键确认」；补齐 `/api/notes/index`、`/api/notes/by-tag` 与 `backlinks.anchor`，由 `test_obsidian_heading_index_tag_cross_query_and_section_links` 守护 |
| `KW-023` | 早期缺 `![[图片]]` 附件接口、未建双链硬编码落入 `'数学'` 目录、英文删除文案误写回收站、目录排序硬编码 `'zh-CN'` | 部分修复 | `GET /api/vault/asset`、英文永久删除文案与未建双链跟随当前目录（`notes_view.js:144`）均已修复；仅剩 `notes_view.js:299` `localeCompare(..., 'zh-CN')` 待改为跟随 `getUiLang()` |
| `KW-024` | 外部编辑索引滞后、非 UTF-8 编码风险、Windows 保留名漏拦与 Obsidian 双向扩展语法（`==高亮==`、`![[note#heading]]`、`#^块引用`、私有围栏兼容导出）残缺 | 部分修复 | 2026-12-12 实码核查确认 Windows 保留名防护（`store.py:46,91-93`）、多编码探测 `_decode()`（`store.py:123-139`）与折叠 Callout（`markdown.js:711-728`）均已落地；余下 `watchfiles` 监听与双向扩展语法排入第 11 节 |
| `KW-025` | Mermaid 曾仅显源码且容错重试误删箭头、截断行内公式 `$u` 裸露、同行多货币 `$100-$200` 与化学式 `\ce{}` 边界问题 | 部分修复 | Mermaid `strict` 真图渲染、保留箭头的局部容错与 `$u` 截断自愈已落地（`markdown.js:695-708,888,1244`）；多货币严格边界、打包 `mhchem` 与裸 `\begin{aligned}` 持续跟进 |
| `KW-017` | 总结入库口径反复且口语会话标题污染图谱概念 | 已修复 | `session_end.py:65-83` `_BAD_CONCEPT_RE` 清洗标题与概念名，合并总结动作并删除重复按钮 |
| `KW-019` | 笔记编辑区未保存修改在切换视图时曾静默丢失 | 部分修复 | `notes_view.js:39-69` 已落地 `sessionStorage` `kw_note_unsaved_v1` 自动暂存与 `保存 •` 提示；待在文件树列表行补齐未保存角标与恢复/放弃草稿操作 |
| `KW-164` | Obsidian Callout 绕过 `DOMPurify`、Mermaid `loose` 模式与 `openModal` 标题未转义引发 XSS 风险 | 已修复 | Callout 强制经 `DOMPurify.sanitize`、Mermaid 锁 `strict`、标题经 `safeTitle` 转义（2026-12-12 行号级复核通过） |
| `KW-167` | `_private` 多通道泄密与 `confirm_note_write` 误读配置分组失效 | 已修复（待补两处小口） | 后端七通道隔离与 `interaction.confirm_note_write` 已生效并经安全单测覆盖；核查新增 `update_note`/`append_note`/`write_note_outline` 与 `resolve_vault_asset` 补漏任务纳入第 11 节 P0 |
| `KW-144` | `frontend/` 与 `mobile/www/` 双端资产漂移 | 未修复（发版前收口） | 2026-12-12 哈希实测：`notes_view.js`/`notes_panels.js`/`note_understand.js`/`markdown.js` 四文件双端一致，但草稿复审模块 `chat_summary_kb_panel.js` 存在漂移，需跑 `mobile/build_apk.bat` 同步 |

---

## 11. 计划与实码差异及待办

### 11.1 计划与实码差异表（现状 → 目标）

| 主题 | 2026-12-13 实码现状 | v6.0 校准目标与处理结论 |
|---|---|---|
| `default_note_style` 默认值 | [seed.py:21](../../backend/app/harness/seed.py#L21) 与 [session_end.py:251](../../backend/app/harness/session_end.py#L251) 当前代码默认值为 `"outline"` | 本文 §6/§11 如实区分现状与目标；Phase 3（**P1-5**）升级 `default_note_style` 为 **`"deep_logic"`**（含会话总结草稿），单篇仍可切换其他 7 套风格 |
| 全 AI 笔记草稿箱统一门槛 | 对话总结与单条摘录已进 `drafts`；`understand/synthesize`、`tools.py` `create_note`/`write_note_outline` 及网课提取笔记尚有直接写盘入口 | 列入 **P1-5**（Phase 2/3 收口）：全部 AI 生成笔记统一先入 `drafts` 草稿箱经用户亲自确认后落盘入库（`ADR 0007`、`G-02`） |
| 外部改盘监听与脏草稿保护 | `.venv` 已含 `watchfiles`，但 `backend/requirements.txt` 漏显式声明，后端缺 watcher 协程，前端缺热重载撞 `sessionStorage` 脏草稿对比弹窗 | 列入 **P1-1**：声明 `watchfiles`、启动 `awatch` 协程，并落地无条件保住 `sessionStorage` 草稿的三选一对比仲裁弹窗 |
| `_private`/`_inbox`/`_memories/`/`.conflict-` 门禁分布 | `_private` 实码已覆盖 7 个通道，但 `_memories/`、`_inbox` 与 `.conflict-` 过滤散落在外围 5 个模块；`tools.py` 三个写工具与 `store.resolve_vault_asset` 漏前置检查 `is_private_path` | 拆分为 **P0-2**（立即封堵写工具与附件漏口）与 **P0-4**（Phase 2 `T2-2` 将四类隔离门禁收归 `VaultStore` 单一入口） |
| 掌握度双证据与手标双轨 | `api/notes.py:578`（`/api/notes/review`）与 `session_end.py:755`（`accept_draft`）均直调 `g.set_mastery()` 未区分来源 | 列入 **P0-1** 对齐 [ADR 0002](../adr/0002-dual-track-mastery-and-explicit-manual-override.md)：`accept_draft` 走 `note_written` 双证据封顶 `0.72`；用户显式手标走 `user_manual_mastery` 立即生效并保留后续真题回调 |
| 删除与回收站机制 | `store.py:526-536` `delete_note()` 已改为直接物理永久删除，前端采用「无损归档 + 三键确认弹窗」；`api/notes.py:166-184` 仅留历史兼容恢复端点 | 本文已按实码更新，标明 `trash*` 端点 `[已废弃]` |
| 外部文件编码探测 | `store.py:123-139` `_decode()` 已实现 UTF-16 BOM → UTF-8(去 BOM) → `gb18030` → `cp1252` 顺序解码 | 已落地；补写专项单测覆盖三类编码 |
| 精读融合回写事件 | `api/notes.py:538-542` 回写的是 `dialogue_understood`；真正回写 `note_written` 在写/建/追接口及前端保存回调 | 本文已修正为与实码一致的准确事件口径 |
| 设置页暴露与私密提示 UI | 后端 `api/system.py` 与 `tools.py` 全通，但 `studio_view.js` 未暴露 `vault_path`/`private_folders`/`confirm_note_write`，笔记页无 `_private/` 提示条 | 本文参数表如实标为「API 已通、UI 待补」，列入 **P1-2** |
| 搜索模式切换 UI 与排序 | `notes_view.js:1529` 硬编码 `mode=hybrid`；`notes_view.js:299` `localeCompare(..., 'zh-CN')` 硬编码 | 分别列入 **P1-3**（搜索三模式切换）与 **P1-4**（改为 `getUiLang()`） |
| 编辑器自动补全现状 | `notes_panels.js:478-632` 已在 `<textarea>` 落地 `[[`、`[[笔记#` 与 `#标签` 补全 | CodeMirror 6 定位为光标跟随/语法高亮/多步撤销的阶段 5 升级（**P2-1**） |
| 双端草稿模块漂移 | `chat_summary_kb_panel.js` 在 `frontend/js/` 与 `mobile/www/js/` 哈希不一致（其余 4 个笔记核心 JS 一致） | 列入 **P0-3** 发版前执行 `mobile/build_apk.bat` 同步 |

### 11.2 按优先级排序的待办清单

#### P0（高危一致与安全收口，进入下一迭代即刻修复）

1. **P0-1 · 对齐草稿入库双证据门控与笔记手标双轨事件**
   - 改动范围：`backend/app/api/notes.py:556-582`、`backend/app/harness/session_end.py:741-756`、`frontend/js/notes_view.js:1040-1061`。
   - 内容：`accept_draft` 统一发射 `note_written` 并严格受双证据（单边封顶 `0.72`）约束；`POST /api/notes/review` 在用户显式点击「标为学会」时调用 `record_concept_event(..., "user_manual_mastery")` 写入独立来源标签立即生效并保留后续真题答错温和回调；在笔记顶栏补充关联概念双证据状态透视。
   - 验收标准：新增 `test_notes_review_manual_override_vs_accept_draft_dual_evidence` 通过，单边 AI 入库封顶 `0.72`、显式手标即时生效。

2. **P0-2 · 封堵 `_private` 在写工具与附件接口的两处残余漏口**
   - 改动范围：`backend/app/harness/tools.py:390-407,990-1021`、`backend/app/vault/store.py:1317-1338`。
   - 内容：为 `update_note`、`append_note`、`write_note_outline` 增加 `store.is_private_path()` 与隔离路径前置拦截；为 `store.resolve_vault_asset()` 增加隔离路径校验，阻断越界读取私密或隔离目录下资源。
   - 验收标准：新增 `test_vaultstore_single_gate_and_write_asset_private_blocked` 通过，原有 210 项测试零回归。

3. **P0-3 · 消除 `chat_summary_kb_panel.js` 双端资产漂移**
   - 改动范围：运行 `mobile/build_apk.bat` 同步 `frontend/` 至 `mobile/www/`。
   - 验收标准：`frontend/js/` 与 `mobile/www/js/` 下全部笔记与草稿模块文件 SHA-256 哈希 100% 一致，Android 安装包实测草稿弹窗与桌面功能对等。

4. **P0-4 · 将 `_private` / `_inbox` / `_memories/` / `.conflict-*.md` 门禁收归 `VaultStore` 单一入口**
   - 改动范围：`backend/app/vault/store.py` 及调用方（`api/kb.py`、`api/learn.py`、`auto_link.py`、`code_runner.py`、`context.py`、`strategies.py`）。
   - 内容：在 `VaultStore` 实现统一路径分类与默认隔离过滤（默认屏蔽 `_private`、`_inbox`、`_memories/`、`.conflict-*.md`，记忆与同步模块通过显式参数访问），消除外围模块重复散落判断。
   - 验收标准：`VaultStore` 常规列表、搜索、图谱与 RAG 导入均 100% 屏蔽四类隔离文件，记忆与同步专用通道正常读写。

#### P1（阶段 3 核心体验深化）

5. **P1-1 · 接入 `watchfiles` 桌面端外部修改热重载与 `sessionStorage` 脏草稿仲裁弹窗**
   - 改动范围：`backend/requirements.txt`、`backend/app/vault/store.py`、`backend/app/main.py`（`lifespan`）、`frontend/js/notes_view.js`。
   - 内容：显式声明 `watchfiles` 依赖，启动低开销 `awatch(vault_root())` 协程（过滤 `.kw-*.tmp` 与隐藏目录，防抖 `400ms`），自动增量重索引并推送前端变更事件；前端遇 `sessionStorage['kw_note_unsaved_v1']` 未保存草稿时无条件保住草稿并弹窗提供「左右对比 / 保留本地 / 载入磁盘」选项。
   - 验收标准：外部编辑器修改 `.md` 后 `<= 2s` 内索引与无冲突视图自动更新；碰撞未保存草稿时 100% 保稿并弹出对比框；`test_watchfiles_external_edit_triggers_reindex_and_preserves_unsaved_draft` 通过。

6. **P1-2 · 补齐设置页 Vault/隐私控件与笔记区 `_private/` 诚实提示条**
   - 改动范围：`frontend/js/studio_view.js`、`frontend/js/notes_view.js`。
   - 内容：在设置「隐私与数据」区暴露 `vault_path`（配一键「重建索引」按钮）、`private_folders` 目录编辑与 `confirm_note_write` 开关；在 `notes_view.js` 打开私密目录或私密笔记时于编辑区顶部显示「仅本机私密，不参与同步与云端 AI」诚实提示条，并同步在空态卡补齐「从对话总结生成」入口。
   - 验收标准：在设置修改 `private_folders` 后刷新保持生效，打开 `_private/test.md` 顶部出现私密提示条且 360×780 视口无溢出。

7. **P1-3 · 暴露笔记搜索三模式切换与未保存草稿目录角标**
   - 改动范围：`frontend/js/notes_view.js`。
   - 内容：搜索框请求改为读取 `this.searchMode` 并提供 `混合 / 全文 / 语义` 紧凑切换；文件树对 `this._unsavedDrafts` 命中的行显示圆点角标并在右键菜单提供「恢复已保存版本（放弃草稿）」；顶栏呈现当前关联概念的双轨掌握进度徽章。
   - 验收标准：切换三种搜索模式时 Network 请求 `mode` 参数准确变化；修改未保存笔记后目录树立即出现角标，点放弃草稿立即还原正文。

8. **P1-4 · 修正多语目录排序与补齐 Obsidian 双向扩展语法及兼容导出**
   - 改动范围：`frontend/js/notes_view.js:299`、`frontend/js/markdown.js`、`backend/app/api/notes.py`。
   - 内容：将文件夹排序改为 `localeCompare(b[0], getUiLang())`；在 `markdown.js` 补齐 `==高亮==`、章节嵌入 `![[note#heading]]`、块引用跳转 `[[note#^id]]`、多货币严格豁免及 KaTeX `mhchem` 化学式支持；新增「标准 Obsidian 兼容导出」接口将 `logicdag`/`stepboard`/`plot` 降级为标准 Mermaid 或折叠 Callout。
   - 验收标准：新增 `test_obsidian_compat_export_downgrades_private_fences` 通过，英文与日文界面下目录排序符合语言习惯，导出文件在原生 Obsidian 中零报错完整可读。

9. **P1-5 · 将默认笔记风格升级为 `deep_logic` 并收口全 AI 笔记草稿箱审核门槛**
   - 改动范围：`backend/app/harness/seed.py:21`、`backend/app/api/notes.py`、`backend/app/harness/tools.py`、`frontend/js/chat_summary_kb_panel.js`。
   - 内容：将 `default_note_style` 默认值从 `outline` 升级为 `deep_logic`（含会话总结草稿与新建 AI 笔记）；将精读融合、网课伴学与 Agent 辅助新建笔记统一路由经 `drafts` 草稿箱审阅确认后正式写盘入库。
   - 验收标准：`test_default_note_style_deep_logic_and_all_ai_notes_draft_gate` 通过，新会话总结与 AI 新建草稿默认呈现 `deep_logic` 深度推演结构且未确认前不写入正式库。

#### P2（阶段 5 中远期演进）

10. **P2-1 · 编辑器渐进升级至 CodeMirror 6（光标跟随补全与多步撤销栈）**
    - 内容：评估以无构建 ESM Bundle 引入 `@codemirror/state` + `@codemirror/view` + `@codemirror/lang-markdown` + `@codemirror/autocomplete`，替换 `#noteSourceArea` `<textarea>`，实现 Markdown/LaTeX 语法高亮、光标跟随 `[[`/`#` 补全与跨编辑多步撤销栈。
    - 验收标准：在 1280×800 与 360×780 视口下 IME 中文输入流畅无重影，前端包增量 `< 250KB`（GZip）。

11. **P2-2 · 开放 JSON Canvas 1.0 前端可视化画布**
    - 内容：复用知识网双线程画布引擎与后端 `GET/PUT /api/notes/canvas`，支持在笔记板块直接拖拽编辑 `.canvas` 文件的 `text`/`file`/`link`/`group` 四类节点与方向连边。
    - 验收标准：前端创建的 `.canvas` 保存后经原生 Obsidian 打开，节点坐标、分组与连边 100% 还原。
