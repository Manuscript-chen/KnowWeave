"""隔离测试：net_guard.safe_stream、资料商城并发流式与队列接口、应用内更新流式 SHA-256 与镜像回退。"""
from __future__ import annotations

import asyncio
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import socket
import threading
import time
import zipfile

import httpx
import pytest


@pytest.fixture(autouse=True)
def _reset_download_registries():
    from app import updater
    from app.store import catalog_store

    catalog_store._MIRROR_AFFINITY.clear()
    catalog_store._DOWNLOAD_JOBS.clear()
    updater._UPDATE_JOBS.clear()
    yield
    catalog_store._MIRROR_AFFINITY.clear()
    catalog_store._DOWNLOAD_JOBS.clear()
    updater._UPDATE_JOBS.clear()


def _make_valid_zip(payload_size: int = 160 * 1024) -> tuple[bytes, str]:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        zf.writestr("frontend/index.html", "<html>knowweave-update-ok</html>")
        zf.writestr("frontend/blob.bin", b"K" * payload_size)
    raw = buf.getvalue()
    return raw, hashlib.sha256(raw).hexdigest().lower()


def _start_chunked_http_server(routes: dict[str, dict]) -> tuple[ThreadingHTTPServer, int]:
    """启动本地临时多线程 HTTP 服务器，支持慢速分块输出与重定向测试。"""

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            spec = routes.get(self.path)
            if spec is None:
                # 也支持前缀匹配（例如 /mirror/http://...）
                for key, val in routes.items():
                    if key.endswith("*") and self.path.startswith(key[:-1]):
                        spec = val
                        break
            if spec is None:
                self.send_response(404)
                self.end_headers()
                return

            if "on_hit" in spec:
                spec["on_hit"](self.path, dict(self.headers))

            status = int(spec.get("status", 200))
            headers = dict(spec.get("headers") or {})
            body = spec.get("body", b"")
            if isinstance(body, str):
                body = body.encode("utf-8")

            self.send_response(status)
            if "Content-Type" not in headers:
                headers["Content-Type"] = "application/octet-stream"
            if body and "Content-Length" not in headers and not spec.get("omit_length"):
                headers["Content-Length"] = str(len(body))
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()

            chunk_size = int(spec.get("chunk_size") or 0)
            chunk_delay = float(spec.get("chunk_delay") or 0.0)
            if chunk_size > 0 and body:
                try:
                    for pos in range(0, len(body), chunk_size):
                        self.wfile.write(body[pos : pos + chunk_size])
                        self.wfile.flush()
                        if chunk_delay > 0:
                            time.sleep(chunk_delay)
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, OSError):
                    return
            elif body:
                try:
                    self.wfile.write(body)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, OSError):
                    return

        def log_message(self, format, *args):  # noqa: A002
            return

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def _fake_public_getaddrinfo(host, port, *args, **kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))]


# =====================================================================
# 1. net_guard.safe_stream 契约测试
# =====================================================================


def test_net_guard_safe_stream_airgapped_ssrf_cred_strip_and_chunks(monkeypatch):
    from app import net_guard

    # (a) 纯断网模式下拦截外部流式请求，零出网
    monkeypatch.setattr(
        net_guard,
        "get_privacy_flags",
        lambda: {"airgapped": True, "private_vault": True, "allow_lan_webdav": False, "private_folders": ["_private"]},
    )

    async def _airgap_check():
        async with httpx.AsyncClient(follow_redirects=False) as cli:
            with pytest.raises(net_guard.AirgappedBlockedError) as ei:
                async with net_guard.safe_stream(cli, "GET", "https://example.org/file.bin") as _resp:
                    raise AssertionError("Should not yield response when airgapped")
            assert ei.value.error_code == "ERR_AIRGAPPED_OFFLINE"

    asyncio.run(_airgap_check())

    # 恢复联网模式并模拟公网 DNS
    monkeypatch.setattr(
        net_guard,
        "get_privacy_flags",
        lambda: {"airgapped": False, "private_vault": True, "allow_lan_webdav": False, "private_folders": ["_private"]},
    )
    monkeypatch.setattr(socket, "getaddrinfo", _fake_public_getaddrinfo)

    # (b) 拒绝重定向至私网/回环地址（0 次内部命中）
    seen_reqs: list[tuple[str, dict[str, str]]] = []

    class _RedirectTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            seen_reqs.append((str(request.url), {k.lower(): v for k, v in request.headers.items()}))
            if request.url.host in ("127.0.0.1", "192.168.1.1"):
                raise AssertionError(f"Internal host hit: {request.url}")
            if request.url.host == "origin-a.example":
                if request.url.path == "/to-private":
                    return httpx.Response(302, headers={"Location": "http://192.168.1.1/secret"}, request=request)
                if request.url.path == "/to-cross":
                    return httpx.Response(302, headers={"Location": "https://origin-b.example/payload"}, request=request)
            if request.url.host == "origin-b.example":
                return httpx.Response(200, content=b"hello-stream-ok", request=request)
            return httpx.Response(404, request=request)

    async def _redirect_checks():
        async with httpx.AsyncClient(transport=_RedirectTransport(), follow_redirects=False) as cli:
            with pytest.raises(net_guard.UnsafeOutboundUrlError) as ei:
                async with net_guard.safe_stream(cli, "GET", "https://origin-a.example/to-private"):
                    raise AssertionError("Should reject private redirect")
            assert ei.value.error_code == "ERR_SSRF_BLOCKED_IP"
            assert [u for u, _ in seen_reqs] == ["https://origin-a.example/to-private"]

            # (c) 跨源重定向自动剥离 Authorization / Cookie / X-API-Key
            seen_reqs.clear()
            chunks: list[bytes] = []
            async with net_guard.safe_stream(
                cli,
                "GET",
                "https://origin-a.example/to-cross",
                headers={
                    "Authorization": "Bearer secret-token",
                    "Cookie": "sid=abc",
                    "X-API-Key": "k-123",
                    "X-Custom-Safe": "keep-me",
                },
            ) as resp:
                assert resp.status_code == 200
                async for ch in resp.aiter_bytes(chunk_size=5):
                    chunks.append(ch)
            assert b"".join(chunks) == b"hello-stream-ok"
            assert len(seen_reqs) == 2
            second_headers = seen_reqs[1][1]
            assert "authorization" not in second_headers
            assert "cookie" not in second_headers
            assert "x-api-key" not in second_headers
            assert second_headers.get("x-custom-safe") == "keep-me"

    asyncio.run(_redirect_checks())

    # (d) 真实本地临时 HTTP 服务器多块流式透传（allow_loopback=True）
    payload = b"0123456789ABCDEF" * 4096  # 64 KB
    srv, port = _start_chunked_http_server({
        "/stream.bin": {"status": 200, "body": payload, "chunk_size": 8192},
    })
    try:
        async def _local_stream_check():
            received = bytearray()
            chunk_cnt = 0
            async with httpx.AsyncClient(follow_redirects=False) as cli:
                async with net_guard.safe_stream(
                    cli, "GET", f"http://127.0.0.1:{port}/stream.bin", allow_loopback=True
                ) as resp:
                    assert resp.status_code == 200
                    async for ch in resp.aiter_bytes(chunk_size=8192):
                        received.extend(ch)
                        chunk_cnt += 1
            assert bytes(received) == payload
            assert chunk_cnt >= 2

        asyncio.run(_local_stream_check())
    finally:
        srv.shutdown()
        srv.server_close()


# =====================================================================
# 2. 资料商城 CDN 优先排序、并发流式拉取与异步队列状态机
# =====================================================================


def test_store_mirror_ordering_affinity_and_concurrent_streaming(monkeypatch):
    from app.rag import kb
    from app.store import catalog_store

    raw_url = "https://raw.githubusercontent.com/org/repo/main/docs/ch1.md"

    # (a) 原 _candidate_remote_urls 2 元契约严格保持不变
    legacy = catalog_store._candidate_remote_urls(raw_url)
    assert len(legacy) == 2
    assert legacy[0] == raw_url
    assert "cdn.jsdelivr.net/gh/" in legacy[1]

    # (b) 新版 _ordered_mirror_candidates 默置 jsDelivr CDN -> Fastly jsDelivr -> GitHub Raw
    ordered0 = catalog_store._ordered_mirror_candidates(raw_url)
    assert [lbl for lbl, _ in ordered0] == ["jsDelivr CDN", "Fastly jsDelivr", "GitHub Raw"]
    assert "https://cdn.jsdelivr.net/gh/org/repo@main/docs/ch1.md" == ordered0[0][1]
    assert "https://fastly.jsdelivr.net/gh/org/repo@main/docs/ch1.md" == ordered0[1][1]

    # 模拟 jsDelivr CDN 失败降权冷却 + Fastly jsDelivr 成功测速，后续直接将 Fastly 排到第 1 位
    catalog_store._record_mirror_result("jsDelivr CDN", ok=False)
    catalog_store._record_mirror_result("Fastly jsDelivr", ok=True, latency_ms=28.0)
    ordered1 = catalog_store._ordered_mirror_candidates(raw_url)
    assert [lbl for lbl, _ in ordered1] == ["Fastly jsDelivr", "GitHub Raw", "jsDelivr CDN"]

    # (c) 并发流式拉取 8 篇远程讲义：验证 Semaphore(5) 并发度 + 镜像故障切换 + 归并顺序稳定
    catalog_store._MIRROR_AFFINITY.clear()
    monkeypatch.setattr(socket, "getaddrinfo", _fake_public_getaddrinfo)

    active_now = 0
    peak_concurrency = 0
    hit_hosts: list[str] = []
    orig_async_client = httpx.AsyncClient

    class _ConcurrentMirrorTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            nonlocal active_now, peak_concurrency
            host = request.url.host or ""
            hit_hosts.append(host)
            # 模拟 cdn.jsdelivr.net 不可达，触发快速切 Fastly jsDelivr
            if host == "cdn.jsdelivr.net":
                return httpx.Response(503, request=request)
            active_now += 1
            peak_concurrency = max(peak_concurrency, active_now)
            try:
                await asyncio.sleep(0.05)
                stem = Path(request.url.path).stem
                content = f"# 讲义 {stem}\n\n" + ("核心推导内容。" * 200)
                return httpx.Response(
                    200,
                    content=content.encode("utf-8"),
                    headers={"Content-Length": str(len(content.encode("utf-8")))},
                    request=request,
                )
            finally:
                active_now -= 1

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_async_client(*a, **{**kw, "transport": _ConcurrentMirrorTransport()}),
    )

    fake_pack = {
        "id": "test-remote-concurrent-notes",
        "title": "测试并发流式讲义包",
        "description": "并发拉取与镜像记忆测试",
        "kind": "notes",
        "delivery": "remote-fetch",
        "license": "CC BY-SA 4.0",
        "attribution": "Test Authors",
        "source_url": "https://github.com/org/repo",
        "subjects": ["计算机"],
        "remote_files": [
            {
                "title": f"章节 {i:02d}",
                "url": f"https://raw.githubusercontent.com/org/repo/main/docs/ch{i:02d}.md",
                "fmt": "markdown",
            }
            for i in range(1, 9)
        ],
    }
    monkeypatch.setattr(catalog_store, "_find_entry_sync", lambda pid: fake_pack if pid == fake_pack["id"] else None)

    res = asyncio.run(catalog_store.install_pack(fake_pack["id"]))
    assert res["ok"] is True
    assert res["imported"] == 8
    assert 2 <= peak_concurrency <= 5, f"expected bounded concurrency in [2..5], got {peak_concurrency}"
    assert "fastly.jsdelivr.net" in hit_hosts
    # 确认归并入库顺序与 remote_files 原序一致
    docs = kb.list_documents(res["target_id"])
    assert len(docs) == 8
    assert {d["title"] for d in docs} == {f"章节 {i:02d}" for i in range(1, 9)}


def test_store_download_queue_start_poll_clear_and_cancel_rollback(client, monkeypatch):
    from app.rag import kb
    from app.store import catalog_store

    # (a) 内置种子包异步启动 -> 轮询完成 -> 清空已完成队列
    r_start = client.post("/api/store/packs/notes-wikibooks-en/install/start")
    assert r_start.status_code == 200, r_start.text
    start_data = r_start.json()
    assert start_data["ok"] is True
    job = start_data["job"]
    job_id = job["job_id"]
    for key in (
        "job_id", "pack_id", "title", "kind", "delivery", "status", "phase",
        "pct", "bytes_done", "bytes_total", "speed_bps", "eta_sec",
        "files_done", "files_total", "current_file", "mirror_label",
        "created_at", "updated_at", "error_code", "error_message", "result",
    ):
        assert key in job, f"missing DTO field {key}"

    final_job = None
    for _ in range(80):
        dl_res = client.get("/api/store/downloads")
        assert dl_res.status_code == 200
        dl_data = dl_res.json()
        assert dl_data["ok"] is True
        matched = next((j for j in dl_data["jobs"] if j["job_id"] == job_id), None)
        assert matched is not None
        if matched["status"] == "done":
            final_job = matched
            break
        time.sleep(0.05)

    assert final_job is not None, "builtin seed install job did not finish in time"
    assert final_job["pct"] == 100
    assert final_job["mirror_label"] == "本地内置"
    assert final_job["result"]["ok"] is True
    assert final_job["result"]["imported"] == 5

    # 取消不存在的任务返回 404 ERR_STORE_DOWNLOAD_NOT_FOUND
    r_missing = client.post("/api/store/downloads/dl_not_exist/cancel")
    assert r_missing.status_code == 404
    assert r_missing.json()["error_code"] == "ERR_STORE_DOWNLOAD_NOT_FOUND"

    # 清空已完成任务
    r_clr = client.post("/api/store/downloads/clear")
    assert r_clr.status_code == 200
    assert r_clr.json()["cleared"] >= 1
    assert client.get("/api/store/downloads").json()["jobs"] == []

    # (b) 远程慢速流式下载：去重复用 + 中途取消不落脏记录且不残留空容器
    monkeypatch.setattr(socket, "getaddrinfo", _fake_public_getaddrinfo)
    orig_async_client = httpx.AsyncClient
    chunk_started = threading.Event()

    class _SlowByteStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            chunk_started.set()
            for idx in range(40):
                yield (f"chunk-{idx:02d}-" + ("X" * 16384)).encode("utf-8")
                await asyncio.sleep(0.08)

        async def aclose(self):
            return

    class _SlowRemoteTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Length": str(40 * 16393)},
                stream=_SlowByteStream(),
                request=request,
            )

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_async_client(*a, **{**kw, "transport": _SlowRemoteTransport()}),
    )

    slow_pack = {
        "id": "test-slow-cancel-pack",
        "title": "慢速取消回滚测试包",
        "description": "取消时不得写入已安装记录",
        "kind": "notes",
        "delivery": "remote-fetch",
        "license": "MIT",
        "attribution": "Test",
        "source_url": "https://github.com/org/slow",
        "subjects": ["数学"],
        "remote_files": [
            {"title": "大讲义A", "url": "https://raw.githubusercontent.com/org/slow/main/a.md", "fmt": "markdown"},
        ],
    }
    monkeypatch.setattr(catalog_store, "_find_entry_sync", lambda pid: slow_pack if pid == slow_pack["id"] else None)

    r1 = client.post(f"/api/store/packs/{slow_pack['id']}/install/start")
    assert r1.status_code == 200
    slow_job_id = r1.json()["job"]["job_id"]

    assert chunk_started.wait(timeout=3.0), "slow download stream never started"
    # 同 pack_id 再次 start 应自动复用活跃任务
    r2 = client.post(f"/api/store/packs/{slow_pack['id']}/install/start")
    assert r2.status_code == 200
    assert r2.json()["job"]["job_id"] == slow_job_id

    # 取消任务
    r_cancel = client.post(f"/api/store/downloads/{slow_job_id}/cancel")
    assert r_cancel.status_code == 200
    c_job = r_cancel.json()["job"]
    assert c_job["status"] == "cancelled"
    assert c_job["error_code"] == "ERR_STORE_DOWNLOAD_CANCELLED"

    # 等待后台清理收尾，验证未写入已安装记录且未残留同名空 KB
    time.sleep(0.15)
    assert slow_pack["id"] not in catalog_store._get_installed_map()
    assert not any(x["name"] == slow_pack["title"] for x in kb.list_kbs())


# =====================================================================
# 3. 应用内更新：流式 .tmp + 增量 SHA-256 + 镜像回退 + 异步取消删 .tmp
# =====================================================================


def test_updater_streaming_sha256_and_mirror_fallback(tmp_path, monkeypatch):
    from app import config, updater
    from app.errors import AppError

    good_bytes, good_sha = _make_valid_zip(140 * 1024)
    corrupt_bytes = b"not-the-expected-zip-bytes" * 100
    hits: list[str] = []

    srv, port = _start_chunked_http_server({
        "/mirror-bad/*": {
            "status": 200,
            "body": corrupt_bytes,
            "chunk_size": 1024,
            "on_hit": lambda p, _h: hits.append(f"mirror-bad:{p}"),
        },
        "/mirror-503/*": {
            "status": 503,
            "body": b"unavailable",
            "on_hit": lambda p, _h: hits.append(f"mirror-503:{p}"),
        },
        "/official.zip": {
            "status": 200,
            "body": good_bytes,
            "chunk_size": 32768,
            "on_hit": lambda p, _h: hits.append(f"official:{p}"),
        },
    })
    try:
        fake_root = tmp_path / "install_root"
        fake_root.mkdir()
        monkeypatch.setenv(
            "KW_UPDATE_MIRROR_PREFIXES",
            f"http://127.0.0.1:{port}/mirror-503/,http://127.0.0.1:{port}/mirror-bad/",
        )
        # 镜像 1 返回 503、镜像 2 返回被篡改字节（SHA-256 不匹配），自动删 .tmp 回退官方源并校验通过
        staged = asyncio.run(
            updater.stage_update_package(
                download_url=f"http://127.0.0.1:{port}/official.zip",
                expected_sha256=good_sha,
                version="0.6.0",
                app_root=fake_root,
                size_bytes=len(good_bytes),
            )
        )
        assert staged["ok"] is True
        assert staged["sha256"] == good_sha
        assert staged["bytes"] == len(good_bytes)
        assert Path(staged["staged_zip"]).is_file()
        assert Path(staged["apply_script"]).is_file()
        assert not (config.data_dir() / "updates" / ".knowweave-0.6.0.tmp").exists()
        assert len(hits) == 3
        assert hits[0].startswith("mirror-503:")
        assert hits[1].startswith("mirror-bad:")
        assert hits[2] == "official:/official.zip"

        # 所有源 SHA-256 均不匹配时严格拒绝并清理 .tmp
        monkeypatch.delenv("KW_UPDATE_MIRROR_PREFIXES", raising=False)
        with pytest.raises(AppError) as bad_ei:
            asyncio.run(
                updater.stage_update_package(
                    download_url=f"http://127.0.0.1:{port}/official.zip",
                    expected_sha256="a" * 64,
                    version="0.6.1",
                    app_root=fake_root,
                )
            )
        assert bad_ei.value.error_code == "ERR_UPDATE_CHECKSUM_MISMATCH"
        assert not (config.data_dir() / "updates" / ".knowweave-0.6.1.tmp").exists()
    finally:
        srv.shutdown()
        srv.server_close()


def test_updater_async_stage_api_progress_dedupe_and_cancel_deletes_tmp(client, tmp_path, monkeypatch):
    from app import config, updater

    good_bytes, good_sha = _make_valid_zip(192 * 1024)
    fake_root = tmp_path / "app_root"
    fake_root.mkdir()
    monkeypatch.setattr(updater, "resolve_app_root", lambda: fake_root)
    monkeypatch.delenv("KW_UPDATE_MIRROR_PREFIXES", raising=False)

    slow_started = threading.Event()
    srv, port = _start_chunked_http_server({
        "/fast.zip": {
            "status": 200,
            "body": good_bytes,
            "chunk_size": 32768,
            "chunk_delay": 0.01,
        },
        "/slow.zip": {
            "status": 200,
            "body": good_bytes,
            "chunk_size": 8192,
            "chunk_delay": 0.08,
            "on_hit": lambda _p, _h: slow_started.set(),
        },
    })
    try:
        # (a) 异步启动 + 轮询完成 + 完整 DTO 契约
        r_start = client.post(
            "/api/system/update/stage/start",
            json={
                "download_url": f"http://127.0.0.1:{port}/fast.zip",
                "sha256": good_sha,
                "version": "0.7.0",
                "size_bytes": len(good_bytes),
            },
        )
        assert r_start.status_code == 200, r_start.text
        job = r_start.json()["job"]
        job_id = job["job_id"]
        for key in (
            "job_id", "version", "status", "phase", "pct",
            "bytes_done", "bytes_total", "speed_bps", "eta_sec",
            "mirror_label", "created_at", "updated_at",
            "error_code", "error_message", "result",
        ):
            assert key in job, f"missing update DTO field {key}"

        done_job = None
        for _ in range(100):
            r_poll = client.get(f"/api/system/update/stage/{job_id}")
            assert r_poll.status_code == 200
            cur = r_poll.json()["job"]
            if cur["status"] == "done":
                done_job = cur
                break
            time.sleep(0.04)

        assert done_job is not None, "update stage job did not complete in time"
        assert done_job["pct"] == 100
        assert done_job["bytes_done"] == len(good_bytes)
        assert done_job["result"]["sha256"] == good_sha
        assert Path(done_job["result"]["staged_zip"]).is_file()

        # 不存在的 job_id 返回 404 ERR_UPDATE_JOB_NOT_FOUND
        r_nf = client.get("/api/system/update/stage/upd_missing")
        assert r_nf.status_code == 404
        assert r_nf.json()["error_code"] == "ERR_UPDATE_JOB_NOT_FOUND"

        # (b) 慢速更新包：活跃去重 + 取消后立刻中止并删除 .tmp
        r_slow1 = client.post(
            "/api/system/update/stage/start",
            json={
                "download_url": f"http://127.0.0.1:{port}/slow.zip",
                "sha256": good_sha,
                "version": "0.7.1",
                "size_bytes": len(good_bytes),
            },
        )
        assert r_slow1.status_code == 200
        slow_id = r_slow1.json()["job"]["job_id"]

        assert slow_started.wait(timeout=3.0), "slow update stream never started"
        # 等至少写入一部分数据创建 .tmp
        time.sleep(0.15)

        # 相同 version + sha256 再次启动自动复用同一个活跃 job_id
        r_slow2 = client.post(
            "/api/system/update/stage/start",
            json={
                "download_url": f"http://127.0.0.1:{port}/slow.zip",
                "sha256": good_sha,
                "version": "0.7.1",
                "size_bytes": len(good_bytes),
            },
        )
        assert r_slow2.status_code == 200
        assert r_slow2.json()["job"]["job_id"] == slow_id

        r_cancel = client.post(f"/api/system/update/stage/{slow_id}/cancel")
        assert r_cancel.status_code == 200
        cj = r_cancel.json()["job"]
        assert cj["status"] == "cancelled"
        assert cj["error_code"] == "ERR_UPDATE_CANCELLED"

        # 等待后台协程退出句柄释放，确认 .tmp 与 .zip 均不存在
        tmp_path_f = config.data_dir() / "updates" / ".knowweave-0.7.1.tmp"
        zip_path_f = config.data_dir() / "updates" / "knowweave-0.7.1.zip"
        for _ in range(30):
            if not tmp_path_f.exists():
                break
            time.sleep(0.05)
        assert not tmp_path_f.exists(), "cancelled update left stray .tmp file"
        assert not zip_path_f.exists(), "cancelled update should not produce final .zip"
    finally:
        srv.shutdown()
        srv.server_close()


def test_updater_check_env_manifest_url_loopback_testing_gate(client, monkeypatch):
    """KW_TESTING=1 + KW_UPDATE_MANIFEST_URL 允许回环测试源；生产态 KW_TESTING=0 严格拦截回环地址。"""
    manifest_bytes = json.dumps(
        {
            "version": "9.8.0",
            "pub_date": "2026-12-22T00:00:00Z",
            "notes": "Loopback manifest check test",
            "platforms": {
                "windows-x86_64": {
                    "url": "https://github.com/Manuscript-chen/KnowWeave/releases/download/v9.8.0/KnowWeave.zip",
                    "sha256": "b" * 64,
                    "size": 4096,
                }
            },
        }
    ).encode("utf-8")
    hits: list[str] = []
    srv, port = _start_chunked_http_server({
        "/latest.json": {
            "status": 200,
            "body": manifest_bytes,
            "headers": {"Content-Type": "application/json"},
            "on_hit": lambda p, _h: hits.append(p),
        },
    })
    try:
        monkeypatch.setenv("KW_UPDATE_MANIFEST_URL", f"http://127.0.0.1:{port}/latest.json")
        monkeypatch.setenv("KW_UPDATER_PUBLIC_KEY", "")

        # 1) KW_TESTING=1：允许经 KW_UPDATE_MANIFEST_URL 读取本地测试清单
        monkeypatch.setenv("KW_TESTING", "1")
        r_ok = client.get("/api/system/update/check?force=1")
        assert r_ok.status_code == 200, r_ok.text
        data = r_ok.json()
        assert data["ok"] is True
        assert data["status"] == "available"
        assert data["latest_version"] == "9.8.0"
        assert len(hits) == 1

        # 2) KW_TESTING=0：生产态严格拒绝回环地址，零请求发出
        hits.clear()
        monkeypatch.setenv("KW_TESTING", "0")
        r_blk = client.get("/api/system/update/check?force=1")
        assert r_blk.status_code == 400, r_blk.text
        assert r_blk.json()["error_code"] == "ERR_SSRF_BLOCKED_IP"
        assert hits == []
    finally:
        srv.shutdown()
        srv.server_close()


def test_updater_check_returns_windows_and_android_apk_fields(monkeypatch):
    """latest.json 同时含 windows-x86_64 与 android-apk 时，保持 Windows 主字段不变并透传 Android APK 字段。"""
    from app import updater

    win_url = "https://github.com/Manuscript-chen/KnowWeave/releases/download/v9.9.1/KnowWeave-9.9.1-windows-x86_64-portable.zip"
    apk_url = "https://github.com/Manuscript-chen/KnowWeave/releases/download/v9.9.1/KnowWeave-9.9.1-android-release.apk"
    both_bytes = json.dumps(
        {
            "version": "9.9.1",
            "pub_date": "2026-12-22T12:00:00Z",
            "notes": "Windows + Android release",
            "platforms": {
                "windows-x86_64": {"url": win_url, "sha256": "A" * 64, "size": 24_000_000},
                "android-apk": {"url": apk_url, "sha256": "C" * 64, "size": 12_345_678},
            },
        }
    ).encode("utf-8")
    win_only_bytes = json.dumps(
        {
            "version": "9.9.2",
            "pub_date": "2026-12-22T12:05:00Z",
            "notes": "Windows only release",
            "platforms": {
                "windows-x86_64": {"url": win_url, "sha256": "D" * 64, "size": 20_000_000},
            },
        }
    ).encode("utf-8")

    srv, port = _start_chunked_http_server({
        "/both/latest.json": {"status": 200, "body": both_bytes, "headers": {"Content-Type": "application/json"}},
        "/win-only/latest.json": {"status": 200, "body": win_only_bytes, "headers": {"Content-Type": "application/json"}},
    })
    try:
        res_both = asyncio.run(
            updater.check_for_update(
                channel="stable",
                force=True,
                manifest_url_override=f"http://127.0.0.1:{port}/both/latest.json",
                pubkey_override="",
            )
        )
        assert res_both["status"] == "available"
        assert res_both["platform_key"] == "windows-x86_64"
        assert res_both["download_url"] == win_url
        assert res_both["sha256"] == "a" * 64
        assert res_both["size_bytes"] == 24_000_000
        assert res_both["android_download_url"] == apk_url
        assert res_both["android_sha256"] == "c" * 64
        assert res_both["android_size_bytes"] == 12_345_678

        res_win = asyncio.run(
            updater.check_for_update(
                channel="stable",
                force=True,
                manifest_url_override=f"http://127.0.0.1:{port}/win-only/latest.json",
                pubkey_override="",
            )
        )
        assert res_win["download_url"] == win_url
        assert res_win["android_download_url"] == ""
        assert res_win["android_sha256"] == ""
        assert res_win["android_size_bytes"] == 0
    finally:
        srv.shutdown()
        srv.server_close()
