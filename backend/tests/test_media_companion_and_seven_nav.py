"""Ticket 13: 双端统一七项一级目的地与合规双模网课伴学工作台 TDD 契约测试。"""
from __future__ import annotations

import re
from pathlib import Path

WT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = WT_ROOT / "frontend"


def test_slice1_unified_seven_destinations_zero_mobile_tabbar_and_mobile_unpaired_guard():
    """Seam S1: 桌面 #mainNav 与手机圆盘功能球均按固定 7 项顺序呈现，零 #mobileTabbar 残留，未配对手机端禁用桌面导入按钮。"""
    index_html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    spiro_actions_js = (FRONTEND_DIR / "js" / "spiro_actions.js").read_text(encoding="utf-8")
    main_js = (FRONTEND_DIR / "js" / "main.js").read_text(encoding="utf-8")
    app_css = (FRONTEND_DIR / "css" / "app.css").read_text(encoding="utf-8")
    media_view_js = (FRONTEND_DIR / "js" / "media_view.js").read_text(encoding="utf-8")

    # 1) Desktop #mainNav has exact 7 buttons in order: daily -> chat -> notes -> graph -> learn -> media -> studio
    nav_match = re.search(r'<nav[^>]*id="mainNav"[^>]*>(.*?)</nav>', index_html, re.S)
    assert nav_match is not None, "#mainNav must exist in index.html"
    nav_views = re.findall(r'data-view="([^"]+)"', nav_match.group(1))
    assert nav_views == ["daily", "chat", "notes", "graph", "learn", "media", "studio"]

    nav_labels = re.findall(r'<span[^>]*data-i18n="([^"]+)"[^>]*>([^<]+)</span>', nav_match.group(1))
    assert nav_labels == [
        ("nav.today", "今日"),
        ("nav.chat", "对话"),
        ("nav.notes", "笔记"),
        ("nav.graph", "知识网"),
        ("nav.learn", "练习"),
        ("nav.media", "网课"),
        ("nav.studio", "设置"),
    ]

    # 2) Mobile radial dial registry matches exact 7-destination sequence
    dial_ids = re.findall(r"id:\s*'([^']+)'", spiro_actions_js)
    assert dial_ids == [
        "nav_daily",
        "nav_dialogue",
        "nav_notes",
        "nav_graph",
        "nav_learn",
        "nav_media",
        "nav_studio",
    ]
    dial_i18n = re.findall(r"\blabel:\s*t\('([^']+)'\)", spiro_actions_js)
    assert dial_i18n == [
        "nav.today",
        "nav.chat",
        "nav.notes",
        "nav.graph",
        "nav.learn",
        "nav.media",
        "nav.studio",
    ]

    # 3) Zero #mobileTabbar / .mobile-tabbar remnants across owned HTML, JS, CSS
    for fname, content in (
        ("index.html", index_html),
        ("main.js", main_js),
        ("app.css", app_css),
    ):
        assert "mobileTabbar" not in content, f"Leftover mobileTabbar in {fname}"
        assert "mobile-tabbar" not in content, f"Leftover mobile-tabbar in {fname}"

    # 4) Mobile unpaired desktop-dependent controls expose disabled + aria-disabled + pairing banner contract
    assert 'data-desktop-required="1"' in media_view_js
    assert 'disabled aria-disabled="true"' in media_view_js
    assert 'id="mediaUnpairedBanner"' in media_view_js


def test_slice2_media_capabilities_honest_probe_never_claims_uninstalled_or_banned_tools(client, monkeypatch):
    """Seam S2: /api/media/capabilities 如实反映真实已接入组件，绝不虚标未安装工具或违规爬虫工具 yt-dlp。"""
    import shutil

    # Case A: nothing installed on PATH
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    r_none = client.get("/api/media/capabilities")
    assert r_none.status_code == 200
    d_none = r_none.json()
    assert d_none["ffmpeg"] is False
    assert d_none["whisper"] is False
    assert d_none["local_asr"] is False
    assert d_none["yt_dlp"] is False
    assert d_none["range_streaming"] is True
    assert d_none["public_subtitle_extract"] is True
    assert d_none["split_screen_companion"] is True
    assert d_none["desktop_processing_ready"] is True
    assert d_none["compliance_mode"] == "compliant_dual_mode"
    assert d_none["airgapped_offline"] is False
    assert "yt-dlp 可用" not in d_none["note"]

    # Case B: ffmpeg + whisper + yt-dlp all exist on OS PATH -> ffmpeg/whisper true, yt_dlp MUST stay False (ADR-0007)
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}" if name in ("ffmpeg", "whisper", "yt-dlp") else None)
    r_all = client.get("/api/media/capabilities")
    assert r_all.status_code == 200
    d_all = r_all.json()
    assert d_all["ffmpeg"] is True
    assert d_all["whisper"] is True
    assert d_all["local_asr"] is True
    assert d_all["yt_dlp"] is False
    assert "yt-dlp 可用" not in d_all["note"]

    # Case C: unintegrated binary (faster-whisper) without wired whisper CLI -> must not claim local_asr True
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/faster-whisper" if name == "faster-whisper" else None)
    r_unwired = client.get("/api/media/capabilities")
    assert r_unwired.status_code == 200
    d_unwired = r_unwired.json()
    assert d_unwired["whisper"] is False
    assert d_unwired["local_asr"] is False

    # Case D: airgapped_offline=True reflects honestly in capabilities
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
    r_air = client.get("/api/media/capabilities")
    assert r_air.status_code == 200
    d_air = r_air.json()
    assert d_air["airgapped_offline"] is True
    assert d_air["public_subtitle_extract"] is False


def test_slice3_local_media_http_range_206_416_and_path_traversal_guard(client):
    """Seam S3: 本地音视频支持 HTTP Range 206 流式拖动播放、416 越界 Content-Range 与严格路径穿越防护。"""
    from app import config, db

    payload = bytes(range(64))
    vtt_text = (
        "WEBVTT\n\n"
        "00:00.000 --> 00:12.500\n"
        "第一节：香农采样定理的核心直觉。\n\n"
        "00:45.000 --> 01:02.000\n"
        "第二节：采样频率低于两倍最高频率时发生频谱混叠。\n"
    )
    up = client.post(
        "/api/media/upload",
        data={"title": "数字信号处理精讲"},
        files={
            "media_file": ("dsp_demo.mp4", payload, "video/mp4"),
            "subtitle_file": ("dsp_demo.vtt", vtt_text.encode("utf-8"), "text/vtt"),
        },
    )
    assert up.status_code == 200
    lesson = up.json()["lesson"]
    lid = lesson["id"]
    assert lesson["has_media_file"] is True
    assert len(lesson["transcript"]) == 2
    assert lesson["transcript"][0]["ts"] == "00:00"
    assert lesson["transcript"][1]["start"] == 45.0
    assert lesson["transcript"][1]["ts"] == "00:45"

    # Full GET without Range -> 200 + Accept-Ranges: bytes
    r_full = client.get(f"/api/media/stream/{lid}")
    assert r_full.status_code == 200
    assert r_full.headers.get("accept-ranges") == "bytes"
    assert r_full.content == payload

    # Single Range 0-15 -> 206
    r1 = client.get(f"/api/media/stream/{lid}", headers={"Range": "bytes=0-15"})
    assert r1.status_code == 206
    assert r1.headers.get("accept-ranges") == "bytes"
    assert r1.headers.get("content-range") == "bytes 0-15/64"
    assert r1.headers.get("content-length") == "16"
    assert r1.content == payload[0:16]

    # Mid Range 16-31 -> 206
    r2 = client.get(f"/api/media/stream/{lid}", headers={"Range": "bytes=16-31"})
    assert r2.status_code == 206
    assert r2.headers.get("content-range") == "bytes 16-31/64"
    assert r2.content == payload[16:32]

    # Suffix Range -10 -> 206 (last 10 bytes: 54-63)
    r_suf = client.get(f"/api/media/stream/{lid}", headers={"Range": "bytes=-10"})
    assert r_suf.status_code == 206
    assert r_suf.headers.get("content-range") == "bytes 54-63/64"
    assert r_suf.content == payload[-10:]

    # Out-of-bounds / inverted / malformed ranges -> 416 with Content-Range: bytes */64
    for bad_range in ("bytes=64-70", "bytes=999-", "bytes=30-10", "bytes=abc-def", "bytes=-0"):
        r_bad = client.get(f"/api/media/stream/{lid}", headers={"Range": bad_range})
        assert r_bad.status_code == 416, f"Expected 416 for {bad_range}, got {r_bad.status_code}"
        assert r_bad.headers.get("content-range") == "bytes */64"
        assert r_bad.headers.get("accept-ranges") == "bytes"

    # Path traversal defense: tampered media_filename escaping media_uploads must be rejected
    secret_fp = config.data_dir() / "secret_outside.txt"
    secret_fp.write_text("TOP_SECRET_OUTSIDE_MEDIA", encoding="utf-8")
    for evil_name in ("../secret_outside.txt", "..\\secret_outside.txt", str(secret_fp)):
        db.exec("UPDATE media_lessons SET media_filename=? WHERE id=?", (evil_name, lid))
        r_evil = client.get(f"/api/media/stream/{lid}")
        assert r_evil.status_code in (400, 403, 404), f"Traversal {evil_name} must be rejected"
        assert "TOP_SECRET_OUTSIDE_MEDIA" not in r_evil.text


def test_slice4_import_url_compliant_public_subtitles_ssrf_airgapped_and_protected_split_fallback(client, monkeypatch):
    """Seam S4: 公开字幕经 net_guard 合规提取，SSRF/纯断网拦截，受保护商业网课合规降级为分屏伴学模式。"""
    import httpx

    seen_urls: list[str] = []
    vtt_body = (
        "WEBVTT\n\n"
        "00:00:05.000 --> 00:00:18.000\n"
        "傅里叶级数把周期函数分解为正交三角基。\n\n"
        "00:01:10.000 --> 00:01:28.000\n"
        "当周期趋于无穷大时，离散频谱过渡到连续傅里叶变换。\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        seen_urls.append(u)
        assert "cookie" not in {k.lower() for k in request.headers.keys()}
        assert "authorization" not in {k.lower() for k in request.headers.keys()}
        if u == "https://1.1.1.1/open-course/fourier":
            html = (
                "<!doctype html><html><head><title>公开课：傅里叶分析</title></head>"
                "<body><video><track kind='captions' srclang='zh' src='/captions/fourier.vtt'></video></body></html>"
            )
            return httpx.Response(200, text=html, headers={"content-type": "text/html; charset=utf-8"})
        if u == "https://1.1.1.1/captions/fourier.vtt":
            return httpx.Response(200, text=vtt_body, headers={"content-type": "text/vtt; charset=utf-8"})
        if u == "https://1.1.1.1/redirect-ssrf":
            return httpx.Response(302, headers={"location": "http://127.0.0.1/internal.vtt"})
        if u == "https://1.1.1.1/evil-track":
            html = "<html><body><video><track kind='subtitles' src='http://169.254.169.254/latest/meta-data'></video></body></html>"
            return httpx.Response(200, text=html, headers={"content-type": "text/html"})
        if u == "https://1.1.1.1/paid/course-403":
            return httpx.Response(403, text="Forbidden: subscription required", headers={"content-type": "text/html"})
        if u == "https://1.1.1.1/paid/login-wall":
            html = "<html><head><title>VIP 商业网课登录</title></head><body><form><input type='password' name='pwd'></form></body></html>"
            return httpx.Response(200, text=html, headers={"content-type": "text/html; charset=utf-8"})
        if u == "https://1.1.1.1/open-course/with-header-login":
            html = (
                "<html><head><title>带顶栏登录框的公开讲稿</title></head>"
                "<body><header><input type='password' name='quick_pwd'></header>"
                "<article>[00:10] 第一段公开讲稿：特征值与特征向量的几何意义。\n"
                "[00:55] 第二段公开讲稿：对称矩阵必可正交对角化。</article></body></html>"
            )
            return httpx.Response(200, text=html, headers={"content-type": "text/html; charset=utf-8"})
        return httpx.Response(404, text="not found")

    transport = httpx.MockTransport(handler)
    orig_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_async_client(*a, **{**kw, "transport": transport}),
    )

    # 1) SSRF direct & scheme blocking (0 outbound HTTP calls)
    for bad_url in (
        "http://127.0.0.1:8765/api/system/preferences",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.8/course.vtt",
        "file:///C:/Windows/win.ini",
        "javascript:alert(1)",
    ):
        r_ssrf = client.post("/api/media/import-url", json={"url": bad_url})
        assert r_ssrf.status_code == 400, f"SSRF URL {bad_url} must return 400, got {r_ssrf.status_code}"
    assert seen_urls == []

    # 2) Redirect-to-loopback blocked by net_guard.safe_request
    r_redir = client.post("/api/media/import-url", json={"url": "https://1.1.1.1/redirect-ssrf"})
    assert r_redir.status_code == 400
    assert all("127.0.0.1" not in u for u in seen_urls)

    # 3) Public HTML with <track> extracts timeline cues compliantly
    r_pub = client.post("/api/media/import-url", json={"url": "https://1.1.1.1/open-course/fourier"})
    assert r_pub.status_code == 200
    d_pub = r_pub.json()
    assert d_pub["ok"] is True
    assert d_pub["companion_mode"] == "public_subtitle"
    assert d_pub["protected_detected"] is False
    assert d_pub["extracted_cues"] == 2
    assert d_pub["lesson"]["title"] == "公开课：傅里叶分析"
    assert d_pub["lesson"]["source_type"] == "public_url"
    assert d_pub["lesson"]["transcript"][0]["ts"] == "00:05"
    assert d_pub["lesson"]["transcript"][1]["ts"] == "01:10"

    # 4) Malicious <track src="http://169.254.169.254/..."> never fetched; falls back cleanly
    r_et = client.post("/api/media/import-url", json={"url": "https://1.1.1.1/evil-track"})
    assert r_et.status_code == 200
    assert all("169.254.169.254" not in u for u in seen_urls)
    assert r_et.json()["companion_mode"] == "split_companion"

    # 5) Public page with header login box + inline [mm:ss] transcript still extracts public cues cleanly
    r_inline = client.post("/api/media/import-url", json={"url": "https://1.1.1.1/open-course/with-header-login"})
    assert r_inline.status_code == 200
    d_inline = r_inline.json()
    assert d_inline["companion_mode"] == "public_subtitle"
    assert d_inline["protected_detected"] is False
    assert d_inline["extracted_cues"] == 2

    # 6) Protected commercial course (403 & login wall) -> split_companion fallback, 0 scraping
    for paid_url in ("https://1.1.1.1/paid/course-403", "https://1.1.1.1/paid/login-wall"):
        r_paid = client.post("/api/media/import-url", json={"url": paid_url})
        assert r_paid.status_code == 200
        d_paid = r_paid.json()
        assert d_paid["companion_mode"] == "split_companion"
        assert d_paid["protected_detected"] is True
        assert d_paid["extracted_cues"] == 0
        assert d_paid["lesson"]["source_type"] == "split_companion"
        assert d_paid["lesson"]["source_url"] == paid_url

    # 6) Airgapped offline blocks outbound fetch with 403 and 0 network calls
    seen_before_air = len(seen_urls)
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
    r_air = client.post("/api/media/import-url", json={"url": "https://1.1.1.1/open-course/fourier"})
    assert r_air.status_code == 403
    assert len(seen_urls) == seen_before_air


def test_slice5_split_companion_live_dictation_and_manual_transcript_append_persists(client):
    """Seam S5: 分屏伴学支持实时听写/手动速记追加带时间戳讲稿，按时间轴排序并持久化。"""
    created = client.post(
        "/api/media/import-url",
        json={"url": "https://1.1.1.1/commercial-course", "title": "商业算法网课伴学", "mode": "split_companion"},
    )
    assert created.status_code == 200
    lid = created.json()["lesson"]["id"]

    # Reject empty transcript cue
    r_empty = client.post(f"/api/media/lessons/{lid}/transcript", json={"timestamp_sec": 10, "text": "   "})
    assert r_empty.status_code == 400

    # Append 01:35 via live dictation, then 00:30 via manual note -> persisted sorted chronologically
    r1 = client.post(
        f"/api/media/lessons/{lid}/transcript",
        json={"timestamp_sec": 95, "text": "状态转移方程要明确边界初始化条件。", "source": "dictation"},
    )
    assert r1.status_code == 200
    assert r1.json()["cue"]["ts"] == "01:35"
    assert r1.json()["cue"]["source"] == "dictation"

    r2 = client.post(
        f"/api/media/lessons/{lid}/transcript",
        json={"timestamp_sec": 30, "text": "动态规划的核心是重叠子问题与最优子结构。", "source": "manual"},
    )
    assert r2.status_code == 200
    assert [c["ts"] for c in r2.json()["transcript"]] == ["00:30", "01:35"]

    # Reload from GET endpoint confirms SQLite persistence & updated duration
    fetched = client.get(f"/api/media/lessons/{lid}").json()
    assert [c["ts"] for c in fetched["transcript"]] == ["00:30", "01:35"]
    assert fetched["transcript"][0]["source"] == "manual"
    assert fetched["transcript"][1]["source"] == "dictation"
    assert fetched["duration_sec"] >= 95.0


def test_slice6_stuck_point_qa_carries_surrounding_transcript_via_controlled_template(client, monkeypatch):
    """Seam S6: 在任意进度 [mm:ss] 点击卡点提问时，经标准受控模板 (media_qa/T1) 自动携带前后讲稿片段生成针对性讲解。"""
    from app.api import media as media_api

    transcript = "\n".join([
        "[00:00] 任何周期信号都可以分解为正交三角函数的线性叠加。",
        "[00:45] 时域卷积对应频域相乘，这是线性时不变系统分析的基石。",
        "[01:30] 采样定理指出采样频率须大于信号最高频率的两倍，否则发生频谱混叠。",
        "[02:15] 实际工程中需在 ADC 前端加抗混叠低通滤波器截断高频分量。",
        "[03:40] 最后介绍窗函数对频谱泄漏的抑制效果。",
    ])
    up = client.post("/api/media/upload", data={"title": "信号与系统精讲", "transcript_text": transcript})
    assert up.status_code == 200
    lid = up.json()["lesson"]["id"]

    # Capture a nearby slide frame around 01:35 so stuck-point QA also carries visual slide context
    r_sl = client.post(
        f"/api/media/lessons/{lid}/slide",
        json={"timestamp_sec": 95.0, "caption": "频谱延拓与混叠边界示意板书", "image_data_url": ""},
    )
    assert r_sl.status_code == 200

    captured: list[dict] = []

    class _FakeTutorLLM:
        async def text(self, prompt: str, system: str = "", purpose: str = "", **kw):
            captured.append({"prompt": prompt, "system": system, "purpose": purpose})
            return "在 [01:30] 这一段卡点，结合前文 [00:45] 的频域视角与后文 [02:15] 的抗混叠滤波，核心是避免周期延拓后的频谱重叠。"

    monkeypatch.setattr(media_api, "llm_for", lambda _task: _FakeTutorLLM())

    # 1) Stuck-point ask at 01:32 with empty manual question -> auto-filled & carries [00:45] -> [01:30] -> [02:15] + nearby slide
    r_stuck = client.post(
        f"/api/media/lessons/{lid}/ask",
        json={"question": "", "current_sec": 92.0, "stuck_point": True, "window_sec": 50.0},
    )
    assert r_stuck.status_code == 200
    d = r_stuck.json()
    assert d["ok"] is True
    assert d["anchor_ts"] == "01:32"
    assert d["scenario_id"] == "media_qa"
    assert d["template_id"] == "T1"
    win = d["context_window"]
    assert win["current"]["ts"] == "01:30"
    assert any(seg["ts"] == "00:45" for seg in win["before"])
    assert any(seg["ts"] == "02:15" for seg in win["after"])
    assert all(seg["ts"] != "03:40" for seg in win["segments"])

    assert len(captured) == 1
    sent_system = captured[0]["system"]
    sent_prompt = captured[0]["prompt"]
    assert "<evidence>" in sent_system
    assert "[00:45]" in sent_system and "[01:30]" in sent_system and "[02:15]" in sent_system
    assert "频谱延拓与混叠边界示意板书" in sent_system
    assert sent_system.index("[00:45]") < sent_system.index("[01:30]") < sent_system.index("[02:15]")
    assert "[01:32]" in sent_prompt
    assert "[01:30]" in d["answer"]

    # 1b) Keyword Q&A (stuck_point=False) includes extra keyword-matched cue [03:40] in <evidence>
    r_kw = client.post(
        f"/api/media/lessons/{lid}/ask",
        json={"question": "窗函数对频谱泄漏有什么抑制效果？", "current_sec": 10.0, "stuck_point": False, "window_sec": 20.0},
    )
    assert r_kw.status_code == 200
    assert "[03:40]" in captured[-1]["system"]

    # 2) Offline / model-unavailable fallback still produces targeted surrounding-window explanation
    class _BrokenTutorLLM:
        async def text(self, *a, **kw):
            raise RuntimeError("offline demo")

    monkeypatch.setattr(media_api, "llm_for", lambda _task: _BrokenTutorLLM())
    r_fb = client.post(
        f"/api/media/lessons/{lid}/ask",
        json={"question": "为什么会产生频谱混叠？", "current_sec": 92.0, "stuck_point": True},
    )
    assert r_fb.status_code == 200
    dfb = r_fb.json()
    assert "[01:30]" in dfb["answer"]
    assert "[00:45]" in dfb["answer"]
    assert "[02:15]" in dfb["answer"]


def _formal_repo_counts() -> dict[str, int]:
    from app import config, db

    vault = config.vault_dir()
    md_files = (
        [
            p
            for p in vault.rglob("*.md")
            if not any(part.startswith((".", "_")) for part in p.relative_to(vault).parts)
        ]
        if vault.exists()
        else []
    )
    return {
        "disk_notes": len(md_files),
        "questions": int((db.q1("SELECT COUNT(*) AS n FROM questions") or {}).get("n") or 0),
        "review_cards": int((db.q1("SELECT COUNT(*) AS n FROM review_cards") or {}).get("n") or 0),
    }


def test_slice7_distill_course_notes_and_quizzes_100_percent_staged_in_study_drafts(client):
    """Seam S7: 一键提炼的随堂笔记与随堂题 100% 进草稿箱 (study_drafts)，批准前正式笔记与正式题库新增均为 0。"""
    up = client.post(
        "/api/media/upload",
        data={
            "title": "拉普拉斯变换与零极点直觉",
            "transcript_text": (
                "[00:00] 拉普拉斯变换通过引入衰减因子把非绝对可积信号拉入收敛域。\n"
                "[00:50] 左半平面极点对应指数衰减，保证线性系统因果稳定。\n"
                "[01:40] 极点落在虚轴或右半平面将导致等幅振荡或发散。\n"
            ),
        },
    )
    assert up.status_code == 200
    lid = up.json()["lesson"]["id"]

    before = _formal_repo_counts()

    # Even if caller passes legacy save_to_vault=True, ADR-0007 mandates 100% staging in study_drafts
    r_gen = client.post(
        f"/api/media/lessons/{lid}/generate",
        json={"save_to_vault": True, "stage_note_draft": True, "push_draft_quizzes": True},
    )
    assert r_gen.status_code == 200
    gen = r_gen.json()
    assert gen["ok"] is True
    assert gen["staged"] is True
    assert gen["formal_notes_written"] == 0
    assert gen["formal_questions_written"] == 0
    assert gen["note_draft"] is not None
    assert gen["note_draft"]["kind"] == "note"
    assert gen["note_draft"]["status"] == "pending"
    assert len(gen["question_drafts"]) >= 1
    assert all(qd["kind"] == "question" and qd["status"] == "pending" for qd in gen["question_drafts"])

    # CRITICAL INVARIANT: 0 formal writes before explicit user approval
    after_stage = _formal_repo_counts()
    assert after_stage["disk_notes"] - before["disk_notes"] == 0
    assert after_stage["questions"] - before["questions"] == 0
    assert after_stage["review_cards"] - before["review_cards"] == 0

    # Both note & question drafts appear in unified Drafts Box API
    pending_notes = client.get("/api/learn/drafts?status=pending&kind=note").json()
    pending_qs = client.get("/api/learn/drafts?status=pending&kind=question").json()
    note_did = gen["note_draft"]["id"]
    q_did = gen["question_drafts"][0]["id"]
    assert any(d["id"] == note_did for d in pending_notes)
    assert any(d["id"] == q_did for d in pending_qs)

    # Explicit user approval commits to formal vault & formal questions table
    c_note = client.post(f"/api/learn/drafts/{note_did}/commit", json={})
    assert c_note.status_code == 200
    c_q = client.post(f"/api/learn/drafts/{q_did}/commit", json={})
    assert c_q.status_code == 200

    after_commit = _formal_repo_counts()
    assert after_commit["disk_notes"] - before["disk_notes"] == 1
    assert after_commit["questions"] - before["questions"] == 1






