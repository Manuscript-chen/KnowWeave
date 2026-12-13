"""Ticket 23 vertical-slice tests: auth hardening, mDNS discovery, QR X25519 key exchange & AEAD relay_protocol_v1 envelope."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.responses import JSONResponse


def test_empty_client_or_empty_host_is_never_treated_as_loopback():
    """Slice 1: request.client is None or empty host must never bypass loopback guards."""
    from app.api import sync as sync_api
    from app.main import _guard_sensitive_local_origins

    async def _ok_next(_req):
        return JSONResponse({"ok": True})

    bad_clients = [None, SimpleNamespace(host=""), SimpleNamespace(host="   ")]

    # 1) main.py sensitive local origin guard must return 403 for None / empty host
    for bad_client in bad_clients:
        for path in ("/api/sync/export-db", "/api/sync/db-config", "/api/harness/code/check"):
            req = SimpleNamespace(headers={}, url=SimpleNamespace(path=path), client=bad_client)
            resp = asyncio.run(_guard_sensitive_local_origins(req, _ok_next))
            assert resp.status_code == 403, f"Expected 403 for client={bad_client} on {path}, got {resp.status_code}"

    # 2) sync_info must redact PIN and pair_uri when client is None or host is empty
    for bad_client in bad_clients:
        req = SimpleNamespace(client=bad_client, url=SimpleNamespace(port=8765))
        info = sync_api.sync_info(req, authorization=None)
        assert info["pin"] == ""
        assert info["pair_uri"] == ""
        assert info["pin_redacted"] is True

    # 3) lan_direct_sync must NOT treat None/empty host as loopback (must reject without auth)
    for bad_client in bad_clients:
        req = SimpleNamespace(client=bad_client, url=SimpleNamespace(port=8765))
        with pytest.raises(HTTPException) as exc:
            asyncio.run(
                sync_api.lan_direct_sync(
                    sync_api.LanSyncIn(device_id="ghost_dev", device_name="Ghost"),
                    req,
                    x_sync_pin=None,
                    x_device_token=None,
                    authorization=None,
                )
            )
        assert exc.value.status_code in (401, 403)

    # 4) Full ASGI stack with scope["client"] = None or ("", 0) must return 403 on sensitive local routes
    for scope_client in (None, ("", 0), ("   ", 0)):
        r_exp = _asgi_request(scope_client, "GET", "/api/sync/export-db")
        assert r_exp.status_code == 403
        r_lan = _asgi_request(scope_client, "POST", "/api/sync/lan-sync", json_body={"device_id": "ghost_asgi"})
        assert r_lan.status_code in (401, 403)
        r_info = _asgi_request(scope_client, "GET", "/api/sync/info")
        assert r_info.status_code == 200
        assert r_info.json()["pin_redacted"] is True
        assert r_info.json()["pin"] == ""


def _asgi_request(scope_client, method: str, path: str, *, json_body=None, headers=None):
    import httpx
    from app.main import app as fastapi_app

    async def _run():
        async def _wrapped_app(scope, receive, send):
            patched = dict(scope)
            patched["client"] = scope_client
            await fastapi_app(patched, receive, send)

        transport = httpx.ASGITransport(app=_wrapped_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as cli:
            return await cli.request(method, path, json=json_body, headers=headers)

    return asyncio.run(_run())


def test_account_register_blocks_unauthenticated_remote_and_prevents_db_dump(client):
    """Slice 2: Non-loopback unauthenticated /api/sync/account/register returns 403 and dumps zero DB snapshots."""
    from app import db
    from app.vault import store

    store.write_note("公开/机密讲义.md", "# 宿主机重要笔记\nHOST_PRIVATE_STUDY_DUMP_GUARD")

    # 1) Unauthenticated remote LAN client -> 403, zero accounts/snapshots created
    r_remote = _asgi_request(
        ("192.168.1.99", 54321),
        "POST",
        "/api/sync/account/register",
        json_body={"username": "attacker_lan", "password": "password123", "device_name": "EvilLAN"},
    )
    assert r_remote.status_code == 403
    assert db.q1("SELECT id FROM sync_accounts WHERE username=?", ("attacker_lan",)) is None
    assert len(db.q("SELECT account_id FROM sync_snapshots")) == 0

    # 2) Empty client / None client -> 403
    r_empty = _asgi_request(
        None,
        "POST",
        "/api/sync/account/register",
        json_body={"username": "attacker_none", "password": "password123"},
    )
    assert r_empty.status_code == 403
    assert len(db.q("SELECT account_id FROM sync_snapshots")) == 0

    # 3) Remote with forged kwdev_ token -> 403
    r_fake_tok = _asgi_request(
        ("192.168.1.99", 54322),
        "POST",
        "/api/sync/account/register",
        headers={"X-Device-Token": "kwdev_forged_invalid_token_123456"},
        json_body={"username": "attacker_forged", "password": "password123"},
    )
    assert r_fake_tok.status_code == 403
    assert len(db.q("SELECT account_id FROM sync_snapshots")) == 0

    # 4) Loopback registration still works normally
    r_local = client.post(
        "/api/sync/account/register",
        json={"username": "local_owner", "password": "password123", "device_name": "Desktop"},
    )
    assert r_local.status_code == 200
    assert r_local.json()["username"] == "local_owner"

    # 5) Paired device with valid non-revoked kwdev_ token can register from remote LAN
    pin = client.get("/api/sync/info").json()["pin"]
    r_pair = _asgi_request(
        ("192.168.1.55", 50000),
        "POST",
        "/api/sync/lan-sync",
        json_body={"device_id": "paired_phone_reg", "device_name": "PairedPhone", "pin": pin},
    )
    assert r_pair.status_code == 200
    dev_tok = r_pair.json()["device_token"]
    r_paired_reg = _asgi_request(
        ("192.168.1.55", 50001),
        "POST",
        "/api/sync/account/register",
        headers={"X-Device-Token": dev_tok},
        json_body={"username": "paired_user", "password": "password123", "device_name": "PairedPhone"},
    )
    assert r_paired_reg.status_code == 200
    assert r_paired_reg.json()["username"] == "paired_user"


def test_revoked_device_token_rejected_under_any_pin_policy_and_never_resurrects(client):
    """Slice 3: Revoked kwdev_ token is rejected (401/403) regardless of sync_require_pin and never resurrects."""
    from app import db

    pin = client.get("/api/sync/info").json()["pin"]

    # Pair phone A and phone B over remote LAN
    r_a = _asgi_request(
        ("192.168.1.40", 51001),
        "POST",
        "/api/sync/lan-sync",
        json_body={"device_id": "phone_rev_A", "device_name": "RevokeTestA", "pin": pin},
    )
    assert r_a.status_code == 200
    tok_a = r_a.json()["device_token"]
    assert tok_a.startswith("kwdev_")

    r_b = _asgi_request(
        ("192.168.1.41", 51002),
        "POST",
        "/api/sync/lan-sync",
        json_body={"device_id": "phone_keep_B", "device_name": "KeepTestB", "pin": pin},
    )
    assert r_b.status_code == 200
    tok_b = r_b.json()["device_token"]

    # Revoke phone A from desktop loopback
    rev = client.post("/api/sync/devices/phone_rev_A/revoke")
    assert rev.status_code == 200

    # Test under BOTH pin_required=True and pin_required=False
    for pin_required in (True, False):
        pol = client.post("/api/sync/pin-policy", json={"required": pin_required})
        assert pol.status_code == 200

        # 1) Revoked token in X-Device-Token header
        r1 = _asgi_request(
            ("192.168.1.40", 51010),
            "POST",
            "/api/sync/lan-sync",
            headers={"X-Device-Token": tok_a},
            json_body={"device_id": "phone_rev_A", "device_name": "RevokeTestA"},
        )
        assert r1.status_code in (401, 403), f"pin_required={pin_required} header token resurrected: {r1.status_code}"
        assert "device_token" not in (r1.json() if r1.headers.get("content-type", "").startswith("application/json") else {})

        # 2) Revoked token in JSON body
        r2 = _asgi_request(
            ("192.168.1.40", 51011),
            "POST",
            "/api/sync/lan-sync",
            json_body={"device_id": "phone_rev_A", "device_token": tok_a},
        )
        assert r2.status_code in (401, 403), f"pin_required={pin_required} body token resurrected: {r2.status_code}"

        # 3) Revoked token in Authorization Bearer header
        r3 = _asgi_request(
            ("192.168.1.40", 51012),
            "POST",
            "/api/sync/lan-sync",
            headers={"Authorization": f"Bearer {tok_a}"},
            json_body={"device_id": "phone_rev_A"},
        )
        assert r3.status_code in (401, 403), f"pin_required={pin_required} bearer token resurrected: {r3.status_code}"

        # 4) Revoked token PLUS even valid PIN must still reject the revoked token (no silent resurrection)
        r4 = _asgi_request(
            ("192.168.1.40", 51013),
            "POST",
            "/api/sync/lan-sync",
            headers={"X-Device-Token": tok_a},
            json_body={"device_id": "phone_rev_A", "pin": pin},
        )
        assert r4.status_code in (401, 403), f"pin_required={pin_required} revoked token + pin resurrected: {r4.status_code}"

        # 5) Revoked device_id dropping its token when pin_required=False must NOT resurrect without PIN
        r5 = _asgi_request(
            ("192.168.1.40", 51014),
            "POST",
            "/api/sync/lan-sync",
            json_body={"device_id": "phone_rev_A", "device_name": "RevokeTestA"},
        )
        assert r5.status_code in (401, 403), f"pin_required={pin_required} revoked device_id resurrected: {r5.status_code}"

        # 6) Confirm DB still marks phone_rev_A revoked=1 and phone_keep_B still syncs cleanly
        row_a = db.q1("SELECT revoked FROM sync_devices WHERE device_id=?", ("phone_rev_A",))
        assert row_a and int(row_a["revoked"]) == 1
        r_b_ok = _asgi_request(
            ("192.168.1.41", 51020),
            "POST",
            "/api/sync/lan-sync",
            headers={"X-Device-Token": tok_b},
            json_body={"device_id": "phone_keep_B"},
        )
        assert r_b_ok.status_code == 200


def test_consecutive_wrong_pin_triggers_exponential_backoff_lockout(client):
    """Slice 4: Consecutive wrong PIN attempts trigger 429 rate-limit lockout with Retry-After and exponential backoff."""
    info = client.get("/api/sync/info").json()
    real_pin = info["pin"]
    wrong_pin = "000000" if real_pin != "000000" else "999999"

    attacker = ("192.168.1.200", 52000)

    # First 4 consecutive wrong PINs -> 401
    for i in range(4):
        r = _asgi_request(
            attacker,
            "POST",
            "/api/sync/pair",
            json_body={"pin": wrong_pin, "device_name": f"Brute{i}"},
        )
        assert r.status_code == 401, f"Attempt {i + 1} expected 401, got {r.status_code}"

    # 5th consecutive wrong PIN -> triggers lockout (429 + Retry-After >= 15)
    r5 = _asgi_request(
        attacker,
        "POST",
        "/api/sync/pair",
        json_body={"pin": wrong_pin, "device_name": "Brute4"},
    )
    assert r5.status_code == 429, f"5th wrong PIN expected 429, got {r5.status_code}"
    retry1 = int(r5.headers.get("retry-after", "0"))
    assert retry1 >= 15

    # While locked out, even submitting the REAL PIN on /api/sync/lan-sync from the same client is rejected with 429
    r_locked_real = _asgi_request(
        attacker,
        "POST",
        "/api/sync/lan-sync",
        json_body={"device_id": "attacker_dev", "device_name": "Attacker", "pin": real_pin},
    )
    assert r_locked_real.status_code == 429
    assert int(r_locked_real.headers.get("retry-after", "0")) >= 1

    # Another legitimate client on a different IP is NOT locked out and can pair with the real PIN
    legit = ("192.168.1.201", 52001)
    r_legit = _asgi_request(
        legit,
        "POST",
        "/api/sync/pair",
        json_body={"pin": real_pin, "device_name": "LegitPhone"},
    )
    assert r_legit.status_code == 200
    assert r_legit.json()["paired"] is True

    # Verify exponential backoff escalates on second lockout cycle (public sync_crypto seam)
    from app import sync_crypto

    t0 = 1_800_000_000.0
    lock1 = 0
    for _ in range(sync_crypto.PIN_MAX_FAILURES):
        lock1 = sync_crypto.record_pin_failure("192.168.1.250", "dev_exp", now=t0)
    assert lock1 == sync_crypto.PIN_BASE_LOCKOUT_SEC
    lock2 = 0
    t1 = t0 + lock1 + 1.0
    for _ in range(sync_crypto.PIN_MAX_FAILURES):
        lock2 = sync_crypto.record_pin_failure("192.168.1.250", "dev_exp", now=t1)
    assert lock2 == sync_crypto.PIN_BASE_LOCKOUT_SEC * 2
    assert lock2 > lock1


def test_qr_pairing_key_exchange_and_aead_encrypted_envelope_sync_roundtrip(client):
    """Slice 5: QR X25519 key exchange derives matching AES-256-GCM session key and roundtrips relay_protocol_v1 sync envelope."""
    import secrets

    from app import sync_crypto
    from app.vault import store

    store.write_note("公开/桌面讲义.md", "# 桌面端信号与系统\nDESKTOP_SECRET_BODY_42")

    # 1) Desktop info exposes pairing_ready, X25519 public key, relay_protocol_v1 metadata, and compact pair_uri
    info = client.get("/api/sync/info").json()
    assert info["pairing_ready"] is True
    assert info["relay_protocol_version"] == "relay_protocol_v1"
    assert info["aead_cipher"] == "AES-256-GCM"
    host_pub_b64 = info["pairing_public_key"]
    host_did = info["host_device_id"]
    pin = info["pin"]
    assert host_pub_b64 and host_did.startswith("pc_")
    assert f"pk={host_pub_b64}" in info["pair_uri"]
    assert len(info["pair_uri"].encode("utf-8")) <= 271

    # 2) Mobile generates its own X25519 keypair + nonce and performs QR key exchange
    cli_priv, cli_pub_b64 = sync_crypto.generate_x25519_keypair()
    cli_nonce = sync_crypto.b64u_encode(secrets.token_bytes(16))
    r_ex = _asgi_request(
        ("192.168.1.70", 53000),
        "POST",
        "/api/sync/pair/exchange",
        json_body={
            "device_id": "phone_aead_01",
            "device_name": "Pixel 9 Study",
            "pin": pin,
            "client_public_key": cli_pub_b64,
            "client_nonce": cli_nonce,
            "protocol_version": "relay_protocol_v1",
        },
    )
    assert r_ex.status_code == 200, r_ex.text
    ex = r_ex.json()
    assert ex["ok"] is True
    assert ex["protocol_version"] == "relay_protocol_v1"
    assert ex["cipher"] == "AES-256-GCM"
    assert ex["device_token"].startswith("kwdev_")
    assert ex["host_public_key"] == host_pub_b64
    assert "session_key" not in ex  # Session key NEVER crosses the wire!

    # Mobile derives the exact same 32-byte AES-256-GCM session key locally
    session_key = sync_crypto.derive_session_key(
        cli_priv,
        ex["host_public_key"],
        client_nonce=cli_nonce,
        server_nonce=ex["server_nonce"],
        host_device_id=host_did,
        peer_device_id="phone_aead_01",
    )
    assert sync_crypto.compute_key_id(session_key) == ex["key_id"]

    # 3) Seal a lan_sync request inside a relay_protocol_v1 AEAD envelope (seq=1)
    env_req = sync_crypto.seal_envelope(
        {
            "action": "lan_sync",
            "payload": {
                "notes": [
                    {
                        "path": "手机加密同步/AEAD笔记.md",
                        "content": "# 密文通道笔记\nMOBILE_ENCRYPTED_PAYLOAD_99",
                        "updated_at": "2026-12-13T10:00:00+00:00",
                    }
                ]
            },
        },
        session_key=session_key,
        sender_device_id="phone_aead_01",
        target_device_id=host_did,
        seq=1,
    )
    # Wire payload must expose routing header only; zero plaintext note content on the wire!
    assert env_req["header"]["protocol_version"] == "relay_protocol_v1"
    assert env_req["header"]["sender_device_id"] == "phone_aead_01"
    assert env_req["header"]["target_device_id"] == host_did
    assert env_req["header"]["seq"] == 1
    assert env_req["header"]["cipher"] == "AES-256-GCM"
    assert "MOBILE_ENCRYPTED_PAYLOAD_99" not in str(env_req)

    r_env = _asgi_request(
        ("192.168.1.70", 53001),
        "POST",
        "/api/sync/envelope",
        headers={"X-Device-Token": ex["device_token"]},
        json_body=env_req,
    )
    assert r_env.status_code == 200, r_env.text
    raw_resp_text = r_env.text
    # Response wire payload must ALSO be encrypted (zero plaintext desktop note on the wire!)
    assert "DESKTOP_SECRET_BODY_42" not in raw_resp_text
    resp_env = r_env.json()
    assert resp_env["header"]["protocol_version"] == "relay_protocol_v1"
    assert resp_env["header"]["sender_device_id"] == host_did
    assert resp_env["header"]["target_device_id"] == "phone_aead_01"
    assert resp_env["header"]["seq"] == 1

    # Mobile decrypts and authenticates response envelope
    opened = sync_crypto.open_envelope(
        resp_env,
        session_key=session_key,
        expected_target_device_id="phone_aead_01",
        min_seq=1,
    )
    assert opened["ok"] is True
    assert opened["action"] == "lan_sync"
    paths = {n["path"] for n in opened["result"]["bundle"]["notes"]}
    assert "公开/桌面讲义.md" in paths
    assert "手机加密同步/AEAD笔记.md" in paths
    assert store.read_note("手机加密同步/AEAD笔记.md") is not None


def _pair_aead_client(client, *, device_id: str, remote_ip: str = "192.168.1.75"):
    import secrets

    from app import sync_crypto

    info = client.get("/api/sync/info").json()
    cli_priv, cli_pub_b64 = sync_crypto.generate_x25519_keypair()
    cli_nonce = sync_crypto.b64u_encode(secrets.token_bytes(16))
    r_ex = _asgi_request(
        (remote_ip, 54000),
        "POST",
        "/api/sync/pair/exchange",
        json_body={
            "device_id": device_id,
            "device_name": f"Phone-{device_id}",
            "pin": info["pin"],
            "client_public_key": cli_pub_b64,
            "client_nonce": cli_nonce,
            "protocol_version": "relay_protocol_v1",
        },
    )
    assert r_ex.status_code == 200, r_ex.text
    ex = r_ex.json()
    session_key = sync_crypto.derive_session_key(
        cli_priv,
        ex["host_public_key"],
        client_nonce=cli_nonce,
        server_nonce=ex["server_nonce"],
        host_device_id=ex["host_device_id"],
        peer_device_id=device_id,
    )
    return {
        "device_id": device_id,
        "device_token": ex["device_token"],
        "host_device_id": ex["host_device_id"],
        "session_key": session_key,
        "remote_ip": remote_ip,
    }


def _flip_b64u_byte(b64u: str, index: int = 0) -> str:
    from app import sync_crypto

    raw = bytearray(sync_crypto.b64u_decode(b64u))
    raw[index % len(raw)] ^= 0x01
    return sync_crypto.b64u_encode(bytes(raw))


def test_aead_envelope_rejects_tamper_replay_disallowed_actions_and_supports_whitelisted_remote_control(client):
    """Slice 6: 100% rejection of ciphertext/MAC/nonce/header tamper & replay seq; whitelisted remote control only; revoked device denied."""
    import copy
    import time

    from app import sync_crypto

    peer = _pair_aead_client(client, device_id="phone_adv_01")
    hdrs = {"X-Device-Token": peer["device_token"]}

    # 1) Valid seq=1 ping succeeds
    env1 = sync_crypto.seal_envelope(
        {"action": "ping", "payload": {}},
        session_key=peer["session_key"],
        sender_device_id=peer["device_id"],
        target_device_id=peer["host_device_id"],
        seq=1,
    )
    r1 = _asgi_request((peer["remote_ip"], 54001), "POST", "/api/sync/envelope", headers=hdrs, json_body=env1)
    assert r1.status_code == 200

    # 2) Replay exact same seq=1 -> 100% rejected (403)
    r_rep1 = _asgi_request((peer["remote_ip"], 54002), "POST", "/api/sync/envelope", headers=hdrs, json_body=env1)
    assert r_rep1.status_code == 403

    # 3) Fresh valid seq=5 succeeds, then historical seq=3 (older than 5) -> 100% rejected (403)
    env5 = sync_crypto.seal_envelope(
        {"action": "ping", "payload": {}},
        session_key=peer["session_key"],
        sender_device_id=peer["device_id"],
        target_device_id=peer["host_device_id"],
        seq=5,
    )
    assert _asgi_request((peer["remote_ip"], 54003), "POST", "/api/sync/envelope", headers=hdrs, json_body=env5).status_code == 200
    env3 = sync_crypto.seal_envelope(
        {"action": "ping", "payload": {}},
        session_key=peer["session_key"],
        sender_device_id=peer["device_id"],
        target_device_id=peer["host_device_id"],
        seq=3,
    )
    assert _asgi_request((peer["remote_ip"], 54004), "POST", "/api/sync/envelope", headers=hdrs, json_body=env3).status_code == 403

    # 4) Tamper EVERY component of a fresh seq=99 envelope -> 100% rejected (403) AND must NOT poison last_rx_seq!
    env_base = sync_crypto.seal_envelope(
        {"action": "ping", "payload": {}},
        session_key=peer["session_key"],
        sender_device_id=peer["device_id"],
        target_device_id=peer["host_device_id"],
        seq=99,
    )
    tampered_variants = []
    # Flip first, middle, last byte of ciphertext
    ct_len = len(sync_crypto.b64u_decode(env_base["ciphertext"]))
    for idx in (0, ct_len // 2, ct_len - 1):
        v = copy.deepcopy(env_base)
        v["ciphertext"] = _flip_b64u_byte(v["ciphertext"], idx)
        tampered_variants.append(("ciphertext", v))
    # Flip MAC tag
    v_mac = copy.deepcopy(env_base)
    v_mac["mac"] = _flip_b64u_byte(v_mac["mac"], 0)
    tampered_variants.append(("mac", v_mac))
    # Flip Nonce
    v_nonce = copy.deepcopy(env_base)
    v_nonce["nonce"] = _flip_b64u_byte(v_nonce["nonce"], 0)
    tampered_variants.append(("nonce", v_nonce))
    # Tamper AAD header fields (seq, ttl, envelope_id)
    for field, new_val in (("seq", 100), ("ttl", 59), ("envelope_id", "env_forged_123456")):
        v_hdr = copy.deepcopy(env_base)
        v_hdr["header"][field] = new_val
        tampered_variants.append((f"header.{field}", v_hdr))

    for label, bad_env in tampered_variants:
        r_bad = _asgi_request((peer["remote_ip"], 54005), "POST", "/api/sync/envelope", headers=hdrs, json_body=bad_env)
        assert r_bad.status_code == 403, f"Tampered {label} was not rejected! status={r_bad.status_code}"

    # Verify failed seq=99 tampers did NOT poison last_rx_seq: seq=6 still works!
    env6 = sync_crypto.seal_envelope(
        {"action": "ping", "payload": {}},
        session_key=peer["session_key"],
        sender_device_id=peer["device_id"],
        target_device_id=peer["host_device_id"],
        seq=6,
    )
    assert _asgi_request((peer["remote_ip"], 54006), "POST", "/api/sync/envelope", headers=hdrs, json_body=env6).status_code == 200

    # 5) Expired TTL envelope -> 403
    env_exp = sync_crypto.seal_envelope(
        {"action": "ping", "payload": {}},
        session_key=peer["session_key"],
        sender_device_id=peer["device_id"],
        target_device_id=peer["host_device_id"],
        seq=7,
        timestamp=int(time.time()) - 120,
        ttl=60,
    )
    assert _asgi_request((peer["remote_ip"], 54007), "POST", "/api/sync/envelope", headers=hdrs, json_body=env_exp).status_code == 403

    # 6) Whitelisted remote control: safe preferences patch (ignores privacy!) & sandboxed remote_code_check
    env_pref = sync_crypto.seal_envelope(
        {
            "action": "remote_prefs_patch",
            "payload": {
                "appearance": {"theme": "dark"},
                "privacy": {"airgapped_offline": True, "private_vault": False},
            },
        },
        session_key=peer["session_key"],
        sender_device_id=peer["device_id"],
        target_device_id=peer["host_device_id"],
        seq=8,
    )
    r_pref = _asgi_request((peer["remote_ip"], 54008), "POST", "/api/sync/envelope", headers=hdrs, json_body=env_pref)
    assert r_pref.status_code == 200, r_pref.text
    opened_pref = sync_crypto.open_envelope(
        r_pref.json(),
        session_key=peer["session_key"],
        expected_target_device_id=peer["device_id"],
        min_seq=1,
    )
    assert opened_pref["result"]["preferences"]["appearance"]["theme"] == "dark"
    # Privacy flags MUST NOT be modified by remote_prefs_patch!
    from app import db
    saved_prefs = db.get_setting("user_preferences", {}) or {}
    assert not (saved_prefs.get("privacy") or {}).get("airgapped_offline")

    # Sandboxed code check over AEAD envelope
    env_code = sync_crypto.seal_envelope(
        {
            "action": "remote_code_check",
            "payload": {"language": "python", "code": "print(21 + 21)", "stdin": ""},
        },
        session_key=peer["session_key"],
        sender_device_id=peer["device_id"],
        target_device_id=peer["host_device_id"],
        seq=9,
    )
    r_code = _asgi_request((peer["remote_ip"], 54009), "POST", "/api/sync/envelope", headers=hdrs, json_body=env_code)
    assert r_code.status_code == 200, r_code.text
    opened_code = sync_crypto.open_envelope(
        r_code.json(),
        session_key=peer["session_key"],
        expected_target_device_id=peer["device_id"],
        min_seq=1,
    )
    assert "42" in str(opened_code["result"].get("stdout") or "")

    # 7) Non-whitelisted dangerous action (shell_exec / export_keys) -> 403
    for bad_action in ("shell_exec", "export_keys", "reset_user_data"):
        env_bad_act = sync_crypto.seal_envelope(
            {"action": bad_action, "payload": {}},
            session_key=peer["session_key"],
            sender_device_id=peer["device_id"],
            target_device_id=peer["host_device_id"],
            seq=10,
        )
        r_bad_act = _asgi_request((peer["remote_ip"], 54010), "POST", "/api/sync/envelope", headers=hdrs, json_body=env_bad_act)
        assert r_bad_act.status_code == 403

    # 8) Revoking the device immediately rejects all subsequent AEAD envelopes (401)
    assert client.post(f"/api/sync/devices/{peer['device_id']}/revoke").status_code == 200
    env_after_rev = sync_crypto.seal_envelope(
        {"action": "ping", "payload": {}},
        session_key=peer["session_key"],
        sender_device_id=peer["device_id"],
        target_device_id=peer["host_device_id"],
        seq=11,
    )
    r_rev = _asgi_request((peer["remote_ip"], 54011), "POST", "/api/sync/envelope", headers=hdrs, json_body=env_after_rev)
    assert r_rev.status_code in (401, 403)
    # Even without token header, revoked device cannot send AEAD envelope
    r_rev_nohdr = _asgi_request((peer["remote_ip"], 54012), "POST", "/api/sync/envelope", json_body=env_after_rev)
    assert r_rev_nohdr.status_code in (401, 403)


def test_webdav_sync_with_aead_envelope_encrypts_at_rest_and_rejects_tamper(client, monkeypatch):
    """Slice 7: WebDAV sync with encrypt_envelope=True wraps bundle in relay_protocol_v1 AES-256-GCM and rejects tampered remote ciphertext."""
    import json

    import httpx

    from app.vault import store

    store.write_note("公开/云加密笔记.md", "# 云端端到端密文\nWEBDAV_ZERO_KNOWLEDGE_SECRET_777")

    stored_blobs: dict[str, bytes] = {}

    class MockWebDavTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            key = str(request.url)
            if request.method == "PUT":
                stored_blobs[key] = bytes(request.content)
                return httpx.Response(201, request=request)
            if request.method == "GET":
                if key not in stored_blobs:
                    return httpx.Response(404, request=request)
                return httpx.Response(200, content=stored_blobs[key], request=request)
            return httpx.Response(405, request=request)

    orig_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_async_client(*a, **{**kw, "transport": MockWebDavTransport()}),
    )

    # 1) Configure WebDAV with encrypt_envelope=True and e2e_passphrase (passphrase never echoed!)
    r_cfg = client.put(
        "/api/sync/db-config",
        json={
            "provider": "webdav",
            "endpoint_url": "https://1.1.1.1/dav",
            "namespace": "e2e_space",
            "encrypt_envelope": True,
            "e2e_passphrase": "my-strong-sync-passphrase-2026",
        },
    )
    assert r_cfg.status_code == 200, r_cfg.text
    cfg_json = r_cfg.json()
    assert cfg_json["encrypt_envelope"] is True
    assert cfg_json["has_e2e_passphrase"] is True
    assert "my-strong-sync-passphrase-2026" not in str(cfg_json)

    # 2) Push to WebDAV -> wire blob must be a relay_protocol_v1 AES-256-GCM envelope with ZERO plaintext note!
    r_push = client.post("/api/sync/db-sync", json={"direction": "push"})
    assert r_push.status_code == 200, r_push.text
    assert len(stored_blobs) == 1
    blob_key, blob_bytes = next(iter(stored_blobs.items()))
    blob_text = blob_bytes.decode("utf-8")
    assert "WEBDAV_ZERO_KNOWLEDGE_SECRET_777" not in blob_text
    env_obj = json.loads(blob_text)
    assert env_obj["header"]["protocol_version"] == "relay_protocol_v1"
    assert env_obj["header"]["cipher"] == "AES-256-GCM"

    # 3) Delete local note, then pull from encrypted WebDAV -> restores note cleanly
    store.delete_note("公开/云加密笔记.md")
    assert store.read_note("公开/云加密笔记.md") is None
    r_pull = client.post("/api/sync/db-sync", json={"direction": "pull"})
    assert r_pull.status_code == 200, r_pull.text
    restored = store.read_note("公开/云加密笔记.md")
    assert restored and "WEBDAV_ZERO_KNOWLEDGE_SECRET_777" in restored["content"]

    # 4) Tamper with 1 byte of the WebDAV ciphertext -> pull MUST reject!
    tampered = json.loads(blob_text)
    tampered["ciphertext"] = _flip_b64u_byte(tampered["ciphertext"], 0)
    stored_blobs[blob_key] = json.dumps(tampered).encode("utf-8")
    r_bad_pull = client.post("/api/sync/db-sync", json={"direction": "pull"})
    assert r_bad_pull.status_code in (400, 403, 502)


def test_mdns_discovery_and_zero_plaintext_lan_ip_across_all_sync_apis(client, monkeypatch):
    """Slice 8: mDNS advertiser/discovery exposes friendly names only; zero plaintext LAN IP across all sync APIs and logs."""
    import re
    import socket

    from app import mdns_discovery, sync_crypto
    from app.api import sync as sync_api

    private_ip_re = re.compile(
        r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"
    )

    # Simulate a desktop host whose NICs and even hostname contain private LAN IPs
    monkeypatch.setattr(sync_api, "_lan_ips", lambda: ["192.168.31.88", "10.0.0.15", "172.16.5.9"])
    monkeypatch.setattr(socket, "gethostname", lambda: "StudyPC-192.168.31.88")

    # 1) mDNS manager stays in safe standby under KW_TESTING=1 (no real multicast sockets)
    st = mdns_discovery.get_mdns_status()
    assert st["service_type"] == "_knowweave._tcp.local."
    assert st["status"] in ("standby", "advertising")
    assert not private_ip_re.search(str(st))

    # Register a simulated discovered same-Wi-Fi peer with a raw IP in its raw name -> must sanitize cleanly
    mdns_discovery.register_discovered_peer(
        {
            "device_id": "pc_peer_001",
            "name": "Dorm-Laptop 192.168.31.99",
            "mdns_host": "dorm-laptop.local",
            "port": 8765,
            "role": "电脑",
            "relay_protocol_version": "relay_protocol_v1",
            "pairing_key_fingerprint": "AAAA-BBBB-CCCC-DDDD",
        }
    )
    try:
        r_peers = client.get("/api/sync/mdns/peers")
        assert r_peers.status_code == 200, r_peers.text
        peers_txt = r_peers.text
        assert not private_ip_re.search(peers_txt), f"LAN IP leaked in /api/sync/mdns/peers: {peers_txt}"
        peers = r_peers.json()["peers"]
        assert any(p["device_id"] == "pc_peer_001" and "Dorm-Laptop" in p["name"] for p in peers)

        # 2) Check ALL sync API responses contain ZERO plaintext private LAN IPs
        r_info = client.get("/api/sync/info")
        assert r_info.status_code == 200
        info = r_info.json()
        assert not private_ip_re.search(r_info.text), f"LAN IP leaked in /api/sync/info: {r_info.text}"
        assert info["mdns"]["service_type"] == "_knowweave._tcp.local."
        assert info["mdns_host"].endswith(".local")
        assert "192.168" not in info["server_name"]
        assert "192.168" not in info["pair_uri"]

        r_ping = client.get("/api/sync/ping")
        assert r_ping.status_code == 200
        assert not private_ip_re.search(r_ping.text), f"LAN IP leaked in /api/sync/ping: {r_ping.text}"
        assert r_ping.json()["mdns_service"] == "_knowweave._tcp.local."

        r_pair = client.post("/api/sync/pair", json={"pin": info["pin"], "device_name": "Phone 192.168.1.44"})
        assert r_pair.status_code == 200
        assert not private_ip_re.search(r_pair.text), f"LAN IP leaked in /api/sync/pair: {r_pair.text}"

        r_lan = client.post("/api/sync/lan-sync", json={"device_id": "phone_zero_ip", "device_name": "Phone-10.0.0.8", "pin": info["pin"]})
        assert r_lan.status_code == 200
        assert not private_ip_re.search(r_lan.text), f"LAN IP leaked in /api/sync/lan-sync: {r_lan.text}"

        # 3) Log sanitization helper removes private LAN IPs completely
        sanitized = sync_crypto.sanitize_no_lan_ip("Peer connected from 192.168.31.88:8765 via 10.0.0.5")
        assert not private_ip_re.search(sanitized)
    finally:
        mdns_discovery.clear_discovered_peers()


def test_js_frontend_and_python_backend_x25519_aead_envelope_interop(client):
    """Slice 9: Prove byte-for-byte cryptographic interop between frontend/js/sync_manager.js (WebCrypto + RFC7748) and Python sync_crypto."""
    import json
    import pathlib
    import shutil
    import subprocess

    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("node not installed")

    wt_root = pathlib.Path(__file__).resolve().parents[2]
    sync_mgr_url = (wt_root / "frontend" / "js" / "sync_manager.js").as_uri()
    js_env_shim = (
        "globalThis.window = globalThis;"
        "globalThis.addEventListener = () => {};"
        "globalThis.removeEventListener = () => {};"
        "globalThis.dispatchEvent = () => {};"
        "globalThis.HTMLElement = class {};"
        "globalThis.HTMLSelectElement = class { get value() { return ''; } set value(_v) {} };"
        "globalThis.document = { documentElement: { dataset: {}, lang: 'zh-CN' }, head: { appendChild() {} }, body: null, querySelector: () => null, querySelectorAll: () => [], createElement: () => ({ style: {}, setAttribute() {} }), addEventListener() {} };"
        "globalThis.location = { protocol: 'http:', hostname: '127.0.0.1', port: '8765', origin: 'http://127.0.0.1:8765', href: 'http://127.0.0.1:8765/' };"
        "globalThis.localStorage = { _m: new Map(), getItem(k) { return this._m.get(k) ?? null; }, setItem(k, v) { this._m.set(k, String(v)); }, removeItem(k) { this._m.delete(k); } };"
        "globalThis.sessionStorage = { _m: new Map(), getItem(k) { return this._m.get(k) ?? null; }, setItem(k, v) { this._m.set(k, String(v)); }, removeItem(k) { this._m.delete(k); } };"
    )

    # Step A: Ask JS (Node) to generate an X25519 keypair + client_nonce + parse desktop pair_uri
    info = client.get("/api/sync/info").json()
    js_step1 = f"""
{js_env_shim}
const mod = await import({json.dumps(sync_mgr_url)});
const parsed = mod.parsePairInput({json.dumps(info["pair_uri"])});
const kp = mod.x25519GenerateKeypair();
const nonceBytes = new Uint8Array(16);
globalThis.crypto.getRandomValues(nonceBytes);
const out = {{
  parsed,
  privB64u: mod.b64uEncodeBytes(kp.privateKey),
  pubB64u: kp.publicKeyB64u,
  clientNonce: mod.b64uEncodeBytes(nonceBytes),
}};
console.log(JSON.stringify(out));
"""
    r1 = subprocess.run([node_bin, "--input-type=module", "-e", js_step1], capture_output=True, text=True, check=True)
    js_init = json.loads(r1.stdout.strip().splitlines()[-1])
    assert js_init["parsed"]["pin"] == info["pin"]
    assert js_init["parsed"]["publicKey"] == info["pairing_public_key"]
    assert js_init["parsed"]["hostDeviceId"] == info["host_device_id"]

    # Step B: Python backend performs /api/sync/pair/exchange with JS client's X25519 public key
    r_ex = _asgi_request(
        ("192.168.1.88", 55000),
        "POST",
        "/api/sync/pair/exchange",
        json_body={
            "device_id": "js_mobile_interop_01",
            "device_name": "JS-Interop-Phone",
            "pin": js_init["parsed"]["pin"],
            "client_public_key": js_init["pubB64u"],
            "client_nonce": js_init["clientNonce"],
            "protocol_version": "relay_protocol_v1",
        },
    )
    assert r_ex.status_code == 200, r_ex.text
    ex = r_ex.json()

    # Step C: JS derives session key and seals a relay_protocol_v1 AEAD envelope for action='ping'
    js_step2 = f"""
{js_env_shim}
const mod = await import({json.dumps(sync_mgr_url)});
const priv = mod.b64uDecodeBytes({json.dumps(js_init["privB64u"])});
const sk = await mod.deriveAeadSessionKey({{
  localPrivateKey: priv,
  peerPublicKeyB64u: {json.dumps(ex["host_public_key"])},
  clientNonce: {json.dumps(js_init["clientNonce"])},
  serverNonce: {json.dumps(ex["server_nonce"])},
  hostDeviceId: {json.dumps(ex["host_device_id"])},
  peerDeviceId: "js_mobile_interop_01",
}});
const keyId = await mod.computeAeadKeyId(sk);
const env = await mod.sealAeadEnvelope(
  {{ action: "ping", payload: {{}} }},
  {{ sessionKey: sk, senderDeviceId: "js_mobile_interop_01", targetDeviceId: {json.dumps(ex["host_device_id"])}, seq: 1 }}
);
console.log(JSON.stringify({{ keyId, skB64u: mod.b64uEncodeBytes(sk), env }}));
"""
    r2 = subprocess.run([node_bin, "--input-type=module", "-e", js_step2], capture_output=True, text=True, check=True)
    js_sealed = json.loads(r2.stdout.strip().splitlines()[-1])
    assert js_sealed["keyId"] == ex["key_id"], "JS and Python derived different HKDF session keys!"

    # Step D: Python backend decrypts & verifies JS-sealed AEAD envelope and returns Python-sealed AEAD response
    r_env = _asgi_request(
        ("192.168.1.88", 55001),
        "POST",
        "/api/sync/envelope",
        headers={"X-Device-Token": ex["device_token"]},
        json_body=js_sealed["env"],
    )
    assert r_env.status_code == 200, r_env.text
    py_resp_env = r_env.json()

    # Step E: JS opens & verifies Python-sealed AEAD response AND rejects a 1-byte tampered copy
    tampered_resp = json.loads(json.dumps(py_resp_env))
    tampered_resp["ciphertext"] = _flip_b64u_byte(tampered_resp["ciphertext"], 0)
    js_step3 = f"""
{js_env_shim}
const mod = await import({json.dumps(sync_mgr_url)});
const sk = mod.b64uDecodeBytes({json.dumps(js_sealed["skB64u"])});
const opened = await mod.openAeadEnvelope({json.dumps(py_resp_env)}, {{
  sessionKey: sk,
  expectedSenderDeviceId: {json.dumps(ex["host_device_id"])},
  expectedTargetDeviceId: "js_mobile_interop_01",
  minSeq: 1,
}});
let tamperRejected = false;
try {{
  await mod.openAeadEnvelope({json.dumps(tampered_resp)}, {{
    sessionKey: sk,
    expectedSenderDeviceId: {json.dumps(ex["host_device_id"])},
    expectedTargetDeviceId: "js_mobile_interop_01",
    minSeq: 1,
  }});
}} catch {{
  tamperRejected = true;
}}
console.log(JSON.stringify({{ opened, tamperRejected }}));
"""
    r3 = subprocess.run([node_bin, "--input-type=module", "-e", js_step3], capture_output=True, text=True, check=True)
    js_opened = json.loads(r3.stdout.strip().splitlines()[-1])
    assert js_opened["opened"]["ok"] is True
    assert js_opened["opened"]["action"] == "ping"
    assert js_opened["opened"]["result"]["host_device_id"] == ex["host_device_id"]
    assert js_opened["tamperRejected"] is True


def test_review_hardening_concurrent_replay_cloud_downgrade_bad_pubkey_and_log_filter(client, monkeypatch):
    """Code-review hardening checks: concurrent TOCTOU replay blocked, cloud AEAD downgrade/rollback blocked, bad pubkey leaves revoked untouched, log IP filter redacts LAN IPs."""
    import json
    import logging

    import httpx

    from app import db, sync_crypto
    from app.main import app as fastapi_app

    # 1) Concurrent identical-seq replay TOCTOU guard -> strictly 1 x 200, 1 x 403
    peer = _pair_aead_client(client, device_id="phone_race_01", remote_ip="192.168.1.91")
    env_race = sync_crypto.seal_envelope(
        {"action": "lan_sync", "payload": {}},
        session_key=peer["session_key"],
        sender_device_id=peer["device_id"],
        target_device_id=peer["host_device_id"],
        seq=1,
    )

    async def _fire_concurrent():
        async def _wrapped(scope, receive, send):
            patched = dict(scope)
            patched["client"] = (peer["remote_ip"], 56000)
            await fastapi_app(patched, receive, send)

        transport = httpx.ASGITransport(app=_wrapped)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as cli:
            hdrs = {"X-Device-Token": peer["device_token"]}
            return await asyncio.gather(
                cli.post("/api/sync/envelope", headers=hdrs, json=env_race),
                cli.post("/api/sync/envelope", headers=hdrs, json=env_race),
            )

    r_a, r_b = asyncio.run(_fire_concurrent())
    assert sorted([r_a.status_code, r_b.status_code]) == [200, 403]

    # 2) Bad client_public_key on /pair/exchange must NOT un-revoke a revoked device or create an orphan row
    assert client.post(f"/api/sync/devices/{peer['device_id']}/revoke").status_code == 200
    pin = client.get("/api/sync/info").json()["pin"]
    r_bad_pk = _asgi_request(
        ("192.168.1.92", 56001),
        "POST",
        "/api/sync/pair/exchange",
        json_body={
            "device_id": peer["device_id"],
            "device_name": "BadKeyPhone",
            "pin": pin,
            "client_public_key": "not_a_valid_32_byte_key",
            "client_nonce": "nonce_123456789012",
            "protocol_version": "relay_protocol_v1",
        },
    )
    assert r_bad_pk.status_code == 400
    row_rev = db.q1("SELECT revoked FROM sync_devices WHERE device_id=?", (peer["device_id"],))
    assert row_rev and int(row_rev["revoked"]) == 1

    # 3) Cloud AEAD encrypt_envelope=True rejects plaintext downgrade, version tamper, and seq rollback
    remote_blob: dict[str, bytes] = {}

    class MockTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            k = str(request.url)
            if request.method == "PUT":
                remote_blob[k] = bytes(request.content)
                return httpx.Response(201, request=request)
            if request.method == "GET":
                return httpx.Response(200, content=remote_blob[k], request=request)
            return httpx.Response(405, request=request)

    orig_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_async_client(*a, **{**kw, "transport": MockTransport()}),
    )
    assert client.put(
        "/api/sync/db-config",
        json={
            "provider": "webdav",
            "endpoint_url": "https://1.1.1.1/dav",
            "namespace": "strict_e2e",
            "encrypt_envelope": True,
            "e2e_passphrase": "strict-passphrase-2026",
        },
    ).status_code == 200
    assert client.post("/api/sync/db-sync", json={"direction": "push"}).status_code == 200
    blob_url = next(iter(remote_blob))
    env_seq1 = bytes(remote_blob[blob_url])
    # Second push advances seq to 2, then pull records last_rx_seq=2
    assert client.post("/api/sync/db-sync", json={"direction": "push"}).status_code == 200
    assert client.post("/api/sync/db-sync", json={"direction": "pull"}).status_code == 200

    # Rollback attack with older seq=1 envelope -> 403!
    remote_blob[blob_url] = env_seq1
    assert client.post("/api/sync/db-sync", json={"direction": "pull"}).status_code == 403

    # Plaintext downgrade injection when encrypt_envelope=True -> 403!
    remote_blob[blob_url] = json.dumps({"notes": [{"path": "injected.md", "content": "EVIL"}]}).encode("utf-8")
    assert client.post("/api/sync/db-sync", json={"direction": "pull"}).status_code == 403

    # Version-field tamper downgrade -> 403!
    tampered_ver = json.loads(env_seq1.decode("utf-8"))
    tampered_ver["header"]["protocol_version"] = "plaintext_v0"
    remote_blob[blob_url] = json.dumps(tampered_ver).encode("utf-8")
    assert client.post("/api/sync/db-sync", json={"direction": "pull"}).status_code == 403

    # 4) Python log filter redacts private LAN IPv4 addresses in log messages and args
    sync_crypto.install_log_ip_redaction()
    rec = logging.LogRecord("kw", logging.INFO, __file__, 1, "Peer %s connected at 192.168.31.88:8765", ("10.0.0.12",), None)
    assert sync_crypto._LOG_FILTER.filter(rec) is True
    formatted = rec.getMessage()
    assert "192.168.31.88" not in formatted
    assert "10.0.0.12" not in formatted










