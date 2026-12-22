"""第 2 轮（02 号角色小周）30 天黑盒与法医缺陷后端修复隔离回归测试。

覆盖蓝图表 A 全部核心修复：
- P0-3：目标累计进度 goal_progress（长短概念名对齐 + 无绑定按学科统计）、
  闪卡全路径反查（concept UUID / .md 笔记路径 / kind='card' front 匹配）、
  3 次主动闪卡回忆晋升 mastered（严守纯被动阅读 0.72 封顶）、
  笔记理解自测经 concept_notes + 去体裁后缀触发 dialogue_understood 与量纲自检提示、
  图谱笔记节点导出逻辑 created/updated 时间戳；
- P0-4：write_note_outline(action="create") 仅写草稿箱自动放行（0 写盘）并自动归科，
  action="append" 保留 confirm_note_write 审批，只读模式与 _private/ 护栏 100% 物理拦截；
- KV 缓存与压缩防超时：>=96K 窗口 win_floor 64K/56K、64K–96K 48K/40K、<64K 维持原值，
  compact_rows 默认 timeout=45.0 且透传 max_tokens=1200；
- P1-2：草稿箱修改 folder 时自动同步更新 subject 及同科概念学科；
- P1-4：MEMORY.md 三元组动词清洗（学习/记录/复习/实践/使用/遇到/准备/完成 及 EN 同步清洗）；
- P1-5：search_visual_example 长英文/中文短语自动缩词重试（<=4 额外请求）与 SVG 原理图尺寸放宽；
- P1-6：subjects.py 删除政治裸词“矛盾”并补全嵌入式/模电关键词（ADC 不误标政治、PWM 不进数据结构）；
- P2-3 & P2-4：<study_memory> 替换 <frozen_memory> 消除内部词泄露、prompts 反套话与芯片手册事实纪律、
  exercises 二进制补码逐位核对约束。
"""
from __future__ import annotations

import asyncio
import inspect
import json

from fastapi.testclient import TestClient

from app import db
from app.main import app


def _collect_events(gen_factory):
    async def _run():
        return [ev async for ev in gen_factory()]

    return asyncio.run(_run())


def test_01_p0_3_goal_progress_long_short_name_alignment_and_subject_fallback():
    """P0-3: _goal_out() 返回真实长期 goal_progress，支持长短概念名对齐与无概念绑定时按学科统计。"""
    from app.graph import graph
    from app.learn import daily_plan

    # 1) 目标拆解长名与实际学到的短名同科对齐（不再因名字差几个字永远死卡 0%）
    c_pwm = asyncio.run(graph.upsert_concept("PWM死区时间", subject="嵌入式系统", status="mastered"))
    db.update("concepts", "id", c_pwm["id"], {"mastery": 0.88, "status": "mastered"})
    c_adc = asyncio.run(graph.upsert_concept("ADC采样率与量化误差", subject="嵌入式系统", status="learning"))
    db.update("concepts", "id", c_adc["id"], {"mastery": 0.50, "status": "learning"})

    g1 = daily_plan.create_goal(
        "电赛 STM32 嵌入式主线",
        target_date="2027-02-15",
        daily_minutes=90,
        concepts=[
            "STM32高级定时器互补PWM死区时间配置",
            "ADC采样率与量化误差",
            "IWDG独立看门狗超时计算",
            "DMA双缓冲乒乓传输",
        ],
    )
    gp = g1["goal_progress"]
    assert gp["total"] == 4
    assert gp["mastered"] == 1
    assert gp["learning"] == 1
    assert gp["ratio"] > 0.35
    assert gp["pct"] >= 35
    assert gp["avg_mastery"] > 0.3

    # 2) 未绑定细分 concepts 时，按目标标题推断主学科统计活跃概念进度
    g2 = daily_plan.create_goal("嵌入式系统综合强化", daily_minutes=60, concepts=[])
    gp2 = g2["goal_progress"]
    assert gp2["total"] >= 2
    assert gp2["mastered"] >= 1
    assert gp2["pct"] > 50


def test_02_p0_3_flashcard_note_path_resolution_and_3x_recall_promotion_with_passive_cap():
    """P0-3: 笔记派生卡/kind='card' 回写概念掌握度；3 次主动回忆晋升 mastered，纯被动仍封顶 0.72。"""
    from app.graph import graph
    from app.learn import fsrs
    from app.vault import store

    client = TestClient(app)

    # 1) 严守纯被动阅读/单次理解无笔记仍封顶 AUTO_PASSIVE_CAP=0.72
    c_passive = asyncio.run(graph.upsert_concept("纯被动概念校验", subject="模拟电路", status="new"))
    graph.record_concept_event(c_passive["id"], "dialogue_understood", {"source": "chat"})
    graph.record_concept_event(c_passive["id"], "dialogue_understood", {"source": "chat"})
    c_passive_after = graph.get_concept(c_passive["id"])
    assert c_passive_after["mastery"] <= graph.AUTO_PASSIVE_CAP
    assert c_passive_after["status"] != "mastered"

    # 2) 无笔记概念经 3 次真实闪卡主动回忆（kind='card' 经 front 反查）顺畅晋升 mastered (>=0.85)
    c_card_only = asyncio.run(graph.upsert_concept("压摆率SlewRate", subject="模拟电路", status="new"))
    card_front = fsrs.new_card(
        "card",
        "draft:sr_001",
        "什么是运放的压摆率SlewRate？它如何限制大信号带宽？",
        "SR = dVout/dt_max，大信号不失真最大频率 f_max = SR / (2*pi*Vp)。",
    )
    for _ in range(3):
        r = client.post(f"/api/learn/cards/{card_front['id']}/review", json={"rating": 4})
        assert r.status_code == 200
        assert c_card_only["id"] in (r.json().get("linked_concept_ids") or [])
    c_after_3 = graph.get_concept(c_card_only["id"])
    assert c_after_3["status"] == "mastered"
    assert c_after_3["mastery"] >= 0.85

    # 3) 笔记派生闪卡（ref_id 为 .md 路径）经 concept_notes 反查回写，结合已有笔记 1 次回忆即达双轨晋升
    note = store.create_note(
        "Sallen-Key 二阶低通滤波器",
        "---\ntitle: Sallen-Key 二阶低通滤波器\nsubject: 模拟电路\ncreated: 2026-12-01T08:00:00Z\ntags: [Sallen-Key滤波]\n---\n\n截止频率 f_c = 1/(2*pi*R*C)。\n",
        folder="模拟电路",
    )
    c_sk = asyncio.run(graph.upsert_concept("Sallen-Key滤波", subject="模拟电路", status="learning"))
    graph.bind_concept_note(c_sk["id"], note["path"], tag_name="Sallen-Key滤波")
    card_note = fsrs.new_card(
        "card",
        note["path"],
        "同阻同容 Sallen-Key 低通滤波器的品质因数 Q 与增益 K 关系？",
        "Q = 1 / (3 - K)，K >= 3 时自激振荡。",
    )
    r_note_card = client.post(f"/api/learn/cards/{card_note['id']}/review", json={"rating": 3})
    assert r_note_card.status_code == 200
    assert c_sk["id"] in (r_note_card.json().get("linked_concept_ids") or [])
    c_sk_after = graph.get_concept(c_sk["id"])
    assert c_sk_after["status"] == "mastered"
    assert c_sk_after["mastery"] >= 0.85

    # 4) 图谱笔记节点完整导出逻辑 created 与 updated 字段供生长时间轴使用
    fg = graph.export_graph(enriched=True)
    exported_note = next((n for n in fg.get("note_nodes") or [] if n["path"] == note["path"]), None)
    assert exported_note is not None
    assert exported_note.get("created") == "2026-12-01T08:00:00Z"
    assert exported_note.get("updated")


def test_03_p0_3_and_p1_7_note_understand_synth_concept_notes_backwrite_and_unit_check(monkeypatch):
    """P0-3 & P1-7: 理解自测完成经 concept_notes 与去体裁后缀触发 dialogue_understood，提示词含单位量纲自检。"""
    from app.api import notes as notes_api
    from app.graph import graph
    from app.vault import store

    note = store.create_note(
        "二阶滤波器 · 康奈尔笔记",
        "角频率 omega = 2*pi*f，注意区分 rad/s 与 Hz。",
        folder="模拟电路",
    )
    c_bound = asyncio.run(graph.upsert_concept("二阶滤波器", subject="模拟电路", status="learning"))
    c_extra = asyncio.run(graph.upsert_concept("角频率与截止频率换算", subject="模拟电路", status="learning"))
    graph.bind_concept_note(c_extra["id"], note["path"], tag_name="角频率与截止频率换算")

    captured: list[str] = []

    class _FakeLLM:
        model = {"max_output": 8192}

        async def complete(self, prompt, **kwargs):
            captured.append(prompt)

            class _Resp:
                text = json.dumps({
                    "corrections": [{
                        "question": "角频率和频率如何换算？",
                        "user_answer": "omega = 2*pi*f",
                        "what_was_right": "换算方向准确。",
                        "need_correction": "无需大改",
                        "why_correct": "单位 rad/s 与 Hz 对应 2*pi 系数。",
                    }],
                    "synthesis_markdown": "# 理解梳理\n\n> [!abstract] 核心洞察\n> 记住 $\\omega = 2\\pi f$。",
                }, ensure_ascii=False)

            return _Resp()

    monkeypatch.setattr(notes_api, "llm_for", lambda *a, **kw: _FakeLLM())

    client = TestClient(app)
    r = client.post(
        "/api/notes/understand/synthesize",
        json={
            "path": note["path"],
            "title": "二阶滤波器 · 康奈尔笔记",
            "qa": [{"question": "角频率和频率如何换算？", "user_answer": "omega = 2*pi*f"}],
        },
    )
    assert r.status_code == 200
    assert captured and "rad/s" in captured[0] and "量纲" in captured[0]

    # concept_notes 绑定的概念 + 清洗“· 康奈尔笔记”后的概念都收到 dialogue_understood
    ev_extra = db.q(
        "SELECT event_type FROM concept_behavior_events WHERE concept_id=? AND event_type='dialogue_understood'",
        (c_extra["id"],),
    )
    ev_bound = db.q(
        "SELECT event_type FROM concept_behavior_events WHERE concept_id=? AND event_type='dialogue_understood'",
        (c_bound["id"],),
    )
    assert len(ev_extra) >= 1
    assert len(ev_bound) >= 1


def test_04_p0_4_write_note_outline_safe_split_and_auto_subject():
    """P0-4: write_note_outline create 仅写草稿箱走 auto（自动归科），append 走审批，只读模式与 _private/ 仍物理拦截。"""
    from app.harness import tools
    from app.learn import drafts

    client = TestClient(app)
    # 显式确认 confirm_note_write=True（默认开启写盘确认）
    client.put("/api/system/preferences", json={"interaction": {"confirm_note_write": True}})

    # 1) action="create"（仅写入 study_drafts 待审草稿箱，0 改盘）→ auto，不再卡死 300s
    pol_create, reason_create = tools.get_effective_policy(
        "write_note_outline",
        mode="chat",
        args={"action": "create", "title": "STM32 PWM 互补输出与死区时间梳理", "sections": ["BDTR 死区配置", "MOE 主输出使能"]},
    )
    assert pol_create == "auto" and reason_create is None

    # 2) action="append"（真实改盘已有笔记）→ 依然严格保留 ask 审批
    pol_append, _ = tools.get_effective_policy(
        "write_note_outline",
        mode="chat",
        args={"action": "append", "target_path": "嵌入式系统/定时器.md", "title": "补充", "sections": ["死区计算"]},
    )
    assert pol_append == "ask"

    # 3) 只读教学模式（reading / feynman / quiz / exam）依然物理 deny
    for ro_mode in ("reading", "feynman", "quiz", "exam"):
        pol_ro, _ = tools.get_effective_policy(
            "write_note_outline",
            mode=ro_mode,
            args={"action": "create", "title": "测试", "sections": ["条目1"]},
        )
        assert pol_ro == "deny"

    # 4) _private/ 隐私隔离墙依然物理拦截（返回权限拦截且 0 写入）
    tctx = tools.ToolContext(session_id="sess_outline_test", run_id="run_outline_test", mode="chat")
    priv_res = asyncio.run(
        tools.execute(
            "write_note_outline",
            {"action": "append", "target_path": "_private/secret.md", "title": "秘密", "sections": ["条目1"]},
            tctx,
        )
    )
    assert "权限拦截" in priv_res or "私密" in priv_res

    # 5) 实际执行 action="create" 写入草稿箱并自动归一化归科为“嵌入式系统”
    out = asyncio.run(
        tools.execute(
            "write_note_outline",
            {"action": "create", "title": "STM32 PWM 互补输出与死区时间", "sections": ["配置 TIM1 BDTR 寄存器", "开启 MOE 输出"]},
            tctx,
        )
    )
    assert "待确认草稿箱" in out
    pending = drafts.list_drafts("pending", kind="note")
    assert pending
    assert pending[0]["payload"]["subject"] == "嵌入式系统"
    assert pending[0]["payload"]["folder"] == "嵌入式系统"


def test_05_kv_cache_window_tiered_win_floor_and_compact_timeout_45s(monkeypatch):
    """P1-8: 大窗口（>=96K）win_floor 放宽至 64K/56K、64K–96K 为 48K/40K、<64K 不变；compact_rows 默认 45s 且 max_tokens=1200。"""
    from app.harness import agent, sessions

    # 1) 验证 compact_rows 默认 timeout=45.0 且调用 summarize.text 时显式传 max_tokens=1200
    sig = inspect.signature(agent.compact_rows)
    assert sig.parameters["timeout"].default == 45.0

    captured_kw: dict = {}

    class _FakeSumLLM:
        async def text(self, prompt, **kwargs):
            captured_kw.update(kwargs)
            return "结构化摘要：已完成第一阶段学习。"

    monkeypatch.setattr(agent, "llm_for", lambda *a, **kw: _FakeSumLLM())
    res_sum = asyncio.run(
        agent.compact_rows(
            "sess_cmp",
            [{"id": "m1", "role": "user", "content": "讲解 PWM 死区"}],
        )
    )
    assert "结构化摘要" in res_sum
    assert captured_kw.get("max_tokens") == 1200

    # 2) 验证 128K 窗口在 ~36K token 历史下不再提前压缩（旧 32K*0.8=25.6K 会误压缩，新 64K*0.8=51.2K 保持零压缩）
    sess = sessions.create_session(title="大窗口KV稳定验证", mode="chat")
    big_chunk = "死区时间互补输出定时器配置推导步骤" * 350  # ~6000 tokens per message
    for idx in range(6):  # ~36K tokens total: > old 25.6K, < new 51.2K
        sessions.add_message(sess["id"], "user" if idx % 2 == 0 else "assistant", f"第{idx}轮 {big_chunk}")
    hs = {"keep_tool_results": 2, "compact_threshold": 0.8}
    _hist_128k, _sum_128k, evs_128k = asyncio.run(
        agent.load_history(sessions.get_session(sess["id"]), 8000, hs, "run_128k", model_window=128000)
    )
    assert not any(e.get("type") == "compacted" for e in evs_128k)

    # 3) 中窗口（64K，win_floor=28.8K → 0.8 触发线 23K）在 ~18K token 历史下保持零压缩，而小窗口（16K）按原 eff_budget=4K 触发压缩
    sess_mid = sessions.create_session(title="中窗口KV稳定验证", mode="chat")
    mid_chunk = "死区时间互补输出定时器配置推导步骤" * 170  # ~3000 tokens per message
    for idx in range(6):  # ~18K tokens total: > 4K*0.8, < 28.8K*0.8
        sessions.add_message(sess_mid["id"], "user" if idx % 2 == 0 else "assistant", f"第{idx}轮 {mid_chunk}")
    _hist_64k, _sum_64k, evs_64k = asyncio.run(
        agent.load_history(sessions.get_session(sess_mid["id"]), 8000, hs, "run_64k", model_window=64000)
    )
    assert not any(e.get("type") == "compacted" for e in evs_64k)

    _hist_16k, _sum_16k, evs_16k = asyncio.run(
        agent.load_history(sessions.get_session(sess_mid["id"]), 4000, hs, "run_16k", model_window=16000)
    )
    assert any(e.get("type") == "compacted" for e in evs_16k)


def test_06_p1_2_draft_folder_change_syncs_subject_and_concepts():
    """P1-2: update_draft 修改 note 草稿 folder 时自动同步 subject 与归属旧学科的概念项，清除鬼影学科。"""
    from app.learn import drafts

    dr = drafts.create_draft(
        kind="note",
        title="Sallen-Key 二阶低通滤波器设计",
        payload={
            "title": "Sallen-Key 二阶低通滤波器设计",
            "folder": "计算机网络",
            "subject": "计算机网络",
            "body": "# Sallen-Key\n\n品质因数 Q=1/(3-K)。",
            "concepts": [
                {"name": "Sallen-Key滤波器", "subject": "计算机网络"},
                {"name": "高等数学传递函数", "subject": "高等数学"},
            ],
        },
        source_type="chat_summary",
        source_ref="session:s_test",
    )
    updated = drafts.update_draft(dr["id"], {"folder": "模拟电路"})
    pl = updated["payload"]
    assert pl["folder"] == "模拟电路"
    assert pl["subject"] == "模拟电路"
    by_name = {c["name"]: c["subject"] for c in pl["concepts"]}
    assert by_name["Sallen-Key滤波器"] == "模拟电路"
    # 原先明确归属其他独立学科的概念不被盲目覆盖
    assert by_name["高等数学传递函数"] == "高等数学"


def test_07_p1_4_profile_summary_cleans_extended_triple_verbs_zh_and_en():
    """P1-4: MEMORY.md 自动清洗 用户 学习/记录/复习/实践/使用/遇到/准备/完成 及英文原始三元组。"""
    client = TestClient(app)
    for key, content in (
        ("用户|学习|STM32", "用户 学习 STM32 高级定时器互补 PWM"),
        ("用户|记录|波形", "用户 记录 示波器实测 400ns 死区时间"),
        ("用户|复习|滤波器", "用户 复习 Sallen-Key 二阶低通滤波器"),
        ("用户|使用|工具", "用户 使用 Saleae 逻辑分析仪抓取 SPI"),
        ("用户|遇到|问题", "用户 遇到 ADC 采样噪声偏大"),
    ):
        db.insert(
            "memory_items",
            {
                "id": db.new_id(),
                "strategy": "v6",
                "kind": "triple",
                "key": key,
                "content": content,
                "importance": 0.85,
                "created": db.now(),
                "updated": db.now(),
            },
        )
    r_zh = client.get("/api/learn/profile-summary?refresh=true&lang=zh-CN")
    assert r_zh.status_code == 200
    md_zh = r_zh.json()["markdown"]
    assert "正在学习：STM32 高级定时器互补 PWM" in md_zh
    assert "示波器实测 400ns 死区时间" in md_zh
    assert "近期复习：Sallen-Key 二阶低通滤波器" in md_zh
    assert "常用工具：Saleae 逻辑分析仪抓取 SPI" in md_zh
    assert "遇到的问题：ADC 采样噪声偏大" in md_zh
    assert "用户 学习" not in md_zh
    assert "用户 记录" not in md_zh

    r_en = client.get("/api/learn/profile-summary?refresh=true&lang=en")
    assert r_en.status_code == 200
    md_en = r_en.json()["markdown"]
    assert "Studying: STM32 高级定时器互补 PWM" in md_en
    assert "用户 学习" not in md_en


def test_08_p1_5_visual_examples_shortener_fallback_and_svg_relaxation(monkeypatch):
    """P1-5: 长英文电路查询自动缩词重试（如 Sallen-Key topology）命中真图；窄长 SVG 原理图放宽阈值且离线零外联。"""
    from app.harness import visual_examples as ve

    # 1) 缩词器验证
    fbs = ve._generate_fallback_queries("Sallen-Key second order low pass filter schematic", "Sallen-Key二阶低通滤波器电路原理图")
    assert any("Sallen-Key topology" in q for q in fbs)
    assert any(q == "Sallen-Key" for q in fbs)

    # 2) SVG 原理图允许 180x120（aspect=1.5）与宽幅 500x115（aspect~4.3），普通 PNG 仍需 >=220x160
    svg_url = "https://upload.wikimedia.org/wikipedia/commons/a/ab/Sallen_Key_Lowpass.svg"
    png_url = "https://upload.wikimedia.org/wikipedia/commons/a/ab/Small_Photo.png"
    assert ve._is_good_candidate("Sallen Key Lowpass", svg_url, 180, 120) is True
    assert ve._is_good_candidate("Sallen Key Wide", svg_url, 520, 112) is True
    assert ve._is_good_candidate("Small Photo", png_url, 180, 120) is False
    # 图标/国旗黑名单依旧拦截
    assert ve._is_good_candidate("Flag of Foo", "https://upload.wikimedia.org/wikipedia/commons/a/ab/Flag_of_Foo.svg", 300, 200) is False

    # 3) 模拟长查询首次 0 命中 → 自动缩词重试命中 Sallen-Key topology 并缓存
    seen_queries: list[str] = []

    async def _fake_wiki(client, host, query, *, allow_flag):
        seen_queries.append(f"{host}:{query}")
        if "topology" in query.lower() or query.strip().lower() == "sallen-key":
            return [{
                "title": "Sallen-Key topology",
                "image_url": svg_url,
                "source": "Wikipedia",
                "source_url": "https://en.wikipedia.org/wiki/Sallen%E2%80%93Key_topology",
                "license": "CC BY-SA / Wikimedia",
                "width": 400,
                "height": 220,
            }]
        return []

    async def _fake_commons(client, query, *, allow_flag):
        seen_queries.append(f"commons:{query}")
        return []

    async def _fake_download(client, cand, cache_dir):
        return {
            "cache_id": "a" * 32,
            "url": "/api/media/visual-cache/" + "a" * 32,
            "title": cand["title"],
            "source": cand["source"],
            "source_url": cand["source_url"],
            "license": cand["license"],
            "mime": "image/svg+xml",
            "width": 400,
            "height": 220,
        }

    monkeypatch.setattr(ve, "_fetch_wikipedia_candidates", _fake_wiki)
    monkeypatch.setattr(ve, "_fetch_commons_candidates", _fake_commons)
    monkeypatch.setattr(ve, "_download_and_cache_image", _fake_download)

    res = asyncio.run(
        ve.search_visual_examples(
            "Sallen-Key二阶低通滤波器电路原理图",
            en_query="Sallen-Key second order low pass filter schematic",
            limit=1,
        )
    )
    assert res["ok"] is True
    assert len(res["items"]) == 1
    assert any("Sallen-Key topology" in q for q in seen_queries)


def test_09_p1_6_subjects_no_bare_contradiction_political_leak_and_hardware_priority():
    """P1-6: ADC/采样率含“矛盾”不再误标政治；PWM 进嵌入式系统；Sallen-Key/运放进模拟电路；真马原矛盾仍归政治。"""
    from app.graph import subjects

    assert subjects.normalize_subject("", "ADC采样率与量化精度之间的矛盾") == "嵌入式系统"
    assert subjects.normalize_subject("", "TIM1高级定时器PWM互补输出与死区时间") == "嵌入式系统"
    assert subjects.normalize_subject("", "Sallen-Key二阶有源低通滤波器波特图与截止频率") == "模拟电路"
    assert subjects.normalize_subject("", "INA128仪表放大器共模抑制比CMRR与压摆率") == "模拟电路"
    assert subjects.normalize_subject("", "为什么高速采样与低噪声之间存在矛盾") != "政治"
    # 真正的政治语境矛盾组合词仍准确归入政治
    assert subjects.normalize_subject("", "主要矛盾和次要矛盾的辩证关系") == "政治"
    assert subjects.normalize_subject("", "矛盾的普遍性与特殊性") == "政治"
    # 408 计组 DMA 仍保持计算机组成原理
    assert subjects.normalize_subject("", "DMA周期窃取与总线仲裁") == "计算机组成原理"


def test_10_p2_3_and_p2_4_prompts_no_frozen_tag_anti_buzzword_and_binary_check():
    """P2-3 & P2-4: prompts/context 零 <frozen_memory> 残留、含反套话与硬件手册护栏、错因提示含二进制逐位核对。"""
    from app.harness import prompts
    from app.learn import exercises

    assert "<frozen_memory>" not in prompts.BLOCK_SPEC
    assert "<study_memory>" in prompts.BLOCK_SPEC
    assert "<frozen_memory>" not in prompts.MODE_RULES["tutor"]
    assert "<study_memory>" in prompts.MODE_RULES["tutor"]
    assert "<frozen_memory>" not in prompts._BLOCK_SPEC_EN
    assert "<study_memory>" in prompts._BLOCK_SPEC_EN
    assert "闭环" in prompts.ADAPTIVE_ROUTING_SPEC
    assert "芯片手册" in prompts.ADAPTIVE_ROUTING_SPEC
    assert "study_memory" in prompts.ADAPTIVE_ROUTING_SPEC
    assert "1000 0000" in exercises.WRONG_CAUSE_PROMPT
    assert "逐位核对" in exercises.WRONG_CAUSE_PROMPT
    assert "逐位核对" in exercises.WRONG_ANALYSIS_PROMPT
