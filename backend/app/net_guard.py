"""Fail-Closed SSRF 防护与纯断网/私密目录隐私策略读取工具。"""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import ipaddress
import logging
import socket
import sys
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from . import config
from .errors import AppError, coerce_error_code

log = logging.getLogger("kw.net_guard")

_MAX_URL_LEN = 2048
_REDIRECT_CODES = (301, 302, 303, 307, 308)
_SENSITIVE_REDIRECT_HEADERS = frozenset({
    "authorization",
    "proxy-authorization",
    "cookie",
    "apikey",
    "api-key",
    "x-api-key",
    "x-auth-token",
    "x-goog-api-key",
    "x-device-token",
    "x-sync-pin",
    "mcp-session-id",
})

_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
_TUN_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")
_UNSPECIFIED_V4_NET = ipaddress.ip_network("0.0.0.0/8")

_RFC1918_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)
_ULA_V6_NET = ipaddress.ip_network("fc00::/7")

_ALWAYS_BLOCKED_METADATA_HOSTS = frozenset({
    "metadata",
    "metadata.google.internal",
    "metadata.azure.internal",
})
_LOOPBACK_HOSTNAMES = frozenset({
    "localhost",
    "localhost.localdomain",
})
_ALWAYS_BLOCKED_HOSTS = _ALWAYS_BLOCKED_METADATA_HOSTS | _LOOPBACK_HOSTNAMES


class UnsafeOutboundUrlError(AppError, ValueError):
    """外发 URL 未通过 Fail-Closed SSRF 安全校验或重定向拦截。"""

    def __init__(
        self,
        error_code: str = "ERR_SSRF_BLOCKED",
        *,
        status_code: int = 400,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
    ) -> None:
        code, det = coerce_error_code(error_code, "ERR_SSRF_BLOCKED", detail=detail)
        super().__init__(code, status_code=status_code, params=params, detail=det)


class AirgappedBlockedError(AppError, RuntimeError):
    """纯断网模式下拦截一切外部网络请求。"""

    def __init__(
        self,
        error_code: str = "ERR_AIRGAPPED_OFFLINE",
        *,
        status_code: int = 503,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
    ) -> None:
        code, det = coerce_error_code(error_code, "ERR_AIRGAPPED_OFFLINE", detail=detail)
        super().__init__(code, status_code=status_code, params=params, detail=det)


def get_privacy_prefs() -> dict[str, Any]:
    """按共享契约读取 user_preferences.privacy 字典（委托给 config.get_privacy_prefs 单一真值，异常时 Fail-Closed）。"""
    return config.get_privacy_prefs()


def get_privacy_flags() -> dict[str, Any]:
    """返回解析后的双隐私锁与局域网服务放行标志。"""
    priv = get_privacy_prefs()
    airgapped = bool(priv.get("airgapped_offline", priv.get("local_only", False)))
    private_vault = bool(priv.get("private_vault_enabled", True))
    allow_lan_webdav = bool(priv.get("allow_lan_services", False) or priv.get("allow_lan_webdav", False))

    raw_folders = priv.get("private_folders")
    if raw_folders is None:
        folders = ["_private"]
    elif isinstance(raw_folders, str):
        folders = [x.strip().strip("/\\") for x in raw_folders.replace("，", ",").replace(";", ",").split(",") if x.strip()]
    elif isinstance(raw_folders, (list, tuple)):
        folders = [str(x).strip().strip("/\\") for x in raw_folders if str(x).strip()]
    else:
        folders = ["_private"]

    return {
        "airgapped": airgapped,
        "private_vault": private_vault,
        "allow_lan_webdav": allow_lan_webdav,
        "private_folders": folders,
    }


def _is_lan_private_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv4Address):
        return any(ip in net for net in _RFC1918_NETS)
    return ip in _ULA_V6_NET


def is_forbidden_ip(
    ip_str: str,
    *,
    allow_lan: bool = False,
    allow_loopback: bool = False,
    allow_tun_fake_ip: bool = False,
) -> bool:
    """判定 IP 是否属于禁止出网的地址段（回环/元数据/链路本地/CGNAT/未指定/组播/保留及默认禁止私网）。"""
    clean = str(ip_str or "").strip().split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(clean)
    except ValueError:
        return True

    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    if allow_tun_fake_ip and isinstance(ip, ipaddress.IPv4Address) and ip in _TUN_FAKE_IP_NET:
        return False

    if ip.is_loopback:
        return not allow_loopback

    if (
        ip.is_link_local
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_reserved
    ):
        return True

    if isinstance(ip, ipaddress.IPv4Address):
        if ip in _UNSPECIFIED_V4_NET or ip in _CGNAT_NET or ip in _TUN_FAKE_IP_NET:
            return True

    if _is_lan_private_ip(ip):
        return not allow_lan

    if ip.is_private:
        return True

    return False


def _try_parse_ip(ip_cand: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(ip_cand)
    except ValueError:
        return None


def validate_outbound_url_detail(
    url: str,
    *,
    allow_lan: bool = False,
    allow_loopback: bool = False,
    resolve_dns: bool = True,
    allow_tun_fake_ip: bool = True,
) -> tuple[bool, str, dict[str, Any]]:
    """Fail-Closed SSRF 校验，返回 `(ok, error_code, params)`。"""
    u = str(url or "").strip()
    if not u:
        return False, "ERR_URL_EMPTY", {}
    if len(u) > _MAX_URL_LEN:
        return False, "ERR_URL_TOO_LONG", {}

    p = urlparse(u)
    if p.scheme not in ("http", "https") or not p.netloc:
        return False, "ERR_URL_SCHEME_UNSUPPORTED", {}

    host = (p.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False, "ERR_URL_HOST_INVALID", {}

    if host in _ALWAYS_BLOCKED_METADATA_HOSTS or host.endswith(".internal"):
        return False, "ERR_SSRF_BLOCKED_HOST", {"host": host}

    if host in _LOOPBACK_HOSTNAMES or host.endswith(".localhost"):
        if allow_loopback:
            return True, "", {}
        return False, "ERR_SSRF_BLOCKED_HOST", {"host": host}

    if not allow_lan and host.endswith((".local", ".lan", ".home", ".arpa")):
        return False, "ERR_SSRF_LAN_BLOCKED", {"host": host}

    # IP 字面量直接校验（禁止字面量 Fake-IP）
    ip_cand = host.split("%", 1)[0]
    if _try_parse_ip(ip_cand) is not None:
        if is_forbidden_ip(ip_cand, allow_lan=allow_lan, allow_loopback=allow_loopback, allow_tun_fake_ip=False):
            return False, "ERR_SSRF_BLOCKED_IP", {"host": host}
        return True, "", {}

    if resolve_dns:
        try:
            port = p.port or (443 if p.scheme == "https" else 80)
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            ips = {info[4][0] for info in infos if info and info[4]}
            if not ips:
                return False, "ERR_SSRF_DNS_EMPTY", {"host": host}
            for ip_s in ips:
                if is_forbidden_ip(ip_s, allow_lan=allow_lan, allow_loopback=allow_loopback, allow_tun_fake_ip=allow_tun_fake_ip):
                    return False, "ERR_SSRF_DNS_PRIVATE", {"host": host}
        except (socket.gaierror, OSError):
            return False, "ERR_SSRF_DNS_FAILED", {"host": host}
        except Exception:  # noqa: BLE001
            return False, "ERR_SSRF_BLOCKED", {}

    return True, "", {}


def validate_outbound_url(
    url: str,
    *,
    allow_lan: bool = False,
    allow_loopback: bool = False,
    resolve_dns: bool = True,
    allow_tun_fake_ip: bool = True,
) -> tuple[bool, str]:
    """Fail-Closed SSRF 校验：仅放行 http/https；默认屏蔽回环、私网、CGNAT、元数据与 DNS 解析失败主机。"""
    ok, code, _params = validate_outbound_url_detail(
        url,
        allow_lan=allow_lan,
        allow_loopback=allow_loopback,
        resolve_dns=resolve_dns,
        allow_tun_fake_ip=allow_tun_fake_ip,
    )
    return ok, ("" if ok else code)


def url_origin(url: str) -> tuple[str, str, int]:
    p = urlparse(str(url or "").strip())
    scheme = (p.scheme or "").lower()
    host = (p.hostname or "").strip().lower().rstrip(".")
    try:
        port = p.port
    except ValueError:
        port = None
    eff_port = int(port) if port is not None else (443 if scheme == "https" else (80 if scheme == "http" else 0))
    return scheme, host, eff_port


_url_origin = url_origin


def _is_loopback_url(url: str) -> bool:
    p = urlparse(str(url or "").strip())
    host = (p.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False
    if host in _LOOPBACK_HOSTNAMES or host.endswith(".localhost"):
        return True
    ip_cand = host.split("%", 1)[0]
    ip = _try_parse_ip(ip_cand)
    if ip is None:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(ip.is_loopback)


def _strip_redirect_credentials(req_kwargs: dict[str, Any]) -> None:
    req_kwargs.pop("auth", None)
    req_kwargs.pop("cookies", None)
    hdrs = req_kwargs.get("headers")
    if hdrs is None:
        return
    if hasattr(hdrs, "items"):
        req_kwargs["headers"] = {
            k: v for k, v in hdrs.items() if str(k).strip().lower() not in _SENSITIVE_REDIRECT_HEADERS
        }
    elif isinstance(hdrs, (list, tuple)):
        req_kwargs["headers"] = [
            (k, v) for k, v in hdrs if str(k).strip().lower() not in _SENSITIVE_REDIRECT_HEADERS
        ]


async def safe_request(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    allow_lan: bool = False,
    allow_loopback: bool = False,
    allow_tun_fake_ip: bool = True,
    max_redirects: int = 5,
    check_airgapped: bool = True,
    **kwargs: Any,
) -> httpx.Response:
    """带逐跳 Fail-Closed SSRF 校验的异步 HTTP 请求封装（禁用盲目自动重定向，跨源重定向剥离认证凭据）。"""
    airgap_active = bool(check_airgapped and get_privacy_flags()["airgapped"])
    cur_url = str(url or "").strip()
    orig_origin = url_origin(cur_url)
    cur_method = method.upper()
    req_kwargs = dict(kwargs)
    req_kwargs["follow_redirects"] = False

    for _hop in range(max_redirects + 1):
        if airgap_active and not (allow_loopback and _is_loopback_url(cur_url)):
            raise AirgappedBlockedError("ERR_AIRGAPPED_OFFLINE")

        ok, code, params = validate_outbound_url_detail(
            cur_url,
            allow_lan=allow_lan,
            allow_loopback=allow_loopback,
            resolve_dns=True,
            allow_tun_fake_ip=allow_tun_fake_ip,
        )
        if not ok:
            raise UnsafeOutboundUrlError(code, params=params)

        if cur_method == "GET" and hasattr(client, "get") and not any(k in req_kwargs for k in ("json", "content", "data", "files")):
            resp = await client.get(cur_url, **req_kwargs)
        elif hasattr(client, "request"):
            resp = await client.request(cur_method, cur_url, **req_kwargs)
        elif cur_method == "POST" and hasattr(client, "post"):
            resp = await client.post(cur_url, **req_kwargs)
        elif cur_method == "PUT" and hasattr(client, "put"):
            resp = await client.put(cur_url, **req_kwargs)
        else:
            raise AttributeError(f"{type(client).__name__} has no request/{cur_method.lower()} method")

        headers = getattr(resp, "headers", None)
        loc = headers.get("location") if headers is not None and hasattr(headers, "get") else None
        if getattr(resp, "status_code", 0) in _REDIRECT_CODES and loc:
            next_url = urljoin(cur_url, loc)
            next_origin = _url_origin(next_url)
            cross_origin = next_origin != _url_origin(cur_url) or next_origin != orig_origin
            if cross_origin:
                _strip_redirect_credentials(req_kwargs)
                jar = getattr(client, "cookies", None)
                if jar is not None and hasattr(jar, "clear"):
                    jar.clear()
                if resp.status_code in (307, 308) and (
                    cur_method not in ("GET", "HEAD")
                    or any(req_kwargs.get(bk) is not None for bk in ("json", "content", "data", "files"))
                ):
                    raise UnsafeOutboundUrlError(
                        "ERR_SSRF_REDIRECT_BLOCKED",
                        params={"reason": f"cross_origin_{resp.status_code}_body_blocked"},
                    )
            req_kwargs.pop("params", None)
            cur_url = next_url
            if resp.status_code in (301, 302, 303) and cur_method not in ("GET", "HEAD"):
                cur_method = "GET"
                for body_key in ("json", "content", "data", "files"):
                    req_kwargs.pop(body_key, None)
            continue
        return resp

    raise UnsafeOutboundUrlError("ERR_SSRF_TOO_MANY_REDIRECTS")


@asynccontextmanager
async def safe_stream(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    allow_lan: bool = False,
    allow_loopback: bool = False,
    allow_tun_fake_ip: bool = True,
    max_redirects: int = 5,
    check_airgapped: bool = True,
    **kwargs: Any,
) -> AsyncIterator[httpx.Response]:
    """带逐跳 Fail-Closed SSRF 校验的异步流式 HTTP 网关（跨源重定向自动剥离认证凭据并关闭中间跳流）。"""
    airgap_active = bool(check_airgapped and get_privacy_flags()["airgapped"])
    cur_url = str(url or "").strip()
    orig_origin = url_origin(cur_url)
    cur_method = method.upper()
    req_kwargs = dict(kwargs)
    req_kwargs["follow_redirects"] = False

    if not hasattr(client, "stream"):
        resp = await safe_request(
            client,
            method,
            url,
            allow_lan=allow_lan,
            allow_loopback=allow_loopback,
            allow_tun_fake_ip=allow_tun_fake_ip,
            max_redirects=max_redirects,
            check_airgapped=check_airgapped,
            **kwargs,
        )
        yield resp
        return

    for _hop in range(max_redirects + 1):
        if airgap_active and not (allow_loopback and _is_loopback_url(cur_url)):
            raise AirgappedBlockedError("ERR_AIRGAPPED_OFFLINE")

        ok, code, params = validate_outbound_url_detail(
            cur_url,
            allow_lan=allow_lan,
            allow_loopback=allow_loopback,
            resolve_dns=True,
            allow_tun_fake_ip=allow_tun_fake_ip,
        )
        if not ok:
            raise UnsafeOutboundUrlError(code, params=params)

        stream_cm = client.stream(cur_method, cur_url, **req_kwargs)
        resp = await stream_cm.__aenter__()
        is_redirect = False
        next_loc: str | None = None
        status_code = 0
        try:
            headers = getattr(resp, "headers", None)
            loc = headers.get("location") if headers is not None and hasattr(headers, "get") else None
            status_code = int(getattr(resp, "status_code", 0) or 0)
            if status_code in _REDIRECT_CODES and loc:
                is_redirect = True
                next_loc = str(loc)
        except BaseException:
            await stream_cm.__aexit__(*sys.exc_info())
            raise

        if is_redirect and next_loc:
            await stream_cm.__aexit__(None, None, None)
            next_url = urljoin(cur_url, next_loc)
            next_origin = _url_origin(next_url)
            cross_origin = next_origin != _url_origin(cur_url) or next_origin != orig_origin
            if cross_origin:
                _strip_redirect_credentials(req_kwargs)
                jar = getattr(client, "cookies", None)
                if jar is not None and hasattr(jar, "clear"):
                    jar.clear()
                if status_code in (307, 308) and (
                    cur_method not in ("GET", "HEAD")
                    or any(req_kwargs.get(bk) is not None for bk in ("json", "content", "data", "files"))
                ):
                    raise UnsafeOutboundUrlError(
                        "ERR_SSRF_REDIRECT_BLOCKED",
                        params={"reason": f"cross_origin_{status_code}_body_blocked"},
                    )
            req_kwargs.pop("params", None)
            cur_url = next_url
            if status_code in (301, 302, 303) and cur_method not in ("GET", "HEAD"):
                cur_method = "GET"
                for body_key in ("json", "content", "data", "files"):
                    req_kwargs.pop(body_key, None)
            continue

        try:
            yield resp
        except BaseException:
            await stream_cm.__aexit__(*sys.exc_info())
            raise
        else:
            await stream_cm.__aexit__(None, None, None)
        return

    raise UnsafeOutboundUrlError("ERR_SSRF_TOO_MANY_REDIRECTS")
