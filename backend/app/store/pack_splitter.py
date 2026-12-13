"""版本化内容包安全拆卡引擎（原型验证围栏状态机 + 单课保护 + SPDX 署名与学习关联无损保留）。

原型验证规则（Ticket 12）：
1. 逐行追踪代码围栏状态（``` / ~~~ / 更长嵌套围栏），围栏内任何 `#` / `##` 绝不触发误拆。
2. 仅拆分历史整篇合集旧包（`pack_version < 2` 且属 `local-kb-downloaded-cs-core` 等 794 篇旧合集结构），
   逐书目保留精确 SPDX 许可署名与既有概念/复习关联；结构化单课笔记与新版本包保持 100% 原样不动。
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from .. import config, db, util
from ..rag import kb

log = logging.getLogger("kw.store.split")

_UPGRADE_LOCK: asyncio.Lock | None = None


def _get_upgrade_lock() -> asyncio.Lock:
    global _UPGRADE_LOCK
    if _UPGRADE_LOCK is None:
        _UPGRADE_LOCK = asyncio.Lock()
    return _UPGRADE_LOCK


def append_spdx_footer(text: str, spdx_info: dict[str, str]) -> str:
    """统一为讲义与拆卡小节追加规范化 SPDX 许可署名页脚（避免重复拼接）。"""
    body = str(text or "").rstrip()
    lic = str(spdx_info.get("spdx_license") or "").strip()
    attr = str(spdx_info.get("attribution") or "").strip()
    src_u = str(spdx_info.get("source_url") or "").strip()
    if (lic or attr) and "SPDX:" not in body[-260:] and "许可协议：" not in body[-260:]:
        parts = []
        if attr:
            parts.append(f"署名：{attr}")
        if lic:
            parts.append(f"SPDX: {lic}")
        if src_u:
            parts.append(f"来源：{src_u}")
        body = f"{body}\n\n---\n> {' · '.join(parts)}\n"
    return body

CURRENT_PACK_VERSION = 2
INSTALLED_SETTING_KEY = "store_installed_packs_v1"
LEGACY_COMPILATION_PACK_IDS = frozenset({"local-kb-downloaded-cs-core"})

_FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$")
_HEADING_RE = re.compile(r"^[ ]{0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+[ \t]*)?$")
_SPDX_HEADER_RE = re.compile(
    r"(?:SPDX-License-Identifier|License|许可协议)\s*[:：]\s*([A-Za-z0-9.\-+\s/]+?)(?:\s*$|\s*[·|（(])",
    re.I | re.M,
)

# 逐书目精确 SPDX 许可与署名映射（对齐 downloaded_kbs/README_书目与开源协议.md，杜绝混标）
_BOOK_SPDX_RULES: tuple[tuple[str, str, str, str], ...] = (
    ("hello算法", "CC-BY-NC-SA-4.0", "krahets / Hello 算法", "https://www.hello-algo.com/"),
    ("oi-wiki", "CC-BY-SA-4.0", "OI-Wiki 贡献者", "https://oi-wiki.org/"),
    ("datawhale", "CC-BY-NC-SA-4.0", "Datawhale 开源学习组织", "https://github.com/datawhalechina"),
    ("xv6", "MIT", "MIT 6.S081 xv6 Contributors", "https://pdos.csail.mit.edu/6.828/"),
    ("openstax", "CC-BY-4.0", "OpenStax, Rice University", "https://openstax.org/"),
    ("mit_6042", "CC-BY-NC-SA-4.0", "MIT 6.042J Mathematics for Computer Science", "https://ocw.mit.edu/"),
    ("levin", "CC-BY-SA-4.0", "Oscar Levin, Discrete Mathematics", "https://discrete.openmathbooks.org/"),
    ("hammack", "CC-BY-ND-4.0", "Richard Hammack, Book of Proof", "https://www.people.vcu.edu/~rhammack/BookOfProof/"),
    ("axler", "CC-BY-NC-4.0", "Sheldon Axler (Springer Open Access)", "https://linear.axler.net/"),
    ("grinstead", "GFDL-1.3-or-later", "Grinstead & Snell, Introduction to Probability", "https://math.dartmouth.edu/"),
    ("bartlett", "GFDL-1.3-or-later", "Jonathan Bartlett, Programming from the Ground Up", "https://savannah.nongnu.org/projects/pgubook/"),
    ("riscv", "CC-BY-SA-4.0", "John Winans, RISC-V Assembly Language Programming", "https://github.com/johnwinans/rvalp"),
    ("ostep", "CC-BY-NC-SA-4.0", "Remzi & Andrea Arpaci-Dusseau (OSTEP)", "https://pages.cs.wisc.edu/~remzi/OSTEP/"),
    ("crafting_interpreters", "MIT", "Robert Nystrom, Crafting Interpreters", "https://craftinginterpreters.com/"),
    ("pat_morin", "CC-BY-4.0", "Pat Morin, Open Data Structures", "https://opendatastructures.org/"),
    ("computer_networks", "CC-BY-4.0", "Peterson & Davie, Computer Networks: A Systems Approach", "https://book.systemsapproach.org/"),
    ("erickson", "CC-BY-4.0", "Jeff Erickson, Algorithms (UIUC)", "https://jeffe.cs.illinois.edu/teaching/algorithms/"),
)

_SPDX_NORM_MAP: dict[str, str] = {
    "mit": "MIT",
    "cc by 4.0": "CC-BY-4.0",
    "cc-by-4.0": "CC-BY-4.0",
    "cc by 1.0": "CC-BY-1.0",
    "cc-by-1.0": "CC-BY-1.0",
    "cc by-sa 4.0": "CC-BY-SA-4.0",
    "cc-by-sa-4.0": "CC-BY-SA-4.0",
    "cc by-nc-sa 4.0": "CC-BY-NC-SA-4.0",
    "cc-by-nc-sa-4.0": "CC-BY-NC-SA-4.0",
    "cc by-nc 4.0": "CC-BY-NC-4.0",
    "cc-by-nc-4.0": "CC-BY-NC-4.0",
    "cc by-nd 4.0": "CC-BY-ND-4.0",
    "cc-by-nd-4.0": "CC-BY-ND-4.0",
    "gfdl": "GFDL-1.3-or-later",
    "gfdl-1.3-or-later": "GFDL-1.3-or-later",
}


def _scan_headings_outside_fences(lines: list[str]) -> list[tuple[int, int, str]]:
    """逐行追踪围栏代码块状态（``` / ~~~ / 嵌套更长围栏），仅返回围栏外的 (line_idx, level, title)。"""
    in_fence = False
    fence_char = ""
    fence_len = 0
    headings: list[tuple[int, int, str]] = []

    for idx, raw_line in enumerate(lines):
        line = raw_line.rstrip("\r\n")
        if not in_fence:
            m_open = _FENCE_OPEN_RE.match(line)
            if m_open:
                marker, info = m_open.group(1), m_open.group(2)
                if marker[0] == "~" or "`" not in info:
                    in_fence = True
                    fence_char = marker[0]
                    fence_len = len(marker)
                    continue
            m_hd = _HEADING_RE.match(line)
            if m_hd:
                headings.append((idx, len(m_hd.group(1)), m_hd.group(2).strip()))
        else:
            stripped = line.lstrip(" ")
            leading_spaces = len(line) - len(stripped)
            if leading_spaces <= 3 and stripped.startswith(fence_char * fence_len):
                rest = stripped.lstrip(fence_char)
                if not rest.strip():
                    in_fence = False
                    fence_char = ""
                    fence_len = 0
    return headings


def split_markdown_sections(text: str, *, min_sections: int = 2) -> list[dict[str, Any]]:
    """按围栏外标题安全拆分为独立小节卡片；代码围栏（``` / ~~~）内的 # / ## 绝不触发误拆。"""
    normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    headings = _scan_headings_outside_fences(lines)

    split_level: int | None = None
    for lv in (2, 3, 1):
        cands = [h for h in headings if h[1] == lv]
        if len(cands) >= min_sections:
            split_level = lv
            break

    if split_level is None:
        first_title = headings[0][2] if headings else "未命名小节"
        return [{"index": 1, "level": headings[0][1] if headings else 0, "title": first_title, "body": normalized.strip()}]

    anchors = [h for h in headings if h[1] == split_level]
    higher_headings = {h[0]: h for h in headings if h[1] < split_level}

    # 保留首个拆分标题之前的有效导言内容（过滤纯标题与 SPDX 元数据行，防止丢前言）
    preamble_lines = [
        ln for i, ln in enumerate(lines[: anchors[0][0]])
        if i not in higher_headings and not _SPDX_HEADER_RE.match(ln.strip())
    ]
    preamble_text = "\n".join(preamble_lines).strip()

    sections: list[dict[str, Any]] = []
    for i, (start_idx, lv, title) in enumerate(anchors):
        raw_end = anchors[i + 1][0] if i + 1 < len(anchors) else len(lines)
        # 若末尾紧贴下一章的更高级标题（例如拆 ## 时紧跟 # Chapter 2），归并到下一节而不是粘在前一节尾巴
        end_idx = raw_end
        if i + 1 < len(anchors):
            for probe in range(raw_end - 1, start_idx, -1):
                if probe in higher_headings:
                    end_idx = probe
                elif lines[probe].strip():
                    break
        # 若本节前面紧邻更高级章标题，作为上下文标题保留在节首
        carry_prefix: list[str] = []
        if i > 0:
            prev_anchor = anchors[i - 1][0]
            for probe in range(start_idx - 1, prev_anchor, -1):
                if probe in higher_headings:
                    carry_prefix.insert(0, lines[probe])
                elif lines[probe].strip():
                    break

        chunk_lines = carry_prefix + lines[start_idx:end_idx]
        body = "\n".join(chunk_lines).strip()
        if i == 0 and preamble_text:
            body = f"{preamble_text}\n\n{body}".strip()
        if not body:
            continue
        sections.append({
            "index": len(sections) + 1,
            "level": lv,
            "title": title,
            "body": body,
        })

    if len(sections) < min_sections:
        first_title = headings[0][2] if headings else "未命名小节"
        return [{"index": 1, "level": headings[0][1] if headings else 0, "title": first_title, "body": normalized.strip()}]
    return sections


def resolve_spdx_attribution(
    source: str,
    text: str,
    *,
    fallback_license: str = "",
    fallback_attribution: str = "",
    fallback_source_url: str = "",
) -> dict[str, str]:
    """优先从文档头声明与书目路径解析精确 SPDX 许可标识与署名出处。"""
    spdx = ""
    attribution = str(fallback_attribution or "").strip()
    source_url = str(fallback_source_url or "").strip()

    head_slice = str(text or "")[:1200]
    m_hdr = _SPDX_HEADER_RE.search(head_slice)
    if m_hdr:
        raw_lic = re.sub(r"\s+", " ", m_hdr.group(1)).strip()
        spdx = _SPDX_NORM_MAP.get(raw_lic.lower(), raw_lic)

    src_low = str(source or "").lower()
    for token, rule_spdx, rule_attr, rule_url in _BOOK_SPDX_RULES:
        if token in src_low:
            if not spdx:
                spdx = rule_spdx
            attribution = rule_attr
            source_url = rule_url
            break

    if not spdx:
        fb = str(fallback_license or "").strip()
        spdx = _SPDX_NORM_MAP.get(fb.lower(), fb or "Open-Access-Educational")
    if not attribution:
        attribution = str(source or "开放学习资料").strip()
    return {
        "spdx_license": spdx,
        "attribution": attribution,
        "source_url": source_url,
    }


def is_legacy_monolithic_pack(pack_id: str, rec: dict[str, Any] | None) -> bool:
    """仅识别历史整篇大合集旧包（pack_version < 2 且属 local-kb-downloaded-cs-core 等合集结构）；单课讲义与新版包一律保护不动。"""
    if not isinstance(rec, dict):
        return False
    if rec.get("target_type") != "kb" or not rec.get("target_id"):
        return False
    ver = int(rec.get("pack_version") or 1)
    if ver >= CURRENT_PACK_VERSION:
        return False
    if pack_id in LEGACY_COMPILATION_PACK_IDS:
        return True
    if bool(rec.get("is_legacy_compilation")):
        return True
    if str(rec.get("structure") or "") == "legacy_794":
        return True
    return False


def _load_installed_raw() -> dict[str, dict[str, Any]]:
    raw = db.get_setting(INSTALLED_SETTING_KEY, {}) or {}
    return raw if isinstance(raw, dict) else {}


def get_upgrade_status() -> dict[str, Any]:
    """查看待执行版本化拆卡升级的历史旧包及已完成升级记录。"""
    raw = _load_installed_raw()
    pending: list[dict[str, Any]] = []
    upgraded: list[dict[str, Any]] = []
    for pid, rec in raw.items():
        if not isinstance(rec, dict) or rec.get("target_type") != "kb":
            continue
        target_id = rec.get("target_id")
        if not target_id or not kb.get_kb(target_id):
            continue
        if is_legacy_monolithic_pack(pid, rec):
            pending.append({
                "pack_id": pid,
                "title": rec.get("title") or pid,
                "kb_id": target_id,
                "pack_version": int(rec.get("pack_version") or 1),
                "target_version": CURRENT_PACK_VERSION,
                "doc_count": len(kb.list_documents(target_id)),
            })
        elif int(rec.get("pack_version") or 1) >= CURRENT_PACK_VERSION and rec.get("upgraded_at"):
            upgraded.append({
                "pack_id": pid,
                "title": rec.get("title") or pid,
                "kb_id": target_id,
                "pack_version": int(rec.get("pack_version") or CURRENT_PACK_VERSION),
                "upgraded_at": rec.get("upgraded_at"),
                "split_summary": rec.get("split_summary") or {},
            })
    return {
        "current_pack_version": CURRENT_PACK_VERSION,
        "pending_upgrades": pending,
        "upgraded_packs": upgraded,
    }


def _reconstruct_doc_text(doc_id: str) -> str:
    rows = db.q("SELECT text FROM chunks WHERE doc_id=? ORDER BY ord ASC", (doc_id,))
    parts = [str(r.get("text") or "") for r in rows if str(r.get("text") or "").strip()]
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    return util.stitch_chunks(parts)


async def upgrade_legacy_monolithic_packs(
    pack_id: str | None = None,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """对历史整篇旧包（pack_version < 2 / local-kb-downloaded-cs-core）执行版本化无损拆卡升级（内置并发互斥锁防重复拆卡）。"""
    async with _get_upgrade_lock():
        return await _upgrade_legacy_monolithic_packs_locked(pack_id=pack_id, dry_run=dry_run)


async def _upgrade_legacy_monolithic_packs_locked(
    pack_id: str | None = None,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    installed = _load_installed_raw()
    upgraded_packs: list[str] = []
    skipped_packs: list[str] = []
    total_docs_split = 0
    total_cards_created = 0
    total_docs_kept_intact = 0
    details: list[dict[str, Any]] = []

    for pid, rec in list(installed.items()):
        if pack_id and pid != pack_id:
            continue
        if not is_legacy_monolithic_pack(pid, rec):
            skipped_packs.append(pid)
            continue

        kb_id = str(rec.get("target_id") or "")
        target_kb = kb.get_kb(kb_id)
        if not target_kb:
            skipped_packs.append(pid)
            continue

        owned_ids = set(rec.get("item_ids") or [])
        all_kb_docs = kb.list_documents(kb_id)
        target_docs = [
            d for d in all_kb_docs
            if d["id"] in owned_ids or str(d.get("source") or "").startswith(f"store:{pid}/")
        ]

        kb_meta = dict(target_kb.get("meta") or {})
        legacy_map: dict[str, list[str]] = dict(kb_meta.get("legacy_doc_id_map") or {})
        new_item_ids: list[str] = [d["id"] for d in all_kb_docs if d["id"] in owned_ids and d not in target_docs]
        pack_docs_split = 0
        pack_cards_created = 0
        pack_intact = 0

        for doc in target_docs:
            doc_id = doc["id"]
            doc_meta = dict(doc.get("meta") or {})
            if int(doc_meta.get("pack_version") or 1) >= CURRENT_PACK_VERSION or doc_meta.get("single_lesson"):
                new_item_ids.append(doc_id)
                pack_intact += 1
                continue

            full_text = _reconstruct_doc_text(doc_id)
            if not full_text.strip():
                new_item_ids.append(doc_id)
                pack_intact += 1
                continue

            spdx_info = resolve_spdx_attribution(
                str(doc.get("source") or ""),
                full_text,
                fallback_license=str(rec.get("license") or ""),
                fallback_attribution=str(rec.get("attribution") or ""),
            )
            sections = split_markdown_sections(full_text, min_sections=2)

            if len(sections) < 2:
                # 单课结构：保持原样不拆，仅补齐 pack_version 与 SPDX 元数据
                if not dry_run:
                    doc_meta.update({
                        **spdx_info,
                        "pack_version": CURRENT_PACK_VERSION,
                        "single_lesson": True,
                    })
                    db.update("documents", "id", doc_id, {"meta": config.dumps(doc_meta)})
                new_item_ids.append(doc_id)
                pack_intact += 1
                continue

            pack_docs_split += 1
            if dry_run:
                pack_cards_created += len(sections)
                continue

            created_ids_for_doc: list[str] = []
            created_meta_updates: list[tuple[str, dict[str, Any]]] = []
            orig_title = str(doc.get("title") or "讲义").strip()
            orig_source = str(doc.get("source") or f"store:{pid}")

            try:
                for sec in sections:
                    sec_title = f"{orig_title} · {sec['title']}"[:160]
                    sec_body = append_spdx_footer(sec["body"], spdx_info)
                    sec_source = f"{orig_source}#sec-{sec['index']}"[:400]
                    added = await kb.add_document(
                        kb_id,
                        title=sec_title,
                        text=sec_body,
                        filename=f"{orig_title[:40]}_sec{sec['index']}.md",
                        source=sec_source,
                    )
                    sec_meta = {
                        **(added.get("meta") if isinstance(added.get("meta"), dict) else {}),
                        **spdx_info,
                        "pack_id": pid,
                        "pack_version": CURRENT_PACK_VERSION,
                        "split_from_doc_id": doc_id,
                        "split_from_title": orig_title,
                        "split_from_source": orig_source,
                        "section_index": sec["index"],
                        "section_title": sec["title"],
                    }
                    created_ids_for_doc.append(added["id"])
                    created_meta_updates.append((added["id"], sec_meta))

                if created_ids_for_doc:
                    with db.tx():
                        for cid_u, cmeta in created_meta_updates:
                            db.update("documents", "id", cid_u, {"meta": config.dumps(cmeta)})
                        # 无损保活既有 review_cards 关联（FSRS 记忆曲线、稳定性与复习次数 100% 保留）
                        db.exec(
                            "UPDATE review_cards SET ref_id=? WHERE ref_id=?",
                            (created_ids_for_doc[0], doc_id),
                        )
                        kb.delete_document(doc_id)
                    legacy_map[doc_id] = created_ids_for_doc
                    new_item_ids.extend(created_ids_for_doc)
                    pack_cards_created += len(created_ids_for_doc)
                else:
                    new_item_ids.append(doc_id)
                    pack_intact += 1
            except Exception:
                # 拆卡任一环节失败时回滚已写入的新切卡文档，保持原合集文档与关联完整无孤儿
                for cid_cleanup in created_ids_for_doc:
                    try:
                        kb.delete_document(cid_cleanup)
                    except Exception:  # noqa: BLE001
                        log.warning("Failed to rollback split section doc %s", cid_cleanup, exc_info=True)
                raise

        total_docs_split += pack_docs_split
        total_cards_created += pack_cards_created
        total_docs_kept_intact += pack_intact
        upgraded_packs.append(pid)
        summary = {
            "pack_id": pid,
            "kb_id": kb_id,
            "docs_split": pack_docs_split,
            "cards_created": pack_cards_created,
            "docs_kept_intact": pack_intact,
            "target_version": CURRENT_PACK_VERSION,
        }
        details.append(summary)

        if not dry_run:
            kb_meta["legacy_doc_id_map"] = legacy_map
            kb_meta["pack_version"] = CURRENT_PACK_VERSION
            dedup_ids = list(dict.fromkeys(new_item_ids))
            installed[pid] = {
                **rec,
                "pack_version": CURRENT_PACK_VERSION,
                "item_ids": dedup_ids,
                "imported_count": len(dedup_ids),
                "upgraded_at": db.now(),
                "split_summary": summary,
            }
            with db.tx():
                kb.update_kb(kb_id, {"meta": kb_meta})
                db.set_setting(INSTALLED_SETTING_KEY, installed)

    return {
        "ok": True,
        "dry_run": bool(dry_run),
        "upgraded_packs": upgraded_packs,
        "skipped_packs": skipped_packs,
        "docs_split": total_docs_split,
        "cards_created": total_cards_created,
        "docs_kept_intact": total_docs_kept_intact,
        "details": details,
    }
