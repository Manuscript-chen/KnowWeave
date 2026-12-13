"""本地项目工作区引擎（Project Workspace & Co-Build Mentor）。

让知络 AI 像现代 AI 编程助手一样真实阅读、搜索、修改并验证用户的本地代码项目，
同时结合教学策略实现「项目中边做边教」：
- 严格路径边界校验（禁止绑定系统核心目录或路径越界逃逸）。
- 智能目录树与正则全文检索（自动跳过 .git / node_modules / __pycache__ / .venv / build / dist 等噪声目录）。
- 带行号的分段文件读取与精准目标替换 / 写入（自动生成 Unified Diff 并配合 checkpoints 一键撤回）。
- 受控项目检查命令执行（编译 / 测试 / 静态检查，受用户确认策略与超时保护）。
"""
from __future__ import annotations

import difflib
import os
import posixpath
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .. import config, db
from . import code_runner

SETTING_KEY = "active_project_workspace"
RECENT_KEY = "recent_project_workspaces"

TEACH_MODES = ("co_build", "explain_only", "direct")

IGNORED_DIRS: frozenset[str] = frozenset({
    ".git", ".svn", ".hg", ".idea", ".vscode", ".vs",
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
})

MAX_READ_FILE_BYTES = 512 * 1024  # 512 KB
MAX_SEARCH_FILE_BYTES = 384 * 1024
MAX_TREE_FILES = 1200

# 禁止绑定的危险系统根目录
_BLOCKED_WINDOWS_DIRS = {
    "windows", "program files", "program files (x86)", "programdata", "system volume information", "$recycle.bin",
}
_BLOCKED_POSIX_DIRS = {"/", "/etc", "/usr", "/bin", "/sbin", "/var", "/proc", "/sys", "/dev", "/boot", "/root", "/System", "/Library"}


def _is_forbidden_root(p: Path) -> str | None:
    resolved = p.resolve()
    raw = str(resolved)
    # 拒绝直接绑定盘符根目录（如 C:\）或 POSIX 根目录 /
    if resolved == resolved.parent:
        return "出于安全保护，禁止直接绑定整个磁盘根目录，请选择具体的项目子文件夹。"
    if os.name == "nt":
        parts = [x.lower() for x in resolved.parts]
        # parts[0] 是 'c:\\'
        if len(parts) == 2 and parts[1] in _BLOCKED_WINDOWS_DIRS:
            return f"出于安全保护，禁止绑定系统目录：{raw}"
        if len(parts) >= 2 and parts[1] == "windows":
            return f"出于安全保护，禁止绑定 Windows 系统目录：{raw}"
    else:
        for bad in _BLOCKED_POSIX_DIRS:
            if raw == bad or (bad != "/" and raw.startswith(bad + "/")):
                return f"出于安全保护，禁止绑定系统目录：{raw}"
    return None


def _normalize_teach_mode(mode: str | None) -> str:
    m = str(mode or "co_build").strip().lower()
    return m if m in TEACH_MODES else "co_build"


def get_active_project() -> dict[str, Any] | None:
    raw = db.get_setting(SETTING_KEY)
    if not isinstance(raw, dict):
        return None
    root_str = str(raw.get("root_path") or "").strip()
    if not root_str:
        return None
    p = Path(root_str)
    if not p.exists() or not p.is_dir():
        return None
    return {
        "root_path": str(p.resolve()),
        "name": str(raw.get("name") or p.resolve().name or "我的项目"),
        "teach_mode": _normalize_teach_mode(raw.get("teach_mode")),
        "source": str(raw.get("source") or "local"),
        "bound_at": str(raw.get("bound_at") or ""),
    }


def list_recent_projects() -> list[dict[str, Any]]:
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
        if p.exists() and p.is_dir():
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


def bind_project(root_path: str, teach_mode: str = "co_build", name: str = "", source: str = "local") -> dict[str, Any]:
    raw = str(root_path or "").strip().strip('"').strip("'")
    if not raw:
        raise ValueError("项目目录路径不能为空")
    p = Path(raw).expanduser()
    if not p.exists():
        raise ValueError(f"目录不存在：{raw}")
    if not p.is_dir():
        raise ValueError(f"路径不是文件夹：{raw}")
    err = _is_forbidden_root(p)
    if err:
        raise ValueError(err)
    resolved = p.resolve()
    tmode = _normalize_teach_mode(teach_mode)
    proj_name = (name or "").strip() or resolved.name or "我的项目"
    now = db.now()
    rec = {
        "root_path": str(resolved),
        "name": proj_name,
        "teach_mode": tmode,
        "source": source or "local",
        "bound_at": now,
    }
    db.set_setting(SETTING_KEY, rec)
    recents = [r for r in list_recent_projects() if r["root_path"] != rec["root_path"]]
    recents.insert(0, rec)
    db.set_setting(RECENT_KEY, recents[:8])
    return get_project_status()


def update_teach_mode(teach_mode: str) -> dict[str, Any]:
    cur = get_active_project()
    if not cur:
        raise ValueError("尚未关联项目文件夹")
    cur["teach_mode"] = _normalize_teach_mode(teach_mode)
    db.set_setting(SETTING_KEY, cur)
    return get_project_status()


def unbind_project() -> dict[str, Any]:
    db.set_setting(SETTING_KEY, None)
    return get_project_status()


def _require_project_root() -> tuple[Path, dict[str, Any]]:
    cur = get_active_project()
    if not cur:
        raise ValueError("当前未关联本地项目文件夹。请先在对话工具栏点击「项目」选择一个本地文件夹。")
    root = Path(cur["root_path"]).resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"已关联的项目目录已不存在：{cur['root_path']}")
    return root, cur


def _resolve_project_rel(root: Path, rel_path: str) -> tuple[str, Path]:
    raw = str(rel_path or "").strip().replace("\\", "/").lstrip("/")
    if not raw:
        raise ValueError("文件路径不能为空")
    norm = posixpath.normpath(raw)
    if norm in ("", ".") or norm.startswith("..") or "/../" in f"/{norm}/":
        raise ValueError(f"非法相对路径：{rel_path}")
    full = (root / norm).resolve()
    if full != root and not full.is_relative_to(root):
        raise ValueError(f"文件路径超出项目边界：{rel_path}")
    return norm, full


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
) -> dict[str, Any]:
    root, proj = _require_project_root()
    base = root
    norm_sub = ""
    if (subdir or "").strip():
        norm_sub, base = _resolve_project_rel(root, subdir)
        if not base.is_dir():
            raise ValueError(f"子目录不存在：{subdir}")

    q_low = (query or "").strip().lower()
    cap = max(1, min(int(max_files or 300), MAX_TREE_FILES))
    files: list[dict[str, Any]] = []
    dirs_seen: list[str] = []
    truncated = False

    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in IGNORED_DIRS and not d.startswith(".")
        )
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        if rel_dir not in ("", "."):
            dirs_seen.append(rel_dir)
        for fn in sorted(filenames):
            if fn.startswith(".") and fn not in (".env.example", ".gitignore", ".editorconfig"):
                continue
            ext = posixpath.splitext(fn.lower())[1]
            if ext in IGNORED_FILE_EXTS:
                continue
            rel = fn if rel_dir in ("", ".") else f"{rel_dir}/{fn}"
            if q_low and q_low not in rel.lower():
                continue
            fp = Path(dirpath) / fn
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
        raise ValueError(f"文件 {fp.name} 似乎是二进制文件，不支持作为源码文本读取。")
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
) -> dict[str, Any]:
    root, proj = _require_project_root()
    norm, fp = _resolve_project_rel(root, rel_path)
    if not fp.is_file():
        raise FileNotFoundError(f"项目中未找到文件：{norm}")
    text = _read_text_safe(fp).replace("\r\n", "\n")
    all_lines = text.split("\n")
    total = len(all_lines)
    s = max(1, int(start_line or 1))
    default_span = 260
    e = min(total, int(end_line) if end_line else (s + default_span - 1))
    if e < s:
        e = min(total, s + default_span - 1)
    # 防止单次读取超大文件撑爆上下文
    if (e - s + 1) > 400:
        e = min(total, s + 399)
    sliced = all_lines[s - 1:e]
    numbered = "\n".join(f"{s + i:4d} | {ln}" for i, ln in enumerate(sliced))
    if e < total:
        numbered += f"\n... (共 {total} 行，当前显示第 {s}-{e} 行，可传 start_line={e + 1} 继续查看)"
    return {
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
) -> dict[str, Any]:
    root, proj = _require_project_root()
    q = str(query or "").strip()
    if not q:
        raise ValueError("搜索关键词不能为空")
    pattern = re.compile(q if is_regex else re.escape(q), re.I)

    listing = list_project_files(subdir=subdir, max_files=MAX_TREE_FILES)
    cap = max(1, min(int(max_matches or 40), 100))
    matches: list[dict[str, Any]] = []
    scanned = 0

    for f in listing["files"]:
        if int(f.get("size") or 0) > MAX_SEARCH_FILE_BYTES:
            continue
        fp = root / f["path"]
        try:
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
        "project": proj["name"],
        "query": q,
        "scanned_files": scanned,
        "matches": matches,
        "truncated": len(matches) >= cap,
    }


def edit_project_file(
    rel_path: str,
    *,
    content: str | None = None,
    target: str | None = None,
    replacement: str | None = None,
    run_id: str | None = None,
    session_id: str | None = None,
    tool_name: str = "edit_project_file",
) -> dict[str, Any]:
    """在已绑定的本地项目中安全创建或精准局部修改文件，自动写入可一键撤回的检查点。"""
    root, proj = _require_project_root()
    if proj["teach_mode"] == "explain_only":
        raise PermissionError("当前项目处于「只看只教」只读模式，不直接修改本地项目文件；如需边做边教直接改代码，请在项目面板切换为「边做边教」模式。")
    norm, fp = _resolve_project_rel(root, rel_path)
    existed = fp.is_file()
    old_text = _read_text_safe(fp).replace("\r\n", "\n") if existed else ""

    if target is not None and target != "":
        if not existed:
            raise FileNotFoundError(f"无法局部替换，文件不存在：{norm}")
        norm_target = target.replace("\r\n", "\n")
        norm_repl = (replacement or "").replace("\r\n", "\n")
        hits = old_text.count(norm_target)
        if hits == 0:
            raise ValueError(f"在 {norm} 中未找到完全匹配的目标片段，请先用 read_project_file 核对准确代码与缩进。")
        if hits > 1:
            raise ValueError(f"目标片段在 {norm} 中出现了 {hits} 次，请补充前后上下文行以确保唯一替换。")
        new_text = old_text.replace(norm_target, norm_repl, 1)
    elif content is not None:
        new_text = content.replace("\r\n", "\n")
    else:
        raise ValueError("必须提供 target + replacement（局部精准修改）或 content（完整写入/新建文件）。")

    if run_id:
        from . import checkpoints
        checkpoints.record_project_file_before(run_id, session_id, str(fp), norm, tool_name)

    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(new_text, encoding="utf-8")

    diff_lines = list(
        difflib.unified_diff(
            old_text.splitlines(),
            new_text.splitlines(),
            fromfile=f"a/{norm}" if existed else "/dev/null",
            tofile=f"b/{norm}",
            lineterm="",
            n=3,
        )
    )
    return {
        "project": proj["name"],
        "path": norm,
        "abs_path": str(fp),
        "created": not existed,
        "lines": len(new_text.splitlines()),
        "diff": "\n".join(diff_lines[:160]),
    }


_FORBIDDEN_CMD_RE = re.compile(
    r"(?:\brm\s+-rf\b|\bdel\s+/[sqf]|\bformat\s+[a-z]:|\bshutdown\b|\breboot\b|\breg\s+delete\b|\bmkfs\b|\bdd\s+if=|Remove-Item\s+.*-Recurse\s+.*-Force)",
    re.I,
)


def run_project_check(command: str, timeout_s: float = 20.0) -> dict[str, Any]:
    """在已绑定项目根目录运行受控验证命令（如 pytest / cmake / make / npm test / python / g++ / cargo check）。"""
    root, proj = _require_project_root()
    if proj["teach_mode"] == "explain_only":
        raise PermissionError("当前项目处于「只看只教」只读模式，已禁用项目命令执行。")
    cmd_str = str(command or "").strip()
    if not cmd_str:
        raise ValueError("验证命令不能为空")
    if _FORBIDDEN_CMD_RE.search(cmd_str):
        raise ValueError("检测到高危破坏性命令，已拦截执行。")
    t_limit = max(2.0, min(float(timeout_s or 20.0), 45.0))
    t0 = time.perf_counter()
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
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
        }


def import_uploaded_project_files(project_name: str, files: list[dict[str, str]], teach_mode: str = "co_build") -> dict[str, Any]:
    """将浏览器/手机端上传的项目文件夹写入 data_dir/workspace/projects/<name>/ 并绑定为活动项目。"""
    clean_name = re.sub(r'[\\/:*?"<>|]+', "_", (project_name or "").strip()).strip("._") or f"project_{int(time.time())}"
    proj_dir = (code_runner.workspace_root() / "projects" / clean_name).resolve()
    proj_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    for item in (files or [])[:200]:
        rel = str(item.get("path") or "").strip().replace("\\", "/").lstrip("/")
        text = str(item.get("content") or "")
        if not rel or len(text) > MAX_READ_FILE_BYTES:
            continue
        # 去掉顶层同名文件夹前缀，保持清晰相对路径
        parts = [p for p in rel.split("/") if p and p not in (".", "..")]
        if len(parts) > 1 and parts[0] == project_name:
            parts = parts[1:]
        if not parts:
            continue
        if any(p in IGNORED_DIRS for p in parts[:-1]):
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
        raise ValueError("未导入任何有效源码或文本文件（已自动跳过二进制与依赖目录）")
    status = bind_project(str(proj_dir), teach_mode=teach_mode, name=clean_name, source="uploaded")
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
    raise RuntimeError("当前环境不支持图形文件夹弹窗，请直接粘贴项目目录路径。")


def get_project_status() -> dict[str, Any]:
    cur = get_active_project()
    recents = list_recent_projects()
    if not cur:
        return {"bound": False, "project": None, "recent": recents}
    try:
        listing = list_project_files(max_files=80)
        return {
            "bound": True,
            "project": cur,
            "file_count": listing["count"],
            "truncated": listing["truncated"],
            "stack": listing["stack"],
            "top_files": [f["path"] for f in listing["files"][:25]],
            "recent": recents,
        }
    except Exception:  # noqa: BLE001
        return {"bound": True, "project": cur, "file_count": 0, "stack": [], "top_files": [], "recent": recents}


def build_project_context_block() -> str:
    """为 Agent 动态上下文构建紧凑的项目结构与「边做边教」协同规范块。"""
    st = get_project_status()
    if not st.get("bound") or not st.get("project"):
        return ""
    proj = st["project"]
    tmode = proj.get("teach_mode") or "co_build"
    stack_str = " / ".join(st.get("stack") or []) or "通用代码项目"
    sample_files = "\n".join(f"  - {p}" for p in (st.get("top_files") or [])[:24])
    if st.get("truncated"):
        sample_files += "\n  - ...（更多文件请调 list_project_files / search_project 查看）"

    if tmode == "explain_only":
        mode_rule = (
            "协作模式：【只看只教（只读）】\n"
            "- 你可以自由调用 `list_project_files` / `search_project` / `read_project_file` 查看真实源码并引用具体文件路径与行号；\n"
            "- 禁止直接改写本地项目文件，请用清晰的小步引导和代码片段示范，带学习者自己动手完成修改。"
        )
    elif tmode == "direct":
        mode_rule = (
            "协作模式：【直接修改并总结】\n"
            "- 先用 `list_project_files` / `search_project` / `read_project_file` 读清真实代码，再用 `edit_project_file` 精准修改，必要时用 `run_project_check` 运行测试验证；\n"
            "- 完成后用简洁要点交代改了哪些文件、为什么这么改以及验证结果。"
        )
    else:
        mode_rule = (
            "协作模式：【项目中边做边教（核心教学实战模式）】\n"
            "1. 先读真实代码再动手：先调 `list_project_files` / `search_project` / `read_project_file` 摸清项目结构和上下文，绝不猜文件或编造代码。\n"
            "2. 边做边讲三拍节奏：每次改动一个小步（1 个功能点或 1 个 Bug），严格按：\n"
            "   - **① 设计意图与原理**：先用 2–3 句讲清楚为什么要改这里、涉及什么核心原理或工程坑点；\n"
            "   - **② 动手精准修改**：调用 `edit_project_file` 做最小必要改动（系统会自动保存检查点供一键撤回），把关键改动的行号与思路点透；\n"
            "   - **③ 验证 + 带练一步**：必要时调 `run_project_check` 跑测试/编译验证，末尾给 1 个 1 分钟小追问或下一步动手建议，确认学习者理解后再推进下一块。\n"
            "3. 拒绝默默改完一堆文件只扔一句“已修改”——让学习者每一步都能看懂、学会并接手维护。"
        )

    return (
        "<active_project>\n"
        f"当前已关联本地项目：{proj['name']}\n"
        f"项目根目录：{proj['root_path']}\n"
        f"识别技术栈：{stack_str} · 已索引文件 {st.get('file_count', 0)}{'+' if st.get('truncated') else ''} 个\n"
        f"{mode_rule}\n"
        f"项目代表文件：\n{sample_files or '  - (空目录)'}\n"
        "</active_project>\n\n"
    )
