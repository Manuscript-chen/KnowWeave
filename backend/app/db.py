"""SQLite 数据层：连接、迁移（全部表结构）、通用查询助手。

约定：
- 所有 JSON 字段存 TEXT，使用 config.dumps / config.loads。
- 向量存 BLOB（float32 小端），使用 util.vec.to_blob / from_blob。
- 时间统一为 ISO 字符串（UTC），使用 now()。
- id 统一用 new_id()（12 位 hex）。
"""
from __future__ import annotations

import logging
import sqlite3
import os
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterable

from . import config
from .errors import DomainRuntimeError

log = logging.getLogger("kw.db")

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_conn_path: str | None = None
_conn_key: object = object()  # 打开连接时的 KW_DATA 环境变量值（快速路径判定用）

_V1_STATEMENTS: list[str] = [
    "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)",
    # ---------- 模型与路由 ----------
    """CREATE TABLE IF NOT EXISTS models (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, provider TEXT NOT NULL,
  base_url TEXT, model TEXT NOT NULL, context_window INTEGER DEFAULT 32000, max_output INTEGER DEFAULT 4096,
  supports_tools INTEGER DEFAULT 1, supports_vision INTEGER DEFAULT 0, supports_cache INTEGER DEFAULT 0,
  price_in REAL DEFAULT 0, price_out REAL DEFAULT 0, extra TEXT, enabled INTEGER DEFAULT 1, created TEXT)""",
    "CREATE TABLE IF NOT EXISTS task_routes (task TEXT PRIMARY KEY, model_id TEXT)",
    # ---------- 笔记库索引（真相来源是 Markdown 文件） ----------
    """CREATE TABLE IF NOT EXISTS notes (
  path TEXT PRIMARY KEY, title TEXT, mtime REAL, size INTEGER, hash TEXT,
  frontmatter TEXT, tags TEXT, headings TEXT, aliases TEXT, blocks TEXT,
  status TEXT, mastery REAL, origin TEXT, updated TEXT)""",
    """CREATE TABLE IF NOT EXISTS note_links (
  src TEXT, target TEXT, dst_path TEXT, kind TEXT, anchor TEXT, alias TEXT, line INTEGER)""",
    "CREATE INDEX IF NOT EXISTS idx_note_links_src ON note_links(src)",
    "CREATE INDEX IF NOT EXISTS idx_note_links_dst ON note_links(dst_path)",
    "CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(path UNINDEXED, title, body, tokenize='trigram')",
    "CREATE TABLE IF NOT EXISTS note_embeddings (path TEXT PRIMARY KEY, hash TEXT, embedding BLOB)",
    # ---------- 知识库 RAG ----------
    """CREATE TABLE IF NOT EXISTS knowledge_bases (
  id TEXT PRIMARY KEY, name TEXT, description TEXT, allow_cloud INTEGER DEFAULT 1,
  contextual INTEGER DEFAULT 0, chunk_size INTEGER DEFAULT 600, created TEXT, meta TEXT)""",
    """CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, kb_id TEXT, title TEXT, source TEXT, mime TEXT, added TEXT, chars INTEGER, meta TEXT)""",
    """CREATE TABLE IF NOT EXISTS chunks (
  id TEXT PRIMARY KEY, kb_id TEXT, doc_id TEXT, ord INTEGER, text TEXT, context TEXT, page INTEGER,
  embedding BLOB, meta TEXT)""",
    "CREATE INDEX IF NOT EXISTS idx_chunks_kb ON chunks(kb_id)",
    "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(chunk_id UNINDEXED, kb_id UNINDEXED, text, tokenize='trigram')",
    # ---------- 知识网 ----------
    """CREATE TABLE IF NOT EXISTS concepts (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, subject TEXT, kind TEXT DEFAULT 'concept',
  summary TEXT, aliases TEXT, embedding BLOB, status TEXT DEFAULT 'new',
  mastery REAL DEFAULT 0, importance REAL DEFAULT 0, note_path TEXT,
  source_origin TEXT DEFAULT 'legacy', created TEXT, updated TEXT)""",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_concepts_name ON concepts(name, subject)",
    """CREATE TABLE IF NOT EXISTS concept_links (
  id TEXT PRIMARY KEY, src TEXT, dst TEXT, type TEXT,
  reason TEXT, confirmed INTEGER DEFAULT 0, origin TEXT, confidence REAL DEFAULT 0.5,
  valid_from TEXT, valid_to TEXT, created TEXT)""",
    "CREATE INDEX IF NOT EXISTS idx_clinks_src ON concept_links(src)",
    "CREATE INDEX IF NOT EXISTS idx_clinks_dst ON concept_links(dst)",
    """CREATE TABLE IF NOT EXISTS summaries (
  id TEXT PRIMARY KEY, level INTEGER, key TEXT, title TEXT, text TEXT, members TEXT, hash TEXT, updated TEXT)""",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_summaries_key ON summaries(level, key)",
    # ---------- 学习者 ----------
    "CREATE TABLE IF NOT EXISTS learner (key TEXT PRIMARY KEY, value TEXT)",
    """CREATE TABLE IF NOT EXISTS bandit_arms (
  id TEXT PRIMARY KEY, subject TEXT, strategy TEXT, alpha REAL DEFAULT 1, beta REAL DEFAULT 1, pulls INTEGER DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS review_cards (
  id TEXT PRIMARY KEY, kind TEXT, ref_id TEXT, front TEXT, back TEXT,
  stability REAL DEFAULT 0, difficulty REAL DEFAULT 0, due TEXT, last_review TEXT,
  reps INTEGER DEFAULT 0, lapses INTEGER DEFAULT 0, state TEXT DEFAULT 'new', created TEXT)""",
    "CREATE TABLE IF NOT EXISTS review_logs (id TEXT PRIMARY KEY, card_id TEXT, rating INTEGER, elapsed_days REAL, created TEXT)",
    "CREATE TABLE IF NOT EXISTS goals (id TEXT PRIMARY KEY, title TEXT, target_date TEXT, daily_minutes INTEGER, concepts TEXT, active INTEGER DEFAULT 1, created TEXT)",
    "CREATE TABLE IF NOT EXISTS plans (date TEXT PRIMARY KEY, payload TEXT, created TEXT)",
    "CREATE TABLE IF NOT EXISTS parking (id TEXT PRIMARY KEY, session_id TEXT, name TEXT, reason TEXT, created TEXT, done INTEGER DEFAULT 0)",
    # ---------- 题库 ----------
    "CREATE TABLE IF NOT EXISTS question_sets (id TEXT PRIMARY KEY, name TEXT, source TEXT, description TEXT, created TEXT, meta TEXT)",
    """CREATE TABLE IF NOT EXISTS questions (
  id TEXT PRIMARY KEY, set_id TEXT, stem TEXT, qtype TEXT, options TEXT, answer TEXT, explanation TEXT,
  concepts TEXT, difficulty REAL DEFAULT 0.5, source TEXT, source_url TEXT, verified INTEGER DEFAULT 0, created TEXT)""",
    """CREATE TABLE IF NOT EXISTS attempts (
  id TEXT PRIMARY KEY, question_id TEXT, session_id TEXT, answer TEXT, correct INTEGER, score REAL,
  feedback TEXT, cause TEXT, created TEXT)""",
    """CREATE TABLE IF NOT EXISTS wrong_book (
  question_id TEXT PRIMARY KEY, cause TEXT, count INTEGER DEFAULT 1, last_wrong TEXT, card_id TEXT,
  graduated INTEGER DEFAULT 0, streak INTEGER DEFAULT 0, analysis TEXT)""",
    # ---------- 会话 / 消息 / 草稿 ----------
    """CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, title TEXT, mode TEXT DEFAULT 'chat',
  persona_id TEXT, model_id TEXT, memory_strategy TEXT, kb_ids TEXT, topic TEXT, settings TEXT,
  created TEXT, updated TEXT, archived INTEGER DEFAULT 0, pinned INTEGER DEFAULT 0, ended INTEGER DEFAULT 0,
  summary TEXT, meta TEXT)""",
    """CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, tool_calls TEXT, tool_call_id TEXT, name TEXT,
  created TEXT, tokens_in INTEGER, tokens_out INTEGER, meta TEXT, parent_id TEXT, hidden INTEGER DEFAULT 0)""",
    "CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, created)",
    "CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(msg_id UNINDEXED, session_id UNINDEXED, role UNINDEXED, content, tokenize='trigram')",
    """CREATE TABLE IF NOT EXISTS drafts (
  id TEXT PRIMARY KEY, session_id TEXT, kind TEXT, payload TEXT, status TEXT DEFAULT 'pending', created TEXT)""",
    # ---------- 记忆 ----------
    """CREATE TABLE IF NOT EXISTS memory_items (
  id TEXT PRIMARY KEY, strategy TEXT, kind TEXT, key TEXT, content TEXT, meta TEXT, embedding BLOB,
  importance REAL DEFAULT 0.5, valid_from TEXT, valid_to TEXT, session_id TEXT, created TEXT, updated TEXT, accessed TEXT)""",
    "CREATE INDEX IF NOT EXISTS idx_memory_strategy ON memory_items(strategy, kind)",
    "CREATE TABLE IF NOT EXISTS memory_votes (id TEXT PRIMARY KEY, question TEXT, a TEXT, b TEXT, winner TEXT, created TEXT)",
    "CREATE TABLE IF NOT EXISTS eval_runs (id TEXT PRIMARY KEY, kind TEXT, config TEXT, result TEXT, status TEXT, created TEXT)",
    # ---------- Harness：人格 / 模板 / 技能 / 钩子 / 工具权限 / 追踪 ----------
    "CREATE TABLE IF NOT EXISTS personas (id TEXT PRIMARY KEY, name TEXT, description TEXT, system_prompt TEXT, settings TEXT, builtin INTEGER DEFAULT 0, created TEXT)",
    "CREATE TABLE IF NOT EXISTS templates (id TEXT PRIMARY KEY, kind TEXT, name TEXT, body TEXT, builtin INTEGER DEFAULT 0, created TEXT)",
    """CREATE TABLE IF NOT EXISTS skills (
  id TEXT PRIMARY KEY, name TEXT, description TEXT, instructions TEXT, tools TEXT, trigger TEXT,
  enabled INTEGER DEFAULT 1, builtin INTEGER DEFAULT 0, created TEXT,
  last_used TEXT, use_count INTEGER DEFAULT 0, status TEXT DEFAULT 'active', origin TEXT DEFAULT 'user')""",
    "CREATE TABLE IF NOT EXISTS hooks (id TEXT PRIMARY KEY, event TEXT, action TEXT, config TEXT, enabled INTEGER DEFAULT 1, ord INTEGER DEFAULT 0, created TEXT)",
    "CREATE TABLE IF NOT EXISTS tool_policies (tool TEXT PRIMARY KEY, policy TEXT)",
    """CREATE TABLE IF NOT EXISTS custom_tools (
  name TEXT PRIMARY KEY, description TEXT, category TEXT DEFAULT 'custom', kind TEXT DEFAULT 'sympy',
  parameters TEXT, definition TEXT, enabled INTEGER DEFAULT 1, created TEXT)""",
    """CREATE TABLE IF NOT EXISTS plugins (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, version TEXT DEFAULT '1.0.0', author TEXT DEFAULT 'KnowWeave',
  symbol TEXT DEFAULT '⊕', description TEXT, manifest TEXT, config TEXT,
  enabled INTEGER DEFAULT 1, builtin INTEGER DEFAULT 0, created TEXT)""",
    """CREATE TABLE IF NOT EXISTS traces (
  id TEXT PRIMARY KEY, session_id TEXT, run_id TEXT, kind TEXT, name TEXT, input TEXT, output TEXT,
  model_id TEXT, tokens_in INTEGER, tokens_out INTEGER, tokens_cached INTEGER, cost REAL, latency_ms INTEGER, error TEXT, created TEXT)""",
    "CREATE INDEX IF NOT EXISTS idx_traces_session ON traces(session_id, created)",
    # ---------- 性能索引 ----------
    "CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id)",
    "CREATE INDEX IF NOT EXISTS idx_documents_kb ON documents(kb_id)",
    "CREATE INDEX IF NOT EXISTS idx_questions_set ON questions(set_id)",
    "CREATE INDEX IF NOT EXISTS idx_attempts_question ON attempts(question_id)",
    "CREATE INDEX IF NOT EXISTS idx_review_logs_card ON review_logs(card_id)",
    "CREATE INDEX IF NOT EXISTS idx_review_cards_due ON review_cards(due)",
    "CREATE INDEX IF NOT EXISTS idx_concepts_note ON concepts(note_path)",
    "CREATE INDEX IF NOT EXISTS idx_concepts_subject ON concepts(subject)",
    # ---------- 单轮写操作快照回滚 ----------
    """CREATE TABLE IF NOT EXISTS run_checkpoints (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL, session_id TEXT, kind TEXT NOT NULL,
  path TEXT NOT NULL, existed INTEGER DEFAULT 0, before_content TEXT, tool_name TEXT,
  reverted INTEGER DEFAULT 0, created TEXT)""",
    "CREATE INDEX IF NOT EXISTS idx_run_checkpoints_run ON run_checkpoints(run_id)",
]

_V2_STATEMENTS: list[str] = [
    # ---------- 网课伴学 ----------
    """CREATE TABLE IF NOT EXISTS media_lessons (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  source_type TEXT NOT NULL DEFAULT 'local_video',
  media_filename TEXT DEFAULT '',
  mime_type TEXT DEFAULT '',
  source_url TEXT DEFAULT '',
  duration_sec REAL DEFAULT 0,
  transcript_json TEXT DEFAULT '[]',
  chapters_json TEXT DEFAULT '[]',
  notes_markdown TEXT DEFAULT '',
  notes_path TEXT DEFAULT '',
  mindmap_mermaid TEXT DEFAULT '',
  slides_json TEXT DEFAULT '[]',
  qa_history_json TEXT DEFAULT '[]',
  tags_json TEXT DEFAULT '[]',
  playback_sec REAL DEFAULT 0,
  completed_chapters_json TEXT DEFAULT '[]',
  created TEXT NOT NULL,
  updated TEXT NOT NULL)""",
    # ---------- 学习草稿箱与画像快照 ----------
    """CREATE TABLE IF NOT EXISTS study_drafts (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  source_type TEXT DEFAULT '',
  source_ref TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending',
  created TEXT NOT NULL,
  updated TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS idx_study_drafts_status ON study_drafts(status, updated)",
    """CREATE TABLE IF NOT EXISTS profile_snapshots (
  id TEXT PRIMARY KEY,
  reason TEXT DEFAULT '',
  profile_json TEXT NOT NULL,
  created TEXT NOT NULL)""",
    # ---------- 资料商城题目译文缓存 ----------
    """CREATE TABLE IF NOT EXISTS store_question_translations (
  cache_key TEXT PRIMARY KEY,
  pack_id TEXT NOT NULL,
  question_id TEXT NOT NULL,
  source_hash TEXT NOT NULL,
  target_lang TEXT NOT NULL,
  stem TEXT NOT NULL,
  options TEXT NOT NULL,
  explanation TEXT NOT NULL,
  model_id TEXT NOT NULL DEFAULT '',
  mock_fallback INTEGER NOT NULL DEFAULT 0,
  created TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS idx_store_qtrans_pack ON store_question_translations(pack_id, target_lang)",
    # ---------- 知识网概念行为事件 ----------
    """CREATE TABLE IF NOT EXISTS concept_behavior_events (
  id TEXT PRIMARY KEY,
  concept_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  payload TEXT DEFAULT '{}',
  created TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS idx_cbe_concept ON concept_behavior_events(concept_id, created)",
    # ---------- 跨端互联与云同步 ----------
    """CREATE TABLE IF NOT EXISTS sync_accounts (
  id TEXT PRIMARY KEY,
  username TEXT UNIQUE NOT NULL,
  pwd_salt TEXT NOT NULL,
  pwd_hash TEXT NOT NULL,
  created TEXT NOT NULL,
  updated TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS sync_tokens (
  token_hash TEXT PRIMARY KEY,
  account_id TEXT NOT NULL,
  device_name TEXT,
  created TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS sync_snapshots (
  account_id TEXT PRIMARY KEY,
  revision INTEGER NOT NULL DEFAULT 1,
  bundle_json TEXT NOT NULL,
  updated TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS sync_pre_restore_snapshots (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  counts_json TEXT NOT NULL,
  bundle_json TEXT NOT NULL,
  created TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS sync_devices (
  device_id TEXT PRIMARY KEY,
  device_name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT '手机端',
  token_hash TEXT NOT NULL,
  created TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  revoked INTEGER NOT NULL DEFAULT 0)""",
    "CREATE INDEX IF NOT EXISTS idx_sync_devices_token ON sync_devices(token_hash)",
]

_V3_STATEMENTS: list[str] = [
    # ---------- 知识网 · 概念与笔记多对多映射（Tag 驱动） ----------
    """CREATE TABLE IF NOT EXISTS concept_notes (
  concept_id TEXT NOT NULL,
  note_path TEXT NOT NULL,
  tag_name TEXT DEFAULT '',
  created TEXT NOT NULL,
  PRIMARY KEY (concept_id, note_path))""",
    "CREATE INDEX IF NOT EXISTS idx_concept_notes_path ON concept_notes(note_path)",
    "CREATE INDEX IF NOT EXISTS idx_concept_notes_tag ON concept_notes(tag_name)",
]

_V4_STATEMENTS: list[str] = []

MIGRATIONS: list[tuple[int, list[str]]] = [
    (1, _V1_STATEMENTS),
    (2, _V2_STATEMENTS),
    (3, _V3_STATEMENTS),
    (4, _V4_STATEMENTS),
]
LATEST_SCHEMA_VERSION: int = MIGRATIONS[-1][0]

SCHEMA = "\n".join(
    stmt.rstrip().rstrip(";") + ";"
    for _, stmts in MIGRATIONS
    for stmt in stmts
)


def now() -> str:
    return config.utc_now().isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def _migrate_legacy_data(c: sqlite3.Connection) -> None:
    """在原子迁移事务内为存量 user_version=0 数据库补齐技能生命周期列与历史对话 FTS5 索引。"""
    cols = {row[1] for row in c.execute("PRAGMA table_info(skills)").fetchall()}
    if cols:
        if "last_used" not in cols:
            c.execute("ALTER TABLE skills ADD COLUMN last_used TEXT")
        if "use_count" not in cols:
            c.execute("ALTER TABLE skills ADD COLUMN use_count INTEGER DEFAULT 0")
        if "status" not in cols:
            c.execute("ALTER TABLE skills ADD COLUMN status TEXT DEFAULT 'active'")
        if "origin" not in cols:
            c.execute("ALTER TABLE skills ADD COLUMN origin TEXT DEFAULT 'user'")
        c.execute("UPDATE skills SET origin='builtin' WHERE builtin=1 AND (origin IS NULL OR origin='user')")
        c.execute("UPDATE skills SET status='active' WHERE status IS NULL OR status=''")

    fts_has = c.execute("SELECT 1 FROM messages_fts LIMIT 1").fetchone()
    if fts_has is None:
        rows = c.execute(
            "SELECT id, session_id, role, content FROM messages "
            "WHERE hidden=0 AND role IN ('user','assistant') AND content IS NOT NULL AND length(trim(content)) > 0"
        ).fetchall()
        if rows:
            c.executemany(
                "INSERT INTO messages_fts (msg_id, session_id, role, content) VALUES (?, ?, ?, ?)",
                [(r[0], r[1], r[2], str(r[3])[:8000]) for r in rows],
            )


def _migrate_v3_data(c: sqlite3.Connection) -> None:
    """在原子迁移事务内为存量数据库补齐 concepts.source_origin 列，并将历史 note_path 回填进 concept_notes 多对多表。"""
    cols = {row[1] for row in c.execute("PRAGMA table_info(concepts)").fetchall()}
    if cols and "source_origin" not in cols:
        c.execute("ALTER TABLE concepts ADD COLUMN source_origin TEXT DEFAULT 'legacy'")
    c.execute(
        "INSERT OR IGNORE INTO concept_notes (concept_id, note_path, tag_name, created) "
        "SELECT id, note_path, name, COALESCE(created, ?) FROM concepts "
        "WHERE note_path IS NOT NULL AND trim(note_path) != ''",
        (now(),),
    )


def _migrate_v4_data(c: sqlite3.Connection) -> None:
    """在原子迁移事务内为存量 media_lessons 补齐问答持久化、知识标签、播放进度与章节完成度列。"""
    cols = {row[1] for row in c.execute("PRAGMA table_info(media_lessons)").fetchall()}
    if not cols:
        return
    if "qa_history_json" not in cols:
        c.execute("ALTER TABLE media_lessons ADD COLUMN qa_history_json TEXT DEFAULT '[]'")
    if "tags_json" not in cols:
        c.execute("ALTER TABLE media_lessons ADD COLUMN tags_json TEXT DEFAULT '[]'")
    if "playback_sec" not in cols:
        c.execute("ALTER TABLE media_lessons ADD COLUMN playback_sec REAL DEFAULT 0")
    if "completed_chapters_json" not in cols:
        c.execute("ALTER TABLE media_lessons ADD COLUMN completed_chapters_json TEXT DEFAULT '[]'")


_PERF_INDEX_STATEMENTS: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_notes_lower_path ON notes(lower(path))",
    "CREATE INDEX IF NOT EXISTS idx_concepts_lower_note ON concepts(lower(note_path))",
    "CREATE INDEX IF NOT EXISTS idx_concepts_lower_name ON concepts(lower(name))",
    "CREATE INDEX IF NOT EXISTS idx_sessions_arch_updated ON sessions(archived, updated)",
    "CREATE INDEX IF NOT EXISTS idx_wrong_book_grad ON wrong_book(graduated, last_wrong)",
)


def _ensure_perf_indexes(c: sqlite3.Connection) -> None:
    """幂等补齐高频大小写无关路径、概念名称与会话列表索引（不改动 user_version 契约）。"""
    for stmt in _PERF_INDEX_STATEMENTS:
        c.execute(stmt)


def apply_migrations(c: sqlite3.Connection) -> int:
    """基于 PRAGMA user_version 执行单事务原子增量迁移，并在迁移后校验 quick_check。"""
    cur_ver = int(c.execute("PRAGMA user_version").fetchone()[0])
    latest = MIGRATIONS[-1][0] if MIGRATIONS else 0
    if cur_ver >= latest:
        _ensure_perf_indexes(c)
        return cur_ver

    nested = bool(getattr(c, "in_transaction", False))
    if nested:
        c.execute("SAVEPOINT kw_migrate_sp")
    else:
        c.execute("BEGIN IMMEDIATE")

    applied_any = False
    try:
        for target_ver, stmts in MIGRATIONS:
            if cur_ver >= target_ver:
                continue
            for stmt in stmts:
                c.execute(stmt)
            if target_ver == 2:
                _migrate_legacy_data(c)
            elif target_ver == 3:
                _migrate_v3_data(c)
            elif target_ver == 4:
                _migrate_v4_data(c)
            c.execute(f"PRAGMA user_version = {int(target_ver)}")
            cur_ver = int(target_ver)
            applied_any = True
        _ensure_perf_indexes(c)
        if nested:
            c.execute("RELEASE SAVEPOINT kw_migrate_sp")
        else:
            c.execute("COMMIT")
    except Exception:
        try:
            if nested:
                if getattr(c, "in_transaction", False):
                    c.execute("ROLLBACK TO SAVEPOINT kw_migrate_sp")
                    c.execute("RELEASE SAVEPOINT kw_migrate_sp")
            elif getattr(c, "in_transaction", False):
                c.execute("ROLLBACK")
        except sqlite3.Error:
            log.warning("SQLite migration rollback failed", exc_info=True)
        raise

    if applied_any:
        qc = [str(r[0]) for r in c.execute("PRAGMA quick_check").fetchall()]
        if qc != ["ok"]:
            raise DomainRuntimeError(
                "ERR_DB_INTEGRITY_FAILED",
                status_code=500,
                params={"detail": str(qc)},
                detail=f"SQLite quick_check failed after migration: {qc}",
            )
    return cur_ver


def conn() -> sqlite3.Connection:
    global _conn, _conn_path, _conn_key
    # 快速路径：在 _lock 保护下检查 KW_DATA 缓存键，杜绝并发 reset_connection 竞态，同时避免热路径重复 mkdir。
    with _lock:
        key = os.environ.get("KW_DATA")
        if _conn is not None and key == _conn_key:
            return _conn
        path = str(config.db_path())
        if _conn is None or _conn_path != path:
            if _conn is not None:
                _conn.close()
            candidate = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            try:
                candidate.row_factory = sqlite3.Row
                candidate.execute("PRAGMA journal_mode=WAL")
                candidate.execute("PRAGMA busy_timeout=5000")
                candidate.execute("PRAGMA synchronous=NORMAL")
                candidate.execute("PRAGMA temp_store=MEMORY")
                candidate.execute("PRAGMA cache_size=-32000")
                candidate.execute("PRAGMA mmap_size=134217728")
                candidate.execute("PRAGMA foreign_keys=OFF")
                apply_migrations(candidate)
            except Exception:
                candidate.close()
                raise
            _conn = candidate
            _conn_path = path
        _conn_key = key
        return _conn


def _migrate_schema(c: sqlite3.Connection) -> None:
    """向后兼容别名：委托给基于 PRAGMA user_version 的 apply_migrations。"""
    apply_migrations(c)


def reset_connection() -> None:
    """测试用：关闭连接，下次访问时按当前 KW_DATA 重新打开。"""
    global _conn, _conn_path, _conn_key
    with _lock:
        _conn_key = object()
        if _conn is not None:
            _conn.close()
        _conn = None
        _conn_path = None


def q(sql: str, params: Iterable[Any] = ()) -> list[dict]:
    with _lock:
        cur = conn().execute(sql, tuple(params))
        return [dict(r) for r in cur.fetchall()]


def q1(sql: str, params: Iterable[Any] = ()) -> dict | None:
    rows = q(sql, params)
    return rows[0] if rows else None


def exec(sql: str, params: Iterable[Any] = ()) -> int:
    with _lock:
        cur = conn().execute(sql, tuple(params))
        return cur.rowcount


def executemany(sql: str, rows: Iterable[Iterable[Any]]) -> None:
    with _lock:
        conn().executemany(sql, [tuple(r) for r in rows])


_tx_depth = 0


@contextmanager
def tx():
    global _tx_depth
    with _lock:
        c = conn()
        nested = _tx_depth > 0 or bool(getattr(c, "in_transaction", False))
        sp = f"kw_sp_{_tx_depth + 1}"
        if nested:
            c.execute(f"SAVEPOINT {sp}")
        else:
            c.execute("BEGIN IMMEDIATE")
        _tx_depth += 1
        try:
            yield c
            if nested:
                c.execute(f"RELEASE SAVEPOINT {sp}")
            else:
                c.execute("COMMIT")
        except Exception:
            if getattr(c, "in_transaction", False):
                try:
                    if nested:
                        c.execute(f"ROLLBACK TO SAVEPOINT {sp}")
                        c.execute(f"RELEASE SAVEPOINT {sp}")
                    else:
                        c.execute("ROLLBACK")
                except sqlite3.Error:
                    log.warning("SQLite transaction rollback failed", exc_info=True)
            raise
        finally:
            _tx_depth = max(0, _tx_depth - 1)


def insert(table: str, row: dict, replace: bool = False) -> None:
    cols = ",".join(row.keys())
    ph = ",".join("?" for _ in row)
    verb = "INSERT OR REPLACE" if replace else "INSERT"
    exec(f"{verb} INTO {table} ({cols}) VALUES ({ph})", row.values())


def update(table: str, key_col: str, key: Any, fields: dict) -> int:
    if not fields:
        return 0
    sets = ",".join(f"{k}=?" for k in fields)
    return exec(f"UPDATE {table} SET {sets} WHERE {key_col}=?", [*fields.values(), key])


def get_setting(key: str, default=None):
    row = q1("SELECT value FROM settings WHERE key=?", (key,))
    return config.loads(row["value"], default) if row else default


def set_setting(key: str, value) -> None:
    exec("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, config.dumps(value)))
