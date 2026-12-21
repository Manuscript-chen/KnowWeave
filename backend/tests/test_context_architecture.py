"""上下文架构全链路测试（引擎 B）：
- 分学科讲解习惯隔离 + 自动语义去重（清理近似重复规则）
- L1→L2→L3 四层正交规则与冲突裁决矩阵（feynman / quiz / reading 屏蔽冲突习惯与错题穿插）
- T1–T5 统一上下文白名单模板契约（assembler.py 物理拦截跨任务上下文泄漏）
- 双向可控 AI 冷工具 adapt_teaching_habit（pinned 锁定保护、auto_adapt_habits 总开关、单学科上限、快照回滚、<=10 核心工具上限）
- 单目标备注偏好按学科隔离（不污染全局 prefs）与 T4 今日诊断接口
"""
from __future__ import annotations

import asyncio

from app import db
from app.graph import graph
from app.harness import assembler, context, prompts, protocol, sessions, tools
from app.learn import exercises, learner


def _run(coro):
    return asyncio.run(coro)


def test_subject_scoped_habits_isolation_and_semantic_dedup(client):
    """验证分学科讲解习惯严格按学科隔离，并自动合并近似重复规则。"""
    dup_rules = [
        {"id": "r_stage_1", "subject": "global", "category": "切入顺序", "text": "先用直观场景建立核心直觉，再给出严谨定义、推导或最小可运行代码", "enabled": True},
        {"id": "r1", "subject": "global", "category": "切入顺序", "text": "先用直观例子或实际场景建立核心直觉，再给出严谨定义与公式", "enabled": True},
        {"id": "r_stage_2", "subject": "global", "category": "互动检验", "text": "讲完关键机制后追问一个易错边界条件或反例帮助巩固", "enabled": True},
        {"id": "r3", "subject": "global", "category": "随堂检验", "text": "讲完关键概念后追问一个易错边界条件帮助巩固", "enabled": True},
        {"id": "m1", "subject": "数学", "category": "切入顺序", "text": "数学课先给严格公理定义再逐步推导，不需生活类比", "enabled": True},
        {"id": "e1", "subject": "嵌入式与C++", "category": "代码规范", "text": "代码示例用C++17并标注寄存器位宽与中断安全", "enabled": True},
    ]
    prof = learner.update_profile({"prefs": {"rules": dup_rules}})
    rules = prof["prefs"]["rules"]
    # 两条近似重复的 global 规则应被自动合并去重（6 -> 4）
    assert len(rules) == 4

    # 聊高等数学时：注入「数学 + 通用」，绝不混入「嵌入式与C++」
    math_instr = learner.teaching_instruction("高等数学", task_kind="teach", mode="tutor")
    assert "严格公理定义" in math_instr
    assert "寄存器位宽" not in math_instr

    # 聊 STM32 嵌入式时：注入「嵌入式与C++ + 通用」，绝不混入「数学」
    emb_instr = learner.teaching_instruction("STM32 外设与中断", task_kind="teach", mode="tutor")
    assert "寄存器位宽" in emb_instr
    assert "严格公理定义" not in emb_instr

    # 去重接口幂等正常
    r_ded = client.post("/api/learn/habits/dedupe")
    assert r_ded.status_code == 200
    assert r_ded.json()["ok"] is True


def test_l1_l2_l3_conflict_resolution_matrix():
    """验证 L1 场景模式压制 L2 冲突习惯与 L3 人设抢权，feynman/reading 屏蔽错题与冲突习惯。"""
    learner.update_profile({
        "prefs": {
            "rules": [
                {"id": "h1", "subject": "global", "category": "切入顺序", "text": "先举生活类比例子再讲公式推导", "enabled": True},
                {"id": "h2", "subject": "嵌入式与C++", "category": "代码规范", "text": "先给可运行代码示例再讲原理", "enabled": True},
                {"id": "h3", "subject": "global", "category": "随堂检验", "text": "每节结束追问一道易错边界题", "enabled": True},
            ]
        }
    })

    # 1) feynman：屏蔽 #方法 和一切讲解/代码习惯，仅保留能力与模式裁决声明
    feyn = learner.teaching_instruction("嵌入式系统", task_kind="teach", mode="feynman")
    assert "#方法" not in feyn
    assert "先举生活类比" not in feyn
    assert "可运行代码示例" not in feyn
    assert "模式裁决" in feyn

    # 2) reading：屏蔽生活类比与代码示范等发散习惯
    read_i = learner.teaching_instruction("嵌入式系统", task_kind="teach", mode="reading")
    assert "#方法" not in read_i
    assert "先举生活类比" not in read_i
    assert "可运行代码示例" not in read_i

    # 3) quiz：屏蔽讲解顺序习惯，保留随堂检验类习惯
    quiz_i = learner.teaching_instruction("嵌入式系统", task_kind="teach", mode="quiz")
    assert "#方法" not in quiz_i
    assert "先举生活类比" not in quiz_i
    assert "易错边界题" in quiz_i

    # 4) L1 > L3 静态前缀：feynman 搭配 professor 人设时显式声明 L1 优先
    hs = {"strictness": "balanced", "visual_level": 1, "extension": {"hops": 1, "branches": 2, "new_terms": 3, "difficulty_delta": 1}}
    prof_persona = prompts.get_persona("professor")
    static_feyn = prompts.build_static(prof_persona, "feynman", hs, [])
    assert "L1 场景模式优先于 L3 语气人设" in static_feyn

    # 5) context.build_context 在 feynman 模式下绝不穿插错题
    c = _run(graph.upsert_concept("有限状态机", "数字逻辑电路", "状态转移表", status="learning"))
    qset = exercises.create_set("数电测试", "custom", "")
    q = exercises.add_question(qset["id"], "Mealy 与 Moore 区别？", "short", answer="输出依赖", concepts=["有限状态机"])
    db.insert("wrong_book", {"question_id": q["id"], "cause": "概念不清", "count": 1, "last_wrong": db.now(), "graduated": 0, "streak": 0})
    s = sessions.create_session(title="费曼复述状态机", mode="feynman", topic="有限状态机")
    built = _run(context.build(s, "我来讲讲有限状态机的转移逻辑", mode="feynman", hs=hs, model_window=16000))
    assert "<wrong_questions>" not in built.dynamic
    assert "模式裁决" in built.learner_static


def test_t1_to_t5_assembler_whitelist_contracts():
    """验证 assembler.py 的 T1–T5 模板物理白名单隔离，杜绝跨任务上下文泄漏。"""
    learner.update_profile({
        "stage": "大学本科",
        "major": "计算机科学与技术",
        "prefs": {
            "rules": [
                {"id": "oral1", "subject": "global", "category": "切入顺序", "text": "先举生活类比再推导公式并追问边界", "enabled": True},
            ]
        },
    })

    # T1：允许 learner(teach) + memory + logic_dag + summary + evidence
    t1 = assembler.build_scenario_prompt(
        "logic_chain",
        task_payload="追问下一步",
        slots={"memory": "历史记忆", "logic_dag": "节点A→节点B", "summary": "摘要"},
        include_learner=True,
        subject="计算机科学与技术",
        mode="tutor",
    )
    assert t1.template == "T1"
    assert not t1.blocked_slots
    assert "生活类比" in t1.system_dynamic

    # T2（出题/批改）：严禁口头讲解习惯，物理拦截 memory / graph / logic_dag
    t2 = assembler.build_scenario_prompt(
        "exercise_gen",
        task_payload="出一道二叉树题",
        slots={"memory": "无关聊天记忆", "graph": "图谱", "evidence": "二叉树定义"},
        include_learner=True,
        subject="计算机科学与技术",
    )
    assert t2.template == "T2"
    assert "memory" in t2.blocked_slots and "graph" in t2.blocked_slots
    assert "<memory>" not in t2.system_dynamic
    assert "生活类比" not in t2.system_dynamic
    assert "#方法" not in t2.system_dynamic
    assert "大学本科" in t2.system_dynamic

    # T3（深度总结/笔记改写）：严禁口头追问习惯，物理拦截 memory / graph
    t3 = assembler.build_scenario_prompt(
        "session_summary",
        task_payload="整理笔记",
        slots={"memory": "闲聊记忆", "logic_dag": "逻辑骨架"},
        include_learner=True,
        subject="计算机科学与技术",
    )
    assert t3.template == "T3"
    assert "memory" in t3.blocked_slots
    assert "生活类比" not in t3.system_dynamic
    assert "<logic_dag>" in t3.system_dynamic

    # T4（规划诊断）：仅量化/学段/目标画像，严禁讲解习惯与 memory
    t4 = assembler.build_scenario_prompt(
        "daily_gaps",
        task_payload="诊断前置短板",
        slots={"memory": "聊天记忆", "summary": "概念掌握度列表"},
        include_learner=True,
        subject="计算机科学与技术",
    )
    assert t4.template == "T4"
    assert "memory" in t4.blocked_slots
    assert "生活类比" not in t4.system_dynamic
    assert "每日时长" in t4.system_dynamic

    # T5（纯工具提取）：即使误传 include_learner=True 也物理屏蔽一切学习者画像与记忆
    t5 = assembler.build_scenario_prompt(
        "tool_extract",
        task_payload="提取 JSON",
        slots={"memory": "记忆", "graph": "图谱", "evidence": "待处理原文"},
        include_learner=True,
        subject="计算机科学与技术",
    )
    assert t5.template == "T5"
    assert "<learner>" not in t5.system_dynamic
    assert "<memory>" not in t5.system_dynamic
    assert "<evidence>" in t5.system_dynamic


def test_adapt_teaching_habit_cold_tool_guardrails_and_core_cap():
    """验证 adapt_teaching_habit 冷工具：不破 ≤11 (<12) 核心上限、保护 pinned 规则、遵守自动微调开关、限流与快照。"""
    assert "adapt_teaching_habit" in protocol.COLD_TOOL_CATALOG
    core_bc = protocol.build_protocol_tool_specs("hybrid_bc", mode="chat", baseline_specs=tools.specs())
    assert len(core_bc) <= 11

    # 预置一条被用户手动锁定的数学规则
    learner.update_profile({
        "prefs": {
            "auto_adapt_habits": True,
            "rules": [
                {"id": "pin_math", "subject": "数学", "category": "切入顺序", "text": "数学严格先给公理定义再证明", "enabled": True, "origin": "manual", "pinned": True},
            ],
        }
    })
    s = sessions.create_session(title="数学推导", mode="tutor", topic="实变函数")
    tctx = tools.ToolContext(session_id=s["id"])

    # 1) 试图修改/关闭 pinned 规则 -> 必须被硬护栏拦截
    msg_blocked = _run(tools.execute("adapt_teaching_habit", {
        "subject": "数学",
        "category": "切入顺序",
        "text": "数学严格先给公理定义再证明",
        "action": "disable",
        "reason": "尝试关闭",
    }, tctx))
    assert "锁定" in msg_blocked
    assert "habit_updated" not in tctx.extra

    # 2) 新增一条未锁定的数学 AI 观察习惯 -> 成功写入并记录 habit_updated + 历史快照
    msg_ok = _run(tools.execute("adapt_teaching_habit", {
        "subject": "数学",
        "category": "表达形式",
        "text": "关键定理配一个几何直观反例说明边界失效",
        "action": "upsert",
        "reason": "对话中主动要求看反例",
    }, tctx))
    assert "数学" in msg_ok
    assert tctx.extra.get("habit_updated", {}).get("subject") == "数学"
    snaps = db.q("SELECT id, reason FROM profile_snapshots")
    assert len(snaps) >= 1

    # 3) 单学科启用上限（<=4）且绝不关闭 pinned 规则
    for i, txt in enumerate([
        "推导过程标明每一步使用的引理编号",
        "遇到收敛性命题先核对一致收敛前提",
        "多维积分先画积分区域边界草图",
        "每章结尾给出一张定理逻辑依赖树",
    ]):
        learner.adapt_habit_rule(subject="数学", category="专属习惯", text=txt, action="upsert", reason=f"obs {i}")
    math_rules = [r for r in learner.get_profile()["prefs"]["rules"] if r["subject"] == "数学"]
    enabled_math = [r for r in math_rules if r["enabled"]]
    assert len(enabled_math) <= learner.MAX_SUBJECT_ENABLED_HABITS
    pinned_rule = next(r for r in math_rules if r["id"] == "pin_math")
    assert pinned_rule["enabled"] is True and pinned_rule["pinned"] is True

    # 4) 用户关闭「允许 AI 按学科自动微调」开关后 -> 工具必须拒绝修改
    learner.update_profile({"prefs": {"auto_adapt_habits": False}})
    tctx2 = tools.ToolContext(session_id=s["id"])
    msg_off = _run(tools.execute("adapt_teaching_habit", {
        "subject": "英语",
        "text": "给出同义词辨析表",
        "action": "upsert",
    }, tctx2))
    assert "已关闭" in msg_off
    assert "habit_updated" not in tctx2.extra


def test_goal_note_isolated_per_subject_and_t4_ai_arrange(client):
    """验证单目标备注偏好只写入该学科习惯而不覆盖全局 prefs，且 T4 规划接口正常运作。"""
    learner.update_profile({
        "stage": "大学本科",
        "major": "计算机科学与技术",
        "prefs": {"order": "inductive", "way": "lecture", "form": "code", "pace": "normal"},
    })
    res = client.post("/api/learn/goals", json={
        "title": "高等数学级数攻坚",
        "daily_minutes": 45,
        "background": "先推导机制，多画图，放慢一点",
        "concepts": ["傅里叶级数", "泰勒展开"],
    })
    assert res.status_code == 200
    prof = learner.get_profile()
    # 全局 prefs 不应被单个目标备注覆盖篡改！
    assert prof["prefs"]["order"] == "inductive"
    assert prof["prefs"]["form"] == "code"
    assert prof["prefs"]["pace"] == "normal"
    # 但应在对应学科下生成了一条隔离的习惯规则
    goal_rules = [r for r in (prof["prefs"].get("rules") or []) if r.get("category") == "目标偏好"]
    assert len(goal_rules) >= 1
    assert goal_rules[0]["subject"] != "global"

    # T4 今日诊断接口全链路验证
    for kind in ("gaps", "review", "report"):
        r_arr = client.post("/api/learn/ai-arrange", json={"kind": kind})
        assert r_arr.status_code == 200
        assert r_arr.json()["kind"] == kind
    r_prev = client.post("/api/learn/goals/preview-plan", json={"title": "线性代数矩阵分解", "daily_minutes": 50})
    assert r_prev.status_code == 200
    assert r_prev.json()["concepts"]
