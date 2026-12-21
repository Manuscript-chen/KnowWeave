"""跨端同步无损合并深模块（笔记三方 LWW + 冲突副本、追加流水、FSRS/掌握度委托重算与全量数据包合并）。"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from .. import config, db, net_guard, preferences as prefs_mod, sync_crypto
from ..graph import graph as graph_mod
from ..learn import fsrs, learner, planner
from ..rag import kb as kb_mod
from ..vault import store
from .auth import record_peer_device, sha256_text
from .bundle import (
    build_sync_bundle,
    collect_counts,
    is_sync_private_note_path,
    normalize_utc_iso,
    parse_utc_dt_safe,
)

log = logging.getLogger("kw.sync.merge")


def safe_conflict_device_slug(raw_name: str | None, fallback: str = "peer") -> str:
    cleaned = sync_crypto.sanitize_no_lan_ip(raw_name or "")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", cleaned).strip("-_").lower()
    if not slug:
        slug = re.sub(r"[^A-Za-z0-9_-]+", "-", fallback).strip("-_").lower() or "peer"
    return slug[:24]


def build_conflict_copy_path(note_path: str, device_label: str, stamp: str | None = None, *, fallback_device: str = "peer") -> str:
    stem = note_path[:-3] if note_path.lower().endswith(".md") else note_path
    safe_dev = safe_conflict_device_slug(device_label, fallback=fallback_device)
    ts = stamp or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    cand = f"{stem}.conflict-{safe_dev}-{ts}.md"
    idx = 2
    while store.read_note(cand) is not None and idx <= 50:
        cand = f"{stem}.conflict-{safe_dev}-{ts}-{idx}.md"
        idx += 1
    return cand


def _resolve_note_server_dt(existing: dict[str, Any], db_row: dict[str, Any] | None) -> datetime | None:
    st_mtime = float(existing.get("mtime") or 0.0)
    row_mtime = float((db_row or {}).get("mtime") or 0.0)
    file_dt = datetime.fromtimestamp(st_mtime, timezone.utc) if st_mtime > 0 else None
    row_upd_dt = parse_utc_dt_safe((db_row or {}).get("updated"))
    if file_dt is not None and row_mtime > 0 and abs(st_mtime - row_mtime) > 1.0:
        return file_dt
    if row_upd_dt is not None and file_dt is not None and abs((row_upd_dt - file_dt).total_seconds()) > 2.0:
        return row_upd_dt
    return file_dt or row_upd_dt


def merge_notes_into_store(
    push_notes: list[dict[str, Any]],
    *,
    peer_device_name: str = "",
    peer_device_id: str = "",
    allow_implicit_conflict: bool = False,
    skip_older_snapshot: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    applied: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    host_label = sync_crypto.sanitize_friendly_device_name() or "desktop"

    for item in push_notes:
        path = str(item.get("path") or "").strip()
        content = str(item.get("content") or "")
        base_sha256 = str(item.get("base_sha256") or "").strip()
        base_hash = str(item.get("base_hash") or "").strip()
        base_mtime = item.get("base_mtime")
        base_updated = str(item.get("base_updated") or "").strip()
        cli_ts = str(item.get("updated_at") or item.get("updated") or "").strip()
        item_dev = str(item.get("device_name") or peer_device_name or peer_device_id or "mobile").strip()
        if not path or ".conflict-" in path.lower() or is_sync_private_note_path(path):
            continue
        existing = None
        try:
            existing = store.read_note(path)
        except Exception:  # noqa: BLE001
            existing = None

        if existing is None:
            saved = store.write_note(path, content, origin="account_sync")
            saved_sha = str(saved.get("sha256") or sha256_text(content))
            applied.append({"path": saved["path"], "action": "created", "hash": saved_sha[:16], "sha256": saved_sha})
            continue

        cur_content = existing.get("content") or ""
        if content == cur_content:
            continue

        db_row = db.q1("SELECT updated, hash, mtime FROM notes WHERE path=?", (existing["path"],))
        cur_sha256 = str(existing.get("sha256") or hashlib.sha256(cur_content.encode("utf-8")).hexdigest())
        cur_hash16 = cur_sha256[:16]
        cur_sha1 = str((db_row or {}).get("hash") or "")
        cur_mtime = float(existing.get("mtime") or 0.0)
        srv_dt = _resolve_note_server_dt(existing, db_row)
        cli_dt = parse_utc_dt_safe(cli_ts)
        if cli_dt is None and item.get("mtime") is not None:
            try:
                cli_dt = datetime.fromtimestamp(float(item["mtime"]), timezone.utc)
            except (TypeError, ValueError):
                cli_dt = None

        if skip_older_snapshot:
            if cli_dt is None or srv_dt is None or cli_dt <= srv_dt:
                continue

        hash_mismatch = (
            (bool(base_sha256) and base_sha256 != cur_sha256)
            or (bool(base_hash) and base_hash not in (cur_hash16, cur_sha256, cur_sha1))
        )
        mtime_mismatch = False
        if base_mtime is not None and cur_mtime > 0:
            try:
                mtime_mismatch = abs(float(base_mtime) - cur_mtime) > 1.0
            except (TypeError, ValueError):
                mtime_mismatch = False
        upd_mismatch = False
        if base_updated and srv_dt is not None:
            b_dt = parse_utc_dt_safe(base_updated)
            if b_dt is not None and abs((b_dt - srv_dt).total_seconds()) > 1.0:
                upd_mismatch = True

        has_base = bool(base_sha256 or base_hash or base_updated or base_mtime is not None)
        implicit_conflict = allow_implicit_conflict and not has_base

        if hash_mismatch or mtime_mismatch or upd_mismatch or implicit_conflict:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

            if cli_dt is not None and srv_dt is not None and cli_dt < srv_dt:
                conflict_path = build_conflict_copy_path(path, item_dev, stamp, fallback_device="mobile")
                store.write_note(conflict_path, content, origin="sync_conflict")
                conflicts.append({
                    "id": f"cf_{sha256_text(path + conflict_path)[:10]}",
                    "path": path,
                    "conflict_copy": conflict_path,
                    "device": safe_conflict_device_slug(item_dev, fallback="mobile"),
                    "timestamp": stamp,
                    "winner": "server",
                    "local_content": cur_content,
                    "remote_content": content,
                    "reason": "当前主稿修改时间更新，另一端版本已完整保留为同目录冲突备份副本（不污染公用索引）",
                })
            else:
                conflict_path = build_conflict_copy_path(path, host_label, stamp, fallback_device="desktop")
                store.write_note(conflict_path, cur_content, origin="sync_conflict")
                saved = store.write_note(path, content, origin="account_sync")
                saved_sha = str(saved.get("sha256") or sha256_text(content))
                applied.append({"path": saved["path"], "action": "updated", "hash": saved_sha[:16], "sha256": saved_sha})
                conflicts.append({
                    "id": f"cf_{sha256_text(path + conflict_path)[:10]}",
                    "path": path,
                    "conflict_copy": conflict_path,
                    "device": safe_conflict_device_slug(host_label, fallback="desktop"),
                    "timestamp": stamp,
                    "winner": "client",
                    "local_content": content,
                    "remote_content": cur_content,
                    "reason": "推送版本修改时间更新并已升为主稿，原主稿已完整保留为同目录冲突备份副本（不污染公用索引）",
                })
        else:
            saved = store.write_note(path, content, origin="account_sync")
            saved_sha = str(saved.get("sha256") or sha256_text(content))
            applied.append({"path": saved["path"], "action": "updated", "hash": saved_sha[:16], "sha256": saved_sha})

    return applied, conflicts


def merge_deleted_notes_into_store(deleted_notes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按墓碑时间戳执行安全删除（仅当远端删除晚于本机修改时间时删除，绝不触碰 _private）。"""
    applied: list[dict[str, Any]] = []
    for item in deleted_notes or []:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "").strip()
        del_ts = str(item.get("deleted_at") or "").strip()
        if not path or is_sync_private_note_path(path):
            continue
        try:
            existing = store.read_note(path)
        except Exception:  # noqa: BLE001
            existing = None
        if not existing:
            continue
        db_row = db.q1("SELECT updated, mtime FROM notes WHERE path=?", (existing["path"],))
        srv_dt = _resolve_note_server_dt(existing, db_row)
        del_dt = parse_utc_dt_safe(del_ts)
        if del_dt is None or (srv_dt is not None and del_dt < srv_dt):
            continue
        try:
            store.delete_note(path)
            applied.append({"path": path, "action": "deleted"})
        except Exception as exc:  # noqa: BLE001
            log.debug("Skipping sync delete for %s: %s", path, exc)
    return applied


def merge_attempts(incoming_attempts: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """无损并集合并做题流水（attempts）：按主键 id 或内容摘要幂等去重，绝不覆盖或丢弃任一端记录。"""
    applied: list[dict[str, Any]] = []
    for item in incoming_attempts or []:
        if not isinstance(item, dict):
            continue
        qid = str(item.get("question_id") or "").strip()
        if not qid:
            continue
        created = normalize_utc_iso(item.get("created"))
        answer = str(item.get("answer") or "")
        sess_id = item.get("session_id")
        aid = str(item.get("id") or "").strip()
        if not aid:
            sess_key = str(sess_id or "")
            aid = f"att_{sha256_text(f'{qid}|{sess_key}|{answer}|{created}')[:12]}"
        if db.q1("SELECT id FROM attempts WHERE id=?", (aid,)):
            continue
        try:
            correct_v = 1 if item.get("correct") else 0
            score_raw = item.get("score")
            score_v = float(score_raw) if score_raw is not None else float(correct_v)
            db.insert(
                "attempts",
                {
                    "id": aid,
                    "question_id": qid,
                    "session_id": str(sess_id) if sess_id is not None else None,
                    "answer": answer[:8000],
                    "correct": correct_v,
                    "score": score_v,
                    "feedback": str(item.get("feedback") or "")[:4000],
                    "cause": str(item.get("cause") or "")[:120],
                    "created": created,
                },
            )
            applied.append({"attempt_id": aid, "question_id": qid, "action": "attempt_merged"})
        except Exception:  # noqa: BLE001
            log.warning("Failed to merge attempt %s for question %s", aid, qid, exc_info=True)
    return applied


def merge_review_logs(incoming_logs: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """无损并集合并闪卡复习流水（review_logs），并委托 fsrs.recompute_card_from_logs 确定性重算状态。"""
    applied: list[dict[str, Any]] = []
    affected_cards: dict[str, int] = {}
    for item in incoming_logs or []:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("card_id") or "").strip()
        try:
            rating = int(item.get("rating") or 0)
        except (TypeError, ValueError):
            continue
        if not cid or rating not in (1, 2, 3, 4):
            continue
        created = normalize_utc_iso(item.get("created") or item.get("reviewed_at"))
        rid = str(item.get("id") or "").strip()
        if rid:
            if db.q1("SELECT id FROM review_logs WHERE id=?", (rid,)):
                continue
        else:
            if db.q1(
                "SELECT id FROM review_logs WHERE card_id=? AND rating=? AND created=?",
                (cid, rating, created),
            ):
                continue
            rid = f"rl_{sha256_text(f'{cid}|{rating}|{created}')[:12]}"
            if db.q1("SELECT id FROM review_logs WHERE id=?", (rid,)):
                continue
        try:
            elapsed = float(item.get("elapsed_days") or 0.0)
        except (TypeError, ValueError):
            elapsed = 0.0
        try:
            db.insert(
                "review_logs",
                {
                    "id": rid,
                    "card_id": cid,
                    "rating": rating,
                    "elapsed_days": max(0.0, elapsed),
                    "created": created,
                },
            )
            affected_cards[cid] = affected_cards.get(cid, 0) + 1
            applied.append({"review_log_id": rid, "card_id": cid, "rating": rating, "action": "review_log_merged"})
        except Exception:  # noqa: BLE001
            log.warning("Failed to merge review_log %s for card %s", rid, cid, exc_info=True)

    for cid, cnt in affected_cards.items():
        try:
            fsrs.recompute_card_from_logs(cid, cnt)
        except Exception:  # noqa: BLE001
            log.warning("Failed to recompute FSRS state for card %s", cid, exc_info=True)
    return applied


def merge_card_reviews(card_reviews: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """无损合并移动端离线闪卡复习记录（兼容 card_reviews 负载，绝不丢弃早于本机 last_review 的离线复习）。"""
    normalized = [
        {
            "id": item.get("id") or "",
            "card_id": item.get("card_id"),
            "rating": item.get("rating"),
            "elapsed_days": item.get("elapsed_days", 0.0),
            "created": item.get("reviewed_at") or item.get("created") or "",
        }
        for item in (card_reviews or [])
        if isinstance(item, dict)
    ]
    return merge_review_logs(normalized)


def merge_graph_nodes_and_edges(graph_in: dict[str, Any] | None) -> dict[str, str]:
    """幂等合并非私密知识网概念与关系，返回 incoming_concept_id -> local_concept_id 映射表。"""
    remap: dict[str, str] = {}
    if not isinstance(graph_in, dict):
        return remap
    for node in graph_in.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        inc_id = str(node.get("id") or "").strip()
        name = str(node.get("name") or "").strip()
        subject = node.get("subject")
        note_path = node.get("note_path")
        if note_path and is_sync_private_note_path(str(note_path)):
            continue
        if inc_id and db.q1("SELECT id FROM concepts WHERE id=?", (inc_id,)):
            remap[inc_id] = inc_id
            continue
        if name:
            hit = graph_mod.find_concept(name, subject)
            if hit:
                if inc_id:
                    remap[inc_id] = hit["id"]
                continue
        if not name:
            continue
        cid = inc_id or db.new_id()
        now_iso = db.now()
        aliases_raw = node.get("aliases")
        aliases_json = config.dumps(aliases_raw) if isinstance(aliases_raw, list) else (str(aliases_raw) if isinstance(aliases_raw, str) else "[]")
        try:
            db.insert(
                "concepts",
                {
                    "id": cid,
                    "name": name[:200],
                    "subject": str(subject).strip()[:100] if subject else None,
                    "kind": str(node.get("kind") or "concept") if str(node.get("kind") or "concept") in graph_mod.KINDS else "concept",
                    "summary": str(node.get("summary") or "").strip() or None,
                    "aliases": aliases_json,
                    "embedding": None,
                    "status": str(node.get("status") or "new") if str(node.get("status") or "new") in graph_mod.STATUSES else "new",
                    "mastery": max(0.0, min(1.0, float(node.get("mastery") or 0.0))),
                    "importance": max(0.0, min(1.0, float(node.get("importance") or 0.0))),
                    "note_path": str(note_path).strip() if note_path else None,
                    "source_origin": str(node.get("source_origin") or "sync").strip()[:32] or "sync",
                    "created": normalize_utc_iso(node.get("created") or now_iso),
                    "updated": normalize_utc_iso(node.get("updated") or now_iso),
                },
            )
            if inc_id:
                remap[inc_id] = cid
        except Exception:  # noqa: BLE001
            hit = graph_mod.find_concept(name, subject)
            if hit and inc_id:
                remap[inc_id] = hit["id"]

    for edge in (graph_in.get("edges") or graph_in.get("links") or []):
        if not isinstance(edge, dict):
            continue
        src = remap.get(str(edge.get("src") or ""), str(edge.get("src") or ""))
        dst = remap.get(str(edge.get("dst") or ""), str(edge.get("dst") or ""))
        ltype = str(edge.get("type") or "")
        if not src or not dst or src == dst or ltype not in graph_mod.LINK_TYPES:
            continue
        if not db.q1("SELECT id FROM concepts WHERE id=?", (src,)) or not db.q1("SELECT id FROM concepts WHERE id=?", (dst,)):
            continue
        try:
            graph_mod.add_link(
                src,
                dst,
                ltype,
                reason=str(edge.get("reason") or ""),
                confirmed=bool(edge.get("confirmed")),
                origin=str(edge.get("origin") or "sync"),
                confidence=float(edge.get("confidence") if edge.get("confidence") is not None else 0.5),
            )
        except Exception as exc:  # noqa: BLE001
            log.debug("Skipping synced concept link %s -> %s (%s): %s", src, dst, ltype, exc)

    for cn in graph_in.get("concept_notes") or []:
        if not isinstance(cn, dict):
            continue
        cid_raw = str(cn.get("concept_id") or "").strip()
        cid_mapped = remap.get(cid_raw, cid_raw)
        npath = str(cn.get("note_path") or "").strip()
        if not cid_mapped or not npath or is_sync_private_note_path(npath):
            continue
        if not db.q1("SELECT id FROM concepts WHERE id=?", (cid_mapped,)):
            continue
        try:
            db.exec(
                "INSERT OR IGNORE INTO concept_notes (concept_id, note_path, tag_name, created) VALUES (?, ?, ?, ?)",
                (cid_mapped, npath, str(cn.get("tag_name") or "")[:120], normalize_utc_iso(cn.get("created") or db.now())),
            )
        except Exception as exc:  # noqa: BLE001
            log.debug("Failed to merge concept_notes (%s, %s): %s", cid_mapped, npath, exc)
    return remap


def merge_concept_behavior_events(
    incoming_events: list[dict[str, Any]] | None,
    *,
    concept_id_remap: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], set[str]]:
    """无损并集合并概念行为事件流水，并委托 graph.recompute_concept_mastery 重算双轨掌握度。"""
    applied: list[dict[str, Any]] = []
    affected: set[str] = set()
    remap = concept_id_remap or {}

    for item in incoming_events or []:
        if not isinstance(item, dict):
            continue
        et = str(item.get("event_type") or "").strip().lower()
        if et not in graph_mod.BEHAVIOR_EVENT_TYPES:
            continue

        raw_cid = str(item.get("concept_id") or "").strip()
        cname = str(item.get("concept_name") or "").strip()
        csubj = item.get("concept_subject")
        target_cid = remap.get(raw_cid, raw_cid)

        concept_row = graph_mod.get_concept(target_cid) if target_cid else None
        if concept_row is None and cname:
            concept_row = graph_mod.find_concept(cname, csubj)
            if concept_row is None:
                new_cid = raw_cid or db.new_id()
                now_iso = db.now()
                try:
                    db.insert(
                        "concepts",
                        {
                            "id": new_cid,
                            "name": cname[:200],
                            "subject": str(csubj).strip()[:100] if csubj else None,
                            "kind": "concept",
                            "summary": None,
                            "aliases": "[]",
                            "embedding": None,
                            "status": "new",
                            "mastery": 0.0,
                            "importance": 0.0,
                            "note_path": None,
                            "created": now_iso,
                            "updated": now_iso,
                        },
                    )
                    concept_row = graph_mod.get_concept(new_cid)
                except Exception:  # noqa: BLE001
                    concept_row = graph_mod.find_concept(cname, csubj)
        if concept_row is None:
            continue
        if concept_row.get("note_path") and is_sync_private_note_path(concept_row.get("note_path")):
            continue
        target_cid = str(concept_row["id"])

        raw_pl = item.get("payload")
        if isinstance(raw_pl, str):
            pl_dict = config.loads(raw_pl, {}) or {}
        elif isinstance(raw_pl, dict):
            pl_dict = dict(raw_pl)
        else:
            pl_dict = {}
        for extra_k in ("mastery", "status", "source", "reason", "cause", "question_id", "note_path"):
            if extra_k not in pl_dict and item.get(extra_k) is not None:
                pl_dict[extra_k] = item[extra_k]
        if et == "user_manual_mastery":
            if pl_dict.get("mastery") is not None:
                pl_dict["mastery"] = round(max(0.0, min(1.0, float(pl_dict["mastery"]))), 3)
            raw_st = str(pl_dict.get("status") or "").strip()
            if raw_st and raw_st in graph_mod.STATUSES:
                pl_dict["status"] = raw_st
            elif pl_dict.get("mastery") is not None:
                m_val = float(pl_dict["mastery"])
                pl_dict["status"] = "mastered" if m_val >= graph_mod.MASTERED_AT else ("learning" if m_val > 0 else "new")
            else:
                pl_dict["status"] = "mastered"
                pl_dict["mastery"] = graph_mod.STATUS_DEFAULT_MASTERY["mastered"]

        created = normalize_utc_iso(item.get("created") or item.get("updated_at") or item.get("timestamp"))
        pl_json = json.dumps(pl_dict, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        eid = str(item.get("id") or "").strip()
        if not eid:
            eid = f"cbe_{sha256_text(f'{target_cid}|{et}|{created}|{pl_json}')[:12]}"
        if db.q1("SELECT id FROM concept_behavior_events WHERE id=?", (eid,)):
            continue
        try:
            db.insert(
                "concept_behavior_events",
                {
                    "id": eid,
                    "concept_id": target_cid,
                    "event_type": et,
                    "payload": pl_json,
                    "created": created,
                },
            )
            affected.add(target_cid)
            applied.append({"event_id": eid, "concept_id": target_cid, "event_type": et, "action": "concept_event_merged"})
        except Exception:  # noqa: BLE001
            log.warning("Failed to merge concept_behavior_event %s for concept %s", eid, target_cid, exc_info=True)

    for cid in sorted(affected):
        try:
            graph_mod.recompute_concept_mastery(cid)
        except Exception:  # noqa: BLE001
            log.warning("Failed to recompute concept mastery for concept %s", cid, exc_info=True)

    return applied, affected


def merge_plans(incoming_plans: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """幂等合并每日学习计划记录（plans），对同日已完成块取并集以保留双端打卡进度。"""
    applied: list[dict[str, Any]] = []
    for item in incoming_plans or []:
        if not isinstance(item, dict):
            continue
        day = str(item.get("date") or "").strip()[:10]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            continue
        raw_pl = item.get("payload")
        inc_pl = config.loads(raw_pl, {}) if isinstance(raw_pl, str) else (dict(raw_pl) if isinstance(raw_pl, dict) else {})
        if not inc_pl:
            continue
        cur_row = db.q1("SELECT payload, created FROM plans WHERE date=?", (day,))
        if not cur_row:
            db.insert(
                "plans",
                {
                    "date": day,
                    "payload": config.dumps(inc_pl),
                    "created": normalize_utc_iso(item.get("created")),
                },
                replace=True,
            )
            applied.append({"date": day, "action": "plan_merged"})
            continue
        cur_pl = config.loads(cur_row.get("payload"), {}) or {}
        cur_blocks = list(cur_pl.get("blocks") or [])
        inc_blocks = list(inc_pl.get("blocks") or [])
        changed = False
        if not cur_blocks and inc_blocks:
            cur_blocks = [dict(b) if isinstance(b, dict) else b for b in inc_blocks]
            changed = True
        else:
            for i in range(min(len(cur_blocks), len(inc_blocks))):
                if isinstance(cur_blocks[i], dict) and isinstance(inc_blocks[i], dict):
                    if bool(inc_blocks[i].get("done")) and not bool(cur_blocks[i].get("done")):
                        cur_blocks[i] = {**cur_blocks[i], "done": True}
                        changed = True
            if len(inc_blocks) > len(cur_blocks):
                cur_blocks.extend(dict(b) if isinstance(b, dict) else b for b in inc_blocks[len(cur_blocks):])
                changed = True
        if changed:
            cur_pl["blocks"] = cur_blocks
            done_cnt = sum(1 for b in cur_blocks if isinstance(b, dict) and b.get("done"))
            tot = len(cur_blocks)
            prog = dict(cur_pl.get("progress") or {})
            prog["done"] = done_cnt
            prog["total"] = tot
            prog["ratio"] = round(done_cnt / tot, 4) if tot else 0
            cur_pl["progress"] = prog
            db.update("plans", "date", day, {"payload": config.dumps(cur_pl)})
            applied.append({"date": day, "action": "plan_blocks_unioned"})
    return applied


def merge_learn_rules(incoming_rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按规则 id / 文本合并学习习惯规则（保留两边定制，不互相清空）。"""
    if not incoming_rules:
        return []
    prof = learner.get_profile()
    prefs = dict(prof.get("prefs") or {})
    existing = list(prefs.get("rules") or [])
    by_id = {str(r.get("id") or ""): i for i, r in enumerate(existing) if isinstance(r, dict) and r.get("id")}
    changed = False
    applied: list[dict[str, Any]] = []
    for r in incoming_rules:
        if not isinstance(r, dict):
            continue
        txt = str(r.get("text") or "").strip()
        if not txt:
            continue
        rid = str(r.get("id") or f"r_mob_{sha256_text(txt)[:8]}")
        clean_r = {
            "id": rid,
            "category": str(r.get("category") or "专属习惯").strip() or "专属习惯",
            "text": txt,
            "enabled": bool(r.get("enabled", True)),
        }
        if rid in by_id:
            if existing[by_id[rid]] != clean_r:
                existing[by_id[rid]] = clean_r
                changed = True
                applied.append({"rule_id": rid, "action": "rule_updated"})
        else:
            existing.append(clean_r)
            by_id[rid] = len(existing) - 1
            changed = True
            applied.append({"rule_id": rid, "action": "rule_added"})
    if changed:
        prefs["rules"] = existing
        learner.update_profile({"prefs": prefs})
    return applied


def merge_chat_sessions(incoming_sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """幂等合并跨端对话会话与消息（移动端直连对话同步回电脑侧栏，不覆盖已有消息）。"""
    applied: list[dict[str, Any]] = []
    for s in incoming_sessions or []:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("id") or "").strip()
        if not sid:
            continue
        now = db.now()
        s_created = str(s.get("created") or now)
        s_updated = str(s.get("updated") or now)
        s_title = str(s.get("title") or "跨端同步对话").strip()[:120] or "跨端同步对话"
        s_mode = str(s.get("mode") or "chat")
        if s_mode not in ("chat", "tutor", "feynman", "quiz", "reading"):
            s_mode = "chat"
        s_summary = str(s.get("summary") or "")[:4000]
        raw_meta = s.get("meta")
        inc_meta = config.loads(raw_meta, None) if isinstance(raw_meta, str) else (dict(raw_meta) if isinstance(raw_meta, dict) else None)
        cur_s = db.q1("SELECT id, updated, summary, meta FROM sessions WHERE id=?", (sid,))
        if not cur_s:
            try:
                sess_row: dict[str, Any] = {
                    "id": sid,
                    "title": s_title,
                    "mode": s_mode,
                    "topic": str(s.get("topic") or "")[:120],
                    "summary": s_summary,
                    "created": s_created,
                    "updated": s_updated,
                    "archived": 0,
                    "pinned": 1 if s.get("pinned") else 0,
                    "ended": 0,
                }
                if isinstance(inc_meta, dict) and inc_meta:
                    sess_row["meta"] = config.dumps(inc_meta)
                db.insert("sessions", sess_row)
                applied.append({"session_id": sid, "action": "session_created"})
            except Exception:  # noqa: BLE001
                log.warning("Failed to insert synced chat session %s", sid, exc_info=True)
                continue
        elif s_updated > str(cur_s.get("updated") or ""):
            next_summary = s_summary if s_summary else str(cur_s.get("summary") or "")
            cur_meta = config.loads(cur_s.get("meta"), {}) if isinstance(cur_s.get("meta"), str) else {}
            if not isinstance(cur_meta, dict):
                cur_meta = {}
            merged_meta = {**cur_meta, **inc_meta} if isinstance(inc_meta, dict) and inc_meta else cur_meta
            if merged_meta:
                db.exec(
                    "UPDATE sessions SET title=?, summary=?, meta=?, updated=? WHERE id=?",
                    (s_title, next_summary, config.dumps(merged_meta), s_updated, sid),
                )
            else:
                db.exec(
                    "UPDATE sessions SET title=?, summary=?, updated=? WHERE id=?",
                    (s_title, next_summary, s_updated, sid),
                )

        msg_added = 0
        from ..harness import sessions as _sessions
        for idx, m in enumerate(s.get("messages") or []):
            if not isinstance(m, dict):
                continue
            role = str(m.get("role") or "")
            content = str(m.get("content") or "")
            if role not in ("user", "assistant") or not content.strip():
                continue
            mid = str(m.get("id") or f"{sid}_m_{idx}_{sha256_text(content)[:8]}")
            if db.q1("SELECT id FROM messages WHERE id=?", (mid,)):
                continue
            try:
                clipped = content[:24000]
                db.insert("messages", {
                    "id": mid,
                    "session_id": sid,
                    "role": role,
                    "content": clipped,
                    "created": str(m.get("created") or s_updated),
                    "hidden": 0,
                })
                _sessions.sync_message_fts(mid, sid, role, clipped, hidden=0)
                msg_added += 1
            except Exception:  # noqa: BLE001
                log.warning("Failed to insert synced message %s into session %s", mid, sid, exc_info=True)
        if msg_added > 0:
            applied.append({"session_id": sid, "action": "messages_merged", "count": msg_added})
    return applied


def merge_user_preferences(incoming_prefs: dict[str, Any] | None) -> list[dict[str, Any]]:
    """安全合并来自移动端/云端的学段、专业、称呼、每日学习时长等个人档案设置，并通过统一偏好副作用管道联动。"""
    if not isinstance(incoming_prefs, dict) or not incoming_prefs:
        return []
    cur = db.get_setting("user_preferences", {})
    if not isinstance(cur, dict):
        cur = {}
    cur = dict(cur)
    applied: list[dict[str, Any]] = []

    prof_changed = False
    daily_changed = False
    lang_changed = False

    inc_prof = incoming_prefs.get("profile")
    if isinstance(inc_prof, dict) and inc_prof:
        cur_prof = dict(cur.get("profile") or {}) if isinstance(cur.get("profile"), dict) else {}
        inc_ts = float(incoming_prefs.get("profile_updated_at") or inc_prof.get("updated_at") or 0)
        cur_ts = float(cur.get("profile_updated_at") or cur_prof.get("updated_at") or 0)
        for k in ("display_name", "tutor_name", "stage", "grade", "major", "learning_tracks", "bio", "daily_minutes", "onboarded", "language"):
            v = inc_prof.get(k)
            if v is None or v == "" or v == []:
                continue
            if (not cur_prof.get(k)) or (inc_ts > 0 and inc_ts > cur_ts):
                if cur_prof.get(k) != v:
                    cur_prof[k] = v
                    prof_changed = True
                    if k == "daily_minutes":
                        daily_changed = True
                    elif k == "language":
                        lang_changed = True
        if prof_changed:
            cur["profile"] = cur_prof
            cur["profile_updated_at"] = max(inc_ts, cur_ts) or int(datetime.now(timezone.utc).timestamp() * 1000)
            applied.append({"action": "user_preferences_merged"})

    ap_changed = False
    inc_ap = incoming_prefs.get("appearance")
    if isinstance(inc_ap, dict) and inc_ap:
        cur_ap = dict(cur.get("appearance") or {}) if isinstance(cur.get("appearance"), dict) else {}
        inc_ap_ts = float(incoming_prefs.get("appearance_updated_at") or 0)
        cur_ap_ts = float(cur.get("appearance_updated_at") or 0)
        for k in ("theme", "ui_skin", "palette", "custom_accent", "guide_style", "button_style", "canvas_motif", "motion", "font_body", "density", "language"):
            v = inc_ap.get(k)
            if v is None or v == "":
                continue
            if (cur_ap.get(k) in (None, "")) or (inc_ap_ts > 0 and inc_ap_ts > cur_ap_ts):
                if cur_ap.get(k) != v:
                    cur_ap[k] = v
                    ap_changed = True
                    if k == "language":
                        lang_changed = True
        if ap_changed:
            cur["appearance"] = cur_ap
            cur["appearance_updated_at"] = max(inc_ap_ts, cur_ap_ts) or int(datetime.now(timezone.utc).timestamp() * 1000)
            applied.append({"action": "appearance_merged"})

    if prof_changed or ap_changed:
        db.set_setting("user_preferences", cur)
        invalidate_today = prefs_mod.apply_preferences_tx_side_effects(
            cur,
            sync_profile=prof_changed,
            sync_sprint_from_profile_daily=daily_changed,
            sync_language=lang_changed,
            source="sync_bundle_prefs_merge",
        )
        prefs_mod.run_post_preferences_invalidation(
            invalidate_today_plan=invalidate_today,
            source="sync_bundle_prefs_merge",
        )
    return applied


def merge_goals_list(incoming_goals: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """幂等合并移动端离线新建的学习目标。"""
    applied: list[dict[str, Any]] = []
    for g in incoming_goals or []:
        if not isinstance(g, dict) or not g.get("id") or not g.get("title"):
            continue
        if db.q1("SELECT id FROM goals WHERE id=?", (str(g["id"]),)):
            continue
        try:
            c_val = g.get("concepts")
            db.insert("goals", {
                "id": str(g["id"]),
                "title": str(g["title"]),
                "target_date": g.get("target_date"),
                "daily_minutes": int(g.get("daily_minutes") or 60),
                "concepts": json.dumps(c_val, ensure_ascii=False) if not isinstance(c_val, str) else c_val,
                "active": 1 if g.get("active", 1) else 0,
                "created": str(g.get("created") or db.now()),
            }, replace=True)
            applied.append({"goal_id": str(g["id"]), "action": "goal_created"})
        except Exception:  # noqa: BLE001
            log.warning("Failed to merge synced goal %s", g.get("id"), exc_info=True)
    return applied


def merge_plan_completions(completions: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """合并移动端离线勾选的今日学习计划完成状态。"""
    applied: list[dict[str, Any]] = []
    for item in completions or []:
        if not isinstance(item, dict):
            continue
        try:
            idx = int(item.get("index"))
            done = bool(item.get("done", True))
            date_str = item.get("date") or None
            planner.complete_block(date_str, idx, done=done)
            applied.append({"plan_index": idx, "done": done, "action": "plan_block_updated"})
        except Exception:  # noqa: BLE001
            log.warning("Failed to merge synced plan completion item %r", item, exc_info=True)
    return applied


async def merge_full_bundle_into_db(
    incoming: dict[str, Any],
    *,
    for_local_backup: bool = False,
    skip_older_snapshot: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """将来自云数据库或快照包的完整学习数据合并入本地 SQLite 与笔记库。"""
    private_vault = net_guard.get_privacy_flags()["private_vault"]
    in_notes = incoming.get("notes") or []
    note_items = [
        {
            "path": n.get("path"),
            "content": n.get("content") or n.get("body") or "",
            "base_sha256": n.get("base_sha256") or "",
            "base_hash": n.get("base_hash") or "",
            "base_mtime": n.get("base_mtime"),
            "base_updated": n.get("base_updated") or "",
            "updated_at": n.get("updated_at") or n.get("updated") or "",
            "device_name": n.get("device_name") or incoming.get("server_name") or "",
        }
        for n in in_notes
        if isinstance(n, dict) and n.get("path")
    ]
    applied, conflicts = merge_notes_into_store(
        note_items,
        peer_device_name=str(incoming.get("server_name") or "remote"),
        allow_implicit_conflict=(not for_local_backup and not skip_older_snapshot),
        skip_older_snapshot=skip_older_snapshot,
    )
    if incoming.get("deleted_notes"):
        applied.extend(merge_deleted_notes_into_store(incoming.get("deleted_notes") or []))

    incoming_kbs = [k for k in (incoming.get("kbs") or []) if isinstance(k, dict) and str(k.get("name") or "").strip()]
    kb_meta_by_name = {str(k["name"]).strip(): k for k in incoming_kbs}
    kb_meta_by_id = {str(k["id"]): k for k in incoming_kbs if k.get("id")}

    # 全部同步 SQLite 合并在一个原子事务内完成（严禁在 db.tx() 锁内执行 await）
    with db.tx():
        if incoming.get("learn_rules"):
            applied.extend(merge_learn_rules(incoming.get("learn_rules") or []))
        if incoming.get("chat_sessions"):
            applied.extend(merge_chat_sessions(incoming.get("chat_sessions") or []))
        if incoming.get("user_preferences"):
            applied.extend(merge_user_preferences(incoming.get("user_preferences")))
        if incoming.get("plan_completions"):
            applied.extend(merge_plan_completions(incoming.get("plan_completions")))
        if incoming.get("plans"):
            applied.extend(merge_plans(incoming.get("plans") or []))

        for m in incoming.get("memories") or []:
            if not isinstance(m, dict) or not m.get("id") or not m.get("content"):
                continue
            if not db.q1("SELECT id FROM memory_items WHERE id=?", (m["id"],)):
                try:
                    db.insert("memory_items", {
                        "id": m["id"],
                        "strategy": m.get("strategy") or "v6",
                        "kind": m.get("kind") or "fact",
                        "key": m.get("key") or "",
                        "content": m.get("content") or "",
                        "created": m.get("updated") or db.now(),
                        "updated": m.get("updated") or db.now(),
                    })
                except Exception:  # noqa: BLE001
                    log.warning("Failed to merge synced memory item %s", m.get("id"), exc_info=True)

        existing_kbs = {k["name"]: k for k in kb_mod.list_kbs()}
        for kmeta in incoming_kbs:
            kb_name = str(kmeta.get("name") or "").strip()
            if not kb_name or kb_name in existing_kbs:
                continue
            try:
                created_kb = kb_mod.create_kb(
                    kb_name,
                    str(kmeta.get("description") or ""),
                    allow_cloud=bool(kmeta.get("allow_cloud", True)),
                    contextual=bool(kmeta.get("contextual", False)),
                    chunk_size=int(kmeta.get("chunk_size") or 600),
                )
                existing_kbs[kb_name] = created_kb
            except Exception:  # noqa: BLE001
                log.warning("Failed to create synced KB %s", kb_name, exc_info=True)

        media_in = incoming.get("media_lessons") or []
        for ml in media_in:
            if not isinstance(ml, dict) or not ml.get("id"):
                continue
            try:
                if db.q1("SELECT id FROM media_lessons WHERE id=?", (ml["id"],)):
                    continue
                now_m = db.now()
                notes_md = ml.get("notes_markdown")
                if notes_md is None and isinstance(ml.get("notes"), str):
                    notes_md = ml.get("notes")
                db.insert("media_lessons", {
                    "id": str(ml["id"]),
                    "title": str(ml.get("title") or "未命名课程"),
                    "source_type": str(ml.get("source_type") or "local_video"),
                    "media_filename": str(ml.get("media_filename") or ""),
                    "mime_type": str(ml.get("mime_type") or ""),
                    "source_url": str(ml.get("source_url") or ""),
                    "duration_sec": float(ml.get("duration_sec") or 0),
                    "transcript_json": json.dumps(ml.get("transcript") or [], ensure_ascii=False),
                    "chapters_json": json.dumps(ml.get("chapters") or [], ensure_ascii=False),
                    "notes_markdown": str(notes_md or ""),
                    "notes_path": str(ml.get("notes_path") or ""),
                    "mindmap_mermaid": str(ml.get("mindmap_mermaid") or ""),
                    "slides_json": json.dumps(ml.get("slides") or [], ensure_ascii=False),
                    "qa_history_json": json.dumps(ml.get("qa_history") or [], ensure_ascii=False),
                    "tags_json": json.dumps(ml.get("tags") or [], ensure_ascii=False),
                    "playback_sec": float(ml.get("playback_sec") or 0),
                    "completed_chapters_json": json.dumps(ml.get("completed_chapters") or [], ensure_ascii=False),
                    "created": str(ml.get("created") or now_m),
                    "updated": str(ml.get("updated") or now_m),
                }, replace=True)
            except Exception:  # noqa: BLE001
                log.warning("Failed to merge synced media_lesson %s", ml.get("id"), exc_info=True)

        learn_in = incoming.get("learn")
        if isinstance(learn_in, dict):
            try:
                prof = learn_in.get("profile")
                if isinstance(prof, dict) and prof:
                    learner.update_profile(prof)
            except Exception:  # noqa: BLE001
                log.warning("Failed to merge synced learner profile", exc_info=True)
            for g in learn_in.get("goals") or []:
                if not isinstance(g, dict) or not g.get("id") or not g.get("title"):
                    continue
                if not db.q1("SELECT id FROM goals WHERE id=?", (g["id"],)):
                    try:
                        c_val = g.get("concepts")
                        db.insert("goals", {
                            "id": str(g["id"]),
                            "title": str(g["title"]),
                            "target_date": g.get("target_date"),
                            "daily_minutes": int(g.get("daily_minutes") or 60),
                            "concepts": json.dumps(c_val, ensure_ascii=False) if not isinstance(c_val, str) else c_val,
                            "active": 1 if g.get("active", 1) else 0,
                            "created": str(g.get("created") or db.now()),
                        }, replace=True)
                    except Exception:  # noqa: BLE001
                        log.warning("Failed to merge synced learn goal %s", g.get("id"), exc_info=True)
            for qs in learn_in.get("question_sets") or []:
                if not isinstance(qs, dict) or not qs.get("id"):
                    continue
                if not db.q1("SELECT id FROM question_sets WHERE id=?", (qs["id"],)):
                    try:
                        meta_val = qs.get("meta")
                        db.insert("question_sets", {
                            "id": str(qs["id"]),
                            "name": str(qs.get("name") or qs.get("title") or "同步题集"),
                            "source": str(qs.get("source") or "sync"),
                            "description": str(qs.get("description") or ""),
                            "created": str(qs.get("created") or db.now()),
                            "meta": json.dumps(meta_val, ensure_ascii=False) if meta_val is not None and not isinstance(meta_val, str) else meta_val,
                        }, replace=True)
                    except Exception:  # noqa: BLE001
                        log.warning("Failed to merge synced question_set %s", qs.get("id"), exc_info=True)
            for q in learn_in.get("questions") or []:
                if not isinstance(q, dict) or not q.get("id") or not q.get("stem"):
                    continue
                if not db.q1("SELECT id FROM questions WHERE id=?", (q["id"],)):
                    try:
                        opts = q.get("options")
                        cids = q.get("concepts") if q.get("concepts") is not None else q.get("concept_ids")
                        db.insert("questions", {
                            "id": str(q["id"]),
                            "set_id": q.get("set_id"),
                            "stem": str(q["stem"]),
                            "qtype": str(q.get("qtype") or q.get("type") or "short"),
                            "options": json.dumps(opts, ensure_ascii=False) if opts is not None and not isinstance(opts, str) else opts,
                            "answer": str(q.get("answer") or ""),
                            "explanation": str(q.get("explanation") or ""),
                            "concepts": json.dumps(cids, ensure_ascii=False) if cids is not None and not isinstance(cids, str) else (cids or "[]"),
                            "difficulty": float(q.get("difficulty") if q.get("difficulty") is not None else 0.5),
                            "source": str(q.get("source") or "sync"),
                            "source_url": q.get("source_url"),
                            "verified": 1 if q.get("verified") else 0,
                            "created": str(q.get("created") or db.now()),
                        }, replace=True)
                    except Exception:  # noqa: BLE001
                        log.warning("Failed to merge synced question %s", q.get("id"), exc_info=True)
            for wb in learn_in.get("wrong_book") or []:
                if not isinstance(wb, dict) or not wb.get("question_id"):
                    continue
                if not db.q1("SELECT question_id FROM wrong_book WHERE question_id=?", (wb["question_id"],)):
                    try:
                        ana = wb.get("analysis")
                        db.insert("wrong_book", {
                            "question_id": str(wb["question_id"]),
                            "cause": str(wb.get("cause") or wb.get("error_type") or "概念不清"),
                            "count": int(wb.get("count") or 1),
                            "last_wrong": str(wb.get("last_wrong") or db.now()),
                            "card_id": wb.get("card_id"),
                            "graduated": 1 if wb.get("graduated") else 0,
                            "streak": int(wb.get("streak") or 0),
                            "analysis": json.dumps(ana, ensure_ascii=False) if ana is not None and not isinstance(ana, str) else ana,
                        }, replace=True)
                    except Exception:  # noqa: BLE001
                        log.warning("Failed to merge synced wrong_book %s", wb.get("question_id"), exc_info=True)
            for card in learn_in.get("cards") or []:
                if not isinstance(card, dict) or not card.get("id"):
                    continue
                if not db.q1("SELECT id FROM review_cards WHERE id=?", (card["id"],)):
                    try:
                        db.insert("review_cards", {
                            "id": str(card["id"]),
                            "kind": str(card.get("kind") or "concept"),
                            "ref_id": str(card.get("ref_id") or card["id"]),
                            "front": str(card.get("front") or ""),
                            "back": str(card.get("back") or ""),
                            "stability": float(card.get("stability") or 0.0),
                            "difficulty": float(card.get("difficulty") or 0.0),
                            "due": str(card.get("due") or db.now()),
                            "last_review": card.get("last_review"),
                            "reps": int(card.get("reps") or 0),
                            "lapses": int(card.get("lapses") or 0),
                            "state": str(card.get("state") or "new"),
                            "created": str(card.get("created") or db.now()),
                        }, replace=True)
                    except Exception:  # noqa: BLE001
                        log.warning("Failed to merge synced review_card %s", card.get("id"), exc_info=True)
            if learn_in.get("attempts"):
                applied.extend(merge_attempts(learn_in.get("attempts") or []))
            if learn_in.get("review_logs"):
                applied.extend(merge_review_logs(learn_in.get("review_logs") or []))
            if learn_in.get("plans"):
                applied.extend(merge_plans(learn_in.get("plans") or []))

        if incoming.get("attempts"):
            applied.extend(merge_attempts(incoming.get("attempts") or []))
        if incoming.get("review_logs"):
            applied.extend(merge_review_logs(incoming.get("review_logs") or []))
        if incoming.get("card_reviews"):
            applied.extend(merge_card_reviews(incoming.get("card_reviews") or []))

        graph_in = incoming.get("graph") if isinstance(incoming.get("graph"), dict) else None
        concept_remap = merge_graph_nodes_and_edges(graph_in)
        all_cbe: list[dict[str, Any]] = []
        if graph_in and isinstance(graph_in.get("concept_behavior_events"), list):
            all_cbe.extend(graph_in["concept_behavior_events"])
        if isinstance(incoming.get("concept_behavior_events"), list):
            all_cbe.extend(incoming["concept_behavior_events"])
        if all_cbe:
            ev_applied, _affected_cids = merge_concept_behavior_events(all_cbe, concept_id_remap=concept_remap)
            applied.extend(ev_applied)

    # 异步文档索引与图谱同步（置于 db.tx() 之外以避免跨 await 持锁）
    existing_kbs = {k["name"]: k for k in kb_mod.list_kbs()}
    for d in incoming.get("kb_docs") or []:
        if not isinstance(d, dict) or not d.get("text"):
            continue
        kb_name = str(d.get("kb_name") or "同步知识库").strip()
        target_kb = existing_kbs.get(kb_name)
        if target_kb and not for_local_backup and private_vault and not bool(target_kb.get("allow_cloud", True)):
            continue
        if not target_kb:
            kmeta = kb_meta_by_name.get(kb_name) or kb_meta_by_id.get(str(d.get("kb_id") or "")) or {}
            target_kb = kb_mod.create_kb(
                kb_name,
                str(kmeta.get("description") or "由跨端数据库同步自动恢复"),
                allow_cloud=bool(kmeta.get("allow_cloud", True)),
                contextual=bool(kmeta.get("contextual", False)),
                chunk_size=int(kmeta.get("chunk_size") or 600),
            )
            existing_kbs[kb_name] = target_kb
        doc_titles = {x["title"] for x in kb_mod.list_documents(target_kb["id"])}
        title = str(d.get("title") or "同步资料").strip()
        if title not in doc_titles:
            try:
                await kb_mod.add_document(target_kb["id"], title=title, text=str(d["text"]), source=str(d.get("source") or "sync"))
            except Exception:  # noqa: BLE001
                log.warning("Failed to add synced KB document %s to %s", title, kb_name, exc_info=True)

    try:
        from ..graph.auto_link import sync_vault_and_kb_to_graph
        await sync_vault_and_kb_to_graph()
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync vault and KB to graph after bundle merge", exc_info=True)

    return applied, conflicts


async def execute_lan_sync_merge(
    payload: dict[str, Any],
    *,
    device_id: str,
    device_name: str,
    port: int,
    issued_token: str = "",
) -> dict[str, Any]:
    """执行双端同步合并（供直连 /lan-sync 与 AEAD /envelope 复用）。"""
    applied: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []

    bundle_in = payload.get("bundle")
    if isinstance(bundle_in, dict) and bundle_in:
        a1, c1 = await merge_full_bundle_into_db(bundle_in)
        applied.extend(a1)
        conflicts.extend(c1)

    deleted_in = payload.get("deleted_notes") or []
    if deleted_in:
        applied.extend(merge_deleted_notes_into_store(deleted_in))

    notes_in = payload.get("notes") or []
    if notes_in:
        a2, c2 = merge_notes_into_store(
            notes_in,
            peer_device_name=device_name,
            peer_device_id=device_id,
        )
        applied.extend(a2)
        conflicts.extend(c2)
        try:
            from ..graph.auto_link import sync_vault_and_kb_to_graph
            await sync_vault_and_kb_to_graph()
        except Exception as exc:  # noqa: BLE001
            log.debug("Failed to sync vault to graph after LAN note merge: %s", exc)

    now = db.now()
    with db.tx():
        if payload.get("attempts"):
            applied.extend(merge_attempts(payload["attempts"]))
        if payload.get("review_logs"):
            applied.extend(merge_review_logs(payload["review_logs"]))
        if payload.get("card_reviews"):
            applied.extend(merge_card_reviews(payload["card_reviews"]))
        if payload.get("concept_behavior_events"):
            ev_applied, _aff = merge_concept_behavior_events(payload["concept_behavior_events"])
            applied.extend(ev_applied)
        if payload.get("plans"):
            applied.extend(merge_plans(payload["plans"]))
        if payload.get("learn_rules"):
            applied.extend(merge_learn_rules(payload["learn_rules"]))
        if payload.get("chat_sessions"):
            applied.extend(merge_chat_sessions(payload["chat_sessions"]))
        if payload.get("user_preferences"):
            applied.extend(merge_user_preferences(payload["user_preferences"]))
        if payload.get("goals"):
            applied.extend(merge_goals_list(payload["goals"]))
        if payload.get("plan_completions"):
            applied.extend(merge_plan_completions(payload["plan_completions"]))
        db.set_setting("last_mobile_sync_at", now)
        record_peer_device(device_name, role="手机端", state="paired", device_id=device_id)

    merged_bundle = build_sync_bundle()
    friendly_name = sync_crypto.sanitize_friendly_device_name()
    mdns_host = sync_crypto.make_mdns_hostname(friendly_name)
    mdns_url = f"http://{mdns_host}:{port}"
    host_ident = sync_crypto.get_or_create_host_identity()
    return {
        "ok": True,
        "mode": "lan_direct",
        "server_name": friendly_name,
        "host_device_id": host_ident["host_device_id"],
        "server_time": now,
        "mdns_host": mdns_host,
        "mdns_url": mdns_url,
        "recommended_url": mdns_url,
        "lan_urls": [mdns_url],
        "device_id": device_id,
        "device_name": device_name,
        **({"device_token": issued_token} if issued_token else {}),
        "applied": applied,
        "conflicts": conflicts,
        "counts": collect_counts(),
        "bundle": merged_bundle,
    }
