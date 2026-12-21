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
from ..media import companion as media_companion, lessons as media_lessons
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
    return media_companion.media_dir()


def _resolve_safe_media_path(filename: str) -> Path | None:
    return media_companion.resolve_safe_media_path(filename)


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


_fmt_ts = media_lessons._fmt_ts
_parse_ts_str = media_lessons._parse_ts_str
parse_subtitle_text = media_lessons.parse_subtitle_text
_clean_lesson_tags = media_lessons._clean_lesson_tags
_infer_default_lesson_tags = media_lessons._infer_default_lesson_tags
_ensure_lesson_tag_concepts = media_lessons._ensure_lesson_tag_concepts
_hydrate_lesson = media_companion.hydrate_lesson
_insert_media_lesson = media_lessons._insert_media_lesson


@router.get("/visual-cache/{cache_id}")
def get_visual_cache_image(cache_id: str):
    """只读读取本机已缓存的科普事例实图：严格校验 16-64 位小写 hex 防路径穿越，附 nosniff 与图片安全 CSP。"""
    from ..harness import visual_examples

    if not re.fullmatch(r"[a-f0-9]{16,64}", str(cache_id or "")):
        raise AppError("ERR_MEDIA_PATH_BLOCKED", status_code=400)
    resolved = visual_examples.resolve_cached_visual(cache_id)
    if not resolved:
        raise AppError("ERR_FILE_NOT_FOUND", status_code=404, params={"path": cache_id})
    img_path, mime = resolved
    return FileResponse(
        img_path,
        media_type=mime,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=604800, immutable",
            "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'",
        },
    )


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
        "auto_transcribe_ready": has_whisper,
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
            + ("本机 whisper CLI 可用（支持本地音视频一键生成时间轴字幕）；" if has_whisper else "未检测到 whisper CLI（可使用浏览器实时听写、导入字幕或手动时间戳速记）；")
            + ("检测到系统 ffmpeg。" if has_ffmpeg else "未检测到 ffmpeg。")
            + "遵循合规原则，未集成任何登录绕过、付费墙或防盗链视频抓取工具。"
        ),
    }


@router.get("/lessons")
def list_lessons() -> list[dict[str, Any]]:
    media_lessons.dedupe_empty_sample_lessons()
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
        except OSError:
            log.debug("Failed to unlink media file %s during lesson delete", fp, exc_info=True)
    db.exec("DELETE FROM media_lessons WHERE id=?", (lesson_id,))
    return {"ok": True}


@router.post("/upload")
async def upload_media_lesson(
    title: str = Form(""),
    source_url: str = Form(""),
    transcript_text: str = Form(""),
    tags: str = Form(""),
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
        clean_tags = _clean_lesson_tags(tags)
        # 示例微课防重复导入：若已存在同标题讲稿示例课，直接补全并返回已有项，避免出现多个无用副本
        if final_title == media_lessons.SAMPLE_LESSON_TITLE and source_type == "transcript_only" and not saved_filename:
            existing_sample = db.q1(
                "SELECT * FROM media_lessons WHERE title=? AND source_type='transcript_only' "
                "AND COALESCE(media_filename,'')='' ORDER BY updated DESC, rowid DESC LIMIT 1",
                (media_lessons.SAMPLE_LESSON_TITLE,),
            )
            if existing_sample:
                enriched = media_lessons.ensure_sample_lesson_enriched(existing_sample)
                return {"ok": True, "lesson": enriched, "deduped": True, "notice": notice, "notice_code": notice_code, "params": notice_params}
        lesson = _insert_media_lesson(
            lid=lid,
            title=final_title,
            source_type=source_type,
            segments=segments,
            media_filename=saved_filename,
            mime_type=mime_type,
            source_url=source_url,
            tags=clean_tags,
            now=now,
        )
        if final_title == media_lessons.SAMPLE_LESSON_TITLE and source_type == "transcript_only":
            raw_row = db.q1("SELECT * FROM media_lessons WHERE id=?", (lid,))
            lesson = media_lessons.ensure_sample_lesson_enriched(raw_row) or lesson
        if clean_tags:
            await _ensure_lesson_tag_concepts(clean_tags)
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
    tags: list[str] = Field(default_factory=list)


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
    clean_tags = _clean_lesson_tags(body.tags)
    lesson = _insert_media_lesson(
        lid=lid,
        title=final_title,
        source_type=source_type,
        segments=segments,
        source_url=clean_url,
        tags=clean_tags,
    )
    if clean_tags:
        await _ensure_lesson_tag_concepts(clean_tags)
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
    """一键提炼章节概览、带 [mm:ss] 跳转徽章的结构化随堂笔记、Mermaid 脑图与随堂题；100% 送入草稿箱待审核。"""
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
    return await media_lessons.generate_lesson_materials(
        lesson_id,
        stage_note_draft=want_note_draft,
        push_draft_quizzes=want_quiz_drafts,
        llm_for_fn=llm_for,
    )


class LessonAskIn(BaseModel):
    question: str = ""
    current_sec: float = 0.0
    stuck_point: bool = False
    window_sec: float = 45.0
    slide_id: str = ""
    include_slide_images: bool = True


@router.post("/lessons/{lesson_id}/ask")
async def ask_lesson_question(lesson_id: str, body: LessonAskIn) -> dict[str, Any]:
    return await media_lessons.ask_lesson_question(lesson_id, body, llm_for_fn=llm_for)


@router.delete("/lessons/{lesson_id}/qa")
def clear_lesson_qa_history(lesson_id: str) -> dict[str, Any]:
    row = db.q1("SELECT id FROM media_lessons WHERE id=?", (lesson_id,))
    if not row:
        raise AppError("ERR_MEDIA_LESSON_NOT_FOUND", status_code=404, params={"lesson_id": lesson_id})
    db.exec("UPDATE media_lessons SET qa_history_json='[]', updated=? WHERE id=?", (db.now(), lesson_id))
    return {"ok": True}


class AutoTranscribeIn(BaseModel):
    language: str = ""
    model: str = ""
    hotwords: str = ""


@router.post("/lessons/{lesson_id}/auto-transcribe")
async def auto_transcribe_lesson_media(lesson_id: str, body: AutoTranscribeIn | None = None) -> dict[str, Any]:
    """针对已上传的本地音视频调用本机 ffmpeg + whisper CLI 一键生成带时间戳的 .srt 字幕并持久化。"""
    row = db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,))
    if not row:
        raise AppError("ERR_MEDIA_LESSON_NOT_FOUND", status_code=404, params={"lesson_id": lesson_id})
    media_fn = str(row.get("media_filename") or "").strip()
    if not media_fn:
        raise AppError("ERR_MEDIA_LOCAL_FILE_MISSING", status_code=404, params={"lesson_id": lesson_id})
    media_fp = _resolve_safe_media_path(media_fn)
    if media_fp is None:
        raise AppError("ERR_MEDIA_PATH_BLOCKED", status_code=403)
    if not media_fp.exists() or not media_fp.is_file():
        raise AppError("ERR_MEDIA_LOCAL_FILE_REMOVED", status_code=404, params={"lesson_id": lesson_id})

    whisper_bin = shutil.which("whisper")
    if not whisper_bin:
        raise AppError("ERR_MEDIA_WHISPER_MISSING", status_code=400)

    req = body or AutoTranscribeIn()
    ffmpeg_bin = shutil.which("ffmpeg")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        target_audio = media_fp
        if ffmpeg_bin and media_fp.suffix.lower() in {".mp4", ".webm", ".mov"}:
            wav_path = td_path / f"{media_fp.stem}.wav"
            ff_proc: asyncio.subprocess.Process | None = None
            try:
                ff_proc = await asyncio.create_subprocess_exec(
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(media_fp),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    str(wav_path),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                await asyncio.wait_for(ff_proc.communicate(), timeout=180.0)
                if ff_proc.returncode == 0 and wav_path.exists() and wav_path.stat().st_size > 0:
                    target_audio = wav_path
            except Exception as exc:  # noqa: BLE001
                log.debug("ffmpeg audio extraction fallback to direct whisper input: %s", exc)
            finally:
                if ff_proc is not None and ff_proc.returncode is None:
                    try:
                        ff_proc.kill()
                    except ProcessLookupError:
                        log.debug("ffmpeg subprocess already exited")
                    try:
                        await ff_proc.wait()
                    except Exception as wait_exc:  # noqa: BLE001
                        log.debug("Failed waiting ffmpeg subprocess: %s", wait_exc)

        cmd = [whisper_bin, str(target_audio), "--output_format", "srt", "--output_dir", str(td_path)]
        req_lang = (req.language or "").strip().lower()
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

        req_model = (req.model or "").strip()
        if req_model and re.fullmatch(r"[A-Za-z0-9._-]{1,32}", req_model):
            cmd.extend(["--model", req_model])
        if (req.hotwords or "").strip():
            cmd.extend(["--initial_prompt", req.hotwords.strip()[:180]])

        proc: asyncio.subprocess.Process | None = None
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await asyncio.wait_for(proc.communicate(), timeout=600.0)
            if proc.returncode != 0:
                raise RuntimeError(f"whisper_exit_{proc.returncode}")
            srt_file = td_path / f"{target_audio.stem}.srt"
            if not srt_file.exists():
                cands = list(td_path.glob("*.srt"))
                srt_file = cands[0] if cands else srt_file
            if not srt_file.exists():
                raise RuntimeError("srt_missing")
            raw_srt = srt_file.read_text(encoding="utf-8", errors="replace")
            segs = parse_subtitle_text(raw_srt)
            if not segs:
                raise RuntimeError("srt_empty")
            for seg in segs:
                seg["source"] = "whisper"
        except Exception as exc:  # noqa: BLE001
            raise AppError(
                "ERR_MEDIA_WHISPER_FAILED",
                status_code=500,
                params={"error_type": type(exc).__name__},
            ) from exc
        finally:
            if proc is not None and proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    log.debug("Whisper auto-transcribe subprocess already exited")
                try:
                    await proc.wait()
                except Exception as wait_exc:  # noqa: BLE001
                    log.debug("Failed waiting whisper subprocess: %s", wait_exc)

    duration_sec = max(float(row.get("duration_sec") or 0), max((float(s.get("end") or 0) for s in segs), default=0.0))
    db.exec(
        "UPDATE media_lessons SET transcript_json=?, duration_sec=?, updated=? WHERE id=?",
        (json.dumps(segs, ensure_ascii=False), duration_sec, db.now(), lesson_id),
    )
    updated_lesson = _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,)))
    return {
        "ok": True,
        "engine": "local_whisper",
        "cues_count": len(segs),
        "transcript": segs,
        "lesson": updated_lesson,
    }


@router.post("/lessons/{lesson_id}/subtitle")
async def attach_lesson_subtitle(
    lesson_id: str,
    transcript_text: str = Form(""),
    merge: bool = Form(False),
    subtitle_file: UploadFile | None = File(default=None),
) -> dict[str, Any]:
    """为已有课程补传或替换 .srt/.vtt 字幕文件或带时间戳讲稿，无需重新上传大体积音视频。"""
    row = db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,))
    if not row:
        raise AppError("ERR_MEDIA_LESSON_NOT_FOUND", status_code=404, params={"lesson_id": lesson_id})
    sub_raw = (transcript_text or "").strip()
    try:
        if subtitle_file and subtitle_file.filename:
            raw_bytes = await subtitle_file.read(5 * 1024 * 1024 + 1)
            if len(raw_bytes) > 5 * 1024 * 1024:
                raise AppError("ERR_MEDIA_SUBTITLE_TOO_LARGE", status_code=413, params={"max_mb": 5})
            try:
                sub_raw = raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                sub_raw = raw_bytes.decode("gb18030", errors="replace")
    finally:
        if subtitle_file is not None:
            try:
                await subtitle_file.close()
            except Exception as exc:  # noqa: BLE001
                log.debug("Failed to close subtitle_file handle: %s", exc)

    new_segs = parse_subtitle_text(sub_raw)
    if not new_segs:
        raise AppError("ERR_MEDIA_TRANSCRIPT_EMPTY", status_code=400)

    if merge:
        prev = _hydrate_lesson(row).get("transcript") or []
        segs = sorted([*prev, *new_segs], key=lambda s: float(s.get("start") or 0.0))
    else:
        segs = new_segs

    duration_sec = max(float(row.get("duration_sec") or 0), max((float(s.get("end") or 0) for s in segs), default=0.0))
    db.exec(
        "UPDATE media_lessons SET transcript_json=?, duration_sec=?, updated=? WHERE id=?",
        (json.dumps(segs, ensure_ascii=False), duration_sec, db.now(), lesson_id),
    )
    updated_lesson = _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,)))
    return {"ok": True, "cues_count": len(segs), "lesson": updated_lesson}


class LessonMetaPatchIn(BaseModel):
    title: str | None = None
    tags: list[str] | None = None
    playback_sec: float | None = None
    completed_chapters: list[int] | None = None


@router.patch("/lessons/{lesson_id}/meta")
async def patch_lesson_meta(lesson_id: str, body: LessonMetaPatchIn) -> dict[str, Any]:
    """更新网课知识 #Tag 绑定、播放进度与章节完成状态，并按双轨掌握度规则记录被动学习信号（严格封顶 <= 0.72）。"""
    row = db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,))
    lesson = _hydrate_lesson(row)
    if not lesson:
        raise AppError("ERR_MEDIA_LESSON_NOT_FOUND", status_code=404, params={"lesson_id": lesson_id})

    fields: dict[str, Any] = {"updated": db.now()}
    prev_done = set(lesson.get("completed_chapters") or [])
    next_tags = list(lesson.get("tags") or [])
    tags_changed = False
    progress_advanced = False

    if body.title is not None and body.title.strip():
        fields["title"] = body.title.strip()[:100]
    if body.tags is not None:
        next_tags = _clean_lesson_tags(body.tags)
        fields["tags_json"] = json.dumps(next_tags, ensure_ascii=False)
        tags_changed = True
    if body.playback_sec is not None:
        psec = max(0.0, float(body.playback_sec))
        fields["playback_sec"] = round(psec, 2)
        if psec > float(lesson.get("playback_sec") or 0) + 30.0:
            progress_advanced = True
    if body.completed_chapters is not None:
        clean_done = sorted({int(i) for i in body.completed_chapters if isinstance(i, int) and i >= 0})
        fields["completed_chapters_json"] = json.dumps(clean_done, ensure_ascii=False)
        if set(clean_done) - prev_done:
            progress_advanced = True

    db.update("media_lessons", "id", lesson_id, fields)

    linked_concepts: list[dict[str, Any]] = []
    if tags_changed and next_tags:
        linked_concepts = await _ensure_lesson_tag_concepts(next_tags)
    elif progress_advanced and next_tags:
        linked_concepts = await _ensure_lesson_tag_concepts(next_tags)

    if progress_advanced and linked_concepts:
        from ..graph import graph as g
        for c in linked_concepts[:6]:
            try:
                g.record_concept_event(
                    c["id"],
                    "touched",
                    payload={"source": "media_chapter_progress", "lesson_id": lesson_id},
                )
            except Exception as exc:  # noqa: BLE001
                log.debug("Failed recording media passive progress for %s: %s", c.get("id"), exc)

    if tags_changed or progress_advanced:
        try:
            from ..learn import planner
            planner.invalidate_today_plan()
        except Exception as exc:  # noqa: BLE001
            log.debug("Failed invalidating daily plan after media meta patch: %s", exc)

    updated_lesson = _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,)))
    return {"ok": True, "lesson": updated_lesson}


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
    lesson_id: str = ""
    concept_tags: list[str] = Field(default_factory=list)


@router.post("/feynman-evaluate")
async def evaluate_feynman_oral_recall(body: FeynmanEvaluateIn) -> dict[str, Any]:
    return await media_lessons.evaluate_feynman_oral_recall(body, llm_for_fn=llm_for)
