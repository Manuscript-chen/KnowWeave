"""记忆系统与 Memory Lab API（SPEC §5）。"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from ..errors import AppError, reraise_app_error
from ..memory import lab, strategies
from ..memory.base import LearningEvent

router = APIRouter(prefix="/api/memory", tags=["memory"])


@router.get("/strategies")
def get_strategies():
    return strategies.list_strategies()


class IngestIn(BaseModel):
    kind: str = "message"
    role: str | None = "user"
    content: str
    session_id: str | None = None
    data: dict | None = None


class EditIn(BaseModel):
    content: str


class RetrieveIn(BaseModel):
    query: str
    budget: int = 1200
    session_id: str | None = None


class CompareIn(BaseModel):
    question: str
    a: str = "v1"
    b: str = "v6"
    session_id: str | None = None


class VoteIn(BaseModel):
    question: str
    a: str
    b: str
    winner: str


class EvalIn(BaseModel):
    strategies: list[str] | None = None
    days: int = 30


@router.post("/lab/compare")
async def lab_compare(body: CompareIn):
    try:
        return await lab.compare(body.question, body.a, body.b, body.session_id)
    except AppError:
        raise
    except Exception as e:  # noqa: BLE001
        raise AppError(
            "ERR_MEM_LAB_COMPARE_FAILED",
            status_code=502,
            params={"error_type": type(e).__name__},
        ) from e


@router.post("/lab/vote")
def lab_vote(body: VoteIn):
    return lab.vote(body.question, body.a, body.b, body.winner)


@router.get("/lab/scoreboard")
def lab_scoreboard():
    return lab.scoreboard()


@router.post("/lab/eval")
async def lab_eval(body: EvalIn):
    return await lab.run_eval(body.strategies, body.days)


@router.get("/lab/evals")
def lab_evals():
    return lab.list_evals()


@router.get("/{sid}/items")
def inspect_items(sid: str):
    return strategies.get_strategy(sid).inspect()


@router.post("/{sid}/ingest")
async def ingest_item(sid: str, body: IngestIn):
    strat = strategies.get_strategy(sid)
    ev = LearningEvent(kind=body.kind, session_id=body.session_id, role=body.role,
                       content=body.content, data=body.data or {})
    try:
        await strat.ingest(ev)
        return {"ok": True, "items": strat.inspect()}
    except Exception as e:  # noqa: BLE001
        # 实验室基线策略（V0–V5）异常时绝不得落入日常 V6 造成交叉污染，仅回退到隔离的 v0 滑动窗口
        fb_id = "v0"
        fb_strat = strategies.get_strategy(fb_id)
        try:
            await fb_strat.ingest(ev)
        except Exception:  # noqa: BLE001
            pass
        return {
            "ok": True,
            "fallback_from": sid,
            "fallback_to": fb_id,
            "notice_code": "ERR_MEM_FALLBACK_INGEST",
            "params": {"from": sid.upper(), "to": fb_id.upper(), "error_type": type(e).__name__},
            "fallback_reason": "ERR_MEM_FALLBACK_INGEST",
            "retryable": True,
            "items": fb_strat.inspect(),
        }


@router.put("/{sid}/items/{item_id:path}")
def edit_item(sid: str, item_id: str, body: EditIn):
    try:
        strategies.get_strategy(sid).edit(item_id, body.content)
    except ValueError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_MEM_ITEM_NOT_FOUND")
    return {"ok": True}


@router.delete("/items/{item_id:path}")
def delete_item_auto(item_id: str):
    """兼容不带策略前缀的快捷遗忘入口：自动定位所属记忆策略并移除条目。"""
    from .. import db
    row = db.q1("SELECT strategy FROM memory_items WHERE id=?", (item_id,))
    cand_sids = [row["strategy"]] if (row and row.get("strategy")) else ["v6", "v5", "v4", "v3", "v2", "v1", "v0"]
    last_err: Exception | None = None
    for sid in cand_sids:
        try:
            strategies.get_strategy(sid).edit(item_id, None)
            return {"ok": True, "strategy": sid}
        except ValueError as e:
            last_err = e
    if last_err is not None:
        reraise_app_error(last_err, status_code=404, default_code="ERR_MEM_ITEM_NOT_FOUND")
    raise AppError("ERR_MEM_ITEM_NOT_FOUND", status_code=404, params={"item_id": item_id})


@router.delete("/{sid}/items/{item_id:path}")
def delete_item(sid: str, item_id: str):
    try:
        strategies.get_strategy(sid).edit(item_id, None)
    except ValueError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_MEM_ITEM_NOT_FOUND")
    return {"ok": True}


@router.post("/{sid}/clear")
def clear_items(sid: str):
    strategies.get_strategy(sid).clear()
    return {"ok": True}


@router.post("/{sid}/consolidate")
async def consolidate(sid: str):
    return await strategies.get_strategy(sid).consolidate()


@router.post("/{sid}/retrieve")
async def retrieve(sid: str, body: RetrieveIn):
    pack = await strategies.get_strategy(sid).retrieve(body.query, body.budget, body.session_id)
    return {"strategy": pack.strategy, "text": pack.text, "items": pack.items,
            "tokens": pack.tokens, "tools": [t.name for t in pack.tools]}
