"""Ticket 15 vertical-slice TDD tests:
1. Plan State stealth rule (<3 steps hidden / zero overhead; >=3 steps active) & REST API.
2. Tail checkpoint anchoring & frozen static system prefix SHA-256 zero drift across turns & compaction.
3. Reload / compaction / cross-device sync restoration of Plan State (without polluting file-undo checkpoints).
4. Oversized tool output auto-spill (`spill_id`) + chunked lossless read + path traversal protection.
5. Physical write-disk tool blocking in read-only teaching modes (`reading`, `feynman`, `quiz`, `exam`).
6. Expanded offline Agent Harness eval suite (>= 28 deterministic cases, 100% pass).
"""
from __future__ import annotations

import asyncio
import hashlib
import json

from app.harness import plan_state, sessions


def test_slice1_plan_state_stealth_on_lt3_and_active_on_ge3_with_api(client):
    """Slice 1: 1-2 step lightweight tasks keep Plan State strictly hidden (active=False, empty anchor);
    >=3 step tasks activate Plan State, support step status progression & collapse persistence via HTTP API.
    """
    sess = client.post("/api/chat/sessions", json={"title": "计划状态机验证", "mode": "chat"}).json()
    sid = sess["id"]

    # Fresh session: Plan State is hidden with zero anchor overhead
    r0 = client.get(f"/api/chat/sessions/{sid}/plan")
    assert r0.status_code == 200
    p0 = r0.json()
    assert p0["active"] is False
    assert p0["steps"] == []
    assert p0["anchor"] == ""
    assert plan_state.format_plan_tail_anchor(p0) == ""

    # 1-step or 2-step lightweight task MUST stay hidden (stealth rule)
    r_two = client.put(
        f"/api/chat/sessions/{sid}/plan",
        json={
            "focus": "简单问答",
            "steps": [
                {"id": "s1", "title": "解释欧姆定律", "status": "in_progress"},
                {"id": "s2", "title": "举一个电阻例子", "status": "pending"},
            ],
        },
    )
    assert r_two.status_code == 200
    p_two = r_two.json()
    assert p_two["active"] is False
    assert p_two["steps"] == []
    assert p_two["anchor"] == ""
    assert p_two.get("hidden_reason") == "lt_3_steps"

    # Confirm persisted session still has no active plan state
    assert plan_state.get_plan(sid)["active"] is False
    assert plan_state.format_plan_anchor(plan_state.get_plan(sid)) == ""

    # 3+ step complex task activates Plan State
    r_four = client.put(
        f"/api/chat/sessions/{sid}/plan",
        json={
            "focus": "推导补码加法逆元",
            "steps": [
                {"id": "step_1", "title": "建立模 256 同余环直觉", "status": "done"},
                {"id": "step_2", "title": "推导补码加法逆元", "status": "in_progress"},
                {"id": "step_3", "title": "检验 127+1 溢出边界", "status": "pending"},
                {"id": "step_4", "title": "完成 8 位补码实战题", "status": "pending"},
            ],
        },
    )
    assert r_four.status_code == 200
    p_four = r_four.json()
    assert p_four["active"] is True
    assert len(p_four["steps"]) == 4
    assert p_four["summary"]["done"] == 1
    assert p_four["summary"]["in_progress"] == 1
    assert p_four["summary"]["pending"] == 2
    assert p_four["focus"] == "推导补码加法逆元"
    assert "<plan_state_checkpoint>" in p_four["anchor"]
    assert "推导补码加法逆元" in p_four["anchor"]

    # Step progression via PATCH advances focus automatically when current step finishes
    r_patch = client.patch(
        f"/api/chat/sessions/{sid}/plan/steps/step_2",
        json={"status": "done", "note": "已掌握 256-b 逆元推导"},
    )
    assert r_patch.status_code == 200
    p_next = r_patch.json()
    assert p_next["active"] is True
    step_map = {x["id"]: x for x in p_next["steps"]}
    assert step_map["step_2"]["status"] == "done"
    assert step_map["step_3"]["status"] == "in_progress"
    assert p_next["focus"] == "检验 127+1 溢出边界"

    # Collapse state persists across reload reads
    r_col = client.put(f"/api/chat/sessions/{sid}/plan", json={"collapsed": True})
    assert r_col.status_code == 200
    assert r_col.json()["collapsed"] is True
    assert client.get(f"/api/chat/sessions/{sid}/plan").json()["collapsed"] is True


def test_slice2_tail_checkpoint_anchor_and_static_prefix_sha256_zero_drift_across_progress_and_compact(client):
    """Slice 2:
    - Simple 1-turn Q&A keeps Plan State hidden with zero <plan_state_checkpoint> in static or dynamic prompt.
    - 3+ step complex task activates Plan State, injects <plan_state_checkpoint> STRICTLY at tail dynamic context
      (never in static system prefix), and preserves 100% identical static system SHA-256 across:
      Turn 1 (hidden) -> Turn 2 (plan active) -> Turn 3 (step progress updated) -> Turn 4 (after compaction).
    """
    from app.harness import agent, replay, tools
    from app.providers.anthropic import AnthropicProvider
    from app.providers.openai_compat import OpenAICompatProvider

    cap = replay.ReplayCaptureProvider([
        {"assistant": "模运算就像表盘，超过模数就自动绕回起点。"},
        {"assistant": "好，我们分 4 步系统啃完二进制补码，先进入第 1 步：建立模 256 表盘直觉。"},
        {"assistant": "第 1 步已掌握！现在进入第 2 步：推导补码加法逆元 256 - b。"},
        {"assistant": "压缩后继续推进：当前聚焦第 2 步补码加法逆元，下一步验证溢出边界。"},
    ])
    orig_llm_by_id = agent.llm_by_id
    agent.llm_by_id = lambda mid, task="chat": replay.make_capture_llm(cap, task) if mid == "t15-cap" else orig_llm_by_id(mid, task)

    async def _collect(gen):
        return [ev async for ev in gen]

    try:
        sess = sessions.create_session(
            title="补码多步锚点测试",
            mode="chat",
            model_id="t15-cap",
            memory_strategy="v0",
            settings={"harness_protocol": "hybrid_bc"},
        )
        sid = sess["id"]

        # Turn 1: Simple lightweight Q&A -> Plan State stays completely hidden
        ev1 = asyncio.run(_collect(agent.run_turn(sid, "一句话解释什么是模运算？")))
        assert not any(e.get("type") == "plan_state" for e in ev1)
        assert plan_state.get_plan(sid)["active"] is False
        req1 = cap.captured_requests[0]
        assert "<plan_state_checkpoint>" not in (req1.system or "")
        assert "<plan_state_checkpoint>" not in (req1.system_dynamic or "")
        sha1 = hashlib.sha256((req1.system or "").encode("utf-8")).hexdigest()
        u1 = next(e for e in ev1 if e.get("type") == "usage")
        assert u1.get("static_prefix_sha256") == sha1

        # Turn 2: 4-step complex task -> Plan State activates & injects anchor strictly at tail dynamic context
        prompt_4step = (
            "请带我分4步系统啃完这一章二进制补码：\n"
            "1. 建立模 256 表盘直觉\n"
            "2. 推导补码加法逆元\n"
            "3. 分析 127+1 有符号溢出边界\n"
            "4. 完成综合实战题"
        )
        ev2 = asyncio.run(_collect(agent.run_turn(sid, prompt_4step)))
        plan_evs2 = [e for e in ev2 if e.get("type") == "plan_state"]
        assert plan_evs2 and plan_evs2[-1]["plan"]["active"] is True
        assert len(plan_evs2[-1]["plan"]["steps"]) == 4
        req2 = cap.captured_requests[1]
        assert "<plan_state_checkpoint>" not in (req2.system or "")
        assert "<plan_state_checkpoint>" in (req2.system_dynamic or "")
        assert "建立模 256 表盘直觉" in (req2.system_dynamic or "")
        sha2 = hashlib.sha256((req2.system or "").encode("utf-8")).hexdigest()
        u2 = next(e for e in ev2 if e.get("type") == "usage")
        assert sha2 == sha1
        assert u2.get("static_prefix_sha256") == sha1
        assert u2.get("prefix_reused") is True

        # Turn 3: Update step 1 -> done via update_plan_state tool, then run next turn
        p_cur = plan_state.get_plan(sid)
        updated_steps = [
            {**p_cur["steps"][0], "status": "done"},
            {**p_cur["steps"][1], "status": "in_progress"},
            p_cur["steps"][2],
            p_cur["steps"][3],
        ]
        tool_out = asyncio.run(
            tools.execute(
                "update_plan_state",
                {"steps": updated_steps, "focus": "推导补码加法逆元"},
                tools.ToolContext(session_id=sid, mode="chat"),
            )
        )
        assert "已更新" in tool_out or "推导补码加法逆元" in tool_out

        ev3 = asyncio.run(_collect(agent.run_turn(sid, "第一步已经彻底明白，请带我推进第二步")))
        req3 = cap.captured_requests[2]
        assert "<plan_state_checkpoint>" not in (req3.system or "")
        assert "[✓] 建立模 256 表盘直觉" in (req3.system_dynamic or "")
        assert "[→] 推导补码加法逆元" in (req3.system_dynamic or "")
        sha3 = hashlib.sha256((req3.system or "").encode("utf-8")).hexdigest()
        u3 = next(e for e in ev3 if e.get("type") == "usage")
        assert sha3 == sha1
        assert u3.get("static_prefix_sha256") == sha1

        # Verify wire-level OpenAI & Anthropic static prefix byte identity & tail placement
        oa = OpenAICompatProvider({"id": "oa", "model": "gpt-4o", "base_url": "https://api.openai.com/v1"}, "dummy")
        an = AnthropicProvider({"id": "an", "model": "claude-sonnet-4", "base_url": "https://api.anthropic.com"}, "dummy")
        oa1, oa3 = oa._body(req1), oa._body(req3)
        an1, an3 = an._body(req1), an._body(req3)
        assert oa1["messages"][0] == oa3["messages"][0]
        assert "<plan_state_checkpoint>" not in oa3["messages"][0]["content"]
        assert "<plan_state_checkpoint>" in oa3["messages"][-1]["content"]
        assert an1["system"] == an3["system"]
        assert all("<plan_state_checkpoint>" not in b.get("text", "") for b in an3["system"])

        # Turn 4: Compact history via API, then run Turn 4 -> static SHA-256 STILL 100% identical & plan preserved!
        comp = client.post(f"/api/chat/sessions/{sid}/compact")
        assert comp.status_code == 200
        assert comp.json()["compacted"] > 0

        ev4 = asyncio.run(_collect(agent.run_turn(sid, "压缩后继续当前步骤")))
        req4 = cap.captured_requests[3]
        assert "<plan_state_checkpoint>" not in (req4.system or "")
        assert "<plan_state_checkpoint>" in (req4.system_dynamic or "")
        assert "[✓] 建立模 256 表盘直觉" in (req4.system_dynamic or "")
        assert "[→] 推导补码加法逆元" in (req4.system_dynamic or "")
        sha4 = hashlib.sha256((req4.system or "").encode("utf-8")).hexdigest()
        u4 = next(e for e in ev4 if e.get("type") == "usage")
        assert sha4 == sha1
        assert u4.get("static_prefix_sha256") == sha1
        assert u4.get("prefix_reused") is True
    finally:
        agent.llm_by_id = orig_llm_by_id


def test_slice3_plan_state_resume_across_checkpoints_and_cross_device_sync_bundle(client, tmp_path, monkeypatch):
    """Slice 3:
    - Active Plan State persists in sessions.meta + run_checkpoints(kind='plan_state') without polluting file-undo checkpoints.
    - Exporting via existing api/sync.py bundle from Device A and importing into a brand-new Device B DB
      accurately restores done steps, current focus (in_progress) step, and pending steps!
    - Portable summary mirror NEVER creates a spurious <conversation_checkpoint> before compaction.
    """
    from app import db
    from app.api import sync as sync_api
    from app.harness import agent, checkpoints

    sess = client.post("/api/chat/sessions", json={"title": "跨端续跑实战", "mode": "tutor"}).json()
    sid = sess["id"]
    sessions.add_message(sid, "user", "带我分4步掌握 STM32 DMA 环形缓冲")
    sessions.add_message(sid, "assistant", "已进入第 2 步：配置循环模式与半传输中断。")

    r_set = client.put(
        f"/api/chat/sessions/{sid}/plan",
        json={
            "focus": "配置循环模式与半传输中断",
            "steps": [
                {"id": "step_1", "title": "理解 DMA 通道与总线仲裁", "status": "done", "note": "已掌握"},
                {"id": "step_2", "title": "配置循环模式与半传输中断", "status": "in_progress"},
                {"id": "step_3", "title": "处理 Cache 一致性与内存屏障", "status": "pending"},
                {"id": "step_4", "title": "实测高速串口吞吐与防溢出", "status": "pending"},
            ],
        },
    )
    assert r_set.status_code == 200
    assert r_set.json()["active"] is True

    # 1. Portable summary mirror does NOT create spurious <conversation_checkpoint> before compaction
    s_fresh = sessions.get_session(sid)
    assert agent.build_checkpoint_message(s_fresh.get("summary") or "", session=s_fresh) is None

    # 2. run_checkpoints stores durable plan_state checkpoint WITHOUT polluting file-undo list_run_checkpoints
    latest_cp = checkpoints.get_latest_plan_checkpoint(sid)
    assert latest_cp is not None
    assert latest_cp["focus"] == "配置循环模式与半传输中断"
    assert len(latest_cp["steps"]) == 4
    # File-undo list must remain empty for a plan-only run
    cp_rows = db.q("SELECT run_id FROM run_checkpoints WHERE session_id=? AND kind='plan_state'", (sid,))
    assert cp_rows
    assert checkpoints.list_run_checkpoints(cp_rows[0]["run_id"]) == []

    # 3. Simulate Device A -> Device B cross-device sync via existing api/sync.py bundle (untouched!)
    bundle = sync_api._build_sync_bundle()
    exported_sessions = [x for x in bundle.get("chat_sessions", []) if x["id"] == sid]
    assert len(exported_sessions) == 1

    # Switch to brand-new Device B isolated DB
    monkeypatch.setenv("KW_DATA", str(tmp_path / "device_b_data"))
    monkeypatch.setenv("KW_VAULT", str(tmp_path / "device_b_vault"))
    db.reset_connection()
    db.conn()

    # Device B initially has no session
    assert sessions.get_session(sid) is None
    # Import synced chat sessions onto Device B
    sync_api._merge_chat_sessions(exported_sessions)

    # Query Plan State on Device B -> MUST accurately restore done / in_progress (focus) / pending steps!
    restored = plan_state.get_plan(sid)
    assert restored["active"] is True
    assert restored["focus"] == "配置循环模式与半传输中断"
    by_id = {st["id"]: st for st in restored["steps"]}
    assert by_id["step_1"]["status"] == "done"
    assert by_id["step_2"]["status"] == "in_progress"
    assert by_id["step_3"]["status"] == "pending"
    assert by_id["step_4"]["status"] == "pending"

    # Also verify POST /api/chat/sessions/{sid}/plan/restore on a fresh session payload
    s2 = sessions.create_session(title="目标端会话", mode="chat")
    r_res = client.post(
        f"/api/chat/sessions/{s2['id']}/plan/restore",
        json={"plan_state": restored},
    )
    assert r_res.status_code == 200
    assert r_res.json()["active"] is True
    assert r_res.json()["focus"] == "配置循环模式与半传输中断"
    assert len(r_res.json()["steps"]) == 4

    # Verify newer summary marker timestamp overrides stale meta.plan_state on reload
    newer_state = {
        **restored,
        "focus": "处理 Cache 一致性与内存屏障",
        "updated": "2099-01-01T00:00:00+00:00",
        "steps": [
            {**restored["steps"][0], "status": "done"},
            {**restored["steps"][1], "status": "done"},
            {**restored["steps"][2], "status": "in_progress"},
            restored["steps"][3],
        ],
    }
    db.exec(
        "UPDATE sessions SET summary=? WHERE id=?",
        (plan_state.embed_plan_in_summary("", newer_state), s2["id"]),
    )
    synced_plan = client.get(f"/api/chat/sessions/{s2['id']}/plan").json()
    assert synced_plan["focus"] == "处理 Cache 一致性与内存屏障"
    assert {st["id"]: st["status"] for st in synced_plan["steps"]}["step_2"] == "done"
    assert {st["id"]: st["status"] for st in synced_plan["steps"]}["step_3"] == "in_progress"


def test_slice4_oversized_tool_output_auto_spills_with_lossless_chunk_read_and_traversal_guard(client):
    """Slice 4:
    - Oversized tool output automatically spills verbatim to KW_DATA/tool_outputs/<spill_id>.txt,
      returning bounded head+tail preview with `spill_id` (zero tail loss).
    - `read_tool_output(spill_id=...)`, `read_tool_spill(spill_id=...)`, and `GET /api/harness/tool-spills/{spill_id}`
      read arbitrary offset/limit chunks reconstructing 100% of original output.
    - Malicious path-traversal spill_ids are strictly rejected.
    """
    import re
    from app import config
    from app.harness import tools

    big_chunks = [f"LINE_{i:04d}: " + ("abcdef0123456789" * 4) for i in range(320)]
    big_chunks[0] = "SPILL_HEAD_0001_START"
    big_chunks[160] = "SPILL_MID_UNIQUE_7788_EXACT_PAYLOAD"
    big_chunks[-1] = "SPILL_TAIL_9999_ERROR_SUMMARY"
    full_payload = "\n".join(big_chunks)
    assert len(full_payload) > 20000

    async def _huge_tool(args, ctx):
        return full_payload

    tools._TOOLS["_t15_huge_probe"] = tools.Tool(
        tools.ToolSpec("_t15_huge_probe", "huge probe", {"type": "object", "properties": {}}),
        _huge_tool,
        category="eval",
    )
    try:
        tctx = tools.ToolContext(run_id="run_spill_t15")
        out = asyncio.run(tools.execute("_t15_huge_probe", {}, tctx))
        # Bounded head+tail preview preserving both head and tail error summary
        assert len(out) < len(full_payload) * 0.5
        assert "SPILL_HEAD_0001_START" in out
        assert "SPILL_TAIL_9999_ERROR_SUMMARY" in out
        assert "SPILL_MID_UNIQUE_7788_EXACT_PAYLOAD" not in out

        m_sid = re.search(r"spill_id=([a-zA-Z0-9_-]{4,64})", out)
        assert m_sid is not None, f"Missing spill_id in output: {out[:400]}"
        spill_id = m_sid.group(1)

        # Stored strictly inside isolated KW_DATA
        spill_file = (config.data_dir() / "tool_outputs" / f"{spill_id}.txt").resolve()
        assert spill_file.is_file()
        assert spill_file.read_text(encoding="utf-8") == full_payload

        # Read-only classification
        assert tools.is_read_only("read_tool_output") is True
        assert tools.is_read_only("read_tool_spill") is True

        # Lossless chunked reconstruction via HTTP API seam
        reconstructed = []
        offset = 0
        while True:
            r_ch = client.get(f"/api/harness/tool-spills/{spill_id}", params={"offset": offset, "limit": 4000})
            assert r_ch.status_code == 200
            data = r_ch.json()
            reconstructed.append(data["chunk"])
            if data["remaining"] <= 0:
                break
            offset = data["end"]
        assert "".join(reconstructed) == full_payload

        # Mid-offset read via read_tool_output(spill_id=...) and read_tool_spill(spill_id=...)
        mid_idx = full_payload.index("SPILL_MID_UNIQUE_7788_EXACT_PAYLOAD")
        via_rto = asyncio.run(
            tools.execute("read_tool_output", {"spill_id": spill_id, "offset": max(0, mid_idx - 20), "limit": 300}, tctx)
        )
        assert "SPILL_MID_UNIQUE_7788_EXACT_PAYLOAD" in via_rto

        via_rts = asyncio.run(
            tools.execute("read_tool_spill", {"spill_id": spill_id, "offset": max(0, mid_idx - 20), "limit": 120}, tctx)
        )
        assert "SPILL_MID_UNIQUE_7788_EXACT_PAYLOAD" in via_rts

        # Path traversal & invalid spill_id strictly rejected
        for bad_id in ("../secrets", "..\\config", "sub/dir", "a", "bad id!@#"):
            res_bad = asyncio.run(tools.execute("read_tool_spill", {"spill_id": bad_id, "offset": 0, "limit": 200}, tctx))
            assert "ERR_TOOL_SPILL_ID_INVALID" in res_bad or "ERR_TOOL_SPILL_NOT_FOUND" in res_bad
            r_http_bad = client.get(f"/api/harness/tool-spills/{bad_id}")
            assert r_http_bad.status_code in (400, 404)
    finally:
        tools._TOOLS.pop("_t15_huge_probe", None)


def test_slice5_readonly_teaching_modes_physically_block_all_write_disk_tools(client):
    """Slice 5:
    - Read-only teaching modes (`reading`, `feynman`, `quiz`, `exam`) physically block ALL write-disk tools
      in `permissions.evaluate_permission`, `tools.get_effective_policy`, `tools.execute`, and `agent.run_turn`,
      even if explicit user allow rules or session grants exist.
    - Read-only retrieval tools stay allowed; immutable safety guards still block `.env` / `rm -rf`.
    """
    from app import config
    from app.harness import agent, code_runner, permissions, replay, tools

    write_tools = (
        "write_note_outline",
        "patch_note",
        "create_note",
        "update_note",
        "append_note",
        "delete_note",
        "write_practice_file",
        "edit_project_file",
        "run_project_check",
        "edit_file",
        "write_file",
        "manage_skill",
    )
    readonly_modes = ("reading", "feynman", "quiz", "exam")

    sess = sessions.create_session(title="精读只读物理护栏", mode="reading", model_id="t15-ro-cap", memory_strategy="v0")
    sid = sess["id"]

    # Attempt to bypass with user allow rules AND session grants — read-only block MUST still win!
    permissions.save_rules([{"pattern": "create_note(*)", "action": "allow"}, {"pattern": "write_note_outline(*)", "action": "allow"}])
    permissions.grant_session(sid, "create_note(*)")
    permissions.grant_session(sid, "write_note_outline(*)")
    try:
        for mode in readonly_modes:
            for wt in write_tools:
                pol, reason, src = permissions.evaluate_permission(wt, {"path": "x.md"}, mode=mode, session_id=sid, base_policy="auto")
                assert pol == "deny", f"{mode} failed to deny {wt}: pol={pol}, src={src}"
                assert reason
                eff_pol, _ = tools.get_effective_policy(wt, mode=mode, args={"path": "x.md"}, session_id=sid)
                assert eff_pol == "deny", f"tools.get_effective_policy({wt}, mode={mode}) returned {eff_pol}"

        # Read-only tools remain allowed in reading mode; create_quiz remains allowed in quiz mode
        for ro_tool in ("search_notes", "read_note", "search_kb", "read_tool_output", "read_tool_spill", "calculate"):
            pol, _ = tools.get_effective_policy(ro_tool, mode="reading", session_id=sid)
            assert pol == "auto", f"Read-only tool {ro_tool} wrongly blocked in reading mode: {pol}"
        pol_cq, _ = tools.get_effective_policy("create_quiz", mode="quiz", session_id=sid)
        assert pol_cq == "auto"

        # Default v6 `memory` disk-write commands are physically blocked in reading mode while `view` stays allowed
        for mem_w_cmd in ("create", "str_replace", "insert", "delete", "rename"):
            m_pol, _ = tools.get_effective_policy("memory", mode="reading", args={"command": mem_w_cmd, "path": "/memories/x.md"}, session_id=sid)
            assert m_pol == "deny", f"memory({mem_w_cmd}) was NOT blocked in reading mode"
        m_view_pol, _ = tools.get_effective_policy("memory", mode="reading", args={"command": "view", "path": "/memories"}, session_id=sid)
        assert m_view_pol == "auto"

        # Direct tools.execute in reading mode physically blocks vault & workspace writes (0 disk files created)
        vault_root = config.vault_dir()
        before_notes = list(vault_root.rglob("*.md")) if vault_root.exists() else []
        r_direct = asyncio.run(
            tools.execute(
                "create_note",
                {"title": "不应被写入的精读笔记", "body": "should never touch disk"},
                tools.ToolContext(session_id=sid, mode="reading"),
            )
        )
        assert "禁止" in r_direct or "只读" in r_direct or "权限拦截" in r_direct
        after_notes = list(vault_root.rglob("*.md")) if vault_root.exists() else []
        assert len(after_notes) == len(before_notes)

        # End-to-end agent.run_turn in reading mode when model forcibly attempts write tool calls
        cap = replay.ReplayCaptureProvider([
            {
                "assistant": "",
                "tool_calls": [
                    {"id": "ro_w1", "name": "create_note", "arguments": {"title": "偷写笔记", "body": "hack"}},
                    {"id": "ro_w2", "name": "write_note_outline", "arguments": {"action": "create", "title": "偷写提纲", "sections": ["A"]}},
                    {"id": "ro_w3", "name": "write_practice_file", "arguments": {"path": "hack_ro.py", "content": "print(1)"}},
                ],
            },
            {"assistant": "精读模式仅支持溯源研读，已跳过写盘操作。"},
        ])
        orig_llm_by_id = agent.llm_by_id
        agent.llm_by_id = lambda mid, task="chat": replay.make_capture_llm(cap, task) if mid == "t15-ro-cap" else orig_llm_by_id(mid, task)
        try:
            async def _collect():
                return [ev async for ev in agent.run_turn(sid, "请精读原文并顺手帮我把笔记和代码写进硬盘")]

            evs = asyncio.run(_collect())
            # Tool definitions exposed in reading mode must NOT include write_note_outline
            exposed_names = {t.name for t in (cap.captured_requests[0].tools or [])}
            assert "write_note_outline" not in exposed_names
            assert "create_note" not in exposed_names

            # All three forced write tool calls were denied before execution
            tr_evs = [e for e in evs if e.get("type") == "tool_result"]
            assert len(tr_evs) == 3
            for tr in tr_evs:
                assert "只读" in tr["result"] or "禁止" in tr["result"]
            assert len(list(vault_root.rglob("*.md")) if vault_root.exists() else []) == len(before_notes)
            assert not (code_runner.workspace_root() / "hack_ro.py").exists()
        finally:
            agent.llm_by_id = orig_llm_by_id

        # Immutable safety guard blocks .env read & destructive shell even in chat mode
        env_res = asyncio.run(
            tools.execute("read_project_file", {"path": ".env"}, tools.ToolContext(mode="chat"))
        )
        assert "安全护栏" in env_res or "权限拦截" in env_res
        rm_res = asyncio.run(
            tools.execute("run_project_check", {"command": "rm -rf /"}, tools.ToolContext(mode="chat"))
        )
        assert "安全护栏" in rm_res or "权限拦截" in rm_res
    finally:
        permissions.save_rules([])
        permissions.clear_session_grants(sid)


def test_slice6_expanded_eval_suite_has_28_plus_deterministic_cases_and_passes_100_percent(client):
    """Slice 6: Agent Harness offline deterministic eval suite expands to >= 28 cases
    (covering Plan State stealth/tail/resume, prefix SHA-256 zero drift, tool spill,
    read-only physical write block, Stepboard synergy, and Staging Drafts Box gate) and passes 100%.
    """
    r = client.post("/api/system/harness/eval", json={"live": False})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True, f"Failed cases: {[c for c in data['cases'] if not c['passed']]}"
    assert data["total"] >= 28, f"Expected >= 28 eval cases, got {data['total']}"
    assert data["passed"] == data["total"]
    assert data["pass_rate"] == 1.0

    ids = {c["id"] for c in data["cases"]}
    required_ids = {
        "plan_state_stealth_lt3",
        "plan_state_tail_anchor_ge3",
        "plan_state_resume_reload_and_sync",
        "static_prefix_sha256_zero_drift",
        "tool_output_spill_and_chunk_read",
        "tool_spill_id_traversal_guard",
        "readonly_modes_physical_write_block",
        "stepboard_multiskill_synergy_no_cap",
        "staging_drafts_box_gate_and_default_style",
    }
    missing = required_ids - ids
    assert not missing, f"Missing required eval cases: {missing}"


def test_slice7_plan_clear_sse_and_js_summary_marker_roundtrip(client):
    """Slice 7:
    - Clearing an active plan via `update_plan_state(steps=[])` emits SSE `plan_state` with `active=False`
      so the UI removes the bar cleanly instead of leaving stale state.
    - Real Node.js execution verifies `chat_view.js` summary marker stripping & cross-device decoding
      matches backend `plan_state.embed_plan_in_summary` verbatim without leaking markers into mobile direct LLM.
    """
    import subprocess
    from pathlib import Path
    from app.harness import agent, replay

    # 1. Verify clearing an active plan via tool inside agent.run_turn emits plan_state(active=False)
    cap = replay.ReplayCaptureProvider([
        {"assistant": "", "tool_calls": [{"id": "clr_1", "name": "update_plan_state", "arguments": {"steps": []}}]},
        {"assistant": "已清空当前多步骤任务清单。"},
    ])
    orig_llm_by_id = agent.llm_by_id
    agent.llm_by_id = lambda mid, task="chat": replay.make_capture_llm(cap, task) if mid == "t15-clr-cap" else orig_llm_by_id(mid, task)
    try:
        s = sessions.create_session(title="清空计划通知测试", mode="chat", model_id="t15-clr-cap", memory_strategy="v0")
        plan_state.set_plan(
            s["id"],
            [
                {"id": "step_1", "title": "步一", "status": "done"},
                {"id": "step_2", "title": "步二", "status": "in_progress"},
                {"id": "step_3", "title": "步三", "status": "pending"},
            ],
        )
        async def _go():
            return [ev async for ev in agent.run_turn(s["id"], "清空任务清单")]
        evs = asyncio.run(_go())
        plan_evs = [e for e in evs if e.get("type") == "plan_state"]
        assert plan_evs and plan_evs[-1]["plan"]["active"] is False
        assert plan_state.get_plan(s["id"])["active"] is False
    finally:
        agent.llm_by_id = orig_llm_by_id

    # 2. Real Node.js round-trip test of backend embed_plan_in_summary -> frontend decode/strip logic
    embedded = plan_state.embed_plan_in_summary(
        "- 学习目标：掌握补码",
        {
            "version": 1,
            "active": True,
            "focus": "推导补码加法逆元",
            "collapsed": True,
            "updated": "2026-12-13T15:00:00Z",
            "steps": [
                {"id": "step_1", "title": "建立模 256 表盘直觉", "status": "done", "note": "已掌握"},
                {"id": "step_2", "title": "推导补码加法逆元", "status": "in_progress", "note": ""},
                {"id": "step_3", "title": "检验 127+1 溢出边界", "status": "pending", "note": ""},
            ],
        },
    )
    wt_root = Path(__file__).resolve().parents[2]
    chat_js_path = str((wt_root / "frontend" / "js" / "chat_view.js").resolve())
    # Read real _stripPlanSummaryMarker and _decodePlanFromSummary from chat_view.js and execute in Node
    node_script = (
        "const fs = require('fs');\n"
        f"const src = fs.readFileSync({json.dumps(chat_js_path)}, 'utf8');\n"
        "const mStrip = src.match(/_stripPlanSummaryMarker\\(raw\\)\\s*\\{[\\s\\S]*?\\n \\}/);\n"
        "const mDecode = src.match(/_decodePlanFromSummary\\(summaryText\\)\\s*\\{[\\s\\S]*?\\n \\}/);\n"
        "if (!mStrip || !mDecode) throw new Error('Methods not found');\n"
        "const obj = eval('({' + mStrip[0] + ', ' + mDecode[0] + '})');\n"
        f"const input = {json.dumps(embedded)};\n"
        "const stripped = obj._stripPlanSummaryMarker(input);\n"
        "const decoded = obj._decodePlanFromSummary(input);\n"
        "process.stdout.write(JSON.stringify({ stripped, decoded }));\n"
    )
    proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, encoding="utf-8", check=True)
    res = json.loads(proc.stdout)
    assert res["stripped"] == "- 学习目标：掌握补码"
    assert "<!--kw_plan:" not in res["stripped"]
    assert res["decoded"]["active"] is True
    assert res["decoded"]["focus"] == "推导补码加法逆元"
    assert res["decoded"]["collapsed"] is True
    assert [x["status"] for x in res["decoded"]["steps"]] == ["done", "in_progress", "pending"]







