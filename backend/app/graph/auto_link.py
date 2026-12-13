"""笔记库（Vault）与知识库（RAG KB）自动生成知识脉络（Graph）及双向关联解析引擎。

职责：
1. 当用户拥有或新建/保存笔记库中的 Markdown 笔记时，自动提取主题、章节概念与 [[双链]] 生成/更新知识脉络节点与连边。
2. 当用户上传或安装参考知识库（KB）文档时，自动提取知识库主题与文档核心章节生成知识脉络节点与层级连边。
3. 为前端「笔记库 ⇄ 知识脉络」双向叠览层提供：
   - 按笔记路径提取局部脉络邻域 (`subgraph_for_note`)
   - 按脉络节点反向溯源底层 Markdown 笔记或知识库原文 (`resolve_concept_source`)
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
    """提取 Markdown 二级/三级标题及紧随其后的一句话摘要。"""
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


async def sync_note_to_graph(note_path: str) -> dict[str, Any]:
    """将单篇 Markdown 笔记自动映射为知识脉络节点与连边（自动排除私密与隔离目录）。"""
    if not note_path or store.is_isolated_path(note_path):
        return {"concepts": 0, "links": 0}
    try:
        note = store.read_note(note_path)
    except Exception:  # noqa: BLE001
        return {"concepts": 0, "links": 0}
    if not note:
        return {"concepts": 0, "links": 0}

    rel_path = note["path"]
    parts = rel_path.split("/")
    fm = note.get("frontmatter") or {}
    subject = str(fm.get("subject") or (parts[0] if len(parts) > 1 else "笔记知识")).strip()[:60] or "笔记知识"
    title = str(note.get("title") or parts[-1].replace(".md", "")).strip()
    if not title:
        return {"concepts": 0, "links": 0}

    body = str(note.get("body") or note.get("content") or "")
    summary = _extract_first_summary(body) or f"源自笔记《{title}》"
    raw_status = str(fm.get("status") or "").strip()
    status = raw_status if raw_status in g.STATUSES else "learning"

    c_count = 0
    l_count = 0

    main_c = await g.upsert_concept(
        title,
        subject=subject,
        summary=summary,
        note_path=rel_path,
        status=status if not g.find_concept(title, subject) else None,
    )
    if not main_c.get("note_path"):
        try:
            main_c = g.update_concept(main_c["id"], {"note_path": rel_path})
        except Exception:  # noqa: BLE001
            log.debug("Failed to attach note_path %s to concept %s", rel_path, main_c["id"], exc_info=True)
    if main_c.get("dedup") is None:
        c_count += 1

    # 章节子概念
    for sec_name, sec_sum in _extract_sections(body, limit=5):
        if sec_name.casefold() == title.casefold():
            continue
        sub_c = await g.upsert_concept(
            sec_name,
            subject=subject,
            summary=sec_sum or f"《{title}》核心章节概念",
            note_path=rel_path,
        )
        if sub_c.get("dedup") is None:
            c_count += 1
        if _safe_add_link(sub_c["id"], main_c["id"], "part", f"笔记《{title}》章节结构", origin="note_auto"):
            l_count += 1

    # [[双链]] 概念连接
    seen_wl: set[str] = set()
    for m in _WIKILINK_RE.finditer(body):
        target = str(m.group(1) or "").strip()
        if len(target) < 2 or len(target) > 48:
            continue
        low = target.casefold()
        if low in seen_wl or low == title.casefold():
            continue
        seen_wl.add(low)
        wc = await g.upsert_concept(target, subject=subject)
        if wc.get("dedup") is None:
            c_count += 1
        if _safe_add_link(main_c["id"], wc["id"], "extend", f"笔记《{title}》双链关联", origin="note_wikilink", confidence=0.92):
            l_count += 1
        if len(seen_wl) >= 8:
            break

    return {"concepts": c_count, "links": l_count, "main_concept_id": main_c["id"]}


async def sync_kb_to_graph(kb_id: str) -> dict[str, Any]:
    """将指定知识库及其文档自动生成到知识脉络图谱中。"""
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
        cur_num = int(next(g for g in m_ch.groups() if g is not None)) if m_ch else None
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
                allow_cloud=allow_cloud,
            )
        except ValueError:
            doc_c = await g.upsert_concept(
                d_title,
                subject=subject,
                summary=d_sum,
                allow_cloud=allow_cloud,
            )
        if doc_c.get("dedup") is None:
            c_count += 1
        if _safe_add_link(doc_c["id"], hub_c["id"], "part", f"属于知识库《{kb_name}》", origin="kb_auto", confidence=0.92):
            l_count += 1
        # 仅当文档标题带有明确递增章节编号时建立先修边，避免按入库顺序强行串联制造伪依赖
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
                allow_cloud=allow_cloud,
            )
            if sub_c.get("dedup") is None:
                c_count += 1
            if _safe_add_link(doc_c["id"], sub_c["id"], "extend", f"《{d_title}》核心知识点", origin="kb_auto", confidence=0.86):
                l_count += 1

    return {"concepts": c_count, "links": l_count, "hub_concept_id": hub_c["id"]}


async def sync_vault_and_kb_to_graph() -> dict[str, Any]:
    """全量扫描笔记库与所有知识库，将尚未进入知识脉络的知识点自动生成节点与结构连边。"""
    notes = [
        n for n in store.list_notes()
        if not store.is_isolated_path(n["path"])
    ]
    kbs = kb_mod.list_kbs()
    new_concepts = 0
    new_links = 0

    for n in notes:
        r = await sync_note_to_graph(n["path"])
        new_concepts += int(r.get("concepts") or 0)
        new_links += int(r.get("links") or 0)

    for k in kbs:
        r = await sync_kb_to_graph(k["id"])
        new_concepts += int(r.get("concepts") or 0)
        new_links += int(r.get("links") or 0)

    return {
        "notes_scanned": len(notes),
        "kbs_scanned": len(kbs),
        "new_concepts": new_concepts,
        "new_links": new_links,
        "total_concepts": db.q1("SELECT COUNT(*) AS n FROM concepts")["n"],
        "total_links": db.q1("SELECT COUNT(*) AS n FROM concept_links WHERE valid_to IS NULL")["n"],
    }


async def subgraph_for_note(note_path: str) -> dict[str, Any]:
    """为笔记库的「脉络叠览」图层返回当前笔记关联的概念节点与 1~2 跳局部知识网。"""
    await sync_note_to_graph(note_path)
    all_graph = g.export_graph()
    nodes = all_graph.get("nodes") or []
    links = all_graph.get("links") or []

    direct_ids = {n["id"] for n in nodes if n.get("note_path") == note_path}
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

    # 若邻居较少，补充同学科相邻概念便于脉络叠览直观展示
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
    return {
        "note_path": note_path,
        "direct_ids": list(direct_ids),
        "nodes": sub_nodes,
        "links": sub_links,
    }


def resolve_concept_source(cid: str) -> dict[str, Any]:
    """反向解析知识脉络节点对应的底层笔记库 Markdown 或知识库原文，供知识脉络「笔记叠览」直接阅读与编辑。"""
    c = g.get_concept(cid)
    if not c:
        return {"kind": "missing"}

    # 1. 已绑定 note_path 的 Markdown 笔记（严禁溯源私密与隔离目录）
    if c.get("note_path") and not store.is_isolated_path(c["note_path"]):
        try:
            note = store.read_note(c["note_path"])
            if note:
                return {
                    "kind": "note",
                    "path": note["path"],
                    "title": note.get("title") or c["name"],
                    "content": note.get("content") or "",
                    "body": note.get("body") or note.get("content") or "",
                }
        except Exception:  # noqa: BLE001
            log.debug("Failed to read concept linked note %s", c["note_path"], exc_info=True)

    # 2. 按名称匹配笔记库已有同名笔记（跳过私密与隔离目录）
    cname_low = c["name"].strip().casefold()
    for n in store.list_notes():
        if store.is_isolated_path(n["path"]):
            continue
        t_low = str(n.get("title") or "").strip().casefold()
        stem_low = n["path"].split("/")[-1].replace(".md", "").strip().casefold()
        if cname_low in (t_low, stem_low):
            try:
                note = store.read_note(n["path"])
                if note:
                    return {
                        "kind": "note",
                        "path": note["path"],
                        "title": note.get("title") or c["name"],
                        "content": note.get("content") or "",
                        "body": note.get("body") or note.get("content") or "",
                    }
            except Exception:  # noqa: BLE001
                log.debug("Failed to read candidate note %s for concept %s", n["path"], cid, exc_info=True)

    # 3. 匹配知识库（KB）文档或命中该概念标题的切块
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
        }

    # 3b. 知识库本身作为主题节点，或作为章节出现在切块中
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
        }

    # 4. 尚未撰写笔记的骨架概念节点
    return {
        "kind": "empty",
        "title": c["name"],
        "subject": c.get("subject") or "学习笔记",
        "summary": c.get("summary") or "",
    }
