"""Ticket 06: 云端与包月套餐首屏引导、一键验活、预算双轨闸门与后台本地模型绝对禁用锁。"""
from __future__ import annotations

import socket
import httpx
import pytest


# =====================================================================
# Slice 1: 空配置冷启动离线演示态识别 & 一键验活精准识别 401/403 失效密钥
# =====================================================================
def test_cold_start_reports_offline_demo_mode_and_presets_billing_tracks(client):
    """空配置冷启动时，GET /api/system/models 明确标识 demo_mode=True 与 offline_demo，且预置目录区分包月套餐轨与按量轨。"""
    r = client.get("/api/system/models")
    assert r.status_code == 200
    data = r.json()
    assert data["demo_mode"] is True
    assert data["mode_label"] == "offline_demo"

    presets = data["presets"]
    plan_presets = [p for p in presets if "Token Plan" in p["name"] or "Coding Plan" in p["name"]]
    payg_presets = [p for p in presets if "DeepSeek" in p["name"] or "按量" in p["name"]]
    assert plan_presets and all(p.get("billing_mode") == "subscription" for p in plan_presets)
    assert payg_presets and all(p.get("billing_mode") == "payg" for p in payg_presets)

    # 所有七大一级目的地核心只读接口在空库冷启动下必须全部 200 零报错
    for ep in (
        "/api/learn/plan",
        "/api/learn/recommendations",
        "/api/chat/sessions",
        "/api/notes/list",
        "/api/graph/concepts",
        "/api/learn/sets",
        "/api/media/lessons",
        "/api/system/models",
        "/api/system/preferences",
    ):
        resp = client.get(ep)
        assert resp.status_code == 200, f"Cold-start endpoint {ep} failed: {resp.status_code} {resp.text}"


def test_one_click_health_check_detects_401_403_invalid_keys_skips_local_and_persists(client, monkeypatch):
    """一键验活可并发探测多个云端账号：准确识别 401/403 失效密钥、默认不唤醒本地 Ollama、脱敏缓存结果并在换密后自动清除失效标记。"""
    from app.providers import registry

    # 注册 4 个模型：1) 健康云端 2) 401 失效密钥 3) 403 无权密钥 4) 本机 Ollama（未启用验活）
    m_ok = registry.save_model({
        "name": "DeepSeek OK",
        "provider": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "api_key": "sk-good-key-111111",
    })
    m_401 = registry.save_model({
        "name": "Bailian Expired",
        "provider": "openai",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "api_key": "sk-expired-401-secret",
    })
    m_403 = registry.save_model({
        "name": "Anthropic Forbidden",
        "provider": "anthropic",
        "base_url": "https://api.anthropic.com",
        "model": "claude-3-7-sonnet",
        "api_key": "sk-ant-forbidden-403",
    })
    m_local = registry.save_model({
        "name": "Local Ollama",
        "provider": "openai",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
    })

    def fake_dns(host, port, *a, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_dns)

    probed_urls: list[str] = []

    async def fake_get(self, url, *a, **kw):
        s_url = str(url)
        probed_urls.append(s_url)
        req = httpx.Request("GET", s_url)
        if "127.0.0.1" in s_url or "localhost" in s_url or ":11434" in s_url:
            raise AssertionError(f"Default health-check must NOT wake local Ollama: {s_url}")
        if "deepseek.com" in s_url:
            return httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]}, request=req)
        if "dashscope.aliyuncs.com" in s_url:
            return httpx.Response(401, text='{"error":"Invalid API-key sk-expired-401-secret"}', request=req)
        if "api.anthropic.com" in s_url:
            return httpx.Response(403, text='{"error":"Forbidden key sk-ant-forbidden-403"}', request=req)
        return httpx.Response(200, json={"data": []}, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    res = client.post("/api/system/models/health-check", json={})
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["healthy_count"] == 1
    assert body["invalid_key_count"] == 2
    assert body["skipped_local_count"] == 1
    assert not any("11434" in u or "127.0.0.1" in u for u in probed_urls)

    by_id = {r["model_id"]: r for r in body["results"]}
    assert by_id[m_ok["id"]]["ok"] is True
    assert by_id[m_ok["id"]]["status"] == "healthy"
    assert by_id[m_ok["id"]]["auth_invalid"] is False

    assert by_id[m_401["id"]]["ok"] is False
    assert by_id[m_401["id"]]["status"] == "auth_invalid"
    assert by_id[m_401["id"]]["http_status"] == 401
    assert by_id[m_401["id"]]["auth_invalid"] is True
    assert "sk-expired-401-secret" not in (by_id[m_401["id"]].get("error") or "")

    assert by_id[m_403["id"]]["ok"] is False
    assert by_id[m_403["id"]]["status"] == "auth_invalid"
    assert by_id[m_403["id"]]["http_status"] == 403
    assert by_id[m_403["id"]]["auth_invalid"] is True
    assert "sk-ant-forbidden-403" not in (by_id[m_403["id"]].get("error") or "")

    assert by_id[m_local["id"]]["status"] == "skipped_local"

    # 持久化：刷新 GET /api/system/models 时保留失效高亮状态（且绝不泄漏密钥）
    m_list = client.get("/api/system/models").json()["models"]
    m_map = {m["id"]: m for m in m_list}
    assert m_map[m_401["id"]]["health"]["auth_invalid"] is True
    assert m_map[m_401["id"]]["health"]["http_status"] == 401
    assert m_map[m_403["id"]]["health"]["http_status"] == 403
    assert m_map[m_ok["id"]]["health"]["ok"] is True

    # 更新失效模型的密钥后，旧的 auth_invalid 缓存自动清除
    upd = client.put(f"/api/system/models/{m_401['id']}", json={"api_key": "sk-brand-new-valid-key"})
    assert upd.status_code == 200
    m_list2 = client.get("/api/system/models").json()["models"]
    m_map2 = {m["id"]: m for m in m_list2}
    assert not (m_map2[m_401["id"]].get("health") or {}).get("auth_invalid")


# =====================================================================
# Slice 2: 预算双轨闸门 —— 包月/免费配额轨（次数与 Token 上限熔断，零虚构美元账）
# =====================================================================
def test_subscription_quota_track_enforces_call_and_token_limits_without_fake_usd(client, monkeypatch):
    """包月轨模型按每日次数与 Token 额度熔断并展示进度，严禁展示或累计虚构美元开销。"""
    import asyncio
    from app.providers import registry
    from app.providers.base import ChatResult, Message, ProviderError, Usage

    sub_m = registry.save_model({
        "name": "Zhipu Coding Plan GLM",
        "provider": "openai",
        "base_url": "https://open.bigmodel.cn/api/coding/paas/v4",
        "model": "glm-4.5-air",
        "api_key": "sk-coding-plan-key",
        "price_in": 5.0,  # 即使误填了单价，包月轨也绝不能造假美元开销
        "price_out": 15.0,
    })
    assert sub_m["id"]
    models_map = {m["id"]: m for m in client.get("/api/system/models").json()["models"]}
    assert models_map[sub_m["id"]]["billing_mode"] == "subscription"
    assert models_map[sub_m["id"]]["billing_track"] == "quota"
    registry.set_route("chat", sub_m["id"])

    # 非法负数或布尔值配置必须返回 422（不静默钳位）
    bad_r = client.put("/api/system/budget", json={"subscription_daily_call_limit": -1})
    assert bad_r.status_code == 422
    bad_b = client.put("/api/system/budget", json={"subscription_daily_token_limit": True})
    assert bad_b.status_code == 422

    # 配置包月轨上限：每日 2 次、Token 上限 5000
    cfg_r = client.put("/api/system/budget", json={
        "subscription_daily_call_limit": 2,
        "subscription_daily_token_limit": 5000,
    })
    assert cfg_r.status_code == 200
    assert cfg_r.json()["config"]["subscription_daily_call_limit"] == 2
    assert cfg_r.json()["config"]["subscription_daily_token_limit"] == 5000

    upstream_calls = []

    async def fake_complete(self, req):
        upstream_calls.append(req.purpose or "chat")
        return ChatResult(text="你好", tool_calls=[], usage=Usage(input=300, output=150, cached=0), stop_reason="stop")

    monkeypatch.setattr("app.providers.openai_compat.OpenAICompatProvider.complete", fake_complete)

    llm = registry.llm_for("chat")
    assert llm.id == sub_m["id"]

    # 第 1、2 次调用正常通过
    asyncio.run(llm.complete([Message("user", "第一问")], purpose="chat"))
    st1 = client.get("/api/system/budget").json()["status"]
    assert st1["subscription"]["show_usd"] is False
    assert st1["subscription"]["calls"] == 1
    assert st1["subscription"]["call_limit"] == 2
    assert abs(st1["subscription"]["call_ratio"] - 0.5) < 1e-6
    assert st1["subscription"]["tokens"] == 450
    assert st1["subscription"]["exceeded"] is False
    assert st1["payg"]["cost"] == 0.0
    assert st1["today_cost"] == 0.0

    asyncio.run(llm.complete([Message("user", "第二问")], purpose="chat"))
    st2 = client.get("/api/system/budget").json()["status"]
    assert st2["subscription"]["calls"] == 2
    assert st2["subscription"]["tokens"] == 900
    assert st2["subscription"]["calls_exceeded"] is True
    assert st2["subscription"]["exceeded"] is True
    assert st2["subscription"]["reason"] == "call_limit"
    assert st2["today_cost"] == 0.0

    # 第 3 次调用触发次数熔断：抛出 BudgetExceededError 且上游请求数严格保持 2
    with pytest.raises(registry.BudgetExceededError) as exc_info:
        asyncio.run(llm.complete([Message("user", "第三问")], purpose="chat"))
    assert isinstance(exc_info.value, ProviderError)
    assert len(upstream_calls) == 2
    # 后台辅助任务同步自动熔断到 mock
    assert registry.llm_for("title").id == "mock"
    assert registry.llm_for("summarize").id == "mock"

    # 放开次数上限（0=不限），改测 Token 配额上限（900 已用，设 1000，再跑一次 +450=1350 -> 触发 Token 熔断）
    cfg_tok = client.put("/api/system/budget", json={
        "subscription_daily_call_limit": 0,
        "subscription_daily_token_limit": 1000,
    })
    assert cfg_tok.status_code == 200
    assert cfg_tok.json()["status"]["subscription"]["exceeded"] is False

    asyncio.run(llm.complete([Message("user", "放开后一问")], purpose="chat"))
    assert len(upstream_calls) == 3
    st3 = client.get("/api/system/budget").json()["status"]
    assert st3["subscription"]["tokens"] == 1350
    assert st3["subscription"]["tokens_exceeded"] is True
    assert st3["subscription"]["exceeded"] is True
    assert st3["subscription"]["reason"] == "token_limit"
    assert st3["subscription"]["show_usd"] is False
    assert st3["today_cost"] == 0.0

    with pytest.raises(registry.BudgetExceededError):
        asyncio.run(llm.complete([Message("user", "超 Token 限额")], purpose="chat"))
    assert len(upstream_calls) == 3


# =====================================================================
# Slice 3: 预算双轨闸门 —— 按量轨可编辑参考单价（主对话+摘要+记忆+嵌入+重排）、
#          跨轨隔离、agent 错误透传与 rollover_hour 准时清零重算
# =====================================================================
def test_payg_editable_pricing_aggregates_all_calls_breaks_at_redline_and_resets_at_rollover(client, monkeypatch):
    """按量轨按用户可编辑参考单价汇总主对话/摘要/记忆/嵌入/重排，跨红线熔断且不牵连包月轨，越过 rollover_hour 准时清零重算。"""
    import asyncio
    from datetime import datetime, timedelta, timezone
    from app import config
    from app.harness import agent, sessions
    from app.providers import registry
    from app.providers.base import ChatResult, Message, Usage

    tz_plus8 = timezone(timedelta(hours=8))
    cur_clock = [datetime(2026, 12, 14, 3, 55, 0, tzinfo=tz_plus8)]
    monkeypatch.setattr(config, "local_now", lambda: cur_clock[0], raising=False)
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))])

    # 设定切日时间为 04:00（当前 03:55 属于逻辑日 2026-12-13）
    r_rh = client.put("/api/system/preferences", json={"sprint_config": {"rollover_hour": 4}})
    assert r_rh.status_code == 200

    # 注册按量轨主模型 + 嵌入模型 + 重排模型，以及一个包月轨模型用于验证双轨互不牵连
    m_payg = registry.save_model({
        "name": "DeepSeek PAYG",
        "provider": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "api_key": "sk-payg-chat",
    })
    m_embed = registry.save_model({
        "name": "SiliconFlow Embed",
        "provider": "openai",
        "base_url": "https://api.siliconflow.cn/v1",
        "model": "bge-m3",
        "api_key": "sk-payg-embed",
    })
    m_rerank = registry.save_model({
        "name": "SiliconFlow Rerank",
        "provider": "openai",
        "base_url": "https://api.siliconflow.cn/v1",
        "model": "bge-reranker-v2-m3",
        "api_key": "sk-payg-rerank",
    })
    m_sub = registry.save_model({
        "name": "Bailian Token Plan",
        "provider": "openai",
        "base_url": "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "api_key": "sk-sub-plan",
    })
    for t in ("chat", "tutor", "summarize", "memory"):
        registry.set_route(t, m_payg["id"])
    registry.set_route("embed", m_embed["id"])
    registry.set_route("rerank", m_rerank["id"])

    # 用户自主编辑参考单价并设置每日金额红线 $0.05
    # deepseek-chat: $10/1M in, $20/1M out => (1000 in + 500 out) = $0.01 + $0.01 = $0.02
    # bge-m3 embed: $5/1M => 1000 tokens = $0.005
    # bge-reranker-v2-m3 rerank: $10/1M => 500 tokens = $0.005
    r_bud = client.put("/api/system/budget", json={
        "payg_daily_usd_limit": 0.05,
        "subscription_daily_call_limit": 10,
        "price_table": {
            "deepseek-chat": {"label": "DeepSeek Chat Custom", "price_in": 10.0, "price_out": 20.0},
            "bge-m3": {"label": "BGE-M3 Custom", "price_in": 5.0, "price_out": 0.0, "price_embed": 5.0},
            "bge-reranker-v2-m3": {"label": "BGE Reranker Custom", "price_in": 10.0, "price_out": 0.0, "price_rerank": 10.0},
        },
    })
    assert r_bud.status_code == 200

    upstream_log: list[tuple[str, str]] = []

    async def fake_complete(self, req):
        upstream_log.append(("complete", f"{self.model['id']}:{req.purpose}"))
        return ChatResult(text="ok", tool_calls=[], usage=Usage(input=1000, output=500, cached=0), stop_reason="stop")

    async def fake_post(self, url, *a, **kw):
        s_url = str(url)
        upstream_log.append(("post", s_url))
        req = httpx.Request("POST", s_url)
        if s_url.endswith("/embeddings"):
            return httpx.Response(
                200,
                json={"data": [{"index": 0, "embedding": [0.1, 0.2, 0.3]}], "usage": {"prompt_tokens": 1000}},
                request=req,
            )
        if s_url.endswith("/rerank"):
            return httpx.Response(
                200,
                json={"results": [{"index": 0, "relevance_score": 0.92}], "usage": {"total_tokens": 500}},
                request=req,
            )
        raise AssertionError(f"Unexpected POST: {s_url}")

    monkeypatch.setattr("app.providers.openai_compat.OpenAICompatProvider.complete", fake_complete)
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    # 1) 主对话 ($0.02) + 摘要 ($0.02) + 嵌入 ($0.005) + 重排 ($0.005) = 精准 $0.0500 -> 触达红线
    asyncio.run(registry.llm_for("chat").complete([Message("user", "主对话")], purpose="chat"))
    asyncio.run(registry.llm_for("summarize").complete([Message("user", "摘要")], purpose="summarize"))
    asyncio.run(registry.llm_for("embed").embed(["向量化文本"]))
    # 先验证记忆调用也可记账（先在未超红线前记一笔小额或直接检验 4 类后再跨线）
    st_mid = client.get("/api/system/budget").json()["status"]
    assert st_mid["logical_date"] == "2026-12-13"
    assert abs(st_mid["payg"]["cost"] - 0.045) < 1e-6
    assert st_mid["payg"]["exceeded"] is False

    # 记忆调用（自定义小 usage: 200 in + 100 out => $0.004，总计 $0.049，未熔断）
    async def fake_complete_small(self, req):
        upstream_log.append(("complete", f"{self.model['id']}:{req.purpose}"))
        return ChatResult(text='{"summary":"ok"}', tool_calls=[], usage=Usage(input=200, output=100, cached=0), stop_reason="stop")

    monkeypatch.setattr("app.providers.openai_compat.OpenAICompatProvider.complete", fake_complete_small)
    asyncio.run(registry.llm_for("memory").complete([Message("user", "记忆整理")], purpose="memory"))
    st_pre = client.get("/api/system/budget").json()["status"]
    assert abs(st_pre["payg"]["cost"] - 0.049) < 1e-6
    assert st_pre["payg"]["exceeded"] is False

    # 重排调用 ($0.005 => 总计 $0.054 >= $0.05 跨过金额红线！)
    asyncio.run(registry.llm_for("rerank").rerank("傅里叶", ["傅里叶级数定义"]))
    st_trip = client.get("/api/system/budget").json()["status"]
    assert st_trip["payg"]["exceeded"] is True
    assert abs(st_trip["payg"]["cost"] - 0.054) < 1e-6
    bk = st_trip["payg"]["breakdown"]
    assert bk["chat"]["calls"] == 1 and abs(bk["chat"]["cost"] - 0.02) < 1e-6
    assert bk["summarize"]["calls"] == 1 and abs(bk["summarize"]["cost"] - 0.02) < 1e-6
    assert bk["memory"]["calls"] == 1 and abs(bk["memory"]["cost"] - 0.004) < 1e-6
    assert bk["embed"]["calls"] == 1 and abs(bk["embed"]["cost"] - 0.005) < 1e-6
    assert bk["rerank"]["calls"] == 1 and abs(bk["rerank"]["cost"] - 0.005) < 1e-6

    calls_before_block = len(upstream_log)
    # 熔断生效：按量轨直接调用抛 BudgetExceededError（0 上游请求），后台辅助路由全部退回 mock
    with pytest.raises(registry.BudgetExceededError):
        asyncio.run(registry.llm_for("chat").complete([Message("user", "应被拦截")], purpose="chat"))
    assert len(upstream_log) == calls_before_block
    assert registry.llm_for("summarize").id == "mock"
    assert registry.llm_for("memory").id == "mock"
    assert registry.llm_for("embed").id == "mock"
    assert registry.llm_for("rerank").id == "mock"

    # agent.run_turn 遇到预算熔断时优雅透出 BudgetExceededError 事件（retryable=False，不崩栈）
    sess = sessions.create_session(title="预算测试", mode="chat", model_id=m_payg["id"])
    async def _collect_turn():
        evs = []
        async for ev in agent.run_turn(sess["id"], "请解释拉普拉斯变换"):
            evs.append(ev)
        return evs

    turn_evs = asyncio.run(_collect_turn())
    err_evs = [e for e in turn_evs if e.get("type") == "error"]
    assert err_evs and err_evs[0].get("error_type") == "BudgetExceededError"
    assert err_evs[0].get("retryable") is False
    assert err_evs[0].get("budget_track") == "payg"
    assert len(upstream_log) == calls_before_block

    # 双轨互不牵连：按量轨熔断时，包月轨模型仍可正常调用且不计美元
    asyncio.run(registry.llm_by_id(m_sub["id"], "chat").complete([Message("user", "包月仍可用")], purpose="chat"))
    assert len(upstream_log) == calls_before_block + 1
    assert client.get("/api/system/budget").json()["status"]["subscription"]["calls"] == 1

    # 2) 时钟跨过切日时间 rollover_hour=4（03:55 -> 04:05）：逻辑日切到 2026-12-14，双轨准时清零重算并解除熔断！
    cur_clock[0] = datetime(2026, 12, 14, 4, 5, 0, tzinfo=tz_plus8)
    st_reset = client.get("/api/system/budget").json()["status"]
    assert st_reset["logical_date"] == "2026-12-14"
    assert st_reset["rollover_hour"] == 4
    assert st_reset["payg"]["cost"] == 0.0
    assert st_reset["payg"]["exceeded"] is False
    assert st_reset["subscription"]["calls"] == 0
    assert st_reset["subscription"]["exceeded"] is False

    # 切日清零后按量轨立即恢复可用
    asyncio.run(registry.llm_for("chat").complete([Message("user", "新一天第一问")], purpose="chat"))
    assert len(upstream_log) == calls_before_block + 2


# =====================================================================
# Slice 4: 后台本地模型绝对禁用锁（未显式路由本地模型时，Ollama 请求数严格为 0）
# =====================================================================
def test_background_local_model_absolute_lock_zero_ollama_requests(client, monkeypatch):
    """未显式选中本地模型作为当前有效路由时，记忆浓缩、知识库导入、标题生成、推荐刷新与容灾降级对本机 Ollama 端口请求数严格为 0。"""
    import asyncio
    from app import db
    from app.graph import graph
    from app.harness import hooks, sessions
    from app.learn import planner
    from app.providers import registry
    from app.providers.base import Message, ProviderError
    from app.rag import kb

    # 开启 allow_lan_ollama=True 以排除 SSRF 干扰，纯粹验证“后台本地模型禁用锁”
    r_pref = client.put("/api/system/preferences", json={"privacy": {"allow_lan_ollama": True, "airgapped_offline": False}})
    assert r_pref.status_code == 200

    # 注册本地 Ollama 模型（存在模型库中，但未显式设为后台任务有效路由）
    ollama_m = registry.save_model({
        "name": "Local Ollama Qwen",
        "provider": "openai",
        "base_url": "http://localhost:11434/v1",
        "model": "qwen2.5:7b",
    })
    assert registry.is_local_model(ollama_m) is True

    # 记录任何流向 localhost / 127.0.0.1 / ::1 / 11434 的网络请求
    local_hits: list[str] = []

    def _check_local_hit(url_str: str):
        low = str(url_str or "").lower()
        if any(h in low for h in ("11434", "localhost", "127.0.0.1", "[::1]")):
            local_hits.append(str(url_str))

    def spy_stream(self, method, url, *a, **kw):
        _check_local_hit(str(url))
        raise httpx.ConnectError(f"Blocked HTTP stream to {url}")

    async def spy_post(self, url, *a, **kw):
        _check_local_hit(str(url))
        raise AssertionError(f"Unexpected HTTP POST to {url}")

    async def spy_get(self, url, *a, **kw):
        _check_local_hit(str(url))
        raise AssertionError(f"Unexpected HTTP GET to {url}")

    monkeypatch.setattr(httpx.AsyncClient, "stream", spy_stream)
    monkeypatch.setattr(httpx.AsyncClient, "post", spy_post)
    monkeypatch.setattr(httpx.AsyncClient, "get", spy_get)

    # 场景 A：所有路由保持 mock（但本地 Ollama 模型已在 models 表中）
    # 1) 触发空闲记忆浓缩（写入 15 条 episode 跨越浓缩阈值 > 12）
    for idx in range(15):
        db.insert("memory_items", {
            "id": db.new_id(),
            "strategy": "v6",
            "kind": "episode",
            "key": f"ep_{idx}",
            "content": f"第 {idx} 节学习了线性代数特征值与对角化性质要点",
            "meta": "{}",
            "embedding": None,
            "importance": 0.6,
            "valid_from": db.now(),
            "valid_to": None,
            "session_id": None,
            "created": db.now(),
            "updated": db.now(),
            "accessed": db.now(),
        })
    r_mem = client.post("/api/memory/v6/consolidate")
    assert r_mem.status_code == 200
    assert r_mem.json()["strategy"] == "v6"

    # 2) 触发知识库导入（含 contextual=True 触发 filter 与 embed_texts）
    kb_row = kb.create_kb("嵌入式讲义库", allow_cloud=True, contextual=True)
    doc = asyncio.run(kb.add_document(
        kb_row["id"],
        title="DMA 原理",
        text="DMA 直接内存访问允许外设与内存之间高速搬运数据而无需 CPU 逐字节介入。\n\n双缓冲模式可显著降低中断开销。",
    ))
    assert doc["chunk_count"] >= 1

    # 3) 触发自动标题生成（after_turn -> auto_title）
    sess = sessions.create_session(title="新对话", mode="chat")
    hctx = hooks.HookContext(
        event="after_turn",
        session=sess,
        user_text="请帮我系统梳理卡尔曼滤波的预测与更新方程",
        answer="卡尔曼滤波由状态预测和观测更新两步交替组成。",
        first_turn=True,
    )
    evs = asyncio.run(hooks.run("after_turn", hctx))
    assert any(e.get("type") == "title" for e in evs)

    # 4) 触发推荐刷新与计划重算（走公开图谱与学习 HTTP 接口，验证嵌入与推荐刷新全程零本地请求）
    c1 = client.post("/api/graph/concepts", json={"name": "矩阵乘法", "subject": "线性代数", "status": "learning"}).json()
    c2 = client.post("/api/graph/concepts", json={"name": "特征值分解", "subject": "线性代数", "status": "learning"}).json()
    r_lnk = client.post("/api/graph/links", json={"src": c1["id"], "dst": c2["id"], "type": "prereq", "reason": "基础前置", "confirmed": True})
    assert r_lnk.status_code == 200
    planner.add_parking("奇异值分解", "进阶概念", sess["id"])
    r_rec = client.get("/api/learn/recommendations")
    assert r_rec.status_code == 200
    assert len(r_rec.json()) >= 1
    r_plan = client.get("/api/learn/plan?regenerate=true")
    assert r_plan.status_code == 200

    # 验证所有后台任务路由都不会偷偷落到未显式选中的 Ollama
    for bg_t in ("memory", "embed", "title", "summarize", "extract", "filter", "verify", "rerank"):
        assert registry.llm_for(bg_t).id == "mock", f"bg task {bg_t} unexpectedly routed to {registry.llm_for(bg_t).id}"

    # 场景 B：云端主模型瞬态 503 故障时，容灾降级严禁把未选中的 Ollama 拉入备选
    cloud_m = registry.save_model({
        "name": "Cloud Flaky",
        "provider": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "api_key": "sk-cloud-flaky",
    })
    registry.set_route("chat", cloud_m["id"])
    monkeypatch.setattr(registry.LLM, "_RETRY_DELAYS", ())
    with pytest.raises(Exception):
        asyncio.run(registry.llm_for("chat").complete([Message("user", "测试瞬态故障")], purpose="chat"))
    assert len(local_hits) == 0

    # 场景 C：开启纯断网 airgapped_offline=True 时，也严禁自动将云端路由偷偷切到未显式选中的本地 Ollama
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
    assert registry.llm_for("chat").id == "mock"
    assert registry.llm_for("title").id == "mock"
    assert registry.llm_for("memory").id == "mock"
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": False}})

    # 场景 D：即使直接用 LLM(ollama_m, task="memory") 执行后台任务，只要 routes["memory"] 未显式指向它，执行层也硬拦截
    with pytest.raises(ProviderError):
        asyncio.run(registry.LLM(ollama_m, task="memory").complete([Message("user", "整理记忆")], purpose="mem_consolidate"))
    with pytest.raises(ProviderError):
        asyncio.run(registry.LLM(ollama_m, task="embed").embed(["测试向量"]))

    # 场景 E：即使用户显式把 chat 指向 Ollama，后台任务 title/summarize/memory/embed 仍未显式指向 Ollama，必须保持 0 本地请求
    registry.set_route("chat", ollama_m["id"])
    assert registry.llm_for("chat").id == ollama_m["id"]
    for bg_t in ("title", "summarize", "extract", "verify", "memory", "embed", "filter", "rerank"):
        assert registry.llm_for(bg_t).id == "mock"

    # 全程向本机 Ollama 端口发起的请求数严格为 0！
    assert len(local_hits) == 0, f"Local inference port was contacted unexpectedly: {local_hits}"

    # 正向控制：用户显式将 title 路由设为本地 Ollama 后，该任务允许调用本地模型
    registry.set_route("title", ollama_m["id"])
    assert registry.llm_for("title").id == ollama_m["id"]
    called_explicit = []

    async def fake_explicit_complete(self, req):
        called_explicit.append((self.model["id"], req.purpose))
        from app.providers.base import ChatResult, Usage
        return ChatResult(text="卡尔曼滤波", tool_calls=[], usage=Usage(10, 4, 0), stop_reason="stop")

    monkeypatch.setattr("app.providers.openai_compat.OpenAICompatProvider.complete", fake_explicit_complete)
    out_title = asyncio.run(registry.llm_for("title").text("总结标题", purpose="title"))
    assert out_title == "卡尔曼滤波"
    assert called_explicit == [(ollama_m["id"], "title")]


def test_health_check_404_fallback_catches_401_and_respects_airgapped_offline(client, monkeypatch):
    """不开放 GET /models 的网关返回 404 时自动回退最小探测并精准识别 401；纯断网模式下零请求直接拦截。"""
    from app.providers import registry
    from app.providers.base import ProviderError

    m_gw = registry.save_model({
        "name": "Custom Gateway No List",
        "provider": "openai",
        "base_url": "https://gateway.example.com/v1",
        "model": "custom-chat",
        "api_key": "sk-bad-gw-key-999999",
    })
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))])

    get_calls = []

    async def fake_get_404(self, url, *a, **kw):
        get_calls.append(str(url))
        return httpx.Response(404, text="not found", request=httpx.Request("GET", str(url)))

    async def fake_complete_401(self, req):
        raise ProviderError("HTTP 401: invalid key sk-bad-gw-key-999999")

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get_404)
    monkeypatch.setattr("app.providers.openai_compat.OpenAICompatProvider.complete", fake_complete_401)

    r1 = client.post("/api/system/models/health-check", json={"model_ids": [m_gw["id"]]})
    assert r1.status_code == 200
    item1 = r1.json()["results"][0]
    assert item1["ok"] is False
    assert item1["status"] == "auth_invalid"
    assert item1["http_status"] == 401
    assert item1["auth_invalid"] is True
    assert "sk-bad-gw-key-999999" not in (item1.get("error") or "")

    # 纯断网模式：零网络请求直接返回 blocked_airgapped
    get_calls.clear()
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
    r2 = client.post("/api/system/models/health-check", json={"model_ids": [m_gw["id"]]})
    assert r2.status_code == 200
    assert len(get_calls) == 0
    assert r2.json()["results"][0]["status"] == "blocked_airgapped"


def test_review_non_sk_key_redaction_and_strict_float_validation(client, monkeypatch):
    """非 sk- 格式密钥（智谱 id.secret / Gemini AIza...）在 401/403 报错中彻底脱敏；inf/nan/bool 在预算与模型定价接口均被 422 拒绝。"""
    from app.providers import registry

    zhipu_key = "9876543210abcdef.ZhipuSecretToken999"
    gemini_key = "AIza" + "SyTestSecretKeyValue1234567890"
    m_z = registry.save_model({
        "name": "Zhipu Coding Plan",
        "provider": "openai",
        "base_url": "https://open.bigmodel.cn/api/coding/paas/v4",
        "model": "glm-4.5",
        "api_key": zhipu_key,
        "extra": {"billing_mode": "subscription"},
    })
    m_g = registry.save_model({
        "name": "Gemini Payg",
        "provider": "openai",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": "gemini-2.5-flash",
        "api_key": gemini_key,
        "extra": {"billing_mode": "payg"},
    })
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))])

    async def fake_get_echo_key(self, url, *a, **kw):
        auth = str((kw.get("headers") or {}).get("Authorization") or "")
        if "bigmodel" in str(url):
            return httpx.Response(401, text=f"invalid api_key {zhipu_key} from {auth}", request=httpx.Request("GET", str(url)))
        return httpx.Response(403, text=f"denied for key={gemini_key}", request=httpx.Request("GET", str(url)))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get_echo_key)

    r_hc = client.post("/api/system/models/health-check", json={"model_ids": [m_z["id"], m_g["id"]]})
    assert r_hc.status_code == 200
    for item in r_hc.json()["results"]:
        assert item["auth_invalid"] is True
        err_txt = item.get("error") or ""
        assert zhipu_key not in err_txt
        assert gemini_key not in err_txt

    r_list = client.get("/api/system/models")
    assert r_list.status_code == 200
    raw_dump = r_list.text
    assert zhipu_key not in raw_dump
    assert gemini_key not in raw_dump

    # inf / nan / bool 必须被 422 拒绝（覆盖预算接口与模型接口）
    for bad_payload in (
        {"payg_daily_usd_limit": "inf"},
        {"payg_daily_usd_limit": "NaN"},
        {"payg_daily_usd_limit": True},
        {"price_table": {"deepseek-chat": {"price_in": "inf", "price_out": 1.0}}},
    ):
        r_bad = client.put("/api/system/budget", json=bad_payload)
        assert r_bad.status_code == 422, f"Expected 422 for {bad_payload}, got {r_bad.status_code}"

    for bad_model in (
        {"name": "BadInf", "provider": "openai", "base_url": "https://api.example.com/v1", "model": "x", "price_in": "inf"},
        {"name": "BadNan", "provider": "openai", "base_url": "https://api.example.com/v1", "model": "x", "price_out": "NaN"},
        {"name": "BadBool", "provider": "openai", "base_url": "https://api.example.com/v1", "model": "x", "price_in": True},
    ):
        r_bm = client.post("/api/system/models", json=bad_model)
        assert r_bm.status_code == 422, f"Expected 422 for {bad_model}, got {r_bm.status_code}"


def test_review_failover_enforces_budget_and_test_model_bypasses_gate_for_embed_rerank(client, monkeypatch):
    """主模型 503 故障转移严禁切到已超限的备选轨模型；预算熔断时 embed/rerank 连通性测试仍能放行并准确诊断 401。"""
    import asyncio
    from app.providers import registry
    from app.providers.base import Message, ProviderError, Usage

    m_primary = registry.save_model({
        "name": "Primary Payg",
        "provider": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "api_key": "sk-primary-payg",
        "extra": {"billing_mode": "payg"},
    })
    m_over_sub = registry.save_model({
        "name": "OverQuota Sub",
        "provider": "openai",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "api_key": "sk-sub-over",
        "extra": {"billing_mode": "subscription"},
    })
    m_emb = registry.save_model({
        "name": "Cloud Embed",
        "provider": "openai",
        "base_url": "https://api.siliconflow.cn/v1",
        "model": "bge-m3",
        "api_key": "sk-emb-bad",
        "extra": {"billing_mode": "payg"},
    })
    m_rer = registry.save_model({
        "name": "Cloud Rerank",
        "provider": "openai",
        "base_url": "https://api.siliconflow.cn/v1",
        "model": "bge-reranker-v2-m3",
        "api_key": "sk-rer-bad",
        "extra": {"billing_mode": "payg"},
    })

    # 令包月轨配额已耗尽（1/1）
    r_b = client.put("/api/system/budget", json={"subscription_daily_call_limit": 1, "payg_daily_usd_limit": 5.0})
    assert r_b.status_code == 200
    registry.record_trace(kind="llm", name="chat", model_id=m_over_sub["id"], usage=Usage(100, 50, 0), cost=0.0)

    registry.set_route("chat", m_primary["id"])
    monkeypatch.setattr(registry.LLM, "_RETRY_DELAYS", ())

    called_models = []

    async def fake_complete_503(self, req):
        called_models.append(self.model["id"])
        raise ProviderError("HTTP 503 service unavailable")

    async def fake_stream_503(self, req):
        called_models.append(self.model["id"])
        raise ProviderError("HTTP 503 service unavailable")
        yield  # pragma: no cover

    monkeypatch.setattr("app.providers.openai_compat.OpenAICompatProvider.complete", fake_complete_503)
    monkeypatch.setattr("app.providers.openai_compat.OpenAICompatProvider.stream", fake_stream_503)

    with pytest.raises(ProviderError):
        asyncio.run(registry.llm_for("chat").complete([Message("user", "hello")], purpose="chat"))
    assert called_models == [m_primary["id"]], f"Over-budget fallback was invoked: {called_models}"

    called_models.clear()
    async def _drain_stream():
        async for _ in registry.llm_for("chat").stream([Message("user", "hello")], purpose="chat"):
            pass

    with pytest.raises(ProviderError):
        asyncio.run(_drain_stream())
    assert called_models == [m_primary["id"]], f"Over-budget stream fallback was invoked: {called_models}"

    # 让按量轨也超预算后，测试 embed 与 rerank 模型连通性（purpose="test" 应穿透预算闸门并真实探测到 401）
    client.put("/api/system/budget", json={"payg_daily_usd_limit": 0.01})
    registry.record_trace(kind="llm", name="chat", model_id=m_primary["id"], usage=Usage(50000, 50000, 0), cost=0.05)
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))])

    async def fake_embed_401(self, texts):
        raise ProviderError("HTTP 401 unauthorized embed key")

    async def fake_post_401(self, url, *a, **kw):
        return httpx.Response(401, text="unauthorized rerank key", request=httpx.Request("POST", str(url)))

    monkeypatch.setattr("app.providers.openai_compat.OpenAICompatProvider.embed", fake_embed_401)
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post_401)

    r_te = client.post(f"/api/system/models/{m_emb['id']}/test")
    assert r_te.status_code == 200
    assert r_te.json()["ok"] is False
    assert "401" in (r_te.json().get("error") or "")

    r_tr = client.post(f"/api/system/models/{m_rer['id']}/test")
    assert r_tr.status_code == 200
    assert r_tr.json()["ok"] is False
    assert "401" in (r_tr.json().get("error") or "")


def test_review_v6_memory_purposes_local_billing_mode_and_price_sync(client):
    """V6 真实记忆 purpose (mem_triples/mem_extract/mem_session_summary) 归入 memory 分类且受本地锁约束；billing_mode=local 与 0.0.0.0 识别为本地；模型编辑单价同步更新价目表；free 轨绝不展示虚构 USD。"""
    import asyncio
    from app.providers import registry
    from app.providers.base import Message, ProviderError, Usage

    m_payg = registry.save_model({
        "name": "Custom Payg",
        "provider": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "api_key": "sk-payg-v6",
        "price_in": 1.0,
        "price_out": 2.0,
        "extra": {"billing_mode": "payg"},
    })
    m_free = registry.save_model({
        "name": "Free Cloud Quota",
        "provider": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "qwen/qwen-2.5-7b-instruct:free",
        "api_key": "sk-free-cloud",
        "extra": {"billing_mode": "free"},
    })
    m_lan_local = registry.save_model({
        "name": "LAN vLLM Box",
        "provider": "openai",
        "base_url": "http://192.168.1.50:8000/v1",
        "model": "qwen2.5:14b",
        "extra": {"billing_mode": "local"},
    })
    m_zero_local = registry.save_model({
        "name": "ZeroBind Local",
        "provider": "openai",
        "base_url": "http://0.0.0.0:1234/v1",
        "model": "llama3.2",
    })

    # 1) 本地模型识别覆盖 extra.billing_mode == "local" 与 0.0.0.0
    assert registry.is_local_model(m_lan_local) is True
    assert registry.is_local_model(m_zero_local) is True
    r_hc = client.post("/api/system/models/health-check", json={"model_ids": [m_lan_local["id"], m_zero_local["id"]]})
    assert r_hc.status_code == 200
    assert r_hc.json()["checked"] == 0
    assert r_hc.json()["skipped_local_count"] == 2

    # 2) V6 记忆 purpose 受本地锁约束，且在按量轨统计归入 breakdown["memory"]
    for v6_purpose in ("mem_triples", "mem_extract", "mem_session_summary"):
        with pytest.raises(ProviderError):
            asyncio.run(registry.LLM(m_lan_local, task="memory").complete([Message("user", "抽取")], purpose=v6_purpose))
        registry.record_trace(
            kind="llm",
            name=v6_purpose,
            model_id=m_payg["id"],
            usage=Usage(100_000, 0, 0),
            cost=0.10,
        )

    # 3) 即使 free 轨历史 trace 被写入正 cost，预算汇总也严禁将其算入 USD 账单
    registry.record_trace(kind="llm", name="chat", model_id=m_free["id"], usage=Usage(10_000, 5_000, 0), cost=0.99)

    st = client.get("/api/system/budget").json()["status"]
    assert st["payg"]["breakdown"]["memory"]["calls"] == 3
    assert st["payg"]["breakdown"]["memory"]["cost"] == pytest.approx(0.30, abs=1e-5)
    assert st["payg"]["breakdown"]["other"]["calls"] == 0
    assert st["today_cost"] == pytest.approx(0.30, abs=1e-5)
    assert st["per_model"][m_free["id"]]["cost"] == 0.0
    assert st["per_model"][m_free["id"]]["show_usd"] is False

    # 4) 在参考价目表有自定义条目后，经模型编辑器修改 price_in/price_out 必须同步生效而不被旧条目遮蔽
    client.put("/api/system/budget", json={
        "price_table": {"deepseek-chat": {"label": "DeepSeek Chat", "price_in": 0.5, "price_out": 1.0}}
    })
    assert registry.resolve_model_pricing(registry.get_model(m_payg["id"]))["price_in"] == pytest.approx(0.5)
    r_upd = client.put(f"/api/system/models/{m_payg['id']}", json={"price_in": 3.5, "price_out": 7.0})
    assert r_upd.status_code == 200
    eff_pr = registry.resolve_model_pricing(registry.get_model(m_payg["id"]))
    assert eff_pr["price_in"] == pytest.approx(3.5)
    assert eff_pr["price_out"] == pytest.approx(7.0)





