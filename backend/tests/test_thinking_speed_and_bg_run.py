"""Regression tests for thinking speed budgets and disconnect-resilient background chat runs."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.api import chat as chat_api
from app.providers.anthropic import AnthropicProvider
from app.providers.base import ChatRequest, Message
from app.providers.openai_compat import EFFORT_BUDGET_MAP, OpenAICompatProvider


def test_openai_compat_thinking_budgets_are_snappy_and_tighten_after_tools():
    assert EFFORT_BUDGET_MAP["low"] <= 1024
    assert EFFORT_BUDGET_MAP["medium"] <= 2560

    qwen_p = OpenAICompatProvider(
        {"id": "q1", "model": "qwen3-max", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "extra": "{}"},
        api_key="test",
    )
    req_default = ChatRequest(messages=[Message("user", "解释一下 B+ 树")], purpose="chat")
    b_default = qwen_p._body(req_default)
    assert b_default["enable_thinking"] is True
    assert b_default["thinking_budget"] <= 1024

    req_tool_followup = ChatRequest(
        messages=[
            Message("user", "SQL 为什么走全表扫描"),
            Message("tool", "ok", tool_call_id="tc1", name="search_kb"),
        ],
        purpose="chat",
        reasoning_effort="medium",
    )
    b_follow = qwen_p._body(req_tool_followup)
    assert b_follow["thinking_budget"] <= 768

    gem_p = OpenAICompatProvider(
        {"id": "g1", "model": "gemini-2.5-pro", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "extra": "{}"},
        api_key="test",
    )
    b_gem_default = gem_p._body(ChatRequest(messages=[Message("user", "SELECT * FROM S")], purpose="chat"))
    assert b_gem_default.get("reasoning_effort") == "low"

    b_gem_follow = gem_p._body(req_tool_followup)
    assert b_gem_follow.get("reasoning_effort") == "low"


def test_anthropic_thinking_budgets_tighten_and_cap_after_tools():
    ant = AnthropicProvider(
        {"id": "a1", "model": "claude-sonnet-4-5", "base_url": "https://api.anthropic.com", "extra": "{}"},
        api_key="test",
    )
    b_med = ant._body(
        ChatRequest(messages=[Message("user", "讲讲索引回表")], purpose="chat", reasoning_effort="medium")
    )
    assert b_med["thinking"]["budget_tokens"] == 2560

    b_follow = ant._body(
        ChatRequest(
            messages=[
                Message("user", "继续"),
                Message("tool", "result", tool_call_id="tu1", name="search_kb"),
            ],
            purpose="chat",
            reasoning_effort="high",
        )
    )
    assert b_follow["thinking"]["budget_tokens"] <= 1024


def test_detached_sse_run_survives_client_disconnect_and_replays_events():
    async def _run():
        completed = asyncio.Event()

        async def slow_gen():
            yield {"type": "run", "run_id": "run_bg_test_1"}
            await asyncio.sleep(0.02)
            yield {"type": "text", "delta": "<think>short thought</think>"}
            await asyncio.sleep(0.03)
            yield {"type": "text", "delta": "完整后台回答"}
            yield {"type": "done"}
            completed.set()

        resp = chat_api._sse(slow_gen(), session_id="sess_bg_1")
        it = resp.body_iterator
        first_chunk = await it.__anext__()
        assert "run_bg_test_1" in first_chunk
        # Simulate mobile WebView/browser disconnecting right after receiving run_id
        await it.aclose()

        # Detached task MUST continue running to completion!
        await asyncio.wait_for(completed.wait(), timeout=2.0)

        act = chat_api.get_session_active_run("sess_bg_1")
        assert act["run_id"] == "run_bg_test_1"
        assert act["done"] is True
        assert act["events_count"] == 4

        replayed = chat_api.poll_run_events("run_bg_test_1", after=1)
        assert replayed["found"] is True
        assert replayed["done"] is True
        assert replayed["next_cursor"] == 4
        assert [e["type"] for e in replayed["events"]] == ["text", "text", "done"]
        assert replayed["events"][1]["delta"] == "完整后台回答"

    asyncio.run(_run())


def test_cot_isolation_strips_variant_tags_orphan_closers_and_en_monologue():
    from app.harness.agent import _looks_like_cot_leak
    from app.util import strip_thinking

    assert strip_thinking("<thought>internal plan</thought>\n\n最终正文") == "最终正文"
    assert strip_thinking("<reasoning>step 1</reasoning>最终结论") == "最终结论"
    assert strip_thinking("orphan reasoning without opening tag</think>\n\n真正的答案") == "真正的答案"
    assert strip_thinking("orphan reasoning</thought>真正的答案2") == "真正的答案2"

    # Exact screenshot 1 third-person English CoT leak MUST be caught
    screenshot1_leak = (
        'User\'s question: "这个第一个是在叶子里面找 Sname 像 1115 的吗？然后这个星是什么意思 只能scan吗？"\n\n'
        "What they're asking about is Query 1: `SELECT * FROM S WHERE Sname LIKE '%g1115'`. Their questions:\n"
        "1. Does it search inside leaf nodes?\n"
        "2. What does `*` mean?\n"
        "3. Is scan the only option?\n\n"
        "Answer: Yes — since S is stored as a clustered index (B+ tree)..."
    )
    leaked, reason = _looks_like_cot_leak(screenshot1_leak)
    assert leaked is True and reason == "cot_en_third_person_leak"

    leaked_hdr, reason_hdr = _looks_like_cot_leak("Thinking Process:\n1. Understand the SQL query.\n2. Draft answer.")
    assert leaked_hdr is True and reason_hdr == "cot_explicit_header_leak"

    # Legitimate direct English/Chinese teaching answers MUST NOT be falsely flagged
    ok_en, _ = _looks_like_cot_leak("Yes — since table S uses a clustered B+ tree index, `LIKE '%g1115'` cannot seek from the root and must scan leaf pages.")
    ok_zh, _ = _looks_like_cot_leak("是的，因为前缀带 `%`，索引树无法做范围定位，只能顺着叶子页全扫。")
    assert ok_en is False
    assert ok_zh is False

