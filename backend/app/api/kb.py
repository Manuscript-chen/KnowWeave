"""知识库 API：知识库 CRUD、文档上传（multipart 或 JSON）、混合检索、回答核查。"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError
from starlette.datastructures import UploadFile

from ..errors import AppError, DomainValueError, error_payload
from ..rag import catalog, ingest, kb, verify

log = logging.getLogger("kw.api.kb")
router = APIRouter(prefix="/api/kb", tags=["kb"])


class KBIn(BaseModel):
    name: str
    description: str = ""
    allow_cloud: bool = True
    contextual: bool = False
    chunk_size: int = 600


class KBUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    allow_cloud: bool | None = None
    contextual: bool | None = None
    chunk_size: int | None = None
    meta: dict | None = None


class DocIn(BaseModel):
    title: str = ""
    text: str
    source: str = ""


class SearchIn(BaseModel):
    query: str
    kb_ids: list[str] | None = None
    k: int = Field(8, ge=1, le=kb.MAX_K)
    include_notes: bool = False
    rerank: bool = False


class RecommendIn(BaseModel):
    query: str = ""
    session_id: str | None = None
    limit: int = Field(4, ge=1, le=12)
    mode: str = "recommend"


class VerifyIn(BaseModel):
    answer: str
    sources: list[dict[str, Any]] = Field(default_factory=list)


class BackfillIn(BaseModel):
    limit: int = Field(32, ge=1, le=256)


def _require_kb(kb_id: str) -> dict:
    item = kb.get_kb(kb_id)
    if not item:
        raise HTTPException(404, detail=error_payload("ERR_KB_NOT_FOUND", {"kb_id": kb_id}))
    return item


@router.get("")
def list_kbs() -> list[dict]:
    return kb.list_kbs()


@router.get("/embed-status")
def get_embed_status() -> dict:
    return kb.embed_backfill_status()


@router.post("/embed-backfill")
async def run_embed_backfill(body: BackfillIn | None = None) -> dict:
    lim = body.limit if body is not None else 32
    return await kb.process_embed_backfill(limit=lim)


@router.get("/catalog")
def get_kb_catalog() -> list[dict]:
    return catalog.list_catalog()


class CatalogInstallIn(BaseModel):
    catalog_id: str = "all"


@router.post("/catalog/install")
async def install_kb_catalog(body: CatalogInstallIn) -> dict:
    return await catalog.install_catalog_kb(body.catalog_id)


@router.post("")
def create_kb(body: KBIn) -> dict:
    return kb.create_kb(body.name, body.description, body.allow_cloud, body.contextual, body.chunk_size)


@router.get("/chunks/{chunk_id}")
def get_chunk(chunk_id: str) -> dict:
    item = kb.get_chunk(chunk_id)
    if not item:
        raise HTTPException(404, detail=error_payload("ERR_KB_CHUNK_NOT_FOUND", {"chunk_id": chunk_id}))
    return item


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: str) -> dict:
    if not kb.delete_document(doc_id):
        raise HTTPException(404, detail=error_payload("ERR_KB_DOCUMENT_NOT_FOUND", {"doc_id": doc_id}))
    try:
        from ..harness import context as _ctx
        _ctx.invalidate_all()
    except Exception:  # noqa: BLE001
        log.warning("Failed to invalidate context cache after delete_document(%s)", doc_id, exc_info=True)
    return {"ok": True}


async def _run_kb_search(
    query: str,
    kb_ids: list[str] | None = None,
    k: int = 8,
    include_notes: bool = False,
    rerank: bool = False,
) -> dict:
    k_val = max(1, min(int(k or 8), kb.MAX_K))
    kbs = kb.list_kbs()
    fallback_mode = len(kbs) == 0
    results = await kb.search(
        query,
        kb_ids,
        k_val,
        include_notes=include_notes or fallback_mode,
        rerank=rerank,
    )
    if fallback_mode and len(results) < k_val:
        try:
            from .. import db
            q_low = (query or "").strip().lower()
            terms = [t for t in q_low.split() if t] or ([q_low] if q_low else [])
            # 仅检索日常唯一生效的 V6 混合记忆，绝不混入实验室 V0–V5 基线记录
            mem_rows = db.q(
                "SELECT id, strategy, kind, key, content, updated FROM memory_items "
                "WHERE valid_to IS NULL AND strategy='v6' ORDER BY updated DESC LIMIT 80"
            )
            for mr in mem_rows:
                txt = (mr.get("content") or "") + " " + (mr.get("key") or "")
                low = txt.lower()
                if terms and not any(t in low or (len(t) >= 2 and any(t[i:i+2] in low for i in range(len(t)-1))) for t in terms):
                    continue
                results.append({
                    "id": f"mem:{mr['id']}",
                    "title": f"学习记忆 ({mr.get('strategy', '').upper()} · {mr.get('kind', '')})",
                    "text": (mr.get("content") or "")[:240],
                    "source_type": "memory",
                    "ref": mr["id"],
                    "score": 0.45,
                })
                if len(results) >= k_val:
                    break
        except Exception:  # noqa: BLE001
            log.warning("Failed to run fallback V6 memory search in _run_kb_search", exc_info=True)
    return {
        "query": query,
        "results": results,
        "fallback_mode": fallback_mode,
        "kb_count": len(kbs),
        "retrieval_mode": "hybrid" if kb.has_real_embed_model(allow_cloud=True) else "keyword_fts5",
    }


@router.get("/search")
async def search_get(
    q: str = "",
    query: str = "",
    kb_ids: str | None = None,
    k: int = 8,
    include_notes: bool = False,
    rerank: bool = False,
) -> dict:
    eff_q = (q or query or "").strip()
    parsed_ids = [x.strip() for x in (kb_ids or "").split(",") if x.strip()] if kb_ids else None
    return await _run_kb_search(eff_q, parsed_ids, k, include_notes=include_notes, rerank=rerank)


@router.post("/search")
async def search(body: SearchIn) -> dict:
    return await _run_kb_search(
        body.query,
        body.kb_ids,
        body.k,
        include_notes=body.include_notes,
        rerank=body.rerank,
    )


@router.post("/from-notes")
async def create_kb_from_notes() -> dict:
    """从现有笔记库一键建立可检索的知识库（自动排除 _memories/_inbox、冲突副本与启用中的私密文件夹）。"""
    from ..vault import store
    notes = [
        n for n in store.list_notes()
        if not store.is_isolated_path(n["path"])
    ]
    if not notes:
        raise HTTPException(400, detail=error_payload("ERR_KB_VAULT_EMPTY"))
    existing = next((x for x in kb.list_kbs() if x["name"] == "我的笔记知识库"), None)
    target_kb = existing or kb.create_kb("我的笔记知识库", "由本地 Markdown 笔记库一键导入建立", allow_cloud=True, contextual=False)
    existing_titles = {d["title"] for d in kb.list_documents(target_kb["id"])}
    imported = 0
    for n in notes:
        note_obj = store.read_note(n["path"])
        body_txt = (note_obj or {}).get("body") or (note_obj or {}).get("content") or ""
        title = n.get("title") or n["path"]
        if not body_txt.strip() or title in existing_titles:
            continue
        await kb.add_document(target_kb["id"], title=title, text=body_txt, source=f"vault:{n['path']}")
        imported += 1
    try:
        from ..graph.auto_link import sync_kb_to_graph
        await sync_kb_to_graph(target_kb["id"])
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync KB %s to graph after create_kb_from_notes", target_kb.get("id"), exc_info=True)
    return {"kb": kb.get_kb(target_kb["id"]), "imported": imported, "total_notes": len(notes)}


@router.post("/refresh")
async def refresh_kbs() -> dict:
    """刷新全部参考资料库：同步笔记库新增条目、补齐缺失切块统计、重连知识脉络并清理旧检索缓存。"""
    from .. import db
    from ..vault import store
    all_kbs = kb.list_kbs()
    notes_synced = 0
    note_kb = next((x for x in all_kbs if x.get("name") == "我的笔记知识库"), None)
    if note_kb:
        notes = [
            n for n in store.list_notes()
            if not store.is_isolated_path(n["path"])
        ]
        existing_titles = {d["title"] for d in kb.list_documents(note_kb["id"])}
        for n in notes:
            title = n.get("title") or n["path"]
            if title in existing_titles:
                continue
            note_obj = store.read_note(n["path"])
            body_txt = (note_obj or {}).get("body") or (note_obj or {}).get("content") or ""
            if not body_txt.strip():
                continue
            await kb.add_document(note_kb["id"], title=title, text=body_txt, source=f"vault:{n['path']}")
            notes_synced += 1

    # 补齐 FTS 索引并重连知识网
    graph_synced = 0
    try:
        from ..graph.auto_link import sync_kb_to_graph
        for k_item in kb.list_kbs():
            await sync_kb_to_graph(k_item["id"])
            graph_synced += 1
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync KBs to graph during refresh_kbs", exc_info=True)

    try:
        from ..harness import context as _ctx
        _ctx.invalidate_all()
    except Exception:  # noqa: BLE001
        log.warning("Failed to invalidate context cache during refresh_kbs", exc_info=True)

    fresh_kbs = kb.list_kbs()
    total_docs = sum(int(k.get("doc_count") or 0) for k in fresh_kbs)
    total_chunks = sum(int(k.get("chunk_count") or 0) for k in fresh_kbs)
    return {
        "ok": True,
        "kbs": fresh_kbs,
        "kb_count": len(fresh_kbs),
        "doc_count": total_docs,
        "chunk_count": total_chunks,
        "notes_synced": notes_synced,
        "graph_synced": graph_synced,
        "refreshed_at": db.now(),
    }


@router.get("/recommend")
def recommend_kbs_get(q: str = "", session_id: str | None = None, limit: int = 4, mode: str = "recommend") -> dict:
    return kb.recommend_kbs(query=q, session_id=session_id, limit=limit, mode=mode)


@router.post("/recommend")
def recommend_kbs_post(body: RecommendIn) -> dict:
    return kb.recommend_kbs(query=body.query, session_id=body.session_id, limit=body.limit, mode=body.mode)


@router.post("/verify")
async def verify_answer(body: VerifyIn) -> dict:
    res = await verify.verify_answer(body.answer, body.sources)
    res["citations"] = verify.citation_check(body.answer, len(body.sources))
    return res


@router.get("/{kb_id}")
def get_kb(kb_id: str) -> dict:
    return _require_kb(kb_id)


@router.put("/{kb_id}")
def update_kb(kb_id: str, body: KBUpdate) -> dict:
    _require_kb(kb_id)
    return kb.update_kb(kb_id, body.model_dump(exclude_none=True))


@router.delete("/{kb_id}")
def delete_kb(kb_id: str) -> dict:
    _require_kb(kb_id)
    kb.delete_kb(kb_id)
    return {"ok": True}


@router.get("/{kb_id}/documents")
def list_documents(kb_id: str) -> list[dict]:
    _require_kb(kb_id)
    return kb.list_documents(kb_id)


@router.post("/{kb_id}/documents")
async def add_document(kb_id: str, request: Request) -> dict:
    """上传文档。

    - multipart/form-data：字段 `file`（或多个 `files`），可选 `title`、`source`。
      单文件返回文档 dict；多文件返回 `{documents, errors}`。
    - application/json：`{title, text, source}`，返回文档 dict。
    """
    _require_kb(kb_id)
    ctype = request.headers.get("content-type", "")
    if ctype.startswith("multipart/form-data"):
        form = await request.form()
        uploads = [v for key in ("file", "files") for v in form.getlist(key) if isinstance(v, UploadFile)]
        if not uploads:
            raise HTTPException(400, detail=error_payload("ERR_KB_UPLOAD_MISSING"))
        title = form.get("title")
        source = form.get("source")
        title = title if isinstance(title, str) else ""
        source = source if isinstance(source, str) else ""
        docs: list[dict] = []
        errors: list[dict] = []
        for up in uploads:
            fname = ingest.safe_basename(up.filename)
            try:
                if kb._is_isolated_vault_source(fname) or kb._is_isolated_vault_source(source):
                    if len(uploads) == 1:
                        raise HTTPException(403, detail=error_payload("ERR_PRIVATE_VAULT_ISOLATED", {"path": source or fname}))
                    errors.append({
                        "filename": fname,
                        "error": "ERR_PRIVATE_VAULT_ISOLATED",
                        "error_code": "ERR_PRIVATE_VAULT_ISOLATED",
                        "params": {"path": source or fname},
                    })
                    continue
                data = await up.read(ingest.MAX_BYTES + 1)
                if len(data) > ingest.MAX_BYTES:
                    raise DomainValueError(
                        "ERR_FILE_TOO_LARGE",
                        status_code=400,
                        params={"max_mb": ingest.MAX_BYTES // (1024 * 1024)},
                    )
                docs.append(await kb.add_document(kb_id, title if len(uploads) == 1 else "", filename=fname,
                                                  data=data, source=source or fname))
            except ValueError as e:
                err_code = e.error_code if isinstance(e, AppError) else "ERR_INVALID_REQUEST"
                err_params = dict(e.params) if isinstance(e, AppError) else {"reason": str(e)}
                errors.append({
                    "filename": fname,
                    "error": err_code if isinstance(e, AppError) else str(e),
                    "error_code": err_code,
                    "params": err_params,
                })
            finally:
                await up.close()
        if len(uploads) == 1:
            if errors:
                err_code = str(errors[0].get("error_code") or "ERR_INVALID_REQUEST")
                err_params = errors[0].get("params") if isinstance(errors[0].get("params"), dict) else {}
                raise HTTPException(400, detail=error_payload(err_code, err_params))
            try:
                from ..graph.auto_link import sync_kb_to_graph
                await sync_kb_to_graph(kb_id)
            except Exception:  # noqa: BLE001
                log.warning("Failed to sync KB %s to graph after single upload", kb_id, exc_info=True)
            return docs[0]
        try:
            from ..graph.auto_link import sync_kb_to_graph
            await sync_kb_to_graph(kb_id)
        except Exception:  # noqa: BLE001
            log.warning("Failed to sync KB %s to graph after multi upload", kb_id, exc_info=True)
        return {"documents": docs, "errors": errors}

    try:
        payload = await request.json()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, detail=error_payload("ERR_KB_BODY_INVALID")) from e
    try:
        body = DocIn.model_validate(payload)
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_url=False, include_context=False)) from e
    if kb._is_isolated_vault_source(body.source):
        raise HTTPException(403, detail=error_payload("ERR_PRIVATE_VAULT_ISOLATED", {"path": body.source}))
    doc_res = await kb.add_document(kb_id, body.title, text=body.text, source=body.source)
    try:
        from ..graph.auto_link import sync_kb_to_graph
        await sync_kb_to_graph(kb_id)
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync KB %s to graph after JSON document add", kb_id, exc_info=True)
    return doc_res
