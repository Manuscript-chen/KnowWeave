"""Sprint 4 后端专项回归套件（BE-S4-1 ~ BE-S4-6）：
- S4-01：统一学科归一化、学习路径单科硬墙、无学科概念归科与末位收容；
- S4-02：首页零 LLM 节奏护航复习聚合（review_guard）与路径 5–7 步聚焦窗口（focus_window）；
- S4-03：三层零嵌入跨学科同构引擎（OS↔计组跨抽象层放行 + 笔记双链 + 原型库）与单科诚实空态；
- S4-05：笔记理解自测与梳理截断抢救（无损保住真实 corrections 与正文、LaTeX 不毁、fallback_used）；
- S4-07：自动笔记按本会话学科过滤候选词表 + 拦截占位 #标签 + 括号感知 Tag 解析；
- S4-08：加 Tag 秒级落盘（defer_embed）+ 混合/语义检索 2.5s 硬超时无感退回 FTS5。
"""
from __future__ import annotations

import asyncio
import time

from app import db


def _run(coro):
    return asyncio.run(coro)


# ===================================================================== BE-S4-1
def test_subject_normalization_and_path_isolation(client):
    """BE-S4-1：学科别名统一归一 + 跨科脏边硬墙拦截，确保英语轨道零高数/408 串台且政治别名合一。"""
    from app.graph import graph, subjects

    # 1. 统一学科归一化口径核验
    assert subjects.normalize_subject("考研政治（马克思主义基本原理）") == "政治"
    assert subjects.normalize_subject("政治马原") == "政治"
    assert subjects.normalize_subject("高等数学（微积分）") == "高等数学"
    assert subjects.normalize_subject("高等工程数学") == "高等数学"
    assert subjects.normalize_subject("考研英语（英语二）") == "英语"
    assert subjects.normalize_subject("408操作系统") == "操作系统"
    assert subjects.normalize_subject("408计组") == "计算机组成原理"
    assert subjects.normalize_subject(None, "偏移圆加直线切割的θ范围") == "高等数学"
    assert subjects.normalize_subject(None, "二维数组行列遍历命中率") == "计算机组成原理"
    assert subjects.normalize_subject(None, "TLB与多级页表") == "操作系统"
    assert subjects.normalize_subject(None, "英语二长难句主谓宾主干") == "英语"
    assert subjects.normalize_subject(None, "主要矛盾与次要矛盾") == "政治"

    # 2. 构造多学科概念 + 历史遗留原始别名学科行 + 人为插入英语 <-> 高数跨科脏边
    c_en = _run(graph.upsert_concept("英语二长难句主谓宾主干", "考研英语（英语二）", "先找主谓宾剥离修饰", status="learning", source_origin="chat"))
    c_en2 = _run(graph.upsert_concept("阅读理解同义替换定位", "英语", "题干关键词同义改写", status="learning", source_origin="chat"))
    c_math = _run(graph.upsert_concept("二重积分换序", "高等数学（微积分）", "交换积分次序画区域边界", status="learning", source_origin="chat"))
    c_math2 = _run(graph.upsert_concept("坐标系选择决策", "高等工程数学", "直角坐标与极坐标权衡", status="learning", source_origin="chat"))
    c_os = _run(graph.upsert_concept("虚拟内存多级页表", "408操作系统", "按需分配页表空间", status="learning", source_origin="chat"))
    c_pol1 = _run(graph.upsert_concept("主要矛盾与次要矛盾", "政治", "两点论与重点论", status="learning", source_origin="chat"))

    # 直接在 DB 写入一条历史未归一学科行，模拟 18802 存量数据
    now = db.now()
    c_pol2_id = db.new_id()
    db.insert(
        "concepts",
        {
            "id": c_pol2_id,
            "name": "辩证否定与扬弃",
            "subject": "考研政治（马克思主义基本原理）",
            "kind": "concept",
            "summary": "既克服又保留",
            "aliases": "[]",
            "status": "learning",
            "mastery": 0.35,
            "importance": 0.5,
            "source_origin": "chat",
            "created": now,
            "updated": now,
        },
    )
    for cid, m in (
        (c_en["id"], 0.45),
        (c_en2["id"], 0.30),
        (c_math["id"], 0.50),
        (c_math2["id"], 0.40),
        (c_os["id"], 0.42),
        (c_pol1["id"], 0.38),
    ):
        graph.record_concept_event(cid, "dialogue_learning", {"source": "test"})
        graph.set_mastery(cid, m, "learning")

    # 人为在英语和高数之间插跨科脏边（模拟历史跨科双链污染）
    graph.add_link(c_math["id"], c_en["id"], "extend", "脏跨科连边", confirmed=True)
    graph.add_link(c_math2["id"], c_math["id"], "prereq", "先定坐标系再换序", confirmed=True)
    graph.add_link(c_en2["id"], c_en["id"], "prereq", "先定位再拆长难句", confirmed=True)

    lp = client.get("/api/learn/learning-paths").json()
    tracks = lp["tracks"]
    labels = [t["label"] for t in tracks]

    # 政治别名必须合二为一，不再拆成“政治”与“考研政治（马克思主义基本原理）”
    assert labels.count("政治") == 1
    assert not any("马克思主义基本原理" in lb for lb in labels)
    assert labels.count("英语") == 1
    assert labels.count("高等数学") == 1
    assert labels.count("操作系统") == 1

    # 英语轨道及其路径详情中绝对不能出现任何高数或操作系统节点
    en_track = next(t for t in tracks if t["label"] == "英语")
    inc = ",".join(en_track.get("merged_ids") or [])
    en_detail = client.get(f"/api/learn/learning-paths/{en_track['id']}", params={"include": inc} if inc else None).json()
    en_node_names = {n["full_name"] for n in en_detail["nodes"]}
    assert "英语二长难句主谓宾主干" in en_node_names
    assert "二重积分换序" not in en_node_names
    assert "坐标系选择决策" not in en_node_names
    assert "虚拟内存多级页表" not in en_node_names

    # 知识网导出学科下拉与学习路径口径完全对齐
    g_exp = client.get("/api/graph").json()
    g_subjs = [s["name"] for s in g_exp["subjects"]]
    assert g_subjs.count("政治") == 1
    assert not any("马克思主义基本原理" in s for s in g_subjs)


def test_untyped_concepts_do_not_flood_top_tabs(client):
    """BE-S4-1：subject=None 的具体概念自动补科归桶，极少数无法归科者统一收进末位“其他主题”，绝不独占顶层 Tab。"""
    from app.graph import graph

    c_circle = _run(graph.upsert_concept("偏移圆加直线切割的θ范围", None, "极坐标确定角度区间", status="learning", source_origin="chat"))
    c_arr = _run(graph.upsert_concept("二维数组行列遍历命中率", None, "空间局部性影响Cache命中", status="learning", source_origin="chat"))
    c_clk = _run(graph.upsert_concept("改进型CLOCK四轮扫描", None, "按访问位和修改位淘汰", status="learning", source_origin="chat"))

    # 4 个 genuinely 无法推断学科的自定义主题
    untyped_ids = []
    for nm in ("自定义灵感甲", "自定义灵感乙", "自定义灵感丙", "自定义灵感丁"):
        cu = _run(graph.upsert_concept(nm, None, "随手记下的个人主题", status="learning", source_origin="chat"))
        untyped_ids.append(cu["id"])

    for cid in (c_circle["id"], c_arr["id"], c_clk["id"], *untyped_ids):
        graph.record_concept_event(cid, "dialogue_learning", {"source": "test"})
        graph.set_mastery(cid, 0.35, "learning")

    lp = client.get("/api/learn/learning-paths").json()
    tracks = lp["tracks"]
    labels = [t["label"] for t in tracks]

    assert "高等数学" in labels
    assert "计算机组成原理" in labels
    assert "操作系统" in labels
    # 绝不能出现细碎知识点名霸占顶层 Tab
    assert "偏移圆加直线切割的θ范围" not in labels
    assert "二维数组行列遍历命中率" not in labels
    assert "自定义灵感甲" not in labels
    # 4 个无法归科概念必须合并为唯一的末位“其他主题”分组
    assert labels.count("其他主题") == 1
    assert labels[-1] == "其他主题"
    other_tr = tracks[-1]
    assert other_tr["merged_count"] == 4


# ===================================================================== BE-S4-2
def test_review_guard_aggregates_four_signals(client):
    """BE-S4-2：首页 review_guard 零 LLM 汇总 4 路真实复习信号，清空时返回 clear，私密/未到期笔记严格排除。"""
    from datetime import timedelta

    from app import config
    from app.graph import graph
    from app.learn import exercises, fsrs
    from app.vault import store

    # 1. 空库：严格 clear
    p0 = client.get("/api/learn/plan?regenerate=true").json()
    rg0 = p0.get("review_guard")
    assert isinstance(rg0, dict)
    assert rg0["pace_status"] == "clear"
    assert rg0["counts"]["total"] == 0
    assert rg0["priority_items"] == []

    today = config.logical_today()
    today_str = today.isoformat()
    yesterday_str = (today - timedelta(days=1)).isoformat()
    next_week_str = (today + timedelta(days=7)).isoformat()

    # 2. 注入 4 路真实复习信号
    # 2a) 2 张到期闪卡
    fsrs.new_card("concept", "tlb_card", "TLB 命中时访问主存几次？", "1 次")
    fsrs.new_card("concept", "cache_card", "组相联 Cache 如何计算组索引位数？", "log2(总块数 / 路数)")

    # 2b) 1 道未过关错题
    qset = exercises.create_set("408随堂测", "custom", "")
    q = exercises.add_question(qset["id"], "虚拟内存多级页表的主要优点是什么？", "choice", options=["A. 提速", "B. 节省连续页表空间"], answer="B", concepts=["多级页表"])
    _run(exercises.grade(q["id"], "A"))

    # 2c) 1 个红区确认前置 + 1 个主线概念
    c_pre = _run(graph.upsert_concept("页表项结构", "操作系统", "有效位修改位访问位", status="review", source_origin="goal"))
    graph.set_mastery(c_pre["id"], 0.25, "review")
    c_main = _run(graph.upsert_concept("虚拟内存地址翻译", "操作系统", "逻辑地址到物理地址", status="learning", source_origin="goal"))
    graph.set_mastery(c_main["id"], 0.50, "learning")
    graph.add_link(c_pre["id"], c_main["id"], "prereq", "翻译依赖页表项", confirmed=True)
    client.post("/api/learn/goals", json={"title": "操作系统攻坚", "daily_minutes": 60, "concepts": [c_main["id"]]})

    # 2d) 1 篇今日到期复习笔记 + 1 篇未到期笔记 + 1 篇 _private 到期笔记（后两篇不得计入）
    store.write_note(
        "操作系统/多级页表复盘.md",
        frontmatter={"title": "多级页表复盘", "subject": "操作系统", "status": "review", "next_review": yesterday_str},
        body="页表分级按需分配。",
    )
    store.write_note(
        "操作系统/未来复盘.md",
        frontmatter={"title": "未来复盘", "subject": "操作系统", "status": "review", "next_review": next_week_str},
        body="下周再复习。",
    )
    store.write_note(
        "_private/私密复盘.md",
        frontmatter={"title": "私密复盘", "status": "review", "next_review": today_str},
        body="绝不可泄露进首页复习护航。",
    )

    p1 = client.get("/api/learn/plan?regenerate=true").json()
    rg1 = p1.get("review_guard")
    assert rg1["pace_status"] == "need_review"
    assert rg1["estimated_minutes"] > 0
    cnts = rg1["counts"]
    assert cnts["due_cards"] == 2
    assert cnts["active_wrong"] == 1
    assert cnts["weak_prereqs"] >= 1
    assert cnts["due_notes"] == 1
    assert cnts["total"] == cnts["due_cards"] + cnts["active_wrong"] + cnts["weak_prereqs"] + cnts["due_notes"]

    kinds = {it["kind"] for it in rg1["priority_items"]}
    assert {"card", "wrong", "prereq", "note"} <= kinds
    assert not any("_private" in str(it.get("ref") or "") for it in rg1["priority_items"])


def test_path_focus_window_caps_to_5_to_7_steps(client):
    """BE-S4-2：15 节点长路径返回 focus_window 严格裁剪为 5–7 步且保留焦点与最急前置，其余准确折叠计数。"""
    from app.graph import graph

    cids = []
    for i in range(1, 16):
        st = "mastered" if i <= 5 else ("review" if i in (8, 9) else "learning")
        c = _run(graph.upsert_concept(f"操作系统步{i:02d}", "操作系统", f"第{i}步", status=st, source_origin="goal"))
        if i <= 5:
            graph.set_mastery(c["id"], 0.90, "mastered")
        elif i in (8, 9):
            graph.set_mastery(c["id"], 0.18, "review")
        elif i == 12:
            graph.set_mastery(c["id"], 0.45, "learning")
        else:
            graph.set_mastery(c["id"], 0.55 if i < 12 else 0.10, "learning")
        cids.append(c["id"])
        if i > 1:
            graph.add_link(cids[-2], cids[-1], "prereq", f"{i-1}->{i}", confirmed=True)

    anchor_id = cids[11]  # 第 12 步作为焦点，第 13-15 步作为 include 分支
    detail = client.get(
        f"/api/learn/learning-paths/{anchor_id}",
        params={"include": ",".join(cids[12:])},
    ).json()
    fw = detail.get("focus_window")
    assert isinstance(fw, dict)
    assert fw["total_count"] == len(detail["nodes"])
    assert fw["total_count"] >= 10
    assert 5 <= len(fw["visible_ids"]) <= 7
    assert anchor_id in fw["visible_ids"]
    # 红区薄弱前置（步 08 或步 09）必须入选精选窗口
    assert cids[7] in fw["visible_ids"] or cids[8] in fw["visible_ids"]
    assert len(fw["visible_ids"]) + fw["collapsed_mastered"] + fw["collapsed_other"] == fw["total_count"]
    assert fw["collapsed_mastered"] > 0 or fw["collapsed_other"] > 0


# ===================================================================== BE-S4-3
def test_cross_insights_works_without_embeddings(client):
    """BE-S4-3：零嵌入模型（embedding 全 NULL）下，多学科知识库在两接口均返回 >= 3 条高质量跨科同构观察。"""
    from app.graph import graph

    seeds = [
        ("改进型CLOCK四轮扫描", "操作系统", "利用访问位和修改位延迟淘汰写回"),
        ("TLB与多级页表", "操作系统", "快表缓存页表项降低有效访问时间 EAT"),
        ("Cache脏位与写回法", "计算机组成原理", "脏位标记被修改块淘汰时才写回主存"),
        ("二维数组行列遍历命中率", "计算机组成原理", "按行遍历顺应Cache空间局部性"),
        ("二重积分换序", "高等数学", "重排积分次序化简边界区域"),
        ("主要矛盾与次要矛盾", "政治", "抓住主要矛盾带动次要矛盾解决"),
        ("英语二长难句主谓宾主干", "英语", "剥离定状修饰语抓取核心句法骨架"),
    ]
    ids_by_name = {}
    for nm, subj, summ in seeds:
        c = _run(graph.upsert_concept(nm, subj, summ, status="learning", source_origin="chat"))
        graph.set_mastery(c["id"], 0.45, "learning")
        graph.record_concept_event(c["id"], "dialogue_learning", {"source": "test"})
        ids_by_name[nm] = c["id"]

    # 确认全库零嵌入向量
    assert db.q1("SELECT COUNT(*) n FROM concepts WHERE embedding IS NOT NULL")["n"] == 0

    ci = client.get("/api/learn/cross-insights").json()
    assert len(ci) >= 3
    for item in ci:
        assert item["domain_a"] != item["domain_b"]
        assert item["bridge_insight"]
        assert "「" not in item["title"] and "「" not in item["bridge_insight"]
    # 必须放行 OS ↔ 计算机组成原理跨抽象层同构
    domain_pairs = {frozenset((it["domain_a"], it["domain_b"])) for it in ci}
    assert frozenset(("操作系统", "计算机组成原理")) in domain_pairs

    gi = client.get("/api/graph/insights").json()
    assert len(gi) >= 3
    first_pair = (gi[0]["a"], gi[0]["b"])
    # 一旦两者显式连边，graph.insights 不再重复推荐该对
    graph.add_link(first_pair[0], first_pair[1], "cross", "已确认同构", confirmed=True)
    gi_after = client.get("/api/graph/insights").json()
    assert frozenset(first_pair) not in {frozenset((x["a"], x["b"])) for x in gi_after}


def test_cross_insights_honest_empty_for_single_subject(client):
    """BE-S4-3：诚实空态护栏——单学科（哪怕有 5 个已学概念）两接口必须严格返回空数组 []。"""
    from app.graph import graph

    for nm in ("二重积分换序", "极坐标积分", "偏移圆边界", "泰勒展开", "中值定理"):
        c = _run(graph.upsert_concept(nm, "高等数学", "高数概念", status="learning", source_origin="chat"))
        graph.set_mastery(c["id"], 0.5, "learning")
        graph.record_concept_event(c["id"], "dialogue_learning", {"source": "test"})

    assert client.get("/api/learn/cross-insights").json() == []
    assert client.get("/api/graph/insights").json() == []


# ===================================================================== BE-S4-4
def test_salvage_truncated_understand_synth_json(client, monkeypatch):
    """BE-S4-4：模拟 4096 token 处腰斩的 note_understand_synth 响应，断言 3 条真实批改 100% 抢救、零万能模板且公式完好。"""
    from types import SimpleNamespace

    from app.api.notes import _salvage_understand_synth_json
    from app.providers import registry

    truncated_raw = (
        '{\n'
        '  "corrections": [\n'
        '    {\n'
        '      "question": "为什么偏心圆 $x^2+y^2 \\\\le 2x$ 转极坐标后 $\\\\theta$ 不在 $[0, 2\\\\pi]$？",\n'
        '      "user_answer": "因为圆在右半平面，所以角度只在第一第四象限。",\n'
        '      "what_was_right": "准确抓住了偏心圆完全落在右半平面 $x \\ge 0$ 的几何位置特征。",\n'
        '      "need_correction": "补齐代数推导：由 $r = 2\\cos\\theta \\ge 0$ 且 $\\theta \\to \\pm \\frac{\\pi}{2}$ 得出范围 $[-\\frac{\\pi}{2}, \\frac{\\pi}{2}]$。",\n'
        '      "why_correct": "极径非负约束 $r \\ge 0$ 是界定 $\\theta$ 范围的根本代数依据。"\n'
        '    },\n'
        '    {\n'
        '      "question": "二重积分换序时，怎么快速确定内层左右边界？",\n'
        '      "user_answer": "画水平穿线看左右。",\n'
        '      "what_was_right": "水平穿线法直觉完全正确。",\n'
        '      "need_correction": "需留意穿线经过折点时要分段拆分积分区域。",\n'
        '      "why_correct": "不同高度的左右边界函数可能切换，不分段会漏算或错代边界。"\n'
        '    },\n'
        '    {\n'
        '      "question": "直角坐标和极坐标如何做决策取舍？",\n'
        '      "user_answer": "看有没有 $x^2+y^2$。",\n'
        '      "what_was_right": "抓住了被积函数圆对称这一高频信号。",\n'
        '      "need_correction": "必须同时考察积分区域边界是否含圆弧或直线射线。",\n'
        '      "why_correct": "被积函数简单但区域边界是矩形时，强转极坐标反而让上下限复杂化。"\n'
        '    }\n'
        '  ],\n'
        '  "synthesis_markdown": "> [!abstract] 核心洞察\\n> 极坐标变换本质是用 $r \\ge 0$ 刻画几何区域边界，当 $\\theta \\to \\frac{\\pi}{2}$ 时 $r=2\\cos\\theta$ 收敛到原点。\\n\\n## 一、偏心圆与换序核心机制\\n- 水平穿线定左右边界，竖直穿线定上下边界。\\n- 当 $r = 2\\cos\\theta \\ge 0$ 时，角度严格落在 $[-\\frac{\\pi}{2}, \\frac{\\pi}{2}]$。\\n\\n4. **最优路径**：\\n - '
    )

    salvaged = _salvage_understand_synth_json(truncated_raw)
    assert salvaged is not None
    assert len(salvaged["corrections"]) == 3
    assert "右半平面" in salvaged["corrections"][0]["what_was_right"]
    assert "\\to" in salvaged["corrections"][0]["need_correction"]
    assert "\\frac" in salvaged["corrections"][0]["need_correction"]
    assert "\x09" not in salvaged["corrections"][0]["need_correction"]
    assert "\x0c" not in salvaged["corrections"][0]["need_correction"]
    assert "偏心圆与换序核心机制" in salvaged["synthesis_markdown"]
    assert "\\to" in salvaged["synthesis_markdown"]
    assert not salvaged["synthesis_markdown"].rstrip().endswith("-")

    # 端到端通过 /api/notes/understand/synthesize 校验：零万能模板、fallback_used=False
    async def _fake_complete(self, prompt, **kw):
        return SimpleNamespace(text=truncated_raw)

    monkeypatch.setattr(registry.LLM, "complete", _fake_complete)
    r = client.post(
        "/api/notes/understand/synthesize",
        json={
            "title": "二重积分换序与极坐标",
            "content": "偏心圆 $x^2+y^2 \\le 2x$ 转极坐标。",
            "qa": [
                {"question": "Q1", "user_answer": "右半平面"},
                {"question": "Q2", "user_answer": "水平穿线"},
                {"question": "Q3", "user_answer": "看 x^2+y^2"},
            ],
        },
    )
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["fallback_used"] is False
    assert len(res["corrections"]) == 3
    assert all("已结合自己的话梳理了核心逻辑" not in c["what_was_right"] for c in res["corrections"])
    assert "右半平面" in res["corrections"][0]["what_was_right"]
    assert "偏心圆与换序核心机制" in res["synthesis_markdown"]


# ===================================================================== BE-S4-5
def test_summary_vocab_filtered_by_subject(monkeypatch):
    """BE-S4-5：英语会话生成总结时，喂给模型的已有概念词表仅含英语/本会话提及概念，绝不混入高数/政治/计组概念。"""
    from types import SimpleNamespace

    from app.graph import graph
    from app.harness import session_end, sessions
    from app.providers import registry

    _run(graph.upsert_concept("二重积分换序", "高等数学", "积分换序", status="mastered"))
    _run(graph.upsert_concept("主要矛盾与次要矛盾", "政治", "马原", status="mastered"))
    _run(graph.upsert_concept("组相联Cache映射", "计算机组成原理", "Cache", status="mastered"))
    _run(graph.upsert_concept("英语长难句主干", "英语", "主谓宾骨架", status="learning"))
    _run(graph.upsert_concept("同义替换定位", "英语", "阅读定位", status="learning"))

    sess = sessions.create_session("考研英语二阅读理解长难句", mode="tutor", topic="考研英语（英语二）")
    sessions.add_message(sess["id"], "user", "考研英语二阅读长难句怎么快速找主谓宾主干并做同义替换？")
    sessions.add_message(sess["id"], "assistant", "先删定状从句抽主谓宾，再核对选项里的同义替换词。")

    captured_prompts: list[str] = []

    async def _cap_complete(self, prompt, **kw):
        captured_prompts.append(str(prompt))
        return SimpleNamespace(
            text='{"title":"英语二长难句主干拆解","subject":"英语","folder":"英语","body":"先抽主谓宾。","concepts":[{"name":"长难句主干","subject":"英语","summary":"拆句","mastery":0.6}],"cards":[],"parking":[],"open_questions":[]}'
        )

    monkeypatch.setattr(registry.LLM, "complete", _cap_complete)
    _run(session_end._build_summary_payload(sess["id"]))

    assert captured_prompts
    p0 = captured_prompts[0]
    assert "[[英语长难句主干]]" in p0
    assert "[[同义替换定位]]" in p0
    assert "[[二重积分换序]]" not in p0
    assert "[[主要矛盾与次要矛盾]]" not in p0
    assert "[[组相联Cache映射]]" not in p0


def test_tag_parser_blocks_placeholder_and_preserves_parens(client):
    """BE-S4-5：屏蔽占位废词 #标签/#tag/#知识点，括号内空格不劈断 #脏位(Dirty Bit)，未闭合括号自动清洗。"""
    from app.harness import session_end
    from app.vault import parser

    md_list = (
        "---\n"
        'title: Cache 写回法\n'
        'tags: ["脏位(Dirty Bit)", "标签", "tags", "知识点"]\n'
        "---\n"
        "正文说明附 2-4 个 #标签 和 #tag，以及 #写回法 与未闭合 #页表(Page Table。\n"
    )
    p1 = parser.parse_markdown(md_list, "计算机组成原理/Cache写回法.md")
    assert "脏位(Dirty Bit)" in p1["tags"]
    assert "写回法" in p1["tags"]
    assert "页表" in p1["tags"]
    for bad in ("标签", "tag", "tags", "知识点", "脏位(Dirty", "Bit)", "页表(Page"):
        assert bad not in p1["tags"]

    md_str = (
        "---\n"
        "title: 写回法字符串标签\n"
        "tags: 脏位(Dirty Bit), 组相联映射, 标签\n"
        "---\n"
        "正文含内联 #脏位(Dirty Bit) 标签。\n"
    )
    p2 = parser.parse_markdown(md_str, "计算机组成原理/写回法2.md")
    assert "脏位(Dirty Bit)" in p2["tags"]
    assert "组相联映射" in p2["tags"]
    assert "标签" not in p2["tags"]
    assert "脏位(Dirty" not in p2["tags"]
    assert "Bit)" not in p2["tags"]

    # _extract_auto_tags 同步屏蔽占位词与残缺括号
    auto_tags = session_end._extract_auto_tags(
        concepts=[],
        body="总结结尾附 #标签 #写回法",
        existing_tags=["标签", "脏位(Dirty Bit", "Cache命中率"],
    )
    assert "标签" not in auto_tags
    assert not any("(" in t and ")" not in t for t in auto_tags)
    assert "Cache命中率" in auto_tags

    # 通过笔记 API 落盘同步图谱：占位 #标签 绝不建概念
    r = client.post(
        "/api/notes/create",
        json={
            "title": "写回法实测",
            "folder": "计算机组成原理",
            "body": "正文附 #标签 与 #脏位(Dirty Bit) 。",
            "frontmatter": {"tags": ["标签", "脏位(Dirty Bit)"]},
        },
    )
    assert r.status_code == 200
    cnames = {c["name"] for c in client.get("/api/graph/concepts").json()}
    assert "标签" not in cnames
    assert "脏位(Dirty Bit)" in cnames


# ===================================================================== BE-S4-6
def test_frontmatter_tag_update_does_not_block_on_embed(client, monkeypatch):
    """BE-S4-6：配置慢速真实嵌入模型（睡 15s）时，PATCH /api/notes/frontmatter 加 3 个 Tag 毫秒级落库且零阻塞。"""
    from app.providers import registry

    real_emb = registry.save_model(
        {
            "name": "Slow Real Embed",
            "provider": "openai",
            "base_url": "https://api.openai.com/v1",
            "model": "text-embedding-3-small",
            "enabled": 1,
        },
        model_id="s4_slow_emb_tag",
    )
    registry.set_route("embed", real_emb["id"])

    embed_calls = 0

    async def _very_slow_embed(self, texts):
        nonlocal embed_calls
        embed_calls += 1
        await asyncio.sleep(15.0)
        return [[0.1, 0.2, 0.3, 0.4] for _ in texts]

    monkeypatch.setattr(registry.LLM, "embed", _very_slow_embed)

    r_create = client.post(
        "/api/notes/create",
        json={"title": "虚存地址翻译笔记", "folder": "操作系统", "body": "TLB 与多级页表。"},
    )
    assert r_create.status_code == 200
    note_path = r_create.json()["path"]

    t0 = time.perf_counter()
    r_patch = client.patch(
        "/api/notes/frontmatter",
        json={"path": note_path, "changes": {"tags": ["虚拟内存", "多级页表", "快表TLB"]}},
    )
    elapsed = time.perf_counter() - t0
    assert r_patch.status_code == 200, r_patch.text
    assert elapsed < 0.5, f"frontmatter tag update blocked for {elapsed:.2f}s"
    assert embed_calls == 0

    cnames = {c["name"] for c in client.get("/api/graph/concepts").json()}
    assert {"虚拟内存", "多级页表", "快表TLB"} <= cnames
    cn_rows = db.q("SELECT concept_id FROM concept_notes WHERE note_path=?", (note_path,))
    assert len(cn_rows) == 3


def test_hybrid_search_falls_back_fast_on_embed_timeout(client, monkeypatch):
    """BE-S4-6：嵌入模型超时且全库存在多篇未嵌入笔记时，混合检索在硬超时内无感退回 FTS5 且准确返回命中笔记。"""
    from app.providers import registry
    from app.vault import store

    for i in range(8):
        store.create_note(f"背景笔记{i}", f"这是第 {i} 篇未算向量的背景学习笔记。", folder="其他")
    store.create_note("TLB与多级页表", "TLB 快表可以显著缩短虚拟内存地址翻译的平均访存时间。", folder="操作系统")

    real_emb = registry.save_model(
        {
            "name": "Hanging Embed",
            "provider": "openai",
            "base_url": "https://api.openai.com/v1",
            "model": "text-embedding-3-small",
            "enabled": 1,
        },
        model_id="s4_hanging_emb_search",
    )
    registry.set_route("embed", real_emb["id"])

    async def _hanging_embed(self, texts):
        await asyncio.sleep(15.0)
        return [[0.2, 0.3, 0.4, 0.5] for _ in texts]

    monkeypatch.setattr(registry.LLM, "embed", _hanging_embed)

    t0 = time.perf_counter()
    r = client.get("/api/notes/search", params={"q": "TLB", "mode": "hybrid"})
    elapsed = time.perf_counter() - t0
    assert r.status_code == 200, r.text
    assert elapsed < 3.5, f"hybrid search took too long: {elapsed:.2f}s"
    results = r.json()["results"]
    assert any("TLB" in (it.get("title") or "") or "TLB" in (it.get("path") or "") for it in results)

    # 验证单次查询向量正常但全库有大量未嵌入笔记时：绝不阻塞同步全库嵌入，立即将过期笔记入队并秒返
    batch_embed_calls = 0

    async def _fast_query_only_embed(self, texts):
        nonlocal batch_embed_calls
        if len(texts) > 1:
            batch_embed_calls += 1
        return [[0.5, 0.5, 0.5, 0.5] for _ in texts]

    monkeypatch.setattr(registry.LLM, "embed", _fast_query_only_embed)
    t1 = time.perf_counter()
    r2 = client.get("/api/notes/search", params={"q": "TLB", "mode": "hybrid"})
    elapsed2 = time.perf_counter() - t1
    assert r2.status_code == 200
    assert elapsed2 < 0.5
    assert batch_embed_calls == 0
    assert any("TLB" in (it.get("title") or "") for it in r2.json()["results"])
