"""学习引擎测试（SPEC §4）：FSRS 调度单调性、画像与教学指令、老虎机、判分（选择/SymPy/简答）、错题本毕业、穿插、计划与 API。"""
import asyncio
from datetime import datetime, timedelta, timezone

from app.learn import exercises, fsrs, learner, planner
from app.util import count_tokens


def test_fsrs_monotonic_intervals():
    t0 = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
    dues = []
    for rating in (1, 2, 3, 4):
        c = fsrs.new_card("concept", f"c{rating}", "Q", "A")
        r = fsrs.review(c["id"], rating, now=t0)
        dues.append(datetime.fromisoformat(r["due"]))
    assert dues[0] <= dues[1] <= dues[2] <= dues[3]
    assert dues[3] > t0 + timedelta(days=1)


def test_learner_bandit_and_instruction():
    p = learner.update_profile({"name": "测试者", "prefs": {"order": "inductive", "way": "analogy"}})
    assert p["name"] == "测试者"
    instr = learner.teaching_instruction("数学")
    assert count_tokens(instr) <= 150
    s = learner.choose_strategy("数学")
    st = learner.update_strategy("数学", s, 1.0)
    assert st["pulls"] >= 1
    ad = learner.adapt_state(["lost", "quiz_wrong"])
    assert ad["label"]


def test_exercises_grading_and_wrong_graduation():
    qset = exercises.create_set("微积分题库")
    n = exercises.import_questions(
        qset["id"],
        "## 1. 求 $\\sin 0$ 的值\n答案: 0\n解析: 基本三角函数值\n\n## 2. 导数 $(x^2)'$ 等于多少\n答案: 2*x\n解析: 幂函数求导",
        "markdown",
    )
    assert n == 2
    qs = exercises.list_questions(set_id=qset["id"])
    q_sym = next(q for q in qs if "x^2" in q["stem"])

    # 答错进入错题本
    g_wrong = asyncio.run(exercises.grade(q_sym["id"], "3*x"))
    assert not g_wrong["correct"]
    wb = exercises.wrong_book()
    assert any(w["question_id"] == q_sym["id"] for w in wb)

    # SymPy 等价表达式判对（x + x == 2*x），连续 3 次毕业
    for _ in range(3):
        g_ok = asyncio.run(exercises.grade(q_sym["id"], "x + x"))
        assert g_ok["correct"]
    wb_after = exercises.wrong_book(include_graduated=False)
    assert not any(w["question_id"] == q_sym["id"] for w in wb_after)


def test_generate_search_interleave_and_plan():
    gen = asyncio.run(exercises.generate_questions("傅里叶级数", n=3))
    assert len(gen) >= 1
    classic = asyncio.run(exercises.search_classic("泰勒展开", n=3))
    assert classic["questions"] and classic["log"]

    q = exercises.add_question(None, "正交积分题", qtype="blank", answer="0", concepts=["三角函数正交性"])
    asyncio.run(exercises.grade(q["id"], "1"))
    ana = asyncio.run(exercises.analyze_wrong(q["id"]))
    assert ana

    planner.create_goal("考研数学一", target_date="2027-03-20", daily_minutes=60)
    plan = planner.daily_plan("2026-12-07", regenerate=True)
    assert plan["blocks"] and plan["total_minutes"] > 0
    done = planner.complete_block("2026-12-07", 0)
    assert done["blocks"][0].get("done")


def test_learn_api(client):
    assert client.get("/api/learn/profile").status_code == 200
    assert client.get("/api/learn/plan").status_code == 200
    assert client.get("/api/learn/report").status_code == 200
    pk = client.post("/api/learn/parking", json={"name": "小波变换", "reason": "超纲"}).json()
    assert client.put(f"/api/learn/parking/{pk['id']}/done").status_code == 200
