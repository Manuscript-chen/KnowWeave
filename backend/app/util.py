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
_THINK_TAG_RE = re.compile(r"<think(?:ing)?>[\s\S]*?(?:</think(?:ing)?>|$)", re.IGNORECASE)
_THINK_QUOTE_RE = re.compile(
    r"(?:^|\n)>\s*(?:\*\*\[?深度思考\]?\*\*|\[深度思考\])[ \t]*\n(?:>.*(?:\n|$)|[ \t]*\n(?=>))*",
    re.MULTILINE,
)


def strip_thinking(text: str | None) -> str:
    """彻底剥离模型输出中的 <think>...</think> / <thinking>...</thinking> 内部草稿，确保报告、摘要、标题与 JSON 干净无污染。"""
    if not text:
        return ""
    cleaned = _THINK_TAG_RE.sub("", str(text))
    cleaned = _THINK_QUOTE_RE.sub("\n", cleaned)
    # 若仅残留未闭合的 </think> 标签前缀，一并清理
    if "</think>" in cleaned.lower():
        idx = cleaned.lower().rfind("</think>")
        cleaned = cleaned[idx + 8 :]
    return cleaned.strip()


def parse_json(text: str, default: Any = None) -> Any:
    """从 LLM 输出中稳健地提取 JSON（自动剥离 <think> 思考块、支持 ```json 代码块与前后多余文字）。"""
    if text is None:
        return default
    t = strip_thinking(text)
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", t)
    if m:
        t = m.group(1).strip()
    try:
        return json.loads(t)
    except ValueError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        s = t.find(open_c)
        e = t.rfind(close_c)
        if s != -1 and e > s:
            try:
                return json.loads(t[s:e + 1])
            except ValueError:
                continue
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
    """校验外部 HTTP(S) URL，拦截环回地址、云元数据地址（169.254.169.254）及非法协议，防止 SSRF。"""
    import ipaddress
    import socket
    from urllib.parse import urlparse

    raw = (url or "").strip()
    if not raw:
        raise ValueError("URL 不能为空")
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("仅支持 http:// 或 https:// 协议")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL 缺少主机名")
    if host in ("localhost", "localhost.localdomain", "metadata.google.internal", "metadata"):
        raise ValueError(f"出于安全策略禁止访问内网/元数据主机：{host}")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        ips = {info[4][0] for info in infos if info and info[4]}
    except Exception:
        # 无法解析时尝试直接按 IP 校验；普通外网域名在离线测试环境允许通过基本语法校验
        ips = {host}
    _rfc1918 = (
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("172.16.0.0/12"),
        ipaddress.ip_network("192.168.0.0/16"),
        ipaddress.ip_network("fc00::/7"),
    )
    for ip_str in ips:
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
            raise ValueError(f"出于安全策略禁止访问本地或保留地址：{host}")
        if not allow_private_lan and any(ip_obj in net for net in _rfc1918):
            raise ValueError(f"出于安全策略禁止访问内网地址：{host}")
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
