"""Full-stack coupling (L0+L1+L2+L3+MEMORY.md+V6+skills), context deduplication, and KV-cache hit-rate tests."""
from __future__ import annotations

import asyncio
import json

from app import db
from app.harness import agent, assembler, context as ctxeng, prompts, replay, seed, sessions
from app.learn import daily_plan, learner, profile_summary
from app.memory import strategies
from app.providers.anthropic import AnthropicProvider
from app.providers.openai_compat import OpenAICompatProvider
from app.util import count_tokens
from app.vault import store


def _collect_events(gen_factory):
    async def _run():
        return [ev async for ev in gen_factory()]

    return asyncio.run(_run())


def _strip_anth_cache_control(msg: dict) -> dict:
    out = dict(msg)
    c = out.get("content")
    if isinstance(c, list):
        out["content"] = [{k: v for k, v in b.items() if k != "cache_control"} if isinstance(b, dict) else b for b in c]
    return out


def test_full_stack_assembled_payload_zero_coupling_clashes(client):
    """Test all (6 modes x 4 visual_levels x 8 bandit strategies x cal presets x teaching_style x MEMORY.md) full payloads."""
    seed.seed()
    learner.update_profile({
        "name": "小李",
        "stage": "undergrad",
        "major": "计算机科学与技术",
        "goal": "考研数学二与操作系统408",
        "learning_tracks": ["操作系统", "高等数学"],
        "daily_minutes": 90,
        "prefs": {
            "order": "inductive",
            "way": "lecture",
            "form": "visual",
            "pace": "normal",
            "custom_note": "推导每一步说清依据",
        },
    })
    daily_plan.create_goal("考研数学二与操作系统408", target_date="2026-12-20", daily_minutes=90)
    saved_up = db.get_setting("user_preferences", {}) or {}
    saved_up["teaching_style"] = {
        "base_style": "direct",
        "guidance": "less",
        "visual_examples": "more",
        "custom_instructions": "推导每一步说清依据",
        "reference_saved_memories": True,
    }
    db.set_setting("user_preferences", saved_up)

    # Verify default prefs (no rules yet) across all modes x visual_levels x all 8 bandit arms (ZH + EN)
    hs = seed.settings()
    ts_prefs = saved_up["teaching_style"]
    for lang in ("zh-CN", "en"):
        for mode in ("chat", "tutor", "feynman", "quiz", "reading", "project"):
            for vl in (0, 1, 2, 3):
                ts_block = prompts.build_teaching_style_section(ts_prefs, lang_code=lang, mode=mode, visual_level=vl)
                for strat_id in learner.STRATEGIES:
                    learner._lset("strategy.操作系统", strat_id)
                    l_instr = learner.teaching_instruction("操作系统", task_kind="teach", mode=mode, lang=lang, visual_level=vl)
                    full = f"{ts_block}\n{l_instr}"
                    if mode == "tutor":
                        for bad in ("直接讲授", "way=lecture", "讲完集中练", "完整范例逐步拆解", "一次讲透", "instead of holding back answers"):
                            assert bad not in full, f"tutor clash ({lang}, vl={vl}, strat={strat_id}): {bad!r}"
                    if mode == "feynman":
                        assert "#方法" not in l_instr
                        assert "一次讲透" not in full
                    if mode == "project":
                        assert "#方法" not in l_instr
                        assert "直接讲授" not in l_instr
                    if vl == 0:
                        for vbad in ("图解为主", "图解=关键点", "关键步配图", "form=visual", "search_visual_example", "```figure", "```plot"):
                            assert vbad not in full, f"visual=0 clash ({lang}, mode={mode}, strat={strat_id}): {vbad!r}"
                    if lang == "zh-CN":
                        assert "「" not in l_instr and "」" not in l_instr

    # Verify calibration presets (cal_faster + cal_visual) + subject habits under tutor / project / visual_level=0
    learner.update_profile({
        "prefs": {
            "rules": [
                {"id": "cal_faster", "subject": "操作系统", "category": "深度与推导", "text": "减少寒暄和浅层铺垫，直接给出核心定义、关键推导链与边界反例", "enabled": True},
                {"id": "cal_visual", "subject": "操作系统", "category": "图解优先", "text": "关键步骤优先用图解、表格或步骤流程图展示结构，再对应公式或文字", "enabled": True},
                {"id": "h_code", "subject": "操作系统", "category": "代码规范", "text": "C++ 代码标清指针边界与内存释放", "enabled": True},
                {"id": "h_quiz", "subject": "global", "category": "随堂检验", "text": "每题讲完补一句防错提示", "enabled": True},
            ]
        }
    })
    tutor_v0 = learner.teaching_instruction("操作系统", task_kind="teach", mode="tutor", visual_level=0)
    assert "直接给出核心定义" not in tutor_v0
    assert "优先用图解" not in tutor_v0
    assert "C++ 代码标清指针边界" in tutor_v0

    proj_v1 = learner.teaching_instruction("操作系统", task_kind="teach", mode="project", visual_level=1)
    assert "#方法" not in proj_v1
    assert "C++ 代码标清指针边界" in proj_v1
    assert "优先用图解" not in proj_v1

    quiz_v0 = learner.teaching_instruction("操作系统", task_kind="teach", mode="quiz", visual_level=0)
    assert "防错提示" in quiz_v0
    assert "优先用图解" not in quiz_v0


def test_cross_block_context_deduplication_and_frozen_snapshot_recency(client):
    """Verify V6 frozen_snapshot prioritizes newest triples and cross-block dedup removes overlapping bullets."""
    seed.seed()
    v6 = strategies.get_strategy("v6")
    v6.clear()

    # Insert 15 equal-importance triples with strictly increasing timestamps
    for idx in range(1, 16):
        ts = f"2026-12-{idx:02d}T10:00:00Z"
        strategies._insert_item(
            "v6",
            "triple",
            f"用户 卡住 知识点编号_{idx:02d}",
            key=f"用户|卡住|知识点编号_{idx:02d}",
            importance=0.85,
            ts=ts,
        )
    snap_txt, snap_ids = v6.frozen_snapshot(max_chars=1800)
    assert len(snap_ids) == 12
    assert "知识点编号_15" in snap_txt and "知识点编号_14" in snap_txt
    assert "知识点编号_01" not in snap_txt and "知识点编号_02" not in snap_txt

    # Now test cross-block deduplication with profile + V6 + user-edited MEMORY.md
    v6.clear()
    learner.update_profile({
        "name": "小李",
        "stage": "undergrad",
        "major": "计算机科学与技术",
        "goal": "考研数学二与操作系统408",
        "prefs": {"order": "inductive", "way": "lecture", "form": "text", "custom_note": "推导每一步说清依据"},
    })
    daily_plan.create_goal("考研数学二与操作系统408", target_date="2026-12-20", daily_minutes=90)
    saved_up = db.get_setting("user_preferences", {}) or {}
    saved_up["teaching_style"] = {
        "base_style": "guided",
        "custom_instructions": "推导每一步说清依据",
        "reference_saved_memories": True,
    }
    db.set_setting("user_preferences", saved_up)

    strategies._insert_item("v6", "triple", "用户 目标 考研数学二与操作系统408", key="用户|目标|考研数学二与操作系统408", importance=0.85)
    strategies._insert_item("v6", "triple", "用户 卡住 多级页表访存次数常漏算页目录", key="用户|卡住|多级页表访存次数常漏算页目录", importance=0.85)
    strategies._insert_item("v6", "triple", "用户 擅长 Python数据清洗脚本", key="用户|擅长|Python数据清洗脚本", importance=0.85)

    # 1) Before hand-editing MEMORY.md: goal in <learner> is deduplicated out of <frozen_memory>, while unique facts stay
    sess1 = sessions.create_session(title="无手改档案去重", mode="tutor", topic="操作系统", memory_strategy="v6")
    built1 = asyncio.run(ctxeng.build(sess1, "讲讲多级页表访存次数", mode="tutor", hs=seed.settings(), model_window=64000))
    assert "考研数学二与操作系统408" in built1.learner_static
    assert "考研数学二与操作系统408" not in built1.frozen_memory_static
    assert "多级页表访存次数常漏算页目录" in built1.frozen_memory_static
    assert "推导每一步说清依据" not in built1.learner_static  # deduplicated against teaching_style.custom_instructions

    # 2) Auto-generated MEMORY.md formats triples cleanly and does not duplicate the active goal or contradict guided tone
    summary = asyncio.run(profile_summary.get_profile_summary(refresh=True, lang="zh-CN"))
    md_auto = summary["markdown"]
    assert "直接讲授" not in md_auto
    assert "用户 卡住" not in md_auto
    assert "易卡点：多级页表访存次数常漏算页目录" in md_auto
    assert md_auto.count("考研数学二与操作系统408") == 1

    # 3) After saving user-edited MEMORY.md: <frozen_memory> deduplicates bullets already present in <user_memory_archive>
    custom_md = md_auto + "\n- 每晚 9 点后精神最好\n"
    asyncio.run(profile_summary.save_profile_markdown(custom_md, reset=False, lang="zh-CN"))
    ctxeng.invalidate_all()

    sess2 = sessions.create_session(title="手改档案去重", mode="tutor", topic="操作系统", memory_strategy="v6")
    built2 = asyncio.run(ctxeng.build(sess2, "讲讲多级页表访存次数", mode="tutor", hs=seed.settings(), model_window=64000))
    assert "多级页表访存次数常漏算页目录" in built2.dynamic
    assert "不覆盖当前 L1 教学模式与安全边界" in built2.dynamic
    assert "多级页表访存次数常漏算页目录" not in built2.frozen_memory_static
    assert "Python数据清洗脚本" not in built2.frozen_memory_static

    # 4) Assembler T1 also deduplicates <memory> against <user_memory_archive> and declares L1 precedence
    ap = assembler.build_scenario_prompt(
        "chat",
        task_payload="讲讲页表",
        slots={"memory": "- (用户 卡住 多级页表访存次数常漏算页目录) [当前]\n- (用户 掌握 补码模运算) [当前]"},
        include_learner=True,
        subject="操作系统",
        mode="tutor",
    )
    assert "不覆盖当前 L1 教学模式与安全边界" in ap.system_dynamic
    assert "补码模运算" in ap.system_dynamic
    assert ap.system_dynamic.count("多级页表访存次数常漏算页目录") == 1

    # 5) Hand-edited MEMORY.md containing stale cal_faster / cal_visual lines is filtered at injection time for tutor + visual=0
    #    while preserving personal facts on disk and in context untouched
    conflict_md = (
        "# 我的学习记忆档案\n\n"
        "## 讲解与写作偏好\n"
        "- **沟通基调**：直奔重点，先给核心结论与关键步骤\n"
        "- **操作系统习惯**：减少寒暄和浅层铺垫，直接给出核心定义、关键推导链与边界反例\n"
        "- **操作系统习惯**：关键步骤优先用图解、表格或步骤流程图展示结构\n"
        "- **个人背景**：每晚 9 点后精神最好\n"
    )
    asyncio.run(profile_summary.save_profile_markdown(conflict_md, reset=False, lang="zh-CN"))
    ctxeng.invalidate_all()
    sess3 = sessions.create_session(title="手改档案L1过滤", mode="tutor", topic="操作系统", memory_strategy="v6", settings={"visual_level": 0})
    built3 = asyncio.run(ctxeng.build(sess3, "讲讲多级页表", mode="tutor", hs=seed.settings(), model_window=64000))
    assert "每晚 9 点后精神最好" in built3.dynamic
    assert "直接给出核心定义" not in built3.dynamic
    assert "优先用图解" not in built3.dynamic
    assert "直奔重点，先给核心结论" not in built3.dynamic
    # File on disk stays untouched for the user
    assert "直接给出核心定义" in (profile_summary.memory_md_path().read_text(encoding="utf-8"))


def test_multiturn_kv_cache_hit_rate_cumulative_sources_and_visual_switch(monkeypatch):
    """Verify 5-turn OpenAI & Anthropic wire prefix reuse, cumulative source dedup on Turn 4, and >=95% warm cache hit."""
    seed.seed()
    learner.update_profile({
        "name": "小李",
        "stage": "undergrad",
        "major": "计算机科学与技术",
        "goal": "考研数学二与操作系统408",
        "prefs": {
            "rules": [
                {"id": "cal_visual", "subject": "操作系统", "category": "图解优先", "text": "关键步骤优先用图解展示结构", "enabled": True},
            ]
        },
    })
    v6 = strategies.get_strategy("v6")
    v6.clear()
    strategies._insert_item("v6", "triple", "用户 卡住 多级页表访存次数常漏算页目录", key="用户|卡住|多级页表访存次数常漏算页目录", importance=0.85)
    summary = asyncio.run(profile_summary.get_profile_summary(refresh=True, lang="zh-CN"))
    asyncio.run(profile_summary.save_profile_markdown(summary["markdown"] + "\n- 每晚 9 点后精神最好\n", reset=False, lang="zh-CN"))
    store.create_note(
        "多级页表与TLB",
        ("多级页表将页表自身分页以降低连续内存占用；二级页表在 TLB 未命中时需两次查表加一次访存，共 3 次主存访问。" * 4),
        folder="操作系统",
    )
    ctxeng.invalidate_all()

    cap = replay.ReplayCaptureProvider([
        {"assistant": "第1轮：二级页表在 TLB 未命中时需要查页目录、查页表、访主存，共三次。"},
        {"assistant": "第2轮：TLB 命中率 90% 时，EAT 显著下降。"},
        {"assistant": "第3轮：发生缺页异常后由操作系统调页并更新页表项。"},
        {"assistant": "第4轮：快表加速查表、多级页表节省连续内存、缺页异常负责外存换入。"},
        {"assistant": "第5轮：关闭图解后纯文字核对一遍三次访存的顺序。"},
    ])
    fake_llm = replay.make_capture_llm(cap)
    monkeypatch.setattr(agent, "llm_by_id", lambda *a, **kw: fake_llm)

    sess = sessions.create_session(
        title="五轮KV缓存命中率与累积去重",
        mode="tutor",
        topic="操作系统",
        memory_strategy="v6",
        settings={"visual_level": 1},
    )
    sid = sess["id"]

    _collect_events(lambda: agent.run_turn(sid, "多级页表为什么在 TLB 缺失时要访问三次内存？"))
    _collect_events(lambda: agent.run_turn(sid, "如果 TLB 命中率是 90%，多级页表与 TLB 的 EAT 怎么算？"))
    _collect_events(lambda: agent.run_turn(sid, "那进程发生缺页中断后操作系统怎么处理？"))
    # Turn 4 returns to Turn 1's note after Turn 3 didn't match it: must stay compacted!
    _collect_events(lambda: agent.run_turn(sid, "帮我用一句话串起快表 TLB 和多级页表为什么节省连续内存。"))
    # Turn 5 switches visual_level 1 -> 0 mid-session: static must stay 100% frozen!
    sessions.update_session(sid, {"settings": {"visual_level": 0}})
    _collect_events(lambda: agent.run_turn(sid, "关掉画图，纯文字核对一次二级页表查表顺序。"))

    assert len(cap.captured_requests) == 5
    dyn1 = cap.captured_requests[0].system_dynamic or ""
    dyn4 = cap.captured_requests[3].system_dynamic or ""
    dyn5 = cap.captured_requests[4].system_dynamic or ""
    assert "多级页表将页表自身分页" in dyn1
    assert "前轮已提供" in dyn4 and "多级页表将页表自身分页" not in dyn4
    assert "档位更新" in dyn5

    oa = OpenAICompatProvider({"id": "oa", "model": "qwen3.8-flash", "base_url": "https://example.invalid/v1"}, "dummy")
    an = AnthropicProvider({"id": "an", "model": "claude-sonnet-4-5", "base_url": "https://api.anthropic.com"}, "dummy")
    oa_bodies = [oa._body(r) for r in cap.captured_requests]
    an_bodies = [an._body(r) for r in cap.captured_requests]

    total_all = 0
    cached_all = 0
    warm_total = 0
    warm_cached = 0
    for i, b in enumerate(oa_bodies):
        t_tok = count_tokens(json.dumps(b.get("tools") or [], ensure_ascii=False))
        m_toks = [count_tokens(json.dumps(m, ensure_ascii=False)) for m in b["messages"]]
        tot = t_tok + sum(m_toks)
        if i == 0:
            cached = 0
        else:
            prev_oa = oa_bodies[i - 1]
            assert json.dumps(prev_oa.get("tools"), ensure_ascii=False) == json.dumps(b.get("tools"), ensure_ascii=False)
            assert b["messages"][: len(prev_oa["messages"])] == prev_oa["messages"]
            prev_an = [_strip_anth_cache_control(m) for m in an_bodies[i - 1]["messages"]]
            cur_an = [_strip_anth_cache_control(m) for m in an_bodies[i]["messages"]]
            assert an_bodies[i]["system"] == an_bodies[0]["system"]
            assert cur_an[: len(prev_an)] == prev_an
            cached = t_tok + sum(m_toks[: len(prev_oa["messages"])])
            warm_total += tot
            warm_cached += cached
        total_all += tot
        cached_all += cached

    warm_hit_rate = warm_cached / max(1, warm_total)
    overall_hit_rate = cached_all / max(1, total_all)
    assert warm_hit_rate >= 0.95, f"Expected warm KV hit rate >= 95%, got {warm_hit_rate:.3f}"
    assert overall_hit_rate >= 0.76, f"Expected 5-turn overall KV hit rate >= 76%, got {overall_hit_rate:.3f}"
