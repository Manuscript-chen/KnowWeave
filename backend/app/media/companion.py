"""合规双模网课伴学提取与上下文窗辅助模块（遵循 ADR-0007）。

职责边界：
- 仅通过 `app.net_guard.safe_request` 抓取公开免登录页面与公开 `<track>` 字幕（WebVTT / SRT / 显式时间戳讲稿）；
- 严禁携带登录凭据、严禁绕过登录/付费墙/防盗链、严禁调用任何第三方破解爬虫；
- 遇到 401/402/403/451 或登录墙/无公开字幕页面时，合规返回 `split_companion` 分屏伴学降级方案；
- 提供以播放进度 `[mm:ss]` 为锚点的前后时序讲稿上下文窗口提取，服务卡点提问模板。
"""
from __future__ import annotations

import html as html_lib
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin

import httpx

from .. import config, net_guard

_MAX_FETCH_BYTES = 2 * 1024 * 1024
_PROTECTED_HTTP_CODES = frozenset({401, 402, 403, 451})
_LOGIN_URL_RE = re.compile(r"/(?:login|signin|sign-in|auth|passport|paywall|subscribe)\b", re.IGNORECASE)
_INLINE_TS_LINE_RE = re.compile(r"^\s*\[?(\d{1,2}:\d{2}(?::\d{2})?)\]?\s*[:\-–—]?\s*(.{4,})$")


def format_ts(sec: float) -> str:
    """将秒数格式化为 mm:ss 或 hh:mm:ss。"""
    total = max(0, int(round(float(sec or 0))))
    h, rem = divmod(total, 3600)
    m, ss = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{ss:02d}" if h else f"{m:02d}:{ss:02d}"


def _subtitle_result(
    *,
    companion_mode: str,
    notice: str,
    notice_code: str = "",
    params: dict[str, Any] | None = None,
    title: str = "",
    segments: list[dict[str, Any]] | None = None,
    protected_detected: bool = False,
    subtitle_url: str = "",
) -> dict[str, Any]:
    return {
        "title": title,
        "segments": list(segments or []),
        "companion_mode": companion_mode,
        "protected_detected": protected_detected,
        "subtitle_url": subtitle_url,
        "notice": notice,
        "notice_code": notice_code or (notice if notice.startswith("ERR_") else ""),
        "params": dict(params) if params is not None else {},
    }


class _CoursePageParser(HTMLParser):
    """轻量标准库 HTML 解析器：提取标题、公开字幕 <track>、登录密码框标记与可见文本。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self._in_title = False
        self._skip_depth = 0
        self.tracks: list[str] = []
        self.has_password_input = False
        self.text_lines: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs}
        if t == "title":
            self._in_title = True
        elif t in ("script", "style", "noscript", "svg"):
            self._skip_depth += 1
        elif t == "track":
            kind = attr_map.get("kind", "").lower()
            src = attr_map.get("src", "")
            if src and kind in ("", "captions", "subtitles"):
                self.tracks.append(src)
        elif t == "input" and attr_map.get("type", "").lower() == "password":
            self.has_password_input = True

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        elif t in ("script", "style", "noscript", "svg") and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
            return
        if self._skip_depth > 0:
            return
        for raw_ln in data.splitlines():
            ln = raw_ln.strip()
            if ln:
                self.text_lines.append(ln)


def _looks_like_subtitle_text(content_type: str, body: str) -> bool:
    ct = (content_type or "").lower()
    if any(tok in ct for tok in ("text/vtt", "application/x-subrip", "text/srt", "text/plain")):
        if "-->" in body or body.lstrip().upper().startswith("WEBVTT"):
            return True
    head = body.lstrip()[:32].upper()
    if head.startswith("WEBVTT"):
        return True
    return bool(re.search(r"\d{1,2}:\d{2}(?::\d{2})?[.,]\d{1,3}\s*-->\s*\d{1,2}:\d{2}", body[:4000]))


def _extract_explicit_timestamp_lines(lines: list[str]) -> str:
    matched = [ln for ln in lines if _INLINE_TS_LINE_RE.match(ln)]
    if len(matched) < 2:
        return ""
    return "\n".join(matched[:400])


def _safe_body_text(resp: httpx.Response) -> str:
    raw = resp.content[:_MAX_FETCH_BYTES]
    enc = resp.encoding or "utf-8"
    try:
        return raw.decode(enc, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


async def fetch_public_course_subtitles(
    url: str,
    parse_subtitle_fn: Callable[[str], list[dict[str, Any]]],
) -> dict[str, Any]:
    """合规抓取公开免登录课程页面或公开字幕文件。

    Raises:
        net_guard.AirgappedBlockedError: 纯断网模式开启时拦截所有外发请求。
        net_guard.UnsafeOutboundUrlError: 目标 URL 或重定向未通过 Fail-Closed SSRF 校验。
    """
    clean_url = str(url or "").strip()
    headers = {
        "User-Agent": "KnowWeave-CourseCompanion/1.0 (+compliant-public-subtitle)",
        "Accept": "text/vtt,text/plain,text/html;q=0.9,*/*;q=0.1",
    }

    async with httpx.AsyncClient(timeout=12.0, follow_redirects=False) as client:
        resp = await net_guard.safe_request(
            client,
            "GET",
            clean_url,
            allow_lan=False,
            check_airgapped=True,
            headers=headers,
        )

        final_url = str(resp.url) if getattr(resp, "url", None) else clean_url
        if resp.status_code in _PROTECTED_HTTP_CODES or _LOGIN_URL_RE.search(final_url):
            return _subtitle_result(
                companion_mode="split_companion",
                protected_detected=True,
                notice="ERR_MEDIA_PROTECTED_PAGE_FALLBACK",
                notice_code="ERR_MEDIA_PROTECTED_PAGE_FALLBACK",
            )

        if resp.status_code >= 400:
            return _subtitle_result(
                companion_mode="split_companion",
                notice="ERR_MEDIA_HTTP_FALLBACK",
                notice_code="ERR_MEDIA_HTTP_FALLBACK",
                params={"status": resp.status_code},
            )

        body = _safe_body_text(resp)
        ctype = resp.headers.get("content-type", "") if getattr(resp, "headers", None) else ""

        # 1) 直接公开字幕文件 (.vtt / .srt)
        if _looks_like_subtitle_text(ctype, body):
            segs = parse_subtitle_fn(body)
            if segs:
                return _subtitle_result(
                    companion_mode="public_subtitle",
                    segments=segs,
                    subtitle_url=final_url,
                    notice="ERR_MEDIA_SUBTITLE_EXTRACTED",
                    notice_code="ERR_MEDIA_SUBTITLE_EXTRACTED",
                    params={"count": len(segs)},
                )

        # 2) 公开 HTML 页面解析：先检查公开 <track> 与页面内显式时间戳讲稿，再判定是否为登录墙
        parser = _CoursePageParser()
        try:
            parser.feed(body)
        except Exception:  # noqa: BLE001
            pass

        page_title = html_lib.unescape(" ".join("".join(parser.title_parts).split()))[:100]

        # 2a) 依次尝试公开 <track kind="captions|subtitles" src="...">，每条轨均经 net_guard.safe_request 校验
        for raw_track in parser.tracks[:4]:
            track_url = urljoin(final_url, raw_track)
            try:
                t_resp = await net_guard.safe_request(
                    client,
                    "GET",
                    track_url,
                    allow_lan=False,
                    check_airgapped=True,
                    headers=headers,
                )
            except (net_guard.UnsafeOutboundUrlError, net_guard.AirgappedBlockedError, httpx.HTTPError):
                continue
            if t_resp.status_code == 200:
                t_body = _safe_body_text(t_resp)
                segs = parse_subtitle_fn(t_body)
                if segs:
                    return _subtitle_result(
                        companion_mode="public_subtitle",
                        title=page_title,
                        segments=segs,
                        subtitle_url=track_url,
                        notice="ERR_MEDIA_SUBTITLE_TRACK_EXTRACTED",
                        notice_code="ERR_MEDIA_SUBTITLE_TRACK_EXTRACTED",
                        params={"count": len(segs)},
                    )

        # 2b) 公开页面正文中的显式 [mm:ss] 讲稿（优先于页眉登录弹窗判定）
        inline_text = _extract_explicit_timestamp_lines(parser.text_lines)
        if inline_text:
            segs = parse_subtitle_fn(inline_text)
            if segs:
                return _subtitle_result(
                    companion_mode="public_subtitle",
                    title=page_title,
                    segments=segs,
                    subtitle_url=final_url,
                    notice="ERR_MEDIA_INLINE_TRANSCRIPT_EXTRACTED",
                    notice_code="ERR_MEDIA_INLINE_TRANSCRIPT_EXTRACTED",
                    params={"count": len(segs)},
                )

        if parser.has_password_input:
            return _subtitle_result(
                companion_mode="split_companion",
                title=page_title,
                protected_detected=True,
                notice="ERR_MEDIA_LOGIN_WALL_FALLBACK",
                notice_code="ERR_MEDIA_LOGIN_WALL_FALLBACK",
            )

        # 3) 未发现公开字幕轨：合规降级为分屏伴学模式
        return _subtitle_result(
            companion_mode="split_companion",
            title=page_title,
            notice="ERR_MEDIA_NO_PUBLIC_TRACK_FALLBACK",
            notice_code="ERR_MEDIA_NO_PUBLIC_TRACK_FALLBACK",
        )


def extract_timestamp_window(
    segments: list[dict[str, Any]],
    current_sec: float,
    *,
    window_sec: float = 45.0,
) -> dict[str, Any]:
    """按播放进度 current_sec 提取严格按时间顺序排列的「前文 → 当前卡点 → 后文」讲稿片段窗。"""
    anchor = max(0.0, float(current_sec or 0.0))
    win = max(10.0, min(180.0, float(window_sec or 45.0)))
    ordered = sorted(
        [s for s in (segments or []) if isinstance(s, dict) and str(s.get("text") or "").strip()],
        key=lambda x: float(x.get("start") or 0.0),
    )

    anchor_ts = format_ts(anchor)
    if not ordered:
        return {
            "anchor_sec": round(anchor, 2),
            "anchor_ts": anchor_ts,
            "window_sec": win,
            "before": [],
            "current": None,
            "after": [],
            "segments": [],
        }

    anchor_idx = 0
    best_dist = float("inf")
    for idx, seg in enumerate(ordered):
        st = float(seg.get("start") or 0.0)
        en = float(seg.get("end") or st)
        if st <= anchor <= max(en, st + 1.0):
            anchor_idx = idx
            best_dist = 0.0
            break
        dist = abs(st - anchor)
        if dist < best_dist:
            best_dist = dist
            anchor_idx = idx

    chosen_indices: set[int] = {anchor_idx}
    for idx, seg in enumerate(ordered):
        st = float(seg.get("start") or 0.0)
        if anchor - win <= st <= anchor + win:
            chosen_indices.add(idx)

    if anchor_idx > 0:
        chosen_indices.add(anchor_idx - 1)
    if anchor_idx + 1 < len(ordered):
        chosen_indices.add(anchor_idx + 1)

    sorted_indices = sorted(chosen_indices)
    if len(sorted_indices) > 8:
        pos = sorted_indices.index(anchor_idx)
        left = max(0, pos - 3)
        right = min(len(sorted_indices), left + 8)
        left = max(0, right - 8)
        sorted_indices = sorted_indices[left:right]

    def _pack(seg: dict[str, Any]) -> dict[str, Any]:
        st = float(seg.get("start") or 0.0)
        return {
            "start": round(st, 2),
            "end": round(float(seg.get("end") or st), 2),
            "ts": str(seg.get("ts") or format_ts(st)),
            "text": str(seg.get("text") or "").strip(),
        }

    before = [_pack(ordered[i]) for i in sorted_indices if i < anchor_idx]
    current = _pack(ordered[anchor_idx])
    after = [_pack(ordered[i]) for i in sorted_indices if i > anchor_idx]
    packed_all = [*before, current, *after]

    return {
        "anchor_sec": round(anchor, 2),
        "anchor_ts": anchor_ts,
        "window_sec": win,
        "before": before,
        "current": current,
        "after": after,
        "segments": packed_all,
    }


def media_dir() -> Path:
    d = config.data_dir() / "media_uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve_safe_media_path(filename: str) -> Path | None:
    """严格校验媒体文件名，防止目录穿越或越界读取 media_uploads 目录外文件。"""
    raw = str(filename or "").strip()
    if not raw or "\x00" in raw or "/" in raw or "\\" in raw or ".." in raw:
        return None
    if Path(raw).name != raw or Path(raw).is_absolute():
        return None
    root = media_dir().resolve()
    cand = (root / raw).resolve()
    if cand.parent != root or not cand.is_relative_to(root):
        return None
    return cand


def hydrate_lesson(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """将 media_lessons 数据库行反序列化为完整的课程字典（含安全媒体文件存在性检查与学习进度计算）。"""
    if not row:
        return None

    def _j(field: str, default: Any):
        try:
            val = json.loads(row.get(field) or "")
            return val if isinstance(val, type(default)) else default
        except (TypeError, ValueError):
            return default

    safe_fp = resolve_safe_media_path(row.get("media_filename") or "")
    chapters = _j("chapters_json", [])
    completed_raw = _j("completed_chapters_json", [])
    completed_chapters = sorted({int(x) for x in completed_raw if isinstance(x, int) or (isinstance(x, str) and x.isdigit())})
    duration_sec = float(row.get("duration_sec") or 0)
    playback_sec = max(0.0, float(row.get("playback_sec") or 0))
    if chapters:
        valid_done = [idx for idx in completed_chapters if 0 <= idx < len(chapters)]
        progress_pct = min(100, round(100.0 * len(valid_done) / max(1, len(chapters))))
    elif duration_sec > 0:
        progress_pct = min(100, round(100.0 * playback_sec / duration_sec))
    else:
        progress_pct = 0
    return {
        "id": row["id"],
        "title": row["title"],
        "source_type": row["source_type"],
        "media_filename": row.get("media_filename") or "",
        "has_media_file": bool(safe_fp and safe_fp.exists()),
        "mime_type": row.get("mime_type") or "",
        "source_url": row.get("source_url") or "",
        "duration_sec": duration_sec,
        "playback_sec": round(playback_sec, 2),
        "progress_pct": int(progress_pct),
        "transcript": _j("transcript_json", []),
        "chapters": chapters,
        "completed_chapters": completed_chapters,
        "notes_markdown": row.get("notes_markdown") or "",
        "notes_path": row.get("notes_path") or "",
        "mindmap_mermaid": row.get("mindmap_mermaid") or "",
        "slides": _j("slides_json", []),
        "qa_history": _j("qa_history_json", []),
        "tags": _j("tags_json", []),
        "created": row["created"],
        "updated": row["updated"],
    }
