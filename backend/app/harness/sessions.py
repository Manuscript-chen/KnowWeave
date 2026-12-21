"""会话与消息存取。"""
from __future__ import annotations

import logging
import re

from .. import config, db
from ..providers.base import Message, ToolCall
from ..util import excerpt_around_query

log = logging.getLogger("kw.harness.sessions")

SESSION_JSON = ("kb_ids", "settings", "meta")
_FTS_QUESTION_WORDS = re.compile(r"什么是|是什么|为什么|怎么样|怎么|如何|请问|哪些|之前|上次|(?:吗|呢|吧)(?=$|[\s？?。！!，,])")


def _clean_for_fts(content: str) -> str:
    txt = str(content or "")
    txt = re.sub(r"<think(?:ing)?>[\s\S]*?(?:</think(?:ing)?>|$)", "", txt, flags=re.I)
    txt = re.sub(r'<uploaded_file\s+name="([^"]+)">[\s\S]*?(?:</uploaded_file>|$)', r"[附件:\1]", txt, flags=re.I)
    return txt.strip()[:8000]


def is_incognito_session(session_or_id: dict | str | None) -> bool:
    """判断给定会话字典或 session_id 是否为临时无痕对话。"""
    if isinstance(session_or_id, dict):
        meta = session_or_id.get("meta")
        if isinstance(meta, str):
            meta = config.loads(meta, {})
        return bool(isinstance(meta, dict) and meta.get("incognito"))
    if isinstance(session_or_id, str) and session_or_id.strip():
        row = db.q1("SELECT meta FROM sessions WHERE id=?", (session_or_id.strip(),))
        if not row:
            return False
        meta = config.loads(row.get("meta"), {})
        return bool(isinstance(meta, dict) and meta.get("incognito"))
    return False


def _sync_message_fts(msg_id: str, session_id: str, role: str, content: str, hidden: int = 0) -> None:
    try:
        db.exec("DELETE FROM messages_fts WHERE msg_id=?", (msg_id,))
        if is_incognito_session(session_id):
            return
        if role in ("user", "assistant") and not hidden:
            clean = _clean_for_fts(content)
            if clean:
                db.exec(
                    "INSERT INTO messages_fts (msg_id, session_id, role, content) VALUES (?, ?, ?, ?)",
                    (msg_id, session_id, role, clean),
                )
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync messages_fts for msg %s (session %s)", msg_id, session_id, exc_info=True)


sync_message_fts = _sync_message_fts


def _fts_query_terms(query: str) -> tuple[list[str], list[str]]:
    q = _FTS_QUESTION_WORDS.sub(" ", query or "")
    tri: list[str] = []
    short: list[str] = []
    for seg in re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]+|\.?[A-Za-z][A-Za-z0-9]*(?:[+#.][A-Za-z0-9+#]*)*|[0-9]+|[^\W_]+", q):
        if len(seg) < 3:
            short.append(seg)
        elif re.match(r"[\u3400-\u4dbf\u4e00-\u9fff]", seg):
            tri.extend(seg[i:i + 3] for i in range(len(seg) - 2))
        else:
            tri.append(seg)
    return list(dict.fromkeys(tri))[:32], list(dict.fromkeys(short))[:10]


def _decode(row: dict | None) -> dict | None:
    if not row:
        return None
    for k in SESSION_JSON:
        row[k] = config.loads(row.get(k), [] if k == "kb_ids" else {})
    return row


def _dedupe_title(raw_title: str) -> str:
    """新建会话时若与现有未归档会话重名（排除通用占位名），自动追加 (2)/(3) 区分。"""
    t = (raw_title or "").strip()
    if not t or t in ("新对话", "新的学习", "学习会话", "导师会话", "费曼会话", "出题会话", "精读会话", "工程项目对话", "临时无痕对话"):
        return t
    existing = {str(r["title"] or "").strip() for r in db.q("SELECT title FROM sessions WHERE archived=0")}
    if t not in existing:
        return t
    idx = 2
    while f"{t} ({idx})" in existing and idx < 99:
        idx += 1
    return f"{t} ({idx})"


def find_active_session(topic: str | None = None, title: str | None = None, mode: str | None = None) -> dict | None:
    """按课题/标题查找最近一条未归档、未结束的活跃会话，支持复用避免重复创建同名会话。"""
    rows = list_sessions(archived=False, limit=120)
    t_norm = (topic or "").strip().lower()
    title_norm = (title or "").strip().lower()
    for r in rows:
        if r.get("ended") or is_incognito_session(r):
            continue
        if mode and r.get("mode") != mode:
            continue
        rt = str(r.get("topic") or "").strip().lower()
        rtitle = str(r.get("title") or "").strip().lower()
        if t_norm and (rt == t_norm or rtitle.endswith(f"· {t_norm}") or rtitle == t_norm):
            return r
        if title_norm and rtitle == title_norm:
            return r
    return None


def create_session(title: str | None = None, mode: str = "chat", persona_id: str | None = None, model_id: str | None = None,
                   memory_strategy: str | None = None, kb_ids: list | None = None, settings: dict | None = None,
                   topic: str | None = None, reuse_existing: bool = False, incognito: bool = False) -> dict:
    from .seed import settings as hs
    from .prompts import get_persona
    if persona_id is None:
        persona_id = {"tutor": "tutor", "feynman": "student", "quiz": "quizmaster"}.get(mode, hs().get("default_persona", "assistant"))
    persona = get_persona(persona_id)
    if mode == "chat" and persona.get("settings", {}).get("mode"):
        mode = persona["settings"]["mode"]
    is_incog = bool(incognito)
    if (not is_incog) and reuse_existing and (topic or title):
        hit = find_active_session(topic=topic, title=title, mode=mode)
        if hit:
            return {**hit, "reused": True}
    sid = db.new_id()
    t = db.now()
    eff_settings = dict(settings or {})
    if mode == "project":
        eff_settings["project_mode"] = True
        eff_settings.setdefault("project_approval_tier", "ask")
    else:
        eff_settings.pop("project_mode", None)
        eff_settings.pop("project_root", None)
        eff_settings.pop("project_workspace", None)
        eff_settings.pop("project_mounted_files", None)
        eff_settings.pop("project_approval_tier", None)
    default_title = "临时无痕对话" if is_incog else ("工程项目对话" if mode == "project" else ("新的学习" if mode != "chat" else "新对话"))
    final_title = _dedupe_title(title) if title else default_title
    init_meta = {"incognito": True} if is_incog else {}
    db.insert("sessions", {"id": sid, "title": final_title, "mode": mode,
                           "persona_id": persona_id, "model_id": model_id, "memory_strategy": memory_strategy,
                           "kb_ids": config.dumps(kb_ids or []), "topic": topic, "settings": config.dumps(eff_settings),
                           "created": t, "updated": t, "meta": config.dumps(init_meta)})
    return get_session(sid)


def get_session(sid: str) -> dict | None:
    r = _decode(db.q1(
        """SELECT s.*, (SELECT COUNT(*) FROM messages m2 WHERE m2.session_id=s.id AND m2.hidden=0 AND m2.role IN ('user','assistant')) AS message_count
           FROM sessions s WHERE s.id=?""",
        (sid,),
    ))
    return r


def list_sessions(archived: bool = False, q: str | None = None, limit: int = 200) -> list[dict]:
    count_sub = "(SELECT COUNT(*) FROM messages m2 WHERE m2.session_id=s.id AND m2.hidden=0 AND m2.role IN ('user','assistant')) AS message_count"
    if q:
        rows = db.q(f"""SELECT DISTINCT s.*, {count_sub} FROM sessions s LEFT JOIN messages m ON m.session_id=s.id
                       WHERE s.archived=? AND (s.title LIKE ? OR m.content LIKE ?) ORDER BY s.pinned DESC, s.updated DESC LIMIT ?""",
                    (int(archived), f"%{q}%", f"%{q}%", limit))
    else:
        rows = db.q(f"SELECT s.*, {count_sub} FROM sessions s WHERE s.archived=? ORDER BY s.pinned DESC, s.updated DESC LIMIT ?", (int(archived), limit))
    decoded = [_decode(r) for r in rows]
    decoded.sort(key=lambda r: (-int(bool(r.get("pinned"))), float((r.get("meta") or {}).get("sort_order", 0) or 0)))
    return decoded


def update_session(sid: str, fields: dict) -> dict:
    allowed = {"title", "mode", "persona_id", "model_id", "memory_strategy", "kb_ids", "topic", "settings",
               "archived", "pinned", "ended", "summary", "meta"}
    cur = get_session(sid) or {}
    cur_meta = dict(cur.get("meta") or {})
    f = {}
    for k, v in fields.items():
        if k not in allowed:
            continue
        if k == "meta" and isinstance(v, dict):
            cur_meta = {**cur_meta, **v}
            f[k] = config.dumps(cur_meta)
        elif k in SESSION_JSON:
            f[k] = config.dumps(v)
        elif k == "model_id" and v in ("", "__auto__"):
            f[k] = None
        else:
            f[k] = v
    old_mode = str(cur.get("mode") or "chat").strip().lower()
    new_mode = str(f.get("mode") or "").strip().lower() if "mode" in f else ""
    if new_mode and new_mode != old_mode:
        cur_settings = config.loads(f["settings"], {}) if "settings" in f else dict(cur.get("settings") or {})
        if new_mode == "project":
            cur_settings["project_mode"] = True
            cur_settings.setdefault("project_approval_tier", "ask")
            f["settings"] = config.dumps(cur_settings)
        else:
            if old_mode == "project" or cur_settings.get("project_mode") or cur_settings.get("project_approval_tier") == "allow_session":
                cur_settings["project_mode"] = False
                cur_settings["project_approval_tier"] = "ask"
                f["settings"] = config.dumps(cur_settings)
            try:
                from . import permissions
                permissions.clear_session_grants(sid)
            except Exception:  # noqa: BLE001
                pass
        has_msgs = bool(db.q1("SELECT 1 FROM messages WHERE session_id=? AND role IN ('user','assistant') LIMIT 1", (sid,)))
        if has_msgs:
            prev_pending = cur_meta.get("pending_mode_switch")
            origin_mode = (
                str(prev_pending.get("from") or old_mode).strip().lower()
                if isinstance(prev_pending, dict) and prev_pending.get("from")
                else old_mode
            )
            if origin_mode == new_mode:
                cur_meta.pop("pending_mode_switch", None)
            else:
                cur_meta["pending_mode_switch"] = {"from": origin_mode, "to": new_mode}
            f["meta"] = config.dumps(cur_meta)
    if not f:
        return cur or None
    non_order_keys = set(f.keys()) - {"pinned", "meta", "archived"}
    if non_order_keys:
        f["updated"] = db.now()
    db.update("sessions", "id", sid, f)
    return get_session(sid)


def delete_session(sid: str) -> None:
    with db.tx():
        db.exec("DELETE FROM messages_fts WHERE session_id=?", (sid,))
        db.exec("DELETE FROM messages WHERE session_id=?", (sid,))
        db.exec("DELETE FROM drafts WHERE session_id=?", (sid,))
        db.exec("DELETE FROM run_checkpoints WHERE session_id=?", (sid,))
        db.exec("DELETE FROM parking WHERE session_id=?", (sid,))
        db.exec("DELETE FROM sessions WHERE id=?", (sid,))
    try:
        from . import permissions
        permissions.clear_session_grants(sid)
    except Exception:  # noqa: BLE001
        log.warning("Failed to clear session grants on delete_session(%s)", sid, exc_info=True)


def add_message(sid: str, role: str, content: str = "", *, tool_calls: list[ToolCall] | None = None,
                tool_call_id: str | None = None, name: str | None = None, meta: dict | None = None,
                tokens_in: int = 0, tokens_out: int = 0) -> dict:
    mid = db.new_id()
    db.insert("messages", {"id": mid, "session_id": sid, "role": role, "content": content,
                           "tool_calls": config.dumps([t.to_dict() for t in tool_calls]) if tool_calls else None,
                           "tool_call_id": tool_call_id, "name": name, "created": db.now(),
                           "tokens_in": tokens_in, "tokens_out": tokens_out, "meta": config.dumps(meta or {})})
    _sync_message_fts(mid, sid, role, content, hidden=0)
    if role == "user":
        db.exec("UPDATE sessions SET updated=?, ended=0 WHERE id=?", (db.now(), sid))
    else:
        db.exec("UPDATE sessions SET updated=? WHERE id=?", (db.now(), sid))
    return get_message(mid)


def get_message(mid: str) -> dict | None:
    r = db.q1("SELECT * FROM messages WHERE id=?", (mid,))
    if r:
        r["tool_calls"] = config.loads(r.get("tool_calls"), None)
        r["meta"] = config.loads(r.get("meta"), {})
    return r


def update_message(mid: str, fields: dict) -> None:
    f = dict(fields)
    if "meta" in f:
        f["meta"] = config.dumps(f["meta"])
    db.update("messages", "id", mid, f)
    if "content" in f or "hidden" in f:
        cur = db.q1("SELECT id, session_id, role, content, hidden FROM messages WHERE id=?", (mid,))
        if cur:
            _sync_message_fts(cur["id"], cur["session_id"], cur["role"], cur.get("content") or "", int(cur.get("hidden") or 0))


def list_messages(sid: str, include_hidden: bool = False) -> list[dict]:
    rows = db.q(f"SELECT * FROM messages WHERE session_id=? {'' if include_hidden else 'AND hidden=0'} ORDER BY created, rowid", (sid,))
    for r in rows:
        r["tool_calls"] = config.loads(r.get("tool_calls"), None)
        r["meta"] = config.loads(r.get("meta"), {})
    return rows


def delete_after(sid: str, message_id: str, inclusive: bool = False) -> None:
    rows = db.q("SELECT id, rowid FROM messages WHERE session_id=? ORDER BY created, rowid", (sid,))
    ids = [r["id"] for r in rows]
    if message_id not in ids:
        return
    i = ids.index(message_id)
    for mid in ids[i if inclusive else i + 1:]:
        db.exec("DELETE FROM messages_fts WHERE msg_id=?", (mid,))
        db.exec("DELETE FROM messages WHERE id=?", (mid,))


def search_past_sessions(
    query: str,
    *,
    k: int = 6,
    exclude_session_id: str | None = None,
) -> list[dict]:
    """基于 SQLite FTS5 (trigram + bm25) 与短词 LIKE 兜底的跨会话原文检索（对标 Hermes session_search）。"""
    q = (query or "").strip()
    if not q:
        return []
    limit = max(1, min(int(k or 6), 20))
    pool = max(limit * 4, 24)
    tri, short = _fts_query_terms(q)
    hit_ids: list[str] = []

    if tri:
        match = " OR ".join('"' + t.replace('"', '""') + '"' for t in tri)
        try:
            if exclude_session_id:
                rows = db.q(
                    "SELECT msg_id FROM messages_fts WHERE messages_fts MATCH ? AND session_id != ? "
                    "ORDER BY bm25(messages_fts) LIMIT ?",
                    (match, exclude_session_id, pool),
                )
            else:
                rows = db.q(
                    "SELECT msg_id FROM messages_fts WHERE messages_fts MATCH ? "
                    "ORDER BY bm25(messages_fts) LIMIT ?",
                    (match, pool),
                )
            hit_ids = [r["msg_id"] for r in rows]
        except Exception:  # noqa: BLE001
            short = short + tri

    if len(hit_ids) < limit and (short or not tri):
        terms = short or [q]
        conds = " OR ".join("m.content LIKE ? ESCAPE '\\'" for _ in terms)
        params: list = []
        for t in terms:
            pat = "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            params.append(pat)
        sql = (
            f"SELECT m.id, m.content, s.meta AS session_meta FROM messages m "
            f"JOIN sessions s ON s.id = m.session_id "
            f"WHERE m.hidden=0 AND m.role IN ('user','assistant') AND ({conds})"
        )
        if exclude_session_id:
            sql += " AND m.session_id != ?"
            params.append(exclude_session_id)
        sql += " ORDER BY m.created DESC LIMIT 200"
        like_rows = db.q(sql, params)
        scored = []
        for r in like_rows:
            if config.loads(r.get("session_meta"), {}).get("incognito"):
                continue
            body_low = (r.get("content") or "").lower()
            hits = [body_low.count(t.lower()) for t in terms]
            scored.append((sum(1 for h in hits if h), sum(hits), r["id"]))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        seen = set(hit_ids)
        for _, _, mid in scored:
            if mid not in seen:
                hit_ids.append(mid)
                seen.add(mid)
            if len(hit_ids) >= pool:
                break

    if not hit_ids:
        return []
    ph = ",".join("?" for _ in hit_ids)
    detail_rows = db.q(
        f"""SELECT m.id, m.session_id, m.role, m.content, m.created,
                   s.title AS session_title, s.mode AS session_mode, s.meta AS session_meta
            FROM messages m JOIN sessions s ON s.id = m.session_id
            WHERE m.id IN ({ph}) AND m.hidden=0""",
        hit_ids,
    )
    by_id = {r["id"]: r for r in detail_rows}
    out: list[dict] = []
    per_sess: dict[str, int] = {}
    for mid in hit_ids:
        r = by_id.get(mid)
        if not r:
            continue
        if config.loads(r.get("session_meta"), {}).get("incognito"):
            continue
        sid = r["session_id"]
        if exclude_session_id and sid == exclude_session_id:
            continue
        # 每个会话最多取 2 条命中片段，保证跨会话覆盖多样性
        if per_sess.get(sid, 0) >= 2:
            continue
        per_sess[sid] = per_sess.get(sid, 0) + 1
        out.append({
            "msg_id": r["id"],
            "session_id": sid,
            "session_title": r.get("session_title") or "未命名会话",
            "session_mode": r.get("session_mode") or "chat",
            "role": r["role"],
            "created": r.get("created") or "",
            "snippet": excerpt_around_query(_clean_for_fts(r.get("content") or ""), q, 140),
        })
        if len(out) >= limit:
            break
    return out


def to_message(r: dict, *, include_wire_context: bool = False) -> Message:
    calls = [ToolCall.from_dict(c) for c in r["tool_calls"]] if r.get("tool_calls") else None
    content = r.get("content") or ""
    meta = r.get("meta") or {}
    body = meta.get("expanded") or content
    sw_notice = meta.get("mode_switch_notice")
    if sw_notice and r.get("role") == "user":
        body = f"<mode_switch>\n{sw_notice}\n</mode_switch>\n\n{body}" if body else f"<mode_switch>\n{sw_notice}\n</mode_switch>"
    wire_ctx = None
    if include_wire_context and r.get("role") == "user":
        raw_wc = meta.get("wire_context")
        if isinstance(raw_wc, str) and raw_wc:
            wire_ctx = raw_wc
    return Message(r["role"], body, tool_calls=calls, tool_call_id=r.get("tool_call_id"), name=r.get("name"),
                   images=meta.get("images"), wire_context=wire_ctx)


def export_markdown(sid: str) -> str:
    s = get_session(sid)
    lines = [f"# {s['title']}", ""]
    for m in list_messages(sid):
        if m["role"] == "user":
            lines += ["## ◇ 用户", m["content"], ""]
        elif m["role"] == "assistant" and m["content"]:
            lines += ["## ◎ AI 导师", m["content"], ""]
    return "\n".join(lines)


def _strip_bulky_message_meta(meta: dict | None) -> dict:
    """精炼分叉时移除旧消息中动辄数千字的原始附件展开文本，防止每轮重发浪费上下文。"""
    if not isinstance(meta, dict):
        return {}
    out = dict(meta)
    out.pop("expanded", None)
    out.pop("wire_context", None)
    if isinstance(out.get("attachments"), list):
        out["attachments"] = [
            {
                "filename": a.get("filename"),
                "kind": a.get("kind"),
                "size": a.get("size"),
                "chars": a.get("chars"),
                "text": str(a.get("text") or "")[:400],
                "compacted": True,
            }
            for a in out["attachments"]
            if isinstance(a, dict)
        ]
    return out


def fork_session(
    sid: str,
    upto_message_id: str | None = None,
    *,
    title: str | None = None,
    mode: str | None = None,
    persona_id: str | None = None,
    model_id: str | None = None,
    memory_strategy: str | None = None,
    compact: bool = True,
    distilled_summary: str | None = None,
) -> dict:
    """从指定会话（及可选消息节点）分叉出独立的新会话。

    compact=True（默认）：将前文提炼为紧凑承接摘要写入 summary/branch_origin，仅保留最后 1 轮锚点对话，
    避免把整段长历史与数千字附件全量复制过去浪费上下文；compact=False 时完整复制历史原文。
    """
    src = get_session(sid)
    if not src:
        from ..errors import DomainNotFoundError
        raise DomainNotFoundError("ERR_CHAT_SOURCE_SESSION_NOT_FOUND", params={"session_id": sid})
    fork_mode = mode or src["mode"]
    fork_settings = dict(src.get("settings") or {})
    # 绝不将源会话的本场免重复确认权限泄漏给分叉子会话
    fork_settings["project_approval_tier"] = "ask"
    if fork_mode != "project":
        fork_settings.pop("project_mode", None)
        fork_settings.pop("project_root", None)
        fork_settings.pop("project_workspace", None)
        fork_settings.pop("project_mounted_files", None)
    new_sess = create_session(
        title=title or f"{src['title']} · 分支",
        mode=fork_mode,
        persona_id=persona_id or src.get("persona_id"),
        model_id=model_id or src.get("model_id"),
        memory_strategy=memory_strategy or src.get("memory_strategy"),
        kb_ids=list(src.get("kb_ids") or []),
        settings=fork_settings,
        topic=src.get("topic"),
    )
    all_msgs = list_messages(sid, include_hidden=True)
    cut_msgs: list[dict] = []
    for m in all_msgs:
        cut_msgs.append(m)
        if upto_message_id and m["id"] == upto_message_id:
            break

    use_compact = bool(compact and (distilled_summary or len(cut_msgs) > 2))
    summary_text = (distilled_summary or src.get("summary") or "").strip()
    active_goal_title = ""
    try:
        from ..learn import planner as _planner
        goals = _planner.list_goals(active_only=True)
        if goals:
            active_goal_title = str(goals[0].get("title") or "").strip()
    except Exception:  # noqa: BLE001
        log.warning("Failed to load active goal while forking session %s", sid, exc_info=True)
    if not active_goal_title:
        active_goal_title = str(src.get("topic") or "").strip()
    if use_compact and active_goal_title and active_goal_title not in summary_text:
        summary_text = f"- 学习目标：{active_goal_title}\n{summary_text}".strip()
    meta = {
        **(new_sess.get("meta") or {}),
        "parent_session_id": sid,
        "forked_from_message": upto_message_id,
        "compact_fork": use_compact,
        "branch_origin": {
            "parent_session_id": sid,
            "parent_session_title": src.get("title") or "源会话",
            "summary_digest": summary_text[:900],
            "active_goal": active_goal_title,
            "compact": use_compact,
            "source_message_count": len(cut_msgs),
        },
    }
    update_session(new_sess["id"], {"meta": meta, "summary": summary_text or None})

    if use_compact:
        # 仅保留分叉点最近 1 轮干净的 user+assistant 锚点消息（剔除冗长附件展开与中间工具噪点）
        dialog_only = [m for m in cut_msgs if m.get("role") in ("user", "assistant") and not m.get("hidden")]
        tail_anchor = dialog_only[-2:] if len(dialog_only) >= 2 else dialog_only
        for m in tail_anchor:
            content = str(m.get("content") or "")
            if len(content) > 1200:
                content = content[:900] + "\n\n…（源会话较长内容已浓缩至顶部承接摘要）"
            add_message(
                new_sess["id"],
                m["role"],
                content,
                meta=_strip_bulky_message_meta(m.get("meta")),
                tokens_in=0,
                tokens_out=0,
            )
    else:
        for m in cut_msgs:
            calls = [ToolCall.from_dict(c) for c in m["tool_calls"]] if m.get("tool_calls") else None
            c_meta = dict(m.get("meta") or {})
            c_meta.pop("wire_context", None)
            add_message(
                new_sess["id"], m["role"], m.get("content") or "",
                tool_calls=calls, tool_call_id=m.get("tool_call_id"), name=m.get("name"),
                meta=c_meta, tokens_in=m.get("tokens_in") or 0, tokens_out=m.get("tokens_out") or 0,
            )
    return get_session(new_sess["id"])


def list_subsessions(parent_sid: str) -> list[dict]:
    rows = db.q("SELECT * FROM sessions ORDER BY created DESC LIMIT 300")
    out = []
    for r in rows:
        d = _decode(r)
        if (d.get("meta") or {}).get("parent_session_id") == parent_sid:
            out.append(d)
    return out
