"""会话快照回放器（Session Snapshot Replay）：用于对提示词组装、模式切换与上下文压缩做确定性回归验证。

从录制的 JSONL 会话脚本回放多轮真实 `agent.run_turn` 调用，捕获模型在每一轮实际看到的请求体
（包括 OpenAI 兼容端点与 Anthropic 原生端点的完整 wire payload），使前端改动与提示词/压缩改动解耦验证。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, AsyncIterator

from ..providers.anthropic import AnthropicProvider
from ..providers.base import ChatRequest, Provider, ToolCall, Usage
from ..providers.openai_compat import OpenAICompatProvider
from ..providers import registry
from ..util import count_tokens
from . import agent, seed, sessions


class ReplayCaptureProvider(Provider):
    """按录制脚本回放模型响应，并完整记录每一轮送往模型的 ChatRequest。"""

    def __init__(self, scripted_steps: list[dict[str, Any]]):
        super().__init__(
            {
                "id": "replay-capture",
                "name": "Replay Capture Model",
                "provider": "mock",
                "model": "replay-v1",
                "context_window": 128000,
                "max_output": 4096,
                "supports_cache": 1,
            },
            api_key="replay-key",
        )
        self._queue: list[dict[str, Any]] = list(scripted_steps)
        self.captured_requests: list[ChatRequest] = []

    def push_step(self, step: dict[str, Any]) -> None:
        self._queue.append(step)

    async def stream(self, req: ChatRequest) -> AsyncIterator[dict]:
        # 深拷贝消息快照，避免后续步骤修改列表引用影响断言
        from ..providers.base import Message
        snap_msgs = [
            Message(
                m.role,
                m.content,
                tool_calls=list(m.tool_calls) if m.tool_calls else None,
                tool_call_id=m.tool_call_id,
                name=m.name,
                images=list(m.images) if m.images else None,
                wire_context=m.wire_context,
            )
            for m in req.messages
        ]
        self.captured_requests.append(
            ChatRequest(
                messages=snap_msgs,
                system=req.system,
                system_dynamic=req.system_dynamic,
                tools=list(req.tools) if req.tools else None,
                temperature=req.temperature,
                max_tokens=req.max_tokens,
                json_mode=req.json_mode,
                purpose=req.purpose,
                reasoning_effort=req.reasoning_effort,
                context_window_override=req.context_window_override,
                session_id=req.session_id,
            )
        )
        step = self._queue.pop(0) if self._queue else {}
        reply_txt = str(step.get("assistant") or "已记录并继续推进。")
        raw_calls = step.get("tool_calls") or []
        if reply_txt:
            yield {"type": "text", "delta": reply_txt}
        for idx, tc in enumerate(raw_calls):
            yield {
                "type": "tool_call",
                "call": ToolCall(
                    tc.get("id") or f"replay_tc_{idx + 1}",
                    tc["name"],
                    tc.get("arguments") or {},
                ),
            }
        inp = count_tokens(req.full_system()) + sum(count_tokens(m.content or "") for m in snap_msgs)
        yield {"type": "usage", "usage": Usage(inp, count_tokens(reply_txt), 0)}
        yield {"type": "done", "stop_reason": "tool_use" if raw_calls else "end_turn"}


def make_capture_llm(capture_prov: ReplayCaptureProvider, task: str = "chat") -> registry.LLM:
    llm_handle = registry.LLM(capture_prov.model, task)
    llm_handle.provider = capture_prov
    return llm_handle


async def replay_recorded_session(
    source: str | Path | list[dict[str, Any]],
    *,
    hs_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """回放一段 JSONL 录制会话，返回每轮捕获的模型可见请求与渲染后的 OpenAI/Anthropic 请求体快照。"""
    if isinstance(source, Path) or (isinstance(source, str) and "\n" not in source and Path(source).is_file()):
        raw_lines = Path(source).read_text(encoding="utf-8").splitlines()
        records = [json.loads(ln) for ln in raw_lines if ln.strip()]
    elif isinstance(source, str):
        records = [json.loads(ln) for ln in source.splitlines() if ln.strip()]
    else:
        records = list(source)

    seed.seed()
    orig_hs = seed.settings()
    if hs_overrides:
        seed.update_settings(hs_overrides)

    oa_wire = OpenAICompatProvider(
        {
            "id": "oa-snap",
            "name": "oa-snap",
            "provider": "openai",
            "base_url": "https://api.openai.com/v1",
            "model": "gpt-4o",
            "context_window": 128000,
            "max_output": 4096,
        },
        "dummy-key",
    )
    an_wire = AnthropicProvider(
        {
            "id": "an-snap",
            "name": "an-snap",
            "provider": "anthropic",
            "base_url": "https://api.anthropic.com",
            "model": "claude-sonnet-4-5",
            "context_window": 200000,
            "max_output": 4096,
            "supports_cache": 1,
        },
        "dummy-key",
    )

    capture_prov = ReplayCaptureProvider([])
    orig_llm_by_id = agent.llm_by_id

    def _patched_llm_by_id(model_id: str | None, task: str = "chat"):
        if model_id == "replay-capture":
            return make_capture_llm(capture_prov, task)
        return orig_llm_by_id(model_id, task)

    agent.llm_by_id = _patched_llm_by_id
    sess: dict[str, Any] | None = None
    turn_snapshots: list[dict[str, Any]] = []
    try:
        for rec in records:
            kind = rec.get("kind") or "turn"
            if kind == "session":
                sess = sessions.create_session(
                    title=rec.get("title") or "回放会话",
                    mode=rec.get("mode") or "tutor",
                    persona_id=rec.get("persona_id"),
                    model_id="replay-capture",
                    memory_strategy=rec.get("memory_strategy") or "v0",
                    topic=rec.get("topic"),
                    settings=rec.get("settings") or {},
                )
            elif kind == "mode_switch":
                if sess is None:
                    from ..errors import DomainValueError
                    raise DomainValueError("ERR_REPLAY_SESSION_MISSING")
                sess = sessions.update_session(sess["id"], {"mode": rec["mode"]})
            elif kind == "turn":
                if sess is None:
                    sess = sessions.create_session(title="回放会话", mode="tutor", model_id="replay-capture", memory_strategy="v0")
                steps = rec.get("steps") or [{"assistant": rec.get("assistant") or "好的，我们继续。", "tool_calls": rec.get("tool_calls")}]
                for st in steps:
                    capture_prov.push_step(st)
                before_idx = len(capture_prov.captured_requests)
                events: list[dict[str, Any]] = []
                async for ev in agent.run_turn(sess["id"], rec["user"], skills=rec.get("skills")):
                    events.append(ev)
                turn_reqs = capture_prov.captured_requests[before_idx:]
                req0 = turn_reqs[0]
                turn_snapshots.append({
                    "turn": len(turn_snapshots) + 1,
                    "user": rec["user"],
                    "mode": sessions.get_session(sess["id"])["mode"],
                    "events": events,
                    "compacted": any(e.get("type") == "compacted" for e in events),
                    "request": req0,
                    "all_step_requests": turn_reqs,
                    "openai_body": oa_wire._body(req0),
                    "anthropic_body": an_wire._body(req0),
                })
        return {
            "session": sessions.get_session(sess["id"]) if sess else None,
            "turns": turn_snapshots,
        }
    finally:
        agent.llm_by_id = orig_llm_by_id
        seed.update_settings(orig_hs)
