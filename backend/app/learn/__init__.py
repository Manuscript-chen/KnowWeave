"""学习引擎（SPEC §4）：FSRS 间隔重复、学习者模型 / 教学策略老虎机、题库与错题本、每日计划。

子模块：
- fsrs.py       FSRS-4.5 调度（review_cards / review_logs）
- learner.py    学习画像、教学指令、学习信号、Thompson 采样教学策略
- exercises.py  题集 / 题目 CRUD、导入、AI 出题、经典题检索、判分、错题本、交错练习
- planner.py    目标、每日计划、推荐、周报、停车场

本文件只放跨子模块共享的轻量定义，避免循环导入。
"""
from __future__ import annotations

from typing import Any

from ..errors import AppError, coerce_error_code


class NotFound(AppError, ValueError):
    """资源不存在。继承 AppError 与 ValueError：全局处理器返回 404 结构化错误，兼容旧 API 层的 except NotFound/ValueError。"""

    def __init__(
        self,
        error_code: str = "ERR_NOT_FOUND",
        *,
        status_code: int = 404,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
    ) -> None:
        code, det = coerce_error_code(error_code, "ERR_NOT_FOUND", detail=detail)
        super().__init__(code, status_code=status_code, params=params, detail=det)


__all__ = ["NotFound"]
