"""全局配置：数据目录、笔记库路径、Pydantic 单一配置真值（SSOT）、设置读写。"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import date as _date, datetime, time as _time, timedelta, timezone
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

log = logging.getLogger("kw.config")

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
APP_VERSION = "0.4.1"

# Canonical list of runtime user-data subdirectories stored inside data_dir()
USER_DATA_SUBDIRS: tuple[str, ...] = (
    "memories",
    "memory_v6",
    "memory_lab",
    "downloaded_kbs",
    "media_uploads",
    "visual_cache",
    "project_uploads",
    "tool_outputs",
    "workspace",
    "backups",
    "snapshots",
    "exports",
)

DAILY_MINUTES_MIN = 1
DAILY_MINUTES_MAX = 720
ROLLOVER_HOUR_MIN = 0
ROLLOVER_HOUR_MAX = 12
DEFAULT_ROLLOVER_HOUR = 0


def _reject_bool_int(v: Any) -> Any:
    if isinstance(v, bool):
        raise PydanticCustomError("ERR_CONFIG_BOOL_NOT_INT", "ERR_CONFIG_BOOL_NOT_INT")
    return v


def _reject_bool_float(v: Any) -> Any:
    import math
    if isinstance(v, bool):
        raise PydanticCustomError("ERR_CONFIG_BOOL_NOT_FLOAT", "ERR_CONFIG_BOOL_NOT_FLOAT")
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("inf", "+inf", "-inf", "infinity", "+infinity", "-infinity", "nan", "+nan", "-nan"):
            raise PydanticCustomError("ERR_CONFIG_NOT_FINITE", "ERR_CONFIG_NOT_FINITE")
    if isinstance(v, (int, float)) and (math.isnan(float(v)) or math.isinf(float(v))):
        raise PydanticCustomError("ERR_CONFIG_NOT_FINITE", "ERR_CONFIG_NOT_FINITE")
    return v


StrictIntField = Annotated[int, BeforeValidator(_reject_bool_int)]
StrictFloatField = Annotated[float, BeforeValidator(_reject_bool_float)]


class ReferencePriceEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label: str = ""
    price_in: StrictFloatField = Field(default=0.0, ge=0.0, allow_inf_nan=False)
    price_out: StrictFloatField = Field(default=0.0, ge=0.0, allow_inf_nan=False)
    price_embed: StrictFloatField | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    price_rerank: StrictFloatField | None = Field(default=None, ge=0.0, allow_inf_nan=False)


class DualTrackBudgetConfigSchema(BaseModel):
    model_config = ConfigDict(extra="ignore")

    subscription_daily_call_limit: StrictIntField = Field(default=0, ge=0)
    subscription_daily_token_limit: StrictIntField = Field(default=0, ge=0)
    payg_daily_usd_limit: StrictFloatField = Field(default=0.0, ge=0.0, allow_inf_nan=False)
    aux_daily_call_limit: StrictIntField = Field(default=0, ge=0)
    aux_use_paid_model: bool = True
    price_table: dict[str, ReferencePriceEntry] = Field(default_factory=dict)


class ProfilePrefs(BaseModel):
    model_config = ConfigDict(extra="allow")

    display_name: str = ""
    tutor_name: str = "AI 导师"
    avatar_image: str = ""
    stage: str = ""
    grade: str = ""
    major: str = ""
    learning_tracks: list[str] = Field(default_factory=list)
    symbol: str = "◇"
    bio: str = ""
    daily_minutes: StrictIntField = Field(default=60, ge=DAILY_MINUTES_MIN, le=DAILY_MINUTES_MAX)
    notation: str = "latex"
    onboarded: bool = False

    @model_validator(mode="before")
    @classmethod
    def _normalize_profile_aliases(cls, data: Any) -> Any:
        if isinstance(data, dict) and "nickname" in data:
            copied = dict(data)
            nick = copied.pop("nickname")
            if not copied.get("display_name") and nick is not None:
                copied["display_name"] = str(nick)
            return copied
        return data


HOME_LAYOUT_ZONES: frozenset[str] = frozenset({"top", "left", "right"})
HOME_LAYOUT_PRESETS: frozenset[str] = frozenset({"balanced", "review_first", "focus_minimal", "custom"})
HOME_LAYOUT_SIZES: frozenset[str] = frozenset({"compact", "standard", "wide", "tall"})
HOME_LAYOUT_MODULES: frozenset[str] = frozenset({
    "calibration", "hero", "review_guard", "learning_path",
    "extensions", "plan", "cross_insight", "flashcards",
})
HOME_LAYOUT_MAX_ITEMS = 20


class AppearancePrefs(BaseModel):
    model_config = ConfigDict(extra="allow")

    theme: Literal["light", "dark", "system", "auto"] = "light"
    ui_skin: Literal["atelier", "classic", "pure"] = "atelier"
    palette: str = "amber"
    custom_accent: str = ""
    guide_style: str = "circle"
    button_style: str = "tactile"
    accent: str = "#9A521E"
    font_body: str = "sans"
    font_size: StrictIntField = Field(default=15, ge=12, le=22)
    density: Literal["compact", "comfortable", "spacious"] = "comfortable"
    motion: StrictIntField = Field(default=2, ge=0, le=3)
    mobile_motion: StrictIntField | None = Field(default=None, ge=0, le=3)
    canvas_motif: str = "inversion_grid"
    math_scale: StrictFloatField = Field(default=1.04, ge=0.85, le=1.4, allow_inf_nan=False)
    language: Literal["zh-CN", "en", "ja"] = "zh-CN"
    home_layout: dict[str, Any] | None = None

    @field_validator("home_layout", mode="before")
    @classmethod
    def _sanitize_home_layout(cls, v: Any) -> dict[str, Any] | None:
        """轻量安全校验首页自定义布局：None 直接放行（兼容旧存档），过滤非法键与越界项且不 422 崩坏旧客户端。"""
        if v is None or not isinstance(v, dict):
            return None
        raw_ver = v.get("version", 1)
        version = raw_ver if (isinstance(raw_ver, int) and not isinstance(raw_ver, bool) and 1 <= raw_ver <= 10) else 1
        raw_preset = str(v.get("preset") or "balanced").strip().lower()
        preset = raw_preset if raw_preset in HOME_LAYOUT_PRESETS else "custom"
        raw_items = v.get("items")
        clean_items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        if isinstance(raw_items, list):
            for entry in raw_items[:HOME_LAYOUT_MAX_ITEMS]:
                if not isinstance(entry, dict):
                    continue
                mod_id = str(entry.get("id") or "").strip()
                if not mod_id or mod_id not in HOME_LAYOUT_MODULES or mod_id in seen_ids:
                    continue
                zone = str(entry.get("zone") or "").strip().lower()
                has_valid_zone = zone in HOME_LAYOUT_ZONES
                raw_size = entry.get("size")
                norm_size = raw_size.strip().lower() if isinstance(raw_size, str) else ""
                has_valid_size = norm_size in HOME_LAYOUT_SIZES
                if not (has_valid_size or has_valid_zone):
                    continue
                vis_raw = entry.get("visible", True)
                if not isinstance(vis_raw, bool):
                    vis_raw = bool(vis_raw)
                seen_ids.add(mod_id)
                item_out: dict[str, Any] = {"id": mod_id, "visible": vis_raw}
                if has_valid_zone:
                    item_out["zone"] = zone
                if has_valid_size:
                    item_out["size"] = norm_size
                clean_items.append(item_out)
        return {
            "version": version,
            "preset": preset,
            "items": clean_items,
        }


class InteractionPrefs(BaseModel):
    model_config = ConfigDict(extra="allow")

    send_on_enter: bool = True
    slash_autocomplete: bool = True
    auto_open_inspector: bool = True
    confirm_note_write: bool = True
    sound_cue: bool = False
    anim_view_morph: bool = True
    anim_sidebar_slide: bool = True
    anim_ui_expressive: bool = True
    floating_ball: bool = False


class PrivacyPrefs(BaseModel):
    model_config = ConfigDict(extra="allow")

    private_vault_enabled: bool = True
    airgapped_offline: bool = False
    local_only: bool = False
    allow_lan_services: bool = False
    allow_lan_ollama: bool = False
    allow_lan_webdav: bool = False
    private_folders: list[str] = Field(default_factory=lambda: ["_private"])
    redact_traces: bool = True

    @model_validator(mode="before")
    @classmethod
    def _normalize_privacy_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        copied = dict(data)
        has_airgap = "airgapped_offline" in copied and copied["airgapped_offline"] is not None
        has_local = "local_only" in copied and copied["local_only"] is not None
        if has_airgap and not has_local:
            copied["local_only"] = bool(copied["airgapped_offline"])
        elif has_local and not has_airgap:
            copied["airgapped_offline"] = bool(copied["local_only"])
        elif has_airgap and has_local:
            air_val = bool(copied["airgapped_offline"])
            loc_val = bool(copied["local_only"])
            if air_val != loc_val:
                # 兼容 put_preferences 将旧库 dict 与增量变更合并时两键同时出现的情况：
                # 对比当前持久化值，若仅 local_only 发生变化则采纳 local_only。
                chosen = air_val
                prev_air = False
                prev_loc = False
                try:
                    from . import db
                    saved = db.get_setting("user_preferences", {}) or {}
                    saved_priv = saved.get("privacy") if isinstance(saved, dict) else None
                    if isinstance(saved_priv, dict):
                        prev_air = bool(saved_priv.get("airgapped_offline", saved_priv.get("local_only", False)))
                        prev_loc = bool(saved_priv.get("local_only", prev_air))
                except Exception:  # noqa: BLE001
                    log.debug("Failed to read persisted privacy prefs while normalizing aliases", exc_info=True)
                if loc_val != prev_loc and air_val == prev_air:
                    chosen = loc_val
                copied["airgapped_offline"] = chosen
                copied["local_only"] = chosen
            else:
                copied["airgapped_offline"] = air_val
                copied["local_only"] = loc_val
        has_lan_local = "allow_lan_local_llm" in copied and copied["allow_lan_local_llm"] is not None
        has_lan_ollama = "allow_lan_ollama" in copied and copied["allow_lan_ollama"] is not None
        if has_lan_local:
            alias_val = bool(copied.pop("allow_lan_local_llm"))
            if not has_lan_ollama:
                copied["allow_lan_ollama"] = alias_val
            else:
                oll_val = bool(copied["allow_lan_ollama"])
                if alias_val != oll_val:
                    chosen = oll_val
                    prev_oll = False
                    try:
                        from . import db
                        saved = db.get_setting("user_preferences", {}) or {}
                        saved_priv = saved.get("privacy") if isinstance(saved, dict) else None
                        if isinstance(saved_priv, dict):
                            prev_oll = bool(saved_priv.get("allow_lan_ollama", False))
                    except Exception:  # noqa: BLE001
                        log.debug("Failed to read persisted privacy prefs while normalizing allow_lan_local_llm", exc_info=True)
                    if alias_val != prev_oll and oll_val == prev_oll:
                        chosen = alias_val
                    copied["allow_lan_ollama"] = chosen
        if copied.get("private_folders") is None:
            copied["private_folders"] = ["_private"]
        return copied


class WebSearchPrefs(BaseModel):
    model_config = ConfigDict(extra="allow")

    mode: str = "auto"
    searxng_url: str = ""
    budget: str = "medium"
    fetch_compress: bool = True


class TeachingStylePrefs(BaseModel):
    model_config = ConfigDict(extra="allow")

    base_style: Literal["guided", "direct", "rigorous", "encouraging"] = "guided"
    warmth: Literal["less", "default", "more"] = "default"
    guidance: Literal["less", "default", "more"] = "default"
    structure: Literal["less", "default", "more"] = "default"
    visual_examples: Literal["less", "default", "more"] = "default"
    visual_density: Literal["minimal", "auto", "rich"] = "auto"
    stepboard_enabled: bool = True
    figure_cards_enabled: bool = True
    custom_instructions: str = ""
    reference_saved_memories: bool = True
    reference_chat_history: bool = True

    @field_validator("custom_instructions", mode="before")
    @classmethod
    def _clamp_custom_instructions(cls, v: Any) -> str:
        if v is None:
            return ""
        return str(v).strip()[:4000]


class SprintConfigPrefs(BaseModel):
    model_config = ConfigDict(extra="allow")

    exam_date: str = ""
    daily_minutes: StrictIntField = Field(default=60, ge=DAILY_MINUTES_MIN, le=DAILY_MINUTES_MAX)
    buffer_days: StrictIntField = Field(default=3, ge=0, le=14)
    rollover_hour: StrictIntField = Field(default=DEFAULT_ROLLOVER_HOUR, ge=ROLLOVER_HOUR_MIN, le=ROLLOVER_HOUR_MAX)

    @model_validator(mode="after")
    def _validate_exam_date(self) -> "SprintConfigPrefs":
        raw = str(self.exam_date or "").strip()[:10]
        if raw:
            try:
                _date.fromisoformat(raw)
            except ValueError:
                raise PydanticCustomError(
                    "ERR_CONFIG_EXAM_DATE_INVALID",
                    "ERR_CONFIG_EXAM_DATE_INVALID",
                    {"field": "exam_date"},
                ) from None
        self.exam_date = raw
        return self


class AppPreferencesSchema(BaseModel):
    model_config = ConfigDict(extra="allow")

    profile: ProfilePrefs = Field(default_factory=ProfilePrefs)
    appearance: AppearancePrefs = Field(default_factory=AppearancePrefs)
    interaction: InteractionPrefs = Field(default_factory=InteractionPrefs)
    privacy: PrivacyPrefs = Field(default_factory=PrivacyPrefs)
    web_search: WebSearchPrefs = Field(default_factory=WebSearchPrefs)
    sprint_config: SprintConfigPrefs = Field(default_factory=SprintConfigPrefs)
    teaching_style: TeachingStylePrefs = Field(default_factory=TeachingStylePrefs)


def default_user_preferences() -> dict[str, Any]:
    return AppPreferencesSchema().model_dump()


def get_teaching_style_prefs() -> dict[str, Any]:
    """单一真值读取 user_preferences.teaching_style，异常或旧存档缺键时安全回退默认配置。"""
    defaults = TeachingStylePrefs().model_dump()
    try:
        from . import db

        prefs = db.get_setting("user_preferences", {}) or {}
        raw_ts = prefs.get("teaching_style") if isinstance(prefs, dict) else None
        if isinstance(raw_ts, dict):
            return TeachingStylePrefs.model_validate({**defaults, **raw_ts}).model_dump()
    except Exception:  # noqa: BLE001
        log.debug("Failed reading persisted teaching_style prefs; falling back to defaults", exc_info=True)
    return defaults


_last_privacy_prefs: dict[str, dict[str, Any]] = {}
_privacy_fast_cache: tuple[Any, dict[str, Any]] | None = None


def get_privacy_prefs() -> dict[str, Any]:
    """Single source of truth for reading user_preferences.privacy (fail-closed on DB error)."""
    global _privacy_fast_cache
    defaults = PrivacyPrefs().model_dump()
    env_key = (os.environ.get("KW_DATA") or "").strip() or "__default__"
    try:
        from . import db

        live_conn = db._conn if getattr(db, "_conn_key", None) == os.environ.get("KW_DATA") else None
        cache_token = None
        if live_conn is not None:
            try:
                cache_token = (
                    env_key,
                    db.get_setting,
                    id(live_conn),
                    live_conn.total_changes,
                    int(time.monotonic() * 4),
                )
            except Exception:  # noqa: BLE001
                cache_token = None
        if cache_token is not None and _privacy_fast_cache is not None and _privacy_fast_cache[0] == cache_token:
            return dict(_privacy_fast_cache[1])

        prefs = db.get_setting("user_preferences", {}) or {}
        raw = prefs.get("privacy") if isinstance(prefs, dict) else None
        if isinstance(raw, dict):
            merged = {**defaults, **raw}
            if "airgapped_offline" in raw and "local_only" not in raw:
                merged["local_only"] = bool(raw["airgapped_offline"])
            elif "local_only" in raw and "airgapped_offline" not in raw:
                merged["airgapped_offline"] = bool(raw["local_only"])
            if "allow_lan_local_llm" in raw and "allow_lan_ollama" not in raw:
                merged["allow_lan_ollama"] = bool(raw["allow_lan_local_llm"])
            _last_privacy_prefs[env_key] = dict(merged)
            if cache_token is not None:
                _privacy_fast_cache = (cache_token, dict(merged))
            return merged
        _last_privacy_prefs[env_key] = dict(defaults)
        if cache_token is not None:
            _privacy_fast_cache = (cache_token, dict(defaults))
        return defaults
    except Exception as exc:  # noqa: BLE001
        log.warning("Failed to read privacy preferences from settings; failing closed: %s", exc)
        cached = _last_privacy_prefs.get(env_key)
        base = dict(cached) if isinstance(cached, dict) else dict(defaults)
        base["airgapped_offline"] = True
        base["local_only"] = True
        base["private_vault_enabled"] = True
        base["allow_lan_services"] = False
        base["allow_lan_ollama"] = False
        base["allow_lan_webdav"] = False
        return base


def _read_privacy_prefs() -> dict[str, Any]:
    return get_privacy_prefs()


def is_private_vault_enabled() -> bool:
    """是否启用私密目录隔离保护（默认开启）。"""
    return bool(_read_privacy_prefs().get("private_vault_enabled", True))


def is_airgapped_offline() -> bool:
    """是否启用纯断网模式（独立于私密目录开关，默认关闭）。"""
    priv = _read_privacy_prefs()
    if "airgapped_offline" in priv:
        return bool(priv.get("airgapped_offline"))
    return bool(priv.get("local_only", False))


def is_lan_allowed(service: str = "") -> bool:
    """是否显式允许访问局域网服务（默认拒绝，Fail-Closed）。"""
    priv = _read_privacy_prefs()
    if bool(priv.get("allow_lan_services", False)):
        return True
    svc = str(service or "").strip().lower()
    if svc in ("ollama", "llm", "model", "local_llm"):
        return bool(priv.get("allow_lan_ollama", False) or priv.get("allow_lan_local_llm", False))
    if svc in ("webdav", "sync", "dav"):
        return bool(priv.get("allow_lan_webdav", False))
    return False


def local_now() -> datetime:
    """返回当前本地时区感知的 datetime（统一时钟入口，支持 KW_SIM_NOW 仿真时钟或测试注入）。"""
    sim_raw = (os.environ.get("KW_SIM_NOW") or "").strip()
    if sim_raw:
        try:
            dt = datetime.fromisoformat(sim_raw.replace("Z", "+00:00"))
            local_tz = datetime.now().astimezone().tzinfo
            return dt.replace(tzinfo=local_tz) if dt.tzinfo is None else dt.astimezone(local_tz)
        except ValueError:
            log.debug("Ignoring invalid KW_SIM_NOW value: %s", sim_raw)
    return datetime.now().astimezone()


def utc_now() -> datetime:
    """返回当前 UTC aware datetime（统一时钟入口，自动尊重 KW_SIM_NOW 仿真时钟）。"""
    return local_now().astimezone(timezone.utc)


def get_rollover_hour() -> int:
    """读取全站统一切日时间（0..12，默认 0 点）。"""
    from . import db

    for getter in (
        lambda: (db.get_setting("learn_sprint_config", {}) or {}).get("rollover_hour"),
        lambda: ((db.get_setting("user_preferences", {}) or {}).get("sprint_config") or {}).get("rollover_hour"),
        lambda: db.get_setting("rollover_hour", None),
    ):
        try:
            raw = getter()
            if raw is not None and not isinstance(raw, bool):
                val = int(raw)
                if ROLLOVER_HOUR_MIN <= val <= ROLLOVER_HOUR_MAX:
                    return val
        except (TypeError, ValueError):
            continue
    return DEFAULT_ROLLOVER_HOUR


def logical_today(now_dt: datetime | None = None, rollover_hour: int | None = None) -> _date:
    """按切日时间（rollover_hour）计算逻辑自然日；默认使用本地当前时间与配置切日点。"""
    cur_local = local_now()
    tz = cur_local.tzinfo
    if now_dt is None:
        dt = cur_local
    elif now_dt.tzinfo is None:
        dt = now_dt.replace(tzinfo=tz)
    else:
        dt = now_dt.astimezone(tz)
    rh = get_rollover_hour() if rollover_hour is None else int(rollover_hour)
    eff = dt - timedelta(days=1) if dt.hour < rh else dt
    return eff.date()


def logical_day_bounds_utc(
    d: _date | str | None = None,
    rollover_hour: int | None = None,
    *,
    tz=None,
) -> tuple[datetime, datetime]:
    """返回逻辑日 d 对应的 [start_utc, end_utc) 左闭右开 UTC 边界。"""
    rh = get_rollover_hour() if rollover_hour is None else int(rollover_hour)
    tz_use = tz if tz is not None else local_now().tzinfo
    if d is None:
        day_obj = logical_today(rollover_hour=rh)
    elif isinstance(d, str):
        day_obj = _date.fromisoformat(d[:10])
    else:
        day_obj = d
    start_local = datetime.combine(day_obj, _time(rh, 0, 0), tzinfo=tz_use)
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def parse_utc_dt(ts: str | None) -> datetime | None:
    """解析 ISO 时间戳并归一化为 UTC aware datetime；naive 视为 UTC。"""
    raw = str(ts or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def iso_to_logical_date(ts: str | None, rollover_hour: int | None = None) -> str:
    """将 ISO 时间戳（含 UTC Z 或偏移量）转为本地逻辑日 YYYY-MM-DD。"""
    dt_utc = parse_utc_dt(ts)
    if dt_utc is not None:
        return logical_today(dt_utc, rollover_hour=rollover_hour).isoformat()
    raw = str(ts or "").strip()
    return raw[:10] if len(raw) >= 10 else ""

_ensured_dirs: set[str] = set()


def _ensure_dir(p: Path) -> Path:
    """同一目录只 mkdir 一次（热路径上反复 mkdir 是一次多余的文件系统系统调用）。"""
    key = str(p)
    if key not in _ensured_dirs:
        p.mkdir(parents=True, exist_ok=True)
        _ensured_dirs.add(key)
    return p


def _is_testing_env() -> bool:
    return (os.environ.get("KW_TESTING") or "").strip().lower() in ("1", "true", "yes")


def data_dir() -> Path:
    env = (os.environ.get("KW_DATA") or "").strip()
    if not env:
        if _is_testing_env():
            raise RuntimeError("KW_DATA must be explicitly set when KW_TESTING=1")
        p = BACKEND_DIR / "data"
    else:
        p = Path(env)
    return _ensure_dir(p)


def db_path() -> Path:
    return data_dir() / "kw.sqlite"


def vault_dir() -> Path:
    """笔记库目录（Obsidian 兼容）。可通过设置 vault_path 或环境变量 KW_VAULT 修改。"""
    env = (os.environ.get("KW_VAULT") or "").strip()
    if env:
        p = Path(env)
    elif _is_testing_env():
        raise RuntimeError("KW_VAULT must be explicitly set when KW_TESTING=1")
    else:
        from .db import get_setting  # 延迟导入，避免循环
        custom = get_setting("vault_path")
        p = Path(custom) if custom else data_dir() / "vault"
    return _ensure_dir(p)


def frontend_dir() -> Path:
    return PROJECT_DIR / "frontend"


def skills_dir() -> Path:
    return _ensure_dir(data_dir() / "skills")


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def loads(s, default=None):
    if s is None or s == "":
        return default
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default
