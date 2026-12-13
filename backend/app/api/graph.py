"""知识网 API（SPEC §3）：导出、概念 / 关系 CRUD、学习路径、邻居、洞察、摘要金字塔。"""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..errors import error_payload, reraise_app_error
from ..graph import auto_link, curator, pyramid
from ..graph import graph as g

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


def _mark_auto_sync_done() -> None:
    global _last_auto_sync_at, _last_auto_sync_sig
    _last_auto_sync_at = time.monotonic()
    _last_auto_sync_sig = _sync_source_signature()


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
    import hashlib
    return "note_" + hashlib.sha1(str(rel_path).encode("utf-8")).hexdigest()[:12]


def _resolve_note_by_node_id(cid: str) -> dict | None:
    if not str(cid or "").startswith("note_"):
        return None
    from .. import db
    from ..vault import store as vault_store
    for r in db.q("SELECT path, title, status, mastery, mtime, frontmatter FROM notes"):
        rel = str(r.get("path") or "")
        if not rel or rel.startswith(("_memories/", "_inbox/")) or vault_store.is_private_path(rel):
            continue
        if _note_node_id(rel) == cid:
            return r
    return None


@router.get("")
async def export(auto_sync: bool = False, include_untagged_notes: bool = False):
    if auto_sync:
        sig = _sync_source_signature()
        now_m = time.monotonic()
        if sig != _last_auto_sync_sig or (now_m - _last_auto_sync_at) >= _AUTO_SYNC_TTL_SEC:
            await auto_link.sync_vault_and_kb_to_graph(include_kb=False)
            _mark_auto_sync_done()
    data = g.export_graph()
    # 为每个概念/Tag 节点挂载多对多关联笔记清单（concept_notes），并按需并入笔记双链次序与同标签边
    from .. import config as _cfg, db
    from ..vault import store as vault_store
    kb_titles = {
        str(r["t"]).strip().casefold()
        for r in db.q("SELECT replace(title, '.md', '') AS t FROM documents UNION SELECT name AS t FROM knowledge_bases")
        if r.get("t")
    }
    raw_notes = db.q("SELECT path, title, status, mastery, mtime, frontmatter, tags, headings FROM notes ORDER BY mtime ASC, path ASC")
    active_notes: list[dict] = []
    note_by_path_ci: dict[str, dict] = {}
    note_titles: dict[str, str] = {}
    for r in raw_notes:
        rel = str(r.get("path") or "")
        if not rel or rel.startswith(("_memories/", "_inbox/")) or vault_store.is_isolated_path(rel):
            continue
        fm = _cfg.loads(r.get("frontmatter"), {}) or {}
        if fm.get("archived"):
            continue
        raw_tags = [str(x).strip().lstrip("#") for x in (_cfg.loads(r.get("tags"), []) or []) if str(x).strip()]
        raw_hs = [
            str(h.get("text") or "").strip()
            for h in (_cfg.loads(r.get("headings"), []) or [])[:8]
            if isinstance(h, dict) and str(h.get("text") or "").strip()
        ]
        item = {
            "path": rel,
            "title": str(r.get("title") or rel.rsplit("/", 1)[-1].removesuffix(".md")),
            "status": str(fm.get("status") or r.get("status") or "learning"),
            "mastery": float(r.get("mastery") or 0.0),
            "mtime": float(r.get("mtime") or 0.0),
            "tags": raw_tags,
            "headings": raw_hs,
        }
        active_notes.append(item)
        note_by_path_ci[rel.casefold()] = item
        t_low = item["title"].strip().casefold()
        if t_low and t_low not in note_titles:
            note_titles[t_low] = rel

    # 加载 concept_notes 多对多映射（过滤已删/私密/归档笔记）
    cn_by_cid: dict[str, list[dict]] = {}
    for cn in db.q("SELECT concept_id, note_path, tag_name FROM concept_notes ORDER BY created DESC"):
        p_raw = str(cn.get("note_path") or "").strip()
        if not p_raw or vault_store.is_isolated_path(p_raw):
            continue
        nt_meta = note_by_path_ci.get(p_raw.casefold())
        if not nt_meta:
            continue
        cid_s = str(cn["concept_id"])
        cn_by_cid.setdefault(cid_s, []).append({
            "path": nt_meta["path"],
            "title": nt_meta["title"],
            "mtime": nt_meta["mtime"],
            "tag_name": cn.get("tag_name") or "",
            "tags": nt_meta["tags"],
        })

    # 加载网课绑定标签映射（供图谱抽屉直接跳转到对应网课）
    lessons_by_tag_ci: dict[str, list[dict]] = {}
    for ml in db.q("SELECT id, title, tags_json, duration_sec, playback_sec, chapters_json, completed_chapters_json FROM media_lessons ORDER BY updated DESC"):
        mtags = _cfg.loads(ml.get("tags_json"), []) or []
        if not mtags:
            continue
        chs = _cfg.loads(ml.get("chapters_json"), []) or []
        done_chs = _cfg.loads(ml.get("completed_chapters_json"), []) or []
        dur = float(ml.get("duration_sec") or 0)
        psec = float(ml.get("playback_sec") or 0)
        if chs:
            prog_pct = min(100, round(100.0 * len([x for x in done_chs if isinstance(x, int) and 0 <= x < len(chs)]) / max(1, len(chs))))
        elif dur > 0:
            prog_pct = min(100, round(100.0 * psec / dur))
        else:
            prog_pct = 0
        l_item = {"id": ml["id"], "title": ml["title"], "progress_pct": int(prog_pct)}
        for tg in mtags:
            tg_clean = str(tg or "").strip().lstrip("#")
            if not tg_clean:
                continue
            leaf = tg_clean.rsplit("/", 1)[-1].strip().casefold()
            for key_ci in {tg_clean.casefold(), leaf}:
                if key_ci:
                    arr = lessons_by_tag_ci.setdefault(key_ci, [])
                    if not any(x["id"] == l_item["id"] for x in arr):
                        arr.append(l_item)

    nodes = list(data.get("nodes") or [])
    links = list(data.get("links") or [])
    raw_concept_meta = {c["id"]: c for c in g.list_concepts()}
    attr_map = g.batch_mastery_attribution(nodes)
    path_to_node_ids: dict[str, list[str]] = {}
    for n in nodes:
        meta_c = raw_concept_meta.get(n["id"]) or {}
        if meta_c.get("note_path") is not None:
            n.setdefault("note_path", meta_c.get("note_path"))
        n.setdefault("source_origin", meta_c.get("source_origin") or "legacy")
        if meta_c.get("updated"):
            n.setdefault("updated", meta_c.get("updated"))
        if n["id"] in attr_map:
            n.update(attr_map[n["id"]])
        n_low = str(n.get("name") or "").strip().casefold()
        if n.get("note_path") and vault_store.is_isolated_path(str(n["note_path"])):
            n["note_path"] = None
        if n.get("note_path") and str(n["note_path"]).casefold() not in note_by_path_ci:
            # 笔记已删/归档时隐藏死路径
            n["note_path"] = None

        linked_list = list(cn_by_cid.get(n["id"]) or [])
        if n.get("note_path"):
            p_ci = str(n["note_path"]).casefold()
            if p_ci in note_by_path_ci and not any(x["path"].casefold() == p_ci for x in linked_list):
                nt_m = note_by_path_ci[p_ci]
                linked_list.insert(0, {"path": nt_m["path"], "title": nt_m["title"], "mtime": nt_m["mtime"], "tag_name": n.get("name") or "", "tags": nt_m["tags"]})
        elif linked_list:
            n["note_path"] = linked_list[0]["path"]

        n["linked_notes"] = linked_list
        n["note_count"] = len(linked_list)
        n["linked_lessons"] = list(lessons_by_tag_ci.get(n_low) or [])
        if linked_list:
            n["source_kind"] = "note"
            n["note_mtime"] = max(x["mtime"] for x in linked_list)
            merged_tags = list(dict.fromkeys(tg for x in linked_list for tg in (x.get("tags") or [])))
            n["tags"] = merged_tags
            p0_ci = linked_list[0]["path"].casefold()
            if p0_ci in note_by_path_ci:
                n["headings"] = note_by_path_ci[p0_ci]["headings"]
            for ln_item in linked_list:
                path_to_node_ids.setdefault(ln_item["path"].casefold(), []).append(n["id"])
        elif n_low in note_titles:
            n["note_path"] = note_titles[n_low]
            n["source_kind"] = "note"
            p_ci = str(n["note_path"]).casefold()
            if p_ci in note_by_path_ci:
                nt_m = note_by_path_ci[p_ci]
                n["linked_notes"] = [{"path": nt_m["path"], "title": nt_m["title"], "mtime": nt_m["mtime"], "tag_name": n.get("name") or "", "tags": nt_m["tags"]}]
                n["note_count"] = 1
                n["note_mtime"] = nt_m["mtime"]
                n["tags"] = nt_m["tags"]
                n["headings"] = nt_m["headings"]
                path_to_node_ids.setdefault(p_ci, []).append(n["id"])
        elif n_low in kb_titles or str(n.get("source_origin") or "") == "kb_catalog":
            n["source_kind"] = "kb"
        else:
            n["source_kind"] = None

    # 默认遵循 Tag 驱动纯净原则：无 Tag 笔记不强行生成虚拟节点；仅当显式开启 include_untagged_notes=1 时并入
    if include_untagged_notes:
        existing_ids = {n["id"] for n in nodes}
        for nt in active_notes:
            p_ci = nt["path"].casefold()
            if p_ci in path_to_node_ids:
                continue
            nid = _note_node_id(nt["path"])
            if nid in existing_ids:
                path_to_node_ids.setdefault(p_ci, []).append(nid)
                continue
            folder = nt["path"].rsplit("/", 1)[0] if "/" in nt["path"] else "我的笔记"
            st = nt["status"] if nt["status"] in ("mastered", "learning", "review") else "learning"
            mastery_val = nt["mastery"] if nt["mastery"] > 0 else (0.9 if st == "mastered" else 0.6 if st == "review" else 0.3)
            nodes.append({
                "id": nid,
                "name": nt["title"],
                "subject": folder,
                "kind": "note",
                "summary": f"笔记文件：{nt['path']}",
                "aliases": [],
                "status": st,
                "mastery": mastery_val,
                "importance": 0.65,
                "note_path": nt["path"],
                "note_mtime": nt["mtime"],
                "tags": nt["tags"],
                "headings": nt["headings"],
                "linked_notes": [{"path": nt["path"], "title": nt["title"], "mtime": nt["mtime"], "tag_name": "", "tags": nt["tags"]}],
                "note_count": 1,
                "source_kind": "note",
            })
            existing_ids.add(nid)
            path_to_node_ids.setdefault(p_ci, []).append(nid)

    # 并入笔记双链引用顺序（note_links），保留笔记内出现先后次序 order_idx
    existing_pair_types: dict[tuple[str, str], dict] = {}
    for l in links:
        existing_pair_types[(l["src"], l["dst"])] = l
    nl_rows = db.q(
        "SELECT rowid AS ord, src, dst_path, target, anchor FROM note_links "
        "WHERE dst_path IS NOT NULL AND dst_path != '' ORDER BY src ASC, rowid ASC"
    )
    per_src_order: dict[str, int] = {}
    for row in nl_rows:
        src_p = str(row.get("src") or "").casefold()
        dst_p = str(row.get("dst_path") or "").casefold()
        if not src_p or not dst_p or src_p == dst_p:
            continue
        src_ids = list(dict.fromkeys(path_to_node_ids.get(src_p) or []))
        dst_ids = list(dict.fromkeys(path_to_node_ids.get(dst_p) or []))
        if not src_ids or not dst_ids:
            continue
        dst_set = set(dst_ids)
        src_set = set(src_ids)
        src_only = [cid for cid in src_ids if cid not in dst_set]
        dst_only = [cid for cid in dst_ids if cid not in src_set]
        src_id = src_only[0] if src_only else src_ids[0]
        dst_candidates = [cid for cid in (dst_only or dst_ids) if cid != src_id]
        if not dst_candidates:
            continue
        dst_id = dst_candidates[0]
        ord_idx = per_src_order.get(src_id, 0)
        per_src_order[src_id] = ord_idx + 1
        anchor_txt = str(row.get("anchor") or "").strip()
        pair = (src_id, dst_id)
        if pair in existing_pair_types:
            existing_pair_types[pair]["has_note_link"] = True
            existing_pair_types[pair].setdefault("order_idx", ord_idx)
            if anchor_txt and not existing_pair_types[pair].get("anchor"):
                existing_pair_types[pair]["anchor"] = anchor_txt
            continue
        target_disp = f"{row.get('target') or ''}{('#' + anchor_txt) if anchor_txt else ''}"
        link_obj = {
            "id": f"nlink_{src_id}_{dst_id}",
            "src": src_id,
            "dst": dst_id,
            "type": "note_link",
            "reason": f"笔记索引引用 [[{target_disp}]]",
            "anchor": anchor_txt or None,
            "confirmed": True,
            "origin": "note",
            "confidence": 1.0,
            "order_idx": ord_idx,
            "has_note_link": True,
        }
        links.append(link_obj)
        existing_pair_types[pair] = link_obj

    # 同一篇笔记挂载多个 Tag 时，在共现 Tag 概念间派生轻关联边（relates）
    for nt in active_notes:
        cids = list(dict.fromkeys(path_to_node_ids.get(nt["path"].casefold()) or []))
        if len(cids) < 2 or len(cids) > 8:
            continue
        for i in range(len(cids)):
            for j in range(i + 1, len(cids)):
                a_id, b_id = cids[i], cids[j]
                if (a_id, b_id) in existing_pair_types or (b_id, a_id) in existing_pair_types:
                    continue
                tlink = {
                    "id": f"tlink_{a_id}_{b_id}",
                    "src": a_id,
                    "dst": b_id,
                    "type": "relates",
                    "reason": f"共现于笔记《{nt['title']}》",
                    "tag": nt["title"],
                    "confirmed": True,
                    "origin": "tag_cooccur",
                    "confidence": 0.84,
                }
                links.append(tlink)
                existing_pair_types[(a_id, b_id)] = tlink

    data["nodes"] = nodes
    data["links"] = links
    return data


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
    """P1-2 实验特性：识别图谱中易混概念对（similar/contrast 连边或同学科低掌握度相近概念），供成对辨析复习。"""
    concepts = [c for c in g.list_concepts() if c.get("kind") != "idea"]
    by_id = {c["id"]: c for c in concepts}
    links = g.list_links()
    pairs: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()

    # 1) 显式 similar / contrast 关系优先
    for lk in links:
        if lk.get("type") in ("similar", "contrast"):
            a = by_id.get(lk["src"])
            b = by_id.get(lk["dst"])
            if not a or not b or a["id"] == b["id"]:
                continue
            key = tuple(sorted((a["id"], b["id"])))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            pairs.append({
                "id": f"cp_{a['id'][:6]}_{b['id'][:6]}",
                "a": a,
                "b": b,
                "edge_type": lk.get("type"),
                "reason": lk.get("reason") or ("概念相似，容易混淆边界条件" if lk.get("type") == "similar" else "核心对比概念，适合成对辨析"),
                "experimental": True,
            })

    # 2) 补齐同学科下掌握度偏低的成对概念
    by_subj: dict[str, list[dict]] = {}
    for c in concepts:
        by_subj.setdefault(c.get("subject") or "综合", []).append(c)
    for subj, arr in by_subj.items():
        if len(pairs) >= limit:
            break
        arr.sort(key=lambda x: float(x.get("mastery") or 0))
        for i in range(0, len(arr) - 1, 2):
            if len(pairs) >= limit:
                break
            a, b = arr[i], arr[i + 1]
            key = tuple(sorted((a["id"], b["id"])))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            pairs.append({
                "id": f"cp_{a['id'][:6]}_{b['id'][:6]}",
                "a": a,
                "b": b,
                "edge_type": "subject_pair",
                "reason": f"同属「{subj}」且均待巩固，建议对比两者定义、适用前提与典型差异",
                "experimental": True,
            })

    return {"experimental": True, "pairs": pairs[:limit]}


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
