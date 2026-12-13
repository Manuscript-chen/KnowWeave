"""统一 AI 产物草稿箱（Staging Drafts Box）：唯一事实源 `study_drafts`。

所有 AI 生成的新笔记（kind='note'）、复习闪卡（kind='card'）与练习题（kind='question'）
一律先暂存至 `study_drafts`，必须经学习者预览、按需编辑/切换体裁并批准后才正式入库。
"""
from __future__ import annotations

import json
from typing import Any

from .. import config, db
from ..errors import DomainValueError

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


def get_draft(draft_id: str) -> dict[str, Any] | None:
    row = db.q1("SELECT * FROM study_drafts WHERE id=?", (draft_id,))
    if row:
        return _decode_study_row(row)
    legacy = db.q1("SELECT * FROM drafts WHERE id=?", (draft_id,))
    return _decode_legacy_row(legacy) if legacy else None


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
    return out[: max(1, min(500, int(limit)))]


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


def discard_draft(draft_id: str) -> bool:
    """丢弃待审草稿（仅当状态为 pending 时执行），并同步清理对应会话的 draft_refs。"""
    d = get_draft(draft_id)
    if not d or d["status"] != "pending":
        return False
    update_draft_row(draft_id, status="discarded")
    if d.get("kind") == "note" and d.get("session_id"):
        from ..harness import session_end
        session_end._record_session_draft_ref(d["session_id"], draft_id, status="rejected")
    return True
