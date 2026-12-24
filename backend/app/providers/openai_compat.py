"""OpenAI 兼容接口（OpenAI / DeepSeek / 通义千问 / Kimi / 智谱 GLM / OpenRouter / Ollama / LM Studio / vLLM / Gemini 兼容端点）。"""
from __future__ import annotations

import json
import re
from typing import AsyncIterator

import httpx

from ..config import loads
from ..util import count_tokens
from .base import ChatRequest, Message, Provider, ProviderError, ToolCall, Usage

_WIRE_TOOL_INVALID_RE = re.compile(r"[^a-zA-Z0-9_-]")
# 运行时记忆不支持 response_format={"type":"json_object"} 的 (base_url, model) 端点，避免后台整理任务每次先撞 400 重试
_LEARNED_NO_JSON_MODE: set[tuple[str, str]] = set()


def _to_wire_tool_name(name: str) -> str:
    """将内部 MCP 工具名 `mcp:sid:tool` 转为符合 OpenAI 正则 `^[a-zA-Z0-9_-]+$` 的线缆名称。"""
    s = str(name or "")
    if ":" not in s and not _WIRE_TOOL_INVALID_RE.search(s):
        return s
    return _WIRE_TOOL_INVALID_RE.sub("_", s.replace(":", "__"))[:64]

EFFORT_BUDGET_MAP: dict[str, int] = {
    "minimal": 384,
    "low": 768,
    "medium": 2048,
    "high": 6144,
    "max": 14000,
}


def _msg(m: Message) -> dict:
    if m.role == "tool":
        return {"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content or ""}
    d: dict = {"role": m.role}
    wc = m.wire_context if (m.role == "user" and m.wire_context) else None
    wc_block = f"<turn_context>\n{wc}\n</turn_context>" if wc else ""
    if m.images and m.role == "user":
        parts: list[dict] = [{"type": "text", "text": m.content or ""}] + [
            {"type": "image_url", "image_url": {"url": u}} for u in m.images]
        if wc_block:
            parts.append({"type": "text", "text": wc_block})
        d["content"] = parts
    else:
        base_c = m.content or ""
        if wc_block:
            sep = "\n\n" if base_c else ""
            d["content"] = f"{base_c}{sep}{wc_block}"
        else:
            d["content"] = base_c
    if m.tool_calls:
        d["tool_calls"] = [{"id": t.id, "type": "function",
                            "function": {"name": _to_wire_tool_name(t.name), "arguments": json.dumps(t.arguments, ensure_ascii=False)}}
                           for t in m.tool_calls]
        if not m.content:
            d["content"] = None
    return d


def _is_checkpoint_msg(m: Message) -> bool:
    return bool(m.role == "user" and "<conversation_checkpoint>" in (m.content or ""))


def _trim_oldest_messages_safely(messages: list[Message]) -> list[Message]:
    """当上游接口返回上下文超长 400 时，安全裁剪前半段旧历史并保持检查点、user 起始与 tool_calls 配对完整。"""
    if len(messages) > 3 and _is_checkpoint_msg(messages[0]):
        return [messages[0], *_trim_oldest_messages_safely(messages[1:])]

    if len(messages) <= 2:
        # 若只剩 1-2 条超长消息，对单条超长文本做头尾保留节选
        trimmed: list[Message] = []
        for m in messages:
            c = m.content or ""
            if len(c) > 12000:
                c = c[:7000] + "\n\n...[长文本中间部分已自动节选以适配模型窗口上限]...\n\n" + c[-3500:]
            trimmed.append(Message(m.role, c, tool_calls=m.tool_calls, tool_call_id=m.tool_call_id, name=m.name, images=m.images, wire_context=m.wire_context if len(m.content or "") <= 12000 else None))
        return trimmed

    cut = max(1, len(messages) // 2)
    while cut < len(messages) - 1 and messages[cut].role != "user":
        cut += 1
    kept = list(messages[cut:])
    # 清理残缺的 tool 配对
    clean: list[Message] = []
    pending: set[str] = set()
    for m in kept:
        if m.role == "tool" and m.tool_call_id not in pending:
            continue
        if m.role == "assistant" and m.tool_calls:
            pending |= {t.id for t in m.tool_calls}
        if m.role == "tool":
            pending.discard(m.tool_call_id)
        clean.append(m)
    if pending:
        for m in clean:
            if m.role == "assistant" and m.tool_calls:
                m.tool_calls = [t for t in m.tool_calls if t.id not in pending] or None
    return clean or [messages[-1]]


class OpenAICompatProvider(Provider):
    def _base(self) -> str:
        return (self.model.get("base_url") or "https://api.openai.com/v1").rstrip("/")

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def _body(self, req: ChatRequest) -> dict:
        msgs = []
        # 静态前缀单独置于 messages[0]，易变动态上下文（记忆/检索证据/逻辑链）附在最后一条用户消息末尾：
        # 1) 保证 [tools(有序) + static_system + 历史消息 + 本轮用户原文] 最大前缀完全稳定，最大化 KV 提示缓存命中率；
        # 2) 不在相邻位置插入双 user 消息，同时兼容纯文本与多模态 list content。
        if req.system:
            msgs.append({"role": "system", "content": req.system})
        conv = [_msg(m) for m in req.messages]
        if req.system_dynamic:
            dyn_block = f"<turn_context>\n{req.system_dynamic}\n</turn_context>"
            insert_idx = len(conv)
            for idx in range(len(conv) - 1, -1, -1):
                if conv[idx].get("role") == "user":
                    insert_idx = idx
                    break
            if insert_idx < len(conv):
                # 若该条用户消息已通过 wire_context 还原了 <turn_context>，严禁重复拼接
                already_has_wc = bool(insert_idx < len(req.messages) and req.messages[insert_idx].wire_context)
                if not already_has_wc:
                    cur_c = conv[insert_idx].get("content")
                    if isinstance(cur_c, str):
                        sep = "\n\n" if cur_c else ""
                        conv[insert_idx] = {**conv[insert_idx], "content": f"{cur_c}{sep}{dyn_block}"}
                    elif isinstance(cur_c, list):
                        conv[insert_idx] = {**conv[insert_idx], "content": [*cur_c, {"type": "text", "text": dyn_block}]}
                    else:
                        conv[insert_idx] = {**conv[insert_idx], "content": dyn_block}
            else:
                conv.append({"role": "user", "content": dyn_block})
        msgs += conv
        sys = req.full_system()
        extra = loads(self.model.get("extra"), {}) or {}
        body: dict = {
            "model": self.model["model"],
            "messages": msgs,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if self.model.get("model") != "auto" and not extra.get("no_temperature"):
            body["temperature"] = req.temperature

        # 预估输入 Token 并动态钳制 max_tokens，防止 prompt_tokens + max_tokens > context_window 触发 HTTP 400
        model_max_win = max(4096, int(self.model.get("context_window") or 128000))
        req_win = int(req.context_window_override or 0)
        win_limit = max(4096, min(req_win, model_max_win) if req_win > 0 else model_max_win)
        est_in = count_tokens(sys or "") + sum(
            count_tokens(m.content or "") + count_tokens(m.wire_context or "") + (len(m.tool_calls or []) * 48)
            for m in req.messages
        ) + (len(req.tools or []) * 72)
        desired_out = int(req.max_tokens or self.model.get("max_output") or 4096)
        if req.max_tokens or self.model.get("max_output"):
            avail_out = win_limit - est_in - 256
            if avail_out >= 384:
                body["max_tokens"] = min(desired_out, avail_out)
            else:
                body["max_tokens"] = min(desired_out, 1024)

        if req.stop:
            body["stop"] = req.stop
        if req.tools:
            sorted_tools = sorted(req.tools, key=lambda t: t.name)
            body["tools"] = [{"type": "function", "function": {"name": _to_wire_tool_name(t.name), "description": t.description,
                                                                "parameters": t.parameters}} for t in sorted_tools]
        base_u = self._base().lower()
        m_id = (self.model.get("model") or "").lower()
        json_mode_supported = bool(extra.get("json_mode", True)) and ((base_u, m_id) not in _LEARNED_NO_JSON_MODE)
        if req.json_mode and json_mode_supported:
            body["response_format"] = {"type": "json_object"}
        if extra.get("no_stream_options"):
            body.pop("stream_options", None)

        # OpenAI 官方端点支持显式 prompt_cache_key 将同会话请求路由至同一热缓存副本（不发给 DashScope/DeepSeek 以免 400）
        if req.session_id and "api.openai.com" in base_u and not extra.get("no_prompt_cache_key"):
            body["prompt_cache_key"] = f"kw-{req.session_id[:24]}"
        is_qwen_family = "qwen" in m_id or "qwq" in m_id or "qianwenaiapi.com" in base_u or "dashscope" in base_u
        is_glm_family = "glm" in m_id or "bigmodel.cn" in base_u
        is_gemini_family = "gemini" in m_id
        is_known_reasoner = bool(
            is_qwen_family
            or is_glm_family
            or is_gemini_family
            or re.search(r"\b(?:o1|o3|o4|gpt-5)|deepseek-r|reasoner|thinking|kimi-k2|claude-(?:3-7|sonnet-4|opus-4)", m_id)
        )
        has_tool_history = any(m.role == "tool" for m in (req.messages or []))
        aux_purposes = (
            "title",
            "compact",
            "summarize",
            "ctx_filter",
            "ctx_compress",
            "verify",
            "extract",
            "session_summary",
            "wrong_cause",
            "wrong_analysis",
            "grade",
            "gen_questions",
            "link_suggest",
            "mem_consolidate",
            "mem_triples",
            "report",
        )
        interactive_chat = (not req.json_mode) and (req.purpose not in aux_purposes)

        # 先合并模型静态自定义 body，再由当前会话的思考强度滑块（reasoning_effort）精准覆盖
        body.update(extra.get("body", {}))

        if not interactive_chat:
            # 后台辅助任务（标题生成 / 摘要压缩 / 筛选）关闭深度思考以保障极速返回（除非如 GLM-5 强制要求开启）
            if not extra.get("no_disable_thinking") and not extra.get("thinking_restricted_true") and not is_glm_family:
                if is_qwen_family and ("qwen" in m_id or "enable_thinking" in body):
                    body["enable_thinking"] = False
                elif "enable_thinking" in body:
                    body["enable_thinking"] = False
        else:
            eff = (req.reasoning_effort or "").strip().lower()
            # 工具结果回传后的收口步自动收紧思考上限，防止多步工具调用把思考耗时放大 3 倍
            if has_tool_history and eff in ("medium", "high"):
                eff = "low" if eff == "medium" else "medium"
            if eff == "off":
                if is_glm_family or extra.get("thinking_restricted_true"):
                    body.pop("enable_thinking", None)
                    if not extra.get("no_reasoning_effort"):
                        body["reasoning_effort"] = "minimal"
                elif is_qwen_family and not extra.get("no_disable_thinking"):
                    body["enable_thinking"] = False
                    body.pop("thinking_budget", None)
                elif is_gemini_family and not extra.get("no_reasoning_effort"):
                    body["reasoning_effort"] = "none"
                else:
                    body.pop("reasoning_effort", None)
                    if "enable_thinking" in body and not extra.get("no_disable_thinking"):
                        body["enable_thinking"] = False
            elif eff in EFFORT_BUDGET_MAP:
                if is_qwen_family and ("qwen" in m_id or "qwq" in m_id):
                    if not extra.get("no_enable_thinking"):
                        body["enable_thinking"] = True
                    if not extra.get("no_thinking_budget"):
                        tb_val = EFFORT_BUDGET_MAP[eff]
                        if has_tool_history:
                            tb_val = min(tb_val, 768)
                        body["thinking_budget"] = tb_val
                elif is_glm_family:
                    body.pop("enable_thinking", None)
                    if not extra.get("no_reasoning_effort"):
                        body["reasoning_effort"] = "high" if eff == "max" else eff
                else:
                    if not extra.get("no_reasoning_effort"):
                        wire_eff = "high" if eff == "max" else ("low" if eff == "minimal" else eff)
                        body["reasoning_effort"] = wire_eff
            else:
                # 未手动选择思考深度（默认自动）时，为思考型模型设定轻快默认上限（约 5-15 秒出正文），
                # 防止云端默认无上限思考空耗数千 token 导致每轮卡顿 1-3 分钟。
                if (
                    is_qwen_family
                    and ("qwen" in m_id or "qwq" in m_id)
                    and body.get("enable_thinking") is not False
                    and not extra.get("no_thinking_budget")
                ):
                    if not extra.get("no_enable_thinking"):
                        body["enable_thinking"] = True
                    body["thinking_budget"] = 384 if has_tool_history else 768
                elif (
                    is_known_reasoner
                    and body.get("enable_thinking") is not False
                    and "reasoning_effort" not in body
                    and "thinking_budget" not in body
                    and not extra.get("no_reasoning_effort")
                ):
                    body["reasoning_effort"] = "low"

        if extra.get("thinking_restricted_true") and body.get("enable_thinking") is False:
            body.pop("enable_thinking", None)

        # 思考型模型（如 Qwen3 开启 thinking_budget）中 max_tokens 通常包含思考与正文总和：
        # 确保思考预算之上至少留足 4096 正文输出空间（仍受窗口 avail_out 安全钳制），防止长白板 SVG 被腰斩
        tb = int(body.get("thinking_budget") or 0)
        if interactive_chat and tb > 0 and body.get("enable_thinking") is not False:
            min_total_out = tb + 4096
            cur_mt = int(body.get("max_tokens") or 0)
            if cur_mt < min_total_out:
                avail_out = win_limit - est_in - 256
                if avail_out >= 1024:
                    body["max_tokens"] = min(min_total_out, avail_out)

        return body

    async def stream(self, req: ChatRequest) -> AsyncIterator[dict]:
        from .registry import validate_runtime_provider_url

        validate_runtime_provider_url(self.model, resolve_dns=True)
        body = self._body(req)
        calls: dict[int, dict] = {}
        usage = Usage()
        stop = None
        in_reasoning = False
        yielded_chars = 0
        # 深度思考与长窗口需要更宽裕的读取超时（300s），避免思考阶段无正文输出时触发 ReadTimeout
        timeout = httpx.Timeout(300.0, connect=20.0)
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                async with client.stream("POST", f"{self._base()}/chat/completions", headers=self._headers(), json=body) as r:
                    if not (200 <= r.status_code < 300):
                        txt = (await r.aread()).decode("utf-8", "ignore")
                        low_txt = txt.lower()
                        has_img = any(m.images for m in req.messages)
                        if r.status_code in (400, 422) and has_img and any(k in low_txt for k in ("image", "vision", "multimodal", "content", "array", "deserialize")):
                            stripped_msgs = [
                                Message(
                                    m.role,
                                    (m.content or "") + (f"\n\n（注：用户上传了 {len(m.images)} 张图片，但当前所选模型接口不支持直接识图，请先依据文字说明协助解答。）" if m.images else ""),
                                    tool_calls=m.tool_calls,
                                    tool_call_id=m.tool_call_id,
                                    name=m.name,
                                    images=None,
                                )
                                for m in req.messages
                            ]
                            req_no_img = ChatRequest(**{**req.__dict__, "messages": stripped_msgs})
                            async for ev in self.stream(req_no_img):
                                yield ev
                            return

                        # 1. 上下文窗口长度超限（maximum context length / context_length_exceeded / Range of input length）自动瘦身重试
                        if r.status_code in (400, 413, 422) and not req.extra.get("_trimmed_retry") and any(
                            k in low_txt
                            for k in (
                                "maximum context length",
                                "context_length_exceeded",
                                "context length",
                                "too many tokens",
                                "range of input length",
                                "input length",
                                "prompt is too long",
                                "reduce the length",
                                "max_tokens",
                            )
                        ):
                            trimmed_msgs = _trim_oldest_messages_safely(req.messages)
                            next_max = min(int(req.max_tokens or 2048), 2048)
                            req_trim = ChatRequest(
                                **{
                                    **req.__dict__,
                                    "messages": trimmed_msgs,
                                    "max_tokens": next_max,
                                    "extra": {**(req.extra or {}), "_trimmed_retry": True},
                                }
                            )
                            async for ev in self.stream(req_trim):
                                yield ev
                            return

                        # 2. 不兼容的推理/流式参数（enable_thinking / thinking_budget / reasoning_effort / temperature / stream_options）自动降级重试
                        if r.status_code in (400, 422) and not req.extra.get("_param_retry") and any(
                            k in low_txt
                            for k in ("response_format", "stream_options", "temperature", "enable_thinking", "thinking_budget", "reasoning_effort")
                        ):
                            cur_extra = dict(loads(self.model.get("extra"), {}) or {})
                            req2_dict = {**req.__dict__, "extra": {**(req.extra or {}), "_param_retry": True}}
                            if "response_format" in low_txt:
                                _LEARNED_NO_JSON_MODE.add((self._base().lower(), (self.model.get("model") or "").lower()))
                                req2_dict["json_mode"] = False
                                cur_extra["json_mode"] = False
                            if "stream_options" in low_txt:
                                cur_extra["no_stream_options"] = True
                            if "temperature" in low_txt:
                                cur_extra["no_temperature"] = True
                            if "enable_thinking" in low_txt:
                                if "restricted to true" in low_txt:
                                    cur_extra["thinking_restricted_true"] = True
                                cur_extra["no_disable_thinking"] = True
                                cur_extra["no_enable_thinking"] = True
                                if isinstance(cur_extra.get("body"), dict):
                                    cur_extra["body"] = {k: v for k, v in cur_extra["body"].items() if k != "enable_thinking"}
                            if "thinking_budget" in low_txt:
                                cur_extra["no_thinking_budget"] = True
                            if "reasoning_effort" in low_txt:
                                cur_extra["no_reasoning_effort"] = True
                            self.model = {**self.model, "extra": json.dumps(cur_extra)}
                            async for ev in self.stream(ChatRequest(**req2_dict)):
                                yield ev
                            return

                        raise ProviderError(
                            "ERR_PROVIDER_HTTP_ERROR",
                            params={"status": r.status_code, "reason": txt[:500]},
                            detail=f"HTTP {r.status_code}: {txt[:500]}",
                        )

                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            obj = json.loads(data)
                        except ValueError:
                            continue
                        if obj.get("usage"):
                            u = obj["usage"]
                            cached = (
                                (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
                                or u.get("prompt_cache_hit_tokens", 0)
                                or u.get("cache_read_input_tokens", 0)
                                or u.get("cached_content_token_count", 0)
                            )
                            usage = Usage(u.get("prompt_tokens", 0), u.get("completion_tokens", 0), cached or 0)
                        interactive_chat = (not req.json_mode) and (req.purpose in ("chat", "tutor", "feynman", "quiz", "reading"))
                        for ch in obj.get("choices") or []:
                            delta = ch.get("delta") or {}
                            rc = delta.get("reasoning_content") or delta.get("reasoning") or delta.get("thinking") or delta.get("thought")
                            if not rc and isinstance(delta.get("reasoning_details"), list):
                                rc = "".join(
                                    (d if isinstance(d, str) else str(d.get("text") or d.get("summary") or d.get("content") or ""))
                                    for d in delta.get("reasoning_details")
                                    if isinstance(d, (str, dict))
                                )
                            if rc and interactive_chat:
                                safe_rc = re.sub(r"</?(?:think|thinking|thought|reasoning)>", "", str(rc), flags=re.I)
                                if safe_rc:
                                    if not in_reasoning:
                                        in_reasoning = True
                                        yield {"type": "text", "delta": "<think>"}
                                    yield {"type": "text", "delta": safe_rc}
                            if delta.get("content"):
                                if in_reasoning:
                                    in_reasoning = False
                                    yield {"type": "text", "delta": "</think>\n\n"}
                                yielded_chars += len(delta["content"])
                                yield {"type": "text", "delta": delta["content"]}
                            if delta.get("tool_calls") and in_reasoning:
                                in_reasoning = False
                                yield {"type": "text", "delta": "</think>\n\n"}
                            for tc in delta.get("tool_calls") or []:
                                slot = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "args": ""})
                                if tc.get("id"):
                                    slot["id"] = tc["id"]
                                fn = tc.get("function") or {}
                                if fn.get("name"):
                                    slot["name"] += fn["name"]
                                if fn.get("arguments"):
                                    slot["args"] += fn["arguments"]
                            if ch.get("finish_reason"):
                                stop = ch["finish_reason"]
                    if in_reasoning:
                        in_reasoning = False
                        yield {"type": "text", "delta": "</think>\n\n"}
        except (httpx.RemoteProtocolError, httpx.ReadError) as net_err:
            # 若长回复流在末尾被网关提前断开（incomplete chunked read）但已产出有效正文，闭合标签保留已生成内容而不炸毁整轮对话
            if in_reasoning:
                yield {"type": "text", "delta": "</think>\n\n"}
            if yielded_chars >= 60:
                yield {"type": "text", "delta": "\n\n*(Note: Upstream connection closed early near the end of a long response; send a follow-up to continue.)*"}
                stop = "length"
            else:
                raise ProviderError(
                    "ERR_STREAM_FAILED",
                    params={"reason": f"{type(net_err).__name__}: {net_err}"},
                ) from net_err

        wire_to_internal = {_to_wire_tool_name(t.name): t.name for t in (req.tools or [])}
        for i in sorted(calls):
            c = calls[i]
            try:
                args = json.loads(c["args"]) if c["args"] else {}
            except ValueError:
                args = {"_raw": c["args"]}
            resolved_name = wire_to_internal.get(c["name"], c["name"])
            yield {"type": "tool_call", "call": ToolCall(c["id"] or f"call_{i}", resolved_name, args)}
        yield {"type": "usage", "usage": usage}
        yield {"type": "done", "stop_reason": stop}

    async def embed(self, texts: list[str]) -> list[list[float]]:
        from .registry import validate_runtime_provider_url

        validate_runtime_provider_url(self.model, resolve_dns=True)
        out: list[list[float]] = []
        total_prompt_tokens = 0
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0), follow_redirects=False) as client:
            for i in range(0, len(texts), 64):
                batch = texts[i:i + 64]
                r = await client.post(f"{self._base()}/embeddings", headers=self._headers(),
                                      json={"model": self.model["model"], "input": batch})
                if not (200 <= r.status_code < 300):
                    raise ProviderError(
                        "ERR_PROVIDER_HTTP_ERROR",
                        params={"status": r.status_code, "reason": r.text[:300]},
                        detail=f"HTTP {r.status_code}: {r.text[:300]}",
                    )
                payload = r.json()
                u = payload.get("usage") or {}
                total_prompt_tokens += int(u.get("prompt_tokens") or u.get("total_tokens") or 0)
                data = sorted(payload["data"], key=lambda d: d.get("index", 0))
                out += [d["embedding"] for d in data]
        self._last_embed_tokens = total_prompt_tokens
        return out
