"""知识网 API（SPEC §3）：导出、概念 / 关系 CRUD、学习路径、邻居、洞察、摘要金字塔。"""
from __future__ import annotations

import logging
import time

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from ..errors import error_payload, reraise_app_error
from ..graph import auto_link, curator, pyramid
from ..graph import graph as g

log = logging.getLogger("kw.api.graph")
router = APIRouter(prefix="/api/graph", tags=["graph"])

_AUTO_SYNC_TTL_SEC = 30.0
_last_auto_sync_at: float = 0.0
_last_auto_sync_sig: tuple | None = None


def _sync_source_signature() -> tuple:
    from .. import config as _cfg, db
    n_row = db.q1("SELECT COUNT(*) AS c, COALESCE(MAX(mtime), 0) AS m FROM notes") or {}
    d_row = db.q1("SELECT COUNT(*) AS c, COALESCE(MAX(added), '') AS m FROM documents") or {}
    kb_row = db.q1("SELECT COUNT(*) AS c FROM knowledge_bases") or {}
    c_row = db.q1("SELECT COUNT(*) AS c FROM concepts") or {}
    return (
        str(_cfg.db_path()),
        int(n_row.get("c") or 0),
        round(float(n_row.get("m") or 0), 3),
        int(d_row.get("c") or 0),
        str(d_row.get("m") or ""),
        int(kb_row.get("c") or 0),
        int(c_row.get("c") or 0),
    )


def _sig_key(sig: tuple) -> str:
    return "|".join(str(x) for x in sig[1:])


def _mark_auto_sync_done() -> None:
    global _last_auto_sync_at, _last_auto_sync_sig
    from .. import db
    _last_auto_sync_at = time.monotonic()
    _last_auto_sync_sig = _sync_source_signature()
    try:
        db.set_setting("graph_last_sync_sig", _sig_key(_last_auto_sync_sig))
    except Exception as exc:  # noqa: BLE001
        log.debug("Failed to persist graph_last_sync_sig: %s", exc)


def _is_auto_sync_current(sig: tuple) -> bool:
    if sig == _last_auto_sync_sig:
        return True
    from .. import db
    try:
        saved = db.get_setting("graph_last_sync_sig")
        if isinstance(saved, str) and saved and saved == _sig_key(sig):
            return True
    except Exception as exc:  # noqa: BLE001
        log.debug("Failed to read graph_last_sync_sig: %s", exc)
        return False
    return False


def _require_concept(cid: str) -> dict:
    c = g.get_concept(cid)
    if c is None:
        raise HTTPException(404, detail=error_payload("ERR_GRAPH_CONCEPT_NOT_FOUND", {"id": cid}))
    return c


def _require_link(lid: str) -> dict:
    l = g.get_link(lid)
    if l is None:
        raise HTTPException(404, detail=error_payload("ERR_GRAPH_LINK_NOT_FOUND", {"id": lid}))
    return l


def _split(s: str | None) -> list[str]:
    return [x.strip() for x in (s or "").split(",") if x.strip()]


# ------------------------------------------------------------------ 请求体
class ConceptIn(BaseModel):
    name: str
    subject: str | None = None
    summary: str | None = None
    kind: str = "concept"
    aliases: list[str] | None = None
    note_path: str | None = None
    status: str | None = None


class ConceptPatch(BaseModel):
    name: str | None = None
    subject: str | None = None
    kind: str | None = None
    summary: str | None = None
    aliases: list[str] | None = None
    status: str | None = None
    mastery: float | None = None
    importance: float | None = None
    note_path: str | None = None


class MergeIn(BaseModel):
    keep_id: str
    drop_id: str


class LinkIn(BaseModel):
    src: str
    dst: str
    type: str
    reason: str = ""
    confirmed: bool = True          # 前端手动添加的关系默认视为已确认
    origin: str = "user"
    confidence: float = Field(0.8, ge=0, le=1)


class ConfirmIn(BaseModel):
    ok: bool


class MasteryIn(BaseModel):
    mastery: float
    status: str | None = None
    source: str | None = None
    reason: str | None = None


class ConceptEventIn(BaseModel):
    event_type: str
    note_path: str | None = None
    session_id: str | None = None
    detail: str | None = None
    mastery: float | None = None
    status: str | None = None
    source: str | None = None
    reason: str | None = None
    cause: str | None = None
    question_id: str | None = None


class BuildIn(BaseModel):
    force: bool = False


class SummariesQuery(BaseModel):
    query: str
    budget: int = 800


class SuggestTagsIn(BaseModel):
    path: str


class CurateIn(BaseModel):
    subject: str | None = None
    stage_to_drafts: bool = True


class GraphPatchIn(BaseModel):
    ops: list[dict] = Field(default_factory=list)


# ------------------------------------------------------------------ 导出 / 概念
def _note_node_id(rel_path: str) -> str:
    return g.note_node_id(rel_path)


def _resolve_note_by_node_id(cid: str) -> dict | None:
    if not str(cid or "").startswith("note_"):
        return None
    from .. import db
    from ..vault import store as vault_store
    for r in db.q("SELECT path, title, status, mastery, mtime, frontmatter FROM notes"):
        rel = str(r.get("path") or "")
        if not rel or vault_store.is_isolated_path(rel):
            continue
        if _note_node_id(rel) == cid:
            return r
    return None


@router.get("")
async def export(auto_sync: bool = False, include_untagged_notes: bool = False):
    if auto_sync:
        sig = _sync_source_signature()
        if not _is_auto_sync_current(sig):
            await auto_link.sync_vault_and_kb_to_graph(include_kb=False)
            _mark_auto_sync_done()
        else:
            global _last_auto_sync_sig
            _last_auto_sync_sig = sig
    return Response(
        content=g.export_graph_json(enriched=True, include_untagged_notes=include_untagged_notes),
        media_type="application/json",
    )


@router.get("/tags")
def list_graph_tags():
    """返回全站知识 Tag 词表（含笔记数、学科、掌握度与别名），供笔记端联想复用与自由造 Tag。"""
    return {"tags": g.list_tag_registry()}


@router.post("/sync-sources")
async def sync_sources(include_kb: bool = False):
    """扫描笔记库带 Tag 笔记并清理悬空幽灵节点（默认不灌入 KB 目录，传 include_kb=1 时同步知识库）。"""
    res = await auto_link.sync_vault_and_kb_to_graph(include_kb=include_kb)
    _mark_auto_sync_done()
    return res


@router.get("/for-note")
async def graph_for_note(path: str):
    """获取某篇笔记对应的局部知识脉络子图（供笔记库内的脉络叠览悬浮层使用）。"""
    return await auto_link.subgraph_for_note(path)


@router.get("/concepts/{cid}/source")
def concept_source(cid: str):
    """获取知识脉络节点关联的底层 Markdown 笔记或知识库资料（供知识脉络内的笔记叠览悬浮窗使用）。"""
    nt = _resolve_note_by_node_id(cid)
    if nt is not None:
        from ..vault import store as vault_store
        full = vault_store.read_note(nt["path"])
        return {
            "concept": {"id": cid, "name": nt["title"], "note_path": nt["path"]},
            "source": {
                "kind": "note",
                "path": nt["path"],
                "title": full["title"] if full else nt["title"],
                "content": full["content"] if full else "",
                "body": full["body"] if full else "",
            },
        }
    c = _require_concept(cid)
    return {"concept": c, "source": auto_link.resolve_concept_source(cid)}


@router.get("/concepts")
def concepts(subject: str | None = None, status: str | None = None):
    return g.list_concepts(subject=subject, status=status)


@router.post("/concepts")
async def create_concept(body: ConceptIn):
    return await g.upsert_concept(body.name, body.subject, body.summary, kind=body.kind, aliases=body.aliases,
                                  note_path=body.note_path, status=body.status, source_origin="manual")


@router.get("/concepts/{cid}")
def read_concept(cid: str):
    c = _require_concept(cid)
    return {**c, "links": g.list_links(concept_id=cid)}


@router.put("/concepts/{cid}")
def update_concept(cid: str, body: ConceptPatch):
    _require_concept(cid)
    patch = body.model_dump(exclude_unset=True)
    if "mastery" in patch and patch["mastery"] is not None:
        m_val = patch.pop("mastery")
        st_val = patch.pop("status", None)
        if patch:
            g.update_concept(cid, patch)
        try:
            return g.record_concept_event(
                cid,
                "user_manual_mastery",
                {"mastery": m_val, "status": st_val, "source": "api_concept_patch"},
            )
        except ValueError as e:
            reraise_app_error(e, status_code=400)
    return g.update_concept(cid, patch)


@router.delete("/concepts/{cid}")
def delete_concept(cid: str):
    _require_concept(cid)
    g.delete_concept(cid)
    return {"ok": True}


@router.post("/concepts/merge")
def merge(body: MergeIn):
    _require_concept(body.keep_id)
    _require_concept(body.drop_id)
    return g.merge_concepts(body.keep_id, body.drop_id)


@router.put("/concepts/{cid}/mastery")
def mastery(cid: str, body: MasteryIn):
    src = str(body.source or "ui_manual").strip() or "ui_manual"
    nt = _resolve_note_by_node_id(cid)
    if nt is not None:
        from ..vault import store as vault_store
        m_val = round(max(0.0, min(1.0, float(body.mastery))), 3)
        st = body.status or ("mastered" if m_val >= g.MASTERED_AT else "review" if m_val >= 0.45 else "learning" if m_val > 0 else "new")
        vault_store.update_frontmatter(nt["path"], {"status": st, "mastery": m_val})
        matched_c = g.find_primary_concept_for_note(nt["path"], nt["title"])
        if matched_c:
            g.record_concept_event(
                matched_c["id"],
                "user_manual_mastery",
                {"mastery": m_val, "status": st, "source": src, "reason": body.reason or "", "note_path": nt["path"]},
            )
        return {
            "id": cid,
            "name": nt["title"],
            "status": st,
            "mastery": m_val,
            "note_path": nt["path"],
            "attribution_source": src,
        }
    _require_concept(cid)
    try:
        return g.record_concept_event(
            cid,
            "user_manual_mastery",
            {"mastery": body.mastery, "status": body.status, "source": src, "reason": body.reason or ""},
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/concepts/{cid}/events")
def list_concept_events(cid: str):
    _require_concept(cid)
    return {
        "events": g.get_concept_events(cid),
        "mastery_requirements": g.compute_mastery_requirements(cid),
    }


@router.post("/concepts/{cid}/events")
def add_concept_event(cid: str, body: ConceptEventIn):
    _require_concept(cid)
    payload = {k: v for k, v in body.model_dump().items() if k != "event_type" and v is not None and v != ""}
    try:
        return g.record_concept_event(cid, body.event_type, payload)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/concepts/event-by-name")
def add_concept_event_by_name(body: dict):
    name = str(body.get("name") or "").strip()
    etype = str(body.get("event_type") or "").strip()
    if not name or not etype:
        raise HTTPException(400, detail=error_payload("ERR_GRAPH_EVENT_PARAMS_REQUIRED"))
    res = g.record_event_by_name(name, etype, body.get("payload") or {})
    return {"ok": True, "matched": res is not None, "concept": res}


# ------------------------------------------------------------------ 关系
@router.get("/links")
def links(concept_id: str | None = None, confirmed: bool | None = None):
    return g.list_links(concept_id=concept_id, confirmed=confirmed)


@router.post("/links")
def create_link(body: LinkIn):
    return g.add_link(body.src, body.dst, body.type, reason=body.reason, confirmed=body.confirmed,
                      origin=body.origin, confidence=body.confidence)


@router.put("/links/{lid}/confirm")
def confirm(lid: str, body: ConfirmIn):
    _require_link(lid)
    link = g.confirm_link(lid, body.ok)
    return {"ok": True, "link": link, "deleted": link is None}


@router.post("/links/{lid}/invalidate")
def invalidate(lid: str):
    _require_link(lid)
    return g.invalidate_link(lid)


@router.delete("/links/{lid}")
def delete_link(lid: str):
    _require_link(lid)
    g.delete_link(lid)
    return {"ok": True}


# ------------------------------------------------------------------ 图算法
@router.get("/path")
def path(target: str):
    _require_concept(target)
    ids = g.learning_path(target)
    return {"target": target, "path": ids, "concepts": [g.get_concept(i) for i in ids]}


@router.get("/neighbors")
def neighbors(id: str, hops: int = 1, types: str | None = None):
    _require_concept(id)
    return g.neighbors(id, types=_split(types) or None, hops=hops)


@router.get("/subgraph")
def subgraph(seeds: str, k: int = 15):
    sub = g.subgraph(_split(seeds), k=k)
    return {**sub, "compact": g.serialize_compact(sub)}


@router.get("/zpd")
def zpd(topics: str, hops: int = 1):
    ids = g.zpd(_split(topics), hops=hops)
    return {"ids": ids, "concepts": [g.get_concept(i) for i in ids]}


@router.get("/communities")
def communities():
    return g.communities()


@router.get("/insights")
def insights(limit: int = 5):
    return g.insights(limit=limit)


@router.get("/confusable-pairs")
def confusable_pairs(limit: int = 6):
    """识别图谱中易混概念对（委托 graph.confusable_pairs 单一领域实现）。"""
    return g.confusable_pairs(limit=limit)


# ------------------------------------------------------------------ 摘要金字塔
@router.post("/pyramid/build")
async def build(body: BuildIn | None = None):
    return await pyramid.build_pyramid(force=bool(body and body.force))


@router.get("/summaries")
@router.get("/pyramid/summaries")
def summaries(level: int | None = None):
    rows = pyramid.get_summaries(level)
    return [
        {**r, "summary": r.get("text") or "", "subject": r.get("title") or r.get("key") or ""}
        for r in rows
    ]


@router.post("/summaries/for")
async def summaries_for(body: SummariesQuery):
    return await pyramid.summaries_for(body.query, body.budget)


# ------------------------------------------------------------------ 常量窗口 AI 图谱治理与健康体检
@router.get("/health")
def graph_health():
    """零 LLM 图谱健康度体检（悬空笔记、孤立率、prereq 环路、毛线球枢纽与重复 Tag 候选）。"""
    return curator.graph_health()


@router.post("/suggest-tags")
async def suggest_tags_for_note(body: SuggestTagsIn):
    """写时 O(1) 常量窗口局部对齐：为笔记推荐复用已有 Tag、可造新 Tag 与关联边。"""
    try:
        return await curator.suggest_tags_and_links_for_note(body.path)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/curate")
async def curate_graph(body: CurateIn | None = None):
    """按脏社区常量窗口触发 AI 图谱整理，默认生成 graph_patch 草稿待用户确认。"""
    b = body or CurateIn()
    return await curator.curate_dirty_communities(subject=b.subject, stage_to_drafts=b.stage_to_drafts)


@router.post("/patches/apply")
def apply_graph_patches(body: GraphPatchIn):
    """经确定性 DAG / 度数硬护栏二次校验后原子执行图谱补丁操作。"""
    return curator.apply_graph_patch_ops(body.ops)
