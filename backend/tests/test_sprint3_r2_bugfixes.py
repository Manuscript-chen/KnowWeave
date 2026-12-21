"""Sprint 3 · 第二轮实测核心硬伤（BE-1 ~ BE-8）全量隔离单元测试。"""
from __future__ import annotations

import asyncio
import hashlib
import json

import pytest


# ===================================================================== BE-1
def test_calc_floordiv_and_str_list():
    """BE-1：calculate 原生支持 // 整除与字符串形态列表，杜绝 FloorDiv 与 list.replace 崩溃。"""
    from app.harness import tools

    ctx = tools.ToolContext()
    out1 = asyncio.run(tools.execute("calculate", {"expression": "[32*1024//64, (32*1024//64)//4, log(128,2)]"}, ctx))
    assert "出错" not in out1 and "unsupported" not in out1
    assert "512" in out1 and "128" in out1 and "7" in out1

    out2 = asyncio.run(tools.execute("calculate", {"expression": "simplify([32*1024/64, log(64,2)])"}, ctx))
    assert "出错" not in out2 and "replace" not in out2
    assert "512" in out2 and "6" in out2

    # 直接调用 safe_sympy_expr 的 sequence-safe simplify 也不崩溃
    res_direct = tools.safe_sympy_expr("simplify([32*1024//64, log(64, 2)])")
    assert [int(x) for x in res_direct] == [512, 6]


def test_cot_leak_guard_retry_and_logic_chain_skip(monkeypatch):
    """BE-1：思考草稿外泄与未闭合围栏被自动拦截并静默纠偏重试，且绝不污染逻辑链 01 核心基石。"""
    from app.harness import agent, logic_chain, seed, sessions
    from app.providers import registry
    from app.providers.base import ChatRequest, Provider, Usage

    seed.seed()
    leaked_draft = (
        'prereq 指向"组相联地址划分中组数与路数的关系"。\n'
        "写回复。语言自然、全角标点、不用斜杠并列。\n\n```"
    )
    assert agent._looks_like_cot_leak(leaked_draft)[0] is True

    # 正常带闭合 ```prereq 块的充实教学回复绝不被误杀
    legit_reply = (
        "在 4 路组相联 Cache 中，总容量 32 KB、块大小 64 B 时，总块数为 512 块，每组 4 块共 128 组，"
        "因此主存地址按标记位、7 位组索引与 6 位块内偏移三段划分。\n\n"
        '```prereq\n{"missing": "Cache块内偏移", "prereqs": ["Cache块内偏移"], "current_topic": "组相联映射"}\n```'
    )
    assert agent._looks_like_cot_leak(legit_reply)[0] is False

    step_counter = {"n": 0}

    class LeakThenRecoverProvider(Provider):
        def __init__(self, model_cfg):
            self.model = model_cfg

        async def stream(self, req: ChatRequest):
            if req.purpose in ("chat", "tutor"):
                step_counter["n"] += 1
                txt = leaked_draft if step_counter["n"] == 1 else legit_reply
            else:
                txt = "组相联 Cache 地址划分"
            yield {"type": "text", "delta": txt}
            yield {"type": "usage", "usage": Usage(input=50, output=60)}
            yield {"type": "done", "stop_reason": "stop"}

    cfg = {
        "id": "m_cot_test",
        "name": "cot-test",
        "provider": "openai",
        "model": "qwen3.8-flash",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "context_window": 128000,
        "extra": "{}",
    }
    monkeypatch.setattr(registry, "make_provider", lambda model: LeakThenRecoverProvider(cfg))
    monkeypatch.setattr(agent, "llm_by_id", lambda model_id, task="chat": registry.LLM(cfg, task))

    sess = sessions.create_session("4路组相联 Cache 地址划分", mode="chat")

    async def _run():
        evs = []
        async for ev in agent.run_turn(sess["id"], "请推导 32KB、64B 块、4 路组相联 Cache 的地址划分"):
            evs.append(ev)
        return evs

    evs = asyncio.run(_run())
    assert step_counter["n"] == 2
    assert any(e.get("type") == "text_replace" and e.get("text") == "" for e in evs)

    ai_msgs = [m for m in sessions.list_messages(sess["id"]) if m["role"] == "assistant"]
    assert len(ai_msgs) == 1
    assert "写回复。语言自然" not in ai_msgs[0]["content"]
    assert "128 组" in ai_msgs[0]["content"]

    # 即便历史里残留草稿消息，logic_chain 也会直接过滤且摘要自然断句不腰斩词组
    sessions.add_message(sess["id"], "user", "第二轮测试草稿过滤？")
    sessions.add_message(sess["id"], "assistant", leaked_draft)
    dag = logic_chain.build_session_logic_dag(sess["id"])
    all_titles_sums = " ".join(f"{n['title']} {n['summary']}" for n in dag["nodes"])
    assert "写回复" not in all_titles_sums and "prereq 指向" not in all_titles_sums

    # 自然断句截断验证（长度 22 刚好落在“重新执行原指|令”中间，必须退回前一个逗号处自然收口，绝不腰斩）
    sample = "当缺页异常处理完成后，操作系统将重新执行原指令，并在页表中把有效位置一以便后续直接命中。"
    cut = logic_chain._truncate_natural(sample, 22)
    assert cut.endswith(("。", "…"))
    assert "重新执行原指" not in cut
    assert cut == "当缺页异常处理完成后…"


def test_delegate_subsession_uses_tutor_purpose_and_consistency_rule(monkeypatch):
    """BE-6/R2-10：独立解题子会话走 tutor 高预算档位并在系统提示中强制先算清再写结论。"""
    from app.harness import sessions, tools
    from app.providers import registry
    from app.providers.base import ChatRequest, Provider, Usage

    seen_reqs: list[ChatRequest] = []

    class CaptureProvider(Provider):
        def __init__(self, model_cfg):
            self.model = model_cfg

        async def stream(self, req: ChatRequest):
            seen_reqs.append(req)
            yield {"type": "text", "delta": "### 结论\nEAT = 270 ns\n### 依据\n按步计算得 270 ns。\n### 不确定处\n无"}
            yield {"type": "usage", "usage": Usage(input=30, output=40)}
            yield {"type": "done", "stop_reason": "stop"}

    cfg = {"id": "m_sub", "name": "sub", "provider": "openai", "model": "qwen3.8-flash", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "context_window": 128000, "extra": "{}"}
    monkeypatch.setattr(registry, "make_provider", lambda model: CaptureProvider(cfg))
    monkeypatch.setattr(registry, "llm_for", lambda task="chat": registry.LLM(cfg, task))

    parent = sessions.create_session("虚存计算", mode="chat")
    ctx = tools.ToolContext(session_id=parent["id"])
    out = asyncio.run(tools.execute("delegate_subsession", {"role": "solver", "task": "计算虚存 EAT"}, ctx))
    assert "270 ns" in out
    assert seen_reqs and seen_reqs[0].purpose == "tutor"
    assert "严禁" in (seen_reqs[0].system or "") and "自相矛盾" in (seen_reqs[0].system or "")


# ===================================================================== BE-2
def test_parse_json_preserves_latex_tab_escapes():
    """BE-2：util.parse_json 在 json.loads 前保护 \\to / \\text / \\frac / \\begin / \\right / \\neq，且不破坏普通 \\n。"""
    from app import util
    from app.harness import session_end

    raw_double = r'{"body": "步骤：$(0,0) \\to (0,1)$ 且 $\\text{EAT} = \\frac{1}{2} + \\sqrt{x}$\n下一行\nNext line\ntoday"}'
    raw_single = r'{"body": "步骤：$(0,0) \to (0,1)$ 且 $\text{EAT} = \frac{1}{2} + \sqrt{x}$\n下一行\nNext line\ntoday"}'

    p_double = util.parse_json(raw_double)
    p_single = util.parse_json(raw_single)
    assert isinstance(p_double, dict) and isinstance(p_single, dict)
    assert p_single["body"] == p_double["body"]
    assert r"\to" in p_single["body"]
    assert r"\text{EAT}" in p_single["body"]
    assert r"\frac{1}{2}" in p_single["body"]
    assert r"\sqrt{x}" in p_single["body"]
    assert "\n下一行\nNext line\ntoday" in p_single["body"]
    assert "\x09" not in p_single["body"]
    assert "\x0c" not in p_single["body"]
    assert "\x08" not in p_single["body"]

    # session_end._repair_and_parse_json 同等无损
    se_obj = session_end._repair_and_parse_json(raw_single)
    assert se_obj is not None and se_obj["body"] == p_double["body"]


def test_repair_corrupted_latex_control_chars():
    """BE-2：兜底清洗器可将公式内已损坏的 \\x09/\\x0c/\\x08/\\x0d 控制字符无损还原为 LaTeX 命令。"""
    from app import util
    from app.learn import exercises

    corrupted = "推导：$(0,0) \x09o (0,1)$，且 $\x09ext{EAT} = \x0crac{1}{2} + \x08eta$，矩阵 $\x08egin{matrix}1\\end{matrix}\x0dight)$。"
    fixed = util.repair_corrupted_latex_text(corrupted)
    assert r"\to" in fixed
    assert r"\text{EAT}" in fixed
    assert r"\frac{1}{2}" in fixed
    assert r"\beta" in fixed
    assert r"\begin{matrix}" in fixed
    assert r"\right)" in fixed
    assert "\x09" not in fixed and "\x0c" not in fixed and "\x08" not in fixed and "\x0d" not in fixed

    # exercises.add_question 写入时也会自动清洗受损控制字符
    q = exercises.add_question(
        None,
        stem="计算 $\x0crac{1}{2} \x09imes 4$ 且 $y = \x09ext{sqrt}(x)$",
        qtype="numeric",
        answer="2",
        explanation="由 $(0,0)\x09o(1,1)$ 可知",
    )
    assert r"\frac{1}{2}" in q["stem"] and r"\times" in q["stem"] and r"\text{sqrt}" in q["stem"]
    assert r"\to" in q["explanation"]


# ===================================================================== BE-3
def test_wrong_cause_prompt_includes_options_and_reasoning(client, monkeypatch):
    """BE-3：错因诊断完整传 A/B/C/D 选项原文与学生思路，并在 wrong_book.analysis 与 list_wrong 完整落库返回。"""
    from app.learn import exercises
    from app.providers import registry
    from app.providers.base import ChatRequest, Provider, Usage

    captured_prompts: list[str] = []

    class CaptureWrongLLM(Provider):
        def __init__(self, model_cfg):
            self.model = model_cfg

        async def stream(self, req: ChatRequest):
            captured_prompts.append((req.messages[-1].content if req.messages else "") + "\n" + (req.system or ""))
            payload = json.dumps(
                {"cause": "概念不清", "reason": "TLB 命中后直接得到物理帧号，只需 1 次访存（B），无需再查页表（C 错）。"},
                ensure_ascii=False,
            )
            yield {"type": "text", "delta": payload}
            yield {"type": "usage", "usage": Usage(input=40, output=40)}
            yield {"type": "done", "stop_reason": "stop"}

    cfg = {"id": "m_wc", "name": "wc", "provider": "openai", "model": "test", "base_url": "https://api.openai.com/v1", "context_window": 32000, "extra": "{}"}
    monkeypatch.setattr(registry, "make_provider", lambda model: CaptureWrongLLM(cfg))
    monkeypatch.setattr(exercises, "_llm", lambda: registry.LLM(cfg, "quiz"))

    q = exercises.add_question(
        None,
        stem="若 TLB 命中且页在主存中，完成一次访存共需访问主存几次？",
        qtype="choice",
        options=["0次", "1次", "2次", "3次"],
        answer="B",
        explanation="TLB 命中免查页表，直接访问数据所在主存 1 次。",
        concepts=["TLB"],
    )

    r = client.post(
        "/api/learn/grade",
        json={
            "question_id": q["id"],
            "answer": "C",
            "reasoning": "我以为 TLB 命中后还得再查一次主存页表",
        },
    )
    assert r.status_code == 200, r.text
    gdata = r.json()
    assert gdata["correct"] is False
    assert gdata["cause"] == "概念不清"
    assert "1 次访存" in gdata["reason"]

    # 验证 LLM 收到了全部 A/B/C/D 选项文案、标答原文、错选原文与学生思路
    assert captured_prompts
    p0 = captured_prompts[0]
    for expected_piece in ("A. 0次", "B. 1次", "C. 2次", "D. 3次", "B（1次）", "C（2次）", "我以为 TLB 命中后还得再查一次主存页表"):
        assert expected_piece in p0, f"missing {expected_piece!r} in prompt"

    # 验证 GET /api/learn/wrong 返回持久化错因、错选与思路
    wr = client.get("/api/learn/wrong")
    assert wr.status_code == 200
    items = wr.json()
    hit = next((x for x in items if x["question_id"] == q["id"]), None)
    assert hit is not None
    assert isinstance(hit["analysis"], dict)
    assert "1 次访存" in hit["analysis"]["reason"]
    assert hit["analysis"]["last_given"] == "C"
    assert hit["analysis"]["last_given_text"] == "C（2次）"
    assert hit["analysis"]["expected_text"] == "B（1次）"
    assert "主存页表" in hit["analysis"]["student_reasoning"]
    assert hit["last_given"] == "C"
    assert "1 次访存" in hit["reason"]


def test_duplicate_self_corrected_quiz_dedup():
    """BE-3：同条回复连贴两张自纠随堂题时自动删除前一张废题、保留修正后的最终随堂题。"""
    from app.harness.agent import _dedupe_self_corrected_quizzes

    dup_reply = (
        "先做一道随堂题检验：\n\n"
        '```quiz\n{"question": "4路组相联32KB Cache、块64B，组索引占几位？", "options": ["5位","6位","7位","8位"], "answer": 1, "explanation": "等等不对，512/4=128，我算错了，应是7位", "concept": "组相联"}\n```\n\n'
        "抱歉上面算错了，更正如下：\n\n"
        '```quiz\n{"question": "4路组相联32KB Cache、块64B，组索引占几位？", "options": ["5位","6位","7位","8位"], "answer": 2, "explanation": "512/4=128=2^7，选C（7位）。", "concept": "组相联"}\n```'
    )
    cleaned = _dedupe_self_corrected_quizzes(dup_reply)
    assert cleaned.lower().count("```quiz") == 1
    assert '"answer": 2' in cleaned
    assert "上面算错了" not in cleaned

    # 两道完全不同的正常题目绝不误删
    two_distinct = (
        '```quiz\n{"question": "TLB 命中需要几次访存？", "options": ["0","1","2","3"], "answer": 1, "explanation": "1次", "concept": "TLB"}\n```\n\n'
        '```quiz\n{"question": "改进型 CLOCK 优先淘汰哪类页面？", "options": ["(0,0)","(0,1)","(1,0)","(1,1)"], "answer": 0, "explanation": "(0,0)", "concept": "CLOCK"}\n```'
    )
    assert _dedupe_self_corrected_quizzes(two_distinct).lower().count("```quiz") == 2


# ===================================================================== BE-4
def test_practice_path_permission_hint():
    """BE-4：普通学习会话误调 read_project_file 读 practice/ 时保留 ERR_PROJECT_MODE_REQUIRED 并指路 read_user_file。"""
    from app.harness import sessions, tools

    sess = sessions.create_session("Cache 编码练习", mode="chat")
    pol, reason = tools.get_effective_policy(
        "read_project_file",
        mode="chat",
        args={"path": "practice/scratch.py"},
        session_id=sess["id"],
    )
    assert pol == "deny"
    assert reason is not None
    assert "ERR_PROJECT_MODE_REQUIRED" in reason
    assert "read_user_file" in reason

    ctx = tools.ToolContext(session_id=sess["id"], mode="chat")
    direct_out = asyncio.run(tools.execute("read_project_file", {"path": "practice/scratch.py"}, ctx))
    assert "ERR_PROJECT_MODE_REQUIRED" in direct_out and "read_user_file" in direct_out


# ===================================================================== BE-5
def test_idea_draft_subject_inference_and_tag_dedup(client):
    """BE-5：英语会话记一句想法自动推断学科为英语、目录为英语，并剥离“想法 · ”前缀防重复双标签。"""
    from app.harness import sessions

    sess = sessions.create_session("考研英语二长难句精读", mode="chat")
    r = client.post(
        f"/api/chat/sessions/{sess['id']}/message-draft",
        json={
            "title": "想法 · 长难句拆解",
            "body": "先抓主谓宾，再剥离倒装与定语从句。#长难句拆解",
            "folder": "",
            "subject": "",
            "is_idea": True,
        },
    )
    assert r.status_code == 200, r.text
    draft = r.json()
    pl = draft["payload"]
    assert pl["subject"] == "英语"
    assert pl["folder"] == "英语"
    assert pl["tags"] == ["长难句拆解"]
    assert not any("想法" in t for t in pl["tags"])


def test_accept_draft_folder_change_syncs_subject():
    """BE-5：草稿箱手动修改目录从 考研408 改为 政治马原 时，落盘 subject 同步修正且绝不污染 考研408 知识网。"""
    from app.graph import graph
    from app.harness import session_end, sessions
    from app.vault import store

    sess = sessions.create_session("马原辨析", mode="chat")
    dr = asyncio.run(
        session_end.create_message_draft(
            sess["id"],
            title="想法 · 矛盾关系与辩证否定",
            body="同一性与斗争性相互联结，辩证否定是扬弃。#矛盾关系与辩证否定",
            folder="考研408",
            subject="考研408",
            is_idea=True,
        )
    )
    res = asyncio.run(session_end.accept_draft(dr["id"], {"folder": "政治马原"}))
    note_path = res["note"]
    assert note_path.startswith("政治马原/")
    note = store.read_note(note_path)
    assert note is not None
    assert note["frontmatter"].get("subject") in ("政治", "政治马原")
    assert note["frontmatter"].get("subject") != "考研408"
    # 确认没有向 考研408 知识网新增政治概念
    c_408 = [c for c in graph.list_concepts(subject="考研408") if "矛盾" in c["name"]]
    assert c_408 == []


# ===================================================================== BE-6
def test_parking_status_open_done_all(client):
    """BE-6/R2-09：修复 /api/learn/parking 字符串 'open' 误判 True 导致 4 变 0 的 Bug。"""
    from app.learn import daily_plan

    p1 = daily_plan.add_parking("TLB 缺失处理", "稍后细看")
    daily_plan.add_parking("写回与写直达", "稍后对比")
    daily_plan.add_parking("分段与分页结合", "稍后梳理")
    daily_plan.add_parking("中断隐指令", "稍后巩固")
    p_done = daily_plan.add_parking("已完成项", "已讲透")
    daily_plan.done_parking(p_done["id"])

    r_default = client.get("/api/learn/parking")
    r_open = client.get("/api/learn/parking?status=open")
    r_done = client.get("/api/learn/parking?status=done")
    r_all = client.get("/api/learn/parking?status=all")

    assert r_default.status_code == 200 and len(r_default.json()) == 4
    assert r_open.status_code == 200 and len(r_open.json()) == 4
    assert all(it["done"] is False for it in r_open.json())
    assert r_done.status_code == 200 and len(r_done.json()) == 1 and r_done.json()[0]["id"] == p_done["id"]
    assert r_all.status_code == 200 and len(r_all.json()) == 5
    assert any(it["id"] == p1["id"] for it in r_open.json())


def test_multi_goal_budget_weighting_protects_primary(client, monkeypatch):
    """BE-6/R2-08 & R2-09：120 分钟主目标不被后建 30 分钟副目标抢占前排与 Hero，且响应附带 logical_now_iso。"""
    from app.graph import graph
    from app.learn import daily_plan

    monkeypatch.setenv("KW_SIM_NOW", "2026-12-21T15:00:00+08:00")

    a_names = ["虚拟内存地址翻译", "多级页表结构", "改进型CLOCK置换", "组相联Cache映射"]
    b_names = ["英语阅读定位词", "英语长难句主干", "马原矛盾同一性", "政治史纲时间轴"]
    a_ids = [asyncio.run(graph.upsert_concept(n, "操作系统" if i < 3 else "计算机组成原理", status="new"))["id"] for i, n in enumerate(a_names)]
    b_ids = [asyncio.run(graph.upsert_concept(n, "英语" if i < 2 else "政治", status="new"))["id"] for i, n in enumerate(b_names)]

    daily_plan.create_goal("考研408", target_date="2027-06-01", daily_minutes=120, concepts=a_ids)
    daily_plan.create_goal("英语二+政治", target_date="2027-06-01", daily_minutes=30, concepts=b_ids)

    r = client.get("/api/learn/plan?regenerate=true")
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["date"] == "2026-12-21"
    assert str(plan.get("logical_now_iso") or "").startswith("2026-12-21T15:00:00")
    assert "rollover_hour" in plan

    new_blocks = [b for b in plan["blocks"] if b.get("kind") == "new"]
    assert new_blocks
    # 1) 前排首位与主线 Hero 必须锚定在主目标（考研408）
    assert new_blocks[0]["concept_name"] in a_names
    anchor = daily_plan._resolve_today_anchor(plan["blocks"])
    assert anchor is not None and anchor["name"] in a_names
    assert (plan.get("mainline") or {}).get("topic") in a_names

    # 2) 副目标总时长严格 <= 30 分钟，绝不倒挂占满前 75 分钟
    b_blocks = [b for b in new_blocks if b.get("concept_name") in b_names]
    a_blocks = [b for b in new_blocks if b.get("concept_name") in a_names]
    assert len(a_blocks) >= 3
    assert len(b_blocks) >= 1  # 不饿死
    assert sum(int(b.get("minutes") or 0) for b in b_blocks) <= 30


# ===================================================================== BE-7
def test_discipline_inference_accuracy_and_twin_prevention():
    """BE-7：学科规则精准消歧（物理地址/LRU用栈/换序/行列遍历/EAT），且泛化容器概念升级不分裂双胞胎。"""
    from app.graph import graph
    from app.learn import daily_plan

    assert daily_plan._infer_discipline("逻辑地址到物理地址的翻译") == "操作系统"
    assert daily_plan._infer_discipline("LRU用栈实现") == "操作系统"
    assert daily_plan._infer_discipline("换序时判断左右边界") == "高等工程数学"
    assert daily_plan._infer_discipline("二维数组行列遍历命中率") == "计算机组成原理"
    assert daily_plan._infer_discipline("虚存有效访问时间 EAT") == "操作系统"
    assert daily_plan._infer_discipline("麦克斯韦电磁方程组") == "物理"

    # 泛化容器（考研408）已有同名概念，后续归入具体学科（政治）时直接合并升级，不造双胞胎
    c1 = asyncio.run(graph.upsert_concept("马原矛盾关系与辩证否定辨析", "考研408"))
    c2 = asyncio.run(graph.upsert_concept("马原矛盾关系与辩证否定辨析", "政治"))
    assert c1["id"] == c2["id"]
    assert c2["subject"] == "政治"
    all_same = [c for c in graph.list_concepts() if c["name"] == "马原矛盾关系与辩证否定辨析"]
    assert len(all_same) == 1


def test_delete_folder_move_to_root_syncs_cards_and_queue(client):
    """BE-7：非空删目录（move_to_root）与改名均在事务内同步 review_cards.ref_id 与 embed_backfill_queue。"""
    from app import db
    from app.learn import fsrs
    from app.rag import kb
    from app.vault import store

    store.write_note("综合笔记/虚存地址翻译.md", "# 虚存地址翻译\n页表与 TLB。\n")
    card = fsrs.new_card("card", "综合笔记/虚存地址翻译.md", "TLB 命中几次访存？", "1次")
    kb.enqueue_embed_backfill(note_paths=["综合笔记/虚存地址翻译.md"])

    # 先重命名目录测试同步
    r_ren = client.post("/api/notes/folders/rename", json={"old": "综合笔记", "new": "待整理目录"})
    assert r_ren.status_code == 200
    assert db.q1("SELECT ref_id FROM review_cards WHERE id=?", (card["id"],))["ref_id"] == "待整理目录/虚存地址翻译.md"
    assert "待整理目录/虚存地址翻译.md" in (db.get_setting("embed_backfill_queue") or {}).get("notes", [])
    assert "综合笔记/虚存地址翻译.md" not in (db.get_setting("embed_backfill_queue") or {}).get("notes", [])

    # 再安全删除目录移回根目录，确认零旧路径残留
    r_del = client.delete("/api/notes/folders", params={"folder": "待整理目录", "mode": "move_to_root"})
    assert r_del.status_code == 200
    assert db.q1("SELECT ref_id FROM review_cards WHERE id=?", (card["id"],))["ref_id"] == "虚存地址翻译.md"
    notes_q = (db.get_setting("embed_backfill_queue") or {}).get("notes", [])
    assert "虚存地址翻译.md" in notes_q
    assert all("待整理目录" not in p and "综合笔记" not in p for p in notes_q)


# ===================================================================== BE-8
def test_cold_tool_proxy_keeps_tool_specs_immutable(monkeypatch):
    """BE-8/R2-11：冷工具解锁与代理执行全程冻结顶层 tools 列表（SHA-256 100% 不变保 KV Cache），且不绕过权限拦截。"""
    from app.harness import agent, seed, sessions, tools
    from app.learn import daily_plan
    from app.providers import registry
    from app.providers.base import ChatRequest, Provider, ToolCall, Usage

    seed.seed()
    p_item = daily_plan.add_parking("TLB 缺失开销", "待讨论")
    tool_hashes: list[str] = []
    step_no = {"i": 0}

    class ColdToolProxyProvider(Provider):
        def __init__(self, model_cfg):
            self.model = model_cfg

        async def stream(self, req: ChatRequest):
            if req.purpose in ("chat", "tutor"):
                raw_tools = json.dumps(
                    [{"name": t.name, "desc": t.description, "params": t.parameters} for t in (req.tools or [])],
                    ensure_ascii=False,
                    sort_keys=True,
                )
                tool_hashes.append(hashlib.sha256(raw_tools.encode("utf-8")).hexdigest())
                step_no["i"] += 1
                if step_no["i"] == 1:
                    yield {"type": "tool_call", "call": ToolCall("c1", "discover_extra_tools", {"tool_name": "resolve_parking"})}
                elif step_no["i"] == 2:
                    yield {
                        "type": "tool_call",
                        "call": ToolCall("c2", "discover_extra_tools", {"tool_name": "resolve_parking", "arguments": {"keyword": "TLB"}}),
                    }
                elif step_no["i"] == 3:
                    # 顺带验证经由代理调用被禁止的项目读文件工具仍严格触发 deny 墙，绝不绕过
                    yield {
                        "type": "tool_call",
                        "call": ToolCall("c3", "discover_extra_tools", {"tool_name": "read_project_file", "arguments": {"path": "practice/a.py"}}),
                    }
                else:
                    yield {"type": "text", "delta": "已将 TLB 缺失开销从稍后查清单销账。"}
            else:
                yield {"type": "text", "delta": "销账测试"}
            yield {"type": "usage", "usage": Usage(input=30, output=20)}
            yield {"type": "done", "stop_reason": "stop"}

    cfg = {"id": "m_kv", "name": "kv", "provider": "openai", "model": "gpt-5", "base_url": "https://api.openai.com/v1", "context_window": 128000, "extra": "{}"}
    monkeypatch.setattr(registry, "make_provider", lambda model: ColdToolProxyProvider(cfg))
    monkeypatch.setattr(agent, "llm_by_id", lambda model_id, task="chat": registry.LLM(cfg, task))

    sess = sessions.create_session("销账测试", mode="chat")

    async def _run():
        evs = []
        async for ev in agent.run_turn(sess["id"], "把 TLB 那个暂缓问题标完成"):
            evs.append(ev)
        return evs

    evs = asyncio.run(_run())
    # 4 次连续 LLM 请求的 tools JSON 声明 SHA-256 100% 一致（零 KV Cache 击穿）
    assert len(tool_hashes) == 4
    assert len(set(tool_hashes)) == 1

    # 代理调用 resolve_parking 真正完成了销账
    assert all(x["id"] != p_item["id"] for x in daily_plan.list_parking(done=False))
    assert any(x["id"] == p_item["id"] for x in daily_plan.list_parking(done=True))

    # 代理调用被禁止的 read_project_file 严格被策略墙拦截
    deny_ev = next((e for e in evs if e.get("type") == "tool_result" and e.get("name") == "read_project_file"), None)
    assert deny_ev is not None and "ERR_PROJECT_MODE_REQUIRED" in deny_ev["result"]
