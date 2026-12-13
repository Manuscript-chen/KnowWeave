"""单轮运行文件/笔记快照与一键回滚（Run Checkpoints & Undo）。

在 AI 执行笔记写入（create_note / update_note / append_note / write_note_outline）
或练习区代码写入（write_practice_file）前记录原状态，支持按 run_id 一键撤销整轮修改。
同一轮对同一路径多次修改时，严格保留本轮首次写入前的原始快照。
"""
from __future__ import annotations

import base64
import json
from typing import Any

from .. import db

_RAW_BYTES_PREFIX = "__kw_b64__:"


def ensure_table() -> None:
    """Deprecated compatibility no-op: run_checkpoints is managed in app.db.MIGRATIONS."""
    db.conn()


def _already_recorded(run_id: str, kind: str, path: str) -> bool:
    row = db.q1(
        "SELECT id FROM run_checkpoints WHERE run_id=? AND kind=? AND path=? AND reverted=0",
        (run_id, kind, path),
    )
    return row is not None


def record_note_before(run_id: str | None, session_id: str | None, path: str, tool_name: str) -> None:
    if not run_id or not path:
        return
    if _already_recorded(run_id, "note", path):
        return
    from ..vault import store
    existing = store.read_note(path)
    existed = 1 if existing is not None else 0
    raw_content = (existing.get("content") if isinstance(existing, dict) else None) if existed else None
    db.insert(
        "run_checkpoints",
        {
            "id": db.new_id(),
            "run_id": run_id,
            "session_id": session_id or "",
            "kind": "note",
            "path": path,
            "existed": existed,
            "before_content": raw_content,
            "tool_name": tool_name,
            "reverted": 0,
            "created": db.now(),
        },
    )


def record_note_created(run_id: str | None, session_id: str | None, path: str, tool_name: str) -> None:
    if not run_id or not path:
        return
    if _already_recorded(run_id, "note", path):
        return
    db.insert(
        "run_checkpoints",
        {
            "id": db.new_id(),
            "run_id": run_id,
            "session_id": session_id or "",
            "kind": "note",
            "path": path,
            "existed": 0,
            "before_content": None,
            "tool_name": tool_name,
            "reverted": 0,
            "created": db.now(),
        },
    )


def record_practice_file_before(run_id: str | None, session_id: str | None, rel_path: str, tool_name: str) -> None:
    if not run_id or not rel_path:
        return
    from . import code_runner
    try:
        norm_rel = code_runner._norm_ws_rel(rel_path)
        full_path = (code_runner.workspace_root() / norm_rel).resolve()
    except Exception:  # noqa: BLE001
        return
    if _already_recorded(run_id, "practice_file", norm_rel):
        return
    existed = 1 if full_path.exists() and full_path.is_file() else 0
    before_content = full_path.read_text(encoding="utf-8", errors="replace") if existed else None
    db.insert(
        "run_checkpoints",
        {
            "id": db.new_id(),
            "run_id": run_id,
            "session_id": session_id or "",
            "kind": "practice_file",
            "path": norm_rel,
            "existed": existed,
            "before_content": before_content,
            "tool_name": tool_name,
            "reverted": 0,
            "created": db.now(),
        },
    )


def record_project_file_before(
    run_id: str | None,
    session_id: str | None,
    abs_path: str,
    rel_path: str,
    tool_name: str,
) -> None:
    if not run_id or not abs_path:
        return
    from pathlib import Path
    key_path = f"{abs_path}||{rel_path}"
    if _already_recorded(run_id, "project_file", key_path):
        return
    fp = Path(abs_path)
    existed = 1 if fp.exists() and fp.is_file() else 0
    before_content = (_RAW_BYTES_PREFIX + base64.b64encode(fp.read_bytes()).decode("ascii")) if existed else None
    db.insert(
        "run_checkpoints",
        {
            "id": db.new_id(),
            "run_id": run_id,
            "session_id": session_id or "",
            "kind": "project_file",
            "path": key_path,
            "existed": existed,
            "before_content": before_content,
            "tool_name": tool_name,
            "reverted": 0,
            "created": db.now(),
        },
    )


def record_plan_state_checkpoint(
    session_id: str | None,
    state: dict[str, Any] | None,
    *,
    run_id: str | None = None,
) -> None:
    """持久化一条计划状态机检查点到 run_checkpoints（kind='plan_state'，与文件回滚检查点隔离）。"""
    if not session_id:
        return
    eff_run_id = str(run_id or f"plan_{db.new_id()[:10]}")
    payload = json.dumps(state, ensure_ascii=False) if isinstance(state, dict) else ""
    db.insert(
        "run_checkpoints",
        {
            "id": db.new_id(),
            "run_id": eff_run_id,
            "session_id": session_id,
            "kind": "plan_state",
            "path": f"plan_state:{session_id}",
            "existed": 1 if isinstance(state, dict) else 0,
            "before_content": payload,
            "tool_name": "plan_state",
            "reverted": 0,
            "created": db.now(),
        },
    )
    old_rows = db.q(
        "SELECT id FROM run_checkpoints WHERE session_id=? AND kind='plan_state' ORDER BY created DESC, rowid DESC LIMIT -1 OFFSET 10",
        (session_id,),
    )
    for r in old_rows:
        db.exec("DELETE FROM run_checkpoints WHERE id=?", (r["id"],))


def get_latest_plan_checkpoint(session_id: str | None) -> dict[str, Any] | None:
    """读取指定会话最近一条未清空的计划状态机检查点。"""
    if not session_id:
        return None
    row = db.q1(
        "SELECT existed, before_content FROM run_checkpoints "
        "WHERE session_id=? AND kind='plan_state' ORDER BY created DESC, rowid DESC LIMIT 1",
        (session_id,),
    )
    if not row or not row.get("existed") or not row.get("before_content"):
        return None
    try:
        parsed = json.loads(row["before_content"])
        return parsed if isinstance(parsed, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _format_checkpoint_row(r: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(r["path"] or "")
    disp_path = raw_path
    if r["kind"] == "project_file" and "||" in raw_path:
        _, _, rel_part = raw_path.partition("||")
        disp_path = rel_part or raw_path
    return {
        "id": r["id"],
        "run_id": r["run_id"],
        "kind": r["kind"],
        "path": raw_path,
        "display_path": disp_path,
        "existed": bool(r["existed"]),
        "action": "updated" if r["existed"] else "created",
        "tool_name": r["tool_name"] or "",
        "reverted": bool(r["reverted"]),
        "created": r["created"],
    }


def list_run_checkpoints(run_id: str) -> list[dict[str, Any]]:
    if not run_id:
        return []
    rows = db.q(
        "SELECT id, run_id, session_id, kind, path, existed, tool_name, reverted, created "
        "FROM run_checkpoints WHERE run_id=? AND kind != 'plan_state' ORDER BY created ASC",
        (run_id,),
    )
    return [_format_checkpoint_row(r) for r in rows]


def list_session_checkpoints(session_id: str) -> dict[str, list[dict[str, Any]]]:
    """按 run_id 分组返回指定会话的全部文件/笔记可撤回检查点，保障页面刷新后一键撤回按钮持续可用。"""
    if not session_id:
        return {}
    rows = db.q(
        "SELECT id, run_id, session_id, kind, path, existed, tool_name, reverted, created "
        "FROM run_checkpoints WHERE session_id=? AND kind != 'plan_state' ORDER BY created ASC",
        (session_id,),
    )
    by_run: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_run.setdefault(r["run_id"], []).append(_format_checkpoint_row(r))
    return by_run


def revert_run(run_id: str) -> dict[str, Any]:
    """一键回滚指定 run_id 的全部笔记与练习区代码改动。"""
    rows = db.q(
        "SELECT * FROM run_checkpoints WHERE run_id=? AND reverted=0 AND kind != 'plan_state' ORDER BY created DESC",
        (run_id,),
    )
    if not rows:
        return {
            "ok": False,
            "run_id": run_id,
            "restored": [],
            "deleted": [],
            "notice_code": "ERR_CHECKPOINT_EMPTY",
            "params": {},
            "message": "ERR_CHECKPOINT_EMPTY",
        }

    from ..vault import store
    from . import code_runner

    restored: list[str] = []
    deleted: list[str] = []
    errors: list[str] = []

    for r in rows:
        kind = r["kind"]
        path = r["path"]
        existed = bool(r["existed"])
        before = r["before_content"] or ""
        try:
            if kind == "note":
                if existed:
                    store.write_note(path, before, origin="user")
                    restored.append(path)
                else:
                    store.delete_note(path)
                    deleted.append(path)
            elif kind == "practice_file":
                if existed:
                    code_runner.write_workspace_file(path, before)
                    restored.append(path)
                else:
                    norm_rel = code_runner._norm_ws_rel(path)
                    fp = (code_runner.workspace_root() / norm_rel).resolve()
                    if fp.exists() and fp.is_file():
                        fp.unlink()
                    deleted.append(path)
            elif kind == "project_file":
                from pathlib import Path
                from ..errors import DomainPermissionError
                from . import permissions, project_workspace, sessions
                abs_str, _, disp_rel = path.partition("||")
                raw_fp = Path(abs_str)
                fp = raw_fp.resolve()
                label = disp_rel or fp.name
                sens_det = (
                    permissions.check_sensitive_path_detail(disp_rel)
                    or permissions.check_sensitive_path_detail(str(raw_fp))
                    or permissions.check_sensitive_path_detail(str(fp))
                )
                if sens_det:
                    raise DomainPermissionError(sens_det[0], params=sens_det[1])
                sess = sessions.get_session(r.get("session_id") or "")
                sess_settings = (sess.get("settings") or {}) if isinstance(sess, dict) else {}
                bound_root_raw = str(
                    sess_settings.get("project_root")
                    or ((sess_settings.get("project_workspace") or {}).get("root_path") if isinstance(sess_settings.get("project_workspace"), dict) else "")
                    or ""
                ).strip()
                if not bound_root_raw:
                    raise DomainPermissionError("ERR_PROJECT_UNBOUND")
                bound_root = Path(bound_root_raw).resolve()
                if not bound_root.exists() or not bound_root.is_dir():
                    raise DomainPermissionError("ERR_PROJECT_UNBOUND")
                if fp == bound_root or not fp.is_relative_to(bound_root):
                    raise DomainPermissionError("ERR_PROJECT_PATH_OUTSIDE", params={"path": label})
                # Check EVERY ancestor component from raw_fp up to bound_root (inclusive of leaf) for symlinks/junctions
                cur_chk = raw_fp
                while True:
                    if project_workspace._is_reparse_or_link(cur_chk):
                        raise DomainPermissionError("ERR_CHECKPOINT_SYMLINK_BLOCKED", params={"path": label})
                    try:
                        if cur_chk.resolve() == bound_root:
                            break
                    except OSError:
                        raise DomainPermissionError("ERR_CHECKPOINT_SYMLINK_BLOCKED", params={"path": label}) from None
                    parent_chk = cur_chk.parent
                    if parent_chk == cur_chk:
                        raise DomainPermissionError("ERR_PROJECT_PATH_OUTSIDE", params={"path": label})
                    cur_chk = parent_chk
                if disp_rel:
                    _, checked_fp = project_workspace._resolve_project_rel(bound_root, disp_rel)
                    if checked_fp != fp:
                        raise DomainPermissionError("ERR_PROJECT_PATH_OUTSIDE", params={"path": label})
                if existed:
                    fp.parent.mkdir(parents=True, exist_ok=True)
                    if isinstance(before, str) and before.startswith(_RAW_BYTES_PREFIX):
                        raw_bytes = base64.b64decode(before[len(_RAW_BYTES_PREFIX):].encode("ascii"))
                        fp.write_bytes(raw_bytes)
                    else:
                        fp.write_bytes(before.encode("utf-8"))
                    restored.append(label)
                else:
                    if fp.exists() and fp.is_file():
                        fp.unlink()
                    deleted.append(label)
            db.update("run_checkpoints", "id", r["id"], {"reverted": 1})
        except Exception as e:  # noqa: BLE001
            errors.append(f"{path}: {e}")

    return {
        "ok": len(errors) == 0,
        "run_id": run_id,
        "restored": restored,
        "deleted": deleted,
        "count": len(restored) + len(deleted),
        "errors": errors,
        "notice_code": "ERR_CHECKPOINT_REVERTED" if not errors else "ERR_CHECKPOINT_REVERT_PARTIAL",
        "params": (
            {"restored": len(restored), "deleted": len(deleted)}
            if not errors
            else {"reason": "; ".join(errors)}
        ),
        "message": "ERR_CHECKPOINT_REVERTED" if not errors else "ERR_CHECKPOINT_REVERT_PARTIAL",
    }
