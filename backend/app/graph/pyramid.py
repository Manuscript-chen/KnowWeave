"""分层摘要金字塔（《记忆与上下文方案》§4.2，思路来自 GraphRAG / RAPTOR）。

- L1 概念卡：每个概念 ≤ 80 tokens（purpose=`concept_card`）
- L2 主题簇摘要：communities() 得到的 ≥2 成员社区（purpose=`community_summary`）
- L3 学科摘要：按学科聚合（purpose=`subject_summary`），无学科归入「未分类」

全部写入 `summaries` 表（唯一键 level+key），按内容 hash 增量更新：
L1 hash = 名称/学科/摘要/别名/关系；L2 hash = 成员 + 成员 L1 hash；L3 hash = 成员 L1 + 相关 L2 hash，
因此底层变化会自动向上传导，未变化的部分不会重新调用模型。
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections import defaultdict
from typing import Any

from .. import config, db
from ..errors import DomainValueError
from ..providers.mock import register_mock
from ..util import cosine, count_tokens, from_blob, truncate_tokens

log = logging.getLogger("kw.graph.pyramid")

LEVEL_LIMITS: dict[int, int] = {1: 80, 2: 200, 3: 150}   # 各层 token 上限
UNCATEGORIZED = "未分类"
CONCURRENCY = 4
_FALLBACK_PREFIX = "fallback:"   # 模型失败时写入的兜底摘要，下次构建会重试

CONCEPT_CARD_SYSTEM = (
    "你是学习笔记助手，负责为学习者知识网中的概念写极简「概念卡」。\n"
    "要求：中文，一段话，不超过 80 字；包含定义要点与最关键的 1-2 条关系；不要客套、不要换行、不要标题。"
)
CONCEPT_CARD_PROMPT = (
    "概念：{name}\n学科：{subject}\n别名：{aliases}\n已有简介：{summary}\n关系：{relations}\n"
    "请直接输出概念卡正文。"
)
COMMUNITY_SYSTEM = (
    "你是学习顾问，负责概括学习者知识网中的一个主题簇（由社区检测自动聚类得到）。\n"
    "要求：中文，不超过 150 字；说明这些概念共同围绕的主题、内部主要关系与推荐学习顺序；不要逐条罗列。"
)
COMMUNITY_PROMPT = "成员（共 {n} 个）：{members}\n概念卡：\n{cards}\n请输出主题簇摘要。"
SUBJECT_SYSTEM = (
    "你是学习顾问，负责概括学习者在某一学科上的知识结构。\n"
    "要求：中文，不超过 120 字；说明该学科已覆盖的主要主题、主题间的联系与整体脉络；不要逐条罗列。"
)
SUBJECT_PROMPT = "学科：{subject}\n概念（共 {n} 个）：{names}\n主题簇摘要：\n{clusters}\n请输出学科摘要。"

#: 宽问题关键词（取 L2/L3）；其余视为窄问题（取 L1）
BROAD_RE = re.compile(r"回顾|复习|总结|概览|概括|梳理|整体|全部|总体|框架|体系|大纲|知识结构|学了(哪些|什么)|"
                      r"overview|review|summar", re.I)


# ------------------------------------------------------------------ 离线模拟输出
def _user_text(req: Any) -> str:
    for m in reversed(getattr(req, "messages", []) or []):
        if m.role == "user":
            return m.content or ""
    return ""


def _field(text: str, label: str) -> str:
    m = re.search(rf"^{label}[^\n:：]*[:：]\s*(.*)$", text, re.M)
    v = (m.group(1).strip() if m else "")
    return "" if v in ("无", "（无）") else v


def _split_names(s: str) -> list[str]:
    return [x for x in re.split(r"[、,，]\s*", s) if x]


def _mock_concept_card(req: Any) -> str:
    t = _user_text(req)
    name = _field(t, "概念") or "该概念"
    subj = _field(t, "学科")
    summ = _field(t, "已有简介")
    rel = _field(t, "关系")
    head = f"{name}" + (f"（{subj}）" if subj and subj != UNCATEGORIZED else "") + "："
    body = summ[:50] if summ else f"{name}的核心定义与基本用法。"
    tail = f"关系：{rel.split('；')[0][:30]}" if rel else ""
    return head + body + (("；" + tail) if tail else "")


def _mock_community(req: Any) -> str:
    t = _user_text(req)
    members = _split_names(_field(t, "成员"))
    if not members:
        return "一组相互关联的概念。"
    head = "、".join(members[:3]) + ("等" if len(members) > 3 else "")
    return (f"主题簇「{head}」：围绕「{members[0]}」展开，共 {len(members)} 个概念，"
            f"包括{'、'.join(members[:6])}；建议先学基础前置，再学进阶与应用。")


def _mock_subject(req: Any) -> str:
    t = _user_text(req)
    subj = _field(t, "学科") or "该学科"
    names = _split_names(_field(t, "概念"))
    return (f"{subj}：已涉及 {len(names)} 个概念，主要包括{'、'.join(names[:6]) or '若干主题'}；"
            f"整体沿前置关系由基础走向进阶。")


register_mock("concept_card", _mock_concept_card)
register_mock("community_summary", _mock_community)
register_mock("subject_summary", _mock_subject)


# ------------------------------------------------------------------ 内部助手
def _hash(obj: Any) -> str:
    return hashlib.sha1(config.dumps(obj).encode("utf-8")).hexdigest()


def _save(level: int, key: str, title: str, text: str, members: list[str], h: str, old: dict | None) -> None:
    db.insert("summaries", {"id": old["id"] if old else db.new_id(), "level": level, "key": key, "title": title,
                            "text": text, "members": config.dumps(members), "hash": h, "updated": db.now()},
              replace=True)


async def _generate(purpose: str, system: str, prompt: str, level: int, fallback: str) -> tuple[str, bool]:
    """调用 summarize 路由的模型生成摘要；失败或为空时返回 (兜底文本, False)。"""
    try:
        from ..providers.registry import llm_for
        res = await llm_for("summarize").complete(prompt, system=system, purpose=purpose,
                                                  max_tokens=LEVEL_LIMITS[level] * 3, temperature=0.3)
        text = " ".join((res.text or "").split())
        if text:
            return truncate_tokens(text, LEVEL_LIMITS[level]), True
    except Exception:  # noqa: BLE001  模型不可用时使用兜底文本，构建不中断
        log.debug("Pyramid summary LLM generation failed (level=%s, purpose=%s); using fallback", level, purpose, exc_info=True)
    return truncate_tokens(fallback, LEVEL_LIMITS[level]), False


def _row(r: dict) -> dict:
    d = dict(r)
    d["members"] = config.loads(r.get("members"), []) or []
    return d


# ------------------------------------------------------------------ 构建
async def build_pyramid(force: bool = False) -> dict:
    """增量构建 L1/L2/L3 摘要。force=True 时全部重建。

    返回 {"L1": {built, skipped}, "L2": {...}, "L3": {...}, "removed": n}。
    """
    from . import graph as g

    await g.ensure_embeddings()
    g.recompute_importance()
    concepts = g._concept_map()
    links = g._active_links()
    existing = {(r["level"], r["key"]): r for r in db.q("SELECT * FROM summaries")}
    stats: dict[str, Any] = {"L1": {"built": 0, "skipped": 0}, "L2": {"built": 0, "skipped": 0},
                             "L3": {"built": 0, "skipped": 0}, "removed": 0}
    sem = asyncio.Semaphore(CONCURRENCY)

    def need(level: int, key: str, h: str) -> bool:
        old = existing.get((level, key))
        return force or old is None or old["hash"] != h

    async def run(level: int, key: str, title: str, members: list[str], h: str,
                  purpose: str, system: str, prompt: str, fallback: str) -> None:
        async with sem:
            text, ok = await _generate(purpose, system, prompt, level, fallback)
        _save(level, key, title, text, members, h if ok else _FALLBACK_PREFIX + h, existing.get((level, key)))
        stats[f"L{level}"]["built"] += 1

    # ---------- L1 概念卡
    rels: dict[str, list[str]] = defaultdict(list)
    for l in links:
        a, b = concepts.get(l["src"]), concepts.get(l["dst"])
        if not a or not b:
            continue
        label = g.LINK_LABELS.get(l["type"], l["type"])
        s = f"{a['name']}~{label}~{b['name']}" if l["type"] in g.SYMMETRIC_TYPES else f"{a['name']}→{label}→{b['name']}"
        rels[a["id"]].append(s)
        rels[b["id"]].append(s)
    l1_hash: dict[str, str] = {}
    jobs = []
    for cid, c in concepts.items():
        r = sorted(rels.get(cid, []))[:12]
        h = _hash([c["name"], c["subject"], c["kind"], c["summary"], sorted(c["aliases"]), r])
        l1_hash[cid] = h
        if not need(1, cid, h):
            stats["L1"]["skipped"] += 1
            continue
        prompt = CONCEPT_CARD_PROMPT.format(name=c["name"], subject=c["subject"] or UNCATEGORIZED,
                                            aliases="、".join(c["aliases"]) or "无", summary=c["summary"] or "无",
                                            relations="；".join(r) or "无")
        fallback = f"{c['name']}：{c['summary'] or '（暂无简介）'}"
        jobs.append(run(1, cid, c["name"], [cid], h, "concept_card", CONCEPT_CARD_SYSTEM, prompt, fallback))
    await asyncio.gather(*jobs)
    cards = {r["key"]: r["text"] for r in db.q("SELECT key, text FROM summaries WHERE level=1")}

    def by_importance(ids: list[str]) -> list[str]:
        return sorted(ids, key=lambda i: (-concepts[i]["importance"], concepts[i]["name"], i))

    # ---------- L2 主题簇
    l2_keys: set[str] = set()
    l2_hash: dict[str, str] = {}
    l2_members: dict[str, list[str]] = {}
    jobs = []
    for key, members in g.communities().items():
        members = [m for m in members if m in concepts]
        if len(members) < 2:
            continue
        l2_keys.add(key)
        l2_members[key] = members
        h = _hash(sorted((m, l1_hash[m]) for m in members))
        l2_hash[key] = h
        top = by_importance(members)
        names = [concepts[m]["name"] for m in top]
        title = "、".join(names[:3]) + ("等" if len(names) > 3 else "")
        if not need(2, key, h):
            stats["L2"]["skipped"] += 1
            continue
        card_lines = "\n".join(f"- {cards.get(m) or concepts[m]['name']}" for m in top[:15])
        prompt = COMMUNITY_PROMPT.format(n=len(members), members="、".join(names[:30]), cards=card_lines)
        fallback = f"主题簇：{'、'.join(names[:8])}"
        jobs.append(run(2, key, title, members, h, "community_summary", COMMUNITY_SYSTEM, prompt, fallback))
    await asyncio.gather(*jobs)
    l2_texts = {r["key"]: r["text"] for r in db.q("SELECT key, text FROM summaries WHERE level=2")}

    # ---------- L3 学科
    by_subject: dict[str, list[str]] = defaultdict(list)
    for cid, c in concepts.items():
        by_subject[c["subject"] or UNCATEGORIZED].append(cid)
    jobs = []
    for subj, members in by_subject.items():
        mset = set(members)
        rel_l2 = sorted(k for k, ms in l2_members.items() if sum(m in mset for m in ms) * 2 >= len(ms))
        h = _hash([sorted((m, l1_hash[m]) for m in members), [(k, l2_hash[k]) for k in rel_l2]])
        if not need(3, subj, h):
            stats["L3"]["skipped"] += 1
            continue
        names = [concepts[m]["name"] for m in by_importance(members)]
        clusters = "\n".join(f"- {l2_texts.get(k, '')}" for k in rel_l2[:6]) or "无"
        prompt = SUBJECT_PROMPT.format(subject=subj, n=len(members), names="、".join(names[:40]), clusters=clusters)
        fallback = f"{subj}：{'、'.join(names[:10])}"
        jobs.append(run(3, subj, subj, sorted(members), h, "subject_summary", SUBJECT_SYSTEM, prompt, fallback))
    await asyncio.gather(*jobs)

    # ---------- 清理过期条目
    valid = {(1, k) for k in concepts} | {(2, k) for k in l2_keys} | {(3, k) for k in by_subject}
    for (level, key) in list(existing):
        if (level, key) not in valid:
            stats["removed"] += db.exec("DELETE FROM summaries WHERE level=? AND key=?", (level, key))
    return stats


def get_summaries(level: int | None = None) -> list[dict]:
    """读取摘要（members 已解码），按层级、标题排序。"""
    if level is None:
        rows = db.q("SELECT * FROM summaries ORDER BY level, title")
    else:
        if int(level) not in LEVEL_LIMITS:
            raise DomainValueError("ERR_GRAPH_PYRAMID_LEVEL_INVALID")
        rows = db.q("SELECT * FROM summaries WHERE level=? ORDER BY title", (int(level),))
    return [_row(r) for r in rows]


# ------------------------------------------------------------------ 按问题选取
def is_broad_query(query: str, subjects: list[str] | None = None, concept_names: list[str] | None = None) -> bool:
    """判断问题宽窄：含「回顾/总结/梳理…」或只点名学科未点名具体概念 → 宽。"""
    if BROAD_RE.search(query or ""):
        return True
    ql = (query or "").casefold()
    names_hit = any(n and n.casefold() in ql for n in (concept_names or []))
    subj_hit = any(s and s != UNCATEGORIZED and s.casefold() in ql for s in (subjects or []))
    return subj_hit and not names_hit


async def summaries_for(query: str, budget_tokens: int) -> list[dict]:
    """按问题宽窄与嵌入相似度，在 token 预算内挑选摘要。

    宽问题偏向 L3/L2，窄问题偏向 L1；标题（概念名 / 学科名）出现在问题中额外加分。
    返回 [{level, key, title, text, score, tokens}]，总 tokens（标题 + 正文）不超过 budget_tokens。
    """
    budget = int(budget_tokens or 0)
    if budget <= 0 or not (query or "").strip():
        return []
    rows = get_summaries()
    if not rows:
        return []
    from . import graph as g

    await g.ensure_embeddings()
    l1_titles = [r["title"] for r in rows if r["level"] == 1]
    l3_titles = [r["title"] for r in rows if r["level"] == 3]
    broad = is_broad_query(query, l3_titles, l1_titles)
    bias = {3: 0.25, 2: 0.15, 1: 0.0} if broad else {1: 0.2, 2: 0.05, 3: 0.0}

    # 嵌入：L1 复用概念向量；L2/L3 及缺失向量的 L1 现算
    concept_vecs = {r["id"]: from_blob(r["embedding"])
                    for r in db.q("SELECT id, embedding FROM concepts WHERE embedding IS NOT NULL")}
    to_embed = [r for r in rows if not (r["level"] == 1 and concept_vecs.get(r["key"]) is not None)]
    vecs = await g._embed([query] + [f"{r['title']}\n{r['text']}" for r in to_embed])
    qv = vecs[0]
    extra = {(r["level"], r["key"]): v for r, v in zip(to_embed, vecs[1:])}

    ql = query.casefold()
    scored = []
    for r in rows:
        v = concept_vecs.get(r["key"]) if r["level"] == 1 else None
        if v is None:
            v = extra.get((r["level"], r["key"]))
        sim = cosine(qv, v) if qv is not None and v is not None else 0.0
        title = (r["title"] or "").casefold()
        if title and title in ql:
            sim += 0.3
        elif r["level"] == 2 and any(n.casefold() in ql for n in _split_names((r["title"] or "").rstrip("等"))):
            sim += 0.1
        if sim < 0.1:
            continue
        scored.append((sim + bias[r["level"]], r))
    scored.sort(key=lambda x: (-x[0], -x[1]["level"] if broad else x[1]["level"], x[1]["title"] or ""))

    out, used = [], 0
    for score, r in scored:
        cost = count_tokens(r["title"]) + count_tokens(r["text"])
        if used + cost > budget:
            continue
        used += cost
        out.append({"level": r["level"], "key": r["key"], "title": r["title"], "text": r["text"],
                    "score": round(score, 4), "tokens": cost})
        if budget - used < 5:
            break
    return out


__all__ = ["build_pyramid", "get_summaries", "summaries_for", "is_broad_query", "LEVEL_LIMITS"]
