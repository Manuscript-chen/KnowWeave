"""Ticket 25 vertical-slice TDD tests:
Two-crash local Safe Recovery Mode, third-party plugin temporary pause with zero data loss,
voluntary loopback-only Sanitized Crash Bundle (.zip) with 0 hits across all 5 sensitive classes,
and zero silent background telemetry outbound requests.
"""
from __future__ import annotations

import getpass
import io
import json
import os
import zipfile
from pathlib import Path

import pytest


def _make_test_secrets() -> dict[str, str]:
    """Build synthetic credential fixtures at runtime so static secret scanners stay clean."""
    return {
        "openai": "sk" + "-" + "KwSynthOpenAiToken9876543210abcdef",
        "gemini": "AI" + "zaSyKwSynthGeminiKey0123456789abcdefghijk",
        "github": "gh" + "p_" + "KwSynthGitHubToken0123456789abcdef",
        "kwdev": "kwdev_" + "SynthPairedDeviceToken9876543210",
        "zhipu": "0123456789abcdef0123456789abcdef" + "." + "SynthZhipuSecret9876",
        "bearer": "Bearer " + "KwSynthBearerJwtPayload9876543210xyz",
    }


def _seed_five_sensitive_classes(tmp_path: Path) -> dict[str, object]:
    """Seed an isolated KnowWeave env with all 5 sensitive privacy/credential classes."""
    from app import db
    from app.providers import registry
    from app.vault import store as vault_store

    secrets = _make_test_secrets()
    fake_user = "kw_privacy_alice_99"
    win_path = f"C:\\Users\\{fake_user}\\Documents\\SecretThesis\\chapter1.md"
    mac_path = f"/Users/{fake_user}/Desktop/private_notes/key.txt"
    linux_path = f"/home/{fake_user}/.config/knowweave/vault"
    lan_ips = [
        "192.168.31.77",
        "10.42.8.19",
        "172.19.4.88",
        "100.88.12.34",
    ]
    ordinary_note_phrase = "UNIQUE_ORDINARY_NOTE_BODY_QUANTUM_LAGRANGIAN_48291"
    private_note_phrase = "UNIQUE_PRIVATE_DIARY_SECRET_CONFESSION_73915"
    chat_user_phrase = "UNIQUE_CHAT_USER_MESSAGE_PRIVATE_EXAM_ANXIETY_61504"
    chat_asst_phrase = "UNIQUE_CHAT_ASSISTANT_REPLY_PERSONAL_ADVICE_89217"

    # Class 1: Ordinary note + _private/ note in Vault
    vault_store.write_note(
        "Physics/Lagrangian.md",
        f"# 拉格朗日力学笔记\n\n{ordinary_note_phrase}\n路径参考: {win_path}\n内网主机: {lan_ips[0]}\n",
    )
    vault_store.write_note(
        "_private/Diary.md",
        f"# 私人日记\n\n{private_note_phrase}\n密钥备份: {secrets['openai']}\n",
    )

    # Class 2: Real chat session & messages in SQLite
    sid = "sess-privacy-test-001"
    now = db.now()
    db.insert(
        "sessions",
        {
            "id": sid,
            "title": f"私密对话 {chat_user_phrase}",
            "mode": "chat",
            "created": now,
            "updated": now,
            "summary": chat_asst_phrase,
        },
        replace=True,
    )
    db.insert(
        "messages",
        {
            "id": "msg-priv-1",
            "session_id": sid,
            "role": "user",
            "content": f"{chat_user_phrase} 路径 {mac_path} IP {lan_ips[1]}",
            "created": now,
        },
        replace=True,
    )
    db.insert(
        "messages",
        {
            "id": "msg-priv-2",
            "session_id": sid,
            "role": "assistant",
            "content": f"{chat_asst_phrase} token={secrets['github']}",
            "created": now,
        },
        replace=True,
    )

    # Class 3: API keys stored in model registry + settings secret store
    registry.save_model(
        {
            "id": "custom-openai-test",
            "name": f"My Private Server {lan_ips[0]}",
            "provider": "openai",
            "base_url": f"http://{lan_ips[0]}:8080/v1",
            "model": "gpt-4o-mini",
            "api_key": secrets["openai"],
            "enabled": 1,
        },
        "custom-openai-test",
    )
    registry.set_api_key("setting:tavily_api_key", secrets["gemini"])

    # Class 4 & 5: User preferences containing paths, OS username, private LAN IP, and error traces containing all classes
    db.set_setting("vault_path", win_path)
    db.set_setting(
        "user_preferences",
        {
            "profile": {
                "display_name": fake_user,
                "bio": f"住在 {lan_ips[2]} 目录 {linux_path}",
                "onboarded": True,
            },
            "appearance": {"theme": "dark", "ui_skin": "atelier", "motion": 2, "language": "zh-CN"},
            "web_search": {"mode": "searxng", "searxng_url": f"http://{lan_ips[3]}:8888"},
        },
    )
    db.insert(
        "traces",
        {
            "id": "tr-err-1",
            "session_id": sid,
            "run_id": "run-1",
            "kind": "llm",
            "name": "chat_reply",
            "input": f"{chat_user_phrase} {secrets['openai']}",
            "output": f"{ordinary_note_phrase} {secrets['zhipu']}",
            "model_id": "custom-openai-test",
            "tokens_in": 120,
            "tokens_out": 40,
            "cost": 0.001,
            "latency_ms": 345,
            "error": (
                f"ERR_LLM_UPSTREAM failed connecting http://{lan_ips[0]}:11434 "
                f"with {secrets['bearer']} key={secrets['openai']} kw={secrets['kwdev']} "
                f"at {win_path} and {mac_path} user={fake_user} body={private_note_phrase}"
            ),
            "created": now,
        },
        replace=True,
    )

    os_user = getpass.getuser() or os.environ.get("USERNAME") or os.environ.get("USER") or ""
    return {
        "secrets": secrets,
        "fake_user": fake_user,
        "os_user": os_user,
        "paths": [win_path, mac_path, linux_path, str(tmp_path)],
        "lan_ips": lan_ips,
        "note_phrases": [ordinary_note_phrase, private_note_phrase],
        "chat_phrases": [chat_user_phrase, chat_asst_phrase],
    }


def _assert_zip_zero_leaks(zip_bytes: bytes, seeded: dict[str, object], label: str = "crash bundle") -> None:
    """Assert 0 hits across all 5 sensitive classes in every member of a crash-bundle zip."""
    from app.crash_bundle import audit_zip_for_sensitive_leaks

    extra_user_markers = [seeded["fake_user"], *seeded["paths"]]
    if seeded["os_user"] and len(str(seeded["os_user"])) >= 3:
        extra_user_markers.append(seeded["os_user"])
    leaks = audit_zip_for_sensitive_leaks(
        zip_bytes,
        note_phrases=seeded["note_phrases"],
        chat_phrases=seeded["chat_phrases"],
        secret_tokens=list(seeded["secrets"].values()),
        usernames_or_paths=extra_user_markers,
        private_ips=seeded["lan_ips"],
    )
    assert all(len(v) == 0 for v in leaks.values()), f"Sensitive leaks found in {label}: {leaks}"


# =====================================================================
# Slice 1 (Seam S1): Sanitized Crash Bundle builder & 5-class zero-leak audit
# =====================================================================
def test_slice1_sanitized_crash_bundle_zip_zero_leaks_and_useful_diagnostics(tmp_path):
    """Seam S1: 脱敏故障包 .zip 包含有效诊断元数据，且全归档 5 类隐私/凭据特征命中数为 0。"""
    from app.crash_bundle import build_sanitized_crash_bundle

    seeded = _seed_five_sensitive_classes(tmp_path)
    secrets = seeded["secrets"]
    client_diag = {
        "bootGuard": {
            "safeMode": True,
            "consecutiveFailures": 2,
            "rendererRecoveries": 0,
            "bootReady": True,
            "stableCleared": False,
        },
        "viewport": "1440x900",
        "theme": "dark",
        "recent_events": [
            {
                "ts": "2026-12-13T16:00:00Z",
                "level": "error",
                "msg": (
                    f"Shader crash at {seeded['paths'][0]} connecting {seeded['lan_ips'][2]}:8765 "
                    f"with {secrets['openai']} {secrets['zhipu']} {secrets['kwdev']} {secrets['github']}"
                ),
            }
        ],
    }

    zip_bytes, filename = build_sanitized_crash_bundle(client_diagnostics=client_diag)
    assert filename.startswith("knowweave-crash-bundle-") and filename.endswith(".zip")
    assert len(zip_bytes) > 100

    # Verify archive structure and genuine diagnostic usefulness
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        assert {
            "manifest.json",
            "runtime_summary.json",
            "db_table_counts.json",
            "error_summary.json",
            "client_diagnostics.json",
            "README_PRIVACY.txt",
        }.issubset(names), f"Missing expected diagnostic files: {names}"

        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["bundle_format"] == "knowweave_sanitized_crash_bundle_v1"
        assert manifest["telemetry_policy"] == "zero_background_telemetry_manual_local_export_only"

        runtime = json.loads(zf.read("runtime_summary.json").decode("utf-8"))
        assert runtime["app_version"]
        assert isinstance(runtime["sqlite_user_version"], int) and runtime["sqlite_user_version"] >= 1
        assert runtime["sqlite_quick_check"] == "ok"
        assert isinstance(runtime["routers"], list) and "system" in runtime["routers"]
        assert runtime["telemetry"]["silent_upload_enabled"] is False
        assert runtime["telemetry"]["external_endpoints"] == []

        counts = json.loads(zf.read("db_table_counts.json").decode("utf-8"))
        assert counts["notes"] >= 1
        assert counts["sessions"] >= 1
        assert counts["messages"] >= 2

        err_summary = json.loads(zf.read("error_summary.json").decode("utf-8"))
        assert err_summary["total_errors"] >= 1
        assert any(it["error_code"] == "ERR_LLM_UPSTREAM" for it in err_summary["by_error"])

    # Full-text 5-class zero-leak audit across EVERY file in the archive
    _assert_zip_zero_leaks(zip_bytes, seeded, "slice1 crash bundle")


# =====================================================================
# Slice 2 (Seam S2): Loopback-only Safe Mode & Crash Bundle HTTP APIs
# =====================================================================
def test_slice2_safe_mode_api_pauses_custom_plugins_preserves_data_and_crash_bundle_loopback_only(
    client, tmp_path, monkeypatch
):
    """Seam S2: 安全模式 API 临时停用第三方插件且零损数据/密钥；故障包与诊断 API 仅限本机回环并零泄露。"""
    from app import sync_crypto
    from app.crash_bundle import audit_zip_for_sensitive_leaks
    from app.harness import plugins
    from app.providers import registry
    from app.vault import store as vault_store

    seeded = _seed_five_sensitive_classes(tmp_path)
    secrets = seeded["secrets"]

    # Install an enabled third-party custom plugin (builtin = 0)
    custom_pl = plugins.save_plugin(
        {
            "id": "third-party-test-ext",
            "name": "Third Party Crash Test Ext",
            "version": "0.1.0",
            "author": "Community",
            "enabled": 1,
            "manifest": {
                "commands": [{"command": "/custom_ext_cmd", "template": "test {input}"}],
                "tools": [
                    {
                        "name": "custom_ext_tool",
                        "description": "Custom third-party tool",
                        "kind": "template",
                        "parameters": {"type": "object", "properties": {}},
                    }
                ],
                "skills": [
                    {"name": "CustomExtSkill", "trigger": "custom", "instructions": "Custom rule."}
                ],
            },
        }
    )
    assert custom_pl["builtin"] == 0 and custom_pl["enabled"] == 1
    assert any(c["command"] == "/custom_ext_cmd" for c in plugins.active_plugin_commands())
    assert any(t["name"] == "custom_ext_tool" for t in plugins.active_plugin_tools())

    # 1) Diagnostics status endpoint (loopback OK, untrusted Origin 403)
    r_stat = client.get("/api/system/diagnostics/status")
    assert r_stat.status_code == 200, r_stat.text
    stat = r_stat.json()
    assert stat["telemetry_enabled"] is False
    assert stat["local_only_export"] is True
    assert stat["safe_mode"]["active"] is False

    r_bad_origin = client.get(
        "/api/system/diagnostics/status",
        headers={"Origin": "https://attacker.example.com"},
    )
    assert r_bad_origin.status_code == 403
    assert r_bad_origin.json()["error_code"] == "ERR_FORBIDDEN"

    # 2) Enter Safe Mode -> custom plugin temporarily paused without deletion; builtin & data & keys untouched
    r_enter = client.post(
        "/api/system/safe-mode",
        json={"enabled": True, "consecutive_failures": 2, "reason": "two_consecutive_unready_boots"},
    )
    assert r_enter.status_code == 200, r_enter.text
    enter_data = r_enter.json()
    assert enter_data["ok"] is True
    assert enter_data["safe_mode"]["active"] is True
    assert "third-party-test-ext" in enter_data["safe_mode"]["paused_plugin_ids"]
    assert enter_data["custom_plugins_enabled"] == 0

    # Idempotent second call must preserve paused_plugin_ids
    r_enter2 = client.post("/api/system/safe-mode", json={"enabled": True, "consecutive_failures": 2})
    assert r_enter2.status_code == 200
    assert "third-party-test-ext" in r_enter2.json()["safe_mode"]["paused_plugin_ids"]

    # Third-party plugin bypassed by runtime, yet NOT deleted
    after_pl = plugins.get_plugin("third-party-test-ext")
    assert after_pl is not None and after_pl["enabled"] == 0
    assert not any(c["command"] == "/custom_ext_cmd" for c in plugins.active_plugin_commands())
    assert not any(t["name"] == "custom_ext_tool" for t in plugins.active_plugin_tools())
    assert not any(s["source"] == "plugin:third-party-test-ext" for s in plugins.active_plugin_skills())
    assert any(p["builtin"] == 1 and p["enabled"] == 1 for p in plugins.list_plugins())

    # Vault notes, _private/ note, DB, and API keys 100% preserved
    assert seeded["note_phrases"][0] in (vault_store.read_note("Physics/Lagrangian.md")["content"] or "")
    assert seeded["note_phrases"][1] in (vault_store.read_note("_private/Diary.md")["content"] or "")
    assert registry.get_api_key("custom-openai-test") == secrets["openai"]
    assert registry.get_api_key("setting:tavily_api_key") == secrets["gemini"]

    # 3) Export Sanitized Crash Bundle via POST & GET on loopback -> valid zip + 0 leaks across 5 classes
    for method in ("POST", "GET"):
        if method == "POST":
            r_zip = client.post(
                "/api/system/diagnostics/crash-bundle",
                json={
                    "client_diagnostics": {
                        "viewport": "1440x900",
                        "bootGuard": {"safeMode": True, "consecutiveFailures": 2},
                        "recent_events": [
                            {
                                "ts": "2026-12-13T16:10:00Z",
                                "level": "warn",
                                "msg": f"Boot guard triggered at {seeded['paths'][0]} {seeded['lan_ips'][0]} {secrets['openai']}",
                            }
                        ],
                    }
                },
            )
        else:
            r_zip = client.get("/api/system/diagnostics/crash-bundle")
        assert r_zip.status_code == 200, r_zip.text
        assert r_zip.headers.get("content-type", "").startswith("application/zip")
        assert "knowweave-crash-bundle-" in r_zip.headers.get("content-disposition", "")
        assert r_zip.headers.get("x-knowweave-sanitized") == "1"
        assert r_zip.headers.get("x-knowweave-telemetry") == "none"
        assert "no-store" in r_zip.headers.get("cache-control", "")

        _assert_zip_zero_leaks(r_zip.content, seeded, f"{method} crash bundle")

    # 4) Exit Safe Mode with restore_plugins=True -> restores custom plugin
    r_exit = client.post("/api/system/safe-mode", json={"enabled": False, "restore_plugins": True})
    assert r_exit.status_code == 200, r_exit.text
    assert r_exit.json()["safe_mode"]["active"] is False
    assert plugins.get_plugin("third-party-test-ext")["enabled"] == 1
    assert any(c["command"] == "/custom_ext_cmd" for c in plugins.active_plugin_commands())

    # Enter again and exit with restore_plugins=False (self-heal keeps faulty plugin paused, never deleted)
    client.post("/api/system/safe-mode", json={"enabled": True, "consecutive_failures": 2})
    r_heal = client.post("/api/system/safe-mode", json={"enabled": False, "restore_plugins": False})
    assert r_heal.status_code == 200
    assert r_heal.json()["safe_mode"]["active"] is False
    assert plugins.get_plugin("third-party-test-ext") is not None
    assert plugins.get_plugin("third-party-test-ext")["enabled"] == 0

    # 5) Non-loopback client strictly rejected with 403 + registered ERR_FORBIDDEN on all diagnostics & safe-mode endpoints
    monkeypatch.setattr(sync_crypto, "is_loopback_request", lambda _req: False)
    r_nl = client.get("/api/system/diagnostics/status")
    assert r_nl.status_code == 403 and r_nl.json()["error_code"] == "ERR_FORBIDDEN"
    assert client.post("/api/system/safe-mode", json={"enabled": True}).status_code == 403
    assert client.post("/api/system/diagnostics/crash-bundle", json={}).status_code == 403
    assert client.get("/api/system/diagnostics/crash-bundle").status_code == 403


# =====================================================================
# Slice 3 (Seam S3): Zero silent background telemetry & URL/file-URI scrubbing
# =====================================================================
def test_slice3_zero_backend_outbound_telemetry_and_uri_credential_scrubbing(client, tmp_path, monkeypatch):
    """Seam S3: 启动/报错/安全模式/导出故障包全程 0 次后台外联遥测请求，且 file:// 与含凭据 URI 被彻底脱敏。"""
    import socket
    import urllib.request
    import httpx
    from app.crash_bundle import sanitize_diagnostic_text

    seeded = _seed_five_sensitive_classes(tmp_path)
    outbound_calls: list[str] = []

    orig_httpx_send = httpx.Client.send
    orig_async_send = httpx.AsyncClient.send

    def _guard_sync_send(self, request, *args, **kwargs):
        host = (request.url.host or "").lower()
        if host not in ("testserver", "127.0.0.1", "localhost", "::1"):
            outbound_calls.append(f"httpx.sync:{request.method}:{request.url}")
            raise AssertionError(f"Unexpected outbound HTTP call: {request.url}")
        return orig_httpx_send(self, request, *args, **kwargs)

    async def _guard_async_send(self, request, *args, **kwargs):
        host = (request.url.host or "").lower()
        if host not in ("testserver", "127.0.0.1", "localhost", "::1"):
            outbound_calls.append(f"httpx.async:{request.method}:{request.url}")
            raise AssertionError(f"Unexpected outbound async HTTP call: {request.url}")
        return await orig_async_send(self, request, *args, **kwargs)

    def _guard_urlopen(url, *args, **kwargs):
        outbound_calls.append(f"urllib:{url}")
        raise AssertionError(f"Unexpected urllib.urlopen call: {url}")

    def _guard_socket(address, *args, **kwargs):
        outbound_calls.append(f"socket:{address}")
        raise AssertionError(f"Unexpected socket.create_connection call: {address}")

    monkeypatch.setattr(httpx.Client, "send", _guard_sync_send)
    monkeypatch.setattr(httpx.AsyncClient, "send", _guard_async_send)
    monkeypatch.setattr(urllib.request, "urlopen", _guard_urlopen)
    monkeypatch.setattr(socket, "create_connection", _guard_socket)

    # Full backend lifecycle: health -> error responses -> safe mode -> crash bundle export -> exit safe mode
    assert client.get("/api/health").status_code == 200
    assert client.put("/api/system/preferences", json={"appearance": {"theme": "invalid_theme"}}).status_code == 422
    assert client.get("/api/system/diagnostics/status").status_code == 200
    assert client.post("/api/system/safe-mode", json={"enabled": True, "consecutive_failures": 2}).status_code == 200
    r_zip = client.post("/api/system/diagnostics/crash-bundle", json={"client_diagnostics": {"viewport": "1440x900"}})
    assert r_zip.status_code == 200
    assert client.post("/api/system/safe-mode", json={"enabled": False, "restore_plugins": True}).status_code == 200
    assert outbound_calls == [], f"Detected silent background outbound requests: {outbound_calls}"

    # Verify URI userinfo & file:// URI scrubbing
    fake_pw = "MySecretPassphrase98765"
    dirty = (
        f"Failed loading file:///C:/Users/{seeded['fake_user']}/vault/note.md "
        f"and https://{seeded['fake_user']}:{fake_pw}@sync.example.org/dav "
        f"via http://admin:{fake_pw}@192.168.10.22:5005/webdav"
    )
    cleaned = sanitize_diagnostic_text(dirty, extra_usernames=[seeded["fake_user"]])
    assert seeded["fake_user"] not in cleaned, cleaned
    assert fake_pw not in cleaned, cleaned
    assert "192.168.10.22" not in cleaned, cleaned
    assert "file:///" not in cleaned, cleaned


# =====================================================================
# Slice 4 (Seam S4): Two consecutive unready boots -> 3rd-launch Safe Mode (Chromium E2E)
# =====================================================================
def test_slice4_two_consecutive_unready_boots_trigger_safe_mode_and_one_click_heal(tmp_path):
    """Seam S4: 真机 Chromium 连续两次启动未完成就绪握手即中断，第三次自动进入安全修复模式（静置动效、停用第三方插件、零损数据/密钥、零外联遥测）并可一键自愈退出。"""
    import urllib.request
    from playwright.sync_api import sync_playwright
    from app.harness import plugins
    from app.providers import registry
    from app.vault import store as vault_store
    from tests.test_css_layer_and_tokens_expand import _launch_chromium, _start_isolated_uvicorn

    seeded = _seed_five_sensitive_classes(tmp_path)
    secrets = seeded["secrets"]
    plugins.save_plugin(
        {
            "id": "third-party-browser-ext",
            "name": "Third Party Browser Test Ext",
            "version": "0.2.0",
            "author": "Community",
            "enabled": 1,
            "manifest": {
                "commands": [{"command": "/browser_ext", "template": "ext {input}"}],
                "tools": [],
                "skills": [],
            },
        }
    )

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
                page = ctx.new_page()
                external_reqs: list[str] = []
                page_errs: list[str] = []
                http_errs: list[str] = []

                def _on_req(req):
                    u = req.url or ""
                    if u.startswith(("http://", "https://")) and not u.startswith(base_url):
                        external_reqs.append(u)

                page.on("request", _on_req)
                page.on("pageerror", lambda e: page_errs.append(str(e)))
                page.on("response", lambda r: http_errs.append(f"{r.status}:{r.url}") if r.status >= 400 else None)

                # Simulate Launch 1 & Launch 2 aborting BEFORE readiness handshake completes:
                # Hold /api/system/preferences so initBootGuard() runs (bootPending=true) but markBootReady() never runs.
                held_routes = []

                def _hold_prefs(route):
                    held_routes.append(route)

                page.route("**/api/system/preferences", _hold_prefs)

                # Launch 1: enters bootPending=true, aborts via pagehide before markBootReady()
                page.goto(f"{base_url}/?lang=zh-CN", wait_until="domcontentloaded")
                page.wait_for_function(
                    """() => {
                        try {
                            const g = JSON.parse(localStorage.getItem('kw_web_boot_guard_v1') || '{}');
                            return g.bootPending === true;
                        } catch { return false; }
                    }""",
                    timeout=8000,
                )
                page.goto("about:blank")
                for r in held_routes:
                    try:
                        r.abort()
                    except Exception:
                        pass
                held_routes.clear()

                # Launch 2: detects previous unready boot (consecutiveFailures=1), aborts again before markBootReady()
                page.goto(f"{base_url}/?lang=zh-CN", wait_until="domcontentloaded")
                page.wait_for_function(
                    """() => {
                        try {
                            const g = JSON.parse(localStorage.getItem('kw_web_boot_guard_v1') || '{}');
                            return g.bootPending === true && Number(g.consecutiveFailures || 0) >= 1;
                        } catch { return false; }
                    }""",
                    timeout=8000,
                )
                page.goto("about:blank")
                for r in held_routes:
                    try:
                        r.abort()
                    except Exception:
                        pass
                held_routes.clear()

                # Release route for Launch 3 -> MUST automatically enter Safe Recovery Mode!
                page.unroute("**/api/system/preferences", _hold_prefs)
                page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#kwSafeModeBanner", state="visible", timeout=10000)
                page.wait_for_timeout(300)

                safe_state = page.evaluate(
                    """() => ({
                        dsSafe: document.documentElement.dataset.safeMode || '',
                        dsMotion: document.documentElement.dataset.motion || '',
                        dsPluginsPaused: document.documentElement.dataset.pluginsPaused || '',
                        pausedFlag: localStorage.getItem('kw_custom_modules_paused_v1') || '',
                        bootGuard: window.KWApp?.bootGuard?.getState?.() || null,
                        shader: window.KWApp?.shader?.getDebugState?.() || null,
                        bannerVisible: Boolean(document.getElementById('kwSafeModeBanner')),
                        hasHealBtn: Boolean(document.getElementById('btnGbOneClickHeal')),
                        hasRepairBtn: Boolean(document.getElementById('btnGbRepairPanel')),
                        hasExitBtn: Boolean(document.getElementById('btnGbExitSafe')),
                    })"""
                )
                assert safe_state["dsSafe"] == "1", safe_state
                assert safe_state["dsMotion"] == "0", safe_state
                assert safe_state["dsPluginsPaused"] == "1", safe_state
                assert safe_state["pausedFlag"] == "1", safe_state
                assert safe_state["bootGuard"] and safe_state["bootGuard"]["safeMode"] is True, safe_state
                assert safe_state["bootGuard"]["consecutiveFailures"] >= 2, safe_state
                assert safe_state["bootGuard"]["bootReady"] is True, safe_state
                assert safe_state["shader"]["loopRunning"] is False, safe_state
                assert safe_state["shader"]["effectiveMotion"] == 0, safe_state
                assert safe_state["hasHealBtn"] and safe_state["hasRepairBtn"] and safe_state["hasExitBtn"], safe_state

                # Backend awareness: third-party plugin temporarily paused without deletion
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(f"{base_url}/api/system/diagnostics/status", timeout=5) as resp:
                    diag_stat = json.loads(resp.read().decode("utf-8"))
                assert diag_stat["safe_mode"]["active"] is True, diag_stat
                assert diag_stat["safe_mode"]["custom_plugins_enabled"] == 0, diag_stat
                assert "third-party-browser-ext" in diag_stat["safe_mode"]["paused_plugin_ids"], diag_stat

                # Data & secrets 100% preserved
                assert seeded["note_phrases"][0] in (vault_store.read_note("Physics/Lagrangian.md")["content"] or "")
                assert seeded["note_phrases"][1] in (vault_store.read_note("_private/Diary.md")["content"] or "")
                assert registry.get_api_key("custom-openai-test") == secrets["openai"]
                assert registry.get_api_key("setting:tavily_api_key") == secrets["gemini"]

                # Click One-Click Self-Heal -> exits safe mode cleanly and reloads healthy
                with page.expect_navigation(wait_until="networkidle", timeout=10000):
                    page.click("#btnGbOneClickHeal")
                page.wait_for_selector("#shell", timeout=10000)
                page.wait_for_timeout(300)

                healed = page.evaluate(
                    """() => ({
                        dsSafe: document.documentElement.dataset.safeMode || '',
                        bannerPresent: Boolean(document.getElementById('kwSafeModeBanner')),
                        bootGuard: window.KWApp?.bootGuard?.getState?.() || null,
                    })"""
                )
                assert healed["dsSafe"] == "", healed
                assert healed["bannerPresent"] is False, healed
                assert healed["bootGuard"]["safeMode"] is False, healed
                assert healed["bootGuard"]["consecutiveFailures"] == 0, healed

                # Third-party plugin stays safely disabled after one-click self-heal (not deleted!)
                pl_after = plugins.get_plugin("third-party-browser-ext")
                assert pl_after is not None and pl_after["enabled"] == 0

                # All notes, DB & keys STILL 100% preserved after self-heal
                assert seeded["note_phrases"][0] in (vault_store.read_note("Physics/Lagrangian.md")["content"] or "")
                assert seeded["note_phrases"][1] in (vault_store.read_note("_private/Diary.md")["content"] or "")
                assert registry.get_api_key("custom-openai-test") == secrets["openai"]

                assert external_reqs == [], f"Unexpected external requests during boot/safe-mode/heal: {external_reqs}"
                assert page_errs == [], f"Page errors during safe-mode lifecycle: {page_errs}"
                assert http_errs == [], f"HTTP >=400 errors during safe-mode/heal lifecycle: {http_errs}"
                ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


# =====================================================================
# Slice 5 (Seam S5): Settings Diagnostics UI (#btnExportCrashBundle) Desktop & Mobile
# =====================================================================
def test_slice5_settings_diagnostics_ui_exports_zero_leak_zip_on_desktop_and_mobile(tmp_path):
    """Seam S5: 桌面与手机设置「诊断与修复」页面明示纯本地零上传承诺，点击 #btnExportCrashBundle 下载的 .zip 5 类特征命中数为 0。"""
    from playwright.sync_api import sync_playwright
    from app.crash_bundle import audit_zip_for_sensitive_leaks
    from tests.test_css_layer_and_tokens_expand import _launch_chromium, _start_isolated_uvicorn

    seeded = _seed_five_sensitive_classes(tmp_path)
    secrets = seeded["secrets"]

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                for label, vp in (("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})):
                    ctx = browser.new_context(viewport=vp, locale="zh-CN", accept_downloads=True)
                    page = ctx.new_page()
                    errs: list[str] = []
                    ext_reqs: list[str] = []

                    page.on("console", lambda m: errs.append(f"console:{m.text}") if m.type == "error" else None)
                    page.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))
                    page.on("response", lambda r: errs.append(f"http:{r.status}:{r.url}") if r.status >= 400 else None)
                    page.on(
                        "request",
                        lambda req: ext_reqs.append(req.url)
                        if (req.url or "").startswith(("http://", "https://")) and not (req.url or "").startswith(base_url)
                        else None,
                    )

                    page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                    page.wait_for_selector("#shell", timeout=10000)

                    if label == "desktop":
                        page.click('#mainNav button[data-view="studio"]')
                        page.wait_for_selector('#studioNavBar [data-st-grp-id="g_sys"]', state="visible", timeout=8000)
                        page.click('#studioNavBar [data-st-grp-id="g_sys"]')
                        page.wait_for_selector('#studioSubTabsHost [data-st-subtab="stack"]', state="visible", timeout=8000)
                        page.click('#studioSubTabsHost [data-st-subtab="stack"]')
                    else:
                        # Mobile real user entry: open studio via direct nav or spiro dial -> system tab -> stack
                        page.goto(f"{base_url}/?view=studio&lang=zh-CN", wait_until="networkidle")
                        page.wait_for_selector('#mobSettingsTabBar [data-mob-st-tab="system"]', state="visible", timeout=8000)
                        page.click('#mobSettingsTabBar [data-mob-st-tab="system"]')
                        page.wait_for_selector('[data-open-st-tab="stack"]', state="visible", timeout=8000)
                        page.click('[data-open-st-tab="stack"]')

                    page.wait_for_selector("#kwDiagCrashBundleCard", state="visible", timeout=8000)
                    card_txt = page.locator("#kwDiagCrashBundleCard").inner_text()
                    assert "纯本地导出" in card_txt and "绝不自动上传" in card_txt, f"{label} missing disclosure: {card_txt}"
                    assert page.locator("#btnExportCrashBundle").is_visible()

                    with page.expect_download(timeout=10000) as dl_info:
                        page.click("#btnExportCrashBundle")
                    dl = dl_info.value
                    assert dl.suggested_filename.startswith("knowweave-crash-bundle-")
                    assert dl.suggested_filename.endswith(".zip")

                    dl_path = tmp_path / f"downloaded-{label}.zip"
                    dl.save_as(str(dl_path))
                    zip_bytes = dl_path.read_bytes()

                    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                        assert "manifest.json" in zf.namelist()
                        assert "runtime_summary.json" in zf.namelist()
                        rt = json.loads(zf.read("runtime_summary.json").decode("utf-8"))
                        assert rt["telemetry"]["silent_upload_enabled"] is False

                    _assert_zip_zero_leaks(zip_bytes, seeded, f"{label} downloaded zip")
                    assert errs == [], f"{label} runtime errors: {errs}"
                    assert ext_reqs == [], f"{label} unexpected external requests: {ext_reqs}"
                    ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


# =====================================================================
# Slice 6 (Review Regression Seam S6): Spaced paths, short common OS usernames, offline JSON allowlist
# =====================================================================
def test_slice6_spaced_paths_common_os_user_schema_integrity_and_offline_json_fallback(tmp_path, monkeypatch):
    """Seam S6: 含空格的本机路径彻底脱敏；常见短系统用户名(user/ok)不破坏 JSON 键名；前端离线兜底仅允许白名单配置字段。"""
    import getpass as _getpass
    from playwright.sync_api import sync_playwright
    from app.crash_bundle import build_sanitized_crash_bundle, sanitize_diagnostic_text
    from tests.test_css_layer_and_tokens_expand import _launch_chromium, _start_isolated_uvicorn

    spaced_win = r"C:\Users\John Doe\Documents\Secret Thesis\chapter1.md"
    spaced_mac = "/Users/John Doe/Desktop/Private Folder/key.txt"
    cleaned_paths = sanitize_diagnostic_text(
        f"Crash loading {spaced_win} and {spaced_mac} while reading John Doe notes",
        extra_usernames=["John Doe"],
    )
    assert "John" not in cleaned_paths and "Doe" not in cleaned_paths, cleaned_paths
    assert "Secret" not in cleaned_paths and "chapter1.md" not in cleaned_paths, cleaned_paths
    assert "Private" not in cleaned_paths and "key.txt" not in cleaned_paths, cleaned_paths

    # Even if unknown spaced path isn't in extra_usernames, intermediate spaced folders must still scrub completely
    cleaned_unknown = sanitize_diagnostic_text(
        r"Open failed at C:\Users\Jane Smith\AppData\Local\secret.txt and /Users/Jane Smith/Library/vault.db"
    )
    assert "Jane" not in cleaned_unknown and "Smith" not in cleaned_unknown, cleaned_unknown
    assert "secret.txt" not in cleaned_unknown and "vault.db" not in cleaned_unknown, cleaned_unknown

    # Common short OS usernames ("user", "ok") must NEVER corrupt static JSON keys or sqlite_quick_check
    monkeypatch.setattr(_getpass, "getuser", lambda: "user")
    monkeypatch.setenv("USERNAME", "user")
    monkeypatch.setenv("USER", "ok")
    zip_bytes, _ = build_sanitized_crash_bundle(
        client_diagnostics={
            "viewport": "1440x900",
            "recent_events": [
                {"ts": "2026-12-13T16:00:00Z", "level": "warn", "msg": f"Boot warning for {spaced_win}"},
            ],
        }
    )
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        rt = json.loads(zf.read("runtime_summary.json").decode("utf-8"))
        assert "sqlite_user_version" in rt and isinstance(rt["sqlite_user_version"], int), rt
        assert rt["sqlite_quick_check"] == "ok", rt
        cd_text = zf.read("client_diagnostics.json").decode("utf-8")
        assert "John" not in cd_text and "Doe" not in cd_text and "chapter1.md" not in cd_text, cd_text

    # Frontend offline/mobile fallback buildSanitizedDiagnosticsBundle must NOT leak profile/learn_rules/bare username/spaced paths
    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN")
                page = ctx.new_page()
                page.goto(f"{base_url}/?lang=zh-CN", wait_until="networkidle")
                page.wait_for_selector("#shell", timeout=10000)

                secret_bio = "UNIQUE_OFFLINE_BIO_SECRET_99123"
                secret_rule = "UNIQUE_OFFLINE_LEARN_RULE_77456"
                fake_disp = "AliceOfflineName88"
                payload_json = page.evaluate(
                    """async ({ secretBio, secretRule, fakeDisp, spacedWin }) => {
                        localStorage.setItem('kw_local_prefs_v1', JSON.stringify({
                            profile: { display_name: fakeDisp, bio: secretBio, onboarded: true },
                            appearance: { theme: 'light', ui_skin: 'atelier', motion: 0, language: 'zh-CN' },
                            web_search: { searxng_url: 'http://192.168.55.12:8888' },
                        }));
                        localStorage.setItem('kw_local_learn_rules_v1', JSON.stringify([{ text: secretRule }]));
                        const mod = await import('/assets/js/boot_guard.js?v=84');
                        mod.recordRuntimeEvent('warn', `Offline fail for ${fakeDisp} at ${spacedWin} via 192.168.55.12`);
                        return JSON.stringify(mod.buildSanitizedDiagnosticsBundle(window.KWApp));
                    }""",
                    {
                        "secretBio": secret_bio,
                        "secretRule": secret_rule,
                        "fakeDisp": fake_disp,
                        "spacedWin": spaced_win,
                    },
                )
                assert secret_bio not in payload_json, payload_json
                assert secret_rule not in payload_json, payload_json
                assert fake_disp not in payload_json, payload_json
                assert "John" not in payload_json and "Doe" not in payload_json, payload_json
                assert "192.168.55.12" not in payload_json, payload_json
                ctx.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
