"""全站一致性后端改造、学习画像摘要 API 与 P02-1..P02-4 缺陷打包专项隔离测试。"""
from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient

from app import config, db
from app.main import app


def _collect_events(gen_factory):
    async def _run():
        return [ev async for ev in gen_factory()]

    return asyncio.run(_run())


def test_01_interaction_floating_ball_default_false_and_roundtrip():
    """表 A/D: interaction.floating_ball 默认为 False（老存档向后兼容），支持增量开启与持久化往返。"""
    client = TestClient(app)
    g0 = client.get("/api/system/preferences")
    assert g0.status_code == 200
    assert g0.json()["interaction"]["floating_ball"] is False

    # 模拟老存档缺 floating_ball 键
    saved = db.get_setting("user_preferences", {}) or {}
    if isinstance(saved.get("interaction"), dict):
        saved["interaction"].pop("floating_ball", None)
        db.set_setting("user_preferences", saved)
    g_compat = client.get("/api/system/preferences").json()
    assert g_compat["interaction"]["floating_ball"] is False

    r_on = client.put("/api/system/preferences", json={"interaction": {"floating_ball": True}})
    assert r_on.status_code == 200
    assert r_on.json()["interaction"]["floating_ball"] is True
    assert client.get("/api/system/preferences").json()["interaction"]["floating_ball"] is True


def test_02_profile_summary_empty_and_populated_offline_zh_en_and_cache():
    """§5.2: GET /api/learn/profile-summary 支持空态/填充态、中英自然语言、零直角引号与 kv_store 指纹缓存。"""
    from app.graph import graph
    from app.learn import daily_plan, learner

    client = TestClient(app)
    # 1) 空态诚实引导（绝不编造虚假成绩或科目）
    r_empty = client.get("/api/learn/profile-summary")
    assert r_empty.status_code == 200
    d_empty = r_empty.json()
    assert d_empty["ok"] is True
    assert d_empty["is_empty"] is True
    assert d_empty["memory_enabled"] is True
    assert set(d_empty["sections"].keys()) == {
        "overview",
        "study_style",
        "current_focus",
        "explanation_prefs",
        "weak_spots",
    }
    for v in d_empty["sections"].values():
        assert isinstance(v, str) and v.strip()
        assert "「" not in v and "」" not in v

    # 2) 写入真实画像、目标、习惯、记忆与薄弱概念
    learner.update_profile({
        "name": "小陈",
        "stage": "undergrad",
        "grade": "大三",
        "major": "计算机科学与技术",
        "learning_tracks": ["操作系统", "计算机组成原理"],
        "daily_minutes": 75,
    })
    daily_plan.create_goal("408 核心基础打牢", target_date="2026-12-20", daily_minutes=75)
    learner.adapt_habit_rule(
        subject="操作系统",
        text="讲页表和虚存时先画地址拆分示例再推公式",
        origin="manual",
        respect_auto_toggle=False,
    )
    db.insert(
        "memory_items",
        {
            "id": db.new_id(),
            "strategy": "v6",
            "kind": "core",
            "key": "用户|目标|408",
            "content": "用户 重点关注 虚拟内存与写回法脏位",
            "importance": 0.9,
            "created": db.now(),
            "updated": db.now(),
        },
    )
    c_weak = asyncio.run(graph.upsert_concept("多级页表寻址", subject="操作系统", status="learning"))
    db.update("concepts", "id", c_weak["id"], {"mastery": 0.38})

    # 3) 中文摘要 + 缓存命中验证
    r1 = client.get("/api/learn/profile-summary?lang=zh-CN")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["ok"] is True
    assert d1["is_empty"] is False
    assert d1["source_counts"]["goals"] >= 1
    assert d1["source_counts"]["memories"] >= 1
    assert d1["source_counts"]["habits"] >= 1
    assert d1["source_counts"]["weak_concepts"] >= 1
    assert any(wc["name"] == "多级页表寻址" for wc in d1["weak_concepts"])
    assert "408 核心基础打牢" in d1["sections"]["current_focus"]
    assert "多级页表寻址" in d1["sections"]["weak_spots"]
    for v in d1["sections"].values():
        assert "「" not in v and "」" not in v

    # 指纹未变直接命中缓存（updated_at 完全一致）
    r2 = client.get("/api/learn/profile-summary?lang=zh-CN")
    assert r2.status_code == 200
    assert r2.json()["updated_at"] == d1["updated_at"]

    # 4) 英文模式零中文泄露（不含系统模板中文）
    r_en = client.get("/api/learn/profile-summary?lang=en")
    assert r_en.status_code == 200
    d_en = r_en.json()
    assert d_en["ok"] is True
    assert "minutes per day" in d_en["sections"]["overview"]
    assert "Active goals" in d_en["sections"]["current_focus"]


def test_03_profile_summary_respects_memory_privacy_toggle():
    """§5.2: 关闭 reference_saved_memories 后，GET 摘要不读取 memory_items，POST 记忆写入被温和拦截。"""
    client = TestClient(app)
    db.insert(
        "memory_items",
        {
            "id": db.new_id(),
            "strategy": "v6",
            "kind": "core",
            "key": "用户|秘密|绝密记忆",
            "content": "绝密背景XYZ：只在记忆开启时可见",
            "importance": 0.95,
            "created": db.now(),
            "updated": db.now(),
        },
    )
    client.put(
        "/api/system/preferences",
        json={"teaching_style": {"reference_saved_memories": False, "reference_chat_history": False}},
    )

    r_sum = client.get("/api/learn/profile-summary?refresh=true")
    assert r_sum.status_code == 200
    d = r_sum.json()
    assert d["memory_enabled"] is False
    assert d["chat_history_enabled"] is False
    assert d["source_counts"]["memories"] == 0
    assert "绝密背景XYZ" not in json.dumps(d["sections"], ensure_ascii=False)

    before_cnt = db.q1("SELECT COUNT(*) AS n FROM memory_items")["n"]
    r_upd = client.post(
        "/api/learn/profile-summary/update",
        json={"instruction": "记住我现在开始准备数字信号处理", "lang": "zh-CN"},
    )
    assert r_upd.status_code == 200
    body = r_upd.json()
    assert body["ok"] is True
    assert "关闭" in body["reply"] or "未写入" in body["reply"]
    after_cnt = db.q1("SELECT COUNT(*) AS n FROM memory_items")["n"]
    assert after_cnt == before_cnt


def test_04_profile_summary_update_validation_errors_and_multi_mutation_and_qa_only():
    """§5.2: 校验空串/超长英文错误码、变更前存快照、组合更新（目标+习惯+遗忘）与纯问答零写库。"""
    from app.learn import daily_plan, learner

    client = TestClient(app)
    # 1) 错误码校验（零中文 raise）
    r_empty = client.post("/api/learn/profile-summary/update", json={"instruction": "   "})
    assert r_empty.status_code == 400
    assert r_empty.json().get("error_code") == "ERR_LEARN_SUMMARY_INPUT_EMPTY"

    r_long = client.post("/api/learn/profile-summary/update", json={"instruction": "长" * 1005})
    assert r_long.status_code == 400
    assert r_long.json().get("error_code") == "ERR_LEARN_SUMMARY_INPUT_TOO_LONG"

    # 2) 预先植入旧目标与旧记忆（概率论）
    daily_plan.create_goal("考研数学一", daily_minutes=60)
    old_mem_id = db.new_id()
    db.insert(
        "memory_items",
        {
            "id": old_mem_id,
            "strategy": "v6",
            "kind": "triple",
            "key": "用户|备考|概率论",
            "content": "用户 备考 概率论与数理统计",
            "importance": 0.8,
            "created": db.now(),
            "updated": db.now(),
        },
    )

    # 3) 组合指令更新：改考数学二 + 以后推导别跳步 + 不用再提概率论
    r_mut = client.post(
        "/api/learn/profile-summary/update",
        json={"instruction": "下周改考数学二了，以后推导别跳步，不用再提概率论", "lang": "zh-CN"},
    )
    assert r_mut.status_code == 200
    d_mut = r_mut.json()
    assert d_mut["ok"] is True
    assert "「" not in d_mut["reply"] and "」" not in d_mut["reply"]
    kinds = {c["kind"] for c in d_mut["applied_changes"]}
    assert {"goal_update", "habit_upsert", "memory_forget"}.issubset(kinds)
    assert "summary" in d_mut and d_mut["summary"]["ok"] is True

    # 核实数据库真实落盘：目标已更新、习惯已新增、旧概率论记忆已软归档、且保存了更新前快照
    goals = daily_plan.list_goals(active_only=True)
    assert any("数学二" in g["title"] for g in goals)
    rules = learner.normalize_habit_rules((learner.get_profile().get("prefs") or {}).get("rules") or [])
    assert any("推导别跳步" in r["text"] and r.get("enabled") for r in rules)
    old_row = db.q1("SELECT valid_to FROM memory_items WHERE id=?", (old_mem_id,))
    assert old_row and old_row.get("valid_to") is not None
    snaps = db.q("SELECT id, reason FROM profile_snapshots")
    assert len(snaps) >= 1

    # 4) 纯问答不写库（applied_changes == []）
    mem_cnt_before = db.q1("SELECT COUNT(*) AS n FROM memory_items")["n"]
    r_qa = client.post(
        "/api/learn/profile-summary/update",
        json={"instruction": "你觉得我最近哪块最弱？", "lang": "zh-CN"},
    )
    assert r_qa.status_code == 200
    d_qa = r_qa.json()
    assert d_qa["ok"] is True
    assert d_qa["applied_changes"] == []
    assert d_qa["reply"].strip()
    assert db.q1("SELECT COUNT(*) AS n FROM memory_items")["n"] == mem_cnt_before


def test_05_p02_1_manage_skill_emits_skills_updated_sse_direct_and_proxy_and_archived_filter(monkeypatch):
    """P02-1: 无论直调还是经 discover_extra_tools 代理调用 manage_skill，均发 SSE skills_updated；GET /api/harness/skills 默认过滤归档并返回元字段。"""
    from app.harness import agent, context as ctxeng, protocol, replay, seed, sessions

    seed.seed()
    ctxeng.invalidate_all()

    cap = replay.ReplayCaptureProvider([
        {
            "tool_calls": [
                {
                    "id": "tc_proxy_sk",
                    "name": "discover_extra_tools",
                    "arguments": {
                        "tool_name": "manage_skill",
                        "arguments": {
                            "action": "create",
                            "skill_id": "circuit_kcl_fast",
                            "name": "电路节点法速算",
                            "description": "按节点电压法三步列方程",
                            "instructions": "1. 选参考节点；2. 列 KCL 方程；3. 代入数值验算。",
                            "trigger": "节点电压法|KCL",
                        },
                    },
                }
            ]
        },
        {"assistant": "已为你记下这套电路节点法速算流程，以后遇到同类题目会直接套用。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(title="技能热刷验证", mode="chat", memory_strategy="v0")
    evs = _collect_events(lambda: agent.run_turn(sess["id"], "帮我把节点电压法三步总结成一个技能"))
    assert any(e.get("type") == "skills_updated" for e in evs)

    client = TestClient(app)
    r_active = client.get("/api/harness/skills")
    assert r_active.status_code == 200
    rows = r_active.json()
    created = next((s for s in rows if s["name"] == "电路节点法速算"), None)
    assert created is not None
    assert "origin" in created and "status" in created and "use_count" in created and "last_used" in created
    assert created["status"] == "active"

    # 归档该技能后，默认列表自动隐藏，传 include_archived=true 时可见
    arch_res = protocol.manage_skill_action("archive", skill_id=created["id"])
    assert arch_res["ok"] is True

    rows_after = client.get("/api/harness/skills").json()
    assert not any(s["id"] == created["id"] for s in rows_after)

    rows_all = client.get("/api/harness/skills?include_archived=true").json()
    arch_row = next((s for s in rows_all if s["id"] == created["id"]), None)
    assert arch_row is not None and arch_row["status"] == "archived"


def test_06_p02_2_parser_indented_blockquote_fences_and_code_directive_hex_tag_filter():
    """P02-2: 缩进/引用嵌套代码块内的 #define/#include/#pragma 不入标签，裸预处理器词与 6/8 位十六进制色值被拦截，合法标签保留。"""
    from app.vault import parser

    md = (
        "---\n"
        "title: 嵌入式C宏与颜色\n"
        "---\n\n"
        "1. 列表内缩进代码块：\n"
        "    ```c\n"
        "    #include <stdio.h>\n"
        "    #define MAX_LEN 128\n"
        "    #pragma once\n"
        "    #ifdef DEBUG\n"
        "    #endif\n"
        "    ```\n\n"
        "> 引用块内代码：\n"
        "> ```cpp\n"
        "> #define PI 3.14159\n"
        "> #undef PI\n"
        "> ```\n\n"
        "正文里偶尔出现裸词 #define #include #pragma 与色值 #ff5733 #1a2b3c4d，\n"
        "但真正的学习标签 #嵌入式/寄存器 #C语言 #脏位(Dirty Bit) 与纯英文词 #facade 应完整保留。\n"
    )
    parsed = parser.parse_markdown(md, path="嵌入式/C宏.md")
    tags = parsed["tags"]
    tag_lows = {t.casefold() for t in tags}
    for bad in ("define", "include", "pragma", "ifdef", "endif", "undef", "ff5733", "1a2b3c4d"):
        assert bad not in tag_lows, f"Unexpected polluted tag {bad} in {tags}"
    assert "嵌入式/寄存器" in tags
    assert "C语言" in tags
    assert "脏位(Dirty Bit)" in tags
    assert "facade" in tag_lows


def test_07_p02_3_curator_strips_subject_suffix_and_avoids_glued_vocab(monkeypatch):
    """P02-3: 词表提示不粘连 (学科)，且 AI 返回带冗余 (学科)/[学科:...] 后缀的推荐标签时自动剥离归一化。"""
    from app.graph import curator, graph
    from app.providers import registry
    from app.vault import store

    c1 = asyncio.run(graph.upsert_concept("页表", subject="操作系统", status="learning"))
    c2 = asyncio.run(graph.upsert_concept("快表TLB", subject="操作系统", status="learning"))
    note = store.create_note("虚存寻址笔记", "页表与快表 TLB 共同完成虚拟地址到物理地址转换。", folder="操作系统")

    captured_prompts: list[str] = []

    class _FakeLLM:
        async def json(self, prompt, **kwargs):
            captured_prompts.append(prompt)
            return {
                "matched_tags": ["#页表(操作系统)", "快表TLB [学科:操作系统]", "页表（综合）"],
                "new_tags": ["#缺页中断(操作系统)", "多级页表 [学科:操作系统]", "脏位(Dirty Bit)"],
                "suggested_links": [
                    {"from": "页表(操作系统)", "to": "快表TLB [学科:操作系统]", "type": "extend", "reason": "加速查表"}
                ],
            }

    monkeypatch.setattr(registry, "llm_for", lambda *a, **kw: _FakeLLM())

    res = asyncio.run(curator.suggest_tags_and_links_for_note(note["path"]))
    assert captured_prompts
    assert "[学科:操作系统]" in captured_prompts[0]
    assert "#页表(操作系统)" not in captured_prompts[0]
    assert "页表" in res["matched_tags"]
    assert "快表TLB" in res["matched_tags"]
    assert all("(操作系统)" not in t and "[学科:" not in t and "（综合）" not in t for t in res["matched_tags"] + res["new_tags"])
    assert "缺页中断" in res["new_tags"]
    assert "多级页表" in res["new_tags"]
    # 非学科类的真实技术英文括号注释保留不被误删
    assert "脏位(Dirty Bit)" in res["new_tags"]
    assert res["suggested_links"][0]["from"] == "页表"
    assert res["suggested_links"][0]["to"] == "快表TLB"


def test_08_p02_4_media_lesson_subject_derivation_and_draft_source_label():
    """P02-4: 网课随堂笔记学科规范化推导（不硬截 40 字）并保存 lesson_title；草稿列表/详情批量返回可读 source_label 且保留 source_ref。"""
    from app.learn import drafts
    from app.media import lessons

    # 1) 学科推导优先级与无硬截断
    assert lessons._derive_lesson_subject("超长标题课程：微积分第三讲定积分与牛顿莱布尼茨公式详解与习题演练全套", ["高等数学/定积分"]) == "高等数学"
    assert lessons._derive_lesson_subject("操作系统第 4 讲：多级页表与虚拟内存置换策略详解", []) == "操作系统"
    long_custom_title = "跨领域前沿专题探讨——现代工业设计色彩心理学与人因工程学完整导论与交互体验深度课程第一讲"
    derived_custom = lessons._derive_lesson_subject(long_custom_title, [])
    assert derived_custom == long_custom_title
    assert len(derived_custom) > 40

    # 2) 网课草稿与对话草稿均解析出可读 source_label，并保留原始 source_ref
    lid = "ml_test_p024"
    now = db.now()
    db.insert(
        "media_lessons",
        {
            "id": lid,
            "title": "微积分第 3 讲：分部积分法",
            "source_type": "local_video",
            "media_filename": "demo.mp4",
            "created": now,
            "updated": now,
        },
    )
    d_media = drafts.create_draft(
        kind="note",
        title="网课笔记 - 微积分第 3 讲：分部积分法",
        payload={"title": "网课笔记 - 微积分第 3 讲：分部积分法", "body": "内容", "lesson_id": lid, "lesson_title": "微积分第 3 讲：分部积分法"},
        source_type="media_note",
        source_ref=f"media:{lid}",
    )
    assert d_media["source_ref"] == f"media:{lid}"
    assert d_media["source_label"] == "网课：微积分第 3 讲：分部积分法"

    # 即使课程行被删，仍能从 payload.lesson_title 兜底
    db.exec("DELETE FROM media_lessons WHERE id=?", (lid,))
    d_fallback = drafts.get_draft(d_media["id"])
    assert d_fallback is not None
    assert d_fallback["source_label"] == "网课：微积分第 3 讲：分部积分法"

    # 对话来源草稿同样解析为“对话：<会话标题>”
    from app.harness import sessions

    sess = sessions.create_session(title="虚存地址映射答疑", mode="chat")
    d_chat = drafts.create_draft(
        kind="note",
        title="虚存映射总结",
        payload={"title": "虚存映射总结", "body": "内容", "session_id": sess["id"]},
        source_type="chat_summary",
        source_ref=f"session:{sess['id']}",
    )
    listed = drafts.list_drafts("pending")
    by_id = {x["id"]: x for x in listed}
    assert by_id[d_media["id"]]["source_label"] == "网课：微积分第 3 讲：分部积分法"
    assert by_id[d_chat["id"]]["source_label"] == "对话：虚存地址映射答疑"
    assert by_id[d_chat["id"]]["source_ref"] == f"session:{sess['id']}"


def test_09_memory_md_auto_generation_edit_lock_and_reset():
    """MEMORY.md: GET 自动生成结构化要点并落盘，PUT 手动保存加锁不被 refresh 覆盖，超长报标准错误码，reset=true 重建。"""
    from app.graph import graph
    from app.learn import daily_plan, learner

    client = TestClient(app)
    learner.update_profile({
        "name": "小陈",
        "stage": "undergrad",
        "major": "计算机科学与技术",
        "learning_tracks": ["操作系统", "高等数学"],
        "daily_minutes": 80,
    })
    daily_plan.create_goal("408 核心基础通关", target_date="2026-12-20", daily_minutes=80)
    learner.adapt_habit_rule(
        subject="操作系统",
        text="先用地址位宽图直观说明再推算式",
        origin="manual",
        respect_auto_toggle=False,
    )
    c_weak = asyncio.run(graph.upsert_concept("快表TLB命中率", subject="操作系统", status="learning"))
    db.update("concepts", "id", c_weak["id"], {"mastery": 0.35})

    # 1) GET 自动生成简洁 Markdown 要点并真实落盘到 data_dir()/MEMORY.md
    r_get = client.get("/api/learn/profile-summary?lang=zh-CN")
    assert r_get.status_code == 200
    d_get = r_get.json()
    assert d_get["file_name"] == "MEMORY.md"
    assert d_get["is_user_edited"] is False
    md_auto = d_get["markdown"]
    assert "# 我的学习记忆档案" in md_auto
    for heading in (
        "## 当前目标与方向",
        "## 学习节奏与习惯",
        "## 讲解与写作偏好",
        "## 长期记住的要点",
        "## 近期重点关注",
    ):
        assert heading in md_auto
    assert "408 核心基础通关" in md_auto
    assert "快表TLB命中率" in md_auto
    assert "为主为主" not in md_auto
    assert "「" not in md_auto and "」" not in md_auto
    md_path = config.data_dir() / "MEMORY.md"
    assert md_path.is_file()
    assert md_path.read_text(encoding="utf-8") == md_auto

    # 英文模式自动生成简洁英文 Markdown
    r_en = client.get("/api/learn/profile-summary?lang=en")
    assert r_en.status_code == 200
    assert "# My Study Memory Archive" in r_en.json()["markdown"]
    assert "## Current Goals & Focus" in r_en.json()["markdown"]

    # 2) 超长校验（>16000 字返回 400 + ERR_LEARN_SUMMARY_INPUT_TOO_LONG）
    r_too_long = client.put(
        "/api/learn/profile-summary/markdown",
        json={"markdown": "甲" * 16005, "reset": False, "lang": "zh-CN"},
    )
    assert r_too_long.status_code == 400
    assert r_too_long.json().get("error_code") == "ERR_LEARN_SUMMARY_INPUT_TOO_LONG"

    # 3) 直接编辑保存 MEMORY.md：写入磁盘、存快照、加锁且 refresh=true 绝不覆盖
    custom_md = (
        "# 我的学习记忆档案\n\n"
        "## 当前目标与方向\n"
        "- **主线**：三个月攻克操作系统与数二积分\n\n"
        "## 讲解与写作偏好\n"
        "- **核心要求**：每道例题先写一句直觉再写严谨推导\n"
    )
    snap_before = len(db.q("SELECT id FROM profile_snapshots"))
    r_save = client.put(
        "/api/learn/profile-summary/markdown",
        json={"markdown": custom_md, "reset": False, "lang": "zh-CN"},
    )
    assert r_save.status_code == 200
    d_save = r_save.json()
    assert d_save["file_name"] == "MEMORY.md"
    assert d_save["is_user_edited"] is True
    assert d_save["markdown"] == custom_md
    assert md_path.read_text(encoding="utf-8") == custom_md
    assert len(db.q("SELECT id FROM profile_snapshots")) >= snap_before + 1

    # 强制 refresh=true 绝不覆盖用户亲手编辑的 MEMORY.md
    r_ref = client.get("/api/learn/profile-summary?refresh=true&lang=zh-CN")
    assert r_ref.status_code == 200
    d_ref = r_ref.json()
    assert d_ref["is_user_edited"] is True
    assert d_ref["markdown"] == custom_md
    assert md_path.read_text(encoding="utf-8") == custom_md

    # 4) reset=true 解除锁定并按最新学习数据重新自动生成
    r_reset = client.put(
        "/api/learn/profile-summary/markdown",
        json={"markdown": "", "reset": True, "lang": "zh-CN"},
    )
    assert r_reset.status_code == 200
    d_reset = r_reset.json()
    assert d_reset["is_user_edited"] is False
    assert "三个月攻克操作系统与数二积分" not in d_reset["markdown"]
    assert "408 核心基础通关" in d_reset["markdown"]
    assert md_path.read_text(encoding="utf-8") == d_reset["markdown"]


def test_10_memory_md_syncs_with_conversational_update():
    """MEMORY.md 联动：用户手改版 MEMORY.md 遇对话式 update 时精准合并新条目并删去被遗忘条目，同时保留其他手写内容。"""
    from app.learn import daily_plan

    client = TestClient(app)
    daily_plan.create_goal("考研数学一", daily_minutes=60)
    db.insert(
        "memory_items",
        {
            "id": db.new_id(),
            "strategy": "v6",
            "kind": "triple",
            "key": "用户|备考|概率论",
            "content": "用户 备考 概率论与数理统计",
            "importance": 0.8,
            "created": db.now(),
            "updated": db.now(),
        },
    )

    hand_md = (
        "# 我的学习记忆档案\n\n"
        "## 当前目标与方向\n"
        "- **自定义约定**：每周日晚十点复盘错题\n\n"
        "## 长期记住的要点\n"
        "- 晚上 9 点后精神最好\n"
        "- 正在复习概率论与数理统计\n"
    )
    r_put = client.put(
        "/api/learn/profile-summary/markdown",
        json={"markdown": hand_md, "reset": False, "lang": "zh-CN"},
    )
    assert r_put.status_code == 200
    assert r_put.json()["is_user_edited"] is True

    # 对话式组合变更：改考数学二 + 以后推导别跳步 + 不用再提概率论
    r_upd = client.post(
        "/api/learn/profile-summary/update",
        json={"instruction": "下周改考数学二了，以后推导别跳步，不用再提概率论", "lang": "zh-CN"},
    )
    assert r_upd.status_code == 200
    d_upd = r_upd.json()
    assert d_upd["ok"] is True
    assert d_upd["summary"]["is_user_edited"] is True
    merged_md = d_upd["summary"]["markdown"]
    assert "每周日晚十点复盘错题" in merged_md
    assert "晚上 9 点后精神最好" in merged_md
    assert "数学二" in merged_md
    assert "推导别跳步" in merged_md
    assert "概率论" not in merged_md
    assert (config.data_dir() / "MEMORY.md").read_text(encoding="utf-8") == merged_md

    # 纯问答不改动 MEMORY.md
    r_qa = client.post(
        "/api/learn/profile-summary/update",
        json={"instruction": "我目前什么情况？", "lang": "zh-CN"},
    )
    assert r_qa.status_code == 200
    assert r_qa.json()["applied_changes"] == []
    assert (config.data_dir() / "MEMORY.md").read_text(encoding="utf-8") == merged_md


def test_11_memory_md_dynamic_context_injection_privacy_and_kv_prefix_stability(monkeypatch):
    """MEMORY.md 上下文注入：仅注入动态层绝不破坏 KV 静态前缀，严守 T1-T5 白名单、记忆总开关与无痕隔离。"""
    from app.harness import agent, assembler, context as ctxeng, replay, seed, sessions

    seed.seed()
    ctxeng.invalidate_all()
    client = TestClient(app)

    # 1) 未手改状态下不注入重复 <user_memory_archive>
    ap_before = assembler.build_scenario_prompt("chat", task_payload="讲讲页表", include_learner=True)
    assert "<user_memory_archive>" not in ap_before.system_static
    assert "<user_memory_archive>" not in ap_before.system_dynamic

    # 2) 用户亲手保存 MEMORY.md 后：T1 场景仅注入 system_dynamic，绝不污染 system_static；T2/T5 与无痕严格隔离
    marker_a = "CUSTOM_MEM_DIRECTIVE_987：每道公式推导必须先给几何或物理直觉"
    r_put = client.put(
        "/api/learn/profile-summary/markdown",
        json={"markdown": f"# 我的学习记忆档案\n\n## 讲解与写作偏好\n- {marker_a}\n", "reset": False},
    )
    assert r_put.status_code == 200

    ap_t1 = assembler.build_scenario_prompt("chat", task_payload="讲讲多级页表", include_learner=True)
    assert marker_a in ap_t1.system_dynamic
    assert "<user_memory_archive>" in ap_t1.system_dynamic
    assert marker_a not in ap_t1.system_static

    ap_t2 = assembler.build_scenario_prompt("exercise_grade", task_payload="批改作业", include_learner=True)
    assert marker_a not in ap_t2.system_dynamic
    assert "<user_memory_archive>" not in ap_t2.system_dynamic

    ap_t5 = assembler.build_scenario_prompt("tool_extract", task_payload="提取关键词")
    assert marker_a not in ap_t5.system_dynamic

    ap_incog = assembler.build_scenario_prompt(
        "chat",
        task_payload="无痕提问",
        include_learner=True,
        session_settings={"incognito": True},
    )
    assert marker_a not in ap_incog.system_dynamic

    # 3) 关闭 reference_saved_memories 后，assembler 与 context.build 均彻底拦截 MEMORY.md
    client.put(
        "/api/system/preferences",
        json={"teaching_style": {"reference_saved_memories": False}},
    )
    ap_off = assembler.build_scenario_prompt("chat", task_payload="讲讲页表", include_learner=True)
    assert marker_a not in ap_off.system_dynamic

    sess_off = sessions.create_session(title="关闭记忆验证", mode="chat", memory_strategy="v0")
    hs = db.get_setting("harness") or {}
    built_off = asyncio.run(ctxeng.build(sess_off, "页表怎么查", mode="chat", hs=hs, model_window=64000))
    assert marker_a not in built_off.dynamic
    assert marker_a not in built_off.learner_static
    assert marker_a not in built_off.frozen_memory_static

    # 4) 重新开启 reference_saved_memories，在真实多轮 run_turn 中途修改 MEMORY.md：
    #    下一轮立即在动态上下文生效，且 system_static 与 tools 100% 字节恒等不破坏 KV 缓存！
    client.put(
        "/api/system/preferences",
        json={"teaching_style": {"reference_saved_memories": True}},
    )
    cap = replay.ReplayCaptureProvider([
        {"assistant": "第一轮答复：先建立页表直观概念。"},
        {"assistant": "第二轮答复：已按你的最新档案切换为先举反例。"},
        {"assistant": "无痕答复：不参考任何档案。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    from app.providers.openai_compat import OpenAICompatProvider

    sess_live = sessions.create_session(title="MEMORY热更新与KV稳定验证", mode="chat", memory_strategy="v0")
    _collect_events(lambda: agent.run_turn(sess_live["id"], "先讲讲虚拟内存页表"))
    req1 = cap.captured_requests[0]
    assert marker_a in req1.system_dynamic
    assert marker_a not in req1.system

    # 中途用户直接修改 MEMORY.md
    marker_b = "LIVE_TURN2_MEMORY_TOKEN_777：回答前先抛一个易错反例"
    client.put(
        "/api/learn/profile-summary/markdown",
        json={"markdown": f"# 我的学习记忆档案\n\n## 讲解与写作偏好\n- {marker_b}\n", "reset": False},
    )
    _collect_events(lambda: agent.run_turn(sess_live["id"], "继续讲讲快表TLB未命中怎么办"))
    req2 = cap.captured_requests[1]
    assert req2.system == req1.system
    assert req2.tools == req1.tools
    assert marker_b in req2.system_dynamic
    assert marker_b not in req2.system

    # 线缆级校验：Turn 2 的 OpenAI wire body 100% 复用 Turn 1 的 static system + tools + user_1 历史前缀
    oa = OpenAICompatProvider(
        {"id": "oa", "name": "oa", "provider": "openai", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen3.8-flash", "context_window": 128000, "max_output": 4096},
        "dummy",
    )
    b1 = oa._body(req1)
    b2 = oa._body(req2)
    assert json.dumps(b1.get("tools"), ensure_ascii=False) == json.dumps(b2.get("tools"), ensure_ascii=False)
    assert b1["messages"][0] == b2["messages"][0]
    assert b1["messages"][1] == b2["messages"][1]

    # 无痕会话绝对不注入用户手改 MEMORY.md
    sess_incog = sessions.create_session(title="无痕隔离验证", mode="chat", memory_strategy="v0", incognito=True)
    _collect_events(lambda: agent.run_turn(sess_incog["id"], "随便问个问题"))
    req3 = cap.captured_requests[2]
    assert marker_b not in req3.system
    assert marker_b not in req3.system_dynamic
