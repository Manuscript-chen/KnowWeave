"""双轨预算闸门与后台本地模型禁用锁深模块（ADR-0005）。"""
from __future__ import annotations

from datetime import timedelta
from typing import Callable

from .. import config, db
from ..errors import DomainValueError
from .base import BudgetExceededError, ProviderError, Usage

_AUX_BG_TASKS = frozenset({"summarize", "extract", "title", "verify", "filter", "memory", "embed", "rerank"})

_PURPOSE_TO_BG_TASK: dict[str, str] = {
    "mem_consolidate": "memory",
    "mem_extract": "memory",
    "mem_session_summary": "memory",
    "mem_triples": "memory",
    "mem_card": "memory",
    "mem_evolve": "memory",
    "memory": "memory",
    "embed": "embed",
    "rerank": "rerank",
    "title": "title",
    "summarize": "summarize",
    "compact": "summarize",
    "report": "summarize",
    "media_study_pack": "summarize",
    "extract": "extract",
    "filter": "filter",
    "ctx_filter": "filter",
    "ctx_compress": "filter",
    "contextualize": "filter",
    "verify": "verify",
    "recommendations": "summarize",
}

DEFAULT_REFERENCE_PRICING: dict[str, dict] = {
    "gpt-4o": {"label": "OpenAI GPT-4o", "price_in": 2.5, "price_out": 10.0},
    "gpt-4o-mini": {"label": "OpenAI GPT-4o mini", "price_in": 0.15, "price_out": 0.60},
    "gpt-4.1": {"label": "OpenAI GPT-4.1", "price_in": 2.0, "price_out": 8.0},
    "gpt-4.1-mini": {"label": "OpenAI GPT-4.1 mini", "price_in": 0.40, "price_out": 1.60},
    "claude-sonnet-4": {"label": "Claude Sonnet 4", "price_in": 3.0, "price_out": 15.0},
    "claude-3-7-sonnet": {"label": "Claude 3.7 Sonnet", "price_in": 3.0, "price_out": 15.0},
    "claude-3-5-sonnet": {"label": "Claude 3.5 Sonnet", "price_in": 3.0, "price_out": 15.0},
    "deepseek-chat": {"label": "DeepSeek Chat", "price_in": 0.27, "price_out": 1.10},
    "deepseek-reasoner": {"label": "DeepSeek Reasoner", "price_in": 0.55, "price_out": 2.19},
    "qwen-max": {"label": "通义千问 Qwen-Max", "price_in": 1.60, "price_out": 6.40},
    "qwen-plus": {"label": "通义千问 Qwen-Plus", "price_in": 0.40, "price_out": 1.20},
    "qwen-turbo": {"label": "通义千问 Qwen-Turbo", "price_in": 0.05, "price_out": 0.20},
    "qwen3": {"label": "通义千问 Qwen3", "price_in": 0.30, "price_out": 1.20},
    "glm-4": {"label": "智谱 GLM-4（按量）", "price_in": 0.50, "price_out": 1.50},
    "gemini-2.5-pro": {"label": "Gemini 2.5 Pro", "price_in": 1.25, "price_out": 10.0},
    "gemini-2.5-flash": {"label": "Gemini 2.5 Flash", "price_in": 0.15, "price_out": 0.60},
    "text-embedding-3-small": {"label": "OpenAI Embedding 3 Small", "price_in": 0.02, "price_out": 0.0, "price_embed": 0.02},
    "text-embedding-v3": {"label": "DashScope Embedding v3", "price_in": 0.07, "price_out": 0.0, "price_embed": 0.07},
    "bge-m3": {"label": "BGE-M3 Embedding", "price_in": 0.01, "price_out": 0.0, "price_embed": 0.01},
    "bge-reranker": {"label": "BGE Reranker", "price_in": 0.05, "price_out": 0.0, "price_rerank": 0.05},
}


def is_local_model_explicitly_routed(
    model_id: str,
    task: str | None = None,
    *,
    routes: dict[str, str] | None = None,
    get_routes_fn: Callable[[], dict[str, str]] | None = None,
) -> bool:
    """判断本地模型是否被用户显式选作当前任务的有效路由。"""
    if not model_id or model_id == "mock":
        return False
    if routes is not None:
        r = routes
    elif get_routes_fn is not None:
        r = get_routes_fn()
    else:
        from . import registry as _reg
        r = _reg.get_routes()
    t = str(task or "").strip().lower()
    if t in _AUX_BG_TASKS:
        return r.get(t) == model_id
    if t:
        return r.get(t) == model_id or r.get("chat") == model_id
    return any(v == model_id for v in r.values())


def check_local_model_lock(
    model: dict | None,
    *,
    task: str | None = None,
    purpose: str | None = None,
    explicit_override: bool = False,
) -> None:
    """后台本地模型绝对禁用锁：未显式路由本地模型时，禁止向本机 Ollama 等推理端口发起任何请求。"""
    from . import registry as _reg
    if not _reg.is_local_model(model):
        return
    p_low = str(purpose or "").strip().lower()
    if p_low == "test":
        return
    t_low = str(task or "").strip().lower()
    bg_task = _PURPOSE_TO_BG_TASK.get(p_low) or ("memory" if p_low.startswith("mem_") else "") or (t_low if t_low in _AUX_BG_TASKS else "")
    mid = str((model or {}).get("id") or "")
    routes = _reg.get_routes()
    if bg_task:
        if routes.get(bg_task) != mid:
            raise ProviderError(
                "ERR_PROVIDER_LOCAL_LOCK_BG",
                status_code=403,
                params={"task": bg_task},
            )
        return
    if explicit_override:
        return
    if not is_local_model_explicitly_routed(mid, t_low or "chat", routes=routes):
        raise ProviderError("ERR_PROVIDER_LOCAL_LOCK_UNROUTED", status_code=403)


def get_budget_config() -> dict:
    """读取预算双轨配置，并与历史 harness.daily_usd_limit / daily_call_limit 保持双向一致。"""
    hs = db.get_setting("harness", {}) or {}
    if not isinstance(hs, dict):
        hs = {}
    saved = db.get_setting("dual_track_budget", {}) or {}
    if not isinstance(saved, dict):
        saved = {}

    payg_usd = float(saved.get("payg_daily_usd_limit", 0.0) or 0.0)
    if "daily_usd_limit" in hs and hs.get("daily_usd_limit") is not None:
        payg_usd = float(hs.get("daily_usd_limit") or 0.0)
    aux_calls = int(saved.get("aux_daily_call_limit", 0) or 0)
    if "daily_call_limit" in hs and hs.get("daily_call_limit") is not None:
        aux_calls = int(hs.get("daily_call_limit") or 0)
    aux_use_paid = bool(hs.get("aux_use_paid_model", saved.get("aux_use_paid_model", True)))

    raw_pt = saved.get("price_table") if isinstance(saved.get("price_table"), dict) else {}
    clean_pt: dict[str, dict] = {}
    for k, v in raw_pt.items():
        if isinstance(v, dict) and str(k).strip():
            clean_pt[str(k).strip()] = {
                "label": str(v.get("label") or ""),
                "price_in": max(0.0, float(v.get("price_in") or 0.0)),
                "price_out": max(0.0, float(v.get("price_out") or 0.0)),
                "price_embed": None if v.get("price_embed") is None else max(0.0, float(v.get("price_embed") or 0.0)),
                "price_rerank": None if v.get("price_rerank") is None else max(0.0, float(v.get("price_rerank") or 0.0)),
            }

    return {
        "subscription_daily_call_limit": max(0, int(saved.get("subscription_daily_call_limit") or 0)),
        "subscription_daily_token_limit": max(0, int(saved.get("subscription_daily_token_limit") or 0)),
        "payg_daily_usd_limit": max(0.0, payg_usd),
        "aux_daily_call_limit": max(0, aux_calls),
        "aux_use_paid_model": aux_use_paid,
        "price_table": clean_pt,
        "rollover_hour": config.get_rollover_hour(),
    }


def save_budget_config(changes: dict) -> dict:
    """严格经 Pydantic 校验并持久化预算双轨配置与可编辑参考价目表，同时同步到 harness 历史字段。"""
    cur = get_budget_config()
    merged_pt = dict(cur.get("price_table") or {})
    if "price_table" in changes:
        inc_pt = changes.get("price_table")
        if not isinstance(inc_pt, dict):
            raise DomainValueError("ERR_BUDGET_PRICE_TABLE_INVALID")
        if changes.get("replace_price_table"):
            merged_pt = {}
        for k, v in inc_pt.items():
            key_s = str(k or "").strip()
            if not key_s:
                continue
            if v is None:
                merged_pt.pop(key_s, None)
            else:
                merged_pt[key_s] = v

    candidate = {
        "subscription_daily_call_limit": changes.get("subscription_daily_call_limit", cur["subscription_daily_call_limit"]),
        "subscription_daily_token_limit": changes.get("subscription_daily_token_limit", cur["subscription_daily_token_limit"]),
        "payg_daily_usd_limit": changes.get(
            "payg_daily_usd_limit",
            changes.get("daily_usd_limit", cur["payg_daily_usd_limit"]),
        ),
        "aux_daily_call_limit": changes.get(
            "aux_daily_call_limit",
            changes.get("daily_call_limit", cur["aux_daily_call_limit"]),
        ),
        "aux_use_paid_model": changes.get("aux_use_paid_model", cur["aux_use_paid_model"]),
        "price_table": merged_pt,
    }
    validated = config.DualTrackBudgetConfigSchema.model_validate(candidate)
    dumped = validated.model_dump()
    with db.tx():
        db.set_setting("dual_track_budget", dumped)
        hs = dict(db.get_setting("harness", {}) or {})
        hs["daily_usd_limit"] = float(dumped["payg_daily_usd_limit"])
        hs["daily_call_limit"] = int(dumped["aux_daily_call_limit"])
        hs["aux_use_paid_model"] = bool(dumped["aux_use_paid_model"])
        db.set_setting("harness", hs)
    return get_budget_config()


def _match_price_entry(table: dict[str, dict], model_id: str, model_name: str) -> tuple[dict | None, str]:
    if not table:
        return None, ""
    if model_id and model_id in table:
        return table[model_id], f"id:{model_id}"
    m_low = (model_name or "").strip().lower()
    if not m_low:
        return None, ""
    low_map = {k.strip().lower(): (k, v) for k, v in table.items() if isinstance(v, dict)}
    if m_low in low_map:
        orig_k, val = low_map[m_low]
        return val, f"exact:{orig_k}"
    best_k = ""
    best_v = None
    for lk, (orig_k, val) in low_map.items():
        if lk == "default_payg":
            continue
        if m_low.startswith(lk) or lk in m_low:
            if len(lk) > len(best_k):
                best_k = orig_k
                best_v = val
    if best_v is not None:
        return best_v, f"pattern:{best_k}"
    return None, ""


def _format_pricing_entry(entry: dict, source: str) -> dict:
    pin = max(0.0, float(entry.get("price_in") or 0.0))
    pout = max(0.0, float(entry.get("price_out") or 0.0))
    pemb = max(0.0, float(entry["price_embed"])) if entry.get("price_embed") is not None else pin
    prer = max(0.0, float(entry["price_rerank"])) if entry.get("price_rerank") is not None else pin
    return {"price_in": pin, "price_out": pout, "price_embed": pemb, "price_rerank": prer, "source": source}


def resolve_model_pricing(model: dict | None, budget_cfg: dict | None = None) -> dict:
    """解析模型生效参考单价（USD / 1M Tokens）。包月/免费/本地轨恒为 0，严禁造假美元账。"""
    from . import registry as _reg
    if not model or _reg.model_billing_track(model) != "payg":
        return {"price_in": 0.0, "price_out": 0.0, "price_embed": 0.0, "price_rerank": 0.0, "source": "quota_no_usd"}

    cfg_b = budget_cfg if budget_cfg is not None else get_budget_config()
    user_pt = cfg_b.get("price_table") or {}
    mid = str(model.get("id") or "")
    mname = str(model.get("model") or "")

    if mid and mid in user_pt and isinstance(user_pt[mid], dict):
        return _format_pricing_entry(user_pt[mid], f"user:{mid}")

    m_low = mname.strip().lower()
    user_low = {k.strip().lower(): (k, v) for k, v in user_pt.items() if isinstance(v, dict)}
    if m_low and m_low in user_low:
        orig_k, e = user_low[m_low]
        return _format_pricing_entry(e, f"user:{orig_k}")

    raw_pin = max(0.0, float(model.get("price_in") or 0.0))
    raw_pout = max(0.0, float(model.get("price_out") or 0.0))
    if raw_pin > 0.0 or raw_pout > 0.0:
        return {"price_in": raw_pin, "price_out": raw_pout, "price_embed": raw_pin, "price_rerank": raw_pin, "source": "model"}

    hit_u, src_u = _match_price_entry(user_pt, "", mname)
    if hit_u is not None:
        return _format_pricing_entry(hit_u, f"user_{src_u}")

    hit_d, src_d = _match_price_entry(DEFAULT_REFERENCE_PRICING, "", mname)
    if hit_d is not None:
        return _format_pricing_entry(hit_d, f"ref_{src_d}")

    if "default_payg" in user_low:
        _, e = user_low["default_payg"]
        return _format_pricing_entry(e, "user:default_payg")

    return {"price_in": 0.0, "price_out": 0.0, "price_embed": 0.0, "price_rerank": 0.0, "source": "unset"}


def compute_usage_cost_for_model(model: dict | None, u: Usage, *, kind: str = "llm", budget_cfg: dict | None = None) -> float:
    """按计费轨道与可编辑参考价目表计算单次调用参考费用；非按量轨恒返回 0.0。"""
    from . import registry as _reg
    if not model or _reg.model_billing_track(model) != "payg":
        return 0.0
    pr = resolve_model_pricing(model, budget_cfg=budget_cfg)
    if kind == "embed":
        return max(0.0, (max(0, int(u.input or 0)) * pr["price_embed"]) / 1e6)
    if kind == "rerank":
        return max(0.0, (max(0, int(u.input or 0)) * pr["price_rerank"]) / 1e6)
    pin = pr["price_in"]
    pout = pr["price_out"]
    cached = max(0, int(u.cached or 0))
    cache_write = max(0, int(getattr(u, "cache_write", 0) or 0))
    uncached = max(0, int(u.input or 0) - cached - cache_write)
    out_t = max(0, int(u.output or 0))
    return max(0.0, (uncached * pin + cached * pin * 0.1 + cache_write * pin * 1.25 + out_t * pout) / 1e6)


def _classify_budget_category(kind: str, name: str) -> str:
    k = str(kind or "").strip().lower()
    n = str(name or "").strip().lower()
    if k == "embed" or n == "embed":
        return "embed"
    if k == "rerank" or n == "rerank":
        return "rerank"
    if n in ("chat", "tutor", "feynman", "quiz", "reading", "media_qa"):
        return "chat"
    if n in ("summarize", "compact", "report", "media_study_pack"):
        return "summarize"
    if n.startswith("mem_") or n in ("memory", "extract"):
        return "memory"
    return "other"


def get_budget_status() -> dict:
    """汇总今日双轨 AI 模型消耗与用户预算防护状态（按统一逻辑日 rollover_hour 计算）。"""
    from . import registry as _reg

    cfg_b = get_budget_config()
    daily_usd_limit = float(cfg_b["payg_daily_usd_limit"])
    daily_call_limit = int(cfg_b["aux_daily_call_limit"])
    aux_use_paid = bool(cfg_b["aux_use_paid_model"])
    sub_call_limit = int(cfg_b["subscription_daily_call_limit"])
    sub_token_limit = int(cfg_b["subscription_daily_token_limit"])

    rollover_h = config.get_rollover_hour()
    today_date = config.logical_today(rollover_hour=rollover_h)
    start_utc, end_utc = config.logical_day_bounds_utc(today_date, rollover_hour=rollover_h)
    pad_since = (start_utc - timedelta(days=1)).isoformat(timespec="seconds")
    pad_until = (end_utc + timedelta(days=1)).isoformat(timespec="seconds")
    raw_rows = db.q(
        "SELECT kind, name, model_id, tokens_in, tokens_out, tokens_cached, cost, created "
        "FROM traces WHERE kind IN ('llm', 'embed', 'rerank') AND created >= ? AND created <= ?",
        (pad_since, pad_until),
    )

    models_by_id = {m["id"]: m for m in db.q("SELECT * FROM models")}
    today_calls = 0
    aux_calls = 0
    today_tin = 0
    today_tout = 0
    today_tcached = 0
    today_cost_raw = 0.0
    today_aux_cost_raw = 0.0
    _interactive_names = {"chat", "tutor", "feynman", "quiz", "reading", "test"}

    sub_calls = 0
    sub_tokens = 0
    payg_calls = 0
    payg_tokens = 0
    payg_cost_raw = 0.0
    payg_breakdown: dict[str, dict] = {
        k: {"calls": 0, "tokens": 0, "cost": 0.0}
        for k in ("chat", "summarize", "memory", "embed", "rerank", "other")
    }
    per_model: dict[str, dict] = {}

    for r in raw_rows:
        dt_utc = config.parse_utc_dt(r.get("created"))
        if dt_utc is None or not (start_utc <= dt_utc < end_utc):
            continue
        kind = str(r.get("kind") or "llm")
        name = str(r.get("name") or "")
        mid = str(r.get("model_id") or "")
        m_row = models_by_id.get(mid)
        b_mode = _reg.infer_model_billing_mode(m_row) if m_row else "free"
        b_track = "payg" if (m_row and _reg.model_billing_track(m_row) == "payg") else "quota"

        tin = max(0, int(r.get("tokens_in") or 0))
        tout = max(0, int(r.get("tokens_out") or 0))
        tcached = max(0, int(r.get("tokens_cached") or 0))
        tot_tok = tin + tout
        rec_cost = max(0.0, float(r.get("cost") or 0.0))

        if b_track == "payg":
            if rec_cost > 0.0:
                eff_cost = rec_cost
            elif tot_tok > 0:
                eff_cost = compute_usage_cost_for_model(m_row, Usage(input=tin, output=tout, cached=tcached), kind=kind, budget_cfg=cfg_b)
            else:
                eff_cost = 0.0
        else:
            eff_cost = rec_cost if (mid == "mock" or m_row is None) else 0.0

        today_calls += 1
        today_tin += tin
        today_tout += tout
        today_tcached += tcached
        today_cost_raw += eff_cost
        is_interactive = (kind == "llm" and name in _interactive_names)
        if not is_interactive:
            aux_calls += 1
            today_aux_cost_raw += eff_cost

        if mid:
            pm = per_model.get(mid)
            if pm is None:
                pm = {
                    "model_id": mid,
                    "name": (m_row.get("name") if m_row else mid) or mid,
                    "billing_mode": b_mode,
                    "billing_track": b_track,
                    "show_usd": b_track == "payg",
                    "calls": 0,
                    "tokens_in": 0,
                    "tokens_out": 0,
                    "tokens_total": 0,
                    "cost": 0.0,
                }
                per_model[mid] = pm
            pm["calls"] += 1
            pm["tokens_in"] += tin
            pm["tokens_out"] += tout
            pm["tokens_total"] += tot_tok
            pm["cost"] = round(pm["cost"] + (eff_cost if b_track == "payg" else 0.0), 6)

        if b_mode == "subscription" or (b_mode == "free" and mid != "mock"):
            if name != "test":
                sub_calls += 1
                sub_tokens += tot_tok
        elif b_track == "payg":
            payg_calls += 1
            payg_tokens += tot_tok
            payg_cost_raw += eff_cost
            cat = _classify_budget_category(kind, name)
            bk = payg_breakdown[cat]
            bk["calls"] += 1
            bk["tokens"] += tot_tok
            bk["cost"] = round(bk["cost"] + eff_cost, 6)

    today_cost = round(max(0.0, today_cost_raw), 6)
    payg_cost = round(max(0.0, payg_cost_raw), 6)

    sub_calls_exceeded = bool(sub_call_limit > 0 and sub_calls >= sub_call_limit)
    sub_tokens_exceeded = bool(sub_token_limit > 0 and sub_tokens >= sub_token_limit)
    sub_exceeded = sub_calls_exceeded or sub_tokens_exceeded
    sub_reason = "call_limit" if sub_calls_exceeded else ("token_limit" if sub_tokens_exceeded else "")

    payg_exceeded = bool(daily_usd_limit > 0 and payg_cost >= daily_usd_limit)
    usd_exceeded = bool(daily_usd_limit > 0 and max(payg_cost, today_cost) >= daily_usd_limit)
    calls_exceeded = bool(daily_call_limit > 0 and aux_calls >= daily_call_limit)

    return {
        "logical_date": today_date.isoformat(),
        "rollover_hour": rollover_h,
        "next_reset_at": end_utc.isoformat(timespec="seconds"),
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
        "bg_throttled": usd_exceeded or calls_exceeded or sub_exceeded,
        "subscription": {
            "track": "quota",
            "show_usd": False,
            "calls": sub_calls,
            "call_limit": sub_call_limit,
            "call_ratio": round(min(1.0, sub_calls / sub_call_limit), 4) if sub_call_limit > 0 else 0.0,
            "tokens": sub_tokens,
            "token_limit": sub_token_limit,
            "token_ratio": round(min(1.0, sub_tokens / sub_token_limit), 4) if sub_token_limit > 0 else 0.0,
            "calls_exceeded": sub_calls_exceeded,
            "tokens_exceeded": sub_tokens_exceeded,
            "exceeded": sub_exceeded,
            "reason": sub_reason,
        },
        "payg": {
            "track": "payg",
            "show_usd": True,
            "calls": payg_calls,
            "tokens": payg_tokens,
            "cost": payg_cost,
            "usd_limit": daily_usd_limit,
            "usd_ratio": round(min(1.0, payg_cost / daily_usd_limit), 4) if daily_usd_limit > 0 else 0.0,
            "exceeded": payg_exceeded,
            "breakdown": payg_breakdown,
        },
        "per_model": per_model,
    }


def check_budget_gate(model: dict | None, *, purpose: str | None = None) -> None:
    """预算双轨硬闸门：在发出任何上游网络请求前校验包月轨配额或按量轨金额红线，越线即抛 BudgetExceededError。"""
    from . import registry as _reg
    if not model:
        return
    mid = str(model.get("id") or "")
    if mid == "mock" or str(model.get("provider") or "").lower() == "mock":
        return
    if (purpose or "").strip().lower() == "test":
        return

    st = get_budget_status()
    mode = _reg.infer_model_billing_mode(model)
    track = _reg.model_billing_track(model)

    if track == "quota":
        ex = model.get("extra")
        if isinstance(ex, str):
            ex = config.loads(ex, {}) or {}
        pm = (st.get("per_model") or {}).get(mid) or {}
        if isinstance(ex, dict):
            m_call_lim = max(0, int(ex.get("daily_call_limit") or 0))
            m_tok_lim = max(0, int(ex.get("daily_token_limit") or 0))
            if m_call_lim > 0 and int(pm.get("calls") or 0) >= m_call_lim:
                raise BudgetExceededError(
                    "ERR_BUDGET_MODEL_CALL_LIMIT",
                    track="subscription",
                    reason="model_call_limit",
                    budget_status=st,
                    params={
                        "model": str(model.get("name") or mid),
                        "used": int(pm.get("calls", 0)),
                        "limit": m_call_lim,
                        "rollover": f"{st['rollover_hour']:02d}:00",
                    },
                )
            if m_tok_lim > 0 and int(pm.get("tokens_total") or 0) >= m_tok_lim:
                raise BudgetExceededError(
                    "ERR_BUDGET_MODEL_TOKEN_LIMIT",
                    track="subscription",
                    reason="model_token_limit",
                    budget_status=st,
                    params={
                        "model": str(model.get("name") or mid),
                        "used": int(pm.get("tokens_total", 0)),
                        "limit": m_tok_lim,
                        "rollover": f"{st['rollover_hour']:02d}:00",
                    },
                )
        if mode in ("subscription", "free"):
            sub = st.get("subscription") or {}
            if sub.get("exceeded"):
                rsn = sub.get("reason") or "quota_limit"
                if rsn == "call_limit":
                    raise BudgetExceededError(
                        "ERR_BUDGET_SUB_CALL_LIMIT",
                        track="subscription",
                        reason=rsn,
                        budget_status=st,
                        params={
                            "used": int(sub.get("calls", 0)),
                            "limit": int(sub.get("call_limit", 0)),
                            "rollover": f"{st['rollover_hour']:02d}:00",
                        },
                    )
                raise BudgetExceededError(
                    "ERR_BUDGET_SUB_TOKEN_LIMIT",
                    track="subscription",
                    reason=rsn,
                    budget_status=st,
                    params={
                        "used": int(sub.get("tokens", 0)),
                        "limit": int(sub.get("token_limit", 0)),
                        "rollover": f"{st['rollover_hour']:02d}:00",
                    },
                )
    else:
        payg = st.get("payg") or {}
        if payg.get("exceeded"):
            raise BudgetExceededError(
                "ERR_BUDGET_PAYG_USD_LIMIT",
                track="payg",
                reason="usd_limit",
                budget_status=st,
                params={
                    "used": f"{payg.get('cost', 0.0):.4f}",
                    "limit": f"{payg.get('usd_limit', 0.0):.4f}",
                    "rollover": f"{st['rollover_hour']:02d}:00",
                },
            )


def is_model_track_throttled(model: dict | None, budget: dict) -> bool:
    from . import registry as _reg
    if not model or model.get("id") == "mock" or str(model.get("provider") or "").lower() == "mock":
        return False
    if budget.get("calls_exceeded"):
        return True
    track = _reg.model_billing_track(model)
    if track == "payg":
        return bool((budget.get("payg") or {}).get("exceeded") or budget.get("usd_exceeded"))
    mode = _reg.infer_model_billing_mode(model)
    if mode in ("subscription", "free"):
        return bool((budget.get("subscription") or {}).get("exceeded"))
    return False
