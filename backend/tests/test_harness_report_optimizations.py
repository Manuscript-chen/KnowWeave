"""开源编码智能体（Harness）调研报告优化项专项回归测试（P0 / P1 / P2 全覆盖）。

验证要点：
1. P0-1: 连续两次真实触发历史压缩后，静态 system 消息与 tools 定义逐字节不变，承接摘要作为历史开头的检查点 user 消息注入。
2. P0-2 & P0-3 & P0-6: 6 栏结构化压缩摘要 + 程序化约束/公式/未答提问锚点兜底（即使摘要模型严重漏写也能完整保留“先别给答案”“不要展开支线”、关键公式与未答提问）。
3. P0-4: 超过 16 条旧消息时不丢早期用户原话；本地兜底摘要保留头部旧摘要不截断；硬性窗口裁剪写回数据库并推进 compacted_upto。
4. P0-5: 旧大块工具输出在压缩前先“掐头去尾”修剪（带 msg_id/call_id 定位符），压力回落后自动跳过全量摘要，且支持通过 read_tool_output 精确回读完整原文。
5. P1-7: 模式预设表（提示 + 工具权限 + 引导模式不自动跳出剧透 + 切换模式一次性作废旧约束提醒，压缩后绝不重复追加）。
6. P1-8: 专家子会话固定返回「结论 / 依据 / 不确定处」三小节、critic 具体可操作审查准则，以及 max_depth=1 禁止递归嵌套。
7. P1-9: 代码练习沙箱“运行失败 → 喂回失败用例与阶段报错 → 再改”的有限闭环（最多重试 2 次；引导模式下保留教学提示不静默偷换答案）。
8. P1-10: 基于录制 JSONL 会话脚本的快照回放断言（提示组装、模式切换与多轮压缩）。
9. P2-11 & P2-12: 同一工具同参数连续重复调用循环检测；分叉/检查点携带持久学习目标。
"""
from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from typing import AsyncIterator

from app import config
from app.harness import agent, prompts, replay, seed, sessions, tools
from app.learn import planner
from app.providers import registry
from app.providers.base import ChatRequest, Provider, ToolCall, Usage


FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _collect_events(gen_factory):
    async def _run():
        out = []
        async for ev in gen_factory():
            out.append(ev)
        return out

    return asyncio.run(_run())


def test_double_compaction_keeps_system_and_tools_byte_identical_end_to_end(client):
    """P0-1：真实多轮对话连续触发两次自动压缩，断言送往模型的 tools 与 static system 逐字节 100% 不变。"""
    cap = replay.ReplayCaptureProvider([])
    orig_llm_by_id = agent.llm_by_id
    agent.llm_by_id = lambda mid, task="chat": replay.make_capture_llm(cap, task) if mid == "replay-capture" else orig_llm_by_id(mid, task)
    try:
        sess = sessions.create_session(
            title="双次压缩前缀稳定性验证",
            mode="tutor",
            model_id="replay-capture",
            memory_strategy="v0",
            settings={"context_budget": 2048, "harness_protocol": "hybrid_bc"},
        )
        sid = sess["id"]
        compacted_turns: list[int] = []
        for idx in range(13):
            cap.push_step({"assistant": f"第 {idx + 1} 轮导师引导：围绕松弛不变式展开思考，观察边界变化。" + ("关键推导步骤核对。" * 45)})
            u_txt = f"第 {idx + 1} 轮提问：先别给答案，用提问带我核对第 {idx + 1} 个松弛步骤。" + ("补充推导背景说明。" * 42)
            evs = _collect_events(lambda u=u_txt: agent.run_turn(sid, u))
            if any(e.get("type") == "compacted" for e in evs):
                compacted_turns.append(idx + 1)

        assert len(compacted_turns) >= 2, f"应至少触发两次自动压缩，实际触发轮次: {compacted_turns}"
        req_first = cap.captured_requests[0]
        req_after_c1 = cap.captured_requests[compacted_turns[0] - 1]
        req_after_c2 = cap.captured_requests[compacted_turns[1] - 1]

        # 1. 连续压缩两次前后，静态 system 字符串逐字节一致，绝不混入 <conversation_summary> 或 <conversation_checkpoint>
        assert req_first.system == req_after_c1.system == req_after_c2.system
        assert "<conversation_summary>" not in (req_after_c2.system or "")
        assert "<conversation_checkpoint>" not in (req_after_c2.system or "")

        # 2. 工具定义 JSON 逐字节一致
        tools_dump_0 = json.dumps([t.__dict__ for t in (req_first.tools or [])], ensure_ascii=False, sort_keys=True)
        tools_dump_1 = json.dumps([t.__dict__ for t in (req_after_c1.tools or [])], ensure_ascii=False, sort_keys=True)
        tools_dump_2 = json.dumps([t.__dict__ for t in (req_after_c2.tools or [])], ensure_ascii=False, sort_keys=True)
        assert tools_dump_0 == tools_dump_1 == tools_dump_2

        # 3. 检查点作为历史开头的 user 消息存在，且包含固定前导语与学习者要求
        assert req_after_c1.messages[0].role == "user"
        assert "<conversation_checkpoint>" in req_after_c1.messages[0].content
        assert agent.CHECKPOINT_PREAMBLE in req_after_c1.messages[0].content
        assert req_after_c2.messages[0].role == "user"
        assert "<conversation_checkpoint>" in req_after_c2.messages[0].content
        assert "先别给答案" in req_after_c2.messages[0].content
    finally:
        agent.llm_by_id = orig_llm_by_id


def test_compaction_preserves_constraints_formula_and_unanswered_question_with_lossy_summarizer(client, monkeypatch):
    """P0-2/3/4/6：超过 16 条被压缩消息且摘要模型故意漏写时，程序兜底仍完整保留学习者要求、公式与未答提问。"""
    s = sessions.create_session(title="长对话约束保留测试", mode="tutor", memory_strategy="v0")
    sid = s["id"]

    # 第 1 轮（早于最后 16 条！）：学习者提出明确教学约束
    sessions.add_message(sid, "user", "我要学最短路算法，请记住：先别给答案，用提问带我，而且不要展开支线。")
    sessions.add_message(sid, "assistant", "好，我们只围绕核心主线单步提问。")
    # 第 2 轮（早于最后 16 条！）：关键公式 + 尚未回答的提问
    sessions.add_message(
        sid,
        "user",
        "松弛条件是不是 $$d[v] = \\min(d[v], d[u] + w(u, v))$$ ？另外如果图里存在负权环，为什么松弛操作永远停不下来？（这个问题先记着还没回答）",
    )
    sessions.add_message(sid, "assistant", "松弛公式写得很准确！负权环的问题我们先记下稍后再看，先确认无权图特例。")

    # 再塞入 11 轮（共 22 条消息）中间长对话，使得被压缩部分远超 16 条
    for idx in range(11):
        sessions.add_message(sid, "user", f"中间第 {idx + 1} 轮手推练习：" + ("核对队列出队顺序与当前距离数组状态。" * 36))
        sessions.add_message(sid, "assistant", f"中间第 {idx + 1} 轮反馈：" + ("这一步距离更新满足非负权单调性。" * 36))
    sessions.add_message(sid, "user", "现在继续往下推进下一步。")

    captured_compact_prompts: list[str] = []

    class _ForgetfulSummarizer:
        async def text(self, prompt: str, **kwargs) -> str:
            captured_compact_prompts.append(prompt)
            # 故意返回一个极度简略、漏掉约束/公式/未答提问的摘要
            return "- 学习目标：学习图论最短路基础概念"

    monkeypatch.setattr(agent, "llm_for", lambda task: _ForgetfulSummarizer() if task == "summarize" else registry.llm_for(task))

    hist, summary, evs = asyncio.run(
        agent.load_history(sessions.get_session(sid), budget=1800, hs={"compact_threshold": 0.6}, model_window=64000)
    )
    assert any(e["type"] == "compacted" for e in evs)
    # 1. 验证摘要输入没有因 old[-16:] 丢掉最早的第 1-2 轮用户消息
    assert captured_compact_prompts, "应调用摘要器"
    assert "先别给答案" in captured_compact_prompts[0]
    assert "不要展开支线" in captured_compact_prompts[0]
    assert "负权环" in captured_compact_prompts[0]

    # 2. 验证即使摘要模型漏写，程序兜底也将约束、公式、未答提问全部保留进检查点上下文
    ckpt = agent.build_checkpoint_message(summary, session=sessions.get_session(sid))
    assert ckpt is not None
    visible_ctx = "\n".join([ckpt.content, *[m.content or "" for m in hist]])
    assert "先别给答案" in visible_ctx
    assert "不要展开支线" in visible_ctx
    assert "d[v] = \\min(d[v], d[u] + w(u, v))" in visible_ctx
    assert "负权环" in visible_ctx


def test_local_fallback_keeps_old_summary_head_and_hard_cap_persists_db(client):
    """P0-4：本地兜底摘要不切掉开头的旧摘要；硬性窗口裁剪将 summary 与 compacted_upto 同步落库。"""
    prev_sum = (
        "- 学习目标：深入理解补码与模 256 循环群\n"
        "- 学习者明确提出的要求：先别给答案，用提问带我；用简体中文回答\n"
        "- 关键公式或代码结论：$x + \\bar{x} + 1 \\equiv 0 \\pmod{2^8}$"
    )
    many_rows = []
    for idx in range(10):
        many_rows.append({"role": "user", "content": f"第 {idx + 1} 轮追问：" + ("关于溢出标志位 V 与进位标志位 C 的电路异或关系讨论。" * 6)})
        many_rows.append({"role": "assistant", "content": f"第 {idx + 1} 轮回答：" + ("最高位进位与次高位进位异或即可判定有符号溢出。" * 6)})

    fallback_sum = agent._local_extractive_summary(prev_sum, many_rows)
    assert "深入理解补码与模 256 循环群" in fallback_sum, f"开头的旧摘要被截断丢失: {fallback_sum}"
    assert "先别给答案" in fallback_sum
    assert "\\pmod{2^8}" in fallback_sum

    # 验证硬性窗口裁剪（hard_hist_cap）写回数据库并推进 compacted_upto
    s = sessions.create_session(title="硬窗口落库验证", mode="chat")
    sid = s["id"]
    # 仅构造 4 条大消息（len(rows) == 4 <= 4，跳过常规自动压缩，直接命中 hard_hist_cap 裁剪分支）
    m_u1 = sessions.add_message(sid, "user", "第一轮要求：先别给答案，用提问带我。" + ("超长背景描述文本。" * 180))
    m_a1 = sessions.add_message(sid, "assistant", "第一轮引导回复：" + ("详细前置铺垫说明。" * 180))
    sessions.add_message(sid, "user", "第二轮核心问题：现在看边界条件。")
    sessions.add_message(sid, "assistant", "第二轮简短回复。")

    hist, mem_sum, evs = asyncio.run(
        agent.load_history(sessions.get_session(sid), budget=900, hs={"compact_threshold": 0.99}, model_window=1800)
    )
    reloaded = sessions.get_session(sid)
    assert reloaded["summary"] == mem_sum and mem_sum
    assert "先别给答案" in reloaded["summary"]
    assert reloaded["meta"].get("compacted_upto") == m_a1["id"]
    assert m_u1["id"] != reloaded["meta"].get("compacted_upto")
    assert any(e.get("hard_cap") is True for e in evs)


def test_pre_prune_bulky_tool_output_skips_compaction_and_recovers_via_read_tool_output(client):
    """P0-5：大块旧工具输出先掐头去尾（保留首尾与 msg_id 定位符），压力回落后跳过重型摘要，且支持 read_tool_output 回读原文。"""
    s = sessions.create_session(title="大工具输出修剪与回读", mode="chat")
    sid = s["id"]

    sessions.add_message(sid, "user", "帮我检索工作区与长讲义原文")
    sessions.add_message(
        sid,
        "assistant",
        "",
        tool_calls=[ToolCall("call_big_1", "write_practice_file", {"path": "demo/ring_buf.c"})],
    )
    bulky_output = (
        "HEAD_MARKER_RING_BUFFER_INIT\n"
        + ("中间详尽寄存器映射与环形队列边界检查日志片段_MIDDLE_EXACT_SECRET_4242\n" * 130)
        + "TAIL_MARKER_RING_BUFFER_DONE"
    )
    tool_msg = sessions.add_message(sid, "tool", bulky_output, tool_call_id="call_big_1", name="write_practice_file")
    sessions.add_message(sid, "assistant", "已写入并完成初步检查。")
    # 后续再加 2 轮简短对话，使第一轮工具输出落在 keep_tool_results=2 保留窗口之外
    sessions.add_message(sid, "user", "第二轮简短追问")
    sessions.add_message(sid, "assistant", "第二轮简短回答")
    sessions.add_message(sid, "user", "第三轮简短追问")

    # 原始总 token 约 2500+（超过 2600 * 0.8 = 2080），修剪旧工具结果后总 token 降至 ~800（低于 2080，应跳过全量摘要！）
    hist, summary, evs = asyncio.run(
        agent.load_history(
            sessions.get_session(sid),
            budget=2600,
            hs={"compact_threshold": 0.8, "keep_tool_results": 2},
            model_window=128000,
        )
    )
    assert not any(e.get("type") == "compacted" for e in evs), f"修剪工具输出后压力已降下，不应再触发全量摘要: {evs}"
    assert summary == ""

    pruned_tool = next(m for m in hist if m.role == "tool")
    assert "HEAD_MARKER_RING_BUFFER_INIT" in pruned_tool.content
    assert "TAIL_MARKER_RING_BUFFER_DONE" in pruned_tool.content
    assert f"msg_id={tool_msg['id']}" in pruned_tool.content
    assert "read_tool_output" in pruned_tool.content
    assert len(pruned_tool.content) < len(bulky_output) * 0.6

    # 验证通过 read_tool_output 工具按 msg_id 从会话日志找回完整中间原文（无需重跑不可幂等的写入工具）
    tctx = tools.ToolContext(session_id=sid)
    recovered = asyncio.run(
        tools.execute("read_tool_output", {"msg_id": tool_msg["id"], "offset": 0, "limit": 5000}, tctx)
    )
    assert "MIDDLE_EXACT_SECRET_4242" in recovered
    assert "HEAD_MARKER_RING_BUFFER_INIT" in recovered


def test_mode_presets_permissions_tutor_stability_and_one_shot_switch_notice(client):
    """P1-7：模式预设表查询、模式级工具限制、引导模式问答案不自动剧透、切换模式一次性作废旧规则且压缩后不重复追加。"""
    # 1. 预设表 API 完整返回 5 种模式预设
    res = client.get("/api/harness/presets").json()
    preset_map = {p["id"]: p for p in res["presets"]}
    assert set(preset_map) == {"chat", "tutor", "feynman", "quiz", "reading"}
    assert preset_map["feynman"]["read_only"] is True
    assert preset_map["reading"]["read_only"] is True
    assert preset_map["tutor"]["tool_policies"].get("write_practice_file") == "deny"

    # 2. 模式级工具策略：tutor 禁止直接覆写练习代码但允许子会话内部验算；feynman 禁止写笔记与子会话；reading 禁止写练习代码
    pol_tutor_write, reason_tw = tools.get_effective_policy("write_practice_file", mode="tutor")
    assert pol_tutor_write == "deny" and "引导式教学" in (reason_tw or "")
    pol_tutor_sub, _ = tools.get_effective_policy("delegate_subsession", mode="tutor", args={"role": "solver"})
    assert pol_tutor_sub == "auto"
    pol_feynman_write, reason_fw = tools.get_effective_policy("create_note", mode="feynman")
    assert pol_feynman_write == "deny" and "费曼互换" in (reason_fw or "")
    pol_reading_code, reason_rc = tools.get_effective_policy("write_practice_file", mode="reading")
    assert pol_reading_code == "deny" and "精读溯源" in (reason_rc or "")

    # 3. 引导模式下学习者说“直接告诉我答案”，不自动退出引导直接倒完整答案，而是给关键提示并询问是否切换模式
    tutor_sess = client.post("/api/chat/sessions", json={"title": "Dijkstra 引导稳定性", "mode": "tutor", "memory_strategy": "v0"}).json()
    tsid = tutor_sess["id"]
    evs_ask_ans = _collect_events(lambda: agent.run_turn(tsid, "关于 Dijkstra 最短路，别问了直接告诉我答案"))
    reply_txt = "".join(e["delta"] for e in evs_ask_ans if e["type"] == "text")
    assert "引导式教学" in reply_txt and "自由对话" in reply_txt

    # 4. 切换模式（tutor -> chat）：下一轮注入一次旧模式作废提示，后续轮次与压缩后绝不重复追加
    client.put(f"/api/chat/sessions/{tsid}", json={"mode": "chat"})
    evs_sw = _collect_events(lambda: agent.run_turn(tsid, "现在直接讲清松弛条件即可"))
    assert any(e.get("type") == "mode_switched" and e.get("from") == "tutor" and e.get("to") == "chat" for e in evs_sw)

    msgs_after_sw = sessions.list_messages(tsid)
    user_turn_2 = [m for m in msgs_after_sw if m["role"] == "user"][1]
    assert "不再适用" in (user_turn_2["meta"].get("mode_switch_notice") or "")
    # UI 展示用的原始 content 不被系统标签污染
    assert "<mode_switch>" not in user_turn_2["content"]

    # 再发第 3、4、5 轮并手动压缩，验证后续消息不再重复追加 mode_switch_notice，压缩摘要里也不会残留循环提醒
    for i in range(3):
        _collect_events(lambda idx=i: agent.run_turn(tsid, f"后续第 {idx + 3} 轮正常对话提问：验证复杂度细节"))
    later_users = [m for m in sessions.list_messages(tsid) if m["role"] == "user"][2:]
    assert all(not (m.get("meta") or {}).get("mode_switch_notice") for m in later_users)

    comp_res = client.post(f"/api/chat/sessions/{tsid}/compact").json()
    assert comp_res["ok"] is True
    assert "<mode_switch>" not in (comp_res.get("summary") or "")


def test_subsession_three_sections_critic_rules_and_max_depth_guard(client):
    """P1-8：专家子会话固定返回「结论 / 依据 / 不确定处」三小节，且 max_depth=1 阻止子会话内再次递归委派。"""
    parent = sessions.create_session(title="主会话", mode="chat")
    p_ctx = tools.ToolContext(session_id=parent["id"])

    critic_out = asyncio.run(
        tools.execute(
            "delegate_subsession",
            {"role": "critic", "task": "检查命题：只要图里没有负权环，Dijkstra 算法就一定能算出带负权边的最短路。"},
            p_ctx,
        )
    )
    assert "### 结论" in critic_out
    assert "### 依据" in critic_out
    assert "### 不确定处" in critic_out

    subs = sessions.list_subsessions(parent["id"])
    assert len(subs) == 1
    child = subs[0]
    assert child["meta"].get("subagent_depth") == 1

    # 在子会话上下文中再次尝试委派，必须被 max_depth=1 拦截
    nested_ctx = tools.ToolContext(session_id=child["id"])
    nested_out = asyncio.run(
        tools.execute("delegate_subsession", {"role": "solver", "task": "尝试二层嵌套委派"}, nested_ctx)
    )
    assert "max_depth=1" in nested_out or "最大委派深度" in nested_out


def test_code_sandbox_reflection_loop_fixes_code_and_caps_retries_with_learning_guidance(client):
    """P1-9：代码练习沙箱运行失败 → 自动喂回失败用例与报错 → 再改通过；持续失败时严格限制最多重试 2 次且导师模式保留教学提示。"""
    # 场景 A：第 1 次写出边界有误的代码（第 2 个用例失败），收到沙箱反馈后第 2 次修正并通过
    scripted_fix = replay.ReplayCaptureProvider([
        {
            "assistant": (
                "我们先写一个求两数之和的实现：\n"
                "```python\n"
                "import sys\n"
                "a, b = map(int, sys.stdin.read().split())\n"
                "print(a - b)\n"
                "```"
            )
        },
        {
            "assistant": (
                "刚才第 1 个非零用例卡在了把加号误写成减号上，修正如下：\n"
                "```python\n"
                "import sys\n"
                "a, b = map(int, sys.stdin.read().split())\n"
                "print(a + b)\n"
                "```"
            )
        },
    ])
    # 场景 B（tutor 模式）：连续给出错误代码，验证反馈包含教学引导边界且最多只重试 2 次（共运行 3 次沙箱即停止）
    bad_code_reply = "先看这段草稿：\n```python\nimport sys\nprint('wrong_output')\n```"
    scripted_cap = replay.ReplayCaptureProvider([
        {"assistant": bad_code_reply},
        {"assistant": bad_code_reply},
        {"assistant": bad_code_reply},
        {"assistant": bad_code_reply},
    ])

    orig_llm_by_id = agent.llm_by_id

    def _patched(mid, task="chat"):
        if mid == "scripted-fix":
            return replay.make_capture_llm(scripted_fix, task)
        if mid == "scripted-cap":
            return replay.make_capture_llm(scripted_cap, task)
        return orig_llm_by_id(mid, task)

    agent.llm_by_id = _patched
    try:
        test_cases = [
            {"input": "5 0", "expected": "5"},
            {"input": "3 4", "expected": "7"},
        ]
        s_fix = sessions.create_session(
            title="代码反思自动修正",
            mode="chat",
            model_id="scripted-fix",
            memory_strategy="v0",
            settings={"code_test_cases": test_cases},
        )
        evs_fix = _collect_events(lambda: agent.run_turn(s_fix["id"], "请写出读取两个整数并输出和的 Python 代码"))
        reflections_fix = [e for e in evs_fix if e.get("type") == "code_reflection"]
        assert len(reflections_fix) == 2
        assert reflections_fix[0]["ok"] is False and reflections_fix[0]["attempt"] == 1
        assert reflections_fix[1]["ok"] is True and reflections_fix[1]["attempt"] == 1
        # 验证第二次调用模型时，历史末尾工具结果里精确包含了失败用例编号与实际/期望输出
        second_req = scripted_fix.captured_requests[1]
        assert "第 2 个测试用例未通过" in (second_req.messages[-1].content or "")

        s_cap = sessions.create_session(
            title="导师模式代码反思上限",
            mode="tutor",
            model_id="scripted-cap",
            memory_strategy="v0",
            settings={"code_test_cases": test_cases, "max_code_reflections": 2},
        )
        evs_cap = _collect_events(lambda: agent.run_turn(s_cap["id"], "帮我看看这段求和练习代码哪里没过"))
        reflections_cap = [e for e in evs_cap if e.get("type") == "code_reflection"]
        # 初次失败(attempt=1) + 第1次重试失败(attempt=2) + 第2次重试仍失败触发 exhausted=True 终止（总模型调用 = 3 次，重试 = 2 次）
        assert len(scripted_cap.captured_requests) == 3
        assert reflections_cap[-1].get("exhausted") is True
        tutor_fb = scripted_cap.captured_requests[1].messages[-1].content or ""
        assert "教学引导边界" in tutor_fb
        assert "不要直接把学习者的作答静默替换" in tutor_fb
    finally:
        agent.llm_by_id = orig_llm_by_id


def test_duplicate_tool_loop_detection_and_persistent_goal_in_fork_checkpoint(client):
    """P2-11 & P2-12：相同参数连续重复调用工具触发循环检测拦截；分叉与检查点自动携带当前持久学习目标。"""
    dup_call = [{"id": "dup_1", "name": "calculate", "arguments": {"expression": "2 + 3", "mode": "simplify"}}]
    loop_prov = replay.ReplayCaptureProvider([
        {"assistant": "", "tool_calls": dup_call},
        {"assistant": "", "tool_calls": [{"id": "dup_2", "name": "calculate", "arguments": {"expression": "2 + 3", "mode": "simplify"}}]},
        {"assistant": "", "tool_calls": [{"id": "dup_3", "name": "calculate", "arguments": {"expression": "2 + 3", "mode": "simplify"}}]},
        {"assistant": "已收到循环提示，直接给出结果 5。"},
    ])
    orig_llm_by_id = agent.llm_by_id
    agent.llm_by_id = lambda mid, task="chat": replay.make_capture_llm(loop_prov, task) if mid == "loop-test" else orig_llm_by_id(mid, task)
    try:
        s_loop = sessions.create_session(title="循环检测验证", mode="chat", model_id="loop-test", memory_strategy="v0")
        evs = _collect_events(lambda: agent.run_turn(s_loop["id"], "计算 2+3"))
        assert any(e.get("type") == "loop_detected" and e.get("tool") == "calculate" and e.get("count") == 3 for e in evs)
        tool_results = [e["result"] for e in evs if e.get("type") == "tool_result"]
        assert any("已用相同参数调用过一次" in r for r in tool_results)
        assert any("循环检测提示" in r for r in tool_results)
    finally:
        agent.llm_by_id = orig_llm_by_id

    # P2-12: 创建活跃持久学习目标，验证 compact fork 与检查点消息均自动带上该目标
    target_day = (config.logical_today() + timedelta(days=45)).isoformat()
    planner.create_goal("嵌入式实时系统与 STM32 实战目标", target_date=target_day, daily_minutes=60)
    src = sessions.create_session(title="外设中断源会话", mode="tutor", topic="NVIC 中断优先级")
    for i in range(3):
        sessions.add_message(src["id"], "user", f"第 {i + 1} 问：抢占优先级与响应优先级的区别")
        sessions.add_message(src["id"], "assistant", f"第 {i + 1} 答：抢占优先级高者可打断正在执行的低抢占中断。")

    forked = sessions.fork_session(src["id"], compact=True)
    assert "嵌入式实时系统与 STM32 实战目标" in (forked["meta"].get("branch_origin", {}).get("active_goal") or "")
    ckpt = agent.build_checkpoint_message(forked["summary"], session=forked)
    assert ckpt is not None
    assert "嵌入式实时系统与 STM32 实战目标" in ckpt.content


def test_recorded_jsonl_session_snapshot_replay_for_prompts_and_compaction(client):
    """P1-10：使用录制的 JSONL 多轮会话回放，独立断言提示词组装、模式切换与压缩后的模型可见上下文。"""
    # 1. 提示词与模式切换录制回放
    res_mode = asyncio.run(replay.replay_recorded_session(FIXTURES_DIR / "prompt_mode_switch_replay.jsonl"))
    turns_m = res_mode["turns"]
    assert len(turns_m) == 3
    # 第 1 轮为引导式教学，第 2 轮切换为自由对话：第 2 轮请求中含 <mode_switch> 旧模式作废说明，第 3 轮不再重复追加
    t1_sys = turns_m[0]["openai_body"]["messages"][0]["content"]
    t2_sys = turns_m[1]["openai_body"]["messages"][0]["content"]
    assert "引导式教学" in t1_sys
    assert "自由对话" in t2_sys
    t2_user_wire = turns_m[1]["openai_body"]["messages"][-1]["content"]
    t3_user_wire = turns_m[2]["openai_body"]["messages"][-1]["content"]
    assert "<mode_switch>" in t2_user_wire and "不再适用" in t2_user_wire
    assert "<mode_switch>" not in t3_user_wire

    # 2. 多轮压缩与约束保留录制回放
    res_comp = asyncio.run(
        replay.replay_recorded_session(
            FIXTURES_DIR / "compaction_constraints_replay.jsonl",
            hs_overrides={"compact_threshold": 0.55},
        )
    )
    turns_c = res_comp["turns"]
    assert any(t["compacted"] for t in turns_c), "录制长会话回放应触发自动历史压缩"
    first_oa = turns_c[0]["openai_body"]
    last_oa = turns_c[-1]["openai_body"]
    first_an = turns_c[0]["anthropic_body"]
    last_an = turns_c[-1]["anthropic_body"]

    # 压缩前后 OpenAI 与 Anthropic 的静态 system 和 tools 定义逐字节一致
    assert first_oa["messages"][0] == last_oa["messages"][0]
    assert json.dumps(first_oa["tools"], ensure_ascii=False) == json.dumps(last_oa["tools"], ensure_ascii=False)
    assert first_an["system"] == last_an["system"]
    assert json.dumps(first_an["tools"], ensure_ascii=False) == json.dumps(last_an["tools"], ensure_ascii=False)

    # 最终轮模型可见消息中包含检查点前导语、学习者两条要求、傅里叶系数公式以及跳变点 9% 过冲未答提问
    all_visible_last = "\n".join(str(m.get("content") or "") for m in last_oa["messages"][1:])
    assert "<conversation_checkpoint>" in all_visible_last
    assert agent.CHECKPOINT_PREAMBLE in all_visible_last
    assert "先别给答案" in all_visible_last
    assert "不要展开支线" in all_visible_last
    assert "\\cos nx" in all_visible_last
    assert "过冲" in all_visible_last
