"""对话 API：会话 CRUD、流式发送（SSE）、重新生成、编辑、取消、工具审批、结束总结、草稿、学习信号。"""
from __future__ import annotations

import json

import base64

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from ..harness import agent, context as ctxeng, session_end, sessions
from ..rag import ingest

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _sse(gen):
    async def stream():
        async for ev in gen:
            yield f"event: {ev.get('type', 'message')}\ndata: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class SessionIn(BaseModel):
    title: str | None = None
    mode: str | None = None
    persona_id: str | None = None
    model_id: str | None = None
    memory_strategy: str | None = None
    kb_ids: list[str] | None = None
    settings: dict | None = None
    topic: str | None = None
    reuse_existing: bool | None = None
    archived: int | None = None
    pinned: int | None = None
    meta: dict | None = None
    summary: str | None = None


@router.get("/sessions")
def list_sessions(archived: bool = False, q: str | None = None):
    return sessions.list_sessions(archived, q)


@router.post("/sessions")
def create_session(s: SessionIn):
    d = s.model_dump(exclude_none=True)
    d.pop("archived", None)
    d.pop("pinned", None)
    d.pop("meta", None)
    d.pop("summary", None)
    return sessions.create_session(**d)


@router.get("/sessions/{sid}")
def get_session(sid: str):
    s = sessions.get_session(sid)
    if not s:
        raise HTTPException(404, "会话不存在")
    return s


@router.put("/sessions/{sid}")
def update_session(sid: str, s: SessionIn):
    if not sessions.get_session(sid):
        raise HTTPException(404, "会话不存在")
    ctxeng.invalidate(sid)
    d = s.model_dump(exclude_none=True)
    d.pop("reuse_existing", None)
    return sessions.update_session(sid, d)


@router.delete("/sessions/{sid}")
def delete_session(sid: str):
    sessions.delete_session(sid)
    return {"ok": True}


@router.post("/sessions/{sid}/distill-handoff")
async def distill_handoff(sid: str, body: dict | None = None):
    """将源会话与附件精炼为 ~300-420 字结构化承接摘要，供分叉或逻辑梳理新会话节省上下文使用。"""
    b = body or {}
    return await session_end.distill_session_handoff(
        sid,
        upto_message_id=b.get("upto_message_id"),
        focus=str(b.get("focus") or "fork"),
    )


@router.post("/sessions/{sid}/fork")
async def fork(sid: str, body: dict | None = None):
    b = body or {}
    compact = bool(b.get("compact", True))
    distilled_summary = b.get("distilled_summary")
    if compact and not distilled_summary:
        try:
            d = await session_end.distill_session_handoff(
                sid,
                upto_message_id=b.get("upto_message_id"),
                focus="fork",
            )
            distilled_summary = d.get("digest") or None
        except Exception:  # noqa: BLE001
            distilled_summary = None
    return sessions.fork_session(
        sid,
        upto_message_id=b.get("upto_message_id"),
        title=b.get("title"),
        mode=b.get("mode"),
        persona_id=b.get("persona_id"),
        model_id=b.get("model_id"),
        memory_strategy=b.get("memory_strategy"),
        compact=compact,
        distilled_summary=distilled_summary,
    )


@router.get("/sessions/{sid}/subsessions")
def subsessions(sid: str):
    return sessions.list_subsessions(sid)


@router.get("/sessions/{sid}/messages")
def messages(sid: str, include_tools: bool = True):
    rows = sessions.list_messages(sid)
    return rows if include_tools else [r for r in rows if r["role"] in ("user", "assistant")]


@router.get("/sessions/{sid}/export", response_class=PlainTextResponse)
def export(sid: str):
    return sessions.export_markdown(sid)


@router.get("/sessions/{sid}/context")
def context_report(sid: str):
    rep = dict(ctxeng.last_report(sid) or {})
    s = sessions.get_session(sid)
    if s and (s.get("meta") or {}).get("context_usage"):
        rep["context_usage"] = s["meta"]["context_usage"]
    return rep


class LogicDagPatchIn(BaseModel):
    positions: dict[str, dict[str, float]] | None = None
    toggle_edge: str | None = None
    add_edge: dict | None = None
    remove_edge: str | None = None
    add_clip: dict | None = None
    remove_clip: str | None = None
    focus_node_id: str | None = None
    reset_layout: bool = False


class LogicBranchSessionIn(BaseModel):
    node_id: str | None = None
    step_title: str | None = None
    message_id: str | None = None
    quote: str | None = None
    title: str | None = None


class LogicLinkSessionIn(BaseModel):
    target_session_id: str
    from_node_id: str | None = None
    label: str | None = None


class CarrySummaryIn(BaseModel):
    summary_markdown: str = ""
    focus_topic: str = ""
    source_session_id: str = ""
    note_path: str = ""
    finalized_chain: dict | None = None
    ask_ai_opening: bool = True


_GENERIC_HEADING_RE = re.compile(
    r"^(?:核心直觉(?:一句话)?|一句话(?:总结|直觉|核心)?|主线\s*\d*|总结|小结|思考|延伸|下一步|复习建议|引言|概述|前言|结论)$"
) if "re" in globals() else None


def _build_session_logic_dag(sid: str) -> dict:
    """提炼当前会话的精简「关键知识逻辑链 (Macro Key Logic DAG + Expandable Micro Steps + Multi-Session Links)」。"""
    import re
    from ..graph import graph as G
    from ..harness import expression as _expr, plugins as pl_mod

    s = sessions.get_session(sid)
    if not s:
        raise HTTPException(404, "会话不存在")

    pl_info = pl_mod.get_plugin("knowledge-logic-dag") or {}
    plugin_enabled = bool(pl_info.get("enabled", 1))
    plugin_cfg = pl_info.get("config") or {}

    s_meta = dict(s.get("meta") or {})
    dag_state = dict(s_meta.get("logic_dag_state") or {})
    saved_pos: dict = {
        k: v
        for k, v in dict(dag_state.get("positions") or {}).items()
        if not str(k).startswith("seed_")
    }
    pruned_set: set[str] = set(dag_state.get("pruned_edges") or [])
    custom_edges: list[dict] = list(dag_state.get("custom_edges") or [])
    clip_nodes: list[dict] = list(dag_state.get("clip_nodes") or [])
    linked_sessions_raw: list[dict] = list(dag_state.get("linked_sessions") or [])
    branch_origin: dict | None = s_meta.get("branch_origin") if isinstance(s_meta.get("branch_origin"), dict) else None
    focus_nid: str | None = dag_state.get("focus_node_id") or None

    msgs = sessions.list_messages(sid)
    all_concepts = G.list_concepts()
    generic_re = re.compile(
        r"^(?:核心直觉(?:一句话)?|核心结论|一句话(?:总结|直觉|核心|结论)?|主线\s*\d*|总结|小结|本节小结|小测验|随堂测验|思考|延伸|下一步|复习建议|引言|概述|前言|结论)$"
    )
    conversational_q_re = re.compile(
        r"(?:你现在|我觉得|感受不到|会不会|太快|太慢|太难|继续|接着讲|再讲|明白|好的|谢谢|为什么这么|怎么理解这个)"
    )

    sess_topic_hint = str(s.get("title") or "")

    def readable_math_txt(raw: str) -> str:
        t, _ = _expr.sanitize_learner_text(str(raw or ""), user_text=sess_topic_hint)
        t = re.sub(r"\\text\{([^{}]*)\}", r"\1", t)
        t = re.sub(r"\\(?:mathcal|mathbf|mathrm|mathbb)\{([^{}]*)\}", r"\1", t)
        rep_map = [
            (r"\\times\b", "×"),
            (r"\\cdot\b", "·"),
            (r"\\infty\b", "∞"),
            (r"\\(?:le|leq)\b", "≤"),
            (r"\\(?:ge|geq)\b", "≥"),
            (r"\\neq\b", "≠"),
            (r"\\(?:to|rightarrow)\b", "→"),
            (r"\\leftrightarrow\b", "↔"),
            (r"\\approx\b", "≈"),
            (r"\\in\b", "∈"),
            (r"\\subseteq\b", "⊆"),
            (r"\\pm\b", "±"),
        ]
        for pat, val in rep_map:
            t = re.sub(pat, val, t)
        t = t.replace("$$", "").replace("$", "")
        t = re.sub(r"[「」『』［］]", "", t)
        t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t).replace("**", "")
        t = re.sub(r"`([^`]+)`", r"\1", t)
        t = re.sub(r"^#{1,6}\s*", "", t)
        t = re.sub(r"\s+", " ", t).strip()
        return t

    def clean_keep_math(raw: str) -> str:
        t, _ = _expr.sanitize_learner_text(str(raw or ""), user_text=sess_topic_hint)
        t = re.sub(r"[「」『』［］]", "", t)
        t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t).replace("**", "")
        t = re.sub(r"^#{1,6}\s*", "", t)
        t = re.sub(r"\s+", " ", t).strip()
        return t

    def strip_num_prefix(h: str) -> str:
        return re.sub(r"^(?:主线\s*\d+[\.、：:\s—-]*|\d+[\.、]\s*|[一二三四五六七八九十]+[、\.]\s*)", "", h).strip()

    def distill_question_topic(question_txt: str) -> str:
        q = readable_math_txt(re.sub(r"^/\S+\s*", "", question_txt))
        q = re.sub(
            r"^(?:我(?:现在|今天|想|要|准备)*(?:学习|学一下|学|了解|复习|看看)|请(?:用[^\s，,]+)?(?:帮我|为我|带我)?(?:详细|深入|一步步)?(?:讲讲|讲透|解释|梳理|拆解|分析|说明|看看|学习|围绕))\s*",
            "",
            q,
        )
        q = q.replace("里面的", "中的").replace("里边的", "中的")
        q = re.split(r"[，,。？?；;\n]", q)[0].strip()
        return q[:24].strip()

    def distill_macro_turn_title(question_txt: str, lesson_title: str, sub_headings: list[str], first_para: str) -> str:
        lt = strip_num_prefix(readable_math_txt(lesson_title))
        if 3 <= len(lt) <= 26 and not generic_re.match(lt):
            return lt
        q_topic = distill_question_topic(question_txt)
        is_conv_q = bool(conversational_q_re.search(question_txt)) or len(q_topic) > 14 or len(q_topic) < 2
        meaningful_subs = []
        for sh in sub_headings:
            cleaned = strip_num_prefix(readable_math_txt(sh))
            cleaned = re.split(r"[—\-：:（(]", cleaned)[0].strip()
            if 2 <= len(cleaned) <= 22 and not generic_re.match(cleaned):
                meaningful_subs.append(cleaned)
        if meaningful_subs:
            if not is_conv_q and q_topic:
                sub0 = meaningful_subs[0]
                if q_topic in sub0 or sub0 in q_topic:
                    if len(meaningful_subs) >= 2 and len(f"{sub0}与{meaningful_subs[1]}") <= 26:
                        return f"{sub0}与{meaningful_subs[1]}"
                    return sub0 if len(sub0) >= len(q_topic) else q_topic
                combined = f"{q_topic} · {sub0}"
                if len(combined) <= 26:
                    return combined
            if len(meaningful_subs) >= 2 and len(f"{meaningful_subs[0]} · {meaningful_subs[1]}") <= 28:
                return f"{meaningful_subs[0]} · {meaningful_subs[1]}"
            return meaningful_subs[0][:26]
        if q_topic and not is_conv_q:
            return q_topic[:26]
        fp = strip_num_prefix(readable_math_txt(first_para))
        return (fp[:24] or q_topic[:24] or "核心知识命题").strip()

    nodes: list[dict] = []
    edges: list[dict] = []
    related_sessions: list[dict] = []

    def add_node(
        *,
        node_id: str,
        stage: str,
        title: str,
        relation: str,
        summary: str = "",
        quote: str = "",
        default_x: int = 44,
        default_y: int = 28,
        message_id: str | None = None,
        turn_mids: list[str] | None = None,
        target_session_id: str | None = None,
        anchor_text: str = "",
        anchor_kind: str = "",
        concept_id: str | None = None,
        removable: bool = False,
        detail_steps: list[dict] | None = None,
        inherited_propositions: list[str] | None = None,
    ) -> str:
        pos_override = saved_pos.get(node_id)
        px = int(pos_override["x"]) if isinstance(pos_override, dict) and "x" in pos_override else int(default_x)
        py = int(pos_override["y"]) if isinstance(pos_override, dict) and "y" in pos_override else int(default_y)
        nodes.append({
            "id": node_id,
            "step": len(nodes) + 1,
            "stage": stage,
            "title": readable_math_txt(title)[:34] or "核心知识命题",
            "relation": readable_math_txt(relation)[:16],
            "summary": readable_math_txt(summary)[:88],
            "quote": readable_math_txt(quote)[:140],
            "x": px,
            "y": py,
            "message_id": message_id,
            "turn_mids": turn_mids or ([message_id] if message_id else []),
            "target_session_id": target_session_id or (sid if message_id else None),
            "anchor_text": readable_math_txt(anchor_text)[:36],
            "anchor_kind": anchor_kind,
            "concept_id": concept_id,
            "removable": removable,
            "detail_steps": detail_steps or [],
            "detail_count": len(detail_steps or []),
            "inherited_propositions": inherited_propositions or [],
        })
        return node_id

    def add_edge(src_id: str, dst_id: str, label: str = "", wire_kind: str = "main", edge_id: str | None = None, custom: bool = False):
        if not src_id or not dst_id or src_id == dst_id:
            return
        eid = edge_id or f"w_{src_id}__{dst_id}"
        if any(e["id"] == eid or (e["from"] == src_id and e["to"] == dst_id) for e in edges):
            return
        edges.append({
            "id": eid,
            "from": src_id,
            "to": dst_id,
            "label": readable_math_txt(label)[:14],
            "wire_kind": wire_kind,
            "active": eid not in pruned_set,
            "custom": custom,
        })

    # 解析真实对话轮次（未提问时不伪造任何默认种子节点）
    turns: list[dict] = []
    idx = 0
    while idx < len(msgs):
        m = msgs[idx]
        if m.get("role") == "user":
            u_msg = m
            ai_list, tool_list, all_turn_mids = [], [], [m["id"]]
            idx += 1
            while idx < len(msgs) and msgs[idx].get("role") != "user":
                cur_m = msgs[idx]
                all_turn_mids.append(cur_m["id"])
                if cur_m.get("role") == "assistant":
                    ai_list.append(cur_m)
                elif cur_m.get("role") == "tool":
                    tool_list.append(cur_m)
                idx += 1
            turns.append({"user": u_msg, "assistants": ai_list, "tools": tool_list, "mids": all_turn_mids})
        else:
            idx += 1

    # 校验并收集跨会话关联（上游源会话 + 下游分支/关联会话）
    upstream_entries: list[dict] = []
    downstream_entries: list[dict] = []
    seen_rel_sids: set[str] = set()

    if branch_origin and branch_origin.get("parent_session_id"):
        psid = str(branch_origin["parent_session_id"])
        psess = sessions.get_session(psid)
        if psess and psid != sid:
            digest = (branch_origin.get("summary_digest") or "").strip()
            if not digest:
                raw_inh = list(branch_origin.get("inherited_propositions") or [])
                digest = readable_math_txt("；".join(p.lstrip("- ") for p in raw_inh[-2:]))[:170] or readable_math_txt(psess.get("summary") or psess.get("title") or "")[:160]
            upstream_entries.append({
                "session_id": psid,
                "session_title": psess.get("title") or branch_origin.get("parent_session_title") or "上游会话",
                "from_title": branch_origin.get("parent_node_title") or "",
                "message_id": branch_origin.get("parent_message_id"),
                "quote": branch_origin.get("quote") or "",
                "summary_digest": digest,
                "inherited_propositions": [f"- [源会话摘要 · {psess.get('title') or '源会话'}] {digest}"] if digest else [],
            })
            seen_rel_sids.add(psid)
            related_sessions.append({
                "session_id": psid,
                "title": psess.get("title") or "上游会话",
                "direction": "upstream",
                "via_title": branch_origin.get("parent_node_title") or "分支起点",
                "summary_digest": digest,
            })

    valid_linked_records: list[dict] = []
    for lk in linked_sessions_raw:
        if not isinstance(lk, dict):
            continue
        tsid = str(lk.get("session_id") or "").strip()
        if not tsid or tsid == sid:
            continue
        tsess = sessions.get_session(tsid)
        if not tsess:
            continue
        valid_linked_records.append(lk)
        direction = str(lk.get("direction") or "child")
        lk_digest = (lk.get("summary_digest") or "").strip()
        if not lk_digest:
            raw_inh = list(lk.get("inherited_propositions") or [])
            lk_digest = readable_math_txt("；".join(p.lstrip("- ") for p in raw_inh[-2:]))[:170] or readable_math_txt(tsess.get("summary") or tsess.get("title") or "")[:160]
        if direction == "upstream":
            if tsid not in seen_rel_sids:
                upstream_entries.append({
                    "session_id": tsid,
                    "session_title": tsess.get("title") or lk.get("title") or "关联上游会话",
                    "from_title": lk.get("from_title") or "",
                    "message_id": lk.get("message_id"),
                    "quote": lk.get("quote") or "",
                    "summary_digest": lk_digest,
                    "inherited_propositions": [f"- [关联会话摘要 · {tsess.get('title') or '关联会话'}] {lk_digest}"] if lk_digest else [],
                })
                seen_rel_sids.add(tsid)
                related_sessions.append({
                    "session_id": tsid,
                    "title": tsess.get("title") or "关联会话",
                    "direction": "upstream",
                    "via_title": lk.get("from_title") or "跨会话关联",
                    "summary_digest": lk_digest,
                })
        else:
            downstream_entries.append({
                **lk,
                "session_id": tsid,
                "title": tsess.get("title") or lk.get("title") or "分支会话",
                "direction": direction,
                "summary_digest": lk_digest,
            })
            if tsid not in seen_rel_sids:
                seen_rel_sids.add(tsid)
                related_sessions.append({
                    "session_id": tsid,
                    "title": tsess.get("title") or "分支会话",
                    "direction": direction,
                    "via_title": lk.get("from_title") or "分支追问",
                    "summary_digest": lk_digest,
                })

    # 若会话承接了「总结入库」已梳理定稿的逻辑链，保留定稿节点并作为本会话画布基线
    finalized_chain = s_meta.get("finalized_logic_chain") if isinstance(s_meta.get("finalized_logic_chain"), dict) else None
    finalized_nodes_raw = list((finalized_chain or {}).get("nodes") or [])
    finalized_edges_raw = list((finalized_chain or {}).get("edges") or [])

    # 若尚未发出任何提问、无摘录节点、无定稿承接链且无跨会话关联，保持画布纯净为空（绝不凭空生成逻辑链！）
    if not turns and not clip_nodes and not upstream_entries and not downstream_entries and not finalized_nodes_raw:
        if dag_state.get("positions") != saved_pos:
            dag_state["positions"] = saved_pos
            s_meta["logic_dag_state"] = dag_state
            sessions.update_session(sid, {"meta": s_meta})
        raw_title = s.get("title") if s.get("title") not in ("新对话", "新的学习", "学习会话") else ""
        return {
            "plugin": {"id": "knowledge-logic-dag", "enabled": plugin_enabled, "config": plugin_cfg},
            "topic": readable_math_txt(raw_title or "待开启对话"),
            "is_empty": True,
            "nodes": [],
            "edges": [],
            "related_sessions": [],
            "focus_node_id": None,
            "active_lineage_ids": [],
            "excluded_message_ids": [],
            "will_send": {
                "active_nodes": [],
                "pruned_nodes": [],
                "pruned_count": 0,
                "wires_control_context": bool(plugin_enabled and plugin_cfg.get("wires_control_context", True)),
            },
            "context_usage": s_meta.get("context_usage"),
        }

    cur_y = 26
    origin_node_ids: list[str] = []
    for u_i, up in enumerate(upstream_entries):
        up_nid = f"origin_{up['session_id'][:8]}"
        via = f" → {up['from_title']}" if up.get("from_title") else ""
        digest_txt = (up.get("summary_digest") or "").strip() or f"源自会话 {up['session_title']}{via}"
        inh = [f"- [跨会话摘要 · {up['session_title']}] {digest_txt}"]
        add_node(
            node_id=up_nid,
            stage="session_origin",
            title=f"{up['session_title']}{via}",
            relation="源会话摘要 ↖",
            summary=digest_txt[:110],
            quote=up.get("quote") or "",
            default_x=44 + u_i * 256,
            default_y=cur_y,
            message_id=up.get("message_id"),
            target_session_id=up["session_id"],
            inherited_propositions=inh,
            detail_steps=[
                {
                    "badge": "跨会话摘要",
                    "title": up["session_title"],
                    "summary": digest_txt,
                    "raw_summary": digest_txt,
                }
            ],
        )
        origin_node_ids.append(up_nid)

    if origin_node_ids:
        cur_y += 136

    if finalized_nodes_raw:
        fin_id_map: dict[str, str] = {}
        for f_i, fn in enumerate(finalized_nodes_raw[:12]):
            if not isinstance(fn, dict):
                continue
            orig_id = str(fn.get("id") or f"fin_{f_i + 1}")
            nid = orig_id if not any(x["id"] == orig_id for x in nodes) else f"fin_{f_i + 1}_{orig_id[:6]}"
            fin_id_map[orig_id] = nid
            add_node(
                node_id=nid,
                stage=str(fn.get("stage") or "core"),
                title=str(fn.get("title") or f"定稿节点 {f_i + 1}"),
                relation=str(fn.get("relation") or "已梳理定稿"),
                summary=str(fn.get("summary") or ""),
                quote=str(fn.get("quote") or ""),
                default_x=int(fn.get("x") or 44),
                default_y=int(fn.get("y") or cur_y),
                target_session_id=sid,
                detail_steps=fn.get("detail_steps") if isinstance(fn.get("detail_steps"), list) else [],
            )
            nodes[-1]["finalized"] = True
            cur_y = max(cur_y + 154, int(nodes[-1]["y"]) + 154)
        for fe in finalized_edges_raw[:24]:
            if not isinstance(fe, dict):
                continue
            src = fin_id_map.get(str(fe.get("from") or ""))
            dst = fin_id_map.get(str(fe.get("to") or ""))
            if src and dst:
                add_edge(src, dst, str(fe.get("label") or "定稿递进"), str(fe.get("wire_kind") or "main"))
        if not finalized_edges_raw and len(fin_id_map) >= 2:
            seq_ids = list(fin_id_map.values())
            for a_id, b_id in zip(seq_ids, seq_ids[1:]):
                add_edge(a_id, b_id, "定稿递进", "main")
        if origin_node_ids and fin_id_map:
            first_fin = next(iter(fin_id_map.values()))
            for oid in origin_node_ids:
                add_edge(oid, first_fin, "承接定稿", "reference")

    text_pool = " ".join(
        [s.get("title") or ""]
        + [str(m.get("content") or "")[:1200] for m in msgs[-10:] if m.get("role") in ("user", "assistant")]
    )
    matched_concepts = [
        c for c in all_concepts
        if c.get("name") and len(c["name"]) >= 2 and c["name"].lower() in text_pool.lower()
    ]

    prereq_step_for_first_turn: dict | None = None
    if matched_concepts:
        try:
            p_chain = G.learning_path(matched_concepts[0]["id"])
            for pre_cid in p_chain[:-1][-1:]:
                pc = G.get_concept(pre_cid)
                if pc:
                    prereq_step_for_first_turn = {
                        "badge": "前置基石",
                        "title": readable_math_txt(pc["name"]),
                        "summary": readable_math_txt(pc.get("summary") or f"{matched_concepts[0]['name']} 的前置支撑概念"),
                        "raw_summary": clean_keep_math(pc.get("summary") or ""),
                        "concept_id": pc["id"],
                    }
        except Exception:  # noqa: BLE001
            pass

    prev_anchor_id: str | None = None
    msg_to_primary_node: dict[str, str] = {}
    branch_lane = 0

    # 每一轮问答仅生成一个「关键核心逻辑节点」，详细推导步骤收纳在 detail_steps 中供点击展开查看
    for t_idx, turn in enumerate(turns[-12:]):
        turn_no = max(1, len(turns) - min(12, len(turns)) + t_idx + 1)
        u_msg = turn["user"]
        u_txt = str(u_msg.get("content") or "").strip()
        ai_msgs = turn["assistants"]
        turn_mids = turn["mids"]

        turn_entry_parent = prev_anchor_id
        u_parent_override = (u_msg.get("meta") or {}).get("logic_parent_id")
        is_side_branch = False
        if u_parent_override and any(n["id"] == u_parent_override for n in nodes):
            turn_entry_parent = u_parent_override
            if u_parent_override != prev_anchor_id:
                is_side_branch = True
                branch_lane += 1

        parent_node_obj = next((n for n in nodes if n["id"] == turn_entry_parent), None)
        node_x = (parent_node_obj["x"] + 264) if (is_side_branch and parent_node_obj) else 44
        node_y = (parent_node_obj["y"] + 138) if (is_side_branch and parent_node_obj) else cur_y

        if not ai_msgs:
            # 历史中被中断取消且无 AI 回复的纯催促语（如“我们继续”“会不会太快了”）不生成孤立冗余节点
            if t_idx < len(turns[-12:]) - 1 or conversational_q_re.search(u_txt):
                continue
            p_title = distill_question_topic(u_txt) or "思考推导中"
            nid = add_node(
                node_id=f"k_{u_msg['id'][:8]}",
                stage="core",
                title=p_title,
                relation=f"第 {turn_no} 步",
                summary=readable_math_txt(u_txt)[:78],
                default_x=node_x,
                default_y=node_y,
                message_id=u_msg["id"],
                turn_mids=turn_mids,
                target_session_id=sid,
                anchor_text=p_title[:18],
            )
            if turn_entry_parent:
                add_edge(turn_entry_parent, nid, "支线追问" if is_side_branch else "递进推导", "branch" if is_side_branch else "main")
            else:
                for oid in origin_node_ids:
                    add_edge(oid, nid, "跨会话承接", "reference")
            prev_anchor_id = nid
            msg_to_primary_node[u_msg["id"]] = nid
            if not is_side_branch:
                cur_y += 140
            continue

        primary_ai = ai_msgs[-1]
        ai_mid = primary_ai["id"]
        raw_ai = "\n\n".join(str(a.get("content") or "") for a in ai_msgs if a.get("content"))
        no_think = re.sub(r"<think(?:ing)?>[\s\S]*?(?:</think(?:ing)?>|$)", "", raw_ai, flags=re.I).strip()

        has_quiz = bool(re.search(r"```quiz\b", no_think, flags=re.I))
        has_code = bool(re.search(r"```(?:python|py|cpp|c\+\+|c|java|ts|typescript|cs|csharp|sql|js|javascript|rust|go)\b", no_think, flags=re.I)) or any(
            t.get("name") in ("verify_code_snippet", "read_user_file", "write_practice_file")
            for t in turn["tools"]
        )

        detail_steps: list[dict] = []
        if t_idx == 0 and prereq_step_for_first_turn:
            detail_steps.append(prereq_step_for_first_turn)

        lm = re.search(r"```lesson\s+(\{[\s\S]*?\})\s*```", no_think, flags=re.I)
        lesson_title = ""
        lesson_steps: list[str] = []
        if lm:
            try:
                l_obj = json.loads(lm.group(1))
                lesson_title = str(l_obj.get("title") or "")
                lesson_steps = [str(x) for x in (l_obj.get("main") or [])[:5] if str(x).strip()]
            except Exception:  # noqa: BLE001
                pass

        stripped = re.sub(r"```[\s\S]*?```", "", no_think).strip()
        raw_sections = list(re.finditer(r"(?:^|\n)(#{1,3})\s+([^\n]{2,56})\n+([\s\S]*?)(?=(?:\n#{1,3}\s+)|$)", stripped))

        sub_headings: list[str] = []
        for s_i, sm in enumerate(raw_sections[:6]):
            h_raw = sm.group(2).strip()
            body_raw = (sm.group(3) or "").strip()
            first_ln = next(
                (ln.strip().lstrip("-* ").strip() for ln in body_raw.splitlines() if len(ln.strip().lstrip("-* >|")) >= 4),
                "",
            )
            h_clean = readable_math_txt(h_raw)
            sub_headings.append(h_clean)
            is_gen = bool(generic_re.match(strip_num_prefix(h_clean)))
            badge = "核心直觉" if is_gen else f"逻辑 {len(detail_steps) + 1}"
            detail_steps.append({
                "badge": badge,
                "title": strip_num_prefix(h_clean) if not is_gen else h_clean,
                "summary": readable_math_txt(first_ln)[:84],
                "raw_summary": clean_keep_math(first_ln)[:110],
                "message_id": ai_mid,
                "anchor_text": h_clean[:28],
                "anchor_kind": "",
            })

        if not raw_sections and lesson_steps:
            for ls_i, ls_txt in enumerate(lesson_steps):
                sub_headings.append(ls_txt)
                detail_steps.append({
                    "badge": f"主线 {ls_i + 1}",
                    "title": readable_math_txt(ls_txt)[:36],
                    "summary": "",
                    "raw_summary": clean_keep_math(ls_txt)[:96],
                    "message_id": ai_mid,
                    "anchor_text": readable_math_txt(ls_txt)[:22],
                    "anchor_kind": "",
                })

        if not raw_sections and not lesson_steps:
            num_matches = re.findall(
                r"(?:^|\n)\s*\d+[\.、]\s*(?:\*\*([^*]{2,36})\*\*[:：]?\s*([^\n]{0,90})|([^\n：:。]{3,32})[：:]\s*([^\n]{0,90}))",
                stripped,
            )
            for nm_i, nm in enumerate(num_matches[:5]):
                pt = (nm[0] or nm[2] or "").strip()
                ps = (nm[1] or nm[3] or "").strip()
                if pt:
                    sub_headings.append(pt)
                    detail_steps.append({
                        "badge": f"要点 {nm_i + 1}",
                        "title": readable_math_txt(pt)[:34],
                        "summary": readable_math_txt(ps)[:84],
                        "raw_summary": clean_keep_math(ps)[:110],
                        "message_id": ai_mid,
                        "anchor_text": readable_math_txt(pt)[:24],
                        "anchor_kind": "",
                    })

        if has_code:
            detail_steps.append({
                "badge": "代码验证",
                "title": "代码实现与沙箱检验",
                "summary": "点击定位至本轮代码段或试运行检验面板",
                "raw_summary": "点击定位至本轮代码段或试运行检验面板",
                "message_id": ai_mid,
                "anchor_text": "",
                "anchor_kind": "code",
            })
        if has_quiz:
            detail_steps.append({
                "badge": "随堂检验",
                "title": "互动题目边界自测",
                "summary": "点击定位至随堂题目卡片验证理解边界",
                "raw_summary": "点击定位至随堂题目卡片验证理解边界",
                "message_id": ai_mid,
                "anchor_text": "",
                "anchor_kind": "quiz",
            })

        first_para = next(
            (ln.strip().lstrip("-* >") for ln in stripped.splitlines() if len(ln.strip()) >= 8 and not ln.strip().startswith("#")),
            stripped[:90],
        )
        macro_title = distill_macro_turn_title(u_txt, lesson_title, sub_headings, first_para)

        # 生成高信息密度的单行概要：优先串接内部非通用子逻辑标题
        substantive_titles = [
            st_item["title"]
            for st_item in detail_steps
            if st_item.get("badge") not in ("代码验证", "随堂检验", "前置基石")
            and not generic_re.match(st_item["title"])
        ]
        if len(substantive_titles) >= 2:
            macro_summary = " → ".join(t[:14] for t in substantive_titles[:3])
        else:
            macro_summary = readable_math_txt(first_para)[:82]

        hit_c = next(
            (c for c in all_concepts if c.get("name") and (c["name"] in macro_title or c["name"] in u_txt)),
            matched_concepts[0] if (t_idx == 0 and matched_concepts) else None,
        )

        nid = add_node(
            node_id=f"k_{ai_mid[:8]}_0",
            stage="core" if t_idx == 0 else ("derive" if not is_side_branch else "clip"),
            title=macro_title,
            relation="核心基石" if t_idx == 0 else ("支线推演" if is_side_branch else f"逻辑推进 #{turn_no}"),
            summary=macro_summary,
            default_x=node_x,
            default_y=node_y,
            message_id=ai_mid,
            turn_mids=turn_mids,
            target_session_id=sid,
            anchor_text=sub_headings[0] if sub_headings else macro_title,
            concept_id=(hit_c or {}).get("id"),
            detail_steps=detail_steps,
        )
        msg_to_primary_node[ai_mid] = nid
        msg_to_primary_node[u_msg["id"]] = nid

        if turn_entry_parent:
            add_edge(
                turn_entry_parent,
                nid,
                "支线展开" if is_side_branch else "逻辑递进",
                "branch" if is_side_branch else "main",
            )
        else:
            for oid in origin_node_ids:
                add_edge(oid, nid, "跨会话承接", "reference")

        prev_anchor_id = nid
        if not is_side_branch:
            cur_y = max(cur_y + 138, node_y + 138)

    existing_ids = {n["id"] for n in nodes}

    # 用户手动添加或划词摘录的支线节点
    for idx_c, cn in enumerate(clip_nodes):
        cid = str(cn.get("id") or f"clip_{idx_c}")
        if cid in existing_ids:
            continue
        parent_id = cn.get("parent_id")
        if parent_id and parent_id not in existing_ids:
            # 兼容旧版细粒度节点 ID（如 k_xxxx_2 -> k_xxxx_0）
            prefix_m = re.match(r"^(k_[a-zA-Z0-9]+)_", str(parent_id))
            if prefix_m and f"{prefix_m.group(1)}_0" in existing_ids:
                parent_id = f"{prefix_m.group(1)}_0"
            else:
                parent_id = None
        if not parent_id and cn.get("message_id"):
            parent_id = msg_to_primary_node.get(cn["message_id"])
        if not parent_id and nodes:
            parent_id = nodes[-1]["id"]
        parent_node = next((n for n in nodes if n["id"] == parent_id), None)
        def_x = int(cn.get("x") if cn.get("x") is not None else ((parent_node["x"] + 264) if parent_node else 44))
        def_y = int(cn.get("y") if cn.get("y") is not None else ((parent_node["y"] + 24) if parent_node else cur_y))
        add_node(
            node_id=cid,
            stage="clip",
            title=str(cn.get("title") or "摘录知识要点"),
            relation="摘录支线",
            summary=str(cn.get("summary") or cn.get("quote") or ""),
            quote=str(cn.get("quote") or ""),
            default_x=def_x,
            default_y=def_y,
            message_id=cn.get("message_id"),
            target_session_id=sid,
            anchor_text=str(cn.get("quote") or cn.get("title") or "")[:24],
            removable=True,
        )
        existing_ids.add(cid)
        if parent_id and parent_id in existing_ids:
            add_edge(parent_id, cid, "摘录延伸", "branch", edge_id=f"w_{parent_id}__{cid}")

    # 下游分支新会话 / 多会话关联门户节点
    for idx_d, dn in enumerate(downstream_entries):
        tsid = dn["session_id"]
        portal_id = f"portal_{tsid[:8]}"
        if portal_id in existing_ids:
            continue
        from_nid = dn.get("from_node_id")
        if from_nid and from_nid not in existing_ids:
            prefix_m = re.match(r"^(k_[a-zA-Z0-9]+)_", str(from_nid))
            if prefix_m and f"{prefix_m.group(1)}_0" in existing_ids:
                from_nid = f"{prefix_m.group(1)}_0"
            else:
                from_nid = None
        if not from_nid and nodes:
            from_nid = nodes[-1]["id"]
        p_node = next((n for n in nodes if n["id"] == from_nid), None)
        def_x = (p_node["x"] + 268) if p_node else 308
        def_y = (p_node["y"] + idx_d * 118) if p_node else (cur_y + idx_d * 118)
        is_peer = dn.get("direction") == "peer"
        add_node(
            node_id=portal_id,
            stage="session_branch",
            title=dn["title"],
            relation="关联会话 ⇄" if is_peer else "分支会话 ↗",
            summary=(f"由 [{readable_math_txt(dn.get('from_title') or '')}] 延伸 · 点击切换至该会话" if dn.get("from_title") else "已建立跨会话关联 · 点击直达对应会话"),
            default_x=def_x,
            default_y=def_y,
            target_session_id=tsid,
        )
        existing_ids.add(portal_id)
        if from_nid and from_nid in existing_ids:
            add_edge(
                from_nid,
                portal_id,
                dn.get("label") or ("会话关联" if is_peer else "新会话追问"),
                "portal",
                edge_id=f"w_{from_nid}__{portal_id}",
            )

    for ce in custom_edges:
        f_id, t_id = ce.get("from"), ce.get("to")
        if f_id in existing_ids and t_id in existing_ids and f_id != t_id:
            add_edge(
                f_id,
                t_id,
                ce.get("label") or "合流上下文",
                ce.get("wire_kind") or "branch",
                edge_id=ce.get("id") or f"cw_{f_id}__{t_id}",
                custom=True,
            )

    if focus_nid and focus_nid not in existing_ids:
        prefix_m = re.match(r"^(k_[a-zA-Z0-9]+)_", str(focus_nid))
        if prefix_m and f"{prefix_m.group(1)}_0" in existing_ids:
            focus_nid = f"{prefix_m.group(1)}_0"
        else:
            focus_nid = None

    in_adj: dict[str, list[str]] = {n["id"]: [] for n in nodes}
    all_in_count: dict[str, int] = {n["id"]: 0 for n in nodes}
    out_adj: dict[str, list[str]] = {n["id"]: [] for n in nodes}
    for ed in edges:
        if ed.get("wire_kind") == "portal":
            continue
        all_in_count[ed["to"]] = all_in_count.get(ed["to"], 0) + 1
        if ed.get("active", True):
            in_adj.setdefault(ed["to"], []).append(ed["from"])
            out_adj.setdefault(ed["from"], []).append(ed["to"])

    core_nodes = [n for n in nodes if n["stage"] != "session_branch"]
    active_lineage: set[str] = set()
    if focus_nid:
        stack = [focus_nid]
        while stack:
            cur_id = stack.pop()
            if cur_id in active_lineage:
                continue
            active_lineage.add(cur_id)
            for p_id in in_adj.get(cur_id, []):
                if p_id not in active_lineage:
                    stack.append(p_id)
    else:
        roots = [n["id"] for n in core_nodes if all_in_count.get(n["id"], 0) == 0]
        if not roots and core_nodes:
            roots = [core_nodes[0]["id"]]
        stack = list(roots)
        while stack:
            cur_id = stack.pop()
            if cur_id in active_lineage:
                continue
            active_lineage.add(cur_id)
            for nxt_id in out_adj.get(cur_id, []):
                if nxt_id not in active_lineage:
                    stack.append(nxt_id)

    active_mids: set[str] = set()
    inactive_mids: set[str] = set()
    for n in core_nodes:
        for mid_item in n.get("turn_mids") or []:
            if not mid_item:
                continue
            if n["id"] in active_lineage:
                active_mids.add(mid_item)
            else:
                inactive_mids.add(mid_item)
    excluded_mids = sorted(inactive_mids - active_mids)

    for n in nodes:
        n["in_context"] = (n["id"] in active_lineage) if n["stage"] != "session_branch" else True

    active_ordered = [
        {
            "id": n["id"],
            "title": n["title"],
            "stage": n["stage"],
            "relation": n["relation"],
            "summary": n["summary"],
            "quote": n.get("quote") or "",
            "inherited_propositions": n.get("inherited_propositions") or [],
        }
        for n in core_nodes
        if n["id"] in active_lineage
    ]
    pruned_nodes = [
        {"id": n["id"], "title": n["title"], "stage": n["stage"]}
        for n in core_nodes
        if n["id"] not in active_lineage
    ]

    prop_lines: list[str] = []
    cross_summaries: list[str] = []
    for x in active_ordered[-8:]:
        if x["stage"] == "session_origin":
            for ip in (x.get("inherited_propositions") or [])[:1]:
                line = ip if ip.startswith("- ") else f"- {ip}"
                cross_summaries.append(line)
        else:
            tail = f"（摘录：{x['quote']}）" if x.get("quote") else (f"：{x['summary']}" if x.get("summary") else "")
            prop_lines.append(f"- [{x['relation']}] {x['title']}{tail}")

    # 对于伙伴关联会话 (peer)，若对应 portal 连线未被用户剪断，同样仅注入精炼跨会话摘要（绝不灌入对方完整历史对话）
    for dn in downstream_entries:
        if dn.get("direction") == "peer" and dn.get("summary_digest"):
            portal_id = f"portal_{dn['session_id'][:8]}"
            portal_pruned = any(
                ed.get("to") == portal_id and not ed.get("active", True)
                for ed in edges
            )
            if not portal_pruned:
                cross_summaries.append(f"- [关联会话摘要 · {dn['title']}] {dn['summary_digest']}")

    dag_state["positions"] = saved_pos
    dag_state["linked_sessions"] = valid_linked_records
    dag_state["computed_excluded_mids"] = excluded_mids
    dag_state["computed_focus_node_id"] = focus_nid
    dag_state["computed_active_propositions"] = prop_lines[-8:]
    dag_state["computed_cross_summaries"] = cross_summaries[:4]
    s_meta["logic_dag_state"] = dag_state
    sessions.update_session(sid, {"meta": s_meta})

    topic_title = readable_math_txt(s.get("title") or (matched_concepts[0]["name"] if matched_concepts else "知识逻辑链"))
    return {
        "plugin": {"id": "knowledge-logic-dag", "enabled": plugin_enabled, "config": plugin_cfg},
        "topic": topic_title,
        "is_empty": False,
        "nodes": nodes,
        "edges": edges,
        "related_sessions": related_sessions,
        "focus_node_id": focus_nid,
        "active_lineage_ids": list(active_lineage),
        "excluded_message_ids": excluded_mids,
        "will_send": {
            "active_nodes": [
                {"id": x["id"], "title": x["title"], "stage": x["stage"], "relation": x["relation"]}
                for x in active_ordered
            ],
            "pruned_nodes": pruned_nodes,
            "pruned_count": len(pruned_nodes),
            "wires_control_context": bool(plugin_enabled and plugin_cfg.get("wires_control_context", True)),
        },
        "context_usage": s_meta.get("context_usage"),
    }


def _summarize_session_for_cross_link(
    src_sess: dict,
    dag_nodes: list[dict] | None = None,
    *,
    focus_title: str = "",
    quote: str = "",
) -> str:
    """提炼单段高密度跨会话摘要（<=180字），跨会话关联/分支时只传递摘要，绝不把源会话完整上下文直接灌入。"""
    import re

    def _clean(t: str) -> str:
        s_txt = re.sub(r"```[\s\S]*?```", "", str(t or ""))
        s_txt = re.sub(r"<think(?:ing)?>[\s\S]*?(?:</think(?:ing)?>|$)", "", s_txt, flags=re.I)
        s_txt = re.sub(r"[#*_`「」『』]", "", s_txt)
        s_txt = re.sub(r"\s+", " ", s_txt).strip()
        return s_txt

    parts: list[str] = []
    existing_sum = _clean(src_sess.get("summary") or "")
    core_nodes = [
        n for n in (dag_nodes or [])
        if n.get("stage") not in ("session_branch", "session_origin")
    ]
    if existing_sum:
        parts.append(existing_sum[:110])
    elif core_nodes:
        key_titles = " → ".join(_clean(n.get("title") or "")[:20] for n in core_nodes[-3:] if n.get("title"))
        last_sum = _clean(core_nodes[-1].get("summary") or "")[:68]
        parts.append(f"脉络：{key_titles}" + (f"（要点：{last_sum}）" if last_sum else ""))
    else:
        src_msgs = [m for m in sessions.list_messages(src_sess["id"]) if m.get("role") in ("user", "assistant")]
        if src_msgs:
            last_ai = next((_clean(m.get("content") or "") for m in reversed(src_msgs) if m.get("role") == "assistant" and m.get("content")), "")
            first_u = next((_clean(m.get("content") or "") for m in src_msgs if m.get("role") == "user" and m.get("content")), "")
            snippet = (f"围绕{first_u[:28]}，核心结论：{last_ai[:72]}" if last_ai else first_u[:90]).strip()
            if snippet:
                parts.append(snippet)

    if focus_title:
        ft = _clean(focus_title)[:32]
        if ft and all(ft not in p for p in parts):
            parts.append(f"切入点：{ft}")
    if quote:
        qt = _clean(quote)[:56]
        if qt:
            parts.append(f"摘录：{qt}")

    digest = "；".join(p for p in parts if p).strip()
    return (digest or _clean(src_sess.get("title") or "关联学习脉络"))[:180]


@router.get("/sessions/{sid}/logic-chain")
def get_session_logic_chain(sid: str):
    return _build_session_logic_dag(sid)


@router.post("/sessions/{sid}/carry-summary")
async def carry_summary_to_session(sid: str, body: CarrySummaryIn):
    """总结入库承接：将摘要、渐进追问提示词与已梳理逻辑链持久化到新会话，并产出 AI 首个单步追问。"""
    import asyncio
    from ..providers.base import Message
    from ..providers.registry import llm_for

    s = sessions.get_session(sid)
    if not s:
        raise HTTPException(404, "目标会话不存在")

    topic_lbl = (body.focus_topic or s.get("title") or "本知识点").strip()
    summary_md = (body.summary_markdown or "").strip()
    progressive_rule = (
        "承接总结渐进追问规范：你已拿到上一轮整理好的知识点摘要与定稿逻辑链。"
        "不要一次抛出多道问题或长篇复述；每次只围绕 1 个核心因果、前提条件或薄弱边界提出 1 个简短追问，"
        "等学习者用自己的话说清楚后再推进下一个点。用平实老师口吻提问，不编造逻辑链里没有的内容。"
    )

    # 归一化并保存已梳理逻辑链（若未显式传入且有源会话，自动从源会话抓取）
    fin_chain = body.finalized_chain if isinstance(body.finalized_chain, dict) else None
    if (not fin_chain or not fin_chain.get("nodes")) and body.source_session_id:
        try:
            src_dag = _build_session_logic_dag(body.source_session_id)
            if src_dag.get("nodes"):
                fin_chain = {
                    "topic": topic_lbl,
                    "finalized": True,
                    "nodes": [
                        {
                            "id": n.get("id"),
                            "stage": n.get("stage", "core"),
                            "relation": n.get("relation", "已梳理定稿"),
                            "title": n.get("title", ""),
                            "summary": n.get("summary", ""),
                            "x": n.get("x", 44),
                            "y": n.get("y", 28),
                            "finalized": True,
                        }
                        for n in (src_dag.get("nodes") or [])[:12]
                    ],
                    "edges": [
                        {"from": e.get("from"), "to": e.get("to"), "label": e.get("label", "定稿递进"), "wire_kind": e.get("wire_kind", "main"), "active": True}
                        for e in (src_dag.get("edges") or [])[:20]
                        if e.get("active", True)
                    ],
                }
        except Exception:  # noqa: BLE001
            fin_chain = None
    if not fin_chain or not fin_chain.get("nodes"):
        fin_chain = {
            "topic": topic_lbl,
            "finalized": True,
            "nodes": [
                {
                    "id": "fin_seed_1",
                    "stage": "core",
                    "relation": "定稿总结",
                    "title": topic_lbl[:32],
                    "summary": summary_md.replace("#", "").replace("\n", " ").strip()[:88],
                    "x": 44,
                    "y": 28,
                    "finalized": True,
                }
            ],
            "edges": [],
        }

    settings = dict(s.get("settings") or {})
    old_ci = str(settings.get("custom_instructions") or "").strip()
    if progressive_rule not in old_ci:
        settings["custom_instructions"] = f"{old_ci}\n\n{progressive_rule}".strip() if old_ci else progressive_rule

    meta = dict(s.get("meta") or {})
    meta["carried_summary_from"] = body.source_session_id or meta.get("carried_summary_from") or ""
    meta["parent_session_id"] = body.source_session_id or meta.get("parent_session_id") or ""
    meta["carried_note_path"] = body.note_path or ""
    meta["focus_topic"] = topic_lbl
    meta["summary_finalized"] = True
    meta["finalized_logic_chain"] = fin_chain

    short_summary = summary_md[:600] if summary_md else f"主题：{topic_lbl}"
    sessions.update_session(sid, {"summary": short_summary, "settings": settings, "meta": meta})
    ctxeng.invalidate(sid)

    # 生成 AI 首个渐进追问（优先实时调用模型，离线/超时则平滑回退到定制单步追问）
    ai_followup = ""
    if body.ask_ai_opening and summary_md:
        try:
            llm = llm_for("tutor")
            if llm.model.get("provider") != "mock":
                from ..harness import assembler
                node_titles = " → ".join(str(n.get("title") or "") for n in (fin_chain.get("nodes") or [])[:6] if n.get("title"))
                assembled = assembler.build_scenario_prompt(
                    "logic_chain",
                    task_payload=(
                        f"主题：{topic_lbl}\n"
                        "请只提出第 1 个简短、聚焦机制或薄弱边界的渐进式追问（不超过 90 字，只问 1 个问题，不要长篇复述摘要）。"
                    ),
                    slots={"logic_dag": node_titles or topic_lbl, "summary": summary_md},
                    session_settings=settings,
                    include_learner=True,
                    subject=topic_lbl,
                    mode="tutor",
                    extra_instructions=progressive_rule,
                )
                sys_full = (
                    f"{assembled.system_static}\n\n{assembled.system_dynamic}"
                    if assembled.system_dynamic
                    else assembled.system_static
                )
                ai_followup = (
                    await asyncio.wait_for(
                        llm.text(assembled.user_prompt, system=sys_full, purpose="tutor", session_id=sid),
                        timeout=12.0,
                    )
                ).strip()
        except Exception:  # noqa: BLE001
            ai_followup = ""

    if not ai_followup:
        ai_followup = (
            f"我们先从最关键的一步开始核对：用你自己的话简短说说，{topic_lbl} 里最容易踩坑的前提条件或边界是什么？"
        )
    else:
        from ..harness import expression
        ai_followup, _ = expression.sanitize_learner_text(ai_followup, user_text=topic_lbl)

    note_hint = f"\n\n> 已保存 Markdown 笔记：`{body.note_path}` · 已保留定稿逻辑链（{len(fin_chain.get('nodes') or [])} 个节点）" if body.note_path else f"\n\n> 已保留定稿逻辑链（{len(fin_chain.get('nodes') or [])} 个节点）"
    opening_md = (
        f"### 已承接上一轮学习摘要 · {topic_lbl}\n\n"
        f"{summary_md[:1600]}"
        f"{note_hint}\n\n---\n\n"
        f"**下一步思考**：{ai_followup}"
    )
    msg = sessions.add_message(
        sid,
        "assistant",
        opening_md,
        meta={
            "carried_summary_seed": True,
            "source_session_id": body.source_session_id,
            "note_path": body.note_path,
            "summary_finalized": True,
        },
    )
    dag = _build_session_logic_dag(sid)
    return {"ok": True, "session": sessions.get_session(sid), "message": msg, "logic_chain": dag}


@router.post("/sessions/{sid}/branch-session")
def branch_logic_to_new_session(sid: str, body: LogicBranchSessionIn):
    """从当前会话的某个逻辑节点（或详细子步骤/选中文本）衍生一个新会话，仅携带精炼跨会话摘要而非全部历史上下文。"""
    from .. import db

    parent = sessions.get_session(sid)
    if not parent:
        raise HTTPException(404, "源会话不存在")

    dag = _build_session_logic_dag(sid)
    nodes = dag.get("nodes") or []
    target_nid = (body.node_id or "").strip()
    anchor_node = next((n for n in nodes if n["id"] == target_nid), None)
    if not anchor_node and body.message_id:
        anchor_node = next((n for n in nodes if body.message_id in (n.get("turn_mids") or [])), None)
    if not anchor_node and nodes:
        core_ns = [n for n in nodes if n["stage"] != "session_branch"]
        anchor_node = core_ns[-1] if core_ns else nodes[-1]

    focus_label = (body.step_title or (anchor_node["title"] if anchor_node else "") or (body.quote or "")[:22] or "分支追问").strip()
    anchor_subset = [n for n in nodes if n["stage"] not in ("session_branch", "session_origin")]
    if anchor_node and anchor_node in anchor_subset:
        anchor_subset = anchor_subset[: anchor_subset.index(anchor_node) + 1]

    summary_digest = _summarize_session_for_cross_link(
        parent,
        anchor_subset,
        focus_title=focus_label,
        quote=body.quote or "",
    )
    inherited_props = [f"- [源会话摘要 · {parent.get('title') or '源会话'}] {summary_digest}"]

    new_title = (body.title or f"支线 · {focus_label[:22]}").strip()
    child = sessions.create_session(
        title=new_title,
        mode=parent.get("mode") or "tutor",
        persona_id=parent.get("persona_id"),
        model_id=parent.get("model_id"),
        memory_strategy=parent.get("memory_strategy"),
        kb_ids=parent.get("kb_ids") or [],
        settings=parent.get("settings") or {},
        topic=focus_label[:32],
    )

    child_meta = dict(child.get("meta") or {})
    child_meta["parent_session_id"] = sid
    child_meta["branch_origin"] = {
        "parent_session_id": sid,
        "parent_session_title": parent.get("title") or "源会话",
        "parent_node_id": anchor_node["id"] if anchor_node else None,
        "parent_node_title": focus_label,
        "parent_message_id": body.message_id or (anchor_node.get("message_id") if anchor_node else None),
        "quote": (body.quote or "").strip()[:140],
        "summary_digest": summary_digest,
        "inherited_propositions": inherited_props,
        "created": db.now(),
    }
    child = sessions.update_session(child["id"], {"meta": child_meta})

    # 在父会话中同步登记下游分支会话，实现双向多会话图谱联动
    p_meta = dict(parent.get("meta") or {})
    p_dag = dict(p_meta.get("logic_dag_state") or {})
    p_links = list(p_dag.get("linked_sessions") or [])
    p_links.append({
        "session_id": child["id"],
        "title": new_title,
        "direction": "child",
        "from_node_id": anchor_node["id"] if anchor_node else None,
        "from_title": focus_label,
        "label": "新会话追问",
        "created": db.now(),
    })
    p_dag["linked_sessions"] = p_links
    p_meta["logic_dag_state"] = p_dag
    sessions.update_session(sid, {"meta": p_meta})

    return {
        "ok": True,
        "parent_session_id": sid,
        "child_session": child,
        "inherited_count": len(inherited_props),
    }


@router.post("/sessions/{sid}/link-session")
def link_existing_session(sid: str, body: LogicLinkSessionIn):
    """将当前会话与另一个已有会话建立双向知识逻辑关联。"""
    from .. import db

    s = sessions.get_session(sid)
    target = sessions.get_session(body.target_session_id)
    if not s or not target:
        raise HTTPException(404, "待关联的会话不存在")
    if sid == body.target_session_id:
        raise HTTPException(400, "不能将当前会话关联到自身")

    dag = _build_session_logic_dag(sid)
    nodes = [n for n in (dag.get("nodes") or []) if n["stage"] != "session_branch"]
    from_nid = (body.from_node_id or "").strip() or (nodes[-1]["id"] if nodes else None)
    from_node = next((n for n in nodes if n["id"] == from_nid), None)
    from_title = from_node["title"] if from_node else (s.get("title") or "关联起点")

    target_dag = _build_session_logic_dag(target["id"])
    target_nodes = [n for n in (target_dag.get("nodes") or []) if n["stage"] != "session_branch"]
    src_summary = _summarize_session_for_cross_link(s, nodes, focus_title=from_title)
    target_summary = _summarize_session_for_cross_link(target, target_nodes)

    # 1. 当前会话记录关联伙伴会话（仅保存目标会话精炼摘要，绝不复制完整上下文）
    s_meta = dict(s.get("meta") or {})
    s_dag = dict(s_meta.get("logic_dag_state") or {})
    s_links = [x for x in list(s_dag.get("linked_sessions") or []) if x.get("session_id") != target["id"]]
    s_links.append({
        "session_id": target["id"],
        "title": target.get("title") or "关联会话",
        "direction": "peer",
        "from_node_id": from_nid,
        "from_title": from_title,
        "label": (body.label or "跨会话关联")[:14],
        "summary_digest": target_summary,
        "created": db.now(),
    })
    s_dag["linked_sessions"] = s_links
    s_meta["logic_dag_state"] = s_dag
    sessions.update_session(sid, {"meta": s_meta})

    # 2. 目标会话同步记录上游关联并仅继承源会话核心摘要
    inherited = [f"- [关联会话摘要 · {s.get('title') or '关联源会话'}] {src_summary}"]
    t_meta = dict(target.get("meta") or {})
    t_dag = dict(t_meta.get("logic_dag_state") or {})
    t_links = [x for x in list(t_dag.get("linked_sessions") or []) if x.get("session_id") != sid]
    t_links.append({
        "session_id": sid,
        "title": s.get("title") or "关联源会话",
        "direction": "upstream",
        "from_title": from_title,
        "message_id": from_node.get("message_id") if from_node else None,
        "summary_digest": src_summary,
        "inherited_propositions": inherited,
        "created": db.now(),
    })
    t_dag["linked_sessions"] = t_links
    t_meta["logic_dag_state"] = t_dag
    sessions.update_session(target["id"], {"meta": t_meta})

    return _build_session_logic_dag(sid)


@router.delete("/sessions/{sid}/link-session/{other_sid}")
def unlink_related_session(sid: str, other_sid: str):
    """解除两个会话之间的知识逻辑关联。"""
    for a_id, b_id in ((sid, other_sid), (other_sid, sid)):
        sess = sessions.get_session(a_id)
        if not sess:
            continue
        meta = dict(sess.get("meta") or {})
        bo = meta.get("branch_origin")
        if isinstance(bo, dict) and bo.get("parent_session_id") == b_id:
            meta.pop("branch_origin", None)
        if meta.get("parent_session_id") == b_id:
            meta.pop("parent_session_id", None)
        st = dict(meta.get("logic_dag_state") or {})
        st["linked_sessions"] = [x for x in list(st.get("linked_sessions") or []) if x.get("session_id") != b_id]
        meta["logic_dag_state"] = st
        sessions.update_session(a_id, {"meta": meta})
    return _build_session_logic_dag(sid)


@router.put("/sessions/{sid}/logic-chain")
def patch_session_logic_chain(sid: str, body: LogicDagPatchIn):
    """持久化更新知识逻辑链画布：节点移动、连线断开/恢复、跨支线连线、对话段落摘录节点与焦点切换。"""
    from .. import db

    s = sessions.get_session(sid)
    if not s:
        raise HTTPException(404, "会话不存在")
    s_meta = dict(s.get("meta") or {})
    st = dict(s_meta.get("logic_dag_state") or {})
    positions = dict(st.get("positions") or {})
    pruned = set(st.get("pruned_edges") or [])
    custom_edges = list(st.get("custom_edges") or [])
    clip_nodes = list(st.get("clip_nodes") or [])

    if body.reset_layout:
        positions = {}

    if body.positions:
        for nid, xy in body.positions.items():
            if isinstance(xy, dict) and "x" in xy and "y" in xy:
                positions[str(nid)] = {"x": round(float(xy["x"]), 1), "y": round(float(xy["y"]), 1)}

    if body.toggle_edge:
        eid = body.toggle_edge.strip()
        if eid in pruned:
            pruned.discard(eid)
        else:
            pruned.add(eid)

    if body.add_edge and isinstance(body.add_edge, dict):
        f_id = str(body.add_edge.get("from") or "").strip()
        t_id = str(body.add_edge.get("to") or "").strip()
        if f_id and t_id and f_id != t_id:
            eid = f"cw_{f_id}__{t_id}"
            pruned.discard(eid)
            if not any(e.get("id") == eid for e in custom_edges):
                custom_edges.append({
                    "id": eid,
                    "from": f_id,
                    "to": t_id,
                    "label": str(body.add_edge.get("label") or "合流上下文")[:16],
                    "wire_kind": str(body.add_edge.get("wire_kind") or "branch"),
                })

    if body.remove_edge:
        reid = body.remove_edge.strip()
        before_len = len(custom_edges)
        custom_edges = [e for e in custom_edges if e.get("id") != reid]
        if len(custom_edges) == before_len:
            pruned.add(reid)

    if body.add_clip and isinstance(body.add_clip, dict):
        cid = f"clip_{db.new_id()[:8]}"
        quote = str(body.add_clip.get("quote") or "").strip()
        title = str(body.add_clip.get("title") or quote[:24] or "摘录知识节点").strip()
        clip_item = {
            "id": cid,
            "title": title[:38],
            "summary": str(body.add_clip.get("summary") or quote)[:96],
            "quote": quote[:160],
            "message_id": body.add_clip.get("message_id"),
            "parent_id": body.add_clip.get("parent_id"),
            "x": body.add_clip.get("x"),
            "y": body.add_clip.get("y"),
        }
        clip_nodes.append(clip_item)
        if body.add_clip.get("set_focus"):
            st["focus_node_id"] = cid

    if body.remove_clip:
        rcid = body.remove_clip.strip()
        clip_nodes = [c for c in clip_nodes if c.get("id") != rcid]
        custom_edges = [e for e in custom_edges if e.get("from") != rcid and e.get("to") != rcid]
        positions.pop(rcid, None)
        if st.get("focus_node_id") == rcid:
            st["focus_node_id"] = None

    if body.focus_node_id is not None:
        st["focus_node_id"] = body.focus_node_id.strip() or None

    st["positions"] = positions
    st["pruned_edges"] = sorted(pruned)
    st["custom_edges"] = custom_edges
    st["clip_nodes"] = clip_nodes
    s_meta["logic_dag_state"] = st
    sessions.update_session(sid, {"meta": s_meta})
    return _build_session_logic_dag(sid)


_IMAGE_EXTS = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}
_CODE_TEXT_EXTS = {
    ".py", ".c", ".cpp", ".cc", ".h", ".hpp", ".js", ".mjs", ".ts", ".tsx", ".jsx",
    ".sql", ".java", ".rs", ".go", ".sh", ".bat", ".ps1", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".tex", ".log", ".xml", ".svg", ".css",
}
_MAX_UPLOAD_BYTES = 16 * 1024 * 1024


@router.post("/upload-attachment")
async def upload_attachment(request: Request) -> dict:
    """解析聊天框拍照/图片上传或文档/代码文件上传（返回图片 DataURL 或抽取后的文本）。"""
    ctype = request.headers.get("content-type", "")
    if not ctype.startswith("multipart/form-data"):
        raise HTTPException(400, "请通过 multipart/form-data 上传文件或图片")
    form = await request.form()
    uploads = [v for key in ("file", "files") for v in form.getlist(key) if hasattr(v, "read") and hasattr(v, "filename")]
    if not uploads:
        raise HTTPException(400, "未收到上传文件")

    items: list[dict] = []
    errors: list[dict] = []
    for up in uploads:
        fname = ingest.safe_basename(up.filename) or "upload.bin"
        ext = ingest.file_ext(fname)
        raw_mime = (up.content_type or "").split(";")[0].strip().lower()
        try:
            data = await up.read(_MAX_UPLOAD_BYTES + 1)
            if len(data) > _MAX_UPLOAD_BYTES:
                raise ValueError("单个附件上限为 16 MB")
            if not data:
                raise ValueError("文件内容为空")

            if raw_mime.startswith("image/") or ext in _IMAGE_EXTS:
                mime = raw_mime if raw_mime.startswith("image/") else _IMAGE_EXTS.get(ext, "image/png")
                b64 = base64.b64encode(data).decode("ascii")
                items.append({
                    "kind": "image",
                    "filename": fname,
                    "mime": mime,
                    "size": len(data),
                    "data_url": f"data:{mime};base64,{b64}",
                })
            elif ext in ingest.SUPPORTED_EXTS:
                pages = ingest.extract_text(fname, data)
                full_txt = "\n\n".join(p["text"] for p in pages if p.get("text")).strip()
                items.append({
                    "kind": "document",
                    "filename": fname,
                    "size": len(data),
                    "chars": len(full_txt),
                    "text": full_txt[:32000],
                })
            elif ext in _CODE_TEXT_EXTS or raw_mime.startswith("text/"):
                full_txt = ingest.decode_bytes(data).replace("\r\n", "\n").strip()
                try:
                    from ..harness import code_runner
                    code_runner.mirror_uploaded_file(fname, full_txt)
                except Exception:  # noqa: BLE001
                    pass
                items.append({
                    "kind": "code" if ext in _CODE_TEXT_EXTS else "document",
                    "filename": fname,
                    "size": len(data),
                    "chars": len(full_txt),
                    "text": full_txt[:32000],
                })
            else:
                raise ValueError(f"暂不支持的文件类型 {ext or raw_mime}（支持图片、PDF、DOCX、MD、TXT、CSV、JSON 及各类源码文件）")
        except ValueError as e:
            errors.append({"filename": fname, "error": str(e)})
        finally:
            await up.close()

    if not items and errors:
        raise HTTPException(400, errors[0]["error"])
    return {"items": items, "errors": errors}


class SendIn(BaseModel):
    content: str = ""
    images: list[str] | None = None
    attachments: list[dict] | None = None
    skills: list[str] | None = None
    logic_parent_id: str | None = None


@router.post("/sessions/{sid}/send")
async def send(sid: str, body: SendIn):
    return _sse(
        agent.run_turn(
            sid,
            body.content,
            images=body.images,
            attachments=body.attachments,
            skills=body.skills,
            logic_parent_id=body.logic_parent_id,
        )
    )


@router.post("/sessions/{sid}/regenerate")
async def regenerate(sid: str):
    try:
        from ..harness import context as _ctx
        _ctx.invalidate(sid)
    except Exception:  # noqa: BLE001
        pass
    return _sse(agent.run_turn(sid, regenerate=True))


class EditIn(BaseModel):
    message_id: str
    content: str


@router.post("/sessions/{sid}/edit")
async def edit(sid: str, body: EditIn):
    return _sse(agent.run_turn(sid, body.content, edit_message_id=body.message_id))


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: str):
    return {"ok": agent.cancel(run_id)}


class ApproveIn(BaseModel):
    call_id: str
    allow: bool


@router.post("/runs/{run_id}/approve")
def approve(run_id: str, body: ApproveIn):
    return {"ok": agent.approve(run_id, body.call_id, body.allow)}


class SteerIn(BaseModel):
    text: str


@router.post("/runs/{run_id}/steer")
def steer(run_id: str, body: SteerIn):
    """生成中途插话纠偏：将学习者补充要求注入本轮步间队列。"""
    return {"ok": agent.steer(run_id, body.text)}


@router.get("/runs/{run_id}/checkpoints")
def run_checkpoints(run_id: str):
    from ..harness import checkpoints
    return {"run_id": run_id, "items": checkpoints.list_run_checkpoints(run_id)}


@router.post("/runs/{run_id}/revert")
def revert_run(run_id: str):
    """一键撤回指定轮次的全部笔记与练习区代码写操作。"""
    from ..harness import checkpoints
    return checkpoints.revert_run(run_id)


class EndIn(BaseModel):
    style: str | None = None


@router.post("/sessions/{sid}/end")
async def end(sid: str, body: EndIn):
    return await session_end.create_draft(sid, body.style)


class MessageDraftIn(BaseModel):
    message_id: str | None = None
    title: str | None = None
    body: str | None = None
    folder: str | None = None
    subject: str | None = None
    style: str | None = None


@router.post("/sessions/{sid}/message-draft")
async def create_message_draft(sid: str, body: MessageDraftIn):
    return await session_end.create_message_draft(
        sid,
        message_id=body.message_id or "",
        title=body.title or "",
        body=body.body or "",
        folder=body.folder or "",
        subject=body.subject or "",
        style_id=body.style,
    )


@router.get("/drafts")
def drafts(status: str | None = "pending", session_id: str | None = None):
    return session_end.list_drafts(status if status != "all" else None, session_id=session_id)


@router.get("/drafts/{did}")
def draft(did: str):
    d = session_end.get_draft(did)
    if not d:
        raise HTTPException(404, "草稿不存在")
    return d


class AcceptIn(BaseModel):
    title: str | None = None
    body: str | None = None
    folder: str | None = None
    subject: str | None = None
    accepted_links: list[int] | None = None
    links: list[dict] | None = None


@router.put("/drafts/{did}")
def update_draft(did: str, body: AcceptIn):
    try:
        return session_end.update_draft(did, body.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.post("/drafts/{did}/restyle")
async def restyle_draft(did: str, body: EndIn):
    try:
        return await session_end.restyle_note_draft(did, body.style or "deep_logic")
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.post("/drafts/{did}/accept")
async def accept(did: str, body: AcceptIn):
    try:
        return await session_end.accept_draft(did, body.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.post("/drafts/{did}/reject")
def reject(did: str):
    session_end.reject_draft(did)
    return {"ok": True}


class SignalIn(BaseModel):
    kind: str                    # quiz_correct | quiz_wrong | lost | easy | recall_good | recall_bad
    concept: str | None = None
    value: float | None = None


class HighlightItem(BaseModel):
    id: str
    text: str
    color: str = "amber"


class MessageHighlightsIn(BaseModel):
    highlights: list[HighlightItem] = []


@router.patch("/messages/{mid}/highlights")
def update_message_highlights(mid: str, body: MessageHighlightsIn):
    """保存学习者在某条回答中划词标黄的重点片段（持久化在 message.meta.highlights，供复习与深度笔记自动引用）。"""
    import re

    m = sessions.get_message(mid)
    if not m:
        raise HTTPException(404, "消息不存在")
    cleaned: list[dict] = []
    seen_txt: set[str] = set()
    for item in (body.highlights or [])[:30]:
        txt = re.sub(r"\s+", " ", str(item.text or "")).strip()[:360]
        if len(txt) < 2 or txt in seen_txt:
            continue
        seen_txt.add(txt)
        cleaned.append({
            "id": str(item.id or f"hl_{len(cleaned) + 1}")[:40],
            "text": txt,
            "color": str(item.color or "amber")[:16],
        })
    meta = dict(m.get("meta") or {})
    meta["highlights"] = cleaned
    sessions.update_message(mid, {"meta": meta})
    return {"ok": True, "message_id": mid, "highlights": cleaned}


@router.post("/sessions/{sid}/compact")
async def compact_session_history(sid: str):
    """手动一键压缩早期对话上下文，释放窗口预算并保持最近核心轮次不断裂。"""
    import asyncio
    from ..providers.registry import llm_for

    s = sessions.get_session(sid)
    if not s:
        raise HTTPException(404, "会话不存在")
    rows = sessions.list_messages(sid)
    meta = dict(s.get("meta") or {})
    upto = meta.get("compacted_upto")
    if upto:
        ids = [r["id"] for r in rows]
        if upto in ids:
            rows = rows[ids.index(upto) + 1 :]
    if len(rows) < 4:
        return {"ok": True, "compacted": 0, "summary": s.get("summary") or ""}

    keep_from = max(1, len(rows) - 4)
    while keep_from > 0 and rows[keep_from]["role"] != "user":
        keep_from -= 1
    if keep_from <= 0:
        return {"ok": True, "compacted": 0, "summary": s.get("summary") or ""}

    old = rows[:keep_from]
    prev_sum = s.get("summary") or ""
    summary = await agent.compact_rows(sid, old, prev_summary=prev_sum, timeout=18.0)

    meta["compacted_upto"] = old[-1]["id"]
    sessions.update_session(sid, {"summary": summary, "meta": meta})
    ctxeng.invalidate(sid)
    return {"ok": True, "compacted": len(old), "summary": summary}


@router.post("/sessions/{sid}/signal")
async def signal(sid: str, body: SignalIn):
    """前端交互信号（小测作答、没听懂、太简单）→ 学习者模型与掌握度。"""
    out: dict = {"ok": True}
    try:
        from ..learn import learner
        cid, subject = None, None
        if body.concept:
            try:
                from ..graph import graph
                c = graph.find_concept(body.concept)
                if c:
                    cid, subject = c["id"], c.get("subject")
            except ImportError:
                pass
        learner.record_signal(body.kind, cid, body.value, subject)
        s = sessions.get_session(sid) or {}
        meta = s.get("meta") or {}
        sig = (meta.get("signals") or [])[-9:] + [body.kind]
        meta["signals"] = sig
        sessions.update_session(sid, {"meta": meta})
        out["adapt"] = learner.adapt_state(sig)
        if cid:
            from ..graph import graph
            out["concept"] = graph.get_concept(cid)
    except ImportError:
        pass
    return out
