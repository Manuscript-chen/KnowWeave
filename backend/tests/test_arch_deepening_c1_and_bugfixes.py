"""Regression proofs for Candidate 1 architecture deepening and full-stack P0/P1 audit bug fixes."""
from __future__ import annotations

import asyncio
from pathlib import Path
import re

import pytest

from app import db
from app.graph import graph as g
from app.harness import agent, session_end
from app.learn import analytics, daily_plan, drafts, exercises, fsrs, learner, paths, planner
from app.store import catalog_store
from app.vault import store as vault_store


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_zero_production_set_mastery_bypasses():
    """ADR-0002: production runtime code must route all mastery mutations through record_concept_event."""
    allowed = {
        "backend/app/graph/graph.py",
        "backend/app/harness/demo_seed.py",
        "backend/app/harness/prompt_eval.py",
    }
    offenders: list[str] = []
    for py in sorted((REPO_ROOT / "backend" / "app").rglob("*.py")):
        rel = py.relative_to(REPO_ROOT).as_posix()
        if rel in allowed:
            continue
        txt = py.read_text(encoding="utf-8")
        if re.search(r"\bset_mastery\s*\(", txt):
            offenders.append(rel)
    assert offenders == [], f"Unexpected production set_mastery() callers: {offenders}"


def test_draft_commit_and_fsrs_card_review_obey_dual_evidence_and_card_recalled(client):
    """Accepting an AI note draft caps mastery <= 0.72; active FSRS card recall completes Dual-Evidence."""
    c = asyncio.run(g.upsert_concept("特征值分解", "线性代数", "矩阵对角化核心"))
    dr = drafts.create_draft(
        kind="note",
        title="特征值分解深度梳理",
        payload={
            "title": "特征值分解深度梳理",
            "body": "# 特征值分解\n\n从线性变换的不变子空间出发推导 $Av = \\lambda v$。",
            "folder": "线性代数",
            "subject": "线性代数",
            "concepts": [{"name": "特征值分解", "subject": "线性代数", "mastery": 0.95}],
        },
        source_type="chat_summary",
        source_ref="session:s-demo",
    )
    res_commit = client.post(f"/api/learn/drafts/{dr['id']}/commit")
    assert res_commit.status_code == 200
    after_note = g.get_concept(c["id"])
    assert after_note is not None
    # Note alone must NOT auto-jump to mastered even though AI guessed 0.95
    assert after_note["mastery"] <= g.AUTO_PASSIVE_CAP
    assert after_note["status"] == "learning"
    evs1 = [e["event_type"] for e in g.get_concept_events(c["id"])]
    assert "note_written" in evs1

    # Now create and actively recall a concept FSRS flashcard -> card_recalled completes Dual-Evidence
    card = fsrs.new_card("concept", c["id"], "特征值的几何意义是什么？", "沿特征向量方向仅伸缩不旋转的缩放因子")
    r_rev = client.post(f"/api/learn/cards/{card['id']}/review", json={"rating": 3})
    assert r_rev.status_code == 200
    evs2 = [e["event_type"] for e in g.get_concept_events(c["id"])]
    assert "card_recalled" in evs2
    after_recall = g.get_concept(c["id"])
    assert after_recall is not None
    assert after_recall["status"] == "mastered"
    assert after_recall["mastery"] >= g.MASTERED_AT

    # Replaying full event stream via graph.recompute_concept_mastery yields identical mastery & status
    replayed = g.recompute_concept_mastery(c["id"])
    assert replayed is not None
    assert replayed["status"] == after_recall["status"]
    assert replayed["mastery"] == after_recall["mastery"]


def test_manual_override_preserved_across_flashcard_review(client):
    """Explicit manual mastery override must not be clobbered by card_recalled or deferred signals."""
    c = asyncio.run(g.upsert_concept("格林公式", "微积分", "平面闭曲线积分与二重积分联系"))
    g.record_concept_event(c["id"], "user_manual_mastery", {"mastery": 0.95, "status": "mastered"})
    card = fsrs.new_card("concept", c["id"], "格林公式条件？", "正向闭曲线围成单连通区域")
    r = client.post(f"/api/learn/cards/{card['id']}/review", json={"rating": 1})
    assert r.status_code == 200
    after = g.get_concept(c["id"])
    assert after is not None
    assert after["status"] == "mastered"
    assert after["mastery"] == 0.95


def test_prereq_cycle_rejected_at_graph_add_link_and_http_route(client):
    """graph.add_link enforces DAG acyclicity as a single source of truth with ERR_GRAPH_PREREQ_CYCLE."""
    a = asyncio.run(g.upsert_concept("向量空间", "线性代数"))
    b = asyncio.run(g.upsert_concept("线性变换", "线性代数"))
    c = asyncio.run(g.upsert_concept("矩阵相似", "线性代数"))
    g.add_link(a["id"], b["id"], "prereq", confirmed=True)
    g.add_link(b["id"], c["id"], "prereq", confirmed=True)

    r_cyc = client.post(
        "/api/graph/links",
        json={"src": c["id"], "dst": a["id"], "type": "prereq", "reason": "非法成环"},
    )
    assert r_cyc.status_code == 400
    body = r_cyc.json()
    assert body.get("error_code") == "ERR_GRAPH_PREREQ_CYCLE"


def test_enriched_graph_export_lives_in_graph_module_and_matches_route(client):
    """graph.export_graph(enriched=True) provides the full enriched graph directly without HTTP."""
    c = asyncio.run(g.upsert_concept("拉普拉斯变换", "工程数学"))
    vault_store.create_note(
        "拉普拉斯变换笔记",
        "# 拉普拉斯变换\n\n频域分析工具。",
        folder="数学",
        frontmatter={"tags": ["拉普拉斯变换"]},
    )
    g.bind_concept_note(c["id"], "数学/拉普拉斯变换笔记.md", "拉普拉斯变换")

    direct = g.export_graph(enriched=True)
    via_http = client.get("/api/graph").json()
    d_node = next(n for n in direct["nodes"] if n["id"] == c["id"])
    h_node = next(n for n in via_http["nodes"] if n["id"] == c["id"])
    assert d_node["note_count"] == 1
    assert d_node["linked_notes"][0]["path"] == "数学/拉普拉斯变换笔记.md"
    assert d_node["attribution_source"] == h_node["attribution_source"]
    assert g.confusable_pairs(limit=4)["experimental"] is True


def test_unified_drafts_lifecycle_sanitizes_links_identically_across_routes(client):
    """Both /api/learn/drafts/{id} and /api/chat/drafts/{id} share drafts.update_draft link sanitization."""
    dr = drafts.create_draft(
        kind="note",
        title="傅里叶级数草稿",
        payload={"title": "傅里叶级数草稿", "body": "# 正文", "folder": "数学"},
        source_type="chat_summary",
    )
    dirty_links = [
        {"from": "傅里叶级数", "to": "傅里叶级数", "type": "similar"},  # self-loop -> dropped
        {"from": "", "to": "欧拉公式", "type": "prereq"},               # empty -> dropped
        {"from": "欧拉公式", "to": "傅里叶级数", "type": "prereq", "reason": "基础"},
    ]
    r_upd = client.put(f"/api/learn/drafts/{dr['id']}", json={"links": dirty_links})
    assert r_upd.status_code == 200
    saved = drafts.get_draft(dr["id"])
    assert saved is not None
    assert len(saved["payload"]["links"]) == 1
    assert saved["payload"]["links"][0]["from"] == "欧拉公式"
    assert not hasattr(session_end, "reject_draft")


def test_learn_domain_split_and_profile_snapshot_pruning(client):
    """daily_plan, paths, analytics, and planner facade stay consistent; snapshots prune to <= 10."""
    for i in range(14):
        learner.save_profile_snapshot(f"snap-{i}", keep_latest=10)
    cnt = db.q1("SELECT COUNT(*) AS c FROM profile_snapshots")["c"]
    assert cnt <= 10

    assert client.get("/api/learn/today-queue").status_code == 200
    assert client.get("/api/learn/calendar").status_code == 200
    assert client.get("/api/learn/report").status_code == 200
    assert client.get("/api/learn/learning-paths").status_code == 200
    assert planner.daily_plan is daily_plan.daily_plan
    assert planner.list_learning_path_tracks is paths.list_learning_path_tracks
    assert planner.weekly_report is analytics.weekly_report


def test_agent_logger_defined_and_catalog_seed_path_contained():
    """Verify P0 fixes: agent.log is defined and catalog_store blocks .. escape in local_path."""
    assert hasattr(agent, "log")
    assert catalog_store._resolve_under_seed_root("../backend/app/main.py", expect_dir=False) is None
    assert catalog_store._resolve_under_seed_root("../../etc", expect_dir=True) is None


def test_frontend_bugfix_contracts():
    """Verify P1/P2 frontend bug fixes stay wired across JS modules."""
    mllm = (REPO_ROOT / "frontend/js/mobile_direct_llm.js").read_text(encoding="utf-8")
    assert "window.__KW_SYNC_BUNDLE__" in mllm

    sm = (REPO_ROOT / "frontend/js/sync_manager.js").read_text(encoding="utf-8")
    assert "mergeUserPreferencesLww" in sm
    assert r"\.conflict-[^/]+\.md" in sm

    api_js = (REPO_ROOT / "frontend/js/api.js").read_text(encoding="utf-8")
    assert "export function mergeUserPreferencesLww(" in api_js

    notes_js = (REPO_ROOT / "frontend/js/notes_view.js").read_text(encoding="utf-8")
    assert "closeWatchStream()" in notes_js and "this._watchEs.close()" in notes_js

    learn_js = (REPO_ROOT / "frontend/js/learn_view.js").read_text(encoding="utf-8")
    assert len(re.findall(r"from\s+['\"]\./sync_manager\.js", learn_js)) == 1

    i18n_js = (REPO_ROOT / "frontend/js/i18n.js").read_text(encoding="utf-8")
    assert "if (targetEl !== document.body && _isProtectedNode(targetEl, NO_I18N_ATTR_SELECTOR)) return;" in i18n_js
