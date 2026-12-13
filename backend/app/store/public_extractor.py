"""合规免登录公共网页与公开 PDF 抽题引擎（100% 暂存至 `study_drafts` 草稿箱）。

安全与合规边界（ADR 0007 / L-03 / L-16）：
1. 仅支持免登录公共教育网页与公开试卷/练习册 PDF；严禁任何绕过登录、破解验证码或突破付费墙逻辑。
2. 强制复用 `net_guard`（纯断网模式阻断 + Fail-Closed DNS/SSRF + 逐跳重定向校验，禁止凭据 URL）。
3. 所有抽取的题目与可选复习卡 100% 经 `app.learn.drafts.create_draft()` 写入 `study_drafts`（`status='pending'`），
   零正式题库、零正式闪卡、零笔记库写入，必须由用户在草稿箱核对确认后入库。
4. 提供标准化合规公开源插件扩展口（`register_extractor_plugin` / `list_extractor_plugins`）。
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx

from .. import net_guard
from ..errors import AppError, DomainValueError, coerce_error_code
from ..learn import drafts as study_drafts
from ..rag import ingest

MAX_WEB_BYTES = 8 * 1024 * 1024
MAX_PDF_BYTES = 32 * 1024 * 1024
DEFAULT_HTTP_HEADERS = {
    "User-Agent": "KnowWeave/1.0 (https://github.com/knowweave/knowweave; local-learning-assistant) Python-httpx",
    "Accept": "text/html, text/plain, text/markdown, application/xhtml+xml;q=0.9, */*;q=0.5",
}


class PublicExtractError(AppError, RuntimeError):
    """公共网页/PDF 抽取异常，附带精确 HTTP 状态码与结构化英文错误码。"""

    def __init__(
        self,
        error_code: str = "ERR_EXTRACT_FAILED",
        status_code: int = 422,
        *,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
    ) -> None:
        code, det = coerce_error_code(error_code, "ERR_EXTRACT_FAILED", detail=detail)
        super().__init__(code, status_code=status_code, params=params, detail=det)


@dataclass(frozen=True)
class ExtractorPlugin:
    id: str
    name: str
    description: str
    media_types: tuple[str, ...]
    no_auth_bypass: bool = True
    extractor: Callable[[str, str, int], list[dict[str, Any]]] | None = None


_PLUGINS: dict[str, ExtractorPlugin] = {}


def register_extractor_plugin(plugin: ExtractorPlugin) -> None:
    if not plugin.no_auth_bypass:
        raise DomainValueError("ERR_EXTRACT_AUTH_BYPASS_FORBIDDEN")
    if plugin.extractor is not None and not callable(plugin.extractor):
        raise DomainValueError("ERR_EXTRACT_PLUGIN_NOT_CALLABLE")
    _PLUGINS[plugin.id] = plugin


def _select_extractor_plugin(media_type: str, plugin_id: str | None = None) -> ExtractorPlugin | None:
    """按显式 plugin_id 或 media_type 匹配已注册的合规公开源解析插件（优先用户扩展插件，次选内置插件）。"""
    if plugin_id:
        p = _PLUGINS.get(plugin_id)
        if not p:
            raise DomainValueError("ERR_EXTRACT_PLUGIN_NOT_FOUND", status_code=404, params={"plugin_id": plugin_id})
        return p
    mt = str(media_type or "").split(";", 1)[0].strip().lower()
    builtins = {"public_html_edu", "public_pdf_worksheet"}
    # 优先匹配自定义注册的合规插件
    for pid, p in _PLUGINS.items():
        if pid not in builtins and p.extractor is not None and (not mt or mt in p.media_types or "*" in p.media_types):
            return p
    for pid, p in _PLUGINS.items():
        if p.extractor is not None and (not mt or mt in p.media_types or "*" in p.media_types):
            return p
    return None


def _run_extractor_plugin(
    text: str,
    *,
    source_label: str,
    max_items: int,
    media_type: str,
    plugin_id: str | None = None,
) -> tuple[list[dict[str, Any]], str]:
    plugin = _select_extractor_plugin(media_type, plugin_id=plugin_id)
    if plugin and plugin.extractor is not None:
        return list(plugin.extractor(text, source_label, max_items) or []), plugin.id
    return _extract_structured_questions(text, source_label=source_label, max_items=max_items), "builtin_fallback"


def list_extractor_plugins() -> list[dict[str, Any]]:
    return [
        {
            "id": p.id,
            "name": p.name,
            "description": p.description,
            "media_types": list(p.media_types),
            "no_auth_bypass": p.no_auth_bypass,
        }
        for p in _PLUGINS.values()
    ]


_LOGIN_WALL_PATTERNS = (
    re.compile(r"<input[^>]+type\s*=\s*['\"]?password['\"]?", re.I),
    re.compile(r"(?:g-recaptcha|h-captcha|cf-turnstile|recaptcha/api|arkoselabs|geetest)", re.I),
    re.compile(r"(?:sign\s*in\s+required|please\s+log\s*in\s+to\s+continue|paywall|subscribe\s+to\s+unlock|请先登录查看完整|付费解锁全文|购买会员后查看)", re.I),
)


def _check_access_wall(status_code: int, raw_text: str) -> None:
    if status_code in (401, 402, 403, 451):
        raise PublicExtractError(
            "ERR_EXTRACT_ACCESS_RESTRICTED",
            status_code=422,
            params={"status": status_code},
        )
    snippet = (raw_text or "")[:24000]
    for pat in _LOGIN_WALL_PATTERNS:
        if pat.search(snippet):
            raise PublicExtractError(
                "ERR_EXTRACT_LOGIN_WALL_BLOCKED",
                status_code=422,
            )


def _validate_public_web_url(url: str) -> str:
    clean = str(url or "").strip()
    if not clean:
        raise DomainValueError("ERR_EXTRACT_URL_EMPTY")
    try:
        sp = urlsplit(clean)
    except Exception as e:  # noqa: BLE001
        raise DomainValueError("ERR_EXTRACT_URL_INVALID") from e
    if sp.username or sp.password:
        raise DomainValueError("ERR_EXTRACT_URL_CREDENTIALS_FORBIDDEN")
    if net_guard.get_privacy_flags()["airgapped"]:
        raise PublicExtractError("ERR_AIRGAPPED_OFFLINE", status_code=503)
    ok, err_code, err_params = net_guard.validate_outbound_url_detail(clean, allow_lan=False)
    if not ok:
        raise DomainValueError(err_code or "ERR_SSRF_BLOCKED", params=err_params)
    return clean


def _html_to_structured_text(raw_html: str) -> tuple[str, str]:
    title_m = re.search(r"<title[^>]*>([\s\S]*?)</title>", raw_html or "", re.I)
    page_title = html.unescape(re.sub(r"\s+", " ", title_m.group(1))).strip() if title_m else ""
    s = re.sub(r"<(?:script|style|noscript|svg|nav|footer|header)[^>]*>[\s\S]*?</(?:script|style|noscript|svg|nav|footer|header)>", "\n", raw_html or "", flags=re.I)
    s = re.sub(r"<h1[^>]*>([\s\S]*?)</h1>", lambda m: f"\n# {m.group(1)}\n", s, flags=re.I)
    s = re.sub(r"<h2[^>]*>([\s\S]*?)</h2>", lambda m: f"\n## {m.group(1)}\n", s, flags=re.I)
    s = re.sub(r"<h3[^>]*>([\s\S]*?)</h3>", lambda m: f"\n### {m.group(1)}\n", s, flags=re.I)
    s = re.sub(r"<h4[^>]*>([\s\S]*?)</h4>", lambda m: f"\n#### {m.group(1)}\n", s, flags=re.I)
    s = re.sub(r"<(?:p|div|li|br|tr|section|article)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines()]
    text = "\n".join(ln for ln in lines if ln)
    return page_title, text


_OPTION_RE = re.compile(r"^([A-Ha-h])[\.、\)）]\s*(.+)$")
_ANSWER_RE = re.compile(r"^(?:答案|参考答案|标准答案|Answer|Ans)\s*[:：]\s*(.+)$", re.I)
_EXPLAIN_RE = re.compile(r"^(?:解析|详解|解答|Explanation|Notes?)\s*[:：]\s*(.+)$", re.I)
_Q_HEADER_RE = re.compile(
    r"^(?:#{2,4}\s*(?:\d+[\.、\)]?\s*)?(.+)|(?:Question\s+(\d+)|第\s*(\d+)\s*题)\b[：:.\s]*(.*)|(?:Q\d+[\.:\s]+|\d+[\.、]\s+)(.+))$",
    re.I,
)
_STANDALONE_ANS_RE = re.compile(r"^Answer\s+(\d+)\b[：:.\s]*(.*)$", re.I)
_SECTION_STOP_RE = re.compile(r"^(?:Answers|Notes|References|Appendix)\s*$", re.I)


def _extract_structured_questions(text: str, *, source_label: str, max_items: int) -> list[dict[str, Any]]:
    """确定性抽取公开网页/PDF 中的结构化题目（优先识别题号/选项/答案/解析，回退提取概念自测问答题）。"""
    limit = max(1, min(int(max_items or 10), 30))
    raw_lines = [ln.strip() for ln in str(text or "").replace("\r\n", "\n").splitlines() if ln.strip()]
    if not raw_lines:
        return []

    blocks: list[tuple[str | None, list[str]]] = []
    answer_by_num: dict[str, list[str]] = {}
    cur_num: str | None = None
    cur: list[str] = []
    in_answers_section = False
    cur_ans_num: str | None = None

    for ln in raw_lines:
        if re.match(r"^#{1}\s+", ln) and not re.match(r"^#{2,}", ln):
            continue
        if re.match(r"^##\s*第\s*\d+\s*页\s*$", ln):
            continue
        if _SECTION_STOP_RE.match(ln):
            if cur:
                blocks.append((cur_num, cur))
                cur, cur_num = [], None
            in_answers_section = ln.lower() == "answers"
            cur_ans_num = None
            continue
        m_sa = _STANDALONE_ANS_RE.match(ln)
        if m_sa:
            if cur:
                blocks.append((cur_num, cur))
                cur, cur_num = [], None
            in_answers_section = True
            cur_ans_num = m_sa.group(1)
            answer_by_num.setdefault(cur_ans_num, [])
            if m_sa.group(2).strip():
                answer_by_num[cur_ans_num].append(m_sa.group(2).strip())
            continue
        if in_answers_section:
            if cur_ans_num and not re.match(r"^(?:file\s+\d+|Notes\s+\d+)\b", ln, re.I):
                if len(" ".join(answer_by_num[cur_ans_num])) < 360:
                    answer_by_num[cur_ans_num].append(ln)
            continue
        m_qh = _Q_HEADER_RE.match(ln)
        if m_qh and not _OPTION_RE.match(ln):
            if cur:
                blocks.append((cur_num, cur))
            q_num = m_qh.group(2) or m_qh.group(3)
            inline_stem = (m_qh.group(1) or m_qh.group(4) or m_qh.group(5) or "").strip()
            cur_num = q_num
            cur = [inline_stem] if inline_stem else []
            if not cur:
                cur = [""]
        elif cur:
            cur.append(ln)
    if cur:
        blocks.append((cur_num, cur))

    items: list[dict[str, Any]] = []
    seen_stems: set[str] = set()

    for q_num, blk in blocks:
        stem_parts: list[str] = [blk[0]] if blk and blk[0] else []
        options: list[str] = []
        answer = " ".join(answer_by_num.get(q_num or "", [])).strip() if q_num else ""
        explanation_parts: list[str] = []
        in_explain = False

        for ln in blk[1:]:
            if re.match(r"^(?:file\s+\d+|Notes\s+\d+|Answer\s+\d+)\b", ln, re.I):
                if ln.lower().startswith("answer"):
                    rest = re.sub(r"^Answer\s+\d+[\s:：.]*", "", ln, flags=re.I).strip()
                    if rest:
                        answer = rest
                elif ln.lower().startswith("notes"):
                    in_explain = True
                continue
            m_opt = _OPTION_RE.match(ln)
            if m_opt and not in_explain:
                options.append(m_opt.group(2).strip())
                continue
            m_ans = _ANSWER_RE.match(ln)
            if m_ans:
                answer = m_ans.group(1).strip()
                in_explain = False
                continue
            m_exp = _EXPLAIN_RE.match(ln)
            if m_exp:
                explanation_parts.append(m_exp.group(1).strip())
                in_explain = True
                continue
            if in_explain:
                explanation_parts.append(ln)
            elif not options and (not answer or q_num) and len(" ".join(stem_parts)) < 480:
                stem_parts.append(ln)

        stem = "\n".join(p for p in stem_parts if p).strip()
        if len(stem) < 8:
            continue
        norm_key = re.sub(r"\s+", " ", stem).lower()[:160]
        if norm_key in seen_stems:
            continue
        seen_stems.add(norm_key)
        qtype = "choice" if len(options) >= 2 else "short"
        items.append({
            "stem": stem[:1200],
            "qtype": qtype,
            "options": options[:8],
            "answer": answer[:400] if answer else "（待在草稿箱补充核对参考答案）",
            "explanation": "\n".join(explanation_parts).strip()[:1200],
            "source": source_label,
        })
        if len(items) >= limit:
            break

    # 若文档为无明确题号格式的公开讲义/PDF，则按段落提取概念自测问答供用户草稿箱审阅
    if not items:
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", "\n".join(raw_lines)) if len(p.strip()) >= 24]
        if not paragraphs and raw_lines:
            joined = " ".join(raw_lines)
            paragraphs = [joined[i : i + 320].strip() for i in range(0, min(len(joined), 320 * limit), 320) if joined[i : i + 320].strip()]
        for idx, para in enumerate(paragraphs[:limit], 1):
            clean_p = re.sub(r"\s+", " ", para).strip()
            if len(clean_p) < 16:
                continue
            snippet = clean_p[:160].rstrip("。.;；")
            items.append({
                "stem": f"公开资料自测 {idx}：请结合原文要点说明：{snippet}？",
                "qtype": "short",
                "options": [],
                "answer": clean_p[:400],
                "explanation": f"摘自公开教育资料「{source_label}」，请在草稿箱核对修订后再入题库。",
                "source": source_label,
            })

    return items


def _stage_extracted_items(
    items: list[dict[str, Any]],
    *,
    source_type: str,
    source_ref: str,
    stage: str = "",
    subject: str = "",
    extract_cards: bool = False,
) -> list[dict[str, Any]]:
    """将全部抽取结果 100% 写入 `study_drafts`（status='pending'），零正式库写入。"""
    staged: list[dict[str, Any]] = []
    concepts = [x for x in (subject.strip(), stage.strip()) if x]
    for idx, it in enumerate(items, 1):
        stem = str(it.get("stem") or "").strip()
        if not stem:
            continue
        title = stem.splitlines()[0][:80]
        payload = {
            "stem": stem,
            "qtype": str(it.get("qtype") or "short"),
            "options": list(it.get("options") or []),
            "answer": str(it.get("answer") or ""),
            "explanation": str(it.get("explanation") or ""),
            "concepts": concepts or ["公开资料抽题"],
            "difficulty": 0.45,
            "source": str(it.get("source") or source_ref),
            "source_url": source_ref if source_ref.startswith(("http://", "https://")) else "",
            "stage": stage,
            "subject": subject,
        }
        d = study_drafts.create_draft(
            kind="question",
            title=title or f"公开抽题 #{idx}",
            payload=payload,
            source_type=source_type,
            source_ref=source_ref,
        )
        staged.append(d)
        if extract_cards:
            card_d = study_drafts.create_draft(
                kind="card",
                title=f"复习卡 · {title[:64]}",
                payload={
                    "front": stem[:400],
                    "back": str(it.get("answer") or it.get("explanation") or "")[:600],
                    "concepts": concepts or ["公开资料抽题"],
                    "source": str(it.get("source") or source_ref),
                },
                source_type=source_type,
                source_ref=source_ref,
            )
            staged.append(card_d)
    return staged


async def extract_from_public_web(
    url: str,
    *,
    title: str = "",
    stage: str = "",
    subject: str = "",
    max_items: int = 10,
    extract_cards: bool = False,
    plugin_id: str | None = None,
) -> dict[str, Any]:
    """从免登录公共教育网页合法抽题并 100% 暂存至 `study_drafts` 草稿箱。"""
    clean_url = _validate_public_web_url(url)
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False, headers=DEFAULT_HTTP_HEADERS) as cli:
            resp = await net_guard.safe_request(cli, "GET", clean_url, allow_lan=False)
    except net_guard.AirgappedBlockedError as e:
        raise PublicExtractError(e.error_code, status_code=503, params=e.params) from None
    except net_guard.UnsafeOutboundUrlError as e:
        raise PublicExtractError(e.error_code, status_code=400, params=e.params) from None
    except Exception as e:  # noqa: BLE001
        raise PublicExtractError("ERR_EXTRACT_WEB_UNREACHABLE", status_code=503, params={"reason": type(e).__name__}) from None

    if len(resp.content or b"") > MAX_WEB_BYTES:
        raise PublicExtractError("ERR_EXTRACT_WEB_TOO_LARGE", status_code=413, params={"max_mb": 8})

    _check_access_wall(resp.status_code, resp.text or "")
    if resp.status_code >= 400:
        raise PublicExtractError("ERR_EXTRACT_WEB_HTTP_ERROR", status_code=424, params={"status": resp.status_code})

    ctype = (resp.headers.get("content-type") or "").lower()
    raw_text = resp.text or ""
    if "html" in ctype or "<html" in raw_text[:800].lower() or "<body" in raw_text[:1200].lower():
        page_title, clean_text = _html_to_structured_text(raw_text)
        eff_media = "text/html"
    else:
        page_title, clean_text = "", raw_text
        eff_media = "text/markdown" if "markdown" in ctype else "text/plain"

    source_label = (title or "").strip() or page_title or clean_url
    extracted, used_plugin = _run_extractor_plugin(
        clean_text,
        source_label=source_label,
        max_items=max_items,
        media_type=eff_media,
        plugin_id=plugin_id,
    )
    if not extracted:
        raise PublicExtractError("ERR_EXTRACT_WEB_NO_ITEMS", status_code=422)

    staged = _stage_extracted_items(
        extracted,
        source_type="store_public_web",
        source_ref=clean_url,
        stage=stage,
        subject=subject,
        extract_cards=extract_cards,
    )
    return {
        "ok": True,
        "staged": True,
        "formal_writes": 0,
        "plugin_id": used_plugin,
        "source_type": "store_public_web",
        "source_ref": clean_url,
        "title": source_label,
        "drafts_created": len(staged),
        "drafts": staged,
    }


def extract_from_public_pdf(
    filename: str,
    pdf_bytes: bytes,
    *,
    title: str = "",
    stage: str = "",
    subject: str = "",
    max_items: int = 10,
    extract_cards: bool = False,
    plugin_id: str | None = None,
) -> dict[str, Any]:
    """从公开 PDF 试卷/练习册抽取题目并 100% 暂存至 `study_drafts` 草稿箱。"""
    safe_name = ingest.safe_basename(filename or "public_worksheet.pdf")
    if not pdf_bytes:
        raise DomainValueError("ERR_EXTRACT_PDF_EMPTY")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise PublicExtractError("ERR_EXTRACT_PDF_TOO_LARGE", status_code=413, params={"max_mb": 32})
    try:
        pages = ingest.extract_text(safe_name, pdf_bytes)
    except Exception as e:  # noqa: BLE001
        raise PublicExtractError("ERR_EXTRACT_PDF_PARSE_FAILED", status_code=400, params={"reason": str(e)}) from None

    combined = "\n\n".join(
        str(p.get("text") or "").strip()
        for p in pages
        if str(p.get("text") or "").strip()
    )
    if not combined.strip():
        raise PublicExtractError("ERR_EXTRACT_PDF_NO_TEXT", status_code=422)

    source_label = (title or "").strip() or ingest.title_from_filename(safe_name) or safe_name
    extracted, used_plugin = _run_extractor_plugin(
        combined,
        source_label=source_label,
        max_items=max_items,
        media_type="application/pdf",
        plugin_id=plugin_id,
    )
    if not extracted:
        raise PublicExtractError("ERR_EXTRACT_PDF_NO_ITEMS", status_code=422)

    staged = _stage_extracted_items(
        extracted,
        source_type="store_public_pdf",
        source_ref=f"pdf:{safe_name}",
        stage=stage,
        subject=subject,
        extract_cards=extract_cards,
    )
    return {
        "ok": True,
        "staged": True,
        "formal_writes": 0,
        "plugin_id": used_plugin,
        "source_type": "store_public_pdf",
        "source_ref": f"pdf:{safe_name}",
        "title": source_label,
        "pages_scanned": len(pages),
        "drafts_created": len(staged),
        "drafts": staged,
    }


def _default_plugin_extract(text: str, source_label: str, max_items: int) -> list[dict[str, Any]]:
    return _extract_structured_questions(text, source_label=source_label, max_items=max_items)


register_extractor_plugin(
    ExtractorPlugin(
        id="public_html_edu",
        name="免登录公共教育网页解析器",
        description="按 Fail-Closed SSRF 守卫拉取公开免登录教育网页，抽取结构化习题与知识点送入草稿箱，严禁绕过登录/验证码/付费墙。",
        media_types=("text/html", "text/markdown", "text/plain"),
        no_auth_bypass=True,
        extractor=_default_plugin_extract,
    )
)
register_extractor_plugin(
    ExtractorPlugin(
        id="public_pdf_worksheet",
        name="公开试卷与练习册 PDF 抽题解析器",
        description="解析本地上传的公开许可 PDF 练习册与试卷，按题干/选项/答案抽取待核对草稿，零直接写正式题库。",
        media_types=("application/pdf",),
        no_auth_bypass=True,
        extractor=_default_plugin_extract,
    )
)
