"""记忆系统基础定义（SPEC §5）：事件、上下文包、策略抽象基类。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .. import db


@dataclass
class LearningEvent:
    kind: str                                  # message | session_end | quiz | note_change | signal
    session_id: str | None = None
    role: str | None = None                    # message 时：user / assistant
    content: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    ts: str = ""

    def __post_init__(self) -> None:
        if not self.ts:
            self.ts = db.now()


@dataclass
class ContextPack:
    strategy: str
    text: str                                  # 注入系统提示的记忆文本
    items: list[dict[str, Any]]                # [{id, kind, content, score, ...}] 供“记忆透视”展示
    tokens: int
    tools: list[Any] = field(default_factory=list)


class MemoryStrategy:
    id: str = "base"
    name: str = "基类"
    description: str = ""

    async def ingest(self, ev: LearningEvent) -> None:
        raise NotImplementedError

    async def retrieve(self, query: str, budget: int = 1200, session_id: str | None = None) -> ContextPack:
        raise NotImplementedError

    async def consolidate(self) -> dict[str, Any]:
        return {"strategy": self.id, "consolidated": 0}

    def inspect(self) -> list[dict[str, Any]]:
        return []

    def edit(self, item_id: str, content: str | None) -> None:
        raise NotImplementedError

    def frozen_snapshot(self, max_chars: int = 1800) -> tuple[str, list[str]]:
        """返回会话启动时可冻结进静态系统前缀的紧凑核心记忆文本与已冻结条目 ID 列表（Hermes Frozen Snapshot 模式）。"""
        return "", []

    def clear(self) -> None:
        db.exec("DELETE FROM memory_items WHERE strategy=?", (self.id,))

    async def call_tool(self, name: str, args: dict[str, Any]) -> str:
        return f"策略 {self.id} 不支持工具 {name}"
