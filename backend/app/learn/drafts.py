"""统一 AI 产物草稿箱（Staging Drafts Box）：唯一事实源 `study_drafts`。

所有 AI 生成的新笔记（kind='note'）、复习闪卡（kind='card'）与练习题（kind='question'）
一律先暂存至 `study_drafts`，必须经学习者预览、按需编辑/切换体裁并批准后才正式入库。
"""
from __future__ import annotations

import json
import logging
from typing import Any

from .. import config, db
from ..errors import DomainValueError

log = logging.getLogger("kw.learn.drafts")

VALID_KINDS = ("note", "card", "question", "graph_patch")
_STATUS_ALIASES = {
    "pending": "pending",
    "committed": "committed",
    "accepted": "committed",
    "discarded": "discarded",
    "rejected": "discarded",
}


def normalize_status(status: str | None) -> str | None:
    if status is None:
        return None
    s = str(status).strip().lower()
    if not s or s == "all":
        return None
    return _STATUS_ALIASES.get(s, s)


def _extract_session_id(payload: dict[str, Any], source_ref: str) -> str | None:
    sid = str(payload.get("session_id") or "").strip()
    if sid:
        return sid
    ref = str(source_ref or "").strip()
    if ref.startswith("session:"):
        body = ref[len("session:"):]
        return body.split("#", 1)[0].strip() or None
    return None


def _decode_study_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    try:
        pl = json.loads(row.get("payload_json") or "{}")
        if not isinstance(pl, dict):
            pl = {}
    except Exception:  # noqa: BLE001
        pl = {}
    source_ref = str(row.get("source_ref") or "")
    sid = _extract_session_id(pl, source_ref)
    return {
        "id": row["id"],
        "kind": row["kind"],
        "title": row["title"],
        "payload": pl,
        "source_type": str(row.get("source_type") or ""),
        "source_ref": source_ref,
        "session_id": sid,
        "status": row["status"],
        "created": row["created"],
        "updated": row.get("updated") or row["created"],
    }


def _decode_legacy_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    pl = config.loads(row.get("payload"), {})
    if not isinstance(pl, dict):
        pl = {}
    sid = row.get("session_id") or pl.get("session_id")
    if sid and "session_id" not in pl:
        pl = {**pl, "session_id": sid}
    src = str(pl.get("source") or "summary")
    st_raw = str(row.get("status") or "pending")
    return {
        "id": row["id"],
        "kind": row.get("kind") or "note",
        "title": str(pl.get("title") or "笔记草稿")[:120],
        "payload": pl,
        "source_type": "chat_message" if src == "chat_message" else "chat_summary",
        "source_ref": f"session:{sid}" if sid else "",
        "session_id": sid,
        "status": normalize_status(st_raw) or "pending",
        "created": row.get("created") or "",
        "updated": row.get("created") or "",
        "_legacy": True,
    }


def create_draft(
    kind: str,
    title: str,
    payload: dict[str, Any],
    source_type: str = "",
    source_ref: str = "",
    *,
    draft_id: str | None = None,
) -> dict[str, Any]:
    k = str(kind or "card").strip().lower()
    if k not in VALID_KINDS:
        raise DomainValueError("ERR_LEARN_DRAFT_KIND_INVALID", params={"kind": str(kind)})
    did = draft_id or f"dr_{db.new_id()[:10]}"
    now = db.now()
    clean_payload = dict(payload or {})
    clean_title = (str(title or "").strip() or "待确认草稿")[:120]
    if k == "card":
        clean_payload.setdefault("front", clean_title)
        clean_payload.setdefault("back", "")
    elif k == "question":
        clean_payload.setdefault("stem", clean_title)
        clean_payload.setdefault("answer", "")
        clean_payload.setdefault("explanation", "")
    elif k == "note":
        clean_payload.setdefault("title", clean_title)
        clean_payload.setdefault("body", "")
        clean_payload.setdefault("style", "style:deep_logic")
    db.insert(
        "study_drafts",
        {
            "id": did,
            "kind": k,
            "title": clean_title,
            "payload_json": json.dumps(clean_payload, ensure_ascii=False),
            "source_type": str(source_type or "")[:40],
            "source_ref": str(source_ref or "")[:240],
            "status": "pending",
            "created": now,
            "updated": now,
        },
        replace=True,
    )
    return get_draft(did)  # type: ignore[return-value]


def _attach_source_labels(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """批量将原始 source_ref（如 media:ml_xxx / session:xxx）解析为人类可读 source_label，保留原 source_ref。"""
    if not items:
        return items
    media_ids: list[str] = []
    session_ids: list[str] = []
    for it in items:
        ref = str(it.get("source_ref") or "").strip()
        if ref.startswith("media:"):
            mid = ref[len("media:"):].split("#", 1)[0].strip()
            if mid:
                media_ids.append(mid)
        elif ref.startswith("session:"):
            sid = ref[len("session:"):].split("#", 1)[0].strip()
            if sid:
                session_ids.append(sid)
        elif it.get("session_id"):
            session_ids.append(str(it["session_id"]).strip())

    lesson_titles: dict[str, str] = {}
    if media_ids:
        uniq_mids = list(dict.fromkeys(media_ids))
        ph = ",".join("?" for _ in uniq_mids)
        try:
            for row in db.q(f"SELECT id, title FROM media_lessons WHERE id IN ({ph})", uniq_mids):
                t = str(row.get("title") or "").strip()
                if t:
                    lesson_titles[str(row["id"])] = t
        except Exception:  # noqa: BLE001
            log.debug("Failed resolving media_lessons titles for draft source_label", exc_info=True)

    session_titles: dict[str, str] = {}
    if session_ids:
        uniq_sids = list(dict.fromkeys(session_ids))
        ph = ",".join("?" for _ in uniq_sids)
        try:
            for row in db.q(f"SELECT id, title FROM sessions WHERE id IN ({ph})", uniq_sids):
                t = str(row.get("title") or "").strip()
                if t:
                    session_titles[str(row["id"])] = t
        except Exception:  # noqa: BLE001
            log.debug("Failed resolving session titles for draft source_label", exc_info=True)

    for it in items:
        ref = str(it.get("source_ref") or "").strip()
        stype = str(it.get("source_type") or "").strip().lower()
        pl = it.get("payload") if isinstance(it.get("payload"), dict) else {}
        label = ""
        if ref.startswith("media:") or stype in ("media_note", "media_quiz"):
            mid = ref[len("media:"):].split("#", 1)[0].strip() if ref.startswith("media:") else str(pl.get("lesson_id") or "").strip()
            ltitle = lesson_titles.get(mid) or str(pl.get("lesson_title") or "").strip()
            label = f"网课：{ltitle}" if ltitle else "网课伴学"
        elif ref.startswith("session:") or it.get("session_id"):
            sid = ref[len("session:"):].split("#", 1)[0].strip() if ref.startswith("session:") else str(it.get("session_id") or "").strip()
            stitle = session_titles.get(sid) or str(pl.get("session_title") or "").strip()
            label = f"对话：{stitle}" if stitle else "学习对话"
        elif stype in ("note", "vault", "note_extract"):
            label = "笔记整理"
        elif stype in ("chat_message", "chat_summary"):
            label = "学习对话"
        elif ref:
            label = str(pl.get("lesson_title") or pl.get("session_title") or ref).strip()
        it["source_label"] = label
    return items


def get_draft(draft_id: str) -> dict[str, Any] | None:
    row = db.q1("SELECT * FROM study_drafts WHERE id=?", (draft_id,))
    if row:
        item = _decode_study_row(row)
        return _attach_source_labels([item])[0] if item else None
    legacy = db.q1("SELECT * FROM drafts WHERE id=?", (draft_id,))
    item = _decode_legacy_row(legacy) if legacy else None
    return _attach_source_labels([item])[0] if item else None


def list_drafts(
    status: str | None = "pending",
    *,
    kind: str | None = None,
    session_id: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    norm_status = normalize_status(status)
    sql = "SELECT * FROM study_drafts WHERE 1=1"
    params: list[Any] = []
    if norm_status is not None:
        sql += " AND status=?"
        params.append(norm_status)
    if kind and kind != "all":
        sql += " AND kind=?"
        params.append(kind)
    sql += " ORDER BY created DESC"
    if not session_id:
        sql += " LIMIT ?"
        params.append(max(1, min(500, int(limit))))
    items = [_decode_study_row(r) for r in db.q(sql, params)]
    out: list[dict[str, Any]] = [x for x in items if x is not None]
    seen_ids = {x["id"] for x in out}

    # 兼容读取历史遗留 drafts 表中的旧草稿（新草稿已统一写入 study_drafts）
    if kind in (None, "", "all", "note"):
        leg_rows = db.q("SELECT * FROM drafts ORDER BY created DESC LIMIT 100")
        for lr in leg_rows:
            dec = _decode_legacy_row(lr)
            if not dec or dec["id"] in seen_ids:
                continue
            if norm_status is not None and dec["status"] != norm_status:
                continue
            out.append(dec)
            seen_ids.add(dec["id"])

    if session_id:
        out = [x for x in out if x.get("session_id") == session_id]
    out.sort(key=lambda x: str(x.get("created") or ""), reverse=True)
    return _attach_source_labels(out[: max(1, min(500, int(limit)))])


def update_draft_row(
    draft_id: str,
    *,
    title: str | None = None,
    payload: dict[str, Any] | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    existing = get_draft(draft_id)
    if not existing:
        raise DomainValueError("ERR_LEARN_DRAFT_NOT_FOUND", status_code=404, params={"id": draft_id})
    next_title = (str(title).strip() if title is not None else existing["title"])[:120]
    next_payload = dict(payload) if payload is not None else dict(existing["payload"])
    next_status = normalize_status(status) if status is not None else existing["status"]
    now = db.now()
    with db.tx():
        if existing.get("_legacy"):
            # 将被编辑或状态流转的旧草稿无缝迁移至 study_drafts 并同步旧表状态
            db.insert(
                "study_drafts",
                {
                    "id": draft_id,
                    "kind": existing["kind"],
                    "title": next_title,
                    "payload_json": json.dumps(next_payload, ensure_ascii=False),
                    "source_type": existing.get("source_type") or "chat_summary",
                    "source_ref": existing.get("source_ref") or "",
                    "status": next_status or "pending",
                    "created": existing.get("created") or now,
                    "updated": now,
                },
                replace=True,
            )
            legacy_st = "accepted" if next_status == "committed" else ("rejected" if next_status == "discarded" else "pending")
            db.update("drafts", "id", draft_id, {"status": legacy_st, "payload": config.dumps(next_payload)})
        else:
            db.exec(
                "UPDATE study_drafts SET title=?, payload_json=?, status=?, updated=? WHERE id=?",
                (next_title, json.dumps(next_payload, ensure_ascii=False), next_status or "pending", now, draft_id),
            )
    return get_draft(draft_id)  # type: ignore[return-value]


def sanitize_draft_links(raw_links: list[Any]) -> list[dict[str, Any]]:
    """规范化用户编辑或 AI 生成的草稿知识脉络关联列表（去自环、去空端点）。"""
    clean_links: list[dict[str, Any]] = []
    for item in raw_links:
        if not isinstance(item, dict):
            continue
        src = str(item.get("from") or "").strip()
        dst = str(item.get("to") or "").strip()
        if not src or not dst or src == dst:
            continue
        clean_links.append({
            "from": src,
            "to": dst,
            "type": str(item.get("type") or "similar").strip(),
            "reason": str(item.get("reason") or "").strip(),
            "confidence": float(item.get("confidence", 0.85) or 0.85),
            "origin": str(item.get("origin") or "user"),
        })
    return clean_links


def update_draft(
    draft_id: str,
    fields: dict[str, Any] | None = None,
    *,
    require_kind: str | None = None,
    chat_scope: bool = False,
) -> dict[str, Any]:
    """统一更新待审草稿（/api/learn/drafts 与 /api/chat/drafts 共用单一校验、links 清洗与会话引用同步）。"""
    existing = get_draft(draft_id)
    if not existing:
        if chat_scope:
            raise DomainValueError("ERR_CHAT_DRAFT_NOT_PENDING", params={"draft_id": draft_id})
        raise DomainValueError("ERR_LEARN_DRAFT_NOT_FOUND", status_code=404, params={"id": draft_id})
    if existing["status"] != "pending":
        if chat_scope:
            raise DomainValueError("ERR_CHAT_DRAFT_NOT_PENDING", params={"draft_id": draft_id})
        raise DomainValueError("ERR_LEARN_DRAFT_ALREADY_PROCESSED", status_code=400, params={"id": draft_id})
    if require_kind and existing.get("kind") != require_kind:
        if chat_scope and require_kind == "note":
            raise DomainValueError("ERR_CHAT_DRAFT_NOT_NOTE", params={"draft_id": draft_id})
        raise DomainValueError("ERR_LEARN_DRAFT_KIND_INVALID", params={"kind": str(existing.get("kind") or "")})

    ed = dict(fields or {})
    pl = dict(existing.get("payload") or {})
    prev_body = pl.get("body")
    orig_folder = str(pl.get("folder") or "").strip()
    orig_subject = str(pl.get("subject") or "").strip()
    ed_payload = ed.get("payload") if isinstance(ed.get("payload"), dict) else {}
    if ed_payload:
        pl.update(ed_payload)
    for k in (
        "body", "folder", "subject", "style", "style_id", "style_name",
        "front", "back", "stem", "answer", "explanation", "options",
    ):
        if k in ed and ed[k] is not None:
            pl[k] = ed[k]
    if isinstance(ed.get("links"), list):
        pl["links"] = sanitize_draft_links(ed["links"])

    title = str(
        ed.get("title") if ed.get("title") is not None else pl.get("title") or existing["title"]
    )[:120]
    if existing["kind"] == "note":
        pl["title"] = title
        # 修改草稿目标 folder 且未显式指定新 subject（或 subject 仍等于旧值）时，同步修正 subject 及归属旧学科的概念项
        new_folder = str(pl.get("folder") or "").strip()
        explicit_subj = str(ed.get("subject") if "subject" in ed else ed_payload.get("subject") or "").strip()
        if new_folder and new_folder != orig_folder and (not explicit_subj or explicit_subj == orig_subject):
            from ..graph import subjects as _subjects
            synced_subj = _subjects.normalize_subject(new_folder, new_folder) or new_folder
            pl["subject"] = synced_subj
            if isinstance(pl.get("concepts"), list):
                synced_concepts: list[Any] = []
                for c_item in pl["concepts"]:
                    if isinstance(c_item, dict):
                        c_sub = str(c_item.get("subject") or "").strip()
                        if not c_sub or c_sub == orig_subject or c_sub == orig_folder:
                            synced_concepts.append({**c_item, "subject": synced_subj})
                        else:
                            synced_concepts.append(c_item)
                    else:
                        synced_concepts.append(c_item)
                pl["concepts"] = synced_concepts
        if pl.get("body") != prev_body:
            pl["raw_source_body"] = pl.get("body") or ""
            pl["body_edited_by_user"] = True

    updated = update_draft_row(draft_id, title=title, payload=pl)
    if existing["kind"] == "note" and updated.get("session_id"):
        from ..harness import session_end
        session_end.record_session_draft_ref(
            updated["session_id"],
            draft_id,
            title=title,
            style_name=str(pl.get("style_name") or ""),
            status="pending",
            source=str(pl.get("source") or "summary"),
            message_id=str(pl.get("source_message_id") or ""),
        )
    return updated


async def _commit_note_adapter(draft: dict[str, Any], edits: dict[str, Any] | None = None) -> dict[str, Any]:
    from ..harness import session_end
    return await session_end.accept_draft(draft["id"], edits or {})


async def _commit_card_adapter(draft: dict[str, Any], _edits: dict[str, Any] | None = None) -> dict[str, Any]:
    from . import fsrs
    pl = dict(draft.get("payload") or {})
    front = str(pl.get("front") or draft["title"] or "").strip()
    back = str(pl.get("back") or "").strip()
    ref = str(pl.get("ref_id") or draft.get("source_ref") or f"draft:{draft['id']}")
    with db.tx():
        committed = fsrs.new_card(str(pl.get("kind") or "concept"), ref, front, back or "（待你补充回答）")
        update_draft_row(
            draft["id"],
            payload={**pl, "result": {"card_id": committed["id"], "ref_id": ref}},
            status="committed",
        )
    return committed


async def _commit_graph_patch_adapter(draft: dict[str, Any], _edits: dict[str, Any] | None = None) -> dict[str, Any]:
    from ..graph import curator
    pl = dict(draft.get("payload") or {})
    ops = pl.get("ops") if isinstance(pl.get("ops"), list) else []
    committed = curator.apply_graph_patch_ops(ops)
    update_draft_row(
        draft["id"],
        payload={**pl, "result": committed},
        status="committed",
    )
    return committed


async def _commit_question_adapter(draft: dict[str, Any], _edits: dict[str, Any] | None = None) -> dict[str, Any]:
    from . import exercises
    pl = dict(draft.get("payload") or {})
    with db.tx():
        set_id = pl.get("set_id")
        if set_id and not exercises.get_set(str(set_id)):
            set_id = None
        if not set_id:
            target_name = str(pl.get("target_set_name") or "").strip()
            target_src = str(pl.get("target_set_source") or "ai_draft").strip()
            if target_name:
                set_id = exercises.find_or_create_set(target_name, target_src, "经草稿箱审阅确认入库")["id"]
            else:
                sets = exercises.list_sets()
                set_id = sets[0]["id"] if sets else exercises.create_set("AI 确认入库题集", "ai_draft", "经草稿箱审阅确认入库")["id"]
        src_val = str(pl.get("source") or draft.get("source_ref") or "ai_draft")
        committed = exercises.add_question(
            set_id=set_id,
            stem=str(pl.get("stem") or draft["title"] or "").strip(),
            qtype=str(pl.get("qtype") or "short"),
            options=pl.get("options"),
            answer=str(pl.get("answer") or ""),
            explanation=str(pl.get("explanation") or ""),
            concepts=pl.get("concepts") or ([pl["concept"]] if pl.get("concept") else None),
            difficulty=float(pl.get("difficulty", 0.5) if pl.get("difficulty") is not None else 0.5),
            source=src_val,
            source_url=str(pl.get("source_url") or ""),
            verified=int(pl.get("verified") or 0),
        )
        update_draft_row(
            draft["id"],
            payload={**pl, "result": {"question_id": committed["id"], "set_id": committed["set_id"]}},
            status="committed",
        )
    return committed


_COMMIT_ADAPTERS = {
    "note": _commit_note_adapter,
    "card": _commit_card_adapter,
    "graph_patch": _commit_graph_patch_adapter,
    "question": _commit_question_adapter,
}


async def commit_draft(
    draft_id: str,
    edits: dict[str, Any] | None = None,
    *,
    require_kind: str | None = None,
    chat_scope: bool = False,
) -> dict[str, Any]:
    """统一提交单条待审草稿（按类型分派至 4 个内部 commit adapter）。"""
    draft = get_draft(draft_id)
    if not draft or draft["status"] != "pending":
        if chat_scope:
            raise DomainValueError("ERR_CHAT_DRAFT_NOT_PENDING", params={"draft_id": draft_id})
        raise DomainValueError("ERR_LEARN_DRAFT_PENDING_NOT_FOUND", status_code=404, params={"id": draft_id})
    if require_kind and draft.get("kind") != require_kind:
        if chat_scope and require_kind == "note":
            raise DomainValueError("ERR_CHAT_DRAFT_NOT_NOTE", params={"draft_id": draft_id})
        raise DomainValueError("ERR_LEARN_DRAFT_KIND_INVALID", params={"kind": str(draft.get("kind") or "")})

    kind = str(draft["kind"])
    adapter = _COMMIT_ADAPTERS.get(kind)
    if adapter is None:
        raise DomainValueError("ERR_LEARN_DRAFT_KIND_INVALID", params={"kind": kind})

    # 非笔记草稿如携带编辑字段先原地落盘；笔记草稿把 accepted_links/edits 交给 note adapter 一步完成
    if edits and kind != "note":
        update_draft(draft_id, edits, require_kind=require_kind, chat_scope=chat_scope)
        draft = get_draft(draft_id)  # type: ignore[assignment]
    committed = await adapter(draft, edits if kind == "note" else None)  # type: ignore[arg-type]
    return {"id": draft_id, "kind": kind, "committed": committed}


async def commit_batch(
    *,
    ids: list[str] | None = None,
    kind: str | None = None,
) -> dict[str, Any]:
    """按创建时间顺序批量提交待审草稿。"""
    kind_filter = kind if kind and kind != "all" else None
    pending = list_drafts("pending", kind=kind_filter, limit=500)
    if ids is not None:
        wanted = set(ids)
        pending = [d for d in pending if d["id"] in wanted]
    pending.reverse()
    items = [await commit_draft(d["id"]) for d in pending]
    return {"ok": True, "committed_count": len(items), "items": items}


def discard_draft(draft_id: str) -> bool:
    """丢弃待审草稿（仅当状态为 pending 时执行），并同步清理对应会话的 draft_refs。"""
    d = get_draft(draft_id)
    if not d or d["status"] != "pending":
        return False
    update_draft_row(draft_id, status="discarded")
    if d.get("kind") == "note" and d.get("session_id"):
        from ..harness import session_end
        session_end.record_session_draft_ref(d["session_id"], draft_id, status="rejected")
    return True


def discard_batch(
    *,
    ids: list[str] | None = None,
    kind: str | None = None,
) -> dict[str, Any]:
    """批量丢弃待审草稿。"""
    kind_filter = kind if kind and kind != "all" else None
    pending = list_drafts("pending", kind=kind_filter, limit=500)
    if ids is not None:
        wanted = set(ids)
        targets = [d for d in pending if d["id"] in wanted]
    else:
        targets = pending
    discarded_ids = [d["id"] for d in targets if discard_draft(d["id"])]
    return {"ok": True, "discarded_count": len(discarded_ids), "ids": discarded_ids}
