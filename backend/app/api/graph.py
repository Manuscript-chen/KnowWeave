"""知识网 API（SPEC §3）：导出、概念 / 关系 CRUD、学习路径、邻居、洞察、摘要金字塔。"""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..errors import error_payload, reraise_app_error
from ..graph import auto_link, pyramid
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
async def export(auto_sync: bool = False):
    if auto_sync:
        sig = _sync_source_signature()
        now_m = time.monotonic()
        if sig != _last_auto_sync_sig or (now_m - _last_auto_sync_at) >= _AUTO_SYNC_TTL_SEC:
            await auto_link.sync_vault_and_kb_to_graph()
            _mark_auto_sync_done()
    data = g.export_graph()
    # 为每个节点标注底层来源类型（note / kb / none），并把用户笔记与双链索引顺序（note_links）并入图谱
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
        if not rel or rel.startswith(("_memories/", "_inbox/")) or vault_store.is_private_path(rel):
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

    nodes = list(data.get("nodes") or [])
    links = list(data.get("links") or [])
    attr_map = g.batch_mastery_attribution(nodes)
    path_to_node_id: dict[str, str] = {}
    for n in nodes:
        if n["id"] in attr_map:
            n.update(attr_map[n["id"]])
        n_low = str(n.get("name") or "").strip().casefold()
        if n.get("note_path") and vault_store.is_private_path(str(n["note_path"])):
            n["note_path"] = None
        if n.get("note_path"):
            n["source_kind"] = "note"
        elif n_low in note_titles:
            n["note_path"] = note_titles[n_low]
            n["source_kind"] = "note"
        elif n_low in kb_titles:
            n["source_kind"] = "kb"
        else:
            n["source_kind"] = None
        if n.get("note_path"):
            p_ci = str(n["note_path"]).casefold()
            if p_ci not in path_to_node_id:
                path_to_node_id[p_ci] = n["id"]
            if p_ci in note_by_path_ci:
                n["note_mtime"] = note_by_path_ci[p_ci]["mtime"]
                n["tags"] = note_by_path_ci[p_ci]["tags"]
                n["headings"] = note_by_path_ci[p_ci]["headings"]

    # 确保每一篇未归档用户笔记都在知识网中可见，方便脉络树按笔记双链索引顺序展开
    existing_ids = {n["id"] for n in nodes}
    for nt in active_notes:
        p_ci = nt["path"].casefold()
        if p_ci in path_to_node_id:
            continue
        nid = _note_node_id(nt["path"])
        if nid in existing_ids:
            path_to_node_id[p_ci] = nid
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
            "source_kind": "note",
        })
        existing_ids.add(nid)
        path_to_node_id[p_ci] = nid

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
        src_id = path_to_node_id.get(src_p)
        dst_id = path_to_node_id.get(dst_p)
        if not src_id or not dst_id or src_id == dst_id:
            continue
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

    # 共享 #标签 互查连边（跳过覆盖过广的泛标签 > 12 篇，每个标签最多连接前 6 篇避免视觉拥挤）
    tag_buckets: dict[str, list[str]] = {}
    for nt in active_notes:
        nid = path_to_node_id.get(nt["path"].casefold())
        if not nid:
            continue
        for tg in nt.get("tags") or []:
            k = tg.casefold()
            if k:
                tag_buckets.setdefault(k, []).append((nid, tg))
    for k, items in tag_buckets.items():
        uniq_nids: list[tuple[str, str]] = []
        seen_n = set()
        for nid, orig_tg in items:
            if nid not in seen_n:
                seen_n.add(nid)
                uniq_nids.append((nid, orig_tg))
        if len(uniq_nids) < 2 or len(uniq_nids) > 12:
            continue
        orig_label = uniq_nids[0][1]
        for i in range(min(len(uniq_nids), 6)):
            for j in range(i + 1, min(len(uniq_nids), 6)):
                a_id, b_id = uniq_nids[i][0], uniq_nids[j][0]
                if (a_id, b_id) in existing_pair_types or (b_id, a_id) in existing_pair_types:
                    continue
                tlink = {
                    "id": f"tlink_{a_id}_{b_id}",
                    "src": a_id,
                    "dst": b_id,
                    "type": "relates",
                    "reason": f"共享标签 #{orig_label}",
                    "tag": orig_label,
                    "confirmed": True,
                    "origin": "tag",
                    "confidence": 0.82,
                }
                links.append(tlink)
                existing_pair_types[(a_id, b_id)] = tlink

    data["nodes"] = nodes
    data["links"] = links
    return data


@router.post("/sync-sources")
async def sync_sources():
    """扫描笔记库与知识库，自动生成并补齐知识脉络节点与连边。"""
    res = await auto_link.sync_vault_and_kb_to_graph()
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
                                  note_path=body.note_path, status=body.status)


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
