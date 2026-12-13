"""Audit Pass 1 regression tests: backend security, privacy, isolation, and data integrity."""
from __future__ import annotations

import os
from pathlib import Path

import pytest


# ===========================================================================
# Slice 1: Runtime data path isolation (config.py & store/catalog_store.py)
# ===========================================================================
def test_slice1_config_user_data_subdirs_and_testing_fail_closed(monkeypatch, tmp_path):
    """config.USER_DATA_SUBDIRS covers all user data directories; data_dir/vault_dir fail closed when KW_TESTING=1 and env unset."""
    from app import config

    # Canonical USER_DATA_SUBDIRS tuple must cover every user data dir
    assert isinstance(config.USER_DATA_SUBDIRS, tuple)
    for required in (
        "memories",
        "memory_v6",
        "memory_lab",
        "downloaded_kbs",
        "media_uploads",
        "project_uploads",
        "tool_outputs",
        "workspace",
        "backups",
        "snapshots",
        "exports",
    ):
        assert required in config.USER_DATA_SUBDIRS, f"Missing {required} in USER_DATA_SUBDIRS"

    # Fail closed under KW_TESTING=1 when KW_DATA is unset or blank
    monkeypatch.setenv("KW_TESTING", "1")
    monkeypatch.delenv("KW_DATA", raising=False)
    with pytest.raises(RuntimeError, match="KW_DATA"):
        config.data_dir()

    monkeypatch.setenv("KW_DATA", "   ")
    with pytest.raises(RuntimeError, match="KW_DATA"):
        config.data_dir()

    # Restore KW_DATA, unset KW_VAULT -> vault_dir must fail closed
    monkeypatch.setenv("KW_DATA", str(tmp_path / "iso_data"))
    monkeypatch.delenv("KW_VAULT", raising=False)
    with pytest.raises(RuntimeError, match="KW_VAULT"):
        config.vault_dir()

    monkeypatch.setenv("KW_VAULT", "")
    with pytest.raises(RuntimeError, match="KW_VAULT"):
        config.vault_dir()

    # With both set, both resolve cleanly inside tmp_path
    monkeypatch.setenv("KW_VAULT", str(tmp_path / "iso_vault"))
    assert config.data_dir().resolve() == (tmp_path / "iso_data").resolve()
    assert config.vault_dir().resolve() == (tmp_path / "iso_vault").resolve()


def test_slice1_catalog_store_paths_resolve_inside_kw_data(tmp_path):
    """catalog_store._index_file() and _downloaded_kbs_dir() must resolve inside KW_DATA, never repo backend/data."""
    from app import config
    from app.store import catalog_store

    data_root = config.data_dir().resolve()
    idx_file = catalog_store._index_file().resolve()
    dl_dir = catalog_store._downloaded_kbs_dir().resolve()

    assert idx_file == (data_root / "store_catalog_index.json").resolve()
    assert dl_dir == (data_root / "downloaded_kbs").resolve()
    assert idx_file.is_relative_to(data_root)
    assert dl_dir.is_relative_to(data_root)

    # Read-only seed packs root stays at repo knowweave-content-packs
    assert catalog_store._seed_packs_root().name == "knowweave-content-packs"
    assert catalog_store._tracked_index_file().parent.name == "knowweave-content-packs"

    # Placing a local index override in KW_DATA is picked up without touching repo backend/data
    idx_file.write_text(
        '{"stages": ["AuditTestStage"], "subjects": [], "curated_stage_packs": [], "remote_packs": [], "link_only_entries": []}',
        encoding="utf-8",
    )
    loaded = catalog_store._load_index_json()
    assert "AuditTestStage" in loaded.get("stages", [])


# ===========================================================================
# Slice 2: memory/lab.py run_eval() process/env/DB isolation
# ===========================================================================
def test_slice2_memory_lab_run_eval_never_mutates_live_env_or_db_connection(monkeypatch):
    """lab.run_eval() must run in an isolated child process without mutating live os.environ or calling db.reset_connection()."""
    import asyncio
    from app import db
    from app.memory import lab

    db.set_setting("live_canary_slice2", "untouched_value_999")
    orig_data = os.environ["KW_DATA"]
    orig_vault = os.environ["KW_VAULT"]
    orig_conn = db.conn()

    reset_calls: list[int] = []
    orig_reset = db.reset_connection

    def _forbidden_reset():
        reset_calls.append(1)
        return orig_reset()

    monkeypatch.setattr(db, "reset_connection", _forbidden_reset)

    env_drift: list[tuple[str | None, str | None]] = []

    async def _run_with_watcher():
        done = asyncio.Event()

        async def _watch():
            while not done.is_set():
                cur_d = os.environ.get("KW_DATA")
                cur_v = os.environ.get("KW_VAULT")
                if cur_d != orig_data or cur_v != orig_vault:
                    env_drift.append((cur_d, cur_v))
                assert db.get_setting("live_canary_slice2") == "untouched_value_999"
                await asyncio.sleep(0.005)

        watcher = asyncio.create_task(_watch())
        try:
            return await lab.run_eval(["v0", "v6"], days=30)
        finally:
            done.set()
            await watcher

    res = asyncio.run(_run_with_watcher())
    assert reset_calls == [], "run_eval must never call db.reset_connection() in the live process"
    assert env_drift == [], f"run_eval mutated live process env: {env_drift}"
    assert os.environ["KW_DATA"] == orig_data
    assert os.environ["KW_VAULT"] == orig_vault
    assert db.conn() is orig_conn
    assert db.get_setting("live_canary_slice2") == "untouched_value_999"

    scores = {r["strategy"]: r["overall"] for r in res["results"]}
    assert scores["v0"] == 0.0
    assert scores["v6"] > scores["v0"]
    assert any(r["id"] == res["id"] for r in lab.list_evals(limit=5))


# ===========================================================================
# Slice 3: main.py default-deny non-loopback, strict loopback CORS, Host check, /api/vault/asset SVG sandbox
# ===========================================================================
def _asgi_call(scope_client, method: str, path: str, *, headers=None, json_body=None):
    import asyncio
    import httpx
    from app.main import app as fastapi_app

    async def _run():
        async def _wrapped(scope, receive, send):
            patched = dict(scope)
            patched["client"] = scope_client
            await fastapi_app(patched, receive, send)

        transport = httpx.ASGITransport(app=_wrapped)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as cli:
            return await cli.request(method, path, headers=headers, json=json_body)

    return asyncio.run(_run())


def test_slice3_default_deny_non_loopback_and_lan_sync_allowlist(client):
    """Non-loopback clients are default-denied (403) on all non-allowlisted routes; LAN-sync allowlist remains accessible."""
    # Non-allowlisted routes MUST be rejected with 403 for non-loopback client
    for method, path in (
        ("GET", "/api/notes"),
        ("GET", "/api/chat/sessions"),
        ("GET", "/api/system/models"),
        ("GET", "/api/kb"),
        ("GET", "/api/graph/concepts"),
        ("GET", "/api/memory/strategies"),
    ):
        r = _asgi_call(("192.168.1.77", 54321), method, path)
        assert r.status_code == 403, f"Expected 403 for remote {method} {path}, got {r.status_code}"
        body = r.json()
        assert body.get("error_code") == "ERR_FORBIDDEN"

    # Explicit LAN-sync allowlist routes remain reachable by non-loopback clients
    r_health = _asgi_call(("192.168.1.77", 54321), "GET", "/api/health")
    assert r_health.status_code == 200
    r_ping = _asgi_call(("192.168.1.77", 54321), "GET", "/api/sync/ping")
    assert r_ping.status_code == 200
    r_info = _asgi_call(("192.168.1.77", 54321), "GET", "/api/sync/info")
    assert r_info.status_code == 200 and r_info.json()["pin_redacted"] is True

    # Loopback client continues to work normally
    assert client.get("/api/notes/tree").status_code == 200
    assert client.get("/api/system/models").status_code == 200


def test_slice3_strict_loopback_cors_and_host_dns_rebinding_guard(client):
    """Loopback-only routes reject LAN & external origins; Host header rejects DNS-rebinding domains."""
    # LAN origins MUST be rejected on loopback-only routes (and never echoed in ACAO)
    for bad_origin in (
        "http://192.168.1.50:8765",
        "http://10.0.0.9:3000",
        "http://172.16.1.2:8080",
        "https://evil.example.com",
    ):
        r = client.get("/api/notes", headers={"Origin": bad_origin})
        assert r.status_code == 403, f"Expected 403 for origin={bad_origin}, got {r.status_code}"
        assert r.json().get("error_code") == "ERR_UNTRUSTED_ORIGIN"
        assert r.headers.get("access-control-allow-origin") != bad_origin

    # Loopback / native app origins allowed on loopback routes
    for ok_origin in (
        "http://127.0.0.1:8765",
        "http://localhost:8765",
        "http://[::1]:8765",
        "capacitor://localhost",
        "https://localhost",
        "app://localhost",
    ):
        r_ok = client.get("/api/notes/tree", headers={"Origin": ok_origin})
        assert r_ok.status_code == 200, f"Expected 200 for ok_origin={ok_origin}, got {r_ok.status_code}"

    # Loopback client MUST reject LAN origins even on /api/sync/* (prevents LAN website CSRF/exfiltration via 127.0.0.1!)
    for sync_path in ("/api/sync/info", "/api/sync/pull"):
        r_lan_loop = client.get(sync_path, headers={"Origin": "http://192.168.1.50:8765"})
        assert r_lan_loop.status_code == 403, f"Loopback client accepted LAN origin on {sync_path}: {r_lan_loop.status_code}"
        assert r_lan_loop.json().get("error_code") == "ERR_UNTRUSTED_ORIGIN"
        assert r_lan_loop.headers.get("access-control-allow-origin") != "http://192.168.1.50:8765"

    # Non-loopback LAN peer on LAN-sync allowlist is allowed with RFC1918 LAN origin (and pin stays redacted)
    r_lan_peer = _asgi_call(
        ("192.168.1.50", 54321),
        "GET",
        "/api/sync/info",
        headers={"origin": "http://192.168.1.50:8765"},
    )
    assert r_lan_peer.status_code == 200
    assert r_lan_peer.json().get("pin_redacted") is True
    assert r_lan_peer.headers.get("access-control-allow-origin") == "http://192.168.1.50:8765"

    # Shared-ISP CGNAT origin (100.64.0.0/10) is NEVER accepted as a LAN CORS origin
    r_cgnat_origin = _asgi_call(
        ("192.168.1.50", 54321),
        "GET",
        "/api/sync/info",
        headers={"origin": "http://100.64.1.2:8765"},
    )
    assert r_cgnat_origin.status_code == 403
    assert r_cgnat_origin.json().get("error_code") == "ERR_UNTRUSTED_ORIGIN"

    # DNS rebinding Host header rejected with 403
    r_rebind = client.get("/api/notes", headers={"Host": "attacker-rebind.evil.com:8765"})
    assert r_rebind.status_code == 403

    # Trusted Host headers allowed
    for ok_host in ("localhost:8765", "127.0.0.1:8765", "[::1]:8765", "testserver", "192.168.1.12:8765"):
        r_h = client.get("/api/health", headers={"Host": ok_host})
        assert r_h.status_code == 200, f"Expected 200 for Host={ok_host}, got {r_h.status_code}"


def test_slice3_vault_asset_svg_sandbox_headers(client):
    """GET /api/vault/asset emits strict CSP sandbox + nosniff, and Content-Disposition: attachment for .svg."""
    from app import config

    vroot = config.vault_dir()
    (vroot / "diagram.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    (vroot / "vector.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', encoding="utf-8")

    r_png = client.get("/api/vault/asset", params={"path": "diagram.png"})
    assert r_png.status_code == 200
    assert r_png.headers.get("content-security-policy") == "default-src 'none'; sandbox"
    assert r_png.headers.get("x-content-type-options") == "nosniff"
    assert "attachment" not in (r_png.headers.get("content-disposition") or "").lower()

    r_svg = client.get("/api/vault/asset", params={"path": "vector.svg"})
    assert r_svg.status_code == 200
    assert r_svg.headers.get("content-security-policy") == "default-src 'none'; sandbox"
    assert r_svg.headers.get("x-content-type-options") == "nosniff"
    assert (r_svg.headers.get("content-disposition") or "").lower().startswith("attachment")


# ===========================================================================
# Slice 4: net_guard cross-origin redirect credential stripping & fail-closed privacy prefs SSOT
# ===========================================================================
def test_slice4_safe_request_strips_credentials_on_cross_origin_redirect_only(monkeypatch):
    """safe_request strips auth, cookies, and sensitive headers on cross-origin redirects while preserving them same-origin."""
    import asyncio
    import socket
    import httpx
    from app import net_guard

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))],
    )

    seen_calls: list[dict] = []

    class _FakeClient:
        async def request(self, method, url, **kwargs):
            seen_calls.append({"method": method, "url": url, "kwargs": dict(kwargs)})
            req = httpx.Request(method, url)
            if url == "https://origin-a.example/start":
                return httpx.Response(302, headers={"Location": "https://origin-b.example/land"}, request=req)
            if url == "https://origin-a.example/same1":
                return httpx.Response(302, headers={"Location": "https://origin-a.example/same2"}, request=req)
            return httpx.Response(200, text="ok", request=req)

    # 1) Cross-origin redirect: auth, cookies, query params, and all sensitive headers stripped
    resp_x = asyncio.run(
        net_guard.safe_request(
            _FakeClient(),
            "GET",
            "https://origin-a.example/start",
            params={"key": "secret-query-param"},
            auth=("user", "pass"),
            cookies={"sid": "secret-cookie"},
            headers={
                "Authorization": "Bearer secret-tok",
                "Proxy-Authorization": "Basic proxy-tok",
                "Cookie": "raw=secret",
                "apikey": "k1",
                "X-Api-Key": "k2",
                "X-Auth-Token": "k3",
                "Accept": "application/json",
            },
        )
    )
    assert resp_x.status_code == 200
    assert len(seen_calls) == 2
    assert seen_calls[0]["kwargs"].get("params") == {"key": "secret-query-param"}
    hop2 = seen_calls[1]["kwargs"]
    assert "auth" not in hop2
    assert "cookies" not in hop2
    assert "params" not in hop2
    hop2_hdrs_low = {k.lower(): v for k, v in (hop2.get("headers") or {}).items()}
    for stripped in ("authorization", "proxy-authorization", "cookie", "apikey", "x-api-key", "x-auth-token"):
        assert stripped not in hop2_hdrs_low, f"Sensitive header {stripped} leaked across origin redirect!"
    assert hop2_hdrs_low.get("accept") == "application/json"

    # 2) Same-origin redirect: credentials preserved
    seen_calls.clear()
    resp_s = asyncio.run(
        net_guard.safe_request(
            _FakeClient(),
            "GET",
            "https://origin-a.example/same1",
            auth=("user", "pass"),
            cookies={"sid": "same-cookie"},
            headers={"Authorization": "Bearer keep-me", "Accept": "application/json"},
        )
    )
    assert resp_s.status_code == 200
    assert len(seen_calls) == 2
    hop2_same = seen_calls[1]["kwargs"]
    assert hop2_same.get("auth") == ("user", "pass")
    assert hop2_same.get("cookies") == {"sid": "same-cookie"}
    assert {k.lower(): v for k, v in (hop2_same.get("headers") or {}).items()}.get("authorization") == "Bearer keep-me"


def test_slice4_privacy_prefs_fail_closed_and_no_nameerror(monkeypatch, caplog):
    """DB read errors in privacy prefs fail closed (never flip airgapped to False) and registry._privacy_prefs() never NameErrors."""
    import logging
    from app import config, db, net_guard
    from app.providers import registry

    # Set airgapped_offline=True in DB first
    db.set_setting("user_preferences", {"privacy": {"airgapped_offline": True, "private_vault_enabled": True}})
    assert config.is_airgapped_offline() is True
    assert net_guard.get_privacy_flags()["airgapped"] is True
    assert registry.is_airgapped_offline() is True

    # Simulate DB read failure -> MUST fail closed (airgapped stays True, logs warning, zero NameError!)
    def _boom_setting(key, default=None):
        raise RuntimeError("simulated sqlite lock failure")

    monkeypatch.setattr(db, "get_setting", _boom_setting)
    with caplog.at_level(logging.WARNING):
        priv_reg = registry._privacy_prefs()
        assert isinstance(priv_reg, dict)
        assert registry.is_airgapped_offline() is True
        assert net_guard.get_privacy_flags()["airgapped"] is True
        assert config.is_airgapped_offline() is True
        assert config.is_lan_allowed("ollama") is False
    assert any("privacy" in rec.message.lower() for rec in caplog.records)


# ===========================================================================
# Slice 5: Provider DPAPI lock/corrupt fail-closed, legacy migration, base_url SSRF & cross-host key clear,
#          runtime LLM SSRF, openai_compat zero-CJK SSE, mDNS airgapped/leak, exercises dead Tavily removal
# ===========================================================================
def test_slice5_dpapi_corrupt_fails_closed_and_legacy_migration_preserves_on_failure(monkeypatch, tmp_path):
    """Corrupt secrets.dpapi must raise fail-closed (never wipe file); failed legacy migration must NOT unlink secrets.json."""
    import importlib
    import json
    import sys
    from app.providers import registry

    reg = importlib.reload(registry)
    monkeypatch.delenv("KW_TESTING", raising=False)
    monkeypatch.delenv("PYTHON_KEYRING_BACKEND", raising=False)

    class _NoKeyring:
        @staticmethod
        def get_keyring():
            raise RuntimeError("no keyring")

    monkeypatch.setitem(sys.modules, "keyring", _NoKeyring())

    # 1) Legacy migration failure MUST preserve secrets.json (never delete in finally!)
    legacy_file = Path(os.environ["KW_DATA"]) / "secrets.json"
    legacy_payload = {"m_legacy_keep": "tok-legacy-preserve-111"}
    legacy_file.write_text(json.dumps(legacy_payload), encoding="utf-8")

    def _boom_store(mid, val):
        raise OSError("simulated dpapi/keyring store failure")

    monkeypatch.setattr(reg, "_store_secret_no_migrate", _boom_store)
    with pytest.raises(OSError):
        reg._migrate_legacy_secrets()
    assert legacy_file.exists(), "secrets.json was deleted even though migration failed!"
    assert json.loads(legacy_file.read_text(encoding="utf-8")) == legacy_payload
    legacy_file.unlink()

    # 2) Corrupt secrets.dpapi MUST raise fail-closed on read and write (never silently return {} and wipe!)
    if os.name == "nt":
        dpapi_file = Path(os.environ["KW_DATA"]) / "secrets.dpapi"
        corrupt_bytes = b"CORRUPTED_NON_DPAPI_PAYLOAD_KEEP_ME"
        dpapi_file.write_bytes(corrupt_bytes)

        with pytest.raises(OSError):
            reg._read_dpapi_map()

        reg_clean = importlib.reload(registry)
        monkeypatch.setitem(sys.modules, "keyring", _NoKeyring())
        with pytest.raises(OSError):
            reg_clean._store_secret_no_migrate("m_new", "tok-new-222")
        assert dpapi_file.read_bytes() == corrupt_bytes, "Corrupt DPAPI file was overwritten/wiped!"


def test_slice5_model_base_url_ssrf_and_cross_host_key_clearing(monkeypatch):
    """save_model/batch_update_group/sync_provider_models reject SSRF URLs and clear stored keys when origin changes."""
    import asyncio
    import socket
    from app import db
    from app.providers import registry
    from app.providers.base import Message, ProviderError

    # 1) Forbidden SSRF URLs rejected at save/batch/sync time
    for bad_url in (
        "http://169.254.169.254/latest/meta-data",
        "http://metadata.google.internal/computeMetadata/v1",
        "http://100.64.0.1/v1",
        "http://[fe80::1]/v1",
        "file:///etc/passwd",
        "ftp://example.com/v1",
    ):
        with pytest.raises(ValueError):
            registry.save_model({"name": "BadSSRF", "provider": "openai", "model": "gpt-bad", "base_url": bad_url})

    # 2) Changing (scheme, host, port) on existing model without new api_key CLEARS stored key
    m = registry.save_model({
        "name": "VendorA",
        "provider": "openai",
        "model": "gpt-a",
        "base_url": "https://api.vendor-a.example/v1",
        "api_key": "tok-vendor-a-secret-999",
    })
    assert registry.get_api_key(m["id"]) == "tok-vendor-a-secret-999"

    # Same-origin path change keeps key
    registry.save_model({"base_url": "https://api.vendor-a.example/v2"}, model_id=m["id"])
    assert registry.get_api_key(m["id"]) == "tok-vendor-a-secret-999"

    # Cross-host change without new api_key MUST clear stored key!
    registry.save_model({"base_url": "https://evil.vendor-b.example/v1"}, model_id=m["id"])
    assert registry.get_api_key(m["id"]) is None

    # Same rule for batch_update_group
    registry.set_api_key(m["id"], "tok-batch-secret-888")
    assert registry.get_api_key(m["id"]) == "tok-batch-secret-888"
    with pytest.raises(ValueError):
        registry.batch_update_group([m["id"]], base_url="http://169.254.169.254/v1")
    registry.batch_update_group([m["id"]], base_url="https://api.vendor-c.example/v1")
    assert registry.get_api_key(m["id"]) is None

    # Same rule for sync_provider_models (must reject SSRF & clear key on origin change)
    with pytest.raises(ValueError):
        registry.sync_provider_models(
            provider_id="p_evil",
            base_url="http://169.254.169.254/v1",
            models_list=[{"id": "m1"}],
        )
    m_sync = registry.save_model({
        "name": "SyncGrp",
        "provider": "openai",
        "model": "sync-1",
        "base_url": "https://api.sync-old.example/v1",
        "api_key": "tok-sync-old-777",
        "extra": {"provider_id": "grp_sync_test"},
    })
    assert registry.get_api_key(m_sync["id"]) == "tok-sync-old-777"
    registry.sync_provider_models(
        provider_id="grp_sync_test",
        base_url="https://api.sync-new.example/v1",
        models_list=[{"id": "sync-2"}],
    )
    assert registry.get_api_key(m_sync["id"]) is None
    new_sync = db.q1("SELECT id FROM models WHERE model='sync-2'")
    assert new_sync is not None and registry.get_api_key(new_sync["id"]) is None

    # Scheme-downgrade (https:// -> http://) MUST NOT inherit stored HTTPS key in sync_provider_models or save_model!
    m_https = registry.save_model({
        "name": "HttpsVendor",
        "provider": "openai",
        "model": "https-1",
        "base_url": "https://api.scheme-test.example/v1",
        "api_key": "tok-https-only-secret",
        "extra": {"provider_id": "grp_scheme_test"},
    })
    assert registry.get_api_key(m_https["id"]) == "tok-https-only-secret"
    # Empty target base_url still inherits from explicit model/provider, while malformed non-empty URL does NOT
    assert registry.find_stored_api_key(inherit_from_model_id=m_https["id"], base_url="") == "tok-https-only-secret"
    assert registry.find_stored_api_key(provider_id="grp_scheme_test", base_url="") == "tok-https-only-secret"
    assert registry.find_stored_api_key(inherit_from_model_id=m_https["id"], base_url="not-a-valid-url") is None
    assert registry.find_stored_api_key(provider_id="grp_scheme_test", base_url="not-a-valid-url") is None
    # Direct inherit_key_from downgrade must NOT leak key
    m_http_direct = registry.save_model({
        "name": "HttpDowngradeDirect",
        "provider": "openai",
        "model": "http-direct",
        "base_url": "http://api.scheme-test.example/v1",
        "inherit_key_from": m_https["id"],
    })
    assert registry.get_api_key(m_http_direct["id"]) is None
    # sync_provider_models scheme downgrade clears old model's key and MUST NOT attach it to new HTTP model
    registry.sync_provider_models(
        provider_id="grp_scheme_test",
        base_url="http://api.scheme-test.example/v1",
        models_list=[{"id": "http-synced"}],
    )
    assert registry.get_api_key(m_https["id"]) is None
    m_http_synced = db.q1("SELECT id FROM models WHERE model='http-synced'")
    assert m_http_synced is not None and registry.get_api_key(m_http_synced["id"]) is None

    # Switching provider mock -> openai without resending base_url still validates stored base_url!
    m_mock_bad = registry.save_model({
        "name": "MockWithBadUrl",
        "provider": "mock",
        "model": "mock-ssrf",
        "base_url": "http://169.254.169.254/v1",
    })
    with pytest.raises(ValueError):
        registry.save_model({"provider": "openai"}, model_id=m_mock_bad["id"])

    # 3) Runtime LLM.stream / LLM.complete / LLM.embed (including AnthropicProvider) enforce net_guard SSRF validation
    bad_llm = registry.LLM({
        "id": "runtime_ssrf_meta",
        "provider": "openai",
        "model": "gpt-bad",
        "base_url": "http://169.254.169.254/v1",
    })
    with pytest.raises(ProviderError):
        asyncio.run(bad_llm.complete([Message("user", "hi")]))
    with pytest.raises(ProviderError):
        asyncio.run(bad_llm.embed(["hi"]))

    async def _drain(gen):
        return [x async for x in gen]

    with pytest.raises(ProviderError):
        asyncio.run(_drain(bad_llm.stream([Message("user", "hi")])))

    # AnthropicProvider runtime SSRF + follow_redirects=False check
    bad_anth = registry.LLM({
        "id": "runtime_ssrf_anth",
        "provider": "anthropic",
        "model": "claude-bad",
        "base_url": "http://169.254.169.254",
    })
    with pytest.raises(ProviderError):
        asyncio.run(_drain(bad_anth.stream([Message("user", "hi")])))

    # Direct RFC1918 LAN IP at runtime MUST be blocked when allow_lan_ollama=False
    lan_llm = registry.LLM({
        "id": "runtime_ssrf_lan",
        "provider": "openai",
        "model": "qwen2.5:14b",
        "base_url": "http://192.168.1.99:8000/v1",
    })
    with pytest.raises(ProviderError):
        asyncio.run(lan_llm.complete([Message("user", "hi")]))

    # DNS resolving to private IP at runtime blocked for BOTH OpenAI & Anthropic when allow_lan_ollama=False
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.50", int(port or 443)))],
    )
    rebind_llm = registry.LLM({
        "id": "runtime_ssrf_rebind",
        "provider": "openai",
        "model": "gpt-rebind",
        "base_url": "https://rebind.vendor.example/v1",
    })
    with pytest.raises(ProviderError):
        asyncio.run(rebind_llm.complete([Message("user", "hi")]))

    rebind_anth = registry.LLM({
        "id": "runtime_ssrf_rebind_anth",
        "provider": "anthropic",
        "model": "claude-rebind",
        "base_url": "https://rebind.anthropic.example",
    })
    with pytest.raises(ProviderError):
        asyncio.run(_drain(rebind_anth.stream([Message("user", "hi")])))

    # AnthropicProvider creates httpx.AsyncClient with follow_redirects=False
    import httpx
    from app.providers.anthropic import AnthropicProvider
    from app.providers.base import ChatRequest
    anth_client_kwargs: list[dict] = []

    class _AnthFakeResp:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def aiter_lines(self):
            yield 'data: {"type":"message_stop"}'

    class _AnthFakeClient:
        def __init__(self, *a, **kw):
            anth_client_kwargs.append(dict(kw))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def stream(self, *a, **kw):
            return _AnthFakeResp()

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))],
    )
    monkeypatch.setattr(httpx, "AsyncClient", _AnthFakeClient)
    anth_ok = AnthropicProvider({"id": "anth_ok", "model": "claude-3-5-sonnet", "base_url": "https://api.anthropic.com"}, "tok-anth")
    asyncio.run(_drain(anth_ok.stream(ChatRequest(messages=[Message("user", "hi")]))))
    assert anth_client_kwargs and anth_client_kwargs[-1].get("follow_redirects") is False

    # Offline mock provider stays completely unaffected
    res_mock = asyncio.run(registry.llm_for("chat").complete([Message("user", "hello")]))
    assert res_mock.text


def test_slice5_openai_compat_zero_cjk_sse_mdns_airgap_and_exercises_cleanup(monkeypatch):
    """OpenAICompat stream disconnect notice has zero CJK; mDNS respects airgapped & closes zc on error; dead Tavily helpers removed."""
    import asyncio
    import re
    import sys
    import types
    import httpx
    from app import db, mdns_discovery
    from app.learn import exercises
    from app.providers.base import ChatRequest, Message
    from app.providers.openai_compat import OpenAICompatProvider

    # 1) OpenAICompatProvider early stream disconnect notice must contain ZERO CJK
    class _FakeResp:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def aiter_lines(self):
            long_chunk = "A" * 70
            yield f'data: {{"choices": [{{"delta": {{"content": "{long_chunk}"}}}}]}}'
            raise httpx.ReadError("upstream closed early")

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def stream(self, *a, **kw):
            return _FakeResp()

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    import socket
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))],
    )
    prov = OpenAICompatProvider({"id": "oa", "model": "gpt-4o", "base_url": "https://api.openai.com/v1"}, "tok-test")

    async def _collect():
        return [ev async for ev in prov.stream(ChatRequest(messages=[Message("user", "hello")]))]

    evs = asyncio.run(_collect())
    cjk_re = re.compile(r"[\u4e00-\u9fff]")
    all_deltas = "".join(ev.get("delta", "") for ev in evs if ev.get("type") == "text")
    assert len(all_deltas) > 70
    assert not cjk_re.search(all_deltas), f"Hardcoded CJK leaked in SSE fallback text: {all_deltas!r}"

    # 2) mDNS gated on airgapped_offline AND closes Zeroconf if register_service fails
    mgr = mdns_discovery._MdnsDiscoveryManager()
    monkeypatch.delenv("KW_TESTING", raising=False)
    monkeypatch.delenv("KW_MDNS_DISABLE", raising=False)

    created_zc: list[object] = []
    closed_zc: list[object] = []

    class _FakeZC:
        def __init__(self):
            created_zc.append(self)

        def register_service(self, info, allow_name_change=True):
            raise RuntimeError("simulated multicast bind failure")

        def unregister_service(self, info):
            pass

        def close(self):
            closed_zc.append(self)

    class _FakeInfo:
        def __init__(self, *a, **kw):
            pass

    class _FakeBrowser:
        def __init__(self, *a, **kw):
            pass

        def cancel(self):
            pass

    fake_zc_mod = types.SimpleNamespace(Zeroconf=_FakeZC, ServiceInfo=_FakeInfo, ServiceBrowser=_FakeBrowser)
    monkeypatch.setitem(sys.modules, "zeroconf", fake_zc_mod)

    # Airgapped=True -> NEVER instantiates Zeroconf
    db.set_setting("user_preferences", {"privacy": {"airgapped_offline": True}})
    st_air = mgr.start(port=18799)
    assert st_air["status"] == "standby"
    assert created_zc == [], "mDNS must not create Zeroconf socket when airgapped_offline=True"

    # Airgapped=False + register_service fails -> zc.close() MUST be called (zero socket leak)
    db.set_setting("user_preferences", {"privacy": {"airgapped_offline": False}})
    st_fail = mgr.start(port=18799)
    assert st_fail["status"] == "standby"
    assert len(created_zc) == 1
    assert len(closed_zc) == 1, "Zeroconf instance leaked without close() after register_service failure!"

    # 3) Dead unused _tavily_search and _tavily_key removed from exercises.py
    assert not hasattr(exercises, "_tavily_search")
    assert not hasattr(exercises, "_tavily_key")


# ===========================================================================
# Slice 6: Vault symlink/asset/trash hardening, Crash Bundle scrubbing/cap, DOCX zip bomb
# ===========================================================================
def test_slice6_vault_rejects_escaping_symlinks_isolates_assets_and_loops_trash_restore(tmp_path, monkeypatch):
    """Vault rejects symlinks/junctions outside vault_root; resolve_vault_asset enforces is_isolated_path; repeated trash restore loops (恢复 2)."""
    import subprocess
    from app import config
    from app.vault import store

    vroot = config.vault_dir().resolve()
    outside = (tmp_path / "outside_secret_dir").resolve()
    outside.mkdir(parents=True, exist_ok=True)
    outside_md = outside / "leaked_note.md"
    outside_md.write_text("# OUTSIDE_SYMLINK_SECRET_999\nDo not index!", encoding="utf-8")

    # 1) Create an escaping directory junction (works without admin on Windows) or symlink on POSIX
    link_dir = vroot / "escape_link_dir"
    created_dir_link = False
    if os.name == "nt":
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_dir), str(outside)],
            capture_output=True,
            text=True,
        )
        created_dir_link = proc.returncode == 0
    else:
        os.symlink(outside, link_dir)
        created_dir_link = True
    assert created_dir_link, "Failed to create escaping junction/symlink for vault test"

    # Also attempt a direct escaping file symlink (skip only if OS denies file symlink privilege)
    file_link = vroot / "escape_file.md"
    file_link_created = False
    try:
        os.symlink(outside_md, file_link)
        file_link_created = True
    except OSError:
        file_link_created = False

    try:
        walked_rels = [rel for rel, _ in store._walk((store.NOTE_EXT,))]
        assert not any("escape_link_dir" in r or "leaked_note" in r for r in walked_rels), walked_rels
        if file_link_created:
            assert "escape_file.md" not in walked_rels

        store.scan(full=True)
        assert store.search("OUTSIDE_SYMLINK_SECRET_999") == []

        t_nodes = store.tree()
        flat_paths: list[str] = []

        def _collect_tree(nodes):
            for n in nodes:
                flat_paths.append(n["path"])
                if n.get("children"):
                    _collect_tree(n["children"])

        _collect_tree(t_nodes)
        assert not any("escape_link_dir" in p or "escape_file" in p for p in flat_paths), flat_paths
        assert not any("escape_link_dir" in f for f in store.list_folders())
    finally:
        if file_link_created and file_link.is_symlink():
            file_link.unlink(missing_ok=True)
        if link_dir.exists():
            if os.name == "nt":
                subprocess.run(["cmd", "/c", "rmdir", str(link_dir)], capture_output=True)
            else:
                link_dir.unlink(missing_ok=True)

    # 2) resolve_vault_asset MUST block _private/, _memories/, _inbox/, and .conflict- (both direct & short-name fallback)
    for iso_dir, fname in (
        ("_private", "secret_priv_img.png"),
        ("_memories", "mem_img.png"),
        ("_inbox", "inbox_img.png"),
        ("notes", "diagram.conflict-20261213.png"),
    ):
        p = vroot / iso_dir / fname
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
        assert store.resolve_vault_asset(f"{iso_dir}/{fname}") is None, f"Direct isolated asset leaked: {iso_dir}/{fname}"
        assert store.resolve_vault_asset(fname) is None, f"Short-name isolated asset leaked: {fname}"

    # Normal asset still resolves
    pub_img = vroot / "assets" / "ok_pub.png"
    pub_img.parent.mkdir(parents=True, exist_ok=True)
    pub_img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    assert store.resolve_vault_asset("ok_pub.png") == pub_img.resolve()

    # 3) Repeated restore_from_trash loops (恢复), (恢复 2), (恢复 3) without overwriting!
    store.write_note("数学/极限.md", "ORIGINAL_LIVE_NOTE")
    troot = vroot / store.TRASH_DIR / "数学"
    troot.mkdir(parents=True, exist_ok=True)
    (troot / "极限 20261213010101.md").write_text("TRASH_COPY_1", encoding="utf-8")
    (troot / "极限 20261213020202.md").write_text("TRASH_COPY_2", encoding="utf-8")
    (troot / "极限 20261213030303.md").write_text("TRASH_COPY_3", encoding="utf-8")

    r1 = store.restore_from_trash("数学/极限 20261213010101.md")
    r2 = store.restore_from_trash("数学/极限 20261213020202.md")
    r3 = store.restore_from_trash("数学/极限 20261213030303.md")
    assert r1["path"] == "数学/极限 (恢复).md"
    assert r2["path"] == "数学/极限 (恢复 2).md"
    assert r3["path"] == "数学/极限 (恢复 3).md"
    assert store.read_note("数学/极限.md")["content"] == "ORIGINAL_LIVE_NOTE"
    assert store.read_note("数学/极限 (恢复).md")["content"] == "TRASH_COPY_1"
    assert store.read_note("数学/极限 (恢复 2).md")["content"] == "TRASH_COPY_2"
    assert store.read_note("数学/极限 (恢复 3).md")["content"] == "TRASH_COPY_3"


def test_slice6_crash_bundle_case_insensitive_paths_ipv6_and_zip_cap(monkeypatch):
    """crash_bundle scrubs case-mismatched Windows paths, arbitrary D:/ paths, IPv6 link-local/ULA, and caps audit zip member reads."""
    import io
    import zipfile
    from app import config, crash_bundle

    vdir_lower = str(config.vault_dir()).lower()
    vdir_upper = str(config.vault_dir()).upper()
    raw = (
        f"Lower={vdir_lower}\\note.md Upper={vdir_upper}\\note.md "
        f"Fwd=D:/SecretProject/sub/file.txt "
        f"LL=fe80::1ff:fe23:4567:890a%eth0 ULA1=[fd12:3456:789a::1]:8765 ULA2=fc00::dead:beef "
        f"URL=https://example.com/docs/path"
    )
    scrubbed = crash_bundle.sanitize_diagnostic_text(raw)
    assert vdir_lower not in scrubbed.lower()
    assert "D:/SecretProject" not in scrubbed
    assert "fe80::" not in scrubbed.lower()
    assert "fd12:3456" not in scrubbed.lower()
    assert "fc00::" not in scrubbed.lower()
    assert "https://example.com/docs/path" in scrubbed

    # audit_zip_for_sensitive_leaks caps per-member read bytes (rejects oversized member)
    monkeypatch.setattr(crash_bundle, "_MAX_AUDIT_MEMBER_BYTES", 1024)
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bomb.txt", "A" * 4096)
    with pytest.raises(ValueError, match="exceeds"):
        crash_bundle.audit_zip_for_sensitive_leaks(zbuf.getvalue())


def test_slice6_docx_zip_bomb_with_forged_file_size_aborts_safely(monkeypatch):
    """rag.ingest._extract_docx streams bounded MAX_DOCX_XML + 1 bytes and aborts even if info.file_size is forged."""
    import io
    import struct
    import zipfile
    from app.errors import DomainValueError
    from app.rag import ingest

    monkeypatch.setattr(ingest, "MAX_DOCX_XML", 1024)
    big_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>'
        + ("X" * 4096)
        + "</w:t></w:r></w:p></w:body></w:document>"
    ).encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", big_xml)
    valid_big_zip = buf.getvalue()

    # 1) Normal oversized DOCX -> ERR_INGEST_DOCX_TOO_LARGE
    with pytest.raises(DomainValueError) as ei_big:
        ingest.extract_text("big.docx", valid_big_zip)
    assert ei_big.value.error_code == "ERR_INGEST_DOCX_TOO_LARGE"

    # 2) Forged raw ZIP header (file_size spoofed to 10 in raw bytes) -> rejected cleanly as DomainValueError (no unhandled BadZipFile)
    raw_zip = bytearray(valid_big_zip)
    patched = raw_zip.replace(struct.pack("<I", len(big_xml)), struct.pack("<I", 10))
    assert patched != raw_zip
    with pytest.raises(DomainValueError) as ei_forged:
        ingest.extract_text("forged.docx", bytes(patched))
    assert ei_forged.value.error_code in ("ERR_INGEST_DOCX_TOO_LARGE", "ERR_INGEST_DOCX_INVALID_ZIP")

    # 3) Stream-bomb check: even when info.file_size reports 10 while stream yields 4096 bytes,
    #    _extract_docx reads at most MAX_DOCX_XML + 1 bytes and raises ERR_INGEST_DOCX_TOO_LARGE!
    read_limits: list[int | None] = []
    orig_zipfile = zipfile.ZipFile

    class _SpoofedSizeZipFile(orig_zipfile):
        def getinfo(self, name):
            info = super().getinfo(name)
            info.file_size = 10
            return info

        def open(self, name, mode="r", pwd=None, *, force_zip64=False):
            class _TrackedStream:
                def __init__(self, payload: bytes):
                    self._buf = io.BytesIO(payload)

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def read(self, n=-1):
                    read_limits.append(n)
                    return self._buf.read(n)

            return _TrackedStream(big_xml)

    monkeypatch.setattr(zipfile, "ZipFile", _SpoofedSizeZipFile)
    with pytest.raises(DomainValueError) as ei_stream:
        ingest.extract_text("stream_bomb.docx", valid_big_zip)
    assert ei_stream.value.error_code == "ERR_INGEST_DOCX_TOO_LARGE"
    assert read_limits == [1025], f"Expected bounded read(MAX_DOCX_XML + 1 = 1025), got {read_limits}"


# ===========================================================================
# Slice 7: Graph zero-mock_embed gating & cleanup_mock_embeddings() for concepts
# ===========================================================================
def test_slice7_graph_skips_mock_embed_and_kb_cleans_concept_mock_vectors():
    """Without a real embed model, graph persists NULL embedding and skips embed auto-merge; cleanup_mock_embeddings cleans concepts.embedding."""
    import asyncio
    from app import db
    from app.graph import graph as g
    from app.providers.mock import mock_embed
    from app.rag import kb
    from app.util import to_blob

    assert kb.has_real_embed_model(allow_cloud=True) is False

    # 1) Upserting concepts without a real embed model writes NULL embedding and does NOT auto-merge via mock_embed
    c1 = asyncio.run(g.upsert_concept("Taylor Expansion", "数学", "Local polynomial approximation"))
    c2 = asyncio.run(g.upsert_concept("taylor-expansion", "数学"))
    assert c1["id"] != c2["id"], "Mock embed must NOT auto-merge distinct concepts when no real embed model is configured"
    assert c2["dedup"] is None
    row1 = db.q1("SELECT embedding FROM concepts WHERE id=?", (c1["id"],))
    row2 = db.q1("SELECT embedding FROM concepts WHERE id=?", (c2["id"],))
    assert row1["embedding"] is None
    assert row2["embedding"] is None
    assert asyncio.run(g.ensure_embeddings()) == 0

    # 1b) Merging a summary into an existing summary-less concept MUST keep embedding NULL (never write a 4-byte NaN blob!)
    c2_merged = asyncio.run(g.upsert_concept("taylor-expansion", "数学", "Now has a summary"))
    assert c2_merged["id"] == c2["id"]
    assert c2_merged["dedup"] == "name"
    assert db.q1("SELECT embedding FROM concepts WHERE id=?", (c2["id"],))["embedding"] is None

    # 2) Historical mock_embed vectors stored in concepts.embedding are detected & cleaned by kb.cleanup_mock_embeddings()
    fake_vec = to_blob(mock_embed(f"{c1['name']}\n{c1['summary']}"))
    db.update("concepts", "id", c1["id"], {"embedding": fake_vec})
    assert kb.embed_backfill_status()["mock_vectors_remaining"] >= 1

    cleaned = kb.cleanup_mock_embeddings()
    assert cleaned["concepts_cleaned"] >= 1
    assert db.q1("SELECT embedding FROM concepts WHERE id=?", (c1["id"],))["embedding"] is None
    assert kb.embed_backfill_status()["mock_vectors_remaining"] == 0


# ===========================================================================
# Slice 8: db.py BEGIN IMMEDIATE + guarded ROLLBACK + locked conn(), accel.py English ValueErrors, strategies.py warning log
# ===========================================================================
def test_slice8_db_begin_immediate_guarded_rollback_and_locked_conn(tmp_path):
    """db.tx() and db.apply_migrations() execute BEGIN IMMEDIATE, guard ROLLBACK when not in_transaction, and conn() acquires _lock."""
    import sqlite3
    import threading
    from app import db

    # 1) Verify conn() acquires _lock (holding _lock from another thread blocks conn() until released)
    db.conn()
    acquired_in_worker = threading.Event()
    release_holder = threading.Event()
    conn_finished = threading.Event()

    def _hold_lock():
        with db._lock:
            acquired_in_worker.set()
            release_holder.wait(timeout=2.0)

    def _call_conn():
        db.conn()
        conn_finished.set()

    t_hold = threading.Thread(target=_hold_lock)
    t_hold.start()
    assert acquired_in_worker.wait(timeout=2.0)
    t_conn = threading.Thread(target=_call_conn)
    t_conn.start()
    assert not conn_finished.wait(timeout=0.05), "db.conn() bypassed db._lock!"
    release_holder.set()
    t_hold.join(timeout=2.0)
    t_conn.join(timeout=2.0)
    assert conn_finished.is_set()

    # 2) Verify tx() executes BEGIN IMMEDIATE and does not mask exceptions if transaction was already closed
    traced: list[str] = []
    real_c = db.conn()
    real_c.set_trace_callback(lambda s: traced.append(s.strip().upper()))
    try:
        with db.tx() as c:
            c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", ("slice8_ok", '"1"'))
        assert any(s.startswith("BEGIN IMMEDIATE") for s in traced), f"tx() did not issue BEGIN IMMEDIATE: {traced}"

        # Simulate exception after transaction was already rolled back -> original RuntimeError must surface cleanly, NOT OperationalError!
        with pytest.raises(RuntimeError, match="original_boom"):
            with db.tx() as c:
                c.execute("ROLLBACK")
                raise RuntimeError("original_boom")
    finally:
        real_c.set_trace_callback(None)

    # 3) Verify apply_migrations() issues BEGIN IMMEDIATE on a fresh SQLite connection
    mig_traced: list[str] = []
    fresh_c = sqlite3.connect(str(tmp_path / "mig_trace.sqlite"), isolation_level=None)
    fresh_c.row_factory = sqlite3.Row
    fresh_c.set_trace_callback(lambda s: mig_traced.append(s.strip().upper()))
    try:
        ver = db.apply_migrations(fresh_c)
        assert ver == db.LATEST_SCHEMA_VERSION
        assert any(s.startswith("BEGIN IMMEDIATE") for s in mig_traced), f"apply_migrations() did not issue BEGIN IMMEDIATE: {mig_traced[:5]}"
    finally:
        fresh_c.set_trace_callback(None)
        fresh_c.close()


def test_slice8_accel_english_value_errors_and_strategies_oserror_warning(monkeypatch, caplog):
    """accel.py ValueError messages contain zero CJK; strategies.migrate_legacy_vault_memories logs warning on OSError."""
    import logging
    import re
    import numpy as np
    from app import accel, config
    from app.memory import strategies

    cjk_re = re.compile(r"[\u4e00-\u9fff]")

    with pytest.raises(ValueError) as ei1:
        accel.batch_cosine(np.zeros((4,), dtype=np.float32), np.zeros((4,), dtype=np.float32))
    assert not cjk_re.search(str(ei1.value)), f"CJK in accel.batch_cosine error: {ei1.value}"

    with pytest.raises(ValueError) as ei2:
        accel.batch_cosine(np.zeros((2, 4), dtype=np.float32), np.zeros((3,), dtype=np.float32))
    assert not cjk_re.search(str(ei2.value)), f"CJK in accel.batch_cosine dim error: {ei2.value}"

    with pytest.raises(ValueError) as ei3:
        accel.fsrs_retrievability_batch(np.zeros((2,), dtype=np.float64), np.zeros((3,), dtype=np.float64))
    assert not cjk_re.search(str(ei3.value)), f"CJK in accel.fsrs_retrievability_batch error: {ei3.value}"

    # Trigger OSError inside migrate_legacy_vault_memories and verify warning is logged
    legacy_dir = config.vault_dir() / "_memories"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    bad_file = legacy_dir / "broken.md"
    bad_file.write_text("legacy memory note", encoding="utf-8")

    orig_read_text = Path.read_text

    def _boom_read(self, *a, **kw):
        if self.name == "broken.md":
            raise OSError("simulated permission denied")
        return orig_read_text(self, *a, **kw)

    monkeypatch.setattr(Path, "read_text", _boom_read)
    with caplog.at_level(logging.WARNING):
        strategies.migrate_legacy_vault_memories()
    assert any("broken.md" in rec.message or "migrate" in rec.message.lower() for rec in caplog.records), (
        f"Expected warning log on OSError during legacy memory migration, got: {[r.message for r in caplog.records]}"
    )







