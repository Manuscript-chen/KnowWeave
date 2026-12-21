"""学习路径轨迹、前置漏洞诊断、路径定制拆细与 AI 目标编排深模块。"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any

from .. import config, db
from ..errors import DomainValueError
from ..graph import subjects
from . import drafts as draft_store
from . import exercises, learner
from .daily_plan import (
    PREREQ_RED_MASTERY,
    PREREQ_RED_RISK,
    PREREQ_YELLOW_MASTERY,
    PREREQ_YELLOW_RISK,
    GENERIC_SESSION_RE,
    _GENERIC_SESSION_RE,
    _clean_topic_label,
    _concept_retrievability_map,
    _concept_wrong_set,
    _concise_concept_label,
    _daily_minutes,
    _detect_today_live_focus,
    _gcall,
    _graph,
    _infer_discipline,
    _is_code_identifier_noise,
    _is_isolated_note_path,
    _iso_to_local_date,
    _real_engaged_concept_ids,
    _record_dismissed_learning_paths,
    _resolve,
    _resolve_today_anchor,
    _sort_active_goals_by_priority,
    create_goal,
    daily_plan,
    enforce_manual_uncheck_guard,
    get_dismissed_learning_paths,
    get_mainline_pin,
    invalidate_today_plan,
    list_goals,
    starter_concepts_for_identity,
    truncate_math_safe,
    undismiss_learning_path,
    update_goal,
)

log = logging.getLogger("kw.learn")

_GENERIC_SUBJECT_SET: frozenset[str] = frozenset({
    "", "综合", "综合学习", "综合笔记", "通用", "未分类", "核心主线", "进阶路径", "其他",
    "学习笔记", "general", "misc", "other",
})
_COMPOSITE_SUBJECT_RE = re.compile(r"[/\\,，、;；|]|(?:与|和|及|＋|\+)")


def _is_composite_subject(raw: str | None) -> bool:
    s = str(raw or "").strip()
    if not s:
        return False
    # 单个固有学科名含“与”者不视为多学科杂糅（如“算法与图论”“运筹与建模”“电子与嵌入式”“经管与金融”“生物与医学”）
    if s in ("算法与图论", "运筹与建模", "电子与嵌入式", "经管与金融", "生物与医学", "数据结构与算法"):
        return False
    return bool(_COMPOSITE_SUBJECT_RE.search(s))


def _resolve_concept_subject(
    item_name: str,
    *,
    explicit_subject: str = "",
    goal_subject: str = "",
    goal_title: str = "",
    major: str = "",
) -> str:
    """为单个知识点保留其真实独立学科名，严禁用学习者全局 major 一刀切覆盖英语/政治等独立科目。"""
    nm = str(item_name or "").strip()
    exp = str(explicit_subject or "").strip()
    g_sub = str(goal_subject or "").strip()
    g_tit = str(goal_title or "").strip()
    maj = str(major or "").strip()

    inferred_nm = _infer_discipline(nm, "") if nm else ""

    # 1) 显式单学科名（且不是把多科复合 major 强贴到异科知识点上）优先保留
    if exp and exp.casefold() not in _GENERIC_SUBJECT_SET and not _is_composite_subject(exp):
        exp_disc = _infer_discipline("", exp)
        if not (inferred_nm and exp_disc and inferred_nm.casefold() != exp_disc.casefold() and exp.casefold() == maj.casefold()):
            return exp[:16]

    # 2) 按概念名本身精准识别独立学科（如 英语/政治/操作系统/计算机组成原理/高等工程数学）
    if inferred_nm:
        return inferred_nm[:16]

    # 3) 其次采用目标自身干净学科或目标标题识别的学科（绝不越权让 major 覆盖独立目标）
    if g_sub and g_sub.casefold() not in _GENERIC_SUBJECT_SET and not _is_composite_subject(g_sub):
        if g_sub.casefold() != maj.casefold() or not g_tit or _infer_discipline(g_tit, "") == _infer_discipline("", g_sub):
            return g_sub[:16]

    inferred_title = _infer_discipline(g_tit, "") if g_tit else ""
    if inferred_title:
        return inferred_title[:16]

    if g_tit and not _is_composite_subject(g_tit):
        return g_tit[:16]
    if exp and exp.casefold() not in _GENERIC_SUBJECT_SET:
        return exp[:16]
    if g_sub and g_sub.casefold() not in _GENERIC_SUBJECT_SET:
        return g_sub[:16]
    if maj and not _is_composite_subject(maj):
        return maj[:16]
    return (g_tit or maj or "核心主线")[:16]


_SUBJECT_UMBRELLAS: dict[str, frozenset[str]] = {
    "数学": frozenset({"数学", "高等工程数学", "微积分", "线性代数", "概率论", "离散数学", "运筹与建模"}),
    "电子": frozenset({"电子", "电子与嵌入式", "数字逻辑电路", "嵌入式系统", "计算机组成原理"}),
    "电子与嵌入式": frozenset({"电子", "电子与嵌入式", "数字逻辑电路", "嵌入式系统", "计算机组成原理"}),
    "计算机科学": frozenset({
        "计算机科学", "计算机组成原理", "操作系统", "计算机网络", "数据库系统",
        "算法与图论", "数据结构与算法", "编程语言机理", "数字逻辑电路", "嵌入式系统",
    }),
    "外语学习": frozenset({"外语学习", "英语", "日语"}),
}


def _canon_discipline(subj: str | None, name: str = "") -> str:
    n_disc = _infer_discipline(name, "") if name else ""
    if n_disc:
        return n_disc
    raw = str(subj or "").strip()
    if not raw or raw.casefold() in _GENERIC_SUBJECT_SET or _is_composite_subject(raw):
        return ""
    if raw in _SUBJECT_UMBRELLAS:
        return raw
    return _infer_discipline("", raw) or raw


def _subjects_compatible_for_prereq(
    subj_a: str | None,
    subj_b: str | None,
    name_a: str = "",
    name_b: str = "",
) -> bool:
    """硬拦截跨学科自动前置连边（如 英语->政治、高等数学->操作系统、操作系统->英语），允许同科及“大类母学科 ↔ 子学科”（如 数学↔离散数学、电子↔数字逻辑电路）。"""
    ca = _canon_discipline(subj_a, name_a)
    cb = _canon_discipline(subj_b, name_b)
    if not ca or not cb:
        return True
    if ca.casefold() == cb.casefold():
        return True
    if ca in _SUBJECT_UMBRELLAS and cb in _SUBJECT_UMBRELLAS[ca]:
        return True
    if cb in _SUBJECT_UMBRELLAS and ca in _SUBJECT_UMBRELLAS[cb]:
        return True
    return False


def _subject_chain_bucket(subj: str | None, name: str = "") -> str:
    c = _canon_discipline(subj, name)
    return c.casefold() if c else "__generic__"


def _find_compatible_prev(last_by_bucket: dict[str, dict[str, Any]], cur_node: dict[str, Any], fallback_prev: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """在已遍历节点中寻找与 cur_node 同学科（或母子学科兼容）的最近前驱：优先紧邻上一步，跨科时再回退到同科最近节点。"""
    cur_s = cur_node.get("subject")
    cur_n = str(cur_node.get("name") or "")
    if fallback_prev is not None and _subjects_compatible_for_prereq(
        fallback_prev.get("subject"), cur_s, str(fallback_prev.get("name") or ""), cur_n
    ):
        return fallback_prev
    b = _subject_chain_bucket(cur_s, cur_n)
    if b in last_by_bucket:
        cand = last_by_bucket[b]
        if _subjects_compatible_for_prereq(cand.get("subject"), cur_s, str(cand.get("name") or ""), cur_n):
            return cand
    for cand in reversed(list(last_by_bucket.values())):
        if _subjects_compatible_for_prereq(cand.get("subject"), cur_s, str(cand.get("name") or ""), cur_n):
            return cand
    return None

def prereq_diagnostics(
    anchor_ref: str | None = None,
    *,
    max_hops: int = 2,
    red_mastery: float = PREREQ_RED_MASTERY,
    red_risk: float = PREREQ_RED_RISK,
    yellow_mastery: float = PREREQ_YELLOW_MASTERY,
    yellow_risk: float = PREREQ_YELLOW_RISK,
    plan_blocks: list[dict] | None = None,
) -> dict[str, Any]:
    """沿知识网 prereq 边从今日锚点逆向回溯 1–2 跳，融合掌握度、C++17 FSRS 遗忘提取率与错题状态，
    产出红/黄/绿三档前置体检结果（100% 确定性算法，0 LLM 调用）。
    """
    anchor = _resolve_today_anchor(plan_blocks=plan_blocks, anchor_ref=anchor_ref)
    thresholds = {
        "red_mastery": red_mastery,
        "red_risk": red_risk,
        "yellow_mastery": yellow_mastery,
        "yellow_risk": yellow_risk,
    }
    if not anchor:
        return {
            "anchor": None,
            "thresholds": thresholds,
            "nodes": [],
            "red_nodes": [],
            "yellow_nodes": [],
            "green_nodes": [],
        }

    # 逆向 1–2 跳 BFS（src 是前置，dst 是下游目标；同时透传 confirmed / origin，防止未确认 AI 提案强行插队今日计划）
    visited: set[str] = {anchor["id"]}
    frontier: list[tuple[dict, int]] = [(anchor, 0)]
    raw_prereqs: list[tuple[dict, int, str, bool, str]] = []
    while frontier:
        cur_node, depth = frontier.pop(0)
        if depth >= max(1, min(3, int(max_hops))):
            continue
        links = db.q(
            "SELECT src, dst, reason, confirmed, origin FROM concept_links WHERE dst=? AND type='prereq' AND valid_to IS NULL",
            (cur_node["id"],),
        )
        for lk in links:
            src_id = str(lk.get("src") or "")
            if not src_id or src_id in visited:
                continue
            src_c = _gcall("get_concept", src_id)
            if not src_c or (src_c.get("kind") or "concept") == "idea":
                continue
            visited.add(src_id)
            is_conf = bool(lk.get("confirmed"))
            lk_origin = str(lk.get("origin") or "")
            raw_prereqs.append((src_c, depth + 1, str(cur_node.get("name") or ""), is_conf, lk_origin))
            frontier.append((src_c, depth + 1))

    all_nodes_for_ret = [anchor, *[x[0] for x in raw_prereqs]]
    ret_map = _concept_retrievability_map(all_nodes_for_ret)
    wrong_set = _concept_wrong_set()

    nodes_out: list[dict[str, Any]] = []
    for pc, hop, parent_name, is_conf, lk_origin in raw_prereqs:
        cid = str(pc["id"])
        cname = str(pc.get("name") or "")
        m = round(float(pc.get("mastery") or 0.0), 3)
        r_val = round(float(ret_map.get(cid, 0.0)), 3)
        has_wrong = (cid.lower() in wrong_set) or (cname.lower() in wrong_set)
        risk = round(0.5 * (1.0 - m) + 0.3 * (1.0 - r_val) + (0.2 if has_wrong else 0.0), 3)
        if m < red_mastery or risk >= red_risk:
            zone = "red"
        elif m < yellow_mastery or risk >= yellow_risk:
            zone = "yellow"
        else:
            zone = "green"

        reasons: list[str] = [f"掌握度 {int(round(m * 100))}%"]
        if r_val < 0.65 and m > 0:
            reasons.append(f"记忆保持 {int(round(r_val * 100))}%")
        if has_wrong:
            reasons.append("有未过关错题")
        if not is_conf:
            reasons.append("待确认提案")
        nodes_out.append({
            "id": cid,
            "name": _concise_concept_label(cname),
            "full_name": cname,
            "subject": pc.get("subject") or "",
            "status": pc.get("status") or "new",
            "hop": hop,
            "parent_name": _concise_concept_label(parent_name),
            "mastery": m,
            "retrievability": r_val,
            "has_wrong": has_wrong,
            "risk": risk,
            "zone": zone,
            "confirmed": is_conf,
            "origin": lk_origin,
            "reason": " · ".join(reasons),
        })

    # 排序：先按 hop 升序（更近前置优先），再按 risk 降序
    nodes_out.sort(key=lambda x: (0 if x["zone"] == "red" else (1 if x["zone"] == "yellow" else 2), x["hop"], -x["risk"]))
    return {
        "anchor": {
            "id": anchor["id"],
            "name": _concise_concept_label(anchor.get("name") or ""),
            "full_name": anchor.get("name") or "",
            "subject": anchor.get("subject") or "",
            "mastery": round(float(anchor.get("mastery") or 0.0), 3),
            "retrievability": round(float(ret_map.get(anchor["id"], 0.0)), 3),
            "status": anchor.get("status") or "new",
        },
        "thresholds": thresholds,
        "nodes": nodes_out,
        "red_nodes": [n for n in nodes_out if n["zone"] == "red" and n["confirmed"]],
        "yellow_nodes": [n for n in nodes_out if n["zone"] == "yellow" and n["confirmed"]],
        "green_nodes": [n for n in nodes_out if n["zone"] == "green" and n["confirmed"]],
        "proposed_nodes": [n for n in nodes_out if not n["confirmed"]],
    }


def _concept_note_count_map() -> dict[str, int]:
    return {
        str(r["concept_id"]): int(r["cnt"] or 0)
        for r in db.q("SELECT concept_id, COUNT(*) AS cnt FROM concept_notes GROUP BY concept_id")
        if r.get("concept_id")
    }


def _last_activity_ts_map() -> dict[str, str]:
    """每个概念最近一次实质学习事件时间戳（回退 concepts.updated）。"""
    out: dict[str, str] = {}
    for r in db.q(
        "SELECT concept_id, MAX(created) AS last_ts FROM concept_behavior_events "
        "WHERE event_type != 'touched' GROUP BY concept_id"
    ):
        if r.get("concept_id") and r.get("last_ts"):
            out[str(r["concept_id"])] = str(r["last_ts"])
    return out


def _order_merged_path_ids(primary_id: str, primary_chain: list[str], extra_chains: list[list[str]]) -> list[str]:
    """将主路径与同主题/同连通分量的分支路径合并为干净、无交叉跳线的展示顺序：
    每个真实前置链内部保持原拓扑顺序连续排列，主锚点所在链置前，绝不凭空伪造链间连边。
    """
    ordered: list[str] = []
    seen: set[str] = set()
    for cid in primary_chain:
        s = str(cid or "")
        if s and s not in seen:
            seen.add(s)
            ordered.append(s)
    if primary_id and primary_id not in seen:
        seen.add(primary_id)
        ordered.append(primary_id)
    for ch in extra_chains:
        for cid in ch:
            s = str(cid or "")
            if s and s not in seen:
                seen.add(s)
                ordered.append(s)
    return ordered


def _concept_canon_subject(c: dict[str, Any] | None, *, session_hint: str = "") -> str:
    if not c:
        return ""
    return subjects.normalize_subject(
        c.get("subject"),
        str(c.get("name") or ""),
        note_path=str(c.get("note_path") or ""),
        session_hint=session_hint,
    )


def _node_compatible_with_anchor(anchor_subj: str, c: dict[str, Any] | None, aid: str) -> bool:
    if not c:
        return False
    if str(c.get("id") or "") == aid:
        return True
    if not anchor_subj:
        return True
    c_subj = _concept_canon_subject(c)
    if not c_subj:
        return True
    return subjects.are_subjects_prereq_compatible(anchor_subj, c_subj)


def _build_focus_window(nodes_out: list[dict[str, Any]], aid: str, max_visible: int = 6) -> dict[str, Any]:
    """围绕当前焦点精选 5–7 步核心可见窗口，其余已掌握上游与次要节点折叠计数。"""
    total = len(nodes_out)
    cap = max(5, min(7, int(max_visible or 6)))
    if total <= cap:
        return {
            "visible_ids": [str(n["id"]) for n in nodes_out],
            "collapsed_mastered": 0,
            "collapsed_other": 0,
            "total_count": total,
        }

    idx_by_id = {str(n["id"]): i for i, n in enumerate(nodes_out)}
    a_idx = idx_by_id.get(aid, total - 1)
    selected: set[int] = {a_idx}

    # 1) 最急红/黄前置（优先锚点上游，最多 2 步）
    weak_cands = [
        i for i, n in enumerate(nodes_out)
        if i != a_idx and n.get("zone") in ("red", "yellow")
    ]
    weak_cands.sort(
        key=lambda i: (
            0 if i < a_idx else 1,
            0 if nodes_out[i].get("zone") == "red" else 1,
            -float(nodes_out[i].get("risk") or 0.0),
            abs(i - a_idx),
        )
    )
    for wi in weak_cands[:2]:
        selected.add(wi)

    # 2) 锚点紧邻下一步 / 活跃邻域（最多 2 步）
    next_cands = [i for i in range(a_idx + 1, total) if i not in selected]
    next_cands.sort(key=lambda i: (0 if nodes_out[i].get("zone") != "green" else 1, i - a_idx))
    for ni in next_cands[:2]:
        if len(selected) < cap:
            selected.add(ni)

    # 3) 按距离锚点由近及远补齐至 cap 步（优先未掌握节点）
    if len(selected) < cap:
        rem = [i for i in range(total) if i not in selected]
        rem.sort(
            key=lambda i: (
                0 if nodes_out[i].get("zone") != "green" else 1,
                abs(i - a_idx),
                0 if i < a_idx else 1,
            )
        )
        for ri in rem:
            selected.add(ri)
            if len(selected) >= cap:
                break

    visible_ids = [str(nodes_out[i]["id"]) for i in sorted(selected)]
    hidden_nodes = [nodes_out[i] for i in range(total) if i not in selected]
    collapsed_mastered = sum(
        1 for n in hidden_nodes
        if n.get("zone") == "green" or n.get("status") == "mastered" or float(n.get("mastery") or 0.0) >= 0.8
    )
    collapsed_other = len(hidden_nodes) - collapsed_mastered
    return {
        "visible_ids": visible_ids,
        "collapsed_mastered": collapsed_mastered,
        "collapsed_other": collapsed_other,
        "total_count": total,
    }


def build_learning_path_detail(target_id: str, *, include_ids: list[str] | None = None) -> dict[str, Any] | None:
    """为任意指定在学知识点（或合并后的同主题学习脉络）构建不限长度的真实学习路径（严守同科硬墙、零伪造连边）：
    - `nodes`：沿 `prereq / extend` 反向拓扑排出的完整前置序列 + 目标节点本身（传入 `include_ids` 时合并同科分支）；
    - `edges`：严格来自 `concept_links` 的真实有效有向边（前端仅依真实边绘制箭头，未连边分支绝不画假箭头）；
    - `next_steps`：从路径节点出发 1 跳下游可解锁进阶节点（严格同科）；
    - `focus_window`：围绕当前焦点精选的 5–7 步窗口及折叠统计；
    - `diagnostics`：针对该锚点的 1–3 跳红/黄/绿前置体检结果。
    """
    anchor = _resolve(target_id)
    if not anchor:
        return None
    aid = str(anchor["id"])
    anchor_subj = _concept_canon_subject(anchor)
    primary_ids: list[str] = _gcall("learning_path", aid, default=[aid]) or [aid]
    if aid not in primary_ids:
        primary_ids.append(aid)

    extra_chains: list[list[str]] = []
    for raw_eid in include_ids or []:
        ec = _resolve(str(raw_eid))
        if not ec:
            continue
        eid = str(ec["id"])
        if eid == aid or not _node_compatible_with_anchor(anchor_subj, ec, aid):
            continue
        ech = _gcall("learning_path", eid, default=[eid]) or [eid]
        if eid not in ech:
            ech.append(eid)
        extra_chains.append(ech)

    path_ids = _order_merged_path_ids(aid, primary_ids, extra_chains) if extra_chains else primary_ids

    path_concepts = [
        c for cid in path_ids
        if (c := _gcall("get_concept", cid)) and _node_compatible_with_anchor(anchor_subj, c, aid)
    ]
    if not path_concepts:
        path_concepts = [anchor]
    elif all(str(c["id"]) != aid for c in path_concepts):
        path_concepts.append(anchor)
    id_set = {str(c["id"]) for c in path_concepts}

    from ..graph import curator

    ret_map = _concept_retrievability_map(path_concepts)
    wrong_set = _concept_wrong_set()
    note_counts = _concept_note_count_map()

    nodes_out: list[dict[str, Any]] = []
    for idx, c in enumerate(path_concepts):
        cid = str(c["id"])
        cname = str(c.get("name") or "")
        m = round(float(c.get("mastery") or 0.0), 3)
        r_val = round(float(ret_map.get(cid, 0.0)), 3)
        has_wrong = (cid.lower() in wrong_set) or (cname.lower() in wrong_set)
        risk = round(0.5 * (1.0 - m) + 0.3 * (1.0 - r_val) + (0.2 if has_wrong else 0.0), 3)
        is_coarse_node = curator.is_coarse_concept(c)
        if cid == aid:
            zone = "anchor"
            reason = f"当前学习目标 · 掌握度 {int(round(m * 100))}%"
        elif m >= 0.8 or c.get("status") == "mastered":
            zone = "green"
            reason = f"前置已稳 · 掌握度 {int(round(m * 100))}%"
        elif m < PREREQ_RED_MASTERY or risk >= PREREQ_RED_RISK:
            zone = "red"
            reason = f"建议先补 · 掌握度 {int(round(m * 100))}%" + (" · 有未过关错题" if has_wrong else "")
        elif m < PREREQ_YELLOW_MASTERY or risk >= PREREQ_YELLOW_RISK:
            zone = "yellow"
            reason = f"待巩固前置 · 掌握度 {int(round(m * 100))}%"
        else:
            zone = "green"
            reason = f"基础较稳 · 掌握度 {int(round(m * 100))}%"

        nodes_out.append({
            "id": cid,
            "order": idx,
            "name": _concise_concept_label(cname),
            "full_name": cname,
            "subject": _concept_canon_subject(c) or str(c.get("subject") or ""),
            "summary": str(c.get("summary") or ""),
            "status": str(c.get("status") or "new"),
            "mastery": m,
            "retrievability": r_val,
            "has_wrong": has_wrong,
            "risk": risk,
            "zone": zone,
            "reason": reason,
            "note_count": note_counts.get(cid, 1 if c.get("note_path") else 0),
            "is_coarse": is_coarse_node,
        })

    # 严格查询路径节点之间的真实有效有向边
    edges_out: list[dict[str, Any]] = []
    if len(id_set) >= 2:
        all_links = _gcall("list_links", default=[]) or []
        for lk in all_links:
            s_id = str(lk.get("src") or "")
            d_id = str(lk.get("dst") or "")
            ltype = str(lk.get("type") or "")
            if s_id in id_set and d_id in id_set and s_id != d_id and ltype in ("prereq", "extend", "part", "apply"):
                edges_out.append({
                    "id": str(lk.get("id") or f"{s_id}->{d_id}"),
                    "src": s_id,
                    "dst": d_id,
                    "type": ltype,
                    "confirmed": bool(lk.get("confirmed", True)),
                    "reason": str(lk.get("reason") or ""),
                })

    # 1 跳下游可解锁进阶概念
    next_steps: list[dict[str, Any]] = []
    seen_next: set[str] = set()
    for lk in db.q(
        "SELECT dst, type, reason FROM concept_links "
        "WHERE src=? AND type IN ('prereq', 'extend', 'apply') AND valid_to IS NULL",
        (aid,),
    ):
        nid = str(lk.get("dst") or "")
        if not nid or nid in id_set or nid in seen_next:
            continue
        nc = _gcall("get_concept", nid)
        if not nc or nc.get("kind") == "idea":
            continue
        if not _node_compatible_with_anchor(anchor_subj, nc, aid):
            continue
        if nc.get("status") == "mastered" or float(nc.get("mastery") or 0.0) >= 0.8:
            continue
        seen_next.add(nid)
        next_steps.append({
            "id": nid,
            "name": _concise_concept_label(nc.get("name") or ""),
            "full_name": str(nc.get("name") or ""),
            "subject": _concept_canon_subject(nc) or str(nc.get("subject") or ""),
            "mastery": round(float(nc.get("mastery") or 0.0), 3),
            "status": str(nc.get("status") or "new"),
            "relation": str(lk.get("type") or "extend"),
            "reason": str(lk.get("reason") or nc.get("summary") or ""),
        })
        if len(next_steps) >= 4:
            break

    # 查找与该路径中任意知识点 #Tag 绑定的网课课程，方便从首页路径一键直达对应网课
    path_names_ci = {
        str(nd.get("full_name") or nd.get("name") or "").strip().casefold()
        for nd in nodes_out
        if str(nd.get("full_name") or nd.get("name") or "").strip()
    }
    related_lessons: list[dict[str, Any]] = []
    if path_names_ci:
        try:
            for ml in db.q(
                "SELECT id, title, tags_json, duration_sec, playback_sec, chapters_json, completed_chapters_json, notes_path "
                "FROM media_lessons ORDER BY updated DESC LIMIT 40"
            ):
                mtags = config.loads(ml.get("tags_json"), []) or []
                matched_tags: list[str] = []
                for tg in mtags:
                    tg_clean = str(tg or "").strip().lstrip("#")
                    leaf = tg_clean.rsplit("/", 1)[-1].strip().casefold()
                    if tg_clean.casefold() in path_names_ci or (leaf and leaf in path_names_ci):
                        matched_tags.append(tg_clean)
                if not matched_tags:
                    continue
                chs = config.loads(ml.get("chapters_json"), []) or []
                done_chs = config.loads(ml.get("completed_chapters_json"), []) or []
                dur = float(ml.get("duration_sec") or 0)
                psec = float(ml.get("playback_sec") or 0)
                if chs:
                    prog_pct = min(100, round(100.0 * len([x for x in done_chs if isinstance(x, int) and 0 <= x < len(chs)]) / max(1, len(chs))))
                elif dur > 0:
                    prog_pct = min(100, round(100.0 * psec / dur))
                else:
                    prog_pct = 0
                related_lessons.append({
                    "id": ml["id"],
                    "title": ml["title"],
                    "matched_tags": matched_tags,
                    "progress_pct": int(prog_pct),
                    "playback_sec": round(psec, 1),
                    "notes_path": ml.get("notes_path") or "",
                })
                if len(related_lessons) >= 4:
                    break
        except Exception as exc:  # noqa: BLE001
            log.debug("Failed loading related media lessons for path %s: %s", aid, exc)

    diag = prereq_diagnostics(anchor_ref=aid, max_hops=3, plan_blocks=[])
    anchor_payload = dict(
        diag.get("anchor")
        or {
            "id": aid,
            "name": _concise_concept_label(anchor.get("name") or ""),
            "full_name": anchor.get("name") or "",
            "subject": anchor.get("subject") or "",
            "mastery": round(float(anchor.get("mastery") or 0.0), 3),
            "status": anchor.get("status") or "new",
        }
    )
    anchor_payload["is_coarse"] = curator.is_coarse_concept(anchor)
    if anchor_subj:
        anchor_payload["subject"] = anchor_subj
    coarse_ids = [n["id"] for n in nodes_out if n.get("is_coarse")]
    focus_window = _build_focus_window(nodes_out, aid, max_visible=6)
    return {
        "anchor": anchor_payload,
        "nodes": nodes_out,
        "edges": edges_out,
        "next_steps": next_steps,
        "related_lessons": related_lessons,
        "focus_window": focus_window,
        "has_prereqs": len(nodes_out) > 1 and len(edges_out) > 0,
        "has_coarse_nodes": bool(coarse_ids),
        "coarse_node_ids": coarse_ids,
        "length": len(nodes_out),
        "diagnostics": diag,
    }


def _recent_study_sessions(limit: int = 8) -> list[dict[str, Any]]:
    """读取近期有真实用户提问的非归档对话会话，供首页路径与聊天定制按实际对话内容精准聚焦。"""
    rows = db.q(
        "SELECT s.id, s.title, s.topic, s.meta, s.updated, "
        "(SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id AND m.role='user' AND COALESCE(m.hidden, 0)=0) AS user_turns, "
        "(SELECT m2.content FROM messages m2 WHERE m2.session_id = s.id AND m2.role='user' AND COALESCE(m2.hidden, 0)=0 "
        " ORDER BY m2.rowid DESC LIMIT 1) AS last_q "
        "FROM sessions s WHERE COALESCE(s.archived, 0)=0 ORDER BY s.updated DESC LIMIT ?",
        (max(1, int(limit) * 2),),
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        turns = int(r.get("user_turns") or 0)
        if turns <= 0:
            continue
        raw_t = _clean_topic_label(r.get("topic") or r.get("title") or "")
        last_q = " ".join(str(r.get("last_q") or "").split()).strip()
        disp = raw_t if (raw_t and not _GENERIC_SESSION_RE.match(raw_t)) else truncate_math_safe(last_q, 24)
        if not disp:
            continue
        meta = config.loads(r.get("meta"), {}) or {}
        out.append({
            "id": str(r["id"]),
            "title": disp[:36],
            "topic": raw_t[:36],
            "last_question": truncate_math_safe(last_q, 60),
            "concept_id": str(meta.get("last_active_concept_id") or ""),
            "user_turns": turns,
            "updated": str(r.get("updated") or ""),
        })
        if len(out) >= limit:
            break
    return out


_GENERIC_TRACK_SUBJECTS: set[str] = {"", "通用", "未分类", "综合", "其他", "general", "misc", "other"}


def list_learning_path_tracks(limit: int = 16) -> dict[str, Any]:
    """列出克制、自动合并且聚焦真实聊天与在学内容的可切换学习路径入口：
    1) 优先仅展示真实在学/聊过/写过笔记/有行为记录的原子概念（不再把一堆未碰过的目标骨架全摊成一排）；
    2) 同链上游节点一律折叠进下游终点（不再把 A、A→B、A→B→C 拆成三个重复 Tab）；
    3) 同一连通分量、同一对话会话或同一具体学科下的多个在学原子知识点自动合并为 1 条统一路径（保留真实边、绝不画假箭头）；
    4) 无逻辑关系时按「最近在学 + 掌握度较高但未满（收口优先）」排序，同时附带近期真实对话列表供按聊天内容更新。
    """
    from ..graph import curator

    mainline_anchor = _resolve_today_anchor()
    dismissed_ids = get_dismissed_learning_paths()
    mainline_id = str(mainline_anchor["id"]) if mainline_anchor and str(mainline_anchor["id"]) not in dismissed_ids else ""
    note_counts = _concept_note_count_map()
    last_act = _last_activity_ts_map()
    engaged_ids = _real_engaged_concept_ids()
    recent_chats = _recent_study_sessions(limit=6)
    chat_concept_map: dict[str, dict[str, Any]] = {}
    for rc in recent_chats:
        if rc.get("concept_id") and rc["concept_id"] not in chat_concept_map and rc["concept_id"] not in dismissed_ids:
            chat_concept_map[rc["concept_id"]] = rc

    all_concepts = _gcall("list_concepts", default=[]) or []
    by_id = {str(c["id"]): c for c in all_concepts if c.get("id")}

    # 统计每个概念是否存在前置边（has_prereqs），绝不做跨科无向边传递合并
    prereq_in: dict[str, int] = {}
    for lk in db.q(
        "SELECT src, dst, type FROM concept_links "
        "WHERE type IN ('prereq', 'extend') AND valid_to IS NULL"
    ):
        s_id = str(lk.get("src") or "")
        d_id = str(lk.get("dst") or "")
        if not s_id or not d_id or s_id == d_id:
            continue
        prereq_in[d_id] = prereq_in.get(d_id, 0) + 1

    goal_ids: set[str] = set()
    goal_entry_ids: list[str] = []
    for gl in _sort_active_goals_by_priority(list_goals(active_only=True)):
        for ref in gl.get("concepts") or []:
            hit = _resolve(str(ref))
            if hit and hit.get("kind") != "idea" and hit.get("status") != "mastered" and float(hit.get("mastery") or 0.0) < 0.8:
                cid = str(hit["id"])
                if cid in dismissed_ids or _is_isolated_note_path(hit.get("note_path")):
                    continue
                goal_ids.add(cid)
                if cid not in goal_entry_ids:
                    goal_entry_ids.append(cid)

    # 1) 先收集「真实在学 / 聊过 / 写过 Tag 笔记 / 手标过」的高信号概念（绝不把几十个未动过的预设/目标占位堆满屏幕）
    active_cand_ids: set[str] = set()
    for c in all_concepts:
        if c.get("kind") == "idea":
            continue
        cid = str(c["id"])
        if cid in dismissed_ids or _is_isolated_note_path(c.get("note_path")):
            continue
        m = float(c.get("mastery") or 0.0)
        st = str(c.get("status") or "new")
        if st == "mastered" or m >= 0.8:
            continue
        origin = str(c.get("source_origin") or "")
        if origin in ("kb_catalog", "tag_group") and st == "new" and m <= 0.0:
            continue
        nc = note_counts.get(cid, 1 if c.get("note_path") else 0)
        if _is_code_identifier_noise(c, note_count=nc, in_goal=(cid in goal_ids)):
            continue
        is_engaged = (cid in engaged_ids) or (cid in chat_concept_map) or (nc > 0) or (m > 0.0)
        is_user_active = st in ("learning", "review") and origin not in ("kb_catalog", "tag_group")
        if is_engaged or is_user_active:
            active_cand_ids.add(cid)

    # 2) 仅在完全没有真实在学/聊过概念（冷启动）时，温和回退展示活跃目标的前 2 个起点，避免铺满一排未学规划
    cand_ids: set[str] = set(active_cand_ids)
    if not cand_ids:
        for cid in goal_entry_ids[:2]:
            cand_ids.add(cid)
    if mainline_id and mainline_id in by_id and not cand_ids:
        mc = by_id[mainline_id]
        if mc.get("kind") != "idea" and mc.get("status") != "mastered" and float(mc.get("mastery") or 0.0) < 0.8:
            cand_ids.add(mainline_id)

    # 预先计算每条候选的同科过滤路径，用于「同链上游彻底折叠」：
    # 只要同科节点 A 已经在另一条在学候选 B 的前置路径内（A ∈ path(B)[:-1]），直接并入 B，
    # 且严格过滤掉跨科节点，防止脏跨科边把不同学科折叠进同一条轨道。
    canon_subj_cache: dict[str, str] = {}
    for cid_k, c_obj in by_id.items():
        ch_hint = (chat_concept_map.get(cid_k) or {}).get("title") or ""
        canon_subj_cache[cid_k] = _concept_canon_subject(c_obj, session_hint=str(ch_hint))

    path_cache: dict[str, list[str]] = {}
    for cid in cand_ids:
        raw_pids = _gcall("learning_path", cid, default=[cid]) or [cid]
        c_subj = canon_subj_cache.get(cid, "")
        filtered_pids = [
            uid for uid in raw_pids
            if uid == cid or _node_compatible_with_anchor(c_subj, by_id.get(uid), cid)
        ]
        if cid not in filtered_pids:
            filtered_pids.append(cid)
        path_cache[cid] = filtered_pids

    covered_as_upstream: set[str] = set()
    covered_by: dict[str, set[str]] = {}
    for cid, pids in path_cache.items():
        if len(pids) <= 1:
            continue
        c_end = by_id.get(cid)
        if not c_end:
            continue
        end_nc = note_counts.get(cid, 1 if c_end.get("note_path") else 0)
        end_m = float(c_end.get("mastery") or 0.0)
        end_is_coarse_ph = bool(curator.is_coarse_concept(c_end) and end_nc == 0 and end_m <= 0.15)
        for anc_id in pids[:-1]:
            if anc_id in cand_ids and anc_id != cid:
                anc_c = by_id.get(anc_id)
                if not anc_c:
                    continue
                anc_engaged = (anc_id in engaged_ids) or (anc_id in chat_concept_map) or (note_counts.get(anc_id, 0) > 0) or (float(anc_c.get("mastery") or 0.0) > 0.0)
                # 若终点只是未动过的粗粒度占位，不用它吞掉已学原子节点；其余情况全部折叠
                if end_is_coarse_ph and anc_engaged:
                    continue
                covered_as_upstream.add(anc_id)
                covered_by.setdefault(cid, set()).add(anc_id)

    final_cand_ids = cand_ids - covered_as_upstream
    if not final_cand_ids:
        final_cand_ids = cand_ids

    raw_tracks: list[dict[str, Any]] = []
    for cid in final_cand_ids:
        c = by_id.get(cid)
        if not c:
            continue
        m = round(float(c.get("mastery") or 0.0), 3)
        st = str(c.get("status") or "new")
        nc = note_counts.get(cid, 1 if c.get("note_path") else 0)
        chat_info = chat_concept_map.get(cid)
        # 吸收被折叠上游节点的会话关联与活动时间戳
        collapsed_ancs = covered_by.get(cid, set())
        if not chat_info:
            for anc_id in collapsed_ancs:
                if anc_id in chat_concept_map:
                    chat_info = chat_concept_map[anc_id]
                    break
        is_engaged = (cid in engaged_ids) or bool(chat_info) or (nc > 0) or (m > 0.0) or any(a in engaged_ids for a in collapsed_ancs)
        is_active_study = is_engaged or st in ("learning", "review")
        ts_cands = [
            chat_info["updated"] if chat_info else "",
            last_act.get(cid) or "",
            str(c.get("updated") or c.get("created") or ""),
            *[last_act.get(a) or "" for a in collapsed_ancs],
        ]
        act_ts = max((x for x in ts_cands if x), default="")
        path_ids = path_cache.get(cid) or [cid]
        coarse_flag = curator.is_coarse_concept(c)
        origin = str(c.get("source_origin") or "")
        if chat_info or origin == "chat":
            source_tag = "chat"
        elif nc > 0 or origin == "tag":
            source_tag = "note"
        elif cid in goal_ids or origin in ("goal", "skeleton"):
            source_tag = "goal"
        else:
            source_tag = "study"
        raw_tracks.append({
            "id": cid,
            "name": _concise_concept_label(c.get("name") or ""),
            "full_name": str(c.get("name") or ""),
            "subject": canon_subj_cache.get(cid) or str(c.get("subject") or ""),
            "_canon_subject": canon_subj_cache.get(cid, ""),
            "status": st,
            "mastery": m,
            "updated": act_ts,
            "note_count": nc,
            "path_length": len(path_ids),
            "has_prereqs": len(path_ids) > 1 or prereq_in.get(cid, 0) > 0,
            "is_coarse": coarse_flag,
            "is_mainline": cid == mainline_id or (mainline_id in collapsed_ancs),
            "is_goal": cid in goal_ids or bool(collapsed_ancs & goal_ids),
            "source_tag": source_tag,
            "session_id": chat_info["id"] if chat_info else "",
            "session_title": chat_info["title"] if chat_info else "",
            "_active": is_active_study,
            "_engaged": is_engaged,
            "_coarse_placeholder": bool(coarse_flag and nc == 0 and m <= 0.15),
        })

    # 先按优先级排序（真实聊过/在学优先 + 非粗粒度优先 + 无逻辑关系时收口优先）
    raw_tracks.sort(key=lambda t: t["name"])
    raw_tracks.sort(key=lambda t: t["updated"], reverse=True)
    raw_tracks.sort(key=lambda t: t["mastery"] if t["mastery"] < 0.8 else -1.0, reverse=True)
    raw_tracks.sort(key=lambda t: 0 if t["is_coarse"] else 1, reverse=True)
    raw_tracks.sort(key=lambda t: 0 if t["_coarse_placeholder"] else 1, reverse=True)
    raw_tracks.sort(key=lambda t: 1 if t["_engaged"] else 0, reverse=True)
    raw_tracks.sort(key=lambda t: 1 if t["_active"] else 0, reverse=True)
    raw_tracks.sort(key=lambda t: 1 if (t["is_mainline"] and t["_engaged"] and not t["_coarse_placeholder"]) else 0, reverse=True)

    # 3) 严守单科边界：按归一化标准学科分桶归并（彻底取消跨科 direct_edge 传递合并），
    #    极少数三阶推断仍无法归科的节点统一收拢到排在末位的“其他主题”分组，绝不独占首页顶层 Tab。
    node_sets = [set(path_cache.get(rt["id"]) or [rt["id"]]) for rt in raw_tracks]
    bucket_order: list[str] = []
    buckets: dict[str, list[int]] = {}
    other_idxs: list[int] = []
    for idx, rt in enumerate(raw_tracks):
        c_subj = str(rt.get("_canon_subject") or "").strip()
        if c_subj:
            bkey = c_subj.casefold()
            if bkey not in buckets:
                buckets[bkey] = []
                bucket_order.append(bkey)
            buckets[bkey].append(idx)
        else:
            other_idxs.append(idx)

    ordered_groups: list[tuple[str, list[int]]] = [(bk, buckets[bk]) for bk in bucket_order]
    if other_idxs:
        ordered_groups.append(("__other__", other_idxs))

    tracks: list[dict[str, Any]] = []
    for bkey, idxs in ordered_groups:
        rep = dict(raw_tracks[idxs[0]])
        merged_members = [raw_tracks[k] for k in idxs[1:]]
        merged_ids = [m["id"] for m in merged_members]
        union_nodes: set[str] = set()
        for k in idxs:
            union_nodes.update(node_sets[k])
        if bkey == "__other__":
            rep["label"] = "其他主题"
            rep["subject"] = "其他主题"
        else:
            canon_lbl = str(rep.get("_canon_subject") or rep.get("subject") or rep["name"]).strip()
            rep["subject"] = canon_lbl
            rep["label"] = _concise_concept_label(canon_lbl) if canon_lbl else rep["name"]
        rep["path_length"] = len(union_nodes)
        rep["note_count"] = sum(int(raw_tracks[k].get("note_count") or 0) for k in idxs)
        rep["is_mainline"] = any(bool(raw_tracks[k].get("is_mainline")) for k in idxs)
        rep["is_goal"] = any(bool(raw_tracks[k].get("is_goal")) for k in idxs)
        rep["has_prereqs"] = any(bool(raw_tracks[k].get("has_prereqs")) for k in idxs)
        rep["updated"] = max((str(raw_tracks[k].get("updated") or "") for k in idxs), default=rep["updated"])
        if not rep.get("session_id"):
            chat_m = next((raw_tracks[k] for k in idxs if raw_tracks[k].get("session_id")), None)
            if chat_m:
                rep["session_id"] = chat_m["session_id"]
                rep["session_title"] = chat_m["session_title"]
                rep["source_tag"] = "chat"
        rep["merged_ids"] = merged_ids
        rep["merged_count"] = len(idxs)
        tracks.append(rep)

    total_tracks = len(tracks)
    tracks = tracks[: max(1, min(30, int(limit)))]
    for t in tracks:
        t.pop("_active", None)
        t.pop("_engaged", None)
        t.pop("_coarse_placeholder", None)
        t.pop("_canon_subject", None)

    active_id = tracks[0]["id"] if tracks else ""
    active_extra = tracks[0].get("merged_ids") or None if tracks else None
    active_path = build_learning_path_detail(active_id, include_ids=active_extra) if active_id else None
    return {
        "tracks": tracks,
        "total_tracks": total_tracks,
        "recent_sessions": recent_chats,
        "active_id": active_id,
        "active_path": active_path,
    }


def dismiss_learning_path(concept_id: str, include_ids: list[str] | None = None) -> dict[str, Any]:
    """将指定学习路径及其专属上游链条从今日学习路径入口永久移除（不破坏笔记与知识图谱资产）。"""
    cid = str(concept_id or "").strip()
    if not cid:
        raise DomainValueError("ERR_GRAPH_CONCEPT_NOT_FOUND", status_code=404, params={"id": cid})
    seed_ids: set[str] = {cid}
    for x in (include_ids or []):
        xs = str(x or "").strip()
        if xs:
            seed_ids.add(xs)

    # 收集该路径及其合并分支的所有前置链节点，避免移除下游终点后上游旧节点立刻冒出为新路径
    chain_ids: set[str] = set(seed_ids)
    for sid in list(seed_ids):
        for pid in (_gcall("learning_path", sid, default=[sid]) or [sid]):
            ps = str(pid or "").strip()
            if ps:
                chain_ids.add(ps)

    to_dismiss: set[str] = set(seed_ids)
    for anc in chain_ids - seed_ids:
        # 若该上游节点被其他未移除的下游概念所依赖，则保留它以免误伤其他路径
        has_other_downstream = False
        try:
            rows = db.q(
                "SELECT dst FROM concept_links WHERE src=? AND type IN ('prereq', 'extend') AND valid_to IS NULL",
                (anc,),
            )
            already_dismissed = get_dismissed_learning_paths() | chain_ids
            has_other_downstream = any(str(r.get("dst") or "") not in already_dismissed for r in rows)
        except Exception:  # noqa: BLE001
            has_other_downstream = False
        if not has_other_downstream:
            to_dismiss.add(anc)

    added = _record_dismissed_learning_paths(to_dismiss)
    updated = list_learning_path_tracks()
    return {
        "ok": True,
        "dismissed_ids": sorted(to_dismiss),
        "newly_dismissed": added,
        **updated,
    }


def _recent_memory_bottlenecks_text(limit: int = 5) -> str:
    """零 LLM 成本提取 V6 长期记忆中近期活跃卡点与目标状态，用于滋养 T4 今日补短板与复习制卡。"""
    try:
        rows = db.q(
            "SELECT kind, key, content FROM memory_items "
            "WHERE strategy='v6' AND valid_to IS NULL AND kind IN ('triple', 'episode') "
            "ORDER BY updated DESC, rowid DESC LIMIT 24"
        )
    except Exception:  # noqa: BLE001
        log.debug("Failed loading V6 memory bottlenecks for T4 planner", exc_info=True)
        return ""
    lines: list[str] = []
    seen: set[str] = set()
    # 优先抽取「卡住/薄弱/目标」类有效三元组，再补少量含明确困惑词的近期情节
    for r in rows:
        content = str(r.get("content") or "").strip()
        if not content or len(content) < 4:
            continue
        k = content.casefold()
        if k in seen:
            continue
        if r.get("kind") == "triple" and any(w in content for w in ("卡住", "不会", "薄弱", "目标", "掌握")):
            seen.add(k)
            lines.append(f"- {content[:90]}")
        elif r.get("kind") == "episode" and any(w in content for w in ("卡在", "卡住", "不懂", "混淆", "总是错", "记不住")):
            seen.add(k)
            lines.append(f"- {content[:90]}")
        if len(lines) >= max(1, int(limit or 5)):
            break
    return "\n".join(lines)


async def ai_arrange(kind: str = "plan", focus: str = "") -> dict[str, Any]:
    """今日推荐中一键让 AI 智能生成到期记忆卡、梳理补短板路径、重排多任务计划或生成周度学习建议。"""
    from ..graph import graph as g
    from ..providers.registry import llm_for
    from .analytics import weekly_report
    from .daily_plan import adjust_plan, insert_prereq_block

    prof = learner.get_profile()
    goals = list_goals(active_only=True) or list_goals()
    concepts = g.list_concepts()
    kind = (kind or "plan").strip().lower()

    if kind == "review":
        from ..harness import assembler, expression
        # T4 规划诊断：优先挑薄弱/在学概念，附带概念摘要与高频错因（绝不混入口头讲解习惯）
        weak_concepts = sorted(
            [c for c in concepts if c.get("kind") != "idea" and float(c.get("mastery") or 0) < 0.78],
            key=lambda c: (0 if c.get("status") in ("learning", "review") else 1, float(c.get("mastery") or 0)),
        )[:4]
        seed_names = [c["name"] for c in weak_concepts] or [gl["title"] for gl in goals[:2]] or [prof.get("major") or "核心基础概念"]
        topic_str = "、".join(seed_names[:4])
        concept_briefs = "\n".join(
            f"- {c['name']}（掌握 {int(round(float(c.get('mastery') or 0) * 100))}%）：{(c.get('summary') or '核心概念')[:64]}"
            for c in weak_concepts
        ) or f"- {topic_str}"
        wrong_list = exercises.wrong_book()[:4]
        wrong_brief = "、".join(
            f"{w.get('cause') or '概念不清'}（{str((w.get('question') or {}).get('stem') or '')[:28]}）"
            for w in wrong_list
        ) or "暂无未毕业错题"
        mem_bottlenecks = _recent_memory_bottlenecks_text(limit=4)
        assembled = assembler.build_scenario_prompt(
            "daily_review_cards",
            task_payload=(
                f"请围绕以下薄弱概念、近期记忆卡点与错因生成 3 张简明实用的复习问答记忆卡：\n{concept_briefs}\n"
                f"近期错因参考：{wrong_brief}\n"
                + (f"近期学习记忆反映的具体卡点：\n{mem_bottlenecks}\n" if mem_bottlenecks else "")
                + "要求：每张卡直击成立前提、核心区别或高频易错边界（严禁只问“什么是XX”式的泛泛背诵题）；文字自然平实，不使用彩色 Emoji，公式用 $...$。\n"
                '严格输出 JSON：{"cards": [{"front": "正面核心提问", "back": "背面清晰解答与关键要点", "concept": "所属概念"}]}'
            ),
            include_learner=True,
            subject=prof.get("major") or (weak_concepts[0].get("subject") if weak_concepts else None),
        )
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        parsed = None
        try:
            parsed = await llm_for("quiz").json(assembled.user_prompt, system=sys_full, purpose="extract", default=None)
        except Exception:
            parsed = None
        raw_cards = (parsed or {}).get("cards") if isinstance(parsed, dict) else None
        if not isinstance(raw_cards, list) or not raw_cards:
            raw_cards = [
                {"front": f"如何用一句话说明 {nm} 解决的核心问题与成立前提？", "back": f"先明确 {nm} 的输入输出关系与边界条件，再结合典型场景验证。", "concept": nm}
                for nm in seed_names[:3]
            ]
        staged_drafts = []
        for item in raw_cards[:4]:
            if isinstance(item, dict) and str(item.get("front") or "").strip():
                ref = str(item.get("concept") or seed_names[0])[:64]
                front_clean, _ = expression.sanitize_learner_text(str(item["front"]).strip(), user_text=topic_str)
                raw_back = str(item.get("back") or "").strip()
                back_clean = expression.sanitize_learner_text(raw_back, user_text=topic_str)[0] if raw_back else ""
                staged_drafts.append(
                    draft_store.create_draft(
                        kind="card",
                        title=front_clean[:60],
                        payload={
                            "front": front_clean,
                            "back": back_clean,
                            "kind": "concept",
                            "ref_id": ref,
                            "concept": ref,
                        },
                        source_type="ai_review",
                        source_ref=ref,
                    )
                )
        # 草稿箱暂存未改写正式 review_cards，保留当前计划（不破坏已锁定主线或已打卡状态）
        new_plan = enforce_manual_uncheck_guard(daily_plan())
        return {
            "kind": "review",
            "staged": True,
            "drafts_created": len(staged_drafts),
            "drafts": staged_drafts,
            "created_cards": 0,
            "cards": [],
            "plan": new_plan,
        }

    if kind == "gaps":
        from ..harness import assembler, expression
        # T4 规划诊断：真实传出已有概念掌握度 + 未毕业错题概念与错因（AI 分得清哪些已掌握、哪些是真短板）
        goal_titles = "、".join(gl["title"] for gl in goals[:3]) or focus or prof.get("major") or "跨学科核心基础"
        real_c = [c for c in concepts if c.get("kind") != "idea"]
        mastery_lines = [
            f"- {c['name']}（状态={c.get('status') or 'new'}，掌握度={int(round(float(c.get('mastery') or 0) * 100))}%）"
            for c in sorted(real_c, key=lambda x: (float(x.get("mastery") or 0), x.get("name") or ""))[:14]
        ]
        wrong_list = exercises.wrong_book()[:6]
        wrong_lines = [
            f"- 概念 {','.join((w.get('question') or {}).get('concepts') or ['未标注'])} · 错因={w.get('cause') or '概念不清'} · 错 {w.get('count') or 1} 次"
            for w in wrong_list
        ]
        mem_bottlenecks = _recent_memory_bottlenecks_text(limit=5)
        chat_ctx = _collect_chat_and_study_context(topic=focus, anchor_c=None)
        summary_slot = (
            "已有概念与真实掌握度：\n" + ("\n".join(mastery_lines) if mastery_lines else "暂无")
            + "\n未毕业错题概况：\n" + ("\n".join(wrong_lines) if wrong_lines else "暂无")
            + ("\n近期对话记忆反映的真实卡点与目标：\n" + mem_bottlenecks if mem_bottlenecks else "")
            + ("\n" + chat_ctx["context_text"] if chat_ctx["context_text"] else "")
        )
        assembled = assembler.build_scenario_prompt(
            "daily_gaps",
            task_payload=(
                f"学习者正在推进：{goal_titles}。\n"
                "请严格结合上述近期具体聊天内容、已有概念掌握度与错题情况：\n"
                "1. 严格跳过掌握度 ≥75% 的已稳基础，不重复安排已掌握节点；\n"
                "2. 只围绕此刻聊天与在学焦点，给出最紧扣的 3–5 个具体原子知识点（按前置依赖从前到后排序，绝不铺整本教材大纲）；每个节点必须是 15–25 分钟可讲透、可出题检验的单一概念/定理/机制/边界，严禁使用整章/课程名（如“数字电路基础”“离散数学基础”）或“基础导论/核心机制/典型方法/综合实战”等空泛模板名；\n"
                "3. 文字自然好懂，不用 Emoji，不堆砌标点。\n"
                '严格输出 JSON：{"subject": "方向简称", "steps": [{"name": "具体原子知识点名(2-16字)", "summary": "为何要先学它以及核心直觉(20-50字)"}], "advice": "一句温和清晰的学习顺序建议"}'
            ),
            slots={"summary": summary_slot},
            include_learner=True,
            subject=prof.get("major") or focus or None,
        )
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        parsed = None
        try:
            parsed = await llm_for("tutor").json(assembled.user_prompt, system=sys_full, purpose="extract", default=None)
        except Exception:
            parsed = None
        from ..graph import curator
        raw_steps = (parsed or {}).get("steps") if isinstance(parsed, dict) else None
        steps = [
            st for st in (raw_steps or [])
            if isinstance(st, dict)
            and str(st.get("name") or "").strip()
            and not curator.is_coarse_concept_name(str(st.get("name") or "").strip())
        ]
        if not steps:
            dom_match = curator.atomic_decomposition_for_topic(
                f"{focus} {chat_ctx['inferred_topic']} {chat_ctx['raw_text'][:240]}",
                prof.get("major") or "",
            )
            if dom_match:
                _, dom_steps = dom_match
                steps = _select_focused_atomic_steps(
                    dom_steps,
                    topic=focus or chat_ctx["inferred_topic"],
                    chat_text=chat_ctx["raw_text"],
                    max_steps=4,
                )
            else:
                _, steps = starter_concepts_for_identity(prof.get("stage") or "", prof.get("major") or "", goal_titles)
        subj = str((parsed or {}).get("subject") or "").strip()[:16]
        added_nodes = []
        last_by_bucket: dict[str, dict] = {}
        clean_steps = [st for st in steps[:6] if isinstance(st, dict) and str(st.get("name") or "").strip()]
        for idx, st in enumerate(clean_steps):
            is_tail = idx == len(clean_steps) - 1
            step_name = str(st["name"]).strip()[:32]
            step_subj = _resolve_concept_subject(
                step_name,
                explicit_subject=str(st.get("subject") or ""),
                goal_subject=subj,
                goal_title=focus or goal_titles,
                major=prof.get("major") or "",
            )
            sum_clean, _ = expression.sanitize_learner_text(str(st.get("summary") or "").strip()[:160], user_text=goal_titles)
            c_row = await g.upsert_concept(
                step_name,
                step_subj,
                sum_clean,
                status="learning" if is_tail else "new",
                source_origin="chat" if chat_ctx["grounded_sessions"] else "goal",
            )
            added_nodes.append(c_row)
            bucket = _subject_chain_bucket(c_row.get("subject") or step_subj, step_name)
            prev_c = _find_compatible_prev(last_by_bucket, c_row, added_nodes[-2] if len(added_nodes) >= 2 else None)
            if prev_c and prev_c["id"] != c_row["id"]:
                if (
                    _subjects_compatible_for_prereq(prev_c.get("subject"), c_row.get("subject"), prev_c.get("name", ""), c_row.get("name", ""))
                    and not g.would_create_prereq_cycle(prev_c["id"], c_row["id"])
                ):
                    g.add_link(prev_c["id"], c_row["id"], "prereq", "AI 结合对话更新路径", confirmed=True, origin="ai_gap", confidence=0.9)
            last_by_bucket[bucket] = c_row
        if added_nodes and chat_ctx["grounded_sessions"]:
            try:
                from ..harness import sessions as _sess_mod
                top_sid = chat_ctx["grounded_sessions"][0]["id"]
                s_row = _sess_mod.get_session(top_sid)
                if s_row:
                    _sess_mod.update_session(
                        top_sid,
                        {"meta": {**(s_row.get("meta") or {}), "last_active_concept_id": added_nodes[-1]["id"]}},
                    )
            except Exception:  # noqa: BLE001
                log.debug("Failed binding ai_arrange gaps anchor to chat session", exc_info=True)
        new_plan = daily_plan(regenerate=True)
        advice_clean, _ = expression.sanitize_learner_text(
            str((parsed or {}).get("advice") or "已结合近期聊天内容整理好原子路径，从左到右逐个攻克即可。"),
            user_text=goal_titles,
        )
        return {
            "kind": "gaps",
            "concepts": added_nodes,
            "grounded_sessions": chat_ctx["grounded_sessions"],
            "advice": advice_clean,
            "plan": new_plan,
        }

    if kind == "report":
        from ..harness import assembler, expression
        from ..util import strip_thinking
        rep = weekly_report()
        goal_str = "、".join(gl["title"] for gl in goals) or "多学科自由探索"
        recent_sigs = learner.recent_signals(10)
        sig_adapt = learner.adapt_state(recent_sigs)
        cause_counts: dict[str, int] = {}
        for w in exercises.wrong_book():
            cs = str(w.get("cause") or "概念不清")
            cause_counts[cs] = cause_counts.get(cs, 0) + 1
        top_causes = "、".join(f"{k}({v})" for k, v in sorted(cause_counts.items(), key=lambda kv: -kv[1])[:3]) or "暂无"
        assembled = assembler.build_scenario_prompt(
            "weekly_report",
            task_payload=(
                f"以下是学习者近 7 天的真实记录：累计学习 {rep.get('minutes', 0)} 分钟，做题 {rep.get('attempts', 0)} 道，"
                f"复习记忆卡 {rep.get('reviews', 0)} 次，待攻克错题 {rep.get('wrong', {}).get('active', 0)} 道，已掌握错题 {rep.get('wrong', {}).get('graduated', 0)} 道。\n"
                f"近期学习信号趋势：{recent_sigs or ['暂无']}（节奏评估：{sig_adapt['label']}）；高频错因 Top-3：{top_causes}。\n"
                f"当前学习目标：{goal_str}。\n"
                "请输出结构清晰、温和实用的周度学习点评与下周建议，不要输出任何思考过程，不要使用 Emoji。\n"
                '严格输出 JSON：{"items": [{"title": "本周节奏小结", "content": "一句话客观总结本周情况(30-45字)"}, {"title": "下周每日安排", "content": "具体可执行的每日时长与科目交替建议(30-50字)"}, {"title": "巩固与复盘重点", "content": "针对错题、记忆卡与概念梳理的具体建议(30-45字)"}]}'
            ),
            include_learner=True,
            subject=prof.get("major") or None,
        )
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        parsed = None
        try:
            parsed = await llm_for("summarize").json(assembled.user_prompt, system=sys_full, purpose="report", max_tokens=520, default=None)
        except Exception:
            parsed = None
        raw_items = (parsed or {}).get("items") if isinstance(parsed, dict) else None
        clean_items: list[dict[str, str]] = []
        if isinstance(raw_items, list):
            for it in raw_items[:3]:
                if isinstance(it, dict) and str(it.get("content") or "").strip():
                    t_clean, _ = expression.sanitize_learner_text(strip_thinking(str(it.get("title") or "学习建议"))[:24], user_text=goal_str)
                    c_clean, _ = expression.sanitize_learner_text(strip_thinking(str(it.get("content") or "")), user_text=goal_str)
                    clean_items.append({
                        "title": t_clean,
                        "content": c_clean,
                    })
        if not clean_items:
            target_min = _daily_minutes()
            clean_items = [
                {
                    "title": "本周节奏小结",
                    "content": f"本周累计学习 {rep.get('minutes', 0)} 分钟、完成 {rep.get('attempts', 0)} 道题目、复习记忆卡 {rep.get('reviews', 0)} 次，练习节奏还可以更连续。",
                },
                {
                    "title": "下周每日安排",
                    "content": f"结合你设定的每日 {target_min} 分钟目标，建议围绕 {goal_str} 分段推进，先攻克前置概念，再配合针对性练习巩固。",
                },
                {
                    "title": "巩固与复盘重点",
                    "content": "每次做完题后把易混点收入错题与记忆卡，每天起步先回顾到期卡片，周末做一次简短笔记梳理。",
                },
            ]
        summary_txt = "\n".join(f"{idx + 1}. {it['title']}：{it['content']}" for idx, it in enumerate(clean_items))
        return {"kind": "report", "report": rep, "ai_items": clean_items, "ai_summary": summary_txt}

    # 默认 kind == "plan": 结合多目标与题库重新智能编排今日计划并给出今日导学建议
    if not exercises.list_sets():
        exercises.install_question_bank("all")
    new_plan = daily_plan(regenerate=True)
    return {"kind": "plan", "plan": new_plan}


def _can_replace_coarse_node(concept: dict[str, Any] | None) -> bool:
    """判断一个粗粒度节点是否属于可安全就地替换的骨架占位（无绑定笔记、无高掌握度、无真实学习/测验/手标/闪卡记录；目标引用会自动迁移）。"""
    from ..graph import curator, graph as g

    if not concept or not curator.is_coarse_concept(concept):
        return False
    cid = str(concept.get("id") or "")
    if not cid:
        return False
    if concept.get("note_path") or g.get_concept_notes(cid):
        return False
    if float(concept.get("mastery") or 0.0) >= 0.25:
        return False
    protected_events = ("dialogue_understood", "quiz_passed", "card_recalled", "usable_verified", "user_manual_mastery", "wrong_debt")
    ph = ",".join("?" for _ in protected_events)
    if db.q1(
        f"SELECT 1 AS hit FROM concept_behavior_events WHERE concept_id=? AND event_type IN ({ph}) LIMIT 1",
        (cid, *protected_events),
    ):
        return False
    if db.q1("SELECT 1 AS hit FROM review_cards WHERE kind='concept' AND ref_id=? LIMIT 1", (cid,)):
        return False
    return True


def _migrate_goals_for_decomposed_concept(old_name: str, old_id: str, new_names: list[str]) -> None:
    """把活跃学习目标中对粗粒度占位节点的引用替换为细化后的原子知识点列表。"""
    if not new_names:
        return
    old_name_ci = str(old_name or "").strip().casefold()
    old_id_s = str(old_id or "").strip()
    for gl in list_goals(active_only=False):
        refs = [str(x).strip() for x in (gl.get("concepts") or []) if str(x).strip()]
        if not refs:
            continue
        replaced = False
        next_refs: list[str] = []
        seen_ci: set[str] = set()
        for r in refs:
            if r == old_id_s or r.casefold() == old_name_ci:
                replaced = True
                for nm in new_names:
                    k = nm.casefold()
                    if k not in seen_ci:
                        seen_ci.add(k)
                        next_refs.append(nm)
            else:
                k = r.casefold()
                if k not in seen_ci:
                    seen_ci.add(k)
                    next_refs.append(r)
        if replaced:
            update_goal(gl["id"], {"concepts": next_refs})


def _collect_chat_and_study_context(
    *,
    topic: str,
    anchor_c: dict[str, Any] | None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """零 LLM 收集与当前主题/对话直接相关的真实聊天片段、已绑定笔记摘要与未毕业错题，
    让学习路径严格围绕「此刻具体在聊、在学、卡住的内容」生长，而非搬运整本教材目录。
    """
    from ..graph import graph as g
    from ..vault import store as vstore

    topic_low = str(topic or "").strip().casefold()
    anchor_id = str((anchor_c or {}).get("id") or "")

    # 1) 定位相关对话会话（显式 session_id > 关联概念/主题命中 > 最近 2 场活跃对话）
    picked_sessions: list[dict[str, Any]] = []
    seen_sids: set[str] = set()
    if session_id:
        sr = db.q1("SELECT id, title, topic, meta, updated FROM sessions WHERE id=? AND COALESCE(archived, 0)=0", (session_id,))
        if sr:
            picked_sessions.append(sr)
            seen_sids.add(str(sr["id"]))

    if len(picked_sessions) < 2:
        recent_rows = db.q(
            "SELECT id, title, topic, meta, updated FROM sessions WHERE COALESCE(archived, 0)=0 ORDER BY updated DESC LIMIT 16"
        )
        matched_rows: list[dict[str, Any]] = []
        fallback_rows: list[dict[str, Any]] = []
        for sr in recent_rows:
            sid = str(sr["id"])
            if sid in seen_sids:
                continue
            has_msg = db.q1(
                "SELECT 1 AS hit FROM messages WHERE session_id=? AND role='user' AND COALESCE(hidden, 0)=0 LIMIT 1",
                (sid,),
            )
            if not has_msg:
                continue
            smeta = config.loads(sr.get("meta"), {}) or {}
            t_blob = f"{sr.get('topic') or ''} {sr.get('title') or ''}".casefold()
            is_hit = bool(
                (anchor_id and str(smeta.get("last_active_concept_id") or "") == anchor_id)
                or (topic_low and len(topic_low) >= 2 and topic_low in t_blob)
            )
            if is_hit:
                matched_rows.append(sr)
            else:
                fallback_rows.append(sr)
        for sr in (matched_rows or fallback_rows[:1])[: 2 - len(picked_sessions)]:
            picked_sessions.append(sr)
            seen_sids.add(str(sr["id"]))

    chat_lines: list[str] = []
    grounded_sessions: list[dict[str, str]] = []
    raw_chat_text_parts: list[str] = []
    inferred_topic = ""
    for sr in picked_sessions:
        sid = str(sr["id"])
        msgs = list(
            reversed(
                db.q(
                    "SELECT role, content FROM messages "
                    "WHERE session_id=? AND COALESCE(hidden, 0)=0 AND role IN ('user', 'assistant') "
                    "AND content IS NOT NULL AND length(trim(content)) > 0 "
                    "ORDER BY rowid DESC LIMIT 6",
                    (sid,),
                )
            )
        )
        if not msgs:
            continue
        s_title = _clean_topic_label(sr.get("topic") or sr.get("title") or "") or "近期对话"
        grounded_sessions.append({"id": sid, "title": s_title[:36]})
        if not inferred_topic:
            smeta = config.loads(sr.get("meta"), {}) or {}
            lac = g.get_concept(str(smeta.get("last_active_concept_id") or "")) if smeta.get("last_active_concept_id") else None
            if lac and lac.get("name"):
                inferred_topic = str(lac["name"]).strip()
            elif s_title and not GENERIC_SESSION_RE.match(s_title):
                inferred_topic = s_title
            else:
                first_u = next((str(m.get("content") or "").strip() for m in msgs if m.get("role") == "user"), "")
                inferred_topic = truncate_math_safe(" ".join(first_u.split()), 24)
        chat_lines.append(f"【对话：{s_title}】")
        for m in msgs:
            role_lbl = "我问" if m["role"] == "user" else "导师答"
            lim = 200 if m["role"] == "user" else 140
            snippet = " ".join(str(m.get("content") or "").split())[:lim]
            if snippet:
                chat_lines.append(f"- {role_lbl}：{snippet}")
                raw_chat_text_parts.append(snippet)

    # 2) 当前概念已绑定的非私密笔记摘要
    note_lines: list[str] = []
    if anchor_id:
        for bn in g.get_concept_notes(anchor_id)[:2]:
            p = str(bn.get("path") or "")
            if not p or vstore.is_isolated_path(p):
                continue
            try:
                nt = vstore.read_note(p)
                if nt and not (nt.get("frontmatter") or {}).get("archived"):
                    body_s = " ".join(str(nt.get("body") or "").split())[:220]
                    note_lines.append(f"- 笔记《{nt.get('title') or p}》：{body_s}")
                    raw_chat_text_parts.append(body_s)
            except Exception:  # noqa: BLE001
                log.debug("Skip unreadable bound note %s for path context", p, exc_info=True)

    # 3) 相关未毕业错题
    wrong_lines: list[str] = []
    for w in exercises.wrong_book(include_graduated=False)[:12]:
        q = w.get("question") or {}
        q_concepts = [str(x).casefold() for x in (q.get("concepts") or [])]
        q_stem = " ".join(str(q.get("stem") or "").split())[:100]
        if (not topic_low) or any(topic_low in qc or qc in topic_low for qc in q_concepts if qc) or (topic_low in q_stem.casefold()):
            wrong_lines.append(f"- 错题（错因：{w.get('cause') or '概念不清'}）：{q_stem}")
            raw_chat_text_parts.append(q_stem)
        if len(wrong_lines) >= 3:
            break

    blocks: list[str] = []
    if chat_lines:
        blocks.append("近期具体聊天内容：\n" + "\n".join(chat_lines[:12]))
    if note_lines:
        blocks.append("当前在学笔记片段：\n" + "\n".join(note_lines))
    if wrong_lines:
        blocks.append("相关未过关错题：\n" + "\n".join(wrong_lines))

    return {
        "context_text": "\n\n".join(blocks),
        "raw_text": " ".join(raw_chat_text_parts),
        "grounded_sessions": grounded_sessions,
        "inferred_topic": inferred_topic,
    }


def _select_focused_atomic_steps(
    dom_steps: list[dict[str, str]],
    *,
    topic: str,
    chat_text: str,
    max_steps: int = 5,
) -> list[dict[str, str]]:
    """离线兜底时根据具体聊天关键词与目标主题，从原子链中挑出最紧扣当下学习的 3–5 步（保持原有逻辑顺序），绝不整本教材一股脑全倒出来。"""
    if len(dom_steps) <= max_steps:
        return [dict(s) for s in dom_steps]
    blob = f"{topic} {chat_text}".casefold()
    hit_scores: list[tuple[int, int]] = []
    for idx, st in enumerate(dom_steps):
        nm = str(st.get("name") or "")
        sm = str(st.get("summary") or "")
        tokens = [tok.casefold() for tok in re.split(r"[\s与和及的、·()（）/\-，。；：]+", nm) if len(tok) >= 2]
        score = 0
        for tok in tokens:
            if tok in blob:
                score += 4
            elif len(tok) >= 4:
                grams = {tok[i : i + 3] for i in range(len(tok) - 2)}
                score += sum(2 for gr in grams if gr in blob)
        if score == 0 and sm:
            sm_tokens = [tok.casefold() for tok in re.split(r"[\s与和及的、·()（）/\-，。；：]+", sm) if len(tok) >= 3]
            if any(tok in blob for tok in sm_tokens):
                score += 1
        if score > 0:
            hit_scores.append((idx, score))
    strong_hits = [idx for idx, sc in hit_scores if sc >= 2]
    hit_indices = strong_hits or [idx for idx, _ in hit_scores]
    if hit_indices:
        # 以命中点为中心取前 1 个直接前置 + 命中点 + 最多 1 个紧邻延伸，总数控制在 max_steps 内
        lo = max(0, min(hit_indices) - 1)
        hi = min(len(dom_steps), max(hit_indices) + 2)
        window = dom_steps[lo:hi]
        if len(window) > max_steps:
            # 优先保留命中点及其最近前置
            focus_end = max(hit_indices) + 1
            start_i = max(0, focus_end - max_steps)
            window = dom_steps[start_i:focus_end]
        return [dict(s) for s in window]
    return [dict(s) for s in dom_steps[:max_steps]]


async def customize_learning_path(
    *,
    concept_id: str | None = None,
    session_id: str | None = None,
    topic: str = "",
    goal_note: str = "",
    mode: str = "auto",
    replace_coarse: bool = True,
    preview_only: bool = False,
    approved_steps: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """围绕具体聊天内容与当前在学知识点按需定制克制、精准的原子知识点学习路径：
    - 零 LLM 自动收集具体对话片段、已绑笔记与错题卡点 + 常量窗口召回已有原子 Tag 词表；
    - 严格原子粒度（每个节点 15–25 分钟可讲透、可用 1–3 道具体题检验），聚焦当下真正在学/聊到的 3–5 步（长度不设硬上限，确有需要可自由延展）；
    - 当目标本身是宽泛章节名（如「数字电路基础」「离散数学基础」）或显式 `mode='decompose'` 时，
      自动进入「拆细为小知识点」模式，拆出具体原子知识点链，并在确认保存时按需替换无笔记的粗粒度骨架占位。
    """
    from ..graph import curator, graph as g
    from ..harness import assembler
    from ..providers.registry import llm_for

    anchor_c = g.get_concept(concept_id) if concept_id else None
    raw_topic = str(topic or "").strip()
    # 若用户手动改填了全新主题名，自动解绑残留旧焦点 concept_id，严防跨科错挂（如把虚拟内存挂到英语阅读下）
    if anchor_c is not None and raw_topic:
        a_names = {
            str(anchor_c.get("name") or "").strip().casefold(),
            _concise_concept_label(anchor_c.get("name") or "").strip().casefold(),
            *(str(al or "").strip().casefold() for al in (anchor_c.get("aliases") or []) if str(al or "").strip()),
        }
        rt_low = raw_topic.casefold()
        is_same_anchor = any(
            an and (rt_low == an or (min(len(rt_low), len(an)) >= 2 and (rt_low in an or an in rt_low)))
            for an in a_names
        )
        if not is_same_anchor:
            anchor_c = g.find_concept(raw_topic)
    topic = str(raw_topic or (anchor_c.get("name") if anchor_c else "") or "").strip()
    if anchor_c is None and topic:
        anchor_c = g.find_concept(topic)

    study_ctx = _collect_chat_and_study_context(
        topic=topic,
        anchor_c=anchor_c,
        session_id=session_id,
    )
    if not topic and study_ctx["inferred_topic"]:
        topic = study_ctx["inferred_topic"]
        if anchor_c is None:
            anchor_c = g.find_concept(topic)
    if not topic:
        raise DomainValueError("ERR_LEARN_PATH_TOPIC_EMPTY", status_code=400)

    is_coarse_topic = curator.is_coarse_concept(anchor_c) if anchor_c else curator.is_coarse_concept_name(topic)
    req_mode = str(mode or "auto").strip().lower()
    if req_mode not in ("auto", "prereq", "decompose"):
        req_mode = "auto"
    resolved_mode = "decompose" if (req_mode == "decompose" or (req_mode == "auto" and is_coarse_topic)) else "prereq"
    can_replace = _can_replace_coarse_node(anchor_c) if resolved_mode == "decompose" else False

    prof = learner.get_profile()
    stage = (prof.get("stage") or "").strip()
    major = (prof.get("major") or "").strip()
    subj_hint = _resolve_concept_subject(
        topic,
        explicit_subject=str((anchor_c or {}).get("subject") or ""),
        goal_title=topic,
        major=major,
    )[:24]

    tag_registry = [t for t in g.list_tag_registry() if not curator.is_coarse_concept_name(t["name"])][:20]
    existing_by_norm = {t["name"].strip().casefold(): t for t in tag_registry}
    tag_vocab_txt = "、".join(
        f"#{t['name']}({int(round(t['mastery'] * 100))}%)" for t in tag_registry
    ) or "暂无已有原子标签"

    parsed_steps: list[dict[str, Any]] = []
    resolved_subj = subj_hint
    fallback_used = False
    if isinstance(approved_steps, list) and approved_steps:
        parsed_steps = [s for s in approved_steps if isinstance(s, dict) and str(s.get("name") or "").strip()]
    else:
        if resolved_mode == "decompose":
            mode_instruction = (
                f"当前待拆细主题「{topic}」属于偏宽泛的课程或章节级大类。请结合上面的具体聊天内容、错题卡点与当前在学笔记，只围绕学习者此刻真正在碰的内容，拆出一条精炼、精准的【原子知识点链】。\n"
                "拆细要求：\n"
                "1. 克制聚焦、不贪多铺大纲：紧扣当前聊天与在学焦点，通常给 3 至 5 个最直接前后因果衔接的小知识点即可（确有更深链路依赖再自然延展，绝不要把整本教材目录全搬进来）；\n"
                "2. 每个节点必须是 15–25 分钟能讲透、能用 1–3 道具体题直接检验的最小知识单元（如「格雷码与补码」「德摩根定律」「卡诺图画圈化简」「建立时间与保持时间」「等价关系与等价类」）；\n"
                "3. 严禁保留或输出整章/整门课名（如「数字电路基础」「离散数学基础」「数据结构」），严禁使用「基础导论/核心机制/典型方法/综合实战/前置直觉」等空泛占位词；\n"
                "4. 若某原子知识点在已有标签词表里已存在，直接复用原标签名；缺失处新造精准清晰的短标签名。\n"
            )
        else:
            mode_instruction = (
                f"请严格结合上面的具体聊天内容、错题卡点与在学笔记，围绕目标知识点「{topic}」定制一条从关键前置小知识点到目标本身的学习路径（最后一步为「{topic}」）。\n"
                "粒度与克制要求：\n"
                "1. 只保留学习者此刻真正需要补齐的前置与衔接点（通常 3 至 5 步，不设硬上限，有真实必要再延展，绝不强行凑长或铺整本教材）；\n"
                "2. 每一步必须是具体可验证的原子知识点（单一概念/公式/定律/算法步骤/硬件机制），严禁输出整章名（如「数字电路基础」「微积分基础」）或「基础导论/前置直觉/核心机制/典型方法/综合实战」等空泛模板名；\n"
                "3. 优先复用已有原子知识标签词表里的名称，确实缺失的前置再造新标签名。\n"
            )
        summary_parts = [f"已有原子知识 Tag 词表（O(1) 局部）：{tag_vocab_txt}"]
        if study_ctx["context_text"]:
            summary_parts.append(study_ctx["context_text"])
        assembled = assembler.build_scenario_prompt(
            "goal_plan",
            task_payload=(
                f"目标主题：{topic}（所属方向：{subj_hint}）。\n"
                f"学习者背景：{stage} {major}。补充要求：{goal_note or '严格结合具体聊天内容与在学记录，按原子知识点粒度只拆最必要的前后依赖'}。\n"
                f"{mode_instruction}"
                "文字简洁自然，严禁 Emoji。\n"
                '严格输出 JSON：{"subject": "学科(2-8字)", "steps": [{"name": "具体原子知识点名(2-20字)", "summary": "为何要先学它以及核心检验点(15-50字)"}]}'
            ),
            slots={"summary": "\n\n".join(summary_parts)},
            include_learner=True,
            subject=subj_hint,
        )
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        parsed = None
        try:
            parsed = await llm_for("tutor").json(assembled.user_prompt, system=sys_full, default=None, purpose="extract")
        except Exception as exc:  # noqa: BLE001
            log.debug("customize_learning_path LLM fallback for %s: %s", topic, exc)
            parsed = None
        if isinstance(parsed, dict):
            resolved_subj = str(parsed.get("subject") or subj_hint).strip()[:24] or subj_hint
            raw_steps = parsed.get("steps") or parsed.get("concepts") or []
            if isinstance(raw_steps, list):
                cleaned_llm = [
                    s for s in raw_steps
                    if isinstance(s, dict)
                    and str(s.get("name") or "").strip()
                    and not (resolved_mode == "decompose" and str(s.get("name") or "").strip().casefold() == topic.casefold())
                ]
                non_template = [
                    s for s in cleaned_llm
                    if not curator.COARSE_TEMPLATE_SUFFIX_RE.search(str(s.get("name") or "").strip())
                ]
                if len(non_template) >= 2:
                    parsed_steps = non_template
                elif cleaned_llm:
                    parsed_steps = cleaned_llm

    if not parsed_steps:
        fallback_used = True
        domain_match = curator.atomic_decomposition_for_topic(f"{topic} {study_ctx['raw_text'][:240]}", resolved_subj)
        if domain_match:
            dom_subj, dom_steps = domain_match
            if not subj_hint or curator.is_coarse_concept_name(subj_hint):
                resolved_subj = dom_subj
            parsed_steps = _select_focused_atomic_steps(
                dom_steps,
                topic=topic,
                chat_text=study_ctx["raw_text"],
                max_steps=4,
            )
        else:
            related_existing = [
                {"name": t["name"], "summary": f"复用已有概念「{t['name']}」作为前置衔接（可自由增删改名）"}
                for t in tag_registry
                if t["name"].casefold() != topic.casefold()
                and (not resolved_subj or str(t.get("subject") or "").casefold() == resolved_subj.casefold())
            ][:2]
            if related_existing:
                parsed_steps = [*related_existing, {"name": topic, "summary": str((anchor_c or {}).get("summary") or f"目标知识点：{topic}")}]
            else:
                base = topic[:18]
                parsed_steps = [
                    {"name": f"{base}·前置定义", "summary": f"离线草案：建议改为当前聊天涉及的 1 个具体前置定义或定理（可编辑）。"},
                    {"name": topic, "summary": str((anchor_c or {}).get("summary") or f"目标知识点：{topic}")},
                ]

    # 整理步骤：长度不设短截断（允许最多 30 步原子链），去重并附已有标签复用/粗粒度检查标识
    norm_steps: list[dict[str, Any]] = []
    seen_s: set[str] = set()
    for st_item in parsed_steps[:30]:
        nm = str(st_item.get("name") or "").strip()[:48]
        if not nm:
            continue
        k = nm.casefold()
        if k in seen_s:
            continue
        seen_s.add(k)
        ex = existing_by_norm.get(k) or g.find_concept(nm)
        norm_steps.append({
            "name": nm,
            "summary": str(st_item.get("summary") or (ex.get("summary") if ex else "") or "").strip()[:160],
            "subject": _resolve_concept_subject(
                nm,
                explicit_subject=str(st_item.get("subject") or (ex.get("subject") if ex else "") or ""),
                goal_subject=resolved_subj,
                goal_title=topic,
                major=major,
            )[:24],
            "is_new_tag": ex is None,
            "is_coarse": curator.is_coarse_concept_name(nm),
            "existing_id": ex["id"] if ex else None,
            "mastery": round(float(ex.get("mastery") or 0.0), 3) if ex else 0.0,
        })

    # 仅在 prereq 模式保证目标知识点位于末尾；decompose 模式下不再把宽泛章节名重新塞回链尾
    if resolved_mode == "prereq" and topic.casefold() not in seen_s:
        norm_steps.append({
            "name": topic,
            "summary": str((anchor_c or {}).get("summary") or f"目标知识点：{topic}"),
            "subject": str((anchor_c or {}).get("subject") or resolved_subj),
            "is_new_tag": anchor_c is None,
            "is_coarse": curator.is_coarse_concept_name(topic),
            "existing_id": anchor_c["id"] if anchor_c else None,
            "mastery": round(float(anchor_c.get("mastery") or 0.0), 3) if anchor_c else 0.0,
        })

    if preview_only:
        return {
            "preview": True,
            "mode": resolved_mode,
            "is_coarse_topic": is_coarse_topic,
            "can_replace_coarse": can_replace,
            "fallback_used": fallback_used,
            "grounded_sessions": study_ctx["grounded_sessions"],
            "topic": topic,
            "subject": resolved_subj,
            "steps": norm_steps,
        }

    # 确认落库：经 DAG 无环 + 同学科护栏写入原子节点与 prereq 有向边，并准确统计本次真实保存步数
    saved_nodes: list[dict[str, Any]] = []
    created_count = 0
    reused_count = 0
    links_added = 0
    cycles_blocked = 0
    cross_subject_blocked = 0
    last_by_bucket: dict[str, dict[str, Any]] = {}
    for idx, st_item in enumerate(norm_steps):
        is_target = idx == len(norm_steps) - 1
        step_subj = _resolve_concept_subject(
            st_item["name"],
            explicit_subject=str(st_item.get("subject") or ""),
            goal_subject=resolved_subj,
            goal_title=topic,
            major=major,
        )
        ex = g.get_concept(st_item["existing_id"]) if st_item.get("existing_id") else g.find_concept(st_item["name"], step_subj)
        if ex:
            c_row = ex
            reused_count += 1
            # 复用已有未开始节点作为本次目标终点时，同步提升为 learning 态使其立即可见于首页学习路径栏
            if is_target and str(c_row.get("status") or "new") == "new":
                try:
                    c_row = g.update_concept(c_row["id"], {"status": "learning"})
                except Exception:  # noqa: BLE001
                    log.debug("Failed promoting reused target concept %s to learning", c_row.get("id"), exc_info=True)
        else:
            c_row = await g.upsert_concept(
                st_item["name"],
                step_subj,
                st_item["summary"],
                status="learning" if is_target else "new",
                source_origin="chat" if session_id else "goal",
            )
            created_count += 1
        saved_nodes.append(c_row)
        bucket = _subject_chain_bucket(c_row.get("subject") or step_subj, c_row.get("name") or st_item["name"])
        adj_prev = saved_nodes[idx - 1] if idx > 0 else None
        prev_c = _find_compatible_prev(last_by_bucket, c_row, adj_prev)
        if prev_c is None and adj_prev is not None and adj_prev["id"] != c_row["id"]:
            cross_subject_blocked += 1
        if prev_c and prev_c["id"] != c_row["id"]:
            if not _subjects_compatible_for_prereq(prev_c.get("subject"), c_row.get("subject"), prev_c.get("name", ""), c_row.get("name", "")):
                cross_subject_blocked += 1
            elif g.would_create_prereq_cycle(prev_c["id"], c_row["id"]):
                cycles_blocked += 1
            else:
                g.add_link(
                    prev_c["id"],
                    c_row["id"],
                    "prereq",
                    f"原子学习路径：{prev_c['name']} → {c_row['name']}",
                    confirmed=True,
                    origin="custom_path",
                    confidence=0.92,
                )
                links_added += 1
        last_by_bucket[bucket] = c_row

    # 若是对已有粗粒度章节节点拆细：无笔记骨架占位直接迁移关系与目标后就地替换；有笔记/掌握资产则以 part 归组保留（同科校验防错挂）
    replaced_coarse_id: str | None = None
    if resolved_mode == "decompose" and anchor_c and saved_nodes:
        saved_id_set = {n["id"] for n in saved_nodes}
        if anchor_c["id"] not in saved_id_set:
            if replace_coarse and can_replace:
                head_id = saved_nodes[0]["id"]
                tail_id = saved_nodes[-1]["id"]
                old_links = g.list_links(concept_id=anchor_c["id"])
                for lk in old_links:
                    ltype = lk.get("type") or "prereq"
                    if lk["src"] == anchor_c["id"] and lk["dst"] not in saved_id_set:
                        if ltype != "prereq" or not g.would_create_prereq_cycle(tail_id, lk["dst"]):
                            g.add_link(tail_id, lk["dst"], ltype, lk.get("reason") or "", confirmed=lk.get("confirmed", True), origin=lk.get("origin") or "custom_path", confidence=float(lk.get("confidence") or 0.85))
                    elif lk["dst"] == anchor_c["id"] and lk["src"] not in saved_id_set:
                        if ltype != "prereq" or not g.would_create_prereq_cycle(lk["src"], head_id):
                            g.add_link(lk["src"], head_id, ltype, lk.get("reason") or "", confirmed=lk.get("confirmed", True), origin=lk.get("origin") or "custom_path", confidence=float(lk.get("confidence") or 0.85))
                _migrate_goals_for_decomposed_concept(anchor_c["name"], anchor_c["id"], [n["name"] for n in saved_nodes])
                g.delete_concept(anchor_c["id"])
                replaced_coarse_id = anchor_c["id"]
            else:
                for sn in saved_nodes:
                    if sn["id"] != anchor_c["id"] and _subjects_compatible_for_prereq(
                        sn.get("subject"), anchor_c.get("subject"), sn.get("name", ""), anchor_c.get("name", "")
                    ):
                        g.add_link(sn["id"], anchor_c["id"], "part", f"拆细自「{anchor_c['name']}」", confirmed=True, origin="decompose", confidence=0.9)

    final_anchor_id = saved_nodes[-1]["id"] if saved_nodes else (anchor_c["id"] if anchor_c else "")
    if saved_nodes:
        undismiss_learning_path([str(n["id"]) for n in saved_nodes if n.get("id")])
    # 若从具体会话定制，同步把最终原子焦点回写到 session.meta，让首页与该对话即时联动
    if session_id and final_anchor_id:
        try:
            from ..harness import sessions as _sess_mod
            s_row = _sess_mod.get_session(session_id)
            if s_row:
                _sess_mod.update_session(
                    session_id,
                    {"meta": {**(s_row.get("meta") or {}), "last_active_concept_id": final_anchor_id}},
                )
        except Exception:  # noqa: BLE001
            log.debug("Failed binding customized path anchor to session %s", session_id, exc_info=True)
    invalidate_today_plan()
    path_detail = build_learning_path_detail(final_anchor_id) if final_anchor_id else None
    if isinstance(path_detail, dict):
        path_detail["saved_steps_count"] = len(saved_nodes)
    return {
        "ok": True,
        "mode": resolved_mode,
        "anchor_id": final_anchor_id,
        "replaced_coarse_id": replaced_coarse_id,
        "grounded_sessions": study_ctx["grounded_sessions"],
        "saved_steps_count": len(saved_nodes),
        "steps_saved": len(saved_nodes),
        "created_count": created_count,
        "reused_count": reused_count,
        "saved_steps": [
            {"id": n["id"], "name": n["name"], "subject": n.get("subject") or ""}
            for n in saved_nodes
        ],
        "links_added": links_added,
        "cycles_blocked": cycles_blocked,
        "cross_subject_blocked": cross_subject_blocked,
        "path": path_detail,
        "tracks": list_learning_path_tracks()["tracks"],
    }


async def goals_preview_plan(
    *,
    title: str,
    target_date: str | None = None,
    daily_minutes: int | None = None,
    background: str = "",
    stage: str = "",
    grade: str = "",
    major: str = "",
    auto_create_cards: bool = True,
    approved_concepts: list[dict[str, Any]] | None = None,
    draft_cards: bool = True,
) -> dict[str, Any]:
    """生成前可编辑学习计划预览（T4 模板，传入已有概念掌握度避免重复拆解已稳基础）。"""
    from ..graph import graph as g
    from ..harness import assembler
    from ..providers.registry import llm_for

    title = (title or "").strip()
    if not title:
        raise DomainValueError("ERR_LEARN_GOAL_TITLE_EMPTY", status_code=400)
    prof = learner.get_profile()
    stage = (stage or prof.get("stage") or "").strip()
    grade = (grade or prof.get("grade") or "").strip()
    major = (major or prof.get("major") or "").strip()
    student_desc = " ".join(x for x in (stage, grade, major) if x).strip() or "普通学习者"
    existing_c = [
        f"{c['name']}({int(round(float(c.get('mastery') or 0) * 100))}%)"
        for c in g.list_concepts()
        if c.get("kind") != "idea"
    ][:12]
    summary_slot = f"已有概念与掌握度：{'、'.join(existing_c)}" if existing_c else "暂无已有概念"

    preview_scope_subj = _resolve_concept_subject(title, goal_title=title, major=major)
    assembled = assembler.build_scenario_prompt(
        "goal_plan",
        task_payload=(
            f"学生身份：{student_desc}。\n学习目标：{title}。\n补充：{background or '贴合该学段与专业'}。\n"
            "请将该目标拆解为按前置依赖串联的【具体原子知识点链】（长度按真实逻辑深度灵活决定，通常 5–10 个，跳过已高掌握的基础），以及 2 张首轮复习卡草稿。\n"
            "多学科复合目标硬要求：若目标包含多个科目（如“英语二阅读与政治选择题”），必须逐个子科目覆盖不得遗漏，且在每个概念上单独写明其所属独立学科 `subject`（如 英语 / 政治 / 操作系统 / 高等数学），严禁把所有科目糊成一个学科名。\n"
            "严格粒度要求：每个节点必须是 15–25 分钟可讲透、可用 1–3 道具体题直接检验的小知识点（如「卡诺图画圈化简」「建立时间与保持时间」「等价关系与等价类」），"
            "严禁输出整门课/整章标题（如「数字电路基础」「离散数学基础」）或「基础导论/核心机制/典型方法/综合实战」等空泛模板词，不要使用 Emoji。\n"
            '严格输出 JSON：{"subject": "主学科(2-8字)", "concepts": [{"name": "原子知识点名(2-20字)", "subject": "该知识点所属具体学科", "summary": "一句话核心检验点"}], "cards": [{"front": "问题", "back": "答案", "concept": "对应概念名"}]}'
        ),
        slots={"summary": summary_slot},
        include_learner=True,
        subject=preview_scope_subj,
    )
    sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
    parsed = None
    try:
        parsed = await llm_for("tutor").json(assembled.user_prompt, system=sys_full, default=None, purpose="extract")
    except Exception:
        parsed = None

    if not isinstance(parsed, dict) or not isinstance(parsed.get("concepts"), list) or not parsed.get("concepts"):
        from ..graph import curator
        dom_match = curator.atomic_decomposition_for_topic(title, stage) or curator.atomic_decomposition_for_topic(f"{title} {major}", stage)
        if dom_match:
            dom_subj, dom_steps = dom_match
            picked_dom = _select_focused_atomic_steps(dom_steps, topic=title, chat_text=background or "", max_steps=4)
            fb_subj = _resolve_concept_subject(title, explicit_subject=dom_subj, goal_title=title, major=major)
            parsed = {
                "subject": fb_subj,
                "concepts": picked_dom,
                "cards": [{"front": f"请用一句话说出「{picked_dom[0]['name']}」的核心判定边界是什么？", "back": picked_dom[0]["summary"], "concept": picked_dom[0]["name"]}],
            }
        else:
            short_base = _resolve_concept_subject(title, goal_title=title, major=major)
            parsed = {
                "subject": short_base,
                "concepts": [
                    {"name": title[:24], "subject": short_base, "summary": f"围绕「{title}」的起步入口（连接 AI 模型或手动增补前置原子知识点即可细化路径）。"},
                ],
                "cards": [{"front": f"学习「{title}」前最关键的定义与前提条件是什么？", "back": "", "concept": title[:24]}],
            }
    parsed_goal_subj = _resolve_concept_subject(
        title,
        explicit_subject=str(parsed.get("subject") or ""),
        goal_title=title,
        major=major,
    )
    return {
        "title": title,
        "subject": parsed_goal_subj,
        "concepts": [
            {
                "name": str(c.get("name") or "").strip()[:48],
                "subject": _resolve_concept_subject(
                    str(c.get("name") or "").strip(),
                    explicit_subject=str(c.get("subject") or ""),
                    goal_subject=parsed_goal_subj,
                    goal_title=title,
                    major=major,
                ),
                "summary": str(c.get("summary") or "").strip()[:160],
            }
            for c in (parsed.get("concepts") or [])
            if isinstance(c, dict) and str(c.get("name") or "").strip()
        ][:16],
        "cards": [
            {
                "front": str(cd.get("front") or "").strip(),
                "back": str(cd.get("back") or "").strip(),
                "concept": str(cd.get("concept") or "").strip(),
            }
            for cd in (parsed.get("cards") or [])
            if isinstance(cd, dict) and str(cd.get("front") or "").strip()
        ][:4],
    }


async def goals_ai_plan(
    *,
    title: str,
    target_date: str | None = None,
    daily_minutes: int | None = None,
    background: str = "",
    stage: str = "",
    grade: str = "",
    major: str = "",
    auto_create_cards: bool = True,
    approved_concepts: list[dict[str, Any]] | None = None,
    draft_cards: bool = True,
) -> dict[str, Any]:
    """利用当前接入的 AI 模型或用户已确认的预览计划，将学习目标拆解为概念节点、前置路径、复习卡草稿与今日计划。"""
    from ..graph import graph as g
    from ..providers.registry import llm_for

    title = (title or "").strip()
    if not title:
        raise DomainValueError("ERR_LEARN_GOAL_TITLE_EMPTY", status_code=400)
    daily_min = max(1, min(1440, int(daily_minutes or 60)))

    prof = learner.get_profile()
    stage = (stage or prof.get("stage") or "").strip()
    grade = (grade or prof.get("grade") or "").strip()
    major = (major or prof.get("major") or "").strip()
    student_desc = " ".join(x for x in (stage, grade, major) if x).strip() or "普通学习者"

    # 单目标备注提取的偏好按目标自身独立学科隔离写入习惯清单，绝不用 major 覆盖独立科目，也不覆写全局 prefs
    goal_scope_subj = _resolve_concept_subject(title, goal_title=title, major=major)[:24]
    applied_labels, _ = learner.apply_goal_note_habits(background, goal_scope_subj)

    parsed = None
    if approved_concepts and isinstance(approved_concepts, list):
        parsed = {
            "subject": goal_scope_subj[:16],
            "concepts": approved_concepts,
            "cards": [
                {
                    "front": f"请用自己的话解释「{str(c.get('name') or '').strip()}」的核心要点",
                    "back": str(c.get("summary") or "").strip(),
                    "concept": str(c.get("name") or "").strip(),
                }
                for c in approved_concepts[:3]
                if isinstance(c, dict) and str(c.get("name") or "").strip()
            ],
        }
    else:
        from ..harness import assembler
        existing_c = [
            f"{c['name']}({int(round(float(c.get('mastery') or 0) * 100))}%)"
            for c in g.list_concepts()
            if c.get("kind") != "idea"
        ][:12]
        summary_slot = f"已有概念与掌握度：{'、'.join(existing_c)}" if existing_c else "暂无已有概念"
        assembled = assembler.build_scenario_prompt(
            "goal_plan",
            task_payload=(
                f"学生身份：{student_desc}。\n"
                f"学习目标：{title}。\n"
                f"补充信息：{background or '请严格贴合该学段、年级与专业的课程标准和认知深度'}。\n"
                f"每日学习时长：{daily_min} 分钟；目标日期：{target_date or '持续学习'}。\n\n"
                "请严格匹配该学生的学段、年级与专业水平（跳过已高掌握的基础），将该目标拆解为按前置依赖衔接的【具体原子知识点链】（长度按真实逻辑深度灵活决定，一般 5–10 个），并附上 3 张适合首轮复习的记忆卡。\n"
                "多学科复合目标硬要求：若目标包含多个独立学科（如“英语二阅读与政治选择题”），必须逐个子学科覆盖不得遗漏，并在每个知识点上单独标明 `subject`（如 英语 / 政治 / 操作系统 / 高等数学），绝不跨科混编。\n"
                "严格粒度要求：每个知识点必须可在 15–25 分钟内讲透并出题检验（如「卡诺图画圈化简」「建立时间与保持时间」「等价关系与等价类」），严禁使用整章/课程大类名（如「数字电路基础」「离散数学基础」）或「基础导论/核心原理/典型方法/综合实战」等空泛模板词。\n"
                "文字要求：表述简洁自然，严禁使用任何 Emoji 表情符号，不要使用方头括号、直角引号或弯引号等特殊标点。\n"
                "严格输出 JSON 对象，格式如下：\n"
                '{"subject": "主学科简称(2-8字)", '
                '"concepts": [{"name": "原子知识点名称(2-20字)", "subject": "该知识点所属具体学科", "summary": "一句话核心直觉与检验点(20-55字)"}], '
                '"cards": [{"front": "正面提问", "back": "背面简明答案", "concept": "对应概念名"}]}'
            ),
            slots={"summary": summary_slot},
            include_learner=True,
            subject=goal_scope_subj,
        )
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        try:
            parsed = await llm_for("tutor").json(assembled.user_prompt, system=sys_full, default=None, purpose="extract")
        except Exception:
            parsed = None

    if not isinstance(parsed, dict) or not isinstance(parsed.get("concepts"), list) or not parsed.get("concepts"):
        from ..graph import curator
        dom_match = curator.atomic_decomposition_for_topic(title, stage) or curator.atomic_decomposition_for_topic(f"{title} {major}", stage)
        if dom_match:
            dom_subj, dom_steps = dom_match
            picked_dom = _select_focused_atomic_steps(dom_steps, topic=title, chat_text=background or "", max_steps=4)
            fb_subj = _resolve_concept_subject(title, explicit_subject=dom_subj, goal_title=title, major=major)
            parsed = {
                "subject": fb_subj,
                "concepts": picked_dom,
                "cards": [
                    {"front": f"请说明「{picked_dom[0]['name']}」最核心的判定条件或边界是什么？", "back": picked_dom[0]["summary"], "concept": picked_dom[0]["name"]},
                ],
            }
        else:
            short_base = _resolve_concept_subject(title, goal_title=title, major=major)
            parsed = {
                "subject": short_base,
                "concepts": [
                    {"name": title[:24], "subject": short_base, "summary": f"围绕「{title}」的起步入口（可在学习路径点「拆细/定制」继续展开原子前置链）。"},
                ],
                "cards": [
                    {"front": f"学习「{title}」最先需要厘清的核心定义与前提是什么？", "back": "明确定义边界、适用条件以及与已有知识的连接点。", "concept": title[:24]},
                ],
            }

    subj = str(parsed.get("subject") or "").strip()[:16]
    raw_concepts = [c for c in (parsed.get("concepts") or []) if isinstance(c, dict) and str(c.get("name") or "").strip()][:16]
    created_concepts: list[dict] = []
    # 按学科分桶各自连前置边，严禁跨学科自动连 prereq 边（如 英语->政治、高数->操作系统）
    last_by_bucket: dict[str, dict] = {}
    for idx, item in enumerate(raw_concepts):
        cname = str(item["name"]).strip()[:32]
        csum = str(item.get("summary") or "").strip()[:160]
        c_subj = _resolve_concept_subject(
            cname,
            explicit_subject=str(item.get("subject") or ""),
            goal_subject=subj,
            goal_title=title,
            major=major,
        )
        bucket = _subject_chain_bucket(c_subj, cname)
        st = "learning" if (idx == 0 or bucket not in last_by_bucket) else "new"
        c_row = await g.upsert_concept(cname, c_subj, csum, status=st, source_origin="goal")
        if idx == 0:
            g.record_concept_event(c_row["id"], "dialogue_learning", {"source": "ai_goal_seed"})
        created_concepts.append(c_row)
        prev_c = _find_compatible_prev(last_by_bucket, c_row, created_concepts[-2] if len(created_concepts) >= 2 else None)
        if prev_c and prev_c["id"] != c_row["id"]:
            if (
                _subjects_compatible_for_prereq(prev_c.get("subject"), c_row.get("subject"), prev_c.get("name", ""), c_row.get("name", ""))
                and not g.would_create_prereq_cycle(prev_c["id"], c_row["id"])
            ):
                g.add_link(prev_c["id"], c_row["id"], "prereq", f"先掌握 {prev_c['name']} 再推进 {cname}", confirmed=True, origin="ai_goal", confidence=0.92)
        last_by_bucket[bucket] = c_row

    cards_created = 0
    drafts_created = 0
    for c_idx, cd in enumerate((parsed.get("cards") or [])[:4]):
        if isinstance(cd, dict) and str(cd.get("front") or "").strip():
            front_txt = str(cd["front"]).strip()
            back_txt = str(cd.get("back") or "").strip()
            hint_c = str(cd.get("concept") or "").strip().casefold()
            matched_c = None
            if created_concepts:
                if hint_c:
                    matched_c = next(
                        (cc for cc in created_concepts if str(cc.get("name") or "").strip().casefold() == hint_c),
                        None,
                    )
                if matched_c is None:
                    fb_blob = f"{front_txt} {back_txt}".casefold()
                    matched_c = next(
                        (cc for cc in created_concepts if str(cc.get("name") or "").strip().casefold() in fb_blob),
                        None,
                    )
                if matched_c is None:
                    matched_c = created_concepts[c_idx % len(created_concepts)]
            ref = matched_c["id"] if matched_c else "goal"
            draft_store.create_draft(
                kind="card",
                title=front_txt[:60],
                payload={
                    "front": front_txt,
                    "back": back_txt,
                    "kind": "concept",
                    "ref_id": ref,
                    "concept": matched_c["name"] if matched_c else title,
                },
                source_type="goal",
                source_ref=title,
            )
            drafts_created += 1

    # 将旧目标设为非主活跃或共存，创建新目标并重排今日计划
    concept_names = [c["name"] for c in created_concepts]
    goal = create_goal(title, target_date or None, daily_min, concept_names)
    try:
        if not exercises.list_sets():
            exercises.ensure_starter_set(stage, major)
    except Exception:  # noqa: BLE001
        log.warning("Failed to ensure starter question set after smart goal create", exc_info=True)
    new_plan = daily_plan(regenerate=True)
    return {
        "goal": goal,
        "concepts": created_concepts,
        "cards_created": cards_created,
        "drafts_created": drafts_created,
        "plan": new_plan,
        "applied_prefs": applied_labels,
    }


async def create_goal_with_starter(
    *,
    title: str,
    target_date: str | None = None,
    daily_minutes: int | None = None,
    concepts: list[str] | str | None = None,
    background: str = "",
) -> dict[str, Any]:
    from ..graph import graph as g

    prof = learner.get_profile()
    stage = prof.get("stage") or ""
    major = prof.get("major") or ""

    subj, skel_items = starter_concepts_for_identity(stage, major, title)
    raw_note = background or concepts or ""
    applied_labels, cleaned_concepts = learner.apply_goal_note_habits(raw_note, subj)
    if concepts and background:
        # 两者都传时合并非偏好概念
        _, _, extra_c = learner.extract_teaching_prefs_from_note(concepts)
        cleaned_concepts = list(dict.fromkeys([*extra_c, *cleaned_concepts]))
    if cleaned_concepts:
        node_specs = [{"name": nm[:32], "summary": f"围绕「{title}」的骨架节点：{nm}"} for nm in cleaned_concepts[:6]]
    else:
        node_specs = skel_items

    skeleton_concepts: list[dict] = []
    last_by_bucket: dict[str, dict] = {}
    for idx, spec in enumerate(node_specs):
        try:
            spec_name = str(spec["name"]).strip()[:32]
            spec_subj = _resolve_concept_subject(
                spec_name,
                explicit_subject=str(spec.get("subject") or ""),
                goal_subject=subj,
                goal_title=title,
                major=major,
            )
            bucket = _subject_chain_bucket(spec_subj, spec_name)
            c_row = await g.upsert_concept(
                spec_name,
                spec_subj,
                spec.get("summary") or "",
                status="learning" if (idx == 0 or bucket not in last_by_bucket) else "new",
                source_origin="goal",
            )
            skeleton_concepts.append(c_row)
            prev_c = _find_compatible_prev(last_by_bucket, c_row, skeleton_concepts[-2] if len(skeleton_concepts) >= 2 else None)
            if (
                prev_c
                and prev_c["id"] != c_row["id"]
                and _subjects_compatible_for_prereq(prev_c.get("subject"), c_row.get("subject"), prev_c.get("name", ""), c_row.get("name", ""))
                and not g.would_create_prereq_cycle(prev_c["id"], c_row["id"])
            ):
                g.add_link(
                    prev_c["id"],
                    c_row["id"],
                    "prereq",
                    f"「{title}」骨架路径：{prev_c['name']} → {c_row['name']}",
                    confirmed=True,
                    origin="goal_skeleton",
                    confidence=0.88,
                )
            last_by_bucket[bucket] = c_row
        except Exception:  # noqa: BLE001
            log.warning("Failed to seed goal skeleton concept %s", spec.get("name"), exc_info=True)

    final_concepts = cleaned_concepts or [c["name"] for c in skeleton_concepts]
    goal = create_goal(title, target_date, daily_minutes, final_concepts)
    try:
        if not exercises.list_sets():
            exercises.ensure_starter_set(stage, major)
    except Exception:  # noqa: BLE001
        log.warning("Failed to ensure starter question set after goal create", exc_info=True)
    new_plan = daily_plan(regenerate=True)
    return {
        **goal,
        "goal": goal,
        "skeleton_concepts": skeleton_concepts,
        "applied_prefs": applied_labels,
        "plan": new_plan,
    }
