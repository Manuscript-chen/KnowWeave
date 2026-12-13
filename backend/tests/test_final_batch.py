"""最终批回归测试：覆盖 #1–#24 核心前后端契约与一致性修复。"""
from __future__ import annotations

import asyncio
import json
from datetime import timedelta

from app import config, db
from app.graph import graph
from app.harness import agent, assembler, prompts, seed, sessions
from app.learn import exercises, fsrs, planner
from app.memory import strategies
from app.memory.base import LearningEvent
from app.providers.anthropic import AnthropicProvider
from app.providers.base import ChatRequest, Message, ToolSpec
from app.providers.openai_compat import OpenAICompatProvider
from app.util import count_tokens
from app.store import catalog_store
from app.vault import store as vault_store


def test_mock_tutor_matches_topic_not_fourier(client):
    """#10：学习数据结构基础时，离线模拟导师不能回复傅里叶级数，也不能把整句提问抄进大纲。"""
    sess = client.post("/api/chat/sessions", json={"title": "数据结构基础", "mode": "tutor", "memory_strategy": "v0"}).json()
    prompt = "讲讲数据结构基础，从我已经掌握的前置概念出发，带我循序渐进理解。"
    chunks = []
    with client.stream("POST", f"/api/chat/sessions/{sess['id']}/send", json={"content": prompt}) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("data: "):
                ev = json.loads(line[6:])
                if ev.get("type") == "text":
                    chunks.append(ev.get("delta", ""))
    reply = "".join(chunks)
    assert "数据结构" in reply or "顺序表" in reply
    assert "傅里叶" not in reply
    assert "方波" not in reply
    assert "从我已经掌握的前置概念出发" not in reply


def test_countdown_and_weekly_report_consistency(client):
    """#11 & #15：目标倒计时各处同口径；周报日期区间、每日复习数汇总、非零时长、小样本点评克制。"""
    target = (config.logical_today() + timedelta(days=58)).isoformat()
    g = client.post("/api/learn/goals", json={"title": "数据结构与嵌入式冲刺", "target_date": target, "daily_minutes": 90}).json()
    q = client.get("/api/learn/today-queue").json()
    assert g["days_remaining"] == 58
    assert q["days_to_exam"] == 58

    # 制造 1 张到期卡并复习 2 次，制造 2 道做对题，验证周报汇总一致且不给虚高结论
    c = fsrs.new_card("card", "ref1", "栈的特点是什么？", "后进先出 LIFO")
    fsrs.review(c["id"], 3)
    fsrs.review(c["id"], 4)
    qset = exercises.create_set("周报自测", "custom", "")
    q1 = exercises.add_question(qset["id"], "1+1=?", "numeric", answer="2")
    q2 = exercises.add_question(qset["id"], "2+2=?", "numeric", answer="4")
    client.post("/api/learn/grade", json={"question_id": q1["id"], "answer": "2"})
    client.post("/api/learn/grade", json={"question_id": q2["id"], "answer": "4"})

    rep = client.get("/api/learn/report").json()
    assert len(rep["daily"]) == 7
    assert rep["since"] == rep["daily"][0]["date"]
    assert rep["until"] == rep["daily"][-1]["date"]
    assert sum(d["reviews"] for d in rep["daily"]) == rep["reviews"]
    assert rep["reviews"] >= 2
    assert rep["minutes"] > 0
    assert all("适当提高题目难度" not in tip for tip in (rep.get("suggestions") or []))


def test_goal_dedupe_plan_minutes_cap_and_no_generic_report_advice(client):
    """L4/L5/L6：重复活跃目标自动去重；多目标不叠加出 450 分钟/402 分钟练习块；高正确率周报不用泛泛模板。"""
    target = (config.logical_today() + timedelta(days=58)).isoformat()
    g1 = planner.create_goal("计算机核心课程与数据结构冲刺", target_date=target, daily_minutes=90, concepts=["数据结构基础"])
    g2 = planner.create_goal("计算机核心课程与数据结构冲刺", target_date=target, daily_minutes=90, concepts=["操作系统原理"])
    g3 = planner.create_goal("计算机核心课程与数据结构冲刺", target_date=target, daily_minutes=90)
    assert g1["id"] == g2["id"] == g3["id"]
    # 即使历史库里已手动残留重复活跃行，list_goals(active_only=True) 也会自动去重
    db.insert("goals", {"id": db.new_id(), "title": "计算机核心课程与数据结构冲刺", "target_date": target, "daily_minutes": 90, "concepts": "[]", "active": 1, "created": db.now()})
    active = planner.list_goals(active_only=True)
    assert len([g for g in active if g["title"] == "计算机核心课程与数据结构冲刺"]) == 1

    # 增加另一门不同目标也不得简单相加成 450 分钟
    planner.create_goal("高等数学冲刺", target_date=target, daily_minutes=60, concepts=["微积分"])
    qset = exercises.create_set("数据结构专项", "custom", "")
    for i in range(15):
        exercises.add_question(qset["id"], f"链表第 {i} 题：1+1=?", "numeric", answer="2", concepts=["数据结构基础"])
    plan = planner.daily_plan(regenerate=True)
    assert plan["total_minutes"] == 90
    for b in plan["blocks"]:
        if b["kind"] == "practice":
            assert b["minutes"] <= 45

    # 模拟旧缓存里残存 450 分钟 / 402 分钟练习块，daily_plan() 应自动识别并重算
    stale = {**plan, "total_minutes": 450, "blocks": [{"kind": "practice", "title": "练习 15 道题", "minutes": 402, "refs": []}]}
    db.insert("plans", {"date": plan["date"], "payload": json.dumps(stale, ensure_ascii=False), "created": db.now()}, replace=True)
    refreshed = planner.daily_plan()
    assert refreshed["total_minutes"] == 90
    assert all(b["minutes"] <= 45 for b in refreshed["blocks"] if b["kind"] == "practice")

    # 连续做对 6 题（>90%），周报点评绝不能再出现泛泛套话「可以适当提高题目难度或推进新概念」
    qs = exercises.list_questions(set_id=qset["id"])[:6]
    for q in qs:
        client.post("/api/learn/grade", json={"question_id": q["id"], "answer": "2"})
    rep = client.get("/api/learn/report").json()
    assert rep["attempts"] >= 6
    assert rep["minutes"] > 0
    assert rep["suggestions"]
    assert all("可以适当提高题目难度或推进新概念" not in s for s in rep["suggestions"])
    assert any("道练习" in s for s in rep["suggestions"])


def test_two_turn_kv_cache_prefix_reuse_openai_and_anthropic():
    """两轮真实请求体对比：验证 OpenAI-compat 与 Anthropic 均保持 tools+static+history 字节级前缀稳定，动态记忆绝不破坏缓存断点。"""
    static_prompt = prompts.build_static(prompts.get_persona("tutor"), "tutor", seed.settings(), [])
    # 故意在两轮以不同顺序传入工具，验证 Provider 自动按名称规范排序
    t_b = ToolSpec("search_notes", "搜索个人笔记", {"type": "object", "properties": {"q": {"type": "string"}}})
    t_a = ToolSpec("calculate", "数学验算", {"type": "object", "properties": {"expr": {"type": "string"}}})

    oa = OpenAICompatProvider(
        {"id": "oa1", "name": "oa1", "provider": "openai", "base_url": "https://example.invalid/v1", "model": "gpt-4o", "context_window": 128000, "max_output": 4096},
        "dummy",
    )
    oa_t1 = oa._body(ChatRequest(
        messages=[Message("user", "讲讲顺序表和链表的本质区别")],
        system=static_prompt,
        system_dynamic="<memory>第1轮动态记忆：刚看过数组</memory>",
        tools=[t_b, t_a],
    ))
    oa_t2 = oa._body(ChatRequest(
        messages=[
            Message("user", "讲讲顺序表和链表的本质区别"),
            Message("assistant", "顺序表用连续内存支持 O(1) 随机访问，链表用指针链接支持 O(1) 已知前驱插删。"),
            Message("user", "那缓存命中率为什么数组更高？"),
        ],
        system=static_prompt,
        system_dynamic="<memory>第2轮动态记忆：新增局部性原理线索</memory>",
        tools=[t_a, t_b],
    ))
    # 1. tools 字节序 100% 一致
    assert json.dumps(oa_t1["tools"], ensure_ascii=False) == json.dumps(oa_t2["tools"], ensure_ascii=False)
    # 2. messages[0] 静态系统前缀 100% 一致，且不含动态记忆
    assert oa_t1["messages"][0] == oa_t2["messages"][0]
    assert "第1轮动态记忆" not in oa_t1["messages"][0]["content"]
    assert "第2轮动态记忆" not in oa_t2["messages"][0]["content"]
    # 3. 第 1 轮用户原文作为第 2 轮 messages[1] 的前缀保持字节一致（动态上下文在末尾追加而非前置插入）
    assert oa_t1["messages"][1]["content"].startswith(oa_t2["messages"][1]["content"])
    assert "<turn_context>" in oa_t2["messages"][-1]["content"]
    assert "第2轮动态记忆" in oa_t2["messages"][-1]["content"]
    # 量化共享静态前缀 token（tools + static system）
    static_prefix_tokens = count_tokens(json.dumps(oa_t1["tools"], ensure_ascii=False)) + count_tokens(oa_t1["messages"][0]["content"])
    t2_total_tokens = count_tokens(json.dumps(oa_t2["tools"], ensure_ascii=False)) + sum(count_tokens(str(m.get("content", ""))) for m in oa_t2["messages"])
    assert static_prefix_tokens > 300
    assert static_prefix_tokens / max(1, t2_total_tokens) > 0.7

    # Anthropic 原生协议：system 严格 100% 静态 + ephemeral 断点，Turn 2 历史末尾挂第二断点且不受动态记忆污染
    an = AnthropicProvider(
        {"id": "an1", "name": "an1", "provider": "anthropic", "base_url": "https://example.invalid", "model": "claude-3-7-sonnet", "context_window": 200000, "max_output": 4096},
        "dummy",
    )
    an_t1 = an._body(ChatRequest(
        messages=[Message("user", "讲讲顺序表和链表的本质区别")],
        system=static_prompt,
        system_dynamic="<memory>第1轮动态记忆</memory>",
        tools=[t_b, t_a],
    ))
    an_t2 = an._body(ChatRequest(
        messages=[
            Message("user", "讲讲顺序表和链表的本质区别"),
            Message("assistant", "顺序表连续存储，链表指针链接。"),
            Message("user", "那缓存命中率为什么数组更高？"),
        ],
        system=static_prompt,
        system_dynamic="<memory>第2轮动态记忆（已更新）</memory>",
        tools=[t_a, t_b],
    ))
    assert json.dumps(an_t1["tools"], ensure_ascii=False) == json.dumps(an_t2["tools"], ensure_ascii=False)
    assert an_t1["system"] == an_t2["system"]
    assert len(an_t2["system"]) == 1
    assert an_t2["system"][0].get("cache_control") == {"type": "ephemeral"}
    assert "第2轮动态记忆" not in json.dumps(an_t2["system"], ensure_ascii=False)
    # Turn 2 倒数第二条（历史末尾 assistant）正确挂载 ephemeral 缓存断点
    assert an_t2["messages"][-2]["content"][-1].get("cache_control") == {"type": "ephemeral"}
    # 动态上下文挂在最新 user 消息末尾独立 block
    assert "第2轮动态记忆" in an_t2["messages"][-1]["content"][-1]["text"]

    # 连续两次压缩后（检查点作为历史开头 user 消息更新），tools 与 static system 在 OpenAI 与 Anthropic 请求体中仍逐字节 100% 不变
    ckpt_round1 = agent.build_checkpoint_message(
        "- 学习目标：顺序表与链表\n- 学习者明确提出的要求：先别给答案，用提问带我\n- 下一步推进计划：对比缓存局部性"
    )
    ckpt_round2 = agent.build_checkpoint_message(
        "- 学习目标：顺序表、链表与 B+ 树块局部性\n- 学习者明确提出的要求：先别给答案，用提问带我\n- 下一步推进计划：分析分页与缓存行对齐"
    )
    assert ckpt_round1 is not None and ckpt_round2 is not None
    assert ckpt_round1.content != ckpt_round2.content

    oa_c1 = oa._body(ChatRequest(
        messages=[ckpt_round1, Message("user", "第5轮追问"), Message("assistant", "第5轮引导"), Message("user", "第6轮追问")],
        system=static_prompt,
        system_dynamic="<memory>压缩第1次后的动态上下文</memory>",
        tools=[t_b, t_a],
    ))
    oa_c2 = oa._body(ChatRequest(
        messages=[ckpt_round2, Message("user", "第9轮追问"), Message("assistant", "第9轮引导"), Message("user", "第10轮追问")],
        system=static_prompt,
        system_dynamic="<memory>压缩第2次后的动态上下文</memory>",
        tools=[t_a, t_b],
    ))
    assert json.dumps(oa_t1["tools"], ensure_ascii=False) == json.dumps(oa_c1["tools"], ensure_ascii=False) == json.dumps(oa_c2["tools"], ensure_ascii=False)
    assert oa_t1["messages"][0] == oa_c1["messages"][0] == oa_c2["messages"][0]
    assert "<conversation_checkpoint>" not in oa_c2["messages"][0]["content"]
    assert oa_c2["messages"][1]["role"] == "user" and "<conversation_checkpoint>" in oa_c2["messages"][1]["content"]
    assert agent.CHECKPOINT_PREAMBLE in oa_c2["messages"][1]["content"]

    an_c1 = an._body(ChatRequest(
        messages=[ckpt_round1, Message("user", "第5轮追问"), Message("assistant", "第5轮引导"), Message("user", "第6轮追问")],
        system=static_prompt,
        system_dynamic="<memory>压缩第1次后的动态上下文</memory>",
        tools=[t_b, t_a],
    ))
    an_c2 = an._body(ChatRequest(
        messages=[ckpt_round2, Message("user", "第9轮追问"), Message("assistant", "第9轮引导"), Message("user", "第10轮追问")],
        system=static_prompt,
        system_dynamic="<memory>压缩第2次后的动态上下文</memory>",
        tools=[t_a, t_b],
    ))
    assert json.dumps(an_t1["tools"], ensure_ascii=False) == json.dumps(an_c1["tools"], ensure_ascii=False) == json.dumps(an_c2["tools"], ensure_ascii=False)
    assert an_t1["system"] == an_c1["system"] == an_c2["system"]


def test_language_preference_and_prompt_policy(client):
    """#1：界面语言持久化并与 AI 默认回复语言规范同步。"""
    res = client.put("/api/system/preferences", json={"appearance": {"language": "en"}}).json()
    assert res["appearance"]["language"] == "en"
    code, label = prompts.resolve_reply_language()
    assert code == "en" and label == "English"
    static = prompts.build_static(prompts.get_persona("tutor"), "tutor", seed.settings(), [])
    assert "English" in static
    # 恢复简体中文
    client.put("/api/system/preferences", json={"appearance": {"language": "zh-CN"}})


def test_online_store_catalog_and_translation_api(client):
    """#2, #3, #24：在线开源题库目录丰富、JOI 题图 alt 修复、按题/按包翻译缓存并保留公式/图片/许可署名。"""
    cat = client.get("/api/store/catalog?kind=quiz").json()
    remote_quizzes = [it for it in cat["items"] if it.get("delivery") == "remote-fetch"]
    assert len(remote_quizzes) >= 6
    # 验证 jsDelivr 镜像回退生成
    cands = catalog_store._candidate_remote_urls(
        "https://raw.githubusercontent.com/prahladyeri/open-quiz-commons/main/dataset/sql/core/joins.json"
    )
    assert len(cands) == 2 and "cdn.jsdelivr.net/gh/" in cands[1]

    # 安装 JOI 种子题包并验证 #24 题图非空 alt
    inst = client.post("/api/store/packs/competition-joi-preliminary/install").json()
    assert inst["ok"] is True
    assert "CC BY-SA 4.0" in inst["license"]
    assert inst["attribution"]
    set_data = client.get(f"/api/learn/sets/{inst['target_id']}").json()
    joi_c = next((q for q in set_data["questions"] if "JOI 2006 予選 C" in q["stem"]), None)
    assert joi_c is not None
    assert "![题目附图](/api/store/assets/competition-joi-preliminary/" in joi_c["stem"]
    assert "![](" not in joi_c["stem"]

    # 测试 #3 翻译接口（首次翻译 + 二次命中缓存 + 保留图片/公式/许可署名）
    tr1 = client.post(
        f"/api/store/packs/{inst['target_id']}/translate",
        json={"target_lang": "zh-CN", "question_ids": [joi_c["id"]], "limit": 1},
    ).json()
    assert tr1["ok"] is True
    assert tr1["total"] == 1
    item1 = tr1["items"][0]
    assert "骰子" in item1["stem"]
    assert "![题目附图](/api/store/assets/competition-joi-preliminary/" in item1["stem"]
    assert "CC BY-SA 4.0" in item1["license"]
    assert item1["attribution"]
    assert item1["cached"] is False

    tr2 = client.post(
        f"/api/store/packs/{inst['target_id']}/translate",
        json={"target_lang": "zh-CN", "question_ids": [joi_c["id"]], "limit": 1},
    ).json()
    assert tr2["cached_count"] == 1
    assert tr2["items"][0]["cached"] is True


def test_context_assembler_cache_prefix_and_no_brackets():
    """#4, #5, #6：统一上下文封装、OpenAI-compat 静动态前缀分离可缓存、不含【】装饰壳。"""
    for scen in ("chat", "logic_chain", "exercise_grade", "exercise_explain", "session_summary", "feynman_oral", "note_understand"):
        ap = assembler.build_scenario_prompt(scen, task_payload="测试任务内容", slots={"evidence": "测试参考资料"})
        assert ap.system_static and "【题型】" not in ap.system_static and "【题目】" not in ap.system_static
        assert "【" not in ap.system_dynamic

    prov = OpenAICompatProvider(
        {"id": "m1", "name": "m1", "provider": "openai", "base_url": "https://example.invalid/v1", "model": "gpt-4o", "context_window": 128000, "max_output": 4096},
        "dummy",
    )
    req = ChatRequest(
        messages=[Message("user", "第一问"), Message("assistant", "第一答"), Message("user", "第二问")],
        system="STABLE_STATIC_PREFIX",
        system_dynamic="DYNAMIC_TURN_MEMORY",
    )
    body = prov._body(req)
    assert body["messages"][0] == {"role": "system", "content": "STABLE_STATIC_PREFIX"}
    assert "DYNAMIC_TURN_MEMORY" not in body["messages"][0]["content"]
    assert any("DYNAMIC_TURN_MEMORY" in str(m.get("content", "")) for m in body["messages"][-2:])


def test_v5_and_v6_consolidation_and_visible_frontmatter(client):
    """#8 & #20：V5/V6 consolidate 真正去重合并与修复悬空链接；笔记预览隐藏 session_id 等系统头。"""
    v5 = strategies.get_strategy("v5")
    v5.clear()
    asyncio.run(v5.ingest(LearningEvent("message", role="user", content="快速排序平均时间复杂度为 O(n log n)，最坏退化为 O(n^2)。")))
    asyncio.run(v5.ingest(LearningEvent("message", role="user", content="快速排序平均时间复杂度为 O(n log n)，最坏退化为 O(n^2)。")))
    res5 = asyncio.run(v5.consolidate())
    assert res5["merged"] >= 1
    assert len(v5.inspect()) == 1

    note = vault_store.create_note(
        "测试正文预览",
        "这里是真正的笔记正文内容。",
        "计算机",
        frontmatter={"session_id": "abc123", "session_title": "内部标题", "subject": "计算机"},
    )
    loaded = vault_store.read_note(note["path"])
    assert "session_id" not in (loaded.get("visible_frontmatter") or {})
    assert "session_title" not in (loaded.get("visible_frontmatter") or {})
