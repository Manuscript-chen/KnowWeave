"""单轮运行文件/笔记快照与一键回滚（Run Checkpoints & Undo）。

在 AI 执行笔记写入（create_note / update_note / append_note / write_note_outline）
或练习区代码写入（write_practice_file）前记录原状态，支持按 run_id 一键撤销整轮修改。
同一轮对同一路径多次修改时，严格保留本轮首次写入前的原始快照。
"""
from __future__ import annotations

from typing import Any

from .. import db


def ensure_table() -> None:
    db.exec(
        """
        CREATE TABLE IF NOT EXISTS run_checkpoints (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            session_id TEXT,
            kind TEXT NOT NULL,
            path TEXT NOT NULL,
            existed INTEGER DEFAULT 0,
            before_content TEXT,
            tool_name TEXT,
            reverted INTEGER DEFAULT 0,
            created TEXT
        )
        """
    )
    db.exec("CREATE INDEX IF NOT EXISTS idx_run_checkpoints_run ON run_checkpoints(run_id)")


def _already_recorded(run_id: str, kind: str, path: str) -> bool:
    ensure_table()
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
    before_content = fp.read_text(encoding="utf-8", errors="replace") if existed else None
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


def list_run_checkpoints(run_id: str) -> list[dict[str, Any]]:
    if not run_id:
        return []
    ensure_table()
    rows = db.q(
        "SELECT id, run_id, session_id, kind, path, existed, tool_name, reverted, created "
        "FROM run_checkpoints WHERE run_id=? ORDER BY created ASC",
        (run_id,),
    )
    return [
        {
            "id": r["id"],
            "run_id": r["run_id"],
            "kind": r["kind"],
            "path": r["path"],
            "existed": bool(r["existed"]),
            "action": "updated" if r["existed"] else "created",
            "tool_name": r["tool_name"] or "",
            "reverted": bool(r["reverted"]),
            "created": r["created"],
        }
        for r in rows
    ]


def revert_run(run_id: str) -> dict[str, Any]:
    """一键回滚指定 run_id 的全部笔记与练习区代码改动。"""
    ensure_table()
    rows = db.q(
        "SELECT * FROM run_checkpoints WHERE run_id=? AND reverted=0 ORDER BY created DESC",
        (run_id,),
    )
    if not rows:
        return {"ok": False, "run_id": run_id, "restored": [], "deleted": [], "message": "本轮没有可撤回的文件或笔记修改。"}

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
                abs_str, _, disp_rel = path.partition("||")
                fp = Path(abs_str).resolve()
                label = disp_rel or fp.name
                if existed:
                    fp.parent.mkdir(parents=True, exist_ok=True)
                    fp.write_text(before, encoding="utf-8")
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
        "message": (
            f"已撤回本轮修改（恢复 {len(restored)} 项，移除新建 {len(deleted)} 项）"
            if not errors
            else f"部分撤回失败：{'；'.join(errors)}"
        ),
    }
