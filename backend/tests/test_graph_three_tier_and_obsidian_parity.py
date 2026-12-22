"""Ticket 27 垂直切片 TDD：三级真实拓扑导出（学科 → 分支 Tag → 具体笔记）、无 Tag 笔记、
未创建双链虚线占位节点、中间分支 tag_group 结构活跃性与私密目录硬隔离校验。"""
from __future__ import annotations


def test_three_tier_tag_hierarchy_note_nodes_and_unresolved_wikilinks(client):
    """三段层级标签保留中间分支活跃性，多篇笔记与无 Tag 笔记完整导出至 note_nodes，未创建双链进入 unresolved_links。"""
    n1 = client.post(
        "/api/notes/create",
        json={
            "title": "泰勒展开推导",
            "folder": "数学",
            "body": "# 泰勒展开推导\n\n参考 [[余项错题本]] 与 [[欧拉公式占位]] 以及 ![[demo.png]]。\n",
            "frontmatter": {"tags": ["数学/微积分/泰勒展开"]},
        },
    )
    assert n1.status_code == 200
    p1 = n1.json()["path"]

    n2 = client.post(
        "/api/notes/create",
        json={
            "title": "余项错题本",
            "folder": "数学",
            "body": "# 余项错题本\n\n联动 [[泰勒展开推导]] 与 [[欧拉公式占位]]。\n",
            "frontmatter": {"tags": ["数学/微积分/泰勒展开", "数学/级数收敛"]},
        },
    )
    assert n2.status_code == 200
    p2 = n2.json()["path"]

    # 未打任何知识 Tag 的笔记：不污染 concepts 表，但会完整投影到 note_nodes 并按目录归属学科
    n3 = client.post(
        "/api/notes/create",
        json={
            "title": "STM32时钟树速记",
            "folder": "嵌入式",
            "body": "# STM32时钟树速记\n\n回顾 [[泰勒展开推导]] 的频域类比。\n",
        },
    )
    assert n3.status_code == 200
    p3 = n3.json()["path"]

    g_data = client.get("/api/graph", params={"auto_sync": 1}).json()
    nodes = g_data["nodes"]
    links = g_data["links"]
    note_nodes = g_data["note_nodes"]
    note_links = g_data["note_links"]
    unresolved = g_data["unresolved_links"]

    # 1. 中间分支 Tag（微积分）虽本身为 new，但因下方挂有活跃概念泰勒展开，必须标记 is_tag_branch & has_active_descendant
    branch = next((n for n in nodes if n["name"] == "微积分"), None)
    leaf = next((n for n in nodes if n["name"] == "泰勒展开"), None)
    series = next((n for n in nodes if n["name"] == "级数收敛"), None)
    assert branch is not None and leaf is not None and series is not None
    assert branch["is_tag_branch"] is True
    assert branch["has_active_descendant"] is True
    assert any(l["type"] == "part" and l["src"] == leaf["id"] and l["dst"] == branch["id"] for l in links)

    # 2. 无 Tag 笔记未污染 concepts，但在 note_nodes 中完整可见且自动归并到规范学科“嵌入式系统”
    assert all(n["name"] != "STM32时钟树速记" for n in nodes)
    nn_by_path = {nt["path"]: nt for nt in note_nodes}
    assert set(nn_by_path.keys()) >= {p1, p2, p3}
    assert nn_by_path[p1]["subject"] == "数学"
    assert leaf["id"] in nn_by_path[p1]["concept_ids"]
    assert nn_by_path[p1]["has_knowledge_tags"] is True
    assert set(nn_by_path[p2]["concept_ids"]) >= {leaf["id"], series["id"]}
    assert nn_by_path[p3]["subject"] == "嵌入式系统"
    assert nn_by_path[p3]["has_knowledge_tags"] is False
    assert nn_by_path[p3]["concept_ids"] == []

    # 3. 笔记间 [[双链]] 与未创建双链虚线节点正确导出，图片嵌入被过滤
    id1, id2, id3 = nn_by_path[p1]["id"], nn_by_path[p2]["id"], nn_by_path[p3]["id"]
    assert any(e["src"] == id1 and e["dst"] == id2 and e["unresolved"] is False for e in note_links)
    assert any(e["src"] == id3 and e["dst"] == id1 and e["unresolved"] is False for e in note_links)

    ghost = next((u for u in unresolved if u["name"] == "欧拉公式占位"), None)
    assert ghost is not None
    assert ghost["ref_count"] == 2
    assert set(ghost["referenced_by"]) == {id1, id2}
    assert all("demo.png" not in u["name"] for u in unresolved)
    assert any(e["src"] == id1 and e["dst"] == ghost["id"] and e["unresolved"] is True for e in note_links)

    # 4. /api/graph/for-note 补充 in_notes / out_notes
    sub = client.get("/api/graph/for-note", params={"path": p1}).json()
    assert any(x["path"] == p2 for x in sub["in_notes"])
    assert any(x["path"] == p3 for x in sub["in_notes"])
    assert any(x["path"] == p2 and x["exists"] is True for x in sub["out_notes"])
    assert any(x["target"] == "欧拉公式占位" and x["exists"] is False for x in sub["out_notes"])


def test_three_tier_export_hard_isolates_private_archived_and_memory_notes(client):
    """_private、_memories 与归档笔记及其双链/未解析引用在 note_nodes / note_links / unresolved_links 中一律硬隔离。"""
    priv = client.post(
        "/api/notes/create",
        json={
            "title": "绝密方案A",
            "folder": "_private",
            "body": "# 绝密方案A\n\n[[绝密未建目标]]\n",
            "frontmatter": {"tags": ["机密/绝密方案A"]},
        },
    )
    assert priv.status_code == 200
    priv_path = priv.json()["path"]

    arch = client.post(
        "/api/notes/create",
        json={
            "title": "旧归档笔记",
            "folder": "数学",
            "body": "# 旧归档笔记\n\n[[归档占位]]\n",
            "frontmatter": {"archived": True, "tags": ["数学/旧归档"]},
        },
    )
    assert arch.status_code == 200
    arch_path = arch.json()["path"]

    pub = client.post(
        "/api/notes/create",
        json={
            "title": "公开笔记",
            "folder": "数学",
            "body": "# 公开笔记\n\n误引用 [[_private/绝密方案A]] 与 [[绝密方案A]] 与 [[正常待建笔记]]。\n",
            "frontmatter": {"tags": ["数学/微积分"]},
        },
    )
    assert pub.status_code == 200
    pub_path = pub.json()["path"]

    g_data = client.get("/api/graph", params={"auto_sync": 1}).json()
    assert all(n["path"] != priv_path and n["path"] != arch_path for n in g_data["note_nodes"])
    assert any(n["path"] == pub_path for n in g_data["note_nodes"])

    # 绝密目标与 _private 路径绝不出现在 unresolved_links 或 note_links 中
    ghost_names = {u["name"] for u in g_data["unresolved_links"]}
    assert "正常待建笔记" in ghost_names
    assert "绝密方案A" not in ghost_names
    assert "绝密未建目标" not in ghost_names
    assert "归档占位" not in ghost_names
    assert all("_private" not in str(e.get("target") or "") for e in g_data["note_links"])

    # /api/graph/for-note 也绝不泄露 _private 出链
    sub_pub = client.get("/api/graph/for-note", params={"path": pub_path}).json()
    assert all("_private" not in str(x.get("target") or "") for x in sub_pub["out_notes"])
    assert all(x.get("path") != priv_path for x in sub_pub["out_notes"])


def test_frontend_graph_topology_projection_query_groups_and_local_hops():
    """验证前端 graph_topology.js 智能三级阈值（<=120 全三级 / >120 到分支）、组合查询语法、矿物色组与方向局部邻域。"""
    import json
    import pathlib
    import subprocess

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    script = r"""
import {
  buildGraphProjection,
  parseGraphQuery,
  matchesGraphQuery,
  evaluateGroupColor,
  computeLocalNeighborhood,
  AUTO_FULL_NOTE_LIMIT,
} from './frontend/js/graph_topology.js';

const raw = {
  nodes: [
    { id: 'c_br', name: '微积分', subject: '数学', kind: 'concept', status: 'new', mastery: 0, source_origin: 'tag_group', is_tag_branch: true, has_active_descendant: true },
    { id: 'c_tl', name: '泰勒展开', subject: '数学', kind: 'concept', status: 'learning', mastery: 0.55, note_path: '数学/泰勒展开推导.md', note_count: 1, linked_notes: [{ path: '数学/泰勒展开推导.md', title: '泰勒展开推导', mtime: 100 }] },
    { id: 'c_plan', name: '未学规划概念', subject: '数学', kind: 'concept', status: 'new', mastery: 0, note_count: 0, has_active_descendant: false },
  ],
  links: [
    { id: 'l_part', src: 'c_tl', dst: 'c_br', type: 'part', confirmed: true },
  ],
  note_nodes: [
    { id: 'note_1', path: '数学/泰勒展开推导.md', title: '泰勒展开推导', folder: '数学', subject: '数学', status: 'learning', mastery: 0.55, mtime: 100, tags: ['数学/微积分/泰勒展开'], concept_ids: ['c_tl'], has_knowledge_tags: true },
    { id: 'note_2', path: '嵌入式/DMA速记.md', title: 'DMA速记', folder: '嵌入式', subject: '嵌入式', status: 'learning', mastery: 0.3, mtime: 200, tags: [], concept_ids: [], has_knowledge_tags: false },
  ],
  note_links: [
    { id: 'nl_1', src: 'note_1', dst: 'note_2', target: 'DMA速记', unresolved: false },
    { id: 'nl_g', src: 'note_1', dst: 'ghost_1', target: '欧拉公式', unresolved: true },
  ],
  unresolved_links: [
    { id: 'ghost_1', name: '欧拉公式', target: '欧拉公式', subject: '数学', ref_count: 1, referenced_by: ['note_1'], mtime: 100 },
  ],
};

// 1. 智能三级（<=120 篇展开全三级，默认包含无 Tag 笔记，隐藏未学规划但保留活跃中间分支）
const pAuto = buildGraphProjection(raw, { tierMode: 'auto' });
const nodeIds = pAuto.nodes.map((n) => n.id);
if (pAuto.effectiveTier !== 'full') throw new Error('expected full tier for <=120 notes');
if (!nodeIds.includes('subj_数学') || !nodeIds.includes('subj_嵌入式系统')) throw new Error('missing L1 subject hubs');
if (!nodeIds.includes('c_br')) throw new Error('active tag_group branch must stay visible');
if (nodeIds.includes('c_plan')) throw new Error('unlearned concept should stay hidden by default');
if (!nodeIds.includes('note_1') || !nodeIds.includes('note_2')) throw new Error('expected tagged and untagged note leaves');
if (!nodeIds.includes('ghost_1')) throw new Error('expected unresolved ghost node');

// 2. 大库（>120 篇）智能模式自动收拢到分支层，按节点展开才出现该分支笔记
const bigRaw = {
  ...raw,
  note_nodes: Array.from({ length: AUTO_FULL_NOTE_LIMIT + 5 }, (_, i) => ({
    id: `note_b_${i}`,
    path: `数学/笔记_${i}.md`,
    title: `笔记_${i}`,
    folder: '数学',
    subject: '数学',
    status: 'learning',
    mastery: 0.3,
    mtime: 100 + i,
    tags: ['数学/微积分/泰勒展开'],
    concept_ids: ['c_tl'],
    has_knowledge_tags: true,
  })),
};
const pBig = buildGraphProjection(bigRaw, { tierMode: 'auto' });
if (pBig.effectiveTier !== 'branch') throw new Error('expected auto tier to collapse to branch for >120 notes');
if (pBig.nodes.some((n) => n.kind === 'note_leaf')) throw new Error('branch tier should hide note leaves until expanded');
const pBigExp = buildGraphProjection(bigRaw, { tierMode: 'auto', expandedTagIds: new Set(['c_tl']) });
if (!pBigExp.nodes.some((n) => n.id === 'note_b_0')) throw new Error('expandedTagIds should reveal child notes');

// 3. Obsidian 纯笔记模式与关闭无 Tag 笔记开关
const pNotes = buildGraphProjection(raw, { tierMode: 'notes', showUntaggedNotes: false });
if (pNotes.nodes.some((n) => n.id === 'note_2')) throw new Error('untagged note should hide when showUntaggedNotes=false');
if (!pNotes.nodes.some((n) => n.id === 'note_1')) throw new Error('tagged note should remain in notes mode');

// 4. 组合查询语法 + 自定义矿物色组 + 局部方向 3 跳邻域
const q = parseGraphQuery('tag:#微积分 -path:嵌入式');
const n1 = pAuto.nodes.find((n) => n.id === 'note_1');
const n2 = pAuto.nodes.find((n) => n.id === 'note_2');
if (!matchesGraphQuery(n1, q) || matchesGraphQuery(n2, q)) throw new Error('query matching mismatch');
const gCol = evaluateGroupColor(n2, [{ query: 'subject:嵌入式', colorKey: 'cyan' }], false);
if (gCol !== '#186980') throw new Error('unexpected mineral group color: ' + gCol);
const out3 = computeLocalNeighborhood('subj_数学', pAuto.links, 3, 'out');
if (!out3.has('c_br') || !out3.has('c_tl') || !out3.has('note_1')) throw new Error('out-direction 3-hop failed: ' + [...out3]);
const in1 = computeLocalNeighborhood('note_1', pAuto.links, 1, 'in');
if (!in1.has('c_tl') || in1.has('ghost_1')) throw new Error('in-direction 1-hop failed: ' + [...in1]);

console.log(JSON.stringify({ ok: true, count: pAuto.nodes.length }));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, f"node failed: {proc.stderr}\n{proc.stdout}"
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["ok"] is True

