"""笔记库 AI 体检、断链纠偏、自动双链补全、噪音标签清理与结构感知目录整理深模块。

设计原则：
1. 面向千篇级真实 Obsidian 知识库，优先使用 SQLite 索引做 O(N) 扫描，零 N² 全盘重读。
2. 所有修改均为「先生成可审计提案 → 用户勾选 → 原子落库 + 统一重建索引」，绝不静默破坏已有笔记或目录结构。
3. 离线/无模型时由确定性规则提供 100% 可用结果；用户开启 `use_ai=True` 时在常量窗口内调用模型补充语义归类与跨篇关联。
"""
from __future__ import annotations

import logging
import posixpath
import re
from collections import Counter, defaultdict
from typing import Any

from .. import config, db
from ..graph import auto_link, curator, graph as g, subjects
from . import parser as P
from . import store

log = logging.getLogger("kw.vault.curator_ops")

_NORM_KEY_RE = re.compile(r"[\s_\-—·•:：,，.。()（）\[\]【】《》\"'“”‘’/\\+＋]+")
_LEAD_NUM_PREFIX_RE = re.compile(r"^(?:\d{1,3}[\-_.、\s]+|第[0-9一二三四五六七八九十]+[章节讲课篇]\s*)")
_GENERIC_AUTOLINK_TITLES: frozenset[str] = frozenset({
    "未命名", "总结", "小结", "概述", "简介", "引言", "目录", "主页", "索引", "导航", "工具",
    "参考资料", "参考文献", "附件", "草稿", "测试", "说明", "使用说明", "设计说明", "入口页",
    "readme", "index", "home", "notes", "todo",
})
_PAPER_ID_TITLE_RE = re.compile(r"^(?:19|20)\d{2}.*(?:美赛|国赛|mathorcup|mcm|icm|赛题)", re.I)
_INLINE_LINK_OR_URL_RE = re.compile(r"!?\[\[[^\[\]\n]+?\]\]|\[[^\]]+\]\([^)]+\)|`[^`]+`|[A-Za-z][A-Za-z0-9+.\-]*://\S+")
_WRAPPER_FOLDER_NAMES: frozenset[str] = frozenset({
    "知识库", "笔记库", "资料库", "我的知识库", "本地知识库", "导入笔记", "学习笔记",
    "vault", "obsidian", "notes", "knowledge", "kb",
})
_DUP_SUFFIX_RE = re.compile(r"^(.+?)\s+(\d{1,2})$")


def _norm_key(raw: str) -> str:
    s = str(raw or "").strip()
    if s.lower().endswith(".md"):
        s = s[:-3]
    return _NORM_KEY_RE.sub("", s).casefold()


def _strip_num_prefix(raw: str) -> str:
    return _LEAD_NUM_PREFIX_RE.sub("", str(raw or "").strip()).strip()


def _is_noise_tag(raw_tag: str) -> bool:
    """判断已写入笔记的标签是否为误解析噪点（十六进制色码、单字符号、正文编号引用等）。"""
    clean = str(raw_tag or "").strip().lstrip("#").strip("/")
    if not clean:
        return True
    return not P._valid_tag(clean)


def _load_active_notes_meta(scope_folder: str = "") -> list[dict[str, Any]]:
    prefix = str(scope_folder or "").strip().replace("\\", "/").strip("/")
    rows = db.q(
        "SELECT path, title, tags, aliases, frontmatter, size FROM notes ORDER BY path"
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        rel = str(r.get("path") or "")
        if not rel or store.is_isolated_path(rel):
            continue
        fm = config.loads(r.get("frontmatter"), {})
        if not isinstance(fm, dict):
            fm = {}
        if fm.get("archived"):
            continue
        if prefix and not (rel.lower() == prefix.lower() or rel.lower().startswith(prefix.lower() + "/")):
            continue
        out.append({
            "path": rel,
            "stem": posixpath.basename(rel)[:-3] if rel.lower().endswith(".md") else posixpath.basename(rel),
            "title": str(r.get("title") or "").strip() or posixpath.basename(rel).removesuffix(".md"),
            "tags": config.loads(r.get("tags"), []) or [],
            "aliases": config.loads(r.get("aliases"), []) or [],
            "frontmatter": fm,
            "size": int(r.get("size") or 0),
        })
    return out


def _build_note_lookup(all_notes: list[dict[str, Any]]) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]]]:
    by_norm: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_path: dict[str, dict[str, Any]] = {}
    for n in all_notes:
        by_path[n["path"]] = n
        keys = {
            _norm_key(n["stem"]),
            _norm_key(n["title"]),
            _norm_key(_strip_num_prefix(n["stem"])),
            _norm_key(_strip_num_prefix(n["title"])),
        }
        for al in n["aliases"]:
            if isinstance(al, str) and al.strip():
                keys.add(_norm_key(al))
        for k in keys:
            if len(k) >= 2:
                by_norm[k].append(n)
    return by_norm, by_path


def _find_broken_link_fixes(
    scope_paths: set[str],
    by_norm: dict[str, list[dict[str, Any]]],
    by_path: dict[str, dict[str, Any]],
    all_notes: list[dict[str, Any]],
    *,
    limit: int = 80,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int]:
    """扫描 note_links：区分「可自动纠偏断链」与「目标文件缺失断链」。"""
    all_links = db.q("SELECT src, target, dst_path, anchor, kind, line FROM note_links")
    stem_counts = Counter(h["stem"].casefold() for h in all_notes)
    resolved_cnt = 0
    broken_cnt = 0
    fixable: list[dict[str, Any]] = []
    seen_fix: set[tuple[str, str]] = set()
    missing_refs: dict[str, list[str]] = defaultdict(list)

    for lk in all_links:
        src = str(lk.get("src") or "")
        if src not in scope_paths:
            continue
        dst = lk.get("dst_path")
        if dst:
            resolved_cnt += 1
            continue
        broken_cnt += 1
        target = str(lk.get("target") or "").strip()
        if not target:
            continue
        # 跳过指向非 Markdown 媒体/PDF 文件的嵌入引用
        if re.search(r"\.(?:png|jpe?g|gif|webp|svg|pdf|mp4|mp3|wav|canvas)$", target, re.I):
            continue

        base_t = target.replace("\\", "/").rsplit("/", 1)[-1]
        cand_keys = [
            _norm_key(target),
            _norm_key(base_t),
            _norm_key(_strip_num_prefix(base_t)),
        ]
        matched: dict[str, Any] | None = None
        match_reason = ""
        for ck in cand_keys:
            if not ck:
                continue
            hits = by_norm.get(ck) or []
            # 排除自引用
            hits = [h for h in hits if h["path"] != src]
            if len(hits) == 1:
                matched = hits[0]
                match_reason = "精确归一匹配（路径/前缀/标点差异）"
                break
            if len(hits) > 1:
                # 优先同顶级目录
                src_top = src.split("/", 1)[0] if "/" in src else ""
                same_top = [h for h in hits if (h["path"].split("/", 1)[0] if "/" in h["path"] else "") == src_top]
                if len(same_top) == 1:
                    matched = same_top[0]
                    match_reason = "同目录唯一匹配"
                    break

        if matched is not None:
            # 若全库存在同名不同目录的笔记，改写为无 .md 后缀的相对路径以确保 _Resolver 100% 唯一解析
            same_stem_cnt = stem_counts.get(matched["stem"].casefold(), 0)
            cand_target = matched["path"][:-3] if (same_stem_cnt > 1 and matched["path"].lower().endswith(".md")) else matched["stem"]
            if cand_target.strip().casefold() == target.strip().casefold():
                if src not in missing_refs[target]:
                    missing_refs[target].append(src)
                continue
            sig = (src, target.casefold())
            if sig not in seen_fix and len(fixable) < limit:
                seen_fix.add(sig)
                src_note = by_path.get(src) or {}
                fixable.append({
                    "op": "fix_broken_link",
                    "src": src,
                    "src_title": src_note.get("title") or src,
                    "old_target": target,
                    "suggested_target": cand_target,
                    "dst_path": matched["path"],
                    "line": int(lk.get("line") or 1),
                    "reason": match_reason,
                })
        else:
            if src not in missing_refs[target]:
                missing_refs[target].append(src)

    missing_targets = [
        {
            "target": tgt,
            "ref_count": len(srcs),
            "sample_sources": srcs[:3],
        }
        for tgt, srcs in sorted(missing_refs.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:30]
    ]
    return fixable, missing_targets, resolved_cnt, broken_cnt


def _find_autolink_mentions(
    scope_notes: list[dict[str, Any]],
    all_notes: list[dict[str, Any]],
    *,
    limit: int = 60,
) -> list[dict[str, Any]]:
    """跨全库扫描高置信度「未链接提及」（仅匹配正文自然段中的概念/枢纽笔记标题，跳过代码/链接/标题行）。"""
    # 筛选高质量目标标题：排除泛词、过短词与竞赛年份论文编号
    target_pool: list[tuple[str, dict[str, Any]]] = []
    seen_t: set[str] = set()
    for n in all_notes:
        name = n["stem"].strip()
        if len(name) < 3 or len(name) > 28:
            continue
        low = name.casefold()
        if low in _GENERIC_AUTOLINK_TITLES or low in seen_t:
            continue
        if _PAPER_ID_TITLE_RE.match(name) or re.match(r"^\d{2}[\-_]", name):
            continue
        if re.fullmatch(r"[0-9A-Za-z_\-]{1,3}", name):
            continue
        seen_t.add(low)
        target_pool.append((name, n))

    if not target_pool:
        return []
    # 长词优先，避免短词抢匹配（如「相关性热力图」优先于「热力图」）
    target_pool.sort(key=lambda x: (-len(x[0]), x[0]))
    target_pool = target_pool[:240]
    by_lower = {nm.casefold(): (nm, meta) for nm, meta in target_pool}
    pat = re.compile("|".join(re.escape(nm) for nm, _ in target_pool), re.I)

    # 已有出链映射，避免重复链接已引用的目标
    existing_out: dict[str, set[str]] = defaultdict(set)
    for r in db.q("SELECT src, dst_path, target FROM note_links"):
        s = str(r.get("src") or "")
        if r.get("dst_path"):
            existing_out[s].add(str(r["dst_path"]).casefold())
        if r.get("target"):
            existing_out[s].add(str(r["target"]).casefold())

    suggestions: list[dict[str, Any]] = []
    # 优先用 SQLite notes_fts 已索引的正文做内存预筛，仅在命中候选词时再按行精确掩码定位，零冗余磁盘全读
    fts_bodies = {str(r["path"]): str(r.get("body") or "") for r in db.q("SELECT path, body FROM notes_fts")}
    scan_notes = [n for n in scope_notes if 60 <= n["size"] <= 80_000][:160]
    for n in scan_notes:
        if len(suggestions) >= limit:
            break
        rel = n["path"]
        cached_body = fts_bodies.get(rel)
        if cached_body is not None and not pat.search(cached_body):
            continue
        try:
            full_text = store._abs(rel).read_bytes()
            text, _enc = store.decode_markdown_bytes(full_text)
        except OSError:
            continue
        if cached_body is None and not pat.search(text):
            continue

        per_note_hits = 0
        already_linked = existing_out.get(rel, set())
        seen_dst_in_note: set[str] = set()
        for lineno, _off, masked, raw in P.content_lines(text):
            if per_note_hits >= 3 or len(suggestions) >= limit:
                break
            stripped = raw.strip()
            if not stripped or stripped.startswith(("#", "|", "---", "```", "~~~")):
                continue
            # 屏蔽已有双链、Markdown 链接、行内代码与 URL
            probe = _INLINE_LINK_OR_URL_RE.sub(lambda m: " " * len(m.group(0)), masked)
            for m in pat.finditer(probe):
                hit_key = m.group(0).casefold()
                entry = by_lower.get(hit_key)
                if not entry:
                    continue
                canon_name, dst_meta = entry
                dst_path = dst_meta["path"]
                if dst_path == rel:
                    continue
                if dst_path.casefold() in already_linked or canon_name.casefold() in already_linked:
                    continue
                if dst_path in seen_dst_in_note:
                    continue
                # 纯英文词要求左右单词边界，避免子串误伤
                if canon_name.isascii():
                    s_i, e_i = m.start(), m.end()
                    left_ok = s_i == 0 or not probe[s_i - 1].isalnum()
                    right_ok = e_i == len(probe) or not probe[e_i].isalnum()
                    if not (left_ok and right_ok):
                        continue
                seen_dst_in_note.add(dst_path)
                per_note_hits += 1
                suggestions.append({
                    "op": "insert_wikilink",
                    "src": rel,
                    "src_title": n["title"],
                    "dst_path": dst_path,
                    "target_title": canon_name,
                    "line": lineno,
                    "context": stripped[:140],
                    "reason": f"正文提及「{canon_name}」但尚未建立 [[双链]]",
                })
                if per_note_hits >= 3 or len(suggestions) >= limit:
                    break
    return suggestions


def _find_untagged_hub_concepts(
    scope_notes: list[dict[str, Any]],
    *,
    limit: int = 40,
) -> list[dict[str, Any]]:
    """找出被 >=2 篇笔记 [[双链]] 引用、但尚未挂知识 #Tag 入知识网的核心概念/枢纽页。"""
    in_deg_rows = db.q(
        "SELECT dst_path, COUNT(DISTINCT src) AS refs FROM note_links "
        "WHERE dst_path IS NOT NULL GROUP BY dst_path HAVING refs >= 2"
    )
    in_deg = {str(r["dst_path"]): int(r["refs"] or 0) for r in in_deg_rows}
    out: list[dict[str, Any]] = []
    for n in scope_notes:
        refs = in_deg.get(n["path"], 0)
        if refs < 2:
            continue
        if _PAPER_ID_TITLE_RE.match(n["stem"]) or re.match(r"^\d{2}[\-_]", n["stem"]):
            continue
        if n["stem"].casefold() in _GENERIC_AUTOLINK_TITLES:
            continue
        fm = n["frontmatter"]
        folder_subj = n["path"].split("/", 1)[0] if "/" in n["path"] else ""
        fb_subj = subjects.normalize_subject(str(fm.get("subject") or ""), n["title"], note_path=n["path"]) or ""
        valid_k_tags = [
            auto_link.parse_knowledge_tag(str(tg), fallback_subject=fb_subj or folder_subj or None)
            for tg in n["tags"]
        ]
        if any(valid_k_tags):
            continue
        clean_name = _strip_num_prefix(n["stem"]) or n["title"]
        # 清洗为合法 Obsidian 标签段（剔除空格、括号、冒号等），避免写入后被解析器丢弃导致反复报未打标
        safe_leaf = re.sub(r"[\s()（）\[\]【】:：,，。;；\"'<>?!？！]+", "-", clean_name).strip("-_/")
        if len(safe_leaf) < 2 or len(safe_leaf) > 36 or auto_link.is_meta_tag(safe_leaf):
            continue
        rec_tag = f"{fb_subj}/{safe_leaf}" if fb_subj else safe_leaf
        if not P._valid_tag(rec_tag) or not auto_link.parse_knowledge_tag(rec_tag, fallback_subject=fb_subj or folder_subj or None):
            continue
        out.append({
            "op": "promote_tag",
            "path": n["path"],
            "title": n["title"],
            "refs": refs,
            "suggested_tag": rec_tag,
            "subject": fb_subj,
            "reason": f"被 {refs} 篇笔记引用，补标后可织入知识网",
        })
    out.sort(key=lambda x: (-x["refs"], x["title"]))
    return out[:limit]


def _find_folder_hygiene_ops(
    all_notes: list[dict[str, Any]],
    *,
    scope_folder: str = "",
    limit: int = 40,
) -> list[dict[str, Any]]:
    """发现真实目录结构问题：空文件夹清理、导入产生的冗余外层包装目录（如 学习笔记/知识库/建模知识库）展平、完全同内容重复副本去重。"""
    ops: list[dict[str, Any]] = []
    prefix_low = str(scope_folder or "").strip().replace("\\", "/").strip("/").lower()
    folders = store.list_folders()
    root = store.vault_root()

    # 统计每个目录及其子树的直接/总笔记数与子目录
    direct_notes: dict[str, int] = Counter()
    subtree_notes: dict[str, int] = Counter()
    direct_children: dict[str, set[str]] = defaultdict(set)
    for f in folders:
        segs = f.split("/")
        for i in range(len(segs) - 1):
            parent = "/".join(segs[: i + 1])
            child = "/".join(segs[: i + 2])
            direct_children[parent].add(child)
    for n in all_notes:
        p = n["path"]
        if "/" not in p:
            continue
        cur = posixpath.dirname(p)
        direct_notes[cur] += 1
        segs = cur.split("/")
        for i in range(len(segs)):
            subtree_notes["/".join(segs[: i + 1])] += 1

    # 1) 空文件夹检测（仅匹配真正零笔记、零画布、零非隐藏文件的空树叶/空子树，优先顶层空目录）
    empty_roots: list[str] = []
    for f in sorted(folders, key=lambda x: (x.count("/"), x)):
        if prefix_low and not (f.lower() == prefix_low or f.lower().startswith(prefix_low + "/")):
            continue
        if subtree_notes.get(f, 0) > 0:
            continue
        if any(f.lower().startswith(er.lower() + "/") for er in empty_roots):
            continue
        full_d = root / f
        if not full_d.exists() or not full_d.is_dir():
            continue
        has_any_real_file = False
        for _dp, _dns, fns in store.os.walk(full_d, followlinks=False):
            if any(not fn.startswith(".") for fn in fns):
                has_any_real_file = True
                break
        if has_any_real_file:
            continue
        empty_roots.append(f)
        ops.append({
            "op": "delete_empty_folder",
            "folder": f,
            "reason": "该目录下没有任何笔记或附件，清理可保持目录树整洁",
        })
        if len(ops) >= limit:
            return ops

    # 2) 冗余外层包装目录检测（例如 知识库/建模知识库 或 学习笔记/知识库/建模知识库）
    top_folders_ci = {f.split("/", 1)[0].casefold() for f in folders}
    for f in sorted(folders, key=lambda x: (x.count("/"), x)):
        if prefix_low and not (f.lower() == prefix_low or f.lower().startswith(prefix_low + "/")):
            continue
        if direct_notes.get(f, 0) > 0:
            continue
        kids = sorted(direct_children.get(f, ()))
        if not kids:
            continue
        seg_name = f.rsplit("/", 1)[-1].strip().casefold()
        is_wrapper_name = seg_name in _WRAPPER_FOLDER_NAMES
        if not is_wrapper_name:
            continue
        parent_of_f = posixpath.dirname(f) if "/" in f else ""
        # 仅当包装层下面都是子文件夹（如 知识库/建模知识库 + 知识库/可视化知识库）时提议向上提级展平
        for kid in kids:
            kid_leaf = kid.rsplit("/", 1)[-1]
            if subtree_notes.get(kid, 0) == 0:
                continue
            target_dir = f"{parent_of_f}/{kid_leaf}" if parent_of_f else kid_leaf
            if target_dir.casefold() == kid.casefold():
                continue
            note_cnt = subtree_notes.get(kid, 0)
            merge_hint = "并合并到已有同名目录" if (not parent_of_f and kid_leaf.casefold() in top_folders_ci and target_dir.casefold() != kid.casefold()) else "去除多余外层嵌套"
            ops.append({
                "op": "unwrap_folder",
                "src_folder": kid,
                "target_folder": target_dir,
                "wrapper_folder": f,
                "note_count": note_cnt,
                "reason": f"检测到导入外层包装目录「{f}/」，将「{kid_leaf}」({note_cnt} 篇) 提级至「{target_dir}」（{merge_hint}，双链自动同步）",
            })
            if len(ops) >= limit:
                return ops

    # 3) 重复导入产生的完全同内容副本（按 notes.hash 精确比对，仅清理可恢复进回收站）
    hash_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in db.q("SELECT path, title, hash, size FROM notes WHERE size >= 30"):
        rel = str(r.get("path") or "")
        h = str(r.get("hash") or "")
        if not rel or not h or store.is_isolated_path(rel):
            continue
        if prefix_low and not (rel.lower() == prefix_low or rel.lower().startswith(prefix_low + "/")):
            continue
        hash_groups[h].append({
            "path": rel,
            "stem": posixpath.basename(rel).removesuffix(".md"),
            "title": str(r.get("title") or "").strip() or posixpath.basename(rel).removesuffix(".md"),
            "size": int(r.get("size") or 0),
        })

    for _h, grp in hash_groups.items():
        if len(grp) < 2:
            continue
        # 优先保留：无 " 1" 编号后缀、目录层级更浅、路径更短者
        def _keep_rank(item: dict[str, Any]) -> tuple[int, int, int, str]:
            has_dup_num = 1 if _DUP_SUFFIX_RE.match(item["stem"]) else 0
            in_wrapper = 1 if any(seg.casefold() in _WRAPPER_FOLDER_NAMES for seg in item["path"].split("/")[:-1]) else 0
            return (has_dup_num, in_wrapper, item["path"].count("/"), item["path"])

        ordered = sorted(grp, key=_keep_rank)
        keeper = ordered[0]
        for dup in ordered[1:]:
            ops.append({
                "op": "dedup_note",
                "drop_path": dup["path"],
                "keep_path": keeper["path"],
                "title": dup["title"],
                "reason": f"与「{keeper['path']}」正文逐字节完全一致（疑似重复导入副本），移入回收站可随时恢复",
            })
            if len(ops) >= limit:
                return ops

    return ops


async def audit_vault(
    *,
    use_ai: bool = False,
    scope_folder: str = "",
    limit: int = 80,
) -> dict[str, Any]:
    """执行全库（或指定文件夹）体检：断链纠偏、未链接提及、噪音标签、缺学科补齐、高被引概念入图与目录整理。"""
    all_notes = _load_active_notes_meta("")
    scope_notes = _load_active_notes_meta(scope_folder) if scope_folder else all_notes
    scope_paths = {n["path"] for n in scope_notes}
    by_norm, by_path = _build_note_lookup(all_notes)

    fixable_broken, missing_targets, resolved_cnt, broken_cnt = _find_broken_link_fixes(
        scope_paths, by_norm, by_path, all_notes, limit=limit
    )

    noise_tags: list[dict[str, Any]] = []
    noise_tags_total = 0
    missing_subjects: list[dict[str, Any]] = []
    missing_subject_total = 0
    missing_subject_by_subj: Counter[str] = Counter()
    stub_notes: list[dict[str, Any]] = []

    for n in scope_notes:
        bad = [str(t) for t in n["tags"] if _is_noise_tag(str(t))]
        if bad:
            noise_tags_total += 1
            if len(noise_tags) < limit:
                noise_tags.append({
                    "op": "clean_noise_tags",
                    "path": n["path"],
                    "title": n["title"],
                    "bad_tags": bad,
                    "reason": f"移除噪点标签 {', '.join('#' + b for b in bad[:4])}",
                })
        fm = n["frontmatter"]
        raw_subj = str(fm.get("subject") or "").strip()
        if not raw_subj:
            inferred = subjects.normalize_subject("", n["title"], note_path=n["path"])
            if inferred:
                missing_subject_total += 1
                missing_subject_by_subj[inferred] += 1
                if len(missing_subjects) < limit:
                    missing_subjects.append({
                        "op": "set_subject",
                        "path": n["path"],
                        "title": n["title"],
                        "suggested_subject": inferred,
                        "reason": f"归属至「{inferred}」",
                    })
        if n["size"] <= 40 and len(stub_notes) < 30:
            stub_notes.append({
                "path": n["path"],
                "title": n["title"],
                "bytes": n["size"],
            })

    unlinked_mentions = _find_autolink_mentions(scope_notes, all_notes, limit=min(60, limit))
    hub_tag_candidates = _find_untagged_hub_concepts(scope_notes, limit=min(40, limit))
    org_items = store.suggest_organization(only_root=False)
    if scope_folder:
        org_items = [it for it in org_items if it["path"] in scope_paths]
    loose_org = [it for it in org_items if it["changed"]]
    folder_ops = _find_folder_hygiene_ops(all_notes, scope_folder=scope_folder, limit=min(50, limit))

    ai_graph_ops: list[dict[str, Any]] = []
    ai_used = False
    ai_model_used = ""
    ai_error = ""
    if use_ai:
        import asyncio
        from ..providers.registry import llm_for
        ai_llm = llm_for("summarize")
        ai_model_used = str((ai_llm.model or {}).get("name") or (ai_llm.model or {}).get("model") or "")
        ai_errs: list[str] = []

        async def _task_ai_broken_links() -> list[dict[str, Any]]:
            if not missing_targets:
                return []
            unresolved_batch: list[dict[str, Any]] = []
            valid_stems_map: dict[str, dict[str, Any]] = {}
            for mt in missing_targets[:18]:
                t_raw = str(mt.get("target") or "").strip()
                t_norm = _norm_key(t_raw)
                if len(t_norm) < 2:
                    continue
                src_sample = (mt.get("sample_sources") or [""])[0]
                src_dir = posixpath.dirname(src_sample) if "/" in src_sample else ""
                cands: list[tuple[int, dict[str, Any]]] = []
                for n in all_notes:
                    st_norm = _norm_key(n["stem"])
                    score = 0
                    if st_norm.startswith(t_norm) or t_norm in st_norm:
                        score += 6
                    elif any(tok in st_norm for tok in re.findall(r"[\u4e00-\u9fff]{2,}|[a-z0-9]{3,}", t_norm)):
                        score += 2
                    if src_dir and n["path"].startswith(src_dir + "/"):
                        score += 3
                    if score >= 3:
                        cands.append((score, n))
                cands.sort(key=lambda x: (-x[0], len(x[1]["stem"])))
                top_cands = [n for _, n in cands[:6]]
                if not top_cands:
                    continue
                for n in top_cands:
                    valid_stems_map[n["stem"].casefold()] = n
                unresolved_batch.append({
                    "target": t_raw,
                    "sample_sources": mt.get("sample_sources") or [],
                    "candidates": [{"stem": n["stem"], "path": n["path"]} for n in top_cands],
                })
            if not unresolved_batch:
                return []
            lines_txt = "\n".join(
                f"- 断链 [[{it['target']}]]（来源：{it['sample_sources'][0] if it['sample_sources'] else ''}）候选："
                + " | ".join(f"{c['stem']} ({c['path']})" for c in it["candidates"])
                for it in unresolved_batch
            )
            prompt_fix = (
                "你是 Obsidian 知识库断链纠错助手。以下是未解析的 [[断链]] 及其在库内检索到的候选笔记。\n"
                "请仅在语义与来源目录高度确定时，把断链映射到唯一正确的候选笔记 stem（不能把握的直接跳过，绝不编造不存在的名字）：\n"
                f"{lines_txt}\n\n"
                '严格输出 JSON：{"matches": [{"old_target": "原断链文本", "matched_stem": "候选中的精确stem", "reason": "简短理由"}]}'
            )
            parsed_fix = await ai_llm.json(prompt_fix, purpose="extract", default=None, max_tokens=700)
            out_fixes: list[dict[str, Any]] = []
            if isinstance(parsed_fix, dict) and isinstance(parsed_fix.get("matches"), list):
                by_old = {it["target"].casefold(): it for it in unresolved_batch}
                seen_fix_ai = {(f["src"], f["old_target"].casefold()) for f in fixable_broken}
                for m_item in parsed_fix["matches"]:
                    if not isinstance(m_item, dict):
                        continue
                    old_t = str(m_item.get("old_target") or "").strip()
                    m_stem = str(m_item.get("matched_stem") or "").strip()
                    orig_entry = by_old.get(old_t.casefold())
                    real_note = valid_stems_map.get(m_stem.casefold())
                    if not orig_entry or not real_note:
                        continue
                    for src_p in orig_entry["sample_sources"]:
                        sig = (src_p, old_t.casefold())
                        if sig in seen_fix_ai or src_p == real_note["path"]:
                            continue
                        seen_fix_ai.add(sig)
                        src_meta = by_path.get(src_p) or {}
                        out_fixes.append({
                            "op": "fix_broken_link",
                            "src": src_p,
                            "src_title": src_meta.get("title") or src_p,
                            "old_target": orig_entry["target"],
                            "suggested_target": real_note["stem"],
                            "dst_path": real_note["path"],
                            "line": 1,
                            "reason": f"AI 语义纠偏：{str(m_item.get('reason') or '匹配同名全称笔记').strip()[:48]}",
                        })
            return out_fixes

        async def _task_ai_loose_org() -> list[dict[str, Any]]:
            existing_folders = store.list_folders()
            if not loose_org or not existing_folders:
                return []
            sample_loose = loose_org[:18]
            folder_list_txt = ", ".join(existing_folders[:28])
            notes_txt = "\n".join(
                f"- path={it['path']} | title={it['title']} | current={it['current_folder']}"
                for it in sample_loose
            )
            prompt = (
                f"你是笔记库目录整理助手。当前笔记库已有目录体系：{folder_list_txt}\n"
                f"以下散乱笔记待归档：\n{notes_txt}\n\n"
                "请优先归入最贴切的已有目录（不要拆散已有的编号/多级目录），输出 JSON："
                '{"moves": [{"path": "...", "target_folder": "...", "reason": "简短理由"}]}'
            )
            parsed = await ai_llm.json(prompt, purpose="extract", default=None, max_tokens=500)
            if isinstance(parsed, dict) and isinstance(parsed.get("moves"), list):
                return [x for x in parsed["moves"] if isinstance(x, dict)]
            return []

        async def _task_ai_isolated_links() -> list[dict[str, Any]]:
            all_c = [c for c in g.list_concepts() if c.get("kind") != "idea"]
            linked_ids = {
                str(r["src"]) for r in db.q("SELECT src FROM concept_links WHERE valid_to IS NULL")
            } | {
                str(r["dst"]) for r in db.q("SELECT dst FROM concept_links WHERE valid_to IS NULL")
            }
            iso_nodes = [c for c in all_c if c["id"] not in linked_ids and c.get("source_origin") != "tag_group"]
            if len(iso_nodes) < 3:
                return []
            subj_counts = Counter(str(c.get("subject") or "通用") for c in iso_nodes)
            top_subj = subj_counts.most_common(1)[0][0]
            win_iso = [c for c in iso_nodes if str(c.get("subject") or "通用") == top_subj][:20]
            if len(win_iso) < 3:
                return []
            iso_txt = "\n".join(
                f"- id={c['id']} | name={c['name']} | summary={(c.get('summary') or '')[:55]}"
                for c in win_iso
            )
            prompt_iso = (
                f"你是知识图谱自动连边专家。以下是学科「{top_subj}」中尚未建立关联的 {len(win_iso)} 个孤立概念：\n"
                f"{iso_txt}\n\n"
                "请从中提炼 4–8 条最准确、最有学习指导意义的有向关系（严禁制造 prereq 环路，id 必须逐字取自上方列表）：\n"
                "- prereq：前者是后者的前置基础\n"
                "- extend：后者是前者的进阶/细分拓展\n"
                "- contrast：易混对比\n"
                "- apply：方法应用于场景\n"
                '严格输出 JSON：{"ops": [{"op": "add_link", "src_id": "...", "dst_id": "...", "type": "prereq|extend|contrast|apply", "reason": "简短理由"}]}'
            )
            parsed_iso = await ai_llm.json(prompt_iso, purpose="extract", default=None, max_tokens=700)
            if isinstance(parsed_iso, dict) and isinstance(parsed_iso.get("ops"), list):
                acc_iso, _rej_iso = curator.validate_graph_ops(parsed_iso["ops"][:10])
                return acc_iso
            return []

        r_fix, r_org, r_cur, r_iso = await asyncio.gather(
            _task_ai_broken_links(),
            _task_ai_loose_org(),
            curator.curate_dirty_communities(stage_to_drafts=False),
            _task_ai_isolated_links(),
            return_exceptions=True,
        )
        if isinstance(r_fix, Exception):
            ai_errs.append(str(r_fix)[:120])
        elif r_fix:
            fixable_broken.extend(r_fix)
            ai_used = True

        if isinstance(r_org, Exception):
            ai_errs.append(str(r_org)[:120])
        elif r_org:
            by_p = {it["path"]: it for it in org_items}
            for mv in r_org:
                p = str(mv.get("path") or "").strip()
                tf = str(mv.get("target_folder") or "").strip()
                if p in by_p and tf:
                    by_p[p]["suggested_folder"] = tf
                    by_p[p]["changed"] = (by_p[p]["current_folder"] != tf)
                    by_p[p]["reason"] = f"AI 推荐：{str(mv.get('reason') or '按语义归类').strip()[:48]}"
                    ai_used = True
            loose_org = [it for it in org_items if it["changed"]]

        if isinstance(r_cur, Exception):
            ai_errs.append(str(r_cur)[:120])
        elif isinstance(r_cur, dict) and r_cur.get("ops"):
            ai_graph_ops.extend(r_cur["ops"])
            ai_used = True

        if isinstance(r_iso, Exception):
            ai_errs.append(str(r_iso)[:120])
        elif r_iso:
            ai_graph_ops.extend(r_iso)
            ai_used = True

        if not ai_used and ai_errs:
            ai_error = ai_errs[0]

    health = curator.graph_health()
    return {
        "ok": True,
        "scope_folder": scope_folder,
        "ai_used": ai_used,
        "ai_model": ai_model_used,
        "ai_error": ai_error,
        "summary": {
            "total_notes": len(scope_notes),
            "resolved_links": resolved_cnt,
            "broken_links": broken_cnt,
            "fixable_broken_count": len(fixable_broken),
            "missing_targets_count": len(missing_targets),
            "unlinked_mentions_count": len(unlinked_mentions),
            "hub_tag_count": len(hub_tag_candidates),
            "noise_tags_count": noise_tags_total,
            "missing_subject_count": missing_subject_total,
            "missing_subject_by_subj": dict(missing_subject_by_subj.most_common(8)),
            "stub_notes_count": len(stub_notes),
            "organize_changed_count": len(loose_org) + len(folder_ops),
            "folder_hygiene_count": len(folder_ops),
            "graph_health_score": int(health.get("score") or 0),
            "isolated_concepts_count": int(health.get("isolated_count") or 0),
        },
        "broken_links": {
            "fixable": fixable_broken,
            "missing_targets": missing_targets,
        },
        "corrections": {
            "noise_tags": noise_tags,
            "missing_subjects": missing_subjects,
            "stub_notes": stub_notes,
        },
        "auto_links": {
            "unlinked_mentions": unlinked_mentions,
            "hub_tag_candidates": hub_tag_candidates,
            "graph_ops": ai_graph_ops,
        },
        "organize": {
            "items": org_items,
            "changed_count": len(loose_org) + len(folder_ops),
            "folder_ops": folder_ops,
            "folders": store.list_folders(),
        },
    }


def _rewrite_broken_target_in_text(text: str, old_target: str, new_target: str) -> tuple[str, int]:
    """在正文与 frontmatter 中安全改写 [[old_target#anchor|alias]] -> [[new_target#anchor|alias]]（跳过代码块）。"""
    old_low = old_target.strip().casefold()
    out_lines: list[str] = []
    replaced = 0
    fence_char = ""
    fence_len = 0

    def _repl(m: re.Match[str]) -> str:
        nonlocal replaced
        bang = m.group(1)
        inner = m.group(2)
        tgt, anchor, alias, _ts, _te = P.split_link_inner(inner)
        if tgt.strip().casefold() != old_low:
            return m.group(0)
        replaced += 1
        rebuilt = new_target
        if anchor:
            rebuilt += f"#{anchor}"
        if alias:
            rebuilt += f"|{alias}"
        return f"{bang}[[{rebuilt}]]"

    for ln in text.replace("\r\n", "\n").split("\n"):
        fm = P._FENCE_RE.match(ln)
        if fm:
            marker = fm.group(2)
            if not fence_char:
                fence_char, fence_len = marker[0], len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len:
                fence_char, fence_len = "", 0
            out_lines.append(ln)
            continue
        if fence_char:
            out_lines.append(ln)
            continue
        out_lines.append(P._LINK_RE.sub(_repl, ln))
    return "\n".join(out_lines), replaced


def _insert_wikilink_once(text: str, target_title: str, preferred_line: int = 0) -> tuple[str, bool]:
    """在安全正文段中为首次出现的 target_title 包裹 [[target_title]]（严格跳过 frontmatter/代码块/行内代码/URL/已有链接/标题行）。"""
    lines = text.replace("\r\n", "\n").split("\n")
    _yaml, _body, body_start_idx = P.split_frontmatter(text)
    pat = re.compile(re.escape(target_title), re.I)

    def _try_line(idx: int) -> bool:
        raw = lines[idx]
        stripped = raw.strip()
        if not stripped or stripped.startswith(("#", "|", "---", "```", "~~~")):
            return False
        # 屏蔽行内代码、URL 与已有链接
        blocked: list[tuple[int, int]] = [(m.start(), m.end()) for m in _INLINE_LINK_OR_URL_RE.finditer(raw)]
        for m in pat.finditer(raw):
            s_i, e_i = m.start(), m.end()
            if any(not (e_i <= bs or s_i >= be) for bs, be in blocked):
                continue
            if target_title.isascii():
                if (s_i > 0 and raw[s_i - 1].isalnum()) or (e_i < len(raw) and raw[e_i].isalnum()):
                    continue
            matched_str = raw[s_i:e_i]
            link_str = f"[[{target_title}]]" if matched_str == target_title else f"[[{target_title}|{matched_str}]]"
            lines[idx] = raw[:s_i] + link_str + raw[e_i:]
            return True
        return False

    # 计算不在代码块内的合法正文行集合
    in_fence = False
    fence_char = ""
    fence_len = 0
    valid_idxs: list[int] = []
    for idx in range(body_start_idx, len(lines)):
        fm = P._FENCE_RE.match(lines[idx])
        if fm:
            mk = fm.group(2)
            if not in_fence:
                in_fence, fence_char, fence_len = True, mk[0], len(mk)
            elif mk[0] == fence_char and len(mk) >= fence_len:
                in_fence, fence_char, fence_len = False, "", 0
            continue
        if not in_fence:
            valid_idxs.append(idx)

    pref_idx = preferred_line - 1
    if pref_idx in valid_idxs and _try_line(pref_idx):
        return "\n".join(lines), True
    for idx in valid_idxs:
        if _try_line(idx):
            return "\n".join(lines), True
    return text, False


async def apply_vault_curation(
    ops: list[dict[str, Any]],
    *,
    sync_graph: bool = True,
) -> dict[str, Any]:
    """原子执行用户确认的体检纠错、自动双链、噪音清理、学科补齐与目录整理操作。"""
    applied: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    graph_patch_ops: list[dict[str, Any]] = []
    need_relink = False
    need_graph_sync = False

    # 若同一批次同时包含 unwrap_folder 与 dedup_note，记录目录改名映射以便后续路径自动跟随
    folder_remaps: list[tuple[str, str]] = []

    def _remap_path(p: str) -> str:
        cur = str(p or "").strip()
        for old_f, new_f in folder_remaps:
            pref = old_f.rstrip("/") + "/"
            if cur.lower().startswith(pref.lower()):
                cur = new_f.rstrip("/") + "/" + cur[len(pref):]
        return cur

    # 按文件聚合写操作，避免同一文件被反复重读重写
    for op in ops or []:
        if not isinstance(op, dict):
            continue
        kind = str(op.get("op") or "").strip().lower()
        try:
            if kind == "fix_broken_link":
                src = str(op.get("src") or "").strip()
                old_t = str(op.get("old_target") or "").strip()
                new_t = str(op.get("suggested_target") or "").strip()
                note = store.read_note(src) if src else None
                if not note or not old_t or not new_t:
                    skipped.append({"op": kind, "src": src, "reason": "invalid_params"})
                    continue
                new_text, cnt = _rewrite_broken_target_in_text(note["content"], old_t, new_t)
                if cnt > 0 and new_text != note["content"]:
                    store.write_note(note["path"], new_text, origin=note.get("origin") or "user", relink=False)
                    need_relink = True
                    applied.append({"op": kind, "path": note["path"], "replaced": cnt, "old_target": old_t, "new_target": new_t})
                else:
                    skipped.append({"op": kind, "src": src, "reason": "no_match"})

            elif kind == "insert_wikilink":
                src = str(op.get("src") or "").strip()
                target_title = str(op.get("target_title") or "").strip()
                pref_line = int(op.get("line") or 0)
                note = store.read_note(src) if src else None
                if not note or not target_title:
                    skipped.append({"op": kind, "src": src, "reason": "invalid_params"})
                    continue
                new_text, ok = _insert_wikilink_once(note["content"], target_title, preferred_line=pref_line)
                if ok and new_text != note["content"]:
                    store.write_note(note["path"], new_text, origin=note.get("origin") or "user", relink=False)
                    need_relink = True
                    need_graph_sync = True
                    applied.append({"op": kind, "path": note["path"], "target_title": target_title})
                else:
                    skipped.append({"op": kind, "src": src, "reason": "already_linked_or_missing"})

            elif kind == "clean_noise_tags":
                path = str(op.get("path") or "").strip()
                bad_tags = {str(x).strip().lstrip("#").casefold() for x in (op.get("bad_tags") or []) if str(x).strip()}
                note = store.read_note(path) if path else None
                if not note:
                    skipped.append({"op": kind, "path": path, "reason": "note_not_found"})
                    continue
                fm = dict(note.get("frontmatter") or {})
                changed = False
                if "tags" in fm:
                    raw_t = fm.get("tags")
                    if isinstance(raw_t, list):
                        t_list = raw_t
                    elif isinstance(raw_t, str):
                        t_list = [x for x in re.split(r"[\s,，]+", raw_t.strip()) if x]
                    else:
                        t_list = []
                    kept = [t for t in t_list if str(t).strip().lstrip("#").casefold() not in bad_tags and not _is_noise_tag(str(t))]
                    if len(kept) != len(t_list):
                        fm["tags"] = kept
                        changed = True
                # 无论 frontmatter 是否变动，重新解析并重索引即可洗掉旧版误解析的正文噪点标签（如 #FFFFFF / #Š）
                if changed:
                    store.write_note(note["path"], frontmatter=fm, body=note["body"], origin=note.get("origin") or "user", relink=False)
                else:
                    store._index_file(note["path"], origin=note.get("origin") or "user")
                need_relink = True
                need_graph_sync = True
                applied.append({"op": kind, "path": note["path"], "cleaned": sorted(bad_tags)})

            elif kind == "batch_clean_noise_tags":
                scope_f = str(op.get("scope_folder") or "").strip()
                batch_cnt = 0
                for n_meta in _load_active_notes_meta(scope_f):
                    bad = [str(t) for t in n_meta["tags"] if _is_noise_tag(str(t))]
                    if not bad:
                        continue
                    note = store.read_note(n_meta["path"])
                    if not note:
                        continue
                    fm = dict(note.get("frontmatter") or {})
                    changed = False
                    if "tags" in fm:
                        raw_t = fm.get("tags")
                        t_list = raw_t if isinstance(raw_t, list) else ([x for x in re.split(r"[\s,，]+", raw_t.strip()) if x] if isinstance(raw_t, str) else [])
                        kept = [t for t in t_list if not _is_noise_tag(str(t))]
                        if len(kept) != len(t_list):
                            fm["tags"] = kept
                            changed = True
                    if changed:
                        store.write_note(note["path"], frontmatter=fm, body=note["body"], origin=note.get("origin") or "user", relink=False)
                    else:
                        store._index_file(note["path"], origin=note.get("origin") or "user")
                    batch_cnt += 1
                if batch_cnt > 0:
                    need_relink = True
                    need_graph_sync = True
                    applied.append({"op": kind, "count": batch_cnt})
                else:
                    skipped.append({"op": kind, "reason": "nothing_to_clean"})

            elif kind == "set_subject":
                path = str(op.get("path") or "").strip()
                subj = str(op.get("suggested_subject") or op.get("subject") or "").strip()
                note = store.read_note(path) if path else None
                if not note or not subj:
                    skipped.append({"op": kind, "path": path, "reason": "invalid_params"})
                    continue
                fm = dict(note.get("frontmatter") or {})
                fm["subject"] = subj
                store.write_note(note["path"], frontmatter=fm, body=note["body"], origin=note.get("origin") or "user", relink=False)
                need_relink = True
                need_graph_sync = True
                applied.append({"op": kind, "path": note["path"], "subject": subj})

            elif kind == "batch_set_subject":
                scope_f = str(op.get("scope_folder") or "").strip()
                batch_cnt = 0
                for n_meta in _load_active_notes_meta(scope_f):
                    if str(n_meta["frontmatter"].get("subject") or "").strip():
                        continue
                    inferred = subjects.normalize_subject("", n_meta["title"], note_path=n_meta["path"])
                    if not inferred:
                        continue
                    note = store.read_note(n_meta["path"])
                    if not note:
                        continue
                    fm = dict(note.get("frontmatter") or {})
                    if str(fm.get("subject") or "").strip():
                        continue
                    fm["subject"] = inferred
                    store.write_note(note["path"], frontmatter=fm, body=note["body"], origin=note.get("origin") or "user", relink=False)
                    batch_cnt += 1
                if batch_cnt > 0:
                    need_relink = True
                    need_graph_sync = True
                    applied.append({"op": kind, "count": batch_cnt})
                else:
                    skipped.append({"op": kind, "reason": "all_subjects_present"})

            elif kind == "promote_tag":
                path = str(op.get("path") or "").strip()
                tag_val = str(op.get("suggested_tag") or op.get("tag") or "").strip().lstrip("#")
                subj_val = str(op.get("subject") or "").strip()
                note = store.read_note(path) if path else None
                if not note or not tag_val or not P._valid_tag(tag_val):
                    skipped.append({"op": kind, "path": path, "reason": "invalid_params"})
                    continue
                fm = dict(note.get("frontmatter") or {})
                cur_t = fm.get("tags")
                t_list = list(cur_t) if isinstance(cur_t, list) else ([cur_t] if isinstance(cur_t, str) and cur_t.strip() else [])
                if tag_val.casefold() not in {str(x).strip().lstrip("#").casefold() for x in t_list}:
                    t_list.append(tag_val)
                    fm["tags"] = t_list
                if subj_val and not fm.get("subject"):
                    fm["subject"] = subj_val
                store.write_note(note["path"], frontmatter=fm, body=note["body"], origin=note.get("origin") or "user", relink=False)
                need_relink = True
                need_graph_sync = True
                applied.append({"op": kind, "path": note["path"], "tag": tag_val})

            elif kind == "move_note":
                path = str(op.get("path") or "").strip()
                target_folder = str(op.get("target_folder") or "").strip()
                if not path:
                    skipped.append({"op": kind, "path": path, "reason": "invalid_params"})
                    continue
                res = store.move_note_to_folder(path, target_folder)
                need_relink = True
                need_graph_sync = True
                applied.append({"op": kind, "old_path": path, "new_path": res["path"]})

            elif kind == "delete_empty_folder":
                folder = str(op.get("folder") or "").strip()
                if not folder:
                    skipped.append({"op": kind, "folder": folder, "reason": "invalid_params"})
                    continue
                store.delete_folder(folder, mode="empty_only")
                applied.append({"op": kind, "folder": folder})

            elif kind == "unwrap_folder":
                src_folder = str(op.get("src_folder") or "").strip()
                target_folder = str(op.get("target_folder") or "").strip()
                wrapper_folder = str(op.get("wrapper_folder") or "").strip()
                if not src_folder or not target_folder or src_folder == target_folder:
                    skipped.append({"op": kind, "src_folder": src_folder, "reason": "invalid_params"})
                    continue
                dst_abs = store.vault_root() / target_folder
                if not dst_abs.exists():
                    ren_res = store.rename_folder(src_folder, target_folder)
                    folder_remaps.append((src_folder, target_folder))
                    need_graph_sync = True
                    applied.append({"op": kind, "src_folder": src_folder, "target_folder": target_folder, "moved": ren_res.get("moved_count", 0)})
                else:
                    # 目标目录已存在：逐篇合入（保留子路径，同内容跳过，不同内容避免覆盖）
                    src_prefix = src_folder.rstrip("/") + "/"
                    moved_n = 0
                    for r in db.q("SELECT path FROM notes WHERE lower(path) LIKE lower(?) ORDER BY path", (src_prefix + "%",)):
                        old_p = str(r.get("path") or "")
                        if not old_p or not old_p.lower().startswith(src_prefix.lower()):
                            continue
                        tail = old_p[len(src_prefix):]
                        sub_dir = posixpath.dirname(tail)
                        dst_dir_rel = f"{target_folder}/{sub_dir}" if sub_dir else target_folder
                        cand_dst = f"{dst_dir_rel}/{posixpath.basename(old_p)}"
                        if store._exists_ci(cand_dst):
                            # 若内容完全一致则把重复旧副本移进回收站
                            try:
                                b_old = store._abs(old_p).read_bytes()
                                b_new = store._abs(store._canonical(cand_dst)).read_bytes()
                                if b_old == b_new:
                                    store.delete_note(old_p)
                                    moved_n += 1
                                    continue
                            except OSError as exc:
                                log.debug("unwrap_folder duplicate byte check skipped for %s: %s", old_p, exc)
                        store.move_note_to_folder(old_p, dst_dir_rel)
                        moved_n += 1
                    try:
                        store.delete_folder(src_folder, mode="empty_only")
                    except Exception as exc:  # noqa: BLE001
                        log.debug("unwrap_folder left non-empty src %s: %s", src_folder, exc)
                    folder_remaps.append((src_folder, target_folder))
                    need_relink = True
                    need_graph_sync = True
                    applied.append({"op": kind, "src_folder": src_folder, "target_folder": target_folder, "moved": moved_n})
                if wrapper_folder:
                    try:
                        store.delete_folder(wrapper_folder, mode="empty_only")
                    except Exception as exc:  # noqa: BLE001
                        log.debug("unwrap_folder left non-empty wrapper %s: %s", wrapper_folder, exc)

            elif kind == "dedup_note":
                drop_path = _remap_path(str(op.get("drop_path") or "").strip())
                keep_path = _remap_path(str(op.get("keep_path") or "").strip())
                if not drop_path or not keep_path or drop_path == keep_path or not store._exists_ci(keep_path):
                    skipped.append({"op": kind, "drop_path": drop_path, "reason": "invalid_params"})
                    continue
                if not store._exists_ci(drop_path):
                    skipped.append({"op": kind, "drop_path": drop_path, "reason": "already_removed"})
                    continue
                store.delete_note(drop_path)
                need_relink = True
                need_graph_sync = True
                applied.append({"op": kind, "drop_path": drop_path, "keep_path": keep_path})

            elif kind in ("merge_tags", "add_link", "invalidate_link", "retype_link"):
                graph_patch_ops.append(op)

            elif kind == "rescan_and_sync":
                store.scan(full=True)
                need_relink = True
                need_graph_sync = True
                applied.append({"op": kind})
            else:
                skipped.append({"op": kind, "reason": "unknown_op"})
        except Exception as exc:  # noqa: BLE001
            log.warning("apply_vault_curation skipped op %s: %s", kind, exc)
            skipped.append({"op": kind, "reason": type(exc).__name__})

    if need_relink:
        store._relink(None)
    if applied:
        store._invalidate_ctx_cache()

    graph_patch_res = None
    if graph_patch_ops:
        graph_patch_res = curator.apply_graph_patch_ops(graph_patch_ops)
        applied.extend(graph_patch_res.get("applied") or [])

    sync_res = None
    if sync_graph and (need_graph_sync or graph_patch_ops):
        try:
            sync_res = await auto_link.sync_vault_and_kb_to_graph(include_kb=False)
        except Exception as exc:  # noqa: BLE001
            log.warning("apply_vault_curation graph sync failed: %s", exc)

    return {
        "ok": True,
        "applied_count": len(applied),
        "skipped_count": len(skipped),
        "applied": applied,
        "skipped": skipped,
        "graph_sync": sync_res,
        "folders": store.list_folders(),
    }


__all__ = ["audit_vault", "apply_vault_curation"]
