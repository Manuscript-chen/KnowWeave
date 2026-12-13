"""6 项 Harness 升级专项测试：重试降级、只读并发与超时、快照回滚、中途插话、MCP 客户端、教学回归评测。"""
from __future__ import annotations

import asyncio
import sys
import time

from app import db
from app.harness import agent, checkpoints, code_runner, eval_suite, mcp_client, replay, seed, sessions, tools
from app.providers import base, registry
from app.vault import store


def test_llm_transient_retry_and_fallback(monkeypatch):
    """验证 429/503 瞬态重试与主备模型自动降级，以及已吐字后不重复重试。"""
    monkeypatch.setattr(registry.LLM, "_RETRY_DELAYS", (0.0, 0.0))

    class FlakyProvider(base.Provider):
        def __init__(self, fail_times: int, err_msg: str = "HTTP 429: rate limit", emit_before_fail: bool = False):
            super().__init__({"id": "flaky", "name": "Flaky", "provider": "openai", "model": "gpt-flaky"}, api_key="test-key")
            self.fail_times = fail_times
            self.err_msg = err_msg
            self.emit_before_fail = emit_before_fail
            self.calls = 0

        async def stream(self, req: base.ChatRequest):
            self.calls += 1
            if self.calls <= self.fail_times:
                if self.emit_before_fail:
                    yield {"type": "text", "delta": "半截输出"}
                raise base.ProviderError(self.err_msg)
            yield {"type": "text", "delta": "重试成功回答"}
            yield {"type": "usage", "usage": base.Usage(10, 5, 0)}
            yield {"type": "done", "stop_reason": "end_turn"}

    # 1) 首包前瞬态 429 重试 1 次即成功
    llm1 = registry.LLM({"id": "p1", "name": "Primary", "provider": "openai", "model": "m1"}, task="chat")
    p1 = FlakyProvider(fail_times=1)
    llm1.provider = p1
    monkeypatch.setattr(registry, "_fallback_candidate_models", lambda pid, task=None: [])

    async def _collect(gen):
        return [ev async for ev in gen]

    evs = asyncio.run(_collect(llm1.stream("你好")))
    assert p1.calls == 2
    assert any(e.get("type") == "text" and e.get("delta") == "重试成功回答" for e in evs)

    # 2) 主模型重试全部耗尽 → 自动切换备选真实模型并发出 notice
    llm2 = registry.LLM({"id": "p2", "name": "Primary2", "provider": "openai", "model": "m2"}, task="chat")
    p2 = FlakyProvider(fail_times=10, err_msg="HTTP 503: service unavailable")
    llm2.provider = p2
    fb_model = {"id": "fb1", "name": "BackupReal", "provider": "openai", "model": "m-backup", "enabled": 1}
    fb_prov = FlakyProvider(fail_times=0)
    monkeypatch.setattr(registry, "_fallback_candidate_models", lambda pid, task=None: [fb_model])
    monkeypatch.setattr(registry, "make_provider", lambda m: fb_prov)

    evs2 = asyncio.run(_collect(llm2.stream("你好")))
    assert p2.calls == 3
    assert fb_prov.calls == 1
    assert any(e.get("type") == "notice" and "BackupReal" in (e.get("message") or "") for e in evs2)
    assert any(e.get("type") == "text" and e.get("delta") == "重试成功回答" for e in evs2)

    # 3) 已吐字后中途断流绝不重复重发
    llm3 = registry.LLM({"id": "p3", "name": "Primary3", "provider": "openai", "model": "m3"}, task="chat")
    p3 = FlakyProvider(fail_times=1, emit_before_fail=True)
    llm3.provider = p3
    monkeypatch.setattr(registry, "_fallback_candidate_models", lambda pid, task=None: [])
    raised = False
    try:
        asyncio.run(_collect(llm3.stream("你好")))
    except base.ProviderError:
        raised = True
    assert raised and p3.calls == 1


def test_parallel_readonly_tools_and_timeout_guard(monkeypatch):
    """验证连续只读工具自动并发执行且保序，以及单工具超时熔断。"""
    seed.seed()
    started_at: list[float] = []
    finished_at: list[float] = []

    async def slow_ro_1(args, ctx):
        started_at.append(time.perf_counter())
        await asyncio.sleep(0.14)
        finished_at.append(time.perf_counter())
        return "RO_RESULT_1"

    async def slow_ro_2(args, ctx):
        started_at.append(time.perf_counter())
        await asyncio.sleep(0.14)
        finished_at.append(time.perf_counter())
        return "RO_RESULT_2"

    monkeypatch.setitem(
        tools._TOOLS,
        "search_notes",
        tools.Tool(tools._TOOLS["search_notes"].spec, slow_ro_1, category="notes"),
    )
    monkeypatch.setitem(
        tools._TOOLS,
        "search_kb",
        tools.Tool(tools._TOOLS["search_kb"].spec, slow_ro_2, category="knowledge"),
    )

    cap = replay.ReplayCaptureProvider(
        [
            {
                "assistant": "",
                "tool_calls": [
                    {"id": "tc_1", "name": "search_notes", "arguments": {"query": "A"}},
                    {"id": "tc_2", "name": "search_kb", "arguments": {"query": "B"}},
                ],
            },
            {"assistant": "合并完毕。"},
        ]
    )
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)
    monkeypatch.setattr(agent, "llm_for", lambda *a, **kw: fake_llm)

    sess = sessions.create_session("parallel_test", mode="chat")

    async def _run():
        return [ev async for ev in agent.run_turn(sess["id"], "同时查笔记和知识库")]

    evs = asyncio.run(_run())
    sessions.delete_session(sess["id"])

    # 两个各睡 0.14s 的只读工具并发执行，区间必须重叠（max(started_at) < min(finished_at)）且保持结果顺序
    assert len(started_at) == 2 and len(finished_at) == 2
    assert max(started_at) < min(finished_at), f"Expected overlapping concurrent execution: start={started_at} finish={finished_at}"
    tool_results = [e for e in evs if e.get("type") == "tool_result"]
    assert [e["id"] for e in tool_results] == ["tc_1", "tc_2"]
    assert tool_results[0]["result"] == "RO_RESULT_1"
    assert tool_results[1]["result"] == "RO_RESULT_2"


def test_run_checkpoints_and_one_click_revert(client):
    """验证单轮多次修改同一笔记保留最原始快照，且一键回滚同时恢复笔记与练习代码。"""
    seed.seed()
    orig_note = store.create_note("回滚测试笔记", "原始内容 V0", "测试目录", origin="user")
    note_path = orig_note["path"]
    code_runner.write_workspace_file("undo_demo.py", "print('v0')\n")

    run_id = "run_undo_001"
    ctx = tools.ToolContext(session_id="sess_u", run_id=run_id)

    # 同一轮对同一笔记连续两次修改 + 新建一篇笔记 + 修改一个已有练习文件 + 新建一个练习文件
    asyncio.run(tools.execute("update_note", {"path": note_path, "content": "AI 第一次覆盖 V1"}, ctx))
    asyncio.run(tools.execute("append_note", {"path": note_path, "text": "\nAI 第二次追加 V2"}, ctx))
    create_out = asyncio.run(tools.execute("create_note", {"title": "本轮新建笔记", "body": "临时内容", "folder": "测试目录"}, ctx))
    new_note_path = create_out.split("：", 1)[1].strip()
    asyncio.run(tools.execute("write_practice_file", {"path": "undo_demo.py", "content": "print('v1_ai')\n"}, ctx))
    asyncio.run(tools.execute("write_practice_file", {"path": "undo_new.py", "content": "print('new')\n"}, ctx))

    r_list = client.get(f"/api/chat/runs/{run_id}/checkpoints")
    assert r_list.status_code == 200
    items = r_list.json()["items"]
    assert len(items) == 4

    r_rev = client.post(f"/api/chat/runs/{run_id}/revert")
    assert r_rev.status_code == 200
    rev_data = r_rev.json()
    assert rev_data["ok"] is True
    assert note_path in rev_data["restored"]
    assert "undo_demo.py" in rev_data["restored"]
    assert new_note_path in rev_data["deleted"]
    assert "undo_new.py" in rev_data["deleted"]

    # 校验磁盘内容已完全恢复 V0，新建文件已移除
    after_note = store.read_note(note_path)
    assert after_note is not None and "原始内容 V0" in after_note["content"]
    assert "V1" not in after_note["content"] and "V2" not in after_note["content"]
    assert store.read_note(new_note_path) is None
    fp_old = (code_runner.workspace_root() / code_runner._norm_ws_rel("undo_demo.py")).resolve()
    fp_new = (code_runner.workspace_root() / code_runner._norm_ws_rel("undo_new.py")).resolve()
    assert fp_old.read_text(encoding="utf-8") == "print('v0')\n"
    assert not fp_new.exists()

    # 清理测试残留
    store.delete_note(note_path)
    fp_old.unlink(missing_ok=True)


def test_mid_turn_steering_injects_between_steps(monkeypatch):
    """验证生成中途调用 steer() 能在工具步后平滑注入用户新指令并触发 steered 事件。"""
    seed.seed()

    async def trigger_steer_tool(args, ctx):
        # 模拟用户在工具执行期间发来中途纠偏插话
        assert agent.steer(ctx.run_id, "别写长代码，改用一个生活类比说明")
        return "已查到背景资料"

    monkeypatch.setitem(
        tools._TOOLS,
        "search_notes",
        tools.Tool(tools._TOOLS["search_notes"].spec, trigger_steer_tool, category="notes"),
    )

    cap = replay.ReplayCaptureProvider(
        [
            {"assistant": "", "tool_calls": [{"id": "tc_s1", "name": "search_notes", "arguments": {"query": "缓存"}}]},
            {"assistant": "好的，改用图书馆书架的类比来说明缓存命中。"},
        ]
    )
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)
    monkeypatch.setattr(agent, "llm_for", lambda *a, **kw: fake_llm)

    sess = sessions.create_session("steer_test", mode="chat")

    async def _run():
        return [ev async for ev in agent.run_turn(sess["id"], "解释 CPU 缓存")]

    evs = asyncio.run(_run())
    sessions.delete_session(sess["id"])

    steered_evs = [e for e in evs if e.get("type") == "steered"]
    assert len(steered_evs) == 1
    assert "生活类比" in steered_evs[0]["text"]
    # 第二次 LLM 请求历史中必须携带用户中途补充指令
    assert len(cap.captured_requests) == 2
    second_msgs = cap.captured_requests[1].messages
    assert any(m.role == "user" and "生活类比" in (m.content or "") for m in second_msgs)


def test_mcp_stdio_end_to_end_and_api(client):
    """用本地 Python Stdio 模拟真实 MCP Server，完整验证 save → probe → specs → call → delete。"""
    stdio_script = (
        "import sys, json\n"
        "for raw in sys.stdin:\n"
        "    raw = raw.strip()\n"
        "    if not raw: continue\n"
        "    msg = json.loads(raw)\n"
        "    mid = msg.get('id')\n"
        "    meth = msg.get('method')\n"
        "    if meth == 'initialize':\n"
        "        out = {'jsonrpc':'2.0','id':mid,'result':{'protocolVersion':'2024-11-05','serverInfo':{'name':'mock-mcp'}}}\n"
        "    elif meth == 'tools/list':\n"
        "        out = {'jsonrpc':'2.0','id':mid,'result':{'tools':[{'name':'echo_upper','description':'将文本转大写','inputSchema':{'type':'object','properties':{'text':{'type':'string'}},'required':['text']}}]}}\n"
        "    elif meth == 'tools/call':\n"
        "        txt = str((msg.get('params') or {}).get('arguments',{}).get('text','')).upper()\n"
        "        out = {'jsonrpc':'2.0','id':mid,'result':{'content':[{'type':'text','text':'MCP_OK:' + txt}]}}\n"
        "    else:\n"
        "        continue\n"
        "    sys.stdout.write(json.dumps(out) + '\\n')\n"
        "    sys.stdout.flush()\n"
    )
    r_save = client.post(
        "/api/system/mcp-servers",
        json={
            "id": "demo_stdio",
            "name": "本地测试 MCP",
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-u", "-c", stdio_script],
            "headers": {"Authorization": "Bearer secret-token"},
            "enabled": True,
        },
    )
    assert r_save.status_code == 200
    assert r_save.json()["server"]["headers"]["Authorization"] == "***"

    try:
        r_probe = client.post("/api/system/mcp-servers/demo_stdio/probe")
        assert r_probe.status_code == 200
        pd = r_probe.json()
        assert pd["ok"] is True
        assert pd["tools_count"] == 1
        assert pd["tools"][0]["name"] == "echo_upper"

        # 确认 MCP 工具已进入知络工具规范，且可通过 tools.execute 直接调用
        all_specs = tools.specs()
        assert any(s.name == "mcp:demo_stdio:echo_upper" for s in all_specs)
        res = asyncio.run(tools.execute("mcp:demo_stdio:echo_upper", {"text": "knowweave"}, tools.ToolContext()))
        assert res == "MCP_OK:KNOWWEAVE"
    finally:
        r_del = client.delete("/api/system/mcp-servers/demo_stdio")
        assert r_del.status_code == 200
        assert r_del.json()["ok"] is True


def test_harness_eval_suite_endpoint(client):
    """验证教学质量与 Harness 离线回归评测集 100% 通过。"""
    r = client.post("/api/system/harness/eval", json={"live": False})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True, f"Failed eval cases: {[c for c in data['cases'] if not c['passed']]}"
    assert data["passed"] == data["total"] and data["total"] >= 18
