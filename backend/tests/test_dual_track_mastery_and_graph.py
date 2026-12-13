"""Ticket 09 垂直切片 TDD：双轨概念掌握度状态机（双证据从严 + 显式手标 + 错题温和回调与毕业清债）、
练习任务取消勾选持久化，以及知识网私密隔离与阈值统一。"""
from __future__ import annotations

import asyncio


def test_passive_note_reads_strictly_capped_at_072_without_quiz_or_feynman(client):
    """Seam 1：重复打开浏览概念关联笔记（无测验或费曼口述通过证据）时，掌握度严格封顶 <= 0.72 且不自动 mastered。"""
    created_note = client.post(
        "/api/notes/create",
        json={
            "title": "拉普拉斯变换",
            "folder": "数学",
            "body": "# 拉普拉斯变换\n\n把时域微分方程映射到复频域代数方程。\n",
            "frontmatter": {"tags": ["数学/拉普拉斯变换"]},
        },
    )
    assert created_note.status_code == 200
    note_path = created_note.json()["path"]

    concepts = client.get("/api/graph/concepts").json()
    target = next((c for c in concepts if c.get("note_path") == note_path or c["name"] == "拉普拉斯变换"), None)
    assert target is not None
    cid = target["id"]

    # 模拟反复打开浏览该概念关联笔记 15 次，以及重复保存笔记与卡片点击
    for _ in range(15):
        r_read = client.get("/api/notes/read", params={"path": note_path})
        assert r_read.status_code == 200
    r_write = client.put(
        "/api/notes/write",
        json={"path": note_path, "content": "# 拉普拉斯变换\n\n#数学/拉普拉斯变换\n\n重复浏览补充一行笔记。\n"},
    )
    assert r_write.status_code == 200
    r_touch = client.post(f"/api/graph/concepts/{cid}/events", json={"event_type": "touched"})
    assert r_touch.status_code == 200

    c_after = client.get(f"/api/graph/concepts/{cid}").json()
    ev_info = client.get(f"/api/graph/concepts/{cid}/events").json()
    ev_types = [e["event_type"] for e in ev_info["events"]]
    req = ev_info["mastery_requirements"]

    assert "note_viewed" in ev_types
    assert float(c_after["mastery"]) <= 0.72
    assert c_after["status"] != "mastered"
    assert req["can_master"] is False
    assert req["passive_cap"] == 0.72
    assert req["active_verified"] is False

    # 仅在补充费曼/对话理解通过证据（或测验通过）后，配合已有笔记才自动晋升为已掌握
    r_feynman = client.post(
        f"/api/graph/concepts/{cid}/events",
        json={"event_type": "dialogue_understood", "detail": "费曼口述推导通过"},
    )
    assert r_feynman.status_code == 200
    body = r_feynman.json()
    assert body["status"] == "mastered"
    assert float(body["mastery"]) >= 0.80
    assert body["mastery_requirements"]["can_master"] is True
    assert body["mastery_requirements"]["attribution_source"] == "dual_evidence"


def test_manual_mastery_override_graph_and_notes_records_attribution(client):
    """Seam 2：显式触发“标为学会”或滑块手动调节时，统一走 record_concept_event(user_manual_mastery) 立即生效并记录来源。"""
    c = client.post(
        "/api/graph/concepts",
        json={"name": "傅里叶变换", "subject": "数学", "summary": "时频域积分变换"},
    ).json()
    cid = c["id"]

    # 无笔记无对话时，手动点击“标为学会”立即生效，不受 0.72 自动封顶约束
    r_btn = client.put(
        f"/api/graph/concepts/{cid}/mastery",
        json={"mastery": 0.92, "status": "mastered", "source": "graph_drawer_button", "reason": "已有前置基础"},
    )
    assert r_btn.status_code == 200
    d_btn = r_btn.json()
    assert d_btn["status"] == "mastered"
    assert abs(float(d_btn["mastery"]) - 0.92) < 1e-6
    assert d_btn["mastery_requirements"]["manual_override_active"] is True
    assert d_btn["mastery_requirements"]["attribution_source"] == "graph_drawer_button"

    evs = client.get(f"/api/graph/concepts/{cid}/events").json()["events"]
    assert evs[0]["event_type"] == "user_manual_mastery"
    assert evs[0]["payload"]["source"] == "graph_drawer_button"
    assert abs(float(evs[0]["payload"]["mastery"]) - 0.92) < 1e-6

    # 拖动掌握度滑块至 58% 立即生效并记录滑块归因
    r_slider = client.put(
        f"/api/graph/concepts/{cid}/mastery",
        json={"mastery": 0.58, "source": "graph_drawer_slider"},
    )
    assert r_slider.status_code == 200
    d_slider = r_slider.json()
    assert abs(float(d_slider["mastery"]) - 0.58) < 1e-6
    assert d_slider["status"] != "mastered"
    assert d_slider["mastery_requirements"]["attribution_source"] == "graph_drawer_slider"

    # 笔记页排期 (+3天) 不虚抬至 mastered；显式点击笔记“已掌握”则记录 user_manual_mastery
    note = client.post(
        "/api/notes/create",
        json={
            "title": "特征值分解",
            "folder": "线代",
            "body": "# 特征值分解\n\n$Ax=\\lambda x$\n",
            "frontmatter": {"tags": ["线代/特征值分解"]},
        },
    ).json()
    c_ev = next(x for x in client.get("/api/graph/concepts").json() if x.get("note_path") == note["path"])
    r_sched = client.post("/api/notes/review", json={"path": note["path"], "days": 3})
    assert r_sched.status_code == 200
    c_after_sched = client.get(f"/api/graph/concepts/{c_ev['id']}").json()
    assert c_after_sched["status"] != "mastered"
    assert float(c_after_sched["mastery"]) <= 0.72

    r_man = client.post("/api/notes/review", json={"path": note["path"], "mastery_state": "mastered"})
    assert r_man.status_code == 200
    ev_note = client.get(f"/api/graph/concepts/{c_ev['id']}/events").json()
    assert ev_note["events"][0]["event_type"] == "user_manual_mastery"
    assert ev_note["mastery_requirements"]["manual_override_active"] is True
    assert client.get(f"/api/graph/concepts/{c_ev['id']}").json()["status"] == "mastered"


def test_wrong_answer_decays_manual_mastery_and_clears_on_graduation_or_reoverride(client):
    """Seam 3：手动标为学会后在练习中答错绑定该概念的真题时，记录 wrong_debt、温和回调并附可读原因；
    连续答对 3 次毕业自动解除错题债务并恢复，亦可随时再次手动覆盖。"""
    c = client.post(
        "/api/graph/concepts",
        json={"name": "欧拉公式", "subject": "数学", "summary": "$e^{i\\pi}+1=0$"},
    ).json()
    cid = c["id"]

    # 1. 手动标为学会
    r_man = client.put(
        f"/api/graph/concepts/{cid}/mastery",
        json={"mastery": 0.95, "status": "mastered", "source": "graph_drawer_button"},
    )
    assert r_man.status_code == 200
    assert r_man.json()["status"] == "mastered" and abs(r_man.json()["mastery"] - 0.95) < 1e-6

    # 2. 创建绑定该概念的真题并答错
    q = client.post(
        "/api/learn/questions",
        json={
            "stem": "计算 $e^{i\\pi} + 1$ 的值",
            "qtype": "numeric",
            "answer": "0",
            "explanation": "由欧拉公式 $e^{i\\pi} = -1$ 得 $-1 + 1 = 0$。",
            "concepts": ["欧拉公式"],
            "difficulty": 0.5,
        },
    ).json()

    r_wrong = client.post("/api/learn/grade", json={"question_id": q["id"], "answer": "2"})
    assert r_wrong.status_code == 200
    gd = r_wrong.json()
    assert gd["correct"] is False
    updates = gd.get("concept_updates") or []
    hit_upd = next((u for u in updates if u.get("concept_id") == cid), None)
    assert hit_upd is not None
    assert hit_upd["event_type"] == "wrong_debt"
    assert hit_upd["status"] == "review"
    assert 0.0 < float(hit_upd["mastery"]) <= 0.45
    assert hit_upd["reason"] and ("答错" in hit_upd["reason"] or "错题" in hit_upd["reason"])

    c_decayed = client.get(f"/api/graph/concepts/{cid}").json()
    assert c_decayed["status"] == "review"
    assert 0.0 < float(c_decayed["mastery"]) <= 0.45

    ev_after_wrong = client.get(f"/api/graph/concepts/{cid}/events").json()
    assert ev_after_wrong["events"][0]["event_type"] == "wrong_debt"
    assert ev_after_wrong["mastery_requirements"]["has_debt"] is True
    assert ev_after_wrong["mastery_requirements"]["decay_reason"]

    # 3. 连续答对前 2 次（尚未满 3 次毕业），仍处于错题债务待巩固态
    for expected_streak in (1, 2):
        r_ok = client.post("/api/learn/grade", json={"question_id": q["id"], "answer": "0"})
        assert r_ok.status_code == 200
        assert r_ok.json()["wrong_book"]["streak"] == expected_streak
        assert r_ok.json()["wrong_book"]["graduated"] is False
        c_mid = client.get(f"/api/graph/concepts/{cid}").json()
        assert c_mid["status"] == "review"
        assert client.get(f"/api/graph/concepts/{cid}/events").json()["mastery_requirements"]["has_debt"] is True

    # 4. 第 3 次答对毕业 -> 自动记录 debt_cleared，解除错题债务并恢复手标掌握态
    r_grad = client.post("/api/learn/grade", json={"question_id": q["id"], "answer": "0"})
    assert r_grad.status_code == 200
    assert r_grad.json()["wrong_book"]["graduated"] is True
    ev_after_grad = client.get(f"/api/graph/concepts/{cid}/events").json()
    assert ev_after_grad["events"][0]["event_type"] == "debt_cleared"
    assert ev_after_grad["mastery_requirements"]["has_debt"] is False
    c_restored = client.get(f"/api/graph/concepts/{cid}").json()
    assert c_restored["status"] == "mastered"
    assert float(c_restored["mastery"]) >= 0.80

    # 5. 再次答错后，用户也可直接再次手动覆盖解除债务
    client.post("/api/learn/grade", json={"question_id": q["id"], "answer": "99"})
    assert client.get(f"/api/graph/concepts/{cid}/events").json()["mastery_requirements"]["has_debt"] is True
    r_reover = client.put(
        f"/api/graph/concepts/{cid}/mastery",
        json={"mastery": 0.90, "status": "mastered", "source": "graph_drawer_button", "reason": "手滑答错手动恢复"},
    )
    assert r_reover.status_code == 200
    assert r_reover.json()["status"] == "mastered"
    assert abs(float(r_reover.json()["mastery"]) - 0.90) < 1e-6
    assert r_reover.json()["mastery_requirements"]["has_debt"] is False


def test_practice_plan_task_uncheck_persists_including_attempted_practice_block(client):
    """Seam 4：练习页勾选与取消勾选学习任务均准确持久化，即便练习块题目当日已作答过也不会在取消勾选或刷新后回弹为已完成。"""
    q = client.post(
        "/api/learn/questions",
        json={
            "stem": "计算 $2 + 3$ 的值",
            "qtype": "numeric",
            "answer": "5",
            "concepts": ["基础运算"],
        },
    ).json()
    client.post("/api/learn/goals", json={"title": "高数冲刺", "daily_minutes": 60, "concepts": ["基础运算"]})
    plan = client.get("/api/learn/plan", params={"regenerate": True}).json()
    assert len(plan["blocks"]) >= 1
    plan_date = plan["date"]

    # 1. 普通任务块：勾选 -> 取消勾选 -> 刷新读取，均准确持久化
    r_check = client.post("/api/learn/plan/complete", json={"date": plan_date, "index": 0, "done": True})
    assert r_check.status_code == 200
    assert r_check.json()["blocks"][0]["done"] is True
    assert client.get("/api/learn/plan", params={"date": plan_date}).json()["blocks"][0]["done"] is True

    r_uncheck = client.post("/api/learn/plan/complete", json={"date": plan_date, "index": 0, "done": False})
    assert r_uncheck.status_code == 200
    assert r_uncheck.json()["blocks"][0]["done"] is False
    reloaded = client.get("/api/learn/plan", params={"date": plan_date}).json()
    assert reloaded["blocks"][0]["done"] is False

    # 2. 练习块（kind='practice'）：即便其题目当日已全部作答，手动取消勾选也必须持久化为 False 且刷新不回弹
    p_idx = next((i for i, b in enumerate(reloaded["blocks"]) if b.get("kind") == "practice"), None)
    assert p_idx is not None
    client.post("/api/learn/grade", json={"question_id": q["id"], "answer": "5"})
    auto_done_plan = client.get("/api/learn/plan", params={"date": plan_date}).json()
    assert auto_done_plan["blocks"][p_idx]["done"] is True

    r_p_uncheck = client.post("/api/learn/plan/complete", json={"date": plan_date, "index": p_idx, "done": False})
    assert r_p_uncheck.status_code == 200
    assert r_p_uncheck.json()["blocks"][p_idx]["done"] is False
    after_reload = client.get("/api/learn/plan", params={"date": plan_date}).json()
    assert after_reload["blocks"][p_idx]["done"] is False
    assert after_reload["progress"]["done"] == sum(1 for b in after_reload["blocks"] if b.get("done"))

    # 3. 越界 index 返回明确 400
    assert client.post("/api/learn/plan/complete", json={"date": plan_date, "index": 999, "done": False}).status_code == 400


def test_graph_export_dual_track_metadata_threshold_080_and_private_exclusion(client):
    """Seam 5a：统一 MASTERED_AT=0.80、/api/graph 与 /source 严禁泄露私密目录笔记，并导出双轨归因元数据。"""
    priv = client.post(
        "/api/notes/create",
        json={"title": "私密手稿", "folder": "_private", "body": "# 私密手稿\n\n机密内容绝不外泄。\n"},
    )
    assert priv.status_code == 200
    priv_path = priv.json()["path"]

    c = client.post("/api/graph/concepts", json={"name": "私密手稿", "subject": "测试"}).json()
    cid = c["id"]

    # /api/graph 与 /source 均严禁暴露 _private 笔记路径或正文
    g_data = client.get("/api/graph").json()
    assert all(n.get("note_path") != priv_path for n in g_data["nodes"])
    src = client.get(f"/api/graph/concepts/{cid}/source").json()
    assert src["source"]["kind"] == "empty"
    assert "机密内容" not in str(src)

    # 统一 0.80 掌握门槛：0.79 不为 mastered，0.80 为 mastered
    r79 = client.put(f"/api/graph/concepts/{cid}/mastery", json={"mastery": 0.79})
    assert r79.status_code == 200 and r79.json()["status"] != "mastered"
    r80 = client.put(f"/api/graph/concepts/{cid}/mastery", json={"mastery": 0.80, "source": "graph_drawer_slider"})
    assert r80.status_code == 200 and r80.json()["status"] == "mastered"

    # /api/graph 节点导出携带双轨归因字段
    g_data2 = client.get("/api/graph").json()
    node = next(n for n in g_data2["nodes"] if n["id"] == cid)
    assert node["attribution_source"] == "graph_drawer_slider"
    assert node["manual_override_active"] is True
    assert node["has_debt"] is False


def test_delete_and_merge_concepts_sync_behavior_events(client):
    """Seam 5b：合并概念迁移行为事件使双证据无损继承，删除概念级联清理行为事件无孤儿残留。"""
    from app import db

    keep = client.post("/api/graph/concepts", json={"name": "傅里叶分析", "subject": "数学"}).json()
    drop = client.post("/api/graph/concepts", json={"name": "频域分解", "subject": "数学"}).json()
    client.post(f"/api/graph/concepts/{keep['id']}/events", json={"event_type": "note_written", "note_path": "数学/傅里叶.md"})
    client.post(f"/api/graph/concepts/{drop['id']}/events", json={"event_type": "dialogue_understood"})

    r_merge = client.post("/api/graph/concepts/merge", json={"keep_id": keep["id"], "drop_id": drop["id"]})
    assert r_merge.status_code == 200
    ev_keep = client.get(f"/api/graph/concepts/{keep['id']}/events").json()
    assert ev_keep["mastery_requirements"]["can_master"] is True
    assert ev_keep["mastery_requirements"]["dialogue_understood"] is True
    assert ev_keep["mastery_requirements"]["note_written"] is True

    r_del = client.delete(f"/api/graph/concepts/{keep['id']}")
    assert r_del.status_code == 200
    rem = db.q(
        "SELECT id FROM concept_behavior_events WHERE concept_id IN (?, ?)",
        (keep["id"], drop["id"]),
    )
    assert rem == []


def test_manual_override_survives_note_views_spam_reads_and_manual_lowering(client):
    """回归：手标 0.75 打开笔记不被压回 0.72；130 次浏览不冲掉手标归因；双证据已掌握后手动调低不被 touched/note_viewed 回弹。"""
    note = client.post(
        "/api/notes/create",
        json={
            "title": "卷积定理",
            "folder": "信号",
            "body": "# 卷积定理\n\n时域卷积对应频域乘积。\n",
            "frontmatter": {"tags": ["信号/卷积定理"]},
        },
    ).json()
    note_path = note["path"]
    c = next(x for x in client.get("/api/graph/concepts").json() if x.get("name") == "卷积定理")
    cid = c["id"]

    # 1) 手动滑块标为 0.75（未达 0.80），随后反复浏览 130 次笔记
    r75 = client.put(f"/api/graph/concepts/{cid}/mastery", json={"mastery": 0.75, "source": "graph_drawer_slider"})
    assert r75.status_code == 200
    assert abs(float(r75.json()["mastery"]) - 0.75) < 1e-6

    for _ in range(130):
        assert client.get("/api/notes/read", params={"path": note_path}).status_code == 200

    c_after = client.get(f"/api/graph/concepts/{cid}").json()
    ev_info = client.get(f"/api/graph/concepts/{cid}/events").json()
    g_node = next(n for n in client.get("/api/graph").json()["nodes"] if n["id"] == cid)
    assert abs(float(c_after["mastery"]) - 0.75) < 1e-6
    assert ev_info["mastery_requirements"]["manual_override_active"] is True
    assert ev_info["mastery_requirements"]["attribution_source"] == "graph_drawer_slider"
    assert g_node["attribution_source"] == "graph_drawer_slider"

    # 2) 双证据齐全进入 mastered 后，用户手动调低至 0.50 -> touched / note_viewed 不得回弹为 mastered
    r_feyn = client.post(f"/api/graph/concepts/{cid}/events", json={"event_type": "dialogue_understood"})
    assert r_feyn.status_code == 200
    assert r_feyn.json()["status"] == "mastered"

    r_low = client.put(f"/api/graph/concepts/{cid}/mastery", json={"mastery": 0.50, "source": "graph_drawer_slider"})
    assert r_low.status_code == 200
    assert r_low.json()["status"] != "mastered"
    assert abs(float(r_low.json()["mastery"]) - 0.50) < 1e-6

    client.post(f"/api/graph/concepts/{cid}/events", json={"event_type": "touched"})
    client.get("/api/notes/read", params={"path": note_path})
    c_stay = client.get(f"/api/graph/concepts/{cid}").json()
    req_stay = client.get(f"/api/graph/concepts/{cid}/events").json()["mastery_requirements"]
    assert c_stay["status"] != "mastered"
    assert abs(float(c_stay["mastery"]) - 0.50) < 1e-6
    assert req_stay["attribution_source"] == "graph_drawer_slider"


def test_post_graduation_emits_quiz_passed_and_zero_mastery_wrong_stays_zero(client):
    """回归：0 掌握度答错不凭空抬升至 0.25；已毕业错题再次答对发 quiz_passed 而非重复 debt_cleared。"""
    c = client.post("/api/graph/concepts", json={"name": "泰勒展开", "subject": "数学"}).json()
    cid = c["id"]
    q = client.post(
        "/api/learn/questions",
        json={
            "stem": "计算 $\\sin(0)$ 的值",
            "qtype": "numeric",
            "answer": "0",
            "concepts": ["泰勒展开"],
        },
    ).json()

    # 1) 初始 0.0 掌握度答错：保持 0.0（不虚抬至 0.25），状态进入 review
    r_w = client.post("/api/learn/grade", json={"question_id": q["id"], "answer": "1"})
    assert r_w.status_code == 200
    c_w = client.get(f"/api/graph/concepts/{cid}").json()
    assert float(c_w["mastery"]) == 0.0
    assert c_w["status"] == "review"

    # 2) 连对 3 次毕业发 debt_cleared，第 4 次再答对只发 quiz_passed
    for _ in range(2):
        r_mid = client.post("/api/learn/grade", json={"question_id": q["id"], "answer": "0"}).json()
        assert r_mid["concept_updates"][0]["event_type"] == "quiz_passed"
    r_grad = client.post("/api/learn/grade", json={"question_id": q["id"], "answer": "0"}).json()
    assert r_grad["wrong_book"]["graduated"] is True
    assert r_grad["concept_updates"][0]["event_type"] == "debt_cleared"

    r_4th = client.post("/api/learn/grade", json={"question_id": q["id"], "answer": "0"}).json()
    assert r_4th["concept_updates"][0]["event_type"] == "quiz_passed"


def test_note_review_targets_main_concept_put_routes_mastery_and_private_note_id_blocked(client):
    """回归：含字母序靠前 H2 子标题的笔记手标命中主概念；PUT /concepts/{cid} 改掌握度统一记事件；_private 合成 note_id 严禁泄露。"""
    import hashlib

    note = client.post(
        "/api/notes/create",
        json={
            "title": "线性代数基础",
            "folder": "线代",
            "body": "# 线性代数基础\n\n## A_前置向量\n\n向量与线性组合定义。\n",
            "frontmatter": {"tags": ["线代/线性代数基础"]},
        },
    ).json()
    concepts = client.get("/api/graph/concepts").json()
    main_c = next(c for c in concepts if c["name"] == "线性代数基础")
    sub_c = client.post(
        "/api/graph/concepts",
        json={"name": "A_前置向量", "subject": "线代", "note_path": note["path"]},
    ).json()

    r_rev = client.post("/api/notes/review", json={"path": note["path"], "mastery_state": "mastered"})
    assert r_rev.status_code == 200
    assert client.get(f"/api/graph/concepts/{main_c['id']}").json()["status"] == "mastered"
    assert client.get(f"/api/graph/concepts/{sub_c['id']}").json()["status"] != "mastered"

    # PUT /api/graph/concepts/{cid} 带 mastery 必须走 record_concept_event(user_manual_mastery)
    r_patch = client.put(f"/api/graph/concepts/{sub_c['id']}", json={"mastery": 0.88})
    assert r_patch.status_code == 200
    evs_sub = client.get(f"/api/graph/concepts/{sub_c['id']}/events").json()["events"]
    assert evs_sub[0]["event_type"] == "user_manual_mastery"

    # _private 笔记合成 note_<sha1> 访问 /source 或 /mastery 必须 404
    priv = client.post(
        "/api/notes/create",
        json={"title": "日记秘密", "folder": "_private", "body": "# 日记秘密\n\n绝密正文。\n"},
    ).json()
    syn_id = "note_" + hashlib.sha1(str(priv["path"]).encode("utf-8")).hexdigest()[:12]
    assert client.get(f"/api/graph/concepts/{syn_id}/source").status_code == 404
    assert client.put(f"/api/graph/concepts/{syn_id}/mastery", json={"mastery": 0.9}).status_code == 404





