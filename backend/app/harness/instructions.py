"""层级项目与知识库指令发现器（对标 Claude Code CLAUDE.md / OpenCode AGENTS.md / Antigravity Rules）。

按确定性优先级自动发现并安全合并：
1. 笔记库根目录全局规范：`Vault/KNOWWEAVE.md` 或 `Vault/_instructions.md`
2. 当前学科目录规范：`Vault/<subject>/KNOWWEAVE.md`（按会话主题/学科匹配）
3. 关联本地项目规范：`project_root/{KNOWWEAVE.md, AGENTS.md, CLAUDE.md, .cursorrules}` 及 `.knowweave/rules/*.md`

设计原则：
- 受严格硬字符上限约束（默认 1,600 字），绝不撑爆上下文；
- 在会话启动时冻结进 `frozen_prefix`，整会话 100% 吃满 KV 提示缓存；
- 严格防路径穿越，不读取项目/笔记库根目录以外的任何文件。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .. import config

MAX_TOTAL_INSTRUCTION_CHARS = 1600
MAX_SINGLE_FILE_CHARS = 900

_PROJECT_RULE_FILENAMES: tuple[str, ...] = (
    "KNOWWEAVE.md",
    "AGENTS.md",
    "CLAUDE.md",
    ".cursorrules",
)
_VAULT_RULE_FILENAMES: tuple[str, ...] = (
    "KNOWWEAVE.md",
    "_instructions.md",
)


def _read_rule_file(fp: Path, max_chars: int = MAX_SINGLE_FILE_CHARS) -> str:
    try:
        if not fp.is_file():
            return ""
        raw = fp.read_bytes()
        if b"\x00" in raw[:1024]:
            return ""
        text = raw[: max_chars * 4].decode("utf-8", errors="replace").strip()
        if len(text) > max_chars:
            text = text[:max_chars].rstrip() + "\n…（规则已按预算截断）"
        return text
    except Exception:  # noqa: BLE001
        return ""


def _safe_under(root: Path, cand: Path) -> bool:
    try:
        r = root.resolve()
        c = cand.resolve()
        return c == r or c.is_relative_to(r)
    except Exception:  # noqa: BLE001
        return False


def discover_instructions(
    *,
    subject: str | None = None,
    project_root: str | Path | None = None,
    max_chars: int = MAX_TOTAL_INSTRUCTION_CHARS,
) -> dict[str, Any]:
    """发现并汇总当前生效的层级指令，返回 `{sources, text, chars, truncated}`。"""
    cap = max(200, int(max_chars or MAX_TOTAL_INSTRUCTION_CHARS))
    sources: list[dict[str, Any]] = []
    seen_paths: set[str] = set()

    def _collect(scope: str, label: str, root: Path, cand: Path) -> None:
        if not _safe_under(root, cand):
            return
        try:
            key = str(cand.resolve()).lower()
        except Exception:  # noqa: BLE001
            return
        if key in seen_paths:
            return
        body = _read_rule_file(cand)
        if not body:
            return
        seen_paths.add(key)
        sources.append({
            "scope": scope,
            "label": label,
            "path": str(cand.resolve()),
            "chars": len(body),
            "content": body,
        })

    # 1. 笔记库全局规范
    try:
        vroot = config.vault_dir().resolve()
        if vroot.is_dir():
            for fn in _VAULT_RULE_FILENAMES:
                _collect("vault_global", f"笔记库规范 ({fn})", vroot, vroot / fn)
            # 2. 当前学科目录规范
            subj = str(subject or "").strip().replace("\\", "/").strip("/")
            if subj and ".." not in subj.split("/") and not subj.startswith("."):
                sdir = vroot / subj
                if sdir.is_dir():
                    for fn in _VAULT_RULE_FILENAMES:
                        _collect("vault_subject", f"学科规范 ({subj}/{fn})", vroot, sdir / fn)
    except Exception:  # noqa: BLE001
        pass

    # 3. 关联本地项目规范
    proj_path: Path | None = None
    if project_root:
        proj_path = Path(project_root)
    else:
        try:
            from . import project_workspace
            ap = project_workspace.get_active_project()
            if ap and ap.get("root_path"):
                proj_path = Path(ap["root_path"])
        except Exception:  # noqa: BLE001
            proj_path = None

    if proj_path and proj_path.is_dir():
        proot = proj_path.resolve()
        for fn in _PROJECT_RULE_FILENAMES:
            _collect("project_root", f"项目规范 ({fn})", proot, proot / fn)
        rules_dir = proot / ".knowweave" / "rules"
        if rules_dir.is_dir() and _safe_under(proot, rules_dir):
            for md in sorted(rules_dir.glob("*.md"))[:6]:
                _collect("project_rule", f"项目子规则 (.knowweave/rules/{md.name})", proot, md)

    # 按预算拼接，保证稳定顺序与硬字数边界
    blocks: list[str] = []
    used = 0
    truncated = False
    included: list[dict[str, Any]] = []
    for s in sources:
        header = f"### [{s['scope']}] {s['label']}"
        block = f"{header}\n{s['content']}"
        if used + len(block) + 2 > cap:
            rem = cap - used - len(header) - 16
            if rem >= 80:
                block = f"{header}\n{s['content'][:rem].rstrip()}…"
                blocks.append(block)
                included.append({**s, "included": True, "truncated": True})
            truncated = True
            break
        blocks.append(block)
        used += len(block) + 2
        included.append({**s, "included": True, "truncated": False})

    text = "\n\n".join(blocks)
    return {
        "sources": [{k: v for k, v in it.items() if k != "content"} for it in included],
        "count": len(included),
        "text": text,
        "chars": len(text),
        "limit": cap,
        "truncated": truncated,
    }


__all__ = ["discover_instructions", "MAX_TOTAL_INSTRUCTION_CHARS"]
