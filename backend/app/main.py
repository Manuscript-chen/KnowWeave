"""知络 KnowWeave 后端入口（FastAPI）。

运行：  backend/.venv/Scripts/python -m uvicorn app.main:app --app-dir backend --port 8765
"""
from __future__ import annotations

import importlib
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


_ALLOWED_ORIGIN_RE = re.compile(
    r"^(?:https?://(?:127\.0\.0\.1|localhost|\[::1\]|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3})(?::\d{1,5})?|(?:capacitor|ionic|tauri)://localhost|app://localhost)$",
    re.IGNORECASE,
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
    "/api/sync/devices",
)
_PAIRED_OR_LOCAL_PREFIXES = (
    "/api/sync/account/register",
)

app = FastAPI(title="知络 KnowWeave API", version=config.APP_VERSION, lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=_ALLOWED_ORIGIN_RE.pattern,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _is_loopback_client(request) -> bool:
    from . import sync_crypto
    return sync_crypto.is_loopback_request(request)


@app.middleware("http")
async def _guard_sensitive_local_origins(request, call_next):
    origin = (request.headers.get("origin") or "").strip()
    path = request.url.path
    is_sensitive_local = any(path.startswith(pfx) for pfx in _SENSITIVE_LOCAL_PREFIXES)
    is_paired_or_local = any(path.startswith(pfx) for pfx in _PAIRED_OR_LOCAL_PREFIXES)
    if origin and (is_sensitive_local or is_paired_or_local):
        if not _ALLOWED_ORIGIN_RE.match(origin):
            return JSONResponse(status_code=403, content=error_payload("ERR_UNTRUSTED_ORIGIN"))
    if is_sensitive_local:
        if not _is_loopback_client(request):
            return JSONResponse(status_code=403, content=error_payload("ERR_LOCAL_CLIENT_ONLY"))
    elif is_paired_or_local and not _is_loopback_client(request):
        from .api import sync as _sync_api
        dev_tok = (request.headers.get("x-device-token") or "").strip()
        auth_hdr = (request.headers.get("authorization") or "").strip()
        if not _sync_api._paired_device_from_headers(dev_tok, auth_hdr):
            return JSONResponse(status_code=403, content=error_payload("ERR_ACCOUNT_REGISTER_UNAUTHORIZED"))
    return await call_next(request)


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
    return FileResponse(fpath)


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
