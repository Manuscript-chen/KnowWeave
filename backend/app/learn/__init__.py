"""学习引擎（SPEC §4）：FSRS 间隔重复、学习者模型 / 教学策略老虎机、题库与错题本、每日计划。

子模块：
- fsrs.py       FSRS-4.5 调度（review_cards / review_logs）
- learner.py    学习画像、教学指令、学习信号、Thompson 采样教学策略
- exercises.py  题集 / 题目 CRUD、导入、AI 出题、经典题检索、判分、错题本、交错练习
- planner.py    目标、每日计划、推荐、周报、停车场

本文件只放跨子模块共享的轻量定义，避免循环导入。
"""
from __future__ import annotations


class NotFound(ValueError):
    """资源不存在。继承 ValueError：未被捕获时由全局处理器返回 400，API 层可单独映射为 404。"""


__all__ = ["NotFound"]
