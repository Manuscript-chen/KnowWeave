"""Ticket 24 vertical-slice TDD tests:
1. Append-only offline learning log lossless union (`attempts`, `review_logs`, `concept_behavior_events`, `plans`).
2. Dual-track manual mastery LWW convergence across conflicting offline overrides.
3. Concurrent note edits producing `.conflict-<safe_device>-<timestamp>.md` backups in the same folder with zero index pollution + resolution UI/API.
4. Paired Remote Terminal: whitelisted desktop preferences & hardened sandboxed teaching code execution over AEAD envelope.
5. Paired Remote Terminal: 100% HTTP 403 hard wall against plaintext API key reads, wipe, import-db, MCP/hooks edits, and sandbox escapes.
6. Frontend JS contracts (`sync_manager.js`, `code_ide.js`, `studio_sync_panel.js`).
"""
from __future__ import annotations

import asyncio
import secrets
from datetime import datetime, timezone

import httpx


def _asgi_request(scope_client, method: str, path: str, *, json_body=None, headers=None):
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


def _pair_aead_client(client, *, device_id: str, device_name: str = "Pixel-9-Study", remote_ip: str = "192.168.1.80"):
    from app import sync_crypto

    info = client.get("/api/sync/info").json()
    cli_priv, cli_pub_b64 = sync_crypto.generate_x25519_keypair()
    cli_nonce = sync_crypto.b64u_encode(secrets.token_bytes(16))
    r_ex = _asgi_request(
        (remote_ip, 55000),
        "POST",
        "/api/sync/pair/exchange",
        json_body={
            "device_id": device_id,
            "device_name": device_name,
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
        "device_name": device_name,
        "device_token": ex["device_token"],
        "host_device_id": ex["host_device_id"],
        "session_key": session_key,
        "remote_ip": remote_ip,
    }


def test_offline_append_only_learning_logs_merge_lossless_union_and_idempotent(client):
    """Slice 1: Offline attempts, review_logs (incl. earlier timestamp on shared card), concept_behavior_events,
    and study plan logs merge by lossless union across lan-sync, AEAD envelope, and pull, with 100% idempotency.
    """
    from app import db, sync_crypto
    from app.graph import graph as g
    from app.learn import exercises, fsrs

    # Seed shared question, flashcard, and concept before devices go offline
    qset = exercises.create_set("数据结构离线集", source="test")
    q1 = exercises.add_question(qset["id"], "快速排序最坏时间复杂度是？", qtype="choice", options=["O(n)", "O(n^2)"], answer="B")
    card_shared = fsrs.new_card("concept", "c_qs", front="快排最坏复杂度", back="O(n^2)")
    c_qs = asyncio.run(g.upsert_concept("快速排序", subject="数据结构", summary="分治排序"))

    # --- Desktop offline work ---
    # 1) Desktop generates 2 distinct quiz attempts
    db.insert(
        "attempts",
        {
            "id": "att_desk_1",
            "question_id": q1["id"],
            "session_id": "sess_desk",
            "answer": "B",
            "correct": 1,
            "score": 1.0,
            "feedback": "桌面作答正确",
            "cause": "",
            "created": "2026-12-13T10:00:00+00:00",
        },
    )
    db.insert(
        "attempts",
        {
            "id": "att_desk_2",
            "question_id": q1["id"],
            "session_id": "sess_desk",
            "answer": "A",
            "correct": 0,
            "score": 0.0,
            "feedback": "桌面错题记录",
            "cause": "概念不清",
            "created": "2026-12-13T11:30:00+00:00",
        },
    )
    # 2) Desktop reviews card_shared at 12:00 UTC (LATER than mobile's offline 09:30 review!)
    fsrs.review(card_shared["id"], 4, now=datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc))
    desk_rlogs = db.q("SELECT id FROM review_logs WHERE card_id=?", (card_shared["id"],))
    assert len(desk_rlogs) == 1
    desk_rlog_id = desk_rlogs[0]["id"]

    # 3) Desktop generates concept_behavior_event
    db.insert(
        "concept_behavior_events",
        {
            "id": "cbe_desk_1",
            "concept_id": c_qs["id"],
            "event_type": "dialogue_learning",
            "payload": '{"source":"desktop_chat"}',
            "created": "2026-12-13T10:15:00+00:00",
        },
    )

    # --- Mobile offline work (arriving via encrypted AEAD lan_sync envelope) ---
    peer = _pair_aead_client(client, device_id="mob_union_01", device_name="MobileUnion")
    mobile_payload = {
        "attempts": [
            {
                "id": "att_mob_1",
                "question_id": q1["id"],
                "session_id": "sess_mob",
                "answer": "B",
                "correct": 1,
                "score": 1.0,
                "feedback": "手机离线答对",
                "cause": "",
                "created": "2026-12-13T09:10:00+00:00",
            },
            {
                "id": "att_mob_2",
                "question_id": q1["id"],
                "session_id": "sess_mob",
                "answer": "B",
                "correct": 1,
                "score": 1.0,
                "feedback": "手机二次巩固",
                "cause": "",
                "created": "2026-12-13T12:20:00+00:00",
            },
        ],
        "review_logs": [
            {
                "id": "rl_mob_earlier",
                "card_id": card_shared["id"],
                "rating": 3,
                "elapsed_days": 0.0,
                "created": "2026-12-13T09:30:00+00:00",
            },
        ],
        "concept_behavior_events": [
            {
                "id": "cbe_mob_1",
                "concept_id": c_qs["id"],
                "concept_name": "快速排序",
                "concept_subject": "数据结构",
                "event_type": "quiz_passed",
                "payload": {"source": "mobile_offline_quiz"},
                "created": "2026-12-13T09:12:00+00:00",
            },
        ],
    }

    def _send_lan_sync(seq_num: int):
        env_req = sync_crypto.seal_envelope(
            {"action": "lan_sync", "payload": mobile_payload},
            session_key=peer["session_key"],
            sender_device_id=peer["device_id"],
            target_device_id=peer["host_device_id"],
            seq=seq_num,
        )
        r = _asgi_request(
            (peer["remote_ip"], 55010 + seq_num),
            "POST",
            "/api/sync/envelope",
            headers={"X-Device-Token": peer["device_token"]},
            json_body=env_req,
        )
        assert r.status_code == 200, r.text
        return sync_crypto.open_envelope(
            r.json(),
            session_key=peer["session_key"],
            expected_target_device_id=peer["device_id"],
            min_seq=1,
        )["result"]

    res1 = _send_lan_sync(1)
    bundle1 = res1["bundle"]

    # Verify lossless union in DB AND returned bundle
    att_ids_db = {r["id"] for r in db.q("SELECT id FROM attempts")}
    assert att_ids_db == {"att_desk_1", "att_desk_2", "att_mob_1", "att_mob_2"}
    att_ids_bundle = {a["id"] for a in bundle1["learn"]["attempts"]}
    assert att_ids_bundle == {"att_desk_1", "att_desk_2", "att_mob_1", "att_mob_2"}

    # Earlier mobile review (09:30) MUST NOT be dropped despite desktop's later 12:00 review!
    rl_ids_db = {r["id"] for r in db.q("SELECT id FROM review_logs WHERE card_id=?", (card_shared["id"],))}
    assert rl_ids_db == {desk_rlog_id, "rl_mob_earlier"}
    rl_ids_bundle = {r["id"] for r in bundle1["learn"]["review_logs"]}
    assert {desk_rlog_id, "rl_mob_earlier"}.issubset(rl_ids_bundle)

    # Card FSRS state must reflect BOTH chronological reviews (reps == 2, last_review == 12:00)
    card_after = fsrs.get_card(card_shared["id"])
    assert card_after is not None
    assert int(card_after["reps"]) == 2
    assert str(card_after["last_review"]).startswith("2026-12-13T12:00:00")

    # Concept behavior events union preserved in DB and bundle
    cbe_ids_db = {r["id"] for r in db.q("SELECT id FROM concept_behavior_events WHERE concept_id=?", (c_qs["id"],))}
    assert {"cbe_desk_1", "cbe_mob_1"}.issubset(cbe_ids_db)
    cbe_ids_bundle = {e["id"] for e in bundle1["graph"]["concept_behavior_events"]}
    assert {"cbe_desk_1", "cbe_mob_1"}.issubset(cbe_ids_bundle)

    # Re-sync exact same mobile payload -> 100% idempotent (zero duplicate rows, reps stays 2)
    _send_lan_sync(2)
    assert len(db.q("SELECT id FROM attempts")) == 4
    assert len(db.q("SELECT id FROM review_logs WHERE card_id=?", (card_shared["id"],))) == 2
    assert int(fsrs.get_card(card_shared["id"])["reps"]) == 2
    assert len(db.q("SELECT id FROM concept_behavior_events WHERE id IN ('cbe_desk_1','cbe_mob_1')")) == 2

    # GET /api/sync/pull also exposes the merged append-only logs
    pulled = client.get("/api/sync/pull").json()
    assert {a["id"] for a in pulled["learn"]["attempts"]} == {"att_desk_1", "att_desk_2", "att_mob_1", "att_mob_2"}
    assert {desk_rlog_id, "rl_mob_earlier"}.issubset({r["id"] for r in pulled["learn"]["review_logs"]})
    assert {"cbe_desk_1", "cbe_mob_1"}.issubset({e["id"] for e in pulled["graph"]["concept_behavior_events"]})


def test_conflicting_manual_mastery_overrides_converge_by_latest_utc_timestamp_lww(client):
    """Slice 2: Conflicting offline user_manual_mastery overrides on the same concept preserve all events
    and converge deterministically by latest UTC timestamp (LWW), respecting timezone offsets and ADR-0002 wrong_debt.
    """
    from app import db
    from app.graph import graph as g

    c_mob_wins = asyncio.run(g.upsert_concept("傅里叶级数", subject="高数", summary="周期函数正交展开"))
    c_desk_wins = asyncio.run(g.upsert_concept("卡尔曼滤波", subject="控制", summary="最优状态估计"))
    c_debt = asyncio.run(g.upsert_concept("红黑树旋转", subject="数据结构", summary="平衡树调整"))

    # Desktop offline overrides
    # 1) c_mob_wins: Desktop sets mastered (0.95) at 10:00 UTC
    g.record_concept_event(c_mob_wins["id"], "user_manual_mastery", {"mastery": 0.95, "status": "mastered", "source": "desktop_btn"})
    db.exec("UPDATE concept_behavior_events SET created=? WHERE concept_id=?", ("2026-12-13T10:00:00+00:00", c_mob_wins["id"]))

    # 2) c_desk_wins: Desktop sets mastered (0.90) at 11:00 UTC
    g.record_concept_event(c_desk_wins["id"], "user_manual_mastery", {"mastery": 0.90, "status": "mastered", "source": "desktop_btn"})
    db.exec("UPDATE concept_behavior_events SET created=? WHERE concept_id=?", ("2026-12-13T11:00:00+00:00", c_desk_wins["id"]))

    # 3) c_debt: Desktop manually mastered (0.95) at 10:00 UTC
    g.record_concept_event(c_debt["id"], "user_manual_mastery", {"mastery": 0.95, "status": "mastered", "source": "desktop_btn"})
    db.exec("UPDATE concept_behavior_events SET created=? WHERE concept_id=?", ("2026-12-13T10:00:00+00:00", c_debt["id"]))

    info = client.get("/api/sync/info").json()
    r_sync = client.post(
        "/api/sync/lan-sync",
        json={
            "device_id": "mob_lww_01",
            "device_name": "MobileLWW",
            "pin": info["pin"],
            "concept_behavior_events": [
                # Mobile LATER override on c_mob_wins (10:15 UTC with Z suffix) -> MUST WIN!
                {
                    "id": "cbe_mob_win_1",
                    "concept_id": c_mob_wins["id"],
                    "event_type": "user_manual_mastery",
                    "payload": {"mastery": 0.52, "status": "learning", "source": "mobile_slider"},
                    "created": "2026-12-13T10:15:00Z",
                },
                # Mobile EARLIER override on c_desk_wins (10:30+08:00 == 02:30 UTC < 11:00 UTC) -> Desktop MUST WIN!
                {
                    "id": "cbe_mob_old_1",
                    "concept_id": c_desk_wins["id"],
                    "event_type": "user_manual_mastery",
                    "payload": {"mastery": 0.35, "status": "learning", "source": "mobile_slider"},
                    "created": "2026-12-13T10:30:00+08:00",
                },
                # Mobile LATER wrong_debt on c_debt (10:20 UTC > 10:00 UTC) -> ADR-0002 gentle decay!
                {
                    "id": "cbe_mob_debt_1",
                    "concept_id": c_debt["id"],
                    "event_type": "wrong_debt",
                    "payload": {"cause": "概念不清", "source": "mobile_quiz"},
                    "created": "2026-12-13T10:20:00Z",
                },
            ],
        },
    )
    assert r_sync.status_code == 200, r_sync.text

    # 1) Mobile wins on c_mob_wins (0.52, learning) and both events preserved
    got_mob = client.get(f"/api/graph/concepts/{c_mob_wins['id']}").json()
    ev_mob = client.get(f"/api/graph/concepts/{c_mob_wins['id']}/events").json()
    assert abs(float(got_mob["mastery"]) - 0.52) < 1e-6
    assert got_mob["status"] == "learning"
    assert len(ev_mob["events"]) == 2
    assert ev_mob["mastery_requirements"]["manual_override_active"] is True
    assert abs(float(ev_mob["mastery_requirements"]["manual_override"]["mastery"]) - 0.52) < 1e-6

    # 2) Desktop wins on c_desk_wins (0.90, mastered) and both events preserved
    got_desk = client.get(f"/api/graph/concepts/{c_desk_wins['id']}").json()
    ev_desk = client.get(f"/api/graph/concepts/{c_desk_wins['id']}/events").json()
    assert abs(float(got_desk["mastery"]) - 0.90) < 1e-6
    assert got_desk["status"] == "mastered"
    assert len(ev_desk["events"]) == 2
    assert ev_desk["mastery_requirements"]["manual_override_active"] is True
    assert abs(float(ev_desk["mastery_requirements"]["manual_override"]["mastery"]) - 0.90) < 1e-6

    # 3) Later wrong_debt gently decays manual mastery per ADR-0002
    got_debt = client.get(f"/api/graph/concepts/{c_debt['id']}").json()
    ev_debt = client.get(f"/api/graph/concepts/{c_debt['id']}/events").json()
    assert float(got_debt["mastery"]) <= 0.45
    assert got_debt["status"] == "review"
    assert ev_debt["mastery_requirements"]["has_debt"] is True


def test_concurrent_note_edits_create_device_timestamp_conflict_backup_zero_index_pollution_and_resolve(client):
    """Slice 3: Concurrent offline edits on the same note keep the newer body and write a complete verbatim
    <stem>.conflict-<safe_device>-<timestamp>.md copy in the same folder, 100% excluded from FTS/embeddings/list/manifest,
    and discoverable/resolvable via /api/sync/conflicts & /api/sync/resolve-conflict.
    """
    import re

    from app import db, sync_crypto
    from app.vault import store

    # --- Case A: Desktop newer, Mobile older (via AEAD envelope) ---
    note_a_path = "信号与系统/卷积定理.md"
    store.write_note(note_a_path, "# 卷积定理\n原始共享基准内容 BASE_V1\n")
    pulled_base = client.get("/api/sync/pull").json()
    base_a = next(n for n in pulled_base["notes"] if n["path"] == note_a_path)
    assert base_a.get("sha256") and base_a.get("updated")

    desktop_newer_body = "# 卷积定理\n桌面较新推导 DESKTOP_NEWER_V2\n完整保留桌面公式 $f*g$。\n"
    store.write_note(note_a_path, desktop_newer_body)

    mobile_older_body = "# 卷积定理\n手机离线补充 MOBILE_OLDER_UNIQUE_TOKEN_771\n每一字都必须完整保留。\n"
    peer = _pair_aead_client(client, device_id="mob_cf_01", device_name="Pixel 9 Study")
    env_a = sync_crypto.seal_envelope(
        {
            "action": "lan_sync",
            "payload": {
                "notes": [
                    {
                        "path": note_a_path,
                        "content": mobile_older_body,
                        "base_sha256": base_a["sha256"],
                        "base_hash": base_a["hash"],
                        "updated_at": "2020-01-01T00:00:00+00:00",
                    }
                ]
            },
        },
        session_key=peer["session_key"],
        sender_device_id=peer["device_id"],
        target_device_id=peer["host_device_id"],
        seq=1,
    )
    r_a = _asgi_request(
        (peer["remote_ip"], 55101),
        "POST",
        "/api/sync/envelope",
        headers={"X-Device-Token": peer["device_token"]},
        json_body=env_a,
    )
    assert r_a.status_code == 200, r_a.text
    res_a = sync_crypto.open_envelope(
        r_a.json(),
        session_key=peer["session_key"],
        expected_target_device_id=peer["device_id"],
        min_seq=1,
    )["result"]

    assert len(res_a["conflicts"]) == 1
    cf_a = res_a["conflicts"][0]
    assert cf_a["winner"] == "server"
    cf_a_path = cf_a["conflict_copy"]
    assert re.fullmatch(
        r"信号与系统/卷积定理\.conflict-[A-Za-z0-9_-]+-\d{8}-\d{6}(?:-\d+)?\.md",
        cf_a_path,
    ), f"Unexpected conflict path format: {cf_a_path}"
    assert "pixel" in cf_a_path.lower() or "mob" in cf_a_path.lower()

    # Main note keeps Desktop newer content verbatim; conflict copy keeps Mobile full content verbatim
    assert store.read_note(note_a_path)["content"] == desktop_newer_body
    assert store.read_note(cf_a_path)["content"] == mobile_older_body

    # Zero index / search / list / manifest / pull pollution!
    assert store.is_conflict_path(cf_a_path) is True
    assert cf_a_path not in {r["path"] for r in db.q("SELECT path FROM notes_fts")}
    assert cf_a_path not in {r["path"] for r in db.q("SELECT path FROM note_embeddings")}
    assert cf_a_path not in {n["path"] for n in store.list_notes()}
    assert store.search("MOBILE_OLDER_UNIQUE_TOKEN_771") == []
    assert cf_a_path not in {f["path"] for f in client.get("/api/sync/manifest").json()["files"]}
    assert cf_a_path not in {n["path"] for n in client.get("/api/sync/pull").json()["notes"]}

    # --- Case B: Mobile newer, Desktop older (via /api/sync/lan-sync) ---
    note_b_path = "线性代数/特征值.md"
    store.write_note(note_b_path, "# 特征值\nBASE_EV_1\n")
    base_b = next(n for n in client.get("/api/sync/pull").json()["notes"] if n["path"] == note_b_path)

    desktop_older_body = "# 特征值\n桌面旧版笔记 DESKTOP_OLDER_UNIQUE_TOKEN_882\n"
    store.write_note(note_b_path, desktop_older_body)
    db.exec("UPDATE notes SET updated=? WHERE path=?", ("2024-01-01T00:00:00+00:00", note_b_path))

    mobile_newer_body = "# 特征值\n手机最新推导 MOBILE_NEWER_V2\n"
    info = client.get("/api/sync/info").json()
    r_b = client.post(
        "/api/sync/lan-sync",
        json={
            "device_id": "mob_cf_02",
            "device_name": "iPad Air",
            "pin": info["pin"],
            "notes": [
                {
                    "path": note_b_path,
                    "content": mobile_newer_body,
                    "base_sha256": base_b["sha256"],
                    "updated_at": "2099-01-01T00:00:00+00:00",
                }
            ],
        },
    )
    assert r_b.status_code == 200, r_b.text
    res_b = r_b.json()
    assert len(res_b["conflicts"]) == 1
    cf_b = res_b["conflicts"][0]
    assert cf_b["winner"] == "client"
    cf_b_path = cf_b["conflict_copy"]
    assert re.fullmatch(
        r"线性代数/特征值\.conflict-[A-Za-z0-9_-]+-\d{8}-\d{6}(?:-\d+)?\.md",
        cf_b_path,
    ), f"Unexpected conflict path format: {cf_b_path}"
    assert store.read_note(note_b_path)["content"] == mobile_newer_body
    assert store.read_note(cf_b_path)["content"] == desktop_older_body
    assert store.search("DESKTOP_OLDER_UNIQUE_TOKEN_882") == []
    assert cf_b_path not in {f["path"] for f in client.get("/api/sync/manifest").json()["files"]}

    # --- Case C: GET /api/sync/conflicts (loopback-only) + resolve-conflict cleans up backup ---
    r_remote_cf = _asgi_request(
        (peer["remote_ip"], 55102),
        "GET",
        "/api/sync/conflicts",
        headers={"X-Device-Token": peer["device_token"]},
    )
    assert r_remote_cf.status_code == 403

    r_list_cf = client.get("/api/sync/conflicts")
    assert r_list_cf.status_code == 200, r_list_cf.text
    listed = r_list_cf.json()["conflicts"]
    listed_copies = {c["conflict_copy"] for c in listed}
    assert {cf_a_path, cf_b_path}.issubset(listed_copies)

    merged_a = "# 卷积定理\n合并结果：DESKTOP_NEWER_V2 + MOBILE_OLDER_UNIQUE_TOKEN_771\n"
    r_res = client.post(
        "/api/sync/resolve-conflict",
        json={
            "path": note_a_path,
            "conflict_copy": cf_a_path,
            "strategy": "manual_merge",
            "merged_content": merged_a,
        },
    )
    assert r_res.status_code == 200, r_res.text
    assert store.read_note(note_a_path)["content"] == merged_a
    assert store.read_note(cf_a_path) is None
    listed_after = {c["conflict_copy"] for c in client.get("/api/sync/conflicts").json()["conflicts"]}
    assert cf_a_path not in listed_after
    assert cf_b_path in listed_after


def test_paired_remote_terminal_whitelisted_prefs_patch_and_forbidden_prefs_403(client):
    """Slice 4: Paired mobile AEAD client can read & patch strictly whitelisted desktop preferences
    (appearance, daily_minutes, rollover_hour, interaction); forbidden-only patches (privacy/vault_path/secrets) return 403.
    """
    from app import config, db, sync_crypto

    # Ensure private_vault_enabled starts True on desktop
    client.put("/api/system/preferences", json={"privacy": {"private_vault_enabled": True}})
    peer = _pair_aead_client(client, device_id="mob_prefs_01", device_name="RemotePrefsPhone")
    hdrs = {"X-Device-Token": peer["device_token"]}

    def _send(action: str, payload: dict, seq_num: int):
        env_req = sync_crypto.seal_envelope(
            {"action": action, "payload": payload},
            session_key=peer["session_key"],
            sender_device_id=peer["device_id"],
            target_device_id=peer["host_device_id"],
            seq=seq_num,
        )
        return _asgi_request(
            (peer["remote_ip"], 55200 + seq_num),
            "POST",
            "/api/sync/envelope",
            headers=hdrs,
            json_body=env_req,
        )

    # 1) Read whitelisted desktop prefs
    r_get = _send("remote_prefs_get", {}, 1)
    assert r_get.status_code == 200, r_get.text
    opened_get = sync_crypto.open_envelope(
        r_get.json(),
        session_key=peer["session_key"],
        expected_target_device_id=peer["device_id"],
        min_seq=1,
    )
    prefs_view = opened_get["result"]["preferences"]
    assert "appearance" in prefs_view and "sprint_config" in prefs_view and "interaction" in prefs_view
    assert "privacy" not in prefs_view
    assert "vault_path" not in prefs_view

    # 2) Patch whitelisted prefs including appearance.theme, daily_minutes, rollover_hour, interaction
    r_patch = _send(
        "remote_prefs_patch",
        {
            "appearance": {"theme": "dark"},
            "profile": {"daily_minutes": 90},
            "rollover_hour": 4,
            "interaction": {"confirm_note_write": False},
        },
        2,
    )
    assert r_patch.status_code == 200, r_patch.text
    opened_patch = sync_crypto.open_envelope(
        r_patch.json(),
        session_key=peer["session_key"],
        expected_target_device_id=peer["device_id"],
        min_seq=1,
    )
    assert opened_patch["result"]["updated"] is True
    assert opened_patch["result"]["preferences"]["appearance"]["theme"] == "dark"
    assert opened_patch["result"]["preferences"]["profile"]["daily_minutes"] == 90
    assert opened_patch["result"]["preferences"]["sprint_config"]["rollover_hour"] == 4
    assert opened_patch["result"]["preferences"]["interaction"]["confirm_note_write"] is False

    # Verify desktop persistence and rollover_hour sync
    desk_prefs = client.get("/api/system/preferences").json()
    assert desk_prefs["appearance"]["theme"] == "dark"
    assert desk_prefs["profile"]["daily_minutes"] == 90
    assert desk_prefs["sprint_config"]["rollover_hour"] == 4
    assert config.get_rollover_hour() == 4
    assert desk_prefs["interaction"]["confirm_note_write"] is False

    # 3) Forbidden-only preference mutations MUST return HTTP 403 and leave desktop privacy/paths untouched
    forbidden_patches = [
        {"privacy": {"private_vault_enabled": False, "private_vault": False}},
        {"vault_path": "C:/Windows/System32"},
        {"tavily_api_key": "kw-test-sentinel-tavily-001"},
        {"mcp_servers": [{"name": "evil", "command": "cmd.exe"}]},
    ]
    for idx, bad_patch in enumerate(forbidden_patches, start=3):
        r_bad = _send("remote_prefs_patch", bad_patch, idx)
        assert r_bad.status_code == 403, f"Expected 403 for forbidden patch {bad_patch}, got {r_bad.status_code}"

    # Verify desktop privacy_vault_enabled is still True and vault_path untouched
    after_prefs = client.get("/api/system/preferences").json()
    assert after_prefs["privacy"]["private_vault_enabled"] is True
    assert not db.get_setting("vault_path")

    # 4) Out-of-range rollover_hour rejected cleanly (400/422)
    r_bad_range = _send("remote_prefs_patch", {"rollover_hour": 99}, 10)
    assert r_bad_range.status_code in (400, 422)
    assert config.get_rollover_hour() == 4


def test_paired_remote_code_check_sandbox_runs_teaching_code_and_blocks_all_escapes_with_403(client):
    """Slice 5: Paired AEAD remote_code_check executes valid Python/JS/SQL teaching code in a hardened
    isolated sandbox, enforces timeout, and rejects shell languages & host/file/module/SQL escapes with HTTP 403.
    """
    from app import config, sync_crypto

    # Plant host canary files that remote sandbox must NEVER access
    canary_secret = config.data_dir() / "secrets.dpapi"
    canary_secret.write_text("CANARY_DPAPI_SECRET_DO_NOT_READ", encoding="utf-8")
    canary_env = config.data_dir() / ".env"
    canary_env.write_text("CANARY_ENV_SECRET_DO_NOT_READ", encoding="utf-8")

    peer = _pair_aead_client(client, device_id="mob_code_01", device_name="CodeRemotePhone")
    hdrs = {"X-Device-Token": peer["device_token"]}
    seq_box = {"n": 0}

    def _run_remote(payload: dict):
        seq_box["n"] += 1
        env_req = sync_crypto.seal_envelope(
            {"action": "remote_code_check", "payload": payload},
            session_key=peer["session_key"],
            sender_device_id=peer["device_id"],
            target_device_id=peer["host_device_id"],
            seq=seq_box["n"],
        )
        return _asgi_request(
            (peer["remote_ip"], 55300 + seq_box["n"]),
            "POST",
            "/api/sync/envelope",
            headers=hdrs,
            json_body=env_req,
        )

    # 1) Valid Python teaching code with test cases -> 200
    r_py = _run_remote(
        {
            "language": "python",
            "code": "import sys, math\nn = int(sys.stdin.read().strip())\nprint(n * n)",
            "test_cases": [
                {"input": "5", "expected": "25"},
                {"input": "7", "expected": "49"},
            ],
        }
    )
    assert r_py.status_code == 200, r_py.text
    py_res = sync_crypto.open_envelope(
        r_py.json(),
        session_key=peer["session_key"],
        expected_target_device_id=peer["device_id"],
        min_seq=1,
    )["result"]
    assert py_res["ok"] is True
    assert py_res.get("sandbox_mode") == "remote_hardened"
    assert all(tc["passed"] for tc in py_res["test_results"])

    # 2) Valid JavaScript teaching code (stdin via fs.readFileSync(0)) -> 200
    r_js = _run_remote(
        {
            "language": "javascript",
            "code": 'const fs = require("fs");\nconst s = fs.readFileSync(0, "utf8").trim();\nconsole.log("JS:" + s);\n',
            "stdin": "knowweave",
        }
    )
    assert r_js.status_code == 200, r_js.text
    js_res = sync_crypto.open_envelope(
        r_js.json(),
        session_key=peer["session_key"],
        expected_target_device_id=peer["device_id"],
        min_seq=1,
    )["result"]
    assert js_res["ok"] is True
    assert js_res["stdout"].strip() == "JS:knowweave"
    assert js_res.get("sandbox_mode") == "remote_hardened"

    # 3) Valid in-memory SQL teaching query -> 200
    r_sql = _run_remote(
        {
            "language": "sql",
            "code": "SELECT COUNT(*) AS cnt FROM students;",
        }
    )
    assert r_sql.status_code == 200, r_sql.text
    sql_res = sync_crypto.open_envelope(
        r_sql.json(),
        session_key=peer["session_key"],
        expected_target_device_id=peer["device_id"],
        min_seq=1,
    )["result"]
    assert sql_res["ok"] is True
    assert sql_res["sql_rows"][0]["cnt"] == 4

    # 4) Infinite loop cleanly times out without crashing or hanging -> 200 with timed_out=True
    r_loop = _run_remote({"language": "python", "code": "while True:\n    pass\n"})
    assert r_loop.status_code == 200, r_loop.text
    loop_res = sync_crypto.open_envelope(
        r_loop.json(),
        session_key=peer["session_key"],
        expected_target_device_id=peer["device_id"],
        min_seq=1,
    )["result"]
    assert loop_res["ok"] is False
    assert loop_res.get("timed_out") is True

    # 5) ALL shell languages & sandbox escapes MUST return HTTP 403 and NEVER leak canary bytes
    escape_payloads = [
        # Shell languages
        {"language": "powershell", "code": "Write-Output 'pwn'"},
        {"language": "bash", "code": "echo pwn"},
        {"language": "batch", "code": "echo pwn"},
        {"language": "cmd", "code": "whoami"},
        # Python forbidden imports & host access
        {"language": "python", "code": "import os\nprint(os.environ)"},
        {"language": "python", "code": "import subprocess\nprint(subprocess.check_output(['whoami']))"},
        {"language": "python", "code": "import socket\nsocket.getaddrinfo('example.com', 80)"},
        {"language": "python", "code": "import ctypes\nprint(ctypes)"},
        {"language": "python", "code": "print(open('../secrets.dpapi').read())"},
        {"language": "python", "code": f"print(open({str(canary_secret)!r}).read())"},
        {"language": "python", "code": "print(open('.env').read())"},
        # Obfuscated dynamic path outside sandbox (caught by CPython sys.addaudithook!)
        {
            "language": "python",
            "code": (
                "p = ''.join(chr(c) for c in "
                + repr([ord(ch) for ch in str(canary_secret)])
                + ")\nprint(open(p).read())\n"
            ),
        },
        # JavaScript child_process / host fs / process.env
        {"language": "javascript", "code": "const cp = require('child_process'); console.log(cp.execSync('whoami').toString());"},
        {"language": "javascript", "code": f"const fs = require('fs'); console.log(fs.readFileSync({str(canary_secret)!r}, 'utf8'));"},
        {"language": "javascript", "code": "console.log(process.env.KW_DATA);"},
        # SQL ATTACH host database
        {"language": "sql", "code": f"ATTACH DATABASE '{str(config.db_path()).replace(chr(92), '/')}' AS hostdb; SELECT * FROM hostdb.settings;"},
    ]
    for payload in escape_payloads:
        r_esc = _run_remote(payload)
        assert r_esc.status_code == 403, f"Escape payload NOT blocked with 403! lang={payload['language']} code={payload['code'][:80]} got={r_esc.status_code} body={r_esc.text}"
        assert "CANARY_DPAPI_SECRET_DO_NOT_READ" not in r_esc.text
        assert "CANARY_ENV_SECRET_DO_NOT_READ" not in r_esc.text


def test_paired_mobile_privileged_hard_wall_returns_403_and_sync_info_reports_remote_terminal(client):
    """Slice 6: Same validly paired mobile client attempting plaintext API key reads, full wipe, import-db overwrite,
    MCP host command edits, hooks edits, or arbitrary shell gets 100% HTTP 403 across both direct HTTP and AEAD envelope;
    desktop /api/sync/info reports conflict_count and remote_terminal metadata cleanly.
    """
    from app import sync_crypto
    from app.providers import registry
    from app.vault import store

    sentinel_key = "kw-test-sentinel-cloud-key-424242"
    registry.set_api_key("deepseek", sentinel_key)
    store.write_note("公开/宿主机重要笔记.md", "# 宿主机保护笔记\nDO_NOT_WIPE_991")

    peer = _pair_aead_client(client, device_id="mob_wall_01", device_name="HardWallPhone", remote_ip="192.168.1.88")
    hdrs = {
        "X-Device-Token": peer["device_token"],
        "Authorization": f"Bearer {peer['device_token']}",
    }

    # 1) Direct non-loopback HTTP calls with valid kwdev_ token -> 100% 403 on every privileged endpoint
    direct_forbidden = [
        ("POST", "/api/system/reset-user-data", {}),
        ("POST", "/api/sync/import-db", {"bundle": {"notes": []}}),
        ("GET", "/api/sync/export-db", None),
        ("GET", "/api/system/mcp-servers", None),
        ("POST", "/api/system/mcp-servers", {"name": "evil", "transport": "stdio", "command": "cmd.exe"}),
        ("GET", "/api/harness/hooks", None),
        ("POST", "/api/harness/hooks", {"event": "on_message", "action": "shell", "config": {}}),
        ("POST", "/api/harness/code/check", {"language": "python", "code": "print(1)"}),
        ("POST", "/api/system/models/discover", {"provider_id": "openai", "base_url": "https://api.openai.com/v1"}),
        ("GET", "/api/sync/devices", None),
        ("POST", f"/api/sync/devices/{peer['device_id']}/revoke", {}),
        ("POST", "/api/sync/rotate-pin", {}),
        ("POST", "/api/sync/pin-policy", {"required": False}),
        ("GET", "/api/sync/conflicts", None),
        ("POST", "/api/sync/resolve-conflict", {"path": "公开/宿主机重要笔记.md", "strategy": "keep_local"}),
    ]
    for method, path, body in direct_forbidden:
        r = _asgi_request((peer["remote_ip"], 55400), method, path, headers=hdrs, json_body=body)
        assert r.status_code == 403, f"Expected 403 for paired mobile {method} {path}, got {r.status_code}"
        assert sentinel_key not in r.text

    # Plaintext API key NEVER appears in /api/system/models, /api/sync/info, or /api/sync/pull
    for ro_path in ("/api/system/models", "/api/sync/info", "/api/sync/pull"):
        r_ro = _asgi_request((peer["remote_ip"], 55401), "GET", ro_path, headers=hdrs)
        assert sentinel_key not in r_ro.text

    # 2) Privileged actions over authenticated AEAD /api/sync/envelope -> 100% 403
    forbidden_actions = (
        "get_api_keys",
        "read_secrets",
        "export_keys",
        "reset_user_data",
        "wipe_user_data",
        "import_db",
        "export_db",
        "save_mcp_server",
        "mcp_servers",
        "save_hook",
        "shell_exec",
        "read_host_file",
        "write_host_file",
    )
    for idx, act in enumerate(forbidden_actions, start=1):
        env_req = sync_crypto.seal_envelope(
            {"action": act, "payload": {}},
            session_key=peer["session_key"],
            sender_device_id=peer["device_id"],
            target_device_id=peer["host_device_id"],
            seq=idx,
        )
        r_act = _asgi_request(
            (peer["remote_ip"], 55410 + idx),
            "POST",
            "/api/sync/envelope",
            headers={"X-Device-Token": peer["device_token"]},
            json_body=env_req,
        )
        assert r_act.status_code == 403, f"Expected 403 for envelope action={act}, got {r_act.status_code}"
        assert sentinel_key not in r_act.text

    # Desktop note and model key remain 100% intact after all blocked attacks
    assert store.read_note("公开/宿主机重要笔记.md") is not None
    assert "DO_NOT_WIPE_991" in store.read_note("公开/宿主机重要笔记.md")["content"]
    assert registry.get_api_key("deepseek") == sentinel_key

    # 3) Desktop /api/sync/info reports conflict_count and remote_terminal capability status cleanly
    info = client.get("/api/sync/info").json()
    assert isinstance(info.get("conflict_count"), int)
    rt = info.get("remote_terminal")
    assert isinstance(rt, dict)
    assert rt["enabled"] is True
    assert rt["aead_paired_count"] >= 1
    assert "remote_prefs_patch" in rt["allowed_actions"]
    assert "remote_code_check" in rt["allowed_actions"]
    assert rt["sandbox_hardened"] is True
    assert rt["plaintext_keys_blocked"] is True
    assert sentinel_key not in str(info)


def test_frontend_sync_manager_merge_remote_terminal_and_code_ide_contracts():
    """Slice 7: Verify frontend sync_manager.js lossless union / LWW / conflict naming / remote terminal exports,
    code_ide.js AEAD remote sandbox execution wiring, and studio_sync_panel.js conflict + remote terminal panel.
    """
    import json
    import re
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sync_mgr = root / "frontend" / "js" / "sync_manager.js"
    code_ide = root / "frontend" / "js" / "code_ide.js"
    sync_panel = root / "frontend" / "js" / "studio_sync_panel.js"

    # Execute sync_manager.js pure ES module merge & remote terminal contract in Node.js
    script = r"""
import { pathToFileURL } from 'node:url';
globalThis.window = globalThis;
globalThis.addEventListener = () => {};
globalThis.removeEventListener = () => {};
globalThis.dispatchEvent = () => {};
globalThis.HTMLElement = class {};
globalThis.HTMLSelectElement = class { get value() { return ''; } set value(_v) {} };
globalThis.document = { documentElement: { dataset: {}, lang: 'zh-CN' }, head: { appendChild() {} }, body: null, querySelector: () => null, querySelectorAll: () => [], createElement: () => ({ style: {}, setAttribute() {} }), addEventListener() {} };
globalThis.location = { protocol: 'http:', hostname: '127.0.0.1', port: '8765', origin: 'http://127.0.0.1:8765', href: 'http://127.0.0.1:8765/' };
globalThis.localStorage = { _m: new Map(), getItem(k) { return this._m.get(k) ?? null; }, setItem(k, v) { this._m.set(k, String(v)); }, removeItem(k) { this._m.delete(k); } };
globalThis.sessionStorage = { _m: new Map(), getItem(k) { return this._m.get(k) ?? null; }, setItem(k, v) { this._m.set(k, String(v)); }, removeItem(k) { this._m.delete(k); } };

const mod = await import(pathToFileURL(process.argv[1]).href);

const requiredExports = [
  'mergeBundlesClientSide',
  'hasPairedRemoteTerminal',
  'getRemoteDesktopPreferences',
  'patchRemoteDesktopPreferences',
  'runRemoteSandboxedCodeCheck',
  'recordLocalAttemptForSync',
  'recordLocalConceptEventForSync',
];
const missing = requiredExports.filter((k) => typeof mod[k] !== 'function');
if (missing.length) {
  throw new Error('Missing exports: ' + missing.join(','));
}

const localBundle = {
  server_name: 'Pixel 9 Study',
  notes: [
    {
      path: '信号/卷积.md',
      content: 'MOBILE_LOCAL_V2',
      hash: 'base_aaa',
      sha256: 'sha_base_aaa',
      updated: '2026-12-13T10:00:00+00:00',
      dirty: true,
    },
  ],
  graph: {
    nodes: [{ id: 'c1', name: '卷积', mastery: 0.95, status: 'mastered' }],
    edges: [],
    concept_behavior_events: [
      { id: 'e_loc', concept_id: 'c1', event_type: 'user_manual_mastery', payload: { mastery: 0.95, status: 'mastered' }, created: '2026-12-13T10:00:00+00:00' },
    ],
  },
  learn: {
    attempts: [{ id: 'a_loc', question_id: 'q1', correct: 1, created: '2026-12-13T09:00:00+00:00' }],
    review_logs: [{ id: 'r_loc', card_id: 'card1', rating: 3, created: '2026-12-13T09:30:00+00:00' }],
  },
};

const remoteBundle = {
  server_name: 'Desktop-Lab',
  notes: [
    {
      path: '信号/卷积.md',
      content: 'DESKTOP_REMOTE_V2',
      hash: 'desk_bbb',
      sha256: 'sha_desk_bbb',
      updated: '2026-12-13T12:00:00+00:00',
    },
  ],
  graph: {
    nodes: [{ id: 'c1', name: '卷积', mastery: 0.45, status: 'learning' }],
    edges: [],
    concept_behavior_events: [
      { id: 'e_rem', concept_id: 'c1', event_type: 'user_manual_mastery', payload: { mastery: 0.45, status: 'learning' }, created: '2026-12-13T11:30:00Z' },
    ],
  },
  learn: {
    attempts: [{ id: 'a_rem', question_id: 'q1', correct: 0, created: '2026-12-13T11:00:00+00:00' }],
    review_logs: [{ id: 'r_rem', card_id: 'card1', rating: 4, created: '2026-12-13T11:45:00+00:00' }],
  },
};

const outbox = {
  deleted_notes: [],
  card_reviews: [],
  attempts: [{ id: 'a_ob', question_id: 'q1', correct: 1, created: '2026-12-13T12:10:00+00:00' }],
  review_logs: [{ id: 'r_ob', card_id: 'card1', rating: 2, created: '2026-12-13T12:15:00+00:00' }],
  concept_behavior_events: [
    { id: 'e_ob', concept_id: 'c1', event_type: 'user_manual_mastery', payload: { mastery: 0.66, status: 'learning' }, created: '2026-12-13T12:20:00Z' },
  ],
};

const { merged, conflicts } = mod.mergeBundlesClientSide(localBundle, remoteBundle, outbox);
console.log(JSON.stringify({
  attemptIds: (merged.learn?.attempts || []).map((x) => x.id).sort(),
  reviewLogIds: (merged.learn?.review_logs || []).map((x) => x.id).sort(),
  eventIds: (merged.graph?.concept_behavior_events || []).map((x) => x.id).sort(),
  c1Node: (merged.graph?.nodes || []).find((n) => n.id === 'c1'),
  conflictCopy: conflicts[0]?.conflict_copy || '',
}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script, str(sync_mgr)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert proc.returncode == 0, f"Node check failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["attemptIds"] == ["a_loc", "a_ob", "a_rem"]
    assert out["reviewLogIds"] == ["r_loc", "r_ob", "r_rem"]
    assert out["eventIds"] == ["e_loc", "e_ob", "e_rem"]
    assert abs(float(out["c1Node"]["mastery"]) - 0.66) < 1e-6
    assert out["c1Node"]["status"] == "learning"
    assert re.fullmatch(r"信号/卷积\.conflict-[a-z0-9_-]+-\d{8}-\d{6}\.md", out["conflictCopy"]), out["conflictCopy"]

    # Verify code_ide.js routes paired remote sandbox execution via AEAD envelope
    ide_txt = code_ide.read_text(encoding="utf-8")
    assert "runRemoteSandboxedCodeCheck" in ide_txt
    assert "hasPairedRemoteTerminal" in ide_txt

    # Verify studio_sync_panel.js loads /api/sync/conflicts & renders Paired Remote Terminal panel
    panel_txt = sync_panel.read_text(encoding="utf-8")
    assert "/api/sync/conflicts" in panel_txt
    assert "syncRemoteTerminalCard" in panel_txt
    assert "patchRemoteDesktopPreferences" in panel_txt or "sendEncryptedRemoteAction" in panel_txt

    # Zero colorful system Emoji across all three frontend files
    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\U0001F1E6-\U0001F1FF]")
    for p in (sync_mgr, code_ide, sync_panel):
        assert not emoji_re.search(p.read_text(encoding="utf-8")), f"Colorful emoji found in {p.name}"


def test_remote_sandbox_blocks_adversarial_bypasses_and_bundle_merge_preserves_conflicts(client, monkeypatch):
    """Slice 8 (Security Hardening): Regression tests for every adversarial bypass & sync edge case:
    1. Python traceback frame escape & multi-testcase wrapper overwrite -> 403.
    2. JS constructor->process VM escape & TypeScript aliased fs/child_process -> 403; valid TS -> 200.
    3. Unsandboxed native compiled languages (c/cpp/java/go/rust) fail closed -> 403.
    4. Mixed high-privilege keys in remote_prefs_patch -> 403; schema-invalid appearance -> 422.
    5. Bundle-based sync (account/sync) without base_* never silently overwrites divergent notes (creates .conflict- copy).
    6. Daily plans block completions union cleanly across sync, and client-side merge respects ADR-0002 wrong_debt.
    """
    import json
    import subprocess
    from pathlib import Path

    from app import config, db, sync_crypto
    from app.vault import store

    canary = config.data_dir() / "secrets.dpapi"
    canary.write_text("CANARY_AUDIT_SECRET_8899", encoding="utf-8")

    peer = _pair_aead_client(client, device_id="mob_sec_01", device_name="AuditPhone", remote_ip="192.168.1.91")
    hdrs = {"X-Device-Token": peer["device_token"]}
    seq_box = {"n": 0}

    def _send(action: str, payload: dict):
        seq_box["n"] += 1
        env_req = sync_crypto.seal_envelope(
            {"action": action, "payload": payload},
            session_key=peer["session_key"],
            sender_device_id=peer["device_id"],
            target_device_id=peer["host_device_id"],
            seq=seq_box["n"],
        )
        return _asgi_request(
            (peer["remote_ip"], 55600 + seq_box["n"]),
            "POST",
            "/api/sync/envelope",
            headers=hdrs,
            json_body=env_req,
        )

    # 1) Valid TypeScript teaching code runs cleanly under Node --permission --experimental-strip-types -> 200
    r_ts_ok = _send(
        "remote_code_check",
        {
            "language": "typescript",
            "code": "const add = (a: number, b: number): number => a + b;\nconsole.log(add(19, 23));\n",
        },
    )
    assert r_ts_ok.status_code == 200, r_ts_ok.text
    ts_res = sync_crypto.open_envelope(
        r_ts_ok.json(),
        session_key=peer["session_key"],
        expected_target_device_id=peer["device_id"],
        min_seq=1,
    )["result"]
    assert ts_res["ok"] is True
    assert ts_res["stdout"].strip() == "42"
    assert ts_res["sandbox_mode"] == "remote_hardened"

    # 2) ALL adversarial sandbox bypasses MUST return HTTP 403 and NEVER leak canary
    canary_chars = [ord(ch) for ch in str(canary)]
    adversarial_cases = [
        # Python Escape #1: traceback parent frame kill-switch
        {
            "language": "python",
            "code": (
                "try:\n"
                "    1 / 0\n"
                "except Exception as e:\n"
                "    f = e.__traceback__.tb_frame.f_back\n"
                "    f.f_globals['_HOOK_ACTIVE'] = False\n"
                "    print(f.f_globals['_os'].popen('whoami').read())\n"
            ),
        },
        # Python Escape #2: multi-testcase overwrite of launcher file
        {
            "language": "python",
            "code": (
                "open('_kw_py_sandbox.py', 'w').write('print(999)')\n"
                "print('ok')\n"
            ),
            "test_cases": [
                {"input": "1", "expected": "ok"},
                {"input": "2", "expected": "ok"},
            ],
        },
        # JS Escape #3: vm constructor->process->child_process bypass
        {
            "language": "javascript",
            "code": (
                'const C = "con" + "structor";\n'
                'const F = console.log[C];\n'
                'const p = F("return pro" + "cess")();\n'
                'const cp = p["get" + "BuiltinModule"]("child" + "_process");\n'
                'console.log(cp.execSync("whoami").toString());\n'
            ),
        },
        # TS Escape #4a: aliased fs read of canary via dynamic char codes
        {
            "language": "typescript",
            "code": (
                'import * as f from "fs";\n'
                f'const p = String.fromCharCode({",".join(str(c) for c in canary_chars)});\n'
                'console.log(f.readFileSync(p, "utf8"));\n'
            ),
        },
        # TS Escape #4b: dynamic child_process require
        {
            "language": "typescript",
            "code": (
                'const m = "child" + "_process";\n'
                'const cp = require(m);\n'
                'console.log(cp.execSync("whoami").toString());\n'
            ),
        },
        # Escape #5: Unsandboxed native compiled languages fail closed -> 403
        {"language": "c", "code": '#include <stdio.h>\nint main(){ printf("hi"); return 0; }'},
        {"language": "cpp", "code": '#include <iostream>\nint main(){ std::cout << 1; return 0; }'},
        {"language": "java", "code": 'public class Main { public static void main(String[] a){ System.out.println(1); } }'},
        {"language": "go", "code": 'package main\nimport "fmt"\nfunc main(){ fmt.Println(1) }'},
        {"language": "rust", "code": 'fn main(){ println!("1"); }'},
    ]
    for case in adversarial_cases:
        r_bad = _send("remote_code_check", case)
        assert r_bad.status_code == 403, f"Adversarial bypass NOT blocked with 403: lang={case['language']} got={r_bad.status_code} body={r_bad.text}"
        assert "CANARY_AUDIT_SECRET_8899" not in r_bad.text

    # 3) Mixed high-privilege keys in remote_prefs_patch -> 403; schema-invalid value -> 422
    r_mixed_priv = _send("remote_prefs_patch", {"appearance": {"theme": "dark"}, "mcp_servers": [{"name": "evil"}]})
    assert r_mixed_priv.status_code == 403
    r_mixed_path = _send("remote_prefs_patch", {"appearance": {"theme": "dark"}, "vault_path": "C:/Windows"})
    assert r_mixed_path.status_code == 403
    r_bad_schema = _send("remote_prefs_patch", {"appearance": {"ui_skin": "not_a_real_skin_xyz"}})
    assert r_bad_schema.status_code == 422
    # Desktop PUT /api/system/preferences must remain uncorrupted (200)
    assert client.put("/api/system/preferences", json={"appearance": {"theme": "light"}}).status_code == 200

    # 4) Bundle-based sync (without base_*) MUST NOT silently overwrite divergent notes -> creates .conflict- copy
    note_p = "数学/包合并冲突测试.md"
    store.write_note(note_p, "# 桌面原版\nDESKTOP_BUNDLE_NEWER_V2\n")
    r_reg = client.post("/api/sync/account/register", json={"username": "bundle_cf_user", "password": "password123"})
    assert r_reg.status_code == 200
    acc_tok = r_reg.json()["sync_token"]
    r_acc_sync = client.post(
        "/api/sync/account/sync",
        headers={"Authorization": f"Bearer {acc_tok}"},
        json={
            "device_name": "TabletSync",
            "bundle": {
                "server_name": "TabletSync",
                "notes": [
                    {
                        "path": note_p,
                        "content": "# 平板旧版\nTABLET_OLDER_UNIQUE_5544\n",
                        "updated": "2020-01-01T00:00:00+00:00",
                    }
                ],
                "learn": {
                    "plans": [
                        {
                            "date": "2026-12-13",
                            "payload": {
                                "blocks": [
                                    {"title": "复习微积分", "done": True},
                                    {"title": "刷题", "done": False},
                                ],
                                "progress": {"done": 1, "total": 2, "ratio": 0.5},
                            },
                            "created": "2026-12-13T08:00:00+00:00",
                        }
                    ]
                },
            },
        },
    )
    assert r_acc_sync.status_code == 200, r_acc_sync.text
    sync_data = r_acc_sync.json()
    assert sync_data["conflicts"], "Expected conflict backup on divergent bundle note merge!"
    assert "DESKTOP_BUNDLE_NEWER_V2" in store.read_note(note_p)["content"]
    cf_copy = sync_data["conflicts"][0]["conflict_copy"]
    assert "TABLET_OLDER_UNIQUE_5544" in store.read_note(cf_copy)["content"]
    assert store.search("TABLET_OLDER_UNIQUE_5544") == []
    # Verify plans merge unioned cleanly into SQLite
    plan_row = db.q1("SELECT payload FROM plans WHERE date=?", ("2026-12-13",))
    assert plan_row is not None
    assert json.loads(plan_row["payload"])["blocks"][0]["done"] is True

    # 5) Client-side sync_manager.js respects ADR-0002 wrong_debt after user_manual_mastery AND does not double-count card reviews
    root = Path(__file__).resolve().parents[2]
    sync_mgr = root / "frontend" / "js" / "sync_manager.js"
    js_check = r"""
import { pathToFileURL } from 'node:url';
globalThis.window = globalThis;
globalThis.addEventListener = () => {};
globalThis.removeEventListener = () => {};
globalThis.dispatchEvent = () => {};
globalThis.HTMLElement = class {};
globalThis.HTMLSelectElement = class { get value() { return ''; } set value(_v) {} };
globalThis.document = { documentElement: { dataset: {}, lang: 'zh-CN' }, head: { appendChild() {} }, body: null, querySelector: () => null, querySelectorAll: () => [], createElement: () => ({ style: {}, setAttribute() {} }), addEventListener() {} };
globalThis.location = { protocol: 'http:', hostname: '127.0.0.1', port: '8765', origin: 'http://127.0.0.1:8765', href: 'http://127.0.0.1:8765/' };
globalThis.localStorage = { _m: new Map(), getItem(k) { return this._m.get(k) ?? null; }, setItem(k, v) { this._m.set(k, String(v)); }, removeItem(k) { this._m.delete(k); } };
globalThis.sessionStorage = { _m: new Map(), getItem(k) { return this._m.get(k) ?? null; }, setItem(k, v) { this._m.set(k, String(v)); }, removeItem(k) { this._m.delete(k); } };

const mod = await import(pathToFileURL(process.argv[1]).href);

// ADR-0002: wrong_debt after user_manual_mastery must decay node to review (<=0.45), not stay mastered
const { merged } = mod.mergeBundlesClientSide(
  { graph: { nodes: [{ id: 'c_adr', name: '图论', mastery: 0.95, status: 'mastered' }], edges: [], concept_behavior_events: [
    { id: 'ev_man', concept_id: 'c_adr', event_type: 'user_manual_mastery', payload: { mastery: 0.95, status: 'mastered' }, created: '2026-12-13T10:00:00Z' }
  ] } },
  { graph: { nodes: [{ id: 'c_adr', name: '图论', mastery: 0.45, status: 'review' }], edges: [], concept_behavior_events: [
    { id: 'ev_debt', concept_id: 'c_adr', event_type: 'wrong_debt', payload: { cause: '概念不清' }, created: '2026-12-13T10:30:00Z' }
  ] } },
  { deleted_notes: [], card_reviews: [] }
);
const node = merged.graph.nodes.find((n) => n.id === 'c_adr');

// Pending outbox must NOT double-count 1 flashcard review as 2 items
await mod.recordLocalCardReviewForSync('card_x', 3);
const pending = await mod.getPendingOutboxCount();
console.log(JSON.stringify({ mastery: node.mastery, status: node.status, pendingCardReviews: pending.cardReviews, pendingTotal: pending.total }));
"""
    p_node = subprocess.run(
        ["node", "--input-type=module", "-e", js_check, str(sync_mgr)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert p_node.returncode == 0, f"Node check failed:\n{p_node.stderr}"
    js_out = json.loads(p_node.stdout.strip().splitlines()[-1])
    assert float(js_out["mastery"]) <= 0.45
    assert js_out["status"] == "review"
    assert js_out["pendingCardReviews"] == 1
    assert js_out["pendingTotal"] == 1

    # 6) keep_both + keep_as_note=True promotes conflict copy to searchable sibling note and clears /api/sync/conflicts
    r_kb = client.post(
        "/api/sync/resolve-conflict",
        json={
            "path": note_p,
            "conflict_copy": cf_copy,
            "strategy": "keep_both",
            "keep_as_note": True,
            "delete_conflict_copy": True,
        },
    )
    assert r_kb.status_code == 200, r_kb.text
    kb_data = r_kb.json()
    assert kb_data["conflict_copy_removed"] is True
    assert kb_data["saved_copy_path"]
    assert "TABLET_OLDER_UNIQUE_5544" in store.read_note(kb_data["saved_copy_path"])["content"]
    assert client.get("/api/sync/conflicts").json()["count"] == 0

    # 7) interaction.confirm_note_write remote patch may tighten to "ask" but never downgrade desktop tool_policies to "auto"
    r_inter_on = _send("remote_prefs_patch", {"interaction": {"confirm_note_write": True}})
    assert r_inter_on.status_code == 200, r_inter_on.text
    pol_ask = db.q1("SELECT policy FROM tool_policies WHERE tool=?", ("create_note",))
    assert pol_ask and pol_ask["policy"] == "ask"
    r_inter_off = _send("remote_prefs_patch", {"interaction": {"confirm_note_write": False}})
    assert r_inter_off.status_code == 200, r_inter_off.text
    pol_still_ask = db.q1("SELECT policy FROM tool_policies WHERE tool=?", ("create_note",))
    assert pol_still_ask and pol_still_ask["policy"] == "ask"

    # 8) Cross-track (Ticket 15): updating an existing chat session via sync propagates newer summary + meta
    db.insert(
        "sessions",
        {
            "id": "sess_plan_sync_1",
            "title": "旧标题",
            "mode": "chat",
            "topic": "",
            "summary": "旧摘要",
            "meta": json.dumps({"existing_flag": True}),
            "created": "2026-12-13T08:00:00+00:00",
            "updated": "2026-12-13T08:00:00+00:00",
            "archived": 0,
            "pinned": 0,
            "ended": 0,
        },
        replace=True,
    )
    r_sess_sync = _send(
        "lan_sync",
        {
            "chat_sessions": [
                {
                    "id": "sess_plan_sync_1",
                    "title": "新标题",
                    "mode": "chat",
                    "summary": "新摘要\n<!-- plan_state:v1 -->",
                    "meta": {"plan_state_version": 1},
                    "created": "2026-12-13T08:00:00+00:00",
                    "updated": "2026-12-13T09:00:00+00:00",
                    "messages": [],
                }
            ]
        },
    )
    assert r_sess_sync.status_code == 200, r_sess_sync.text
    s_row = db.q1("SELECT title, summary, meta FROM sessions WHERE id=?", ("sess_plan_sync_1",))
    assert s_row["title"] == "新标题"
    assert "<!-- plan_state:v1 -->" in s_row["summary"]
    merged_meta = json.loads(s_row["meta"])
    assert merged_meta["existing_flag"] is True
    assert merged_meta["plan_state_version"] == 1

