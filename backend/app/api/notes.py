"""笔记 API：文件树、读写、新建、删除、重命名、frontmatter、反链、搜索、重建索引、Canvas。"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import re
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile

from .. import config, db, util
from ..errors import AppError, reraise_app_error
from ..providers.mock import register_mock
from ..providers.registry import llm_for
from ..rag import ingest
from ..util import truncate_tokens
from ..vault import curator_ops as vault_curator
from ..vault import importer as vault_importer
from ..vault import store, watcher

log = logging.getLogger("kw.api.notes")
router = APIRouter(prefix="/api/notes", tags=["notes"])


def _call(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """统一错误映射：不存在 → 404，保留结构化 AppError 状态码（400/403/404/409），参数错误（含路径穿越）→ 400。"""
    try:
        return fn(*args, **kwargs)
    except store.NoteNotFoundError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_VAULT_NOTE_NOT_FOUND")
    except AppError as e:
        reraise_app_error(e, default_code="ERR_INVALID_REQUEST", default_status=400)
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


class FolderRenameIn(BaseModel):
    old: str
    new: str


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
        if not clean_p or store.is_isolated_path(clean_p):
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


def _emit_note_written_event(path: str, title: str = "", *, body_text: str = "") -> None:
    """笔记写入/新建/追加后回写 note_written；实质笔记（>=120 字）补发全量关联概念（concept_notes / note_path / 标题 / 标签）。"""
    try:
        from ..graph import auto_link, graph as g

        clean_p = str(path or "").strip()
        if not clean_p or store.is_isolated_path(clean_p):
            return
        note_obj = store.read_note(clean_p)
        eff_body = str(body_text or (note_obj or {}).get("body") or (note_obj or {}).get("content") or "")
        is_substantive = len(eff_body.strip()) >= 120
        eff_title = str(title or (note_obj or {}).get("title") or "").strip()
        ev_payload = {"note_path": clean_p, "substantive": is_substantive}

        recorded: set[str] = set()

        def _record(cid: str | None) -> None:
            s = str(cid or "").strip()
            if s and s not in recorded:
                g.record_concept_event(s, "note_written", ev_payload)
                recorded.add(s)

        # 1) 已经绑定的 concept_notes 与 concepts.note_path 概念
        for c in g.get_note_concepts(clean_p):
            _record(c.get("id"))
        for row in db.q("SELECT id FROM concepts WHERE lower(note_path)=lower(?)", (clean_p,)):
            _record(row.get("id"))

        # 2) 按标题与清洗体裁后缀后的干净标题对齐已有概念（绝不为无 Tag 测试笔记凭空造点）
        clean_title = re.sub(
            r"\s*[·\-—|]\s*(?:康奈尔笔记|深度逻辑笔记|一页纸速记|思维导图笔记|费曼复述笔记|理解梳理笔记|简明结构化大纲|总结笔记)\s*$",
            "",
            eff_title,
        ).strip()
        for cand_name in dict.fromkeys(x for x in (clean_title, eff_title) if x):
            hit = g.find_concept(cand_name)
            if hit:
                _record(hit.get("id"))

        # 3) 实质笔记（正文 >= 120 字）额外按有效知识标签对齐所有已存在概念，消除掌握度长期停滞 15%-16%
        if is_substantive and note_obj:
            fm = note_obj.get("frontmatter") or {}
            folder_subj = clean_p.split("/", 1)[0] if "/" in clean_p else ""
            fb_subj = str(fm.get("subject") or folder_subj or "").strip()[:60] or None
            for raw_tg in note_obj.get("tags") or []:
                spec = auto_link.parse_knowledge_tag(str(raw_tg), fallback_subject=fb_subj)
                if not spec:
                    continue
                hit = g.find_concept(spec["name"], spec.get("subject")) or g.find_concept(spec["name"])
                if hit:
                    _record(hit.get("id"))
    except Exception:  # noqa: BLE001
        log.warning("Failed to emit note_written event for %s", path, exc_info=True)


@router.put("/write")
async def write(body: WriteIn) -> dict:
    res = _call(store.write_note, body.path, body.content, frontmatter=body.frontmatter, body=body.body)
    try:
        from ..graph.auto_link import sync_note_to_graph
        await sync_note_to_graph(res["path"], defer_embed=True)
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync written note %s to graph", res.get("path"), exc_info=True)
    _emit_note_written_event(
        res["path"],
        res.get("title") or "",
        body_text=str(res.get("body") or body.body or body.content or ""),
    )
    return res


@router.post("/create")
async def create(body: CreateIn) -> dict:
    res = _call(store.create_note, body.title, body.body, body.folder, body.frontmatter)
    try:
        from ..graph.auto_link import sync_note_to_graph
        await sync_note_to_graph(res["path"], defer_embed=True)
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync created note %s to graph", res.get("path"), exc_info=True)
    _emit_note_written_event(
        res["path"],
        body.title or res.get("title") or "",
        body_text=str(res.get("body") or body.body or ""),
    )
    return res


@router.post("/import")
async def import_notes(request: Request) -> dict[str, Any]:
    """从本地上传导入一篇或多篇笔记（.md / .markdown / .txt / .docx / .pdf / .html / .csv / .json / .canvas / .zip）。"""
    ctype = (request.headers.get("content-type") or "").lower()
    if not ctype.startswith("multipart/form-data"):
        raise AppError("ERR_KB_UPLOAD_MISSING", status_code=400)

    form = await request.form(max_files=2500, max_fields=2500)
    uploads = [v for key in ("files", "file") for v in form.getlist(key) if isinstance(v, UploadFile)]
    if not uploads:
        raise AppError("ERR_KB_UPLOAD_MISSING", status_code=400)

    folder_raw = form.get("folder")
    folder = folder_raw if isinstance(folder_raw, str) else ""
    preserve_raw = form.get("preserve_structure")
    preserve_structure = str(preserve_raw if preserve_raw is not None else "1").strip().lower() not in ("0", "false", "no")
    conflict_raw = form.get("conflict")
    conflict = str(conflict_raw if isinstance(conflict_raw, str) and conflict_raw.strip() else "rename").strip().lower()
    defer_finalize = str(form.get("defer_finalize") or "0").strip().lower() in ("1", "true", "yes")
    finalize_all = str(form.get("finalize_all") or "0").strip().lower() in ("1", "true", "yes")

    rel_paths: list[str] = []
    rel_raw = form.get("rel_paths")
    if isinstance(rel_raw, str) and rel_raw.strip():
        try:
            parsed_rels = json.loads(rel_raw)
            if isinstance(parsed_rels, list):
                rel_paths = [str(x or "") for x in parsed_rels]
        except ValueError:
            rel_paths = []

    raw_items: list[tuple[str, str, bytes]] = []
    pre_errors: list[dict[str, Any]] = []
    for idx, up in enumerate(uploads):
        fname = up.filename or f"note_{idx + 1}.md"
        rel_hint = rel_paths[idx] if idx < len(rel_paths) and rel_paths[idx] else fname
        try:
            data = await up.read(ingest.MAX_BYTES + 1)
            if len(data) > ingest.MAX_BYTES:
                pre_errors.append({
                    "source": rel_hint,
                    "error_code": "ERR_FILE_TOO_LARGE",
                    "params": {"max_mb": ingest.MAX_BYTES // (1024 * 1024)},
                })
                continue
            raw_items.append((fname, rel_hint, data))
        finally:
            await up.close()

    res = _call(
        vault_importer.import_uploaded_items,
        raw_items,
        target_folder=folder,
        preserve_structure=preserve_structure,
        conflict=conflict,
        defer_relink=defer_finalize,
    )
    if pre_errors:
        res["errors"] = [*pre_errors, *(res.get("errors") or [])]

    imported_list = res.get("imported") or []
    if not defer_finalize and not finalize_all and not imported_list and not (res.get("skipped") or []) and res.get("errors"):
        first_err = res["errors"][0]
        err_code = str(first_err.get("error_code") or "ERR_INVALID_REQUEST")
        err_params = first_err.get("params") if isinstance(first_err.get("params"), dict) else {}
        raise AppError(err_code, status_code=400, params=err_params)

    if not defer_finalize:
        if finalize_all:
            store._relink(None)
        if finalize_all or len(imported_list) > 25:
            try:
                from ..graph.auto_link import sync_vault_and_kb_to_graph
                await sync_vault_and_kb_to_graph(include_kb=False)
            except Exception:  # noqa: BLE001
                log.warning("Failed bulk graph sync after note import", exc_info=True)
        else:
            for item in imported_list:
                if item.get("kind") == "canvas":
                    continue
                imp_path = str(item.get("path") or "").strip()
                if not imp_path:
                    continue
                try:
                    from ..graph.auto_link import sync_note_to_graph
                    await sync_note_to_graph(imp_path, defer_embed=True)
                except Exception:  # noqa: BLE001
                    log.warning("Failed to sync imported note %s to graph", imp_path, exc_info=True)
                _emit_note_written_event(imp_path, str(item.get("title") or ""))

    return res


class VaultAuditIn(BaseModel):
    use_ai: bool = False
    scope_folder: str = ""
    limit: int = Field(default=80, ge=10, le=300)


class VaultCurateApplyIn(BaseModel):
    ops: list[dict[str, Any]] = Field(default_factory=list)
    sync_graph: bool = True


@router.post("/ai-audit")
async def post_vault_ai_audit(body: VaultAuditIn | None = None) -> dict[str, Any]:
    """扫描笔记库：诊断断链/缺失文件、发现未链接提及、清理噪点标签、补齐规范学科并生成结构保护的目录整理方案。"""
    b = body or VaultAuditIn()
    return await vault_curator.audit_vault(
        use_ai=bool(b.use_ai),
        scope_folder=str(b.scope_folder or "").strip(),
        limit=int(b.limit),
    )


@router.post("/ai-apply")
async def post_vault_ai_apply(body: VaultCurateApplyIn) -> dict[str, Any]:
    """原子执行用户确认的断链纠偏、自动补链、噪点清理、学科补齐与目录整理操作，并同步知识网。"""
    return await vault_curator.apply_vault_curation(body.ops, sync_graph=bool(body.sync_graph))


@router.post("/append")
async def append(body: AppendIn) -> dict:
    res = _call(store.append_to_note, body.path, body.text)
    try:
        from ..graph.auto_link import sync_note_to_graph
        await sync_note_to_graph(res["path"], defer_embed=True)
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync appended note %s to graph", res.get("path"), exc_info=True)
    _emit_note_written_event(
        res["path"],
        res.get("title") or "",
        body_text=str(res.get("body") or ""),
    )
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
        await sync_note_to_graph(res["path"], defer_embed=True)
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
            await sync_note_to_graph(note["path"], defer_embed=True)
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


@router.post("/folders/rename")
def post_rename_folder(body: FolderRenameIn) -> dict:
    return _call(store.rename_folder, body.old, body.new)


@router.delete("/folders")
def delete_vault_folder(
    folder: str,
    mode: Literal["empty_only", "move_to_root", "trash"] = "empty_only",
) -> dict:
    return _call(store.delete_folder, folder, mode=mode)


@router.post("/move")
async def post_move_notes(body: MoveNotesIn) -> dict:
    moved = []
    for p in body.paths:
        res = _call(store.move_note_to_folder, p, body.target_folder)
        moved.append(res)
        try:
            from ..graph.auto_link import sync_note_to_graph
            await sync_note_to_graph(res["path"], defer_embed=True)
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
            await sync_note_to_graph(res["path"], defer_embed=True)
        except Exception:  # noqa: BLE001
            log.warning("Failed to sync organized note %s to graph", res.get("path"), exc_info=True)
    return {"moved": moved, "count": len(moved), "folders": store.list_folders()}


@router.patch("/frontmatter")
async def patch_frontmatter(body: FrontmatterIn) -> dict:
    res = _call(store.update_frontmatter, body.path, body.changes)
    try:
        from ..graph.auto_link import sync_note_to_graph
        await sync_note_to_graph(res["path"], defer_embed=True)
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
        data = await llm_for("quiz").json(
            assembled.user_prompt,
            system=assembled.system_static,
            system_dynamic=assembled.system_dynamic,
            purpose="note_understand_qs",
            default=None,
        )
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


def _extract_balanced_json_slice(text: str, start_idx: int, open_ch: str, close_ch: str) -> str | None:
    """在跳过字符串字面量与转义符的前提下提取配对的 JSON 数组/对象切片。"""
    if start_idx < 0 or start_idx >= len(text) or text[start_idx] != open_ch:
        return None
    depth = 0
    in_str = False
    esc = False
    for idx in range(start_idx, len(text)):
        ch = text[idx]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start_idx : idx + 1]
    return None


def _clean_correction_items(items: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if not isinstance(items, list):
        return out
    for it in items:
        if not isinstance(it, dict):
            continue
        cleaned = {
            "question": util.repair_corrupted_latex_text(str(it.get("question") or "")).strip(),
            "user_answer": util.repair_corrupted_latex_text(str(it.get("user_answer") or "")).strip(),
            "what_was_right": util.repair_corrupted_latex_text(str(it.get("what_was_right") or "")).strip(),
            "need_correction": util.repair_corrupted_latex_text(str(it.get("need_correction") or "")).strip(),
            "why_correct": util.repair_corrupted_latex_text(str(it.get("why_correct") or "")).strip(),
        }
        if cleaned["what_was_right"] or cleaned["need_correction"] or cleaned["why_correct"]:
            out.append(cleaned)
    return out


def _decode_json_string_prefix(raw_after_quote: str) -> tuple[str, bool]:
    """从 `"synthesis_markdown": "` 之后提取 JSON 字符串内容；即使在 max_tokens 处截断也能安全解码前缀。

    返回 ``(decoded_text, was_truncated)``。
    """
    end_idx = -1
    bs_run = 0
    for idx, ch in enumerate(raw_after_quote):
        if ch == "\\":
            bs_run += 1
            continue
        if ch == '"' and (bs_run % 2 == 0):
            end_idx = idx
            break
        bs_run = 0

    was_truncated = end_idx < 0
    inner = raw_after_quote[:end_idx] if not was_truncated else raw_after_quote
    if was_truncated:
        # 剔除尾部孤立反斜杠或截断的 \uXXXX 片段
        inner = re.sub(r"\\u[0-9a-fA-F]{0,3}$", "", inner)
        # 若结尾为奇数个反斜杠，剥掉最后一个未闭合反斜杠
        tail_bs = len(inner) - len(inner.rstrip("\\"))
        if tail_bs % 2 == 1:
            inner = inner[:-1]

    decoded = ""
    candidate = util.escape_latex_in_json_strings('"' + inner + '"')
    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, str):
            decoded = parsed
    except ValueError:
        # 容错解码：处理含原始换行或控制字符的截断 JSON 字符串
        safe_inner = candidate[1:-1].replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
        try:
            parsed2 = json.loads('"' + safe_inner + '"')
            if isinstance(parsed2, str):
                decoded = parsed2
        except ValueError:
            decoded = (
                inner.replace("\\r\\n", "\n")
                .replace("\\n", "\n")
                .replace("\\t", "\t")
                .replace('\\"', '"')
                .replace("\\\\", "\\")
            )

    decoded = util.repair_corrupted_latex_text(decoded)
    if was_truncated and decoded:
        # 截去末尾半截残行（如 `"4. **最优路径**：\n - "` 或未闭合粗体/行内公式残段）
        lines = decoded.splitlines()
        while len(lines) > 1:
            last_ln = lines[-1].strip()
            unclosed_bold = last_ln.count("**") % 2 == 1
            unclosed_math = (len(re.findall(r"(?<!\\)\$", last_ln)) % 2 == 1)
            dangling_bullet = bool(re.match(r"^(?:[-*+]|\d+[.)、])\s*$", last_ln))
            if not last_ln or dangling_bullet or unclosed_bold or unclosed_math or (len(last_ln) <= 18 and not last_ln.endswith(("。", "！", "？", ".", "!", "?", "）", ")")) and len("\n".join(lines[:-1])) >= 80):
                lines.pop()
            else:
                break
        decoded = "\n".join(lines).rstrip()
    return decoded, was_truncated


def _salvage_understand_synth_json(raw_text: str) -> dict[str, Any] | None:
    """无损解析或抢救笔记“理解自测与梳理”模型 JSON：
    即便 `synthesis_markdown` 因撞上 `max_tokens` 尾部截断，也能 100% 抢救已闭合的真实 `corrections` 数组与已生成正文。
    """
    from ..harness import session_end as _se

    cleaned = util.strip_thinking(raw_text or "").strip()
    if not cleaned:
        return None
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?[ \t]*\r?\n?", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\r?\n?```\s*$", "", cleaned).strip()

    # 1) 优先标准/容错全量 JSON 解析
    parsed = _se._repair_and_parse_json(cleaned)
    if isinstance(parsed, dict):
        corrs = _clean_correction_items(parsed.get("corrections"))
        md_val = util.repair_corrupted_latex_text(str(parsed.get("synthesis_markdown") or "")).strip()
        if corrs or md_val:
            return {
                "corrections": corrs,
                "synthesis_markdown": md_val,
                "_salvaged": False,
            }

    # 2) 截断抢救：优先完整提取 `"corrections": [...]`
    salvaged_corrs: list[dict[str, str]] = []
    m_corr = re.search(r'"corrections"\s*:\s*\[', cleaned)
    if m_corr:
        arr_slice = _extract_balanced_json_slice(cleaned, m_corr.end() - 1, "[", "]")
        if arr_slice:
            try:
                raw_arr = json.loads(util.escape_latex_in_json_strings(arr_slice))
                salvaged_corrs = _clean_correction_items(raw_arr)
            except ValueError:
                salvaged_corrs = []
        # 若数组本身未闭合或内部局部转义破损，逐个提取所有已闭合的 {...} 批改对象
        if not salvaged_corrs:
            scan_pos = m_corr.end()
            while scan_pos < len(cleaned):
                obj_start = cleaned.find("{", scan_pos)
                if obj_start < 0:
                    break
                obj_slice = _extract_balanced_json_slice(cleaned, obj_start, "{", "}")
                if not obj_slice:
                    break
                try:
                    obj_val = json.loads(util.escape_latex_in_json_strings(obj_slice))
                    salvaged_corrs.extend(_clean_correction_items([obj_val]))
                except ValueError:
                    log.debug("Skipping malformed salvaged correction object at offset %d", obj_start)
                scan_pos = obj_start + len(obj_slice)

    # 3) 截断抢救：提取 `"synthesis_markdown": "..."` 已生成主体 Markdown
    salvaged_md = ""
    m_md = re.search(r'"synthesis_markdown"\s*:\s*"', cleaned)
    if m_md:
        salvaged_md, _ = _decode_json_string_prefix(cleaned[m_md.end() :])

    if salvaged_corrs or len(salvaged_md) >= 40:
        return {
            "corrections": salvaged_corrs,
            "synthesis_markdown": salvaged_md,
            "_salvaged": True,
        }
    return None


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
    from ..harness import assembler, expression

    note_subj = (body.path.split("/")[0] if (body.path and "/" in body.path) else "") or title
    assembled = assembler.build_scenario_prompt(
        "note_synthesize",
        task_payload=(
            "学生刚刚针对一份学习内容写出了自己的理解。请你完成两件事：\n"
            "1. **优先输出完整的 `corrections` 数组**：逐题指出他理解准确的地方、需要修正或补充的地方，并讲清楚背后的因果原因。涉及公式换算或单位（如 `rad/s` 与 `Hz`、`ω=2πf`、二进制位宽、数量级换算）时，点评前后务必核对量纲与换算方向一致，切勿前后自相矛盾。\n"
            "2. 再输出 `synthesis_markdown`：把学生自己的核心直觉、你的修正与关键机制融合写成一篇**精炼紧凑（严格控制在 700–1200 字，绝不机械复写整篇原笔记导致输出截断）**的深度因果梳理 Markdown：\n"
            "   - 开篇用 `> [!abstract] 核心洞察` 提炼学生自己的理解突破口（带 `[[双链]]`）；\n"
            "   - 按因果脉络提炼核心机制、关键 LaTeX 公式（`$...$`/`$$...$$`）与典型边界易错对比；\n"
            "   - 保留学生理解的修正要点，结尾用「完整逻辑链」和 `> [!success] 一句话` 收束，并附 2–4 个具体学科概念标签（不要写占位词 `#标签`）。\n"
            f"主题：{title}\n"
            f"学生的理解作答：\n{truncate_tokens(qa_text, 1800)}\n\n"
            '只输出合法 JSON（注意 LaTeX 反斜杠转义为 \\\\，先写完 corrections 再写 synthesis_markdown）：{"corrections": [{"question": "原问题", "user_answer": "学生原话", "what_was_right": "说对的地方", "need_correction": "需要修正/补充之处（若全对可写无需大改）", "why_correct": "为什么这样改"}], "synthesis_markdown": "700-1200字精炼融合 Markdown 正文"}'
        ),
        slots={"evidence": content},
        include_learner=True,
        subject=note_subj,
    )
    sum_llm = llm_for("summarize")
    model_max_out = int((sum_llm.model or {}).get("max_output") or 0)
    synth_max_tokens = min(8192, max(6144, model_max_out or 6144))
    data: dict[str, Any] | None = None
    try:
        res = await sum_llm.complete(
            assembled.user_prompt,
            system=assembled.system_static,
            system_dynamic=assembled.system_dynamic,
            purpose="note_understand_synth",
            temperature=0.35,
            max_tokens=synth_max_tokens,
            json_mode=True,
        )
        data = _salvage_understand_synth_json(res.text)
        if data is None:
            log.warning(
                "understand_synthesize returned unparseable payload for %s (len=%d)",
                title,
                len(res.text or ""),
            )
    except Exception as exc:  # noqa: BLE001
        log.warning("understand_synthesize LLM call failed for %s: %s", title, exc)
        data = None

    qa_md_section = "\n\n".join(
        f"### Q{i + 1}. {it.question}\n"
        f"> **我的回答**：{it.user_answer.strip() or '（未作答）'}\n"
        for i, it in enumerate(body.qa)
    )
    real_corrs = _clean_correction_items((data or {}).get("corrections")) if isinstance(data, dict) else []
    raw_md = str((data or {}).get("synthesis_markdown") or "").strip() if isinstance(data, dict) else ""

    fallback_used = False
    if real_corrs:
        final_corrs: list[dict[str, Any]] = []
        for c_it in real_corrs:
            item_out = dict(c_it)
            for fld in ("what_was_right", "need_correction", "why_correct"):
                if item_out.get(fld):
                    item_out[fld], _ = expression.sanitize_learner_text(str(item_out[fld]), user_text=title)
            final_corrs.append(item_out)
    else:
        fallback_used = True
        log.warning("understand_synthesize fell back to template corrections for %s", title)
        final_corrs = [
            {
                "question": it.question,
                "user_answer": it.user_answer,
                "what_was_right": "已结合自己的话梳理了核心逻辑。",
                "need_correction": "对照本场讨论核对前提条件与边界情形。",
                "why_correct": "补齐触发条件能让概念在实战题中稳定迁移。",
            }
            for it in body.qa
        ]

    if raw_md:
        md_body, _ = expression.sanitize_learner_text(raw_md, user_text=title)
        if "我的理解" not in md_body and "对答记录" not in md_body and qa_md_section:
            md_body = f"{md_body}\n\n## 我的理解与对答记录\n\n{qa_md_section}\n"
    else:
        key_excerpt = truncate_tokens(content, 360).strip()
        corr_md = "\n\n".join(
            f"- **Q{i + 1}**：准确之处：{c.get('what_was_right', '')}；修正补充：{c.get('need_correction', '')}"
            for i, c in enumerate(final_corrs)
        )
        md_body = (
            f"# {title} · 理解梳理笔记\n\n"
            f"## 核心概念与知识脉络\n\n"
            f"{key_excerpt or f'围绕 {title} 完成本轮对话推演与理解检验。'}\n\n"
            f"## 我的理解与对答记录\n\n"
            f"{qa_md_section}\n\n"
            f"## 批改与待巩固点\n\n"
            f"{corr_md or '- 当前状态：已完成对答理解梳理，待结合笔记与变式练习持续巩固。'}\n"
        )
    try:
        from ..graph import graph as g

        recorded_cids: set[str] = set()
        norm_note_path = str(body.path or "").replace("\\", "/").lstrip("/").strip()
        if norm_note_path:
            for r_cn in db.q(
                "SELECT DISTINCT concept_id FROM concept_notes WHERE lower(note_path)=lower(?)",
                (norm_note_path,),
            ):
                cid = str(r_cn.get("concept_id") or "").strip()
                if cid and cid not in recorded_cids:
                    g.record_concept_event(
                        cid,
                        "dialogue_understood",
                        {"path": norm_note_path, "source": "note_understand"},
                    )
                    recorded_cids.add(cid)
            for r_c in db.q(
                "SELECT id FROM concepts WHERE lower(note_path)=lower(?)",
                (norm_note_path,),
            ):
                cid = str(r_c.get("id") or "").strip()
                if cid and cid not in recorded_cids:
                    g.record_concept_event(
                        cid,
                        "dialogue_understood",
                        {"path": norm_note_path, "source": "note_understand"},
                    )
                    recorded_cids.add(cid)
        clean_title = re.sub(
            r"\s*[·\-—|]\s*(?:康奈尔笔记|深度逻辑笔记|一页纸速记|思维导图笔记|费曼复述笔记|理解梳理笔记|简明结构化大纲|总结笔记)\s*$",
            "",
            str(title or "").strip(),
        ).strip()
        for cand_name in dict.fromkeys(x for x in (clean_title, str(title or "").strip()) if x):
            hit_c = g.find_concept(cand_name)
            if hit_c and hit_c["id"] not in recorded_cids:
                g.record_concept_event(
                    hit_c["id"],
                    "dialogue_understood",
                    {"path": norm_note_path, "source": "note_understand"},
                )
                recorded_cids.add(hit_c["id"])
    except Exception:  # noqa: BLE001
        log.warning("Failed to record dialogue_understood event for %s", title, exc_info=True)
    return {
        "title": title,
        "corrections": final_corrs,
        "synthesis_markdown": md_body,
        "fallback_used": fallback_used,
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


_ASSET_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp|gif);base64,([A-Za-z0-9+/=\s]+)$", re.IGNORECASE)
_ASSET_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,120}$")
_ASSET_MAX_BYTES = 8 * 1024 * 1024


class NoteAssetUploadIn(BaseModel):
    filename: str = Field(default="image.png", max_length=160)
    data_url: str = Field(min_length=16, max_length=12_000_000)


@router.post("/assets")
def upload_note_asset(body: NoteAssetUploadIn) -> dict[str, Any]:
    """Save pasted/dropped note image atomically into vault/_assets and return Markdown link."""
    m = _ASSET_DATA_URL_RE.match((body.data_url or "").strip())
    if not m:
        raise AppError("ERR_INVALID_REQUEST", status_code=400, detail="invalid_image_data_url")
    ext = m.group(1).lower()
    if ext == "jpeg":
        ext = "jpg"
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except Exception as e:
        raise AppError("ERR_INVALID_REQUEST", status_code=400, detail="invalid_base64") from e
    if not raw or len(raw) > _ASSET_MAX_BYTES:
        raise AppError("ERR_INVALID_REQUEST", status_code=400, detail="asset_too_large")

    digest = hashlib.sha256(raw).hexdigest()[:12]
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(body.filename or "image").stem).strip("-")[:32] or "paste"
    safe_name = f"{stem}-{digest}.{ext}"

    assets_dir = config.vault_dir() / "_assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    target = (assets_dir / safe_name).resolve()
    if assets_dir.resolve() not in target.parents:
        raise AppError("ERR_INVALID_REQUEST", status_code=400, detail="invalid_asset_path")

    tmp = assets_dir / f".{safe_name}.tmp"
    tmp.write_bytes(raw)
    tmp.replace(target)
    url = f"/api/notes/assets/{safe_name}"
    return {
        "ok": True,
        "filename": safe_name,
        "rel_path": f"_assets/{safe_name}",
        "url": url,
        "bytes": len(raw),
        "markdown": f"![{stem}]({url})",
    }


@router.get("/assets/{filename}")
def get_note_asset(filename: str):
    """Serve saved image asset from vault/_assets with strict filename validation."""
    if not _ASSET_SAFE_NAME_RE.fullmatch(filename or ""):
        raise AppError("ERR_INVALID_REQUEST", status_code=400, detail="invalid_asset_name")
    assets_dir = (config.vault_dir() / "_assets").resolve()
    target = (assets_dir / filename).resolve()
    if assets_dir not in target.parents or not target.is_file():
        raise AppError("ERR_VAULT_NOTE_NOT_FOUND", status_code=404, detail="asset_not_found")
    return FileResponse(target)
