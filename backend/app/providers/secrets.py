"""模型凭据安全存储深模块（系统钥匙串 / Windows DPAPI 带文件元数据缓存 / 测试隔离内存，零明文落盘）。"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from typing import Callable

from .. import config
from ..errors import DomainOSError, DomainRuntimeError

log = logging.getLogger("kw.providers.secrets")

_SERVICE = "knowweave"
_SECRET_LOCK = threading.RLock()
_EPHEMERAL_SECRETS: dict[str, dict[str, str]] = {}
_CRYPTPROTECT_UI_FORBIDDEN = 0x01

# In-process DPAPI cache keyed by (resolved_path, mtime_ns, size) -> dict copy
# Eliminates O(N) full-file DPAPI decryptions inside list_models() while strictly preserving fail-closed error behavior.
_DPAPI_CACHE_KEY: tuple[str, int, int] | None = None
_DPAPI_CACHE_DATA: dict[str, str] | None = None


def invalidate_dpapi_cache() -> None:
    global _DPAPI_CACHE_KEY, _DPAPI_CACHE_DATA
    with _SECRET_LOCK:
        _DPAPI_CACHE_KEY = None
        _DPAPI_CACHE_DATA = None


def _secrets_file():
    return config.data_dir() / "secrets.json"


def _dpapi_secrets_file():
    return config.data_dir() / "secrets.dpapi"


def _use_ephemeral_secrets() -> bool:
    if os.environ.get("KW_TESTING", "").strip().lower() in ("1", "true", "yes"):
        return True
    if os.environ.get("PYTHON_KEYRING_BACKEND", "").strip() == "keyring.backends.fail.Keyring":
        return True
    return False


def _keyring_is_usable() -> bool:
    if _use_ephemeral_secrets():
        return False
    try:
        import keyring
        kr = keyring.get_keyring()
        mod = (getattr(type(kr), "__module__", "") or "").lower()
        name = (getattr(type(kr), "__name__", "") or "").lower()
        if "fail" in mod or "null" in mod or name in ("keyring", "failkeyring", "nullkeyring") and "fail" in mod:
            return False
        if float(getattr(kr, "priority", 1)) <= 0:
            return False
        return True
    except Exception:  # noqa: BLE001
        return False


def _dpapi_protect(raw: bytes) -> bytes:
    if os.name != "nt":
        raise DomainRuntimeError("ERR_DPAPI_WINDOWS_ONLY", status_code=500)
    import ctypes
    from ctypes import wintypes

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "KnowWeave Secrets",
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise DomainOSError(
            "ERR_DPAPI_PROTECT_FAILED",
            status_code=500,
            params={"winerror": int(ctypes.GetLastError())},
            detail="CryptProtectData failed",
        )
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(blob: bytes) -> bytes:
    if os.name != "nt":
        raise DomainRuntimeError("ERR_DPAPI_WINDOWS_ONLY", status_code=500)
    import ctypes
    from ctypes import wintypes

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(blob, len(blob))
    in_blob = _DATA_BLOB(len(blob), buf)
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise DomainOSError(
            "ERR_DPAPI_UNPROTECT_FAILED",
            status_code=500,
            params={"winerror": int(ctypes.GetLastError())},
            detail="CryptUnprotectData failed",
        )
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def _read_dpapi_map() -> dict[str, str]:
    global _DPAPI_CACHE_KEY, _DPAPI_CACHE_DATA
    with _SECRET_LOCK:
        f = _dpapi_secrets_file()
        if not f.exists():
            _DPAPI_CACHE_KEY = None
            _DPAPI_CACHE_DATA = None
            return {}
        try:
            st = f.stat()
            cache_key = (str(f.resolve()), int(st.st_mtime_ns), int(st.st_size))
            if _DPAPI_CACHE_KEY == cache_key and _DPAPI_CACHE_DATA is not None:
                return dict(_DPAPI_CACHE_DATA)
            blob = f.read_bytes()
            if not blob:
                raise DomainOSError(
                    "ERR_DPAPI_UNPROTECT_FAILED",
                    status_code=500,
                    params={"winerror": 0},
                    detail="DPAPI secrets file is empty or truncated",
                )
            plain = _dpapi_unprotect(blob).decode("utf-8")
            obj = json.loads(plain)
            if not isinstance(obj, dict):
                raise DomainOSError(
                    "ERR_DPAPI_UNPROTECT_FAILED",
                    status_code=500,
                    params={"winerror": 0},
                    detail="DPAPI secrets payload is not a JSON object",
                )
            _DPAPI_CACHE_KEY = cache_key
            _DPAPI_CACHE_DATA = dict(obj)
            return dict(obj)
        except DomainOSError:
            _DPAPI_CACHE_KEY = None
            _DPAPI_CACHE_DATA = None
            raise
        except Exception as exc:  # noqa: BLE001
            _DPAPI_CACHE_KEY = None
            _DPAPI_CACHE_DATA = None
            log.warning("failed to read DPAPI secrets map %s: %s", f, exc)
            raise DomainOSError(
                "ERR_DPAPI_UNPROTECT_FAILED",
                status_code=500,
                params={"winerror": 0},
                detail=f"failed to read DPAPI secrets map: {type(exc).__name__}",
            ) from exc


def _write_dpapi_map(data: dict[str, str]) -> None:
    global _DPAPI_CACHE_KEY, _DPAPI_CACHE_DATA
    with _SECRET_LOCK:
        f = _dpapi_secrets_file()
        if not data:
            f.unlink(missing_ok=True)
            _DPAPI_CACHE_KEY = None
            _DPAPI_CACHE_DATA = None
            return
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        enc = _dpapi_protect(raw)
        f.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(f.parent), prefix=".secrets-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fp:
                fp.write(enc)
            os.replace(tmp_name, f)
            st = f.stat()
            _DPAPI_CACHE_KEY = (str(f.resolve()), int(st.st_mtime_ns), int(st.st_size))
            _DPAPI_CACHE_DATA = dict(data)
        except BaseException:
            _DPAPI_CACHE_KEY = None
            _DPAPI_CACHE_DATA = None
            try:
                os.unlink(tmp_name)
            except OSError:
                log.warning("failed to remove temporary DPAPI file %s", tmp_name, exc_info=True)
            raise


def _store_secret_no_migrate(model_id: str, key: str | None) -> str:
    with _SECRET_LOCK:
        data_key = str(config.data_dir())
        if _use_ephemeral_secrets():
            bucket = _EPHEMERAL_SECRETS.setdefault(data_key, {})
            if key:
                bucket[model_id] = key
            else:
                bucket.pop(model_id, None)
            return "ephemeral"

        if _keyring_is_usable():
            try:
                import keyring
                if key:
                    keyring.set_password(_SERVICE, model_id, key)
                else:
                    try:
                        keyring.delete_password(_SERVICE, model_id)
                    except Exception as exc:  # noqa: BLE001
                        log.debug("keyring delete_password skipped for %s: %s", model_id, exc)
                if _dpapi_secrets_file().exists():
                    dp_map = _read_dpapi_map()
                    if model_id in dp_map:
                        dp_map.pop(model_id, None)
                        _write_dpapi_map(dp_map)
                return "keyring"
            except Exception as exc:  # noqa: BLE001
                log.warning("keyring secret write failed for %s, falling back: %s", model_id, exc)

        if os.name == "nt":
            dp_map = _read_dpapi_map()
            if key:
                dp_map[model_id] = key
            else:
                dp_map.pop(model_id, None)
            _write_dpapi_map(dp_map)
            return "dpapi"

        # 非 Windows 且系统钥匙串不可用时，绝不落盘明文 secrets.json，退回进程内临时存储
        bucket = _EPHEMERAL_SECRETS.setdefault(data_key, {})
        if key:
            bucket[model_id] = key
        else:
            bucket.pop(model_id, None)
        return "ephemeral"


def _migrate_legacy_secrets(*, store_fn: Callable[[str, str | None], str] | None = None) -> None:
    fn = store_fn or _store_secret_no_migrate
    with _SECRET_LOCK:
        f = _secrets_file()
        if not f.exists():
            return
        try:
            raw_text = f.read_text("utf-8")
            parsed = json.loads(raw_text) if raw_text.strip() else {}
        except Exception as exc:  # noqa: BLE001
            log.warning("failed to read legacy plaintext secrets file %s: %s", f, exc)
            return
        if not isinstance(parsed, dict):
            log.warning("legacy plaintext secrets file %s is not a JSON object; leaving untouched", f)
            return
        for mid, val in parsed.items():
            if mid and isinstance(val, str) and val.strip():
                fn(str(mid), val.strip())
        try:
            f.unlink(missing_ok=True)
        except Exception as exc:  # noqa: BLE001
            log.warning("failed to remove legacy plaintext secrets file %s: %s", f, exc)


def get_secret_storage_status() -> dict:
    """返回当前凭据存储后端状态（绝不返回任何密钥明文或路径）。"""
    if _use_ephemeral_secrets():
        backend = "ephemeral"
    elif _keyring_is_usable():
        backend = "keyring"
    elif os.name == "nt":
        backend = "dpapi"
    else:
        backend = "ephemeral"
    return {
        "backend": backend,
        "hardware_backed": backend in ("keyring", "dpapi"),
        "ephemeral": backend == "ephemeral",
    }


def set_api_key(model_id: str, key: str | None) -> str:
    """存入系统钥匙串或 Windows DPAPI 加密库（测试模式下使用隔离内存），绝不写明文 secrets.json。"""
    with _SECRET_LOCK:
        _migrate_legacy_secrets()
        return _store_secret_no_migrate(model_id, key)


def get_api_key(model_id: str) -> str | None:
    with _SECRET_LOCK:
        _migrate_legacy_secrets()
        data_key = str(config.data_dir())
        if _use_ephemeral_secrets():
            return _EPHEMERAL_SECRETS.get(data_key, {}).get(model_id)
        if _keyring_is_usable():
            try:
                import keyring
                k = keyring.get_password(_SERVICE, model_id)
                if k:
                    return k
            except Exception as exc:  # noqa: BLE001
                log.debug("keyring get_password fallback for %s: %s", model_id, exc)
        if os.name == "nt" and _dpapi_secrets_file().exists():
            try:
                val = _read_dpapi_map().get(model_id)
                if val:
                    return val
            except DomainOSError as exc:
                log.warning("failed to read DPAPI secret for %s: %s", model_id, exc)
                return None
        return _EPHEMERAL_SECRETS.get(data_key, {}).get(model_id)
