"""回答事后核查（防幻觉）。

- `verify_answer`：把回答拆成原子断言，逐条与来源比对（LLM，purpose=`verify`，task `verify`）；
  模型输出不可用时退回本地字面重合度启发式。`source_index` 为 sources 列表中的 **0 基下标**。
- `citation_check`：纯规则检查回答中的 `[n]` 引用（1 基编号）是否越界、缺失、未使用。
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from ..errors import DomainValueError
from ..providers.base import ChatRequest
from ..providers.mock import register_mock
from ..providers.registry import llm_for
from ..util import split_sentences, truncate_tokens
from . import ingest

log = logging.getLogger("kw.rag")

MAX_CLAIMS = 40             # 单次核查断言上限
SOURCE_TOKENS = 500         # 每条来源送给模型的 token 上限
SUPPORT_THRESHOLD = 0.5     # 启发式：断言特征被来源覆盖的比例阈值

VERIFY_PROMPT = """你是严谨的多源事实核查员。请把下方 answer 标签中的回答拆分为若干条独立的事实性断言（忽略寒暄、过渡语、提问与明确标注为“（通用知识）”的补充），
并逐条判断能否被 sources 标签中的某个来源直接支持。

<sources>
{sources}
</sources>

<answer>
{answer}
</answer>

核查准则：
- supported 只有在对应来源明确包含该事实、公式或前提时才为 true；无依据的推断或来源未提及处为 false；
- 若某断言旨在指出「个人笔记」与「教材/参考库」之间的矛盾，只要双方来源均支持对应引述即判 supported=true；
- source 填支持该断言的来源编号（1 起）；无依据时为 null；
- note 用一句平实中文说明核查依据或缺失点。
只输出 JSON：{{"claims": [{{"text": "断言", "supported": true, "source": 1, "note": "说明"}}]}}"""

_FENCE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_MATH_BLOCK = re.compile(r"\$\$[\s\S]*?\$\$")
_MATH_INLINE = re.compile(r"(?<![\\$])\$(?!\s)[^$\n]+?\$")
_LINK_URL = re.compile(r"\]\([^)\s]*\)")
CITE_RE = re.compile(r"\[(\d+(?:\s*[,，、\-–]\s*\d+)*)\]")


# ------------------------------------------------------------------ 文本处理
def _strip_non_prose(text: str) -> str:
    """去掉代码块、行内代码、公式与链接 URL，避免把 `[0, 1]` 等误判为引用。"""
    t = _FENCE.sub(" ", text or "")
    t = _MATH_BLOCK.sub(" ", t)
    t = _INLINE_CODE.sub(" ", t)
    t = _MATH_INLINE.sub(" ", t)
    return _LINK_URL.sub("]", t)


def _parse_cites(group: str) -> list[int]:
    """解析 `1,2` / `1、3` / `2-4` 形式的引用编号；忽略 `[0, 1]` 数学区间与 `[2024-2026]` 年份范围。"""
    nums: list[int] = []
    for part in re.split(r"[,，、]", group):
        part = part.strip()
        m = re.match(r"^(\d+)\s*[\-–]\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            # 忽略 4 位年份范围（如 2024-2026）或含 0 的数学区间
            if a == 0 or a >= 1000 or b >= 1000:
                continue
            if a <= b and b - a <= 50:
                nums.extend(range(a, b + 1))
            else:
                nums.extend([a, b])
        elif part.isdigit():
            val = int(part)
            if 1 <= val < 1000:
                nums.append(val)
    return nums


def find_citations(text: str) -> list[int]:
    """按出现顺序返回文本中的全部引用编号（含重复）；忽略 `[0, 1]` 等数学闭区间与年份。"""
    out: list[int] = []
    for m in CITE_RE.finditer(text or ""):
        inner = m.group(1).strip()
        # 数学闭区间如 [0, 1] 或 [0, 10]：以 0 开头的逗号对不当作 1-基文献引用
        if re.match(r"^0\s*[,，]\s*\d+$", inner):
            continue
        out.extend(_parse_cites(inner))
    return out


def _clean_claim(s: str) -> str:
    s = s.strip()
    s = re.sub(r"^(?:[-*+>]\s+|\d+[.)、]\s*|#{1,6}\s+)", "", s)
    return s.strip().strip("*_").strip()


def _is_claim(s: str) -> bool:
    """过滤掉过短、仅为引导语（以冒号结尾）或纯提问的句子。"""
    core = re.sub(r"[\W_]+", "", CITE_RE.sub("", s))
    if len(core) < 3:
        return False
    if s.rstrip().endswith((":", "：")):
        return False
    if s.rstrip().endswith(("?", "？")):
        return False
    return True


def split_claims(answer: str) -> list[str]:
    """把回答按句切分为候选断言（本地规则，最多 MAX_CLAIMS 条）。"""
    text = _FENCE.sub(" ", answer or "")
    parts: list[str] = []
    for s in split_sentences(text):
        parts.extend(p for p in re.split(r"(?<=[.])\s+(?=[A-Z\u4e00-\u9fff])", s) if p.strip())
    claims = [c for c in (_clean_claim(p) for p in parts) if _is_claim(c)]
    return claims[:MAX_CLAIMS]


def _source_text(s: Any) -> str:
    if isinstance(s, str):
        return s
    if isinstance(s, dict):
        for key in ("text", "snippet", "content", "body"):
            if isinstance(s.get(key), str) and s[key].strip():
                title = s.get("title")
                return f"{title}：{s[key]}" if isinstance(title, str) and title else s[key]
    return ""


def heuristic_verify(claims: list[str], sources: list[str]) -> list[dict]:
    """离线启发式核查：断言特征被某来源覆盖 ≥ 阈值视为有据。source_index 为 0 基。"""
    out: list[dict] = []
    for c in claims:
        best_i, best = None, 0.0
        for i, src in enumerate(sources):
            r = ingest.overlap_ratio(c, src)
            if r > best:
                best_i, best = i, r
        # 若断言显式引用了某来源且该来源覆盖度足够高，优先采用该来源
        for n in find_citations(c):
            if 1 <= n <= len(sources):
                r = ingest.overlap_ratio(c, sources[n - 1])
                if r >= SUPPORT_THRESHOLD and r >= best - 0.1:
                    best_i, best = n - 1, r
                    break
        ok = best_i is not None and best >= SUPPORT_THRESHOLD
        note = (f"与来源[{best_i + 1}]内容重合度 {best:.0%}" if ok
                else "未在来源中找到直接依据（AI 推断）")
        out.append({"text": c, "supported": ok, "source_index": best_i if ok else None, "note": note})
    return out


# ------------------------------------------------------------------ 离线模拟输出
def _mock_verify(req: ChatRequest) -> str:
    """模拟核查：解析提示词中的来源与回答，用字面重合度启发式判定。"""
    user = req.messages[-1].content if req.messages else ""
    sm = re.search(r"^<sources>\n([\s\S]*?)\n?^</sources>", user or "", re.M)
    am = re.search(r"^<answer>\n([\s\S]*?)\n?^</answer>", user or "", re.M)
    if not am:
        return '{"claims": []}'
    sources: list[str] = []
    if sm:
        for _n, body in re.findall(r"^\[(\d+)\]\s?([\s\S]*?)(?=^\[\d+\]|\Z)", sm.group(1), re.M):
            sources.append(body.strip())
    claims = heuristic_verify(split_claims(am.group(1)), sources)
    payload = [{"text": c["text"], "supported": c["supported"],
                "source": (c["source_index"] + 1) if c["source_index"] is not None else None,
                "note": c["note"]} for c in claims]
    return json.dumps({"claims": payload}, ensure_ascii=False)


register_mock("verify", _mock_verify)


# ------------------------------------------------------------------ 公开函数
def _to_bool(v: Any) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ("true", "yes", "1", "是", "支持", "有据")
    return bool(v)


def _normalize_claims(data: Any, n_sources: int) -> list[dict]:
    """把模型输出规整为 `[{text, supported, source_index(0 基)|None, note}]`。"""
    items = data.get("claims") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    out: list[dict] = []
    for it in items[:MAX_CLAIMS]:
        if not isinstance(it, dict):
            continue
        text = str(it.get("text") or "").strip()
        if not text:
            continue
        idx: int | None = None
        raw = it.get("source", it.get("source_index"))
        try:
            if raw is not None and str(raw).strip().lower() not in ("", "null", "none"):
                n = int(str(raw).strip().strip("[]"))
                if "source" in it:  # 模型输出为 1 基编号
                    n -= 1
                idx = n if 0 <= n < n_sources else None
        except (TypeError, ValueError):
            idx = None
        supported = _to_bool(it.get("supported")) and idx is not None
        out.append({"text": text, "supported": supported, "source_index": idx,
                    "note": str(it.get("note") or "")})
    return out


def _ratio(claims: list[dict]) -> float:
    return round(sum(1 for c in claims if c["supported"]) / len(claims), 4) if claims else 1.0


async def verify_answer(answer: str, sources: list[dict]) -> dict:
    """拆分断言并逐条核对来源。

    返回 `{claims: [{text, supported: bool, source_index: int|None, note}], supported_ratio: float}`；
    source_index 为 sources 的 0 基下标；没有断言时 supported_ratio=1.0。
    """
    if not isinstance(answer, str):
        raise DomainValueError("ERR_RAG_VERIFY_ANSWER_NOT_STRING")
    if sources is None:
        sources = []
    if not isinstance(sources, (list, tuple)):
        raise DomainValueError("ERR_RAG_VERIFY_SOURCES_NOT_LIST")
    texts = [_source_text(s) for s in sources]
    local_claims = split_claims(answer)
    if not local_claims:
        return {"claims": [], "supported_ratio": 1.0}
    if not any(t.strip() for t in texts):
        claims = [{"text": c, "supported": False, "source_index": None, "note": "没有可核对的来源"}
                  for c in local_claims]
        return {"claims": claims, "supported_ratio": _ratio(claims)}

    src_block = "\n".join(f"[{i + 1}] " + truncate_tokens(t.strip(), SOURCE_TOKENS) for i, t in enumerate(texts))
    claims: list[dict] = []
    try:
        data = await llm_for("verify").json(VERIFY_PROMPT.format(sources=src_block, answer=answer.strip()),
                                            purpose="verify", default={})
        claims = _normalize_claims(data, len(texts))
    except Exception as e:  # noqa: BLE001
        log.warning("核查模型调用失败，使用本地启发式：%s", e)
    if not claims:
        claims = heuristic_verify(local_claims, texts)
    return {"claims": claims, "supported_ratio": _ratio(claims)}


def citation_check(answer: str, n_sources: int) -> dict:
    """规则检查 `[n]` 引用（1 基）：

    返回 `{ok, citations, cited, out_of_range, unused, missing, uncited_sentences, coverage, n_sources}`：
    - out_of_range：越界编号（<1 或 >n_sources）
    - unused：未被引用的来源编号
    - missing：有来源但回答中没有任何有效引用
    - uncited_sentences：没有引用的事实性句子；coverage：带引用的句子比例
    代码块、行内代码、LaTeX 公式中的方括号不计为引用。
    """
    if not isinstance(answer, str):
        raise DomainValueError("ERR_RAG_VERIFY_ANSWER_NOT_STRING")
    try:
        n = int(n_sources)
    except (TypeError, ValueError) as e:
        raise DomainValueError("ERR_RAG_VERIFY_NSOURCES_NOT_INT") from e
    if n < 0:
        raise DomainValueError("ERR_RAG_VERIFY_NSOURCES_NEGATIVE")
    prose = _strip_non_prose(answer)
    allc = find_citations(prose)
    cited = sorted(set(allc))
    out_of_range = [c for c in cited if c < 1 or c > n]
    valid = [c for c in cited if 1 <= c <= n]
    unused = [i for i in range(1, n + 1) if i not in set(valid)]
    sentences = split_claims(prose)
    uncited = [s for s in sentences if not CITE_RE.search(s)]
    coverage = round((len(sentences) - len(uncited)) / len(sentences), 4) if sentences else 1.0
    missing = n > 0 and not valid
    return {"ok": not out_of_range and not missing, "citations": len(allc), "cited": cited,
            "out_of_range": out_of_range, "unused": unused, "missing": missing,
            "uncited_sentences": uncited[:20], "coverage": coverage, "n_sources": n}
