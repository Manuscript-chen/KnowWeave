"""标准 MCP (Model Context Protocol) 轻量客户端。

支持两种主流传输方式（零重型外部依赖，仅用 httpx + asyncio subprocess）：
1. `http`：Streamable HTTP / JSON-RPC 2.0 POST（兼容 application/json 与 text/event-stream）
2. `stdio`：本地子进程 JSON-RPC 2.0（stdin/stdout 行协议，严格超时与进程回收）

已探测且启用的外部 MCP 工具会以 `mcp:<server_id>:<tool_name>` 暴露到知络的
`discover_extra_tools` 延迟发现池中，不膨胀常驻核心工具前缀，完整保留 Prompt Cache。
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from .. import db

_MCP_PROTOCOL_VERSION = "2024-11-05"
_SERVER_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{2,40}$")
_SENSITIVE_HDR_RE = re.compile(r"(auth|token|key|secret|cookie|password)", re.IGNORECASE)


def _load_raw_servers() -> list[dict[str, Any]]:
    rows = db.get_setting("mcp_servers", [])
    return [dict(r) for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _save_raw_servers(rows: list[dict[str, Any]]) -> None:
    db.set_setting("mcp_servers", rows)


def _redact_server(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    hdrs = row.get("headers") or {}
    redacted_hdrs = {}
    for k, v in hdrs.items():
        redacted_hdrs[k] = "***" if _SENSITIVE_HDR_RE.search(str(k)) and v else v
    out["headers"] = redacted_hdrs
    out["tools_count"] = len(row.get("tools") or [])
    return out


def list_servers(*, redact: bool = True) -> list[dict[str, Any]]:
    rows = _load_raw_servers()
    return [_redact_server(r) for r in rows] if redact else rows


def get_server(server_id: str) -> dict[str, Any] | None:
    for r in _load_raw_servers():
        if r.get("id") == server_id:
            return r
    return None


def save_server(data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    raw_id = str(data.get("id") or "").strip()
    if not raw_id:
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.lower()).strip("_")[:24]
        raw_id = slug if len(slug) >= 2 else f"mcp_{db.new_id()[:6]}"
    from ..errors import DomainValueError
    if not _SERVER_ID_RE.match(raw_id):
        raise DomainValueError("ERR_MCP_SERVER_ID_INVALID")
    transport = str(data.get("transport") or "http").strip().lower()
    if transport not in ("http", "stdio"):
        raise DomainValueError("ERR_MCP_TRANSPORT_INVALID", params={"transport": transport})

    url = str(data.get("url") or "").strip()
    command = str(data.get("command") or "").strip()
    args_raw = data.get("args")
    if isinstance(args_raw, str):
        args_list = [x for x in args_raw.split() if x]
    elif isinstance(args_raw, list):
        args_list = [str(x) for x in args_raw if str(x).strip()]
    else:
        args_list = []

    if transport == "http":
        p = urlparse(url)
        if p.scheme not in ("http", "https") or not p.netloc:
            raise DomainValueError("ERR_MCP_HTTP_URL_INVALID")
    else:
        if not command:
            raise DomainValueError("ERR_MCP_STDIO_CMD_REQUIRED")

    rows = _load_raw_servers()
    existing = next((r for r in rows if r.get("id") == raw_id), None)

    # 保留之前已存的脱敏敏感头，避免前端回传 "***" 覆盖掉原密钥；
    # 安全约束：一旦服务器传输方式或 (scheme, host, port) 源发生变更，立即清空旧继承凭据以防跨源窃密
    from .. import net_guard as _ng

    origin_changed = False
    if existing:
        old_transport = str(existing.get("transport") or "http").strip().lower()
        if old_transport != transport:
            origin_changed = True
        elif transport == "http":
            if _ng.url_origin(str(existing.get("url") or "")) != _ng.url_origin(url):
                origin_changed = True
    prev_hdrs = {} if origin_changed else dict((existing or {}).get("headers") or {})
    inc_hdrs = data.get("headers") if isinstance(data.get("headers"), dict) else {}
    merged_hdrs: dict[str, str] = {}
    for k, v in inc_hdrs.items():
        ks = str(k).strip()
        if not ks:
            continue
        vs = str(v or "").strip()
        if vs == "***" and ks in prev_hdrs:
            merged_hdrs[ks] = prev_hdrs[ks]
        elif vs and vs != "***":
            merged_hdrs[ks] = vs
    if not inc_hdrs and prev_hdrs and "headers" not in data:
        merged_hdrs = prev_hdrs

    entry: dict[str, Any] = {
        "id": raw_id,
        "name": name or raw_id,
        "transport": transport,
        "url": url,
        "command": command,
        "args": args_list,
        "headers": merged_hdrs,
        "enabled": bool(data.get("enabled", True)),
        "tools": list((existing or {}).get("tools") or []),
        "last_probed": (existing or {}).get("last_probed") or "",
        "last_error": (existing or {}).get("last_error") or "",
        "updated": db.now(),
    }
    rows = [r for r in rows if r.get("id") != raw_id]
    rows.append(entry)
    _save_raw_servers(rows)
    return _redact_server(entry)


def delete_server(server_id: str) -> bool:
    rows = _load_raw_servers()
    next_rows = [r for r in rows if r.get("id") != server_id]
    if len(next_rows) == len(rows):
        return False
    _save_raw_servers(next_rows)
    return True


def list_cached_mcp_tools() -> list[dict[str, Any]]:
    """返回全部已启用 MCP 服务器的缓存工具清单（供 tools.py 与延迟发现池直接读取）。"""
    out: list[dict[str, Any]] = []
    for srv in _load_raw_servers():
        if not srv.get("enabled", True):
            continue
        sid = srv.get("id") or ""
        sname = srv.get("name") or sid
        for t in (srv.get("tools") or []):
            tname = str(t.get("name") or "").strip()
            if not tname:
                continue
            full_name = f"mcp:{sid}:{tname}"
            desc = str(t.get("description") or "").strip()
            schema = t.get("inputSchema") or t.get("parameters") or {"type": "object", "properties": {}}
            out.append({
                "name": full_name,
                "raw_name": tname,
                "server_id": sid,
                "server_name": sname,
                "description": f"[MCP·{sname}] {desc}" if desc else f"[MCP·{sname}] 外部工具 {tname}",
                "parameters": schema,
            })
    return out


# ---------------------------------------------------------------------------
# JSON-RPC 2.0 传输实现（HTTP + Stdio）
# ---------------------------------------------------------------------------
def _parse_jsonrpc_http_body(content_type: str, text: str) -> dict[str, Any]:
    ct = (content_type or "").lower()
    if "text/event-stream" in ct:
        # 解析 Streamable HTTP 返回的 SSE 帧，取最后一个带 result/error 的 JSON-RPC 消息
        last_obj: dict[str, Any] = {}
        for line in text.splitlines():
            if line.startswith("data:"):
                raw = line[5:].strip()
                if not raw or raw == "[DONE]":
                    continue
                try:
                    obj = json.loads(raw)
                    if isinstance(obj, dict) and ("result" in obj or "error" in obj):
                        last_obj = obj
                except ValueError:
                    continue
        if last_obj:
            return last_obj
        from ..errors import DomainRuntimeError
        raise DomainRuntimeError("ERR_MCP_SSE_INVALID")
    obj = json.loads(text)
    if not isinstance(obj, dict):
        from ..errors import DomainRuntimeError
        raise DomainRuntimeError("ERR_MCP_HTTP_INVALID")
    return obj


async def _rpc_http(
    srv: dict[str, Any],
    method: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = 12.0,
) -> dict[str, Any]:
    from .. import config, net_guard

    url = str(srv.get("url") or "").strip()
    if not url:
        from ..errors import DomainRuntimeError
        raise DomainRuntimeError("ERR_MCP_HTTP_URL_MISSING")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        **{str(k): str(v) for k, v in (srv.get("headers") or {}).items()},
    }
    allow_lan = config.is_lan_allowed("mcp")
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        # Step 1: initialize handshake
        init_payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": _MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "KnowWeave", "version": "1.0"},
            },
        }
        r_init = await net_guard.safe_request(
            client, "POST", url, allow_lan=allow_lan, headers=headers, json=init_payload
        )
        if r_init.status_code < 400:
            sess_id = r_init.headers.get("mcp-session-id") or r_init.headers.get("Mcp-Session-Id")
            if sess_id:
                headers["Mcp-Session-Id"] = sess_id
            # 发送 notifications/initialized（忽略部分轻量服务端不支持通知的返回）
            try:
                await net_guard.safe_request(
                    client,
                    "POST",
                    url,
                    allow_lan=allow_lan,
                    headers=headers,
                    json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                )
            except (net_guard.UnsafeOutboundUrlError, net_guard.AirgappedBlockedError):
                raise
            except Exception:  # noqa: BLE001
                pass

        # Step 2: 实际请求
        req_payload: dict[str, Any] = {"jsonrpc": "2.0", "id": 2, "method": method}
        if params is not None:
            req_payload["params"] = params
        r = await net_guard.safe_request(
            client, "POST", url, allow_lan=allow_lan, headers=headers, json=req_payload
        )
        r.raise_for_status()
        msg = _parse_jsonrpc_http_body(r.headers.get("content-type", ""), r.text)
        if msg.get("error"):
            err = msg["error"]
            raise RuntimeError(err.get("message") if isinstance(err, dict) else str(err))
        return msg.get("result") if isinstance(msg.get("result"), dict) else {"value": msg.get("result")}


async def _read_stdio_response(proc: asyncio.subprocess.Process, target_id: int, timeout: float) -> dict[str, Any]:
    assert proc.stdout is not None
    deadline = time.monotonic() + timeout
    while True:
        rem = deadline - time.monotonic()
        if rem <= 0:
            raise asyncio.TimeoutError("ERR_MCP_STDIO_TIMEOUT")
        raw_line = await asyncio.wait_for(proc.stdout.readline(), timeout=rem)
        if not raw_line:
            stderr_txt = ""
            if proc.stderr:
                try:
                    stderr_txt = (await asyncio.wait_for(proc.stderr.read(600), timeout=0.5)).decode("utf-8", errors="ignore").strip()
                except Exception:  # noqa: BLE001
                    pass
            from ..errors import DomainRuntimeError
            raise DomainRuntimeError("ERR_MCP_STDIO_EXITED", params={"reason": stderr_txt or "eof"})
        line = raw_line.decode("utf-8", errors="ignore").strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("id") == target_id:
            if obj.get("error"):
                err = obj["error"]
                raise RuntimeError(err.get("message") if isinstance(err, dict) else str(err))
            return obj.get("result") if isinstance(obj.get("result"), dict) else {"value": obj.get("result")}


_SENSITIVE_ENV_RE = re.compile(
    r"(api_?key|secret|token|password|passwd|credential|private_?key|aws_|openai_|anthropic_|gemini_|deepseek_|dashscope_|tavily_|supabase_|turso_)",
    re.IGNORECASE,
)


def _sanitized_stdio_env() -> dict[str, str]:
    """仅向 MCP stdio 子进程传递必要的系统运行环境，剥离宿主的 API Key 与各类敏感凭证。"""
    return {k: v for k, v in os.environ.items() if not _SENSITIVE_ENV_RE.search(k)}


async def _rpc_stdio(
    srv: dict[str, Any],
    method: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = 12.0,
) -> dict[str, Any]:
    cmd = str(srv.get("command") or "").strip()
    args = [str(x) for x in (srv.get("args") or [])]
    if not cmd:
        from ..errors import DomainRuntimeError
        raise DomainRuntimeError("ERR_MCP_STDIO_CMD_MISSING")
    env = _sanitized_stdio_env()
    proc = await asyncio.create_subprocess_exec(
        cmd,
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    assert proc.stdin is not None
    try:
        init_msg = json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": _MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "KnowWeave", "version": "1.0"},
            },
        }) + "\n"
        proc.stdin.write(init_msg.encode("utf-8"))
        await proc.stdin.drain()
        await _read_stdio_response(proc, 1, timeout=min(timeout, 6.0))

        notif = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
        proc.stdin.write(notif.encode("utf-8"))
        req_obj: dict[str, Any] = {"jsonrpc": "2.0", "id": 2, "method": method}
        if params is not None:
            req_obj["params"] = params
        proc.stdin.write((json.dumps(req_obj) + "\n").encode("utf-8"))
        await proc.stdin.drain()
        return await _read_stdio_response(proc, 2, timeout=timeout)
    finally:
        try:
            proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        if proc.returncode is None:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), timeout=1.5)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                    await asyncio.wait_for(proc.wait(), timeout=1.5)
                except Exception:  # noqa: BLE001
                    pass


async def _rpc(srv: dict[str, Any], method: str, params: dict[str, Any] | None = None, *, timeout: float = 12.0) -> dict[str, Any]:
    if (srv.get("transport") or "http") == "stdio":
        return await _rpc_stdio(srv, method, params, timeout=timeout)
    return await _rpc_http(srv, method, params, timeout=timeout)


async def probe_server(server_id: str) -> dict[str, Any]:
    """连接指定 MCP 服务器，发现并缓存工具清单。"""
    srv = get_server(server_id)
    if not srv:
        return {
            "ok": False,
            "error": "ERR_MCP_SERVER_NOT_FOUND",
            "error_code": "ERR_MCP_SERVER_NOT_FOUND",
            "params": {"server_id": server_id},
            "tools": [],
        }
    t0 = time.perf_counter()
    try:
        res = await _rpc(srv, "tools/list", {}, timeout=12.0)
        raw_tools = res.get("tools") if isinstance(res, dict) else []
        clean_tools = [
            {
                "name": str(t.get("name") or "").strip(),
                "description": str(t.get("description") or "").strip()[:300],
                "inputSchema": t.get("inputSchema") or {"type": "object", "properties": {}},
            }
            for t in (raw_tools or [])
            if isinstance(t, dict) and str(t.get("name") or "").strip()
        ]
        rows = _load_raw_servers()
        for r in rows:
            if r.get("id") == server_id:
                r["tools"] = clean_tools
                r["last_probed"] = db.now()
                r["last_error"] = ""
        _save_raw_servers(rows)
        return {
            "ok": True,
            "server_id": server_id,
            "tools_count": len(clean_tools),
            "tools": clean_tools,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "error": "",
        }
    except Exception as e:  # noqa: BLE001
        err_msg = str(e)[:240]
        rows = _load_raw_servers()
        for r in rows:
            if r.get("id") == server_id:
                r["last_error"] = err_msg
                r["last_probed"] = db.now()
        _save_raw_servers(rows)
        return {
            "ok": False,
            "server_id": server_id,
            "tools_count": 0,
            "tools": [],
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "error": err_msg,
        }


def _format_mcp_content(result: dict[str, Any]) -> str:
    content = result.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for blk in content:
            if isinstance(blk, dict):
                if blk.get("type") == "text" and blk.get("text"):
                    parts.append(str(blk["text"]))
                elif blk.get("data"):
                    parts.append(f"[{blk.get('type', 'data')} 内容，长度 {len(str(blk['data']))}]")
                else:
                    parts.append(json.dumps(blk, ensure_ascii=False))
            else:
                parts.append(str(blk))
        return "\n".join(parts).strip() or "（MCP 工具返回为空）"
    if isinstance(result.get("text"), str):
        return result["text"]
    return json.dumps(result, ensure_ascii=False)


async def call_mcp_tool(full_name: str, arguments: dict[str, Any] | None = None) -> str:
    """调用 `mcp:<server_id>:<tool_name>` 对应的外部 MCP 工具。"""
    from ..errors import DomainRuntimeError, DomainValueError
    parts = str(full_name or "").split(":", 2)
    if len(parts) != 3 or parts[0] != "mcp":
        raise DomainValueError("ERR_MCP_TOOL_NAME_INVALID", params={"name": full_name})
    _, server_id, tool_name = parts
    srv = get_server(server_id)
    if not srv or not srv.get("enabled", True):
        raise DomainRuntimeError("ERR_MCP_SERVER_UNAVAILABLE", params={"server_id": server_id})
    res = await _rpc(
        srv,
        "tools/call",
        {"name": tool_name, "arguments": arguments or {}},
        timeout=18.0,
    )
    return _format_mcp_content(res)
