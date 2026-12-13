"""Ticket 10 vertical-slice TDD tests:
- Dynamic cross-subject Daily Mainline rerouting (chat & notes, zero extra LLM calls, completed check-ins preserved)
- Mainline Pin Lock persistence & exploration isolation
- Zero dead-template recommendations on empty DB; 100% graph-neighborhood + FSRS-driven recommendations after learning
- Flashcard staging gate, rating-1 / review-count / plan-progress immediate sync, and direct planner manual_unchecked persistence
"""
from __future__ import annotations

import asyncio

from app.learn import exercises, planner


def _run(coro):
    return asyncio.run(coro)


def test_direct_planner_manual_uncheck_persists_without_api_wrapper(client):
    """Slice 1 (Ticket 09 fold-in): direct planner.complete_block(done=False) and planner.daily_plan()
    honor manual_unchecked even when all practice block questions were attempted today."""
    q = exercises.add_question(None, "计算 3 + 4", "numeric", answer="7", concepts=["算术基础"])
    planner.create_goal("数学基础", daily_minutes=60, concepts=["算术基础"])
    plan = planner.daily_plan(regenerate=True)
    p_idx = next((i for i, b in enumerate(plan["blocks"]) if b.get("kind") == "practice"), None)
    assert p_idx is not None

    _run(exercises.grade(q["id"], "7"))
    hydrated = planner.daily_plan()
    assert hydrated["blocks"][p_idx]["done"] is True

    # Direct planner.complete_block(..., done=False) must persist manual_unchecked and stay False on reload
    unchecked = planner.complete_block(plan["date"], p_idx, done=False)
    assert unchecked["blocks"][p_idx]["done"] is False
    assert unchecked["blocks"][p_idx].get("manual_unchecked") is True

    reloaded = planner.daily_plan(plan["date"])
    assert reloaded["blocks"][p_idx]["done"] is False
    assert reloaded["progress"]["done"] == sum(1 for b in reloaded["blocks"] if b.get("done"))

    # Re-checking clears manual_unchecked and persists done=True
    rechecked = planner.complete_block(plan["date"], p_idx, done=True)
    assert rechecked["blocks"][p_idx]["done"] is True
    assert not rechecked["blocks"][p_idx].get("manual_unchecked")


def test_cross_subject_mainline_switches_from_notes_and_chat_preserving_done_with_zero_llm(client, monkeypatch):
    """Slice 2 (Seam S1): Preset CS goal + complete 1 check-in -> substantive learning in Notes or Chat
    on a cross-subject topic immediately clears stale cached unfinished blocks, switches Daily Mainline
    & unfinished blocks to the new topic, preserves completed check-ins, and makes ZERO extra LLM calls."""
    from app.harness import sessions
    from app.providers import registry

    # 1. Preset Computer Science goal and cache today's plan
    g = client.post(
        "/api/learn/goals",
        json={
            "title": "计算机核心课程",
            "daily_minutes": 60,
            "concepts": ["数据结构", "操作系统", "计算机网络"],
        },
    )
    assert g.status_code == 200
    initial_plan = client.get("/api/learn/plan").json()
    assert len(initial_plan["blocks"]) >= 2
    assert any("数据结构" in b["title"] for b in initial_plan["blocks"])

    # 2. Check off block 0 (completed check-in must never be lost!)
    done_title = initial_plan["blocks"][0]["title"]
    r_done = client.post("/api/learn/plan/complete", json={"date": initial_plan["date"], "index": 0, "done": True})
    assert r_done.status_code == 200
    assert r_done.json()["blocks"][0]["done"] is True

    # 3. Install strict zero-LLM tripwire: refreshing Daily Mainline / prereq diagnostics must NOT invoke any LLM
    llm_calls: list[str] = []

    def _forbid_llm(*args, **kwargs):
        llm_calls.append(f"llm_for({args}, {kwargs})")
        raise AssertionError("Daily Mainline refresh must NOT invoke any extra LLM call!")

    # 4. Cross-subject substantive learning via Notes (Math: 拉普拉斯变换)
    r_note = client.post(
        "/api/notes/create",
        json={
            "title": "拉普拉斯变换",
            "folder": "数学",
            "body": "# 拉普拉斯变换\n\n将时域微分方程转化为复频域代数方程的核心积分变换。\n\n## 收敛域与极点\n\n收敛域决定变换是否存在。\n",
            "frontmatter": {"tags": ["数学/拉普拉斯变换"]},
        },
    )
    assert r_note.status_code == 200

    monkeypatch.setattr(registry, "llm_for", _forbid_llm)
    switched_note_plan = client.get("/api/learn/plan").json()
    assert llm_calls == []

    # Completed CS check-in is preserved!
    done_blocks = [b for b in switched_note_plan["blocks"] if b.get("done")]
    assert any(b["title"] == done_title for b in done_blocks), f"Completed block lost: {switched_note_plan['blocks']}"

    # Unfinished blocks immediately cleared old CS topics and switched to 拉普拉斯变换!
    unfinished_titles = [b["title"] for b in switched_note_plan["blocks"] if not b.get("done")]
    assert any("拉普拉斯变换" in t for t in unfinished_titles), f"Expected 拉普拉斯变换 in {unfinished_titles}"
    assert not any("操作系统" in t or "计算机网络" in t for t in unfinished_titles), f"Stale CS blocks remained: {unfinished_titles}"
    assert switched_note_plan.get("mainline", {}).get("source") == "activity"
    assert "拉普拉斯变换" in (switched_note_plan.get("mainline", {}).get("topic") or "")

    # 5. Cross-subject substantive learning via Chat (Foreign Language: 日语动词て形变位) — zero LLM calls!
    sess = sessions.create_session(title="日语动词て形变位", mode="tutor", topic="日语动词て形变位")
    sessions.add_message(sess["id"], "user", "请系统讲解日语五段动词て形变位的音变规律和例句")
    sessions.add_message(sess["id"], "assistant", "五段动词て形按词尾假名分为促音便、拨音便、イ音便三类。")
    act = planner.record_chat_activity(sess["id"], topic="日语动词て形变位")
    assert llm_calls == []
    assert act.get("rerouted") is True

    switched_chat_plan = client.get("/api/learn/plan").json()
    assert llm_calls == []
    done_blocks_2 = [b for b in switched_chat_plan["blocks"] if b.get("done")]
    assert any(b["title"] == done_title for b in done_blocks_2)
    unfinished_titles_2 = [b["title"] for b in switched_chat_plan["blocks"] if not b.get("done")]
    assert any("日语动词て形变位" in t for t in unfinished_titles_2), f"Expected 日语动词て形变位 in {unfinished_titles_2}"
    assert not any("操作系统" in t or "计算机网络" in t for t in unfinished_titles_2)
    assert "日语动词て形变位" in (switched_chat_plan.get("mainline", {}).get("topic") or "")


def test_pin_lock_freezes_remaining_blocks_while_recording_study_time_and_events(client):
    """Slice 3 (Seam S2): Pin Lock persists across reloads; when pinned, cross-subject chat & note
    exploration records real study minutes, actual_explore, and concept_behavior_events without
    rewriting remaining plan blocks; unpinning re-enables real-time rerouting."""
    from app.harness import sessions

    client.post(
        "/api/learn/goals",
        json={
            "title": "计算机体系结构",
            "daily_minutes": 60,
            "concepts": ["数据结构", "操作系统", "计算机网络"],
        },
    )
    p0 = client.get("/api/learn/plan").json()
    assert p0["pinned"] is False
    client.post("/api/learn/plan/complete", json={"date": p0["date"], "index": 0, "done": True})

    # 1. Turn Pin Lock ON via public HTTP endpoint
    r_pin = client.post("/api/learn/plan/pin", json={"pinned": True})
    assert r_pin.status_code == 200
    assert r_pin.json()["pinned"] is True
    assert r_pin.json()["plan"]["pinned"] is True

    # Persists across reload
    p_locked = client.get("/api/learn/plan").json()
    assert p_locked["pinned"] is True
    locked_blocks_snapshot = [(b["kind"], b["title"], bool(b.get("done"))) for b in p_locked["blocks"]]

    # 2. Cross-subject Chat exploration while pinned
    sess = sessions.create_session(title="日语假名与动词变位", mode="tutor", topic="日语假名与动词变位")
    sessions.add_message(sess["id"], "user", "帮我梳理日语五十音和五段动词变形规则")
    sessions.add_message(sess["id"], "assistant", "五十音按清音、浊音与拗音分类。")
    act = planner.record_chat_activity(sess["id"], topic="日语假名与动词变位")
    assert act["pinned"] is True
    assert act["rerouted"] is False

    # 3. Cross-subject Note creation while pinned
    r_note = client.post(
        "/api/notes/create",
        json={
            "title": "有机化学亲核取代",
            "folder": "化学",
            "body": "# 有机化学亲核取代\n\nSN1 与 SN2 反应机理的动力学与立体化学特征对比。\n",
            "frontmatter": {"tags": ["化学/有机化学亲核取代"]},
        },
    )
    assert r_note.status_code == 200

    # Plan blocks MUST remain untouched!
    p_after = client.get("/api/learn/plan").json()
    assert p_after["pinned"] is True
    after_snapshot = [(b["kind"], b["title"], bool(b.get("done"))) for b in p_after["blocks"]]
    assert after_snapshot == locked_blocks_snapshot

    # Real study time, actual_explore, and concept_behavior_events MUST still be recorded!
    assert p_after["today_minutes"] >= 1
    assert p_after["today_chat_minutes"] >= 1
    assert any("日语" in str(ex.get("topic") or "") for ex in (p_after.get("actual_explore") or []))
    concepts = client.get("/api/graph/concepts").json()
    chem = next((c for c in concepts if c.get("name") == "有机化学亲核取代"), None)
    assert chem is not None
    evs = client.get(f"/api/graph/concepts/{chem['id']}/events").json()
    assert any(ev.get("event_type") == "note_written" for ev in evs.get("events") or [])

    # 4. Unpinning re-enables real-time rerouting on subsequent substantive learning
    r_unpin = client.post("/api/learn/plan/pin", json={"pinned": False})
    assert r_unpin.status_code == 200
    assert r_unpin.json()["pinned"] is False
    assert client.get("/api/learn/plan").json()["pinned"] is False

    r_note2 = client.post(
        "/api/notes/create",
        json={
            "title": "线性代数特征值分解",
            "folder": "数学",
            "body": "# 线性代数特征值分解\n\n相似对角化与谱分解定理。\n",
            "frontmatter": {"tags": ["数学/线性代数特征值分解"]},
        },
    )
    assert r_note2.status_code == 200
    p_rerouted = client.get("/api/learn/plan").json()
    assert p_rerouted["pinned"] is False
    assert any("线性代数特征值分解" in b["title"] for b in p_rerouted["blocks"] if not b.get("done"))
    assert p_rerouted["blocks"][0]["done"] is True


def test_empty_db_zero_template_recs_and_real_graph_fsrs_recommendations_after_learning(client):
    """Slice 4 (Seam S3): Empty DB (even with profile major set without starter seed) emits ZERO
    static template recommendations; after real concepts, graph edges & FSRS cards exist,
    prereq gaps, due reviews, vertical extensions & cross-discipline insights come 100% from real graph & FSRS."""
    from datetime import datetime, timedelta, timezone
    from app import db
    from app.graph import graph
    from app.learn import fsrs

    # 1. Fresh empty DB (and even after setting major with seed_starter=False): zero dead templates
    client.put("/api/learn/profile", json={"stage": "大学本科", "major": "计算机", "seed_starter": False})
    plan0 = client.get("/api/learn/plan").json()
    assert plan0["blocks"] == [] and plan0["empty"] is True
    assert plan0["mainline"]["source"] == "empty"
    assert client.get("/api/learn/recommendations").json() == []
    diag0 = client.get("/api/learn/prereq-diagnostics").json()
    assert diag0["anchor"] is None and diag0["nodes"] == []
    assert client.get("/api/learn/extensions").json() == []
    assert client.get("/api/learn/cross-insights").json() == []
    assert client.get("/api/learn/today-queue").json()["items"] == []
    bp0 = client.get("/api/learn/adaptive-home").json()
    assert bp0.get("has_real_learning") is False
    assert bp0.get("recommendations") == []

    # 2. Introduce real learned/learning concepts, graph edges & a decayed FSRS review card (NO preset goal)
    c_inner = _run(graph.upsert_concept("内积空间", "数学", "函数空间内积与正交性", status="learning"))
    graph.set_mastery(c_inner["id"], 0.28, "learning")
    c_fourier = _run(graph.upsert_concept("傅里叶分析", "数学", "周期与非周期信号频域分解", status="learning"))
    graph.set_mastery(c_fourier["id"], 0.45, "learning")
    graph.record_concept_event(c_fourier["id"], "dialogue_learning", {"source": "chat"})

    c_wavelet = _run(graph.upsert_concept("小波变换", "数学", "时频局部化多尺度分析", status="new"))
    c_filter = _run(graph.upsert_concept("信号频谱滤波", "电子", "硬件带通滤波与频域响应", status="learning"))
    graph.set_mastery(c_filter["id"], 0.40, "learning")

    graph.add_link(c_inner["id"], c_fourier["id"], "prereq", "傅里叶系数投影依赖内积正交性", confirmed=True)
    graph.add_link(c_fourier["id"], c_wavelet["id"], "extend", "从全局三角基推广到局部化小波基", confirmed=True)
    graph.add_link(c_fourier["id"], c_filter["id"], "cross", "数学频域分解与模拟电路滤波系统同构", confirmed=True, confidence=0.9)

    card = fsrs.new_card("concept", c_inner["id"], "内积空间中两函数正交的判定条件？", "内积为零")
    old_ts = fsrs._iso(datetime.now(timezone.utc) - timedelta(days=30))
    db.update(
        "review_cards",
        "id",
        card["id"],
        {"stability": 3.0, "difficulty": 5.5, "last_review": old_ts, "due": old_ts, "state": "review", "reps": 1},
    )

    # All 4 mechanisms now derive 100% from real graph neighborhood & FSRS forgetting curve
    bp1 = client.get("/api/learn/adaptive-home").json()
    assert bp1.get("has_real_learning") is True

    diag1 = client.get("/api/learn/prereq-diagnostics").json()
    assert diag1["anchor"]["id"] == c_fourier["id"]
    inner_node = next((n for n in diag1["red_nodes"] if n["id"] == c_inner["id"]), None)
    assert inner_node is not None and inner_node["retrievability"] < 0.6

    due1 = client.get("/api/learn/cards/due").json()
    assert any(c["id"] == card["id"] for c in due1)

    exts1 = client.get("/api/learn/extensions").json()
    assert len(exts1) >= 1
    assert exts1[0]["anchor_concept"] == "傅里叶分析"
    assert exts1[0]["target_concept"] == "小波变换"
    assert exts1[0]["anchor_engaged"] is True
    real_cids = {c_inner["id"], c_fourier["id"], c_wavelet["id"], c_filter["id"]}
    assert all(e["anchor_id"] in real_cids and e["target_id"] in real_cids for e in exts1)

    cross1 = client.get("/api/learn/cross-insights").json()
    assert len(cross1) == 1
    assert cross1[0]["anchor_known"] == "傅里叶分析"
    assert cross1[0]["target_concept"] == "信号频谱滤波"
    assert cross1[0]["anchor_engaged"] is True

    recs1 = client.get("/api/learn/recommendations").json()
    rec_kinds = {r["kind"] for r in recs1}
    assert {"gap", "review", "extension", "insight"} <= rec_kinds, f"Missing graph/FSRS rec kinds: {recs1}"
    valid_refs = {c_inner["id"], c_fourier["id"], c_wavelet["id"], c_filter["id"], card["id"]}
    for r in recs1:
        assert r.get("kind_label")
        assert "「" not in r["title"] and "」" not in r["title"]
        assert "「" not in (r.get("detail") or "") and "」" not in (r.get("detail") or "")
        assert any(ref in valid_refs for ref in (r.get("refs") or [])), f"Unbacked rec item: {r}"


def test_review_card_generation_stages_to_drafts_and_card_rating_syncs_today_reviews_and_plan_progress(client):
    """Slice 5 (Seam S4):
    - POST /api/learn/ai-arrange {kind: 'review'} stages generated cards into study_drafts with 0 formal review_cards created
      and does not wipe a pinned mainline;
    - POST /api/learn/cards/{id}/review immediately syncs plan.today_reviews, review block progress (in_progress/done),
      and top plan progress (rating=1 increments today_reviews & sets in_progress without falsely completing the review block;
      rating>=2 across all review block cards completes the block and advances plan progress ratio)."""
    from app.learn import fsrs

    # Seed 2 due cards + goal so today's plan contains a 'review' block plus 'new' block
    c1 = fsrs.new_card("concept", "euler", "欧拉公式是什么？", "$e^{i\\theta}=\\cos\\theta+i\\sin\\theta$")
    c2 = fsrs.new_card("concept", "shannon", "香农信息熵公式？", "$H(X)=-\\sum p_i\\log_2 p_i$")
    client.post("/api/learn/goals", json={"title": "数学物理方法", "daily_minutes": 60, "concepts": ["欧拉公式"]})
    plan0 = client.get("/api/learn/plan").json()
    rev_idx = next((i for i, b in enumerate(plan0["blocks"]) if b.get("kind") == "review"), None)
    assert rev_idx is not None
    assert plan0.get("today_reviews") == 0
    assert plan0["blocks"][rev_idx]["done"] is False

    # Pin mainline and trigger AI review card generation (modal button endpoint)
    client.post("/api/learn/plan/pin", json={"pinned": True})
    before_cards = client.get("/api/learn/cards/due").json()
    r_gen = client.post("/api/learn/ai-arrange", json={"kind": "review"})
    assert r_gen.status_code == 200
    gen_body = r_gen.json()
    assert gen_body["staged"] is True
    assert gen_body["drafts_created"] >= 1
    assert gen_body["created_cards"] == 0
    assert len(client.get("/api/learn/cards/due").json()) == len(before_cards)
    pending_drafts = client.get("/api/learn/drafts?status=pending&kind=card").json()
    assert len(pending_drafts) >= gen_body["drafts_created"]
    assert client.get("/api/learn/plan").json()["pinned"] is True

    # 1. Rate card 1 with rating=1 (没想起来): today_reviews -> 1, review block -> in_progress (NOT done!)
    r1 = client.post(f"/api/learn/cards/{c1['id']}/review", json={"rating": 1})
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1.get("today_reviews") == 1
    assert isinstance(body1.get("plan"), dict)
    assert body1["plan"]["today_reviews"] == 1
    assert body1["plan"]["blocks"][rev_idx]["in_progress"] is True
    assert body1["plan"]["blocks"][rev_idx]["done"] is False
    assert body1["plan"]["progress"]["status"] == "in_progress"

    # 2. Rate card 2 with rating=3 (记住了): today_reviews -> 2, reviewed_count -> 1, partial progress > 0
    r2 = client.post(f"/api/learn/cards/{c2['id']}/review", json={"rating": 3})
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["today_reviews"] == 2
    assert body2["plan"]["blocks"][rev_idx].get("reviewed_count") == 1
    assert body2["plan"]["blocks"][rev_idx]["done"] is False
    assert body2["plan"]["progress"]["ratio"] > 0.0

    # 3. Re-queued card 1 recalled with rating=3 (记住了): today_reviews -> 3, review block completes!
    r3 = client.post(f"/api/learn/cards/{c1['id']}/review", json={"rating": 3})
    assert r3.status_code == 200
    body3 = r3.json()
    assert body3["today_reviews"] == 3
    assert body3["plan"]["blocks"][rev_idx]["done"] is True
    assert body3["plan"]["progress"]["done"] >= 1
    assert body3["plan"]["progress"]["ratio"] > body2["plan"]["progress"]["ratio"]

    # Reload persists exact today_reviews & completed review block
    reloaded = client.get("/api/learn/plan").json()
    assert reloaded["today_reviews"] == 3
    assert reloaded["blocks"][rev_idx]["done"] is True


def test_newest_active_goal_takes_priority_and_wrong_question_logs_do_not_inflate_today_reviews(client):
    """Verifier findings regression:
    1) Adding a newer active goal (e.g. CS) while an older goal exists (e.g. demo Math) surfaces the newest goal in today's plan;
    2) Grading a practice question wrong (which initializes a kind='question' wrong-book card) does NOT inflate flashcard today_reviews."""
    # Older active goal + wrong question attempt (creates kind='question' review_log internally)
    client.post(
        "/api/learn/goals",
        json={"title": "旧数学目标", "daily_minutes": 60, "concepts": ["傅里叶级数", "欧拉公式", "换元积分"]},
    )
    q = exercises.add_question(None, "计算 sin(pi/2)", "numeric", answer="1", concepts=["傅里叶级数"])
    _run(exercises.grade(q["id"], "0"))  # wrong answer -> wrong_book card review_log(kind='question')

    # Newer active CS goal added afterward
    client.post(
        "/api/learn/goals",
        json={"title": "计算机核心课程", "daily_minutes": 60, "concepts": ["数据结构", "操作系统", "计算机网络"]},
    )
    plan = client.get("/api/learn/plan").json()
    new_titles = [b["title"] for b in plan["blocks"] if b.get("kind") == "new"]
    assert any("数据结构" in t for t in new_titles), f"Newest goal not prioritized in plan: {new_titles}"
    assert plan["today_reviews"] == 0, f"Wrong-book question log falsely inflated today_reviews: {plan['today_reviews']}"


def test_completed_block_followup_chat_preserves_unfinished_blocks_and_same_second_event_not_swallowed(client):
    """Code review regression (MAJOR #2 & #3):
    1) Follow-up chat on an already-checked-off block must NOT wipe remaining unfinished blocks;
    2) A same-second covered chat message must NOT swallow a newly created cross-subject note event."""
    from app.harness import sessions

    client.post(
        "/api/learn/goals",
        json={"title": "计算机基础", "daily_minutes": 60, "concepts": ["数据结构", "操作系统", "计算机网络"]},
    )
    p0 = client.get("/api/learn/plan").json()
    idx_ds = next(i for i, b in enumerate(p0["blocks"]) if "数据结构" in b["title"])
    client.post("/api/learn/plan/complete", json={"date": p0["date"], "index": idx_ds, "done": True})

    # 1) Follow-up chat on the ALREADY completed block '数据结构'
    s_done = sessions.create_session(title="数据结构", mode="tutor", topic="数据结构")
    sessions.add_message(s_done["id"], "user", "再帮我总结一下数据结构的时间复杂度对比")
    sessions.add_message(s_done["id"], "assistant", "数组随机访问 O(1)，链表插入删除 O(1)。")
    act = planner.record_chat_activity(s_done["id"], topic="数据结构")
    assert act["rerouted"] is False

    p_after_done_chat = client.get("/api/learn/plan").json()
    unfinished = [b["title"] for b in p_after_done_chat["blocks"] if not b.get("done")]
    assert any("操作系统" in t for t in unfinished), f"Unfinished CS blocks wiped on completed-block chat: {p_after_done_chat['blocks']}"

    # 2) In the SAME second, add a covered chat message AND a new cross-subject note event
    r_note = client.post(
        "/api/notes/create",
        json={
            "title": "西班牙语动词变位",
            "folder": "外语",
            "body": "# 西班牙语动词变位\n\n-ar/-er/-ir 陈述式现在时变位规则。\n",
            "frontmatter": {"tags": ["外语/西班牙语动词变位"]},
        },
    )
    assert r_note.status_code == 200
    sessions.add_message(s_done["id"], "user", "顺便再看一眼数据结构链表反转")
    p_switched = client.get("/api/learn/plan").json()
    unfinished2 = [b["title"] for b in p_switched["blocks"] if not b.get("done")]
    assert any("西班牙语动词变位" in t for t in unfinished2), f"Cross-subject note swallowed by same-second covered chat: {unfinished2}"


def test_private_vault_isolation_due_card_non_starvation_vertical_mainline_and_agent_turn(client):
    """Code review regression (MAJOR #1, #4, #5 & real agent.run_turn):
    1) _private and custom private_folders notes NEVER trigger has_real_learning or Daily Mainline;
    2) >=5 overdue kind='question' wrong-book cards never starve real concept flashcards in recommendations();
    3) vertical_extensions() prioritizes the live cross-subject mainline over an older preset CS goal;
    4) real agent.run_turn cross-subject chat reroutes Daily Mainline while preserving completed check-ins."""
    from datetime import datetime, timedelta, timezone
    from app import db
    from app.graph import graph
    from app.harness import agent, sessions
    from app.learn import fsrs

    # 1) Privacy wall: default _private and custom private_folders must NOT mark empty DB as having real learning
    client.post("/api/notes/create", json={"title": "绝密草稿", "folder": "_private", "body": "# 绝密草稿\n机密内容"})
    assert client.get("/api/learn/adaptive-home").json()["has_real_learning"] is False
    client.put("/api/system/preferences", json={"privacy": {"private_folders": ["_private", "secret_diary"]}})
    client.post("/api/notes/create", json={"title": "个人隐私计划", "folder": "secret_diary", "body": "# 个人隐私计划\n私密计划"})
    bp_priv = client.get("/api/learn/adaptive-home").json()
    assert bp_priv["has_real_learning"] is False
    assert bp_priv["recommendations_source"] == "empty"
    p_priv = client.get("/api/learn/plan").json()
    assert p_priv["blocks"] == [] and p_priv["empty"] is True
    assert "绝密草稿" not in str(p_priv) and "个人隐私计划" not in str(p_priv)

    # 2) >=5 overdue kind='question' cards must NOT starve concept flashcards in recommendations()
    old_due = fsrs._iso(datetime.now(timezone.utc) - timedelta(days=5))
    for i in range(6):
        qc = fsrs.new_card("question", f"q_{i}", f"错题卡片 {i}", "答案")
        db.update("review_cards", "id", qc["id"], {"due": old_due})
    fc = fsrs.new_card("concept", "c_flash_1", "拉普拉斯变换的收敛域定义？", "使积分绝对收敛的复平面区域")
    recs = client.get("/api/learn/recommendations").json()
    assert any(r["kind"] == "review" and fc["id"] in (r.get("refs") or []) for r in recs), f"Concept flashcard starved: {recs}"

    # 3) Preset CS goal + check off 1 block + real agent.run_turn cross-subject Math chat -> reroutes mainline
    #    AND vertical_extensions() prioritizes the switched Math mainline over older CS goal
    c_cs = _run(graph.upsert_concept("数据结构", "计算机科学", "线性表与树", status="learning"))
    graph.set_mastery(c_cs["id"], 0.5, "learning")
    graph.record_concept_event(c_cs["id"], "dialogue_learning", {"source": "test"})
    c_cs_ext = _run(graph.upsert_concept("跳表与布隆过滤器", "计算机科学", "概率数据结构", status="new"))
    graph.add_link(c_cs["id"], c_cs_ext["id"], "extend", "数据结构进阶", confirmed=True)

    client.post("/api/learn/goals", json={"title": "计算机核心课程", "daily_minutes": 60, "concepts": ["数据结构", "操作系统"]})
    p_cs = client.get("/api/learn/plan").json()
    idx_cs = next(i for i, b in enumerate(p_cs["blocks"]) if "数据结构" in b["title"])
    client.post("/api/learn/plan/complete", json={"date": p_cs["date"], "index": idx_cs, "done": True})

    c_math = _run(graph.upsert_concept("拉普拉斯变换", "数学", "复频域积分变换", status="learning"))
    graph.set_mastery(c_math["id"], 0.45, "learning")
    for ext_name, ext_desc in (
        ("Z 变换与离散系统", "由连续拉普拉斯变换推广到离散 Z 变换"),
        ("传递函数与频域响应", "复频域系统传递函数与零极点建模"),
        ("复频域稳定性分析", "由左半平面极点分布判定系统稳定"),
    ):
        c_me = _run(graph.upsert_concept(ext_name, "数学", ext_desc, status="new"))
        graph.add_link(c_math["id"], c_me["id"], "extend", ext_desc, confirmed=True)

    s_math = sessions.create_session(title="拉普拉斯变换", mode="tutor", topic="拉普拉斯变换")

    async def _run_real_turns():
        ev1 = [ev async for ev in agent.run_turn(s_math["id"], "请帮我系统讲解拉普拉斯变换的核心定义与物理直觉")]
        ev2 = [ev async for ev in agent.run_turn(s_math["id"], "拉普拉斯变换的收敛域和极点位置有什么直接联系？")]
        return ev1, ev2

    _, ev2 = _run(_run_real_turns())
    assert any(ev.get("type") == "daily_dirty" for ev in ev2)

    p_live = client.get("/api/learn/plan").json()
    assert any(b.get("done") and "数据结构" in b["title"] for b in p_live["blocks"])
    assert any(not b.get("done") and "拉普拉斯变换" in b["title"] for b in p_live["blocks"])
    assert p_live["mainline"]["source"] == "activity"

    exts = client.get("/api/learn/extensions").json()
    assert exts and exts[0]["anchor_concept"] == "拉普拉斯变换" and exts[0]["subject"] == "数学", (
        f"Expected live Math mainline extension first ahead of older CS goal, got: {exts}"
    )






