"""验证全新空用户初始化不会自动生成默认「起步导学/起步热身」学习主线或示例数据。"""
from __future__ import annotations

from datetime import date as _date

from app import config, db


def test_fresh_empty_user_has_no_default_mainline_or_starter_data(client):
    # 1) 今日计划：全新空库必须为空 blocks，不生成默认起步导学/热身主线
    plan_res = client.get("/api/learn/plan")
    assert plan_res.status_code == 200
    plan = plan_res.json()
    assert plan["blocks"] == []
    assert plan["empty"] is True
    assert plan["is_placeholder"] is False
    assert plan["progress"]["total"] == 0
    assert plan.get("empty_reason")

    # 2) 推荐列表、今日队列、图谱概念、题库、目标、笔记均应为空
    assert client.get("/api/learn/recommendations").json() == []

    tq = client.get("/api/learn/today-queue").json()
    assert tq["items"] == []
    assert tq["counts"]["total"] == 0

    assert client.get("/api/graph/concepts").json() == []
    assert client.get("/api/learn/sets").json() == []
    assert client.get("/api/learn/goals").json() == []
    assert client.get("/api/notes/list").json() == []


def test_stale_placeholder_plan_cache_is_purged_on_empty_db(client):
    # 模拟老版本在空库中缓存下来的占位计划（plans 表）
    today = _date.today().isoformat()
    legacy_placeholder = {
        "date": today,
        "total_minutes": 60,
        "blocks": [
            {
                "kind": "new",
                "title": "起步导学：梳理 核心基础 核心脉络",
                "detail": "已按 当前学习背景 匹配起步主题，点击即可开启导师分步讲解",
                "minutes": 33,
                "refs": ["核心基础"],
                "done": False,
            },
            {
                "kind": "practice",
                "title": "起步热身：核心基础 示例检测题",
                "detail": "进入学习与题库加载起步题包，即时作答并查看思路解析",
                "minutes": 27,
                "refs": [],
                "done": False,
            },
        ],
        "due_counts": {"review": 0, "wrong": 0, "new": 0},
        "progress": {"done": 0, "total": 2, "minutes_done": 0, "minutes_total": 60, "ratio": 0.0},
    }
    db.insert("plans", {"date": today, "payload": config.dumps(legacy_placeholder), "created": db.now()}, replace=True)

    # 即使不传 regenerate=true，空库也必须自动清洗旧占位缓存并返回空计划
    plan = client.get("/api/learn/plan").json()
    assert plan["blocks"] == []
    assert plan["empty"] is True
    assert plan["is_placeholder"] is False

    # 确认数据库缓存本身也已被覆写清洗
    row = db.q1("SELECT payload FROM plans WHERE date=?", (today,))
    saved = config.loads(row["payload"], {})
    assert saved.get("blocks") == []
    assert saved.get("empty") is True


def test_daily_minutes_only_profile_update_does_not_seed_skeleton(client):
    # 仅修改每日时长或偏好，未填写学段/专业时不应静默写入骨架概念或起步题库
    r = client.put("/api/learn/profile", json={"daily_minutes": 45})
    assert r.status_code == 200
    assert r.json()["daily_minutes"] == 45
    assert client.get("/api/graph/concepts").json() == []
    assert client.get("/api/learn/sets").json() == []

    plan = client.get("/api/learn/plan").json()
    assert plan["total_minutes"] == 45
    assert plan["blocks"] == []
    assert plan["empty"] is True


def test_plan_generates_after_user_adds_goal_without_placeholder_fill(client):
    # 先触发空计划缓存
    first = client.get("/api/learn/plan").json()
    assert first["blocks"] == []
    assert first["empty"] is True

    # 用户主动制定目标后，计划自动刷新为真实目标概念块，且不追加「起步热身练习」占位块
    g = client.post(
        "/api/learn/goals",
        json={"title": "离散数学图论", "daily_minutes": 60, "concepts": ["图的基本概念", "Dijkstra 最短路"]},
    )
    assert g.status_code == 200

    plan = client.get("/api/learn/plan").json()
    assert plan["empty"] is False
    assert len(plan["blocks"]) >= 1
    titles = [b["title"] for b in plan["blocks"]]
    assert any("图的基本概念" in t or "Dijkstra" in t for t in titles)
    assert not any("起步导学" in t or "起步热身" in t for t in titles)


def test_plan_generates_after_user_imports_question_bank(client):
    # 先触发空计划缓存
    assert client.get("/api/learn/plan").json()["blocks"] == []

    # 用户从资料广场导入开放题包后，计划自动刷新出真实刷题块
    inst = client.post("/api/store/packs/digital-logic-zh/install")
    assert inst.status_code == 200

    plan = client.get("/api/learn/plan").json()
    assert plan["empty"] is False
    assert len(plan["blocks"]) >= 1
    assert any(b["kind"] == "practice" and "练习" in b["title"] for b in plan["blocks"])
    assert not any("起步导学" in b["title"] or "起步热身" in b["title"] for b in plan["blocks"])
