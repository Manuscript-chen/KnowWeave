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
        raise ValueError("日期格式应为 YYYY-MM-DD") from None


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


def estimate_day_study_minutes(d: str | None = None) -> dict[str, int]:
    """估算指定本地自然日的真实学习分钟数（对话活跃窗口 + 做题/复习 + 计划已勾项）。"""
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
            raise ValueError(f"未知目标字段: {k}")
        if k == "title":
            v = (v or "").strip()
            if not v:
                raise ValueError("目标标题不能为空")
            out[k] = v[:200]
        elif k == "target_date":
            out[k] = _check_date(v) if v else None
        elif k == "daily_minutes":
            if v is None:
                out[k] = None
            else:
                if isinstance(v, bool):
                    raise ValueError("daily_minutes 必须是整数")
                try:
                    m = int(v)
                except (TypeError, ValueError):
                    raise ValueError("daily_minutes 必须是整数") from None
                if not config.DAILY_MINUTES_MIN <= m <= config.DAILY_MINUTES_MAX:
                    raise ValueError(f"daily_minutes 应在 {config.DAILY_MINUTES_MIN}-{config.DAILY_MINUTES_MAX} 之间")
                out[k] = m
        elif k == "concepts":
            if v is None:
                v = []
            if not isinstance(v, list):
                raise ValueError("concepts 必须是列表")
            out[k] = config.dumps([str(x).strip() for x in v if str(x).strip()][:50])
        elif k == "active":
            out[k] = 1 if v else 0
    return out


def _invalidate_today_plan() -> None:
    """目标增删改后清理今日计划缓存，确保首页今日计划立刻反映真实目标。"""
    try:
        db.exec("DELETE FROM plans WHERE date=?", (config.logical_today().isoformat(),))
    except Exception:  # noqa: BLE001
        pass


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
        raise NotFound(f"目标不存在: {goal_id}")
    if not isinstance(fields, dict):
        raise ValueError("fields 必须是对象")
    db.update("goals", "id", goal_id, _goal_fields({k: v for k, v in fields.items() if k != "id"}))
    _invalidate_today_plan()
    return get_goal(goal_id)  # type: ignore[return-value]


def delete_goal(goal_id: str) -> None:
    if not get_goal(goal_id):
        raise NotFound(f"目标不存在: {goal_id}")
    db.exec("DELETE FROM goals WHERE id=?", (goal_id,))
    _invalidate_today_plan()


# ================================================================ 停车场
def add_parking(name: str, reason: str = "", session_id: str | None = None) -> dict:
    """把超纲 / 以后再学的内容放进停车场。"""
    name = (name or "").strip()
    if not name:
        raise ValueError("名称不能为空")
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
        raise NotFound(f"停车场条目不存在: {parking_id}")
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
    """根据学段、专业或目标名称，生成知识树预骨架节点（空节点待学）。"""
    text = f"{title} {major} {stage}".lower()
    if any(k in text for k in ("电子", "嵌入式", "数字电路", "单片机", "stm32", "自动化", "通信", "电气")):
        subj = (major or "电子与嵌入式")[:16]
        return subj, [
            {"name": "数字电路基础", "summary": "数制编码（Gray码）、逻辑门与组合/时序逻辑（SR锁存器）。"},
            {"name": "C语言与指针内存", "summary": "位运算、指针、结构体与寄存器映射基础。"},
            {"name": "数据结构与算法", "summary": "队列、栈、链表与邻接表图遍历（BFS/DFS）。"},
            {"name": "微控制器与外设", "summary": "GPIO、定时器、中断与 I2C/SPI/UART 通信。"},
        ]
    if any(k in text for k in ("计算机", "软件", "编程", "算法", "人工智能", "ai", "数据")):
        subj = (major or "计算机科学")[:16]
        return subj, [
            {"name": "离散数学基础", "summary": "集合、逻辑、图论与递推关系。"},
            {"name": "数据结构", "summary": "线性表、树、哈希表与邻接表图结构。"},
            {"name": "核心算法", "summary": "二分查找、BFS/DFS、动态规划与贪心。"},
            {"name": "计算机系统基础", "summary": "内存模型、进程线程与网络基础。"},
        ]
    if any(k in text for k in ("物理", "力学", "电磁")):
        subj = (major or "物理")[:16]
        return subj, [
            {"name": "运动学与牛顿定律", "summary": "质点运动描述与受力分析。"},
            {"name": "功、能与动量守恒", "summary": "守恒律在多体问题中的直接应用。"},
            {"name": "振动与波动", "summary": "简谐振动、波的干涉与傅里叶分解直觉。"},
        ]
    subj = (major or title or stage or "核心主线")[:16]
    clean_title = (title or major or "核心主题").strip()[:16]
    return subj, [
        {"name": f"{clean_title}基础概念", "summary": f"建立 {clean_title} 的核心术语与前置直觉。"},
        {"name": f"{clean_title}关键机制", "summary": f"理解 {clean_title} 的内在原理与典型推导。"},
        {"name": f"{clean_title}实战应用", "summary": f"通过典型例题与变式巩固 {clean_title}。"},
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
    for g in active_goals:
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
    for st in ("learning", "new"):
        rows = _gcall("list_concepts", status=st, default=[]) or []
        for c in sorted(rows, key=lambda c: (-float(c.get("importance") or 0), str(c.get("name")))):
            _push(c)
    return out


def _practice_questions(concepts: list[dict], limit: int) -> list[dict]:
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
        for q in exercises.list_questions(concept=c.get("name")):
            if q["id"] not in done_today and q["id"] not in wrong_ids and q["id"] not in ids:
                picked.append(q)
                ids.add(q["id"])
            if len(picked) >= limit:
                return picked
    if not picked:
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
        pass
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


def _resolve_today_anchor(plan_blocks: list[dict] | None = None, anchor_ref: str | None = None) -> dict | None:
    """确定今日学习路径与前置体检的动态锚点：
    1) 显式指定的 anchor_ref；
    2) 今日最新活跃会话命中的概念（meta.last_active_concept_id / topic / title）；
    3) 今日计划中进行中或首个新概念块；
    4) 最近活跃的 learning 概念或活跃目标概念。
    """
    if anchor_ref:
        hit = _resolve(anchor_ref)
        if hit:
            return hit

    today_str = config.logical_today().isoformat()
    try:
        srows = db.q(
            "SELECT id, title, topic, meta, updated FROM sessions WHERE archived=0 ORDER BY updated DESC LIMIT 12"
        )
        for sr in srows:
            if _iso_to_local_date(sr.get("updated")) != today_str:
                continue
            smeta = config.loads(sr.get("meta"), {}) or {}
            last_cid = smeta.get("last_active_concept_id")
            if last_cid:
                hit = _resolve(str(last_cid))
                if hit:
                    return hit
            for cand in (sr.get("topic"), sr.get("title")):
                txt = re.sub(r"^(?:学习|补短板|巩固|复习|跨科)\s*[·：:]\s*", "", str(cand or "")).strip()
                if txt:
                    hit = _resolve(txt)
                    if hit:
                        return hit
    except Exception:  # noqa: BLE001
        pass

    blocks = plan_blocks
    if blocks is None:
        row = db.q1("SELECT payload FROM plans WHERE date=?", (today_str,))
        if row:
            pobj = config.loads(row["payload"], {}) or {}
            blocks = pobj.get("blocks") or []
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

    # 优先取活跃目标的明确目标概念（倒查其 1–2 跳薄弱前置）
    for g in list_goals(active_only=True):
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
    plan = {
        "date": d,
        "total_minutes": total,
        "blocks": blocks,
        "actual_explore": [],
        "dismissed_rollover": [],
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
        pass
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
        pass

    plan_concept_needles: set[str] = set()
    for b in blocks:
        b.setdefault("done", False)
        b.setdefault("in_progress", False)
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
        elif b.get("kind") == "practice" and not b["done"]:
            refs = b.get("refs") or []
            if refs:
                try:
                    ph = ",".join("?" for _ in refs)
                    att_rows = db.q(f"SELECT question_id, created FROM attempts WHERE question_id IN ({ph})", tuple(refs))
                    done_today = {r["question_id"] for r in att_rows if _iso_to_local_date(r.get("created")) == today_str}
                    if done_today:
                        b["in_progress"] = True
                        if len(done_today) >= len(refs):
                            b["done"] = True
                except Exception:  # noqa: BLE001
                    pass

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

    plan["progress"] = _progress(blocks, today_minutes=plan["today_minutes"], actual_explore=plan["actual_explore"])
    plan["mastery_summary"] = _graph_mastery_summary()
    return plan


def _progress(blocks: list[dict], *, today_minutes: int = 0, actual_explore: list[dict] | None = None) -> dict:
    done = [b for b in blocks if b.get("done")]
    in_prog = [b for b in blocks if not b.get("done") and b.get("in_progress")]
    total_min = sum(int(b.get("minutes") or 0) for b in blocks)
    done_min = sum(int(b.get("minutes") or 0) for b in done)
    explore_min = sum(int(x.get("minutes") or 0) for x in (actual_explore or []))
    has_explore = bool(actual_explore)
    status = (
        "done"
        if blocks and len(done) == len(blocks)
        else ("in_progress" if (done or in_prog or has_explore) else "pending")
    )
    eff_done_min = max(done_min, int(today_minutes or 0))
    ratio = round(min(1.0, done_min / total_min), 3) if total_min else (1.0 if eff_done_min > 0 else 0.0)
    return {
        "done": len(done),
        "in_progress": len(in_prog),
        "total": len(blocks),
        "minutes_done": done_min,
        "minutes_total": total_min,
        "today_minutes": int(today_minutes or 0),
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
        raise ValueError("前置概念不能为空")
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


def record_chat_activity(
    session_id: str,
    topic: str = "",
    *,
    concept_ids: list[str] | None = None,
    concept_names: list[str] | None = None,
) -> dict[str, Any]:
    """零额外小模型聊天联动：对话每轮结束由纯函数调用。
    - 命中今日计划块则标为进行中；
    - 计划外主题记入今日实学 actual_explore；
    - 沿当前活跃概念逆向查 1–2 跳前置，若有红区前置未入计划且当日自动插队未满 2 项，自动插至首位。
    """
    d = config.logical_today().isoformat()
    plan = daily_plan(d)
    blocks = plan.get("blocks") or []
    clean_topic = re.sub(r"^(?:学习|补短板|巩固|复习|跨科)\s*[·：:]\s*", "", str(topic or "")).strip()
    cids = [str(x) for x in (concept_ids or []) if str(x).strip()]
    cnames = [str(x).strip() for x in (concept_names or []) if str(x).strip()]

    matched = False
    changed = False
    for b in blocks:
        if b.get("done"):
            continue
        b_refs = [str(x) for x in (b.get("refs") or [])]
        b_name = str(b.get("concept_name") or re.sub(r"^(?:学习新概念|前置补漏)[：:\s]*", "", str(b.get("title") or ""))).strip().lower()
        if any(cid in b_refs for cid in cids) or any(cn.lower() == b_name or (b_name and b_name in cn.lower()) for cn in ([clean_topic] + cnames) if cn):
            matched = True
            if not b.get("in_progress"):
                b["in_progress"] = True
                changed = True

    explore_added = False
    generic_re = re.compile(r"^(?:新对话|学习会话|导师会话|费曼会话|出题会话|精读会话|AI\s*对话|对话)$", re.I)
    if not matched and clean_topic and not generic_re.match(clean_topic):
        expl = list(plan.get("actual_explore") or [])
        low = clean_topic.lower()
        hit = next((x for x in expl if str(x.get("topic") or "").strip().lower() == low or str(x.get("session_id") or "") == session_id), None)
        if hit is None:
            expl.insert(0, {
                "topic": _concise_concept_label(clean_topic)[:28],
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

    # 红区前置阈值自动检查（受每日 MAX_AUTO_PREREQ 硬上限约束）
    auto_prereqs_added: list[str] = []
    anchor_ref = cids[0] if cids else (cnames[0] if cnames else clean_topic)
    if anchor_ref:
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

    if act == "insert_prereq":
        if not tgt:
            raise ValueError("insert_prereq 需要指定 target 概念名")
        updated = insert_prereq_block(tgt, anchor_name=reason, date=d, auto=False)
        return {"ok": True, "action": act, "summary": f"已将前置补漏「{tgt}」插入今日计划首位。", "plan": updated}

    if act == "add_parking":
        if not tgt:
            raise ValueError("add_parking 需要指定 target 内容")
        add_parking(tgt, reason or "来自今日计划暂存", session_id)
        _hydrate_plan_metrics(plan)
        _save_plan(plan)
        return {"ok": True, "action": act, "summary": f"已将「{tgt}」放入今日计划底部的稍后查抽屉。", "plan": plan}

    if act == "set_budget":
        if minutes is None:
            raise ValueError("set_budget 需要提供 minutes")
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
            raise ValueError("prioritize 需要指定 target 主题")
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
            raise ValueError("defer 需要指定 target 任务")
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
            raise ValueError("promote_drawer 需要指定 target")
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
            raise ValueError("dismiss_rollover 需要指定 target")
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

    raise ValueError(f"不支持的计划调整动作: {act}")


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
    """某天的学习计划（确定性编排，缓存到 plans 表）。

    - 全新空库不生成默认「起步导学/起步热身」占位任务，返回空 blocks 并附带 empty=True。
    - 若 plans 表中残存旧版占位计划缓存，自动清洗重算（空库返回空计划，有真实资料则返回真实计划）。
    - 若缓存为空计划但用户已新增目标/题库/概念/复习卡，自动刷新生成计划。
    """
    d = _check_date(date)
    row = db.q1("SELECT payload FROM plans WHERE date=?", (d,))
    old = config.loads(row["payload"], None) if row else None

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
        is_empty = len(old.get("blocks") or []) == 0
        old.setdefault("empty", is_empty)
        old.setdefault("is_placeholder", False)
        if is_empty and not old.get("empty_reason"):
            old["empty_reason"] = "还没有学习目标、笔记或题库，设定目标或导入资料后将自动编排今日计划"
        _hydrate_plan_metrics(old)
        return old

    plan = _build_plan(d)
    if old and (regenerate or should_refresh_stale) and not has_legacy_placeholder:
        done_keys = {(b["kind"], b["title"]) for b in old.get("blocks", []) if b.get("done")}
        prog_keys = {(b["kind"], b["title"]) for b in old.get("blocks", []) if b.get("in_progress")}
        for b in plan["blocks"]:
            if (b["kind"], b["title"]) in done_keys:
                b["done"] = True
            elif (b["kind"], b["title"]) in prog_keys:
                b["in_progress"] = True
        _hydrate_plan_metrics(plan)
    _save_plan(plan)
    return plan


def complete_block(date: str | None, index: int, done: bool = True) -> dict:
    """标记计划中的第 index 个任务块完成状态，返回更新后的计划。"""
    plan = daily_plan(date)
    try:
        index = int(index)
    except (TypeError, ValueError):
        raise ValueError("index 必须是整数") from None
    if not 0 <= index < len(plan["blocks"]):
        raise ValueError(f"index 越界（共 {len(plan['blocks'])} 个任务块）")
    plan["blocks"][index]["done"] = bool(done)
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
    """推荐：补短板（在学概念的未掌握前置）+ 跨学科关联（graph.insights）+ 稍后待学条目（自动去重并附中文类型标签）。"""
    out: list[dict] = []
    seen: set[str] = set()
    seen_titles: set[str] = set()

    def _emit(item: dict) -> None:
        tk = re.sub(r"\s+", "", str(item.get("title") or "")).lower()
        if not tk or tk in seen_titles:
            return
        seen_titles.add(tk)
        out.append(item)

    for c in (_gcall("list_concepts", status="learning", default=[]) or [])[:30]:
        for nb in _gcall("neighbors", c["id"], types=["prereq"], hops=1, default=[]) or []:
            pc, link = nb.get("concept") or {}, nb.get("link") or {}
            # 只要"指向当前概念"的前置边（src 是前置，dst 是当前概念）；缺方向信息时也接受
            if link.get("dst") not in (None, c["id"]) or pc.get("id") == c["id"]:
                continue
            if not pc.get("id") or float(pc.get("mastery") or 0) >= 0.6 or pc["id"] in seen:
                continue
            seen.add(pc["id"])
            _emit({
                "kind": "gap",
                "kind_label": "补短板",
                "title": f"补短板：{_concise_concept_label(pc.get('name'))}",
                "detail": f"{_concise_concept_label(c.get('name'))} 的前置基础 · 当前掌握 {float(pc.get('mastery') or 0):.0%}",
                "refs": [pc["id"], c["id"]],
            })
    for ins in (_gcall("insights", limit=3, default=[]) or [])[:3]:
        if not isinstance(ins, dict):
            continue
        aid, an = _name_of(ins.get("a"))
        bid, bn = _name_of(ins.get("b"))
        short_a = _concise_concept_label(an)
        short_b = _concise_concept_label(bn)
        clean_reason = str(ins.get("reason") or "").replace("「", "").replace("」", "")
        _emit({
            "kind": "insight",
            "kind_label": "跨学科关联",
            "title": f"{short_a} ↔ {short_b}",
            "detail": clean_reason,
            "refs": [x for x in (aid, bid) if x],
        })
    for p in list_parking(False)[:5]:
        _emit({
            "kind": "parking",
            "kind_label": "暂存待学",
            "title": _concise_concept_label(p["name"]),
            "detail": (p.get("reason") or "暂存进阶概念，基础稳固后展开").replace("「", "").replace("」", ""),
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
        pass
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
        pass
    try:
        a_rows = db.q("SELECT DISTINCT q.concepts FROM attempts a JOIN questions q ON q.id = a.question_id")
        for r in a_rows:
            for nm in (config.loads(r.get("concepts"), []) or []):
                hit = _resolve(str(nm))
                if hit:
                    engaged.add(str(hit["id"]))
    except Exception:  # noqa: BLE001
        pass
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
        pass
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
    # 活跃目标关键词，用于优先呈现与用户当前主线相关的学科延伸，并对单一学科限流防刷屏
    goal_blob = " ".join(
        str(g.get("title") or "") + " " + " ".join(str(x) for x in (g.get("concepts") or []))
        for g in list_goals(active_only=True)
    ).lower()
    goal_fam = _discipline_family(_infer_discipline(goal_blob, goal_blob)) if goal_blob.strip() else ""

    def _anchor_rank(c: dict[str, Any]) -> tuple[int, int, float, float]:
        dom = _infer_discipline(c.get("name") or "", c.get("subject") or "")
        fam = _discipline_family(dom)
        eng_rank = 0 if str(c["id"]) in engaged_ids else 1
        goal_hit = 0 if (goal_fam and fam == goal_fam) else 1
        return (eng_rank, goal_hit, -float(c.get("mastery") or 0), -float(c.get("importance") or 0))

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
            raise ValueError("月份应在 01-12 之间")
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
        pass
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
    "record_chat_activity", "adjust_plan", "prereq_diagnostics",
    "cross_insights", "vertical_extensions", "calendar_month", "day_ledger",
    "estimate_day_study_minutes", "days_remaining_to", "recommendations", "weekly_report",
    "add_parking", "list_parking", "done_parking",
]
