"""今日主线与学习规划核心：目标/停车场 CRUD、动态偏航主线、任务块状态机、今日队列与冲刺配置。"""
from __future__ import annotations

import calendar as _calendar
import logging
import math
import re
from datetime import date as _date, datetime, time, timedelta, timezone
from typing import Any

import numpy as np

from .. import accel, config, db
from ..errors import DomainValueError
from ..util import from_blob
from pydantic import ValidationError

from . import NotFound, fsrs

log = logging.getLogger("kw.learn")

# 每类任务的时间估算（分钟）
MIN_PER_PREREQ = 10
MIN_PER_REVIEW = 1.5
MIN_PER_WRONG = 3.0
MIN_PER_NEW = 15
MIN_PER_PRACTICE = 2.0
REVIEW_SHARE = 0.3          # 复习最多占总时长比例
WRONG_SHARE = 0.25          # 错题最多占比
MAX_NEW_PER_DAY = 3
MAX_AUTO_PREREQ = 2         # 每日红区前置自动插队硬上限（防刷屏）


def _max_new_for_budget(total_minutes: int) -> int:
    """按每日预算动态伸缩新学概念上限（每 15 分钟约 1 项，保底 2 项、封顶 12 项），避免 120+ 分钟计划被死锁在 3 项。"""
    return max(2, min(12, int(round(max(15, int(total_minutes or 60)) / float(MIN_PER_NEW)))))
PREREQ_RED_MASTERY = 0.45
PREREQ_RED_RISK = 0.55
PREREQ_YELLOW_MASTERY = 0.65
PREREQ_YELLOW_RISK = 0.40
CHAT_ACTIVE_GAP_MIN = 10.0  # 相邻消息超过 10 分钟视为中途离开，按单轮上限封顶
CHAT_SINGLE_TURN_MIN = 2.0
GOAL_FIELDS = ("title", "target_date", "daily_minutes", "concepts", "active")


def _graph():
    try:
        from ..graph import graph as G  # noqa: N812
        return G
    except ImportError:
        return None


def _gcall(name: str, *args: Any, default: Any = None, **kw: Any) -> Any:
    G = _graph()
    fn = getattr(G, name, None) if G is not None else None
    if fn is None:
        return default
    try:
        return fn(*args, **kw)
    except Exception as e:  # noqa: BLE001
        log.warning("graph.%s 调用失败: %s", name, e)
        return default


def _check_date(d: str | None) -> str:
    """校验 YYYY-MM-DD；None 表示按 rollover_hour 计算的逻辑今天。"""
    if d is None or d == "":
        return config.logical_today().isoformat()
    try:
        return _date.fromisoformat(str(d)).isoformat()
    except ValueError:
        raise DomainValueError("ERR_LEARN_DATE_FORMAT_INVALID") from None


def days_remaining_to(target_date: str | None, today: _date | None = None) -> int | None:
    """统一的目标倒计时口径：按逻辑自然日直接相减（未来 > 0、今日 == 0、已过期 < 0），各处严格一致。"""
    if not target_date:
        return None
    try:
        d = _date.fromisoformat(str(target_date)[:10])
    except ValueError:
        return None
    base = today or config.logical_today()
    return (d - base).days



def _iso_to_local_date(ts: str | None) -> str:
    """将 ISO 时间戳（含 UTC Z 或偏移量）转为按 rollover_hour 切分的逻辑自然日 YYYY-MM-DD。"""
    return config.iso_to_logical_date(ts)


def _is_isolated_note_path(path: str | None) -> bool:
    """复用 Vault 隔离墙判定（含 _private/、_memories/、_inbox/ 及用户自定义 private_folders）。"""
    p = str(path or "").strip()
    if not p:
        return False
    try:
        from ..vault import store as _vstore
        return bool(_vstore.is_isolated_path(p))
    except Exception:  # noqa: BLE001
        norm = p.replace("\\", "/").lstrip("/")
        return norm.startswith(("_private/", "_memories/", "_inbox/")) or "/_private/" in norm or ".conflict-" in norm



# ================================================================ 目标
_GOAL_NAME_NORM_RE = re.compile(r"[\s_\-·/\\()（）\[\]【】,，:：]+")
_GOAL_TOKEN_RE = re.compile(r"[A-Za-z0-9]{2,}|[\u4e00-\u9fff]{2,}")


def _norm_goal_concept_key(text: str | None) -> str:
    return _GOAL_NAME_NORM_RE.sub("", str(text or "")).casefold()


def _load_goal_progress_concepts() -> list[dict[str, Any]]:
    try:
        return db.q(
            "SELECT id, name, subject, mastery, status FROM concepts "
            "WHERE COALESCE(kind, 'concept') != 'idea'"
        )
    except Exception:  # noqa: BLE001
        log.debug("Failed loading concepts for goal_progress computation", exc_info=True)
        return []


def _compute_goal_progress(
    goal_row: dict[str, Any],
    concepts_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """确定性计算长期目标的累计概念掌握进度（0 LLM，支持目标拆解长名与实学短名同科对齐）。"""
    from ..graph import subjects as _subjects

    all_c = _load_goal_progress_concepts() if concepts_rows is None else concepts_rows
    title = str(goal_row.get("title") or "").strip()
    raw_refs = [str(x).strip() for x in (goal_row.get("concepts") or []) if str(x).strip()]
    goal_subj = _subjects.normalize_subject("", title)

    by_id: dict[str, dict[str, Any]] = {}
    by_norm: dict[str, dict[str, Any]] = {}
    enriched: list[tuple[dict[str, Any], str, str, set[str]]] = []
    for c in all_c:
        cid = str(c.get("id") or "").strip()
        cname = str(c.get("name") or "").strip()
        if not cid or not cname:
            continue
        cnorm = _norm_goal_concept_key(cname)
        csubj = _subjects.normalize_subject(str(c.get("subject") or ""), cname)
        ctoks = {t.casefold() for t in _GOAL_TOKEN_RE.findall(cname) if len(t) >= 2}
        by_id[cid] = c
        prev = by_norm.get(cnorm)
        if prev is None or float(c.get("mastery") or 0.0) > float(prev.get("mastery") or 0.0):
            by_norm[cnorm] = c
        enriched.append((c, cnorm, csubj, ctoks))

    def _same_track(subj_a: str, subj_b: str) -> bool:
        if not subj_a or not subj_b:
            return True
        if subj_a == subj_b:
            return True
        return _subjects.are_subjects_same_track(subj_a, subj_b)

    def _match_ref(ref: str) -> dict[str, Any] | None:
        exact = by_id.get(ref) or by_norm.get(_norm_goal_concept_key(ref))
        ref_name = str(exact.get("name") or ref) if exact else ref
        ref_norm = _norm_goal_concept_key(ref_name)
        ref_subj = (
            _subjects.normalize_subject(str(exact.get("subject") or ""), ref_name)
            if exact
            else (_subjects.normalize_subject("", ref_name) or goal_subj)
        )
        exact_m = float(exact.get("mastery") or 0.0) if exact else -1.0
        # 精确命中且已有真实掌握进展时直接采用；若精确命中的概念仍为 0% 或未命中，
        # 在同科内寻找规范子串 / 共享技术词的实学短名概念对齐最高掌握度
        if exact is not None and exact_m > 0.0:
            return exact
        if len(ref_norm) < 2:
            return exact
        ref_toks = {t.casefold() for t in _GOAL_TOKEN_RE.findall(ref_name) if len(t) >= 2}
        best: dict[str, Any] | None = exact
        best_m = exact_m
        for cand, cnorm, csubj, ctoks in enriched:
            if not cnorm or len(cnorm) < 2:
                continue
            cand_m = float(cand.get("mastery") or 0.0)
            if cand_m <= best_m:
                continue
            if ref_subj and csubj and not _same_track(ref_subj, csubj):
                continue
            sub_hit = (cnorm in ref_norm) or (ref_norm in cnorm)
            tok_overlap = len(ref_toks & ctoks) if (ref_toks and ctoks) else 0
            if sub_hit or tok_overlap >= 2:
                best = cand
                best_m = cand_m
        return best

    evaluated: list[dict[str, Any] | None] = []
    if raw_refs:
        for ref in raw_refs:
            evaluated.append(_match_ref(ref))
    elif goal_subj and goal_subj not in _subjects.GENERIC_SUBJECTS:
        evaluated = [c for c, _cn, csubj, _ct in enriched if csubj and _same_track(goal_subj, csubj)]

    total = len(evaluated)
    if total == 0:
        return {
            "ratio": 0.0,
            "pct": 0,
            "mastered": 0,
            "learning": 0,
            "total": 0,
            "avg_mastery": 0.0,
        }

    mastered = 0
    learning = 0
    mastery_sum = 0.0
    credit_sum = 0.0
    for c in evaluated:
        if not c:
            continue
        m = max(0.0, min(1.0, float(c.get("mastery") or 0.0)))
        st = str(c.get("status") or "new").strip().lower()
        mastery_sum += m
        if st == "mastered" or m >= 0.78:
            mastered += 1
            credit_sum += 1.0
        else:
            if st in ("learning", "review") or m > 0.0:
                learning += 1
            credit_sum += m

    avg_mastery = round(mastery_sum / total, 4)
    ratio = round(max(0.0, min(1.0, credit_sum / total)), 4)
    return {
        "ratio": ratio,
        "pct": int(round(ratio * 100)),
        "mastered": mastered,
        "learning": learning,
        "total": total,
        "avg_mastery": avg_mastery,
    }


def _goal_out(r: dict | None, *, concepts_rows: list[dict[str, Any]] | None = None) -> dict | None:
    if r is None:
        return None
    r["concepts"] = config.loads(r.get("concepts"), []) or []
    r["active"] = bool(r.get("active"))
    rem = days_remaining_to(r.get("target_date"))
    r["days_remaining"] = rem
    r["is_overdue"] = bool(rem is not None and rem < 0)
    r["overdue_days"] = abs(rem) if (rem is not None and rem < 0) else 0
    r["is_due_today"] = bool(rem == 0)
    r["goal_progress"] = _compute_goal_progress(r, concepts_rows=concepts_rows)
    return r


def _goal_fields(fields: dict) -> dict:
    out: dict[str, Any] = {}
    for k, v in fields.items():
        if k not in GOAL_FIELDS:
            raise DomainValueError("ERR_LEARN_GOAL_FIELD_UNKNOWN", params={"field": str(k)})
        if k == "title":
            v = (v or "").strip()
            if not v:
                raise DomainValueError("ERR_LEARN_GOAL_TITLE_EMPTY")
            out[k] = v[:200]
        elif k == "target_date":
            out[k] = _check_date(v) if v else None
        elif k == "daily_minutes":
            if v is None:
                out[k] = None
            else:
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
                out[k] = m
        elif k == "concepts":
            if v is None:
                v = []
            if not isinstance(v, list):
                raise DomainValueError("ERR_LEARN_CONCEPTS_NOT_LIST")
            out[k] = config.dumps([str(x).strip() for x in v if str(x).strip()][:50])
        elif k == "active":
            out[k] = 1 if v else 0
    return out


def _learner_get(key: str, default: Any = None) -> Any:
    row = db.q1("SELECT value FROM learner WHERE key=?", (key,))
    return config.loads(row["value"], default) if row else default


def _learner_set(key: str, value: Any) -> None:
    db.exec("INSERT OR REPLACE INTO learner (key, value) VALUES (?, ?)", (key, config.dumps(value)))


def _max_activity_rowids() -> tuple[int, int]:
    """返回当前 concept_behavior_events 与 user messages 的最大 rowid，用于单调水印判断实时跨科活动。"""
    ev_row = db.q1("SELECT COALESCE(MAX(rowid), 0) AS m FROM concept_behavior_events") or {}
    msg_row = db.q1("SELECT COALESCE(MAX(rowid), 0) AS m FROM messages WHERE COALESCE(hidden, 0)=0 AND role='user'") or {}
    return int(ev_row.get("m") or 0), int(msg_row.get("m") or 0)


def _mark_goal_epoch(d: str | None = None) -> None:
    """目标显式增删改时记录当前事件/消息单调水印，防止更早的演示/旧事件立即覆盖新设定目标。"""
    day_str = _check_date(d)
    try:
        ev_id, msg_id = _max_activity_rowids()
        _learner_set(f"plan_goal_epoch.{day_str}", {"event_rowid": ev_id, "msg_rowid": msg_id, "ts": db.now()})
    except Exception:  # noqa: BLE001
        log.warning("Failed to persist plan_goal_epoch watermark for %s", day_str, exc_info=True)


def _get_goal_epoch(d: str) -> tuple[int, int]:
    try:
        ep = _learner_get(f"plan_goal_epoch.{d}", {}) or {}
        if isinstance(ep, dict):
            return int(ep.get("event_rowid") or 0), int(ep.get("msg_rowid") or 0)
    except Exception:  # noqa: BLE001
        log.debug("Failed to read plan_goal_epoch watermark for %s", d, exc_info=True)
    return 0, 0


def get_mainline_pin(date: str | None = None) -> dict[str, Any]:
    """读取指定逻辑自然日的「锁定今日主线」图钉状态（存储在 learner 表，随重置清空，跨刷新持久）。"""
    d = _check_date(date)
    saved = _learner_get(f"plan_pin.{d}", None)
    if isinstance(saved, dict):
        return {
            "date": d,
            "pinned": bool(saved.get("pinned", False)),
            "updated": saved.get("updated"),
        }
    row = db.q1("SELECT payload FROM plans WHERE date=?", (d,))
    old = config.loads(row["payload"], None) if row else None
    return {
        "date": d,
        "pinned": bool((old or {}).get("pinned", False)),
        "updated": None,
    }


def set_mainline_pin(pinned: bool, date: str | None = None) -> dict[str, Any]:
    """切换指定逻辑自然日的「锁定今日主线」图钉状态并返回更新后的计划。"""
    d = _check_date(date)
    flag = bool(pinned)
    now_iso = db.now()
    # 先确保当日计划已落库（使用变更前状态读取，防止先写 False 触发旧活动立即改道）
    plan = daily_plan(d)
    _learner_set(f"plan_pin.{d}", {"date": d, "pinned": flag, "updated": now_iso})
    plan["pinned"] = flag
    plan.setdefault("mainline", {})
    plan["mainline"]["pinned"] = flag
    plan["mainline"]["updated_at"] = now_iso
    # 锁定或解锁当下推进单调水印，使解锁后仅对之后新产生的实质学习触发实时改道
    ev_max, msg_max = _max_activity_rowids()
    plan["mainline"]["seen_event_rowid"] = max(int(plan["mainline"].get("seen_event_rowid") or 0), ev_max)
    plan["mainline"]["seen_msg_rowid"] = max(int(plan["mainline"].get("seen_msg_rowid") or 0), msg_max)
    _hydrate_plan_metrics(plan)
    _save_plan(plan)
    return plan


def invalidate_today_plan() -> None:
    """目标增删改后清理今日计划缓存并推进目标水印，确保首页今日计划立刻反映真实目标。"""
    try:
        today_str = config.logical_today().isoformat()
        _mark_goal_epoch(today_str)
        db.exec("DELETE FROM plans WHERE date=?", (today_str,))
    except Exception:  # noqa: BLE001
        log.warning("Failed to invalidate cached daily plan after goal mutation", exc_info=True)


def dedupe_active_goals() -> int:
    """将标题与目标日期完全相同的重复活跃目标归档（仅保留最新一条），防止重复提交造成目标列表与每日时长翻倍。"""
    rows = db.q("SELECT id, title, target_date, created FROM goals WHERE active=1 ORDER BY created DESC, rowid DESC")
    seen: set[tuple[str, str]] = set()
    dup_ids: list[str] = []
    for r in rows:
        key = (str(r.get("title") or "").strip().lower(), str(r.get("target_date") or "").strip())
        if key in seen:
            dup_ids.append(r["id"])
        else:
            seen.add(key)
    for gid in dup_ids:
        db.exec("UPDATE goals SET active=0 WHERE id=?", (gid,))
    if dup_ids:
        invalidate_today_plan()
    return len(dup_ids)


def create_goal(title: str, target_date: str | None = None, daily_minutes: int | None = None,
                concepts: list[str] | None = None) -> dict:
    fields = _goal_fields({"title": title, "target_date": target_date, "daily_minutes": daily_minutes,
                           "concepts": concepts or []})
    norm_title = str(fields.get("title") or "").strip().lower()
    norm_date = str(fields.get("target_date") or "").strip()
    existing = None
    for g in db.q("SELECT * FROM goals WHERE active=1 ORDER BY created DESC, rowid DESC"):
        if (str(g.get("title") or "").strip().lower(), str(g.get("target_date") or "").strip()) == (norm_title, norm_date):
            existing = g
            break
    if existing:
        old_concepts = config.loads(existing.get("concepts"), []) or []
        new_concepts = config.loads(fields.get("concepts"), []) or []
        merged = list(dict.fromkeys([*old_concepts, *new_concepts]))[:50]
        patch = {
            "daily_minutes": fields.get("daily_minutes") if fields.get("daily_minutes") is not None else existing.get("daily_minutes"),
            "concepts": config.dumps(merged),
        }
        db.update("goals", "id", existing["id"], patch)
        dedupe_active_goals()
        invalidate_today_plan()
        return get_goal(existing["id"])  # type: ignore[return-value]
    row = {"id": db.new_id(), "active": 1, "created": db.now(), **fields}
    db.insert("goals", row)
    # 若用户重新制定了包含曾被移除路径概念的新目标，自动恢复该路径可见性
    try:
        goal_cids = [str(c["id"]) for ref in (concepts or []) for c in [_resolve(str(ref))] if c and c.get("id")]
        if goal_cids:
            undismiss_learning_path(goal_cids)
    except Exception:  # noqa: BLE001
        log.debug("Failed to undismiss concepts on create_goal", exc_info=True)
    invalidate_today_plan()
    return get_goal(row["id"])  # type: ignore[return-value]


def get_goal(goal_id: str) -> dict | None:
    return _goal_out(db.q1("SELECT * FROM goals WHERE id=?", (goal_id,)))


def list_goals(active_only: bool = False) -> list[dict]:
    dedupe_active_goals()
    sql = "SELECT * FROM goals" + (" WHERE active=1" if active_only else "") + " ORDER BY created"
    rows = db.q(sql)
    if not rows:
        return []
    concepts_rows = _load_goal_progress_concepts()
    return [_goal_out(r, concepts_rows=concepts_rows) for r in rows]  # type: ignore[misc]


def update_goal(goal_id: str, fields: dict) -> dict:
    if not get_goal(goal_id):
        raise NotFound("ERR_LEARN_GOAL_NOT_FOUND", params={"goal_id": goal_id})
    if not isinstance(fields, dict):
        raise DomainValueError("ERR_LEARN_FIELDS_NOT_OBJECT")
    db.update("goals", "id", goal_id, _goal_fields({k: v for k, v in fields.items() if k != "id"}))
    invalidate_today_plan()
    return get_goal(goal_id)  # type: ignore[return-value]


def delete_goal(goal_id: str) -> bool:
    goal = get_goal(goal_id)
    if not goal:
        raise NotFound("ERR_LEARN_GOAL_NOT_FOUND", params={"goal_id": goal_id})
    goal_refs = [str(x).strip() for x in (goal.get("concepts") or []) if str(x).strip()]
    db.exec("DELETE FROM goals WHERE id=?", (goal_id,))
    # 删除目标时，将其独有的、未写笔记且未产生实质掌握度的目标骨架概念从学习路径中隐藏，避免删完目标路径仍残留
    try:
        if goal_refs:
            remaining_refs: set[str] = set()
            remaining_names: set[str] = set()
            for rem_g in list_goals(active_only=True):
                for r in (rem_g.get("concepts") or []):
                    rs = str(r).strip()
                    if rs:
                        remaining_names.add(rs.lower())
                        rc = _resolve(rs)
                        if rc and rc.get("id"):
                            remaining_refs.add(str(rc["id"]))
            orphan_ids: list[str] = []
            seen_orphans: set[str] = set()
            for ref in goal_refs:
                if ref.lower() in remaining_names:
                    continue
                matches = db.q(
                    "SELECT * FROM concepts WHERE id=? OR lower(trim(name))=lower(?)",
                    (ref, ref),
                )
                if not matches:
                    c_one = _resolve(ref)
                    if c_one:
                        matches = [c_one]
                for c in matches:
                    cid = str(c.get("id") or "")
                    if not cid or cid in remaining_refs or cid in seen_orphans:
                        continue
                    if float(c.get("mastery") or 0.0) > 0.05:
                        continue
                    if c.get("note_path") or db.q1("SELECT 1 FROM concept_notes WHERE concept_id=? LIMIT 1", (cid,)):
                        continue
                    if db.q1("SELECT 1 FROM review_cards WHERE kind='concept' AND ref_id=? LIMIT 1", (cid,)):
                        continue
                    seen_orphans.add(cid)
                    orphan_ids.append(cid)
            if orphan_ids:
                _record_dismissed_learning_paths(orphan_ids)
    except Exception:  # noqa: BLE001
        log.debug("Failed to dismiss orphan goal learning paths for goal %s", goal_id, exc_info=True)
    invalidate_today_plan()
    return True


# ================================================================ 停车场
def add_parking(name: str, reason: str = "", session_id: str | None = None) -> dict:
    """把超纲 / 以后再学的内容放进停车场。"""
    name = (name or "").strip()
    if not name:
        raise DomainValueError("ERR_LEARN_PARKING_NAME_EMPTY")
    row = {"id": db.new_id(), "session_id": session_id, "name": name[:200], "reason": (reason or "")[:1000],
           "created": db.now(), "done": 0}
    db.insert("parking", row)
    return {**row, "done": False}


def list_parking(done: bool | None = False) -> list[dict]:
    """列出停车场条目：done=False 仅待学，done=True 仅已完成，done=None 全部。"""
    if done is None:
        rows = db.q("SELECT * FROM parking ORDER BY done ASC, created DESC")
    else:
        rows = db.q("SELECT * FROM parking WHERE done=? ORDER BY created DESC", (1 if done else 0,))
    for r in rows:
        r["done"] = bool(r["done"])
    return rows


def done_parking(parking_id: str) -> dict:
    if not db.q1("SELECT id FROM parking WHERE id=?", (parking_id,)):
        raise NotFound("ERR_LEARN_PARKING_NOT_FOUND", params={"parking_id": parking_id})
    db.exec("UPDATE parking SET done=1 WHERE id=?", (parking_id,))
    r = db.q1("SELECT * FROM parking WHERE id=?", (parking_id,)) or {}
    r["done"] = True
    return r


# ================================================================ 每日计划
def _daily_minutes() -> int:
    """每日时长：取活跃目标中的单目标最高日时长（绝不将多个或重复目标简单相加），缺省时取学习画像自定义时长（默认 60）。"""
    goal_mins = [int(g.get("daily_minutes") or 0) for g in list_goals(active_only=True) if int(g.get("daily_minutes") or 0) > 0]
    if goal_mins:
        return max(config.DAILY_MINUTES_MIN, min(max(goal_mins), 240))
    try:
        from .learner import get_profile
        return max(config.DAILY_MINUTES_MIN, min(int(get_profile().get("daily_minutes") or 60), config.DAILY_MINUTES_MAX))
    except Exception:  # noqa: BLE001
        return 60


def starter_concepts_for_identity(stage: str = "", major: str = "", title: str = "") -> tuple[str, list[dict[str, str]]]:
    """根据学段、专业或目标名称，生成克制的 3 步原子起步入口（多学科目标优先保留自身独立学科名，不被 major 一刀切覆盖）。"""
    from ..graph import curator

    title_s = str(title or "").strip()
    major_s = str(major or "").strip()
    title_disc = _infer_discipline(title_s, "") if title_s else ""
    matched = (
        curator.atomic_decomposition_for_topic(title_s, stage)
        if title_s
        else None
    ) or curator.atomic_decomposition_for_topic(f"{title_s} {major_s}", stage)
    if matched:
        dom_subj, atomic_steps = matched
        subj = (title_disc or dom_subj or major_s or title_s or "核心主线")[:16]
        return subj, atomic_steps[:3]
    subj = (title_disc or title_s or major_s or stage or "核心主线")[:16]
    clean_title = (title_s or major_s or "核心主题").strip()[:24]
    return subj, [
        {
            "name": clean_title,
            "summary": f"围绕“{clean_title}”的具体学习起点（开始聊天或打 #Tag 后将按实际内容自动长出学习路径）。",
        },
    ]


def _end_of_day_utc(d: str) -> datetime:
    _, end_utc = config.logical_day_bounds_utc(d)
    return end_utc - timedelta(seconds=1)


def _resolve(ref: str) -> dict | None:
    return _gcall("get_concept", ref) or _gcall("find_concept", ref)


def _is_unconfirmed_chat_prereq(c: dict | None) -> bool:
    """判断是否为尚未经学习者确认的 AI 对话前置建议节点（未确认前不强行塞入今日计划或待办队列）。"""
    if not c or str(c.get("source_origin") or "") != "chat_prereq":
        return False
    if str(c.get("status") or "new") != "new" or float(c.get("mastery") or 0.0) > 0.0:
        return False
    cid = str(c.get("id") or "")
    if not cid:
        return True
    confirmed_lk = db.q1(
        "SELECT 1 AS hit FROM concept_links WHERE (src=? OR dst=?) AND confirmed=1 AND valid_to IS NULL LIMIT 1",
        (cid, cid),
    )
    return confirmed_lk is None


def _sort_active_goals_by_priority(goals: list[dict]) -> list[dict]:
    """多目标优先级排序：每日预算时长降序 → 截止日期越近越优先 → 创建时间升序（主目标稳居首位，不被后加副目标反客为主）。"""
    return sorted(
        list(goals or []),
        key=lambda g: (
            -int(g.get("daily_minutes") or 0),
            str(g.get("target_date") or "9999-12-31"),
            str(g.get("created") or ""),
        ),
    )


def _new_concepts() -> list[dict]:
    """待学新概念：多目标按主次权重与每日时长配额编排（保主目标前排与 Hero，且副目标不超日预算、不饿死）。"""
    seen: set[str] = set()
    seen_names: set[str] = set()
    out: list[dict] = []

    def _can_take(c: dict | None) -> bool:
        if not c:
            return False
        cid = str(c.get("id") or c.get("name") or "").strip()
        cname = str(c.get("name") or cid).strip()
        if not cid or cid in seen or cname.lower() in seen_names:
            return False
        if c.get("status") == "mastered" or float(c.get("mastery") or 0) >= 0.8 or c.get("kind", "concept") == "idea":
            return False
        if _is_unconfirmed_chat_prereq(c):
            return False
        return True

    def _push(c: dict | None) -> bool:
        if not _can_take(c):
            return False
        assert c is not None
        cid = str(c.get("id") or c.get("name") or "").strip()
        cname = str(c.get("name") or cid).strip()
        seen.add(cid)
        seen_names.add(cname.lower())
        out.append(c)
        return True

    active_goals = _sort_active_goals_by_priority(list_goals(active_only=True))
    per_goal_buckets: list[tuple[dict, list[dict]]] = []
    for g in active_goals:
        bucket: list[dict] = []
        b_seen: set[str] = set()

        def _add_bucket(cand: dict | None) -> None:
            if not cand:
                return
            cid = str(cand.get("id") or cand.get("name") or "").strip()
            cname = str(cand.get("name") or cid).strip().lower()
            if not cid or cid in b_seen or cname in b_seen:
                return
            if cand.get("status") == "mastered" or float(cand.get("mastery") or 0) >= 0.8 or cand.get("kind", "concept") == "idea":
                return
            if _is_unconfirmed_chat_prereq(cand):
                return
            b_seen.add(cid)
            b_seen.add(cname)
            tagged = {
                **cand,
                "goal_id": g.get("id") or "",
                "goal_title": g.get("title") or "",
                "goal_daily_minutes": int(g.get("daily_minutes") or 0),
            }
            bucket.append(tagged)

        added_for_goal = 0
        for ref in g.get("concepts") or []:
            target = _resolve(ref)
            if target:
                for cid in _gcall("learning_path", target["id"], default=[]) or []:
                    _add_bucket(_gcall("get_concept", cid))
                _add_bucket(target)
                added_for_goal += 1
            elif str(ref).strip():
                ref_name = str(ref).strip()
                _add_bucket({
                    "id": ref_name,
                    "name": ref_name,
                    "summary": f"来自目标 {g.get('title') or '学习目标'}：先理清核心概念，再做随堂巩固",
                    "status": "new",
                    "mastery": 0.0,
                })
                added_for_goal += 1
        if added_for_goal == 0 and g.get("title"):
            _, derived = starter_concepts_for_identity(title=str(g["title"]))
            for item in derived[:3]:
                existing = _resolve(item["name"])
                if existing:
                    _add_bucket(existing)
                else:
                    _add_bucket({
                        "id": item["name"],
                        "name": item["name"],
                        "summary": f"目标 {g['title']} 拆解：{item['summary']}",
                        "status": "new",
                        "mastery": 0.0,
                    })
        if bucket:
            per_goal_buckets.append((g, bucket))

    if len(per_goal_buckets) == 1:
        for cand in per_goal_buckets[0][1]:
            _push(cand)
    elif len(per_goal_buckets) >= 2:
        tot_budget = _daily_minutes()
        prim_goal, prim_items = per_goal_buckets[0]
        prim_lead = 3 if tot_budget >= 90 else 2
        # 1) 主目标核心概念稳居前排，保护今日主线大卡与首屏 70%+ 专注席位
        prim_idx = 0
        while prim_idx < len(prim_items) and len(out) < prim_lead:
            _push(prim_items[prim_idx])
            prim_idx += 1
        # 2) 各副目标按其自身 daily_minutes 封顶配额（如 30 分钟 <= 2 块）与主目标剩余块穿插排入，既不超副目标预算也不饿死
        sec_queues: list[list[dict]] = []
        for sg, sitems in per_goal_buckets[1:]:
            s_min = max(MIN_PER_NEW, int(sg.get("daily_minutes") or MIN_PER_NEW))
            s_cap = max(1, int(s_min // MIN_PER_NEW))
            sec_queues.append(sitems[:s_cap])
            # 超出副目标日预算配额的剩余概念记入已封顶集合，禁止后续图谱兜底扫描绕过配额重新塞回今日计划
            for overflow_c in sitems[s_cap:]:
                oid = str(overflow_c.get("id") or overflow_c.get("name") or "").strip()
                oname = str(overflow_c.get("name") or oid).strip().lower()
                if oid:
                    seen.add(oid)
                if oname:
                    seen_names.add(oname)
        while prim_idx < len(prim_items) or any(sec_queues):
            for sq in sec_queues:
                if sq:
                    _push(sq.pop(0))
            step_prim = 0
            while prim_idx < len(prim_items) and step_prim < 2:
                if _push(prim_items[prim_idx]):
                    step_prim += 1
                prim_idx += 1
    # 无显式活跃目标前置时，按「活跃在学且掌握度高但未满（收口优先）→ 最近更新 → 重要度」排序，并跳过未触碰的 kb_catalog 目录项
    active_rows = (
        (_gcall("list_concepts", status="learning", default=[]) or [])
        + (_gcall("list_concepts", status="review", default=[]) or [])
    )
    active_rows.sort(
        key=lambda c: (
            -float(c.get("mastery") or 0.0),
            str(c.get("updated") or ""),
            -float(c.get("importance") or 0.0),
            str(c.get("name") or ""),
        ),
        reverse=False,
    )
    # 精确控制降序：mastery DESC -> updated DESC -> importance DESC -> name ASC
    active_rows.sort(key=lambda c: str(c.get("name") or ""))
    active_rows.sort(key=lambda c: float(c.get("importance") or 0.0), reverse=True)
    active_rows.sort(key=lambda c: str(c.get("updated") or ""), reverse=True)
    active_rows.sort(key=lambda c: float(c.get("mastery") or 0.0), reverse=True)
    for c in active_rows:
        _push(c)

    new_rows = [
        c for c in (_gcall("list_concepts", status="new", default=[]) or [])
        if not (str(c.get("source_origin") or "") == "kb_catalog" and float(c.get("mastery") or 0.0) <= 0.0)
        and not _is_unconfirmed_chat_prereq(c)
    ]
    for c in sorted(new_rows, key=lambda c: (-float(c.get("importance") or 0), str(c.get("name")))):
        _push(c)
    return out


def _practice_questions(concepts: list[dict], limit: int, *, allow_fallback: bool = True) -> list[dict]:
    """练习题：与待学/在学概念相关、今日（按逻辑自然日统一口径）未做过的题目。"""
    from . import exercises
    today = config.logical_today().isoformat()
    since_utc = fsrs._iso(config.local_now().astimezone(timezone.utc) - timedelta(days=2))
    raw_recent = db.q("SELECT question_id, created FROM attempts WHERE created >= ?", (since_utc,))
    done_today = {r["question_id"] for r in raw_recent if _iso_to_local_date(r.get("created")) == today}
    wrong_ids = {r["question_id"] for r in db.q("SELECT question_id FROM wrong_book WHERE graduated=0")}
    picked: list[dict] = []
    ids: set[str] = set()
    for c in concepts:
        cname = str(c.get("name") or "").strip()
        if not cname:
            continue
        for q in exercises.list_questions(concept=cname):
            if q["id"] not in done_today and q["id"] not in wrong_ids and q["id"] not in ids:
                picked.append(q)
                ids.add(q["id"])
            if len(picked) >= limit:
                return picked
    if allow_fallback and not picked:
        rows = db.q("SELECT id FROM questions ORDER BY created LIMIT ?", (limit * 3,))
        for r in rows:
            if r["id"] not in done_today and r["id"] not in wrong_ids:
                q = exercises.get_question(r["id"])
                if q:
                    picked.append(q)
            if len(picked) >= limit:
                break
    return picked


_MATH_SPAN_RE = re.compile(r"\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\(.+?\\\)|(?<![\\$])\$(?!\s)[^$\n]+?(?<!\s)\$")


def truncate_math_safe(raw: str | None, max_visual: int = 36) -> str:
    """公式安全截断：保持 $...$ / $$...$$ / \\(...\\) 完整，绝不在 LaTeX 公式中间截断。"""
    s = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not s:
        return ""
    out: list[str] = []
    vis = 0
    last = 0
    truncated = False
    for m in _MATH_SPAN_RE.finditer(s):
        plain = s[last:m.start()]
        if plain:
            rem = max_visual - vis
            if rem <= 0:
                truncated = True
                break
            if len(plain) > rem:
                out.append(plain[:rem].rstrip())
                vis = max_visual
                truncated = True
                break
            out.append(plain)
            vis += len(plain)
        tok = m.group(0)
        inner = re.sub(r"^\$\$?|^\\\(|^\\\[|\$\$?$|\\\)$|\\\]$", "", tok)
        est = max(2, min(12, int(len(re.sub(r"\\[a-zA-Z]+", "x", re.sub(r"[{}_^\\,\s]", "", inner))) * 0.9) or 3))
        if vis > 0 and vis + est > max_visual + 6:
            truncated = True
            break
        out.append(tok)
        vis += est
        last = m.end()
    if not truncated and last < len(s):
        tail = s[last:]
        rem = max_visual - vis
        if len(tail) > rem:
            cut = tail[: max(0, rem)]
            stray = cut.rfind("$")
            out.append((cut[:stray] if stray >= 0 else cut).rstrip())
            truncated = True
        else:
            out.append(tail)
    res = "".join(out).rstrip()
    return f"{res}…" if truncated and res else res


def _concept_wrong_set() -> set[str]:
    """返回当前在错题本中仍有未毕业错题的概念名（小写）与概念 ID 集合。"""
    out: set[str] = set()
    try:
        rows = db.q(
            "SELECT q.concepts FROM wrong_book w "
            "JOIN questions q ON q.id = w.question_id WHERE w.graduated = 0"
        )
        for r in rows:
            for item in (config.loads(r.get("concepts"), []) or []):
                s = str(item or "").strip().lower()
                if s:
                    out.add(s)
    except Exception:  # noqa: BLE001
        log.debug("Failed to load active wrong_book concepts for planner", exc_info=True)
    return out


def _concept_retrievability_map(concepts: list[dict]) -> dict[str, float]:
    """用 C++17 批量 FSRS 遗忘曲线计算每个概念当前的记忆提取率 R(t) ∈ [0, 1]。
    - 若存在关联记忆卡（kind='concept'），批量计算所有卡的 R(t) 并取该概念最弱（最小）的提取率；
    - 若尚无卡片但 mastery > 0，按 concept.updated 距今天数做温和半衰期衰减，避免久未复习被误判为稳固；
    - 若从未学过（mastery == 0），返回 0.0。
    """
    if not concepts:
        return {}
    now_utc = config.local_now().astimezone(timezone.utc)
    cards = db.q(
        "SELECT id, ref_id, stability, last_review, state FROM review_cards WHERE kind='concept'"
    )
    card_ret_by_ref: dict[str, float] = {}
    if cards:
        el = np.zeros(len(cards), dtype=np.float64)
        st = np.zeros(len(cards), dtype=np.float64)
        valid_mask: list[bool] = []
        for idx, c in enumerate(cards):
            last = fsrs._parse(c.get("last_review"))
            s_val = float(c.get("stability") or 0.0)
            if last is not None and s_val > 0.0 and c.get("state") != "new":
                el[idx] = max(0.0, (now_utc - last).total_seconds() / 86400.0)
                st[idx] = s_val
                valid_mask.append(True)
            else:
                valid_mask.append(False)
        ret_arr = accel.fsrs_retrievability_batch(el, st)
        for c, ok, rv in zip(cards, valid_mask, ret_arr):
            if not ok:
                continue
            ref_key = str(c.get("ref_id") or "").strip().lower()
            if not ref_key:
                continue
            val = round(float(rv), 4)
            if ref_key not in card_ret_by_ref or val < card_ret_by_ref[ref_key]:
                card_ret_by_ref[ref_key] = val

    out: dict[str, float] = {}
    for c in concepts:
        cid = str(c.get("id") or "")
        cname = str(c.get("name") or "").strip().lower()
        mastery = float(c.get("mastery") or 0.0)
        hit = card_ret_by_ref.get(cid.lower())
        if hit is None and cname:
            hit = card_ret_by_ref.get(cname)
        if hit is not None:
            out[cid] = hit
            continue
        if mastery <= 0.0:
            out[cid] = 0.0
            continue
        upd = fsrs._parse(c.get("updated") or c.get("created"))
        if upd is None:
            out[cid] = round(min(1.0, max(0.35, mastery)), 4)
            continue
        elapsed_days = max(0.0, (now_utc - upd).total_seconds() / 86400.0)
        if elapsed_days <= 2.0:
            out[cid] = round(min(1.0, max(0.65, mastery)), 4)
        else:
            half_life = 14.0 + 45.0 * mastery
            decayed = math.exp(-math.log(2.0) * elapsed_days / half_life)
            out[cid] = round(max(0.05, min(1.0, decayed)), 4)
    return out


_GENERIC_SESSION_RE = re.compile(
    r"^(?:新对话|新的学习|学习会话|导师会话|费曼会话|出题会话|精读会话|对照推演会话|AI\s*对话|对话|New\s+Chat|新しいチャット)$",
    re.I,
)
_SUBSTANTIVE_EVENT_TYPES = (
    "dialogue_learning",
    "dialogue_understood",
    "note_written",
    "quiz_passed",
    "usable_verified",
    "wrong_debt",
)


_DISMISSED_PATHS_KEY = "dismissed_learning_paths"
_CODE_IDENT_NOISE_RE = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$")
_INTERNAL_TEST_PREFIXES = ("eval_", "tmp_", "smoke_", "kw_test_", "__")
_GENERIC_FOCUS_SUBJECTS: set[str] = {"", "通用", "未分类", "综合", "其他", "general", "misc", "other"}


def get_dismissed_learning_paths() -> set[str]:
    """返回用户已主动移除或随目标清理的学习路径概念 ID 集合。"""
    raw = db.get_setting(_DISMISSED_PATHS_KEY, [])
    if not isinstance(raw, list):
        return set()
    return {str(x).strip() for x in raw if str(x).strip()}


def _record_dismissed_learning_paths(concept_ids: list[str] | set[str]) -> list[str]:
    cur = get_dismissed_learning_paths()
    added = [str(x).strip() for x in concept_ids if str(x).strip() and str(x).strip() not in cur]
    if added:
        merged = sorted(cur | set(added))[-500:]
        db.set_setting(_DISMISSED_PATHS_KEY, merged)
    return added


def undismiss_learning_path(concept_ids: list[str] | set[str]) -> None:
    """当用户显式定制或重新立项某概念路径时，将其从已移除列表中恢复。"""
    drop = {str(x).strip() for x in concept_ids if str(x).strip()}
    if not drop:
        return
    cur = get_dismissed_learning_paths()
    if cur & drop:
        db.set_setting(_DISMISSED_PATHS_KEY, sorted(cur - drop))


def _is_code_identifier_noise(c: dict[str, Any] | None, *, note_count: int = 0, in_goal: bool = False) -> bool:
    """识别评测/内部脚本残留在库中的纯蛇形代码标识符（如 eval_prefix_sha256），避免污染今日路径与计划。"""
    if not c:
        return False
    nm = str(c.get("name") or "").strip()
    if not nm or not _CODE_IDENT_NOISE_RE.match(nm):
        return False
    if nm.startswith(_INTERNAL_TEST_PREFIXES):
        return True
    if not in_goal and note_count <= 0 and float(c.get("mastery") or 0.0) <= 0.05:
        if str(c.get("source_origin") or "") not in ("custom_path", "goal"):
            return True
    return False


def _clean_topic_label(raw: str | None) -> str:
    txt = re.sub(r"^(?:学习新概念|复述与巩固|前置补漏|学习|补短板|巩固|复习|跨科)\s*[·：:]\s*", "", str(raw or "")).strip()
    return _concise_concept_label(txt)[:40].strip()


def _related_concepts_for_focus(main_c: dict | None) -> list[dict]:
    """基于真实知识图谱邻域（含下游 prereq）、同篇笔记章节与同具体学科收集与当前焦点直接相关的未掌握概念（0 LLM 调用）。"""
    if not main_c or not main_c.get("id"):
        return []
    cid = str(main_c["id"])
    seen: set[str] = {cid}
    dismissed = get_dismissed_learning_paths()
    out: list[dict] = []

    def _add(cand: dict | None) -> None:
        if not cand or not cand.get("id"):
            return
        cand_id = str(cand["id"])
        if cand_id in seen or cand_id in dismissed or (cand.get("kind") or "concept") == "idea":
            return
        if _is_isolated_note_path(cand.get("note_path")):
            return
        if _is_code_identifier_noise(cand, note_count=1 if cand.get("note_path") else 0):
            return
        if cand.get("status") == "mastered" or float(cand.get("mastery") or 0.0) >= 0.8:
            return
        seen.add(cand_id)
        out.append(cand)

    # 1) 同篇笔记提取出的章节子概念（优先，严格尊重私密目录隔离墙）
    note_p = str(main_c.get("note_path") or "").strip()
    if note_p and not _is_isolated_note_path(note_p):
        try:
            for row in db.q(
                "SELECT * FROM concepts WHERE note_path=? AND id!=? AND COALESCE(kind,'concept')!='idea' ORDER BY rowid ASC LIMIT 4",
                (note_p, cid),
            ):
                _add(row)
        except Exception:  # noqa: BLE001
            log.debug("Failed to query sibling note concepts for focus %s", cid, exc_info=True)

    # 2) 1 跳下游 prereq（当前概念作为前置指向的后续知识点）及 extend / apply / part / relates 关联概念
    try:
        links = db.q(
            "SELECT src, dst, type FROM concept_links "
            "WHERE valid_to IS NULL AND ("
            "  (src=? AND type='prereq') "
            "  OR ((src=? OR dst=?) AND type IN ('extend', 'apply', 'part', 'relates'))"
            ") LIMIT 12",
            (cid, cid, cid),
        )
        for lk in links:
            other_id = str(lk["dst"] if str(lk["src"]) == cid else lk["src"])
            if other_id and other_id not in seen:
                _add(_gcall("get_concept", other_id))
    except Exception:  # noqa: BLE001
        log.debug("Failed to query 1-hop related concepts for focus %s", cid, exc_info=True)

    # 3) 若图谱邻域不足 2 项且当前焦点具有具体学科，补充同具体学科下尚未掌握的概念（绝不跨学科拉回旧专业）
    focus_subj = str(main_c.get("subject") or "").strip()
    if len(out) < 2 and focus_subj and focus_subj.casefold() not in _GENERIC_FOCUS_SUBJECTS:
        try:
            same_rows = db.q(
                "SELECT * FROM concepts WHERE id!=? AND lower(trim(COALESCE(subject,'')))=lower(?) "
                "AND COALESCE(kind,'concept')!='idea' AND COALESCE(status,'new')!='mastered' "
                "ORDER BY CASE WHEN status IN ('learning','review') THEN 0 ELSE 1 END, "
                "COALESCE(mastery,0) ASC, updated DESC LIMIT 8",
                (cid, focus_subj),
            )
            for row in same_rows:
                _add(row)
                if len(out) >= 6:
                    break
        except Exception:  # noqa: BLE001
            log.debug("Failed to query same-subject concepts for focus %s", cid, exc_info=True)
    return out[:6]


def _detect_today_live_focus(
    d: str,
    *,
    min_event_rowid: int = 0,
    min_msg_rowid: int = 0,
    exclude_plan: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """零额外 LLM 成本检测逻辑自然日 d 内最新实质学习焦点（行为事件 / 笔记写入 / 对话活跃会话）。
    - 严格跳过私密目录（_private 及用户自定义 private_folders）关联概念；
    - 若传入 exclude_plan，优先返回未被当前计划块覆盖的最新跨主题焦点，避免同秒已覆盖消息吞掉跨科笔记事件。
    """
    d_obj = _date.fromisoformat(d)
    since_iso = fsrs._iso(datetime.combine(d_obj - timedelta(days=1), time(0, 0, 0), tzinfo=timezone.utc))
    until_iso = fsrs._iso(datetime.combine(d_obj + timedelta(days=2), time(0, 0, 0), tzinfo=timezone.utc))

    candidates: list[dict[str, Any]] = []

    # 1) 实质性概念行为事件（dialogue_learning / dialogue_understood / note_written / quiz_passed / usable_verified / wrong_debt）
    try:
        ph = ",".join("?" for _ in _SUBSTANTIVE_EVENT_TYPES)
        ev_rows = db.q(
            f"SELECT e.rowid AS erowid, e.id AS eid, e.concept_id, e.event_type, e.payload, e.created, "
            f"c.name, c.subject, c.summary, c.status, c.mastery, c.note_path, c.kind "
            f"FROM concept_behavior_events e JOIN concepts c ON c.id = e.concept_id "
            f"WHERE e.rowid > ? AND e.event_type IN ({ph}) AND e.created >= ? AND e.created <= ? "
            f"AND COALESCE(c.kind, 'concept') != 'idea' "
            f"ORDER BY e.rowid DESC LIMIT 20",
            (min_event_rowid, *_SUBSTANTIVE_EVENT_TYPES, since_iso, until_iso),
        )
        for er in ev_rows:
            if _iso_to_local_date(er.get("created")) != d:
                continue
            main_c = _gcall("get_concept", str(er["concept_id"])) or {
                "id": er["concept_id"],
                "name": er.get("name") or "",
                "subject": er.get("subject") or "",
                "summary": er.get("summary") or "",
                "status": er.get("status") or "learning",
                "mastery": er.get("mastery") or 0.0,
                "note_path": er.get("note_path") or "",
            }
            pl = config.loads(er.get("payload"), {}) or {}
            note_p = str(pl.get("note_path") or main_c.get("note_path") or "").strip()
            if _is_isolated_note_path(note_p) or _is_isolated_note_path(main_c.get("note_path")):
                continue
            # 若该事件源自 note_written，必须确认对应笔记文件仍存在于 notes 索引（已删/已归档笔记绝不抢占今日主线）
            if er.get("event_type") == "note_written" and note_p:
                nrow = db.q1("SELECT title, frontmatter FROM notes WHERE path=?", (note_p,))
                if nrow is None:
                    continue
                n_fm = config.loads(nrow.get("frontmatter"), {}) or {}
                if n_fm.get("archived"):
                    continue
                note_title = str(nrow.get("title") or "").strip()
                if note_title:
                    parent_c = db.q1(
                        "SELECT * FROM concepts WHERE note_path=? AND lower(name)=lower(?) AND COALESCE(kind,'concept')!='idea' LIMIT 1",
                        (note_p, note_title),
                    )
                    if parent_c and not _is_isolated_note_path(parent_c.get("note_path")):
                        main_c = parent_c
                else:
                    p_link = db.q1(
                        "SELECT dst FROM concept_links WHERE src=? AND type='part' AND valid_to IS NULL LIMIT 1",
                        (main_c["id"],),
                    )
                    if p_link and p_link.get("dst"):
                        pc = _gcall("get_concept", str(p_link["dst"]))
                        if pc and str(pc.get("note_path") or "") == note_p and not _is_isolated_note_path(pc.get("note_path")):
                            main_c = pc

            topic = _clean_topic_label(main_c.get("name") or "")
            if not topic:
                continue
            subj = str(main_c.get("subject") or "").strip() or _infer_discipline(topic, "")
            cand = {
                "stream": "event",
                "sig": f"ev:{er['erowid']}:{main_c['id']}",
                "ts": str(er.get("created") or ""),
                "priority": 1,
                "rowid": int(er["erowid"]),
                "topic": topic,
                "concept_id": str(main_c["id"]),
                "subject": subj,
                "summary": str(main_c.get("summary") or ""),
                "source_kind": str(er.get("event_type") or "event"),
                "related_concepts": _related_concepts_for_focus(main_c),
            }
            candidates.append(cand)
            if exclude_plan is None or not _is_focus_covered_by_plan(cand, exclude_plan):
                break
    except Exception:  # noqa: BLE001
        log.debug("Failed to scan concept_behavior_events for live focus", exc_info=True)

    # 2) 今日真实活跃对话会话（至少包含 1 条有效用户消息且标题/主题非空非泛型）
    try:
        msg_rows = db.q(
            "SELECT m.rowid AS mrowid, m.session_id, m.created, s.title, s.topic, s.meta "
            "FROM messages m JOIN sessions s ON s.id = m.session_id "
            "WHERE m.rowid > ? AND COALESCE(m.hidden, 0)=0 AND m.role='user' AND COALESCE(s.archived, 0)=0 "
            "AND m.created >= ? AND m.created <= ? "
            "ORDER BY m.rowid DESC LIMIT 20",
            (min_msg_rowid, since_iso, until_iso),
        )
        for mr in msg_rows:
            if _iso_to_local_date(mr.get("created")) != d:
                continue
            smeta = config.loads(mr.get("meta"), {}) or {}
            hit_c = _resolve(str(smeta.get("last_active_concept_id") or "")) if smeta.get("last_active_concept_id") else None
            if hit_c and _is_isolated_note_path(hit_c.get("note_path")):
                hit_c = None
            raw_t = _clean_topic_label(mr.get("topic") or mr.get("title") or "")
            if not hit_c and raw_t and not _GENERIC_SESSION_RE.match(raw_t):
                c_try = _resolve(raw_t)
                if c_try and not _is_isolated_note_path(c_try.get("note_path")):
                    hit_c = c_try
            topic = _clean_topic_label(hit_c.get("name") if hit_c else raw_t)
            if not topic or _GENERIC_SESSION_RE.match(topic):
                continue
            subj = str((hit_c or {}).get("subject") or "").strip() or _infer_discipline(topic, "")
            cand = {
                "stream": "chat",
                "sig": f"sess:{mr['session_id']}:{mr['mrowid']}:{topic.lower()}",
                "ts": str(mr.get("created") or ""),
                "priority": 2,
                "rowid": int(mr["mrowid"]),
                "topic": topic,
                "concept_id": str((hit_c or {}).get("id") or ""),
                "subject": subj,
                "summary": str((hit_c or {}).get("summary") or ""),
                "source_kind": "chat",
                "session_id": str(mr["session_id"]),
                "related_concepts": _related_concepts_for_focus(hit_c) if hit_c else [],
            }
            candidates.append(cand)
            if exclude_plan is None or not _is_focus_covered_by_plan(cand, exclude_plan):
                break
    except Exception:  # noqa: BLE001
        log.debug("Failed to scan active chat messages for live focus", exc_info=True)

    if not candidates:
        return None
    if exclude_plan is not None:
        uncovered = [c for c in candidates if not _is_focus_covered_by_plan(c, exclude_plan)]
        if uncovered:
            uncovered.sort(key=lambda x: (x["ts"], x["priority"], x["rowid"]), reverse=True)
            return uncovered[0]
    candidates.sort(key=lambda x: (x["ts"], x["priority"], x["rowid"]), reverse=True)
    return candidates[0]


def _is_focus_covered_by_plan(focus: dict[str, Any], plan: dict[str, Any] | None) -> bool:
    """判断实时焦点主题是否已存在于当前计划块中（同主题/同概念不触发无谓重排，保护既有块序与勾选状态）。"""
    if not focus or not isinstance(plan, dict):
        return False
    blocks = plan.get("blocks") or []
    if not blocks:
        return False
    f_cid = str(focus.get("concept_id") or "").strip()
    f_topic = _clean_topic_label(focus.get("topic") or "").lower()
    if not f_topic and not f_cid:
        return False
    for b in blocks:
        b_refs = [str(x) for x in (b.get("refs") or [])]
        b_cid = str(b.get("concept_id") or "")
        if f_cid and (f_cid == b_cid or f_cid in b_refs):
            return True
        b_name = _clean_topic_label(b.get("concept_name") or b.get("title") or "").lower()
        if f_topic and b_name:
            if f_topic == b_name or (min(len(f_topic), len(b_name)) >= 2 and (f_topic in b_name or b_name in f_topic)):
                return True
        # 练习块关联的概念也检查，避免作答已有练习块中的题目导致块序抖动
        if b.get("kind") == "practice" and len(f_topic) >= 2 and f_topic in str(b.get("detail") or "").lower():
            return True
    return False


def _resolve_today_anchor(plan_blocks: list[dict] | None = None, anchor_ref: str | None = None) -> dict | None:
    """确定今日学习路径与前置体检的动态锚点：
    1) 显式指定的 anchor_ref；
    2) 今日计划中的活跃主线焦点（锁定模式下严格尊重已锁计划块，未锁定时优先最新实质学习活动）；
    3) 今日计划中进行中或首个新概念块；
    4) 最近活跃的 learning 概念或活跃目标概念。
    """
    if anchor_ref:
        hit = _resolve(anchor_ref)
        if hit:
            return hit

    today_str = config.logical_today().isoformat()
    row = db.q1("SELECT payload FROM plans WHERE date=?", (today_str,))
    saved_plan = config.loads(row["payload"], {}) if row else {}
    blocks = plan_blocks if plan_blocks is not None else (saved_plan.get("blocks") or [])

    if not bool(get_mainline_pin(today_str)["pinned"]):
        ml = (saved_plan or {}).get("mainline") or {}
        if ml.get("source") == "activity":
            for cand in (ml.get("concept_id"), ml.get("topic")):
                if cand:
                    hit = _resolve(str(cand))
                    if hit:
                        return hit
        ev_ep, msg_ep = _get_goal_epoch(today_str)
        live = _detect_today_live_focus(today_str, min_event_rowid=ev_ep, min_msg_rowid=msg_ep)
        if live:
            for cand in (live.get("concept_id"), live.get("topic")):
                if cand:
                    hit = _resolve(str(cand))
                    if hit:
                        return hit

    for want_prog in (True, False):
        for b in (blocks or []):
            if b.get("done"):
                continue
            if b.get("kind") != "new":
                continue
            if want_prog and not b.get("in_progress"):
                continue
            ref = (b.get("refs") or [None])[0] or b.get("concept_id") or b.get("concept_name")
            if ref:
                hit = _resolve(str(ref))
                if hit:
                    return hit

    # 优先取最高权重主目标的明确目标概念（倒查其 1–2 跳薄弱前置）
    for g in _sort_active_goals_by_priority(list_goals(active_only=True)):
        for ref in g.get("concepts") or []:
            hit = _resolve(str(ref))
            if hit and hit.get("status") != "mastered":
                return hit

    cands = _new_concepts()
    for c in cands:
        if c.get("id") and _resolve(c["id"]):
            return _resolve(c["id"])
    return None




def _dedupe_and_enforce_budget(plan: dict[str, Any], *, defer_overflow: bool = True) -> dict[str, Any]:
    """统一执行同名/同概念去重与总时长预算硬上限裁剪：
    - 保留已完成（done=True）任务块；
    - 去除同名/同概念重复未完成块（保留队列前排更高优先级者，豁免 is_consolidation 巩固块）；
    - 严格确保总时长不超过 plan['total_minutes']，超预算的尾部未完成块移入 deferred_blocks；
      若首位高优未完成块单块即超剩余预算，则钳位其 minutes 至剩余预算内，绝不飙超预算。
    """
    blocks = list(plan.get("blocks") or [])
    budget_cap = max(15, int(plan.get("total_minutes") or _daily_minutes()))
    deferred = list(plan.get("deferred_blocks") or [])
    seen_cids: set[str] = set()
    seen_cnames: set[str] = set()
    seen_titles: set[str] = set()
    deduped: list[dict[str, Any]] = []

    for b in blocks:
        if not isinstance(b, dict):
            continue
        kind = str(b.get("kind") or "")
        # 清洗偶发重复“前置补漏 前置补漏”标题前缀
        raw_title = str(b.get("title") or "").strip()
        if kind == "prereq" and raw_title:
            clean_nm = _clean_topic_label(raw_title)
            if clean_nm:
                b["title"] = f"前置补漏：{_concise_concept_label(clean_nm)}"
                raw_title = b["title"]
        title_low = raw_title.lower()
        cid = str(b.get("concept_id") or "").strip()
        cname = _clean_topic_label(b.get("concept_name") or raw_title).lower()
        is_cons = bool(b.get("is_consolidation"))

        if not b.get("done"):
            if is_cons:
                cons_key = f"cons:{cname or title_low}"
                if cons_key in seen_titles:
                    continue
                seen_titles.add(cons_key)
            elif kind in ("new", "prereq"):
                if (cid and cid in seen_cids) or (cname and cname in seen_cnames) or (title_low and title_low in seen_titles):
                    continue
                if cid:
                    seen_cids.add(cid)
                if cname:
                    seen_cnames.add(cname)
                if title_low:
                    seen_titles.add(title_low)
            else:
                kt = f"{kind}:{title_low}"
                if kt in seen_titles:
                    continue
                seen_titles.add(kt)
        else:
            if not is_cons and kind in ("new", "prereq"):
                if cid:
                    seen_cids.add(cid)
                if cname:
                    seen_cnames.add(cname)
            if title_low:
                seen_titles.add(
                    f"cons:{cname or title_low}"
                    if is_cons
                    else (title_low if kind in ("new", "prereq") else f"{kind}:{title_low}")
                )
        deduped.append(b)

    kept: list[dict[str, Any]] = []
    done_used = sum(max(0, int(b.get("minutes") or 0)) for b in deduped if b.get("done"))
    used = done_used
    unf_kept = 0
    for b in deduped:
        if b.get("done"):
            kept.append(b)
            continue
        bm = max(5, int(b.get("minutes") or MIN_PER_NEW))
        if used + bm <= budget_cap:
            b["minutes"] = bm
            kept.append(b)
            used += bm
            unf_kept += 1
        elif unf_kept == 0 and budget_cap - used >= 5:
            b["minutes"] = max(5, budget_cap - used)
            kept.append(b)
            used += b["minutes"]
            unf_kept += 1
        elif defer_overflow:
            deferred.append(b)

    plan["blocks"] = kept
    if defer_overflow:
        def_seen: set[str] = set()
        clean_def: list[dict[str, Any]] = []
        for db_item in deferred:
            if not isinstance(db_item, dict):
                continue
            dk = str(db_item.get("title") or "").strip().lower()
            if dk and dk not in def_seen:
                def_seen.add(dk)
                clean_def.append(db_item)
        plan["deferred_blocks"] = clean_def[:8]
    return plan


def _build_plan(d: str) -> dict:
    total = _daily_minutes()
    end = _end_of_day_utc(d)
    blocks: list[dict] = []
    remaining = float(total)
    candidates = _new_concepts()
    auto_prereq_ids: set[str] = set()

    # 0) 仅已确认的红区前置薄弱自动插队（每天最多 MAX_AUTO_PREREQ=2 项，每项 8–10 分钟，防刷屏与未确认污染）
    if _has_plan_sources() and remaining >= 8:
        from .paths import prereq_diagnostics
        diag = prereq_diagnostics(plan_blocks=[])
        anchor_name = (diag.get("anchor") or {}).get("name") or ""
        confirmed_reds = [pn for pn in (diag.get("red_nodes") or []) if pn.get("confirmed", True)]
        for pn in confirmed_reds[:MAX_AUTO_PREREQ]:
            if remaining < 8:
                break
            m = int(min(MIN_PER_PREREQ, max(8, remaining)))
            clean_pn = _concise_concept_label(_clean_topic_label(pn["name"])) or pn["name"]
            blocks.append({
                "kind": "prereq",
                "title": f"前置补漏：{clean_pn}",
                "detail": (f"学“{anchor_name}”前建议先补 · " if anchor_name else "前置薄弱预警 · ") + pn["reason"],
                "minutes": m,
                "refs": [pn["id"]],
                "concept_id": pn["id"],
                "concept_name": pn["full_name"] or pn["name"],
                "mastery": pn["mastery"],
                "retrievability": pn["retrievability"],
                "risk": pn["risk"],
                "zone": "red",
                "auto_inserted": True,
                "concept_status": pn.get("status") or "review",
            })
            auto_prereq_ids.add(str(pn["id"]))
            remaining -= m

    # 1) FSRS 到期复习（全站统一今日到期口径：逻辑日截止且去重未毕业错题卡）
    review_cards = fsrs.list_today_due_cards(date_str=d, exclude_active_wrong=True, limit=500)
    if review_cards and remaining >= 3:
        cap = max(5.0, total * REVIEW_SHARE)
        minutes = min(math.ceil(len(review_cards) * MIN_PER_REVIEW), cap, remaining)
        n = max(1, min(len(review_cards), int(minutes // MIN_PER_REVIEW) or 1))
        sel = review_cards[:n]
        blocks.append({"kind": "review", "title": f"复习 {n} 张到期卡片",
                       "detail": "FSRS 到期：" + "、".join(truncate_math_safe(c.get("front") or c["ref_id"], 28) for c in sel[:5])
                                 + ("…" if n > 5 else ""),
                       "minutes": int(math.ceil(minutes)), "refs": [c["id"] for c in sel]})
        remaining -= math.ceil(minutes)

    # 2) 错题重做（错题本中到期的卡）
    wrong_rows = db.q("SELECT w.question_id, w.cause, w.count, c.due FROM wrong_book w "
                      "LEFT JOIN review_cards c ON c.id=w.card_id WHERE w.graduated=0 ORDER BY c.due, w.count DESC")
    end_iso = fsrs._iso(end)
    wrong_due = [r for r in wrong_rows if not r.get("due") or r["due"] <= end_iso]
    if wrong_due and remaining >= 3:
        cap = max(6.0, total * WRONG_SHARE)
        minutes = min(math.ceil(len(wrong_due) * MIN_PER_WRONG), cap, remaining)
        n = max(1, min(len(wrong_due), int(minutes // MIN_PER_WRONG) or 1))
        sel = wrong_due[:n]
        causes = sorted({r["cause"] for r in sel if r.get("cause")})
        blocks.append({"kind": "wrong", "title": f"重做 {n} 道错题",
                       "detail": "错因：" + ("、".join(causes) if causes else "还没分类") + "；连对 3 次就过关",
                       "minutes": int(math.ceil(minutes)), "refs": [r["question_id"] for r in sel]})
        remaining -= math.ceil(minutes)

    # 3) 新概念（按 daily_minutes 动态伸缩上限，跳过已在第 0 步自动插入前置补漏的同概念，避免重复与 120 分钟缩水）
    new_candidates = [c for c in candidates if str(c.get("id") or "") not in auto_prereq_ids]
    max_new_today = _max_new_for_budget(total)
    practice_pool = _practice_questions(candidates[:max(5, max_new_today)], 20) if remaining >= 5 else []
    practice_cap = min(45, max(10, int(round(total * 0.4))))
    est_practice_need = (
        min(practice_cap, max(10, int(math.ceil(len(practice_pool) * MIN_PER_PRACTICE))))
        if practice_pool
        else 0
    )
    new_budget = max(remaining * 0.65, remaining - est_practice_need) if practice_pool else remaining
    n_new = min(max_new_today, len(new_candidates), int(new_budget // MIN_PER_NEW))
    if n_new == 0 and new_candidates and new_budget >= 10:
        n_new = 1
    used_new_ids: set[str] = set()
    for c in new_candidates[:n_new]:
        m = int(min(MIN_PER_NEW, remaining))
        if m < 5:
            break
        blocks.append({
            "kind": "new",
            "title": f"学习新概念：{c.get('name')}",
            "detail": (c.get("summary") or "按学习路径推进：先讲解，再小测")[:120],
            "minutes": m,
            "refs": [c["id"]],
            "concept_id": c.get("id"),
            "concept_name": c.get("name"),
            "goal_id": c.get("goal_id") or "",
            "goal_title": c.get("goal_title") or "",
            "mastery": round(float(c.get("mastery") or 0.0), 3),
            "concept_status": c.get("status") or "new",
        })
        used_new_ids.add(str(c.get("id") or c.get("name") or ""))
        remaining -= m

    # 4) 练习（仅在存在真实可练题目时编排；单块上限 <= min(45, 40% 日预算)，按每题约 2 分钟估算，杜绝 400+ 分钟异常块）
    if remaining >= 5 and practice_pool:
        budget_for_practice = min(int(remaining), practice_cap)
        n = max(1, min(len(practice_pool), max(1, int(budget_for_practice // MIN_PER_PRACTICE))))
        sel = practice_pool[:n]
        est_practice_min = max(10, min(budget_for_practice, int(math.ceil(len(sel) * MIN_PER_PRACTICE))))
        raw_tags = sorted({str(x).strip() for q in sel for x in (q.get("concepts") or []) if str(x).strip()})
        # 优先取简洁中文/学科概念名，避免把外语题包冗长标签列表塞进计划说明撑高多行
        zh_tags = [t for t in raw_tags if re.search(r"[\u4e00-\u9fff]", t) and not re.search(r"[\u3040-\u30ff]", t)]
        picked_tags = (zh_tags or [t for t in raw_tags if len(t) <= 14] or raw_tags)[:3]
        detail_txt = "巩固在学概念：" + ("、".join(picked_tags) if picked_tags else "综合题型随堂练习")
        blocks.append({
            "kind": "practice",
            "title": f"练习 {len(sel)} 道题",
            "detail": detail_txt[:60],
            "minutes": est_practice_min,
            "refs": [q["id"] for q in sel],
        })
        remaining = max(0.0, remaining - est_practice_min)

    # 5) 若预算仍有结余且还有待学新概念（未达动态上限），顺补至预算充实
    cur_new_cnt = len(used_new_ids)
    for c in new_candidates:
        if remaining < MIN_PER_NEW or cur_new_cnt >= max_new_today:
            break
        ckey = str(c.get("id") or c.get("name") or "")
        if ckey in used_new_ids:
            continue
        m = int(min(MIN_PER_NEW, remaining))
        blocks.append({
            "kind": "new",
            "title": f"学习新概念：{c.get('name')}",
            "detail": (c.get("summary") or "按学习路径推进：先讲解，再小测")[:120],
            "minutes": m,
            "refs": [c["id"]],
            "concept_id": c.get("id"),
            "concept_name": c.get("name"),
            "goal_id": c.get("goal_id") or "",
            "goal_title": c.get("goal_title") or "",
            "mastery": round(float(c.get("mastery") or 0.0), 3),
            "concept_status": c.get("status") or "new",
        })
        used_new_ids.add(ckey)
        cur_new_cnt += 1
        remaining -= m

    for b in blocks:
        b["done"] = False
        b.setdefault("in_progress", False)
    is_empty = len(blocks) == 0
    first_new = next((b for b in blocks if b.get("kind") == "new"), None)
    ev_max, msg_max = _max_activity_rowids()
    plan = {
        "date": d,
        "total_minutes": total,
        "blocks": blocks,
        "actual_explore": [],
        "dismissed_rollover": [],
        "pinned": False,
        "mainline": {
            "topic": _clean_topic_label((first_new or {}).get("concept_name") or (first_new or {}).get("title") or ""),
            "subject": str((first_new or {}).get("subject") or ""),
            "concept_id": str((first_new or {}).get("concept_id") or ""),
            "source": "empty" if is_empty else "goal",
            "activity_sig": "",
            "switched_from": "",
            "seen_event_rowid": ev_max,
            "seen_msg_rowid": msg_max,
            "pinned": False,
            "updated_at": db.now(),
        },
        "empty": is_empty,
        "is_placeholder": False,
        "empty_reason": "还没有学习目标、笔记或题库，设定目标或导入资料后将自动编排今日计划" if is_empty else "",
        "due_counts": {
            "prereq": len(auto_prereq_ids),
            "review": len(review_cards),
            "wrong": len(wrong_due),
            "new": len(new_candidates),
        },
    }
    _dedupe_and_enforce_budget(plan, defer_overflow=False)
    _hydrate_plan_metrics(plan)
    return plan


def _graph_mastery_summary() -> dict:
    """全站统一的图谱掌握统计口径，供今日首页、知识网与周报共用。"""
    concepts = _gcall("list_concepts", default=None)
    if concepts is None:
        concepts = db.q("SELECT status, mastery, kind FROM concepts")
    real = [c for c in concepts if (c.get("kind") or "concept") != "idea"]
    mastered = sum(1 for c in real if (c.get("status") or "new") == "mastered")
    learning = sum(1 for c in real if (c.get("status") or "new") == "learning")
    review = sum(1 for c in real if (c.get("status") or "new") == "review")
    new_cnt = sum(1 for c in real if (c.get("status") or "new") == "new")
    total = len(real)
    avg_m = round(sum(float(c.get("mastery") or 0.0) for c in real) / total, 3) if total else 0.0
    return {
        "mastered": mastered,
        "learning": learning,
        "review": review,
        "new": new_cnt,
        "total": total,
        "avg_mastery": avg_m,
    }


def _collect_rollover_items(plan: dict) -> list[dict[str, Any]]:
    """收集昨日未完成的顺延任务与今日主动延后项（去重且排除已忽略与已在今日主线中的条目）。"""
    today_str = plan.get("date") or config.logical_today().isoformat()
    dismissed = {str(x).strip().lower() for x in (plan.get("dismissed_rollover") or []) if str(x).strip()}
    in_today = {
        re.sub(r"^(?:学习新概念|前置补漏)[：:\s]*", "", str(b.get("title") or "")).strip().lower()
        for b in (plan.get("blocks") or [])
    }
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(item: dict[str, Any], source: str) -> None:
        raw_t = str(item.get("title") or "").strip()
        norm_t = re.sub(r"^(?:学习新概念|前置补漏)[：:\s]*", "", raw_t).strip().lower()
        if not norm_t or norm_t in dismissed or norm_t in in_today or norm_t in seen:
            return
        seen.add(norm_t)
        out.append({
            "id": str(item.get("id") or f"roll:{norm_t[:24]}"),
            "kind": str(item.get("kind") or "new"),
            "title": raw_t,
            "detail": str(item.get("detail") or ""),
            "minutes": int(item.get("minutes") or MIN_PER_NEW),
            "refs": list(item.get("refs") or []),
            "concept_name": str(item.get("concept_name") or ""),
            "source": source,  # yesterday | deferred
        })

    for d_it in (plan.get("deferred_blocks") or []):
        if isinstance(d_it, dict):
            _add(d_it, "deferred")

    try:
        yday = (_date.fromisoformat(today_str) - timedelta(days=1)).isoformat()
        yrow = db.q1("SELECT payload FROM plans WHERE date=?", (yday,))
        if yrow:
            yplan = config.loads(yrow["payload"], {}) or {}
            for yb in (yplan.get("blocks") or []):
                if yb.get("done") or yb.get("kind") == "review":
                    continue
                _add(yb, "yesterday")
                if len(out) >= 4:
                    break
    except Exception:  # noqa: BLE001
        log.debug("Failed to collect rollover items from yesterday plan", exc_info=True)
    return out[:4]


def _hydrate_plan_metrics(plan: dict) -> dict:
    """把真实概念掌握度、进行中状态、今日实学与顺延抽屉实时同步到计划对象。"""
    blocks = plan.get("blocks") or []
    today_str = plan.get("date") or config.logical_today().isoformat()
    active_topics: set[str] = set()
    today_sessions: list[dict[str, Any]] = []
    try:
        srows = db.q("SELECT id, title, topic, mode, updated FROM sessions WHERE archived=0 ORDER BY updated DESC LIMIT 30")
        for sr in srows:
            if _iso_to_local_date(sr.get("updated")) == today_str:
                today_sessions.append(sr)
                for val in (sr.get("topic"), sr.get("title")):
                    txt = str(val or "").strip()
                    if txt:
                        active_topics.add(txt.lower())
    except Exception:  # noqa: BLE001
        log.debug("Failed to scan active sessions while hydrating plan metrics", exc_info=True)

    # 同步当日真实闪卡复习日志（按时间升序取最新评分口径，仅统计非错题卡 kind != 'question'）
    today_reviews = 0
    latest_rating_by_card: dict[str, int] = {}
    attempted_card_ids: set[str] = set()
    try:
        d_obj_rev = _date.fromisoformat(today_str)
        rev_since = fsrs._iso(datetime.combine(d_obj_rev - timedelta(days=1), time(0, 0, 0), tzinfo=timezone.utc))
        rev_until = fsrs._iso(datetime.combine(d_obj_rev + timedelta(days=2), time(0, 0, 0), tzinfo=timezone.utc))
        for rl in db.q(
            "SELECT rl.card_id, rl.rating, rl.created "
            "FROM review_logs rl LEFT JOIN review_cards c ON c.id = rl.card_id "
            "WHERE COALESCE(c.kind, 'concept') != 'question' AND rl.created >= ? AND rl.created <= ? "
            "ORDER BY rl.created ASC, rl.rowid ASC",
            (rev_since, rev_until),
        ):
            if _iso_to_local_date(rl.get("created")) != today_str:
                continue
            today_reviews += 1
            cid_r = str(rl.get("card_id") or "")
            if cid_r:
                attempted_card_ids.add(cid_r)
                latest_rating_by_card[cid_r] = int(rl.get("rating") or 0)
    except Exception:  # noqa: BLE001
        log.debug("Failed to scan review_logs while hydrating plan metrics", exc_info=True)
    passed_card_ids = {cid_r for cid_r, rt in latest_rating_by_card.items() if rt >= 2}
    plan["today_reviews"] = today_reviews

    plan_concept_needles: set[str] = set()
    for b in blocks:
        b.setdefault("done", False)
        b.setdefault("in_progress", False)
        if b.get("manual_unchecked") and b.get("done"):
            b["done"] = False
        if b.get("kind") in ("new", "prereq"):
            ref = (b.get("refs") or [None])[0]
            cname = b.get("concept_name") or re.sub(r"^(?:学习新概念|前置补漏)[：:\s]*", "", str(b.get("title") or "")).strip()
            c = _resolve(ref) if ref else None
            if not c and cname:
                c = _resolve(cname)
            if c:
                b["concept_id"] = c["id"]
                b["concept_name"] = c.get("name") or cname
                b["mastery"] = round(float(c.get("mastery") or 0.0), 3)
                b["concept_status"] = c.get("status") or "new"
                plan_concept_needles.add(b["concept_name"].lower())
                if not b["done"] and (
                    b.get("in_progress")
                    or any(b["concept_name"].lower() in t for t in active_topics)
                ):
                    b["in_progress"] = True
            else:
                b.setdefault("mastery", 0.0)
                b.setdefault("concept_status", "new")
                if cname:
                    plan_concept_needles.add(cname.lower())
        elif b.get("kind") == "review":
            refs = [str(x) for x in (b.get("refs") or []) if str(x)]
            passed = [cid_r for cid_r in refs if cid_r in passed_card_ids]
            attempted = [cid_r for cid_r in refs if cid_r in attempted_card_ids]
            b["reviewed_count"] = len(passed)
            b["attempted_count"] = len(attempted)
            b["total_count"] = len(refs)
            if not b["done"]:
                if attempted:
                    b["in_progress"] = True
                if refs and len(passed) >= len(refs) and not b.get("manual_unchecked"):
                    b["done"] = True
        elif b.get("kind") == "practice" and not b["done"]:
            refs = b.get("refs") or []
            if refs:
                try:
                    ph = ",".join("?" for _ in refs)
                    att_rows = db.q(f"SELECT question_id, created FROM attempts WHERE question_id IN ({ph})", tuple(refs))
                    done_today = {r["question_id"] for r in att_rows if _iso_to_local_date(r.get("created")) == today_str}
                    if done_today:
                        b["in_progress"] = True
                        if len(done_today) >= len(refs) and not b.get("manual_unchecked"):
                            b["done"] = True
                except Exception:  # noqa: BLE001
                    log.debug("Failed to hydrate practice block attempts", exc_info=True)

    # 合并「今日实学」（对话中自由探索的计划外真实主题）与真实活跃时长
    try:
        from .analytics import estimate_day_study_minutes
        day_stats = estimate_day_study_minutes(today_str)
    except Exception:  # noqa: BLE001
        day_stats = {"minutes": 0, "chat_minutes": 0, "activity_minutes": 0, "plan_minutes": 0}
    plan["today_minutes"] = int(day_stats["minutes"])
    plan["today_chat_minutes"] = int(day_stats["chat_minutes"])

    existing_explore = [x for x in (plan.get("actual_explore") or []) if isinstance(x, dict)]
    explore_by_key: dict[str, dict[str, Any]] = {}
    for ex in existing_explore:
        tk = str(ex.get("topic") or "").strip().lower()
        if tk:
            explore_by_key[tk] = dict(ex)

    if today_sessions:
        d_obj = _date.fromisoformat(today_str)
        since_iso = fsrs._iso(datetime.combine(d_obj - timedelta(days=1), time(0, 0, 0), tzinfo=timezone.utc))
        until_iso = fsrs._iso(datetime.combine(d_obj + timedelta(days=2), time(0, 0, 0), tzinfo=timezone.utc))
        from .analytics import _estimate_chat_activity_by_day
        _, day_sess_map = _estimate_chat_activity_by_day({today_str}, since_iso, until_iso)
        sess_mins = day_sess_map.get(today_str) or {}
        generic_re = re.compile(r"^(?:新对话|学习会话|导师会话|费曼会话|出题会话|精读会话|AI\s*对话|对话)$", re.I)
        for sr in today_sessions:
            sid = str(sr.get("id") or "")
            sm = sess_mins.get(sid)
            if not sm:
                continue
            raw_topic = re.sub(r"^(?:学习|补短板|巩固|复习|跨科)\s*[·：:]\s*", "", str(sr.get("topic") or sr.get("title") or "")).strip()
            if not raw_topic or generic_re.match(raw_topic):
                continue
            low = raw_topic.lower()
            if any(p and (p in low or low in p) for p in plan_concept_needles):
                continue
            prev = explore_by_key.get(low) or {}
            explore_by_key[low] = {
                "topic": _concise_concept_label(raw_topic)[:28],
                "session_id": sid,
                "concept_id": prev.get("concept_id") or "",
                "minutes": max(int(prev.get("minutes") or 0), int(sm.get("minutes") or 1)),
                "message_count": int(sm.get("message_count") or prev.get("message_count") or 1),
                "updated": sr.get("updated") or db.now(),
            }
    plan["actual_explore"] = sorted(
        explore_by_key.values(),
        key=lambda x: str(x.get("updated") or ""),
        reverse=True,
    )[:5]

    # 底部折叠抽屉（合并原「今日待办」：昨日未完顺延 + 停车场暂存）
    rollover_items = _collect_rollover_items(plan)
    parking_items = list_parking(done=False)[:8]
    plan["drawer"] = {
        "rollover": rollover_items,
        "parking": parking_items,
        "total": len(rollover_items) + len(parking_items),
    }

    plan["progress"] = _progress(
        blocks,
        today_minutes=plan["today_minutes"],
        actual_explore=plan["actual_explore"],
        today_reviews=today_reviews,
    )
    plan["mastery_summary"] = _graph_mastery_summary()
    plan["review_guard"] = build_review_guard(today_str, plan=plan)
    plan["logical_now_iso"] = config.local_now().isoformat(timespec="seconds")
    plan["rollover_hour"] = config.get_rollover_hour()
    return plan


_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def build_review_guard(today_str: str | None = None, *, plan: dict | None = None) -> dict[str, Any]:
    """零 LLM 确定性「今日节奏护航复习」聚合引擎：
    汇总 4 路真实复习信号（到期闪卡、未过关错题、红/黄易忘前置概念、到期 next_review 笔记），
    返回紧凑优先清单与估算时长，供首页第一视觉锚点即时提示。
    """
    from ..graph import subjects

    day_str = _check_date(today_str)
    end_utc = _end_of_day_utc(day_str)

    # 1) 到期闪卡（复用全站统一今日到期口径：逻辑日截止 + 排除未毕业错题卡，与 /api/learn/cards/due 100% 对齐）
    due_cards_list: list[dict[str, Any]] = []
    try:
        due_cards_list = fsrs.list_today_due_cards(date_str=day_str, exclude_active_wrong=True, limit=60)
    except Exception as exc:  # noqa: BLE001
        log.debug("build_review_guard failed loading due_cards: %s", exc)

    card_items: list[dict[str, Any]] = []
    for c in due_cards_list[:2]:
        front = str(c.get("front") or c.get("ref_id") or "复习记忆卡").strip()
        reps = int(c.get("reps") or 0)
        card_items.append({
            "kind": "card",
            "id": f"card:{c['id']}",
            "title": truncate_math_safe(front, 42),
            "subject": subjects.normalize_subject("", front),
            "reason": f"间隔复习到期 · 已复习 {reps} 次" if reps > 0 else "新记忆卡到期 · 趁热巩固",
            "action_label": "立即刷卡",
            "ref": str(c["id"]),
        })

    # 2) 未过关错题
    wrong_rows: list[dict[str, Any]] = []
    try:
        wrong_rows = db.q(
            "SELECT w.question_id, w.cause, w.count, q.stem, q.concepts "
            "FROM wrong_book w LEFT JOIN questions q ON q.id = w.question_id "
            "WHERE w.graduated=0 ORDER BY w.count DESC, w.last_wrong DESC"
        )
    except Exception as exc:  # noqa: BLE001
        log.debug("build_review_guard failed loading wrong_book: %s", exc)

    wrong_items: list[dict[str, Any]] = []
    for wr in wrong_rows[:2]:
        stem_raw = str(wr.get("stem") or "").strip()
        first_ln = stem_raw.splitlines()[0] if stem_raw else "待重做错题"
        q_concepts = config.loads(wr.get("concepts"), []) or []
        subj_hint = " ".join([str(x) for x in q_concepts if x] + [first_ln])
        cause = str(wr.get("cause") or "概念待巩固").strip()
        cnt = int(wr.get("count") or 1)
        wrong_items.append({
            "kind": "wrong",
            "id": f"wrong:{wr['question_id']}",
            "title": truncate_math_safe(first_ln, 42),
            "subject": subjects.normalize_subject("", subj_hint),
            "reason": f"已错 {cnt} 次 · {cause}",
            "action_label": "去重做",
            "ref": str(wr["question_id"]),
        })

    # 3) 红/黄区已确认前置概念 + 记忆保持率 < 65% 的在学易忘概念
    weak_list: list[dict[str, Any]] = []
    seen_weak_ids: set[str] = set()
    try:
        from .paths import prereq_diagnostics
        diag = prereq_diagnostics(plan_blocks=(plan or {}).get("blocks") or [])
        for pn in [*(diag.get("red_nodes") or []), *(diag.get("yellow_nodes") or [])]:
            cid = str(pn.get("id") or "")
            if not cid or cid in seen_weak_ids:
                continue
            seen_weak_ids.add(cid)
            cname = str(pn.get("full_name") or pn.get("name") or "")
            weak_list.append({
                "id": cid,
                "title": _concise_concept_label(cname),
                "subject": subjects.normalize_subject(pn.get("subject"), cname),
                "reason": str(pn.get("reason") or f"薄弱前置 · 掌握度 {int(round(float(pn.get('mastery') or 0) * 100))}%"),
                "urgency": 0 if pn.get("zone") == "red" else 1,
                "risk": float(pn.get("risk") or 0.5),
            })
    except Exception as exc:  # noqa: BLE001
        log.debug("build_review_guard failed loading prereq_diagnostics: %s", exc)

    try:
        studied_rows = db.q(
            "SELECT * FROM concepts WHERE COALESCE(kind, 'concept') != 'idea' "
            "AND (status IN ('learning', 'review') OR mastery > 0) "
            "AND COALESCE(mastery, 0) < 0.8 AND COALESCE(status, 'new') != 'mastered'"
        )
        eligible_studied = [
            r for r in studied_rows
            if str(r.get("id") or "") not in seen_weak_ids
            and not _is_unconfirmed_chat_prereq(r)
            and not _is_isolated_note_path(r.get("note_path"))
        ]
        if eligible_studied:
            ret_map = _concept_retrievability_map(eligible_studied)
            for r in eligible_studied:
                cid = str(r["id"])
                m_val = float(r.get("mastery") or 0.0)
                r_val = float(ret_map.get(cid, 0.0))
                if m_val > 0.0 and r_val < 0.65:
                    seen_weak_ids.add(cid)
                    cname = str(r.get("name") or "")
                    weak_list.append({
                        "id": cid,
                        "title": _concise_concept_label(cname),
                        "subject": subjects.normalize_subject(r.get("subject"), cname, note_path=str(r.get("note_path") or "")),
                        "reason": f"记忆保持 {int(round(r_val * 100))}% · 掌握度 {int(round(m_val * 100))}%",
                        "urgency": 1 if r_val < 0.45 else 2,
                        "risk": round(1.0 - r_val, 3),
                    })
    except Exception as exc:  # noqa: BLE001
        log.debug("build_review_guard failed scanning decayed concepts: %s", exc)

    weak_list.sort(key=lambda x: (x["urgency"], -x["risk"], x["title"]))
    prereq_items: list[dict[str, Any]] = []
    for wk in weak_list[:2]:
        prereq_items.append({
            "kind": "prereq",
            "id": f"prereq:{wk['id']}",
            "title": wk["title"],
            "subject": wk["subject"],
            "reason": wk["reason"],
            "action_label": "补稳前置",
            "ref": wk["id"],
        })

    # 4) 到期复习笔记（frontmatter.next_review <= logical_today，非归档且非隔离目录）
    due_notes_list: list[dict[str, Any]] = []
    try:
        for nr in db.q("SELECT path, title, status, frontmatter FROM notes ORDER BY mtime DESC"):
            p = str(nr.get("path") or "").strip()
            if not p or _is_isolated_note_path(p):
                continue
            fm = config.loads(nr.get("frontmatter"), {}) or {}
            if not isinstance(fm, dict) or fm.get("archived"):
                continue
            next_rev = str(fm.get("next_review") or "").strip()[:10]
            if not _ISO_DATE_RE.match(next_rev) or next_rev > day_str:
                continue
            ntitle = str(nr.get("title") or p.rsplit("/", 1)[-1].removesuffix(".md")).strip()
            due_notes_list.append({
                "path": p,
                "title": ntitle,
                "subject": subjects.normalize_subject(fm.get("subject"), ntitle, note_path=p),
                "next_review": next_rev,
            })
        due_notes_list.sort(key=lambda x: (x["next_review"], x["path"]))
    except Exception as exc:  # noqa: BLE001
        log.debug("build_review_guard failed scanning due notes: %s", exc)

    note_items: list[dict[str, Any]] = []
    for dn in due_notes_list[:2]:
        note_items.append({
            "kind": "note",
            "id": f"note:{dn['path']}",
            "title": truncate_math_safe(dn["title"], 42),
            "subject": dn["subject"],
            "reason": f"笔记复盘到期（{dn['next_review']}）",
            "action_label": "打开复盘",
            "ref": dn["path"],
        })

    # 按轮询优先展示四类信号最急条目，确保首页一屏抓住全部节奏瓶颈
    buckets = [card_items, wrong_items, prereq_items, note_items]
    priority_items: list[dict[str, Any]] = []
    for slot_idx in (0, 1):
        for bkt in buckets:
            if slot_idx < len(bkt) and len(priority_items) < 6:
                priority_items.append(bkt[slot_idx])

    due_cards_cnt = len(due_cards_list)
    active_wrong_cnt = len(wrong_rows)
    weak_prereqs_cnt = len(weak_list)
    due_notes_cnt = len(due_notes_list)
    total = due_cards_cnt + active_wrong_cnt + weak_prereqs_cnt + due_notes_cnt

    if total > 0:
        est_minutes = max(
            3,
            min(
                60,
                int(
                    math.ceil(
                        min(due_cards_cnt, 10) * MIN_PER_REVIEW
                        + min(active_wrong_cnt, 5) * MIN_PER_WRONG
                        + min(weak_prereqs_cnt, 3) * 5.0
                        + min(due_notes_cnt, 3) * 4.0
                    )
                ),
            ),
        )
        pace_status = "need_review"
        summary = f"先花约 {est_minutes} 分钟清完这 {min(total, len(priority_items))} 项关键复习，再推进今日新内容更顺畅"
    else:
        est_minutes = 0
        pace_status = "clear"
        summary = "今日复习已清零，当前学习节奏稳健，可以专心推进新内容"

    return {
        "pace_status": pace_status,
        "summary": summary,
        "estimated_minutes": est_minutes,
        "counts": {
            "due_cards": due_cards_cnt,
            "active_wrong": active_wrong_cnt,
            "weak_prereqs": weak_prereqs_cnt,
            "due_notes": due_notes_cnt,
            "total": total,
        },
        "priority_items": priority_items,
    }


def _progress(
    blocks: list[dict],
    *,
    today_minutes: int = 0,
    actual_explore: list[dict] | None = None,
    today_reviews: int = 0,
) -> dict:
    done = [b for b in blocks if b.get("done")]
    in_prog = [b for b in blocks if not b.get("done") and b.get("in_progress")]
    total_min = sum(int(b.get("minutes") or 0) for b in blocks)
    done_min = sum(int(b.get("minutes") or 0) for b in done)
    partial_min = 0.0
    for b in blocks:
        if b.get("done") or b.get("manual_unchecked"):
            continue
        if b.get("kind") == "review":
            tot_c = int(b.get("total_count") or len(b.get("refs") or []))
            rev_c = int(b.get("reviewed_count") or 0)
            if tot_c > 0 and rev_c > 0:
                partial_min += float(b.get("minutes") or 0) * min(1.0, rev_c / tot_c)
    explore_min = sum(int(x.get("minutes") or 0) for x in (actual_explore or []))
    has_explore = bool(actual_explore)
    status = (
        "done"
        if blocks and len(done) == len(blocks)
        else ("in_progress" if (done or in_prog or has_explore or int(today_reviews or 0) > 0) else "pending")
    )
    eff_done_min = max(done_min, int(today_minutes or 0))
    ratio = round(min(1.0, (done_min + partial_min) / total_min), 3) if total_min else (1.0 if eff_done_min > 0 else 0.0)
    return {
        "done": len(done),
        "in_progress": len(in_prog),
        "total": len(blocks),
        "minutes_done": done_min,
        "minutes_total": total_min,
        "today_minutes": int(today_minutes or 0),
        "today_reviews": int(today_reviews or 0),
        "actual_explore_minutes": explore_min,
        "ratio": ratio,
        "status": status,
    }


def mark_block_in_progress(topic: str | None = None, concept_id: str | None = None) -> dict | None:
    """当学生从主卡或对话开始学习今日计划中的某项任务时，立即标记该块为「进行中」。"""
    d = config.logical_today().isoformat()
    row = db.q1("SELECT payload FROM plans WHERE date=?", (d,))
    if not row:
        return None
    plan = config.loads(row["payload"], None)
    if not isinstance(plan, dict) or not plan.get("blocks"):
        return None
    needle = re.sub(r"^(?:学习|补短板|巩固|复习|跨科)\s*[·：:]\s*", "", str(topic or "")).strip().lower()
    changed = False
    for b in plan["blocks"]:
        if b.get("done"):
            continue
        refs = [str(x) for x in (b.get("refs") or [])]
        cname = str(b.get("concept_name") or re.sub(r"^(?:学习新概念|前置补漏)[：:\s]*", "", str(b.get("title") or ""))).strip().lower()
        hit = False
        if concept_id and concept_id in refs:
            hit = True
        elif needle and cname and (cname in needle or needle in cname):
            hit = True
        if hit and not b.get("in_progress"):
            b["in_progress"] = True
            changed = True
    if changed:
        _hydrate_plan_metrics(plan)
        _save_plan(plan)
    return plan


def insert_prereq_block(concept_ref: str, anchor_name: str = "", date: str | None = None, *, auto: bool = False) -> dict:
    """将指定薄弱前置概念插入今日计划首位（幂等去重）。"""
    d = _check_date(date)
    plan = daily_plan(d)
    c = _resolve(concept_ref)
    cname = str((c or {}).get("name") or concept_ref or "").strip()
    if not cname:
        raise DomainValueError("ERR_LEARN_PREREQ_EMPTY")
    cid = str((c or {}).get("id") or cname)
    low = cname.lower()

    for idx, b in enumerate(plan.get("blocks") or []):
        b_cid = str(b.get("concept_id") or (b.get("refs") or [""])[0] or "")
        b_name = str(b.get("concept_name") or re.sub(r"^(?:学习新概念|前置补漏)[：:\s]*", "", str(b.get("title") or ""))).strip().lower()
        if b_cid == cid or b_name == low:
            # 已存在则置顶
            if idx > 0 and not b.get("done"):
                blk = plan["blocks"].pop(idx)
                plan["blocks"].insert(0, blk)
                _hydrate_plan_metrics(plan)
                _save_plan(plan)
            return plan

    mastery = round(float((c or {}).get("mastery") or 0.0), 3)
    ret_map = _concept_retrievability_map([c]) if c else {}
    r_val = round(float(ret_map.get(cid, 0.0)), 3)
    clean_cname = _concise_concept_label(_clean_topic_label(cname)) or cname
    detail_prefix = f"学“{_concise_concept_label(anchor_name)}”前先补 · " if anchor_name else "前置补漏 · "
    new_blk = {
        "kind": "prereq",
        "title": f"前置补漏：{clean_cname}",
        "detail": f"{detail_prefix}掌握度 {int(round(mastery * 100))}%",
        "minutes": MIN_PER_PREREQ,
        "refs": [cid],
        "concept_id": cid,
        "concept_name": cname,
        "mastery": mastery,
        "retrievability": r_val,
        "zone": "red" if mastery < PREREQ_RED_MASTERY else "yellow",
        "auto_inserted": bool(auto),
        "pinned_today": not bool(auto),
        "concept_status": (c or {}).get("status") or "review",
        "done": False,
        "in_progress": False,
    }
    plan.setdefault("blocks", []).insert(0, new_blk)
    plan["empty"] = False
    _dedupe_and_enforce_budget(plan, defer_overflow=True)
    _hydrate_plan_metrics(plan)
    _save_plan(plan)
    return plan


def _reroute_plan_to_focus(
    d: str,
    old_plan: dict[str, Any] | None,
    focus: dict[str, Any],
) -> dict[str, Any]:
    """跨专业/跨主题实时改道（0 LLM 调用）：
    - 完整保留所有当日已完成打卡块（done=True）；
    - 清除旧缓存中的未完成计划块，围绕最新实质在学主题与真实图谱邻域/遗忘曲线重建剩余计划块。
    """
    old = old_plan if isinstance(old_plan, dict) else {}
    total = int(old.get("total_minutes") or 0) if old.get("budget_override") else _daily_minutes()
    if total <= 0:
        total = _daily_minutes()
    preserved_blocks = [
        dict(b) for b in (old.get("blocks") or [])
        if b.get("done") or b.get("pinned_today")
    ]
    preserved_titles = {str(b.get("title") or "").strip().lower() for b in preserved_blocks}
    preserved_names = {
        _clean_topic_label(b.get("concept_name") or b.get("title") or "").lower()
        for b in preserved_blocks
        if b.get("concept_name") or b.get("title")
    }
    preserved_cids = {
        str(b.get("concept_id") or (b.get("refs") or [""])[0] or "").strip()
        for b in preserved_blocks
        if b.get("concept_id") or b.get("refs")
    }
    preserved_kinds = {str(b.get("kind") or "") for b in preserved_blocks if b.get("done")}
    preserved_minutes = sum(int(b.get("minutes") or 0) for b in preserved_blocks)
    remaining = max(float(MIN_PER_NEW), float(total - preserved_minutes))

    topic = _clean_topic_label(focus.get("topic") or "")
    focus_cid = str(focus.get("concept_id") or "").strip()
    focus_c = _resolve(focus_cid) if focus_cid else (_resolve(topic) if topic else None)
    if focus_c:
        focus_cid = str(focus_c["id"])
        topic = _clean_topic_label(focus_c.get("name") or topic)
    focus_subj = str(focus.get("subject") or (focus_c or {}).get("subject") or _infer_discipline(topic, "")).strip()
    focus_summary = str(focus.get("summary") or (focus_c or {}).get("summary") or "").strip()

    prev_ml = old.get("mainline") or {}
    prev_topic = str(prev_ml.get("topic") or "").strip()
    if not prev_topic:
        first_old = next((b for b in (old.get("blocks") or []) if not b.get("done") and b.get("kind") == "new"), None)
        prev_topic = _clean_topic_label((first_old or {}).get("concept_name") or (first_old or {}).get("title") or "")

    end = _end_of_day_utc(d)
    new_blocks: list[dict[str, Any]] = []
    auto_prereq_ids: set[str] = set()

    # 0) 围绕新主线焦点做 1–2 跳前置体检，仅已确认红区薄弱前置优先插队（<=2 项）
    if focus_c and remaining >= 8:
        from .paths import prereq_diagnostics
        diag = prereq_diagnostics(anchor_ref=focus_c["id"], plan_blocks=[])
        anchor_name = (diag.get("anchor") or {}).get("name") or topic
        confirmed_reds = [pn for pn in (diag.get("red_nodes") or []) if pn.get("confirmed", True)]
        for pn in confirmed_reds[:MAX_AUTO_PREREQ]:
            if remaining < 8:
                break
            pid = str(pn["id"])
            clean_pn = _concise_concept_label(_clean_topic_label(pn["name"])) or pn["name"]
            if pid in preserved_cids or f"前置补漏：{clean_pn}".lower() in preserved_titles:
                continue
            m = int(min(MIN_PER_PREREQ, max(8, remaining)))
            new_blocks.append({
                "kind": "prereq",
                "title": f"前置补漏：{clean_pn}",
                "detail": (f"学“{anchor_name}”前建议先补 · " if anchor_name else "前置薄弱预警 · ") + pn["reason"],
                "minutes": m,
                "refs": [pid],
                "concept_id": pid,
                "concept_name": pn["full_name"] or pn["name"],
                "mastery": pn["mastery"],
                "retrievability": pn["retrievability"],
                "risk": pn["risk"],
                "zone": "red",
                "auto_inserted": True,
                "concept_status": pn.get("status") or "review",
                "done": False,
                "in_progress": False,
            })
            auto_prereq_ids.add(pid)
            remaining -= m

    # 1) FSRS 到期复习（全站统一今日到期口径：若今日尚未打卡完成 review 块且有到期卡）
    review_cards = fsrs.list_today_due_cards(date_str=d, exclude_active_wrong=True, limit=500)
    if review_cards and "review" not in preserved_kinds and remaining >= MIN_PER_NEW + 4:
        cap = min(max(5.0, total * REVIEW_SHARE), max(5.0, remaining - MIN_PER_NEW))
        minutes = min(math.ceil(len(review_cards) * MIN_PER_REVIEW), cap)
        n = max(1, min(len(review_cards), int(minutes // MIN_PER_REVIEW) or 1))
        sel = review_cards[:n]
        new_blocks.append({
            "kind": "review",
            "title": f"复习 {n} 张到期卡片",
            "detail": "FSRS 到期：" + "、".join(truncate_math_safe(c.get("front") or c["ref_id"], 28) for c in sel[:5]) + ("…" if n > 5 else ""),
            "minutes": int(math.ceil(minutes)),
            "refs": [c["id"] for c in sel],
            "done": False,
            "in_progress": False,
        })
        remaining -= math.ceil(minutes)

    # 2) 错题重做（仅保留已到期错题且不挤占新主线核心块）
    wrong_rows = db.q(
        "SELECT w.question_id, w.cause, w.count, c.due FROM wrong_book w "
        "LEFT JOIN review_cards c ON c.id=w.card_id WHERE w.graduated=0 ORDER BY c.due, w.count DESC"
    )
    end_iso = fsrs._iso(end)
    wrong_due = [r for r in wrong_rows if not r.get("due") or r["due"] <= end_iso]
    if wrong_due and "wrong" not in preserved_kinds and remaining >= MIN_PER_NEW + 5:
        cap = min(max(6.0, total * WRONG_SHARE), max(6.0, remaining - MIN_PER_NEW))
        minutes = min(math.ceil(len(wrong_due) * MIN_PER_WRONG), cap)
        n = max(1, min(len(wrong_due), int(minutes // MIN_PER_WRONG) or 1))
        sel = wrong_due[:n]
        causes = sorted({r["cause"] for r in sel if r.get("cause")})
        new_blocks.append({
            "kind": "wrong",
            "title": f"重做 {n} 道错题",
            "detail": "错因：" + ("、".join(causes) if causes else "还没分类") + "；连对 3 次就过关",
            "minutes": int(math.ceil(minutes)),
            "refs": [r["question_id"] for r in sel],
            "done": False,
            "in_progress": False,
        })
        remaining -= math.ceil(minutes)

    # 3) 新主线焦点块 + 同主题图谱邻域未掌握延伸块（保留已完成与当日置顶块，替换其余旧专业未完成块）
    focus_concepts: list[dict[str, Any]] = []
    if (
        topic
        and (not focus_cid or (focus_cid not in auto_prereq_ids and focus_cid not in preserved_cids))
        and f"学习新概念：{topic}".lower() not in preserved_titles
        and topic.lower() not in preserved_names
    ):
        m = int(max(10, min(MIN_PER_NEW, remaining)))
        subj_tag = f"{focus_subj} · " if focus_subj else ""
        detail_txt = focus_summary[:120] if focus_summary else f"{subj_tag}已随当前学习动态切换主线：先理清核心概念，再做随堂巩固"
        new_blocks.append({
            "kind": "new",
            "title": f"学习新概念：{topic}",
            "detail": detail_txt,
            "minutes": m,
            "refs": [focus_cid or topic],
            "concept_id": focus_cid,
            "concept_name": topic,
            "subject": focus_subj,
            "mastery": round(float((focus_c or {}).get("mastery") or 0.0), 3),
            "concept_status": (focus_c or {}).get("status") or "learning",
            "done": False,
            "in_progress": True,
            "mainline_switched": True,
        })
        focus_concepts.append(focus_c or {"id": focus_cid or topic, "name": topic, "subject": focus_subj})
        remaining = max(0.0, remaining - m)

    related = list(focus.get("related_concepts") or [])
    if not related and focus_c:
        related = _related_concepts_for_focus(focus_c)
    added_rel = 0
    max_rel_blocks = max(2, _max_new_for_budget(total) - 1)
    for rc in related:
        if remaining < 10 or added_rel >= max_rel_blocks:
            break
        rc_id = str(rc.get("id") or "")
        rc_name = _clean_topic_label(rc.get("name") or "")
        if not rc_name or rc_id in auto_prereq_ids or rc_id in preserved_cids or rc_id == focus_cid:
            continue
        if f"学习新概念：{rc_name}".lower() in preserved_titles or rc_name.lower() in preserved_names:
            continue
        m = int(min(MIN_PER_NEW, remaining))
        new_blocks.append({
            "kind": "new",
            "title": f"学习新概念：{rc_name}",
            "detail": (rc.get("summary") or f"围绕“{topic}”的同主题延伸节点")[:120],
            "minutes": m,
            "refs": [rc_id or rc_name],
            "concept_id": rc_id,
            "concept_name": rc_name,
            "subject": str(rc.get("subject") or focus_subj),
            "mastery": round(float(rc.get("mastery") or 0.0), 3),
            "concept_status": rc.get("status") or "new",
            "done": False,
            "in_progress": False,
            "mainline_switched": True,
        })
        focus_concepts.append(rc)
        remaining = max(0.0, remaining - m)
        added_rel += 1

    # 4) 仅匹配新主线主题的练习题（不拉入旧专业练习题）
    if remaining >= 5 and focus_concepts:
        practice_pool = _practice_questions(focus_concepts, 10, allow_fallback=False)
        if practice_pool:
            practice_cap = min(30, max(10, int(round(total * 0.35))))
            budget_for_practice = min(int(remaining), practice_cap)
            n = max(1, min(len(practice_pool), max(1, int(budget_for_practice // MIN_PER_PRACTICE))))
            sel = practice_pool[:n]
            est_m = max(10, min(budget_for_practice, int(math.ceil(len(sel) * MIN_PER_PRACTICE))))
            new_blocks.append({
                "kind": "practice",
                "title": f"练习 {len(sel)} 道题",
                "detail": f"巩固当前主线：{topic}"[:60],
                "minutes": est_m,
                "refs": [q["id"] for q in sel],
                "done": False,
                "in_progress": False,
            })
            remaining = max(0.0, remaining - est_m)

    # 5) 若改道后仍只有单块，补充 1 块严格围绕当前主题的主动复述巩固块，避免今日主线空荡荡（绝不拉回旧专业）
    if len(new_blocks) < 2 and topic and remaining >= 8 and f"复述与巩固：{topic}".lower() not in preserved_titles:
        cons_m = int(min(12, max(8, remaining)))
        new_blocks.append({
            "kind": "new",
            "title": f"复述与巩固：{topic}",
            "detail": f"用自己的话梳理“{topic}”的核心步骤与易错点，并完成 1–2 题自测",
            "minutes": cons_m,
            "refs": [focus_cid or topic],
            "concept_id": focus_cid,
            "concept_name": topic,
            "subject": focus_subj,
            "mastery": round(float((focus_c or {}).get("mastery") or 0.0), 3),
            "concept_status": (focus_c or {}).get("status") or "learning",
            "done": False,
            "in_progress": False,
            "mainline_switched": True,
            "is_consolidation": True,
        })
        remaining = max(0.0, remaining - cons_m)

    merged_blocks = [*preserved_blocks, *new_blocks]
    ev_max, msg_max = _max_activity_rowids()
    # 移除已晋升为主线的新主题，避免同主题重复出现在 actual_explore
    cleaned_explore = [
        ex for ex in (old.get("actual_explore") or [])
        if isinstance(ex, dict) and _clean_topic_label(ex.get("topic") or "").lower() != topic.lower()
    ]
    plan: dict[str, Any] = {
        "date": d,
        "total_minutes": total,
        "blocks": merged_blocks,
        "actual_explore": cleaned_explore[:5],
        "dismissed_rollover": list(old.get("dismissed_rollover") or []),
        "deferred_blocks": list(old.get("deferred_blocks") or []),
        "pinned": False,
        "mainline": {
            "topic": topic,
            "subject": focus_subj,
            "concept_id": focus_cid,
            "summary": focus_summary[:140],
            "source": "activity",
            "source_kind": str(focus.get("source_kind") or "activity"),
            "activity_sig": str(focus.get("sig") or f"focus:{topic.lower()}"),
            "switched_from": prev_topic if prev_topic and prev_topic.lower() != topic.lower() else str(prev_ml.get("switched_from") or ""),
            "seen_event_rowid": ev_max,
            "seen_msg_rowid": msg_max,
            "pinned": False,
            "enriched_v2": True,
            "updated_at": db.now(),
        },
        "empty": len(merged_blocks) == 0,
        "is_placeholder": False,
        "empty_reason": "" if merged_blocks else "还没有学习目标、笔记或题库，设定目标或导入资料后将自动编排今日计划",
        "due_counts": {
            "prereq": len(auto_prereq_ids),
            "review": len(review_cards),
            "wrong": len(wrong_due),
            "new": len(focus_concepts),
        },
    }
    if old.get("budget_override"):
        plan["budget_override"] = True
    _dedupe_and_enforce_budget(plan, defer_overflow=False)
    _hydrate_plan_metrics(plan)
    _save_plan(plan)
    return plan


def record_chat_activity(
    session_id: str,
    topic: str = "",
    *,
    concept_ids: list[str] | None = None,
    concept_names: list[str] | None = None,
) -> dict[str, Any]:
    """零额外小模型聊天联动：对话每轮结束由纯函数调用。
    - 命中今日计划块则标为进行中；
    - 未锁定主线时，跨专业/计划外实质主题立即切换今日主线与未完成计划块（保留已完成打卡项）；
    - 已锁定主线时，跨科探索仅记入今日实学 actual_explore 与真实时长，不改写剩余计划块；
    - 未锁定主线时，沿当前活跃概念逆向查 1–2 跳前置，若有红区前置未入计划且当日自动插队未满 2 项，自动插至首位。
    """
    d = config.logical_today().isoformat()
    prev_row = db.q1("SELECT payload FROM plans WHERE date=?", (d,))
    prev_plan = config.loads(prev_row["payload"], {}) if prev_row else {}
    prev_sig = str((prev_plan.get("mainline") or {}).get("activity_sig") or "")
    plan = daily_plan(d)
    new_sig = str((plan.get("mainline") or {}).get("activity_sig") or "")
    blocks = plan.get("blocks") or []
    clean_topic = _clean_topic_label(topic)
    cids = [str(x) for x in (concept_ids or []) if str(x).strip()]
    cnames = [str(x).strip() for x in (concept_names or []) if str(x).strip()]
    is_pinned = bool(plan.get("pinned"))

    matched = False
    matched_any_block = False
    changed = False
    for b in blocks:
        b_refs = [str(x) for x in (b.get("refs") or [])]
        b_cid = str(b.get("concept_id") or "")
        b_name = _clean_topic_label(b.get("concept_name") or b.get("title") or "").lower()
        is_hit = any(cid == b_cid or cid in b_refs for cid in cids) or any(
            cn.lower() == b_name or (b_name and min(len(b_name), len(cn)) >= 2 and (b_name in cn.lower() or cn.lower() in b_name))
            for cn in ([clean_topic] + cnames)
            if cn
        )
        if not is_hit:
            continue
        matched_any_block = True
        if b.get("done"):
            continue
        matched = True
        if not b.get("in_progress"):
            b["in_progress"] = True
            changed = True

    explore_added = False
    rerouted = bool(new_sig and new_sig != prev_sig and (plan.get("mainline") or {}).get("source") == "activity")
    focus_topic = clean_topic or (cnames[0] if cnames else "")
    if not matched_any_block and focus_topic and not _GENERIC_SESSION_RE.match(focus_topic):
        if not is_pinned:
            focus_c = _resolve(cids[0]) if cids else _resolve(focus_topic)
            _, msg_max = _max_activity_rowids()
            focus_obj = {
                "sig": f"chat:{session_id}:{msg_max}:{focus_topic.lower()}",
                "topic": _clean_topic_label((focus_c or {}).get("name") or focus_topic),
                "concept_id": str((focus_c or {}).get("id") or (cids[0] if cids else "")),
                "subject": str((focus_c or {}).get("subject") or _infer_discipline(focus_topic, "")),
                "summary": str((focus_c or {}).get("summary") or ""),
                "source_kind": "chat",
                "session_id": session_id,
                "related_concepts": _related_concepts_for_focus(focus_c) if focus_c else [],
            }
            plan = _reroute_plan_to_focus(d, plan, focus_obj)
            rerouted = True
            changed = False
        else:
            expl = list(plan.get("actual_explore") or [])
            low = focus_topic.lower()
            hit = next((x for x in expl if str(x.get("topic") or "").strip().lower() == low or str(x.get("session_id") or "") == session_id), None)
            if hit is None:
                expl.insert(0, {
                    "topic": _concise_concept_label(focus_topic)[:28],
                    "session_id": session_id,
                    "concept_id": cids[0] if cids else "",
                    "minutes": 2,
                    "updated": db.now(),
                })
                plan["actual_explore"] = expl[:5]
                explore_added = True
                changed = True
            else:
                hit["updated"] = db.now()
                if cids and not hit.get("concept_id"):
                    hit["concept_id"] = cids[0]
                changed = True

    # 红区前置阈值自动检查（受每日 MAX_AUTO_PREREQ 硬上限约束；主线锁定时仅对已命中计划内主题生效）
    auto_prereqs_added: list[str] = []
    anchor_ref = cids[0] if cids else (cnames[0] if cnames else clean_topic)
    if anchor_ref and (not is_pinned or matched):
        auto_cnt = sum(1 for b in (plan.get("blocks") or []) if b.get("kind") == "prereq" and b.get("auto_inserted"))
        if auto_cnt < MAX_AUTO_PREREQ:
            from .paths import prereq_diagnostics
            diag = prereq_diagnostics(anchor_ref=anchor_ref, plan_blocks=plan.get("blocks") or [])
            anchor_nm = (diag.get("anchor") or {}).get("name") or clean_topic
            existing_cids = {str(b.get("concept_id") or (b.get("refs") or [""])[0] or "") for b in (plan.get("blocks") or [])}
            for rn in diag.get("red_nodes") or []:
                if not rn.get("confirmed", True):
                    continue
                if auto_cnt >= MAX_AUTO_PREREQ:
                    break
                if str(rn["id"]) in existing_cids:
                    continue
                plan = insert_prereq_block(rn["id"], anchor_name=anchor_nm, date=d, auto=True)
                existing_cids.add(str(rn["id"]))
                auto_prereqs_added.append(rn["name"])
                auto_cnt += 1
                changed = False  # insert_prereq_block 已保存

    if changed:
        _hydrate_plan_metrics(plan)
        _save_plan(plan)
    return {
        "matched_plan": matched,
        "rerouted": rerouted,
        "pinned": is_pinned,
        "actual_explore_added": explore_added,
        "auto_prereqs_added": auto_prereqs_added,
        "today_minutes": int(plan.get("today_minutes") or 0),
    }


def adjust_plan(
    action: str,
    *,
    target: str = "",
    minutes: int | None = None,
    reason: str = "",
    date: str | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """弹性修改今日计划（同时供 POST /api/learn/plan/adjust 与对话冷工具 adjust_today_plan 调用）。
    严格守住后端护栏：不改动长期目标，每日时长钳位 15..240 分钟。
    """
    act = str(action or "").strip().lower()
    d = _check_date(date)
    plan = daily_plan(d)
    blocks = list(plan.get("blocks") or [])
    tgt = str(target or "").strip()
    low_tgt = tgt.lower()

    if act in ("pin", "unpin", "toggle_pin"):
        cur_pin = bool(get_mainline_pin(d)["pinned"])
        next_pin = True if act == "pin" else (False if act == "unpin" else (not cur_pin))
        updated = set_mainline_pin(next_pin, date=d)
        msg = "已锁定今日主线，跨科探索仅记录学习时长与概念事件，不再改写当日剩余计划块。" if next_pin else "已解除今日主线锁定，后续新学习主题可实时联动更新今日计划。"
        return {"ok": True, "action": act, "pinned": next_pin, "summary": msg, "plan": updated}

    if act == "insert_prereq":
        if not tgt:
            raise DomainValueError("ERR_LEARN_PLAN_TARGET_REQUIRED", params={"action": act})
        updated = insert_prereq_block(tgt, anchor_name=reason, date=d, auto=False)
        return {"ok": True, "action": act, "summary": f"已将前置补漏“{tgt}”插入今日计划首位。", "plan": updated}

    if act == "add_parking":
        if not tgt:
            raise DomainValueError("ERR_LEARN_PLAN_TARGET_REQUIRED", params={"action": act})
        add_parking(tgt, reason or "来自今日计划暂存", session_id)
        _hydrate_plan_metrics(plan)
        _save_plan(plan)
        return {"ok": True, "action": act, "summary": f"已将“{tgt}”放入今日计划底部的稍后查抽屉。", "plan": plan}

    if act == "set_budget":
        if minutes is None:
            raise DomainValueError("ERR_LEARN_PLAN_MINUTES_REQUIRED")
        clamped = max(15, min(240, int(minutes)))
        plan["total_minutes"] = clamped
        plan["budget_override"] = True
        plan["blocks"] = blocks
        _dedupe_and_enforce_budget(plan, defer_overflow=True)
        _hydrate_plan_metrics(plan)
        _save_plan(plan)
        return {"ok": True, "action": act, "summary": f"已将今日学习预算调整为 {clamped} 分钟。", "plan": plan}

    if act == "prioritize":
        if not tgt:
            raise DomainValueError("ERR_LEARN_PLAN_TARGET_REQUIRED", params={"action": act})
        budget_cap = max(15, int(plan.get("total_minutes") or _daily_minutes()))
        found_idx = -1
        for i, b in enumerate(blocks):
            bt = str(b.get("title") or "").lower()
            cn = str(b.get("concept_name") or "").lower()
            if low_tgt in bt or (cn and (low_tgt in cn or cn in low_tgt)):
                found_idx = i
                break
        if found_idx >= 0:
            blk = blocks.pop(found_idx)
            if minutes is not None:
                blk["minutes"] = max(10, min(min(90, budget_cap), int(minutes)))
            blk["pinned_today"] = True
            blocks.insert(0, blk)
            msg = f"已将“{blk.get('title')}”置顶到今日计划首位。"
        else:
            c = _resolve(tgt)
            m = max(10, min(min(90, budget_cap), int(minutes or MIN_PER_NEW)))
            new_blk = {
                "kind": "new",
                "title": f"学习新概念：{(c or {}).get('name') or tgt}",
                "detail": reason or (c or {}).get("summary") or "按你的最新安排置顶学习",
                "minutes": m,
                "refs": [(c or {}).get("id") or tgt],
                "concept_id": (c or {}).get("id") or "",
                "concept_name": (c or {}).get("name") or tgt,
                "mastery": round(float((c or {}).get("mastery") or 0.0), 3),
                "concept_status": (c or {}).get("status") or "learning",
                "done": False,
                "in_progress": True,
                "pinned_today": True,
            }
            blocks.insert(0, new_blk)
            plan["empty"] = False
            msg = f"已将“{tgt}”新增并置顶到今日计划首位。"
        plan["blocks"] = blocks
        _dedupe_and_enforce_budget(plan, defer_overflow=True)
        _hydrate_plan_metrics(plan)
        _save_plan(plan)
        return {"ok": True, "action": act, "summary": msg, "plan": plan}

    if act == "defer":
        if not tgt:
            raise DomainValueError("ERR_LEARN_PLAN_TARGET_REQUIRED", params={"action": act})
        found_idx = -1
        for i, b in enumerate(blocks):
            bt = str(b.get("title") or "").lower()
            cn = str(b.get("concept_name") or "").lower()
            if low_tgt in bt or (cn and (low_tgt in cn or cn in low_tgt)):
                found_idx = i
                break
        if found_idx < 0:
            return {"ok": False, "action": act, "summary": f"今日计划中未找到与“{tgt}”匹配的任务。", "plan": plan}
        removed = blocks.pop(found_idx)
        deferred = list(plan.get("deferred_blocks") or [])
        deferred.insert(0, removed)
        plan["blocks"] = blocks
        plan["deferred_blocks"] = deferred[:6]
        _hydrate_plan_metrics(plan)
        _save_plan(plan)
        return {"ok": True, "action": act, "summary": f"已将“{removed.get('title')}”顺延至今日计划底部抽屉。", "plan": plan}

    if act == "promote_drawer":
        if not tgt:
            raise DomainValueError("ERR_LEARN_PLAN_TARGET_REQUIRED", params={"action": act})
        # 先查 parking
        for p in list_parking(done=False):
            if p["id"] == tgt or str(p["name"]).strip().lower() == low_tgt:
                done_parking(p["id"])
                return adjust_plan("prioritize", target=p["name"], reason=p.get("reason") or "从稍后查抽屉提上今日主线", date=d)
        # 再查 rollover / deferred
        roll_items = (plan.get("drawer") or {}).get("rollover") or _collect_rollover_items(plan)
        hit_r = next((r for r in roll_items if r["id"] == tgt or str(r["title"]).strip().lower() == low_tgt), None)
        if hit_r:
            plan["deferred_blocks"] = [x for x in (plan.get("deferred_blocks") or []) if str(x.get("title") or "").strip().lower() != str(hit_r["title"]).strip().lower()]
            dismissed = list(plan.get("dismissed_rollover") or [])
            norm_t = re.sub(r"^(?:学习新概念|前置补漏)[：:\s]*", "", str(hit_r["title"])).strip().lower()
            if norm_t in dismissed:
                dismissed.remove(norm_t)
            plan["dismissed_rollover"] = dismissed
            _save_plan(plan)
            return adjust_plan("prioritize", target=hit_r.get("concept_name") or hit_r["title"], minutes=hit_r.get("minutes"), reason=hit_r.get("detail") or "", date=d)
        return {"ok": False, "action": act, "summary": f"抽屉中未找到“{tgt}”。", "plan": plan}

    if act == "dismiss_rollover":
        if not tgt:
            raise DomainValueError("ERR_LEARN_PLAN_TARGET_REQUIRED", params={"action": act})
        norm_t = re.sub(r"^(?:学习新概念|前置补漏)[：:\s]*", "", tgt).strip().lower()
        dismissed = list(plan.get("dismissed_rollover") or [])
        if norm_t and norm_t not in dismissed:
            dismissed.append(norm_t)
        plan["dismissed_rollover"] = dismissed[-20:]
        plan["deferred_blocks"] = [
            x for x in (plan.get("deferred_blocks") or [])
            if re.sub(r"^(?:学习新概念|前置补漏)[：:\s]*", "", str(x.get("title") or "")).strip().lower() != norm_t
        ]
        _hydrate_plan_metrics(plan)
        _save_plan(plan)
        return {"ok": True, "action": act, "summary": f"已清除顺延项“{tgt}”。", "plan": plan}

    raise DomainValueError("ERR_LEARN_PLAN_ACTION_UNSUPPORTED", params={"action": act})


def _save_plan(plan: dict) -> None:
    db.insert("plans", {"date": plan["date"], "payload": config.dumps(plan), "created": db.now()}, replace=True)


_PLACEHOLDER_TOKENS = ("自选练习", "整理笔记", "起步导学", "起步热身")


def _has_placeholder_blocks(plan: dict | None) -> bool:
    blocks = (plan or {}).get("blocks") or []
    return any(any(tok in str(b.get("title") or "") for tok in _PLACEHOLDER_TOKENS) for b in blocks)


def _is_placeholder_plan(plan: dict | None) -> bool:
    blocks = (plan or {}).get("blocks") or []
    if not blocks:
        return False
    return all(any(tok in str(b.get("title") or "") for tok in _PLACEHOLDER_TOKENS) for b in blocks)


def _has_plan_sources() -> bool:
    """检查用户是否已拥有真实学习目标、复习卡、错题、题库题目或未掌握概念。"""
    return bool(
        list_goals(active_only=True)
        or db.q1("SELECT 1 FROM wrong_book WHERE graduated=0 LIMIT 1")
        or db.q1("SELECT 1 FROM review_cards LIMIT 1")
        or db.q1("SELECT 1 FROM questions LIMIT 1")
        or db.q1(
            "SELECT 1 FROM concepts WHERE COALESCE(status, 'new') != 'mastered' "
            "AND COALESCE(kind, 'concept') != 'idea' "
            "AND NOT (COALESCE(source_origin, '') = 'chat_prereq' AND COALESCE(status, 'new') = 'new' AND COALESCE(mastery, 0) <= 0) "
            "LIMIT 1"
        )
    )


def daily_plan(date: str | None = None, regenerate: bool = False) -> dict:
    """某天的学习计划（确定性编排，缓存到 plans 表，支持实时跨专业主线改道与主线锁定）。

    - 全新空库不生成默认「起步导学/起步热身」占位任务，返回空 blocks 并附带 empty=True。
    - 若 plans 表中残存旧版占位计划缓存，自动清洗重算（空库返回空计划，有真实资料则返回真实计划）。
    - 若缓存为空计划但用户已新增目标/题库/概念/复习卡，自动刷新生成计划。
    - 当日未锁定主线时，若检测到新的跨专业实质学习活动（笔记/对话/概念事件），立即清除旧未完成缓存块并切换主线（完整保留已完成打卡项，0 LLM 调用）。
    """
    d = _check_date(date)
    is_today = (d == config.logical_today().isoformat())
    row = db.q1("SELECT payload FROM plans WHERE date=?", (d,))
    old = config.loads(row["payload"], None) if row else None
    is_pinned = bool(get_mainline_pin(d)["pinned"])

    has_legacy_placeholder = bool(old and _has_placeholder_blocks(old))
    old_is_empty = bool(old and not (old.get("blocks") or []))
    expected_minutes = _daily_minutes()
    has_bloated_block = bool(
        old
        and (
            (not old.get("budget_override") and int(old.get("total_minutes") or 0) != expected_minutes)
            or any(b.get("kind") == "practice" and int(b.get("minutes") or 0) > 60 for b in (old.get("blocks") or []))
        )
    )
    should_refresh_stale = False
    if old and not regenerate:
        if has_legacy_placeholder or has_bloated_block:
            # 清理历史遗留占位缓存，以及因重复目标/旧算法产生的异常超时计划块（如 450 分钟 / 402 分钟刷题块）
            should_refresh_stale = True
        elif old_is_empty and _has_plan_sources():
            should_refresh_stale = True

    if old and not regenerate and not should_refresh_stale:
        # 实时跨专业主线检测（仅当日且未锁定时生效，严格 0 LLM 调用）
        if is_today and not is_pinned:
            ev_ep, msg_ep = _get_goal_epoch(d)
            old_ml = old.get("mainline") or {}
            min_ev = max(ev_ep, int(old_ml.get("seen_event_rowid") or 0))
            min_msg = max(msg_ep, int(old_ml.get("seen_msg_rowid") or 0))
            live_focus = _detect_today_live_focus(d, min_event_rowid=min_ev, min_msg_rowid=min_msg, exclude_plan=old)
            if live_focus and live_focus["sig"] != old_ml.get("activity_sig"):
                if not _is_focus_covered_by_plan(live_focus, old):
                    return _reroute_plan_to_focus(d, old, live_focus)
                # 仅推进已确认覆盖的那个数据流水印，绝不吞掉同秒另一条流的新跨科事件
                old.setdefault("mainline", {})
                if live_focus.get("stream") == "event":
                    old["mainline"]["seen_event_rowid"] = max(min_ev, int(live_focus.get("rowid") or 0))
                elif live_focus.get("stream") == "chat":
                    old["mainline"]["seen_msg_rowid"] = max(min_msg, int(live_focus.get("rowid") or 0))
                _save_plan(old)
            # 自愈旧版改道缓存：若当日动态改道结果仅剩 <=1 个未完成块且预算充裕，围绕同主线补齐邻域与巩固块
            unfinished_cnt = sum(1 for b in (old.get("blocks") or []) if not b.get("done"))
            if (
                old_ml.get("source") == "activity"
                and not old_ml.get("enriched_v2")
                and unfinished_cnt <= 1
                and expected_minutes >= 45
                and str(old_ml.get("topic") or "").strip()
            ):
                return _reroute_plan_to_focus(
                    d,
                    old,
                    {
                        "topic": str(old_ml.get("topic") or ""),
                        "concept_id": str(old_ml.get("concept_id") or ""),
                        "subject": str(old_ml.get("subject") or ""),
                        "summary": str(old_ml.get("summary") or ""),
                        "source_kind": str(old_ml.get("source_kind") or "activity"),
                        "sig": str(old_ml.get("activity_sig") or f"focus:{str(old_ml.get('topic') or '').lower()}"),
                    },
                )

        is_empty = len(old.get("blocks") or []) == 0
        old.setdefault("empty", is_empty)
        old.setdefault("is_placeholder", False)
        old["pinned"] = is_pinned
        old.setdefault("mainline", {
            "topic": _clean_topic_label(
                next((b.get("concept_name") or b.get("title") for b in (old.get("blocks") or []) if not b.get("done") and b.get("kind") == "new"), "")
            ),
            "subject": "",
            "concept_id": "",
            "source": "empty" if is_empty else "goal",
            "activity_sig": "",
            "switched_from": "",
            "pinned": is_pinned,
            "updated_at": db.now(),
        })
        old["mainline"]["pinned"] = is_pinned
        if is_empty and not old.get("empty_reason"):
            old["empty_reason"] = "还没有学习目标、笔记或题库，设定目标或导入资料后将自动编排今日计划"
        _hydrate_plan_metrics(old)
        return old

    plan = _build_plan(d)
    if old and (regenerate or should_refresh_stale) and not has_legacy_placeholder:
        done_keys = {(b["kind"], b["title"]) for b in old.get("blocks", []) if b.get("done")}
        prog_keys = {(b["kind"], b["title"]) for b in old.get("blocks", []) if b.get("in_progress")}
        uncheck_keys = {(b["kind"], b["title"]) for b in old.get("blocks", []) if b.get("manual_unchecked")}
        for b in plan["blocks"]:
            k = (b["kind"], b["title"])
            if k in uncheck_keys:
                b["done"] = False
                b["manual_unchecked"] = True
            elif k in done_keys:
                b["done"] = True
            elif k in prog_keys:
                b["in_progress"] = True
        _hydrate_plan_metrics(plan)
    # 若为当日首次构建且未锁定，检查在目标之后是否已有新的实质学习焦点
    if is_today and not is_pinned and not regenerate:
        ev_ep, msg_ep = _get_goal_epoch(d)
        live_focus = _detect_today_live_focus(d, min_event_rowid=ev_ep, min_msg_rowid=msg_ep)
        if live_focus and not _is_focus_covered_by_plan(live_focus, plan):
            return _reroute_plan_to_focus(d, plan, live_focus)
    plan["pinned"] = is_pinned
    if isinstance(plan.get("mainline"), dict):
        plan["mainline"]["pinned"] = is_pinned
    _save_plan(plan)
    return plan


def complete_block(date: str | None, index: int, done: bool = True) -> dict:
    """标记计划中的第 index 个任务块完成状态，返回更新后的计划。"""
    plan = daily_plan(date)
    try:
        index = int(index)
    except (TypeError, ValueError):
        raise DomainValueError("ERR_LEARN_BLOCK_INDEX_NOT_INT") from None
    if not 0 <= index < len(plan["blocks"]):
        raise DomainValueError("ERR_LEARN_BLOCK_INDEX_OUT_OF_RANGE", params={"total": len(plan["blocks"])})
    blk = plan["blocks"][index]
    if done:
        blk.pop("manual_unchecked", None)
        blk["done"] = True
    else:
        blk["manual_unchecked"] = True
        blk["done"] = False
    _hydrate_plan_metrics(plan)
    _save_plan(plan)
    return plan



def _concise_concept_label(raw: str) -> str:
    s = str(raw or "").strip().replace("「", "").replace("」", "")
    # 若标题很长且末尾带有冗长括号枚举（如 STM32 核心外设机制（GPIO·EXTI·NVIC·I2C·SPI）），精简括号枚举以保持界面清爽
    if len(s) > 16:
        s = re.sub(r"\s*[（(][^）)]{8,}[）)]\s*$", "", s).strip()
    return s



_DISCIPLINE_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"偏移圆|极坐标|极角|θ范围|傅里叶|微积分|极限|导数|积分|二重积分|换序|积分次序|极坐标积分|上下限|左右边界|中值定理|级数收敛|级数|泰勒|拉普拉斯|微分方程|线性代数|特征值|矩阵|正交|概率|贝叶斯|高数|高等数学|考研数学|数[一二三123]", re.I), "高等工程数学"),
    (re.compile(r"线性规划|\bLP\b|\bMIP\b|整数规划|最优化|数学建模|网络优化|网络流|蒙特卡洛|层次分析", re.I), "运筹与建模"),
    (re.compile(r"STM32|GPIO|EXTI|NVIC|SPI|I2C|UART|DMA|寄存器|volatile|嵌入式|外设|中断优先级|FreeRTOS|单片机", re.I), "嵌入式系统"),
    (re.compile(r"卡诺图|布尔代数|德摩根|触发器|锁存器|状态机|\bFSM\b|Moore|Mealy|组合逻辑|时序约束|建立时间|保持时间|竞争.?冒险|格雷码|数字电路", re.I), "数字逻辑电路"),
    (re.compile(r"虚拟内存|虚存|多级页表|页表|缺页|Belady|页面置换|(?<![A-Za-z])LRU(?![A-Za-z])|改进型\s*CLOCK|(?<![A-Za-z])CLOCK(?![A-Za-z])|访问位|修改位|有效访问时间|(?<![A-Za-z])EAT(?![A-Za-z])|(?<![A-Za-z])TLB(?![A-Za-z])|快表|物理地址|物理页框|物理内存|逻辑地址|进程调度|进程状态|互斥同步|死锁|信号量|操作系统", re.I), "操作系统"),
    (re.compile(r"计算机组成|计组|Cache\s*命中率|二维数组|行列遍历|脏位|Dirty\s*Bit|写回法?|写直达|局部性原理|组相联|直接映射|全相联|块内偏移|主存地址|(?<![A-Za-z])Cache(?![A-Za-z])|流水线|指令系统|总线|主存|微程序|寻址方式|定点数|浮点数|IEEE\s*754|补码|原码|反码", re.I), "计算机组成原理"),
    (re.compile(r"抗混叠|奈奎斯特|采样定理|数字信号处理|信号采样|(?<![A-Za-z])(?:FFT|DFT|FIR|IIR|DSP)(?![A-Za-z])|混叠|频谱泄漏", re.I), "信号处理"),
    (re.compile(r"\bTCP\b|\bUDP\b|\bHTTP\b|\bIP\b|CLOSE_WAIT|TIME_WAIT|拥塞控制|可靠传输|滑动窗口|三次握手|路由协议|OSPF|计算机网络", re.I), "计算机网络"),
    (re.compile(r"B\+?\s*树|复合索引|联合索引|最左前缀|\bSQL\b|MySQL|InnoDB|Redis|缓存穿透|缓存击穿|缓存雪崩|MVCC|WAL|事务\s*ACID|崩溃恢复|数据库", re.I), "数据库系统"),
    (re.compile(r"Kafka|RabbitMQ|RocketMQ|消息队列|泄洪|削峰|背压|限流|令牌桶|漏桶|熔断|微服务|分布式|后端架构|后端工程", re.I), "分布式与后端"),
    (re.compile(r"数据结构|链表|栈|队列|哈希表|散列表|Dijkstra|迪杰斯特拉|Kruskal|Prim|AOV|拓扑排序|最短路|\bBFS\b|\bDFS\b|图的遍历|邻接表|邻接矩阵|二叉树|红黑树|二分查找|动态规划|贪心|分治|堆排序|快排|归并排序", re.I), "算法与图论"),
    (re.compile(r"离散数学|二元关系|命题逻辑|谓词|群论|等价关系|偏序|布尔格", re.I), "离散数学"),
    (re.compile(r"vptr|vtable|虚函数|多态|封装|继承|SOLID|面向对象|RAII|智能指针|asyncio|协程|生成器|装饰器|指针内存", re.I), "编程语言机理"),
    (re.compile(r"政治|马原|马克思主义|毛中特|思修|史纲|近代史|辩证法|辩证否定|扬弃|主要矛盾|次要矛盾|基本矛盾|阶级矛盾|社会矛盾|矛盾关系|矛盾论|对立统一|唯物论|政经|肖秀荣", re.I), "政治"),
    (re.compile(r"英语|英文|阅读理解|长难句|主谓宾|句法骨架|同义替换|完形填空|主旨题|指代回溯|雅思|托福|CET-?[46]|四级|六级|英文写作", re.I), "英语"),
    (re.compile(r"日语|法语|德语|西班牙语|韩语|外语|假名|五段动词|一段动词|て形|助词|时态|虚拟语气|从句|词汇|语法|JLPT|N[1-5]\b", re.I), "外语学习"),
    (re.compile(r"物理(?!地址|页|块|内存|层|化学)|力学|电磁|麦克斯韦|热力学|光学|量子|相对论|牛顿|拉格朗日|哈密顿", re.I), "物理"),
    (re.compile(r"有机化学|无机化学|物理化学|化学反应|分子轨道|电化学|化学键|酸碱平衡", re.I), "化学"),
    (re.compile(r"生物学|细胞|基因|DNA|RNA|蛋白质|代谢|免疫|神经科学|解剖|生理", re.I), "生物与医学"),
    (re.compile(r"经济学|宏观经济|微观经济|供需|边际效用|博弈论|金融|会计|资产定价|货币政策", re.I), "经管与金融"),
)


_NON_DISCIPLINE_SUBJ_RE = re.compile(
    r"^(?:我的笔记|未分类|默认|通用|杂项|草稿|笔记|学习笔记|会话|其他|核心主线)$|讲义|合集|知识库|会话文件|教材库",
    re.I,
)


def _infer_discipline(name: str, subject: str = "") -> str:
    nm = str(name or "").strip()
    for pat, label in _DISCIPLINE_RULES:
        if pat.search(nm):
            return label
    sub = str(subject or "").strip()
    if sub and not re.search(r"[、，,/]", sub):
        for pat, label in _DISCIPLINE_RULES:
            if pat.search(sub):
                return label
    clean_sub = re.sub(r"本地内置讲义合集[：:]?.*", "", sub).strip()
    if clean_sub and not _NON_DISCIPLINE_SUBJ_RE.search(clean_sub):
        return clean_sub[:12]
    return ""


def _real_engaged_concept_ids() -> set[str]:
    """返回有真实学习互动证据的概念 ID 集合（对话/行为日志/闪卡复习/做题/活跃会话），杜绝谎称未学过的概念为“已接触”。"""
    engaged: set[str] = set()
    try:
        rows = db.q(
            "SELECT DISTINCT concept_id FROM concept_behavior_events "
            "WHERE event_type IN ('dialogue_learning', 'dialogue_understood', 'note_written', 'usable_verified', 'wrong_debt', 'debt_cleared')"
        )
        for r in rows:
            if r.get("concept_id"):
                engaged.add(str(r["concept_id"]))
    except Exception:  # noqa: BLE001
        log.debug("Failed to load engaged concepts from behavior events", exc_info=True)
    try:
        r_rows = db.q(
            "SELECT DISTINCT c.ref_id FROM review_logs l JOIN review_cards c ON c.id = l.card_id WHERE c.kind='concept'"
        )
        for r in r_rows:
            ref = str(r.get("ref_id") or "").strip()
            if ref:
                hit = _resolve(ref)
                engaged.add(str(hit["id"]) if hit else ref)
    except Exception:  # noqa: BLE001
        log.debug("Failed to load engaged concepts from review_logs", exc_info=True)
    try:
        a_rows = db.q("SELECT DISTINCT q.concepts FROM attempts a JOIN questions q ON q.id = a.question_id")
        for r in a_rows:
            for nm in (config.loads(r.get("concepts"), []) or []):
                hit = _resolve(str(nm))
                if hit:
                    engaged.add(str(hit["id"]))
    except Exception:  # noqa: BLE001
        log.debug("Failed to load engaged concepts from attempts", exc_info=True)
    try:
        s_rows = db.q("SELECT topic, title, meta FROM sessions WHERE archived=0")
        for sr in s_rows:
            smeta = config.loads(sr.get("meta"), {}) or {}
            if smeta.get("last_active_concept_id"):
                engaged.add(str(smeta["last_active_concept_id"]))
            for txt in (sr.get("topic"), sr.get("title")):
                clean_t = re.sub(r"^(?:学习|补短板|巩固|复习|跨科)\s*[·：:]\s*", "", str(txt or "")).strip()
                if clean_t:
                    hit = _resolve(clean_t)
                    if hit:
                        engaged.add(str(hit["id"]))
    except Exception:  # noqa: BLE001
        log.debug("Failed to load engaged concepts from sessions", exc_info=True)
    return engaged



# ---------------------------------------------------------------- 公开兼容别名 & 卡片同步
_invalidate_today_plan = invalidate_today_plan
daily_minutes = _daily_minutes
progress = _progress
save_plan = _save_plan
clean_topic_label = _clean_topic_label
concise_concept_label = _concise_concept_label
infer_discipline = _infer_discipline
real_engaged_concept_ids = _real_engaged_concept_ids
GENERIC_SESSION_RE = _GENERIC_SESSION_RE


def enforce_manual_uncheck_guard(plan_obj: dict[str, Any], *, recalc: bool = True) -> dict[str, Any]:
    """保留用户显式取消勾选的任务块状态，防止练习/复习块在刷新后回弹为已完成。"""
    blocks = plan_obj.get("blocks") or []
    changed = False
    for b in blocks:
        if isinstance(b, dict) and b.get("manual_unchecked") and b.get("done"):
            b["done"] = False
            changed = True
    if changed and recalc:
        plan_obj["progress"] = _progress(
            blocks,
            today_minutes=int(plan_obj.get("today_minutes") or 0),
            actual_explore=plan_obj.get("actual_explore"),
            today_reviews=int(plan_obj.get("today_reviews") or 0),
        )
    return plan_obj


def sync_plan_after_card_review() -> dict[str, Any]:
    """闪卡复习后立即刷新并持久化今日计划进度（单一领域入口）。"""
    updated_plan = enforce_manual_uncheck_guard(daily_plan())
    _save_plan(updated_plan)
    return updated_plan


def get_sprint_config() -> dict[str, Any]:
    """读取今日队列冲刺配置（考试日 / 每日时长 / 缓冲天 / 切日时间）。"""
    from . import learner

    saved = db.get_setting("learn_sprint_config", {}) or {}
    uprefs = db.get_setting("user_preferences", {}) or {}
    up_sprint = uprefs.get("sprint_config") if isinstance(uprefs, dict) else {}
    if not isinstance(up_sprint, dict):
        up_sprint = {}
    goals = list_goals(active_only=True) or list_goals()
    default_exam = goals[0].get("target_date") if goals else ""
    prof = learner.get_profile()
    defaults = config.SprintConfigPrefs().model_dump()
    raw = {
        "exam_date": saved.get("exam_date") if saved.get("exam_date") is not None else (up_sprint.get("exam_date") if up_sprint.get("exam_date") is not None else (default_exam or defaults["exam_date"])),
        "daily_minutes": saved.get("daily_minutes") if saved.get("daily_minutes") is not None else (up_sprint.get("daily_minutes") if up_sprint.get("daily_minutes") is not None else (prof.get("daily_minutes") or defaults["daily_minutes"])),
        "buffer_days": saved.get("buffer_days") if saved.get("buffer_days") is not None else (up_sprint.get("buffer_days") if up_sprint.get("buffer_days") is not None else defaults["buffer_days"]),
        "rollover_hour": saved.get("rollover_hour") if saved.get("rollover_hour") is not None else (up_sprint.get("rollover_hour") if up_sprint.get("rollover_hour") is not None else defaults["rollover_hour"]),
    }
    try:
        return config.SprintConfigPrefs.model_validate(raw).model_dump()
    except ValidationError:
        return defaults


def update_sprint_config(patch: dict[str, Any]) -> dict[str, Any]:
    """原子更新冲刺配置并按新旧切日时间清理当日计划缓存。"""
    cur = get_sprint_config()
    merged = {**cur, **(patch or {})}
    cfg = config.SprintConfigPrefs.model_validate(merged).model_dump()
    old_day = config.logical_today(rollover_hour=cur.get("rollover_hour")).isoformat()
    new_day = config.logical_today(rollover_hour=cfg["rollover_hour"]).isoformat()
    with db.tx():
        db.set_setting("learn_sprint_config", cfg)
        uprefs = db.get_setting("user_preferences", {}) or {}
        if isinstance(uprefs, dict):
            uprefs["sprint_config"] = dict(cfg)
            db.set_setting("user_preferences", uprefs)
        for d_inv in {old_day, new_day}:
            db.exec("DELETE FROM plans WHERE date=?", (d_inv,))
    return cfg


def get_today_queue(limit: int = 40):
    """P1-1 统一今日队列：合并到期闪卡 + 待重做错题 + 先修依赖优先的薄弱图谱节点 + 到期笔记。"""
    from ..graph import graph as g
    from ..vault import store as vstore
    from . import exercises, learner

    cfg = get_sprint_config()
    eff_today = config.logical_today(rollover_hour=cfg["rollover_hour"])
    eff_today_str = eff_today.isoformat()

    days_to_exam = days_remaining_to(cfg["exam_date"], today=eff_today)

    in_buffer = days_to_exam is not None and 0 <= days_to_exam <= cfg["buffer_days"]

    items: list[dict[str, Any]] = []

    # 1. 到期闪卡（考前缓冲期自动暂停全新未学卡，只保留复习巩固卡；按换日口径统一取足量到期卡）
    due_cards = fsrs.due_cards(now=config.local_now().astimezone(timezone.utc), limit=max(100, limit))
    card_count = 0
    for c in due_cards:
        reps = int(c.get("reps") or 0)
        if in_buffer and reps == 0:
            continue
        card_count += 1
        items.append({
            "id": f"card:{c['id']}",
            "kind": "card",
            "ref_id": c["id"],
            "title": truncate_math_safe(c.get("front") or "复习记忆卡", 56),
            "subtitle": f"间隔复习 · 已复习 {reps} 次",
            "priority": 95 if reps > 0 else 65,
            "source_ref": c.get("ref_id") or "",
            "card": c,
        })

    # 2. 待重做错题
    wrong_items = exercises.wrong_book(include_graduated=False)
    wrong_count = 0
    for w in wrong_items[:15]:
        q = w.get("question") or {}
        wrong_count += 1
        first_line = str(q.get("stem") or w.get("stem") or "待重做错题").splitlines()[0]
        stem = truncate_math_safe(first_line, 56)
        items.append({
            "id": f"wrong:{w.get('question_id')}",
            "kind": "wrong",
            "ref_id": w.get("question_id"),
            "title": stem,
            "subtitle": f"错题重做 · 已错 {w.get('wrong_count', 1)} 次 · {w.get('last_cause') or '概念待巩固'}",
            "priority": 90 + min(8, int(w.get("wrong_count") or 1)),
            "wrong": w,
        })

    # 3. 薄弱图谱节点（先修依赖边 prereq 优先；无逻辑依赖时按「最近在学 + 掌握度高但未满」收口优先；过滤未触碰 kb_catalog）
    concepts = g.list_concepts()
    links = g.list_links()
    weak_ids = {c["id"] for c in concepts if float(c.get("mastery") or 0) < 0.8}
    prereq_children: dict[str, int] = {}
    for lk in links:
        if lk.get("confirmed") and lk.get("type") in ("prereq", "part") and lk.get("dst") in weak_ids:
            prereq_children[lk["src"]] = prereq_children.get(lk["src"], 0) + 1

    node_count = 0
    for c in concepts:
        if c.get("kind") == "idea":
            continue
        mastery_val = float(c.get("mastery") or 0)
        status = c.get("status") or "new"
        if mastery_val >= 0.8 and status == "mastered":
            continue
        if str(c.get("source_origin") or "") == "kb_catalog" and status == "new" and mastery_val <= 0:
            continue
        if _is_unconfirmed_chat_prereq(c):
            continue
        if in_buffer and status == "new":
            continue
        node_count += 1
        dependents = prereq_children.get(c["id"], 0)
        pct = int(round(mastery_val * 100))
        if dependents > 0:
            prio = 84 + min(12, dependents * 4) + int(mastery_val * 4)
            sub_prefix = f"先修前置优先（影响 {dependents} 个下游节点）· "
        elif status in ("learning", "review") or mastery_val > 0:
            # 无逻辑依赖时，掌握度高但未满的在学概念优先收口
            prio = 74 + int(mastery_val * 14)
            sub_prefix = "临门收口优先 · " if mastery_val >= 0.45 else "正在学习 · "
        else:
            prio = 58
            sub_prefix = ""
        items.append({
            "id": f"node:{c['id']}",
            "kind": "node",
            "ref_id": c["id"],
            "title": c["name"],
            "subtitle": f"{sub_prefix}掌握度 {pct}% · {c.get('subject') or '综合'}",
            "mastery": pct,
            "prereq_dependents": dependents,
            "priority": prio,
            "source_note": c.get("note_path") or "",
            "concept": c,
        })

    # 4. 到期复习笔记（从笔记实体读取 frontmatter 中的 next_review）
    note_count = 0
    for n in vstore.list_notes():
        p = n.get("path") or ""
        if p.startswith(("_memories/", "_inbox/")) or vstore.is_private_path(p):
            continue
        fm = n.get("frontmatter") or {}
        if not fm and p:
            try:
                full_n = vstore.read_note(p)
                fm = (full_n or {}).get("frontmatter") or {}
            except Exception:  # noqa: BLE001
                fm = {}
        st = str(fm.get("status") or n.get("status") or "new")
        next_rev = str(fm.get("next_review") or "")
        is_due = bool(next_rev and next_rev <= eff_today_str)
        if not is_due and st not in ("review", "learning"):
            continue
        if st == "mastered" and not is_due:
            continue
        note_count += 1
        items.append({
            "id": f"note:{p}",
            "kind": "note",
            "ref_id": p,
            "title": n.get("title") or p,
            "subtitle": f"{'今日到期复习' if is_due else '待巩固笔记'} · 状态 {st}" + (f" · 下次 {next_rev}" if next_rev else ""),
            "mastery_state": st,
            "next_review": next_rev,
            "priority": 86 if is_due else 62,
        })

    # 区分「今日应办（到期闪卡 + 错题 + 到期笔记 + 今日计划焦点项）」与「知识库全量待学薄弱节点」，严格采用同一换日口径
    plan_today = daily_plan(eff_today_str)
    plan_focus_blocks = [b for b in (plan_today.get("blocks") or []) if not b.get("done")]
    plan_focus_count = len(plan_focus_blocks)
    actionable_today = card_count + wrong_count + note_count + (plan_focus_count if plan_focus_count else min(node_count, 4))

    items.sort(key=lambda x: -float(x.get("priority") or 0))
    return {
        "effective_today": eff_today_str,
        "sprint_config": cfg,
        "days_to_exam": days_to_exam,
        "in_pre_exam_buffer": in_buffer,
        "counts": {
            "cards": card_count,
            "wrong": wrong_count,
            "nodes": node_count,
            "backlog_nodes": node_count,
            "plan_focus": plan_focus_count,
            "notes": note_count,
            "today_total": actionable_today,
            "total": actionable_today,
            "library_total": len(items),
        },
        "items": items[:max(10, min(100, limit))],
    }
