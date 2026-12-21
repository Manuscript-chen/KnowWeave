"""Ticket 02: 单一 Pydantic 配置真值、全局默认零点切日时钟与个人资料单源对齐。"""
from __future__ import annotations

import pytest
from pydantic import ValidationError


# =====================================================================
# Slice A: AppPreferencesSchema 单一配置真值与严格边界校验（拒绝静默钳位）
# =====================================================================
def test_schema_defaults_and_bounds():
    from app.config import AppPreferencesSchema, AppearancePrefs, ProfilePrefs, SprintConfigPrefs

    cfg = AppPreferencesSchema()
    assert cfg.sprint_config.rollover_hour == 0
    assert cfg.profile.daily_minutes == 60
    assert cfg.appearance.font_size == 15
    assert cfg.appearance.math_scale == 1.04
    assert cfg.appearance.density == "comfortable"
    assert cfg.appearance.theme == "light"
    assert cfg.appearance.ui_skin == "atelier"
    assert cfg.appearance.language == "zh-CN"

    # 边界合法值
    assert SprintConfigPrefs(rollover_hour=0, daily_minutes=1).rollover_hour == 0
    assert SprintConfigPrefs(rollover_hour=12, daily_minutes=720).rollover_hour == 12
    assert ProfilePrefs(daily_minutes=1).daily_minutes == 1
    assert ProfilePrefs(daily_minutes=720).daily_minutes == 720
    assert AppearancePrefs(font_size=12, math_scale=0.85, density="compact", theme="auto", ui_skin="pure", language="en").theme == "auto"

    # 越界值必须直接抛出 ValidationError
    for bad_rh in (-1, 13, 24):
        with pytest.raises(ValidationError):
            SprintConfigPrefs(rollover_hour=bad_rh)

    for bad_dm in (0, -5, 721, 1440):
        with pytest.raises(ValidationError):
            ProfilePrefs(daily_minutes=bad_dm)
        with pytest.raises(ValidationError):
            SprintConfigPrefs(daily_minutes=bad_dm)

    with pytest.raises(ValidationError):
        AppearancePrefs(font_size=11)
    with pytest.raises(ValidationError):
        AppearancePrefs(font_size=23)
    with pytest.raises(ValidationError):
        AppearancePrefs(math_scale=0.5)
    with pytest.raises(ValidationError):
        AppearancePrefs(math_scale=1.5)
    with pytest.raises(ValidationError):
        AppearancePrefs(density="dense")
    with pytest.raises(ValidationError):
        AppearancePrefs(theme="solarized")
    with pytest.raises(ValidationError):
        AppearancePrefs(ui_skin="retro")
    with pytest.raises(ValidationError):
        AppearancePrefs(language="fr")


def test_sprint_config_defaults_to_midnight_and_rejects_invalid_bounds(client):
    r_get = client.get("/api/learn/sprint-config")
    assert r_get.status_code == 200
    assert r_get.json()["rollover_hour"] == 0
    assert r_get.json()["daily_minutes"] == 60

    # 越界值不得静默钳位，必须返回 400 或 422
    for payload in (
        {"daily_minutes": 0, "rollover_hour": 0},
        {"daily_minutes": -10, "rollover_hour": 0},
        {"daily_minutes": 721, "rollover_hour": 0},
        {"daily_minutes": 60, "rollover_hour": -1},
        {"daily_minutes": 60, "rollover_hour": 13},
        {"daily_minutes": 60, "buffer_days": 15},
    ):
        res = client.put("/api/learn/sprint-config", json=payload)
        assert res.status_code in (400, 422), f"Expected 400/422 for {payload}, got {res.status_code}: {res.text}"

    # 合法值正常落库
    ok = client.put("/api/learn/sprint-config", json={"daily_minutes": 90, "rollover_hour": 4, "buffer_days": 5})
    assert ok.status_code == 200
    assert ok.json()["rollover_hour"] == 4
    assert ok.json()["daily_minutes"] == 90


def test_system_preferences_rejects_out_of_bounds_without_clamping(client):
    bad_payloads = [
        {"profile": {"daily_minutes": 0}},
        {"profile": {"daily_minutes": -1}},
        {"profile": {"daily_minutes": 721}},
        {"sprint_config": {"rollover_hour": -1}},
        {"sprint_config": {"rollover_hour": 13}},
        {"rollover_hour": 15},
        {"appearance": {"font_size": 10}},
        {"appearance": {"font_size": 25}},
        {"appearance": {"math_scale": 0.7}},
        {"appearance": {"density": "ultra"}},
        {"appearance": {"theme": "midnight"}},
        {"appearance": {"ui_skin": "neon"}},
        {"appearance": {"language": "es"}},
    ]
    for payload in bad_payloads:
        res = client.put("/api/system/preferences", json=payload)
        assert res.status_code in (400, 422), f"Expected 400/422 for {payload}, got {res.status_code}: {res.text}"

    # 确认未被污染为静默钳位值，且合法边界可通过
    ok = client.put(
        "/api/system/preferences",
        json={
            "profile": {"daily_minutes": 720},
            "sprint_config": {"rollover_hour": 12},
            "appearance": {"font_size": 22, "math_scale": 1.4, "density": "compact", "theme": "auto", "ui_skin": "classic", "language": "en"},
        },
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["profile"]["daily_minutes"] == 720
    assert data["sprint_config"]["rollover_hour"] == 12
    assert data["appearance"]["theme"] == "auto"


# =====================================================================
# Slice B: rollover_hour 统一逻辑日时钟（本地 02:30 下 0 vs 4 全站同口径）
# =====================================================================
def test_logical_today_and_bounds_at_0230_with_tz_offset():
    from datetime import datetime, timedelta, timezone
    from app.config import logical_day_bounds_utc, logical_today

    tz_plus8 = timezone(timedelta(hours=8))
    # 本地 2026-12-14 02:30+08:00 对应 UTC 2026-12-13 18:30+00:00
    dt_0230 = datetime(2026, 12, 14, 2, 30, 0, tzinfo=tz_plus8)

    assert logical_today(dt_0230, rollover_hour=0).isoformat() == "2026-12-14"
    assert logical_today(dt_0230, rollover_hour=4).isoformat() == "2026-12-13"

    s0, e0 = logical_day_bounds_utc(logical_today(dt_0230, rollover_hour=0), rollover_hour=0, tz=tz_plus8)
    assert s0 == datetime(2026, 12, 13, 16, 0, 0, tzinfo=timezone.utc)
    assert e0 == datetime(2026, 12, 14, 16, 0, 0, tzinfo=timezone.utc)

    s4, e4 = logical_day_bounds_utc(logical_today(dt_0230, rollover_hour=4), rollover_hour=4, tz=tz_plus8)
    assert s4 == datetime(2026, 12, 12, 20, 0, 0, tzinfo=timezone.utc)
    assert e4 == datetime(2026, 12, 13, 20, 0, 0, tzinfo=timezone.utc)


def test_rollover_hour_0_vs_4_consistency_across_plan_queue_calendar_usage(client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app import config, db
    from app.learn import exercises, fsrs, planner
    from app.providers import registry
    from app.providers.base import Usage
    from app.vault import store as vstore

    tz_plus8 = timezone(timedelta(hours=8))
    mock_now_0230 = datetime(2026, 12, 14, 2, 30, 0, tzinfo=tz_plus8)
    monkeypatch.setattr(config, "local_now", lambda: mock_now_0230, raising=False)

    # 准备真实数据：目标、题目+02:15做题、闪卡+02:20复习、2026-12-14 到期笔记、以及两条 LLM trace
    planner.create_goal("嵌入式时钟", target_date="2026-12-30", daily_minutes=60, concepts=["定时器"])
    qset = exercises.create_set("测试题集")
    q = exercises.add_question(qset["id"], "测试题", "short", answer="1", concepts=["定时器"])
    ts_0215_utc = datetime(2026, 12, 14, 2, 15, 0, tzinfo=tz_plus8).astimezone(timezone.utc).isoformat(timespec="seconds")
    db.insert("attempts", {
        "id": db.new_id(), "question_id": q["id"], "session_id": None,
        "answer": "1", "correct": 1, "score": 1.0, "feedback": "ok", "cause": "", "created": ts_0215_utc,
    })

    card = fsrs.new_card("concept", "定时器", "定时器作用", "计数与定时")
    ts_0220_utc = datetime(2026, 12, 14, 2, 20, 0, tzinfo=tz_plus8).astimezone(timezone.utc).isoformat(timespec="seconds")
    db.insert("review_logs", {
        "id": db.new_id(), "card_id": card["id"], "rating": 3, "elapsed_days": 0.0, "created": ts_0220_utc,
    })

    vstore.write_note("timer_note.md", "---\nstatus: review\nnext_review: '2026-12-14'\n---\n# 定时器\n正文")

    # Trace 1: 2026-12-13 10:00+08:00 (0.10 USD)
    # Trace 2: 2026-12-14 02:10+08:00 (0.25 USD) —— 注意其 UTC 日期是 2026-12-13！
    ts_prev_utc = datetime(2026, 12, 13, 10, 0, 0, tzinfo=tz_plus8).astimezone(timezone.utc).isoformat(timespec="seconds")
    ts_0210_utc = datetime(2026, 12, 14, 2, 10, 0, tzinfo=tz_plus8).astimezone(timezone.utc).isoformat(timespec="seconds")
    registry.record_trace(kind="llm", name="chat", model_id="mock", usage=Usage(100, 50, 0), cost=0.10)
    t_prev_id = db.q1("SELECT id FROM traces ORDER BY rowid DESC LIMIT 1")["id"]
    db.update("traces", "id", t_prev_id, {"created": ts_prev_utc})
    registry.record_trace(kind="llm", name="chat", model_id="mock", usage=Usage(200, 80, 0), cost=0.25)
    t_0210_id = db.q1("SELECT id FROM traces ORDER BY rowid DESC LIMIT 1")["id"]
    db.update("traces", "id", t_0210_id, {"created": ts_0210_utc})

    # 1) 默认 rollover_hour=0：本地 02:30 全部归属新一天 2026-12-14
    plan0 = client.get("/api/learn/plan").json()
    assert plan0["date"] == "2026-12-14"

    tq0 = client.get("/api/learn/today-queue").json()
    assert tq0["effective_today"] == "2026-12-14"
    assert any(it["kind"] == "note" and it["ref_id"] == "timer_note.md" for it in tq0["items"])

    cal0 = client.get("/api/learn/calendar?month=2026-12").json()
    days0 = {d["date"]: d for d in cal0["days"]}
    assert days0["2026-12-14"]["counts"]["attempts"] == 1
    assert days0["2026-12-14"]["counts"]["reviews"] == 1
    assert days0["2026-12-13"]["counts"]["attempts"] == 0

    ledger0_14 = client.get("/api/learn/day/2026-12-14").json()
    assert ledger0_14["attempts"]["total"] == 1
    assert ledger0_14["reviews"]["total"] == 1

    usage0 = client.get("/api/system/usage").json()
    assert usage0["today"]["today_calls"] == 1
    assert abs(usage0["today"]["today_cost"] - 0.25) < 1e-6
    daily0 = {r["day"]: r for r in usage0["daily"]}
    assert daily0["2026-12-14"]["calls"] == 1
    assert daily0["2026-12-13"]["calls"] == 1
    assert registry.get_budget_status()["today_calls"] == 1

    # 2) 设置 rollover_hour=4：本地 02:30 全部同步归属前一天 2026-12-13
    r_cfg = client.put("/api/learn/sprint-config", json={"rollover_hour": 4})
    assert r_cfg.status_code == 200

    plan4 = client.get("/api/learn/plan").json()
    assert plan4["date"] == "2026-12-13"

    tq4 = client.get("/api/learn/today-queue").json()
    assert tq4["effective_today"] == "2026-12-13"
    # next_review='2026-12-14' 在逻辑日 2026-12-13 下尚未到期（除非处于 learning/review 状态本身，这里验证状态为 new+未来next_review 或 is_due）
    note_it4 = next((it for it in tq4["items"] if it["kind"] == "note" and it["ref_id"] == "timer_note.md"), None)
    if note_it4 is not None:
        assert "今日到期" not in note_it4["subtitle"]

    cal4 = client.get("/api/learn/calendar?month=2026-12").json()
    days4 = {d["date"]: d for d in cal4["days"]}
    assert days4["2026-12-13"]["counts"]["attempts"] == 1
    assert days4["2026-12-13"]["counts"]["reviews"] == 1
    assert days4["2026-12-14"]["counts"]["attempts"] == 0
    assert days4["2026-12-14"]["counts"]["reviews"] == 0

    ledger4_13 = client.get("/api/learn/day/2026-12-13").json()
    assert ledger4_13["attempts"]["total"] == 1
    assert ledger4_13["reviews"]["total"] == 1

    usage4 = client.get("/api/system/usage").json()
    assert usage4["today"]["today_calls"] == 2
    assert abs(usage4["today"]["today_cost"] - 0.35) < 1e-6
    daily4 = {r["day"]: r for r in usage4["daily"]}
    assert daily4["2026-12-13"]["calls"] == 2
    assert "2026-12-14" not in daily4
    assert registry.get_budget_status()["today_calls"] == 2


# =====================================================================
# Slice C: 个人资料单源对齐（SSOT）、已暂停目标可见可恢复、跳过入驻中立空态
# =====================================================================
def test_profile_ssot_bidirectional_sync_and_context_injection(client):
    # 1) PUT /api/system/preferences (支持 nickname / display_name, stage, grade, major, daily_minutes)
    r1 = client.put(
        "/api/system/preferences",
        json={
            "profile": {
                "nickname": "小智",
                "stage": "高中",
                "grade": "高二",
                "major": "物理",
                "daily_minutes": 95,
            }
        },
    )
    assert r1.status_code == 200
    pref1 = r1.json()["profile"]
    assert pref1["display_name"] == "小智"
    assert pref1["stage"] == "高中"
    assert pref1["grade"] == "高二"
    assert pref1["major"] == "物理"
    assert pref1["daily_minutes"] == 95

    # GET /api/learn/profile 100% 一致
    lp1 = client.get("/api/learn/profile").json()
    assert lp1["name"] == "小智"
    assert lp1["stage"] == "高中"
    assert lp1["grade"] == "高二"
    assert lp1["major"] == "物理"
    assert lp1["daily_minutes"] == 95

    # 对话上下文教学指令注入一致
    instr_teach = client.get("/api/learn/instruction?task_kind=teach").json()["text"]
    assert "小智" in instr_teach
    assert "高中" in instr_teach and "高二" in instr_teach and "物理" in instr_teach

    instr_plan = client.get("/api/learn/instruction?task_kind=plan").json()["text"]
    assert "95分钟" in instr_plan
    assert "高中" in instr_plan and "高二" in instr_plan

    # 2) 反向同步：PUT /api/learn/profile -> GET /api/system/preferences
    r2 = client.put(
        "/api/learn/profile",
        json={
            "name": "阿络",
            "stage": "研究生",
            "grade": "研一",
            "major": "人工智能",
            "daily_minutes": 120,
            "seed_starter": False,
        },
    )
    assert r2.status_code == 200
    pref2 = client.get("/api/system/preferences").json()["profile"]
    assert pref2["display_name"] == "阿络"
    assert pref2["stage"] == "研究生"
    assert pref2["grade"] == "研一"
    assert pref2["major"] == "人工智能"
    assert pref2["daily_minutes"] == 120


def test_paused_goals_are_listed_and_can_be_reenabled(client):
    g1 = client.post("/api/learn/goals", json={"title": "线性代数", "daily_minutes": 45}).json()["goal"]
    g2 = client.post("/api/learn/goals", json={"title": "概率论", "daily_minutes": 30}).json()["goal"]

    # 暂停 g2
    r_pause = client.put(f"/api/learn/goals/{g2['id']}", json={"active": False})
    assert r_pause.status_code == 200
    assert r_pause.json()["active"] is False

    # 默认 GET /api/learn/goals 必须包含已暂停目标以便用户重新启用
    all_goals = client.get("/api/learn/goals").json()
    by_id = {g["id"]: g for g in all_goals}
    assert g1["id"] in by_id and by_id[g1["id"]]["active"] is True
    assert g2["id"] in by_id and by_id[g2["id"]]["active"] is False

    # 传 active_only=true 时只返回活跃目标
    active_only = client.get("/api/learn/goals?active_only=true").json()
    assert [g["id"] for g in active_only] == [g1["id"]]

    # 重新启用 g2
    r_resume = client.put(f"/api/learn/goals/{g2['id']}", json={"active": True})
    assert r_resume.status_code == 200
    assert r_resume.json()["active"] is True
    assert len(client.get("/api/learn/goals?active_only=true").json()) == 2


def test_skip_onboarding_stays_neutral_with_zero_blank_sessions_or_fake_major(client):
    res = client.post("/api/system/onboarding/skip")
    assert res.status_code == 200
    body = res.json()
    assert body["profile"]["onboarded"] is True
    assert body["profile"]["stage"] == ""
    assert body["profile"]["grade"] == ""
    assert body["profile"]["major"] == ""
    assert body["profile"]["learning_tracks"] == []

    prefs = client.get("/api/system/preferences").json()["profile"]
    assert prefs["onboarded"] is True
    assert prefs["stage"] == ""
    assert prefs["major"] == ""

    lp = client.get("/api/learn/profile").json()
    assert lp["stage"] == ""
    assert lp["grade"] == ""
    assert lp["major"] == ""
    assert lp["learning_tracks"] == []
    assert lp["goal"] == ""

    # 零空白会话、零假笔记、零假概念、零假目标、今日计划纯净空态
    assert client.get("/api/chat/sessions").json() == []
    assert client.get("/api/notes/list").json() == []
    assert client.get("/api/graph/concepts").json() == []
    assert client.get("/api/learn/goals").json() == []
    plan = client.get("/api/learn/plan").json()
    assert plan["empty"] is True
    assert plan["blocks"] == []


def test_chat_view_does_not_autocreate_blank_session_and_rollover_ui_present():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    chat_js = (root / "frontend" / "js" / "chat_view.js").read_text("utf-8")
    daily_js = (root / "frontend" / "js" / "daily_home.js").read_text("utf-8")
    studio_js = (root / "frontend" / "js" / "studio_view.js").read_text("utf-8")

    # chat_view.js init / archiveSession / deleteSession 不得在空库时自动 POST 创建 '新对话'
    assert "api.post('/api/chat/sessions', { mode: 'chat', title: '新对话' })" not in chat_js
    assert "local-draft-1" in chat_js

    # daily_home.js 与 studio_view.js 均提供可见的 rollover_hour (0..12) 设置入口
    assert 'id="btnSprintCfg"' in daily_js
    assert 'id="spRolloverHr"' in daily_js
    assert 'id="pfRolloverHour"' in studio_js


def test_preferences_home_layout_roundtrip_and_compat(client):
    """验证 appearance.home_layout 的向后默认兼容（None）、合法配置 PUT/GET 持久化往返与非法脏键安全过滤。"""
    from app import db

    # 1) 旧存档不含 home_layout 键时，GET /api/system/preferences 默认返回 None（零影响）
    db.set_setting("user_preferences", {"appearance": {"theme": "dark", "palette": "indigo"}})
    r_legacy = client.get("/api/system/preferences")
    assert r_legacy.status_code == 200, r_legacy.text
    ap_legacy = r_legacy.json()["appearance"]
    assert ap_legacy["theme"] == "dark"
    assert ap_legacy["home_layout"] is None

    # 2) PUT 写入自定义布局（含合法 size 与非法顶层键、未知模块 ID、非法 zone/size 与重复模块），后端安全过滤不抛 422
    custom_layout = {
        "version": 1,
        "preset": "review_first",
        "evil_extra": "drop_me",
        "items": [
            {"id": "review_guard", "zone": "top", "visible": True, "size": "wide", "injected": 123},
            {"id": "calibration", "zone": "top", "visible": True, "size": "compact"},
            {"id": "learning_path", "zone": "left", "visible": True, "size": "standard"},
            {"id": "hero", "zone": "left", "visible": True, "size": "tall"},
            {"id": "extensions", "zone": "left", "visible": False, "size": "giant_invalid"},
            {"id": "flashcards", "zone": "right", "visible": True, "size": 999},
            {"id": "plan", "zone": "right", "visible": True},
            {"id": "cross_insight", "zone": "right", "visible": True, "size": "WIDE"},
            # 应被安全过滤的脏数据
            {"id": "review_guard", "zone": "right", "visible": False, "size": "compact"},
            {"id": "unknown_widget", "zone": "left", "visible": True, "size": "standard"},
            {"id": "hero", "zone": "bottom", "visible": True, "size": "wide"},
            "not-a-dict",
        ],
    }
    r_put = client.put("/api/system/preferences", json={"appearance": {"home_layout": custom_layout}})
    assert r_put.status_code == 200, r_put.text
    saved_hl = r_put.json()["appearance"]["home_layout"]
    assert saved_hl["version"] == 1
    assert saved_hl["preset"] == "review_first"
    assert "evil_extra" not in saved_hl
    assert len(saved_hl["items"]) == 8
    by_id = {it["id"]: it for it in saved_hl["items"]}
    assert saved_hl["items"][0] == {"id": "review_guard", "zone": "top", "visible": True, "size": "wide"}
    assert by_id["calibration"]["size"] == "compact"
    assert by_id["learning_path"]["size"] == "standard"
    assert by_id["hero"]["size"] == "tall"
    assert by_id["cross_insight"]["size"] == "wide"
    # 非法 size 或省略 size 均安全忽略（不报错、不写入脏值）
    assert "size" not in by_id["extensions"]
    assert "size" not in by_id["flashcards"]
    assert "size" not in by_id["plan"]
    assert by_id["extensions"]["visible"] is False

    # 3) 再次 GET 严格一致，且仅修改其他外观字段时不丢失已存 home_layout
    r_patch_other = client.put("/api/system/preferences", json={"appearance": {"font_size": 16}})
    assert r_patch_other.status_code == 200
    r_get = client.get("/api/system/preferences")
    assert r_get.status_code == 200
    got_ap = r_get.json()["appearance"]
    assert got_ap["font_size"] == 16
    assert got_ap["home_layout"] == saved_hl

    # 4) 纯 v2 Bento 布局（每项仅含 id/size/visible、不含旧版 zone 字段）必须完整持久化往返，绝不清空为 []
    bento_v2_layout = {
        "version": 2,
        "preset": "custom",
        "items": [
            {"id": "calibration", "size": "wide", "visible": True},
            {"id": "hero", "size": "standard", "visible": True},
            {"id": "review_guard", "size": "wide", "visible": True},
            {"id": "learning_path", "size": "standard", "visible": True},
            {"id": "plan", "size": "tall", "visible": True},
            {"id": "cross_insight", "size": "compact", "visible": True},
            {"id": "extensions", "size": "standard", "visible": False},
            {"id": "flashcards", "size": "tall", "visible": True},
            # 无 zone 且非法 size 的脏项应被过滤
            {"id": "unknown_bento", "size": "wide", "visible": True},
        ],
    }
    r_v2 = client.put("/api/system/preferences", json={"appearance": {"home_layout": bento_v2_layout}})
    assert r_v2.status_code == 200, r_v2.text
    got_v2 = client.get("/api/system/preferences").json()["appearance"]["home_layout"]
    assert got_v2["version"] == 2
    assert got_v2["preset"] == "custom"
    assert len(got_v2["items"]) == 8
    assert got_v2["items"][0] == {"id": "calibration", "size": "wide", "visible": True}
    assert got_v2["items"][1] == {"id": "hero", "size": "standard", "visible": True}
    assert all("zone" not in it for it in got_v2["items"])

    # 5) 恢复默认（显式写入 balanced 布局对象）正常覆盖持久化
    balanced_layout = {
        "version": 2,
        "preset": "balanced",
        "items": [
            {"id": "calibration", "size": "wide", "visible": True},
            {"id": "hero", "size": "standard", "visible": True},
            {"id": "review_guard", "size": "standard", "visible": True},
            {"id": "learning_path", "size": "standard", "visible": True},
            {"id": "extensions", "size": "standard", "visible": True},
            {"id": "plan", "size": "tall", "visible": True},
            {"id": "cross_insight", "size": "compact", "visible": True},
            {"id": "flashcards", "size": "tall", "visible": True},
        ],
    }
    r_reset = client.put("/api/system/preferences", json={"appearance": {"home_layout": balanced_layout}})
    assert r_reset.status_code == 200
    assert client.get("/api/system/preferences").json()["appearance"]["home_layout"] == balanced_layout




