"""单会话隔离的本地项目工作区引擎（Per-Session Project Mode Workspace）。

设计边界（ADR 0003）：
- 彻底取消全局共享工程目录绑定，所有项目挂载严格收敛至单次「工程项目模式对话（Project Mode Session）」的 `sessions.settings`；
- 普通教学/刷题/精读/费曼/自由会话默认隐藏工程控件且权限层 100% 拒绝任何工程目录读写；
- 不可绕过的敏感路径硬墙（`.env` / `.env.*` / `secrets.json` / `secrets.dpapi` / 私钥证书 / `.git/**` / `.ssh/**`），涵盖直接访问、目录枚举、全文搜索、路径穿越与符号链接解析；
- 带行号分段文件读取、精准局部修改（带统一 Diff 与字节级一键撤回检查点）与受控项目校验命令执行。
"""
from __future__ import annotations

import difflib
import hashlib
import os
import posixpath
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .. import config, db
from . import code_runner, permissions, sessions

RECENT_KEY = "recent_project_workspaces"

TEACH_MODES = ("co_build", "explain_only", "direct")
APPROVAL_TIERS = ("ask", "allow_session")
NON_PROJECT_STUDY_MODES: frozenset[str] = frozenset({
    "tutor", "feynman", "quiz", "reading", "exam", "quiz_readonly",
})

IGNORED_DIRS: frozenset[str] = frozenset({
    ".git", ".svn", ".hg", ".ssh", ".idea", ".vscode", ".vs",
    "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    ".venv", "venv", "env", ".tox", "site-packages",
    "dist", "build", "out", "target", "bin", "obj", ".gradle", ".next", ".nuxt",
    "coverage", ".cache", ".parcel-cache", ".turbo", "Pods",
})

IGNORED_FILE_EXTS: frozenset[str] = frozenset({
    ".pyc", ".pyo", ".pyd", ".so", ".dll", ".dylib", ".exe", ".o", ".obj", ".a", ".lib",
    ".class", ".jar", ".war", ".apk", ".aab", ".ipa", ".dmg", ".iso", ".bin", ".elf", ".hex",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".mp3", ".mp4", ".wav", ".avi", ".mov",
    ".zip", ".tar", ".gz", ".7z", ".rar", ".pdf", ".woff", ".woff2", ".ttf", ".eot", ".db", ".sqlite", ".sqlite3",
    ".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".dpapi",
})

MAX_READ_FILE_BYTES = 512 * 1024  # 512 KB
MAX_SEARCH_FILE_BYTES = 384 * 1024
MAX_TREE_FILES = 1200

# 禁止绑定的危险系统根目录
_BLOCKED_WINDOWS_DIRS = {
    "windows", "program files", "program files (x86)", "programdata", "system volume information", "$recycle.bin",
}
_BLOCKED_POSIX_DIRS = {"/", "/etc", "/usr", "/bin", "/sbin", "/var", "/proc", "/sys", "/dev", "/boot", "/root", "/System", "/Library"}


def _is_forbidden_root(p: Path, *, allow_uploaded_session_id: str | None = None) -> tuple[str, dict[str, Any]] | None:
    resolved = p.resolve()
    raw = str(resolved)
    if resolved == resolved.parent:
        return "ERR_PROJECT_ROOT_FORBIDDEN", {"path": raw}
    try:
        home_root = Path.home().resolve()
        if resolved == home_root:
            return "ERR_PROJECT_SYSTEM_DIR_FORBIDDEN", {"path": raw}
    except Exception:  # noqa: BLE001
        pass
    try:
        vault_root = config.vault_dir().resolve()
        if resolved == vault_root or resolved.is_relative_to(vault_root):
            return "ERR_PROJECT_SYSTEM_DIR_FORBIDDEN", {"path": raw}
    except Exception:  # noqa: BLE001
        pass
    try:
        data_root = config.data_dir().resolve()
        if resolved == data_root or resolved.is_relative_to(data_root):
            is_valid_upload = False
            if allow_uploaded_session_id:
                safe_sid = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(allow_uploaded_session_id).strip())[:32]
                if safe_sid:
                    sess_uploads_root = (data_root / "project_uploads" / safe_sid).resolve()
                    is_valid_upload = resolved != sess_uploads_root and resolved.is_relative_to(sess_uploads_root)
            if not is_valid_upload:
                return "ERR_PROJECT_SYSTEM_DIR_FORBIDDEN", {"path": raw}
    except Exception:  # noqa: BLE001
        pass
    if os.name == "nt":
        parts = [x.lower() for x in resolved.parts]
        if len(parts) >= 2 and parts[1] in _BLOCKED_WINDOWS_DIRS:
            return "ERR_PROJECT_SYSTEM_DIR_FORBIDDEN", {"path": raw}
    else:
        raw_low = raw.lower()
        for bad in _BLOCKED_POSIX_DIRS:
            bad_low = bad.lower()
            if raw_low == bad_low or (bad_low != "/" and raw_low.startswith(bad_low + "/")):
                return "ERR_PROJECT_SYSTEM_DIR_FORBIDDEN", {"path": raw}
    return None


def _normalize_teach_mode(mode: str | None) -> str:
    m = str(mode or "co_build").strip().lower()
    return m if m in TEACH_MODES else "co_build"


def _normalize_approval_tier(tier: str | None) -> str:
    t = str(tier or "ask").strip().lower()
    return t if t in APPROVAL_TIERS else "ask"


def _normalize_mounted_files(files: list[str] | None) -> list[str]:
    if not isinstance(files, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in files[:200]:
        raw = str(item or "").strip().replace("\\", "/").lstrip("/")
        if not raw or permissions.check_sensitive_path(raw):
            continue
        norm = posixpath.normpath(raw)
        if norm in ("", ".") or norm.startswith("..") or "/../" in f"/{norm}/":
            continue
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def is_project_mode_session(session: dict[str, Any] | None, *, mode_override: str | None = None) -> bool:
    """判定指定会话是否显式开启了单会话工程项目模式（以 mode == 'project' 为唯一权威真源）。"""
    if not isinstance(session, dict):
        return False
    m = str(mode_override or session.get("mode") or "chat").strip().lower()
    return m == "project"


def get_session_project_guard(session_id: str | None, *, mode: str | None = None) -> dict[str, Any]:
    """供权限层与工具层统一调用的单会话工程模式守卫（绝不回退任何全局共享工作区）。"""
    sid = str(session_id or "").strip()
    if not sid:
        return {
            "allowed": False,
            "source": "project_mode_isolation",
            "error_code": "ERR_PROJECT_SESSION_REQUIRED",
            "params": {},
            "reason": "ERR_PROJECT_SESSION_REQUIRED",
        }
    sess = sessions.get_session(sid)
    if not sess:
        return {
            "allowed": False,
            "source": "project_mode_isolation",
            "error_code": "ERR_CHAT_SESSION_NOT_FOUND",
            "params": {"session_id": sid},
            "reason": "ERR_CHAT_SESSION_NOT_FOUND",
        }
    eff_mode = str(mode or sess.get("mode") or "chat").strip().lower()
    if not is_project_mode_session(sess, mode_override=eff_mode):
        return {
            "allowed": False,
            "source": "project_mode_isolation",
            "error_code": "ERR_PROJECT_MODE_REQUIRED",
            "params": {"mode": eff_mode},
            "reason": "ERR_PROJECT_MODE_REQUIRED",
        }
    proj = get_active_project(sid)
    if not proj:
        return {
            "allowed": False,
            "source": "project_unbound",
            "error_code": "ERR_PROJECT_UNBOUND",
            "params": {},
            "reason": "ERR_PROJECT_UNBOUND",
        }
    return {
        "allowed": True,
        "source": "project_mode_session",
        "reason": None,
        "project": proj,
        "teach_mode": proj["teach_mode"],
        "approval_tier": proj["approval_tier"],
    }


def get_active_project(session_id: str | None = None) -> dict[str, Any] | None:
    """获取指定工程项目模式会话绑定的本地目录；绝不读取或回退任何旧全局共享配置。"""
    sid = str(session_id or "").strip()
    if not sid:
        return None
    sess = sessions.get_session(sid)
    if not sess or not is_project_mode_session(sess):
        return None
    s_settings = sess.get("settings") or {}
    if not isinstance(s_settings, dict):
        return None
    raw = s_settings.get("project_workspace")
    root_str = ""
    if isinstance(raw, dict):
        root_str = str(raw.get("root_path") or "").strip()
    if not root_str:
        root_str = str(s_settings.get("project_root") or "").strip()
    if not root_str:
        return None
    p = Path(root_str)
    if not p.exists() or not p.is_dir():
        return None
    raw_dict = raw if isinstance(raw, dict) else {}
    allow_up_sid = sid if str(raw_dict.get("source") or "") == "uploaded" else None
    if _is_forbidden_root(p, allow_uploaded_session_id=allow_up_sid):
        return None
    tier = _normalize_approval_tier(s_settings.get("project_approval_tier") or raw_dict.get("approval_tier"))
    return {
        "session_id": sid,
        "root_path": str(p.resolve()),
        "name": str(raw_dict.get("name") or p.resolve().name or "我的项目"),
        "teach_mode": _normalize_teach_mode(raw_dict.get("teach_mode")),
        "source": str(raw_dict.get("source") or "local"),
        "bound_at": str(raw_dict.get("bound_at") or ""),
        "mounted_files": _normalize_mounted_files(raw_dict.get("mounted_files") or s_settings.get("project_mounted_files")),
        "approval_tier": tier,
    }


def list_recent_projects() -> list[dict[str, Any]]:
    """仅供 UI 快速选目录的最近路径历史清单（不构成任何活动项目绑定或默认回退）。"""
    raw = db.get_setting(RECENT_KEY, [])
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        rp = str(item.get("root_path") or "").strip()
        if not rp or rp in seen:
            continue
        p = Path(rp)
        if p.exists() and p.is_dir() and not _is_forbidden_root(p):
            seen.add(rp)
            out.append({
                "root_path": str(p.resolve()),
                "name": str(item.get("name") or p.resolve().name),
                "teach_mode": _normalize_teach_mode(item.get("teach_mode")),
                "bound_at": str(item.get("bound_at") or ""),
            })
        if len(out) >= 8:
            break
    return out


def bind_project(
    root_path: str,
    teach_mode: str = "co_build",
    name: str = "",
    source: str = "local",
    *,
    session_id: str | None = None,
    enable_project_mode: bool = False,
    mounted_files: list[str] | None = None,
    _allow_uploaded_dir: bool = False,
) -> dict[str, Any]:
    """将本地项目目录严格绑定至指定单次工程项目模式会话（禁止全局绑定）。"""
    from ..errors import DomainPermissionError, DomainValueError
    sid = str(session_id or "").strip()
    if not sid:
        raise DomainValueError("ERR_PROJECT_SESSION_REQUIRED")
    sess = sessions.get_session(sid)
    if not sess:
        raise DomainValueError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})

    cur_mode = str(sess.get("mode") or "chat").strip().lower()
    if cur_mode in NON_PROJECT_STUDY_MODES:
        raise DomainPermissionError("ERR_PROJECT_MODE_REQUIRED", params={"mode": cur_mode})
    if not is_project_mode_session(sess):
        if not enable_project_mode:
            raise DomainPermissionError("ERR_PROJECT_MODE_REQUIRED", params={"mode": cur_mode})

    raw = str(root_path or "").strip().strip('"').strip("'")
    if not raw:
        raise DomainValueError("ERR_PROJECT_ROOT_EMPTY")
    p = Path(raw).expanduser()
    if not p.exists():
        raise DomainValueError("ERR_PROJECT_DIR_NOT_FOUND", params={"path": raw})
    if not p.is_dir():
        raise DomainValueError("ERR_PROJECT_PATH_NOT_DIR", params={"path": raw})
    err = _is_forbidden_root(p, allow_uploaded_session_id=(sid if _allow_uploaded_dir else None))
    if err:
        raise DomainValueError(err[0], params=err[1])

    resolved = p.resolve()
    tmode = _normalize_teach_mode(teach_mode)
    proj_name = (name or "").strip() or resolved.name or "我的项目"
    now = db.now()
    clean_mounted = _normalize_mounted_files(mounted_files)
    prev_settings = dict(sess.get("settings") or {})
    tier = _normalize_approval_tier(prev_settings.get("project_approval_tier"))
    rec = {
        "root_path": str(resolved),
        "name": proj_name,
        "teach_mode": tmode,
        "source": source or "local",
        "bound_at": now,
        "mounted_files": clean_mounted,
    }
    next_settings = {
        **prev_settings,
        "project_mode": True,
        "project_root": str(resolved),
        "project_workspace": rec,
        "project_mounted_files": clean_mounted,
        "project_approval_tier": tier,
    }
    patch: dict[str, Any] = {"settings": next_settings}
    if cur_mode != "project" and enable_project_mode:
        patch["mode"] = "project"
    sessions.update_session(sid, patch)

    recents = [r for r in list_recent_projects() if r["root_path"] != rec["root_path"]]
    recents.insert(0, {
        "root_path": rec["root_path"],
        "name": rec["name"],
        "teach_mode": rec["teach_mode"],
        "bound_at": rec["bound_at"],
    })
    db.set_setting(RECENT_KEY, recents[:8])
    return get_project_status(sid)


def update_session_project(
    session_id: str | None,
    *,
    teach_mode: str | None = None,
    mounted_files: list[str] | None = None,
    approval_tier: str | None = None,
) -> dict[str, Any]:
    """更新指定工程项目会话的协作教学方式、挂载文件子集或本会话审批档位。"""
    from ..errors import DomainPermissionError, DomainValueError
    sid = str(session_id or "").strip()
    if not sid:
        raise DomainValueError("ERR_PROJECT_SESSION_REQUIRED")
    sess = sessions.get_session(sid)
    if not sess or not is_project_mode_session(sess):
        raise DomainPermissionError("ERR_PROJECT_MODE_REQUIRED", params={"mode": str((sess or {}).get("mode") or "chat")})
    cur = get_active_project(sid)
    if not cur:
        raise DomainValueError("ERR_PROJECT_UNBOUND")
    next_settings = dict(sess.get("settings") or {})
    pw = dict(next_settings.get("project_workspace") or {})
    pw["root_path"] = cur["root_path"]
    pw["name"] = cur["name"]
    pw["source"] = cur["source"]
    pw["bound_at"] = cur["bound_at"]
    if teach_mode is not None:
        pw["teach_mode"] = _normalize_teach_mode(teach_mode)
    else:
        pw["teach_mode"] = cur["teach_mode"]
    if mounted_files is not None:
        clean_m = _normalize_mounted_files(mounted_files)
        pw["mounted_files"] = clean_m
        next_settings["project_mounted_files"] = clean_m
    if approval_tier is not None:
        next_tier = _normalize_approval_tier(approval_tier)
        next_settings["project_approval_tier"] = next_tier
        if next_tier == "ask":
            permissions.clear_session_grants(sid)
    next_settings["project_workspace"] = pw
    next_settings["project_root"] = cur["root_path"]
    next_settings["project_mode"] = True
    sessions.update_session(sid, {"settings": next_settings})
    return get_project_status(sid)


def update_teach_mode(teach_mode: str, *, session_id: str | None = None) -> dict[str, Any]:
    return update_session_project(session_id, teach_mode=teach_mode)


def set_session_approval_tier(session_id: str | None, tier: str) -> str:
    """设置单次会话的项目写盘审批档位（ask | allow_session），绝不跨会话泄漏。"""
    sid = str(session_id or "").strip()
    norm = _normalize_approval_tier(tier)
    if not sid:
        return norm
    sess = sessions.get_session(sid)
    if not sess:
        return norm
    next_settings = dict(sess.get("settings") or {})
    next_settings["project_approval_tier"] = norm
    sessions.update_session(sid, {"settings": next_settings})
    if norm == "ask":
        permissions.clear_session_grants(sid)
    return norm


def unbind_project(*, session_id: str | None = None) -> dict[str, Any]:
    from ..errors import DomainValueError
    sid = str(session_id or "").strip()
    if not sid:
        raise DomainValueError("ERR_PROJECT_SESSION_REQUIRED")
    sess = sessions.get_session(sid)
    if not sess:
        raise DomainValueError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    next_settings = dict(sess.get("settings") or {})
    next_settings.pop("project_workspace", None)
    next_settings.pop("project_root", None)
    next_settings.pop("project_mounted_files", None)
    next_settings["project_approval_tier"] = "ask"
    permissions.clear_session_grants(sid)
    sessions.update_session(sid, {"settings": next_settings})
    return get_project_status(sid)


def _require_project_root(session_id: str | None) -> tuple[Path, dict[str, Any]]:
    from ..errors import DomainPermissionError, DomainValueError
    guard = get_session_project_guard(session_id)
    if not guard.get("allowed"):
        raise DomainPermissionError(
            str(guard.get("error_code") or "ERR_PROJECT_ACCESS_DENIED"),
            params=guard.get("params") if isinstance(guard.get("params"), dict) else None,
        )
    cur = guard["project"]
    root = Path(cur["root_path"]).resolve()
    if not root.exists() or not root.is_dir():
        raise DomainValueError("ERR_PROJECT_DIR_MISSING", params={"path": str(cur["root_path"])})
    return root, cur


def _is_reparse_or_link(p: Path) -> bool:
    """兼容 POSIX symlink 与 Windows NTFS Junction（Python 3.12+ is_junction）。"""
    try:
        if p.is_symlink():
            return True
        is_junc = getattr(p, "is_junction", None)
        if callable(is_junc) and is_junc():
            return True
    except OSError:
        return True
    return False


def _is_safe_link_target(root: Path, p: Path) -> bool:
    """校验符号链接/NTFS Junction 目标位于项目根目录内且未指向任何敏感路径。"""
    if not _is_reparse_or_link(p):
        return True
    try:
        resolved = p.resolve()
        if not resolved.is_relative_to(root):
            return False
        rel = resolved.relative_to(root).as_posix()
        return not (permissions.check_sensitive_path(rel) or permissions.check_sensitive_path(resolved.name))
    except Exception:  # noqa: BLE001
        return False


def _resolve_project_rel(root: Path, rel_path: str) -> tuple[str, Path]:
    """解析并强校验项目内相对路径：阻断路径穿越、符号链接逃逸及所有敏感路径。"""
    from ..errors import DomainPermissionError, DomainValueError
    raw_orig = str(rel_path or "").strip()
    if not raw_orig:
        raise DomainValueError("ERR_PROJECT_PATH_EMPTY")
    if "\x00" in raw_orig:
        raise DomainPermissionError("ERR_PROJECT_PATH_NULL_BYTE")

    # Step 1: 磁盘接触前先按词法拦截敏感路径（含混合斜杠、大小写与 .git/.. 绕过）
    sens_det = permissions.check_sensitive_path_detail(raw_orig)
    if sens_det:
        raise DomainPermissionError(sens_det[0], params=sens_det[1])

    # 拦截绝对路径 / Windows 盘符路径 / NTFS 备用数据流（如 C:\..., //server/..., .env:$DATA）
    if ":" in raw_orig or raw_orig.startswith(("/", "\\")):
        raise DomainPermissionError("ERR_PROJECT_PATH_ABSOLUTE", params={"path": rel_path})

    slashed = raw_orig.replace("\\", "/")
    raw_parts = [p for p in slashed.split("/") if p]
    if ".." in raw_parts:
        raise DomainValueError("ERR_PROJECT_PATH_TRAVERSAL", params={"path": rel_path})

    norm = posixpath.normpath(slashed)
    if norm in ("", ".") or norm.startswith("..") or "/../" in f"/{norm}/":
        raise DomainValueError("ERR_PROJECT_PATH_INVALID", params={"path": rel_path})

    sens_norm = permissions.check_sensitive_path_detail(norm)
    if sens_norm:
        raise DomainPermissionError(sens_norm[0], params=sens_norm[1])

    # Step 2: 逐段与最终真实路径解析（防 symlink 指向 .env / .git / 外部目录）
    root_resolved = root.resolve()
    candidate = root_resolved / norm
    cur_walk = root_resolved
    for seg in norm.split("/"):
        cur_walk = cur_walk / seg
        if _is_reparse_or_link(cur_walk):
            target_resolved = cur_walk.resolve()
            if target_resolved != root_resolved and not target_resolved.is_relative_to(root_resolved):
                raise DomainPermissionError("ERR_PROJECT_SYMLINK_ESCAPE", params={"path": rel_path})
            rel_t = target_resolved.relative_to(root_resolved).as_posix()
            sens_sym = permissions.check_sensitive_path_detail(rel_t) or permissions.check_sensitive_path_detail(str(target_resolved))
            if sens_sym:
                raise DomainPermissionError(sens_sym[0], params=sens_sym[1])

    full = candidate.resolve()
    if full != root_resolved and not full.is_relative_to(root_resolved):
        raise DomainValueError("ERR_PROJECT_PATH_OUTSIDE", params={"path": rel_path})
    resolved_rel = full.relative_to(root_resolved).as_posix() if full != root_resolved else ""
    if resolved_rel:
        sens_real = permissions.check_sensitive_path_detail(resolved_rel) or permissions.check_sensitive_path_detail(full.name)
        if sens_real:
            raise DomainPermissionError(sens_real[0], params=sens_real[1])
    return norm, full


def check_project_path_boundary(root_path: str | Path, rel_path: str) -> str | None:
    """供权限层复用的路径越界/符号链接/敏感目标预检（返回拒绝原因，安全则返回 None）。"""
    if not str(rel_path or "").strip():
        return None
    try:
        _resolve_project_rel(Path(root_path), rel_path)
        return None
    except (PermissionError, ValueError) as e:
        return str(e)


def _detect_stack(files: list[dict[str, Any]]) -> list[str]:
    names = {posixpath.basename(f["path"]).lower() for f in files}
    exts = {posixpath.splitext(f["path"].lower())[1] for f in files}
    stacks: list[str] = []
    if "cmakelists.txt" in names or "makefile" in names or ".c" in exts or ".cpp" in exts or ".h" in exts:
        if any("stm32" in f["path"].lower() or "freertos" in f["path"].lower() or "hal" in f["path"].lower() or f["path"].lower().endswith(".ioc") for f in files):
            stacks.append("嵌入式 C/C++ (STM32/RTOS)")
        else:
            stacks.append("C / C++")
    if "pyproject.toml" in names or "requirements.txt" in names or ".py" in exts:
        stacks.append("Python")
    if "package.json" in names or ".ts" in exts or ".tsx" in exts or ".js" in exts:
        stacks.append("JavaScript / TypeScript")
    if "cargo.toml" in names or ".rs" in exts:
        stacks.append("Rust")
    if "go.mod" in names or ".go" in exts:
        stacks.append("Go")
    if "pom.xml" in names or "build.gradle" in names or ".java" in exts:
        stacks.append("Java / Gradle")
    if ".v" in exts or ".sv" in exts or ".vhd" in exts:
        stacks.append("Verilog / FPGA")
    if ".sql" in exts:
        stacks.append("SQL")
    return stacks[:5]


def list_project_files(
    subdir: str = "",
    query: str = "",
    max_files: int = 300,
    *,
    session_id: str | None = None,
) -> dict[str, Any]:
    root, proj = _require_project_root(session_id)
    base = root
    norm_sub = ""
    if (subdir or "").strip():
        norm_sub, base = _resolve_project_rel(root, subdir)
        if not base.is_dir():
            from ..errors import DomainValueError
            raise DomainValueError("ERR_PROJECT_SUBDIR_NOT_FOUND", params={"subdir": subdir})

    q_raw = (query or "").strip()
    if q_raw:
        sens_q = permissions.check_sensitive_path_detail(q_raw)
        if sens_q:
            from ..errors import DomainPermissionError
            raise DomainPermissionError(sens_q[0], params=sens_q[1])
    q_low = q_raw.lower()
    cap = max(1, min(int(max_files or 300), MAX_TREE_FILES))
    files: list[dict[str, Any]] = []
    dirs_seen: list[str] = []
    truncated = False

    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        clean_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in IGNORED_DIRS or d.startswith(".") or permissions.check_sensitive_path(d):
                continue
            if not _is_safe_link_target(root, Path(dirpath) / d):
                continue
            clean_dirs.append(d)
        dirnames[:] = clean_dirs
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        if rel_dir not in ("", "."):
            dirs_seen.append(rel_dir)
        for fn in sorted(filenames):
            if fn.startswith(".") and fn not in (".gitignore", ".editorconfig"):
                continue
            rel = fn if rel_dir in ("", ".") else f"{rel_dir}/{fn}"
            if permissions.check_sensitive_path(rel):
                continue
            ext = posixpath.splitext(fn.lower())[1]
            if ext in IGNORED_FILE_EXTS:
                continue
            fp = Path(dirpath) / fn
            if not _is_safe_link_target(root, fp):
                continue
            if q_low and q_low not in rel.lower():
                continue
            try:
                st = fp.stat()
            except OSError:
                continue
            files.append({
                "path": rel,
                "size": st.st_size,
                "language": code_runner.detect_lang_from_path(rel),
                "updated_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
            })
            if len(files) >= cap:
                truncated = True
                break
        if truncated:
            break

    return {
        "session_id": proj["session_id"],
        "project": proj,
        "subdir": norm_sub,
        "files": files,
        "dirs": dirs_seen[:200],
        "count": len(files),
        "truncated": truncated,
        "stack": _detect_stack(files),
    }


def _read_text_safe(fp: Path) -> str:
    raw = fp.read_bytes()
    if b"\x00" in raw[:4096]:
        from ..errors import DomainValueError
        raise DomainValueError("ERR_PROJECT_BINARY_FILE", params={"filename": fp.name})
    if len(raw) > MAX_READ_FILE_BYTES:
        raw = raw[:MAX_READ_FILE_BYTES]
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def read_project_file(
    rel_path: str,
    start_line: int = 1,
    end_line: int | None = None,
    with_line_numbers: bool = True,
    *,
    session_id: str | None = None,
) -> dict[str, Any]:
    root, proj = _require_project_root(session_id)
    norm, fp = _resolve_project_rel(root, rel_path)
    if not fp.is_file():
        from ..errors import DomainFileNotFoundError
        raise DomainFileNotFoundError("ERR_PROJECT_FILE_NOT_FOUND", params={"path": norm})
    text = _read_text_safe(fp).replace("\r\n", "\n")
    all_lines = text.split("\n")
    total = len(all_lines)
    s = max(1, int(start_line or 1))
    default_span = 260
    e = min(total, int(end_line) if end_line else (s + default_span - 1))
    if e < s:
        e = min(total, s + default_span - 1)
    if (e - s + 1) > 400:
        e = min(total, s + 399)
    sliced = all_lines[s - 1:e]
    numbered = "\n".join(f"{s + i:4d} | {ln}" for i, ln in enumerate(sliced))
    if e < total:
        numbered += f"\n... (共 {total} 行，当前显示第 {s}-{e} 行，可传 start_line={e + 1} 继续查看)"
    return {
        "session_id": proj["session_id"],
        "project": proj["name"],
        "path": norm,
        "language": code_runner.detect_lang_from_path(norm, text[:1200]),
        "total_lines": total,
        "start_line": s,
        "end_line": e,
        "content": "\n".join(sliced),
        "numbered": numbered if with_line_numbers else "\n".join(sliced),
    }


def search_project(
    query: str,
    subdir: str = "",
    is_regex: bool = False,
    max_matches: int = 40,
    *,
    session_id: str | None = None,
) -> dict[str, Any]:
    root, proj = _require_project_root(session_id)
    q = str(query or "").strip()
    if not q:
        from ..errors import DomainValueError
        raise DomainValueError("ERR_PROJECT_SEARCH_EMPTY")
    if len(q) > 256:
        from ..errors import DomainValueError
        raise DomainValueError("ERR_VALIDATION", params={"reason": "search query exceeds 256 characters"})
    try:
        pattern = re.compile(q if is_regex else re.escape(q), re.I)
    except re.error as exc:
        from ..errors import DomainValueError
        raise DomainValueError("ERR_VALIDATION", params={"reason": f"invalid regex pattern: {exc}"}) from None

    listing = list_project_files(subdir=subdir, max_files=MAX_TREE_FILES, session_id=session_id)
    cap = max(1, min(int(max_matches or 40), 100))
    matches: list[dict[str, Any]] = []
    scanned = 0

    for f in listing["files"]:
        if int(f.get("size") or 0) > MAX_SEARCH_FILE_BYTES:
            continue
        try:
            _, fp = _resolve_project_rel(root, f["path"])
            txt = _read_text_safe(fp)
        except Exception:  # noqa: BLE001
            continue
        scanned += 1
        for lineno, line in enumerate(txt.splitlines(), 1):
            if pattern.search(line):
                matches.append({
                    "path": f["path"],
                    "line": lineno,
                    "text": line.strip()[:220],
                })
                if len(matches) >= cap:
                    break
        if len(matches) >= cap:
            break

    return {
        "session_id": proj["session_id"],
        "project": proj["name"],
        "query": q,
        "scanned_files": scanned,
        "matches": matches,
        "truncated": len(matches) >= cap,
    }


def _compute_edit_plan(
    root: Path,
    proj: dict[str, Any],
    rel_path: str,
    *,
    content: str | None = None,
    target: str | None = None,
    replacement: str | None = None,
    reason: str = "",
) -> dict[str, Any]:
    """纯只读计算文件改动计划与结构化红绿 Diff（零磁盘写入）。"""
    from ..errors import DomainFileNotFoundError, DomainPermissionError, DomainValueError
    if proj["teach_mode"] == "explain_only":
        raise DomainPermissionError("ERR_PROJECT_READONLY_EDIT")
    norm, fp = _resolve_project_rel(root, rel_path)
    existed = fp.is_file()
    raw_before = fp.read_bytes() if existed else b""
    before_sha256 = hashlib.sha256(raw_before).hexdigest() if existed else None
    has_crlf = b"\r\n" in raw_before
    old_text = _read_text_safe(fp).replace("\r\n", "\n") if existed else ""

    if target is not None and target != "":
        if not existed:
            raise DomainFileNotFoundError("ERR_PROJECT_FILE_NOT_FOUND", params={"path": norm})
        norm_target = target.replace("\r\n", "\n")
        norm_repl = (replacement or "").replace("\r\n", "\n")
        hits = old_text.count(norm_target)
        if hits == 0:
            raise DomainValueError("ERR_PROJECT_PATCH_TARGET_MISSING", params={"path": norm})
        if hits > 1:
            raise DomainValueError("ERR_PROJECT_PATCH_TARGET_AMBIGUOUS", params={"path": norm, "hits": hits})
        new_text = old_text.replace(norm_target, norm_repl, 1)
    elif content is not None:
        new_text = content.replace("\r\n", "\n")
    else:
        raise DomainValueError("ERR_PROJECT_EDIT_INPUT_REQUIRED")

    out_text = new_text.replace("\n", "\r\n") if (existed and has_crlf) else new_text
    after_bytes = out_text.encode("utf-8")
    after_sha256 = hashlib.sha256(after_bytes).hexdigest()

    diff_raw = list(
        difflib.unified_diff(
            old_text.splitlines(),
            new_text.splitlines(),
            fromfile=f"a/{norm}" if existed else "/dev/null",
            tofile=f"b/{norm}",
            lineterm="",
            n=3,
        )
    )

    structured: list[dict[str, Any]] = []
    old_ln = 0
    new_ln = 0
    added_cnt = 0
    removed_cnt = 0
    hunk_re = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
    for line in diff_raw[:240]:
        if line.startswith("---") or line.startswith("+++"):
            structured.append({"kind": "meta", "old_line": None, "new_line": None, "text": line})
        elif line.startswith("@@"):
            m = hunk_re.match(line)
            if m:
                old_ln = int(m.group(1))
                new_ln = int(m.group(2))
            structured.append({"kind": "hunk", "old_line": None, "new_line": None, "text": line})
        elif line.startswith("-"):
            removed_cnt += 1
            structured.append({"kind": "del", "old_line": old_ln, "new_line": None, "text": line[1:]})
            old_ln += 1
        elif line.startswith("+"):
            added_cnt += 1
            structured.append({"kind": "add", "old_line": None, "new_line": new_ln, "text": line[1:]})
            new_ln += 1
        else:
            txt = line[1:] if line.startswith(" ") else line
            structured.append({"kind": "ctx", "old_line": old_ln, "new_line": new_ln, "text": txt})
            old_ln += 1
            new_ln += 1

    clean_reason = str(reason or "").strip()
    if not clean_reason:
        clean_reason = f"新建项目文件 `{norm}`（共 {len(new_text.splitlines())} 行）" if not existed else f"精准修改 `{norm}`（+{added_cnt} / -{removed_cnt} 行）"

    return {
        "session_id": proj["session_id"],
        "project": proj["name"],
        "path": norm,
        "abs_path": str(fp),
        "fp": fp,
        "existed": existed,
        "created": not existed,
        "reason": clean_reason,
        "new_text": new_text,
        "after_bytes": after_bytes,
        "lines": len(new_text.splitlines()),
        "diff": "\n".join(diff_raw[:160]),
        "diff_lines": structured,
        "added_lines": added_cnt,
        "removed_lines": removed_cnt,
        "before_sha256": before_sha256,
        "after_sha256": after_sha256,
        "approval_tier": proj["approval_tier"],
    }


def preview_project_edit(
    rel_path: str,
    *,
    content: str | None = None,
    target: str | None = None,
    replacement: str | None = None,
    reason: str = "",
    session_id: str | None = None,
) -> dict[str, Any]:
    """在审批前生成结构化红绿差异预览（严格只读，零磁盘写入）。"""
    root, proj = _require_project_root(session_id)
    plan = _compute_edit_plan(
        root,
        proj,
        rel_path,
        content=content,
        target=target,
        replacement=replacement,
        reason=reason,
    )
    return {
        "session_id": plan["session_id"],
        "project": plan["project"],
        "path": plan["path"],
        "created": plan["created"],
        "reason": plan["reason"],
        "lines": plan["lines"],
        "diff": plan["diff"],
        "diff_lines": plan["diff_lines"],
        "added_lines": plan["added_lines"],
        "removed_lines": plan["removed_lines"],
        "before_sha256": plan["before_sha256"],
        "after_sha256": plan["after_sha256"],
        "approval_tier": plan["approval_tier"],
    }


def edit_project_file(
    rel_path: str,
    *,
    content: str | None = None,
    target: str | None = None,
    replacement: str | None = None,
    reason: str = "",
    run_id: str | None = None,
    session_id: str | None = None,
    tool_name: str = "edit_project_file",
    expected_before_sha256: str | None = None,
    expected_created: bool | None = None,
) -> dict[str, Any]:
    """在已绑定的单会话本地项目中安全创建或精准局部修改文件，自动写入字节级可一键撤回检查点。"""
    root, proj = _require_project_root(session_id)
    plan = _compute_edit_plan(
        root,
        proj,
        rel_path,
        content=content,
        target=target,
        replacement=replacement,
        reason=reason,
    )
    if expected_created is not None and bool(plan["created"]) != bool(expected_created):
        from ..errors import DomainValueError
        raise DomainValueError("ERR_PROJECT_FILE_CONFLICT", status_code=409, params={"path": plan["path"]})
    if expected_before_sha256 is not None and plan["before_sha256"] != expected_before_sha256:
        from ..errors import DomainValueError
        raise DomainValueError("ERR_PROJECT_FILE_CONFLICT", status_code=409, params={"path": plan["path"]})
    fp: Path = plan["fp"]
    norm: str = plan["path"]

    if run_id:
        from . import checkpoints
        checkpoints.record_project_file_before(run_id, proj["session_id"], str(fp), norm, tool_name)

    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_bytes(plan["after_bytes"])

    return {
        "session_id": proj["session_id"],
        "project": proj["name"],
        "path": norm,
        "abs_path": str(fp),
        "created": plan["created"],
        "reason": plan["reason"],
        "lines": plan["lines"],
        "diff": plan["diff"],
        "diff_lines": plan["diff_lines"],
        "added_lines": plan["added_lines"],
        "removed_lines": plan["removed_lines"],
        "before_sha256": plan["before_sha256"],
        "after_sha256": plan["after_sha256"],
    }


_FORBIDDEN_CMD_RE = re.compile(
    r"(?:\brm\s+-rf\b|\bdel\s+/[sqf]|\bformat\s+[a-z]:|\bshutdown\b|\breboot\b|\breg\s+delete\b|\bmkfs\b|\bdd\s+if=|Remove-Item\s+.*-Recurse\s+.*-Force)",
    re.I,
)


def run_project_check(
    command: str,
    timeout_s: float = 20.0,
    *,
    session_id: str | None = None,
) -> dict[str, Any]:
    """在已绑定单会话项目根目录运行受控验证命令。"""
    from ..errors import DomainPermissionError, DomainValueError
    root, proj = _require_project_root(session_id)
    if proj["teach_mode"] == "explain_only":
        raise DomainPermissionError("ERR_PROJECT_READONLY_CMD")
    cmd_str = str(command or "").strip()
    if not cmd_str:
        raise DomainValueError("ERR_PROJECT_CMD_EMPTY")
    if _FORBIDDEN_CMD_RE.search(cmd_str):
        raise DomainValueError("ERR_PROJECT_CMD_FORBIDDEN")
    imm_err = permissions.check_immutable_safety("run_project_check", {"command": cmd_str})
    if imm_err:
        raise DomainPermissionError("ERR_PROJECT_CMD_FORBIDDEN")
    t_limit = max(2.0, min(float(timeout_s or 20.0), 45.0))
    t0 = time.perf_counter()
    env: dict[str, str] = {}
    for k in (
        "PATH", "SYSTEMROOT", "COMSPEC", "TEMP", "TMP",
        "PYTHONUTF8", "LANG", "PATHEXT", "WINDIR", "HOME", "USERPROFILE",
    ):
        val = os.environ.get(k)
        if val is not None:
            env[k] = val
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("PYTHONUTF8", "1")
    try:
        if os.name == "nt":
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd_str],
                cwd=str(root),
                capture_output=True,
                timeout=t_limit,
                env=env,
            )
        else:
            proc = subprocess.run(
                ["sh", "-lc", cmd_str],
                cwd=str(root),
                capture_output=True,
                timeout=t_limit,
                env=env,
            )
        ms = int((time.perf_counter() - t0) * 1000)
        return {
            "ok": proc.returncode == 0,
            "exit_code": proc.returncode,
            "duration_ms": ms,
            "stdout": code_runner._clean_output(proc.stdout, limit=5000),
            "stderr": code_runner._clean_output(proc.stderr, limit=4000),
            "command": cmd_str,
            "cwd": str(root),
            "session_id": proj["session_id"],
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "exit_code": -1,
            "duration_ms": int(t_limit * 1000),
            "stdout": "",
            "stderr": f"命令执行超时（上限 {int(t_limit)} 秒）",
            "command": cmd_str,
            "cwd": str(root),
            "session_id": proj["session_id"],
        }


def import_uploaded_project_files(
    project_name: str,
    files: list[dict[str, str]],
    teach_mode: str = "co_build",
    *,
    session_id: str | None = None,
    enable_project_mode: bool = False,
) -> dict[str, Any]:
    """将浏览器/手机端上传的项目文件夹写入隔离目录 data_dir/project_uploads/<sid>/<name>/（独立于练习代码区）并绑定为该会话项目。"""
    from ..errors import DomainPermissionError, DomainValueError
    sid = str(session_id or "").strip()
    if not sid:
        raise DomainValueError("ERR_PROJECT_SESSION_REQUIRED")
    sess = sessions.get_session(sid)
    if not sess:
        raise DomainValueError("ERR_CHAT_SESSION_NOT_FOUND", status_code=404, params={"session_id": sid})
    cur_mode = str(sess.get("mode") or "chat").strip().lower()
    if cur_mode in NON_PROJECT_STUDY_MODES or (not is_project_mode_session(sess) and not enable_project_mode):
        raise DomainPermissionError("ERR_PROJECT_MODE_REQUIRED", params={"mode": cur_mode})

    clean_name = re.sub(r'[\\/:*?"<>|]+', "_", (project_name or "").strip()).strip("._") or f"project_{int(time.time())}"
    safe_sid = re.sub(r"[^a-zA-Z0-9_-]+", "_", sid)[:32]
    proj_dir = (config.data_dir() / "project_uploads" / safe_sid / clean_name).resolve()
    proj_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    for item in (files or [])[:200]:
        rel = str(item.get("path") or "").strip().replace("\\", "/").lstrip("/")
        text = str(item.get("content") or "")
        if not rel or len(text) > MAX_READ_FILE_BYTES:
            continue
        if permissions.check_sensitive_path(rel):
            continue
        parts = [p for p in rel.split("/") if p and p not in (".", "..")]
        if len(parts) > 1 and parts[0] == project_name:
            parts = parts[1:]
        if not parts:
            continue
        if any(p in IGNORED_DIRS for p in parts[:-1]):
            continue
        if permissions.check_sensitive_path("/".join(parts)):
            continue
        ext = posixpath.splitext(parts[-1].lower())[1]
        if ext in IGNORED_FILE_EXTS:
            continue
        fp = (proj_dir / "/".join(parts)).resolve()
        if not fp.is_relative_to(proj_dir):
            continue
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(text, encoding="utf-8")
        written += 1
    if written == 0:
        from ..errors import DomainValueError
        raise DomainValueError("ERR_PROJECT_IMPORT_EMPTY")
    status = bind_project(
        str(proj_dir),
        teach_mode=teach_mode,
        name=clean_name,
        source="uploaded",
        session_id=sid,
        enable_project_mode=enable_project_mode,
        _allow_uploaded_dir=True,
    )
    status["imported_files"] = written
    return status


def pick_local_folder_dialog() -> str:
    """在本机桌面环境弹出原生文件夹选择框（仅允许本机回环调用）。"""
    if os.name == "nt":
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
            "$f.Description = '选择要让知络 AI 一起阅读与边做边教的项目文件夹'; "
            "$f.ShowNewFolderButton = $false; "
            "if ($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $f.SelectedPath }"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=120,
        )
        return (proc.stdout or "").strip()
    if sys.platform == "darwin":
        proc = subprocess.run(
            ["osascript", "-e", 'POSIX path of (choose folder with prompt "选择项目文件夹")'],
            capture_output=True,
            text=True,
            timeout=120,
        )
        return (proc.stdout or "").strip()
    from ..errors import DomainRuntimeError
    raise DomainRuntimeError("ERR_PROJECT_PICKER_UNAVAILABLE", status_code=400)


def get_project_status(session_id: str | None = None) -> dict[str, Any]:
    sid = str(session_id or "").strip()
    recents = list_recent_projects()
    if not sid:
        return {
            "session_id": None,
            "project_mode": False,
            "bound": False,
            "project": None,
            "approval_tier": "ask",
            "recent": recents,
        }
    sess = sessions.get_session(sid)
    is_pm = is_project_mode_session(sess)
    cur = get_active_project(sid)
    if not cur:
        return {
            "session_id": sid,
            "project_mode": is_pm,
            "bound": False,
            "project": None,
            "approval_tier": _normalize_approval_tier(((sess or {}).get("settings") or {}).get("project_approval_tier")),
            "recent": recents,
        }
    try:
        listing = list_project_files(max_files=80, session_id=sid)
        return {
            "session_id": sid,
            "project_mode": True,
            "bound": True,
            "project": cur,
            "approval_tier": cur["approval_tier"],
            "file_count": listing["count"],
            "truncated": listing["truncated"],
            "stack": listing["stack"],
            "top_files": [f["path"] for f in listing["files"][:25]],
            "mounted_files": cur.get("mounted_files") or [],
            "recent": recents,
        }
    except Exception:  # noqa: BLE001
        return {
            "session_id": sid,
            "project_mode": True,
            "bound": True,
            "project": cur,
            "approval_tier": cur["approval_tier"],
            "file_count": 0,
            "stack": [],
            "top_files": [],
            "mounted_files": cur.get("mounted_files") or [],
            "recent": recents,
        }


def build_project_context_block(session_id: str | None = None) -> str:
    """为工程项目模式会话构建动态项目上下文块；非工程会话或未绑定会话恒返回空串。"""
    sid = str(session_id or "").strip()
    if not sid:
        return ""
    st = get_project_status(sid)
    if not st.get("project_mode") or not st.get("bound") or not st.get("project"):
        return ""
    proj = st["project"]
    tmode = proj.get("teach_mode") or "co_build"
    stack_str = " / ".join(st.get("stack") or []) or "通用代码项目"
    sample_files = "\n".join(f"  - {p}" for p in (st.get("top_files") or [])[:24])
    if st.get("truncated"):
        sample_files += "\n  - ...（更多文件请调 list_project_files / search_project 查看）"
    mounted_list = proj.get("mounted_files") or []
    mounted_block = (
        "\n用户显式勾选聚焦文件：\n" + "\n".join(f"  - {p}" for p in mounted_list[:20])
        if mounted_list
        else ""
    )

    if tmode == "explain_only":
        mode_rule = (
            "协作模式：【只看只教（只读）】\n"
            "- 你可以自由调用 `list_project_files` / `search_project` / `read_project_file` 查看真实源码并引用具体文件路径与行号；\n"
            "- 禁止直接改写本地项目文件，请用清晰的小步引导和代码片段示范，带学习者自己动手完成修改。"
        )
    elif tmode == "direct":
        mode_rule = (
            "协作模式：【直接修改并总结】\n"
            "- 先用 `list_project_files` / `search_project` / `read_project_file` 读清真实代码，再用 `edit_project_file`（务必传 `reason` 写清修改理由）精准修改；\n"
            "- 每次写盘须经红绿差异预览确认（自动留存字节级一键撤回快照），严禁尝试读写 `.env` / `secrets.json` / 私钥 / `.git/**`。"
        )
    else:
        mode_rule = (
            "协作模式：【项目中边做边教（单会话工程项目模式）】\n"
            "1. 先读真实代码再动手：先调 `list_project_files` / `search_project` / `read_project_file` 摸清项目结构和上下文，绝不猜文件或编造代码。\n"
            "2. 边做边讲三拍节奏：每次改动一个小步（1 个功能点或 1 个 Bug），严格按：\n"
            "   - ① 设计意图与原理：先用 2–3 句讲清楚为什么要改这里、涉及什么核心原理或工程坑点；\n"
            "   - ② 动手精准修改：调用 `edit_project_file`（务必填写 `reason` 修改理由）发起红绿差异审批，获用户确认后写入并自动留存一键撤回快照；\n"
            "   - ③ 验证 + 带练一步：必要时调 `run_project_check` 跑测试/编译验证，末尾给 1 个 1 分钟小追问确认理解。\n"
            "3. 安全硬墙：永久禁止读写 `.env` / `.env.*` / `secrets.json` / 私钥证书 / `.git/**`。"
        )

    return (
        "<active_project>\n"
        f"当前工程项目会话已隔离绑定：{proj['name']}\n"
        f"项目根目录：{proj['root_path']}\n"
        f"识别技术栈：{stack_str} · 已索引文件 {st.get('file_count', 0)}{'+' if st.get('truncated') else ''} 个\n"
        f"当前会话写盘审批档位：{'本场免重复确认' if proj.get('approval_tier') == 'allow_session' else '每次写盘红绿差异确认'}\n"
        f"{mode_rule}\n"
        f"项目代表文件：\n{sample_files or '  - (空目录)'}{mounted_block}\n"
        "</active_project>\n\n"
    )
