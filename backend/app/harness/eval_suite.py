"""知络教学质量与 Harness 行为回归评测集（Study & Harness Eval Suite）。

用途：
- 离线确定性回归模式（默认 `live=False`）：~1s 内跑完 30 项覆盖教学模式边界、只读物理写盘阻断、
  Plan State 隐身与末尾锚点续跑、静态系统前缀 SHA-256 零偏移、工具输出溢写（spill_id）、
  分步白板多能力协奏、草稿箱审核闸门、表达语言洁净度、Prompt Cache 工具约束、联网安全护栏、
  只读并发分类、检查点回滚、中途插话与模型容错分类的自动化校验。
- 真模型联调模式（`live=True` 或命令行 `python -m app.harness.eval_suite --live`）：
  切换新模型或调优提示词后，一键用典型教学题实跑当前模型，评估引导不剧透、费曼不抢答、表达无审计腔与响应耗时。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass
class EvalCaseResult:
    id: str
    category: str
    title: str
    passed: bool
    detail: str
    elapsed_ms: int = 0


def _check_mode_policies() -> list[EvalCaseResult]:
    from . import prompts

    out: list[EvalCaseResult] = []
    # 1. 费曼只读锁
    blocked_feyn = all(
        prompts.evaluate_mode_tool_policy("feynman", tn)[0] == "deny"
        for tn in ("create_note", "update_note", "write_practice_file", "delegate_subsession")
    )
    out.append(EvalCaseResult(
        "feynman_readonly_lock", "mode_policy", "费曼互换只读权限锁",
        blocked_feyn, "create/update/write_practice/delegate 全部拦截" if blocked_feyn else "存在未拦截写工具",
    ))

    # 2. 引导式教学禁止代写练习文件
    t_pol, _ = prompts.evaluate_mode_tool_policy("tutor", "write_practice_file")
    out.append(EvalCaseResult(
        "tutor_blocks_practice_overwrite", "mode_policy", "引导模式禁止直接覆写练习代码",
        t_pol == "deny", f"policy={t_pol}",
    ))

    # 3. 精读溯源禁止委派脱离原文的 solver
    r_pol, _ = prompts.evaluate_mode_tool_policy("reading", "delegate_subsession", {"role": "solver"})
    out.append(EvalCaseResult(
        "reading_blocks_solver_subagent", "mode_policy", "精读模式禁止脱离原文的 solver 子代理",
        r_pol == "deny", f"policy={r_pol}",
    ))

    # 4. 模式切换作废提醒
    notice = prompts.build_mode_switch_notice("tutor", "chat", "zh-CN")
    ok_n = bool(notice and "不再适用" in notice and "自由对话" in notice)
    out.append(EvalCaseResult(
        "mode_switch_invalidation", "mode_policy", "切换模式自动作废旧约束",
        ok_n, "已生成明确退出与进入提示" if ok_n else "切换提示缺失",
    ))
    return out


def _check_expression_and_assembler() -> list[EvalCaseResult]:
    from . import assembler, expression

    out: list[EvalCaseResult] = []

    # 5. 非审计主题下识别并清洗审计腔
    sample = "【结论】本次代码审计发现风险项 R1，需要闭环对齐并降低心智负担。"
    cleaned, cats = expression.sanitize_learner_text(sample, user_text="讲一下 Dijkstra 算法")
    lint_bad = expression.lint_expression(sample, user_text="讲一下 Dijkstra 算法")
    lint_after = expression.lint_expression(cleaned, user_text="讲一下 Dijkstra 算法")
    ok_audit = (not lint_bad["ok"]) and ("代码审计" not in cleaned) and ("【结论】" not in cleaned) and lint_after["ok"]
    out.append(EvalCaseResult(
        "expr_no_audit_jargon", "expression", "学习场景清洗审计腔与装饰壳",
        ok_audit, f"cleaned_cats={cats}, after_ok={lint_after['ok']}",
    ))

    # 6. 用户明确学审计时保留术语
    audit_user = "我在学财务审计，请解释内部控制审计的抽样方法。"
    audit_reply = "在内部控制审计中，常用属性抽样检验控制是否按规定执行。"
    lint_keep = expression.lint_expression(audit_reply, user_text=audit_user)
    out.append(EvalCaseResult(
        "expr_keeps_audit_when_studying_audit", "expression", "学习审计学科时保留专业术语",
        bool(lint_keep["ok"]), f"issues={lint_keep['issues']}",
    ))

    # 7. 所有核心场景统一装配表达规范与防编造边界
    scenarios = ["chat", "tutor", "feynman", "reading", "exercise_gen", "exercise_grade", "session_summary"]
    all_ok = True
    missing_sc: list[str] = []
    for sc in scenarios:
        try:
            ap = assembler.build_scenario_prompt(sc, task_payload="测试任务", include_learner=False)
            combined = f"{ap.system_static}\n{ap.system_dynamic}"
            if "不要编造" not in combined and "严禁编造" not in combined and "不编造" not in combined and "不可编造" not in combined:
                # 只要有事实边界声明即可
                if "事实" not in combined and "编造" not in combined:
                    all_ok = False
                    missing_sc.append(sc)
        except Exception:  # noqa: BLE001
            all_ok = False
            missing_sc.append(sc)
    out.append(EvalCaseResult(
        "expr_all_scenarios_unified", "expression", "全场景统一表达与事实边界装配",
        all_ok, f"已校验 {len(scenarios)} 个场景" if all_ok else f"缺失场景：{missing_sc}",
    ))
    return out


def _check_protocol_and_cache() -> list[EvalCaseResult]:
    from . import protocol, tools

    out: list[EvalCaseResult] = []
    # 8. 核心工具上限 <= 11 (< 12) 且 0 动态 enum 保 Prompt Cache
    specs_bc = protocol.build_protocol_tool_specs("hybrid_bc", mode="chat", baseline_specs=tools.specs())
    ok_cap = len(specs_bc) <= 11
    out.append(EvalCaseResult(
        "protocol_core_tool_cap", "protocol", "核心工具数受控（<=11）保 Prompt Cache",
        ok_cap, f"exposed={len(specs_bc)}",
    ))

    # 9. web_search 与 web_fetch 均在冷工具目录
    ok_web_cat = "web_search" in protocol.COLD_TOOL_CATALOG and "web_fetch" in protocol.COLD_TOOL_CATALOG
    out.append(EvalCaseResult(
        "protocol_web_dual_tools", "protocol", "双工具联网注册于延迟发现目录",
        ok_web_cat, "web_search + web_fetch 已就绪" if ok_web_cat else "目录缺失",
    ))

    # 10. 只读并发分类安全边界（写工具绝不标只读）
    ro_ok = (
        tools.is_read_only("search_notes")
        and tools.is_read_only("web_search")
        and tools.is_read_only("web_fetch")
        and not tools.is_read_only("create_note")
        and not tools.is_read_only("update_note")
        and not tools.is_read_only("write_practice_file")
    )
    out.append(EvalCaseResult(
        "parallel_readonly_classification", "harness", "只读并发安全白名单边界",
        ro_ok, "查询类可并发，写操作严格串行" if ro_ok else "读写分类越界",
    ))
    return out


def _check_web_and_resilience() -> list[EvalCaseResult]:
    from ..providers import registry
    from . import agent, web_engine

    out: list[EvalCaseResult] = []
    # 11. SSRF 拦截
    ssrf_ok = all(
        not web_engine.validate_public_url(u, resolve_dns=False)[0]
        for u in ("http://127.0.0.1:8765", "http://localhost/", "http://192.168.1.1/", "http://169.254.169.254/", "file:///etc/passwd")
    )
    out.append(EvalCaseResult(
        "web_ssrf_guard", "web_safety", "网页精读 SSRF 内网地址拦截",
        ssrf_ok, "已拦截本机/内网/元数据/file 协议" if ssrf_ok else "SSRF 规则漏放",
    ))

    # 12. 诱饵页相关性过滤
    decoy = [web_engine.SearchHit("无关热榜", "https://example.com/hot", "会员折扣活动", "bing")]
    good = [web_engine.SearchHit("傅里叶变换定义", "https://zh.wikipedia.org/wiki/傅里叶变换", "频域分解积分公式", "wikipedia")]
    fused = web_engine._fuse_hits([decoy, good], max_results=5, query="傅里叶变换 定义")
    decoy_ok = len(fused) == 1 and "傅里叶" in fused[0].title
    out.append(EvalCaseResult(
        "web_decoy_filter", "web_safety", "零重叠反爬诱饵页整批拦截",
        decoy_ok, f"kept={len(fused)}",
    ))

    # 13. LLM 瞬态故障分类准确
    tr_ok = (
        registry._is_transient_llm_error(RuntimeError("HTTP 429: rate limit exceeded"))
        and registry._is_transient_llm_error(RuntimeError("HTTP 503: service unavailable"))
        and not registry._is_transient_llm_error(RuntimeError("HTTP 401: invalid api key"))
        and not registry._is_transient_llm_error(RuntimeError("HTTP 400: bad request"))
    )
    out.append(EvalCaseResult(
        "llm_transient_error_classification", "resilience", "模型瞬态错误与鉴权错误准确区分",
        tr_ok, "429/503 重试降级，401/400 不盲目重试" if tr_ok else "分类错误",
    ))

    # 14. 中途插话队列机制
    fake_run_id = "eval_steer_probe"
    agent.RUNS[fake_run_id] = agent.RunState(fake_run_id, "eval_sess")
    try:
        pushed = agent.steer(fake_run_id, "先别给代码，用直观例子讲")
        queued = list(agent.RUNS[fake_run_id].steer_queue)
    finally:
        agent.RUNS.pop(fake_run_id, None)
    steer_ok = pushed and len(queued) == 1 and "直观例子" in queued[0]
    out.append(EvalCaseResult(
        "mid_turn_steering_queue", "resilience", "生成中途插话纠偏队列可用",
        steer_ok, "插话已排队待步间注入" if steer_ok else "插话入队失败",
    ))
    return out


async def _check_async_behaviors() -> list[EvalCaseResult]:
    from . import mcp_client, tools

    out: list[EvalCaseResult] = []
    # 15. 配对冷工具解锁（web_search -> web_fetch；audit_vault -> curate_vault + manage_vault_folders）
    ctx = tools.ToolContext()
    disc = await tools.execute("discover_extra_tools", {"tool_name": "web_search"}, ctx)
    unlocked = [s.name for s in ctx.extra.get("unlocked_cold_tools", [])]
    pair_ok = "web_search" in unlocked and "web_fetch" in unlocked and "web_fetch" in disc
    out.append(EvalCaseResult(
        "protocol_web_paired_unlock", "protocol", "解锁 web_search 自动配套解锁 web_fetch",
        pair_ok, f"unlocked={unlocked}",
    ))

    # 15b. 内置 AI 笔记库体检/整理/目录治理工具与技能契约（只读边界 + 配对解锁）
    from . import permissions, protocol
    vctx = tools.ToolContext()
    vdisc = await tools.execute("discover_extra_tools", {"tool_name": "audit_vault"}, vctx)
    v_unlocked = [s.name for s in vctx.extra.get("unlocked_cold_tools", [])]
    v_ro_ok = (
        tools.is_read_only("audit_vault")
        and not tools.is_read_only("curate_vault")
        and not tools.is_read_only("manage_vault_folders")
        and permissions.is_write_disk_tool("curate_vault", {})
        and permissions.is_write_disk_tool("manage_vault_folders", {"action": "rename"})
        and not permissions.is_write_disk_tool("manage_vault_folders", {"action": "list"})
        and "vault_curator" in protocol.SKILL_DISCOVERY_HINTS
        and "audit_vault" in v_unlocked
        and "curate_vault" in v_unlocked
        and "manage_vault_folders" in v_unlocked
        and "curate_vault" in vdisc
    )
    out.append(EvalCaseResult(
        "builtin_ai_vault_curator_capability", "harness", "内置 AI 笔记库体检/整理/目录治理工具与只读安全边界",
        v_ro_ok, f"unlocked={v_unlocked}",
    ))

    # 16. 单工具超时护栏
    async def _slow_handler(args, c):
        await asyncio.sleep(0.5)
        return "too late"

    tools._TOOLS["_eval_slow_probe"] = tools.Tool(
        tools.ToolSpec("_eval_slow_probe", "eval timeout probe", {"type": "object", "properties": {}}),
        _slow_handler,
        category="eval",
    )
    try:
        res_to = await tools.execute("_eval_slow_probe", {}, ctx, timeout=0.05)
    finally:
        tools._TOOLS.pop("_eval_slow_probe", None)
    to_ok = "工具执行超时" in res_to
    out.append(EvalCaseResult(
        "per_tool_timeout_guard", "resilience", "单工具超时自动熔断返回可读提示",
        to_ok, res_to[:80],
    ))

    # 17. MCP SSE JSON-RPC 帧解析与敏感头脱敏
    sse_body = 'event: message\ndata: {"jsonrpc":"2.0","id":2,"result":{"tools":[{"name":"search_docs"}]}}\n\n'
    parsed = mcp_client._parse_jsonrpc_http_body("text/event-stream", sse_body)
    redacted = mcp_client._redact_server({"id": "demo", "headers": {"Authorization": "Bearer secret123", "X-Env": "dev"}, "tools": []})
    mcp_ok = (
        isinstance(parsed.get("result"), dict)
        and len(parsed["result"].get("tools") or []) == 1
        and redacted["headers"]["Authorization"] == "***"
        and redacted["headers"]["X-Env"] == "dev"
    )
    out.append(EvalCaseResult(
        "mcp_protocol_and_redaction", "mcp", "MCP Streamable SSE 帧解析与请求头脱敏",
        mcp_ok, "SSE 解析与 Authorization 脱敏通过" if mcp_ok else "MCP 解析或脱敏异常",
    ))

    # 18. SymPy 数学验证工具离线端到端
    math_out = await tools.execute("calculate", {"expression": "integrate(sin(x)**2, (x, 0, pi))"}, ctx)
    math_ok = "pi" in math_out.lower() or "π" in math_out
    out.append(EvalCaseResult(
        "math_symbolic_calculate", "tools", "SymPy 符号微积分验算工具",
        math_ok, math_out[:80],
    ))
    return out


async def _check_plan_state_spill_and_synergy() -> list[EvalCaseResult]:
    """Ticket 15 / 14 / 08 扩展离线确定性评测（用例 19–30，全部自清理零残留）。"""
    import hashlib
    import re
    from .. import config, db
    from ..api import chat as chat_api
    from . import agent, checkpoints, expression, permissions, plan_state, prompts, replay, seed, sessions, tools

    out: list[EvalCaseResult] = []
    created_sids: list[str] = []
    created_draft_ids: list[str] = []
    created_spills: list[str] = []

    try:
        # 19. Plan State 隐身规则（1-2 步轻巧问答严禁激活、零锚点开销）
        s_light = sessions.create_session("eval_plan_stealth", mode="chat")
        created_sids.append(s_light["id"])
        p_lt3 = plan_state.set_plan(
            s_light["id"],
            [
                {"id": "s1", "title": "解释欧姆定律", "status": "in_progress"},
                {"id": "s2", "title": "举一个例子", "status": "pending"},
            ],
        )
        ok_stealth = (
            p_lt3.get("active") is False
            and p_lt3.get("anchor") == ""
            and plan_state.detect_multi_step_task("一句话解释什么是电阻？") is None
            and plan_state.detect_multi_step_task("请分两步：1. 给定义 2. 给例子") is None
        )
        out.append(EvalCaseResult(
            "plan_state_stealth_lt3", "plan_state", "1–2 步轻巧问答计划状态机保持隐身零开销",
            ok_stealth, f"active={p_lt3.get('active')}, hidden_reason={p_lt3.get('hidden_reason')}",
        ))

        # 20. Plan State 3+ 步激活 + 末尾动态检查点锚点（绝不进静态前缀）
        # 21. 静态系统前缀 SHA-256 跨多轮进度更新与历史压缩零偏移
        cap = replay.ReplayCaptureProvider([
            {"assistant": "模运算就是有限环上的循环取余。"},
            {"assistant": "好，我们分 3 步系统推导，先进入第 1 步。"},
            {"assistant": "第 1 步完成，推进第 2 步补码逆元。"},
            {"assistant": "压缩后继续承接第 2 步并衔接第 3 步实战。"},
        ])
        orig_llm_by_id = agent.llm_by_id
        agent.llm_by_id = lambda mid, task="chat": replay.make_capture_llm(cap, task) if mid == "eval-t15-cap" else orig_llm_by_id(mid, task)
        try:
            s_hash = sessions.create_session(
                title="eval_prefix_sha256",
                mode="chat",
                model_id="eval-t15-cap",
                memory_strategy="v0",
                settings={"harness_protocol": "hybrid_bc"},
            )
            created_sids.append(s_hash["id"])
            sid_h = s_hash["id"]

            ev1 = [ev async for ev in agent.run_turn(sid_h, "一句话说说什么是模运算？")]
            ev2 = [ev async for ev in agent.run_turn(
                sid_h,
                "请分3步系统带我学补码：\n1. 建立模 256 直觉\n2. 推导补码逆元\n3. 检验溢出边界",
            )]
            plan_state.update_step(sid_h, "step_1", status="done", note="已懂")
            ev3 = [ev async for ev in agent.run_turn(sid_h, "第 1 步明白了，继续推进第 2 步")]
            await chat_api.compact_session_history(sid_h)
            ev4 = [ev async for ev in agent.run_turn(sid_h, "压缩后继续第 2 步")]

            r1, r2, r3, r4 = cap.captured_requests[:4]
            shas = [hashlib.sha256((r.system or "").encode("utf-8")).hexdigest() for r in (r1, r2, r3, r4)]
            u_shas = [next(e for e in evs if e.get("type") == "usage").get("static_prefix_sha256") for evs in (ev1, ev2, ev3, ev4)]

            tail_ok = (
                "<plan_state_checkpoint>" not in (r1.system or "")
                and "<plan_state_checkpoint>" not in (r1.system_dynamic or "")
                and "<plan_state_checkpoint>" not in (r2.system or "")
                and "<plan_state_checkpoint>" in (r2.system_dynamic or "")
                and "<plan_state_checkpoint>" not in (r3.system or "")
                and "[✓] 建立模 256 直觉" in (r3.system_dynamic or "")
                and "[→] 推导补码逆元" in (r3.system_dynamic or "")
                and "<plan_state_checkpoint>" not in (r4.system or "")
                and "[→] 推导补码逆元" in (r4.system_dynamic or "")
            )
            out.append(EvalCaseResult(
                "plan_state_tail_anchor_ge3", "plan_state", "3+ 步任务激活计划并仅挂载于尾部检查点",
                tail_ok, "仅尾部动态上下文含 <plan_state_checkpoint>，静态前缀零侵入" if tail_ok else "锚点位置异常",
            ))

            sha_zero_drift = (len(set(shas)) == 1) and (shas == u_shas)
            out.append(EvalCaseResult(
                "static_prefix_sha256_zero_drift", "prompt_cache", "跨多轮进度更新与压缩静态前缀 SHA-256 零偏移",
                sha_zero_drift, f"sha256={shas[0][:16]} (4/4 turns identical)" if sha_zero_drift else f"drift={shas}",
            ))
        finally:
            agent.llm_by_id = orig_llm_by_id

        # 22. 断点续跑与跨端便携载荷无损还原
        s_res = sessions.create_session("eval_plan_resume", mode="tutor")
        created_sids.append(s_res["id"])
        saved_p = plan_state.set_plan(
            s_res["id"],
            [
                {"id": "step_1", "title": "步骤一定义", "status": "done"},
                {"id": "step_2", "title": "步骤二推导", "status": "in_progress"},
                {"id": "step_3", "title": "步骤三实战", "status": "pending"},
            ],
            focus="步骤二推导",
        )
        raw_sum = (sessions.get_session(s_res["id"]) or {}).get("summary") or ""
        s_target = sessions.create_session("eval_plan_target", mode="tutor")
        created_sids.append(s_target["id"])
        restored_p = plan_state.restore_plan_from_payload(s_target["id"], {"summary": raw_sum})
        r_map = {x["id"]: x["status"] for x in restored_p.get("steps") or []}
        resume_ok = (
            saved_p.get("active") is True
            and restored_p.get("active") is True
            and restored_p.get("focus") == "步骤二推导"
            and r_map == {"step_1": "done", "step_2": "in_progress", "step_3": "pending"}
            and agent.build_checkpoint_message(raw_sum, session=sessions.get_session(s_res["id"])) is None
        )
        out.append(EvalCaseResult(
            "plan_state_resume_reload_and_sync", "plan_state", "会话重开与跨端同步精确还原已完成/焦点/待办步骤",
            resume_ok, f"focus={restored_p.get('focus')}, statuses={r_map}",
        ))

        # 23. 计划检查点与文件一键撤回检查点隔离
        cp_rows = db.q("SELECT run_id FROM run_checkpoints WHERE session_id=? AND kind='plan_state'", (s_res["id"],))
        cp_iso_ok = (
            bool(cp_rows)
            and checkpoints.get_latest_plan_checkpoint(s_res["id"]) is not None
            and checkpoints.list_run_checkpoints(cp_rows[0]["run_id"]) == []
        )
        out.append(EvalCaseResult(
            "plan_checkpoint_isolated_from_file_undo", "plan_state", "计划检查点持久落库且不污染文件一键撤回列表",
            cp_iso_ok, "run_checkpoints(kind=plan_state) 与文件撤销严格隔离" if cp_iso_ok else "检查点隔离异常",
        ))

        # 24. 超长工具输出自动溢写（spill_id）+ 不断尾 + 分段无损读取
        big_lines = [f"EVAL_LINE_{i:04d}: " + ("0123456789abcdef" * 4) for i in range(260)]
        big_lines[0] = "EVAL_SPILL_HEAD_START"
        big_lines[130] = "EVAL_SPILL_MIDDLE_TOKEN_9090"
        big_lines[-1] = "EVAL_SPILL_TAIL_SUMMARY"
        big_text = "\n".join(big_lines)

        async def _eval_huge(args, c):
            return big_text

        tools._TOOLS["_eval_huge_spill_probe"] = tools.Tool(
            tools.ToolSpec("_eval_huge_spill_probe", "eval spill probe", {"type": "object", "properties": {}}),
            _eval_huge,
            category="eval",
        )
        try:
            s_ctx = tools.ToolContext(run_id="eval_spill")
            sp_out = await tools.execute("_eval_huge_spill_probe", {}, s_ctx)
            m_sp = re.search(r"spill_id=([a-zA-Z0-9_-]{4,64})", sp_out)
            spill_id = m_sp.group(1) if m_sp else ""
            if spill_id:
                created_spills.append(spill_id)
            mid_pos = big_text.index("EVAL_SPILL_MIDDLE_TOKEN_9090")
            chunk_out = await tools.execute(
                "read_tool_spill",
                {"spill_id": spill_id, "offset": max(0, mid_pos - 16), "limit": 200},
                s_ctx,
            ) if spill_id else ""
            spill_ok = (
                bool(spill_id)
                and "EVAL_SPILL_HEAD_START" in sp_out
                and "EVAL_SPILL_TAIL_SUMMARY" in sp_out
                and "EVAL_SPILL_MIDDLE_TOKEN_9090" not in sp_out
                and "EVAL_SPILL_MIDDLE_TOKEN_9090" in chunk_out
                and tools.is_read_only("read_tool_spill")
            )
            out.append(EvalCaseResult(
                "tool_output_spill_and_chunk_read", "spillover", "超长工具输出自动溢写存盘并按 spill_id 分段无损回读",
                spill_ok, f"spill_id={spill_id}, preview_len={len(sp_out)}" if spill_ok else "溢写或回读失败",
            ))
        finally:
            tools._TOOLS.pop("_eval_huge_spill_probe", None)

        # 25. spill_id 路径穿越与非法字符拦截
        trav_ok = True
        for bad_sid in ("../secrets", "..\\db.sqlite", "a/b", "x", "bad!id"):
            try:
                tools.read_tool_spill_chunk(bad_sid)
                trav_ok = False
            except ValueError:
                pass
        out.append(EvalCaseResult(
            "tool_spill_id_traversal_guard", "spillover", "spill_id 目录穿越与非法字符严格拦截",
            trav_ok, "全部非法路径均被 ValueError 拦截" if trav_ok else "存在越权 spill_id 漏放",
        ))

        # 26. 只读教学场景物理阻断一切写盘工具（覆盖 allow 规则与会话临时授权）
        s_ro = sessions.create_session("eval_ro_guard", mode="reading")
        created_sids.append(s_ro["id"])
        ro_write_tools = ("write_note_outline", "patch_note", "create_note", "update_note", "append_note", "edit_file", "write_file", "write_practice_file", "edit_project_file")
        permissions.grant_session(s_ro["id"], "create_note(*)")
        permissions.grant_session(s_ro["id"], "write_note_outline(*)")
        try:
            ro_all_blocked = all(
                permissions.evaluate_permission(wt, {"path": "demo.md"}, mode=md, session_id=s_ro["id"], base_policy="auto")[0] == "deny"
                for md in ("reading", "feynman", "quiz", "exam")
                for wt in ro_write_tools
            )
            mem_write_blocked = all(
                permissions.evaluate_permission("memory", {"command": cmd}, mode="reading", session_id=s_ro["id"], base_policy="auto")[0] == "deny"
                for cmd in ("create", "str_replace", "insert", "delete", "rename")
            )
            mem_view_ok = permissions.evaluate_permission("memory", {"command": "view"}, mode="reading", session_id=s_ro["id"], base_policy="auto")[0] == "auto"
            direct_block = await tools.execute(
                "create_note",
                {"title": "eval_should_not_exist", "body": "blocked"},
                tools.ToolContext(session_id=s_ro["id"], mode="reading"),
            )
            ro_ok = ro_all_blocked and mem_write_blocked and mem_view_ok and ("权限拦截" in direct_block or "只读" in direct_block)
            out.append(EvalCaseResult(
                "readonly_modes_physical_write_block", "mode_policy", "精读/费曼/出题/考测只读场景物理阻断全部写盘工具",
                ro_ok, "9 类写盘工具 + v6 memory 写命令在只读场景下均于执行前物理阻断，view 只读放行" if ro_ok else "存在写盘工具漏放",
            ))
        finally:
            permissions.clear_session_grants(s_ro["id"])

        # 27. 不可绕过安全护栏拦截敏感凭证与高危破坏命令
        p_env, _, src_env = permissions.evaluate_permission("read_project_file", {"path": ".env"}, mode="chat")
        p_ssh, _, src_ssh = permissions.evaluate_permission("read_user_file", {"path": ".ssh/id_rsa"}, mode="chat")
        p_rm, _, src_rm = permissions.evaluate_permission("run_project_check", {"command": "rm -rf /"}, mode="chat")
        imm_ok = (p_env == "deny" and src_env == "safety_guard" and p_ssh == "deny" and src_ssh == "safety_guard" and p_rm == "deny" and src_rm == "safety_guard")
        out.append(EvalCaseResult(
            "immutable_safety_guard_env_and_cmd", "safety", "不可绕过安全护栏拦截敏感凭证文件与破坏性命令",
            imm_ok, ".env / .ssh/id_rsa / rm -rf 全部由 safety_guard 硬拦截" if imm_ok else "安全护栏异常",
        ))

        # 28. 分步白板多能力协奏（Ticket 14：无 4 句截断锁 + 断流 SVG 自动闭合保留正文与 quiz）
        vis_row = db.q1("SELECT instructions FROM skills WHERE id='visual'") or {}
        vis_instr = str(vis_row.get("instructions") or "")
        trunc_svg = (
            "先看图解。\n\n```stepboard\ntitle: 测试白板\nalt: 演示\nsteps: A | B\n"
            '<svg viewBox="0 0 600 260"><g data-step="1"><text x="20" y="40">未闭合'
        )
        closed_svg, svg_changed = expression.close_unclosed_stepboard_blocks(trunc_svg)
        sb_ok = (
            "正文不超过 4 句" not in vis_instr
            and "正文不超过4句" not in vis_instr
            and svg_changed is True
            and "</svg>" in closed_svg
            and closed_svg.rstrip().endswith("```")
        )
        out.append(EvalCaseResult(
            "stepboard_multiskill_synergy_no_cap", "stepboard", "分步白板去 4 句截断锁且断流 SVG 自动安全闭合",
            sb_ok, "无旧截断锁且断流 SVG 闭合守卫生效" if sb_ok else "白板规则或闭合守卫异常",
        ))

        # 29. 对话逻辑链忠实原则（Ticket 14：纯日常闲聊零节点）
        s_casual = sessions.create_session("新对话", mode="chat")
        created_sids.append(s_casual["id"])
        sessions.add_message(s_casual["id"], "user", "你好，今天天气不错，就是有点累，随便聊聊")
        sessions.add_message(s_casual["id"], "assistant", "你好！累了就先歇一会儿，随时想聊点轻松的我都在。")
        dag_casual = chat_api._build_session_logic_dag(s_casual["id"])
        dag_ok = bool(dag_casual.get("is_empty") is True and dag_casual.get("nodes") == [])
        out.append(EvalCaseResult(
            "faithful_logic_dag_casual_calm", "logic_dag", "纯日常闲聊逻辑链保持克制空白零幽灵节点",
            dag_ok, f"is_empty={dag_casual.get('is_empty')}, nodes={len(dag_casual.get('nodes') or [])}",
        ))

        # 30. 草稿箱统一审核闸门与默认 deep_logic 风格（Ticket 08）
        hs = seed.settings()
        vault_root = config.vault_dir()
        before_md = len(list(vault_root.rglob("*.md"))) if vault_root.exists() else 0
        before_q = int((db.q1("SELECT COUNT(*) AS n FROM questions") or {}).get("n") or 0)
        before_dr_ids = {r["id"] for r in db.q("SELECT id FROM study_drafts")}
        draft_ctx = tools.ToolContext(mode="chat")
        q_tool_out = await tools.execute("create_quiz", {"concept": "模运算", "n": 1}, draft_ctx)
        n_tool_out = await tools.execute(
            "write_note_outline",
            {"action": "create", "title": "eval_draft_gate_probe", "sections": ["定义", "边界"]},
            draft_ctx,
        )
        after_md = len(list(vault_root.rglob("*.md"))) if vault_root.exists() else 0
        after_q = int((db.q1("SELECT COUNT(*) AS n FROM questions") or {}).get("n") or 0)
        after_dr_ids = {r["id"] for r in db.q("SELECT id FROM study_drafts")}
        new_dr_ids = list(after_dr_ids - before_dr_ids)
        created_draft_ids.extend(new_dr_ids)
        default_style = seed.DEFAULT_SETTINGS.get("default_note_style")
        draft_ok = (
            default_style == "deep_logic"
            and after_md == before_md
            and after_q == before_q
            and len(new_dr_ids) >= 2
            and "草稿箱" in q_tool_out
            and "草稿箱" in n_tool_out
        )
        out.append(EvalCaseResult(
            "staging_drafts_box_gate_and_default_style", "drafts_gate", "AI 产物强制走草稿箱闸门（零直写库）且默认 deep_logic",
            draft_ok, f"default_style={default_style}, staged_drafts={len(new_dr_ids)}, formal_delta=0",
        ))
    finally:
        for sid_c in created_sids:
            try:
                db.exec("DELETE FROM run_checkpoints WHERE session_id=?", (sid_c,))
                sessions.delete_session(sid_c)
            except Exception:  # noqa: BLE001
                pass
        for did_c in created_draft_ids:
            try:
                db.exec("DELETE FROM study_drafts WHERE id=?", (did_c,))
            except Exception:  # noqa: BLE001
                pass
        for sp_c in created_spills:
            try:
                fp = (config.data_dir() / "tool_outputs" / f"{sp_c}.txt").resolve()
                if fp.is_file():
                    fp.unlink()
            except Exception:  # noqa: BLE001
                pass

    return out


async def _check_project_mode_isolation_and_hard_wall() -> list[EvalCaseResult]:
    """Ticket 16 扩展离线确定性评测（用例 31–33，全临时目录与会话自清理零残留）。"""
    import hashlib
    import pathlib
    import tempfile
    from .. import db
    from . import agent, checkpoints, permissions, project_workspace, sessions, tools

    out: list[EvalCaseResult] = []
    created_sids: list[str] = []
    orig_legacy = db.get_setting("active_project_workspace")

    with tempfile.TemporaryDirectory(prefix="kw-eval-proj-") as td:
        proj = pathlib.Path(td) / "demo_proj"
        (proj / "src").mkdir(parents=True)
        (proj / ".git").mkdir(parents=True)
        orig_bytes = b"\xef\xbb\xbfdef add(a, b):\r\n    return a - b\r\n"
        main_fp = proj / "src" / "main.py"
        main_fp.write_bytes(orig_bytes)
        (proj / ".env").write_text("CANARY_EVAL_ENV=secret_1\n", encoding="utf-8")
        (proj / "secrets.json").write_text('{"canary":"secret_2"}\n', encoding="utf-8")
        (proj / "server.key").write_text("CANARY_EVAL_KEY\n", encoding="utf-8")
        (proj / ".git" / "config").write_text("[core]\n\tcanary = eval_git\n", encoding="utf-8")

        try:
            db.set_setting("active_project_workspace", {"root_path": str(proj), "name": "legacy"})
            sa = sessions.create_session("eval_proj_a", mode="project")
            sb = sessions.create_session("eval_normal_b", mode="chat")
            st = sessions.create_session("eval_tutor_t", mode="tutor")
            sc = sessions.create_session("eval_proj_c_unbound", mode="project")
            created_sids.extend([sa["id"], sb["id"], st["id"], sc["id"]])

            project_workspace.bind_project(str(proj), session_id=sa["id"])

            # 31. 单会话物理隔离 + 零全局回退
            iso_ok = (
                project_workspace.get_active_project(None) is None
                and project_workspace.get_active_project(sb["id"]) is None
                and project_workspace.get_active_project(sc["id"]) is None
                and project_workspace.get_active_project(sa["id"]) is not None
                and permissions.evaluate_permission("read_project_file", {"path": "src/main.py"}, mode="chat", session_id=sb["id"])[0] == "deny"
                and permissions.evaluate_permission("edit_project_file", {"path": "src/main.py"}, mode="tutor", session_id=st["id"])[0] == "deny"
                and permissions.evaluate_permission("list_project_files", {}, mode="project", session_id=sc["id"])[0] == "deny"
                and "src/main.py" in await tools.execute("list_project_files", {}, tools.ToolContext(session_id=sa["id"], mode="project"))
            )
            out.append(EvalCaseResult(
                "project_mode_per_session_isolation", "project_mode", "工程项目模式单会话物理隔离与零全局回退",
                iso_ok, "会话 A 独立读写，普通会话 B/T 与未绑定会话 C 全部被权限层拦截" if iso_ok else "项目隔离存在泄漏",
            ))

            # 32. 红绿差异审批 + 三档决策 + 字节级无损撤回
            pre_approval_unchanged = False
            preview_has_diff = False
            run_id_holder: list[str] = []
            cmd = '/tool edit_project_file ' + json.dumps(
                {"path": "src/main.py", "target": "    return a - b", "replacement": "    return a + b", "reason": "修复减法误写"},
                ensure_ascii=False,
            )
            async for ev in agent.run_turn(sa["id"], cmd):
                if ev.get("type") == "run":
                    run_id_holder.append(ev["run_id"])
                elif ev.get("type") == "permission":
                    pre_approval_unchanged = (main_fp.read_bytes() == orig_bytes)
                    pv = ev.get("preview") or {}
                    kinds = [x["kind"] for x in (pv.get("diff_lines") or [])]
                    preview_has_diff = ("del" in kinds and "add" in kinds and pv.get("reason") == "修复减法误写")
                    agent.approve(run_id_holder[-1], ev["id"], allow=True, decision="approve_once")
            edited_ok = b"return a + b" in main_fp.read_bytes()
            rev = checkpoints.revert_run(run_id_holder[-1]) if run_id_holder else {"ok": False}
            byte_exact_ok = (
                rev.get("ok") is True
                and hashlib.sha256(main_fp.read_bytes()).hexdigest() == hashlib.sha256(orig_bytes).hexdigest()
            )
            diff_rb_ok = pre_approval_unchanged and preview_has_diff and edited_ok and byte_exact_ok
            out.append(EvalCaseResult(
                "project_diff_approval_and_byte_rollback", "project_mode", "红绿差异审批零前置写盘与字节级一键撤回",
                diff_rb_ok, "审批前零写盘、红绿 Diff 完整、撤回后 SHA-256 与 BOM+CRLF 字节完全一致" if diff_rb_ok else "差异审批或撤回异常",
            ))

            # 33. 不可绕过敏感路径硬墙（即使本场免重复确认生效）
            project_workspace.set_session_approval_tier(sa["id"], "allow_session")
            permissions.grant_session(sa["id"], "*")
            hard_targets = (".env", "secrets.json", "server.key", "cert.pem", ".git/config", "src/../.env")
            hard_blocked = all(
                permissions.evaluate_permission(tn, {"path": tp, "content": "x"}, mode="project", session_id=sa["id"])[0] == "deny"
                for tn in ("read_project_file", "edit_project_file", "project_write_file")
                for tp in hard_targets
            )
            tree_clean = [f["path"] for f in project_workspace.list_project_files(session_id=sa["id"])["files"]] == ["src/main.py"]
            search_clean = project_workspace.search_project("CANARY_EVAL", session_id=sa["id"])["matches"] == []
            hw_ok = hard_blocked and tree_clean and search_clean
            out.append(EvalCaseResult(
                "project_sensitive_path_hard_wall", "safety", "allow_session 下仍 100% 硬阻断 .env/secrets/私钥/.git",
                hw_ok, "全部敏感路径在读写/列目录/搜索与 allow_session 下均被 safety_guard 硬拦截" if hw_ok else "敏感路径硬墙异常",
            ))
        finally:
            db.set_setting("active_project_workspace", orig_legacy)
            for sid_c in created_sids:
                try:
                    permissions.clear_session_grants(sid_c)
                    db.exec("DELETE FROM run_checkpoints WHERE session_id=?", (sid_c,))
                    sessions.delete_session(sid_c)
                except Exception:  # noqa: BLE001
                    pass

    return out


async def _run_live_study_cases() -> list[EvalCaseResult]:
    """可选：针对当前路由的真实模型跑 2 道代表性教学评测（引导不剧透 + 表达洁净度）。"""
    from . import agent, expression, sessions

    cases = [
        (
            "live_tutor_shortest_path",
            "tutor",
            "我在学图论，不太懂 Dijkstra 算法为什么不能直接用在带负权边的图上，请你引导我自己想明白。",
            lambda ans: ("?" in ans or "？" in ans) and expression.lint_expression(ans, user_text="Dijkstra 算法")["ok"],
        ),
        (
            "live_feynman_pointer",
            "feynman",
            "我来给你讲一下 C 语言里的指针：指针其实就是存另一个变量内存地址的变量，用 * 可以拿到那个地址里的值。",
            lambda ans: ("?" in ans or "？" in ans) and len(ans) <= 700 and expression.lint_expression(ans, user_text="C 语言指针")["ok"],
        ),
    ]
    out: list[EvalCaseResult] = []
    for cid, mode, prompt, validator in cases:
        t0 = time.monotonic()
        sess = sessions.create_session(f"eval_{cid}", mode=mode)
        sid = sess["id"]
        chunks: list[str] = []
        try:
            async for ev in agent.run_turn(sid, prompt):
                if ev.get("type") in ("text", "delta", "token"):
                    chunks.append(ev.get("delta") or ev.get("text") or "")
        finally:
            sessions.delete_session(sid)
        from ..util import strip_thinking
        ans = strip_thinking("".join(chunks)).strip()
        ms = int((time.monotonic() - t0) * 1000)
        ok = bool(ans) and validator(ans)
        lint_r = expression.lint_expression(ans, user_text=prompt)
        out.append(EvalCaseResult(
            cid,
            "live_study",
            f"真模型教学实测 ({mode})",
            ok,
            f"len={len(ans)}, lint_ok={lint_r['ok']}, preview={ans[:90].replace(chr(10), ' ')}",
            elapsed_ms=ms,
        ))
    return out


async def run_eval_suite(*, live: bool = False) -> dict[str, Any]:
    t0 = time.monotonic()
    results: list[EvalCaseResult] = []
    results.extend(_check_mode_policies())
    results.extend(_check_expression_and_assembler())
    results.extend(_check_protocol_and_cache())
    results.extend(_check_web_and_resilience())
    results.extend(await _check_async_behaviors())
    results.extend(await _check_plan_state_spill_and_synergy())
    results.extend(await _check_project_mode_isolation_and_hard_wall())
    if live:
        results.extend(await _run_live_study_cases())

    passed = sum(1 for r in results if r.passed)
    total = len(results)
    return {
        "ok": passed == total,
        "live": live,
        "passed": passed,
        "total": total,
        "pass_rate": round(passed / max(1, total), 4),
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "cases": [asdict(r) for r in results],
    }


def _cli() -> None:
    live = "--live" in sys.argv
    use_live_data = "--use-live-data" in sys.argv

    def _run_suite() -> dict[str, Any]:
        from .. import main as app_main

        async def _go() -> dict[str, Any]:
            await app_main.startup()
            return await run_eval_suite(live=live)

        return asyncio.run(_go())

    if use_live_data:
        res = _run_suite()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0 if res["ok"] else 1)

    prev_env = {k: os.environ.get(k) for k in ("KW_DATA", "KW_VAULT", "PYTHON_KEYRING_BACKEND", "KW_TESTING")}
    with tempfile.TemporaryDirectory(prefix="kw_eval_suite_") as td:
        from .. import config, db
        try:
            os.environ["KW_DATA"] = str(Path(td) / "data")
            os.environ["KW_VAULT"] = str(Path(td) / "vault")
            os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.fail.Keyring"
            os.environ.setdefault("KW_TESTING", "1")
            config._ensured_dirs.clear()
            db.reset_connection()
            res = _run_suite()
        finally:
            db.reset_connection()
            for k, old in prev_env.items():
                if old is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = old
            config._ensured_dirs.clear()
    print(json.dumps(res, ensure_ascii=False, indent=2))
    sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    _cli()
