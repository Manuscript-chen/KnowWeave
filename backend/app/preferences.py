"""用户偏好单一真值联动模块（本地设置、跨端增量合并、AEAD 远控白名单补丁共用唯一副作用扇出）。"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError

from . import config, db
from .errors import AppError

log = logging.getLogger("kw.preferences")

REMOTE_SAFE_PREF_KEYS: dict[str, tuple[str, ...]] = {
    "appearance": (
        "theme", "ui_skin", "palette", "custom_accent", "guide_style",
        "button_style", "canvas_motif", "motion", "font_body", "font_size",
        "math_scale", "density", "language",
    ),
    "profile": (
        "display_name", "tutor_name", "stage", "grade", "major",
        "learning_tracks", "bio", "daily_minutes", "language",
    ),
    "sprint_config": ("rollover_hour", "daily_minutes"),
    "interaction": ("confirm_note_write", "auto_summary"),
    "teaching_style": (
        "base_style", "warmth", "guidance", "structure",
        "visual_examples", "visual_density", "stepboard_enabled", "figure_cards_enabled",
        "custom_instructions", "reference_saved_memories", "reference_chat_history",
    ),
}

REMOTE_PRIVILEGED_PREF_KEYS: frozenset[str] = frozenset({
    "mcp_servers", "vault_path", "tavily_api_key", "api_key", "secrets",
    "hooks", "models", "model_providers", "system_prompt", "tool_policies",
    "db_config", "web_search",
})


def is_privileged_pref_key(key: str) -> bool:
    low = str(key or "").strip().lower()
    if not low:
        return False
    parts = low.split(".")
    if any(p in REMOTE_PRIVILEGED_PREF_KEYS for p in parts):
        return True
    return any(low.endswith(sfx) for sfx in ("_api_key", "_secret", "_token", "_password"))


def safe_remote_prefs_view() -> dict[str, Any]:
    """返回脱敏后的远控白名单偏好视图（仅暴露安全外观、档案、冲刺与交互字段）。"""
    defaults = config.default_user_preferences()
    raw = db.get_setting("user_preferences", {})
    if not isinstance(raw, dict):
        raw = {}
    sprint_saved = db.get_setting("learn_sprint_config", {}) or {}
    out: dict[str, Any] = {}
    for sec, allowed_keys in REMOTE_SAFE_PREF_KEYS.items():
        base_sec = dict(defaults.get(sec) or {}) if isinstance(defaults.get(sec), dict) else {}
        sec_val = raw.get(sec)
        if isinstance(sec_val, dict):
            base_sec.update(sec_val)
        if sec == "sprint_config" and isinstance(sprint_saved, dict):
            base_sec.update(sprint_saved)
        out[sec] = {k: base_sec[k] for k in allowed_keys if k in base_sec}
    return out


def apply_preferences_tx_side_effects(
    prefs: dict[str, Any],
    *,
    sync_profile: bool = False,
    explicit_clear: bool = False,
    sync_sprint_from_profile_daily: bool = False,
    sync_sprint_config: bool = False,
    sync_language: bool = False,
    confirm_note_write: bool | None = None,
    allow_tool_policy_downgrade: bool = True,
    vault_path_set: bool = False,
    vault_path_value: Any = None,
    source: str = "preferences",
) -> bool:
    """在调用方已持有的 db.tx() 内统一执行偏好写入的联动副作用，返回是否需要失效今日主线。"""
    invalidate_today_plan = False

    if sync_profile and isinstance(prefs.get("profile"), dict):
        try:
            from .learn import learner
            learner.sync_from_preferences(prefs["profile"], explicit_clear=explicit_clear)
        except Exception:  # noqa: BLE001
            log.warning("Failed to sync learner profile from %s", source, exc_info=True)

    if sync_sprint_from_profile_daily and isinstance(prefs.get("profile"), dict):
        dm_raw = prefs["profile"].get("daily_minutes")
        if dm_raw is not None:
            try:
                sp_cur = db.get_setting("learn_sprint_config", {}) or {}
                sp_next = dict(sp_cur) if isinstance(sp_cur, dict) else {}
                sp_next["daily_minutes"] = int(dm_raw)
                db.set_setting("learn_sprint_config", sp_next)
                invalidate_today_plan = True
            except (TypeError, ValueError):
                log.warning("Invalid profile.daily_minutes=%r during %s", dm_raw, source)

    if sync_sprint_config:
        sp_cur = db.get_setting("learn_sprint_config", {}) or {}
        sp_next = {**(sp_cur if isinstance(sp_cur, dict) else {}), **(prefs.get("sprint_config") or {})}
        db.set_setting("learn_sprint_config", sp_next)
        invalidate_today_plan = True

    if sync_language:
        lang_val = (prefs.get("appearance") or {}).get("language") or (prefs.get("profile") or {}).get("language")
        if lang_val:
            try:
                hs_cur = db.get_setting("harness", {}) or {}
                if hs_cur.get("language") != lang_val:
                    db.set_setting("harness", {**hs_cur, "language": str(lang_val)})
            except Exception:  # noqa: BLE001
                log.warning("Failed to sync harness language from %s", source, exc_info=True)

    if vault_path_set:
        db.set_setting("vault_path", vault_path_value or None)

    if confirm_note_write is not None:
        try:
            from .harness import tools as _tools
            want_ask = bool(confirm_note_write)
            if want_ask or allow_tool_policy_downgrade:
                target_policy = "ask" if want_ask else "auto"
                for tname in _tools._NOTE_WRITE_TOOLS:
                    cur_row = db.q1("SELECT policy FROM tool_policies WHERE tool=?", (tname,))
                    if cur_row and cur_row.get("policy") == "deny":
                        continue
                    _tools.set_policy(tname, target_policy)
            else:
                log.warning("Blocked %s confirm_note_write=False from downgrading desktop tool_policies to auto", source)
        except Exception:  # noqa: BLE001
            log.warning("Failed to sync tool_policies from %s", source, exc_info=True)

    return invalidate_today_plan


def run_post_preferences_invalidation(
    *,
    invalidate_today_plan: bool = False,
    reset_web_engine: bool = False,
    source: str = "preferences",
) -> None:
    """在事务提交后统一刷新今日主线缓存、联网引擎缓存与 Harness 上下文前缀缓存。"""
    if invalidate_today_plan:
        try:
            from .learn import planner
            planner.invalidate_today_plan()
        except Exception:  # noqa: BLE001
            log.warning("Failed to invalidate today plan after %s", source, exc_info=True)
    if reset_web_engine:
        try:
            from .harness import web_engine
            web_engine.clear_cache()
            web_engine.reset_breakers()
        except Exception:  # noqa: BLE001
            log.warning("Failed to reset web_engine caches after %s", source, exc_info=True)
    try:
        from .harness import context as _ctx
        _ctx.invalidate_all()
    except Exception:  # noqa: BLE001
        log.warning("Failed to invalidate harness context after %s", source, exc_info=True)


def apply_remote_whitelisted_prefs_patch(payload: dict[str, Any]) -> dict[str, Any]:
    """应用已配对移动端的 AEAD 白名单偏好补丁（硬拦截高危特权字段，严禁远端将写笔记权限降级为 auto）。"""
    if not isinstance(payload, dict):
        raise AppError("ERR_SYNC_REMOTE_PREFS_NOT_OBJECT", status_code=400)

    normalized_in: dict[str, dict[str, Any]] = {}
    rejected_keys: list[str] = []
    privileged_keys: list[str] = []
    whitelisted_count = 0

    for top_k, top_v in payload.items():
        if top_k == "rollover_hour":
            normalized_in.setdefault("sprint_config", {})["rollover_hour"] = top_v
            whitelisted_count += 1
            continue
        if is_privileged_pref_key(top_k):
            privileged_keys.append(str(top_k))
            rejected_keys.append(str(top_k))
            continue
        if top_k not in REMOTE_SAFE_PREF_KEYS:
            rejected_keys.append(str(top_k))
            continue
        if not isinstance(top_v, dict):
            raise AppError("ERR_INVALID_PARAM", status_code=422, params={"field": str(top_k)})
        allowed = REMOTE_SAFE_PREF_KEYS[top_k]
        for sub_k, sub_v in top_v.items():
            full_k = f"{top_k}.{sub_k}"
            if is_privileged_pref_key(full_k):
                privileged_keys.append(full_k)
                rejected_keys.append(full_k)
                continue
            if sub_k not in allowed:
                rejected_keys.append(full_k)
                continue
            if sub_v is not None:
                normalized_in.setdefault(top_k, {})[sub_k] = sub_v
                whitelisted_count += 1

    if privileged_keys or (rejected_keys and whitelisted_count == 0):
        bad_list = sorted(set(privileged_keys or rejected_keys))
        raise AppError("ERR_SYNC_REMOTE_PREFS_FORBIDDEN", status_code=403, params={"fields": ", ".join(bad_list)})

    defaults = config.default_user_preferences()
    raw_cur = db.get_setting("user_preferences", {})
    cur = dict(raw_cur) if isinstance(raw_cur, dict) else {}
    sprint_saved = db.get_setting("learn_sprint_config", {}) or {}

    candidate: dict[str, Any] = {}
    for section, sec_defaults in defaults.items():
        if isinstance(sec_defaults, dict):
            merged_sec = {**sec_defaults, **(cur.get(section) if isinstance(cur.get(section), dict) else {})}
            if section == "sprint_config" and isinstance(sprint_saved, dict):
                merged_sec.update(sprint_saved)
            if section in normalized_in:
                merged_sec.update(normalized_in[section])
            candidate[section] = merged_sec

    try:
        validated = config.AppPreferencesSchema.model_validate(candidate)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()) from None
    validated_dump = validated.model_dump()

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    changed = False
    for sec in normalized_in:
        if sec not in validated_dump:
            continue
        prev_sec = cur.get(sec) if isinstance(cur.get(sec), dict) else {}
        next_sec = validated_dump[sec]
        if prev_sec != next_sec or sec not in cur:
            cur[sec] = next_sec
            if sec in ("appearance", "profile"):
                cur[f"{sec}_updated_at"] = now_ms
            if prev_sec != next_sec:
                changed = True

    if changed:
        invalidate_today = False
        with db.tx():
            db.set_setting("user_preferences", cur)
            confirm_val = (
                bool(cur["interaction"]["confirm_note_write"])
                if ("interaction" in normalized_in and "confirm_note_write" in normalized_in["interaction"])
                else None
            )
            invalidate_today = apply_preferences_tx_side_effects(
                cur,
                sync_profile=("profile" in normalized_in),
                sync_sprint_from_profile_daily=(
                    "profile" in normalized_in
                    and "daily_minutes" in normalized_in["profile"]
                    and "sprint_config" not in normalized_in
                ),
                sync_sprint_config=("sprint_config" in normalized_in),
                sync_language=("appearance" in normalized_in and "language" in normalized_in["appearance"]),
                confirm_note_write=confirm_val,
                allow_tool_policy_downgrade=False,
                source="remote_prefs_patch",
            )
        run_post_preferences_invalidation(invalidate_today_plan=invalidate_today, source="remote_prefs_patch")

    return {
        "preferences": safe_remote_prefs_view(),
        "updated": changed,
        "rejected_keys": sorted(rejected_keys),
    }
