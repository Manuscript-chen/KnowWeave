"""系统 API：模型管理、任务路由、全局设置、用量统计。"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request, Response
from pydantic import BaseModel, Field, ValidationError

from .. import config, db
from ..errors import AppError, reraise_app_error
from ..providers import registry

log = logging.getLogger("kw.api.system")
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
    price_in: config.StrictFloatField | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    price_out: config.StrictFloatField | None = Field(default=None, ge=0.0, allow_inf_nan=False)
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


class HealthCheckIn(BaseModel):
    model_ids: list[str] | None = None
    include_local: bool = False


@router.get("/models")
def models():
    routes = registry.get_routes()
    demo = registry.is_demo_mode(routes)
    return {
        "models": registry.list_models(),
        "presets": registry.PRESETS,
        "tasks": registry.TASKS,
        "routes": routes,
        "demo_mode": demo,
        "mode_label": "offline_demo" if demo else "live",
        "key_storage": registry.get_secret_storage_status()["backend"],
    }


@router.post("/models/health-check")
async def health_check_models(body: HealthCheckIn | None = None):
    payload = body or HealthCheckIn()
    return await registry.health_check_models(
        model_ids=payload.model_ids,
        include_local=bool(payload.include_local),
    )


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


_REDACTED_SETTING_KEYS: frozenset[str] = frozenset({
    "sync_pair_pin",
    "sync_pair_pin_hash",
    "sync_pair_pin_exp",
    "sync_aead_sessions",
    "sync_db_config",
    "sync_host_identity",
    "sync_host_x25519_priv",
})

_SAFE_BULK_SETTING_KEYS: frozenset[str] = frozenset({
    "language",
    "theme",
    "ui_density",
    "rollover_hour",
    "fsrs_retention",
    "tavily_api_key",
    "searxng_url",
    "default_note_style",
    "default_persona",
    "default_memory",
})


def _sanitize_setting_value(key: str, val: Any) -> Any:
    k_low = str(key or "").strip().lower()
    if k_low.endswith(("_api_key", "_secret", "_token", "_pin", "_password")):
        return "***" if val else ""
    if k_low == "mcp_servers" and isinstance(val, list):
        out_srvs = []
        for item in val:
            if not isinstance(item, dict):
                out_srvs.append(item)
                continue
            c = dict(item)
            hdrs = c.get("headers")
            if isinstance(hdrs, dict):
                c["headers"] = {str(hk): "***" for hk in hdrs.keys()}
            out_srvs.append(c)
        return out_srvs
    if k_low in ("sync_devices", "sync_recent_devices", "last_paired_device"):
        def _strip_dev(d: Any) -> Any:
            if not isinstance(d, dict):
                return d
            return {
                dk: dv for dk, dv in d.items()
                if not any(s in str(dk).lower() for s in ("token", "secret", "session_key", "hash", "pin"))
            }
        if isinstance(val, list):
            return [_strip_dev(x) for x in val]
        if isinstance(val, dict):
            return _strip_dev(val)
    return val


@router.get("/settings")
def get_settings():
    out: dict[str, Any] = {}
    for r in db.q("SELECT key FROM settings"):
        k = str(r["key"])
        if k in _REDACTED_SETTING_KEYS:
            continue
        out[k] = _sanitize_setting_value(k, db.get_setting(k))
    return out


@router.put("/settings")
def put_settings(data: dict):
    if not isinstance(data, dict):
        raise AppError("ERR_INVALID_REQUEST", status_code=422)
    for k in data.keys():
        if str(k) not in _SAFE_BULK_SETTING_KEYS:
            raise AppError("ERR_FORBIDDEN", status_code=403, params={"target": str(k)})
    with db.tx():
        for k, v in data.items():
            if k.endswith("_api_key") and v:
                registry.set_api_key(f"setting:{k}", v)
                db.set_setting(k, "***")
            else:
                db.set_setting(k, v)
    return get_settings()


@router.get("/budget")
def get_budget():
    return {
        "config": registry.get_budget_config(),
        "status": registry.get_budget_status(),
        "default_price_table": registry.DEFAULT_REFERENCE_PRICING,
    }


@router.put("/budget")
def put_budget(changes: Any = Body(...)):
    if not isinstance(changes, dict):
        raise AppError("ERR_INVALID_REQUEST", status_code=422)
    try:
        cfg_saved = registry.save_budget_config(changes)
    except ValidationError as exc:
        safe_errs = [{"loc": list(e.get("loc") or ()), "msg": str(e.get("msg") or ""), "type": str(e.get("type") or "")} for e in exc.errors()]
        raise HTTPException(422, safe_errs) from None
    except ValueError as exc:
        reraise_app_error(exc, status_code=422)
    return {
        "ok": True,
        "config": cfg_saved,
        "status": registry.get_budget_status(),
        "default_price_table": registry.DEFAULT_REFERENCE_PRICING,
    }


@router.get("/usage")
def usage(days: int = 30):
    from datetime import timedelta

    today_d = config.logical_today()
    since_d = today_d - timedelta(days=max(0, int(days)))
    since_utc, _ = config.logical_day_bounds_utc(since_d)
    _, until_utc = config.logical_day_bounds_utc(today_d)
    pad_since = (since_utc - timedelta(days=1)).isoformat(timespec="seconds")
    pad_until = (until_utc + timedelta(days=1)).isoformat(timespec="seconds")

    raw_rows = db.q(
        "SELECT kind, name, model_id, tokens_in, tokens_out, tokens_cached, cost, created "
        "FROM traces WHERE created >= ? AND created <= ?",
        (pad_since, pad_until),
    )

    daily_map: dict[tuple[str, str], dict] = {}
    purpose_map: dict[str, dict] = {}
    for r in raw_rows:
        dt_utc = config.parse_utc_dt(r.get("created"))
        if dt_utc is None or not (since_utc <= dt_utc < until_utc):
            continue
        day_str = config.logical_today(dt_utc).isoformat()
        mid = str(r.get("model_id") or "")
        tin = int(r.get("tokens_in") or 0)
        tout = int(r.get("tokens_out") or 0)
        tcached = int(r.get("tokens_cached") or 0)
        cost = float(r.get("cost") or 0.0)

        dk = (day_str, mid)
        bucket = daily_map.get(dk)
        if bucket is None:
            bucket = {
                "day": day_str,
                "model_id": mid,
                "calls": 0,
                "tin": 0,
                "tout": 0,
                "tcached": 0,
                "cost": 0.0,
            }
            daily_map[dk] = bucket
        bucket["calls"] += 1
        bucket["tin"] += tin
        bucket["tout"] += tout
        bucket["tcached"] += tcached
        bucket["cost"] += cost

        if r.get("kind") == "llm":
            pname = str(r.get("name") or "")
            pb = purpose_map.get(pname)
            if pb is None:
                pb = {"name": pname, "calls": 0, "tin": 0, "tout": 0, "cost": 0.0}
                purpose_map[pname] = pb
            pb["calls"] += 1
            pb["tin"] += tin
            pb["tout"] += tout
            pb["cost"] += cost

    rows = sorted(daily_map.values(), key=lambda x: (x["day"], x["model_id"]))
    by_purpose = sorted(purpose_map.values(), key=lambda x: -x["calls"])[:12]
    total = db.q1(
        "SELECT COUNT(*) AS calls, COALESCE(SUM(tokens_in),0) AS tin, COALESCE(SUM(tokens_out),0) AS tout, "
        "COALESCE(SUM(tokens_cached),0) AS tcached, COALESCE(SUM(cost),0.0) AS cost FROM traces"
    )
    budget = registry.get_budget_status()
    return {"daily": rows, "total": total, "today": budget, "budget": budget, "by_purpose": by_purpose}


def secret_setting(key: str) -> str | None:
    """读取以 *_api_key 结尾的敏感设置（如 tavily_api_key）。"""
    return registry.get_api_key(f"setting:{key}")


DEFAULT_USER_PREFS = config.default_user_preferences()


def _merge_prefs_dict(saved: dict | None) -> dict:
    raw = saved if isinstance(saved, dict) else {}
    merged = {}
    for section, defaults in DEFAULT_USER_PREFS.items():
        if isinstance(defaults, dict):
            merged[section] = {**defaults, **(raw.get(section) if isinstance(raw.get(section), dict) else {})}
    # 同步 learn_sprint_config（若已写入）
    sprint_saved = db.get_setting("learn_sprint_config", {}) or {}
    if isinstance(sprint_saved, dict) and sprint_saved:
        merged["sprint_config"] = {**merged["sprint_config"], **sprint_saved}
    return merged


@router.get("/preferences")
def get_preferences():
    saved = db.get_setting("user_preferences", {}) or {}
    merged = _merge_prefs_dict(saved)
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
def put_preferences(changes: Any = Body(...)):
    import time
    if not isinstance(changes, dict):
        raise AppError("ERR_INVALID_REQUEST", status_code=422)
    cur = get_preferences()
    candidate: dict = {}
    explicit_clear = False
    raw_inc_prof = changes.get("profile")
    has_profile_update = isinstance(raw_inc_prof, dict) and len(raw_inc_prof) > 0
    for section, defaults in DEFAULT_USER_PREFS.items():
        inc = changes.get(section)
        if inc is not None and not isinstance(inc, dict):
            raise AppError("ERR_INVALID_PARAM", status_code=422, params={"field": section})
        base_sec = dict(cur.get(section) or defaults)
        if section == "profile" and isinstance(inc, dict):
            inc_clean = dict(inc)
            explicit_clear = bool(inc_clean.pop("explicit_clear", False))
            if not explicit_clear:
                # 非显式清空时，严禁前端陈旧空包抹除已保存学段/专业/方向或将 onboarded=True 回退为 False
                for str_k in ("display_name", "stage", "grade", "major", "bio"):
                    if str_k in inc_clean and not str(inc_clean[str_k] or "").strip() and str(base_sec.get(str_k) or "").strip():
                        inc_clean.pop(str_k, None)
                if (
                    "learning_tracks" in inc_clean
                    and isinstance(inc_clean["learning_tracks"], list)
                    and len(inc_clean["learning_tracks"]) == 0
                    and isinstance(base_sec.get("learning_tracks"), list)
                    and len(base_sec["learning_tracks"]) > 0
                ):
                    inc_clean.pop("learning_tracks", None)
                if base_sec.get("onboarded") is True and inc_clean.get("onboarded") is False:
                    inc_clean["onboarded"] = True
            candidate[section] = {**base_sec, **inc_clean}
        else:
            candidate[section] = {**base_sec, **(inc or {})}
    if "rollover_hour" in changes:
        candidate["sprint_config"] = {**candidate["sprint_config"], "rollover_hour": changes["rollover_hour"]}
    try:
        validated = config.AppPreferencesSchema.model_validate(candidate)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()) from None
    out = validated.model_dump()
    if isinstance(out.get("profile"), dict):
        out["profile"].pop("explicit_clear", None)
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
    elif has_profile_update:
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

    prof_daily_changed = has_profile_update and "daily_minutes" in raw_inc_prof
    sprint_daily_changed = isinstance(changes.get("sprint_config"), dict) and "daily_minutes" in changes["sprint_config"]
    if prof_daily_changed and not sprint_daily_changed:
        out["sprint_config"]["daily_minutes"] = int(out["profile"]["daily_minutes"])
    elif sprint_daily_changed and not prof_daily_changed:
        out["profile"]["daily_minutes"] = int(out["sprint_config"]["daily_minutes"])

    from .. import preferences as prefs_mod

    confirm_val = (
        bool(changes["interaction"]["confirm_note_write"])
        if isinstance(changes.get("interaction"), dict) and "confirm_note_write" in changes["interaction"]
        else None
    )
    with db.tx():
        db.set_setting("user_preferences", out)
        invalidate_today_plan = prefs_mod.apply_preferences_tx_side_effects(
            out,
            sync_profile=(has_profile_update or sprint_daily_changed),
            explicit_clear=explicit_clear,
            sync_sprint_config=(prof_daily_changed or isinstance(changes.get("sprint_config"), dict) or "rollover_hour" in changes),
            sync_language=(
                isinstance(changes.get("appearance"), dict) and "language" in changes["appearance"]
            ) or (has_profile_update and "language" in raw_inc_prof),
            confirm_note_write=confirm_val,
            allow_tool_policy_downgrade=True,
            vault_path_set=("vault_path" in changes),
            vault_path_value=changes.get("vault_path"),
            source="put_preferences",
        )

    if "tavily_api_key" in changes and changes["tavily_api_key"] is not None:
        registry.set_api_key("setting:tavily_api_key", changes["tavily_api_key"] or None)
    prefs_mod.run_post_preferences_invalidation(
        invalidate_today_plan=invalidate_today_plan,
        reset_web_engine=(isinstance(changes.get("web_search"), dict) or "tavily_api_key" in changes),
        source="put_preferences",
    )
    return get_preferences()


@router.post("/onboarding/skip")
def skip_onboarding():
    """跳过入驻引导：保持纯净中立空态（onboarded=True、空学段专业、零空白会话）。"""
    from ..learn import learner, planner

    cur = get_preferences()
    cur_name = str((cur.get("profile") or {}).get("display_name") or "").strip()
    put_preferences(
        {
            "profile": {
                "display_name": cur_name,
                "stage": "",
                "grade": "",
                "major": "",
                "learning_tracks": [],
                "bio": "",
                "onboarded": True,
                "explicit_clear": True,
            }
        }
    )
    learner.update_profile(
        {
            "stage": "",
            "grade": "",
            "major": "",
            "learning_tracks": [],
            "goal": "",
        },
        _sync_prefs=False,
    )
    planner.invalidate_today_plan()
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
        reraise_app_error(e, status_code=400)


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
    with db.tx():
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
                    log.debug("Skipping invalid route %s -> %s during import_config", task, mid, exc_info=True)
        for p in bundle.get("personas") or []:
            if isinstance(p, dict) and p.get("name"):
                pid = str(p.get("id") or db.new_id())
                raw_settings = p.get("settings") if "settings" in p else p.get("style")
                settings_val = raw_settings if isinstance(raw_settings, str) else cfg.dumps(raw_settings if raw_settings is not None else {})
                db.insert("personas", {
                    "id": pid,
                    "name": str(p.get("name") or "新角色"),
                    "description": str(p.get("description") or ""),
                    "system_prompt": str(p.get("system_prompt") or ""),
                    "settings": settings_val,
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
                    "last_used": sk.get("last_used"),
                    "use_count": int(sk.get("use_count") or 0),
                    "status": str(sk.get("status") or "active"),
                    "origin": str(sk.get("origin") or "user"),
                }, replace=True)
        for tpl in bundle.get("templates") or []:
            if isinstance(tpl, dict) and tpl.get("name"):
                tid = str(tpl.get("id") or db.new_id())
                body_val = tpl.get("body")
                kind_val = str(tpl.get("kind") or ("note_style" if tid.startswith("style:") else "prompt"))
                db.insert("templates", {
                    "id": tid,
                    "kind": kind_val,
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
    from ..harness import context as _ctx

    user_tables = [
        "notes", "note_links", "notes_fts", "note_embeddings",
        "knowledge_bases", "documents", "chunks", "chunks_fts",
        "concepts", "concept_links", "concept_notes", "summaries", "concept_behavior_events",
        "learner", "bandit_arms", "review_cards", "review_logs",
        "goals", "plans", "parking", "profile_snapshots",
        "question_sets", "questions", "attempts", "wrong_book",
        "sessions", "messages", "messages_fts", "drafts", "study_drafts", "run_checkpoints",
        "memory_items", "memory_votes", "eval_runs",
        "media_lessons", "store_question_translations",
        "traces", "sync_accounts", "sync_tokens", "sync_snapshots", "sync_pre_restore_snapshots", "sync_devices",
    ]
    reset_epoch = int(time.time() * 1000)
    fresh_prefs = {
        k: ({**v} if isinstance(v, dict) else v)
        for k, v in DEFAULT_USER_PREFS.items()
    }
    fresh_prefs["profile"] = {**DEFAULT_USER_PREFS["profile"], "display_name": "", "onboarded": False}
    fresh_prefs["appearance_updated_at"] = reset_epoch

    with db.tx():
        existing_tables = {
            str(r["name"])
            for r in db.q("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")
        }
        for tbl in user_tables:
            if tbl in existing_tables:
                db.exec(f"DELETE FROM {tbl}")
        db.set_setting("store_installed_packs_v1", {})
        for sk in (
            "last_mobile_sync_at", "last_paired_device", "sync_pair_pin", "sync_pair_pin_exp",
            "sync_pair_pin_hash", "sync_aead_sessions",
            "sync_recent_devices", "sync_db_config", "last_db_sync_at", "sync_require_pin",
            "fsrs_retention", "rollover_hour", "learn_sprint_config", "sprint_config", "vault_path",
        ):
            db.exec("DELETE FROM settings WHERE key=?", (sk,))
        db.set_setting("demo_seeded", False)
        db.set_setting("user_reset_epoch", reset_epoch)
        db.set_setting("user_preferences", fresh_prefs)
        hs_cur = db.get_setting("harness", {}) or {}
        if isinstance(hs_cur, dict) and hs_cur.get("language") != fresh_prefs["appearance"]["language"]:
            db.set_setting("harness", {**hs_cur, "language": fresh_prefs["appearance"]["language"]})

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
            except Exception:  # noqa: BLE001
                log.warning("Failed to remove vault child during reset: %s", child, exc_info=True)

    user_subdirs = tuple(
        dict.fromkeys((
            *tuple(getattr(cfg, "USER_DATA_SUBDIRS", ())),
            "media_uploads",
            "visual_cache",
            "downloaded_kbs",
            "tool_outputs",
            "memories",
            "memory_v6",
            "memory_lab",
            "project_uploads",
        ))
    )
    for sub in user_subdirs:
        extra_dir = cfg.data_dir() / sub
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
            except Exception:  # noqa: BLE001
                log.warning("Failed to remove workspace child during reset: %s", child, exc_info=True)

    if hasattr(cfg, "_ensured_dirs") and isinstance(cfg._ensured_dirs, set):
        cfg._ensured_dirs.clear()
    try:
        _ctx.invalidate_all()
    except Exception:  # noqa: BLE001
        log.warning("Failed to invalidate context cache after reset", exc_info=True)
        _ctx.invalidate_cache()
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
def stack_benchmark(refresh: bool = False):
    from .. import accel
    return accel.benchmark(force=bool(refresh))


def _require_loopback_diagnostics(request: Request) -> None:
    """Restrict local diagnostics, safe-mode switching, and crash-bundle export strictly to loopback."""
    import re
    from .. import sync_crypto

    origin = (request.headers.get("origin") or "").strip()
    if origin and not re.match(
        r"^(?:https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?|(?:capacitor|ionic|tauri)://localhost|app://localhost)$",
        origin,
        re.IGNORECASE,
    ):
        raise AppError("ERR_FORBIDDEN", status_code=403, params={"target": "diagnostics_untrusted_origin"})
    if not sync_crypto.is_loopback_request(request):
        raise AppError("ERR_FORBIDDEN", status_code=403, params={"target": "diagnostics_loopback_only"})


class SafeModeIn(BaseModel):
    enabled: bool
    consecutive_failures: int | None = Field(default=None, ge=0, le=999)
    reason: str = ""
    restore_plugins: bool = True


class CrashBundleExportIn(BaseModel):
    client_diagnostics: dict | None = None


@router.get("/diagnostics/status")
def diagnostics_status(request: Request):
    """Return local diagnostics & safe-mode state (loopback-only, zero telemetry)."""
    _require_loopback_diagnostics(request)
    from .. import crash_bundle
    return crash_bundle.get_diagnostics_status()


@router.post("/safe-mode")
def toggle_safe_mode(body: SafeModeIn, request: Request):
    """Enter or exit local Safe Recovery Mode, pausing/restoring non-builtin plugins without deleting data."""
    _require_loopback_diagnostics(request)
    from .. import crash_bundle
    return crash_bundle.set_safe_mode_state(
        enabled=bool(body.enabled),
        consecutive_failures=body.consecutive_failures,
        reason=body.reason,
        restore_plugins=bool(body.restore_plugins),
    )


def _crash_bundle_response(client_diagnostics: dict | None = None) -> Response:
    from .. import crash_bundle
    zip_bytes, filename = crash_bundle.build_sanitized_crash_bundle(
        client_diagnostics=client_diagnostics,
    )
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-KnowWeave-Sanitized": "1",
            "X-KnowWeave-Telemetry": "none",
        },
    )


@router.post("/diagnostics/crash-bundle")
def export_crash_bundle_post(request: Request, body: CrashBundleExportIn | None = None):
    """Voluntarily export a local-only, 5-class-sanitized `.zip` crash bundle (loopback-only)."""
    _require_loopback_diagnostics(request)
    return _crash_bundle_response(body.client_diagnostics if body else None)


@router.get("/diagnostics/crash-bundle")
def export_crash_bundle_get(request: Request):
    """Voluntarily export a local-only, 5-class-sanitized `.zip` crash bundle via GET (loopback-only)."""
    _require_loopback_diagnostics(request)
    return _crash_bundle_response(None)


class UpdateStageIn(BaseModel):
    download_url: str = Field(min_length=8, max_length=2048)
    sha256: str = Field(min_length=64, max_length=64)
    version: str = Field(default="next", max_length=64)
    size_bytes: int = Field(default=0, ge=0)


_CACHED_PLATFORM_LABEL: str | None = None


@router.get("/about")
def system_about(request: Request):
    """Return local app version, Python runtime mode, platform, and update capability metadata."""
    global _CACHED_PLATFORM_LABEL
    _require_loopback_diagnostics(request)
    import os
    import platform as _plat
    import sys as _sys
    from .. import updater

    if _CACHED_PLATFORM_LABEL is None:
        _CACHED_PLATFORM_LABEL = f"{_plat.system()} {_plat.machine()}"
    app_root = updater.resolve_app_root()
    dev_mode = updater.is_dev_checkout(app_root)
    repo = updater.get_github_repo()
    return {
        "ok": True,
        "version": config.APP_VERSION,
        "is_prerelease": updater.is_prerelease(config.APP_VERSION),
        "is_dev": dev_mode,
        "can_install": updater.check_installation_writable(app_root),
        "python_mode": os.environ.get("KW_PYTHON_MODE", "dev" if dev_mode else "system"),
        "python_version": f"{_sys.version_info.major}.{_sys.version_info.minor}.{_sys.version_info.micro}",
        "platform": _CACHED_PLATFORM_LABEL,
        "github_repo": repo,
        "release_url": f"https://github.com/{repo}/releases",
        "signature_verification_enabled": bool(updater.get_updater_public_key()),
    }


@router.get("/update/check")
async def check_system_update(request: Request, channel: str = "stable", force: bool = False):
    """Check for application updates via net_guard + Ed25519 signature verification (loopback-only)."""
    _require_loopback_diagnostics(request)
    from .. import updater
    return await updater.check_for_update(channel=channel, force=bool(force))


@router.post("/update/stage")
async def stage_system_update(body: UpdateStageIn, request: Request):
    """Download & SHA-256 verify update package into data_dir/updates and prepare safe applier."""
    _require_loopback_diagnostics(request)
    from .. import updater
    return await updater.stage_update_package(
        download_url=body.download_url,
        expected_sha256=body.sha256,
        version=body.version,
        size_bytes=body.size_bytes,
    )


@router.post("/update/stage/start")
async def start_stage_system_update(body: UpdateStageIn, request: Request):
    """Start async streaming download & SHA-256 staging job (loopback-only)."""
    _require_loopback_diagnostics(request)
    from .. import updater
    return await updater.start_stage_update_job(
        download_url=body.download_url,
        expected_sha256=body.sha256,
        version=body.version,
        size_bytes=body.size_bytes,
    )


@router.get("/update/stage/{job_id}")
def get_stage_system_update(job_id: str, request: Request):
    """Poll real-time streaming progress for a staged update job (loopback-only)."""
    _require_loopback_diagnostics(request)
    from .. import updater
    return updater.get_stage_update_job(job_id)


@router.post("/update/stage/{job_id}/cancel")
def cancel_stage_system_update(job_id: str, request: Request):
    """Cancel an in-flight update download job and remove its partial .tmp file (loopback-only)."""
    _require_loopback_diagnostics(request)
    from .. import updater
    return updater.cancel_stage_update_job(job_id)
