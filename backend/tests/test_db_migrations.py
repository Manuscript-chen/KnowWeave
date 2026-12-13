"""TDD tests for Ticket 03: centralized SQLite PRAGMA user_version migrations."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from app import db
from app.harness.code_runner import _run_sql_sandbox


PERMANENT_TABLES = {
    "settings",
    "models",
    "task_routes",
    "notes",
    "note_links",
    "notes_fts",
    "note_embeddings",
    "knowledge_bases",
    "documents",
    "chunks",
    "chunks_fts",
    "concepts",
    "concept_links",
    "concept_notes",
    "summaries",
    "learner",
    "bandit_arms",
    "review_cards",
    "review_logs",
    "goals",
    "plans",
    "parking",
    "question_sets",
    "questions",
    "attempts",
    "wrong_book",
    "sessions",
    "messages",
    "messages_fts",
    "drafts",
    "memory_items",
    "memory_votes",
    "eval_runs",
    "personas",
    "templates",
    "skills",
    "hooks",
    "tool_policies",
    "custom_tools",
    "plugins",
    "traces",
    "run_checkpoints",
    "media_lessons",
    "study_drafts",
    "profile_snapshots",
    "store_question_translations",
    "concept_behavior_events",
    "sync_accounts",
    "sync_tokens",
    "sync_snapshots",
    "sync_pre_restore_snapshots",
    "sync_devices",
}

SANDBOX_ONLY_TABLES = {"students", "courses", "scores"}


@pytest.fixture()
def isolated_kw_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "isolated_data"
    vault_dir = tmp_path / "isolated_vault"
    data_dir.mkdir(parents=True, exist_ok=True)
    vault_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("KW_DATA", str(data_dir))
    monkeypatch.setenv("KW_VAULT", str(vault_dir))
    monkeypatch.setenv("KW_TESTING", "1")
    db.reset_connection()
    yield data_dir, vault_dir
    db.reset_connection()


def test_fresh_db_initializes_user_version_all_permanent_tables_and_excludes_sandbox(
    isolated_kw_env,
):
    c = db.conn()
    user_version = c.execute("PRAGMA user_version").fetchone()[0]
    assert user_version >= 2

    qc_rows = [r[0] for r in c.execute("PRAGMA quick_check").fetchall()]
    assert qc_rows == ["ok"]

    tables = {
        r[0]
        for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    missing = sorted(PERMANENT_TABLES - tables)
    assert not missing, f"Missing permanent tables: {missing}"
    assert not (tables & SANDBOX_ONLY_TABLES)

    # Verify key indexes from peripheral tables exist
    indexes = {
        r[0]
        for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
    }
    assert "idx_cbe_concept" in indexes
    assert "idx_store_qtrans_pack" in indexes
    assert "idx_run_checkpoints_run" in indexes

    # Running SQL practice sandbox must remain isolated in :memory:
    sandbox_res = _run_sql_sandbox("SELECT COUNT(*) AS n FROM students;")
    assert sandbox_res["ok"] is True
    assert sandbox_res["sql_rows"] == [{"n": 4}]

    tables_after_sandbox = {
        r[0]
        for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert not (tables_after_sandbox & SANDBOX_ONLY_TABLES)


def _create_legacy_v0_db(db_file: Path) -> None:
    raw = sqlite3.connect(str(db_file))
    try:
        raw.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        raw.execute(
            "CREATE TABLE models (id TEXT PRIMARY KEY, name TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL)"
        )
        raw.execute(
            "CREATE TABLE notes (path TEXT PRIMARY KEY, title TEXT, mtime REAL, size INTEGER, hash TEXT, "
            "frontmatter TEXT, tags TEXT, headings TEXT, aliases TEXT, blocks TEXT, status TEXT, mastery REAL, origin TEXT, updated TEXT)"
        )
        raw.execute(
            "CREATE TABLE concepts (id TEXT PRIMARY KEY, name TEXT NOT NULL, subject TEXT, kind TEXT DEFAULT 'concept', "
            "summary TEXT, aliases TEXT, embedding BLOB, status TEXT DEFAULT 'new', mastery REAL DEFAULT 0, "
            "importance REAL DEFAULT 0, note_path TEXT, created TEXT, updated TEXT)"
        )
        raw.execute(
            "CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, mode TEXT DEFAULT 'chat', persona_id TEXT, "
            "model_id TEXT, memory_strategy TEXT, kb_ids TEXT, topic TEXT, settings TEXT, created TEXT, updated TEXT, "
            "archived INTEGER DEFAULT 0, pinned INTEGER DEFAULT 0, ended INTEGER DEFAULT 0, summary TEXT, meta TEXT)"
        )
        raw.execute(
            "CREATE TABLE messages (id TEXT PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, tool_calls TEXT, "
            "tool_call_id TEXT, name TEXT, created TEXT, tokens_in INTEGER, tokens_out INTEGER, meta TEXT, parent_id TEXT, hidden INTEGER DEFAULT 0)"
        )
        # Legacy skills table before last_used/use_count/status/origin were added
        raw.execute(
            "CREATE TABLE skills (id TEXT PRIMARY KEY, name TEXT, description TEXT, instructions TEXT, "
            "tools TEXT, trigger TEXT, enabled INTEGER DEFAULT 1, builtin INTEGER DEFAULT 0, created TEXT)"
        )
        raw.execute("INSERT INTO settings(key, value) VALUES ('legacy_flag', '\"keep_me\"')")
        raw.execute("INSERT INTO models(id, name, provider, model) VALUES ('m1', 'LegacyModel', 'mock', 'mock-1')")
        raw.execute(
            "INSERT INTO notes(path, title, status, mastery, origin, updated) VALUES "
            "('cs/algo.md', 'Algorithms', 'learning', 0.5, 'user', '2026-01-01T00:00:00+00:00')"
        )
        raw.execute(
            "INSERT INTO concepts(id, name, subject, status, mastery) VALUES ('c1', 'Binary Search', 'CS', 'learning', 0.6)"
        )
        raw.execute(
            "INSERT INTO sessions(id, title, mode, settings, meta) VALUES ('s1', 'Legacy Session', 'chat', '{}', '{}')"
        )
        raw.execute(
            "INSERT INTO messages(id, session_id, role, content, created, hidden) VALUES "
            "('msg1', 's1', 'user', 'Explain binary search invariants', '2026-01-01T00:00:01+00:00', 0)"
        )
        raw.execute(
            "INSERT INTO skills(id, name, description, instructions, tools, trigger, enabled, builtin, created) VALUES "
            "('sk_builtin', 'TutorSkill', 'desc', 'inst', '[]', '', 1, 1, '2026-01-01T00:00:00+00:00')"
        )
        raw.execute("PRAGMA user_version = 0")
        raw.commit()
    finally:
        raw.close()


def test_legacy_v0_db_migrates_atomically_idempotently_and_preserves_rows(
    isolated_kw_env,
):
    data_dir, _ = isolated_kw_env
    db_file = data_dir / "kw.sqlite"
    _create_legacy_v0_db(db_file)

    # First startup: v0 -> latest
    c1 = db.conn()
    uv1 = c1.execute("PRAGMA user_version").fetchone()[0]
    assert uv1 >= 2
    assert uv1 == db.LATEST_SCHEMA_VERSION
    assert [r[0] for r in c1.execute("PRAGMA quick_check").fetchall()] == ["ok"]

    tables1 = {
        r[0]
        for r in c1.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert not (PERMANENT_TABLES - tables1)
    assert not (tables1 & SANDBOX_ONLY_TABLES)

    # Verify 100% row preservation + legacy column upgrade + FTS5 backfill
    assert db.get_setting("legacy_flag") == "keep_me"
    assert db.q1("SELECT name FROM models WHERE id='m1'")["name"] == "LegacyModel"
    assert db.q1("SELECT title FROM notes WHERE path='cs/algo.md'")["title"] == "Algorithms"
    assert db.q1("SELECT name FROM concepts WHERE id='c1'")["name"] == "Binary Search"
    sk = db.q1("SELECT origin, status, use_count FROM skills WHERE id='sk_builtin'")
    assert sk == {"origin": "builtin", "status": "active", "use_count": 0}
    fts_row = db.q1("SELECT msg_id FROM messages_fts WHERE msg_id='msg1'")
    assert fts_row == {"msg_id": "msg1"}

    # Insert peripheral data before second startup
    db.insert(
        "study_drafts",
        {
            "id": "dr1",
            "kind": "note",
            "title": "Draft 1",
            "payload_json": "{}",
            "status": "pending",
            "created": "2026-01-02T00:00:00+00:00",
            "updated": "2026-01-02T00:00:00+00:00",
        },
    )

    # Second startup: idempotent no-op
    db.reset_connection()
    c2 = db.conn()
    uv2 = c2.execute("PRAGMA user_version").fetchone()[0]
    assert uv2 == uv1
    assert [r[0] for r in c2.execute("PRAGMA quick_check").fetchall()] == ["ok"]
    assert db.get_setting("legacy_flag") == "keep_me"
    assert db.q1("SELECT title FROM study_drafts WHERE id='dr1'")["title"] == "Draft 1"


def test_v0_with_existing_peripheral_tables_and_transitional_helpers_compatible(
    isolated_kw_env,
):
    from app.api import learn as api_learn
    from app.api import media as api_media
    from app.api import sync as api_sync
    from app.graph import graph as mod_graph
    from app.harness import checkpoints as mod_cp
    from app.store import catalog_store as mod_store

    data_dir, _ = isolated_kw_env
    db_file = data_dir / "kw.sqlite"
    _create_legacy_v0_db(db_file)

    # Simulate a v0.4.0 DB that already ran peripheral _ensure_* helpers and stored rows
    raw = sqlite3.connect(str(db_file))
    try:
        raw.execute(
            "CREATE TABLE media_lessons (id TEXT PRIMARY KEY, title TEXT NOT NULL, "
            "source_type TEXT NOT NULL DEFAULT 'local_video', media_filename TEXT DEFAULT '', "
            "mime_type TEXT DEFAULT '', source_url TEXT DEFAULT '', duration_sec REAL DEFAULT 0, "
            "transcript_json TEXT DEFAULT '[]', chapters_json TEXT DEFAULT '[]', "
            "notes_markdown TEXT DEFAULT '', notes_path TEXT DEFAULT '', mindmap_mermaid TEXT DEFAULT '', "
            "slides_json TEXT DEFAULT '[]', created TEXT NOT NULL, updated TEXT NOT NULL)"
        )
        raw.execute(
            "INSERT INTO media_lessons (id, title, created, updated) VALUES "
            "('ml_old', 'Legacy Course', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
        )
        raw.execute("PRAGMA user_version = 0")
        raw.commit()
    finally:
        raw.close()

    c = db.conn()
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.LATEST_SCHEMA_VERSION
    assert [r[0] for r in c.execute("PRAGMA quick_check").fetchall()] == ["ok"]
    assert db.q1("SELECT title FROM media_lessons WHERE id='ml_old'")["title"] == "Legacy Course"

    # Transitional compatibility: existing peripheral helpers still execute cleanly
    api_learn._ensure_p1_tables()
    api_media._ensure_media_tables()
    api_sync._ensure_sync_tables()
    mod_graph._ensure_behavior_events_table()
    mod_cp.ensure_table()
    mod_store._ensure_translation_table()

    # Confirm second run skips migrations when user_version >= LATEST_SCHEMA_VERSION
    assert db.apply_migrations(c) == db.LATEST_SCHEMA_VERSION


def test_mid_migration_failure_rolls_back_atomically_keeping_user_version_zero(
    isolated_kw_env, monkeypatch: pytest.MonkeyPatch
):
    data_dir, _ = isolated_kw_env
    db_file = data_dir / "kw.sqlite"
    _create_legacy_v0_db(db_file)

    broken_migrations = [
        (1, list(db.MIGRATIONS[0][1])),
        (
            2,
            list(db.MIGRATIONS[1][1])
            + [
                "CREATE TABLE should_not_exist (id TEXT PRIMARY KEY)",
                "THIS IS INVALID SQL TO FORCE ROLLBACK",
            ],
        ),
    ]
    monkeypatch.setattr(db, "MIGRATIONS", broken_migrations)

    with pytest.raises(sqlite3.OperationalError):
        db.conn()

    # Verify rollback left user_version == 0, zero partial v2 tables, and legacy rows intact
    check = sqlite3.connect(str(db_file))
    try:
        assert check.execute("PRAGMA user_version").fetchone()[0] == 0
        tbls = {
            r[0]
            for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert "should_not_exist" not in tbls
        assert "media_lessons" not in tbls
        assert check.execute("SELECT value FROM settings WHERE key='legacy_flag'").fetchone()[0] == '"keep_me"'
        assert check.execute("SELECT title FROM notes WHERE path='cs/algo.md'").fetchone()[0] == "Algorithms"
    finally:
        check.close()

