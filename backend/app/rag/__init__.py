"""知识库 RAG 模块（SPEC §2）。

- ingest：多格式文本抽取（md / txt / html / pdf / docx / csv / json）与文本相似度小工具
- kb：知识库 / 文档 / 切块 CRUD，入库（切块 → 可选上下文化 → 嵌入 → FTS），混合检索（BM25 + 向量 → RRF，可选 LLM 重排、并入笔记库）
- verify：回答事后核查（断言拆分 + 逐条比对证据）与引用编号规则检查

导入本包即会注册 contextualize / rerank / verify 三个用途的离线模拟输出。
"""
from __future__ import annotations

from . import ingest, kb, verify  # noqa: F401  导入即注册 mock

__all__ = ["ingest", "kb", "verify"]
