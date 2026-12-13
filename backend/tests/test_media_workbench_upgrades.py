"""网课工作台五项闭环升级与界面按键对称性回归测试。"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

WT_ROOT = Path(__file__).resolve().parents[2]


def test_media_auto_transcribe_and_subtitle_attach(client, monkeypatch):
    """Fix 1: 本地音视频检测 Whisper 一键生成时间轴字幕 + 补传/合并字幕无需重传大视频。"""
    import shutil
    from app.api import media as media_api

    up = client.post(
        "/api/media/upload",
        data={"title": "STM32 DMA 原理"},
        files={"media_file": ("dma_demo.mp4", b"\x00\x00\x00\x18ftypmp42" + b"0" * 64, "video/mp4")},
    )
    assert up.status_code == 200
    lid = up.json()["lesson"]["id"]
    assert up.json()["lesson"]["transcript"] == []

    # 1) 未安装 whisper 时诚实返回 400 ERR_MEDIA_WHISPER_MISSING
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    r_miss = client.post(f"/api/media/lessons/{lid}/auto-transcribe", json={"language": "zh"})
    assert r_miss.status_code == 400
    body_miss = r_miss.json()
    err_code = body_miss.get("error_code") or (body_miss.get("detail") if isinstance(body_miss.get("detail"), str) else (body_miss.get("detail") or {}).get("error_code"))
    assert err_code == "ERR_MEDIA_WHISPER_MISSING"

    # 2) 安装了 whisper 时模拟生成 .srt 并持久化到课程时间轴
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}" if name == "whisper" else None)

    class _FakeProc:
        def __init__(self, out_dir: Path, stem: str):
            self.returncode = 0
            self._out_dir = out_dir
            self._stem = stem

        async def communicate(self):
            srt = (
                "1\n00:00:00,000 --> 00:00:14,000\nDMA 控制器可在无 CPU 干预下搬运外设数据。\n\n"
                "2\n00:00:15,000 --> 00:00:32,000\n双缓冲模式能有效避免 ADC 采样丢帧。\n"
            )
            (self._out_dir / f"{self._stem}.srt").write_text(srt, encoding="utf-8")
            return b"", b""

        def kill(self):
            pass

        async def wait(self):
            return 0

    async def _fake_exec(*cmd, **kw):
        out_dir = Path(cmd[cmd.index("--output_dir") + 1])
        stem = Path(cmd[1]).stem
        return _FakeProc(out_dir, stem)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_exec)
    r_tr = client.post(f"/api/media/lessons/{lid}/auto-transcribe", json={"language": "zh"})
    assert r_tr.status_code == 200
    d_tr = r_tr.json()
    assert d_tr["ok"] is True
    assert d_tr["cues_count"] == 2
    assert d_tr["transcript"][0]["source"] == "whisper"
    assert d_tr["transcript"][1]["ts"] == "00:15"

    # 3) 补传字幕支持合并模式（merge=true）
    r_sub = client.post(
        f"/api/media/lessons/{lid}/subtitle",
        data={"transcript_text": "[00:45] 传输完成中断触发后切换处理后半段缓冲。", "merge": "true"},
    )
    assert r_sub.status_code == 200
    assert r_sub.json()["cues_count"] == 3
    assert [c["ts"] for c in r_sub.json()["lesson"]["transcript"]] == ["00:00", "00:15", "00:45"]


def test_media_draft_commit_writes_back_notes_path_and_binds_graph_tags(client):
    """Fix 3: 网课笔记草稿仍 100% 经草稿箱审核；批准后自动回写 media_lessons.notes_path 并以 #Tag 织入知识网。"""
    up = client.post(
        "/api/media/upload",
        data={
            "title": "香农采样定理精讲",
            "tags": "信号处理/香农采样定理",
            "transcript_text": (
                "[00:00] 连续带限信号只要采样率高于两倍最高频率即可无失真重建。\n"
                "[00:40] 采样率不足会导致频谱延拓混叠。\n"
            ),
        },
    )
    assert up.status_code == 200
    lid = up.json()["lesson"]["id"]
    assert up.json()["lesson"]["tags"] == ["信号处理/香农采样定理"]

    gen = client.post(
        f"/api/media/lessons/{lid}/generate",
        json={"stage_note_draft": True, "push_draft_quizzes": False},
    ).json()
    assert gen["staged"] is True
    assert gen["formal_notes_written"] == 0
    note_did = gen["note_draft"]["id"]
    assert "信号处理/香农采样定理" in (gen["note_draft"]["payload"].get("tags") or [])

    # 批准前 notes_path 仍为空
    assert client.get(f"/api/media/lessons/{lid}").json()["notes_path"] == ""

    # 在草稿箱批准入库后，自动回写 media_lessons.notes_path 并把笔记挂到知识网 #Tag 节点
    commit_res = client.post(f"/api/learn/drafts/{note_did}/commit", json={})
    assert commit_res.status_code == 200
    committed_path = commit_res.json()["committed"]["note"]
    assert committed_path.endswith(".md")

    lesson_after = client.get(f"/api/media/lessons/{lid}").json()
    assert lesson_after["notes_path"] == committed_path

    gdata = client.get("/api/graph").json()
    hit = next((n for n in gdata["nodes"] if n["name"] == "香农采样定理"), None)
    assert hit is not None
    assert any(ln["path"] == committed_path for ln in (hit.get("linked_notes") or []))
    assert any(ml["id"] == lid for ml in (hit.get("linked_lessons") or []))


def test_media_qa_persists_and_forwards_vision_slide_images(client, monkeypatch):
    """Fix 4: 课内问答持久化到数据库，且卡点提问/看图精讲真实把板书截图 DataURL 传入多模态模型。"""
    from app.api import media as media_api
    from app.providers.base import Message

    up = client.post(
        "/api/media/upload",
        data={
            "title": "矩阵特征值几何直觉",
            "transcript_text": "[00:10] 特征向量在矩阵线性变换下只发生伸缩不旋转。\n[00:50] 特征多项式 det(A - λI) = 0 决定全部特征值。",
        },
    )
    assert up.status_code == 200
    lid = up.json()["lesson"]["id"]

    tiny_png_data_url = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    sl_res = client.post(
        f"/api/media/lessons/{lid}/slide",
        json={"timestamp_sec": 52.0, "caption": "特征方程板书推导", "image_data_url": tiny_png_data_url},
    )
    assert sl_res.status_code == 200
    slide_id = sl_res.json()["slide"]["id"]

    seen_calls: list[dict] = []

    class _VisionTutorLLM:
        async def text(self, prompt_or_msgs, system: str = "", purpose: str = "", **kw):
            seen_calls.append({"payload": prompt_or_msgs, "system": system, "purpose": purpose})
            return "结合 [00:50] 的板书截图，核心是令矩阵 A - λI 奇异以找到非零特征向量。"

    monkeypatch.setattr(media_api, "llm_for", lambda _task: _VisionTutorLLM())

    r_ask = client.post(
        f"/api/media/lessons/{lid}/ask",
        json={
            "question": "板书里这一步为什么行列式等于零？",
            "current_sec": 52.0,
            "stuck_point": True,
            "slide_id": slide_id,
            "include_slide_images": True,
        },
    )
    assert r_ask.status_code == 200
    d_ask = r_ask.json()
    assert d_ask["used_vision_slides"] == 1
    assert len(seen_calls) == 1
    msgs = seen_calls[0]["payload"]
    assert isinstance(msgs, list) and isinstance(msgs[0], Message)
    assert msgs[0].images == [tiny_png_data_url]

    # 重新读取课程验证问答已持久化
    reloaded = client.get(f"/api/media/lessons/{lid}").json()
    assert len(reloaded["qa_history"]) == 1
    assert reloaded["qa_history"][0]["used_vision_slides"] == 1
    assert "板书" in reloaded["qa_history"][0]["q"]

    # 清空问答接口生效
    r_clr = client.delete(f"/api/media/lessons/{lid}/qa")
    assert r_clr.status_code == 200
    assert client.get(f"/api/media/lessons/{lid}").json()["qa_history"] == []


def test_media_chapter_progress_feynman_mastery_and_learning_path_link(client, monkeypatch):
    """Fix 5: 章节勾选仅记被动进度（封顶<=0.72），费曼复述通过记主动验证证据，学习路径与图谱均可直达网课。"""
    from app.api import media as media_api

    up = client.post(
        "/api/media/upload",
        data={
            "title": "卷积神经网络感受野",
            "tags": "深度学习/感受野",
            "transcript_text": (
                "[00:00] 卷积核大小与步长共同决定每一层的局部感受野范围。\n"
                "[00:40] 堆叠多层 3x3 卷积与单层 5x5 卷积拥有相同感受野但参数更少。\n"
                "[01:20] 空洞卷积通过扩张率在不降分辨率的前提下扩大感受野。\n"
            ),
        },
    )
    assert up.status_code == 200
    lid = up.json()["lesson"]["id"]

    # 先生成章节供勾选
    client.post(f"/api/media/lessons/{lid}/generate", json={"stage_note_draft": False, "push_draft_quizzes": False})

    # 1) 勾选章节完成 + 更新播放进度 -> 仅被动信号，严格不超过 0.72
    p_res = client.patch(
        f"/api/media/lessons/{lid}/meta",
        json={"completed_chapters": [0], "playback_sec": 45.0},
    )
    assert p_res.status_code == 200
    l_after = p_res.json()["lesson"]
    assert l_after["completed_chapters"] == [0]
    assert l_after["progress_pct"] > 0

    concepts = client.get("/api/graph/concepts").json()
    c_rf = next((c for c in concepts if c["name"] == "感受野"), None)
    assert c_rf is not None
    assert float(c_rf["mastery"]) <= 0.72
    assert c_rf["status"] != "mastered"

    # 2) 首页学习路径 API 返回关联网课 related_lessons
    path_res = client.get(f"/api/learn/learning-paths/{c_rf['id']}")
    assert path_res.status_code == 200
    assert any(ml["id"] == lid for ml in (path_res.json().get("related_lessons") or []))

    # 3) 费曼口语复述通过 -> 记入 dialogue_understood 主动验证证据并返回 mastery_updates
    class _PassFeynmanLLM:
        async def json(self, *a, **kw):
            return {
                "score_hint": "核心机制讲得非常透彻。",
                "covered": ["多层3x3堆叠参数更少且感受野等效", "空洞卷积靠扩张率保分辨率扩感受野"],
                "missed": [],
                "misconceptions": [],
            }

    monkeypatch.setattr(media_api, "llm_for", lambda _task: _PassFeynmanLLM())
    f_res = client.post(
        "/api/media/feynman-evaluate",
        json={
            "topic": "卷积神经网络感受野",
            "reference_text": "多层 3x3 卷积与空洞卷积扩大感受野。",
            "user_speech": "感受野就是输出特征图上一个像素对应输入图像看到多大的区域，叠两层3x3等效5x5且参数更少，空洞卷积通过扩张率保分辨率。",
            "lesson_id": lid,
            "concept_tags": ["深度学习/感受野"],
        },
    )
    assert f_res.status_code == 200
    f_data = f_res.json()
    assert len(f_data["mastery_updates"]) >= 1
    assert f_data["mastery_updates"][0]["name"] == "感受野"

    ev_info = client.get(f"/api/graph/concepts/{c_rf['id']}/events").json()
    assert any(e["event_type"] == "dialogue_understood" for e in ev_info["events"])


def test_media_ui_symmetrical_button_grid_and_single_solid_cta_contract():
    """界面按键对称性与单实心主行动契约校验：消除多实心按钮打架、消除未定义 accent-outline 类。"""
    media_js = (WT_ROOT / "frontend" / "js" / "media_view.js").read_text(encoding="utf-8")
    app_css = (WT_ROOT / "frontend" / "css" / "app.css").read_text(encoding="utf-8")

    assert "accent-outline" not in media_js
    assert "media-action-grid" in media_js
    assert ".media-action-grid" in app_css
    assert ".media-action-grid.is-cols-3" in app_css

    # 活跃网课主工作台（render() 内左侧播放器卡与右侧面板）只允许 1 个实心 primary 按钮（#btnStuckPointAsk）
    assert 'id="btnGenLessonPack"' in media_js
    assert 'class="btn sm accent" id="btnGenLessonPack"' in media_js
    assert 'class="btn sm accent" id="btnMediaQaSend"' in media_js
    assert 'class="btn sm accent" id="btnAppendTranscriptCue"' in media_js
    assert 'class="btn primary" id="btnStuckPointAsk"' in media_js
    assert "background:#000" not in media_js
    # 50/50 对称双栏布局
    assert re.search(r"\.media-layout\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)\s+minmax\(0,\s*1fr\)", app_css)
