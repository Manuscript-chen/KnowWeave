"""知识库管理、入库与混合检索。

入库流水线：抽取（ingest.extract_text）→ util.chunk_text 切块 →（可选）Contextual Retrieval
上下文前缀（purpose=`contextualize`，task `filter`）→ 嵌入（context + text）→ 写 chunks 与 chunks_fts。

检索：BM25（fts5 `bm25()`，trigram 分词）+ 向量 top-k → RRF 融合；
`include_notes=True` 并入 `app.vault.store.hybrid_search`；`rerank=True` 用 LLM（purpose=`rerank`，
task `filter`）对前 20 条打分重排。

隐私：知识库 `allow_cloud=False` 时，其内容不会发送给云端模型——上下文化跳过、嵌入改用本地离线嵌入、
重排对其片段使用本地启发式打分（本地 / 模拟模型不受限制）。
"""
from __future__ import annotations

import asyncio
import importlib
import inspect
import logging
import math
import re
from collections import Counter
from types import ModuleType
from typing import Any

import numpy as np

from .. import config, db
from ..errors import DomainValueError
from ..providers.base import ChatRequest
from ..providers.mock import DIM as MOCK_EMBED_DIM, mock_embed, register_mock
from ..providers.registry import is_cloud_model, llm_for, rerank_documents
from ..util import chunk_text, cosine, from_blob, rrf, to_blob, top_k_cosine, truncate_tokens
from . import ingest

log = logging.getLogger("kw.rag")

CHUNK_MIN = 100            # chunk_size 下限（token）
CHUNK_MAX = 4000           # chunk_size 上限（token）
RERANK_TOP = 20            # 参与 LLM 重排的候选条数
RRF_K = 60                 # RRF 常数
MAX_K = 50                 # 单次检索返回上限
EMBED_BATCH = 64           # 每批嵌入条数
CONTEXT_CONCURRENCY = 4    # 上下文化并发数
CONTEXT_DOC_TOKENS = 6000  # 上下文化时提供给模型的全文上限
NOTE_KB_NAME = "笔记库"
BACKFILL_SETTING_KEY = "embed_backfill_queue"

KB_FIELDS = ("name", "description", "allow_cloud", "contextual", "chunk_size", "meta")

# ------------------------------------------------------------------ 提示词
CONTEXT_SYSTEM = """你是文档检索上下文化助手（Anthropic Contextual Retrieval 范式）。下面是一份完整文档，之后用户会给出其中的一个片段。
请用一句简短准确的中文（不超过 65 字）定位该片段在全文中的所属章节、核心概念、适用前提或对象，
以便显著提升检索命中率。保留关键专业术语与符号名，只输出这一句话，不要复述片段原文。

文档标题：{title}
<document>
{document}
</document>"""

CONTEXT_USER = """<chunk>
{chunk}
</chunk>
请给出该片段的上下文定位说明（一句话）："""

RERANK_PROMPT = """你是多源学习资料检索重排器。请评估每个候选片段对回答问题的实际证据价值，打 0–10 分：
- 9–10：直接给出定义、定理、公式推导、边界前提或明确反例；
- 6–8：提供直接相关的对比、例题或关键背景；
- 3–5：仅弱相关或只提及概念名；
- 0–2：与问题无关。
注意：包含与问题冲突观点的片段同样具有高核查价值（应保留 ≥7 分以便指出偏差）。
只输出 JSON：{{"scores": [{{"index": 片段编号, "score": 分数}}]}}

问题：{query}

候选片段：
{passages}"""

_QUESTION_WORDS = re.compile(
    r"什么是|是什么|为什么|怎么样|怎么|如何|请问|哪些|结合我的笔记和教材|结合教材|结合我的笔记|根据史料|根据论文库|根据教材|根据我的笔记|"
    r"确认一下|说明|带来了|另外|顺便|讲讲|一下|到底|多少|有什么|干嘛|(?:吗|呢|吧|的|了|和|与|在|是)(?=$|[\s？?。！!，,、])"
)
_ZH_STOP_BIGRAMS = frozenset({
    "什么", "怎么", "如何", "请问", "一下", "另外", "顺便", "讲讲", "结合", "根据",
    "我的", "笔记", "教材", "资料", "到底", "多少", "带来", "说明", "确认", "关于",
    "可以", "没有", "为什么", "是不是", "这个", "那个", "以及", "还是", "或者", "因为",
})


# ------------------------------------------------------------------ 离线模拟输出
def _mock_contextualize(req: ChatRequest) -> str:
    """模拟上下文前缀：标题 + 片段中的首个标题或首句。"""
    sys_text = req.full_system()
    m = re.search(r"文档标题：(.*)", sys_text)
    title = (m.group(1).strip() if m else "") or "本文档"
    user = req.messages[-1].content if req.messages else ""
    cm = re.search(r"<chunk>\s*([\s\S]*?)\s*</chunk>", user or "")
    chunk = cm.group(1) if cm else (user or "")
    lead = ""
    for line in chunk.splitlines():
        line = line.strip()
        if line.startswith("#"):
            lead = line.lstrip("#").strip()
            break
    if not lead:
        first = re.split(r"[。！？!?\n]", chunk.strip(), maxsplit=1)[0]
        lead = first.strip()[:40]
    return f"本段选自《{title}》，主要讲述：{lead}。"


def _mock_rerank(req: ChatRequest) -> str:
    """模拟重排：按问题与片段的字面重合度打分。"""
    import json

    user = req.messages[-1].content if req.messages else ""
    m = re.search(r"问题：(.*?)\n\n候选片段：\n([\s\S]*)", user or "")
    if not m:
        return '{"scores": []}'
    query, passages = m.group(1), m.group(2)
    scores = [{"index": int(i), "score": local_rerank_score(query, txt)}
              for i, txt in re.findall(r"^\[(\d+)\] (.*)$", passages, re.M)]
    return json.dumps({"scores": scores}, ensure_ascii=False)


register_mock("contextualize", _mock_contextualize)
register_mock("rerank", _mock_rerank)


# ------------------------------------------------------------------ 内部工具
def _is_cloud(model: dict | None) -> bool:
    """模型是否为云端（统一委托给 providers.registry.is_cloud_model 单一真值）。"""
    return is_cloud_model(model)


def _placeholders(n: int) -> str:
    return ",".join("?" for _ in range(n))


def _kb_row(row: dict) -> dict:
    r = dict(row)
    r["allow_cloud"] = bool(r.get("allow_cloud"))
    r["contextual"] = bool(r.get("contextual"))
    r["chunk_size"] = int(r.get("chunk_size") or 600)
    r["meta"] = config.loads(r.get("meta"), {}) or {}
    r["doc_count"] = int(r.get("doc_count") or 0)
    r["chunk_count"] = int(r.get("chunk_count") or 0)
    return r


def _doc_row(row: dict) -> dict:
    r = dict(row)
    r["meta"] = config.loads(r.get("meta"), {}) or {}
    r["chunk_count"] = int(r.get("chunk_count") or 0)
    return r


def _validate_chunk_size(v: Any) -> int:
    try:
        size = int(v)
    except (TypeError, ValueError) as e:
        raise DomainValueError("ERR_KB_CHUNK_SIZE_NOT_INT") from e
    if not CHUNK_MIN <= size <= CHUNK_MAX:
        raise DomainValueError("ERR_KB_CHUNK_SIZE_RANGE", params={"min": CHUNK_MIN, "max": CHUNK_MAX})
    return size


def _validate_name(name: Any) -> str:
    if name is not None and not isinstance(name, str):
        raise DomainValueError("ERR_KB_NAME_NOT_STRING")
    name = (name or "").strip()
    if not name:
        raise DomainValueError("ERR_KB_NAME_EMPTY")
    if len(name) > 100:
        raise DomainValueError("ERR_KB_NAME_TOO_LONG", params={"max": 100})
    return name


_KB_SELECT = """SELECT k.*,
  (SELECT COUNT(*) FROM documents d WHERE d.kb_id = k.id) AS doc_count,
  (SELECT COUNT(*) FROM chunks c WHERE c.kb_id = k.id) AS chunk_count
FROM knowledge_bases k"""


# ------------------------------------------------------------------ 知识库 CRUD
def create_kb(name: str, description: str = "", allow_cloud: bool = True, contextual: bool = False,
              chunk_size: int = 600) -> dict:
    """新建知识库，返回 get_kb 结果。"""
    kb_id = db.new_id()
    db.insert("knowledge_bases", {
        "id": kb_id, "name": _validate_name(name), "description": str(description or ""),
        "allow_cloud": 1 if allow_cloud else 0, "contextual": 1 if contextual else 0,
        "chunk_size": _validate_chunk_size(chunk_size), "created": db.now(), "meta": config.dumps({}),
    })
    return get_kb(kb_id)  # type: ignore[return-value]


def list_kbs() -> list[dict]:
    """全部知识库（含 doc_count / chunk_count），按创建时间排序。"""
    return [_kb_row(r) for r in db.q(f"{_KB_SELECT} ORDER BY k.created, k.rowid")]


def get_kb(kb_id: str) -> dict | None:
    row = db.q1(f"{_KB_SELECT} WHERE k.id = ?", (kb_id,))
    return _kb_row(row) if row else None


def update_kb(kb_id: str, fields: dict) -> dict:
    """更新知识库可编辑字段（name / description / allow_cloud / contextual / chunk_size / meta）。

    未知字段被忽略；chunk_size 变更只影响之后入库的文档。
    """
    if not isinstance(fields, dict):
        raise DomainValueError("ERR_KB_FIELDS_NOT_DICT")
    if not get_kb(kb_id):
        raise DomainValueError("ERR_KB_NOT_FOUND", status_code=404, params={"kb_id": kb_id})
    changes: dict[str, Any] = {}
    for k, v in fields.items():
        if k not in KB_FIELDS or v is None:
            continue
        if k == "name":
            changes[k] = _validate_name(v)
        elif k == "description":
            changes[k] = str(v)
        elif k in ("allow_cloud", "contextual"):
            changes[k] = 1 if v else 0
        elif k == "chunk_size":
            changes[k] = _validate_chunk_size(v)
        elif k == "meta":
            if not isinstance(v, dict):
                raise DomainValueError("ERR_KB_META_NOT_DICT")
            changes[k] = config.dumps(v)
    db.update("knowledge_bases", "id", kb_id, changes)
    invalidate_router_cache()
    return get_kb(kb_id)  # type: ignore[return-value]


def delete_kb(kb_id: str) -> bool:
    """删除知识库并级联删除其文档、切块与全文索引。返回是否存在并已删除。"""
    with db.tx() as c:
        c.execute("DELETE FROM chunks_fts WHERE kb_id = ?", (kb_id,))
        c.execute("DELETE FROM chunks WHERE kb_id = ?", (kb_id,))
        c.execute("DELETE FROM documents WHERE kb_id = ?", (kb_id,))
        n = c.execute("DELETE FROM knowledge_bases WHERE id = ?", (kb_id,)).rowcount
    if n > 0:
        invalidate_router_cache()
    return n > 0


# ------------------------------------------------------------------ 文档 / 切块
_DOC_SELECT = """SELECT d.*, (SELECT COUNT(*) FROM chunks c WHERE c.doc_id = d.id) AS chunk_count
FROM documents d"""


def list_documents(kb_id: str) -> list[dict]:
    return [_doc_row(r) for r in db.q(f"{_DOC_SELECT} WHERE d.kb_id = ? ORDER BY d.added, d.rowid", (kb_id,))]


def get_document(doc_id: str) -> dict | None:
    row = db.q1(f"{_DOC_SELECT} WHERE d.id = ?", (doc_id,))
    return _doc_row(row) if row else None


def delete_document(doc_id: str) -> bool:
    """删除文档及其切块与全文索引。返回是否存在并已删除。"""
    with db.tx() as c:
        c.execute("DELETE FROM chunks_fts WHERE chunk_id IN (SELECT id FROM chunks WHERE doc_id = ?)", (doc_id,))
        c.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
        n = c.execute("DELETE FROM documents WHERE id = ?", (doc_id,)).rowcount
    return n > 0


def get_chunk(chunk_id: str) -> dict | None:
    """单个切块（不含嵌入向量），附带文档标题与知识库名称。"""
    row = db.q1("""SELECT c.id, c.kb_id, c.doc_id, c.ord, c.text, c.context, c.page, c.meta,
                          d.title AS title, d.source AS source, k.name AS kb_name
                   FROM chunks c LEFT JOIN documents d ON d.id = c.doc_id
                   LEFT JOIN knowledge_bases k ON k.id = c.kb_id WHERE c.id = ?""", (chunk_id,))
    if not row:
        return None
    row["meta"] = config.loads(row.get("meta"), {}) or {}
    return row


# ------------------------------------------------------------------ 入库
async def _contextualize(kb: dict, title: str, full_text: str, chunks: list[str]) -> tuple[list[str], str]:
    """为每个切块生成「在全文中的上下文」一句话前缀。返回 (contexts, 状态)。"""
    llm = llm_for("filter")
    if not kb["allow_cloud"] and _is_cloud(llm.model):
        return [""] * len(chunks), "skipped_no_cloud"
    system = CONTEXT_SYSTEM.format(title=title, document=truncate_tokens(full_text, CONTEXT_DOC_TOKENS))
    sem = asyncio.Semaphore(CONTEXT_CONCURRENCY)
    failures = 0

    async def one(chunk: str) -> str:
        nonlocal failures
        async with sem:
            try:
                res = await llm.complete(CONTEXT_USER.format(chunk=chunk), system=system,
                                         purpose="contextualize", temperature=0.0, max_tokens=160)
            except Exception as e:  # noqa: BLE001  单块失败不影响入库
                failures += 1
                log.warning("切块上下文化失败：%s", e)
                return ""
        line = next((ln.strip() for ln in (res.text or "").splitlines() if ln.strip()), "")
        return truncate_tokens(line, 120)

    contexts = list(await asyncio.gather(*(one(c) for c in chunks)))
    return contexts, ("partial" if failures else "ok")


def has_real_embed_model(*, allow_cloud: bool = True) -> bool:
    """判断当前是否配置了真实可用的嵌入模型（严禁把 mock 伪向量当作真实嵌入模型）。"""
    try:
        llm = llm_for("embed")
    except Exception:  # noqa: BLE001
        return False
    if llm is None:
        return False
    prov = str((llm.model or {}).get("provider") or "").strip().lower()
    if llm.id == "mock" or prov == "mock":
        return False
    if not allow_cloud and _is_cloud(llm.model):
        return False
    return True


def is_mock_embedding(vec: np.ndarray | None, text: str) -> bool:
    """检测存储的向量是否为历史残留的 256 维 mock_embed 伪随机哈希向量。"""
    if vec is None or len(vec) != MOCK_EMBED_DIM:
        return False
    expected = np.asarray(mock_embed(text or ""), dtype=np.float32)
    return float(cosine(vec, expected)) > 0.999


def _load_backfill_queue() -> dict[str, list[str]]:
    raw = db.get_setting(BACKFILL_SETTING_KEY)
    if not isinstance(raw, dict):
        return {"chunks": [], "notes": []}
    chunks = list(dict.fromkeys(str(x) for x in (raw.get("chunks") or []) if str(x).strip()))
    notes = list(dict.fromkeys(str(x) for x in (raw.get("notes") or []) if str(x).strip()))
    return {"chunks": chunks, "notes": notes}


def _save_backfill_queue(q: dict[str, list[str]]) -> None:
    db.set_setting(
        BACKFILL_SETTING_KEY,
        {
            "chunks": list(dict.fromkeys(str(x) for x in (q.get("chunks") or []) if str(x).strip())),
            "notes": list(dict.fromkeys(str(x) for x in (q.get("notes") or []) if str(x).strip())),
        },
    )


def enqueue_embed_backfill(*, chunk_ids: list[str] | None = None, note_paths: list[str] | None = None) -> int:
    """将待补算向量的切块 ID 或笔记路径加入持久化补算队列（零新增表，存 settings 表）。"""
    q = _load_backfill_queue()
    changed = False
    if chunk_ids:
        seen_c = set(q["chunks"])
        for cid in chunk_ids:
            s = str(cid or "").strip()
            if s and s not in seen_c:
                q["chunks"].append(s)
                seen_c.add(s)
                changed = True
    if note_paths:
        seen_n = set(q["notes"])
        for p in note_paths:
            s = str(p or "").strip()
            if s and s not in seen_n and not _is_isolated_vault_source(s):
                q["notes"].append(s)
                seen_n.add(s)
                changed = True
    if changed:
        _save_backfill_queue(q)
    return len(q["chunks"]) + len(q["notes"])


def _note_embed_text(title: str, body: str) -> str:
    """与 vault/store.py `_embed_text` 保持完全一致的笔记嵌入截断口径（默认 512 token）。"""
    store = _vault_store()
    fn = getattr(store, "_embed_text", None) if store else None
    if callable(fn):
        return str(fn(title, body))
    return truncate_tokens(f"{title or ''}\n{body or ''}".strip(), 512)


def _scan_mock_vectors() -> tuple[list[tuple[str, str]], list[str], list[str], list[str]]:
    """统一扫描库中残留的 mock_embed 伪向量：返回 ([(chunk_id, doc_id)], [note_path], [memory_item_id], [concept_id])。"""
    fake_chunks: list[tuple[str, str]] = []
    for r in db.q(
        "SELECT c.id, c.doc_id, c.text, c.context, c.embedding, d.meta AS doc_meta "
        "FROM chunks c LEFT JOIN documents d ON d.id = c.doc_id WHERE c.embedding IS NOT NULL"
    ):
        dmeta = config.loads(r.get("doc_meta"), {}) or {}
        is_fake = dmeta.get("embed") in ("local", "mock")
        if not is_fake:
            v = from_blob(r["embedding"])
            if v is not None and len(v) == MOCK_EMBED_DIM:
                txt = f"{r['context']}\n{r['text']}" if r.get("context") else (r.get("text") or "")
                is_fake = is_mock_embedding(v, txt)
        if is_fake:
            fake_chunks.append((r["id"], str(r.get("doc_id") or "")))

    fake_notes: list[str] = []
    fts_map = {r["path"]: r for r in db.q("SELECT path, title, body FROM notes_fts")}
    for r in db.q("SELECT path, embedding FROM note_embeddings WHERE embedding IS NOT NULL"):
        v = from_blob(r["embedding"])
        if v is None or len(v) != MOCK_EMBED_DIM:
            continue
        fr = fts_map.get(r["path"]) or {}
        title_s = fr.get("title") or ""
        body_s = fr.get("body") or ""
        raw_txt = f"{title_s}\n{body_s}".strip()
        cand_texts = dict.fromkeys([
            _note_embed_text(title_s, body_s),
            truncate_tokens(raw_txt, 512),
            truncate_tokens(raw_txt, 1500),
            raw_txt,
        ])
        if any(is_mock_embedding(v, ct) for ct in cand_texts if ct):
            fake_notes.append(r["path"])

    fake_mems: list[str] = []
    try:
        for r in db.q("SELECT id, content, embedding FROM memory_items WHERE embedding IS NOT NULL"):
            v = from_blob(r["embedding"])
            if v is not None and len(v) == MOCK_EMBED_DIM:
                if is_mock_embedding(v, str(r.get("content") or "")):
                    fake_mems.append(r["id"])
    except Exception:  # noqa: BLE001
        log.debug("Failed to scan memory_items for mock embeddings", exc_info=True)

    fake_concepts: list[str] = []
    try:
        for r in db.q("SELECT id, name, summary, embedding FROM concepts WHERE embedding IS NOT NULL"):
            v = from_blob(r["embedding"])
            if v is not None and len(v) == MOCK_EMBED_DIM:
                name_s = str(r.get("name") or "")
                summ_s = str(r.get("summary") or "")
                full_txt = f"{name_s}\n{summ_s}" if summ_s else name_s
                if is_mock_embedding(v, full_txt) or (summ_s and is_mock_embedding(v, name_s)):
                    fake_concepts.append(r["id"])
    except Exception:  # noqa: BLE001
        log.debug("Failed to scan concepts for mock embeddings", exc_info=True)

    return fake_chunks, fake_notes, fake_mems, fake_concepts


def embed_backfill_status() -> dict[str, Any]:
    """返回当前嵌入能力状态、待补算数量与库中残留伪向量计数。"""
    q = _load_backfill_queue()
    has_real = has_real_embed_model(allow_cloud=True)
    has_local = has_real_embed_model(allow_cloud=False)
    cloud_only_emb = has_real and not has_local

    pending_chunks = int((db.q1("SELECT COUNT(*) n FROM chunks WHERE embedding IS NULL") or {}).get("n") or 0)
    skipped_no_cloud_chunks = int(
        (
            db.q1(
                "SELECT COUNT(*) n FROM chunks c JOIN knowledge_bases k ON k.id = c.kb_id "
                "WHERE c.embedding IS NULL AND k.allow_cloud = 0"
            )
            or {}
        ).get("n")
        or 0
    )
    eligible_pending_chunks = max(0, pending_chunks - skipped_no_cloud_chunks) if cloud_only_emb else pending_chunks

    store = _vault_store()
    is_iso = getattr(store, "is_isolated_path", None) if store else None
    note_rows = db.q("SELECT path, hash FROM notes")
    valid_notes = {
        r["path"]: r["hash"]
        for r in note_rows
        if not (is_iso(r["path"]) if is_iso else _is_isolated_vault_source(r["path"]))
    }
    emb_map = {r["path"]: r["hash"] for r in db.q("SELECT path, hash FROM note_embeddings")}
    pending_notes = sum(1 for p, h in valid_notes.items() if emb_map.get(p) != h)

    fake_chunks, fake_notes, fake_mems, fake_concepts = _scan_mock_vectors()

    return {
        "has_real_embed": has_real,
        "has_local_embed": has_local,
        "pending_chunks": pending_chunks,
        "eligible_pending_chunks": eligible_pending_chunks,
        "skipped_no_cloud_chunks": skipped_no_cloud_chunks if cloud_only_emb else 0,
        "pending_notes": pending_notes,
        "queued_chunks": len(q["chunks"]),
        "queued_notes": len(q["notes"]),
        "total_pending": pending_chunks + pending_notes,
        "eligible_total_pending": eligible_pending_chunks + pending_notes,
        "mock_vectors_remaining": len(fake_chunks) + len(fake_notes) + len(fake_mems) + len(fake_concepts),
        "retrieval_mode": "hybrid" if has_real else "keyword_fts5",
    }


def cleanup_mock_embeddings() -> dict[str, int]:
    """自动扫描并清理历史残留的 mock_embed 伪向量（chunks / note_embeddings / memory_items / concepts），并转入待补算队列。"""
    fake_chunks, cleaned_notes, cleaned_mems, cleaned_concepts = _scan_mock_vectors()
    cleaned_cids = [cid for cid, _ in fake_chunks]
    touched_docs = {did for _, did in fake_chunks if did}

    if cleaned_cids or cleaned_notes or cleaned_mems or cleaned_concepts:
        with db.tx() as c:
            for cid in cleaned_cids:
                c.execute("UPDATE chunks SET embedding=NULL WHERE id=?", (cid,))
            for did in touched_docs:
                drow = c.execute("SELECT meta FROM documents WHERE id=?", (did,)).fetchone()
                if drow:
                    dm = config.loads(drow["meta"], {}) or {}
                    dm["embed"] = "keyword_only"
                    dm["dim"] = 0
                    c.execute("UPDATE documents SET meta=? WHERE id=?", (config.dumps(dm), did))
            for np_path in cleaned_notes:
                c.execute("DELETE FROM note_embeddings WHERE path=?", (np_path,))
            for mid in cleaned_mems:
                c.execute("UPDATE memory_items SET embedding=NULL WHERE id=?", (mid,))
            for concept_id in cleaned_concepts:
                c.execute("UPDATE concepts SET embedding=NULL WHERE id=?", (concept_id,))

    enqueue_embed_backfill(chunk_ids=cleaned_cids, note_paths=cleaned_notes)
    return {
        "chunks_cleaned": len(cleaned_cids),
        "notes_cleaned": len(cleaned_notes),
        "memory_cleaned": len(cleaned_mems),
        "concepts_cleaned": len(cleaned_concepts),
        "queued": len(cleaned_cids) + len(cleaned_notes),
    }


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

    # 2) 补算普通笔记（严格排除隔离路径，并与 store._embed_text 口径完全一致）
    remaining_cap = max(0, cap - processed_chunks)
    if remaining_cap > 0:
        store = _vault_store()
        is_iso = getattr(store, "is_isolated_path", None) if store else None
        hashes = {
            r["path"]: r["hash"]
            for r in db.q("SELECT path, hash FROM notes")
            if not (is_iso(r["path"]) if is_iso else _is_isolated_vault_source(r["path"]))
        }
        emb_map = {r["path"]: r["hash"] for r in db.q("SELECT path, hash FROM note_embeddings")}
        fts_map = {r["path"]: r for r in db.q("SELECT path, title, body FROM notes_fts") if r["path"] in hashes}
        stale_notes = [p for p, h in hashes.items() if p in fts_map and emb_map.get(p) != h]
        n_rank = {p: idx for idx, p in enumerate(q["notes"])}
        stale_notes.sort(key=lambda p: (0 if p in n_rank else 1, n_rank.get(p, 999999)))
        stale_notes = stale_notes[:remaining_cap]

        for i in range(0, len(stale_notes), EMBED_BATCH):
            batch = stale_notes[i:i + EMBED_BATCH]
            texts = [_note_embed_text(fts_map[p].get("title") or "", fts_map[p].get("body") or "") for p in batch]
            try:
                vecs = await llm.embed(texts)
                if not vecs or len(vecs) != len(batch):
                    errors += len(batch)
                    continue
                for p, v in zip(batch, vecs):
                    arr = np.asarray(v, dtype=np.float32)
                    db.insert(
                        "note_embeddings",
                        {"path": p, "hash": hashes[p], "embedding": to_blob(arr)},
                        replace=True,
                    )
                    done_notes.add(p)
                    processed_notes += 1
            except Exception as e:  # noqa: BLE001
                log.warning("笔记补算嵌入失败：%s", e)
                errors += len(batch)

    if done_cids or done_notes:
        q["chunks"] = [cid for cid in q["chunks"] if cid not in done_cids]
        q["notes"] = [p for p in q["notes"] if p not in done_notes]
        _save_backfill_queue(q)

    return {
        "ok": True,
        "processed_chunks": processed_chunks,
        "processed_notes": processed_notes,
        "skipped_no_cloud": skipped_no_cloud,
        "errors": errors,
        "status": embed_backfill_status(),
    }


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


async def add_document(kb_id: str, title: str, *, text: str | None = None, filename: str | None = None,
                       data: bytes | None = None, source: str = "") -> dict:
    """向知识库添加文档：抽取 → 切块 →（可选）上下文化 → 嵌入 → 写入 chunks / chunks_fts。

    传 `text` 直接入库；否则需同时提供 `filename` 与 `data`（按扩展名抽取）。返回文档 dict（含 chunk_count）。
    """
    kb = get_kb(kb_id)
    if not kb:
        raise DomainValueError("ERR_KB_NOT_FOUND", status_code=404, params={"kb_id": kb_id})
    if _is_isolated_vault_source(source) or _is_isolated_vault_source(filename):
        raise DomainValueError("ERR_PRIVATE_VAULT_ISOLATED", status_code=403)
    fname = ingest.safe_basename(filename)
    if _is_isolated_vault_source(fname):
        raise DomainValueError("ERR_PRIVATE_VAULT_ISOLATED", status_code=403)
    if text is not None:
        if not isinstance(text, str):
            raise DomainValueError("ERR_KB_TEXT_NOT_STRING")
        pages = [{"text": text.replace("\r\n", "\n"), "page": None}]
        mime = ingest.guess_mime(fname) if fname else "text/plain"
    else:
        if not fname or data is None:
            raise DomainValueError("ERR_KB_INPUT_REQUIRED")
        pages = ingest.extract_text(fname, data)
        mime = ingest.guess_mime(fname)
    pages = [p for p in pages if (p.get("text") or "").strip()]
    if not pages:
        raise DomainValueError("ERR_KB_NO_INDEXABLE_TEXT")

    full_text = "\n\n".join(p["text"] for p in pages)
    title = (title or "").strip() or ingest.title_from_filename(fname) or \
        full_text.strip().splitlines()[0].lstrip("# ").strip()[:60] or "未命名文档"
    title = title[:200]

    size = kb["chunk_size"]
    overlap = min(80, size // 5)
    pieces: list[tuple[int | None, str]] = []
    for p in pages:
        for c in chunk_text(p["text"], size=size, overlap=overlap):
            pieces.append((p.get("page"), c))
    if not pieces:
        raise DomainValueError("ERR_KB_CHUNKS_EMPTY")

    contexts = [""] * len(pieces)
    ctx_status = "off"
    if kb["contextual"]:
        contexts, ctx_status = await _contextualize(kb, title, full_text, [t for _, t in pieces])
    embed_inputs = [f"{ctx}\n{t}" if ctx else t for ctx, (_, t) in zip(contexts, pieces)]
    vecs, embed_mode = await _embed_for_kb(kb, embed_inputs)

    doc_id = db.new_id()
    first_vec = next((v for v in vecs if v is not None), None)
    meta = {"filename": fname or None, "pages": len({p.get("page") for p in pages}), "contextual": ctx_status,
            "embed": embed_mode, "dim": int(len(first_vec)) if first_vec is not None else 0}
    chunk_rows, fts_rows = [], []
    pending_cids: list[str] = []
    for i, ((page, txt), ctx, vec) in enumerate(zip(pieces, contexts, vecs)):
        cid = db.new_id()
        blob = to_blob(vec) if vec is not None else None
        if blob is None:
            pending_cids.append(cid)
        chunk_rows.append((cid, kb_id, doc_id, i, txt, ctx or None, page, blob, config.dumps({})))
        fts_rows.append((cid, kb_id, f"{ctx}\n{txt}" if ctx else txt))
    with db.tx() as c:
        c.execute("INSERT INTO documents (id, kb_id, title, source, mime, added, chars, meta) VALUES (?,?,?,?,?,?,?,?)",
                  (doc_id, kb_id, title, str(source or fname or ""), mime, db.now(), len(full_text),
                   config.dumps(meta)))
        c.executemany("INSERT INTO chunks (id, kb_id, doc_id, ord, text, context, page, embedding, meta) "
                      "VALUES (?,?,?,?,?,?,?,?,?)", chunk_rows)
        c.executemany("INSERT INTO chunks_fts (chunk_id, kb_id, text) VALUES (?,?,?)", fts_rows)
    if pending_cids:
        enqueue_embed_backfill(chunk_ids=pending_cids)
    return get_document(doc_id)  # type: ignore[return-value]


# ------------------------------------------------------------------ 检索
def _query_terms(query: str) -> tuple[list[str], list[str]]:
    """拆分查询：返回 (可用于 trigram FTS 的词/三元组, 不足 3 字符的短词)；保留 C++ / C# / .NET 与药名等专有名词。"""
    q = _QUESTION_WORDS.sub(" ", query)
    tri: list[str] = []
    short: list[str] = []
    for seg in re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]+|\.?[A-Za-z][A-Za-z0-9]*(?:[+#.][A-Za-z0-9+#]*)*|[0-9]+|[^\W_]+", q):
        if len(seg) < 3:
            short.append(seg)
        elif re.match(r"[\u3400-\u4dbf\u4e00-\u9fff]", seg):
            tri.extend(seg[i:i + 3] for i in range(len(seg) - 2))
        else:
            tri.append(seg)
    return list(dict.fromkeys(tri))[:40], list(dict.fromkeys(short))[:10]


def _like_search(terms: list[str], kb_ids: list[str], limit: int) -> list[str]:
    """短词（trigram 无法匹配）退回 LIKE 子串匹配，按命中词数与出现次数排序。"""
    if not terms:
        return []
    conds = " OR ".join("(text LIKE ? ESCAPE '\\' OR IFNULL(context, '') LIKE ? ESCAPE '\\')" for _ in terms)
    params: list[Any] = list(kb_ids)
    for t in terms:
        pat = "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        params += [pat, pat]
    rows = db.q(f"SELECT id, text, context FROM chunks WHERE kb_id IN ({_placeholders(len(kb_ids))}) "
                f"AND ({conds}) LIMIT 500", params)
    scored = []
    for r in rows:
        body = ((r.get("context") or "") + "\n" + (r.get("text") or "")).lower()
        hits = [body.count(t.lower()) for t in terms]
        scored.append((sum(1 for h in hits if h), sum(hits), r["id"]))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [s[2] for s in scored[:limit]]


def _bm25(query: str, kb_ids: list[str], limit: int) -> list[str]:
    """BM25 全文检索（fts5 bm25()，越小越相关），返回按相关度排序的 chunk id。"""
    if not kb_ids:
        return []
    tri, short = _query_terms(query)
    ids: list[str] = []
    if tri:
        match = " OR ".join('"' + t.replace('"', '""') + '"' for t in tri)
        try:
            rows = db.q(f"SELECT chunk_id FROM chunks_fts WHERE chunks_fts MATCH ? "
                        f"AND kb_id IN ({_placeholders(len(kb_ids))}) ORDER BY bm25(chunks_fts) LIMIT ?",
                        [match, *kb_ids, limit])
            ids = [r["chunk_id"] for r in rows]
        except Exception as e:  # noqa: BLE001  FTS 语法异常时退回 LIKE
            log.warning("FTS 查询失败，退回 LIKE：%s", e)
            short = short + tri
    if len(ids) < limit and (short or not tri):
        extra = _like_search(short or [query.strip()], kb_ids, limit)
        seen = set(ids)
        ids += [i for i in extra if i not in seen]
    return ids[:limit]


async def _vector(query: str, kb_ids: list[str], limit: int) -> list[str]:
    """向量检索：仅当配置了真实嵌入模型且存在真实向量时执行余弦 top-k，严禁使用 mock_embed 伪向量。"""
    if not kb_ids or not has_real_embed_model(allow_cloud=True):
        return []
    rows = db.q(f"SELECT id, kb_id, embedding FROM chunks WHERE kb_id IN ({_placeholders(len(kb_ids))}) "
                f"AND embedding IS NOT NULL", kb_ids)
    if not rows:
        return []
    llm = llm_for("embed")
    cloud_emb = _is_cloud(llm.model)
    if cloud_emb:
        allowed_kbs = {
            r["id"] for r in db.q(
                f"SELECT id, allow_cloud FROM knowledge_bases WHERE id IN ({_placeholders(len(kb_ids))})",
                kb_ids,
            ) if r.get("allow_cloud")
        }
        rows = [r for r in rows if r.get("kb_id") in allowed_kbs]
        if not rows:
            return []
    qvecs: dict[int, np.ndarray] = {}
    try:
        raw = await llm.embed([query])
        if not raw:
            return []
        qv = np.asarray(raw[0], dtype=np.float32)
        qvecs[len(qv)] = qv
    except Exception as e:  # noqa: BLE001
        log.warning("查询嵌入失败，跳过向量通道走本地关键词检索：%s", e)
        return []
    groups: dict[int, tuple[list[str], list[np.ndarray]]] = {}
    for r in rows:
        v = from_blob(r["embedding"])
        if v is None:
            continue
        ids, vs = groups.setdefault(len(v), ([], []))
        ids.append(r["id"])
        vs.append(v)
    hits: list[tuple[str, float]] = []
    for dim, (ids, vs) in groups.items():
        q = qvecs.get(dim)
        if q is None:
            continue
        for idx, sim in top_k_cosine(q, np.vstack(vs), limit):
            if sim > 0:
                hits.append((ids[idx], sim))
    hits.sort(key=lambda x: -x[1])
    return [h[0] for h in hits[:limit]]


def _load_chunks(ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    rows = db.q(f"""SELECT c.id, c.kb_id, c.doc_id, c.ord, c.text, c.context, c.page,
                           d.title AS title, d.source AS source, k.name AS kb_name
                    FROM chunks c LEFT JOIN documents d ON d.id = c.doc_id
                    LEFT JOIN knowledge_bases k ON k.id = c.kb_id
                    WHERE c.id IN ({_placeholders(len(ids))})""", ids)
    out = {}
    for r in rows:
        if _is_isolated_vault_source(r.get("source")):
            continue
        r["source_type"] = "kb"
        out[r["id"]] = r
    return out


def _vault_store() -> ModuleType | None:
    """延迟获取笔记库模块（其他并行模块，缺失时优雅降级）。"""
    try:
        return importlib.import_module("app.vault.store")
    except ImportError:
        return None
    except Exception as e:  # noqa: BLE001
        log.warning("加载笔记库模块失败：%s", e)
        return None


def _is_isolated_vault_source(source_or_path: str | None) -> bool:
    """判断知识库文档来源或文件名是否指向私密目录、内部目录或冲突副本。"""
    raw = str(source_or_path or "").strip()
    if not raw:
        return False
    rel = raw[6:] if raw.lower().startswith("vault:") else raw
    if not raw.lower().startswith("vault:") and re.match(r"^[a-zA-Z][a-zA-Z0-9+.\-]*://", raw):
        return False
    store = _vault_store()
    fn = getattr(store, "is_isolated_path", None) if store else None
    if fn is not None:
        return bool(fn(rel))
    low = rel.replace("\\", "/").lstrip("/").lower()
    return (
        ".conflict-" in low
        or low.startswith(("_private/", "_memories/", "_inbox/"))
        or "/_private/" in low
    )


async def _note_hits(query: str, n: int) -> list[dict]:
    """调用 vault.store.hybrid_search，把笔记结果转换为统一的检索结果格式。"""
    store = _vault_store()
    fn = getattr(store, "hybrid_search", None) if store else None
    if fn is None:
        return []
    try:
        res = fn(query, k=n)
        if inspect.isawaitable(res):
            res = await res
    except Exception as e:  # noqa: BLE001
        log.warning("笔记库检索失败：%s", e)
        return []
    out: list[dict] = []
    for h in res or []:
        path = (h or {}).get("path")
        if not path or _is_isolated_vault_source(path):
            continue
        title = h.get("title") or path.rsplit("/", 1)[-1].removesuffix(".md")
        out.append({"id": f"note:{path}", "kb_id": None, "kb_name": NOTE_KB_NAME, "doc_id": None,
                    "title": title, "text": h.get("snippet") or h.get("text") or "", "context": None,
                    "page": None, "source_type": "note", "path": path, "note_score": h.get("score")})
    return out


def local_rerank_score(query: str, text: str, *, title: str = "", context: str = "") -> float:
    """多信号离线重排分（0-10）：融合正文字面覆盖、标题/上下文命中、精确短语奖励与中英核心词命中率。"""
    q = (query or "").strip()
    body = text or ""
    if not q or not (body or title or context):
        return 0.0
    base_cov = ingest.overlap_ratio(q, body)
    meta_text = f"{title} {context}".strip()
    meta_cov = ingest.overlap_ratio(q, meta_text) if meta_text else 0.0

    # 提取去虚词后的中英核心词（对无空格中文长句切分 2-3 字实词片段，避免整句当单一词导致零命中）
    q_clean = _QUESTION_WORDS.sub(" ", q).strip().lower()
    raw_en = [t for t in re.findall(r"[a-z0-9_+#.-]{2,}", q_clean) if len(t) >= 2]
    raw_zh_segs = re.findall(r"[\u4e00-\u9fff]{2,}", q_clean)
    zh_terms: list[str] = []
    for seg in raw_zh_segs:
        if len(seg) <= 4:
            if seg not in _ZH_STOP_BIGRAMS:
                zh_terms.append(seg)
        if len(seg) >= 3:
            for i in range(len(seg) - 1):
                bg = seg[i:i + 2]
                if bg not in _ZH_STOP_BIGRAMS:
                    zh_terms.append(bg)
    terms = list(dict.fromkeys([*raw_en, *zh_terms]))
    body_low = body.lower()
    meta_low = meta_text.lower()
    term_hit_ratio = 0.0
    exact_phrase_bonus = 0.0
    if terms:
        hits = sum(1.0 if t in body_low else (0.85 if t in meta_low else 0.0) for t in terms)
        # 长问句中命中 >= 2 个核心实词即代表强相关，用有效分母防被冗余追问稀释
        eff_denom = max(1, min(len(terms), 6))
        term_hit_ratio = min(1.0, hits / eff_denom)
        if len(q_clean) >= 3 and (q_clean in body_low or q_clean in meta_low):
            exact_phrase_bonus = 0.16
        elif hits >= 2.0:
            exact_phrase_bonus = 0.12
        elif hits >= 1.0 and any(len(t) >= 3 and (t in body_low or t in meta_low) for t in raw_en):
            exact_phrase_bonus = 0.18

    blended = 0.35 * base_cov + 0.42 * term_hit_ratio + 0.23 * meta_cov + exact_phrase_bonus
    return round(min(10.0, max(0.0, 10.0 * blended)), 2)


async def _rerank(query: str, cands: list[dict], kbs: dict[str, dict]) -> list[dict]:
    """三级智能重排：
    1) 优先调用独立 Cross-Encoder Reranker API（routes["rerank"] 非 mock 且满足隐私策略）；
    2) 否则走 LLM 打分重排（routes["filter"]）；
    3) 禁止上云知识库（allow_cloud=False）遇云端模型或接口异常时，自动回退至多信号本地重排。
    """
    scores: dict[int, float] = {}
    used_reranker_api = False

    # 1) 优先尝试独立 Cross-Encoder Reranker API
    rerank_llm = llm_for("rerank")
    if rerank_llm.id != "mock" and rerank_llm.model.get("provider") != "mock":
        rerank_cloud = is_cloud_model(rerank_llm.model)
        sendable_rr = [
            i for i, c in enumerate(cands)
            if not (rerank_cloud and c.get("source_type") == "kb"
                    and not kbs.get(c.get("kb_id") or "", {}).get("allow_cloud", True))
        ]
        if sendable_rr:
            docs_payload = [
                re.sub(
                    r"\s+",
                    " ",
                    truncate_tokens(
                        (f"{cands[i].get('title') or ''}：" if cands[i].get("title") else "")
                        + (f"{cands[i].get('context') or ''} " if cands[i].get("context") else "")
                        + (cands[i].get("text") or ""),
                        380,
                    ),
                )
                for i in sendable_rr
            ]
            try:
                rr_res = await rerank_documents(query, docs_payload, top_n=len(docs_payload))
                if rr_res:
                    for item in rr_res:
                        local_idx = item["index"]
                        if 0 <= local_idx < len(sendable_rr):
                            scores[sendable_rr[local_idx]] = float(item["score"])
                    used_reranker_api = bool(scores)
            except Exception as e:  # noqa: BLE001
                log.warning("独立 Reranker API 失败，回退至 LLM / 本地重排：%s", e)

    # 2) 未配置独立 Reranker 或其失败时，走 filter LLM 打分重排
    if not used_reranker_api:
        llm = llm_for("filter")
        cloud = _is_cloud(llm.model)
        sendable = [i for i, c in enumerate(cands)
                    if not (cloud and c.get("source_type") == "kb"
                            and not kbs.get(c.get("kb_id") or "", {}).get("allow_cloud", True))]
        if sendable:
            passages = "\n".join(
                f"[{i}] " + re.sub(r"\s+", " ", truncate_tokens(
                    (f"{cands[i].get('title') or ''}：" if cands[i].get("title") else "") + (cands[i].get("text") or ""),
                    300)) for i in sendable)
            try:
                data = await llm.json(RERANK_PROMPT.format(query=query, passages=passages), purpose="rerank",
                                      default={})
            except Exception as e:  # noqa: BLE001
                log.warning("重排失败，使用本地启发式：%s", e)
                data = {}
            entries = data.get("scores") if isinstance(data, dict) else data
            allowed = set(sendable)
            for e in entries if isinstance(entries, list) else []:
                if not isinstance(e, dict):
                    continue
                try:
                    idx, sc = int(e.get("index")), float(e.get("score"))
                except (TypeError, ValueError):
                    continue
                if idx in allowed:
                    scores[idx] = max(0.0, min(10.0, sc))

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


# ------------------------------------------------------------------ 零 Token 级联多库路由引擎
# Stage 1 (sub-5ms): 信息量门控 + 丰富会话状态（Logic DAG / Seeds / Summary / 去噪历史）
#                    + BM25F/领域同义消歧 + 知识网 C++17 PPR 聚合（HippoRAG）+ 语料 IDF 稀疏路由
# Stage 2 (惰性触发): 仅在 search 模式或 Stage 1 置信度不足（如深正文冷门定理、全新自定义学科库）时
#                    才触发语料规模归一化 CRCS FTS5 正文验证；彻底废弃 mock_embed 假语义质心。
_DOMAIN_HINTS: list[tuple[tuple[str, ...], tuple[str, ...]]] = [
    (("高数", "微积分", "泰勒展开", "余项", "麦克劳林", "吉布斯现象", "傅里叶级数", "正交基", "换元积分"),
     ("高等数学与工程数学", "数学分析教材与讲义库")),
    (("线代", "若尔当标准型", "广义特征空间", "奇异值分解", "pca", "主成分分析"),
     ("高等代数与线性代数", "数学建模算法与最优化")),
    (("计网", "2msl", "三次握手", "四次挥手", "滑动窗口", "拥塞控制"),
     ("计算机系核心教材库",)),
    (("os", "银行家算法", "缺页中断", "页表", "tlb", "virtual memory", "paging", "deadlock", "进程调度", "调度算法"),
     ("操作系统与编译原理扩展库", "计算机系核心教材库")),
    (("计组", "五级流水线", "数据冒险", "伪共享", "mesi"),
     ("计算机组成原理与体系结构教材库",)),
    (("数模", "国赛", "拉格朗日乘子", "kkt", "熵权法", "topsis", "模拟退火"),
     ("数学建模算法与最优化库",)),
    (("red-black", "红黑树", "avl", "bst", "binary tree", "heap", "dijkstra", "shortest path"),
     ("数据结构专项教材库", "数据结构与核心算法知识库", "oi-wiki 算法精讲：图论")),
    (("bayes", "central limit theorem", "mle", "normal distribution", "markov"),
     ("概率论与数理统计教材库",)),
    (("normal subgroup", "normal subgroups", "sylow", "galois", "group theory", "principal ideal", "主理想整环", "唯一分解整环"),
     ("抽象代数与群论教材库",)),
    (("uart", "dma", "exti", "nvic", "gpio", "stm32", "rtos", "pwm", "spi", "i2c"),
     ("数字电路与嵌入式开发知识库", "英文嵌入式学习路线", "中文数字逻辑")),
    (("0-1背包", "0-1 背包", "背包", "区间dp", "区间 dp", "树形dp", "状态压缩", "状态转移方程", "dp"),
     ("oi-wiki 算法精讲：动态规划", "数据结构与核心算法")),
    (("热力学熵", "玻尔兹曼熵", "麦克斯韦", "薛定谔", "拉格朗日力学", "哈密顿力学"),
     ("物理系核心教材与四大力学库", "高中物理")),
    (("信息熵", "香农熵", "香农信息熵"),
     ("我的笔记知识库", "机器学习理论与现代密码学")),
    (("可变默认参数", "浅拷贝", "深拷贝", "生成器", "装饰器", "自由线程", "无gil", "gil"),
     ("c/c++、python 与 sql 实战", "计算机系核心教材库")),
    (("最左前缀", "复合索引", "间隙锁", "快照读", "幻读", "mvcc", "回表", "innodb", "b+树", "b+ 树"),
     ("数据库系统与sql教材库", "c/c++、python 与 sql 实战")),
    (("python", "think python", "pip", "切片", "列表推导", "装饰器", "生成器", "迭代器", "gil"),
     ("python", "c/c++、python", "think python", "open data structures python")),
    (("c++", "c语言", "指针", "引用", "raii", "stl", "虚函数", "rust", "所有权", "生命周期", "java", "jvm"),
     ("c/c++", "python 与 sql", "数据结构专项")),
    (("计算机科学", "计算机核心", "计科", "计算机基础", "存储程序", "抽象层次", "408"),
     ("计算机系核心", "组成原理与体系结构", "操作系统与编译原理", "数据结构专项", "数据库系统与sql")),
    (("计算机网络", "计网", "tcp", "udp", "http", "https", "socket", "ip协议", "路由", "拥塞控制", "time_wait", "dns", "arp", "三次握手", "四次挥手"),
     ("计算机系核心", "computer networks")),
    (("数据库", "mysql", "sql", "mvcc", "aries", "wal", "b+树", "b+tree", "2pl", "范式", "bcnf", "3nf", "事务", "锁", "索引", "查询优化", "innodb", "redis", "join", "回表", "覆盖索引"),
     ("数据库系统与sql", "c/c++、python 与 sql", "计算机系核心")),
    (("数据结构", "链表", "二叉树", "avl", "红黑树", "跳表", "线段树", "树状数组", "并查集", "堆排序", "快排", "归并排序", "哈希表", "单调栈", "单调队列", "摊还", "kmp", "trie", "b树"),
     ("数据结构专项", "数据结构与核心算法", "计算机系核心")),
    (("动态规划", "背包", "区间dp", "树形dp", "状压dp", "lis", "lcs", "贪心", "分治", "回溯", "二分查找", "tarjan", "dijkstra", "kruskal", "prim", "floyd", "spfa"),
     ("oi-wiki 算法精讲", "数据结构专项", "数据结构与核心算法", "计算机系核心")),
    (("离散数学", "命题逻辑", "谓词", "偏序", "哈斯", "hasse", "布尔代数", "cantor", "可数", "等价关系", "欧拉定理", "rsa", "同余", "数论", "证明之书"),
     ("离散数学专项", "oi-wiki 数学")),
    (("操作系统", "进程", "线程", "死锁", "虚拟内存", "页表", "tlb", "调度", "mlfq", "cfs", "信号量", "条件变量", "文件系统", "xv6", "ostep", "编译原理", "编译器", "解释器", "词法", "语法分析", "ast", "pratt", "lr(1)", "ll(1)", "左递归", "垃圾回收", "gc", "字节码"),
     ("操作系统与编译原理", "计算机系核心")),
    (("组成原理", "计组", "体系结构", "流水线", "冒险", "前递", "cache", "mesi", "risc-v", "riscv", "汇编", "补码", "ieee 754", "dma", "中断", "alu", "总线"),
     ("组成原理与体系结构", "数字逻辑", "数字电路")),
    (("计算理论", "形式语言", "自动机", "dfa", "nfa", "cfg", "pda", "图灵机", "停机问题", "rice", "np完全", "np-complete", "sat", "归约", "泵引理", "chomsky"),
     ("计算理论与形式语言",)),
    (("机器学习", "深度学习", "神经网络", "transformer", "注意力", "cnn", "rnn", "lstm", "vc维", "pac", "核方法", "svm", "反向传播", "动手学深度学习", "d2l", "密码学", "aes", "ind-cpa", "diffie-hellman", "ecc", "tls", "sha-256", "数字签名", "加密"),
     ("机器学习理论与现代密码学", "数学建模算法与最优化")),
    (("实变函数", "实变", "泛函分析", "泛函", "测度论", "测度", "lebesgue", "勒贝格", "fatou", "控制收敛", "banach", "hilbert", "hahn-banach", "闭图像", "开映射", "一致有界", "弱收敛", "紧算子", "riesz", "cantor集", "vitali"),
     ("实变函数与泛函分析",)),
    (("抽象代数", "近世代数", "群论", "正规子群", "商群", "sylow", "lagrange", "burnside", "群作用", "环论", "理想", "pid", "ufd", "galois", "伽罗瓦", "域扩张", "有限域"),
     ("抽象代数与群论",)),
    (("图论", "组合数学", "欧拉回路", "哈密顿", "平面图", "kuratowski", "hall", "konig", "最大流", "最小割", "menger", "ramsey", "turan", "mantel", "着色", "五色定理", "cayley", "prufer", "生成函数", "catalan", "错排", "polya"),
     ("图论与组合数学", "oi-wiki 算法精讲：图论")),
    (("数学分析", "微积分", "确界", "柯西", "cauchy", "一致收敛", "一致连续", "dini", "stolz", "泰勒", "中值定理", "darboux", "隐函数", "stokes", "格林公式", "散度定理", "傅里叶", "反常积分", "重积分"),
     ("数学分析教材与讲义库", "高等数学与工程数学")),
    (("高等代数", "线性代数", "线代", "矩阵", "行列式", "特征值", "jordan", "若尔当", "极小多项式", "谱定理", "正定", "二次型", "svd", "奇异值", "正交", "最小二乘", "子空间", "相似", "合同", "sylvester"),
     ("高等代数与线性代数", "oi-wiki 数学")),
    (("复变函数", "复变", "全纯", "解析函数", "留数", "laurent", "rouche", "保角", "常微分方程", "偏微分方程", "微分方程", "ode", "pde", "picard", "lyapunov", "热传导", "波动方程", "laplace", "格林函数", "sturm-liouville"),
     ("复变函数与微分方程",)),
    (("概率论", "数理统计", "概率", "统计", "期望", "方差", "正态分布", "泊松", "贝叶斯", "bayes", "大数定律", "中心极限定理", "clt", "极大似然", "mle", "假设检验", "卡方", "马尔可夫", "markov", "chernoff", "hoeffding", "cramer-rao"),
     ("概率论与数理统计",)),
    (("拓扑学", "点集拓扑", "代数拓扑", "拓扑", "同胚", "紧致", "连通", "hausdorff", "tychonoff", "urysohn", "基本群", "同伦", "覆叠", "微分几何", "流形", "曲率", "frenet", "gauss-bonnet", "绝妙定理", "测地线"),
     ("拓扑学与微分几何",)),
    (("数值分析", "计算方法", "插值", "龙格", "runge", "样条", "数值积分", "高斯求积", "牛顿法", "共轭梯度", "条件数", "runge-kutta", "cholesky", "qr分解", "浮点误差"),
     ("数值分析与计算方法",)),
    (("数学建模", "数模", "凸优化", "最优化", "kkt", "拉格朗日对偶", "slater", "线性规划", "整数规划", "单纯形", "分支定界", "ahp", "层次分析", "熵权", "topsis", "模拟退火", "遗传算法", "时间序列", "arima", "sir", "pareto", "lasso"),
     ("数学建模算法与最优化",)),
    (("物理", "力学", "理论力学", "电动力学", "热力学", "统计物理", "量子力学", "拉格朗日", "哈密顿", "诺特", "麦克斯韦", "电磁", "配分函数", "系综", "薛定谔", "不确定性", "波函数", "微扰", "相对论"),
     ("物理系核心教材", "高中物理")),
    (("嵌入式", "stm32", "verilog", "fpga", "数字逻辑", "数字电路", "逻辑门", "触发器", "计数器", "卡诺图", "i2c", "spi", "uart", "pwm", "adc"),
     ("数字电路与嵌入式", "中文数字逻辑", "英文嵌入式", "kuphaldt")),
]

# 续聊 / 回指 / 纯寒暄短句门控：命中时在自动推荐模式下自动继承当前会话主题，绝不拿口语搜正文
_CONTINUATION_RE = re.compile(
    r"^(?:我们)?(?:继续|接着讲|接着说|下一步|下一节|下一个|往下讲|展开讲讲|再讲讲|再讲细一点|讲细一点|讲慢一点|慢一点|"
    r"举个例子|举个反例|给个例子|再举个例子|为什么|为什么呢|怎么理解|没听懂|不太懂|还是不懂|不懂|卡住了|"
    r"好的|好哒|好吧|行|明白|明白了|懂了|收到|嗯|嗯嗯|哦|谢谢|感谢|辛苦了|可以|没问题|对|是的|没错|"
    r"你好|您好|嗨|哈喽|早上好|下午好|晚上好|在吗|测试|test|hi|hello|hey|ok|okay|yes|no|continue|next|"
    r"再给我出一题|出一道题|来道题|做题|刷题|考考我|现在呢|然后呢|还有吗|还有呢|总结一下|复盘一下|换个方式讲|"
    r"这里为什么报错|哪里错了|帮我看看|帮我改改|怎么改|怎么写|好的，?继续吧|没听懂，?慢一点|哈哈+)"
    r"[!！。.,，?？~～\s]*$",
    re.I,
)

_ENG_REC_STOPWORDS = {
    "the", "and", "or", "not", "near", "for", "with", "from", "what", "how", "why", "who", "when", "where",
    "this", "that", "these", "those", "are", "was", "were", "been", "being", "have", "has", "had", "does",
    "did", "can", "could", "will", "would", "should", "may", "might", "must", "into", "onto", "over", "under",
    "about", "between", "through", "using", "based", "open", "book", "notes", "edition", "vol", "part", "chapter",
    "introduction", "fundamentals", "principles", "guide", "course", "lecture", "lectures", "problem", "problems",
    "file", "line", "return", "print", "self", "none", "true", "false", "else", "elif", "while", "break",
    "continue", "class", "error", "traceback", "most", "recent", "call", "last", "main", "test", "hello", "world",
    "item", "list", "dict", "data", "value", "name", "type", "code", "void", "int", "char", "float", "double",
    "bool", "const", "auto", "public", "private", "select", "table", "explain", "work", "configure", "first",
    "second", "third", "basic", "basics", "modern", "applied", "elementary", "advanced", "complete", "short",
    "study", "learn", "learning", "text", "pages", "pdf", "md", "txt", "theorem", "theorems", "lemma",
    "method", "methods", "example", "examples", "question", "answer", "please", "help", "show", "give",
    "difference", "compare", "rebalancing", "miss", "interrupt", "equation",
}

_REC_STOP_TERMS = _ENG_REC_STOPWORDS | {
    "定理", "原理", "概念", "基础", "核心", "证明", "方法", "问题", "区别", "什么", "如何", "怎么",
    "推导", "讲解", "分析", "系统", "结构", "理论", "应用", "学习", "课程", "教材", "知识", "资料",
    "帮我", "一下", "这个", "那个", "哪些", "为什么", "是否", "可以", "关于", "搜索", "内容", "范围",
    "请问", "讲讲", "介绍", "出发", "掌握", "前置", "循序渐进", "理解", "总结", "入门", "专题", "精讲",
    "讲义", "笔记", "教程", "实战", "全书", "经典", "开源", "专项", "扩展", "教材库", "知识库", "资料库",
    "计算", "技术", "科学", "设计", "工程", "模型", "实现", "处理", "管理", "使用", "进行", "通过",
    "我们", "你们", "他们", "继续", "我们继续", "接着", "下一步", "下一节", "例子", "反例", "展开",
    "细一点", "慢一点", "快一点", "听懂", "没听懂", "明白", "知道", "看看", "桌面", "文件", "现在",
    "今天", "明天", "昨天", "中午", "天气", "不错", "你好", "谢谢", "好的", "报错", "出错", "代码",
    "函数", "变量", "联系", "意思", "作用", "意义", "步骤", "过程", "结果", "简单", "复杂", "容易",
    "困难", "详细", "深入", "直观", "具体", "实际", "常用", "常见", "基本", "完整", "主要", "重要",
    "关键", "相关", "对应", "不同", "相同", "如果", "但是", "因为", "所以", "或者", "以及", "并且",
    "然后", "而且", "就是", "还是", "已经", "正在", "需要", "应该", "希望", "这里", "那里", "刚才",
    "之前", "之后", "上面", "下面", "里面", "外面", "一点", "一些", "一个", "两个", "几个", "一种",
    "怎样", "哪里", "多少", "请帮", "请你", "给我", "带我", "教我", "告诉", "解释", "说明", "演示",
    "模拟", "比较", "对比", "求解", "验证", "检查", "修改", "优化", "调试", "运行", "查询", "查看",
    "阅读", "精读", "梳理", "整理", "回顾", "复习", "巩固", "练习", "出题", "顺便", "问下", "讨论",
    "聊聊", "说说", "谈谈", "想想", "哈哈", "哈哈哈", "好听", "起名", "询问", "可搜索", "牛肉面",
    "红烧肉", "角度", "同构", "导致", "发生", "影响", "机制", "特性", "特点", "条件", "性质", "公式",
    "方程", "算法", "思想",
}

_BOILERPLATE_STRIP_RE = re.compile(
    r"(?:从我已经掌握的前置概念出发|带我循序渐进理解|请从底层数学与结构同构的角度|为我深度串讲|"
    r"请先联网搜索并精读一条(?:可靠文档页面|官方)?文档|请帮我|帮我|请问你能|请你给我|请你|请问|"
    r"介绍一下|讲讲|讲解一下|循序渐进|结合我的|根据我的|搜索到哪些内容|有哪些内容|能搜索到哪些|"
    r"你能看到我的桌面(?:上的文件)?吗|顺便讲一下|顺便问一下|再讲细一点|举个例子|我们继续)"
)

_NEGATION_CLAUSE_RE = re.compile(r"(?:不是|不要|别讲|非)[^，。,.;；\n]{1,18}[，,、\s]+")

# 代码片段 / 堆栈报错语言识别器（0 token）
_CODE_SIGNALS: list[tuple[re.Pattern, list[str]]] = [
    (re.compile(r"(?:Traceback \(most recent call last\)|def\s+\w+\s*\(|import\s+\w+|elif\s+|__init__|KeyError|TypeError|IndexError|AttributeError|NameError|pytest)", re.I), ["python"]),
    (re.compile(r"(?:std::|#include\s*<|unique_ptr|shared_ptr|nullptr|malloc\s*\(|sizeof\s*\(|template\s*<|struct\s+\w+\s*\{)", re.I), ["c++", "指针"]),
    (re.compile(r"(?:\bSELECT\b[\s\S]{1,120}\bFROM\b|\bCREATE\s+TABLE\b|\bINNER\s+JOIN\b|\bLEFT\s+JOIN\b|\bGROUP\s+BY\b|\bEXPLAIN\s+(?:ANALYZE\s+)?(?:SELECT|QUERY)\b|\bPRIMARY\s+KEY\b)", re.I), ["sql", "数据库"]),
    (re.compile(r"(?:\bmodule\s+\w+|\balways\s*@\s*\(|\bposedge\b|\bnegedge\b|\breg\s*\[|\bwire\s*\[|HAL_GPIO|RCC_APB|NVIC_|EXTI_|TIM\d->)", re.I), ["嵌入式", "verilog", "数字逻辑"]),
]

# 多义缩写上下文消歧（如 PID 控制器 vs 抽象代数主理想整环 PID）
_DISAMBIG_HINTS: list[tuple[str, re.Pattern, tuple[str, ...], tuple[str, ...]]] = [
    (
        "pid",
        re.compile(r"控制|调参|整定|超调|闭环|反馈|电机|稳态|pwm|stm32|传感器|无人机|误差|比例|微分|积分控制", re.I),
        ("我的笔记", "数字电路与嵌入式", "物理系核心教材"),
        ("抽象代数与群论",),
    ),
    (
        "pid",
        re.compile(r"整环|理想|环论|ufd|群论|代数|素元|唯一分解|欧几里得整环|代数结构|principal ideal", re.I),
        ("抽象代数与群论",),
        ("我的笔记",),
    ),
]

_CENTROID_CACHE: dict[str, Any] = {"sig": None, "state": None}


def invalidate_router_cache() -> None:
    """清空多库路由内存缓存（KB/文档/概念变动时可主动触发，常规查询也会按签名自动失效）。"""
    _CENTROID_CACHE["sig"] = None
    _CENTROID_CACHE["state"] = None


def _strip_kb_suffix(s: str) -> str:
    return re.sub(r"(?:专项教材库|教材与讲义库|教材库|知识库|扩展库|讲义库|资料库|库)$", "", (s or "").strip()).strip().lower()


_ZH_FUNC_CHARS = frozenset("的了在是和与为有这那一不中对于将把被使从以由到可能会议要就都也还但而且或并很更最该各其之于及等让给按向往")


def _tokenize_for_tfidf(text: str, vocab: list[str]) -> list[str]:
    low = str(text or "").lower()
    toks: list[str] = []
    for m in re.findall(r"[a-z][a-z0-9_+#\-]{1,24}", low):
        t = m.strip("-")
        if len(t) >= 2 and t not in _ENG_REC_STOPWORDS:
            toks.append(t)
    for v in vocab:
        if v in low and not re.fullmatch(r"[a-z0-9_]+", v):
            toks.append(v)
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}", low):
        if len(seg) <= 4 and seg not in _REC_STOP_TERMS:
            toks.append(seg)
        for i in range(len(seg) - 1):
            bg = seg[i : i + 2]
            if bg not in _REC_STOP_TERMS:
                toks.append(bg)
        # 3 字中文特征串（跳过虚词首尾）：让未硬编码的新学科专词（如「外消旋」「华法林」「瓦尔登」）在任意库规模下均可自动发现
        if len(seg) >= 3:
            for i in range(len(seg) - 2):
                tg = seg[i : i + 3]
                if tg[0] not in _ZH_FUNC_CHARS and tg[-1] not in _ZH_FUNC_CHARS and tg not in _REC_STOP_TERMS:
                    toks.append(tg)
    return toks


def _build_router_cache(kbs: list[dict], doc_titles_by_kb: dict[str, list[str]]) -> dict[str, Any]:
    """构建并缓存零 Token 级联路由索引：概念→库映射、语料动态词表、无监督语料 IDF 稀疏画像。"""
    try:
        c_cnt_row = db.q1("SELECT COUNT(*) AS c FROM concepts WHERE kind='concept'")
        l_cnt_row = db.q1("SELECT COUNT(*) AS c FROM concept_links")
        c_total = int((c_cnt_row or {}).get("c") or 0)
        l_total = int((l_cnt_row or {}).get("c") or 0)
    except Exception:  # noqa: BLE001
        c_total, l_total = 0, 0

    sig = (
        str(config.db_path()),
        len(kbs),
        sum(int(k.get("chunk_count") or 0) for k in kbs),
        sum(int(k.get("doc_count") or 0) for k in kbs),
        c_total,
        l_total,
    )
    if _CENTROID_CACHE["sig"] == sig and _CENTROID_CACHE["state"] is not None:
        return _CENTROID_CACHE["state"]

    # 1. 自动建立 知识网概念 -> 知识库 映射（零手工维护，自动适配自定义库）
    try:
        concepts = db.q("SELECT id, name, subject FROM concepts WHERE kind='concept'")
    except Exception:  # noqa: BLE001
        concepts = []
    concept_by_id = {c["id"]: c for c in concepts}
    concept_to_kbs: dict[str, list[str]] = {}
    kb_concept_counts: Counter = Counter()

    kb_norms = [(k["id"], (k.get("name") or "").strip().lower(), _strip_kb_suffix(k.get("name") or "")) for k in kbs]
    for c in concepts:
        subj = (c.get("subject") or "").strip().lower()
        subj_s = _strip_kb_suffix(subj)
        matched_kids: list[str] = []
        if subj:
            for kid, kn, ks in kb_norms:
                if subj == kn or subj == ks or (len(subj) >= 4 and (kn.startswith(subj) or (len(ks) >= 4 and subj.startswith(ks)))):
                    matched_kids.append(kid)
                elif subj_s and len(subj_s) >= 4 and (subj_s == ks or ks.startswith(subj_s) or subj_s.startswith(ks)):
                    matched_kids.append(kid)
        if not matched_kids:
            cn = (c.get("name") or "").strip().lower()
            if len(cn) >= 2:
                for k in kbs:
                    dts = doc_titles_by_kb.get(k["id"], [])
                    if any(cn in dt.lower() for dt in dts):
                        matched_kids.append(k["id"])
        matched_kids = list(dict.fromkeys(matched_kids))
        if matched_kids:
            concept_to_kbs[c["id"]] = matched_kids
            for kid in matched_kids:
                kb_concept_counts[kid] += 1

    # 2. 动态词表：领域词典 + 库名/简介/文档标题 + 抽样 Markdown 标题 + 知识网概念名
    vocab_set: set[str] = set()
    for triggers, _ in _DOMAIN_HINTS:
        for tr in triggers:
            tl = tr.lower()
            if len(tl) >= 2 and tl not in _REC_STOP_TERMS:
                vocab_set.add(tl)

    split_re = re.compile(r"[\s·：:，,。、/\\()（）【】《》\-—+&与和及的]+")
    chunk_samples_by_kb: dict[str, list[str]] = {}
    for k in kbs:
        kid = k["id"]
        c_rows = db.q("SELECT text FROM chunks WHERE kb_id=? LIMIT 40", (kid,))
        samples = [str(r.get("text") or "")[:360] for r in c_rows]
        chunk_samples_by_kb[kid] = samples

        texts = [str(k.get("name") or ""), str(k.get("description") or "")] + doc_titles_by_kb.get(kid, [])[:20]
        for stxt in samples[:20]:
            for m_hd in re.findall(r"(?:^|\n)#{1,3}\s+([^\n]{2,36})", stxt):
                texts.append(m_hd)
        for txt in texts:
            for seg in split_re.split(txt):
                s = seg.strip().lower()
                if 2 <= len(s) <= 14 and s not in _REC_STOP_TERMS and not s.isdigit():
                    s_trim = _strip_kb_suffix(s)
                    if 2 <= len(s_trim) <= 12 and s_trim not in _REC_STOP_TERMS:
                        vocab_set.add(s_trim)

    kb_names_low = {(k.get("name") or "").strip().lower() for k in kbs}
    concept_terms: list[tuple[str, str, str]] = []
    seen_ct: set[tuple[str, str]] = set()
    for c in concepts:
        cid = c["id"]
        cname = str(c.get("name") or "").strip()
        clow = cname.lower()
        if 2 <= len(clow) <= 14 and clow not in _REC_STOP_TERMS:
            vocab_set.add(clow)
        for seg in split_re.split(clow):
            s = seg.strip()
            if 2 <= len(s) <= 12 and s not in _REC_STOP_TERMS and not s.isdigit():
                vocab_set.add(s)
        if clow in kb_names_low:
            continue
        if 2 <= len(clow) <= 30 and clow not in _REC_STOP_TERMS:
            if (clow, cid) not in seen_ct:
                seen_ct.add((clow, cid))
                concept_terms.append((clow, cid, cname))
        for seg in split_re.split(clow):
            s = seg.strip()
            if 2 <= len(s) <= 16 and s not in _REC_STOP_TERMS and not s.isdigit():
                if (s, cid) not in seen_ct:
                    seen_ct.add((s, cid))
                    concept_terms.append((s, cid, cname))

    vocab = sorted(vocab_set, key=lambda x: -len(x))

    # 3. 无监督语料 IDF 稀疏画像 + 自动发现低频专有术语（保障全新自定义学科库零配置泛化）
    kb_tf: dict[str, Counter] = {}
    df: Counter = Counter()
    for k in kbs:
        kid = k["id"]
        dtitles = " ".join(doc_titles_by_kb.get(kid, [])[:24])
        cnames = " ".join(
            str(concept_by_id[cid]["name"])
            for cid, kids in concept_to_kbs.items()
            if kid in kids and cid in concept_by_id
        )
        cnt: Counter = Counter()
        for t in _tokenize_for_tfidf(f"{k.get('name') or ''} {k.get('name') or ''} {k.get('description') or ''} {dtitles} {cnames}", vocab):
            cnt[t] += 3.0
        chunk_sample = " ".join(chunk_samples_by_kb.get(kid, []))
        for t in _tokenize_for_tfidf(chunk_sample, vocab):
            cnt[t] += 0.5
        kb_tf[kid] = cnt
        for t in cnt:
            df[t] += 1

    n_kbs = max(1, len(kbs))
    max_df_ratio = 0.70 if n_kbs <= 5 else 0.45
    tfidf_idf: dict[str, float] = {}
    rare_corpus_terms: set[str] = set()
    for t, d in df.items():
        if n_kbs >= 3 and (d / n_kbs > max_df_ratio):
            continue
        tfidf_idf[t] = math.log(1.0 + (n_kbs - d + 0.5) / (d + 0.5))
        if d == 1 and t not in _REC_STOP_TERMS and (len(t) >= 3 or (not t.isascii() and len(t) == 2 and n_kbs <= 6)):
            rare_corpus_terms.add(t)

    kb_tfidf_vecs: dict[str, dict[str, float]] = {}
    for kid, cnt in kb_tf.items():
        vec: dict[str, float] = {}
        norm_sq = 0.0
        for t, tf in cnt.items():
            idf = tfidf_idf.get(t)
            if not idf:
                continue
            w = (1.0 + math.log(tf)) * idf
            vec[t] = w
            norm_sq += w * w
        norm = math.sqrt(norm_sq) or 1.0
        kb_tfidf_vecs[kid] = {t: w / norm for t, w in vec.items()}

    state = {
        "vocab": vocab,
        "concepts": concepts,
        "concept_by_id": concept_by_id,
        "concept_to_kbs": concept_to_kbs,
        "kb_concept_counts": kb_concept_counts,
        "concept_terms": concept_terms,
        "tfidf_idf": tfidf_idf,
        "rare_corpus_terms": rare_corpus_terms,
        "kb_tfidf_vecs": kb_tfidf_vecs,
    }
    _CENTROID_CACHE["sig"] = sig
    _CENTROID_CACHE["state"] = state
    return state


def _extract_domain_terms(
    text: str,
    vocab: list[str],
    *,
    rare_corpus_terms: set[str] | None = None,
    allow_short_raw: bool = False,
    allow_oov_tech: bool = True,
) -> list[str]:
    """抽取干净的领域/概念/代码术语：跳过续聊口语与否定从句，严格按 ASCII 词边界匹配。"""
    raw = str(text or "").strip()
    if not raw or _CONTINUATION_RE.match(raw):
        return []
    cleaned = _NEGATION_CLAUSE_RE.sub(" ", raw) if not allow_short_raw else raw
    cleaned = _BOILERPLATE_STRIP_RE.sub(" ", cleaned)
    cleaned = _QUESTION_WORDS.sub(" ", cleaned).strip()
    if not cleaned:
        return []
    low = cleaned.lower()
    rare_set = rare_corpus_terms or set()

    terms: list[str] = []
    seen: set[str] = set()

    def _push(t: str) -> None:
        tl = t.strip().lower()
        if len(tl) < 2 or tl in _REC_STOP_TERMS or tl in seen:
            return
        if re.fullmatch(r"[\d\W_]+", tl):
            return
        seen.add(tl)
        terms.append(tl)

    # 0. 代码 / 堆栈报错语言识别
    for pat, lang_terms in _CODE_SIGNALS:
        if pat.search(raw):
            for lt in lang_terms:
                _push(lt)

    # 1. 带符号专有名词与连字符复合词（C++ / B+树 / RISC-V / LL(1) / IND-CPA / Bellman-Ford / Copy-on-Write）
    for tok in re.findall(
        r"(?:c\+\+|b\+\s*树|b\+|risc-v|ll\(1\)|lr\(1\)|ind-cpa|sha-256|ieee\s*754|stm32|oi-wiki|0-1\s*背包|sn1|sn2|e1|e2|[a-z]{2,14}-[a-z]{2,14}(?:-[a-z]{2,14})?)",
        low,
    ):
        _push(tok.replace(" ", ""))

    # 2. 英文/技术标识符（非停用词且属于词表/低频语料词或 >=4 字符的未登录技术专词）
    for eng in re.findall(r"[A-Za-z][A-Za-z0-9_+#.\-]{1,24}", cleaned):
        el = eng.strip(".-").lower()
        if el in _ENG_REC_STOPWORDS:
            continue
        if el in vocab or el in rare_set or (allow_oov_tech and len(el) >= 4 and not el.isdigit()) or (allow_short_raw and len(el) >= 2):
            _push(el)

    # 3. 领域词表最长匹配（纯英文词严格做单词边界校验，避免 ai 误匹配 main、gc 误匹配 gcd）
    for v in vocab:
        if v in low:
            if re.fullmatch(r"[a-z0-9_]+", v):
                if not re.search(rf"(?<![a-z0-9_]){re.escape(v)}(?![a-z0-9_])", low):
                    continue
            _push(v)
            if len(terms) >= 24:
                break

    # 4. 自动发现的语料低频专有词（保障未硬编码的自定义学科库在正文提问时也能精准触发）
    if allow_oov_tech and rare_set and len(terms) < 10:
        for seg in re.findall(r"[\u4e00-\u9fff]{2,}", low):
            for span_len in (4, 3, 2):
                if len(seg) < span_len:
                    continue
                for i in range(len(seg) - span_len + 1):
                    sub = seg[i : i + span_len]
                    if sub in rare_set:
                        _push(sub)

    # 5. 仅显式搜索模式（mode="search"）兜底原始 2~6 字短词；自动推荐模式绝不对口语开此兜底！
    if allow_short_raw and not terms:
        for seg in re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]{2,6}|[a-z0-9_+#]{2,16}", cleaned.lower()):
            if seg not in _REC_STOP_TERMS:
                _push(seg)

    return terms[:24]


def _load_profile_hint_text() -> str:
    parts: list[str] = []
    try:
        pref = config.loads((db.q1("SELECT value FROM settings WHERE key='user_preferences'") or {}).get("value"), {})
        prof = (pref or {}).get("profile") if isinstance(pref, dict) else {}
        if isinstance(prof, dict):
            if prof.get("major"):
                parts.append(str(prof["major"]))
            for tr in prof.get("learning_tracks") or []:
                if tr:
                    parts.append(str(tr))
        # 兼容仅在 learner 表填写了学段/主方向/路线的情况
        for lk in ("profile.major", "profile.learning_tracks", "profile.goal"):
            row = db.q1("SELECT value FROM learner WHERE key=?", (lk,))
            val = config.loads(row["value"], None) if row else None
            if isinstance(val, list):
                parts.extend(str(x) for x in val if x)
            elif isinstance(val, str) and val.strip():
                parts.append(val.strip())
        for g in db.q("SELECT title FROM goals WHERE active=1 ORDER BY created DESC LIMIT 2"):
            if g.get("title"):
                parts.append(str(g["title"]))
    except Exception:  # noqa: BLE001
        log.debug("Failed to collect learner/goal profile keywords for KB recommendation", exc_info=True)
    return " ".join(dict.fromkeys(p.strip() for p in parts if p and p.strip())).strip()


def _extract_session_topic(session_id: str) -> dict[str, Any]:
    """抽取当前会话的丰富零-Token 学习上下文：
    复用 sessions.topic / title / summary、逻辑链 logic_dag_state.computed_active_propositions、
    上一轮上下文引擎缓存的 last_report.seeds，以及跳过续聊短句的最近用户实质消息（绝不混入助手自我介绍）。
    """
    empty: dict[str, Any] = {
        "title": "", "topic": "", "summary": "", "propositions": [],
        "seeds": [], "user_msgs": [], "has_content": False,
    }
    if not session_id or str(session_id).startswith("local-"):
        return empty
    try:
        s_row = db.q1("SELECT title, topic, summary, meta FROM sessions WHERE id=?", (session_id,))
        if not s_row:
            return empty
        title = str(s_row.get("title") or "").strip()
        if title in ("新对话", "并排对照会话", "未命名会话", "AI 抽背复习"):
            title = ""
        topic = str(s_row.get("topic") or "").strip()
        summary = str(s_row.get("summary") or "").strip()[:800]
        meta = config.loads(s_row.get("meta"), {}) or {}
        dag = meta.get("logic_dag_state") if isinstance(meta, dict) else {}
        props = [
            re.sub(r"^\s*-\s*\[[^\]]{1,24}\]\s*", "", str(p)).strip()
            for p in ((dag or {}).get("computed_active_propositions") or [])
            if str(p).strip()
        ]
        props = [p for p in props if p][:6]

        # 往前最多回溯 12 条用户发言，跳过「我们继续/懂了/下一步」等续聊短句，取最多 4 条实质内容
        m_rows = db.q(
            "SELECT content FROM messages WHERE session_id=? AND role='user' ORDER BY created DESC LIMIT 12",
            (session_id,),
        )
        user_msgs: list[str] = []
        for mr in m_rows:
            txt = re.sub(r"```[\s\S]*?```", " ", str(mr.get("content") or "")).strip()
            if not txt or txt.startswith("/") or _CONTINUATION_RE.match(txt):
                continue
            user_msgs.append(txt[:280])
            if len(user_msgs) >= 4:
                break

        seeds: list[str] = []
        try:
            from ..harness import context as ctx_mod
            rep = ctx_mod.last_report(session_id) or {}
            seeds = [str(x).strip() for x in (rep.get("seeds") or []) if str(x).strip()][:6]
        except Exception:  # noqa: BLE001
            log.debug("Failed to load harness context seeds for session %s", session_id, exc_info=True)

        has_content = bool(title or topic or summary or props or seeds or user_msgs)
        return {
            "title": title, "topic": topic, "summary": summary, "propositions": props,
            "seeds": seeds, "user_msgs": user_msgs, "has_content": has_content,
        }
    except Exception:  # noqa: BLE001
        return empty


def _get_disambig_sets(effective: str, disambig_ctx: str) -> tuple[list[str], list[str], set[str]]:
    eff_low = (effective or "").lower()
    ctx_low = (disambig_ctx or effective or "").lower()
    boost_markers: list[str] = []
    suppress_markers: list[str] = []
    suppressed_triggers: set[str] = set()
    for term_k, ctx_re, b_mk, s_mk in _DISAMBIG_HINTS:
        if re.search(rf"(?<![a-z0-9_]){re.escape(term_k)}(?![a-z0-9_])", eff_low) and ctx_re.search(ctx_low):
            boost_markers.extend(b_mk)
            suppress_markers.extend(s_mk)
            if "抽象代数与群论" in s_mk:
                suppressed_triggers.add(term_k)
    return boost_markers, suppress_markers, suppressed_triggers


def _tfidf_router_scores(text: str, state: dict[str, Any]) -> dict[str, float]:
    tfidf_idf = state.get("tfidf_idf") or {}
    kb_vecs = state.get("kb_tfidf_vecs") or {}
    if not text or not tfidf_idf or not kb_vecs:
        return {}
    toks = _tokenize_for_tfidf(text, state.get("vocab") or [])
    if not toks:
        return {}
    qcnt = Counter(toks)
    qvec: dict[str, float] = {}
    nsq = 0.0
    for t, tf in qcnt.items():
        idf = tfidf_idf.get(t)
        if not idf:
            continue
        w = (1.0 + math.log(tf)) * idf
        qvec[t] = w
        nsq += w * w
    if nsq <= 0:
        return {}
    qn = math.sqrt(nsq)
    qvec = {t: w / qn for t, w in qvec.items()}
    out: dict[str, float] = {}
    for kid, kvec in kb_vecs.items():
        dot = sum(w * kvec[t] for t, w in qvec.items() if t in kvec)
        if dot > 0:
            out[kid] = dot
    return out


def _graph_ppr_router_scores(
    *,
    effective: str,
    primary_text: str,
    source_kind: str,
    terms: list[str],
    primary_terms: set[str],
    sess: dict[str, Any] | None,
    suppress_kbs: set[str],
    suppressed_triggers: set[str],
    kbs: list[dict],
    state: dict[str, Any],
) -> tuple[dict[str, float], dict[str, str]]:
    """HippoRAG 风格路由：复用已有知识网概念节点 + C++17 graph.ppr() 扩散，再按 subject 聚合回知识库。"""
    concepts = state.get("concepts") or []
    if not concepts:
        return {}, {}
    try:
        from ..graph import graph as _graph
    except Exception:  # noqa: BLE001
        return {}, {}

    eff_low = (effective or "").lower()
    prim_low = (primary_text or effective or "").lower()
    term_set = set(terms)
    concept_by_id = state["concept_by_id"]
    concept_to_kbs = state["concept_to_kbs"]
    kb_concept_counts = state["kb_concept_counts"]
    seed_scores: dict[str, float] = {}

    if source_kind == "session" and sess:
        for sn in sess.get("seeds") or []:
            sl = sn.lower()
            for cid, c in concept_by_id.items():
                if (c.get("name") or "").lower() == sl:
                    seed_scores[cid] = max(seed_scores.get(cid, 0.0), 3.2)

    for term_low, cid, cname in state.get("concept_terms") or []:
        if term_low in suppressed_triggers:
            continue
        hit, w = False, 0.0
        if term_low == cname.lower() and term_low in eff_low:
            if re.fullmatch(r"[a-z0-9_]+", term_low):
                pat = rf"(?<![a-z0-9_]){re.escape(term_low)}(?![a-z0-9_])"
                if re.search(pat, prim_low):
                    hit, w = True, 2.8
                elif re.search(pat, eff_low):
                    hit, w = True, 1.4
            else:
                hit, w = True, (2.8 if term_low in prim_low else 1.4)
        elif term_low in primary_terms:
            hit, w = True, 1.8
        elif term_low in term_set:
            hit, w = True, 0.9
        if hit:
            seed_scores[cid] = max(seed_scores.get(cid, 0.0), w)

    if not seed_scores:
        return {}, {}

    top_seeds = [cid for cid, _ in sorted(seed_scores.items(), key=lambda x: -x[1])[:8]]
    try:
        ranked_concepts = _graph.ppr(top_seeds, k=28, alpha=0.28)
    except Exception:  # noqa: BLE001
        return {}, {}

    kb_scores: dict[str, float] = {}
    kb_hits: dict[str, list[tuple[int, float, str]]] = {}
    kb_rank_cnt: Counter = Counter()
    kb_names = {k.get("name") or "" for k in kbs}

    for cid, c_sc in ranked_concepts:
        if c_sc <= 0:
            continue
        c_obj = concept_by_id.get(cid)
        if not c_obj:
            continue
        seed_w = seed_scores.get(cid, 0.0)
        direct_mul = (1.8 if seed_w >= 1.8 else 1.1) if cid in seed_scores else 0.65
        hit_prio = 2 if seed_w >= 1.8 else (1 if cid in seed_scores else 0)
        for kid in concept_to_kbs.get(cid) or []:
            if kid in suppress_kbs:
                continue
            r_in_kb = kb_rank_cnt[kid]
            if r_in_kb >= 4:
                continue
            kb_rank_cnt[kid] += 1
            c_cnt = max(4, kb_concept_counts.get(kid, 4))
            size_norm = 1.0 / (1.0 + 0.22 * math.log(c_cnt))
            kb_scores[kid] = kb_scores.get(kid, 0.0) + float(c_sc) * direct_mul * (1.0 / (1.0 + 0.55 * r_in_kb)) * size_norm
            cname = str(c_obj.get("name") or "")
            if cname and cname not in kb_names:
                bucket = kb_hits.setdefault(kid, [])
                if not any(existing_nm == cname for _, _, existing_nm in bucket):
                    bucket.append((hit_prio, float(c_sc) * direct_mul, cname))

    reasons: dict[str, str] = {}
    for kid, items in kb_hits.items():
        if items:
            items.sort(key=lambda x: (-x[0], -x[1]))
            reasons[kid] = f"知识网关联：{' / '.join(nm for _, _, nm in items[:2])}"
    return kb_scores, reasons


def _term_in_body(term: str, body_low: str) -> bool:
    if re.fullmatch(r"[a-z0-9_]+", term):
        return bool(re.search(rf"(?<![a-z0-9_]){re.escape(term)}(?![a-z0-9_])", body_low))
    return term in body_low


def _crcs_fts_router_scores(
    terms: list[str],
    source_kind: str,
    kbs: list[dict],
    kb_by_id: dict[str, dict],
    suppress_kbs: set[str],
    suppressed_triggers: set[str],
    *,
    top_k_chunks: int = 32,
) -> tuple[dict[str, float], dict[str, str]]:
    """联邦检索 CRCS（指数秩衰减 + 多词覆盖加权 + 语料规模阻尼 + 词边界校验）。"""
    if not terms or source_kind not in ("query", "session"):
        return {}, {}
    clean_terms = [t for t in terms[:8] if t not in suppressed_triggers]
    if not clean_terms:
        return {}, {}
    all_ids = [k["id"] for k in kbs]
    fts_query = " ".join(clean_terms)
    try:
        fts_cids = _bm25(fts_query, all_ids, limit=top_k_chunks)
    except Exception:  # noqa: BLE001
        return {}, {}
    if not fts_cids:
        return {}, {}

    placeholders = _placeholders(len(fts_cids))
    rows = db.q(
        f"SELECT c.id, c.kb_id, c.text, d.title FROM chunks c LEFT JOIN documents d ON d.id = c.doc_id "
        f"WHERE c.id IN ({placeholders})",
        fts_cids,
    )
    by_cid = {r["id"]: r for r in rows}
    scores: dict[str, float] = {}
    reasons: dict[str, str] = {}
    kb_votes: Counter = Counter()

    beta = 0.08
    for rank, cid in enumerate(fts_cids):
        r = by_cid.get(cid)
        if not r:
            continue
        kid = r["kb_id"]
        if kid not in kb_by_id or kid in suppress_kbs:
            continue
        body_low = str(r.get("text") or "").lower()
        hit_cnt = sum(1 for t in clean_terms if _term_in_body(t, body_low))
        if hit_cnt == 0:
            continue
        if kb_votes[kid] >= 4:
            continue
        kb_votes[kid] += 1
        ck_cnt = max(1, int(kb_by_id[kid].get("chunk_count") or 1))
        size_damp = 1.0 / (1.0 + 0.45 * math.log10(ck_cnt + 10))
        coverage_mul = 1.0 + 0.35 * min(3, hit_cnt - 1)
        scores[kid] = scores.get(kid, 0.0) + 9.0 * math.exp(-beta * rank) * size_damp * coverage_mul
        if kid not in reasons and r.get("title"):
            reasons[kid] = f"正文命中《{str(r['title'])[:24]}》"

    return scores, reasons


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

    eff_low = effective.lower()
    prim_low = primary_text.lower()
    title_low = title_boost_text.lower()

    # ---------- 通道 1：BM25F 字段长度归一化 + 集合级 IDF + 消歧领域同义
    n_kbs = len(kbs)
    kb_meta_lower: dict[str, tuple[str, str, list[str]]] = {
        k["id"]: (
            (k.get("name") or "").lower(),
            (k.get("description") or "").lower(),
            [dt.lower() for dt in doc_titles_by_kb.get(k["id"], [])],
        )
        for k in kbs
    }
    term_idf: dict[str, float] = {}
    for t in terms:
        df = sum(1 for nm, ds, dts in kb_meta_lower.values() if t in nm or t in ds or any(t in dt for dt in dts))
        term_idf[t] = math.log(1.0 + (n_kbs - df + 0.5) / (df + 0.5))

    boost_markers, suppress_markers, suppressed_triggers = _get_disambig_sets(effective, disambig_ctx)
    suppress_kbs = {k["id"] for k in kbs if any(sm in (k.get("name") or "").lower() for sm in suppress_markers)}

    domain_boosts: list[tuple[str, tuple[str, ...], float]] = []
    seen_dom_groups: set[int] = set()
    sec_dom_mul = 0.28 if primary_terms else 0.85
    for gidx, (triggers, kb_markers) in enumerate(_DOMAIN_HINTS):
        hit_tr, weight_mul = None, 1.0
        for tr in triggers:
            if tr in suppressed_triggers:
                continue
            if re.fullmatch(r"[a-z0-9_]+", tr):
                pat = rf"(?<![a-z0-9_]){re.escape(tr)}(?![a-z0-9_])"
                if re.search(pat, prim_low):
                    hit_tr, weight_mul = tr, 1.15
                    break
                if re.search(pat, eff_low):
                    hit_tr, weight_mul = tr, sec_dom_mul
                    break
            else:
                if tr in prim_low:
                    hit_tr, weight_mul = tr, 1.15
                    break
                if tr in eff_low:
                    hit_tr, weight_mul = tr, sec_dom_mul
                    break
        if hit_tr and gidx not in seen_dom_groups:
            seen_dom_groups.add(gidx)
            domain_boosts.append((hit_tr, kb_markers, weight_mul))

    for pat, lang_terms in _CODE_SIGNALS:
        if pat.search(effective):
            for lt in lang_terms:
                for gidx, (triggers, kb_markers) in enumerate(_DOMAIN_HINTS):
                    if lt in triggers and gidx not in seen_dom_groups:
                        seen_dom_groups.add(gidx)
                        domain_boosts.append((lt, kb_markers, 1.15))
                        break

    bm_scores: dict[str, float] = {k["id"]: 0.0 for k in kbs}
    bm_reasons: dict[str, str] = {}
    matched_map: dict[str, list[str]] = {k["id"]: [] for k in kbs}

    for k in kbs:
        kid = k["id"]
        nm, ds, dts_low = kb_meta_lower[kid]
        dtitles_raw = doc_titles_by_kb.get(kid, [])
        name_len_norm = 1.0 / (1.0 + 0.02 * len(nm))
        desc_len_norm = 1.0 / (1.0 + 0.004 * len(ds))
        doc_cnt_norm = 1.0 / (1.0 + 0.12 * max(1, len(dtitles_raw)))

        sc = 0.0
        matched_t: list[str] = []
        matched_low: set[str] = set()
        matched_doc = ""

        def _add_term(term: str) -> None:
            tl = term.lower()
            if tl not in matched_low:
                matched_low.add(tl)
                matched_t.append(term)

        if is_search and q_clean and len(q_clean) >= 2:
            ql = q_clean.lower()
            if ql in nm:
                sc += 16.0 * name_len_norm
                _add_term(q_clean)
            elif ql in ds:
                sc += 7.0 * desc_len_norm
                _add_term(q_clean)

        for t in terms:
            if t in suppressed_triggers and kid in suppress_kbs:
                continue
            idf = term_idf.get(t, 1.5)
            sec_term_mul = 0.30 if primary_terms else 0.85
            role_mul = 1.65 if (title_low and t in title_low) else (1.15 if t in primary_terms else sec_term_mul)
            if t in nm:
                sc += 6.8 * idf * name_len_norm * role_mul
                _add_term(t)
            else:
                doc_hits = 0
                for idx_d, dtl in enumerate(dts_low):
                    if t in dtl:
                        doc_hits += 1
                        if not matched_doc:
                            matched_doc = dtitles_raw[idx_d]
                if doc_hits > 0:
                    tf_sat = doc_hits / (doc_hits + 1.2)
                    sc += 5.4 * idf * tf_sat * doc_cnt_norm * role_mul
                    _add_term(t)
                elif t in ds:
                    sc += 3.4 * idf * desc_len_norm * role_mul
                    _add_term(t)

        for trig, markers, w_mul in domain_boosts:
            for rank_m, mk in enumerate(markers):
                if mk in nm or any(mk in dtl for dtl in dts_low):
                    sc += max(3.0, 8.2 - rank_m * 2.0) * w_mul
                    _add_term(trig)
                    break

        if any(bm in nm for bm in boost_markers):
            sc += 7.5
            _add_term("PID控制")
        if kid in suppress_kbs:
            sc *= 0.12

        if sc > 0:
            bm_scores[kid] = sc
            matched_map[kid] = matched_t[:4]
            if matched_doc and not any(t in nm for t in matched_t):
                bm_reasons[kid] = f"含《{matched_doc[:26]}》"
            elif source_kind == "profile":
                bm_reasons[kid] = "贴合你的专业与路线"
            elif matched_t:
                bm_reasons[kid] = f"匹配：{' / '.join(matched_t[:3])}"

    # ---------- 通道 2：知识网 C++17 PPR 聚合（HippoRAG 风格）
    ppr_scores, ppr_reasons = _graph_ppr_router_scores(
        effective=effective,
        primary_text=primary_text,
        source_kind=source_kind,
        terms=terms,
        primary_terms=primary_terms,
        sess=sess,
        suppress_kbs=suppress_kbs,
        suppressed_triggers=suppressed_triggers,
        kbs=kbs,
        state=state,
    )

    # ---------- 通道 3：无监督语料 IDF 稀疏主题向量
    tf_scores = _tfidf_router_scores(primary_text, state) if terms else {}

    max_bm = max(bm_scores.values()) if bm_scores else 0.0
    max_ppr = max(ppr_scores.values()) if ppr_scores else 0.0
    vals_tf = list(tf_scores.values())
    mean_tf = sum(vals_tf) / max(1, n_kbs) if vals_tf else 0.0
    std_tf = max(math.sqrt(sum((v - mean_tf) ** 2 for v in vals_tf) / max(1, n_kbs)), 0.03) if vals_tf else 0.05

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
