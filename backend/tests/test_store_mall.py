"""测试知络「资料广场」目录索引、种子资源包导入、去重、许可证、纯净移除、跨包挑题与合规守卫。"""
from __future__ import annotations

import json

from app.harness import protocol, tools
from app.store import catalog_store


def test_store_catalog_lists_seed_packs_and_all_stages_without_hiding(client):
    # 先设定个性化画像为大学+嵌入式，确认个性化只排序不隐藏其他学段/学科
    client.put(
        "/api/system/preferences",
        json={"profile": {"stage": "大学", "major": "嵌入式系统", "learning_tracks": ["数字电路"]}},
    )
    res = client.get("/api/store/catalog")
    assert res.status_code == 200
    data = res.json()

    assert data["seed_available"] is True
    assert data["stats"]["seed_questions"] == 451
    assert data["total_catalog"] >= 35
    items = data["items"]
    by_id = {it["id"]: it for it in items}

    # 11 个种子包均已发现
    for expected_seed in (
        "digital-logic-zh",
        "digital-classic-kuphaldt",
        "competition-joi-preliminary",
        "exercism-classic",
        "embedded-selfcheck-en",
        "embedded-zh-authored",
        "ds-algo-zh-authored",
        "notes-digital-logic-zh-lectern",
        "notes-embedded-en-les",
        "notes-wikibooks-en",
        "worksheets-kuphaldt-digital-pdf",
    ):
        assert expected_seed in by_id, f"missing seed pack {expected_seed}"

    # 每条资源都具备合规元数据字段
    for it in items:
        assert it.get("title")
        assert it.get("license"), f"{it['id']} missing license"
        assert it.get("origin") in ("imported", "authored", "link-only"), f"{it['id']} bad origin"
        assert isinstance(it.get("stages"), list) and len(it["stages"]) >= 1
        assert isinstance(it.get("subjects"), list) and len(it["subjects"]) >= 1

    # 个性化推荐只做加权置顶，绝不隐藏高中物理/语文等其他学段学科
    assert any(it.get("recommended") for it in items)
    assert any("高中" in it.get("stages", []) and "物理" in it.get("subjects", []) for it in items)
    assert any("语文" in it.get("subjects", []) for it in items)
    assert any(it.get("origin") == "link-only" for it in items)

    # 验证多维筛选：经典题型 / 竞赛题 / 学段+学科
    r_classic = client.get("/api/store/catalog?qtype=classic").json()
    classic_ids = {it["id"] for it in r_classic["items"]}
    assert "digital-classic-kuphaldt" in classic_ids
    assert "exercism-classic" in classic_ids

    r_comp = client.get("/api/store/catalog?qtype=competition").json()
    comp_ids = {it["id"] for it in r_comp["items"]}
    assert "competition-joi-preliminary" in comp_ids

    r_hs = client.get("/api/store/catalog?stage=高中&subject=物理").json()
    assert len(r_hs["items"]) >= 1


def test_store_pack_detail_license_and_samples(client):
    r = client.get("/api/store/packs/digital-classic-kuphaldt")
    assert r.status_code == 200
    d = r.json()
    assert "CC BY 1.0" in d["license"]
    assert d["license_text"] and "CREATIVE COMMONS" in d["license_text"].upper()
    assert len(d["sample_questions"]) >= 1

    # 静态资产读取与目录穿越防护
    pack_dir = catalog_store._seed_packs_root() / "quiz" / "digital-classic-kuphaldt" / "figures"
    pngs = sorted(pack_dir.glob("*.png"))
    assert pngs, "expected kuphaldt figures"
    asset_ok = client.get(f"/api/store/assets/digital-classic-kuphaldt/figures/{pngs[0].name}")
    assert asset_ok.status_code == 200
    assert asset_ok.headers["content-type"].startswith("image/")

    asset_bad = client.get("/api/store/assets/digital-classic-kuphaldt/../../MANIFEST.json")
    assert asset_bad.status_code in (400, 404)


def test_store_install_dedupe_and_clean_remove_preserves_user_data(client):
    # 用户先手动建一个自己的题库
    user_set = client.post("/api/learn/sets", json={"name": "我的私有题集"}).json()
    client.post(
        "/api/learn/questions/import",
        json={
            "set_id": user_set["id"],
            "fmt": "json",
            "text": json.dumps([{"stem": "用户私有题：1+1=?", "qtype": "numeric", "answer": "2"}]),
        },
    )

    # 一键下载导入 digital-logic-zh（80题）
    r1 = client.post("/api/store/packs/digital-logic-zh/install")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["imported"] == 80
    assert d1["skipped"] == 0
    assert d1["target_type"] == "question_set"
    set_id = d1["target_id"]

    # 重复导入必须去重（0新增，80跳过）
    r2 = client.post("/api/store/packs/digital-logic-zh/install")
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["imported"] == 0
    assert d2["skipped"] == 80

    # 用户往该导入题集里追加 1 道自己的题目
    client.post(
        "/api/learn/questions/import",
        json={
            "set_id": set_id,
            "fmt": "json",
            "text": json.dumps([{"stem": "用户补充数电笔记题：异或门全 1 输出为？", "qtype": "numeric", "answer": "0"}]),
        },
    )

    # 移除资源包：只删该包的 80 道题，保留用户追加的那 1 题及用户私有题集
    rem = client.delete("/api/store/packs/digital-logic-zh/install")
    assert rem.status_code == 200
    rem_data = rem.json()
    assert rem_data["removed_items"] == 80
    assert rem_data["removed_container"] is False

    # 检查剩余题目：用户追加的 1 题仍在，用户私有题集完好
    set_after = client.get(f"/api/learn/sets/{set_id}").json()
    assert len(set_after["questions"]) == 1
    assert "用户补充数电笔记题" in set_after["questions"][0]["stem"]

    user_set_after = client.get(f"/api/learn/sets/{user_set['id']}").json()
    assert len(user_set_after["questions"]) == 1


def test_store_install_programming_and_large_joi_pack(client):
    # Exercism 经典编程题包（含 canonical-data 测试用例解析）
    ex = client.post("/api/store/packs/exercism-classic/install")
    assert ex.status_code == 200
    ex_d = ex.json()
    assert ex_d["imported"] == 34
    ex_set = client.get(f"/api/learn/sets/{ex_d['target_id']}").json()
    assert len(ex_set["questions"]) == 34
    assert all(q["qtype"] == "programming" for q in ex_set["questions"])
    assert any("参考标准测试用例" in (q.get("explanation") or "") for q in ex_set["questions"])

    # JOI 竞赛题包（约 2.002MB，验证放宽上限后可完整导入全部 101 题并保留图片路径）
    joi = client.post("/api/store/packs/competition-joi-preliminary/install")
    assert joi.status_code == 200
    joi_d = joi.json()
    assert joi_d["imported"] == 101
    joi_set = client.get(f"/api/learn/sets/{joi_d['target_id']}").json()
    assert len(joi_set["questions"]) == 101
    assert any("/api/store/assets/competition-joi-preliminary/" in (q.get("stem") or "") for q in joi_set["questions"])


def test_store_install_wiki_notes_and_pdf_worksheets_to_kb(client):
    # .wiki 转 Markdown 导入知识库 + 去重
    w1 = client.post("/api/store/packs/notes-wikibooks-en/install")
    assert w1.status_code == 200
    wd1 = w1.json()
    assert wd1["target_type"] == "kb"
    assert wd1["imported"] == 5
    assert wd1["failed"] == 0

    w2 = client.post("/api/store/packs/notes-wikibooks-en/install")
    assert w2.status_code == 200
    assert w2.json()["imported"] == 0
    assert w2.json()["skipped"] == 5

    # PDF 练习册解析导入知识库 + 纯净移除
    p1 = client.post("/api/store/packs/worksheets-kuphaldt-digital-pdf/install")
    assert p1.status_code == 200
    pd1 = p1.json()
    assert pd1["target_type"] == "kb"
    assert pd1["imported"] == 5
    assert pd1["failed"] == 0

    prem = client.delete("/api/store/packs/worksheets-kuphaldt-digital-pdf/install")
    assert prem.status_code == 200
    assert prem.json()["removed_items"] == pd1["imported"]
    assert prem.json()["removed_container"] is True


def test_store_link_only_blocked_from_caching(client):
    r = client.post("/api/store/packs/link-luogu/install")
    assert r.status_code == 400
    assert "ERR_STORE_EXTERNAL_LINK_ONLY" in r.json().get("detail", "")


def test_store_cross_pack_select_user_import_and_remote_indexes(client):
    # 跨包按需挑题：先预览再合成入库
    prev = client.post(
        "/api/store/select",
        json={"subject": "数字电路", "qtype": "classic", "limit": 8, "seed": 42, "preview": True},
    )
    assert prev.status_code == 200
    prev_d = prev.json()
    assert prev_d["matched_total"] >= 8
    assert prev_d["selected_count"] == 8
    assert len(prev_d["samples"]) >= 1

    imp = client.post(
        "/api/store/select",
        json={"subject": "数字电路", "qtype": "classic", "limit": 8, "seed": 42, "set_name": "数电经典抽测", "preview": False},
    )
    assert imp.status_code == 200
    assert imp.json()["imported"] == 8
    assert imp.json()["set_name"] == "数电经典抽测"

    # 用户自有题库导入（JSON + 去重统计）
    payload_json = json.dumps(
        [
            {"stem": "欧姆定律中电压 U、电流 I、电阻 R 的关系是？", "qtype": "short", "answer": "U = I * R"},
            {"stem": "串联电路中各处电流是否相等？", "qtype": "judge", "answer": "是"},
        ],
        ensure_ascii=False,
    )
    u1 = client.post("/api/store/import/questions", json={"set_name": "物理自建题库", "fmt": "json", "text": payload_json})
    assert u1.status_code == 200
    assert u1.json()["imported"] == 2
    assert u1.json()["skipped"] == 0

    u2 = client.post("/api/store/import/questions", json={"set_name": "物理自建题库", "fmt": "json", "text": payload_json})
    assert u2.status_code == 200
    assert u2.json()["imported"] == 0
    assert u2.json()["skipped"] == 2

    # 用户自有资料上传进知识库（带去重）
    md_bytes = "# 测试讲义\n\n这是一份本地测试 Markdown 资料。\n".encode("utf-8")
    d1 = client.post(
        "/api/store/import/documents",
        data={"kb_name": "自建学习资料"},
        files={"files": ("my_notes.md", md_bytes, "text/markdown")},
    )
    assert d1.status_code == 200
    assert d1.json()["imported"] == 1
    assert d1.json()["skipped"] == 0

    d2 = client.post(
        "/api/store/import/documents",
        data={"kb_name": "自建学习资料"},
        files={"files": ("my_notes.md", md_bytes, "text/markdown")},
    )
    assert d2.status_code == 200
    assert d2.json()["imported"] == 0
    assert d2.json()["skipped"] == 1

    # 远程目录配置保存与读取
    ri = client.put(
        "/api/store/remote-indexes",
        json={"indexes": [{"url": "https://example.org/kw-packs/MANIFEST.json", "enabled": True}]},
    )
    assert ri.status_code == 200
    assert len(ri.json()["indexes"]) == 1
    ri_get = client.get("/api/store/remote-indexes").json()
    assert ri_get["indexes"][0]["url"] == "https://example.org/kw-packs/MANIFEST.json"


def test_store_harness_search_tool_and_core_surface():
    import asyncio

    # hybrid_bc 核心工具面仍严格保持 10 (< 12)，search_store_packs 作为冷门只读工具按需调用
    specs = protocol.build_protocol_tool_specs("hybrid_bc", mode="tutor")
    assert len(specs) == 10
    assert len(specs) < 12
    assert "search_store_packs" not in {s.name for s in specs}

    # 从工具注册表调用只读检索工具验证可用性
    t = tools._TOOLS.get("search_store_packs")
    assert t is not None
    raw = asyncio.run(t.handler({"subject": "数字电路", "qtype": "classic"}, tools.ToolContext()))
    assert "Kuphaldt" in raw or "数字" in raw


# =====================================================================
# B1–B8 缺陷回归测试（2026-12-09）
# =====================================================================


def test_b1_digital_logic_zh_imports_all_13_svg_figures_and_q74_accessible(client):
    res = client.post("/api/store/packs/digital-logic-zh/install")
    assert res.status_code == 200
    d = res.json()
    assert d["imported"] == 80

    qset = client.get(f"/api/learn/sets/{d['target_id']}").json()
    qs = qset["questions"]
    assert len(qs) == 80

    with_asset = [q for q in qs if "/api/store/assets/digital-logic-zh/figures/" in (q.get("stem") or "")]
    assert len(with_asset) == 13, f"expected 13 questions with SVG figure embedded, got {len(with_asset)}"

    # 第 74 题必须包含 figures/q74.svg 且静态端点返回 200 SVG
    q74 = next((q for q in qs if "q74.svg" in (q.get("stem") or "")), None)
    assert q74 is not None
    assert "![题目附图](/api/store/assets/digital-logic-zh/figures/q74.svg)" in q74["stem"]

    svg_resp = client.get("/api/store/assets/digital-logic-zh/figures/q74.svg")
    assert svg_resp.status_code == 200
    assert "svg" in (svg_resp.headers.get("content-type") or "").lower() or b"<svg" in svg_resp.content


def test_b2_open_quiz_commons_short_keys_and_friendly_remote_error(client, monkeypatch):
    # 1) 验证新格式 {data: [{q, o, a, e}]} 解析（包括 a=0 边界）
    parsed = catalog_store._parse_open_quiz_commons(
        {
            "data": [
                {"q": "What is len([1,2])?", "o": ["2", "1", "3", "0"], "a": 0, "e": "List has 2 items."},
                {"q": "Is tuple mutable?", "o": ["Yes", "No"], "a": 1, "e": "Tuples are immutable."},
            ]
        },
        "Open Quiz Commons",
        "https://example.org",
    )
    assert len(parsed) == 2
    assert parsed[0]["answer"] == "A"
    assert parsed[0]["explanation"] == "List has 2 items."
    assert parsed[1]["answer"] == "B"

    # 2) 验证上游 404/网络故障时返回清晰中文原因与精准状态码（424/503，不再笼统 502）
    import httpx

    class _FakeResp:
        status_code = 404

        def raise_for_status(self):
            req = httpx.Request("GET", "https://example.org/404.json")
            raise httpx.HTTPStatusError("404", request=req, response=httpx.Response(404, request=req))

    class _FakeAsyncClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, **kw):
            return _FakeResp()

    monkeypatch.setattr(catalog_store.httpx, "AsyncClient", _FakeAsyncClient)
    fail_resp = client.post("/api/store/packs/remote-open-quiz-commons-python/install")
    assert fail_resp.status_code == 424
    detail = fail_resp.json().get("detail", "")
    assert "HTTP 404" in detail
    assert "ERR_STORE_REMOTE_FETCH_FAILED" in detail


def test_b3_builtin_question_bank_merges_same_name_set_without_duplicate(client):
    # 先通过学习页官方接口安装「数字逻辑与嵌入式基础题库」（或用户先建同名题集）
    r_learn = client.post("/api/learn/question-banks/install", json={"bank_id": "digital_embedded"})
    assert r_learn.status_code == 200
    sets_before = client.get("/api/learn/sets").json()
    same_before = [s for s in sets_before if s["name"] == "数字逻辑与嵌入式基础题库"]
    assert len(same_before) == 1
    orig_id = same_before[0]["id"]

    # 再从资料广场安装 builtin-bank-digital_embedded：必须复用同一题集且零重复建库
    r_store = client.post("/api/store/packs/builtin-bank-digital_embedded/install")
    assert r_store.status_code == 200
    d_store = r_store.json()
    assert d_store["target_id"] == orig_id
    assert d_store["imported"] == 0
    assert d_store["skipped"] == 7

    sets_after = client.get("/api/learn/sets").json()
    same_after = [s for s in sets_after if s["name"] == "数字逻辑与嵌入式基础题库"]
    assert len(same_after) == 1

    # 卸载资料广场包：因为容器是用户/学习页既有，绝不能删掉原题集！
    rem = client.delete("/api/store/packs/builtin-bank-digital_embedded/install")
    assert rem.status_code == 200
    assert rem.json()["removed_container"] is False
    assert client.get(f"/api/learn/sets/{orig_id}").status_code == 200


def test_b4_uninstall_builtin_kb_never_deletes_preexisting_user_kb(client):
    # 用户先自建一个同名知识库「数字电路与嵌入式开发知识库」并放进自己的笔记（甚至是空库）
    user_kb = client.post("/api/kb", json={"name": "数字电路与嵌入式开发知识库", "description": "用户私有库"}).json()
    user_kb_id = user_kb["id"]
    client.post(f"/api/kb/{user_kb_id}/documents", json={"title": "我的实验报告", "text": "STM32 实验板焊接记录。"})

    # 资料广场安装 builtin-kb-kb_embedded（复用同名知识库并导入 3 篇内置讲义）
    inst = client.post("/api/store/packs/builtin-kb-kb_embedded/install")
    assert inst.status_code == 200
    inst_d = inst.json()
    assert inst_d["target_id"] == user_kb_id
    assert inst_d["imported"] == 3

    # 卸载该内置知识库包：仅删除该包导入的 3 篇，绝不删用户的知识库与用户文档
    rem = client.delete("/api/store/packs/builtin-kb-kb_embedded/install")
    assert rem.status_code == 200
    rem_d = rem.json()
    assert rem_d["removed_items"] == 3
    assert rem_d["removed_container"] is False

    kb_after = client.get(f"/api/kb/{user_kb_id}")
    assert kb_after.status_code == 200
    docs_after = client.get(f"/api/kb/{user_kb_id}/documents").json()
    assert len(docs_after) == 1
    assert docs_after[0]["title"] == "我的实验报告"

    # 再测边界：用户先建一个空壳同名知识库 → 安装 → 卸载后空壳仍保留，不误删用户库
    empty_kb = client.post("/api/kb", json={"name": "高等数学与工程数学知识库", "description": "用户预建空库"}).json()
    empty_kb_id = empty_kb["id"]
    inst2 = client.post("/api/store/packs/builtin-kb-kb_math/install")
    assert inst2.status_code == 200
    assert inst2.json()["target_id"] == empty_kb_id

    rem2 = client.delete("/api/store/packs/builtin-kb-kb_math/install")
    assert rem2.status_code == 200
    assert rem2.json()["removed_container"] is False
    assert client.get(f"/api/kb/{empty_kb_id}").status_code == 200


def test_b5_wikitext_headings_clean_and_chunk_stitching_no_duplication(client):
    from app.util import chunk_text, stitch_chunks

    sample_wiki = (
        "Intro paragraph.\n"
        "# First step\n"
        "# Second step\n"
        "== Doubly Linked Lists == \n"
        "Some body text.\n"
        "=== Insert ===\n"
        "==== '''Singly-linked list version''' ====\n"
        "Details here.\n"
    )
    md = catalog_store._wikitext_to_markdown(sample_wiki, "Linked Lists")
    assert "1. #" not in md
    assert "1. First step" in md
    assert "1. Second step" in md
    assert "## Doubly Linked Lists" in md
    assert "### Insert" in md
    assert "#### Singly-linked list version" in md

    # 全量验证 notes-wikibooks-en 的 5 个真实 .wiki 文件转换均无 1. # 损坏标题
    wb_dir = catalog_store._seed_packs_root() / "notes" / "wikibooks-en-wikitext"
    for f in sorted(wb_dir.glob("*.wiki")):
        conv = catalog_store._wikitext_to_markdown(f.read_text(encoding="utf-8", errors="replace"), f.stem.replace("_", " "))
        assert "1. #" not in conv, f"corrupted heading in {f.name}"

    # 验证 stitch_chunks 拼接含重叠切块时无重复正文
    long_body = "\n\n".join([f"Paragraph {i}: " + ("algorithm data structure complexity analysis " * 12) for i in range(12)])
    chunks = chunk_text(long_body, size=200, overlap=50)
    assert len(chunks) >= 3
    stitched = stitch_chunks(chunks)
    assert stitched.count("Paragraph 5:") == 1


def test_b6_license_mit_filter_excludes_link_mit_ocw(client):
    res = client.get("/api/store/catalog?license=MIT")
    assert res.status_code == 200
    ids = {it["id"] for it in res.json()["items"]}
    assert "digital-logic-zh" in ids
    assert "exercism-classic" in ids
    assert "remote-qwerty-cet4-vocab" in ids
    assert "link-mit-ocw" not in ids


def test_b7_empty_invalid_import_and_corrupt_pdf_return_400(client):
    # 空文本导入题库必须 400
    r_empty = client.post("/api/store/import/questions", json={"set_name": "空测试", "fmt": "json", "text": "   "})
    assert r_empty.status_code == 400

    # 无效 JSON 导入题库必须 400 且不残留空题集
    r_bad = client.post("/api/store/import/questions", json={"set_name": "坏JSON测试", "fmt": "json", "text": "{not valid json"})
    assert r_bad.status_code == 400
    sets_now = client.get("/api/learn/sets").json()
    assert not any(s["name"] == "坏JSON测试" for s in sets_now)

    # 损坏 PDF 上传必须 400 且不残留空知识库
    r_pdf = client.post(
        "/api/store/import/documents",
        data={"kb_name": "坏PDF测试库"},
        files={"files": ("broken.pdf", b"%PDF-1.4\nnot-a-real-pdf-stream", "application/pdf")},
    )
    assert r_pdf.status_code == 400
    kbs_now = client.get("/api/kb").json()
    assert not any(k["name"] == "坏PDF测试库" for k in kbs_now)


def test_b8_license_text_populated_for_wikibooks_and_authored_packs(client):
    for pid in ("notes-wikibooks-en", "embedded-zh-authored", "ds-algo-zh-authored", "builtin-bank-digital_embedded", "remote-oiwiki-dp"):
        d = client.get(f"/api/store/packs/{pid}").json()
        assert d.get("license_text") and len(d["license_text"].strip()) >= 30, f"{pid} missing license_text"
