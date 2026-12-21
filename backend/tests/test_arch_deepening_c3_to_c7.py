"""Regression tests for Candidates 3–7 architecture deepening:
- C3: Frontend native_bridge.js & offline_api.js seams, deduplicated LAN scanner in api.js
- C4: providers/secrets.py DPAPI mtime/size cache (fail-closed on corrupt) & providers/budget.py seam
- C5: Harness logic_chain.py extraction, strictly read-only GET /logic-chain, ja assembler branch, util.extract_topic
- C6: Collision-detecting composeControllerMethods, daily_home_helpers.js, KnowWeaveApp.refreshDaily elevation
- C7: rag/recommender.py, memory/lab_baselines.py, media/lessons.py seams + zero silent excepts in new modules
"""
from __future__ import annotations

import ast
import json
import pathlib
import subprocess

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------ C3: Frontend Bridge & Offline Seam
def test_c3_frontend_bridge_and_offline_seams_structure():
    bridge_src = (REPO_ROOT / "frontend" / "js" / "native_bridge.js").read_text(encoding="utf-8")
    offline_src = (REPO_ROOT / "frontend" / "js" / "offline_api.js").read_text(encoding="utf-8")
    api_src = (REPO_ROOT / "frontend" / "js" / "api.js").read_text(encoding="utf-8")
    sync_src = (REPO_ROOT / "frontend" / "js" / "sync_manager.js").read_text(encoding="utf-8")

    for sym in ("nativeStorageSet", "nativeStorageGet", "nativeSafeFetch", "streamHttpLines"):
        assert f"export async function {sym}" in bridge_src or f"export function {sym}" in bridge_src

    assert "export function readSyncedBundleSync" in offline_src
    assert "export function synthesizeOfflineFallback" in offline_src

    # api.js delegates offline synthesis to offline_api.js and shares one canonical _scanLanTargets helper
    assert "offline_api.js" in api_src
    assert "async function _scanLanTargets" in api_src
    assert api_src.count("_scanLanTargets(") >= 3  # definition + 2 callers
    assert len(api_src.splitlines()) < 800

    # sync_manager.js imports KV/fetch directly from native_bridge.js
    assert "native_bridge.js" in sync_src


# ------------------------------------------------------------------ C4: Secrets DPAPI Cache & Budget Gate
def test_c4_dpapi_secrets_cache_hits_invalidates_and_fails_closed(kw_env, monkeypatch):
    from app.errors import DomainOSError
    from app.providers import secrets

    calls = {"unprotect": 0, "protect": 0}

    def fake_protect(raw: bytes) -> bytes:
        calls["protect"] += 1
        return b"FAKEBLOB:" + raw

    def fake_unprotect(blob: bytes) -> bytes:
        calls["unprotect"] += 1
        if not blob.startswith(b"FAKEBLOB:"):
            raise DomainOSError("ERR_DPAPI_UNPROTECT_FAILED", status_code=500, params={"winerror": 13})
        return blob[len(b"FAKEBLOB:") :]

    monkeypatch.setattr(secrets, "_dpapi_protect", fake_protect)
    monkeypatch.setattr(secrets, "_dpapi_unprotect", fake_unprotect)
    secrets.invalidate_dpapi_cache()

    secrets._write_dpapi_map({"m1": "sk-alpha"})
    assert calls["protect"] == 1

    # Write pre-warms cache -> zero unprotect calls immediately after write
    assert secrets._read_dpapi_map() == {"m1": "sk-alpha"}
    assert calls["unprotect"] == 0

    # Cold read after explicit invalidation decrypts ONCE, subsequent reads hit cache
    secrets.invalidate_dpapi_cache()
    m_first = secrets._read_dpapi_map()
    m_second = secrets._read_dpapi_map()
    m_third = secrets._read_dpapi_map()
    assert m_first == m_second == m_third == {"m1": "sk-alpha"}
    assert calls["unprotect"] == 1

    # Returning a defensive copy prevents callers from mutating cache state
    m_first["m1"] = "tampered"
    assert secrets._read_dpapi_map()["m1"] == "sk-alpha"
    assert calls["unprotect"] == 1

    # Writing updates & invalidates stale cache cleanly
    secrets._write_dpapi_map({"m1": "sk-alpha", "m2": "sk-beta"})
    secrets.invalidate_dpapi_cache()
    assert secrets._read_dpapi_map() == {"m1": "sk-alpha", "m2": "sk-beta"}
    assert calls["unprotect"] == 2

    # Corrupt file fails closed and NEVER caches corrupt state
    f = secrets._dpapi_secrets_file()
    f.write_bytes(b"CORRUPT-BYTES")
    with pytest.raises(DomainOSError) as exc_info:
        secrets._read_dpapi_map()
    assert exc_info.value.error_code == "ERR_DPAPI_UNPROTECT_FAILED"
    assert secrets._DPAPI_CACHE_KEY is None
    assert secrets._DPAPI_CACHE_DATA is None


def test_c4_budget_seam_and_dead_ssrf_cleanup(kw_env):
    from app.providers import budget, registry

    cfg = budget.save_budget_config({"payg_daily_usd_limit": 12.5, "aux_daily_call_limit": 42})
    assert float(cfg["payg_daily_usd_limit"]) == 12.5
    assert int(cfg["aux_daily_call_limit"]) == 42
    st = budget.get_budget_status()
    assert "payg" in st and "subscription" in st

    # Dead SSRF helpers removed from registry.py
    for dead_sym in ("_CGNAT_NET", "_try_parse_discover_ip", "_check_discover_ip_block_code", "_check_discover_ip_block_reason"):
        assert not hasattr(registry, dead_sym), f"Dead helper {dead_sym} should remain removed from registry.py"

    reg_lines = (REPO_ROOT / "backend" / "app" / "providers" / "registry.py").read_text(encoding="utf-8").splitlines()
    assert len(reg_lines) < 2350


# ------------------------------------------------------------------ C5: Logic Chain Read-Only GET, JA Assembler, Mock Decoupling
def test_c5_logic_chain_get_is_strictly_read_only_and_put_persists(kw_env):
    from fastapi.testclient import TestClient
    from app import db
    from app.harness import sessions
    from app.main import app

    s = sessions.create_session(title="傅里叶级数推导", mode="tutor")
    sid = s["id"]
    sessions.add_message(sid, "user", "请帮我推导傅里叶级数的正交性条件")
    sessions.add_message(sid, "assistant", "我们先看三角函数系在区间 [-pi, pi] 上的积分正交性。")

    before = db.q1("SELECT meta, updated FROM sessions WHERE id=?", (sid,))
    assert before is not None

    with TestClient(app) as client:
        r_get = client.get(f"/api/chat/sessions/{sid}/logic-chain")
        assert r_get.status_code == 200
        dag = r_get.json()
        assert dag["plugin"]["id"] == "knowledge-logic-dag"
        assert isinstance(dag["nodes"], list) and len(dag["nodes"]) >= 1

        # GET MUST NOT mutate sessions.meta or sessions.updated
        after_get = db.q1("SELECT meta, updated FROM sessions WHERE id=?", (sid,))
        assert after_get["meta"] == before["meta"]
        assert after_get["updated"] == before["updated"]

        # PUT persists layout/focus edits atomically in SQLite
        first_node_id = dag["nodes"][0]["id"]
        r_put = client.put(
            f"/api/chat/sessions/{sid}/logic-chain",
            json={
                "positions": {first_node_id: {"x": 210, "y": 145}},
                "focus_node_id": first_node_id,
            },
        )
        assert r_put.status_code == 200
        updated_dag = r_put.json()
        assert updated_dag["focus_node_id"] == first_node_id

        after_put = db.q1("SELECT meta FROM sessions WHERE id=?", (sid,))
        assert "logic_dag_state" in (after_put["meta"] or "")
        assert "210" in (after_put["meta"] or "")


def test_c5_japanese_assembler_branch_and_util_extract_topic(kw_env):
    from app import util
    from app.harness import assembler

    prompt = assembler.build_scenario_prompt(
        "chat",
        task_payload="フーリエ変換の収束条件を教えてください。",
        session_settings={"language": "ja"},
    )
    assert "## シナリオ役割：" in prompt.system_static
    assert "## 事実性・捏造防止境界" in prompt.system_static
    assert "## 场景职责：" not in prompt.system_static
    assert "## 事实与防编造边界" not in prompt.system_static

    assert "傅里叶变换" in util.extract_topic("帮我讲一下「傅里叶变换」的物理意义")
    assert util.extract_topic("什么是傅里叶变换？") == "傅里叶变换"

    # Production harness modules must not import extract_mock_topic from providers.mock
    for rel in ("harness/plan_state.py", "harness/session_end.py", "harness/agent.py"):
        src = (REPO_ROOT / "backend" / "app" / rel).read_text(encoding="utf-8")
        assert "extract_mock_topic" not in src, f"{rel} should use util.extract_topic, not providers.mock.extract_mock_topic"


# ------------------------------------------------------------------ C6: DailyHome Elevation & Collision-Safe Panel Composition
def test_c6_panel_composition_collision_guard_and_daily_elevation():
    # 1) Static check: main.js defines refreshDaily & cross-views do not chain app.chat?.daily?.load
    main_src = (REPO_ROOT / "frontend" / "js" / "main.js").read_text(encoding="utf-8")
    assert "this.daily = this.chat.daily" in main_src
    assert "async refreshDaily(" in main_src
    for rel in ("graph_view.js", "learn_view.js", "studio_view.js"):
        src = (REPO_ROOT / "frontend" / "js" / rel).read_text(encoding="utf-8")
        assert "this.app.chat?.daily?.load" not in src, f"{rel} should call this.app.refreshDaily()"

    # 2) Behavioral Node.js check for composeControllerMethods collision detection & daily_home_helpers
    node_script = r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';

// Verify composeControllerMethods semantics directly via extracted function check
const uiSrc = fs.readFileSync('frontend/js/ui.js', 'utf8');
assert.ok(uiSrc.includes('export function composeControllerMethods('), 'composeControllerMethods exported');
assert.ok(uiSrc.includes('__composedPanels'), 'tracks __composedPanels');
assert.ok(uiSrc.includes('throw new Error('), 'throws on method collision');

// Execute isolated composeControllerMethods behavior test using exact function body
const fnMatch = uiSrc.match(/export function composeControllerMethods\([\s\S]*?\n\}/);
assert.ok(fnMatch, 'found composeControllerMethods function');
const compose = new Function(fnMatch[0].replace('export function composeControllerMethods', 'return function composeControllerMethods'))();

class BaseHost { existing() { return 'host'; } }
class PanelA { foo() { return 'a'; } }
class PanelB { bar() { return 'b'; } }
class PanelCollision { foo() { return 'dup'; } }

compose(BaseHost.prototype, PanelA, 'PanelA');
compose(BaseHost.prototype, PanelB, 'PanelB');
const inst = new BaseHost();
assert.equal(inst.foo(), 'a');
assert.equal(inst.bar(), 'b');
assert.deepEqual(
  BaseHost.prototype.__composedPanels.map((p) => p.name),
  ['PanelA', 'PanelB']
);

assert.throws(() => compose(BaseHost.prototype, PanelCollision, 'PanelCollision'), /Method collision/);

// Verify daily_home_helpers.js pure functions exist and stay cleanly decoupled
const helperSrc = fs.readFileSync('frontend/js/daily_home_helpers.js', 'utf8');
for (const fn of ['cleanBracketNoise', 'cleanPackBoilerplate', 'distillConceptShort', 'inferTrueDiscipline', 'formatCleanInsight', 'renderPathMedallionSVG', 'daysUntil']) {
  assert.ok(helperSrc.includes(`export function ${fn}(`), `missing helper ${fn}`);
}
console.log(JSON.stringify({ ok: true }));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", node_script],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert json.loads(proc.stdout.strip()) == {"ok": True}


# ------------------------------------------------------------------ C7: RAG Recommender, Memory Lab Baselines, Media Lessons
def test_c7_seams_behavior_and_zero_silent_excepts(kw_env):
    from app.media import lessons as media_lessons
    from app.memory import lab_baselines, strategies
    from app.rag import kb, recommender

    # RAG recommender facade + deep module intact
    created = kb.create_kb("嵌入式通信协议", "UART SPI I2C DMA 中断机制")
    recs = kb.recommend_kbs("请解释 STM32 UART DMA 中断机制", mode="chat")
    assert isinstance(recs, dict) and isinstance(recs.get("recommendations"), list)
    assert any(r["id"] == created["id"] for r in recs["recommendations"])
    assert recommender.recommend_kbs is kb.recommend_kbs

    # Memory strategies V0-V6 intact, V6 default, V0-V5 owned by lab_baselines
    all_strats = strategies.list_strategies()
    ids = [s["id"] for s in all_strats]
    assert ids == ["v0", "v1", "v2", "v3", "v4", "v5", "v6"]
    assert strategies.V0SlidingWindow is lab_baselines.V0SlidingWindow
    assert strategies.V5AMemZettelkasten is lab_baselines.V5AMemZettelkasten

    # Media lessons subtitle parser intact
    srt = "1\n00:00:01,000 --> 00:00:04,500\n今天讲解傅里叶级数。\n"
    segs = media_lessons.parse_subtitle_text(srt)
    assert len(segs) == 1
    assert segs[0]["start"] == 1.0
    assert "傅里叶级数" in segs[0]["text"]

    # Slimmed host modules stay below target ceilings
    assert len((REPO_ROOT / "backend" / "app" / "rag" / "kb.py").read_text(encoding="utf-8").splitlines()) < 1250
    assert len((REPO_ROOT / "backend" / "app" / "memory" / "strategies.py").read_text(encoding="utf-8").splitlines()) < 1250
    assert len((REPO_ROOT / "backend" / "app" / "api" / "media.py").read_text(encoding="utf-8").splitlines()) < 950
    assert len((REPO_ROOT / "backend" / "app" / "api" / "chat.py").read_text(encoding="utf-8").splitlines()) < 950

    # Zero silent except Exception: pass across all new C3–C7 backend modules
    new_modules = [
        REPO_ROOT / "backend" / "app" / "providers" / "secrets.py",
        REPO_ROOT / "backend" / "app" / "providers" / "budget.py",
        REPO_ROOT / "backend" / "app" / "harness" / "logic_chain.py",
        REPO_ROOT / "backend" / "app" / "rag" / "recommender.py",
        REPO_ROOT / "backend" / "app" / "memory" / "lab_baselines.py",
        REPO_ROOT / "backend" / "app" / "media" / "lessons.py",
    ]
    for p in new_modules:
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                    if node.type is None or (isinstance(node.type, ast.Name) and node.type.id in ("Exception", "BaseException")):
                        pytest.fail(f"Silent except in new module {p.name}:{node.lineno}")
    assert created["id"]
