"""验证知络 E0 表达规则、Agent 预设、hybrid_bc 工具/技能边界与 E2 最短路径引导自测。"""
from __future__ import annotations

import json

from app.harness import expression, prompts, protocol, seed


def test_expression_sanitizer_cleans_slop_and_preserves_math_and_audit_course():
    dirty = (
        "/moc\n"
        "### [核心结论]\n"
        "【安全审计】请排查风险项 R1/R2，通过红队演练和门禁驳回赋能算法学习，降低心智负担，细化颗粒度形成认知闭环。\n"
        "***\n"
        "松弛条件为 $dist[v] > dist[u] + w(u, v)$ ··· ➤➤\n"
        "```python\n"
        "# keep code untouched: audit_log = '安全审计'\n"
        "dist[v] = dist[u] + w\n"
        "```"
    )
    lint_before = expression.lint_expression(dirty, user_text="讲讲图的最短路径")
    assert not lint_before["ok"]
    assert "audit_jargon" in lint_before["categories"]
    assert "ticket_jargon" in lint_before["categories"]
    assert "slop_buzzword" in lint_before["categories"]
    assert "symbol_noise" in lint_before["categories"]

    cleaned, cats = expression.sanitize_learner_text(dirty, user_text="讲讲图的最短路径")
    assert cats
    assert "安全审计" not in cleaned.split("```python")[0]
    assert "门禁驳回" not in cleaned
    assert "风险项 R1" not in cleaned
    assert "易错点 1、2" in cleaned
    assert "红队演练" not in cleaned
    assert "心智负担" not in cleaned
    assert "赋能" not in cleaned
    assert "/moc" not in cleaned
    assert "···" not in cleaned
    assert "➤" not in cleaned
    # 数学公式与代码块必须原样保留
    assert "$dist[v] > dist[u] + w(u, v)$" in cleaned
    assert "audit_log = '安全审计'" in cleaned

    lint_after = expression.lint_expression(cleaned, user_text="讲讲图的最短路径")
    assert lint_after["ok"], f"Still found issues: {lint_after}"

    # 学科语境白名单：用户明确学审计课时不误伤“审计”
    audit_lesson = "注册会计师在财务报表审计中执行实质性程序，用于核查认定层次错报。"
    kept, _ = expression.sanitize_learner_text(audit_lesson, user_text="帮我讲注册会计师审计课的实质性程序")
    assert "财务报表审计" in kept
    assert expression.lint_expression(audit_lesson, user_text="帮我讲注册会计师审计课的实质性程序")["ok"]

    # 行内装饰【】、细化颗粒度、核心闭环、裸 HTML、行内成串 *** 均能清洗，且不影响数学公式
    extra_dirty = "这里注意【边界条件】，不要再做核心闭环和细化颗粒度<br><font color='red'>***重点***</font>：$O(V+E)$"
    extra_clean, extra_cats = expression.sanitize_learner_text(extra_dirty, user_text="讲讲图的最短路径")
    assert "【" not in extra_clean and "】" not in extra_clean
    assert "核心闭环" not in extra_clean
    assert "细化颗粒度" not in extra_clean
    assert "<br>" not in extra_clean and "<font" not in extra_clean
    assert "***" not in extra_clean
    assert "$O(V+E)$" in extra_clean
    assert expression.lint_expression(extra_clean, user_text="讲讲图的最短路径")["ok"]


def test_hybrid_bc_tool_surface_and_skills_no_false_visual(client):
    # 核心工具面必须 < 12，且默认协议保持 hybrid_bc
    cur = client.get("/api/harness/protocols").json()
    assert cur["current"] == "hybrid_bc"

    specs = protocol.build_protocol_tool_specs("hybrid_bc", mode="tutor")
    assert len(specs) < 12
    assert len(specs) == 10
    for sp in specs:
        assert sp.parameters.get("additionalProperties") is False

    # 技能目录包含引导教学 / 出题核对 / 总结入库梳理
    sk_ids = {s["id"] for s in protocol.list_all_enabled_skills()}
    assert {"socratic", "quiz_check", "summary_outline", "math", "visual", "code"}.issubset(sk_ids)

    # E2 关键回归：「图的最短路径」绝不误触发 visual（画图）技能
    m = client.post("/api/harness/skills/match", json={"text": "我要学图的最短路径，先别给答案，用提问带我。"}).json()
    matched_ids = {s["id"] for s in m["matched"]}
    assert "socratic" in matched_ids
    assert "visual" not in matched_ids


def test_agent_presets_and_shortest_path_socratic_self_test(client):
    # 1. 验证五大预设均挂载 L0 表达约束且系统提示精炼
    hs = seed.settings()
    for mode in ("tutor", "quiz", "feynman", "reading", "chat"):
        static = prompts.build_static(prompts.get_persona("tutor"), mode, hs, [], protocol_mode="hybrid_bc")
        assert "表达语言与版面约束" in static
        assert "审计" in static  # 反向禁词规则存在

    # 2. E2 端到端跑一遍「最短路径引导题」
    sess = client.post("/api/chat/sessions", json={
        "title": "图的最短路径引导",
        "mode": "tutor",
        "persona_id": "tutor",
        "memory_strategy": "v0",
    }).json()
    prompt_q = "我要学图的最短路径，先别给答案，用提问带我。"
    chunks = []
    with client.stream("POST", f"/api/chat/sessions/{sess['id']}/send", json={"content": prompt_q}) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("data: "):
                ev = json.loads(line[6:])
                if ev.get("type") == "text":
                    chunks.append(ev.get("delta", ""))
    reply = "".join(chunks).strip()
    assert reply, "应有正常中文引导回复"
    lint = expression.lint_expression(reply, user_text=prompt_q)
    assert lint["ok"], f"最短路径引导回复触发表达违规: {lint}"
    assert "？" in reply or "?" in reply, "引导式教学应先提问而不是直接给完答案"
    assert "审计" not in reply and "风险项" not in reply and "赋能" not in reply
