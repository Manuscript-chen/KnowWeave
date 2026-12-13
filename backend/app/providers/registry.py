"""模型注册表：模型 CRUD、API Key（系统钥匙串）、按任务路由、带追踪的 LLM 调用句柄。

用法：
    from app.providers.registry import llm_for
    llm = llm_for("summarize")
    res = await llm.complete([Message("user", "...")], purpose="summarize")
    data = await llm.json("...提示词...", purpose="extract", default={})
    vecs = await llm_for("embed").embed(["文本1", "文本2"])   # -> list[np.ndarray]
"""
from __future__ import annotations

import json
import os
import time
from typing import AsyncIterator

import numpy as np

from .. import config, db
from ..util import parse_json, strip_thinking
from .anthropic import AnthropicProvider
from .base import ChatRequest, ChatResult, Message, Provider, ProviderError, ToolSpec, Usage
from .mock import MockProvider
from .openai_compat import OpenAICompatProvider

# 所有可路由的任务
TASKS: dict[str, str] = {
    "chat": "日常问答与自由对话",
    "tutor": "分步讲解与辅导",
    "summarize": "笔记归纳与梳理",
    "extract": "知识点提取与脉络连接",
    "filter": "长对话重点精简",
    "memory": "长期学习记忆整理",
    "quiz": "出题与解答批改",
    "verify": "资料出处与事实核对",
    "title": "自动生成短标题",
    "embed": "语义检索向量计算",
    "rerank": "检索结果语义重排 (Reranker)",
}

PROVIDERS = {"openai": OpenAICompatProvider, "anthropic": AnthropicProvider, "mock": MockProvider}

PRESETS = [  # 服务端「添加模型」快捷预置（绝不写死过时模型 ID，仅提供已验证官方接口与控制台链接）
    {"name": "阿里云百炼（按量）", "provider": "openai", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "console_url": "https://bailian.console.aliyun.com/", "model": "", "context_window": 128000},
    {"name": "阿里云百炼 Token Plan", "provider": "openai", "base_url": "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1", "console_url": "https://bailian.console.aliyun.com/", "model": "", "context_window": 128000},
    {"name": "千问 AI 平台（按量）", "provider": "openai", "base_url": "https://maas.qianwenaiapi.com/compatible-mode/v1", "console_url": "https://platform.qianwenai.com/home/api-keys", "model": "", "context_window": 128000},
    {"name": "千问 AI 平台 Token Plan", "provider": "openai", "base_url": "https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1", "console_url": "https://platform.qianwenai.com/home/api-keys", "model": "", "context_window": 128000},
    {"name": "DeepSeek", "provider": "openai", "base_url": "https://api.deepseek.com/v1", "console_url": "https://platform.deepseek.com/api_keys", "model": "", "context_window": 64000},
    {"name": "硅基流动 SiliconFlow", "provider": "openai", "base_url": "https://api.siliconflow.cn/v1", "console_url": "https://cloud.siliconflow.cn/account/ak", "model": "", "context_window": 128000},
    {"name": "智谱开放平台（按量）", "provider": "openai", "base_url": "https://open.bigmodel.cn/api/paas/v4", "console_url": "https://open.bigmodel.cn/usercenter/apikeys", "model": "", "context_window": 128000},
    {"name": "智谱 Coding Plan", "provider": "openai", "base_url": "https://open.bigmodel.cn/api/coding/paas/v4", "console_url": "https://open.bigmodel.cn/usercenter/apikeys", "model": "", "context_window": 128000},
    {"name": "Kimi / Moonshot", "provider": "openai", "base_url": "https://api.moonshot.cn/v1", "console_url": "https://platform.moonshot.cn/console/api-keys", "model": "", "context_window": 128000},
    {"name": "火山方舟 / 豆包", "provider": "openai", "base_url": "https://ark.cn-beijing.volces.com/api/v3", "console_url": "https://console.volcengine.com/ark", "model": "", "context_window": 128000},
    {"name": "腾讯混元 Hunyuan", "provider": "openai", "base_url": "https://api.hunyuan.cloud.tencent.com/v1", "console_url": "https://console.cloud.tencent.com/tokenhub", "model": "", "context_window": 128000},
    {"name": "MiniMax 开放平台", "provider": "openai", "base_url": "https://api.minimaxi.com/v1", "console_url": "https://platform.minimaxi.com/", "model": "", "context_window": 128000},
    {"name": "阶跃星辰 StepFun", "provider": "openai", "base_url": "https://api.stepfun.com/v1", "console_url": "https://platform.stepfun.com/interface-key", "model": "", "context_window": 128000},
    {"name": "OpenAI / ChatGPT API", "provider": "openai", "base_url": "https://api.openai.com/v1", "console_url": "https://platform.openai.com/api-keys", "model": "", "context_window": 128000},
    {"name": "Anthropic / Claude（原生）", "provider": "anthropic", "base_url": "https://api.anthropic.com", "console_url": "https://console.anthropic.com/settings/keys", "model": "", "context_window": 200000, "supports_cache": 1},
    {"name": "Google AI Studio / Gemini", "provider": "openai", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "console_url": "https://aistudio.google.com/apikey", "model": "", "context_window": 200000},
    {"name": "OpenRouter", "provider": "openai", "base_url": "https://openrouter.ai/api/v1", "console_url": "https://openrouter.ai/settings/keys", "model": "", "context_window": 128000},
    {"name": "Azure OpenAI", "provider": "openai", "base_url": "https://{resource}.openai.azure.com/openai/v1", "console_url": "https://ai.azure.com/", "model": "", "context_window": 128000},
    {"name": "Groq", "provider": "openai", "base_url": "https://api.groq.com/openai/v1", "console_url": "https://console.groq.com/keys", "model": "", "context_window": 128000},
    {"name": "Together AI", "provider": "openai", "base_url": "https://api.together.xyz/v1", "console_url": "https://api.together.xyz/settings/api-keys", "model": "", "context_window": 128000},
    {"name": "Fireworks AI", "provider": "openai", "base_url": "https://api.fireworks.ai/inference/v1", "console_url": "https://fireworks.ai/account/api-keys", "model": "", "context_window": 128000},
    {"name": "Mistral AI", "provider": "openai", "base_url": "https://api.mistral.ai/v1", "console_url": "https://console.mistral.ai/api-keys", "model": "", "context_window": 128000},
    {"name": "xAI (Grok)", "provider": "openai", "base_url": "https://api.x.ai/v1", "console_url": "https://console.x.ai/", "model": "", "context_window": 128000},
    {"name": "本机 Ollama 服务", "provider": "openai", "base_url": "http://localhost:11434/v1", "console_url": "https://ollama.com/", "model": "", "context_window": 32000},
]


def _clean_model_display_name(name: str, fallback_model: str = "") -> str:
    """移除历史遗留的 (Token Plan) / （均衡主力） / （极速轻量） 等冗余后缀，保留用户自定义名称。"""
    import re
    s = str(name or "").strip()
    s = re.sub(
        r"\s*[\(（]\s*(?:Token\s*Plan|按量接口|均衡主力|主力模型|极速轻量|极速直出|深度思考|轻量极速|主力|极速|轻量)\s*[\)）]",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    return s or fallback_model or "自定义模型"


def cleanup_and_normalize_models() -> None:
    """自动清理历史重复注册项、移除冗余 Token Plan / 主力 / 极速 / 轻量标签，并安全合并相同 (provider, base_url, model) 的重复模型。"""
    rows = db.q("SELECT * FROM models ORDER BY created")
    if not rows:
        return
    route_ids = {r["model_id"] for r in db.q("SELECT model_id FROM task_routes")}

    # 1. 移除未绑定路由的奇异占位项 model='auto'
    kept_rows: list[dict] = []
    for r in rows:
        mid = r["id"]
        if mid != "mock" and str(r.get("model") or "").strip().lower() == "auto" and mid not in route_ids:
            db.exec("UPDATE sessions SET model_id='' WHERE model_id=?", (mid,))
            db.exec("DELETE FROM models WHERE id=?", (mid,))
            continue
        cleaned_name = _clean_model_display_name(r.get("name") or "", r.get("model") or "")
        if cleaned_name != (r.get("name") or ""):
            db.update("models", "id", mid, {"name": cleaned_name})
            r["name"] = cleaned_name
        kept_rows.append(r)

    # 2. 按 (provider, base_url, model) 合并重复模型（保留密钥与路由引用，消除改名后出现多份同模型的问题）
    groups: dict[tuple[str, str, str], list[dict]] = {}
    for r in kept_rows:
        if r["id"] == "mock":
            continue
        sig = (
            str(r.get("provider") or "openai").strip().lower(),
            str(r.get("base_url") or "").strip().rstrip("/").lower(),
            str(r.get("model") or "").strip().lower(),
        )
        groups.setdefault(sig, []).append(r)

    for _sig, grp in groups.items():
        if len(grp) <= 1:
            continue
        # 优先保留当前正在路由中使用的，或已有密钥且不带 -think/-tp 后缀的记录
        def _score(item: dict) -> tuple[int, int, int]:
            in_route = 1 if item["id"] in route_ids else 0
            has_k = 1 if bool(get_api_key(item["id"])) else 0
            clean_id = 0 if (item["id"].endswith("-think") or item["id"].endswith("-tp")) else 1
            return (in_route, has_k, clean_id)

        ordered = sorted(grp, key=_score, reverse=True)
        keeper = ordered[0]
        keeper_key = get_api_key(keeper["id"])
        # 若保留项无密钥而重复项有密钥，迁移密钥句柄（不读取或打印明文到日志）
        if not keeper_key:
            for d in ordered[1:]:
                dk = get_api_key(d["id"])
                if dk:
                    set_api_key(keeper["id"], dk)
                    break
        # 若重复项里有用户改过的不含默认前缀的名字，也保留更干净的名称
        for d in ordered[1:]:
            did = d["id"]
            db.exec("UPDATE task_routes SET model_id=? WHERE model_id=?", (keeper["id"], did))
            db.exec("UPDATE sessions SET model_id=? WHERE model_id=?", (keeper["id"], did))
            db.exec("DELETE FROM models WHERE id=?", (did,))


# ------------------------------------------------------------------ 默认数据
def ensure_defaults() -> None:
    _migrate_legacy_secrets()
    if not db.q1("SELECT id FROM models WHERE id='mock'"):
        db.insert("models", {"id": "mock", "name": "离线模拟模型", "provider": "mock", "model": "mock-1",
                             "context_window": 32000, "max_output": 2048, "supports_tools": 1, "created": db.now()})
    cleanup_and_normalize_models()
    for t in TASKS:
        row = db.q1("SELECT model_id FROM task_routes WHERE task=?", (t,))
        if not row or not db.q1("SELECT id FROM models WHERE id=?", (row["model_id"],)):
            db.insert("task_routes", {"task": t, "model_id": "mock"}, replace=True)


# ------------------------------------------------------------------ API Key
_SERVICE = "knowweave"
_EPHEMERAL_SECRETS: dict[str, dict[str, str]] = {}
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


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
        raise RuntimeError("DPAPI is only supported on Windows")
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
        raise OSError(ctypes.GetLastError(), "CryptProtectData failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(blob: bytes) -> bytes:
    if os.name != "nt":
        raise RuntimeError("DPAPI is only supported on Windows")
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
        raise OSError(ctypes.GetLastError(), "CryptUnprotectData failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def _read_dpapi_map() -> dict[str, str]:
    f = _dpapi_secrets_file()
    if not f.exists():
        return {}
    try:
        blob = f.read_bytes()
        if not blob:
            return {}
        plain = _dpapi_unprotect(blob).decode("utf-8")
        obj = json.loads(plain)
        return obj if isinstance(obj, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _write_dpapi_map(data: dict[str, str]) -> None:
    f = _dpapi_secrets_file()
    if not data:
        f.unlink(missing_ok=True)
        return
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    enc = _dpapi_protect(raw)
    tmp = f.with_suffix(".dpapi.tmp")
    tmp.write_bytes(enc)
    os.replace(tmp, f)


def _store_secret_no_migrate(model_id: str, key: str | None) -> str:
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
                except Exception:  # noqa: BLE001
                    pass
            if _dpapi_secrets_file().exists():
                dp_map = _read_dpapi_map()
                if model_id in dp_map:
                    dp_map.pop(model_id, None)
                    _write_dpapi_map(dp_map)
            return "keyring"
        except Exception:  # noqa: BLE001
            pass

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


def _migrate_legacy_secrets() -> None:
    f = _secrets_file()
    if not f.exists():
        return
    legacy_data: dict = {}
    try:
        parsed = config.loads(f.read_text("utf-8"), {})
        if isinstance(parsed, dict):
            legacy_data = parsed
    except Exception:  # noqa: BLE001
        legacy_data = {}
    finally:
        try:
            f.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass
    for mid, val in legacy_data.items():
        if mid and isinstance(val, str) and val.strip():
            _store_secret_no_migrate(str(mid), val.strip())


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
    _migrate_legacy_secrets()
    return _store_secret_no_migrate(model_id, key)


def get_api_key(model_id: str) -> str | None:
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
        except Exception:  # noqa: BLE001
            pass
    if os.name == "nt" and _dpapi_secrets_file().exists():
        val = _read_dpapi_map().get(model_id)
        if val:
            return val
    return _EPHEMERAL_SECRETS.get(data_key, {}).get(model_id)


# ------------------------------------------------------------------ 模型 CRUD
MODEL_FIELDS = ["name", "provider", "base_url", "model", "context_window", "max_output", "supports_tools",
                "supports_vision", "supports_cache", "price_in", "price_out", "extra", "enabled"]


def _infer_supports_cache(m: dict) -> int:
    if int(m.get("supports_cache") or 0):
        return 1
    if m.get("provider") == "mock":
        return 0
    if m.get("provider") == "anthropic":
        return 1
    sig = f"{m.get('base_url') or ''} {m.get('model') or ''}".lower()
    if any(k in sig for k in ("qwen", "dashscope", "qianwenaiapi", "openai.com", "deepseek", "anthropic", "claude", "gemini", "moonshot", "kimi")):
        return 1
    return 0


def list_models() -> list[dict]:
    rows = db.q("SELECT * FROM models ORDER BY created")
    backend = get_secret_storage_status()["backend"]
    for r in rows:
        r["has_key"] = r["provider"] == "mock" or bool(get_api_key(r["id"])) or _is_local(r)
        r["extra"] = config.loads(r.get("extra"), {})
        r["supports_cache"] = _infer_supports_cache(r)
        r["key_storage"] = backend
    return rows


def _is_local_url(url: str) -> bool:
    from urllib.parse import urlsplit
    raw = str(url or "").strip()
    if not raw:
        return False
    if raw.startswith("__ondevice_port__:"):
        return True
    try:
        sp = urlsplit(raw if "://" in raw else f"http://{raw}")
        host = (sp.hostname or "").strip().lower().rstrip(".")
        return host in ("localhost", "127.0.0.1", "::1", "localhost.localdomain")
    except Exception:  # noqa: BLE001
        return False


def _is_local(m: dict) -> bool:
    return _is_local_url(m.get("base_url") or "")


def _norm_api_url_key(u: str) -> str:
    s = str(u or "").strip().rstrip("/").lower()
    if s.endswith("/v1beta/openai"):
        return s[:-7]
    return s


def _infer_model_context_window(model_id: str, fallback: int = 128000) -> int:
    import re
    m = str(model_id or "").lower()
    if not m:
        return int(fallback or 128000)
    mm = re.search(r"(?:^|[-_/:])(\d{1,2})m(?=$|[-_/:])", m)
    if mm:
        return min(2000000, int(mm.group(1)) * 1000000)
    km = re.search(r"(?:^|[-_/:])(\d{2,4})k(?=$|[-_/:])", m)
    if km:
        return max(4096, int(km.group(1)) * 1000)
    if "gemini" in m or "claude" in m:
        return 200000
    if "deepseek" in m:
        return 64000
    if re.search(r"(?:^|[-_/:])(?:0\.5b|1\.5b|1\.7b|2b|3b)|gguf", m):
        return 16000
    return int(fallback or 128000)


def _sanitize_discover_error(raw: str) -> str:
    import re
    s = str(raw or "").strip()
    s = re.sub(r"\bsk-[A-Za-z0-9_-]{6,}\b", "[REDACTED_KEY]", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(?:Bearer|Token)\s+[A-Za-z0-9._~+/=-]{6,}\b", "Bearer [REDACTED]", s, flags=re.IGNORECASE)
    s = re.sub(r"([?&]key=)[^&\s]+", r"\1[REDACTED]", s, flags=re.IGNORECASE)
    return s[:240]


def _url_host_port(url: str) -> str:
    """提取 URL 的规范化主机名（含非默认端口），用于同域密钥继承校验，防止跨主机 SSRF 窃密。"""
    from urllib.parse import urlsplit
    raw = str(url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    try:
        sp = urlsplit(raw)
        host = (sp.hostname or "").strip().lower()
        if not host:
            return ""
        port = sp.port
        if port and not ((sp.scheme == "https" and port == 443) or (sp.scheme == "http" and port == 80)):
            return f"{host}:{port}"
        return host
    except Exception:  # noqa: BLE001
        return ""


_CGNAT_NET = None
_METADATA_HOSTNAMES = frozenset({
    "169.254.169.254",
    "metadata.google.internal",
    "metadata",
    "metadata.azure.internal",
    "100.100.100.200",
})


class _SSRFBlockedError(ProviderError):
    """SSRF / 断网安全策略拦截异常（直接中断发现循环，不继续重试其余候选路径）。"""


def _check_discover_ip_block_reason(ip_obj, *, allow_lan: bool) -> str | None:
    import ipaddress
    global _CGNAT_NET
    if _CGNAT_NET is None:
        _CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")

    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        ip_obj = ip_obj.ipv4_mapped

    # 云元数据（169.254.0.0/16 与 100.100.100.200）及链路本地 / 组播 / 未指定 / 保留网段：即使开启局域网放行也始终拦截
    if ip_obj.is_link_local or (isinstance(ip_obj, ipaddress.IPv4Address) and str(ip_obj) == "100.100.100.200"):
        return "拒绝访问云元数据或链路本地地址"
    if ip_obj.is_multicast or ip_obj.is_unspecified or ip_obj.is_reserved:
        return "拒绝访问保留、未指定或组播网段地址"
    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NET:
        return "拒绝访问 CGNAT（100.64.0.0/10）保留网段地址"

    if not allow_lan:
        if ip_obj.is_loopback:
            return "未开启局域网/本地模型服务放行，已拦截本机回环地址"
        if ip_obj.is_private or not ip_obj.is_global:
            return "未开启局域网/本地模型服务放行，已拦截内网或非公网地址"
    else:
        if not (ip_obj.is_loopback or ip_obj.is_private or ip_obj.is_global):
            return "拒绝访问受限特殊网段地址"
    return None


def _is_lan_or_local_url(clean_base: str) -> bool:
    import ipaddress
    from urllib.parse import urlsplit
    if _is_local_url(clean_base):
        return True
    try:
        sp = urlsplit(clean_base)
        host = (sp.hostname or "").strip().lower().rstrip(".")
        if not host:
            return False
        if host.endswith((".local", ".internal", ".lan", ".home")):
            return True
        ip = ipaddress.ip_address(host)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return bool((ip.is_loopback or ip.is_private) and not ip.is_link_local and not ip.is_multicast)
    except Exception:  # noqa: BLE001
        return False


def _validate_discover_url(clean_base: str, *, allow_lan: bool | None = None) -> str | None:
    """校验模型发现与重排上游地址：Fail-Closed DNS 解析 + 禁止内网/回环/CGNAT/ULA/云元数据 SSRF。"""
    import ipaddress
    import socket
    from urllib.parse import urlsplit

    if allow_lan is None:
        allow_lan = is_allow_lan_services()

    try:
        sp = urlsplit(clean_base)
    except Exception:  # noqa: BLE001
        return "API 地址格式无效"
    if sp.scheme not in ("http", "https") or not sp.hostname:
        return "仅允许 http:// 或 https:// 协议的有效 API 地址"
    host = (sp.hostname or "").strip().lower().rstrip(".")
    if not host or "%" in host or any(c.isspace() for c in host):
        return "API 主机名格式无效"
    if host in _METADATA_HOSTNAMES:
        return "拒绝访问云元数据地址"

    if host in ("localhost", "localhost.localdomain") or host.endswith(".localhost"):
        if not allow_lan:
            return "未开启局域网/本地模型服务放行，已拦截本机回环地址"
        return None

    if host.endswith((".local", ".internal", ".lan", ".home", ".arpa")) and not allow_lan:
        return "未开启局域网/本地模型服务放行，已拦截局域网域名"

    try:
        ip = ipaddress.ip_address(host)
        return _check_discover_ip_block_reason(ip, allow_lan=bool(allow_lan))
    except ValueError:
        pass

    try:
        port = sp.port or (443 if sp.scheme == "https" else 80)
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return "域名解析失败，已按 Fail-Closed 安全策略拒绝请求"

    ips: list[str] = []
    for info in infos or ():
        if info and len(info) >= 5 and info[4]:
            addr_str = str(info[4][0]).split("%", 1)[0]
            if addr_str:
                ips.append(addr_str)
    if not ips:
        return "域名未返回有效 IP 地址，已按安全策略拒绝请求"

    for addr_str in ips:
        try:
            ip = ipaddress.ip_address(addr_str)
        except ValueError:
            return "域名解析返回无效 IP 地址，已拒绝请求"
        block_reason = _check_discover_ip_block_reason(ip, allow_lan=bool(allow_lan))
        if block_reason:
            return block_reason
    return None


async def _safe_discover_get(
    client,
    url: str,
    *,
    headers: dict | None = None,
    params: dict | None = None,
    allow_lan: bool | None = None,
    max_hops: int = 4,
):
    """逐跳校验 SSRF 与纯断网策略的受控 GET 请求（拦截 301/302/303/307/308 跳转内网并防跨域名泄露密钥）。"""
    from urllib.parse import urljoin

    origin_hp = _url_host_port(url)
    cur_url = url
    cur_headers = dict(headers or {})
    cur_params = params
    for hop in range(max_hops + 1):
        if is_local_only_mode() and not _is_local_url(cur_url):
            raise _SSRFBlockedError("已开启纯断网模式（Airgapped Offline），已阻止外部请求")
        err_msg = _validate_discover_url(cur_url, allow_lan=allow_lan)
        if err_msg:
            raise _SSRFBlockedError(err_msg)
        req_headers = dict(cur_headers)
        if hop > 0 and _url_host_port(cur_url) != origin_hp:
            for sensitive_hdr in ("Authorization", "authorization", "x-api-key", "X-Api-Key", "api-key", "Api-Key"):
                req_headers.pop(sensitive_hdr, None)
        resp = await client.get(cur_url, headers=req_headers, params=cur_params if hop == 0 else None)
        if resp.status_code in (301, 302, 303, 307, 308):
            loc = resp.headers.get("location")
            if not loc:
                raise _SSRFBlockedError(f"HTTP {resp.status_code} 重定向缺少 Location 头")
            next_url = urljoin(cur_url, loc)
            hop_err = _validate_discover_url(next_url, allow_lan=allow_lan)
            if hop_err:
                raise _SSRFBlockedError(f"重定向目标被安全策略拦截：{hop_err}")
            cur_url = next_url
            continue
        return resp
    raise _SSRFBlockedError("重定向次数过多，已安全终止")


def find_stored_api_key(
    *,
    inherit_from_model_id: str = "",
    provider_id: str = "",
    base_url: str = "",
) -> str | None:
    """按指定模型 ID、provider_id 或相同 API Base URL 查找已存储的 API Key。

    安全约束：当传入目标 base_url 时，仅允许从相同主机（host[:port]）的已存模型继承密钥，
    严禁把存量密钥发送到不同域名的任意 URL（防 SSRF 窃取密钥）。
    """
    target_host = _url_host_port(base_url)
    if inherit_from_model_id:
        src_row = get_model(inherit_from_model_id)
        if src_row:
            src_host = _url_host_port(src_row.get("base_url") or "")
            if not target_host or (src_host and src_host == target_host):
                k = get_api_key(inherit_from_model_id)
                if k:
                    return k
    target_url = _norm_api_url_key(base_url)
    target_pid = str(provider_id or "").strip().lower()
    if not target_url and not target_pid:
        return None
    for row in db.q("SELECT * FROM models ORDER BY created DESC"):
        if row["id"] == "mock":
            continue
        ex = config.loads(row.get("extra"), {}) or {}
        row_pid = str(ex.get("provider_id") or "").strip().lower() if isinstance(ex, dict) else ""
        row_url = _norm_api_url_key(row.get("base_url") or "")
        row_host = _url_host_port(row.get("base_url") or "")
        same_url = bool(target_url and row_url == target_url)
        same_pid = bool(target_pid and row_pid == target_pid and (not target_host or (row_host and row_host == target_host)))
        if same_url or same_pid:
            k = get_api_key(row["id"])
            if k:
                return k
    return None


def get_model(model_id: str) -> dict | None:
    row = db.q1("SELECT * FROM models WHERE id=?", (model_id,))
    if row:
        row["supports_cache"] = _infer_supports_cache(row)
    return row


def save_model(data: dict, model_id: str | None = None) -> dict:
    raw_extra = data.get("extra") if isinstance(data.get("extra"), dict) else config.loads(data.get("extra"), {}) or {}
    fields = {k: data[k] for k in MODEL_FIELDS if k in data}
    if "name" in fields:
        fields["name"] = _clean_model_display_name(fields["name"], fields.get("model") or "")
    if "extra" in fields and not isinstance(fields["extra"], str):
        fields["extra"] = config.dumps(fields["extra"])
    if fields.get("provider") and fields["provider"] not in PROVIDERS:
        raise ValueError(f"未知 provider: {fields['provider']}")
    if model_id and get_model(model_id):
        db.update("models", "id", model_id, fields)
    else:
        # 若未指定 model_id 但已存在完全相同 (provider, base_url, model) 的模型，则直接原地更新而非重复插入
        existing_same = None
        if not model_id and fields.get("model"):
            p_norm = str(fields.get("provider") or "openai").strip().lower()
            b_norm = str(fields.get("base_url") or "").strip().rstrip("/").lower()
            m_norm = str(fields.get("model") or "").strip().lower()
            for row in db.q("SELECT * FROM models"):
                if row["id"] == "mock":
                    continue
                if (
                    str(row.get("provider") or "openai").strip().lower() == p_norm
                    and str(row.get("base_url") or "").strip().rstrip("/").lower() == b_norm
                    and str(row.get("model") or "").strip().lower() == m_norm
                ):
                    existing_same = row
                    break
        if existing_same:
            model_id = existing_same["id"]
            db.update("models", "id", model_id, fields)
        else:
            model_id = model_id or db.new_id()
            db.insert("models", {"id": model_id, "created": db.now(), **fields})
    explicit_key = (data.get("api_key") or "").strip()
    if explicit_key:
        set_api_key(model_id, explicit_key)
    elif not get_api_key(model_id) and not _is_local(fields):
        inherited = find_stored_api_key(
            inherit_from_model_id=str(data.get("inherit_key_from") or ""),
            provider_id=str(raw_extra.get("provider_id") or "") if isinstance(raw_extra, dict) else "",
            base_url=str(fields.get("base_url") or ""),
        )
        if inherited:
            set_api_key(model_id, inherited)
    cleanup_and_normalize_models()
    out = get_model(model_id) or (db.q1("SELECT * FROM models WHERE model=?", (fields.get("model"),)) or {})
    if out:
        out["has_key"] = out.get("provider") == "mock" or bool(get_api_key(out["id"])) or _is_local(out)
        out["extra"] = config.loads(out.get("extra"), {})
    return out


def delete_model(model_id: str) -> None:
    if model_id == "mock":
        raise ValueError("内置模拟模型不可删除")
    db.exec("DELETE FROM models WHERE id=?", (model_id,))
    db.exec("UPDATE task_routes SET model_id='mock' WHERE model_id=?", (model_id,))
    db.exec("UPDATE sessions SET model_id='' WHERE model_id=?", (model_id,))
    set_api_key(model_id, None)


def batch_update_group(
    model_ids: list[str],
    *,
    base_url: str | None = None,
    provider: str | None = None,
    api_key: str | None = None,
    group_label: str | None = None,
    source_kind: str | None = None,
) -> dict:
    """按供应商 / API 分组批量修改同组所有服务端模型（地址、协议、分类标签、密钥）。"""
    if provider and provider not in PROVIDERS:
        raise ValueError(f"未知 provider: {provider}")
    updated = 0
    for mid in model_ids or []:
        if not mid or mid == "mock":
            continue
        row = get_model(mid)
        if not row:
            continue
        fields: dict = {}
        if base_url is not None:
            fields["base_url"] = base_url.strip()
        if provider:
            fields["provider"] = provider
        if group_label is not None or source_kind is not None:
            ex = config.loads(row.get("extra"), {}) or {}
            if not isinstance(ex, dict):
                ex = {}
            if group_label is not None and group_label.strip():
                ex["provider_label"] = group_label.strip()[:60]
            if source_kind in ("third_party", "custom"):
                ex["source_kind"] = source_kind
            fields["extra"] = config.dumps(ex)
        if fields:
            db.update("models", "id", mid, fields)
        if api_key and api_key.strip():
            set_api_key(mid, api_key.strip())
        updated += 1
    cleanup_and_normalize_models()
    return {"ok": True, "updated": updated, "models": list_models(), "routes": get_routes()}


def batch_delete_models(model_ids: list[str]) -> dict:
    """按供应商 / API 分组一键批量删除同组全部服务端模型（自动保护内置 mock 与重置路由）。"""
    deleted = 0
    for mid in model_ids or []:
        if not mid or mid == "mock":
            continue
        if get_model(mid):
            delete_model(mid)
            deleted += 1
    return {"ok": True, "deleted": deleted, "models": list_models(), "routes": get_routes()}


def sync_provider_models(
    *,
    provider_id: str = "",
    provider_label: str = "",
    source_kind: str = "third_party",
    protocol: str = "openai",
    base_url: str = "",
    api_key: str | None = None,
    models_list: list[dict] | None = None,
) -> dict:
    """将统一弹窗（第三方供应商 / 自定义 API）选定的模型同步登记为本机服务端模型。"""
    raw_proto = str(protocol or "openai").strip().lower()
    prov = "anthropic" if raw_proto == "anthropic" else "openai"
    norm_url = str(base_url or "").strip()
    if norm_url.startswith("__ondevice_port__:"):
        port_part = norm_url.split(":", 1)[1] if ":" in norm_url else "8080"
        norm_url = f"http://127.0.0.1:{int(port_part or 8080)}/v1"
    if raw_proto == "gemini" and norm_url and not norm_url.rstrip("/").lower().endswith("/openai"):
        norm_url = norm_url.rstrip("/") + "/openai"
    norm_url_key = _norm_api_url_key(norm_url)
    kind = "custom" if source_kind == "custom" else "third_party"
    clean_label = str(provider_label or provider_id or "").strip()[:60]

    # 查找同分组已有密钥（用于新增同组模型时自动继承已加密保存的密钥）
    inherited_key = (api_key or "").strip() or find_stored_api_key(provider_id=provider_id, base_url=norm_url)
    existing_group_ids: list[str] = []
    for r in db.q("SELECT * FROM models"):
        if r["id"] == "mock":
            continue
        ex = config.loads(r.get("extra"), {}) or {}
        same_url = norm_url_key and _norm_api_url_key(r.get("base_url") or "") == norm_url_key
        same_pid = provider_id and isinstance(ex, dict) and ex.get("provider_id") == provider_id
        if same_url or same_pid:
            existing_group_ids.append(r["id"])
            if not inherited_key:
                k = get_api_key(r["id"])
                if k:
                    inherited_key = k

    # 若提交了新密钥或更新了分组信息，先同步到该分组下已有模型
    if existing_group_ids and (inherited_key or clean_label or norm_url):
        for eid in existing_group_ids:
            row = get_model(eid)
            if not row:
                continue
            ex = config.loads(row.get("extra"), {}) or {}
            if not isinstance(ex, dict):
                ex = {}
            if provider_id:
                ex["provider_id"] = provider_id
            if clean_label:
                ex["provider_label"] = clean_label
            ex["source_kind"] = kind
            upd: dict = {"extra": config.dumps(ex)}
            if norm_url:
                upd["base_url"] = norm_url
            db.update("models", "id", eid, upd)
            if api_key and api_key.strip():
                set_api_key(eid, api_key.strip())

    saved_ids: list[str] = []
    for item in models_list or []:
        mid_str = str(item.get("id") or item.get("model") or "").strip()
        if not mid_str:
            continue
        disp = str(item.get("name") or mid_str).strip()
        ctx = int(item.get("context_window") or item.get("contextWindow") or _infer_model_context_window(mid_str, 128000))
        ex_meta = {"source_kind": kind}
        if provider_id:
            ex_meta["provider_id"] = provider_id
        if clean_label:
            ex_meta["provider_label"] = clean_label
        payload = {
            "name": disp,
            "provider": prov,
            "base_url": norm_url,
            "model": mid_str,
            "context_window": max(4096, ctx),
            "supports_cache": 1 if prov == "anthropic" else 0,
            "extra": ex_meta,
        }
        if inherited_key:
            payload["api_key"] = inherited_key
        saved = save_model(payload)
        if saved and saved.get("id"):
            saved_ids.append(saved["id"])

    return {"ok": True, "synced": len(saved_ids), "model_ids": saved_ids, "models": list_models(), "routes": get_routes()}


async def discover_available_models(
    *,
    provider_id: str = "",
    protocol: str = "openai",
    base_url: str = "",
    api_key: str | None = None,
    inherit_from_model_id: str = "",
) -> dict:
    """由后端无跨域（无浏览器 CORS 限制）实时探测上游 /models，并自动复用同 API 已加密保存的密钥。"""
    import re
    from urllib.parse import urlsplit
    import httpx

    raw_base = str(base_url or "").strip()
    if raw_base.startswith("__ondevice_port__:"):
        port_part = raw_base.split(":", 1)[1] if ":" in raw_base else "8080"
        raw_base = f"http://127.0.0.1:{int(port_part or 8080)}/v1"
    clean_base = raw_base.rstrip("/")

    if not clean_base or "{resource}" in clean_base:
        return {
            "ok": False,
            "models": [],
            "warning": "请先在自定义设置中将 {resource} 替换为你的 Azure OpenAI 资源名。"
            if "{resource}" in clean_base
            else "请先填写有效的 API 接口地址（勿填成官网网页链接）。",
        }

    is_loc = _is_local({"base_url": clean_base})
    if is_local_only_mode() and not is_loc:
        return {
            "ok": False,
            "models": [],
            "warning": "已开启纯断网模式（Airgapped Offline），已阻止外部模型发现请求。",
        }

    allow_lan = is_allow_lan_services()
    url_err = _validate_discover_url(clean_base, allow_lan=allow_lan)
    if url_err:
        return {"ok": False, "models": [], "warning": url_err}

    explicit_key = (api_key or "").strip()
    stored_key = "" if explicit_key else (
        find_stored_api_key(
            inherit_from_model_id=inherit_from_model_id,
            provider_id=provider_id,
            base_url=clean_base,
        )
        or ""
    )
    resolved_key = explicit_key or stored_key
    is_lan_local = is_loc or (allow_lan and _is_lan_or_local_url(clean_base))

    if not is_lan_local and not resolved_key:
        return {
            "ok": False,
            "models": [],
            "warning": "请先粘贴 API 密钥后再查找可用模型；若该平台不支持列出模型，也可直接手动输入模型 ID。",
        }

    proto = str(protocol or "openai").strip().lower()
    if "generativelanguage.googleapis.com" in clean_base.lower() and not clean_base.lower().endswith("/openai"):
        proto = "gemini"

    def _extract_ids(payload, *, is_gemini: bool = False) -> list[str]:
        arr = []
        if isinstance(payload, list):
            arr = payload
        elif isinstance(payload, dict):
            d = payload.get("data")
            if isinstance(d, list):
                arr = d
            elif isinstance(d, dict):
                arr = d.get("models") or d.get("list") or d.get("items") or []
            elif isinstance(payload.get("models"), list):
                arr = payload["models"]
            elif isinstance(payload.get("result"), list):
                arr = payload["result"]
            elif isinstance(payload.get("items"), list):
                arr = payload["items"]
        found: list[str] = []
        for item in arr:
            if isinstance(item, str):
                s = item.strip()
                if s:
                    found.append(s)
            elif isinstance(item, dict):
                if is_gemini:
                    methods = item.get("supportedGenerationMethods")
                    if isinstance(methods, list) and methods and "generateContent" not in methods:
                        continue
                raw_id = str(item.get("id") or item.get("model") or item.get("model_id") or item.get("name") or "").strip()
                if not raw_id:
                    continue
                if is_gemini or raw_id.startswith("models/gemini"):
                    raw_id = re.sub(r"^models/", "", raw_id)
                if raw_id:
                    found.append(raw_id)
        return found

    last_err = ""
    ids: list[str] = []
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(14.0, connect=8.0), follow_redirects=False) as client:
            if proto == "anthropic":
                anth_root = clean_base[:-3] if clean_base.lower().endswith("/v1") else clean_base
                url = f"{anth_root}/v1/models"
                hdrs = {
                    "Accept": "application/json",
                    "x-api-key": resolved_key,
                    "anthropic-version": "2023-06-01",
                }
                r = await _safe_discover_get(client, url, headers=hdrs, allow_lan=allow_lan)
                if r.status_code in (401, 403, 404) and "api.anthropic.com" not in anth_root.lower() and resolved_key:
                    r2 = await _safe_discover_get(
                        client,
                        url,
                        headers={**hdrs, "Authorization": f"Bearer {resolved_key}"},
                        allow_lan=allow_lan,
                    )
                    if r2.status_code < 400:
                        r = r2
                if r.status_code >= 400:
                    raise RuntimeError(f"HTTP {r.status_code}: {r.text[:220]}")
                ids = _extract_ids(r.json())
            elif proto == "gemini":
                gem_root = clean_base[:-7] if clean_base.lower().endswith("/models") else clean_base
                r = await _safe_discover_get(
                    client,
                    f"{gem_root}/models",
                    params={"key": resolved_key},
                    headers={"Accept": "application/json"},
                    allow_lan=allow_lan,
                )
                if r.status_code >= 400:
                    raise RuntimeError(f"HTTP {r.status_code}: {r.text[:220]}")
                ids = _extract_ids(r.json(), is_gemini=True)
            else:
                hdrs = {"Accept": "application/json"}
                if resolved_key:
                    hdrs["Authorization"] = f"Bearer {resolved_key}"
                    if ".openai.azure.com" in clean_base.lower():
                        hdrs["api-key"] = resolved_key

                candidate_urls: list[str] = []
                if clean_base.lower().endswith("/models"):
                    candidate_urls.append(clean_base)
                else:
                    candidate_urls.append(f"{clean_base}/models")
                    if not re.search(r"/v\d+(?:beta)?(?:/openai)?$", clean_base, flags=re.IGNORECASE):
                        candidate_urls.append(f"{clean_base}/v1/models")

                for u in candidate_urls:
                    try:
                        r = await _safe_discover_get(client, u, headers=hdrs, allow_lan=allow_lan)
                        if r.status_code >= 400:
                            last_err = f"HTTP {r.status_code}: {r.text[:180]}"
                            continue
                        parsed = _extract_ids(r.json())
                        if parsed:
                            ids = parsed
                            break
                    except _SSRFBlockedError:
                        raise
                    except Exception as sub_e:  # noqa: BLE001
                        last_err = str(sub_e)

                if not ids and is_lan_local:
                    sp = urlsplit(clean_base)
                    origin = f"{sp.scheme or 'http'}://{sp.netloc}"
                    r_ol = await _safe_discover_get(
                        client,
                        f"{origin}/api/tags",
                        headers={"Accept": "application/json"},
                        allow_lan=allow_lan,
                    )
                    if r_ol.status_code < 400:
                        ids = _extract_ids(r_ol.json())

        if not ids and last_err:
            raise RuntimeError(last_err)
    except Exception as e:  # noqa: BLE001
        clean_err = _sanitize_discover_error(str(e))
        return {
            "ok": False,
            "models": [],
            "used_stored_key": bool(stored_key),
            "warning": f"未能从该接口拉取到模型列表（{clean_err}）。请核对 API 地址、密钥与套餐类型（按量与套餐接口不通用），或直接手动输入模型 ID 添加。",
        }

    uniq: list[str] = []
    seen: set[str] = set()
    for x in ids:
        sx = str(x).strip()
        if sx and sx not in seen:
            seen.add(sx)
            uniq.append(sx)

    if not uniq:
        return {
            "ok": False,
            "models": [],
            "used_stored_key": bool(stored_key),
            "warning": "接口连通了，但未返回公开模型列表（部分平台需手动填写推理接入点 ID 如 ep-… 或部署名称），请直接手动输入模型 ID 添加。",
        }

    return {
        "ok": True,
        "models": [
            {"id": mid, "contextWindow": _infer_model_context_window(mid, 128000)}
            for mid in uniq
        ],
        "used_stored_key": bool(stored_key),
        "warning": "",
    }


def get_routes() -> dict[str, str]:
    ensure_defaults()
    return {r["task"]: r["model_id"] for r in db.q("SELECT * FROM task_routes")}


def set_route(task: str, model_id: str) -> None:
    if task not in TASKS:
        raise ValueError(f"未知任务: {task}")
    if not get_model(model_id):
        raise ValueError(f"模型不存在: {model_id}")
    db.insert("task_routes", {"task": task, "model_id": model_id}, replace=True)


# ------------------------------------------------------------------ LLM 句柄
def make_provider(model: dict) -> Provider:
    cls = PROVIDERS.get(model["provider"])
    if not cls:
        raise ProviderError(f"未知 provider: {model['provider']}")
    return cls(model, get_api_key(model["id"]))


def _privacy_prefs() -> dict:
    try:
        getter = getattr(config, "get_user_prefs", None)
        prefs = getter() if callable(getter) else (db.get_setting("user_preferences", {}) or {})
        priv = prefs.get("privacy") if isinstance(prefs, dict) else {}
        return priv if isinstance(priv, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def is_airgapped_offline() -> bool:
    """用户是否开启了纯断网模式（airgapped_offline，向后兼容 local_only）。"""
    priv = _privacy_prefs()
    return bool(priv.get("airgapped_offline", priv.get("local_only", False)))


def is_local_only_mode() -> bool:
    """用户是否开启了纯断网模式（禁止发送到云端模型与外部发现请求）。"""
    return is_airgapped_offline()


def is_allow_lan_services() -> bool:
    """用户是否显式允许连接本机/局域网模型服务（allow_lan_services / allow_lan_ollama）。"""
    priv = _privacy_prefs()
    return bool(priv.get("allow_lan_services", False) or priv.get("allow_lan_ollama", False))


def is_cloud_model(model: dict | None) -> bool:
    if not model:
        return False
    if str(model.get("provider") or "").lower() == "mock":
        return False
    return not _is_local(model)


def _redact_trace_value(val):
    if val is None:
        return None
    txt = val if isinstance(val, str) else config.dumps(val)
    if _privacy_prefs().get("redact_traces", True):
        import re
        txt = re.sub(r"\bsk-[A-Za-z0-9_-]{6,}\b", "[REDACTED_KEY]", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\b(?:Bearer|Token)\s+[A-Za-z0-9._~+/=-]{6,}\b", "Bearer [REDACTED]", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "[REDACTED_EMAIL]", txt)
        txt = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)", "[REDACTED_PHONE]", txt)
    return txt[:4000]


def record_trace(*, session_id=None, run_id=None, kind="llm", name="", input=None, output=None, model_id=None,
                 usage: Usage | None = None, cost=0.0, latency_ms=0, error=None) -> None:
    u = usage or Usage()
    db.insert("traces", {"id": db.new_id(), "session_id": session_id, "run_id": run_id, "kind": kind, "name": name,
                         "input": _redact_trace_value(input),
                         "output": _redact_trace_value(output),
                         "model_id": model_id, "tokens_in": u.input, "tokens_out": u.output, "tokens_cached": u.cached,
                         "cost": max(0.0, float(cost or 0.0)), "latency_ms": latency_ms,
                         "error": _redact_trace_value(error)[:500] if error is not None else None,
                         "created": db.now()})


def _is_transient_llm_error(exc: Exception) -> bool:
    """判断是否为值得重试/降级的上游瞬态故障（429/5xx/超时/断连），绝不重试 401/403/400。"""
    import asyncio
    import httpx

    if isinstance(exc, (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError, asyncio.TimeoutError, ConnectionError)):
        return True
    msg = str(exc or "").lower()
    if any(code in msg for code in ("http 408", "http 429", "http 500", "http 502", "http 503", "http 504", "http 529")):
        return True
    return any(
        kw in msg
        for kw in ("rate limit", "too many requests", "overloaded", "bad gateway", "service unavailable", "temporarily unavailable", "timed out", "connection reset")
    )


def _fallback_candidate_models(primary_id: str, task: str | None = None) -> list[dict]:
    """按优先级返回可用真实备选模型（绝不自动降级到 mock），最多 2 个。"""
    local_only = is_local_only_mode()
    out: list[dict] = []
    seen = {primary_id, "mock"}
    try:
        custom_fb = db.get_setting("model_fallbacks", {}) or {}
        if isinstance(custom_fb, dict):
            cand_ids = list(custom_fb.get(task or "") or []) + list(custom_fb.get("*") or [])
            for mid in cand_ids:
                if mid and mid not in seen:
                    m = get_model(mid)
                    if m and m.get("enabled", 1) and m.get("provider") != "mock" and (not local_only or not is_cloud_model(m)):
                        seen.add(mid)
                        out.append(m)
    except Exception:  # noqa: BLE001
        pass
    try:
        routes = get_routes()
        for pref_t in ("chat", "tutor", "quiz"):
            mid = routes.get(pref_t)
            if mid and mid not in seen:
                m = get_model(mid)
                if m and m.get("enabled", 1) and m.get("provider") != "mock" and (not local_only or not is_cloud_model(m)):
                    seen.add(mid)
                    out.append(m)
        for m in list_models():
            mid = m.get("id")
            if not mid or mid in seen or not m.get("enabled", 1) or m.get("provider") == "mock":
                continue
            if local_only and is_cloud_model(m):
                continue
            mname = str(m.get("model") or "").lower()
            if "embed" in mname or "rerank" in mname:
                continue
            # 仅选已配置密钥或本地端点（ollama / 127.0.0.1 / localhost）的真实可用模型
            is_local = m.get("provider") == "ollama" or _is_local(m)
            if is_local or get_api_key(mid):
                seen.add(mid)
                out.append(m)
    except Exception:  # noqa: BLE001
        pass
    return out[:2]


class LLM:
    _RETRY_DELAYS: tuple[float, ...] = (0.55, 1.35)

    def __init__(self, model: dict, task: str | None = None):
        self.model = model
        self.task = task
        self.provider = make_provider(model)

    @property
    def id(self) -> str:
        return self.model["id"]

    @property
    def context_window(self) -> int:
        return int(self.model.get("context_window") or 32000)

    def cost(self, u: Usage) -> float:
        pin = float(self.model.get("price_in") or 0)
        pout = float(self.model.get("price_out") or 0)
        cached = max(0, int(u.cached or 0))
        cache_write = max(0, int(getattr(u, "cache_write", 0) or 0))
        uncached = max(0, int(u.input or 0) - cached - cache_write)
        out_t = max(0, int(u.output or 0))
        return max(0.0, (uncached * pin + cached * pin * 0.1 + cache_write * pin * 1.25 + out_t * pout) / 1e6)

    def _req(self, messages, *, system=None, system_dynamic=None, tools=None, temperature=0.7, max_tokens=None,
             json_mode=False, purpose=None, reasoning_effort=None, context_window_override=None, session_id=None,
             model_override: dict | None = None) -> ChatRequest:
        target_model = model_override or self.model
        if isinstance(messages, str):
            messages = [Message("user", messages)]
        if tools and not target_model.get("supports_tools", 1):
            tools = None
        return ChatRequest(messages=list(messages), system=system, system_dynamic=system_dynamic, tools=tools,
                           temperature=temperature, max_tokens=max_tokens, json_mode=json_mode,
                           purpose=purpose or self.task, reasoning_effort=reasoning_effort,
                           context_window_override=context_window_override, session_id=session_id)

    async def stream(self, messages, *, session_id=None, run_id=None, **kw) -> AsyncIterator[dict]:
        import asyncio
        import random

        if is_airgapped_offline() and is_cloud_model(self.model):
            raise ProviderError("已开启纯断网模式（Airgapped Offline），已阻止云端模型请求")
        req = self._req(messages, session_id=session_id, **kw)
        t0 = time.perf_counter()
        text, usage, err = [], Usage(), None
        active_model = self.model
        active_provider = self.provider
        allow_fallback = (
            str(self.model.get("provider") or "").lower() != "mock"
            and (req.purpose or "") != "test"
        )
        candidates: list[tuple[dict, Provider, bool]] = [(self.model, self.provider, False)]
        if allow_fallback:
            for fb_m in _fallback_candidate_models(self.id, self.task):
                try:
                    candidates.append((fb_m, make_provider(fb_m), True))
                except Exception:  # noqa: BLE001
                    continue

        last_exc: Exception | None = None
        try:
            for cand_model, cand_prov, is_fb in candidates:
                cand_req = req if not is_fb else self._req(messages, session_id=session_id, model_override=cand_model, **kw)
                max_attempts = (len(self._RETRY_DELAYS) + 1) if str(cand_model.get("provider") or "").lower() != "mock" else 1
                for attempt in range(max_attempts):
                    emitted_any = False
                    try:
                        if is_fb and attempt == 0:
                            yield {
                                "type": "notice",
                                "message": f"主模型暂时繁忙，已自动切换至备选模型 {cand_model.get('name') or cand_model.get('model')} 继续响应",
                            }
                        active_model = cand_model
                        active_provider = cand_prov
                        async for ev in cand_prov.stream(cand_req):
                            if ev["type"] == "text":
                                if ev.get("delta"):
                                    emitted_any = True
                                text.append(ev["delta"])
                            elif ev["type"] == "tool_call":
                                emitted_any = True
                            elif ev["type"] == "usage":
                                usage = ev["usage"]
                            yield ev
                        last_exc = None
                        return
                    except Exception as e:  # noqa: BLE001
                        last_exc = e
                        # 一旦已吐出正文或工具调用，绝不重复重发以免前端内容重复拼接
                        if emitted_any or not _is_transient_llm_error(e):
                            raise
                        if attempt + 1 < max_attempts:
                            delay = self._RETRY_DELAYS[attempt] * (0.85 + 0.3 * random.random())
                            if delay > 0:
                                await asyncio.sleep(delay)
                            continue
                        # 当前模型重试耗尽，尝试下一个备选模型
                        break
            if last_exc is not None:
                raise last_exc
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {e}".strip(": ")
            raise
        finally:
            _ = active_provider
            record_trace(session_id=session_id, run_id=run_id, kind="llm", name=req.purpose or "chat",
                         input={"messages": len(req.messages), "tools": len(req.tools or []), "effort": req.reasoning_effort},
                         output="".join(text)[:2000], model_id=active_model["id"], usage=usage, cost=self.cost(usage),
                         latency_ms=int((time.perf_counter() - t0) * 1000), error=err)

    async def complete(self, messages, *, session_id=None, run_id=None, keep_thinking: bool = False, **kw) -> ChatResult:
        import asyncio
        import random

        if is_airgapped_offline() and is_cloud_model(self.model):
            raise ProviderError("已开启纯断网模式（Airgapped Offline），已阻止云端模型请求")
        req = self._req(messages, session_id=session_id, **kw)
        t0 = time.perf_counter()
        allow_fallback = (
            str(self.model.get("provider") or "").lower() != "mock"
            and (req.purpose or "") != "test"
        )
        candidates: list[tuple[dict, Provider, bool]] = [(self.model, self.provider, False)]
        if allow_fallback:
            for fb_m in _fallback_candidate_models(self.id, self.task):
                try:
                    candidates.append((fb_m, make_provider(fb_m), True))
                except Exception:  # noqa: BLE001
                    continue

        last_exc: Exception | None = None
        used_model = self.model
        res: ChatResult | None = None
        for cand_model, cand_prov, is_fb in candidates:
            cand_req = req if not is_fb else self._req(messages, session_id=session_id, model_override=cand_model, **kw)
            max_attempts = (len(self._RETRY_DELAYS) + 1) if str(cand_model.get("provider") or "").lower() != "mock" else 1
            for attempt in range(max_attempts):
                try:
                    used_model = cand_model
                    res = await cand_prov.complete(cand_req)
                    last_exc = None
                    break
                except Exception as e:  # noqa: BLE001
                    last_exc = e
                    if not _is_transient_llm_error(e):
                        err_txt = f"{type(e).__name__}: {e}".strip(": ")
                        record_trace(session_id=session_id, run_id=run_id, name=req.purpose or "complete", model_id=used_model["id"],
                                     error=err_txt, latency_ms=int((time.perf_counter() - t0) * 1000))
                        raise
                    if attempt + 1 < max_attempts:
                        delay = self._RETRY_DELAYS[attempt] * (0.85 + 0.3 * random.random())
                        if delay > 0:
                            await asyncio.sleep(delay)
                        continue
            if res is not None:
                break
        if res is None:
            e = last_exc or ProviderError("模型调用失败")
            err_txt = f"{type(e).__name__}: {e}".strip(": ")
            record_trace(session_id=session_id, run_id=run_id, name=req.purpose or "complete", model_id=used_model["id"],
                         error=err_txt, latency_ms=int((time.perf_counter() - t0) * 1000))
            raise e
        if not keep_thinking and res.text:
            res.text = strip_thinking(res.text)
        record_trace(session_id=session_id, run_id=run_id, kind="llm", name=req.purpose or "complete",
                     input={"messages": len(req.messages)}, output=res.text[:2000], model_id=used_model["id"],
                     usage=res.usage, cost=self.cost(res.usage), latency_ms=int((time.perf_counter() - t0) * 1000))
        return res

    async def text(self, prompt, **kw) -> str:
        return strip_thinking((await self.complete(prompt, **kw)).text)

    async def json(self, prompt, *, default=None, retries: int = 1, **kw):
        """请求 JSON 输出并解析；失败时重试，仍失败返回 default。"""
        kw.setdefault("temperature", 0.2)
        last = ""
        for _ in range(retries + 1):
            res = await self.complete(prompt, json_mode=True, **kw)
            last = res.text
            data = parse_json(res.text)
            if data is not None:
                return data
        return default if default is not None else {"_raw": last}

    async def embed(self, texts: list[str]) -> list[np.ndarray]:
        if not texts:
            return []
        if is_airgapped_offline() and is_cloud_model(self.model):
            raise ProviderError("已开启纯断网模式（Airgapped Offline），已阻止云端向量请求")
        t0 = time.perf_counter()
        vecs = await self.provider.embed(texts)
        record_trace(kind="embed", name="embed", input={"n": len(texts)}, model_id=self.id,
                     latency_ms=int((time.perf_counter() - t0) * 1000))
        return [np.asarray(v, dtype=np.float32) for v in vecs]

    async def rerank(self, query: str, documents: list[str], *, top_n: int | None = None) -> list[dict]:
        """调用标准 Cross-Encoder Reranker 接口（兼容 SiliconFlow / Jina / Cohere / vLLM / DashScope / TEI）。

        返回 `[{"index": int, "score": float(0..10), "raw_score": float}]`，失败时抛 ProviderError。
        """
        if not documents:
            return []
        if self.model.get("provider") == "mock" or self.id == "mock":
            raise ProviderError("mock 模型不支持独立 Rerank API")
        if is_airgapped_offline() and is_cloud_model(self.model):
            raise ProviderError("已开启纯断网模式（Airgapped Offline），已阻止云端重排请求")
        import httpx

        base = (self.model.get("base_url") or "").strip().rstrip("/")
        if not base:
            raise ProviderError("Rerank 模型未配置 base_url")
        err_url = _validate_discover_url(base)
        if err_url:
            raise ProviderError(f"Rerank 地址被安全策略拦截：{err_url}")
        endpoint = base if base.lower().endswith("/rerank") else f"{base}/rerank"
        headers = {"Content-Type": "application/json"}
        api_key = get_api_key(self.id) or ""
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload: dict = {
            "model": self.model.get("model") or "",
            "query": query,
            "documents": documents,
        }
        if top_n is not None and top_n > 0:
            payload["top_n"] = min(int(top_n), len(documents))
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=8.0), follow_redirects=False) as client:
                r = await client.post(endpoint, headers=headers, json=payload)
                if r.status_code in (301, 302, 303, 307, 308):
                    raise ProviderError(f"Rerank 重定向被安全策略拒绝: HTTP {r.status_code}")
                if r.status_code >= 400:
                    raise ProviderError(f"Rerank HTTP {r.status_code}: {r.text[:240]}")
                data = r.json()
        except ProviderError as e:
            record_trace(kind="rerank", name="rerank", input={"n": len(documents)}, model_id=self.id,
                         error=str(e), latency_ms=int((time.perf_counter() - t0) * 1000))
            raise
        except Exception as e:  # noqa: BLE001
            record_trace(kind="rerank", name="rerank", input={"n": len(documents)}, model_id=self.id,
                         error=str(e), latency_ms=int((time.perf_counter() - t0) * 1000))
            raise ProviderError(f"Rerank 调用失败: {e}") from e

        raw_items = None
        if isinstance(data, list):
            raw_items = data
        elif isinstance(data, dict):
            raw_items = data.get("results") or (data.get("output") or {}).get("results") or data.get("data")
        if not isinstance(raw_items, list):
            raise ProviderError("Rerank 接口返回格式异常")

        out: list[dict] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            try:
                idx = int(item.get("index"))
                raw_sc = float(item.get("relevance_score", item.get("score")))
            except (TypeError, ValueError):
                continue
            if 0 <= idx < len(documents):
                norm10 = raw_sc * 10.0 if 0.0 <= raw_sc <= 1.0 else raw_sc
                out.append({"index": idx, "score": round(max(0.0, min(10.0, norm10)), 4), "raw_score": raw_sc})
        record_trace(kind="rerank", name="rerank", input={"n": len(documents)},
                     output=f"scored={len(out)}", model_id=self.id,
                     latency_ms=int((time.perf_counter() - t0) * 1000))
        return out


def _fallback_real_model(routes: dict[str, str]) -> dict | None:
    """当辅助文本任务（如总结笔记/抽取概念/命名/核查）仍指向 mock 但用户已配置并启用真实对话模型时，自动继承真实模型。"""
    for pref_task in ("chat", "tutor", "quiz"):
        mid = routes.get(pref_task)
        if mid and mid != "mock":
            m = get_model(mid)
            if m and m.get("enabled", 1) and m.get("provider") != "mock":
                return m
    for m in list_models():
        if m.get("id") != "mock" and m.get("enabled", 1) and m.get("provider") != "mock":
            mname = str(m.get("model") or "").lower()
            if "embed" not in mname and "rerank" not in mname:
                return m
    return None


# 自动继承真实对话模型的用户可见质量任务（filter / memory / embed 保持本地极速，不拖慢每轮对话）
_REAL_MODEL_FALLBACK_TASKS = frozenset({"chat", "tutor", "quiz", "summarize", "extract", "title", "verify"})
_AUX_BG_TASKS = frozenset({"summarize", "extract", "title", "verify", "filter", "rerank"})


def get_budget_status() -> dict:
    """汇总今日 AI 模型消耗与用户预算防护状态（按统一逻辑日 rollover_hour 计算）。"""
    from datetime import timedelta

    hs = db.get_setting("harness", {}) or {}
    if not isinstance(hs, dict):
        hs = {}
    daily_usd_limit = max(0.0, float(hs.get("daily_usd_limit") or 0.0))
    daily_call_limit = max(0, int(hs.get("daily_call_limit") or 0))
    aux_use_paid = bool(hs.get("aux_use_paid_model", True))

    start_utc, end_utc = config.logical_day_bounds_utc()
    pad_since = (start_utc - timedelta(days=1)).isoformat(timespec="seconds")
    pad_until = (end_utc + timedelta(days=1)).isoformat(timespec="seconds")
    raw_rows = db.q(
        "SELECT name, tokens_in, tokens_out, tokens_cached, cost, created "
        "FROM traces WHERE kind='llm' AND created >= ? AND created <= ?",
        (pad_since, pad_until),
    )

    today_calls = 0
    aux_calls = 0
    today_tin = 0
    today_tout = 0
    today_tcached = 0
    today_cost_raw = 0.0
    today_aux_cost_raw = 0.0
    _interactive_names = {"chat", "tutor", "feynman", "quiz", "reading", "test"}

    for r in raw_rows:
        dt_utc = config.parse_utc_dt(r.get("created"))
        if dt_utc is None or not (start_utc <= dt_utc < end_utc):
            continue
        today_calls += 1
        today_tin += int(r.get("tokens_in") or 0)
        today_tout += int(r.get("tokens_out") or 0)
        today_tcached += int(r.get("tokens_cached") or 0)
        c_val = float(r.get("cost") or 0.0)
        today_cost_raw += c_val
        if str(r.get("name") or "") not in _interactive_names:
            aux_calls += 1
            today_aux_cost_raw += c_val

    today_cost = round(max(0.0, today_cost_raw), 6)
    usd_exceeded = bool(daily_usd_limit > 0 and today_cost >= daily_usd_limit)
    calls_exceeded = bool(daily_call_limit > 0 and aux_calls >= daily_call_limit)
    return {
        "today_calls": today_calls,
        "today_aux_calls": aux_calls,
        "today_chat_calls": max(0, today_calls - aux_calls),
        "today_tin": today_tin,
        "today_tout": today_tout,
        "today_tcached": today_tcached,
        "today_cost": today_cost,
        "today_aux_cost": round(max(0.0, today_aux_cost_raw), 6),
        "daily_usd_limit": daily_usd_limit,
        "daily_call_limit": daily_call_limit,
        "aux_use_paid_model": aux_use_paid,
        "usd_exceeded": usd_exceeded,
        "calls_exceeded": calls_exceeded,
        "bg_throttled": usd_exceeded or calls_exceeded,
    }


def llm_for(task: str) -> LLM:
    routes = get_routes()
    route_id = routes.get(task) or "mock"
    model = get_model(route_id) or get_model("mock")
    if not model.get("enabled", 1):
        model = get_model("mock")
    # 隐私设置“仅本地模式”：禁止路由到任何云端模型，优先选本地推理模型，否则退回本地模拟模型
    if is_local_only_mode():
        if is_cloud_model(model):
            local_cand = next(
                (m for m in list_models() if m.get("enabled", 1) and m.get("id") != "mock" and not is_cloud_model(m)),
                None,
            )
            model = local_cand or get_model("mock")
        return LLM(model, task)
    # 预算防护：若后台辅助任务被用户关闭付费借用或已触发今日预算/调用熔断，则保持轻量本地/模拟模型，不静默消耗主对话额度
    is_aux = task in _AUX_BG_TASKS
    budget = get_budget_status() if is_aux else None
    if is_aux and budget and budget["bg_throttled"] and is_cloud_model(model):
        model = get_model("mock")
        return LLM(model, task)
    # 笔记生成/重排、概念关联抽取、自动命名、事实核查与对话类任务若仍指向默认 mock，
    # 自动沿用用户已启用的真实对话模型，避免“对话走真模型、生成笔记却退回假模板”；
    # filter / memory / embed 保持轻量快速，避免每轮对话前额外串行请求拖慢首字延迟。
    if task in _REAL_MODEL_FALLBACK_TASKS and (model.get("id") == "mock" or model.get("provider") == "mock"):
        if not (is_aux and budget and (not budget["aux_use_paid_model"] or budget["bg_throttled"])):
            real_m = _fallback_real_model(routes)
            if real_m is not None:
                model = real_m
    return LLM(model, task)


def llm_by_id(model_id: str | None, task: str = "chat") -> LLM:
    if model_id:
        m = get_model(model_id)
        if m:
            if is_local_only_mode() and is_cloud_model(m):
                return llm_for(task)
            return LLM(m, task)
    return llm_for(task)


async def embed_texts(texts: list[str]) -> list[np.ndarray]:
    """统一的嵌入入口（走 embed 路由；失败时退回离线嵌入，保证可用）。"""
    try:
        return await llm_for("embed").embed(texts)
    except Exception:
        from .mock import mock_embed
        return [np.asarray(mock_embed(t), dtype=np.float32) for t in texts]


async def test_model(model_id: str) -> dict:
    raw_m = get_model(model_id)
    if raw_m and is_airgapped_offline() and is_cloud_model(raw_m):
        return {"ok": False, "error": "已开启纯断网模式（Airgapped Offline），已阻止测试云端模型"}
    llm = llm_by_id(model_id)
    t0 = time.perf_counter()
    try:
        m_low = (llm.model.get("model") or "").lower()
        if llm.task == "embed" or "embed" in m_low:
            v = await llm.embed(["测试"])
            return {"ok": True, "latency_ms": int((time.perf_counter() - t0) * 1000), "dim": int(len(v[0]))}
        if llm.task == "rerank" or "rerank" in m_low:
            rr = await llm.rerank("什么是快速排序？", ["快速排序采用分治策略，平均复杂度 O(n log n)。", "今天天气不错。"])
            return {"ok": True, "latency_ms": int((time.perf_counter() - t0) * 1000), "scored": len(rr)}
        r = await llm.complete([Message("user", "只回复两个字：你好")], max_tokens=128, purpose="test")
        return {"ok": True, "latency_ms": int((time.perf_counter() - t0) * 1000), "reply": r.text[:50]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:300]}


async def rerank_documents(query: str, documents: list[str], *, top_n: int | None = None) -> list[dict] | None:
    """若用户配置了独立 Reranker 模型（非 mock 且未被仅本地/预算熔断），调用 Cross-Encoder 接口重排；否则返回 None。"""
    if not documents:
        return []
    llm = llm_for("rerank")
    if llm.id == "mock" or llm.model.get("provider") == "mock":
        return None
    return await llm.rerank(query, documents, top_n=top_n)


__all__ = ["LLM", "llm_for", "llm_by_id", "embed_texts", "rerank_documents", "TASKS", "PRESETS", "ensure_defaults",
           "Message", "ToolSpec", "ChatRequest", "record_trace"]
