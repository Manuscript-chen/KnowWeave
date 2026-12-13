"""知识网模块（SPEC §3）。

- `graph`：概念 / 关系的增删改查、去重合并、多跳邻居、个性化 PageRank、子图紧凑序列化、
  学习路径、最近发展区、社区检测、跨学科洞察、导出与掌握度。
- `pyramid`：分层摘要金字塔（L1 概念卡 / L2 社区摘要 / L3 学科摘要）与按预算选取。

导入本包即会注册 pyramid 中各 LLM 用途的离线模拟输出。
"""
from __future__ import annotations

from . import graph, pyramid  # noqa: F401  导入即注册 mock

__all__ = ["graph", "pyramid"]
