"""Regression tests for Candidate 2 architecture deepening:
- FSRS log replay returned to learn/fsrs.py (zero private fsrs._* reach-through in sync)
- Unified user preferences side-effect seam in app/preferences.py (local + bundle merge + AEAD patch)
- Sync deep module decomposition (app/sync/{auth,bundle,merge,cloud_db}.py) & thin api/sync.py
- Removal of 4 ghost routes from main.py LAN allowlist
"""
from __future__ import annotations

import ast
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_fsrs_recompute_card_from_logs_truth_owner(kw_env):
    from app import db
    from app.learn import fsrs
    from app.sync import merge as sync_merge

    card = fsrs.new_card("concept", "c_fsrs_replay", front="什么是傅里叶变换？", back="时域到频域分解")
    cid = card["id"]

    logs = [
        {"id": "rl_t1", "card_id": cid, "rating": 3, "created": "2026-12-01T10:00:00+00:00"},
        {"id": "rl_t2", "card_id": cid, "rating": 1, "created": "2026-12-04T10:00:00+00:00"},
        {"id": "rl_t3", "card_id": cid, "rating": 4, "created": "2026-12-05T10:00:00+00:00"},
    ]
    applied = sync_merge.merge_review_logs(logs)
    assert len(applied) == 3

    after = fsrs.get_card(cid)
    assert after is not None
    assert after["reps"] == 3
    assert after["lapses"] == 1
    assert after["state"] == "review"
    assert float(after["stability"]) > 0.0
    assert after["last_review"] == "2026-12-05T10:00:00+00:00"

    # Re-calling with identical logs is idempotent
    applied2 = sync_merge.merge_review_logs(logs)
    assert applied2 == []
    assert fsrs.get_card(cid)["stability"] == after["stability"]

    # Zero private fsrs._* reach-through in backend/app/sync/
    sync_dir = REPO_ROOT / "backend" / "app" / "sync"
    for py_file in sync_dir.glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        assert "fsrs._" not in src, f"{py_file.name} must not reach into private fsrs._* internals"
    assert db.q1("SELECT COUNT(*) AS n FROM review_logs WHERE card_id=?", (cid,))["n"] == 3


def test_sync_bundle_prefs_merge_triggers_unified_side_effects(kw_env):
    from app import config, db
    from app.learn import learner, planner
    from app.sync import merge as sync_merge

    today = config.logical_today().isoformat()
    planner.daily_plan(today)
    assert db.q1("SELECT date FROM plans WHERE date=?", (today,)) is not None

    applied = sync_merge.merge_user_preferences(
        {
            "profile": {
                "display_name": "同步测试同学",
                "stage": "undergraduate",
                "major": "电子信息工程",
                "daily_minutes": 95,
            },
            "profile_updated_at": 1_800_000_000_000,
            "appearance": {
                "theme": "dark",
                "language": "en",
            },
            "appearance_updated_at": 1_800_000_000_000,
        }
    )
    actions = {a["action"] for a in applied}
    assert "user_preferences_merged" in actions
    assert "appearance_merged" in actions

    # 1) learner_profile synced
    prof = learner.get_profile()
    assert prof["name"] == "同步测试同学"
    assert int(prof["daily_minutes"]) == 95

    # 2) learn_sprint_config.daily_minutes synced
    sprint_cfg = db.get_setting("learn_sprint_config", {}) or {}
    assert int(sprint_cfg.get("daily_minutes") or 0) == 95

    # 3) cached today plan invalidated
    assert db.q1("SELECT date FROM plans WHERE date=?", (today,)) is None

    # 4) harness.language synced
    hs = db.get_setting("harness", {}) or {}
    assert hs.get("language") == "en"


def test_remote_prefs_patch_keeps_downgrade_protection_and_unifies_fanout(kw_env):
    import pytest
    from app import db, preferences as prefs_mod
    from app.errors import AppError
    from app.harness import tools as harness_tools

    harness_tools.set_policy("create_note", "ask")
    res = prefs_mod.apply_remote_whitelisted_prefs_patch(
        {
            "interaction": {"confirm_note_write": False},
            "appearance": {"language": "ja"},
            "rollover_hour": 4,
        }
    )
    assert res["updated"] is True
    assert db.q1("SELECT policy FROM tool_policies WHERE tool='create_note'")["policy"] == "ask"
    assert (db.get_setting("harness", {}) or {}).get("language") == "ja"
    assert int((db.get_setting("learn_sprint_config", {}) or {}).get("rollover_hour") or 0) == 4

    with pytest.raises(AppError) as exc_info:
        prefs_mod.apply_remote_whitelisted_prefs_patch({"tavily_api_key": "tvly-evil"})
    assert exc_info.value.error_code == "ERR_SYNC_REMOTE_PREFS_FORBIDDEN"


def test_sync_module_decomposition_and_no_cross_router_imports():
    api_sync_path = REPO_ROOT / "backend" / "app" / "api" / "sync.py"
    api_lines = api_sync_path.read_text(encoding="utf-8").splitlines()
    assert len(api_lines) < 950, f"api/sync.py should stay a thin router (<950L), got {len(api_lines)}L"

    sync_dir = REPO_ROOT / "backend" / "app" / "sync"
    expected = ("auth.py", "bundle.py", "merge.py", "cloud_db.py")
    for fname in expected:
        fp = sync_dir / fname
        assert fp.is_file(), f"Missing extracted deep sync module: {fp}"
        src = fp.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and "api" in node.module.split("."):
                raise AssertionError(f"Domain module {fname} must not import from api router ({node.module})")
            if isinstance(node, ast.ExceptHandler):
                if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                    raise AssertionError(f"Silent except-pass found in {fname}:{node.lineno}")


def test_main_lan_allowlist_has_zero_ghost_routes():
    from app import main as app_main

    ghost_paths = (
        "/api/sync/pair-status",
        "/api/sync/pair/qr",
        "/api/sync/remote-anything",
        "/api/sync/aead/test",
    )
    for gp in ghost_paths:
        assert not app_main._is_lan_sync_path(gp), f"Ghost route {gp} should not be allowed on LAN"

    # Legitimate LAN sync paths remain allowed
    for real_p in ("/api/sync/ping", "/api/sync/pair/exchange", "/api/sync/envelope", "/api/sync/account/login"):
        assert app_main._is_lan_sync_path(real_p), f"Real LAN sync route {real_p} must remain allowed"
