"""验证借鉴 vibe-learning 集成的三大核心能力与上下文/防 Bug 护栏：
1. 普通对话零常驻上下文膨胀 + 按需触发分步白板技能；
2. 历史 SVG 缓存安全脱水（低于 65% 不破坏 KV 前缀，超阈值自动脱水省 90%+ token）；
3. 消息划词标黄持久化 API 及深度笔记自动纳入标黄重点；
4. 费曼复述可视化对比白板图输出。
"""
from __future__ import annotations

import asyncio


def test_stepboard_zero_bloat_on_normal_chat_and_ondemand_activation(client):
    from app.harness import prompts, seed

    seed.seed()
    persona = prompts.get_persona("assistant")
    hs_base = {"visual_level": 1, "strictness": "balanced", "extension": {"hops": 2, "branches": 2, "new_terms": 2, "difficulty_delta": 1}}
    # 普通自由对话 (visual=1) 静态前缀不塞 stepboard 长规范，零常驻 token 开销
    static_normal = prompts.build_static(
        persona=persona,
        mode="chat",
        hs=hs_base,
        skills=[],
        session_settings={"visual_level": 1},
    )
    assert "```stepboard" not in static_normal

    # 图解偏好=2 或 费曼模式 自动启用 stepboard 规范
    static_feyn = prompts.build_static(
        persona=persona,
        mode="feynman",
        hs=hs_base,
        skills=[],
        session_settings={"visual_level": 1},
    )
    assert "stepboard" in static_feyn

    # 普通对话中当学习者主动要求「边讲边画 / 白板图解」时，按需激活 visual 技能
    matched = prompts.active_skills("请用分步白板边讲边画讲一下补码")
    assert any(s["id"] == "visual" and "stepboard" in (s.get("instructions") or "") for s in matched)


def test_kv_safe_stepboard_dehydration(client):
    from app.harness import agent, sessions

    big_svg = '<svg viewBox="0 0 600 320">' + ("<rect x='1' y='1' width='10' height='10'/>" * 120) + "</svg>"
    sb_msg = (
        "核心结论：补码把减法变成了同余加法。\n\n"
        "```stepboard\n"
        "title: 8 位补码表盘模型\n"
        "alt: 256 格表盘上 -1 与 255 重合\n"
        "steps: 建表盘 | 找逆元 | 算减法\n"
        f"{big_svg}\n"
        "```"
    )
    dehydrated = agent._dehydrate_stepboard_blocks(sb_msg)
    assert "<svg" not in dehydrated
    assert "8 位补码表盘模型" in dehydrated
    assert "256 格表盘上 -1 与 255 重合" in dehydrated
    assert len(dehydrated) < len(sb_msg) * 0.1

    # 缓存安全：当历史远低于预算 65% 时，load_history 绝不改写历史 SVG（保 KV 缓存前缀稳定）
    s = sessions.create_session(title="SVG 缓存测试", mode="chat")
    sessions.add_message(s["id"], "user", "画图讲补码")
    sessions.add_message(s["id"], "assistant", sb_msg)
    sessions.add_message(s["id"], "user", "继续讲 -128")
    sessions.add_message(s["id"], "assistant", "因为最高位带负权。")
    sessions.add_message(s["id"], "user", "再举个例子")
    msgs_small, _, _ = asyncio.run(agent.load_history(s, budget=16000, hs={"keep_tool_results": 1}))
    assert any("<svg" in (m.content or "") for m in msgs_small if m.role == "assistant")

    # 当历史超出预算 65%（小 budget 模拟），超出保留轮次的旧 SVG 自动脱水
    msgs_tight, _, _ = asyncio.run(agent.load_history(s, budget=1800, hs={"keep_tool_results": 1, "compact_threshold": 0.99}))
    ai_contents = [m.content or "" for m in msgs_tight if m.role == "assistant"]
    assert all("<svg" not in c for c in ai_contents)
    assert any("已展示分步白板图：8 位补码表盘模型" in c for c in ai_contents)


def test_message_highlights_api_and_summary_integration(client):
    from app.harness import session_end, sessions

    s = sessions.create_session(title="标黄持久化测试", mode="chat")
    sessions.add_message(s["id"], "user", "为什么补码没有负零？")
    ai_mid = sessions.add_message(s["id"], "assistant", "补码把 10000000 分配给了 -128，因此 256 个位模式实现了双射。")["id"]

    r = client.patch(
        f"/api/chat/messages/{ai_mid}/highlights",
        json={
            "highlights": [
                {"id": "hl_1", "text": "256 个位模式实现了双射", "color": "amber"},
                {"id": "hl_dup", "text": "256 个位模式实现了双射", "color": "amber"},
            ]
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert len(data["highlights"]) == 1

    saved = sessions.get_message(ai_mid)
    assert saved["meta"]["highlights"][0]["text"] == "256 个位模式实现了双射"

    dialog = session_end._build_dialog_with_attachments(sessions.list_messages(s["id"]))
    assert "学习者标黄重点：256 个位模式实现了双射" in dialog


def test_feynman_visual_contrast_mock(client):
    from app.harness import agent
    from app.providers.base import ChatRequest, Message

    req = ChatRequest(
        messages=[
            Message(role="user", content="我来用费曼法复述一下补码"),
            Message(role="user", content="我讲完了，请帮我检查"),
        ],
        purpose="feynman",
    )
    out = agent._mock_feynman(req)
    assert "```feynman" in out
    assert "```stepboard" in out
    assert 'data-step="2"' in out


def test_pinned_visual_skill_kv_cache_safe_and_triggers_stepboard(client):
    """通过输入栏显眼「分步白板」开关勾选 skills=['visual'] 后：
    1) 即使问题中不含“画图/白板”关键词，也会触发 skills_active 与 stepboard 白板输出；
    2) 开关切换绝不改变静态系统前缀，Turn 1 (关) -> Turn 2 (开) -> Turn 3 (关) 全程保持 prefix_hit=True！
    """
    import asyncio
    from app.harness import agent, sessions

    s = sessions.create_session(title="快捷技能KV缓存验证", mode="chat", model_id="mock")

    async def _run_three_turns():
        def _collect(gen):
            async def _go():
                evs = []
                async for ev in gen:
                    evs.append(ev)
                return evs
            return _go()

        ev1 = await _collect(agent.run_turn(s["id"], "什么是模运算逆元？", skills=[]))
        ev2 = await _collect(agent.run_turn(s["id"], "讲讲补码减法怎么转成加法", skills=["visual"]))
        ev3 = await _collect(agent.run_turn(s["id"], "再举一个小例子", skills=[]))
        return ev1, ev2, ev3

    ev1, ev2, ev3 = asyncio.run(_run_three_turns())

    # Turn 1：关闭分步白板 -> 不输出 stepboard
    txt1 = "".join(e.get("delta", "") for e in ev1 if e.get("type") == "text")
    assert "```stepboard" not in txt1

    # Turn 2：开启分步白板（问题不含画图词）-> 激活 visual、输出 stepboard 且静态前缀完全复用（prefix_reused=True）
    sk2 = [e for e in ev2 if e.get("type") == "skills_active"]
    assert sk2 and any(x.get("id") == "visual" for x in sk2[0].get("skills", []))
    txt2 = "".join(e.get("delta", "") for e in ev2 if e.get("type") == "text")
    assert "```stepboard" in txt2 and 'data-step="2"' in txt2
    usage2 = [e for e in ev2 if e.get("type") == "usage"][-1]
    assert usage2.get("prefix_reused") is True

    # Turn 3：关闭分步白板 -> 静态前缀依然 100% 复用（prefix_reused=True）且不输出 stepboard
    txt3 = "".join(e.get("delta", "") for e in ev3 if e.get("type") == "text")
    assert "```stepboard" not in txt3
    usage3 = [e for e in ev3 if e.get("type") == "usage"][-1]
    assert usage3.get("prefix_reused") is True
    # Turn 2 开启分步白板时，自动提升思考深度为 medium 以保障高质量 SVG 布局
    assert usage2.get("reasoning_effort") == "medium"


def test_visual_retell_two_diagram_contrast_mock(client):
    """学习者发起「复述检验」时，应输出「你讲的模型」与修正后完整模型两张对比白板。"""
    import asyncio
    from app.harness import agent, sessions

    s = sessions.create_session(title="复述检验对比测试", mode="chat", model_id="mock")

    async def _run():
        evs = []
        async for ev in agent.run_turn(
            s["id"],
            "复述检验：以下是我用自己的话复述补码，主要是连续性让减法能运算",
            skills=["visual"],
        ):
            evs.append(ev)
        return evs

    evs = asyncio.run(_run())
    txt = "".join(e.get("delta", "") for e in evs if e.get("type") == "text")
    assert txt.count("```stepboard") == 2
    assert "title: 你讲的模型" in txt
    assert "var(--r-contrast)" in txt and "var(--marker)" in txt


def test_thinking_budget_reserves_output_headroom():
    """开启 thinking_budget 时，max_tokens 必须至少留出 thinking_budget + 4096 空间，避免长白板 SVG 被腰斩。"""
    from app.providers.base import ChatRequest, Message
    from app.providers.openai_compat import OpenAICompatProvider

    prov = OpenAICompatProvider(
        {
            "id": "qwen-test",
            "name": "qwen3.8-flash",
            "provider": "openai",
            "model": "qwen3.8-flash",
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "context_window": 131072,
            "max_output": 8192,
            "extra": "{}",
        },
        "test-key",
    )
    req = ChatRequest(
        messages=[Message(role="user", content="请画分步白板")],
        system="sys",
        reasoning_effort="medium",
        max_tokens=8192,
        purpose="chat",
    )
    body = prov._body(req)
    assert body.get("thinking_budget") == 6144
    assert body.get("max_tokens", 0) >= 6144 + 4096
