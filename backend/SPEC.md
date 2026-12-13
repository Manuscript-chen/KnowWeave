> **[历史归档提示]** 本文档为早期并行开发期接口速查草稿（已于 2026-12-13 正式归档）。现行全站接口契约、参数标准与安全规范以 [docs/总架构与板块规划书.md](../docs/总架构与板块规划书.md) 及 `docs/plans/00–21` 为准，请勿再引用本文中的旧表名、旧依赖限制或旧接口签名。

# 后端模块规格（并行开发契约 · 历史归档）

> 所有模块开发者必须遵守本文件。**函数名与签名是跨模块契约，不得改动**；可以增加内部函数。

## 0. 通用约定

- Python 3.13，只用已安装依赖：fastapi、pydantic、httpx、numpy、pypdf、sympy、keyring、python-multipart、pytest（标准库随意）。**不要安装新依赖**。
- 运行测试：`cd backend; .venv/Scripts/python -m pytest -q tests/test_<模块>.py`
- 数据库：只用 `app/db.py`（`q / q1 / exec / insert / update / tx / new_id / now / get_setting / set_setting`）。**表结构已在 `db.SCHEMA` 中全部定义**，不得改表；如确需新列，先在报告里说明，由集成者统一修改。
- JSON 字段：`config.dumps / config.loads`；向量：`util.to_blob / from_blob / top_k_cosine / cosine / rrf`。
- Token：`util.count_tokens / truncate_tokens`；切块：`util.chunk_text`；解析 LLM JSON：`util.parse_json`。
- 调用模型：`from app.providers.registry import llm_for, embed_texts`；`llm = llm_for("<task>")`，task ∈ `chat tutor summarize extract filter memory quiz verify title embed`。
  - `await llm.complete(messages|str, system=..., purpose="xxx")` → `ChatResult(text, tool_calls, usage)`
  - `await llm.json(prompt, purpose="xxx", default=...)` → 解析后的 JSON
  - `await embed_texts([...])` → `list[np.ndarray]`（永远可用，失败自动退回离线嵌入）
- **每个 LLM 用途（purpose）都必须注册离线模拟输出**：`from app.providers.mock import register_mock`，`register_mock("purpose", lambda req: "<合法输出字符串>")`，保证在没有 API Key 时整个系统可以跑通、测试可以通过。模拟输出应基于输入做简单启发式（关键词、截取），而不是写死。
- 异步：涉及 LLM / 嵌入的函数为 `async def`；纯数据库函数为普通 `def`。
- 提示词用中文，放在模块内常量中。
- 每个 API 模块 `app/api/<name>.py` 暴露 `router = APIRouter(prefix="/api/<name>", tags=[...])`，`main.py` 会自动加载。
- 测试放 `tests/test_<模块>.py`，使用 `conftest.py` 中的自动隔离环境（临时 KW_DATA / KW_VAULT）与 `client` 夹具（FastAPI TestClient）。异步函数在测试中用 `asyncio.run(...)` 调用。
- 返回给前端的对象尽量是普通 dict（JSON 字段已解码）。

## 1. 笔记库内核 `app/vault/`（Obsidian 兼容）

文件：`app/vault/parser.py`、`app/vault/store.py`、`app/api/notes.py`、`tests/test_vault.py`

`parser.py`
- `parse_markdown(text: str, path: str = "") -> dict`：返回 `{frontmatter: dict, body: str, title: str, tags: list[str], aliases: list[str], headings: list[{level, text, line}], links: list[{target, anchor, alias, kind: "link"|"embed", line}], blocks: dict[block_id, text]}`。支持：YAML frontmatter（自己实现简单 YAML 子集解析：标量、列表 `- x` 与 `[a, b]`、嵌套一层字典、引号字符串）、`[[目标]]`、`[[目标#标题|别名]]`、`[[目标^块id]]`、`![[嵌入]]`、`#标签`（含 `#a/b`，排除代码块与 URL 内）、frontmatter 中的 `tags`/`aliases`、行尾 `^block-id`。title 优先 frontmatter.title，其次文件名。
- `dump_frontmatter(fm: dict) -> str`、`render_note(frontmatter: dict, body: str) -> str`。

`store.py`（路径一律为相对 vault 根的 POSIX 路径，如 `数学/傅里叶级数.md`）
- 常量：`INBOX = "_inbox"`、`MEMORIES = "_memories"`
- `on_startup()`：首次全量索引
- `scan(full: bool = False) -> dict`：按 mtime/hash 增量更新 `notes / note_links / notes_fts`，删除已不存在的文件索引；返回 `{added, updated, removed}`
- `read_note(path) -> dict | None`：`{path, title, content, frontmatter, body, tags, aliases, headings, links, mtime}`
- `write_note(path, content: str | None = None, *, frontmatter: dict | None = None, body: str | None = None, origin: str = "user") -> dict`：写文件并立即重建该文件索引（含 frontmatter 里的 status/mastery/origin），返回 read_note 结果；自动创建目录
- `create_note(title, body="", folder="", frontmatter=None, origin="user") -> dict`：文件名去非法字符，重名自动加序号
- `update_frontmatter(path, changes: dict) -> dict`（值为 None 表示删除该键）
- `append_to_note(path, text) -> dict`
- `delete_note(path) -> None`、`rename_note(old, new) -> dict`（同时更新全库中指向它的 `[[...]]` 链接）
- `list_notes(folder: str | None = None) -> list[dict]`（path,title,tags,status,mastery,mtime）、`tree() -> list`（嵌套 `{name, path, type: "folder"|"file", children}`）
- `resolve_link(target: str, from_path: str = "") -> str | None`：Obsidian 规则——完整路径 > 文件名（不含扩展名，大小写不敏感）> aliases；同名时取路径最短者
- `backlinks(path) -> list[{src, title, line, context}]`；`unlinked_mentions(path) -> list[{src, title, context}]`；`outlinks(path)`
- `search(query, limit=20) -> list[{path, title, snippet, score}]`（FTS5 trigram；查询短于 3 字符时退回 LIKE）
- `async semantic_search(query, k=10) -> list[{path, title, snippet, score}]`（按需为 note_embeddings 增量补嵌入）
- `async hybrid_search(query, k=10) -> list[...]`（RRF 融合）
- `list_canvases() -> list[str]`、`read_canvas(path) -> dict`、`write_canvas(path, data: dict)`（JSON Canvas 规范）
- 写入 vault 外的路径必须拒绝（防目录穿越）

`api/notes.py`：`GET /api/notes/tree`、`GET /api/notes/list?folder=`、`GET /api/notes/read?path=`、`PUT /api/notes/write {path, content}`、`POST /api/notes/create {title, body, folder, frontmatter}`、`DELETE /api/notes?path=`、`POST /api/notes/rename {old, new}`、`PATCH /api/notes/frontmatter {path, changes}`、`GET /api/notes/backlinks?path=`（含 backlinks 与 unlinked）、`GET /api/notes/search?q=&mode=fts|semantic|hybrid`、`POST /api/notes/reindex`、`GET/PUT /api/notes/canvas`。

## 2. 知识库 RAG `app/rag/`

文件：`app/rag/ingest.py`、`app/rag/kb.py`、`app/rag/verify.py`、`app/api/kb.py`、`tests/test_rag.py`

- `ingest.extract_text(filename: str, data: bytes) -> list[{text, page}]`：支持 .md .txt .html（去标签）.pdf（pypdf，按页）.docx（zipfile 解析 word/document.xml）.csv .json
- `kb.create_kb(name, description="", allow_cloud=True, contextual=False, chunk_size=600) -> dict`、`list_kbs()`（含文档数/块数）、`get_kb(id)`、`update_kb(id, fields)`、`delete_kb(id)`（级联删除文档、块、fts）
- `async kb.add_document(kb_id, title, *, text: str | None = None, filename: str | None = None, data: bytes | None = None, source: str = "") -> dict`：抽取 → `chunk_text` → 若 kb.contextual 则对每块用 LLM 生成"该块在全文中的上下文"一句话前缀（Anthropic Contextual Retrieval，purpose=`contextualize`，task `filter`）→ 嵌入（嵌入文本 = context + text）→ 写 chunks 与 chunks_fts
- `kb.list_documents(kb_id)`、`kb.delete_document(doc_id)`、`kb.get_chunk(chunk_id)`
- `async kb.search(query, kb_ids: list[str] | None = None, k=8, *, include_notes=False, rerank=False) -> list[{id, kb_id, kb_name, doc_id, title, text, page, score, source_type: "kb"|"note", path?}]`：BM25（fts5 `bm25()`）+ 向量 top-k → RRF；`include_notes=True` 时并入 `vault.store.hybrid_search` 结果；`rerank=True` 时用 LLM（purpose=`rerank`，task `filter`）对前 20 条打分重排
- `async verify.verify_answer(answer: str, sources: list[dict]) -> dict`：拆分断言并逐条核对（purpose=`verify`，task `verify`）→ `{claims: [{text, supported: bool, source_index: int|None, note}], supported_ratio: float}`
- `verify.citation_check(answer, n_sources) -> dict`：纯规则检查 `[n]` 引用是否越界/缺失
- `api/kb.py`：`GET/POST /api/kb`、`PUT/DELETE /api/kb/{id}`、`GET /api/kb/{id}/documents`、`POST /api/kb/{id}/documents`（multipart 文件上传，或 JSON `{title, text}`）、`DELETE /api/kb/documents/{doc_id}`、`POST /api/kb/search {query, kb_ids, k, include_notes, rerank}`、`POST /api/kb/verify {answer, sources}`

## 3. 知识网 `app/graph/`

文件：`app/graph/graph.py`、`app/graph/pyramid.py`、`app/api/graph.py`、`tests/test_graph.py`

关系类型 `LINK_TYPES = ["prereq","extend","similar","contrast","apply","cross","idea","part"]`；状态 `new learning review mastered idea`。

- `get_concept(id)`、`find_concept(name, subject=None)`（名称或别名，大小写不敏感）、`list_concepts(subject=None, status=None)`
- `async upsert_concept(name, subject=None, summary=None, *, kind="concept", aliases=None, note_path=None, status=None) -> dict`：去重——同名/别名命中则合并；否则若嵌入相似度 ≥ 0.92 且同学科，视为同一概念并把 name 加入 aliases；新建时计算 embedding
- `update_concept(id, fields)`、`delete_concept(id)`、`merge_concepts(keep_id, drop_id)`
- `add_link(src, dst, type, reason="", confirmed=False, origin="ai", confidence=0.5) -> dict`（同 src/dst/type 已存在则更新）、`confirm_link(id, ok: bool)`（拒绝=删除）、`list_links(concept_id=None, confirmed=None)`、`invalidate_link(id)`（设置 valid_to，时序语义）
- `neighbors(concept_id, types=None, hops=1) -> list[{concept, link, hops}]`
- `ppr(seed_ids: list[str], k=15, alpha=0.15, weights: dict|None=None) -> list[(concept_id, score)]`：个性化 PageRank（numpy 幂迭代），边权按类型（prereq/similar 高、idea 中）× confirmed（未确认 0.5）× 掌握度调节
- `subgraph(seed_ids, k=15) -> {nodes, links}`、`serialize_compact(sub) -> str`：紧凑格式（见《记忆与上下文方案》§4.4：`#已掌握 …` `#学习中 名(0.4)` `#薄弱 …` `#关系 A→前置→B | C~相似~D`）
- `learning_path(target_id) -> list[concept_id]`：沿 prereq/extend 反向回溯到已掌握节点，再拓扑排序
- `zpd(topic_ids, hops=1) -> list[concept_id]`：最近发展区白名单（前置均已掌握 或 本身已学，且距主题 ≤ hops）
- `communities() -> dict[community_id, list[concept_id]]`（标签传播，确定性种子）
- `insights(limit=5) -> list[{a, b, reason, kind}]`：跨学科相似/思想节点连接发现（基于 embedding 相似 + 不同学科 + 未连接）
- `export_graph() -> {nodes:[{id,name,subject,kind,status,mastery,importance,summary}], links:[{id,src,dst,type,confirmed,reason}], subjects:[{name,count,mastery}]}`
- `set_mastery(concept_id, mastery: float, status: str | None = None)`：status 自动推导（≥0.8 mastered，>0 learning）
- `pyramid.py`：`async build_pyramid(force=False) -> dict`：L1 概念卡（≤80 tokens，purpose=`concept_card`）、L2 社区摘要（purpose=`community_summary`）、L3 学科摘要（purpose=`subject_summary`），写入 `summaries` 表，按 members/summary 的 hash 增量更新；`get_summaries(level=None) -> list`；`async summaries_for(query, budget_tokens) -> list[{level, key, title, text}]`：按问题宽窄选层级（嵌入相似度 + 预算）
- `api/graph.py`：`GET /api/graph`（export）、`GET/POST /api/graph/concepts`、`PUT/DELETE /api/graph/concepts/{id}`、`POST /api/graph/concepts/merge`、`POST /api/graph/links`、`PUT /api/graph/links/{id}/confirm {ok}`、`DELETE /api/graph/links/{id}`、`GET /api/graph/path?target=`、`GET /api/graph/neighbors?id=&hops=`、`GET /api/graph/insights`、`POST /api/graph/pyramid/build`、`GET /api/graph/summaries`

## 4. 学习引擎 `app/learn/`

文件：`app/learn/fsrs.py`、`app/learn/learner.py`、`app/learn/exercises.py`、`app/learn/planner.py`、`app/api/learn.py`、`tests/test_learn.py`

- `fsrs.py`：FSRS-4.5 默认参数实现。`new_card(kind, ref_id, front="", back="") -> dict`（写 review_cards）、`review(card_id, rating: 1|2|3|4, now: datetime | None = None) -> dict`（更新 stability/difficulty/due/state，写 review_logs）、`due_cards(now=None, kind=None, limit=50) -> list`、`retrievability(card, now) -> float`
- `learner.py`：
  - `get_profile() -> dict` / `update_profile(changes)`：`{name, goal, abilities: {学科: θ0-1}, prefs: {order, way, form, pace, length}, strengths, weaknesses, daily_minutes}`（存 learner 表，有默认值）
  - `teaching_instruction(subject=None) -> str`：≤150 tokens 的紧凑教学指令（格式见《自适应教学方案》§3.4），融合 prefs + 能力 + bandit 当前最优策略
  - `record_signal(kind, concept_id=None, value=None, subject=None)`：kind ∈ `quiz_correct quiz_wrong lost easy recall_good recall_bad`，更新概念掌握度（调用 `app.graph.graph.set_mastery`）与学科能力
  - bandit：`STRATEGIES`（至少 6 个教学策略组合）、`choose_strategy(subject) -> str`（Thompson 采样）、`update_strategy(subject, strategy, reward: float 0-1)`、`bandit_stats(subject=None) -> list`
  - `adapt_state(signals: list[str]) -> dict`：根据最近信号给出 `{pace, depth, analogy, visual, label}`（供讲解调节）
- `exercises.py`：
  - 题集/题目 CRUD：`create_set(name, source="custom", description="")`、`list_sets()`、`delete_set(id)`、`add_question(set_id, stem, qtype="short", options=None, answer="", explanation="", concepts=None, difficulty=0.5, source="", source_url="")`、`list_questions(set_id=None, concept=None)`、`get_question(id)`、`update_question`、`delete_question`
  - `import_questions(set_id, text: str, fmt: "markdown"|"json"|"csv") -> int`（markdown：以 `## ` 或数字编号分题，`答案:` / `解析:` 行识别）
  - `async generate_questions(concept: str, n=5, difficulty=0.5, set_id=None) -> list`（purpose=`gen_questions`，task `quiz`；数值答案用 sympy 校验后 verified=1）
  - `async search_classic(concept: str, n=8) -> dict`：若设置了 `tavily_api_key`（读取方式：`from app.api.system import secret_setting; secret_setting("tavily_api_key")`）则调用 Tavily 搜索并让 LLM 从结果中抽取题目（保存 source_url）；否则让 LLM 回忆经典题并标 `verified=0, source="AI 回忆（未联网核验）"`；返回 `{set, questions, log: [str]}`
  - `async grade(question_id, answer: str, session_id=None) -> dict`：选择/填空/数值题规则判分（sympy 等价判断）；简答/证明用 LLM 判分（purpose=`grade`）；答错时 LLM 错因归类（purpose=`wrong_cause`，取值 `概念不清 方法不会 计算失误 审题错误 粗心`）并写入 wrong_book、为其建 FSRS 卡；答对且在错题本中则 streak+1，连续 3 次毕业；写 attempts；调用 `learner.record_signal`
  - `wrong_book(cause=None, include_graduated=False) -> list`、`async analyze_wrong(question_id) -> dict`（错因分析 + 正确思路 + 一道变式题，purpose=`wrong_analysis`）
  - `pick_interleave(concept_ids: list[str], k=2) -> list[{question, reason, relation}]`：从错题本中挑与当前概念存在 前置/相似/对比 关系（用 `app.graph.graph.neighbors`）或同概念的题，按 相关性×到期×错误次数 排序
- `planner.py`：goals CRUD（`create_goal / list_goals / update_goal / delete_goal`）、`daily_plan(date: str | None = None, regenerate=False) -> dict`：确定性算法编排 `{date, total_minutes, blocks: [{kind: new|review|wrong|practice, title, detail, minutes, refs}], progress, due_counts}`（缓存到 plans 表）、`complete_block(date, index)`、`recommendations() -> list`（补短板：学习中概念的未掌握前置；新关联：graph.insights；停车场条目）、`weekly_report() -> dict`
- 停车场：`add_parking(name, reason="", session_id=None)`、`list_parking(done=False)`、`done_parking(id)`（放在 planner.py）
- `api/learn.py`：`/api/learn/profile`（GET/PUT）、`/api/learn/instruction`、`/api/learn/bandit`、`/api/learn/cards/due`、`POST /api/learn/cards/{id}/review {rating}`、`/api/learn/sets`（CRUD）、`/api/learn/questions`（CRUD + `POST /import`）、`POST /api/learn/generate`、`POST /api/learn/search-classic`、`POST /api/learn/grade`、`GET /api/learn/wrong`、`POST /api/learn/wrong/{qid}/analyze`、`GET /api/learn/plan?date=`、`POST /api/learn/plan/complete`、`GET /api/learn/recommendations`、`GET /api/learn/report`、`/api/learn/goals`（CRUD）、`/api/learn/parking`（GET/POST/PUT done）

## 5. 记忆系统 `app/memory/`

文件：`app/memory/base.py`、`app/memory/strategies.py`、`app/memory/lab.py`、`app/api/memory.py`、`tests/test_memory.py`

`base.py`
```python
@dataclass
class LearningEvent:
    kind: str            # message | session_end | quiz | note_change | signal
    session_id: str | None = None
    role: str | None = None      # message 时：user / assistant
    content: str = ""
    data: dict = field(default_factory=dict)   # 如 {"concept": "...", "correct": True}
    ts: str = ""         # ISO 时间，默认 db.now()

@dataclass
class ContextPack:
    strategy: str
    text: str            # 可直接注入系统提示的记忆文本
    items: list[dict]    # [{kind, content, score, id}]，用于"记忆透视"
    tokens: int
    tools: list = field(default_factory=list)   # 该策略需要暴露给模型的 ToolSpec（如 V2 记忆工具、V3 自管理工具）

class MemoryStrategy:
    id: str; name: str; description: str
    async def ingest(self, ev: LearningEvent) -> None
    async def retrieve(self, query: str, budget: int = 1200, session_id: str | None = None) -> ContextPack
    async def consolidate(self) -> dict          # 离线整理
    def inspect(self) -> list[dict]              # 记忆透视（可编辑）
    def edit(self, item_id: str, content: str | None) -> None   # content=None 删除
    def clear(self) -> None
    async def call_tool(self, name: str, args: dict) -> str      # 处理本策略工具调用
```
- 存储统一用 `memory_items` 表（strategy 字段隔离），V2 的记忆文件存于 vault 的 `_memories/<策略无关>/`（使用 `app.vault.store.read_note / write_note / list_notes / delete_note`）。
- `strategies.py` 实现并注册 `STRATEGIES: dict[str, MemoryStrategy]`：
  - `v0` 滑动窗口（retrieve 返回空文本，仅说明"无长期记忆"）
  - `v1` ChatGPT 式：显式记忆（LLM 抽取"值得长期记住的事实"，purpose=`mem_extract`，task `memory`）+ 会话摘要检索（session_end 事件时 LLM 摘要，purpose=`mem_session_summary`）
  - `v2` Claude 式：记忆文件 + 工具 `memory`（command: view/create/str_replace/insert/delete/rename，path 限定 `_memories/`），retrieve 默认注入目录与 `learner_profile.md` 摘要
  - `v3` MemGPT/Letta 式：核心块 persona/learner/goal（各有字数上限）+ recall（消息检索）+ archival（嵌入检索）；工具 `core_memory_append / core_memory_replace / archival_insert / archival_search / recall_search`；consolidate=睡眠时整理
  - `v4` 时序知识图谱：LLM 把事件抽成三元组（purpose=`mem_triples`）写 memory_items（kind=triple，key="主体|关系|客体"，valid_from/valid_to），冲突时旧边失效；检索用嵌入相似 + 关联实体扩展
  - `v5` A-MEM 卡片盒：每条记忆为卡片（关键词、标签、上下文、links），新卡片入库时找相似旧卡片建链接并更新旧卡片上下文（purpose=`mem_card`、`mem_evolve`）
  - `v6` 混合式：核心画像（learner.get_profile + 记忆文件）+ 知识状态（graph.subgraph+serialize_compact）+ 情节（v1 式摘要检索）+ 错题（exercises.wrong_book）+ 工作记忆由 harness 负责；按预算分配
  - `get_strategy(id) -> MemoryStrategy`、`list_strategies() -> list[{id,name,description}]`
  - 所有 retrieve 必须遵守 budget（用 truncate_tokens）
- `lab.py`：
  - `async compare(question: str, a: str, b: str, session_id: str | None = None) -> dict`：分别 retrieve 后用 `llm_for("chat")` 作答，返回 `{a: {strategy, answer, context, tokens_in, latency_ms, cost}, b: {...}}`
  - `vote(question, a, b, winner: "a"|"b"|"tie")`、`scoreboard() -> list`
  - `async run_eval(strategies: list[str] | None = None, days: int = 30) -> dict`：内置"模拟学生"脚本（确定性事件序列：学习、犯错、改正、偏好），对每个策略：clear → 依次 ingest → 用探针问题（事实回忆 / 状态更新 / 关联推理 / 错题调用 / 偏好遵循 / 抗干扰）评分（关键词命中规则为主，可选 LLM 裁判），统计平均注入 tokens 与延迟；结果写 eval_runs
- `api/memory.py`：`GET /api/memory/strategies`、`GET /api/memory/{sid}/items`、`PUT /api/memory/{sid}/items/{item_id} {content}`、`DELETE /api/memory/{sid}/items/{item_id}`、`POST /api/memory/{sid}/clear`、`POST /api/memory/{sid}/consolidate`、`POST /api/memory/{sid}/retrieve {query, budget}`、`POST /api/memory/lab/compare {question, a, b}`、`POST /api/memory/lab/vote`、`GET /api/memory/lab/scoreboard`、`POST /api/memory/lab/eval {strategies}`、`GET /api/memory/lab/evals`

## 6. Harness（由集成者实现，供参考）

`app/harness/`：`tools.py`（工具注册与权限 auto/ask/deny）、`context.py`（上下文流水线：摘要→算法粗筛→AI 精筛→压缩→保底→预算分配；返回 ContextReport 供前端"知识包"展示）、`prompts.py`（人格 / 笔记风格模板 / 技能 / 斜杠命令）、`hooks.py`、`agent.py`（流式工具循环、上下文编辑、自动压缩、取消）、`session_end.py`（总结→概念抽取→关联建议→草稿→确认入库→掌握度/FSRS）、`seed.py`（内置数据）。`app/api/chat.py`、`app/api/harness.py`。
