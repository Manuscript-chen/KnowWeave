"""Regression tests for the 5 user-reported UX & data-integrity fixes:
1. Today mainline rerouting stays richly populated (follows downstream prereqs + same-subject + consolidation)
   without leaking old-major blocks; deleted goals & dismissed learning paths stay removed; code-identifier noise filtered.
2. Media sample micro-lessons auto-deduplicate empty duplicates, enrich offline with chapters/notes/mindmap,
   and stay gone once deleted.
3. AI thinking traces persist up to 32,000 chars (including thinking_ms and Anthropic/OpenAI reasoning variants)
   and never disappear on reload.
"""
from __future__ import annotations

import asyncio
import json

from app import db
from app.graph import graph
from app.harness import agent, sessions
from app.learn import planner
from app.media import lessons as media_lessons
from app.providers.base import ChatRequest, Message, Usage


def _run(coro):
    return asyncio.run(coro)


def test_today_mainline_reroute_never_empty_single_block_and_respects_major_boundary(client):
    """Cross-subject chat reroute follows downstream prereq / same-subject concepts or adds focused
    consolidation so Today mainline has >=2 focused blocks while never pulling back old-major blocks."""
    # Preset old major goal
    g = client.post(
        "/api/learn/goals",
        json={
            "title": "计算机核心课程",
            "daily_minutes": 120,
            "concepts": ["操作系统", "计算机网络"],
        },
    )
    assert g.status_code == 200
    p0 = client.get("/api/learn/plan").json()
    assert len(p0["blocks"]) >= 2

    # Create a new topic with a downstream prereq neighbor in Digital Logic
    c1 = _run(graph.upsert_concept("二进制与十六进制转换", "数字逻辑", "进制位权换算", status="learning"))
    c2 = _run(graph.upsert_concept("二进制补码与数值表示", "数字逻辑", "有符号数补码与溢出判定", status="new"))
    graph.add_link(c1["id"], c2["id"], "prereq", "补码依赖进制换算", confirmed=True)

    sess = sessions.create_session(title="学习 · 二进制与十六进制转换", mode="tutor", topic="二进制与十六进制转换")
    sessions.add_message(sess["id"], "user", "请讲讲二进制和十六进制怎么快速转换")
    sessions.add_message(sess["id"], "assistant", "每 4 位二进制对应 1 位十六进制。")
    planner.record_chat_activity(sess["id"], topic="二进制与十六进制转换", concept_ids=[c1["id"]])

    p1 = client.get("/api/learn/plan").json()
    unfinished = [b for b in p1["blocks"] if not b.get("done")]
    titles = [b["title"] for b in unfinished]
    assert len(unfinished) >= 2, f"Expected >=2 focused blocks after reroute, got: {titles}"
    assert any("二进制与十六进制转换" in t for t in titles)
    assert any("二进制补码与数值表示" in t for t in titles)
    assert not any("操作系统" in t or "计算机网络" in t for t in titles)

    # Even for a brand-new topic with zero graph neighbors, rerouting adds a focused consolidation block (>=2 blocks)
    sess2 = sessions.create_session(title="学习 · 拉丁语变格", mode="tutor", topic="拉丁语变格")
    sessions.add_message(sess2["id"], "user", "讲讲拉丁语第一变格法")
    sessions.add_message(sess2["id"], "assistant", "第一变格法多为阴性名词。")
    planner.record_chat_activity(sess2["id"], topic="拉丁语变格")
    p2 = client.get("/api/learn/plan").json()
    unf2 = [b for b in p2["blocks"] if not b.get("done")]
    titles2 = [b["title"] for b in unf2]
    assert len(unf2) >= 2, f"Expected consolidation block for solo focus topic, got: {titles2}"
    assert any("复述与巩固：拉丁语变格" in t for t in titles2)
    assert not any("操作系统" in t or "计算机网络" in t for t in titles2)


def test_deleted_learning_paths_and_goals_stay_gone_and_eval_noise_filtered(client):
    """DELETE /api/learn/learning-paths/{id} persists across reload, deleting an untouched goal hides
    its orphan learning path, and eval_* snake_case identifier noise never appears as a track."""
    c_real = _run(graph.upsert_concept("卡诺图化简", "数字逻辑", "相邻最小项合并", status="learning"))
    c_noise = _run(graph.upsert_concept("eval_prefix_sha256", "通用", "internal eval token", status="learning"))
    graph.record_concept_event(c_real["id"], "dialogue_learning", {"source": "chat"})
    graph.record_concept_event(c_noise["id"], "dialogue_learning", {"source": "eval"})

    lp0 = client.get("/api/learn/learning-paths").json()
    track_names = [t["name"] for t in lp0["tracks"]]
    assert any("卡诺图" in nm for nm in track_names)
    assert not any("eval_prefix_sha256" in nm for nm in track_names)

    # Dismissing the learning path hides it persistently
    r_del = client.delete(f"/api/learn/learning-paths/{c_real['id']}")
    assert r_del.status_code == 200
    assert r_del.json()["ok"] is True
    lp1 = client.get("/api/learn/learning-paths").json()
    assert not any(t["id"] == c_real["id"] for t in lp1["tracks"])

    # Creating a goal with untouched concepts and deleting that goal must NOT leave orphan paths behind
    c_goal_only = _run(graph.upsert_concept("离散傅里叶骨架", "信号处理", "目标占位", status="learning", source_origin="goal"))
    g = client.post(
        "/api/learn/goals",
        json={"title": "信号处理目标", "daily_minutes": 60, "concepts": [c_goal_only["name"]]},
    ).json()
    lp_with_goal = client.get("/api/learn/learning-paths").json()
    assert any(t["id"] == c_goal_only["id"] for t in lp_with_goal["tracks"])

    r_dg = client.delete(f"/api/learn/goals/{g['id']}")
    assert r_dg.status_code == 200
    lp_after_dg = client.get("/api/learn/learning-paths").json()
    assert not any(t["id"] == c_goal_only["id"] for t in lp_after_dg["tracks"])


def test_media_sample_lessons_dedupe_enrich_offline_and_stay_deleted(client):
    """Duplicate empty sample micro-lessons auto-collapse to 1 enriched lesson, repeat sample upload
    is idempotent, and deleting the sample keeps the list clean without recreating it."""
    sample_title = media_lessons.SAMPLE_LESSON_TITLE
    sample_sub = (
        "[00:00] 任何周期信号都可以拆解为不同频率正弦波的线性叠加。\n"
        "[00:45] 时域卷积对应频域相乘，这是线性时不变系统分析的基石。\n"
        "[01:30] 采样定理指出采样频率须大于信号最高频率的两倍，否则会发生频谱混叠。\n"
        "[02:15] 在嵌入式 DSP 中，常用快速傅里叶变换 FFT 将复杂度从 O(N^2) 降至 O(N log N)。"
    )
    segs = media_lessons.parse_subtitle_text(sample_sub)
    # Simulate 3 historical duplicate empty sample rows in DB
    for idx in range(3):
        media_lessons._insert_media_lesson(
            lid=f"ml_dup_{idx}",
            title=sample_title,
            source_type="transcript_only",
            segments=segs,
        )

    listed = client.get("/api/media/lessons").json()
    assert len(listed) == 1
    sample = listed[0]
    assert len(sample["chapters"]) == 4
    assert "graph TD" in sample["mindmap_mermaid"]
    assert "## [00:00]" in sample["notes_markdown"]
    assert len(sample["tags"]) >= 1

    # Re-uploading the sample returns the existing enriched lesson instead of creating a duplicate
    r_up = client.post("/api/media/upload", data={"title": sample_title, "transcript_text": sample_sub})
    assert r_up.status_code == 200
    assert r_up.json().get("deduped") is True
    assert len(client.get("/api/media/lessons").json()) == 1

    # Deleting the sample leaves 0 lessons and NEVER recreates it on subsequent list calls
    assert client.delete(f"/api/media/lessons/{sample['id']}").status_code == 200
    assert client.get("/api/media/lessons").json() == []


def test_agent_persists_long_thinking_trace_and_thinking_ms(client, monkeypatch):
    """Long thinking traces (>6000 chars, up to 32000 chars) are persisted in messages.meta.thinking
    with thinking_ms and returned by GET /api/chat/sessions/{id}/messages."""
    from app.providers import registry

    long_thought = ("分析边界条件与推导步骤：" + "x" * 240 + "\n") * 40  # ~10,000 chars > old 6000 cap
    real_llm = registry.llm_for("chat")

    async def _fake_stream(*args, **kwargs):
        yield {"type": "text", "delta": "<think>"}
        yield {"type": "text", "delta": long_thought}
        yield {"type": "text", "delta": "</think>\n\n"}
        yield {"type": "text", "delta": "最终清晰结论：使用二分查找即可。"}
        yield {"type": "usage", "usage": Usage(120, 80, 0)}
        yield {"type": "done", "stop_reason": "stop"}

    monkeypatch.setattr(real_llm, "stream", _fake_stream)
    monkeypatch.setattr(agent, "llm_for", lambda *a, **kw: real_llm)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: real_llm)

    sess = sessions.create_session(title="思考保存测试", mode="chat")

    async def _consume():
        evs = []
        async for ev in agent.run_turn(sess["id"], "请推导并给出结论"):
            evs.append(ev)
        return evs

    evs = _run(_consume())
    msgs = client.get(f"/api/chat/sessions/{sess['id']}/messages").json()
    ai_msgs = [m for m in msgs if m["role"] == "assistant"]
    assert len(ai_msgs) >= 1, f"No assistant msg saved; events={evs}"
    meta = ai_msgs[-1].get("meta") or {}
    saved_thinking = str(meta.get("thinking") or "")
    assert len(saved_thinking) > 8000, f"Expected full thinking trace >8000 chars, got {len(saved_thinking)}"
    assert int(meta.get("thinking_ms") or 0) >= 100
    assert "最终清晰结论" in ai_msgs[-1]["content"]
    assert "<think>" not in ai_msgs[-1]["content"]


def test_model_context_window_inference_upstream_extract_and_runtime_clamping(client, monkeypatch):
    """Per-model context window inference, upstream /models extraction, and backend runtime clamping
    ensure sessions never exceed the active model's own context length."""
    from app.harness import context as ctxeng
    from app.providers import registry
    from app.providers.openai_compat import OpenAICompatProvider

    # 1) Model family & explicit suffix inference
    assert registry._infer_model_context_window("moonshot-v1-8k") == 8000
    assert registry._infer_model_context_window("qwen3.5:4b") == 32000
    assert registry._infer_model_context_window("deepseek-chat") == 64000
    assert registry._infer_model_context_window("claude-sonnet-4") == 200000
    assert registry._infer_model_context_window("kimi-k2-0905") == 256000
    assert registry._infer_model_context_window("gpt-5") == 400000
    assert registry._infer_model_context_window("gemini-2.5-pro") == 1000000
    assert registry._infer_model_context_window("gemini-1.5-pro") == 2000000

    # 2) Upstream provider-reported context lengths take priority
    assert registry._extract_upstream_context_window({"id": "x", "context_length": 49152}) == 49152
    assert registry._extract_upstream_context_window({"id": "x", "inputTokenLimit": 1048576}) == 1048576
    assert registry._extract_upstream_context_window({"id": "x", "top_provider": {"context_length": 163840}}) == 163840

    # 3) Backend clamps oversized session context_window to the active model's native limit (e.g. 200K -> 32K)
    m32 = registry.save_model(
        {
            "id": "local_32k_test",
            "name": "Local 32K",
            "provider": "openai",
            "base_url": "https://example.invalid/v1",
            "model": "qwen3.5:4b",
            "context_window": 32000,
            "max_output": 4096,
        }
    )
    prov = OpenAICompatProvider(m32, "dummy-key")
    # ~29.5K tokens: fits inside 32K with ~2K output room; if 200K override were NOT clamped,
    # max_tokens would stay >= 4096 (4864 with Qwen3 thinking_budget). Clamping to 32K must reduce it < 3000.
    big_prompt = ("alpha beta gamma delta epsilon zeta eta theta " * 2850).strip()
    from app.util import count_tokens
    est_toks = count_tokens(big_prompt)
    assert 27000 <= est_toks <= 31000, f"Unexpected test prompt size: {est_toks}"
    req = ChatRequest(
        messages=[Message("user", big_prompt)],
        max_tokens=4096,
        context_window_override=200000,
    )
    body = prov._body(req)
    # Clamped to 32K model window instead of 200K override
    assert body["max_tokens"] <= max(1024, 32000 - est_toks)
    assert body["max_tokens"] < 3500

    sess = sessions.create_session(title="窗口钳制测试", mode="chat")
    sessions.update_session(
        sess["id"],
        {"model_id": "mock", "settings": {"context_window": 200000, "context_budget": 130000}},
    )
    captured_windows: list[int] = []
    orig_build = ctxeng.build

    async def _spy_build(session, query, *, mode, hs, model_window, **kw):
        captured_windows.append(int(model_window))
        return await orig_build(session, query, mode=mode, hs=hs, model_window=model_window, **kw)

    monkeypatch.setattr(ctxeng, "build", _spy_build)

    async def _run_turn_collect():
        evs = []
        async for ev in agent.run_turn(sess["id"], "测试窗口上限"):
            evs.append(ev)
        return evs

    evs = _run(_run_turn_collect())
    assert captured_windows and captured_windows[0] == 32000, f"Expected clamped 32000, got {captured_windows}"
    usage_ev = next((e for e in evs if e.get("type") == "usage"), None)
    assert usage_ev is not None and usage_ev["window_limit"] == 32000

