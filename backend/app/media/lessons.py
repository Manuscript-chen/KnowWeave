"""网课伴学领域编排深模块（字幕解析、知识标签概念绑定、随堂学习包草稿生成、课内多模态问答与费曼口语评测）。"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable

from .. import db
from ..errors import AppError
from ..learn import drafts as draft_store
from ..providers.registry import llm_for
from . import companion as media_companion

log = logging.getLogger("kw.media.lessons")
_hydrate_lesson = media_companion.hydrate_lesson

_fmt_ts = media_companion.format_ts
SAMPLE_LESSON_TITLE = "示例微课 · 傅里叶变换与频域直觉"


def _build_deterministic_lesson_pack(title: str, segments: list[dict[str, Any]]) -> dict[str, Any]:
    """零 LLM 确定性构建带 [mm:ss] 时间戳的章节、结构化随堂笔记与 Mermaid 脑图。"""
    if title == SAMPLE_LESSON_TITLE and segments:
        chapters = [
            {
                "start": float(segments[0].get("start") or 0),
                "ts": str(segments[0].get("ts") or "00:00"),
                "title": "周期信号的频域拆解",
                "summary": "任意周期信号都可表示为不同频率正弦基波与谐波的线性叠加。",
            },
            {
                "start": float(segments[1].get("start") or 45) if len(segments) > 1 else 45.0,
                "ts": str(segments[1].get("ts") or "00:45") if len(segments) > 1 else "00:45",
                "title": "时域卷积与频域相乘",
                "summary": "LTI 系统的时域卷积运算在频域等价于频谱直接相乘，大幅简化滤波器分析。",
            },
            {
                "start": float(segments[2].get("start") or 90) if len(segments) > 2 else 90.0,
                "ts": str(segments[2].get("ts") or "01:30") if len(segments) > 2 else "01:30",
                "title": "奈奎斯特采样与频谱混叠",
                "summary": "采样率必须大于信号最高频率的 2 倍（fs > 2 fmax），否则高频分量会折叠进低频。",
            },
            {
                "start": float(segments[3].get("start") or 135) if len(segments) > 3 else 135.0,
                "ts": str(segments[3].get("ts") or "02:15") if len(segments) > 3 else "02:15",
                "title": "嵌入式 DSP 中的 FFT 加速",
                "summary": "利用蝶形分治结构把 DFT 复杂度从 O(N^2) 降至 O(N log N)，满足实时频谱计算。",
            },
        ]
        notes_md = (
            f"# {title}\n\n"
            "## [00:00] 1. 周期信号的正弦叠加直觉\n"
            "- 傅里叶分析把复杂波形投影到正交三角函数基上，每个频率分量的系数对应幅值与相位。\n\n"
            "## [00:45] 2. 时域卷积 ⇄ 频域相乘\n"
            "- 对线性时不变（LTI）系统，输入与单位冲激响应的卷积在频域变成逐频点乘积，是设计低通/带通滤波器的核心工具。\n\n"
            "## [01:30] 3. 采样定理与混叠边界\n"
            "- 满足 $f_s > 2 f_{\\max}$ 时才能无失真重建原信号；工程上采样前需先加模拟抗混叠低通滤波器。\n\n"
            "## [02:15] 4. 嵌入式 FFT 实时实现\n"
            "- 基-2 蝶形算法把计算量从 $O(N^2)$ 压到 $O(N\\log N)$，常见于 MCU 音频频谱、振动故障诊断与电机谐波监测。\n"
        )
        mindmap = (
            "graph TD\n"
            '  ROOT["傅里叶变换与频域直觉"]\n'
            '  ROOT --> C0["00:00 正弦基叠加"]\n'
            '  ROOT --> C1["00:45 时域卷积 ⇄ 频域相乘"]\n'
            '  ROOT --> C2["01:30 采样定理 fs > 2fmax"]\n'
            '  ROOT --> C3["02:15 嵌入式 FFT O(N log N)"]'
        )
        return {
            "chapters": chapters,
            "notes_markdown": notes_md,
            "mindmap_mermaid": mindmap,
            "tags": ["信号与系统/傅里叶变换", "嵌入式DSP/FFT"],
        }
    return {"chapters": [], "notes_markdown": "", "mindmap_mermaid": "", "tags": []}


def ensure_sample_lesson_enriched(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """确保内置示例微课始终具备完整章节、时间戳笔记与脑图，避免在离线/无 LLM 环境下呈现空白壳。"""
    if not row:
        return None
    if str(row.get("title") or "").strip() != SAMPLE_LESSON_TITLE:
        return _hydrate_lesson(row)
    try:
        cur_chapters = json.loads(row.get("chapters_json") or "[]")
    except Exception:  # noqa: BLE001
        cur_chapters = []
    cur_mindmap = str(row.get("mindmap_mermaid") or "").strip()
    if cur_chapters and cur_mindmap:
        return _hydrate_lesson(row)
    try:
        segs = json.loads(row.get("transcript_json") or "[]")
    except Exception:  # noqa: BLE001
        segs = []
    pack = _build_deterministic_lesson_pack(SAMPLE_LESSON_TITLE, segs)
    if not pack["chapters"]:
        return _hydrate_lesson(row)
    try:
        cur_tags = json.loads(row.get("tags_json") or "[]")
    except Exception:  # noqa: BLE001
        cur_tags = []
    merged_tags = _clean_lesson_tags([*(cur_tags or []), *pack["tags"]])
    notes_md = str(row.get("notes_markdown") or "").strip()
    if not notes_md or notes_md == f"# {SAMPLE_LESSON_TITLE}":
        notes_md = pack["notes_markdown"]
    db.update(
        "media_lessons",
        "id",
        row["id"],
        {
            "chapters_json": json.dumps(pack["chapters"], ensure_ascii=False),
            "notes_markdown": notes_md,
            "mindmap_mermaid": pack["mindmap_mermaid"],
            "tags_json": json.dumps(merged_tags, ensure_ascii=False),
            "updated": db.now(),
        },
    )
    return _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (row["id"],)))


def dedupe_empty_sample_lessons() -> int:
    """幂等清理历史重复点击产生的空白示例微课副本（若用户已全部删除则绝不重新生成）。"""
    rows = db.q(
        "SELECT * FROM media_lessons WHERE title=? AND source_type='transcript_only' "
        "AND COALESCE(media_filename,'')='' ORDER BY updated DESC, rowid DESC",
        (SAMPLE_LESSON_TITLE,),
    )
    if not rows:
        return 0
    removed = 0
    if len(rows) > 1:
        def _has_user_work(r: dict[str, Any]) -> bool:
            try:
                if json.loads(r.get("qa_history_json") or "[]"):
                    return True
                if json.loads(r.get("slides_json") or "[]"):
                    return True
            except Exception:  # noqa: BLE001
                log.debug("Failed to inspect sample lesson user work for %s", r.get("id"), exc_info=True)
            return bool(str(r.get("notes_path") or "").strip())

        keep = next((r for r in rows if _has_user_work(r)), rows[0])
        for r in rows:
            if r["id"] == keep["id"]:
                continue
            if not _has_user_work(r):
                db.exec("DELETE FROM media_lessons WHERE id=?", (r["id"],))
                removed += 1
        ensure_sample_lesson_enriched(keep)
    else:
        ensure_sample_lesson_enriched(rows[0])
    return removed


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


def _clean_lesson_tags(raw_tags: Any) -> list[str]:
    """规范化课程关联的知识 #Tag 列表（去重、去前导 #、跳过元标签）。"""
    from ..graph import auto_link

    items: list[str] = []
    if isinstance(raw_tags, str):
        items = [x.strip() for x in re.split(r"[,，;\n\s]+", raw_tags) if x.strip()]
    elif isinstance(raw_tags, (list, tuple, set)):
        items = [str(x or "").strip() for x in raw_tags if str(x or "").strip()]
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        clean = raw.lstrip("#").strip()[:60]
        if not clean or auto_link.is_meta_tag(clean):
            continue
        low = clean.casefold()
        if low in seen:
            continue
        seen.add(low)
        out.append(clean)
    return out[:12]


def _infer_default_lesson_tags(title: str) -> list[str]:
    """当课程尚未显式绑定 #Tag 时，从标题提炼一个干净的知识标签供随堂笔记接入知识网。"""
    clean = str(title or "").strip()
    clean = re.sub(r"^(?:示例微课\s*[·:：\-]\s*|网课笔记\s*[-·:：]\s*|公开课\s*[·:：\-]\s*)", "", clean).strip()
    if len(clean) > 32:
        clean = re.split(r"[·:：|\-—/]+", clean)[0].strip()[:32]
    return _clean_lesson_tags([clean]) if clean else []


def _derive_lesson_subject(title: str, tags: list[str] | None = None) -> str:
    """规范推导网课随堂笔记学科：优先层级标签学科 → 标题/标签学科归一化 → 完整干净课程名（不做无故截断）。"""
    from ..graph import subjects as _subjects

    clean_title = str(title or "").strip()
    clean_tags = [str(t or "").strip().lstrip("#") for t in (tags or []) if str(t or "").strip()]
    # 1) 优先从 #学科/知识点 标签前缀提取学科
    for tg in clean_tags:
        if "/" in tg:
            prefix = tg.split("/", 1)[0].strip()
            norm = _subjects.normalize_subject_label(prefix) or _subjects.infer_subject_from_text(prefix)
            if norm:
                return norm
            if prefix and not _subjects.is_generic_subject(prefix):
                return prefix
    # 2) 用统一学科归一化从标题与单段标签推断标准学科
    norm_title = _subjects.normalize_subject("", concept_name=clean_title)
    if norm_title:
        return norm_title
    for tg in clean_tags:
        norm_tg = _subjects.infer_subject_from_text(tg) or _subjects.normalize_subject_label(tg)
        if norm_tg:
            return norm_tg
    # 3) 兜底保留完整干净课程名（不再硬截 40 字）
    stripped = re.sub(r"^(?:示例微课\s*[·:：\-]\s*|网课笔记\s*[-·:：]\s*|公开课\s*[·:：\-]\s*)", "", clean_title).strip()
    return stripped or clean_title or "网课学习"


async def _ensure_lesson_tag_concepts(tags: list[str]) -> list[dict[str, Any]]:
    """为课程绑定的知识 #Tag 确保对应概念节点存在（不覆写已有状态与掌握度）。"""
    from ..graph import auto_link
    from ..graph import graph as g

    concepts: list[dict[str, Any]] = []
    for raw_tg in _clean_lesson_tags(tags):
        spec = auto_link.parse_knowledge_tag(raw_tg)
        if not spec:
            continue
        subj = spec["subject"]
        existing = g.find_concept(spec["name"], subj) or g.find_concept(spec["name"])
        if existing:
            concepts.append(existing)
        else:
            c = await g.upsert_concept(
                spec["name"],
                subject=subj,
                summary=f"网课知识标签 #{spec['raw']}",
                status="learning",
                source_origin="media",
            )
            concepts.append(c)
    return concepts



def _insert_media_lesson(
    *,
    lid: str,
    title: str,
    source_type: str,
    segments: list[dict[str, Any]],
    media_filename: str = "",
    mime_type: str = "",
    source_url: str = "",
    tags: list[str] | None = None,
    now: str | None = None,
) -> dict[str, Any] | None:
    ts_now = now or db.now()
    duration_sec = max((float(s.get("end") or 0) for s in segments), default=0.0)
    clean_tags = _clean_lesson_tags(tags or [])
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
            "qa_history_json": "[]",
            "tags_json": json.dumps(clean_tags, ensure_ascii=False),
            "playback_sec": 0.0,
            "completed_chapters_json": "[]",
            "created": ts_now,
            "updated": ts_now,
        },
        replace=True,
    )
    return _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (lid,)))


async def generate_lesson_materials(lesson_id: str, *, stage_note_draft: bool = True, push_draft_quizzes: bool = True, llm_for_fn: Callable[[str], Any] = llm_for) -> dict[str, Any]:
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
        parsed = await llm_for_fn("summarize").json(prompt, default=None, purpose="media_study_pack")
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
    want_note_draft = bool(stage_note_draft)
    want_quiz_drafts = bool(push_draft_quizzes)

    note_draft: dict[str, Any] | None = None
    lesson_title = str(lesson.get("title") or "").strip()
    lesson_tags = _clean_lesson_tags(lesson.get("tags") or []) or _infer_default_lesson_tags(lesson_title)
    derived_subject = _derive_lesson_subject(lesson_title, lesson_tags)
    question_drafts: list[dict[str, Any]] = []
    with db.tx():
        if want_note_draft:
            note_body = notes_md
            if mindmap.strip():
                note_body = f"{notes_md.rstrip()}\n\n## 知识脑图\n\n```mermaid\n{mindmap.strip()}\n```\n"
            note_title = f"网课笔记 - {lesson_title}"
            note_draft = draft_store.create_draft(
                kind="note",
                title=note_title,
                payload={
                    "title": note_title,
                    "body": note_body,
                    "folder": "网课学习",
                    "subject": derived_subject,
                    "lesson_title": lesson_title,
                    "tags": lesson_tags,
                    "style": "style:deep_logic",
                    "style_id": "deep_logic",
                    "lesson_id": lesson_id,
                    "source": "media_course",
                },
                source_type="media_note",
                source_ref=f"media:{lesson_id}",
            )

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
                            "lesson_title": lesson_title,
                            "subject": derived_subject,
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


async def ask_lesson_question(lesson_id: str, body: Any, *, llm_for_fn: Callable[[str], Any] = llm_for) -> dict[str, Any]:
    """基于播放进度 [mm:ss] 前后讲稿窗 + 课件视觉截帧的课内问答 / 卡点提问（受控模板 T1 · media_qa，问答自动持久化）。"""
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

    # 携带卡点前后截取的课件画面摘录标题与多模态原图（支持显式指定 slide_id 优先）
    all_slides = [sl for sl in (lesson.get("slides") or []) if isinstance(sl, dict)]
    nearby_slides: list[dict[str, Any]] = []
    seen_slide_ids: set[str] = set()
    req_slide_id = (body.slide_id or "").strip()
    if req_slide_id:
        for sl in all_slides:
            if str(sl.get("id") or "") == req_slide_id:
                nearby_slides.append(sl)
                seen_slide_ids.add(req_slide_id)
                break
    for sl in all_slides:
        sid_s = str(sl.get("id") or "")
        if sid_s and sid_s in seen_slide_ids:
            continue
        if abs(float(sl.get("sec") or 0) - anchor_sec) <= ctx_window["window_sec"]:
            nearby_slides.append(sl)
            if sid_s:
                seen_slide_ids.add(sid_s)
        if len(nearby_slides) >= 3:
            break

    slide_images: list[str] = []
    if body.include_slide_images:
        for sl in nearby_slides:
            img_url = str(sl.get("image_data_url") or "").strip()
            if img_url.startswith("data:image/"):
                slide_images.append(img_url)
            if len(slide_images) >= 2:
                break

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
    if slide_images:
        evidence_lines.append(f"[多模态视觉附件] 本轮已附带 {len(slide_images)} 张课件/板书截图，请直接识别画面中的公式、图示与关键推导。")
    if not window_segs and not extra_matched_segs and not nearby_slides:
        evidence_lines.append(f"当前课程在 [{anchor_ts}] 附近暂无已导入字幕。")
    context_txt = "\n".join(evidence_lines)

    assembled = assembler.build_scenario_prompt(
        "media_qa",
        task_payload=(
            f"课程：《{lesson['title']}》\n"
            f"播放进度锚点：[{anchor_ts}]（{'卡点精讲模式' if body.stuck_point else '课内问答模式'}）\n"
            f"学生提问：{q}\n"
            "请围绕锚点前后的讲稿片段做针对性拆解：先点明前置铺垫与核心因果，再讲清当前卡点，最后衔接后文应用；若附带课件板书截图，请结合图中的公式与图示一并讲解；提到课程内容时保留 [mm:ss] 时间戳标记方便回跳。"
        ),
        slots={"evidence": context_txt},
        include_learner=True,
        subject=str(lesson.get("subject") or lesson.get("title") or ""),
        mode="chat",
    )
    answer = ""
    used_vision_slides = 0
    try:
        sys_full = f"{assembled.system_static}\n\n{assembled.system_dynamic}" if assembled.system_dynamic else assembled.system_static
        tutor_llm = llm_for_fn("tutor")
        if slide_images:
            from ..providers.base import Message
            try:
                answer = (await tutor_llm.text([Message("user", assembled.user_prompt, images=slide_images)], system=sys_full, purpose="media_qa") or "").strip()
                used_vision_slides = len(slide_images)
            except TypeError:
                answer = (await tutor_llm.text(assembled.user_prompt, system=sys_full, purpose="media_qa") or "").strip()
        else:
            answer = (await tutor_llm.text(assembled.user_prompt, system=sys_full, purpose="media_qa") or "").strip()
        if answer:
            answer, _ = expression.sanitize_learner_text(answer, user_text=q)
    except Exception as exc:  # noqa: BLE001
        log.debug("media_qa llm call fell back to local window explanation: %s", exc)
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

    # 持久化本轮课内问答，刷新或切课不丢失
    win_count = len(ctx_window.get("segments") or [])
    vision_tag = f" · 识图 {used_vision_slides} 帧" if used_vision_slides else ""
    qa_item = {
        "id": f"mqa_{db.new_id()[:8]}",
        "q": q,
        "a": answer,
        "anchor_sec": ctx_window["anchor_sec"],
        "anchor_ts": anchor_ts,
        "meta": f"锚点 [{anchor_ts}] · 携带前后 {win_count} 段{vision_tag} · 模板 {assembled.template}",
        "citations": citations,
        "used_vision_slides": used_vision_slides,
        "created": db.now(),
    }
    prev_qa = lesson.get("qa_history") or []
    next_qa = [qa_item, *[x for x in prev_qa if isinstance(x, dict)]][:40]
    db.exec(
        "UPDATE media_lessons SET qa_history_json=?, playback_sec=?, updated=? WHERE id=?",
        (json.dumps(next_qa, ensure_ascii=False), max(float(lesson.get("playback_sec") or 0), anchor_sec), db.now(), lesson_id),
    )

    return {
        "ok": True,
        "answer": answer,
        "citations": citations,
        "anchor_sec": ctx_window["anchor_sec"],
        "anchor_ts": anchor_ts,
        "scenario_id": assembled.scenario,
        "template_id": assembled.template,
        "context_window": ctx_window,
        "used_vision_slides": used_vision_slides,
        "qa_item": qa_item,
        "qa_history": next_qa,
    }


async def evaluate_feynman_oral_recall(body: Any, *, llm_for_fn: Callable[[str], Any] = llm_for) -> dict[str, Any]:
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
        parsed = await llm_for_fn("tutor").json(assembled.user_prompt, system=sys_full, default=None, purpose="feynman_oral")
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

    covered_list = parsed.get("covered") or []
    missed_list = parsed.get("missed") or []
    misconceptions_list = parsed.get("misconceptions") or []

    # 费曼复述通过时，为课程关联知识 #Tag 概念记入主动验证证据（dialogue_understood），打通双轨掌握度
    mastery_updates: list[dict[str, Any]] = []
    recall_passed = (
        len(speech) >= 20
        and len(covered_list) >= 1
        and (len(missed_list) == 0 or len(covered_list) >= max(2, len(missed_list)))
    )
    if recall_passed:
        from ..graph import auto_link
        from ..graph import graph as g

        target_tags = _clean_lesson_tags(body.concept_tags)
        if body.lesson_id:
            lrow = _hydrate_lesson(db.q1("SELECT * FROM media_lessons WHERE id=?", (body.lesson_id,)))
            if lrow:
                target_tags = _clean_lesson_tags([*target_tags, *(lrow.get("tags") or [])])

        matched_ids: list[str] = []
        seen_cids: set[str] = set()
        for raw_tg in target_tags:
            spec = auto_link.parse_knowledge_tag(raw_tg)
            if not spec:
                continue
            hit = g.find_concept(spec["name"], spec["subject"]) or g.find_concept(spec["name"])
            if hit and hit["id"] not in seen_cids:
                seen_cids.add(hit["id"])
                matched_ids.append(hit["id"])
        if not matched_ids:
            hit_topic = g.find_concept(topic)
            if hit_topic:
                matched_ids.append(hit_topic["id"])

        for cid in matched_ids[:6]:
            try:
                ev_res = g.record_concept_event(
                    cid,
                    "dialogue_understood",
                    payload={
                        "source": "media_feynman",
                        "lesson_id": body.lesson_id,
                        "topic": topic,
                        "covered_count": len(covered_list),
                    },
                )
                if ev_res:
                    mastery_updates.append({
                        "id": ev_res.get("id") or cid,
                        "name": ev_res.get("name") or "",
                        "mastery": round(float(ev_res.get("mastery") or 0), 3),
                        "status": ev_res.get("status") or "learning",
                        "can_master": bool((ev_res.get("mastery_requirements") or {}).get("can_master")),
                    })
            except Exception as exc:  # noqa: BLE001
                log.debug("Failed recording feynman mastery evidence for %s: %s", cid, exc)

    return {
        "ok": True,
        "topic": topic,
        "score_hint": str(parsed.get("score_hint") or ""),
        "covered": covered_list,
        "missed": missed_list,
        "misconceptions": misconceptions_list,
        "mastery_updates": mastery_updates,
    }
