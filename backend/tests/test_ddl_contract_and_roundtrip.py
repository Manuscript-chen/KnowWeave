"""TDD tests for Ticket 04: peripheral DDL contract removal & lossless config/DB round-trips."""
from __future__ import annotations

import ast
import re
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent / "app"
DDL_RE = re.compile(r"\bCREATE\s+(?:VIRTUAL\s+)?TABLE\b|\bCREATE\s+(?:UNIQUE\s+)?INDEX\b|\bALTER\s+TABLE\b", re.I)


def _extract_node_text(node: ast.AST) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                parts.append(v.value)
            else:
                parts.append("{expr}")
        return "".join(parts)
    return ""


def _enclosing_func(parents: dict[int, ast.AST], node: ast.AST) -> str:
    cur: ast.AST | None = node
    while cur is not None:
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return cur.name
        cur = parents.get(id(cur))
    return "<module>"


def test_zero_peripheral_runtime_create_table_contract():
    """Slice A: zero runtime CREATE TABLE / DDL outside db.py, :memory: sandbox, and remote storage adapter."""
    violations: list[str] = []

    for py_file in sorted(APP_ROOT.rglob("*.py")):
        rel = py_file.relative_to(APP_ROOT).as_posix()
        src = py_file.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(py_file))

        parents: dict[int, ast.AST] = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parents[id(child)] = parent

        for node in ast.walk(tree):
            if not isinstance(node, (ast.Constant, ast.JoinedStr)):
                continue
            # Avoid double-counting Constant inside JoinedStr
            if isinstance(node, ast.Constant) and isinstance(parents.get(id(node)), ast.JoinedStr):
                continue
            txt = _extract_node_text(node)
            if not txt or not DDL_RE.search(txt):
                continue

            fn = _enclosing_func(parents, node)
            if rel == "db.py":
                continue
            if rel == "harness/code_runner.py" and fn in ("<module>", "_run_sql_sandbox"):
                # Only ephemeral :memory: SQL sandbox seed tables (students/courses/scores) are allowed
                if all(t in txt for t in ("students", "courses", "scores")) or fn == "_run_sql_sandbox":
                    continue
            if rel == "sync/cloud_db.py" and fn in ("remote_db_pull", "remote_db_push"):
                continue
            violations.append(f"{rel}:{getattr(node, 'lineno', '?')} in {fn}(): {txt.strip().splitlines()[0][:80]}")

    assert not violations, "Found forbidden peripheral DDL statements:\n" + "\n".join(violations)


def test_export_import_config_lossless_personas_and_templates(client):
    """Slice B: export-config -> wipe -> import-config preserves personas.settings JSON & templates.kind."""
    from app import db

    persona_settings = {
        "tone": "rigorous",
        "socratic_depth": 3,
        "prefer_proof": True,
        "tags": ["analysis", "algebra"],
    }
    p_res = client.post(
        "/api/harness/personas",
        json={
            "name": "黎曼导师",
            "description": "几何直觉与严格证明并重",
            "system_prompt": "优先给出几何图像，再给出 epsilon-delta 证明。",
            "settings": persona_settings,
        },
    )
    assert p_res.status_code == 200
    pid = p_res.json()["id"]

    t_style_body = {"sections": ["问题背景", "直觉图像", "严格证明", "反例边界"], "math_block": True}
    t_style = client.post(
        "/api/harness/templates",
        json={"kind": "note_style", "name": "证明推导模板", "body": t_style_body},
    )
    assert t_style.status_code == 200
    tid_style = t_style.json()["id"]

    t_prompt_body = {"template": "围绕 {topic} 设计 3 个层层递进的苏格拉底反问。", "vars": ["topic"]}
    t_prompt = client.post(
        "/api/harness/templates",
        json={"kind": "prompt", "name": "三步反问模板", "body": t_prompt_body},
    )
    assert t_prompt.status_code == 200
    tid_prompt = t_prompt.json()["id"]

    exported = client.get("/api/system/export-config")
    assert exported.status_code == 200
    bundle = exported.json()

    # Wipe custom personas and templates before re-importing
    db.exec("DELETE FROM personas WHERE builtin=0")
    db.exec("DELETE FROM templates WHERE builtin=0")
    assert not any(p["id"] == pid for p in client.get("/api/harness/personas").json())
    assert not any(t["id"] in (tid_style, tid_prompt) for t in client.get("/api/harness/templates").json())

    imp = client.post("/api/system/import-config", json=bundle)
    assert imp.status_code == 200
    assert imp.json()["ok"] is True

    personas_after = {p["id"]: p for p in client.get("/api/harness/personas").json()}
    assert pid in personas_after
    assert personas_after[pid]["name"] == "黎曼导师"
    assert personas_after[pid]["description"] == "几何直觉与严格证明并重"
    assert personas_after[pid]["system_prompt"] == "优先给出几何图像，再给出 epsilon-delta 证明。"
    assert personas_after[pid]["settings"] == persona_settings

    templates_after = {t["id"]: t for t in client.get("/api/harness/templates").json()}
    assert tid_style in templates_after
    assert templates_after[tid_style]["kind"] == "note_style"
    assert templates_after[tid_style]["name"] == "证明推导模板"
    assert templates_after[tid_style]["body"] == t_style_body

    assert tid_prompt in templates_after
    assert templates_after[tid_prompt]["kind"] == "prompt"
    assert templates_after[tid_prompt]["name"] == "三步反问模板"
    assert templates_after[tid_prompt]["body"] == t_prompt_body

    # Also verify kind filtering works after import
    note_style_ids = {t["id"] for t in client.get("/api/harness/templates?kind=note_style").json()}
    prompt_ids = {t["id"] for t in client.get("/api/harness/templates?kind=prompt").json()}
    assert tid_style in note_style_ids
    assert tid_prompt in prompt_ids


def test_export_import_db_lossless_media_lessons_and_allow_cloud_kb(client):
    """Slice C1: >40 media_lessons (with timeline/slides) and allow_cloud=False KB survive export-db -> wipe -> import-db."""
    from app import db

    # 1) Create 45 media lessons with non-empty transcript timeline and slides
    created_lessons: dict[str, dict] = {}
    for i in range(45):
        up = client.post(
            "/api/media/upload",
            data={
                "title": f"微积分第 {i + 1:02d} 讲",
                "transcript_text": f"[00:10] 第 {i + 1} 讲开场导论\n[01:25] 核心定理证明步骤 {i + 1}",
            },
        )
        assert up.status_code == 200
        lesson = up.json()["lesson"]
        lid = lesson["id"]

        sl = client.post(
            f"/api/media/lessons/{lid}/slide",
            json={
                "timestamp_sec": 75.5 + i,
                "caption": f"第 {i + 1} 讲关键板书",
                "image_data_url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
            },
        )
        assert sl.status_code == 200
        created_lessons[lid] = client.get(f"/api/media/lessons/{lid}").json()
        assert len(created_lessons[lid]["transcript"]) >= 2
        assert len(created_lessons[lid]["slides"]) == 1

    # 2) Create allow_cloud=False KBs (one with document, one empty)
    kb_doc_res = client.post(
        "/api/kb",
        json={"name": "本地保密知识库", "description": "禁止云端", "allow_cloud": False, "contextual": False},
    )
    assert kb_doc_res.status_code == 200
    kb_doc = kb_doc_res.json()
    assert kb_doc["allow_cloud"] is False

    doc_res = client.post(
        f"/api/kb/{kb_doc['id']}/documents",
        json={"title": "保密笔记片段", "text": "这是一份仅限本地离线检索的保密公式推导材料。"},
    )
    assert doc_res.status_code == 200

    kb_empty_res = client.post(
        "/api/kb",
        json={"name": "空本地保密库", "description": "空库也保留allow_cloud=false", "allow_cloud": False, "contextual": False},
    )
    assert kb_empty_res.status_code == 200
    assert kb_empty_res.json()["allow_cloud"] is False

    # 3) Export DB snapshot
    exp_res = client.get("/api/sync/export-db")
    assert exp_res.status_code == 200
    snap = exp_res.json()

    # 4) Wipe all user tables
    for tbl in (
        "media_lessons",
        "chunks_fts",
        "chunks",
        "documents",
        "knowledge_bases",
    ):
        db.exec(f"DELETE FROM {tbl}")
    assert client.get("/api/media/lessons").json() == []
    assert client.get("/api/kb").json() == []

    # 5) Import DB snapshot
    imp_res = client.post("/api/sync/import-db", json=snap)
    assert imp_res.status_code == 200
    assert imp_res.json()["ok"] is True

    # 6) Verify all 45 media_lessons + transcript + slides restored without truncation
    restored_lessons = {x["id"]: x for x in client.get("/api/media/lessons").json()}
    assert len(restored_lessons) == 45
    for lid, orig in created_lessons.items():
        assert lid in restored_lessons
        got = restored_lessons[lid]
        assert got["title"] == orig["title"]
        assert got["transcript"] == orig["transcript"]
        assert got["slides"] == orig["slides"]

    # 7) Verify allow_cloud=False KBs & doc restored faithfully
    restored_kbs = {k["name"]: k for k in client.get("/api/kb").json()}
    assert "本地保密知识库" in restored_kbs
    assert restored_kbs["本地保密知识库"]["allow_cloud"] is False
    assert restored_kbs["本地保密知识库"]["doc_count"] == 1
    assert "空本地保密库" in restored_kbs
    assert restored_kbs["空本地保密库"]["allow_cloud"] is False


def test_reset_user_data_wipes_all_user_tables_and_dirs_preserving_models_routes_and_keys(client):
    """Slice C2: reset-user-data wipes all user tables & dirs while preserving models, task_routes, and API keys."""
    from app import config, db
    from app.providers import registry

    # 1) Configure a custom model with API key and route
    m_res = client.post(
        "/api/system/models",
        json={
            "name": "DeepSeek-Keep",
            "provider": "openai",
            "base_url": "https://api.example.com/v1",
            "model": "deepseek-chat",
            "api_key": "sk-keep-secret-999",
        },
    )
    assert m_res.status_code == 200
    model_id = m_res.json()["id"]
    r_res = client.put("/api/system/routes", json={"routes": {"chat": model_id}})
    assert r_res.status_code == 200

    # 2) Populate user tables & directories
    client.put("/api/system/preferences", json={"profile": {"display_name": "测试用户", "onboarded": True}})
    client.post("/api/notes/create", json={"title": "线性代数笔记", "body": "特征值分解", "folder": "数学"})
    client.post("/api/kb", json={"name": "测试库", "allow_cloud": False})
    client.post("/api/learn/goals", json={"title": "数学分析", "daily_minutes": 45, "concepts": ["极限"]})
    client.post(
        "/api/learn/drafts",
        json={"items": [{"kind": "card", "title": "柯西准则", "payload": {"front": "柯西", "back": "收敛"}}]},
    )
    sess = client.post("/api/chat/sessions", json={"title": "会话1", "mode": "chat"}).json()
    db.insert(
        "messages",
        {
            "id": "m_test_1",
            "session_id": sess["id"],
            "role": "user",
            "content": "解释一下一致收敛",
            "created": db.now(),
            "hidden": 0,
        },
    )
    db.insert(
        "messages_fts",
        {"msg_id": "m_test_1", "session_id": sess["id"], "role": "user", "content": "解释一下一致收敛"},
    )
    db.insert(
        "sync_devices",
        {
            "device_id": "dev_test_1",
            "device_name": "TestPhone",
            "role": "手机端",
            "token_hash": "hash123",
            "created": db.now(),
            "last_seen": db.now(),
            "revoked": 0,
        },
    )
    db.insert(
        "run_checkpoints",
        {
            "id": "cp_1",
            "run_id": "run_1",
            "session_id": sess["id"],
            "kind": "note",
            "path": "数学/线性代数笔记.md",
            "existed": 0,
            "before_content": None,
            "tool_name": "create_note",
            "reverted": 0,
            "created": db.now(),
        },
    )
    client.post("/api/media/upload", data={"title": "课程1", "transcript_text": "[00:05] 导论"})

    # Create files inside user directories
    for dname in ("media_uploads", "downloaded_kbs", "workspace", "tool_outputs", "memories"):
        dpath = config.data_dir() / dname
        dpath.mkdir(parents=True, exist_ok=True)
        (dpath / "dummy.txt").write_text("stale", encoding="utf-8")

    # 3) Reset user data (keep keys)
    rst = client.post("/api/system/reset-user-data", json={})
    assert rst.status_code == 200
    assert rst.json()["ok"] is True

    # 4) Verify ALL user tables are wiped to 0 rows
    wiped_tables = [
        "notes", "note_links", "notes_fts", "note_embeddings",
        "knowledge_bases", "documents", "chunks", "chunks_fts",
        "concepts", "concept_links", "summaries", "concept_behavior_events",
        "learner", "bandit_arms", "review_cards", "review_logs",
        "goals", "plans", "parking", "profile_snapshots",
        "question_sets", "questions", "attempts", "wrong_book",
        "sessions", "messages", "messages_fts", "drafts", "study_drafts", "run_checkpoints",
        "memory_items", "memory_votes", "eval_runs",
        "media_lessons", "store_question_translations",
        "traces", "sync_accounts", "sync_tokens", "sync_snapshots", "sync_pre_restore_snapshots", "sync_devices",
    ]
    non_empty = {
        tbl: db.q1(f"SELECT COUNT(*) AS n FROM {tbl}")["n"]
        for tbl in wiped_tables
        if db.q1(f"SELECT COUNT(*) AS n FROM {tbl}")["n"] != 0
    }
    assert not non_empty, f"Tables not wiped to 0 rows after reset-user-data: {non_empty}"

    # 5) Verify user directories are cleaned
    vdir = config.vault_dir()
    vault_leftovers = [p.name for p in vdir.iterdir() if not p.name.startswith(".obsidian")] if vdir.exists() else []
    assert vault_leftovers == []
    for dname in ("media_uploads", "downloaded_kbs", "workspace", "tool_outputs", "memories"):
        dpath = config.data_dir() / dname
        leftovers = list(dpath.iterdir()) if dpath.exists() else []
        assert leftovers == [], f"Directory {dname} not cleared: {leftovers}"

    # 6) Verify models, task_routes, and stored API keys are intact
    models_after = {m["id"]: m for m in registry.list_models()}
    assert model_id in models_after
    assert models_after[model_id]["has_key"] is True
    assert registry.get_api_key(model_id) == "sk-keep-secret-999"
    assert registry.get_routes().get("chat") == model_id

    prefs_after = client.get("/api/system/preferences").json()
    assert prefs_after["profile"]["onboarded"] is False
    assert prefs_after["profile"]["display_name"] == ""


