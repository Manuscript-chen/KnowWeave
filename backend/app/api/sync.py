"""跨端学习数据互联与同步 API（学习账号数据库同步 + 外部云数据库直连 + 便携数据库快照包，兼容旧测试接口）。

严格安全约定：
- 绝不读取、打包、上传或下发任何 secrets.json / keyring 中的 AI 模型 API Key、Token 或明文密码。
- 学习账号密码使用 PBKDF2-HMAC-SHA256（200,000 轮随机盐）单向哈希，会话令牌仅保存 SHA-256 摘要。
- 外部云数据库连接凭证仅存于系统钥匙串 / 加密 secrets 存储，绝不回显给前端。
- 冲突策略采用「最近修改优先（LWW）+ 自动保留 .conflict-*.md 冲突副本」。
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import posixpath
import re
import secrets
import socket
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from .. import db, mdns_discovery, net_guard, sync_crypto
from ..learn import exercises, fsrs, learner, planner
from ..providers import registry
from ..rag import kb as kb_mod
from ..vault import store

router = APIRouter(prefix="/api/sync", tags=["sync"])


def _ensure_sync_tables() -> None:
    """Deprecated compatibility no-op: sync_* tables are managed in app.db.MIGRATIONS."""
    db.conn()


def _device_from_token(token: str | None) -> dict[str, Any] | None:
    tok = (token or "").strip()
    if not tok:
        return None
    th = _hash_token(tok)
    row = db.q1(
        "SELECT device_id, device_name, role, created, last_seen FROM sync_devices WHERE token_hash=? AND revoked=0",
        (th,),
    )
    if not row:
        return None
    now = db.now()
    db.exec("UPDATE sync_devices SET last_seen=? WHERE device_id=?", (now, row["device_id"]))
    out = dict(row)
    out["last_seen"] = now
    return out


def _issue_device_token(device_id: str | None, device_name: str | None, role: str = "手机端") -> tuple[str, str]:
    """为单台手机/平板签发持久化设备同步令牌（按 device_id 隔离，支持多设备共存与独立撤销）。"""
    clean_id = re.sub(r"[^A-Za-z0-9_.:-]", "", (device_id or "").strip())[:48]
    if not clean_id:
        clean_id = f"dev_{secrets.token_hex(6)}"
    clean_name = (device_name or "知络手机端").strip()[:48] or "知络手机端"
    clean_role = (role or "手机端").strip()[:16] or "手机端"
    raw_token = f"kwdev_{secrets.token_urlsafe(32)}"
    now = db.now()
    existing = db.q1("SELECT created FROM sync_devices WHERE device_id=?", (clean_id,))
    db.insert(
        "sync_devices",
        {
            "device_id": clean_id,
            "device_name": clean_name,
            "role": clean_role,
            "token_hash": _hash_token(raw_token),
            "created": (existing["created"] if existing else now),
            "last_seen": now,
            "revoked": 0,
        },
        replace=True,
    )
    return clean_id, raw_token


def _hash_password(password: str, salt_hex: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 200_000)
    return dk.hex()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _extract_bearer(authorization: str | None) -> str:
    if not authorization:
        return ""
    s = authorization.strip()
    if s.lower().startswith("bearer "):
        return s[7:].strip()
    return ""


def _account_from_token(token: str) -> dict | None:
    if not token:
        return None
    th = _hash_token(token)
    row = db.q1(
        """SELECT a.id, a.username, a.created, a.updated
           FROM sync_tokens t JOIN sync_accounts a ON a.id = t.account_id
           WHERE t.token_hash = ?""",
        (th,),
    )
    return dict(row) if row else None


PAIR_PIN_TTL_SEC = 900  # 15 分钟短时效配对码


def _get_or_create_pin(force_rotate: bool = False) -> str:
    pin = db.get_setting("sync_pair_pin")
    exp_raw = db.get_setting("sync_pair_pin_exp")
    now_dt = datetime.now(timezone.utc)
    expired = False
    if exp_raw and isinstance(exp_raw, str):
        try:
            exp_dt = datetime.fromisoformat(exp_raw.replace("Z", "+00:00"))
            if exp_dt <= now_dt:
                expired = True
        except Exception:  # noqa: BLE001
            expired = True
    else:
        expired = True

    if force_rotate or expired or not pin or not isinstance(pin, str) or len(pin) != 6 or not pin.isdigit():
        pin = f"{secrets.randbelow(900000) + 100000:06d}"
        exp_iso = (now_dt + timedelta(seconds=PAIR_PIN_TTL_SEC)).isoformat()
        db.set_setting("sync_pair_pin", pin)
        db.set_setting("sync_pair_pin_exp", exp_iso)
    return pin


def _get_pin_exp_iso() -> str:
    _get_or_create_pin(force_rotate=False)
    return str(db.get_setting("sync_pair_pin_exp") or "")


def _save_pre_restore_snapshot(label: str = "_pre_restore") -> dict[str, Any]:
    snap_id = f"pre_{db.new_id()[:10]}"
    now = db.now()
    bundle = _build_sync_bundle(for_local_backup=True)
    counts = _collect_counts()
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


def _lan_ips() -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()

    def _add(ip: str) -> None:
        s = (ip or "").strip()
        if not s or ":" in s or s in seen:
            return
        if s.startswith(("127.", "169.254.", "0.", "198.18.", "198.19.", "2.0.", "255.")):
            return
        try:
            addr = ipaddress.IPv4Address(s)
            if addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified:
                return
        except Exception:  # noqa: BLE001
            return
        seen.add(s)
        candidates.append(s)

    # 1) 枚举主机所有网卡 IPv4 地址（避免单次 UDP 路由命中虚拟 VPN 网卡而漏掉真实 Wi-Fi IP）
    try:
        hostname = socket.gethostname()
        for ip in socket.gethostbyname_ex(hostname)[2]:
            _add(ip)
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            if info and info[4]:
                _add(info[4][0])
    except Exception:  # noqa: BLE001
        pass

    # 2) 针对常见家庭/热点网段做无发包 UDP 路由探测
    for probe_target in ("192.168.0.1", "192.168.1.1", "192.168.31.1", "172.20.10.1", "10.0.0.1", "223.5.5.5"):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.12)
            sock.connect((probe_target, 80))
            _add(sock.getsockname()[0])
            sock.close()
        except Exception:  # noqa: BLE001
            pass

    def _score(ip: str) -> tuple[int, int, str]:
        # 优先真实局域网 Wi-Fi / 手机热点网段，其次内网网段，最后虚拟组网段
        is_virtual_gw = 1 if ip.endswith(".1") or ip.startswith(("192.168.56.", "192.168.122.", "172.17.")) else 0
        if ip.startswith("192.168."):
            tier = 0
        elif ip.startswith("172."):
            try:
                second = int(ip.split(".")[1])
                tier = 1 if 16 <= second <= 31 else 4
            except Exception:  # noqa: BLE001
                tier = 4
        elif ip.startswith("10."):
            tier = 2
        elif ip.startswith("100."):
            tier = 3
        else:
            tier = 5
        return (tier, is_virtual_gw, ip)

    candidates.sort(key=_score)
    return candidates


def _is_loopback(req: Request | None) -> bool:
    return sync_crypto.is_loopback_request(req)


def _is_private_lan_client(req: Request) -> bool:
    if _is_loopback(req):
        return True
    host = ((req.client.host if req.client else "") or "").strip()
    if not host:
        return False
    if host.startswith("::ffff:"):
        host = host[7:]
    try:
        addr = ipaddress.ip_address(host)
        if addr.is_loopback or addr.is_private:
            return True
        # Tailscale / Carrier-grade NAT (100.64.0.0/10)
        if isinstance(addr, ipaddress.IPv4Address) and addr in ipaddress.IPv4Network("100.64.0.0/10"):
            return True
    except Exception:  # noqa: BLE001
        return False
    return False


def _is_revoked_device_id(device_id: str | None) -> bool:
    clean_id = re.sub(r"[^A-Za-z0-9_.:-]", "", (device_id or "").strip())[:48]
    if not clean_id:
        return False
    row = db.q1("SELECT revoked FROM sync_devices WHERE device_id=?", (clean_id,))
    return bool(row and int(row.get("revoked") or 0) == 1)


def _client_host_str(req: Request | None) -> str:
    if req is None or getattr(req, "client", None) is None:
        return ""
    return (getattr(req.client, "host", None) or "").strip()


def _verify_pin_with_backoff(
    req: Request | None,
    incoming_pin: str,
    *,
    device_id: str | None = None,
    detail: str = "同步认证未通过，请重新扫码配对、登录账号或核对 6 位验证码",
) -> None:
    host = _client_host_str(req)
    retry_after = sync_crypto.check_pin_lockout(host, device_id)
    if retry_after > 0:
        raise HTTPException(
            429,
            f"配对码连续输错次数过多，已触发退避限流锁定，请在 {retry_after} 秒后重试",
            headers={"Retry-After": str(retry_after)},
        )
    pin_clean = (incoming_pin or "").strip()
    if not pin_clean:
        raise HTTPException(401, detail)
    expected = _get_or_create_pin()
    if not hmac.compare_digest(pin_clean, expected):
        lock_sec = sync_crypto.record_pin_failure(host, device_id)
        if lock_sec > 0:
            raise HTTPException(
                429,
                f"配对码连续输错次数过多，已触发退避限流锁定，请在 {lock_sec} 秒后重试",
                headers={"Retry-After": str(lock_sec)},
            )
        raise HTTPException(401, detail)
    sync_crypto.clear_pin_failures(host, device_id)


def _check_auth(
    req: Request,
    pin: str | None,
    authorization: str | None = None,
    device_token: str | None = None,
    device_id: str | None = None,
) -> dict | None:
    """支持持久化设备令牌（X-Device-Token / Bearer kwdev_...）、学习账号 Bearer Token、本机回环或 6 位 PIN 鉴权。"""
    dtok = (device_token or "").strip()
    if dtok:
        dev = _device_from_token(dtok)
        if not dev:
            raise HTTPException(401, "设备同步凭证已被撤销或失效，请重新扫码配对")
        return {"device": dev}
    tok = _extract_bearer(authorization)
    if tok:
        if tok.startswith("kwdev_"):
            dev = _device_from_token(tok)
            if not dev:
                raise HTTPException(401, "设备同步凭证已被撤销或失效，请重新扫码配对")
            return {"device": dev}
        acc = _account_from_token(tok)
        if not acc:
            raise HTTPException(401, "账号登录凭证已失效，请重新登录学习账号")
        return acc
    if _is_loopback(req) and not pin:
        return None
    _verify_pin_with_backoff(req, pin or "", device_id=device_id)
    return None


def _sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def _collect_counts() -> dict[str, int]:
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


def _normalize_sync_path(raw_path: str | None) -> str:
    s = str(raw_path or "").strip().replace("\\", "/").lstrip("/")
    if not s:
        return ""
    if re.match(r"^[A-Za-z]:", s):
        return ""
    norm = posixpath.normpath(s)
    if norm in ("", ".") or norm.startswith(".."):
        return ""
    return norm


def _is_sync_private_note_path(raw_path: str | None) -> bool:
    """判定路径是否在同步出站/入站中被私密目录墙隔离（_private/、配置 private_folders、_memories/、_inbox/、.conflict-）。"""
    clean = _normalize_sync_path(raw_path)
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
        except Exception:  # noqa: BLE001
            pass
    return False


def _build_sync_bundle(since: str | None = None, *, for_local_backup: bool = False) -> dict[str, Any]:
    """构建完整可跨端同步的学习数据包（严格不含任何 API Key / Token / 密码，并自动排除私密文件夹笔记）。"""
    flags = net_guard.get_privacy_flags()
    private_vault = flags["private_vault"]
    all_notes = store.list_notes()
    notes_out: list[dict[str, Any]] = []
    for meta in all_notes:
        if _is_sync_private_note_path(meta.get("path")):
            continue
        full = store.read_note(meta["path"])
        if not full:
            continue
        content = full.get("content") or ""
        h = (meta.get("hash") or _sha256_text(content))[:16]
        parts = meta["path"].split("/")
        folder = parts[0] if len(parts) > 1 else "根目录"
        notes_out.append({
            "path": meta["path"],
            "title": full.get("title") or meta["path"],
            "folder": folder,
            "is_memory": meta["path"].startswith("_memories/"),
            "content": content,
            "body": full.get("body") or content,
            "hash": h,
            "updated": meta.get("updated") or "",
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

    # P2-1 同步音视频课程元数据、字幕、章节与时间戳笔记（不含体积巨大的原始 mp4 二进制）
    media_lessons_out: list[dict[str, Any]] = []
    try:
        from .media import _hydrate_lesson
        for r in db.q("SELECT * FROM media_lessons ORDER BY updated DESC"):
            hl = _hydrate_lesson(r)
            if hl:
                media_lessons_out.append(hl)
    except Exception:  # noqa: BLE001
        pass

    # 导出最近 30 条活跃会话与对话消息（供移动端/多端双向同步，不导出超长工具原始载荷）
    chat_sessions_out: list[dict[str, Any]] = []
    try:
        sess_rows = db.q(
            "SELECT id, title, mode, topic, summary, created, updated, archived, pinned "
            "FROM sessions WHERE COALESCE(archived, 0)=0 ORDER BY updated DESC LIMIT 30"
        )
        for sr in sess_rows:
            msg_rows = db.q(
                "SELECT id, role, content, created FROM messages "
                "WHERE session_id=? AND role IN ('user', 'assistant') AND COALESCE(hidden, 0)=0 "
                "ORDER BY created ASC LIMIT 60",
                (sr["id"],),
            )
            chat_sessions_out.append({
                "id": sr["id"],
                "title": sr.get("title") or "新对话",
                "mode": sr.get("mode") or "chat",
                "topic": sr.get("topic") or "",
                "summary": (sr.get("summary") or "")[:1500],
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
            })
    except Exception:  # noqa: BLE001
        pass

    prof_data = learner.get_profile()
    learn_rules_out = list(((prof_data.get("prefs") or {}).get("rules") or []))

    # 导出脱敏后的用户个人档案与外观设置（学段 / 年级 / 专业 / 跨学科方向 / 每日时长 / 称呼 / 主题，绝不含任何密钥）
    raw_uprefs = db.get_setting("user_preferences", {})
    if not isinstance(raw_uprefs, dict):
        raw_uprefs = {}
    uprefs_out: dict[str, Any] = {}
    for sec_k in ("profile", "appearance", "interaction", "appearance_updated_at", "profile_updated_at"):
        if sec_k in raw_uprefs:
            uprefs_out[sec_k] = raw_uprefs[sec_k]
    # 若 user_preferences.profile 尚未补齐而 learner_profile 已有学段/专业，则自动补全以便手机端无缝恢复
    up_prof = dict(uprefs_out.get("profile") or {}) if isinstance(uprefs_out.get("profile"), dict) else {}
    for pk, lk in (("stage", "stage"), ("grade", "grade"), ("major", "major"), ("daily_minutes", "daily_minutes"), ("display_name", "name")):
        if not up_prof.get(pk) and prof_data.get(lk):
            up_prof[pk] = prof_data.get(lk)
    if not up_prof.get("learning_tracks") and prof_data.get("learning_tracks"):
        up_prof["learning_tracks"] = list(prof_data.get("learning_tracks") or [])
    if up_prof:
        uprefs_out["profile"] = up_prof

    # 导出今日学习计划、推荐队列、暂存待学、学习周报、冲刺配置与自适应首页蓝图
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
    sprint_cfg_out = db.get_setting("sprint_config", {}) or {}

    # 导出轻量知识网节点与关联（剥离二进制 embedding 向量，补齐 source_kind 与 subjects 以便手机离线完整展示知识网）
    graph_nodes_out: list[dict[str, Any]] = []
    graph_edges_out: list[dict[str, Any]] = []
    graph_subjects_out: list[str] = []
    try:
        graph_nodes_out = [
            gn for gn in db.q(
                "SELECT id, name, subject, kind, summary, status, mastery, importance, note_path, created, updated "
                "FROM concepts ORDER BY updated DESC LIMIT 600"
            )
            if not (gn.get("note_path") and _is_sync_private_note_path(gn.get("note_path")))
        ]
        note_titles_ci = {
            str(n.get("title") or "").strip().casefold(): n["path"]
            for n in notes_out
            if not n.get("is_memory") and n.get("title")
        }
        subj_set: set[str] = set()
        kept_node_ids: set[str] = set()
        for gn in graph_nodes_out:
            kept_node_ids.add(str(gn.get("id") or ""))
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
    except Exception:  # noqa: BLE001
        pass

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
        },
        "learn": {
            "profile": prof_data,
            "goals": planner.list_goals(),
            "plan": daily_plan_out,
            "recommendations": recs_out,
            "parking": parking_out,
            "report": report_out,
            "sprint_config": sprint_cfg_out,
            "adaptive_home": adaptive_out,
            "question_sets": exercises.list_sets(),
            "questions": exercises.list_questions(),
            "wrong_book": exercises.wrong_book(include_graduated=False),
            "cards": db.q("SELECT * FROM review_cards ORDER BY due LIMIT 2000"),
        },
    }


def _merge_notes_into_store(push_notes: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    applied: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []

    for item in push_notes:
        path = str(item.get("path") or "").strip()
        content = str(item.get("content") or "")
        base_hash = str(item.get("base_hash") or "")
        cli_ts = str(item.get("updated_at") or item.get("updated") or "")
        if not path or ".conflict-" in path.lower() or _is_sync_private_note_path(path):
            continue
        existing = None
        try:
            existing = store.read_note(path)
        except Exception:  # noqa: BLE001
            existing = None

        if existing is None:
            saved = store.write_note(path, content, origin="account_sync")
            applied.append({"path": saved["path"], "action": "created", "hash": (saved.get("hash") or "")[:16]})
            continue

        cur_content = existing.get("content") or ""
        cur_hash = (existing.get("hash") or _sha256_text(cur_content))[:16]
        if content == cur_content:
            continue

        if base_hash and base_hash != cur_hash:
            srv_ts = existing.get("updated") or ""
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            stem = path[:-3] if path.lower().endswith(".md") else path
            conflict_path = f"{stem}.conflict-{stamp}.md"

            if cli_ts and srv_ts and cli_ts < srv_ts:
                store.write_note(conflict_path, content, origin="sync_conflict")
                conflicts.append({
                    "id": f"cf_{_sha256_text(path + stamp)[:10]}",
                    "path": path,
                    "conflict_copy": conflict_path,
                    "winner": "server",
                    "local_content": cur_content,
                    "remote_content": content,
                    "reason": "主机版本修改时间更新，另一端版本已保留为冲突副本，可随时选择四项冲突策略",
                })
            else:
                store.write_note(conflict_path, cur_content, origin="sync_conflict")
                saved = store.write_note(path, content, origin="account_sync")
                applied.append({"path": saved["path"], "action": "updated", "hash": (saved.get("hash") or "")[:16]})
                conflicts.append({
                    "id": f"cf_{_sha256_text(path + stamp)[:10]}",
                    "path": path,
                    "conflict_copy": conflict_path,
                    "winner": "client",
                    "local_content": content,
                    "remote_content": cur_content,
                    "reason": "当前推送版本修改时间更新，原版本已保留为冲突副本，可随时选择四项冲突策略",
                })
        else:
            saved = store.write_note(path, content, origin="account_sync")
            applied.append({"path": saved["path"], "action": "updated", "hash": (saved.get("hash") or "")[:16]})

    return applied, conflicts


def _merge_deleted_notes_into_store(deleted_notes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按墓碑时间戳执行安全删除（仅当远端删除晚于本机修改时间时删除，绝不触碰 _private）。"""
    applied: list[dict[str, Any]] = []
    for item in deleted_notes or []:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "").strip()
        del_ts = str(item.get("deleted_at") or "").strip()
        if not path or _is_sync_private_note_path(path):
            continue
        try:
            existing = store.read_note(path)
        except Exception:  # noqa: BLE001
            existing = None
        if not existing:
            continue
        cur_ts = str(existing.get("updated") or "")
        if del_ts and cur_ts and del_ts < cur_ts:
            # 本机在删除之后又修改过该笔记，按 LWW 保留本机更新版
            continue
        try:
            store.delete_note(path)
            applied.append({"path": path, "action": "deleted"})
        except Exception:  # noqa: BLE001
            pass
    return applied


def _merge_card_reviews(card_reviews: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """幂等回放移动端离线闪卡复习记录（仅当复习时间晚于本机 last_review 时执行）。"""
    applied: list[dict[str, Any]] = []
    for item in card_reviews or []:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("card_id") or "").strip()
        try:
            rating = int(item.get("rating") or 0)
        except (TypeError, ValueError):
            continue
        rev_ts = str(item.get("reviewed_at") or "").strip()
        if not cid or rating not in (1, 2, 3, 4):
            continue
        row = db.q1("SELECT id, last_review FROM review_cards WHERE id=?", (cid,))
        if not row:
            continue
        prev_ts = str(row.get("last_review") or "")
        if prev_ts and rev_ts and rev_ts <= prev_ts:
            continue
        try:
            now_dt = datetime.fromisoformat(rev_ts.replace("Z", "+00:00")) if rev_ts else datetime.now(timezone.utc)
        except Exception:  # noqa: BLE001
            now_dt = datetime.now(timezone.utc)
        try:
            fsrs.review(cid, rating, now=now_dt)
            applied.append({"card_id": cid, "action": "card_reviewed", "rating": rating})
        except Exception:  # noqa: BLE001
            pass
    return applied


def _merge_learn_rules(incoming_rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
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
        rid = str(r.get("id") or f"r_mob_{_sha256_text(txt)[:8]}")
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


def _merge_chat_sessions(incoming_sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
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
        cur_s = db.q1("SELECT id, updated FROM sessions WHERE id=?", (sid,))
        if not cur_s:
            try:
                db.insert("sessions", {
                    "id": sid,
                    "title": s_title,
                    "mode": s_mode,
                    "topic": str(s.get("topic") or "")[:120],
                    "summary": str(s.get("summary") or "")[:1500],
                    "created": s_created,
                    "updated": s_updated,
                    "archived": 0,
                    "pinned": 1 if s.get("pinned") else 0,
                    "ended": 0,
                })
                applied.append({"session_id": sid, "action": "session_created"})
            except Exception:  # noqa: BLE001
                continue
        elif s_updated > str(cur_s.get("updated") or ""):
            db.exec("UPDATE sessions SET title=?, updated=? WHERE id=?", (s_title, s_updated, sid))

        msg_added = 0
        for idx, m in enumerate(s.get("messages") or []):
            if not isinstance(m, dict):
                continue
            role = str(m.get("role") or "")
            content = str(m.get("content") or "")
            if role not in ("user", "assistant") or not content.strip():
                continue
            mid = str(m.get("id") or f"{sid}_m_{idx}_{_sha256_text(content)[:8]}")
            if db.q1("SELECT id FROM messages WHERE id=?", (mid,)):
                continue
            try:
                db.insert("messages", {
                    "id": mid,
                    "session_id": sid,
                    "role": role,
                    "content": content[:24000],
                    "created": str(m.get("created") or s_updated),
                    "hidden": 0,
                })
                msg_added += 1
            except Exception:  # noqa: BLE001
                pass
        if msg_added > 0:
            applied.append({"session_id": sid, "action": "messages_merged", "count": msg_added})
    return applied


def _merge_user_preferences(incoming_prefs: dict[str, Any] | None) -> list[dict[str, Any]]:
    """安全合并来自移动端/云端的学段、专业、称呼、每日学习时长等个人档案设置（绝不覆写隐私/密钥字段）。"""
    if not isinstance(incoming_prefs, dict) or not incoming_prefs:
        return []
    cur = db.get_setting("user_preferences", {})
    if not isinstance(cur, dict):
        cur = {}
    cur = dict(cur)
    applied: list[dict[str, Any]] = []

    inc_prof = incoming_prefs.get("profile")
    if isinstance(inc_prof, dict) and inc_prof:
        cur_prof = dict(cur.get("profile") or {}) if isinstance(cur.get("profile"), dict) else {}
        inc_ts = float(incoming_prefs.get("profile_updated_at") or inc_prof.get("updated_at") or 0)
        cur_ts = float(cur.get("profile_updated_at") or cur_prof.get("updated_at") or 0)
        # 仅当客户端显式较新，或本机对应字段为空时合并
        prof_changed = False
        for k in ("display_name", "tutor_name", "stage", "grade", "major", "learning_tracks", "bio", "daily_minutes", "onboarded", "language"):
            v = inc_prof.get(k)
            if v is None or v == "" or v == []:
                continue
            if (not cur_prof.get(k)) or (inc_ts > 0 and inc_ts > cur_ts):
                if cur_prof.get(k) != v:
                    cur_prof[k] = v
                    prof_changed = True
        if prof_changed:
            cur["profile"] = cur_prof
            cur["profile_updated_at"] = max(inc_ts, cur_ts) or int(datetime.now(timezone.utc).timestamp() * 1000)
            db.set_setting("user_preferences", cur)
            # 同步更新 learner_profile 表，保持两处档案一致
            lp_patch: dict[str, Any] = {}
            for uk, lk in (("display_name", "name"), ("stage", "stage"), ("grade", "grade"), ("major", "major"), ("learning_tracks", "learning_tracks"), ("daily_minutes", "daily_minutes")):
                if cur_prof.get(uk):
                    lp_patch[lk] = cur_prof[uk]
            if lp_patch:
                try:
                    learner.update_profile(lp_patch)
                except Exception:  # noqa: BLE001
                    pass
            applied.append({"action": "user_preferences_merged"})

    inc_ap = incoming_prefs.get("appearance")
    if isinstance(inc_ap, dict) and inc_ap:
        cur_ap = dict(cur.get("appearance") or {}) if isinstance(cur.get("appearance"), dict) else {}
        inc_ap_ts = float(incoming_prefs.get("appearance_updated_at") or 0)
        cur_ap_ts = float(cur.get("appearance_updated_at") or 0)
        ap_changed = False
        for k in ("theme", "ui_skin", "palette", "custom_accent", "guide_style", "button_style", "canvas_motif", "motion", "font_body", "density", "language"):
            v = inc_ap.get(k)
            if v is None or v == "":
                continue
            if (cur_ap.get(k) in (None, "")) or (inc_ap_ts > 0 and inc_ap_ts > cur_ap_ts):
                if cur_ap.get(k) != v:
                    cur_ap[k] = v
                    ap_changed = True
        if ap_changed:
            cur["appearance"] = cur_ap
            cur["appearance_updated_at"] = max(inc_ap_ts, cur_ap_ts) or int(datetime.now(timezone.utc).timestamp() * 1000)
            db.set_setting("user_preferences", cur)
            applied.append({"action": "appearance_merged"})
    return applied


def _merge_goals_list(incoming_goals: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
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
            pass
    return applied


def _merge_plan_completions(completions: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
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
            pass
    return applied


async def _merge_full_bundle_into_db(
    incoming: dict[str, Any],
    *,
    for_local_backup: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """将来自云数据库或快照包的完整学习数据合并入本地 SQLite 与笔记库。"""
    private_vault = net_guard.get_privacy_flags()["private_vault"]
    in_notes = incoming.get("notes") or []
    note_items = [
        {
            "path": n.get("path"),
            "content": n.get("content") or n.get("body") or "",
            "base_hash": "",
            "updated_at": n.get("updated") or "",
        }
        for n in in_notes
        if isinstance(n, dict) and n.get("path")
    ]
    applied, conflicts = _merge_notes_into_store(note_items)
    if incoming.get("deleted_notes"):
        applied.extend(_merge_deleted_notes_into_store(incoming.get("deleted_notes") or []))
    if incoming.get("card_reviews"):
        applied.extend(_merge_card_reviews(incoming.get("card_reviews") or []))
    if incoming.get("learn_rules"):
        applied.extend(_merge_learn_rules(incoming.get("learn_rules") or []))
    if incoming.get("chat_sessions"):
        applied.extend(_merge_chat_sessions(incoming.get("chat_sessions") or []))
    if incoming.get("user_preferences"):
        applied.extend(_merge_user_preferences(incoming.get("user_preferences")))
    if incoming.get("plan_completions"):
        applied.extend(_merge_plan_completions(incoming.get("plan_completions")))

    # 合并结构化记忆条目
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
                pass

    # 合并知识库与文档（优先按导入快照中的 KB 元数据恢复 allow_cloud / contextual / chunk_size）
    existing_kbs = {k["name"]: k for k in kb_mod.list_kbs()}
    incoming_kbs = [k for k in (incoming.get("kbs") or []) if isinstance(k, dict) and str(k.get("name") or "").strip()]
    kb_meta_by_name = {str(k["name"]).strip(): k for k in incoming_kbs}
    kb_meta_by_id = {str(k["id"]): k for k in incoming_kbs if k.get("id")}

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
            pass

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
                pass

    # 合并音视频课程元数据、字幕、章节、笔记与课件截帧
    media_in = incoming.get("media_lessons") or []
    if media_in:
        try:
            for ml in media_in:
                if not isinstance(ml, dict) or not ml.get("id"):
                    continue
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
                    "created": str(ml.get("created") or now_m),
                    "updated": str(ml.get("updated") or now_m),
                }, replace=True)
        except Exception:  # noqa: BLE001
            pass

    # 合并学习模块数据（画像、目标、题集、题目、错题本、FSRS 复习卡）
    learn_in = incoming.get("learn")
    if isinstance(learn_in, dict):
        try:
            prof = learn_in.get("profile")
            if isinstance(prof, dict) and prof:
                learner.update_profile(prof)
        except Exception:  # noqa: BLE001
            pass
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
                    pass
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
                    pass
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
                    pass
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
                    pass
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
                    pass

    # 自动同步到知识脉络
    try:
        from ..graph.auto_link import sync_vault_and_kb_to_graph
        await sync_vault_and_kb_to_graph()
    except Exception:  # noqa: BLE001
        pass

    return applied, conflicts


# ================================================================== 1. 状态与概览 + 局域网自动发现与直连同步
@router.get("/ping")
@router.get("/lan-info")
def sync_lan_ping(request: Request) -> dict[str, Any]:
    """轻量局域网/mDNS 自动发现探针（严格不含任何密钥、Token、敏感配置或明文内网 IP）。"""
    port = request.url.port or 8765
    friendly_name = sync_crypto.sanitize_friendly_device_name()
    mdns_host = sync_crypto.make_mdns_hostname(friendly_name)
    mdns_url = f"http://{mdns_host}:{port}"
    host_ident = sync_crypto.get_or_create_host_identity()
    return {
        "ok": True,
        "app": "knowweave",
        "version": "2.9",
        "server_name": friendly_name,
        "host_device_id": host_ident["host_device_id"],
        "pairing_ready": True,
        "pairing_public_key": host_ident["public_key"],
        "pairing_key_fingerprint": host_ident["key_fingerprint"],
        "relay_protocol_version": sync_crypto.RELAY_PROTOCOL_VERSION,
        "aead_cipher": sync_crypto.AEAD_CIPHER,
        "mdns_service": mdns_discovery.MDNS_SERVICE_TYPE,
        "mdns_host": mdns_host,
        "mdns_url": mdns_url,
        "recommended_url": mdns_url,
        "port": port,
        "counts": _collect_counts(),
        "server_time": db.now(),
    }


@router.get("/mdns/peers")
def list_mdns_peers(request: Request) -> dict[str, Any]:
    """返回同 Wi-Fi mDNS 自动发现到的知络设备列表（仅展示友好设备名与 .local 主机名，零明文内网 IP）。"""
    port = request.url.port or 8765
    return {
        "mdns": mdns_discovery.get_mdns_status(port=port),
        "peers": mdns_discovery.list_discovered_peers(),
    }


def _list_recent_devices() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    # 1) 优先读取支持多设备独立标识与撤销的 sync_devices 表
    for r in db.q("SELECT device_id, device_name, role, created, last_seen, revoked FROM sync_devices WHERE revoked=0 ORDER BY last_seen DESC LIMIT 20"):
        did = str(r["device_id"])
        seen.add(did)
        out.append({
            "id": did,
            "device_id": did,
            "device_name": str(r.get("device_name") or "知络手机端"),
            "role": str(r.get("role") or "手机端"),
            "created": str(r.get("created") or ""),
            "last_seen": str(r.get("last_seen") or ""),
            "state": "paired",
            "has_token": True,
        })
    # 2) 兼容历史旧版 sync_recent_devices 记录
    raw = db.get_setting("sync_recent_devices", [])
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = str(item.get("device_name") or item.get("name") or "知络手机端").strip()[:48]
            dev_id = str(item.get("device_id") or item.get("id") or _sha256_text(name)[:8])
            if dev_id in seen:
                continue
            seen.add(dev_id)
            out.append({
                "id": dev_id,
                "device_id": dev_id,
                "device_name": name,
                "role": str(item.get("role") or "手机端")[:16],
                "last_seen": str(item.get("last_seen") or item.get("synced_at") or ""),
                "state": str(item.get("state") or "paired"),
                "has_token": False,
            })
    return out[:20]


def _record_peer_device(
    device_name: str,
    role: str = "手机端",
    state: str = "paired",
    device_id: str | None = None,
) -> dict[str, Any]:
    name = (device_name or "知络手机端").strip()[:48]
    dev_id = re.sub(r"[^A-Za-z0-9_.:-]", "", (device_id or "").strip())[:48] or _sha256_text(f"{role}:{name}")[:8]
    now = db.now()
    entry = {
        "id": dev_id,
        "device_id": dev_id,
        "device_name": name,
        "role": role[:16],
        "last_seen": now,
        "state": state,
    }
    raw = db.get_setting("sync_recent_devices", [])
    existing = [d for d in (raw if isinstance(raw, list) else []) if isinstance(d, dict) and str(d.get("device_id") or d.get("id") or "") != dev_id]
    updated = [entry, *existing][:20]
    db.set_setting("sync_recent_devices", updated)
    db.set_setting("last_paired_device", {"id": dev_id, "name": name, "paired_at": now})
    return entry


@router.get("/devices")
def list_sync_devices(request: Request) -> dict[str, Any]:
    if not _is_loopback(request):
        raise HTTPException(403, "仅允许本机管理已配对设备")
    return {"devices": _list_recent_devices()}


@router.post("/devices/{device_id}/revoke")
def revoke_sync_device(device_id: str, request: Request) -> dict[str, Any]:
    """撤销指定手机/平板的持久化同步令牌与 AEAD 会话密钥，不影响其他已配对设备。"""
    if not _is_loopback(request):
        raise HTTPException(403, "仅允许本机撤销设备授权")
    did = (device_id or "").strip()
    if not did:
        raise HTTPException(400, "缺少设备标识")
    db.exec("UPDATE sync_devices SET revoked=1 WHERE device_id=?", (did,))
    sync_crypto.revoke_peer_session(did)
    raw = db.get_setting("sync_recent_devices", [])
    if isinstance(raw, list):
        kept = [d for d in raw if isinstance(d, dict) and str(d.get("device_id") or d.get("id") or "") != did]
        db.set_setting("sync_recent_devices", kept)
    return {"ok": True, "device_id": did, "devices": _list_recent_devices()}


def _build_pair_uri(mdns_host: str, port: int, pin: str, host_pub: str, host_did: str, friendly_name: str) -> str:
    short_name = friendly_name[:12]
    base = (
        f"knowweave://pair?u={mdns_host}:{port}&pin={pin}"
        f"&pk={host_pub}&did={host_did}&v=1"
    )
    encoded_name = quote(short_name, safe="-_.")
    candidate = f"{base}&n={encoded_name}" if encoded_name else base
    if len(candidate.encode("utf-8")) > 250:
        return base
    return candidate


@router.get("/info")
def sync_info(request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    port = request.url.port or 8765
    is_local = _is_loopback(request)
    pin = _get_or_create_pin() if is_local else ""
    friendly_name = sync_crypto.sanitize_friendly_device_name()
    mdns_host = sync_crypto.make_mdns_hostname(friendly_name)
    mdns_url = f"http://{mdns_host}:{port}"
    host_ident = sync_crypto.get_or_create_host_identity()
    acc = _account_from_token(_extract_bearer(authorization))
    db_cfg = db.get_setting("sync_db_config", {}) or {}
    acc_cnt = db.q1("SELECT COUNT(*) AS n FROM sync_accounts")
    aead_ids = sync_crypto.list_active_aead_device_ids()
    recent_devices = [
        {**d, "aead_paired": bool(d.get("device_id") in aead_ids)}
        for d in _list_recent_devices()
    ]
    pair_uri = (
        _build_pair_uri(mdns_host, port, pin, host_ident["public_key"], host_ident["host_device_id"], friendly_name)
        if is_local
        else ""
    )

    return {
        "server_name": friendly_name,
        "host_device_id": host_ident["host_device_id"],
        "pairing_ready": True,
        "pairing_public_key": host_ident["public_key"],
        "pairing_key_fingerprint": host_ident["key_fingerprint"],
        "relay_protocol_version": sync_crypto.RELAY_PROTOCOL_VERSION,
        "aead_cipher": sync_crypto.AEAD_CIPHER,
        "port": port,
        "mdns": mdns_discovery.get_mdns_status(port=port),
        "mdns_host": mdns_host,
        "mdns_url": mdns_url,
        "lan_ips": [],
        "lan_urls": [mdns_url],
        "primary_url": mdns_url,
        "recommended_url": mdns_url,
        "pin": pin,
        "pin_redacted": not is_local,
        "pin_expires_at": _get_pin_exp_iso() if is_local else "",
        "pin_ttl_sec": PAIR_PIN_TTL_SEC,
        "pin_required": bool(db.get_setting("sync_require_pin", True)),
        "pair_uri": pair_uri,
        "counts": _collect_counts(),
        "recent_devices": recent_devices,
        "account": {"username": acc["username"], "account_id": acc["id"]} if acc else None,
        "registered_accounts": int(acc_cnt["n"]) if acc_cnt else 0,
        "db_sync": {
            "configured": bool(db_cfg.get("endpoint_url")),
            "provider": db_cfg.get("provider") or "supabase",
            "namespace": db_cfg.get("namespace") or "default",
            "encrypt_envelope": bool(db_cfg.get("encrypt_envelope", False)),
            "last_db_sync_at": db.get_setting("last_db_sync_at") or None,
        },
        "last_sync_at": db.get_setting("last_mobile_sync_at") or None,
    }


# ================================================================== 2. 学习账号注册 / 登录 / 数据库双向同步
class AccountAuthIn(BaseModel):
    username: str
    password: str
    device_name: str = "KnowWeave 客户端"


def _paired_device_from_headers(device_token: str | None, authorization: str | None = None) -> dict[str, Any] | None:
    """仅接受未撤销的有效持久配对设备令牌（X-Device-Token 或 Bearer kwdev_...）。"""
    dtok = (device_token or "").strip()
    if dtok:
        return _device_from_token(dtok)
    bearer = _extract_bearer(authorization)
    if bearer and bearer.startswith("kwdev_"):
        return _device_from_token(bearer)
    return None


@router.post("/account/register")
def register_account(
    body: AccountAuthIn,
    request: Request,
    x_device_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    if not _is_loopback(request):
        if not _paired_device_from_headers(x_device_token, authorization):
            raise HTTPException(403, "仅允许本机或已配对授权设备注册学习账号")
    uname = body.username.strip()
    pwd = body.password
    if len(uname) < 2 or len(uname) > 48:
        raise HTTPException(400, "账号名称长度需在 2 ~ 48 个字符之间")
    if len(pwd) < 6:
        raise HTTPException(400, "登录密码至少需要 6 位字符")
    if db.q1("SELECT id FROM sync_accounts WHERE lower(username)=lower(?)", (uname,)):
        raise HTTPException(400, "该学习账号已存在，请直接登录")

    aid = db.new_id()
    salt_hex = secrets.token_bytes(16).hex()
    pwd_hash = _hash_password(pwd, salt_hex)
    now = db.now()
    db.insert("sync_accounts", {
        "id": aid,
        "username": uname,
        "pwd_salt": salt_hex,
        "pwd_hash": pwd_hash,
        "created": now,
        "updated": now,
    })

    raw_token = secrets.token_urlsafe(32)
    db.insert("sync_tokens", {
        "token_hash": _hash_token(raw_token),
        "account_id": aid,
        "device_name": (body.device_name or "客户端")[:48],
        "created": now,
    })

    bundle = _build_sync_bundle()
    db.insert("sync_snapshots", {
        "account_id": aid,
        "revision": 1,
        "bundle_json": json.dumps(bundle, ensure_ascii=False),
        "updated": now,
    }, replace=True)

    return {
        "ok": True,
        "account_id": aid,
        "username": uname,
        "sync_token": raw_token,
        "revision": 1,
        "updated": now,
    }


@router.post("/account/login")
def login_account(body: AccountAuthIn) -> dict[str, Any]:
    uname = body.username.strip()
    row = db.q1("SELECT * FROM sync_accounts WHERE lower(username)=lower(?)", (uname,))
    if not row:
        raise HTTPException(401, "学习账号不存在或密码错误")
    calc_hash = _hash_password(body.password, row["pwd_salt"])
    if not hmac.compare_digest(calc_hash, row["pwd_hash"]):
        raise HTTPException(401, "学习账号不存在或密码错误")

    now = db.now()
    raw_token = secrets.token_urlsafe(32)
    db.insert("sync_tokens", {
        "token_hash": _hash_token(raw_token),
        "account_id": row["id"],
        "device_name": (body.device_name or "客户端")[:48],
        "created": now,
    })
    snap = db.q1("SELECT revision, updated FROM sync_snapshots WHERE account_id=?", (row["id"],))
    return {
        "ok": True,
        "account_id": row["id"],
        "username": row["username"],
        "sync_token": raw_token,
        "revision": int(snap["revision"]) if snap else 0,
        "updated": snap["updated"] if snap else now,
    }


@router.get("/account/me")
def account_me(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    acc = _account_from_token(_extract_bearer(authorization))
    if not acc:
        return {"logged_in": False}
    snap = db.q1("SELECT revision, updated FROM sync_snapshots WHERE account_id=?", (acc["id"],))
    return {
        "logged_in": True,
        "account_id": acc["id"],
        "username": acc["username"],
        "revision": int(snap["revision"]) if snap else 0,
        "updated": snap["updated"] if snap else acc["updated"],
    }


class PushNoteItem(BaseModel):
    path: str
    content: str
    base_hash: str = ""
    updated_at: str = ""


class AccountSyncIn(BaseModel):
    device_name: str = "KnowWeave 客户端"
    notes: list[PushNoteItem] = Field(default_factory=list)
    bundle: dict[str, Any] | None = None


@router.post("/account/sync")
async def account_sync(body: AccountSyncIn, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """基于学习账号的数据库双向合并同步（推送本端修改 + 合并账号快照 + 拉取最新全量包）。"""
    acc = _account_from_token(_extract_bearer(authorization))
    if not acc:
        raise HTTPException(401, "请先登录学习账号后再执行同步")

    applied: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []

    # 1. 若账号此前有云快照，先确保合并进服务端存储
    snap = db.q1("SELECT revision, bundle_json FROM sync_snapshots WHERE account_id=?", (acc["id"],))
    cur_rev = int(snap["revision"]) if snap else 0
    if snap and snap.get("bundle_json"):
        try:
            prev_bundle = json.loads(snap["bundle_json"])
            await _merge_full_bundle_into_db(prev_bundle)
        except Exception:  # noqa: BLE001
            pass

    # 2. 合并客户端本次推送的笔记或数据包
    if body.bundle and isinstance(body.bundle, dict):
        a2, c2 = await _merge_full_bundle_into_db(body.bundle)
        applied.extend(a2)
        conflicts.extend(c2)
    if body.notes:
        a3, c3 = _merge_notes_into_store([n.model_dump() for n in body.notes])
        applied.extend(a3)
        conflicts.extend(c3)
        try:
            from ..graph.auto_link import sync_vault_and_kb_to_graph
            await sync_vault_and_kb_to_graph()
        except Exception:  # noqa: BLE001
            pass

    # 3. 生成合并后的最新完整学习数据包，回写到账号数据库快照表
    merged_bundle = _build_sync_bundle()
    now = db.now()
    next_rev = cur_rev + 1
    db.insert("sync_snapshots", {
        "account_id": acc["id"],
        "revision": next_rev,
        "bundle_json": json.dumps(merged_bundle, ensure_ascii=False),
        "updated": now,
    }, replace=True)
    db.set_setting("last_mobile_sync_at", now)

    return {
        "ok": True,
        "username": acc["username"],
        "revision": next_rev,
        "server_time": now,
        "applied": applied,
        "conflicts": conflicts,
        "bundle": merged_bundle,
    }


# ================================================================== 3. 外部云数据库直连同步 (Supabase / Turso / WebDAV / REST KV)
class DbSyncConfigIn(BaseModel):
    provider: str = "supabase"  # supabase | turso | webdav | rest_kv
    endpoint_url: str = ""
    namespace: str = "default"
    table_name: str = "knowweave_sync"
    username: str = ""
    secret: str | None = None
    encrypt_envelope: bool = False
    e2e_passphrase: str | None = None


@router.get("/db-config")
def get_db_sync_config() -> dict[str, Any]:
    saved = db.get_setting("sync_db_config", {}) or {}
    return {
        "provider": saved.get("provider") or "supabase",
        "endpoint_url": saved.get("endpoint_url") or "",
        "namespace": saved.get("namespace") or "default",
        "table_name": saved.get("table_name") or "knowweave_sync",
        "username": saved.get("username") or "",
        "has_secret": bool(registry.get_api_key("setting:sync_db_secret")),
        "encrypt_envelope": bool(saved.get("encrypt_envelope", False)),
        "has_e2e_passphrase": bool(registry.get_api_key("setting:sync_db_e2e_passphrase")),
        "last_db_sync_at": db.get_setting("last_db_sync_at") or None,
    }


_SAFE_SQL_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


def _safe_sync_table_name(raw: str | None) -> str:
    tbl = (raw or "knowweave_sync").strip() or "knowweave_sync"
    if not _SAFE_SQL_IDENT_RE.match(tbl):
        raise ValueError("远程同步表名仅允许字母、数字与下划线，且不能以数字开头")
    return tbl


def _validate_remote_sync_url(raw_url: str, provider: str) -> str:
    """校验外部云数据库地址，执行 Fail-Closed SSRF 拦截（含 DNS 解析失败与重定向校验，仅在显式开启局域网放行时允许私网）。"""
    from urllib.parse import urlsplit
    u = (raw_url or "").strip().rstrip("/")
    if not u:
        return ""
    norm_u = u.replace("libsql://", "https://", 1) if (provider == "turso" and u.lower().startswith("libsql://")) else u
    sp = urlsplit(norm_u)
    if sp.scheme not in ("http", "https") or not sp.hostname:
        raise HTTPException(400, "外部数据库地址必须为有效的 http(s):// 或 libsql:// 地址")
    flags = net_guard.get_privacy_flags()
    allow_lan = flags["allow_lan_webdav"]
    ok, err = net_guard.validate_outbound_url(norm_u, allow_lan=allow_lan, resolve_dns=True)
    if not ok:
        raise HTTPException(400, err)
    return u


@router.put("/db-config")
def save_db_sync_config(body: DbSyncConfigIn) -> dict[str, Any]:
    if body.provider not in ("supabase", "turso", "webdav", "rest_kv"):
        raise HTTPException(400, "不支持的数据库类型")
    try:
        tbl = _safe_sync_table_name(body.table_name)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    clean_url = _validate_remote_sync_url(body.endpoint_url, body.provider)
    cfg = {
        "provider": body.provider,
        "endpoint_url": clean_url,
        "namespace": (body.namespace.strip() or "default")[:64],
        "table_name": tbl,
        "username": body.username.strip()[:120],
        "encrypt_envelope": bool(body.encrypt_envelope),
    }
    if body.e2e_passphrase is not None and body.e2e_passphrase.strip():
        if len(body.e2e_passphrase.strip()) < 6:
            raise HTTPException(400, "端到端加密口令至少需要 6 位字符")
        registry.set_api_key("setting:sync_db_e2e_passphrase", body.e2e_passphrase.strip())
    db.set_setting("sync_db_config", cfg)
    if body.secret is not None and body.secret.strip():
        registry.set_api_key("setting:sync_db_secret", body.secret.strip())
    return get_db_sync_config()


class DbSyncRunIn(BaseModel):
    direction: str = "both"  # both | push | pull


def _wrap_cloud_payload_if_encrypted(cfg: dict[str, Any], bundle: dict[str, Any]) -> dict[str, Any]:
    if not cfg.get("encrypt_envelope"):
        return bundle
    ns = str(cfg.get("namespace") or "default")
    passphrase = registry.get_api_key("setting:sync_db_e2e_passphrase") or ""
    if not passphrase:
        raise HTTPException(400, "已启用云端 AEAD 端到端加密信封，请先设置至少 6 位的端到端加密口令")
    key = sync_crypto.derive_passphrase_key(passphrase, ns)
    host_ident = sync_crypto.get_or_create_host_identity()
    next_seq = int(db.get_setting("sync_db_envelope_seq", 0) or 0) + 1
    db.set_setting("sync_db_envelope_seq", next_seq)
    return sync_crypto.seal_envelope(
        {"bundle": bundle},
        session_key=key,
        sender_device_id=host_ident["host_device_id"],
        target_device_id=f"cloud:{ns}",
        seq=next_seq,
    )


def _unwrap_cloud_payload_if_encrypted(cfg: dict[str, Any], obj: Any) -> dict[str, Any] | None:
    if obj is None or not isinstance(obj, dict):
        if cfg.get("encrypt_envelope"):
            raise HTTPException(403, "已启用云端 AEAD 端到端加密信封，远端返回了无效的未加密载荷")
        return None
    hdr = obj.get("header")
    is_env = isinstance(hdr, dict) and hdr.get("protocol_version") == sync_crypto.RELAY_PROTOCOL_VERSION
    if not is_env:
        if cfg.get("encrypt_envelope"):
            raise HTTPException(403, "已启用云端 AEAD 端到端加密信封，已拒绝未加密或协议头被篡改的远端载荷")
        return obj
    ns = str(cfg.get("namespace") or "default")
    passphrase = registry.get_api_key("setting:sync_db_e2e_passphrase") or ""
    if not passphrase:
        raise HTTPException(403, "远端云同步包已启用端到端 AEAD 加密，请先填写端到端加密口令")
    key = sync_crypto.derive_passphrase_key(passphrase, ns)
    seq_map = db.get_setting("sync_db_last_rx_seq_by_ns", {})
    if not isinstance(seq_map, dict):
        seq_map = {}
    last_seen_seq = int(seq_map.get(ns) or 0)
    min_allowed_seq = max(1, last_seen_seq)
    try:
        opened = sync_crypto.open_envelope(
            obj,
            session_key=key,
            expected_target_device_id=f"cloud:{ns}",
            min_seq=min_allowed_seq,
            enforce_ttl=False,
        )
    except sync_crypto.EnvelopeVerificationError as exc:
        raise HTTPException(403, f"云端加密信封验签失败：{exc}") from None
    accepted_seq = int(hdr["seq"])
    if accepted_seq > last_seen_seq:
        seq_map[ns] = accepted_seq
        db.set_setting("sync_db_last_rx_seq_by_ns", seq_map)
    inner_bundle = opened.get("bundle")
    return inner_bundle if isinstance(inner_bundle, dict) else opened


async def _remote_db_pull(cfg: dict[str, Any], secret: str) -> dict[str, Any] | None:
    flags = net_guard.get_privacy_flags()
    if flags["airgapped"]:
        raise HTTPException(503, "已开启纯断网模式，已拦截外部云端同步请求")
    allow_lan = flags["allow_lan_webdav"]
    prov = cfg.get("provider") or "supabase"
    url = _validate_remote_sync_url(cfg.get("endpoint_url") or "", prov)
    ns = cfg.get("namespace") or "default"
    tbl = _safe_sync_table_name(cfg.get("table_name"))

    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as cli:
            if prov == "supabase":
                headers = {"apikey": secret, "Authorization": f"Bearer {secret}"} if secret else {}
                r = await net_guard.safe_request(
                    cli, "GET", f"{url}/rest/v1/{tbl}",
                    allow_lan=allow_lan,
                    params={"id": f"eq.{ns}", "select": "bundle_json"},
                    headers=headers,
                )
                if r.status_code >= 400:
                    raise HTTPException(502, f"Supabase 数据库读取失败 (HTTP {r.status_code})")
                rows = r.json()
                if rows and isinstance(rows, list) and rows[0].get("bundle_json"):
                    raw = rows[0]["bundle_json"]
                    parsed = json.loads(raw) if isinstance(raw, str) else raw
                    return _unwrap_cloud_payload_if_encrypted(cfg, parsed)
                return None

            if prov == "turso":
                http_url = url.replace("libsql://", "https://")
                headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"} if secret else {"Content-Type": "application/json"}
                payload = {
                    "requests": [
                        {"type": "execute", "stmt": {"sql": f"CREATE TABLE IF NOT EXISTS {tbl} (id TEXT PRIMARY KEY, bundle_json TEXT, updated_at TEXT)"}},
                        {"type": "execute", "stmt": {"sql": f"SELECT bundle_json FROM {tbl} WHERE id = ?", "args": [{"type": "text", "value": ns}]}},
                        {"type": "close"},
                    ]
                }
                r = await net_guard.safe_request(cli, "POST", f"{http_url}/v2/pipeline", allow_lan=allow_lan, headers=headers, json=payload)
                if r.status_code >= 400:
                    raise HTTPException(502, f"Turso LibSQL 数据库读取失败 (HTTP {r.status_code})")
                res = r.json()
                rows = (((res.get("results") or [{}])[1].get("response") or {}).get("result") or {}).get("rows") or []
                if rows and rows[0] and rows[0][0].get("value"):
                    return _unwrap_cloud_payload_if_encrypted(cfg, json.loads(rows[0][0]["value"]))
                return None

            if prov == "webdav":
                auth = (cfg.get("username") or "", secret) if (cfg.get("username") or secret) else None
                r = await net_guard.safe_request(cli, "GET", f"{url}/{ns}.kwdb.json", allow_lan=allow_lan, auth=auth)
                if r.status_code == 404:
                    return None
                if r.status_code >= 400:
                    raise HTTPException(502, f"WebDAV 读取失败 (HTTP {r.status_code})")
                return _unwrap_cloud_payload_if_encrypted(cfg, r.json())

            # rest_kv
            headers = {"Authorization": f"Bearer {secret}"} if secret else {}
            r = await net_guard.safe_request(cli, "GET", f"{url}/{ns}", allow_lan=allow_lan, headers=headers)
            if r.status_code == 404:
                return None
            if r.status_code >= 400:
                raise HTTPException(502, f"远程 REST 数据库读取失败 (HTTP {r.status_code})")
            data = r.json()
            if isinstance(data, dict) and isinstance(data.get("result"), str):
                return _unwrap_cloud_payload_if_encrypted(cfg, json.loads(data["result"]))
            raw_obj = data.get("bundle") if isinstance(data, dict) and "bundle" in data else data
            return _unwrap_cloud_payload_if_encrypted(cfg, raw_obj)
    except net_guard.AirgappedBlockedError as e:
        raise HTTPException(503, str(e)) from None
    except net_guard.UnsafeOutboundUrlError as e:
        raise HTTPException(400, f"重定向或目标地址被安全策略拦截：{e}") from None


async def _remote_db_push(cfg: dict[str, Any], secret: str, bundle: dict[str, Any]) -> None:
    flags = net_guard.get_privacy_flags()
    if flags["airgapped"]:
        raise HTTPException(503, "已开启纯断网模式，已拦截外部云端同步请求")
    allow_lan = flags["allow_lan_webdav"]
    prov = cfg.get("provider") or "supabase"
    url = _validate_remote_sync_url(cfg.get("endpoint_url") or "", prov)
    ns = cfg.get("namespace") or "default"
    tbl = _safe_sync_table_name(cfg.get("table_name"))
    now = db.now()
    wire_obj = _wrap_cloud_payload_if_encrypted(cfg, bundle)
    bundle_str = json.dumps(wire_obj, ensure_ascii=False)

    try:
        async with httpx.AsyncClient(timeout=25.0, follow_redirects=False) as cli:
            if prov == "supabase":
                headers = {
                    "Content-Type": "application/json",
                    "Prefer": "resolution=merge-duplicates",
                    **({"apikey": secret, "Authorization": f"Bearer {secret}"} if secret else {}),
                }
                r = await net_guard.safe_request(
                    cli,
                    "POST",
                    f"{url}/rest/v1/{tbl}",
                    allow_lan=allow_lan,
                    headers=headers,
                    json={"id": ns, "bundle_json": wire_obj, "updated_at": now},
                )
                if r.status_code >= 400:
                    raise HTTPException(502, f"Supabase 数据库写入失败 (HTTP {r.status_code})")
                return

            if prov == "turso":
                http_url = url.replace("libsql://", "https://")
                headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"} if secret else {"Content-Type": "application/json"}
                payload = {
                    "requests": [
                        {"type": "execute", "stmt": {"sql": f"CREATE TABLE IF NOT EXISTS {tbl} (id TEXT PRIMARY KEY, bundle_json TEXT, updated_at TEXT)"}},
                        {
                            "type": "execute",
                            "stmt": {
                                "sql": f"INSERT OR REPLACE INTO {tbl} (id, bundle_json, updated_at) VALUES (?, ?, ?)",
                                "args": [
                                    {"type": "text", "value": ns},
                                    {"type": "text", "value": bundle_str},
                                    {"type": "text", "value": now},
                                ],
                            },
                        },
                        {"type": "close"},
                    ]
                }
                r = await net_guard.safe_request(cli, "POST", f"{http_url}/v2/pipeline", allow_lan=allow_lan, headers=headers, json=payload)
                if r.status_code >= 400:
                    raise HTTPException(502, f"Turso LibSQL 数据库写入失败 (HTTP {r.status_code})")
                return

            if prov == "webdav":
                auth = (cfg.get("username") or "", secret) if (cfg.get("username") or secret) else None
                r = await net_guard.safe_request(
                    cli,
                    "PUT",
                    f"{url}/{ns}.kwdb.json",
                    allow_lan=allow_lan,
                    content=bundle_str.encode("utf-8"),
                    headers={"Content-Type": "application/json; charset=utf-8"},
                    auth=auth,
                )
                if r.status_code >= 400:
                    raise HTTPException(502, f"WebDAV 写入失败 (HTTP {r.status_code})")
                return

            headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {secret}"} if secret else {})}
            r = await net_guard.safe_request(
                cli,
                "PUT",
                f"{url}/{ns}",
                allow_lan=allow_lan,
                headers=headers,
                content=bundle_str.encode("utf-8"),
            )
            if r.status_code >= 400:
                raise HTTPException(502, f"远程 REST 数据库写入失败 (HTTP {r.status_code})")
    except net_guard.AirgappedBlockedError as e:
        raise HTTPException(503, str(e)) from None
    except net_guard.UnsafeOutboundUrlError as e:
        raise HTTPException(400, f"重定向或目标地址被安全策略拦截：{e}") from None


@router.post("/db-sync")
async def run_db_sync(body: DbSyncRunIn) -> dict[str, Any]:
    if net_guard.get_privacy_flags()["airgapped"]:
        raise HTTPException(503, "已开启纯断网模式，已拦截外部云端同步请求")
    cfg = db.get_setting("sync_db_config", {}) or {}
    if not cfg.get("endpoint_url"):
        raise HTTPException(400, "尚未配置外部云数据库地址，请先填写并保存连接参数")
    secret = registry.get_api_key("setting:sync_db_secret") or ""

    applied: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []

    if body.direction in ("both", "pull"):
        remote_bundle = await _remote_db_pull(cfg, secret)
        if remote_bundle and isinstance(remote_bundle, dict):
            applied, conflicts = await _merge_full_bundle_into_db(remote_bundle)

    merged_bundle = _build_sync_bundle()
    if body.direction in ("both", "push"):
        await _remote_db_push(cfg, secret, merged_bundle)

    now = db.now()
    db.set_setting("last_db_sync_at", now)
    db.set_setting("last_mobile_sync_at", now)
    return {
        "ok": True,
        "provider": cfg.get("provider"),
        "namespace": cfg.get("namespace"),
        "synced_at": now,
        "applied": applied,
        "conflicts": conflicts,
        "bundle": merged_bundle,
    }


# ================================================================== 4. 便携数据库快照包导出与导入 (.kwdb.json)
@router.get("/export-db")
def export_db_snapshot() -> dict[str, Any]:
    bundle = _build_sync_bundle(for_local_backup=True)
    return {
        "format": "knowweave-db-snapshot-v2",
        "exported_at": db.now(),
        "_security_notice": "本数据库快照仅含学习笔记、知识库正文、记忆与题库，绝不含任何 API Key 或密码",
        "bundle": bundle,
    }


@router.post("/import-db")
async def import_db_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    bundle = payload.get("bundle") if isinstance(payload.get("bundle"), dict) else payload
    if not isinstance(bundle, dict):
        raise HTTPException(400, "无效的数据库快照包格式")
    # 恢复/导入前强制自动保存 _pre_restore 安全快照，支持一键回滚
    pre_snap = _save_pre_restore_snapshot("_pre_restore")
    applied, conflicts = await _merge_full_bundle_into_db(bundle, for_local_backup=True)
    merged = _build_sync_bundle(for_local_backup=True)
    now = db.now()
    db.set_setting("last_mobile_sync_at", now)
    return {
        "ok": True,
        "imported_at": now,
        "pre_restore_snapshot": pre_snap,
        "applied": applied,
        "conflicts": conflicts,
        "counts": _collect_counts(),
        "bundle": merged,
    }


@router.get("/pre-restore-snapshots")
def list_pre_restore_snapshots() -> list[dict[str, Any]]:
    rows = db.q(
        "SELECT id, label, counts_json, created FROM sync_pre_restore_snapshots ORDER BY created DESC LIMIT 10"
    )
    out = []
    for r in rows:
        try:
            cnts = json.loads(r.get("counts_json") or "{}")
        except Exception:  # noqa: BLE001
            cnts = {}
        out.append({"id": r["id"], "label": r["label"], "counts": cnts, "created": r["created"]})
    return out


@router.post("/restore-pre-snapshot/{snap_id}")
async def restore_pre_snapshot(snap_id: str) -> dict[str, Any]:
    row = db.q1("SELECT * FROM sync_pre_restore_snapshots WHERE id=?", (snap_id,))
    if not row:
        raise HTTPException(404, "未找到该恢复前安全快照")
    bundle = json.loads(row["bundle_json"])
    # 回滚自身前也留一份回滚前备份，防误操作
    _save_pre_restore_snapshot("_pre_rollback")
    applied, conflicts = await _merge_full_bundle_into_db(bundle, for_local_backup=True)
    merged = _build_sync_bundle(for_local_backup=True)
    return {
        "ok": True,
        "restored_from": snap_id,
        "applied": applied,
        "conflicts": conflicts,
        "counts": _collect_counts(),
        "bundle": merged,
    }


class ResolveConflictIn(BaseModel):
    path: str
    conflict_copy: str = ""
    strategy: str = "keep_both"  # keep_local | use_remote | keep_both | manual_merge
    local_content: str = ""
    remote_content: str = ""
    merged_content: str = ""


@router.post("/resolve-conflict")
def resolve_sync_conflict(body: ResolveConflictIn) -> dict[str, Any]:
    path = (body.path or "").strip()
    if not path:
        raise HTTPException(400, "缺少冲突文件路径")
    if _is_sync_private_note_path(path):
        raise HTTPException(403, "私密目录笔记禁止通过同步冲突接口修改")
    st = (body.strategy or "keep_both").strip()
    if st not in ("keep_local", "use_remote", "keep_both", "manual_merge"):
        raise HTTPException(400, "不支持的冲突解决策略")

    if st == "keep_local":
        if body.local_content:
            store.write_note(path, body.local_content, origin="conflict_resolve")
    elif st == "use_remote":
        target_txt = body.remote_content
        if not target_txt and body.conflict_copy:
            alt = store.read_note(body.conflict_copy)
            target_txt = (alt or {}).get("content") or ""
        if target_txt:
            store.write_note(path, target_txt, origin="conflict_resolve")
    elif st == "manual_merge":
        if not body.merged_content.strip():
            raise HTTPException(400, "手动合并内容不能为空")
        store.write_note(path, body.merged_content, origin="conflict_resolve")
    elif st == "keep_both":
        # 保留主文件并确保冲突副本存在
        if body.conflict_copy and body.remote_content and not store.read_note(body.conflict_copy):
            store.write_note(body.conflict_copy, body.remote_content, origin="sync_conflict")

    return {"ok": True, "path": path, "strategy": st, "resolved_at": db.now()}


# ================================================================== 5. 通用拉取/推送接口（支持账号 Token 或兼容旧测试）
@router.post("/rotate-pin")
def rotate_pin() -> dict[str, Any]:
    pin = _get_or_create_pin(force_rotate=True)
    return {"pin": pin, "pin_expires_at": _get_pin_exp_iso(), "pin_ttl_sec": PAIR_PIN_TTL_SEC}


class TogglePinReqIn(BaseModel):
    required: bool = False


@router.post("/pin-policy")
def set_pin_policy(body: TogglePinReqIn) -> dict[str, Any]:
    db.set_setting("sync_require_pin", bool(body.required))
    return {"ok": True, "pin_required": bool(body.required)}


class PairIn(BaseModel):
    pin: str = ""
    device_name: str = "手机端"


@router.post("/pair")
def pair_device(body: PairIn, request: Request) -> dict[str, Any]:
    incoming = body.pin.strip()
    if not _is_loopback(request) or incoming:
        _verify_pin_with_backoff(request, incoming, detail="配对凭证无效")
    now = db.now()
    safe_peer_name = sync_crypto.sanitize_friendly_device_name(body.device_name or "知络手机端")
    _record_peer_device(safe_peer_name, role="手机端", state="connected")
    return {"paired": True, "server_name": sync_crypto.sanitize_friendly_device_name(), "paired_at": now}


@router.get("/manifest")
def sync_manifest(
    request: Request,
    x_sync_pin: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    pin: str | None = None,
) -> dict[str, Any]:
    _check_auth(request, x_sync_pin or pin, authorization)
    notes = [n for n in store.list_notes() if not _is_sync_private_note_path(n.get("path"))]
    files = [
        {
            "path": n["path"],
            "kind": "memory" if n["path"].startswith("_memories/") else "note",
            "title": n.get("title") or n["path"],
            "hash": (n.get("hash") or "")[:16],
            "updated": n.get("updated") or "",
            "size": int(n.get("size") or 0),
        }
        for n in notes
    ]
    return {"server_time": db.now(), "files": files}


@router.get("/pull")
def sync_pull(
    request: Request,
    since: str | None = None,
    x_sync_pin: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    pin: str | None = None,
) -> dict[str, Any]:
    _check_auth(request, x_sync_pin or pin, authorization)
    bundle = _build_sync_bundle(since=since)
    db.set_setting("last_mobile_sync_at", bundle["server_time"])
    return bundle


class SyncPushIn(BaseModel):
    device_name: str = "手机端"
    notes: list[PushNoteItem] = Field(default_factory=list)


class DeletedNoteItem(BaseModel):
    path: str
    deleted_at: str = ""


class CardReviewItem(BaseModel):
    card_id: str
    rating: int
    reviewed_at: str = ""


class LanSyncIn(BaseModel):
    device_id: str = ""
    device_name: str = "手机端"
    device_token: str = ""
    pin: str = ""
    notes: list[PushNoteItem] = Field(default_factory=list)
    deleted_notes: list[DeletedNoteItem] = Field(default_factory=list)
    card_reviews: list[CardReviewItem] = Field(default_factory=list)
    learn_rules: list[dict[str, Any]] = Field(default_factory=list)
    chat_sessions: list[dict[str, Any]] = Field(default_factory=list)
    user_preferences: dict[str, Any] | None = None
    goals: list[dict[str, Any]] = Field(default_factory=list)
    plan_completions: list[dict[str, Any]] = Field(default_factory=list)
    bundle: dict[str, Any] | None = None


@router.post("/lan-sync")
async def lan_direct_sync(
    body: LanSyncIn,
    request: Request,
    x_sync_pin: str | None = Header(default=None),
    x_device_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """按需局域网瞬时双向同步：
    - 已持有持久 device_token 的已配对手机直接放行（无需每 15 分钟重输 PIN），支持多台手机独立配对；
    - 首次扫码或卸载重装后的新手机通过 6 位 PIN 校验后，自动签发新的持久 device_token 供后续一键按需同步；
    - 双向合并笔记增删改、闪卡复习、学习习惯规则与移动端直连对话，返回最新全量数据包。
    """
    is_loopback = _is_loopback(request)
    pin_required = bool(db.get_setting("sync_require_pin", True))
    incoming_pin = (x_sync_pin or body.pin or "").strip()
    incoming_dev_tok = (x_device_token or body.device_token or "").strip()
    bearer_tok = _extract_bearer(authorization)

    authed_dev = None
    if incoming_dev_tok:
        # 显式携带设备令牌（X-Device-Token 或 body.device_token）：无效或已撤销立即拒绝，绝不在任何 PIN 策略下复活重签
        authed_dev = _device_from_token(incoming_dev_tok)
        if not authed_dev:
            raise HTTPException(401, "设备同步凭证已被撤销或失效，请重新扫码配对")
    elif bearer_tok:
        auth_res = _check_auth(request, "", authorization, device_token=None)
        if isinstance(auth_res, dict) and auth_res.get("device"):
            authed_dev = auth_res["device"]
    else:
        if _is_revoked_device_id(body.device_id):
            # 已被电脑端撤销的设备在任何 PIN 策略下均不得免验复活；仅允许凭有效当前 6 位 PIN 显式重新配对
            if not incoming_pin:
                raise HTTPException(403, "该设备授权已被电脑端撤销，请重新扫码配对")
            _check_auth(request, incoming_pin, None, device_token=None, device_id=body.device_id)
        elif (not is_loopback and (pin_required or not _is_private_lan_client(request))) or incoming_pin:
            _check_auth(request, incoming_pin, None, device_token=None, device_id=body.device_id)

    # 已认证新设备或未持令牌的首次配对设备：签发持久化设备令牌（按 device_id 隔离，支持多手机共存）
    issued_token = ""
    if authed_dev:
        eff_device_id = authed_dev["device_id"]
        raw_name = (body.device_name or "").strip()[:48] or authed_dev.get("device_name") or "知络手机端"
        eff_device_name = sync_crypto.sanitize_friendly_device_name(raw_name)
        if eff_device_name != authed_dev.get("device_name"):
            db.exec("UPDATE sync_devices SET device_name=?, last_seen=? WHERE device_id=?", (eff_device_name, db.now(), eff_device_id))
    else:
        eff_device_name = sync_crypto.sanitize_friendly_device_name(body.device_name or "知络手机端")
        eff_device_id, issued_token = _issue_device_token(body.device_id, eff_device_name, role="手机端")

    return await _execute_lan_sync_merge(
        {
            "bundle": body.bundle,
            "deleted_notes": [d.model_dump() for d in body.deleted_notes],
            "notes": [n.model_dump() for n in body.notes],
            "card_reviews": [c.model_dump() for c in body.card_reviews],
            "learn_rules": body.learn_rules,
            "chat_sessions": body.chat_sessions,
            "user_preferences": body.user_preferences,
            "goals": body.goals,
            "plan_completions": body.plan_completions,
        },
        device_id=eff_device_id,
        device_name=eff_device_name,
        port=request.url.port or 8765,
        issued_token=issued_token,
    )


class PairExchangeIn(BaseModel):
    device_id: str = ""
    device_name: str = "知络手机端"
    role: str = "手机端"
    pin: str = ""
    client_public_key: str
    client_nonce: str
    protocol_version: str = sync_crypto.RELAY_PROTOCOL_VERSION


@router.post("/pair/exchange")
def pair_key_exchange(
    body: PairExchangeIn,
    request: Request,
    x_sync_pin: str | None = Header(default=None),
) -> dict[str, Any]:
    """扫码配对 X25519 + HKDF-SHA256 密钥协商：双方各自本地派生 AES-256-GCM 会话密钥，签发持久化 kwdev_ 令牌。"""
    if body.protocol_version != sync_crypto.RELAY_PROTOCOL_VERSION:
        raise HTTPException(400, f"不支持的配对协议版本（仅支持 {sync_crypto.RELAY_PROTOCOL_VERSION}）")
    incoming_pin = (x_sync_pin or body.pin or "").strip()
    pin_required = bool(db.get_setting("sync_require_pin", True))
    if not _is_loopback(request) or pin_required or incoming_pin or _is_revoked_device_id(body.device_id):
        _verify_pin_with_backoff(request, incoming_pin, device_id=body.device_id, detail="配对凭证无效")

    client_nonce = (body.client_nonce or "").strip()
    if len(client_nonce) < 12 or len(client_nonce) > 128:
        raise HTTPException(400, "无效的客户端随机挑战数（client_nonce）")

    host_ident = sync_crypto.get_or_create_host_identity()
    server_nonce = sync_crypto.b64u_encode(secrets.token_bytes(16))
    eff_device_name = sync_crypto.sanitize_friendly_device_name(body.device_name or "知络手机端")
    clean_did = re.sub(r"[^A-Za-z0-9_.:-]", "", (body.device_id or "").strip())[:48] or f"dev_{secrets.token_hex(6)}"

    # 先完成 X25519 公钥合法性校验与会话密钥派生，通过后再写库签发设备令牌（杜绝 400 留孤儿或意外复活撤销设备）
    try:
        session_key = sync_crypto.derive_session_key(
            host_ident["private_key_raw"],
            body.client_public_key,
            client_nonce=client_nonce,
            server_nonce=server_nonce,
            host_device_id=host_ident["host_device_id"],
            peer_device_id=clean_did,
        )
    except ValueError as exc:
        raise HTTPException(400, f"密钥协商参数无效：{exc}") from None

    eff_device_id, raw_token = _issue_device_token(clean_did, eff_device_name, role=body.role or "手机端")
    meta = sync_crypto.save_peer_session(
        eff_device_id,
        session_key=session_key,
        peer_public_key=body.client_public_key.strip(),
        host_device_id=host_ident["host_device_id"],
    )
    now = db.now()
    _record_peer_device(eff_device_name, role=body.role or "手机端", state="paired", device_id=eff_device_id)
    friendly_name = sync_crypto.sanitize_friendly_device_name()
    return {
        "ok": True,
        "protocol_version": sync_crypto.RELAY_PROTOCOL_VERSION,
        "cipher": sync_crypto.AEAD_CIPHER,
        "host_device_id": host_ident["host_device_id"],
        "server_name": friendly_name,
        "host_public_key": host_ident["public_key"],
        "host_key_fingerprint": host_ident["key_fingerprint"],
        "server_nonce": server_nonce,
        "key_id": meta["key_id"],
        "device_id": eff_device_id,
        "device_name": eff_device_name,
        "device_token": raw_token,
        "paired_at": now,
    }


async def _execute_lan_sync_merge(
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
        a1, c1 = await _merge_full_bundle_into_db(bundle_in)
        applied.extend(a1)
        conflicts.extend(c1)

    deleted_in = payload.get("deleted_notes") or []
    if deleted_in:
        applied.extend(_merge_deleted_notes_into_store(deleted_in))

    notes_in = payload.get("notes") or []
    if notes_in:
        a2, c2 = _merge_notes_into_store(notes_in)
        applied.extend(a2)
        conflicts.extend(c2)
        try:
            from ..graph.auto_link import sync_vault_and_kb_to_graph
            await sync_vault_and_kb_to_graph()
        except Exception:  # noqa: BLE001
            pass

    if payload.get("card_reviews"):
        applied.extend(_merge_card_reviews(payload["card_reviews"]))
    if payload.get("learn_rules"):
        applied.extend(_merge_learn_rules(payload["learn_rules"]))
    if payload.get("chat_sessions"):
        applied.extend(_merge_chat_sessions(payload["chat_sessions"]))
    if payload.get("user_preferences"):
        applied.extend(_merge_user_preferences(payload["user_preferences"]))
    if payload.get("goals"):
        applied.extend(_merge_goals_list(payload["goals"]))
    if payload.get("plan_completions"):
        applied.extend(_merge_plan_completions(payload["plan_completions"]))

    merged_bundle = _build_sync_bundle()
    now = db.now()
    friendly_name = sync_crypto.sanitize_friendly_device_name()
    mdns_host = sync_crypto.make_mdns_hostname(friendly_name)
    mdns_url = f"http://{mdns_host}:{port}"
    host_ident = sync_crypto.get_or_create_host_identity()
    db.set_setting("last_mobile_sync_at", now)
    _record_peer_device(device_name, role="手机端", state="paired", device_id=device_id)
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
        "counts": _collect_counts(),
        "bundle": merged_bundle,
    }


_REMOTE_SAFE_PREF_KEYS: dict[str, tuple[str, ...]] = {
    "appearance": (
        "theme", "ui_skin", "palette", "custom_accent", "guide_style",
        "button_style", "canvas_motif", "motion", "font_body", "density", "language",
    ),
    "profile": (
        "display_name", "tutor_name", "stage", "grade", "major",
        "learning_tracks", "bio", "daily_minutes", "language",
    ),
    "interaction": ("confirm_note_write", "auto_summary"),
}


def _safe_remote_prefs_view() -> dict[str, Any]:
    raw = db.get_setting("user_preferences", {})
    if not isinstance(raw, dict):
        raw = {}
    out: dict[str, Any] = {}
    for sec, allowed_keys in _REMOTE_SAFE_PREF_KEYS.items():
        sec_val = raw.get(sec)
        if isinstance(sec_val, dict):
            out[sec] = {k: sec_val[k] for k in allowed_keys if k in sec_val}
        else:
            out[sec] = {}
    return out


def _apply_remote_whitelisted_prefs_patch(payload: dict[str, Any]) -> dict[str, Any]:
    cur = db.get_setting("user_preferences", {})
    cur = dict(cur) if isinstance(cur, dict) else {}
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    changed = False
    for sec, allowed_keys in _REMOTE_SAFE_PREF_KEYS.items():
        inc = payload.get(sec)
        if not isinstance(inc, dict):
            continue
        sec_cur = dict(cur.get(sec) or {}) if isinstance(cur.get(sec), dict) else {}
        sec_changed = False
        for k in allowed_keys:
            if k in inc and inc[k] is not None:
                sec_cur[k] = inc[k]
                sec_changed = True
        if sec_changed:
            cur[sec] = sec_cur
            if sec in ("appearance", "profile"):
                cur[f"{sec}_updated_at"] = now_ms
            changed = True
    if changed:
        db.set_setting("user_preferences", cur)
    return {"preferences": _safe_remote_prefs_view(), "updated": changed}


@router.post("/envelope")
async def sync_aead_envelope(
    envelope: dict[str, Any],
    request: Request,
    x_device_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """应用层 AES-256-GCM AEAD 加密信封统一入口（relay_protocol_v1，带防重放单调序号校验）。"""
    header = envelope.get("header") if isinstance(envelope, dict) else None
    if not isinstance(header, dict):
        raise HTTPException(400, "缺少有效的 relay_protocol_v1 信封路由头")

    sender_device_id = str(header.get("sender_device_id") or "").strip()
    if not sender_device_id:
        raise HTTPException(400, "信封缺少发送方设备标识")

    # 1) 验证设备令牌（如携带）与本地非撤销授权状态
    tok_raw = (x_device_token or "").strip()
    bearer = _extract_bearer(authorization)
    supplied_tok = tok_raw or (bearer if bearer.startswith("kwdev_") else "")
    if supplied_tok:
        dev = _device_from_token(supplied_tok)
        if not dev or dev["device_id"] != sender_device_id:
            raise HTTPException(401, "设备同步凭证已被撤销或与信封发送方不匹配")
    else:
        row = db.q1(
            "SELECT device_id, device_name, role FROM sync_devices WHERE device_id=? AND revoked=0",
            (sender_device_id,),
        )
        if not row:
            raise HTTPException(401, "设备未配对或已被电脑端撤销授权")
        dev = dict(row)

    # 2) 在互斥锁内原子执行 AEAD 验签 + 防重放单调序号校验并立即提交 last_rx_seq（先于任何 await，杜绝并发重放 TOCTOU）
    host_ident = sync_crypto.get_or_create_host_identity()
    try:
        inner, session_key, _accepted_seq = sync_crypto.verify_and_open_peer_envelope(
            sender_device_id,
            envelope,
            expected_target_device_id=host_ident["host_device_id"],
        )
    except sync_crypto.EnvelopeVerificationError as exc:
        if exc.reason_code == "session_missing":
            raise HTTPException(401, str(exc)) from None
        raise HTTPException(403, str(exc)) from None

    action = str(inner.get("action") or "").strip()
    payload = inner.get("payload") if isinstance(inner.get("payload"), dict) else {}
    port = request.url.port or 8765

    if action == "lan_sync":
        result = await _execute_lan_sync_merge(
            payload,
            device_id=dev["device_id"],
            device_name=dev.get("device_name") or "知络手机端",
            port=port,
        )
    elif action == "ping":
        friendly_name = sync_crypto.sanitize_friendly_device_name()
        result = {
            "ok": True,
            "server_name": friendly_name,
            "host_device_id": host_ident["host_device_id"],
            "server_time": db.now(),
            "counts": _collect_counts(),
        }
    elif action == "remote_prefs_get":
        result = {"preferences": _safe_remote_prefs_view()}
    elif action == "remote_prefs_patch":
        result = _apply_remote_whitelisted_prefs_patch(payload)
    elif action == "remote_code_check":
        import asyncio
        from ..harness import code_runner

        lang = str(payload.get("language") or "python").strip()[:24]
        code = str(payload.get("code") or "")[:32000]
        stdin_txt = str(payload.get("stdin") or "")[:8000]
        test_cases = payload.get("test_cases") if isinstance(payload.get("test_cases"), list) else None
        setup_sql = str(payload.get("setup_sql") or "")[:8000]
        result = await asyncio.to_thread(
            code_runner.run_code_sandbox,
            lang,
            code,
            stdin_txt,
            test_cases,
            setup_sql,
        )
    else:
        raise HTTPException(403, f"远控动作不在安全白名单内：{action or 'unknown'}")

    try:
        next_tx_seq = sync_crypto.allocate_peer_tx_seq(sender_device_id)
    except ValueError:
        raise HTTPException(401, "设备会话在执行期间已被撤销") from None
    db.exec("UPDATE sync_devices SET last_seen=? WHERE device_id=?", (db.now(), sender_device_id))
    return sync_crypto.seal_envelope(
        {"ok": True, "action": action, "result": result},
        session_key=session_key,
        sender_device_id=host_ident["host_device_id"],
        target_device_id=sender_device_id,
        seq=next_tx_seq,
    )


@router.post("/push")
def sync_push(
    body: SyncPushIn,
    request: Request,
    x_sync_pin: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    pin: str | None = None,
) -> dict[str, Any]:
    _check_auth(request, x_sync_pin or pin, authorization)
    applied, conflicts = _merge_notes_into_store([n.model_dump() for n in body.notes])
    now = db.now()
    db.set_setting("last_mobile_sync_at", now)
    return {"ok": True, "server_time": now, "applied": applied, "conflicts": conflicts}
