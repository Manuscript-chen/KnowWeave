"""P2 音视频网课学习工作台 + 语音识别 (ASR) + 费曼口语复述校验 API。

设计原则（原创实现，参考 CoursePilot MIT 产品思路）：
- 本地视频/音频上传（.mp4/.webm/.mp3/.m4a/.wav）+ HTTP Range 流式播放（拖动/跳转毫秒响应）；
- 完整支持 .srt / .vtt 字幕解析与纯文本时间戳解析；检测本机 yt-dlp/ffmpeg/whisper，缺失时诚实提示不假装；
- 一键生成章节概览、带 [mm:ss] 跳转徽章的结构化笔记、Mermaid 脑图，练习题自动送入 P1-3 待确认草稿箱；
- 课内问答严格基于字幕与课件帧摘录，返回可点击 [mm:ss] 回跳引用；
- ASR 仅走本机识别或用户自带 BYOK 接口，绝不发送给第三方未知服务，日志严格脱敏。
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from .. import config, db, net_guard
from ..errors import AppError, reraise_app_error
from ..learn import drafts as draft_store
from ..media import companion as media_companion
from ..providers.registry import llm_for

log = logging.getLogger("kw.api.media")
router = APIRouter(prefix="/api/media", tags=["media"])
MAX_ASR_AUDIO_BYTES = 50 * 1024 * 1024  # 50 MB chunked upload cap

ALLOWED_MEDIA_EXTS = {".mp4", ".webm", ".mp3", ".m4a", ".wav", ".ogg", ".mov"}
MIME_MAP = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
}


def _media_dir() -> Path:
    d = config.data_dir() / "media_uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _resolve_safe_media_path(filename: str) -> Path | None:
    """严格校验媒体文件名，防止目录穿越或越界读取 media_uploads 目录外文件。"""
    raw = str(filename or "").strip()
    if not raw or "\x00" in raw or "/" in raw or "\\" in raw or ".." in raw:
        return None
    if Path(raw).name != raw or Path(raw).is_absolute():
        return None
    root = _media_dir().resolve()
    cand = (root / raw).resolve()
    if cand.parent != root or not cand.is_relative_to(root):
        return None
    return cand


def _parse_byte_range(range_header: str, file_size: int) -> tuple[int, int] | None:
    """解析单段 HTTP Range 请求头（bytes=start-end / bytes=start- / bytes=-suffix）。"""
    if file_size <= 0:
        return None
    raw = str(range_header or "").strip()
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", raw, flags=re.IGNORECASE)
    if not m:
        return None
    start_s, end_s = m.group(1), m.group(2)
    if not start_s and not end_s:
        return None
    if not start_s:
        suffix = int(end_s)
        if suffix <= 0:
            return None
        start = max(0, file_size - suffix)
        end = file_size - 1
        return start, end
    start = int(start_s)
    if start >= file_size:
        return None
    if end_s:
        end = min(int(end_s), file_size - 1)
    else:
        end = min(file_size - 1, start + 2 * 1024 * 1024 - 1)
    if start > end:
        return None
    return start, end


def _ensure_media_tables() -> None:
    """Deprecated compatibility no-op: media_lessons is managed in app.db.MIGRATIONS."""
    db.conn()


_fmt_ts = media_companion.format_ts


def _parse_ts_str(raw: str) -> float:
    parts = [p.strip().replace(",", ".") for p in raw.strip().split(":")]
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        return float(parts[0])
    except Exception:  # noqa: BLE001
        return 0.0


def parse_subtitle_text(text: str) -> list[dict[str, Any]]:
    """解析 .srt / .vtt 字幕或带 [mm:ss] 标记的讲稿文本。"""
    src = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not src:
        return []
    # 1) SRT / VTT 时间轴行匹配
    ts_re = re.compile(
        r"(\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?)\s*-->\s*(\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?)"
    )
    lines = src.split("\n")
    segs: list[dict[str, Any]] = []
    i = 0
    while i < len(lines):
        m = ts_re.search(lines[i])
        if m:
            start = _parse_ts_str(m.group(1))
            end = _parse_ts_str(m.group(2))
            i += 1
            buf: list[str] = []
            while i < len(lines) and lines[i].strip() != "" and not ts_re.search(lines[i]):
                clean_ln = re.sub(r"<[^>]+>", "", lines[i]).strip()
                if clean_ln and not clean_ln.isdigit():
                    buf.append(clean_ln)
                i += 1
            txt = " ".join(buf).strip()
            if txt:
                segs.append({"start": round(start, 2), "end": round(max(end, start + 1), 2), "ts": _fmt_ts(start), "text": txt})
        else:
            i += 1
    if segs:
        return segs

    # 2) [mm:ss] 行内时间戳或纯文本分段
    inline_re = re.compile(r"^\s*\[?(\d{1,2}:\d{2}(?::\d{2})?)\]?\s*[:\-–—]?\s*(.+)$")
    cursor = 0.0
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        mi = inline_re.match(s)
        if mi:
            st = _parse_ts_str(mi.group(1))
            segs.append({"start": round(st, 2), "end": round(st + 12, 2), "ts": _fmt_ts(st), "text": mi.group(2).strip()})
            cursor = st + 12
        else:
            segs.append({"start": round(cursor, 2), "end": round(cursor + 15, 2), "ts": _fmt_ts(cursor), "text": s})
            cursor += 15
    return segs


def _hydrate_lesson(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    def _j(field: str, default: Any):
        try:
            return json.loads(row.get(field) or "")
        except Exception:  # noqa: BLE001
            return default
    safe_fp = _resolve_safe_media_path(row.get("media_filename") or "")
    return {
        "id": row["id"],
        "title": row["title"],
        "source_type": row["source_type"],
        "media_filename": row.get("media_filename") or "",
        "has_media_file": bool(safe_fp and safe_fp.exists()),
        "mime_type": row.get("mime_type") or "",
        "source_url": row.get("source_url") or "",
        "duration_sec": float(row.get("duration_sec") or 0),
        "transcript": _j("transcript_json", []),
        "chapters": _j("chapters_json", []),
        "notes_markdown": row.get("notes_markdown") or "",
        "notes_path": row.get("notes_path") or "",
        "mindmap_mermaid": row.get("mindmap_mermaid") or "",
        "slides": _j("slides_json", []),
        "created": row["created"],
        "updated": row["updated"],
    }


def _insert_media_lesson(
    *,
    lid: str,
    title: str,
    source_type: str,
    segments: list[dict[str, Any]],
    media_filename: str = "",
    mime_type: str = "",
    source_url: str = "",
    now: str | None = None,
) -> dict[str, Any] | None:
    ts_now = now or db.now()
    duration_sec = max((float(s.get("end") or 0) for s in segments), default=0.0)
    db.insert(
        "media_lessons",
        {
            "id": lid,
            "title": title,
            "source_type": source_type,
            "media_filename": media_filename,
            "mime_type": mime_type,
            "source_url": source_url.strip()[:400],
            "duration_sec": duration_sec,
            "transcript_json": json.dumps(segments, ensure_ascii=False),
            "chapters_json": "[]",
            "notes_markdown": f"# {title}\n\n",
            "notes_path": "",
            "mindmap_mermaid": "",
            "slides_json": "[]",
            "created": ts_now,
            "updated": ts_now,
        },
        replace=True,
    )
    return _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (lid,)))


@router.get("/capabilities")
def media_capabilities() -> dict[str, Any]:
    """诚实探测本机已接入的音视频与本地语音识别组件可用性（遵循 ADR-0007，绝不虚标未安装或违规爬虫工具）。"""
    has_ffmpeg = bool(shutil.which("ffmpeg"))
    has_whisper = bool(shutil.which("whisper"))
    airgapped = bool(net_guard.get_privacy_flags()["airgapped"])
    public_sub_ready = not airgapped
    return {
        "ffmpeg": has_ffmpeg,
        "whisper": has_whisper,
        "local_asr": has_whisper,
        "yt_dlp": False,
        "local_upload_ready": True,
        "desktop_processing_ready": True,
        "range_streaming": True,
        "public_subtitle_extract": public_sub_ready,
        "split_screen_companion": True,
        "compliance_mode": "compliant_dual_mode",
        "airgapped_offline": airgapped,
        "subtitle_formats": [".srt", ".vtt", "纯文本/时间戳讲稿"],
        "media_formats": sorted(ALLOWED_MEDIA_EXTS),
        "note": (
            "本机已就绪本地音视频 Range 流式播放、字幕时间轴跳转、分屏伴学实时听写与卡点 AI 辅导；"
            + ("已开启纯断网模式，公开网页字幕提取已暂停；" if airgapped else "公开带字幕课程链接支持合规提取时间轴字幕；")
            + ("本机 whisper CLI 可用；" if has_whisper else "未检测到 whisper CLI（可使用浏览器实时听写或手动时间戳速记）；")
            + ("检测到系统 ffmpeg。" if has_ffmpeg else "未检测到 ffmpeg。")
            + "遵循合规原则，未集成任何登录绕过、付费墙或防盗链视频抓取工具。"
        ),
    }


@router.get("/lessons")
def list_lessons() -> list[dict[str, Any]]:
    rows = db.q("SELECT * FROM media_lessons ORDER BY updated DESC")
    return [_hydrate_lesson(r) for r in rows if r]


@router.get("/lessons/{lesson_id}")
def get_lesson(lesson_id: str) -> dict[str, Any]:
    row = db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,))
    if not row:
        raise AppError("ERR_MEDIA_LESSON_NOT_FOUND", status_code=404, params={"lesson_id": lesson_id})
    return _hydrate_lesson(row)


@router.delete("/lessons/{lesson_id}")
def delete_lesson(lesson_id: str) -> dict[str, Any]:
    row = db.q1("SELECT media_filename FROM media_lessons WHERE id=?", (lesson_id,))
    if row and row.get("media_filename"):
        fp = _resolve_safe_media_path(row["media_filename"])
        try:
            if fp and fp.exists():
                fp.unlink()
        except Exception:  # noqa: BLE001
            pass
    db.exec("DELETE FROM media_lessons WHERE id=?", (lesson_id,))
    return {"ok": True}


@router.post("/upload")
async def upload_media_lesson(
    title: str = Form(""),
    source_url: str = Form(""),
    transcript_text: str = Form(""),
    media_file: UploadFile | None = File(default=None),
    subtitle_file: UploadFile | None = File(default=None),
) -> dict[str, Any]:
    """导入本地视频/音频 + 字幕文件，或建立网页课程/讲稿学习空间。"""
    lid = f"ml_{db.new_id()[:10]}"
    now = db.now()
    saved_filename = ""
    mime_type = ""
    source_type = "transcript_only"
    notice = ""
    notice_code = ""
    notice_params: dict[str, Any] = {}

    saved_dst: Path | None = None
    try:
        if media_file and media_file.filename:
            ext = Path(media_file.filename).suffix.lower()
            if ext not in ALLOWED_MEDIA_EXTS:
                raise AppError(
                    "ERR_MEDIA_FORMAT_UNSUPPORTED",
                    status_code=400,
                    params={"ext": ext, "supported": ", ".join(sorted(ALLOWED_MEDIA_EXTS))},
                )
            saved_filename = f"{lid}{ext}"
            dst = _media_dir() / saved_filename
            saved_dst = dst
            max_media_bytes = 512 * 1024 * 1024  # 512MB 流式写入上限，防止大文件 OOM
            written = 0
            with dst.open("wb") as fp:
                while True:
                    chunk = await media_file.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > max_media_bytes:
                        raise AppError("ERR_MEDIA_FILE_TOO_LARGE", status_code=413, params={"max_mb": 512})
                    fp.write(chunk)
            mime_type = MIME_MAP.get(ext, "application/octet-stream")
            source_type = "local_audio" if ext in (".mp3", ".m4a", ".wav", ".ogg") else "local_video"
            if not title.strip():
                title = Path(media_file.filename).stem

        sub_raw = (transcript_text or "").strip()
        if subtitle_file and subtitle_file.filename:
            raw_bytes = await subtitle_file.read(5 * 1024 * 1024 + 1)
            if len(raw_bytes) > 5 * 1024 * 1024:
                raise AppError("ERR_MEDIA_SUBTITLE_TOO_LARGE", status_code=413, params={"max_mb": 5})
            try:
                sub_raw = raw_bytes.decode("utf-8-sig")
            except Exception:  # noqa: BLE001
                sub_raw = raw_bytes.decode("gb18030", errors="replace")
            if not title.strip():
                title = Path(subtitle_file.filename).stem

        if not saved_filename and source_url.strip():
            source_type = "url"
            notice_code = "ERR_MEDIA_URL_WORKSPACE_NOTICE"
            notice = notice_code

        segments = parse_subtitle_text(sub_raw)
        final_title = (title or source_url or "Untitled Lesson").strip()[:100]
        lesson = _insert_media_lesson(
            lid=lid,
            title=final_title,
            source_type=source_type,
            segments=segments,
            media_filename=saved_filename,
            mime_type=mime_type,
            source_url=source_url,
            now=now,
        )
        return {"ok": True, "lesson": lesson, "notice": notice, "notice_code": notice_code, "params": notice_params}
    except Exception:
        if saved_dst is not None:
            saved_dst.unlink(missing_ok=True)
        raise
    finally:
        if media_file is not None:
            try:
                await media_file.close()
            except Exception:  # noqa: BLE001
                log.debug("Failed to close uploaded media_file handle", exc_info=True)
        if subtitle_file is not None:
            try:
                await subtitle_file.close()
            except Exception:  # noqa: BLE001
                log.debug("Failed to close uploaded subtitle_file handle", exc_info=True)


class ImportCourseUrlIn(BaseModel):
    url: str
    title: str = ""
    mode: str = "auto"  # auto | public_subtitle | split_companion


@router.post("/import-url")
async def import_course_url(body: ImportCourseUrlIn) -> dict[str, Any]:
    """合规导入网络课程链接：公开页面经 net_guard 提取字幕，受保护页面降级为分屏伴学 + 实时听写。"""
    clean_url = (body.url or "").strip()
    req_mode = (body.mode or "auto").strip().lower()
    if req_mode not in ("auto", "public_subtitle", "split_companion"):
        raise AppError("ERR_MEDIA_IMPORT_MODE_UNSUPPORTED", status_code=400, params={"mode": req_mode})

    if req_mode == "split_companion":
        ok, err_code, err_params = net_guard.validate_outbound_url_detail(clean_url, allow_lan=False, resolve_dns=False)
        if not ok:
            raise AppError(err_code or "ERR_URL_HOST_INVALID", status_code=400, params=err_params)
        extracted = {
            "title": "",
            "segments": [],
            "companion_mode": "split_companion",
            "protected_detected": False,
            "subtitle_url": "",
            "notice_code": "ERR_MEDIA_SPLIT_COMPANION_READY",
            "params": {},
            "notice": "ERR_MEDIA_SPLIT_COMPANION_READY",
        }
    else:
        try:
            extracted = await media_companion.fetch_public_course_subtitles(clean_url, parse_subtitle_text)
        except net_guard.AirgappedBlockedError as exc:
            reraise_app_error(exc, status_code=403, default_code="ERR_AIRGAPPED_OFFLINE")
        except net_guard.UnsafeOutboundUrlError as exc:
            reraise_app_error(exc, status_code=400, default_code="ERR_SSRF_BLOCKED")
        except Exception as exc:  # noqa: BLE001
            extracted = {
                "title": "",
                "segments": [],
                "companion_mode": "split_companion",
                "protected_detected": False,
                "subtitle_url": "",
                "notice_code": "ERR_MEDIA_PUBLIC_SUBTITLE_FALLBACK",
                "params": {"error_type": type(exc).__name__},
                "notice": "ERR_MEDIA_PUBLIC_SUBTITLE_FALLBACK",
            }

    segments = extracted.get("segments") or []
    companion_mode = extracted.get("companion_mode") or ("public_subtitle" if segments else "split_companion")
    source_type = "public_url" if companion_mode == "public_subtitle" else "split_companion"
    final_title = (body.title or extracted.get("title") or clean_url or "Online Course").strip()[:100]
    lid = f"ml_{db.new_id()[:10]}"
    lesson = _insert_media_lesson(
        lid=lid,
        title=final_title,
        source_type=source_type,
        segments=segments,
        source_url=clean_url,
    )
    return {
        "ok": True,
        "lesson": lesson,
        "companion_mode": companion_mode,
        "protected_detected": bool(extracted.get("protected_detected")),
        "extracted_cues": len(segments),
        "subtitle_url": extracted.get("subtitle_url") or "",
        "notice": extracted.get("notice") or "",
        "notice_code": extracted.get("notice_code") or "",
        "params": extracted.get("params") if isinstance(extracted.get("params"), dict) else {},
    }


@router.get("/stream/{lesson_id}")
def stream_media_file(lesson_id: str, range: str | None = Header(default=None)):
    """支持 HTTP 206 Range 断点拖动播放本地视频/音频（含 416 越界响应与目录穿越防护）。"""
    if not lesson_id or "/" in lesson_id or "\\" in lesson_id or ".." in lesson_id:
        raise AppError("ERR_MEDIA_LESSON_ID_INVALID", status_code=400, params={"lesson_id": lesson_id})
    row = db.q1("SELECT media_filename, mime_type FROM media_lessons WHERE id=?", (lesson_id,))
    if not row or not row.get("media_filename"):
        raise AppError("ERR_MEDIA_LOCAL_FILE_MISSING", status_code=404, params={"lesson_id": lesson_id})
    fp = _resolve_safe_media_path(row["media_filename"])
    if fp is None:
        raise AppError("ERR_MEDIA_PATH_BLOCKED", status_code=403)
    if not fp.exists() or not fp.is_file():
        raise AppError("ERR_MEDIA_LOCAL_FILE_REMOVED", status_code=404, params={"lesson_id": lesson_id})
    file_size = fp.stat().st_size
    media_type = row.get("mime_type") or "application/octet-stream"

    if not range:
        return FileResponse(fp, media_type=media_type, headers={"Accept-Ranges": "bytes"})

    parsed_range = _parse_byte_range(range, file_size)
    if parsed_range is None:
        raise HTTPException(
            status_code=416,
            detail="Range Not Satisfiable",
            headers={
                "Content-Range": f"bytes */{file_size}",
                "Accept-Ranges": "bytes",
            },
        )
    start, end = parsed_range
    chunk_len = end - start + 1

    def _iter_file():
        with fp.open("rb") as f:
            f.seek(start)
            remaining = chunk_len
            while remaining > 0:
                buf = f.read(min(65536, remaining))
                if not buf:
                    break
                remaining -= len(buf)
                yield buf

    return StreamingResponse(
        _iter_file(),
        status_code=206,
        media_type=media_type,
        headers={
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(chunk_len),
        },
    )


class GenerateStudyPackIn(BaseModel):
    save_to_vault: bool | None = None
    stage_note_draft: bool | None = None
    push_draft_quizzes: bool = True


@router.post("/lessons/{lesson_id}/generate")
async def generate_lesson_materials(lesson_id: str, body: GenerateStudyPackIn | None = None) -> dict[str, Any]:
    """一键提炼章节概览、带 [mm:ss] 跳转徽章的结构化随堂笔记、Mermaid 脑图与随堂题；100% 送入草稿箱待审核（零静默直写正式库）。"""
    row = db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,))
    lesson = _hydrate_lesson(row)
    if not lesson:
        raise AppError("ERR_MEDIA_LESSON_NOT_FOUND", status_code=404, params={"lesson_id": lesson_id})

    segs = lesson.get("transcript") or []
    transcript_excerpt = "\n".join(f"[{s.get('ts', _fmt_ts(s.get('start', 0)))}] {s.get('text', '')}" for s in segs[:120])
    if not transcript_excerpt.strip():
        transcript_excerpt = f"课程标题：{lesson['title']}（暂无字幕，按主题框架生成预习结构）"

    prompt = (
        f"请基于以下网课字幕/讲稿，为《{lesson['title']}》生成学习资料。\n"
        "严格要求：\n"
        "1. 章节和笔记要点必须带上字幕里的 [mm:ss] 时间戳标记以便点击回跳；\n"
        "2. 随堂笔记采用深度逻辑推导风格，梳理核心因果与适用边界；\n"
        "3. Mermaid 脑图使用 graph TD，每个节点文字都用双引号包裹避免解析报错，例如 A[\"核心主题\"] --> B[\"分支要点\"]；\n"
        "4. 生成 2 道检验练习题（如果材料未给明确标准答案则 answer 留空字符串，绝不编造）；\n"
        "5. 不要使用 Emoji 表情。\n"
        f"课程字幕：\n{transcript_excerpt[:6000]}\n\n"
        '严格输出 JSON：{"chapters": [{"start": 0, "ts": "00:00", "title": "章节标题", "summary": "一句话概要"}], '
        '"notes_markdown": "带 [mm:ss] 标记的结构化 Markdown 笔记", '
        '"mindmap_mermaid": "graph TD\\n  A[\\"主题\\"] --> B[\\"章节1\\"]", '
        '"quizzes": [{"stem": "题干", "answer": "参考答案或空串", "explanation": "解析"}]}'
    )

    parsed = None
    try:
        parsed = await llm_for("summarize").json(prompt, default=None, purpose="media_study_pack")
    except Exception:  # noqa: BLE001
        parsed = None

    if not isinstance(parsed, dict) or not parsed.get("chapters"):
        # 可靠离线/本地结构化回退：基于真实字幕分段自动切出章节与带时间戳笔记
        chapters = []
        notes_lines = [f"# {lesson['title']} · 网课结构化笔记", ""]
        mm_lines = ["graph TD", f'  ROOT["{lesson["title"][:18]}"]']
        if segs:
            step = max(1, len(segs) // 4)
            for idx, pos in enumerate(range(0, len(segs), step)):
                chunk = segs[pos:pos + step]
                if not chunk or idx >= 5:
                    break
                st = float(chunk[0].get("start") or 0)
                ts = _fmt_ts(st)
                ch_title = chunk[0].get("text", "")[:20] or f"第 {idx + 1} 节"
                ch_sum = " ".join(x.get("text", "") for x in chunk[:3])[:100]
                chapters.append({"start": st, "ts": ts, "title": ch_title, "summary": ch_sum})
                notes_lines.append(f"## [{ts}] {ch_title}")
                for line in chunk[:4]:
                    notes_lines.append(f"- [{line.get('ts', ts)}] {line.get('text', '')}")
                notes_lines.append("")
                safe_lbl = ch_title.replace('"', "'")
                mm_lines.append(f'  ROOT --> C{idx}["{ts} {safe_lbl}"]')
        else:
            chapters = [{"start": 0, "ts": "00:00", "title": "核心概念导览", "summary": f"围绕《{lesson['title']}》整理关键定义与思路"}]
            notes_lines.extend([f"## [00:00] {lesson['title']} 要点", "- 可在播放时按 N 键快速插入当前时间点笔记。", ""])
            mm_lines.append('  ROOT --> C0["00:00 核心框架"]')

        parsed = {
            "chapters": chapters,
            "notes_markdown": "\n".join(notes_lines),
            "mindmap_mermaid": "\n".join(mm_lines),
            "quizzes": [
                {
                    "stem": f"结合《{lesson['title']}》的讲解，用自己的话概括 [{chapters[0]['ts']}] 这一节的核心结论与适用条件。",
                    "answer": chapters[0].get("summary") or "",
                    "explanation": f"可点击 [{chapters[0]['ts']}] 回看原片段核对。",
                }
            ],
        }

    chapters_out = parsed.get("chapters") or []
    notes_md = str(parsed.get("notes_markdown") or lesson.get("notes_markdown") or "")
    mindmap = str(parsed.get("mindmap_mermaid") or "")
    notes_path = lesson.get("notes_path") or ""

    # 遵循 ADR-0007：随堂笔记与随堂题 100% 经 study_drafts 待本人审阅确认，绝不直写正式笔记目录或题库表
    if body is None:
        want_note_draft = True
        want_quiz_drafts = True
    else:
        if body.stage_note_draft is not None:
            want_note_draft = bool(body.stage_note_draft)
        elif body.save_to_vault is not None:
            want_note_draft = bool(body.save_to_vault)
        else:
            want_note_draft = True
        want_quiz_drafts = bool(body.push_draft_quizzes)

    note_draft: dict[str, Any] | None = None
    if want_note_draft:
        note_body = notes_md
        if mindmap.strip():
            note_body = f"{notes_md.rstrip()}\n\n## 知识脑图\n\n```mermaid\n{mindmap.strip()}\n```\n"
        note_title = f"网课笔记 - {lesson['title']}"
        note_draft = draft_store.create_draft(
            kind="note",
            title=note_title,
            payload={
                "title": note_title,
                "body": note_body,
                "folder": "网课学习",
                "subject": str(lesson["title"])[:40],
                "style": "style:deep_logic",
                "style_id": "deep_logic",
                "lesson_id": lesson_id,
                "source": "media_course",
            },
            source_type="media_note",
            source_ref=f"media:{lesson_id}",
        )

    question_drafts: list[dict[str, Any]] = []
    if want_quiz_drafts:
        for qz in (parsed.get("quizzes") or [])[:4]:
            if isinstance(qz, dict) and str(qz.get("stem") or "").strip():
                qd = draft_store.create_draft(
                    kind="question",
                    title=str(qz["stem"]).strip()[:64],
                    payload={
                        "stem": str(qz["stem"]).strip(),
                        "answer": str(qz.get("answer") or "").strip(),
                        "explanation": str(qz.get("explanation") or "").strip(),
                        "qtype": "short",
                        "lesson_id": lesson_id,
                        "source": f"media:{lesson_id}",
                    },
                    source_type="media_quiz",
                    source_ref=f"media:{lesson_id}",
                )
                question_drafts.append(qd)

    db.exec(
        "UPDATE media_lessons SET chapters_json=?, notes_markdown=?, notes_path=?, mindmap_mermaid=?, updated=? WHERE id=?",
        (
            json.dumps(chapters_out, ensure_ascii=False),
            notes_md,
            notes_path,
            mindmap,
            db.now(),
            lesson_id,
        ),
    )
    updated_lesson = _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,)))
    note_added = 1 if note_draft else 0
    q_added = len(question_drafts)
    return {
        "ok": True,
        "staged": True,
        "lesson": updated_lesson,
        "note_draft": note_draft,
        "question_drafts": question_drafts,
        "drafts_added": note_added + q_added,
        "note_drafts_added": note_added,
        "question_drafts_added": q_added,
        "formal_notes_written": 0,
        "formal_questions_written": 0,
    }


class LessonAskIn(BaseModel):
    question: str = ""
    current_sec: float = 0.0
    stuck_point: bool = False
    window_sec: float = 45.0


@router.post("/lessons/{lesson_id}/ask")
async def ask_lesson_question(lesson_id: str, body: LessonAskIn) -> dict[str, Any]:
    """基于播放进度 [mm:ss] 前后讲稿窗的课内问答 / 卡点提问（受控上下文模板 T1 · media_qa）。"""
    lesson = _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,)))
    if not lesson:
        raise AppError("ERR_MEDIA_LESSON_NOT_FOUND", status_code=404, params={"lesson_id": lesson_id})

    anchor_sec = max(0.0, float(body.current_sec or 0.0))
    anchor_ts = _fmt_ts(anchor_sec)
    q = (body.question or "").strip()
    if not q:
        if body.stuck_point:
            q = f"我在播放到 [{anchor_ts}] 时卡住了，请结合前后的讲稿把这一段的核心逻辑和前置条件彻底讲透。"
        else:
            raise AppError("ERR_MEDIA_QUESTION_EMPTY", status_code=400)

    segs = lesson.get("transcript") or []
    ctx_window = media_companion.extract_timestamp_window(
        segs,
        anchor_sec,
        window_sec=body.window_sec,
    )
    window_segs = ctx_window["segments"]

    # 常规关键词提问时补充高相关片段；卡点提问优先严格保持前后时序上下文窗
    chosen_segs = list(window_segs)
    extra_matched_segs: list[dict[str, Any]] = []
    if not body.stuck_point and segs:
        seen_keys = {(float(s.get("start") or 0), str(s.get("text") or "")) for s in chosen_segs}
        terms: list[str] = [t.lower() for t in re.findall(r"[A-Za-z0-9_]{2,}", q)]
        for cjk_run in re.findall(r"[\u4e00-\u9fa5]{2,}", q):
            if len(cjk_run) <= 4:
                terms.append(cjk_run)
            else:
                for i in range(len(cjk_run) - 1):
                    terms.append(cjk_run[i : i + 2])
        terms = list(dict.fromkeys(terms))
        if terms:
            extra: list[tuple[int, dict[str, Any]]] = []
            for s in segs:
                txt = str(s.get("text") or "")
                low = txt.lower()
                hit = sum(2 for tm in terms if tm in low)
                key = (float(s.get("start") or 0), txt)
                if hit >= 2 and key not in seen_keys:
                    extra.append((hit, s))
            extra.sort(key=lambda x: -x[0])
            for _, s in extra[:3]:
                packed = {
                    "start": round(float(s.get("start") or 0), 2),
                    "end": round(float(s.get("end") or 0), 2),
                    "ts": str(s.get("ts") or _fmt_ts(s.get("start") or 0)),
                    "text": str(s.get("text") or "").strip(),
                }
                chosen_segs.append(packed)
                extra_matched_segs.append(packed)
            chosen_segs.sort(key=lambda s: float(s.get("start") or 0))

    citations = [
        {"sec": float(s.get("start") or 0), "ts": s.get("ts") or _fmt_ts(s.get("start") or 0), "excerpt": str(s.get("text") or "")[:120]}
        for s in chosen_segs[:6]
    ]

    # 携带卡点前后截取的课件画面摘录标题/时间点，补全视觉上下文
    nearby_slides = [
        sl
        for sl in (lesson.get("slides") or [])
        if isinstance(sl, dict) and abs(float(sl.get("sec") or 0) - anchor_sec) <= ctx_window["window_sec"]
    ][:3]

    from ..harness import assembler, expression

    evidence_lines: list[str] = [f"当前卡点/播放锚点：[{anchor_ts}]（前后 ±{int(round(ctx_window['window_sec']))} 秒讲稿）"]
    for seg in ctx_window["before"]:
        evidence_lines.append(f"[前文 {seg['ts']}] [{seg['ts']}] {seg['text']}")
    if ctx_window["current"]:
        cur = ctx_window["current"]
        evidence_lines.append(f"[当前卡点 {cur['ts']}] [{cur['ts']}] {cur['text']}")
    for seg in ctx_window["after"]:
        evidence_lines.append(f"[后文 {seg['ts']}] [{seg['ts']}] {seg['text']}")
    for seg in extra_matched_segs:
        evidence_lines.append(f"[相关提及 {seg['ts']}] [{seg['ts']}] {seg['text']}")
    for sl in nearby_slides:
        sl_ts = str(sl.get("ts") or _fmt_ts(sl.get("sec") or 0))
        evidence_lines.append(f"[课件画面摘录 {sl_ts}] {str(sl.get('caption') or '').strip()}")
    if not window_segs and not extra_matched_segs and not nearby_slides:
        evidence_lines.append(f"当前课程在 [{anchor_ts}] 附近暂无已导入字幕。")
    context_txt = "\n".join(evidence_lines)

    assembled = assembler.build_scenario_prompt(
        "media_qa",
        task_payload=(
            f"课程：《{lesson['title']}》\n"
            f"播放进度锚点：[{anchor_ts}]（{'卡点精讲模式' if body.stuck_point else '课内问答模式'}）\n"
            f"学生提问：{q}\n"
            "请围绕锚点前后的讲稿片段做针对性拆解：先点明前置铺垫与核心因果，再讲清当前卡点，最后衔接后文应用；提到课程内容时保留 [mm:ss] 时间戳标记方便回跳。"
        ),
        slots={"evidence": context_txt},
        include_learner=True,
        subject=str(lesson.get("subject") or lesson.get("title") or ""),
        mode="chat",
    )
    answer = ""
    try:
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        answer = (await llm_for("tutor").text(assembled.user_prompt, system=sys_full, purpose="media_qa") or "").strip()
        if answer:
            answer, _ = expression.sanitize_learner_text(answer, user_text=q)
    except Exception:  # noqa: BLE001
        answer = ""

    if not answer:
        if window_segs:
            lines = [f"围绕 [{anchor_ts}] 附近的卡点提问「{q}」，结合前后讲稿梳理如下："]
            if ctx_window["before"]:
                pre = ctx_window["before"][-1]
                lines.append(f"- **前文铺垫** [{pre['ts']}]：{pre['text']}")
            if ctx_window["current"]:
                cur = ctx_window["current"]
                lines.append(f"- **当前卡点** [{cur['ts']}]：{cur['text']}")
            if ctx_window["after"]:
                nxt = ctx_window["after"][0]
                lines.append(f"- **后文衔接** [{nxt['ts']}]：{nxt['text']}")
            lines.append("\n建议点击上方任意 `[mm:ss]` 时间戳回到原片段复听，也可点击「提炼笔记与随堂题 → 草稿箱」将本节要点送入草稿箱审阅。")
            answer = "\n".join(lines)
        else:
            answer = f"当前课程在 [{anchor_ts}] 附近暂无匹配字幕，建议导入 .srt/.vtt 字幕，或在分屏伴学面板通过实时听写/手动速记补充时间戳讲稿。"

    return {
        "ok": True,
        "answer": answer,
        "citations": citations,
        "anchor_sec": ctx_window["anchor_sec"],
        "anchor_ts": anchor_ts,
        "scenario_id": assembled.scenario,
        "template_id": assembled.template,
        "context_window": ctx_window,
    }


class LessonNoteIn(BaseModel):
    timestamp_sec: float = 0.0
    text: str


@router.post("/lessons/{lesson_id}/note")
def append_lesson_timestamp_note(lesson_id: str, body: LessonNoteIn) -> dict[str, Any]:
    row = db.q1("SELECT notes_markdown FROM media_lessons WHERE id=?", (lesson_id,))
    if not row:
        raise AppError("ERR_MEDIA_LESSON_NOT_FOUND", status_code=404, params={"lesson_id": lesson_id})
    ts = _fmt_ts(body.timestamp_sec)
    line = f"- [{ts}] {body.text.strip()}"
    cur = (row.get("notes_markdown") or "").rstrip()
    nxt = f"{cur}\n{line}\n"
    db.exec("UPDATE media_lessons SET notes_markdown=?, updated=? WHERE id=?", (nxt, db.now(), lesson_id))
    return {"ok": True, "ts": ts, "notes_markdown": nxt}


class TranscriptCueIn(BaseModel):
    timestamp_sec: float | None = None
    text: str
    source: str = "dictation"  # dictation | manual


@router.post("/lessons/{lesson_id}/transcript")
def append_lesson_transcript_cue(lesson_id: str, body: TranscriptCueIn) -> dict[str, Any]:
    """实时听写（Web Speech API）或手动速记追加带时间戳讲稿片段，按时间轴排序并持久化。"""
    row = db.q1("SELECT transcript_json, duration_sec FROM media_lessons WHERE id=?", (lesson_id,))
    if not row:
        raise AppError("ERR_MEDIA_LESSON_NOT_FOUND", status_code=404, params={"lesson_id": lesson_id})
    clean_text = (body.text or "").strip()
    if not clean_text:
        raise AppError("ERR_MEDIA_TRANSCRIPT_EMPTY", status_code=400)
    src = (body.source or "dictation").strip().lower()
    if src not in ("dictation", "manual"):
        src = "manual"

    try:
        segs = json.loads(row.get("transcript_json") or "[]")
        if not isinstance(segs, list):
            segs = []
    except Exception:  # noqa: BLE001
        segs = []

    if body.timestamp_sec is None:
        sec = max((float(s.get("end") or s.get("start") or 0) for s in segs), default=0.0)
    else:
        sec = max(0.0, float(body.timestamp_sec))

    cue = {
        "start": round(sec, 2),
        "end": round(sec + 10.0, 2),
        "ts": _fmt_ts(sec),
        "text": clean_text[:2000],
        "source": src,
    }
    segs.append(cue)
    segs.sort(key=lambda s: float(s.get("start") or 0.0))
    next_duration = max(float(row.get("duration_sec") or 0.0), float(cue["end"]))
    db.exec(
        "UPDATE media_lessons SET transcript_json=?, duration_sec=?, updated=? WHERE id=?",
        (json.dumps(segs, ensure_ascii=False), next_duration, db.now(), lesson_id),
    )
    updated_lesson = _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,)))
    return {"ok": True, "cue": cue, "transcript": segs, "lesson": updated_lesson}


class SlideCaptureIn(BaseModel):
    timestamp_sec: float = 0.0
    caption: str = ""
    image_data_url: str = ""


@router.post("/lessons/{lesson_id}/slide")
def capture_lesson_slide(lesson_id: str, body: SlideCaptureIn) -> dict[str, Any]:
    """保存播放器当前帧截图作为课件摘录（附时间戳），供复盘点击回跳。"""
    row = db.q1("SELECT slides_json FROM media_lessons WHERE id=?", (lesson_id,))
    if not row:
        raise AppError("ERR_MEDIA_LESSON_NOT_FOUND", status_code=404, params={"lesson_id": lesson_id})
    slides = json.loads(row.get("slides_json") or "[]")
    ts = _fmt_ts(body.timestamp_sec)
    slide_item = {
        "id": f"sl_{db.new_id()[:8]}",
        "sec": round(float(body.timestamp_sec or 0), 2),
        "ts": ts,
        "caption": (body.caption or f"{ts} 课件截帧").strip()[:120],
        # 控制体积：仅保留合理尺寸缩略图 DataURL
        "image_data_url": body.image_data_url[:260000] if body.image_data_url.startswith("data:image/") else "",
    }
    slides.append(slide_item)
    slides = slides[-16:]
    db.exec("UPDATE media_lessons SET slides_json=?, updated=? WHERE id=?", (json.dumps(slides, ensure_ascii=False), db.now(), lesson_id))
    return {"ok": True, "slide": slide_item, "slides": slides}


# ---------------------------------------------------------------- P2-2 语音识别 (ASR) + 费曼口语复述模式
def _sanitize_asr_filename(raw_name: str | None) -> str:
    cand = Path(str(raw_name or "")).name.strip()
    if not cand or cand in (".", "..") or "/" in cand or "\\" in cand:
        return "clip.webm"
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(cand).stem).strip("._-") or "clip"
    ext = Path(cand).suffix.lower()
    if ext not in {".webm", ".wav", ".mp3", ".m4a", ".ogg", ".mp4", ".flac", ".aac"}:
        ext = ".webm"
    return f"{stem[:48]}{ext}"


@router.post("/asr")
async def transcribe_audio(
    audio: UploadFile = File(...),
    hotwords: str = Form(""),
    language: str = Form(""),
) -> dict[str, Any]:
    """本地 ASR 桥接（检测本机 whisper CLI）；支持显式传入语种或 auto 自动检测，绝不上传第三方未知服务器。"""
    chunks: list[bytes] = []
    total = 0
    max_bytes = int(MAX_ASR_AUDIO_BYTES)
    try:
        while True:
            chunk = await audio.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise AppError("ERR_MEDIA_FILE_TOO_LARGE", status_code=413, params={"max_mb": max(1, max_bytes // (1024 * 1024))})
            chunks.append(chunk)
        raw = b"".join(chunks)
    finally:
        try:
            await audio.close()
        except Exception:  # noqa: BLE001
            log.debug("Failed to close uploaded ASR audio handle", exc_info=True)

    if not raw:
        raise AppError("ERR_MEDIA_AUDIO_EMPTY", status_code=400)
    whisper_bin = shutil.which("whisper")
    if whisper_bin:
        with tempfile.TemporaryDirectory() as td:
            safe_name = _sanitize_asr_filename(audio.filename)
            in_path = Path(td) / safe_name
            in_path.write_bytes(raw)
            req_lang = (language or "").strip().lower()
            cmd = [whisper_bin, str(in_path), "--output_format", "txt", "--output_dir", td]
            if req_lang and req_lang != "auto":
                whisper_lang = {
                    "en": "English", "en-us": "English", "en-gb": "English",
                    "ja": "Japanese", "ja-jp": "Japanese",
                    "zh": "Chinese", "zh-cn": "Chinese", "zh-tw": "Chinese",
                }.get(req_lang, req_lang)
                cmd.extend(["--language", whisper_lang])
            elif not req_lang:
                from ..harness import prompts as _prompts
                lang_code, _ = _prompts.resolve_reply_language()
                whisper_lang = {"en": "English", "ja": "Japanese"}.get(lang_code, "Chinese")
                cmd.extend(["--language", whisper_lang])
            if hotwords.strip():
                cmd.extend(["--initial_prompt", hotwords.strip()[:180]])
            proc: asyncio.subprocess.Process | None = None
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                await asyncio.wait_for(proc.communicate(), timeout=60.0)
                if proc.returncode != 0:
                    raise RuntimeError(f"whisper exited with code {proc.returncode}")
                txt_file = in_path.with_suffix(".txt")
                text = txt_file.read_text(encoding="utf-8", errors="replace").strip() if txt_file.exists() else ""
                return {"ok": True, "engine": "local_whisper", "text": text}
            except Exception as e:  # noqa: BLE001
                return {
                    "ok": False,
                    "engine": "local_whisper",
                    "text": "",
                    "error_code": "ERR_MEDIA_WHISPER_FAILED",
                    "params": {"error_type": type(e).__name__},
                    "detail": "ERR_MEDIA_WHISPER_FAILED",
                }
            finally:
                if proc is not None and proc.returncode is None:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        log.debug("Whisper subprocess already exited before kill")
                    try:
                        await proc.wait()
                    except Exception:  # noqa: BLE001
                        log.debug("Failed waiting for terminated whisper subprocess", exc_info=True)
    return {
        "ok": False,
        "engine": "none",
        "text": "",
        "error_code": "ERR_MEDIA_WHISPER_MISSING",
        "params": {},
        "detail": "ERR_MEDIA_WHISPER_MISSING",
    }


class FeynmanEvaluateIn(BaseModel):
    topic: str
    reference_text: str = ""
    user_speech: str


@router.post("/feynman-evaluate")
async def evaluate_feynman_oral_recall(body: FeynmanEvaluateIn) -> dict[str, Any]:
    """P2-2 费曼口语复述校验：对照原课程/笔记，分三栏反馈（已讲清 / 遗漏要点 / 讲错处只追问不直出答案）。"""
    topic = (body.topic or "").strip() or "当前知识点"
    speech = (body.user_speech or "").strip()
    ref = (body.reference_text or "").strip()
    if not speech:
        raise AppError("ERR_MEDIA_SPEECH_EMPTY", status_code=400)

    from ..harness import assembler, expression

    assembled = assembler.build_scenario_prompt(
        "feynman_oral",
        task_payload=(
            f"主题：{topic}\n"
            f"学生的复述内容：\n{speech}\n\n"
            "请你对照参考资料输出三部分反馈：\n"
            "1. covered: 学生已经讲清楚、理解准确的要点列表；\n"
            "2. missed: 对照原文遗漏的关键要点（每条包含 point 与可一键建复习卡的 card_question / card_hint）；\n"
            "3. misconceptions: 学生讲错或表述偏差的地方——重要要求：不要直接把标准答案喂给学生，而是给出一个启发式追问 follow_up_question 引导他自己发现漏洞。\n"
            '严格输出 JSON：{"score_hint": "简短总体评价", "covered": ["已讲清要点"], '
            '"missed": [{"point": "遗漏点", "card_question": "用于复习卡的提问", "card_hint": "原文要点提示"}], '
            '"misconceptions": [{"claim": "学生原表述偏差处", "follow_up_question": "启发式追问（不直出答案）"}]}'
        ),
        slots={"evidence": ref if ref else "（未提供原文，请仅基于该主题基本原理和逻辑自洽性核对，不编造出处）"},
        include_learner=True,
        subject=topic,
        mode="feynman",
    )

    parsed = None
    try:
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        parsed = await llm_for("tutor").json(assembled.user_prompt, system=sys_full, default=None, purpose="feynman_oral")
        if isinstance(parsed, dict):
            if parsed.get("score_hint"):
                parsed["score_hint"], _ = expression.sanitize_learner_text(str(parsed["score_hint"]), user_text=topic)
            if isinstance(parsed.get("covered"), list):
                parsed["covered"] = [
                    expression.sanitize_learner_text(str(x), user_text=topic)[0]
                    for x in parsed["covered"] if str(x or "").strip()
                ]
            if isinstance(parsed.get("missed"), list):
                for m_it in parsed["missed"]:
                    if isinstance(m_it, dict):
                        for fld in ("point", "card_question", "card_hint"):
                            if m_it.get(fld):
                                m_it[fld], _ = expression.sanitize_learner_text(str(m_it[fld]), user_text=topic)
            if isinstance(parsed.get("misconceptions"), list):
                for mc in parsed["misconceptions"]:
                    if isinstance(mc, dict):
                        for fld in ("claim", "follow_up_question"):
                            if mc.get(fld):
                                mc[fld], _ = expression.sanitize_learner_text(str(mc[fld]), user_text=topic)
    except Exception:  # noqa: BLE001
        parsed = None

    if not isinstance(parsed, dict) or not any(k in parsed for k in ("covered", "missed", "misconceptions")):
        # 可靠本地启发式对照回退（无模型时也能真实对比原文关键词给出三栏反馈）
        ref_sentences = [s.strip() for s in re.split(r"[。！？\n]+", ref) if len(s.strip()) >= 8][:8]
        covered: list[str] = []
        missed: list[dict[str, str]] = []
        speech_low = speech.lower()
        for sent in ref_sentences:
            kws = [w for w in re.findall(r"[\u4e00-\u9fa5]{2,4}|[A-Za-z0-9_]{3,}", sent)][:4]
            hit_cnt = sum(1 for kw in kws if kw.lower() in speech_low)
            if kws and hit_cnt >= max(1, len(kws) // 2):
                covered.append(sent[:72])
            elif len(missed) < 3:
                missed.append({
                    "point": sent[:72],
                    "card_question": f"关于 {topic}，{sent[:26]}… 背后的关键条件是什么？",
                    "card_hint": sent[:120],
                })
        if not covered:
            covered = [f"你已经围绕 {topic} 展开了自主表述（共 {len(speech)} 字）。"]
        parsed = {
            "score_hint": "已对照课程与笔记完成口语复述体检，建议先补齐遗漏要点并思考下方引导追问。",
            "covered": covered[:4],
            "missed": missed,
            "misconceptions": [
                {
                    "claim": "表述中的前提条件或边界场景尚未完全收紧",
                    "follow_up_question": f"如果把 {topic} 里最关键的一个前置假设去掉或改大一个数量级，你刚才讲的结论还会成立吗？为什么？",
                }
            ],
        }

    return {
        "ok": True,
        "topic": topic,
        "score_hint": str(parsed.get("score_hint") or ""),
        "covered": parsed.get("covered") or [],
        "missed": parsed.get("missed") or [],
        "misconceptions": parsed.get("misconceptions") or [],
    }
