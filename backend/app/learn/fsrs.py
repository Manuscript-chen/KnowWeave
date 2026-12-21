"""FSRS-4.5 间隔重复调度（默认 17 参数，目标保持率 0.9）。

公式（FSRS-4.5）：
- 遗忘曲线          R(t, S) = (1 + FACTOR · t / S) ^ DECAY，DECAY = -0.5，FACTOR = 19/81
- 下次间隔          I(r, S) = S / FACTOR · (r ^ (1/DECAY) − 1)；r = 0.9 时 I = S
- 初始稳定度        S0(G) = w[G−1]
- 初始难度          D0(G) = w4 − (G − 3) · w5，截断到 [1, 10]
- 难度更新          D' = w7 · D0(3) + (1 − w7) · (D − w6 · (G − 3))，截断到 [1, 10]
- 回忆成功后稳定度  S'r = S · (1 + e^w8 · (11 − D) · S^(−w9) · (e^(w10·(1−R)) − 1) · hard · easy)
                    hard = w15（G=2），easy = w16（G=4）
- 遗忘后稳定度      S'f = w11 · D^(−w12) · ((S + 1)^w13 − 1) · e^(w14·(1−R))，并保证不超过遗忘前 S

状态：new → (Again) relearning/learning：10 分钟后重来；(Hard/Good/Easy) review：按天间隔。
同一状态下保证 Hard < Good < Easy 的间隔严格递增（与 py-fsrs 的处理一致）。
"""
from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np

from .. import accel, config, db
from ..errors import DomainValueError
from . import NotFound

log = logging.getLogger("kw.learn.fsrs")

# ---------------------------------------------------------------- 参数
W: tuple[float, ...] = (0.4872, 1.4003, 3.7145, 13.8206, 5.1618, 1.2298, 0.8975, 0.031, 1.6474,
                        0.1367, 1.0461, 2.1072, 0.0793, 0.3246, 1.587, 0.2272, 2.8755)
DECAY: float = -0.5
FACTOR: float = 0.9 ** (1 / DECAY) - 1          # = 19/81
DEFAULT_RETENTION: float = 0.9
MAX_INTERVAL_DAYS: int = 36500
AGAIN_MINUTES: int = 10                          # 评分 Again 后的重学间隔
RATINGS: dict[int, str] = {1: "again", 2: "hard", 3: "good", 4: "easy"}
STATES = ("new", "learning", "review", "relearning")


# ---------------------------------------------------------------- 时间工具
def _utc(dt: datetime | None) -> datetime:
    """统一为带时区的 UTC 时间；naive datetime 视为 UTC。"""
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso(dt: datetime) -> str:
    """与 db.now() 相同格式的 ISO 字符串（保证按字符串比较即按时间比较）。"""
    return _utc(dt).isoformat(timespec="seconds")


def _parse(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return _utc(datetime.fromisoformat(s))
    except ValueError:
        return None


# ---------------------------------------------------------------- 纯公式
def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def forgetting_curve(elapsed_days: float, stability: float) -> float:
    """经过 elapsed_days 天后的可提取概率 R。"""
    if stability <= 0:
        return 0.0
    return (1 + FACTOR * max(0.0, elapsed_days) / stability) ** DECAY


def init_stability(rating: int) -> float:
    return max(W[rating - 1], 0.1)


def init_difficulty(rating: int) -> float:
    return _clamp(W[4] - (rating - 3) * W[5], 1.0, 10.0)


def next_difficulty(d: float, rating: int) -> float:
    nd = d - W[6] * (rating - 3)
    return _clamp(W[7] * init_difficulty(3) + (1 - W[7]) * nd, 1.0, 10.0)


def next_recall_stability(d: float, s: float, r: float, rating: int) -> float:
    hard = W[15] if rating == 2 else 1.0
    easy = W[16] if rating == 4 else 1.0
    return s * (1 + math.exp(W[8]) * (11 - d) * s ** (-W[9]) * (math.exp(W[10] * (1 - r)) - 1) * hard * easy)


def next_forget_stability(d: float, s: float, r: float) -> float:
    sf = W[11] * d ** (-W[12]) * ((s + 1) ** W[13] - 1) * math.exp(W[14] * (1 - r))
    return max(0.1, min(sf, s))


def next_interval(stability: float, retention: float = DEFAULT_RETENTION) -> int:
    """按目标保持率计算的间隔天数（四舍五入，1 ~ 36500）。"""
    if not 0 < retention < 1:
        raise DomainValueError("ERR_LEARN_FSRS_RETENTION_RANGE")
    ivl = stability / FACTOR * (retention ** (1 / DECAY) - 1)
    return int(_clamp(round(ivl), 1, MAX_INTERVAL_DAYS))


def _retention() -> float:
    """目标保持率：可由设置 fsrs_retention 覆盖，默认 0.9。"""
    try:
        r = float(db.get_setting("fsrs_retention", DEFAULT_RETENTION))
        return r if 0.7 <= r <= 0.99 else DEFAULT_RETENTION
    except (TypeError, ValueError):
        return DEFAULT_RETENTION


# ---------------------------------------------------------------- 卡片
def retrievability(card: dict, now: datetime | None = None) -> float:
    """卡片当前可提取概率；从未复习过的卡片返回 0。"""
    last = _parse(card.get("last_review"))
    s = float(card.get("stability") or 0)
    if last is None or s <= 0 or card.get("state") == "new":
        return 0.0
    elapsed = (_utc(now) - last).total_seconds() / 86400
    return round(forgetting_curve(elapsed, s), 4)


def get_card(card_id: str) -> dict | None:
    return db.q1("SELECT * FROM review_cards WHERE id=?", (card_id,))


def find_card(kind: str, ref_id: str) -> dict | None:
    """按 (kind, ref_id) 查找卡片（取最早创建的一张）。"""
    return db.q1("SELECT * FROM review_cards WHERE kind=? AND ref_id=? ORDER BY created LIMIT 1", (kind, ref_id))


def new_card(kind: str, ref_id: str, front: str = "", back: str = "") -> dict:
    """新建一张复习卡（立即到期）。kind 如 concept / question / note。"""
    if not kind or not str(kind).strip():
        raise DomainValueError("ERR_LEARN_CARD_KIND_EMPTY")
    if ref_id is None or not str(ref_id).strip():
        raise DomainValueError("ERR_LEARN_CARD_REF_EMPTY")
    now = _iso(datetime.now(timezone.utc))
    card = {"id": db.new_id(), "kind": str(kind).strip(), "ref_id": str(ref_id), "front": front or "",
            "back": back or "", "stability": 0.0, "difficulty": 0.0, "due": now, "last_review": None,
            "reps": 0, "lapses": 0, "state": "new", "created": now}
    db.insert("review_cards", card)
    return card


def delete_card(card_id: str) -> None:
    with db.tx():
        db.exec("DELETE FROM review_cards WHERE id=?", (card_id,))
        db.exec("DELETE FROM review_logs WHERE card_id=?", (card_id,))


def _schedule(card: dict, now: datetime) -> dict[int, dict[str, Any]]:
    """计算四种评分各自的结果：{rating: {stability, difficulty, state, due, scheduled_days}}。"""
    state = card.get("state") or "new"
    s = float(card.get("stability") or 0)
    d = float(card.get("difficulty") or 0)
    ret = _retention()
    out: dict[int, dict[str, Any]] = {}

    if state == "new" or s <= 0:
        for g in (1, 2, 3, 4):
            out[g] = {"stability": init_stability(g), "difficulty": init_difficulty(g)}
        again_state = "learning"
        r = 1.0
    else:
        last = _parse(card.get("last_review")) or now
        r = forgetting_curve((now - last).total_seconds() / 86400, s)
        out[1] = {"stability": next_forget_stability(d, s, r), "difficulty": next_difficulty(d, 1)}
        for g in (2, 3, 4):
            out[g] = {"stability": next_recall_stability(d, s, r, g), "difficulty": next_difficulty(d, g)}
        again_state = "relearning"

    # Again：短间隔重学
    out[1].update(state=again_state, scheduled_days=0, due=_iso(now + timedelta(minutes=AGAIN_MINUTES)))
    # Hard / Good / Easy：按天，并保证严格递增
    hard = next_interval(out[2]["stability"], ret)
    good = next_interval(out[3]["stability"], ret)
    easy = next_interval(out[4]["stability"], ret)
    hard = min(hard, good)
    good = max(good, hard + 1)
    easy = max(easy, good + 1)
    for g, ivl in ((2, hard), (3, good), (4, easy)):
        ivl = min(ivl, MAX_INTERVAL_DAYS)
        out[g].update(state="review", scheduled_days=ivl, due=_iso(now + timedelta(days=ivl)))
    for g in out:
        out[g]["stability"] = round(float(out[g]["stability"]), 4)
        out[g]["difficulty"] = round(float(out[g]["difficulty"]), 4)
    out[0] = {"retrievability": round(r, 4)}  # 附带当前 R（内部使用）
    return out


def preview(card_id: str, now: datetime | None = None) -> dict[int, dict]:
    """预览四种评分下的下次到期时间与间隔（供前端按钮显示）。"""
    card = get_card(card_id)
    if not card:
        raise NotFound("ERR_LEARN_CARD_NOT_FOUND", params={"card_id": card_id})
    sch = _schedule(card, _utc(now))
    return {g: sch[g] for g in (1, 2, 3, 4)}


def review(card_id: str, rating: int, now: datetime | None = None) -> dict:
    """提交一次复习评分（1 Again / 2 Hard / 3 Good / 4 Easy），更新卡片并写 review_logs。"""
    try:
        rating = int(rating)
    except (TypeError, ValueError):
        raise DomainValueError("ERR_LEARN_CARD_RATING_INVALID") from None
    if rating not in RATINGS:
        raise DomainValueError("ERR_LEARN_CARD_RATING_INVALID")
    card = get_card(card_id)
    if not card:
        raise NotFound("ERR_LEARN_CARD_NOT_FOUND", params={"card_id": card_id})
    t = _utc(now)
    last = _parse(card.get("last_review"))
    elapsed = max(0.0, round((t - last).total_seconds() / 86400, 4)) if last else 0.0
    res = _schedule(card, t)[rating]
    fields = {"stability": res["stability"], "difficulty": res["difficulty"], "due": res["due"],
              "state": res["state"], "last_review": _iso(t), "reps": int(card.get("reps") or 0) + 1,
              "lapses": int(card.get("lapses") or 0) + (1 if rating == 1 and card.get("state") == "review" else 0)}
    with db.tx():
        db.update("review_cards", "id", card_id, fields)
        db.insert("review_logs", {"id": db.new_id(), "card_id": card_id, "rating": rating,
                                  "elapsed_days": elapsed, "created": _iso(t)})
    out = get_card(card_id) or {}
    out["scheduled_days"] = res["scheduled_days"]
    return out


def recompute_card_from_logs(card_id: str, newly_inserted: int = 0) -> dict | None:
    """按完整 review_logs 时间序确定性重算/推进 FSRS 复习卡状态，保证跨端离线交错复习后完全收敛。"""
    card = get_card(card_id)
    if not card or newly_inserted <= 0:
        return card
    raw_logs = db.q(
        "SELECT id, rating, created FROM review_logs WHERE card_id=? ORDER BY created ASC, id ASC",
        (card_id,),
    )
    if not raw_logs:
        return card

    parsed_logs: list[tuple[datetime, str, int]] = []
    for r in raw_logs:
        try:
            rating = int(r.get("rating") or 0)
        except (TypeError, ValueError):
            continue
        if rating not in RATINGS:
            continue
        raw_ts = r.get("created")
        dt = _parse(str(raw_ts).replace("Z", "+00:00") if raw_ts else None) or datetime.now(timezone.utc)
        parsed_logs.append((dt, str(r["id"]), rating))
    if not parsed_logs:
        return card
    parsed_logs.sort(key=lambda x: (x[0], x[1]))

    prev_reps = int(card.get("reps") or 0)
    if len(parsed_logs) >= prev_reps:
        sim: dict[str, Any] = {
            "state": "new",
            "stability": 0.0,
            "difficulty": 0.0,
            "last_review": None,
            "reps": 0,
            "lapses": 0,
            "due": card.get("created") or db.now(),
        }
        for dt, _lid, rating in parsed_logs:
            res = _schedule(sim, dt)[rating]
            sim["lapses"] = int(sim["lapses"]) + (1 if rating == 1 and sim["state"] == "review" else 0)
            sim["reps"] = int(sim["reps"]) + 1
            sim["stability"] = res["stability"]
            sim["difficulty"] = res["difficulty"]
            sim["due"] = res["due"]
            sim["state"] = res["state"]
            sim["last_review"] = _iso(dt)
    else:
        # 兼容历史仅同步卡片快照而缺失早期 review_logs 的场景：累加 reps 并推进晚于 prev_last 的记录
        sim = dict(card)
        raw_last = card.get("last_review")
        prev_last = _parse(str(raw_last).replace("Z", "+00:00") if raw_last else None)
        sim["reps"] = prev_reps + newly_inserted
        for dt, _lid, rating in parsed_logs:
            if prev_last is not None and dt <= prev_last:
                continue
            res = _schedule(sim, dt)[rating]
            sim["lapses"] = int(sim.get("lapses") or 0) + (1 if rating == 1 and sim.get("state") == "review" else 0)
            sim["stability"] = res["stability"]
            sim["difficulty"] = res["difficulty"]
            sim["due"] = res["due"]
            sim["state"] = res["state"]
            sim["last_review"] = _iso(dt)

    db.update(
        "review_cards",
        "id",
        card_id,
        {
            "stability": sim["stability"],
            "difficulty": sim["difficulty"],
            "due": sim["due"],
            "state": sim["state"],
            "last_review": sim["last_review"],
            "reps": sim["reps"],
            "lapses": sim["lapses"],
        },
    )
    return get_card(card_id)


_BARE_CHOICE_BACK_RE = re.compile(r"^(?:[A-La-l](?:\s*[,、/]\s*[A-La-l])*|[0-9])$")


def _heal_question_card_back(card: dict[str, Any]) -> dict[str, Any]:
    """读时自愈旧库中背面仅存单字母（如 'A'）的错题复习卡：关联 questions 表补齐完整选项正文与简明解析并回写。"""
    if card.get("kind") != "question" or not card.get("ref_id"):
        return card
    raw_back = str(card.get("back") or "").strip()
    if raw_back and not _BARE_CHOICE_BACK_RE.match(raw_back):
        return card
    try:
        qrow = db.q1(
            "SELECT id, options, answer, explanation FROM questions WHERE id=?",
            (str(card["ref_id"]),),
        )
        if not qrow:
            return card
        opts = config.loads(qrow.get("options"), []) or []
        ans = str(qrow.get("answer") or raw_back or "").strip()
        exp = str(qrow.get("explanation") or "").strip()
        from . import exercises as _ex
        new_back = _ex._build_question_card_back(
            {"options": opts, "answer": ans, "explanation": exp},
        )
        if new_back and new_back != raw_back:
            card["back"] = new_back
            if card.get("id"):
                db.update("review_cards", "id", card["id"], {"back": new_back})
    except Exception as exc:  # noqa: BLE001
        log.debug("Failed healing question card back for %s: %s", card.get("id"), exc)
    return card


def due_cards(now: datetime | None = None, kind: str | None = None, limit: int = 50) -> list[dict]:
    """到期卡片（due ≤ now），按到期时间升序；附带 retrievability 并自动自愈单字母错题卡背面。"""
    t = _utc(now)
    limit = max(1, min(int(limit), 1000))
    sql = "SELECT * FROM review_cards WHERE due <= ?"
    params: list[Any] = [_iso(t)]
    if kind:
        sql += " AND kind=?"
        params.append(kind)
    sql += " ORDER BY due LIMIT ?"
    params.append(limit)
    rows = db.q(sql, params)
    if rows:
        el = np.zeros(len(rows), dtype=np.float64)
        st = np.zeros(len(rows), dtype=np.float64)
        for idx, r in enumerate(rows):
            last = _parse(r.get("last_review"))
            s_val = float(r.get("stability") or 0.0)
            if last is not None and s_val > 0.0 and r.get("state") != "new":
                el[idx] = max(0.0, (t - last).total_seconds() / 86400.0)
                st[idx] = s_val
        ret_arr = accel.fsrs_retrievability_batch(el, st)
        for r, rv in zip(rows, ret_arr):
            r["retrievability"] = round(float(rv), 4)
            _heal_question_card_back(r)
    return rows


def list_today_due_cards(
    date_str: str | None = None,
    *,
    exclude_active_wrong: bool = True,
    kind: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """全站统一的今日到期记忆卡口径（逻辑自然日截止 + 默认排除未毕业错题本重复卡），供首页、护航区与练习页共用。"""
    day_str = str(date_str or "").strip()[:10] or config.logical_today().isoformat()
    _, end_utc = config.logical_day_bounds_utc(day_str)
    cutoff = end_utc - timedelta(seconds=1)
    lim = max(1, min(int(limit), 1000))
    fetch_lim = min(1000, max(lim * 2, 100)) if exclude_active_wrong else lim
    rows = due_cards(now=cutoff, kind=kind, limit=fetch_lim)
    if not exclude_active_wrong or not rows:
        return rows[:lim]
    wrong_card_ids: set[str] = set()
    try:
        for wr in db.q("SELECT card_id FROM wrong_book WHERE graduated=0 AND card_id IS NOT NULL"):
            if wr.get("card_id"):
                wrong_card_ids.add(str(wr["card_id"]))
    except Exception as exc:  # noqa: BLE001
        log.debug("list_today_due_cards failed loading wrong_card_ids: %s", exc)
    filtered = [c for c in rows if str(c.get("id") or "") not in wrong_card_ids]
    return filtered[:lim]


__all__ = ["W", "DECAY", "FACTOR", "DEFAULT_RETENTION", "forgetting_curve", "next_interval", "new_card", "review",
           "recompute_card_from_logs", "due_cards", "list_today_due_cards", "retrievability", "get_card", "find_card",
           "delete_card", "preview"]
