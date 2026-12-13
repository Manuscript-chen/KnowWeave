import asyncio

from app.providers.base import Message, ToolSpec
from app.providers.registry import llm_for, embed_texts, set_route, save_model
from app.util import chunk_text, count_tokens, parse_json, rrf, cosine


def test_mock_chat_and_tool():
    llm = llm_for("chat")
    res = asyncio.run(llm.complete([Message("user", "什么是傅里叶级数？")]))
    assert "傅里叶级数" in res.text
    tool = ToolSpec("search_notes", "搜索笔记", {"type": "object", "properties": {"query": {"type": "string"}}})
    res = asyncio.run(llm.complete([Message("user", '/tool search_notes {"query": "泰勒"}')], tools=[tool]))
    assert res.tool_calls and res.tool_calls[0].name == "search_notes"
    assert res.tool_calls[0].arguments == {"query": "泰勒"}


def test_embed_similarity():
    a, b, c = asyncio.run(embed_texts(["傅里叶级数的系数", "傅里叶级数系数公式", "体温调节与出汗"]))
    assert cosine(a, b) > cosine(a, c)


def test_utils():
    assert count_tokens("你好世界 hello") >= 5
    assert parse_json('结果如下：```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('xx [1,2] yy') == [1, 2]
    chunks = chunk_text("第一段。" * 200 + "\n\n" + "第二段。" * 200, size=200, overlap=20)
    assert len(chunks) > 3
    assert rrf([["a", "b"], ["b", "c"]])[0][0] == "b"


def test_routes(client):
    r = client.get("/api/system/models").json()
    assert r["routes"]["chat"] == "mock"
    m = client.post("/api/system/models", json={"name": "X", "provider": "openai", "model": "gpt", "base_url": "http://x/v1", "api_key": "k"}).json()
    r = client.put("/api/system/routes", json={"routes": {"chat": m["id"]}}).json()
    assert r["chat"] == m["id"]
    assert client.get("/api/health").json()["ok"]


def test_same_api_add_and_discover(client, monkeypatch):
    import socket
    import httpx

    orig_getaddrinfo = socket.getaddrinfo

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if str(host).lower() == "gw.example.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))]
        return orig_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    m1 = client.post(
        "/api/system/models",
        json={"name": "GW-A", "provider": "openai", "model": "model-alpha", "base_url": "https://gw.example.com/v1", "api_key": "sk-test-12345678"},
    ).json()
    assert m1["has_key"] is True

    # 同一 API 下直接新增第二个模型（不重复传 api_key），应自动继承已保存密钥且两模型并存
    m2 = client.post(
        "/api/system/models",
        json={"name": "GW-B", "provider": "openai", "model": "model-beta", "base_url": "https://gw.example.com/v1"},
    ).json()
    assert m2["id"] != m1["id"]
    assert m2["has_key"] is True

    captured_headers = {}

    async def fake_get(self, url, headers=None, params=None, **kwargs):
        captured_headers.update(headers or {})
        req = httpx.Request("GET", str(url))
        return httpx.Response(200, json={"data": [{"id": "model-alpha"}, {"id": "model-beta"}, {"id": "model-gamma-200k"}]}, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    disc = client.post(
        "/api/system/models/discover",
        json={"protocol": "openai", "base_url": "https://gw.example.com/v1"},
    ).json()
    assert disc["ok"] is True
    assert disc["used_stored_key"] is True
    assert captured_headers.get("Authorization") == "Bearer sk-test-12345678"
    found_ids = [x["id"] for x in disc["models"]]
    assert "model-gamma-200k" in found_ids
