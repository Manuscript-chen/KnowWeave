"""权威事例实图缓存、个性化教学风格、记忆总控与临时无痕对话专项隔离测试（B1–B7）。"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import config, db, preferences
from app.main import app


def _collect_events(gen_factory):
    async def _run():
        return [ev async for ev in gen_factory()]

    return asyncio.run(_run())


def _fake_png_bytes(tag: bytes = b"knowweave-sample-png") -> bytes:
    # 合法 PNG 魔数 + 足够长度（>= 128 字节）
    return b"\x89PNG\r\n\x1a\n" + (tag * 12) + b"\x00" * 64


def test_01_visual_examples_airgapped_allowlist_mime_size_and_svg_security(monkeypatch):
    """B1: 纯断网拦截、4 域名白名单、图标/尺寸过滤、魔数校验、6MB 上限与危险 SVG 拦截。"""
    from app import net_guard
    from app.harness import visual_examples as ve

    # 1) 白名单域名与 HTTPS 强校验
    assert ve.is_allowed_visual_url("https://commons.wikimedia.org/w/api.php")
    assert ve.is_allowed_visual_url("https://upload.wikimedia.org/wikipedia/commons/a/a1/Bridge.png")
    assert ve.is_allowed_visual_url("https://zh.wikipedia.org/w/api.php")
    assert ve.is_allowed_visual_url("https://en.wikipedia.org/w/api.php")
    assert not ve.is_allowed_visual_url("http://upload.wikimedia.org/wikipedia/commons/a/a1/Bridge.png")
    assert not ve.is_allowed_visual_url("https://evil.example.com/bridge.png")
    assert not ve.is_allowed_visual_url("https://127.0.0.1/secret.png")
    assert not ve.is_allowed_visual_url("https://169.254.169.254/latest/meta-data")

    # 2) 候选质量与杂图过滤（注意 Wikimedia URL 自带 wikipedia/wikimedia 路径段不应误杀正常图）
    good_url = "https://upload.wikimedia.org/wikipedia/commons/thumb/9/93/Wheatstonebridge.svg/640px-Wheatstonebridge.svg.png"
    assert ve._is_good_candidate("Wheatstone bridge", good_url, 640, 420)
    assert not ve._is_good_candidate("Flag of France", "https://upload.wikimedia.org/wikipedia/commons/Flag_of_France.svg", 640, 420)
    assert ve._is_good_candidate("Flag of France", "https://upload.wikimedia.org/wikipedia/commons/Flag_of_France.svg", 640, 420, allow_flag=True)
    assert not ve._is_good_candidate("Commons logo", "https://upload.wikimedia.org/wikipedia/commons/Commons-logo.svg", 640, 420)
    assert not ve._is_good_candidate("Tiny diagram", good_url, 120, 90)
    assert not ve._is_good_candidate("Banner", good_url, 1200, 120)

    # 3) MIME 魔数、体积上限与危险 SVG 拦截
    assert ve._detect_safe_image_mime(_fake_png_bytes(), "image/png; charset=binary") == "image/png"
    assert ve._detect_safe_image_mime(b"\xff\xd8\xff\xe0" + b"A" * 200, "image/jpeg") == "image/jpeg"
    assert ve._detect_safe_image_mime(b"RIFF\x24\x00\x00\x00WEBP" + b"B" * 200, "image/webp") == "image/webp"
    clean_svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">' + (b'<rect width="10" height="10"/>' * 8) + b"</svg>"
    assert ve._detect_safe_image_mime(clean_svg, "image/svg+xml") == "image/svg+xml"
    # 危险 SVG（脚本/事件/foreignObject）全部硬拦截
    evil_svg_1 = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script>' + b"x" * 160 + b"</svg>"
    evil_svg_2 = b'<svg xmlns="http://www.w3.org/2000/svg" onload="fetch(1)">' + b"x" * 160 + b"</svg>"
    evil_svg_3 = b'<svg xmlns="http://www.w3.org/2000/svg"><foreignObject><div>hi</div></foreignObject>' + b"x" * 160 + b"</svg>"
    assert ve._detect_safe_image_mime(evil_svg_1, "image/svg+xml") is None
    assert ve._detect_safe_image_mime(evil_svg_2, "image/svg+xml") is None
    assert ve._detect_safe_image_mime(evil_svg_3, "image/svg+xml") is None
    # 超 6MB 拦截与 MIME 伪装拦截
    oversize_png = b"\x89PNG\r\n\x1a\n" + b"Z" * (6 * 1024 * 1024 + 64)
    assert ve._detect_safe_image_mime(oversize_png, "image/png") is None
    assert ve._detect_safe_image_mime(_fake_png_bytes(), "image/jpeg") is None
    assert ve._detect_safe_image_mime(b"<html>not an image</html>" * 10, "image/png") is None

    # 4) 纯断网模式（airgapped_offline）零出网请求直接回退
    called = {"n": 0}

    async def _boom(*args, **kwargs):
        called["n"] += 1
        raise AssertionError("Should never make outbound HTTP requests in airgapped mode")

    monkeypatch.setattr(net_guard, "safe_request", _boom)
    client = TestClient(app)
    r_air = client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
    assert r_air.status_code == 200
    try:
        res = asyncio.run(ve.search_visual_examples("惠斯通电桥", en_query="Wheatstone bridge"))
        assert res["ok"] is False
        assert res["offline"] is True
        assert res["items"] == []
        assert called["n"] == 0
    finally:
        client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": False}})


def test_02_visual_examples_search_cache_lru_and_media_endpoint(monkeypatch):
    """B1+B2: 搜图缓存、查询缓存复用、越界重定向拦截、LRU 淘汰与 /api/media/visual-cache 安全端点。"""
    from app import net_guard
    from app.harness import visual_examples as ve

    db.set_setting("privacy", {"airgapped_offline": False})
    png_bytes = _fake_png_bytes(b"wheatstone-bridge-diagram")
    img_url_good = "https://upload.wikimedia.org/wikipedia/commons/thumb/1/12/Wheatstone_bridge.png/640px-Wheatstone_bridge.png"
    img_url_bad_redir = "https://upload.wikimedia.org/wikipedia/commons/thumb/1/12/Bad_redirect.png/640px-Bad_redirect.png"
    calls: list[str] = []

    class _FakeResp:
        def __init__(self, *, status_code=200, json_data=None, content=b"", headers=None, url=""):
            self.status_code = status_code
            self._json = json_data
            self.content = content
            self.headers = headers or {}
            self.url = url

        def json(self):
            return self._json

    async def _fake_safe_request(client, method, url, **kwargs):
        calls.append(url)
        if "wikipedia.org/w/api.php" in url:
            return _FakeResp(
                status_code=200,
                url=url,
                json_data={
                    "query": {
                        "pages": {
                            "1": {
                                "index": 1,
                                "title": "Bad redirect image",
                                "thumbnail": {"source": img_url_bad_redir, "width": 640, "height": 420},
                                "fullurl": "https://zh.wikipedia.org/wiki/Bad",
                            },
                            "2": {
                                "index": 2,
                                "title": "惠斯通电桥",
                                "thumbnail": {"source": img_url_good, "width": 640, "height": 420},
                                "fullurl": "https://zh.wikipedia.org/wiki/%E6%83%A0%E6%96%AF%E9%80%9A%E7%94%B5%E6%A1%A5",
                            },
                        }
                    }
                },
            )
        if "commons.wikimedia.org/w/api.php" in url:
            return _FakeResp(status_code=200, url=url, json_data={"query": {"pages": {}}})
        if url == img_url_bad_redir:
            # 模拟重定向落到非白名单域，应被二次核验拦截
            return _FakeResp(
                status_code=200,
                url="https://evil-cdn.example.com/hijack.png",
                content=png_bytes,
                headers={"content-type": "image/png"},
            )
        if url == img_url_good:
            return _FakeResp(
                status_code=200,
                url=img_url_good,
                content=png_bytes,
                headers={"content-type": "image/png", "content-length": str(len(png_bytes))},
            )
        return _FakeResp(status_code=404, url=url)

    monkeypatch.setattr(net_guard, "safe_request", _fake_safe_request)

    res1 = asyncio.run(ve.search_visual_examples("惠斯通电桥", en_query="Wheatstone bridge", limit=2))
    assert res1["ok"] is True
    assert res1["cached"] is False
    assert len(res1["items"]) == 1
    it = res1["items"][0]
    cid = it["cache_id"]
    assert it["url"] == f"/api/media/visual-cache/{cid}"
    assert "http" not in it["url"]
    assert (config.data_dir() / "visual_cache" / f"{cid}.png").is_file()

    # 第二次同查询直接命中 7 天本地查询缓存，0 网络调用
    prev_calls = len(calls)
    res2 = asyncio.run(ve.search_visual_examples("惠斯通电桥", en_query="Wheatstone bridge", limit=2))
    assert res2["ok"] is True
    assert res2["cached"] is True
    assert len(calls) == prev_calls

    # B2: FastAPI 端点读取、安全响应头、路径穿越拦截与 404
    client = TestClient(app)
    r_ok = client.get(f"/api/media/visual-cache/{cid}")
    assert r_ok.status_code == 200
    assert r_ok.content == png_bytes
    assert r_ok.headers.get("x-content-type-options") == "nosniff"
    assert "immutable" in (r_ok.headers.get("cache-control") or "")
    assert "default-src 'none'" in (r_ok.headers.get("content-security-policy") or "")

    r_bad = client.get("/api/media/visual-cache/bad_id_not_hex!")
    assert r_bad.status_code == 400
    assert r_bad.json().get("error_code") == "ERR_MEDIA_PATH_BLOCKED"

    r_short = client.get("/api/media/visual-cache/abcdef")
    assert r_short.status_code == 400
    assert r_short.json().get("error_code") == "ERR_MEDIA_PATH_BLOCKED"

    r_missing = client.get("/api/media/visual-cache/" + "a" * 32)
    assert r_missing.status_code == 404
    assert r_missing.json().get("error_code") == "ERR_FILE_NOT_FOUND"

    # LRU 清理验证：写入 3 份缓存，上限设为 2 时自动淘汰最旧的 1 份
    cdir = ve.visual_cache_dir()
    base_ts = time.time() - 100
    created_ids = []
    for i in range(3):
        fake_id = f"{i:032x}"
        p_img = cdir / f"{fake_id}.png"
        p_meta = cdir / f"{fake_id}.json"
        p_img.write_bytes(_fake_png_bytes(f"lru-{i}".encode()))
        p_meta.write_text(json.dumps({"cache_id": fake_id, "mime": "image/png", "ext": ".png"}), encoding="utf-8")
        os.utime(p_meta, (base_ts + i * 10, base_ts + i * 10))
        created_ids.append(fake_id)
    ve._lru_prune_cache(cdir, max_files=2)
    remaining_metas = [p.stem for p in cdir.glob("*.json") if p.name != "_queries.json"]
    assert len(remaining_metas) == 2
    assert created_ids[0] not in remaining_metas
    assert not (cdir / f"{created_ids[0]}.png").exists()


def test_03_search_visual_example_hot_tool_and_prompts_spec():
    """B3+§5.1: search_visual_example 固定静态热工具注册、0 动态 enum、跨轮字节恒等、合规 UA 与三语 figure/presets/markers 规范。"""
    from app.harness import prompts, protocol, tools, visual_examples as ve

    assert "https://github.com/knowweave" in ve._USER_AGENT
    assert "search_visual_example" in tools.READ_ONLY_TOOLS
    assert "search_visual_example" not in protocol.COLD_TOOL_CATALOG

    # progressive_b / strict_schema_c / hybrid_bc 均包含固定静态热工具 search_visual_example，0 动态 enum，序列化字节 100% 稳定
    baseline = tools.specs()
    for pm in ("progressive_b", "strict_schema_c", "hybrid_bc"):
        top_specs_1 = protocol.build_protocol_tool_specs(pm, mode="chat", baseline_specs=baseline, denied_names=set())
        top_specs_2 = protocol.build_protocol_tool_specs(pm, mode="chat", baseline_specs=baseline, denied_names=set())
        assert len(top_specs_1) < 12
        top_names = {t.name for t in top_specs_1}
        assert "search_visual_example" in top_names
        assert "discover_extra_tools" in top_names
        sv = next(t for t in top_specs_1 if t.name == "search_visual_example")
        assert set(sv.parameters["properties"].keys()) == {"query", "en_query", "limit"}
        assert "enum" not in json.dumps(sv.parameters, ensure_ascii=False)
        assert json.dumps([t.__dict__ for t in top_specs_1], sort_keys=True, ensure_ascii=False) == json.dumps(
            [t.__dict__ for t in top_specs_2], sort_keys=True, ensure_ascii=False
        )

    # 三语统一 BLOCK_SPEC 均包含 figure、presets 与 markers 引导，且引导直接调用 search_visual_example
    for spec_txt in (prompts.BLOCK_SPEC, prompts.BLOCK_SPEC_COMPACT, prompts._BLOCK_SPEC_EN, prompts._BLOCK_SPEC_JA):
        assert "```figure" in spec_txt
        assert "presets" in spec_txt
        assert "markers" in spec_txt
        assert "search_visual_example" in spec_txt
        assert "经 `discover_extra_tools` 调用 `search_visual_example`" not in spec_txt

    # 纯断网下调用工具返回平滑回退说明
    client = TestClient(app)
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
    try:
        tctx = tools.ToolContext(session_id="s_off", run_id="r_off", mode="chat")
        out = asyncio.run(tools.execute("search_visual_example", {"query": "红黑树"}, tctx))
        assert "断网" in out or "plot" in out
    finally:
        client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": False}})


def test_04_teaching_style_prefs_defaults_clamp_and_incremental_save():
    """B4+B5: 默认风格返回空串零回退、4000 字截断、增量 PUT 保护 profile 不被抹除、远端白名单齐全。"""
    from app.harness import prompts

    # 1) 全默认零字输出（保证老用户与 eval_suite 零偏移）
    defaults = config.get_teaching_style_prefs()
    assert defaults["base_style"] == "guided"
    assert defaults["reference_saved_memories"] is True
    assert defaults["reference_chat_history"] is True
    assert prompts.build_teaching_style_section(defaults, lang_code="zh-CN") == ""
    assert prompts.build_teaching_style_section(defaults, lang_code="en") == ""
    assert prompts.build_teaching_style_section(defaults, lang_code="ja") == ""

    # 2) 非默认三语提示词与 4000 字截断
    long_instr = "多用反例检验。" * 1000
    ts = config.TeachingStylePrefs(
        base_style="direct",
        warmth="less",
        guidance="more",
        structure="more",
        visual_examples="more",
        custom_instructions=long_instr,
    )
    assert len(ts.custom_instructions) == 4000
    zh_blk = prompts.build_teaching_style_section(ts.model_dump(), lang_code="zh-CN")
    en_blk = prompts.build_teaching_style_section(ts.model_dump(), lang_code="en")
    ja_blk = prompts.build_teaching_style_section(ts.model_dump(), lang_code="ja")
    assert "个性化教学风格偏好" in zh_blk and "<user_custom_instructions>" in zh_blk
    assert "Personal Teaching Style Preferences" in en_blk and "Direct & High-Efficiency" in en_blk
    assert "個別指導スタイル設定" in ja_blk and "要点直結" in ja_blk

    # 3) 远端安全同步白名单登记完整
    expected_keys = {
        "base_style",
        "warmth",
        "guidance",
        "structure",
        "visual_examples",
        "custom_instructions",
        "reference_saved_memories",
        "reference_chat_history",
    }
    assert expected_keys.issubset(preferences.REMOTE_SAFE_PREF_KEYS.get("teaching_style", frozenset()))

    # 4) API 增量保存仅更新 teaching_style，绝不碰已保存 profile 与 onboarded
    client = TestClient(app)
    r_init = client.put(
        "/api/system/preferences",
        json={
            "profile": {
                "display_name": "小陈",
                "stage": "undergrad",
                "major": "计算机科学与技术",
                "onboarded": True,
            }
        },
    )
    assert r_init.status_code == 200
    r_ts = client.put(
        "/api/system/preferences",
        json={
            "teaching_style": {
                "base_style": "rigorous",
                "structure": "more",
                "custom_instructions": "每个定理先写适用前提再证明",
                "reference_chat_history": False,
            }
        },
    )
    assert r_ts.status_code == 200
    got = client.get("/api/system/preferences").json()
    assert got["profile"]["display_name"] == "小陈"
    assert got["profile"]["major"] == "计算机科学与技术"
    assert got["profile"]["onboarded"] is True
    assert got["teaching_style"]["base_style"] == "rigorous"
    assert got["teaching_style"]["structure"] == "more"
    assert got["teaching_style"]["custom_instructions"] == "每个定理先写适用前提再证明"
    assert got["teaching_style"]["reference_saved_memories"] is True
    assert got["teaching_style"]["reference_chat_history"] is False


def test_05_kv_cache_v2_mid_session_style_update_and_quick_toggles(monkeypatch):
    """B5: 会话中途修改个性化风格与拨动快捷开关，static_prefix_sha256 与 tools 100% 恒定，变化严格走动态层。"""
    from app.harness import agent, context as ctxeng, replay, seed, sessions

    seed.seed()
    client = TestClient(app)
    client.put(
        "/api/system/preferences",
        json={"teaching_style": config.TeachingStylePrefs().model_dump()},
    )
    ctxeng.invalidate_all()

    cap = replay.ReplayCaptureProvider([
        {"assistant": "第 1 轮：先从物理直觉切入二阶阻尼系统。"},
        {"assistant": "第 2 轮：按你的新风格，我们用小步启发和参数曲线来看欠阻尼振荡。"},
        {"assistant": "第 3 轮：继续巩固临界阻尼的判别条件。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="KV风格冻结测试", mode="chat", memory_strategy="v0")
    sid = sess["id"]

    evs1 = _collect_events(lambda: agent.run_turn(sid, "讲讲二阶阻尼响应的基本概念"))
    u1 = next(e for e in evs1 if e.get("type") == "usage")

    # 会话中途修改个性化教学风格，并在第 2 轮同时开启两个本轮快捷开关
    r_upd = client.put(
        "/api/system/preferences",
        json={
            "teaching_style": {
                "base_style": "rigorous",
                "guidance": "more",
                "custom_instructions": "所有公式必须标明阻尼比取值区间",
            }
        },
    )
    assert r_upd.status_code == 200
    evs2 = _collect_events(
        lambda: agent.run_turn(
            sid,
            "帮我直观对比欠阻尼和过阻尼",
            quick_toggles={"guided_learning": True, "visual_examples": True},
        )
    )
    u2 = next(e for e in evs2 if e.get("type") == "usage")

    # 第 3 轮风格保持不变、关闭快捷开关
    evs3 = _collect_events(lambda: agent.run_turn(sid, "那临界阻尼有什么工程意义"))
    u3 = next(e for e in evs3 if e.get("type") == "usage")

    assert len(cap.captured_requests) == 3
    r1, r2, r3 = cap.captured_requests

    # 1) 三轮 static_prefix_sha256 与 tools 100% 字节恒等
    assert u1["static_prefix_sha256"] == u2["static_prefix_sha256"] == u3["static_prefix_sha256"]
    assert r1.system == r2.system == r3.system
    assert json.dumps([t.__dict__ for t in (r1.tools or [])], sort_keys=True, ensure_ascii=False) == json.dumps(
        [t.__dict__ for t in (r2.tools or [])], sort_keys=True, ensure_ascii=False
    )
    assert json.dumps([t.__dict__ for t in (r2.tools or [])], sort_keys=True, ensure_ascii=False) == json.dumps(
        [t.__dict__ for t in (r3.tools or [])], sort_keys=True, ensure_ascii=False
    )

    # 2) 第 2 轮动态层包含 1 次风格变更覆写 + 本轮快捷开关，静态层零泄露
    assert "所有公式必须标明阻尼比取值区间" not in (r2.system or "")
    assert "[个性化教学风格更新]" in (r2.system_dynamic or "")
    assert "所有公式必须标明阻尼比取值区间" in (r2.system_dynamic or "")
    assert "<quick_toggles>" in (r2.system_dynamic or "")
    assert "引导学" in (r2.system_dynamic or "")
    assert "配事例图" in (r2.system_dynamic or "")

    # 3) 第 3 轮未再变更风格且快捷开关已关，不再重复下发风格覆写与快捷开关
    assert "[个性化教学风格更新]" not in (r3.system_dynamic or "")
    assert "<quick_toggles>" not in (r3.system_dynamic or "")


def test_06_memory_and_history_master_switches_off(monkeypatch):
    """B5: 关闭「参考已保存记忆」与「参考历史对话记录」后，不读不写记忆、隐藏 memory 工具、禁用跨会话检索。"""
    from app.harness import agent, context as ctxeng, replay, seed, sessions, tools

    seed.seed()
    # 预先写入一条长期记忆和一条过去会话消息
    db.insert(
        "memory_items",
        {
            "id": db.new_id(),
            "strategy": "v6",
            "kind": "core",
            "content": "秘密偏好：用户非常喜欢用电路类比理解算法",
            "importance": 0.95,
            "created": db.now(),
            "updated": db.now(),
        },
    )
    past = sessions.create_session(title="历史探讨", mode="chat", memory_strategy="v6")
    sessions.add_message(past["id"], "user", "这里有一条独特的哈希碰撞排查技巧需要记住")

    client = TestClient(app)
    client.put(
        "/api/system/preferences",
        json={
            "teaching_style": {
                "reference_saved_memories": False,
                "reference_chat_history": False,
            }
        },
    )
    ctxeng.invalidate_all()

    before_mem_cnt = db.q1("SELECT COUNT(*) AS n FROM memory_items")["n"]

    cap = replay.ReplayCaptureProvider([
        {"assistant": "好的，我们直接讨论虚拟内存和分段的区别。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    cur_sess = sessions.create_session(title="记忆关闭验证", mode="chat", memory_strategy="v6")
    evs = _collect_events(
        lambda: agent.run_turn(cur_sess["id"], "我的长期目标是明年考研408，我总是混淆虚拟内存和分段，请讲讲区别")
    )
    ctx_ev = next(e for e in evs if e.get("type") == "context")
    assert ctx_ev["report"]["memory_disabled"] is True

    req = cap.captured_requests[0]
    assert "秘密偏好" not in (req.system or "")
    assert "秘密偏好" not in (req.system_dynamic or "")
    assert "</study_memory>" not in (req.system or "")
    assert "</frozen_memory>" not in (req.system or "")
    assert "</memory>" not in (req.system_dynamic or "")
    assert ctx_ev["report"]["frozen_prefix"]["frozen_memory_tokens"] == 0
    assert ctx_ev["report"]["tokens"]["memory"] == 0
    tool_names = {t.name for t in (req.tools or [])}
    assert "memory" not in tool_names

    # 高信号输入在关闭记忆总控后仍 0 新增 memory_items
    after_mem_cnt = db.q1("SELECT COUNT(*) AS n FROM memory_items")["n"]
    assert after_mem_cnt == before_mem_cnt

    # 关闭「参考历史对话记录」后，search_past_sessions 直接返回温和说明，不泄露历史原文
    tctx = tools.ToolContext(session_id=cur_sess["id"], run_id="r_hist", mode="chat")
    hist_res = asyncio.run(tools.execute("search_past_sessions", {"query": "哈希碰撞"}, tctx))
    assert "参考历史对话记录" in hist_res
    assert "独特的哈希碰撞排查技巧" not in hist_res


def test_07_incognito_session_full_zero_side_effects(monkeypatch):
    """B6: 临时无痕对话全链路零读写副作用（不读画像/记忆/错题、不入 FTS、拦截写工具、跳过图谱/计划/判分落库）。"""
    from app.graph import graph
    from app.harness import agent, context as ctxeng, replay, seed, sessions
    from app.learn import exercises, learner

    seed.seed()
    client = TestClient(app)
    client.put(
        "/api/system/preferences",
        json={
            "profile": {"display_name": "老王", "major": "物理学", "onboarded": True},
            "teaching_style": {"reference_saved_memories": True, "reference_chat_history": True},
        },
    )
    db.insert(
        "memory_items",
        {
            "id": db.new_id(),
            "strategy": "v6",
            "kind": "core",
            "content": "私人记忆：老王对拉格朗日乘子法有阴影",
            "importance": 0.95,
            "created": db.now(),
            "updated": db.now(),
        },
    )
    c_seed = asyncio.run(graph.upsert_concept("测试无痕隔离概念", subject="计算机"))
    qset = exercises.create_set("隔离题集", "计算机")
    q_item = exercises.add_question(
        qset["id"],
        "下列哪项用于加速虚拟地址到物理地址的转换？",
        "choice",
        ["A. TLB 快表", "B. 磁盘交换区", "C. 中断向量表", "D. DMA 控制器"],
        "A",
        "TLB 是页表的高速缓存。",
        [c_seed["name"]],
        0.5,
    )
    ctxeng.invalidate_all()

    # 1) 创建无痕会话
    r_incog = client.post("/api/chat/sessions", json={"incognito": True})
    assert r_incog.status_code == 200
    incog = r_incog.json()
    incog_sid = incog["id"]
    assert incog["title"] == "临时无痕对话"
    assert (incog.get("meta") or {}).get("incognito") is True
    assert sessions.is_incognito_session(incog_sid) is True
    # 不参与 find_active_session 复用
    assert sessions.find_active_session(title="临时无痕对话") is None

    def _counts():
        return {
            "memory_items": db.q1("SELECT COUNT(*) AS n FROM memory_items")["n"],
            "concepts": db.q1("SELECT COUNT(*) AS n FROM concepts")["n"],
            "concept_events": db.q1("SELECT COUNT(*) AS n FROM concept_behavior_events")["n"],
            "parking": db.q1("SELECT COUNT(*) AS n FROM parking")["n"],
            "wrong_book": db.q1("SELECT COUNT(*) AS n FROM wrong_book")["n"],
            "review_cards": db.q1("SELECT COUNT(*) AS n FROM review_cards")["n"],
            "attempts": db.q1("SELECT COUNT(*) AS n FROM attempts")["n"],
            "questions": db.q1("SELECT COUNT(*) AS n FROM questions")["n"],
            "incog_fts": db.q1("SELECT COUNT(*) AS n FROM messages_fts WHERE session_id=?", (incog_sid,))["n"],
        }

    before = _counts()

    # 2) 在无痕会话内执行对话，模型尝试调用多个写状态工具并输出 prereq 块
    cap = replay.ReplayCaptureProvider([
        {
            "tool_calls": [
                {"id": "tc_p1", "name": "add_to_parking", "arguments": {"name": "无痕超纲词", "reason": "测试"}},
                {"id": "tc_p2", "name": "adjust_today_plan", "arguments": {"action": "prioritize", "target": "虚拟内存"}},
                {"id": "tc_p3", "name": "adapt_teaching_habit", "arguments": {"instruction": "永远先画图"}},
            ]
        },
        {
            "assistant": (
                "这是一次临时无痕讲解，不会污染你的长期记录。\n\n"
                "```prereq\n"
                '{"topic":"页面置换算法","weak_prereqs":[{"name":"无痕前置概念","reason":"需复习"}]}\n'
                "```"
            )
        },
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    evs = _collect_events(
        lambda: agent.run_turn(incog_sid, "无痕暗号XYZ987：我的目标是考研408，总是混淆页表和快表")
    )
    ctx_ev = next(e for e in evs if e.get("type") == "context")
    assert ctx_ev["report"]["incognito"] is True
    assert ctx_ev["report"]["memory_disabled"] is True

    # 未读取个人画像与私人记忆
    req0 = cap.captured_requests[0]
    assert "老王" not in (req0.system or "")
    assert "拉格朗日乘子法有阴影" not in (req0.system or "")
    assert "拉格朗日乘子法有阴影" not in (req0.system_dynamic or "")
    assert "memory" not in {t.name for t in (req0.tools or [])}

    # 写状态工具全部被无痕护栏拦截
    tool_results = [e for e in evs if e.get("type") == "tool_result"]
    assert len(tool_results) == 3
    for tr in tool_results:
        assert "临时无痕对话" in tr["result"]

    # 未触发 daily_dirty 同步事件
    assert not any(e.get("type") == "daily_dirty" for e in evs)

    # 3) 无痕会话内随堂判分、随堂收录与信号上报均零落库
    grade_res = asyncio.run(exercises.grade(q_item["id"], "B", session_id=incog_sid))
    assert grade_res["correct"] is False
    assert grade_res["incognito"] is True
    assert grade_res["wrong_book"] is None

    save_res = exercises.save_chat_quiz(
        "无痕随堂题干：什么是缺页中断？",
        options=["A. 硬件故障", "B. 页面不在主存触发异常"],
        answer="B",
        user_answer="A",
        correct=False,
        session_id=incog_sid,
        add_to_wrong=True,
    )
    assert save_res["incognito"] is True
    assert save_res["skipped"] is True

    r_sig = client.post(
        f"/api/chat/sessions/{incog_sid}/signal",
        json={"kind": "confused", "concept": c_seed["name"], "value": 0.2},
    )
    assert r_sig.status_code == 200
    assert r_sig.json().get("incognito") is True

    # 4) 核实跨会话检索 0 命中且全部个人学习/记忆/错题/图谱表 0 新增
    assert sessions.search_past_sessions("无痕暗号XYZ987") == []
    after = _counts()
    assert after == before, f"Incognito session leaked writes: before={before}, after={after}"


def test_08_non_default_turn1_freeze_revert_and_remote_prefs_sync(monkeypatch):
    """B4+B5: 首轮非默认风格冻结进 static，中途恢复默认走单次 override 保 KV 前缀，且远端白名单补丁支持 teaching_style。"""
    from app.harness import agent, context as ctxeng, replay, seed, sessions

    seed.seed()
    res_sync = preferences.apply_remote_whitelisted_prefs_patch({
        "teaching_style": {
            "base_style": "encouraging",
            "warmth": "more",
            "custom_instructions": "每步结尾给一句鼓励",
            "reference_saved_memories": True,
            "reference_chat_history": True,
        }
    })
    assert res_sync["updated"] is True
    assert res_sync["rejected_keys"] == []
    assert config.get_teaching_style_prefs()["base_style"] == "encouraging"
    ctxeng.invalidate_all()

    cap = replay.ReplayCaptureProvider([
        {"assistant": "第 1 轮：做得很好！我们来拆解这个积分。"},
        {"assistant": "第 2 轮：已恢复温和引导风格，继续下一步。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="首轮非默认冻结与回退", mode="chat", memory_strategy="v0")
    sid = sess["id"]

    evs1 = _collect_events(lambda: agent.run_turn(sid, "讲一下分部积分法"))
    u1 = next(e for e in evs1 if e.get("type") == "usage")

    client = TestClient(app)
    r_reset = client.put(
        "/api/system/preferences",
        json={"teaching_style": config.TeachingStylePrefs().model_dump()},
    )
    assert r_reset.status_code == 200

    evs2 = _collect_events(lambda: agent.run_turn(sid, "再给一个例题"))
    u2 = next(e for e in evs2 if e.get("type") == "usage")

    r1, r2 = cap.captured_requests
    assert "每步结尾给一句鼓励" in (r1.system or "")
    assert r1.system == r2.system
    assert u1["static_prefix_sha256"] == u2["static_prefix_sha256"]
    assert "恢复默认温和引导教学风格" in (r2.system_dynamic or "")


def test_09_bing_cn_domestic_fallback_and_airgapped_zero_outbound(monkeypatch):
    """§5.1: Wikimedia/Wikipedia 返回 0 张有效图时自动走 Bing CN 兜底并安全落盘本地缓存；过滤水印/HTTP/小图；断网绝对 0 外联。"""
    import html as _html
    from app import net_guard
    from app.harness import visual_examples as ve

    client = TestClient(app)
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": False}})

    png_bytes = _fake_png_bytes(b"diff-amp-circuit-bing")
    good_img = "https://cdn.electronics-tutorials.example/diff_amp_schematic.png"
    wm_img = "https://media.istockphoto.com/diff_amp_watermark.png"
    http_img = "http://insecure.example.com/diff_amp.png"
    tiny_img = "https://cdn.electronics-tutorials.example/tiny_icon.png"

    def _m_tag(obj: dict) -> str:
        return f'<a class="iusc" m="{_html.escape(json.dumps(obj, ensure_ascii=False))}"></a>'

    bing_html = (
        _m_tag({"murl": wm_img, "t": "Watermark diagram", "purl": "https://istockphoto.com/x", "w": 800, "h": 600})
        + _m_tag({"murl": http_img, "t": "Insecure diagram", "purl": "https://example.com/x", "w": 800, "h": 600})
        + _m_tag({"murl": tiny_img, "t": "Tiny", "purl": "https://electronics-tutorials.example/t", "w": 80, "h": 60})
        + _m_tag({"murl": good_img, "t": "差分放大器电路原理图", "purl": "https://electronics-tutorials.example/diffamp", "w": 800, "h": 520})
    )

    seen_urls: list[str] = []

    class _FakeResp:
        def __init__(self, *, status_code=200, json_data=None, text="", content=b"", headers=None, url=""):
            self.status_code = status_code
            self._json = json_data
            self.text = text
            self.content = content
            self.headers = headers or {}
            self.url = url

        def json(self):
            return self._json

    async def _fake_safe_request(cli, method, url, **kwargs):
        seen_urls.append(url)
        assert kwargs.get("allow_lan") is False
        assert kwargs.get("allow_loopback") is False
        assert kwargs.get("check_airgapped") is True
        if "wikipedia.org" in url or "commons.wikimedia.org" in url:
            # 模拟主源超时/无图
            return _FakeResp(status_code=200, url=url, json_data={"query": {"pages": {}}})
        if "cn.bing.com/images/async" in url:
            return _FakeResp(status_code=200, url=url, text=bing_html)
        if url == good_img:
            return _FakeResp(
                status_code=200,
                url=good_img,
                content=png_bytes,
                headers={"content-type": "image/png", "content-length": str(len(png_bytes))},
            )
        return _FakeResp(status_code=404, url=url)

    monkeypatch.setattr(net_guard, "safe_request", _fake_safe_request)

    res = asyncio.run(ve.search_visual_examples("差分放大器原理图", en_query="differential amplifier", limit=2))
    assert res["ok"] is True
    assert len(res["items"]) == 1
    it = res["items"][0]
    assert it["url"].startswith("/api/media/visual-cache/")
    assert any("cn.bing.com/images/async" in u for u in seen_urls)
    assert good_img in seen_urls
    assert wm_img not in seen_urls
    assert http_img not in seen_urls
    assert tiny_img not in seen_urls

    # 校验通过本地安全端点可读回真图字节
    r_img = client.get(it["url"])
    assert r_img.status_code == 200
    assert r_img.content == png_bytes

    # 纯断网模式下绝对 0 出网（Wikimedia 与 Bing CN 均不触发）
    before_calls = len(seen_urls)
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
    try:
        res_off = asyncio.run(ve.search_visual_examples("未缓存新概念电路", limit=1))
        assert res_off["ok"] is False
        assert res_off["offline"] is True
        assert res_off["items"] == []
        assert len(seen_urls) == before_calls
    finally:
        client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": False}})


def test_10_visual_relevance_gif_baidu_and_timeout_budget(monkeypatch):
    """GIF 安全支持、双语相关性硬拦截、百度图源优先兜底、水印拦截与并行熔断超时控制。"""
    import httpx
    from app import net_guard
    from app.harness import tools, visual_examples as ve

    ve.reset_circuit_breaker()
    assert tools.TOOL_TIMEOUTS["search_visual_example"] == 20.0

    # 1) GIF 魔数支持与畸形/超限/MIME 伪装拦截
    gif89 = b"GIF89a" + b"\x10\x00\x10\x00" + b"\x00" * 200
    gif87 = b"GIF87a" + b"\x10\x00\x10\x00" + b"\x00" * 200
    assert ve._detect_safe_image_mime(gif89, "image/gif") == "image/gif"
    assert ve._detect_safe_image_mime(gif87, "image/gif; charset=binary") == "image/gif"
    assert ve._detect_safe_image_mime(b"GIF89a" + b"\x00" * 16, "image/gif") is None
    assert ve._detect_safe_image_mime(b"GIF89a" + b"\x00" * (6 * 1024 * 1024 + 32), "image/gif") is None
    assert ve._detect_safe_image_mime(gif89, "image/png") is None

    # 2) 严格主题相关性硬拒绝：真实翻车杂图全部严格 0.0 分
    for bad_title in (
        "京剧人物照片",
        "筷子简笔画分步绘制图示",
        "20个著名世界旅游胜地清单",
        "名侦探柯南",
        "18张电影海报设计赏析",
    ):
        assert ve._score_candidate_relevance(
            {"title": bad_title, "caption": bad_title, "image_url": "https://cdn.example/a.jpg"},
            "Dijkstra 示意图",
            "",
        ) == 0.0

    assert ve._score_candidate_relevance(
        {"title": "英特尔酷睿ultra 7 270k plus:d2d频率暴涨42.", "caption": "", "image_url": "https://cdn.example/cpu.jpg"},
        "Dijkstra 算法 示意图",
        "",
    ) == 0.0
    assert ve._score_candidate_relevance(
        {"title": "鐵道模型", "caption": "鐵道模型（维基百科（中文） 示例图）", "image_url": "https://upload.wikimedia.org/wikipedia/commons/1/12/HO_Layout_1.jpg"},
        "反相比例放大电路",
        "inverting amplifier op-amp circuit",
    ) == 0.0

    # 真实高相关候选全部稳定 > 0.0
    for good_dijk in (
        {"title": "Dijkstra Animation", "image_url": "https://upload.wikimedia.org/wikipedia/commons/5/57/Dijkstra_Animation.gif"},
        {"title": "dijkstra算法", "image_url": "https://img0.baidu.com/it/u=1.jpg"},
        {"title": "迪杰斯特拉算法(dijkstra算法详细步骤)", "image_url": "https://img1.baidu.com/it/u=2.jpg"},
        {"title": "MST and Dijkstra comparison - Shortest Paths Tree", "image_url": "https://cdn.example/mst.png"},
    ):
        assert ve._score_candidate_relevance(good_dijk, "Dijkstra 示意图", "") > 0.0

    for good_opamp in (
        {"title": "反相比例运算电路", "image_url": "https://img0.baidu.com/it/u=3.jpg"},
        {"title": "反向放大电路", "image_url": "https://img1.baidu.com/it/u=4.jpg"},
        {"title": "Op-Amp Inverting Amplifier", "image_url": "https://upload.wikimedia.org/wikipedia/commons/Op-Amp_Inverting_Amplifier.svg"},
    ):
        assert ve._score_candidate_relevance(good_opamp, "反相比例放大电路", "inverting amplifier op-amp circuit") > 0.0

    assert ve._score_candidate_relevance(
        {"title": "差分放大器电路原理图", "image_url": "https://cdn.example/diff_amp.png"},
        "差分放大器原理图",
        "differential amplifier",
    ) > 0.0
    assert ve._score_candidate_relevance(
        {"title": "惠斯通电桥", "image_url": "https://upload.wikimedia.org/wikipedia/commons/Wheatstone_bridge.png"},
        "惠斯通电桥",
        "Wheatstone bridge",
    ) > 0.0

    # 3) 水印域名与 CSDN x-oss-process 水印参数拦截
    assert ve._is_watermark_host("https://img.mksucai.com/pic/1.jpg")
    assert ve._is_watermark_host("https://i-blog.csdnimg.cn/a.png?x-oss-process=image/watermark,type_d3F5")
    assert not ve._is_watermark_host("https://img0.baidu.com/it/u=123456,789&fm=253&fmt=auto")

    # 4) 并行 Wikimedia 超时触发熔断 + 百度公开图源兜底（拒绝京剧毒图与水印，只缓存真 Dijkstra 图）+ 下轮熔断跳过 Wikimedia
    client = TestClient(app)
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": False}})
    dijk_gif = gif89 + b"dijkstra-anim-bytes"
    baidu_good_url = "https://img0.baidu.com/it/u=111222,333&fm=253&fmt=auto"
    baidu_poison_url = "https://img1.baidu.com/it/u=999888,777&fm=253&fmt=auto"
    baidu_wm_url = "https://i-blog.csdnimg.cn/dijk.png?x-oss-process=image/watermark,size_16"
    seen_calls: list[str] = []

    class _FakeResp:
        def __init__(self, *, status_code=200, json_data=None, content=b"", headers=None, url=""):
            self.status_code = status_code
            self._json = json_data
            self.content = content
            self.text = json.dumps(json_data, ensure_ascii=False) if json_data is not None else ""
            self.headers = headers or {}
            self.url = url

        def json(self):
            return self._json

    async def _fake_timeout_then_baidu(cli, method, url, **kwargs):
        seen_calls.append(url)
        if "wikipedia.org" in url or "commons.wikimedia.org" in url:
            await asyncio.sleep(0.10)
            raise httpx.ConnectTimeout("simulated wiki timeout")
        if "image.baidu.com/search/acjson" in url:
            return _FakeResp(
                status_code=200,
                url=url,
                json_data={
                    "data": [
                        {
                            "middleURL": baidu_poison_url,
                            "fromPageTitleEnc": "京剧人物照片高清壁纸",
                            "fromURLHost": "example.cn",
                            "width": 800,
                            "height": 600,
                        },
                        {
                            "middleURL": baidu_wm_url,
                            "fromPageTitleEnc": "Dijkstra 最短路径示意图",
                            "fromURLHost": "blog.csdn.net",
                            "width": 800,
                            "height": 500,
                        },
                        {
                            "middleURL": baidu_good_url,
                            "fromPageTitleEnc": "迪杰斯特拉算法(dijkstra算法详细步骤)",
                            "fromURLHost": "zhihu.com",
                            "width": 800,
                            "height": 520,
                        },
                        {},
                    ]
                },
            )
        if url == baidu_good_url:
            return _FakeResp(
                status_code=200,
                url=baidu_good_url,
                content=dijk_gif,
                headers={"content-type": "image/gif", "content-length": str(len(dijk_gif))},
            )
        return _FakeResp(status_code=404, url=url)

    monkeypatch.setattr(net_guard, "safe_request", _fake_timeout_then_baidu)
    try:
        t0 = time.monotonic()
        res1 = asyncio.run(ve.search_visual_examples("Dijkstra 示意图", en_query="Dijkstra algorithm", limit=1))
        elapsed = time.monotonic() - t0
        assert res1["ok"] is True
        assert len(res1["items"]) == 1
        assert res1["items"][0]["mime"] == "image/gif"
        assert res1["items"][0]["source"] == "百度公开图源"
        assert baidu_good_url in seen_calls
        assert baidu_poison_url not in seen_calls
        assert baidu_wm_url not in seen_calls
        assert elapsed < 0.28, f"Expected parallel Wikimedia calls (<0.28s), took {elapsed:.3f}s"

        # 校验 .gif 能经本机安全端点完整读回
        r_gif = client.get(res1["items"][0]["url"])
        assert r_gif.status_code == 200
        assert r_gif.headers.get("content-type", "").startswith("image/gif")
        assert r_gif.content == dijk_gif

        # 熔断器已开启：下一次新查询应跳过全部 Wikimedia 请求，直走百度兜底
        seen_calls.clear()
        res2 = asyncio.run(ve.search_visual_examples("Dijkstra 最短路径", en_query="Dijkstra shortest path", limit=1))
        assert res2["ok"] is True
        assert not any("wikipedia.org" in u or "commons.wikimedia.org" in u for u in seen_calls)
        assert any("image.baidu.com/search/acjson" in u for u in seen_calls)

        # 纯断网下 0 出网（连百度兜底也不触发）
        seen_calls.clear()
        client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
        res_air = asyncio.run(ve.search_visual_examples("Dijkstra 断网测试", limit=1))
        assert res_air["ok"] is False and res_air["offline"] is True
        assert seen_calls == []
    finally:
        client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": False}})
        ve.reset_circuit_breaker()


