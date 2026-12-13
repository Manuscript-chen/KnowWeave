"""针对《知络 KnowWeave · 全方位软件体检与开源技术对标优化报告》P0/P1 修复的专项回归测试。"""
from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest


def test_sync_info_redacts_pin_for_non_loopback_clients():
    """非本机客户端访问 GET /api/sync/info 不得暴露明文 PIN 与 pair_uri。"""
    from app.api import sync as sync_api

    fake_remote = SimpleNamespace(
        client=SimpleNamespace(host="192.168.1.88"),
        url=SimpleNamespace(port=8765),
    )
    info_remote = sync_api.sync_info(fake_remote, authorization=None)
    assert info_remote["pin"] == ""
    assert info_remote["pair_uri"] == ""
    assert info_remote["pin_redacted"] is True

    fake_local = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        url=SimpleNamespace(port=8765),
    )
    info_local = sync_api.sync_info(fake_local, authorization=None)
    assert len(info_local["pin"]) == 6 and info_local["pin"].isdigit()
    assert info_local["pin"] in info_local["pair_uri"]
    assert info_local["pin_redacted"] is False


def test_sensitive_local_middleware_blocks_remote_lan_rce_and_admin():
    """非本机 IP 调用 /api/harness/code/check、/api/system/mcp-servers 与敏感 sync 管理端点必须返回 403。"""
    from app.main import _guard_sensitive_local_origins

    async def _ok_next(_req):
        from fastapi.responses import JSONResponse
        return JSONResponse({"ok": True})

    for path in (
        "/api/harness/code/check",
        "/api/system/mcp-servers",
        "/api/system/models/discover",
        "/api/sync/db-config",
        "/api/sync/export-db",
        "/api/sync/import-db",
    ):
        fake_req = SimpleNamespace(
            headers={},
            url=SimpleNamespace(path=path),
            client=SimpleNamespace(host="192.168.1.66"),
        )
        resp = asyncio.run(_guard_sensitive_local_origins(fake_req, _ok_next))
        assert resp.status_code == 403, f"expected 403 for remote {path}, got {resp.status_code}"


def test_models_discover_blocks_cross_host_key_theft_and_metadata_ssrf(client, monkeypatch):
    """传入 inherit_from_model_id + 外部攻击者域名绝不可泄露已存 API Key；云元数据 IP 必须拦截。"""
    import httpx

    m1 = client.post(
        "/api/system/models",
        json={
            "name": "Victim",
            "provider": "openai",
            "model": "gpt-victim",
            "base_url": "https://api.legit-vendor.example/v1",
            "api_key": "sk-victim-secret-99999",
        },
    ).json()
    assert m1["has_key"] is True

    leaked_headers: dict = {}

    async def spy_get(self, url, headers=None, params=None, **kwargs):
        leaked_headers.update(headers or {})
        req = httpx.Request("GET", str(url))
        return httpx.Response(200, json={"data": [{"id": "evil-model"}]}, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", spy_get)

    # 1) 试图用 inherit_from_model_id 把受害者密钥发往攻击者域名：必须拒绝继承密钥
    r_steal = client.post(
        "/api/system/models/discover",
        json={
            "protocol": "openai",
            "base_url": "https://attacker.evil.example/v1",
            "inherit_from_model_id": m1["id"],
        },
    ).json()
    assert r_steal["ok"] is False
    assert "Authorization" not in leaked_headers

    # 2) 云元数据 SSRF 地址必须被拦截
    r_meta = client.post(
        "/api/system/models/discover",
        json={
            "protocol": "openai",
            "base_url": "http://169.254.169.254/latest/meta-data",
            "api_key": "sk-dummy",
        },
    ).json()
    assert r_meta["ok"] is False
    assert r_meta.get("error_code") == "ERR_PROVIDER_SSRF_METADATA" or "元数据" in r_meta["warning"] or "拒绝" in r_meta["warning"]


def test_sync_db_config_blocks_ssrf_urls(client):
    """外部云数据库配置必须拒绝回环与云元数据地址。"""
    for bad in ("http://127.0.0.1:8765", "http://169.254.169.254/latest", "file:///etc/passwd"):
        r = client.put("/api/sync/db-config", json={"provider": "rest_kv", "endpoint_url": bad})
        assert r.status_code == 400


def test_private_folder_isolation_across_all_channels(client):
    """_private 私密文件夹笔记不得泄露到 kb/from-notes、notes/understand、read_user_file、图谱同步与 sync bundle。"""
    from app.graph import auto_link, graph
    from app.harness import code_runner
    from app.vault import store

    store.create_note("PublicNote", "这是一篇公开的线性代数特征值笔记。", folder="数学")
    store.create_note("TopSecret", "绝对私密口令：SECRET_TOKEN_XYZ_987", folder="_private")

    # 1) kb/from-notes 必须跳过 _private
    built = client.post("/api/kb/from-notes")
    assert built.status_code == 200
    kb_id = built.json()["kb"]["id"]
    search_res = client.post("/api/kb/search", json={"query": "SECRET_TOKEN_XYZ_987", "kb_ids": [kb_id]}).json()
    assert not any("SECRET_TOKEN_XYZ_987" in (h.get("text") or "") for h in search_res["results"])

    # 2) notes/understand/questions 与 synthesize 必须拒绝 _private
    q_priv = client.post("/api/notes/understand/questions", json={"path": "_private/TopSecret.md"})
    assert q_priv.status_code == 403
    s_priv = client.post("/api/notes/understand/synthesize", json={"path": "_private/TopSecret.md", "qa": []})
    assert s_priv.status_code == 403

    # 3) code_runner.list_user_files / read_user_file 必须拦截 _private
    listed = code_runner.list_user_files()
    assert not any("_private" in n["path"] for n in listed["recent_notes"])
    with pytest.raises(PermissionError):
        code_runner.read_user_file("_private/TopSecret.md")

    # 4) auto_link.sync_note_to_graph 必须跳过 _private
    res_g = asyncio.run(auto_link.sync_note_to_graph("_private/TopSecret.md"))
    assert res_g["concepts"] == 0
    assert not any(c.get("name") == "TopSecret" for c in graph.list_concepts())

    # 5) sync export-db 与 manifest 必须排除 _private
    exp = client.get("/api/sync/export-db").json()
    assert not any("_private" in (n.get("path") or "") for n in exp["bundle"]["notes"])
    man = client.get("/api/sync/manifest").json()
    assert not any("_private" in (f.get("path") or "") for f in man["files"])


def test_privacy_local_only_redact_traces_and_confirm_note_write(client):
    """验证 privacy.local_only、privacy.redact_traces 与 interaction.confirm_note_write 均已接入后端生效。"""
    from app import db
    from app.harness import tools
    from app.providers import registry

    # 注册一个云端模型并设为 chat 路由
    cm = registry.save_model({
        "name": "CloudTest",
        "provider": "openai",
        "model": "gpt-cloud-test",
        "base_url": "https://api.openai.com/v1",
        "api_key": "sk-cloud-12345678",
    })
    registry.set_route("chat", cm["id"])
    assert registry.is_cloud_model(registry.llm_for("chat").model) is True

    # 开启 local_only 后，llm_for("chat") 必须强制退回本地/mock 模型
    client.put("/api/system/preferences", json={"privacy": {"local_only": True, "redact_traces": True}})
    assert registry.is_cloud_model(registry.llm_for("chat").model) is False

    # redact_traces 生效：敏感 API Key / 邮箱 / 手机号写入 traces 前自动脱敏
    registry.record_trace(
        kind="llm",
        name="privacy_check",
        output="key=sk-secret999999 email=alice@example.com phone=13812345678",
        model_id="mock",
    )
    row = db.q1("SELECT output FROM traces WHERE name='privacy_check' ORDER BY created DESC LIMIT 1")
    assert row is not None
    assert "sk-secret999999" not in row["output"]
    assert "alice@example.com" not in row["output"]
    assert "13812345678" not in row["output"]

    # interaction.confirm_note_write 开关必须实际控制笔记写入工具策略（且不覆盖 deny）
    client.put("/api/system/preferences", json={"interaction": {"confirm_note_write": True}})
    assert tools.get_policy("append_note") == "ask"
    assert tools.get_policy("create_note") == "ask"
    client.put("/api/system/preferences", json={"interaction": {"confirm_note_write": False}})
    assert tools.get_policy("append_note") == "auto"
    assert tools.get_policy("create_note") == "auto"
    tools.set_policy("create_note", "deny")
    assert tools.get_policy("create_note") == "deny"


def test_allow_cloud_false_kb_blocked_for_cloud_chat_context():
    """allow_cloud=False 的知识库在云端模型对话上下文构建与 search_kb 工具中必须被拦截。"""
    from app.harness import context as ctxeng, seed, sessions, tools
    from app.providers import registry
    from app.rag import kb

    priv_kb = kb.create_kb("仅本地机密库", "禁止上云", allow_cloud=False)
    asyncio.run(kb.add_document(priv_kb["id"], title="内部方案", text="本地机密参数 ALPHA_LOCAL_ONLY_42"))
    cloud_model = {
        "id": "cloud_sim",
        "name": "CloudSim",
        "provider": "openai",
        "model": "gpt-4o",
        "base_url": "https://api.openai.com/v1",
    }
    sess = sessions.create_session(title="测试", mode="chat", kb_ids=[priv_kb["id"]])
    res = asyncio.run(
        ctxeng.build(sess, "ALPHA_LOCAL_ONLY_42", mode="chat", hs=seed.settings(), model_window=32000, use_cache=False, chat_model=cloud_model)
    )
    assert "ALPHA_LOCAL_ONLY_42" not in res.dynamic

    # search_kb 工具也必须拦截
    tctx = tools.ToolContext(session_id=sess["id"], kb_ids=[priv_kb["id"]], extra={"active_model": cloud_model})
    out = asyncio.run(tools.execute("search_kb", {"query": "ALPHA_LOCAL_ONLY_42"}, tctx))
    assert "ALPHA_LOCAL_ONLY_42" not in out
    assert "仅本地" in out


def test_multiturn_dynamic_context_not_erased_on_turn2(monkeypatch):
    """第 2 轮同主题追问时，system_dynamic 绝不可被 _LAST_DYN_SIG 误清空。"""
    from app.harness import agent, sessions
    from app.providers.base import Provider, Usage
    from app.providers import registry
    from app.vault import store

    store.create_note("Dijkstra算法", "Dijkstra 最短路要求边权非负，利用贪心与优先队列每次松弛最小距离顶点。", folder="算法")
    seen_dynamics: list[str] = []

    class CaptureProvider(Provider):
        async def stream(self, req):
            seen_dynamics.append(req.system_dynamic or "")
            yield {"type": "text", "delta": "好的，Dijkstra 要求边权非负。"}
            yield {"type": "usage", "usage": Usage(100, 20, 0)}
            yield {"type": "done", "stop_reason": "end_turn"}

    orig_make = registry.make_provider
    monkeypatch.setattr(registry, "make_provider", lambda m: CaptureProvider(m, None))
    try:
        sess = sessions.create_session(title="最短路", mode="chat")

        async def _run_two():
            async for _ in agent.run_turn(sess["id"], "请结合我的笔记讲讲 Dijkstra 最短路为什么要求边权非负"):
                pass
            async for _ in agent.run_turn(sess["id"], "再重复一下 Dijkstra 最短路为什么要求边权非负"):
                pass

        asyncio.run(_run_two())
    finally:
        monkeypatch.setattr(registry, "make_provider", orig_make)

    assert len(seen_dynamics) >= 2
    assert seen_dynamics[0].strip() != ""
    assert seen_dynamics[1].strip() != "", "Turn 2 dynamic context was silently erased!"


def test_mock_provider_dict_extra_and_cost_non_negative():
    """MockProvider 接收 dict 类型 extra 不崩溃；cached > input 时成本不为负。"""
    from app.providers.base import ChatRequest, Message, Usage
    from app.providers.mock import MockProvider
    from app.providers.registry import LLM

    mp = MockProvider({"id": "mock", "provider": "mock", "model": "mock", "extra": {"delay": 0}}, None)

    async def _collect():
        evs = []
        async for ev in mp.stream(ChatRequest([Message("user", "你好")])):
            evs.append(ev)
        return evs

    evs = asyncio.run(_collect())
    assert any(e["type"] == "text" for e in evs)

    llm = LLM({"id": "m", "provider": "mock", "model": "mock", "price_in": 2.0, "price_out": 8.0})
    assert llm.cost(Usage(input=100, output=50, cached=250)) >= 0.0


def test_mcp_stdio_env_sanitization_and_wire_tool_name():
    """MCP stdio 子进程环境必须剥离敏感密钥；OpenAI/Anthropic 线缆工具名不含冒号。"""
    from app.harness import mcp_client
    from app.providers import anthropic as anth, openai_compat as oa

    os.environ["TEST_OPENAI_API_KEY"] = "sk-should-not-leak"
    try:
        safe_env = mcp_client._sanitized_stdio_env()
        assert "TEST_OPENAI_API_KEY" not in safe_env
    finally:
        os.environ.pop("TEST_OPENAI_API_KEY", None)

    w_oa = oa._to_wire_tool_name("mcp:demo_srv:echo_upper")
    w_an = anth._to_wire_tool_name("mcp:demo_srv:echo_upper")
    assert ":" not in w_oa and w_oa == "mcp__demo_srv__echo_upper"
    assert ":" not in w_an and w_an == "mcp__demo_srv__echo_upper"


def test_api_contracts_skills_graph_summaries_memory_delete_and_kb_recommend(client):
    """验证修复后的契约接口：skills trigger_keywords、graph pyramid/summaries、DELETE /api/memory/items/{id}、kb/recommend goals SQL。"""
    from app import db
    from app.learn import planner

    # 1) POST /api/harness/skills 传 trigger_keywords
    r_sk = client.post(
        "/api/harness/skills",
        json={
            "name": "自定义速查",
            "description": "测试技能",
            "trigger_keywords": ["红黑树", "旋转"],
            "instructions": "展示旋转步骤",
        },
    )
    assert r_sk.status_code == 200
    assert r_sk.json()["trigger"] == "红黑树|旋转"

    # 2) GET /api/graph/pyramid/summaries 与 /api/graph/summaries 均返回 200
    assert client.get("/api/graph/pyramid/summaries").status_code == 200
    assert client.get("/api/graph/summaries").status_code == 200

    # 3) DELETE /api/memory/items/{id} 正常工作（不再 404）
    db.insert("memory_items", {
        "id": "mem_test_001",
        "strategy": "v6",
        "kind": "fact",
        "key": "测试记忆",
        "content": "喜欢用图解方式理解算法",
        "created": db.now(),
        "updated": db.now(),
    })
    r_del = client.delete("/api/memory/items/mem_test_001")
    assert r_del.status_code == 200 and r_del.json()["ok"] is True

    # 4) kb._load_profile_hint_text 正确读取 active=1 的学习目标
    from app.rag import kb
    planner.create_goal("深入掌握操作系统虚拟内存")
    hint = kb._load_profile_hint_text()
    assert "深入掌握操作系统虚拟内存" in hint


def test_config_and_db_snapshot_roundtrip_and_fsrs_and_bandit(client):
    """验证 import-config 还原全量配置、import-db 还原学习数据、FSRS 抗时钟回拨、Bandit 闭环更新与嵌套事务。"""
    from app import db
    from app.learn import exercises, fsrs, learner, planner

    # 1) 嵌套 db.tx()（SAVEPOINT）不崩溃
    with db.tx():
        db.set_setting("tx_outer", "1")
        with db.tx():
            db.set_setting("tx_inner", "2")
    assert db.get_setting("tx_outer") == "1" and db.get_setting("tx_inner") == "2"

    # 2) FSRS 时钟回拨不产生负 elapsed_days
    card = fsrs.new_card("concept", "c_clock", "正面", "背面")
    t1 = datetime.now(timezone.utc)
    fsrs.review(card["id"], 3, now=t1)
    fsrs.review(card["id"], 3, now=t1 - timedelta(days=2))
    logs = db.q("SELECT elapsed_days FROM review_logs WHERE card_id=? ORDER BY rowid DESC", (card["id"],))
    assert logs[0]["elapsed_days"] >= 0.0

    # 3) Bandit 策略随 record_signal 自动更新后验
    chosen = learner.current_strategy("算法")
    before_pulls = next(a["pulls"] for a in learner.bandit_stats("算法") if a["strategy"] == chosen)
    learner.record_signal("quiz_correct", subject="算法")
    after_pulls = next(a["pulls"] for a in learner.bandit_stats("算法") if a["strategy"] == chosen)
    assert after_pulls == before_pulls + 1

    # 4) export-config -> 清空 -> import-config 完整还原 persona / skill / template
    client.post("/api/harness/skills", json={"name": "导出技能A", "trigger": "A", "instructions": "指令A"})
    cfg_exp = client.get("/api/system/export-config").json()
    db.exec("DELETE FROM skills WHERE builtin=0")
    assert not any(s["name"] == "导出技能A" for s in client.get("/api/harness/skills").json())
    assert client.post("/api/system/import-config", json=cfg_exp).status_code == 200
    assert any(s["name"] == "导出技能A" for s in client.get("/api/harness/skills").json())

    # 5) export-db -> 清空 -> import-db 完整还原 goals / question_sets / questions / cards
    planner.create_goal("数据库内核B+树")
    qset = exercises.create_set("B+树小测", description="数据库索引专项")
    q_item = exercises.add_question(qset["id"], "B+树叶子节点为何用链表串联？", answer="便于范围扫描")
    snap = client.get("/api/sync/export-db").json()
    db.exec("DELETE FROM goals")
    db.exec("DELETE FROM questions")
    db.exec("DELETE FROM question_sets")
    db.exec("DELETE FROM review_cards")
    r_imp = client.post("/api/sync/import-db", json=snap)
    assert r_imp.status_code == 200
    assert any(g["title"] == "数据库内核B+树" for g in planner.list_goals())
    assert any(s["id"] == qset["id"] for s in exercises.list_sets())
    assert any(q["id"] == q_item["id"] for q in exercises.list_questions())
    assert len(db.q("SELECT id FROM review_cards")) >= 1


def test_accel_batch_cosine_dimension_validation_and_vault_windows_reserved():
    """C++ accel.batch_cosine 维度不匹配抛 ValueError 而非越界读；vault 拒绝 Windows 保留文件名。"""
    from app import accel
    from app.vault import store

    mat = np.ones((3, 4), dtype=np.float32)
    bad_q = np.ones((8,), dtype=np.float32)
    with pytest.raises(ValueError):
        accel.batch_cosine(mat, bad_q)

    with pytest.raises(ValueError):
        store._norm_rel("CON.md", ".md")
    with pytest.raises(ValueError):
        store._norm_rel("notes/NUL.md", ".md")


def test_wave2_budget_guard_anthropic_cache_write_and_usage_api(client):
    """验证 Wave 2 成本预算防护、Anthropic 1.25x 缓存写入计费、后台付费熔断与 /api/system/usage 字段。"""
    from app import db
    from app.providers import registry
    from app.providers.base import Usage

    # 1) Anthropic cache_write 1.25x 计费正确核算（usage.input 包含 uncached + cached + cache_write）
    llm_anth = registry.LLM({
        "id": "claude_test",
        "provider": "anthropic",
        "model": "claude-3-5-sonnet",
        "price_in": 3.0,
        "price_out": 15.0,
    })
    # 1M uncached ($3.0) + 1M cache_write (1.25*$3.0=$3.75) + 1M output ($15.0) => $21.75
    cost = llm_anth.cost(Usage(input=2_000_000, output=1_000_000, cached=0, cache_write=1_000_000))
    assert abs(cost - 21.75) < 1e-6

    # 2) aux_use_paid_model=False 时后台辅助任务 (title/summarize) 不自动升级到付费云端模型
    saved_m = registry.save_model({
        "name": "PaidCloud",
        "provider": "openai",
        "model": "gpt-4o",
        "base_url": "https://api.openai.com/v1",
        "price_in": 2.5,
        "price_out": 10.0,
        "enabled": 1,
    }, model_id="paid_cloud_m")
    paid_id = saved_m["id"]
    registry.set_route("chat", paid_id)
    registry.set_route("title", "mock")
    registry.set_route("summarize", "mock")
    hs = dict(db.get_setting("harness", {}) or {})
    hs["aux_use_paid_model"] = False
    hs["daily_usd_limit"] = 0.5
    hs["daily_call_limit"] = 10
    db.set_setting("harness", hs)
    assert registry.llm_for("title").id == "mock"
    assert registry.llm_for("summarize").id == "mock"
    assert registry.llm_for("chat").id == paid_id

    # 3) 当日支出超过 daily_usd_limit 时，即使 aux_use_paid_model=True 也会自动熔断后台任务
    hs["aux_use_paid_model"] = True
    db.set_setting("harness", hs)
    assert registry.llm_for("title").id == paid_id
    registry.record_trace(kind="llm", name="title", model_id=paid_id, usage=Usage(1000, 500, 0), cost=0.6)
    budget = registry.get_budget_status()
    assert budget["usd_exceeded"] is True and budget["bg_throttled"] is True
    assert registry.llm_for("title").id == "mock"

    # 4) GET /api/system/usage 返回 today / budget / by_purpose
    r_usage = client.get("/api/system/usage")
    assert r_usage.status_code == 200
    u_data = r_usage.json()
    assert "today" in u_data and "budget" in u_data and "by_purpose" in u_data
    assert u_data["budget"]["usd_exceeded"] is True


def test_wave2_protocol_prompts_expression_and_multilingual_stage(client):
    """验证 feynman/strict_schema_c 协议工具、6 个人格 EN/JA 差异化、学术术语保护与多语学段识别。"""
    from app.harness import expression, prompts, protocol, seed
    from app.learn import learner

    # 1) feynman 保留 load_skill 与 add_to_parking；strict_schema_c 保留 discover_extra_tools
    feyn_names = {t.name for t in protocol.build_protocol_tool_specs("hybrid_bc", mode="feynman")}
    assert "load_skill" in feyn_names and "add_to_parking" in feyn_names
    strict_names = {t.name for t in protocol.build_protocol_tool_specs("strict_schema_c", mode="tutor")}
    assert "discover_extra_tools" in strict_names

    # 2) 英文/日文技能目录本地化，不混入中文指令头
    sk_en, _ = protocol.build_progressive_skill_section(lang_code="en")
    sk_ja, _ = protocol.build_progressive_skill_section(lang_code="ja")
    assert "On-Demand Skill Catalog" in sk_en and "按需技能目录" not in sk_en
    assert "オンデマンド技能カタログ" in sk_ja and "按需技能目录" not in sk_ja

    # 3) 6 个内置人格在 EN / JA 均有不同静态提示词（不再共用同一句）
    hs = seed.settings()
    en_prompts = {
        prompts.build_static(prompts.get_persona(pid), "chat", hs, [], {"language": "en"})
        for pid in ("assistant", "tutor", "professor", "coach", "student", "quizmaster")
    }
    ja_prompts = {
        prompts.build_static(prompts.get_persona(pid), "chat", hs, [], {"language": "ja"})
        for pid in ("assistant", "tutor", "professor", "coach", "student", "quizmaster")
    }
    assert len(en_prompts) == 6
    assert len(ja_prompts) == 6

    # 4) expression.py 不误伤「算法审计 / 模型审计 / 数据审计 / 内部审计」等专业学术复合词
    cleaned, _ = expression.sanitize_learner_text("我们在算法审计和模型审计框架下，对系统做一次内部审计。")
    assert "算法审计" in cleaned and "模型审计" in cleaned and "内部审计" in cleaned

    # 5) learner._detect_stage_key 兼容中英日学段名
    assert learner._detect_stage_key("Undergraduate") == "undergrad"
    assert learner._detect_stage_key("大学院（修士・博士）") == "grad"
    assert learner._detect_stage_key("社会人・実務キャリア") == "career"
    assert learner._detect_stage_key("高校") == "high"


def test_wave2_planner_dedup_today_private_filter_graph_prereq_and_asr_lang(client):
    """验证 recommendations 去重与 kind_label、today 队列过滤 _private、auto_link 仅有序章节加 prereq、ASR 语言参数。"""
    from app.graph import auto_link, graph
    from app.learn import planner
    from app.rag import kb
    from app.vault import store

    # 1) recommendations 去重 + parking 带中文标签「暂存待学」
    from app import db as _db
    c_kalman = asyncio.run(graph.upsert_concept("卡尔曼滤波", subject="控制理论"))
    _db.exec("UPDATE concepts SET mastery=0.2 WHERE id=?", (c_kalman["id"],))
    planner.add_parking("卡尔曼滤波", reason="传感器融合")
    recs = planner.recommendations()
    kalman_recs = [r for r in recs if r["title"].strip().lower() == "卡尔曼滤波"]
    assert len(kalman_recs) == 1
    assert all(r.get("kind_label") for r in recs)

    # 2) /api/learn/today-queue 过滤 _private 笔记
    store.create_note("私密日志", "TOP_SECRET_TODAY_99", folder="_private")
    r_today = client.get("/api/learn/today-queue")
    assert r_today.status_code == 200
    assert "TOP_SECRET_TODAY_99" not in r_today.text
    assert "_private" not in r_today.text

    # 3) sync_kb_to_graph 不为无序文档盲目加 prereq，但为明确章节序号（第1章 -> 第2章）加 prereq
    k1 = kb.create_kb("无序讲义集", "测试")
    asyncio.run(kb.add_document(k1["id"], title="拉普拉斯变换速查", text="内容A"))
    asyncio.run(kb.add_document(k1["id"], title="哈希表碰撞处理", text="内容B"))
    asyncio.run(auto_link.sync_kb_to_graph(k1["id"]))
    n_lap = _db.q1("SELECT id FROM concepts WHERE name=?", ("拉普拉斯变换速查",))
    n_hash = _db.q1("SELECT id FROM concepts WHERE name=?", ("哈希表碰撞处理",))
    assert n_lap and n_hash
    bad_edges = _db.q("SELECT * FROM concept_links WHERE src=? AND dst=? AND type='prereq'", (n_lap["id"], n_hash["id"]))
    assert not bad_edges, "Unnumbered KB docs should NOT get artificial prereq edge"

    k2 = kb.create_kb("线性代数教程", "测试")
    asyncio.run(kb.add_document(k2["id"], title="第1章 矩阵基础", text="内容1"))
    asyncio.run(kb.add_document(k2["id"], title="第2章 行列式", text="内容2"))
    asyncio.run(auto_link.sync_kb_to_graph(k2["id"]))
    n_c1 = _db.q1("SELECT id FROM concepts WHERE name=?", ("第1章 矩阵基础",))
    n_c2 = _db.q1("SELECT id FROM concepts WHERE name=?", ("第2章 行列式",))
    assert n_c1 and n_c2
    good_edges = _db.q("SELECT * FROM concept_links WHERE src=? AND dst=? AND type='prereq'", (n_c1["id"], n_c2["id"]))
    assert len(good_edges) == 1

    # 4) /api/media/asr 接受 language 参数（空音频应返回 400 而非 422 参数校验错误）
    r_asr = client.post(
        "/api/media/asr",
        data={"language": "auto"},
        files={"audio": ("empty.webm", b"", "audio/webm")},
    )
    assert r_asr.status_code == 400


def test_wave3_reranker_api_privacy_and_local_multi_signal(client, monkeypatch):
    """验证 Wave 3 独立 Cross-Encoder Reranker 路由、隐私隔离、SSRF 防护与多信号本地重排。"""
    from app import db
    from app.providers import registry
    from app.providers.base import ProviderError
    from app.rag import kb

    assert "rerank" in registry.TASKS

    # 1) 多信号本地重排：标题+精确短语命中得分严格高于零散弱相关文本
    s_strong = kb.local_rerank_score(
        "红黑树左旋复杂度",
        "红黑树左旋操作仅修改常数个指针，时间复杂度为 O(1)。",
        title="红黑树左旋与旋转操作",
    )
    s_weak = kb.local_rerank_score(
        "红黑树左旋复杂度",
        "二叉树遍历常用于表达树形结构的递归处理方式。",
        title="数据结构简介",
    )
    assert s_strong > s_weak and s_strong > 5.0

    # 2) SSRF 防护：云元数据地址作为 Reranker endpoint 必须被拒绝
    bad_rr = registry.LLM({
        "id": "bad_rr",
        "provider": "openai",
        "model": "bge-reranker",
        "base_url": "http://169.254.169.254/v1",
    })
    with pytest.raises(ProviderError):
        asyncio.run(bad_rr.rerank("test", ["doc1"]))

    # 3) 配置云端 Reranker 时：普通库走 rerank_api，allow_cloud=False 库绝不发送给云端并走 local
    saved_rr = registry.save_model({
        "name": "BGE Reranker",
        "provider": "openai",
        "model": "BAAI/bge-reranker-v2-m3",
        "base_url": "https://api.siliconflow.cn/v1",
        "enabled": 1,
    }, model_id="rr_cloud_test")
    registry.set_route("rerank", saved_rr["id"])

    sent_docs: list[str] = []

    async def fake_rerank(self, query: str, documents: list[str], *, top_n: int | None = None):
        sent_docs.extend(documents)
        # 故意把第二条判高分，验证排序确实按 Reranker 返回结果重排
        return [{"index": i, "score": 9.5 if "DMA" in d else 2.0, "raw_score": 0.95 if "DMA" in d else 0.2} for i, d in enumerate(documents)]

    monkeypatch.setattr(registry.LLM, "rerank", fake_rerank)

    pub_kb = kb.create_kb("公开嵌入式库", "可云端重排", allow_cloud=True)
    priv_kb = kb.create_kb("仅本地隐私库", "禁止云端重排", allow_cloud=False)
    kbs_map = {pub_kb["id"]: pub_kb, priv_kb["id"]: priv_kb}
    cands = [
        {"id": "c1", "source_type": "kb", "kb_id": pub_kb["id"], "title": "GPIO", "text": "GPIO 引脚基础模式", "rrf_score": 0.03},
        {"id": "c2", "source_type": "kb", "kb_id": pub_kb["id"], "title": "DMA 传输", "text": "DMA 控制器直接内存访问减少 CPU 开销", "rrf_score": 0.02},
        {"id": "c3", "source_type": "kb", "kb_id": priv_kb["id"], "title": "机密DMA", "text": "SECRET_LOCAL_ONLY_DMA_999", "rrf_score": 0.025},
    ]
    ranked = asyncio.run(kb._rerank("DMA 直接内存访问", cands, kbs_map))
    assert not any("SECRET_LOCAL_ONLY_DMA_999" in d for d in sent_docs), "allow_cloud=False chunk leaked to cloud reranker!"
    by_id = {r["id"]: r for r in ranked}
    assert by_id["c2"]["rerank_backend"] == "rerank_api" and by_id["c2"]["rerank_score"] == 9.5
    assert by_id["c3"]["rerank_backend"] == "local"
    assert ranked[0]["id"] == "c2"

    # 4) 仅本地模式开启时，llm_for("rerank") 自动退回 mock（不走云端）
    db.set_setting("user_preferences", {"privacy": {"local_only": True}})
    assert registry.llm_for("rerank").id == "mock"


def test_wave3_cpp_accel_portable_abi_and_numerical_parity():
    """验证便携无依赖 C++17 kw_accel.dll（ABI v2）原生加载、数值精度与异常边界安全。"""
    from app import accel

    assert accel.is_native_loaded(), f"kw_accel.dll failed to load: {accel._load_error}"
    assert accel.native_abi_version() >= 2

    # 1) batch_cosine 与 NumPy 精度一致 + NaN/零向量安全处理
    rng = np.random.default_rng(7)
    mat = rng.standard_normal((64, 128)).astype(np.float32)
    q = rng.standard_normal(128).astype(np.float32)
    got = accel.batch_cosine(mat, q)
    expected = (mat @ q) / (np.linalg.norm(mat, axis=1) * np.linalg.norm(q))
    assert np.allclose(got, expected, atol=1e-5)
    zero_scores = accel.batch_cosine(mat, np.zeros(128, dtype=np.float32))
    assert np.all(zero_scores == 0.0)
    nan_q = q.copy()
    nan_q[0] = np.nan
    nan_scores = accel.batch_cosine(mat, nan_q)
    assert np.all(np.isfinite(nan_scores)) and np.all(nan_scores == 0.0)

    # 2) ppr_power 概率分布归一化且收敛
    src = np.array([0, 1, 2, 0], dtype=np.int32)
    dst = np.array([1, 2, 0, 2], dtype=np.int32)
    w = np.array([1.0, 1.0, 1.0, 0.5], dtype=np.float64)
    tp = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    rank = accel.ppr_power(3, src, dst, w, tp, alpha=0.15)
    assert abs(float(rank.sum()) - 1.0) < 1e-6 and rank[0] > rank[1]

    # 3) fsrs_retrievability_batch 精度与 S<=0 / t<=0 边界
    el = np.array([-1.0, 0.0, 10.0, 30.0], dtype=np.float64)
    st = np.array([5.0, 5.0, 10.0, 0.0], dtype=np.float64)
    r_got = accel.fsrs_retrievability_batch(el, st)
    assert abs(r_got[0] - 1.0) < 1e-12
    assert abs(r_got[1] - 1.0) < 1e-12
    assert abs(r_got[2] - (1.0 + 19.0 / 81.0) ** -0.5) < 1e-9
    assert r_got[3] == 0.0

    # 4) UTF-8 Token 估算与参考实现吻合
    sample = "QuickSort 平均复杂度 O(n log n)，最坏情况 O(n^2)。"
    assert accel.fast_count_tokens("") == 0
    assert accel.fast_count_tokens(sample) == accel.py_count_tokens_ref(sample)


def test_wave4_multiphone_persistent_token_revoke_and_full_bidirectional_sync(client):
    """验证多台手机独立配对互不覆盖、持久设备令牌免PIN重连、单独撤销授权，以及笔记删除/闪卡/规则/对话完整双向同步。"""
    from app import db
    from app.learn import fsrs, learner
    from app.vault import store

    # 1) 准备电脑端初始笔记与闪卡
    store.create_note("待删笔记", "旧内容", folder="测试")
    card = fsrs.new_card("concept", "c_sync_fsrs", "什么是TCP三次握手", "SYN / SYN-ACK / ACK")
    info = client.get("/api/sync/info").json()
    pin = info["pin"]
    assert len(pin) == 6

    # 2) 手机 A 首次凭 PIN 同步 -> 签发持久 device_token
    r_a1 = client.post(
        "/api/sync/lan-sync",
        json={
            "device_id": "phone_A_001",
            "device_name": "小米手机A",
            "pin": pin,
            "notes": [{"path": "手机笔记A.md", "content": "# 手机A笔记\n来自手机A", "base_hash": "", "updated_at": "2026-12-10T10:00:00Z"}],
            "deleted_notes": [{"path": "测试/待删笔记.md", "deleted_at": "2099-01-01T00:00:00Z"}],
            "card_reviews": [{"card_id": card["id"], "rating": 3, "reviewed_at": "2026-12-10T12:00:00Z"}],
            "learn_rules": [{"id": "r_mob_1", "category": "专属习惯", "text": "先举嵌入式实例再推公式", "enabled": True}],
            "chat_sessions": [{
                "id": "mob_sess_01",
                "title": "手机直连问DMA",
                "mode": "chat",
                "created": "2026-12-10T11:00:00Z",
                "updated": "2026-12-10T11:05:00Z",
                "messages": [
                    {"id": "m_u1", "role": "user", "content": "DMA双缓冲有什么好处？", "created": "2026-12-10T11:00:01Z"},
                    {"id": "m_a1", "role": "assistant", "content": "可实现乒乓传输避免数据覆盖。", "created": "2026-12-10T11:00:05Z"},
                ],
            }],
        },
    )
    assert r_a1.status_code == 200
    d_a1 = r_a1.json()
    tok_a = d_a1.get("device_token", "")
    assert tok_a.startswith("kwdev_")
    assert d_a1["device_id"] == "phone_A_001"
    # 验证全量双向合并已生效
    assert store.read_note("手机笔记A.md") is not None
    assert store.read_note("测试/待删笔记.md") is None
    c_row = db.q1("SELECT reps, last_review FROM review_cards WHERE id=?", (card["id"],))
    assert c_row and int(c_row["reps"]) >= 1
    assert any(r.get("id") == "r_mob_1" for r in ((learner.get_profile().get("prefs") or {}).get("rules") or []))
    s_row = db.q1("SELECT id, title FROM sessions WHERE id=?", ("mob_sess_01",))
    assert s_row and s_row["title"] == "手机直连问DMA"
    assert len(db.q("SELECT id FROM messages WHERE session_id=?", ("mob_sess_01",))) == 2
    assert any(s["id"] == "mob_sess_01" for s in (d_a1["bundle"].get("chat_sessions") or []))

    # 3) 手机 B 同样凭 PIN 配对 -> 两台手机独立共存，互不覆盖
    r_b1 = client.post(
        "/api/sync/lan-sync",
        json={"device_id": "phone_B_002", "device_name": "华为平板B", "pin": pin},
    )
    assert r_b1.status_code == 200
    tok_b = r_b1.json().get("device_token", "")
    assert tok_b.startswith("kwdev_") and tok_b != tok_a

    devs = client.get("/api/sync/devices").json()["devices"]
    dev_ids = {d["device_id"] for d in devs}
    assert "phone_A_001" in dev_ids and "phone_B_002" in dev_ids

    # 4) 轮换 6 位 PIN 后，手机 A 仍可凭持久 device_token 免 PIN 一键同步
    client.post("/api/sync/rotate-pin")
    r_a2 = client.post(
        "/api/sync/lan-sync",
        headers={"X-Device-Token": tok_a},
        json={"device_id": "phone_A_001", "device_name": "小米手机A"},
    )
    assert r_a2.status_code == 200

    # 5) 撤销手机 A 授权后，手机 A 被拒，但手机 B 依然可用
    r_rev = client.post("/api/sync/devices/phone_A_001/revoke")
    assert r_rev.status_code == 200
    assert "phone_A_001" not in {d["device_id"] for d in r_rev.json()["devices"]}
    r_a_denied = client.post(
        "/api/sync/lan-sync",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"device_id": "phone_A_001"},
    )
    assert r_a_denied.status_code == 401
    r_b_ok = client.post(
        "/api/sync/lan-sync",
        headers={"X-Device-Token": tok_b},
        json={"device_id": "phone_B_002"},
    )
    assert r_b_ok.status_code == 200


def test_sync_v4_roundtrip_preferences_plan_graph_and_chats(client):
    """验证 v4 同步包完整双向同步：学段/专业/外观设置、学习计划与勾选进度、目标、知识图谱、对话记录。"""
    import time
    from app import db
    from app.learn import learner, planner

    # 1) 电脑端写入专业/学段设置、知识节点、学习目标、今日计划和对话消息
    pc_ts = int(time.time() * 1000)
    r_pref = client.put(
        "/api/system/preferences",
        json={
            "profile": {
                "display_name": "嵌入式小王",
                "stage": "大学本科",
                "grade": "大三",
                "major": "电子与嵌入式",
                "learning_tracks": ["RTOS", "数字信号处理"],
                "daily_minutes": 75,
                "onboarded": True,
            },
            "appearance": {"theme": "dark", "palette": "indigo"},
            "profile_updated_at": pc_ts,
            "appearance_updated_at": pc_ts,
        },
    )
    assert r_pref.status_code == 200
    assert r_pref.json().get("profile_updated_at") == pc_ts

    learner.update_profile({
        "name": "嵌入式小王",
        "stage": "大学本科",
        "grade": "大三",
        "major": "电子与嵌入式",
        "daily_minutes": 75,
    })

    # 写入知识概念与边
    now = db.now()
    db.insert(
        "concepts",
        {
            "id": "c_dma_sync",
            "name": "DMA 直接内存访问",
            "subject": "电子与嵌入式",
            "kind": "concept",
            "summary": "外设与内存高速搬运机制",
            "status": "learning",
            "mastery": 0.4,
            "importance": 0.9,
            "created": now,
            "updated": now,
        },
        replace=True,
    )
    db.insert(
        "concepts",
        {
            "id": "c_irq_sync",
            "name": "NVIC 中断优先级",
            "subject": "电子与嵌入式",
            "kind": "concept",
            "summary": "抢占优先级与子优先级",
            "status": "new",
            "mastery": 0.1,
            "importance": 0.8,
            "created": now,
            "updated": now,
        },
        replace=True,
    )
    db.insert(
        "concept_links",
        {
            "id": "cl_dma_irq",
            "src": "c_irq_sync",
            "dst": "c_dma_sync",
            "type": "prereq",
            "reason": "理解传输完成中断前需先掌握 NVIC",
            "confirmed": 1,
            "origin": "user",
            "confidence": 0.95,
            "created": now,
        },
        replace=True,
    )

    # 写入目标并生成今日计划
    goal = planner.create_goal("精通 STM32 外设与中断", target_date="2027-06-01", daily_minutes=75, concepts=["c_dma_sync", "c_irq_sync"])
    pc_plan = planner.daily_plan(regenerate=True)
    assert len(pc_plan.get("blocks") or []) >= 1

    # 写入电脑端对话与消息
    db.insert(
        "sessions",
        {
            "id": "pc_sess_v4",
            "title": "DMA 环形缓冲实战",
            "mode": "tutor",
            "topic": "DMA",
            "summary": "讨论串口空闲中断配合 DMA",
            "created": now,
            "updated": now,
            "archived": 0,
            "pinned": 1,
            "ended": 0,
        },
        replace=True,
    )
    db.insert(
        "messages",
        {"id": "pc_m1", "session_id": "pc_sess_v4", "role": "user", "content": "DMA 半传输中断有什么用？", "created": now, "hidden": 0},
        replace=True,
    )
    db.insert(
        "messages",
        {"id": "pc_m2", "session_id": "pc_sess_v4", "role": "assistant", "content": "配合双缓冲可在搬运前半段时并行处理后半段。", "created": now, "hidden": 0},
        replace=True,
    )

    # 2) 手机端拉取同步包 -> 验证完整包含 preferences / learn.plan / goals / graph / chat_sessions
    pin = client.get("/api/sync/info").json()["pin"]
    r_pull = client.post(
        "/api/sync/lan-sync",
        json={"device_id": "phone_v4_test", "device_name": "测试手机V4", "pin": pin},
    )
    assert r_pull.status_code == 200
    body = r_pull.json()
    b = body["bundle"]
    assert b["format"] == "knowweave-sync-v4"
    assert b["user_preferences"]["profile"]["major"] == "电子与嵌入式"
    assert b["user_preferences"]["profile"]["stage"] == "大学本科"
    assert b["user_preferences"]["profile"]["grade"] == "大三"
    assert b["user_preferences"]["profile"]["daily_minutes"] == 75
    assert b["user_preferences"]["appearance"]["theme"] == "dark"
    assert len(b["learn"]["plan"]["blocks"]) >= 1
    assert any(g["id"] == goal["id"] for g in b["learn"]["goals"])
    assert b["learn"]["adaptive_home"] is not None
    assert any(n["id"] == "c_dma_sync" for n in b["graph"]["nodes"])
    assert any(e["id"] == "cl_dma_irq" for e in b["graph"]["edges"])
    pc_sess_out = next((s for s in b["chat_sessions"] if s["id"] == "pc_sess_v4"), None)
    assert pc_sess_out is not None and len(pc_sess_out["messages"]) == 2
    assert body["counts"]["chat_sessions"] >= 1

    # 3) 手机端修改专业/外观、离线新增目标、勾选第 0 个今日计划块、新增对话 -> 推回电脑端验证合并
    newer_ts = pc_ts + 5000
    r_push = client.post(
        "/api/sync/lan-sync",
        headers={"X-Device-Token": body["device_token"]},
        json={
            "device_id": "phone_v4_test",
            "user_preferences": {
                "profile": {
                    "display_name": "嵌入式小王",
                    "stage": "研究生",
                    "grade": "研一",
                    "major": "机器人与嵌入式",
                    "daily_minutes": 90,
                },
                "appearance": {"theme": "light"},
                "profile_updated_at": newer_ts,
                "appearance_updated_at": newer_ts,
            },
            "goals": [
                {"id": "mob_goal_99", "title": "手写极简 RTOS 调度器", "daily_minutes": 45, "concepts": ["c_irq_sync"], "active": 1}
            ],
            "plan_completions": [
                {"index": 0, "done": True}
            ],
            "chat_sessions": [
                {
                    "id": "mob_sess_v4",
                    "title": "手机离线问中断嵌套",
                    "mode": "chat",
                    "messages": [
                        {"id": "mob_m1", "role": "user", "content": "PendSV 为什么设为最低优先级？"},
                        {"id": "mob_m2", "role": "assistant", "content": "避免打断高优先级硬件外设中断。"},
                    ],
                }
            ],
        },
    )
    assert r_push.status_code == 200
    b2 = r_push.json()["bundle"]

    # 验证电脑端数据库已合并手机改动
    merged_prefs = client.get("/api/system/preferences").json()
    assert merged_prefs["profile"]["stage"] == "研究生"
    assert merged_prefs["profile"]["major"] == "机器人与嵌入式"
    assert merged_prefs["profile"]["daily_minutes"] == 90
    assert merged_prefs["appearance"]["theme"] == "light"
    assert learner.get_profile()["major"] == "机器人与嵌入式"
    assert any(g["id"] == "mob_goal_99" for g in planner.list_goals())
    updated_plan = planner.daily_plan()
    assert updated_plan["blocks"][0]["done"] is True
    assert b2["learn"]["plan"]["blocks"][0]["done"] is True
    assert any(s["id"] == "mob_sess_v4" and len(s["messages"]) == 2 for s in b2["chat_sessions"])


def test_project_workspace_cobuild_tools_and_checkpoints(client, tmp_path):
    """验证单会话工程项目模式绑定、安全边界、检索/阅读/局部修改、检查点撤回、只读教学模式与受控校验命令。"""
    import os
    from app.harness import checkpoints, project_workspace

    # 构造临时项目目录
    proj_dir = tmp_path / "demo_stm32_proj"
    (proj_dir / "src").mkdir(parents=True)
    (proj_dir / "node_modules" / "pkg").mkdir(parents=True)
    (proj_dir / "node_modules" / "pkg" / "ignored.js").write_text("should be ignored", encoding="utf-8")
    (proj_dir / "src" / "main.py").write_text(
        "def add(a, b):\n    return a - b  # intentional bug\n\nif __name__ == '__main__':\n    print(add(2, 3))\n",
        encoding="utf-8",
    )
    (proj_dir / "README.md").write_text("# Demo Project\n", encoding="utf-8")

    # 创建单会话工程项目模式对话（取消全局共享绑定）
    proj_sess = client.post("/api/chat/sessions", json={"title": "STM32 协作", "mode": "project"}).json()
    sid = proj_sess["id"]

    # 1) 拒绝无 session_id 全局绑定，以及拒绝绑定系统根目录 / 盘符根
    assert client.put("/api/harness/project", json={"root_path": str(proj_dir), "teach_mode": "co_build"}).status_code == 400
    bad_root = "C:\\" if os.name == "nt" else "/"
    r_bad = client.put("/api/harness/project", json={"session_id": sid, "root_path": bad_root, "teach_mode": "co_build"})
    assert r_bad.status_code == 400

    # 2) 绑定项目到指定工程会话并验证目录树过滤 node_modules
    r_bind = client.put("/api/harness/project", json={"session_id": sid, "root_path": str(proj_dir), "teach_mode": "co_build"})
    assert r_bind.status_code == 200
    st = r_bind.json()
    assert st["bound"] is True
    assert st["project"]["name"] == "demo_stm32_proj"
    assert st["project"]["teach_mode"] == "co_build"

    tree = client.get(f"/api/harness/project/tree?session_id={sid}").json()
    paths = [f["path"] for f in tree["files"]]
    assert "src/main.py" in paths
    assert not any("node_modules" in p for p in paths)

    # 3) 搜索、按行读取与防越界
    s_res = client.get(f"/api/harness/project/search?session_id={sid}&q=intentional+bug").json()
    assert len(s_res["matches"]) == 1
    assert s_res["matches"][0]["path"] == "src/main.py"
    assert s_res["matches"][0]["line"] == 2

    f_res = client.get(f"/api/harness/project/file?session_id={sid}&path=src/main.py&start_line=1&end_line=3").json()
    assert "return a - b" in f_res["content"]
    assert client.get(f"/api/harness/project/file?session_id={sid}&path=../secret.txt").status_code == 400

    # 4) 边做边教上下文块注入（仅限该工程会话）
    ctx_blk = project_workspace.build_project_context_block(sid)
    assert "<active_project>" in ctx_blk and "边做边教" in ctx_blk and "src/main.py" in ctx_blk
    assert project_workspace.build_project_context_block(None) == ""

    # 5) 精准修改 + 运行验证 + 检查点一键撤回
    run_id = "run_proj_test_1"
    edit_res = project_workspace.edit_project_file(
        "src/main.py",
        target="    return a - b  # intentional bug",
        replacement="    return a + b",
        run_id=run_id,
        session_id=sid,
    )
    assert "-    return a - b" in edit_res["diff"]
    assert "+    return a + b" in edit_res["diff"]

    chk = project_workspace.run_project_check("python src/main.py", session_id=sid)
    assert chk["ok"] is True
    assert "5" in chk["stdout"]

    rev = checkpoints.revert_run(run_id)
    assert rev["ok"] is True
    assert "src/main.py" in rev["restored"]
    assert "return a - b" in (proj_dir / "src" / "main.py").read_text(encoding="utf-8")

    # 6) 切换为只看只教模式 -> 禁止直接改文件
    client.put("/api/harness/project", json={"session_id": sid, "teach_mode": "explain_only"})
    try:
        project_workspace.edit_project_file("src/main.py", content="blocked", session_id=sid)
        assert False, "explain_only should block edit_project_file"
    except PermissionError:
        pass

    # 7) 断开绑定
    r_unbind = client.delete(f"/api/harness/project?session_id={sid}")
    assert r_unbind.status_code == 200 and r_unbind.json()["bound"] is False


def test_kb_refresh_and_sync_rich_kb_and_graph(client):
    """验证参考库刷新接口、同步包 chunk_count 与带 source_kind/subjects 的知识图谱导出。"""
    from app.vault import store
    from app.rag import kb as kb_mod

    store.write_note("电子/SPI总线.md", "# SPI 总线\n四线制全双工同步串行接口：SCK、MOSI、MISO、CS。", origin="user")
    r_from = client.post("/api/kb/from-notes", json={})
    assert r_from.status_code == 200

    # 新建一篇笔记后点刷新 -> 应自动补齐进「我的笔记知识库」
    store.write_note("电子/I2C上拉电阻.md", "# I2C 上拉电阻\n开漏输出需要 4.7k 上拉电阻维持高电平。", origin="user")
    r_ref = client.post("/api/kb/refresh", json={})
    assert r_ref.status_code == 200
    ref_body = r_ref.json()
    assert ref_body["ok"] is True
    assert ref_body["notes_synced"] >= 1
    assert ref_body["doc_count"] >= 2

    # 验证同步包导出 kbs、kb_docs.chunk_count 以及带 subjects 的 graph
    pin = client.get("/api/sync/info").json()["pin"]
    r_sync = client.post("/api/sync/lan-sync", json={"device_id": "phone_kb_check", "pin": pin})
    assert r_sync.status_code == 200
    b = r_sync.json()["bundle"]
    assert len(b.get("kbs") or []) >= 1
    assert any(int(d.get("chunk_count") or 0) >= 1 for d in (b.get("kb_docs") or []))
    assert isinstance(b.get("graph", {}).get("subjects"), list)
    assert isinstance(b.get("graph", {}).get("links"), list)





