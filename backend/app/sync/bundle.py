"""跨端同步数据包导出、隔离路径守卫、恢复前快照与 Vault 冲突管理深模块。"""
from __future__ import annotations

import hashlib
import json
import logging
import posixpath
import re
from datetime import datetime, timezone
from typing import Any

from .. import config, db, net_guard, sync_crypto
from ..errors import AppError
from ..learn import exercises, learner, planner
from ..media import companion as media_companion
from ..rag import kb as kb_mod
from ..vault import store
from .auth import sha256_text

log = logging.getLogger("kw.sync.bundle")

CONFLICT_FILE_RE = re.compile(
    r"^(?P<stem>.+)\.conflict-(?:(?P<device>[A-Za-z0-9_-]+)-)?(?P<ts>\d{8}-\d{6})(?:-\d+)?\.md$",
    re.IGNORECASE,
)


def normalize_utc_iso(raw_ts: Any, fallback_now: bool = True) -> str:
    """将任意 ISO 时间戳统一规整为 UTC `+00:00` 秒级字符串，确保 SQLite 字典序即真实时间序。"""
    if raw_ts is not None and str(raw_ts).strip():
        dt = config.parse_utc_dt(str(raw_ts).strip())
        if dt is not None:
            return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    return db.now() if fallback_now else ""


def parse_utc_dt_safe(raw_ts: Any) -> datetime | None:
    if raw_ts is None:
        return None
    s = str(raw_ts).strip()
    if not s:
        return None
    return config.parse_utc_dt(s)


def normalize_sync_path(raw_path: str | None) -> str:
    s = str(raw_path or "").strip().replace("\\", "/").lstrip("/")
    if not s:
        return ""
    if re.match(r"^[A-Za-z]:", s):
        return ""
    norm = posixpath.normpath(s)
    if norm in ("", ".") or norm.startswith(".."):
        return ""
    return norm


def is_sync_private_note_path(raw_path: str | None) -> bool:
    """判定路径是否在同步出站/入站中被私密目录墙隔离（_private/、配置 private_folders、_memories/、_inbox/、.conflict-）。"""
    clean = normalize_sync_path(raw_path)
    if not clean:
        return True
    low = clean.lower()
    parts = [p for p in low.split("/") if p]
    if low.startswith("_memories/") or "_memories" in parts[:-1] or low == "_memories":
        return True
    if ".conflict-" in low:
        return True
    flags = net_guard.get_privacy_flags()
    if flags["private_vault"]:
        if low.startswith("_inbox/") or "_inbox" in parts[:-1] or low == "_inbox":
            return True
        for pf in flags["private_folders"]:
            pnorm = pf.replace("\\", "/").strip("/").lower()
            if pnorm and (low == pnorm or low.startswith(pnorm + "/") or pnorm in parts[:-1]):
                return True
        try:
            if store.is_private_path(clean):
                return True
        except Exception as exc:  # noqa: BLE001
            log.debug("is_private_path check failed for %s: %s", clean, exc)
    return False


def collect_counts() -> dict[str, int]:
    notes = store.list_notes()
    mem_files = [n for n in notes if n["path"].startswith("_memories/")]
    kb_list = kb_mod.list_kbs()
    doc_cnt = sum(int(k.get("doc_count") or 0) for k in kb_list)
    mem_items = db.q("SELECT COUNT(*) AS n FROM memory_items WHERE valid_to IS NULL")
    mem_cnt = int(mem_items[0]["n"]) if mem_items else 0
    goals = planner.list_goals()
    sets = exercises.list_sets()
    sess_cnt_row = db.q("SELECT COUNT(*) AS n FROM sessions WHERE COALESCE(archived, 0)=0")
    chat_cnt = int(sess_cnt_row[0]["n"]) if sess_cnt_row else 0
    return {
        "notes": len(notes) - len(mem_files),
        "memory_files": len(mem_files),
        "memory_items": mem_cnt,
        "kb_docs": doc_cnt,
        "goals": len(goals),
        "question_sets": len(sets),
        "chat_sessions": chat_cnt,
    }


def build_sync_bundle(since: str | None = None, *, for_local_backup: bool = False) -> dict[str, Any]:
    """构建完整可跨端同步的学习数据包（严格不含任何 API Key / Token / 密码，并自动排除私密文件夹笔记）。"""
    flags = net_guard.get_privacy_flags()
    private_vault = flags["private_vault"]
    all_notes = store.list_notes()
    notes_db_meta = {
        r["path"]: r
        for r in db.q("SELECT path, updated, hash, mtime FROM notes")
    }
    notes_out: list[dict[str, Any]] = []
    for meta in all_notes:
        if is_sync_private_note_path(meta.get("path")):
            continue
        full = store.read_note(meta["path"])
        if not full:
            continue
        content = full.get("content") or ""
        sha256_full = str(full.get("sha256") or hashlib.sha256(content.encode("utf-8")).hexdigest())
        h = sha256_full[:16]
        dbm = notes_db_meta.get(meta["path"]) or {}
        mtime_val = float(full.get("mtime") or dbm.get("mtime") or 0.0)
        upd_iso = normalize_utc_iso(
            dbm.get("updated") or (datetime.fromtimestamp(mtime_val, timezone.utc).isoformat(timespec="seconds") if mtime_val > 0 else ""),
            fallback_now=True,
        )
        parts = meta["path"].split("/")
        folder = parts[0] if len(parts) > 1 else "根目录"
        notes_out.append({
            "path": meta["path"],
            "title": full.get("title") or meta["path"],
            "folder": folder,
            "is_memory": meta["path"].startswith("_memories/"),
            "content": content,
            "body": full.get("body") or content,
            "sha256": sha256_full,
            "hash": h,
            "mtime": mtime_val,
            "updated": upd_iso,
            "size": len(content.encode("utf-8")),
        })

    mem_rows = db.q(
        "SELECT id, strategy, kind, key, content, updated FROM memory_items "
        "WHERE valid_to IS NULL ORDER BY updated DESC LIMIT 300"
    )
    memories_out = [
        {
            "id": r["id"],
            "strategy": r["strategy"],
            "kind": r["kind"],
            "key": r.get("key") or "",
            "content": r.get("content") or "",
            "updated": r.get("updated") or "",
        }
        for r in mem_rows
    ]

    from ..util import stitch_chunks

    kb_list_out: list[dict[str, Any]] = []
    kb_docs_out: list[dict[str, Any]] = []
    for k in kb_mod.list_kbs():
        allow_cloud = bool(k.get("allow_cloud", True))
        if not for_local_backup and private_vault and not allow_cloud:
            continue
        kb_list_out.append({
            "id": k["id"],
            "name": k["name"],
            "description": k.get("description") or "",
            "doc_count": int(k.get("doc_count") or 0),
            "chunk_count": int(k.get("chunk_count") or 0),
            "allow_cloud": allow_cloud,
            "contextual": bool(k.get("contextual", False)),
            "chunk_size": int(k.get("chunk_size") or 600),
        })
        for d in kb_mod.list_documents(k["id"]):
            chunks = db.q("SELECT text, page FROM chunks WHERE doc_id=? ORDER BY ord ASC", (d["id"],))
            full_text = stitch_chunks([c["text"] for c in chunks if c.get("text")])
            kb_docs_out.append({
                "kb_id": k["id"],
                "kb_name": k["name"],
                "doc_id": d["id"],
                "title": d.get("title") or "未命名资料",
                "source": d.get("source") or "",
                "added": d.get("added") or "",
                "chars": int(d.get("chars") or len(full_text)),
                "chunk_count": int(d.get("chunk_count") or len(chunks)),
                "text": full_text,
            })

    # 同步音视频课程元数据、字幕、章节与时间戳笔记（不含体积巨大的原始 mp4 二进制）
    media_lessons_out: list[dict[str, Any]] = []
    try:
        for r in db.q("SELECT * FROM media_lessons ORDER BY updated DESC"):
            hl = media_companion.hydrate_lesson(r)
            if hl:
                media_lessons_out.append(hl)
    except Exception as exc:  # noqa: BLE001
        log.debug("Skipping media_lessons export in sync bundle: %s", exc)

    # 导出最近 30 条活跃会话与对话消息（供移动端/多端双向同步，不导出超长工具原始载荷）
    chat_sessions_out: list[dict[str, Any]] = []
    try:
        sess_rows = db.q(
            "SELECT id, title, mode, topic, summary, meta, created, updated, archived, pinned "
            "FROM sessions WHERE COALESCE(archived, 0)=0 ORDER BY updated DESC LIMIT 30"
        )
        for sr in sess_rows:
            msg_rows = db.q(
                "SELECT id, role, content, created FROM messages "
                "WHERE session_id=? AND role IN ('user', 'assistant') AND COALESCE(hidden, 0)=0 "
                "ORDER BY created ASC LIMIT 60",
                (sr["id"],),
            )
            sr_meta = config.loads(sr.get("meta"), None) if isinstance(sr.get("meta"), str) else sr.get("meta")
            sess_item: dict[str, Any] = {
                "id": sr["id"],
                "title": sr.get("title") or "新对话",
                "mode": sr.get("mode") or "chat",
                "topic": sr.get("topic") or "",
                "summary": (sr.get("summary") or "")[:4000],
                "created": sr.get("created") or "",
                "updated": sr.get("updated") or "",
                "pinned": int(sr.get("pinned") or 0),
                "messages": [
                    {
                        "id": mr["id"],
                        "role": mr["role"],
                        "content": str(mr.get("content") or "")[:12000],
                        "created": mr.get("created") or "",
                    }
                    for mr in msg_rows
                ],
            }
            if isinstance(sr_meta, dict) and sr_meta:
                sess_item["meta"] = sr_meta
            chat_sessions_out.append(sess_item)
    except Exception as exc:  # noqa: BLE001
        log.debug("Skipping chat_sessions export in sync bundle: %s", exc)

    prof_data = learner.get_profile()
    learn_rules_out = list(((prof_data.get("prefs") or {}).get("rules") or []))

    # 导出脱敏后的用户个人档案与外观设置（绝不含任何密钥）
    raw_uprefs = db.get_setting("user_preferences", {})
    if not isinstance(raw_uprefs, dict):
        raw_uprefs = {}
    uprefs_out: dict[str, Any] = {}
    for sec_k in ("profile", "appearance", "interaction", "appearance_updated_at", "profile_updated_at"):
        if sec_k in raw_uprefs:
            uprefs_out[sec_k] = raw_uprefs[sec_k]
    up_prof = dict(uprefs_out.get("profile") or {}) if isinstance(uprefs_out.get("profile"), dict) else {}
    for pk, lk in (("stage", "stage"), ("grade", "grade"), ("major", "major"), ("daily_minutes", "daily_minutes"), ("display_name", "name")):
        if not up_prof.get(pk) and prof_data.get(lk):
            up_prof[pk] = prof_data.get(lk)
    if not up_prof.get("learning_tracks") and prof_data.get("learning_tracks"):
        up_prof["learning_tracks"] = list(prof_data.get("learning_tracks") or [])
    if up_prof:
        uprefs_out["profile"] = up_prof

    try:
        daily_plan_out = planner.daily_plan()
    except Exception:  # noqa: BLE001
        daily_plan_out = {"total_minutes": int(prof_data.get("daily_minutes") or 60), "blocks": [], "progress": {"done": 0, "total": 0, "ratio": 0}}
    try:
        recs_out = planner.recommendations()
    except Exception:  # noqa: BLE001
        recs_out = []
    try:
        parking_out = planner.list_parking(done=False)
    except Exception:  # noqa: BLE001
        parking_out = []
    try:
        report_out = planner.weekly_report()
    except Exception:  # noqa: BLE001
        report_out = {}
    try:
        adaptive_out = learner.build_adaptive_home_blueprint()
    except Exception:  # noqa: BLE001
        adaptive_out = None
    sprint_legacy = db.get_setting("sprint_config", {}) or {}
    sprint_saved = db.get_setting("learn_sprint_config", {}) or {}
    sprint_cfg_out = {
        **(sprint_legacy if isinstance(sprint_legacy, dict) else {}),
        **(sprint_saved if isinstance(sprint_saved, dict) else {}),
    }

    graph_nodes_out: list[dict[str, Any]] = []
    graph_edges_out: list[dict[str, Any]] = []
    graph_subjects_out: list[str] = []
    concept_events_out: list[dict[str, Any]] = []
    concept_notes_out: list[dict[str, Any]] = []
    try:
        graph_nodes_out = [
            gn for gn in db.q(
                "SELECT id, name, subject, kind, summary, aliases, status, mastery, importance, note_path, source_origin, created, updated "
                "FROM concepts ORDER BY updated DESC LIMIT 600"
            )
            if not (gn.get("note_path") and is_sync_private_note_path(gn.get("note_path")))
        ]
        note_titles_ci = {
            str(n.get("title") or "").strip().casefold(): n["path"]
            for n in notes_out
            if not n.get("is_memory") and n.get("title")
        }
        subj_set: set[str] = set()
        kept_node_ids: set[str] = set()
        node_meta_by_id: dict[str, dict[str, Any]] = {}
        for gn in graph_nodes_out:
            cid = str(gn.get("id") or "")
            kept_node_ids.add(cid)
            node_meta_by_id[cid] = gn
            gn["aliases"] = config.loads(gn.get("aliases"), []) if isinstance(gn.get("aliases"), str) else list(gn.get("aliases") or [])
            if gn.get("note_path"):
                gn["source_kind"] = "note"
            else:
                n_low = str(gn.get("name") or "").strip().casefold()
                if n_low in note_titles_ci:
                    gn["note_path"] = note_titles_ci[n_low]
                    gn["source_kind"] = "note"
                else:
                    gn["source_kind"] = None
            sb = str(gn.get("subject") or "").strip()
            if sb:
                subj_set.add(sb)
        graph_subjects_out = sorted(subj_set)
        graph_edges_out = [
            ge for ge in db.q(
                "SELECT id, src, dst, type, reason, confirmed, origin, confidence, created "
                "FROM concept_links ORDER BY created DESC LIMIT 1500"
            )
            if str(ge.get("src") or "") in kept_node_ids and str(ge.get("dst") or "") in kept_node_ids
        ]
        for ev in db.q(
            "SELECT id, concept_id, event_type, payload, created "
            "FROM concept_behavior_events ORDER BY created ASC, rowid ASC LIMIT 10000"
        ):
            ev_cid = str(ev.get("concept_id") or "")
            if ev_cid not in kept_node_ids:
                continue
            nmeta = node_meta_by_id.get(ev_cid) or {}
            concept_events_out.append({
                "id": str(ev["id"]),
                "concept_id": ev_cid,
                "concept_name": str(nmeta.get("name") or ""),
                "concept_subject": nmeta.get("subject"),
                "event_type": str(ev.get("event_type") or ""),
                "payload": config.loads(ev.get("payload"), {}) or {},
                "created": normalize_utc_iso(ev.get("created")),
            })
        concept_notes_out = [
            {
                "concept_id": str(cn["concept_id"]),
                "note_path": str(cn["note_path"]),
                "tag_name": str(cn.get("tag_name") or ""),
                "created": normalize_utc_iso(cn.get("created")),
            }
            for cn in db.q("SELECT concept_id, note_path, tag_name, created FROM concept_notes ORDER BY created ASC LIMIT 5000")
            if str(cn.get("concept_id") or "") in kept_node_ids
            and cn.get("note_path")
            and not is_sync_private_note_path(str(cn["note_path"]))
        ]
    except Exception as exc:  # noqa: BLE001
        log.debug("Skipping graph export in sync bundle: %s", exc)

    attempts_out = [
        {
            "id": str(r["id"]),
            "question_id": r.get("question_id"),
            "session_id": r.get("session_id"),
            "answer": r.get("answer") or "",
            "correct": int(r.get("correct") or 0),
            "score": float(r.get("score") or 0.0),
            "feedback": r.get("feedback") or "",
            "cause": r.get("cause") or "",
            "created": normalize_utc_iso(r.get("created")),
        }
        for r in db.q(
            "SELECT id, question_id, session_id, answer, correct, score, feedback, cause, created "
            "FROM attempts ORDER BY created ASC, rowid ASC LIMIT 5000"
        )
    ]
    review_logs_out = [
        {
            "id": str(r["id"]),
            "card_id": str(r.get("card_id") or ""),
            "rating": int(r.get("rating") or 3),
            "elapsed_days": float(r.get("elapsed_days") or 0.0),
            "created": normalize_utc_iso(r.get("created")),
        }
        for r in db.q(
            "SELECT id, card_id, rating, elapsed_days, created "
            "FROM review_logs ORDER BY created ASC, rowid ASC LIMIT 5000"
        )
    ]
    plans_out = [
        {
            "date": str(r["date"]),
            "payload": config.loads(r.get("payload"), {}) or {},
            "created": normalize_utc_iso(r.get("created")),
        }
        for r in db.q("SELECT date, payload, created FROM plans ORDER BY date DESC LIMIT 90")
    ]

    now = db.now()
    return {
        "format": "knowweave-sync-v4",
        "server_time": now,
        "server_name": sync_crypto.sanitize_friendly_device_name(),
        "since": since,
        "user_preferences": uprefs_out,
        "notes": notes_out,
        "memories": memories_out,
        "kbs": kb_list_out,
        "kb_docs": kb_docs_out,
        "media_lessons": media_lessons_out,
        "chat_sessions": chat_sessions_out,
        "learn_rules": learn_rules_out,
        "graph": {
            "nodes": graph_nodes_out,
            "edges": graph_edges_out,
            "links": graph_edges_out,
            "subjects": graph_subjects_out,
            "concept_behavior_events": concept_events_out,
            "concept_notes": concept_notes_out,
        },
        "learn": {
            "profile": prof_data,
            "goals": planner.list_goals(),
            "plan": daily_plan_out,
            "plans": plans_out,
            "recommendations": recs_out,
            "parking": parking_out,
            "report": report_out,
            "sprint_config": sprint_cfg_out,
            "adaptive_home": adaptive_out,
            "question_sets": exercises.list_sets(),
            "questions": exercises.list_questions(),
            "attempts": attempts_out,
            "wrong_book": exercises.wrong_book(include_graduated=False),
            "cards": db.q("SELECT * FROM review_cards ORDER BY due LIMIT 2000"),
            "review_logs": review_logs_out,
        },
    }


def save_pre_restore_snapshot(label: str = "_pre_restore") -> dict[str, Any]:
    snap_id = f"pre_{db.new_id()[:10]}"
    now = db.now()
    bundle = build_sync_bundle(for_local_backup=True)
    counts = collect_counts()
    with db.tx():
        db.insert(
            "sync_pre_restore_snapshots",
            {
                "id": snap_id,
                "label": label,
                "counts_json": json.dumps(counts, ensure_ascii=False),
                "bundle_json": json.dumps(bundle, ensure_ascii=False),
                "created": now,
            },
            replace=True,
        )
        # 仅保留最近 5 份恢复前安全快照，控制体积
        old_rows = db.q("SELECT id FROM sync_pre_restore_snapshots ORDER BY created DESC LIMIT -1 OFFSET 5")
        for r in old_rows:
            db.exec("DELETE FROM sync_pre_restore_snapshots WHERE id=?", (r["id"],))
    return {"id": snap_id, "label": label, "counts": counts, "created": now}


def list_vault_conflict_backups() -> list[dict[str, Any]]:
    """扫描笔记库内现存的 .conflict-*.md 冲突备份副本，配对原笔记供桌面端可视化合并与清理。"""
    out: list[dict[str, Any]] = []
    for meta in store.list_notes(include_conflicts=True):
        cpath = str(meta.get("path") or "")
        if not store.is_conflict_path(cpath) or store.is_private_path(cpath):
            continue
        m = CONFLICT_FILE_RE.match(cpath)
        if m:
            orig_path = f"{m.group('stem')}.md"
            device_slug = m.group("device") or "peer"
            ts_str = m.group("ts") or ""
        else:
            idx = cpath.lower().find(".conflict-")
            orig_path = (cpath[:idx] + ".md") if idx > 0 else cpath
            device_slug = "peer"
            ts_str = ""
        backup_note = store.read_note(cpath) or {}
        primary_note = store.read_note(orig_path) or {}
        mtime_val = float(backup_note.get("mtime") or meta.get("mtime") or 0.0)
        upd_iso = datetime.fromtimestamp(mtime_val, timezone.utc).isoformat(timespec="seconds") if mtime_val > 0 else ""
        out.append({
            "id": f"cf_{sha256_text(orig_path + '|' + cpath)[:10]}",
            "path": orig_path,
            "conflict_copy": cpath,
            "device": device_slug,
            "timestamp": ts_str,
            "updated": upd_iso,
            "size": len((backup_note.get("content") or "").encode("utf-8")),
            "local_content": primary_note.get("content") or "",
            "remote_content": backup_note.get("content") or "",
            "reason": f"检测到来自 {device_slug} 的同目录冲突备份副本（不进入公用检索索引），可选择留用或合并清理",
        })
    out.sort(key=lambda x: str(x.get("updated") or ""), reverse=True)
    return out


def resolve_vault_conflict(
    *,
    path: str,
    conflict_copy: str = "",
    strategy: str = "keep_both",
    local_content: str = "",
    remote_content: str = "",
    merged_content: str = "",
    delete_conflict_copy: bool = True,
    keep_as_note: bool = False,
) -> dict[str, Any]:
    clean_path = (path or "").strip()
    if not clean_path:
        raise AppError("ERR_SYNC_CONFLICT_PATH_REQUIRED", status_code=400)
    if is_sync_private_note_path(clean_path):
        raise AppError("ERR_SYNC_CONFLICT_PRIVATE_FORBIDDEN", status_code=403, params={"path": clean_path})
    st = (strategy or "keep_both").strip()
    if st not in ("keep_local", "use_remote", "keep_both", "manual_merge"):
        raise AppError("ERR_SYNC_CONFLICT_STRATEGY_INVALID", status_code=400, params={"strategy": st})

    clean_copy = (conflict_copy or "").strip()
    if clean_copy and (not store.is_conflict_path(clean_copy) or store.is_private_path(clean_copy)):
        raise AppError("ERR_SYNC_CONFLICT_COPY_INVALID", status_code=403, params={"path": clean_copy})

    saved_copy_path = ""
    if st == "keep_local":
        if local_content:
            store.write_note(clean_path, local_content, origin="conflict_resolve")
    elif st == "use_remote":
        target_txt = remote_content
        if not target_txt and clean_copy:
            alt = store.read_note(clean_copy)
            target_txt = (alt or {}).get("content") or ""
        if target_txt:
            store.write_note(clean_path, target_txt, origin="conflict_resolve")
    elif st == "manual_merge":
        if not merged_content.strip():
            raise AppError("ERR_SYNC_CONFLICT_MERGE_EMPTY", status_code=400)
        store.write_note(clean_path, merged_content, origin="conflict_resolve")
    elif st == "keep_both":
        if keep_as_note:
            alt_txt = remote_content
            if not alt_txt and clean_copy:
                alt = store.read_note(clean_copy)
                alt_txt = (alt or {}).get("content") or ""
            stem = clean_path[:-3] if clean_path.lower().endswith(".md") else clean_path
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            saved_copy_path = f"{stem} (保留副本-{stamp}).md"
            if alt_txt:
                store.write_note(saved_copy_path, alt_txt, origin="conflict_resolve")
        elif clean_copy and remote_content and not store.read_note(clean_copy):
            store.write_note(clean_copy, remote_content, origin="sync_conflict")

    removed_copy = False
    should_remove = (
        (st in ("keep_local", "use_remote", "manual_merge") and delete_conflict_copy)
        or (st == "keep_both" and keep_as_note and delete_conflict_copy)
    )
    if should_remove and clean_copy:
        if store.read_note(clean_copy) is not None:
            store.delete_note(clean_copy)
            removed_copy = True

    return {
        "ok": True,
        "path": clean_path,
        "conflict_copy": clean_copy,
        "conflict_copy_removed": removed_copy,
        "saved_copy_path": saved_copy_path,
        "strategy": st,
        "resolved_at": db.now(),
    }


def build_sync_manifest() -> dict[str, Any]:
    notes = [n for n in store.list_notes() if not is_sync_private_note_path(n.get("path"))]
    notes_db_meta = {r["path"]: r for r in db.q("SELECT path, updated, hash, mtime, size FROM notes")}
    files = []
    for n in notes:
        dbm = notes_db_meta.get(n["path"]) or {}
        full = store.read_note(n["path"]) or {}
        sha256_full = str(full.get("sha256") or "")
        mtime_val = float(full.get("mtime") or dbm.get("mtime") or n.get("mtime") or 0.0)
        upd_iso = normalize_utc_iso(
            dbm.get("updated") or (datetime.fromtimestamp(mtime_val, timezone.utc).isoformat(timespec="seconds") if mtime_val > 0 else ""),
            fallback_now=False,
        )
        files.append({
            "path": n["path"],
            "kind": "memory" if n["path"].startswith("_memories/") else "note",
            "title": n.get("title") or n["path"],
            "sha256": sha256_full,
            "hash": (sha256_full[:16] if sha256_full else str(dbm.get("hash") or "")[:16]),
            "mtime": mtime_val,
            "updated": upd_iso,
            "size": int(dbm.get("size") or 0),
        })
    return {"server_time": db.now(), "files": files}
