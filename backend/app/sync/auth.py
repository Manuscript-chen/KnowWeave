"""跨端同步认证、配对 PIN、设备令牌、学习账号限流与局域网发现辅助模块。"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import re
import secrets
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import quote

from fastapi import HTTPException, Request

from .. import db, sync_crypto
from ..errors import AppError, error_payload

log = logging.getLogger("kw.sync.auth")

PAIR_PIN_TTL_SEC = 900  # 15 分钟短时效配对码

_LOGIN_RL_LOCK = threading.Lock()
_LOGIN_FAILURES: dict[str, dict[str, float | int]] = {}
_LOGIN_MAX_FAILURES = 5
_LOGIN_BASE_LOCKOUT_SEC = 15
_LOGIN_MAX_LOCKOUT_SEC = 300
_DUMMY_LOGIN_SALT = "00" * 16
_DUMMY_LOGIN_HASH_CACHE: str | None = None


def sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def hash_password(password: str, salt_hex: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 200_000)
    return dk.hex()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def extract_bearer(authorization: str | None) -> str:
    if not authorization:
        return ""
    s = authorization.strip()
    if s.lower().startswith("bearer "):
        return s[7:].strip()
    return ""


def device_from_token(token: str | None) -> dict[str, Any] | None:
    tok = (token or "").strip()
    if not tok:
        return None
    th = hash_token(tok)
    row = db.q1(
        "SELECT device_id, device_name, role, created, last_seen FROM sync_devices WHERE token_hash=? AND revoked=0",
        (th,),
    )
    if not row:
        return None
    now = db.now()
    db.exec("UPDATE sync_devices SET last_seen=? WHERE device_id=?", (now, row["device_id"]))
    out = dict(row)
    out["last_seen"] = now
    return out


def issue_device_token(device_id: str | None, device_name: str | None, role: str = "手机端") -> tuple[str, str]:
    """为单台手机/平板签发持久化设备同步令牌（按 device_id 隔离，支持多设备共存与独立撤销）。"""
    clean_id = re.sub(r"[^A-Za-z0-9_.:-]", "", (device_id or "").strip())[:48]
    if not clean_id:
        clean_id = f"dev_{secrets.token_hex(6)}"
    clean_name = (device_name or "知络手机端").strip()[:48] or "知络手机端"
    clean_role = (role or "手机端").strip()[:16] or "手机端"
    raw_token = f"kwdev_{secrets.token_urlsafe(32)}"
    now = db.now()
    existing = db.q1("SELECT created FROM sync_devices WHERE device_id=?", (clean_id,))
    db.insert(
        "sync_devices",
        {
            "device_id": clean_id,
            "device_name": clean_name,
            "role": clean_role,
            "token_hash": hash_token(raw_token),
            "created": (existing["created"] if existing else now),
            "last_seen": now,
            "revoked": 0,
        },
        replace=True,
    )
    return clean_id, raw_token


def account_from_token(token: str) -> dict[str, Any] | None:
    if not token:
        return None
    th = hash_token(token)
    row = db.q1(
        """SELECT a.id, a.username, a.created, a.updated
           FROM sync_tokens t JOIN sync_accounts a ON a.id = t.account_id
           WHERE t.token_hash = ?""",
        (th,),
    )
    return dict(row) if row else None


def paired_device_from_headers(device_token: str | None, authorization: str | None = None) -> dict[str, Any] | None:
    """仅接受未撤销的有效持久配对设备令牌（X-Device-Token 或 Bearer kwdev_...）。"""
    dtok = (device_token or "").strip()
    if dtok:
        return device_from_token(dtok)
    bearer = extract_bearer(authorization)
    if bearer and bearer.startswith("kwdev_"):
        return device_from_token(bearer)
    return None


def get_or_create_pin(force_rotate: bool = False) -> str:
    pin = db.get_setting("sync_pair_pin")
    exp_raw = db.get_setting("sync_pair_pin_exp")
    now_dt = datetime.now(timezone.utc)
    expired = False
    if exp_raw and isinstance(exp_raw, str):
        try:
            exp_dt = datetime.fromisoformat(exp_raw.replace("Z", "+00:00"))
            if exp_dt <= now_dt:
                expired = True
        except ValueError:
            expired = True
    else:
        expired = True

    if force_rotate or expired or not pin or not isinstance(pin, str) or len(pin) != 6 or not pin.isdigit():
        pin = f"{secrets.randbelow(900000) + 100000:06d}"
        exp_iso = (now_dt + timedelta(seconds=PAIR_PIN_TTL_SEC)).isoformat()
        db.set_setting("sync_pair_pin", pin)
        db.set_setting("sync_pair_pin_exp", exp_iso)
    return pin


def get_pin_exp_iso() -> str:
    get_or_create_pin(force_rotate=False)
    return str(db.get_setting("sync_pair_pin_exp") or "")


def lan_ips() -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()

    def _add(ip: str) -> None:
        s = (ip or "").strip()
        if not s or ":" in s or s in seen:
            return
        if s.startswith(("127.", "169.254.", "0.", "198.18.", "198.19.", "2.0.", "255.")):
            return
        try:
            addr = ipaddress.IPv4Address(s)
            if addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified:
                return
        except ValueError:
            return
        seen.add(s)
        candidates.append(s)

    # 1) 枚举主机所有网卡 IPv4 地址（避免单次 UDP 路由命中虚拟 VPN 网卡而漏掉真实 Wi-Fi IP）
    try:
        hostname = socket.gethostname()
        for ip in socket.gethostbyname_ex(hostname)[2]:
            _add(ip)
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            if info and info[4]:
                _add(info[4][0])
    except OSError as exc:
        log.debug("Failed to enumerate host LAN IPs: %s", exc)

    # 2) 针对常见家庭/热点网段做无发包 UDP 路由探测
    for probe_target in ("192.168.0.1", "192.168.1.1", "192.168.31.1", "172.20.10.1", "10.0.0.1", "223.5.5.5"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(0.12)
                sock.connect((probe_target, 80))
                _add(sock.getsockname()[0])
        except OSError as exc:
            log.debug("UDP route probe to %s skipped: %s", probe_target, exc)

    def _score(ip: str) -> tuple[int, int, str]:
        # 优先真实局域网 Wi-Fi / 手机热点网段，其次内网网段，最后虚拟组网段
        is_virtual_gw = 1 if ip.endswith(".1") or ip.startswith(("192.168.56.", "192.168.122.", "172.17.")) else 0
        if ip.startswith("192.168."):
            tier = 0
        elif ip.startswith("172."):
            try:
                second = int(ip.split(".")[1])
                tier = 1 if 16 <= second <= 31 else 4
            except ValueError:
                tier = 4
        elif ip.startswith("10."):
            tier = 2
        elif ip.startswith("100."):
            tier = 3
        else:
            tier = 5
        return (tier, is_virtual_gw, ip)

    candidates.sort(key=_score)
    return candidates


def is_loopback(req: Request | None) -> bool:
    return sync_crypto.is_loopback_request(req)


def is_private_lan_client(req: Request) -> bool:
    if is_loopback(req):
        return True
    host = ((req.client.host if req.client else "") or "").strip()
    if not host:
        return False
    if host.startswith("::ffff:"):
        host = host[7:]
    try:
        addr = ipaddress.ip_address(host)
        if addr.is_loopback or addr.is_private:
            return True
        # Tailscale / Carrier-grade NAT (100.64.0.0/10)
        if isinstance(addr, ipaddress.IPv4Address) and addr in ipaddress.IPv4Network("100.64.0.0/10"):
            return True
    except ValueError:
        return False
    return False


def is_revoked_device_id(device_id: str | None) -> bool:
    clean_id = re.sub(r"[^A-Za-z0-9_.:-]", "", (device_id or "").strip())[:48]
    if not clean_id:
        return False
    row = db.q1("SELECT revoked FROM sync_devices WHERE device_id=?", (clean_id,))
    return bool(row and int(row.get("revoked") or 0) == 1)


def client_host_str(req: Request | None) -> str:
    if req is None or getattr(req, "client", None) is None:
        return ""
    return (getattr(req.client, "host", None) or "").strip()


def verify_pin_with_backoff(
    req: Request | None,
    incoming_pin: str,
    *,
    device_id: str | None = None,
    error_code: str = "ERR_SYNC_AUTH_FAILED",
) -> None:
    host = client_host_str(req)
    retry_after = sync_crypto.check_pin_lockout(host, device_id)
    if retry_after > 0:
        raise HTTPException(
            status_code=429,
            detail=error_payload("ERR_SYNC_PIN_LOCKED", {"seconds": retry_after}),
            headers={"Retry-After": str(retry_after)},
        )
    pin_clean = (incoming_pin or "").strip()
    if not pin_clean:
        raise HTTPException(status_code=401, detail=error_payload(error_code))
    expected = get_or_create_pin()
    if not hmac.compare_digest(pin_clean, expected):
        lock_sec = sync_crypto.record_pin_failure(host, device_id)
        if lock_sec > 0:
            raise HTTPException(
                status_code=429,
                detail=error_payload("ERR_SYNC_PIN_LOCKED", {"seconds": lock_sec}),
                headers={"Retry-After": str(lock_sec)},
            )
        raise HTTPException(status_code=401, detail=error_payload(error_code))
    sync_crypto.clear_pin_failures(host, device_id)


def check_auth(
    req: Request,
    pin: str | None,
    authorization: str | None = None,
    device_token: str | None = None,
    device_id: str | None = None,
) -> dict[str, Any] | None:
    """支持持久化设备令牌（X-Device-Token / Bearer kwdev_...）、学习账号 Bearer Token、本机回环或 6 位 PIN 鉴权。"""
    dtok = (device_token or "").strip()
    if dtok:
        dev = device_from_token(dtok)
        if not dev:
            raise AppError("ERR_SYNC_DEVICE_TOKEN_INVALID", status_code=401)
        return {"device": dev}
    tok = extract_bearer(authorization)
    if tok:
        if tok.startswith("kwdev_"):
            dev = device_from_token(tok)
            if not dev:
                raise AppError("ERR_SYNC_DEVICE_TOKEN_INVALID", status_code=401)
            return {"device": dev}
        acc = account_from_token(tok)
        if not acc:
            raise AppError("ERR_SYNC_ACCOUNT_TOKEN_EXPIRED", status_code=401)
        return acc
    if is_loopback(req) and not pin:
        return None
    verify_pin_with_backoff(req, pin or "", device_id=device_id)
    return None


def list_recent_devices() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    # 1) 优先读取支持多设备独立标识与撤销的 sync_devices 表
    for r in db.q("SELECT device_id, device_name, role, created, last_seen, revoked FROM sync_devices WHERE revoked=0 ORDER BY last_seen DESC LIMIT 20"):
        did = str(r["device_id"])
        seen.add(did)
        out.append({
            "id": did,
            "device_id": did,
            "device_name": str(r.get("device_name") or "知络手机端"),
            "role": str(r.get("role") or "手机端"),
            "created": str(r.get("created") or ""),
            "last_seen": str(r.get("last_seen") or ""),
            "state": "paired",
            "has_token": True,
        })
    # 2) 兼容历史旧版 sync_recent_devices 记录
    raw = db.get_setting("sync_recent_devices", [])
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = str(item.get("device_name") or item.get("name") or "知络手机端").strip()[:48]
            dev_id = str(item.get("device_id") or item.get("id") or sha256_text(name)[:8])
            if dev_id in seen:
                continue
            seen.add(dev_id)
            out.append({
                "id": dev_id,
                "device_id": dev_id,
                "device_name": name,
                "role": str(item.get("role") or "手机端")[:16],
                "last_seen": str(item.get("last_seen") or item.get("synced_at") or ""),
                "state": str(item.get("state") or "paired"),
                "has_token": False,
            })
    return out[:20]


def record_peer_device(
    device_name: str,
    role: str = "手机端",
    state: str = "paired",
    device_id: str | None = None,
) -> dict[str, Any]:
    name = (device_name or "知络手机端").strip()[:48]
    dev_id = re.sub(r"[^A-Za-z0-9_.:-]", "", (device_id or "").strip())[:48] or sha256_text(f"{role}:{name}")[:8]
    now = db.now()
    entry = {
        "id": dev_id,
        "device_id": dev_id,
        "device_name": name,
        "role": role[:16],
        "last_seen": now,
        "state": state,
    }
    raw = db.get_setting("sync_recent_devices", [])
    existing = [d for d in (raw if isinstance(raw, list) else []) if isinstance(d, dict) and str(d.get("device_id") or d.get("id") or "") != dev_id]
    updated = [entry, *existing][:20]
    db.set_setting("sync_recent_devices", updated)
    db.set_setting("last_paired_device", {"id": dev_id, "name": name, "paired_at": now})
    return entry


def revoke_device(device_id: str) -> dict[str, Any]:
    did = (device_id or "").strip()
    if not did:
        raise AppError("ERR_SYNC_DEVICE_ID_REQUIRED", status_code=400)
    with db.tx():
        db.exec("UPDATE sync_devices SET revoked=1 WHERE device_id=?", (did,))
        sync_crypto.revoke_peer_session(did)
        raw = db.get_setting("sync_recent_devices", [])
        if isinstance(raw, list):
            kept = [d for d in raw if isinstance(d, dict) and str(d.get("device_id") or d.get("id") or "") != did]
            db.set_setting("sync_recent_devices", kept)
    return {"ok": True, "device_id": did, "devices": list_recent_devices()}


def build_pair_uri(mdns_host: str, port: int, pin: str, host_pub: str, host_did: str, friendly_name: str) -> str:
    short_name = friendly_name[:12]
    base = (
        f"knowweave://pair?u={mdns_host}:{port}&pin={pin}"
        f"&pk={host_pub}&did={host_did}&v=1"
    )
    encoded_name = quote(short_name, safe="-_.")
    candidate = f"{base}&n={encoded_name}" if encoded_name else base
    if len(candidate.encode("utf-8")) > 250:
        return base
    return candidate


def _get_dummy_login_hash() -> str:
    global _DUMMY_LOGIN_HASH_CACHE
    if _DUMMY_LOGIN_HASH_CACHE is None:
        _DUMMY_LOGIN_HASH_CACHE = hashlib.pbkdf2_hmac("sha256", b"__kw_dummy_timing_guard__", bytes.fromhex(_DUMMY_LOGIN_SALT), 200_000).hex()
    return _DUMMY_LOGIN_HASH_CACHE


def _login_rl_keys(host: str, username: str) -> tuple[str, str]:
    h = (host or "unknown").strip().lower()
    u = (username or "").strip().lower()
    return f"ip:{h}", f"ip_user:{h}:{u}"


def check_login_rate_limit(host: str, username: str) -> int:
    now_m = time.monotonic()
    with _LOGIN_RL_LOCK:
        worst = 0
        for key in _login_rl_keys(host, username):
            rec = _LOGIN_FAILURES.get(key)
            if not rec:
                continue
            until = float(rec.get("until") or 0.0)
            if until > now_m:
                worst = max(worst, int(until - now_m) + 1)
        return worst


def record_login_failure(host: str, username: str) -> int:
    now_m = time.monotonic()
    with _LOGIN_RL_LOCK:
        if len(_LOGIN_FAILURES) > 1024:
            expired = [k for k, v in _LOGIN_FAILURES.items() if float(v.get("until") or 0.0) <= now_m and float(v.get("last") or 0.0) < now_m - 600]
            for k in expired:
                _LOGIN_FAILURES.pop(k, None)
        lock_out = 0
        for key in _login_rl_keys(host, username):
            rec = _LOGIN_FAILURES.setdefault(key, {"count": 0, "strikes": 0, "until": 0.0, "last": now_m})
            if now_m - float(rec.get("last") or 0.0) > 600:
                rec["count"] = 0
            rec["count"] = int(rec.get("count") or 0) + 1
            rec["last"] = now_m
            if int(rec["count"]) >= _LOGIN_MAX_FAILURES:
                strikes = int(rec.get("strikes") or 0)
                dur = min(_LOGIN_MAX_LOCKOUT_SEC, _LOGIN_BASE_LOCKOUT_SEC * (2 ** strikes))
                rec["strikes"] = min(strikes + 1, 6)
                rec["count"] = 0
                rec["until"] = now_m + dur
                lock_out = max(lock_out, dur)
        return lock_out


def clear_login_failures(host: str, username: str) -> None:
    with _LOGIN_RL_LOCK:
        for key in _login_rl_keys(host, username):
            _LOGIN_FAILURES.pop(key, None)


def login_account_user(
    username: str,
    password: str,
    device_name: str,
    request: Request,
    *,
    hash_fn: Callable[[str, str], str] = hash_password,
) -> dict[str, Any]:
    """验证学习账号并签发同步会话令牌（含指数退避限流与恒定时间防枚举）。"""
    host = client_host_str(request)
    uname = username.strip()
    retry_after = check_login_rate_limit(host, uname)
    if retry_after > 0:
        raise HTTPException(
            status_code=429,
            detail=error_payload("ERR_RATE_LIMITED", {"seconds": retry_after}),
            headers={"Retry-After": str(retry_after)},
        )
    row = db.q1("SELECT * FROM sync_accounts WHERE lower(username)=lower(?)", (uname,))
    if not row:
        # 恒定时间防账号枚举：对不存在的账号也执行同等 PBKDF2 轮数
        calc_dummy = hash_fn(password, _DUMMY_LOGIN_SALT)
        hmac.compare_digest(calc_dummy, _get_dummy_login_hash())
        lock_sec = record_login_failure(host, uname)
        if lock_sec > 0:
            raise HTTPException(
                status_code=429,
                detail=error_payload("ERR_RATE_LIMITED", {"seconds": lock_sec}),
                headers={"Retry-After": str(lock_sec)},
            )
        raise AppError("ERR_SYNC_ACCOUNT_INVALID_CREDENTIALS", status_code=401)
    calc_hash = hash_fn(password, row["pwd_salt"])
    if not hmac.compare_digest(calc_hash, row["pwd_hash"]):
        lock_sec = record_login_failure(host, uname)
        if lock_sec > 0:
            raise HTTPException(
                status_code=429,
                detail=error_payload("ERR_RATE_LIMITED", {"seconds": lock_sec}),
                headers={"Retry-After": str(lock_sec)},
            )
        raise AppError("ERR_SYNC_ACCOUNT_INVALID_CREDENTIALS", status_code=401)
    clear_login_failures(host, uname)

    now = db.now()
    raw_token = secrets.token_urlsafe(32)
    db.insert("sync_tokens", {
        "token_hash": hash_token(raw_token),
        "account_id": row["id"],
        "device_name": (device_name or "客户端")[:48],
        "created": now,
    })
    snap = db.q1("SELECT revision, updated FROM sync_snapshots WHERE account_id=?", (row["id"],))
    return {
        "ok": True,
        "account_id": row["id"],
        "username": row["username"],
        "sync_token": raw_token,
        "revision": int(snap["revision"]) if snap else 0,
        "updated": snap["updated"] if snap else now,
    }


def pair_key_exchange_handshake(
    *,
    device_id: str,
    device_name: str,
    role: str,
    pin: str,
    client_public_key: str,
    client_nonce: str,
    protocol_version: str,
    request: Request,
    x_sync_pin: str | None = None,
) -> dict[str, Any]:
    """执行扫码配对 X25519 + HKDF-SHA256 密钥协商并原子签发持久化 kwdev_ 令牌与 AEAD 会话。"""
    if protocol_version != sync_crypto.RELAY_PROTOCOL_VERSION:
        raise AppError(
            "ERR_SYNC_PAIR_PROTOCOL_UNSUPPORTED",
            status_code=400,
            params={"supported": sync_crypto.RELAY_PROTOCOL_VERSION},
        )
    incoming_pin = (x_sync_pin or pin or "").strip()
    pin_required = bool(db.get_setting("sync_require_pin", True))
    if not is_loopback(request) or pin_required or incoming_pin or is_revoked_device_id(device_id):
        verify_pin_with_backoff(request, incoming_pin, device_id=device_id, error_code="ERR_SYNC_PAIR_CREDENTIAL_INVALID")

    clean_nonce = (client_nonce or "").strip()
    if len(clean_nonce) < 12 or len(clean_nonce) > 128:
        raise AppError("ERR_SYNC_PAIR_NONCE_INVALID", status_code=400)

    host_ident = sync_crypto.get_or_create_host_identity()
    server_nonce = sync_crypto.b64u_encode(secrets.token_bytes(16))
    eff_device_name = sync_crypto.sanitize_friendly_device_name(device_name or "知络手机端")
    clean_did = re.sub(r"[^A-Za-z0-9_.:-]", "", (device_id or "").strip())[:48] or f"dev_{secrets.token_hex(6)}"

    # 先完成 X25519 公钥合法性校验与会话密钥派生，通过后再写库签发设备令牌（杜绝 400 留孤儿或意外复活撤销设备）
    try:
        session_key = sync_crypto.derive_session_key(
            host_ident["private_key_raw"],
            client_public_key,
            client_nonce=clean_nonce,
            server_nonce=server_nonce,
            host_device_id=host_ident["host_device_id"],
            peer_device_id=clean_did,
        )
    except ValueError as exc:
        raise AppError("ERR_SYNC_KEY_EXCHANGE_INVALID", status_code=400, params={"reason": str(exc)}) from None

    with db.tx():
        eff_device_id, raw_token = issue_device_token(clean_did, eff_device_name, role=role or "手机端")
        meta = sync_crypto.save_peer_session(
            eff_device_id,
            session_key=session_key,
            peer_public_key=client_public_key.strip(),
            host_device_id=host_ident["host_device_id"],
        )
        now = db.now()
        record_peer_device(eff_device_name, role=role or "手机端", state="paired", device_id=eff_device_id)
    friendly_name = sync_crypto.sanitize_friendly_device_name()
    return {
        "ok": True,
        "protocol_version": sync_crypto.RELAY_PROTOCOL_VERSION,
        "cipher": sync_crypto.AEAD_CIPHER,
        "host_device_id": host_ident["host_device_id"],
        "server_name": friendly_name,
        "host_public_key": host_ident["public_key"],
        "host_key_fingerprint": host_ident["key_fingerprint"],
        "server_nonce": server_nonce,
        "key_id": meta["key_id"],
        "device_id": eff_device_id,
        "device_name": eff_device_name,
        "device_token": raw_token,
        "paired_at": now,
    }
