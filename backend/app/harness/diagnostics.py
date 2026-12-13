"""工具输出溢写落盘（Tool Output Spillover）与写后即时轻量语法诊断（Post-Edit LSP-lite Diagnostics）。

设计对标：
- Claude Code / OpenCode / DeepSeek Harness：超长工具输出不硬截断丢弃尾部报错，而是保留头尾摘要并将全文落盘，
  附带 `spill_id` 供模型通过 `read_tool_output(spill_id=...)` 按需分段精读。
- Antigravity / Claude Code / Zcode：每次写代码文件后立即执行毫秒级零依赖语法检查，有语法错误当场回报模型修正。
"""
from __future__ import annotations

import ast
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .. import config, db
from ..util import count_tokens

SPILL_TOKEN_THRESHOLD = 2400
MAX_SPILL_FILES = 200
_SPILL_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,64}$")


def _spill_dir() -> Path:
    d = (config.data_dir() / "tool_outputs").resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _prune_old_spills(d: Path) -> None:
    try:
        files = sorted(d.glob("*.txt"), key=lambda p: p.stat().st_mtime)
        if len(files) > MAX_SPILL_FILES:
            for old in files[: len(files) - MAX_SPILL_FILES]:
                try:
                    old.unlink()
                except OSError:
                    pass
    except Exception:  # noqa: BLE001
        pass


def spill_if_large(
    output: str,
    *,
    run_id: str | None = None,
    tool_name: str = "tool",
    max_tokens: int = SPILL_TOKEN_THRESHOLD,
) -> tuple[str, str | None]:
    """若工具输出超过预算，落盘完整原文并返回「头 62% + 尾 26% + spill_id 提示」；否则原样返回。"""
    text = str(output or "")
    if not text or count_tokens(text) <= max_tokens:
        return text, None

    d = _spill_dir()
    safe_tool = re.sub(r"[^a-zA-Z0-9_-]+", "_", tool_name or "tool")[:20] or "tool"
    prefix = (re.sub(r"[^a-zA-Z0-9_-]+", "", str(run_id or ""))[:10] or "run")
    spill_id = f"{prefix}_{safe_tool}_{db.new_id()[:8]}"
    fp = (d / f"{spill_id}.txt").resolve()
    fp.write_text(text, encoding="utf-8")
    _prune_old_spills(d)

    # 按字符近似换算头尾窗口（尽量保留头部结构与尾部报错栈/测试汇总）
    total_chars = len(text)
    ratio = max_tokens / max(1, count_tokens(text))
    target_chars = max(600, int(total_chars * ratio * 0.88))
    head_n = max(320, int(target_chars * 0.66))
    tail_n = max(180, int(target_chars * 0.28))
    if head_n + tail_n >= total_chars:
        return text, None
    omitted = total_chars - head_n - tail_n
    marker = (
        f"\n\n...[工具 `{tool_name}` 输出过长，中间已省略 {omitted} 字；"
        f"完整原文（共 {total_chars} 字）已安全落盘 spill_id={spill_id}，"
        f"需要中间细节请调用 read_tool_output(spill_id=\"{spill_id}\", offset={head_n}, limit=3200)]...\n\n"
    )
    return text[:head_n] + marker + text[-tail_n:], spill_id


def read_spill_output(spill_id: str, offset: int = 0, limit: int = 3200) -> dict[str, Any] | None:
    sid = str(spill_id or "").strip()
    if not _SPILL_ID_RE.match(sid):
        return None
    d = _spill_dir()
    fp = (d / f"{sid}.txt").resolve()
    if not fp.is_relative_to(d) or not fp.is_file():
        return None
    full = fp.read_text(encoding="utf-8", errors="replace")
    total = len(full)
    start = max(0, int(offset or 0))
    span = min(6000, max(200, int(limit or 3200)))
    end = min(total, start + span)
    return {
        "spill_id": sid,
        "total": total,
        "start": start,
        "end": end,
        "chunk": full[start:end],
        "remaining": max(0, total - end),
    }


# ------------------------------------------------------------------ 写后即时轻量语法诊断 (LSP-lite)
_BRACE_LANG_EXTS = {".c", ".h", ".cpp", ".hpp", ".cc", ".cxx", ".java", ".js", ".jsx", ".ts", ".tsx", ".cs", ".go", ".rs", ".css"}


def _check_balanced_delimiters(text: str) -> list[dict[str, Any]]:
    """跳过字符串与 //、/* */ 注释的 C 族/JS 括号配对检查。"""
    pairs = {"(": ")", "[": "]", "{": "}"}
    closing = {")": "(", "]": "[", "}": "{"}
    stack: list[tuple[str, int, int]] = []
    issues: list[dict[str, Any]] = []
    i, n = 0, len(text)
    line, col = 1, 1
    in_str: str | None = None
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "\n":
            line += 1
            col = 1
            in_line_comment = False
            if in_str in ("'", '"'):
                in_str = None
            i += 1
            continue
        if in_line_comment:
            i += 1
            col += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                col += 2
            else:
                i += 1
                col += 1
            continue
        if in_str:
            if ch == "\\":
                i += 2
                col += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            col += 1
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            col += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            col += 2
            continue
        if ch in ('"', "'", "`"):
            in_str = ch
            i += 1
            col += 1
            continue
        if ch in pairs:
            stack.append((ch, line, col))
        elif ch in closing:
            if not stack or stack[-1][0] != closing[ch]:
                issues.append({"line": line, "col": col, "message": f"多余或不匹配的闭合符号 `{ch}`"})
                if len(issues) >= 3:
                    break
            else:
                stack.pop()
        i += 1
        col += 1

    if stack and len(issues) < 3:
        op, ln, cl = stack[-1]
        issues.append({"line": ln, "col": cl, "message": f"未闭合的 `{op}`（期望 `{pairs[op]}`）"})
    return issues


def diagnose_code(path: str, content: str) -> dict[str, Any]:
    """零外部依赖的毫秒级写后语法诊断（Python / JSON / XML-SVG / C-JS 括号配对）。"""
    p = str(path or "").strip()
    ext = ("." + p.rsplit(".", 1)[-1].lower()) if "." in p.rsplit("/", 1)[-1] else ""
    src = str(content or "")
    issues: list[dict[str, Any]] = []

    if ext == ".py":
        try:
            ast.parse(src, filename=p or "<string>")
        except SyntaxError as e:
            issues.append({
                "line": int(e.lineno or 1),
                "col": int(e.offset or 1),
                "message": f"Python 语法错误: {e.msg}",
            })
        lang = "python"
    elif ext == ".json":
        try:
            json.loads(src)
        except json.JSONDecodeError as e:
            issues.append({
                "line": int(e.lineno or 1),
                "col": int(e.colno or 1),
                "message": f"JSON 语法错误: {e.msg}",
            })
        lang = "json"
    elif ext in (".xml", ".svg"):
        try:
            ET.fromstring(src)
        except ET.ParseError as e:
            ln, cl = getattr(e, "position", (1, 1)) or (1, 1)
            issues.append({"line": int(ln), "col": int(cl), "message": f"XML/SVG 解析错误: {e}"})
        lang = ext.lstrip(".")
    elif ext in _BRACE_LANG_EXTS:
        issues = _check_balanced_delimiters(src)
        lang = ext.lstrip(".")
    else:
        lang = ext.lstrip(".") or "text"

    ok = len(issues) == 0
    if ok:
        summary = ""
    else:
        lines = [f"  - 第 {it['line']} 行第 {it['col']} 列：{it['message']}" for it in issues[:3]]
        summary = f"[写后即时语法诊断发现 {len(issues)} 处问题，请立即修正]\n" + "\n".join(lines)
    return {"ok": ok, "language": lang, "issues": issues, "summary": summary}


__all__ = ["SPILL_TOKEN_THRESHOLD", "spill_if_large", "read_spill_output", "diagnose_code"]
