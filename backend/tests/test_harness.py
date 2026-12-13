import asyncio
import json

from app.harness import agent, seed, sessions, session_end, tools


def _collect(gen_factory, approve=None):
    async def run():
        evs = []
        async for ev in gen_factory():
            evs.append(ev)
            if ev["type"] == "permission" and approve is not None:
                run_id = next(e["run_id"] for e in evs if e["type"] == "run")
                agent.approve(run_id, ev["id"], approve)
        return evs
    return asyncio.run(run())


def setup_function(_):
    pass


def test_chat_turn_basic():
    seed.seed()
    s = sessions.create_session(mode="chat")
    evs = _collect(lambda: agent.run_turn(s["id"], "什么是傅里叶级数？"))
    types = [e["type"] for e in evs]
    assert types[0] == "run" and "context" in types and "text" in types and types[-1] == "done", types
    text = "".join(e["delta"] for e in evs if e["type"] == "text")
    assert "傅里叶级数" in text
    msgs = sessions.list_messages(s["id"])
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    # 自动标题
    assert sessions.get_session(s["id"])["title"] != "新对话"


def test_tool_loop_and_calculate():
    seed.seed()
    s = sessions.create_session(mode="chat")
    evs = _collect(lambda: agent.run_turn(s["id"], '/tool calculate {"expression": "integrate(sin(3*x)*cos(5*x),(x,0,2*pi))"}'))
    res = [e for e in evs if e["type"] == "tool_result"]
    assert res and res[0]["result"].startswith("0"), res
    roles = [m["role"] for m in sessions.list_messages(s["id"])]
    assert roles == ["user", "assistant", "tool", "assistant"]


def test_permission_deny_and_allow():
    seed.seed()
    s = sessions.create_session(mode="chat")
    evs = _collect(lambda: agent.run_turn(s["id"], '/tool create_note {"title": "测试笔记", "body": "内容"}'), approve=False)
    assert any(e["type"] == "permission" for e in evs)
    assert "拒绝" in next(e for e in evs if e["type"] == "tool_result")["result"]
    evs = _collect(lambda: agent.run_turn(s["id"], '/tool create_note {"title": "测试笔记", "body": "内容"}'), approve=True)
    assert "已创建" in next(e for e in evs if e["type"] == "tool_result")["result"]
    tools.set_policy("create_note", "deny")
    evs = _collect(lambda: agent.run_turn(s["id"], '/tool create_note {"title": "x", "body": "y"}'))
    assert not any(e["type"] == "tool_call" and e["name"] == "create_note" for e in evs)


def test_regenerate_edit_and_slash():
    seed.seed()
    s = sessions.create_session(mode="chat")
    _collect(lambda: agent.run_turn(s["id"], "/解释 正交性"))
    msgs = sessions.list_messages(s["id"])
    assert msgs[0]["meta"]["command"] == "/解释" and "正交性" in msgs[0]["meta"]["expanded"]
    _collect(lambda: agent.run_turn(s["id"], regenerate=True))
    assert len(sessions.list_messages(s["id"])) == 2
    _collect(lambda: agent.run_turn(s["id"], "改成问泰勒展开", edit_message_id=msgs[0]["id"]))
    msgs = sessions.list_messages(s["id"])
    assert msgs[0]["content"] == "改成问泰勒展开" and len(msgs) == 2


def test_tutor_mode_blocks_and_session_end():
    seed.seed()
    s = sessions.create_session(mode="tutor")
    evs = _collect(lambda: agent.run_turn(s["id"], "讲讲傅里叶级数"))
    text = "".join(e["delta"] for e in evs if e["type"] == "text")
    assert "```lesson" in text and "```quiz" in text and "$$" in text
    d = asyncio.run(session_end.create_draft(s["id"], "cornell"))
    assert d["status"] == "pending" and d["payload"]["body"]
    res = asyncio.run(session_end.accept_draft(d["id"], {}))
    assert res["note"].endswith(".md")
    from app.vault import store
    assert store.read_note(res["note"]) is not None


def test_compaction(monkeypatch):
    seed.seed()
    seed.update_settings({"context_budget": 1500, "history_budget_ratio": 0.3})
    s = sessions.create_session(mode="chat")
    for i in range(8):
        sessions.add_message(s["id"], "user", f"第{i}个问题：" + "很长的内容。" * 60)
        sessions.add_message(s["id"], "assistant", "回答：" + "解释。" * 60)
    evs = _collect(lambda: agent.run_turn(s["id"], "继续"))
    assert any(e["type"] == "compacted" for e in evs)
    assert sessions.get_session(s["id"])["summary"]


def test_cancel():
    seed.seed()
    s = sessions.create_session(mode="chat")

    async def run():
        evs = []
        async for ev in agent.run_turn(s["id"], "你好"):
            evs.append(ev)
            if ev["type"] == "run":
                agent.cancel(ev["run_id"])
        return evs
    evs = asyncio.run(run())
    assert any(e["type"] == "cancelled" for e in evs)


def test_api_sse_and_config(client):
    s = client.post("/api/chat/sessions", json={"mode": "chat"}).json()
    with client.stream("POST", f"/api/chat/sessions/{s['id']}/send", json={"content": "你好"}) as r:
        body = "".join(r.iter_text())
    assert "event: done" in body and "event: context" in body
    assert len(client.get(f"/api/chat/sessions/{s['id']}/messages").json()) == 2
    assert client.get("/api/harness/personas").json()
    assert any(t["kind"] == "note_style" for t in client.get("/api/harness/templates").json())
    assert client.get("/api/harness/tools").json()
    h = client.get("/api/harness/hooks").json()
    assert h["hooks"] and "webhook" in h["actions"]
    assert client.put("/api/harness/settings", json={"max_steps": 3}).json()["max_steps"] == 3
    assert client.get("/api/harness/traces").json()
    r = client.post(f"/api/chat/sessions/{s['id']}/signal", json={"kind": "lost"}).json()
    assert r["ok"]
