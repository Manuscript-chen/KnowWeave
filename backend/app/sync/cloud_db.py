"""外部云数据库直连同步适配器（Supabase / Turso LibSQL / WebDAV / REST KV + E2E AEAD 信封）。"""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

import httpx

from .. import db, net_guard, sync_crypto
from ..errors import AppError, DomainValueError, reraise_app_error
from ..providers import registry

_SAFE_SQL_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


def safe_sync_table_name(raw: str | None) -> str:
    tbl = (raw or "knowweave_sync").strip() or "knowweave_sync"
    if not _SAFE_SQL_IDENT_RE.match(tbl):
        raise DomainValueError("ERR_SYNC_TABLE_NAME_INVALID", params={"table": tbl})
    return tbl


def validate_remote_sync_url(raw_url: str, provider: str) -> str:
    """校验外部云数据库地址，执行 Fail-Closed SSRF 拦截（含 DNS 解析失败与重定向校验，仅在显式开启局域网放行时允许私网）。"""
    u = (raw_url or "").strip().rstrip("/")
    if not u:
        return ""
    norm_u = u.replace("libsql://", "https://", 1) if (provider == "turso" and u.lower().startswith("libsql://")) else u
    sp = urlsplit(norm_u)
    if sp.scheme not in ("http", "https") or not sp.hostname:
        raise AppError("ERR_SYNC_DB_URL_INVALID", status_code=400)
    flags = net_guard.get_privacy_flags()
    allow_lan = flags["allow_lan_webdav"]
    ok, err_code, err_params = net_guard.validate_outbound_url_detail(norm_u, allow_lan=allow_lan, resolve_dns=True)
    if not ok:
        raise AppError(err_code or "ERR_SSRF_BLOCKED", status_code=400, params=err_params)
    return u


def get_db_sync_config() -> dict[str, Any]:
    saved = db.get_setting("sync_db_config", {}) or {}
    return {
        "provider": saved.get("provider") or "supabase",
        "endpoint_url": saved.get("endpoint_url") or "",
        "namespace": saved.get("namespace") or "default",
        "table_name": saved.get("table_name") or "knowweave_sync",
        "username": saved.get("username") or "",
        "has_secret": bool(registry.get_api_key("setting:sync_db_secret")),
        "encrypt_envelope": bool(saved.get("encrypt_envelope", False)),
        "has_e2e_passphrase": bool(registry.get_api_key("setting:sync_db_e2e_passphrase")),
        "last_db_sync_at": db.get_setting("last_db_sync_at") or None,
    }


def save_db_sync_config(
    *,
    provider: str,
    endpoint_url: str,
    namespace: str,
    table_name: str,
    username: str,
    secret: str | None,
    encrypt_envelope: bool,
    e2e_passphrase: str | None,
) -> dict[str, Any]:
    if provider not in ("supabase", "turso", "webdav", "rest_kv"):
        raise AppError("ERR_SYNC_DB_PROVIDER_UNSUPPORTED", status_code=400, params={"provider": provider})
    try:
        tbl = safe_sync_table_name(table_name)
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    clean_url = validate_remote_sync_url(endpoint_url, provider)
    cfg = {
        "provider": provider,
        "endpoint_url": clean_url,
        "namespace": (namespace.strip() or "default")[:64],
        "table_name": tbl,
        "username": username.strip()[:120],
        "encrypt_envelope": bool(encrypt_envelope),
    }
    if e2e_passphrase is not None and e2e_passphrase.strip():
        if len(e2e_passphrase.strip()) < 6:
            raise AppError("ERR_SYNC_PASSPHRASE_TOO_SHORT", status_code=400)
        registry.set_api_key("setting:sync_db_e2e_passphrase", e2e_passphrase.strip())
    db.set_setting("sync_db_config", cfg)
    if secret is not None and secret.strip():
        registry.set_api_key("setting:sync_db_secret", secret.strip())
    return get_db_sync_config()


def wrap_cloud_payload_if_encrypted(cfg: dict[str, Any], bundle: dict[str, Any]) -> dict[str, Any]:
    if not cfg.get("encrypt_envelope"):
        return bundle
    ns = str(cfg.get("namespace") or "default")
    passphrase = registry.get_api_key("setting:sync_db_e2e_passphrase") or ""
    if not passphrase:
        raise AppError("ERR_SYNC_CLOUD_PASSPHRASE_REQUIRED", status_code=400)
    key = sync_crypto.derive_passphrase_key(passphrase, ns)
    host_ident = sync_crypto.get_or_create_host_identity()
    next_seq = int(db.get_setting("sync_db_envelope_seq", 0) or 0) + 1
    db.set_setting("sync_db_envelope_seq", next_seq)
    return sync_crypto.seal_envelope(
        {"bundle": bundle},
        session_key=key,
        sender_device_id=host_ident["host_device_id"],
        target_device_id=f"cloud:{ns}",
        seq=next_seq,
    )


def unwrap_cloud_payload_if_encrypted(cfg: dict[str, Any], obj: Any) -> dict[str, Any] | None:
    if obj is None or not isinstance(obj, dict):
        if cfg.get("encrypt_envelope"):
            raise AppError("ERR_SYNC_CLOUD_PAYLOAD_UNENCRYPTED", status_code=403)
        return None
    hdr = obj.get("header")
    is_env = isinstance(hdr, dict) and hdr.get("protocol_version") == sync_crypto.RELAY_PROTOCOL_VERSION
    if not is_env:
        if cfg.get("encrypt_envelope"):
            raise AppError("ERR_SYNC_CLOUD_PAYLOAD_UNENCRYPTED", status_code=403)
        return obj
    ns = str(cfg.get("namespace") or "default")
    passphrase = registry.get_api_key("setting:sync_db_e2e_passphrase") or ""
    if not passphrase:
        raise AppError("ERR_SYNC_CLOUD_PASSPHRASE_MISSING", status_code=403)
    key = sync_crypto.derive_passphrase_key(passphrase, ns)
    seq_map = db.get_setting("sync_db_last_rx_seq_by_ns", {})
    if not isinstance(seq_map, dict):
        seq_map = {}
    last_seen_seq = int(seq_map.get(ns) or 0)
    min_allowed_seq = max(1, last_seen_seq)
    try:
        opened = sync_crypto.open_envelope(
            obj,
            session_key=key,
            expected_target_device_id=f"cloud:{ns}",
            min_seq=min_allowed_seq,
            enforce_ttl=False,
        )
    except sync_crypto.EnvelopeVerificationError as exc:
        reraise_app_error(exc, status_code=403, default_code="ERR_SYNC_ENVELOPE_TAG_INVALID")
    accepted_seq = int(hdr["seq"])
    if accepted_seq > last_seen_seq:
        seq_map[ns] = accepted_seq
        db.set_setting("sync_db_last_rx_seq_by_ns", seq_map)
    inner_bundle = opened.get("bundle")
    return inner_bundle if isinstance(inner_bundle, dict) else opened


async def remote_db_pull(cfg: dict[str, Any], secret: str) -> dict[str, Any] | None:
    flags = net_guard.get_privacy_flags()
    if flags["airgapped"]:
        raise AppError("ERR_SYNC_AIRGAPPED_BLOCKED", status_code=503)
    allow_lan = flags["allow_lan_webdav"]
    prov = cfg.get("provider") or "supabase"
    url = validate_remote_sync_url(cfg.get("endpoint_url") or "", prov)
    ns = cfg.get("namespace") or "default"
    tbl = safe_sync_table_name(cfg.get("table_name"))

    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as cli:
            if prov == "supabase":
                headers = {"apikey": secret, "Authorization": f"Bearer {secret}"} if secret else {}
                r = await net_guard.safe_request(
                    cli, "GET", f"{url}/rest/v1/{tbl}",
                    allow_lan=allow_lan,
                    params={"id": f"eq.{ns}", "select": "bundle_json"},
                    headers=headers,
                )
                if r.status_code >= 400:
                    raise AppError("ERR_SYNC_REMOTE_READ_FAILED", status_code=502, params={"provider": "Supabase", "status": r.status_code})
                rows = r.json()
                if rows and isinstance(rows, list) and rows[0].get("bundle_json"):
                    raw = rows[0]["bundle_json"]
                    parsed = json.loads(raw) if isinstance(raw, str) else raw
                    return unwrap_cloud_payload_if_encrypted(cfg, parsed)
                return None

            if prov == "turso":
                http_url = url.replace("libsql://", "https://")
                headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"} if secret else {"Content-Type": "application/json"}
                payload = {
                    "requests": [
                        {"type": "execute", "stmt": {"sql": f"CREATE TABLE IF NOT EXISTS {tbl} (id TEXT PRIMARY KEY, bundle_json TEXT, updated_at TEXT)"}},
                        {"type": "execute", "stmt": {"sql": f"SELECT bundle_json FROM {tbl} WHERE id = ?", "args": [{"type": "text", "value": ns}]}},
                        {"type": "close"},
                    ]
                }
                r = await net_guard.safe_request(cli, "POST", f"{http_url}/v2/pipeline", allow_lan=allow_lan, headers=headers, json=payload)
                if r.status_code >= 400:
                    raise AppError("ERR_SYNC_REMOTE_READ_FAILED", status_code=502, params={"provider": "Turso LibSQL", "status": r.status_code})
                res = r.json()
                rows = (((res.get("results") or [{}])[1].get("response") or {}).get("result") or {}).get("rows") or []
                if rows and rows[0] and rows[0][0].get("value"):
                    return unwrap_cloud_payload_if_encrypted(cfg, json.loads(rows[0][0]["value"]))
                return None

            if prov == "webdav":
                auth = (cfg.get("username") or "", secret) if (cfg.get("username") or secret) else None
                r = await net_guard.safe_request(cli, "GET", f"{url}/{ns}.kwdb.json", allow_lan=allow_lan, auth=auth)
                if r.status_code == 404:
                    return None
                if r.status_code >= 400:
                    raise AppError("ERR_SYNC_REMOTE_READ_FAILED", status_code=502, params={"provider": "WebDAV", "status": r.status_code})
                return unwrap_cloud_payload_if_encrypted(cfg, r.json())

            # rest_kv
            headers = {"Authorization": f"Bearer {secret}"} if secret else {}
            r = await net_guard.safe_request(cli, "GET", f"{url}/{ns}", allow_lan=allow_lan, headers=headers)
            if r.status_code == 404:
                return None
            if r.status_code >= 400:
                raise AppError("ERR_SYNC_REMOTE_READ_FAILED", status_code=502, params={"provider": "REST", "status": r.status_code})
            data = r.json()
            if isinstance(data, dict) and isinstance(data.get("result"), str):
                return unwrap_cloud_payload_if_encrypted(cfg, json.loads(data["result"]))
            raw_obj = data.get("bundle") if isinstance(data, dict) and "bundle" in data else data
            return unwrap_cloud_payload_if_encrypted(cfg, raw_obj)
    except net_guard.AirgappedBlockedError as e:
        reraise_app_error(e, status_code=503, default_code="ERR_AIRGAPPED_OFFLINE")
    except net_guard.UnsafeOutboundUrlError as e:
        reraise_app_error(e, status_code=400, default_code="ERR_SSRF_BLOCKED")


async def remote_db_push(cfg: dict[str, Any], secret: str, bundle: dict[str, Any]) -> None:
    flags = net_guard.get_privacy_flags()
    if flags["airgapped"]:
        raise AppError("ERR_SYNC_AIRGAPPED_BLOCKED", status_code=503)
    allow_lan = flags["allow_lan_webdav"]
    prov = cfg.get("provider") or "supabase"
    url = validate_remote_sync_url(cfg.get("endpoint_url") or "", prov)
    ns = cfg.get("namespace") or "default"
    tbl = safe_sync_table_name(cfg.get("table_name"))
    now = db.now()
    wire_obj = wrap_cloud_payload_if_encrypted(cfg, bundle)
    bundle_str = json.dumps(wire_obj, ensure_ascii=False)

    try:
        async with httpx.AsyncClient(timeout=25.0, follow_redirects=False) as cli:
            if prov == "supabase":
                headers = {
                    "Content-Type": "application/json",
                    "Prefer": "resolution=merge-duplicates",
                    **({"apikey": secret, "Authorization": f"Bearer {secret}"} if secret else {}),
                }
                r = await net_guard.safe_request(
                    cli,
                    "POST",
                    f"{url}/rest/v1/{tbl}",
                    allow_lan=allow_lan,
                    headers=headers,
                    json={"id": ns, "bundle_json": wire_obj, "updated_at": now},
                )
                if r.status_code >= 400:
                    raise AppError("ERR_SYNC_REMOTE_WRITE_FAILED", status_code=502, params={"provider": "Supabase", "status": r.status_code})
                return

            if prov == "turso":
                http_url = url.replace("libsql://", "https://")
                headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"} if secret else {"Content-Type": "application/json"}
                payload = {
                    "requests": [
                        {"type": "execute", "stmt": {"sql": f"CREATE TABLE IF NOT EXISTS {tbl} (id TEXT PRIMARY KEY, bundle_json TEXT, updated_at TEXT)"}},
                        {
                            "type": "execute",
                            "stmt": {
                                "sql": f"INSERT OR REPLACE INTO {tbl} (id, bundle_json, updated_at) VALUES (?, ?, ?)",
                                "args": [
                                    {"type": "text", "value": ns},
                                    {"type": "text", "value": bundle_str},
                                    {"type": "text", "value": now},
                                ],
                            },
                        },
                        {"type": "close"},
                    ]
                }
                r = await net_guard.safe_request(cli, "POST", f"{http_url}/v2/pipeline", allow_lan=allow_lan, headers=headers, json=payload)
                if r.status_code >= 400:
                    raise AppError("ERR_SYNC_REMOTE_WRITE_FAILED", status_code=502, params={"provider": "Turso LibSQL", "status": r.status_code})
                return

            if prov == "webdav":
                auth = (cfg.get("username") or "", secret) if (cfg.get("username") or secret) else None
                r = await net_guard.safe_request(
                    cli,
                    "PUT",
                    f"{url}/{ns}.kwdb.json",
                    allow_lan=allow_lan,
                    content=bundle_str.encode("utf-8"),
                    headers={"Content-Type": "application/json; charset=utf-8"},
                    auth=auth,
                )
                if r.status_code >= 400:
                    raise AppError("ERR_SYNC_REMOTE_WRITE_FAILED", status_code=502, params={"provider": "WebDAV", "status": r.status_code})
                return

            headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {secret}"} if secret else {})}
            r = await net_guard.safe_request(
                cli,
                "PUT",
                f"{url}/{ns}",
                allow_lan=allow_lan,
                headers=headers,
                content=bundle_str.encode("utf-8"),
            )
            if r.status_code >= 400:
                raise AppError("ERR_SYNC_REMOTE_WRITE_FAILED", status_code=502, params={"provider": "REST", "status": r.status_code})
    except net_guard.AirgappedBlockedError as e:
        reraise_app_error(e, status_code=503, default_code="ERR_AIRGAPPED_OFFLINE")
    except net_guard.UnsafeOutboundUrlError as e:
        reraise_app_error(e, status_code=400, default_code="ERR_SSRF_BLOCKED")
