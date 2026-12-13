"""钩子系统：事件 → 有序动作。用户可在前端启用/禁用/排序/配置。

事件：session_start | before_tool | after_tool | after_turn | session_end | note_saved
动作函数签名：async def action(ctx: HookContext, config: dict) -> list[dict]   （返回要推送给前端的事件）
before_tool 动作可设置 ctx.veto = "原因" 阻止工具执行。
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Awaitable, Callable

import httpx

from .. import config as cfg, db
from ..providers.mock import register_mock
from ..providers.registry import llm_for

log = logging.getLogger("kw.hooks")

EVENTS = {
    "session_start": "会话第一轮开始前",
    "before_tool": "工具执行前（可拦截）",
    "after_tool": "工具执行后",
    "after_turn": "每轮回答结束后",
    "session_end": "结束会话并总结时",
    "note_saved": "笔记保存后",
}


@dataclass
class HookContext:
    event: str
    session: dict
    run_id: str | None = None
    user_text: str = ""
    answer: str = ""
    sources: list = field(default_factory=list)
    tool: dict | None = None
    report: dict | None = None
    first_turn: bool = False
    veto: str | None = None
    data: dict = field(default_factory=dict)


Action = Callable[[HookContext, dict], Awaitable[list[dict]]]
ACTIONS: dict[str, tuple[str, Action]] = {}


def action(name: str, desc: str):
    def deco(fn: Action):
        ACTIONS[name] = (desc, fn)
        return fn
    return deco


def list_hooks() -> list[dict]:
    rows = db.q("SELECT * FROM hooks ORDER BY event, ord")
    for r in rows:
        r["config"] = cfg.loads(r.get("config"), {})
        r["description"] = ACTIONS.get(r["action"], ("未知动作",))[0]
    return rows


def save_hook(data: dict, hook_id: str | None = None) -> dict:
    from ..errors import DomainValueError
    if data.get("event") and data["event"] not in EVENTS:
        raise DomainValueError("ERR_HOOK_EVENT_UNKNOWN", params={"event": str(data["event"])})
    if data.get("action") and data["action"] not in ACTIONS:
        raise DomainValueError("ERR_HOOK_ACTION_UNKNOWN", params={"action": str(data["action"])})
    fields = {k: data[k] for k in ("event", "action", "enabled", "ord") if k in data}
    if "config" in data:
        fields["config"] = cfg.dumps(data["config"])
    if hook_id and db.q1("SELECT id FROM hooks WHERE id=?", (hook_id,)):
        db.update("hooks", "id", hook_id, fields)
    else:
        hook_id = db.new_id()
        db.insert("hooks", {"id": hook_id, "created": db.now(), "enabled": 1, "ord": 0, "config": "{}", **fields})
    return db.q1("SELECT * FROM hooks WHERE id=?", (hook_id,))


def delete_hook(hook_id: str) -> None:
    db.exec("DELETE FROM hooks WHERE id=?", (hook_id,))


async def run(event: str, ctx: HookContext) -> list[dict]:
    out: list[dict] = []
    for h in db.q("SELECT * FROM hooks WHERE event=? AND enabled=1 ORDER BY ord", (event,)):
        entry = ACTIONS.get(h["action"])
        if not entry:
            continue
        try:
            out += await entry[1](ctx, cfg.loads(h.get("config"), {}) or {}) or []
        except Exception as e:  # noqa: BLE001
            out.append({
                "type": "hook_error",
                "hook": h["action"],
                "error_code": "ERR_HOOK_EXECUTION_FAILED",
                "params": {"hook": h["action"], "reason": str(e)[:200]},
                "message": "ERR_HOOK_EXECUTION_FAILED",
            })
        if ctx.veto:
            break
    return out


# =================================================================== 内置动作
register_mock("title", lambda req: re.sub(r"\s+", " ", req.messages[-1].content.split("对话：")[-1]).strip()[:16] or "新对话")


@action("log", "记录到追踪日志")
async def _log(ctx: HookContext, conf: dict):
    from ..providers.registry import record_trace
    record_trace(session_id=ctx.session.get("id"), run_id=ctx.run_id, kind="hook", name=ctx.event,
                 input={"user": ctx.user_text[:200]}, output={"answer": ctx.answer[:200]})
    return []


@action("memory_ingest", "把本轮对话写入当前记忆策略")
async def _memory_ingest(ctx: HookContext, conf: dict):
    try:
        from ..memory.base import LearningEvent
        from ..memory import strategies
        from .seed import settings
    except ImportError:
        return []
    sid = (ctx.session.get("memory_strategy") or settings().get("default_memory", "v6")).lower()
    strat = strategies.get_strategy(sid)
    try:
        if ctx.user_text:
            prev_ctx = ""
            try:
                prev_rows = db.q(
                    "SELECT role, content FROM messages WHERE session_id=? AND COALESCE(hidden, 0)=0 "
                    "AND role='assistant' ORDER BY created DESC, rowid DESC LIMIT 2",
                    (ctx.session["id"],),
                )
                # 取本轮之前的上一条助手回复摘要作为指代消歧上下文（避免把本轮回答当成上轮）
                prev_asst = ""
                for pr in prev_rows:
                    c_txt = str(pr.get("content") or "").strip()
                    if c_txt and c_txt[:120] != str(ctx.answer or "").strip()[:120]:
                        prev_asst = c_txt[:180]
                        break
                sess_topic = str(ctx.session.get("topic") or ctx.session.get("title") or "").strip()
                parts_ctx = [p for p in (f"主题：{sess_topic}" if sess_topic else "", f"上轮讲解：{prev_asst}" if prev_asst else "") if p]
                prev_ctx = "；".join(parts_ctx)
            except Exception:  # noqa: BLE001
                log.debug("Failed loading previous assistant context for memory_ingest", exc_info=True)
                prev_ctx = ""
            ev_data = {"context": prev_ctx} if prev_ctx else {}
            await strat.ingest(LearningEvent("message", session_id=ctx.session["id"], role="user", content=ctx.user_text, data=ev_data))
        if ctx.answer:
            await strat.ingest(LearningEvent("message", session_id=ctx.session["id"], role="assistant", content=ctx.answer[:2000]))
        # 记忆写入后失效该会话本地上下文缓存，避免下轮继续读到旧记忆
        try:
            from . import context as _ctxeng
            _ctxeng.invalidate(ctx.session["id"])
        except Exception:  # noqa: BLE001
            pass
        # 水位触发自动整理：条目超过阈值时在后台整理，防止记忆无限膨胀
        try:
            cnt_row = db.q1("SELECT COUNT(*) AS n FROM memory_items WHERE strategy=?", (sid,))
            if cnt_row and int(cnt_row["n"] or 0) >= 24:
                await strat.consolidate()
        except Exception:  # noqa: BLE001
            pass
        return []
    except Exception as e:  # noqa: BLE001
        err_name = type(e).__name__
        # 实验室基线策略（V0–V5）异常时严禁落入日常 V6 造成交叉污染，统一降级到隔离的 v0
        fallback_sid = "v0"
        try:
            fb_strat = strategies.get_strategy(fallback_sid)
            if ctx.user_text:
                await fb_strat.ingest(LearningEvent("message", session_id=ctx.session["id"], role="user", content=ctx.user_text))
        except Exception:  # noqa: BLE001
            fallback_sid = "v0"
        return [{
            "type": "memory_fallback",
            "from": sid,
            "to": fallback_sid,
            "error_type": err_name,
            "notice_code": "ERR_MEM_FALLBACK_INGEST",
            "params": {"from": sid.upper(), "to": fallback_sid.upper(), "error_type": err_name},
            "reason": "ERR_MEM_FALLBACK_INGEST",
            "retryable": True,
        }]


@action("auto_title", "首轮对话后自动生成会话标题")
async def _auto_title(ctx: HookContext, conf: dict):
    from .seed import settings as _hsettings
    hs = _hsettings()
    sess_set = (ctx.session.get("settings") or {}) if isinstance(ctx.session, dict) else {}
    if not hs.get("auto_title", True) or sess_set.get("auto_title") is False:
        return []
    s = db.q1("SELECT title FROM sessions WHERE id=?", (ctx.session["id"],))
    if not s or (s["title"] and s["title"] not in ("新对话", "新的学习", "学习会话", "导师会话", "费曼会话", "出题会话", "精读会话", "对话", "New Chat", "新しいチャット")):
        return []
    import re as _re
    raw_ut = str(ctx.user_text or "")
    att_names = _re.findall(r'<uploaded_file\s+name="([^"]+)"', raw_ut)
    clean_ut = _re.sub(r"<uploaded_file[^>]*>[\s\S]*?(?:</uploaded_file>|$)", "", raw_ut).strip()
    clean_ut = _re.sub(r"<source_material>[\s\S]*?(?:</source_material>|$)", "", clean_ut).strip()
    if att_names:
        stem = _re.sub(r"\.[a-zA-Z0-9]{1,6}$", "", att_names[0]).strip()
        hint_ut = f"{clean_ut}（附件：{stem}）" if clean_ut else stem
    else:
        hint_ut = clean_ut or raw_ut[:120]
    raw_title = (await llm_for("title").text(
        f"用不超过 14 个字概括下面对话的主题，只输出标题本身。\n对话：{hint_ut[:300]}", purpose="title",
        max_tokens=30, temperature=0.3))
    cleaned = str(raw_title or "").strip().strip("“”\"《》#")
    lines = cleaned.splitlines()
    title = lines[0][:20] if lines else ""
    title = _re.sub(r"<[^>]*$", "", title).strip()
    if not title and att_names:
        title = _re.sub(r"\.[a-zA-Z0-9]{1,6}$", "", att_names[0]).strip()[:20]
    if title:
        db.update("sessions", "id", ctx.session["id"], {"title": title, "updated": db.now()})
        return [{"type": "title", "title": title}]
    return []


@action("guard_terms", "导师模式：检测超出最近发展区的未学术语并放入停车场")
async def _guard_terms(ctx: HookContext, conf: dict):
    if ctx.session.get("mode") != "tutor" or not ctx.answer:
        return []
    try:
        from ..graph import graph
        from ..learn import planner
    except ImportError:
        return []
    zpd = set((ctx.report or {}).get("zpd") or [])
    hits = []
    for c in graph.list_concepts(status="new"):
        name = c.get("name") or ""
        if len(name) >= 2 and name in ctx.answer and name not in zpd:
            hits.append(name)
    for n in hits[:5]:
        planner.add_parking(n, "讲解中出现的超纲概念", ctx.session["id"])
    return [{"type": "guard", "terms": hits[:5]}] if hits else []


@action("citation_check", "检查 [n] 引用是否越界或缺失")
async def _citations(ctx: HookContext, conf: dict):
    try:
        from ..rag.verify import citation_check
    except ImportError:
        return []
    if not ctx.sources:
        return []
    res = citation_check(ctx.answer, len(ctx.sources))
    return [{"type": "citations", **res}]


@action("expression_guard", "轻量规则抽检：排查审计腔、工单编号、空话与装饰符号噪声")
async def _expression_guard(ctx: HookContext, conf: dict):
    if not ctx.answer:
        return []
    from . import expression
    res = expression.lint_expression(ctx.answer, user_text=ctx.user_text)
    return [{"type": "expression_guard", **res}] if res.get("issues") else []


@action("session_summary", "结束会话时生成总结草稿")
async def _session_summary(ctx: HookContext, conf: dict):
    from .session_end import create_draft
    d = await create_draft(ctx.session["id"], conf.get("style") or ctx.data.get("style"))
    return [{"type": "draft", "draft_id": d["id"]}]


@action("reindex_note", "笔记保存后增量索引")
async def _reindex(ctx: HookContext, conf: dict):
    try:
        from ..vault import store
        store.scan(False)
    except ImportError:
        pass
    return []


@action("webhook", "向自定义 URL 发送 POST（config.url）")
async def _webhook(ctx: HookContext, conf: dict):
    from .. import net_guard
    url = conf.get("url")
    if not url:
        return []
    payload = {"event": ctx.event, "session_id": ctx.session.get("id"), "user": ctx.user_text, "answer": ctx.answer[:4000]}
    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
        await net_guard.safe_request(c, "POST", str(url), json=payload)
    return []
