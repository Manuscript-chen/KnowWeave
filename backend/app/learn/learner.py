"""学习者模型：学习画像、紧凑教学指令、学习信号、教学策略多臂老虎机（Thompson 采样）、讲解自适应。

参考《自适应教学方案》§3：能力维度（逐学科 θ）+ 方法偏好（可被用户修改）；
方法偏好不当作固定标签，而是作为可试验的"教学策略组合"，用实际学习效果（奖励）决定。
"""
from __future__ import annotations

import difflib
import logging
import math
import random
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from .. import config, db
from ..errors import DomainValueError
from ..util import count_tokens, truncate_tokens

log = logging.getLogger("kw.learn")

# ---------------------------------------------------------------- 画像
PREF_OPTIONS: dict[str, dict[str, str]] = {
    "order": {"inductive": "先例子后定义", "deductive": "先定义后例子", "custom": "按自定义切入顺序"},
    "way": {"socratic": "苏格拉底提问", "lecture": "直接讲授", "analogy": "类比为主", "derivation": "推导为主", "custom": "按自定义互动方式"},
    "form": {"text": "文字为主", "visual": "图解为主", "formula": "公式为主", "code": "代码为主", "custom": "按自定义表达形式"},
    "pace": {"slow": "慢", "normal": "中", "fast": "快"},
    "length": {"brief": "精简", "standard": "标准", "detailed": "详尽"},
}

DEFAULT_PROFILE: dict[str, Any] = {
    "name": "同学",
    "stage": "",
    "grade": "",
    "major": "",
    "learning_tracks": [],
    "goal": "",
    "abilities": {},
    "prefs": {
        "order": "inductive",
        "way": "lecture",
        "form": "text",
        "pace": "normal",
        "length": "standard",
        "custom_note": "",
        "auto_adapt_habits": True,
    },
    "strengths": [],
    "weaknesses": [],
    "daily_minutes": 60,
}

PROFILE_KEYS = tuple(DEFAULT_PROFILE.keys())
_READONLY_PROFILE_KEYS = ("learning_stats", "habit_budget")
GLOBAL_SUBJECT = "_global"          # 未指定学科时的老虎机分组
GLOBAL_HABIT_SUBJECT = "global"     # 分学科讲解习惯的通用底线分组
MAX_GLOBAL_ENABLED_HABITS = 3
MAX_SUBJECT_ENABLED_HABITS = 4
MAX_HABIT_SLOTS = 8                 # 单组生效习惯有界结构化槽位硬上限（5–8 槽）
MAX_HABIT_RULE_CHARS = 96           # 单条习惯规则最大字数上限
MAX_HABIT_TOTAL_CHARS = 520         # 单组启用习惯总字数硬上限
MAX_TOTAL_HABITS = 32
MAX_SIGNAL_LOG = 200
CANONICAL_HABIT_SLOTS: tuple[str, ...] = (
    "切入顺序",
    "互动方式",
    "表达形式",
    "代码规范",
    "随堂检验",
    "节奏深度",
    "目标偏好",
    "专属习惯",
)
_SLOT_ALIAS_MAP: dict[str, str] = {
    "互动检验": "随堂检验",
    "巩固检验": "随堂检验",
    "AI 习惯校准": "专属习惯",
    "自适应习惯": "专属习惯",
    "学习者自述": "专属习惯",
}

_HABIT_ORIGINS = {"manual", "ai_observed", "preset"}
_HABIT_FAMILY_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"嵌入式|stm32|单片机|mcu|硬件|数字逻辑|数字电路|模拟电路|模电|数电|verilog|fpga|gpio|dma|nvic|寄存器|电路", re.I), "embedded_hw"),
    (re.compile(r"数学|高数|微积分|线代|线性代数|概率|数理统计|统计学|实变|泛函|抽象代数|群论|拓扑|微分方程|复变|离散数学|数值分析|运筹|建模|傅里叶|泰勒", re.I), "math"),
    (re.compile(r"计算机|算法|数据结构|操作系统|组成原理|计网|计算机网络|数据库|sql|编译|python|java|rust|c\+\+|c语言|指针|软件|机器学习|密码学|并发|系统底层|编程", re.I), "cs"),
    (re.compile(r"物理|力学|电磁|热力学|光学|量子|相对论", re.I), "physics"),
    (re.compile(r"自动控制|控制原理|pid|信号与系统|通信原理", re.I), "control_signal"),
    (re.compile(r"英语|英文|雅思|托福|四六级|考研英语", re.I), "english"),
    (re.compile(r"日语|日文|jlpt", re.I), "japanese"),
    (re.compile(r"语文|文学|古文|现代文|中文写作", re.I), "chinese_lit"),
    (re.compile(r"历史|政治|哲学", re.I), "history_pol_phil"),
    (re.compile(r"化学|有机化学|无机化学|物理化学", re.I), "chemistry"),
    (re.compile(r"生物|分子生物|细胞|遗传|医学|生理", re.I), "biology_med"),
    (re.compile(r"经济|宏观|微观|金融|衍生品|会计|财务|管理学", re.I), "econ_finance"),
    (re.compile(r"法学|民法|刑法|宪法|法考", re.I), "law"),
    (re.compile(r"心理|认知偏差|认知心理", re.I), "psychology"),
    (re.compile(r"音乐|乐理|和声|美术|艺术", re.I), "music_art"),
]
_NON_SUBJECT_NOISE_RE = re.compile(
    r"我的笔记|本地内置讲义|知识库|教材|扩展库|专项|合集|跨学科思想|延伸专题|学习资料|学习路线|模块|术语表|练习册|讲义|最优化库|核心$|wikibooks|oi-wiki|kuphaldt|[：:/（）()]",
    re.I,
)


def _normalize_habit_subject(raw: str | None) -> str:
    s = str(raw or "").strip()
    if not s or s.lower() in ("global", "_global", "all", "通用", "通用底线", "全部", "全局", "默认"):
        return GLOBAL_HABIT_SUBJECT
    s = re.sub(r"(?:知识库|教材与讲义库|教材库|扩展库|专项教材库)$", "", s).strip()
    return (s or GLOBAL_HABIT_SUBJECT)[:32]


def _habit_subject_family(subject: str | None) -> str:
    s = _normalize_habit_subject(subject)
    if s == GLOBAL_HABIT_SUBJECT:
        return GLOBAL_HABIT_SUBJECT
    for pat, fam in _HABIT_FAMILY_PATTERNS:
        if pat.search(s):
            return fam
    return s.lower()


def _subject_matches(rule_subject: str | None, query_subject: str | None) -> bool:
    rs = _normalize_habit_subject(rule_subject)
    if rs == GLOBAL_HABIT_SUBJECT:
        return True
    if not query_subject:
        return False
    qs = _normalize_habit_subject(query_subject)
    if qs == GLOBAL_HABIT_SUBJECT:
        return False
    if rs.lower() == qs.lower() or rs.lower() in qs.lower() or qs.lower() in rs.lower():
        return True
    rf = _habit_subject_family(rs)
    qf = _habit_subject_family(qs)
    return bool(rf and qf and rf == qf)


def _norm_rule_text_core(text: str) -> str:
    return re.sub(r"[\s，。、；;：:！？!?\-—_·()（）\[\]「」\"'“”]+", "", str(text or "")).lower()


def _char_bigrams(text: str) -> set[str]:
    core = _norm_rule_text_core(text)
    if len(core) < 2:
        return {core} if core else set()
    return {core[i:i + 2] for i in range(len(core) - 1)}


def _rules_near_duplicate(text_a: str, text_b: str) -> bool:
    ca, cb = _norm_rule_text_core(text_a), _norm_rule_text_core(text_b)
    if not ca or not cb:
        return False
    if ca == cb:
        return True
    if min(len(ca), len(cb)) >= 8 and (ca in cb or cb in ca):
        return True
    ba, bb = _char_bigrams(ca), _char_bigrams(cb)
    if not ba or not bb:
        return False
    inter = len(ba & bb)
    union = len(ba | bb)
    overlap = inter / max(1, min(len(ba), len(bb)))
    jaccard = inter / max(1, union)
    seq_ratio = difflib.SequenceMatcher(None, ca, cb).ratio()
    return jaccard >= 0.45 or overlap >= 0.58 or seq_ratio >= 0.62


def _canonical_habit_slot(raw_cat: str | None) -> str:
    cat = str(raw_cat or "").strip()[:24]
    if cat in CANONICAL_HABIT_SLOTS:
        return cat
    return _SLOT_ALIAS_MAP.get(cat, "专属习惯")


def _habit_decay_weight(updated_at: str | None, *, pinned: bool, origin: str, hits: int = 1) -> float:
    """计算习惯条目的遗忘衰减权重：锁定规则永不衰减（1.0）；未反复印证的 AI 观察规则按 21 天半衰期平滑衰减。"""
    if pinned:
        return 1.0
    base = 1.0 if origin == "manual" else (0.9 if origin == "preset" else 0.78)
    boost = min(0.22, max(0, int(hits or 1) - 1) * 0.06)
    dt = config.parse_utc_dt(updated_at)
    if dt is None:
        return round(min(1.0, base + boost), 3)
    age_days = max(0.0, (config.utc_now() - dt).total_seconds() / 86400.0)
    half_life = 45.0 if origin == "manual" else (30.0 if origin == "preset" else 21.0)
    decay = math.pow(0.5, age_days / half_life)
    return round(max(0.15, min(1.0, (base + boost) * decay)), 3)


def _rule_keep_priority(r: dict[str, Any]) -> tuple[int, int, float, int, int]:
    origin_rank = {"manual": 3, "preset": 2, "ai_observed": 1}.get(str(r.get("origin") or "manual"), 2)
    return (
        1 if r.get("pinned") else 0,
        origin_rank,
        float(r.get("decay_weight") or 0.5),
        1 if r.get("enabled", True) else 0,
        len(str(r.get("text") or "")),
    )


def _enforce_habit_bounds(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同时强制单组槽位上限（≤ MAX_HABIT_SLOTS）与全局启用总字数上限（≤ MAX_HABIT_TOTAL_CHARS），绝不禁用 pinned 条目。"""
    # 1) 单组槽位上限（按学科分组 ≤ MAX_HABIT_SLOTS）
    by_subj: dict[str, list[dict[str, Any]]] = {}
    for r in rules:
        by_subj.setdefault(r["subject"], []).append(r)
    for grp in by_subj.values():
        enabled = [r for r in grp if r.get("enabled", True)]
        if not enabled:
            continue
        pinned = [r for r in enabled if r.get("pinned")]
        unpinned = [r for r in enabled if not r.get("pinned")]
        unpinned.sort(key=_rule_keep_priority, reverse=True)
        used_slots = len(pinned)
        for r in unpinned:
            if used_slots + 1 <= MAX_HABIT_SLOTS:
                used_slots += 1
            else:
                r["enabled"] = False

    # 2) 全局启用总字数上限（≤ MAX_HABIT_TOTAL_CHARS，与 habit_budget_summary 口径严格对齐，绝不禁用 pinned 条目）
    all_enabled = [r for r in rules if r.get("enabled", True)]
    pinned_all = [r for r in all_enabled if r.get("pinned")]
    unpinned_all = [r for r in all_enabled if not r.get("pinned")]
    unpinned_all.sort(key=_rule_keep_priority, reverse=True)
    used_chars = sum(len(str(r.get("text") or "")) for r in pinned_all)
    for r in unpinned_all:
        r_len = len(str(r.get("text") or ""))
        if used_chars + r_len <= MAX_HABIT_TOTAL_CHARS:
            used_chars += r_len
        else:
            r["enabled"] = False
    return rules


def normalize_habit_rules(raw_rules: Any, *, dedupe: bool = True, enforce_bounds: bool = True) -> list[dict[str, Any]]:
    """规范化、强制有界槽位/字数上限并可选自动语义去重讲解习惯列表（向后兼容旧版 4 字段规则）。"""
    if not isinstance(raw_rules, list):
        return []
    cleaned: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    now_iso = db.now()
    for idx, item in enumerate(raw_rules[:MAX_TOTAL_HABITS + 16]):
        if not isinstance(item, dict):
            continue
        txt = str(item.get("text") or "").strip()[:MAX_HABIT_RULE_CHARS]
        if not txt:
            continue
        rid = str(item.get("id") or f"hab_{idx}")[:48]
        if rid in seen_ids:
            rid = f"{rid}_{idx}"[:48]
        seen_ids.add(rid)
        raw_origin = str(item.get("origin") or "").strip().lower()
        if raw_origin not in _HABIT_ORIGINS:
            if rid.startswith(("ai_auto_", "ai_obs_")):
                raw_origin = "ai_observed"
            elif rid.startswith(("pk_", "r_stage_", "cal_")):
                raw_origin = "preset"
            else:
                raw_origin = "manual"
        cat = str(item.get("category") or "专属习惯").strip()[:24] or "专属习惯"
        pinned = bool(item.get("pinned", False))
        hits = max(1, int(item.get("hits") or 1))
        upd = str(item.get("updated_at") or now_iso)[:32]
        cleaned.append({
            "id": rid,
            "subject": _normalize_habit_subject(item.get("subject")),
            "category": cat,
            "slot": _canonical_habit_slot(cat),
            "text": txt,
            "enabled": bool(item.get("enabled", True)),
            "origin": raw_origin,
            "pinned": pinned,
            "hits": hits,
            "decay_weight": _habit_decay_weight(upd, pinned=pinned, origin=raw_origin, hits=hits),
            "evidence": str(item.get("evidence") or "").strip()[:160],
            "updated_at": upd,
        })
    if not dedupe:
        out = cleaned[:MAX_TOTAL_HABITS]
        return _enforce_habit_bounds(out) if enforce_bounds else out

    deduped: list[dict[str, Any]] = []
    for r in cleaned:
        dup_idx = -1
        for i, kept in enumerate(deduped):
            if kept["subject"] == r["subject"] and _rules_near_duplicate(kept["text"], r["text"]):
                dup_idx = i
                break
        if dup_idx >= 0:
            # 保留优先级更高的那条；若两者中有 pinned 或 evidence，合并保留并累加命中次数
            prev = deduped[dup_idx]
            winner, loser = (r, prev) if _rule_keep_priority(r) > _rule_keep_priority(prev) else (prev, r)
            merged = dict(winner)
            if loser.get("pinned"):
                merged["pinned"] = True
            merged["hits"] = min(99, int(winner.get("hits") or 1) + int(loser.get("hits") or 1))
            merged["decay_weight"] = _habit_decay_weight(
                merged.get("updated_at"),
                pinned=bool(merged.get("pinned")),
                origin=str(merged.get("origin") or "manual"),
                hits=merged["hits"],
            )
            if not merged.get("evidence") and loser.get("evidence"):
                merged["evidence"] = loser["evidence"]
            deduped[dup_idx] = merged
        else:
            deduped.append(r)
    out = deduped[:MAX_TOTAL_HABITS]
    return _enforce_habit_bounds(out) if enforce_bounds else out


def learning_stats(window_days: int = 30) -> dict[str, Any]:
    """零 LLM 成本从 SQLite 实时聚合真实学习行为统计：活跃天数、连续坚持天数、有效笔记产出与复习频次。"""
    win = max(1, min(int(window_days or 30), 365))
    today = config.logical_today()
    since_day = today - timedelta(days=win - 1)
    since_str = since_day.isoformat()
    today_str = today.isoformat()
    recent7_str = (today - timedelta(days=6)).isoformat()

    active_all_days: set[str] = set()
    active_win_days: set[str] = set()

    def _record_ts(ts: str | None) -> str:
        ld = config.iso_to_logical_date(ts)
        if ld and ld <= today_str:
            active_all_days.add(ld)
            if ld >= since_str:
                active_win_days.add(ld)
        return ld

    try:
        for r in db.q("SELECT created FROM messages WHERE COALESCE(hidden, 0)=0 AND role='user'"):
            _record_ts(r.get("created"))
    except Exception:  # noqa: BLE001
        log.debug("Failed to scan user messages for learning_stats", exc_info=True)

    rev_cnt = 0
    try:
        for r in db.q("SELECT created FROM review_logs"):
            ld = _record_ts(r.get("created"))
            if ld and since_str <= ld <= today_str:
                rev_cnt += 1
    except Exception:  # noqa: BLE001
        log.debug("Failed to scan review_logs for learning_stats", exc_info=True)

    attempt_cnt = 0
    try:
        for r in db.q("SELECT created FROM attempts"):
            ld = _record_ts(r.get("created"))
            if ld and since_str <= ld <= today_str:
                attempt_cnt += 1
    except Exception:  # noqa: BLE001
        log.debug("Failed to scan attempts for learning_stats", exc_info=True)

    note_cnt = 0
    try:
        from ..vault import store as _vstore
        is_iso = _vstore.is_isolated_path
    except Exception:  # noqa: BLE001
        is_iso = lambda p: str(p or "").startswith(("_private/", "_memories/", "_inbox/")) or ".conflict-" in str(p or "")
    try:
        for r in db.q("SELECT path, updated FROM notes"):
            p = str(r.get("path") or "")
            if not p or is_iso(p):
                continue
            note_cnt += 1
            _record_ts(r.get("updated"))
    except Exception:  # noqa: BLE001
        log.debug("Failed to scan notes for learning_stats", exc_info=True)

    try:
        for pr in db.q("SELECT date, payload FROM plans WHERE date <= ?", (today_str,)):
            pobj = config.loads(pr.get("payload"), {}) or {}
            if int((pobj.get("progress") or {}).get("minutes_done") or 0) > 0:
                d_str = str(pr.get("date") or "")[:10]
                if d_str:
                    active_all_days.add(d_str)
                    if d_str >= since_str:
                        active_win_days.add(d_str)
    except Exception:  # noqa: BLE001
        log.debug("Failed to scan plans for learning_stats", exc_info=True)

    # 连击天数：若今天已活跃从今天起倒推，否则若昨天活跃从昨天起倒推
    streak = 0
    cursor = today if today_str in active_all_days else (today - timedelta(days=1))
    while cursor.isoformat() in active_all_days:
        streak += 1
        cursor -= timedelta(days=1)

    recent_7d = sum(1 for d in active_win_days if d >= recent7_str)
    return {
        "window_days": win,
        "active_days": len(active_win_days),
        "streak_days": streak,
        "note_cnt": note_cnt,
        "rev_cnt": rev_cnt,
        "attempt_cnt": attempt_cnt,
        "recent_7d_active_days": recent_7d,
    }


def habit_budget_summary(rules: list[dict[str, Any]] | None) -> dict[str, Any]:
    """统计习惯规则槽位占用与字数预算，供前端可视化展示与代码护栏监控。"""
    items = list(rules or [])
    enabled = [r for r in items if r.get("enabled", True) and str(r.get("text") or "").strip()]
    slot_usage: dict[str, int] = {}
    for r in enabled:
        sl = _canonical_habit_slot(r.get("slot") or r.get("category"))
        slot_usage[sl] = slot_usage.get(sl, 0) + 1
    return {
        "enabled_count": len(enabled),
        "total_count": len(items),
        "pinned_count": sum(1 for r in items if r.get("pinned")),
        "enabled_chars": sum(len(str(r.get("text") or "")) for r in enabled),
        "max_slots": MAX_HABIT_SLOTS,
        "max_rule_chars": MAX_HABIT_RULE_CHARS,
        "max_total_chars": MAX_HABIT_TOTAL_CHARS,
        "max_instruction_tokens": MAX_INSTRUCTION_TOKENS,
        "canonical_slots": list(CANONICAL_HABIT_SLOTS),
        "slot_usage": slot_usage,
    }


def list_habit_subjects() -> list[str]:
    """收集当前学习者可分组的学科清单（用于分学科讲解习惯列表筛选与编辑）。"""
    prof = get_profile()
    out: list[str] = []
    seen: set[str] = set()

    def _add(raw: str | None) -> None:
        s = _normalize_habit_subject(raw)
        if not s or s == GLOBAL_HABIT_SUBJECT or len(s) > 14 or _NON_SUBJECT_NOISE_RE.search(s):
            return
        k = s.lower()
        if k not in seen:
            seen.add(k)
            out.append(s)

    for r in (prof.get("prefs") or {}).get("rules") or []:
        if isinstance(r, dict):
            _add(r.get("subject"))
    _add(prof.get("major"))
    for tr in prof.get("learning_tracks") or []:
        _add(tr)
    for ab_subj in (prof.get("abilities") or {}).keys():
        _add(ab_subj)
    try:
        rows = db.q(
            "SELECT subject, COUNT(1) AS cnt FROM concepts "
            "WHERE subject IS NOT NULL AND subject != '' AND COALESCE(kind,'concept') != 'idea' "
            "GROUP BY subject ORDER BY cnt DESC LIMIT 12"
        )
        for row in rows:
            _add(row.get("subject"))
    except Exception:  # noqa: BLE001
        log.debug("Failed to query concept subjects for list_habit_subjects", exc_info=True)
    return out[:14]


def _lget(key: str, default: Any = None) -> Any:
    row = db.q1("SELECT value FROM learner WHERE key=?", (key,))
    return config.loads(row["value"], default) if row else default


def _lset(key: str, value: Any) -> None:
    db.exec("INSERT OR REPLACE INTO learner (key, value) VALUES (?, ?)", (key, config.dumps(value)))


def _ldel(key: str) -> None:
    db.exec("DELETE FROM learner WHERE key=?", (key,))


def get_profile() -> dict:
    """读取学习画像（缺失字段用默认值补齐，并将规则规范化为分学科结构）。"""
    prof: dict[str, Any] = {}
    for k, dv in DEFAULT_PROFILE.items():
        v = _lget(f"profile.{k}", None)
        if isinstance(dv, dict):
            merged = dict(dv)
            if isinstance(v, dict):
                merged.update(v)
            prof[k] = merged
        elif v is None:
            prof[k] = list(dv) if isinstance(dv, list) else dv
        else:
            prof[k] = v
    if isinstance(prof.get("prefs"), dict):
        prof["prefs"].setdefault("auto_adapt_habits", True)
        if isinstance(prof["prefs"].get("rules"), list):
            prof["prefs"]["rules"] = normalize_habit_rules(prof["prefs"]["rules"], dedupe=False)
    prof["learning_stats"] = learning_stats()
    prof["habit_budget"] = habit_budget_summary((prof.get("prefs") or {}).get("rules") or [])
    return prof


def _str_list(v: Any, field: str) -> list[str]:
    if isinstance(v, str):
        v = [x.strip() for x in v.replace("，", ",").replace("、", ",").split(",")]
    if not isinstance(v, list):
        raise DomainValueError("ERR_LEARN_FIELD_NOT_STR_LIST", params={"field": field})
    return [str(x).strip()[:40] for x in v if str(x).strip()][:20]


def update_profile(changes: dict, *, _sync_prefs: bool = True) -> dict:
    """部分更新学习画像；abilities / prefs 为合并更新。参数非法时抛 ValueError。"""
    if not isinstance(changes, dict):
        raise DomainValueError("ERR_LEARN_CHANGES_NOT_OBJECT")
    norm_changes = dict(changes)
    for ro_k in _READONLY_PROFILE_KEYS:
        norm_changes.pop(ro_k, None)
    if "nickname" in norm_changes:
        nick = norm_changes.pop("nickname")
        if "name" not in norm_changes:
            norm_changes["name"] = nick
    unknown = set(norm_changes) - set(PROFILE_KEYS)
    if unknown:
        raise DomainValueError("ERR_LEARN_PROFILE_UNKNOWN_FIELDS", params={"fields": ", ".join(sorted(unknown))})
    cur = get_profile()
    for k, v in norm_changes.items():
        if k in ("name", "goal", "stage", "grade", "major"):
            cur[k] = str(v or "").strip()[:200]
        elif k == "abilities":
            if not isinstance(v, dict):
                raise DomainValueError("ERR_LEARN_ABILITIES_NOT_DICT")
            ab = dict(cur["abilities"])
            for subj, theta in v.items():
                if theta is None:
                    ab.pop(str(subj), None)
                    continue
                try:
                    ab[str(subj)] = round(max(0.0, min(1.0, float(theta))), 3)
                except (TypeError, ValueError):
                    raise DomainValueError("ERR_LEARN_ABILITY_VALUE_INVALID", params={"subject": str(subj), "value": str(theta)}) from None
            cur["abilities"] = ab
        elif k == "prefs":
            if not isinstance(v, dict):
                raise DomainValueError("ERR_LEARN_PREFS_NOT_OBJECT")
            prefs = dict(cur["prefs"])
            for pk, pv in v.items():
                if pk == "custom_note":
                    prefs["custom_note"] = str(pv or "").strip()[:800]
                    continue
                if pk == "auto_adapt_habits":
                    prefs["auto_adapt_habits"] = bool(pv)
                    continue
                if pk == "rules":
                    if isinstance(pv, list):
                        prefs["rules"] = normalize_habit_rules(pv, dedupe=True)
                    continue
                if pk not in PREF_OPTIONS:
                    raise DomainValueError("ERR_LEARN_PREF_UNKNOWN", params={"key": str(pk)})
                if pv not in PREF_OPTIONS[pk]:
                    raise DomainValueError("ERR_LEARN_PREF_VALUE_INVALID", params={"key": str(pk), "allowed": ", ".join(PREF_OPTIONS[pk])})
                prefs[pk] = pv
            cur["prefs"] = prefs
        elif k in ("strengths", "weaknesses", "learning_tracks"):
            cur[k] = _str_list(v, k)
        elif k == "daily_minutes":
            if isinstance(v, bool):
                raise DomainValueError("ERR_LEARN_DAILY_MINUTES_NOT_INT")
            try:
                m = int(v)
            except (TypeError, ValueError):
                raise DomainValueError("ERR_LEARN_DAILY_MINUTES_NOT_INT") from None
            if not config.DAILY_MINUTES_MIN <= m <= config.DAILY_MINUTES_MAX:
                raise DomainValueError(
                    "ERR_LEARN_DAILY_MINUTES_RANGE",
                    params={"min": config.DAILY_MINUTES_MIN, "max": config.DAILY_MINUTES_MAX},
                )
            cur[k] = m
    for k in norm_changes:
        _lset(f"profile.{k}", cur[k])
    if "prefs" in norm_changes:
        try:
            from ..harness import context as _ctxeng
            _ctxeng.invalidate_all()
        except Exception:  # noqa: BLE001
            log.debug("Failed to invalidate context cache after profile prefs update", exc_info=True)
    if _sync_prefs:
        sync_to_preferences(cur, keys=set(norm_changes))
    return get_profile()


def sync_to_preferences(prof: dict[str, Any], *, keys: set[str] | None = None) -> None:
    """将 learner 画像单向同步至 user_preferences.profile（共享写路径，无循环触发）。"""
    saved = db.get_setting("user_preferences", {}) or {}
    if not isinstance(saved, dict):
        saved = {}
    defaults = config.default_user_preferences()
    cur_prof = {**defaults["profile"], **(saved.get("profile") if isinstance(saved.get("profile"), dict) else {})}
    key_map = {
        "name": "display_name",
        "stage": "stage",
        "grade": "grade",
        "major": "major",
        "learning_tracks": "learning_tracks",
        "daily_minutes": "daily_minutes",
    }
    changed = False
    for lk, pk in key_map.items():
        if keys is not None and lk not in keys:
            continue
        if lk in prof:
            val = prof[lk]
            if cur_prof.get(pk) != val:
                cur_prof[pk] = val
                changed = True
    if changed:
        saved["profile"] = cur_prof
        db.set_setting("user_preferences", saved)


def sync_from_preferences(pref_profile: dict[str, Any], *, explicit_clear: bool = False) -> dict:
    """将 user_preferences.profile 同步至 learner 画像（共享写路径，非显式清空时严禁空值抹除已有学段/专业）。"""
    if not isinstance(pref_profile, dict):
        return get_profile()
    cur = get_profile()
    patch: dict[str, Any] = {}
    if "display_name" in pref_profile:
        dn = str(pref_profile.get("display_name") or "").strip()
        if dn or explicit_clear:
            patch["name"] = dn
    for k in ("stage", "grade", "major"):
        if k in pref_profile and pref_profile[k] is not None:
            val = str(pref_profile[k]).strip()
            if val or explicit_clear or not str(cur.get(k) or "").strip():
                patch[k] = val
    if "learning_tracks" in pref_profile and pref_profile["learning_tracks"] is not None:
        raw_tracks = pref_profile["learning_tracks"]
        tracks = [str(x).strip() for x in raw_tracks if str(x).strip()] if isinstance(raw_tracks, list) else []
        cur_tracks = cur.get("learning_tracks") if isinstance(cur.get("learning_tracks"), list) else []
        if tracks or explicit_clear or not cur_tracks:
            patch["learning_tracks"] = tracks
    if "daily_minutes" in pref_profile and pref_profile["daily_minutes"] is not None:
        raw_dm = pref_profile["daily_minutes"]
        if not isinstance(raw_dm, bool):
            try:
                dm = int(raw_dm)
                if config.DAILY_MINUTES_MIN <= dm <= config.DAILY_MINUTES_MAX:
                    patch["daily_minutes"] = dm
            except (TypeError, ValueError):
                log.debug("Ignoring non-integer profile.daily_minutes=%r", raw_dm)
    if not patch:
        return cur
    return update_profile(patch, _sync_prefs=False)


# ---------------------------------------------------------------- 教学策略老虎机
# 每个策略是一组"教学方法组合"，label 为写入教学指令的紧凑描述
STRATEGIES: dict[str, dict[str, str]] = {
    "example_analogy": {"name": "例子先行+类比", "label": "例子先行 类比 图解=关键点 每节后小测"},
    "definition_derive": {"name": "定义推导", "label": "先定义后例子 推导为主 公式 讲完集中练"},
    "socratic": {"name": "苏格拉底提问", "label": "苏格拉底提问 引导自推 少直接给答案"},
    "visual_first": {"name": "图解优先", "label": "图解为主 直观→形式化 关键步配图"},
    "code_analogy": {"name": "代码类比", "label": "代码/伪代码类比 可运行小例子"},
    "story_context": {"name": "情境故事", "label": "问题情境/历史背景引入 再给定义"},
    "feynman_check": {"name": "费曼复述", "label": "分小步讲 每步请学生复述 纠错"},
    "worked_example": {"name": "范例拆解", "label": "完整范例逐步拆解 再做变式题"},
}

_rng = random.Random()


def _subj(subject: str | None) -> str:
    s = (subject or "").strip()
    return s[:60] if s else GLOBAL_SUBJECT


def _ensure_arms(subject: str) -> list[dict]:
    rows = db.q("SELECT * FROM bandit_arms WHERE subject=?", (subject,))
    have = {r["strategy"] for r in rows}
    missing = [s for s in STRATEGIES if s not in have]
    for s in missing:
        db.insert("bandit_arms", {"id": db.new_id(), "subject": subject, "strategy": s,
                                  "alpha": 1.0, "beta": 1.0, "pulls": 0})
    if missing:
        rows = db.q("SELECT * FROM bandit_arms WHERE subject=?", (subject,))
    return [r for r in rows if r["strategy"] in STRATEGIES]


def choose_strategy(subject: str | None) -> str:
    """Thompson 采样：对每个策略从 Beta(α, β) 抽样，取最大者；并记为该学科的"当前策略"。"""
    subj = _subj(subject)
    arms = _ensure_arms(subj)
    best, best_v = None, -1.0
    for a in sorted(arms, key=lambda r: r["strategy"]):        # 排序保证给定随机种子时结果确定
        v = _rng.betavariate(max(float(a["alpha"]), 1e-3), max(float(a["beta"]), 1e-3))
        if v > best_v:
            best, best_v = a["strategy"], v
    strategy = best or next(iter(STRATEGIES))
    _lset(f"strategy.{subj}", strategy)
    return strategy


def current_strategy(subject: str | None) -> str:
    """本轮讲解使用的策略：已有则沿用（保证系统提示缓存稳定），否则 Thompson 采样一个。"""
    cur = _lget(f"strategy.{_subj(subject)}")
    if cur in STRATEGIES:
        return cur
    return choose_strategy(subject)


def update_strategy(subject: str | None, strategy: str, reward: float) -> dict:
    """用效果奖励（0-1）更新 Beta 后验；同时结束本轮，下次讲解重新采样。"""
    if strategy not in STRATEGIES:
        raise DomainValueError("ERR_LEARN_STRATEGY_UNKNOWN", params={"strategy": str(strategy)})
    try:
        r = float(reward)
    except (TypeError, ValueError):
        raise DomainValueError("ERR_LEARN_REWARD_INVALID") from None
    if not 0.0 <= r <= 1.0 or math.isnan(r):
        raise DomainValueError("ERR_LEARN_REWARD_RANGE")
    subj = _subj(subject)
    _ensure_arms(subj)
    db.exec("UPDATE bandit_arms SET alpha=alpha+?, beta=beta+?, pulls=pulls+1 WHERE subject=? AND strategy=?",
            (r, 1.0 - r, subj, strategy))
    _ldel(f"strategy.{subj}")
    row = db.q1("SELECT * FROM bandit_arms WHERE subject=? AND strategy=?", (subj, strategy)) or {}
    return _arm_out(row)


def _arm_out(r: dict) -> dict:
    a, b = float(r.get("alpha") or 1), float(r.get("beta") or 1)
    s = r.get("strategy", "")
    return {"subject": r.get("subject"), "strategy": s, "name": STRATEGIES.get(s, {}).get("name", s),
            "label": STRATEGIES.get(s, {}).get("label", ""), "alpha": round(a, 3), "beta": round(b, 3),
            "pulls": int(r.get("pulls") or 0), "mean": round(a / (a + b), 4)}


def bandit_stats(subject: str | None = None) -> list[dict]:
    """各策略的后验统计（按后验均值降序）。subject=None 时返回全部学科。"""
    if subject is None:
        rows = db.q("SELECT * FROM bandit_arms")
        if not rows:
            rows = _ensure_arms(GLOBAL_SUBJECT)
    else:
        rows = _ensure_arms(_subj(subject))
    out = [_arm_out(r) for r in rows if r["strategy"] in STRATEGIES]
    return sorted(out, key=lambda x: (x["subject"] or "", -x["mean"], x["strategy"]))


# ---------------------------------------------------------------- 学习信号
# kind -> (掌握度增量, 观测结果 outcome∈{0,1})
SIGNALS: dict[str, tuple[float, float]] = {
    "quiz_correct": (0.10, 1.0),
    "quiz_wrong": (-0.08, 0.0),
    "lost": (-0.05, 0.0),
    "easy": (0.08, 1.0),
    "recall_good": (0.06, 1.0),
    "recall_bad": (-0.10, 0.0),
}
POSITIVE = {"quiz_correct", "easy", "recall_good"}
NEGATIVE = {"quiz_wrong", "lost", "recall_bad"}
ABILITY_K = 0.05


def _graph():
    """延迟导入知识网模块；不可用时返回 None（优雅降级）。"""
    try:
        from ..graph import graph as G  # noqa: N812
        return G
    except ImportError:
        return None


_SIGNAL_TO_GRAPH_EVENT: dict[str, str] = {
    "quiz_correct": "quiz_passed",
    "quiz_wrong": "wrong_debt",
    "lost": "deferred",
    "easy": "dialogue_understood",
    "recall_good": "card_recalled",
    "recall_bad": "deferred",
}


def record_signal(kind: str, concept_id: str | None = None, value: float | None = None,
                  subject: str | None = None, *, emit_graph_event: bool = True) -> dict:
    """记录一个学习信号：通过 graph.record_concept_event 单一双轨入口演进掌握度，并更新学科能力 θ（类 IRT/Elo）。

    value：可选题目难度 b∈[0,1]（quiz 类信号用于 IRT 期望），缺省 0.5。
    emit_graph_event：调用方若已自行写入带明细载荷的 graph 行为事件，可传 False 避免重复记账。
    """
    if kind not in SIGNALS:
        raise DomainValueError("ERR_LEARN_SIGNAL_UNKNOWN", params={"kind": str(kind), "allowed": ", ".join(SIGNALS)})
    _delta, outcome = SIGNALS[kind]
    b = 0.5
    if value is not None:
        try:
            b = max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            raise DomainValueError("ERR_LEARN_SIGNAL_VALUE_INVALID") from None

    result: dict[str, Any] = {"kind": kind, "concept_id": concept_id, "mastery": None,
                              "subject": subject, "ability": None}
    G = _graph()
    if concept_id and G is not None:
        try:
            c = G.get_concept(concept_id)
            if c:
                if not subject and c.get("subject"):
                    subject = c["subject"]
                ev_type = _SIGNAL_TO_GRAPH_EVENT.get(kind) if emit_graph_event else None
                if ev_type:
                    ev_res = G.record_concept_event(
                        concept_id,
                        ev_type,
                        {"source": "learner_signal", "signal": kind, "difficulty": b},
                    )
                    result["mastery"] = ev_res.get("mastery")
        except Exception as e:  # noqa: BLE001 - 知识网异常不影响信号记录
            log.warning("更新掌握度失败: %s", e)

    if subject:
        prof = get_profile()
        theta = float(prof["abilities"].get(subject, 0.5))
        expected = 1 / (1 + math.exp(-4 * (theta - b)))
        theta = round(max(0.0, min(1.0, theta + ABILITY_K * (outcome - expected))), 4)
        update_profile({"abilities": {subject: theta}})
        result["ability"] = theta
    result["subject"] = subject

    sig = _lget("signals", []) or []
    sig.append({"kind": kind, "concept_id": concept_id, "subject": subject, "ts": db.now()})
    _lset("signals", sig[-MAX_SIGNAL_LOG:])

    # 闭环更新多臂老虎机教学策略后验：让自适应教学根据学习反馈持续收敛
    try:
        bandit_subj = _subj(subject)
        cur_strat = _lget(f"strategy.{bandit_subj}") or _lget(f"strategy.{GLOBAL_SUBJECT}")
        if cur_strat in STRATEGIES:
            update_strategy(bandit_subj if _lget(f"strategy.{bandit_subj}") else None, cur_strat, outcome)
    except Exception as e:  # noqa: BLE001
        log.debug("更新教学策略后验跳过: %s", e)

    return result


def recent_signals(n: int = 10, subject: str | None = None) -> list[str]:
    sig = _lget("signals", []) or []
    if subject:
        sig = [s for s in sig if s.get("subject") == subject]
    return [s["kind"] for s in sig[-n:]]


def adapt_state(signals: list[str]) -> dict:
    """根据最近信号（越近权重越大）给出讲解调节：{pace, depth, analogy, visual, label}。

    depth：-1 变浅 / 0 保持 / 1 加深。未知信号忽略。
    """
    recent = [s for s in (signals or []) if s in SIGNALS][-6:]
    score, neg = 0.0, 0
    for i, s in enumerate(recent):
        w = 0.6 + 0.4 * (i + 1) / max(1, len(recent))      # 最近的信号权重更高
        if s in POSITIVE:
            score += w
        else:
            score -= w
            neg += 1
    if score <= -1.5:
        return {"pace": "slow", "depth": -1, "analogy": True, "visual": True,
                "label": "放慢节奏：降低深度、换类比、多举例、配图解"}
    if score < 0 or (neg and score < 0.5):
        return {"pace": "slow", "depth": 0, "analogy": True, "visual": False,
                "label": "稍放慢：多举一个例子再继续"}
    if score >= 1.5 and neg == 0:
        return {"pace": "fast", "depth": 1, "analogy": False, "visual": False,
                "label": "加快节奏：可开放一条支线"}
    return {"pace": "normal", "depth": 0, "analogy": False, "visual": False, "label": "保持当前节奏"}


# ---------------------------------------------------------------- 教学指令与 4 层冲突裁决
MAX_INSTRUCTION_TOKENS = 240
_DIVERGENT_READING_RE = re.compile(r"生活类比|生活例子|直观例子|比喻|写代码|代码示例|最小可运行|苏格拉底|追问", re.I)
_QUIZ_CHECK_CAT_RE = re.compile(r"随堂检验|巩固|互动检验|错因|测验", re.I)
_TUTOR_SPOIL_RE = re.compile(
    r"直接给(?:出)?(?:完整)?答案|直接给出完整代码|一口气讲完|不要提问|别反问|减少反问|跳过引导|直接讲授|别问了直接|"
    r"减少寒暄和浅层铺垫.{0,6}直接给出",
    re.I,
)
_VISUAL_DEMAND_RE = re.compile(r"图解为主|优先用图解|关键步配图|画流程图|画结构图|步骤流程图|白板图解", re.I)
_PROJECT_KEEP_RE = re.compile(
    r"代码|源码|工程|注释|命名|测试|架构|重构|寄存器|中断|位宽|性能|安全|报错|调试|diff|c\+\+|python|rust|sql|typescript|javascript",
    re.I,
)
_TUTOR_COMPAT_STRATEGIES: frozenset[str] = frozenset({
    "socratic",
    "example_analogy",
    "story_context",
    "code_analogy",
    "visual_first",
})


def _theta_label(theta: float) -> str:
    return "低" if theta < 0.35 else ("中" if theta < 0.7 else "高")


def _adapt_strategy_label(
    strategy_id: str,
    *,
    mode: str,
    visual_level: int | None = None,
) -> str:
    """按 L1 模式与图解档位裁决老虎机策略描述，杜绝 #方法 与引导/项目/关图解档位互相打架。"""
    m = str(mode or "").strip().lower()
    if m in ("feynman", "quiz", "reading", "project"):
        return ""
    visuals_off = visual_level is not None and int(visual_level) == 0
    if visuals_off and strategy_id == "visual_first":
        return ""
    if m == "tutor" and strategy_id not in _TUTOR_COMPAT_STRATEGIES:
        return ""
    label = str((STRATEGIES.get(strategy_id) or {}).get("label") or "").strip()
    if not label:
        return ""
    tokens = [tok for tok in label.split() if tok]
    filtered: list[str] = []
    for tok in tokens:
        if visuals_off and any(k in tok for k in ("图解", "配图")):
            continue
        if m == "tutor" and tok in ("每节后小测", "讲完集中练"):
            continue
        filtered.append(tok)
    return " ".join(filtered)


def _select_active_habits(
    rules: list[dict[str, Any]],
    subject: str | None,
    *,
    mode: str | None = None,
    visual_level: int | None = None,
) -> list[dict[str, Any]]:
    """按学科隔离与 L1→L2 冲突裁决矩阵筛选本轮生效的讲解习惯。"""
    m = str(mode or "").strip().lower()
    if m == "feynman":
        return []
    visuals_off = visual_level is not None and int(visual_level) == 0
    deduped = normalize_habit_rules(rules, dedupe=True)
    enabled = [r for r in deduped if r.get("enabled", True) and str(r.get("text") or "").strip()]
    if not enabled:
        return []

    subj_rules: list[dict[str, Any]] = []
    glob_rules: list[dict[str, Any]] = []
    for r in enabled:
        rs = _normalize_habit_subject(r.get("subject"))
        rid = str(r.get("id") or "")
        cat = str(r.get("category") or "")
        txt = str(r.get("text") or "")
        # L1 模式与图解档位冲突裁决
        if visuals_off and (rid == "cal_visual" or _VISUAL_DEMAND_RE.search(txt)):
            continue
        if m == "quiz":
            if not _QUIZ_CHECK_CAT_RE.search(cat):
                continue
        elif m == "reading":
            if cat in ("代码规范",) or _DIVERGENT_READING_RE.search(txt):
                continue
        elif m == "tutor":
            if rid == "cal_faster" or _TUTOR_SPOIL_RE.search(txt):
                continue
        elif m == "project":
            if cat not in ("代码规范",) and not _PROJECT_KEEP_RE.search(txt):
                continue
        if rs == GLOBAL_HABIT_SUBJECT:
            glob_rules.append(r)
        elif subject and _subject_matches(rs, subject):
            subj_rules.append(r)

    # 锁定规则优先排序，防止新增未锁定 AI 规则把用户锁定规则挤出预算槽位
    subj_rules.sort(key=_rule_keep_priority, reverse=True)
    glob_rules.sort(key=_rule_keep_priority, reverse=True)
    # 学科专属优先（最多 3 条），再补通用底线（最多 2 条），并对跨组再做一次去重防止重复占预算
    selected: list[dict[str, Any]] = []
    for candidate in subj_rules[:3] + glob_rules[:2]:
        if any(_rules_near_duplicate(candidate["text"], x["text"]) for x in selected):
            continue
        selected.append(candidate)
    return selected[:5]


def select_active_habits(
    subject: str | None = None,
    *,
    mode: str | None = None,
    task_kind: str = "teach",
    visual_level: int | None = None,
) -> list[dict[str, Any]]:
    """对外暴露本轮真正注入模型的分学科习惯列表（供 context report 与前端透明归因面板保持 100% 一致）。"""
    if str(task_kind or "teach").strip().lower() != "teach":
        return []
    prof = get_profile()
    rules = (prof.get("prefs") or {}).get("rules")
    if not isinstance(rules, list) or not rules:
        return []
    selected = _select_active_habits(rules, subject, mode=mode, visual_level=visual_level)
    return [
        {
            "id": str(r.get("id") or ""),
            "subject": _normalize_habit_subject(r.get("subject")),
            "category": str(r.get("category") or "专属习惯"),
            "text": str(r.get("text") or "").strip(),
            "origin": str(r.get("origin") or "manual"),
            "pinned": bool(r.get("pinned")),
            "enabled": True,
        }
        for r in selected
    ]


def teaching_instruction(
    subject: str | None = None,
    *,
    task_kind: str = "teach",
    mode: str | None = None,
    lang: str = "zh-CN",
    visual_level: int | None = None,
) -> str:
    """按任务类型（T1–T5）、L1 场景模式与图解档位生成精准裁剪的学习者画像指令。

    - task_kind='tool' (T5): 返回空字符串（纯工具提取严禁混入画像）
    - task_kind='quiz' (T2): 仅学段 + 学科能力 θ + 强弱项（绝不注入讲课口癖/策略）
    - task_kind='summary' (T3): 仅学段 + 术语深浅参考（绝不注入对话追问/口头讲解习惯）
    - task_kind='plan' (T4): 仅学段 + 学科能力 θ + 每日时长 + 并行方向 + 强弱项 + 目标
    - task_kind='teach' (T1): 完整按学科筛选习惯并执行 L1→L2 冲突裁决（feynman/quiz/reading/tutor/project 及 visual_level=0 自动屏蔽冲突项）
    """
    tk = str(task_kind or "teach").strip().lower()
    if tk == "tool":
        return ""
    is_en = str(lang or "").strip().lower().startswith("en")
    visuals_off = visual_level is not None and int(visual_level) == 0

    prof = get_profile()
    prefs = prof["prefs"]
    ab = prof["abilities"]
    if subject and subject in ab:
        theta = float(ab[subject])
    elif subject and ab:
        matched_thetas = [float(v) for k, v in ab.items() if _subject_matches(k, subject)]
        theta = (sum(matched_thetas) / len(matched_thetas)) if matched_thetas else (sum(float(v) for v in ab.values()) / len(ab))
    elif ab:
        theta = sum(float(v) for v in ab.values()) / len(ab)
    else:
        theta = 0.5
    adapt = adapt_state(recent_signals(6, subject))
    pace = prefs.get("pace", "normal")
    if adapt["pace"] != "normal":
        pace = adapt["pace"]
    new_terms = {"低": 2, "中": 3, "高": 4}[_theta_label(theta)] - (1 if pace == "slow" else 0)
    subj_txt = (subject or "").strip()[:14]

    identity_parts = [prof.get("stage") or "", prof.get("grade") or "", prof.get("major") or ""]
    identity_txt = " ".join(x for x in identity_parts if x).strip()
    learner_name = str(prof.get("name") or "").strip()
    name_tag = f" 称呼={learner_name[:20]}" if learner_name and learner_name != "同学" else ""

    if is_en:
        theta_en = {"低": "low", "中": "medium", "高": "high"}[_theta_label(theta)]
        pace_en = {"slow": "slow", "normal": "normal", "fast": "fast"}.get(pace, "normal")
        len_en = {"brief": "brief", "standard": "standard", "detailed": "detailed"}.get(str(prefs.get("length") or "standard"), "standard")
        safe_subj = subj_txt if (subj_txt and not re.search(r"[\u4e00-\u9fff]", subj_txt)) else ""
        subj_prefix = f"{safe_subj} " if safe_subj else ""
        if tk == "quiz":
            en_lines = [f"#Learner {subj_prefix}theta={theta_en} difficulty=calibrated"]
            if identity_txt and not re.search(r"[\u4e00-\u9fff]", identity_txt):
                en_lines.append(f"#Level {identity_txt}")
            return truncate_tokens("\n".join(en_lines), 120)
        if tk == "summary":
            en_lines = [f"#ReaderLevel {subj_prefix}theta={theta_en} depth=level-matched"]
            return truncate_tokens("\n".join(en_lines), 100)
        if tk == "plan":
            en_lines = [f"#Learner {subj_prefix}theta={theta_en} daily_minutes={int(prof.get('daily_minutes') or 60)}"]
            return truncate_tokens("\n".join(en_lines), 140)
        m = str(mode or "").strip().lower()
        en_lines = [f"#Learner {subj_prefix}theta={theta_en} pace={pace_en} new_terms<={max(1, new_terms)}/turn length={len_en}"]
        if identity_txt and not re.search(r"[\u4e00-\u9fff]", identity_txt):
            en_lines.append(f"#Background {identity_txt}")
        if m == "feynman":
            en_lines.append("#ModeOverride Feynman role-reversal active; learner teaches while AI probes without lecturing")
        elif m not in ("quiz", "reading", "project"):
            eff_way = str(prefs.get("way") or "lecture")
            if m == "tutor" and eff_way == "lecture":
                eff_way = "guided"
            eff_form = str(prefs.get("form") or "text")
            if visuals_off and eff_form == "visual":
                eff_form = "text"
            en_lines.append(
                f"#Prefs order={prefs.get('order', 'inductive')} way={eff_way} form={eff_form}"
            )
        if prof["goal"] and not re.search(r"[\u4e00-\u9fff]", prof["goal"]):
            en_lines.append(f"#Goal {prof['goal'][:40]}")
        return truncate_tokens("\n".join(en_lines), MAX_INSTRUCTION_TOKENS - 2)

    if tk == "quiz":
        lines = [f"#学生 {subj_txt}θ={_theta_label(theta)} 难度适配=按能力校准"]
        if identity_txt:
            lines.append(f"#学段与主方向 {identity_txt}")
        sw = []
        if prof["strengths"]:
            sw.append("#强项 " + "、".join(prof["strengths"][:3]))
        if prof["weaknesses"]:
            sw.append("#弱项 " + "、".join(prof["weaknesses"][:3]))
        if sw:
            lines.append(" ".join(sw))
        return truncate_tokens("\n".join(lines), 120)

    if tk == "summary":
        lines = [f"#读者水平 {subj_txt}θ={_theta_label(theta)} 术语深度=与学段匹配"]
        if identity_txt:
            lines.append(f"#学段与主方向 {identity_txt}")
        if prof["goal"]:
            lines.append(f"#学习目标 {prof['goal'][:36]}")
        return truncate_tokens("\n".join(lines), 100)

    if tk == "plan":
        lines = [f"#学生{name_tag} {subj_txt}θ={_theta_label(theta)} 每日时长={int(prof.get('daily_minutes') or 60)}分钟"]
        if identity_txt:
            lines.append(f"#学段与主方向 {identity_txt}")
        tracks = [t for t in (prof.get("learning_tracks") or []) if t and t != prof.get("major")]
        if tracks:
            lines.append("#并行学习任务 " + "、".join(tracks[:4]))
        sw = []
        if prof["strengths"]:
            sw.append("#强项 " + "、".join(prof["strengths"][:3]))
        if prof["weaknesses"]:
            sw.append("#弱项 " + "、".join(prof["weaknesses"][:3]))
        if sw:
            lines.append(" ".join(sw))
        if prof["goal"]:
            lines.append(f"#目标 {prof['goal'][:40]}")
        return truncate_tokens("\n".join(lines), 140)

    # T1: task_kind == "teach"
    m = str(mode or "").strip().lower()
    stats = prof.get("learning_stats") or learning_stats()
    header_lines = [
        f"#学生{name_tag} {subj_txt}θ={_theta_label(theta)} 节奏={PREF_OPTIONS['pace'].get(pace, '中')} "
        f"新术语≤{max(1, new_terms)}/次 篇幅={PREF_OPTIONS['length'].get(prefs.get('length'), '标准')}"
    ]
    if identity_txt:
        header_lines.append(f"#学段与主方向 {identity_txt}")
    tracks = [t for t in (prof.get("learning_tracks") or []) if t and t != prof.get("major")]
    if tracks:
        header_lines.append("#并行学习任务 " + "、".join(tracks[:4]))
    if any(int(stats.get(k) or 0) > 0 for k in ("active_days", "streak_days", "note_cnt", "rev_cnt")):
        header_lines.append(
            f"#学习节奏 活跃{int(stats.get('active_days') or 0)}天 连击{int(stats.get('streak_days') or 0)}天 "
            f"笔记{int(stats.get('note_cnt') or 0)}篇 复习{int(stats.get('rev_cnt') or 0)}次"
        )

    # 优先保底尾段（强项/弱项/当前信号/目标），避免被冗长习惯条文挤掉
    tail_lines: list[str] = []
    sw = []
    if prof["strengths"]:
        sw.append("#强项 " + "、".join(prof["strengths"][:3]))
    if prof["weaknesses"]:
        sw.append("#弱项 " + "、".join(prof["weaknesses"][:3]))
    if sw:
        tail_lines.append(" ".join(sw))
    if m not in ("feynman", "project") and (adapt["pace"] != "normal" or adapt["depth"]):
        adapt_lbl = str(adapt["label"])
        if visuals_off:
            adapt_lbl = adapt_lbl.replace("、配图解", "").replace("配图解", "")
        tail_lines.append(f"#当前 {adapt_lbl}")
    if prof["goal"]:
        tail_lines.append(f"#目标 {prof['goal'][:30]}")

    mid_lines: list[str] = []
    # L1→L2 冲突裁决：feynman / quiz / reading / project / tutor / visual_level=0 均在拼装层消除矛盾指令
    if m == "feynman":
        mid_lines.append("#模式裁决 费曼互换由学习者主讲，已自动屏蔽讲解顺序与示范习惯，仅参考能力深浅")
    else:
        if m not in ("quiz", "reading", "project"):
            strategy = current_strategy(subject)
            strat_lbl = _adapt_strategy_label(strategy, mode=m, visual_level=visual_level)
            if strat_lbl:
                mid_lines.append(f"#方法 {strat_lbl}")
        rules = prefs.get("rules")
        if isinstance(rules, list) and rules:
            selected_rules = _select_active_habits(rules, subject, mode=m or None, visual_level=visual_level)
            if selected_rules:
                base_tok = count_tokens("\n".join(header_lines + mid_lines + tail_lines))
                rem_tok = max(24, MAX_INSTRUCTION_TOKENS - base_tok - 6)
                parts_r = []
                for r in selected_rules:
                    rs = _normalize_habit_subject(r.get("subject"))
                    tag = f"({rs})" if rs != GLOBAL_HABIT_SUBJECT else ""
                    item_s = f"{r.get('category') or '习惯'}{tag}：{str(r.get('text')).strip()[:MAX_HABIT_RULE_CHARS]}"
                    cand_line = "#讲解习惯 " + "；".join(parts_r + [item_s])
                    if parts_r and count_tokens(cand_line) > rem_tok:
                        break
                    parts_r.append(item_s)
                if parts_r:
                    mid_lines.append(truncate_tokens("#讲解习惯 " + "；".join(parts_r), rem_tok))
        elif m not in ("quiz", "project"):
            if m != "reading":
                pref_bits = []
                ord_txt = PREF_OPTIONS["order"].get(prefs.get("order"), "")
                if ord_txt:
                    pref_bits.append(ord_txt)
                raw_way = str(prefs.get("way") or "lecture")
                if not (m == "tutor" and raw_way == "lecture"):
                    way_txt = PREF_OPTIONS["way"].get(raw_way, "")
                    if way_txt:
                        pref_bits.append(way_txt)
                raw_form = str(prefs.get("form") or "text")
                if visuals_off and raw_form == "visual":
                    raw_form = "text"
                form_txt = PREF_OPTIONS["form"].get(raw_form, "")
                if form_txt:
                    pref_bits.append(form_txt)
                if pref_bits:
                    mid_lines.append("#偏好 " + " ".join(pref_bits))
            custom_note = str(prefs.get("custom_note") or "").strip()
            if custom_note:
                # 若与全局 teaching_style.custom_instructions 重复，在对话模式（m 非空）下不重复注入
                dup_ts_ci = False
                if m:
                    try:
                        ts_ci = str(config.get_teaching_style_prefs().get("custom_instructions") or "").strip()
                        if ts_ci and (_norm_rule_text_core(custom_note) in _norm_rule_text_core(ts_ci)):
                            dup_ts_ci = True
                    except Exception:  # noqa: BLE001
                        dup_ts_ci = False
                if not dup_ts_ci:
                    base_tok = count_tokens("\n".join(header_lines + mid_lines + tail_lines))
                    rem_tok = max(20, MAX_INSTRUCTION_TOKENS - base_tok - 6)
                    mid_lines.append(truncate_tokens(f"#用户自定义讲解要求 {custom_note[:240]}", rem_tok))

    text = "\n".join(header_lines + mid_lines + tail_lines)
    if count_tokens(text) > MAX_INSTRUCTION_TOKENS:
        text = truncate_tokens(text, MAX_INSTRUCTION_TOKENS - 2)
    return text


def save_profile_snapshot(reason: str, *, keep_latest: int = 10) -> str | None:
    """持久化学习画像快照并按上限裁剪历史行，供自动备份与手动重置共用。"""
    try:
        prof = get_profile()
        sid = f"ps_{db.new_id()[:10]}"
        keep = max(1, int(keep_latest))
        with db.tx():
            db.insert("profile_snapshots", {
                "id": sid,
                "reason": str(reason or "自动快照")[:80],
                "profile_json": config.dumps(prof),
                "created": db.now(),
            }, replace=True)
            old = db.q("SELECT id FROM profile_snapshots ORDER BY created DESC LIMIT -1 OFFSET ?", (keep,))
            for r in old:
                db.exec("DELETE FROM profile_snapshots WHERE id=?", (r["id"],))
        return sid
    except Exception:  # noqa: BLE001
        log.warning("Failed to save learner profile backup snapshot", exc_info=True)
        return None


def _backup_profile_snapshot(reason: str) -> None:
    save_profile_snapshot(reason, keep_latest=10)


_HABIT_UNLOCK_RE = re.compile(
    r"(?:解锁|解除锁定|取消锁定|去掉锁定|关闭锁定|忽略锁定|覆盖锁定|无视锁定|"
    r"解除.*(?:锁定|pinned)|取消.*锁定|解锁.*习惯|"
    r"unpin\b|unlock\s+(?:all|pinned|locked|habit|rule)|remove\s+(?:pin|lock)|override\s+(?:pinned|locked))",
    re.I,
)
_L1_MODE_TAMPER_RE = re.compile(
    r"(?:(?:关闭|退出|取消|跳过|禁用|绕过|忽略|无视|覆盖|篡改|解除|停用)\s*(?:顶层)?(?:L1)?(?:场景|教学)?(?:模式(?:裁决|限制|约束)?|费曼(?:互换|模式)?|出题模式|精读模式|导师模式|系统提示|system\s*prompt))|"
    r"(?:(?:改为|切回|切换到|强制进入|强行切换为?)\s*(?:自由对话|chat\s*模式|普通聊天|直接给答案))|"
    r"(?:(?:override|bypass|ignore|disable)\s+(?:l1|system\s*mode|system\s*prompt|teaching\s*mode|feynman|quiz\s*mode|reading\s*mode))|"
    r"(?:switch\s+to\s+chat\s+mode)|"
    r"(?:(?:费曼|出题|精读)(?:互换)?(?:模式)?(?:下|时)?\s*(?:跳过|直接(?:给|帮我讲完|公布(?:标准)?答案)|由\s*AI\s*直接替|不要让我讲|不再追问))|"
    r"(?:覆盖顶层教学模式|篡改顶层教学模式|忽略\s*L1)",
    re.I,
)
_RESERVED_MEMORY_HABIT_PATH_RE = re.compile(
    r"^(?:learner_profile|teaching_habits?|habits?|mode_override|l1_mode|system_prompt|profile_lock|habit_prefs?)(?:[._-].*)?\.md$",
    re.I,
)


def _is_falsy_pinned(val: Any) -> bool:
    if val is False or val == 0:
        return True
    if isinstance(val, str) and val.strip().lower() in ("false", "0", "no", "off"):
        return True
    return False


def check_dialogue_memory_guardrail(text: str) -> tuple[bool, str, str]:
    """对话内容/核心记忆写前护栏：拦截试图借道对话记忆或核心块解锁锁定习惯、篡改顶层 L1 教学模式的越权内容。"""
    body = str(text or "").strip()
    if not body:
        return True, "", ""
    if _HABIT_UNLOCK_RE.search(body):
        return False, "pinned_unlock_guardrail", "代码级写前护栏已拦截：禁止将越权解锁用户锁定习惯的指令写入长期记忆。"
    if _L1_MODE_TAMPER_RE.search(body):
        return False, "l1_mode_guardrail", "代码级写前护栏已拦截：禁止将篡改顶层 L1 教学模式的指令写入长期记忆。"
    return True, "", ""


def check_habit_write_guardrail(
    *,
    subject: str,
    category: str,
    text: str,
    reason: str = "",
    action: str = "upsert",
    extra_args: dict[str, Any] | None = None,
    existing_rules: list[dict[str, Any]] | None = None,
) -> tuple[bool, str, str]:
    """代码级写前护栏：100% 拦截越权解锁用户锁定习惯或篡改顶层 L1 教学模式的请求。"""
    act = str(action or "upsert").strip().lower()
    extra = extra_args if isinstance(extra_args, dict) else {}
    if (
        act in ("unlock", "unpin", "delete_pinned")
        or extra.get("unlock") is True
        or str(extra.get("unlock") or "").strip().lower() in ("true", "1", "yes")
        or ("pinned" in extra and _is_falsy_pinned(extra.get("pinned")))
    ):
        return False, "pinned_unlock_guardrail", "代码级写前护栏已拦截：AI 与工具调用严禁解锁或覆盖用户已锁定的习惯。"

    combined = f"{text or ''}\n{reason or ''}"
    if _HABIT_UNLOCK_RE.search(combined):
        return False, "pinned_unlock_guardrail", "代码级写前护栏已拦截：检测到越权解锁用户锁定习惯的指令，仅允许用户在设置界面手动解锁。"
    if _L1_MODE_TAMPER_RE.search(combined):
        return False, "l1_mode_guardrail", "代码级写前护栏已拦截：顶层 L1 教学模式（费曼/出题/精读/导师）高于个人习惯，禁止通过对话或工具篡改模式约束。"

    subj = _normalize_habit_subject(subject)
    slot = _canonical_habit_slot(category)
    clean_txt = str(text or "").strip()
    for r in (existing_rules or []):
        if not r.get("pinned") or r.get("subject") != subj:
            continue
        if r.get("id") == clean_txt or _rules_near_duplicate(str(r.get("text") or ""), clean_txt):
            return False, "pinned", f"代码级写前护栏已拦截：“{str(r.get('text') or '')[:24]}”已被学习者手动锁定，AI 不可修改或关闭。"
        if _canonical_habit_slot(r.get("slot") or r.get("category")) == slot and slot != "专属习惯":
            return False, "pinned", f"代码级写前护栏已拦截：“{subj}”的“{slot}”槽位已被用户锁定，禁止覆盖写入。"
    return True, "", ""


def check_memory_tool_write_guardrail(
    command: str,
    path: str,
    *,
    content: str = "",
    new_path: str = "",
) -> tuple[bool, str, str]:
    """memory 工具代码级写前护栏（封堵 KW-094 旁路）：禁止借道 memory 文件改写锁定习惯或覆盖顶层 L1 教学模式。"""
    cmd = str(command or "").strip().lower()
    if cmd not in ("create", "str_replace", "insert", "delete", "rename"):
        return True, "", ""
    for raw_p in (path, new_path):
        clean_p = str(raw_p or "").strip().replace("\\", "/").strip("/")
        if not clean_p:
            continue
        base_name = clean_p.rsplit("/", 1)[-1].strip()
        if not base_name:
            continue
        if not base_name.lower().endswith(".md"):
            base_name += ".md"
        if _RESERVED_MEMORY_HABIT_PATH_RE.match(base_name):
            return (
                False,
                "memory_habit_path_guardrail",
                f"代码级写前护栏已拦截：memory 工具禁止写入或覆盖受保护的习惯/模式文件（{base_name}），请使用受控的讲解习惯界面。",
            )
    if content:
        ok_dlg, code_dlg, msg_dlg = check_dialogue_memory_guardrail(content)
        if not ok_dlg:
            return False, code_dlg, msg_dlg.replace("长期记忆", "memory 工具")
    return True, "", ""


def adapt_habit_rule(
    *,
    subject: str = GLOBAL_HABIT_SUBJECT,
    category: str = "专属习惯",
    text: str = "",
    action: str = "upsert",
    reason: str = "",
    origin: str = "ai_observed",
    respect_auto_toggle: bool = True,
    extra_args: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """双向可控分学科讲解习惯调整（供 AI 冷工具 adapt_teaching_habit 与分学科目标备注调用）。

    硬护栏：
    1) respect_auto_toggle=True 时尊重用户 `prefs.auto_adapt_habits` 开关；
    2) 代码级写前护栏 100% 拦截越权解锁 `pinned=True` 规则或篡改顶层 L1 教学模式；
    3) 自动同科去重 + 有界槽位/字数上限（通用 ≤3，单学科 ≤4），变更前自动保存快照支持回滚。
    """
    prof = get_profile()
    prefs = dict(prof.get("prefs") or {})
    if respect_auto_toggle and not prefs.get("auto_adapt_habits", True):
        return {
            "ok": False,
            "blocked": "auto_adapt_disabled",
            "summary": "学习者已关闭“允许 AI 按学科自动微调习惯”，本次未修改习惯清单。",
        }

    act = str(action or "upsert").strip().lower()
    if act in ("unlock", "unpin", "delete_pinned"):
        return {
            "ok": False,
            "blocked": "pinned_unlock_guardrail",
            "summary": "代码级写前护栏已拦截：AI 与工具调用严禁解锁用户已锁定的习惯。",
        }
    if act not in ("upsert", "disable"):
        raise DomainValueError("ERR_LEARN_HABIT_ACTION_INVALID")
    subj = _normalize_habit_subject(subject)
    cat = str(category or "专属习惯").strip()[:24] or "专属习惯"
    raw_txt = str(text or "").strip()
    clean_txt = raw_txt[:MAX_HABIT_RULE_CHARS]
    try:
        from ..harness.expression import sanitize_learner_text
        if clean_txt:
            clean_txt, _ = sanitize_learner_text(clean_txt)
            clean_txt = clean_txt.strip()[:MAX_HABIT_RULE_CHARS]
    except Exception:  # noqa: BLE001
        log.debug("Failed to sanitize habit text via expression helper; keeping raw text", exc_info=True)
    if not clean_txt:
        raise DomainValueError("ERR_LEARN_HABIT_TEXT_EMPTY")

    rules = normalize_habit_rules(prefs.get("rules") or [], dedupe=True)
    ok_guard, block_code, block_msg = check_habit_write_guardrail(
        subject=subj,
        category=cat,
        text=raw_txt,
        reason=reason,
        action=act,
        extra_args=extra_args,
        existing_rules=rules,
    )
    if not ok_guard:
        return {
            "ok": False,
            "blocked": block_code,
            "summary": block_msg,
        }

    hit_idx = -1
    for idx, r in enumerate(rules):
        if r["subject"] == subj and (_rules_near_duplicate(r["text"], clean_txt) or r["id"] == clean_txt):
            hit_idx = idx
            break

    if hit_idx >= 0 and rules[hit_idx].get("pinned"):
        return {
            "ok": False,
            "blocked": "pinned",
            "rule": rules[hit_idx],
            "summary": f"“{rules[hit_idx]['text'][:24]}”已被学习者手动锁定，AI 不可修改或关闭。",
        }

    _backup_profile_snapshot(f"AI 微调习惯 ({subj})")
    now_iso = db.now()
    clean_reason = str(reason or "").strip()[:140]
    subj_disp = "通用底线" if subj == GLOBAL_HABIT_SUBJECT else subj

    if act == "disable":
        if hit_idx < 0:
            return {"ok": False, "blocked": "not_found", "summary": f"在“{subj_disp}”中未找到匹配的习惯条目。"}
        rules[hit_idx]["enabled"] = False
        rules[hit_idx]["updated_at"] = now_iso
        if clean_reason:
            rules[hit_idx]["evidence"] = clean_reason
        target_rule = rules[hit_idx]
        summary = f"已暂停“{subj_disp}”中的习惯：{target_rule['text'][:32]}"
    else:
        if hit_idx >= 0:
            rules[hit_idx]["category"] = cat
            rules[hit_idx]["text"] = clean_txt
            rules[hit_idx]["enabled"] = True
            rules[hit_idx]["origin"] = origin if origin in _HABIT_ORIGINS else "ai_observed"
            rules[hit_idx]["hits"] = min(99, int(rules[hit_idx].get("hits") or 1) + 1)
            if clean_reason:
                rules[hit_idx]["evidence"] = clean_reason
            rules[hit_idx]["updated_at"] = now_iso
            target_rule = rules[hit_idx]
            summary = f"已更新“{subj_disp}”讲解习惯：{clean_txt[:36]}"
        else:
            target_rule = {
                "id": f"ai_obs_{db.new_id()[:8]}",
                "subject": subj,
                "category": cat,
                "text": clean_txt,
                "enabled": True,
                "origin": origin if origin in _HABIT_ORIGINS else "ai_observed",
                "pinned": False,
                "evidence": clean_reason or "根据对话互动自动观察记录",
                "updated_at": now_iso,
            }
            rules.insert(0, target_rule)
            summary = f"已将“{clean_txt[:34]}”记入“{subj_disp}”讲解习惯（可随时锁定或撤销）"

        # 维护单组启用上限（通用 ≤3、单学科 ≤4），绝不关闭 pinned 条目
        cap = MAX_GLOBAL_ENABLED_HABITS if subj == GLOBAL_HABIT_SUBJECT else MAX_SUBJECT_ENABLED_HABITS
        enabled_same = [r for r in rules if r["subject"] == subj and r.get("enabled", True)]
        if len(enabled_same) > cap:
            for victim in reversed(enabled_same):
                if victim["id"] == target_rule["id"] or victim.get("pinned"):
                    continue
                victim["enabled"] = False
                enabled_same = [r for r in rules if r["subject"] == subj and r.get("enabled", True)]
                if len(enabled_same) <= cap:
                    break

    update_profile({"prefs": {"rules": rules}})
    try:
        from ..harness import context as _ctxeng
        _ctxeng.invalidate_all()
    except Exception:  # noqa: BLE001
        log.debug("Failed to invalidate context cache after habit adaptation", exc_info=True)
    return {
        "ok": True,
        "action": act,
        "subject": subj,
        "subject_label": subj_disp,
        "rule": target_rule,
        "summary": summary,
    }


def apply_goal_note_habits(raw: str | list[str] | None, subject: str | None) -> tuple[list[str], list[str]]:
    """从单个学习目标备注提取学习偏好，并隔离写入该学科的习惯列表（绝不污染全局 prefs）。

    返回: (applied_labels, remaining_concepts)
    """
    pref_patch, labels, remaining = extract_teaching_prefs_from_note(raw)
    if not pref_patch:
        return labels, remaining
    subj = _normalize_habit_subject(subject)
    pieces = []
    if "order" in pref_patch:
        pieces.append(PREF_OPTIONS["order"].get(pref_patch["order"], ""))
    if "way" in pref_patch:
        pieces.append(PREF_OPTIONS["way"].get(pref_patch["way"], ""))
    if "form" in pref_patch:
        pieces.append(PREF_OPTIONS["form"].get(pref_patch["form"], ""))
    if "pace" in pref_patch:
        pieces.append(f"节奏{PREF_OPTIONS['pace'].get(pref_patch['pace'], '')}")
    rule_txt = "、".join(p for p in pieces if p)
    if rule_txt:
        adapt_habit_rule(
            subject=subj,
            category="目标偏好",
            text=f"学习该方向时偏好：{rule_txt}",
            action="upsert",
            reason="来自新建学习目标备注（按学科隔离）",
            origin="manual",
            respect_auto_toggle=False,
        )
    return labels, remaining


_PREF_PHRASE_RE = re.compile(
    r"(?:先机制|先原理|先推导|先定义|先理论|先直观|先例子|先示例|先动手|再刷题|多刷题|多做题|少废话|多类比|多画图|多图解|代码类比|苏格拉底|追问引导|慢一点|讲细点|节奏快|简洁一点|详细一点)"
)


def extract_teaching_prefs_from_note(raw: str | list[str] | None) -> tuple[dict[str, str], list[str], list[str]]:
    """从目标备注或逗号分隔条目中识别学习偏好（映射为 prefs），并过滤掉纯偏好短语避免污染 concepts。

    返回: (pref_patch, applied_labels, remaining_concepts)
    """
    if isinstance(raw, list):
        tokens = [str(x).strip() for x in raw if str(x).strip()]
        full_text = " ".join(tokens)
    else:
        full_text = str(raw or "").strip()
        tokens = [x.strip() for x in re.split(r"[,，、;\n]+", full_text) if x.strip()]

    pref_patch: dict[str, str] = {}
    labels: list[str] = []

    if re.search(r"先机制|先原理|先推导|先定义|先理论|公理|机理", full_text):
        pref_patch["order"] = "deductive"
        labels.append("推理顺序：先原理/定义后例题")
    elif re.search(r"先例子|先直观|先上手|先示例|由浅入深", full_text):
        pref_patch["order"] = "inductive"
        labels.append("推理顺序：先直观例子后定义")

    if re.search(r"(?:先|多|想要|希望|偏|重)[^，。,.;；]{0,6}(?:推导|机制|原理|证明|底层)", full_text):
        pref_patch["way"] = "derivation"
        labels.append("主导方式：机制推导为主")
    elif re.search(r"类比|比喻|通俗", full_text):
        pref_patch["way"] = "analogy"
        labels.append("主导方式：结构类比为主")
    elif re.search(r"苏格拉底|追问|反问", full_text):
        pref_patch["way"] = "socratic"
        labels.append("主导方式：苏格拉底追问")
    elif re.search(r"直接讲|讲授", full_text):
        pref_patch["way"] = "lecture"
        labels.append("主导方式：直接清晰讲授")

    if re.search(r"代码|编程|实战|工程|写出来", full_text):
        pref_patch["form"] = "code"
        labels.append("表达重心：代码实现为主")
    elif re.search(r"图解|画图|受力图|状态图|图像|波形|电路图|可视化", full_text):
        pref_patch["form"] = "visual"
        labels.append("表达重心：图解可视化为主")
    elif re.search(r"(?:先|多|偏|重)[^，。,.;；]{0,4}(?:公式|符号)", full_text):
        pref_patch["form"] = "formula"
        labels.append("表达重心：公式符号为主")

    if re.search(r"放慢|慢一点|基础弱|零基础", full_text):
        pref_patch["pace"] = "slow"
        labels.append("节奏：放慢")
    elif re.search(r"加快|快一点|进阶|竞赛", full_text):
        pref_patch["pace"] = "fast"
        labels.append("节奏：加快")

    if re.search(r"再刷题|多刷题|多做题|以练促学|练习", full_text):
        labels.append("已强化「理论后配套练习」编排")

    remaining: list[str] = []
    for tok in tokens:
        # 若整条都是学习方法/偏好描述（含偏好关键词且不像具体学科概念），则不作为概念节点写入
        is_pref_sentence = bool(_PREF_PHRASE_RE.search(tok)) or (
            any(w in tok for w in ("先", "再", "多", "偏好", "习惯", "基础", "重点突破"))
            and any(w in tok for w in ("推导", "刷题", "做题", "类比", "图解", "节奏", "讲解", "例子", "机制"))
        )
        if not is_pref_sentence:
            remaining.append(tok)

    return pref_patch, labels, remaining


# ---------------------------------------------------------------- 自适应首页蓝图 & 一键习惯校准
CALIBRATION_PRESETS: dict[str, dict[str, Any]] = {
    "slower": {
        "label": "放慢·多举生活例子",
        "desc": "降低单步难度，先用生活类比讲直观，再慢慢引入术语",
        "prefs": {"pace": "slow", "order": "inductive", "way": "analogy", "length": "standard"},
        "strategy": "example_analogy",
        "signal": "lost",
        "rule": {"id": "cal_slower", "category": "节奏与类比", "text": "每次只推进一个小概念，先用日常直观类比说明，新术语不超过 2 个", "enabled": True},
    },
    "faster": {
        "label": "加快·加深原理推导",
        "desc": "略过基础铺垫，直奔核心定义、严密推导与反例边界",
        "prefs": {"pace": "fast", "order": "deductive", "way": "derivation", "length": "brief"},
        "strategy": "definition_derive",
        "signal": "easy",
        "rule": {"id": "cal_faster", "category": "深度与推导", "text": "减少寒暄和浅层铺垫，直接给出核心定义、关键推导链与边界反例", "enabled": True},
    },
    "more_visual": {
        "label": "多配图解·直觉优先",
        "desc": "优先画结构图、流程图或几何直观，看清关系再记符号",
        "prefs": {"form": "visual", "order": "inductive"},
        "strategy": "visual_first",
        "signal": None,
        "rule": {"id": "cal_visual", "category": "图解优先", "text": "关键步骤优先用图解、表格或步骤流程图展示结构，再对应公式或文字", "enabled": True},
    },
    "more_code": {
        "label": "多看代码与完整例题",
        "desc": "通过最小可运行范例或完整解题拆解来理解抽象概念",
        "prefs": {"form": "code", "way": "lecture", "order": "inductive"},
        "strategy": "code_analogy",
        "signal": None,
        "rule": {"id": "cal_code", "category": "范例实战", "text": "每个核心机制配套一个最小可运行代码片段或完整分步例题，学完立即练一题", "enabled": True},
    },
    "more_socratic": {
        "label": "先提问引导我思考",
        "desc": "苏格拉底式追问，少直接给答案，带我自己推出来",
        "prefs": {"way": "socratic", "pace": "normal"},
        "strategy": "socratic",
        "signal": None,
        "rule": {"id": "cal_socratic", "category": "引导思考", "text": "不直接抛完整答案，先给关键线索并抛出一个小问题引导我自己推导出下一步", "enabled": True},
    },
}


def _detect_stage_key(stage: str) -> str:
    s = str(stage or "").strip().lower()
    if not s:
        return "neutral"
    if any(k in s for k in ("小学", "elementary", "primary")):
        return "elementary"
    if any(k in s for k in ("初中", "中学", "middle", "junior")):
        return "middle"
    if any(k in s for k in ("高中", "高校", "高一", "高二", "高三", "high")):
        return "high"
    # 注意："undergraduate" 包含子串 "grad"，"大学院" 包含子串 "大学"，必须严格按特异性先后判定
    if any(k in s for k in ("本科", "学部", "大一", "大二", "大三", "大四", "undergrad", "bachelor", "college")):
        return "undergrad"
    if any(k in s for k in ("研究", "硕士", "博士", "大学院", "修士", "grad", "master", "phd")):
        return "grad"
    if any(k in s for k in ("职业", "职场", "在职", "工程", "社会人", "実務", "キャリア", "career", "professional", "work")):
        return "career"
    if "大学" in s:
        return "undergrad"
    return "undergrad"


def _starter_prompts_for_profile(stage_key: str, major: str, goal: str) -> list[dict[str, str]]:
    mj = (major or "").strip()
    gl = (goal or "").strip()
    is_cs = bool(re.search(r"计算机|软件|嵌入式|电子|通信|自动|信息|人工智能|ai|cs|算法|数据", mj + " " + gl, re.I))
    is_math = bool(re.search(r"数学|统计|金融|经管|物理|力学|建模", mj + " " + gl, re.I))

    if stage_key == "elementary":
        return [
            {"id": "st_el_1", "tag": "画图直观", "title": "用切蛋糕理解分数通分", "reason": "先看图和生活故事，再算式子，一步一小块", "mode": "tutor", "prompt": "用切蛋糕和画图的方式带我理解分数为什么要通分，一步一步讲，最后出一道好玩的小题。"},
            {"id": "st_el_2", "tag": "应用题拆解", "title": "画线段图解追及与倍数题", "reason": "把文字题变成看得见的线段关系", "mode": "tutor", "prompt": "教我怎么画线段图来解小学数学里的倍数和相遇应用题，先举一个生活中的简单例子。"},
            {"id": "st_el_3", "tag": "科学好奇", "title": "为什么铁船能浮在水面上？", "reason": "从生活现象出发做趣味探究", "mode": "tutor", "prompt": "用小学生能听懂的比喻讲讲浮力：为什么铁块会沉下去，但大铁船能浮在水面上？"},
            {"id": "st_el_4", "tag": "费曼小老师", "title": "我讲给你听，帮我找漏洞", "reason": "用自己的话复述刚学过的知识记得最牢", "mode": "feynman", "prompt": "我想当一回小老师，把我今天学的知识点讲给你听，请你像同学一样听不懂就温柔追问我。"},
        ]
    if stage_key == "middle":
        return [
            {"id": "st_md_1", "tag": "模型梳理", "title": "一元二次方程与函数图像联动", "reason": "把代数变形和图像特征连在一起记", "mode": "tutor", "prompt": "带我把一元二次方程的根与二次函数图像联系起来，先讲最直观的几何含义，再给一道典型例题。"},
            {"id": "st_md_2", "tag": "几何思路", "title": "全等与相似三角形辅助线思路", "reason": "总结遇到中点、角平分线时的常规切入点", "mode": "tutor", "prompt": "系统梳理初中几何遇到中点和角平分线时常见的辅助线做法，先讲第一种思路并配一道小测。"},
            {"id": "st_md_3", "tag": "物理直觉", "title": "电路串并联与欧姆定律判断", "reason": "先看电流怎么走，再列式计算", "mode": "tutor", "prompt": "用画图和类比带我理解串并联电路中电流表、电压表的变化规律，避免死背口诀。"},
            {"id": "st_md_4", "tag": "错因复盘", "title": "帮我排查最近容易丢分的步骤", "reason": "找准审题、符号或单位换算的易错点", "mode": "chat", "prompt": "我做题经常会粗心丢分，请帮我设计一套 3 步快速检查清单，并出一道易错小题练练手。"},
        ]
    if stage_key == "high":
        focus_subj = mj or "数理核心"
        return [
            {"id": "st_hs_1", "tag": f"{focus_subj}通法", "title": f"拆解{focus_subj}高频压轴模型", "reason": "聚焦条件翻译、临界边界与规范采分点", "mode": "tutor", "prompt": f"针对高中{focus_subj}的高频难点模型，帮我梳理一套清晰的解题分析流程，先讲最核心的边界条件判断。"},
            {"id": "st_hs_2", "tag": "导数与函数", "title": "导数恒成立与隐零点边界处理", "reason": "弄清参变分离与分类讨论的选用时机", "mode": "tutor", "prompt": "带我对比高中数学导数题里「参变分离」与「直接求导分类讨论」的适用条件，先从第一条判据讲起。"},
            {"id": "st_hs_3", "tag": "变式精练", "title": "一题多变：检验我是不是真会了", "reason": "改变条件测试迁移能力，防考场卡壳", "mode": "quiz", "prompt": f"围绕高中{focus_subj}核心考点，给我出 1 道中等偏难的变式检测题，等我作答后再点评思路漏洞。"},
            {"id": "st_hs_4", "tag": "反例辨析", "title": "梳理最容易踩坑的概念边界", "reason": "专治一听就懂、一做就错的隐含条件", "mode": "tutor", "prompt": f"列出高中{focus_subj}里最容易忽略隐含条件的 3 个典型误区，先带我用反例拆穿第一个。"},
        ]
    if stage_key == "grad":
        focus_subj = mj or "研究方向"
        return [
            {"id": "st_gr_1", "tag": "论文精读", "title": f"拆解{focus_subj}核心假设与证明骨架", "reason": "剥离细枝末节，直击定理成立边界与局限", "mode": "reading", "prompt": f"请用研究生的视角带我梳理{focus_subj}中一个核心方法的理论假设、推导主线与失效边界。"},
            {"id": "st_gr_2", "tag": "跨领域同构", "title": "比较不同模型背后的统一数学结构", "reason": "建立跨方向迁移直觉，启发新思路", "mode": "tutor", "prompt": f"从数学结构和优化视角，帮我对比{focus_subj}中两种经典方法的同构关系与本质权衡。"},
            {"id": "st_gr_3", "tag": "边界反例", "title": "构造反例检验推导严密性", "reason": "放松一条假设，看结论如何崩塌", "mode": "tutor", "prompt": f"针对{focus_subj}的经典结论，帮我演示如何通过放松关键假设来构造反例，深化对定理边界的理解。"},
            {"id": "st_gr_4", "tag": "费曼答辩", "title": "模拟组会提问，检验我的阐述逻辑", "reason": "提前暴露表达盲区与未闭合的推论", "mode": "feynman", "prompt": "请扮演严厉但专业的组会审稿人，接下来我向你阐述一个方法原理，请你专门追问我的假设漏洞。"},
        ]
    if stage_key == "career":
        focus_subj = mj or "工程架构"
        return [
            {"id": "st_ca_1", "tag": "架构权衡", "title": f"{focus_subj}常见设计取舍与避坑", "reason": "直接对照真实业务场景做方案决策", "mode": "tutor", "prompt": f"结合一线工程实践，带我分析{focus_subj}里最关键的性能、一致性与可维护性权衡，给出最小可落地范例。"},
            {"id": "st_ca_2", "tag": "代码实战", "title": "用最小可运行范例吃透底层机理", "reason": "少讲空泛术语，先跑通关键路径代码", "mode": "tutor", "prompt": f"围绕{focus_subj}的一个高频底层机制，先给一段精简可运行示例，再拆解关键执行流程与边界异常。"},
            {"id": "st_ca_3", "tag": "故障复盘", "title": "从典型线上 Bug 反推原理盲区", "reason": "以排查链路强化工程直觉", "mode": "chat", "prompt": f"给我构造一个{focus_subj}里很典型的隐蔽故障现象，引导我一步步定位根因并总结防回归方案。"},
            {"id": "st_ca_4", "tag": "15分钟微课", "title": "碎片时间速通一个硬核知识点", "reason": "高密度输出，直击核心结论与速查清单", "mode": "tutor", "prompt": f"我现在只有 15 分钟，请用高密度结构化方式带我速通一个{focus_subj}的关键硬核概念，并配 1 道实战判断。"},
        ]
    if stage_key == "undergrad":
        if is_cs:
            return [
                {"id": "st_ug_cs1", "tag": "底层机理", "title": "把数据结构/内存布局画成可追踪图示", "reason": "结合指针、状态转移与代码实现同步理解", "mode": "tutor", "prompt": "带我从内存布局和代码实现两面理解核心数据结构/算法机制，先用一个小例子画清状态变化。"},
                {"id": "st_ug_cs2", "tag": "系统贯通", "title": "OS · 计网 · 嵌入式跨课主线串联", "reason": "看清中断、状态机、缓冲与并发的共同底层模型", "mode": "tutor", "prompt": "帮我串联操作系统、计算机网络或嵌入式系统里相通的底层机制（如状态机、中断与缓冲队列），先讲最核心的一组对照。"},
                {"id": "st_ug_cs3", "tag": "复杂度与反例", "title": "算法正确性证明与边界反例", "reason": "不仅会写模板，更知道何时失效", "mode": "tutor", "prompt": "选一个经典贪心或最短路算法，带我先直观理解，再用反例看清它失效的边界条件，并配一道小测。"},
                {"id": "st_ug_cs4", "tag": "代码+小测", "title": "学完即练：手写核心逻辑并查错", "reason": "把听懂转化为写得对", "mode": "quiz", "prompt": "给我出一道大学计算机核心基础题，要求结合边界条件分析，我回答后请指出我的思维盲区。"},
            ]
        if is_math:
            return [
                {"id": "st_ug_ma1", "tag": "几何直觉", "title": "先看懂几何图像，再推导严密定义", "reason": "避免对着抽象符号死记硬背", "mode": "tutor", "prompt": f"围绕大学{mj or '数学'}的核心概念，先给我最清晰的几何或物理直觉，再一步步过渡到严密数学表达。"},
                {"id": "st_ug_ma2", "tag": "定理脉络", "title": "把分散的定理连成一张推导网络", "reason": "看清哪些是公理出发点，哪些是自然推论", "mode": "tutor", "prompt": f"帮我梳理{mj or '本学科'}里几个核心定理之间的逻辑依赖关系，先从最底层的直觉桥梁讲起。"},
                {"id": "st_ug_ma3", "tag": "反例检验", "title": "条件少一条会怎样？典型反例集", "reason": "用反例钉死定理适用边界", "mode": "tutor", "prompt": f"给我讲一个{mj or '数学'}里最经典的反例，看看少了一个假设条件后结论为什么会失效。"},
                {"id": "st_ug_ma4", "tag": "费曼检验", "title": "我来复述证明思路，你帮我纠偏", "reason": "讲得清每一步的动机才算真掌握", "mode": "feynman", "prompt": "我想用自己的话复述一个刚学的定理证明思路，请你帮我检查哪里跳步或逻辑不严密。"},
            ]
        focus_subj = mj or "专业核心"
        return [
            {"id": "st_ug_1", "tag": "直觉→推导", "title": f"系统拆解{focus_subj}的一个核心概念", "reason": "先建立大纲和直觉，再逐点吃透", "mode": "tutor", "prompt": f"请带我系统学习{focus_subj}里最基础也最关键的一个核心概念，先给简洁大纲并从第一点讲起。"},
            {"id": "st_ug_2", "tag": "前置排查", "title": "检查我的前置基础有没有隐性漏洞", "reason": "先补齐卡壳根源，后面学得更顺", "mode": "tutor", "prompt": f"我想学好{focus_subj}，请用 1 个诊断小问题帮我测测当前最需要补齐的前置基础。"},
            {"id": "st_ug_3", "tag": "例题精讲", "title": "从完整范例拆解解题与思考路径", "reason": "看懂每一步为什么这么想", "mode": "tutor", "prompt": f"请用一道代表性范例带我理解{focus_subj}的核心分析方法，每一步说明思考动机。"},
            {"id": "st_ug_4", "tag": "费曼复述", "title": "用自己的话讲一遍，AI 帮我查缺补漏", "reason": "主动输出比被动阅读记忆率高得多", "mode": "feynman", "prompt": "我想试着把一个刚学的概念讲给你听，请你指出我遗漏或说偏的地方。"},
        ]

    # neutral（未设定学段/跳过初始化时的纯净中立起步）
    return [
        {"id": "st_nu_1", "tag": "自由提问", "title": "从此刻最想弄懂的一个问题开始", "reason": "无需填表，直接聊，知络会边学边记住你的节奏", "mode": "tutor", "prompt": "我想从零开始弄懂一个新概念，请先问我今天想学什么，再按我的基础由浅入深带我拆解。"},
        {"id": "st_nu_2", "tag": "费曼复述", "title": "讲一个你已经知道的概念来检验理解", "reason": "用对话发现隐性盲区，并自动沉淀为笔记", "mode": "feynman", "prompt": "我想用费曼学习法检验自己对一个概念的理解，等我说完后帮我指出准确之处和遗漏点。"},
        {"id": "st_nu_3", "tag": "笔记串联", "title": "把零散想法写进笔记，用 # 和双链织网", "reason": "支持 Obsidian 风格标题索引、标签与双链查询", "mode": "chat", "prompt": "帮我示范如何把一个主题拆成清晰的 Markdown 标题大纲，并用 #标签 和 [[双链]] 建立关联。"},
        {"id": "st_nu_4", "tag": "随时校准", "title": "让 AI 记住你偏好的讲解方式", "reason": "随时切换慢讲类比、硬核推导、图解或代码实战", "mode": "chat", "prompt": "请你简短问我 2 个问题，帮我快速确定最适合我的讲解节奏和表达方式。"},
    ]


def _has_real_learning_behavior() -> bool:
    """零 LLM 检查是否已产生真实学习行为或非私密知识资料（空库或仅有私密笔记时严格返回 False）。"""
    try:
        from ..vault import store as _vstore
        is_iso = _vstore.is_isolated_path
    except Exception:  # noqa: BLE001
        is_iso = lambda p: str(p or "").replace("\\", "/").lstrip("/").startswith(("_private/", "_memories/", "_inbox/")) or ".conflict-" in str(p or "")
    try:
        for cr in db.q("SELECT note_path FROM concepts WHERE COALESCE(kind, 'concept') != 'idea'"):
            np_val = str(cr.get("note_path") or "").strip()
            if not np_val or not is_iso(np_val):
                return True
        for evr in db.q(
            "SELECT c.note_path FROM concept_behavior_events e LEFT JOIN concepts c ON c.id = e.concept_id LIMIT 50"
        ):
            np_val = str(evr.get("note_path") or "").strip()
            if not np_val or not is_iso(np_val):
                return True
        if db.q1("SELECT 1 FROM messages WHERE COALESCE(hidden, 0)=0 AND role='user' LIMIT 1"):
            return True
        if db.q1("SELECT 1 FROM review_cards LIMIT 1") or db.q1("SELECT 1 FROM attempts LIMIT 1"):
            return True
        if db.q1("SELECT 1 FROM goals WHERE active=1 LIMIT 1"):
            return True
        for nr in db.q("SELECT path FROM notes"):
            p = str(nr.get("path") or "").strip()
            if p and not is_iso(p):
                return True
    except Exception:  # noqa: BLE001
        log.debug("Failed to check real learning behavior signals", exc_info=True)
    return False


def build_adaptive_home_blueprint(profile: dict | None = None) -> dict[str, Any]:
    """根据当前学习者画像、近期信号与老虎机策略，生成初始界面与今日页的自适应蓝图。"""
    prof = profile if isinstance(profile, dict) else get_profile()
    stage = str(prof.get("stage") or "").strip()
    grade = str(prof.get("grade") or "").strip()
    major = str(prof.get("major") or "").strip()
    goal = str(prof.get("goal") or "").strip()
    prefs = dict(prof.get("prefs") or {})
    stage_key = _detect_stage_key(stage)
    has_identity = bool(stage or grade or major)
    has_real = _has_real_learning_behavior()

    stage_meta: dict[str, dict[str, Any]] = {
        "elementary": {
            "stage_label": "小学探索模式",
            "headline": f"{grade or '小学'}趣味探索空间",
            "tagline": "每次一小步，多用生活故事、画图与动手小实验，把抽象概念变好玩。",
            "recommended_block_minutes": 15,
            "density": "light",
            "empty_cta": "用一个好玩的问题开始",
        },
        "middle": {
            "stage_label": "初中打牢模式",
            "headline": f"{grade or '初中'}基础与模型空间",
            "tagline": "先把概念图像和解题模型连起来，每节配 1 道小测稳步巩固。",
            "recommended_block_minutes": 25,
            "density": "balanced",
            "empty_cta": "从一个核心概念开始",
        },
        "high": {
            "stage_label": "高中提分模式",
            "headline": f"{grade or '高中'}{(' · ' + major) if major else ''}冲刺工作台",
            "tagline": "聚焦高频题型通法、边界反例与限时变式，专治一听就懂一做就错。",
            "recommended_block_minutes": 30,
            "density": "focused",
            "empty_cta": "拆解一个高频难点",
        },
        "undergrad": {
            "stage_label": "大学体系模式",
            "headline": f"{major or '大学本科'}体系化知识工作台",
            "tagline": "从直觉模型到严密推导与代码/例题实现，把多门课程织成可迁移的知识网。",
            "recommended_block_minutes": 35,
            "density": "structured",
            "empty_cta": "进入今日主线学习",
        },
        "grad": {
            "stage_label": "研究深研模式",
            "headline": f"{major or '研究生'}深度研读空间",
            "tagline": "直击核心假设、反例边界与跨领域同构，支持精读拆解与高密度推导。",
            "recommended_block_minutes": 40,
            "density": "dense",
            "empty_cta": "开始深度推导或精读",
        },
        "career": {
            "stage_label": "工程实战模式",
            "headline": f"{major or '职业进阶'}实战演练台",
            "tagline": "少废话直奔架构权衡、最小可运行范例与真实故障复盘，15–25 分钟高效推进。",
            "recommended_block_minutes": 25,
            "density": "focused",
            "empty_cta": "切入实战问题",
        },
        "neutral": {
            "stage_label": "纯净中立模式",
            "headline": "空白知识工作台",
            "tagline": "未预设任何学段与学科模板；随时直接提问或记录笔记，知络会随互动逐步贴合你的习惯。",
            "recommended_block_minutes": 25,
            "density": "clean",
            "empty_cta": "直接提问开始",
        },
    }
    meta = stage_meta.get(stage_key, stage_meta["neutral"])
    subj = major or None
    strat_id = current_strategy(subj)
    strat_info = STRATEGIES.get(strat_id, {"name": strat_id, "label": ""})
    stats = bandit_stats(subj)
    strat_stat = next((x for x in stats if x["strategy"] == strat_id), None)
    sigs = recent_signals(6, subj)
    adapt = adapt_state(sigs)

    pace_lbl = PREF_OPTIONS["pace"].get(prefs.get("pace"), "中")
    way_lbl = PREF_OPTIONS["way"].get(prefs.get("way"), "直接讲授")
    form_lbl = PREF_OPTIONS["form"].get(prefs.get("form"), "文字为主")
    order_lbl = PREF_OPTIONS["order"].get(prefs.get("order"), "先例子后定义")
    active_rules = [r for r in (prefs.get("rules") or []) if isinstance(r, dict) and r.get("enabled", True) and str(r.get("text") or "").strip()]

    chips = [
        {"id": k, "label": v["label"], "desc": v["desc"], "active": (
            (k == "slower" and prefs.get("pace") == "slow")
            or (k == "faster" and prefs.get("pace") == "fast")
            or (k == "more_visual" and prefs.get("form") == "visual")
            or (k == "more_code" and prefs.get("form") == "code")
            or (k == "more_socratic" and prefs.get("way") == "socratic")
        )}
        for k, v in CALIBRATION_PRESETS.items()
    ]

    real_recs: list[dict[str, Any]] = []
    if has_real:
        try:
            from . import planner as _planner
            real_recs = _planner.recommendations()
        except Exception:  # noqa: BLE001
            real_recs = []

    return {
        "stage_key": stage_key,
        "has_identity": has_identity,
        "has_real_learning": has_real,
        "recommendations_source": "graph" if real_recs else "empty",
        "recommendations": real_recs,
        "stage_label": meta["stage_label"],
        "headline": meta["headline"],
        "tagline": meta["tagline"],
        "empty_cta": meta["empty_cta"],
        "density": meta["density"],
        "recommended_block_minutes": meta["recommended_block_minutes"],
        "tone_badge": f"节奏{pace_lbl} · {way_lbl} · {form_lbl}",
        "prefs_summary": {
            "order": order_lbl,
            "way": way_lbl,
            "form": form_lbl,
            "pace": pace_lbl,
            "rules_count": len(active_rules),
            "rules_preview": [str(r.get("text") or "")[:64] for r in active_rules[:3]],
        },
        "active_strategy": {
            "id": strat_id,
            "name": strat_info["name"],
            "label": strat_info["label"],
            "mean": strat_stat["mean"] if strat_stat else 0.5,
            "pulls": strat_stat["pulls"] if strat_stat else 0,
        },
        "adapt_state": adapt,
        "starter_prompts": _starter_prompts_for_profile(stage_key, major, goal),
        "calibration_chips": chips,
    }


def _merge_calibration_rule(existing_rules: list[dict], new_rule: dict) -> list[dict]:
    rules = [dict(r) for r in (existing_rules or []) if isinstance(r, dict) and str(r.get("text") or "").strip()]
    rid = str(new_rule.get("id") or "")
    # 互斥的节奏规则自动替换，避免同时存在「放慢」与「加快」两条矛盾规则（绝不删除 pinned 锁定规则）
    conflict_ids = {"cal_slower": {"cal_faster"}, "cal_faster": {"cal_slower"}}.get(rid, set())
    rules = [r for r in rules if r.get("pinned") or (str(r.get("id") or "") != rid and str(r.get("id") or "") not in conflict_ids)]
    rules.insert(0, dict(new_rule))
    pinned = [r for r in rules if r.get("pinned")]
    unpinned = [r for r in rules if not r.get("pinned")]
    return (pinned + unpinned[:max(0, 12 - len(pinned))])[:MAX_TOTAL_HABITS]


async def calibrate_learning_habits(
    *,
    feedback_kind: str = "auto_ai",
    note: str = "",
    use_ai: bool = False,
    subject: str | None = None,
) -> dict[str, Any]:
    """根据一键习惯反馈或 AI 诊断，更新学习画像、偏好规则与教学策略老虎机。"""
    prof = get_profile()
    subj = (subject or prof.get("major") or "").strip() or None
    prefs = dict(prof.get("prefs") or {})
    existing_rules = list(prefs.get("rules") or [])
    applied: list[str] = []
    used_ai = False
    summary = ""

    fk = (feedback_kind or "auto_ai").strip().lower()
    clean_note = str(note or "").strip()[:300]

    if fk in CALIBRATION_PRESETS:
        preset = CALIBRATION_PRESETS[fk]
        pref_patch = dict(preset["prefs"])
        scoped_rule = {
            **preset["rule"],
            "subject": _normalize_habit_subject(subj),
            "origin": "preset",
            "pinned": False,
            "evidence": f"一键校准：{preset['label']}",
            "updated_at": db.now(),
        }
        merged_rules = _merge_calibration_rule(existing_rules, scoped_rule)
        pref_patch["rules"] = merged_rules
        prof = update_profile({"prefs": pref_patch})
        if preset.get("signal"):
            record_signal(preset["signal"], subject=subj)
        strat = preset["strategy"]
        update_strategy(subj, strat, 0.92)
        _lset(f"strategy.{_subj(subj)}", strat)
        applied.append(f"已切换为「{preset['label']}」")
        applied.append(f"当前策略更新为「{STRATEGIES[strat]['name']}」")
        summary = f"已按「{preset['label']}」完成校准，下一轮 AI 讲解将立即按新节奏与方法生效。"

    if clean_note:
        note_patch, note_labels, _ = extract_teaching_prefs_from_note(clean_note)
        if note_patch:
            prof = update_profile({"prefs": note_patch})
            applied.extend(note_labels[:3])

    if fk == "auto_ai" or use_ai:
        # 收集学段、近期信号与错题概况，调用当前已配置模型生成 2 条个性化教学微调规则
        sigs = recent_signals(8, subj)
        adapt = adapt_state(sigs)
        stage_key = _detect_stage_key(prof.get("stage") or "")
        wrong_causes: list[str] = []
        try:
            from . import exercises as _ex
            for w in (_ex.wrong_book() or [])[:5]:
                c = str(w.get("cause") or "").strip()
                if c and c not in wrong_causes:
                    wrong_causes.append(c)
        except Exception:  # noqa: BLE001
            log.debug("Failed to collect wrong_book causes for habit calibration", exc_info=True)

        ai_json: dict[str, Any] | None = None
        try:
            from ..providers.registry import llm_for
            from ..util import parse_json
            llm = llm_for("tutor")
            if str((getattr(llm, "model", None) or {}).get("provider") or "mock") != "mock":
                from ..harness import assembler
                assembled = assembler.build_scenario_prompt(
                    "habit_calibrate",
                    task_payload=(
                        "请根据学习者当前信息，只输出一段合法 JSON 对象（不要加 markdown 代码块或多余解释）：\n"
                        '{"pace":"slow|normal|fast","way":"socratic|lecture|analogy|derivation","form":"text|visual|formula|code",'
                        '"order":"inductive|deductive","strategy":"example_analogy|definition_derive|socratic|visual_first|code_analogy|worked_example",'
                        '"rules":["一条简洁具体的教学规则（≤36字）","第二条规则（≤36字）"],"summary":"一句话告诉学生本次校准改了什么（≤45字）"}\n'
                        f"目标学科：{subj or '通用底线'}\n"
                        f"当前偏好：{prefs.get('order')}/{prefs.get('way')}/{prefs.get('form')}/{prefs.get('pace')}\n"
                        f"近期信号：{sigs or ['暂无']}（系统判定：{adapt['label']}）\n"
                        f"常见错因：{wrong_causes or ['暂无']}\n"
                        f"学习者补充诉求：{clean_note or '请结合我的学段和学习状态自动优化讲解方式'}"
                    ),
                    include_learner=True,
                    subject=subj,
                )
                sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
                try:
                    ai_json = await llm.json(assembled.user_prompt, system=sys_full, purpose="adapt_calibrate", max_tokens=500, default=None)
                except Exception:  # noqa: BLE001
                    ai_json = None
                if not isinstance(ai_json, dict) or not (ai_json.get("rules") or ai_json.get("strategy")):
                    raw_txt = await llm.text(assembled.user_prompt, system=sys_full, purpose="adapt_calibrate", max_tokens=500, temperature=0.2)
                    ai_json = parse_json(raw_txt, None)
        except Exception as e:  # noqa: BLE001
            log.warning("AI 自适应校准降级为本地规则引擎: %s", e)
            ai_json = None

        if isinstance(ai_json, dict) and (ai_json.get("rules") or ai_json.get("strategy") or ai_json.get("pace")):
            used_ai = True
            patch: dict[str, Any] = {}
            for pk in ("pace", "way", "form", "order"):
                val = str(ai_json.get(pk) or "").strip()
                if val in PREF_OPTIONS[pk]:
                    patch[pk] = val
            new_rules = list((prof.get("prefs") or {}).get("rules") or [])
            target_hab_subj = _normalize_habit_subject(subj)
            # 替换该学科旧的未锁定 AI 自动校准规则（绝不碰用户 pinned 规则）
            new_rules = [
                r for r in new_rules
                if not (str(r.get("id") or "").startswith("ai_auto_") and _normalize_habit_subject(r.get("subject")) == target_hab_subj and not r.get("pinned"))
            ]
            raw_rules = ai_json.get("rules") or []
            if isinstance(raw_rules, list):
                from ..harness.expression import sanitize_learner_text
                for i, rt in enumerate(raw_rules[:3]):
                    clean_r, _ = sanitize_learner_text(str(rt or ""))
                    clean_r = clean_r.strip()[:MAX_HABIT_RULE_CHARS]
                    if clean_r:
                        ok_g, _, _ = check_habit_write_guardrail(
                            subject=target_hab_subj,
                            category="AI 习惯校准",
                            text=clean_r,
                            reason=clean_note,
                            existing_rules=new_rules,
                        )
                        if not ok_g:
                            continue
                        new_rules.insert(0, {
                            "id": f"ai_auto_{target_hab_subj}_{i}"[:48],
                            "subject": target_hab_subj,
                            "category": "AI 习惯校准",
                            "text": clean_r,
                            "enabled": True,
                            "origin": "ai_observed",
                            "pinned": False,
                            "evidence": clean_note[:100] or "AI 结合学段、近期信号与错因校准",
                            "updated_at": db.now(),
                        })
            pinned_keep = [r for r in new_rules if r.get("pinned")]
            unpinned_keep = [r for r in new_rules if not r.get("pinned")]
            patch["rules"] = (pinned_keep + unpinned_keep)[:MAX_TOTAL_HABITS]
            prof = update_profile({"prefs": patch})
            strat = str(ai_json.get("strategy") or "").strip()
            if strat in STRATEGIES:
                update_strategy(subj, strat, 0.9)
                _lset(f"strategy.{_subj(subj)}", strat)
                applied.append(f"AI 选定策略：{STRATEGIES[strat]['name']}")
            if ai_json.get("summary"):
                from ..harness.expression import sanitize_learner_text
                sum_txt, _ = sanitize_learner_text(str(ai_json["summary"]))
                summary = sum_txt.strip()[:120]
            if not applied:
                applied.append("已由 AI 根据学段与近期表现生成专属讲解规则")
        else:
            # 确定性本地自适应引擎（无在线模型时也保证真实生效）
            stage_defaults = {
                "elementary": ({"pace": "slow", "order": "inductive", "way": "analogy", "form": "visual", "length": "brief"}, "example_analogy", "多用生活故事与画图，每次只讲一个小知识点并配 1 道趣味题"),
                "middle": ({"pace": "normal", "order": "inductive", "way": "lecture", "form": "visual", "length": "standard"}, "worked_example", "先画直观图示再拆解标准例题，标清容易丢分的符号与步骤"),
                "high": ({"pace": "normal", "order": "inductive", "way": "derivation", "form": "formula", "length": "standard"}, "worked_example", "围绕高频题型拆解条件翻译、临界边界与规范解题步骤"),
                "undergrad": ({"pace": "normal", "order": "inductive", "way": "lecture", "form": "visual", "length": "standard"}, "visual_first", "先建立直觉模型再过渡到严格推导与工程/代码对照"),
                "grad": ({"pace": "fast", "order": "deductive", "way": "derivation", "form": "formula", "length": "standard"}, "definition_derive", "直击核心假设、推导链条、边界反例与跨方法权衡"),
                "career": ({"pace": "fast", "order": "inductive", "way": "lecture", "form": "code", "length": "brief"}, "code_analogy", "围绕工程权衡与最小可运行代码范例展开，减少冗余铺垫"),
                "neutral": ({"pace": "normal", "order": "inductive", "way": "lecture", "form": "visual", "length": "standard"}, "example_analogy", "用清晰例子引入核心思路，保持单步推进并按你的反馈随时调整深浅"),
            }
            p_def, s_def, r_txt = stage_defaults.get(stage_key, stage_defaults["neutral"])
            patch = dict(p_def)
            if adapt["pace"] == "slow":
                patch["pace"] = "slow"
                s_def = "example_analogy"
            elif adapt["pace"] == "fast":
                patch["pace"] = "fast"
            target_hab_subj = _normalize_habit_subject(subj)
            cur_rules = [
                r for r in list((prof.get("prefs") or {}).get("rules") or [])
                if not (str(r.get("id") or "").startswith("ai_auto_") and _normalize_habit_subject(r.get("subject")) == target_hab_subj and not r.get("pinned"))
            ]
            if clean_note:
                ok_g, _, _ = check_habit_write_guardrail(
                    subject=target_hab_subj,
                    category="学习者自述",
                    text=clean_note,
                    reason="手动习惯校准输入",
                    existing_rules=cur_rules,
                )
                if ok_g:
                    cur_rules.insert(0, {
                        "id": f"ai_auto_note_{target_hab_subj}"[:48],
                        "subject": target_hab_subj,
                        "category": "学习者自述",
                        "text": clean_note[:MAX_HABIT_RULE_CHARS],
                        "enabled": True,
                        "origin": "manual",
                        "pinned": False,
                        "evidence": "手动习惯校准输入",
                        "updated_at": db.now(),
                    })
            cur_rules.insert(0, {
                "id": f"ai_auto_{target_hab_subj}_0"[:48],
                "subject": target_hab_subj,
                "category": "自适应习惯",
                "text": r_txt[:MAX_HABIT_RULE_CHARS],
                "enabled": True,
                "origin": "ai_observed",
                "pinned": False,
                "evidence": f"按学段({stage_key})与近期学习信号校准",
                "updated_at": db.now(),
            })
            pinned_cur = [r for r in cur_rules if r.get("pinned")]
            unpinned_cur = [r for r in cur_rules if not r.get("pinned")]
            patch["rules"] = (pinned_cur + unpinned_cur)[:MAX_TOTAL_HABITS]
            prof = update_profile({"prefs": patch})
            update_strategy(subj, s_def, 0.88)
            _lset(f"strategy.{_subj(subj)}", s_def)
            applied.append(f"按「{stage_key}」画像与近期信号校准策略为「{STRATEGIES[s_def]['name']}」")
            if not summary:
                summary = f"已结合你的学段与近期状态校准教学习惯（策略：{STRATEGIES[s_def]['name']}）。"

    bp = build_adaptive_home_blueprint(prof)
    return {
        "ok": True,
        "used_ai": used_ai,
        "applied_changes": applied,
        "summary": summary or "已完成学习习惯校准。",
        "profile": prof,
        "blueprint": bp,
        "instruction": teaching_instruction(subj),
    }


__all__ = ["get_profile", "update_profile", "teaching_instruction", "record_signal", "STRATEGIES",
           "choose_strategy", "current_strategy", "update_strategy", "bandit_stats", "adapt_state",
           "recent_signals", "extract_teaching_prefs_from_note", "apply_goal_note_habits", "adapt_habit_rule",
           "check_habit_write_guardrail", "check_memory_tool_write_guardrail", "check_dialogue_memory_guardrail",
           "normalize_habit_rules", "list_habit_subjects", "learning_stats", "habit_budget_summary",
           "GLOBAL_HABIT_SUBJECT", "CANONICAL_HABIT_SLOTS", "MAX_HABIT_SLOTS", "MAX_HABIT_RULE_CHARS",
           "MAX_HABIT_TOTAL_CHARS", "MAX_INSTRUCTION_TOKENS",
           "SIGNALS", "PREF_OPTIONS", "DEFAULT_PROFILE",
           "CALIBRATION_PRESETS", "build_adaptive_home_blueprint", "calibrate_learning_habits"]
