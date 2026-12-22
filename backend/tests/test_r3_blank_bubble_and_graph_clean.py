"""Round 3 Track A（P07 全量修复 + 空白气泡/重复拼接/吞题卡/个性化高权重/图谱洁净）专项隔离单测。"""
from __future__ import annotations

import asyncio
from datetime import timedelta
import json
import re

from fastapi.testclient import TestClient

from app import config, db
from app.main import app


def _collect_events(gen_factory):
    async def _run():
        return [ev async for ev in gen_factory()]

    return asyncio.run(_run())


def test_01_empty_answer_after_thinking_retries_with_reasoning_off_and_fallback(monkeypatch):
    """P07-4: 模型仅吐思考链无正文时自动关闭思考续写 1 步；若兜底仍空则落库温和可见提示绝不存空白气泡。"""
    from app.harness import agent, context as ctxeng, replay, seed, sessions

    seed.seed()
    ctxeng.invalidate_all()

    # 1) 第 0 步仅输出 <think>...</think> 空正文 → 自动关闭思考续写并在第 1 步吐出正文
    cap = replay.ReplayCaptureProvider([
        {"assistant": "<think>正在推演 TCP 四次挥手与 CLOSE_WAIT 的状态转移，耗尽输出。</think>"},
        {"assistant": "CLOSE_WAIT 意味着本端已收到对端 FIN 但业务代码尚未调用 close() 释放连接。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="空正文续写验证", mode="chat", memory_strategy="v0")
    evs = _collect_events(lambda: agent.run_turn(sess["id"], "为什么服务端出现大量 CLOSE_WAIT？"))
    assert len(cap.captured_requests) == 2
    assert cap.captured_requests[1].reasoning_effort == "off"
    msgs = [m for m in sessions.list_messages(sess["id"]) if m["role"] == "assistant"]
    assert msgs and "CLOSE_WAIT" in msgs[-1]["content"]
    assert msgs[-1]["content"].strip() != ""
    assert any(e.get("type") == "text_replace" for e in evs)

    # 2) 重试后仍仅吐思考无正文 → 落库温和兜底提示，绝不留下空白气泡
    cap2 = replay.ReplayCaptureProvider([
        {"assistant": "<think>思考1</think>"},
        {"assistant": "<think>思考2</think>"},
    ])
    fake_llm2 = replay.make_capture_llm(cap2)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm2)
    sess2 = sessions.create_session(title="空正文兜底验证", mode="chat", memory_strategy="v0")
    _collect_events(lambda: agent.run_turn(sess2["id"], "再问一次"))
    msgs2 = [m for m in sessions.list_messages(sess2["id"]) if m["role"] == "assistant"]
    assert msgs2 and len(msgs2[-1]["content"].strip()) >= 10
    assert "重新生成" in msgs2[-1]["content"]


def test_02_multistep_tool_loop_no_repeat_hint_and_superseded_by_final(monkeypatch):
    """LIVE-1: 中间步输出长正文+调工具后附禁复述提示；若终步仍重写高重合答复则标 superseded_by_final 并发 text_replace。"""
    from app.harness import agent, context as ctxeng, replay, seed, sessions

    seed.seed()
    ctxeng.invalidate_all()

    draft_prose = (
        "令牌桶算法通过按恒定速率向桶内放入令牌来平滑平均请求速率，同时允许桶内积攒的令牌应对短时突发流量。"
        "当瞬时请求到达时只要桶中有足够令牌即可立刻放行，否则触发限流降级保护下游数据库不被冲垮。"
    )
    final_prose = (
        "令牌桶算法通过按恒定速率向桶内放入令牌来平滑平均请求速率，同时允许桶内积攒的令牌应对短时突发流量。"
        "当瞬时请求到达时只要桶中有足够令牌即可立刻放行，否则触发限流降级保护下游数据库不被冲垮，并可结合监控告警动态调速。"
    )
    cap = replay.ReplayCaptureProvider([
        {
            "assistant": draft_prose,
            "tool_calls": [{"id": "tc_c1", "name": "calculate", "arguments": {"expr": "1000 / 20"}}],
        },
        {"assistant": final_prose},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="多步防重验证", mode="chat", memory_strategy="v0")
    evs = _collect_events(lambda: agent.run_turn(sess["id"], "讲讲令牌桶限流并算一下 1000/20"))

    # 工具返回消息已追加禁复述提醒
    assert len(cap.captured_requests) == 2
    tool_msgs_req2 = [m for m in cap.captured_requests[1].messages if m.role == "tool"]
    assert tool_msgs_req2 and "严禁把前面已讲过的内容从头重写复述" in (tool_msgs_req2[-1].content or "")

    # 中间步助手消息被打上 superseded_by_final=True，并发射 text_replace 避免前端首尾拼接
    assist_msgs = [m for m in sessions.list_messages(sess["id"]) if m["role"] == "assistant"]
    assert len(assist_msgs) == 2
    assert (assist_msgs[0].get("meta") or {}).get("superseded_by_final") is True
    assert not (assist_msgs[1].get("meta") or {}).get("superseded_by_final")
    assert any(e.get("type") == "text_replace" and "动态调速" in (e.get("text") or "") for e in evs)


def test_03_create_quiz_swallowed_card_auto_fallback_valid_json_and_clean_options(monkeypatch):
    """P07 W4-1 & REQ-2: create_quiz 执行后若终步正文漏写 ```quiz 块，自动补拼规范三行 JSON 块且剥离 A. 前缀。"""
    from app.harness import agent, context as ctxeng, replay, seed, sessions
    from app.learn import exercises

    seed.seed()
    ctxeng.invalidate_all()

    async def _fake_gen(concept, n=3, stage_to_drafts=True, **kwargs):
        return [{
            "stem": "关于 B+ 树聚簇索引回表开销，以下哪项正确？",
            "options": [
                "A. 二级索引叶子节点直接保存整行记录",
                "B. 覆盖索引可避免二次查询聚簇索引，时间复杂度仍为 $O(\\log n)$",
                "C. 聚簇索引允许一张表存在多个物理排序副本",
                "D. 范围查询时 B+ 树必须回到根节点重新定位",
            ],
            "answer": "B",
            "explanation": "覆盖索引直接命中所需列，省去回表 IO，查找高度为 $O(\\log n)$。",
            "concept": "MySQL聚簇索引",
        }]

    monkeypatch.setattr(exercises, "generate_questions", _fake_gen)

    cap = replay.ReplayCaptureProvider([
        {
            "tool_calls": [
                {"id": "tc_q1", "name": "create_quiz", "arguments": {"concept": "MySQL聚簇索引", "n": 1}}
            ]
        },
        {"assistant": "好的，我为你准备了一道关于 MySQL 聚簇索引的随堂测验，请作答："},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="防吞题卡验证", mode="quiz", memory_strategy="v0")
    evs = _collect_events(lambda: agent.run_turn(sess["id"], "给我出一道 MySQL 聚簇索引选择题"))

    # 工具返回带有不自动弹卡提示
    tool_msgs = [m for m in cap.captured_requests[1].messages if m.role == "tool"]
    assert tool_msgs and "界面不会自动弹题卡" in (tool_msgs[-1].content or "")

    # 最终保存正文和 text_replace 均含合法三行 ```quiz 块，且 options 无 A./B. 重复前缀
    assist_msgs = [m for m in sessions.list_messages(sess["id"]) if m["role"] == "assistant"]
    final_txt = assist_msgs[-1]["content"]
    m_q = re.search(r"```quiz\s*\n([^\n]+)\n```", final_txt)
    assert m_q is not None, f"Expected auto-appended ```quiz block in:\n{final_txt}"
    parsed = json.loads(m_q.group(1))
    assert parsed["answer"] == 1
    assert parsed["concept"] == "MySQL聚簇索引"
    assert not any(re.match(r"^[A-D]\.\s*", o) for o in parsed["options"])
    assert any(e.get("type") == "text_replace" and "```quiz" in (e.get("text") or "") for e in evs)


def test_04_personalization_high_priority_minimal_visual0_tail_placement_and_kv_stability(monkeypatch):
    """REQ-3: 全默认仍空串；非默认输出高优先级覆盖指令；minimal 映射 cur_visual=0；ts 置于 static 最末尾且 KV 跨轮 100% 稳定。"""
    from app.harness import agent, context as ctxeng, prompts, replay, seed, sessions
    from app.learn import learner

    seed.seed()
    # 1) 全默认三语均为空串（保护 eval_suite 与既有单测）
    defaults = config.TeachingStylePrefs().model_dump()
    assert prompts.build_teaching_style_section(defaults, lang_code="zh-CN") == ""
    assert prompts.build_teaching_style_section(defaults, lang_code="en") == ""
    assert prompts.build_teaching_style_section(defaults, lang_code="ja") == ""

    # 2) 严格检查各维度高优先级覆盖指令文案
    ts_prose = config.TeachingStylePrefs(
        base_style="rigorous",
        warmth="less",
        guidance="less",
        structure="less",
        visual_examples="less",
        visual_density="minimal",
        stepboard_enabled=False,
        figure_cards_enabled=False,
        custom_instructions="每次讲解最后必须以考场速记：开头补一句易错边界",
    ).model_dump()
    zh_blk = prompts.build_teaching_style_section(ts_prose, lang_code="zh-CN", visual_level=0)
    en_blk = prompts.build_teaching_style_section(ts_prose, lang_code="en", visual_level=0)
    assert "高优先级覆盖指令" in zh_blk
    assert "禁止使用 `##`/`###` 多级标题" in zh_blk
    assert "输出 0 个白板" in zh_blk and "search_visual_example" not in zh_blk
    assert "考场速记：" in zh_blk
    assert "High-Priority Override" in en_blk
    assert "Output ZERO whiteboard" in en_blk and "search_visual_example" not in en_blk

    # 3) 真实 run_turn：visual_density=minimal 自动映射 cur_visual=0，frozen_ts_block 位于 static 最末尾（<learner> 之后），
    #    且运行时拦截 search_visual_example 而不改写 tools，跨轮 static 与 tools 100% 字节恒等！
    learner.update_profile({"stage": "undergrad", "major": "计算机科学与技术", "goal": "掌握操作系统与后端架构"})
    client = TestClient(app)
    r_put = client.put("/api/system/preferences", json={"teaching_style": ts_prose})
    assert r_put.status_code == 200
    ctxeng.invalidate_all()

    cap = replay.ReplayCaptureProvider([
        {
            "tool_calls": [
                {"id": "tc_img", "name": "search_visual_example", "arguments": {"query": "TLB缓存结构"}}
            ]
        },
        {"assistant": "第一轮纯文字解答：页表负责虚实地址映射，TLB 缓存高频页表项。考场速记：多级页表访存次数别漏算页目录。"},
        {"assistant": "第二轮纯文字解答：TLB 缺失时触发硬件或软件页表遍历。考场速记：上下文切换注意 ASID 避免整表冲刷。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="精简纯文字高权重验证", mode="chat", memory_strategy="v0")
    evs1 = _collect_events(lambda: agent.run_turn(sess["id"], "讲讲虚拟内存的页表和 TLB"))
    evs2 = _collect_events(lambda: agent.run_turn(sess["id"], "TLB 未命中时怎么处理？"))

    assert len(cap.captured_requests) == 3
    r1, r1_after_tool, r2 = cap.captured_requests
    # visual_level=0 已生效（## 图解：关闭）
    assert "## 图解：关闭" in (r1.system or "")
    # frozen_ts_block 严格位于 <learner> 之后（static 最末尾）
    idx_learner = (r1.system or "").find("</learner>")
    idx_ts = (r1.system or "").find("个性化教学风格偏好")
    assert idx_learner >= 0 and idx_ts > idx_learner
    # 运行时硬拦截 search_visual_example（未发外部请求，同时 tools 列表保持冻结不变）
    tool_res_msg = [m for m in r1_after_tool.messages if m.role == "tool"][-1]
    assert "精简纯文字模式" in (tool_res_msg.content or "")
    # KV 缓存 100% 字节恒等
    u1 = next(e for e in evs1 if e.get("type") == "usage")
    u2 = next(e for e in evs2 if e.get("type") == "usage")
    assert u1["static_prefix_sha256"] == u2["static_prefix_sha256"]
    assert r1.system == r2.system
    assert json.dumps([t.__dict__ for t in (r1.tools or [])], sort_keys=True, ensure_ascii=False) == json.dumps(
        [t.__dict__ for t in (r2.tools or [])], sort_keys=True, ensure_ascii=False
    )


def test_05_rename_folder_syncs_frontmatter_and_concepts_subject():
    """P07 W4-4: rename_folder 同步更新笔记 frontmatter subject 与 concepts.subject，彻底清除旧目录名鬼影。"""
    from app.graph import auto_link, graph
    from app.vault import store

    note = store.create_note(
        "自定义业务调度笔记",
        "按业务优先级轮转分配任务配额。\n\n#自定义业务调度",
        folder="旧专题草稿夹",
        frontmatter={"subject": "旧专题草稿夹"},
    )
    asyncio.run(auto_link.sync_note_to_graph(note["path"], defer_embed=True))
    c_before = graph.find_concept("自定义业务调度")
    assert c_before is not None and c_before["subject"] == "旧专题草稿夹"

    res = store.rename_folder("旧专题草稿夹", "分布式与后端")
    assert res["moved_count"] == 1
    new_path = res["path_map"][note["path"]]
    read_after = store.read_note(new_path)
    assert read_after is not None
    assert (read_after.get("frontmatter") or {}).get("subject") == "分布式与后端"

    c_after = graph.get_concept(c_before["id"])
    assert c_after is not None
    assert c_after["subject"] == "分布式与后端"
    assert c_after["note_path"] == new_path


def test_06_substantive_note_emits_note_written_and_multi_topic_auto_link_no_summary_bleed():
    """P07 W4-3 & 法医审计补充: 多主题笔记按概念精准摘取对应章节简介不串台；实质笔记(>=120字)全量触发 note_written。"""
    from app.graph import graph

    client = TestClient(app)
    body = (
        "## MySQL 聚簇索引\n"
        "InnoDB 聚簇索引把完整数据行直接存放在主键 B+ 树叶子节点中，二级索引只存主键值因此可能触发回表 IO 开销。\n\n"
        "## Kafka 泄洪策略\n"
        "Kafka 泄洪策略在大促洪峰时利用分区队列异步削峰填谷，把超出下游消费能力的写请求暂存磁盘并按稳态速率消费。\n\n"
        "## TCP CLOSE_WAIT\n"
        "TCP CLOSE_WAIT 状态出现在本端收到对端 FIN 报文并回复 ACK 之后，若应用程序忘记调用 close 会导致连接句柄持续泄漏。\n\n"
        "#MySQL聚簇索引 #Kafka泄洪策略 #CLOSE_WAIT #抗混叠\n"
    )
    assert len(body) >= 120

    r = client.post(
        "/api/notes/create",
        json={"title": "高并发排查复盘", "body": body, "folder": "后端工程"},
    )
    assert r.status_code == 200

    c_mysql = graph.find_concept("MySQL聚簇索引")
    c_kafka = graph.find_concept("Kafka泄洪策略")
    c_cw = graph.find_concept("CLOSE_WAIT")
    c_aa = graph.find_concept("抗混叠")
    assert all(x is not None for x in (c_mysql, c_kafka, c_cw, c_aa))

    # 每个概念拿到各自对应的段落摘要，绝不把首段 MySQL 群发给 Kafka / CLOSE_WAIT / 抗混叠！
    assert "InnoDB" in (c_mysql["summary"] or "")
    assert "Kafka" in (c_kafka["summary"] or "") and "InnoDB" not in (c_kafka["summary"] or "")
    assert "CLOSE_WAIT" in (c_cw["summary"] or "") and "InnoDB" not in (c_cw["summary"] or "")
    assert "InnoDB" not in (c_aa["summary"] or "")

    # 实质笔记触发全部关联概念的 note_written 事件，脱离 15%-16% 停滞
    for c in (c_mysql, c_kafka, c_cw):
        evs = db.q(
            "SELECT event_type FROM concept_behavior_events WHERE concept_id=? AND event_type='note_written'",
            (c["id"],),
        )
        assert len(evs) >= 1
        assert graph.get_concept(c["id"])["mastery"] >= 0.6


def test_07_graph_export_filters_empty_names_merges_subject_aliases_and_uses_logical_created():
    """P07-6 & P07 W4-4: 过滤空名概念节点、规范归并 MySQL与Redis/信号采样网课 别名、笔记与未创建双链优先逻辑 created。"""
    from app.graph import auto_link, graph
    from app.vault import store

    # 注入一条异常空名概念节点
    db.insert(
        "concepts",
        {
            "id": "c_empty_ghost",
            "name": "   ",
            "subject": "未分类",
            "status": "new",
            "mastery": 0.0,
            "importance": 0.5,
            "created": "2026-11-10T08:00:00Z",
            "updated": "2026-11-10T08:00:00Z",
        },
    )

    n1 = store.create_note(
        "Redis 缓存击穿与热点重建",
        "---\ntitle: Redis 缓存击穿与热点重建\ncreated: 2026-11-15T09:00:00Z\n---\n\n参考 [[布隆过滤器实战]]。\n\n#Redis缓存击穿",
        folder="MySQL与Redis",
    )
    n2 = store.create_note(
        "奈奎斯特采样与抗混叠滤波",
        "---\ntitle: 奈奎斯特采样与抗混叠滤波\ncreated: 2026-11-18T10:00:00Z\n---\n\n采样频率需大于两倍最高信号频率。\n\n#抗混叠滤波",
        folder="信号采样网课",
    )
    asyncio.run(auto_link.sync_note_to_graph(n1["path"], defer_embed=True))
    asyncio.run(auto_link.sync_note_to_graph(n2["path"], defer_embed=True))

    fg = graph.export_graph(enriched=True)
    # 1) 绝不导出空白无名概念节点
    assert all(str(n.get("name") or "").strip() for n in fg["nodes"])
    assert not any(n["id"] == "c_empty_ghost" for n in fg["nodes"])

    # 2) 别名文件夹统一归并到规范学科族（数据库系统 / 信号处理）
    by_path = {n["path"]: n for n in fg["note_nodes"]}
    assert by_path[n1["path"]]["subject"] == "数据库系统"
    assert by_path[n2["path"]]["subject"] == "信号处理"

    # 3) 笔记节点与未创建双链均保留逻辑 created（绝不被 OS mtime 墙钟覆盖）
    assert by_path[n1["path"]]["created"] == "2026-11-15T09:00:00Z"
    ghost = next((u for u in fg["unresolved_links"] if u["name"] == "布隆过滤器实战"), None)
    assert ghost is not None
    assert ghost["created"] == "2026-11-15T09:00:00Z"
    assert ghost["subject"] == "数据库系统"


def test_08_overdue_goal_flags_relevant_recommendations_cross_insights_and_no_template_t1():
    """P07 W4-3 & P07-10: 过期目标语义清晰、推荐简介按概念过滤不串台、后端×信号处理跨科同构生效、去模板 T1 与禁裸双引号提示。"""
    from app.graph import graph
    from app.harness import prompts
    from app.learn import analytics, daily_plan

    today = config.logical_today()
    g_over = daily_plan.create_goal("已到期目标测试", target_date=(today - timedelta(days=3)).isoformat(), daily_minutes=60)
    assert g_over["days_remaining"] == -3
    assert g_over["is_overdue"] is True
    assert g_over["overdue_days"] == 3
    assert g_over["is_due_today"] is False

    g_today = daily_plan.create_goal("今日到期目标", target_date=today.isoformat(), daily_minutes=60)
    assert g_today["days_remaining"] == 0
    assert g_today["is_due_today"] is True
    assert g_today["is_overdue"] is False

    # 推荐简介按概念相关性过滤：即使历史概念 summary 串进了不相关 MySQL 摘录，vertical_extensions 也不串台输出
    c_anc = asyncio.run(graph.upsert_concept("消息队列削峰", subject="分布式与后端", status="learning"))
    db.update("concepts", "id", c_anc["id"], {"mastery": 0.6})
    c_tgt = asyncio.run(
        graph.upsert_concept(
            "Kafka泄洪策略",
            subject="分布式与后端",
            summary="MySQL 聚簇索引使用 InnoDB 主键 B+ 树组织磁盘数据页。",
            status="new",
        )
    )
    graph.add_link(c_anc["id"], c_tgt["id"], "extend", reason="", confirmed=True)
    exts = analytics.vertical_extensions(limit=6)
    kafka_ext = next((e for e in exts if e["target_concept"] == "Kafka泄洪策略"), None)
    assert kafka_ext is not None
    assert "MySQL" not in kafka_ext["cut_in_reason"] and "InnoDB" not in kafka_ext["cut_in_reason"]

    # 单学科仍诚实返回空列表
    assert analytics.cross_insights(limit=4) == []

    # 引入第二学科（信号处理）真实概念后，命中后端×信号处理真实双域同构原型
    c_sig = asyncio.run(graph.upsert_concept("低通抗混叠滤波", subject="信号处理", status="learning"))
    db.update("concepts", "id", c_sig["id"], {"mastery": 0.55})
    insights = analytics.cross_insights(limit=4)
    assert insights, "Expected backend x signal-processing cross-domain insight"
    assert any(
        {ins["domain_a"], ins["domain_b"]} == {"分布式与后端", "信号处理"}
        for ins in insights
    )

    # prompts 明确要求 quiz JSON 字符串内禁未转义英文双引号；lessons.py 元信息不再暴露内部“模板 T1”
    assert "未转义英文双引号" in prompts.BLOCK_SPEC_COMPACT
    from pathlib import Path
    lessons_src = (Path(__file__).resolve().parent.parent / "app" / "media" / "lessons.py").read_text(encoding="utf-8")
    assert "· 模板 {assembled.template}" not in lessons_src
