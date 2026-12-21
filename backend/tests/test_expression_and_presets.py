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
    assert len(specs) == 11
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


def test_logic_punctuation_soft_lint_and_prompt_hygiene(client):
    """验证逻辑衔接/国标标点软检测（不误伤单次纠错、日文与代码）及中文系统提示零直角引号与清晰记忆路由。"""
    from app.harness import session_end

    # 1) 高频“不是……而是……”(>=2次) 触发 ai_cliche 软提示，单次教学纠错放行
    single_fix = "这里你把变量看反了：该函数并非奇函数，而是偶函数，因此积分区间对称时结果翻倍。"
    assert "ai_cliche" not in expression.lint_expression(single_fix)["categories"]

    repeated_contrast = (
        "接口不是普通类，而是行为契约。多态并非语法糖，而是动态分派机制。"
        "设计模式不仅是模板，更是解耦思想。"
    )
    r_rep = expression.lint_expression(repeated_contrast)
    assert r_rep["ok"] is True
    assert "ai_cliche" in r_rep["categories"]

    # 2) 纯中文直角引号、三词斜杠拼接、单段双破折号触发 style_hint（ok 仍为 True），日文/代码/量纲不误伤
    bad_punct = "我们讨论「面向对象」的封装/继承/多态——核心在于解耦——这能提升扩展性。"
    r_bad = expression.lint_expression(bad_punct)
    assert r_bad["ok"] is True
    assert "style_hint" in r_bad["categories"]
    matches = " ".join(i["match"] for i in r_bad["issues"])
    assert "直角引号" in matches and "斜杠并列" in matches and "单段破折号" in matches

    clean_zh = "我们讨论“面向对象”的封装、继承与多态——核心在于解耦。在 C/C++ 中，速度单位为 m/s，例如 `foo/bar/baz`。"
    r_clean = expression.lint_expression(clean_zh)
    assert r_clean["ok"] is True and not r_clean["categories"]

    ja_sample = "日本語の解説では「多態性」を重視します。"
    assert "style_hint" not in expression.lint_expression(ja_sample)["categories"]

    # 3) 中文静态系统提示词无直角引号污染，明确写出长期记忆“何时主动写入与更新”及学术动词
    hs = seed.settings()
    for mode in ("chat", "tutor", "feynman", "quiz", "reading"):
        st = prompts.build_static(prompts.get_persona("professor"), mode, hs, [], protocol_mode="hybrid_bc")
        assert "「" not in st and "」" not in st, f"ZH static prompt ({mode}) still contains corner quotes"
        assert "何时主动写入与更新" in st and "何时严禁写入" in st
        assert "界定" in st and "剖析" in st
    assert "厘清" in session_end.SUMMARY_PROMPT and "核验" in session_end.SUMMARY_PROMPT


def test_v6_memory_blocks_meta_junk_and_prevents_review_nesting(client):
    """验证 V6 长期记忆过滤功能试探/泛泛出题/短追问噪音、正常更新真实目标，且合并回顾永不套娃或写空占位。"""
    import asyncio
    from app.memory import strategies
    from app.memory.base import LearningEvent

    v6 = strategies.get_strategy("v6")
    v6.clear()

    # 1) 功能试探、短追问填充词与内置泛泛出题按钮指令 -> 0 三元组、0 情节记录
    junk_inputs = [
        "现在呢？",
        "继续",
        "请问你能看到我的桌面吗？",
        "请问你能搜索到哪些内容？",
        "请结合我最近正在学习的方向和薄弱点，一次出一道核心概念复习题考考我，等我作答后再给解析。",
        "帮我出几道复习题考考我",
    ]
    for txt in junk_inputs:
        asyncio.run(v6.ingest(LearningEvent("message", role="user", content=txt)))
    assert v6.inspect() == [], f"Junk/meta queries polluted V6 memory: {v6.inspect()}"

    # 2) 真实长期目标与状态更新 -> 正常写入、覆盖旧目标并留存有效情节
    asyncio.run(v6.ingest(LearningEvent("message", role="user", content="我的目标是准备考研数学一，目前卡在傅里叶级数。")))
    asyncio.run(v6.ingest(LearningEvent("message", role="user", content="我今年决定改考考研数学二了，傅里叶级数已经彻底掌握了。")))
    items = v6.inspect()
    active_triples = [r["content"] for r in items if r["kind"] == "triple" and not r.get("valid_to")]
    expired_triples = [r["content"] for r in items if str(r["kind"]).startswith("triple") and r.get("valid_to")]
    assert any("考研数学二" in c for c in active_triples), f"Updated goal missing: {active_triples}"
    assert any("傅里叶级数" in c and "掌握" in c for c in active_triples), f"Mastery update missing: {active_triples}"
    assert any("考研数学一" in c for c in expired_triples), f"Stale goal not expired: {expired_triples}"

    # 3) _distill_older_entries 剥离重复“阶段学习回顾：”套娃、剔除夹杂噪声，纯噪声返回空串
    nested_inputs = [
        "阶段学习回顾：阶段学习回顾：请结合我最近正在学习的方向和薄弱点，一次出一道核心概念复习题考考我，等我作答后再给解析。；阶段学习回顾：我在学图论，不太懂 Dijkstra 算法为什么不能直接用在带负权边的图上。；请问你能搜索到哪些内容？",
        "阶段学习回顾：暂无具体学习细节",
    ]
    distilled = asyncio.run(strategies._distill_older_entries(nested_inputs, prefix="阶段学习回顾"))
    assert distilled.startswith("阶段学习回顾：")
    assert distilled.count("阶段学习回顾：") == 1, f"Nested prefix survived: {distilled}"
    assert "Dijkstra" in distilled
    assert "请问你能搜索到哪些内容" not in distilled
    assert "一次出一道核心概念复习题" not in distilled

    all_junk_distilled = asyncio.run(strategies._distill_older_entries([
        "阶段学习回顾：现在呢？",
        "请问你能看到我的桌面吗？",
        "阶段学习回顾：暂无具体学习细节",
    ]))
    assert all_junk_distilled == "", f"All-junk distillation should return empty string, got: {all_junk_distilled}"
