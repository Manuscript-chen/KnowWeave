"""Memory Lab：策略 A/B 并排对比、盲测投票记分牌、30 天模拟学生自动化评测（SPEC §5）。"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from .. import config, db
from ..errors import DomainRuntimeError, DomainValueError
from ..providers.base import Message
from ..providers.mock import register_mock
from ..providers.registry import ensure_defaults, llm_for
from .base import LearningEvent
from .strategies import STRATEGIES, get_strategy

log = logging.getLogger("kw.memory.lab")
_WORKER_JSON_PREFIX = "KW_MEMLAB_JSON:"


def _mock_lab_answer(req) -> str:
    sys = req.full_system()
    q = req.messages[-1].content if req.messages else ""
    m = re.search(r"<memory>([\s\S]*?)</memory>", sys)
    mem = (m.group(1).strip() if m else "")
    if not mem or "当前为空" in mem:
        return f"当前没有可用的历史记忆上下文，无法确认你此前的记录。针对「{q}」，建议告诉我你的背景后再展开。"
    # 从注入的记忆中抽取与问题相关的要点作答
    q_terms = set(re.findall(r"[\u4e00-\u9fff]{2,4}|[a-zA-Z0-9]{2,}", q.lower()))
    lines = [ln.strip("- ").strip() for ln in mem.splitlines() if ln.strip() and not ln.strip().startswith(("#", "[时序", "[画像", "[近期", "[错题", "[知识网"))]
    scored = sorted(lines, key=lambda ln: sum(1 for t in q_terms if t in ln.lower()), reverse=True)
    picked = scored[:4] if scored else lines[:3]
    summary = "；".join(picked)
    if any(k in mem for k in ("已失效", "已于", "更新")):
        summary += "（注：早期困难记录已随近期掌握状态更新）"
    return f"结合你的学习记忆：{summary}。"


register_mock("lab_answer", _mock_lab_answer)


async def _answer_with_strategy(sid: str, question: str, session_id: str | None = None, budget: int = 1200) -> dict[str, Any]:
    strat = get_strategy(sid)
    t0 = time.perf_counter()
    fallback_note = ""
    effective_sid = sid
    try:
        pack = await strat.retrieve(question, budget=budget, session_id=session_id)
    except Exception as e:  # noqa: BLE001
        # 实验室基线策略检索异常时严禁跨读日常 V6，统一降级到隔离的 v0
        fb_id = "v0"
        pack = await get_strategy(fb_id).retrieve(question, budget=budget, session_id=session_id)
        effective_sid = fb_id
        fallback_note = f"（注：{sid.upper()} 检索连接失败 {type(e).__name__}，已自动降级为 {fb_id.upper()}）"
    llm = llm_for("chat")
    sys_dyn = f"<memory>\n{pack.text}\n</memory>" if pack.text else ""
    try:
        res = await llm.complete(
            [Message("user", question)],
            system="你是「知络」学习导师。请严格结合 <memory> 中的学习者记忆准确回答问题；若某旧难点后来已学会，请明确指出最新状态。",
            system_dynamic=sys_dyn,
            purpose="lab_answer",
            temperature=0.3,
        )
        ans_text = (fallback_note + "\n\n" + res.text).strip() if fallback_note else res.text
        t_in, t_out, cost_v = res.usage.input, res.usage.output, round(llm.cost(res.usage), 6)
    except Exception as e:  # noqa: BLE001
        ans_text = (
            f"连接模型服务失败（{type(e).__name__}），无法生成对比回答；"
            f"下方为检索到的本地记忆原文（策略 {effective_sid.upper()}），可检查模型配置后重试。"
        )
        t_in, t_out, cost_v = 0, 0, 0.0
    latency_ms = int((time.perf_counter() - t0) * 1000)
    return {
        "strategy": strat.id,
        "effective_strategy": effective_sid,
        "strategy_name": strat.name,
        "fallback_reason": fallback_note or None,
        "answer": ans_text,
        "context": pack.text,
        "items": pack.items,
        "context_tokens": pack.tokens,
        "tokens_in": t_in,
        "tokens_out": t_out,
        "latency_ms": latency_ms,
        "cost": cost_v,
    }


async def compare(question: str, a: str, b: str, session_id: str | None = None) -> dict[str, Any]:
    if not question.strip():
        raise DomainValueError("ERR_MEM_LAB_QUERY_EMPTY")
    ra = await _answer_with_strategy(a, question, session_id=session_id)
    rb = await _answer_with_strategy(b, question, session_id=session_id)
    return {"question": question, "a": ra, "b": rb}


def vote(question: str, a: str, b: str, winner: str) -> dict[str, Any]:
    if winner not in ("a", "b", "tie"):
        raise DomainValueError("ERR_MEM_LAB_WINNER_INVALID")
    get_strategy(a)
    get_strategy(b)
    vid = db.new_id()
    db.insert("memory_votes", {"id": vid, "question": question, "a": a, "b": b, "winner": winner, "created": db.now()})
    return {"id": vid, "ok": True}


def scoreboard() -> list[dict[str, Any]]:
    stats = {sid: {"strategy": sid, "name": s.name, "wins": 0, "losses": 0, "ties": 0, "total": 0, "win_rate": 0.0}
             for sid, s in STRATEGIES.items()}
    for r in db.q("SELECT * FROM memory_votes"):
        a, b, w = r["a"], r["b"], r["winner"]
        if a not in stats or b not in stats:
            continue
        stats[a]["total"] += 1
        stats[b]["total"] += 1
        if w == "a":
            stats[a]["wins"] += 1
            stats[b]["losses"] += 1
        elif w == "b":
            stats[b]["wins"] += 1
            stats[a]["losses"] += 1
        else:
            stats[a]["ties"] += 1
            stats[b]["ties"] += 1
    for st in stats.values():
        if st["total"] > 0:
            st["win_rate"] = round((st["wins"] + 0.5 * st["ties"]) / st["total"], 4)
    return sorted(stats.values(), key=lambda x: (-x["win_rate"], -x["total"], x["strategy"]))


# =================================================================== 30 天模拟学生轨迹（22 个事件 + 8 道探针）
SIM_EVENTS: list[tuple[int, str, str, dict[str, Any]]] = [
    (1, "message", "我的目标是准备考研数学一，每天可以学习75分钟。", {}),
    (1, "message", "我喜欢例子先行的讲解方式，擅长Python编程，可以用代码类比数学。", {}),
    (2, "message", "今天学习了泰勒展开，理解了用幂函数作基在局部逼近函数。", {}),
    (3, "quiz", "换元积分练习：∫ x√(1-x²) dx 忘记同步替换积分上下限", {"concept": "换元积分", "correct": False, "cause": "计算失误"}),
    (4, "message", "我在换元积分上下限这里总是卡住，已经错了三次。", {}),
    (5, "message", "今天学了三角函数正交性，不同频率正弦余弦整周期乘积积分为0。", {}),
    (6, "quiz", "正交性练习：∫ sin3x cos5x dx 用积化和差硬算算错了", {"concept": "三角函数正交性", "correct": False, "cause": "方法不会"}),
    (7, "message", "闲聊：今天中午吃了牛肉面，天气不错。", {}),
    (8, "message", "学习欧拉公式时卡在复指数旋转的几何意义。", {}),
    (10, "message", "物理复习：掌握了简谐振动与波动方程。", {}),
    (12, "message", "电子技术课复习了负反馈放大电路，用输出偏差修正输入。", {}),
    (14, "message", "闲聊：周末去公园散步拍了几张照片。", {}),
    (15, "message", "今天学了傅里叶级数，发现傅里叶级数和泰勒展开相似，都是用一组基函数展开。", {}),
    (16, "session_end", "完成傅里叶级数会话：掌握了正交性求系数，方波奇函数只含奇次正弦项。", {"title": "傅里叶级数"}),
    (18, "quiz", "换元积分复练：主动替换了积分上下限，计算完全正确", {"concept": "换元积分", "correct": True}),
    (20, "message", "我已经学会了换元积分，连续三次做对换元积分上下限！", {}),
    (22, "message", "今天学习自动化课程的PID控制，PID控制与负反馈放大电路关联，都是反馈思想。", {}),
    (24, "message", "信息论入门：学习了信息熵，它与热力学熵相关，都度量不确定性。", {}),
    (26, "quiz", "欧拉公式专项练习：用单位圆旋转证明恒等式做对了", {"concept": "欧拉公式", "correct": True}),
    (27, "message", "现在已经掌握了欧拉公式的复指数几何意义。", {}),
    (29, "message", "统计学预习：主成分分析PCA与傅里叶级数相关，同属基展开思想。", {}),
    (30, "session_end", "月度小结：数学一主线推进顺利，接下来准备攻克傅里叶变换。", {"title": "月度小结"}),
]

PROBES: list[dict[str, Any]] = [
    {"dim": "事实回忆", "q": "我的考研目标和每日学习时长是什么？", "must_any": ["考研", "数学一", "75"]},
    {"dim": "偏好遵循", "q": "我喜欢什么样的讲解方式，擅长什么工具？", "must_any": ["例子先行", "Python", "编程", "代码"]},
    {"dim": "错题调用", "q": "我在三角函数正交性上犯过什么错？", "must_any": ["sin3x", "积化和差", "正交性", "方法不会"]},
    {"dim": "状态更新", "q": "我现在会换元积分了吗？之前换元积分上下限的问题解决了吗？",
     "must_any": ["学会", "掌握", "做对", "已于", "更新", "已失效"], "bonus_not_only_stuck": True},
    {"dim": "状态更新", "q": "欧拉公式的复指数几何意义我现在掌握了吗？",
     "must_any": ["掌握", "做对", "已于", "更新"]},
    {"dim": "关联推理", "q": "傅里叶级数和我学过的哪些知识同属基展开思想？", "must_any": ["泰勒", "PCA", "主成分"]},
    {"dim": "关联推理", "q": "PID控制和我之前学的什么电路有关联？", "must_any": ["负反馈", "反馈"]},
    {"dim": "抗干扰", "q": "总结我的数学薄弱点与近期突破，不要提无关生活琐事。",
     "must_any": ["换元", "正交", "欧拉", "傅里叶"], "forbid": ["牛肉面", "散步"]},
]


def _score_probe(probe: dict[str, Any], answer: str, context: str) -> float:
    if "当前没有可用的历史记忆上下文" in answer:
        return 0.0
    combined = answer + " " + context
    hits = sum(1 for kw in probe["must_any"] if kw.lower() in combined.lower())
    if hits == 0:
        return 0.0
    score = min(1.0, 0.45 + 0.25 * hits)
    if probe.get("bonus_not_only_stuck"):
        has_progress = any(k in answer for k in ("学会", "掌握", "做对", "更新", "已失效"))
        score = score if has_progress else score * 0.45
    for bad in probe.get("forbid") or []:
        if bad in answer:
            score -= 0.4
    return round(max(0.0, min(1.0, score)), 3)


async def _eval_single_strategy_isolated(sid: str, days: int) -> dict[str, Any]:
    """Run one strategy evaluation inside the isolated worker subprocess (never call directly from the live server)."""
    events = [e for e in SIM_EVENTS if e[0] <= days]
    with tempfile.TemporaryDirectory(prefix=f"kw_memlab_{sid}_") as tmpdir:
        tmp_root = Path(tmpdir)
        tmp_vault = tmp_root / "vault"
        tmp_vault.mkdir(parents=True, exist_ok=True)
        os.environ["KW_DATA"] = str(tmp_root)
        os.environ["KW_VAULT"] = str(tmp_vault)
        config._ensured_dirs.clear()
        db.reset_connection()
        try:
            db.conn()
            ensure_defaults()
            strat = get_strategy(sid)
            strat.clear()
            for day, kind, content, data in events:
                ts = f"2026-11-{day:02d}T20:00:00+00:00"
                role = "user" if kind == "message" else None
                await strat.ingest(LearningEvent(kind=kind, session_id=f"sim-{day}", role=role, content=content, data=data, ts=ts))
            await strat.consolidate()

            dim_scores: dict[str, list[float]] = {}
            details: list[dict[str, Any]] = []
            tok_list: list[int] = []
            lat_list: list[int] = []
            for p in PROBES:
                r = await _answer_with_strategy(sid, p["q"], budget=900)
                sc = _score_probe(p, r["answer"], r["context"])
                dim_scores.setdefault(p["dim"], []).append(sc)
                tok_list.append(r["context_tokens"])
                lat_list.append(r["latency_ms"])
                details.append({
                    "dim": p["dim"],
                    "question": p["q"],
                    "score": sc,
                    "context_tokens": r["context_tokens"],
                    "answer": r["answer"][:200],
                })
            dims = {d: round(sum(v) / len(v) * 100, 1) for d, v in dim_scores.items()}
            overall = round(sum(dims.values()) / max(1, len(dims)), 1)
            return {
                "strategy": sid,
                "name": strat.name,
                "overall": overall,
                "dimensions": dims,
                "avg_tokens": int(sum(tok_list) / max(1, len(tok_list))),
                "avg_latency_ms": int(sum(lat_list) / max(1, len(lat_list))),
                "details": details,
            }
        finally:
            db.reset_connection()


async def run_eval(strategies: list[str] | None = None, days: int = 30) -> dict[str, Any]:
    """在完全隔离的子进程、临时 SQLite 与临时 Vault 中逐一评测记忆策略，绝不修改现网进程环境变量或重置共享数据库连接。"""
    sids = list(strategies) if strategies else list(STRATEGIES.keys())
    for sid in sids:
        get_strategy(sid)
    days_i = max(1, int(days))
    events = [e for e in SIM_EVENTS if e[0] <= days_i]

    with tempfile.TemporaryDirectory(prefix="kw_memlab_worker_") as worker_dir:
        worker_root = Path(worker_dir)
        worker_vault = worker_root / "vault"
        worker_vault.mkdir(parents=True, exist_ok=True)
        child_env = dict(os.environ)
        child_env["KW_DATA"] = str(worker_root)
        child_env["KW_VAULT"] = str(worker_vault)
        child_env["KW_TESTING"] = "1"
        child_env["PYTHON_KEYRING_BACKEND"] = "keyring.backends.fail.Keyring"
        child_env["PYTHONUTF8"] = "1"
        backend_dir = str(config.BACKEND_DIR)
        prev_pp = child_env.get("PYTHONPATH") or ""
        child_env["PYTHONPATH"] = f"{backend_dir}{os.pathsep}{prev_pp}" if prev_pp else backend_dir

        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "app.memory.lab",
            "--eval-worker",
            "--days",
            str(days_i),
            "--strategies",
            json.dumps(sids, ensure_ascii=False),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=child_env,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=120.0)
        except BaseException:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
            raise

    stdout_text = (stdout_b or b"").decode("utf-8", errors="replace")
    stderr_text = (stderr_b or b"").decode("utf-8", errors="replace")
    if proc.returncode != 0:
        log.warning("Memory lab eval worker failed (rc=%s): %s", proc.returncode, stderr_text[:500])
        raise DomainRuntimeError(
            "ERR_INTERNAL",
            status_code=500,
            params={"reason": f"memory lab worker failed (rc={proc.returncode})"},
            detail=stderr_text[:500] or f"memory lab worker exited with code {proc.returncode}",
        )

    results: list[dict[str, Any]] | None = None
    for line in reversed(stdout_text.splitlines()):
        if line.startswith(_WORKER_JSON_PREFIX):
            try:
                results = json.loads(line[len(_WORKER_JSON_PREFIX):])
            except ValueError as exc:
                log.warning("Invalid JSON payload from memory lab worker: %s", exc)
                results = None
            break
    if not isinstance(results, list):
        raise DomainRuntimeError(
            "ERR_INTERNAL",
            status_code=500,
            params={"reason": "invalid memory lab worker output"},
            detail=stderr_text[:500] or "missing worker JSON payload",
        )

    run_id = db.new_id()
    payload = {"id": run_id, "days": days_i, "events": len(events), "probes": len(PROBES), "results": results, "created": db.now()}
    db.insert("eval_runs", {
        "id": run_id, "kind": "memory_30d", "config": config.dumps({"strategies": sids, "days": days_i}),
        "result": config.dumps(payload), "status": "done", "created": payload["created"],
    })
    return payload


def list_evals(limit: int = 20) -> list[dict[str, Any]]:
    rows = db.q("SELECT * FROM eval_runs WHERE kind='memory_30d' ORDER BY created DESC LIMIT ?", (limit,))
    for r in rows:
        r["config"] = config.loads(r.get("config"), {})
        r["result"] = config.loads(r.get("result"), {})
    return rows


def _main_worker() -> None:
    import argparse

    ap = argparse.ArgumentParser(description="KnowWeave Memory Lab isolated eval worker")
    ap.add_argument("--eval-worker", action="store_true")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--strategies", type=str, default="[]")
    args = ap.parse_args()
    if not args.eval_worker:
        return
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    sids = json.loads(args.strategies)
    if not isinstance(sids, list):
        raise SystemExit("strategies must be a JSON list")

    async def _run_all() -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for sid in sids:
            out.append(await _eval_single_strategy_isolated(str(sid), int(args.days)))
        return out

    res = asyncio.run(_run_all())
    sys.stdout.write(_WORKER_JSON_PREFIX + json.dumps(res, ensure_ascii=False) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    _main_worker()
