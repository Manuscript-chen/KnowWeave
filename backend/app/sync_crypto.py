"""知络 KnowWeave · 跨端同步密码学与鉴权加固核心模块。

职责：
1. PIN 暴力试探指数退避限流器（按哈希化来源键与设备 ID 追踪失败计数与锁定冷却，零明文内网 IP 落盘）；
2. X25519 + HKDF-SHA256 配对密钥协商（主机私钥存于 keyring/DPAPI，会话密钥永不经明文传输）；
3. 标准化 relay_protocol_v1 AES-256-GCM AEAD 加密信封（外层路由头整体绑定为 AAD，带单调递增 seq 防重放与 TTL 时效核验）；
4. 内网明文 IP 擦除与友好设备名净化助手。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import math
import re
import secrets
import socket
import threading
import time
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import db
from .errors import DomainValueError
from .providers import registry

log = logging.getLogger("kw.sync_crypto")
_STATE_LOCK = threading.RLock()
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1", "localhost", "testclient"})

# ================================================================== 常量与协议头规范
RELAY_PROTOCOL_VERSION = "relay_protocol_v1"
RELAY_MIN_CLIENT_VERSION = "1.0"
AEAD_CIPHER = "AES-256-GCM"
GCM_NONCE_BYTES = 12
GCM_TAG_BYTES = 16
DEFAULT_ENVELOPE_TTL_SEC = 60
MIN_ENVELOPE_TTL_SEC = 5
MAX_ENVELOPE_TTL_SEC = 300

PIN_MAX_FAILURES = 5
PIN_WINDOW_SEC = 300
PIN_BASE_LOCKOUT_SEC = 30
PIN_MAX_LOCKOUT_SEC = 900
_RATE_LIMIT_SETTING_KEY = "sync_pin_rate_limits"
_HOST_IDENTITY_SETTING_KEY = "sync_host_identity"
_HOST_PRIV_KEY_SECRET_ID = "setting:sync_x25519_priv"
_AEAD_SESSIONS_SETTING_KEY = "sync_aead_sessions"
_MAX_BUCKETS = 256

_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b")
_PRIVATE_IPV4_RE = re.compile(
    r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"
)


class EnvelopeVerificationError(DomainValueError):
    """AEAD 加密信封验签、防重放或协议头校验失败异常。"""

    def __init__(
        self,
        error_code: str,
        *,
        reason_code: str = "aead_invalid",
        status_code: int = 403,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
    ) -> None:
        code = error_code if str(error_code).startswith("ERR_") else "ERR_SYNC_ENVELOPE_INVALID"
        super().__init__(code, status_code=status_code, params=params, detail=detail or error_code)
        self.reason_code = reason_code


# ================================================================== Base64URL 与 IP 脱敏助手
def b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64u_decode(text: str) -> bytes:
    s = (text or "").strip()
    if not s or not re.fullmatch(r"[A-Za-z0-9_-]+", s):
        raise ValueError("Invalid base64url string")
    pad = "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode((s + pad).encode("ascii"))


def sanitize_no_lan_ip(text: str | None) -> str:
    """擦除任意文本中的明文 IPv4 地址，确保界面、日志与错误响应零明文内网 IP 暴露。"""
    s = str(text or "")
    if not s:
        return ""
    return _IPV4_RE.sub("[LAN-PEER]", s)


def contains_private_lan_ip(text: str | None) -> bool:
    return bool(_PRIVATE_IPV4_RE.search(str(text or "")))


def is_loopback_request(request: Any) -> bool:
    """严格判定请求来源是否为本机回环；request.client 为 None 或空 host 绝不放行。"""
    if request is None or getattr(request, "client", None) is None:
        return False
    host = (getattr(request.client, "host", None) or "").strip().lower()
    if not host:
        return False
    return host in _LOOPBACK_HOSTS


class LanIpRedactingFilter(logging.Filter):
    """日志脱敏过滤器：自动擦除日志消息与格式化参数中的局域网私网 IPv4 地址。"""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str) and _PRIVATE_IPV4_RE.search(record.msg):
            record.msg = _PRIVATE_IPV4_RE.sub("[LAN-PEER]", record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    _PRIVATE_IPV4_RE.sub("[LAN-PEER]", a) if isinstance(a, str) else a
                    for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: (_PRIVATE_IPV4_RE.sub("[LAN-PEER]", v) if isinstance(v, str) else v)
                    for k, v in record.args.items()
                }
        return True


_LOG_FILTER = LanIpRedactingFilter()


def install_log_ip_redaction() -> None:
    """为应用与 ASGI 核心日志器安装私网 IP 擦除过滤器（幂等）。"""
    for logger_name in ("kw", "kw.mdns", "kw.sync_crypto", "uvicorn.access", "uvicorn.error"):
        lg = logging.getLogger(logger_name)
        if _LOG_FILTER not in lg.filters:
            lg.addFilter(_LOG_FILTER)


def sanitize_friendly_device_name(raw_name: str | None = None) -> str:
    """生成不含明文 IP 的可读友好设备名。"""
    candidate = str(raw_name if raw_name is not None else (socket.gethostname() or "")).strip()
    candidate = _IPV4_RE.sub("", candidate).strip(" -_.")
    if not candidate:
        return "KnowWeave-Desktop"
    return candidate[:48]


def make_mdns_hostname(friendly_name: str | None = None) -> str:
    """将友好设备名映射为合法 RFC 6762 `.local` 主机名（绝不含数字 IP）。"""
    clean = sanitize_friendly_device_name(friendly_name)
    slug = re.sub(r"[^a-z0-9-]+", "-", clean.lower()).strip("-")
    if not slug or re.fullmatch(r"[\d-]+", slug):
        short_hash = hashlib.sha256(clean.encode("utf-8")).hexdigest()[:8]
        slug = f"knowweave-{short_hash}"
    if not slug.startswith("knowweave-") and len(slug) < 3:
        slug = f"knowweave-{slug}"
    return f"{slug[:48]}.local"


# ================================================================== PIN 指数退避限流器
def _hash_bucket_key(prefix: str, raw: str) -> str:
    digest = hashlib.sha256(f"{prefix}:{raw}".encode("utf-8")).hexdigest()[:24]
    return f"{prefix}_{digest}"


def pin_rate_limit_keys(client_host: str | None, device_id: str | None = None) -> list[str]:
    """为 PIN 限流生成不含明文 IP 的稳定分桶键列表。"""
    host = (client_host or "").strip().lower() or "unknown"
    keys = [_hash_bucket_key("ip", host)]
    did = (device_id or "").strip()
    if did:
        keys.append(_hash_bucket_key("dev", did[:64]))
    return keys


def _load_buckets(now: float) -> dict[str, dict[str, Any]]:
    raw = db.get_setting(_RATE_LIMIT_SETTING_KEY, {})
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, dict[str, Any]] = {}
    for k, v in raw.items():
        if not isinstance(v, dict):
            continue
        locked_until = float(v.get("locked_until") or 0.0)
        last_fail = float(v.get("last_fail") or 0.0)
        if locked_until > now or (now - last_fail) <= max(PIN_WINDOW_SEC, PIN_MAX_LOCKOUT_SEC):
            cleaned[str(k)] = {
                "fails": int(v.get("fails") or 0),
                "lockouts": int(v.get("lockouts") or 0),
                "first_fail": float(v.get("first_fail") or last_fail),
                "last_fail": last_fail,
                "locked_until": locked_until,
            }
    if len(cleaned) > _MAX_BUCKETS:
        newest = sorted(cleaned.items(), key=lambda kv: kv[1]["last_fail"], reverse=True)[:_MAX_BUCKETS]
        cleaned = dict(newest)
    return cleaned


def _save_buckets(buckets: dict[str, dict[str, Any]]) -> None:
    db.set_setting(_RATE_LIMIT_SETTING_KEY, buckets)


def check_pin_lockout(
    client_host: str | None,
    device_id: str | None = None,
    *,
    now: float | None = None,
) -> int:
    """检查当前来源是否处于 PIN 退避锁定中；若锁定返回剩余冷却秒数（>=1），否则返回 0。"""
    ts = time.time() if now is None else float(now)
    with _STATE_LOCK:
        buckets = _load_buckets(ts)
        max_remaining = 0.0
        for key in pin_rate_limit_keys(client_host, device_id):
            b = buckets.get(key)
            if b and b["locked_until"] > ts:
                max_remaining = max(max_remaining, b["locked_until"] - ts)
        return int(math.ceil(max_remaining)) if max_remaining > 0 else 0


def record_pin_failure(
    client_host: str | None,
    device_id: str | None = None,
    *,
    now: float | None = None,
) -> int:
    """记录一次 PIN 校验失败；若触发退避锁定返回冷却秒数（>=1），否则返回 0。"""
    ts = time.time() if now is None else float(now)
    with _STATE_LOCK:
        buckets = _load_buckets(ts)
        max_lockout = 0
        for key in pin_rate_limit_keys(client_host, device_id):
            b = buckets.get(key)
            if not b or (ts - b["last_fail"] > PIN_WINDOW_SEC and b["locked_until"] <= ts):
                b = {"fails": 0, "lockouts": 0, "first_fail": ts, "last_fail": ts, "locked_until": 0.0}
            b["fails"] += 1
            b["last_fail"] = ts
            if b["fails"] >= PIN_MAX_FAILURES:
                lock_sec = min(PIN_MAX_LOCKOUT_SEC, PIN_BASE_LOCKOUT_SEC * (2 ** b["lockouts"]))
                b["lockouts"] += 1
                b["fails"] = 0
                b["locked_until"] = ts + lock_sec
                max_lockout = max(max_lockout, int(lock_sec))
            buckets[key] = b
        _save_buckets(buckets)
        return max_lockout


def clear_pin_failures(client_host: str | None, device_id: str | None = None) -> None:
    """PIN 校验成功后清除对应分桶的失败计数与退避记录。"""
    ts = time.time()
    with _STATE_LOCK:
        buckets = _load_buckets(ts)
        changed = False
        for key in pin_rate_limit_keys(client_host, device_id):
            if key in buckets:
                del buckets[key]
                changed = True
        if changed:
            _save_buckets(buckets)


# ================================================================== X25519 + HKDF-SHA256 密钥协商
def generate_x25519_keypair() -> tuple[bytes, str]:
    """生成一对 X25519 密钥，返回 (32 字节原始私钥, base64url 编码 32 字节公钥)。"""
    priv = X25519PrivateKey.generate()
    priv_raw = priv.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pub_raw = priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return priv_raw, b64u_encode(pub_raw)


def compute_public_key_fingerprint(pub_b64u: str) -> str:
    raw = b64u_decode(pub_b64u)
    hx = hashlib.sha256(raw).hexdigest()[:16].upper()
    return f"{hx[0:4]}-{hx[4:8]}-{hx[8:12]}-{hx[12:16]}"


def compute_key_id(session_key: bytes) -> str:
    return hashlib.sha256(session_key).hexdigest()[:16]


def get_or_create_host_identity() -> dict[str, Any]:
    """获取或初始化桌面端持久化设备 ID 与 X25519 密钥对（私钥仅存 keyring/DPAPI）。"""
    with _STATE_LOCK:
        saved = db.get_setting(_HOST_IDENTITY_SETTING_KEY, {})
        if not isinstance(saved, dict):
            saved = {}
        host_did = str(saved.get("host_device_id") or "").strip()
        if not host_did.startswith("pc_"):
            host_did = f"pc_{secrets.token_hex(6)}"

        priv_b64 = registry.get_api_key(_HOST_PRIV_KEY_SECRET_ID) or ""
        priv_raw: bytes | None = None
        pub_b64 = ""
        if priv_b64:
            try:
                cand = b64u_decode(priv_b64)
                if len(cand) == 32:
                    pk = X25519PrivateKey.from_private_bytes(cand)
                    pub_raw = pk.public_key().public_bytes(
                        encoding=serialization.Encoding.Raw,
                        format=serialization.PublicFormat.Raw,
                    )
                    priv_raw = cand
                    pub_b64 = b64u_encode(pub_raw)
            except Exception as exc:  # noqa: BLE001
                log.warning("Failed to load stored host X25519 keypair; regenerating identity: %s", type(exc).__name__)
                priv_raw = None

        if priv_raw is None:
            priv_raw, pub_b64 = generate_x25519_keypair()
            registry.set_api_key(_HOST_PRIV_KEY_SECRET_ID, b64u_encode(priv_raw))

        fp = compute_public_key_fingerprint(pub_b64)
        if saved.get("host_device_id") != host_did or saved.get("public_key") != pub_b64 or saved.get("key_fingerprint") != fp:
            db.set_setting(
                _HOST_IDENTITY_SETTING_KEY,
                {
                    "host_device_id": host_did,
                    "public_key": pub_b64,
                    "key_fingerprint": fp,
                    "updated_at": db.now(),
                },
            )
        return {
            "host_device_id": host_did,
            "public_key": pub_b64,
            "key_fingerprint": fp,
            "private_key_raw": priv_raw,
        }


def derive_session_key(
    local_priv_raw: bytes,
    peer_pub_b64u: str,
    *,
    client_nonce: str,
    server_nonce: str,
    host_device_id: str,
    peer_device_id: str,
) -> bytes:
    """使用 X25519 + HKDF-SHA256 在两端本地独立派生相同的 32 字节 AES-256-GCM 会话密钥。"""
    if not isinstance(local_priv_raw, (bytes, bytearray)) or len(local_priv_raw) != 32:
        raise ValueError("Invalid local X25519 private key length")
    peer_pub_raw = b64u_decode(peer_pub_b64u)
    if len(peer_pub_raw) != 32:
        raise ValueError("Invalid peer X25519 public key length")
    priv_obj = X25519PrivateKey.from_private_bytes(bytes(local_priv_raw))
    pub_obj = X25519PublicKey.from_public_bytes(peer_pub_raw)
    shared = priv_obj.exchange(pub_obj)
    if shared == b"\x00" * 32:
        raise ValueError("Degenerate X25519 shared secret rejected")
    salt = hashlib.sha256(f"{client_nonce}|{server_nonce}".encode("utf-8")).digest()
    info = f"knowweave:{RELAY_PROTOCOL_VERSION}:aead:v1|{host_device_id}|{peer_device_id}".encode("utf-8")
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(shared)


def derive_passphrase_key(passphrase: str, namespace: str) -> bytes:
    """为外部云库/WebDAV 端到端加密信封派生 32 字节 AES-256-GCM 密钥（PBKDF2-HMAC-SHA256）。"""
    clean_pass = (passphrase or "").strip()
    if len(clean_pass) < 6:
        raise DomainValueError("ERR_SYNC_PASSPHRASE_TOO_SHORT")
    salt = hashlib.sha256(f"knowweave:cloud_aead:v1:{namespace}".encode("utf-8")).digest()
    return hashlib.pbkdf2_hmac("sha256", clean_pass.encode("utf-8"), salt, 200_000, dklen=32)


# ================================================================== relay_protocol_v1 AES-256-GCM AEAD 信封
def canonical_header_aad(header: dict[str, Any]) -> bytes:
    """将 relay_protocol_v1 外层路由头序列化为规范 UTF-8 JSON 字节作为 AEAD AAD，任何字段篡改均导致验签失败。"""
    return json.dumps(header, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def seal_envelope(
    payload: dict[str, Any],
    *,
    session_key: bytes,
    sender_device_id: str,
    target_device_id: str,
    seq: int,
    ttl: int = DEFAULT_ENVELOPE_TTL_SEC,
    envelope_id: str | None = None,
    timestamp: int | None = None,
) -> dict[str, Any]:
    """将业务载荷封装为标准 relay_protocol_v1 AES-256-GCM AEAD 加密信封。"""
    if not isinstance(session_key, (bytes, bytearray)) or len(session_key) != 32:
        raise ValueError("AES-256-GCM requires a 32-byte key")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
        raise ValueError("Envelope seq must be a positive integer")
    if isinstance(ttl, bool) or not isinstance(ttl, int) or not (MIN_ENVELOPE_TTL_SEC <= ttl <= MAX_ENVELOPE_TTL_SEC):
        raise ValueError(f"Envelope ttl must be between {MIN_ENVELOPE_TTL_SEC} and {MAX_ENVELOPE_TTL_SEC}")

    ts = int(time.time()) if timestamp is None else int(timestamp)
    env_id = (envelope_id or f"env_{secrets.token_hex(8)}").strip()
    header = {
        "protocol_version": RELAY_PROTOCOL_VERSION,
        "min_client_version": RELAY_MIN_CLIENT_VERSION,
        "envelope_id": env_id,
        "sender_device_id": str(sender_device_id),
        "target_device_id": str(target_device_id),
        "key_id": compute_key_id(bytes(session_key)),
        "seq": seq,
        "timestamp": ts,
        "ttl": ttl,
        "cipher": AEAD_CIPHER,
    }
    aad = canonical_header_aad(header)
    nonce = secrets.token_bytes(GCM_NONCE_BYTES)
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ct_and_tag = AESGCM(bytes(session_key)).encrypt(nonce, plaintext, aad)
    ciphertext = ct_and_tag[:-GCM_TAG_BYTES]
    mac = ct_and_tag[-GCM_TAG_BYTES:]
    return {
        "header": header,
        "nonce": b64u_encode(nonce),
        "ciphertext": b64u_encode(ciphertext),
        "mac": b64u_encode(mac),
    }


def open_envelope(
    envelope: dict[str, Any],
    *,
    session_key: bytes,
    expected_sender_device_id: str | None = None,
    expected_target_device_id: str | None = None,
    min_seq: int = 1,
    now: int | None = None,
    enforce_ttl: bool = True,
) -> dict[str, Any]:
    """校验并解封 relay_protocol_v1 AES-256-GCM AEAD 加密信封（先核协议头/序号/时效，再做 AEAD 验签解密）。"""
    if not isinstance(envelope, dict):
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_INVALID", reason_code="invalid_format")
    header = envelope.get("header")
    if not isinstance(header, dict):
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_HEADER_MISSING", reason_code="invalid_format")

    if header.get("protocol_version") != RELAY_PROTOCOL_VERSION:
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_PROTOCOL_MISMATCH", reason_code="protocol_mismatch")
    if header.get("cipher") != AEAD_CIPHER:
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_CIPHER_MISMATCH", reason_code="cipher_mismatch")

    sender_id = str(header.get("sender_device_id") or "")
    target_id = str(header.get("target_device_id") or "")
    if not sender_id or not target_id or not str(header.get("envelope_id") or ""):
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_HEADER_INCOMPLETE", reason_code="invalid_format")
    if expected_sender_device_id and not hmac.compare_digest(sender_id, expected_sender_device_id):
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_SENDER_MISMATCH", reason_code="sender_mismatch")
    if expected_target_device_id and not hmac.compare_digest(target_id, expected_target_device_id):
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_TARGET_MISMATCH", reason_code="target_mismatch")

    expected_key_id = compute_key_id(bytes(session_key))
    incoming_key_id = str(header.get("key_id") or "")
    if not hmac.compare_digest(incoming_key_id, expected_key_id):
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_KEY_MISMATCH", reason_code="key_id_mismatch")

    seq = header.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_SEQ_INVALID", reason_code="invalid_format")
    if seq < min_seq:
        raise EnvelopeVerificationError(
            "ERR_SYNC_ENVELOPE_REPLAY_SEQ",
            reason_code="replay_seq",
            params={"seq": seq, "min_seq": min_seq},
        )

    ts = header.get("timestamp")
    ttl = header.get("ttl")
    if isinstance(ts, bool) or not isinstance(ts, int) or isinstance(ttl, bool) or not isinstance(ttl, int):
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_TIMESTAMP_INVALID", reason_code="invalid_format")
    if not (MIN_ENVELOPE_TTL_SEC <= ttl <= MAX_ENVELOPE_TTL_SEC):
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_TTL_OUT_OF_RANGE", reason_code="expired_ttl")
    if enforce_ttl:
        now_ts = int(time.time()) if now is None else int(now)
        if abs(now_ts - ts) > ttl:
            raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_EXPIRED", reason_code="expired_ttl")

    try:
        nonce = b64u_decode(str(envelope.get("nonce") or ""))
        ciphertext = b64u_decode(str(envelope.get("ciphertext") or ""))
        mac = b64u_decode(str(envelope.get("mac") or ""))
    except ValueError as exc:
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_ENCODING_CORRUPT", reason_code="invalid_format") from exc

    if len(nonce) != GCM_NONCE_BYTES or len(mac) != GCM_TAG_BYTES:
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_TAG_LENGTH_INVALID", reason_code="aead_tag_invalid")

    aad = canonical_header_aad(header)
    try:
        plaintext = AESGCM(bytes(session_key)).decrypt(nonce, ciphertext + mac, aad)
    except InvalidTag as exc:
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_TAG_INVALID", reason_code="aead_tag_invalid") from exc

    try:
        decoded = json.loads(plaintext.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_JSON_INVALID", reason_code="invalid_format") from exc
    if not isinstance(decoded, dict):
        raise EnvelopeVerificationError("ERR_SYNC_ENVELOPE_PAYLOAD_NOT_OBJECT", reason_code="invalid_format")
    return decoded


# ================================================================== 已配对设备 AEAD 会话状态管理
def _session_key_secret_id(device_id: str) -> str:
    return f"setting:sync_aead_key:{device_id}"


def save_peer_session(
    device_id: str,
    *,
    session_key: bytes,
    peer_public_key: str,
    host_device_id: str,
) -> dict[str, Any]:
    """持久化单台配对设备的 AEAD 会话密钥（存 keyring/DPAPI）与防重放单调序号状态。"""
    with _STATE_LOCK:
        key_id = compute_key_id(session_key)
        registry.set_api_key(_session_key_secret_id(device_id), b64u_encode(session_key))
        sessions = db.get_setting(_AEAD_SESSIONS_SETTING_KEY, {})
        if not isinstance(sessions, dict):
            sessions = {}
        now = db.now()
        meta = {
            "device_id": device_id,
            "host_device_id": host_device_id,
            "peer_public_key": peer_public_key,
            "key_id": key_id,
            "protocol_version": RELAY_PROTOCOL_VERSION,
            "cipher": AEAD_CIPHER,
            "last_rx_seq": 0,
            "last_tx_seq": 0,
            "created_at": now,
            "updated_at": now,
        }
        sessions[device_id] = meta
        db.set_setting(_AEAD_SESSIONS_SETTING_KEY, sessions)
        return meta


def get_peer_session(device_id: str) -> dict[str, Any] | None:
    """加载指定配对设备的 AEAD 会话元数据与 32 字节对称密钥。"""
    with _STATE_LOCK:
        sessions = db.get_setting(_AEAD_SESSIONS_SETTING_KEY, {})
        if not isinstance(sessions, dict):
            return None
        meta = sessions.get(device_id)
        if not isinstance(meta, dict):
            return None
        raw_b64 = registry.get_api_key(_session_key_secret_id(device_id)) or ""
        if not raw_b64:
            return None
        try:
            key_bytes = b64u_decode(raw_b64)
            if len(key_bytes) != 32:
                return None
        except ValueError:
            return None
        return {**meta, "session_key": key_bytes}


def verify_and_open_peer_envelope(
    device_id: str,
    envelope: dict[str, Any],
    *,
    expected_target_device_id: str,
    now: int | None = None,
) -> tuple[dict[str, Any], bytes, int]:
    """在互斥锁内原子执行 AEAD 验签 + 防重放检查 + 立即提交 last_rx_seq，杜绝异步并发 TOCTOU 重放竞态。"""
    with _STATE_LOCK:
        session = get_peer_session(device_id)
        if not session:
            raise EnvelopeVerificationError(
                "ERR_SYNC_DEVICE_SESSION_MISSING",
                reason_code="session_missing",
                status_code=401,
            )
        min_seq = int(session.get("last_rx_seq") or 0) + 1
        opened = open_envelope(
            envelope,
            session_key=session["session_key"],
            expected_sender_device_id=device_id,
            expected_target_device_id=expected_target_device_id,
            min_seq=min_seq,
            now=now,
        )
        accepted_seq = int(envelope["header"]["seq"])
        sessions = db.get_setting(_AEAD_SESSIONS_SETTING_KEY, {})
        if not isinstance(sessions, dict) or device_id not in sessions:
            raise EnvelopeVerificationError("ERR_SYNC_DEVICE_SESSION_REVOKED", reason_code="session_missing", status_code=401)
        meta = dict(sessions[device_id])
        meta["last_rx_seq"] = max(int(meta.get("last_rx_seq") or 0), accepted_seq)
        meta["updated_at"] = db.now()
        sessions[device_id] = meta
        db.set_setting(_AEAD_SESSIONS_SETTING_KEY, sessions)
        return opened, session["session_key"], accepted_seq


def allocate_peer_tx_seq(device_id: str) -> int:
    """原子分配下一个严格单调递增的响应信封出站序号。"""
    with _STATE_LOCK:
        sessions = db.get_setting(_AEAD_SESSIONS_SETTING_KEY, {})
        if not isinstance(sessions, dict) or device_id not in sessions:
            raise ValueError("Peer AEAD session missing")
        meta = dict(sessions[device_id])
        next_tx = int(meta.get("last_tx_seq") or 0) + 1
        meta["last_tx_seq"] = next_tx
        meta["updated_at"] = db.now()
        sessions[device_id] = meta
        db.set_setting(_AEAD_SESSIONS_SETTING_KEY, sessions)
        return next_tx


def commit_peer_rx_and_next_tx_seq(device_id: str, accepted_rx_seq: int) -> int:
    """兼容助手：在互斥锁内提交入站序号并分配出站序号。"""
    with _STATE_LOCK:
        sessions = db.get_setting(_AEAD_SESSIONS_SETTING_KEY, {})
        if not isinstance(sessions, dict) or device_id not in sessions:
            raise ValueError("Peer AEAD session missing")
        meta = dict(sessions[device_id])
        meta["last_rx_seq"] = max(int(meta.get("last_rx_seq") or 0), int(accepted_rx_seq))
        next_tx = int(meta.get("last_tx_seq") or 0) + 1
        meta["last_tx_seq"] = next_tx
        meta["updated_at"] = db.now()
        sessions[device_id] = meta
        db.set_setting(_AEAD_SESSIONS_SETTING_KEY, sessions)
        return next_tx


def revoke_peer_session(device_id: str) -> None:
    """设备被撤销时立即销毁其 AEAD 会话密钥与防重放状态。"""
    with _STATE_LOCK:
        registry.set_api_key(_session_key_secret_id(device_id), "")
        sessions = db.get_setting(_AEAD_SESSIONS_SETTING_KEY, {})
        if isinstance(sessions, dict) and device_id in sessions:
            del sessions[device_id]
            db.set_setting(_AEAD_SESSIONS_SETTING_KEY, sessions)


def list_active_aead_device_ids() -> set[str]:
    with _STATE_LOCK:
        sessions = db.get_setting(_AEAD_SESSIONS_SETTING_KEY, {})
        if not isinstance(sessions, dict):
            return set()
        return {str(k) for k in sessions.keys()}
