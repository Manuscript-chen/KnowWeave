"""上下文引擎：摘要 → 算法粗筛 → AI 精筛 → 压缩 → 保底 → 预算分配。

产出：
- dynamic：注入系统提示易变部分的文本（学习者 / 记忆 / 知识网 / 错题 / 证据）
- sources：带编号的证据列表（模型用 [n] 引用）
- report：给前端“知识包”面板展示的流水线报告
- history_budget：留给对话历史的 token 预算
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
import time
from dataclasses import dataclass, field

import numpy as np

from .. import db
from ..providers.mock import register_mock
from ..providers.registry import embed_texts, llm_for
from ..util import count_tokens, cosine, excerpt_around_query, from_blob, parse_json, top_k_cosine, truncate_tokens

log = logging.getLogger("kw.harness.context")

_CACHE: dict[str, dict] = {}   # session_id -> {qvec, result, ts}
_DELIVERED: dict[str, dict] = {}  # session_id -> 上一轮实际投喂的动态块签名（用于同主题增量瘦身）
_VERBATIM_SRC_RE = re.compile(
    r"原文|出处|引用|第\s*\d+\s*条|资料里|教材里|逐字|原话|quote|citation|verbatim|exact\s+source",
    re.I,
)


@dataclass
class ContextResult:
    dynamic: str
    sources: list[dict]
    report: dict
    history_budget: int
    memory_tools: list = field(default_factory=list)
    zpd: list[str] = field(default_factory=list)
    seeds: list[str] = field(default_factory=list)
    learner_static: str = ""
    frozen_memory_static: str = ""
    mounted_kbs_static: str = ""
    frozen_prefix: dict | None = None
    delta_dynamic: str | None = None
    delta_saved_tokens: int = 0
    delivered_sigs: dict | None = None


# ------------------------------------------------------------------ 模拟输出
def _bigrams(s: str) -> set[str]:
    s = re.sub(r"\s+", "", s.lower())
    return {s[i:i + 2] for i in range(len(s) - 1)} | set(re.findall(r"[a-z0-9]+", s))


def _mock_filter(req) -> str:
    text = req.messages[-1].content
    q = re.search(r"问题：(.+)", text)
    qb = _bigrams(q.group(1) if q else "")
    items = []
    for m in re.finditer(r"ID:\s*(\S+)\s*\|\s*([^|\n]*)\|\s*(.*)", text):
        ov = len(qb & _bigrams(m.group(2) + m.group(3)))
        score = 3 if ov >= 4 else 2 if ov >= 2 else 1 if ov >= 1 else 0
        items.append({"id": m.group(1), "score": score, "use": "证据" if score >= 2 else "背景"})
    return '{"items": ' + __import__("json").dumps(items, ensure_ascii=False) + "}"


def _mock_compress(req) -> str:
    import json
    content = req.messages[-1].content
    qm = re.search(r"围绕问题「(.+?)」", content)
    q_str = qm.group(1) if qm else ""
    out = {}
    for m in re.finditer(r"### (\S+)\n([\s\S]*?)(?=\n### |\Z)", content):
        body = m.group(2).strip()
        if q_str:
            out[m.group(1)] = excerpt_around_query(body, q_str, 150)
        else:
            sents = re.split(r"(?<=[。！？.!?])", body)
            out[m.group(1)] = "".join(sents[:2]).strip()[:200]
    return json.dumps(out, ensure_ascii=False)


register_mock("ctx_filter", _mock_filter)
register_mock("ctx_compress", _mock_compress)

FILTER_PROMPT = """你是多源学习资料上下文筛选器。请判断每条候选资料对回答学生问题的证据价值：
3=必需（直接给出核心定义、公式、前提条件、反例，或存在需要纠偏的个人笔记冲突观点），
2=有用（关键类比、对比、应用例题或跨参考库印证），
1=弱相关（仅保留标题供按需取回），
0=无关（丢弃）。
问题：{query}
当前模式：{mode}
候选：
{items}
只输出 JSON：{{"items": [{{"id": "候选ID", "score": 0-3, "use": "前置|类比|对比|冲突核查|应用|证据|背景"}}]}}"""

COMPRESS_PROMPT = """请围绕问题「{query}」定向压缩下面每段资料：
- 严格保留核心公式、定义成立前提、数值条件与边界反例（绝不为了凑字数删掉前提或符号）；
- 若片段属于个人笔记中的错误直觉，原样保留该表述以便后续温和纠偏；
- 每段控制在 140 字以内。
{blocks}
只输出 JSON：{{"资料ID": "压缩后的文本"}}"""


# ------------------------------------------------------------------ 主流程
def _slots(total: int, hs: dict) -> dict[str, int]:
    raw_ratio = hs.get("history_budget_ratio", 0.35)
    try:
        ratio = 0.35 if isinstance(raw_ratio, bool) else float(raw_ratio)
        if math.isnan(ratio) or math.isinf(ratio):
            ratio = 0.35
    except (TypeError, ValueError):
        ratio = 0.35
    ratio = max(0.1, min(0.8, ratio))
    hist = int(total * ratio)
    rest = total - hist
    return {"memory": int(rest * 0.14), "learner": int(rest * 0.05), "graph": int(rest * 0.12),
            "summaries": int(rest * 0.1), "evidence": int(rest * 0.45), "wrong": int(rest * 0.06),
            "history": hist, "reserve": int(rest * 0.08)}


_LOGICDAG_FENCE_RE = re.compile(r"```logicdag\s*([\s\S]*?)(?:```|$)", re.I)
_MERMAID_FENCE_RE = re.compile(r"```mermaid\s*[\s\S]*?(?:```|$)", re.I)
_HTML_TAG_RE = re.compile(r"</?(?:u|b|i|span|div|p|br|font|mark|sup|sub|a)(?:\s[^>]*)?>", re.I)
_YAML_META_LINE_RE = re.compile(r"(?:^|\n|(?<=[：:]))\s*(?:author|authors|license|source_url|date|updated|tags)\s*:\s*[^\n]*", re.I)
_PACK_CONTAINER_RE = re.compile(r"(?:本地内置讲义合集|知识库$|会话文件$)")


def _clean_context_snippet(text: str, title: str = "") -> str:
    """清理注入模型的笔记/摘要片段：去掉原始 logicdag/mermaid JSON、HTML 标签与重复标题前缀。"""
    s = str(text or "").strip()
    if not s:
        return ""

    def _summarize_dag(m: re.Match) -> str:
        raw = m.group(1).strip()
        obj = parse_json(raw, {})
        if isinstance(obj, dict) and isinstance(obj.get("nodes"), list):
            parts = []
            for nd in obj["nodes"][:5]:
                if isinstance(nd, dict):
                    t_nd = str(nd.get("title") or "").strip()
                    sm_nd = str(nd.get("summary") or "").strip()
                    if t_nd and sm_nd:
                        parts.append(f"{t_nd}：{sm_nd[:70]}")
                    elif t_nd:
                        parts.append(t_nd)
            if parts:
                return "；".join(parts)
        return ""

    s = _LOGICDAG_FENCE_RE.sub(_summarize_dag, s)
    s = _MERMAID_FENCE_RE.sub("", s)
    s = _YAML_META_LINE_RE.sub(" ", s)
    s = _HTML_TAG_RE.sub("", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    t_clean = str(title or "").strip()
    if t_clean:
        for sep in ("：", ":"):
            prefix = t_clean + sep
            while s.startswith(prefix):
                s = s[len(prefix):].lstrip()
    return s


def _clean_graph_subject_name(raw: str | None) -> str | None:
    s = str(raw or "").strip()
    if not s or _PACK_CONTAINER_RE.search(s):
        return None
    return s


async def _seed_concepts(query: str, qvec: np.ndarray, limit: int = 4) -> list[dict]:
    try:
        from ..graph import graph
    except ImportError:
        return []
    concepts = graph.list_concepts()
    q_low = (query or "").lower()
    hits: list[dict] = []
    seen_names: set[str] = set()

    def _add_hit(c: dict | None) -> None:
        if not c:
            return
        if c.get("note_path"):
            try:
                from ..vault import store as _vstore
                if _vstore.is_isolated_path(c.get("note_path")):
                    return
            except Exception:  # noqa: BLE001
                log.warning(
                    "Fail-closed skipping concept %s because is_isolated_path failed",
                    c.get("id") or c.get("name"),
                    exc_info=True,
                )
                return
        nm = str(c.get("name") or "").strip()
        if not nm or _PACK_CONTAINER_RE.search(nm):
            return
        k = nm.casefold()
        if k in seen_names:
            return
        seen_names.add(k)
        hits.append(c)

    for c in concepts:
        nm = str(c.get("name") or "").strip()
        if nm and len(nm) >= 2 and nm.lower() in q_low:
            _add_hit(c)
    rows = db.q("SELECT id, embedding FROM concepts WHERE embedding IS NOT NULL AND kind='concept'")
    if rows and qvec is not None and len(hits) < limit:
        mat = np.stack([from_blob(r["embedding"]) for r in rows])
        if mat.shape[1] == len(qvec):
            for i, s in top_k_cosine(qvec, mat, limit * 2):
                if s > 0.48:
                    _add_hit(graph.get_concept(rows[i]["id"]))
                    if len(hits) >= limit:
                        break
    return hits[:limit]


def _norm_dedupe_core(text: str) -> str:
    """标准化单行记忆/画像事实用于跨块去重（剥离标签、三元组壳与标点，保留核心语义）。"""
    s = str(text or "").strip()
    s = re.sub(r"^\s*[-*+]\s*", "", s)
    s = re.sub(r"^\[\d{4}-\d{2}-\d{2}\]\s*", "", s)
    s = re.sub(r"^\((.+)\)\s*\[[^\]]+\]\s*$", r"\1", s)
    s = re.sub(r"^(?:用户\s*(?:目标|卡住|掌握|擅长|偏好|背景|关注|事实|学习)\s+|易卡点：|已掌握：|熟悉方向：|个人偏好：|#目标\s+|#强项\s+|#弱项\s+)", "", s)
    s = re.sub(r"\*\*[^*]{1,20}\*\*[：:]\s*", "", s)
    return re.sub(r"[\s，。、；;：:！？!?\-—_·()（）\[\]「」\"'“”*`]+", "", s).casefold()


def _dedupe_memory_block(block_text: str, covered_blocks: list[str]) -> str:
    """剔除已在 <learner> 或手改 MEMORY.md（<user_memory_archive>）中出现的重复记忆行，减少冗余 Token 且保留非重叠学情事实。"""
    if not block_text or not any(b and b.strip() for b in covered_blocks):
        return block_text
    covered_cores: list[str] = []
    for cb in covered_blocks:
        if not cb or not cb.strip():
            continue
        for ln in cb.splitlines():
            core = _norm_dedupe_core(ln)
            if len(core) >= 4:
                covered_cores.append(core)
    if not covered_cores:
        return block_text

    out_lines: list[str] = []
    pending_header: str | None = None
    for raw_ln in block_text.splitlines():
        s = raw_ln.strip()
        if not s:
            continue
        if (s.startswith("[") and s.endswith("]")) or s.startswith("### "):
            pending_header = raw_ln
            continue
        if s.startswith("- "):
            core = _norm_dedupe_core(s)
            if len(core) >= 4 and any(core == c or core in c or c in core for c in covered_cores):
                continue
        if pending_header is not None:
            out_lines.append(pending_header)
            pending_header = None
        out_lines.append(raw_ln)
    return "\n".join(out_lines).strip()


def _filter_user_archive_for_mode(
    archive_md: str,
    *,
    mode: str | None = None,
    visual_level: int | None = None,
) -> str:
    """只读注入侧过滤：不改动磁盘上的 MEMORY.md，仅在拼装进模型上下文时裁掉与当前 L1 模式或关图解档位直接矛盾的习惯/基调行。"""
    if not archive_md or not archive_md.strip():
        return archive_md
    m = str(mode or "").strip().lower()
    visuals_off = visual_level is not None and int(visual_level) == 0
    if not m and not visuals_off:
        return archive_md
    try:
        from ..learn import learner as _lr
        tutor_re = _lr._TUTOR_SPOIL_RE
        vis_re = _lr._VISUAL_DEMAND_RE
        div_read_re = _lr._DIVERGENT_READING_RE
    except Exception:  # noqa: BLE001
        return archive_md

    out: list[str] = []
    for raw_ln in archive_md.splitlines():
        s = raw_ln.strip()
        if s.startswith(("- ", "* ", "+ ")):
            if visuals_off and vis_re.search(s):
                continue
            if m in ("tutor", "feynman", "quiz") and (
                re.search(r"\*\*(?:沟通基调|Default tone)\*\*[：:]", s, re.I)
                or (re.search(r"\*\*(?:理解方式)\*\*[：:]", s) and "直接讲授" in s)
            ):
                continue
            if m == "tutor" and tutor_re.search(s):
                continue
            if m == "feynman" and re.search(r"\*\*(?:通用习惯|[^*]{1,16}习惯|General habit|[^*]{1,24} habit)\*\*[：:]", s, re.I):
                continue
            if m == "reading" and div_read_re.search(s):
                continue
        out.append(raw_ln)
    return "\n".join(out).strip()


def _compute_learner_delta(frozen_txt: str, live_txt: str) -> str:
    """比较会话内实时画像与首轮冻结快照，仅在节奏、目标或习惯发生实质变化时返回极短增量行。"""
    if not live_txt or live_txt.strip() == (frozen_txt or "").strip():
        return ""
    frozen_lines = {ln.strip() for ln in (frozen_txt or "").splitlines() if ln.strip()}
    live_lines = [ln.strip() for ln in (live_txt or "").splitlines() if ln.strip()]
    changed: list[str] = []
    for s in live_lines:
        if s in frozen_lines:
            continue
        if s.startswith(("#当前", "#目标", "#讲解习惯", "#模式裁决", "#自定义讲解习惯", "#用户自定义讲解要求", "#方法", "#学生")):
            changed.append(s)
    # 若冻结前缀中曾注入 #讲解习惯，而学习者中途关闭/忘掉了该学科全部习惯，则显式发出清空增量通知模型不再沿用
    had_frozen_habits = any(fl.startswith("#讲解习惯") for fl in frozen_lines)
    has_live_habits = any(ll.startswith("#讲解习惯") for ll in live_lines)
    if had_frozen_habits and not has_live_habits and not any(c.startswith(("#讲解习惯", "#模式裁决")) for c in changed):
        changed.append("#讲解习惯 已关闭此前习惯，不再沿用被忘掉的规则")
    return "\n".join(changed[:4])


def _build_prereq_recency_cue(
    query: str,
    *,
    mode: str,
    strict_mode: bool,
    lang_code: str,
    has_graph_context: bool,
) -> str:
    """在自由对话/引导模式下注入极简 1 行前置诊断近因提示（零学科硬编码、不改静态 KV 前缀、跳过闲聊/临时约束）。"""
    if mode not in ("chat", "tutor") or strict_mode:
        return ""
    q = str(query or "").strip()
    if len(q) < 8:
        return ""
    try:
        from ..memory import strategies as _mem_st
        if _mem_st._TRIVIAL_MEMORY_RE.match(q) or _mem_st._is_ephemeral_or_chitchat(q):
            return ""
    except Exception:  # noqa: BLE001
        log.debug("Failed checking chitchat filter for prereq cue", exc_info=True)
    if lang_code == "en":
        if has_graph_context:
            return (
                "<prereq_check>Learning-path cue (skip on chitchat/plan/habit turns): Check mastery above; "
                "if this topic relies on 1–2 atomic prerequisites still <75%, append ONE 3-line ```prereq card at the end per the system spec (exclude >=75% concepts).</prereq_check>"
            )
        return (
            "<prereq_check>Learning-path cue (skip on chitchat/plan/habit turns): No mastered concepts matched yet; "
            "if this concept/theorem relies on 1–2 foundational atomic prerequisites, append ONE 3-line ```prereq card at the end per the system spec.</prereq_check>"
        )
    if lang_code == "ja":
        if has_graph_context:
            return (
                "<prereq_check>学習パス連携（雑談・予定/習慣変更時は不要）：上の習得度を確認し、未習得（<75%）の前提1〜2件に依存する場合、"
                "末尾にシステム仕様どおりの3行 ```prereq カードを1つ添える（習得済みは除外）。</prereq_check>"
            )
        return (
            "<prereq_check>学習パス連携（雑談・予定/習慣変更時は不要）：一致する習得済み概念はまだないため、前提基礎に依存する発展概念であれば、"
            "末尾にシステム仕様どおりの3行 ```prereq カードを1つ添える。</prereq_check>"
        )
    if has_graph_context:
        return (
            "<prereq_check>学习路径联动（跳过闲聊及计划或习惯变更轮）：对照上方掌握度，若本轮概念依赖 1–2 个未掌握（<75%）的具体原子前置，"
            "正常答完后按系统规范在最末尾附 1 个三行 ```prereq 卡（已掌握 ≥75% 绝不列入，全已掌握则省略）。</prereq_check>"
        )
    return (
        "<prereq_check>学习路径联动（跳过闲聊及计划或习惯变更轮）：当前未命中已掌握概念；若本轮概念或定理依赖 1–2 个基础原子前置，"
        "正常答完后按系统规范在最末尾附 1 个三行 ```prereq 卡（概念名用 2–12 字具体术语）。</prereq_check>"
    )


def _format_dynamic_block(parts: list[str], lang_code: str) -> str:
    if not parts:
        return ""
    if lang_code == "en":
        return (
            "## Learner Context & Retrieved Material\n"
            + "\n".join(parts)
            + "\n\n[Language Reminder: Reply strictly in clear, natural English regardless of the language used in notes or profile snippets above.]"
        )
    if lang_code == "ja":
        return (
            "## 学習者コンテキストと参照資料\n"
            + "\n".join(parts)
            + "\n\n[言語指示：上記の参照資料に中国語が含まれていても、回答は必ず自然な日本語で書いてください。]"
        )
    return "## 学习者上下文与资料\n" + "\n".join(parts)


async def build(session: dict, query: str, *, mode: str, hs: dict, model_window: int,
                use_cache: bool = True, chat_model: dict | None = None) -> ContextResult:
    sid = session["id"]
    t_all = time.perf_counter()
    sess_cfg = session.get("settings") or {}
    model_max_win = max(4096, int(model_window or 128000))
    req_win = int(sess_cfg.get("context_window") or 0)
    eff_win = max(4096, min(req_win, model_max_win) if req_win > 0 else model_max_win)
    raw_budget = int(sess_cfg.get("context_budget") or hs.get("context_budget", 16000))
    total = max(2048, int(min(raw_budget, eff_win * 0.72)))
    slots = _slots(total, hs)

    from .. import config as _cfg
    from ..providers import registry as _reg
    from ..providers.mock import mock_embed as _cache_fingerprint
    from ..rag import kb as _kb_mod
    q_real_vec = None
    if _kb_mod.has_real_embed_model(allow_cloud=True):
        try:
            _emb_q = await llm_for("embed").embed([query])
            if _emb_q:
                q_real_vec = _emb_q[0]
        except Exception:  # noqa: BLE001
            q_real_vec = None
    qvec = q_real_vec if q_real_vec is not None else _cache_fingerprint(query)
    target_chat_model = chat_model if chat_model is not None else _reg.llm_by_id(session.get("model_id"), "chat").model
    is_cloud_chat = _reg.is_cloud_model(target_chat_model)
    kb_ids = [k for k in (session.get("kb_ids") or []) if k]
    use_all_kb = bool(sess_cfg.get("use_all_kb"))
    mem_sid = (session.get("memory_strategy") or hs.get("default_memory", "v6")).lower()
    from .prompts import resolve_reply_language
    lang_code, _ = resolve_reply_language(session_settings=sess_cfg, hs=hs)
    try:
        from ..vault import store as _vstore_scope
        _priv_folders_key = tuple(_vstore_scope.private_folders())
    except Exception:
        _priv_folders_key = ("_private",)
    strict_mode = ((session.get("settings") or {}).get("strictness") or hs.get("strictness")) == "strict"
    cur_visual = int(sess_cfg.get("visual_level", hs.get("visual_level", 1)))
    deep_reading = bool(mode == "reading" or sess_cfg.get("deep_reading") or hs.get("deep_reading"))
    enable_ai_filter = bool(deep_reading or hs.get("ai_filter", False))
    enable_ai_compress = bool(deep_reading or hs.get("ai_compress", False))
    is_incognito = bool((session.get("meta") or {}).get("incognito"))
    ts_prefs = _cfg.get_teaching_style_prefs()
    mem_enabled = (not is_incognito) and bool(ts_prefs.get("reference_saved_memories", True))
    user_memory_md = ""
    user_memory_md_sig = ""
    if mem_enabled:
        try:
            from ..learn import profile_summary as _profile_summary

            user_memory_md = _profile_summary.read_user_memory_md(max_chars=1800, only_if_user_edited=True)
            if user_memory_md:
                user_memory_md_sig = hashlib.sha1(user_memory_md.encode("utf-8", "ignore")).hexdigest()[:12]
        except Exception:  # noqa: BLE001
            log.debug("Failed reading user MEMORY.md in context.build", exc_info=True)
    cache_scope = (
        mode,
        cur_visual,
        tuple(sorted(kb_ids)),
        use_all_kb,
        mem_sid,
        lang_code,
        bool(is_cloud_chat),
        strict_mode,
        deep_reading,
        enable_ai_filter,
        enable_ai_compress,
        total,
        bool(_cfg.is_private_vault_enabled()),
        _priv_folders_key,
        is_incognito,
        mem_enabled,
        user_memory_md_sig,
    )

    cached = _CACHE.get(sid) if use_cache else None
    cur_compacted = str((session.get("meta") or {}).get("compacted_upto") or "")
    wants_verbatim = bool(_VERBATIM_SRC_RE.search(query or ""))
    if (
        cached
        and not cached.get("stale")
        and cached.get("scope") == cache_scope
        and cosine(cached["qvec"], qvec) >= 0.8
        and time.time() - cached["ts"] < 1800
    ):
        base_res: ContextResult = cached["result"]
        use_slim = (
            bool(hs.get("delta_context", True))
            and base_res.delta_dynamic is not None
            and not strict_mode
            and not wants_verbatim
            and cached.get("compacted_upto") == cur_compacted
        )
        eff_dyn = base_res.delta_dynamic if use_slim else base_res.dynamic
        eff_saved = base_res.delta_saved_tokens if use_slim else 0
        rep = {**base_res.report, "cached": True, "delta_mode": use_slim, "delta_saved_tokens": eff_saved}
        return ContextResult(
            eff_dyn,
            base_res.sources,
            rep,
            base_res.history_budget,
            list(base_res.memory_tools),
            list(base_res.zpd),
            list(base_res.seeds),
            learner_static=base_res.learner_static,
            frozen_memory_static=base_res.frozen_memory_static,
            mounted_kbs_static=base_res.mounted_kbs_static,
            frozen_prefix=None,
            delta_dynamic=base_res.delta_dynamic,
            delta_saved_tokens=base_res.delta_saved_tokens,
            delivered_sigs=base_res.delivered_sigs,
        )

    stages = []

    # ---------- ① 全量规模（用于展示）
    def cnt(sql):
        r = db.q1(sql)
        return int(list(r.values())[0] or 0) if r else 0
    universe = cnt("SELECT COUNT(*) FROM concepts") + cnt("SELECT COUNT(*) FROM summaries") + \
        cnt("SELECT COUNT(*) FROM notes") + cnt("SELECT COUNT(*) FROM chunks")
    stages.append({"name": "全部摘要与资料", "count": universe, "detail": "概念卡 / 主题摘要 / 笔记 / 知识库切块"})

    # ---------- ② 算法粗筛（不调用 LLM）
    t0 = time.perf_counter()
    cands: list[dict] = []
    seeds = await _seed_concepts(query, qvec)
    try:
        from ..graph import pyramid
        for s in await pyramid.summaries_for(query, slots["summaries"] * 2):
            cands.append({"id": f"sum:{s['level']}:{s['key']}", "type": "summary", "title": s.get("title") or s["key"],
                          "text": s["text"], "ref": s["key"]})
    except Exception:  # noqa: BLE001
        pass
    try:
        from ..vault import store
        seen_note_paths: set[str] = set()
        for h in await store.hybrid_search(query, k=6):
            if store.is_isolated_path(h.get("path")):
                continue
            note = store.read_note(h["path"])
            if note and store.is_isolated_path(note.get("path")):
                continue
            body = (note or {}).get("body") or h.get("snippet", "")
            seen_note_paths.add(h["path"])
            cands.append({"id": f"note:{h['path']}", "type": "note", "title": h["title"], "text": body, "ref": h["path"]})

        # 显式引用的 [[双链]] 与会话附带 note_path / context_notes（强制经过隔离门禁）
        explicit_refs: list[str] = []
        for m in re.finditer(r"\[\[([^\[\]\n]+?)\]\]", query or ""):
            raw_t = re.split(r"[#^|]", m.group(1), maxsplit=1)[0].strip()
            if raw_t:
                explicit_refs.append(raw_t)
        for raw_np in (
            sess_cfg.get("note_path"),
            session.get("note_path"),
            (session.get("meta") or {}).get("carried_note_path"),
        ):
            if isinstance(raw_np, str) and raw_np.strip():
                explicit_refs.append(raw_np.strip())
        for list_key in ("context_notes", "note_paths"):
            vals = sess_cfg.get(list_key)
            if isinstance(vals, (list, tuple)):
                for raw_np in vals:
                    if isinstance(raw_np, str) and raw_np.strip():
                        explicit_refs.append(raw_np.strip())

        for ref in explicit_refs:
            if store.is_isolated_path(ref):
                continue
            resolved_path: str | None = None
            try:
                resolved_path = store.resolve_link(ref)
            except Exception:
                resolved_path = None
            if not resolved_path:
                try:
                    direct = store.read_note(ref)
                    if direct:
                        resolved_path = direct.get("path")
                except Exception:
                    resolved_path = None
            if not resolved_path or store.is_isolated_path(resolved_path) or resolved_path in seen_note_paths:
                continue
            note = store.read_note(resolved_path)
            if not note or store.is_isolated_path(note.get("path")):
                continue
            body = note.get("body") or note.get("content") or ""
            if not body.strip():
                continue
            seen_note_paths.add(resolved_path)
            cands.append({
                "id": f"note:{resolved_path}",
                "type": "note",
                "title": note.get("title") or resolved_path,
                "text": body,
                "ref": resolved_path,
                "explicit": True,
            })
        # 跨语种或口语提及「我的笔记 / my note」但关键词未直接命中时，补充最近非私密笔记进入候选，避免跨语种检索漏召回
        if not seen_note_paths and re.search(r"我的笔记|笔记里|my\s+notes?|in\s+my\s+note", query or "", re.I):
            for nr in store.list_notes()[:3]:
                np_r = nr.get("path")
                if not np_r or store.is_isolated_path(np_r) or np_r in seen_note_paths:
                    continue
                n_obj = store.read_note(np_r)
                if not n_obj or store.is_isolated_path(n_obj.get("path")):
                    continue
                n_body = (n_obj.get("body") or n_obj.get("content") or "").strip()
                if not n_body:
                    continue
                seen_note_paths.add(np_r)
                cands.append({
                    "id": f"note:{np_r}",
                    "type": "note",
                    "title": n_obj.get("title") or np_r,
                    "text": n_body,
                    "ref": np_r,
                    "explicit": True,
                })
    except Exception:  # noqa: BLE001
        log.debug("Failed loading note candidates in context.build", exc_info=True)
    mounted_kbs_meta: list[dict] = []
    if kb_ids or use_all_kb:
        try:
            from ..rag import kb
            all_kbs = kb.list_kbs()
            allow_map = {k["id"]: bool(k.get("allow_cloud", True)) for k in all_kbs}
            kb_info_map = {k["id"]: k for k in all_kbs}
            eff_kb_ids: list[str] | None = kb_ids or None
            if is_cloud_chat:
                if eff_kb_ids:
                    eff_kb_ids = [kid for kid in eff_kb_ids if allow_map.get(kid, True)]
                else:
                    eff_kb_ids = [k["id"] for k in all_kbs if k.get("allow_cloud", True)]
            for kid_m in (eff_kb_ids or [k["id"] for k in all_kbs]):
                km = kb_info_map.get(kid_m)
                if km and (not is_cloud_chat or km.get("allow_cloud", True)):
                    mounted_kbs_meta.append({"id": km["id"], "name": km["name"], "description": km.get("description") or ""})
            if eff_kb_ids is None or len(eff_kb_ids) > 0:
                kb_hits = await kb.search(query, eff_kb_ids, k=8)
                # 跨语种检索兜底：若显式挂载了知识库且当前查法未命中词面，从允许访问的挂载库取前 2 篇文档首块作候选
                if not kb_hits and kb_ids and eff_kb_ids:
                    for kid_fb in eff_kb_ids[:2]:
                        if is_cloud_chat and not allow_map.get(kid_fb, True):
                            continue
                        fb_rows = db.q(
                            "SELECT c.id, c.kb_id, c.text, c.page, d.title, k.name AS kb_name "
                            "FROM chunks c LEFT JOIN documents d ON d.id=c.doc_id LEFT JOIN knowledge_bases k ON k.id=c.kb_id "
                            "WHERE c.kb_id=? ORDER BY c.ord LIMIT 2",
                            (kid_fb,),
                        )
                        for fr in fb_rows:
                            kb_hits.append({**fr, "explicit_kb_fallback": True})
                for h in kb_hits:
                    kid_hit = h.get("kb_id")
                    if is_cloud_chat and kid_hit and not allow_map.get(kid_hit, True):
                        continue
                    title = h.get("title") or h.get("kb_name") or "资料"
                    if h.get("page"):
                        title += f" · 第 {h['page']} 页"
                    cands.append({
                        "id": f"kb:{h['id']}",
                        "type": "kb",
                        "kb_id": kid_hit or "",
                        "kb_name": h.get("kb_name") or (kb_info_map.get(kid_hit or "", {}).get("name") or ""),
                        "title": title,
                        "text": h["text"],
                        "ref": h["id"],
                        "allow_cloud": allow_map.get(kid_hit, True) if kid_hit else True,
                        "explicit": bool(h.get("explicit_kb_fallback") or (kb_ids and kid_hit in kb_ids and len(kb_hits) <= 4)),
                    })
        except Exception:  # noqa: BLE001
            log.debug("Failed loading KB candidates in context.build", exc_info=True)
    stages.append({"name": "算法粗筛", "count": len(cands), "detail": "向量 + 全文 + 图谱邻居",
                   "ms": int((time.perf_counter() - t0) * 1000)})

    # ---------- ③ 精筛（日常默认零额外 LLM 调用，仅在深度精读模式或显式开启时触发 AI 精筛）
    t0 = time.perf_counter()
    scored: dict[str, dict] = {}
    retrieval_llm_calls = 0
    filter_llm = llm_for("filter")
    filter_is_cloud = _reg.is_cloud_model(filter_llm.model)
    cloud_safe_cands = [c for c in cands if (not filter_is_cloud) or c.get("allow_cloud", True)]
    used_ai_filter = False
    if cloud_safe_cands and enable_ai_filter and len(cloud_safe_cands) > int(hs.get("filter_threshold", 6)):
        listing = "\n".join(
            f"ID: {c['id']} | {c['title']} | {excerpt_around_query(c['text'], query, 90).replace(chr(10), ' ')}"
            for c in cloud_safe_cands
        )
        try:
            retrieval_llm_calls += 1
            data = await filter_llm.json(FILTER_PROMPT.format(query=query, mode=mode, items=listing),
                                         purpose="ctx_filter", default={"items": []}, session_id=sid)
        except Exception:  # noqa: BLE001
            data = {"items": []}
        for it in (data or {}).get("items", []) if isinstance(data, dict) else []:
            if isinstance(it, dict) and it.get("id"):
                scored[str(it["id"])] = {"score": int(it.get("score", 0) or 0), "use": it.get("use", "")}
        if scored:
            used_ai_filter = True
            how = "AI 精筛（深度精读）"
    # 未触发 AI 精筛或存在本地候选项时：走零成本本地多信号关键词/向量打分（绝不把 mock_embed 当真实向量，且 allow_cloud=False 绝不发云端嵌入）
    unscored = [c for c in cands if c["id"] not in scored]
    if unscored:
        use_real_vec = _kb_mod.has_real_embed_model(allow_cloud=True)
        vec_scored_ids: set[str] = set()
        if use_real_vec:
            emb_llm = llm_for("embed")
            emb_is_cloud = _reg.is_cloud_model(emb_llm.model)
            embed_safe = [c for c in unscored if (not emb_is_cloud) or c.get("allow_cloud", True)]
            if embed_safe:
                try:
                    q_real = q_real_vec
                    if q_real is None:
                        q_res = await emb_llm.embed([query])
                        q_real = q_res[0] if q_res else None
                    if q_real is not None:
                        c_vecs = await emb_llm.embed([c["title"] + " " + c["text"][:300] for c in embed_safe])
                        if c_vecs and len(c_vecs) == len(embed_safe):
                            for c, v in zip(embed_safe, c_vecs):
                                s = cosine(q_real, v)
                                scored[c["id"]] = {"score": 3 if s > 0.6 else 2 if s > 0.4 else 1 if s > 0.25 else 0, "use": "证据"}
                                vec_scored_ids.add(c["id"])
                except Exception:  # noqa: BLE001
                    vec_scored_ids.clear()
        for c in unscored:
            if c["id"] not in vec_scored_ids:
                ls = _kb_mod.local_rerank_score(query, c.get("text") or "", title=c.get("title") or "")
                scored[c["id"]] = {"score": 3 if ls >= 5.5 else 2 if ls >= 2.2 else 1 if ls >= 0.8 else 0, "use": "证据"}
        if not used_ai_filter:
            how = "本地关键词多信号精排（零额外 LLM 调用）"
    elif not used_ai_filter:
        how = "本地关键词多信号精排（零额外 LLM 调用）"
    for c in cands:
        sc = scored.get(c["id"], {"score": 1, "use": ""})
        c["score"], c["use"] = sc["score"], sc["use"]
        if c.get("explicit") and c["score"] < 2:
            c["score"] = 2
            c["use"] = c["use"] or "证据"
    kept = sorted([c for c in cands if c["score"] >= 2], key=lambda c: -c["score"])
    title_only = [c for c in cands if c["score"] == 1]
    dropped = [c for c in cands if c["score"] <= 0]
    stages.append({"name": how, "count": len(kept), "detail": f"保留 {len(kept)} · 仅标题 {len(title_only)} · 丢弃 {len(dropped)}",
                   "ms": int((time.perf_counter() - t0) * 1000)})

    # ---------- ④ 压缩（日常默认本地围绕关键词零成本截窗；深度精读模式按需调用定向压缩）
    t0 = time.perf_counter()
    before = sum(count_tokens(c["text"]) for c in kept)
    long_items = [c for c in kept if count_tokens(c["text"]) > 160 and ((not filter_is_cloud) or c.get("allow_cloud", True))]
    if long_items and enable_ai_compress:
        blocks = "\n".join(f"### {c['id']}\n{excerpt_around_query(c['text'], query, 500)}" for c in long_items)
        try:
            retrieval_llm_calls += 1
            comp = await filter_llm.json(COMPRESS_PROMPT.format(query=query, blocks=blocks), purpose="ctx_compress",
                                         default={}, session_id=sid)
        except Exception:  # noqa: BLE001
            comp = {}
        if isinstance(comp, dict):
            for c in long_items:
                if isinstance(comp.get(c["id"]), str) and comp[c["id"]].strip():
                    c["text"] = comp[c["id"]].strip()
    for c in kept:
        c["text"] = excerpt_around_query(c["text"], query, 220)
    after = sum(count_tokens(c["text"]) for c in kept)
    stages.append({"name": "面向问题压缩", "count": after, "unit": "tokens", "detail": f"{before} → {after}",
                   "ms": int((time.perf_counter() - t0) * 1000)})

    # ---------- ⑤ 保底项（L1→L2 冲突裁决 + 分学科精准路由）
    protected: list[dict] = []
    learner_txt = ""
    resolved_subject: str | None = None
    applied_habits: list[dict[str, Any]] = []
    if not is_incognito:
        try:
            from ..learn import learner
            resolved_subject = _clean_graph_subject_name(seeds[0].get("subject")) if seeds else None
            if not resolved_subject:
                cand_topic = re.sub(r"^(?:学习|补短板|巩固|复习|跨科)\s*[·：:]\s*", "", str(session.get("topic") or session.get("title") or "")).strip()
                if cand_topic and not re.match(r"^(?:新对话|学习会话|导师会话|费曼会话|出题会话|精读会话|AI\s*对话|对话|临时无痕对话)$", cand_topic, re.I):
                    resolved_subject = _clean_graph_subject_name(cand_topic) or cand_topic[:24]
            learner_txt = learner.teaching_instruction(
                resolved_subject,
                task_kind="teach",
                mode=mode,
                lang=lang_code,
                visual_level=cur_visual,
            )
            applied_habits = learner.select_active_habits(
                resolved_subject,
                mode=mode,
                task_kind="teach",
                visual_level=cur_visual,
            )
            protected.append({"title": f"学习者画像（{resolved_subject or '通用'} · {mode}）", "kind": "learner"})
        except Exception:  # noqa: BLE001
            log.debug("Failed building learner instruction/habits in context", exc_info=True)
    graph_txt, zpd_names = "", []
    seed_ids = [s["id"] for s in seeds]
    if seed_ids:
        try:
            from ..graph import graph
            sub_g = graph.subgraph(seed_ids, k=8)
            # 过滤合集容器伪节点与同名重复节点，避免无关大包名挤爆上下文
            dedup_nodes, seen_gn = [], set()
            from ..vault import store as _vstore_g
            for nd in sub_g.get("nodes") or []:
                if nd.get("note_path") and _vstore_g.is_isolated_path(nd.get("note_path")):
                    continue
                nm = str(nd.get("name") or "").strip()
                if not nm or _PACK_CONTAINER_RE.search(nm) or nm.casefold() in seen_gn:
                    continue
                seen_gn.add(nm.casefold())
                dedup_nodes.append(nd)
            keep_gids = {nd["id"] for nd in dedup_nodes}
            dedup_links, seen_gl = [], set()
            for lk in sub_g.get("links") or []:
                if lk.get("src") not in keep_gids or lk.get("dst") not in keep_gids:
                    continue
                lkey = (lk["src"], lk["dst"], lk.get("type"))
                if lkey in seen_gl:
                    continue
                seen_gl.add(lkey)
                dedup_links.append(lk)
            graph_txt = graph.serialize_compact({"nodes": dedup_nodes, "links": dedup_links})
            if mode == "tutor":
                zpd_ids = graph.zpd(seed_ids, hops=int(hs["extension"].get("hops", 1)))
                raw_zpd = [(graph.get_concept(i) or {}).get("name", "") for i in zpd_ids]
                zpd_names = list(dict.fromkeys(
                    nm.strip() for nm in raw_zpd
                    if nm and nm.strip() and not _PACK_CONTAINER_RE.search(nm)
                ))
            protected.append({"title": f"知识网子图（{len(seed_ids)} 个种子概念）", "kind": "graph"})
        except Exception:  # noqa: BLE001
            pass
    wrong_txt = ""
    raw_wrong = int(hs.get("interleave_wrong", 2))
    # 冲突裁决：feynman / reading / 无痕模式严禁错题穿插打断思路或泄漏历史记录
    n_wrong = raw_wrong if mode == "tutor" else min(1, raw_wrong) if mode in ("chat", "quiz") else 0
    if n_wrong and seed_ids and not is_incognito:
        try:
            from ..learn import exercises
            picks = exercises.pick_interleave(seed_ids, k=n_wrong)
            if picks:
                wrong_txt = "\n".join(f"- {p['question'].get('stem', '')}（{p.get('reason', '')}）" for p in picks)
                for p in picks:
                    protected.append({"title": f"错题：{truncate_tokens(p['question'].get('stem', ''), 30)}", "kind": "wrong"})
        except Exception:  # noqa: BLE001
            pass

    # ---------- 记忆 + 会话级冻结前缀快照（Hermes Frozen Snapshot v2 + Delta 增量）
    kb_dir_lines = [
        f"- {km['name']}" + (f"：{km['description'][:48]}" if km.get("description") else "")
        for km in mounted_kbs_meta[:6]
    ]
    mounted_kbs_block = ("<mounted_kbs>\n" + "\n".join(kb_dir_lines) + "\n</mounted_kbs>") if kb_dir_lines else ""
    mounted_kb_ids = [str(km["id"]) for km in mounted_kbs_meta[:6]]

    mem_txt, mem_tools, mem_items = "", [], []
    mem_fallback = None
    mem_sid = (session.get("memory_strategy") or hs.get("default_memory", "v6")).lower()
    existing_fp = (session.get("meta") or {}).get("frozen_prefix")
    fp_reused = (
        isinstance(existing_fp, dict)
        and existing_fp.get("version") in (1, 2)
        and str(existing_fp.get("strategy") or "").lower() == mem_sid
        and str(existing_fp.get("lang_code") or lang_code) == lang_code
        and not existing_fp.get("stale")
    )
    new_fp: dict | None = None
    frozen_learner_txt = ""
    frozen_mem_txt = ""
    frozen_mounted_kbs_block = ""
    mounted_kbs_delta_block = ""
    frozen_ids: set[str] = set()
    learner_delta = ""
    if not mem_enabled:
        if fp_reused:
            frozen_learner_txt = "" if is_incognito else str(existing_fp.get("learner") or "")
            learner_delta = "" if is_incognito else _compute_learner_delta(frozen_learner_txt, learner_txt)
            frozen_mounted_kbs_block = str(existing_fp.get("mounted_kbs_block") or "")
            frozen_kb_ids = [str(x) for x in (existing_fp.get("mounted_kb_ids") or []) if x]
            if mounted_kb_ids != frozen_kb_ids:
                if kb_dir_lines:
                    mounted_kbs_delta_block = "<mounted_kbs_delta>\n" + "\n".join(kb_dir_lines) + "\n</mounted_kbs_delta>"
                elif frozen_kb_ids:
                    mounted_kbs_delta_block = "<mounted_kbs_delta>已取消挂载参考库</mounted_kbs_delta>"
        else:
            frozen_learner_txt = "" if is_incognito else (truncate_tokens(learner_txt, slots["learner"]) if learner_txt else "")
            frozen_mounted_kbs_block = mounted_kbs_block
            init_subj = resolved_subject or (_clean_graph_subject_name(seeds[0].get("subject")) if seeds else "")
            new_fp = {
                "version": 2,
                "strategy": mem_sid,
                "lang_code": lang_code,
                "subject": init_subj or "",
                "learner": frozen_learner_txt,
                "core_memory": "",
                "frozen_ids": [],
                "mounted_kbs_block": mounted_kbs_block,
                "mounted_kb_ids": mounted_kb_ids,
                "created": db.now(),
            }
    else:
        try:
            from ..memory import strategies
            strat = strategies.get_strategy(mem_sid)
            if fp_reused:
                frozen_learner_txt = str(existing_fp.get("learner") or "")
                frozen_mem_txt = str(existing_fp.get("core_memory") or "")
                frozen_ids = {str(x) for x in (existing_fp.get("frozen_ids") or []) if x}
                learner_delta = _compute_learner_delta(frozen_learner_txt, learner_txt)
                frozen_mounted_kbs_block = str(existing_fp.get("mounted_kbs_block") or "")
                frozen_kb_ids = [str(x) for x in (existing_fp.get("mounted_kb_ids") or []) if x]
                if mounted_kb_ids != frozen_kb_ids:
                    if kb_dir_lines:
                        mounted_kbs_delta_block = "<mounted_kbs_delta>\n" + "\n".join(kb_dir_lines) + "\n</mounted_kbs_delta>"
                    elif frozen_kb_ids:
                        mounted_kbs_delta_block = "<mounted_kbs_delta>已取消挂载参考库</mounted_kbs_delta>"
            else:
                frozen_learner_txt = truncate_tokens(learner_txt, slots["learner"]) if learner_txt else ""
                max_fp_chars = int(hs.get("frozen_memory_chars", 1800) or 1800)
                try:
                    raw_frozen_mem, frozen_id_list = strat.frozen_snapshot(max_chars=max_fp_chars)
                    frozen_mem_txt = _dedupe_memory_block(raw_frozen_mem, [frozen_learner_txt, user_memory_md])
                except Exception:  # noqa: BLE001
                    frozen_mem_txt, frozen_id_list = "", []
                frozen_ids = {str(x) for x in frozen_id_list if x}
                frozen_mounted_kbs_block = mounted_kbs_block
                init_subj = resolved_subject or (_clean_graph_subject_name(seeds[0].get("subject")) if seeds else "")
                new_fp = {
                    "version": 2,
                    "strategy": mem_sid,
                    "lang_code": lang_code,
                    "subject": init_subj or "",
                    "learner": frozen_learner_txt,
                    "core_memory": frozen_mem_txt,
                    "frozen_ids": list(frozen_id_list),
                    "mounted_kbs_block": mounted_kbs_block,
                    "mounted_kb_ids": mounted_kb_ids,
                    "created": db.now(),
                }

            # V6 已在 context.py 单独拥有 <learner>/<knowledge_graph>/<wrong_questions> 槽位，避免在 <memory> 内重复拼接；
            # 同时通过 exclude_ids 跳过已冻结在静态前缀中的核心记忆条目，避免重复全价计费。
            if mem_sid == "v6" and hasattr(strat, "retrieve_memory_only"):
                pack = await strat.retrieve_memory_only(query, budget=slots["memory"], session_id=sid, exclude_ids=frozen_ids)
            else:
                pack = await strat.retrieve(query, budget=slots["memory"], session_id=sid)
                if frozen_ids and pack.items and all(str(it.get("id") or "") in frozen_ids for it in pack.items):
                    # 检索命中的所有条目已完整存在于静态冻结前缀中，免去尾部动态重复注入
                    pack.text = ""
                    pack.tokens = 0
            mem_txt, mem_tools, mem_items = pack.text, list(pack.tools or []), pack.items
        except Exception as e:  # noqa: BLE001
            if not frozen_learner_txt and learner_txt:
                frozen_learner_txt = truncate_tokens(learner_txt, slots["learner"])
            # 实验室基线策略异常时严禁跨读日常 V6 造成交叉污染，仅降级到隔离的 v0
            fb_sid = "v0"
            try:
                from ..memory import strategies
                pack = await strategies.get_strategy(fb_sid).retrieve(query, budget=slots["memory"], session_id=sid)
                mem_txt, mem_tools, mem_items = pack.text, list(pack.tools or []), pack.items
            except Exception:  # noqa: BLE001
                fb_sid = "v0"
            mem_fallback = {
                "from": mem_sid,
                "to": fb_sid,
                "error_type": type(e).__name__,
                "notice_code": "ERR_MEM_FALLBACK_RETRIEVE",
                "params": {"from": mem_sid.upper(), "to": fb_sid.upper(), "error_type": type(e).__name__},
                "reason": "ERR_MEM_FALLBACK_RETRIEVE",
            }

    # ---------- ⑥ 预算分配与组装
    sources: list[dict] = []
    ev_lines, sum_lines, used_ev, used_sum = [], [], 0, 0
    seen_sum_titles: set[str] = set()
    for c in kept:
        clean_txt = _clean_context_snippet(c["text"], c["title"])
        if not clean_txt:
            continue
        t = count_tokens(clean_txt)
        if c["type"] == "summary":
            tk = str(c["title"] or "").strip().casefold()
            if tk in seen_sum_titles or used_sum + t > slots["summaries"]:
                continue
            seen_sum_titles.add(tk)
            sum_lines.append(f"- {c['title']}：{clean_txt}")
            used_sum += t
        else:
            if used_ev + t > slots["evidence"]:
                c["score"] = 1
                title_only.append(c)
                continue
            n = len(sources) + 1
            kb_nm = str(c.get("kb_name") or "").strip()
            if c["type"] == "kb":
                if lang_code == "en":
                    role_tag = f"[Reference KB: {kb_nm}]" if kb_nm else "[Reference KB]"
                else:
                    role_tag = f"[教材/参考库: {kb_nm}]" if kb_nm else "[教材/参考库]"
            else:
                role_tag = "[Personal Note]" if lang_code == "en" else "[个人笔记]"
            sources.append({
                "n": n,
                "title": c["title"],
                "text": clean_txt,
                "type": c["type"],
                "kb_name": kb_nm,
                "authority": "reference_kb" if c["type"] == "kb" else "personal_note",
                "ref": c["ref"],
            })
            ev_lines.append(f"[{n}] {role_tag} {c['title']}：{clean_txt}")
            used_ev += t
    # 分层前缀 + Hermes 会话级冻结快照：
    # 1) 冻结的学习者画像（<learner>）与核心记忆块（<study_memory>）归入静态系统前缀，整会话字节 100% 不变、吃满 KV 缓存；
    # 2) 会话内画像变化（<learner_delta>）与本轮新增/话题相关动态上下文留作尾部增量块，同主题追问时自动做增量瘦身。
    learner_static = f"<learner>\n{truncate_tokens(frozen_learner_txt, slots['learner'])}\n</learner>" if frozen_learner_txt else ""
    frozen_memory_static = f"<study_memory>\n{frozen_mem_txt}\n</study_memory>" if frozen_mem_txt else ""
    mounted_kbs_static = frozen_mounted_kbs_block

    # 结构化短状态注入（仅含状态与缺失条件，绝不塞全文）
    concept_state_lines: list[str] = []
    try:
        from ..graph import graph as _g
        for sc in seeds[:6]:
            req = _g.compute_mastery_requirements(sc["id"], sc)
            u_flag = "理解✓" if req["dialogue_understood"] else "未确认理解"
            n_flag = "笔记✓" if req["note_written"] else "未写笔记"
            d_flag = "·有错题欠债" if req["has_debt"] else ""
            concept_state_lines.append(f"- {sc.get('name', '')}: {req['behavior_stage']} ({u_flag}, {n_flag}{d_flag})")
    except Exception:  # noqa: BLE001
        pass

    full_parts: list[str] = []
    if learner_delta:
        full_parts.append(f"<learner_delta>\n{truncate_tokens(learner_delta, 120)}\n</learner_delta>")
    user_md_block = ""
    if user_memory_md:
        eff_user_md = _filter_user_archive_for_mode(user_memory_md, mode=mode, visual_level=cur_visual)
        if eff_user_md:
            if lang_code == "en":
                umd_hdr = "Learner-maintained study memory archive (MEMORY.md; highest priority for personal facts/background, while active L1 mode rules and safety guardrails always take precedence over tone):"
            elif lang_code == "ja":
                umd_hdr = "学習者自身が編集した学習記憶アーカイブ（MEMORY.md・個人背景と事実は最優先。ただし進行手順は L1 モードと安全制約が優先されます）："
            else:
                umd_hdr = "学习者亲手维护的学习记忆档案（MEMORY.md；个人背景与长期事实以本档案为最高优先级，但语气偏好不覆盖当前 L1 教学模式与安全边界）："
            user_md_block = f"<user_memory_archive>\n{umd_hdr}\n{eff_user_md}\n</user_memory_archive>"
            full_parts.append(user_md_block)
    deduped_mem_txt = _dedupe_memory_block(mem_txt, [frozen_learner_txt, frozen_mem_txt, user_memory_md]) if mem_txt else ""
    mem_block = f"<memory>\n{truncate_tokens(deduped_mem_txt, slots['memory'])}\n</memory>" if deduped_mem_txt else ""
    if mem_block:
        full_parts.append(mem_block)
    cs_block = ("<concept_state>\n" + "\n".join(concept_state_lines) + "\n</concept_state>") if concept_state_lines else ""
    if cs_block:
        full_parts.append(cs_block)
    g_block = ""
    if graph_txt or zpd_names:
        g = truncate_tokens(graph_txt, slots["graph"])
        if zpd_names:
            g += "\n可拓展白名单：" + "、".join(zpd_names[:20])
        g_block = f"<knowledge_graph>\n{g}\n</knowledge_graph>"
        full_parts.append(g_block)
    sum_block = ("<summaries>\n" + "\n".join(sum_lines) + "\n</summaries>") if sum_lines else ""
    if sum_block:
        full_parts.append(sum_block)
    wrong_block = f"<wrong_questions>\n{truncate_tokens(wrong_txt, slots['wrong'])}\n</wrong_questions>" if wrong_txt else ""
    if wrong_block:
        full_parts.append(wrong_block)
    more_block = ""
    if title_only:
        dedup_more = list(dict.fromkeys(
            str(c["title"]).strip() for c in title_only
            if c.get("title") and not str(c.get("title")).startswith("临时归档演练")
        ))[:10]
        if dedup_more:
            more_block = "<more_titles>（可用 search_notes / search_kb / read_note 取回）" + "；".join(dedup_more) + "</more_titles>"
            full_parts.append(more_block)
    if mounted_kbs_delta_block:
        full_parts.append(mounted_kbs_delta_block)
    src_block = ("<sources>\n" + "\n".join(ev_lines) + "\n</sources>") if ev_lines else ""
    if src_block:
        full_parts.append(src_block)
    prereq_cue = _build_prereq_recency_cue(
        query,
        mode=mode,
        strict_mode=strict_mode,
        lang_code=lang_code,
        has_graph_context=bool(graph_txt or concept_state_lines),
    )
    if prereq_cue:
        full_parts.append(prereq_cue)

    # 构造同主题追问时的增量瘦身版本（省略前轮已投喂且未变化的记忆/概念状态/图谱/摘要/错题/前置提示，将重复长证据压缩为 1 行索引）
    compact_src_block = ""
    if sources:
        compact_lines = [f"[{s['n']}] {s['title']}（前轮已提供，如需原文细节请调 read_note/search_kb）" for s in sources]
        compact_src_block = "<sources>\n" + "\n".join(compact_lines) + "\n</sources>"

    prev_deliv = _DELIVERED.get(sid) or (session.get("meta") or {}).get("delivered_sigs")
    if not isinstance(prev_deliv, dict):
        prev_deliv = None
    user_md_sig = hashlib.sha1(user_md_block.encode("utf-8", "ignore")).hexdigest()[:12] if user_md_block else ""
    mem_sig = hashlib.sha1(mem_block.encode("utf-8", "ignore")).hexdigest()[:12] if mem_block else ""
    cs_sig = hashlib.sha1(cs_block.encode("utf-8", "ignore")).hexdigest()[:12] if cs_block else ""
    graph_sig = hashlib.sha1(g_block.encode("utf-8", "ignore")).hexdigest()[:12] if g_block else ""
    sum_sig = hashlib.sha1(sum_block.encode("utf-8", "ignore")).hexdigest()[:12] if sum_block else ""
    wrong_sig = hashlib.sha1(wrong_block.encode("utf-8", "ignore")).hexdigest()[:12] if wrong_block else ""
    mkb_sig = hashlib.sha1(mounted_kbs_delta_block.encode("utf-8", "ignore")).hexdigest()[:12] if mounted_kbs_delta_block else ""
    seed_sig = hashlib.sha1("|".join(sorted(seed_ids)).encode("utf-8", "ignore")).hexdigest()[:12] if seed_ids else ""
    src_refs = [str(s["ref"]) for s in sources]

    can_delta = (
        bool(hs.get("delta_context", True))
        and prev_deliv is not None
        and prev_deliv.get("compacted_upto") == cur_compacted
        and not strict_mode
        and not wants_verbatim
    )
    delta_parts: list[str] = []
    if learner_delta:
        delta_parts.append(f"<learner_delta>\n{truncate_tokens(learner_delta, 120)}\n</learner_delta>")

    # 缓存同主题追问瘦身版（仅保留 learner_delta + 1 行 <sources> 索引，不再重复发送前轮已投喂的 memory/concept_state/prereq_check）
    slim_parts_for_cache: list[str] = []
    if learner_delta:
        slim_parts_for_cache.append(f"<learner_delta>\n{truncate_tokens(learner_delta, 120)}\n</learner_delta>")
    if compact_src_block and count_tokens(compact_src_block) < count_tokens(src_block):
        slim_parts_for_cache.append(compact_src_block)
    elif src_block:
        slim_parts_for_cache.append(src_block)

    delta_applied = False
    prereq_emitted_this_turn = False
    if can_delta:
        if user_md_block:
            if user_md_sig != prev_deliv.get("user_md_sig"):
                delta_parts.append(user_md_block)
            else:
                delta_applied = True
        elif prev_deliv.get("user_md_sig"):
            clear_note = (
                "<user_memory_archive>Learner cleared, reset, or paused custom MEMORY.md; do not rely on earlier custom archive entries.</user_memory_archive>"
                if lang_code == "en"
                else "<user_memory_archive>学习者已清空、重置或暂停自定义 MEMORY.md，不再沿用此前手动档案内容。</user_memory_archive>"
            )
            delta_parts.append(clear_note)
            delta_applied = True
        if mem_block:
            if mem_sig != prev_deliv.get("mem_sig"):
                delta_parts.append(mem_block)
            else:
                delta_applied = True
        if cs_block:
            if cs_sig != prev_deliv.get("concept_state_sig"):
                delta_parts.append(cs_block)
            else:
                delta_applied = True
        if g_block and graph_sig != prev_deliv.get("graph_sig"):
            delta_parts.append(g_block)
        elif g_block:
            delta_applied = True
        if sum_block and sum_sig != prev_deliv.get("sum_sig"):
            delta_parts.append(sum_block)
        elif sum_block:
            delta_applied = True
        if wrong_block and wrong_sig != prev_deliv.get("wrong_sig"):
            delta_parts.append(wrong_block)
        elif wrong_block:
            delta_applied = True
        if mounted_kbs_delta_block:
            if mkb_sig != prev_deliv.get("mounted_kbs_sig"):
                delta_parts.append(mounted_kbs_delta_block)
            else:
                delta_applied = True
        if src_block:
            prev_seen_refs = set(prev_deliv.get("seen_source_refs") or prev_deliv.get("source_refs") or [])
            if src_refs and prev_seen_refs and all(r in prev_seen_refs for r in src_refs) and compact_src_block and count_tokens(compact_src_block) < count_tokens(src_block):
                delta_parts.append(compact_src_block)
                delta_applied = True
            elif src_refs and prev_seen_refs and any(r in prev_seen_refs for r in src_refs):
                mixed_lines = [
                    (
                        f"[{s['n']}] {s['title']}（前轮已提供，如需原文细节请调 read_note/search_kb）"
                        if str(s["ref"]) in prev_seen_refs
                        else ev_lines[idx]
                    )
                    for idx, s in enumerate(sources)
                ]
                mixed_src_block = "<sources>\n" + "\n".join(mixed_lines) + "\n</sources>"
                if count_tokens(mixed_src_block) < count_tokens(src_block):
                    delta_parts.append(mixed_src_block)
                    delta_applied = True
                else:
                    delta_parts.append(src_block)
            else:
                delta_parts.append(src_block)
        if more_block and not delta_applied:
            delta_parts.append(more_block)
        if prereq_cue:
            prev_prereq = bool(prev_deliv.get("prereq_cue_emitted"))
            seed_changed = bool(seed_sig and seed_sig != prev_deliv.get("seed_sig"))
            if (not prev_prereq) or seed_changed:
                delta_parts.append(prereq_cue)
                prereq_emitted_this_turn = True
            else:
                delta_applied = True
    else:
        if prereq_cue:
            prereq_emitted_this_turn = True

    from .prompts import resolve_reply_language
    lang_code, _ = resolve_reply_language(session_settings=session.get("settings") or {}, hs=hs)
    full_dynamic = _format_dynamic_block(full_parts, lang_code)
    slim_dynamic_cache = _format_dynamic_block(slim_parts_for_cache, lang_code)
    if delta_applied and delta_parts:
        dynamic = _format_dynamic_block(delta_parts, lang_code)
    elif delta_applied and not delta_parts:
        dynamic = ""
    else:
        dynamic = full_dynamic
        delta_applied = False

    full_dyn_tokens = count_tokens(full_dynamic)
    eff_dyn_tokens = count_tokens(dynamic)
    delta_saved_tokens = max(0, full_dyn_tokens - eff_dyn_tokens) if delta_applied else 0
    cache_slim_saved = max(0, full_dyn_tokens - count_tokens(slim_dynamic_cache))

    prev_seen_for_persist = (
        list(prev_deliv.get("seen_source_refs") or prev_deliv.get("source_refs") or [])
        if (prev_deliv and prev_deliv.get("compacted_upto") == cur_compacted)
        else []
    )
    merged_seen_refs = list(dict.fromkeys([*prev_seen_for_persist, *src_refs]))[-48:]
    deliv_sigs_persist = {
        "user_md_sig": user_md_sig,
        "mem_sig": mem_sig,
        "concept_state_sig": cs_sig,
        "graph_sig": graph_sig,
        "sum_sig": sum_sig,
        "wrong_sig": wrong_sig,
        "mounted_kbs_sig": mkb_sig,
        "seed_sig": seed_sig,
        "prereq_cue_emitted": bool(prereq_emitted_this_turn or (prev_deliv and prev_deliv.get("prereq_cue_emitted") and prev_deliv.get("compacted_upto") == cur_compacted)),
        "source_refs": src_refs,
        "seen_source_refs": merged_seen_refs,
        "compacted_upto": cur_compacted,
    }
    _DELIVERED[sid] = {
        "qvec": qvec,
        **deliv_sigs_persist,
        "ts": time.time(),
    }
    if len(_DELIVERED) > 64:
        oldest_d = sorted(_DELIVERED.items(), key=lambda kv: float(kv[1].get("ts") or 0))[: len(_DELIVERED) - 64]
        for k_old, _ in oldest_d:
            _DELIVERED.pop(k_old, None)

    tok = {"learner": count_tokens(frozen_learner_txt), "frozen_memory": count_tokens(frozen_mem_txt),
           "memory": count_tokens(mem_txt), "graph": count_tokens(graph_txt),
           "summaries": used_sum, "evidence": used_ev, "wrong": count_tokens(wrong_txt)}
    stages.append({"name": "预算分配与组装", "count": eff_dyn_tokens, "unit": "tokens",
                   "detail": f"总预算 {total} · 历史 {slots['history']}" + (f" · 增量省 {delta_saved_tokens}t" if delta_saved_tokens else "")})
    report = {
        "query": query, "cached": False, "delta_mode": delta_applied, "delta_saved_tokens": delta_saved_tokens,
        "deep_reading": deep_reading, "retrieval_llm_calls": retrieval_llm_calls,
        "stages": stages,
        "kept": [{"id": c["id"], "title": c["title"], "type": c["type"], "score": c["score"], "use": c.get("use", "")} for c in kept],
        "title_only": [{"id": c["id"], "title": c["title"], "type": c["type"]} for c in title_only],
        "dropped": [{"id": c["id"], "title": c["title"], "type": c["type"]} for c in dropped],
        "protected": protected,
        "memory": {"strategy": session.get("memory_strategy") or hs.get("default_memory"), "items": mem_items[:12]},
        "resolved_subject": resolved_subject or "",
        "applied_habits": applied_habits,
        "frozen_prefix": {
            "active": bool(frozen_learner_txt or frozen_mem_txt),
            "reused": fp_reused,
            "frozen_memory_items": len(frozen_ids),
            "frozen_memory_tokens": count_tokens(frozen_mem_txt),
            "learner_delta": bool(learner_delta),
        },
        "memory_fallback": mem_fallback,
        "memory_disabled": not mem_enabled,
        "incognito": is_incognito,
        "tokens": tok, "slots": slots, "seeds": [s["name"] for s in seeds], "zpd": zpd_names,
        "used_learning_bg": bool(frozen_learner_txt or frozen_mem_txt or user_md_block or mem_txt or concept_state_lines or wrong_txt),
        "ms": int((time.perf_counter() - t_all) * 1000),
    }
    res = ContextResult(
        dynamic,
        sources,
        report,
        slots["history"],
        mem_tools,
        zpd_names,
        seed_ids,
        learner_static=learner_static,
        frozen_memory_static=frozen_memory_static,
        mounted_kbs_static=mounted_kbs_static,
        frozen_prefix=new_fp,
        delta_dynamic=slim_dynamic_cache if cache_slim_saved > 0 else None,
        delta_saved_tokens=cache_slim_saved,
        delivered_sigs=deliv_sigs_persist,
    )
    _CACHE[sid] = {"qvec": qvec, "result": res, "ts": time.time(), "scope": cache_scope, "compacted_upto": cur_compacted}
    # 限制本地上下文缓存条目上限（LRU 清理），防止长运行内存无限增长
    if len(_CACHE) > 64:
        oldest = sorted(_CACHE.items(), key=lambda kv: float(kv[1].get("ts") or 0))[: len(_CACHE) - 64]
        for k_old, _ in oldest:
            _CACHE.pop(k_old, None)
    return res


def invalidate(session_id: str) -> None:
    """标记该会话缓存失效（下次 build 重算，但保留最近一轮流水线报告供知识包面板查看）。"""
    c = _CACHE.get(session_id)
    if c is not None:
        c["stale"] = True


def invalidate_all() -> None:
    for c in _CACHE.values():
        c["stale"] = True
    _DELIVERED.clear()


invalidate_cache = invalidate_all


def last_report(session_id: str) -> dict | None:
    c = _CACHE.get(session_id)
    return c["result"].report if c else None


def parse_items(text: str):  # 便于测试
    return parse_json(text, {})
