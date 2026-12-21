"""板块 1「今日」动态指挥台全链路测试：
- Active Session Windowing 真实学习时长与 AFK 防虚高封顶
- 1–2 跳逆向前置体检 + C++17 FSRS 遗忘曲线 + 红/黄/绿三档阈值自动插队
- 弹性今日计划、昨日顺延与稍后查抽屉、adjust_plan 与冷工具 adjust_today_plan
- 零额外小模型聊天联动（全新话题 ≥2 轮自动落 learning 节点、```prereq 解析建边、daily_dirty SSE）
- 横向跨学科观察 vs 纵向 1 跳延伸切入彻底解耦
- 可点击月热力日历与单日学习账单（day_ledger）
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from app import config, db
from app.graph import graph
from app.harness import agent, protocol, sessions, tools
from app.learn import exercises, fsrs, planner
from app.providers import mock as mock_provider
from app.vault import store as vault_store


def _run(coro):
    return asyncio.run(coro)


def test_active_session_windowing_and_afk_cap(client):
    """验证纯对话活跃窗口时长算法：正常间隔累加，>10min 挂机按 2min 封顶，并同步进周报与日历。"""
    s = sessions.create_session(title="微积分推导", mode="tutor", topic="换元积分")
    now_local = datetime.now().astimezone()
    # 固定在本地 10:00（若尚未过 10:00 则取昨日 10:00），彻底避免凌晨 00:00–00:59 跨午夜把样本切分到两天
    base_local = now_local.replace(hour=10, minute=0, second=0, microsecond=0)
    if base_local > now_local:
        base_local = (now_local - timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    offsets_min = [0, 3, 7, 52, 56]  # 有效间隔: 3 + 4 + 2(AFK 45min 封顶) + 4 = 13 分钟
    for idx, off in enumerate(offsets_min):
        ts = (base_local + timedelta(minutes=off)).astimezone(timezone.utc).isoformat(timespec="seconds")
        role = "user" if idx % 2 == 0 else "assistant"
        db.insert(
            "messages",
            {
                "id": db.new_id(),
                "session_id": s["id"],
                "role": role,
                "content": f"测试对话内容第 {idx + 1} 条",
                "created": ts,
                "hidden": 0,
            },
        )
    db.update("sessions", "id", s["id"], {"updated": (base_local + timedelta(minutes=56)).astimezone(timezone.utc).isoformat(timespec="seconds")})

    today_str = base_local.date().isoformat()
    stats = planner.estimate_day_study_minutes(today_str)
    assert 12 <= stats["chat_minutes"] <= 14
    assert stats["minutes"] >= 12

    # 周报必须计入纯对话时长（不再为 0）
    rep = client.get("/api/learn/report").json()
    today_row = next((r for r in rep["daily"] if r["date"] == today_str), None)
    if today_row is not None:
        assert today_row["chat_minutes"] >= 12
        assert today_row["minutes"] >= 12


def test_prereq_diagnostics_1_2_hop_fsrs_decay_and_red_threshold_auto_insert(client):
    """验证 1–2 跳逆向前置体检（掌握度 + FSRS 时间遗忘 + 错题）及红区自动前置插入今日计划。"""
    c_ptr = _run(graph.upsert_concept("C语言指针", "嵌入式系统", "地址与步长", status="learning"))
    graph.set_mastery(c_ptr["id"], 0.25, "learning")

    c_nvic = _run(graph.upsert_concept("NVIC 中断优先级", "嵌入式系统", "抢占与子优先级", status="learning"))
    graph.set_mastery(c_nvic["id"], 0.52, "learning")
    # 挂一张 60 天前复习、低稳定度卡片，让 FSRS 提取率 R(t) 跌落 + 再挂一道未毕业错题 → 综合 Risk 进入红区
    card = fsrs.new_card("concept", c_nvic["id"], "NVIC 抢占优先级如何仲裁？", "数值越小优先级越高")
    old_ts = fsrs._iso(datetime.now(timezone.utc) - timedelta(days=60))
    db.update("review_cards", "id", card["id"], {"stability": 4.0, "difficulty": 6.0, "last_review": old_ts, "state": "review", "reps": 2})
    qset = exercises.create_set("嵌入式测试", "custom", "")
    q = exercises.add_question(qset["id"], "NVIC 抢占优先级数值越小越优先？", "short", answer="是", concepts=["NVIC 中断优先级"])
    db.insert("wrong_book", {"question_id": q["id"], "cause": "概念不清", "count": 2, "last_wrong": db.now(), "graduated": 0, "streak": 0})

    c_bin = _run(graph.upsert_concept("二进制基础", "嵌入式系统", "位运算基础", status="mastered"))
    graph.set_mastery(c_bin["id"], 0.92, "mastered")

    c_dma = _run(graph.upsert_concept("STM32 DMA 双缓冲", "嵌入式系统", "外设与内存搬运", status="learning"))
    graph.set_mastery(c_dma["id"], 0.20, "learning")

    # 建 2 跳前置边：C语言指针 -> NVIC 中断优先级 -> STM32 DMA 双缓冲；以及绿区前置 二进制基础 -> STM32 DMA 双缓冲
    graph.add_link(c_ptr["id"], c_nvic["id"], "prereq", "先掌握指针再配寄存器", confirmed=True)
    graph.add_link(c_nvic["id"], c_dma["id"], "prereq", "DMA 传输完成依赖中断", confirmed=True)
    graph.add_link(c_bin["id"], c_dma["id"], "prereq", "基础位操作", confirmed=True)

    diag = client.get(f"/api/learn/prereq-diagnostics?anchor={c_dma['id']}").json()
    assert diag["anchor"]["id"] == c_dma["id"]
    by_name = {n["full_name"]: n for n in diag["nodes"]}
    assert "NVIC 中断优先级" in by_name and by_name["NVIC 中断优先级"]["hop"] == 1
    assert "C语言指针" in by_name and by_name["C语言指针"]["hop"] == 2
    assert "二进制基础" in by_name and by_name["二进制基础"]["zone"] == "green"
    assert by_name["C语言指针"]["zone"] == "red"
    assert by_name["NVIC 中断优先级"]["has_wrong"] is True
    assert by_name["NVIC 中断优先级"]["retrievability"] < 0.50
    assert by_name["NVIC 中断优先级"]["zone"] == "red"

    # 今日计划应自动把红区前置插到最前（<=2 项），绝不把绿区 二进制基础 插进来
    planner.create_goal("STM32 实战", daily_minutes=60, concepts=[c_dma["id"]])
    plan = client.get("/api/learn/plan?regenerate=true").json()
    prereq_blocks = [b for b in plan["blocks"] if b["kind"] == "prereq"]
    assert 1 <= len(prereq_blocks) <= 2
    assert plan["blocks"][0]["kind"] == "prereq"
    assert all("二进制基础" not in b["title"] for b in prereq_blocks)

    # 手动插入前置接口幂等置顶
    c_mid = _run(graph.upsert_concept("时钟树 RCC", "嵌入式系统", "外设时钟使能", status="learning"))
    graph.set_mastery(c_mid["id"], 0.55, "learning")
    ins = client.post("/api/learn/plan/insert-prereq", json={"concept": c_mid["id"], "anchor_name": "STM32 DMA 双缓冲"})
    assert ins.status_code == 200
    assert "时钟树 RCC" in ins.json()["plan"]["blocks"][0]["title"]


def test_elastic_plan_rollover_drawer_and_adjust_actions(client):
    """验证昨日未完成顺延 + 停车场抽屉合并，以及 prioritize / defer / set_budget / promote_drawer / dismiss_rollover。"""
    yday = (config.logical_today() - timedelta(days=1)).isoformat()
    y_plan = {
        "date": yday,
        "total_minutes": 60,
        "blocks": [
            {"kind": "new", "title": "学习新概念：拉普拉斯变换", "detail": "昨日未完", "minutes": 15, "refs": ["laplace"], "done": False},
            {"kind": "new", "title": "学习新概念：已完成项", "detail": "已完成", "minutes": 15, "refs": ["done1"], "done": True},
        ],
    }
    db.insert("plans", {"date": yday, "payload": config.dumps(y_plan), "created": db.now()}, replace=True)
    planner.add_parking("卡尔曼滤波直觉", "稍后扩展")
    planner.create_goal("信号与系统", daily_minutes=60, concepts=["傅里叶变换", "采样定理"])

    plan = client.get("/api/learn/plan?regenerate=true").json()
    drawer = plan["drawer"]
    assert any("拉普拉斯变换" in r["title"] for r in drawer["rollover"])
    assert not any("已完成项" in r["title"] for r in drawer["rollover"])
    assert any(p["name"] == "卡尔曼滤波直觉" for p in drawer["parking"])

    # 1) 提上抽屉里的稍后查项到今日主线首位
    r_prom = client.post("/api/learn/plan/adjust", json={"action": "promote_drawer", "target": "卡尔曼滤波直觉"})
    assert r_prom.status_code == 200
    assert "卡尔曼滤波直觉" in r_prom.json()["plan"]["blocks"][0]["title"]

    # 2) 顺延今日某块回抽屉
    r_def = client.post("/api/learn/plan/adjust", json={"action": "defer", "target": "卡尔曼滤波直觉"})
    assert r_def.status_code == 200
    assert all("卡尔曼滤波直觉" not in b["title"] for b in r_def.json()["plan"]["blocks"])
    assert any("卡尔曼滤波直觉" in x["title"] for x in r_def.json()["plan"]["drawer"]["rollover"])

    # 3) 调整今日预算为 25 分钟（钳位持久化，不回弹）
    r_bud = client.post("/api/learn/plan/adjust", json={"action": "set_budget", "minutes": 25})
    assert r_bud.status_code == 200
    assert r_bud.json()["plan"]["total_minutes"] == 25
    assert client.get("/api/learn/plan").json()["total_minutes"] == 25

    # 4) 清除顺延项
    r_dis = client.post("/api/learn/plan/adjust", json={"action": "dismiss_rollover", "target": "拉普拉斯变换"})
    assert r_dis.status_code == 200
    assert not any("拉普拉斯变换" in x["title"] for x in r_dis.json()["plan"]["drawer"]["rollover"])


def test_zero_llm_chat_sync_prereq_block_draft_concept_and_daily_dirty_sse(client):
    """验证零额外小模型聊天动态联动（P0-2 软提案契约）：
    - 全新话题聊满 2 轮自动落初步 learning(0.15) 节点；
    - 主模型吐出 ```prereq 块仅落库为待确认软提案（confirmed=0 / proposed_nodes），不未经确认直接污染正式边或强行插队今日计划；
    - 用户显式确认该前置边后，再正式进入红区前置诊断与今日计划补漏；
    - SSE 发出 daily_dirty 同步信号。
    """
    orig_mock = mock_provider._handlers.get("chat")
    orig_tutor = mock_provider._handlers.get("tutor")

    def _mock_with_prereq(req):
        return (
            "我们来看看 FreeRTOS 任务调度怎么切换上下文。\n\n"
            "```prereq\n"
            '{"missing": "上下文切换", "current_topic": "FreeRTOS 任务调度", "reason": "理解任务调度前需先搞清寄存器现场保存与恢复", "estimated_min": 5, "prompt": "补齐上下文切换"}\n'
            "```\n"
        )

    mock_provider.register_mock("chat", _mock_with_prereq)
    mock_provider.register_mock("tutor", _mock_with_prereq)
    try:
        s = sessions.create_session(title="FreeRTOS 任务调度", mode="tutor", topic="FreeRTOS 任务调度")

        async def _two_turns():
            e1 = [ev async for ev in agent.run_turn(s["id"], "请帮我讲讲 FreeRTOS 任务调度的基本机制")]
            e2 = [ev async for ev in agent.run_turn(s["id"], "时间片轮转和优先级抢占在这里具体是怎么配合的？")]
            return e1, e2

        e1, e2 = _run(_two_turns())
        dirty_evs = [ev for ev in e2 if ev.get("type") == "daily_dirty"]
        assert len(dirty_evs) == 1
        assert dirty_evs[0]["today_minutes"] >= 1

        # 1) 全新话题聊满 2 轮已自动落入知识网（learning 态，掌握度 0.15）
        c_rtos = graph.find_concept("FreeRTOS 任务调度")
        assert c_rtos is not None
        assert c_rtos["status"] == "learning"
        assert float(c_rtos["mastery"]) >= 0.15

        # 2) ```prereq 块落库为待确认软提案（confirmed=0），记录在 session.meta.pending_prereq_proposals，绝不零审核强行插队今日计划
        c_ctx = graph.find_concept("上下文切换")
        assert c_ctx is not None
        assert c_ctx["status"] == "new"
        links = graph.list_links(concept_id=c_ctx["id"])
        prereq_lk = next((lk for lk in links if lk["src"] == c_ctx["id"] and lk["dst"] == c_rtos["id"] and lk["type"] == "prereq"), None)
        assert prereq_lk is not None
        assert prereq_lk["confirmed"] is False
        assert prereq_lk["origin"] == "chat_prereq"

        s_after = sessions.get_session(s["id"])
        proposals = (s_after.get("meta") or {}).get("pending_prereq_proposals") or []
        assert any(p.get("name") == "上下文切换" and p.get("confirmed") is False for p in proposals)

        diag = planner.prereq_diagnostics(anchor_ref=c_rtos["id"])
        assert any(n["full_name"] == "上下文切换" and n["confirmed"] is False for n in diag["proposed_nodes"])
        assert not any(n["full_name"] == "上下文切换" for n in diag["red_nodes"])

        plan = planner.daily_plan()
        assert not any("上下文切换" in b["title"] for b in plan["blocks"])

        # 3) 用户显式确认该提案边后，升级为 confirmed=1 正式边并自动触发红区前置补漏插队
        confirmed_lk = graph.confirm_link(prereq_lk["id"], True)
        assert confirmed_lk is not None and confirmed_lk["confirmed"] is True
        diag_confirmed = planner.prereq_diagnostics(anchor_ref=c_rtos["id"])
        assert any(n["full_name"] == "上下文切换" and n["zone"] == "red" and n["confirmed"] is True for n in diag_confirmed["red_nodes"])
        plan_confirmed = planner.daily_plan(regenerate=True)
        assert any(b["kind"] == "prereq" and "上下文切换" in b["title"] for b in plan_confirmed["blocks"])
    finally:
        if orig_mock is not None:
            mock_provider.register_mock("chat", orig_mock)
        else:
            mock_provider._handlers.pop("chat", None)
        if orig_tutor is not None:
            mock_provider.register_mock("tutor", orig_tutor)
        else:
            mock_provider._handlers.pop("tutor", None)


def test_adjust_today_plan_cold_tool_and_core_tool_cap_preserved(client):
    """验证 adjust_today_plan 在冷工具目录中、不突破 hybrid_bc ≤11 (<12) 核心工具上限，且执行后生效。"""
    assert "adjust_today_plan" in protocol.COLD_TOOL_CATALOG
    all_specs = tools.specs()
    core_bc = protocol.build_protocol_tool_specs("hybrid_bc", mode="chat", baseline_specs=all_specs)
    assert len(core_bc) <= 11

    s = sessions.create_session(title="调整计划测试", mode="chat")
    tctx = tools.ToolContext(session_id=s["id"])
    out = _run(tools.execute("adjust_today_plan", {"action": "prioritize", "target": "STM32 SPI 时序", "minutes": 20}, tctx))
    assert "STM32 SPI 时序" in out
    assert "daily_plan_adjusted" in tctx.extra
    plan = planner.daily_plan()
    assert "STM32 SPI 时序" in plan["blocks"][0]["title"]


def test_cross_insights_horizontal_vs_vertical_extensions_separation(client):
    """验证横向跨学科（仅真实异科返回，单科不硬凑）与纵向延伸 1 跳（必带旧知锚点与搭桥提示）。"""
    c_fsm = _run(graph.upsert_concept("有限状态机 FSM", "数字逻辑电路", "状态转移与输出模型", status="mastered"))
    graph.set_mastery(c_fsm["id"], 0.88, "mastered")
    c_opt = _run(graph.upsert_concept("Mealy 与 Moore 时序优化", "数字逻辑电路", "输出毛刺与同步化", status="new"))
    graph.add_link(c_fsm["id"], c_opt["id"], "extend", "状态机进阶优化", confirmed=True)

    # 单学科阶段：跨学科观察必须老实返回空列表，不硬凑
    assert client.get("/api/learn/cross-insights").json() == []

    # 纵向延伸专题必须带旧知锚点与搭桥提示
    exts = client.get("/api/learn/extensions").json()
    assert len(exts) >= 1
    assert exts[0]["anchor_concept"] == "有限状态机 FSM"
    assert exts[0]["target_concept"] == "Mealy 与 Moore 时序优化"
    assert "有限状态机 FSM" in exts[0]["entry_prompt"]

    # 引入第二学科并建立跨学科连接后，横向跨学科观察亮起并输出三段人话
    c_key = _run(graph.upsert_concept("STM32 按键消抖状态机", "嵌入式系统", "定时扫描状态转移", status="learning"))
    graph.set_mastery(c_key["id"], 0.35, "learning")
    graph.add_link(c_fsm["id"], c_key["id"], "cross", "硬件同步状态机与嵌入式软件状态机共用状态转移表模型", confirmed=True, confidence=0.86)

    cross = client.get("/api/learn/cross-insights").json()
    assert len(cross) == 1
    assert cross[0]["domain_a"] != cross[0]["domain_b"]
    assert cross[0]["anchor_known"] == "有限状态机 FSM"
    assert cross[0]["target_concept"] == "STM32 按键消抖状态机"
    assert cross[0]["step_known"] and cross[0]["bridge_insight"] and cross[0]["entry_prompt"]
    # 诚实性护栏：仅有预设 mastery、无真实学习互动证据时，绝不谎称“你已学过/你已接触”
    assert cross[0]["anchor_engaged"] is False
    assert "你已学过" not in cross[0]["step_known"]
    assert "你已接触" not in cross[0]["step_known"]
    assert "尚未实学" in cross[0]["step_known"]
    assert "已经学过" not in cross[0]["entry_prompt"]
    assert exts[0]["anchor_engaged"] is False
    assert "你已学" not in exts[0]["cut_in_reason"]
    assert "关联前置" in exts[0]["cut_in_reason"]

    # 记录真实对话学习事件后，诚实性护栏放行并切换为“你已学过”且排在未实学锚点之前
    graph.record_concept_event(c_fsm["id"], "dialogue_learning", {"source": "test_chat", "detail": "讨论状态机"})
    cross2 = client.get("/api/learn/cross-insights").json()
    assert cross2[0]["anchor_engaged"] is True
    assert "你已学过" in cross2[0]["step_known"]
    assert "已经学过" in cross2[0]["entry_prompt"]
    exts2 = client.get("/api/learn/extensions").json()
    assert exts2[0]["anchor_concept"] == "有限状态机 FSM"
    assert exts2[0]["anchor_engaged"] is True
    assert "承接你已学的" in exts2[0]["cut_in_reason"]


def test_calendar_month_and_day_ledger_endpoints(client):
    """验证月热力日历聚合接口与点击某天展开的当日学习账单（会话/复习/做题/笔记）。"""
    today = config.logical_today()
    today_str = today.isoformat()
    month_str = today.strftime("%Y-%m")

    # 制造今日会话、闪卡复习、做题（1 对 1 错）与笔记
    s = sessions.create_session(title="傅里叶级数复盘", mode="tutor", topic="傅里叶级数")
    now_iso = db.now()
    db.insert("messages", {"id": db.new_id(), "session_id": s["id"], "role": "user", "content": "什么是正交性？", "created": now_iso, "hidden": 0})
    db.insert("messages", {"id": db.new_id(), "session_id": s["id"], "role": "assistant", "content": "内积为零。", "created": now_iso, "hidden": 0})
    card = fsrs.new_card("concept", "fourier", "傅里叶展开的核心前提？", "周期函数满足狄利克雷条件")
    fsrs.review(card["id"], 3)
    qset = exercises.create_set("数学测试", "custom", "")
    q1 = exercises.add_question(qset["id"], "1+1=?", "numeric", answer="2")
    q2 = exercises.add_question(qset["id"], "2+3=?", "numeric", answer="5")
    client.post("/api/learn/grade", json={"question_id": q1["id"], "answer": "2"})
    client.post("/api/learn/grade", json={"question_id": q2["id"], "answer": "99"})
    vault_store.create_note("数学/傅里叶小结.md", "# 傅里叶小结\n正交展开笔记。")

    cal = client.get(f"/api/learn/calendar?month={month_str}").json()
    assert cal["month"] == month_str
    t_cell = next((d for d in cal["days"] if d["date"] == today_str), None)
    assert t_cell is not None
    assert t_cell["minutes"] > 0
    assert t_cell["level"] >= 1
    assert t_cell["counts"]["sessions"] >= 1
    assert t_cell["counts"]["reviews"] >= 1
    assert t_cell["counts"]["attempts"] >= 2
    assert t_cell["counts"]["notes"] >= 1

    ledger = client.get(f"/api/learn/day/{today_str}").json()
    assert ledger["date"] == today_str
    assert ledger["is_empty"] is False
    assert ledger["minutes"] > 0
    assert any(x["id"] == s["id"] for x in ledger["sessions"])
    assert ledger["reviews"]["total"] >= 1 and ledger["reviews"]["good"] >= 1
    assert ledger["attempts"]["total"] >= 2 and ledger["attempts"]["correct"] == 1 and ledger["attempts"]["wrong"] == 1
    assert any("傅里叶小结" in n["title"] for n in ledger["notes"])

    empty_day = client.get("/api/learn/day/2020-01-01").json()
    assert empty_day["is_empty"] is True
    assert empty_day["minutes"] == 0
