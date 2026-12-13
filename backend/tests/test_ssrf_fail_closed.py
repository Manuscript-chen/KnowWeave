"""TDD tests for Ticket 05 — Slice 5C: Fail-Closed SSRF Guard, Airgapped Outbound Block & Sync Private-Vault Walls."""
from __future__ import annotations

import asyncio
import json
import socket

import httpx
import pytest


def test_net_guard_validate_outbound_url_fail_closed(monkeypatch):
    """Slice 5C.1: validate_outbound_url blocks non-HTTP, loopback, RFC1918, CGNAT, metadata, ULA, and DNS failures."""
    from app import net_guard

    # Public IP literal should pass when allow_lan=False
    ok_pub, err_pub = net_guard.validate_outbound_url("https://1.1.1.1/dns-query")
    assert ok_pub is True and err_pub == ""

    blocked_cases = [
        "",
        "file:///etc/passwd",
        "ftp://example.com/file",
        "gopher://127.0.0.1:80/",
        "javascript:alert(1)",
        "http://localhost:8765/api/system/preferences",
        "http://127.0.0.1:8765/",
        "http://127.0.1.1:8080/",
        "http://[::1]:8765/",
        "http://[::ffff:127.0.0.1]:8765/",
        "http://10.0.0.1/internal",
        "http://172.16.0.5/internal",
        "http://192.168.1.1/admin",
        "http://[::ffff:192.168.1.1]/admin",
        "http://100.64.1.1/cgnat",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::ffff:169.254.169.254]/latest/meta-data/",
        "http://[fe80::1]/link-local",
        "http://[fc00::1]/ula",
        "http://[fd12:3456::1]/ula",
        "http://0.0.0.0:8765/",
        "http://224.0.0.1/",
        "http://240.0.0.1/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://mybox.local/secret",
    ]
    for u in blocked_cases:
        ok, err = net_guard.validate_outbound_url(u, allow_lan=False)
        assert ok is False, f"Expected block for {u}"
        assert err

    # DNS failure must fail-closed (reject)
    def fake_gai_fail(host, port, *args, **kwargs):
        raise socket.gaierror(11001, "getaddrinfo failed")

    monkeypatch.setattr(socket, "getaddrinfo", fake_gai_fail)
    ok_dns_fail, err_dns_fail = net_guard.validate_outbound_url("https://nonexistent.invalid/path")
    assert ok_dns_fail is False
    assert err_dns_fail

    # Hostname resolving to internal/CGNAT/metadata IP must fail-closed
    for bad_ip in ("127.0.0.1", "192.168.1.50", "100.64.1.1", "169.254.169.254", "::1", "fe80::1"):
        monkeypatch.setattr(
            socket,
            "getaddrinfo",
            lambda h, p, *a, _ip=bad_ip, **kw: [(socket.AF_INET6 if ":" in _ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (_ip, 80))],
        )
        ok_res, err_res = net_guard.validate_outbound_url("https://rebind.example.com/data")
        assert ok_res is False, f"Expected block when DNS resolves to {bad_ip}"
        assert err_res

    # allow_lan=True allows RFC1918 / IPv6 ULA while STILL blocking metadata, loopback, CGNAT, non-HTTP, and DNS failure
    for lan_url in ("http://192.168.1.50:5005/dav", "http://10.0.0.8/webdav", "http://172.16.10.2/dav", "http://[fd00::1]/dav"):
        ok_lan, err_lan = net_guard.validate_outbound_url(lan_url, allow_lan=True)
        assert ok_lan is True, f"Expected allow_lan=True to permit {lan_url}, got: {err_lan}"

    for still_blocked in (
        "http://169.254.169.254/latest/meta-data/",
        "http://[fe80::1]/",
        "http://127.0.0.1:8765/",
        "http://[::1]:8765/",
        "http://localhost:8765/",
        "http://100.64.1.1/",
        "file:///etc/passwd",
        "http://metadata.google.internal/",
    ):
        ok_sb, _ = net_guard.validate_outbound_url(still_blocked, allow_lan=True)
        assert ok_sb is False, f"allow_lan=True must still block {still_blocked}"

    monkeypatch.setattr(socket, "getaddrinfo", fake_gai_fail)
    ok_lan_dns_fail, _ = net_guard.validate_outbound_url("http://missing-nas.local/dav", allow_lan=True)
    assert ok_lan_dns_fail is False


def test_ssrf_redirects_blocked_with_zero_internal_sockets_across_clients(client, monkeypatch):
    """Slice 5C.1: 302 redirects to 127.0.0.1 / 192.168.1.1 / 169.254.169.254 rejected with 0 internal requests."""
    from app import db, net_guard
    from app.harness import web_engine
    from app.store import catalog_store

    requested_urls: list[str] = []

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host in ("public.example", "cdn.example"):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 80)))]
        raise AssertionError(f"Unexpected DNS lookup for {host}")

    class FakeTransport(httpx.AsyncBaseTransport):
        def __init__(self, target_redirect: str):
            self.target_redirect = target_redirect

        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            requested_urls.append(str(request.url))
            host = request.url.host or ""
            if host in ("127.0.0.1", "192.168.1.1", "169.254.169.254", "100.64.1.1"):
                raise AssertionError(f"SSRF socket/HTTP request reached internal host: {request.url}")
            if host == "public.example":
                return httpx.Response(302, headers={"Location": self.target_redirect}, request=request)
            return httpx.Response(200, text="<html><body><p>Public OK</p></body></html>", request=request)

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    orig_async_client = httpx.AsyncClient

    # 1) web_engine.fetch blocks 302 -> 127.0.0.1 & 192.168.1.1 with 0 internal hits
    for bad_target in ("http://127.0.0.1:8765/secret", "http://192.168.1.1/admin", "http://169.254.169.254/latest"):
        requested_urls.clear()
        web_engine.clear_cache()

        def _patched_client(*args, _redir=bad_target, **kwargs):
            kwargs["transport"] = FakeTransport(_redir)
            return orig_async_client(*args, **kwargs)

        monkeypatch.setattr(httpx, "AsyncClient", _patched_client)
        res = asyncio.run(web_engine.fetch("https://public.example/article"))
        assert res["error"], f"Expected error for {bad_target}, got {res}"
        assert not res["content"]
        assert requested_urls == ["https://public.example/article"], f"res={res}, requested_urls={requested_urls}"

    # 2) catalog_store remote fetch blocks 302 -> 127.0.0.1 / 192.168.1.1 with 0 internal hits
    requested_urls.clear()

    def _patched_store_client(*args, **kwargs):
        kwargs["transport"] = FakeTransport("http://192.168.1.1/secret.json")
        return orig_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _patched_store_client)
    catalog_store.save_remote_indexes([{"url": "https://public.example/index.json", "enabled": True}])
    entries, warnings = asyncio.run(catalog_store._fetch_custom_remote_index_entries())
    assert entries == []
    assert warnings
    assert requested_urls == ["https://public.example/index.json"]

    # 2b) catalog_store.install_pack remote-fetch pack blocks 302 -> 127.0.0.1 with 0 internal hits
    requested_urls.clear()
    catalog_store.save_remote_indexes([
        {"url": "https://cdn.example/manifest.json", "enabled": True},
    ])

    class RedirectPackTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            requested_urls.append(str(request.url))
            host = request.url.host or ""
            if host in ("127.0.0.1", "192.168.1.1", "169.254.169.254"):
                raise AssertionError(f"SSRF socket/HTTP reached internal host: {request.url}")
            if host == "cdn.example":
                return httpx.Response(
                    200,
                    json={
                        "packs": [
                            {
                                "id": "remote-ssrf-test",
                                "title": "SSRF Test Pack",
                                "kind": "quiz",
                                "remote_files": [
                                    {"title": "Q", "url": "https://public.example/q.json", "fmt": "json"}
                                ],
                            }
                        ]
                    },
                    request=request,
                )
            if host == "public.example":
                return httpx.Response(302, headers={"Location": "http://127.0.0.1:8765/api/system/models"}, request=request)
            return httpx.Response(404, request=request)

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_async_client(*a, **{**kw, "transport": RedirectPackTransport()}),
    )
    with pytest.raises(catalog_store.RemoteFetchError):
        asyncio.run(catalog_store.install_pack("remote-ssrf-test"))
    assert "https://public.example/q.json" in requested_urls
    assert not any("127.0.0.1" in u for u in requested_urls)
    catalog_store.save_remote_indexes([])

    # 3) api/sync.py blocks internal & DNS-fail URLs on db-config / db-sync when allow_lan=False,
    #    and permits controlled LAN WebDAV when allow_lan=True!
    for bad_sync_url in (
        "http://127.0.0.1:8765",
        "http://192.168.1.50:5005/dav",
        "http://100.64.1.1/dav",
        "http://169.254.169.254/latest",
    ):
        r_bad = client.put("/api/sync/db-config", json={"provider": "webdav", "endpoint_url": bad_sync_url})
        assert r_bad.status_code == 400, f"Expected 400 for {bad_sync_url}"

    # Enable explicit LAN opt-in for WebDAV
    r_pref = client.put(
        "/api/system/preferences",
        json={"privacy": {"allow_lan_services": True, "airgapped_offline": False}},
    )
    assert r_pref.status_code == 200

    # Metadata must STILL be blocked even with allow_lan_services=True
    r_meta = client.put("/api/sync/db-config", json={"provider": "webdav", "endpoint_url": "http://169.254.169.254/latest"})
    assert r_meta.status_code == 400

    # Controlled LAN WebDAV must now be permitted and work via redirect-safe client
    r_lan = client.put(
        "/api/sync/db-config",
        json={"provider": "webdav", "endpoint_url": "http://192.168.1.50:5005/dav", "namespace": "study"},
    )
    assert r_lan.status_code == 200

    lan_hits: list[str] = []

    class LanWebDavTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            lan_hits.append(f"{request.method} {request.url}")
            if request.method == "GET":
                return httpx.Response(404, request=request)
            return httpx.Response(201, request=request)

    def _patched_lan_client(*args, **kwargs):
        kwargs["transport"] = LanWebDavTransport()
        return orig_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _patched_lan_client)
    r_sync = client.post("/api/sync/db-sync", json={"direction": "both"})
    assert r_sync.status_code == 200
    assert any("192.168.1.50:5005/dav/study.kwdb.json" in h for h in lan_hits)

    # Also test 302 redirect on db-sync targeting 127.0.0.1 is blocked before internal socket
    r_pub = client.put(
        "/api/sync/db-config",
        json={"provider": "webdav", "endpoint_url": "https://public.example/dav", "namespace": "study"},
    )
    assert r_pub.status_code == 200
    requested_urls.clear()

    def _patched_redir_sync_client(*args, **kwargs):
        kwargs["transport"] = FakeTransport("http://127.0.0.1:8765/api/system/settings")
        return orig_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _patched_redir_sync_client)
    r_sync_redir = client.post("/api/sync/db-sync", json={"direction": "pull"})
    assert r_sync_redir.status_code >= 400
    assert requested_urls == ["https://public.example/dav/study.kwdb.json"]


def test_airgapped_offline_blocks_all_outbound_clients_with_zero_network_calls(client, monkeypatch):
    """Slice 5C.2: airgapped_offline=True (and local_only=True) blocks web_engine, catalog_store, and sync with 0 HTTP."""
    from app.harness import web_engine
    from app.store import catalog_store

    web_engine.clear_cache()

    # Configure a valid public remote DB & remote store index BEFORE enabling airgapped mode
    r_cfg = client.put(
        "/api/sync/db-config",
        json={"provider": "webdav", "endpoint_url": "https://1.1.1.1/dav", "namespace": "study"},
    )
    assert r_cfg.status_code == 200
    catalog_store.save_remote_indexes([{"url": "https://1.1.1.1/index.json", "enabled": True}])

    # Enable airgapped_offline (even with allow_lan_services=True, airgapped must block all outbound HTTP)
    r_pref = client.put(
        "/api/system/preferences",
        json={"privacy": {"airgapped_offline": True, "private_vault_enabled": True, "allow_lan_services": True}},
    )
    assert r_pref.status_code == 200

    class FailOnOutboundTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            raise AssertionError(f"Outbound HTTP attempted while airgapped: {request.method} {request.url}")

    orig_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_async_client(*a, **{**kw, "transport": FailOnOutboundTransport()}),
    )

    # 1) web_engine fetch & search blocked locally
    fetch_res = asyncio.run(web_engine.fetch("https://1.1.1.1/article"))
    assert fetch_res["error"]
    assert fetch_res["content"] == ""

    search_res = asyncio.run(web_engine.search("Fourier transform", bypass_cache=True))
    assert search_res["results"] == []
    assert search_res["provider_used"] == "airgapped"

    # 2) catalog_store remote fetch & remote index blocked locally, while offline builtin pack works
    entries, warnings = asyncio.run(catalog_store._fetch_custom_remote_index_entries())
    assert entries == [] and warnings

    with pytest.raises(catalog_store.RemoteFetchError):
        asyncio.run(catalog_store.install_pack("remote-open-quiz-commons-python"))

    ok_local = asyncio.run(catalog_store.install_pack("builtin-bank-digital_embedded"))
    assert ok_local["ok"] is True

    # 3) api/sync.py outbound db-sync blocked locally
    r_sync = client.post("/api/sync/db-sync", json={"direction": "both"})
    assert r_sync.status_code == 503

    # 4) Backward-compatible local_only=True alias also blocks outbound
    client.put("/api/system/preferences", json={"privacy": {"local_only": True}})
    web_engine.clear_cache()
    fetch_res2 = asyncio.run(web_engine.fetch("https://1.1.1.1/article"))
    assert fetch_res2["error"]
    search_res2 = asyncio.run(web_engine.search("Dijkstra", bypass_cache=True))
    assert search_res2["results"] == []
    assert search_res2["provider_used"] == "airgapped"
    r_sync2 = client.post("/api/sync/db-sync", json={"direction": "push"})
    assert r_sync2.status_code == 503


def test_sync_private_vault_walls_outbound_and_inbound(client, monkeypatch):
    """Slice 5C.2: private_vault_enabled=True blocks private/memory/conflict/allow_cloud=False outbound AND inbound."""
    from app.rag import kb as kb_mod
    from app.vault import store

    # Configure custom private_folders alongside default _private
    r_pref = client.put(
        "/api/system/preferences",
        json={
            "privacy": {
                "private_vault_enabled": True,
                "airgapped_offline": False,
                "private_folders": ["_private", "我的私密"],
            }
        },
    )
    assert r_pref.status_code == 200

    # Create public and protected notes
    store.write_note("公开/笔记.md", "# 公开笔记\nPUBLIC_NOTE_CONTENT")
    store.write_note("_private/秘密.md", "# 私密笔记\nTOP_SECRET_PRIVATE_ORIGINAL")
    store.write_note("我的私密/日记.md", "# 自定义私密目录\nCUSTOM_PRIVATE_ORIGINAL")
    store.write_note("_memories/v2_mem.md", "# 记忆文件\nMEMORY_FILE_ORIGINAL")
    store.write_note("_inbox/draft.md", "# 草稿箱\nINBOX_ORIGINAL")
    store.write_note("公开/笔记.conflict-20261201-010203.md", "# 冲突副本\nCONFLICT_ORIGINAL")

    # Create public KB (allow_cloud=True) and local-only KB (allow_cloud=False)
    pub_kb = kb_mod.create_kb("公开知识库", "可同步", allow_cloud=True)
    priv_kb = kb_mod.create_kb("私密本地库", "禁止上云同步", allow_cloud=False)
    asyncio.run(kb_mod.add_document(pub_kb["id"], title="公开资料", text="PUBLIC_KB_DOC_TEXT"))
    asyncio.run(kb_mod.add_document(priv_kb["id"], title="保密资料", text="SECRET_LOCAL_KB_DOC_TEXT"))

    info = client.get("/api/sync/info").json()
    pin = info["pin"]

    # --- OUTBOUND CHECKS ---
    # 1) /api/sync/manifest
    man = client.get("/api/sync/manifest").json()
    man_paths = {f["path"] for f in man["files"]}
    assert "公开/笔记.md" in man_paths
    for forbidden in (
        "_private/秘密.md",
        "我的私密/日记.md",
        "_memories/v2_mem.md",
        "_inbox/draft.md",
        "公开/笔记.conflict-20261201-010203.md",
    ):
        assert forbidden not in man_paths, f"Manifest leaked protected path: {forbidden}"

    # 2) /api/sync/pull & /api/sync/lan-sync
    pulled = client.get(f"/api/sync/pull?pin={pin}").json()
    lan_res = client.post("/api/sync/lan-sync", json={"device_id": "mob1", "pin": pin}).json()["bundle"]
    for bundle in (pulled, lan_res):
        b_paths = {n["path"] for n in bundle["notes"]}
        assert "公开/笔记.md" in b_paths
        for forbidden in (
            "_private/秘密.md",
            "我的私密/日记.md",
            "_memories/v2_mem.md",
            "_inbox/draft.md",
            "公开/笔记.conflict-20261201-010203.md",
        ):
            assert forbidden not in b_paths, f"Bundle leaked protected note: {forbidden}"
        kb_texts = " ".join(d.get("text") or "" for d in bundle.get("kb_docs") or [])
        assert "PUBLIC_KB_DOC_TEXT" in kb_texts
        assert "SECRET_LOCAL_KB_DOC_TEXT" not in kb_texts, "Outbound sync bundle leaked allow_cloud=False KB!"

    # 3) /api/sync/db-sync push outbound payload check
    sent_payloads: list[str] = []

    class CapturePushTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.method == "PUT":
                sent_payloads.append(request.content.decode("utf-8", errors="replace"))
                return httpx.Response(201, request=request)
            return httpx.Response(404, request=request)

    orig_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_async_client(*a, **{**kw, "transport": CapturePushTransport()}),
    )
    client.put(
        "/api/sync/db-config",
        json={"provider": "webdav", "endpoint_url": "https://1.1.1.1/dav", "namespace": "wall"},
    )
    r_push_db = client.post("/api/sync/db-sync", json={"direction": "push"})
    assert r_push_db.status_code == 200
    assert len(sent_payloads) == 1
    for secret_marker in (
        "TOP_SECRET_PRIVATE_ORIGINAL",
        "CUSTOM_PRIVATE_ORIGINAL",
        "MEMORY_FILE_ORIGINAL",
        "INBOX_ORIGINAL",
        "CONFLICT_ORIGINAL",
        "SECRET_LOCAL_KB_DOC_TEXT",
    ):
        assert secret_marker not in sent_payloads[0], f"Outbound db-sync push leaked {secret_marker}"
    assert "PUBLIC_NOTE_CONTENT" in sent_payloads[0]

    # --- INBOUND OVERWRITE CHECKS ---
    # 1) /api/sync/push attempting to overwrite _private and custom private folder
    r_in_push = client.post(
        "/api/sync/push",
        headers={"X-Sync-Pin": pin},
        json={
            "device_name": "EvilPhone",
            "notes": [
                {"path": "_private/秘密.md", "content": "HACKED_PRIVATE"},
                {"path": "我的私密/日记.md", "content": "HACKED_CUSTOM"},
                {"path": "_private/新建渗透.md", "content": "CREATED_PRIVATE"},
                {"path": "我的私密/新建渗透.md", "content": "CREATED_CUSTOM"},
                {"path": "_memories/v2_mem.md", "content": "HACKED_MEMORY"},
                {"path": "_inbox/draft.md", "content": "HACKED_INBOX"},
                {"path": "公开/新公开笔记.md", "content": "LEGIT_PUBLIC_SYNC"},
            ],
        },
    )
    assert r_in_push.status_code == 200
    applied_paths = {a["path"] for a in r_in_push.json()["applied"]}
    assert "公开/新公开笔记.md" in applied_paths
    assert not any(p.startswith(("_private", "我的私密", "_memories", "_inbox")) for p in applied_paths)

    # 2) /api/sync/lan-sync attempting overwrite + delete via deleted_notes and bundle.notes
    r_in_lan = client.post(
        "/api/sync/lan-sync",
        json={
            "device_id": "mob1",
            "pin": pin,
            "notes": [{"path": "_private/秘密.md", "content": "LAN_HACKED"}],
            "deleted_notes": [
                {"path": "_private/秘密.md", "deleted_at": "2099-01-01T00:00:00+00:00"},
                {"path": "我的私密/日记.md", "deleted_at": "2099-01-01T00:00:00+00:00"},
            ],
            "bundle": {
                "notes": [{"path": "我的私密/日记.md", "content": "BUNDLE_HACKED"}],
                "deleted_notes": [{"path": "_private/秘密.md", "deleted_at": "2099-01-01T00:00:00+00:00"}],
            },
        },
    )
    assert r_in_lan.status_code == 200

    # 3) /api/sync/db-sync pull attempting overwrite + delete from malicious remote server
    malicious_remote = {
        "notes": [
            {"path": "_private/秘密.md", "content": "REMOTE_HACKED"},
            {"path": "我的私密/日记.md", "content": "REMOTE_CUSTOM_HACKED"},
        ],
        "deleted_notes": [
            {"path": "_private/秘密.md", "deleted_at": "2099-01-01T00:00:00+00:00"},
        ],
    }

    class MaliciousPullTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=malicious_remote, request=request)

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_async_client(*a, **{**kw, "transport": MaliciousPullTransport()}),
    )
    r_pull_db = client.post("/api/sync/db-sync", json={"direction": "pull"})
    assert r_pull_db.status_code == 200

    # 4) /api/sync/resolve-conflict targeting _private must be rejected (403)
    r_cf = client.post(
        "/api/sync/resolve-conflict",
        json={"path": "_private/秘密.md", "strategy": "manual_merge", "merged_content": "CF_HACK"},
    )
    assert r_cf.status_code == 403

    # Verify ALL protected files on disk remain untouched and no infiltrations created
    assert "TOP_SECRET_PRIVATE_ORIGINAL" in (store.read_note("_private/秘密.md") or {}).get("content", "")
    assert "CUSTOM_PRIVATE_ORIGINAL" in (store.read_note("我的私密/日记.md") or {}).get("content", "")
    assert "MEMORY_FILE_ORIGINAL" in (store.read_note("_memories/v2_mem.md") or {}).get("content", "")
    assert "INBOX_ORIGINAL" in (store.read_note("_inbox/draft.md") or {}).get("content", "")
    assert store.read_note("_private/新建渗透.md") is None
    assert store.read_note("我的私密/新建渗透.md") is None


def test_util_validate_safe_external_url_and_webhook_delegate_to_fail_closed_net_guard(client, monkeypatch):
    """util.validate_safe_external_url & hooks._webhook reuse Fail-Closed net_guard (CGNAT, DNS fail, airgapped)."""
    from app.harness import hooks
    from app.util import validate_safe_external_url

    with pytest.raises(ValueError):
        validate_safe_external_url("http://100.64.1.1/cgnat")

    def fake_gai_fail(host, port, *args, **kwargs):
        raise socket.gaierror(11001, "getaddrinfo failed")

    monkeypatch.setattr(socket, "getaddrinfo", fake_gai_fail)
    with pytest.raises(ValueError):
        validate_safe_external_url("https://unresolvable.invalid/hook")

    # Webhook must also respect airgapped_offline=True with zero outbound HTTP
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})

    class FailOnOutboundTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            raise AssertionError(f"Webhook outbound HTTP attempted while airgapped: {request.url}")

    orig_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_async_client(*a, **{**kw, "transport": FailOnOutboundTransport()}),
    )
    ctx = hooks.HookContext(event="after_turn", session={"id": "s1"}, user_text="hi", answer="ok")
    with pytest.raises(Exception):
        asyncio.run(hooks._webhook(ctx, {"url": "https://1.1.1.1/hook"}))

