"""KnowWeave local-only Sanitized Crash Bundle (.zip) builder and 5-class leak auditor.

Design invariants (ADR-0008 / Ticket 25):
1. Voluntary, user-triggered local export only — zero background telemetry or outbound HTTP.
2. Allowlist-only collection — never queries note bodies, `_private/` vault content, chat
   messages, prompts, or stored API keys/tokens.
3. Defense-in-depth scrubbing across all 5 sensitive classes before writing any archive entry:
   - Class 1: User note bodies (ordinary & `_private/`)
   - Class 2: Chat conversation messages
   - Class 3: API keys, bearer/JWT tokens, Zhipu `id.secret`, `kwdev_` device tokens
   - Class 4: OS usernames and absolute Windows/macOS/Linux home paths
   - Class 5: Private LAN IPv4 addresses (`192.168.x.x`, `10.x.x.x`, `172.16-31.x.x`, `100.64-127.x.x`, `169.254.x.x`, `127.x.x.x`)
"""
from __future__ import annotations

import getpass
import io
import json
import logging
import os
import platform
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import config, db
from .providers import registry

log = logging.getLogger("kw.crash_bundle")

BUNDLE_FORMAT = "knowweave_sanitized_crash_bundle_v1"
TELEMETRY_POLICY = "zero_background_telemetry_manual_local_export_only"
_MAX_AUDIT_MEMBER_BYTES = 10 * 1024 * 1024

# ------------------------------------------------------------------ Regex detectors & scrubbers
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # OpenAI / Anthropic / DeepSeek / generic sk- keys
    (re.compile(r"\bsk-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_-]{8,}\b", re.IGNORECASE), "[REDACTED_KEY]"),
    # Google Gemini API keys
    (re.compile(r"\bAIza[0-9A-Za-z_-]{16,}\b"), "[REDACTED_KEY]"),
    # GitHub personal / OAuth / fine-grained tokens
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,})\b"), "[REDACTED_KEY]"),
    # KnowWeave paired device / sync tokens
    (re.compile(r"\bkw(?:dev|syn|tok|pair)_[A-Za-z0-9._-]{6,}\b", re.IGNORECASE), "[REDACTED_KEY]"),
    # HuggingFace / Slack / AWS keys
    (re.compile(r"\b(?:hf_[A-Za-z0-9]{16,}|xox[baprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16})\b"), "[REDACTED_KEY]"),
    # Zhipu / GLM `hex_id.secret` keys
    (re.compile(r"\b[0-9a-fA-F]{20,40}\.[A-Za-z0-9_-]{12,40}\b"), "[REDACTED_KEY]"),
    # JWT tokens
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED_TOKEN]"),
    # Authorization headers
    (re.compile(r"\b(?:Bearer|Token|Basic)\s+[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE), "[REDACTED_AUTH]"),
    # URI embedded userinfo credentials (https://user:pass@host)
    (re.compile(r"\b((?:https?|wss?|ftp|sftp)://)[^/\s:@\"'<>]+:[^/\s@\"'<>]+@", re.IGNORECASE), r"\1[REDACTED_AUTH]@"),
    # Key-value secret assignments
    (
        re.compile(
            r"""(["']?(?:api[_-]?key|secret|password|passphrase|access[_-]?token|refresh[_-]?token|device[_-]?token|token|authorization)["']?\s*[:=]\s*["']?)([^"',\s}\]]+)""",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
)

_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    # file:// local URIs (including spaced folder segments)
    re.compile(
        r"\bfile://[^\s\"'<>|,;)}\]]+(?:(?: +[^\s\"'<>|,;)}\]\\/:]+){1,3}/[^\s\"'<>|,;)}\]]*)*",
        re.IGNORECASE,
    ),
    # Windows drive backslash paths (including spaced folder segments like C:\Users\John Doe\Documents\...)
    re.compile(
        r"[A-Za-z]:\\[^\s\"'<>|,;)}\]]+(?:(?: +[^\s\"'<>|,;)}\]\\/:]+){1,3}\\[^\s\"'<>|,;)}\]]*)*"
    ),
    # Windows drive forward-slash paths (any drive letter, avoiding URL schemes like https://)
    re.compile(
        r"(?<![A-Za-z0-9_])[A-Za-z]:/[^\s\"'<>|,;)}\]]+(?:(?: +[^\s\"'<>|,;)}\]\\/:]+){1,3}/[^\s\"'<>|,;)}\]]*)*"
    ),
    # UNC network paths
    re.compile(
        r"\\\\[A-Za-z0-9._-]+\\[^\s\"'<>|,;)}\]]+(?:(?: +[^\s\"'<>|,;)}\]\\/:]+){1,3}\\[^\s\"'<>|,;)}\]]*)*"
    ),
    # Unix / macOS / Android home & system paths (including spaced folder segments)
    re.compile(
        r"/(?:Users|home|var|data|storage|sdcard|Android|private/var|mnt/[a-zA-Z])/[^\s\"'<>|,;)}\]]+(?:(?: +[^\s\"'<>|,;)}\]\\/:]+){1,3}/[^\s\"'<>|,;)}\]]*)*"
    ),
)

_PRIVATE_LAN_IPV4_RE = re.compile(
    r"\b(?:"
    r"192\.168\.\d{1,3}\.\d{1,3}|"
    r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
    r"172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|"
    r"100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}|"
    r"169\.254\.\d{1,3}\.\d{1,3}|"
    r"127\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r")(?::\d{1,5})?\b"
)
_PRIVATE_LAN_IPV6_RE = re.compile(
    r"(?<![A-Fa-f0-9:])(?:\[)?(?:fe[89ab][0-9a-f]|f[cd][0-9a-f]{2}):[0-9a-f:]{1,39}(?:%[A-Za-z0-9_.-]+)?(?:\])?(?::\d{1,5})?(?![A-Fa-f0-9:])",
    re.IGNORECASE,
)

_UUID_RE = re.compile(r"\b([0-9a-f]{6})[0-9a-f]{2}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)
_ERR_CODE_RE = re.compile(r"\bERR_[A-Z0-9_]{2,48}\b")
_SAFE_IDENT_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,64}$")

_SAFE_TABLES: tuple[str, ...] = (
    "notes",
    "sessions",
    "messages",
    "concepts",
    "concept_links",
    "review_cards",
    "questions",
    "question_sets",
    "memory_items",
    "plugins",
    "traces",
    "drafts",
    "study_drafts",
    "media_lessons",
    "knowledge_bases",
    "documents",
    "chunks",
)

_SAFE_PREF_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "appearance": (
        "theme",
        "ui_skin",
        "palette",
        "font_body",
        "font_size",
        "math_scale",
        "density",
        "motion",
        "mobile_motion",
        "canvas_motif",
        "language",
    ),
    "interaction": (
        "send_on_enter",
        "slash_autocomplete",
        "auto_open_inspector",
        "confirm_note_write",
        "sound_cue",
    ),
    "privacy": (
        "private_vault_enabled",
        "airgapped_offline",
        "allow_lan_ollama",
        "allow_lan_webdav",
        "redact_traces",
    ),
    "sprint_config": ("daily_minutes", "buffer_days", "rollover_hour"),
}


def _collect_local_usernames(extra_usernames: Iterable[str] = ()) -> list[str]:
    candidates: set[str] = set()
    for getter in (
        lambda: getpass.getuser(),
        lambda: os.environ.get("USERNAME", ""),
        lambda: os.environ.get("USER", ""),
        lambda: Path.home().name,
    ):
        try:
            val = str(getter() or "").strip()
            if len(val) >= 2:
                candidates.add(val)
        except Exception as exc:  # noqa: BLE001
            log.warning("Failed to inspect local username candidate: %s", exc)
    try:
        prefs = db.get_setting("user_preferences", {}) or {}
        if isinstance(prefs, dict):
            disp = str((prefs.get("profile") or {}).get("display_name") or "").strip()
            if len(disp) >= 2:
                candidates.add(disp)
    except Exception as exc:  # noqa: BLE001
        log.warning("Failed to read display_name for username scrubbing: %s", exc)
    for u in extra_usernames:
        s = str(u or "").strip()
        if len(s) >= 2:
            candidates.add(s)
    # Longest first so compound usernames scrub before substrings
    return sorted(candidates, key=len, reverse=True)


def sanitize_diagnostic_text(
    text: Any,
    *,
    extra_usernames: Iterable[str] = (),
    scrub_usernames: bool = True,
) -> str:
    """Scrub API keys/tokens, absolute home paths, OS usernames, and private LAN IPv4 addresses."""
    s = str(text or "")
    if not s:
        return ""
    for pat, repl in _SECRET_PATTERNS:
        s = pat.sub(repl, s)

    # Scrub configured vault/data/home directory paths first (case-insensitive for Windows, handles spaces)
    for dir_getter in (config.vault_dir, config.data_dir, Path.home):
        try:
            dstr = str(dir_getter())
            if dstr and len(dstr) >= 4:
                for variant in dict.fromkeys((dstr, dstr.replace("\\", "/"))):
                    s = re.sub(re.escape(variant), "[LOCAL_PATH]", s, flags=re.IGNORECASE)
        except Exception as exc:  # noqa: BLE001
            log.warning("Failed to resolve local directory path for scrubbing: %s", exc)

    usernames = _collect_local_usernames(extra_usernames) if scrub_usernames else []
    # Scrub space-containing usernames with a bracket-free sentinel before path regexes so
    # paths like "C:\Users\John Doe\Documents\..." collapse completely into [LOCAL_PATH]
    has_spaced_sentinel = False
    for uname in usernames:
        if " " in uname:
            escaped = re.escape(uname)
            replaced = re.sub(rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])", "__KW_OS_USER__", s, flags=re.IGNORECASE)
            if replaced != s:
                has_spaced_sentinel = True
                s = replaced

    for pat in _PATH_PATTERNS:
        s = pat.sub("[LOCAL_PATH]", s)
    if has_spaced_sentinel:
        s = s.replace("__KW_OS_USER__", "[OS_USER]")
    s = _PRIVATE_LAN_IPV4_RE.sub("[REDACTED_LAN]", s)
    s = _PRIVATE_LAN_IPV6_RE.sub("[REDACTED_LAN]", s)
    s = _UUID_RE.sub(r"\1...", s)

    for uname in usernames:
        escaped = re.escape(uname)
        # Identifier-aware boundaries protect snake_case JSON/schema tokens (e.g. sqlite_user_version)
        s = re.sub(rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])", "[OS_USER]", s, flags=re.IGNORECASE)
    return s


def _sanitize_value(
    val: Any,
    *,
    extra_usernames: Iterable[str] = (),
    depth: int = 0,
    scrub_keys_usernames: bool = False,
) -> Any:
    if depth > 6:
        return "[TRUNCATED]"
    if val is None or isinstance(val, (bool, int, float)):
        return val
    if isinstance(val, str):
        return sanitize_diagnostic_text(val, extra_usernames=extra_usernames, scrub_usernames=True)[:320]
    if isinstance(val, list):
        return [
            _sanitize_value(item, extra_usernames=extra_usernames, depth=depth + 1, scrub_keys_usernames=scrub_keys_usernames)
            for item in val[:80]
        ]
    if isinstance(val, dict):
        out: dict[str, Any] = {}
        for k, v in list(val.items())[:80]:
            sk = sanitize_diagnostic_text(str(k), extra_usernames=extra_usernames, scrub_usernames=scrub_keys_usernames)[:64]
            out[sk] = _sanitize_value(v, extra_usernames=extra_usernames, depth=depth + 1, scrub_keys_usernames=scrub_keys_usernames)
        return out
    return sanitize_diagnostic_text(str(val), extra_usernames=extra_usernames, scrub_usernames=True)[:200]


def _classify_trace_error(raw_err: str) -> str:
    """Map raw trace error string into a strictly bounded error code/category (never raw user prose)."""
    s = str(raw_err or "").strip()
    if not s:
        return "UNKNOWN_ERROR"
    m = _ERR_CODE_RE.search(s)
    if m:
        return m.group(0)
    low = s.lower()
    if "timeout" in low or "timed out" in low:
        return "ERR_TIMEOUT"
    if "401" in low or "403" in low or "unauthorized" in low or "api key" in low or "auth" in low:
        return "ERR_AUTH"
    if "429" in low or "rate limit" in low:
        return "ERR_RATE_LIMIT"
    if "sqlite" in low or "database" in low or "integrity" in low:
        return "ERR_SQLITE"
    if "connect" in low or "network" in low or "dns" in low or "refused" in low:
        return "ERR_NETWORK"
    if "404" in low or "400" in low or "422" in low or "validation" in low:
        return "ERR_HTTP_4XX"
    if "500" in low or "502" in low or "503" in low or "504" in low:
        return "ERR_HTTP_5XX"
    return "ERR_RUNTIME"


def _collect_sqlite_health() -> tuple[int, str]:
    user_ver = 0
    quick_check = "unknown"
    try:
        row_v = db.q1("PRAGMA user_version")
        if isinstance(row_v, dict) and row_v:
            user_ver = int(next(iter(row_v.values())) or 0)
    except Exception:  # noqa: BLE001
        user_ver = 0
    try:
        rows_qc = db.q("PRAGMA quick_check(1)")
        if rows_qc and isinstance(rows_qc[0], dict):
            raw_qc = str(next(iter(rows_qc[0].values())) or "ok")
            quick_check = "ok" if raw_qc.strip().lower() == "ok" else sanitize_diagnostic_text(raw_qc)[:120]
    except Exception:  # noqa: BLE001
        quick_check = "error"
    return user_ver, quick_check


def _collect_table_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for tbl in _SAFE_TABLES:
        try:
            row = db.q1(f"SELECT COUNT(*) AS c FROM {tbl}")  # noqa: S608 — fixed static allowlist
            counts[tbl] = int((row or {}).get("c") or 0)
        except Exception:  # noqa: BLE001
            counts[tbl] = 0
    return counts


def _collect_error_summary() -> dict[str, Any]:
    rows = db.q(
        "SELECT kind, name, error, latency_ms, created FROM traces "
        "WHERE error IS NOT NULL AND TRIM(error) != '' "
        "ORDER BY created DESC LIMIT 200"
    )
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in rows:
        raw_kind = str(r.get("kind") or "other").strip().lower()
        kind = raw_kind if raw_kind in ("llm", "tool", "system", "http", "plugin") else "other"
        raw_name = str(r.get("name") or "op").strip()
        clean_name = sanitize_diagnostic_text(raw_name)
        if not _SAFE_IDENT_RE.match(clean_name):
            clean_name = "op"
        err_code = _classify_trace_error(str(r.get("error") or ""))
        key = (kind, clean_name, err_code)
        bucket = grouped.get(key)
        lat = int(r.get("latency_ms") or 0)
        ts = str(r.get("created") or "")[:32]
        if bucket is None:
            bucket = {
                "kind": kind,
                "name": clean_name,
                "error_code": err_code,
                "count": 0,
                "total_latency_ms": 0,
                "last_seen": ts,
            }
            grouped[key] = bucket
        bucket["count"] += 1
        bucket["total_latency_ms"] += max(0, lat)
        if ts > bucket["last_seen"]:
            bucket["last_seen"] = ts

    by_error = [
        {
            "kind": b["kind"],
            "name": b["name"],
            "error_code": b["error_code"],
            "count": b["count"],
            "avg_latency_ms": round(b["total_latency_ms"] / max(1, b["count"]), 1),
            "last_seen": b["last_seen"],
        }
        for b in sorted(grouped.values(), key=lambda x: (-x["count"], x["error_code"]))
    ]
    return {
        "total_errors": len(rows),
        "unique_signatures": len(by_error),
        "by_error": by_error,
    }


def _collect_safe_preferences() -> dict[str, dict[str, Any]]:
    raw = db.get_setting("user_preferences", {}) or {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for sec, keys in _SAFE_PREF_ALLOWLIST.items():
        src = raw.get(sec)
        if not isinstance(src, dict):
            continue
        sec_out: dict[str, Any] = {}
        for k in keys:
            if k in src and isinstance(src[k], (bool, int, float, str, type(None))):
                val = src[k]
                if isinstance(val, str):
                    val = sanitize_diagnostic_text(val)[:48]
                sec_out[k] = val
        out[sec] = sec_out
    return out


def _collect_models_and_plugins_summary(
    safe_state: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    models = registry.list_models()
    by_provider: dict[str, int] = {}
    enabled_cnt = 0
    with_key_cnt = 0
    for m in models:
        prov = str(m.get("provider") or "unknown").strip().lower()[:32]
        by_provider[prov] = by_provider.get(prov, 0) + 1
        if m.get("enabled"):
            enabled_cnt += 1
        if m.get("has_key"):
            with_key_cnt += 1
    models_summary = {
        "total": len(models),
        "enabled": enabled_cnt,
        "with_key": with_key_cnt,
        "by_provider": by_provider,
    }

    sm = safe_state if safe_state is not None else get_safe_mode_state()
    plugins_summary = {
        "builtin_total": int(sm.get("builtin_plugins_total") or 0),
        "builtin_enabled": int(sm.get("builtin_plugins_enabled") or 0),
        "custom_total": int(sm.get("custom_plugins_total") or 0),
        "custom_enabled": int(sm.get("custom_plugins_enabled") or 0),
        "custom_paused_by_safe_mode": int(sm.get("paused_plugin_count") or 0),
    }
    return models_summary, plugins_summary


def _collect_loaded_routers() -> list[str]:
    try:
        from . import main as _main
        loaded = getattr(_main, "loaded", None)
        if isinstance(loaded, list) and loaded:
            return sorted(str(x) for x in loaded)
    except Exception as exc:  # noqa: BLE001
        log.warning("Failed to collect loaded routers for crash bundle: %s", exc)
    return ["system"]


def _sanitize_client_diagnostics(client_diagnostics: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(client_diagnostics, dict):
        return {"provided": False}
    bg_raw = client_diagnostics.get("bootGuard") or client_diagnostics.get("boot_guard") or {}
    bg_safe: dict[str, Any] = {}
    if isinstance(bg_raw, dict):
        for k in (
            "safeMode",
            "consecutiveFailures",
            "rendererRecoveries",
            "bootReady",
            "stableCleared",
            "storagePersisted",
            "thirdPartyPluginsPaused",
            "enteredReason",
        ):
            if k in bg_raw:
                bg_safe[k] = _sanitize_value(bg_raw[k])

    shader_raw = client_diagnostics.get("shaderState") or client_diagnostics.get("shader_state") or {}
    shader_safe: dict[str, Any] = {}
    if isinstance(shader_raw, dict):
        for k in ("motif", "configuredMotion", "effectiveMotion", "mobile", "focusMode", "loopRunning", "safeMode"):
            if k in shader_raw:
                shader_safe[k] = _sanitize_value(shader_raw[k])

    raw_events = client_diagnostics.get("recent_events") or client_diagnostics.get("recentEvents") or []
    events_safe: list[dict[str, Any]] = []
    if isinstance(raw_events, list):
        for ev in raw_events[-40:]:
            if isinstance(ev, dict):
                events_safe.append(
                    {
                        "ts": sanitize_diagnostic_text(str(ev.get("ts") or ""))[:40],
                        "level": sanitize_diagnostic_text(str(ev.get("level") or "info"))[:16],
                        "msg": sanitize_diagnostic_text(str(ev.get("msg") or ""))[:240],
                    }
                )

    out: dict[str, Any] = {
        "provided": True,
        "viewport": sanitize_diagnostic_text(str(client_diagnostics.get("viewport") or ""))[:32],
        "dpr": float(client_diagnostics.get("dpr") or 1) if isinstance(client_diagnostics.get("dpr"), (int, float)) else 1,
        "is_native_mobile": bool(client_diagnostics.get("isNativeMobile", False)),
        "theme": sanitize_diagnostic_text(str(client_diagnostics.get("theme") or ""))[:24],
        "skin": sanitize_diagnostic_text(str(client_diagnostics.get("skin") or ""))[:24],
        "palette": sanitize_diagnostic_text(str(client_diagnostics.get("palette") or ""))[:24],
        "language": sanitize_diagnostic_text(str(client_diagnostics.get("language") or ""))[:16],
        "boot_guard": bg_safe,
        "shader_state": shader_safe,
        "recent_events": events_safe,
    }
    return out


def build_sanitized_crash_bundle(
    *,
    client_diagnostics: dict[str, Any] | None = None,
) -> tuple[bytes, str]:
    """Build a purely local, 5-class-sanitized `.zip` crash bundle in memory."""
    now_utc = datetime.now(timezone.utc)
    stamp = now_utc.strftime("%Y%m%d-%H%M%S")
    filename = f"knowweave-crash-bundle-{stamp}.zip"

    user_ver, quick_check = _collect_sqlite_health()
    sm_full = get_safe_mode_state()
    models_summary, plugins_summary = _collect_models_and_plugins_summary(sm_full)
    safe_mode_summary = {
        "active": bool(sm_full["active"]),
        "consecutive_failures": int(sm_full["consecutive_failures"]),
        "paused_plugin_count": int(sm_full["paused_plugin_count"]),
        "entered_at": sanitize_diagnostic_text(sm_full["entered_at"])[:40],
        "reason": sanitize_diagnostic_text(sm_full["reason"])[:64],
    }
    key_storage = "unknown"
    try:
        key_storage = str((registry.get_secret_storage_status() or {}).get("backend") or "unknown")[:32]
    except Exception:  # noqa: BLE001
        key_storage = "unknown"

    runtime_summary = {
        "app_version": config.APP_VERSION,
        "python_version": platform.python_version(),
        "os_family": platform.system() or "unknown",
        "os_release": sanitize_diagnostic_text(platform.release() or "")[:48],
        "machine": platform.machine() or "unknown",
        "routers": _collect_loaded_routers(),
        "sqlite_user_version": user_ver,
        "sqlite_quick_check": quick_check,
        "key_storage_backend": key_storage,
        "safe_mode": safe_mode_summary,
        "telemetry": {
            "silent_upload_enabled": False,
            "external_endpoints": [],
        },
        "preferences_flags": _collect_safe_preferences(),
        "models_summary": models_summary,
        "plugins_summary": plugins_summary,
    }
    db_counts = _collect_table_counts()
    error_summary = _collect_error_summary()
    client_diag = _sanitize_client_diagnostics(client_diagnostics)

    archive_files = [
        "manifest.json",
        "runtime_summary.json",
        "db_table_counts.json",
        "error_summary.json",
        "client_diagnostics.json",
        "README_PRIVACY.txt",
    ]
    manifest = {
        "bundle_format": BUNDLE_FORMAT,
        "generated_at_utc": now_utc.isoformat(timespec="seconds"),
        "telemetry_policy": TELEMETRY_POLICY,
        "redaction_classes": [
            "note_bodies",
            "chat_messages",
            "api_keys_and_tokens",
            "os_username_and_home_paths",
            "private_lan_ipv4",
        ],
        "files": archive_files,
    }
    readme_text = (
        "KnowWeave Sanitized Crash Bundle (Local Export Only)\n"
        "====================================================\n"
        "- Generated voluntarily on your local device. KnowWeave NEVER uploads diagnostics silently.\n"
        "- Excluded by construction: Vault note prose (including _private/), chat conversation bodies,\n"
        "  prompts/outputs, API keys, bearer/device tokens, OS username/home paths, and private LAN IPv4.\n"
        "- Included for troubleshooting: app/schema versions, SQLite quick_check, anonymized table counts,\n"
        "  safe-mode state, aggregated error codes, and scrubbed client runtime events.\n"
    )

    # Sanitize dynamic sections while keeping fixed schema keys & fixed status enums ("ok") intact
    safe_runtime = _sanitize_value(runtime_summary)
    if quick_check == "ok":
        safe_runtime["sqlite_quick_check"] = "ok"

    entries: dict[str, str] = {
        "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2),
        "runtime_summary.json": json.dumps(safe_runtime, ensure_ascii=False, indent=2),
        "db_table_counts.json": json.dumps(db_counts, ensure_ascii=False, indent=2),
        "error_summary.json": json.dumps(_sanitize_value(error_summary), ensure_ascii=False, indent=2),
        "client_diagnostics.json": json.dumps(_sanitize_value(client_diag), ensure_ascii=False, indent=2),
        "README_PRIVACY.txt": readme_text,
    }

    # Final fail-closed scrubbing pass over serialized archive entries (secrets, paths, LAN IPs;
    # usernames were already scrubbed per string value without mutating static JSON schema keys)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in archive_files:
            content = sanitize_diagnostic_text(entries[fname], scrub_usernames=False)
            zf.writestr(fname, content.encode("utf-8"))
    return buf.getvalue(), filename


def audit_zip_for_sensitive_leaks(
    zip_bytes: bytes,
    *,
    note_phrases: Iterable[str] = (),
    chat_phrases: Iterable[str] = (),
    secret_tokens: Iterable[str] = (),
    usernames_or_paths: Iterable[str] = (),
    private_ips: Iterable[str] = (),
) -> dict[str, list[str]]:
    """Full-text audit of every file inside a crash-bundle zip across all 5 sensitive classes."""
    findings: dict[str, list[str]] = {
        "note_bodies": [],
        "chat_messages": [],
        "api_keys_and_tokens": [],
        "os_username_and_home_paths": [],
        "private_lan_ipv4": [],
    }
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        for info in zf.infolist():
            member = info.filename
            with zf.open(info, "r") as fp:
                raw = fp.read(_MAX_AUDIT_MEMBER_BYTES + 1)
            if len(raw) > _MAX_AUDIT_MEMBER_BYTES:
                raise ValueError(
                    f"Crash bundle member {member!r} exceeds maximum audit read limit ({_MAX_AUDIT_MEMBER_BYTES} bytes)"
                )
            text = raw.decode("utf-8", errors="replace")
            low = text.lower()

            for phrase in note_phrases:
                if phrase and phrase.lower() in low:
                    findings["note_bodies"].append(f"{member}:note_phrase")
            for phrase in chat_phrases:
                if phrase and phrase.lower() in low:
                    findings["chat_messages"].append(f"{member}:chat_phrase")
            for tok in secret_tokens:
                if tok and tok in text:
                    findings["api_keys_and_tokens"].append(f"{member}:secret_literal")
            for pat, _ in _SECRET_PATTERNS[:8]:
                if pat.search(text):
                    findings["api_keys_and_tokens"].append(f"{member}:secret_pattern")
            for marker in usernames_or_paths:
                if marker and marker.lower() in low:
                    findings["os_username_and_home_paths"].append(f"{member}:user_or_path_literal")
            for pat in _PATH_PATTERNS:
                if pat.search(text):
                    findings["os_username_and_home_paths"].append(f"{member}:path_pattern")
            for ip in private_ips:
                if ip and ip in text:
                    findings["private_lan_ipv4"].append(f"{member}:ip_literal")
            if _PRIVATE_LAN_IPV4_RE.search(text) or _PRIVATE_LAN_IPV6_RE.search(text):
                findings["private_lan_ipv4"].append(f"{member}:ip_pattern")
    return findings


def get_safe_mode_state() -> dict[str, Any]:
    """Return current persisted local Safe Mode state and anonymized plugin counts."""
    raw = db.get_setting("safe_mode_state", {}) or {}
    if not isinstance(raw, dict):
        raw = {}
    paused_ids = [str(x) for x in (raw.get("paused_plugin_ids") or []) if str(x).strip()]
    p_rows = db.q("SELECT builtin, enabled FROM plugins")
    builtin_total = sum(1 for r in p_rows if r.get("builtin"))
    custom_total = sum(1 for r in p_rows if not r.get("builtin"))
    custom_enabled = sum(1 for r in p_rows if not r.get("builtin") and r.get("enabled"))
    builtin_enabled = sum(1 for r in p_rows if r.get("builtin") and r.get("enabled"))
    return {
        "active": bool(raw.get("active")),
        "consecutive_failures": int(raw.get("consecutive_failures") or 0),
        "reason": sanitize_diagnostic_text(raw.get("reason") or "")[:64],
        "entered_at": str(raw.get("entered_at") or "")[:40],
        "exited_at": str(raw.get("exited_at") or "")[:40],
        "paused_plugin_ids": paused_ids,
        "paused_plugin_count": len(paused_ids),
        "custom_plugins_total": custom_total,
        "custom_plugins_enabled": custom_enabled,
        "builtin_plugins_total": builtin_total,
        "builtin_plugins_enabled": builtin_enabled,
    }


def set_safe_mode_state(
    *,
    enabled: bool,
    consecutive_failures: int | None = None,
    reason: str = "",
    restore_plugins: bool = True,
) -> dict[str, Any]:
    """Toggle local Safe Recovery Mode: pause/restore non-builtin plugins without deleting any data."""
    from .harness import plugins as _plugins

    _plugins.seed_plugins()
    prev = db.get_setting("safe_mode_state", {}) or {}
    if not isinstance(prev, dict):
        prev = {}
    prev_paused = [str(x) for x in (prev.get("paused_plugin_ids") or []) if str(x).strip()]
    now = db.now()

    if enabled:
        with db.tx():
            currently_enabled = [
                str(r["id"])
                for r in db.q("SELECT id FROM plugins WHERE builtin=0 AND enabled=1")
                if r.get("id")
            ]
            merged_paused = list(dict.fromkeys([*prev_paused, *currently_enabled]))
            if currently_enabled:
                db.exec("UPDATE plugins SET enabled=0 WHERE builtin=0 AND enabled=1")
            next_state = {
                "active": True,
                "consecutive_failures": int(
                    consecutive_failures
                    if consecutive_failures is not None
                    else (prev.get("consecutive_failures") or 0)
                ),
                "reason": sanitize_diagnostic_text(reason or prev.get("reason") or "safe_mode_enabled")[:64],
                "entered_at": str(prev.get("entered_at") or now),
                "exited_at": "",
                "paused_plugin_ids": merged_paused,
            }
            db.set_setting("safe_mode_state", next_state)
        summary = get_safe_mode_state()
        return {
            "ok": True,
            "safe_mode": summary,
            "paused_plugins": merged_paused,
            "restored_plugins": [],
            "custom_plugins_total": summary["custom_plugins_total"],
            "custom_plugins_enabled": summary["custom_plugins_enabled"],
        }

    restored: list[str] = []
    with db.tx():
        if restore_plugins and prev_paused:
            for pid in prev_paused:
                row = db.q1("SELECT id FROM plugins WHERE id=? AND builtin=0", (pid,))
                if row:
                    db.update("plugins", "id", pid, {"enabled": 1})
                    restored.append(pid)
        next_state = {
            "active": False,
            "consecutive_failures": 0,
            "reason": "",
            "entered_at": "",
            "exited_at": now,
            "paused_plugin_ids": [],
        }
        db.set_setting("safe_mode_state", next_state)
    summary = get_safe_mode_state()
    return {
        "ok": True,
        "safe_mode": summary,
        "paused_plugins": [],
        "restored_plugins": restored,
        "custom_plugins_total": summary["custom_plugins_total"],
        "custom_plugins_enabled": summary["custom_plugins_enabled"],
    }


def get_diagnostics_status() -> dict[str, Any]:
    """Return local-only diagnostic status summary (zero secrets, zero user prose)."""
    user_ver, quick_check = _collect_sqlite_health()
    return {
        "ok": True,
        "app_version": config.APP_VERSION,
        "sqlite_user_version": user_ver,
        "sqlite_quick_check": quick_check,
        "routers": _collect_loaded_routers(),
        "telemetry_enabled": False,
        "local_only_export": True,
        "safe_mode": get_safe_mode_state(),
    }


__all__ = [
    "BUNDLE_FORMAT",
    "TELEMETRY_POLICY",
    "sanitize_diagnostic_text",
    "build_sanitized_crash_bundle",
    "audit_zip_for_sensitive_leaks",
    "get_safe_mode_state",
    "set_safe_mode_state",
    "get_diagnostics_status",
]
