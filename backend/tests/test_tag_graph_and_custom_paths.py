"""TDD regression suite for Tag-driven many-to-many Knowledge Graph, zero ghost cleanup,
KB decoupling, unlimited switchable custom learning paths, closure priority, and constant-window AI curation."""
from __future__ import annotations

import asyncio


def _run(coro):
    return asyncio.run(coro)


def test_untagged_and_meta_tag_notes_never_pollute_graph(client):
    """无 Tag 测试笔记与纯状态元标签笔记绝不写入 concepts，也不抢占今日学习主线。"""
    r1 = client.post(
        "/api/notes/create",
        json={
            "title": "随便测试123",
            "folder": "",
            "body": "# 随便测试123\n\n## 测试小节\n\n这是一篇完全不是知识点的测试笔记。\n",
        },
    )
    assert r1.status_code == 200

    r2 = client.post(
        "/api/notes/create",
        json={
            "title": "今日杂记",
            "folder": "",
            "body": "# 今日杂记\n\n#测试 #草稿 #待复习\n\n纯状态元标签不进知识网。\n",
        },
    )
    assert r2.status_code == 200

    assert client.get("/api/graph/concepts").json() == []
    g_exp = client.get("/api/graph").json()
    assert g_exp["nodes"] == []
    lp = client.get("/api/learn/learning-paths").json()
    assert lp["tracks"] == []


def test_tag_driven_many_to_many_notes_hierarchy_and_ghost_cleanup(client):
    """多对多 Tag-Note 绑定、层级 Tag 自动建 part 边，以及删/归档/移 Tag/改名后的彻底防幽灵清理。"""
    # 1. 两篇笔记共用同一层级 Tag（多对多），且各自携带额外 Tag
    n1 = client.post(
        "/api/notes/create",
        json={
            "title": "泰勒展开推导",
            "folder": "数学",
            "body": "# 泰勒展开推导\n\n用高阶导数在局部逼近光滑函数。\n",
            "frontmatter": {"tags": ["数学/微积分/泰勒展开", "基展开"]},
        },
    ).json()
    n2 = client.post(
        "/api/notes/create",
        json={
            "title": "泰勒余项误差分析",
            "folder": "数学",
            "body": "# 泰勒余项误差分析\n\n拉格朗日余项给出截断误差上界。\n",
            "frontmatter": {"tags": ["数学/微积分/泰勒展开", "误差分析"]},
        },
    ).json()

    concepts = client.get("/api/graph/concepts").json()
    by_name = {c["name"]: c for c in concepts}
    assert "泰勒展开" in by_name
    assert "微积分" in by_name
    assert "基展开" in by_name
    assert "误差分析" in by_name
    assert by_name["泰勒展开"]["subject"] == "数学"

    # 层级标签自动建立 泰勒展开 --part--> 微积分
    links = client.get("/api/graph/links").json()
    assert any(
        lk["src"] == by_name["泰勒展开"]["id"]
        and lk["dst"] == by_name["微积分"]["id"]
        and lk["type"] == "part"
        for lk in links
    )

    # 知识网导出与 source 接口均返回该 Tag 下的 2 篇关联笔记
    g_exp = client.get("/api/graph").json()
    taylor_node = next(n for n in g_exp["nodes"] if n["name"] == "泰勒展开")
    assert taylor_node["note_count"] == 2
    assert {ln["path"] for ln in taylor_node["linked_notes"]} == {n1["path"], n2["path"]}

    src_info = client.get(f"/api/graph/concepts/{by_name['泰勒展开']['id']}/source").json()
    assert len(src_info["source"]["notes"]) == 2

    # Tag 词表接口准确反映 note_count
    tags_res = client.get("/api/graph/tags").json()["tags"]
    taylor_tag = next(t for t in tags_res if t["name"] == "泰勒展开")
    assert taylor_tag["note_count"] == 2

    # 2. 移除 n2 的 #误差分析 标签 -> 纯笔记派生的「误差分析」概念立即回收，零幽灵残留
    r_patch = client.patch(
        "/api/notes/frontmatter",
        json={"path": n2["path"], "changes": {"tags": ["数学/微积分/泰勒展开"]}},
    )
    assert r_patch.status_code == 200
    assert not any(c["name"] == "误差分析" for c in client.get("/api/graph/concepts").json())

    # 3. 给「基展开」添加独立学习资产（手动标定），再新建纯笔记派生「临时测试概念」并删除两篇笔记
    r_man = client.put(
        f"/api/graph/concepts/{by_name['基展开']['id']}/mastery",
        json={"mastery": 0.88, "status": "mastered", "source": "graph_drawer_button"},
    )
    assert r_man.status_code == 200

    n_tmp = client.post(
        "/api/notes/create",
        json={
            "title": "临时草稿",
            "folder": "",
            "body": "# 临时草稿\n\n#临时实验概念\n\n删完就该彻底消失。\n",
        },
    ).json()
    assert any(c["name"] == "临时实验概念" for c in client.get("/api/graph/concepts").json())

    # 删除临时笔记 -> 临时实验概念彻底消失
    assert client.delete("/api/notes", params={"path": n_tmp["path"]}).status_code == 200
    assert not any(c["name"] == "临时实验概念" for c in client.get("/api/graph/concepts").json())

    # 删除 n1 -> 「泰勒展开」仍挂着 n2（不删，note_count 变为 1）；「基展开」有手动标定独立资产（保留但 note_path 置空）
    assert client.delete("/api/notes", params={"path": n1["path"]}).status_code == 200
    after_concepts = {c["name"]: c for c in client.get("/api/graph/concepts").json()}
    assert "泰勒展开" in after_concepts
    assert after_concepts["泰勒展开"]["note_path"] == n2["path"]
    assert "基展开" in after_concepts
    assert after_concepts["基展开"]["note_path"] is None

    # 重命名 n2 -> concept_notes 与 note_path 同步更新，健康检查悬空数为 0
    r_ren = client.post("/api/notes/rename", json={"old": n2["path"], "new": "数学/泰勒余项重命名.md"})
    assert r_ren.status_code == 200
    assert client.get(f"/api/graph/concepts/{by_name['泰勒展开']['id']}").json()["note_path"] == "数学/泰勒余项重命名.md"
    health = client.get("/api/graph/health").json()
    assert health["dangling_count"] == 0


def test_kb_upload_decoupled_from_personal_knowledge_graph(client):
    """上传/安装参考资料库默认只建 RAG 切块索引，不往个人知识网自动灌入未学目录节点。"""
    kb = client.post("/api/kb", json={"name": "数字信号处理参考库", "description": "教材讲义"}).json()
    doc = client.post(
        f"/api/kb/{kb['id']}/documents",
        json={
            "title": "第1章 采样定理与混叠",
            "text": "# 采样定理\n\n## 奈奎斯特频率\n\n采样率需大于最高信号频率两倍。\n",
            "source": "manual",
        },
    )
    assert doc.status_code == 200
    # 个人知识网未被自动灌入 KB 节点
    assert client.get("/api/graph/concepts").json() == []

    # 显式调用 sync_kb_to_graph 后节点标记 source_origin='kb_catalog'，且未触碰时不污染今日学习路径与队列
    from app.graph import auto_link
    _run(auto_link.sync_kb_to_graph(kb["id"]))
    concepts = client.get("/api/graph/concepts").json()
    assert len(concepts) >= 1
    assert all(c.get("source_origin") == "kb_catalog" for c in concepts)
    assert client.get("/api/learn/learning-paths").json()["tracks"] == []
    assert client.get("/api/learn/today-queue").json()["items"] == []


def test_unlimited_switchable_learning_paths_closure_priority_and_customize_dag(client):
    """不限长度学习路径、无逻辑关系收口优先排序、无假前置箭头，以及按在学点定制路径与 DAG 防环。"""
    from app.graph import graph as g

    # 1. 构造一条 7 步真实 prereq 链（验证不再被截断为 5 步）
    chain_ids = []
    for i in range(1, 8):
        c = _run(g.upsert_concept(f"阶梯概念{i}", "数学", f"第 {i} 步前置", status="learning" if i == 7 else "new", source_origin="goal"))
        if i == 7:
            g.record_concept_event(c["id"], "user_manual_mastery", {"mastery": 0.40, "status": "learning", "source": "ui_manual"})
        chain_ids.append(c["id"])
        if i > 1:
            g.add_link(chain_ids[-2], chain_ids[-1], "prereq", f"{i-1}->{i}", confirmed=True)

    detail7 = client.get(f"/api/learn/learning-paths/{chain_ids[-1]}").json()
    assert detail7["length"] == 7
    assert len(detail7["nodes"]) == 7
    assert len(detail7["edges"]) == 6
    assert detail7["has_prereqs"] is True
    assert [n["full_name"] for n in detail7["nodes"]] == [f"阶梯概念{i}" for i in range(1, 8)]

    # 2. 构造 3 个彼此无逻辑关系的在学概念（不同掌握度）-> 无逻辑关系时优先掌握度高但未满者（0.68 > 0.40 > 0.22）
    c_low = _run(g.upsert_concept("孤立低进度", "物理", "刚起步", status="learning", source_origin="manual"))
    g.record_concept_event(c_low["id"], "user_manual_mastery", {"mastery": 0.22, "status": "learning", "source": "ui_manual"})

    c_high = _run(g.upsert_concept("孤立快收口", "电子", "临门一脚", status="learning", source_origin="manual"))
    g.record_concept_event(c_high["id"], "user_manual_mastery", {"mastery": 0.68, "status": "learning", "source": "ui_manual"})

    lp = client.get("/api/learn/learning-paths").json()
    track_names = [t["full_name"] for t in lp["tracks"]]
    assert "孤立快收口" in track_names and "孤立低进度" in track_names
    assert track_names.index("孤立快收口") < track_names.index("孤立低进度")

    # 孤立概念的专属路径严格返回 length==1 且 edges==[]，绝不拿无关节点硬凑假箭头
    iso_detail = client.get(f"/api/learn/learning-paths/{c_high['id']}").json()
    assert iso_detail["length"] == 1
    assert iso_detail["edges"] == []
    assert iso_detail["has_prereqs"] is False

    # 3. 为孤立在学知识点定制学习路径（预览 -> 确认写入）
    prev = client.post(
        "/api/learn/learning-paths/customize",
        json={"concept_id": c_high["id"], "topic": "孤立快收口", "preview_only": True},
    ).json()
    assert prev["preview"] is True
    assert len(prev["steps"]) >= 2

    saved = client.post(
        "/api/learn/learning-paths/customize",
        json={
            "concept_id": c_high["id"],
            "topic": "孤立快收口",
            "preview_only": False,
            "approved_steps": [
                {"name": "电路基础", "summary": "基尔霍夫定律"},
                {"name": "时序约束", "summary": "建立保持时间"},
                {"name": "孤立快收口", "summary": "综合收口"},
            ],
        },
    ).json()
    assert saved["ok"] is True
    assert saved["path"]["length"] == 3
    assert saved["path"]["has_prereqs"] is True
    assert [n["full_name"] for n in saved["path"]["nodes"]] == ["电路基础", "时序约束", "孤立快收口"]


def test_constant_window_curator_dag_guard_and_draft_merge_rewrites_markdown(client):
    """AI 常量窗口图谱整理：DAG 环路硬拦截、提案入草稿箱、批准合并时同步回写 Markdown frontmatter.tags。"""
    from app.graph import curator, graph as g

    # 1. 创建两篇近义分裂 Tag 笔记
    n_a = client.post(
        "/api/notes/create",
        json={
            "title": "傅里叶主笔记",
            "folder": "数学",
            "body": "# 傅里叶主笔记\n\n正交基展开。\n",
            "frontmatter": {"tags": ["数学/傅里叶级数"]},
        },
    ).json()
    n_b = client.post(
        "/api/notes/create",
        json={
            "title": "傅里叶补充笔记",
            "folder": "数学",
            "body": "# 傅里叶补充笔记\n\n周期函数频谱。\n",
            "frontmatter": {"tags": ["数学/傅里叶级数展开"]},
        },
    ).json()

    # 2. 验证健康体检识别出近义重复 Tag 候选
    h0 = client.get("/api/graph/health").json()
    assert h0["dangling_count"] == 0
    assert h0["prereq_cycle_count"] == 0
    assert len(h0["duplicate_candidates"]) >= 1

    # 3. 验证 DAG 无环护栏拦截成环 prereq
    c1 = _run(g.upsert_concept("环测试A", "测试学科", status="learning", source_origin="manual"))
    c2 = _run(g.upsert_concept("环测试B", "测试学科", status="learning", source_origin="manual"))
    g.add_link(c1["id"], c2["id"], "prereq", "A->B", confirmed=True)
    acc, rej = curator.validate_graph_ops([
        {"op": "add_link", "src_id": c2["id"], "dst_id": c1["id"], "type": "prereq", "reason": "非法反向成环"},
    ])
    assert acc == []
    assert len(rej) == 1 and rej[0]["reject_code"] == "prereq_cycle_blocked"

    # 4. 触发脏社区整理 -> 提案先入草稿箱（不静默改库），批准后原子合并并回写 Markdown tags
    cur_res = client.post("/api/graph/curate", json={"subject": "数学", "stage_to_drafts": True}).json()
    assert cur_res["ok"] is True
    assert cur_res["draft"] is not None
    assert cur_res["draft"]["kind"] == "graph_patch"
    assert any(op["op"] == "merge_tags" for op in cur_res["ops"])

    # 审批前两概念仍在
    before_names = {c["name"] for c in client.get("/api/graph/concepts").json()}
    assert "傅里叶级数" in before_names and "傅里叶级数展开" in before_names

    # 提交批准草稿
    comm = client.post(f"/api/learn/drafts/{cur_res['draft']['id']}/commit", json={}).json()
    assert comm["kind"] == "graph_patch"
    assert comm["committed"]["applied_count"] >= 1
    assert comm["committed"]["notes_rewritten"] >= 1

    # 合并后只剩 1 个规范 Tag 概念，且两篇笔记都挂在它下面，磁盘 Markdown frontmatter 也已同步统一
    after_names = {c["name"] for c in client.get("/api/graph/concepts").json()}
    assert ("傅里叶级数" in after_names) ^ ("傅里叶级数展开" in after_names)
    kept_name = "傅里叶级数" if "傅里叶级数" in after_names else "傅里叶级数展开"
    note_b_after = client.get("/api/notes/read", params={"path": n_b["path"]}).json()
    assert any(kept_name in str(tg) for tg in (note_b_after.get("tags") or []))

    # 5. 写时 O(1) 常量窗口 Tag 推荐
    sug = client.post("/api/graph/suggest-tags", json={"path": n_a["path"]}).json()
    assert sug["window_size"] <= 15
    assert isinstance(sug["matched_tags"], list) and isinstance(sug["new_tags"], list)


def test_atomic_granularity_starter_coarse_detection_and_decompose_replacement(client):
    """验证原子知识点粒度：起步骨架不再生成整章占位、粗粒度检测零误伤原子定理、一键拆细可就地替换空章节并保护带笔记节点。"""
    from app.graph import curator, graph as g

    # 1. 粗粒度判定：精准拦截整章/课程/空泛模板名，绝不误伤“抽屉原理/叠加原理/基础解系”等真实原子知识点
    for coarse_nm in ("数字电路基础", "离散数学基础", "数据结构与算法", "第3章 触发器", "微积分基础导论", "线性代数核心机制"):
        assert curator.is_coarse_concept_name(coarse_nm) is True, coarse_nm
    for atomic_nm in ("卡诺图画圈化简法则", "建立时间与保持时间约束", "抽屉原理", "叠加原理", "泡利不相容原理", "矩阵秩与基础解系"):
        assert curator.is_coarse_concept_name(atomic_nm) is False, atomic_nm

    # 2. 新建学习者填专业生成的起步骨架必须是精简 3 步原子知识点链（不再一口气铺 8-10 节整章占位）
    r_prof = client.put("/api/learn/profile", json={"stage": "大一", "major": "计算机科学", "daily_minutes": 60})
    assert r_prof.status_code == 200
    seeded = client.get("/api/graph/concepts").json()
    seeded_names = [c["name"] for c in seeded]
    assert 2 <= len(seeded_names) <= 4
    assert "离散数学基础" not in seeded_names
    assert "数据结构" not in seeded_names
    assert all(not curator.is_coarse_concept_name(nm) for nm in seeded_names)

    # 3. 模拟历史库里已残留的粗粒度占位节点「数字电路基础」→「微控制器与外设」并挂在活跃目标下
    c_dig = _run(g.upsert_concept("数字电路基础", "电子与嵌入式", "老版本整章占位", status="learning", source_origin="goal"))
    c_mcu = _run(g.upsert_concept("微控制器与外设", "电子与嵌入式", "老版本下游占位", status="new", source_origin="goal"))
    g.add_link(c_dig["id"], c_mcu["id"], "prereq", "老骨架链", confirmed=True, origin="skeleton")
    client.post("/api/learn/goals", json={"title": "数字电路攻坚", "daily_minutes": 60, "concepts": ["数字电路基础"]})

    # 健康检查与路径接口均准确标识 coarse 节点
    health = client.get("/api/graph/health").json()
    assert health["coarse_count"] >= 2
    assert any(x["name"] == "数字电路基础" for x in health["coarse_concepts"])

    det_before = client.get(f"/api/learn/learning-paths/{c_dig['id']}").json()
    assert det_before["anchor"]["is_coarse"] is True
    assert det_before["has_coarse_nodes"] is True

    # 预览自动切入 decompose 模式，聚焦拆出 3-5 步具体原子知识点链且可安全替换原空占位
    prev = client.post(
        "/api/learn/learning-paths/customize",
        json={"concept_id": c_dig["id"], "topic": "数字电路基础", "preview_only": True},
    ).json()
    assert prev["mode"] == "decompose"
    assert prev["is_coarse_topic"] is True
    assert prev["can_replace_coarse"] is True
    assert 3 <= len(prev["steps"]) <= 6
    assert all(not st["is_coarse"] for st in prev["steps"])
    assert "数字电路基础" not in [st["name"] for st in prev["steps"]]

    # 确认保存：就地替换「数字电路基础」，迁移下游边与目标引用，生成精简原子链
    saved = client.post(
        "/api/learn/learning-paths/customize",
        json={"concept_id": c_dig["id"], "topic": "数字电路基础", "mode": "decompose", "replace_coarse": True, "preview_only": False},
    ).json()
    assert saved["ok"] is True
    assert saved["replaced_coarse_id"] == c_dig["id"]
    assert 3 <= saved["path"]["length"] <= 6
    assert saved["path"]["has_prereqs"] is True
    assert client.get(f"/api/graph/concepts/{c_dig['id']}").status_code == 404
    # 下游「微控制器与外设」已自动接到新原子链末端
    mcu_path = client.get(f"/api/learn/learning-paths/{c_mcu['id']}").json()
    assert mcu_path["length"] >= saved["path"]["length"] + 1

    # 4. 若粗粒度节点已绑定用户笔记，绝不误删，改为通过 part 边挂接原子子概念
    n_keep = client.post(
        "/api/notes/create",
        json={
            "title": "我的离散总笔记",
            "folder": "数学",
            "body": "# 我的离散总笔记\n\n#离散数学基础\n\n我自己整理的笔记不能被删除。\n",
        },
    ).json()
    c_disc = next(c for c in client.get("/api/graph/concepts").json() if c["name"] == "离散数学基础")
    prev_keep = client.post(
        "/api/learn/learning-paths/customize",
        json={"concept_id": c_disc["id"], "topic": "离散数学基础", "mode": "decompose", "preview_only": True},
    ).json()
    assert prev_keep["can_replace_coarse"] is False
    saved_keep = client.post(
        "/api/learn/learning-paths/customize",
        json={"concept_id": c_disc["id"], "topic": "离散数学基础", "mode": "decompose", "replace_coarse": True, "preview_only": False},
    ).json()
    assert saved_keep["replaced_coarse_id"] is None
    assert client.get(f"/api/graph/concepts/{c_disc['id']}").status_code == 200
    assert 3 <= saved_keep["path"]["length"] <= 6

    # 5. 三段层级 Tag（#数学/微积分/泰勒展开）的中间章节前缀不污染首页在学路径入口
    client.post(
        "/api/notes/create",
        json={
            "title": "泰勒展开细化",
            "folder": "数学",
            "body": "# 泰勒展开细化\n\n#数学/微积分/泰勒展开\n",
        },
    )
    tracks = client.get("/api/learn/learning-paths").json()["tracks"]
    track_names = [t["full_name"] for t in tracks]
    assert "泰勒展开" in track_names
    assert "微积分" not in track_names


def test_chat_grounded_concise_paths_and_track_decluttering(client):
    """验证基于具体聊天与在学内容生成精简原子路径，同时清理首页冗余入口、不把未开始目标或整章粗粒度塞进路径栏。"""
    from app.graph import curator, graph as g
    from app.harness import agent, sessions

    # 1. 准备 2 个尚未开始（new 态、无笔记无掌握）的占位目标节点：一旦有真实聊天/在学路径，它们不应挤占首页切换条
    _run(g.upsert_concept("未开始节点甲", "数学", "占位", status="new", source_origin="goal"))
    _run(g.upsert_concept("未开始节点乙", "数学", "占位", status="new", source_origin="goal"))

    # 2. 创建一段真实探讨具体知识点的聊天记录（聚焦卡诺图无关项与冒险消除）
    sess = sessions.create_session(title="卡诺图无关项画圈答疑", mode="tutor", topic="数字电路")
    sessions.add_message(
        sess["id"],
        "user",
        "我在做数字电路题，卡诺图里遇到无关项到底该怎么画圈化简，什么时候还要补冗余圈来消除竞争冒险？",
    )
    sessions.add_message(
        sess["id"],
        "assistant",
        "无关项在能帮你凑出更大 2^k 卡诺圈时当 1 用，否则当 0；当两个相邻圈相切但不重叠时，补一个跨接冗余圈可消除 1 型险象。",
    )

    # 首页路径接口返回近期有实质对话的 recent_sessions 供前端选择
    lp_before = client.get("/api/learn/learning-paths").json()
    assert any(rs["id"] == sess["id"] for rs in (lp_before.get("recent_sessions") or []))

    # 3. 仅传 session_id（topic 留空），后端直接按聊天内容提炼精简原子路径（<= 5 步，精准命中卡诺图与冒险）
    prev = client.post(
        "/api/learn/learning-paths/customize",
        json={"session_id": sess["id"], "topic": "", "preview_only": True},
    ).json()
    assert prev["topic"]
    assert any(gs["id"] == sess["id"] for gs in (prev.get("grounded_sessions") or []))
    step_names = [s["name"] for s in prev["steps"]]
    assert 2 <= len(step_names) <= 5
    assert all(not curator.is_coarse_concept_name(nm) for nm in step_names)
    assert any("卡诺图" in nm or "竞争与冒险" in nm for nm in step_names)

    # 4. 确认保存：回写 session.meta.last_active_concept_id，且仅末端节点置为 learning，避免上游步骤把路径栏刷满
    saved = client.post(
        "/api/learn/learning-paths/customize",
        json={"session_id": sess["id"], "topic": "", "preview_only": False, "approved_steps": prev["steps"]},
    ).json()
    assert saved["ok"] is True
    anchor_id = saved["anchor_id"]
    sess_after = sessions.get_session(sess["id"])
    assert (sess_after.get("meta") or {}).get("last_active_concept_id") == anchor_id

    # 5. 检查首页切换条去噪：
    #    - 真实对话锚点排在前面并带 source_tag="chat" 与 session_id；
    #    - 上游已在路径里的普通前置步骤不会重复列成独立 tab；
    #    - 未开始（new 态）占位目标不再挤满路径栏。
    lp_after = client.get("/api/learn/learning-paths").json()
    tracks = lp_after["tracks"]
    track_ids = [t["id"] for t in tracks]
    track_names = [t["full_name"] for t in tracks]
    assert anchor_id in track_ids
    anchor_tr = next(t for t in tracks if t["id"] == anchor_id)
    assert anchor_tr["source_tag"] == "chat"
    assert anchor_tr["session_id"] == sess["id"]
    assert "未开始节点甲" not in track_names
    assert "未开始节点乙" not in track_names
    upstream_ids = [n["id"] for n in (saved["path"].get("nodes") or []) if n["id"] != anchor_id]
    for uid in upstream_ids:
        assert uid not in track_ids

    # 6. 验证聊天同步护栏：即使会话标题或 ```prereq 块吐出宽泛章节名（如「数字电路基础」），也不自动污染图谱
    coarse_sess = sessions.create_session(title="数字电路基础", mode="tutor", topic="数字电路基础")
    sessions.add_message(coarse_sess["id"], "user", "请问数字电路基础到底该先看哪一块内容？")
    sessions.add_message(coarse_sess["id"], "user", "我想从头了解一下整体的框架结构。")
    _run(
        agent._sync_chat_to_daily_and_graph(
            session_id=coarse_sess["id"],
            query="我想从头了解一下整体的框架结构。",
            answer=(
                "先从具体小知识点入手。\n\n```prereq\n"
                '{"missing": "数字电路基础", "prereqs": ["数字电路基础"], "current_topic": "离散数学基础", "reason": "占位测试"}\n'
                "```\n"
            ),
            seed_ids=[],
            tool_concepts=[],
        )
    )
    assert g.find_concept("数字电路基础") is None
    assert g.find_concept("离散数学基础") is None


def test_merged_tracks_same_subject_upstream_collapse_and_chat_auto_sync(client):
    """验证可合并路径自动归并（不再满屏零散小 Tab）、零假连边，且保留并强化基于聊天内容的自动同步与 AI 更新能力。"""
    from app.graph import graph as g
    from app.harness import agent, sessions

    # 1. 构造同一学科「数字逻辑电路」下的两条链 + 高掌握上游节点：
    #    链1：德摩根定律(0.65) -> 卡诺图画圈化简法则(0.35) -> 组合逻辑竞争与冒险消除(0.20)
    #    链2（同科独立分支）：D触发器特性方程(0.50) -> 建立时间与保持时间约束(0.25)
    c1 = _run(g.upsert_concept("德摩根定律", "数字逻辑电路", "逻辑化简基础", status="learning", source_origin="tag"))
    c2 = _run(g.upsert_concept("卡诺图画圈化简法则", "数字逻辑电路", "卡诺图画圈", status="learning", source_origin="chat"))
    c3 = _run(g.upsert_concept("组合逻辑竞争与冒险消除", "数字逻辑电路", "冗余圈消冒险", status="learning", source_origin="chat"))
    c4 = _run(g.upsert_concept("D触发器特性方程", "数字逻辑电路", "边沿触发", status="learning", source_origin="tag"))
    c5 = _run(g.upsert_concept("建立时间与保持时间约束", "数字逻辑电路", "时序约束", status="learning", source_origin="chat"))
    g.record_concept_event(c1["id"], "user_manual_mastery", {"mastery": 0.65, "status": "learning", "source": "ui_manual"})
    g.record_concept_event(c2["id"], "user_manual_mastery", {"mastery": 0.35, "status": "learning", "source": "ui_manual"})
    g.record_concept_event(c3["id"], "user_manual_mastery", {"mastery": 0.20, "status": "learning", "source": "ui_manual"})
    g.record_concept_event(c4["id"], "user_manual_mastery", {"mastery": 0.50, "status": "learning", "source": "ui_manual"})
    g.record_concept_event(c5["id"], "user_manual_mastery", {"mastery": 0.25, "status": "learning", "source": "ui_manual"})
    g.add_link(c1["id"], c2["id"], "prereq", "化简前置", confirmed=True)
    g.add_link(c2["id"], c3["id"], "prereq", "冒险前置", confirmed=True)
    g.add_link(c4["id"], c5["id"], "prereq", "时序前置", confirmed=True)

    # 另一个完全不同的学科「微积分」，应保持为独立一条轨道
    c_calc = _run(g.upsert_concept("泰勒展开余项估计", "微积分", "拉格朗日余项", status="learning", source_origin="tag"))
    g.record_concept_event(c_calc["id"], "user_manual_mastery", {"mastery": 0.40, "status": "learning", "source": "ui_manual"})

    # 2. 获取首页路径：5 个数字逻辑节点应全部合并为 1 条「数字逻辑电路」轨道，加上「微积分」共仅 2 条轨道（绝非 6 个碎 Tab）
    lp = client.get("/api/learn/learning-paths").json()
    tracks = lp["tracks"]
    assert len(tracks) == 2
    dig_tr = next(t for t in tracks if t["subject"] == "数字逻辑电路")
    assert dig_tr["label"] == "数字逻辑电路"
    assert dig_tr["merged_count"] >= 2
    assert dig_tr["path_length"] == 5

    # 拉取合并后的完整路径详情：5 个节点同屏展示，但边严格只有 3 条真实 prereq 边（链1与链2间零假箭头）
    inc_q = ",".join(dig_tr["merged_ids"])
    dig_detail = client.get(f"/api/learn/learning-paths/{dig_tr['id']}?include={inc_q}").json()
    assert dig_detail["length"] == 5
    assert len(dig_detail["edges"]) == 3
    edge_pairs = {(e["src"], e["dst"]) for e in dig_detail["edges"]}
    assert edge_pairs == {(c1["id"], c2["id"]), (c2["id"], c3["id"]), (c4["id"], c5["id"])}

    # 3. 保留并强化“按聊天内容自动更新”：即使在泛化标题「新对话」里自然提到已有原子概念，也能零 LLM 自动同步会话锚点与活动
    chat_sess = sessions.create_session(title="新对话", mode="tutor", topic="")
    sessions.add_message(chat_sess["id"], "user", "请问建立时间与保持时间约束如果违例了，为什么降频解决不了保持时间问题？")
    sessions.add_message(chat_sess["id"], "user", "能结合D触发器采样窗口再举个时钟偏斜的例子吗？")
    _run(
        agent._sync_chat_to_daily_and_graph(
            session_id=chat_sess["id"],
            query="请问建立时间与保持时间约束如果违例了，为什么降频解决不了保持时间问题？",
            answer="保持时间约束发生在同一个时钟沿，时钟周期 T 互相抵消，因此降频无效，需增加组合路径最小延时或减小正向偏斜。",
            seed_ids=[],
            tool_concepts=[],
        )
    )
    sess_after = sessions.get_session(chat_sess["id"])
    assert (sess_after.get("meta") or {}).get("last_active_concept_id") == c5["id"]

    # 4. AI 梳理短板（kind='gaps'）也保持结合近期聊天内容自动更新，返回 grounded_sessions 且零粗粒度节点
    gap_res = client.post("/api/learn/ai-arrange", json={"kind": "gaps", "focus": "数字逻辑电路"}).json()
    assert gap_res["kind"] == "gaps"
    assert any(gs["id"] == chat_sess["id"] for gs in (gap_res.get("grounded_sessions") or []))
    assert 1 <= len(gap_res.get("concepts") or []) <= 6
