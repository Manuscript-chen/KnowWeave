"""第 1 轮 30 天实测整改（B1–B9）后端专项回归测试（全隔离，绝不触碰 live data/vault）。"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app import config, db


def test_b1_preferences_appearance_update_preserves_profile_and_onboarded(client):
    """B1: 纯外观更新或陈旧标签页空 profile 绝不清空已存学习者档案或回退 onboarded。"""
    from app.learn import learner

    r_init = client.put(
        "/api/system/preferences",
        json={
            "profile": {
                "display_name": "陈同学",
                "stage": "graduate",
                "grade": "研一备考",
                "major": "考研408与数学二",
                "daily_minutes": 90,
                "learning_tracks": ["操作系统", "高等数学"],
                "onboarded": True,
            },
            "appearance": {"theme": "light"},
        },
    )
    assert r_init.status_code == 200
    assert r_init.json()["profile"]["onboarded"] is True
    assert r_init.json()["profile"]["display_name"] == "陈同学"
    assert r_init.json()["profile"]["daily_minutes"] == 90

    # 1) 纯外观切换（不带 profile）不得清档案或回退 onboarded
    r_theme = client.put(
        "/api/system/preferences",
        json={"appearance": {"theme": "dark", "font_size": 16}},
    )
    assert r_theme.status_code == 200
    prefs1 = r_theme.json()
    assert prefs1["profile"]["onboarded"] is True
    assert prefs1["appearance"]["theme"] == "dark"
    assert prefs1["profile"]["display_name"] == "陈同学"
    assert prefs1["profile"]["major"] == "考研408与数学二"
    assert prefs1["profile"]["daily_minutes"] == 90

    # 2) 陈旧标签页误发空 profile + onboarded=False，不得覆盖已有非空字段或退回未引导
    r_stale = client.put(
        "/api/system/preferences",
        json={
            "profile": {
                "display_name": "",
                "stage": "",
                "grade": "",
                "major": "",
                "daily_minutes": 60,
                "learning_tracks": [],
                "onboarded": False,
            },
        },
    )
    assert r_stale.status_code == 200
    prefs2 = r_stale.json()
    assert prefs2["profile"]["onboarded"] is True
    assert prefs2["profile"]["display_name"] == "陈同学"
    assert prefs2["profile"]["major"] == "考研408与数学二"
    lp = learner.get_profile()
    assert lp["name"] == "陈同学"
    assert lp["major"] == "考研408与数学二"

    # 3) 显式 skip_onboarding 仍可正常工作
    r_skip = client.post("/api/system/onboarding/skip")
    assert r_skip.status_code == 200
    assert r_skip.json()["profile"]["onboarded"] is True


def test_b2_flashcard_full_option_back_legacy_self_heal_and_unified_due_count(client):
    """B2: 闪卡背面含完整正确选项正文、旧单字母卡读时自愈、错题剖析传完整选项、今日到期口径三处统一。"""
    from app.learn import daily_plan, exercises, fsrs

    qid = db.new_id()
    opts = [
        "每次写入 Cache 都同步写回主存",
        "写命中时不修改有效位",
        "写回法仅在替换脏块时才写回主存",
        "写直达法必须使用脏位标记",
    ]
    db.insert(
        "questions",
        {
            "id": qid,
            "stem": "关于 Cache 写回法（Write-Back），以下说法正确的是？",
            "qtype": "mcq",
            "options": config.dumps(opts),
            "answer": "C",
            "explanation": "写回法仅修改 Cache 并将脏位置 1，只有该块被淘汰替换时才写回主存。",
            "concepts": config.dumps(["Cache 写策略"]),
            "difficulty": 0.5,
            "source": "quiz",
            "created": db.now(),
        },
    )

    # 1) 答错生成错题卡：背面必须含完整 C 选项正文而非孤立单字母
    res_grade = asyncio.run(exercises.grade(qid, "A", reasoning="误以为写回法每次都同步写"))
    assert res_grade["correct"] is False
    wb_rows = exercises.wrong_book()
    assert wb_rows
    card_row = db.q1("SELECT * FROM review_cards WHERE kind='question' AND ref_id=?", (qid,))
    assert card_row is not None
    assert "写回法仅在替换脏块时才写回主存" in str(card_row["back"])
    assert str(card_row["back"]).strip() != "C"

    # 2) 模拟旧数据孤立单字母背面，验证 due_cards() 读时自愈并落库
    db.update("review_cards", "id", card_row["id"], {"back": "C"})
    healed_list = fsrs.due_cards(now=datetime.now(timezone.utc) + timedelta(days=2))
    healed_card = next(c for c in healed_list if c["id"] == card_row["id"])
    assert "写回法仅在替换脏块时才写回主存" in healed_card["back"]
    persisted_back = db.q1("SELECT back FROM review_cards WHERE id=?", (card_row["id"],))["back"]
    assert "写回法仅在替换脏块时才写回主存" in persisted_back

    # 3) 错题剖析返回向后兼容字段且不崩溃
    analysis = asyncio.run(exercises.analyze_wrong(qid))
    assert "expected_text" in analysis
    assert "写回法仅在替换脏块时才写回主存" in analysis["expected_text"]

    # 4) 今日到期口径三处统一（含逻辑日末截止 + 默认排除未毕业错题卡）
    today_str = config.logical_today().isoformat()
    day_start, day_end = config.logical_day_bounds_utc(today_str)
    due_later_today = (day_end - timedelta(minutes=10)).isoformat(timespec="seconds")
    due_tomorrow = (day_end + timedelta(hours=6)).isoformat(timespec="seconds")
    due_now = (day_start + timedelta(minutes=5)).isoformat(timespec="seconds")

    # 让刚才那张未毕业错题卡也在今日到期
    db.update("review_cards", "id", card_row["id"], {"due": due_now})
    # 新建 1 张今日晚些时候到期的普通概念闪卡 + 1 张明日到期的普通闪卡
    c_today = fsrs.new_card("card", "note/cache.md", "写回法何时写回主存？", "仅在脏块被替换淘汰时写回主存。")
    db.update("review_cards", "id", c_today["id"], {"due": due_later_today})
    c_tmr = fsrs.new_card("card", "note/tlb.md", "TLB 作用？", "缓存热点页表项减少访存次数。")
    db.update("review_cards", "id", c_tmr["id"], {"due": due_tomorrow})

    # 默认接口排除未毕业错题卡 → 仅 1 张独立闪卡；include_wrong=true → 2 张
    r_due_default = client.get("/api/learn/cards/due")
    assert r_due_default.status_code == 200
    due_ids_default = [c["id"] for c in r_due_default.json()]
    assert due_ids_default == [c_today["id"]]

    r_due_all = client.get("/api/learn/cards/due?include_wrong=true")
    assert r_due_all.status_code == 200
    due_ids_all = {c["id"] for c in r_due_all.json()}
    assert due_ids_all == {c_today["id"], card_row["id"]}

    # build_review_guard 与 daily_plan 使用完全一致口径
    rg = daily_plan.build_review_guard(today_str)
    assert rg["counts"]["due_cards"] == 1
    assert rg["counts"]["active_wrong"] == 1
    daily_plan.invalidate_today_plan()
    dp = daily_plan.daily_plan(today_str)
    assert dp["review_guard"]["counts"]["due_cards"] == 1


def test_b3_mock_embed_semantic_search_does_not_spam_backfill_queue():
    """B3: embed 模型为 mock 时，semantic_search 直接走关键词回退，不反复写 embed_backfill_queue。"""
    from app.rag import kb
    from app.vault import store

    store.create_note("银行家算法安全序列", "银行家算法通过试探分配检查安全序列防止死锁。", folder="操作系统")
    store.create_note("虚拟内存快表", "TLB 快表缓存页表项以减少访存开销。", folder="操作系统")

    hits = asyncio.run(store.semantic_search("银行家算法", k=5))
    assert hits
    assert any("银行家算法" in h["title"] for h in hits)
    q = kb._load_backfill_queue()
    assert q["notes"] == []
    assert db.get_setting(kb.BACKFILL_SETTING_KEY) is None


def test_b4_cornell_table_repair_cross_subject_filter_and_rejected_link_respect():
    """B4: 康奈尔断行表格自动修复、单科过滤外学科概念、取消勾选连边后同步不再强连 extend。"""
    from app.graph import graph
    from app.harness import seed, session_end
    from app.learn import drafts as draft_store

    # 1) seed cornell 体裁已加入单元格禁硬换行硬指令
    cornell_row = next(s for s in seed.NOTE_STYLES if s[0] == "cornell")
    assert "<br>" in cornell_row[2]["instructions"]

    # 2) _repair_markdown_tables 修复硬换行/子列表断行，同时保护代码块内管道符
    broken_md = (
        "> [!abstract] 核心洞察\n> 银行家算法核心在于安全性检查。\n\n"
        "| 线索提问 | 深度推演笔记 |\n"
        "| --- | --- |\n"
        "| 何时处于安全状态？ | 存在安全序列，步骤：\n"
        "- 1. 找 Need <= Work 的进程\n"
        "- 2. 释放 Allocation 加入 Work |\n"
        "| 不安全状态一定死锁吗？ | 不一定，只是可能进入死锁 |\n\n"
        "```python\n"
        "a = 1 | 2\n"
        "```\n"
    )
    repaired = session_end._repair_markdown_tables(broken_md)
    table_lines = [ln for ln in repaired.splitlines() if ln.strip().startswith("|")]
    assert len(table_lines) == 4  # header + sep + 2 clean rows
    assert "<br>- 1. 找 Need <= Work 的进程<br>- 2. 释放 Allocation 加入 Work" in table_lines[2]
    assert "a = 1 | 2" in repaired

    # 3) _extract_auto_tags 过滤单科笔记中的外学科杂项概念
    tags = session_end._extract_auto_tags(
        [{"name": "银行家算法"}, {"name": "B+树插入与分裂"}, {"name": "死锁避免"}],
        target_subject="操作系统",
        note_title="银行家算法与死锁避免",
    )
    assert "银行家算法" in tags
    assert "死锁避免" in tags
    assert "B+树插入与分裂" not in tags

    # 4) accept_draft 尊重用户取消勾选的连边，auto_link 不再偷连 extend
    c_banker = asyncio.run(graph.upsert_concept("银行家算法", "操作系统"))
    c_btree = asyncio.run(graph.upsert_concept("B+树", "数据结构与算法"))
    payload = {
        "title": "银行家算法详解",
        "subject": "操作系统",
        "folder": "操作系统",
        "body": "# 银行家算法详解\n\n本节剖析 [[银行家算法]]，文中顺口提过一次 [[B+树]]。\n",
        "concepts": [{"name": "银行家算法", "subject": "操作系统", "summary": "死锁避免算法", "mastery": 0.65}],
        "tags": ["银行家算法"],
        "links": [
            {"from": "银行家算法", "to": "B+树", "type": "similar", "reason": "误联想", "confidence": 0.6},
        ],
        "candidates": [{"id": c_btree["id"], "name": "B+树"}],
    }
    draft = draft_store.create_draft("note", "银行家算法详解", payload)
    # 用户在弹窗中取消勾选 B+树连边（传入 links=[]）
    res = asyncio.run(session_end.accept_draft(draft["id"], {"links": []}))
    assert res["note"]
    bad_links = db.q(
        "SELECT * FROM concept_links WHERE (src=? AND dst=?) OR (src=? AND dst=?)",
        (c_banker["id"], c_btree["id"], c_btree["id"], c_banker["id"]),
    )
    assert bad_links == []


def test_b5_composite_concept_mastery_debt_and_multi_verify_auto_green():
    """B5: 复合概念名命中真实 cid、高分做错触发 wrong_debt 降级、连对 3 次销账回升、多重主动验证自动变绿。"""
    from app.graph import graph
    from app.learn import exercises

    # 1) 手动标 95% 掌握的概念，遇到带复合后缀的题目答错应真实触发 wrong_debt 降级
    from app.learn import learner

    c = asyncio.run(graph.upsert_concept("银行家算法", "操作系统", status="mastered"))
    graph.record_concept_event(c["id"], "user_manual_mastery", {"mastery": 0.95, "status": "mastered"})

    qid = db.new_id()
    db.insert(
        "questions",
        {
            "id": qid,
            "stem": "判断系统是否安全的核心条件是？",
            "qtype": "mcq",
            "options": config.dumps(["存在安全序列", "资源总量为零", "进程数为一", "允许抢占"]),
            "answer": "A",
            "explanation": "存在至少一个安全序列即可保证不会发生死锁。",
            "concepts": config.dumps(["银行家算法 - 安全性检查"]),
            "difficulty": 0.5,
            "source": "quiz",
            "created": db.now(),
        },
    )

    r_wrong = asyncio.run(exercises.grade(qid, "B"))
    assert r_wrong["correct"] is False
    c_after_wrong = graph.get_concept(c["id"])
    assert float(c_after_wrong["mastery"]) < 0.72
    assert c_after_wrong["status"] in ("review", "learning")
    ev_rows = db.q("SELECT event_type FROM concept_behavior_events WHERE concept_id=?", (c["id"],))
    ev_names = [r["event_type"] for r in ev_rows]
    assert ev_names.count("wrong_debt") == 1
    sig_log = learner._lget("signals", []) or []
    assert sig_log and sig_log[-1]["concept_id"] == c["id"]

    # 2) 连续做对 3 次销账后触发 debt_cleared，掌握度恢复至 >= 0.85 mastered（保留手标高分基准）
    for _ in range(3):
        r_ok = asyncio.run(exercises.grade(qid, "A"))
        assert r_ok["correct"] is True
    c_after_clear = graph.get_concept(c["id"])
    assert float(c_after_clear["mastery"]) >= 0.85
    assert c_after_clear["status"] == "mastered"

    # 3) 无手动覆盖的新概念经 2 次主动做题通过（多重主动验证）可自动突破 0.72 变绿
    c2 = asyncio.run(graph.upsert_concept("安全序列", "操作系统"))
    graph.record_concept_event(c2["id"], "quiz_passed", {"source": "test1"})
    graph.record_concept_event(c2["id"], "quiz_passed", {"source": "test2"})
    c2_after = graph.get_concept(c2["id"])
    assert float(c2_after["mastery"]) >= 0.72
    assert c2_after["status"] == "mastered"


def test_b6_manage_skill_get_inplace_patch_preserves_tools_and_no_jargon():
    """B6: manage_skill 支持 get、patch 原地更新保留原 id 与既有 tools，且对外返回无内部黑话。"""
    from app.harness import protocol, seed, tools

    seed.seed()
    tctx = tools.ToolContext(session_id="sess_b6")

    c_out = asyncio.run(
        tools.execute(
            "manage_skill",
            {
                "action": "create",
                "skill_id": "calc_408_check",
                "name": "408计算验算清单",
                "description": "408 存储与虚存计算题核验步骤",
                "instructions": "1. 先统一单位（ns/us/ms）；2. 核对页大小与页表项字节数。",
                "trigger": "408|虚存计算|EAT",
                "tools": ["calculate", "search_kb"],
            },
            tctx,
        )
    )
    assert "已创建程序性技能" in c_out
    assert "load_skill" not in c_out

    # get 查看全文与工具
    g_out = asyncio.run(tools.execute("manage_skill", {"action": "get", "skill_id": "calc_408_check"}, tctx))
    assert "408计算验算清单" in g_out
    assert "calculate" in g_out and "search_kb" in g_out
    assert "先统一单位" in g_out

    # patch 原地更新正文且不传 tools → 原 id、状态与既有 tools 全部保留
    p_out = asyncio.run(
        tools.execute(
            "manage_skill",
            {
                "action": "patch",
                "skill_id": "calc_408_check",
                "old_str": "核对页大小与页表项字节数",
                "new_str": "核对页大小、页表项字节数与多级页表级数",
            },
            tctx,
        )
    )
    assert "已局部修补" in p_out
    row = db.q1("SELECT * FROM skills WHERE id='calc_408_check'")
    assert row is not None
    assert row["status"] == "active" and int(row["enabled"]) == 1
    assert "多级页表级数" in row["instructions"]
    assert config.loads(row["tools"], []) == ["calculate", "search_kb"]

    # 所有报错文案均不得泄露 patch / old_str / skill_id / manage_skill / restore / pinned
    err_cases = [
        {"action": "patch", "skill_id": "calc_408_check", "old_str": "不存在的句子", "new_str": "新句子"},
        {"action": "archive", "skill_id": "socratic"},
        {"action": "create", "skill_id": "calc_408_check", "name": "重复", "instructions": "重复正文"},
        {"action": "unknown_op", "skill_id": "calc_408_check"},
    ]
    forbidden_jargon = ("old_str", "new_str", "skill_id", "manage_skill", "load_skill", "patch", "restore", "pinned")
    for payload in err_cases:
        out = asyncio.run(tools.execute("manage_skill", payload, tctx))
        for word in forbidden_jargon:
            assert word not in out, f"Leaked jargon {word!r} in: {out}"


def test_b7_pinned_today_goal_sync_reopen_session_and_transient_filter():
    """B7: 手动置顶不被重排清空、长期目标同步令旧考纲失效、续聊复位 ended=0、三元组长短词匹配与临时约束过滤。"""
    from app.harness import agent, sessions, tools
    from app.learn import daily_plan
    from app.memory import filters as mem_filters
    from app.memory import strategies as mem_strat

    # 1) 手动 prioritize 打 pinned_today=True，_reroute_plan_to_focus 不得清空
    today_str = config.logical_today().isoformat()
    daily_plan.create_goal("考研408与数学一冲刺", target_date="2027-12-20", daily_minutes=90)
    daily_plan.adjust_plan("prioritize", target="改进型CLOCK页面置换", minutes=25, reason="用户手动置顶")
    plan_before = daily_plan.daily_plan(today_str)
    pinned = [b for b in plan_before["blocks"] if b.get("pinned_today")]
    assert any("CLOCK" in str(b.get("title") or "") for b in pinned)

    plan_after = daily_plan._reroute_plan_to_focus(
        today_str,
        plan_before,
        {
            "topic": "Cache 写策略",
            "discipline": "计算机组成原理",
            "concept_ids": [],
            "reason": "当前对话切换到 Cache",
        },
    )
    assert any(b.get("pinned_today") and "CLOCK" in str(b.get("title") or "") for b in plan_after["blocks"])

    # 2) update_learning_goal 同步更新长期目标并令旧考纲三元组与情节记忆失效
    now_ts = db.now()
    mem_strat._insert_item(
        "v6",
        "triple",
        "用户 目标 考研数学一",
        key="用户|目标|考研数学一",
        meta={"s": "用户", "p": "目标", "o": "考研数学一"},
        importance=0.9,
        valid_from=now_ts,
        ts=now_ts,
    )
    mem_strat._insert_item(
        "v6",
        "episode",
        "计划本周开始刷概率论与数理统计基础题",
        importance=0.7,
        valid_from=now_ts,
        ts=now_ts,
    )
    tctx = tools.ToolContext(session_id="sess_goal_sync")
    out_goal = asyncio.run(
        tools.execute(
            "update_learning_goal",
            {
                "title": "考研408与数学二冲刺（不考概率论）",
                "daily_minutes": 100,
                "reason": "决定改考数学二，不再考概率论",
            },
            tctx,
        )
    )
    assert "考研408与数学二冲刺" in out_goal
    active_goals = daily_plan.list_goals(active_only=True)
    assert any("数学二" in g["title"] for g in active_goals)
    old_math1 = db.q1("SELECT valid_to FROM memory_items WHERE key='用户|目标|考研数学一'")
    assert old_math1 is not None and old_math1["valid_to"] is not None
    old_prob_ep = db.q1("SELECT valid_to FROM memory_items WHERE kind='episode' AND content LIKE '%概率论%'")
    assert old_prob_ep is not None and old_prob_ep["valid_to"] is not None

    # 3) _same_concept_object 支持 >=3 字中文术语包容，攻克旧卡点准确冲突失效
    assert mem_filters._same_concept_object("银行家算法", "银行家算法安全性检查") is True
    assert mem_filters._is_triple_conflict("掌握", "卡住", "银行家算法安全性检查", "银行家算法") is True

    # 4) 用户续聊已结束会话自动复位 ended=0
    sess = sessions.create_session(title="虚存复习")
    db.update("sessions", "id", sess["id"], {"ended": 1})
    assert sessions.get_session(sess["id"])["ended"] == 1
    sessions.add_message(sess["id"], "user", "我还有个小问题想继续追问")
    assert sessions.get_session(sess["id"])["ended"] == 0

    # 5) extract_learner_constraints 过滤“三句话/赶地铁/只有几分钟”一次性约束，保留长期约束
    old_rows = [
        {"role": "user", "content": "赶地铁只有3分钟，这次先用三句话讲完，平时照常。"},
        {"role": "user", "content": "记住要求：以后讲概念先给反例再讲定义。"},
    ]
    constraints = agent.extract_learner_constraints(
        old_rows,
        prev_summary="学习者明确提出的要求：这次先用三句话讲完；别跳步",
    )
    joined = " ".join(constraints)
    assert "三句话" not in joined and "赶地铁" not in joined
    assert "先给反例" in joined


def test_b8_subject_consolidation_and_cache_locality_isomorphism_precision():
    """B8: 学科收拢（合并外语学习、408语境消歧 DMA/B+树、笔记与概念写时规范化）及同构观察精度。"""
    from app.graph import graph, subjects
    from app.learn import analytics
    from app.vault import store

    assert subjects.normalize_subject_label("外语学习") == "英语"
    assert subjects.normalize_subject("考研冲刺", "DMA方式与中断方式对比") == "计算机组成原理"
    assert subjects.normalize_subject("", "STM32 DMA 外设寄存器配置") == "嵌入式系统"
    assert subjects.normalize_subject("", "B+树插入与分裂") == "数据结构与算法"
    assert subjects.normalize_subject("", "InnoDB B+树联合索引回表") == "数据库系统"

    # 笔记与概念写时自动收拢学科
    note = store.create_note("英语长难句拆解", "先找主谓宾骨架。", folder="英语", frontmatter={"subject": "外语学习"})
    assert note["frontmatter"]["subject"] == "英语"
    c_dma = asyncio.run(graph.upsert_concept("DMA周期窃取", "考研冲刺"))
    assert c_dma["subject"] == "计算机组成原理"

    # 同构观察 cache_locality：TLB 命中(0.70) 必须压过 页表项权限位与异常分类(0.72)
    c_perm = asyncio.run(graph.upsert_concept("页表项权限位与异常分类", "操作系统", summary="控制读写执行权限位"))
    graph.update_concept(c_perm["id"], {"mastery": 0.72, "status": "mastered"})
    c_tlb = asyncio.run(graph.upsert_concept("TLB命中与多级页表访存次数", "操作系统", summary="利用快表加速有效访问时间"))
    graph.update_concept(c_tlb["id"], {"mastery": 0.70, "status": "learning"})
    c_cache = asyncio.run(graph.upsert_concept("Cache命中率与局部性原理", "计算机组成原理", summary="高速缓存利用空间与时间局部性"))
    graph.update_concept(c_cache["id"], {"mastery": 0.75, "status": "mastered"})

    insights = analytics.cross_insights(limit=4, require_known=True)
    assert insights
    cache_pairs = [
        (it["anchor_known"], it["target_concept"])
        for it in insights
        if "Cache" in it["anchor_known"] or "Cache" in it["target_concept"]
    ]
    assert cache_pairs
    flat_names = " ".join(f"{a} {b}" for a, b in cache_pairs)
    assert "TLB" in flat_names
    assert "权限位" not in flat_names


def test_b9_prompt_latex_option_rule_and_homework_check_not_multi_step_plan():
    """B9: 提示词要求 options 公式加 $...$ 且禁露内部工具词；对答案消息不误判为 0/N 多步骤计划。"""
    from app.harness import plan_state, prompts

    assert "options" in prompts.BLOCK_SPEC_COMPACT and "$...$" in prompts.BLOCK_SPEC_COMPACT
    assert "update_learning_goal" in prompts.ADAPTIVE_ROUTING_SPEC
    assert "禁止暴露内部存储文件名与内部工具/字段黑话" in prompts.ADAPTIVE_ROUTING_SPEC

    # 对答案消息（含 (1)(2)(3)(4) 编号）不应触发多步骤计划清单
    homework_msg = (
        "我算完了，帮我核对一下对不对：\n"
        "(1) 页号 = 2\n"
        "(2) 物理地址 = 0x2A3F\n"
        "(3) EAT = 125ns\n"
        "(4) 缺页率 = 1%"
    )
    assert plan_state.detect_multi_step_task(homework_msg) is None

    # 真正的多步骤拆解任务仍正常识别
    real_plan_msg = (
        "请分3步带我系统梳理虚存：\n"
        "1. 建立分页与快表核心定义\n"
        "2. 推导多级页表访存次数公式\n"
        "3. 用典型考研计算题检验边界"
    )
    steps = plan_state.detect_multi_step_task(real_plan_msg)
    assert steps is not None and len(steps) == 3
