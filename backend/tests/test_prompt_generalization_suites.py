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


def test_cross_subject_habits_never_leak_into_context_report_or_delta():
    """回归：学习计算机时，context.report.applied_habits 与 <learner> 严禁混入数学/物理/英语专属习惯；
    化学/经济、英语/历史家族不再误撞；中途忘掉习惯后通过 <learner_delta> 通知模型停用。"""
    from app.harness import context as ctxeng, seed, sessions
    from app.learn import learner

    with prompt_eval._IsolatedEnv():
        learner.update_profile({
            "prefs": {
                "rules": [
                    {"id": "h_math", "subject": "数学", "category": "切入顺序", "text": "数学先给公理前提再推导", "enabled": True},
                    {"id": "h_phy", "subject": "物理", "category": "专属习惯", "text": "物理先画受力分析图", "enabled": True},
                    {"id": "h_cs", "subject": "计算机", "category": "专属习惯", "text": "计算机结合内存布局和代码讲解", "enabled": True},
                    {"id": "h_eng", "subject": "英语", "category": "专属习惯", "text": "英语例句必须标音标与词性", "enabled": True},
                    {"id": "h_chem", "subject": "有机化学", "category": "专属习惯", "text": "化学反应写清电子转移箭头", "enabled": True},
                ]
            }
        })
        hs = seed.settings()

        # 1. 计算机会话：只注入计算机习惯，绝不混入数学/物理/英语/化学
        s_cs = sessions.create_session("学习 · 计算机科学与技术核心原理", mode="tutor", memory_strategy="v6")
        r_cs = asyncio.run(ctxeng.build(s_cs, "指针和地址空间是什么关系？", mode="tutor", hs=hs, model_window=128000))
        cs_ids = [h["id"] for h in (r_cs.report.get("applied_habits") or [])]
        assert cs_ids == ["h_cs"], f"Unexpected applied_habits for CS: {r_cs.report.get('applied_habits')}"
        assert "数学先给公理" not in r_cs.learner_static
        assert "物理先画受力" not in r_cs.learner_static
        assert "英语例句必须标音标" not in r_cs.learner_static
        assert "计算机结合内存布局" in r_cs.learner_static

        # 2. 历史会话绝不混入英语习惯；经济学绝不混入有机化学习惯
        s_hist = sessions.create_session("学习 · 工业革命历史", mode="chat", memory_strategy="v6")
        r_hist = asyncio.run(ctxeng.build(s_hist, "工业革命为什么先发生在英国？", mode="chat", hs=hs, model_window=128000))
        assert (r_hist.report.get("applied_habits") or []) == []

        s_econ = sessions.create_session("学习 · 微观经济学", mode="chat", memory_strategy="v6")
        r_econ = asyncio.run(ctxeng.build(s_econ, "完全竞争市场长期经济利润为何为零？", mode="chat", hs=hs, model_window=128000))
        assert (r_econ.report.get("applied_habits") or []) == []

        # 3. 费曼模式强制清空讲解习惯
        s_feyn = sessions.create_session("学习 · 计算机体系结构", mode="feynman", memory_strategy="v6")
        r_feyn = asyncio.run(ctxeng.build(s_feyn, "我给你讲讲 CPU 缓存局部性", mode="feynman", hs=hs, model_window=128000))
        assert (r_feyn.report.get("applied_habits") or []) == []

        # 4. 会话中途停用计算机习惯后，即使沿用冻结前缀，也通过 <learner_delta> 及时通告并清空 applied_habits
        sessions.update_session(s_cs["id"], {"meta": {"frozen_prefix": r_cs.frozen_prefix}})
        s_cs_after = sessions.get_session(s_cs["id"])
        cur_rules = learner.get_profile()["prefs"]["rules"]
        for r in cur_rules:
            if r["id"] == "h_cs":
                r["enabled"] = False
        learner.update_profile({"prefs": {"rules": cur_rules}})
        r_cs2 = asyncio.run(ctxeng.build(s_cs_after, "那数组连续访问为什么更快？", mode="tutor", hs=hs, model_window=128000))
        assert (r_cs2.report.get("applied_habits") or []) == []
        assert "<learner_delta>" in r_cs2.dynamic and "已关闭此前习惯" in r_cs2.dynamic
