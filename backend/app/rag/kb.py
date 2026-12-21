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

# ------------------------------------------------------------------ 零 Token 级联多库路由引擎（已下沉至 rag/recommender.py）
from .recommender import (  # noqa: E402
    _CENTROID_CACHE,
    _build_router_cache,
    _extract_domain_terms,
    _extract_session_topic,
    _load_profile_hint_text,
    invalidate_router_cache,
    recommend_kbs,
)
