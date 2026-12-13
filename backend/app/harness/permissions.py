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
from typing import Any

from .. import db

RULES_SETTING_KEY = "permission_rules"
VALID_ACTIONS = ("allow", "ask", "deny")

# 不可绕过的敏感凭证路径模式
_SENSITIVE_PATH_PATTERNS: tuple[str, ...] = (
    "*.pem", "*.key", "*.p12", "*.pfx",
    "id_rsa", "id_rsa.*", "id_ed25519", "id_ed25519.*",
    "secrets.json", "credentials.json", ".netrc", ".npmrc", ".pypirc",
)
_ENV_SAFE_ALLOW = (".env.example", ".env.sample", ".env.template", ".env.dist")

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

_FILE_TOOLS = {
    "edit_project_file", "read_project_file", "write_practice_file",
    "read_user_file", "create_note", "update_note", "append_note", "write_note_outline",
    "patch_note", "delete_note", "write_file", "edit_file", "patch_file", "delete_file",
}
_CMD_TOOLS = {"run_project_check"}

# 只读教学场景物理阻断的一切写盘/变更类工具（不可被会话授权或用户 allow 规则绕过）
WRITE_DISK_TOOLS: frozenset[str] = frozenset({
    "create_note",
    "update_note",
    "append_note",
    "patch_note",
    "delete_note",
    "write_note_outline",
    "write_practice_file",
    "edit_project_file",
    "run_project_check",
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
    if tool_name in _FILE_TOOLS:
        return str(a.get("path") or a.get("target_path") or a.get("file_path") or "").strip().replace("\\", "/")
    if tool_name == "web_fetch":
        return str(a.get("url") or "").strip()
    if tool_name == "delegate_subsession":
        return str(a.get("role") or "").strip()
    return str(a.get("path") or a.get("command") or a.get("query") or a.get("skill_id") or "").strip()


def _pattern_matches(pattern: str, tool_name: str, args: dict[str, Any] | None) -> bool:
    t_pat, arg_pat = _parse_pattern(pattern)
    if not t_pat:
        return False
    if not fnmatch.fnmatchcase(tool_name.lower(), t_pat.lower()):
        return False
    if arg_pat in ("", "*"):
        return True
    target = _extract_arg_target(tool_name, args)
    if not target:
        return False
    t_low = target.lower()
    p_low = arg_pat.lower()
    if fnmatch.fnmatchcase(t_low, p_low):
        return True
    # 支持匹配路径末尾文件名（如 *.md 匹配 src/docs/a.md）
    base = t_low.rsplit("/", 1)[-1]
    return fnmatch.fnmatchcase(base, p_low)


def _check_immutable_safety(tool_name: str, args: dict[str, Any] | None) -> str | None:
    """不可绕过的硬安全护栏：保护密钥文件与拦截高危/注入命令。"""
    target = _extract_arg_target(tool_name, args)
    if tool_name in _FILE_TOOLS and target:
        low = target.lower()
        base = low.rsplit("/", 1)[-1]
        if base in _ENV_SAFE_ALLOW:
            return None
        if base == ".env" or base.startswith(".env."):
            return f"安全护栏拦截：禁止通过工具直接访问敏感环境文件 `{base}`。"
        if "/.ssh/" in f"/{low}" or low.startswith(".ssh/"):
            return f"安全护栏拦截：禁止访问 SSH 密钥路径 `{target}`。"
        if low.endswith("/.git/config") or low == ".git/config":
            return "安全护栏拦截：禁止修改 `.git/config`。"
        for pat in _SENSITIVE_PATH_PATTERNS:
            if fnmatch.fnmatchcase(base, pat):
                return f"安全护栏拦截：禁止通过工具访问敏感凭证文件 `{base}`。"

    if tool_name in _CMD_TOOLS and target:
        for rx in _DANGEROUS_CMD_PATTERNS:
            if rx.search(target):
                return f"安全护栏拦截：检测到高危破坏性或命令注入模式，已拒绝执行 `{target[:80]}`。"
    return None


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
            raise ValueError(f"无效权限规则：{r}（action 须为 allow / ask / deny）")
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
        raise ValueError("pattern 不能为空且 action 须为 allow / ask / deny")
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
        head = target.split()[0]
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

    # Layer 1.5: 只读教学场景（精读/费曼/出题/考测）物理阻断一切写盘工具，不可被会话授权或 allow 规则绕过
    norm_mode = str(mode or "").strip().lower()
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

    # Layer 3: 会话级临时授权（allow_session）
    if session_id:
        for pat in _SESSION_GRANTS.get(session_id) or ():
            if _pattern_matches(pat, tool_name, args):
                return "auto", None, f"session_grant:{pat}"

    # Layer 4: 细粒度参数规则（ask 优先于 allow 以偏安全，或按显式配置生效）
    for r in rules:
        if r["action"] == "ask" and _pattern_matches(r["pattern"], tool_name, args):
            return "ask", r.get("note") or None, f"rule_ask:{r['pattern']}"
    for r in rules:
        if r["action"] == "allow" and _pattern_matches(r["pattern"], tool_name, args):
            return "auto", None, f"rule_allow:{r['pattern']}"

    return base_policy, base_deny_reason, "base"


__all__ = [
    "WRITE_DISK_TOOLS", "READ_ONLY_TEACHING_MODES",
    "is_write_disk_tool", "is_read_only_teaching_mode",
    "list_rules", "save_rules", "add_rule", "remove_rule",
    "grant_session", "list_session_grants", "clear_session_grants",
    "suggest_grant_pattern", "evaluate_permission",
]
