"""KV 提示缓存前缀稳定性专项回归测试（K1–K5，覆盖 10 大核心场景，全隔离执行）。"""
from __future__ import annotations

import asyncio
import hashlib
import json

from app import config, db


def _collect_events(gen_factory):
    async def _run():
        return [ev async for ev in gen_factory()]

    return asyncio.run(_run())


def _strip_anth_cache_control(msg: dict) -> dict:
    """剥离 Anthropic 在滚动倒数第二条消息上动态挂载的 cache_control 标记，以便逐字节比对内容前缀。"""
    out = dict(msg)
    c = out.get("content")
    if isinstance(c, list):
        out["content"] = [{k: v for k, v in b.items() if k != "cache_control"} if isinstance(b, dict) else b for b in c]
    return out


def test_01_multiturn_wire_prefix_byte_identical_openai_and_anthropic(monkeypatch):
    """K1: 连续 4 轮真实对话（含第 2 轮工具调用），OpenAI 与 Anthropic 线缆 tools + static + 全部前序历史 100% 逐字节恒等。"""
    from app.harness import agent, context as ctxeng, replay, seed, sessions
    from app.providers.anthropic import AnthropicProvider
    from app.providers.base import ToolCall
    from app.providers.openai_compat import OpenAICompatProvider
    from app.vault import store

    seed.seed()
    store.create_note("Cache写回策略", "写回法（Write-Back）仅在替换脏块时写回主存，借助脏位标记减少主存带宽占用。", folder="计算机组成原理")
    ctxeng.invalidate_all()

    cap = replay.ReplayCaptureProvider([
        {"assistant": "第 1 轮：写回法只修改 Cache 并将脏位置 1，延迟到淘汰时再写回主存。"},
        {"tool_calls": [{"id": "tc_s1", "name": "search_notes", "arguments": {"query": "Cache写回策略"}}]},
        {"assistant": "第 2 轮：结合你的笔记 [1]，写直达每次写都同步主存，写回法借助脏位降低写带宽。"},
        {"assistant": "第 3 轮：在多核一致性下，MESI 协议通过 Modified 状态维护脏块的独占所有权。"},
        {"assistant": "第 4 轮：总结来说，局部性原理配合脏位与 MESI 构成了现代分层缓存核心。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="KV线缆四轮验证", mode="chat", memory_strategy="v0")
    sid = sess["id"]

    _collect_events(lambda: agent.run_turn(sid, "讲讲 Cache 写回法为什么需要脏位"))
    _collect_events(lambda: agent.run_turn(sid, "帮我查一下笔记并对比写回法与写直达法"))
    _collect_events(lambda: agent.run_turn(sid, "多核处理器下脏位怎么配合 MESI 协议工作"))
    _collect_events(lambda: agent.run_turn(sid, "请用一句话收束前面四轮的缓存一致性主线"))

    # 4 轮共 5 次调用：Turn1(0), Turn2-Step0(1), Turn2-Step1(2), Turn3(3), Turn4(4)
    assert len(cap.captured_requests) == 5

    oa = OpenAICompatProvider(
        {"id": "oa", "name": "oa", "provider": "openai", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen3.8-flash", "context_window": 128000, "max_output": 4096},
        "dummy",
    )
    an = AnthropicProvider(
        {"id": "an", "name": "an", "provider": "anthropic", "base_url": "https://api.anthropic.com", "model": "claude-sonnet-4-5", "context_window": 200000, "max_output": 4096},
        "dummy",
    )

    oa_bodies = [oa._body(r) for r in cap.captured_requests]
    an_bodies = [an._body(r) for r in cap.captured_requests]

    # 1) 5 次调用之间 tools 与 static system 100% 字节恒等；DashScope 零非标 prompt_cache_key
    for i in range(1, len(oa_bodies)):
        assert "prompt_cache_key" not in oa_bodies[i]
        assert json.dumps(oa_bodies[0].get("tools"), ensure_ascii=False) == json.dumps(oa_bodies[i].get("tools"), ensure_ascii=False)
        assert oa_bodies[0]["messages"][0] == oa_bodies[i]["messages"][0]
        assert json.dumps(an_bodies[0].get("tools"), ensure_ascii=False) == json.dumps(an_bodies[i].get("tools"), ensure_ascii=False)
        assert an_bodies[0]["system"] == an_bodies[i]["system"]

    # 2) 每次新请求均 100% 逐字节包含前一次请求的全部 messages 前缀（含前序 user_k 的 <turn_context>、assistant_k、tool_calls、tool_result）
    for i in range(len(oa_bodies) - 1):
        prev_oa = oa_bodies[i]["messages"]
        next_oa = oa_bodies[i + 1]["messages"]
        assert len(next_oa) > len(prev_oa)
        assert next_oa[: len(prev_oa)] == prev_oa, f"OpenAI wire prefix broke between call {i} and {i + 1}"

        prev_an = [_strip_anth_cache_control(m) for m in an_bodies[i]["messages"]]
        next_an = [_strip_anth_cache_control(m) for m in an_bodies[i + 1]["messages"]]
        assert len(next_an) > len(prev_an)
        assert next_an[: len(prev_an)] == prev_an, f"Anthropic wire prefix broke between call {i} and {i + 1}"


def test_02_wire_context_zero_leak_in_ui_export_fts_fork_and_session_end(client, monkeypatch):
    """K1: 隐藏 wire_context 绝不泄漏至前端消息接口、Markdown 导出、FTS 搜索、分叉会话或会话总结原文。"""
    from app.harness import agent, context as ctxeng, replay, seed, session_end, sessions
    from app.vault import store

    seed.seed()
    store.create_note("TLB快表机制", "TLB 是页表项的高速相联缓存，用于加速虚拟地址到物理地址的转换。", folder="操作系统")
    ctxeng.invalidate_all()

    cap = replay.ReplayCaptureProvider([
        {"assistant": "TLB 缓存热点页表项，命中时仅需一次内存访问。"},
        {"assistant": "TLB 未命中时需走多级页表并将结果回填进快表。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="TLB隐私隔离测试", mode="chat", memory_strategy="v0")
    sid = sess["id"]
    _collect_events(lambda: agent.run_turn(sid, "讲讲 TLB 快表为什么能降低有效访问时间"))
    _collect_events(lambda: agent.run_turn(sid, "那 TLB 缺失时的硬件处理流程是什么"))

    # 确认 DB 中确实持久化了 wire_context（确保测试非空转）
    raw_rows = sessions.list_messages(sid)
    user_rows = [r for r in raw_rows if r["role"] == "user"]
    assert any((r.get("meta") or {}).get("wire_context") for r in user_rows)

    # 1) 前端消息 API 零泄漏
    api_msgs = client.get(f"/api/chat/sessions/{sid}/messages").json()
    for m in api_msgs:
        assert "wire_context" not in (m.get("meta") or {})
        assert "<turn_context>" not in (m.get("content") or "")
        assert "<turn_context>" not in json.dumps(m.get("meta") or {}, ensure_ascii=False)

    # 2) Markdown 导出零泄漏
    md_out = sessions.export_markdown(sid)
    assert "<turn_context>" not in md_out
    assert "<sources>" not in md_out

    # 3) FTS5 历史搜索零泄漏
    assert sessions.search_past_sessions("turn_context", k=5) == []

    # 4) compact / non-compact 分叉会话均剥离 wire_context
    for compact_flag in (True, False):
        forked = sessions.fork_session(sid, compact=compact_flag, distilled_summary="简短承接摘要")
        for fm in sessions.list_messages(forked["id"]):
            assert "wire_context" not in (fm.get("meta") or {})

    # 5) session_end 对话拼接原文零泄漏
    dialog = session_end._build_dialog_with_attachments(raw_rows)
    assert "<turn_context>" not in dialog
    assert "<sources>" not in dialog


def test_03_single_turn_multistep_update_plan_state_and_steer_zero_drift(monkeypatch):
    """K1: 同轮多步工具调用 + update_plan_state + 中途 steer 插话，user_k 字节零漂移、不重拼也不飘向 steer。"""
    from app.harness import agent, context as ctxeng, plan_state, replay, seed, sessions
    from app.providers.anthropic import AnthropicProvider
    from app.providers.base import ToolCall
    from app.providers.openai_compat import OpenAICompatProvider
    from app.vault import store

    seed.seed()
    store.create_note("虚拟内存多级页表", "多级页表将页表自身分页以减少连续内存占用。", folder="操作系统")
    ctxeng.invalidate_all()

    sess = sessions.create_session(title="同轮步间防漂移", mode="chat", memory_strategy="v0")
    sid = sess["id"]
    plan_state.set_plan(
        sid,
        [
            {"id": "step_1", "title": "建立分页模型", "status": "in_progress", "note": ""},
            {"id": "step_2", "title": "推导二级页表计算", "status": "pending", "note": ""},
            {"id": "step_3", "title": "完成真题演练", "status": "pending", "note": ""},
        ],
    )

    steered_once = {"done": False}

    class _SteerCaptureProvider(replay.ReplayCaptureProvider):
        async def stream(self, req):
            idx = len(self.captured_requests)
            async for ev in super().stream(req):
                yield ev
            # 在 Step 0 工具返回后（刚要进入 Step 1 前），由 step 1 输出无工具文本前注入一次中途 steer
            if idx == 1 and not steered_once["done"]:
                steered_once["done"] = True
                for rid in list(agent.RUNS.keys()):
                    agent.steer(rid, "顺便把页目录项字节数也算一下")

    cap = _SteerCaptureProvider([
        {
            "tool_calls": [
                {
                    "id": "tc_plan1",
                    "name": "update_plan_state",
                    "arguments": {
                        "steps": [
                            {"id": "step_1", "title": "建立分页模型", "status": "done", "note": "已讲清"},
                            {"id": "step_2", "title": "推导二级页表计算", "status": "in_progress", "note": ""},
                            {"id": "step_3", "title": "完成真题演练", "status": "pending", "note": ""},
                        ],
                        "focus": "推导二级页表计算",
                    },
                }
            ]
        },
        {"assistant": "第 1 步已标记完成，下面进入二级页表地址拆解。"},
        {"assistant": "补充：每项占 4 字节，4KB 页可放 1024 个页目录项。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    _collect_events(lambda: agent.run_turn(sid, "请结合虚拟内存多级页表笔记，推进到第二步推导"))
    assert len(cap.captured_requests) == 3

    oa = OpenAICompatProvider({"id": "oa", "model": "qwen3.8-flash", "base_url": "https://example.invalid/v1"}, "dummy")
    an = AnthropicProvider({"id": "an", "model": "claude-sonnet-4-5", "base_url": "https://api.anthropic.com"}, "dummy")

    oa_s0, oa_s1, oa_s2 = [oa._body(r) for r in cap.captured_requests]
    an_s0, an_s1, an_s2 = [an._body(r) for r in cap.captured_requests]

    # Step 0 / Step 1 / Step 2 的 user_k（messages[1] in OpenAI, messages[0] in Anthropic）100% 逐字节恒等！
    assert oa_s0["messages"][1] == oa_s1["messages"][1] == oa_s2["messages"][1]
    assert "<turn_context>" in oa_s0["messages"][1]["content"]
    # Steer 追加的最后一条 user 消息不含漂移的 <turn_context>
    assert "<turn_context>" not in oa_s2["messages"][-1]["content"]
    assert "页目录项字节数" in oa_s2["messages"][-1]["content"]

    assert _strip_anth_cache_control(an_s0["messages"][0]) == _strip_anth_cache_control(an_s1["messages"][0]) == _strip_anth_cache_control(an_s2["messages"][0])
    assert all("<turn_context>" not in (b.get("text") or "") for b in an_s2["messages"][-1]["content"])


def test_04_mid_session_visual_strictness_skill_switch_static_and_tools_immutable(monkeypatch):
    """K2: 会话中途切换 visual_level、strictness、开关技能及新增自定义技能，tools 与 static SHA-256 100% 恒定，变化进 <runtime_override>。"""
    from app.harness import agent, context as ctxeng, protocol, replay, seed, sessions
    from app.providers.openai_compat import OpenAICompatProvider

    seed.seed()
    ctxeng.invalidate_all()

    cap = replay.ReplayCaptureProvider([
        {"assistant": "第 1 轮常规讲解。"},
        {"assistant": "第 2 轮按严格模式+必配白板讲解。"},
        {"assistant": "第 3 轮关闭白板与图解，识别新增技能。"},
        {"assistant": "第 4 轮保持现状，不重复下发覆写提示。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(
        title="静态前缀冻结v2测试",
        mode="chat",
        memory_strategy="v0",
        settings={"visual_level": 1, "strictness": "balanced"},
    )
    sid = sess["id"]

    # Turn 1: visual=1, balanced
    _collect_events(lambda: agent.run_turn(sid, "讲讲流水线数据冒险与转发机制"))

    # Turn 2: 切 visual=2, strict, 开分步白板技能
    sessions.update_session(sid, {"settings": {"visual_level": 2, "strictness": "strict"}})
    _collect_events(lambda: agent.run_turn(sid, "画图严格说明旁路转发路径", skills=["visual"]))

    # Turn 3: 新增自定义个人技能 + 切 visual=0 + 关分步白板
    res_sk = protocol.manage_skill_action(
        "create",
        skill_id="pipeline_hazard_drill",
        name="流水线冒险速查",
        description="核对 RAW/WAR/WAW 冒险与停顿周期",
        instructions="1. 先标出读写寄存器；2. 区分 load-use 冒险与 ALU-ALU 转发。",
    )
    assert res_sk["ok"] is True
    sessions.update_session(sid, {"settings": {"visual_level": 0, "strictness": "strict"}})
    _collect_events(lambda: agent.run_turn(sid, "不用画图，纯文字核对 load-use 停顿周期", skills=[]))

    # Turn 4: 保持 visual=0, strict，无新变更
    _collect_events(lambda: agent.run_turn(sid, "再举一个两周期停顿的例子", skills=[]))

    assert len(cap.captured_requests) == 4
    oa = OpenAICompatProvider({"id": "oa", "model": "qwen3.8-flash", "base_url": "https://example.invalid/v1"}, "dummy")
    bodies = [oa._body(r) for r in cap.captured_requests]

    tool_shas = [hashlib.sha256(json.dumps(b.get("tools"), ensure_ascii=False, sort_keys=True).encode()).hexdigest() for b in bodies]
    sys_shas = [hashlib.sha256(b["messages"][0]["content"].encode()).hexdigest() for b in bodies]
    assert len(set(tool_shas)) == 1, "tools schema drifted mid-session!"
    assert len(set(sys_shas)) == 1, "system_static drifted mid-session!"

    dyn_list = [r.system_dynamic or "" for r in cap.captured_requests]
    assert "<runtime_override>" not in dyn_list[0]
    assert "<runtime_override>" in dyn_list[1] and "档位更新" in dyn_list[1] and "严格度更新" in dyn_list[1]
    assert "<runtime_override>" in dyn_list[2] and "pipeline_hazard_drill" in dyn_list[2] and "已关闭技能" in dyn_list[2]
    assert "<runtime_override>" not in dyn_list[3], "Unchanged Turn 4 should not repeat runtime_override"


def test_05_consecutive_active_skill_dedup_and_reemit_after_compaction(client, monkeypatch):
    """K1: 连续 3 轮开启分步白板技能时第 2/3 轮瘦身为 1 行延续标记（缩减 > 80%），压缩后自动重新下发完整规范。"""
    from app.harness import agent, context as ctxeng, replay, seed, sessions

    seed.seed()
    ctxeng.invalidate_all()

    cap = replay.ReplayCaptureProvider([
        {"assistant": "第 1 轮已画出分页机制分步白板。"},
        {"assistant": "第 2 轮延续白板讲多级页表。"},
        {"assistant": "第 3 轮延续白板讲快表命中。"},
        {"assistant": "第 4 轮压缩后重新按完整白板规范输出。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="技能去重测试", mode="chat", memory_strategy="v0")
    sid = sess["id"]

    _collect_events(lambda: agent.run_turn(sid, "用白板讲讲分页地址映射", skills=["visual"]))
    _collect_events(lambda: agent.run_turn(sid, "继续用白板讲二级页表", skills=["visual"]))
    _collect_events(lambda: agent.run_turn(sid, "继续用白板讲 TLB 命中加速", skills=["visual"]))

    d1, d2, d3 = [r.system_dynamic or "" for r in cap.captured_requests[:3]]
    assert "<stepboard_synergy>" in d1
    assert "延续本会话已下发规范" in d2 and "<stepboard_synergy>" not in d2
    assert "延续本会话已下发规范" in d3 and "<stepboard_synergy>" not in d3
    assert len(d2) < len(d1) * 0.45

    # 手动压缩会话后，第 4 轮应重新完整下发技能正文
    comp = client.post(f"/api/chat/sessions/{sid}/compact")
    assert comp.status_code == 200
    _collect_events(lambda: agent.run_turn(sid, "压缩后再画一张缺页中断白板", skills=["visual"]))
    d4 = cap.captured_requests[3].system_dynamic or ""
    assert "<stepboard_synergy>" in d4


def test_06_epoch_frozen_microcompaction_zero_rewrite_between_watermarks():
    """K3: 离散水位锁存微压缩：触及 75% 水位批量锁存一次后，两水位之间的后续多轮绝不改写任何新旧历史消息。"""
    from app.harness import agent, sessions
    from app.providers.base import ToolCall

    s = sessions.create_session("离散水位微压缩测试", mode="chat")
    sid = s["id"]

    # 构造 1 条早期超大工具输出（> 3375 tokens）+ 2 轮普通对话，使首次总 token 超过 budget=4500 的 75%（3375）
    sessions.add_message(sid, "user", "第 1 轮查教材原文")
    sessions.add_message(sid, "assistant", "", tool_calls=[ToolCall("tc_1", "search_kb", {"query": "虚存"})])
    huge_tool_1 = "【教材第一段原始摘录】" + ("多级页表按页目录索引逐级寻址以节省内存空间。" * 260)
    t1_row = sessions.add_message(sid, "tool", huge_tool_1, tool_call_id="tc_1", name="search_kb")
    sessions.add_message(sid, "assistant", "第 1 轮已整理多级页表。")
    sessions.add_message(sid, "user", "第 2 轮追问快表")
    sessions.add_message(sid, "assistant", "第 2 轮讲解快表。")
    u3 = sessions.add_message(sid, "user", "第 3 轮追问缺页")

    hist1, _, _ = asyncio.run(
        agent.load_history(
            sessions.get_session(sid),
            4500,
            {"keep_tool_results": 2, "compact_threshold": 0.95},
            current_user_mid=u3["id"],
            model_window=16000,
        )
    )
    # 第 1 次触发水位：t1 被永久锁存入 microcompact_pruned_ids 并修剪，总 token 回落到 ~2100（远低于下一 3375 水位）
    sess_after_1 = sessions.get_session(sid)
    assert t1_row["id"] in (sess_after_1.get("meta") or {}).get("microcompact_pruned_ids", [])
    t1_msg = next(m for m in hist1 if m.tool_call_id == "tc_1")
    assert "...[较早工具 " in t1_msg.content

    # 在未达到下一水位前，新增第 3 轮中等工具输出 t2（> 320 token，总 token 仍 <= 3375），再连续追加 3 轮对话
    sessions.add_message(sid, "assistant", "", tool_calls=[ToolCall("tc_2", "search_notes", {"query": "缺页"})])
    med_tool_2 = "【第二条中等工具结果】" + ("缺页异常触发操作系统调页并更新页表有效位与修改位。" * 18)
    sessions.add_message(sid, "tool", med_tool_2, tool_call_id="tc_2", name="search_notes")
    sessions.add_message(sid, "assistant", "第 3 轮已回答缺页异常。")

    snapshots: list[tuple[str, str]] = []
    for k in range(4, 7):
        uk = sessions.add_message(sid, "user", f"第 {k} 轮简短追问")
        hk, _, _ = asyncio.run(
            agent.load_history(
                sessions.get_session(sid),
                4500,
                {"keep_tool_results": 2, "compact_threshold": 0.95},
                current_user_mid=uk["id"],
                model_window=16000,
            )
        )
        m1 = next(m for m in hk if m.tool_call_id == "tc_1")
        m2 = next(m for m in hk if m.tool_call_id == "tc_2")
        snapshots.append((m1.content, m2.content))
        sessions.add_message(sid, "assistant", f"第 {k} 轮简短回答")

    # 两水位之间的全部 3 轮：t1 确定性保持修剪态、t2 零改写保持原文不变！
    assert all(s1 == snapshots[0][0] and "...[较早工具 " in s1 for s1, _ in snapshots)
    assert all(s2 == med_tool_2 for _, s2 in snapshots)


def test_07_mem_consolidate_hysteresis_breaks_13_to_13_infinite_loop(monkeypatch):
    """K4: V6.consolidate 迟滞收缩至 11 条 + hooks 抬高门槛，彻底打破 13→13 无限死循环。"""
    from app.harness import hooks, sessions
    from app.memory import strategies as mem_strat

    v6 = mem_strat.get_strategy("v6")
    v6.clear()
    for i in range(16):
        mem_strat._insert_item("v6", "episode", f"学习记录编号 {i}：推导了虚拟内存与页表机制第 {i} 节")

    consolidate_calls = {"n": 0}
    orig_consolidate = v6.consolidate

    async def _spy_consolidate():
        consolidate_calls["n"] += 1
        return await orig_consolidate()

    monkeypatch.setattr(v6, "consolidate", _spy_consolidate)

    # 手动跑一次整理：16 条应迟滞收缩到 11 条（保留 10 + 1 条阶段汇总）
    res = asyncio.run(v6.consolidate())
    assert res["consolidated"] >= 5
    ep_after = db.q1("SELECT COUNT(*) AS n FROM memory_items WHERE strategy='v6' AND kind='episode'")["n"]
    assert ep_after <= 11
    assert consolidate_calls["n"] == 1

    # 继续通过 hooks 跑 5 轮对话（即便总记录加上三元组 > 24 条），不应再反复触发 mem_consolidate！
    for j in range(18):
        mem_strat._insert_item("v6", "triple", f"用户 掌握 概念_{j}", key=f"用户|掌握|概念_{j}")
    sess = sessions.create_session("记忆整理测试", mode="chat", memory_strategy="v6")
    for k in range(5):
        hctx = hooks.HookContext(
            "after_turn",
            sessions.get_session(sess["id"]),
            f"run_{k}",
            user_text="好的",
            answer="收到",
        )
        asyncio.run(hooks._memory_ingest(hctx, {}))
    assert consolidate_calls["n"] == 1, f"mem_consolidate looped unexpectedly: {consolidate_calls['n']} calls"


def test_08_mem_triples_three_tier_gating_high_signal_batch4_and_ack_skip(monkeypatch):
    """K4: v6 对话记忆三层门控——纯确认 0 调用、高信号当轮即时抽、普通问答攒 4 轮合批抽 1 次（或 session_end 前 flush）。"""
    from app.harness import hooks, sessions
    from app.memory import strategies as mem_strat

    v6 = mem_strat.get_strategy("v6")
    v6.clear()
    ingest_calls: list[dict] = []

    async def _spy_ingest(ev):
        ingest_calls.append({"content": ev.content, "data": dict(ev.data or {})})

    monkeypatch.setattr(v6, "ingest", _spy_ingest)
    sess = sessions.create_session("三层记忆门控测试", mode="chat", memory_strategy="v6")
    sid = sess["id"]

    # Layer 0: 纯确认/短寒暄 → 0 次调用，不入缓冲
    for ack in ("继续", "好的", "谢谢", "明白"):
        hctx = hooks.HookContext("after_turn", sessions.get_session(sid), "r_ack", user_text=ack, answer="好的。")
        asyncio.run(hooks._memory_ingest(hctx, {}))
    assert len(ingest_calls) == 0
    assert (sessions.get_session(sid).get("meta") or {}).get("mem_pending_buffer") in (None, [])

    # Layer 1: 高价值个人状态/考纲变更 → 当轮立即抽取
    hctx_hi = hooks.HookContext(
        "after_turn",
        sessions.get_session(sid),
        "r_hi",
        user_text="我决定改考数学二了，不考概率论，每天保证学习 90 分钟。",
        answer="已了解你的考纲调整。",
    )
    asyncio.run(hooks._memory_ingest(hctx_hi, {}))
    assert len(ingest_calls) == 1
    assert "数学二" in ingest_calls[0]["content"]

    # Layer 2: 前 3 轮普通学科问答 → 0 次即时调用，暂存缓冲
    qa_turns = [
        "请问 Cache 组相联映射下主存地址的三个字段分别怎么划分？",
        "直接映射与全相联映射在硬件比较器数量上有什么区别？",
        "块内偏移位数是由什么参数决定的？请结合字节编址说明。",
    ]
    for idx, q in enumerate(qa_turns):
        hctx_q = hooks.HookContext("after_turn", sessions.get_session(sid), f"r_q{idx}", user_text=q, answer="解释如下。")
        asyncio.run(hooks._memory_ingest(hctx_q, {}))
    assert len(ingest_calls) == 1
    buf = (sessions.get_session(sid).get("meta") or {}).get("mem_pending_buffer") or []
    assert len(buf) == 3

    # 第 4 轮普通问答到达 → 合批触发 1 次 ingest 并清空缓冲
    hctx_q4 = hooks.HookContext(
        "after_turn",
        sessions.get_session(sid),
        "r_q3",
        user_text="相联度从 2 路提高到 4 路对冲突缺失率有什么影响？",
        answer="冲突缺失率会下降。",
    )
    asyncio.run(hooks._memory_ingest(hctx_q4, {}))
    assert len(ingest_calls) == 2
    assert ingest_calls[1]["data"].get("batched") is True
    assert ingest_calls[1]["data"].get("batch_size") == 4
    assert (sessions.get_session(sid).get("meta") or {}).get("mem_pending_buffer") == []


def test_09_session_summary_static_prefix_identical_and_restyle_dialog_shared(monkeypatch):
    """K5: session_summary 跨风格静态 system 前缀 100% 字节恒等（>1100t）且 user 前半段整段对话 100% 共享。"""
    from app.harness import replay, seed, session_end, sessions
    from app.util import count_tokens

    seed.seed()
    sess = sessions.create_session(title="虚拟内存深度复习", mode="chat", topic="操作系统")
    sid = sess["id"]
    sessions.add_message(sid, "user", "请帮我系统梳理多级页表、TLB 快表和有效访问时间 EAT 的计算。")
    sessions.add_message(sid, "assistant", "多级页表把页表自身分页以降低连续内存占用；TLB 缓存热点页表项，命中时 EAT = t_TLB + t_mem。")
    sessions.add_message(sid, "user", "那如果快表缺失且发生缺页中断呢？")
    sessions.add_message(sid, "assistant", "缺失时先查多级页表，若有效位为 0 则触发缺页异常并由操作系统从外存调页。")

    fake_json = json.dumps(
        {
            "title": "虚拟内存与快表加速机制",
            "subject": "操作系统",
            "folder": "操作系统",
            "body": "> [!abstract] 核心洞察\n> 局部性原理支撑 TLB 加速。\n\n## 正文\n详细推导。",
            "concepts": [{"name": "多级页表", "subject": "操作系统", "summary": "分级页表降占用", "mastery": 0.7}],
            "cards": [],
            "parking": [],
            "open_questions": [],
        },
        ensure_ascii=False,
    )
    cap = replay.ReplayCaptureProvider([{"assistant": fake_json}, {"assistant": fake_json}])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(session_end, "llm_for", lambda task="summarize": fake_llm)

    asyncio.run(session_end._build_summary_payload(sid, "deep_logic"))
    asyncio.run(session_end._build_summary_payload(sid, "cornell"))

    sum_reqs = [r for r in cap.captured_requests if r.purpose == "session_summary"]
    assert len(sum_reqs) == 2
    r_deep, r_cornell = sum_reqs[0], sum_reqs[1]

    # 1) 静态 system 100% 逐字节恒等，跨越 1024-token 缓存起算门槛，且不含个体 <learner>
    assert r_deep.system == r_cornell.system
    assert count_tokens(r_deep.system or "") > 1100
    assert "<learner>" not in (r_deep.system or "")

    # 2) user 消息以对话原文前置、风格块后置：两者前半段整段对话 100% 逐字节共享
    u_deep = r_deep.messages[-1].content
    u_cornell = r_cornell.messages[-1].content
    marker = "当前指定笔记风格与排布规范："
    assert marker in u_deep and marker in u_cornell
    prefix_deep = u_deep.split(marker, 1)[0]
    prefix_cornell = u_cornell.split(marker, 1)[0]
    assert prefix_deep == prefix_cornell
    assert "多级页表、TLB 快表和有效访问时间" in prefix_deep


def test_10_all_assembler_callers_split_static_and_dynamic(client, monkeypatch):
    """K5: 全站 assembler 调用（出题/批改/错题剖析/笔记理解提问）均将 system_static 与 system_dynamic 分离传参。"""
    from app.api import notes as notes_api
    from app.harness import replay, seed
    from app.learn import exercises, learner
    from app.vault import store

    seed.seed()
    learner.update_profile({"name": "测试学习者", "goal": "考研408", "major": "计算机"})

    cap = replay.ReplayCaptureProvider([
        {"assistant": json.dumps({"questions": [{"stem": "题1", "qtype": "mcq", "options": ["A", "B", "C", "D"], "answer": "A", "explanation": "解析"}]}, ensure_ascii=False)},
        {"assistant": json.dumps({"score": 0.4, "correct": False, "feedback": "漏了前提条件"}, ensure_ascii=False)},
        {"assistant": json.dumps({"cause": "概念不清", "reason": "混淆了概念"}, ensure_ascii=False)},
        {"assistant": json.dumps({"cause": "概念不清", "root_cause": "前提混淆", "fix_strategy": "画对比表", "checklist": ["核对条件"], "variant": {}}, ensure_ascii=False)},
        {"assistant": json.dumps({"questions": [{"id": "q1", "question": "核心因果是什么？", "focus": "机制"}]}, ensure_ascii=False)},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(exercises, "_llm", lambda: fake_llm)
    monkeypatch.setattr(notes_api, "llm_for", lambda task="quiz": fake_llm)

    # 1) gen_questions
    asyncio.run(exercises.generate_questions("虚拟内存", n=1, stage_to_drafts=False))
    # 2) short-answer grade + wrong_cause
    qid = db.new_id()
    db.insert(
        "questions",
        {
            "id": qid,
            "stem": "简述写回法与写直达法的本质区别。",
            "qtype": "short",
            "options": config.dumps([]),
            "answer": "写回法仅在替换脏块时写回主存，写直达每次写同步更新主存。",
            "explanation": "利用脏位降低主存写带宽。",
            "concepts": config.dumps(["Cache 写策略"]),
            "difficulty": 0.5,
            "source": "quiz",
            "created": db.now(),
        },
    )
    asyncio.run(exercises.grade(qid, "写回法更慢"))
    # 3) analyze_wrong
    asyncio.run(exercises.analyze_wrong(qid))
    # 4) note_understand_qs
    note = store.create_note("Cache一致性", "MESI 协议维护多核缓存一致性。", folder="计算机组成原理")
    r_uq = client.post("/api/notes/understand/questions", json={"path": note["path"]})
    assert r_uq.status_code == 200

    checked_purposes = {"gen_questions", "grade", "wrong_cause", "wrong_analysis", "note_understand_qs"}
    seen = {r.purpose: r for r in cap.captured_requests if r.purpose in checked_purposes}
    assert checked_purposes.issubset(seen.keys()), f"Missing captured purposes: {checked_purposes - set(seen.keys())}"
    for purp, req in seen.items():
        assert "<learner>" not in (req.system or ""), f"{purp} leaked <learner> into static system!"
        assert "<learner>" in (req.system_dynamic or ""), f"{purp} missing <learner> in system_dynamic!"
