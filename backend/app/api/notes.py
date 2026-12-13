"""笔记 API：文件树、读写、新建、删除、重命名、frontmatter、反链、搜索、重建索引、Canvas。"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import timedelta
from typing import Any, Callable

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import config
from ..errors import AppError, reraise_app_error
from ..providers.mock import register_mock
from ..providers.registry import llm_for
from ..util import truncate_tokens
from ..vault import store, watcher

log = logging.getLogger("kw.api.notes")
router = APIRouter(prefix="/api/notes", tags=["notes"])


def _call(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """统一错误映射：不存在 → 404，参数错误（含路径穿越）→ 400。"""
    try:
        return fn(*args, **kwargs)
    except store.NoteNotFoundError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_VAULT_NOTE_NOT_FOUND")
    except ValueError as e:
        reraise_app_error(e, status_code=400, default_code="ERR_INVALID_REQUEST")


class WriteIn(BaseModel):
    path: str
    content: str | None = None
    frontmatter: dict | None = None
    body: str | None = None


class CreateIn(BaseModel):
    title: str
    body: str = ""
    folder: str = ""
    frontmatter: dict | None = None


class RenameIn(BaseModel):
    old: str
    new: str


class FolderCreateIn(BaseModel):
    folder: str


class MoveNotesIn(BaseModel):
    paths: list[str]
    target_folder: str = ""


class OrganizePlanIn(BaseModel):
    only_root: bool = False


class OrganizeMoveItem(BaseModel):
    path: str
    target_folder: str


class OrganizeApplyIn(BaseModel):
    moves: list[OrganizeMoveItem] = Field(default_factory=list)


class FrontmatterIn(BaseModel):
    path: str
    changes: dict


class AppendIn(BaseModel):
    path: str
    text: str


class ReindexIn(BaseModel):
    full: bool = True


class CanvasIn(BaseModel):
    path: str
    data: dict = Field(default_factory=dict)


@router.get("/tree")
def get_tree() -> list:
    return store.tree()


@router.get("/list")
def get_list(folder: str | None = None, include_conflicts: bool = True) -> list:
    return _call(store.list_notes, folder, include_conflicts=include_conflicts)


@router.get("/events")
async def stream_note_events(request: Request) -> StreamingResponse:
    """实时推送外部磁盘变更事件（SSE），供笔记编辑器保护未保存脏草稿并按需刷新。"""
    w = watcher.get_watcher()

    async def _gen():
        q = w.subscribe()
        try:
            ready_payload = json.dumps({"ok": True, "watching": w.running}, ensure_ascii=False)
            yield f"event: ready\ndata: {ready_payload}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                if ev is None:
                    break
                ev_type = str(ev.get("type") or "external_note_changed")
                payload = json.dumps(ev, ensure_ascii=False, default=str)
                yield f"event: {ev_type}\ndata: {payload}\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            w.unsubscribe(q)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


def _emit_note_viewed_event(path: str, title: str = "") -> None:
    try:
        clean_p = str(path or "").strip()
        if not clean_p or clean_p.startswith(("_memories/", "_inbox/")) or store.is_private_path(clean_p):
            return
        from ..graph import graph as g
        bound = g.get_note_concepts(clean_p)
        if bound:
            for c in bound:
                g.record_concept_event(c["id"], "note_viewed", {"note_path": clean_p, "source": "note_read"})
        elif title:
            hit = g.find_concept(title)
            if hit:
                g.record_concept_event(hit["id"], "note_viewed", {"note_path": clean_p, "source": "note_read"})
    except Exception:  # noqa: BLE001
        log.warning("Failed to emit note_viewed event for %s", path, exc_info=True)


@router.get("/read")
def read(path: str) -> dict:
    note = _call(store.read_note, path)
    if note is None:
        raise AppError("ERR_VAULT_NOTE_NOT_FOUND", status_code=404, params={"path": path})
    _emit_note_viewed_event(note.get("path") or path, note.get("title") or "")
    return note


def _emit_note_written_event(path: str, title: str = "") -> None:
    try:
        from ..graph import graph as g
        clean_p = str(path or "").strip()
        if not clean_p or clean_p.startswith(("_memories/", "_inbox/")) or store.is_private_path(clean_p):
            return
        bound = g.get_note_concepts(clean_p)
        if bound:
            for c in bound:
                g.record_concept_event(c["id"], "note_written", {"note_path": clean_p})
        elif title:
            # 仅对已存在同名概念回写 note_written，绝不为无 Tag 测试笔记凭空造点
            hit = g.find_concept(title)
            if hit:
                g.record_concept_event(hit["id"], "note_written", {"note_path": clean_p})
    except Exception:  # noqa: BLE001
        log.warning("Failed to emit note_written event for %s", path, exc_info=True)


@router.put("/write")
async def write(body: WriteIn) -> dict:
    res = _call(store.write_note, body.path, body.content, frontmatter=body.frontmatter, body=body.body)
    try:
        from ..graph.auto_link import sync_note_to_graph
        await sync_note_to_graph(res["path"])
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync written note %s to graph", res.get("path"), exc_info=True)
    _emit_note_written_event(res["path"], res.get("title") or "")
    return res


@router.post("/create")
async def create(body: CreateIn) -> dict:
    res = _call(store.create_note, body.title, body.body, body.folder, body.frontmatter)
    try:
        from ..graph.auto_link import sync_note_to_graph
        await sync_note_to_graph(res["path"])
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync created note %s to graph", res.get("path"), exc_info=True)
    _emit_note_written_event(res["path"], body.title or res.get("title") or "")
    return res


@router.post("/append")
async def append(body: AppendIn) -> dict:
    res = _call(store.append_to_note, body.path, body.text)
    try:
        from ..graph.auto_link import sync_note_to_graph
        await sync_note_to_graph(res["path"])
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync appended note %s to graph", res.get("path"), exc_info=True)
    _emit_note_written_event(res["path"], res.get("title") or "")
    return res


@router.delete("")
def delete(path: str) -> dict:
    _call(store.delete_note, path)
    store._invalidate_ctx_cache()
    return {"ok": True}


@router.get("/trash")
def get_trash() -> dict:
    return {"items": store.list_trash()}


class TrashRestoreIn(BaseModel):
    trash_path: str


@router.post("/trash/restore")
async def post_trash_restore(body: TrashRestoreIn) -> dict:
    res = _call(store.restore_from_trash, body.trash_path)
    try:
        from ..graph.auto_link import sync_note_to_graph
        await sync_note_to_graph(res["path"])
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync restored note %s to graph", res.get("path"), exc_info=True)
    return {"ok": True, "note": res}


class ArchiveNoteIn(BaseModel):
    path: str
    archived: bool = True


class PinNoteIn(BaseModel):
    path: str
    pinned: bool = True


@router.post("/archive")
async def post_archive_note(body: ArchiveNoteIn) -> dict:
    note = _call(store.archive_note, body.path, body.archived)
    try:
        from ..graph.auto_link import reconcile_note_removal, sync_note_to_graph
        if body.archived:
            reconcile_note_removal(note["path"])
        else:
            await sync_note_to_graph(note["path"])
    except Exception:  # noqa: BLE001
        log.warning("Failed to reconcile graph on archive toggle for %s", body.path, exc_info=True)
    store._invalidate_ctx_cache()
    return {"ok": True, "archived": bool(body.archived), "note": note}


@router.post("/pin")
def post_pin_note(body: PinNoteIn) -> dict:
    note = _call(store.pin_note, body.path, body.pinned)
    store._invalidate_ctx_cache()
    return {"ok": True, "pinned": bool(body.pinned), "note": note}


@router.post("/rename")
def rename(body: RenameIn) -> dict:
    return _call(store.rename_note, body.old, body.new)


@router.get("/folders")
def get_folders() -> dict:
    return {"folders": store.list_folders()}


@router.post("/folders")
def post_create_folder(body: FolderCreateIn) -> dict:
    return _call(store.create_folder, body.folder)


@router.post("/move")
async def post_move_notes(body: MoveNotesIn) -> dict:
    moved = []
    for p in body.paths:
        res = _call(store.move_note_to_folder, p, body.target_folder)
        moved.append(res)
        try:
            from ..graph.auto_link import sync_note_to_graph
            await sync_note_to_graph(res["path"])
        except Exception:  # noqa: BLE001
            log.warning("Failed to sync moved note %s to graph", res.get("path"), exc_info=True)
    return {"moved": moved, "count": len(moved), "folders": store.list_folders()}


@router.post("/organize-plan")
def post_organize_plan(body: OrganizePlanIn | None = None) -> dict:
    only_root = bool(body.only_root) if body else False
    items = _call(store.suggest_organization, only_root)
    return {"items": items, "folders": store.list_folders()}


@router.post("/organize-apply")
async def post_organize_apply(body: OrganizeApplyIn) -> dict:
    moved = []
    for item in body.moves:
        res = _call(store.move_note_to_folder, item.path, item.target_folder)
        moved.append({"old_path": item.path, "new_path": res["path"], "title": res.get("title")})
        try:
            from ..graph.auto_link import sync_note_to_graph
            await sync_note_to_graph(res["path"])
        except Exception:  # noqa: BLE001
            log.warning("Failed to sync organized note %s to graph", res.get("path"), exc_info=True)
    return {"moved": moved, "count": len(moved), "folders": store.list_folders()}


@router.patch("/frontmatter")
async def patch_frontmatter(body: FrontmatterIn) -> dict:
    res = _call(store.update_frontmatter, body.path, body.changes)
    try:
        from ..graph.auto_link import sync_note_to_graph
        await sync_note_to_graph(res["path"])
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync frontmatter/tag changes to graph for %s", res.get("path"), exc_info=True)
    if isinstance(body.changes, dict) and ("tags" in body.changes or "tag" in body.changes):
        _emit_note_written_event(res["path"], res.get("title") or "")
    return res


@router.get("/backlinks")
def get_backlinks(path: str) -> dict:
    rel_info = _call(store.related_notes_for, path)
    return {
        "path": path,
        "backlinks": _call(store.backlinks, path),
        "unlinked": _call(store.unlinked_mentions, path),
        "outlinks": _call(store.outlinks, path),
        "headings": rel_info.get("headings", []),
        "tags": rel_info.get("tags", []),
        "same_tag_notes": rel_info.get("same_tag_notes", []),
    }


@router.get("/index")
def get_vault_index(include_archived: bool = False) -> dict:
    """返回全库 Obsidian #小标题 与 #标签 互查索引。"""
    return store.vault_index(include_archived=include_archived)


@router.get("/by-tag")
def get_notes_by_tag(tag: str = "") -> dict:
    """按 #标签 互查关联笔记（支持层级标签前缀匹配）。"""
    return store.notes_by_tag(tag)


@router.get("/search")
async def search(q: str = "", mode: str = Query("fts", pattern="^(fts|semantic|hybrid)$"),
                 limit: int = Query(20, ge=1, le=200), include_private: bool = False) -> dict:
    if mode == "semantic":
        results = await store.semantic_search(q, k=limit, include_private=include_private)
    elif mode == "hybrid":
        results = await store.hybrid_search(q, k=limit, include_private=include_private)
    else:
        results = _call(store.search, q, limit, include_private=include_private)
    return {"query": q, "mode": mode, "results": results}


@router.post("/reindex")
def reindex(body: ReindexIn | None = None) -> dict:
    return store.scan(full=body.full if body else True)


@router.get("/canvas")
def get_canvas(path: str | None = None) -> dict:
    """带 path 时读取该画布；不带 path 时返回 ``{canvases: [...]}`` 列表。"""
    if not path:
        return {"canvases": store.list_canvases()}
    return _call(store.read_canvas, path)


@router.put("/canvas")
def put_canvas(body: CanvasIn) -> dict:
    data = _call(store.write_canvas, body.path, body.data)
    return {"ok": True, "path": _call(store._norm_rel, body.path, store.CANVAS_EXT), "data": data}


# ---------------------------------------------------------------- 笔记理解问答与个性化梳理 (A4)
def _mock_note_understand_qs(req) -> str:
    import json
    txt = req.messages[-1].content if req.messages else ""
    m_title = [ln for ln in txt.splitlines() if ln.startswith("笔记标题：")]
    title = m_title[0].split("：", 1)[1].strip() if m_title else "当前知识点"
    return json.dumps({
        "questions": [
            {
                "id": "q1",
                "question": f"用你自己的话解释一下，「{title}」最核心的运转机制或步骤是怎么串起来的？",
                "focus": "机制与因果链条",
            },
            {
                "id": "q2",
                "question": f"如果把「{title}」里的某个前提条件或参数改掉，结果会怎样？为什么不能跳过其中关键那一步？",
                "focus": "边界条件与易混点",
            },
        ]
    }, ensure_ascii=False)


def _mock_note_understand_synth(req) -> str:
    import json
    import re
    txt = req.messages[-1].content if req.messages else ""
    m_title = re.search(r"主题：(.+)", txt)
    title = m_title.group(1).strip() if m_title else "学习梳理"
    qa_pairs = re.findall(r"问题：(.+?)\n用户回答：([\s\S]*?)(?=\n问题：|\Z)", txt)
    corrections = []
    bullets = []
    for q, ans in qa_pairs:
        a_clean = ans.strip() or "（未填写）"
        corrections.append({
            "question": q.strip(),
            "user_answer": a_clean,
            "what_was_right": "你已经抓住了解释这个问题的主干方向。" if len(a_clean) > 6 else "已开始尝试用自己的话组织思路。",
            "need_correction": "可以再补一句「每一步依赖的前提条件与为什么成立」，避免只记结论。",
            "why_correct": "把因果条件写清楚后，遇到变式题或边界条件变化时就不会套错步骤。",
        })
        bullets.append(f"- **关于「{q.strip()[:28]}」**：按我的理解，{a_clean}。这里要特别留意其中的前提条件与因果衔接，确保每一步都说得通为什么成立。")
    md = f"## {title} · 我的理解与梳理\n\n" + "\n".join(bullets) + "\n\n### 关键提醒\n- 回顾时先用自己的话顺一遍机制，再检查边界条件和容易忽略的前提。\n"
    return json.dumps({"corrections": corrections, "synthesis_markdown": md}, ensure_ascii=False)


register_mock("note_understand_qs", _mock_note_understand_qs)
register_mock("note_understand_synth", _mock_note_understand_synth)


class UnderstandQsIn(BaseModel):
    path: str | None = None
    title: str = ""
    content: str = ""


class UnderstandQAItem(BaseModel):
    question: str
    user_answer: str = ""


class UnderstandSynthIn(BaseModel):
    path: str | None = None
    title: str = ""
    content: str = ""
    qa: list[UnderstandQAItem] = Field(default_factory=list)


@router.post("/understand/questions")
async def understand_questions(body: UnderstandQsIn) -> dict:
    if body.path and store.is_private_path(body.path):
        raise AppError("ERR_PRIVATE_VAULT_ISOLATED", status_code=403, params={"path": body.path})
    title = (body.title or "").strip()
    content = (body.content or "").strip()
    if body.path and not content:
        note = _call(store.read_note, body.path)
        if not note:
            raise AppError("ERR_VAULT_NOTE_NOT_FOUND", status_code=404, params={"path": body.path})
        if store.is_private_path(note.get("path")):
            raise AppError("ERR_PRIVATE_VAULT_ISOLATED", status_code=403, params={"path": str(note.get("path") or body.path)})
        title = title or note.get("title") or body.path
        content = note.get("body") or note.get("content") or ""
    if not content:
        raise AppError("ERR_NOTE_CONTENT_EMPTY", status_code=400)
    title = title or "当前笔记"
    from ..harness import assembler, expression

    note_subj = (body.path.split("/")[0] if (body.path and "/" in body.path) else "") or title
    assembled = assembler.build_scenario_prompt(
        "note_understand",
        task_payload=(
            "请阅读下面这份学习笔记/对话内容，提出 2 到 3 个检验真实理解的问答题。\n"
            "要求：\n"
            "1. 不要问死记硬背的填空定义，而要问「你怎么理解这个机制为什么这样设计」「去掉某个条件会怎样」「这几步之间的因果联系是什么」。\n"
            "2. 问题简明自然，适合学生用自己的话回答。\n"
            f"笔记标题：{title}\n"
            '只输出 JSON：{"questions": [{"id": "q1", "question": "问题内容", "focus": "考查的理解角度"}]}'
        ),
        slots={"evidence": content},
        include_learner=True,
        subject=note_subj,
    )
    try:
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        data = await llm_for("quiz").json(assembled.user_prompt, system=sys_full, purpose="note_understand_qs", default=None)
    except Exception:
        data = None
    qs = (data or {}).get("questions") if isinstance(data, dict) else None
    if not isinstance(qs, list) or not qs:
        qs = [
            {"id": "q1", "question": f"用你自己的话讲讲，{title} 的核心机制或步骤是如何运作的？", "focus": "核心机制"},
            {"id": "q2", "question": f"在 {title} 里，哪一步最容易理解偏差或忽略前提条件？为什么？", "focus": "边界与易错点"},
        ]
    else:
        for item in qs:
            if isinstance(item, dict):
                if item.get("question"):
                    item["question"], _ = expression.sanitize_learner_text(str(item["question"]), user_text=title)
                if item.get("focus"):
                    item["focus"], _ = expression.sanitize_learner_text(str(item["focus"]), user_text=title)
    return {"title": title, "questions": qs[:3]}


@router.post("/understand/synthesize")
async def understand_synthesize(body: UnderstandSynthIn) -> dict:
    if body.path and store.is_private_path(body.path):
        raise AppError("ERR_PRIVATE_VAULT_ISOLATED", status_code=403, params={"path": body.path})
    title = (body.title or "").strip()
    content = (body.content or "").strip()
    if body.path and not content:
        note = _call(store.read_note, body.path)
        if not note:
            raise AppError("ERR_VAULT_NOTE_NOT_FOUND", status_code=404, params={"path": body.path})
        if store.is_private_path(note.get("path")):
            raise AppError("ERR_PRIVATE_VAULT_ISOLATED", status_code=403, params={"path": str(note.get("path") or body.path)})
        title = title or note.get("title") or body.path
        content = note.get("body") or note.get("content") or ""
    title = title or "学习梳理"
    qa_text = "\n\n".join(
        f"问题：{item.question}\n用户回答：{item.user_answer.strip() or '（未作答）'}"
        for item in body.qa
    )
    from ..harness import assembler, expression, session_end as _se

    note_subj = (body.path.split("/")[0] if (body.path and "/" in body.path) else "") or title
    assembled = assembler.build_scenario_prompt(
        "note_synthesize",
        task_payload=(
            "学生刚刚针对一份学习内容写出了自己的理解。请你完成两件事：\n"
            "1. 逐题指出他理解准确的地方、需要修正或补充的地方，并讲清楚背后的因果原因。\n"
            "2. 把学生自己的核心直觉、你的修正以及原始学习内容，融合写成一篇**深度因果推演风格**的 Markdown 笔记（绝不写成干瘪的要点清单）：\n"
            "   - 开篇用 `> [!abstract] 核心洞察` 提炼学生自己的理解突破口与底层结构（带 `[[双链]]`）；\n"
            "   - 按因果脉络分章推导（为什么需要 → 核心机制与 LaTeX 公式 `$...$`/`$$...$$` → `> [!example]` 具体算例验证 → 易混对比表或 `> [!info]` 严谨注记）；\n"
            "   - 保留学生自己的理解对答与修正轨迹，结尾用「完整逻辑链」和 `> [!success] 一句话` 收束并附 2–4 个 `#标签`。\n"
            f"主题：{title}\n"
            f"学生的理解作答：\n{truncate_tokens(qa_text, 1800)}\n\n"
            '只输出 JSON（注意 LaTeX 反斜杠转义为 \\\\）：{"corrections": [{"question": "原问题", "user_answer": "学生原话", "what_was_right": "说对的地方", "need_correction": "需要修正/补充之处（若全对可写无需大改）", "why_correct": "为什么这样改"}], "synthesis_markdown": "整理后的完整深度 Markdown 正文"}'
        ),
        slots={"evidence": content},
        include_learner=True,
        subject=note_subj,
    )
    try:
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        res = await llm_for("summarize").complete(
            assembled.user_prompt,
            system=sys_full,
            purpose="note_understand_synth",
            temperature=0.35,
            max_tokens=4096,
            json_mode=True,
        )
        data = _se._repair_and_parse_json(res.text)
    except Exception:
        data = None
    qa_md_section = "\n\n".join(
        f"### Q{i + 1}. {it.question}\n"
        f"> **我的回答**：{it.user_answer.strip() or '（未作答）'}\n"
        for i, it in enumerate(body.qa)
    )
    if not isinstance(data, dict) or not data.get("synthesis_markdown"):
        key_excerpt = truncate_tokens(content, 360).strip()
        data = {
            "corrections": [
                {
                    "question": it.question,
                    "user_answer": it.user_answer,
                    "what_was_right": "已结合自己的话梳理了核心逻辑。",
                    "need_correction": "对照本场讨论核对前提条件与边界情形。",
                    "why_correct": "补齐触发条件能让概念在实战题中稳定迁移。",
                }
                for it in body.qa
            ],
            "synthesis_markdown": (
                f"# {title} · 理解梳理笔记\n\n"
                f"## 核心概念与知识脉络\n\n"
                f"{key_excerpt or f'围绕 {title} 完成本轮对话推演与理解检验。'}\n\n"
                f"## 我的理解与对答记录\n\n"
                f"{qa_md_section}\n\n"
                f"## 掌握进展与待巩固点\n\n"
                f"- 当前状态：已完成对答理解梳理，待结合笔记与变式练习持续巩固。\n"
                f"- 关联概念：`{title}`\n"
            ),
        }
    else:
        md_body = str(data.get("synthesis_markdown") or "").strip()
        md_body, _ = expression.sanitize_learner_text(md_body, user_text=title)
        # 确保最终落库的 Markdown 一定保留学习者答过什么与理解到哪一步的记录
        if "我的理解" not in md_body and "对答记录" not in md_body and qa_md_section:
            md_body = f"{md_body}\n\n## 我的理解与对答记录\n\n{qa_md_section}\n"
        data["synthesis_markdown"] = md_body
        if isinstance(data.get("corrections"), list):
            for c_it in data["corrections"]:
                if isinstance(c_it, dict):
                    for fld in ("what_was_right", "need_correction", "why_correct"):
                        if c_it.get(fld):
                            c_it[fld], _ = expression.sanitize_learner_text(str(c_it[fld]), user_text=title)
    try:
        from ..graph import graph as g
        g.record_event_by_name(title, "dialogue_understood", {"path": body.path or ""})
    except Exception:  # noqa: BLE001
        log.warning("Failed to record dialogue_understood event for %s", title, exc_info=True)
    return {
        "title": title,
        "corrections": data.get("corrections") or [],
        "synthesis_markdown": data.get("synthesis_markdown") or "",
    }


class NoteReviewIn(BaseModel):
    path: str
    days: int | None = None  # 1 | 3 | 7 | 30
    mastery_state: str | None = None  # new | learning | review | mastered
    mastery: float | None = None
    source: str | None = None


@router.post("/review")
def review_note(body: NoteReviewIn) -> dict:
    """更新笔记 4 态掌握状态（显式手标统一走 user_manual_mastery）及 +1/+3/+7/+30 天下次复习日期。"""
    from ..graph import graph as g

    today_logical = config.logical_today()
    changes: dict[str, Any] = {"last_reviewed": today_logical.isoformat()}
    explicit_manual = body.mastery_state in ("new", "learning", "review", "mastered") or body.mastery is not None
    eff_mastery: float | None = None
    if body.mastery is not None:
        eff_mastery = round(max(0.0, min(1.0, float(body.mastery))), 3)
        changes["mastery"] = eff_mastery
        if body.mastery_state in ("new", "learning", "review", "mastered"):
            changes["status"] = body.mastery_state
        else:
            changes["status"] = "mastered" if eff_mastery >= g.MASTERED_AT else "learning" if eff_mastery > 0 else "new"
    elif body.mastery_state in ("new", "learning", "review", "mastered"):
        changes["status"] = body.mastery_state
        eff_mastery = g.STATUS_DEFAULT_MASTERY[body.mastery_state]
        changes["mastery"] = eff_mastery

    if changes.get("status") == "mastered":
        changes["next_review"] = ""
    elif body.days is not None and body.days > 0:
        changes["next_review"] = (today_logical + timedelta(days=int(body.days))).isoformat()
        if "status" not in changes:
            changes["status"] = "review"
    updated = _call(store.update_frontmatter, body.path, changes)
    # 统一经 record_concept_event 同步主关联概念：显式手标走 user_manual_mastery，仅排期走 deferred（不突破 0.72 封顶）
    concept_res = None
    try:
        matched_c = g.find_primary_concept_for_note(body.path, str(updated.get("title") or ""))
        if matched_c:
            if explicit_manual and eff_mastery is not None:
                concept_res = g.record_concept_event(
                    matched_c["id"],
                    "user_manual_mastery",
                    {
                        "mastery": eff_mastery,
                        "status": changes.get("status"),
                        "source": str(body.source or "notes_manual").strip() or "notes_manual",
                        "note_path": body.path,
                    },
                )
            elif body.days is not None and body.days > 0:
                concept_res = g.record_concept_event(
                    matched_c["id"],
                    "deferred",
                    {"note_path": body.path, "days": int(body.days), "source": "notes_schedule"},
                )
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync reviewed note %s to concept graph", body.path, exc_info=True)
    return {"ok": True, "path": body.path, "changes": changes, "note": updated, "concept": concept_res}
