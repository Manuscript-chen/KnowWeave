"""系统 API：模型管理、任务路由、全局设置、用量统计。"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from .. import db
from ..providers import registry

router = APIRouter(prefix="/api/system", tags=["system"])


class ModelIn(BaseModel):
    name: str | None = None
    provider: str | None = None
    base_url: str | None = None
    model: str | None = None
    context_window: int | None = None
    max_output: int | None = None
    supports_tools: int | None = None
    supports_vision: int | None = None
    supports_cache: int | None = None
    price_in: float | None = None
    price_out: float | None = None
    extra: dict | None = None
    enabled: int | None = None
    api_key: str | None = None
    inherit_key_from: str | None = None


class DiscoverModelsIn(BaseModel):
    provider_id: str = ""
    protocol: str = "openai"
    base_url: str = ""
    api_key: str | None = None
    inherit_from_model_id: str = ""


@router.get("/models")
def models():
    return {"models": registry.list_models(), "presets": registry.PRESETS, "tasks": registry.TASKS,
            "routes": registry.get_routes()}


@router.post("/models")
def create_model(m: ModelIn):
    return registry.save_model(m.model_dump(exclude_none=True))


@router.put("/models/{model_id}")
def update_model(model_id: str, m: ModelIn):
    return registry.save_model(m.model_dump(exclude_none=True), model_id)


@router.delete("/models/{model_id}")
def delete_model(model_id: str):
    registry.delete_model(model_id)
    return {"ok": True}


@router.post("/models/{model_id}/test")
async def test_model(model_id: str):
    return await registry.test_model(model_id)


@router.post("/models/discover")
async def discover_models(body: DiscoverModelsIn):
    return await registry.discover_available_models(
        provider_id=body.provider_id,
        protocol=body.protocol,
        base_url=body.base_url,
        api_key=body.api_key,
        inherit_from_model_id=body.inherit_from_model_id,
    )


class BatchGroupUpdateIn(BaseModel):
    model_ids: list[str]
    base_url: str | None = None
    provider: str | None = None
    api_key: str | None = None
    group_label: str | None = None
    source_kind: str | None = None


class BatchDeleteIn(BaseModel):
    model_ids: list[str]


class SyncProviderModelsIn(BaseModel):
    provider_id: str = ""
    provider_label: str = ""
    source_kind: str = "third_party"
    protocol: str = "openai"
    base_url: str = ""
    api_key: str | None = None
    models: list[dict] = []


@router.put("/models-batch/group")
def batch_update_model_group(body: BatchGroupUpdateIn):
    return registry.batch_update_group(
        body.model_ids,
        base_url=body.base_url,
        provider=body.provider,
        api_key=body.api_key,
        group_label=body.group_label,
        source_kind=body.source_kind,
    )


@router.post("/models-batch/delete")
def batch_delete_model_group(body: BatchDeleteIn):
    return registry.batch_delete_models(body.model_ids)


@router.post("/models-batch/sync-provider")
def sync_provider_to_server_models(body: SyncProviderModelsIn):
    return registry.sync_provider_models(
        provider_id=body.provider_id,
        provider_label=body.provider_label,
        source_kind=body.source_kind,
        protocol=body.protocol,
        base_url=body.base_url,
        api_key=body.api_key,
        models_list=body.models,
    )


class RouteIn(BaseModel):
    routes: dict[str, str]


@router.put("/routes")
def set_routes(r: RouteIn):
    for task, mid in r.routes.items():
        registry.set_route(task, mid)
    return registry.get_routes()


@router.get("/settings")
def get_settings():
    return {r["key"]: db.get_setting(r["key"]) for r in db.q("SELECT key FROM settings")}


@router.put("/settings")
def put_settings(data: dict):
    for k, v in data.items():
        if k.endswith("_api_key") and v:
            registry.set_api_key(f"setting:{k}", v)
            db.set_setting(k, "***")
        else:
            db.set_setting(k, v)
    return get_settings()


@router.get("/usage")
def usage(days: int = 30):
    rows = db.q("""SELECT substr(created,1,10) AS day, model_id, COUNT(*) AS calls, SUM(tokens_in) AS tin,
                   SUM(tokens_out) AS tout, SUM(tokens_cached) AS tcached, SUM(cost) AS cost
                   FROM traces WHERE created >= date('now', ?) GROUP BY day, model_id ORDER BY day""",
                (f"-{days} days",))
    total = db.q1(
        "SELECT COUNT(*) AS calls, COALESCE(SUM(tokens_in),0) AS tin, COALESCE(SUM(tokens_out),0) AS tout, "
        "COALESCE(SUM(tokens_cached),0) AS tcached, COALESCE(SUM(cost),0.0) AS cost FROM traces"
    )
    by_purpose = db.q(
        """SELECT name, COUNT(*) AS calls, COALESCE(SUM(tokens_in),0) AS tin,
                  COALESCE(SUM(tokens_out),0) AS tout, COALESCE(SUM(cost),0.0) AS cost
           FROM traces WHERE kind='llm' AND created >= date('now', ?)
           GROUP BY name ORDER BY calls DESC LIMIT 12""",
        (f"-{days} days",),
    )
    budget = registry.get_budget_status()
    return {"daily": rows, "total": total, "today": budget, "budget": budget, "by_purpose": by_purpose}


def secret_setting(key: str) -> str | None:
    """读取以 *_api_key 结尾的敏感设置（如 tavily_api_key）。"""
    return registry.get_api_key(f"setting:{key}")


DEFAULT_USER_PREFS = {
    "profile": {
        "display_name": "",
        "tutor_name": "AI 导师",
        "avatar_image": "",
        "stage": "",
        "grade": "",
        "major": "",
        "learning_tracks": [],
        "symbol": "◇",
        "bio": "",
        "daily_minutes": 60,
        "notation": "latex",
        "onboarded": False,
    },
    "appearance": {
        "theme": "light",                   # light | dark | auto
        "ui_skin": "atelier",               # atelier (书卷) | classic (纸墨) | pure (素白)
        "palette": "amber",                 # amber | indigo | emerald | cyan | violet | rose | graphite | custom
        "custom_accent": "",
        "guide_style": "circle",            # circle | compass | prism | spiro | orbit | minimal
        "accent": "#9A521E",
        "font_body": "sans",                # sans | serif
        "font_size": 15,
        "density": "comfortable",           # comfortable | compact
        "motion": 2,                        # 0 关闭 | 1 简约 | 2 标准 | 3 艺术
        "canvas_motif": "inversion_grid",   # inversion_grid | golden_spiral | lissajous | polar | none
        "math_scale": 1.04,
        "language": "zh-CN",                # zh-CN | en | ja
    },
    "interaction": {
        "send_on_enter": True,
        "slash_autocomplete": True,
        "auto_open_inspector": True,
        "confirm_note_write": True,
        "sound_cue": False,
    },
    "privacy": {
        "local_only": False,
        "private_folders": ["_private"],
        "redact_traces": True,
    },
    "web_search": {
        "mode": "auto",             # auto | free | searxng | tavily | off
        "searxng_url": "",          # 可选自建 SearXNG 地址，如 http://127.0.0.1:8088
        "budget": "medium",         # low | medium | high
        "fetch_compress": True,     # 长网页按问题定向压缩
    },
}


@router.get("/preferences")
def get_preferences():
    saved = db.get_setting("user_preferences", {}) or {}
    merged = {}
    for section, defaults in DEFAULT_USER_PREFS.items():
        merged[section] = {**defaults, **(saved.get(section) or {})}
    if saved.get("appearance_updated_at"):
        merged["appearance_updated_at"] = int(saved["appearance_updated_at"])
    if saved.get("profile_updated_at"):
        merged["profile_updated_at"] = int(saved["profile_updated_at"])
    reset_epoch = int(db.get_setting("user_reset_epoch", 0) or 0)
    if reset_epoch:
        merged["reset_epoch"] = reset_epoch
    merged["has_tavily_key"] = bool(secret_setting("tavily_api_key"))
    merged["vault_path"] = str(db.get_setting("vault_path") or "")
    try:
        from ..harness import web_engine
        merged["web_search_status"] = web_engine.get_engine_status()
    except Exception:  # noqa: BLE001
        pass
    return merged


@router.put("/preferences")
def put_preferences(changes: dict):
    import time
    cur = get_preferences()
    out = {}
    for section, defaults in DEFAULT_USER_PREFS.items():
        inc = changes.get(section)
        out[section] = {**cur[section], **(inc if isinstance(inc, dict) else {})}
    if changes.get("appearance_updated_at"):
        try:
            out["appearance_updated_at"] = int(changes["appearance_updated_at"])
        except (TypeError, ValueError):
            out["appearance_updated_at"] = int(time.time() * 1000)
    elif isinstance(changes.get("appearance"), dict) and changes["appearance"]:
        out["appearance_updated_at"] = int(time.time() * 1000)
    elif cur.get("appearance_updated_at"):
        out["appearance_updated_at"] = int(cur["appearance_updated_at"])
    if changes.get("profile_updated_at"):
        try:
            out["profile_updated_at"] = int(changes["profile_updated_at"])
        except (TypeError, ValueError):
            out["profile_updated_at"] = int(time.time() * 1000)
    elif isinstance(changes.get("profile"), dict) and changes["profile"]:
        out["profile_updated_at"] = int(time.time() * 1000)
    elif cur.get("profile_updated_at"):
        out["profile_updated_at"] = int(cur["profile_updated_at"])
    if "web_search" in out and isinstance(out["web_search"], dict):
        from ..harness import web_engine
        ws = out["web_search"]
        m = str(ws.get("mode") or "auto").strip().lower()
        ws["mode"] = m if m in web_engine.VALID_MODES else "auto"
        b = str(ws.get("budget") or "medium").strip().lower()
        ws["budget"] = b if b in web_engine.VALID_BUDGETS else "medium"
        ws["searxng_url"] = web_engine.sanitize_searxng_url(ws.get("searxng_url"))
        ws["fetch_compress"] = bool(ws.get("fetch_compress", True))
    db.set_setting("user_preferences", out)
    if isinstance(changes.get("web_search"), dict) or "tavily_api_key" in changes:
        try:
            from ..harness import web_engine
            web_engine.clear_cache()
            web_engine.reset_breakers()
        except Exception:  # noqa: BLE001
            pass
    # 同步界面语言到 harness 设置，确保所有对话与辅助场景默认遵循学习者界面语言
    lang_val = (out.get("appearance") or {}).get("language")
    if lang_val:
        try:
            hs_cur = db.get_setting("harness", {}) or {}
            if hs_cur.get("language") != lang_val:
                db.set_setting("harness", {**hs_cur, "language": str(lang_val)})
        except Exception:  # noqa: BLE001
            pass
    if "tavily_api_key" in changes and changes["tavily_api_key"] is not None:
        registry.set_api_key("setting:tavily_api_key", changes["tavily_api_key"] or None)
    if "vault_path" in changes:
        db.set_setting("vault_path", changes["vault_path"] or None)
    if isinstance(changes.get("interaction"), dict) and "confirm_note_write" in changes["interaction"]:
        try:
            from ..harness import tools as _tools
            want_ask = bool(changes["interaction"]["confirm_note_write"])
            for tname in _tools._NOTE_WRITE_TOOLS:
                cur_row = db.q1("SELECT policy FROM tool_policies WHERE tool=?", (tname,))
                if cur_row and cur_row.get("policy") == "deny":
                    continue
                _tools.set_policy(tname, "ask" if want_ask else "auto")
        except Exception:  # noqa: BLE001
            pass
    try:
        from ..harness import context as _ctx
        _ctx.invalidate_all()
    except Exception:  # noqa: BLE001
        pass
    return get_preferences()


@router.post("/web-search/test")
async def test_web_search(body: dict | None = None):
    """测试当前或指定联网配置的连通性与耗时。"""
    from ..harness import web_engine
    payload = body or {}
    mode = str(payload.get("mode") or "").strip().lower() or None
    searx_url = payload.get("searxng_url") if "searxng_url" in payload else None
    return await web_engine.test_connectivity(mode=mode, searxng_url=searx_url)


@router.post("/web-search/clear-cache")
def clear_web_search_cache():
    """清空联网搜索与网页提纯的 15 分钟缓存并重置熔断状态。"""
    from ..harness import web_engine
    web_engine.clear_cache()
    web_engine.reset_breakers()
    return {"ok": True, "status": web_engine.get_engine_status()}


@router.get("/mcp-servers")
def list_mcp_servers():
    from ..harness import mcp_client
    return {"servers": mcp_client.list_servers(redact=True)}


@router.post("/mcp-servers")
def save_mcp_server(body: dict):
    from ..harness import mcp_client
    try:
        saved = mcp_client.save_server(body or {})
        return {"ok": True, "server": saved}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/mcp-servers/{server_id}")
def delete_mcp_server(server_id: str):
    from ..harness import mcp_client
    return {"ok": mcp_client.delete_server(server_id)}


@router.post("/mcp-servers/{server_id}/probe")
async def probe_mcp_server(server_id: str):
    from ..harness import mcp_client
    return await mcp_client.probe_server(server_id)


@router.post("/harness/eval")
async def run_harness_eval(body: dict | None = None):
    """运行知络教学质量与 Harness 回归评测集（默认快速离线确定性评测）。"""
    from ..harness import eval_suite
    live = bool((body or {}).get("live", False))
    return await eval_suite.run_eval_suite(live=live)


@router.get("/export-config")
def export_config():
    from .. import config as cfg
    from ..harness import plugins, seed, tools
    return {
        "version": "0.3.0",
        "exported_at": db.now(),
        "preferences": get_preferences(),
        "harness_settings": seed.settings(),
        "routes": registry.get_routes(),
        "personas": [r for r in db.q("SELECT * FROM personas") if not r.get("builtin")],
        "skills": [r for r in db.q("SELECT * FROM skills") if not r.get("builtin")],
        "templates": [r for r in db.q("SELECT * FROM templates") if not r.get("builtin")],
        "custom_tools": [t for t in tools.list_tools() if not t.get("builtin")],
        "plugins": [p for p in plugins.list_plugins() if not p.get("builtin")],
        "plugin_states": {p["id"]: {"enabled": p["enabled"], "config": p["config"]} for p in plugins.list_plugins()},
        "tool_policies": {r["tool"]: r["policy"] for r in db.q("SELECT * FROM tool_policies")},
        "_note": "API Key 不包含在导出文件中，以保障密钥安全",
    }


@router.post("/import-config")
def import_config(bundle: dict):
    from .. import config as cfg
    from ..harness import plugins, seed, tools
    if isinstance(bundle.get("preferences"), dict):
        put_preferences(bundle["preferences"])
    if isinstance(bundle.get("harness_settings"), dict):
        seed.update_settings(bundle["harness_settings"])
    if isinstance(bundle.get("routes"), dict):
        for task, mid in bundle["routes"].items():
            try:
                if task in registry.TASKS and registry.get_model(str(mid)):
                    registry.set_route(task, str(mid))
            except Exception:  # noqa: BLE001
                pass
    for p in bundle.get("personas") or []:
        if isinstance(p, dict) and p.get("name"):
            pid = str(p.get("id") or db.new_id())
            db.insert("personas", {
                "id": pid,
                "name": str(p.get("name") or "新角色"),
                "description": str(p.get("description") or ""),
                "system_prompt": str(p.get("system_prompt") or ""),
                "style": cfg.dumps(p.get("style")) if not isinstance(p.get("style"), str) else p.get("style"),
                "builtin": 0,
                "created": str(p.get("created") or db.now()),
            }, replace=True)
    for sk in bundle.get("skills") or []:
        if isinstance(sk, dict) and sk.get("name"):
            sid = str(sk.get("id") or db.new_id())
            tools_val = sk.get("tools")
            db.insert("skills", {
                "id": sid,
                "name": str(sk.get("name") or "新技能"),
                "description": str(sk.get("description") or ""),
                "instructions": str(sk.get("instructions") or ""),
                "tools": cfg.dumps(tools_val or []) if not isinstance(tools_val, str) else tools_val,
                "trigger": str(sk.get("trigger") or ""),
                "enabled": 1 if sk.get("enabled", 1) else 0,
                "builtin": 0,
                "created": str(sk.get("created") or db.now()),
            }, replace=True)
    for tpl in bundle.get("templates") or []:
        if isinstance(tpl, dict) and tpl.get("name"):
            tid = str(tpl.get("id") or db.new_id())
            body_val = tpl.get("body")
            db.insert("templates", {
                "id": tid,
                "name": str(tpl.get("name") or "新模板"),
                "body": cfg.dumps(body_val) if not isinstance(body_val, str) else body_val,
                "builtin": 0,
                "created": str(tpl.get("created") or db.now()),
            }, replace=True)
    for ct in bundle.get("custom_tools") or []:
        if isinstance(ct, dict) and ct.get("name"):
            tools.save_custom_tool(ct)
    for pl in bundle.get("plugins") or []:
        if isinstance(pl, dict) and pl.get("id"):
            plugins.save_plugin(pl)
    for pid, st in (bundle.get("plugin_states") or {}).items():
        if plugins.get_plugin(pid) and isinstance(st, dict):
            plugins.save_plugin({"enabled": st.get("enabled", 1), "config": st.get("config", {})}, pid=pid)
    for tname, pol in (bundle.get("tool_policies") or {}).items():
        if pol in ("auto", "ask", "deny"):
            tools.set_policy(tname, pol)
    return {"ok": True}


@router.post("/seed-demo")
async def seed_demo():
    from ..harness.demo_seed import _seed_async
    res = await _seed_async()
    cur_name = str((get_preferences().get("profile") or {}).get("display_name") or "").strip()
    put_preferences({"profile": {"display_name": cur_name or "示例学习者", "onboarded": True}})
    return res


@router.post("/reset-user-data")
def reset_user_data():
    """恢复默认未登录状态：清空全部个人学习数据、会话、记忆、追踪与同步登录态，重置偏好为出厂默认；完整保留所有已配置的模型、Token Plan、任务路由与 API 密钥。"""
    import shutil
    import time
    from .. import config as cfg
    from ..harness import context as _ctx, sessions

    user_tables = [
        "notes", "note_links", "notes_fts", "note_embeddings",
        "knowledge_bases", "documents", "chunks", "chunks_fts",
        "concepts", "concept_links", "summaries", "concept_behavior_events",
        "learner", "bandit_arms", "review_cards", "review_logs",
        "goals", "plans", "parking", "profile_snapshots",
        "question_sets", "questions", "attempts", "wrong_book",
        "sessions", "messages", "drafts", "study_drafts", "run_checkpoints",
        "memory_items", "memory_votes", "eval_runs",
        "media_lessons", "store_question_translations",
        "traces", "sync_accounts", "sync_tokens", "sync_snapshots", "sync_pre_restore_snapshots",
    ]
    for tbl in user_tables:
        try:
            db.exec(f"DELETE FROM {tbl}")
        except Exception:
            pass
    db.set_setting("store_installed_packs_v1", {})
    for sk in (
        "last_mobile_sync_at", "last_paired_device", "sync_pair_pin", "sync_pair_pin_exp",
        "sync_recent_devices", "sync_db_config", "last_db_sync_at", "sync_require_pin",
        "fsrs_retention", "rollover_hour", "vault_path",
    ):
        try:
            db.exec("DELETE FROM settings WHERE key=?", (sk,))
        except Exception:
            pass

    vdir = cfg.vault_dir()
    if vdir.exists():
        for child in vdir.iterdir():
            if child.name.startswith(".obsidian"):
                continue
            try:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
            except Exception:
                pass

    for extra_dir in (cfg.data_dir() / "media_uploads", cfg.data_dir() / "downloaded_kbs"):
        if extra_dir.exists():
            shutil.rmtree(extra_dir, ignore_errors=True)

    ws_dir = cfg.data_dir() / "workspace"
    if ws_dir.exists():
        for child in ws_dir.iterdir():
            try:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
            except Exception:
                pass

    reset_epoch = int(time.time() * 1000)
    db.set_setting("demo_seeded", False)
    db.set_setting("user_reset_epoch", reset_epoch)
    fresh_prefs = {
        "profile": {**DEFAULT_USER_PREFS["profile"], "display_name": "", "onboarded": False},
        "appearance": {**DEFAULT_USER_PREFS["appearance"]},
        "interaction": {**DEFAULT_USER_PREFS["interaction"]},
        "privacy": {**DEFAULT_USER_PREFS["privacy"]},
        "appearance_updated_at": reset_epoch,
    }
    db.set_setting("user_preferences", fresh_prefs)
    try:
        hs_cur = db.get_setting("harness", {}) or {}
        if hs_cur.get("language") != fresh_prefs["appearance"]["language"]:
            db.set_setting("harness", {**hs_cur, "language": fresh_prefs["appearance"]["language"]})
    except Exception:
        pass
    try:
        _ctx.invalidate_all()
    except Exception:
        _ctx.invalidate_cache()
    sessions.create_session(title="新对话", mode="chat")
    preserved = [
        {"id": m["id"], "name": m["name"], "model": m["model"], "has_key": bool(m.get("has_key"))}
        for m in registry.list_models()
        if m.get("id") != "mock"
    ]
    return {
        "ok": True,
        "reset_epoch": reset_epoch,
        "preserved_models": preserved,
        "clear_client_keys": [
            "kw_local_prefs_v1",
            "kw_study_drafts_v1",
            "kw_local_learn_rules_v1",
            "kw_today_claims_v1",
            "kw_nl_tools_v1",
            "kw_offline_sessions_v1",
            "kw_sync_account_v1",
            "kw_sync_bundle_v1",
            "kw_synced_bundle_v1",
            "kw_sync_conflicts_v1",
            "kw_sync_mode_v1",
            "kw_pre_restore_snapshot_v1",
            "kw_ui_lang_v1",
            "kw_guide_style_explicit_v2",
            "kw_corner_dial_v9",
            "kw_sb_collapsed_v1",
        ],
    }


@router.get("/stack")
def stack_benchmark():
    from .. import accel
    return accel.benchmark()
