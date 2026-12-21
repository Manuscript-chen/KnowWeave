"""Ticket 22: All 11 API routers + Chat Harness SSE English error codes contract & full-site EN zero-CJK parity."""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
from pathlib import Path

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _app_root() -> Path:
    return Path(__file__).resolve().parents[1] / "app"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _scan_router_cjk_errors(paths: list[Path]) -> list[str]:
    """Scan Python files for hardcoded CJK inside raise statements, HTTPException, JSONResponse, or error/notice/fallback payloads."""
    violations: list[str] = []
    app_root = _app_root()
    for path in paths:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        rel = path.relative_to(app_root)
        for node in ast.walk(tree):
            if isinstance(node, ast.Raise) and node.exc is not None:
                for sub in ast.walk(node.exc):
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and CJK_RE.search(sub.value):
                        violations.append(f"{rel}:{node.lineno} [raise]: {sub.value!r}")
            elif isinstance(node, ast.Call):
                fn = (
                    node.func.id
                    if isinstance(node.func, ast.Name)
                    else (node.func.attr if isinstance(node.func, ast.Attribute) else "")
                )
                if fn in ("HTTPException", "JSONResponse", "AppError"):
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and CJK_RE.search(sub.value):
                            violations.append(f"{rel}:{node.lineno} [{fn}]: {sub.value!r}")
            elif isinstance(node, ast.Dict):
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and k.value in ("error", "fallback_reason"):
                        for sub in ast.walk(v):
                            if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and CJK_RE.search(sub.value):
                                violations.append(f"{rel}:{getattr(v, 'lineno', node.lineno)} [dict:{k.value}]: {sub.value!r}")
    return sorted(set(violations))


def _assert_structured_error(resp, expected_status: int, expected_code: str) -> dict:
    assert resp.status_code == expected_status, f"Expected {expected_status}, got {resp.status_code}: {resp.text}"
    body = resp.json()
    assert body.get("error_code") == expected_code, f"Expected {expected_code}, got {body}"
    assert isinstance(body.get("params"), dict), f"Missing params dict in {body}"
    assert not CJK_RE.search(json.dumps(body, ensure_ascii=False)), f"Hardcoded CJK leaked in HTTP error: {body}"
    return body


def test_slice1_main_and_batch_a_routers_structured_english_errors(client):
    """Slice 1: main.py, notes, kb, graph, memory, and store routers emit structured {detail, error_code, params} with 0 CJK."""
    app_root = _app_root()

    # 1) main.py seams
    r_asset = client.get("/api/vault/asset", params={"path": "nonexistent_asset_xyz.png"})
    _assert_structured_error(r_asset, 404, "ERR_VAULT_ASSET_NOT_FOUND")

    r_origin = client.post(
        "/api/system/reset-user-data",
        headers={"origin": "https://evil.example.com"},
        json={},
    )
    _assert_structured_error(r_origin, 403, "ERR_UNTRUSTED_ORIGIN")

    # 2) notes router seams
    r_note_nf = client.get("/api/notes/read", params={"path": "no_such_note_t22.md"})
    body_nf = _assert_structured_error(r_note_nf, 404, "ERR_VAULT_NOTE_NOT_FOUND")
    assert body_nf["params"]["path"] == "no_such_note_t22.md"

    r_note_trav = client.get("/api/notes/read", params={"path": "../secret.md"})
    _assert_structured_error(r_note_trav, 400, "ERR_VAULT_PATH_TRAVERSAL")

    r_note_priv = client.post("/api/notes/understand/questions", json={"path": "_private/diary.md"})
    _assert_structured_error(r_note_priv, 403, "ERR_PRIVATE_VAULT_ISOLATED")

    r_note_empty = client.post("/api/notes/understand/questions", json={"title": "Empty", "content": ""})
    _assert_structured_error(r_note_empty, 400, "ERR_NOTE_CONTENT_EMPTY")

    # 3) kb router seams
    r_kb_nf = client.get("/api/kb/no_such_kb_id")
    _assert_structured_error(r_kb_nf, 404, "ERR_KB_NOT_FOUND")

    r_chunk_nf = client.get("/api/kb/chunks/no_such_chunk_id")
    _assert_structured_error(r_chunk_nf, 404, "ERR_KB_CHUNK_NOT_FOUND")

    r_doc_nf = client.delete("/api/kb/documents/no_such_doc_id")
    _assert_structured_error(r_doc_nf, 404, "ERR_KB_DOCUMENT_NOT_FOUND")

    r_from_notes = client.post("/api/kb/from-notes")
    _assert_structured_error(r_from_notes, 400, "ERR_KB_VAULT_EMPTY")

    kb_obj = client.post("/api/kb", json={"name": "Slice1 KB"}).json()
    r_kb_priv = client.post(
        f"/api/kb/{kb_obj['id']}/documents",
        json={"title": "Secret", "text": "hidden", "source": "vault:_private/diary.md"},
    )
    _assert_structured_error(r_kb_priv, 403, "ERR_PRIVATE_VAULT_ISOLATED")

    # 4) graph router seams
    r_concept_nf = client.get("/api/graph/concepts/no_such_concept_id")
    _assert_structured_error(r_concept_nf, 404, "ERR_GRAPH_CONCEPT_NOT_FOUND")

    r_link_nf = client.put("/api/graph/links/no_such_link_id/confirm", json={"ok": True})
    _assert_structured_error(r_link_nf, 404, "ERR_GRAPH_LINK_NOT_FOUND")

    r_ev_empty = client.post("/api/graph/concepts/event-by-name", json={"name": "", "event_type": ""})
    _assert_structured_error(r_ev_empty, 400, "ERR_GRAPH_EVENT_PARAMS_REQUIRED")

    # 5) memory router seams
    r_mem_del = client.delete("/api/memory/v6/items/no_such_mem_item")
    _assert_structured_error(r_mem_del, 404, "ERR_MEM_ITEM_NOT_FOUND")

    # 6) store router seams
    r_pack_nf = client.get("/api/store/packs/nonexistent-pack-t22")
    _assert_structured_error(r_pack_nf, 404, "ERR_STORE_PACK_NOT_FOUND")

    r_pack_link = client.post("/api/store/packs/link-luogu/install")
    _assert_structured_error(r_pack_link, 400, "ERR_STORE_EXTERNAL_LINK_ONLY")

    r_store_asset = client.get("/api/store/assets/nonexistent-pack/missing.png")
    _assert_structured_error(r_store_asset, 404, "ERR_STORE_ASSET_NOT_FOUND")

    # 7) Static AST zero-CJK gate for main.py + Batch A routers
    batch_a = [
        app_root / "main.py",
        app_root / "api" / "notes.py",
        app_root / "api" / "kb.py",
        app_root / "api" / "graph.py",
        app_root / "api" / "memory.py",
        app_root / "api" / "store.py",
    ]
    assert _scan_router_cjk_errors(batch_a) == []


def test_slice2_learn_media_system_routers_structured_english_errors(client):
    """Slice 2: learn, media, and system routers emit structured {detail, error_code, params} with 0 CJK."""
    app_root = _app_root()

    # 1) learn router seams
    r_set_nf = client.get("/api/learn/sets/no_such_set_t22")
    _assert_structured_error(r_set_nf, 404, "ERR_LEARN_SET_NOT_FOUND")

    r_q_nf = client.get("/api/learn/questions/no_such_q_t22")
    _assert_structured_error(r_q_nf, 404, "ERR_LEARN_QUESTION_NOT_FOUND")

    r_goal_empty = client.post("/api/learn/goals/preview-plan", json={"title": "   "})
    _assert_structured_error(r_goal_empty, 400, "ERR_LEARN_GOAL_TITLE_EMPTY")

    r_draft_nf = client.get("/api/learn/drafts/no_such_draft_t22")
    _assert_structured_error(r_draft_nf, 404, "ERR_LEARN_DRAFT_NOT_FOUND")

    r_snap_nf = client.post("/api/learn/profile/rollback/no_such_snap")
    _assert_structured_error(r_snap_nf, 404, "ERR_LEARN_PROFILE_SNAPSHOT_NOT_FOUND")

    r_card_nf = client.post("/api/learn/cards/no_such_card/review", json={"rating": 3})
    _assert_structured_error(r_card_nf, 404, "ERR_LEARN_CARD_NOT_FOUND")

    # 2) media router seams
    r_media_nf = client.get("/api/media/lessons/no_such_lesson_t22")
    _assert_structured_error(r_media_nf, 404, "ERR_MEDIA_LESSON_NOT_FOUND")

    r_media_mode = client.post("/api/media/import-url", json={"url": "https://example.com/v", "mode": "bad_mode"})
    _assert_structured_error(r_media_mode, 400, "ERR_MEDIA_IMPORT_MODE_UNSUPPORTED")

    r_media_feyn = client.post("/api/media/feynman-evaluate", json={"topic": "FFT", "user_speech": "  "})
    _assert_structured_error(r_media_feyn, 400, "ERR_MEDIA_SPEECH_EMPTY")

    r_media_asr = client.post("/api/media/asr", files={"audio": ("empty.webm", b"", "audio/webm")})
    _assert_structured_error(r_media_asr, 400, "ERR_MEDIA_AUDIO_EMPTY")

    # 3) system router seams
    r_sys_budget = client.put("/api/system/budget", json=[1, 2, 3])
    _assert_structured_error(r_sys_budget, 422, "ERR_INVALID_REQUEST")

    r_sys_prefs = client.put("/api/system/preferences", json=["bad"])
    _assert_structured_error(r_sys_prefs, 422, "ERR_INVALID_REQUEST")

    r_sys_sec = client.put("/api/system/preferences", json={"appearance": "not_an_object"})
    _assert_structured_error(r_sys_sec, 422, "ERR_INVALID_PARAM")

    r_sys_diag = client.post(
        "/api/system/diagnostics/crash-bundle",
        headers={"origin": "https://evil.example.com"},
        json={},
    )
    _assert_structured_error(r_sys_diag, 403, "ERR_FORBIDDEN")

    # 4) Static AST zero-CJK gate for learn, media, system routers
    batch_b = [
        app_root / "api" / "learn.py",
        app_root / "api" / "media.py",
        app_root / "api" / "system.py",
    ]
    assert _scan_router_cjk_errors(batch_b) == []


def test_slice3_chat_and_harness_routers_structured_english_errors(client):
    """Slice 3: chat & harness routers plus harness services emit structured {detail, error_code, params} with 0 CJK."""
    app_root = _app_root()

    # 1) chat router seams
    r_sess_nf = client.get("/api/chat/sessions/no_such_sess_t22")
    _assert_structured_error(r_sess_nf, 404, "ERR_CHAT_SESSION_NOT_FOUND")

    r_draft_nf = client.get("/api/chat/drafts/no_such_draft_t22")
    _assert_structured_error(r_draft_nf, 404, "ERR_CHAT_DRAFT_NOT_FOUND")

    r_msg_nf = client.patch("/api/chat/messages/no_such_msg_t22/highlights", json={"highlights": []})
    _assert_structured_error(r_msg_nf, 404, "ERR_CHAT_MESSAGE_NOT_FOUND")

    r_upload_json = client.post("/api/chat/upload-attachment", json={"foo": "bar"})
    _assert_structured_error(r_upload_json, 400, "ERR_CHAT_UPLOAD_MULTIPART_REQUIRED")

    sess = client.post("/api/chat/sessions", json={"title": "Slice3 Chat"}).json()
    r_link_self = client.post(
        f"/api/chat/sessions/{sess['id']}/link-session",
        json={"target_session_id": sess["id"]},
    )
    _assert_structured_error(r_link_self, 400, "ERR_CHAT_LINK_SELF")

    r_plan_bad = client.patch(
        f"/api/chat/sessions/{sess['id']}/plan/steps/missing_step",
        json={"status": "done"},
    )
    _assert_structured_error(r_plan_bad, 400, "ERR_PLAN_NOT_ACTIVE")

    # 2) harness router seams
    r_del_persona = client.delete("/api/harness/personas/tutor")
    _assert_structured_error(r_del_persona, 400, "ERR_HARNESS_BUILTIN_PERSONA_PROTECTED")

    r_bad_tpl = client.post("/api/harness/templates", json={"kind": "bad_kind", "name": "x", "body": {}})
    _assert_structured_error(r_bad_tpl, 400, "ERR_HARNESS_TEMPLATE_KIND_INVALID")

    skills_list = client.get("/api/harness/skills").json()
    builtin_skill = next((s for s in skills_list if s.get("builtin")), None)
    assert builtin_skill is not None
    r_del_skill = client.delete(f"/api/harness/skills/{builtin_skill['id']}")
    _assert_structured_error(r_del_skill, 400, "ERR_HARNESS_BUILTIN_SKILL_PROTECTED")

    r_plug_nf = client.put("/api/harness/plugins/no_such_plugin/toggle", json={"enabled": True})
    _assert_structured_error(r_plug_nf, 404, "ERR_HARNESS_PLUGIN_NOT_FOUND")

    r_proj_nosess = client.put("/api/harness/project", json={"root_path": "/tmp/demo"})
    _assert_structured_error(r_proj_nosess, 400, "ERR_PROJECT_SESSION_REQUIRED")

    r_proj_nonmode = client.put(
        "/api/harness/project",
        json={"session_id": sess["id"], "root_path": "/tmp/demo"},
    )
    _assert_structured_error(r_proj_nonmode, 403, "ERR_PROJECT_MODE_REQUIRED")

    r_mcp_bad = client.post("/api/system/mcp-servers", json={"id": "!", "transport": "http", "url": "https://example.com"})
    _assert_structured_error(r_mcp_bad, 400, "ERR_MCP_SERVER_ID_INVALID")

    # 3) Static AST zero-CJK gate for chat, harness routers & harness service raises
    batch_c = [
        app_root / "api" / "chat.py",
        app_root / "api" / "harness.py",
        app_root / "harness" / "sessions.py",
        app_root / "harness" / "session_end.py",
        app_root / "harness" / "plan_state.py",
        app_root / "harness" / "project_workspace.py",
        app_root / "harness" / "tools.py",
        app_root / "harness" / "permissions.py",
        app_root / "harness" / "mcp_client.py",
        app_root / "harness" / "plugins.py",
        app_root / "harness" / "checkpoints.py",
        app_root / "harness" / "replay.py",
    ]
    assert _scan_router_cjk_errors(batch_c) == []


def test_slice4_sync_router_crypto_and_code_runner_structured_english_errors(client):
    """Slice 4: api/sync.py, sync_crypto.py, and harness/code_runner.py emit structured English error_codes with 0 CJK."""
    app_root = _app_root()

    # 1) sync router HTTP seams
    r_reg_short = client.post("/api/sync/account/register", json={"username": "a", "password": "secretpassword"})
    _assert_structured_error(r_reg_short, 400, "ERR_SYNC_ACCOUNT_NAME_LEN")

    r_reg_pw = client.post("/api/sync/account/register", json={"username": "alice_t22", "password": "123"})
    _assert_structured_error(r_reg_pw, 400, "ERR_SYNC_PASSWORD_TOO_SHORT")

    r_login_bad = client.post("/api/sync/account/login", json={"username": "no_such_user_t22", "password": "password123"})
    _assert_structured_error(r_login_bad, 401, "ERR_SYNC_ACCOUNT_INVALID_CREDENTIALS")

    r_db_bad = client.put("/api/sync/db-config", json={"provider": "invalid_db_prov", "endpoint_url": "https://db.example.com"})
    _assert_structured_error(r_db_bad, 400, "ERR_SYNC_DB_PROVIDER_UNSUPPORTED")

    r_snap_nf = client.post("/api/sync/restore-pre-snapshot/no_such_snap_t22")
    _assert_structured_error(r_snap_nf, 404, "ERR_SYNC_SNAPSHOT_NOT_FOUND")

    r_conf_missing = client.post("/api/sync/resolve-conflict", json={"path": "", "strategy": "keep_both"})
    _assert_structured_error(r_conf_missing, 400, "ERR_SYNC_CONFLICT_PATH_REQUIRED")

    r_env_bad = client.post("/api/sync/envelope", json={"ciphertext": "abc"})
    _assert_structured_error(r_env_bad, 400, "ERR_SYNC_ENVELOPE_HEADER_INVALID")

    r_ws_trav = client.put("/api/harness/workspace/file", json={"path": "../evil.py", "content": "x"})
    _assert_structured_error(r_ws_trav, 400, "ERR_CODE_PATH_INVALID")

    # 2) Static AST zero-CJK gate for sync.py, sync_crypto.py, code_runner.py
    batch_d = [
        app_root / "api" / "sync.py",
        app_root / "sync_crypto.py",
        app_root / "harness" / "code_runner.py",
    ]
    assert _scan_router_cjk_errors(batch_d) == []


def _scan_sse_yield_cjk(paths: list[Path]) -> list[str]:
    """Scan SSE yield statements (error/notice/memory_fallback) and hook/fallback dicts for hardcoded CJK."""
    violations: list[str] = []
    app_root = _app_root()
    for path in paths:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        rel = path.relative_to(app_root)
        for node in ast.walk(tree):
            if isinstance(node, ast.Yield) and isinstance(node.value, ast.Dict):
                ev_type = None
                for k, v in zip(node.value.keys, node.value.values):
                    if isinstance(k, ast.Constant) and k.value == "type" and isinstance(v, ast.Constant):
                        ev_type = v.value
                if ev_type in ("error", "notice", "memory_fallback", "hook_error"):
                    for sub in ast.walk(node.value):
                        if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and CJK_RE.search(sub.value):
                            violations.append(f"{rel}:{node.lineno} [yield:{ev_type}]: {sub.value!r}")
            elif isinstance(node, ast.Dict):
                ev_type = None
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and k.value == "type" and isinstance(v, ast.Constant):
                        ev_type = v.value
                if ev_type in ("error", "notice", "memory_fallback", "hook_error"):
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and CJK_RE.search(sub.value):
                            violations.append(f"{rel}:{node.lineno} [dict:{ev_type}]: {sub.value!r}")
    return sorted(set(violations))


def test_slice5_chat_harness_sse_contract_and_full_backend_100pct_parity(client, monkeypatch):
    """Slice 5: Chat Harness SSE errors/notices/fallbacks emit 0 CJK + structured codes, and 100% of backend ERR_* codes exist in i18n_errors.js."""
    import asyncio
    import httpx
    from app.harness import agent, hooks
    from app.memory import strategies

    # 1) Runtime SSE error events from agent.run_turn (missing session, empty message, bad edit, bad regen)
    async def _collect(gen):
        return [ev async for ev in gen]

    ev_missing = asyncio.run(_collect(agent.run_turn("nonexistent_sess_sse_t22", "hello")))
    assert ev_missing and ev_missing[0]["type"] == "error"
    assert ev_missing[0].get("error_code") == "ERR_CHAT_SESSION_NOT_FOUND"
    assert not CJK_RE.search(json.dumps(ev_missing, ensure_ascii=False))

    sess = client.post("/api/chat/sessions", json={"title": "SSE Contract"}).json()
    ev_empty = asyncio.run(_collect(agent.run_turn(sess["id"], "   ")))
    err_empty = next(e for e in ev_empty if e["type"] == "error")
    assert err_empty.get("error_code") == "ERR_CHAT_MESSAGE_EMPTY"
    assert not CJK_RE.search(json.dumps(err_empty, ensure_ascii=False))

    ev_regen = asyncio.run(_collect(agent.run_turn(sess["id"], regenerate=True)))
    err_regen = next(e for e in ev_regen if e["type"] == "error")
    assert err_regen.get("error_code") == "ERR_CHAT_REGEN_EMPTY"
    assert not CJK_RE.search(json.dumps(err_regen, ensure_ascii=False))

    ev_edit = asyncio.run(_collect(agent.run_turn(sess["id"], "edit", edit_message_id="missing_msg")))
    err_edit = next(e for e in ev_edit if e["type"] == "error")
    assert err_edit.get("error_code") == "ERR_CHAT_EDIT_USER_ONLY"
    assert not CJK_RE.search(json.dumps(err_edit, ensure_ascii=False))

    # 2) Runtime memory_fallback SSE event from hooks._memory_ingest
    class _BoomStrat:
        async def ingest(self, ev):
            raise httpx.ConnectError("Connection refused")

    orig_get = strategies.get_strategy
    monkeypatch.setattr(strategies, "get_strategy", lambda sid: _BoomStrat() if sid == "v1" else orig_get(sid))
    fb_evs = asyncio.run(
        hooks._memory_ingest(
            hooks.HookContext("after_turn", {"id": sess["id"], "memory_strategy": "v1"}, user_text="q", answer="a"),
            {},
        )
    )
    assert fb_evs and fb_evs[0]["type"] == "memory_fallback"
    assert fb_evs[0].get("notice_code") == "ERR_MEM_FALLBACK_INGEST"
    assert not CJK_RE.search(json.dumps(fb_evs, ensure_ascii=False))

    # 3) Static AST gate across ALL 11 API routers + main.py + sync_crypto + media/companion + Harness SSE/error emitters
    app_root = _app_root()
    all_routers = sorted((app_root / "api").glob("*.py"))
    assert len([p for p in all_routers if p.name != "__init__.py"]) == 11
    cjk_err_targets = [
        app_root / "main.py",
        *all_routers,
        app_root / "sync_crypto.py",
        app_root / "media" / "companion.py",
        app_root / "harness" / "hooks.py",
        app_root / "harness" / "sessions.py",
        app_root / "harness" / "session_end.py",
        app_root / "harness" / "plan_state.py",
        app_root / "harness" / "project_workspace.py",
        app_root / "harness" / "code_runner.py",
        app_root / "harness" / "tools.py",
        app_root / "harness" / "permissions.py",
        app_root / "harness" / "mcp_client.py",
        app_root / "harness" / "plugins.py",
        app_root / "harness" / "checkpoints.py",
        app_root / "harness" / "replay.py",
    ]
    assert _scan_router_cjk_errors(cjk_err_targets) == []

    sse_targets = [
        app_root / "harness" / "agent.py",
        app_root / "harness" / "hooks.py",
        app_root / "harness" / "context.py",
        app_root / "providers" / "registry.py",
    ]
    assert _scan_sse_yield_cjk(sse_targets) == []

    # 4) 100% Backend -> Frontend error_code parity + Node ESM zh-CN / en rendering + frozen i18n_phrases.js
    repo_root = _repo_root()
    err_code_re = re.compile(r"""["'](ERR_[A-Z0-9_]+)["']""")
    backend_codes: set[str] = set()
    for p in sorted(app_root.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        for code in err_code_re.findall(p.read_text(encoding="utf-8")):
            if code != "ERR_" and code != "ERR_ACCESS_DENIED":
                backend_codes.add(code)

    i18n_errors_js = repo_root / "frontend" / "js" / "i18n_errors.js"
    js_url = i18n_errors_js.resolve().as_uri()
    node_script = f"""
import {{ ERROR_MESSAGES, formatErrorCode }} from {json.dumps(js_url)};
const zh = ERROR_MESSAGES['zh-CN'];
const en = ERROR_MESSAGES.en;
const zhKeys = Object.keys(zh);
const enKeys = Object.keys(en);
const phRe = /\\{{([A-Za-z0-9_.-]+)\\}}/g;
const cjkRe = /[\\u4e00-\\u9fff]/;
const phMismatches = [];
const enCjk = [];
const unresolved = [];
for (const k of zhKeys) {{
  const zPh = [...new Set([...String(zh[k]).matchAll(phRe)].map(m => m[1]))].sort();
  const ePh = [...new Set([...String(en[k] || '').matchAll(phRe)].map(m => m[1]))].sort();
  if (JSON.stringify(zPh) !== JSON.stringify(ePh)) phMismatches.push({{ code: k, zh: zPh, en: ePh }});
  const params = Object.fromEntries(ePh.map(p => [p, 'v_' + p]));
  const rEn = formatErrorCode(k, params, 'en');
  const rZh = formatErrorCode(k, params, 'zh-CN');
  if (!rEn || cjkRe.test(rEn)) enCjk.push({{ code: k, rendered: rEn }});
  if (phRe.test(rEn)) unresolved.push({{ code: k, lang: 'en', rendered: rEn }});
  phRe.lastIndex = 0;
  if (phRe.test(rZh)) unresolved.push({{ code: k, lang: 'zh-CN', rendered: rZh }});
  phRe.lastIndex = 0;
}}
console.log(JSON.stringify({{ zhKeys, enKeys, phMismatches, enCjk, unresolved }}));
"""
    proc = subprocess.run(["node", "--input-type=module", "-e", node_script], capture_output=True, text=True, encoding="utf-8", check=True)
    rep = json.loads(proc.stdout)
    zh_set, en_set = set(rep["zhKeys"]), set(rep["enKeys"])
    assert zh_set == en_set, f"Mismatch: zh-en={sorted(zh_set - en_set)}, en-zh={sorted(en_set - zh_set)}"
    missing_from_fe = sorted(backend_codes - zh_set)
    assert missing_from_fe == [], f"Backend ERR_* codes missing from frontend/js/i18n_errors.js: {missing_from_fe}"
    assert rep["phMismatches"] == [], f"Placeholder mismatches: {rep['phMismatches']}"
    assert rep["enCjk"] == [], f"CJK found in rendered EN error messages: {rep['enCjk']}"
    assert rep["unresolved"] == [], f"Unresolved placeholders: {rep['unresolved']}"

    # Frozen i18n_phrases.js check
    diff_phrases = subprocess.run(
        ["git", "diff", "--name-only", "frontend/js/i18n_phrases.js"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert diff_phrases.stdout.strip() == "", "frontend/js/i18n_phrases.js must remain frozen!"


_DOM_CJK_AUDIT_JS = r"""
(surfaceName) => {
  const cjkRe = /[\u4e00-\u9fff]/;
  const autonyms = new Set(['简体中文', '中文', '日本語', '繁體中文']);
  const userContentSel = '[data-user-content], .prose, .vault-source, .msg-body, .sess-title, .tree-file-name, .qa-stem, .quiz-opt, .cm-editor, .katex, .kw-mermaid-card';
  const findings = [];

  function isVisible(el) {
    if (!el || el.nodeType !== 1) return false;
    const tag = el.tagName;
    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT' || tag === 'TEMPLATE') return false;
    if (tag === 'OPTION') {
      const sel = el.closest('select');
      return sel ? isVisible(sel) : false;
    }
    if (el.closest('[hidden], .hidden')) return false;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) === 0) return false;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) {
      // Allow inline wrappers whose children have layout
      return el.childElementCount > 0;
    }
    return true;
  }

  function isAutonymNode(el, txt) {
    const clean = String(txt || '').trim();
    if (!autonyms.has(clean)) return false;
    return Boolean(el.closest('#apLangSeg, #mobLangSeg, #obLangSeg, [data-ob-lang], [data-lang-opt], [data-set-lang], select[id*="Lang"], select[id*="lang"]'));
  }

  function elemLabel(el) {
    const tag = el.tagName.toLowerCase();
    const id = el.id ? '#' + el.id : '';
    const cls = typeof el.className === 'string' && el.className.trim()
      ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.')
      : '';
    return tag + id + cls;
  }

  if (cjkRe.test(document.title || '')) {
    findings.push({ surface: surfaceName, kind: 'title', loc: 'document.title', text: document.title });
  }

  // 1) Visible text nodes
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const raw = (node.nodeValue || '').trim();
    if (!raw || !cjkRe.test(raw)) continue;
    const parent = node.parentElement;
    if (!parent || !isVisible(parent)) continue;
    if (parent.tagName === 'TEXTAREA' || parent.tagName === 'CODE' || parent.tagName === 'PRE') continue;
    if (parent.closest(userContentSel)) continue;
    if (isAutonymNode(parent, raw)) continue;
    findings.push({ surface: surfaceName, kind: 'text', loc: elemLabel(parent), text: raw.slice(0, 120) });
  }

  // 2) Attributes on visible elements (including textarea placeholder/aria-label/title!)
  const attrs = ['placeholder', 'title', 'aria-label', 'data-tip'];
  const allEls = document.body.querySelectorAll('[placeholder],[title],[aria-label],[data-tip]');
  for (const el of allEls) {
    if (!isVisible(el)) continue;
    if (el.closest(userContentSel) && el.tagName !== 'TEXTAREA') continue;
    for (const a of attrs) {
      const val = (el.getAttribute(a) || '').trim();
      if (!val || !cjkRe.test(val)) continue;
      if (isAutonymNode(el, val)) continue;
      findings.push({ surface: surfaceName, kind: 'attr:' + a, loc: elemLabel(el), text: val.slice(0, 120) });
    }
  }

  // Deduplicate by (kind, loc, text)
  const seen = new Set();
  const uniq = [];
  for (const f of findings) {
    const k = `${f.kind}|${f.loc}|${f.text}`;
    if (!seen.has(k)) {
      seen.add(k);
      uniq.push(f);
    }
  }
  return uniq;
}
"""


def test_slice6_headless_chromium_full_site_en_zero_cjk_gate():
    """Slice 6: Switching UI to English (en) yields 0 CJK in non-user UI DOM across all 7 destinations, Content Store (full + mini-window), all 14 Settings panels (desktop + mobile), Project Mode UI, Onboarding, Safe Repair modal, and real backend error toasts."""
    from playwright.sync_api import sync_playwright
    from tests.test_css_layer_and_tokens_expand import _launch_chromium, _start_isolated_uvicorn

    server, thread, base_url = _start_isolated_uvicorn()
    try:
        with sync_playwright() as pw:
            browser = _launch_chromium(pw)
            try:
                all_findings: list[dict] = []

                def run_audit(page, surface: str):
                    page.wait_for_timeout(240)
                    hits = page.evaluate(_DOM_CJK_AUDIT_JS, surface)
                    if hits:
                        all_findings.extend(hits)

                # ---------- A) DESKTOP 1440x900 ----------
                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="en-US")
                page = ctx.new_page()

                # Cold-start in ?lang=en to also audit Onboarding modal in English!
                page.goto(f"{base_url}/?lang=en", wait_until="networkidle")
                page.wait_for_selector("#mainNav", timeout=10000)
                if page.locator("#btnObSkip").is_visible():
                    run_audit(page, "desktop:onboarding")
                    page.click("#btnObSkip")
                    page.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)

                # Switch via real UI from zh-CN -> en to prove runtime toggle works cleanly too
                page.click('#mainNav button[data-view="studio"]')
                page.wait_for_selector("#apLangSeg", state="visible", timeout=8000)
                page.click('#apLangSeg button[data-v="zh-CN"]')
                page.wait_for_timeout(300)
                assert page.evaluate("() => document.documentElement.dataset.lang") == "zh-CN"
                page.click('#apLangSeg button[data-v="en"]')
                page.wait_for_timeout(450)
                assert page.evaluate("() => document.documentElement.dataset.lang") == "en"

                # 1) Settings desktop: traverse ALL 6 groups & ALL 14 subtabs + collapsed <details>
                visited_settings: list[str] = []
                grp_btns = page.locator("#studioNavBar button[data-st-grp-id]")
                grp_cnt = grp_btns.count()
                assert grp_cnt >= 6, f"Expected >=6 desktop settings groups, got {grp_cnt}"
                for gi in range(grp_cnt):
                    gbtn = grp_btns.nth(gi)
                    gid = gbtn.get_attribute("data-st-grp-id") or f"grp-{gi}"
                    gbtn.click()
                    page.wait_for_timeout(320)
                    sub_btns = page.locator("#studioSubTabsHost button[data-st-subtab]")
                    scnt = sub_btns.count()
                    if scnt > 0:
                        for si in range(scnt):
                            sb = sub_btns.nth(si)
                            sid = sb.get_attribute("data-st-subtab") or f"sub-{si}"
                            sb.click()
                            page.wait_for_timeout(320)
                            page.evaluate("() => document.querySelectorAll('#studioContent details').forEach(d => d.open = true)")
                            visited_settings.append(sid)
                            run_audit(page, f"desktop:settings:{sid}")
                            # For plugins tab, also visit Mini Tools (tier2) & Developer Plugins (tier3) subtabs!
                            if sid == "plugins":
                                p_tabs = page.locator("#studioContent .seg button")
                                for pi in range(p_tabs.count()):
                                    pb = p_tabs.nth(pi)
                                    if pb.is_visible():
                                        pb.click()
                                        page.wait_for_timeout(250)
                                        run_audit(page, f"desktop:settings:plugins:tier{pi + 1}")
                    else:
                        tid = gbtn.get_attribute("data-st-tab") or gid
                        page.evaluate("() => document.querySelectorAll('#studioContent details').forEach(d => d.open = true)")
                        visited_settings.append(tid)
                        run_audit(page, f"desktop:settings:{tid}")
                assert len(visited_settings) >= 14, f"Expected >=14 settings subtabs audited, got {visited_settings}"

                # Safe Repair / Diagnostics modal from Settings sidebar
                if page.locator("#btnStDeskRepair").is_visible():
                    page.click("#btnStDeskRepair")
                    page.wait_for_timeout(300)
                    run_audit(page, "desktop:modal:repair")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(200)

                # Close Settings modal overlay via real close button
                page.click("#btnStudioDeskExitChat")
                page.wait_for_timeout(250)

                # 2) Today destination
                page.click('#mainNav button[data-view="daily"]')
                page.wait_for_timeout(450)
                run_audit(page, "desktop:dest:today")

                # 3) Chat destination + Context Ring popover + Composer '+' popover + Project Mode modal
                page.click('#mainNav button[data-view="chat"]')
                page.wait_for_timeout(450)
                run_audit(page, "desktop:dest:chat")

                ctx_ring = page.locator("#ctx-ring-0")
                if ctx_ring.count() and ctx_ring.first.is_visible():
                    ctx_ring.first.click()
                    page.wait_for_timeout(300)
                    run_audit(page, "desktop:chat:ctx_ring_popover")
                    close_kwce = page.locator("#btnCloseKwce")
                    if close_kwce.count() and close_kwce.first.is_visible():
                        close_kwce.first.click()
                    else:
                        page.keyboard.press("Escape")
                    page.wait_for_timeout(200)

                plus_btn = page.locator('[data-composer-plus="0"]')
                if plus_btn.count() and plus_btn.first.is_visible():
                    plus_btn.first.click()
                    page.wait_for_timeout(250)
                    run_audit(page, "desktop:chat:plus_popover")
                    # Open new Project Mode session -> opens Project Workspace modal!
                    proj_opt = page.locator('.popover-item[data-val="new_project_session"], .kw-popover-item[data-val="new_project_session"], [data-val="new_project_session"]')
                    if proj_opt.count() and proj_opt.first.is_visible():
                        proj_opt.first.click()
                        page.wait_for_selector("#kwProjectModalHost", state="visible", timeout=6000)
                        page.wait_for_timeout(300)
                        run_audit(page, "desktop:chat:project_modal")
                        if page.locator("#btnCloseProjModal").is_visible():
                            page.click("#btnCloseProjModal")
                        else:
                            page.keyboard.press("Escape")
                        page.wait_for_timeout(250)
                        run_audit(page, "desktop:chat:project_session")
                    else:
                        page.keyboard.press("Escape")
                        page.wait_for_timeout(150)

                # 4) Notes destination
                page.click('#mainNav button[data-view="notes"]')
                page.wait_for_timeout(450)
                run_audit(page, "desktop:dest:notes")

                # 5) Graph destination
                page.click('#mainNav button[data-view="graph"]')
                page.wait_for_timeout(450)
                run_audit(page, "desktop:dest:graph")

                # 6) Practice destination + ALL Practice tabs + Content Store full & mini-window
                page.click('#mainNav button[data-view="learn"]')
                page.wait_for_timeout(450)
                run_audit(page, "desktop:dest:practice")
                for tid in ("practice", "overview", "wrong", "drafts"):
                    tb = page.locator(f'#learnTabSeg button[data-t="{tid}"]')
                    if tb.count() and tb.first.is_visible():
                        tb.first.click()
                        page.wait_for_timeout(350)
                        run_audit(page, f"desktop:practice:{tid}")

                # Content Store full view via real Practice tab button
                page.click("#btnLearnOpenStore")
                page.wait_for_timeout(500)
                run_audit(page, "desktop:store:full")

                # Content Store mini-window
                page.evaluate("() => window.KWApp?.switchView?.('store', { mini: true, tab: 'all' })")
                page.wait_for_timeout(450)
                run_audit(page, "desktop:store:mini_window")
                page.keyboard.press("Escape")
                page.wait_for_timeout(200)

                # 7) Media / Courses destination + Import modal (local & URL tabs)
                page.click('#mainNav button[data-view="media"]')
                page.wait_for_timeout(450)
                run_audit(page, "desktop:dest:media")
                imp_btn = page.locator("#btnMediaImportModal")
                if imp_btn.count() and imp_btn.first.is_visible():
                    imp_btn.first.click()
                    page.wait_for_timeout(300)
                    run_audit(page, "desktop:media:import_local")
                    url_tab = page.locator('#mediaImportModeTabs button[data-imode="url"]')
                    if url_tab.count() and url_tab.first.is_visible():
                        url_tab.first.click()
                        page.wait_for_timeout(250)
                        run_audit(page, "desktop:media:import_url")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(200)

                # 8) Real backend error toast rendered in English
                toast_text = page.evaluate(
                    """async () => {
                        const mod = await import('/assets/js/api.js?v=84');
                        const ui = await import('/assets/js/ui.js?v=84');
                        try {
                            await mod.api.get('/api/notes/read?path=nonexistent_en_gate.md');
                        } catch (e) {
                            ui.toast(e.message, '✕', 4000);
                            return e.message;
                        }
                        return '';
                    }"""
                )
                assert toast_text and "ERR_" not in toast_text and not CJK_RE.search(toast_text), f"Bad EN error toast: {toast_text!r}"
                run_audit(page, "desktop:toast:backend_error")
                ctx.close()

                # ---------- B) MOBILE 390x844 (Scheme 2 ≡ drawer + Customize KnowWeave 4 tabs + Settings subpages) ----------
                mctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="en-US", has_touch=True, is_mobile=True)
                mpage = mctx.new_page()
                mpage.goto(f"{base_url}/?lang=en", wait_until="networkidle")
                mpage.wait_for_selector("#mainStage", timeout=10000)
                if mpage.locator("#btnObSkip").is_visible():
                    mpage.click("#btnObSkip")
                    mpage.wait_for_selector("#modalRoot.hidden", state="attached", timeout=5000)
                run_audit(mpage, "mobile:dest:today")
                # Open unified Scheme 2 mobile sidebar drawer via ≡ button, audit it, then click Settings
                mob_menu = mpage.locator(".kw-mob-menu-btn >> visible=true").first
                mob_menu.wait_for(state="visible", timeout=8000)
                mob_menu.click()
                mpage.wait_for_selector("#sidebar.mob-open", state="visible", timeout=8000)
                mpage.wait_for_timeout(220)
                run_audit(mpage, "mobile:sidebar_drawer")
                mpage.click('#sidebar.mob-open #mainNav button[data-view="studio"]')
                mpage.wait_for_selector("#view-studio .st-mob-index-page", state="visible", timeout=8000)
                mpage.wait_for_timeout(220)
                run_audit(mpage, "mobile:settings:home")

                # Audit "Customize KnowWeave" 4 partitions (custom_style, custom_profile, custom_visuals, custom_skills)
                mpage.click("#btnMobCustomizeHero")
                mpage.wait_for_selector("#mobCustomizeSubHost [data-mob-custom-tab]", state="visible", timeout=8000)
                ctabs = mpage.locator("#mobCustomizeSubHost [data-mob-custom-tab]")
                ct_cnt = ctabs.count()
                assert ct_cnt == 4, f"Expected 4 mobile customize tabs, got {ct_cnt}"
                for ci in range(ct_cnt):
                    ctb = ctabs.nth(ci)
                    cid = ctb.get_attribute("data-mob-custom-tab") or str(ci)
                    ctb.click()
                    mpage.wait_for_timeout(300)
                    mpage.evaluate("() => document.querySelectorAll('#view-studio details').forEach(d => d.open = true)")
                    run_audit(mpage, f"mobile:settings:customize-{cid}")
                mpage.click("#btnStudioMobBack")
                mpage.wait_for_selector("#view-studio .st-mob-index-page", state="visible", timeout=8000)

                # Audit representative Settings list subpages pushed from the grouped home list
                sub_targets = [
                    "set_theme", "set_font", "set_bg", "set_feel", "set_home", "set_lang",
                    "models", "kb", "sync", "set_privacy", "memlab", "stack", "about",
                ]
                for sub_id in sub_targets:
                    row_btn = mpage.locator(f'#view-studio [data-open-st-tab="{sub_id}"]').first
                    if row_btn.count() == 0:
                        continue
                    row_btn.scroll_into_view_if_needed()
                    row_btn.click()
                    mpage.wait_for_selector("#studioContent", state="visible", timeout=8000)
                    mpage.wait_for_timeout(280)
                    mpage.evaluate("() => document.querySelectorAll('#view-studio details').forEach(d => d.open = true)")
                    run_audit(mpage, f"mobile:settings:sub-{sub_id}")
                    mpage.click("#btnStudioMobBack")
                    mpage.wait_for_selector("#view-studio .st-mob-index-page", state="visible", timeout=8000)
                mctx.close()

                # Deduplicate findings by (kind, text) for concise diagnostics
                grouped: dict[tuple[str, str], list[str]] = {}
                for f in all_findings:
                    k = (f["kind"], f["text"])
                    tag = f"{f['surface']}@{f['loc']}"
                    grouped.setdefault(k, [])
                    if tag not in grouped[k]:
                        grouped[k].append(tag)
                assert grouped == {}, (
                    f"Found {len(grouped)} unique residual CJK strings ({len(all_findings)} total occurrences) in English (en) mode:\n"
                    + "\n".join(
                        f"  ({kind}) {txt!r}  <-- {', '.join(locs[:3])}"
                        for (kind, txt), locs in list(grouped.items())[:250]
                    )
                )
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)





