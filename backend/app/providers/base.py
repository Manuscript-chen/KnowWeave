"""模型提供方抽象：统一的消息 / 工具 / 流式事件结构。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from ..errors import AppError, coerce_error_code


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "arguments": self.arguments}

    @staticmethod
    def from_dict(d: dict) -> "ToolCall":
        return ToolCall(id=d["id"], name=d["name"], arguments=d.get("arguments") or {})


@dataclass
class Message:
    role: str                                  # system | user | assistant | tool
    content: str = ""
    tool_calls: list[ToolCall] | None = None   # assistant 发起的工具调用
    tool_call_id: str | None = None            # role=tool 时对应的调用 id
    name: str | None = None                    # role=tool 时的工具名
    images: list[str] | None = None            # data URL（视觉模型）
    wire_context: str | None = None            # 隐藏线缆上下文（仅历史回放还原 <turn_context>，不入 to_dict/UI/导出）

    def to_dict(self) -> dict:
        d: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.tool_calls:
            d["tool_calls"] = [t.to_dict() for t in self.tool_calls]
        if self.tool_call_id:
            d["tool_call_id"] = self.tool_call_id
        if self.name:
            d["name"] = self.name
        return d


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict                            # JSON Schema


@dataclass
class ChatRequest:
    messages: list[Message]
    system: str | None = None                   # 稳定前缀（可缓存）
    system_dynamic: str | None = None           # 易变部分（不缓存）
    tools: list[ToolSpec] | None = None
    temperature: float = 0.7
    max_tokens: int | None = None
    json_mode: bool = False
    purpose: str | None = None                  # 用途标签（追踪 / mock 分发）
    stop: list[str] | None = None
    reasoning_effort: str | None = None         # off | minimal | low | medium | high | max
    context_window_override: int | None = None  # 会话级上下文窗口上限覆盖
    session_id: str | None = None               # 用于服务端提示缓存路由键（如 OpenAI prompt_cache_key）
    extra: dict = field(default_factory=dict)

    def full_system(self) -> str:
        return "\n\n".join(p for p in (self.system, self.system_dynamic) if p)


@dataclass
class Usage:
    input: int = 0
    output: int = 0
    cached: int = 0
    cache_write: int = 0


@dataclass
class ChatResult:
    text: str
    tool_calls: list[ToolCall]
    usage: Usage
    stop_reason: str | None = None


# 流式事件（dict）：
#   {"type": "text", "delta": str}
#   {"type": "tool_call", "call": ToolCall}
#   {"type": "usage", "usage": Usage}
#   {"type": "done", "stop_reason": str | None}


class ProviderError(AppError, RuntimeError):
    """Structured model-provider error preserving RuntimeError and AppError."""

    def __init__(
        self,
        error_code: str = "ERR_PROVIDER_FAILED",
        *,
        status_code: int = 502,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
    ) -> None:
        code, det = coerce_error_code(error_code, "ERR_PROVIDER_FAILED", detail=detail)
        super().__init__(code, status_code=status_code, params=params, detail=det)


class BudgetExceededError(ProviderError):
    """预算双轨闸门熔断异常（包月次数/Token 配额上限或按量金额红线）。"""

    def __init__(
        self,
        error_code: str = "ERR_QUOTA_EXCEEDED",
        *,
        track: str = "",
        reason: str = "",
        budget_status: dict | None = None,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
        status_code: int = 429,
    ):
        code, det = coerce_error_code(error_code, "ERR_QUOTA_EXCEEDED", detail=detail)
        super().__init__(code, status_code=status_code, params=params, detail=det)
        self.track = track
        self.reason = reason
        self.budget_status = budget_status or {}


class Provider:
    def __init__(self, model: dict, api_key: str | None):
        self.model = model
        self.api_key = api_key

    async def stream(self, req: ChatRequest) -> AsyncIterator[dict]:  # pragma: no cover - 接口
        raise NotImplementedError
        yield {}

    async def complete(self, req: ChatRequest) -> ChatResult:
        text: list[str] = []
        calls: list[ToolCall] = []
        usage = Usage()
        stop = None
        async for ev in self.stream(req):
            t = ev["type"]
            if t == "text":
                text.append(ev["delta"])
            elif t == "tool_call":
                calls.append(ev["call"])
            elif t == "usage":
                usage = ev["usage"]
            elif t == "done":
                stop = ev.get("stop_reason")
        return ChatResult("".join(text), calls, usage, stop)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        raise ProviderError(
            "ERR_PROVIDER_EMBED_UNSUPPORTED",
            status_code=400,
            params={"provider": str(self.model.get("provider") or "")},
        )
