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
import logging
import os
import tempfile
import threading
import time
from typing import AsyncIterator

import numpy as np

from .. import config, db, net_guard
from ..errors import AppError, DomainOSError, DomainRuntimeError, DomainValueError
from ..util import count_tokens, parse_json, strip_thinking
from .anthropic import AnthropicProvider
from .base import BudgetExceededError, ChatRequest, ChatResult, Message, Provider, ProviderError, ToolSpec, Usage
from .mock import MockProvider
from .openai_compat import OpenAICompatProvider

log = logging.getLogger("kw.providers")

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
    {"name": "阿里云百炼（按量）", "provider": "openai", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "console_url": "https://bailian.console.aliyun.com/", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "阿里云百炼 Token Plan", "provider": "openai", "base_url": "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1", "console_url": "https://bailian.console.aliyun.com/", "model": "", "context_window": 128000, "billing_mode": "subscription"},
    {"name": "千问 AI 平台（按量）", "provider": "openai", "base_url": "https://maas.qianwenaiapi.com/compatible-mode/v1", "console_url": "https://platform.qianwenai.com/home/api-keys", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "千问 AI 平台 Token Plan", "provider": "openai", "base_url": "https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1", "console_url": "https://platform.qianwenai.com/home/api-keys", "model": "", "context_window": 128000, "billing_mode": "subscription"},
    {"name": "DeepSeek", "provider": "openai", "base_url": "https://api.deepseek.com/v1", "console_url": "https://platform.deepseek.com/api_keys", "model": "", "context_window": 64000, "billing_mode": "payg"},
    {"name": "硅基流动 SiliconFlow", "provider": "openai", "base_url": "https://api.siliconflow.cn/v1", "console_url": "https://cloud.siliconflow.cn/account/ak", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "智谱开放平台（按量）", "provider": "openai", "base_url": "https://open.bigmodel.cn/api/paas/v4", "console_url": "https://open.bigmodel.cn/usercenter/apikeys", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "智谱 Coding Plan", "provider": "openai", "base_url": "https://open.bigmodel.cn/api/coding/paas/v4", "console_url": "https://open.bigmodel.cn/usercenter/apikeys", "model": "", "context_window": 128000, "billing_mode": "subscription"},
    {"name": "Kimi / Moonshot", "provider": "openai", "base_url": "https://api.moonshot.cn/v1", "console_url": "https://platform.moonshot.cn/console/api-keys", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "火山方舟 / 豆包", "provider": "openai", "base_url": "https://ark.cn-beijing.volces.com/api/v3", "console_url": "https://console.volcengine.com/ark", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "腾讯混元 Hunyuan", "provider": "openai", "base_url": "https://api.hunyuan.cloud.tencent.com/v1", "console_url": "https://console.cloud.tencent.com/tokenhub", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "MiniMax 开放平台", "provider": "openai", "base_url": "https://api.minimaxi.com/v1", "console_url": "https://platform.minimaxi.com/", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "阶跃星辰 StepFun", "provider": "openai", "base_url": "https://api.stepfun.com/v1", "console_url": "https://platform.stepfun.com/interface-key", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "OpenAI / ChatGPT API", "provider": "openai", "base_url": "https://api.openai.com/v1", "console_url": "https://platform.openai.com/api-keys", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "Anthropic / Claude（原生）", "provider": "anthropic", "base_url": "https://api.anthropic.com", "console_url": "https://console.anthropic.com/settings/keys", "model": "", "context_window": 200000, "supports_cache": 1, "billing_mode": "payg"},
    {"name": "Google AI Studio / Gemini", "provider": "openai", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "console_url": "https://aistudio.google.com/apikey", "model": "", "context_window": 1000000, "billing_mode": "payg"},
    {"name": "OpenRouter", "provider": "openai", "base_url": "https://openrouter.ai/api/v1", "console_url": "https://openrouter.ai/settings/keys", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "Azure OpenAI", "provider": "openai", "base_url": "https://{resource}.openai.azure.com/openai/v1", "console_url": "https://ai.azure.com/", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "Groq", "provider": "openai", "base_url": "https://api.groq.com/openai/v1", "console_url": "https://console.groq.com/keys", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "Together AI", "provider": "openai", "base_url": "https://api.together.xyz/v1", "console_url": "https://api.together.xyz/settings/api-keys", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "Fireworks AI", "provider": "openai", "base_url": "https://api.fireworks.ai/inference/v1", "console_url": "https://fireworks.ai/account/api-keys", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "Mistral AI", "provider": "openai", "base_url": "https://api.mistral.ai/v1", "console_url": "https://console.mistral.ai/api-keys", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "xAI (Grok)", "provider": "openai", "base_url": "https://api.x.ai/v1", "console_url": "https://console.x.ai/", "model": "", "context_window": 128000, "billing_mode": "payg"},
    {"name": "Ollama（本机默认 :11434）", "provider": "openai", "base_url": "http://localhost:11434/v1", "console_url": "https://ollama.com/", "model": "", "context_window": 32000, "billing_mode": "local"},
    {"name": "LM Studio（本机默认 :1234）", "provider": "openai", "base_url": "http://localhost:1234/v1", "console_url": "https://lmstudio.ai/", "model": "", "context_window": 32000, "billing_mode": "local"},
    {"name": "llama.cpp Server（本机默认 :8080）", "provider": "openai", "base_url": "http://localhost:8080/v1", "console_url": "https://github.com/ggml-org/llama.cpp", "model": "", "context_window": 32000, "billing_mode": "local"},
    {"name": "vLLM（本机默认 :8000）", "provider": "openai", "base_url": "http://localhost:8000/v1", "console_url": "https://docs.vllm.ai/", "model": "", "context_window": 32000, "billing_mode": "local"},
    {"name": "SGLang（本机默认 :30000）", "provider": "openai", "base_url": "http://localhost:30000/v1", "console_url": "https://docs.sglang.ai/", "model": "", "context_window": 32000, "billing_mode": "local"},
    {"name": "自定义本地 / 局域网模型服务（OpenAI 兼容）", "provider": "openai", "base_url": "http://localhost:8080/v1", "console_url": "", "model": "", "context_window": 32000, "billing_mode": "local"},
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


def cleanup_and_normalize_models(
    *,
    _defer_key_writes: list[tuple[str, str | None]] | None = None,
) -> None:
    """自动清理历史重复注册项、移除冗余 Token Plan / 主力 / 极速 / 轻量标签，并安全合并相同 (provider, base_url, model) 的重复模型。"""
    local_deferred: list[tuple[str, str | None]] = []
    with db.tx():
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
                        if _defer_key_writes is not None:
                            _defer_key_writes.append((keeper["id"], dk))
                        else:
                            local_deferred.append((keeper["id"], dk))
                        break
            # 若重复项里有用户改过的不含默认前缀的名字，也保留更干净的名称
            for d in ordered[1:]:
                did = d["id"]
                db.exec("UPDATE task_routes SET model_id=? WHERE model_id=?", (keeper["id"], did))
                db.exec("UPDATE sessions SET model_id=? WHERE model_id=?", (keeper["id"], did))
                db.exec("DELETE FROM models WHERE id=?", (did,))
    for kid, kval in local_deferred:
        set_api_key(kid, kval)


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


# ------------------------------------------------------------------ API Key（已下沉至 providers/secrets.py，保留全量兼容出口与 monkeypatch 接缝）
from . import budget as _budget_mod, secrets as _secrets_mod

_SERVICE = _secrets_mod._SERVICE
_SECRET_LOCK = _secrets_mod._SECRET_LOCK
_EPHEMERAL_SECRETS = _secrets_mod._EPHEMERAL_SECRETS
_CRYPTPROTECT_UI_FORBIDDEN = _secrets_mod._CRYPTPROTECT_UI_FORBIDDEN
_secrets_file = _secrets_mod._secrets_file
_dpapi_secrets_file = _secrets_mod._dpapi_secrets_file
_use_ephemeral_secrets = _secrets_mod._use_ephemeral_secrets
_keyring_is_usable = _secrets_mod._keyring_is_usable
_dpapi_protect = _secrets_mod._dpapi_protect
_dpapi_unprotect = _secrets_mod._dpapi_unprotect
_read_dpapi_map = _secrets_mod._read_dpapi_map
_write_dpapi_map = _secrets_mod._write_dpapi_map
_store_secret_no_migrate = _secrets_mod._store_secret_no_migrate
get_secret_storage_status = _secrets_mod.get_secret_storage_status
invalidate_dpapi_cache = _secrets_mod.invalidate_dpapi_cache


def _migrate_legacy_secrets() -> None:
    _secrets_mod._migrate_legacy_secrets(store_fn=_store_secret_no_migrate)


def set_api_key(model_id: str, key: str | None) -> str:
    """存入系统钥匙串或 Windows DPAPI 加密库（测试模式下使用隔离内存），绝不写明文 secrets.json。"""
    with _SECRET_LOCK:
        _migrate_legacy_secrets()
        return _store_secret_no_migrate(model_id, key)


def get_api_key(model_id: str) -> str | None:
    with _SECRET_LOCK:
        _migrate_legacy_secrets()
        return _secrets_mod.get_api_key(model_id)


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


def _read_health_cache() -> dict[str, dict]:
    raw = db.get_setting("model_health_cache", {}) or {}
    return raw if isinstance(raw, dict) else {}


def _save_health_entry(model_id: str, entry: dict) -> None:
    if not model_id:
        return
    cache = dict(_read_health_cache())
    sanitized = {
        "ok": entry.get("ok"),
        "status": str(entry.get("status") or ""),
        "http_status": entry.get("http_status"),
        "auth_invalid": bool(entry.get("auth_invalid")),
        "latency_ms": entry.get("latency_ms"),
        "error": _sanitize_discover_error(entry.get("error") or "") if entry.get("error") else "",
        "checked_at": str(entry.get("checked_at") or db.now()),
    }
    cache[model_id] = sanitized
    db.set_setting("model_health_cache", cache)


def _clear_health_entry(model_id: str) -> None:
    if not model_id:
        return
    cache = dict(_read_health_cache())
    if model_id in cache:
        cache.pop(model_id, None)
        db.set_setting("model_health_cache", cache)


_LOCAL_INFERENCE_PORTS: frozenset[int] = frozenset({11434, 1234, 8080, 8000, 30000})


def is_local_model(model: dict | None) -> bool:
    """判断模型是否为本机/局域网端侧推理服务（Ollama / LM Studio / llama.cpp / vLLM / SGLang / 回环地址 / 显式 local）。"""
    if not model:
        return False
    if model.get("id") == "mock" or str(model.get("provider") or "").lower() == "mock":
        return False
    if str(model.get("provider") or "").lower() == "ollama":
        return True
    if _is_local(model):
        return True
    top_bm = str(model.get("billing_mode") or "").strip().lower()
    if top_bm == "local":
        return True
    ex = model.get("extra")
    if isinstance(ex, str):
        ex = config.loads(ex, {}) or {}
    if isinstance(ex, dict):
        bm = str(ex.get("billing_mode") or ex.get("billing_track") or "").strip().lower()
        if bm == "local" or ex.get("is_local") or ex.get("isOnDevice") or ex.get("provider_id") == "ondevice_gguf":
            return True
    raw_base = str(model.get("base_url") or "").strip()
    if raw_base:
        base_u = raw_base.lower()
        if ":11434" in base_u:
            return True
        from urllib.parse import urlsplit
        try:
            norm_u = raw_base if "://" in raw_base else f"http://{raw_base}"
            sp = urlsplit(norm_u)
            port = sp.port
            if port in _LOCAL_INFERENCE_PORTS and _is_lan_or_local_url(norm_u):
                return True
        except ValueError:
            log.debug("Ignoring malformed port while checking local inference URL: %s", raw_base)
    return False


_SUBSCRIPTION_HINT_TOKENS = (
    "token-plan",
    "token_plan",
    "token plan",
    "/api/coding/",
    "coding plan",
    "coding_plan",
    "zhipu_coding",
    "bailian_token_plan",
    "qianwen_token_plan",
    "包月",
    "套餐",
    "subscription",
)


def infer_model_billing_mode(model: dict | None) -> str:
    """推断模型计费模式：subscription | payg | free | local。"""
    if not model:
        return "free"
    if model.get("id") == "mock" or str(model.get("provider") or "").lower() == "mock":
        return "free"
    ex = model.get("extra")
    if isinstance(ex, str):
        ex = config.loads(ex, {}) or {}
    if isinstance(ex, dict):
        explicit = str(ex.get("billing_mode") or ex.get("billing_track") or "").strip().lower()
        if explicit in ("subscription", "payg", "free", "local"):
            return explicit
        if explicit == "quota":
            return "subscription"
    if is_local_model(model):
        return "local"
    sig_parts = [
        str(model.get("base_url") or ""),
        str(model.get("name") or ""),
        str(ex.get("provider_id") or "") if isinstance(ex, dict) else "",
        str(ex.get("provider_label") or "") if isinstance(ex, dict) else "",
        str(ex.get("plan_note") or ex.get("planNote") or "") if isinstance(ex, dict) else "",
    ]
    sig = " ".join(sig_parts).lower()
    if any(tok in sig for tok in _SUBSCRIPTION_HINT_TOKENS):
        return "subscription"
    if ":free" in str(model.get("model") or "").lower():
        return "free"
    return "payg"


def model_billing_track(model: dict | None) -> str:
    """将模型计费模式映射为预算双轨：quota（包月/免费/本地配额轨）或 payg（按量参考价目轨）。"""
    mode = infer_model_billing_mode(model)
    return "payg" if mode == "payg" else "quota"


def is_demo_mode(routes: dict[str, str] | None = None) -> bool:
    """判断系统当前是否处于离线演示模式（主对话与导师路由均为内置 mock）。"""
    r = routes if routes is not None else get_routes()
    chat_mid = str(r.get("chat") or "mock")
    tutor_mid = str(r.get("tutor") or "mock")
    if chat_mid != "mock":
        m = get_model(chat_mid)
        if m and m.get("enabled", 1) and str(m.get("provider") or "").lower() != "mock":
            return False
    if tutor_mid != "mock":
        m = get_model(tutor_mid)
        if m and m.get("enabled", 1) and str(m.get("provider") or "").lower() != "mock":
            return False
    return True


def list_models() -> list[dict]:
    rows = db.q("SELECT * FROM models ORDER BY created")
    backend = get_secret_storage_status()["backend"]
    health_cache = _read_health_cache()
    for r in rows:
        r["extra"] = config.loads(r.get("extra"), {})
        is_loc = is_local_model(r)
        r["has_key"] = r["provider"] == "mock" or bool(get_api_key(r["id"])) or is_loc
        r["supports_cache"] = _infer_supports_cache(r)
        r["key_storage"] = backend
        r["is_local"] = is_loc
        r["billing_mode"] = infer_model_billing_mode(r)
        r["billing_track"] = model_billing_track(r)
        if r["id"] in health_cache:
            r["health"] = health_cache[r["id"]]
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
        return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0", "localhost.localdomain") or host.endswith(".localhost")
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
    m = str(model_id or "").lower().strip()
    if not m:
        return max(4096, int(fallback or 128000))
    if m == "mock" or m.startswith("mock-"):
        return 32000
    # 1) 显式容量后缀优先（如 -1m / -2m / -8k / -32k / -128k / -256k）
    mm = re.search(r"(?:^|[-_/:])(\d{1,2})m(?=$|[-_/:])", m)
    if mm:
        return min(2000000, max(1000000, int(mm.group(1)) * 1000000))
    km = re.search(r"(?:^|[-_/:])(\d{1,4})k(?=$|[-_/:])", m)
    if km:
        return max(4096, int(km.group(1)) * 1000)
    # 2) 主流模型家族真实上下文窗口（仅在上游 /models 未声明时作为兜底推断）
    if "gemini-1.5-pro" in m:
        return 2000000
    if "gemini" in m:
        return 1000000
    if "claude" in m:
        return 200000
    if "gpt-4.1" in m:
        return 1000000
    if re.search(r"(?:^|[-_/:])gpt-5", m):
        return 400000
    if re.search(r"(?:^|[-_/:])o[134](?:$|[-_/:])", m):
        return 200000
    if "gpt-4o" in m or "gpt-4-turbo" in m:
        return 128000
    if "gpt-3.5" in m:
        return 16000
    if re.search(r"(?:^|[-_/:])gpt-4(?:$|[-_/:])", m):
        return 8192
    if "qwen-long" in m or "glm-4-long" in m or "minimax-m1" in m or "minimax-01" in m:
        return 1000000
    if "kimi-k2" in m or "qwen3-coder" in m or "qwen3-max" in m or "grok-4" in m or "doubao-seed" in m:
        return 256000
    if re.search(r"(?:^|[-_/:])glm-5(?:$|[-_/:.])", m) or "minimax" in m:
        return 200000
    if "deepseek" in m:
        return 64000
    if re.search(r"llama[-_]?3(?:\.0)?(?:$|[-_/:])", m):
        return 8192
    if re.search(r"(?:^|[-_/:])(?:0\.5b|1\.5b|1\.7b|2b|3b)(?:$|[-_/:])|gguf", m):
        return 16000
    if re.search(r"(?:^|[-_/:])(?:4b|7b|8b|9b)(?:$|[-_/:])", m) and not re.search(r"gpt|claude|gemini", m):
        return 32000
    return max(4096, int(fallback or 128000))


def _extract_upstream_context_window(item: dict[str, Any]) -> int | None:
    """从上游 /models 条目中提取真实声明的上下文长度（OpenRouter / Gemini / vLLM / SiliconFlow / Ollama 等）。"""
    cands = [
        item.get("context_length"),
        item.get("context_window"),
        item.get("contextWindow"),
        item.get("max_context_length"),
        item.get("max_model_len"),
        item.get("max_input_tokens"),
        item.get("inputTokenLimit"),
        item.get("input_token_limit"),
    ]
    top_prov = item.get("top_provider")
    if isinstance(top_prov, dict):
        cands.append(top_prov.get("context_length"))
    arch = item.get("architecture")
    if isinstance(arch, dict):
        cands.append(arch.get("context_length"))
    for raw in cands:
        try:
            v = int(raw)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        if 2048 <= v <= 10000000:
            return v
    return None


def _sanitize_discover_error(raw: str, *, extra_secrets: list[str] | None = None) -> str:
    import re
    s = str(raw or "").strip()
    for sec in extra_secrets or ():
        tok = str(sec or "").strip()
        if len(tok) >= 6:
            s = s.replace(tok, "[REDACTED_KEY]")
    s = re.sub(r"\bsk-[A-Za-z0-9_-]{6,}\b", "[REDACTED_KEY]", s, flags=re.IGNORECASE)
    s = re.sub(r"\bAIza[0-9A-Za-z_-]{16,}\b", "[REDACTED_KEY]", s)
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


_METADATA_HOSTNAMES = frozenset({
    "169.254.169.254",
    "metadata.google.internal",
    "metadata",
    "metadata.azure.internal",
    "100.100.100.200",
})


class _SSRFBlockedError(ProviderError):
    """SSRF / 断网安全策略拦截异常（直接中断发现循环，不继续重试其余候选路径）。"""


_DISCOVER_WARNING_TEXT: dict[str, str] = {
    "ERR_PROVIDER_URL_INVALID": "API 地址格式无效",
    "ERR_PROVIDER_URL_SCHEME_INVALID": "仅允许 http:// 或 https:// 协议的有效 API 地址",
    "ERR_PROVIDER_URL_HOST_INVALID": "API 主机名格式无效",
    "ERR_PROVIDER_SSRF_METADATA": "拒绝访问云元数据或链路本地地址",
    "ERR_PROVIDER_SSRF_RESERVED_IP": "拒绝访问保留、未指定或组播网段地址",
    "ERR_PROVIDER_SSRF_CGNAT": "拒绝访问 CGNAT（100.64.0.0/10）保留网段地址",
    "ERR_PROVIDER_SSRF_LOOPBACK": "未开启局域网/本地模型服务放行，已拦截本机回环地址",
    "ERR_PROVIDER_SSRF_PRIVATE_IP": "未开启局域网/本地模型服务放行，已拦截内网或非公网地址",
    "ERR_PROVIDER_SSRF_RESTRICTED_IP": "拒绝访问受限特殊网段地址",
    "ERR_PROVIDER_SSRF_LAN_DOMAIN": "未开启局域网/本地模型服务放行，已拦截局域网域名",
    "ERR_SSRF_DNS_FAILED": "域名解析失败，已按 Fail-Closed 安全策略拒绝请求",
    "ERR_SSRF_DNS_EMPTY": "域名未返回有效 IP 地址，已按安全策略拒绝请求",
    "ERR_SSRF_BLOCKED_IP": "域名解析返回无效 IP 地址，已拒绝请求",
}


def _sanitize_error_params(val: Any, *, extra_secrets: list[str] | None = None) -> Any:
    if isinstance(val, str):
        return _sanitize_discover_error(val, extra_secrets=extra_secrets)
    if isinstance(val, dict):
        return {k: _sanitize_error_params(v, extra_secrets=extra_secrets) for k, v in val.items()}
    if isinstance(val, list):
        return [_sanitize_error_params(v, extra_secrets=extra_secrets) for v in val]
    if isinstance(val, tuple):
        return tuple(_sanitize_error_params(v, extra_secrets=extra_secrets) for v in val)
    return val


def _effective_base_url(base_url: str | None, provider: str | None = "openai") -> str:
    """Resolve provider default base_url when base_url is empty so origin checks stay accurate."""
    raw = str(base_url or "").strip()
    if raw:
        return raw
    prov_low = str(provider or "openai").strip().lower()
    if prov_low == "mock":
        return ""
    if prov_low == "anthropic":
        return "https://api.anthropic.com"
    if prov_low == "ollama":
        return "http://127.0.0.1:11434/v1"
    return "https://api.openai.com/v1"


def _is_lan_or_local_url(clean_base: str) -> bool:
    import ipaddress
    from urllib.parse import urlsplit
    if _is_local_url(clean_base):
        return True
    try:
        sp = urlsplit(clean_base)
        host = (sp.hostname or "").strip().lower().rstrip(".")
        if not host or host.endswith(".internal"):
            return False
        if host.endswith((".local", ".lan", ".home")):
            return True
        ip = ipaddress.ip_address(host)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return bool((ip.is_loopback or ip.is_private) and not ip.is_link_local and not ip.is_multicast)
    except Exception:  # noqa: BLE001
        return False


def _validate_discover_url_code(clean_base: str, *, allow_lan: bool | None = None) -> tuple[str | None, dict]:
    """统一委托 net_guard.validate_outbound_url_detail 执行 Fail-Closed SSRF 校验（无条件阻断 *.internal/元数据/CGNAT）。"""
    import ipaddress

    if allow_lan is None:
        allow_lan = is_allow_lan_services()
    ok, code, params = net_guard.validate_outbound_url_detail(
        clean_base,
        allow_lan=bool(allow_lan),
        allow_loopback=bool(allow_lan),
        resolve_dns=True,
        allow_tun_fake_ip=False,
    )
    if ok:
        return None, {}
    host = str(params.get("host") or "").strip().lower()
    if code in ("ERR_SSRF_BLOCKED_IP", "ERR_SSRF_BLOCKED_HOST") and host:
        if host in _METADATA_HOSTNAMES:
            return "ERR_PROVIDER_SSRF_METADATA", params
        try:
            ip = ipaddress.ip_address(host.split("%", 1)[0])
            if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
                ip = ip.ipv4_mapped
            if ip.is_link_local or str(ip) == "100.100.100.200":
                return "ERR_PROVIDER_SSRF_METADATA", params
        except ValueError:
            pass
    return code or "ERR_SSRF_BLOCKED", params


def _validate_discover_url(clean_base: str, *, allow_lan: bool | None = None) -> str | None:
    """向后兼容的发现接口警告文本封装。"""
    code, _ = _validate_discover_url_code(clean_base, allow_lan=allow_lan)
    return _DISCOVER_WARNING_TEXT.get(code, code) if code else None


async def _safe_discover_get(
    client,
    url: str,
    *,
    headers: dict | None = None,
    params: dict | None = None,
    allow_lan: bool | None = None,
    max_hops: int = 4,
):
    """统一委托 net_guard.safe_request 执行逐跳 SSRF、纯断网与跨源凭据剥离校验。"""
    eff_allow_lan = is_allow_lan_services() if allow_lan is None else bool(allow_lan)
    airgap_active = is_local_only_mode()
    if airgap_active and not _is_local_url(url):
        raise _SSRFBlockedError("ERR_AIRGAPPED_OFFLINE", status_code=403)
    try:
        return await net_guard.safe_request(
            client,
            "GET",
            url,
            allow_lan=eff_allow_lan,
            allow_loopback=eff_allow_lan,
            allow_tun_fake_ip=False,
            max_redirects=max_hops,
            check_airgapped=True,
            headers=dict(headers or {}),
            params=params,
        )
    except (net_guard.UnsafeOutboundUrlError, net_guard.AirgappedBlockedError) as exc:
        raise _SSRFBlockedError(exc.error_code, status_code=exc.status_code, params=exc.params) from None


def find_stored_api_key(
    *,
    inherit_from_model_id: str = "",
    provider_id: str = "",
    base_url: str = "",
    provider: str = "",
    exclude_model_ids: set[str] | frozenset[str] | None = None,
) -> str | None:
    """按指定模型 ID、provider_id 或相同 API Base URL 查找已存储的 API Key。

    安全约束：仅允许从相同有效源（(scheme, host, port)，含空 base_url 解析后的默认供应商端点）
    的已存模型继承密钥，严禁跨主机、跨默认供应商端点或从 HTTPS 降级至 HTTP 继承存量密钥。
    """
    excluded = set(exclude_model_ids or ())
    has_base_url = bool(str(base_url or "").strip())
    has_provider = bool(str(provider or "").strip())
    has_scope = has_base_url or has_provider
    eff_target_url = _effective_base_url(base_url, provider or "openai") if has_scope else ""
    target_origin = _url_origin_tuple(eff_target_url) if eff_target_url else ("", "", 0)
    has_target_origin = bool(target_origin[0] and target_origin[1])
    if inherit_from_model_id and inherit_from_model_id not in excluded:
        src_row = get_model(inherit_from_model_id)
        if src_row:
            src_eff_url = _effective_base_url(src_row.get("base_url") or "", src_row.get("provider") or "openai")
            src_origin = _url_origin_tuple(src_eff_url)
            has_src_origin = bool(src_origin[0] and src_origin[1])
            if not has_scope or (has_target_origin and has_src_origin and src_origin == target_origin):
                k = get_api_key(inherit_from_model_id)
                if k:
                    return k
    target_url = _norm_api_url_key(eff_target_url if has_base_url else "")
    target_pid = str(provider_id or "").strip().lower()
    if not target_url and not target_pid:
        return None
    for row in db.q("SELECT * FROM models ORDER BY created DESC"):
        if row["id"] == "mock" or row["id"] in excluded:
            continue
        ex = config.loads(row.get("extra"), {}) or {}
        row_pid = str(ex.get("provider_id") or "").strip().lower() if isinstance(ex, dict) else ""
        row_eff_url = _effective_base_url(row.get("base_url") or "", row.get("provider") or "openai")
        row_url = _norm_api_url_key(row_eff_url)
        row_origin = _url_origin_tuple(row_eff_url)
        has_row_origin = bool(row_origin[0] and row_origin[1])
        same_origin = bool(has_target_origin and has_row_origin and row_origin == target_origin)
        same_url = bool(target_url and row_url == target_url and same_origin)
        same_pid = bool(target_pid and row_pid == target_pid and (not has_scope or same_origin))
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


def _normalize_ondevice_url(url: str) -> str:
    raw = str(url or "").strip()
    if raw.startswith("__ondevice_port__:"):
        port_part = raw.split(":", 1)[1] if ":" in raw else "8080"
        try:
            port_i = int(port_part or 8080)
        except ValueError:
            port_i = 8080
        return f"http://127.0.0.1:{port_i}/v1"
    return raw


def _url_origin_tuple(url: str) -> tuple[str, str, int]:
    from urllib.parse import urlsplit
    raw = _normalize_ondevice_url(url)
    if not raw:
        return ("", "", 0)
    try:
        sp = urlsplit(raw)
        scheme = (sp.scheme or "").lower()
        host = (sp.hostname or "").strip().lower().rstrip(".")
        if not scheme or not host:
            return ("", "", 0)
        try:
            port = sp.port
        except ValueError:
            port = None
        eff_port = int(port) if port is not None else (443 if scheme == "https" else (80 if scheme == "http" else 0))
        return (scheme, host, eff_port)
    except Exception:  # noqa: BLE001
        return ("", "", 0)


def _is_pure_loopback_url(url: str) -> bool:
    from urllib.parse import urlsplit
    raw = str(url or "").strip()
    if not raw:
        return False
    if raw.startswith("__ondevice_port__:"):
        return True
    try:
        sp = urlsplit(raw)
        host = (sp.hostname or "").strip().lower().rstrip(".")
        return host in ("localhost", "127.0.0.1", "::1", "localhost.localdomain") or host.endswith(".localhost")
    except Exception:  # noqa: BLE001
        return False


def _validate_model_base_url(
    url: str | None,
    *,
    provider: str = "openai",
    extra: dict | None = None,
    runtime: bool = False,
    resolve_dns: bool = True,
) -> None:
    """Validate provider base_url against net_guard SSRF rules (config-save vs runtime)."""
    prov_low = str(provider or "openai").strip().lower()
    if prov_low == "mock":
        return
    raw = str(url or "").strip()
    if not raw:
        if not runtime:
            return
        raw = "https://api.anthropic.com" if prov_low == "anthropic" else "https://api.openai.com/v1"

    norm = _normalize_ondevice_url(raw)
    if not runtime:
        from urllib.parse import urlsplit
        sp = urlsplit(norm)
        host = (sp.hostname or "").strip().lower().rstrip(".")
        # Preserve local bind-alias registration (e.g. 0.0.0.0:1234) at config save; runtime still blocks 0.0.0.0.
        if sp.scheme in ("http", "https") and host == "0.0.0.0":
            return
        # At config save time, strictly reject bad schemes, cloud metadata, CGNAT, link-local, multicast, and reserved IPs.
        # RFC1918 LAN / loopback endpoints may be registered in advance; runtime enforces allow_lan=config.is_lan_allowed("local_llm").
        ok, code, params = net_guard.validate_outbound_url_detail(
            norm,
            allow_lan=True,
            allow_loopback=True,
            resolve_dns=False,
        )
        if not ok:
            raise DomainValueError(code or "ERR_SSRF_BLOCKED", params=params)
        return

    allow_lan = config.is_lan_allowed("local_llm")
    allow_loopback = allow_lan or _is_pure_loopback_url(norm)
    ok, code, params = net_guard.validate_outbound_url_detail(
        norm,
        allow_lan=allow_lan,
        allow_loopback=allow_loopback,
        resolve_dns=resolve_dns,
    )
    if not ok:
        raise ProviderError(code or "ERR_SSRF_BLOCKED", status_code=400, params=params)


def validate_runtime_provider_url(model: dict | None, *, resolve_dns: bool = True) -> None:
    """Public runtime SSRF check invoked by LLM wrapper and HTTP provider transports before dialing."""
    if not model:
        return
    _validate_model_base_url(
        model.get("base_url"),
        provider=str(model.get("provider") or "openai"),
        runtime=True,
        resolve_dns=resolve_dns,
    )


def save_model(
    data: dict,
    model_id: str | None = None,
    *,
    _defer_key_writes: list[tuple[str, str | None]] | None = None,
) -> dict:
    raw_extra = data.get("extra") if isinstance(data.get("extra"), dict) else config.loads(data.get("extra"), {}) or {}
    fields = {k: data[k] for k in MODEL_FIELDS if k in data}
    if "name" in fields:
        fields["name"] = _clean_model_display_name(fields["name"], fields.get("model") or "")
    if "extra" in fields and not isinstance(fields["extra"], str):
        fields["extra"] = config.dumps(fields["extra"])
    if fields.get("provider") and fields["provider"] not in PROVIDERS:
        raise DomainValueError("ERR_PROVIDER_UNKNOWN", params={"provider": str(fields["provider"])})

    prev_row = get_model(model_id) if model_id else None
    eff_provider = str(fields.get("provider") or (prev_row.get("provider") if prev_row else "openai") or "openai")
    eff_extra = raw_extra if isinstance(raw_extra, dict) else (config.loads(prev_row.get("extra"), {}) if prev_row else {}) or {}
    eff_base_url = str(fields.get("base_url") if "base_url" in fields else (prev_row.get("base_url") if prev_row else "") or "")
    if ("base_url" in fields or "provider" in fields) and eff_base_url:
        _validate_model_base_url(eff_base_url, provider=eff_provider, extra=eff_extra, runtime=False)

    origin_changed = False
    if prev_row is not None and ("base_url" in fields or "provider" in fields):
        old_origin = _url_origin_tuple(_effective_base_url(prev_row.get("base_url") or "", prev_row.get("provider") or "openai"))
        new_origin = _url_origin_tuple(_effective_base_url(eff_base_url, eff_provider))
        if old_origin != new_origin:
            origin_changed = True

    pending_keys: list[tuple[str, str | None]] = _defer_key_writes if _defer_key_writes is not None else []
    with db.tx():
        if model_id and prev_row is not None:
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
            pending_keys.append((model_id, explicit_key))
            _clear_health_entry(model_id)
        elif origin_changed:
            pending_keys.append((model_id, None))
            _clear_health_entry(model_id)
        elif "base_url" in fields or "provider" in fields:
            _clear_health_entry(model_id)

        is_local_save = is_local_model({**fields, "provider": eff_provider, "base_url": eff_base_url, "extra": eff_extra})
        if not explicit_key and not origin_changed and not get_api_key(model_id) and not is_local_save:
            pending_map = dict(pending_keys)
            cleared_ids = {kid for kid, kval in pending_map.items() if kval is None}
            inherited = find_stored_api_key(
                inherit_from_model_id=str(data.get("inherit_key_from") or ""),
                provider_id=str(raw_extra.get("provider_id") or "") if isinstance(raw_extra, dict) else "",
                base_url=eff_base_url,
                provider=eff_provider,
                exclude_model_ids=cleared_ids,
            )
            if inherited:
                pending_keys.append((model_id, inherited))
        cleanup_and_normalize_models(_defer_key_writes=pending_keys)
        out = get_model(model_id) or (db.q1("SELECT * FROM models WHERE model=?", (fields.get("model"),)) or {})
        # 若用户在模型编辑器中显式修改了 price_in / price_out，同步覆盖价目表中同 model_id / model 名旧条目，防止旧价目表暗中遮蔽
        if out and ("price_in" in fields or "price_out" in fields):
            saved_dt = db.get_setting("dual_track_budget", {}) or {}
            if isinstance(saved_dt, dict) and isinstance(saved_dt.get("price_table"), dict):
                pt = dict(saved_dt["price_table"])
                changed = False
                out_mid = str(out.get("id") or "")
                out_mname = str(out.get("model") or "").strip().lower()
                for pk in list(pt.keys()):
                    if pk == out_mid or pk.strip().lower() == out_mname:
                        cur_e = dict(pt[pk]) if isinstance(pt[pk], dict) else {}
                        if "price_in" in fields:
                            cur_e["price_in"] = max(0.0, float(fields["price_in"] or 0.0))
                        if "price_out" in fields:
                            cur_e["price_out"] = max(0.0, float(fields["price_out"] or 0.0))
                        pt[pk] = cur_e
                        changed = True
                if changed:
                    db.set_setting("dual_track_budget", {**saved_dt, "price_table": pt})
    if _defer_key_writes is None:
        for kid, kval in pending_keys:
            set_api_key(kid, kval)
    if out:
        out["extra"] = config.loads(out.get("extra"), {})
        out["has_key"] = out.get("provider") == "mock" or bool(get_api_key(out["id"])) or is_local_model(out)
    return out


def delete_model(model_id: str) -> None:
    if model_id == "mock":
        raise DomainValueError("ERR_PROVIDER_MOCK_DELETE_FORBIDDEN")
    with db.tx():
        db.exec("DELETE FROM models WHERE id=?", (model_id,))
        db.exec("UPDATE task_routes SET model_id='mock' WHERE model_id=?", (model_id,))
        db.exec("UPDATE sessions SET model_id='' WHERE model_id=?", (model_id,))
        _clear_health_entry(model_id)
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
        raise DomainValueError("ERR_PROVIDER_UNKNOWN", params={"provider": str(provider)})
    clean_base = base_url.strip() if base_url is not None else None
    if clean_base:
        _validate_model_base_url(clean_base, provider=provider or "openai", runtime=False)
    explicit_key = (api_key or "").strip()
    updated = 0
    pending_keys: list[tuple[str, str | None]] = []
    with db.tx():
        for mid in model_ids or []:
            if not mid or mid == "mock":
                continue
            row = get_model(mid)
            if not row:
                continue
            fields: dict = {}
            origin_changed = False
            eff_new_base = clean_base if clean_base is not None else (row.get("base_url") or "")
            eff_new_prov = provider or (row.get("provider") or "openai")
            if clean_base is not None:
                fields["base_url"] = clean_base
            if provider:
                fields["provider"] = provider
            if clean_base is not None or provider:
                old_origin = _url_origin_tuple(_effective_base_url(row.get("base_url") or "", row.get("provider") or "openai"))
                new_origin = _url_origin_tuple(_effective_base_url(eff_new_base, eff_new_prov))
                if old_origin != new_origin:
                    origin_changed = True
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
            if explicit_key:
                pending_keys.append((mid, explicit_key))
                _clear_health_entry(mid)
            elif origin_changed:
                pending_keys.append((mid, None))
                _clear_health_entry(mid)
            elif clean_base is not None or provider:
                _clear_health_entry(mid)
            updated += 1
        cleanup_and_normalize_models(_defer_key_writes=pending_keys)
    for kid, kval in pending_keys:
        set_api_key(kid, kval)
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
    norm_url = _normalize_ondevice_url(base_url)
    if raw_proto == "gemini" and norm_url and not norm_url.rstrip("/").lower().endswith("/openai"):
        norm_url = norm_url.rstrip("/") + "/openai"
    if norm_url:
        _validate_model_base_url(norm_url, provider=prov, runtime=False)
    eff_norm_url = _effective_base_url(norm_url, prov)
    norm_url_key = _norm_api_url_key(norm_url)
    new_origin = _url_origin_tuple(eff_norm_url)
    kind = "custom" if source_kind == "custom" else "third_party"
    clean_label = str(provider_label or provider_id or "").strip()[:60]
    explicit_key = (api_key or "").strip()

    saved_ids: list[str] = []
    pending_keys: list[tuple[str, str | None]] = []
    with db.tx():
        # 查找同分组已有密钥（仅从相同有效 (scheme, host, port) 继承，绝不跨主机/跨默认供应商或协议降级窃密）
        inherited_key = explicit_key or find_stored_api_key(provider_id=provider_id, base_url=norm_url, provider=prov)
        existing_group_ids: list[str] = []
        for r in db.q("SELECT * FROM models"):
            if r["id"] == "mock":
                continue
            ex = config.loads(r.get("extra"), {}) or {}
            same_url = norm_url_key and _norm_api_url_key(r.get("base_url") or "") == norm_url_key
            same_pid = provider_id and isinstance(ex, dict) and ex.get("provider_id") == provider_id
            if same_url or same_pid:
                existing_group_ids.append(r["id"])
                row_origin = _url_origin_tuple(_effective_base_url(r.get("base_url") or "", r.get("provider") or "openai"))
                if not inherited_key and row_origin == new_origin:
                    k = get_api_key(r["id"])
                    if k:
                        inherited_key = k

        # 若提交了新密钥或更新了分组信息，先同步到该分组下已有模型；若源变更且未提供新密钥，清空旧密钥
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
                origin_changed = False
                row_origin = _url_origin_tuple(_effective_base_url(row.get("base_url") or "", row.get("provider") or "openai"))
                if norm_url:
                    upd["base_url"] = norm_url
                if row_origin != new_origin:
                    origin_changed = True
                db.update("models", "id", eid, upd)
                if explicit_key:
                    pending_keys.append((eid, explicit_key))
                    _clear_health_entry(eid)
                elif origin_changed:
                    pending_keys.append((eid, None))
                    _clear_health_entry(eid)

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
            saved = save_model(payload, _defer_key_writes=pending_keys)
            if saved and saved.get("id"):
                saved_ids.append(saved["id"])

    for kid, kval in pending_keys:
        set_api_key(kid, kval)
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
        err_c = "ERR_PROVIDER_AZURE_PLACEHOLDER" if "{resource}" in clean_base else "ERR_PROVIDER_URL_INVALID"
        return {
            "ok": False,
            "models": [],
            "error_code": err_c,
            "params": {},
            "warning": err_c,
        }

    is_loc = _is_local({"base_url": clean_base})
    if is_local_only_mode() and not is_loc:
        return {
            "ok": False,
            "models": [],
            "error_code": "ERR_AIRGAPPED_OFFLINE",
            "params": {},
            "warning": "ERR_AIRGAPPED_OFFLINE",
        }

    allow_lan = is_allow_lan_services()
    url_code, url_params = _validate_discover_url_code(clean_base, allow_lan=allow_lan)
    if url_code:
        return {
            "ok": False,
            "models": [],
            "warning": url_code,
            "error_code": url_code,
            "params": url_params,
        }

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
            "error_code": "ERR_PROVIDER_API_KEY_MISSING",
            "params": {},
            "warning": "ERR_PROVIDER_API_KEY_MISSING",
        }

    proto = str(protocol or "openai").strip().lower()
    if "generativelanguage.googleapis.com" in clean_base.lower() and not clean_base.lower().endswith("/openai"):
        proto = "gemini"

    def _extract_models(payload, *, is_gemini: bool = False) -> list[tuple[str, int | None]]:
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
        found: list[tuple[str, int | None]] = []
        for item in arr:
            if isinstance(item, str):
                s = item.strip()
                if s:
                    found.append((s, None))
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
                    found.append((raw_id, _extract_upstream_context_window(item)))
        return found

    last_err = ""
    discovered: list[tuple[str, int | None]] = []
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
                    if 200 <= r2.status_code < 300:
                        r = r2
                if not (200 <= r.status_code < 300):
                    raise DomainRuntimeError(
                        "ERR_PROVIDER_HTTP_ERROR",
                        status_code=502,
                        params={"status": r.status_code, "reason": r.text[:220]},
                        detail=f"HTTP {r.status_code}: {r.text[:220]}",
                    )
                discovered = _extract_models(r.json())
            elif proto == "gemini":
                gem_root = clean_base[:-7] if clean_base.lower().endswith("/models") else clean_base
                r = await _safe_discover_get(
                    client,
                    f"{gem_root}/models",
                    params={"key": resolved_key},
                    headers={"Accept": "application/json"},
                    allow_lan=allow_lan,
                )
                if not (200 <= r.status_code < 300):
                    raise DomainRuntimeError(
                        "ERR_PROVIDER_HTTP_ERROR",
                        status_code=502,
                        params={"status": r.status_code, "reason": r.text[:220]},
                        detail=f"HTTP {r.status_code}: {r.text[:220]}",
                    )
                discovered = _extract_models(r.json(), is_gemini=True)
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
                        if not (200 <= r.status_code < 300):
                            last_err = f"HTTP {r.status_code}: {r.text[:180]}"
                            continue
                        parsed = _extract_models(r.json())
                        if parsed:
                            discovered = parsed
                            break
                    except _SSRFBlockedError:
                        raise
                    except Exception as sub_e:  # noqa: BLE001
                        last_err = str(sub_e)

                if not discovered and is_lan_local:
                    sp = urlsplit(clean_base)
                    origin = f"{sp.scheme or 'http'}://{sp.netloc}"
                    r_ol = await _safe_discover_get(
                        client,
                        f"{origin}/api/tags",
                        headers={"Accept": "application/json"},
                        allow_lan=allow_lan,
                    )
                    if 200 <= r_ol.status_code < 300:
                        discovered = _extract_models(r_ol.json())

        if not discovered and last_err:
            raise DomainRuntimeError(
                "ERR_PROVIDER_DISCOVER_FAILED",
                status_code=502,
                params={"reason": last_err},
                detail=last_err,
            )
    except Exception as e:  # noqa: BLE001
        extra_sec = [resolved_key] if resolved_key else None
        clean_err = _sanitize_discover_error(str(e), extra_secrets=extra_sec)
        err_code = e.error_code if isinstance(e, AppError) else "ERR_PROVIDER_DISCOVER_FAILED"
        err_params = (
            _sanitize_error_params(dict(e.params), extra_secrets=extra_sec)
            if isinstance(e, AppError)
            else {"reason": clean_err}
        )
        return {
            "ok": False,
            "models": [],
            "used_stored_key": bool(stored_key),
            "warning": err_code,
            "error_code": err_code,
            "params": err_params,
        }

    uniq_models: list[tuple[str, int | None]] = []
    seen: set[str] = set()
    for mid_raw, upstream_ctx in discovered:
        sx = str(mid_raw).strip()
        if sx and sx not in seen:
            seen.add(sx)
            uniq_models.append((sx, upstream_ctx))

    if not uniq_models:
        return {
            "ok": False,
            "models": [],
            "used_stored_key": bool(stored_key),
            "error_code": "ERR_PROVIDER_DISCOVER_EMPTY",
            "params": {},
            "warning": "ERR_PROVIDER_DISCOVER_EMPTY",
        }

    return {
        "ok": True,
        "models": [
            {"id": mid, "contextWindow": upstream_ctx or _infer_model_context_window(mid, 128000)}
            for mid, upstream_ctx in uniq_models
        ],
        "used_stored_key": bool(stored_key),
        "warning": "",
    }


def get_routes() -> dict[str, str]:
    ensure_defaults()
    return {r["task"]: r["model_id"] for r in db.q("SELECT * FROM task_routes")}


def set_route(task: str, model_id: str) -> None:
    if task not in TASKS:
        raise DomainValueError("ERR_PROVIDER_TASK_UNKNOWN", params={"task": str(task)})
    if not get_model(model_id):
        raise DomainValueError("ERR_PROVIDER_MODEL_NOT_FOUND", status_code=404, params={"model_id": str(model_id)})
    db.insert("task_routes", {"task": task, "model_id": model_id}, replace=True)


# ------------------------------------------------------------------ LLM 句柄
def make_provider(model: dict) -> Provider:
    cls = PROVIDERS.get(model["provider"])
    if not cls:
        raise ProviderError("ERR_PROVIDER_UNKNOWN", status_code=400, params={"provider": str(model["provider"])})
    return cls(model, get_api_key(model["id"]))


def _privacy_prefs() -> dict:
    return config.get_privacy_prefs()


def is_airgapped_offline() -> bool:
    """用户是否开启了纯断网模式（airgapped_offline，向后兼容 local_only）。"""
    priv = _privacy_prefs()
    return bool(priv.get("airgapped_offline", priv.get("local_only", False)))


def is_local_only_mode() -> bool:
    """用户是否开启了纯断网模式（禁止发送到云端模型与外部发现请求）。"""
    return is_airgapped_offline()


def is_allow_lan_services() -> bool:
    """用户是否显式允许连接本机/局域网模型服务（兼容 allow_lan_services / allow_lan_ollama / allow_lan_local_llm）。"""
    return config.is_lan_allowed("local_llm")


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
    from datetime import timezone
    u = usage or Usage()
    ts_utc = config.local_now().astimezone(timezone.utc).isoformat(timespec="seconds")
    db.insert("traces", {"id": db.new_id(), "session_id": session_id, "run_id": run_id, "kind": kind, "name": name,
                         "input": _redact_trace_value(input),
                         "output": _redact_trace_value(output),
                         "model_id": model_id, "tokens_in": u.input, "tokens_out": u.output, "tokens_cached": u.cached,
                         "cost": max(0.0, float(cost or 0.0)), "latency_ms": latency_ms,
                         "error": _redact_trace_value(error)[:500] if error is not None else None,
                         "created": ts_utc})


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


def _is_rerank_model_name(model_name: str) -> bool:
    m_low = str(model_name or "").strip().lower()
    return "rerank" in m_low


def _is_embed_model_name(model_name: str) -> bool:
    m_low = str(model_name or "").strip().lower()
    if not m_low or _is_rerank_model_name(m_low):
        return False
    if "embed" in m_low or "bge-m3" in m_low:
        return True
    tail = m_low.rsplit("/", 1)[-1]
    return tail.startswith(("bge-", "gte-", "m3e-", "e5-", "nomic-embed", "mxbai-embed", "snowflake-arctic-embed"))


def _fallback_candidate_models(primary_id: str, task: str | None = None) -> list[dict]:
    """按优先级返回可用真实备选模型（绝不自动降级到 mock，严禁纳入未选中的本地 Ollama 或已触发预算熔断的模型），最多 2 个。"""
    local_only = is_local_only_mode()
    budget = get_budget_status()
    out: list[dict] = []
    seen = {primary_id, "mock"}

    def _eligible(m: dict | None) -> bool:
        if not m or not m.get("enabled", 1) or m.get("provider") == "mock":
            return False
        if is_local_model(m):
            return False
        if local_only and is_cloud_model(m):
            return False
        if _is_model_track_throttled(m, budget):
            return False
        return True

    try:
        custom_fb = db.get_setting("model_fallbacks", {}) or {}
        if isinstance(custom_fb, dict):
            cand_ids = list(custom_fb.get(task or "") or []) + list(custom_fb.get("*") or [])
            for mid in cand_ids:
                if mid and mid not in seen:
                    m = get_model(mid)
                    if _eligible(m):
                        seen.add(mid)
                        out.append(m)
    except Exception as exc:  # noqa: BLE001
        log.debug("failed to load custom model_fallbacks setting: %s", exc)
    try:
        routes = get_routes()
        for pref_t in ("chat", "tutor", "quiz"):
            mid = routes.get(pref_t)
            if mid and mid not in seen:
                m = get_model(mid)
                if _eligible(m):
                    seen.add(mid)
                    out.append(m)
        for m in list_models():
            mid = m.get("id")
            if not mid or mid in seen or not _eligible(m):
                continue
            mname = str(m.get("model") or "").lower()
            if _is_embed_model_name(mname) or _is_rerank_model_name(mname):
                continue
            if get_api_key(mid):
                seen.add(mid)
                out.append(m)
    except Exception as exc:  # noqa: BLE001
        log.debug("failed to build fallback candidate models: %s", exc)
    return out[:2]


# ------------------------------------------------------------------ 预算双轨与后台本地模型禁用锁（已下沉至 providers/budget.py）
_PURPOSE_TO_BG_TASK = _budget_mod._PURPOSE_TO_BG_TASK
DEFAULT_REFERENCE_PRICING = _budget_mod.DEFAULT_REFERENCE_PRICING
is_local_model_explicitly_routed = _budget_mod.is_local_model_explicitly_routed
check_local_model_lock = _budget_mod.check_local_model_lock
get_budget_config = _budget_mod.get_budget_config
save_budget_config = _budget_mod.save_budget_config
resolve_model_pricing = _budget_mod.resolve_model_pricing
compute_usage_cost_for_model = _budget_mod.compute_usage_cost_for_model
check_budget_gate = _budget_mod.check_budget_gate


class LLM:
    _RETRY_DELAYS: tuple[float, ...] = (0.55, 1.35)

    def __init__(self, model: dict, task: str | None = None, *, explicit_override: bool = False):
        self.model = model
        self.task = task
        self._explicit_override = bool(explicit_override)
        self.provider = make_provider(model)

    @property
    def id(self) -> str:
        return self.model["id"]

    @property
    def billing_mode(self) -> str:
        return infer_model_billing_mode(self.model)

    @property
    def billing_track(self) -> str:
        return model_billing_track(self.model)

    @property
    def context_window(self) -> int:
        return int(self.model.get("context_window") or 32000)

    def cost(self, u: Usage, *, model_override: dict | None = None) -> float:
        target = model_override or self.model
        return compute_usage_cost_for_model(target, u, kind="llm")

    def embed_cost(self, tokens_in: int) -> float:
        return compute_usage_cost_for_model(self.model, Usage(input=max(0, int(tokens_in or 0))), kind="embed")

    def rerank_cost(self, tokens_in: int) -> float:
        return compute_usage_cost_for_model(self.model, Usage(input=max(0, int(tokens_in or 0))), kind="rerank")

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
            raise ProviderError("ERR_AIRGAPPED_CLOUD_BLOCKED", status_code=403)
        req = self._req(messages, session_id=session_id, **kw)
        check_local_model_lock(self.model, task=self.task, purpose=req.purpose, explicit_override=self._explicit_override)
        check_budget_gate(self.model, purpose=req.purpose)
        _validate_model_base_url(self.model.get("base_url"), provider=self.model.get("provider") or "openai", runtime=True, resolve_dns=False)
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
                if is_fb:
                    try:
                        check_local_model_lock(cand_model, task=self.task, purpose=cand_req.purpose, explicit_override=False)
                        check_budget_gate(cand_model, purpose=cand_req.purpose)
                        _validate_model_base_url(cand_model.get("base_url"), provider=cand_model.get("provider") or "openai", runtime=True, resolve_dns=False)
                    except ProviderError:
                        continue
                max_attempts = (len(self._RETRY_DELAYS) + 1) if str(cand_model.get("provider") or "").lower() != "mock" else 1
                for attempt in range(max_attempts):
                    emitted_any = False
                    try:
                        if is_fb and attempt == 0:
                            from ..errors import notice_payload
                            fb_label = str(cand_model.get("name") or cand_model.get("model") or "")
                            yield notice_payload(
                                "ERR_MODEL_FALLBACK_SWITCHED",
                                {"model": fb_label},
                                message=f"ERR_MODEL_FALLBACK_SWITCHED: {fb_label}",
                            )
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
                         output="".join(text)[:2000], model_id=active_model["id"], usage=usage,
                         cost=self.cost(usage, model_override=active_model),
                         latency_ms=int((time.perf_counter() - t0) * 1000), error=err)

    async def complete(self, messages, *, session_id=None, run_id=None, keep_thinking: bool = False, **kw) -> ChatResult:
        import asyncio
        import random

        if is_airgapped_offline() and is_cloud_model(self.model):
            raise ProviderError("ERR_AIRGAPPED_CLOUD_BLOCKED", status_code=403)
        req = self._req(messages, session_id=session_id, **kw)
        check_local_model_lock(self.model, task=self.task, purpose=req.purpose, explicit_override=self._explicit_override)
        check_budget_gate(self.model, purpose=req.purpose)
        _validate_model_base_url(self.model.get("base_url"), provider=self.model.get("provider") or "openai", runtime=True, resolve_dns=False)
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
            if is_fb:
                try:
                    check_local_model_lock(cand_model, task=self.task, purpose=cand_req.purpose, explicit_override=False)
                    check_budget_gate(cand_model, purpose=cand_req.purpose)
                    _validate_model_base_url(cand_model.get("base_url"), provider=cand_model.get("provider") or "openai", runtime=True, resolve_dns=False)
                except ProviderError:
                    continue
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
            e = last_exc or ProviderError("ERR_PROVIDER_FAILED")
            err_txt = f"{type(e).__name__}: {e}".strip(": ")
            record_trace(session_id=session_id, run_id=run_id, name=req.purpose or "complete", model_id=used_model["id"],
                         error=err_txt, latency_ms=int((time.perf_counter() - t0) * 1000))
            raise e
        if not keep_thinking and res.text:
            res.text = strip_thinking(res.text)
        record_trace(session_id=session_id, run_id=run_id, kind="llm", name=req.purpose or "complete",
                     input={"messages": len(req.messages)}, output=res.text[:2000], model_id=used_model["id"],
                     usage=res.usage, cost=self.cost(res.usage, model_override=used_model),
                     latency_ms=int((time.perf_counter() - t0) * 1000))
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

    async def embed(self, texts: list[str], *, purpose: str = "embed") -> list[np.ndarray]:
        if not texts:
            return []
        if is_airgapped_offline() and is_cloud_model(self.model):
            raise ProviderError("ERR_AIRGAPPED_EMBED_BLOCKED", status_code=403)
        check_local_model_lock(self.model, task=self.task or "embed", purpose=purpose, explicit_override=self._explicit_override)
        check_budget_gate(self.model, purpose=purpose)
        _validate_model_base_url(self.model.get("base_url"), provider=self.model.get("provider") or "openai", runtime=True, resolve_dns=False)
        t0 = time.perf_counter()
        try:
            vecs = await self.provider.embed(texts)
        except Exception as e:  # noqa: BLE001
            record_trace(kind="embed", name=purpose, input={"n": len(texts)}, model_id=self.id,
                         error=str(e), latency_ms=int((time.perf_counter() - t0) * 1000))
            raise
        prov_toks = int(getattr(self.provider, "_last_embed_tokens", 0) or 0)
        est_toks = prov_toks if prov_toks > 0 else sum(max(1, count_tokens(t or "")) for t in texts)
        u = Usage(input=est_toks, output=0, cached=0)
        record_trace(kind="embed", name=purpose, input={"n": len(texts)}, model_id=self.id,
                     usage=u, cost=self.embed_cost(est_toks),
                     latency_ms=int((time.perf_counter() - t0) * 1000))
        return [np.asarray(v, dtype=np.float32) for v in vecs]

    async def rerank(self, query: str, documents: list[str], *, top_n: int | None = None, purpose: str = "rerank") -> list[dict]:
        """调用标准 Cross-Encoder Reranker 接口（兼容 SiliconFlow / Jina / Cohere / vLLM / DashScope / TEI）。

        返回 `[{"index": int, "score": float(0..10), "raw_score": float}]`，失败时抛 ProviderError。
        """
        if not documents:
            return []
        if self.model.get("provider") == "mock" or self.id == "mock":
            raise ProviderError("ERR_PROVIDER_MOCK_RERANK_UNSUPPORTED", status_code=400)
        if is_airgapped_offline() and is_cloud_model(self.model):
            raise ProviderError("ERR_AIRGAPPED_RERANK_BLOCKED", status_code=403)
        check_local_model_lock(self.model, task=self.task or "rerank", purpose=purpose, explicit_override=self._explicit_override)
        check_budget_gate(self.model, purpose=purpose)
        import httpx

        base = (self.model.get("base_url") or "").strip().rstrip("/")
        if not base:
            raise ProviderError("ERR_PROVIDER_RERANK_BASE_URL_MISSING", status_code=400)
        validate_runtime_provider_url(self.model, resolve_dns=True)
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
                    raise ProviderError(
                        "ERR_PROVIDER_RERANK_REDIRECT_BLOCKED",
                        status_code=400,
                        params={"status": r.status_code},
                    )
                if not (200 <= r.status_code < 300):
                    raise ProviderError(
                        "ERR_PROVIDER_RERANK_HTTP_ERROR",
                        status_code=502,
                        params={"status": r.status_code, "reason": r.text[:240]},
                        detail=f"Rerank HTTP {r.status_code}: {r.text[:240]}",
                    )
                data = r.json()
        except ProviderError as e:
            record_trace(kind="rerank", name="rerank", input={"n": len(documents)}, model_id=self.id,
                         error=str(e), latency_ms=int((time.perf_counter() - t0) * 1000))
            raise
        except Exception as e:  # noqa: BLE001
            record_trace(kind="rerank", name="rerank", input={"n": len(documents)}, model_id=self.id,
                         error=str(e), latency_ms=int((time.perf_counter() - t0) * 1000))
            raise ProviderError(
                "ERR_PROVIDER_RERANK_FAILED",
                status_code=502,
                params={"reason": str(e)},
            ) from e

        raw_items = None
        if isinstance(data, list):
            raw_items = data
        elif isinstance(data, dict):
            raw_items = data.get("results") or (data.get("output") or {}).get("results") or data.get("data")
        if not isinstance(raw_items, list):
            raise ProviderError("ERR_PROVIDER_RERANK_INVALID_RESPONSE", status_code=502)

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
        rr_toks = 0
        if isinstance(data, dict):
            u_obj = data.get("usage") or {}
            if isinstance(u_obj, dict):
                rr_toks = int(u_obj.get("total_tokens") or u_obj.get("prompt_tokens") or 0)
        if rr_toks <= 0:
            rr_toks = max(1, count_tokens(query or "") + sum(count_tokens(d or "") for d in documents))
        rr_usage = Usage(input=rr_toks, output=0, cached=0)
        record_trace(kind="rerank", name="rerank", input={"n": len(documents)},
                     output=f"scored={len(out)}", model_id=self.id,
                     usage=rr_usage, cost=self.rerank_cost(rr_toks),
                     latency_ms=int((time.perf_counter() - t0) * 1000))
        return out


def _fallback_real_model(routes: dict[str, str]) -> dict | None:
    """当辅助文本任务（如总结笔记/抽取概念/命名/核查）仍指向 mock 但用户已将主对话路由到真实云端模型时，自动继承该云端模型；严禁自动唤醒本地模型或未路由模型。"""
    for pref_task in ("chat", "tutor", "quiz"):
        mid = routes.get(pref_task)
        if mid and mid != "mock":
            m = get_model(mid)
            if m and m.get("enabled", 1) and m.get("provider") != "mock" and not is_local_model(m):
                return m
    return None


# 自动继承真实对话模型的用户可见质量任务（filter / memory / embed 保持本地极速，不拖慢每轮对话）
_REAL_MODEL_FALLBACK_TASKS = frozenset({"chat", "tutor", "quiz", "summarize", "extract", "title", "verify"})
_AUX_BG_TASKS = _budget_mod._AUX_BG_TASKS
_classify_budget_category = _budget_mod._classify_budget_category
get_budget_status = _budget_mod.get_budget_status
_is_model_track_throttled = _budget_mod.is_model_track_throttled


def llm_for(task: str) -> LLM:
    routes = get_routes()
    route_id = routes.get(task) or "mock"
    model = get_model(route_id) or get_model("mock")
    if not model.get("enabled", 1):
        model = get_model("mock")
    # 隐私设置“仅本地模式”：禁止路由到任何云端模型
    if is_local_only_mode():
        if is_cloud_model(model):
            model = get_model("mock")
        return LLM(model, task)
    # 预算双轨防护：若后台辅助任务所在计费轨已触发今日熔断，则退回 mock，不静默消耗主对话额度
    is_aux = task in _AUX_BG_TASKS
    budget = get_budget_status() if is_aux else None
    if is_aux and budget and _is_model_track_throttled(model, budget):
        model = get_model("mock")
        return LLM(model, task)
    # 笔记生成/重排、概念关联抽取、自动命名、事实核查与对话类任务若仍指向默认 mock，
    # 自动沿用用户已启用的真实对话模型，避免“对话走真模型、生成笔记却退回假模板”；
    # filter / memory / embed 保持轻量快速，避免每轮对话前额外串行请求拖慢首字延迟。
    if task in _REAL_MODEL_FALLBACK_TASKS and (model.get("id") == "mock" or model.get("provider") == "mock"):
        if not (is_aux and budget and not budget["aux_use_paid_model"]):
            real_m = _fallback_real_model(routes)
            if real_m is not None and not (is_aux and budget and _is_model_track_throttled(real_m, budget)):
                model = real_m
    return LLM(model, task)


def llm_by_id(model_id: str | None, task: str = "chat") -> LLM:
    if model_id:
        m = get_model(model_id)
        if m:
            if is_local_only_mode() and is_cloud_model(m):
                return llm_for(task)
            return LLM(m, task, explicit_override=True)
    return llm_for(task)


async def embed_texts(texts: list[str]) -> list[np.ndarray]:
    """统一的嵌入入口（走 embed 路由；失败时退回离线嵌入，保证可用）。"""
    try:
        return await llm_for("embed").embed(texts)
    except Exception:
        from .mock import mock_embed
        return [np.asarray(mock_embed(t), dtype=np.float32) for t in texts]


def _extract_http_status_from_error(err_text: str) -> int | None:
    import re
    m = re.search(r"\bHTTP\s+(\d{3})\b", str(err_text or ""), flags=re.IGNORECASE)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return None
    return None


async def test_model(model_id: str) -> dict:
    raw_m = get_model(model_id)
    if raw_m and is_airgapped_offline() and is_cloud_model(raw_m):
        res = {
            "ok": False,
            "status": "blocked_airgapped",
            "http_status": None,
            "auth_invalid": False,
            "error_code": "ERR_AIRGAPPED_OFFLINE",
            "params": {},
            "error": "ERR_AIRGAPPED_OFFLINE",
        }
        _save_health_entry(model_id, res)
        return res
    llm = llm_by_id(model_id)
    known_secret = (get_api_key(model_id) or "").strip()
    t0 = time.perf_counter()
    try:
        m_low = (llm.model.get("model") or "").lower()
        if llm.task == "embed" or _is_embed_model_name(m_low):
            v = await llm.embed(["测试"], purpose="test")
            res = {
                "ok": True,
                "status": "healthy",
                "http_status": 200,
                "auth_invalid": False,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "dim": int(len(v[0])),
            }
            _save_health_entry(model_id, res)
            return res
        if llm.task == "rerank" or _is_rerank_model_name(m_low):
            rr = await llm.rerank("什么是快速排序？", ["快速排序采用分治策略，平均复杂度 O(n log n)。", "今天天气不错。"], purpose="test")
            res = {
                "ok": True,
                "status": "healthy",
                "http_status": 200,
                "auth_invalid": False,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "scored": len(rr),
            }
            _save_health_entry(model_id, res)
            return res
        r = await llm.complete([Message("user", "只回复两个字：你好")], max_tokens=128, purpose="test")
        res = {
            "ok": True,
            "status": "healthy",
            "http_status": 200,
            "auth_invalid": False,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "reply": r.text[:50],
        }
        _save_health_entry(model_id, res)
        return res
    except Exception as e:  # noqa: BLE001
        clean_err = _sanitize_discover_error(str(e), extra_secrets=[known_secret] if known_secret else None)
        code = _extract_http_status_from_error(clean_err)
        auth_bad = code in (401, 403)
        res = {
            "ok": False,
            "status": "auth_invalid" if auth_bad else ("rate_limited" if code == 429 else "error"),
            "http_status": code,
            "auth_invalid": auth_bad,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "error": clean_err[:300],
        }
        _save_health_entry(model_id, res)
        return res


async def probe_model_health(model_id: str, *, include_local: bool = False) -> dict:
    """单模型轻量验活：优先探测 /models 鉴别 401/403 失效密钥；404/405 回退最小推理探测；默认不唤醒本地 Ollama。"""
    import httpx

    row = get_model(model_id)
    if not row:
        return {
            "model_id": model_id,
            "ok": False,
            "status": "not_found",
            "http_status": 404,
            "auth_invalid": False,
            "error_code": "ERR_PROVIDER_MODEL_NOT_FOUND",
            "params": {"model_id": model_id},
            "error": "ERR_PROVIDER_MODEL_NOT_FOUND",
        }
    base_meta = {
        "model_id": row["id"],
        "name": row.get("name") or row.get("model") or row["id"],
        "model": row.get("model") or "",
        "provider": row.get("provider") or "openai",
        "base_url": row.get("base_url") or "",
        "billing_mode": infer_model_billing_mode(row),
        "billing_track": model_billing_track(row),
    }
    if row["id"] == "mock" or str(row.get("provider") or "").lower() == "mock":
        return {
            **base_meta,
            "ok": True,
            "status": "offline_demo",
            "http_status": None,
            "auth_invalid": False,
            "latency_ms": 0,
            "error": "",
            "checked_at": db.now(),
        }
    if is_local_model(row) and not include_local:
        return {
            **base_meta,
            "ok": None,
            "status": "skipped_local",
            "http_status": None,
            "auth_invalid": False,
            "latency_ms": None,
            "error_code": "ERR_PROVIDER_LOCAL_PROBE_SKIPPED",
            "params": {},
            "error": "ERR_PROVIDER_LOCAL_PROBE_SKIPPED",
            "checked_at": db.now(),
        }
    if is_airgapped_offline() and is_cloud_model(row):
        res = {
            **base_meta,
            "ok": False,
            "status": "blocked_airgapped",
            "http_status": None,
            "auth_invalid": False,
            "latency_ms": 0,
            "error_code": "ERR_AIRGAPPED_OFFLINE",
            "params": {},
            "error": "ERR_AIRGAPPED_OFFLINE",
            "checked_at": db.now(),
        }
        _save_health_entry(row["id"], res)
        return res

    raw_base = str(row.get("base_url") or "").strip()
    if raw_base.startswith("__ondevice_port__:"):
        port_part = raw_base.split(":", 1)[1] if ":" in raw_base else "8080"
        raw_base = f"http://127.0.0.1:{int(port_part or 8080)}/v1"
    clean_base = raw_base.rstrip("/")
    if not clean_base:
        clean_base = "https://api.anthropic.com" if row.get("provider") == "anthropic" else "https://api.openai.com/v1"

    allow_lan = is_allow_lan_services()
    url_code, url_params = _validate_discover_url_code(clean_base, allow_lan=allow_lan)
    if url_code:
        res = {
            **base_meta,
            "ok": False,
            "status": "blocked_ssrf",
            "http_status": None,
            "auth_invalid": False,
            "latency_ms": 0,
            "error_code": url_code,
            "params": url_params,
            "error": url_code,
            "checked_at": db.now(),
        }
        _save_health_entry(row["id"], res)
        return res

    api_key = (get_api_key(row["id"]) or "").strip()
    if not is_local_model(row) and not api_key:
        res = {
            **base_meta,
            "ok": False,
            "status": "missing_key",
            "http_status": None,
            "auth_invalid": True,
            "latency_ms": 0,
            "error_code": "ERR_PROVIDER_API_KEY_MISSING",
            "params": {},
            "error": "ERR_PROVIDER_API_KEY_MISSING",
            "checked_at": db.now(),
        }
        _save_health_entry(row["id"], res)
        return res

    t0 = time.perf_counter()
    proto = str(row.get("provider") or "openai").strip().lower()
    if "generativelanguage.googleapis.com" in clean_base.lower() and not clean_base.lower().endswith("/openai"):
        proto = "gemini"

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=6.0), follow_redirects=False) as client:
            if proto == "anthropic":
                anth_root = clean_base[:-3] if clean_base.lower().endswith("/v1") else clean_base
                url = f"{anth_root}/v1/models"
                hdrs = {
                    "Accept": "application/json",
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                }
                resp = await _safe_discover_get(client, url, headers=hdrs, allow_lan=allow_lan)
            elif proto == "gemini":
                gem_root = clean_base[:-7] if clean_base.lower().endswith("/models") else clean_base
                resp = await _safe_discover_get(
                    client,
                    f"{gem_root}/models",
                    params={"key": api_key},
                    headers={"Accept": "application/json"},
                    allow_lan=allow_lan,
                )
            else:
                hdrs = {"Accept": "application/json"}
                if api_key:
                    hdrs["Authorization"] = f"Bearer {api_key}"
                    if ".openai.azure.com" in clean_base.lower():
                        hdrs["api-key"] = api_key
                probe_url = clean_base if clean_base.lower().endswith("/models") else f"{clean_base}/models"
                resp = await _safe_discover_get(client, probe_url, headers=hdrs, allow_lan=allow_lan)

        lat_ms = int((time.perf_counter() - t0) * 1000)
        code = int(resp.status_code)
        if 200 <= code < 300:
            res = {
                **base_meta,
                "ok": True,
                "status": "healthy",
                "http_status": code,
                "auth_invalid": False,
                "latency_ms": lat_ms,
                "error": "",
                "checked_at": db.now(),
            }
            _save_health_entry(row["id"], res)
            return res
        if code in (401, 403):
            snippet = _sanitize_discover_error(resp.text[:180], extra_secrets=[api_key] if api_key else None)
            res = {
                **base_meta,
                "ok": False,
                "status": "auth_invalid",
                "http_status": code,
                "auth_invalid": True,
                "latency_ms": lat_ms,
                "error_code": "ERR_PROVIDER_AUTH_HTTP_ERROR",
                "params": {"status": code, "reason": snippet},
                "error": f"HTTP {code}: {snippet}" if snippet else f"HTTP {code}",
                "checked_at": db.now(),
            }
            _save_health_entry(row["id"], res)
            return res
        if code in (404, 405, 501):
            # 部分网关不开放 GET /models，回退最小推理探测
            fallback_res = await test_model(row["id"])
            res = {
                **base_meta,
                "ok": bool(fallback_res.get("ok")),
                "status": str(fallback_res.get("status") or ("healthy" if fallback_res.get("ok") else "error")),
                "http_status": fallback_res.get("http_status"),
                "auth_invalid": bool(fallback_res.get("auth_invalid")),
                "latency_ms": fallback_res.get("latency_ms", lat_ms),
                "error": _sanitize_discover_error(fallback_res.get("error") or "", extra_secrets=[api_key] if api_key else None),
                "checked_at": db.now(),
            }
            _save_health_entry(row["id"], res)
            return res
        snippet = _sanitize_discover_error(resp.text[:180], extra_secrets=[api_key] if api_key else None)
        res = {
            **base_meta,
            "ok": False,
            "status": "rate_limited" if code == 429 else "unreachable",
            "http_status": code,
            "auth_invalid": False,
            "latency_ms": lat_ms,
            "error": f"HTTP {code}" + (f"：{snippet}" if snippet else ""),
            "checked_at": db.now(),
        }
        _save_health_entry(row["id"], res)
        return res
    except Exception as e:  # noqa: BLE001
        lat_ms = int((time.perf_counter() - t0) * 1000)
        clean_err = _sanitize_discover_error(str(e), extra_secrets=[api_key] if api_key else None)
        code = _extract_http_status_from_error(clean_err)
        auth_bad = code in (401, 403)
        res = {
            **base_meta,
            "ok": False,
            "status": "auth_invalid" if auth_bad else "unreachable",
            "http_status": code,
            "auth_invalid": auth_bad,
            "latency_ms": lat_ms,
            "error": clean_err,
            "checked_at": db.now(),
        }
        _save_health_entry(row["id"], res)
        return res


async def health_check_models(
    model_ids: list[str] | None = None,
    *,
    include_local: bool = False,
) -> dict:
    """并发一键验活已配置模型账号，汇总健康、401/403 密钥失效与其他异常条目。"""
    import asyncio

    all_rows = db.q("SELECT * FROM models ORDER BY created")
    if model_ids:
        wanted = set(model_ids)
        targets = [r for r in all_rows if r["id"] in wanted]
    else:
        targets = [r for r in all_rows if r["id"] != "mock" and str(r.get("provider") or "").lower() != "mock"]

    sem = asyncio.Semaphore(5)

    async def _run_one(mid: str) -> dict:
        async with sem:
            return await probe_model_health(mid, include_local=include_local)

    results = list(await asyncio.gather(*(_run_one(r["id"]) for r in targets))) if targets else []
    healthy_count = sum(1 for r in results if r.get("ok") is True)
    invalid_key_count = sum(1 for r in results if r.get("auth_invalid") is True)
    skipped_local_count = sum(1 for r in results if r.get("status") == "skipped_local")
    error_count = sum(1 for r in results if r.get("ok") is False)
    return {
        "ok": True,
        "checked": len(results) - skipped_local_count,
        "total": len(results),
        "healthy_count": healthy_count,
        "invalid_key_count": invalid_key_count,
        "error_count": error_count,
        "skipped_local_count": skipped_local_count,
        "results": results,
    }


async def rerank_documents(query: str, documents: list[str], *, top_n: int | None = None) -> list[dict] | None:
    """若用户配置了独立 Reranker 模型（非 mock 且未被仅本地/预算熔断），调用 Cross-Encoder 接口重排；否则返回 None。"""
    if not documents:
        return []
    llm = llm_for("rerank")
    if llm.id == "mock" or llm.model.get("provider") == "mock":
        return None
    return await llm.rerank(query, documents, top_n=top_n)


__all__ = ["LLM", "BudgetExceededError", "llm_for", "llm_by_id", "embed_texts", "rerank_documents", "TASKS", "PRESETS", "ensure_defaults",
           "Message", "ToolSpec", "ChatRequest", "record_trace"]
