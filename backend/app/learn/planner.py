"""学习计划：目标 CRUD、每日计划（确定性编排 + 缓存）、推荐、周报、停车场。"""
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
    """统一的目标倒计时口径：按逻辑自然日直接相减，同一天各处严格一致。"""
    if not target_date:
        return None
    try:
        d = _date.fromisoformat(str(target_date)[:10])
    except ValueError:
        return None
    base = today or config.logical_today()
    return max(0, (d - base).days)


def _parse_local_dt(ts: str | None) -> datetime | None:
    """将 ISO 时间戳解析为当前本地时区 datetime。"""
    dt_utc = config.parse_utc_dt(ts)
    if dt_utc is None:
        return None
    return dt_utc.astimezone(config.local_now().tzinfo)


def _iso_to_local_date(ts: str | None) -> str:
    """将 ISO 时间戳（含 UTC Z 或偏移量）转为按 rollover_hour 切分的逻辑自然日 YYYY-MM-DD。"""
    return config.iso_to_logical_date(ts)


def _estimate_chat_activity_by_day(days_set: set[str], since_utc_iso: str, until_utc_iso: str | None = None) -> tuple[dict[str, int], dict[str, dict[str, dict[str, Any]]]]:
    """Active Session Windowing（借鉴 ActivityWatch AFK 窗口思想）：
    按本地自然日与会话分组扫描消息时间戳；相邻消息间隔 <=10min 累加真实耗时，>10min 按单轮 2min 封顶防挂机虚高。
    返回 (day -> chat_minutes, day -> {session_id -> {minutes, message_count, first_ts, last_ts}})。
    """
    if until_utc_iso:
        rows = db.q(
            "SELECT session_id, role, created FROM messages "
            "WHERE COALESCE(hidden, 0)=0 AND role IN ('user', 'assistant') AND created >= ? AND created <= ? "
            "ORDER BY created",
            (since_utc_iso, until_utc_iso),
        )
    else:
        rows = db.q(
            "SELECT session_id, role, created FROM messages "
            "WHERE COALESCE(hidden, 0)=0 AND role IN ('user', 'assistant') AND created >= ? "
            "ORDER BY created",
            (since_utc_iso,),
        )
    buckets: dict[str, dict[str, list[datetime]]] = {}
    for r in rows:
        dt = _parse_local_dt(r.get("created"))
        if dt is None:
            continue
        ld = config.logical_today(dt).isoformat()
        if ld not in days_set:
            continue
        sid = str(r.get("session_id") or "")
        if not sid:
            continue
        buckets.setdefault(ld, {}).setdefault(sid, []).append(dt)

    day_mins: dict[str, int] = {d: 0 for d in days_set}
    day_sess: dict[str, dict[str, dict[str, Any]]] = {d: {} for d in days_set}
    for d, smap in buckets.items():
        total_f = 0.0
        for sid, dts in smap.items():
            dts.sort()
            if len(dts) == 1:
                sm = 1.0
            else:
                sm = 0.0
                for prev, cur in zip(dts, dts[1:]):
                    gap = max(0.0, (cur - prev).total_seconds() / 60.0)
                    if gap <= CHAT_ACTIVE_GAP_MIN:
                        sm += gap
                    else:
                        sm += CHAT_SINGLE_TURN_MIN
                # 至少有一问一答交互时给一个合理阅读/思考下限（1.5 分钟），避免秒回模型记为 0 分钟
                sm = max(1.5, sm)
            sm_int = max(1, int(round(sm)))
            total_f += sm
            day_sess[d][sid] = {
                "session_id": sid,
                "minutes": sm_int,
                "message_count": len(dts),
                "first_ts": dts[0].isoformat(timespec="seconds"),
                "last_ts": dts[-1].isoformat(timespec="seconds"),
            }
        day_mins[d] = int(round(total_f)) if total_f > 0 else 0
    return day_mins, day_sess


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


def estimate_day_study_minutes(d: str | None = None) -> dict[str, int]:
    """估算指定本地自然日的真实学习分钟数（对话活跃窗口 + 做题/复习 + 计划已勾项 + 当日非私密笔记）。"""
    day_str = _check_date(d)
    d_obj = _date.fromisoformat(day_str)
    since_iso = fsrs._iso(datetime.combine(d_obj - timedelta(days=1), time(0, 0, 0), tzinfo=timezone.utc))
    until_iso = fsrs._iso(datetime.combine(d_obj + timedelta(days=2), time(0, 0, 0), tzinfo=timezone.utc))
    chat_map, _ = _estimate_chat_activity_by_day({day_str}, since_iso, until_iso)
    chat_m = int(chat_map.get(day_str, 0))

    raw_att = db.q("SELECT created FROM attempts WHERE created >= ? AND created <= ?", (since_iso, until_iso))
    n_att = sum(1 for a in raw_att if _iso_to_local_date(a.get("created")) == day_str)
    raw_rev = db.q("SELECT created FROM review_logs WHERE created >= ? AND created <= ?", (since_iso, until_iso))
    n_rev = sum(1 for r in raw_rev if _iso_to_local_date(r.get("created")) == day_str)
    act_m = max(1, int(math.ceil(n_att * MIN_PER_PRACTICE + n_rev * MIN_PER_REVIEW))) if (n_att or n_rev) else 0

    row = db.q1("SELECT payload FROM plans WHERE date=?", (day_str,))
    plan_obj = config.loads(row["payload"], None) if row else None
    plan_m = int(((plan_obj or {}).get("progress") or {}).get("minutes_done") or 0)
    total_m = max(plan_m, chat_m + act_m)
    if total_m == 0:
        # 与 calendar_month / day_ledger 统一口径：当日有非私密笔记写作/编辑时计 5 分钟有效学习
        try:
            for nr in db.q("SELECT path, updated FROM notes WHERE updated >= ? AND updated <= ?", (since_iso, until_iso)):
                p = str(nr.get("path") or "")
                if not p or _is_isolated_note_path(p):
                    continue
                if _iso_to_local_date(nr.get("updated")) == day_str:
                    total_m = 5
                    break
        except Exception:  # noqa: BLE001
            log.debug("Failed to scan notes for daily study minutes fallback", exc_info=True)
    return {
        "minutes": total_m,
        "chat_minutes": chat_m,
        "activity_minutes": act_m,
        "plan_minutes": plan_m,
    }


# ================================================================ 目标
def _goal_out(r: dict | None) -> dict | None:
    if r is None:
        return None
    r["concepts"] = config.loads(r.get("concepts"), []) or []
    r["active"] = bool(r.get("active"))
    r["days_remaining"] = days_remaining_to(r.get("target_date"))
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


def _invalidate_today_plan() -> None:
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
        _invalidate_today_plan()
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
        _invalidate_today_plan()
        return get_goal(existing["id"])  # type: ignore[return-value]
    row = {"id": db.new_id(), "active": 1, "created": db.now(), **fields}
    db.insert("goals", row)
    _invalidate_today_plan()
    return get_goal(row["id"])  # type: ignore[return-value]


def get_goal(goal_id: str) -> dict | None:
    return _goal_out(db.q1("SELECT * FROM goals WHERE id=?", (goal_id,)))


def list_goals(active_only: bool = False) -> list[dict]:
    dedupe_active_goals()
    sql = "SELECT * FROM goals" + (" WHERE active=1" if active_only else "") + " ORDER BY created"
    return [_goal_out(r) for r in db.q(sql)]  # type: ignore[misc]


def update_goal(goal_id: str, fields: dict) -> dict:
    if not get_goal(goal_id):
        raise NotFound("ERR_LEARN_GOAL_NOT_FOUND", params={"goal_id": goal_id})
    if not isinstance(fields, dict):
        raise DomainValueError("ERR_LEARN_FIELDS_NOT_OBJECT")
    db.update("goals", "id", goal_id, _goal_fields({k: v for k, v in fields.items() if k != "id"}))
    _invalidate_today_plan()
    return get_goal(goal_id)  # type: ignore[return-value]


def delete_goal(goal_id: str) -> None:
    if not get_goal(goal_id):
        raise NotFound("ERR_LEARN_GOAL_NOT_FOUND", params={"goal_id": goal_id})
    db.exec("DELETE FROM goals WHERE id=?", (goal_id,))
    _invalidate_today_plan()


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


def list_parking(done: bool = False) -> list[dict]:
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
    """根据学段、专业或目标名称，生成克制的 3 步原子起步入口（不一次性铺一地教材章节，随聊天与笔记按需生长）。"""
    from ..graph import curator

    matched = curator.atomic_decomposition_for_topic(f"{title} {major}", stage)
    if matched:
        dom_subj, atomic_steps = matched
        subj = (major or dom_subj or title or "核心主线")[:16]
        return subj, atomic_steps[:3]
    subj = (major or title or stage or "核心主线")[:16]
    clean_title = (title or major or "核心主题").strip()[:24]
    return subj, [
        {
            "name": clean_title,
            "summary": f"围绕「{clean_title}」的具体学习起点（开始聊天或打 #Tag 后将按实际内容自动长出原子路径）。",
        },
    ]


def _end_of_day_utc(d: str) -> datetime:
    _, end_utc = config.logical_day_bounds_utc(d)
    return end_utc - timedelta(seconds=1)


def _resolve(ref: str) -> dict | None:
    return _gcall("get_concept", ref) or _gcall("find_concept", ref)


def _new_concepts() -> list[dict]:
    """待学新概念：优先活跃目标的学习路径（含尚未入图的真实目标主题），其次 learning / new 状态的概念。"""
    seen: set[str] = set()
    seen_names: set[str] = set()
    out: list[dict] = []

    def _push(c: dict | None) -> None:
        if not c:
            return
        cid = str(c.get("id") or c.get("name") or "").strip()
        cname = str(c.get("name") or cid).strip()
        if not cid or cid in seen or cname.lower() in seen_names:
            return
        if c.get("status") == "mastered" or float(c.get("mastery") or 0) >= 0.8 or c.get("kind", "concept") == "idea":
            return
        seen.add(cid)
        seen_names.add(cname.lower())
        out.append(c)

    active_goals = list_goals(active_only=True)
    for g in reversed(active_goals):
        added_for_goal = 0
        for ref in g.get("concepts") or []:
            target = _resolve(ref)
            if target:
                for cid in _gcall("learning_path", target["id"], default=[]) or []:
                    _push(_gcall("get_concept", cid))
                _push(target)
                added_for_goal += 1
            elif str(ref).strip():
                ref_name = str(ref).strip()
                _push({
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
                    _push(existing)
                else:
                    _push({
                        "id": item["name"],
                        "name": item["name"],
                        "summary": f"目标 {g['title']} 拆解：{item['summary']}",
                        "status": "new",
                        "mastery": 0.0,
                    })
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


def _clean_topic_label(raw: str | None) -> str:
    txt = re.sub(r"^(?:学习新概念|前置补漏|学习|补短板|巩固|复习|跨科)\s*[·：:]\s*", "", str(raw or "")).strip()
    return _concise_concept_label(txt)[:40].strip()


def _related_concepts_for_focus(main_c: dict | None) -> list[dict]:
    """基于真实知识图谱邻域与同篇笔记章节收集与当前焦点直接相关的未掌握概念（0 LLM 调用）。"""
    if not main_c or not main_c.get("id"):
        return []
    cid = str(main_c["id"])
    seen: set[str] = {cid}
    out: list[dict] = []

    def _add(cand: dict | None) -> None:
        if not cand or not cand.get("id"):
            return
        cand_id = str(cand["id"])
        if cand_id in seen or (cand.get("kind") or "concept") == "idea":
            return
        if _is_isolated_note_path(cand.get("note_path")):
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

    # 2) 1 跳出向 extend / apply / part 关联概念
    try:
        links = db.q(
            "SELECT src, dst, type FROM concept_links "
            "WHERE (src=? OR dst=?) AND type IN ('extend', 'apply', 'part') AND valid_to IS NULL LIMIT 8",
            (cid, cid),
        )
        for lk in links:
            other_id = str(lk["dst"] if str(lk["src"]) == cid else lk["src"])
            if other_id and other_id not in seen:
                _add(_gcall("get_concept", other_id))
    except Exception:  # noqa: BLE001
        log.debug("Failed to query 1-hop related concepts for focus %s", cid, exc_info=True)
    return out[:2]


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

    # 优先取最新活跃目标的明确目标概念（倒查其 1–2 跳薄弱前置）
    for g in reversed(list_goals(active_only=True)):
        for ref in g.get("concepts") or []:
            hit = _resolve(str(ref))
            if hit and hit.get("status") != "mastered":
                return hit

    cands = _new_concepts()
    for c in cands:
        if c.get("id") and _resolve(c["id"]):
            return _resolve(c["id"])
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

    # 逆向 1–2 跳 BFS（src 是前置，dst 是下游目标）
    visited: set[str] = {anchor["id"]}
    frontier: list[tuple[dict, int]] = [(anchor, 0)]
    raw_prereqs: list[tuple[dict, int, str]] = []
    while frontier:
        cur_node, depth = frontier.pop(0)
        if depth >= max(1, min(3, int(max_hops))):
            continue
        links = db.q(
            "SELECT src, dst, reason FROM concept_links WHERE dst=? AND type='prereq' AND valid_to IS NULL",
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
            raw_prereqs.append((src_c, depth + 1, str(cur_node.get("name") or "")))
            frontier.append((src_c, depth + 1))

    all_nodes_for_ret = [anchor, *[x[0] for x in raw_prereqs]]
    ret_map = _concept_retrievability_map(all_nodes_for_ret)
    wrong_set = _concept_wrong_set()

    nodes_out: list[dict[str, Any]] = []
    for pc, hop, parent_name in raw_prereqs:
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
        "red_nodes": [n for n in nodes_out if n["zone"] == "red"],
        "yellow_nodes": [n for n in nodes_out if n["zone"] == "yellow"],
        "green_nodes": [n for n in nodes_out if n["zone"] == "green"],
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


def build_learning_path_detail(target_id: str) -> dict[str, Any] | None:
    """为任意指定在学知识点构建不限长度的真实学习路径（零硬截断、零伪造连边）：
    - `nodes`：沿 `prereq / extend` 反向拓扑排出的完整前置序列 + 目标节点本身；
    - `edges`：严格来自 `concept_links` 的真实有效有向边（前端仅依真实边绘制箭头）；
    - `next_steps`：从目标节点出发 1 跳下游可解锁进阶节点；
    - `diagnostics`：针对该锚点的 1–3 跳红/黄/绿前置体检结果。
    """
    anchor = _resolve(target_id)
    if not anchor:
        return None
    aid = str(anchor["id"])
    path_ids: list[str] = _gcall("learning_path", aid, default=[aid]) or [aid]
    if aid not in path_ids:
        path_ids.append(aid)

    path_concepts = [c for cid in path_ids if (c := _gcall("get_concept", cid))]
    if not path_concepts:
        path_concepts = [anchor]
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
            "subject": str(c.get("subject") or ""),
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
        if nc.get("status") == "mastered" or float(nc.get("mastery") or 0.0) >= 0.8:
            continue
        seen_next.add(nid)
        next_steps.append({
            "id": nid,
            "name": _concise_concept_label(nc.get("name") or ""),
            "full_name": str(nc.get("name") or ""),
            "subject": str(nc.get("subject") or ""),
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
    coarse_ids = [n["id"] for n in nodes_out if n.get("is_coarse")]
    return {
        "anchor": anchor_payload,
        "nodes": nodes_out,
        "edges": edges_out,
        "next_steps": next_steps,
        "related_lessons": related_lessons,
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


def list_learning_path_tracks(limit: int = 16) -> dict[str, Any]:
    """列出克制、聚焦真实聊天与在学内容的可切换学习路径入口：
    1) 优先仅展示真实在学/聊过/写过笔记/有行为记录的原子概念（不再把一堆未碰过的目标骨架全摊成一排）；
    2) 同一条前置链上已有下游终点在学时，折叠其纯前置上游节点（它们已完整呈现在终点路径图里，不重复占 Tab）；
    3) 无逻辑关系时按「最近在学 + 掌握度较高但未满（收口优先）」排序，同时附带近期真实对话列表供一键按聊天定制路径。
    """
    from ..graph import curator

    mainline_anchor = _resolve_today_anchor()
    mainline_id = str(mainline_anchor["id"]) if mainline_anchor else ""
    note_counts = _concept_note_count_map()
    last_act = _last_activity_ts_map()
    engaged_ids = _real_engaged_concept_ids()
    recent_chats = _recent_study_sessions(limit=6)
    chat_concept_map: dict[str, dict[str, Any]] = {}
    for rc in recent_chats:
        if rc.get("concept_id") and rc["concept_id"] not in chat_concept_map:
            chat_concept_map[rc["concept_id"]] = rc

    all_concepts = _gcall("list_concepts", default=[]) or []
    by_id = {str(c["id"]): c for c in all_concepts if c.get("id")}

    # 统计每个概念是否存在前置边（has_prereqs）及有向边集合
    prereq_in: dict[str, int] = {}
    for lk in db.q("SELECT dst FROM concept_links WHERE type IN ('prereq', 'extend') AND valid_to IS NULL"):
        if lk.get("dst"):
            d_id = str(lk["dst"])
            prereq_in[d_id] = prereq_in.get(d_id, 0) + 1

    goal_ids: set[str] = set()
    goal_entry_ids: list[str] = []
    for gl in reversed(list_goals(active_only=True)):
        for ref in gl.get("concepts") or []:
            hit = _resolve(str(ref))
            if hit and hit.get("kind") != "idea" and hit.get("status") != "mastered" and float(hit.get("mastery") or 0.0) < 0.8:
                cid = str(hit["id"])
                goal_ids.add(cid)
                if cid not in goal_entry_ids:
                    goal_entry_ids.append(cid)

    # 1) 先收集「真实在学 / 聊过 / 写过 Tag 笔记 / 手标过」的高信号概念（绝不把几十个未动过的预设/目标占位堆满屏幕）
    active_cand_ids: set[str] = set()
    for c in all_concepts:
        if c.get("kind") == "idea":
            continue
        cid = str(c["id"])
        m = float(c.get("mastery") or 0.0)
        st = str(c.get("status") or "new")
        if st == "mastered" or m >= 0.8:
            continue
        origin = str(c.get("source_origin") or "")
        if origin in ("kb_catalog", "tag_group") and st == "new" and m <= 0.0:
            continue
        nc = note_counts.get(cid, 1 if c.get("note_path") else 0)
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

    # 预先计算每条候选的完整路径，用于「同链上游折叠去重」：
    # 若节点 A 是另一条在学候选 B 的前置祖先，且 A 只是低进度前置（并非独立更高掌握度的收口项），折叠进 B 避免重复占 Tab
    path_cache: dict[str, list[str]] = {}
    for cid in cand_ids:
        path_cache[cid] = _gcall("learning_path", cid, default=[cid]) or [cid]

    covered_as_upstream: set[str] = set()
    for cid, pids in path_cache.items():
        if len(pids) <= 1:
            continue
        c_end = by_id.get(cid)
        if not c_end:
            continue
        end_m = float(c_end.get("mastery") or 0.0)
        for anc_id in pids[:-1]:
            if anc_id in cand_ids and anc_id != cid:
                anc_c = by_id.get(anc_id)
                if not anc_c:
                    continue
                anc_m = float(anc_c.get("mastery") or 0.0)
                anc_has_notes = note_counts.get(anc_id, 1 if anc_c.get("note_path") else 0) > 0
                # 仅折叠没有更高独立掌握度、且不是近期直接对话焦点的上游节点
                if anc_m <= end_m and not anc_has_notes and anc_id not in chat_concept_map:
                    covered_as_upstream.add(anc_id)

    final_cand_ids = cand_ids - covered_as_upstream
    if not final_cand_ids:
        final_cand_ids = cand_ids

    tracks: list[dict[str, Any]] = []
    for cid in final_cand_ids:
        c = by_id.get(cid)
        if not c:
            continue
        m = round(float(c.get("mastery") or 0.0), 3)
        st = str(c.get("status") or "new")
        nc = note_counts.get(cid, 1 if c.get("note_path") else 0)
        chat_info = chat_concept_map.get(cid)
        is_engaged = (cid in engaged_ids) or bool(chat_info) or (nc > 0) or (m > 0.0)
        is_active_study = is_engaged or st in ("learning", "review")
        act_ts = (chat_info["updated"] if chat_info else "") or last_act.get(cid) or str(c.get("updated") or c.get("created") or "")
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
        tracks.append({
            "id": cid,
            "name": _concise_concept_label(c.get("name") or ""),
            "full_name": str(c.get("name") or ""),
            "subject": str(c.get("subject") or ""),
            "status": st,
            "mastery": m,
            "updated": act_ts,
            "note_count": nc,
            "path_length": len(path_ids),
            "has_prereqs": len(path_ids) > 1 or prereq_in.get(cid, 0) > 0,
            "is_coarse": coarse_flag,
            "is_mainline": cid == mainline_id,
            "is_goal": cid in goal_ids,
            "source_tag": source_tag,
            "session_id": chat_info["id"] if chat_info else "",
            "session_title": chat_info["title"] if chat_info else "",
            "_active": is_active_study,
            "_engaged": is_engaged,
            "_coarse_placeholder": bool(coarse_flag and nc == 0 and m <= 0.15),
        })

    # 排序规则（真实聊过/在学优先 + 无逻辑关系时收口优先 + 原子知识点优先于未动过的宽泛章节占位）：
    tracks.sort(key=lambda t: t["name"])
    tracks.sort(key=lambda t: t["updated"], reverse=True)
    tracks.sort(key=lambda t: t["mastery"] if t["mastery"] < 0.8 else -1.0, reverse=True)
    tracks.sort(key=lambda t: 0 if t["_coarse_placeholder"] else 1, reverse=True)
    tracks.sort(key=lambda t: 1 if t["_engaged"] else 0, reverse=True)
    tracks.sort(key=lambda t: 1 if t["_active"] else 0, reverse=True)
    tracks.sort(key=lambda t: 1 if (t["is_mainline"] and t["_engaged"] and not t["_coarse_placeholder"]) else 0, reverse=True)

    total_tracks = len(tracks)
    tracks = tracks[: max(1, min(30, int(limit)))]
    for t in tracks:
        t.pop("_active", None)
        t.pop("_engaged", None)
        t.pop("_coarse_placeholder", None)

    active_id = tracks[0]["id"] if tracks else ""
    active_path = build_learning_path_detail(active_id) if active_id else None
    return {
        "tracks": tracks,
        "total_tracks": total_tracks,
        "recent_sessions": recent_chats,
        "active_id": active_id,
        "active_path": active_path,
    }


def _build_plan(d: str) -> dict:
    total = _daily_minutes()
    end = _end_of_day_utc(d)
    blocks: list[dict] = []
    remaining = float(total)
    candidates = _new_concepts()
    auto_prereq_ids: set[str] = set()

    # 0) 红区前置薄弱阈值自动插队（每天最多 MAX_AUTO_PREREQ=2 项，每项 8–10 分钟，防刷屏）
    if _has_plan_sources() and remaining >= 8:
        diag = prereq_diagnostics(plan_blocks=[])
        anchor_name = (diag.get("anchor") or {}).get("name") or ""
        for pn in (diag.get("red_nodes") or [])[:MAX_AUTO_PREREQ]:
            if remaining < 8:
                break
            m = int(min(MIN_PER_PREREQ, max(8, remaining)))
            blocks.append({
                "kind": "prereq",
                "title": f"前置补漏：{pn['name']}",
                "detail": (f"学「{anchor_name}」前建议先补 · " if anchor_name else "前置薄弱预警 · ") + pn["reason"],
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

    # 1) FSRS 到期复习（非错题卡）
    review_cards = [c for c in fsrs.due_cards(now=end, limit=500) if c["kind"] != "question"]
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

    # 3) 新概念（跳过已在第 0 步自动插入前置补漏的同概念，避免重复）
    new_candidates = [c for c in candidates if str(c.get("id") or "") not in auto_prereq_ids]
    practice_pool = _practice_questions(candidates[:5], 15) if remaining >= 5 else []
    new_budget = remaining * (0.65 if practice_pool else 1.0)
    n_new = min(MAX_NEW_PER_DAY, len(new_candidates), int(new_budget // MIN_PER_NEW))
    if n_new == 0 and new_candidates and new_budget >= 10:
        n_new = 1
    for c in new_candidates[:n_new]:
        m = int(min(MIN_PER_NEW, remaining))
        blocks.append({
            "kind": "new",
            "title": f"学习新概念：{c.get('name')}",
            "detail": (c.get("summary") or "按学习路径推进：先讲解，再小测")[:120],
            "minutes": m,
            "refs": [c["id"]],
            "concept_id": c.get("id"),
            "concept_name": c.get("name"),
            "mastery": round(float(c.get("mastery") or 0.0), 3),
            "concept_status": c.get("status") or "new",
        })
        remaining -= m

    # 4) 练习（仅在存在真实可练题目时编排；单块上限 <= min(45, 40% 日预算)，按每题约 2 分钟估算，杜绝 400+ 分钟异常块）
    if remaining >= 5 and practice_pool:
        practice_cap = min(45, max(10, int(round(total * 0.4))))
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
    return plan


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
    detail_prefix = f"学「{_concise_concept_label(anchor_name)}」前先补 · " if anchor_name else "前置补漏 · "
    new_blk = {
        "kind": "prereq",
        "title": f"前置补漏：{_concise_concept_label(cname)}",
        "detail": f"{detail_prefix}掌握度 {int(round(mastery * 100))}%",
        "minutes": MIN_PER_PREREQ,
        "refs": [cid],
        "concept_id": cid,
        "concept_name": cname,
        "mastery": mastery,
        "retrievability": r_val,
        "zone": "red" if mastery < PREREQ_RED_MASTERY else "yellow",
        "auto_inserted": bool(auto),
        "concept_status": (c or {}).get("status") or "review",
        "done": False,
        "in_progress": False,
    }
    plan.setdefault("blocks", []).insert(0, new_blk)
    plan["empty"] = False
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
    done_blocks = [dict(b) for b in (old.get("blocks") or []) if b.get("done")]
    done_titles = {str(b.get("title") or "").strip().lower() for b in done_blocks}
    done_cids = {
        str(b.get("concept_id") or (b.get("refs") or [""])[0] or "").strip()
        for b in done_blocks
        if b.get("concept_id") or b.get("refs")
    }
    done_kinds = {str(b.get("kind") or "") for b in done_blocks}
    done_minutes = sum(int(b.get("minutes") or 0) for b in done_blocks)
    remaining = max(float(MIN_PER_NEW), float(total - done_minutes))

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

    # 0) 围绕新主线焦点做 1–2 跳前置体检，红区薄弱前置优先插队（<=2 项）
    if focus_c and remaining >= 8:
        diag = prereq_diagnostics(anchor_ref=focus_c["id"], plan_blocks=[])
        anchor_name = (diag.get("anchor") or {}).get("name") or topic
        for pn in (diag.get("red_nodes") or [])[:MAX_AUTO_PREREQ]:
            if remaining < 8:
                break
            pid = str(pn["id"])
            if pid in done_cids or f"前置补漏：{pn['name']}".lower() in done_titles:
                continue
            m = int(min(MIN_PER_PREREQ, max(8, remaining)))
            new_blocks.append({
                "kind": "prereq",
                "title": f"前置补漏：{pn['name']}",
                "detail": (f"学「{anchor_name}」前建议先补 · " if anchor_name else "前置薄弱预警 · ") + pn["reason"],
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

    # 1) FSRS 到期复习（若今日尚未打卡完成 review 块且有到期卡）
    review_cards = [c for c in fsrs.due_cards(now=end, limit=500) if c["kind"] != "question"]
    if review_cards and "review" not in done_kinds and remaining >= MIN_PER_NEW + 4:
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
    if wrong_due and "wrong" not in done_kinds and remaining >= MIN_PER_NEW + 5:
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

    # 3) 新主线焦点块 + 同主题图谱邻域未掌握延伸块（彻底替换旧专业未完成块）
    focus_concepts: list[dict[str, Any]] = []
    if topic and (not focus_cid or focus_cid not in auto_prereq_ids) and f"学习新概念：{topic}".lower() not in done_titles:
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
    for rc in related:
        if remaining < 10 or added_rel >= 2:
            break
        rc_id = str(rc.get("id") or "")
        rc_name = _clean_topic_label(rc.get("name") or "")
        if not rc_name or rc_id in auto_prereq_ids or rc_id in done_cids or rc_id == focus_cid:
            continue
        if f"学习新概念：{rc_name}".lower() in done_titles:
            continue
        m = int(min(MIN_PER_NEW, remaining))
        new_blocks.append({
            "kind": "new",
            "title": f"学习新概念：{rc_name}",
            "detail": (rc.get("summary") or f"围绕「{topic}」的同主题延伸节点")[:120],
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

    merged_blocks = [*done_blocks, *new_blocks]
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
            diag = prereq_diagnostics(anchor_ref=anchor_ref, plan_blocks=plan.get("blocks") or [])
            anchor_nm = (diag.get("anchor") or {}).get("name") or clean_topic
            existing_cids = {str(b.get("concept_id") or (b.get("refs") or [""])[0] or "") for b in (plan.get("blocks") or [])}
            for rn in diag.get("red_nodes") or []:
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
        return {"ok": True, "action": act, "summary": f"已将前置补漏「{tgt}」插入今日计划首位。", "plan": updated}

    if act == "add_parking":
        if not tgt:
            raise DomainValueError("ERR_LEARN_PLAN_TARGET_REQUIRED", params={"action": act})
        add_parking(tgt, reason or "来自今日计划暂存", session_id)
        _hydrate_plan_metrics(plan)
        _save_plan(plan)
        return {"ok": True, "action": act, "summary": f"已将「{tgt}」放入今日计划底部的稍后查抽屉。", "plan": plan}

    if act == "set_budget":
        if minutes is None:
            raise DomainValueError("ERR_LEARN_PLAN_MINUTES_REQUIRED")
        clamped = max(15, min(240, int(minutes)))
        plan["total_minutes"] = clamped
        plan["budget_override"] = True
        # 若总预算缩减，按优先级裁剪尾部未完成块并将被挤出的块挪入顺延抽屉
        kept: list[dict] = []
        deferred = list(plan.get("deferred_blocks") or [])
        used = 0
        for b in blocks:
            bm = max(5, int(b.get("minutes") or MIN_PER_NEW))
            if b.get("done") or not kept or used + bm <= clamped:
                kept.append(b)
                used += bm
            else:
                deferred.append(b)
        plan["blocks"] = kept
        plan["deferred_blocks"] = deferred[:6]
        _hydrate_plan_metrics(plan)
        _save_plan(plan)
        return {"ok": True, "action": act, "summary": f"已将今日学习预算调整为 {clamped} 分钟。", "plan": plan}

    if act == "prioritize":
        if not tgt:
            raise DomainValueError("ERR_LEARN_PLAN_TARGET_REQUIRED", params={"action": act})
        found_idx = -1
        for i, b in enumerate(blocks):
            bt = str(b.get("title") or "").lower()
            cn = str(b.get("concept_name") or "").lower()
            if low_tgt in bt or (cn and (low_tgt in cn or cn in low_tgt)):
                found_idx = i
                break
        if found_idx >= 0:
            blk = blocks.pop(found_idx)
            blocks.insert(0, blk)
            msg = f"已将「{blk.get('title')}」置顶到今日计划首位。"
        else:
            c = _resolve(tgt)
            m = max(10, min(30, int(minutes or MIN_PER_NEW)))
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
            }
            blocks.insert(0, new_blk)
            plan["empty"] = False
            msg = f"已将「{tgt}」新增并置顶到今日计划首位。"
        plan["blocks"] = blocks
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
            return {"ok": False, "action": act, "summary": f"今日计划中未找到与「{tgt}」匹配的任务。", "plan": plan}
        removed = blocks.pop(found_idx)
        deferred = list(plan.get("deferred_blocks") or [])
        deferred.insert(0, removed)
        plan["blocks"] = blocks
        plan["deferred_blocks"] = deferred[:6]
        _hydrate_plan_metrics(plan)
        _save_plan(plan)
        return {"ok": True, "action": act, "summary": f"已将「{removed.get('title')}」顺延至今日计划底部抽屉。", "plan": plan}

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
        return {"ok": False, "action": act, "summary": f"抽屉中未找到「{tgt}」。", "plan": plan}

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
        return {"ok": True, "action": act, "summary": f"已清除顺延项「{tgt}」。", "plan": plan}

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
        or db.q1("SELECT 1 FROM concepts WHERE COALESCE(status, 'new') != 'mastered' AND COALESCE(kind, 'concept') != 'idea' LIMIT 1")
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


# ================================================================ 推荐
def _name_of(x: Any) -> tuple[str | None, str]:
    """insights 中的 a/b 可能是 id、名称或概念 dict，统一为 (id, 名称)。"""
    if isinstance(x, dict):
        return x.get("id"), str(x.get("name") or x.get("id") or "")
    if isinstance(x, str):
        c = _gcall("get_concept", x)
        return (c["id"], c.get("name", x)) if c else (None, x)
    return None, str(x)


def _concise_concept_label(raw: str) -> str:
    s = str(raw or "").strip().replace("「", "").replace("」", "")
    # 若标题很长且末尾带有冗长括号枚举（如 STM32 核心外设机制（GPIO·EXTI·NVIC·I2C·SPI）），精简括号枚举以保持界面清爽
    if len(s) > 16:
        s = re.sub(r"\s*[（(][^）)]{8,}[）)]\s*$", "", s).strip()
    return s


def recommendations() -> list[dict]:
    """推荐：100% 源自真实概念图谱邻域与 FSRS 遗忘曲线（空库返回空列表，零写死模板）：
    - 前置补漏（gap）：在学/待复习概念的未掌握或记忆衰减前置
    - 到期复习（review）：FSRS 到期非错题记忆卡
    - 纵向延伸（extension）：基于已学/在学概念的 1 跳图谱延伸邻域
    - 跨学科关联（insight）：基于真实跨科边/语义桥接的异学科同构
    - 暂存待学（parking）：学习者主动暂存条目
    """
    out: list[dict] = []
    seen: set[str] = set()
    seen_titles: set[str] = set()

    def _clean(raw: Any) -> str:
        return str(raw or "").replace("「", "").replace("」", "").strip()

    def _emit(item: dict) -> None:
        item["title"] = _clean(item.get("title"))
        item["detail"] = _clean(item.get("detail"))
        tk = re.sub(r"\s+", "", item["title"]).lower()
        if not tk or tk in seen_titles:
            return
        seen_titles.add(tk)
        out.append(item)

    # 1) 前置补漏（严格来自真实 concept_links prereq 边 + 批量 C++17 FSRS 遗忘曲线，零 N+1 查询）
    active_c = (
        (_gcall("list_concepts", status="learning", default=[]) or [])[:20]
        + (_gcall("list_concepts", status="review", default=[]) or [])[:10]
    )
    prereq_pairs: list[tuple[dict, dict]] = []
    prereq_nodes_by_id: dict[str, dict] = {}
    for c in active_c:
        for nb in _gcall("neighbors", c["id"], types=["prereq"], hops=1, default=[]) or []:
            pc, link = nb.get("concept") or {}, nb.get("link") or {}
            if link.get("dst") not in (None, c["id"]) or pc.get("id") == c["id"]:
                continue
            pid = str(pc.get("id") or "")
            if not pid or pid in seen or _is_isolated_note_path(pc.get("note_path")):
                continue
            seen.add(pid)
            prereq_nodes_by_id[pid] = pc
            prereq_pairs.append((c, pc))
    ret_map = _concept_retrievability_map(list(prereq_nodes_by_id.values())) if prereq_nodes_by_id else {}
    for c, pc in prereq_pairs:
        pid = str(pc["id"])
        m_val = float(pc.get("mastery") or 0)
        r_val = float(ret_map.get(pid, 1.0))
        if m_val >= 0.6 and not (m_val > 0 and r_val < 0.65):
            continue
        _emit({
            "kind": "gap",
            "kind_label": "补短板",
            "title": f"补短板：{_concise_concept_label(pc.get('name'))}",
            "detail": f"{_concise_concept_label(c.get('name'))} 的前置基础 · 当前掌握 {m_val:.0%}",
            "refs": [pid, c["id"]],
        })

    # 2) 到期复习（严格来自真实 FSRS 到期非错题记忆卡；先拉足量再过滤 kind!='question' 防止错题卡饿死闪卡推荐）
    due_flash = [c for c in fsrs.due_cards(limit=80) if c.get("kind") != "question"][:4]
    for card in due_flash:
        front = truncate_math_safe(card.get("front") or card.get("ref_id") or "", 36)
        if not front:
            continue
        ret_pct = int(round(float(card.get("retrievability") or 0.0) * 100))
        detail = f"遗忘曲线到期提醒 · 当前保持率 {ret_pct}%" if int(card.get("reps") or 0) > 0 else "新建复习卡 · 待首次回忆检验"
        _emit({
            "kind": "review",
            "kind_label": "到期复习",
            "title": front,
            "detail": detail,
            "refs": [card["id"]],
        })

    # 3) 纵向延伸（严格来自真实概念图谱 1 跳 extend/apply/prereq 邻域）
    for ext in vertical_extensions(limit=3):
        _emit({
            "kind": "extension",
            "kind_label": "纵向延伸",
            "title": ext.get("target_concept") or "",
            "detail": ext.get("cut_in_reason") or "",
            "refs": [x for x in (ext.get("target_id"), ext.get("anchor_id")) if x],
        })

    # 4) 跨学科关联（优先真实异学科 cross_insights，回退 graph.insights）
    cross_items = cross_insights(limit=3)
    if cross_items:
        for ci in cross_items:
            _emit({
                "kind": "insight",
                "kind_label": "跨学科关联",
                "title": ci.get("title") or "",
                "detail": ci.get("bridge_insight") or "",
                "refs": [x for x in (ci.get("anchor_id"), ci.get("target_id")) if x],
            })
    else:
        for ins in (_gcall("insights", limit=3, default=[]) or [])[:3]:
            if not isinstance(ins, dict):
                continue
            aid, an = _name_of(ins.get("a"))
            bid, bn = _name_of(ins.get("b"))
            short_a = _concise_concept_label(an)
            short_b = _concise_concept_label(bn)
            _emit({
                "kind": "insight",
                "kind_label": "跨学科关联",
                "title": f"{short_a} ↔ {short_b}",
                "detail": ins.get("reason") or "",
                "refs": [x for x in (aid, bid) if x],
            })

    # 5) 暂存待学（学习者主动放入停车场）
    for p in list_parking(False)[:5]:
        _emit({
            "kind": "parking",
            "kind_label": "暂存待学",
            "title": _concise_concept_label(p["name"]),
            "detail": p.get("reason") or "暂存进阶概念，基础稳固后展开",
            "refs": [p["id"]],
        })
    return out


# ================================================================ 跨学科（横向）& 延伸切入（纵向）
_DISCIPLINE_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"傅里叶|微积分|极限|导数|积分|级数|泰勒|拉普拉斯|微分方程|线性代数|特征值|矩阵|正交|概率|贝叶斯", re.I), "高等工程数学"),
    (re.compile(r"线性规划|\bLP\b|\bMIP\b|整数规划|最优化|数学建模|网络优化|网络流|蒙特卡洛|层次分析", re.I), "运筹与建模"),
    (re.compile(r"STM32|GPIO|EXTI|NVIC|SPI|I2C|UART|DMA|寄存器|volatile|嵌入式|外设|中断优先级|FreeRTOS|单片机", re.I), "嵌入式系统"),
    (re.compile(r"卡诺图|布尔代数|德摩根|触发器|锁存器|状态机|\bFSM\b|Moore|Mealy|组合逻辑|时序约束|建立时间|竞争.?冒险|格雷码|数字电路", re.I), "数字逻辑电路"),
    (re.compile(r"\bTCP\b|\bUDP\b|\bHTTP\b|\bIP\b|拥塞控制|可靠传输|滑动窗口|三次握手|路由协议|OSPF|计算机网络", re.I), "计算机网络"),
    (re.compile(r"B\+?\s*树|复合索引|最左前缀|\bSQL\b|MVCC|WAL|事务\s*ACID|崩溃恢复|数据库", re.I), "数据库系统"),
    (re.compile(r"虚拟内存|多级页表|缺页|Belady|进程调度|互斥同步|死锁|信号量|操作系统", re.I), "操作系统"),
    (re.compile(r"Dijkstra|迪杰斯特拉|Kruskal|Prim|AOV|拓扑排序|最短路|\bBFS\b|\bDFS\b|图的遍历|邻接表|邻接矩阵|二叉树|红黑树|二分查找|动态规划|贪心|分治", re.I), "算法与图论"),
    (re.compile(r"离散数学|二元关系|命题逻辑|谓词|群论|等价关系|偏序|布尔格", re.I), "离散数学"),
    (re.compile(r"vptr|vtable|虚函数|多态|封装|继承|SOLID|面向对象|RAII|智能指针|asyncio|协程|生成器|装饰器|指针内存", re.I), "编程语言机理"),
    (re.compile(r"日语|英语|英文|法语|德语|西班牙语|韩语|外语|假名|五段动词|一段动词|て形|助词|时态|虚拟语气|从句|词汇|语法|雅思|托福|JLPT|N[1-5]\b|英文写作", re.I), "外语学习"),
    (re.compile(r"物理|力学|电磁|麦克斯韦|热力学|光学|量子|相对论|牛顿|拉格朗日|哈密顿", re.I), "物理"),
    (re.compile(r"有机化学|无机化学|物理化学|化学反应|分子轨道|电化学|化学键|酸碱平衡", re.I), "化学"),
    (re.compile(r"生物学|细胞|基因|DNA|RNA|蛋白质|代谢|免疫|神经科学|解剖|生理", re.I), "生物与医学"),
    (re.compile(r"经济学|宏观经济|微观经济|供需|边际效用|博弈论|金融|会计|资产定价|货币政策", re.I), "经管与金融"),
)


_NON_DISCIPLINE_SUBJ_RE = re.compile(
    r"^(?:我的笔记|未分类|默认|通用|杂项|草稿|笔记|学习笔记|会话|其他|核心主线)$|讲义|合集|知识库|会话文件|教材库",
    re.I,
)
_DISCIPLINE_FAMILY: dict[str, str] = {
    "数学": "math",
    "高等数学": "math",
    "高等工程数学": "math",
    "线性代数": "math",
    "概率论": "math",
    "离散数学": "math",
    "运筹与建模": "math",
    "物理": "physics",
    "化学": "chem",
    "生物与医学": "bio",
    "经管与金融": "econ",
    "外语": "lang",
    "外语学习": "lang",
    "日语": "lang",
    "英语": "lang",
    "计算机": "cs",
    "计算机科学": "cs",
    "算法与图论": "cs",
    "操作系统": "cs",
    "计算机网络": "cs",
    "数据库系统": "cs",
    "编程语言机理": "cs",
    "数字逻辑电路": "ee",
    "嵌入式系统": "ee",
    "电子": "ee",
    "自动化": "control",
}


def _discipline_family(domain: str) -> str:
    d = str(domain or "").strip()
    if d in _DISCIPLINE_FAMILY:
        return _DISCIPLINE_FAMILY[d]
    if any(k in d for k in ("数学", "代数", "微积分", "泛函", "几何", "概率", "统计")):
        return "math"
    if any(k in d for k in ("物理", "力学", "电磁", "热力学")):
        return "physics"
    if any(k in d for k in ("外语", "日语", "英语", "法语", "德语", "韩语", "语言", "词汇", "语法")):
        return "lang"
    if any(k in d for k in ("化学", "分子", "反应")):
        return "chem"
    if any(k in d for k in ("生物", "医学", "细胞", "基因")):
        return "bio"
    if any(k in d for k in ("经济", "金融", "会计", "管理")):
        return "econ"
    if any(k in d for k in ("嵌入", "电路", "电子", "硬件", "芯片", "单片机")):
        return "ee"
    if any(k in d for k in ("计算机", "算法", "编程", "系统", "网络", "数据库", "软件")):
        return "cs"
    return d.lower()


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


def cross_insights(limit: int = 4) -> list[dict[str, Any]]:
    """横向跨学科观察（100% 确定性两步过滤 + 诚实性护栏）：
    1) 强制真正异学科大类且非同名/包含关系，过滤「我的笔记」等非学科容器；
    2) 优先采用已有 cross/similar 边，其次采用嵌入向量余弦黄金区间 [0.55, 0.85]；
    3) 诚实性护栏：只有存在真实学习互动证据的概念才写「你已学过」，否则如实写「图谱关联概念（尚未实学）」；
    4) 无满足条件的真实跨学科关联时返回空列表（前端优雅折叠，绝不硬凑）。
    """
    raw = db.q(
        "SELECT id, name, subject, summary, status, mastery, kind, embedding "
        "FROM concepts WHERE COALESCE(kind, 'concept') != 'idea'"
    )
    if len(raw) < 2:
        return []
    engaged_ids = _real_engaged_concept_ids()
    by_id: dict[str, dict[str, Any]] = {}
    for r in raw:
        dom = _infer_discipline(r.get("name") or "", r.get("subject") or "")
        by_id[r["id"]] = {
            **r,
            "domain": dom,
            "family": _discipline_family(dom),
            "mastery": float(r.get("mastery") or 0.0),
            "engaged": str(r["id"]) in engaged_ids,
        }

    def _is_known(c: dict[str, Any]) -> bool:
        return bool(c.get("engaged")) or c.get("status") in ("mastered", "learning", "review") or c.get("mastery", 0.0) >= 0.15

    def _same_or_similar_name(na: str, nb: str) -> bool:
        a = re.sub(r"[\s·\-_：:（）()]+", "", str(na or "")).lower()
        b = re.sub(r"[\s·\-_：:（）()]+", "", str(nb or "")).lower()
        if not a or not b:
            return True
        return a == b or (len(a) >= 2 and a in b) or (len(b) >= 2 and b in a)

    out: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    seen_names: set[tuple[str, str]] = set()

    def _push(ca: dict[str, Any], cb: dict[str, Any], reason: str, score: float, bridge_tag: str) -> None:
        if not ca["domain"] or not cb["domain"] or ca["domain"] == cb["domain"]:
            return
        # 同大类不跨学科（如 数学 vs 高等工程数学），但允许显式跨细分硬件/软件桥接（如 数字逻辑电路 ↔ 嵌入式系统）
        if ca["family"] == cb["family"] and not (
            {ca["domain"], cb["domain"]} == {"数字逻辑电路", "嵌入式系统"}
        ):
            return
        if _same_or_similar_name(ca.get("name") or "", cb.get("name") or ""):
            return
        if not (_is_known(ca) or _is_known(cb)):
            return
        # 优先让有真实互动记录 / 掌握度更高的作为锚点 A
        if (1 if cb["engaged"] else 0, cb["mastery"]) > (1 if ca["engaged"] else 0, ca["mastery"]):
            ca, cb = cb, ca
        pkey = tuple(sorted((ca["id"], cb["id"])))
        nkey = tuple(sorted((str(ca["name"]).strip().lower(), str(cb["name"]).strip().lower())))
        if pkey in seen_pairs or nkey in seen_names:
            return
        seen_pairs.add(pkey)
        seen_names.add(nkey)
        an = _concise_concept_label(ca["name"])
        bn = _concise_concept_label(cb["name"])
        clean_r = str(reason or "").strip() or f"{ca['domain']}与{cb['domain']}底层模型结构相通，可相互迁移理解"
        if ca["engaged"]:
            step_txt = f"你已学过 {an}（{ca['domain']} · 掌握 {int(round(ca['mastery'] * 100))}%）"
            prompt_txt = f"请从我已经学过的「{an}」（{ca['domain']}）的直觉出发，帮我串讲它和「{bn}」（{cb['domain']}）在底层原理上的共性与迁移点。"
        else:
            step_txt = f"图谱跨科关联 · {ca['domain']} × {cb['domain']}（尚未实学）"
            prompt_txt = f"请把「{an}」（{ca['domain']}）和「{bn}」（{cb['domain']}）放在一起对比，用直觉讲透它们底层相通的原理。"
        out.append({
            "id": f"cross:{pkey[0]}:{pkey[1]}",
            "anchor_id": ca["id"],
            "anchor_known": an,
            "anchor_engaged": bool(ca["engaged"]),
            "target_id": cb["id"],
            "target_concept": bn,
            "domain_a": ca["domain"],
            "domain_b": cb["domain"],
            "bridge_tag": bridge_tag,
            "score": round(float(score), 3),
            "title": f"{an} ↔ {bn}",
            "step_known": step_txt,
            "bridge_insight": clean_r,
            "entry_prompt": prompt_txt,
        })

    # 1) 优先显式 cross / similar 跨学科边
    links = db.q(
        "SELECT src, dst, type, reason, confidence FROM concept_links "
        "WHERE type IN ('cross', 'similar') AND valid_to IS NULL ORDER BY confidence DESC"
    )
    for lk in links:
        ca = by_id.get(lk.get("src") or "")
        cb = by_id.get(lk.get("dst") or "")
        if ca and cb:
            _push(ca, cb, lk.get("reason") or "", float(lk.get("confidence") or 0.78), "跨学科同构")
            if len(out) >= limit:
                return out

    # 2) 向量黄金区间 [0.55, 0.85] 跨学科桥接（调用 C++17 batch_cosine）
    vec_nodes = [c for c in by_id.values() if c.get("embedding") is not None and c["domain"]]
    if len(vec_nodes) >= 2:
        vecs = [from_blob(c["embedding"]) for c in vec_nodes]
        dim = len(vecs[0])
        aligned = [(c, v) for c, v in zip(vec_nodes, vecs) if len(v) == dim]
        if len(aligned) >= 2:
            mat = np.stack([v for _, v in aligned])
            cand_pairs: list[tuple[float, dict[str, Any], dict[str, Any]]] = []
            for i, (ca, va) in enumerate(aligned):
                if not _is_known(ca):
                    continue
                sims = accel.batch_cosine(mat, va)
                for j, sim in enumerate(sims):
                    if j <= i:
                        continue
                    cb = aligned[j][0]
                    if cb["domain"] == ca["domain"]:
                        continue
                    s_val = float(sim)
                    if 0.55 <= s_val <= 0.85:
                        cand_pairs.append((s_val, ca, cb))
            cand_pairs.sort(key=lambda x: -x[0])
            for s_val, ca, cb in cand_pairs:
                _push(
                    ca,
                    cb,
                    f"{ca['domain']} × {cb['domain']} 语义结构跨科呼应，可用「{_concise_concept_label(ca['name'])}」类比理解「{_concise_concept_label(cb['name'])}」",
                    s_val,
                    "跨科迁移",
                )
                if len(out) >= limit:
                    break
    return out[:limit]


def vertical_extensions(limit: int = 6) -> list[dict[str, Any]]:
    """纵向延伸切入专题（ZPD 1 跳外沿 · 确定性算法）：
    从用户已掌握/在学概念出发，沿 extend / apply / 出向 prereq 寻找 1 跳下游延伸专题，
    强制携带旧知锚点 anchor_concept、切入理由 cut_in_reason 与搭桥指令 entry_prompt。
    """
    today_plan = daily_plan()
    in_plan_ids = {
        str(b.get("concept_id") or (b.get("refs") or [""])[0] or "")
        for b in (today_plan.get("blocks") or [])
    }
    raw = db.q(
        "SELECT id, name, subject, summary, status, mastery, kind, importance "
        "FROM concepts WHERE COALESCE(kind, 'concept') != 'idea'"
    )
    by_id = {r["id"]: r for r in raw}
    anchors = [
        r for r in raw
        if (r.get("status") in ("mastered", "learning", "review") or float(r.get("mastery") or 0) >= 0.15)
    ]
    engaged_ids = _real_engaged_concept_ids()
    # 优先以当下实时主线（未锁定且已实时改道）作为延伸学科焦距，其次取最新活跃目标，绝不被旧预设专业绑死
    ml = today_plan.get("mainline") or {}
    focus_fam = ""
    if ml.get("source") == "activity" and not today_plan.get("pinned"):
        ml_blob = f"{ml.get('subject') or ''} {ml.get('topic') or ''}".strip()
        if ml_blob:
            focus_fam = _discipline_family(_infer_discipline(ml_blob, ml.get("subject") or ""))
    if not focus_fam:
        active_gs = list(reversed(list_goals(active_only=True)))
        goal_blob = " ".join(
            str(g.get("title") or "") + " " + " ".join(str(x) for x in (g.get("concepts") or []))
            for g in active_gs[:1]
        ).lower()
        focus_fam = _discipline_family(_infer_discipline(goal_blob, goal_blob)) if goal_blob.strip() else ""

    def _anchor_rank(c: dict[str, Any]) -> tuple[int, int, float, float]:
        dom = _infer_discipline(c.get("name") or "", c.get("subject") or "")
        fam = _discipline_family(dom)
        eng_rank = 0 if str(c["id"]) in engaged_ids else 1
        focus_hit = 0 if (focus_fam and fam == focus_fam) else 1
        return (eng_rank, focus_hit, -float(c.get("mastery") or 0), -float(c.get("importance") or 0))

    anchors.sort(key=_anchor_rank)

    primary_out: list[dict[str, Any]] = []
    secondary_out: list[dict[str, Any]] = []
    seen_targets: set[str] = set()
    rel_labels = {"extend": "进阶延伸", "apply": "实战应用", "prereq": "下游解锁"}

    for anc in anchors[:32]:
        anc_engaged = str(anc["id"]) in engaged_ids
        links = db.q(
            "SELECT src, dst, type, reason FROM concept_links "
            "WHERE src=? AND type IN ('extend', 'apply', 'prereq') AND valid_to IS NULL",
            (anc["id"],),
        )
        for lk in links:
            tid = str(lk.get("dst") or "")
            if not tid or tid in seen_targets or tid == anc["id"]:
                continue
            tc = by_id.get(tid)
            if not tc or tc.get("status") == "mastered" or float(tc.get("mastery") or 0) >= 0.8:
                continue
            seen_targets.add(tid)
            anc_name = _concise_concept_label(anc.get("name") or "")
            tgt_name = _concise_concept_label(tc.get("name") or "")
            rel = str(lk.get("type") or "extend")
            reason_txt = str(lk.get("reason") or "").strip() or (tc.get("summary") or f"在「{anc_name}」基础上进一步展开")
            raw_sub = str(tc.get("subject") or "").strip()
            subj = (raw_sub if (raw_sub and not _NON_DISCIPLINE_SUBJ_RE.search(raw_sub) and len(raw_sub) <= 10) else "") or _infer_discipline(tc.get("name") or "", raw_sub) or "延伸专题"
            if anc_engaged:
                cut_reason = f"承接你已学的「{anc_name}」· {reason_txt[:72]}"
                entry_p = f"请从我已经学过的「{anc_name}」出发搭桥，带我循序切入「{tgt_name}」，讲清它解决了什么新问题以及两者怎么衔接。"
            else:
                cut_reason = f"关联前置「{anc_name}」· {reason_txt[:72]}"
                entry_p = f"请先简短铺垫「{anc_name}」，再带我循序切入「{tgt_name}」，讲清它解决了什么新问题。"
            item = {
                "id": f"ext:{tid}",
                "anchor_id": anc["id"],
                "anchor_concept": anc_name,
                "anchor_engaged": anc_engaged,
                "target_id": tid,
                "target_concept": tgt_name,
                "subject": subj,
                "_family": _discipline_family(subj),
                "relation": rel,
                "relation_label": rel_labels.get(rel, "延伸专题"),
                "mastery": round(float(tc.get("mastery") or 0.0), 3),
                "status": tc.get("status") or "new",
                "in_today_plan": tid in in_plan_ids,
                "cut_in_reason": cut_reason,
                "entry_prompt": entry_p,
            }
            if tid not in in_plan_ids:
                primary_out.append(item)
            else:
                secondary_out.append(item)

    # 学科多样性重排：同一学科大类在单次展示中最多占 2 条（若全库仅单学科则自然放行）
    all_cands = primary_out + secondary_out
    diverse: list[dict[str, Any]] = []
    fam_count: dict[str, int] = {}
    overflow: list[dict[str, Any]] = []
    for it in all_cands:
        fam = it.get("_family") or "other"
        if fam_count.get(fam, 0) < 2:
            fam_count[fam] = fam_count.get(fam, 0) + 1
            diverse.append(it)
        else:
            overflow.append(it)
    # 仅在全库本来就不足 limit 条时才用 overflow 补齐（但不让单一非目标学科独占 4 格）
    result = diverse[:limit]
    if len(result) < limit and len(fam_count) <= 1:
        result = (diverse + overflow)[:limit]
    for r in result:
        r.pop("_family", None)
    return result


# ================================================================ 时光日历 & 当日学习账单
def calendar_month(month: str | None = None) -> dict[str, Any]:
    """整月热力日历聚合接口（GET /api/learn/calendar?month=YYYY-MM）。"""
    today = config.logical_today()
    if month and re.match(r"^\d{4}-\d{2}$", str(month).strip()):
        y, m = int(month[:4]), int(month[5:7])
        if not 1 <= m <= 12:
            raise DomainValueError("ERR_LEARN_MONTH_INVALID")
    else:
        y, m = today.year, today.month
    _, days_in_month = _calendar.monthrange(y, m)
    day_list = [f"{y:04d}-{m:02d}-{d:02d}" for d in range(1, days_in_month + 1)]
    days_set = set(day_list)

    first_day = _date(y, m, 1)
    last_day = _date(y, m, days_in_month)
    since_iso = fsrs._iso(datetime.combine(first_day - timedelta(days=1), time(0, 0, 0), tzinfo=timezone.utc))
    until_iso = fsrs._iso(datetime.combine(last_day + timedelta(days=2), time(0, 0, 0), tzinfo=timezone.utc))

    chat_mins, day_sess = _estimate_chat_activity_by_day(days_set, since_iso, until_iso)

    att_cnt: dict[str, int] = {d: 0 for d in day_list}
    for r in db.q("SELECT created FROM attempts WHERE created >= ? AND created <= ?", (since_iso, until_iso)):
        ld = _iso_to_local_date(r.get("created"))
        if ld in days_set:
            att_cnt[ld] += 1

    rev_cnt: dict[str, int] = {d: 0 for d in day_list}
    for r in db.q("SELECT created FROM review_logs WHERE created >= ? AND created <= ?", (since_iso, until_iso)):
        ld = _iso_to_local_date(r.get("created"))
        if ld in days_set:
            rev_cnt[ld] += 1

    note_cnt: dict[str, int] = {d: 0 for d in day_list}
    for r in db.q("SELECT path, updated FROM notes WHERE updated >= ? AND updated <= ?", (since_iso, until_iso)):
        p = str(r.get("path") or "")
        if "_memory" in p or p.startswith("_private"):
            continue
        ld = _iso_to_local_date(r.get("updated"))
        if ld in days_set:
            note_cnt[ld] += 1

    plan_rows = db.q("SELECT date, payload FROM plans WHERE date >= ? AND date <= ?", (day_list[0], day_list[-1]))
    plan_mins: dict[str, int] = {}
    for pr in plan_rows:
        pobj = config.loads(pr.get("payload"), {}) or {}
        plan_mins[pr["date"]] = int((pobj.get("progress") or {}).get("minutes_done") or 0)

    days_out: list[dict[str, Any]] = []
    total_month_mins = 0
    active_days = 0
    for d in day_list:
        cm = int(chat_mins.get(d, 0))
        a_n = att_cnt[d]
        r_n = rev_cnt[d]
        n_n = note_cnt[d]
        s_n = len(day_sess.get(d) or {})
        am = max(1, int(math.ceil(a_n * MIN_PER_PRACTICE + r_n * MIN_PER_REVIEW))) if (a_n or r_n) else 0
        pm = int(plan_mins.get(d, 0))
        mins = max(pm, cm + am)
        if mins == 0 and n_n > 0:
            mins = 5
        level = 0 if mins <= 0 else (1 if mins < 15 else (2 if mins < 35 else (3 if mins < 60 else 4)))
        total_month_mins += mins
        if mins > 0:
            active_days += 1
        days_out.append({
            "date": d,
            "minutes": mins,
            "chat_minutes": cm,
            "activity_minutes": am,
            "level": level,
            "counts": {"sessions": s_n, "reviews": r_n, "attempts": a_n, "notes": n_n},
        })

    return {
        "month": f"{y:04d}-{m:02d}",
        "year": y,
        "month_num": m,
        "total_minutes": total_month_mins,
        "active_days": active_days,
        "days": days_out,
    }


def day_ledger(date_str: str) -> dict[str, Any]:
    """单日学习账单详情（GET /api/learn/day/{YYYY-MM-DD}），供日历下方原地展开并支持跳回现场。"""
    d = _check_date(date_str)
    d_obj = _date.fromisoformat(d)
    since_iso = fsrs._iso(datetime.combine(d_obj - timedelta(days=1), time(0, 0, 0), tzinfo=timezone.utc))
    until_iso = fsrs._iso(datetime.combine(d_obj + timedelta(days=2), time(0, 0, 0), tzinfo=timezone.utc))

    chat_map, day_sess = _estimate_chat_activity_by_day({d}, since_iso, until_iso)
    chat_m = int(chat_map.get(d, 0))
    sess_meta_map = day_sess.get(d) or {}

    # 1) 当日对话列表
    sessions_out: list[dict[str, Any]] = []
    if sess_meta_map:
        sids = list(sess_meta_map.keys())
        ph = ",".join("?" for _ in sids)
        srows = db.q(f"SELECT id, title, topic, mode, updated FROM sessions WHERE id IN ({ph})", tuple(sids))
        s_by_id = {r["id"]: r for r in srows}
        for sid, info in sorted(sess_meta_map.items(), key=lambda kv: kv[1].get("last_ts", ""), reverse=True):
            sr = s_by_id.get(sid) or {}
            sessions_out.append({
                "id": sid,
                "title": sr.get("title") or sr.get("topic") or "学习对话",
                "topic": sr.get("topic") or "",
                "mode": sr.get("mode") or "chat",
                "minutes": int(info.get("minutes") or 1),
                "message_count": int(info.get("message_count") or 0),
            })

    # 2) 当日复习闪卡
    rev_rows = db.q(
        "SELECT l.card_id, l.rating, l.created, c.front, c.ref_id "
        "FROM review_logs l LEFT JOIN review_cards c ON c.id = l.card_id "
        "WHERE l.created >= ? AND l.created <= ? ORDER BY l.created DESC",
        (since_iso, until_iso),
    )
    day_revs = [r for r in rev_rows if _iso_to_local_date(r.get("created")) == d]
    rev_good = sum(1 for r in day_revs if int(r.get("rating") or 0) >= 3)
    rev_again = sum(1 for r in day_revs if int(r.get("rating") or 0) <= 1)

    # 3) 当日做题记录
    att_rows = db.q(
        "SELECT a.question_id, a.correct, a.cause, a.created, q.stem, q.concepts "
        "FROM attempts a LEFT JOIN questions q ON q.id = a.question_id "
        "WHERE a.created >= ? AND a.created <= ? ORDER BY a.created DESC",
        (since_iso, until_iso),
    )
    day_atts = [a for a in att_rows if _iso_to_local_date(a.get("created")) == d]
    att_ok = sum(1 for a in day_atts if a.get("correct"))
    att_items = [
        {
            "question_id": a.get("question_id") or "",
            "stem": truncate_math_safe(a.get("stem") or "练习题", 42),
            "correct": bool(a.get("correct")),
            "cause": a.get("cause") or "",
        }
        for a in day_atts[:10]
    ]

    # 4) 当日新建/更新笔记
    note_rows = db.q(
        "SELECT path, title, updated FROM notes WHERE updated >= ? AND updated <= ? ORDER BY updated DESC",
        (since_iso, until_iso),
    )
    day_notes = []
    for nr in note_rows:
        p = str(nr.get("path") or "")
        if "_memory" in p or p.startswith("_private"):
            continue
        if _iso_to_local_date(nr.get("updated")) == d:
            day_notes.append({"path": p, "title": nr.get("title") or p})

    # 5) 当日推进的概念（行为事件 + 概念更新）
    day_concepts: list[dict[str, Any]] = []
    seen_c: set[str] = set()
    try:
        ev_rows = db.q(
            "SELECT DISTINCT c.id, c.name, c.subject, c.mastery, c.status, e.created "
            "FROM concept_behavior_events e JOIN concepts c ON c.id = e.concept_id "
            "WHERE e.created >= ? AND e.created <= ? ORDER BY e.created DESC",
            (since_iso, until_iso),
        )
        for er in ev_rows:
            if _iso_to_local_date(er.get("created")) == d and er["id"] not in seen_c:
                seen_c.add(er["id"])
                day_concepts.append({
                    "id": er["id"],
                    "name": _concise_concept_label(er.get("name") or ""),
                    "subject": er.get("subject") or "",
                    "mastery": round(float(er.get("mastery") or 0.0), 3),
                    "status": er.get("status") or "learning",
                })
    except Exception:  # noqa: BLE001
        log.debug("Failed to load day concepts from concept_behavior_events for %s", d, exc_info=True)
    if len(day_concepts) < 6:
        c_rows = db.q(
            "SELECT id, name, subject, mastery, status, updated FROM concepts "
            "WHERE COALESCE(kind, 'concept') != 'idea' AND updated >= ? AND updated <= ? ORDER BY updated DESC",
            (since_iso, until_iso),
        )
        for cr in c_rows:
            if _iso_to_local_date(cr.get("updated")) == d and cr["id"] not in seen_c and float(cr.get("mastery") or 0) > 0:
                seen_c.add(cr["id"])
                day_concepts.append({
                    "id": cr["id"],
                    "name": _concise_concept_label(cr.get("name") or ""),
                    "subject": cr.get("subject") or "",
                    "mastery": round(float(cr.get("mastery") or 0.0), 3),
                    "status": cr.get("status") or "learning",
                })
                if len(day_concepts) >= 8:
                    break

    # 6) 当日计划完成度与总时长汇总
    prow = db.q1("SELECT payload FROM plans WHERE date=?", (d,))
    pobj = config.loads(prow["payload"], {}) if prow else {}
    prog = pobj.get("progress") or {}
    plan_m = int(prog.get("minutes_done") or 0)
    act_m = max(1, int(math.ceil(len(day_atts) * MIN_PER_PRACTICE + len(day_revs) * MIN_PER_REVIEW))) if (day_atts or day_revs) else 0
    total_m = max(plan_m, chat_m + act_m)
    if total_m == 0 and day_notes:
        total_m = 5

    return {
        "date": d,
        "minutes": total_m,
        "chat_minutes": chat_m,
        "activity_minutes": act_m,
        "plan_minutes": plan_m,
        "sessions": sessions_out[:8],
        "concepts": day_concepts[:8],
        "reviews": {
            "total": len(day_revs),
            "good": rev_good,
            "again": rev_again,
            "items": [
                {
                    "card_id": r.get("card_id") or "",
                    "front": truncate_math_safe(r.get("front") or r.get("ref_id") or "记忆卡", 36),
                    "rating": int(r.get("rating") or 0),
                }
                for r in day_revs[:8]
            ],
        },
        "attempts": {
            "total": len(day_atts),
            "correct": att_ok,
            "wrong": len(day_atts) - att_ok,
            "items": att_items,
        },
        "notes": day_notes[:8],
        "plan_summary": {
            "done": int(prog.get("done") or 0),
            "total": int(prog.get("total") or 0),
            "ratio": float(prog.get("ratio") or 0.0),
        },
        "is_empty": total_m == 0 and not sessions_out and not day_revs and not day_atts and not day_notes,
    }


# ================================================================ 周报
def weekly_report() -> dict:
    """最近 7 个自然日学习周报：标题区间、逐日明细与顶部汇总严格按同一本地逻辑自然日口径对齐（含真实对话时长）。"""
    today = config.logical_today()
    days = [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    days_set = set(days)
    since_day = days[0]
    until_day = days[-1]

    # 往前多取 1 天 UTC 下界，再按逻辑自然日精确过滤，杜绝跨时区丢数或表头与逐日不一致
    query_since_iso = fsrs._iso(config.logical_day_bounds_utc(today - timedelta(days=7))[0] - timedelta(days=1))
    raw_attempts = db.q("SELECT correct, cause, created FROM attempts WHERE created >= ?", (query_since_iso,))
    raw_reviews = db.q("SELECT rating, created FROM review_logs WHERE created >= ?", (query_since_iso,))
    chat_by_day, _ = _estimate_chat_activity_by_day(days_set, query_since_iso)

    attempts_by_day: dict[str, list[dict]] = {d: [] for d in days}
    for a in raw_attempts:
        ld = _iso_to_local_date(a.get("created"))
        if ld in days_set:
            attempts_by_day[ld].append(a)

    reviews_by_day: dict[str, list[dict]] = {d: [] for d in days}
    for r in raw_reviews:
        ld = _iso_to_local_date(r.get("created"))
        if ld in days_set:
            reviews_by_day[ld].append(r)

    daily = []
    causes: dict[str, int] = {}
    for d in days:
        day_att = attempts_by_day[d]
        day_rev = reviews_by_day[d]
        for a in day_att:
            if a.get("cause"):
                causes[a["cause"]] = causes.get(a["cause"], 0) + 1
        row = db.q1("SELECT payload FROM plans WHERE date=?", (d,))
        plan = config.loads(row["payload"], None) if row else None
        prog = (plan or {}).get("progress") or {}
        plan_minutes = int(prog.get("minutes_done") or 0)
        chat_minutes = int(chat_by_day.get(d, 0))
        # 只要当天有真实做题或记忆卡复习，按基础耗时估算有效学习分钟，避免出现「0 分钟却做了 2 题 / 复习 5 次」
        activity_minutes = (
            max(1, int(math.ceil(len(day_att) * MIN_PER_PRACTICE + len(day_rev) * MIN_PER_REVIEW)))
            if (day_att or day_rev)
            else 0
        )
        day_minutes = max(plan_minutes, chat_minutes + activity_minutes)
        daily.append({
            "date": d,
            "attempts": len(day_att),
            "correct": sum(1 for a in day_att if a["correct"]),
            "reviews": len(day_rev),
            "plan_ratio": prog.get("ratio", 0.0),
            "minutes": day_minutes,
            "chat_minutes": chat_minutes,
            "plan_minutes": plan_minutes,
            "activity_minutes": activity_minutes,
        })

    n_att = sum(d["attempts"] for d in daily)
    n_ok = sum(d["correct"] for d in daily)
    all_rev = [r for d in days for r in reviews_by_day[d]]
    n_rev = len(all_rev)

    wrong_active = db.q1("SELECT COUNT(*) AS n FROM wrong_book WHERE graduated=0")["n"]
    wrong_grad = db.q1("SELECT COUNT(*) AS n FROM wrong_book WHERE graduated=1")["n"]
    raw_wrong = db.q("SELECT last_wrong FROM wrong_book WHERE last_wrong >= ?", (query_since_iso,))
    wrong_new = sum(1 for w in raw_wrong if _iso_to_local_date(w.get("last_wrong")) in days_set)

    concepts = _gcall("list_concepts", default=None)
    if concepts is None:   # 知识网不可用时直接读表
        concepts = db.q("SELECT name, status, mastery, kind FROM concepts")
    status_count: dict[str, int] = {}
    learning_names: list[str] = []
    unmastered_names: list[str] = []
    for c in concepts:
        if (c.get("kind") or "concept") == "idea":
            continue
        st = c.get("status") or "new"
        status_count[st] = status_count.get(st, 0) + 1
        nm = str(c.get("name") or "").strip()
        if nm:
            if st == "learning" and len(learning_names) < 3:
                learning_names.append(nm)
            elif st != "mastered" and len(unmastered_names) < 3:
                unmastered_names.append(nm)
    focus_names = (learning_names or unmastered_names)[:2]
    focus_hint = f"（当前可优先巩固：{'、'.join(focus_names)}）" if focus_names else ""

    acc = round(n_ok / n_att, 3) if n_att else None
    total_mins = sum(d["minutes"] for d in daily)
    active_days = sum(1 for d in daily if d["minutes"] > 0)
    tips: list[str] = []
    if n_att == 0 and n_rev == 0:
        tips.append(f"近 7 天暂无做题与复习记录，建议从 10 分钟随堂小测或 3 张记忆卡开始建立节律{focus_hint}。")
    elif n_att == 0:
        tips.append(f"近 7 天完成了 {n_rev} 次记忆卡复习（累计 {total_mins} 分钟），但尚未提交习题；下周可补一组对应概念的变式题{focus_hint}。")
    elif n_att < 5:
        pct_txt = f"{round((acc or 0) * 100)}%"
        tips.append(f"近 7 天完成了 {n_att} 道练习题（正确率 {pct_txt}，活跃 {active_days} 天），题量偏少，建议围绕同一知识点再做 3~5 道变式题以确认是否真正掌握{focus_hint}。")
    elif acc is not None and acc < 0.6:
        pct_txt = f"{round(acc * 100)}%"
        tips.append(f"近 7 天做题 {n_att} 道、正确率 {pct_txt}，薄弱环节较多，建议放慢新概念节奏，先回看前置定义与错因{focus_hint}。")
    elif acc is not None and acc > 0.9:
        pct_txt = f"{round(acc * 100)}%"
        tips.append(
            f"近 7 天完成 {n_att} 道练习（正确率 {pct_txt}）、复习 {n_rev} 次（累计 {total_mins} 分钟，活跃 {active_days} 天），当前题型掌握稳健；下一步建议针对未掌握节点做综合应用题或费曼复述检验{focus_hint}。"
        )
    else:
        pct_txt = f"{round((acc or 0) * 100)}%"
        tips.append(f"近 7 天完成 {n_att} 道练习（正确率 {pct_txt}）、复习 {n_rev} 次（累计 {total_mins} 分钟），节奏平稳，可继续按计划推进{focus_hint}。")
    if causes:
        top = max(causes.items(), key=lambda x: x[1])[0]
        tips.append({"概念不清": "错因以概念不清为主：回到定义，用自己的话复述。",
                     "方法不会": "错因以方法不会为主：多看范例拆解，再做变式题。",
                     "计算失误": "错因以计算失误为主：放慢计算，养成检验习惯。",
                     "审题错误": "错因以审题错误为主：做题前圈出已知与所求。",
                     "粗心": "错因以粗心为主：做完回头检查符号与单位。"}.get(top, ""))
    if wrong_active > 0:
        tips.append(f"错题本还有 {wrong_active} 道没过关，跟着复习提醒再做几遍，连对 3 次就能消掉。")
    return {
        "since": since_day,
        "until": until_day,
        "attempts": n_att,
        "correct": n_ok,
        "accuracy": acc,
        "reviews": n_rev,
        "review_again": sum(1 for r in all_rev if r["rating"] == 1),
        "wrong": {"active": wrong_active, "graduated": wrong_grad, "new_this_week": wrong_new},
        "causes": causes,
        "daily": daily,
        "concepts": status_count,
        "minutes": total_mins,
        "suggestions": [t for t in tips if t],
    }


__all__ = [
    "create_goal", "get_goal", "list_goals", "update_goal", "delete_goal",
    "daily_plan", "complete_block", "mark_block_in_progress", "insert_prereq_block",
    "get_mainline_pin", "set_mainline_pin",
    "record_chat_activity", "adjust_plan", "prereq_diagnostics",
    "cross_insights", "vertical_extensions", "calendar_month", "day_ledger",
    "estimate_day_study_minutes", "days_remaining_to", "recommendations", "weekly_report",
    "add_parking", "list_parking", "done_parking",
]
