"""会话级结构化任务清单与实时焦点状态机（Plan State，遵循 ADR 0006）。

职责：
- 隐身规则：单轮或 1–2 步轻巧问答保持完全隐身（`active=False`，零状态锚点与零额外 Token 开销）；
- 仅在 `>= 3` 步复杂多步骤任务中激活可折叠进度清单，持久化于 `session["meta"]["plan_state"]`；
- 运行期锚点严格通过 `format_plan_tail_anchor` 挂载于会话流末尾动态检查点，绝不写入静态系统前缀。
"""
from __future__ import annotations

import json
import re
from typing import Any

from .. import db
from . import checkpoints, sessions

VALID_STATUSES: tuple[str, ...] = ("pending", "in_progress", "done", "skipped", "failed")
_STATUS_TO_CODE = {"pending": "p", "in_progress": "i", "done": "d", "skipped": "k", "failed": "f"}
_CODE_TO_STATUS = {v: k for k, v in _STATUS_TO_CODE.items()}
PLAN_SUMMARY_TAG_RE = re.compile(r"\n?<!--kw_plan:(\{[\s\S]*?\})-->")
MIN_ACTIVE_PLAN_STEPS = 3
MAX_PLAN_STEPS = 12

_LIGHTWEIGHT_HINT_RE = re.compile(r"(?:一|两|1|2)\s*步|(?:一句话|简单|简短|快速)(?:解释|回答|说明|概括)", re.I)
_COMPLEX_MULTI_STEP_RE = re.compile(
    r"(?:分\s*[3-9]\s*步|分步(?:骤)?系统|多步骤(?:任务|学习|实战)?|系统啃完|完整啃完|系统学习整章|"
    r"带(?:我)?做综合实战|制定.*(?:计划|步骤)清单|拆成\s*[3-9]\s*步|按步骤推进|multi-?step\s+plan)",
    re.I,
)
_ENUM_LINE_RE = re.compile(
    r"(?:^|[\n；;])\s*(?:(?:\d{1,2})\s*[\.、\)）:]|第\s*[一二三四五六七八九十\d]+\s*步\s*[:：、\.\s-]?|[\(（]\d{1,2}[\)）])\s*([^\n；;]{2,80})"
)
_INLINE_ENUM_RE = re.compile(
    r"(?:^|\s)(?:\d{1,2}\s*[\.、\)）]|第\s*[一二三四五六七八九十\d]+\s*步\s*[:：]?)\s*([^\d\n；;。！？]{2,56}?)(?=(?:\s+(?:\d{1,2}\s*[\.、\)）]|第\s*[一二三四五六七八九十\d]+\s*步))|[。\n]|$)"
)


def _summarize(steps: list[dict[str, Any]]) -> dict[str, int]:
    counts = {st: 0 for st in VALID_STATUSES}
    for s in steps:
        st = s.get("status")
        if st in counts:
            counts[st] += 1
    return {"total": len(steps), **counts}


def _empty_plan(*, hidden_reason: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "version": 1,
        "active": False,
        "steps": [],
        "focus": "",
        "collapsed": False,
        "summary": _summarize([]),
        "updated": "",
        "anchor": "",
    }
    if hidden_reason:
        out["hidden_reason"] = hidden_reason
    return out


def is_plan_active(plan: dict[str, Any] | None) -> bool:
    if not isinstance(plan, dict):
        return False
    steps = [s for s in (plan.get("steps") or []) if isinstance(s, dict) and str(s.get("title") or "").strip()]
    return len(steps) >= MIN_ACTIVE_PLAN_STEPS


def _infer_focus(steps: list[dict[str, Any]], explicit_focus: str | None = None) -> str:
    if explicit_focus is not None:
        cleaned = " ".join(str(explicit_focus or "").split())[:100]
        if cleaned:
            return cleaned
    for st in ("in_progress", "failed", "pending"):
        hit = next((s for s in steps if s.get("status") == st and str(s.get("title") or "").strip()), None)
        if hit:
            return str(hit["title"])[:100]
    return str(steps[-1]["title"])[:100] if steps else ""


def format_plan_anchor(plan: dict[str, Any] | None) -> str:
    """将 3+ 步活跃计划格式化为紧凑单行锚点；<3 步或无计划时返回空串（零开销隐身）。"""
    if not is_plan_active(plan):
        return ""
    steps = [s for s in (plan.get("steps") or []) if isinstance(s, dict) and str(s.get("title") or "").strip()]
    icons = {"done": "[✓]", "in_progress": "[→]", "pending": "[ ]", "skipped": "[-]", "failed": "[!]"}
    lines = [f"{icons.get(s.get('status', 'pending'), '[ ]')} {s['title']}" for s in steps[:MAX_PLAN_STEPS]]
    focus = str(plan.get("focus") or "").strip() or _infer_focus(steps)
    done_cnt = sum(1 for s in steps if s.get("status") == "done")
    head = f"- 当前任务清单进度（{done_cnt}/{len(steps)} · 焦点：{focus}）：" if focus else f"- 当前任务清单进度（{done_cnt}/{len(steps)}）："
    return head + " | ".join(lines)


def format_plan_tail_anchor(plan: dict[str, Any] | None) -> str:
    """生成严格挂载于会话流末尾动态检查点的 `<plan_state_checkpoint>` 锚点；隐身态返回空串。"""
    if not is_plan_active(plan):
        return ""
    steps = [s for s in (plan.get("steps") or []) if isinstance(s, dict) and str(s.get("title") or "").strip()]
    focus = str(plan.get("focus") or "").strip() or _infer_focus(steps)
    done_titles = [s["title"] for s in steps if s.get("status") == "done"]
    cur_titles = [s["title"] for s in steps if s.get("status") == "in_progress"]
    pending_titles = [s["title"] for s in steps if s.get("status") in ("pending", "failed")]
    icons = {"done": "[✓]", "in_progress": "[→]", "pending": "[ ]", "skipped": "[-]", "failed": "[!]"}
    step_lines = [
        f"{idx}. {icons.get(s.get('status', 'pending'), '[ ]')} {s['title']}"
        + (f"（{s['note']}）" if str(s.get("note") or "").strip() else "")
        for idx, s in enumerate(steps[:MAX_PLAN_STEPS], 1)
    ]
    lines = [
        "<plan_state_checkpoint>",
        f"当前焦点：{focus}" if focus else "当前焦点：按步骤清单推进",
        f"已完成（{len(done_titles)}/{len(steps)}）：{'、'.join(done_titles) if done_titles else '尚无'}",
        f"进行中：{'、'.join(cur_titles) if cur_titles else '待开始下一步'}",
        f"待办：{'、'.join(pending_titles) if pending_titles else '全部完成'}",
        "步骤清单：",
        *step_lines,
        "提示：请严格承接当前焦点与未完成步骤继续推进，切勿退回已完成的步骤。",
        "</plan_state_checkpoint>",
    ]
    return "\n".join(lines)


def _normalize_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from ..errors import DomainValueError
    if not isinstance(steps, list):
        raise DomainValueError("ERR_PLAN_STEPS_NOT_LIST")
    if len(steps) > MAX_PLAN_STEPS:
        raise DomainValueError("ERR_PLAN_STEPS_TOO_MANY", params={"max": MAX_PLAN_STEPS})
    parsed: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(steps):
        if not isinstance(item, dict):
            raise DomainValueError("ERR_PLAN_STEP_NOT_OBJECT", params={"index": idx + 1})
        title = " ".join(str(item.get("title") or "").split())[:80]
        if not title:
            raise DomainValueError("ERR_PLAN_STEP_TITLE_EMPTY", params={"index": idx + 1})
        status = str(item.get("status") or "pending").strip().lower()
        if status not in VALID_STATUSES:
            raise DomainValueError(
                "ERR_PLAN_STEP_STATUS_INVALID",
                params={"index": idx + 1, "status": status, "allowed": ", ".join(VALID_STATUSES)},
            )
        raw_id = str(item.get("id") or f"step_{idx + 1}").strip()[:24] or f"step_{idx + 1}"
        if raw_id in seen_ids:
            raw_id = f"step_{idx + 1}"
        seen_ids.add(raw_id)
        parsed.append({
            "id": raw_id,
            "title": title,
            "status": status,
            "note": str(item.get("note") or "").strip()[:140],
        })
    return parsed


def _decorate_plan(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return _empty_plan()
    steps = [x for x in (raw.get("steps") or []) if isinstance(x, dict) and str(x.get("title") or "").strip()]
    if len(steps) < MIN_ACTIVE_PLAN_STEPS:
        return _empty_plan()
    focus = _infer_focus(steps, raw.get("focus"))
    out = {
        "version": int(raw.get("version") or 1),
        "active": True,
        "steps": steps,
        "focus": focus,
        "collapsed": bool(raw.get("collapsed", False)),
        "summary": _summarize(steps),
        "updated": str(raw.get("updated") or ""),
    }
    out["anchor"] = format_plan_tail_anchor(out)
    return out


def strip_plan_marker(summary_text: str | None) -> str:
    """剥离嵌入在 sessions.summary 中的便携计划同步标记，返回纯净摘要正文。"""
    if not summary_text:
        return ""
    return PLAN_SUMMARY_TAG_RE.sub("", str(summary_text)).strip()


def extract_plan_from_summary(summary_text: str | None) -> dict[str, Any] | None:
    """从跨端同步携带的 sessions.summary 便携标记中无损解码计划状态。"""
    if not summary_text:
        return None
    m = PLAN_SUMMARY_TAG_RE.search(str(summary_text))
    if not m:
        return None
    try:
        obj = json.loads(m.group(1))
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(obj, dict):
        return None
    raw_steps = obj.get("s")
    if not isinstance(raw_steps, list):
        return None
    steps: list[dict[str, Any]] = []
    for idx, row in enumerate(raw_steps[:MAX_PLAN_STEPS]):
        if not isinstance(row, list) or len(row) < 3:
            continue
        title = " ".join(str(row[1] or "").split())[:80]
        if not title:
            continue
        code = str(row[2] or "p").strip().lower()
        status = _CODE_TO_STATUS.get(code, code if code in VALID_STATUSES else "pending")
        steps.append({
            "id": str(row[0] or f"step_{idx + 1}")[:24],
            "title": title,
            "status": status,
            "note": str(row[3] if len(row) > 3 else "").strip()[:140],
        })
    if len(steps) < MIN_ACTIVE_PLAN_STEPS:
        return None
    return {
        "version": int(obj.get("v") or 1),
        "active": True,
        "steps": steps,
        "focus": str(obj.get("f") or "")[:100],
        "collapsed": bool(obj.get("c")),
        "updated": str(obj.get("u") or ""),
    }


def embed_plan_in_summary(summary_text: str | None, state: dict[str, Any] | None) -> str:
    """将活跃计划压缩为便携同步标记附于 summary 末尾，供跨端同步无损还原。"""
    clean_base = strip_plan_marker(summary_text)
    if not isinstance(state, dict) or not is_plan_active(state):
        return clean_base
    compact_steps = [
        [
            str(st.get("id") or f"step_{i + 1}")[:24],
            str(st.get("title") or "")[:80],
            _STATUS_TO_CODE.get(str(st.get("status") or "pending"), "p"),
            str(st.get("note") or "")[:140],
        ]
        for i, st in enumerate((state.get("steps") or [])[:MAX_PLAN_STEPS])
    ]
    payload = {
        "v": 1,
        "f": str(state.get("focus") or "")[:100],
        "c": 1 if state.get("collapsed") else 0,
        "u": str(state.get("updated") or "")[:32],
        "s": compact_steps,
    }
    tag = "<!--kw_plan:" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "-->"
    if len(tag) > 1000:
        payload["s"] = [[x[0], x[1][:48], x[2], x[3][:40]] for x in compact_steps]
        tag = "<!--kw_plan:" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "-->"
    if len(tag) > 1000:
        payload["s"] = [[x[0], x[1][:32], x[2]] for x in compact_steps]
        tag = "<!--kw_plan:" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "-->"
    if not clean_base:
        return tag
    max_base = max(120, 1480 - len(tag) - 1)
    return f"{clean_base[:max_base]}\n{tag}"


def preserve_plan_in_summary(session_id: str, clean_summary: str) -> str:
    """压缩摘要落库时统一保留活跃计划的跨端便携同步标记（含尚未水合到 meta 的同步会话）。"""
    plan = get_plan(session_id)
    if plan.get("active"):
        return embed_plan_in_summary(clean_summary, plan)
    return strip_plan_marker(clean_summary)


def get_plan(session_id: str | None) -> dict[str, Any]:
    if not session_id:
        return _empty_plan()
    s = sessions.get_session(session_id)
    if not s:
        return _empty_plan()
    raw = (s.get("meta") or {}).get("plan_state")
    decorated = _decorate_plan(raw)
    from_sum = extract_plan_from_summary(s.get("summary"))
    if from_sum and is_plan_active(from_sum):
        if not decorated.get("active") or str(from_sum.get("updated") or "") > str(decorated.get("updated") or ""):
            sessions.update_session(session_id, {"meta": {"plan_state": from_sum}})
            return _decorate_plan(from_sum)
    if decorated.get("active"):
        return decorated
    # 重载兜底：从 run_checkpoints(kind='plan_state') 还原
    from_cp = checkpoints.get_latest_plan_checkpoint(session_id)
    if from_cp and is_plan_active(from_cp):
        sessions.update_session(session_id, {"meta": {"plan_state": from_cp}})
        return _decorate_plan(from_cp)
    return _empty_plan()


def clear_plan(session_id: str) -> dict[str, Any]:
    s = sessions.get_session(session_id)
    if not s:
        from ..errors import DomainNotFoundError
        raise DomainNotFoundError("ERR_CHAT_SESSION_NOT_FOUND", params={"session_id": session_id})
    cleaned_sum = strip_plan_marker(s.get("summary"))
    upd: dict[str, Any] = {"meta": {"plan_state": None}}
    if (s.get("summary") or "") != cleaned_sum:
        upd["summary"] = cleaned_sum or None
    sessions.update_session(session_id, upd)
    checkpoints.record_plan_state_checkpoint(session_id, None)
    return _empty_plan()


def set_plan(
    session_id: str,
    steps: list[dict[str, Any]] | None = None,
    *,
    focus: str | None = None,
    collapsed: bool | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """校验并持久化会话任务清单与实时焦点（严格执行 <3 步隐身规则）。"""
    s = sessions.get_session(session_id)
    if not s:
        from ..errors import DomainNotFoundError
        raise DomainNotFoundError("ERR_CHAT_SESSION_NOT_FOUND", params={"session_id": session_id})
    cur = get_plan(session_id)

    if steps is not None:
        if len(steps) == 0:
            return clear_plan(session_id)
        parsed = _normalize_steps(steps)
        if len(parsed) < MIN_ACTIVE_PLAN_STEPS:
            # 隐身规则：1–2 步轻巧问答严禁激活 Plan State
            if cur.get("active"):
                clear_plan(session_id)
            return _empty_plan(hidden_reason="lt_3_steps")
        clean_steps = parsed
    else:
        clean_steps = list(cur["steps"])
        if len(clean_steps) < MIN_ACTIVE_PLAN_STEPS:
            return _empty_plan(hidden_reason="lt_3_steps")

    next_focus = _infer_focus(clean_steps, focus if focus is not None else cur.get("focus"))
    next_collapsed = bool(cur.get("collapsed", False)) if collapsed is None else bool(collapsed)
    state = {
        "version": 1,
        "active": True,
        "steps": clean_steps,
        "focus": next_focus,
        "collapsed": next_collapsed,
        "updated": db.now(),
    }
    next_sum = embed_plan_in_summary(s.get("summary"), state)
    sessions.update_session(session_id, {"meta": {"plan_state": state}, "summary": next_sum})
    db.exec("UPDATE sessions SET updated=? WHERE id=?", (state["updated"], session_id))
    checkpoints.record_plan_state_checkpoint(session_id, state, run_id=run_id)
    return _decorate_plan(state)


def restore_plan_from_payload(session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """从跨端同步会话载荷（meta.plan_state / plan_state / steps / summary 便携标记）精确还原计划状态。"""
    if not isinstance(payload, dict):
        from ..errors import DomainValueError
        raise DomainValueError("ERR_PLAN_PAYLOAD_NOT_OBJECT")
    raw_plan = None
    if isinstance(payload.get("plan_state"), dict):
        raw_plan = payload["plan_state"]
    elif isinstance((payload.get("meta") or {}).get("plan_state"), dict):
        raw_plan = payload["meta"]["plan_state"]
    elif isinstance(payload.get("steps"), list):
        raw_plan = payload
    elif isinstance(payload.get("summary"), str):
        raw_plan = extract_plan_from_summary(payload["summary"])
    if not isinstance(raw_plan, dict) or not raw_plan.get("steps"):
        return get_plan(session_id)
    return set_plan(
        session_id,
        steps=raw_plan.get("steps"),
        focus=raw_plan.get("focus"),
        collapsed=raw_plan.get("collapsed"),
    )


def update_step(
    session_id: str,
    step_id: str,
    *,
    status: str | None = None,
    note: str | None = None,
    title: str | None = None,
    auto_advance: bool = True,
    run_id: str | None = None,
) -> dict[str, Any]:
    """更新活跃计划中的单个步骤状态/备注，并在完成当前步时自动推进焦点到下一个待办步。"""
    from ..errors import DomainValueError
    cur = get_plan(session_id)
    if not cur.get("active"):
        raise DomainValueError("ERR_PLAN_NOT_ACTIVE")
    target_id = str(step_id or "").strip()
    steps = [dict(st) for st in cur["steps"]]
    idx = next((i for i, st in enumerate(steps) if st.get("id") == target_id), -1)
    if idx < 0:
        raise DomainValueError("ERR_PLAN_STEP_NOT_FOUND", params={"step_id": target_id})

    if title is not None:
        t_clean = " ".join(str(title or "").split())[:80]
        if not t_clean:
            raise DomainValueError("ERR_PLAN_STEP_TITLE_REQUIRED")
        steps[idx]["title"] = t_clean
    if note is not None:
        steps[idx]["note"] = str(note or "").strip()[:140]

    next_focus = cur.get("focus") or ""
    if status is not None:
        st_norm = str(status or "").strip().lower()
        if st_norm not in VALID_STATUSES:
            raise DomainValueError(
                "ERR_PLAN_STATUS_INVALID",
                params={"status": status, "allowed": ", ".join(VALID_STATUSES)},
            )
        steps[idx]["status"] = st_norm
        if st_norm == "in_progress":
            next_focus = steps[idx]["title"]
        elif st_norm in ("done", "skipped") and auto_advance:
            if not any(s.get("status") == "in_progress" for s in steps):
                nxt = next((s for s in steps[idx + 1 :] if s.get("status") == "pending"), None)
                if nxt is None:
                    nxt = next((s for s in steps if s.get("status") == "pending"), None)
                if nxt is not None:
                    nxt["status"] = "in_progress"
                    next_focus = nxt["title"]
                else:
                    next_focus = "全部步骤已完成"
        elif st_norm == "failed":
            next_focus = steps[idx]["title"]

    return set_plan(
        session_id,
        steps,
        focus=next_focus,
        collapsed=cur.get("collapsed", False),
        run_id=run_id,
    )


_HOMEWORK_ANSWER_CHECK_RE = re.compile(
    r"算完了|做完了|写完了|帮我核|核对一下|看看对不对|对不对|批改|我的答案|答案如下|帮我改|对一下答案|帮我检查一下|帮我看下答案|这几[道题问]",
    re.I,
)
_EXPLICIT_WORKFLOW_VERB_RE = re.compile(
    r"先[^。\n]{1,20}再[^。\n]{1,20}最后|按步骤生成|分[三四五345]步(?:带我|帮我)|系统(?:啃完|梳理)|逐步带我",
    re.I,
)


def detect_multi_step_task(user_text: str) -> list[dict[str, Any]] | None:
    """从用户提问中确定性识别 3 步及以上复杂多步骤任务；单轮或 1–2 步轻巧问答及对答案消息严格返回 None。"""
    raw = str(user_text or "").strip()
    if not raw or raw.startswith("/tool "):
        return None
    # 剥离上传附件块与系统标签，只检查用户真实意图文本
    clean = re.sub(r"<uploaded_file[^>]*>[\s\S]*?(?:</uploaded_file>|$)", "", raw, flags=re.I).strip()
    if len(clean) < 10:
        return None
    # 普通做题/作业对答案消息（如“我算完了，帮我核对：(1)...(2)...(3)...(4)...”）不误触发 0/N 多步骤任务清单
    if (
        _HOMEWORK_ANSWER_CHECK_RE.search(clean)
        and not _EXPLICIT_WORKFLOW_VERB_RE.search(clean)
        and not _COMPLEX_MULTI_STEP_RE.search(clean)
    ):
        return None

    # 1. 优先解析显式列举的有序步骤（1. / 1、 / 第一步 ...）
    extracted: list[str] = []
    for m in _ENUM_LINE_RE.finditer(clean):
        title = " ".join(m.group(1).strip().strip("，,。；; ").split())[:80]
        if len(title) >= 2 and title not in extracted:
            extracted.append(title)
    if len(extracted) < MIN_ACTIVE_PLAN_STEPS:
        inline_hits: list[str] = []
        for m in _INLINE_ENUM_RE.finditer(clean):
            title = " ".join(m.group(1).strip().strip("，,。；; ").split())[:80]
            if len(title) >= 2 and title not in inline_hits:
                inline_hits.append(title)
        if len(inline_hits) > len(extracted):
            extracted = inline_hits

    if len(extracted) >= MIN_ACTIVE_PLAN_STEPS:
        return [
            {
                "id": f"step_{i + 1}",
                "title": t,
                "status": "in_progress" if i == 0 else "pending",
                "note": "",
            }
            for i, t in enumerate(extracted[:MAX_PLAN_STEPS])
        ]

    # 明确只问 1–2 步或一句简单解释：严格隐身
    if extracted or _LIGHTWEIGHT_HINT_RE.search(clean):
        return None

    # 2. 明确要求 3+ 步系统长任务（如“系统啃完这一章”“分4步带我做综合实战”）但未逐条列清单时生成标准 4 步骨架
    if _COMPLEX_MULTI_STEP_RE.search(clean):
        from ..util import extract_topic
        topic = extract_topic(clean, "本专题")[:24]
        defaults = [
            f"建立「{topic}」的核心定义与前置直觉",
            f"逐步推导「{topic}」的关键机制与公式",
            f"检验「{topic}」的边界条件与典型反例",
            f"完成「{topic}」综合实战与自测复盘",
        ]
        return [
            {
                "id": f"step_{i + 1}",
                "title": t,
                "status": "in_progress" if i == 0 else "pending",
                "note": "",
            }
            for i, t in enumerate(defaults)
        ]

    return None


__all__ = [
    "VALID_STATUSES",
    "MIN_ACTIVE_PLAN_STEPS",
    "MAX_PLAN_STEPS",
    "PLAN_SUMMARY_TAG_RE",
    "is_plan_active",
    "strip_plan_marker",
    "extract_plan_from_summary",
    "embed_plan_in_summary",
    "preserve_plan_in_summary",
    "get_plan",
    "set_plan",
    "update_step",
    "clear_plan",
    "restore_plan_from_payload",
    "detect_multi_step_task",
    "format_plan_anchor",
    "format_plan_tail_anchor",
]
