"""P2 音视频网课学习工作台 + 语音识别 (ASR) + 费曼口语复述校验 API。

设计原则（原创实现，参考 CoursePilot MIT 产品思路）：
- 本地视频/音频上传（.mp4/.webm/.mp3/.m4a/.wav）+ HTTP Range 流式播放（拖动/跳转毫秒响应）；
- 完整支持 .srt / .vtt 字幕解析与纯文本时间戳解析；检测本机 yt-dlp/ffmpeg/whisper，缺失时诚实提示不假装；
- 一键生成章节概览、带 [mm:ss] 跳转徽章的结构化笔记、Mermaid 脑图，练习题自动送入 P1-3 待确认草稿箱；
- 课内问答严格基于字幕与课件帧摘录，返回可点击 [mm:ss] 回跳引用；
- ASR 仅走本机识别或用户自带 BYOK 接口，绝不发送给第三方未知服务，日志严格脱敏。
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from .. import config, db
from ..providers.registry import llm_for
from ..vault import store as vstore

router = APIRouter(prefix="/api/media", tags=["media"])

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


def _ensure_media_tables() -> None:
    db.exec(
        """CREATE TABLE IF NOT EXISTS media_lessons (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            source_type TEXT NOT NULL DEFAULT 'local_video',
            media_filename TEXT DEFAULT '',
            mime_type TEXT DEFAULT '',
            source_url TEXT DEFAULT '',
            duration_sec REAL DEFAULT 0,
            transcript_json TEXT DEFAULT '[]',
            chapters_json TEXT DEFAULT '[]',
            notes_markdown TEXT DEFAULT '',
            notes_path TEXT DEFAULT '',
            mindmap_mermaid TEXT DEFAULT '',
            slides_json TEXT DEFAULT '[]',
            created TEXT NOT NULL,
            updated TEXT NOT NULL
        )"""
    )


def _fmt_ts(sec: float) -> str:
    s = max(0, int(round(float(sec or 0))))
    h, rem = divmod(s, 3600)
    m, ss = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{ss:02d}" if h else f"{m:02d}:{ss:02d}"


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
    return {
        "id": row["id"],
        "title": row["title"],
        "source_type": row["source_type"],
        "media_filename": row.get("media_filename") or "",
        "has_media_file": bool(row.get("media_filename") and (_media_dir() / row["media_filename"]).exists()),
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


@router.get("/capabilities")
def media_capabilities() -> dict[str, Any]:
    """诚实检测当前电脑端音视频与本地语音识别工具可用性。"""
    has_ffmpeg = bool(shutil.which("ffmpeg"))
    has_ytdlp = bool(shutil.which("yt-dlp"))
    has_whisper = bool(shutil.which("whisper") or shutil.which("faster-whisper") or shutil.which("sensevoice"))
    return {
        "ffmpeg": has_ffmpeg,
        "yt_dlp": has_ytdlp,
        "local_asr": has_whisper,
        "local_upload_ready": True,
        "subtitle_formats": [".srt", ".vtt", "纯文本/时间戳讲稿"],
        "media_formats": sorted(ALLOWED_MEDIA_EXTS),
        "note": (
            "本机已就绪本地视频/音频播放、字幕解析、课件截帧与 AI 总结；"
            + ("yt-dlp 可用。" if has_ytdlp else "未检测到 yt-dlp，网页链接将采用在线链接 + 字幕/笔记模式（可直接上传本地视频或 .srt/.vtt 字幕）。")
        ),
    }


@router.get("/lessons")
def list_lessons() -> list[dict[str, Any]]:
    _ensure_media_tables()
    rows = db.q("SELECT * FROM media_lessons ORDER BY updated DESC LIMIT 80")
    return [_hydrate_lesson(r) for r in rows if r]


@router.get("/lessons/{lesson_id}")
def get_lesson(lesson_id: str) -> dict[str, Any]:
    _ensure_media_tables()
    row = db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,))
    if not row:
        raise HTTPException(404, "未找到该音视频课程")
    return _hydrate_lesson(row)


@router.delete("/lessons/{lesson_id}")
def delete_lesson(lesson_id: str) -> dict[str, Any]:
    _ensure_media_tables()
    row = db.q1("SELECT media_filename FROM media_lessons WHERE id=?", (lesson_id,))
    if row and row.get("media_filename"):
        fp = _media_dir() / row["media_filename"]
        try:
            if fp.exists():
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
    _ensure_media_tables()
    lid = f"ml_{db.new_id()[:10]}"
    now = db.now()
    saved_filename = ""
    mime_type = ""
    source_type = "transcript_only"
    notice = ""

    if media_file and media_file.filename:
        ext = Path(media_file.filename).suffix.lower()
        if ext not in ALLOWED_MEDIA_EXTS:
            raise HTTPException(400, f"不支持的音视频格式 {ext}，支持 {', '.join(sorted(ALLOWED_MEDIA_EXTS))}")
        saved_filename = f"{lid}{ext}"
        dst = _media_dir() / saved_filename
        max_media_bytes = 512 * 1024 * 1024  # 512MB 流式写入上限，防止大文件 OOM
        written = 0
        try:
            with dst.open("wb") as fp:
                while True:
                    chunk = await media_file.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > max_media_bytes:
                        raise HTTPException(413, "音视频文件超过 512MB 上限")
                    fp.write(chunk)
        except HTTPException:
            dst.unlink(missing_ok=True)
            raise
        mime_type = MIME_MAP.get(ext, "application/octet-stream")
        source_type = "local_audio" if ext in (".mp3", ".m4a", ".wav", ".ogg") else "local_video"
        if not title.strip():
            title = Path(media_file.filename).stem

    sub_raw = (transcript_text or "").strip()
    if subtitle_file and subtitle_file.filename:
        raw_bytes = await subtitle_file.read(5 * 1024 * 1024 + 1)
        if len(raw_bytes) > 5 * 1024 * 1024:
            raise HTTPException(413, "字幕文件超过 5MB 上限")
        try:
            sub_raw = raw_bytes.decode("utf-8-sig")
        except Exception:  # noqa: BLE001
            sub_raw = raw_bytes.decode("gb18030", errors="replace")
        if not title.strip():
            title = Path(subtitle_file.filename).stem

    if not saved_filename and source_url.strip():
        source_type = "url"
        notice = "当前版本暂不支持自动抓取网页视频流，已为你建立该链接的讲稿/字幕与时间轴笔记学习空间（可导入本地视频或 .srt/.vtt 字幕）。"

    segments = parse_subtitle_text(sub_raw)
    duration_sec = max((float(s.get("end") or 0) for s in segments), default=0.0)
    final_title = (title or source_url or "未命名网课").strip()[:100]

    db.insert(
        "media_lessons",
        {
            "id": lid,
            "title": final_title,
            "source_type": source_type,
            "media_filename": saved_filename,
            "mime_type": mime_type,
            "source_url": source_url.strip()[:400],
            "duration_sec": duration_sec,
            "transcript_json": json.dumps(segments, ensure_ascii=False),
            "chapters_json": "[]",
            "notes_markdown": f"# {final_title}\n\n",
            "notes_path": "",
            "mindmap_mermaid": "",
            "slides_json": "[]",
            "created": now,
            "updated": now,
        },
        replace=True,
    )
    lesson = _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (lid,)))
    return {"ok": True, "lesson": lesson, "notice": notice}


@router.get("/stream/{lesson_id}")
def stream_media_file(lesson_id: str, range: str | None = Header(default=None)):
    """支持 HTTP 206 Range 断点拖动播放本地视频/音频。"""
    _ensure_media_tables()
    row = db.q1("SELECT media_filename, mime_type FROM media_lessons WHERE id=?", (lesson_id,))
    if not row or not row.get("media_filename"):
        raise HTTPException(404, "该课程没有本地音视频文件")
    fp = _media_dir() / row["media_filename"]
    if not fp.exists():
        raise HTTPException(404, "本地音视频文件已被移除")
    file_size = fp.stat().st_size
    media_type = row.get("mime_type") or "application/octet-stream"

    if not range:
        return FileResponse(fp, media_type=media_type, headers={"Accept-Ranges": "bytes"})

    m = re.match(r"bytes=(\d+)-(\d*)", range.strip())
    if not m:
        return FileResponse(fp, media_type=media_type, headers={"Accept-Ranges": "bytes"})
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else min(file_size - 1, start + 2 * 1024 * 1024)
    end = min(end, file_size - 1)
    if start >= file_size or start > end:
        raise HTTPException(416, "Range Not Satisfiable")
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
    save_to_vault: bool = True
    push_draft_quizzes: bool = True


@router.post("/lessons/{lesson_id}/generate")
async def generate_lesson_materials(lesson_id: str, body: GenerateStudyPackIn | None = None) -> dict[str, Any]:
    """一键生成章节概览、带 [mm:ss] 跳转徽章的结构化笔记、Mermaid 脑图，并将练习题送入待确认草稿箱。"""
    from .learn import _create_study_draft

    _ensure_media_tables()
    row = db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,))
    lesson = _hydrate_lesson(row)
    if not lesson:
        raise HTTPException(404, "课程不存在")

    segs = lesson.get("transcript") or []
    transcript_excerpt = "\n".join(f"[{s.get('ts', _fmt_ts(s.get('start', 0)))}] {s.get('text', '')}" for s in segs[:120])
    if not transcript_excerpt.strip():
        transcript_excerpt = f"课程标题：{lesson['title']}（暂无字幕，按主题框架生成预习结构）"

    prompt = (
        f"请基于以下网课字幕/讲稿，为《{lesson['title']}》生成学习资料。\n"
        "严格要求：\n"
        "1. 章节和笔记要点必须带上字幕里的 [mm:ss] 时间戳标记以便点击回跳；\n"
        "2. Mermaid 脑图使用 graph TD，每个节点文字都用双引号包裹避免解析报错，例如 A[\"核心主题\"] --> B[\"分支要点\"]；\n"
        "3. 生成 2 道检验练习题（如果材料未给明确标准答案则 answer 留空字符串，绝不编造）；\n"
        "4. 不要使用 Emoji 表情。\n"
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
            mm_lines.append(f'  ROOT --> C0["00:00 核心框架"]')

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

    if body is None or body.save_to_vault:
        try:
            saved_n = vstore.create_note(
                title=f"网课笔记 - {lesson['title']}",
                body=f"{notes_md}\n\n## 知识脑图\n\n```mermaid\n{mindmap}\n```\n",
                folder="网课学习",
            )
            notes_path = saved_n["path"]
        except Exception:  # noqa: BLE001
            pass

    drafts_added = 0
    if body is None or body.push_draft_quizzes:
        for qz in (parsed.get("quizzes") or [])[:4]:
            if isinstance(qz, dict) and str(qz.get("stem") or "").strip():
                _create_study_draft(
                    kind="question",
                    title=str(qz["stem"]).strip()[:64],
                    payload={
                        "stem": str(qz["stem"]).strip(),
                        "answer": str(qz.get("answer") or "").strip(),
                        "explanation": str(qz.get("explanation") or "").strip(),
                        "qtype": "short",
                    },
                    source_type="media",
                    source_ref=lesson_id,
                )
                drafts_added += 1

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
    return {"ok": True, "lesson": updated_lesson, "drafts_added": drafts_added}


class LessonAskIn(BaseModel):
    question: str
    current_sec: float = 0.0


@router.post("/lessons/{lesson_id}/ask")
async def ask_lesson_question(lesson_id: str, body: LessonAskIn) -> dict[str, Any]:
    """基于本课字幕与课件的课内问答，返回带可点击 [mm:ss] 时间戳的回答与引用片段。"""
    _ensure_media_tables()
    lesson = _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (lesson_id,)))
    if not lesson:
        raise HTTPException(404, "课程不存在")
    q = (body.question or "").strip()
    if not q:
        raise HTTPException(400, "请输入要询问的问题")

    segs = lesson.get("transcript") or []
    # 轻量关键词 + 邻近播放时间打分挑出最相关片段
    terms = [t.lower() for t in re.findall(r"[\u4e00-\u9fa5]{2,}|[A-Za-z0-9_]{2,}", q)]
    scored = []
    for s in segs:
        txt = str(s.get("text") or "")
        low = txt.lower()
        hit = sum(2 for tm in terms if tm in low)
        dist_bonus = 1.0 if abs(float(s.get("start") or 0) - float(body.current_sec or 0)) <= 45 else 0.0
        scored.append((hit + dist_bonus, s))
    scored.sort(key=lambda x: -x[0])
    top_segs = [x[1] for x in scored[:6]] if scored else []
    citations = [
        {"sec": float(s.get("start") or 0), "ts": s.get("ts") or _fmt_ts(s.get("start") or 0), "excerpt": str(s.get("text") or "")[:90]}
        for s in top_segs[:4]
    ]

    from ..harness import assembler, expression

    context_txt = "\n".join(f"[{c['ts']}] {c['excerpt']}" for c in citations) or f"当前播放位置 [{_fmt_ts(body.current_sec)}]"
    assembled = assembler.build_scenario_prompt(
        "media_qa",
        task_payload=(
            f"课程：《{lesson['title']}》\n"
            f"学生提问：{q}\n"
            "请简洁自然地解答，提到课程内容时保留 [mm:ss] 时间戳标记方便跳转。"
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
        if citations:
            lines = [f"围绕你的问题 {q}，课程里最相关的讲解片段如下："]
            for c in citations:
                lines.append(f"- [{c['ts']}] {c['excerpt']}")
            lines.append("\n点击上方任意时间戳即可直接跳回播放器对应位置复听。")
            answer = "\n".join(lines)
        else:
            answer = f"当前课程在 [{_fmt_ts(body.current_sec)}] 附近暂无匹配字幕，建议导入 .srt/.vtt 字幕或在播放时按 N 键记录时间戳笔记。"

    return {"ok": True, "answer": answer, "citations": citations}


class LessonNoteIn(BaseModel):
    timestamp_sec: float = 0.0
    text: str


@router.post("/lessons/{lesson_id}/note")
def append_lesson_timestamp_note(lesson_id: str, body: LessonNoteIn) -> dict[str, Any]:
    _ensure_media_tables()
    row = db.q1("SELECT notes_markdown FROM media_lessons WHERE id=?", (lesson_id,))
    if not row:
        raise HTTPException(404, "课程不存在")
    ts = _fmt_ts(body.timestamp_sec)
    line = f"- [{ts}] {body.text.strip()}"
    cur = (row.get("notes_markdown") or "").rstrip()
    nxt = f"{cur}\n{line}\n"
    db.exec("UPDATE media_lessons SET notes_markdown=?, updated=? WHERE id=?", (nxt, db.now(), lesson_id))
    return {"ok": True, "ts": ts, "notes_markdown": nxt}


class SlideCaptureIn(BaseModel):
    timestamp_sec: float = 0.0
    caption: str = ""
    image_data_url: str = ""


@router.post("/lessons/{lesson_id}/slide")
def capture_lesson_slide(lesson_id: str, body: SlideCaptureIn) -> dict[str, Any]:
    """保存播放器当前帧截图作为课件摘录（附时间戳），供复盘点击回跳。"""
    _ensure_media_tables()
    row = db.q1("SELECT slides_json FROM media_lessons WHERE id=?", (lesson_id,))
    if not row:
        raise HTTPException(404, "课程不存在")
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
@router.post("/asr")
async def transcribe_audio(
    audio: UploadFile = File(...),
    hotwords: str = Form(""),
    language: str = Form(""),
) -> dict[str, Any]:
    """本地 ASR 桥接（检测本机 whisper CLI）；支持显式传入语种或 auto 自动检测，绝不上传第三方未知服务器。"""
    raw = await audio.read()
    if not raw:
        raise HTTPException(400, "未收到音频数据")
    whisper_bin = shutil.which("whisper")
    if whisper_bin:
        with tempfile.TemporaryDirectory() as td:
            in_path = Path(td) / (Path(audio.filename or "clip.webm").name)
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
            try:
                subprocess.run(cmd, check=True, timeout=60, capture_output=True)
                txt_file = in_path.with_suffix(".txt")
                text = txt_file.read_text(encoding="utf-8", errors="replace").strip() if txt_file.exists() else ""
                return {"ok": True, "engine": "local_whisper", "text": text}
            except Exception as e:  # noqa: BLE001
                return {
                    "ok": False,
                    "engine": "local_whisper",
                    "text": "",
                    "detail": f"本机 Whisper 转写失败，请改用浏览器实时语音听写或手动输入（{type(e).__name__}）",
                }
    return {
        "ok": False,
        "engine": "none",
        "text": "",
        "detail": "本机未检测到 Whisper/SenseVoice 命令行引擎。建议优先使用输入框旁的实时语音听写（Web Speech API），或在电脑端安装 whisper 后启用离线语音转写。",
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
        raise HTTPException(400, "请先口述或输入你的复述内容")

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
