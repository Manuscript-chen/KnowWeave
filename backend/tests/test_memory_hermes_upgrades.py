"""记忆系统 × Hermes 架构融合升级专项测试。

覆盖要点：
1. 会话级真冻结前缀快照（Frozen Session Prefix）：中途学习信号变化/切换概念学科绝不改写 static system 前缀，变化走 <learner_delta>；
2. 动态上下文增量瘦身（Delta Context）：已冻结核心记忆不重复进 <memory>；同主题追问压缩重复图谱/摘要/出处并省 Token，严格模式或显式要出处时仍给全文；
3. Anthropic 多步工具调用 <turn_context> 防漂移：始终锚定在真实用户消息 U_k 上，绝不漂移到 tool_result 块；
4. Hermes 硬容量反压机制：V2/V6 memory 工具超 2200 字拒写、V3 core_memory 超 420 字拒写并提示合并精简；
5. C++17 批量向量排序、参数化时序冲突更新、外部记忆策略插件注册（register_strategy）与 Memory Lab 兼容；
6. SQLite FTS5 跨会话原文检索（messages_fts + search_past_sessions 工具）；
7. 程序性记忆技能自进化（manage_skill: create/patch/archive/restore + 内置技能保护 + 14 天陈旧 / 30 天归档老化治理）；
8. C++17 原生核接入验证：graph.ppr 经由 accel.ppr_power 与 fsrs.due_cards 经由 accel.fsrs_retrievability_batch。
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from app import accel, db
from app.graph import graph
from app.harness import agent, context as ctxeng, protocol, replay, seed, sessions, tools
from app.learn import fsrs, learner
from app.memory import strategies
from app.memory.base import ContextPack, LearningEvent, MemoryStrategy
from app.providers.anthropic import AnthropicProvider
from app.providers.base import ChatRequest, Message, ToolCall
from app.vault import store


def _collect_events(gen_factory):
    async def _run():
        return [ev async for ev in gen_factory()]

    return asyncio.run(_run())


def test_anthropic_turn_context_anchored_across_multistep_tool_calls():
    """Anthropic 协议下，单轮 Step 0 → Step 1 → Step 2 工具循环中 <turn_context> 始终锚定在 U_k，绝不漂移到 tool_result。"""
    an = AnthropicProvider(
        {"id": "an1", "name": "an1", "provider": "anthropic", "base_url": "https://example.invalid", "model": "claude-3-7-sonnet", "context_window": 200000, "max_output": 4096},
        "dummy",
    )
    sys_static = "你是严谨的数学导师。" * 40
    dyn = "<memory>- 用户目标是考研数学一</memory>"

    step0 = an._body(ChatRequest(
        messages=[Message("user", "帮我查一下傅里叶级数笔记并算个积分")],
        system=sys_static,
        system_dynamic=dyn,
    ))
    step1 = an._body(ChatRequest(
        messages=[
            Message("user", "帮我查一下傅里叶级数笔记并算个积分"),
            Message("assistant", "", tool_calls=[ToolCall("tc_1", "search_notes", {"query": "傅里叶"})]),
            Message("tool", "[1] 傅里叶级数笔记原文", tool_call_id="tc_1", name="search_notes"),
        ],
        system=sys_static,
        system_dynamic=dyn,
    ))
    step2 = an._body(ChatRequest(
        messages=[
            Message("user", "帮我查一下傅里叶级数笔记并算个积分"),
            Message("assistant", "", tool_calls=[ToolCall("tc_1", "search_notes", {"query": "傅里叶"})]),
            Message("tool", "[1] 傅里叶级数笔记原文", tool_call_id="tc_1", name="search_notes"),
            Message("assistant", "", tool_calls=[ToolCall("tc_2", "calculate", {"expression": "integrate(sin(x), x)"})]),
            Message("tool", "-cos(x)", tool_call_id="tc_2", name="calculate"),
        ],
        system=sys_static,
        system_dynamic=dyn,
    ))

    # Step 0 / Step 1 / Step 2 中，第 0 条真实用户消息（含 <turn_context>）完全逐字节一致！
    assert step0["messages"][0] == step1["messages"][0] == step2["messages"][0]
    assert any("<turn_context>" in (b.get("text") or "") for b in step1["messages"][0]["content"])
    # tool_result 块里绝不能混入 <turn_context>
    assert all(b.get("type") == "tool_result" for b in step1["messages"][2]["content"])
    assert all(b.get("type") == "tool_result" for b in step2["messages"][4]["content"])


def test_frozen_session_prefix_immutable_mid_session_and_delta_emitted(monkeypatch):
    """会话启动后冻结 <learner> 与 <frozen_memory>；即使中途学习画像改变或切换学科，static 仍 100% 逐字节不变，变化进 <learner_delta>。"""
    seed.seed()
    v6 = strategies.get_strategy("v6")
    v6.clear()
    asyncio.run(v6.ingest(LearningEvent("message", role="user", content="我的目标是准备考研数学一，目前卡在换元积分。")))
    learner.update_profile({"goal": "考研数学一", "prefs": {"pace": "normal"}})

    cap = replay.ReplayCaptureProvider([
        {"assistant": "第1轮：我们先梳理换元积分的上下限同步替换规律。"},
        {"assistant": "第2轮：放慢节奏，用具体例子一步步核对。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="冻结前缀验证", mode="chat", memory_strategy="v6")
    sid = sess["id"]

    evs1 = _collect_events(lambda: agent.run_turn(sid, "讲讲换元积分为什么常错上下限"))
    assert len(cap.captured_requests) == 1
    sys_t1 = cap.captured_requests[0].system or ""
    assert "<learner>" in sys_t1
    assert "<study_memory>" in sys_t1
    assert "<frozen_memory>" not in sys_t1
    assert "换元积分" in sys_t1
    # 已冻结进静态前缀的核心记忆不应重复塞进第 1 轮尾部动态 <memory>
    assert "用户 卡住 换元积分" not in (cap.captured_requests[0].system_dynamic or "")

    # 会话中途：用户连续触发负向学习信号 + 修改目标，导致实时 learner.teaching_instruction() 发生明显变化
    learner.update_profile({"goal": "攻克线性代数特征值", "prefs": {"pace": "slow"}})
    learner.record_signal("lost", subject="数学")
    learner.record_signal("lost", subject="数学")

    evs2 = _collect_events(lambda: agent.run_turn(sid, "刚才那步没听懂，再慢点讲一下"))
    assert len(cap.captured_requests) == 2
    sys_t2 = cap.captured_requests[1].system or ""
    dyn_t2 = cap.captured_requests[1].system_dynamic or ""

    # 核心断言：static 100% 逐字节冻结不变，而实时变化通过 <learner_delta> 及时生效
    assert sys_t1 == sys_t2
    assert "<learner_delta>" in dyn_t2
    assert "放慢" in dyn_t2 or "线性代数" in dyn_t2
    usage2 = next(e for e in evs2 if e.get("type") == "usage")
    assert usage2.get("frozen_prefix_reused") is True
    assert usage2.get("prefix_reused") is True
    assert any(e.get("type") == "done" for e in evs1)


def test_delta_context_slims_repeated_sources_on_same_topic_followup(monkeypatch):
    """同主题连续追问时，相同长笔记证据自动压缩为 1 行索引显著省 Token；显式要原文或严格模式时自动恢复全文。"""
    seed.seed()
    long_note = (
        "Dijkstra 最短路算法的核心前提是图中所有边权均为非负数。"
        "其贪心不变式在于：每次从优先队列弹出的未确定顶点 u，其当前距离 dist[u] 必然已是源点到 u 的最短距离。"
        "若存在负权边，后续绕行负权边可能使已出队顶点距离更短，从而破坏这一单调不变式。"
    ) * 5
    store.create_note("Dijkstra不变式详解", long_note, folder="算法")
    ctxeng.invalidate_all()

    cap = replay.ReplayCaptureProvider([
        {"assistant": "第1轮已结合笔记解释非负边权不变式。"},
        {"assistant": "第2轮补充说明贪心选择性质。"},
        {"assistant": "第3轮逐字对照笔记原文回复。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="增量瘦身验证", mode="chat", memory_strategy="v0")
    sid = sess["id"]

    _collect_events(lambda: agent.run_turn(sid, "讲讲 Dijkstra 最短路算法核心前提与贪心不变式为什么要求边权非负"))
    evs2 = _collect_events(lambda: agent.run_turn(sid, "继续讲 Dijkstra 最短路算法核心前提与贪心不变式为什么要求边权非负"))
    _collect_events(lambda: agent.run_turn(sid, "请对照笔记原文逐字引用 Dijkstra 最短路算法核心前提与贪心不变式"))

    dyn1 = cap.captured_requests[0].system_dynamic or ""
    dyn2 = cap.captured_requests[1].system_dynamic or ""
    dyn3 = cap.captured_requests[2].system_dynamic or ""

    assert "<sources>" in dyn1 and "贪心不变式" in dyn1
    # 第 2 轮同主题追问：保留 <sources> 索引不清空，但体积大幅瘦身
    assert "<sources>" in dyn2 and "前轮已提供" in dyn2
    assert len(dyn2) < len(dyn1) * 0.75
    ctx_ev2 = next(e for e in evs2 if e.get("type") == "context")["report"]
    assert ctx_ev2.get("delta_mode") is True
    assert int(ctx_ev2.get("delta_saved_tokens") or 0) > 20
    # 第 3 轮显式要求“原文/引用”：自动恢复完整证据正文
    assert "贪心不变式" in dyn3 and len(dyn3) > len(dyn2)


def test_hermes_hard_capacity_backpressure_and_parameter_conflict():
    """V2/V6 memory 工具超 2200 字拒写、V3 core_memory 超 420 字拒写；V4/V6 支持参数化数值冲突软失效。"""
    v2 = strategies.get_strategy("v2")
    v2.clear()
    too_long_v2 = "学习记录条目内容。" * 300  # > 2200 字
    res_v2_fail = asyncio.run(v2.call_tool("memory", {"command": "create", "path": "big.md", "file_text": too_long_v2}))
    assert "写入失败" in res_v2_fail and "2200" in res_v2_fail
    assert "文件不存在" in asyncio.run(v2.call_tool("memory", {"command": "view", "path": "big.md"}))

    res_v2_ok = asyncio.run(v2.call_tool("memory", {"command": "create", "path": "big.md", "file_text": "精简后的核心学习要点\n"}))
    assert "已创建" in res_v2_ok and "/2200 字" in res_v2_ok
    view_out = asyncio.run(v2.call_tool("memory", {"command": "view", "path": "big.md"}))
    assert "/2200 字" in view_out

    v3 = strategies.get_strategy("v3")
    v3.clear()
    too_long_v3 = "学习者背景与长期规划详细描述。" * 40  # > 420 字
    res_v3_fail = asyncio.run(v3.call_tool("core_memory_append", {"block": "learner", "content": too_long_v3}))
    assert "写入失败" in res_v3_fail and "420" in res_v3_fail and "core_memory_replace" in res_v3_fail
    res_v3_ok = asyncio.run(v3.call_tool("core_memory_append", {"block": "learner", "content": "擅长 Python，偏好类比讲解"}))
    assert "已追加" in res_v3_ok and "/420 字" in res_v3_ok

    # V4/V6 参数化数值变更冲突检测：同一主体+谓词下数值更新自动软失效旧边
    assert strategies._is_triple_conflict("目标", "目标", "每天学习75分钟", "每天学习30分钟") is True
    assert strategies._is_triple_conflict("偏好", "偏好", "每天学习75分钟", "每天学习30分钟") is True


def test_pluggable_external_memory_strategy_and_memory_lab(client):
    """支持通过 register_strategy 注册外部/插件记忆策略，自动接入 /api/memory 与 Memory Lab 对比。"""

    class CustomExternalMemory(MemoryStrategy):
        id = "ext_honcho_mock"
        name = "外部插件 · Honcho 模拟"
        description = "测试可插拔外部记忆服务"

        def __init__(self) -> None:
            self._notes: list[str] = []

        async def ingest(self, ev: LearningEvent) -> None:
            if ev.content:
                self._notes.append(ev.content)

        async def retrieve(self, query: str, budget: int = 1200, session_id: str | None = None) -> ContextPack:
            txt = "\n".join(f"- [外部推理] {n}" for n in self._notes[-3:])
            items = [{"id": f"e{i}", "kind": "external", "content": n, "score": 0.95} for i, n in enumerate(self._notes[-3:])]
            return ContextPack(self.id, txt, items, len(txt), [])

        def inspect(self) -> list[dict]:
            return [{"id": f"e{i}", "kind": "external", "content": n} for i, n in enumerate(self._notes)]

        def edit(self, item_id: str, content: str | None) -> None:
            pass

    ext = CustomExternalMemory()
    strategies.register_strategy(ext)
    try:
        listed = client.get("/api/memory/strategies").json()
        assert any(s["id"] == "ext_honcho_mock" and s["builtin"] is False for s in listed)
        asyncio.run(ext.ingest(LearningEvent("message", role="user", content="用户偏好用线性代数几何视角理解 SVD")))
        cmp_res = client.post("/api/memory/lab/compare", json={"question": "我喜欢怎么学 SVD？", "a": "v0", "b": "ext_honcho_mock"}).json()
        assert "SVD" in cmp_res["b"]["context"]
    finally:
        assert strategies.unregister_strategy("ext_honcho_mock") is True


def test_fts5_search_past_sessions_tool():
    """SQLite FTS5 跨会话全文搜索：精准召回其他历史会话中的推导与反例，并尊重 exclude_current。"""
    s_old = sessions.create_session(title="拉格朗日中值定理讨论", mode="chat")
    sessions.add_message(s_old["id"], "user", "为什么柯西中值定理要求分母导数 g'(x) 不为零？")
    sessions.add_message(s_old["id"], "assistant", "反例：若在区间内存在 g'(c)=0，则比值会出现 0/0 未定式，经典螺旋线参数曲线反例即可打破结论。")

    s_cur = sessions.create_session(title="当前新对话", mode="chat")
    sessions.add_message(s_cur["id"], "user", "当前会话里提到的螺旋线只是一个随口例子。")

    # 排除当前会话时，仅命中历史会话
    hits = sessions.search_past_sessions("螺旋线 反例", k=5, exclude_session_id=s_cur["id"])
    assert len(hits) >= 1
    assert all(h["session_id"] == s_old["id"] for h in hits)
    assert "螺旋线" in hits[0]["snippet"]

    # 通过工具执行也能正确登记引用并输出出处
    tctx = tools.ToolContext(session_id=s_cur["id"])
    out = asyncio.run(tools.execute("search_past_sessions", {"query": "螺旋线", "k": 4}, tctx))
    assert "拉格朗日中值定理讨论" in out
    assert len(tctx.sources) >= 1

    # 删除历史会话后同步清理 FTS5 索引
    sessions.delete_session(s_old["id"])
    assert sessions.search_past_sessions("螺旋线", k=5, exclude_session_id=s_cur["id"]) == []


def test_procedural_skill_manage_and_aging_curation(client):
    """程序性记忆技能闭环：create / patch / archive / restore + 内置保护 + 14 天陈旧 / 30 天归档老化治理。"""
    seed.seed()
    tctx = tools.ToolContext(session_id="sess_sk")

    # 1. 创建个人程序性技能
    c_out = asyncio.run(tools.execute("manage_skill", {
        "action": "create",
        "skill_id": "ode_check",
        "name": "常微分方程验算套路",
        "description": "求解一阶/二阶常微分方程时的标准核验清单",
        "instructions": "1. 先判别方程类型（可分离/线性/伯努利）；2. 求出通解后务必求导代回原方程验算。",
        "trigger": "微分方程|ODE|通解",
    }, tctx))
    assert "已创建程序性技能" in c_out
    assert protocol.get_skill_by_id("ode_check") is not None

    # 2. 局部 patch 修补（并校验硬字数上限拦截）
    p_out = asyncio.run(tools.execute("manage_skill", {
        "action": "patch",
        "skill_id": "ode_check",
        "old_str": "伯努利",
        "new_str": "伯努利/齐次",
    }, tctx))
    assert "已局部修补" in p_out
    assert "伯努利/齐次" in protocol.get_skill_by_id("ode_check")["instructions"]

    over_out = asyncio.run(tools.execute("manage_skill", {
        "action": "create",
        "skill_id": "too_big_skill",
        "name": "超长技能",
        "instructions": "冗长步骤。" * 700,
    }, tctx))
    assert "失败" in over_out and str(protocol.SKILL_MAX_CHARS) in over_out

    # 3. 保护内置技能不被修改或归档
    prot_out = asyncio.run(tools.execute("manage_skill", {"action": "archive", "skill_id": "socratic"}, tctx))
    assert "受保护" in prot_out

    # 4. 老化治理：14 天未用标 stale（使用后自动复活），30 天未用自动归档
    now_dt = datetime.now(timezone.utc)
    t_16d = (now_dt - timedelta(days=16)).isoformat(timespec="seconds")
    db.update("skills", "id", "ode_check", {"last_used": t_16d})
    res_cur1 = client.post("/api/harness/skills/curate", json={"stale_days": 14, "archive_days": 30}).json()
    assert "ode_check" in res_cur1["stale_ids"]
    assert db.q1("SELECT status FROM skills WHERE id='ode_check'")["status"] == "stale"

    # 通过 load_skill 使用后自动复活为 active 且 use_count +1
    asyncio.run(tools.execute("load_skill", {"skill_id": "ode_check"}, tctx))
    row_revived = db.q1("SELECT status, use_count FROM skills WHERE id='ode_check'")
    assert row_revived["status"] == "active" and int(row_revived["use_count"]) >= 2

    # 35 天未用自动归档，归档后不再出现在启用目录中
    t_35d = (now_dt - timedelta(days=35)).isoformat(timespec="seconds")
    db.update("skills", "id", "ode_check", {"last_used": t_35d})
    res_cur2 = protocol.curate_stale_skills(stale_days=14, archive_days=30)
    assert "ode_check" in res_cur2["archived_ids"]
    assert protocol.get_skill_by_id("ode_check") is None

    # restore 恢复
    r_out = asyncio.run(tools.execute("manage_skill", {"action": "restore", "skill_id": "ode_check"}, tctx))
    assert "已恢复" in r_out
    assert protocol.get_skill_by_id("ode_check") is not None


def test_cpp_ppr_and_fsrs_batch_integration():
    """验证 graph.ppr 经由 C++17 accel.ppr_power 与 fsrs.due_cards 经由 accel.fsrs_retrievability_batch 数值精确。"""
    c1 = asyncio.run(graph.upsert_concept("三角函数", "数学"))
    c2 = asyncio.run(graph.upsert_concept("欧拉公式", "数学"))
    c3 = asyncio.run(graph.upsert_concept("傅里叶级数", "数学"))
    graph.add_link(c1["id"], c2["id"], "prereq", confirmed=True)
    graph.add_link(c2["id"], c3["id"], "prereq", confirmed=True)

    ranked = dict(graph.ppr([c1["id"]], k=3, alpha=0.15))
    assert len(ranked) == 3
    # 无向链 c1-c2-c3 (alpha=0.15, mastery=0) 稳态解析解：r2≈0.4595 > r1≈0.3453 > r3≈0.1953，且概率和为 1
    assert abs(sum(ranked.values()) - 1.0) < 1e-6
    assert abs(ranked[c2["id"]] - (0.1275 / 0.2775)) < 1e-4
    assert ranked[c2["id"]] > ranked[c1["id"]] > ranked[c3["id"]] > 0

    # FSRS 批量可提取率与单卡公式一致
    card = fsrs.new_card("card", "note/demo.md", "Q", "A")
    t0 = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
    reviewed = fsrs.review(card["id"], 3, now=t0)
    t_due = t0 + timedelta(days=int(reviewed["scheduled_days"]) + 1)
    due = fsrs.due_cards(now=t_due)
    hit = next(d for d in due if d["id"] == card["id"])
    assert hit["retrievability"] == fsrs.retrievability(reviewed, now=t_due)
    assert hit["retrievability"] > 0.0 and hit["retrievability"] < 1.0
    assert isinstance(accel.is_native_loaded(), bool)
