"""多测试集提示词与跨学科泛化回归测试（6 套独立分层测试集 · 65 项场景全覆盖）。

覆盖：
1. core_contracts: 静态前缀零漂移、T1-T5 槽位隔离与英文对等、分步白板色板与融合、三轨路由、多库权威、前置链护栏
2. dev_core: 6 门主力调优学科（编程语言与面向对象 / 计算机系统与嵌入式 / 大学与考研数学 / 中学物理 / 英语与外语 / 人文历史）
3. gen_cross_domain: 8 门跨学科留出泛化学科（有机化学 / 经济学 / 法学民法 / 自动控制 / 分子生物学 / 音乐理论 / 小学数学 / 前沿AI英文论文）
4. gen_multi_turn: 8 组长程多轮状态演化剧本
5. gen_bilingual: 6 项中英双语与混语资料泛化场景
6. adversarial_negative: 10 项负样本防误触与安全对抗边界场景
"""
from __future__ import annotations

import asyncio

import pytest

from app.harness import prompt_eval


def test_six_generalization_datasets_exist_and_cover_fourteen_disciplines():
    datasets = prompt_eval.list_datasets()
    suite_ids = {d["suite_id"] for d in datasets}
    assert {
        "core_contracts",
        "dev_core",
        "gen_cross_domain",
        "gen_multi_turn",
        "gen_bilingual",
        "adversarial_negative",
        "live_blind",
    }.issubset(suite_ids)
    dev = next(d for d in datasets if d["suite_id"] == "dev_core")
    held = next(d for d in datasets if d["suite_id"] == "gen_cross_domain")
    blind = next(d for d in datasets if d["suite_id"] == "live_blind")
    assert len(dev["disciplines"]) == 6
    assert len(held["disciplines"]) == 8
    assert len(blind["disciplines"]) == 6
    # Dev、Held-Out 与 Live-Blind 三组学科集合严格两两互不相交（共 20 门学科）
    assert set(dev["disciplines"]).isdisjoint(set(held["disciplines"]))
    assert set(dev["disciplines"]).isdisjoint(set(blind["disciplines"]))
    assert set(held["disciplines"]).isdisjoint(set(blind["disciplines"]))


@pytest.mark.parametrize(
    "suite_id",
    [
        "core_contracts",
        "dev_core",
        "gen_cross_domain",
        "gen_multi_turn",
        "gen_bilingual",
        "adversarial_negative",
    ],
)
def test_prompt_generalization_suite_passes(suite_id: str):
    res = asyncio.run(prompt_eval.run_all_suites(live=False, suite_filter=[suite_id]))
    failed = [f"{c['id']} ({c['discipline']}): {c['detail']}" for c in res["cases"] if not c["passed"]]
    assert res["ok"], f"Suite {suite_id} failed ({len(failed)}/{res['total']}): " + " | ".join(failed)
