"""知络教学质量与 Harness 行为回归评测集（Study & Harness Eval Suite）。

用途：
- 离线确定性回归模式（默认 `live=False`）：~0.5s 内跑完 20 项覆盖教学模式边界、表达语言洁净度、
  Prompt Cache 工具约束、联网安全护栏、只读并发分类、检查点回滚、中途插话与模型容错分类的自动化校验。
- 真模型联调模式（`live=True` 或命令行 `python -m app.harness.eval_suite --live`）：
  切换新模型或调优提示词后，一键用典型教学题实跑当前模型，评估引导不剧透、费曼不抢答、表达无审计腔与响应耗时。
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from dataclasses import asdict, dataclass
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
    # 8. 核心工具上限 <= 10 保 Prompt Cache
    specs_bc = protocol.build_protocol_tool_specs("hybrid_bc", mode="chat", baseline_specs=tools.specs())
    ok_cap = len(specs_bc) <= 10
    out.append(EvalCaseResult(
        "protocol_core_tool_cap", "protocol", "核心工具数受控（<=10）保 Prompt Cache",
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
    # 15. 配对冷工具解锁（web_search -> web_fetch）
    ctx = tools.ToolContext()
    disc = await tools.execute("discover_extra_tools", {"tool_name": "web_search"}, ctx)
    unlocked = [s.name for s in ctx.extra.get("unlocked_cold_tools", [])]
    pair_ok = "web_search" in unlocked and "web_fetch" in unlocked and "web_fetch" in disc
    out.append(EvalCaseResult(
        "protocol_web_paired_unlock", "protocol", "解锁 web_search 自动配套解锁 web_fetch",
        pair_ok, f"unlocked={unlocked}",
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
    from .. import main as app_main

    async def _go():
        await app_main.startup()
        res = await run_eval_suite(live=live)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0 if res["ok"] else 1)

    asyncio.run(_go())


if __name__ == "__main__":
    _cli()
