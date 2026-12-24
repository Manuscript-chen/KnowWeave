"""Obsidian 兼容的 Markdown 解析器（纯函数，无 I/O、无数据库依赖）。

支持：
- YAML frontmatter（自实现的 YAML 子集：标量、引号字符串、块列表 ``- x``、行内列表 ``[a, b]``、
  行内字典 ``{a: 1}``、嵌套字典、``|`` / ``>`` 块标量、注释）；
- 双链 ``[[目标]]``、``[[目标#标题|别名]]``、``[[目标^块id]]`` / ``[[目标#^块id]]``、嵌入 ``![[文件]]``；
  表格中的转义竖线 ``[[目标\\|别名]]``；
- 标签 ``#标签``、``#a/b``（排除代码块、行内代码、URL、链接内部；纯数字不算标签），以及 frontmatter 的
  ``tags`` / ``tag``；别名取 frontmatter 的 ``aliases`` / ``alias``；
- 行尾块 id ``^block-id``（独占一行时指向上一段落）；
- ATX 标题 ``# 标题``。

行号约定：所有 ``line`` 字段均为 **整个文件内的 1 起始行号**（包含 frontmatter 所占行），便于编辑器跳转。
"""
from __future__ import annotations

import json
import posixpath
import re
from typing import Any, Iterator

from ..errors import DomainValueError

__all__ = [
    "parse_markdown",
    "dump_frontmatter",
    "render_note",
    "split_frontmatter",
    "parse_yaml",
    "content_lines",
    "iter_link_spans",
    "split_link_inner",
]

# ---------------------------------------------------------------- 正则
_FENCE_RE = re.compile(r"^([ \t]*(?:>[ \t]*)*)(`{3,}|~{3,})")
_CODE_DIRECTIVE_TAGS: frozenset[str] = frozenset({
    "include",
    "define",
    "ifdef",
    "ifndef",
    "endif",
    "elif",
    "undef",
    "pragma",
    "error",
    "warning",
    "line",
    "region",
    "endregion",
    "import",
})
_HEX_COLOR_TAG_RE = re.compile(r"^[0-9a-f]{6}(?:[0-9a-f]{2})?$", re.I)
_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
_LINK_RE = re.compile(r"(!?)\[\[([^\[\]\n]+?)\]\]")
_INLINE_CODE_RE = re.compile(r"(`+)(.+?)\1")
_COMMENT_RE = re.compile(r"%%.*?%%")
_URL_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://\S+")
_MD_LINK_URL_RE = re.compile(r"\]\([^)\s]*\)")
# 标签：行首或空白/中文标点之后的 #xxx；支持紧邻的平衡英文括号注释如 #脏位(Dirty Bit)，绝不截断出半边括号
_TAG_RE = re.compile(
    r"(?:^|(?<=[\s，。；：、（(]))#([\w\-/]+(?:\([A-Za-z0-9][A-Za-z0-9 \-_/+]{0,31}\))?)"
)
_BLOCK_RE = re.compile(r"(?:^|\s)\^([A-Za-z0-9][A-Za-z0-9\-]*)\s*$")
_INT_RE = re.compile(r"[-+]?\d+")
_FLOAT_RE = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+(?:\.\d*)?[eE][-+]?\d+)")
_KEY_RE = re.compile(
    r"""^(?P<key>"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s:#'"\[\]{},][^:]*?)\s*:(?:[ \t]+(?P<val>.*)|$)"""
)


# ================================================================ frontmatter 切分
def split_frontmatter(text: str) -> tuple[str | None, str, int]:
    """切分 frontmatter。

    返回 ``(yaml 文本或 None, 正文, 正文起始的 0 起始行号)``。frontmatter 必须从第一行 ``---`` 开始，
    以单独一行 ``---`` 或 ``...`` 结束；没有闭合标记时视为没有 frontmatter。
    """
    t = (text or "").replace("\r\n", "\n")
    if t.startswith("\ufeff"):
        t = t[1:]
    lines = t.split("\n")
    if not lines or lines[0].rstrip() != "---":
        return None, t, 0
    for j in range(1, len(lines)):
        if lines[j].rstrip() in ("---", "..."):
            return "\n".join(lines[1:j]), "\n".join(lines[j + 1:]), j + 1
    return None, t, 0


# ================================================================ YAML 子集解析
def parse_yaml(text: str | None) -> dict:
    """解析 YAML 子集，返回 dict（顶层不是映射或解析失败时返回空 dict，永不抛异常）。"""
    if not text or not text.strip():
        return {}
    lines = [re.sub(r"^\t+", lambda m: "  " * len(m.group(0)), ln).rstrip()
             for ln in text.replace("\r\n", "\n").split("\n")]
    try:
        start = _skip(lines, 0)
        val, _ = _parse_node(lines, start)
    except (RecursionError, ValueError, IndexError):
        return {}
    return val if isinstance(val, dict) else {}


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _is_blank(line: str) -> bool:
    s = line.strip()
    return not s or s.startswith("#")


def _skip(lines: list[str], i: int) -> int:
    while i < len(lines) and _is_blank(lines[i]):
        i += 1
    return i


def _is_seq(s: str) -> bool:
    return s == "-" or s.startswith("- ")


def _parse_node(lines: list[str], i: int) -> tuple[Any, int]:
    if i >= len(lines):
        return None, i
    ind = _indent(lines[i])
    if _is_seq(lines[i].strip()):
        return _parse_seq(lines, i, ind)
    return _parse_map(lines, i, ind)


def _parse_map(lines: list[str], i: int, indent: int) -> tuple[dict, int]:
    out: dict[str, Any] = {}
    n = len(lines)
    while True:
        i = _skip(lines, i)
        if i >= n:
            break
        line = lines[i]
        ind = _indent(line)
        if ind < indent:
            break
        s = line.strip()
        if ind > indent:  # 不合法的多余缩进，跳过
            i += 1
            continue
        if _is_seq(s):
            break
        m = _KEY_RE.match(s)
        if not m:
            i += 1
            continue
        key = _unquote_key(m.group("key"))
        rest = (m.group("val") or "").strip()
        if re.fullmatch(r"[|>][+-]?\d?", rest):
            val, i = _block_scalar(lines, i + 1, ind, folded=rest[0] == ">", chomp="-" in rest)
        elif rest == "":
            j = _skip(lines, i + 1)
            if j < n and (_indent(lines[j]) > ind or (_indent(lines[j]) == ind and _is_seq(lines[j].strip()))):
                val, i = _parse_node(lines, j)
            else:
                val, i = None, i + 1
        else:
            val, i = _scalar(rest), i + 1
        out[key] = val
    return out, i


def _parse_seq(lines: list[str], i: int, indent: int) -> tuple[list, int]:
    out: list[Any] = []
    n = len(lines)
    while True:
        i = _skip(lines, i)
        if i >= n:
            break
        line = lines[i]
        ind = _indent(line)
        s = line.strip()
        if ind != indent or not _is_seq(s):
            break
        after = s[1:]
        rest = after.strip()
        if rest == "":
            j = _skip(lines, i + 1)
            if j < n and _indent(lines[j]) > indent:
                val, i = _parse_node(lines, j)
            else:
                val, i = None, i + 1
        elif rest[0] not in "[{" and _KEY_RE.match(rest):
            # "- key: value" 形式：把该行改写为对齐的映射行，按映射解析
            col = ind + 1 + (len(after) - len(after.lstrip()))
            lines[i] = " " * col + rest
            val, i = _parse_map(lines, i, col)
        else:
            val, i = _scalar(rest), i + 1
        out.append(val)
    return out, i


def _block_scalar(lines: list[str], i: int, parent_ind: int, *, folded: bool, chomp: bool) -> tuple[str, int]:
    """解析 ``|`` / ``>`` 块标量。"""
    buf: list[str] = []
    block_ind: int | None = None
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            buf.append("")
            i += 1
            continue
        ind = _indent(line)
        if ind <= parent_ind:
            break
        if block_ind is None:
            block_ind = ind
        buf.append(line[min(block_ind, ind):])
        i += 1
    while buf and buf[-1] == "":
        buf.pop()
    if folded:
        paras: list[list[str]] = [[]]
        for ln in buf:
            if ln == "":
                paras.append([])
            else:
                paras[-1].append(ln)
        text = "\n".join(" ".join(p) for p in paras)
    else:
        text = "\n".join(buf)
    if not chomp and text:
        text += "\n"
    return text, i


def _unquote_key(k: str) -> str:
    k = k.strip()
    if len(k) >= 2 and k[0] in "\"'" and k[-1] == k[0]:
        return str(_unquote(k))
    return k


def _find_quote_end(s: str, start: int) -> int:
    """返回从 start 处引号开始的字符串的闭合引号下标；未闭合返回 -1。"""
    q = s[start]
    i = start + 1
    while i < len(s):
        c = s[i]
        if q == '"' and c == "\\":
            i += 2
            continue
        if c == q:
            if q == "'" and i + 1 < len(s) and s[i + 1] == "'":
                i += 2
                continue
            return i
        i += 1
    return -1


def _unquote(tok: str) -> str:
    if tok[0] == '"':
        try:
            return json.loads(tok)
        except ValueError:
            return tok[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return tok[1:-1].replace("''", "'")


def _scalar(s: str) -> Any:
    """解析单个标量（含引号字符串、行内列表/字典、数字、布尔、null）。"""
    s = s.strip()
    if not s:
        return None
    if s[0] in "\"'":
        end = _find_quote_end(s, 0)
        return _unquote(s[:end + 1]) if end > 0 else s
    if s[0] in "[{":
        try:
            val, pos = _flow_value(s, 0)
            rest = s[pos:].strip()
            if rest and not rest.startswith("#"):
                return s
            return val
        except (ValueError, IndexError):
            return s
    m = re.search(r"\s+#", s)
    if m and m.start() > 0:
        s = s[:m.start()].rstrip()
    return _plain(s)


def _plain(s: str) -> Any:
    low = s.lower()
    if low in ("null", "~", ""):
        return None
    if low == "true":
        return True
    if low == "false":
        return False
    if _INT_RE.fullmatch(s):
        try:
            return int(s)
        except ValueError:
            return s
    if _FLOAT_RE.fullmatch(s):
        try:
            return float(s)
        except ValueError:
            return s
    return s


def _flow_value(s: str, i: int, stops: str = ",]}") -> tuple[Any, int]:
    """解析行内（flow）值：``[a, b]``、``{k: v}``、引号字符串或普通标量。返回 (值, 结束位置)。"""
    n = len(s)
    while i < n and s[i] in " \t":
        i += 1
    if i >= n:
        raise DomainValueError("ERR_VAULT_YAML_UNEXPECTED_END")
    c = s[i]
    if c == "[":
        items: list[Any] = []
        i += 1
        while True:
            while i < n and s[i] in " \t":
                i += 1
            if i >= n:
                raise DomainValueError("ERR_VAULT_YAML_UNCLOSED_LIST")
            if s[i] == "]":
                return items, i + 1
            v, i = _flow_value(s, i)
            items.append(v)
            while i < n and s[i] in " \t":
                i += 1
            if i < n and s[i] == ",":
                i += 1
            elif i < n and s[i] == "]":
                continue
            else:
                raise DomainValueError("ERR_VAULT_YAML_LIST_SYNTAX")
    if c == "{":
        obj: dict[str, Any] = {}
        i += 1
        while True:
            while i < n and s[i] in " \t":
                i += 1
            if i >= n:
                raise DomainValueError("ERR_VAULT_YAML_UNCLOSED_DICT")
            if s[i] == "}":
                return obj, i + 1
            k, i = _flow_value(s, i, stops=",:}")
            while i < n and s[i] in " \t":
                i += 1
            if i < n and s[i] == ":":
                v, i = _flow_value(s, i + 1)
            else:
                v = None
            obj[str(k)] = v
            while i < n and s[i] in " \t":
                i += 1
            if i < n and s[i] == ",":
                i += 1
            elif i < n and s[i] == "}":
                continue
            else:
                raise DomainValueError("ERR_VAULT_YAML_DICT_SYNTAX")
    if c in "\"'":
        end = _find_quote_end(s, i)
        if end < 0:
            raise DomainValueError("ERR_VAULT_YAML_UNCLOSED_QUOTE")
        return _unquote(s[i:end + 1]), end + 1
    j = i
    while j < n and s[j] not in stops:
        j += 1
    return _plain(s[i:j].strip()), j


# ================================================================ YAML 输出
_UNSAFE_START = set("-?:,[]{}#&*!|>'\"%@`")
_RESERVED_WORDS = {"null", "~", "true", "false", "yes", "no", "on", "off"}


def _needs_quote(s: str) -> bool:
    if s == "" or s != s.strip():
        return True
    if s[0] in _UNSAFE_START:
        return True
    if any(x in s for x in ("\n", "\r", "\t", ": ", " #")) or s.endswith(":"):
        return True
    if s.lower() in _RESERVED_WORDS:
        return True
    return bool(_INT_RE.fullmatch(s) or _FLOAT_RE.fullmatch(s))


def _dump_scalar(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return json.dumps(str(v))
        return repr(v)
    if isinstance(v, (list, tuple, dict)):
        return json.dumps(v, ensure_ascii=False, default=str)
    s = str(v)
    return json.dumps(s, ensure_ascii=False) if _needs_quote(s) else s


def _dump_key(k: Any) -> str:
    s = str(k)
    return json.dumps(s, ensure_ascii=False) if (_needs_quote(s) or ":" in s) else s


def _dump_kv(key: Any, v: Any, indent: int) -> list[str]:
    pad = " " * indent
    k = _dump_key(key)
    if v is None:
        return [f"{pad}{k}:"]
    if isinstance(v, dict):
        if not v:
            return [f"{pad}{k}: {{}}"]
        out = [f"{pad}{k}:"]
        for kk, vv in v.items():
            out += _dump_kv(kk, vv, indent + 2)
        return out
    if isinstance(v, (list, tuple, set)):
        items = list(v)
        if not items:
            return [f"{pad}{k}: []"]
        return [f"{pad}{k}:"] + [f"{pad}  - {_dump_scalar(x)}" for x in items]
    return [f"{pad}{k}: {_dump_scalar(v)}"]


def dump_frontmatter(fm: dict | None) -> str:
    """把字典序列化为 frontmatter 文本（含首尾 ``---`` 与结尾换行）；空字典返回空串。

    输出与 :func:`parse_yaml` 可往返：列表用块风格（Obsidian 习惯），嵌套字典用缩进，必要时字符串加双引号。
    """
    if not fm:
        return ""
    if not isinstance(fm, dict):
        raise DomainValueError("ERR_VAULT_FRONTMATTER_NOT_DICT")
    lines = ["---"]
    for k, v in fm.items():
        lines += _dump_kv(k, v, 0)
    lines.append("---")
    return "\n".join(lines) + "\n"


def render_note(frontmatter: dict | None, body: str | None) -> str:
    """组合 frontmatter 与正文为完整笔记文本。"""
    return dump_frontmatter(frontmatter or {}) + (body or "")


# ================================================================ 正文扫描
def _mask(pattern: re.Pattern, s: str) -> str:
    return pattern.sub(lambda m: " " * len(m.group(0)), s)


def content_lines(text: str) -> Iterator[tuple[int, int, str, str]]:
    """逐行遍历"正文内容行"：跳过 frontmatter 与围栏代码块。

    产出 ``(行号(1 起始), 行首在 text 中的偏移, 屏蔽后的行, 原始行)``。
    屏蔽后的行把行内代码与 ``%%注释%%`` 替换为等长空格，偏移与原始行一一对应。
    text 可以包含 ``\\r\\n``，偏移始终针对传入的原始 text。
    """
    _, _, body_off = split_frontmatter(text)
    fence: str | None = None
    fence_qdepth = 0
    offset = 0
    for idx, raw in enumerate(text.split("\n")):
        line_off = offset
        offset += len(raw) + 1
        if idx < body_off:
            continue
        line = raw[:-1] if raw.endswith("\r") else raw
        m = _FENCE_RE.match(line)
        if fence is not None:
            # 若引用块内的围栏遇到退出引用块的行（> 层级降低），自动闭合该引用块围栏防误吞后续正文
            if fence_qdepth > 0:
                lead_q = re.match(r"^[ \t]*(?:>[ \t]*)*", line)
                cur_qdepth = lead_q.group(0).count(">") if lead_q else 0
                if cur_qdepth < fence_qdepth:
                    fence = None
                    fence_qdepth = 0
            if fence is not None:
                if m:
                    cand_prefix = m.group(1)
                    cand_fence = m.group(2)
                    cand_qdepth = cand_prefix.count(">")
                    remainder = line[m.end():]
                    if (
                        cand_qdepth == fence_qdepth
                        and cand_fence[0] == fence[0]
                        and len(cand_fence) >= len(fence)
                        and not remainder.strip()
                    ):
                        fence = None
                        fence_qdepth = 0
                continue
        if m:
            fence_prefix = m.group(1)
            fence_marker = m.group(2)
            # 反引号围栏的 info string 不能含反引号（CommonMark 规则，避免误把行内三反引号当围栏）
            if fence_marker[0] == "`" and "`" in line[m.end():]:
                pass
            else:
                fence = fence_marker
                fence_qdepth = fence_prefix.count(">")
                continue
        masked = _mask(_COMMENT_RE, _mask(_INLINE_CODE_RE, line))
        yield idx + 1, line_off, masked, line


def split_link_inner(inner: str) -> tuple[str, str | None, str | None, int, int]:
    """拆分 ``[[...]]`` 内部文本。

    返回 ``(target, anchor, alias, target_start, target_end)``；target_start/end 为 target 在 inner 中的偏移。
    anchor：标题锚点为 ``"标题"``，块引用统一为 ``"^块id"``（兼容 ``目标^id`` 与 ``目标#^id``）。
    """
    pipe = inner.find("|")
    if pipe >= 0:
        alias: str | None = inner[pipe + 1:].strip() or None
        head_end = pipe - 1 if pipe > 0 and inner[pipe - 1] == "\\" else pipe
        head = inner[:head_end]
    else:
        alias = None
        head = inner
    i_hash, i_caret = head.find("#"), head.find("^")
    if i_hash >= 0 and (i_caret < 0 or i_hash < i_caret):
        tgt_raw, anchor = head[:i_hash], (head[i_hash + 1:].strip() or None)
    elif i_caret >= 0:
        tgt_raw, anchor = head[:i_caret], "^" + head[i_caret + 1:].strip()
    else:
        tgt_raw, anchor = head, None
    target = tgt_raw.strip()
    lead = len(tgt_raw) - len(tgt_raw.lstrip())
    return target, anchor, alias, lead, lead + len(target)


def iter_link_spans(text: str) -> Iterator[dict]:
    """遍历正文中的所有双链/嵌入（排除代码），给出在原始 text 中的精确位置，供重命名时改写链接。

    每项：``{start, end, target_start, target_end, kind, target, anchor, alias, line}``。
    """
    for lineno, off, masked, _raw in content_lines(text):
        for m in _LINK_RE.finditer(masked):
            target, anchor, alias, ts, te = split_link_inner(m.group(2))
            base = off + m.start(2)
            yield {
                "start": off + m.start(),
                "end": off + m.end(),
                "target_start": base + ts,
                "target_end": base + te,
                "kind": "embed" if m.group(1) else "link",
                "target": target,
                "anchor": anchor,
                "alias": alias,
                "line": lineno,
            }


_PLACEHOLDER_TAGS: frozenset[str] = frozenset({
    "标签", "tag", "tags", "知识点", "关键词", "示例", "待补充", "分类",
})


def _split_paren_aware(text: str, *, split_spaces: bool) -> list[str]:
    """括号深度感知切分：在 (...) / （...） 内部严禁按空格或分隔符劈断标签。"""
    out: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch in ("(", "（"):
            depth += 1
            buf.append(ch)
        elif ch in (")", "）"):
            if depth > 0:
                depth -= 1
            buf.append(ch)
        elif depth == 0 and (ch in (",", "，", "、") or (split_spaces and ch.isspace())):
            if buf:
                tok = "".join(buf).strip()
                if tok:
                    out.append(tok)
                buf = []
        else:
            buf.append(ch)
    if buf:
        tok = "".join(buf).strip()
        if tok:
            out.append(tok)
    return out


def _clean_tag_token(raw: str) -> str:
    """规范化单个标签：剥除前导 #、修剪未闭合括号残缺尾部（如 脏位(Dirty Bit → 脏位），保留完整平衡括号。"""
    s = str(raw or "").strip().lstrip("#").strip("/")
    if not s:
        return ""
    open_stack: list[int] = []
    drop_indices: set[int] = set()
    for idx, ch in enumerate(s):
        if ch in ("(", "（"):
            open_stack.append(idx)
        elif ch in (")", "）"):
            if open_stack:
                open_stack.pop()
            else:
                drop_indices.add(idx)
    if open_stack:
        # 存在未闭合左括号（如 脏位(Dirty Bit），直接截去未闭合尾部，杜绝残缺半边括号入索引
        s = s[: open_stack[0]]
    elif drop_indices:
        s = "".join(ch for i, ch in enumerate(s) if i not in drop_indices)
    return re.sub(r"\s+", " ", s).strip().strip("/")


def _as_list(v: Any, *, split_spaces: bool) -> list[str]:
    """把 frontmatter 中的 tags/aliases 统一成字符串列表（括号内空格不误切）。"""
    if v is None:
        return []
    items: list[Any]
    if isinstance(v, (list, tuple)):
        items = []
        for x in v:
            items.extend(x if isinstance(x, (list, tuple)) else [x])
    else:
        items = _split_paren_aware(str(v), split_spaces=split_spaces)
    out: list[str] = []
    for x in items:
        if x is None or isinstance(x, (dict, list, tuple)):
            continue
        s = str(x).strip()
        if s:
            out.append(s)
    return out


def _valid_tag(tag: str) -> bool:
    s = str(tag or "").strip().strip("/")
    if not s or re.search(r"[^\d/\-_]", s) is None:
        return False
    # 拒绝单字符孤立符号/OCR 噪点（如 #Š、#a），保留多字符或带路径标签
    if len(s) < 2:
        return False
    # 拒绝正文编号引用误判为标签（如 #3评价、#11反问题），保留 #408操作系统 / #3D图
    if re.match(r"^\d{1,2}[\u4e00-\u9fff]", s):
        return False
    low = s.casefold()
    if low in _PLACEHOLDER_TAGS or low in _CODE_DIRECTIVE_TAGS:
        return False
    # 拒绝 6/8 位十六进制色码（含纯大写/重复字符色码如 #FFFFFF/#EEEEEE/#AAAAAA 与字母数字混合色码）
    if len(low) in (6, 8) and _HEX_COLOR_TAG_RE.fullmatch(low):
        if (
            (any(c.isdigit() for c in low) and any(c.isalpha() for c in low))
            or s.isupper()
            or len(set(low)) <= 2
        ):
            return False
    segs = [seg.strip().casefold() for seg in s.split("/") if seg.strip()]
    if not segs or segs[-1] in _PLACEHOLDER_TAGS:
        return False
    return True


def _iter_fm_strings(val: Any) -> Iterator[str]:
    """递归遍历 frontmatter 中的字符串标量（供提取 Obsidian Properties 内的 [[双链]]）。"""
    if isinstance(val, str):
        yield val
    elif isinstance(val, (list, tuple)):
        for it in val:
            yield from _iter_fm_strings(it)
    elif isinstance(val, dict):
        for v in val.values():
            yield from _iter_fm_strings(v)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for t in items:
        k = t.lower()
        if k not in seen:
            seen.add(k)
            out.append(t)
    return out


def _stem(path: str) -> str:
    name = posixpath.basename((path or "").replace("\\", "/"))
    return name[:-3] if name.lower().endswith(".md") else name


def parse_markdown(text: str, path: str = "") -> dict:
    """解析一篇 Markdown 笔记。

    返回 ``{frontmatter, body, title, tags, aliases, headings, links, blocks}``：
    - headings: ``[{level, text, line}]``
    - links: ``[{target, anchor, alias, kind: "link"|"embed", line}]``
    - blocks: ``{block_id: 文本}``
    - title：frontmatter.title > 文件名（不含 .md）> 第一个一级标题 > "未命名"
    """
    text = (text or "").replace("\r\n", "\n")
    if text.startswith("\ufeff"):
        text = text[1:]
    yaml_text, body, _ = split_frontmatter(text)
    fm = parse_yaml(yaml_text) if yaml_text is not None else {}

    headings: list[dict] = []
    links: list[dict] = []
    body_tags: list[str] = []
    blocks: dict[str, str] = {}
    para: list[str] = []

    for lineno, _off, masked, raw in content_lines(text):
        h = _HEADING_RE.match(masked)
        if h:
            hr = _HEADING_RE.match(raw)
            headings.append({"level": len(h.group(1)), "text": (hr or h).group(2).strip(), "line": lineno})
        for m in _LINK_RE.finditer(masked):
            target, anchor, alias, _ts, _te = split_link_inner(m.group(2))
            links.append({"target": target, "anchor": anchor, "alias": alias,
                          "kind": "embed" if m.group(1) else "link", "line": lineno})
        # 标签：先屏蔽链接、URL 与 Markdown 链接地址
        tag_line = _mask(_MD_LINK_URL_RE, _mask(_URL_RE, _mask(_LINK_RE, masked)))
        for tm in _TAG_RE.finditer(tag_line):
            tag = _clean_tag_token(tm.group(1))
            if _valid_tag(tag):
                body_tags.append(tag)
        # 块 id
        if not masked.strip():
            para = []
            continue
        bm = _BLOCK_RE.search(masked)
        if bm:
            before = raw[:bm.start()].strip()
            blocks[bm.group(1)] = before if before else "\n".join(para).strip()
            if before:
                para.append(before)
        else:
            para.append(raw.strip())

    fm_tags = [_clean_tag_token(t) for t in _as_list(fm.get("tags", fm.get("tag")), split_spaces=True)]
    tags = _dedupe([t for t in fm_tags if _valid_tag(t)] + body_tags)
    aliases = _dedupe(_as_list(fm.get("aliases", fm.get("alias")), split_spaces=False))

    # 同步索引 Obsidian YAML frontmatter 属性内的 [[双链]]（如 核心方法: "[[多目标优化]]"、建模逻辑: "[[...]]"）
    seen_fm_links: set[tuple[str, str | None, str]] = set()
    for fm_str in _iter_fm_strings(fm):
        if "[[" not in fm_str:
            continue
        for m in _LINK_RE.finditer(fm_str):
            target, anchor, alias, _ts, _te = split_link_inner(m.group(2))
            if not target:
                continue
            kind = "embed" if m.group(1) else "link"
            sig = (target.casefold(), (anchor or "").casefold() or None, kind)
            if sig in seen_fm_links:
                continue
            seen_fm_links.add(sig)
            links.append({"target": target, "anchor": anchor, "alias": alias, "kind": kind, "line": 1})

    title = fm.get("title")
    if not isinstance(title, (str, int, float)) or isinstance(title, bool) or not str(title).strip():
        title = _stem(path) if path else ""
        if not title:
            h1 = next((h["text"] for h in headings if h["level"] == 1), "")
            title = h1 or "未命名"
    return {
        "frontmatter": fm,
        "body": body,
        "title": str(title).strip(),
        "tags": tags,
        "aliases": aliases,
        "headings": headings,
        "links": links,
        "blocks": blocks,
    }
