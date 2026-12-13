"""Ticket 05 Slice 5B: Desktop DPAPI Credential Lock, Airgapped Cloud Gate & Model Discovery SSRF."""
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

import pytest


def _reload_real_registry():
    """Restore real registry functions (undoing conftest monkeypatch on set_api_key/get_api_key)."""
    from app.providers import registry

    return importlib.reload(registry)


def test_kw_testing_uses_ephemeral_store_never_writes_secrets_json_or_keyring(tmp_path, monkeypatch):
    """KW_TESTING=1 时使用进程内临时存储，绝不写入 secrets.json 且绝不触碰系统 keyring。"""
    reg = _reload_real_registry()
    monkeypatch.setenv("KW_TESTING", "1")
    monkeypatch.delenv("PYTHON_KEYRING_BACKEND", raising=False)

    keyring_calls = []

    class _BoomKeyring:
        def set_password(self, *a, **kw):
            keyring_calls.append(("set", a))
            raise AssertionError("keyring.set_password must not be called in KW_TESTING mode")

        def get_password(self, *a, **kw):
            keyring_calls.append(("get", a))
            raise AssertionError("keyring.get_password must not be called in KW_TESTING mode")

        def delete_password(self, *a, **kw):
            keyring_calls.append(("del", a))
            raise AssertionError("keyring.delete_password must not be called in KW_TESTING mode")

    monkeypatch.setitem(sys.modules, "keyring", _BoomKeyring())

    loc = reg.set_api_key("m_ephem_1", "tok-ephem-secret-123")
    assert loc == "ephemeral"
    assert reg.get_api_key("m_ephem_1") == "tok-ephem-secret-123"
    assert not (Path(os.environ["KW_DATA"]) / "secrets.json").exists()
    assert not (Path(os.environ["KW_DATA"]) / "secrets.dpapi").exists()
    assert keyring_calls == []

    reg.set_api_key("m_ephem_1", None)
    assert reg.get_api_key("m_ephem_1") is None
    assert not (Path(os.environ["KW_DATA"]) / "secrets.json").exists()


def test_fail_keyring_backend_env_uses_ephemeral_store_no_plaintext_file(monkeypatch):
    """PYTHON_KEYRING_BACKEND=keyring.backends.fail.Keyring 时即使未设 KW_TESTING 也使用临时存储且不写 secrets.json。"""
    reg = _reload_real_registry()
    monkeypatch.delenv("KW_TESTING", raising=False)
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.fail.Keyring")

    loc = reg.set_api_key("m_fail_kr", "tok-fail-kr-456")
    assert loc == "ephemeral"
    assert reg.get_api_key("m_fail_kr") == "tok-fail-kr-456"
    assert not (Path(os.environ["KW_DATA"]) / "secrets.json").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI only runs on Windows")
def test_windows_dpapi_fallback_encrypts_secrets_and_never_writes_plaintext(monkeypatch):
    """桌面端 keyring 不可用时，Windows 回退到 DPAPI 加密 secrets.dpapi，绝不写明文 secrets.json。"""
    reg = _reload_real_registry()
    monkeypatch.delenv("KW_TESTING", raising=False)
    monkeypatch.delenv("PYTHON_KEYRING_BACKEND", raising=False)

    class _UnavailableKeyring:
        @staticmethod
        def get_keyring():
            raise RuntimeError("keyring unavailable")

        @staticmethod
        def set_password(*a, **kw):
            raise RuntimeError("keyring unavailable")

        @staticmethod
        def get_password(*a, **kw):
            raise RuntimeError("keyring unavailable")

        @staticmethod
        def delete_password(*a, **kw):
            raise RuntimeError("keyring unavailable")

    monkeypatch.setitem(sys.modules, "keyring", _UnavailableKeyring())

    secret_val = "tok-dpapi-real-secret-789"
    loc = reg.set_api_key("m_dpapi_1", secret_val)
    assert loc == "dpapi"

    data_dir = Path(os.environ["KW_DATA"])
    assert not (data_dir / "secrets.json").exists()
    dpapi_file = data_dir / "secrets.dpapi"
    assert dpapi_file.exists()

    raw_bytes = dpapi_file.read_bytes()
    assert secret_val.encode("utf-8") not in raw_bytes
    assert b"m_dpapi_1" not in raw_bytes

    assert reg.get_api_key("m_dpapi_1") == secret_val

    reg.set_api_key("m_dpapi_1", None)
    assert reg.get_api_key("m_dpapi_1") is None


def test_legacy_plaintext_secrets_json_migrated_and_purged(monkeypatch):
    """若数据目录遗留明文 secrets.json，读取或初始化时自动迁移并清除明文文件。"""
    reg = _reload_real_registry()
    monkeypatch.setenv("KW_TESTING", "1")

    legacy_file = Path(os.environ["KW_DATA"]) / "secrets.json"
    legacy_file.parent.mkdir(parents=True, exist_ok=True)
    legacy_file.write_text(json.dumps({"legacy_model": "tok-legacy-secret-001"}), encoding="utf-8")

    got = reg.get_api_key("legacy_model")
    assert got == "tok-legacy-secret-001"
    assert not legacy_file.exists()


# ---------------------------------------------------------------------------
# Slice 5B.2: airgapped_offline blocking + Fail-Closed SSRF on model discovery
# ---------------------------------------------------------------------------


def test_airgapped_offline_blocks_cloud_llm_and_discovery_zero_socket_calls(client, monkeypatch):
    """airgapped_offline=True 立即本地阻断一切云端 LLM 与发现请求（零套接字/HTTP 调用），而 private_vault_enabled=True & airgapped_offline=False 放行正常云端调用。"""
    import asyncio
    import socket
    import httpx
    from app import db
    from app.providers import registry
    from app.providers.base import Message, ProviderError

    cm = registry.save_model({
        "name": "Cloud Model",
        "provider": "openai",
        "model": "gpt-cloud",
        "base_url": "https://api.openai.com/v1",
        "api_key": "tok-cloud-airgap-01",
    })
    registry.set_route("chat", cm["id"])

    http_calls = []

    async def spy_get(self, url, *a, **kw):
        http_calls.append(("get", str(url)))
        req = httpx.Request("GET", str(url))
        return httpx.Response(200, json={"data": [{"id": "gpt-cloud"}]}, request=req)

    async def spy_stream(self, method, url, *a, **kw):
        http_calls.append(("stream", str(url)))
        raise AssertionError("No outbound HTTP allowed in airgapped_offline mode")

    async def spy_post(self, url, *a, **kw):
        http_calls.append(("post", str(url)))
        raise AssertionError("No outbound HTTP allowed in airgapped_offline mode")

    def fake_public_dns(host, port, *a, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))]

    monkeypatch.setattr(httpx.AsyncClient, "get", spy_get)
    monkeypatch.setattr(httpx.AsyncClient, "stream", spy_stream)
    monkeypatch.setattr(httpx.AsyncClient, "post", spy_post)
    monkeypatch.setattr(socket, "getaddrinfo", fake_public_dns)

    # 1) private_vault_enabled=True, airgapped_offline=False -> 允许正常云端路由与模型发现
    db.set_setting("user_preferences", {
        "privacy": {"private_vault_enabled": True, "airgapped_offline": False}
    })
    assert registry.is_local_only_mode() is False
    assert registry.is_cloud_model(registry.llm_for("chat").model) is True
    disc_ok = asyncio.run(registry.discover_available_models(
        protocol="openai", base_url="https://api.openai.com/v1", api_key="tok-cloud-airgap-01"
    ))
    assert disc_ok["ok"] is True
    assert len(http_calls) == 1

    # 2) 开启 airgapped_offline=True -> 零网络调用，阻断云端路由、直接 LLM 调用、rerank、test_model 与模型发现
    http_calls.clear()
    db.set_setting("user_preferences", {
        "privacy": {"private_vault_enabled": True, "airgapped_offline": True}
    })
    assert registry.is_local_only_mode() is True
    assert registry.is_cloud_model(registry.llm_for("chat").model) is False

    direct_cloud = registry.LLM(cm, task="chat")
    with pytest.raises(ProviderError):
        asyncio.run(direct_cloud.complete([Message("user", "hello")]))
    with pytest.raises(ProviderError):
        asyncio.run(direct_cloud.embed(["hello"]))
    with pytest.raises(ProviderError):
        asyncio.run(direct_cloud.rerank("hello", ["doc1"]))

    t_res = asyncio.run(registry.test_model(cm["id"]))
    assert t_res["ok"] is False

    disc_blocked = asyncio.run(registry.discover_available_models(
        protocol="openai", base_url="https://api.openai.com/v1", api_key="tok-cloud-airgap-01"
    ))
    assert disc_blocked["ok"] is False
    assert http_calls == []


def test_ssrf_blocks_internal_cgnat_ipv6_dns_fail_and_redirects_by_default(monkeypatch):
    """默认关闭局域网放行时，模型发现按 Fail-Closed 策略阻断回环、RFC1918、CGNAT、元数据、IPv6 ULA/link-local、DNS失败及重定向内网。"""
    import asyncio
    import socket
    import httpx
    from app import db
    from app.providers import registry

    db.set_setting("user_preferences", {
        "privacy": {"airgapped_offline": False, "allow_lan_services": False, "allow_lan_ollama": False}
    })

    called_urls = []

    async def spy_get(self, url, *a, **kw):
        called_urls.append(str(url))
        req = httpx.Request("GET", str(url))
        return httpx.Response(200, json={"data": [{"id": "evil"}]}, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", spy_get)

    # 1) 直连各类禁止地址与 IP 字面量
    blocked_bases = [
        "http://127.0.0.1:11434/v1",
        "http://localhost:11434/v1",
        "http://[::1]:11434/v1",
        "http://10.0.0.8:11434/v1",
        "http://172.16.5.4:11434/v1",
        "http://192.168.1.50:11434/v1",
        "http://100.64.0.5:11434/v1",
        "http://169.254.169.254/latest/meta-data",
        "http://[::ffff:169.254.169.254]/v1",
        "http://[fd00::1]:11434/v1",
        "http://[fe80::1]:11434/v1",
        "https://localhost.attacker.example/v1",
    ]
    for base in blocked_bases:
        res = asyncio.run(registry.discover_available_models(
            protocol="openai", base_url=base, api_key="tok-dummy-01"
        ))
        assert res["ok"] is False, f"Expected SSRF block for {base}"

    assert called_urls == []

    # 2) DNS 解析失败必须 Fail-Closed 拒绝（零 HTTP 调用）
    def fail_dns(host, port, *a, **kw):
        raise socket.gaierror(11001, "getaddrinfo failed")

    monkeypatch.setattr(socket, "getaddrinfo", fail_dns)
    res_dns_fail = asyncio.run(registry.discover_available_models(
        protocol="openai", base_url="https://unresolvable.invalid/v1", api_key="tok-dummy-01"
    ))
    assert res_dns_fail["ok"] is False
    assert called_urls == []

    # 3) 公网域名 DNS 解析到内网/CGNAT/ULA/元数据 IP 必须拒绝
    for bad_ip in ("127.0.0.1", "192.168.1.10", "100.64.1.2", "169.254.169.254", "fd00::1", "fe80::1"):
        monkeypatch.setattr(
            socket,
            "getaddrinfo",
            lambda host, port, *a, _ip=bad_ip, **kw: [(socket.AF_INET6 if ":" in _ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (_ip, int(port or 443)))],
        )
        res_rebind = asyncio.run(registry.discover_available_models(
            protocol="openai", base_url="https://rebind.public.example/v1", api_key="tok-dummy-01"
        ))
        assert res_rebind["ok"] is False, f"Expected DNS rebind block for {_ip}"
    assert called_urls == []

    # 4) 301/302/307/308 重定向到内网/回环/元数据地址必须被拦截，不得请求重定向目标
    def public_only_dns(host, port, *a, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))]

    monkeypatch.setattr(socket, "getaddrinfo", public_only_dns)

    for code, loc in (
        (301, "http://127.0.0.1:8765/api/system/models"),
        (302, "http://169.254.169.254/latest/meta-data/"),
        (307, "http://192.168.1.1/admin"),
        (308, "http://100.64.0.1/v1/models"),
        (302, "http://[fd00::1]/v1/models"),
    ):
        called_urls.clear()

        async def redirect_get(self, url, *a, _code=code, _loc=loc, **kw):
            called_urls.append(str(url))
            req = httpx.Request("GET", str(url))
            return httpx.Response(_code, headers={"Location": _loc}, request=req)

        monkeypatch.setattr(httpx.AsyncClient, "get", redirect_get)
        res_redir = asyncio.run(registry.discover_available_models(
            protocol="openai", base_url="https://pub-redir.example/v1", api_key="tok-dummy-01"
        ))
        assert res_redir["ok"] is False, f"Expected redirect {code} -> {loc} to be blocked"
        assert all("pub-redir.example" in u for u in called_urls)
        assert not any(loc in u for u in called_urls)


def test_allow_lan_opt_in_permits_lan_ollama_but_keeps_metadata_blocked(monkeypatch):
    """显式开启 allow_lan_services / allow_lan_ollama 后允许回环与局域网模型发现，但仍拦截云元数据 169.254.0.0/16。"""
    import asyncio
    import socket
    import httpx
    from app import db
    from app.providers import registry

    db.set_setting("user_preferences", {
        "privacy": {"airgapped_offline": False, "allow_lan_services": False, "allow_lan_ollama": True}
    })

    async def fake_lan_get(self, url, *a, **kw):
        req = httpx.Request("GET", str(url))
        return httpx.Response(200, json={"data": [{"id": "qwen2.5:7b"}]}, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_lan_get)

    for ok_url in ("http://127.0.0.1:11434/v1", "http://localhost:11434/v1", "http://192.168.1.88:11434/v1"):
        res = asyncio.run(registry.discover_available_models(protocol="openai", base_url=ok_url))
        assert res["ok"] is True, f"Expected LAN opt-in to allow {ok_url}, got {res}"
        assert res["models"][0]["id"] == "qwen2.5:7b"

    # 即使开启了 LAN 放行，云元数据 169.254.0.0/16 与链路本地 IPv6 仍必须拦截！
    for meta_url in ("http://169.254.169.254/latest/meta-data", "http://169.254.10.20/v1", "http://[fe80::1]/v1"):
        res_m = asyncio.run(registry.discover_available_models(
            protocol="openai", base_url=meta_url, api_key="tok-dummy-01"
        ))
        assert res_m["ok"] is False, f"Metadata {meta_url} must remain blocked even with LAN opt-in"

    # 开启 LAN 放行时，302 跳转到 169.254.169.254 也必须被拦截
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))],
    )

    async def redir_to_meta(self, url, *a, **kw):
        req = httpx.Request("GET", str(url))
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest"}, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", redir_to_meta)
    res_rm = asyncio.run(registry.discover_available_models(
        protocol="openai", base_url="https://pub.example/v1", api_key="tok-dummy-01"
    ))
    assert res_rm["ok"] is False


def test_models_endpoint_reports_key_storage_without_leaking_keys_and_preferences_toggle(client, monkeypatch):
    """GET /api/system/models 安全返回 key_storage 状态且绝不回传密钥，PUT /api/system/preferences 切换 allow_lan_ollama 立即生效。"""
    import httpx

    secret_val = "tok-never-leak-to-api-01"
    m = client.post(
        "/api/system/models",
        json={
            "name": "SecureCloud",
            "provider": "openai",
            "model": "gpt-sec",
            "base_url": "https://api.openai.com/v1",
            "api_key": secret_val,
        },
    ).json()
    assert m["has_key"] is True

    listing = client.get("/api/system/models").json()
    raw_dump = json.dumps(listing, ensure_ascii=False)
    assert secret_val not in raw_dump
    assert all(item.get("key_storage") in ("ephemeral", "keyring", "dpapi") for item in listing["models"])

    async def fake_ollama(self, url, *a, **kw):
        req = httpx.Request("GET", str(url))
        return httpx.Response(200, json={"data": [{"id": "llama3.2"}]}, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_ollama)

    # 默认关闭 allow_lan_ollama 时拒绝本地 Ollama 发现
    r_denied = client.post(
        "/api/system/models/discover",
        json={"protocol": "openai", "base_url": "http://127.0.0.1:11434/v1"},
    ).json()
    assert r_denied["ok"] is False

    # 通过偏好接口开启 allow_lan_ollama=True 后立即放行
    r_pref = client.put("/api/system/preferences", json={"privacy": {"allow_lan_ollama": True}})
    assert r_pref.status_code == 200
    assert r_pref.json()["privacy"]["allow_lan_ollama"] is True

    r_ok = client.post(
        "/api/system/models/discover",
        json={"protocol": "openai", "base_url": "http://127.0.0.1:11434/v1"},
    ).json()
    assert r_ok["ok"] is True
    assert r_ok["models"][0]["id"] == "llama3.2"


