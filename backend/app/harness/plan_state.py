"""会话级结构化任务清单与实时焦点状态机（对标 Claude Code TodoWrite / Antigravity update_steps & update_focus）。

职责：
- 在复杂多步学习或本地项目实战中维护有序步骤清单（最多 12 步）与当前阶段焦点；
- 持久化在 `session["meta"]["plan_state"]` 中，跨历史压缩（Compaction）永不丢失；
- 在检查点恢复时自动附带未完成步骤锚点，防止长对话跑偏。
"""
from __future__ import annotations

from typing import Any

from .. import db
from . import sessions

VALID_STATUSES: tuple[str, ...] = ("pending", "in_progress", "done", "skipped", "failed")
MAX_PLAN_STEPS = 12


def _summarize(steps: list[dict[str, Any]]) -> dict[str, int]:
    counts = {st: 0 for st in VALID_STATUSES}
    for s in steps:
        st = s.get("status")
        if st in counts:
            counts[st] += 1
    return {"total": len(steps), **counts}


def get_plan(session_id: str | None) -> dict[str, Any]:
    if not session_id:
        return {"steps": [], "focus": "", "summary": _summarize([]), "updated": ""}
    s = sessions.get_session(session_id)
    raw = ((s or {}).get("meta") or {}).get("plan_state")
    if not isinstance(raw, dict):
        return {"steps": [], "focus": "", "summary": _summarize([]), "updated": ""}
    steps = [x for x in (raw.get("steps") or []) if isinstance(x, dict) and str(x.get("title") or "").strip()]
    return {
        "steps": steps,
        "focus": str(raw.get("focus") or ""),
        "summary": _summarize(steps),
        "updated": str(raw.get("updated") or ""),
    }


def set_plan(
    session_id: str,
    steps: list[dict[str, Any]] | None = None,
    *,
    focus: str | None = None,
) -> dict[str, Any]:
    """校验并持久化会话任务清单与实时焦点。"""
    s = sessions.get_session(session_id)
    if not s:
        raise ValueError(f"会话不存在: {session_id}")
    cur = get_plan(session_id)

    clean_steps: list[dict[str, Any]] = list(cur["steps"])
    if steps is not None:
        if not isinstance(steps, list):
            raise ValueError("steps 必须是数组")
        if len(steps) > MAX_PLAN_STEPS:
            raise ValueError(f"任务清单最多支持 {MAX_PLAN_STEPS} 步，请合并细碎步骤")
        parsed: list[dict[str, Any]] = []
        for idx, item in enumerate(steps):
            if not isinstance(item, dict):
                raise ValueError(f"第 {idx + 1} 步必须是对象 {{title, status}}")
            title = " ".join(str(item.get("title") or "").split())[:80]
            if not title:
                raise ValueError(f"第 {idx + 1} 步标题不能为空")
            status = str(item.get("status") or "pending").strip().lower()
            if status not in VALID_STATUSES:
                raise ValueError(f"第 {idx + 1} 步状态无效: {status}（可选 {', '.join(VALID_STATUSES)}）")
            parsed.append({
                "id": str(item.get("id") or f"step_{idx + 1}")[:24],
                "title": title,
                "status": status,
                "note": str(item.get("note") or "").strip()[:140],
            })
        clean_steps = parsed

    next_focus = cur["focus"] if focus is None else " ".join(str(focus or "").split())[:100]
    state = {
        "steps": clean_steps,
        "focus": next_focus,
        "updated": db.now(),
    }
    sessions.update_session(session_id, {"meta": {"plan_state": state}})
    return {**state, "summary": _summarize(clean_steps)}


def format_plan_anchor(plan: dict[str, Any] | None) -> str:
    """将尚未完结的任务清单格式化为紧凑锚点（供历史压缩检查点承接，避免长对话丢进度）。"""
    if not isinstance(plan, dict):
        return ""
    steps = [s for s in (plan.get("steps") or []) if isinstance(s, dict)]
    if not steps:
        return ""
    active = [s for s in steps if s.get("status") in ("in_progress", "pending", "failed")]
    if not active:
        return ""
    icons = {"done": "[✓]", "in_progress": "[→]", "pending": "[ ]", "skipped": "[-]", "failed": "[!]"}
    lines = [f"{icons.get(s.get('status', 'pending'), '[ ]')} {s['title']}" for s in steps[:8]]
    focus = str(plan.get("focus") or "").strip()
    head = f"- 当前任务清单进度（焦点：{focus}）：" if focus else "- 当前任务清单进度："
    return head + " | ".join(lines)


__all__ = ["VALID_STATUSES", "MAX_PLAN_STEPS", "get_plan", "set_plan", "format_plan_anchor"]
