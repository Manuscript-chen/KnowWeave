"""笔记库（Vault）Tag 驱动多对多构图、删改双向回收与知识脉络溯源引擎。

职责：
1. 以笔记的 `#Tag`（frontmatter `tags:` 与正文内联 `#标签`，兼容扁平与 `#学科/知识点` 层级标签）驱动知识网：
   - 一篇笔记可挂载多个知识 Tag，一个知识 Tag 可聚合多篇笔记（写入 `concept_notes` 多对多映射表）；
   - 不含有效知识 Tag 的随手测试笔记/杂记默认不入知识网，避免噪音污染；
   - 不再盲目把任意 H2/H3 小标题抽成伪概念。
2. 笔记删除、归档、重命名或移除 Tag 时自动执行反向清理（`reconcile_note_removal` / `reconcile_note_rename`）：
   - 解绑 `concept_notes`；若概念已无剩余绑定笔记且无独立学习资产（对话/做题/手动标定/活跃目标），连同连边与事件一起彻底回收，杜绝幽灵节点。
3. `sync_kb_to_graph(kb_id)` 仅供显式按需同步调用，所有生成节点标记 `source_origin='kb_catalog'`，与个人学习知识网解耦。
4. 为「笔记库 ⇄ 知识脉络」双向叠览提供多笔记溯源（`resolve_concept_source`）与局部邻域提取（`subgraph_for_note`）。
"""
from __future__ import annotations

import logging
import re
from typing import Any

from .. import db
from ..rag import kb as kb_mod
from ..vault import store
from . import graph as g

log = logging.getLogger("kw.graph.auto_link")

_GENERIC_HEADINGS = {
    "总结", "小结", "概述", "简介", "引言", "目录", "参考", "参考资料", "参考文献",
    "核心要点", "一句话总结", "易错点", "常见误区", "关联知识", "本次疑问",
    "例题", "典型例题", "习题", "练习", "思考题", "附录", "代码示例", "实例",
    "线索栏（问题）", "笔记栏", "理解与修正记录",
}

#: 纯属性/流程状态与 Obsidian 结构角色标签：仅用于笔记筛选，不作为知识点概念入图
_META_TAGS: set[str] = {
    "待复习", "复习", "重要", "重点", "草稿", "测试", "待办", "笔记", "学习笔记",
    "日常", "杂记", "归档", "置顶", "灵感", "摘录", "临时", "错题", "闪卡",
    "标签", "知识点", "关键词", "示例", "待补充", "分类",
    "入口页", "引导层", "枢纽页", "具体图表", "横切资源", "导航", "索引", "主页",
    "工具", "dataview", "参考资料", "赛题", "赛题副本", "论文剖析", "论文剖析索引",
    "图表大类", "可视化场景", "视觉风格", "图表注解", "优秀论文",
    "数学结构", "概念页", "元原理", "问题性质", "逻辑卡片", "基础模型", "扩展模型",
    "美赛", "国赛", "mcm", "icm", "mathorcup",
    "a题", "b题", "c题", "d题", "e题", "f题",
    "tag", "tags",
    "todo", "draft", "inbox", "pinned", "wip", "test", "testing", "review",
    "note", "notes", "temp", "tmp", "archive", "archived", "daily", "journal",
}

_NON_SUBJECT_FOLDERS: set[str] = {
    "我的笔记", "未分类", "默认", "通用", "杂项", "草稿", "笔记", "学习笔记", "会话", "其他",
}

_HEADING_NUM_PREFIX = re.compile(r"^(?:[0-9一二三四五六七八九十]+[\.、．\)\s]+|第[0-9一二三四五六七八九十]+[章节部分条]\s*)")
_WIKILINK_RE = re.compile(r"\[\[([^\]|#\n]+)(?:#[^\]|\n]+)?(?:\|([^\]\n]+))?\]\]")


def _clean_heading_concept(raw: str) -> str:
    s = re.sub(r"[`*_~#]+", "", str(raw or "")).strip()
    s = _HEADING_NUM_PREFIX.sub("", s).strip(" ：:·-—")
    if len(s) < 2 or len(s) > 42:
        return ""
    if s in _GENERIC_HEADINGS:
        return ""
    return s


def is_meta_tag(tag: str) -> bool:
    """判断标签是否属于纯流程/状态元标签（不入知识网）。"""
    clean = str(tag or "").strip().lstrip("#").strip("/")
    if not clean:
        return True
    segs = [x.strip() for x in clean.split("/") if x.strip()]
    if not segs:
        return True
    return all(seg.casefold() in _META_TAGS for seg in segs) or segs[-1].casefold() in _META_TAGS


def parse_knowledge_tag(raw_tag: str, fallback_subject: str | None = None) -> dict[str, Any] | None:
    """将单个笔记 `#Tag` 解析为知识节点规范：
    - 扁平标签 `#傅里叶级数` -> `{name: '傅里叶级数', subject: fallback_subject, parents: []}`
    - 二段层级 `#数学/傅里叶级数` -> `{name: '傅里叶级数', subject: '数学', parents: []}`
    - 三段及以上 `#数学/微积分/泰勒展开` -> `{name: '泰勒展开', subject: '数学', parents: ['微积分']}`
    过滤元标签、空段与过长段。
    """
    clean = str(raw_tag or "").strip().lstrip("#").strip("/")
    if not clean or is_meta_tag(clean):
        return None
    segs = [re.sub(r"\s+", " ", s).strip() for s in clean.split("/") if s.strip()]
    if not segs:
        return None
    leaf = segs[-1]
    if len(leaf) < 2 or len(leaf) > 48:
        return None
    if re.match(r"^\d{1,2}[\u4e00-\u9fff]", leaf):
        return None
    if re.fullmatch(r"[0-9a-f]{6}(?:[0-9a-f]{2})?", leaf, re.I) and (
        leaf.isupper() or (any(c.isdigit() for c in leaf) and any(c.isalpha() for c in leaf)) or len(set(leaf.casefold())) <= 2
    ):
        return None
    if len(segs) == 1:
        subj = str(fallback_subject or "").strip()[:60] or None
        parents: list[str] = []
    elif len(segs) == 2:
        subj = segs[0][:60]
        parents = []
    else:
        subj = segs[0][:60]
        parents = [p[:48] for p in segs[1:-1] if 1 <= len(p) <= 48 and not is_meta_tag(p)]
    return {
        "raw": clean,
        "name": leaf,
        "subject": subj,
        "parents": parents,
    }


_CONCEPT_TOKEN_RE = re.compile(r"[A-Za-z0-9_]{3,}|[\u4e00-\u9fff]{2,}")
_PURE_TAGS_LINE_RE = re.compile(r"^(?:#[^\s#]+(?:\s+|$))+$")


def _clean_summary_line(st: str) -> str:
    cleaned = re.sub(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|([^\]]+))?\]\]", lambda m: m.group(2) or m.group(1), st)
    cleaned = re.sub(r"[*`]+|(?<!\w)_+|_+(?!\w)", "", cleaned).strip(" -*+0123456789.、")
    return cleaned


def _concept_match_score(text: str, concept_name: str, tokens: list[str]) -> int:
    if not text or not concept_name:
        return 0
    t_low = text.casefold()
    c_low = concept_name.strip().casefold()
    score = 0
    if len(c_low) >= 2 and c_low in t_low:
        score += 10
    for tk in tokens:
        if tk in t_low:
            score += 3 if len(tk) >= 4 else 2
    return score


def _extract_concept_summary(
    body: str,
    concept_name: str,
    *,
    title: str = "",
    allow_first_para_fallback: bool = False,
    max_chars: int = 130,
) -> str:
    """按目标概念名精准定位最相关的章节/段落抽取摘要，杜绝多主题笔记首段群发导致简介串台。"""
    cname = str(concept_name or "").strip()
    raw_toks = _CONCEPT_TOKEN_RE.findall(cname)
    tokens: list[str] = []
    for tk in raw_toks:
        t_low = tk.casefold()
        if t_low not in tokens:
            tokens.append(t_low)
        # 对长中文短语（如“Kafka泄洪策略”）同步切出 2 字核心滑窗提升召回
        if re.fullmatch(r"[\u4e00-\u9fff]{4,}", tk):
            for i in range(0, len(tk) - 1, 2):
                sub = tk[i : i + 2]
                if len(sub) == 2 and sub not in tokens:
                    tokens.append(sub)

    sections: list[tuple[str, list[str]]] = [("", [])]
    in_code = False
    h_count = 0
    for ln in str(body or "").splitlines():
        st = ln.strip()
        if st.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not st or _PURE_TAGS_LINE_RE.match(st):
            continue
        m_h = re.match(r"^(#{1,4})\s+(.+)$", st)
        if m_h:
            if len(m_h.group(1)) >= 2:
                h_count += 1
            sections.append((m_h.group(2).strip(), []))
            continue
        if st.startswith((">", "|", "---", "- [", "![")):
            continue
        cleaned = _clean_summary_line(st)
        if len(cleaned) >= 6:
            sections[-1][1].append(cleaned)

    best_sec_para = ""
    best_sec_score = 0
    best_para = ""
    best_para_score = 0
    for h_txt, paras in sections:
        if not paras:
            continue
        h_score = _concept_match_score(h_txt, cname, tokens)
        if h_score > best_sec_score:
            best_sec_score = h_score
            best_sec_para = paras[0]
        for p in paras:
            p_score = _concept_match_score(p, cname, tokens)
            if p_score > best_para_score:
                best_para_score = p_score
                best_para = p

    chosen = ""
    if best_sec_score >= 4 and best_sec_para:
        chosen = best_sec_para
    elif best_para_score >= 2 and best_para:
        chosen = best_para
    elif allow_first_para_fallback and h_count <= 1:
        chosen = _extract_first_summary(body, max_chars=max_chars)
    elif title and _concept_match_score(title, cname, tokens) >= 4:
        chosen = _extract_first_summary(body, max_chars=max_chars)
    else:
        chosen = f"记录于笔记《{title}》" if title else f"知识标签 #{cname}"

    return (chosen[: max_chars - 1] + "…") if len(chosen) > max_chars else chosen


def _extract_first_summary(body: str, max_chars: int = 130) -> str:
    lines = []
    in_code = False
    for ln in str(body or "").splitlines():
        st = ln.strip()
        if st.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not st:
            continue
        if st.startswith(("#", ">", "|", "---", "- [", "![]")):
            continue
        cleaned = re.sub(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|([^\]]+))?\]\]", lambda m: m.group(2) or m.group(1), st)
        cleaned = re.sub(r"[*_`]+", "", cleaned).strip(" -*+0123456789.、")
        if len(cleaned) >= 6:
            lines.append(cleaned)
            break
    if not lines:
        return ""
    s = lines[0]
    return (s[: max_chars - 1] + "…") if len(s) > max_chars else s


def _extract_sections(body: str, limit: int = 5) -> list[tuple[str, str]]:
    """提取 Markdown 二级/三级标题及紧随其后的一句话摘要（供显式 KB 同步使用）。"""
    out: list[tuple[str, str]] = []
    lines = str(body or "").splitlines()
    i = 0
    in_code = False
    while i < len(lines) and len(out) < limit:
        st = lines[i].strip()
        if st.startswith("```"):
            in_code = not in_code
            i += 1
            continue
        if not in_code:
            m = re.match(r"^(#{2,3})\s+(.+)$", st)
            if m:
                cname = _clean_heading_concept(m.group(2))
                if cname and not any(x[0].casefold() == cname.casefold() for x in out):
                    sub_block = "\n".join(lines[i + 1 : min(len(lines), i + 10)])
                    out.append((cname, _extract_first_summary(sub_block, 110)))
        i += 1
    return out


def _safe_add_link(src_id: str, dst_id: str, rel_type: str, reason: str, origin: str = "auto_source", confidence: float = 0.88) -> bool:
    if not src_id or not dst_id or src_id == dst_id:
        return False
    try:
        g.add_link(src_id, dst_id, rel_type, reason=reason[:200], confirmed=True, origin=origin, confidence=confidence)
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug("auto_link _safe_add_link skipped (%s -> %s): %s", src_id, dst_id, exc)
        return False


def _invalidate_daily_plan_cache() -> None:
    try:
        from ..learn import planner
        planner.invalidate_today_plan()
    except Exception as exc:  # noqa: BLE001
        log.debug("Failed to invalidate daily plan cache after graph reconcile: %s", exc)


def _unbind_and_maybe_prune(concept_id: str, note_path: str) -> str:
    """解除 concept_id 与 note_path 的绑定；若已无剩余笔记且无独立学习资产，彻底回收概念。

    返回状态：'pruned' | 'rebound' | 'detached'。
    """
    g.unbind_concept_note(concept_id, note_path)
    remaining = db.q("SELECT note_path FROM concept_notes WHERE concept_id=? ORDER BY created DESC LIMIT 1", (concept_id,))
    if remaining:
        return "rebound"
    if g.has_independent_learning_assets(concept_id):
        return "detached"
    g.delete_concept(concept_id)
    return "pruned"


def reconcile_note_removal(note_path: str) -> dict[str, Any]:
    """笔记被删除、归档或移除全部知识 Tag 时，反向解绑并自动回收纯笔记派生孤儿节点。"""
    clean_p = str(note_path or "").strip().replace("\\", "/")
    if not clean_p:
        return {"removed_bindings": 0, "pruned_concepts": [], "detached_concepts": []}
    if not clean_p.lower().endswith(".md"):
        clean_p_md = clean_p + ".md"
    else:
        clean_p_md = clean_p
    paths_to_check = list(dict.fromkeys([clean_p, clean_p_md]))

    affected_ids: set[str] = set()
    for p in paths_to_check:
        for r in db.q("SELECT concept_id FROM concept_notes WHERE note_path=?", (p,)):
            if r.get("concept_id"):
                affected_ids.add(str(r["concept_id"]))
        for r in db.q("SELECT id FROM concepts WHERE note_path=?", (p,)):
            if r.get("id"):
                affected_ids.add(str(r["id"]))

    pruned: list[str] = []
    detached: list[str] = []
    for cid in sorted(affected_ids):
        for p in paths_to_check:
            db.exec("DELETE FROM concept_notes WHERE concept_id=? AND note_path=?", (cid, p))
        cur = db.q1("SELECT note_path FROM concepts WHERE id=?", (cid,))
        if cur is not None and str(cur.get("note_path") or "") in paths_to_check:
            nxt = db.q1("SELECT note_path FROM concept_notes WHERE concept_id=? ORDER BY created DESC LIMIT 1", (cid,))
            db.update("concepts", "id", cid, {"note_path": nxt["note_path"] if nxt else None, "updated": db.now()})
        rem = db.q1("SELECT 1 AS hit FROM concept_notes WHERE concept_id=? LIMIT 1", (cid,))
        if not rem:
            if g.has_independent_learning_assets(cid):
                detached.append(cid)
            else:
                g.delete_concept(cid)
                pruned.append(cid)

    if affected_ids:
        _invalidate_daily_plan_cache()
    return {
        "removed_bindings": len(affected_ids),
        "pruned_concepts": pruned,
        "detached_concepts": detached,
    }


def reconcile_note_rename(old_path: str, new_path: str) -> dict[str, Any]:
    """笔记重命名或移动目录时，原子更新 concept_notes 与 concepts.note_path，不留悬空路径。"""
    old_p = str(old_path or "").strip().replace("\\", "/")
    new_p = str(new_path or "").strip().replace("\\", "/")
    if not old_p or not new_p or old_p == new_p:
        return {"updated": 0}
    if not old_p.lower().endswith(".md"):
        old_p += ".md"
    if not new_p.lower().endswith(".md"):
        new_p += ".md"
    updated = 0
    with db.tx():
        rows = db.q("SELECT concept_id, tag_name, created FROM concept_notes WHERE note_path=?", (old_p,))
        for r in rows:
            db.exec("DELETE FROM concept_notes WHERE concept_id=? AND note_path=?", (r["concept_id"], old_p))
            db.exec(
                "INSERT OR IGNORE INTO concept_notes (concept_id, note_path, tag_name, created) VALUES (?, ?, ?, ?)",
                (r["concept_id"], new_p, r.get("tag_name") or "", r.get("created") or db.now()),
            )
            updated += 1
        updated += db.exec(
            "UPDATE concepts SET note_path=?, updated=? WHERE note_path=?",
            (new_p, db.now(), old_p),
        )
    return {"updated": updated}


def prune_dangling_note_bindings() -> dict[str, Any]:
    """清理磁盘/索引中已不存在的悬空笔记绑定，顺带回收孤儿幽灵概念。"""
    live_paths = {
        str(r["path"])
        for r in db.q("SELECT path FROM notes")
        if r.get("path") and not store.is_isolated_path(str(r["path"]))
    }
    bound_paths = {
        str(r["note_path"])
        for r in db.q("SELECT DISTINCT note_path FROM concept_notes WHERE note_path IS NOT NULL AND trim(note_path) != ''")
    } | {
        str(r["note_path"])
        for r in db.q("SELECT DISTINCT note_path FROM concepts WHERE note_path IS NOT NULL AND trim(note_path) != ''")
    }
    dangling = sorted(p for p in bound_paths if p not in live_paths)
    pruned_total: list[str] = []
    for p in dangling:
        res = reconcile_note_removal(p)
        pruned_total.extend(res.get("pruned_concepts") or [])
    return {"dangling_paths": len(dangling), "pruned_concepts": pruned_total}


async def sync_note_to_graph(
    note_path: str,
    *,
    defer_embed: bool = False,
    exclude_link_pairs: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Tag 驱动多对多同步：根据笔记的 `#Tag` 建立或更新概念节点与多对多映射，未打知识 Tag 的笔记不入图。
    `defer_embed=True` 时跳过同步远端向量嵌入（由后台队列补算），保证加 Tag 与保存秒级落库；
    `exclude_link_pairs` 可排除用户在草稿审阅中显式取消勾选的概念连边。"""
    if not note_path or store.is_isolated_path(note_path):
        return {"concepts": 0, "links": 0}
    try:
        note = store.read_note(note_path)
    except Exception as exc:  # noqa: BLE001
        log.debug("sync_note_to_graph failed to read %s: %s", note_path, exc)
        return {"concepts": 0, "links": 0, "pruned": 0}
    if not note:
        rm = reconcile_note_removal(note_path)
        return {"concepts": 0, "links": 0, "pruned": len(rm["pruned_concepts"])}

    rel_path = note["path"]
    fm = note.get("frontmatter") or {}
    if fm.get("archived"):
        rm = reconcile_note_removal(rel_path)
        return {"concepts": 0, "links": 0, "pruned": len(rm["pruned_concepts"])}

    parts = rel_path.split("/")
    folder_subj = parts[0] if len(parts) > 1 and parts[0] not in _NON_SUBJECT_FOLDERS else ""
    fallback_subj = str(fm.get("subject") or folder_subj or "").strip()[:60] or None
    title = str(note.get("title") or parts[-1].replace(".md", "")).strip()
    body = str(note.get("body") or note.get("content") or "")
    raw_status = str(fm.get("status") or "").strip()
    default_status = raw_status if raw_status in g.STATUSES else "learning"

    # 解析全部有效知识 Tag（frontmatter tags + 正文内联 #Tag）
    parsed_tags: list[dict[str, Any]] = []
    seen_tag_keys: set[str] = set()
    for raw_tg in note.get("tags") or []:
        spec = parse_knowledge_tag(str(raw_tg), fallback_subject=fallback_subj)
        if not spec:
            continue
        k = (spec["name"].casefold(), str(spec["subject"] or "").casefold())
        if k in seen_tag_keys:
            continue
        seen_tag_keys.add(k)
        parsed_tags.append(spec)

    prev_cids = {
        str(r["concept_id"])
        for r in db.q("SELECT concept_id FROM concept_notes WHERE note_path=?", (rel_path,))
        if r.get("concept_id")
    }

    # 无有效知识 Tag：不往知识网创建概念，并回收此前残留的纯笔记派生绑定
    if not parsed_tags:
        rm = reconcile_note_removal(rel_path) if prev_cids else {"pruned_concepts": []}
        return {
            "concepts": 0,
            "links": 0,
            "pruned": len(rm.get("pruned_concepts") or []),
            "skipped_untagged": True,
        }

    c_count = 0
    l_count = 0
    new_cids: set[str] = set()
    leaf_concepts: list[dict] = []

    for spec in parsed_tags:
        parent_ids: list[str] = []
        subj = spec["subject"] or fallback_subj
        # 若为 3+ 层级标签（如 #数学/微积分/泰勒展开），先确保中间父概念存在并建立 part 链
        # 中间前缀标记为 tag_group 且默认保持 new，避免宽泛章节名污染首页「在学原子路径」
        for p_name in spec["parents"]:
            existing_p = g.find_concept(p_name, subj)
            p_c = await g.upsert_concept(
                p_name,
                subject=subj,
                summary=f"层级标签 #{spec['raw']} 上位分组",
                status=None if existing_p else "new",
                source_origin="tag_group",
                defer_embed=defer_embed,
            )
            if p_c.get("dedup") is None:
                c_count += 1
            if parent_ids:
                if _safe_add_link(p_c["id"], parent_ids[-1], "part", f"层级标签 #{spec['raw']}", origin="tag_hierarchy", confidence=0.92):
                    l_count += 1
            parent_ids.append(p_c["id"])

        existing_leaf = g.find_concept(spec["name"], subj)
        leaf_summary = _extract_concept_summary(
            body,
            spec["name"],
            title=title,
            allow_first_para_fallback=(len(parsed_tags) == 1),
        )
        leaf_c = await g.upsert_concept(
            spec["name"],
            subject=subj,
            summary=leaf_summary or f"知识标签 #{spec['raw']}",
            note_path=rel_path,
            status=None if existing_leaf else default_status,
            source_origin="tag",
            defer_embed=defer_embed,
        )
        if leaf_c.get("dedup") is None:
            c_count += 1
        g.bind_concept_note(leaf_c["id"], rel_path, spec["raw"])
        new_cids.add(leaf_c["id"])
        leaf_concepts.append(leaf_c)

        if parent_ids:
            if _safe_add_link(leaf_c["id"], parent_ids[-1], "part", f"层级标签 #{spec['raw']}", origin="tag_hierarchy", confidence=0.92):
                l_count += 1

    # 主概念选取：按「标题/文件名贴合度优先」而非盲取 tags[0]，防止泛化分类标签盖过本篇核心概念
    def _concept_title_affinity(c_obj: dict[str, Any]) -> tuple[int, int]:
        cn = str(c_obj.get("name") or "").strip().casefold()
        tl = title.casefold()
        st = parts[-1].removesuffix(".md").casefold()
        if not cn:
            return (0, 0)
        if cn == st or cn == tl:
            return (4, len(cn))
        if st.startswith(cn) or tl.startswith(cn):
            return (3, len(cn))
        if cn in st or cn in tl:
            return (2, len(cn))
        return (1, len(cn))

    primary_c = max(leaf_concepts, key=_concept_title_affinity) if leaf_concepts else None
    excl_pairs: set[tuple[str, str]] = {
        (str(a).strip().casefold(), str(b).strip().casefold())
        for a, b in (exclude_link_pairs or set())
    }
    if primary_c:
        seen_wl: set[str] = set()
        prim_low = primary_c["name"].casefold()
        for m in _WIKILINK_RE.finditer(body):
            target = str(m.group(1) or "").strip()
            if len(target) < 2 or len(target) > 48:
                continue
            low = target.casefold()
            if low in seen_wl or low == prim_low:
                continue
            seen_wl.add(low)
            hit = g.find_concept(target, primary_c.get("subject")) or g.find_concept(target)
            if hit and hit["id"] != primary_c["id"]:
                hit_low = str(hit.get("name") or "").strip().casefold()
                if (prim_low, hit_low) in excl_pairs or (hit_low, prim_low) in excl_pairs or (prim_low, low) in excl_pairs or (low, prim_low) in excl_pairs:
                    continue
                if _safe_add_link(primary_c["id"], hit["id"], "extend", f"笔记《{title}》双链关联", origin="note_wikilink", confidence=0.9):
                    l_count += 1
            if len(seen_wl) >= 24:
                break

    # 反向清理本篇笔记刚移除的旧 Tag 绑定
    pruned_count = 0
    for dropped_cid in sorted(prev_cids - new_cids):
        if _unbind_and_maybe_prune(dropped_cid, rel_path) == "pruned":
            pruned_count += 1

    return {
        "concepts": c_count,
        "links": l_count,
        "pruned": pruned_count,
        "main_concept_id": primary_c["id"] if primary_c else None,
        "tags": [spec["raw"] for spec in parsed_tags],
    }


async def sync_kb_to_graph(kb_id: str) -> dict[str, Any]:
    """显式将指定知识库及其文档生成到知识脉络图谱（节点标记 source_origin='kb_catalog'，不自动触发）。"""
    kb_item = kb_mod.get_kb(kb_id)
    if not kb_item:
        return {"concepts": 0, "links": 0}

    kb_name = str(kb_item.get("name") or "参考知识库").strip()
    subject = re.sub(r"(参考资料库|知识库|速查库|开发手册|讲义|精要)$", "", kb_name).strip() or kb_name
    subject = subject[:40]
    docs = kb_mod.list_documents(kb_id)
    if not docs:
        return {"concepts": 0, "links": 0}

    allow_cloud = bool(kb_item.get("allow_cloud", True))
    c_count = 0
    l_count = 0
    hub_c = await g.upsert_concept(
        kb_name,
        subject=subject,
        summary=str(kb_item.get("description") or f"知识库《{kb_name}》主脉络"),
        source_origin="kb_catalog",
        allow_cloud=allow_cloud,
    )
    if hub_c.get("dedup") is None:
        c_count += 1

    prev_doc_cid: str | None = None
    prev_doc_num: int | None = None
    _chap_re = re.compile(r"^(?:第\s*(\d+)\s*[章节讲课]|(?:ch|chapter|lec|unit|part)\s*0*(\d+)|0*(\d+)[\s._\-—]+)", re.I)
    for doc in docs[:24]:
        d_title = re.sub(r"\.(md|markdown|txt|pdf|docx)$", "", str(doc.get("title") or "").strip(), flags=re.IGNORECASE).strip()
        if not d_title:
            continue
        m_ch = _chap_re.match(d_title)
        cur_num = int(next(grp for grp in m_ch.groups() if grp is not None)) if m_ch else None
        chunk_rows = db.q("SELECT text FROM chunks WHERE doc_id=? ORDER BY ord LIMIT 4", (doc["id"],))
        joined_text = "\n\n".join(str(r.get("text") or "") for r in chunk_rows)
        d_sum = _extract_first_summary(joined_text) or f"收录于知识库《{kb_name}》"
        src_str = str(doc.get("source") or "")
        raw_vault_path = src_str[6:] if src_str.startswith("vault:") else None
        vault_path = raw_vault_path if (raw_vault_path and not store.is_isolated_path(raw_vault_path)) else None
        try:
            doc_c = await g.upsert_concept(
                d_title,
                subject=subject,
                summary=d_sum,
                note_path=vault_path,
                source_origin="kb_catalog",
                allow_cloud=allow_cloud,
            )
        except ValueError:
            doc_c = await g.upsert_concept(
                d_title,
                subject=subject,
                summary=d_sum,
                source_origin="kb_catalog",
                allow_cloud=allow_cloud,
            )
        if doc_c.get("dedup") is None:
            c_count += 1
        if _safe_add_link(doc_c["id"], hub_c["id"], "part", f"属于知识库《{kb_name}》", origin="kb_auto", confidence=0.92):
            l_count += 1
        if prev_doc_cid and prev_doc_cid != doc_c["id"] and prev_doc_num is not None and cur_num is not None and cur_num > prev_doc_num:
            _safe_add_link(prev_doc_cid, doc_c["id"], "prereq", f"《{kb_name}》章节进阶顺序", origin="kb_auto", confidence=0.78)
        prev_doc_cid = doc_c["id"]
        prev_doc_num = cur_num

        for sec_name, sec_sum in _extract_sections(joined_text, limit=3):
            if sec_name.casefold() in {d_title.casefold(), kb_name.casefold()}:
                continue
            sub_c = await g.upsert_concept(
                sec_name,
                subject=subject,
                summary=sec_sum or f"源自《{d_title}》",
                note_path=vault_path if vault_path else None,
                source_origin="kb_catalog",
                allow_cloud=allow_cloud,
            )
            if sub_c.get("dedup") is None:
                c_count += 1
            if _safe_add_link(doc_c["id"], sub_c["id"], "extend", f"《{d_title}》核心知识点", origin="kb_auto", confidence=0.86):
                l_count += 1

    return {"concepts": c_count, "links": l_count, "hub_concept_id": hub_c["id"]}


def _wire_resolved_note_links_to_graph(*, max_per_concept: int = 8, max_note_concept_out: int = 24) -> int:
    """Pass 2：基于已解析的 note_links × concept_notes，为双链互引的概念节点补齐 extend 关联（标题亲和 + TF-IDF 专一性主概念选取，严格限度防毛线球）。"""
    # 1) 统计每个概念绑定的笔记数（全局文档频率 df），低 df 专一概念优先于高 df 泛化桶标签
    concept_df = {
        str(r["concept_id"]): int(r["cnt"] or 0)
        for r in db.q("SELECT concept_id, COUNT(DISTINCT note_path) AS cnt FROM concept_notes GROUP BY concept_id")
    }
    note_titles = {
        str(r["path"]): str(r["title"] or "")
        for r in db.q("SELECT path, title FROM notes")
    }
    candidates_by_note: dict[str, list[tuple[str, str]]] = {}
    for r in db.q(
        "SELECT cn.note_path, cn.concept_id, c.name FROM concept_notes cn "
        "JOIN concepts c ON c.id = cn.concept_id WHERE c.source_origin != 'tag_group'"
    ):
        np_s = str(r.get("note_path") or "")
        cid_s = str(r.get("concept_id") or "")
        cname = str(r.get("name") or "")
        if np_s and cid_s:
            candidates_by_note.setdefault(np_s, []).append((cid_s, cname))

    note_primary_cid: dict[str, str] = {}
    for np_s, cands in candidates_by_note.items():
        stem_low = np_s.rsplit("/", 1)[-1].removesuffix(".md").casefold()
        title_low = (note_titles.get(np_s) or "").casefold()

        def _score(item: tuple[str, str]) -> tuple[int, int]:
            cid_s, cname = item
            cl = cname.strip().casefold()
            aff = 0
            if cl and (cl == stem_low or cl == title_low):
                aff = 4
            elif cl and (stem_low.startswith(cl) or title_low.startswith(cl)):
                aff = 3
            elif cl and (cl in stem_low or cl in title_low):
                aff = 2
            # df 越低说明概念越专一（非全库共享容器标签）
            return (aff, -concept_df.get(cid_s, 1))

        best_cid, _best_name = max(cands, key=_score)
        # 跳过覆盖超过 60 篇笔记的泛化桶标签，避免把全部概念压成同一个超大枢纽
        if concept_df.get(best_cid, 0) > 60:
            continue
        note_primary_cid[np_s] = best_cid

    if not note_primary_cid:
        return 0

    # 2) 按“单篇指向的不同概念数”过滤总索引/导航页（不误伤列举了数十篇论文案例的核心概念页）
    note_to_dst_cids: dict[str, set[str]] = {}
    raw_links = db.q("SELECT src, dst_path FROM note_links WHERE dst_path IS NOT NULL")
    for nl in raw_links:
        src_p = str(nl.get("src") or "")
        dst_p = str(nl.get("dst_path") or "")
        sc = note_primary_cid.get(src_p)
        dc = note_primary_cid.get(dst_p)
        if not sc or not dc or sc == dc or src_p == dst_p:
            continue
        note_to_dst_cids.setdefault(src_p, set()).add(dc)

    # 3) 统计现有概念度数，防止任何单节点突破防毛线球上限
    deg: dict[str, int] = {}
    existing_pairs: set[tuple[str, str]] = set()
    for lk in db.q("SELECT src, dst FROM concept_links WHERE valid_to IS NULL"):
        a, b = str(lk["src"]), str(lk["dst"])
        deg[a] = deg.get(a, 0) + 1
        deg[b] = deg.get(b, 0) + 1
        existing_pairs.add((a, b))
        existing_pairs.add((b, a))

    # 4) 按共现引用频次降序连接最核心的跨笔记概念对
    pair_hits: dict[tuple[str, str], int] = {}
    for nl in raw_links:
        src_p = str(nl.get("src") or "")
        dst_p = str(nl.get("dst_path") or "")
        if not src_p or not dst_p or src_p == dst_p:
            continue
        if len(note_to_dst_cids.get(src_p) or ()) > max_note_concept_out:
            continue
        sc = note_primary_cid.get(src_p)
        dc = note_primary_cid.get(dst_p)
        if not sc or not dc or sc == dc:
            continue
        pair_hits[(sc, dc)] = pair_hits.get((sc, dc), 0) + 1

    added = 0
    for (sc, dc), hits in sorted(pair_hits.items(), key=lambda kv: -kv[1]):
        if (sc, dc) in existing_pairs:
            continue
        if deg.get(sc, 0) >= max_per_concept or deg.get(dc, 0) >= max_per_concept:
            continue
        reason = f"笔记双链互引（{hits} 次）" if hits > 1 else "笔记双链关联"
        if _safe_add_link(sc, dc, "extend", reason, origin="note_wikilink", confidence=0.88):
            added += 1
            deg[sc] = deg.get(sc, 0) + 1
            deg[dc] = deg.get(dc, 0) + 1
            existing_pairs.add((sc, dc))
            existing_pairs.add((dc, sc))
    return added


async def sync_vault_and_kb_to_graph(*, include_kb: bool = False) -> dict[str, Any]:
    """扫描笔记库全部带 Tag 笔记并清理悬空绑定；默认不向个人知识网灌入 KB 目录（仅 include_kb=True 时同步）。"""
    pruned_res = prune_dangling_note_bindings()
    notes = [
        n for n in store.list_notes()
        if not store.is_isolated_path(n["path"])
    ]
    new_concepts = 0
    new_links = 0
    defer_bulk = len(notes) > 25

    for n in notes:
        r = await sync_note_to_graph(n["path"], defer_embed=defer_bulk)
        new_concepts += int(r.get("concepts") or 0)
        new_links += int(r.get("links") or 0)

    # Pass 2：所有节点落库后再基于已解析 note_links 补全跨笔记概念连边（消除扫描顺序导致的漏连与孤岛）
    new_links += _wire_resolved_note_links_to_graph()

    kbs_scanned = 0
    if include_kb:
        kbs = kb_mod.list_kbs()
        kbs_scanned = len(kbs)
        for k in kbs:
            r = await sync_kb_to_graph(k["id"])
            new_concepts += int(r.get("concepts") or 0)
            new_links += int(r.get("links") or 0)

    res_payload = {
        "notes_scanned": len(notes),
        "kbs_scanned": kbs_scanned,
        "new_concepts": new_concepts,
        "new_links": new_links,
        "pruned_concepts": len(pruned_res.get("pruned_concepts") or []),
        "total_concepts": db.q1("SELECT COUNT(*) AS n FROM concepts")["n"],
        "total_links": db.q1("SELECT COUNT(*) AS n FROM concept_links WHERE valid_to IS NULL")["n"],
    }
    try:
        from ..api import graph as _graph_api
        _graph_api._mark_auto_sync_done()
    except Exception as exc:  # noqa: BLE001
        log.debug("Failed to persist graph_last_sync_sig after bulk sync: %s", exc)
    return res_payload


async def subgraph_for_note(note_path: str) -> dict[str, Any]:
    """为笔记库的「脉络叠览」图层返回当前笔记关联的全部 Tag 概念节点与 1 跳局部知识网。"""
    await sync_note_to_graph(note_path)
    all_graph = g.export_graph()
    nodes = all_graph.get("nodes") or []
    links = all_graph.get("links") or []

    bound_cids = {c["id"] for c in g.get_note_concepts(note_path)}
    direct_ids = {n["id"] for n in nodes if n["id"] in bound_cids or n.get("note_path") == note_path}
    if not direct_ids:
        try:
            note = store.read_note(note_path)
            if note and note.get("title"):
                hit = g.find_concept(note["title"])
                if hit:
                    direct_ids.add(hit["id"])
        except Exception:  # noqa: BLE001
            log.debug("Failed to read note title for subgraph fallback: %s", note_path, exc_info=True)

    keep_ids = set(direct_ids)
    for l in links:
        if l["src"] in direct_ids or l["dst"] in direct_ids:
            keep_ids.add(l["src"])
            keep_ids.add(l["dst"])

    if len(keep_ids) < 8 and direct_ids:
        subj_set = {n.get("subject") for n in nodes if n["id"] in direct_ids and n.get("subject")}
        for n in nodes:
            if n.get("subject") in subj_set:
                keep_ids.add(n["id"])
                if len(keep_ids) >= 12:
                    break

    sub_nodes = [
        {**n, "is_current_note": n["id"] in direct_ids}
        for n in nodes
        if n["id"] in keep_ids
    ]
    sub_links = [l for l in links if l["src"] in keep_ids and l["dst"] in keep_ids]
    in_notes: list[dict[str, Any]] = []
    out_notes: list[dict[str, Any]] = []
    if note_path and not store.is_isolated_path(note_path):
        try:
            in_notes = [
                {"path": b["src"], "title": b["title"], "anchor": b.get("anchor")}
                for b in store.backlinks(note_path)
                if b.get("src") and not store.is_isolated_path(b["src"])
            ]
        except Exception as exc:  # noqa: BLE001
            log.debug("subgraph_for_note backlinks failed for %s: %s", note_path, exc)
        try:
            for ol in store.outlinks(note_path):
                dst_p = ol.get("dst_path")
                if dst_p and store.is_isolated_path(dst_p):
                    continue
                target_t = str(ol.get("target") or "").strip()
                if not target_t or store.is_isolated_path(target_t) or store.is_isolated_path(target_t + ".md"):
                    continue
                out_notes.append({
                    "path": dst_p,
                    "title": ol.get("title") or target_t,
                    "target": target_t,
                    "exists": bool(ol.get("exists")),
                    "anchor": ol.get("anchor"),
                })
        except Exception as exc:  # noqa: BLE001
            log.debug("subgraph_for_note outlinks failed for %s: %s", note_path, exc)
    return {
        "note_path": note_path,
        "direct_ids": list(direct_ids),
        "nodes": sub_nodes,
        "links": sub_links,
        "in_notes": in_notes,
        "out_notes": out_notes,
    }


def resolve_concept_source(cid: str) -> dict[str, Any]:
    """反向解析知识脉络 Tag 节点关联的全部底层 Markdown 笔记或知识库原文（支持一 Tag 多笔记）。"""
    c = g.get_concept(cid)
    if not c:
        return {"kind": "missing", "notes": []}

    # 1. 聚合 concept_notes 多对多绑定 + 兜底 note_path（严禁溯源私密与隔离目录）
    candidate_paths: list[str] = []
    for item in g.get_concept_notes(cid):
        p = str(item.get("path") or "").strip()
        if p and not store.is_isolated_path(p) and p not in candidate_paths:
            candidate_paths.append(p)
    if c.get("note_path") and not store.is_isolated_path(c["note_path"]):
        np_main = str(c["note_path"]).strip()
        if np_main not in candidate_paths:
            candidate_paths.append(np_main)

    resolved_notes: list[dict[str, Any]] = []
    for p in candidate_paths:
        try:
            note = store.read_note(p)
            if note and not (note.get("frontmatter") or {}).get("archived"):
                resolved_notes.append({
                    "path": note["path"],
                    "title": note.get("title") or c["name"],
                    "content": note.get("content") or "",
                    "body": note.get("body") or note.get("content") or "",
                    "tags": note.get("tags") or [],
                })
        except Exception:  # noqa: BLE001
            log.debug("Failed to read concept linked note %s", p, exc_info=True)

    # 2. 按 Tag 名称或标题补充匹配笔记库已有笔记（跳过私密与隔离目录）
    if not resolved_notes:
        cname_low = c["name"].strip().casefold()
        for n in store.list_notes():
            if store.is_isolated_path(n["path"]):
                continue
            ntags = [str(tg).strip().lstrip("#").split("/")[-1].casefold() for tg in (n.get("tags") or [])]
            t_low = str(n.get("title") or "").strip().casefold()
            stem_low = n["path"].split("/")[-1].replace(".md", "").strip().casefold()
            if cname_low in ntags or cname_low in (t_low, stem_low):
                try:
                    note = store.read_note(n["path"])
                    if note and not (note.get("frontmatter") or {}).get("archived"):
                        resolved_notes.append({
                            "path": note["path"],
                            "title": note.get("title") or c["name"],
                            "content": note.get("content") or "",
                            "body": note.get("body") or note.get("content") or "",
                            "tags": note.get("tags") or [],
                        })
                except Exception:  # noqa: BLE001
                    log.debug("Failed to read candidate note %s for concept %s", n["path"], cid, exc_info=True)

    if resolved_notes:
        primary = resolved_notes[0]
        return {
            "kind": "note",
            "path": primary["path"],
            "title": primary["title"],
            "content": primary["content"],
            "body": primary["body"],
            "notes": [
                {"path": rn["path"], "title": rn["title"], "tags": rn.get("tags") or []}
                for rn in resolved_notes
            ],
        }

    # 3. 匹配知识库（KB）文档或命中该概念标题的切块
    cname_low = c["name"].strip().casefold()
    doc_row = db.q1(
        """SELECT d.id, d.kb_id, d.title, k.name AS kb_name
           FROM documents d JOIN knowledge_bases k ON k.id = d.kb_id
           WHERE lower(d.title) = ? OR lower(replace(d.title, '.md', '')) = ?
           LIMIT 1""",
        (cname_low, cname_low),
    )
    if doc_row:
        ch_rows = db.q("SELECT text FROM chunks WHERE doc_id=? ORDER BY ord LIMIT 12", (doc_row["id"],))
        return {
            "kind": "kb",
            "kb_id": doc_row["kb_id"],
            "kb_name": doc_row["kb_name"],
            "doc_id": doc_row["id"],
            "title": doc_row["title"],
            "body": "\n\n".join(str(r.get("text") or "") for r in ch_rows),
            "notes": [],
        }

    kb_row = db.q1("SELECT id, name, description FROM knowledge_bases WHERE lower(name)=? LIMIT 1", (cname_low,))
    if kb_row:
        docs = kb_mod.list_documents(kb_row["id"])
        doc_lines = "\n".join(f"- **{d['title']}**（{d.get('chunk_count', 0)} 个知识切块）" for d in docs)
        return {
            "kind": "kb",
            "kb_id": kb_row["id"],
            "kb_name": kb_row["name"],
            "doc_id": "",
            "title": kb_row["name"],
            "body": f"{kb_row.get('description') or ''}\n\n### 收录资料目录\n{doc_lines}",
            "notes": [],
        }

    like_pat = f"%{c['name'].strip()}%"
    chunk_hits = db.q(
        """SELECT c.text, d.title AS doc_title, d.id AS doc_id, k.id AS kb_id, k.name AS kb_name
           FROM chunks c
           JOIN documents d ON d.id = c.doc_id
           JOIN knowledge_bases k ON k.id = c.kb_id
           WHERE c.text LIKE ?
           ORDER BY c.ord LIMIT 3""",
        (like_pat,),
    )
    if chunk_hits:
        first = chunk_hits[0]
        return {
            "kind": "kb",
            "kb_id": first["kb_id"],
            "kb_name": first["kb_name"],
            "doc_id": first["doc_id"],
            "title": f"{first['doc_title']} · {c['name']}",
            "body": "\n\n---\n\n".join(str(r.get("text") or "") for r in chunk_hits),
            "notes": [],
        }

    # 4. 尚未撰写笔记的骨架概念节点
    return {
        "kind": "empty",
        "title": c["name"],
        "subject": c.get("subject") or "学习笔记",
        "summary": c.get("summary") or "",
        "notes": [],
    }
