"""知识网模块测试（SPEC §3）。全部使用离线模拟模型，不依赖其他并行模块。"""
from __future__ import annotations

import asyncio

import pytest

from app import db
from app.graph import graph as g
from app.graph import pyramid as pm
from app.util import count_tokens


def up(name, subject=None, summary=None, **kw):
    return asyncio.run(g.upsert_concept(name, subject, summary, **kw))


def _enable_fake_real_embed(monkeypatch):
    """Configure a test real-embed route backed by deterministic vector output (matching test_rag.py)."""
    from app.providers import mock as mock_mod, registry

    real_m = registry.save_model(
        {
            "name": "Test Graph Real Embed",
            "provider": "openai",
            "base_url": "https://api.openai.com/v1",
            "model": "text-embedding-3-small",
            "enabled": 1,
        },
        model_id="graph_test_real_emb",
    )
    registry.set_route("embed", real_m["id"])

    async def _fake_embed(self, texts):
        return [mock_mod.mock_embed(t) for t in texts]

    monkeypatch.setattr(registry.LLM, "embed", _fake_embed)


# ------------------------------------------------------------------ 概念去重 / 合并
def test_upsert_dedup_name_alias_embedding(monkeypatch):
    _enable_fake_real_embed(monkeypatch)
    a = up("傅里叶级数", "数学", "把周期函数展开为三角级数", aliases=["Fourier series"])
    assert a["dedup"] is None and a["status"] == "new" and a["aliases"] == ["Fourier series"]
    # 同名（大小写/空白不敏感）
    b = up("  傅里叶级数 ", "数学", "另一段简介")
    assert b["id"] == a["id"] and b["dedup"] == "name"
    assert b["summary"] == "把周期函数展开为三角级数"  # 已有摘要不被覆盖
    # 别名命中
    c = up("fourier SERIES", "数学")
    assert c["id"] == a["id"] and c["dedup"] == "alias"
    assert g.find_concept("FOURIER series")["id"] == a["id"]
    # 嵌入相似（离线嵌入下 "Taylor Expansion" 与 "taylor-expansion" 词元一致 → 相似度≈1）
    t1 = up("Taylor Expansion", "数学")
    t2 = up("taylor-expansion", "数学")
    assert t2["id"] == t1["id"] and t2["dedup"] == "embedding"
    assert "taylor-expansion" in t2["aliases"]
    # 不同学科不按嵌入合并
    t3 = up("taylor_expansion!", "物理")
    assert t3["id"] != t1["id"]
    # 无学科旧概念被带学科的同名 upsert 合并并补上学科
    n = up("熵")
    n2 = up("熵", "物理", "混乱程度的度量")
    assert n2["id"] == n["id"] and n2["subject"] == "物理" and n2["summary"] == "混乱程度的度量"
    assert len(g.list_concepts(subject="数学")) == 2
    # 参数校验
    with pytest.raises(ValueError):
        up("  ")
    with pytest.raises(ValueError):
        up("x", kind="bad")
    with pytest.raises(ValueError):
        up("y", note_path="../secret.md")
    with pytest.raises(ValueError):
        up("z", note_path="C:/Windows/x.md")
    ok = up("w", note_path="数学/./w.md")
    assert ok["note_path"] == "数学/w.md"


def test_update_delete_merge(monkeypatch):
    _enable_fake_real_embed(monkeypatch)
    a = up("欧拉公式", "数学", "e^{ix}=cos x + i sin x")
    b = up("Euler formula", "数学")
    c = up("复数", "数学")
    d = up("三角函数", "数学")
    g.set_mastery(b["id"], 0.9)
    l1 = g.add_link(c["id"], b["id"], "prereq")
    g.add_link(a["id"], d["id"], "similar", confirmed=True)
    g.add_link(b["id"], d["id"], "similar", reason="同一关系")   # 合并后应与上面去重
    g.add_link(a["id"], b["id"], "similar")                      # 合并后为自环，应删除
    kept = g.merge_concepts(a["id"], b["id"])
    assert g.get_concept(b["id"]) is None
    assert "Euler formula" in kept["aliases"]
    assert kept["mastery"] == 0.9 and kept["status"] == "mastered"
    links = g.list_links(a["id"])
    assert {(l["src"], l["dst"], l["type"]) for l in links} == {(c["id"], a["id"], "prereq"),
                                                                 (a["id"], d["id"], "similar")}
    sim = [l for l in links if l["type"] == "similar"][0]
    assert sim["confirmed"] is True
    assert g.get_link(l1["id"])["dst"] == a["id"]
    with pytest.raises(ValueError):
        g.merge_concepts(a["id"], a["id"])
    # update
    u = g.update_concept(a["id"], {"summary": "新的摘要", "aliases": ["欧拉公式", "Euler"]})
    assert u["summary"] == "新的摘要" and u["aliases"] == ["Euler"]
    assert db.q1("SELECT embedding FROM concepts WHERE id=?", (a["id"],))["embedding"] is None
    assert asyncio.run(g.ensure_embeddings()) == 1
    with pytest.raises(ValueError):
        g.update_concept(a["id"], {"embedding": b"x"})
    with pytest.raises(ValueError):
        g.update_concept(a["id"], {"name": "复数"})  # 同学科同名
    with pytest.raises(ValueError):
        g.update_concept("nope", {"name": "x"})
    # delete 级联删除关系
    g.delete_concept(c["id"])
    assert g.get_concept(c["id"]) is None
    assert all(c["id"] not in (l["src"], l["dst"]) for l in g.list_links())


def test_set_mastery_status():
    a = up("导数", "数学")
    assert g.set_mastery(a["id"], 0.85)["status"] == "mastered"
    assert g.set_mastery(a["id"], 0.3)["status"] == "learning"
    assert g.set_mastery(a["id"], 0)["status"] == "new"
    r = g.set_mastery(a["id"], 1.7, "review")
    assert r["mastery"] == 1.0 and r["status"] == "review"
    idea = up("反馈", kind="idea")
    assert idea["status"] == "idea"
    assert g.set_mastery(idea["id"], 0)["status"] == "idea"
    with pytest.raises(ValueError):
        g.set_mastery(a["id"], 0.5, "bogus")


# ------------------------------------------------------------------ 关系
def test_links_confirm_reject_invalidate():
    a, b, c = up("A", "s"), up("B", "s"), up("C", "s")
    l = g.add_link(a["id"], b["id"], "prereq", reason="r1", confidence=0.4)
    assert l["confirmed"] is False and l["origin"] == "ai" and l["valid_to"] is None
    l2 = g.add_link(a["id"], b["id"], "prereq", reason="r2", confidence=0.7)
    assert l2["id"] == l["id"] and l2["reason"] == "r2" and l2["confidence"] == 0.7
    s1 = g.add_link(a["id"], c["id"], "similar")
    s2 = g.add_link(c["id"], a["id"], "similar")   # 对称关系反向也视为同一条
    assert s1["id"] == s2["id"]
    assert len(g.list_links(confirmed=False)) == 2
    assert g.confirm_link(l["id"], True)["confirmed"] is True
    assert g.add_link(a["id"], b["id"], "prereq", confirmed=False)["confirmed"] is True  # 不降级
    assert len(g.list_links(confirmed=True)) == 1
    assert g.confirm_link(s1["id"], False) is None
    assert g.get_link(s1["id"]) is None
    inv = g.invalidate_link(l["id"])
    assert inv["valid_to"] is not None
    assert g.list_links(a["id"]) == []
    assert len(g.link_history(a["id"])) == 1
    # 失效后再添加 → 新的有效关系
    l3 = g.add_link(a["id"], b["id"], "prereq")
    assert l3["id"] != l["id"]
    with pytest.raises(ValueError):
        g.add_link(a["id"], b["id"], "bogus")
    with pytest.raises(ValueError):
        g.add_link(a["id"], a["id"], "prereq")
    with pytest.raises(ValueError):
        g.add_link(a["id"], "missing", "prereq")
    with pytest.raises(ValueError):
        g.confirm_link("missing", True)


def test_neighbors_multi_hop():
    a, b, c, d = (up(n, "s") for n in "ABCD")
    g.add_link(a["id"], b["id"], "prereq")
    g.add_link(b["id"], c["id"], "similar")
    g.add_link(d["id"], c["id"], "apply")
    n1 = g.neighbors(a["id"])
    assert [(e["concept"]["name"], e["hops"]) for e in n1] == [("B", 1)]
    assert n1[0]["direction"] == "out"
    n3 = g.neighbors(a["id"], hops=3)
    assert [(e["concept"]["name"], e["hops"]) for e in n3] == [("B", 1), ("C", 2), ("D", 3)]
    assert n3[2]["via"] == c["id"] and n3[2]["direction"] == "in"
    assert [e["concept"]["name"] for e in g.neighbors(a["id"], types=["prereq"], hops=3)] == ["B"]
    with pytest.raises(ValueError):
        g.neighbors(a["id"], hops=0)


# ------------------------------------------------------------------ PPR / 子图
def test_ppr_ranking():
    s, a, b, c, far = (up(n, "s") for n in ["S", "A1", "B1", "C1", "Far"])
    x, y, p, i = (up(n, "s") for n in ["X", "Y", "P", "I"])
    g.add_link(s["id"], a["id"], "prereq", confirmed=True)
    g.add_link(a["id"], b["id"], "prereq", confirmed=True)
    g.add_link(b["id"], c["id"], "prereq", confirmed=True)
    g.add_link(s["id"], x["id"], "similar", confirmed=True)
    g.add_link(s["id"], y["id"], "similar", confirmed=False)
    g.add_link(s["id"], p["id"], "prereq", confirmed=True)
    g.add_link(s["id"], i["id"], "idea", confirmed=True)
    r = g.ppr([s["id"]], k=20)
    sc = dict(r)
    assert r[0][0] == s["id"]
    assert sc[a["id"]] > sc[b["id"]] > sc[c["id"]]          # 距离衰减
    assert sc[x["id"]] > sc[y["id"]]                         # 已确认 > 未确认
    assert sc[p["id"]] > sc[i["id"]]                         # prereq > idea
    assert far["id"] not in sc                               # 不连通节点无分
    # 掌握度调节：已掌握节点得分下降
    before = sc[p["id"]]
    g.set_mastery(p["id"], 1.0)
    assert dict(g.ppr([s["id"]], k=20))[p["id"]] < before
    # 自定义权重
    r2 = dict(g.ppr([s["id"]], k=20, weights={"idea": 5.0}))
    assert r2[i["id"]] > r2[p["id"]]
    assert len(g.ppr([s["id"]], k=3)) == 3
    assert g.ppr(["missing"]) == []
    with pytest.raises(ValueError):
        g.ppr([s["id"]], alpha=1.5)
    with pytest.raises(ValueError):
        g.ppr([s["id"]], weights={"bogus": 1})


def test_subgraph_and_compact():
    tri = up("三角函数", "数学")
    cpx = up("复数", "数学")
    eul = up("欧拉公式", "数学")
    fou = up("傅里叶级数", "数学")
    tay = up("泰勒展开", "数学")
    sub_ = up("换元积分上下限", "数学")
    new = up("傅里叶变换", "数学")
    g.set_mastery(tri["id"], 0.9)
    g.set_mastery(cpx["id"], 0.85)
    g.set_mastery(eul["id"], 0.4)
    g.set_mastery(fou["id"], 0.2)
    g.set_mastery(tay["id"], 0.95)
    g.set_mastery(sub_["id"], 0.5)
    g.add_link(eul["id"], fou["id"], "prereq", confirmed=True)
    g.add_link(tay["id"], fou["id"], "similar", confirmed=True)
    g.add_link(tri["id"], eul["id"], "prereq", confirmed=True)
    g.add_link(cpx["id"], eul["id"], "prereq", confirmed=True)
    g.add_link(fou["id"], sub_["id"], "apply")
    g.add_link(fou["id"], new["id"], "extend", confirmed=True)
    # 错题本（直接写表模拟题库模块的数据）
    db.insert("questions", {"id": "q1", "stem": "计算", "concepts": '["换元积分上下限"]', "created": db.now()})
    db.insert("wrong_book", {"question_id": "q1", "count": 3, "graduated": 0})
    sub = g.subgraph([fou["id"]], k=15)
    assert sub["nodes"][0]["id"] == fou["id"]
    assert len(sub["nodes"]) == 7 and len(sub["links"]) == 6
    assert {"score", "wrong"} <= set(sub["nodes"][0])
    text = g.serialize_compact(sub)
    lines = text.splitlines()
    mastered = next(x for x in lines if x.startswith("#已掌握 "))
    assert set(mastered.split()[1:]) == {"三角函数", "复数", "泰勒展开"}
    learning = next(x for x in lines if x.startswith("#学习中 "))
    assert "欧拉公式(0.4)" in learning and "傅里叶级数(0.2)" in learning
    assert "#薄弱 换元积分上下限(错3)" in lines
    assert "#待学 傅里叶变换" in lines
    rel = next(x for x in lines if x.startswith("#关系 "))
    assert "欧拉公式→前置→傅里叶级数" in rel and "泰勒展开~相似~傅里叶级数" in rel
    assert "傅里叶级数→应用?→换元积分上下限" in rel   # 未确认关系带 ?
    assert " | " in rel
    assert g.subgraph([], k=5) == {"nodes": [], "links": []}
    assert g.serialize_compact({"nodes": [], "links": []}) == ""
    assert len(g.subgraph([fou["id"]], k=3)["nodes"]) == 3


# ------------------------------------------------------------------ 路径 / ZPD
def test_learning_path():
    A, B, C, D, E, M = (up(n, "s") for n in ["A", "B", "C", "D", "E", "M"])
    g.set_mastery(A["id"], 0.9)
    g.set_mastery(M["id"], 0.9)
    g.add_link(A["id"], B["id"], "prereq")
    g.add_link(B["id"], D["id"], "prereq")
    g.add_link(C["id"], D["id"], "extend")
    g.add_link(E["id"], C["id"], "prereq")
    g.add_link(M["id"], E["id"], "prereq")
    g.add_link(D["id"], A["id"], "similar")  # 非 prereq/extend 关系不影响
    path = g.learning_path(D["id"])
    assert path[-1] == D["id"]
    assert set(path) == {B["id"], C["id"], D["id"], E["id"]}
    assert path.index(E["id"]) < path.index(C["id"])
    assert g.learning_path(A["id"]) == [A["id"]]
    # 写入口硬拦截新 prereq 成环；同时直插历史脏环验证 learning_path 读端容错仍成立
    with pytest.raises(ValueError) as cycle_exc:
        g.add_link(D["id"], B["id"], "prereq")
    assert getattr(cycle_exc.value, "error_code", None) == "ERR_GRAPH_PREREQ_CYCLE"
    ts_leg = db.now()
    db.insert(
        "concept_links",
        {
            "id": db.new_id(),
            "src": D["id"],
            "dst": B["id"],
            "type": "prereq",
            "reason": "legacy_dirty_cycle",
            "confirmed": 1,
            "origin": "legacy",
            "confidence": 0.5,
            "valid_from": ts_leg,
            "valid_to": None,
            "created": ts_leg,
        },
    )
    p2 = g.learning_path(D["id"])
    assert p2[-1] == D["id"] and set(p2) == set(path)
    with pytest.raises(ValueError):
        g.learning_path("missing")


def test_zpd():
    T, P1, U, P2, L, FAR = (up(n, "s") for n in ["T", "P1", "U", "P2", "L", "FAR"])
    g.set_mastery(P1["id"], 0.9)
    g.add_link(P1["id"], T["id"], "prereq")      # T 的前置已掌握 → T 可学
    g.add_link(T["id"], U["id"], "extend")
    g.add_link(P2["id"], U["id"], "prereq")      # U 的前置 P2 未掌握 → 不在 ZPD
    g.add_link(T["id"], L["id"], "similar")
    g.add_link(L["id"], FAR["id"], "similar")    # 距主题 2 跳
    z = g.zpd([T["id"]], hops=1)
    assert z[0] == T["id"]
    assert set(z) == {T["id"], P1["id"], L["id"]}
    g.set_mastery(U["id"], 0.3)                  # 本身已在学 → 进入白名单
    assert U["id"] in g.zpd([T["id"]], hops=1)
    assert FAR["id"] in g.zpd([T["id"]], hops=2)
    assert g.zpd([]) == []


# ------------------------------------------------------------------ 社区 / 洞察 / 导出
def test_communities_deterministic():
    g1 = [up(n, "数学") for n in ["a1", "a2", "a3"]]
    g2 = [up(n, "物理") for n in ["b1", "b2", "b3"]]
    lone = up("lone", "化学")
    for grp in (g1, g2):
        g.add_link(grp[0]["id"], grp[1]["id"], "prereq", confirmed=True)
        g.add_link(grp[1]["id"], grp[2]["id"], "similar", confirmed=True)
        g.add_link(grp[0]["id"], grp[2]["id"], "part", confirmed=True)
    g.add_link(g1[2]["id"], g2[0]["id"], "idea")  # 弱桥
    c1 = g.communities()
    assert c1 == g.communities()
    groups = sorted(sorted(v) for v in c1.values())
    assert sorted(x["id"] for x in g1) in groups
    assert sorted(x["id"] for x in g2) in groups
    assert [lone["id"]] in groups
    assert all(k.startswith("c_") for k in c1)


def test_insights(monkeypatch):
    _enable_fake_real_embed(monkeypatch)
    a = up("负反馈调节", "生物")
    b = up("负反馈控制", "自动化")
    up("负反馈机制", "生物")              # 同学科 → 不作为洞察
    idea = up("负反馈思想", kind="idea")
    up("细胞分裂", "生物")
    res = g.insights(limit=10)
    pairs = {frozenset((r["a"], r["b"])) for r in res}
    assert frozenset((a["id"], b["id"])) in pairs
    top = res[0]
    assert top["kind"] in ("cross", "idea") and top["reason"]
    assert any(r["kind"] == "idea" and idea["id"] in (r["a"], r["b"]) for r in res)
    for r in res:
        if r["kind"] == "cross":
            assert r["a_subject"] != r["b_subject"]
    scores = [r["score"] for r in res]
    assert scores == sorted(scores, reverse=True)
    # 已连接的不再推荐
    g.add_link(a["id"], b["id"], "cross")
    assert frozenset((a["id"], b["id"])) not in {frozenset((r["a"], r["b"])) for r in g.insights(10)}
    assert len(g.insights(limit=1)) <= 1


def test_export_graph():
    a = up("极限", "数学", "趋近")
    b = up("导数", "数学")
    c = up("牛顿定律", "物理")
    g.set_mastery(a["id"], 0.8)
    g.add_link(a["id"], b["id"], "prereq", reason="先学极限")
    inv = g.add_link(b["id"], c["id"], "apply")
    g.invalidate_link(inv["id"])
    ex = g.export_graph()
    assert len(ex["nodes"]) == 3
    assert set(ex["nodes"][0]) == {"id", "name", "subject", "kind", "status", "mastery", "importance", "summary"}
    assert len(ex["links"]) == 1
    assert set(ex["links"][0]) == {"id", "src", "dst", "type", "confirmed", "reason"}
    subj = {s["name"]: s for s in ex["subjects"]}
    assert subj["数学"]["count"] == 2 and subj["数学"]["mastery"] == 0.4
    assert subj["物理"]["count"] == 1


# ------------------------------------------------------------------ 摘要金字塔
def _seed_pyramid():
    m = [up(n, "数学", f"{n}的定义") for n in ["傅里叶级数", "欧拉公式", "三角函数"]]
    p = [up(n, "物理", f"{n}的规律") for n in ["牛顿定律", "动量守恒"]]
    g.add_link(m[1]["id"], m[0]["id"], "prereq", confirmed=True)
    g.add_link(m[2]["id"], m[1]["id"], "prereq", confirmed=True)
    g.add_link(p[0]["id"], p[1]["id"], "extend", confirmed=True)
    return m, p


def test_pyramid_incremental():
    m, p = _seed_pyramid()
    s1 = asyncio.run(pm.build_pyramid())
    assert s1["L1"]["built"] == 5 and s1["L2"]["built"] == 2 and s1["L3"]["built"] == 2
    l1 = pm.get_summaries(1)
    assert len(l1) == 5 and all(count_tokens(x["text"]) <= 80 for x in l1)
    card = next(x for x in l1 if x["key"] == m[0]["id"])
    assert "傅里叶级数" in card["text"] and card["members"] == [m[0]["id"]]
    l2 = pm.get_summaries(2)
    assert len(l2) == 2 and all(len(x["members"]) >= 2 for x in l2)
    assert {x["key"] for x in pm.get_summaries(3)} == {"数学", "物理"}
    assert db.q1("SELECT COUNT(*) AS n FROM traces WHERE name='concept_card'")["n"] == 5
    # 无变化 → 全部跳过
    s2 = asyncio.run(pm.build_pyramid())
    assert s2["L1"] == {"built": 0, "skipped": 5}
    assert s2["L2"]["built"] == 0 and s2["L3"]["built"] == 0
    # 修改一个概念 → 只重建该卡 + 所在社区 + 所在学科
    g.update_concept(p[0]["id"], {"summary": "F=ma"})
    s3 = asyncio.run(pm.build_pyramid())
    assert s3["L1"]["built"] == 1 and s3["L2"]["built"] == 1 and s3["L3"] == {"built": 1, "skipped": 1}
    # 删除概念 → 清理过期条目
    g.delete_concept(p[1]["id"])
    s4 = asyncio.run(pm.build_pyramid())
    assert s4["removed"] >= 1
    assert all(x["key"] != p[1]["id"] for x in pm.get_summaries(1))
    # force 全部重建
    s5 = asyncio.run(pm.build_pyramid(force=True))
    assert s5["L1"]["built"] == 4
    with pytest.raises(ValueError):
        pm.get_summaries(7)


def test_pyramid_llm_failure_fallback(monkeypatch):
    up("概念甲", "数学", "甲的定义")
    from app.providers import registry

    class Boom:
        async def complete(self, *a, **k):
            raise RuntimeError("模型不可用")

    # 注意：不能用 monkeypatch.undo()，否则会撤销 conftest 的环境隔离
    with monkeypatch.context() as mp:
        mp.setattr(registry, "llm_for", lambda task: Boom())
        s = asyncio.run(pm.build_pyramid())
        assert s["L1"]["built"] == 1
        card = pm.get_summaries(1)[0]
        assert card["text"] == "概念甲：甲的定义" and card["hash"].startswith("fallback:")
    # 兜底条目下次构建会重试
    assert asyncio.run(pm.build_pyramid())["L1"]["built"] == 1


def test_summaries_for_budget_and_breadth():
    m, p = _seed_pyramid()
    asyncio.run(pm.build_pyramid())
    narrow = asyncio.run(pm.summaries_for("傅里叶级数的系数怎么求", 300))
    assert narrow and narrow[0]["level"] == 1 and narrow[0]["key"] == m[0]["id"]
    broad = asyncio.run(pm.summaries_for("帮我回顾一下数学", 300))
    assert broad and broad[0]["level"] == 3 and broad[0]["key"] == "数学"
    for budget in (10, 40, 120):
        res = asyncio.run(pm.summaries_for("帮我回顾一下数学和物理", budget))
        assert sum(r["tokens"] for r in res) <= budget
        assert all(set(r) >= {"level", "key", "title", "text"} for r in res)
    assert asyncio.run(pm.summaries_for("数学", 0)) == []
    assert asyncio.run(pm.summaries_for("", 100)) == []
    assert pm.is_broad_query("总结线性代数") and not pm.is_broad_query("特征值怎么求")


# ------------------------------------------------------------------ API
@pytest.fixture
def api():
    """只挂载本模块路由的独立应用，避免依赖其他并行模块。"""
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient
    from app.api.graph import router

    app = FastAPI()
    app.include_router(router)

    @app.exception_handler(ValueError)
    async def _ve(_req, exc):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    with TestClient(app) as c:
        yield c


def test_api(api):
    a = api.post("/api/graph/concepts", json={"name": "欧拉公式", "subject": "数学", "summary": "e^ix"}).json()
    b = api.post("/api/graph/concepts", json={"name": "傅里叶级数", "subject": "数学"}).json()
    c = api.post("/api/graph/concepts", json={"name": "Euler", "subject": "数学"}).json()
    assert api.post("/api/graph/concepts", json={"name": "欧拉公式", "subject": "数学"}).json()["id"] == a["id"]
    assert api.post("/api/graph/concepts", json={"name": "x", "kind": "bad"}).status_code == 400
    assert len(api.get("/api/graph/concepts", params={"subject": "数学"}).json()) == 3

    r = api.put(f"/api/graph/concepts/{b['id']}", json={"summary": "周期函数展开"})
    assert r.status_code == 200 and r.json()["summary"] == "周期函数展开"
    assert api.put("/api/graph/concepts/missing", json={"summary": "x"}).status_code == 404
    assert api.put(f"/api/graph/concepts/{b['id']}/mastery", json={"mastery": 0.3}).json()["status"] == "learning"

    l = api.post("/api/graph/links", json={"src": a["id"], "dst": b["id"], "type": "prereq"}).json()
    assert l["confirmed"] is True and l["origin"] == "user"
    assert api.post("/api/graph/links", json={"src": a["id"], "dst": b["id"], "type": "zzz"}).status_code == 400
    l2 = api.post("/api/graph/links", json={"src": c["id"], "dst": b["id"], "type": "similar",
                                            "confirmed": False, "origin": "ai"}).json()
    r = api.put(f"/api/graph/links/{l2['id']}/confirm", json={"ok": False}).json()
    assert r["deleted"] is True
    assert api.put(f"/api/graph/links/{l2['id']}/confirm", json={"ok": True}).status_code == 404

    path = api.get("/api/graph/path", params={"target": b["id"]}).json()
    assert path["path"] == [a["id"], b["id"]] and path["concepts"][0]["name"] == "欧拉公式"
    nb = api.get("/api/graph/neighbors", params={"id": a["id"], "hops": 2}).json()
    assert nb[0]["concept"]["id"] == b["id"]
    assert api.get("/api/graph/neighbors", params={"id": "missing"}).status_code == 404
    sub = api.get("/api/graph/subgraph", params={"seeds": b["id"], "k": 5}).json()
    assert "#关系 欧拉公式→前置→傅里叶级数" in sub["compact"]
    assert isinstance(api.get("/api/graph/insights").json(), list)
    assert isinstance(api.get("/api/graph/communities").json(), dict)
    assert b["id"] in api.get("/api/graph/zpd", params={"topics": b["id"]}).json()["ids"]

    m = api.post("/api/graph/concepts/merge", json={"keep_id": a["id"], "drop_id": c["id"]}).json()
    assert "Euler" in m["aliases"]
    assert api.post("/api/graph/concepts/merge", json={"keep_id": a["id"], "drop_id": a["id"]}).status_code == 400

    built = api.post("/api/graph/pyramid/build").json()
    assert built["L1"]["built"] == 2
    assert api.post("/api/graph/pyramid/build", json={"force": True}).json()["L1"]["built"] == 2
    assert len(api.get("/api/graph/summaries", params={"level": 1}).json()) == 2
    sf = api.post("/api/graph/summaries/for", json={"query": "傅里叶级数", "budget": 200}).json()
    assert sf and sf[0]["title"] == "傅里叶级数"

    ex = api.get("/api/graph").json()
    assert len(ex["nodes"]) == 2 and len(ex["links"]) == 1 and ex["subjects"][0]["name"] == "数学"
    lid = ex["links"][0]["id"]
    assert api.post(f"/api/graph/links/{lid}/invalidate").json()["valid_to"]
    assert api.get("/api/graph/links").json() == []
    assert api.delete(f"/api/graph/links/{lid}").json()["ok"]
    assert api.delete(f"/api/graph/concepts/{b['id']}").json()["ok"]
    assert api.delete(f"/api/graph/concepts/{b['id']}").status_code == 404
    assert api.get(f"/api/graph/concepts/{a['id']}").json()["name"] == "欧拉公式"
