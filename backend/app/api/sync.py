"""跨端学习数据互联与同步 HTTP 路由层（领域实现已下沉至 app.sync.* 与 app.preferences）。

严格安全约定：
- 绝不读取、打包、上传或下发任何 secrets.json / keyring 中的 AI 模型 API Key、Token 或明文密码。
- 学习账号密码使用 PBKDF2-HMAC-SHA256（200,000 轮随机盐）单向哈希，会话令牌仅保存 SHA-256 摘要。
- 外部云数据库连接凭证仅存于系统钥匙串 / 加密 secrets 存储，绝不回显给前端。
- 冲突策略采用「最近修改优先（LWW）+ 自动保留 .conflict-*.md 冲突副本」。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
from typing import Any

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field

from .. import db, mdns_discovery, net_guard, preferences as prefs_mod, sync_crypto
from ..errors import AppError, reraise_app_error
from ..graph import graph as graph_mod
from ..providers import registry
from ..sync import auth as sync_auth, bundle as sync_bundle, cloud_db as sync_cloud, merge as sync_merge

log = logging.getLogger("kw.sync")
router = APIRouter(prefix="/api/sync", tags=["sync"])

# ---- 兼容别名（保留现有测试与外部调用点，不重复实现）
PAIR_PIN_TTL_SEC = sync_auth.PAIR_PIN_TTL_SEC
_hash_password = sync_auth.hash_password
_hash_token = sync_auth.hash_token
_extract_bearer = sync_auth.extract_bearer
_paired_device_from_headers = sync_auth.paired_device_from_headers
_lan_ips = sync_auth.lan_ips
_is_loopback = sync_auth.is_loopback
_build_sync_bundle = sync_bundle.build_sync_bundle
_is_sync_private_note_path = sync_bundle.is_sync_private_note_path
_save_pre_restore_snapshot = sync_bundle.save_pre_restore_snapshot
_merge_notes_into_store = sync_merge.merge_notes_into_store
_merge_deleted_notes_into_store = sync_merge.merge_deleted_notes_into_store
_merge_review_logs = sync_merge.merge_review_logs
_merge_concept_behavior_events = sync_merge.merge_concept_behavior_events
_merge_chat_sessions = sync_merge.merge_chat_sessions
_merge_full_bundle_into_db = sync_merge.merge_full_bundle_into_db
_execute_lan_sync_merge = sync_merge.execute_lan_sync_merge
_recompute_concept_mastery_from_events = graph_mod.recompute_concept_mastery
_apply_remote_whitelisted_prefs_patch = prefs_mod.apply_remote_whitelisted_prefs_patch


def _ensure_sync_tables() -> None:
    """Deprecated compatibility no-op: sync_* tables are managed in app.db.MIGRATIONS."""
    db.conn()


# ================================================================== Pydantic 请求模型
class AccountAuthIn(BaseModel):
    username: str
    password: str
    device_name: str = "KnowWeave 客户端"


class PushNoteItem(BaseModel):
    path: str
    content: str
    base_sha256: str = ""
    base_hash: str = ""
    base_mtime: float | None = None
    base_updated: str = ""
    updated_at: str = ""
    device_name: str = ""


class AccountSyncIn(BaseModel):
    device_name: str = "KnowWeave 客户端"
    notes: list[PushNoteItem] = Field(default_factory=list)
    bundle: dict[str, Any] | None = None


class DbSyncConfigIn(BaseModel):
    provider: str = "supabase"  # supabase | turso | webdav | rest_kv
    endpoint_url: str = ""
    namespace: str = "default"
    table_name: str = "knowweave_sync"
    username: str = ""
    secret: str | None = None
    encrypt_envelope: bool = False
    e2e_passphrase: str | None = None


class DbSyncRunIn(BaseModel):
    direction: str = "both"  # both | push | pull


class ResolveConflictIn(BaseModel):
    path: str
    conflict_copy: str = ""
    strategy: str = "keep_both"  # keep_local | use_remote | keep_both | manual_merge
    local_content: str = ""
    remote_content: str = ""
    merged_content: str = ""
    delete_conflict_copy: bool = True
    keep_as_note: bool = False


class TogglePinReqIn(BaseModel):
    required: bool = False


class PairIn(BaseModel):
    pin: str = ""
    device_name: str = "手机端"


class DeletedNoteItem(BaseModel):
    path: str
    deleted_at: str = ""


class CardReviewItem(BaseModel):
    id: str = ""
    card_id: str
    rating: int
    reviewed_at: str = ""


class SyncPushIn(BaseModel):
    device_name: str = "手机端"
    notes: list[PushNoteItem] = Field(default_factory=list)
    attempts: list[dict[str, Any]] = Field(default_factory=list)
    review_logs: list[dict[str, Any]] = Field(default_factory=list)
    card_reviews: list[CardReviewItem] = Field(default_factory=list)
    concept_behavior_events: list[dict[str, Any]] = Field(default_factory=list)
    plans: list[dict[str, Any]] = Field(default_factory=list)


class LanSyncIn(BaseModel):
    device_id: str = ""
    device_name: str = "手机端"
    device_token: str = ""
    pin: str = ""
    notes: list[PushNoteItem] = Field(default_factory=list)
    deleted_notes: list[DeletedNoteItem] = Field(default_factory=list)
    card_reviews: list[CardReviewItem] = Field(default_factory=list)
    attempts: list[dict[str, Any]] = Field(default_factory=list)
    review_logs: list[dict[str, Any]] = Field(default_factory=list)
    concept_behavior_events: list[dict[str, Any]] = Field(default_factory=list)
    plans: list[dict[str, Any]] = Field(default_factory=list)
    learn_rules: list[dict[str, Any]] = Field(default_factory=list)
    chat_sessions: list[dict[str, Any]] = Field(default_factory=list)
    user_preferences: dict[str, Any] | None = None
    goals: list[dict[str, Any]] = Field(default_factory=list)
    plan_completions: list[dict[str, Any]] = Field(default_factory=list)
    bundle: dict[str, Any] | None = None


class PairExchangeIn(BaseModel):
    device_id: str = ""
    device_name: str = "知络手机端"
    role: str = "手机端"
    pin: str = ""
    client_public_key: str
    client_nonce: str
    protocol_version: str = sync_crypto.RELAY_PROTOCOL_VERSION


# ================================================================== 1. 状态与概览 + 设备管理
@router.get("/ping")
@router.get("/lan-info")
def sync_lan_ping(request: Request) -> dict[str, Any]:
    """轻量局域网/mDNS 自动发现探针（严格不含任何密钥、Token、敏感配置或明文内网 IP）。"""
    port = request.url.port or 8765
    friendly_name = sync_crypto.sanitize_friendly_device_name()
    mdns_host = sync_crypto.make_mdns_hostname(friendly_name)
    mdns_url = f"http://{mdns_host}:{port}"
    host_ident = sync_crypto.get_or_create_host_identity()
    return {
        "ok": True,
        "app": "knowweave",
        "version": "2.9",
        "server_name": friendly_name,
        "host_device_id": host_ident["host_device_id"],
        "pairing_ready": True,
        "pairing_public_key": host_ident["public_key"],
        "pairing_key_fingerprint": host_ident["key_fingerprint"],
        "relay_protocol_version": sync_crypto.RELAY_PROTOCOL_VERSION,
        "aead_cipher": sync_crypto.AEAD_CIPHER,
        "mdns_service": mdns_discovery.MDNS_SERVICE_TYPE,
        "mdns_host": mdns_host,
        "mdns_url": mdns_url,
        "recommended_url": mdns_url,
        "port": port,
        "counts": sync_bundle.collect_counts(),
        "server_time": db.now(),
    }


@router.get("/mdns/peers")
def list_mdns_peers(request: Request) -> dict[str, Any]:
    port = request.url.port or 8765
    return {
        "mdns": mdns_discovery.get_mdns_status(port=port),
        "peers": mdns_discovery.list_discovered_peers(),
    }


@router.get("/devices")
def list_sync_devices(request: Request) -> dict[str, Any]:
    if not sync_auth.is_loopback(request):
        raise AppError("ERR_SYNC_LOCAL_MANAGE_ONLY", status_code=403)
    return {"devices": sync_auth.list_recent_devices()}


@router.post("/devices/{device_id}/revoke")
def revoke_sync_device(device_id: str, request: Request) -> dict[str, Any]:
    """撤销指定手机/平板的持久化同步令牌与 AEAD 会话密钥，不影响其他已配对设备。"""
    if not sync_auth.is_loopback(request):
        raise AppError("ERR_SYNC_LOCAL_REVOKE_ONLY", status_code=403)
    return sync_auth.revoke_device(device_id)


@router.get("/info")
def sync_info(request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    port = request.url.port or 8765
    is_local = sync_auth.is_loopback(request)
    pin = sync_auth.get_or_create_pin() if is_local else ""
    friendly_name = sync_crypto.sanitize_friendly_device_name()
    mdns_host = sync_crypto.make_mdns_hostname(friendly_name)
    mdns_url = f"http://{mdns_host}:{port}"
    host_ident = sync_crypto.get_or_create_host_identity()
    acc = sync_auth.account_from_token(sync_auth.extract_bearer(authorization))
    db_cfg = (db.get_setting("sync_db_config", {}) or {}) if is_local else {}
    acc_cnt = db.q1("SELECT COUNT(*) AS n FROM sync_accounts") if is_local else None
    aead_ids = sync_crypto.list_active_aead_device_ids() if is_local else set()
    recent_devices = (
        [{**d, "aead_paired": bool(d.get("device_id") in aead_ids)} for d in sync_auth.list_recent_devices()]
        if is_local
        else []
    )
    pair_uri = (
        sync_auth.build_pair_uri(mdns_host, port, pin, host_ident["public_key"], host_ident["host_device_id"], friendly_name)
        if is_local
        else ""
    )
    aead_paired_count = sum(1 for d in recent_devices if d.get("aead_paired")) if is_local else 0
    conflict_count = len(sync_bundle.list_vault_conflict_backups()) if is_local else 0
    counts_payload = sync_bundle.collect_counts() if is_local else {}
    db_sync_payload = (
        {
            "configured": bool(db_cfg.get("endpoint_url")),
            "provider": db_cfg.get("provider") or "supabase",
            "namespace": db_cfg.get("namespace") or "default",
            "encrypt_envelope": bool(db_cfg.get("encrypt_envelope", False)),
            "last_db_sync_at": db.get_setting("last_db_sync_at") or None,
        }
        if is_local
        else {"configured": False, "redacted": True}
    )
    return {
        "server_name": friendly_name,
        "host_device_id": host_ident["host_device_id"],
        "pairing_ready": True,
        "pairing_public_key": host_ident["public_key"],
        "pairing_key_fingerprint": host_ident["key_fingerprint"],
        "relay_protocol_version": sync_crypto.RELAY_PROTOCOL_VERSION,
        "aead_cipher": sync_crypto.AEAD_CIPHER,
        "port": port,
        "mdns": mdns_discovery.get_mdns_status(port=port),
        "mdns_host": mdns_host,
        "mdns_url": mdns_url,
        "lan_ips": [],
        "lan_urls": [mdns_url],
        "primary_url": mdns_url,
        "recommended_url": mdns_url,
        "pin": pin,
        "pin_redacted": not is_local,
        "pin_expires_at": sync_auth.get_pin_exp_iso() if is_local else "",
        "pin_ttl_sec": PAIR_PIN_TTL_SEC,
        "pin_required": bool(db.get_setting("sync_require_pin", True)),
        "pair_uri": pair_uri,
        "counts": counts_payload,
        "conflict_count": conflict_count,
        "remote_terminal": {
            "enabled": True,
            "aead_paired_count": aead_paired_count,
            "allowed_actions": ["ping", "lan_sync", "remote_prefs_get", "remote_prefs_patch", "remote_code_check"],
            "sandbox_hardened": True,
            "plaintext_keys_blocked": True,
            "privileged_hard_wall_403": True,
        },
        "recent_devices": recent_devices,
        "account": {"username": acc["username"], "account_id": acc["id"]} if acc else None,
        "registered_accounts": (int(acc_cnt["n"]) if acc_cnt else 0) if is_local else 0,
        "db_sync": db_sync_payload,
        "last_sync_at": (db.get_setting("last_mobile_sync_at") or None) if is_local else None,
    }


# ================================================================== 2. 学习账号注册 / 登录 / 双向同步
@router.post("/account/register")
def register_account(
    body: AccountAuthIn,
    request: Request,
    x_device_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    if not sync_auth.is_loopback(request):
        if not sync_auth.paired_device_from_headers(x_device_token, authorization):
            raise AppError("ERR_ACCOUNT_REGISTER_UNAUTHORIZED", status_code=403)
    uname = body.username.strip()
    pwd = body.password
    if len(uname) < 2 or len(uname) > 48:
        raise AppError("ERR_SYNC_ACCOUNT_NAME_LEN", status_code=400)
    if len(pwd) < 6:
        raise AppError("ERR_SYNC_PASSWORD_TOO_SHORT", status_code=400)
    if db.q1("SELECT id FROM sync_accounts WHERE lower(username)=lower(?)", (uname,)):
        raise AppError("ERR_SYNC_ACCOUNT_EXISTS", status_code=400)

    aid = db.new_id()
    salt_hex = secrets.token_bytes(16).hex()
    pwd_hash = _hash_password(pwd, salt_hex)
    now = db.now()
    raw_token = secrets.token_urlsafe(32)
    bundle = sync_bundle.build_sync_bundle()
    with db.tx():
        db.insert("sync_accounts", {
            "id": aid,
            "username": uname,
            "pwd_salt": salt_hex,
            "pwd_hash": pwd_hash,
            "created": now,
            "updated": now,
        })
        db.insert("sync_tokens", {
            "token_hash": sync_auth.hash_token(raw_token),
            "account_id": aid,
            "device_name": (body.device_name or "客户端")[:48],
            "created": now,
        })
        db.insert("sync_snapshots", {
            "account_id": aid,
            "revision": 1,
            "bundle_json": json.dumps(bundle, ensure_ascii=False),
            "updated": now,
        }, replace=True)

    return {
        "ok": True,
        "account_id": aid,
        "username": uname,
        "sync_token": raw_token,
        "revision": 1,
        "updated": now,
    }


@router.post("/account/login")
def login_account(body: AccountAuthIn, request: Request) -> dict[str, Any]:
    return sync_auth.login_account_user(
        body.username,
        body.password,
        body.device_name,
        request,
        hash_fn=_hash_password,
    )


@router.get("/account/me")
def account_me(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    acc = sync_auth.account_from_token(sync_auth.extract_bearer(authorization))
    if not acc:
        return {"logged_in": False}
    snap = db.q1("SELECT revision, updated FROM sync_snapshots WHERE account_id=?", (acc["id"],))
    return {
        "logged_in": True,
        "account_id": acc["id"],
        "username": acc["username"],
        "revision": int(snap["revision"]) if snap else 0,
        "updated": snap["updated"] if snap else acc["updated"],
    }


@router.post("/account/sync")
async def account_sync(body: AccountSyncIn, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """基于学习账号的数据库双向合并同步（推送本端修改 + 合并账号快照 + 拉取最新全量包）。"""
    acc = sync_auth.account_from_token(sync_auth.extract_bearer(authorization))
    if not acc:
        raise AppError("ERR_SYNC_ACCOUNT_LOGIN_REQUIRED", status_code=401)

    applied: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []

    snap = db.q1("SELECT revision, bundle_json FROM sync_snapshots WHERE account_id=?", (acc["id"],))
    cur_rev = int(snap["revision"]) if snap else 0
    if snap and snap.get("bundle_json"):
        try:
            prev_bundle = json.loads(snap["bundle_json"])
            await sync_merge.merge_full_bundle_into_db(prev_bundle, skip_older_snapshot=True)
        except Exception:  # noqa: BLE001
            log.warning("Failed to pre-merge account snapshot", exc_info=True)

    if body.bundle and isinstance(body.bundle, dict):
        a2, c2 = await sync_merge.merge_full_bundle_into_db(body.bundle)
        applied.extend(a2)
        conflicts.extend(c2)
    if body.notes:
        a3, c3 = sync_merge.merge_notes_into_store(
            [n.model_dump() for n in body.notes],
            peer_device_name=body.device_name,
        )
        applied.extend(a3)
        conflicts.extend(c3)
        try:
            from ..graph.auto_link import sync_vault_and_kb_to_graph
            await sync_vault_and_kb_to_graph()
        except Exception as exc:  # noqa: BLE001
            log.debug("Failed to sync vault to graph after account note merge: %s", exc)

    merged_bundle = sync_bundle.build_sync_bundle()
    now = db.now()
    next_rev = cur_rev + 1
    with db.tx():
        db.insert("sync_snapshots", {
            "account_id": acc["id"],
            "revision": next_rev,
            "bundle_json": json.dumps(merged_bundle, ensure_ascii=False),
            "updated": now,
        }, replace=True)
        db.set_setting("last_mobile_sync_at", now)

    return {
        "ok": True,
        "username": acc["username"],
        "revision": next_rev,
        "server_time": now,
        "applied": applied,
        "conflicts": conflicts,
        "bundle": merged_bundle,
    }


# ================================================================== 3. 外部云数据库直连同步
@router.get("/db-config")
def get_db_sync_config() -> dict[str, Any]:
    return sync_cloud.get_db_sync_config()


@router.put("/db-config")
def save_db_sync_config(body: DbSyncConfigIn) -> dict[str, Any]:
    return sync_cloud.save_db_sync_config(
        provider=body.provider,
        endpoint_url=body.endpoint_url,
        namespace=body.namespace,
        table_name=body.table_name,
        username=body.username,
        secret=body.secret,
        encrypt_envelope=body.encrypt_envelope,
        e2e_passphrase=body.e2e_passphrase,
    )


@router.post("/db-sync")
async def run_db_sync(body: DbSyncRunIn) -> dict[str, Any]:
    if net_guard.get_privacy_flags()["airgapped"]:
        raise AppError("ERR_SYNC_AIRGAPPED_BLOCKED", status_code=503)
    cfg = db.get_setting("sync_db_config", {}) or {}
    if not cfg.get("endpoint_url"):
        raise AppError("ERR_SYNC_DB_URL_MISSING", status_code=400)
    secret = registry.get_api_key("setting:sync_db_secret") or ""

    applied: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []

    if body.direction in ("both", "pull"):
        remote_bundle = await sync_cloud.remote_db_pull(cfg, secret)
        if remote_bundle and isinstance(remote_bundle, dict):
            applied, conflicts = await sync_merge.merge_full_bundle_into_db(remote_bundle)

    merged_bundle = sync_bundle.build_sync_bundle()
    if body.direction in ("both", "push"):
        await sync_cloud.remote_db_push(cfg, secret, merged_bundle)

    now = db.now()
    with db.tx():
        db.set_setting("last_db_sync_at", now)
        db.set_setting("last_mobile_sync_at", now)
    return {
        "ok": True,
        "provider": cfg.get("provider"),
        "namespace": cfg.get("namespace"),
        "synced_at": now,
        "applied": applied,
        "conflicts": conflicts,
        "bundle": merged_bundle,
    }


# ================================================================== 4. 便携快照与冲突管理
@router.get("/export-db")
def export_db_snapshot() -> dict[str, Any]:
    bundle = sync_bundle.build_sync_bundle(for_local_backup=True)
    return {
        "format": "knowweave-db-snapshot-v2",
        "exported_at": db.now(),
        "_security_notice": "本数据库快照仅含学习笔记、知识库正文、记忆与题库，绝不含任何 API Key 或密码",
        "bundle": bundle,
    }


@router.post("/import-db")
async def import_db_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    bundle = payload.get("bundle") if isinstance(payload.get("bundle"), dict) else payload
    if not isinstance(bundle, dict):
        raise AppError("ERR_SYNC_SNAPSHOT_FORMAT_INVALID", status_code=400)
    pre_snap = sync_bundle.save_pre_restore_snapshot("_pre_restore")
    applied, conflicts = await sync_merge.merge_full_bundle_into_db(bundle, for_local_backup=True)
    merged = sync_bundle.build_sync_bundle(for_local_backup=True)
    now = db.now()
    db.set_setting("last_mobile_sync_at", now)
    return {
        "ok": True,
        "imported_at": now,
        "pre_restore_snapshot": pre_snap,
        "applied": applied,
        "conflicts": conflicts,
        "counts": sync_bundle.collect_counts(),
        "bundle": merged,
    }


@router.get("/pre-restore-snapshots")
def list_pre_restore_snapshots() -> list[dict[str, Any]]:
    rows = db.q(
        "SELECT id, label, counts_json, created FROM sync_pre_restore_snapshots ORDER BY created DESC LIMIT 10"
    )
    out = []
    for r in rows:
        try:
            cnts = json.loads(r.get("counts_json") or "{}")
        except (TypeError, ValueError):
            cnts = {}
        out.append({"id": r["id"], "label": r["label"], "counts": cnts, "created": r["created"]})
    return out


@router.post("/restore-pre-snapshot/{snap_id}")
async def restore_pre_snapshot(snap_id: str) -> dict[str, Any]:
    row = db.q1("SELECT * FROM sync_pre_restore_snapshots WHERE id=?", (snap_id,))
    if not row:
        raise AppError("ERR_SYNC_SNAPSHOT_NOT_FOUND", status_code=404, params={"snap_id": snap_id})
    try:
        bundle = json.loads(row["bundle_json"])
    except (ValueError, TypeError):
        raise AppError("ERR_SYNC_SNAPSHOT_FORMAT_INVALID", status_code=400) from None
    if not isinstance(bundle, dict):
        raise AppError("ERR_SYNC_SNAPSHOT_FORMAT_INVALID", status_code=400)
    sync_bundle.save_pre_restore_snapshot("_pre_rollback")
    applied, conflicts = await sync_merge.merge_full_bundle_into_db(bundle, for_local_backup=True)
    merged = sync_bundle.build_sync_bundle(for_local_backup=True)
    return {
        "ok": True,
        "restored_from": snap_id,
        "applied": applied,
        "conflicts": conflicts,
        "counts": sync_bundle.collect_counts(),
        "bundle": merged,
    }


@router.get("/conflicts")
def list_sync_conflicts(request: Request) -> dict[str, Any]:
    if not sync_auth.is_loopback(request):
        raise AppError("ERR_SYNC_CONFLICTS_LOCAL_ONLY", status_code=403)
    items = sync_bundle.list_vault_conflict_backups()
    return {"conflicts": items, "count": len(items)}


@router.post("/resolve-conflict")
def resolve_sync_conflict(body: ResolveConflictIn, request: Request) -> dict[str, Any]:
    if not sync_auth.is_loopback(request):
        raise AppError("ERR_SYNC_CONFLICTS_LOCAL_ONLY", status_code=403)
    return sync_bundle.resolve_vault_conflict(
        path=body.path,
        conflict_copy=body.conflict_copy,
        strategy=body.strategy,
        local_content=body.local_content,
        remote_content=body.remote_content,
        merged_content=body.merged_content,
        delete_conflict_copy=body.delete_conflict_copy,
        keep_as_note=body.keep_as_note,
    )


# ================================================================== 5. 配对、拉取/推送、局域网直连与 AEAD 信封
@router.post("/rotate-pin")
def rotate_pin() -> dict[str, Any]:
    pin = sync_auth.get_or_create_pin(force_rotate=True)
    return {"pin": pin, "pin_expires_at": sync_auth.get_pin_exp_iso(), "pin_ttl_sec": PAIR_PIN_TTL_SEC}


@router.post("/pin-policy")
def set_pin_policy(body: TogglePinReqIn) -> dict[str, Any]:
    db.set_setting("sync_require_pin", bool(body.required))
    return {"ok": True, "pin_required": bool(body.required)}


@router.post("/pair")
def pair_device(body: PairIn, request: Request) -> dict[str, Any]:
    incoming = body.pin.strip()
    if not sync_auth.is_loopback(request) or incoming:
        sync_auth.verify_pin_with_backoff(request, incoming, error_code="ERR_SYNC_PAIR_CREDENTIAL_INVALID")
    now = db.now()
    safe_peer_name = sync_crypto.sanitize_friendly_device_name(body.device_name or "知络手机端")
    sync_auth.record_peer_device(safe_peer_name, role="手机端", state="connected")
    return {"paired": True, "server_name": sync_crypto.sanitize_friendly_device_name(), "paired_at": now}


@router.get("/manifest")
def sync_manifest(
    request: Request,
    x_sync_pin: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    pin: str | None = None,
) -> dict[str, Any]:
    sync_auth.check_auth(request, x_sync_pin or pin, authorization)
    return sync_bundle.build_sync_manifest()


@router.get("/pull")
def sync_pull(
    request: Request,
    since: str | None = None,
    x_sync_pin: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    pin: str | None = None,
) -> dict[str, Any]:
    sync_auth.check_auth(request, x_sync_pin or pin, authorization)
    bundle = sync_bundle.build_sync_bundle(since=since)
    db.set_setting("last_mobile_sync_at", bundle["server_time"])
    return bundle


@router.post("/lan-sync")
async def lan_direct_sync(
    body: LanSyncIn,
    request: Request,
    x_sync_pin: str | None = Header(default=None),
    x_device_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """按需局域网瞬时双向同步。"""
    is_loopback = sync_auth.is_loopback(request)
    pin_required = bool(db.get_setting("sync_require_pin", True))
    incoming_pin = (x_sync_pin or body.pin or "").strip()
    incoming_dev_tok = (x_device_token or body.device_token or "").strip()
    bearer_tok = sync_auth.extract_bearer(authorization)

    authed_dev = None
    pin_verified = False
    if incoming_dev_tok:
        authed_dev = sync_auth.device_from_token(incoming_dev_tok)
        if not authed_dev:
            raise AppError("ERR_SYNC_DEVICE_TOKEN_INVALID", status_code=401)
    elif bearer_tok:
        auth_res = sync_auth.check_auth(request, "", authorization, device_token=None)
        if isinstance(auth_res, dict) and auth_res.get("device"):
            authed_dev = auth_res["device"]
    else:
        if sync_auth.is_revoked_device_id(body.device_id):
            if not incoming_pin:
                raise AppError("ERR_SYNC_DEVICE_REVOKED", status_code=403)
            sync_auth.check_auth(request, incoming_pin, None, device_token=None, device_id=body.device_id)
            pin_verified = True
        elif (not is_loopback and (pin_required or not sync_auth.is_private_lan_client(request))) or incoming_pin:
            sync_auth.check_auth(request, incoming_pin, None, device_token=None, device_id=body.device_id)
            if incoming_pin:
                pin_verified = True

    issued_token = ""
    if authed_dev:
        eff_device_id = authed_dev["device_id"]
        raw_name = (body.device_name or "").strip()[:48] or authed_dev.get("device_name") or "知络手机端"
        eff_device_name = sync_crypto.sanitize_friendly_device_name(raw_name)
        if eff_device_name != authed_dev.get("device_name"):
            db.exec("UPDATE sync_devices SET device_name=?, last_seen=? WHERE device_id=?", (eff_device_name, db.now(), eff_device_id))
    elif pin_verified:
        eff_device_name = sync_crypto.sanitize_friendly_device_name(body.device_name or "知络手机端")
        eff_device_id, issued_token = sync_auth.issue_device_token(body.device_id, eff_device_name, role="手机端")
    else:
        eff_device_name = sync_crypto.sanitize_friendly_device_name(body.device_name or "知络手机端")
        eff_device_id = re.sub(r"[^A-Za-z0-9_.:-]", "", (body.device_id or "").strip())[:48] or f"ephem_{secrets.token_hex(6)}"

    return await sync_merge.execute_lan_sync_merge(
        {
            "bundle": body.bundle,
            "deleted_notes": [d.model_dump() for d in body.deleted_notes],
            "notes": [n.model_dump() for n in body.notes],
            "card_reviews": [c.model_dump() for c in body.card_reviews],
            "attempts": body.attempts,
            "review_logs": body.review_logs,
            "concept_behavior_events": body.concept_behavior_events,
            "plans": body.plans,
            "learn_rules": body.learn_rules,
            "chat_sessions": body.chat_sessions,
            "user_preferences": body.user_preferences,
            "goals": body.goals,
            "plan_completions": body.plan_completions,
        },
        device_id=eff_device_id,
        device_name=eff_device_name,
        port=request.url.port or 8765,
        issued_token=issued_token,
    )


@router.post("/pair/exchange")
def pair_key_exchange(
    body: PairExchangeIn,
    request: Request,
    x_sync_pin: str | None = Header(default=None),
) -> dict[str, Any]:
    """扫码配对 X25519 + HKDF-SHA256 密钥协商。"""
    return sync_auth.pair_key_exchange_handshake(
        device_id=body.device_id,
        device_name=body.device_name,
        role=body.role,
        pin=body.pin,
        client_public_key=body.client_public_key,
        client_nonce=body.client_nonce,
        protocol_version=body.protocol_version,
        request=request,
        x_sync_pin=x_sync_pin,
    )


@router.post("/envelope")
async def sync_aead_envelope(
    envelope: dict[str, Any],
    request: Request,
    x_device_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """应用层 AES-256-GCM AEAD 加密信封统一入口（relay_protocol_v1，带防重放单调序号校验）。"""
    header = envelope.get("header") if isinstance(envelope, dict) else None
    if not isinstance(header, dict):
        raise AppError("ERR_SYNC_ENVELOPE_HEADER_INVALID", status_code=400)

    sender_device_id = str(header.get("sender_device_id") or "").strip()
    if not sender_device_id:
        raise AppError("ERR_SYNC_ENVELOPE_SENDER_MISSING", status_code=400)

    tok_raw = (x_device_token or "").strip()
    bearer = sync_auth.extract_bearer(authorization)
    supplied_tok = tok_raw or (bearer if bearer.startswith("kwdev_") else "")
    if supplied_tok:
        dev = sync_auth.device_from_token(supplied_tok)
        if not dev or dev["device_id"] != sender_device_id:
            raise AppError("ERR_SYNC_DEVICE_TOKEN_MISMATCH", status_code=401)
    else:
        row = db.q1(
            "SELECT device_id, device_name, role FROM sync_devices WHERE device_id=? AND revoked=0",
            (sender_device_id,),
        )
        if not row:
            raise AppError("ERR_SYNC_DEVICE_UNPAIRED", status_code=401)
        dev = dict(row)

    host_ident = sync_crypto.get_or_create_host_identity()
    try:
        inner, session_key, _accepted_seq = sync_crypto.verify_and_open_peer_envelope(
            sender_device_id,
            envelope,
            expected_target_device_id=host_ident["host_device_id"],
        )
    except sync_crypto.EnvelopeVerificationError as exc:
        if exc.reason_code == "session_missing":
            reraise_app_error(exc, status_code=401, default_code="ERR_SYNC_DEVICE_SESSION_MISSING")
        reraise_app_error(exc, status_code=403, default_code="ERR_SYNC_ENVELOPE_INVALID")

    action = str(inner.get("action") or "").strip()
    payload = inner.get("payload") if isinstance(inner.get("payload"), dict) else {}
    port = request.url.port or 8765

    if action == "lan_sync":
        result = await sync_merge.execute_lan_sync_merge(
            payload,
            device_id=dev["device_id"],
            device_name=dev.get("device_name") or "知络手机端",
            port=port,
        )
    elif action == "ping":
        friendly_name = sync_crypto.sanitize_friendly_device_name()
        result = {
            "ok": True,
            "server_name": friendly_name,
            "host_device_id": host_ident["host_device_id"],
            "server_time": db.now(),
            "counts": sync_bundle.collect_counts(),
        }
    elif action == "remote_prefs_get":
        result = {"preferences": prefs_mod.safe_remote_prefs_view()}
    elif action == "remote_prefs_patch":
        result = prefs_mod.apply_remote_whitelisted_prefs_patch(payload)
    elif action == "remote_code_check":
        from ..harness import code_runner

        lang = str(payload.get("language") or "python").strip()[:24]
        code = str(payload.get("code") or "")[:32000]
        stdin_txt = str(payload.get("stdin") or "")[:8000]
        test_cases = payload.get("test_cases") if isinstance(payload.get("test_cases"), list) else None
        setup_sql = str(payload.get("setup_sql") or "")[:8000]
        try:
            result = await asyncio.to_thread(
                code_runner.run_remote_code_sandbox,
                lang,
                code,
                stdin_txt,
                test_cases,
                setup_sql,
            )
        except code_runner.RemoteSandboxViolationError as exc:
            reraise_app_error(exc, status_code=403, default_code="ERR_REMOTE_SANDBOX_VIOLATION")
    else:
        raise AppError("ERR_SYNC_REMOTE_ACTION_FORBIDDEN", status_code=403, params={"action": action or "unknown"})

    try:
        next_tx_seq = sync_crypto.allocate_peer_tx_seq(sender_device_id)
    except ValueError:
        raise AppError("ERR_SYNC_DEVICE_SESSION_REVOKED", status_code=401) from None
    db.exec("UPDATE sync_devices SET last_seen=? WHERE device_id=?", (db.now(), sender_device_id))
    return sync_crypto.seal_envelope(
        {"ok": True, "action": action, "result": result},
        session_key=session_key,
        sender_device_id=host_ident["host_device_id"],
        target_device_id=sender_device_id,
        seq=next_tx_seq,
    )


@router.post("/push")
def sync_push(
    body: SyncPushIn,
    request: Request,
    x_sync_pin: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    pin: str | None = None,
) -> dict[str, Any]:
    sync_auth.check_auth(request, x_sync_pin or pin, authorization)
    applied, conflicts = sync_merge.merge_notes_into_store(
        [n.model_dump() for n in body.notes],
        peer_device_name=body.device_name,
    )
    now = db.now()
    with db.tx():
        if body.attempts:
            applied.extend(sync_merge.merge_attempts(body.attempts))
        if body.review_logs:
            applied.extend(sync_merge.merge_review_logs(body.review_logs))
        if body.card_reviews:
            applied.extend(sync_merge.merge_card_reviews([c.model_dump() for c in body.card_reviews]))
        if body.concept_behavior_events:
            ev_applied, _aff = sync_merge.merge_concept_behavior_events(body.concept_behavior_events)
            applied.extend(ev_applied)
        if body.plans:
            applied.extend(sync_merge.merge_plans(body.plans))
        db.set_setting("last_mobile_sync_at", now)
    return {"ok": True, "server_time": now, "applied": applied, "conflicts": conflicts}
