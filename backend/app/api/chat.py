"""对话 API：会话 CRUD、流式发送（SSE）、重新生成、编辑、取消、工具审批、结束总结、草稿、学习信号。"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from dataclasses import dataclass, field

from fastapi import APIRouter, Request, UploadFile
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from ..errors import AppError, DomainValueError, reraise_app_error
from ..harness import agent, context as ctxeng, session_end, sessions
from ..rag import ingest

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])

_BG_RUN_TTL_S = 300.0
_BG_RUN_MAX_ENTRIES = 32
_BG_RUN_MAX_EVENTS = 12000


@dataclass
class _BackgroundRunRecord:
    session_id: str
    run_id: str = ""
    events: list[dict] = field(default_factory=list)
    done: bool = False
    created_at: float = field(default_factory=time.monotonic)
    finished_at: float = 0.0
    updated: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None


_BG_RUNS_BY_ID: dict[str, _BackgroundRunRecord] = {}
_BG_LATEST_BY_SESSION: dict[str, _BackgroundRunRecord] = {}


def _prune_background_runs() -> None:
    now = time.monotonic()
    expired = [
        rid
        for rid, rec in list(_BG_RUNS_BY_ID.items())
        if rec.done and rec.finished_at > 0 and (now - rec.finished_at) > _BG_RUN_TTL_S
    ]
    for rid in expired:
        rec = _BG_RUNS_BY_ID.pop(rid, None)
        if rec and _BG_LATEST_BY_SESSION.get(rec.session_id) is rec:
            _BG_LATEST_BY_SESSION.pop(rec.session_id, None)
    if len(_BG_RUNS_BY_ID) > _BG_RUN_MAX_ENTRIES:
        finished = sorted(
            (r for r in _BG_RUNS_BY_ID.values() if r.done),
            key=lambda r: r.finished_at or r.created_at,
        )
        for rec in finished[: max(0, len(_BG_RUNS_BY_ID) - _BG_RUN_MAX_ENTRIES)]:
            _BG_RUNS_BY_ID.pop(rec.run_id, None)
            if _BG_LATEST_BY_SESSION.get(rec.session_id) is rec:
                _BG_LATEST_BY_SESSION.pop(rec.session_id, None)


def _start_detached_run(gen, session_id: str) -> _BackgroundRunRecord:
    _prune_background_runs()
    rec = _BackgroundRunRecord(session_id=session_id)
    if session_id:
        _BG_LATEST_BY_SESSION[session_id] = rec

    def _wake() -> None:
        rec.updated.set()
        rec.updated = asyncio.Event()

    async def _pump() -> None:
        try:
            async for ev in gen:
                if isinstance(ev, dict):
                    if ev.get("type") == "run" and ev.get("run_id"):
                        rec.run_id = str(ev["run_id"])
                        _BG_RUNS_BY_ID[rec.run_id] = rec
                    if len(rec.events) < _BG_RUN_MAX_EVENTS or ev.get("type") in ("done", "error", "cancelled", "usage"):
                        rec.events.append(ev)
                    _wake()
        except asyncio.CancelledError:
            log.info("Background chat run %s cancelled", rec.run_id or session_id)
            raise
        except Exception as exc:  # noqa: BLE001
            log.exception("Unhandled error in detached chat run %s", rec.run_id or session_id)
            rec.events.append({"type": "error", "error_code": "ERR_UNKNOWN", "message": str(exc)})
            _wake()
        finally:
            rec.done = True
            rec.finished_at = time.monotonic()
            _wake()
            try:
                await gen.aclose()
            except Exception as close_exc:  # noqa: BLE001
                log.debug("Generator close ignored for run %s: %s", rec.run_id or session_id, close_exc)

    rec.task = asyncio.create_task(_pump())
    return rec


def _sse(gen, session_id: str = ""):
    rec = _start_detached_run(gen, session_id)

    async def stream():
        cursor = 0
        try:
            while True:
                while cursor < len(rec.events):
                    ev = rec.events[cursor]
                    cursor += 1
                    yield f"event: {ev.get('type', 'message')}\ndata: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
                if rec.done:
                    break
                waiter = rec.updated
                if cursor < len(rec.events) or rec.done:
                    continue
                await waiter.wait()
        except (asyncio.CancelledError, GeneratorExit):
            # Client disconnected (e.g., mobile app went to background or network switched).
            # Keep the detached background task running so the AI finishes and persists the full reply.
            return

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class SessionIn(BaseModel):
    title: str | None = None
    mode: str | None = None
    persona_id: str | None = None
    model_id: str | None = None
    memory_strategy: str | None = None
    kb_ids: list[str] | None = None
    settings: dict | None = None
    topic: str | None = None
    reuse_existing: bool | None = None
    incognito: bool | None = None
    archived: int | None = None
    pinned: int | None = None
    meta: dict | None = None
    summary: str | None = None


@router.get("/sessions")
def list_sessions(archived: bool = False, q: str | None = None):
    return sessions.list_sessions(archived, q)


@router.post("/sessions")
def create_session(s: SessionIn):
    d = s.model_dump(exclude_none=True)
    d.pop("archived", None)
    d.pop("pinned", None)
    d.pop("meta", None)
    d.pop("summary", None)
    d["incognito"] = bool(d.pop("incognito", False))
    return sessions.create_session(**d)


@router.get("/sessions/{sid}")
def get_session(sid: str):
    s = sessions.get_session(sid)
    if not s:
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    return s


@router.put("/sessions/{sid}")
def update_session(sid: str, s: SessionIn):
    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    ctxeng.invalidate(sid)
    d = s.model_dump(exclude_none=True)
    d.pop("reuse_existing", None)
    d.pop("incognito", None)
    return sessions.update_session(sid, d)


@router.delete("/sessions/{sid}")
def delete_session(sid: str):
    sessions.delete_session(sid)
    return {"ok": True}


@router.post("/sessions/{sid}/distill-handoff")
async def distill_handoff(sid: str, body: dict | None = None):
    """将源会话与附件精炼为 ~300-420 字结构化承接摘要，供分叉或逻辑梳理新会话节省上下文使用。"""
    b = body or {}
    return await session_end.distill_session_handoff(
        sid,
        upto_message_id=b.get("upto_message_id"),
        focus=str(b.get("focus") or "fork"),
    )


@router.post("/sessions/{sid}/fork")
async def fork(sid: str, body: dict | None = None):
    b = body or {}
    compact = bool(b.get("compact", True))
    distilled_summary = b.get("distilled_summary")
    if compact and not distilled_summary:
        try:
            d = await session_end.distill_session_handoff(
                sid,
                upto_message_id=b.get("upto_message_id"),
                focus="fork",
            )
            distilled_summary = d.get("digest") or None
        except Exception:  # noqa: BLE001
            distilled_summary = None
    return sessions.fork_session(
        sid,
        upto_message_id=b.get("upto_message_id"),
        title=b.get("title"),
        mode=b.get("mode"),
        persona_id=b.get("persona_id"),
        model_id=b.get("model_id"),
        memory_strategy=b.get("memory_strategy"),
        compact=compact,
        distilled_summary=distilled_summary,
    )


@router.get("/sessions/{sid}/subsessions")
def subsessions(sid: str):
    return sessions.list_subsessions(sid)


def _strip_internal_message_meta(row: dict) -> dict:
    """过滤仅供 LLM 线缆重放的隐藏元数据（如 wire_context），防止泄漏给前端 UI 或导出响应。"""
    meta = row.get("meta")
    if isinstance(meta, dict) and "wire_context" in meta:
        clean_meta = {k: v for k, v in meta.items() if k != "wire_context"}
        return {**row, "meta": clean_meta}
    return row


@router.get("/sessions/{sid}/messages")
def messages(sid: str, include_tools: bool = True):
    rows = [_strip_internal_message_meta(r) for r in sessions.list_messages(sid)]
    return rows if include_tools else [r for r in rows if r["role"] in ("user", "assistant")]


@router.get("/sessions/{sid}/export", response_class=PlainTextResponse)
def export(sid: str):
    return sessions.export_markdown(sid)


@router.get("/sessions/{sid}/context")
def context_report(sid: str):
    rep = dict(ctxeng.last_report(sid) or {})
    s = sessions.get_session(sid)
    if s and (s.get("meta") or {}).get("context_usage"):
        rep["context_usage"] = s["meta"]["context_usage"]
    return rep


class LogicDagPatchIn(BaseModel):
    positions: dict[str, dict[str, float]] | None = None
    toggle_edge: str | None = None
    add_edge: dict | None = None
    remove_edge: str | None = None
    add_clip: dict | None = None
    remove_clip: str | None = None
    focus_node_id: str | None = None
    reset_layout: bool = False


class LogicBranchSessionIn(BaseModel):
    node_id: str | None = None
    step_title: str | None = None
    message_id: str | None = None
    quote: str | None = None
    title: str | None = None


class LogicLinkSessionIn(BaseModel):
    target_session_id: str
    from_node_id: str | None = None
    label: str | None = None


class CarrySummaryIn(BaseModel):
    summary_markdown: str = ""
    focus_topic: str = ""
    source_session_id: str = ""
    note_path: str = ""
    finalized_chain: dict | None = None
    ask_ai_opening: bool = True


from ..harness import logic_chain

# 兼容别名（保留评测集与内部测试调用入口）
_build_session_logic_dag = logic_chain.build_session_logic_dag
_summarize_session_for_cross_link = logic_chain.summarize_session_for_cross_link


@router.get("/sessions/{sid}/logic-chain")
def get_session_logic_chain(sid: str):
    """纯只读查询当前会话的知识逻辑链（严禁在 GET 请求内暗写 SQLite）。"""
    return logic_chain.build_session_logic_dag(sid, persist=False)


@router.post("/sessions/{sid}/carry-summary")
async def carry_summary_to_session(sid: str, body: CarrySummaryIn):
    """总结入库承接：将摘要、渐进追问提示词与已梳理逻辑链持久化到新会话，并产出 AI 首个单步追问。"""
    import asyncio
    from ..providers.base import Message
    from ..providers.registry import llm_for

    s = sessions.get_session(sid)
    if not s:
        raise AppError("ERR_CHAT_TARGET_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})

    topic_lbl = (body.focus_topic or s.get("title") or "本知识点").strip()
    summary_md = (body.summary_markdown or "").strip()
    progressive_rule = (
        "承接总结渐进追问规范：你已拿到上一轮整理好的知识点摘要与定稿逻辑链。"
        "不要一次抛出多道问题或长篇复述；每次只围绕 1 个核心因果、前提条件或薄弱边界提出 1 个简短追问，"
        "等学习者用自己的话说清楚后再推进下一个点。用平实老师口吻提问，不编造逻辑链里没有的内容。"
    )

    # 归一化并保存已梳理逻辑链（若未显式传入且有源会话，自动从源会话抓取）
    fin_chain = body.finalized_chain if isinstance(body.finalized_chain, dict) else None
    if (not fin_chain or not fin_chain.get("nodes")) and body.source_session_id:
        try:
            src_dag = logic_chain.build_session_logic_dag(body.source_session_id, persist=False)
            if src_dag.get("nodes"):
                fin_chain = {
                    "topic": topic_lbl,
                    "finalized": True,
                    "nodes": [
                        {
                            "id": n.get("id"),
                            "stage": n.get("stage", "core"),
                            "relation": n.get("relation", "已梳理定稿"),
                            "title": n.get("title", ""),
                            "summary": n.get("summary", ""),
                            "x": n.get("x", 44),
                            "y": n.get("y", 28),
                            "finalized": True,
                        }
                        for n in (src_dag.get("nodes") or [])[:12]
                    ],
                    "edges": [
                        {"from": e.get("from"), "to": e.get("to"), "label": e.get("label", "定稿递进"), "wire_kind": e.get("wire_kind", "main"), "active": True}
                        for e in (src_dag.get("edges") or [])[:20]
                        if e.get("active", True)
                    ],
                }
        except Exception:  # noqa: BLE001
            fin_chain = None
    if not fin_chain or not fin_chain.get("nodes"):
        fin_chain = {
            "topic": topic_lbl,
            "finalized": True,
            "nodes": [
                {
                    "id": "fin_seed_1",
                    "stage": "core",
                    "relation": "定稿总结",
                    "title": topic_lbl[:32],
                    "summary": summary_md.replace("#", "").replace("\n", " ").strip()[:88],
                    "x": 44,
                    "y": 28,
                    "finalized": True,
                }
            ],
            "edges": [],
        }

    settings = dict(s.get("settings") or {})
    old_ci = str(settings.get("custom_instructions") or "").strip()
    if progressive_rule not in old_ci:
        settings["custom_instructions"] = f"{old_ci}\n\n{progressive_rule}".strip() if old_ci else progressive_rule

    meta = dict(s.get("meta") or {})
    meta["carried_summary_from"] = body.source_session_id or meta.get("carried_summary_from") or ""
    meta["parent_session_id"] = body.source_session_id or meta.get("parent_session_id") or ""
    meta["carried_note_path"] = body.note_path or ""
    meta["focus_topic"] = topic_lbl
    meta["summary_finalized"] = True
    meta["finalized_logic_chain"] = fin_chain

    short_summary = summary_md[:600] if summary_md else f"主题：{topic_lbl}"
    sessions.update_session(sid, {"summary": short_summary, "settings": settings, "meta": meta})
    ctxeng.invalidate(sid)

    # 生成 AI 首个渐进追问（优先实时调用模型，离线/超时则平滑回退到定制单步追问）
    ai_followup = ""
    if body.ask_ai_opening and summary_md:
        try:
            llm = llm_for("tutor")
            if llm.model.get("provider") != "mock":
                from ..harness import assembler
                node_titles = " → ".join(str(n.get("title") or "") for n in (fin_chain.get("nodes") or [])[:6] if n.get("title"))
                assembled = assembler.build_scenario_prompt(
                    "logic_chain",
                    task_payload=(
                        f"主题：{topic_lbl}\n"
                        "请只提出第 1 个简短、聚焦机制或薄弱边界的渐进式追问（不超过 90 字，只问 1 个问题，不要长篇复述摘要）。"
                    ),
                    slots={"logic_dag": node_titles or topic_lbl, "summary": summary_md},
                    session_settings=settings,
                    include_learner=True,
                    subject=topic_lbl,
                    mode="tutor",
                    extra_instructions=progressive_rule,
                )
                ai_followup = (
                    await asyncio.wait_for(
                        llm.text(
                            assembled.user_prompt,
                            system=assembled.system_static,
                            system_dynamic=assembled.system_dynamic,
                            purpose="tutor",
                            session_id=sid,
                        ),
                        timeout=12.0,
                    )
                ).strip()
        except Exception:  # noqa: BLE001
            ai_followup = ""

    if not ai_followup:
        ai_followup = (
            f"我们先从最关键的一步开始核对：用你自己的话简短说说，{topic_lbl} 里最容易踩坑的前提条件或边界是什么？"
        )
    else:
        from ..harness import expression
        ai_followup, _ = expression.sanitize_learner_text(ai_followup, user_text=topic_lbl)

    note_hint = f"\n\n> 已保存 Markdown 笔记：`{body.note_path}` · 已保留定稿逻辑链（{len(fin_chain.get('nodes') or [])} 个节点）" if body.note_path else f"\n\n> 已保留定稿逻辑链（{len(fin_chain.get('nodes') or [])} 个节点）"
    opening_md = (
        f"### 已承接上一轮学习摘要 · {topic_lbl}\n\n"
        f"{summary_md[:1600]}"
        f"{note_hint}\n\n---\n\n"
        f"**下一步思考**：{ai_followup}"
    )
    msg = sessions.add_message(
        sid,
        "assistant",
        opening_md,
        meta={
            "carried_summary_seed": True,
            "source_session_id": body.source_session_id,
            "note_path": body.note_path,
            "summary_finalized": True,
        },
    )
    dag = logic_chain.build_session_logic_dag(sid, persist=True)
    return {"ok": True, "session": sessions.get_session(sid), "message": msg, "logic_chain": dag}


@router.post("/sessions/{sid}/branch-session")
def branch_logic_to_new_session(sid: str, body: LogicBranchSessionIn):
    return logic_chain.branch_logic_to_new_session(
        sid,
        node_id=body.node_id,
        step_title=body.step_title,
        quote=body.quote,
        message_id=body.message_id,
        title=body.title,
    )


@router.post("/sessions/{sid}/link-session")
def link_existing_session(sid: str, body: LogicLinkSessionIn):
    return logic_chain.link_existing_session(
        sid,
        target_session_id=body.target_session_id,
        from_node_id=body.from_node_id,
        label=body.label,
    )


@router.delete("/sessions/{sid}/link-session/{other_sid}")
def unlink_related_session(sid: str, other_sid: str):
    return logic_chain.unlink_related_session(sid, other_sid)


@router.put("/sessions/{sid}/logic-chain")
def patch_session_logic_chain(sid: str, body: LogicDagPatchIn):
    return logic_chain.patch_session_logic_chain(
        sid,
        positions=body.positions,
        toggle_edge=body.toggle_edge,
        add_edge=body.add_edge,
        remove_edge=body.remove_edge,
        add_clip=body.add_clip,
        remove_clip=body.remove_clip,
        focus_node_id=body.focus_node_id,
        reset_layout=body.reset_layout,
    )


_IMAGE_EXTS = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}
_CODE_TEXT_EXTS = {
    ".py", ".c", ".cpp", ".cc", ".h", ".hpp", ".js", ".mjs", ".ts", ".tsx", ".jsx",
    ".sql", ".java", ".rs", ".go", ".sh", ".bat", ".ps1", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".tex", ".log", ".xml", ".svg", ".css",
}
_MAX_UPLOAD_BYTES = 16 * 1024 * 1024


@router.post("/upload-attachment")
async def upload_attachment(request: Request) -> dict:
    """解析聊天框拍照/图片上传或文档/代码文件上传（返回图片 DataURL 或抽取后的文本）。"""
    ctype = request.headers.get("content-type", "")
    if not ctype.startswith("multipart/form-data"):
        raise AppError("ERR_CHAT_UPLOAD_MULTIPART_REQUIRED", status_code=400)
    form = await request.form()
    uploads = [v for key in ("file", "files") for v in form.getlist(key) if hasattr(v, "read") and hasattr(v, "filename")]
    if not uploads:
        raise AppError("ERR_CHAT_UPLOAD_MISSING", status_code=400)

    items: list[dict] = []
    errors: list[dict] = []
    first_exc: Exception | None = None
    for up in uploads:
        fname = ingest.safe_basename(up.filename) or "upload.bin"
        ext = ingest.file_ext(fname)
        raw_mime = (up.content_type or "").split(";")[0].strip().lower()
        try:
            data = await up.read(_MAX_UPLOAD_BYTES + 1)
            if len(data) > _MAX_UPLOAD_BYTES:
                raise DomainValueError("ERR_FILE_TOO_LARGE", status_code=400, params={"max_mb": 16})
            if not data:
                raise DomainValueError("ERR_CHAT_UPLOAD_EMPTY", status_code=400)

            if raw_mime.startswith("image/") or ext in _IMAGE_EXTS:
                mime = raw_mime if raw_mime.startswith("image/") else _IMAGE_EXTS.get(ext, "image/png")
                b64 = base64.b64encode(data).decode("ascii")
                items.append({
                    "kind": "image",
                    "filename": fname,
                    "mime": mime,
                    "size": len(data),
                    "data_url": f"data:{mime};base64,{b64}",
                })
            elif ext in ingest.SUPPORTED_EXTS:
                pages = ingest.extract_text(fname, data)
                full_txt = "\n\n".join(p["text"] for p in pages if p.get("text")).strip()
                items.append({
                    "kind": "document",
                    "filename": fname,
                    "size": len(data),
                    "chars": len(full_txt),
                    "text": full_txt[:32000],
                })
            elif ext in _CODE_TEXT_EXTS or raw_mime.startswith("text/"):
                full_txt = ingest.decode_bytes(data).replace("\r\n", "\n").strip()
                try:
                    from ..harness import code_runner
                    code_runner.mirror_uploaded_file(fname, full_txt)
                except Exception:  # noqa: BLE001
                    pass
                items.append({
                    "kind": "code" if ext in _CODE_TEXT_EXTS else "document",
                    "filename": fname,
                    "size": len(data),
                    "chars": len(full_txt),
                    "text": full_txt[:32000],
                })
            else:
                raise DomainValueError(
                    "ERR_CHAT_UPLOAD_TYPE_UNSUPPORTED",
                    status_code=400,
                    params={"format": ext or raw_mime},
                )
        except ValueError as e:
            if first_exc is None:
                first_exc = e
            err_code = e.error_code if isinstance(e, AppError) else "ERR_INVALID_REQUEST"
            err_params = dict(e.params) if isinstance(e, AppError) else {"reason": str(e)}
            errors.append({
                "filename": fname,
                "error": err_code if isinstance(e, AppError) else str(e),
                "error_code": err_code,
                "params": err_params,
            })
        finally:
            await up.close()

    if not items and errors:
        if first_exc is not None:
            reraise_app_error(first_exc, status_code=400)
        raise AppError(
            str(errors[0].get("error_code") or "ERR_INVALID_REQUEST"),
            status_code=400,
            params=errors[0].get("params") if isinstance(errors[0].get("params"), dict) else None,
        )
    return {"items": items, "errors": errors}


class SendIn(BaseModel):
    content: str = ""
    images: list[str] | None = None
    attachments: list[dict] | None = None
    skills: list[str] | None = None
    logic_parent_id: str | None = None
    quick_toggles: dict[str, bool] | None = None


@router.post("/sessions/{sid}/send")
async def send(sid: str, body: SendIn):
    return _sse(
        agent.run_turn(
            sid,
            body.content,
            images=body.images,
            attachments=body.attachments,
            skills=body.skills,
            logic_parent_id=body.logic_parent_id,
            quick_toggles=body.quick_toggles,
        ),
        session_id=sid,
    )


@router.post("/sessions/{sid}/regenerate")
async def regenerate(sid: str):
    try:
        from ..harness import context as _ctx
        _ctx.invalidate(sid)
    except Exception as exc:  # noqa: BLE001
        log.debug("Context invalidate skipped on regenerate for %s: %s", sid, exc)
    return _sse(agent.run_turn(sid, regenerate=True), session_id=sid)


class EditIn(BaseModel):
    message_id: str
    content: str


@router.post("/sessions/{sid}/edit")
async def edit(sid: str, body: EditIn):
    return _sse(agent.run_turn(sid, body.content, edit_message_id=body.message_id), session_id=sid)


@router.get("/sessions/{sid}/active-run")
def get_session_active_run(sid: str):
    _prune_background_runs()
    rec = _BG_LATEST_BY_SESSION.get(sid)
    if not rec:
        return {"active": False, "run_id": None, "done": True, "events_count": 0}
    return {
        "active": not rec.done,
        "run_id": rec.run_id or None,
        "done": rec.done,
        "events_count": len(rec.events),
    }


@router.get("/runs/{run_id}/events")
def poll_run_events(run_id: str, after: int = 0):
    _prune_background_runs()
    rec = _BG_RUNS_BY_ID.get(run_id)
    if not rec:
        return {
            "found": False,
            "run_id": run_id,
            "session_id": "",
            "done": True,
            "next_cursor": max(0, int(after or 0)),
            "events": [],
        }
    start_idx = max(0, min(int(after or 0), len(rec.events)))
    chunk = rec.events[start_idx : start_idx + 250]
    return {
        "found": True,
        "run_id": rec.run_id,
        "session_id": rec.session_id,
        "done": rec.done,
        "next_cursor": start_idx + len(chunk),
        "events": chunk,
    }


@router.post("/runs/{run_id}/cancel")
async def cancel(run_id: str):
    return {"ok": agent.cancel(run_id)}


class ApproveIn(BaseModel):
    call_id: str
    allow: bool = True
    decision: str | None = None  # approve_once | allow_session | reject


@router.post("/runs/{run_id}/approve")
async def approve(run_id: str, body: ApproveIn):
    return {"ok": agent.approve(run_id, body.call_id, body.allow, decision=body.decision)}


class SteerIn(BaseModel):
    text: str


@router.post("/runs/{run_id}/steer")
async def steer(run_id: str, body: SteerIn):
    """生成中途插话纠偏：将学习者补充要求注入本轮步间队列。"""
    return {"ok": agent.steer(run_id, body.text)}


@router.get("/sessions/{sid}/checkpoints")
def session_checkpoints(sid: str):
    from ..harness import checkpoints
    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    return {"session_id": sid, "by_run": checkpoints.list_session_checkpoints(sid)}


@router.get("/runs/{run_id}/checkpoints")
def run_checkpoints(run_id: str):
    from ..harness import checkpoints
    return {"run_id": run_id, "items": checkpoints.list_run_checkpoints(run_id)}


@router.post("/runs/{run_id}/revert")
def revert_run(run_id: str):
    """一键撤回指定轮次的全部笔记、练习区代码与工程项目文件写操作（字节级无损还原）。"""
    from ..harness import checkpoints
    return checkpoints.revert_run(run_id)


class EndIn(BaseModel):
    style: str | None = None


@router.post("/sessions/{sid}/end")
async def end(sid: str, body: EndIn):
    return await session_end.create_draft(sid, body.style)


class MessageDraftIn(BaseModel):
    message_id: str | None = None
    title: str | None = None
    body: str | None = None
    folder: str | None = None
    subject: str | None = None
    style: str | None = None
    is_idea: bool = False


@router.post("/sessions/{sid}/message-draft")
async def create_message_draft(sid: str, body: MessageDraftIn):
    return await session_end.create_message_draft(
        sid,
        message_id=body.message_id or "",
        title=body.title or "",
        body=body.body or "",
        folder=body.folder or "",
        subject=body.subject or "",
        style_id=body.style,
        is_idea=bool(body.is_idea),
    )


@router.get("/drafts")
def drafts(status: str | None = "pending", session_id: str | None = None):
    from ..learn import drafts as draft_store
    return draft_store.list_drafts(status if status != "all" else None, kind="note", session_id=session_id)


@router.get("/drafts/{did}")
def draft(did: str):
    from ..learn import drafts as draft_store
    d = draft_store.get_draft(did)
    if not d:
        raise AppError("ERR_CHAT_DRAFT_NOT_FOUND", status_code=404, params={"draft_id": did})
    return d


class AcceptIn(BaseModel):
    title: str | None = None
    body: str | None = None
    folder: str | None = None
    subject: str | None = None
    accepted_links: list[int] | None = None
    links: list[dict] | None = None


@router.put("/drafts/{did}")
def update_draft(did: str, body: AcceptIn):
    from ..learn import drafts as draft_store
    try:
        return draft_store.update_draft(
            did,
            body.model_dump(exclude_none=True),
            require_kind="note",
            chat_scope=True,
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/drafts/{did}/restyle")
async def restyle_draft(did: str, body: EndIn):
    try:
        return await session_end.restyle_note_draft(did, body.style or "deep_logic")
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/drafts/{did}/accept")
async def accept(did: str, body: AcceptIn):
    from ..learn import drafts as draft_store
    try:
        res = await draft_store.commit_draft(
            did,
            body.model_dump(exclude_none=True),
            require_kind="note",
            chat_scope=True,
        )
        return res["committed"]
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/drafts/{did}/reject")
def reject(did: str):
    from ..learn import drafts as draft_store
    draft_store.discard_draft(did)
    return {"ok": True}


class SignalIn(BaseModel):
    kind: str                    # quiz_correct | quiz_wrong | lost | easy | recall_good | recall_bad
    concept: str | None = None
    value: float | None = None


class HighlightItem(BaseModel):
    id: str
    text: str
    color: str = "amber"


class MessageHighlightsIn(BaseModel):
    highlights: list[HighlightItem] = []


@router.patch("/messages/{mid}/highlights")
def update_message_highlights(mid: str, body: MessageHighlightsIn):
    """保存学习者在某条回答中划词标黄的重点片段（持久化在 message.meta.highlights，供复习与深度笔记自动引用）。"""
    import re

    m = sessions.get_message(mid)
    if not m:
        raise AppError("ERR_CHAT_MESSAGE_NOT_FOUND", status_code=404, params={"message_id": mid})
    cleaned: list[dict] = []
    seen_txt: set[str] = set()
    for item in (body.highlights or [])[:30]:
        txt = re.sub(r"\s+", " ", str(item.text or "")).strip()[:360]
        if len(txt) < 2 or txt in seen_txt:
            continue
        seen_txt.add(txt)
        cleaned.append({
            "id": str(item.id or f"hl_{len(cleaned) + 1}")[:40],
            "text": txt,
            "color": str(item.color or "amber")[:16],
        })
    meta = dict(m.get("meta") or {})
    meta["highlights"] = cleaned
    sessions.update_message(mid, {"meta": meta})
    return {"ok": True, "message_id": mid, "highlights": cleaned}


class PlanStateIn(BaseModel):
    steps: list[dict] | None = None
    focus: str | None = None
    collapsed: bool | None = None


class PlanStepPatchIn(BaseModel):
    status: str | None = None
    note: str | None = None
    title: str | None = None
    auto_advance: bool = True


@router.get("/sessions/{sid}/plan")
def get_session_plan(sid: str):
    """获取当前会话的多步骤计划状态（<3 步保持隐身 active=False）。"""
    from ..harness import plan_state

    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    return {"session_id": sid, **plan_state.get_plan(sid)}


@router.put("/sessions/{sid}/plan")
def put_session_plan(sid: str, body: PlanStateIn):
    """设置或更新当前会话计划状态（严格遵守 <3 步隐身规则）。"""
    from ..harness import plan_state

    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    try:
        plan = plan_state.set_plan(
            sid,
            steps=body.steps,
            focus=body.focus,
            collapsed=body.collapsed,
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    return {"session_id": sid, **plan}


@router.patch("/sessions/{sid}/plan/steps/{step_id}")
def patch_session_plan_step(sid: str, step_id: str, body: PlanStepPatchIn):
    """更新单个计划步骤状态或备注，完成当前步时自动推进焦点到下一个待办步。"""
    from ..harness import plan_state

    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    try:
        plan = plan_state.update_step(
            sid,
            step_id,
            status=body.status,
            note=body.note,
            title=body.title,
            auto_advance=body.auto_advance,
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    return {"session_id": sid, **plan}


@router.delete("/sessions/{sid}/plan")
def delete_session_plan(sid: str):
    """清空并隐藏当前会话的计划状态。"""
    from ..harness import plan_state

    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    return {"session_id": sid, **plan_state.clear_plan(sid)}


@router.post("/sessions/{sid}/plan/restore")
def restore_session_plan(sid: str, body: dict):
    """从跨端同步会话载荷精确还原已完成、当前焦点与待办步骤。"""
    from ..harness import plan_state

    if not sessions.get_session(sid):
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    try:
        plan = plan_state.restore_plan_from_payload(sid, body or {})
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    return {"session_id": sid, **plan}


@router.post("/sessions/{sid}/compact")
async def compact_session_history(sid: str):
    """手动一键压缩早期对话上下文，释放窗口预算并保持最近核心轮次不断裂。"""
    from ..harness import plan_state as _plan_state

    s = sessions.get_session(sid)
    if not s:
        raise AppError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    rows = sessions.list_messages(sid)
    meta = dict(s.get("meta") or {})
    upto = meta.get("compacted_upto")
    if upto:
        ids = [r["id"] for r in rows]
        if upto in ids:
            rows = rows[ids.index(upto) + 1 :]
    if len(rows) < 4:
        return {"ok": True, "compacted": 0, "summary": _plan_state.strip_plan_marker(s.get("summary") or "")}

    keep_from = max(1, len(rows) - 4)
    while keep_from > 0 and rows[keep_from]["role"] != "user":
        keep_from -= 1
    if keep_from <= 0:
        return {"ok": True, "compacted": 0, "summary": _plan_state.strip_plan_marker(s.get("summary") or "")}

    old = rows[:keep_from]
    prev_sum = _plan_state.strip_plan_marker(s.get("summary") or "")
    summary = await agent.compact_rows(sid, old, prev_summary=prev_sum, timeout=18.0)

    meta["compacted_upto"] = old[-1]["id"]
    stored_sum = _plan_state.preserve_plan_in_summary(sid, summary)
    sessions.update_session(sid, {"summary": stored_sum, "meta": meta})
    ctxeng.invalidate(sid)
    return {"ok": True, "compacted": len(old), "summary": summary}


@router.post("/sessions/{sid}/signal")
def signal(sid: str, body: SignalIn):
    """前端交互信号（小测作答、没听懂、太简单）→ 学习者模型与掌握度。"""
    if sessions.is_incognito_session(sid):
        return {"ok": True, "incognito": True}
    out: dict = {"ok": True}
    try:
        from ..learn import learner
        cid, subject = None, None
        if body.concept:
            try:
                from ..graph import graph
                c = graph.find_concept(body.concept)
                if c:
                    cid, subject = c["id"], c.get("subject")
            except ImportError:
                pass
        learner.record_signal(body.kind, cid, body.value, subject)
        s = sessions.get_session(sid) or {}
        meta = s.get("meta") or {}
        sig = (meta.get("signals") or [])[-9:] + [body.kind]
        meta["signals"] = sig
        sessions.update_session(sid, {"meta": meta})
        out["adapt"] = learner.adapt_state(sig)
        if cid:
            from ..graph import graph
            out["concept"] = graph.get_concept(cid)
    except ImportError:
        pass
    return out
