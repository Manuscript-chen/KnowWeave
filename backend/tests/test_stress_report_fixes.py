"""Regression tests for Multi-Persona Stress Test Report P0/P1 fixes."""
from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KW_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("KW_VAULT", str(tmp_path / "vault"))
    monkeypatch.setenv("KW_RESET_DB", "1")
    from app import db
    from app.main import app

    db.reset_connection()
    with TestClient(app) as c:
        yield c
    db.reset_connection()


def test_onboarding_profile_with_seed_starter_false_returns_200(client):
    r = client.put(
        "/api/learn/profile",
        json={
            "name": "Emily",
            "stage": "大学本科",
            "grade": "大二",
            "major": "Computer Science",
            "daily_minutes": 45,
            "seed_starter": False,
        },
    )
    assert r.status_code == 200, r.text
    prof = r.json()
    assert prof.get("name") == "Emily"
    goals = client.get("/api/learn/goals?active_only=false").json()
    assert goals == []


def test_memory_lab_eval_isolated_does_not_wipe_live_memories(client):
    from app.memory import lab

    r_ing = client.post(
        "/api/memory/v6/ingest",
        json={"kind": "fact", "content": "Live learner remembers STM32 BSRR atomic set/reset."},
    )
    assert r_ing.status_code == 200
    before = client.get("/api/memory/v6/items").json()
    assert any("BSRR" in str(it.get("content", "")) for it in before)

    report = asyncio.run(lab.run_eval(strategies=["v0", "v2", "v6"], days=30))
    assert len(report.get("results", [])) == 3

    after = client.get("/api/memory/v6/items").json()
    assert any("BSRR" in str(it.get("content", "")) for it in after), "Memory lab eval wiped live memory_items!"


def test_private_vault_folder_hidden_from_search_and_read_note(client):
    from app.harness.tools import _read_note
    from app.vault import store

    store.write_note("_private/diary.md", "# Private Diary\nSecret medical token XYZ_9911.")
    store.write_note("CS/public_note.md", "# Public CS\nDijkstra shortest path algorithm.")

    hits = store.search("XYZ_9911")
    assert hits == [], f"Private folder leaked into search: {hits}"
    hybrid = asyncio.run(store.hybrid_search("XYZ_9911"))
    assert all(not str(h.get("path", "")).startswith("_private/") for h in hybrid), f"Private folder leaked: {hybrid}"

    res = asyncio.run(_read_note({"path": "_private/diary.md"}, {}))
    assert "隐私" in res or "跳过" in res or "private" in res.lower()
    assert "XYZ_9911" not in res


def test_notes_permanent_delete_and_pin_and_vault_asset(client):
    from app.vault import store

    created = client.post(
        "/api/notes/create",
        json={"title": "ToDeleteNote", "folder": "Tests", "body": "# ToDeleteNote\nHello permanent delete!"},
    )
    assert created.status_code == 200
    path = created.json()["path"]

    # 置顶与取消置顶
    pin_res = client.post("/api/notes/pin", json={"path": path, "pinned": True})
    assert pin_res.status_code == 200 and pin_res.json()["pinned"] is True
    notes = client.get("/api/notes/list").json()
    assert next(n for n in notes if n["path"] == path)["pinned"] is True

    # 永久删除：不再留冗余 .trash 副本
    d = client.delete(f"/api/notes?path={path}")
    assert d.status_code == 200
    assert not (store.vault_root() / path).exists()
    assert not list((store.vault_root() / ".trash").rglob("*.md")) if (store.vault_root() / ".trash").exists() else True

    img_path = store.vault_root() / "Tests" / "diagram.png"
    img_path.parent.mkdir(parents=True, exist_ok=True)
    img_path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    ok_asset = client.get("/api/vault/asset?path=Tests/diagram.png")
    assert ok_asset.status_code == 200
    assert ok_asset.headers["content-type"].startswith("image/png")

    bad_asset = client.get("/api/vault/asset?path=../../etc/passwd")
    assert bad_asset.status_code in (400, 403, 404)


def test_hybrid_bc_protocol_tools_and_verify_code_12_langs(client):
    from app.harness import tools as htools
    from app.harness.protocol import build_protocol_tool_specs, _spec_verify_code

    baseline = htools.specs()
    specs = build_protocol_tool_specs("hybrid_bc", mode="chat", baseline_specs=baseline)
    names = {s.name for s in specs}
    assert "discover_extra_tools" in names
    assert "verify_code_snippet" in names

    disc = next(s for s in specs if s.name == "discover_extra_tools")
    enum_tools = disc.parameters["properties"]["tool_name"]["enum"]
    assert "create_note" in enum_tools
    assert "verify_math" in enum_tools

    vc = _spec_verify_code()
    lang_enum = vc.parameters["properties"]["language"]["enum"]
    for lang in ("python", "c", "cpp", "rust", "go", "java", "sql", "javascript"):
        assert lang in lang_enum
    assert "file_path" in vc.parameters["properties"]
    assert "test_cases" in vc.parameters["properties"]


def test_expression_guard_preserves_markdown_code_and_tech_terms():
    from app.harness.expression import sanitize_learner_text

    src = (
        "先看分隔线：\n\n***\n\n"
        "控制闭环与锁的颗粒度都很关键。\n\n"
        "~~~cpp\nint x = a * b; /* 【注释】 */\n~~~\n\n"
        "日本語の【例題】もそのまま残ります。"
    )
    out, _ = sanitize_learner_text(src)
    assert "***" in out
    assert "控制闭环" in out
    assert "锁的颗粒度" in out
    assert "~~~cpp" in out
    assert "/* 【注释】 */" in out
    assert "日本語の【例題】" in out


def test_prompts_en_and_ja_have_zero_chinese_leakage(client):
    from app.harness.prompts import build_static

    hs = {
        "strictness": "balanced",
        "visual_level": 1,
        "extension": {"enabled": False, "new_terms": "defer"},
        "harness_protocol": "hybrid_bc",
    }
    persona = {"name": "Tutor", "system_prompt": "你是默认中文导师", "builtin": 1}

    en_prompt = build_static(persona, "tutor", hs, [], session_settings={"language": "en"}, protocol_mode="baseline_a")
    ja_prompt = build_static(persona, "tutor", hs, [], session_settings={"language": "ja"}, protocol_mode="baseline_a")
    assert "English" in en_prompt
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in en_prompt), f"Chinese leaked into EN prompt: {en_prompt[:300]}"
    assert "日本語" in ja_prompt


def test_mock_provider_zero_sources_never_fabricates_citation():
    from app.providers.base import ChatRequest, Message
    from app.providers.mock import MockProvider

    req = ChatRequest(
        messages=[
            Message(role="user", content="Explain Dijkstra shortest path algorithm"),
        ],
        system="You are a tutor. Cite [n] only when <sources> is present.",
    )
    res = asyncio.run(MockProvider({"id": "mock", "provider": "mock", "model": "mock-tutor"}, "").complete(req))
    assert "[1]" not in res.text


def test_chunk_text_keeps_tail_and_kb_query_terms_keeps_morphine_and_cpp():
    from app.rag.kb import _query_terms
    from app.util import chunk_text

    text = " ".join(f"word{i}" for i in range(420))
    chunks = chunk_text(text, size=500, overlap=100)
    assert "word419" in chunks[-1], "chunk_text dropped the tail of the document!"

    cjk_med, short_med = _query_terms("吗啡的药理作用是什么吗？")
    assert any("吗啡" in t for t in (cjk_med + short_med)), f"吗啡 was mangled: {(cjk_med, short_med)}"
    tri_cpp, short_cpp = _query_terms("C++ 和 C# 与 .NET 的区别")
    low = {t.lower() for t in (tri_cpp + short_cpp)}
    assert "c++" in low
    assert "c#" in low
    assert ".net" in low


def test_sql_sandbox_timeout_and_sync_sql_injection_blocked(client):
    from app.harness.code_runner import _run_sql_sandbox

    res = _run_sql_sandbox(
        "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM cnt) SELECT COUNT(*) FROM cnt;"
    )
    assert res["ok"] is False
    assert "超时" in (res.get("stderr") or "") or "interrupted" in (res.get("stderr") or "").lower()

    bad_sync = client.put(
        "/api/sync/db-config",
        json={"provider": "supabase", "endpoint_url": "https://example.org", "table_name": "sync; DROP TABLE notes;--"},
    )
    assert bad_sync.status_code == 400


def test_ssrf_guard_blocks_loopback_and_metadata():
    from app.util import validate_safe_external_url

    with pytest.raises(ValueError):
        validate_safe_external_url("http://127.0.0.1:8765/api/system/preferences")
    with pytest.raises(ValueError):
        validate_safe_external_url("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(ValueError):
        validate_safe_external_url("http://192.168.1.1/admin", allow_private_lan=False)


def test_auto_title_disabled_is_honored(client):
    from app.harness import hooks, sessions

    sess = sessions.create_session(title="新对话", mode="chat", settings={"auto_title": False})
    ctx = hooks.HookContext(
        event="after_turn",
        session=sess,
        user_text="什么是拉普拉斯变换的收敛域？",
        first_turn=True,
    )
    res = asyncio.run(hooks._auto_title(ctx, {}))
    assert not res
    after = sessions.get_session(sess["id"])
    assert after["title"] == "新对话"


def test_normalize_cause_supports_en_and_ja():
    from app.learn.exercises import normalize_cause

    assert normalize_cause("concept confusion") == "概念不清"
    assert normalize_cause("calculation error") == "计算失误"
    assert normalize_cause("計算ミス") == "计算失误"
    assert normalize_cause("読み間違い") == "审题错误"
    assert normalize_cause("careless") == "粗心"


def test_note_archive_unarchive_and_rename(client):
    c = client.post(
        "/api/notes/create",
        json={"title": "归档测试笔记", "folder": "测试目录", "body": "# 归档测试笔记\n\n关联 [[目标笔记]]"},
    )
    assert c.status_code == 200
    path = c.json()["path"]

    # 归档后 list_notes 返回 archived=True，路径与正文完好无损
    ar = client.post("/api/notes/archive", json={"path": path, "archived": True})
    assert ar.status_code == 200
    assert ar.json()["archived"] is True

    notes = client.get("/api/notes/list").json()
    hit = next((n for n in notes if n["path"] == path), None)
    assert hit is not None and hit["archived"] is True

    # 取消归档恢复
    un = client.post("/api/notes/archive", json={"path": path, "archived": False})
    assert un.status_code == 200
    assert un.json()["archived"] is False
    notes2 = client.get("/api/notes/list").json()
    hit2 = next((n for n in notes2 if n["path"] == path), None)
    assert hit2 is not None and hit2["archived"] is False

    # 重命名接口使用 old / new 正常工作
    new_path = path.replace("归档测试笔记", "归档测试已改名")
    rn = client.post("/api/notes/rename", json={"old": path, "new": new_path})
    assert rn.status_code == 200
    assert rn.json()["path"] == new_path


def test_graph_includes_note_nodes_and_wikilink_order(client):
    n_b = client.post("/api/notes/create", json={"title": "子笔记甲", "folder": "索引树", "body": "# 子笔记甲\n\n第一站"})
    n_c = client.post("/api/notes/create", json={"title": "子笔记乙", "folder": "索引树", "body": "# 子笔记乙\n\n第二站"})
    n_a = client.post(
        "/api/notes/create",
        json={
            "title": "总索引笔记",
            "folder": "索引树",
            "body": "# 总索引笔记\n\n1. [[子笔记甲]]\n2. [[子笔记乙]]\n",
        },
    )
    assert n_a.status_code == 200 and n_b.status_code == 200 and n_c.status_code == 200
    p_a, p_b, p_c = n_a.json()["path"], n_b.json()["path"], n_c.json()["path"]

    # 默认 Tag 驱动模式下未打 Tag 的笔记不污染图谱；显式传 include_untagged_notes=1 时并入合成笔记节点与双链次序
    res_clean = client.get("/api/graph")
    assert res_clean.status_code == 200
    assert not any(n.get("note_path") in (p_a, p_b, p_c) for n in res_clean.json()["nodes"])

    res = client.get("/api/graph", params={"include_untagged_notes": True})
    assert res.status_code == 200
    gdata = res.json()
    nodes_by_path = {n.get("note_path"): n for n in gdata["nodes"] if n.get("note_path")}
    assert p_a in nodes_by_path and p_b in nodes_by_path and p_c in nodes_by_path
    id_a, id_b, id_c = nodes_by_path[p_a]["id"], nodes_by_path[p_b]["id"], nodes_by_path[p_c]["id"]

    out_links = [l for l in gdata["links"] if l["src"] == id_a and l["dst"] in (id_b, id_c)]
    assert len(out_links) == 2
    by_dst = {l["dst"]: l for l in out_links}
    assert by_dst[id_b]["order_idx"] < by_dst[id_c]["order_idx"]
    assert by_dst[id_b]["type"] == "note_link" or by_dst[id_b].get("has_note_link")

    # 合成笔记节点也支持 source 查询与 mastery 保存
    src_res = client.get(f"/api/graph/concepts/{id_a}/source")
    assert src_res.status_code == 200
    assert src_res.json()["source"]["kind"] == "note"
    m_res = client.put(f"/api/graph/concepts/{id_a}/mastery", json={"mastery": 0.95, "status": "mastered"})
    assert m_res.status_code == 200
    assert m_res.json()["status"] == "mastered"


def test_obsidian_heading_index_tag_cross_query_and_section_links(client):
    r1 = client.post(
        "/api/notes/create",
        json={
            "title": "图论总览",
            "folder": "算法",
            "body": "# 图论总览\n\n标签 #算法/图论 #核心\n\n## 最短路径\n详见 [[Dijkstra算法#松弛条件]]。\n\n### 复杂度对比\n优先队列优化。\n",
        },
    )
    r2 = client.post(
        "/api/notes/create",
        json={
            "title": "Dijkstra算法",
            "folder": "算法",
            "body": "# Dijkstra算法\n\n#算法/图论 #贪心\n\n## 松弛条件\n要求边权非负。\n\n## 反例边界\n负权边会破坏贪心最优性。\n",
        },
    )
    assert r1.status_code == 200 and r2.status_code == 200
    p1, p2 = r1.json()["path"], r2.json()["path"]

    # 全库 #小标题 与 #标签 索引
    idx = client.get("/api/notes/index").json()
    tag_names = [t["tag"] for t in idx["tags"]]
    assert "算法/图论" in tag_names
    assert any(h["text"] == "松弛条件" for h in idx["headings"].get(p2, []))
    assert any(hl["anchor"] == "松弛条件" and hl["dst_path"] == p2 for hl in idx["heading_links"])

    # 层级标签互查：查父标签 #算法 能命中 #算法/图论
    by_tag = client.get("/api/notes/by-tag", params={"tag": "算法"}).json()
    assert by_tag["count"] >= 2
    assert "算法/图论" in by_tag["subtags"]

    # backlinks 接口附带本篇 headings、tags 与同标签关联笔记
    bl = client.get("/api/notes/backlinks", params={"path": p2}).json()
    assert any(b["src"] == p1 and b.get("anchor") == "松弛条件" for b in bl["backlinks"])
    assert any(h["text"] == "反例边界" for h in bl["headings"])
    assert any(s["path"] == p1 and "算法/图论" in s["shared_tags"] for s in bl["same_tag_notes"])

    # 知识网导出保留 anchor 与共享标签关联
    g = client.get("/api/graph").json()
    assert any(l.get("anchor") == "松弛条件" for l in g["links"])


def test_adaptive_home_blueprint_varies_by_learner_and_calibrates(client):
    # 1. 空身份（跳过初始化）→ 纯净中立模式
    client.put("/api/learn/profile", json={"stage": "", "grade": "", "major": "", "goal": "", "seed_starter": False})
    bp_neutral = client.get("/api/learn/adaptive-home").json()
    assert bp_neutral["stage_key"] == "neutral"
    assert bp_neutral["has_identity"] is False
    assert len(bp_neutral["starter_prompts"]) >= 3

    # 2. 小学生画像 → 趣味探索模式，15 分钟微节
    client.put("/api/learn/profile", json={"stage": "小学", "grade": "五年级", "major": "数学", "seed_starter": False})
    bp_el = client.get("/api/learn/adaptive-home").json()
    assert bp_el["stage_key"] == "elementary"
    assert bp_el["recommended_block_minutes"] == 15
    assert bp_el["headline"] != bp_neutral["headline"]
    assert bp_el["starter_prompts"][0]["title"] != bp_neutral["starter_prompts"][0]["title"]

    # 3. 高中生画像 → 高中提分模式，30 分钟冲刺节
    client.put("/api/learn/profile", json={"stage": "高中", "grade": "高三", "major": "物理", "seed_starter": False})
    bp_hs = client.get("/api/learn/adaptive-home").json()
    assert bp_hs["stage_key"] == "high"
    assert bp_hs["recommended_block_minutes"] == 30
    assert "物理" in bp_hs["headline"]

    # 4. 一键习惯校准（放慢·多举生活例子）立即更新偏好、规则、策略与教学指令
    cal = client.post("/api/learn/adapt/calibrate", json={"feedback_kind": "slower", "use_ai": False}).json()
    assert cal["ok"] is True
    assert cal["profile"]["prefs"]["pace"] == "slow"
    assert cal["blueprint"]["active_strategy"]["id"] == "example_analogy"
    assert "节奏=慢" in cal["instruction"]


def test_context_and_memory_noise_filtering():
    from app.harness.context import _clean_context_snippet, _clean_graph_subject_name
    from app.memory.strategies import _is_noisy_memory_text

    # 过滤 logicdag 原始 JSON、HTML 标签、YAML author 噪声与重复标题前缀
    raw = '算法总结：算法总结：<u>核心内容</u>\nauthor: Alice, Bob\n```logicdag\n{"nodes":[{"title":"步骤1","summary":"建立模型"}]}\n'
    cleaned = _clean_context_snippet(raw, title="算法总结")
    assert "```logicdag" not in cleaned
    assert "<u>" not in cleaned
    assert "author:" not in cleaned
    assert "步骤1：建立模型" in cleaned
    assert not cleaned.startswith("算法总结：")

    # 过滤合集包名伪概念
    assert _clean_graph_subject_name("本地内置讲义合集：综合") is None
    assert _clean_graph_subject_name("计算机科学") == "计算机科学"

    # 记忆噪声识别
    assert _is_noisy_memory_text("你好") is True
    assert _is_noisy_memory_text('用户 记录 你好\n只输出 JSON：{"triples": []}') is True
    assert _is_noisy_memory_text("用户 掌握 的前置概念出发") is True
    assert _is_noisy_memory_text("用户 卡住 欧拉公式推导") is False


def test_health_reports_v040(client):
    from app import config

    res = client.get("/api/health").json()
    assert res["ok"] is True
    assert res["version"] == config.APP_VERSION


def test_llm_for_inherits_real_model_for_summarize_but_keeps_filter_fast(client):
    from app.providers.registry import llm_for, save_model, set_route

    m = save_model(
        {
            "name": "Qwen3.8 Test",
            "provider": "openai",
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "model": "qwen3.8-flash",
            "context_window": 128000,
            "max_output": 4096,
            "enabled": 1,
        }
    )
    # 仅将 chat 指向真实模型，summarize / extract / filter 保留 mock
    set_route("chat", m["id"])
    set_route("summarize", "mock")
    set_route("extract", "mock")
    set_route("filter", "mock")
    set_route("embed", "mock")

    assert llm_for("summarize").id == m["id"]
    assert llm_for("extract").id == m["id"]
    assert llm_for("title").id == m["id"]
    assert llm_for("summarize").model["supports_cache"] == 1
    # filter / memory / embed 保持轻量本地，避免拖慢每轮首字延迟
    assert llm_for("filter").id == "mock"
    assert llm_for("embed").id == "mock"


def test_qwen3_default_thinking_budget_capped_when_unset():
    from app.providers.base import ChatRequest, Message
    from app.providers.openai_compat import OpenAICompatProvider

    prov = OpenAICompatProvider(
        {
            "id": "qwen38",
            "name": "qwen3.8-flash",
            "provider": "openai",
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "model": "qwen3.8-flash",
            "context_window": 128000,
            "max_output": 4096,
        },
        "test-key",
    )
    body_chat = prov._body(ChatRequest(messages=[Message("user", "解释补码")], purpose="chat"))
    assert body_chat["enable_thinking"] is True
    assert body_chat["thinking_budget"] == 1024

    body_tutor = prov._body(ChatRequest(messages=[Message("user", "带我推导补码")], purpose="tutor"))
    assert body_tutor["thinking_budget"] == 1536

    body_tool_chain = prov._body(
        ChatRequest(
            messages=[
                Message("user", "算 4 路组相联 Cache"),
                Message("tool", "512", tool_call_id="c1", name="calculate"),
            ],
            purpose="chat",
        )
    )
    assert body_tool_chain["thinking_budget"] == 2048

    body_sum = prov._body(ChatRequest(messages=[Message("user", "整理笔记")], purpose="summarize", json_mode=True))
    assert body_sum["enable_thinking"] is False


def test_session_end_concept_filter_latex_json_repair_and_attachments():
    from app.harness import session_end

    assert session_end._is_valid_concept_name("补码") is True
    assert session_end._is_valid_concept_name("模运算群") is True
    assert session_end._is_valid_concept_name("我现在想问你一些关于源码 补码和反码的问题") is False
    assert session_end._is_valid_concept_name("请帮我讲解这个问题") is False

    # LaTeX 单反斜杠 JSON 容错解析
    bad_json = '{"title":"补码","body":"公式 $\\frac{1}{2}$ 与 $\\equiv -x \\pmod{2^n}$"}'
    bad_single = bad_json.replace("\\\\", "\\")
    repaired = session_end._repair_and_parse_json(bad_single)
    assert isinstance(repaired, dict) and repaired.get("title") == "补码"
    assert "equiv" in repaired.get("body", "")

    # 对话拼接必须纳入上传附件内容
    dlg = session_end._build_dialog_with_attachments(
        [
            {
                "role": "user",
                "content": "这是我的一些理解",
                "meta": {"attachments": [{"filename": "补码.md", "text": "核心洞察：模运算群的循环对称性"}]},
            }
        ]
    )
    assert "补码.md" in dlg and "模运算群的循环对称性" in dlg


def test_message_draft_editable_links_and_session_draft_index(client):
    sess = client.post("/api/chat/sessions", json={"title": "补码探讨", "mode": "chat"}).json()
    sid = sess["id"]

    # 1. 对话解答走草稿箱接口而非直接落正式笔记
    d = client.post(
        f"/api/chat/sessions/{sid}/message-draft",
        json={
            "message_id": "msg-demo-1",
            "title": "补码与模运算群",
            "body": "> [!abstract] 核心洞察\n> 减法即加逆元。",
            "folder": "计算机组成",
        },
    ).json()
    assert d["status"] == "pending"
    assert d["payload"]["source"] == "chat_message"
    assert d["payload"]["source_message_id"] == "msg-demo-1"

    # 会话 meta.draft_refs 自动写入草稿箱索引
    s_after = client.get(f"/api/chat/sessions/{sid}").json()
    refs = s_after["meta"].get("draft_refs") or []
    assert any(r["id"] == d["id"] and r["status"] == "pending" and r["message_id"] == "msg-demo-1" for r in refs)

    # 2. 先放草稿箱：保存用户手动编辑的正文与自定义知识脉络关联
    upd = client.put(
        f"/api/chat/drafts/{d['id']}",
        json={
            "title": "补码与模运算群（已修订）",
            "body": "> [!abstract] 核心洞察\n> 模 256 循环群里减法就是加逆元。",
            "links": [
                {"from": "模运算群", "to": "补码", "type": "prereq", "reason": "循环群逆元决定补码公式", "origin": "user"}
            ],
        },
    ).json()
    assert upd["payload"]["title"] == "补码与模运算群（已修订）"
    assert len(upd["payload"]["links"]) == 1 and upd["payload"]["links"][0]["from"] == "模运算群"

    # 3. 正式确认入库：用户手动新增的关联（即使之前图谱里无该概念）也能自动补建并写入知识网
    acc = client.post(
        f"/api/chat/drafts/{d['id']}/accept",
        json={
            "title": "补码与模运算群（已修订）",
            "folder": "计算机组成",
            "body": upd["payload"]["body"],
            "links": [
                {"from": "模运算群", "to": "补码", "type": "prereq", "reason": "循环群逆元决定补码公式", "origin": "user"},
                {"from": "补码", "to": "有符号溢出", "type": "extend", "reason": "跨接缝即溢出", "origin": "user"},
            ],
        },
    ).json()
    assert acc["note"].endswith(".md")
    assert any("模运算群 -prereq-> 补码" in x for x in acc["links"])
    assert any("补码 -extend-> 有符号溢出" in x for x in acc["links"])

    # 入库后草稿箱索引自动更新为 accepted 并指向新笔记路径
    s_final = client.get(f"/api/chat/sessions/{sid}").json()
    ref_final = next((r for r in (s_final["meta"].get("draft_refs") or []) if r["id"] == d["id"]), None)
    assert ref_final and ref_final["status"] == "accepted" and ref_final["note_path"] == acc["note"]


def test_distilled_compact_fork_strict_touched_and_kv_cache_layers(client):
    from app.graph import graph
    from app.harness import agent, sessions
    from app.providers.anthropic import AnthropicProvider
    from app.providers.base import ChatRequest, Message, ToolSpec

    # 1. 严格判定：touched（仅点击浏览）不虚抬掌握度、不自动变成 learning
    c = asyncio.run(graph.upsert_concept("严格判定测试概念", "计算机", "测试"))
    assert c["status"] == "new" and float(c["mastery"]) == 0.0
    ev = graph.record_concept_event(c["id"], "touched", {"source": "card_click"})
    assert ev["status"] == "new" and float(ev["mastery"]) == 0.0

    # 2. 精炼分叉（compact=True 默认）浓缩长对话而非原样全量复制，并保留 <=2 锚点消息
    s = sessions.create_session("长会话精炼分叉测试", mode="chat")
    for idx in range(5):
        sessions.add_message(s["id"], "user", f"第 {idx+1} 轮问题：关于模运算群的第 {idx+1} 个细节 " + "内容" * 120)
        sessions.add_message(s["id"], "assistant", f"第 {idx+1} 轮详答：" + "推导" * 200)
    dist = client.post(f"/api/chat/sessions/{s['id']}/distill-handoff", json={"focus": "fork"}).json()
    assert dist["digest"] and len(dist["digest"]) <= 700 and dist["saved_chars"] > 1000

    forked = client.post(f"/api/chat/sessions/{s['id']}/fork", json={"compact": True}).json()
    assert forked["meta"]["compact_fork"] is True
    assert forked["summary"]
    fork_msgs = client.get(f"/api/chat/sessions/{forked['id']}/messages").json()
    assert len(fork_msgs) == 2

    # 3. Claude Code 三断点缓存（Anthropic tools[-1] + system[-1] + messages[-2]）
    ap = AnthropicProvider({"id": "cl", "name": "Claude", "provider": "anthropic", "model": "claude-sonnet-4-5", "supports_cache": 1}, "k")
    body = ap._body(
        ChatRequest(
            messages=[Message("user", "q1"), Message("assistant", "a1"), Message("user", "q2")],
            system="STATIC_SYS",
            tools=[ToolSpec("b_tool", "desc", {"type": "object"}), ToolSpec("a_tool", "desc", {"type": "object"})],
        )
    )
    assert body["tools"][-1].get("cache_control") == {"type": "ephemeral"}
    assert body["system"][0].get("cache_control") == {"type": "ephemeral"}
    assert body["messages"][-2]["content"][-1].get("cache_control") == {"type": "ephemeral"}

    # 4. 缓存友好工具微压缩：历史远低于 65% 预算时绝不篡改旧 tool 输出破坏 KV 缓存前缀
    s2 = sessions.create_session("工具微压缩缓存测试", mode="chat")
    sessions.add_message(s2["id"], "user", "查笔记")
    from app.providers.base import ToolCall
    sessions.add_message(s2["id"], "assistant", "", tool_calls=[ToolCall("c1", "search_notes", {"query": "补码"})])
    raw_tool_out = "真实检索片段：" + "模运算与补码推导" * 30
    sessions.add_message(s2["id"], "tool", raw_tool_out, tool_call_id="c1", name="search_notes")
    sessions.add_message(s2["id"], "assistant", "已找到笔记。")
    sessions.add_message(s2["id"], "user", "第二轮追问")
    sessions.add_message(s2["id"], "assistant", "第二轮回答")
    sessions.add_message(s2["id"], "user", "第三轮追问")
    hist_low, _, _ = asyncio.run(agent.load_history(sessions.get_session(s2["id"]), 16000, {"keep_tool_results": 2}, model_window=128000))
    tool_m = next((m for m in hist_low if m.role == "tool"), None)
    assert tool_m is not None and tool_m.content == raw_tool_out
