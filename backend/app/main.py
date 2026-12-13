"""知络 KnowWeave 后端入口（FastAPI）。

运行：  backend/.venv/Scripts/python -m uvicorn app.main:app --app-dir backend --port 8765
"""
from __future__ import annotations

import importlib
import ipaddress
import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .errors import AppError, error_payload
from .providers.registry import ensure_defaults

log = logging.getLogger("kw")

@asynccontextmanager
async def lifespan(_app):
    import asyncio
    import os
    await startup()

    async def _idle_memory_consolidator():
        """空闲期自动整理长期记忆（每 15 分钟检查一次，仅在无活跃对话流时执行，防止记忆无限膨胀）。"""
        while True:
            try:
                await asyncio.sleep(900)
                from .harness import agent as _agent, seed as _seed
                if _agent.RUNS:
                    continue
                from .memory import strategies as _mem
                sid = (_seed.settings().get("default_memory") or "v6").lower()
                await _mem.get_strategy(sid).consolidate()
            except asyncio.CancelledError:
                break
            except Exception:  # noqa: BLE001
                log.debug("空闲记忆整理跳过", exc_info=True)

    task = asyncio.create_task(_idle_memory_consolidator())
    from . import mdns_discovery, sync_crypto
    from .vault import watcher as _vault_watcher
    sync_crypto.install_log_ip_redaction()
    mdns_discovery.start_mdns_advertiser()
    _watch_flag = (os.environ.get("KW_VAULT_WATCH") or "").strip().lower()
    _is_testing = (os.environ.get("KW_TESTING") or "").strip() == "1"
    _enable_watch = _watch_flag in ("1", "true", "on") or (not _is_testing and _watch_flag not in ("0", "false", "off"))
    if _enable_watch:
        await _vault_watcher.get_watcher().start()
    try:
        yield
    finally:
        await _vault_watcher.get_watcher().stop()
        mdns_discovery.stop_mdns_advertiser()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


_LOOPBACK_ORIGIN_RE = re.compile(
    r"^(?:https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?|(?:capacitor|ionic|tauri)://localhost(?::\d{1,5})?|app://[a-z0-9._-]+(?::\d{1,5})?)$",
    re.IGNORECASE,
)
_ALLOWED_ORIGIN_RE = _LOOPBACK_ORIGIN_RE
_RFC1918_ORIGIN_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)
_MDNS_LOCAL_HOST_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{0,60}\.local$", re.IGNORECASE)
_LAN_SYNC_EXACT_PATHS = frozenset({
    "/api/health",
    "/api/sync/ping",
    "/api/sync/lan-info",
    "/api/sync/mdns/peers",
    "/api/sync/info",
    "/api/sync/pair",
    "/api/sync/pair-status",
    "/api/sync/pair/qr",
    "/api/sync/pair/exchange",
    "/api/sync/manifest",
    "/api/sync/lan-sync",
    "/api/sync/pull",
    "/api/sync/push",
    "/api/sync/envelope",
})
_LAN_SYNC_PREFIXES = (
    "/api/sync/account/",
    "/api/sync/remote-",
    "/api/sync/aead/",
)
_SENSITIVE_LOCAL_PREFIXES = (
    "/api/harness/code/check",
    "/api/harness/hooks",
    "/api/system/reset-user-data",
    "/api/system/mcp-servers",
    "/api/system/models/discover",
    "/api/sync/db-config",
    "/api/sync/db-sync",
    "/api/sync/export-db",
    "/api/sync/import-db",
    "/api/sync/pre-restore-snapshots",
    "/api/sync/restore-pre-snapshot",
    "/api/sync/rotate-pin",
    "/api/sync/pin-policy",
    "/api/sync/resolve-conflict",
    "/api/sync/conflicts",
    "/api/sync/devices",
)
_PAIRED_OR_LOCAL_PREFIXES = (
    "/api/sync/account/register",
)

app = FastAPI(title="知络 KnowWeave API", version=config.APP_VERSION, lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=_LOOPBACK_ORIGIN_RE.pattern,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _is_loopback_client(request) -> bool:
    from . import sync_crypto
    return sync_crypto.is_loopback_request(request)


def _is_loopback_origin(origin: str) -> bool:
    return bool(origin and _LOOPBACK_ORIGIN_RE.match(origin.strip()))


def _is_same_peer_lan_origin(origin: str, request) -> bool:
    """Allow an RFC1918 LAN origin ONLY when its host matches the exact requesting LAN peer IP."""
    from urllib.parse import urlsplit

    raw = (origin or "").strip()
    if not raw:
        return False
    peer_host = str(getattr(getattr(request, "client", None), "host", "") or "").strip().lower()
    if not peer_host:
        return False
    try:
        sp = urlsplit(raw)
        if sp.scheme not in ("http", "https") or sp.path not in ("", "/") or sp.query or sp.fragment:
            return False
        if sp.username or sp.password:
            return False
        origin_host = (sp.hostname or "").strip().lower()
        if not origin_host or origin_host != peer_host:
            return False
        _ = sp.port
        ip = ipaddress.ip_address(origin_host)
        return isinstance(ip, ipaddress.IPv4Address) and any(ip in net for net in _RFC1918_ORIGIN_NETS)
    except ValueError:
        return False


def _is_lan_sync_path(path: str) -> bool:
    p = (path or "").rstrip("/") or "/"
    return p in _LAN_SYNC_EXACT_PATHS or any(p.startswith(pfx) for pfx in _LAN_SYNC_PREFIXES)


def _is_allowed_host_header(raw_host: str, *, allow_mdns_local: bool = False) -> bool:
    """Validate Host header against loopback/literal LAN IP to prevent DNS rebinding."""
    s = (raw_host or "").strip()
    if not s:
        return True
    if any(ch.isspace() for ch in s) or "/" in s or "@" in s or "\\" in s:
        return False
    host = s
    if s.startswith("["):
        end_idx = s.find("]")
        if end_idx < 0:
            return False
        host = s[1:end_idx]
        rest = s[end_idx + 1:]
        if rest:
            if not rest.startswith(":") or not rest[1:].isdigit():
                return False
            port = int(rest[1:])
            if not (1 <= port <= 65535):
                return False
    elif ":" in s:
        h_part, p_part = s.rsplit(":", 1)
        if not p_part.isdigit():
            return False
        port = int(p_part)
        if not (1 <= port <= 65535):
            return False
        host = h_part
    h = host.strip().lower().rstrip(".")
    if h in ("localhost", "127.0.0.1", "::1", "testserver", "testclient"):
        return True
    if allow_mdns_local and _MDNS_LOCAL_HOST_RE.fullmatch(h):
        return True
    try:
        ip = ipaddress.ip_address(h)
        if isinstance(ip, ipaddress.IPv4Address):
            if ip.is_loopback or ip.is_private:
                return not (ip.is_link_local or ip.is_unspecified or ip.is_multicast)
            if ip in ipaddress.ip_network("100.64.0.0/10"):
                return True
        elif isinstance(ip, ipaddress.IPv6Address) and ip.is_loopback:
            return True
    except ValueError:
        return False
    return False


@app.middleware("http")
async def _guard_sensitive_local_origins(request, call_next):
    headers = getattr(request, "headers", None) or {}
    path = request.url.path
    method = str(getattr(request, "method", "GET") or "GET").upper()
    is_lan_sync = _is_lan_sync_path(path)

    raw_host = (headers.get("host") or "").strip()
    if raw_host and not _is_allowed_host_header(raw_host, allow_mdns_local=is_lan_sync):
        return JSONResponse(status_code=403, content=error_payload("ERR_FORBIDDEN", {"target": "untrusted_host"}))

    is_loopback_client = _is_loopback_client(request)
    origin = (headers.get("origin") or "").strip()
    lan_origin_on_sync = False
    if origin:
        if _is_loopback_origin(origin):
            pass
        elif is_lan_sync and not is_loopback_client and _is_same_peer_lan_origin(origin, request):
            lan_origin_on_sync = True
        else:
            if path.startswith("/api/system/diagnostics"):
                return JSONResponse(status_code=403, content=error_payload("ERR_FORBIDDEN", {"target": "diagnostics_untrusted_origin"}))
            return JSONResponse(status_code=403, content=error_payload("ERR_UNTRUSTED_ORIGIN"))

    is_sensitive_local = any(path.startswith(pfx) for pfx in _SENSITIVE_LOCAL_PREFIXES)
    is_paired_or_local = any(path.startswith(pfx) for pfx in _PAIRED_OR_LOCAL_PREFIXES)

    # Handle CORS OPTIONS preflight AFTER Host & Origin validation, BEFORE credential checks
    # on _PAIRED_OR_LOCAL_PREFIXES (browsers never attach X-Device-Token / Authorization to preflight).
    if method == "OPTIONS" and origin:
        if not is_loopback_client:
            if is_sensitive_local:
                return JSONResponse(status_code=403, content=error_payload("ERR_LOCAL_CLIENT_ONLY"))
            if not is_lan_sync:
                return JSONResponse(status_code=403, content=error_payload("ERR_FORBIDDEN", {"target": path}))
        return JSONResponse(
            status_code=200,
            content={},
            headers={
                "Access-Control-Allow-Origin": origin,
                "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
                "Access-Control-Allow-Headers": headers.get("access-control-request-headers") or "*",
                "Vary": "Origin",
            },
        )

    if not is_loopback_client:
        if is_paired_or_local:
            from .api import sync as _sync_api
            dev_tok = (headers.get("x-device-token") or "").strip()
            auth_hdr = (headers.get("authorization") or "").strip()
            if not _sync_api._paired_device_from_headers(dev_tok, auth_hdr):
                return JSONResponse(status_code=403, content=error_payload("ERR_ACCOUNT_REGISTER_UNAUTHORIZED"))
        elif is_sensitive_local:
            return JSONResponse(status_code=403, content=error_payload("ERR_LOCAL_CLIENT_ONLY"))
        elif not is_lan_sync:
            return JSONResponse(status_code=403, content=error_payload("ERR_FORBIDDEN", {"target": path}))

    resp = await call_next(request)
    if lan_origin_on_sync:
        resp.headers["Access-Control-Allow-Origin"] = origin
        existing_vary = resp.headers.get("Vary") or ""
        if "origin" not in existing_vary.lower():
            resp.headers["Vary"] = f"{existing_vary}, Origin".lstrip(", ")
    return resp


@app.middleware("http")
async def _revalidate_app_assets(request, call_next):
    resp = await call_next(request)
    p = request.url.path
    if p == "/" or p.startswith("/assets/js/") or p.startswith("/assets/css/"):
        resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    elif p.startswith("/assets/vendor/") and resp.status_code == 200:
        # 第三方库（KaTeX 字体、mermaid 5.7 MB、hljs 等）不随业务改动：缓存 7 天，二次启动免去逐个回源校验
        resp.headers["Cache-Control"] = "public, max-age=604800"
    return resp

# 各模块路由（缺失的模块会被跳过，便于并行开发）
ROUTERS = ["system", "notes", "kb", "graph", "learn", "memory", "chat", "harness", "sync", "media", "store"]
loaded: list[str] = []
for name in ROUTERS:
    try:
        mod = importlib.import_module(f".api.{name}", __package__)
        app.include_router(mod.router)
        loaded.append(name)
    except ModuleNotFoundError as e:
        if f"api.{name}" not in str(e):
            raise
        log.warning("路由模块缺失，已跳过: %s", name)


def register_exception_handlers(target_app: FastAPI) -> None:
    """Register structured AppError handler and backward-compatible HTTP/ValueError handlers."""

    @target_app.exception_handler(AppError)
    async def app_error_handler(_req, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.to_payload(),
            headers=exc.headers,
        )

    @target_app.exception_handler(HTTPException)
    async def http_exception_handler(_req, exc: HTTPException):
        if isinstance(exc.detail, dict) and "error_code" in exc.detail:
            payload = error_payload(
                str(exc.detail.get("error_code") or "ERR_UNKNOWN"),
                exc.detail.get("params") if isinstance(exc.detail.get("params"), dict) else None,
                detail=exc.detail.get("detail"),
            )
            return JSONResponse(status_code=exc.status_code, content=payload, headers=exc.headers)
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)

    @target_app.exception_handler(ValueError)
    async def value_error_handler(_req, exc: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})


register_exception_handlers(app)


async def startup() -> None:
    ensure_defaults()
    for name in ("app.harness.seed", "app.vault.store"):
        try:
            mod = importlib.import_module(name)
            init = getattr(mod, "on_startup", None)
            if init:
                r = init()
                if hasattr(r, "__await__"):
                    await r
        except ModuleNotFoundError:
            pass
    try:
        from .store import catalog_store
        catalog_store.repair_empty_asset_image_alts()
    except Exception:  # noqa: BLE001
        pass


@app.get("/api/health")
def health():
    return {"ok": True, "routers": loaded, "version": app.version}


@app.get("/api/vault/asset")
def get_vault_asset(path: str):
    """安全返回笔记库内嵌入的图片/附件资源（供 Obsidian ![[img.png]] 使用），严格防路径穿越。"""
    from .vault import store as _vstore
    fpath = _vstore.resolve_vault_asset(path)
    if not fpath:
        raise AppError("ERR_VAULT_ASSET_NOT_FOUND", status_code=404, params={"path": path})
    headers = {
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "X-Content-Type-Options": "nosniff",
    }
    if fpath.suffix.lower() == ".svg":
        headers["Content-Disposition"] = "attachment"
    return FileResponse(fpath, headers=headers)


_fe = config.frontend_dir()
if _fe.exists():
    app.mount("/assets", StaticFiles(directory=_fe), name="assets")

    @app.get("/")
    def index():
        return FileResponse(_fe / "index.html")

    @app.get("/favicon.ico")
    def favicon():
        fav = _fe / "favicon.ico"
        return FileResponse(fav) if fav.exists() else JSONResponse(status_code=404, content={})
