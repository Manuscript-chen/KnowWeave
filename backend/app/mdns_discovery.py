"""知络 KnowWeave · 同 Wi-Fi mDNS (`_knowweave._tcp.local.`) 自动广播与发现模块。

安全与工程约定：
- 所有对外状态、TXT 元数据、设备列表与日志绝不暴露明文局域网数字 IP，仅展示友好设备名与 `.local` 主机名；
- 在 `KW_TESTING=1` 或 `KW_MDNS_DISABLE=1` 隔离测试环境下自动运行于 `standby` 安全模式，绝不开真实多播套接字；
- 真实桌面运行时在后台注册 `_knowweave._tcp.local.` 服务与浏览器，并在退出时干净注销关闭。
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import socket
import threading
from datetime import datetime, timezone
from typing import Any

from . import config, sync_crypto

log = logging.getLogger("kw.mdns")

MDNS_SERVICE_TYPE = "_knowweave._tcp.local."


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_mdns_host(raw_host: str | None, fallback_name: str) -> str:
    s = (raw_host or "").strip().rstrip(".").lower()
    if s and s.endswith(".local") and not sync_crypto.contains_private_lan_ip(s):
        if re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,60}\.local", s):
            return s
    return sync_crypto.make_mdns_hostname(fallback_name)


def _sanitize_peer_record(peer: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(peer, dict):
        return None
    raw_name = str(peer.get("name") or peer.get("device_name") or "知络设备")
    friendly_name = sync_crypto.sanitize_friendly_device_name(raw_name)
    did = re.sub(r"[^A-Za-z0-9_.:-]", "", str(peer.get("device_id") or peer.get("id") or "").strip())[:48]
    if not did:
        did = f"peer_{hashlib.sha256(friendly_name.encode('utf-8')).hexdigest()[:8]}"
    mdns_host = _safe_mdns_host(peer.get("mdns_host") or peer.get("host"), friendly_name)
    try:
        port = int(peer.get("port") or 8765)
        if not (1 <= port <= 65535):
            port = 8765
    except (TypeError, ValueError):
        port = 8765
    role = str(peer.get("role") or "电脑").strip()[:16] or "电脑"
    proto = str(peer.get("relay_protocol_version") or sync_crypto.RELAY_PROTOCOL_VERSION).strip()[:32]
    fp = str(peer.get("pairing_key_fingerprint") or peer.get("pk_fp") or "").strip()[:32]
    return {
        "id": did,
        "device_id": did,
        "name": friendly_name,
        "device_name": friendly_name,
        "role": role,
        "mdns_host": mdns_host,
        "mdns_url": f"http://{mdns_host}:{port}",
        "port": port,
        "relay_protocol_version": proto,
        "pairing_key_fingerprint": fp,
        "state": str(peer.get("state") or "discovered")[:24],
        "last_seen": str(peer.get("last_seen") or _iso_now()),
    }


def _local_non_loopback_ipv4_for_socket_only() -> list[str]:
    """仅供本地 OS 级 RFC 6762 mDNS A 记录内部注册使用，绝不输出到任何 API、UI 或日志。"""
    addrs: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith(("127.", "169.254.", "0.")) and ip not in addrs:
                addrs.append(ip)
    except OSError:
        pass
    return addrs


class _MdnsDiscoveryManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._status: str = "standby"
        self._port: int = 8765
        self._zc: Any = None
        self._service_info: Any = None
        self._browser: Any = None
        self._peers: dict[str, dict[str, Any]] = {}

    def start(self, port: int | None = None) -> dict[str, Any]:
        with self._lock:
            if port is not None and 1 <= int(port) <= 65535:
                self._port = int(port)
            else:
                try:
                    env_port = int(os.environ.get("KW_PORT") or "8765")
                    self._port = env_port if 1 <= env_port <= 65535 else 8765
                except ValueError:
                    self._port = 8765

            if (
                os.environ.get("KW_TESTING") == "1"
                or os.environ.get("KW_MDNS_DISABLE") == "1"
                or config.is_airgapped_offline()
            ):
                self._cleanup_zeroconf_locked()
                self._status = "standby"
                return self.get_status()

            if self._zc is not None:
                return self.get_status()

            try:
                from zeroconf import ServiceBrowser, ServiceInfo, Zeroconf

                ident = sync_crypto.get_or_create_host_identity()
                friendly_name = sync_crypto.sanitize_friendly_device_name()
                mdns_host = sync_crypto.make_mdns_hostname(friendly_name)
                txt_props = {
                    b"app": b"knowweave",
                    b"device_id": ident["host_device_id"].encode("utf-8"),
                    b"name": friendly_name.encode("utf-8"),
                    b"proto": sync_crypto.RELAY_PROTOCOL_VERSION.encode("utf-8"),
                    b"aead": sync_crypto.AEAD_CIPHER.encode("utf-8"),
                    b"pk_fp": ident["key_fingerprint"].encode("utf-8"),
                }
                bind_ips = _local_non_loopback_ipv4_for_socket_only() or ["127.0.0.1"]
                instance_label = re.sub(r"[.\s]+", "-", friendly_name).strip("-") or "KnowWeave"
                svc_name = f"{instance_label[:40]}.{MDNS_SERVICE_TYPE}"
                info = ServiceInfo(
                    MDNS_SERVICE_TYPE,
                    svc_name,
                    port=self._port,
                    properties=txt_props,
                    server=f"{mdns_host}.",
                    parsed_addresses=bind_ips,
                )
                zc = Zeroconf()
                self._zc = zc
                zc.register_service(info, allow_name_change=True)
                self._service_info = info
                self._browser = ServiceBrowser(zc, MDNS_SERVICE_TYPE, handlers=[self._on_service_state_change])
                self._status = "advertising"
            except Exception:  # noqa: BLE001
                log.debug("mDNS advertiser unavailable; staying in safe standby mode")
                self._cleanup_zeroconf_locked()
                self._status = "standby"
            return self.get_status()

    def _on_service_state_change(self, zeroconf: Any, service_type: str, name: str, state_change: Any) -> None:
        try:
            from zeroconf import ServiceStateChange

            if state_change is ServiceStateChange.Removed:
                with self._lock:
                    to_del = [k for k, v in self._peers.items() if v.get("_svc_name") == name]
                    for k in to_del:
                        self._peers.pop(k, None)
                return
            info = zeroconf.get_service_info(service_type, name, timeout=1500)
            if not info:
                return
            props = {
                (k.decode("utf-8", errors="ignore") if isinstance(k, bytes) else str(k)): (
                    v.decode("utf-8", errors="ignore") if isinstance(v, bytes) else str(v or "")
                )
                for k, v in (info.properties or {}).items()
            }
            if props.get("app") != "knowweave":
                return
            own_id = sync_crypto.get_or_create_host_identity()["host_device_id"]
            if props.get("device_id") == own_id:
                return
            rec = _sanitize_peer_record(
                {
                    "device_id": props.get("device_id") or name,
                    "name": props.get("name") or name.split(".")[0],
                    "mdns_host": (info.server or "").rstrip("."),
                    "port": info.port or 8765,
                    "role": "电脑",
                    "relay_protocol_version": props.get("proto") or sync_crypto.RELAY_PROTOCOL_VERSION,
                    "pairing_key_fingerprint": props.get("pk_fp") or "",
                    "state": "discovered",
                }
            )
            if rec:
                rec["_svc_name"] = name
                with self._lock:
                    self._peers[rec["device_id"]] = rec
        except Exception:  # noqa: BLE001
            log.debug("mDNS peer discovery callback skipped")

    def _cleanup_zeroconf_locked(self) -> None:
        if self._browser is not None:
            try:
                self._browser.cancel()
            except Exception:  # noqa: BLE001
                pass
            self._browser = None
        if self._zc is not None:
            try:
                if self._service_info is not None:
                    self._zc.unregister_service(self._service_info)
            except Exception:  # noqa: BLE001
                pass
            try:
                self._zc.close()
            except Exception:  # noqa: BLE001
                pass
            self._zc = None
            self._service_info = None

    def stop(self) -> None:
        with self._lock:
            self._cleanup_zeroconf_locked()
            self._status = "standby"

    def register_peer(self, peer: dict[str, Any]) -> dict[str, Any] | None:
        rec = _sanitize_peer_record(peer)
        if not rec:
            return None
        with self._lock:
            self._peers[rec["device_id"]] = rec
        return {k: v for k, v in rec.items() if not k.startswith("_")}

    def clear_peers(self) -> None:
        with self._lock:
            self._peers.clear()

    def list_peers(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {k: v for k, v in p.items() if not k.startswith("_")}
                for p in self._peers.values()
            ]

    def get_status(self, port: int | None = None) -> dict[str, Any]:
        with self._lock:
            eff_port = int(port) if (port is not None and 1 <= int(port) <= 65535) else self._port
            friendly_name = sync_crypto.sanitize_friendly_device_name()
            mdns_host = sync_crypto.make_mdns_hostname(friendly_name)
            return {
                "enabled": True,
                "status": self._status,
                "service_type": MDNS_SERVICE_TYPE,
                "friendly_name": friendly_name,
                "host": mdns_host,
                "mdns_url": f"http://{mdns_host}:{eff_port}",
                "port": eff_port,
                "peers_count": len(self._peers),
            }


_MANAGER = _MdnsDiscoveryManager()


def start_mdns_advertiser(port: int | None = None) -> dict[str, Any]:
    return _MANAGER.start(port=port)


def stop_mdns_advertiser() -> None:
    _MANAGER.stop()


def get_mdns_status(port: int | None = None) -> dict[str, Any]:
    return _MANAGER.get_status(port=port)


def register_discovered_peer(peer: dict[str, Any]) -> dict[str, Any] | None:
    return _MANAGER.register_peer(peer)


def clear_discovered_peers() -> None:
    _MANAGER.clear_peers()


def list_discovered_peers() -> list[dict[str, Any]]:
    return _MANAGER.list_peers()
