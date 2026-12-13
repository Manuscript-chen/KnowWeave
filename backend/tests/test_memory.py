"""记忆系统测试（SPEC §5）：V0–V6 存取/预算/编辑、V2/V3 工具调用、V4 时序失效、V5 卡片演化、Memory Lab 对比与 30 天评测。"""
import asyncio

from app.memory import lab, strategies
from app.memory.base import LearningEvent


def test_all_strategies_lifecycle_and_budget():
    for sid in ("v0", "v1", "v2", "v3", "v4", "v5", "v6"):
        s = strategies.get_strategy(sid)
        s.clear()
        asyncio.run(s.ingest(LearningEvent("message", role="user", content="我目标是考研数学一，喜欢例子先行，目前卡在换元积分上下限。")))
        asyncio.run(s.ingest(LearningEvent("session_end", content="完成傅里叶级数学习，理解了正交性。", data={"title": "傅里叶"})))
        pack = asyncio.run(s.retrieve("我在哪里卡住了？目标是什么？", budget=180))
        assert pack.tokens <= 185
        if sid != "v0":
            items = s.inspect()
            assert len(items) >= 1
            first_id = items[0]["id"]
            s.edit(first_id, "手动修正后的记忆条目")
            assert any("手动修正" in it["content"] for it in s.inspect())


def test_v2_and_v3_tools():
    v2 = strategies.get_strategy("v2")
    v2.clear()
    assert "已创建" in asyncio.run(v2.call_tool("memory", {"command": "create", "path": "math.md", "file_text": "薄弱：换元积分\n"}))
    assert "换元积分" in asyncio.run(v2.call_tool("memory", {"command": "view", "path": "math.md"}))
    assert "已更新" in asyncio.run(v2.call_tool("memory", {"command": "str_replace", "path": "math.md", "old_str": "薄弱", "new_str": "已掌握"}))
    assert "已掌握" in asyncio.run(v2.call_tool("memory", {"command": "view", "path": "math.md"}))

    v3 = strategies.get_strategy("v3")
    v3.clear()
    asyncio.run(v3.call_tool("core_memory_append", {"block": "goal", "content": "三个月攻克数学一"}))
    asyncio.run(v3.call_tool("archival_insert", {"content": "傅里叶级数与泰勒展开同属基展开思想"}))
    hit = asyncio.run(v3.call_tool("archival_search", {"query": "基展开"}))
    assert "傅里叶" in hit


def test_v4_temporal_invalidation_and_v5_evolution():
    v4 = strategies.get_strategy("v4")
    v4.clear()
    asyncio.run(v4.ingest(LearningEvent("message", role="user", content="我卡在换元积分。", ts="2026-11-05T10:00:00+00:00")))
    asyncio.run(v4.ingest(LearningEvent("message", role="user", content="我已经掌握了换元积分。", ts="2026-11-20T10:00:00+00:00")))
    items = v4.inspect()
    assert any(it.get("valid_to") for it in items), "旧矛盾状态应被标记 valid_to 而非直接丢失"
    assert any(not it.get("valid_to") and "掌握" in it["content"] for it in items)

    v5 = strategies.get_strategy("v5")
    v5.clear()
    asyncio.run(v5.ingest(LearningEvent("message", role="user", content="泰勒展开是用幂函数作为基函数逼近函数。")))
    asyncio.run(v5.ingest(LearningEvent("message", role="user", content="傅里叶级数是用正交三角函数作为基函数逼近周期函数。")))
    cards = v5.inspect()
    assert len(cards) >= 2
    assert any((c.get("meta") or {}).get("links") for c in cards)


def test_memory_lab_compare_vote_and_eval(client):
    strategies.get_strategy("v6").clear()
    asyncio.run(strategies.get_strategy("v6").ingest(LearningEvent("message", role="user", content="我的目标是考研数学一，卡在欧拉公式。")))

    cmp_res = client.post("/api/memory/lab/compare", json={"question": "我的目标是什么？", "a": "v0", "b": "v6"}).json()
    assert "考研" in cmp_res["b"]["answer"]
    assert cmp_res["a"]["context_tokens"] == 0

    client.post("/api/memory/lab/vote", json={"question": "q1", "a": "v0", "b": "v6", "winner": "b"})
    sb = client.get("/api/memory/lab/scoreboard").json()
    assert sb[0]["strategy"] == "v6" and sb[0]["wins"] == 1

    ev = client.post("/api/memory/lab/eval", json={"strategies": ["v0", "v1", "v4", "v6"], "days": 30}).json()
    scores = {r["strategy"]: r["overall"] for r in ev["results"]}
    assert scores["v0"] == 0.0
    assert scores["v6"] > scores["v0"] and scores["v4"] > scores["v0"]
