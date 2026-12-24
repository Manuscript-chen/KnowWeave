"""通用工具：Token 估算、向量编解码与相似度、LLM JSON 解析、文本切块。"""
from __future__ import annotations

import json
import re
from typing import Any

import numpy as np

# ---------------------------------------------------------------- tokens
_CJK = re.compile(r"[\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef]")
_WORD = re.compile(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef]")


def count_tokens(text: str | None) -> int:
    """近似 Token 数：优先调用 C++17 单趟 UTF-8 零分配原生扫描核（提速约 50~80 倍），无原生库时平滑回退正则。"""
    if not text:
        return 0
    from . import accel
    return accel.fast_count_tokens(text)


def truncate_tokens(text: str, max_tokens: int) -> str:
    if count_tokens(text) <= max_tokens:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if count_tokens(text[:mid]) <= max_tokens:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "…"


_QUERY_TERM_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]{2,}|[A-Za-z][A-Za-z0-9_+#.-]{1,}")


def excerpt_around_query(text: str, query: str | None, max_tokens: int) -> str:
    """按查询关键词居中抽取片段窗口，避免长教材切块从开头硬截断丢掉真正命中的公式/段落。"""
    s = str(text or "")
    if not s or max_tokens <= 0:
        return ""
    if count_tokens(s) <= max_tokens or not (query or "").strip():
        return truncate_tokens(s, max_tokens)

    raw_terms = _QUERY_TERM_RE.findall(str(query))
    terms: list[str] = []
    seen: set[str] = set()
    for t in raw_terms:
        tl = t.lower()
        if tl not in seen:
            seen.add(tl)
            terms.append(tl)
        # 对较长中文短语补充二元子词，避免整句略差一字无法命中锚点
        if re.match(r"[\u3400-\u4dbf\u4e00-\u9fff]", t) and len(t) >= 4:
            for i in range(0, min(len(t) - 1, 12), 2):
                bg = t[i:i + 2].lower()
                if bg not in seen:
                    seen.add(bg)
                    terms.append(bg)
    if not terms:
        return truncate_tokens(s, max_tokens)

    low = s.lower()
    # 估算目标字符宽，用滑动窗寻找独立命中词最多的最佳锚点
    est_chars = max(180, int(len(s) * (max_tokens / max(1, count_tokens(s)))))
    positions: list[tuple[int, str]] = []
    for t in terms[:24]:
        start = 0
        hits_for_t = 0
        while hits_for_t < 6:
            idx = low.find(t, start)
            if idx == -1:
                break
            positions.append((idx, t))
            start = idx + len(t)
            hits_for_t += 1
    if not positions:
        return truncate_tokens(s, max_tokens)

    positions.sort(key=lambda x: x[0])
    best_score = -1
    best_anchor = positions[0][0]
    for i, (pos, _) in enumerate(positions):
        matched_set: set[str] = set()
        total_weight = 0
        win_end = pos + est_chars
        for j in range(i, len(positions)):
            p2, t2 = positions[j]
            if p2 > win_end:
                break
            if t2 not in matched_set:
                matched_set.add(t2)
                total_weight += 3 if len(t2) >= 3 else 1
            else:
                total_weight += 1
        if total_weight > best_score:
            best_score = total_weight
            best_anchor = pos

    # 锚点前留 22% 语境，并尽量贴近段落/句子边界
    raw_start = max(0, best_anchor - int(est_chars * 0.22))
    if raw_start > 0:
        boundary = max(
            s.rfind("\n", max(0, raw_start - 90), raw_start + 1),
            s.rfind("。", max(0, raw_start - 90), raw_start + 1),
            s.rfind(". ", max(0, raw_start - 90), raw_start + 1),
        )
        if boundary != -1 and boundary >= raw_start - 90:
            raw_start = boundary + 1
        while raw_start < len(s) and s[raw_start] in " \t\n\r":
            raw_start += 1

    snippet = truncate_tokens(s[raw_start:], max(20, max_tokens - (2 if raw_start > 0 else 0)))
    return ("…" + snippet) if raw_start > 0 else snippet


# ---------------------------------------------------------------- vectors
def to_blob(vec) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def from_blob(blob: bytes | None) -> np.ndarray | None:
    if not blob:
        return None
    return np.frombuffer(blob, dtype=np.float32)


def normalize(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def cosine(a, b) -> float:
    a = np.asarray(a, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)
    if a.shape != b.shape:
        return 0.0
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def top_k_cosine(query, matrix: np.ndarray, k: int) -> list[tuple[int, float]]:
    """matrix: (n, d)。返回 [(行号, 相似度)]，按相似度降序。优先调用 C++17 原生核。"""
    if matrix is None or len(matrix) == 0:
        return []
    from . import accel
    sims = accel.batch_cosine(np.asarray(matrix, dtype=np.float32), np.asarray(query, dtype=np.float32))
    k = min(k, len(sims))
    idx = np.argpartition(-sims, k - 1)[:k]
    idx = idx[np.argsort(-sims[idx])]
    return [(int(i), float(sims[i])) for i in idx]


def rrf(rankings: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    """倒数排名融合。rankings: 多个按相关度排好序的 id 列表。"""
    score: dict[str, float] = {}
    for ranking in rankings:
        for r, item in enumerate(ranking):
            score[item] = score.get(item, 0.0) + 1.0 / (k + r + 1)
    return sorted(score.items(), key=lambda x: -x[1])


# ---------------------------------------------------------------- thinking cleanup & JSON from LLM
_THINK_TAG_RE = re.compile(
    r"<(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>[\s\S]*?(?:</(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>|$)",
    re.IGNORECASE,
)
_ORPHAN_CLOSE_THINK_RE = re.compile(
    r"</(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>",
    re.IGNORECASE,
)
_THINK_QUOTE_RE = re.compile(
    r"(?:^|\n)>\s*(?:\*\*\[?深度思考\]?\*\*|\[深度思考\])[ \t]*\n(?:>.*(?:\n|$)|[ \t]*\n(?=>))*",
    re.MULTILINE,
)


def strip_thinking(text: str | None) -> str:
    """彻底剥离模型输出中的 <think>/<thinking>/<thought>/<reasoning> 与孤立闭合标签前缀，确保正文、报告、摘要与 JSON 干净无污染。"""
    if not text:
        return ""
    cleaned = _THINK_TAG_RE.sub("", str(text))
    cleaned = _THINK_QUOTE_RE.sub("\n", cleaned)
    # 若仅残留未闭合的 </think> / </thinking> / </thought> / </reasoning> 标签前缀，一并清理
    last_close = None
    for m in _ORPHAN_CLOSE_THINK_RE.finditer(cleaned):
        last_close = m
    if last_close is not None:
        cleaned = cleaned[last_close.end() :]
    return cleaned.strip()


_JSON_STRING_LITERAL_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
_LATEX_JSON_COLLISION_CMDS: frozenset[str] = frozenset({
    # \t collisions
    "to", "text", "textbf", "textit", "textrm", "texttt", "textsf", "textsc",
    "times", "theta", "tau", "tan", "tanh", "tilde", "triangle", "triangleleft",
    "triangleright", "top", "therefore", "tfrac", "tag", "tiny", "textstyle",
    # \f collisions
    "frac", "forall", "flat", "frown", "fbox", "footnotesize",
    # \b collisions
    "begin", "beta", "binom", "bmod", "bar", "bf", "bot", "bullet",
    "big", "bigg", "bigl", "bigr", "biggl", "biggr", "boldsymbol", "boxed", "because",
    # \r collisions
    "right", "rightarrow", "rangle", "rceil", "rfloor", "rho", "rm", "rbrace", "rbrack",
    # \n collisions (strict unambiguous LaTeX commands only; never touch plain \n newlines)
    "neq", "ne", "nabla", "nu", "notin", "not", "neg", "newline", "ni", "nexists",
    "nless", "ngtr", "nleq", "ngeq", "nmid", "nparallel", "nsubseteq", "nsupseteq",
})
_JSON_INNER_ESCAPE_RE = re.compile(r"(\\+)(u[0-9a-fA-F]{4}|[A-Za-z]+|.)")


def escape_latex_in_json_strings(raw: str) -> str:
    """在 json.loads() 之前保护 JSON 字符串字面量内的单反斜杠 LaTeX 命令（如 \\to / \\text / \\frac / \\begin / \\right / \\sqrt）。

    仅改写奇数个连续反斜杠引导的 LaTeX 命令或非法 JSON 转义；普通换行 \\n、制表符 \\t、已双写的 \\\\to 与合法 \\uXXXX 保持原样。
    """
    if not raw or "\\" not in raw:
        return raw

    def _fix_inner(m: re.Match[str]) -> str:
        bs = m.group(1)
        tail = m.group(2)
        if len(bs) % 2 == 0:
            return m.group(0)
        if len(tail) == 5 and tail[0] == "u" and all(c in "0123456789abcdefABCDEF" for c in tail[1:]):
            return m.group(0)
        first = tail[0]
        if first in ('"', "\\", "/"):
            return m.group(0)
        if first in ("b", "f", "n", "r", "t"):
            if tail in _LATEX_JSON_COLLISION_CMDS:
                return bs + "\\" + tail
            return m.group(0)
        # 其余字符（如 \alpha、\sqrt、\cdot、\{、\}、\underline 等）在 JSON 中本就是非法转义，补双写保护
        return bs + "\\" + tail

    def _fix_str(match: re.Match[str]) -> str:
        inner = match.group(1)
        if "\\" not in inner:
            return match.group(0)
        return '"' + _JSON_INNER_ESCAPE_RE.sub(_fix_inner, inner) + '"'

    return _JSON_STRING_LITERAL_RE.sub(_fix_str, raw)


_MATH_SPAN_RE = re.compile(r"(\$\$[\s\S]+?\$\$|(?<![\\$])\$(?! )[^$\n]+?(?<! )\$)")
_CTRL_LATEX_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\x09(o|ext(?:bf|it|rm|tt|sf|sc|style)?|imes|heta|au|anh?|ilde|riangle(?:left|right)?|op|herefore|frac|ag|iny)(?![A-Za-z])"), r"\\t\1"),
    (re.compile(r"\x0c(rac|orall|lat|rown|box|ootnotesize)(?![A-Za-z])"), r"\\f\1"),
    (re.compile(r"\x08(egin|eta|inom|mod|ar|f|ot|ullet|ig(?:g?[lr]?)?|oldsymbol|oxed|ecause)(?![A-Za-z])"), r"\\b\1"),
    (re.compile(r"\x0d(ight(?:arrow)?|angle|ceil|floor|ho|m|brace|brack)(?![A-Za-z])"), r"\\r\1"),
)
_OUTSIDE_MATH_CTRL_LATEX_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\x09(ext(?:bf|it|rm|tt)?\{|imes\b|heta\b|frac\{|riangle\b)"), r"\\t\1"),
    (re.compile(r"\x0c(rac\{|orall\b)"), r"\\f\1"),
    (re.compile(r"\x08(egin\{|inom\{|oldsymbol\{|oxed\{)"), r"\\b\1"),
    (re.compile(r"\x0d(ightarrow\b|ight[\])|.\\}])"), r"\\r\1"),
)


def repair_corrupted_latex_text(text: str | None) -> str:
    """兜底还原已被控制字符（\\x09/\\x0c/\\x08/\\x0d）误吞的 LaTeX 命令（如 \\x09o -> \\to、\\x09ext -> \\text、\\x0crac -> \\frac）。"""
    if not text:
        return "" if text is None else str(text)
    s = str(text)
    if not any(ch in s for ch in ("\x09", "\x0c", "\x08", "\x0d")):
        return s

    def _fix_math(m: re.Match[str]) -> str:
        seg = m.group(0)
        for pat, repl in _CTRL_LATEX_RULES:
            seg = pat.sub(repl, seg)
        return seg

    out = _MATH_SPAN_RE.sub(_fix_math, s)
    for pat, repl in _OUTSIDE_MATH_CTRL_LATEX_RULES:
        out = pat.sub(repl, out)
    return out


def parse_json(text: str, default: Any = None) -> Any:
    """从 LLM 输出中稳健地提取 JSON（自动剥离 <think> 思考块、支持 ```json 代码块，并在 json.loads 前保护 LaTeX 反斜杠）。"""
    if text is None:
        return default
    t = strip_thinking(text)
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", t)
    if m:
        t = m.group(1).strip()
    candidates: list[str] = [t]
    for open_c, close_c in (("{", "}"), ("[", "]")):
        s = t.find(open_c)
        e = t.rfind(close_c)
        if s != -1 and e > s:
            sub = t[s:e + 1]
            if sub not in candidates:
                candidates.append(sub)
    for cand in candidates:
        escaped = escape_latex_in_json_strings(cand)
        try:
            return json.loads(escaped)
        except ValueError:
            pass
        if escaped != cand:
            try:
                return json.loads(cand)
            except ValueError:
                pass
    return default


# ---------------------------------------------------------------- chunking
def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？!?；;\n])", text)
    return [p for p in parts if p.strip()]


def chunk_text(text: str, size: int = 600, overlap: int = 80) -> list[str]:
    """按段落/句子边界切块，size 与 overlap 以 token 估算计。"""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    cur: list[str] = []
    cur_tok = 0
    has_new = False

    def flush():
        nonlocal cur, cur_tok, has_new
        if cur:
            chunks.append("\n\n".join(cur).strip())
            has_new = False
            if overlap > 0:
                tail = truncate_tokens(chunks[-1][::-1], overlap)[::-1].lstrip("…")
                cur, cur_tok = [tail], count_tokens(tail)
            else:
                cur, cur_tok = [], 0

    for p in paras:
        pt = count_tokens(p)
        if pt > size:
            for s in split_sentences(p):
                st = count_tokens(s)
                if cur_tok + st > size and cur_tok > overlap:
                    flush()
                cur.append(s)
                cur_tok += st
                has_new = True
            continue
        if cur_tok + pt > size and cur_tok > overlap:
            flush()
        cur.append(p)
        cur_tok += pt
        has_new = True
    if cur and (not chunks or has_new):
        chunks.append("\n\n".join(cur).strip())
    return [c for c in chunks if c]


def validate_safe_external_url(url: str, *, allow_private_lan: bool = False) -> str:
    """校验外部 HTTP(S) URL，复用 net_guard Fail-Closed 策略拦截环回、私网、CGNAT、元数据及 DNS 解析失败主机。"""
    from . import net_guard
    from .errors import DomainValueError

    raw = (url or "").strip()
    ok, code, params = net_guard.validate_outbound_url_detail(raw, allow_lan=allow_private_lan, resolve_dns=True)
    if not ok:
        raise DomainValueError(code or "ERR_SSRF_BLOCKED", params=params)
    return raw


def stitch_chunks(texts: list[str], *, min_overlap: int = 16, max_window: int = 800) -> str:
    """将含滑动重叠的相邻切块无缝拼接回正文，消除重叠边界导致的正文重复。"""
    cleaned = [str(t or "").strip() for t in texts if str(t or "").strip()]
    if not cleaned:
        return ""
    out = cleaned[0]
    for nxt in cleaned[1:]:
        tail = out[-max_window:]
        head = nxt[:max_window]
        # 寻找 tail 的后缀与 head 的前缀的最长精确重合（chunk_text 的 overlap 直接截自前块尾部）
        cut = 0
        max_k = min(len(tail), len(head))
        for k in range(max_k, min_overlap - 1, -1):
            if tail.endswith(head[:k]):
                cut = k
                break
        if cut >= min_overlap:
            rem = nxt[cut:].lstrip("\n")
            if rem:
                out = out.rstrip() + ("\n\n" if not out.endswith("\n") else "\n") + rem
        else:
            out = out + "\n\n" + nxt
    return out


def extract_topic(user: str, fallback: str = "当前知识点") -> str:
    """从用户输入里剥离指令客套话，提取干净的核心课题名（绝不把整句请求塞进大纲或题目）。"""
    raw = (user or "").strip()
    if not raw:
        return fallback
    first_line = raw.splitlines()[0].strip()
    s = re.split(
        r"[，,。；;]\s*(?:从我已经掌握|从已掌握|从基础|带我|帮我|请用|用通俗|循序渐进|先别给答案|别直接|结合|给出|并出|再出|最后)",
        first_line,
        maxsplit=1,
    )[0].strip()
    s = re.sub(
        r"^(?:请帮我|帮我|请|带我学一下|带我学|讲讲|讲一下|什么是|介绍一下|解释一下|我想学|我要学|教我|学习|复习|补短板[：:\s]*|"
        r"explain|teach me|what is|introduce)\s*",
        "",
        s,
        flags=re.I,
    ).strip("？?。！!：:「」\"' ")
    s = re.sub(r"(?:的核心思想|的直观含义|是什么|怎么理解|怎么学|有哪些|的基础知识)?[？?。！!]*$", "", s).strip()
    if not s:
        s = first_line[:36].strip("？?。！! ")
    if len(s) > 48:
        cut = s[:48]
        if re.search(r"[A-Za-z]$", cut) and " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        s = cut.strip(" ,;:.-")
    return s or fallback
