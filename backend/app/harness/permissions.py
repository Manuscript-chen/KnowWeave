"""分层细粒度权限规则引擎与会话级临时授权（对标 Claude Code Permissions / OpenCode / Zcode 安全护栏）。

四层评估优先级（从高到低）：
1. 不可绕过安全护栏（Immutable Safety Deny）：敏感密钥文件读写拦截 + 高危/注入命令拦截；
2. 显式 Deny 规则：用户参数级 deny 规则 / 模式级只读锁 / 工具级 deny；
3. 会话级临时授权（allow_session）：用户审批时选“本会话允许”后，同类模式本会话自动放行；
4. 参数级 Allow/Ask 规则（Glob 模式，如 `run_project_check(pytest*)`、`edit_project_file(*.md)`）→ 回退工具级默认策略。
"""
from __future__ import annotations

import fnmatch
import re
import shlex
from typing import Any

from .. import db

RULES_SETTING_KEY = "permission_rules"
VALID_ACTIONS = ("allow", "ask", "deny")

# 不可绕过的敏感凭证路径模式
_SENSITIVE_PATH_PATTERNS: tuple[str, ...] = (
    "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore",
    "id_rsa", "id_rsa.*", "id_ed25519", "id_ed25519.*",
    "secrets.json", "secrets.dpapi", "credentials.json", ".netrc", ".npmrc", ".pypirc",
)
_SENSITIVE_CMD_PATH_RE = re.compile(
    r"(?:^|[\s\"'(=,;:|&<>])(?:\.?[/\\])*"
    r"(?:[^\s\"'|;&<>]*[/\\])?"
    r"(?:\.env(?:\.[A-Za-z0-9._-]*|\.|(?::[^\s\"'|;&<>]+))?|secrets\.(?:json|dpapi)(?::[^\s\"'|;&<>]+)?|credentials\.json(?::[^\s\"'|;&<>]+)?"
    r"|id_rsa(?:\.[A-Za-z0-9._-]+)?|id_ed25519(?:\.[A-Za-z0-9._-]+)?|\.netrc|\.npmrc|\.pypirc"
    r"|[^\s\"'|;&<>]+\.(?:pem|key|p12|pfx|jks|keystore)(?:\.|(?::[^\s\"'|;&<>]+))?"
    r"|\.git(?:[/\\:][^\s\"'|;&<>]*)?|\.ssh(?:[/\\:][^\s\"'|;&<>]*)?)"
    r"(?=$|[\s\"'),;|&<>])",
    re.I,
)

# 不可绕过的高危破坏性/命令注入模式
_DANGEROUS_CMD_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\brm\s+-[a-z]*r[a-z]*f\b|\brm\s+-[a-z]*f[a-z]*r\b", re.I),
    re.compile(r"\bdel\s+/[sqf]|\bformat\s+[a-z]:|\bmkfs\b|\bdd\s+if=", re.I),
    re.compile(r"\bshutdown\b|\breboot\b|\breg\s+delete\b", re.I),
    re.compile(r"Remove-Item\s+.*-Recurse.*-Force|Remove-Item\s+.*-Force.*-Recurse", re.I),
    re.compile(r"(?:curl|wget|irm|Invoke-WebRequest)\b[^|\n]*\|\s*(?:sh|bash|zsh|pwsh|powershell|iex|Invoke-Expression)\b", re.I),
    re.compile(r"\b(?:Invoke-Expression|iex)\s*\(", re.I),
    re.compile(r"\bgit\s+push\s+.*(?:--force|-f)\b|\bgit\s+reset\s+--hard\b", re.I),
    re.compile(r"\bchmod\s+-R\s+777\s+/\b", re.I),
)

PROJECT_READ_TOOLS: frozenset[str] = frozenset({
    "list_project_files", "search_project", "read_project_file",
    "project_list_files", "project_search", "project_read_file",
})
PROJECT_WRITE_TOOLS: frozenset[str] = frozenset({
    "edit_project_file", "run_project_check",
    "project_write_file", "project_edit_file", "project_patch_file", "project_delete_file", "project_run_check",
})
PROJECT_EDIT_TOOLS: frozenset[str] = frozenset({
    "edit_project_file", "project_write_file", "project_edit_file", "project_patch_file", "project_delete_file",
})
PROJECT_TOOLS: frozenset[str] = PROJECT_READ_TOOLS | PROJECT_WRITE_TOOLS

_FILE_TOOLS = {
    "edit_project_file", "read_project_file", "list_project_files", "search_project",
    "project_list_files", "project_read_file", "project_search",
    "project_write_file", "project_edit_file", "project_patch_file", "project_delete_file",
    "write_practice_file",
    "read_user_file", "create_note", "update_note", "append_note", "write_note_outline",
    "patch_note", "delete_note", "audit_vault", "curate_vault", "manage_vault_folders",
    "write_file", "edit_file", "patch_file", "delete_file",
}
_CMD_TOOLS = {"run_project_check", "project_run_check"}

# 只读教学场景物理阻断的一切写盘/变更类工具（不可被会话授权或用户 allow 规则绕过）
WRITE_DISK_TOOLS: frozenset[str] = frozenset({
    "create_note",
    "update_note",
    "append_note",
    "patch_note",
    "delete_note",
    "write_note_outline",
    "curate_vault",
    "write_practice_file",
    "edit_project_file",
    "run_project_check",
    "project_write_file",
    "project_edit_file",
    "project_patch_file",
    "project_delete_file",
    "project_run_check",
    "write_file",
    "edit_file",
    "patch_file",
    "delete_file",
    "manage_skill",
})
_WRITE_PREFIXES: tuple[str, ...] = ("write_", "edit_", "patch_", "delete_", "append_", "update_note")
_MEMORY_WRITE_COMMANDS: frozenset[str] = frozenset({
    "create", "str_replace", "insert", "delete", "rename", "write", "update", "patch", "clear", "append",
})
READ_ONLY_TEACHING_MODES: frozenset[str] = frozenset({"reading", "feynman", "quiz", "exam", "quiz_readonly"})
_MODE_CN_LABELS: dict[str, str] = {
    "reading": "精读溯源",
    "feynman": "费曼互换",
    "quiz": "出题核对",
    "exam": "考测只读",
    "quiz_readonly": "测验只读",
}


def is_project_tool(tool_name: str | None) -> bool:
    tn = str(tool_name or "").strip().lower()
    if not tn:
        return False
    return (
        tn in PROJECT_TOOLS
        or tn.startswith("project_")
        or tn.endswith("_project_file")
        or tn.endswith("_project_files")
    )


def is_project_write_tool(tool_name: str | None) -> bool:
    tn = str(tool_name or "").strip().lower()
    if not tn:
        return False
    if tn in PROJECT_WRITE_TOOLS:
        return True
    if tn.startswith("project_") and any(k in tn for k in ("write", "edit", "patch", "delete", "run", "exec")):
        return True
    return tn.endswith("_project_file") and tn.startswith(("edit_", "write_", "patch_", "delete_"))


def is_project_edit_tool(tool_name: str | None) -> bool:
    tn = str(tool_name or "").strip().lower()
    if not tn:
        return False
    if tn in PROJECT_EDIT_TOOLS:
        return True
    if tn.startswith("project_") and any(k in tn for k in ("write", "edit", "patch", "delete")):
        return True
    return tn.endswith("_project_file") and tn.startswith(("edit_", "write_", "patch_", "delete_"))


def check_sensitive_path_detail(raw_path: str | Any) -> tuple[str, dict[str, Any]] | None:
    """Return structured `(error_code, params)` when a path touches sensitive files/dirs."""
    import posixpath

    s = str(raw_path or "").strip()
    if not s:
        return None
    if "\x00" in s:
        return "ERR_PROJECT_PATH_NULL_BYTE", {}
    slashed = s.replace("\\", "/")
    candidates = [slashed, posixpath.normpath(slashed)]
    for cand in candidates:
        parts = [seg for seg in cand.split("/") if seg and seg != "."]
        for idx, seg in enumerate(parts):
            seg_low = seg.strip().lower()
            is_drive_prefix = idx == 0 and bool(re.match(r"^[a-z]:$", seg_low))
            if ":" in seg_low and not is_drive_prefix:
                seg_ads_base = seg_low.split(":", 1)[0].rstrip(". ")
                if seg_ads_base == ".git":
                    return "ERR_PROJECT_SENSITIVE_GIT", {}
                if seg_ads_base == ".ssh":
                    return "ERR_PROJECT_SENSITIVE_SSH", {}
                if seg_ads_base == ".env" or seg_ads_base.startswith(".env."):
                    return "ERR_PROJECT_SENSITIVE_ENV", {"path": seg}
                return "ERR_PROJECT_SENSITIVE_ADS", {"path": seg}
            seg_clean = seg_low.rstrip(". ")
            if not seg_clean:
                continue
            if seg_clean == ".git" or seg_low == ".git":
                return "ERR_PROJECT_SENSITIVE_GIT", {}
            if seg_clean == ".ssh" or seg_low == ".ssh":
                return "ERR_PROJECT_SENSITIVE_SSH", {}
            if seg_clean == ".env" or seg_clean.startswith(".env."):
                return "ERR_PROJECT_SENSITIVE_ENV", {"path": seg}
            for pat in _SENSITIVE_PATH_PATTERNS:
                if fnmatch.fnmatchcase(seg_clean, pat) or fnmatch.fnmatchcase(seg_low, pat):
                    return "ERR_PROJECT_SENSITIVE_SECRET", {"path": seg}
    return None


def check_sensitive_path(raw_path: str | Any) -> str | None:
    """不可绕过的敏感路径硬墙检查：覆盖 .env / .env.* / secrets.json / secrets.dpapi / 私钥证书 / .git/** / .ssh/**。

    Delegates path normalization & rule checks to `check_sensitive_path_detail()` so the hard security wall has a single source of truth.
    """
    hit = check_sensitive_path_detail(raw_path)
    if not hit:
        return None
    code, params = hit
    seg = str(params.get("path") or "")
    if code == "ERR_PROJECT_PATH_NULL_BYTE":
        return "安全护栏拦截：路径包含非法空字节。"
    if code == "ERR_PROJECT_SENSITIVE_GIT":
        return "安全护栏拦截：禁止访问版本库核心目录 `.git/**`。"
    if code == "ERR_PROJECT_SENSITIVE_SSH":
        return "安全护栏拦截：禁止访问 SSH 密钥目录 `.ssh/**`。"
    if code == "ERR_PROJECT_SENSITIVE_ENV":
        return f"安全护栏拦截：禁止访问敏感环境配置文件 `{seg}`。"
    if code == "ERR_PROJECT_SENSITIVE_ADS":
        return f"安全护栏拦截：禁止访问包含 NTFS 备用数据流（`:`）的路径 `{seg}`。"
    return f"安全护栏拦截：禁止通过工具访问敏感凭证或密钥文件 `{seg}`。"


def is_write_disk_tool(tool_name: str | None, args: dict[str, Any] | None = None) -> bool:
    tn = str(tool_name or "").strip().lower()
    if not tn:
        return False
    if tn in WRITE_DISK_TOOLS:
        return True
    if tn.startswith(_WRITE_PREFIXES):
        return True
    if tn in ("memory", "memory_write", "save_memory"):
        cmd = str((args or {}).get("command") or "").strip().lower()
        return (not cmd) or (cmd in _MEMORY_WRITE_COMMANDS)
    if tn == "manage_vault_folders":
        act = str((args or {}).get("action") or "").strip().lower()
        return (not act) or (act != "list")
    return False


def is_read_only_teaching_mode(mode: str | None) -> bool:
    m = str(mode or "").strip().lower()
    return m in READ_ONLY_TEACHING_MODES

# session_id -> set[normalized_pattern]
_SESSION_GRANTS: dict[str, set[str]] = {}


def _parse_pattern(pattern: str) -> tuple[str, str]:
    """解析规则语法：`tool_name` 或 `tool_name(glob_arg)` → (tool_name, arg_glob)。"""
    raw = str(pattern or "").strip()
    m = re.match(r"^([a-zA-Z0-9_:*?-]+)\s*\((.*)\)$", raw)
    if m:
        return m.group(1).strip(), m.group(2).strip() or "*"
    return raw, "*"


def _extract_arg_target(tool_name: str, args: dict[str, Any] | None) -> str:
    a = args or {}
    if tool_name in _CMD_TOOLS:
        return str(a.get("command") or "").strip()
    if tool_name in _FILE_TOOLS or is_project_tool(tool_name):
        return str(
            a.get("path")
            or a.get("target_path")
            or a.get("file_path")
            or a.get("subdir")
            or a.get("dir")
            or a.get("directory")
            or ""
        ).strip().replace("\\", "/")
    if tool_name == "web_fetch":
        return str(a.get("url") or "").strip()
    if tool_name == "delegate_subsession":
        return str(a.get("role") or "").strip()
    return str(a.get("path") or a.get("command") or a.get("query") or a.get("skill_id") or "").strip()


def _extract_all_path_candidates(tool_name: str, args: dict[str, Any] | None) -> list[str]:
    a = args or {}
    out: list[str] = []
    for key in (
        "path", "target_path", "file_path", "subdir", "dir", "directory",
        "from_path", "to_path", "scope_folder", "folder", "new_folder",
    ):
        val = str(a.get(key) or "").strip()
        if val:
            out.append(val)
    note_paths = a.get("note_paths")
    if isinstance(note_paths, list):
        for p in note_paths:
            ps = str(p or "").strip()
            if ps:
                out.append(ps)
    ops_list = a.get("ops")
    if isinstance(ops_list, list):
        for op in ops_list:
            if not isinstance(op, dict):
                continue
            for key in ("path", "src", "dst_path", "folder", "src_folder", "target_folder", "wrapper_folder", "drop_path", "keep_path"):
                val = str(op.get(key) or "").strip()
                if val:
                    out.append(val)
    return out


_SHELL_CHAIN_META_RE = re.compile(r"(?:[;|&`<>(){}%]|\$\(|\r|\n)")

_INTERPRETER_GRANT_HEADS: frozenset[str] = frozenset({
    "python", "python3", "py", "node", "powershell", "pwsh", "cmd",
    "sh", "bash", "perl", "ruby", "wscript", "cscript",
})


def _is_general_interpreter_head(head: str) -> bool:
    raw = str(head or "").strip().strip("\"'")
    if not raw:
        return False
    base = raw.replace("\\", "/").rsplit("/", 1)[-1].lower()
    for ext in (".exe", ".bat", ".cmd", ".com"):
        if base.endswith(ext):
            base = base[:-len(ext)]
            break
    if base in _INTERPRETER_GRANT_HEADS:
        return True
    return bool(re.fullmatch(r"python\d*(?:\.\d+)*", base))


def _pattern_matches(
    pattern: str,
    tool_name: str,
    args: dict[str, Any] | None,
    *,
    reject_chained_wildcard: bool = False,
) -> bool:
    t_pat, arg_pat = _parse_pattern(pattern)
    if not t_pat:
        return False
    if not fnmatch.fnmatchcase(tool_name.lower(), t_pat.lower()):
        return False
    target = _extract_arg_target(tool_name, args)
    has_wildcard = any(ch in arg_pat for ch in ("*", "?", "["))
    if reject_chained_wildcard and tool_name in _CMD_TOOLS and has_wildcard and target and _SHELL_CHAIN_META_RE.search(target):
        return False
    if arg_pat in ("", "*"):
        return True
    if not target:
        return False
    t_low = target.lower()
    p_low = arg_pat.lower()
    if fnmatch.fnmatchcase(t_low, p_low):
        return True
    # 支持匹配路径末尾文件名（如 *.md 匹配 src/docs/a.md）
    base = t_low.rsplit("/", 1)[-1]
    return fnmatch.fnmatchcase(base, p_low)


def check_immutable_safety(tool_name: str, args: dict[str, Any] | None) -> str | None:
    """不可绕过的硬安全护栏：保护密钥/环境/.git 文件、阻断目录穿越/NTFS 备用流与拦截高危/注入命令。"""
    if tool_name in _FILE_TOOLS or is_project_tool(tool_name):
        for cand in _extract_all_path_candidates(tool_name, args):
            err = check_sensitive_path(cand)
            if err:
                return err
            if is_project_tool(tool_name):
                if ":" in cand:
                    return f"安全护栏拦截：禁止路径包含非法冒号或备用数据流 `{cand}`。"
                slashed = cand.replace("\\", "/")
                if ".." in [seg for seg in slashed.split("/") if seg] or re.match(r"^[A-Za-z]:", cand) or cand.startswith(("/", "\\")):
                    return f"安全护栏拦截：禁止路径越界或绝对路径访问 `{cand}`。"

    target = _extract_arg_target(tool_name, args)
    if tool_name in _CMD_TOOLS and target:
        for rx in _DANGEROUS_CMD_PATTERNS:
            if rx.search(target):
                return f"安全护栏拦截：检测到高危破坏性或命令注入模式，已拒绝执行 `{target[:80]}`。"
        if _SENSITIVE_CMD_PATH_RE.search(target):
            return f"安全护栏拦截：禁止在项目命令中读取或修改敏感密钥/环境/`.git` 路径 `{target[:80]}`。"
    return None


_check_immutable_safety = check_immutable_safety


def list_rules() -> list[dict[str, str]]:
    raw = db.get_setting(RULES_SETTING_KEY, [])
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        pat = str(r.get("pattern") or "").strip()
        act = str(r.get("action") or "").strip().lower()
        if pat and act in VALID_ACTIONS:
            out.append({"pattern": pat, "action": act, "note": str(r.get("note") or "")[:120]})
    return out


def save_rules(rules: list[dict[str, Any]]) -> list[dict[str, str]]:
    clean: list[dict[str, str]] = []
    seen: set[str] = set()
    for r in rules or []:
        if not isinstance(r, dict):
            continue
        pat = str(r.get("pattern") or "").strip()[:120]
        act = str(r.get("action") or "").strip().lower()
        if not pat or act not in VALID_ACTIONS:
            from ..errors import DomainValueError
            raise DomainValueError("ERR_PERM_RULE_INVALID", params={"pattern": pat or str(r)})
        key = pat.lower()
        if key in seen:
            continue
        seen.add(key)
        clean.append({"pattern": pat, "action": act, "note": str(r.get("note") or "").strip()[:120]})
    db.set_setting(RULES_SETTING_KEY, clean)
    return clean


def add_rule(pattern: str, action: str, note: str = "") -> list[dict[str, str]]:
    pat = str(pattern or "").strip()[:120]
    act = str(action or "").strip().lower()
    if not pat or act not in VALID_ACTIONS:
        from ..errors import DomainValueError
        raise DomainValueError("ERR_PERM_RULE_PARAMS_INVALID")
    cur = [r for r in list_rules() if r["pattern"].lower() != pat.lower()]
    cur.append({"pattern": pat, "action": act, "note": str(note or "").strip()[:120]})
    return save_rules(cur)


def remove_rule(pattern: str) -> list[dict[str, str]]:
    key = str(pattern or "").strip().lower()
    cur = [r for r in list_rules() if r["pattern"].lower() != key]
    return save_rules(cur)


def grant_session(session_id: str | None, pattern: str) -> None:
    if not session_id or not pattern:
        return
    if len(_SESSION_GRANTS) > 128 and session_id not in _SESSION_GRANTS:
        oldest = next(iter(_SESSION_GRANTS))
        _SESSION_GRANTS.pop(oldest, None)
    _SESSION_GRANTS.setdefault(session_id, set()).add(pattern.strip())


def list_session_grants(session_id: str | None) -> list[str]:
    if not session_id:
        return []
    return sorted(_SESSION_GRANTS.get(session_id) or set())


def clear_session_grants(session_id: str | None = None) -> None:
    if session_id is None:
        _SESSION_GRANTS.clear()
    else:
        _SESSION_GRANTS.pop(session_id, None)


def suggest_grant_pattern(tool_name: str, args: dict[str, Any] | None) -> str:
    """为“本会话允许 / 永久允许”生成粒度合理的授权模式。"""
    target = _extract_arg_target(tool_name, args)
    if tool_name in _CMD_TOOLS and target:
        if _SHELL_CHAIN_META_RE.search(target):
            return f"{tool_name}({target})"
        try:
            tokens = shlex.split(target, posix=False)
        except ValueError:
            return f"{tool_name}({target})"
        if not tokens:
            return f"{tool_name}({target})"
        head = tokens[0]
        if any(ch.isspace() or ch in ("'", '"') for ch in head) or _is_general_interpreter_head(head):
            return f"{tool_name}({target})"
        return f"{tool_name}({head}*)"
    if tool_name in _FILE_TOOLS and target and "." in target.rsplit("/", 1)[-1]:
        ext = target.rsplit(".", 1)[-1]
        if len(ext) <= 8:
            return f"{tool_name}(*.{ext})"
    return f"{tool_name}(*)"


def evaluate_permission(
    tool_name: str,
    args: dict[str, Any] | None = None,
    *,
    mode: str | None = None,
    session_id: str | None = None,
    base_policy: str = "auto",
    base_deny_reason: str | None = None,
) -> tuple[str, str | None, str]:
    """分层评估最终权限策略，返回 `(policy, reason, matched_source)`，policy ∈ {auto, ask, deny}。"""
    # Layer 1: 不可绕过的硬安全护栏
    safety_err = _check_immutable_safety(tool_name, args)
    if safety_err:
        return "deny", safety_err, "safety_guard"

    # Layer 1.25: 单会话工程项目模式物理隔离（不可被全局规则或会话授权绕过）
    norm_mode = str(mode or "").strip().lower()
    proj_guard: dict[str, Any] | None = None
    if is_project_tool(tool_name):
        from . import project_workspace
        proj_guard = project_workspace.get_session_project_guard(session_id, mode=norm_mode or None)
        if not proj_guard.get("allowed"):
            return (
                "deny",
                str(proj_guard.get("reason") or "当前会话未开启工程项目模式或未绑定有效本地目录，已拒绝访问工程工具。"),
                str(proj_guard.get("source") or "project_mode_isolation"),
            )
        if is_project_write_tool(tool_name) and proj_guard.get("teach_mode") == "explain_only":
            return (
                "deny",
                "当前工程项目会话处于「只看只教」只读模式，禁止直接修改本地项目文件或执行命令。",
                "project_explain_only",
            )
        # 结合真实绑定根目录进行符号链接与越界硬墙校验（不可被 allow_session 绕过）
        bound_root = (proj_guard.get("project") or {}).get("root_path")
        if bound_root:
            for cand in _extract_all_path_candidates(tool_name, args):
                bound_err = project_workspace.check_project_path_boundary(bound_root, cand)
                if bound_err:
                    return "deny", bound_err, "safety_guard"

    # Layer 1.5: 只读教学场景（精读/费曼/出题/考测）物理阻断一切写盘工具，不可被会话授权或 allow 规则绕过
    if is_read_only_teaching_mode(norm_mode) and is_write_disk_tool(tool_name, args):
        lbl = _MODE_CN_LABELS.get(norm_mode, norm_mode)
        reason = (
            base_deny_reason
            or f"当前处于「{lbl}」只读教学场景，已物理阻断写盘工具 `{tool_name}`；如需写入笔记或修改文件请切换至「自由对话」模式。"
        )
        return "deny", reason, f"readonly_mode_block:{norm_mode}"

    # Layer 2: 显式 Deny（工具/模式级 deny + 参数级 deny）
    if base_policy == "deny":
        return "deny", base_deny_reason or "该工具已被策略禁止。", "base_deny"
    rules = list_rules()
    for r in rules:
        if r["action"] == "deny" and _pattern_matches(r["pattern"], tool_name, args):
            reason = r.get("note") or f"命中用户禁止规则 `{r['pattern']}`。"
            return "deny", reason, f"rule_deny:{r['pattern']}"

    # Layer 3: 会话级临时授权（allow_session，严格限定于当前 session_id）
    if session_id:
        for pat in _SESSION_GRANTS.get(session_id) or ():
            if _pattern_matches(pat, tool_name, args, reject_chained_wildcard=True):
                return "auto", None, f"session_grant:{pat}"
        if (
            proj_guard is not None
            and is_project_edit_tool(tool_name)
            and proj_guard.get("approval_tier") == "allow_session"
        ):
            return "auto", None, "session_approval_tier:allow_session"

    # 工程项目写文件工具默认必须经当前会话红绿差异审批（绝不因全局 allow 规则静默绕过）
    if is_project_edit_tool(tool_name):
        return "ask", None, "project_edit_confirm"

    # Layer 4: 细粒度参数规则（ask 优先于 allow 以偏安全，或按显式配置生效）
    for r in rules:
        if r["action"] == "ask" and _pattern_matches(r["pattern"], tool_name, args):
            return "ask", r.get("note") or None, f"rule_ask:{r['pattern']}"
    for r in rules:
        if r["action"] == "allow" and _pattern_matches(r["pattern"], tool_name, args, reject_chained_wildcard=True):
            return "auto", None, f"rule_allow:{r['pattern']}"

    return base_policy, base_deny_reason, "base"


__all__ = [
    "WRITE_DISK_TOOLS", "READ_ONLY_TEACHING_MODES",
    "PROJECT_READ_TOOLS", "PROJECT_WRITE_TOOLS", "PROJECT_EDIT_TOOLS", "PROJECT_TOOLS",
    "is_write_disk_tool", "is_read_only_teaching_mode",
    "is_project_tool", "is_project_write_tool", "is_project_edit_tool",
    "check_sensitive_path", "check_immutable_safety",
    "list_rules", "save_rules", "add_rule", "remove_rule",
    "grant_session", "list_session_grants", "clear_session_grants",
    "suggest_grant_pattern", "evaluate_permission",
]
