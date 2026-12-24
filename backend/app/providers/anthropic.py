"""Anthropic Messages API（原生），支持提示缓存（cache_control）与工具调用。"""
from __future__ import annotations

import json
import re
from typing import AsyncIterator

import httpx

from ..config import loads
from .base import ChatRequest, Message, Provider, ProviderError, ToolCall, Usage

_WIRE_TOOL_INVALID_RE = re.compile(r"[^a-zA-Z0-9_-]")


def _to_wire_tool_name(name: str) -> str:
    s = str(name or "")
    if ":" not in s and not _WIRE_TOOL_INVALID_RE.search(s):
        return s
    return _WIRE_TOOL_INVALID_RE.sub("_", s.replace(":", "__"))[:64]


def _convert(messages: list[Message]) -> list[dict]:
    out: list[dict] = []
    for m in messages:
        if m.role == "system":
            continue
        if m.role == "tool":
            block = {"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content or ""}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
            continue
        blocks: list[dict] = []
        if m.images and m.role == "user":
            for u in m.images:
                if u.startswith("data:"):
                    head, b64 = u.split(",", 1)
                    mt = head[5:].split(";")[0]
                    blocks.append({"type": "image", "source": {"type": "base64", "media_type": mt, "data": b64}})
        if m.content:
            blocks.append({"type": "text", "text": m.content})
        if m.role == "user" and m.wire_context:
            blocks.append({"type": "text", "text": f"<turn_context>\n{m.wire_context}\n</turn_context>"})
        for t in m.tool_calls or []:
            blocks.append({"type": "tool_use", "id": t.id, "name": _to_wire_tool_name(t.name), "input": t.arguments})
        if not blocks:
            blocks = [{"type": "text", "text": "…"}]
        if out and out[-1]["role"] == m.role:
            out[-1]["content"] += blocks
        else:
            out.append({"role": m.role, "content": blocks})
    if out and out[0]["role"] != "user":
        out.insert(0, {"role": "user", "content": [{"type": "text", "text": "（继续）"}]})
    return out


def _is_pure_tool_result_user_msg(m: dict) -> bool:
    """判断是否为由 tool 消息转换而来的纯 tool_result user 消息，避免单轮多步工具调用时 <turn_context> 漂移。"""
    if m.get("role") != "user":
        return False
    blocks = m.get("content")
    return isinstance(blocks, list) and bool(blocks) and all(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in blocks
    )


class AnthropicProvider(Provider):
    def _base(self) -> str:
        return (self.model.get("base_url") or "https://api.anthropic.com").rstrip("/")

    def _body(self, req: ChatRequest) -> dict:
        extra = loads(self.model.get("extra"), {}) or {}
        cache_enabled = extra.get("supports_cache", self.model.get("supports_cache"))
        if cache_enabled is None or cache_enabled == 0:
            # Anthropic 原生协议默认开启 prompt caching，除非在 extra 中显式关闭
            cache_enabled = False if extra.get("supports_cache") is False or extra.get("supports_cache") == 0 else True
        # system 仅放 100% 静态前缀 + ephemeral 断点；易变动态上下文后置到最新 user 消息末尾，
        # 绝不放进 system[] 破坏下游 messages 历史缓存断点（Anthropic 缓存顺序：tools -> system -> messages）
        system_blocks = []
        if req.system:
            b: dict = {"type": "text", "text": req.system}
            if cache_enabled:
                b["cache_control"] = {"type": "ephemeral"}
            system_blocks.append(b)
        if req.json_mode:
            system_blocks.append({"type": "text", "text": "只输出一个合法的 JSON 对象，不要输出任何其他文字。"})

        conv_msgs = _convert(req.messages)
        if req.system_dynamic:
            dyn_block = {"type": "text", "text": f"<turn_context>\n{req.system_dynamic}\n</turn_context>"}
            # 优先锚定在最后一条「非纯 tool_result」的真实用户消息上，防止同轮多步工具调用时动态上下文从 U_k 漂移到 tool_result 打断步间 KV 缓存
            insert_idx = len(conv_msgs)
            for idx in range(len(conv_msgs) - 1, -1, -1):
                if conv_msgs[idx].get("role") == "user" and not _is_pure_tool_result_user_msg(conv_msgs[idx]):
                    insert_idx = idx
                    break
            if insert_idx == len(conv_msgs):
                for idx in range(len(conv_msgs) - 1, -1, -1):
                    if conv_msgs[idx].get("role") == "user":
                        insert_idx = idx
                        break
            if insert_idx < len(conv_msgs) and isinstance(conv_msgs[insert_idx].get("content"), list):
                existing_blocks = conv_msgs[insert_idx]["content"]
                already_has_wc = any(
                    isinstance(b, dict)
                    and b.get("type") == "text"
                    and str(b.get("text") or "").startswith("<turn_context>\n")
                    for b in existing_blocks
                )
                if not already_has_wc:
                    conv_msgs[insert_idx]["content"] = [*existing_blocks, dyn_block]
            else:
                conv_msgs.append({"role": "user", "content": [dyn_block]})

        # 多轮历史缓存断点：在倒数第二条（上一轮回复末尾）挂 ephemeral 缓存控制，复用前文全部多轮对话
        if cache_enabled and len(conv_msgs) >= 3:
            target_hist = conv_msgs[-2]
            if isinstance(target_hist.get("content"), list) and target_hist["content"]:
                target_hist["content"][-1] = {**target_hist["content"][-1], "cache_control": {"type": "ephemeral"}}

        body: dict = {
            "model": self.model["model"],
            "max_tokens": req.max_tokens or self.model.get("max_output") or 4096,
            "messages": conv_msgs,
            "stream": True,
            "temperature": req.temperature,
        }
        eff = (req.reasoning_effort or "").strip().lower()
        has_tool_history = any(m.role == "tool" for m in (req.messages or []))
        interactive_chat = (not req.json_mode) and (req.purpose in ("chat", "tutor", "feynman", "quiz", "reading"))
        if interactive_chat and eff in ("low", "medium", "high", "max"):
            b_toks = {"low": 1024, "medium": 2560, "high": 6144, "max": 14000}[eff]
            if has_tool_history:
                b_toks = min(b_toks, 1024)
            body["thinking"] = {"type": "enabled", "budget_tokens": b_toks}
            body["max_tokens"] = max(int(body["max_tokens"]), b_toks + 4096)
            body["temperature"] = 1.0
        if system_blocks:
            body["system"] = system_blocks
        if req.tools:
            sorted_tools = sorted(req.tools, key=lambda t: t.name)
            tool_defs = [{"name": _to_wire_tool_name(t.name), "description": t.description, "input_schema": t.parameters} for t in sorted_tools]
            # Claude Code 三断点提示缓存：在工具表末尾、静态系统提示末尾、倒数第二轮消息末尾各挂 ephemeral 断点
            if cache_enabled and tool_defs:
                tool_defs[-1]["cache_control"] = {"type": "ephemeral"}
            body["tools"] = tool_defs
        if req.stop:
            body["stop_sequences"] = req.stop
        body.update(extra.get("body", {}))
        return body

    async def stream(self, req: ChatRequest) -> AsyncIterator[dict]:
        from .registry import validate_runtime_provider_url

        validate_runtime_provider_url(self.model, resolve_dns=True)
        body = self._body(req)
        headers = {"x-api-key": self.api_key or "", "anthropic-version": "2023-06-01", "content-type": "application/json"}
        usage = Usage()
        stop = None
        blocks: dict[int, dict] = {}
        wire_to_internal = {_to_wire_tool_name(t.name): t.name for t in (req.tools or [])}
        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=15.0), follow_redirects=False) as client:
            async with client.stream("POST", f"{self._base()}/v1/messages", headers=headers, json=body) as r:
                if not (200 <= r.status_code < 300):
                    txt = (await r.aread()).decode("utf-8", "ignore")
                    raise ProviderError(
                        "ERR_PROVIDER_HTTP_ERROR",
                        params={"status": r.status_code, "reason": txt[:500]},
                        detail=f"HTTP {r.status_code}: {txt[:500]}",
                    )
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        ev = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    t = ev.get("type")
                    if t == "message_start":
                        u = (ev.get("message") or {}).get("usage") or {}
                        usage.input = u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
                        usage.cached = u.get("cache_read_input_tokens", 0)
                        usage.cache_write = u.get("cache_creation_input_tokens", 0)
                    elif t == "content_block_start":
                        cb = ev.get("content_block") or {}
                        cb_type = cb.get("type")
                        blocks[ev["index"]] = {"type": cb_type, "id": cb.get("id"), "name": cb.get("name"), "json": ""}
                        if cb_type == "thinking":
                            yield {"type": "text", "delta": "<think>"}
                    elif t == "content_block_delta":
                        d = ev.get("delta") or {}
                        if d.get("type") == "text_delta":
                            yield {"type": "text", "delta": d.get("text", "")}
                        elif d.get("type") == "thinking_delta":
                            th = re.sub(r"</?(?:think|thinking|thought|reasoning)>", "", str(d.get("thinking") or ""), flags=re.I)
                            if th:
                                yield {"type": "text", "delta": th}
                        elif d.get("type") == "input_json_delta":
                            blocks[ev["index"]]["json"] += d.get("partial_json", "")
                    elif t == "content_block_stop":
                        b = blocks.get(ev["index"])
                        if b and b["type"] == "thinking":
                            yield {"type": "text", "delta": "</think>\n\n"}
                        elif b and b["type"] == "tool_use":
                            try:
                                args = json.loads(b["json"]) if b["json"] else {}
                            except ValueError:
                                args = {"_raw": b["json"]}
                            resolved_name = wire_to_internal.get(b["name"], b["name"])
                            yield {"type": "tool_call", "call": ToolCall(b["id"], resolved_name, args)}
                    elif t == "message_delta":
                        u = ev.get("usage") or {}
                        usage.output = u.get("output_tokens", usage.output)
                        stop = (ev.get("delta") or {}).get("stop_reason", stop)
                    elif t == "error":
                        raise ProviderError(
                            "ERR_PROVIDER_STREAM_ERROR",
                            params={"reason": str(ev.get("error"))},
                        )
        yield {"type": "usage", "usage": usage}
        yield {"type": "done", "stop_reason": stop}
