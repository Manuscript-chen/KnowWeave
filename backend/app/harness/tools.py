"""工具注册表与权限策略（auto / ask / deny）。

工具处理函数签名：async def handler(args: dict, ctx: ToolContext) -> str
检索类工具会把命中的资料登记到 ctx.sources，模型用 [n] 引用。
"""
from __future__ import annotations

import ast
import io
import json
import logging
import math
import re
import tokenize
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .. import db
from ..providers.base import ToolSpec
from ..util import count_tokens, excerpt_around_query, truncate_tokens
from .diagnostics import SPILL_TOKEN_THRESHOLD

log = logging.getLogger(__name__)


@dataclass
class ToolContext:
    session_id: str | None = None
    run_id: str | None = None
    mode: str | None = None
    sources: list[dict] = field(default_factory=list)     # [{n, title, text, type, ref}]
    strategy: object | None = None                        # 当前记忆策略（处理记忆工具）
    kb_ids: list[str] | None = None
    extra: dict = field(default_factory=dict)

    def add_source(self, title: str, text: str, type_: str, ref: str) -> int:
        for s in self.sources:
            if s["ref"] == ref:
                return s["n"]
        n = len(self.sources) + 1
        self.sources.append({"n": n, "title": title, "text": text, "type": type_, "ref": ref})
        return n


Handler = Callable[[dict, ToolContext], Awaitable[str]]


@dataclass
class Tool:
    spec: ToolSpec
    handler: Handler
    category: str = "general"
    default_policy: str = "auto"


_TOOLS: dict[str, Tool] = {}


def tool(name: str, description: str, params: dict, required: list[str] | None = None, category="general", policy="auto"):
    schema = {"type": "object", "properties": params, "required": required or []}

    def deco(fn: Handler):
        _TOOLS[name] = Tool(ToolSpec(name, description, schema), fn, category, policy)
        return fn
    return deco


_NOTE_WRITE_TOOLS = {
    "create_note", "update_note", "append_note", "write_note_outline",
    "curate_vault", "manage_vault_folders",
}

# 纯只读无副作用工具集合：单轮并发调用时可安全并行执行，显著降低多源检索延迟
READ_ONLY_TOOLS: frozenset[str] = frozenset({
    "search_notes", "read_note", "audit_vault", "search_kb", "get_concept", "expand_neighbors",
    "learning_path", "get_wrong_questions", "get_logic_dag", "calculate",
    "verify_math", "symbolic_series", "find_isomorphism", "web_search", "web_fetch",
    "list_user_files", "read_user_file", "list_project_files", "search_project", "read_project_file",
    "search_store_packs", "read_tool_output", "read_tool_spill", "search_past_sessions",
    "load_skill", "discover_extra_tools", "export_flashcards", "search_visual_example",
})

SPILL_CHAR_THRESHOLD = 9600
_VALID_SPILL_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,64}$")
_NO_SPILL_TOOLS: frozenset[str] = frozenset({"read_tool_output", "read_tool_spill"})

TOOL_TIMEOUTS: dict[str, float] = {
    "delegate_subsession": 60.0,
    "audit_vault": 35.0,
    "curate_vault": 60.0,
    "manage_vault_folders": 30.0,
    "verify_code_snippet": 20.0,
    "run_project_check": 45.0,
    "web_search": 18.0,
    "web_fetch": 18.0,
    "search_visual_example": 20.0,
    "calculate": 12.0,
    "verify_math": 12.0,
    "symbolic_series": 12.0,
}


def is_read_only(name: str) -> bool:
    return name in READ_ONLY_TOOLS


def get_tool_timeout(name: str) -> float:
    if name in TOOL_TIMEOUTS:
        return TOOL_TIMEOUTS[name]
    if str(name or "").startswith("mcp:"):
        return 20.0
    return 15.0


def get_policy(name: str) -> str:
    row = db.q1("SELECT policy FROM tool_policies WHERE tool=?", (name,))
    if row and row["policy"] == "deny":
        return "deny"
    if name in _NOTE_WRITE_TOOLS:
        try:
            prefs = db.get_setting("user_preferences", {}) or {}
            inter = (prefs.get("interaction") or {}) if isinstance(prefs, dict) else {}
            priv = (prefs.get("privacy") or {}) if isinstance(prefs, dict) else {}
            if "confirm_note_write" in inter:
                return "ask" if inter.get("confirm_note_write") else (row["policy"] if row and row["policy"] == "deny" else "auto")
            if "confirm_note_write" in priv:
                return "ask" if priv.get("confirm_note_write") else (row["policy"] if row and row["policy"] == "deny" else "auto")
        except Exception:  # noqa: BLE001
            log.debug("Failed reading confirm_note_write preference in get_policy", exc_info=True)
    if row:
        return row["policy"]
    t = _TOOLS.get(name)
    return t.default_policy if t else "auto"


def get_effective_policy(
    name: str,
    mode: str | None = None,
    args: dict | None = None,
    *,
    session_id: str | None = None,
) -> tuple[str, str | None]:
    """合并用户级工具权限策略、当前对话模式预设策略与分层安全/只读权限引擎，返回 (policy, denial_reason)。"""
    from . import permissions

    base_pol = get_policy(name)
    # write_note_outline(action="create") 只写入 study_drafts 待审草稿箱（0 写盘，已有草稿箱人工审批），
    # 不受 confirm_note_write 弹窗阻塞；仅 action="append"（真实改盘已有笔记）才走审批。
    if (
        name == "write_note_outline"
        and base_pol == "ask"
        and str((args or {}).get("action") or "create").strip().lower() != "append"
    ):
        base_pol = "auto"
    # manage_vault_folders(action="list") 为纯只读目录浏览，免审批弹窗；其余目录变更仍严格走 ask/deny
    if (
        name == "manage_vault_folders"
        and base_pol == "ask"
        and str((args or {}).get("action") or "").strip().lower() == "list"
    ):
        base_pol = "auto"
    cand_pol = base_pol
    cand_reason: str | None = "该工具已被用户策略禁止。" if base_pol == "deny" else None
    if mode and cand_pol != "deny":
        from . import prompts
        m_pol, m_reason = prompts.evaluate_mode_tool_policy(mode, name, args)
        if m_pol == "deny":
            cand_pol, cand_reason = "deny", m_reason
        elif m_pol == "ask" and cand_pol == "auto":
            cand_pol = "ask"
    final_pol, final_reason, _ = permissions.evaluate_permission(
        name,
        args,
        mode=mode,
        session_id=session_id,
        base_policy=cand_pol,
        base_deny_reason=cand_reason,
    )
    if (
        final_pol == "deny"
        and name in ("read_project_file", "list_project_files", "search_project", "edit_project_file", "run_project_check")
        and final_reason
        and "ERR_PROJECT_MODE_REQUIRED" in str(final_reason)
    ):
        path_arg = str((args or {}).get("path") or (args or {}).get("subdir") or "").strip().lower()
        practice_hint = (
            "检测到路径位于代码练习工作区（practice/ 等），"
            if any(k in path_arg for k in ("practice", "scratch", "upload", "algorithm"))
            else ""
        )
        final_reason = (
            f"{final_reason} — 当前为普通学习会话（未开启项目模式），禁止继续调用 `{name}`。"
            f"{practice_hint}若要读取代码练习工作区文件或对话上传附件，请改用 `read_user_file` 或 `list_user_files`（免项目模式）；"
            "若用户消息已内联附带源码与运行结果，请直接审阅点评，无需再次读文件。"
        )
    return final_pol, final_reason


def set_policy(name: str, policy: str) -> None:
    if policy not in ("auto", "ask", "deny"):
        from ..errors import DomainValueError
        raise DomainValueError("ERR_TOOL_POLICY_INVALID", params={"policy": str(policy)})
    db.insert("tool_policies", {"tool": name, "policy": policy}, replace=True)


def _custom_rows(enabled_only: bool = False) -> list[dict]:
    from .. import config
    sql = "SELECT * FROM custom_tools" + (" WHERE enabled=1" if enabled_only else "") + " ORDER BY created"
    rows = db.q(sql)
    for r in rows:
        r["parameters"] = config.loads(r.get("parameters"), {"type": "object", "properties": {}, "required": []})
        r["definition"] = config.loads(r.get("definition"), {})
    return rows


def save_custom_tool(data: dict, name: str | None = None) -> dict:
    from .. import config
    from ..errors import DomainValueError
    import re as _re
    tname = (name or data.get("name") or "").strip()
    if not _re.match(r"^[a-zA-Z][a-zA-Z0-9_]{1,40}$", tname):
        raise DomainValueError("ERR_TOOL_NAME_INVALID", params={"name": tname})
    if tname in _TOOLS:
        raise DomainValueError("ERR_TOOL_BUILTIN_PROTECTED", params={"name": tname})
    kind = data.get("kind") or "sympy"
    if kind not in ("sympy", "http", "template"):
        raise DomainValueError("ERR_TOOL_KIND_INVALID", params={"kind": str(kind)})
    params = data.get("parameters") or {"type": "object", "properties": {"x": {"type": "string"}}, "required": []}
    defn = data.get("definition") or {}
    row = {
        "name": tname,
        "description": data.get("description") or "用户自定义工具",
        "category": data.get("category") or "custom",
        "kind": kind,
        "parameters": config.dumps(params),
        "definition": config.dumps(defn),
        "enabled": int(data.get("enabled", 1)),
        "created": db.now(),
    }
    db.insert("custom_tools", row, replace=True)
    if data.get("policy") in ("auto", "ask", "deny"):
        set_policy(tname, data["policy"])
    return next(r for r in _custom_rows() if r["name"] == tname)


def delete_custom_tool(name: str) -> None:
    if name in _TOOLS:
        from ..errors import DomainValueError
        raise DomainValueError("ERR_TOOL_BUILTIN_DELETE_FORBIDDEN", params={"name": name})
    db.exec("DELETE FROM custom_tools WHERE name=?", (name,))
    db.exec("DELETE FROM tool_policies WHERE tool=?", (name,))


_SAFE_SYMPY_GREEK_SYMBOLS: frozenset[str] = frozenset({
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta",
    "iota", "kappa", "mu", "nu", "xi", "rho", "sigma", "tau", "upsilon",
    "phi", "chi", "psi", "omega", "Gamma", "Delta", "Theta", "Lambda",
    "Xi", "Pi", "Sigma", "Phi", "Psi", "Omega",
})
_SAFE_SYMPY_FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "eval", "exec", "compile", "open", "__import__", "getattr", "setattr",
    "delattr", "globals", "locals", "vars", "breakpoint", "input", "type",
    "object", "super", "dir", "id", "help", "print", "classmethod",
    "staticmethod", "property", "memoryview", "bytearray", "bytes", "str",
    "dict", "set", "frozenset", "tuple", "list", "range", "slice",
})
_SAFE_SYMPY_SYMBOL_RE = re.compile(r"^[A-Za-z](?:[0-9]{0,2}|_[0-9]{1,2})?$")
_MAX_SYMPY_EXPR_LEN = 512
_MAX_SYMPY_AST_NODES = 200
_MAX_SYMPY_AST_DEPTH = 30


def sympy_expand_cost_safe(expr: Any, *, max_terms: int = 256, max_poly_exp: int = 20) -> bool:
    """Bottom-up estimate of whether expanding/simplifying a SymPy expression stays within safe polynomial bounds."""
    import sympy as sp

    if expr is None or not hasattr(expr, "free_symbols"):
        return True

    def _est_terms(node: Any, depth: int = 0) -> int:
        if depth > 40:
            return max_terms + 1
        if isinstance(node, sp.Add):
            total = 0
            for arg in node.args:
                total += _est_terms(arg, depth + 1)
                if total > max_terms:
                    return max_terms + 1
            return total
        if isinstance(node, sp.Mul):
            prod = 1
            for arg in node.args:
                t = _est_terms(arg, depth + 1)
                prod *= max(1, t)
                if prod > max_terms:
                    return max_terms + 1
            return prod
        if isinstance(node, sp.Pow):
            base_t = _est_terms(node.base, depth + 1)
            if base_t > max_terms:
                return max_terms + 1
            exp = node.exp
            if base_t > 1 and getattr(exp, "is_Number", False) and getattr(exp, "is_real", False):
                k_f = float(exp)
                if not math.isfinite(k_f):
                    return max_terms + 1
                k = abs(int(math.ceil(abs(k_f))))
                if k > max_poly_exp:
                    return max_terms + 1
                est = math.comb(k + base_t - 1, base_t - 1)
                return est if est <= max_terms else max_terms + 1
            return base_t
        args = getattr(node, "args", ())
        if args:
            mx = 1
            for arg in args:
                v = _est_terms(arg, depth + 1)
                if v > max_terms:
                    return max_terms + 1
                if v > mx:
                    mx = v
            return mx
        return 1

    try:
        return _est_terms(expr) <= max_terms
    except Exception:  # noqa: BLE001
        return False


_sympy_expand_cost_safe = sympy_expand_cost_safe


def _build_safe_sympy_env() -> tuple[dict[str, Any], dict[str, Any]]:
    import sympy as sp

    def _safe_det(m: Any) -> Any:
        if not isinstance(m, sp.MatrixBase):
            raise ValueError("det() requires a Matrix argument")
        if m.rows != m.cols:
            raise ValueError("det() requires a square Matrix")
        if m.rows > 32:
            raise ValueError("matrix determinant dimension exceeds safe limit (32)")
        if m.rows > 8 and bool(m.free_symbols):
            raise ValueError("symbolic matrix determinant dimension exceeds safe limit (8)")
        return m.det()

    def _safe_factorial(n: Any) -> Any:
        if getattr(n, "is_Number", False) and getattr(n, "is_real", False):
            val = float(n)
            if not math.isfinite(val) or val < 0 or val > 200:
                raise ValueError("factorial argument out of safe range [0, 200]")
        return sp.factorial(n)

    def _safe_gamma(n: Any) -> Any:
        if getattr(n, "is_Number", False) and getattr(n, "is_real", False):
            val = float(n)
            if not math.isfinite(val) or val < 0 or val > 170:
                raise ValueError("gamma argument out of safe range [0, 170]")
        return sp.gamma(n)

    def _safe_binomial(n: Any, k: Any) -> Any:
        for arg in (n, k):
            if getattr(arg, "is_Number", False) and getattr(arg, "is_real", False) and abs(float(arg)) > 200:
                raise ValueError("binomial argument out of safe range")
        return sp.binomial(n, k)

    def _safe_fibonacci(n: Any) -> Any:
        if getattr(n, "is_Number", False) and getattr(n, "is_real", False) and abs(float(n)) > 200:
            raise ValueError("fibonacci argument out of safe range")
        return sp.fibonacci(n)

    def _safe_pow(left: Any, right: Any) -> Any:
        if getattr(right, "is_Number", False) and getattr(right, "is_real", False):
            exp_f = abs(float(right))
            if not math.isfinite(exp_f) or exp_f > 1000:
                raise ValueError("exponent exceeds safe limit")
            if isinstance(left, sp.Rational) and isinstance(right, sp.Rational):
                max_part = max(abs(int(left.p)), abs(int(left.q)))
                r_int = max(1, int(math.ceil(exp_f)))
                if max_part > 1:
                    if r_int > 200 or (max_part.bit_length() * r_int) > 4096:
                        raise ValueError("rational power result exceeds safe bit-length limit")
        return sp.Pow(left, right)

    def _safe_matrix_dim(n: Any) -> int:
        if not isinstance(n, sp.Integer):
            raise ValueError("matrix dimension must be an integer")
        val = int(n)
        if val < 1 or val > 32:
            raise ValueError("matrix dimension out of safe range [1, 32]")
        return val

    def _safe_matrix(*args: Any) -> Any:
        if not args:
            raise ValueError("Matrix() requires arguments")
        if len(args) >= 2 and isinstance(args[0], sp.Integer) and isinstance(args[1], sp.Integer):
            r = _safe_matrix_dim(args[0])
            c = _safe_matrix_dim(args[1])
            if len(args) >= 3:
                if callable(args[2]):
                    raise ValueError("callable Matrix generators are forbidden")
                if isinstance(args[2], (list, tuple)) and len(args[2]) > r * c:
                    raise ValueError("Matrix data exceeds safe element limit")
            mat = sp.Matrix(r, c, *args[2:])
        elif len(args) == 1 and isinstance(args[0], (list, tuple)):
            if len(args[0]) > 32:
                raise ValueError("Matrix row count exceeds safe limit (32)")
            for row in args[0]:
                if isinstance(row, (list, tuple)) and len(row) > 32:
                    raise ValueError("Matrix column count exceeds safe limit (32)")
            mat = sp.Matrix(args[0])
        else:
            mat = sp.Matrix(*args)
        if mat.rows > 32 or mat.cols > 32:
            raise ValueError("Matrix dimension exceeds safe limit [1, 32]")
        return mat

    def _safe_diag(*args: Any) -> Any:
        if not args:
            raise ValueError("diag() requires at least one argument")
        total_r = 0
        total_c = 0
        for arg in args:
            if isinstance(arg, sp.MatrixBase):
                total_r += arg.rows
                total_c += arg.cols
            else:
                total_r += 1
                total_c += 1
            if total_r > 32 or total_c > 32:
                raise ValueError("diag() matrix dimension exceeds safe limit (32)")
        return sp.diag(*args)

    def _safe_series(expr: Any, *args: Any) -> Any:
        if len(args) > 3:
            raise ValueError("series() accepts at most 4 positional arguments")
        if len(args) == 3:
            order = args[2]
            if not isinstance(order, (sp.Integer, int)) or int(order) < 1 or int(order) > 24:
                raise ValueError("series order out of safe range [1, 24]")
            return sp.series(expr, args[0], args[1], int(order))
        return sp.series(expr, *args)

    def _safe_diff(expr: Any, *args: Any) -> Any:
        total_order = 0
        i = 0
        while i < len(args):
            a = args[i]
            if isinstance(a, tuple) and len(a) == 2:
                cnt = a[1]
                if not isinstance(cnt, (sp.Integer, int)) or int(cnt) < 0 or int(cnt) > 12:
                    raise ValueError("diff order out of safe range [0, 12]")
                total_order += int(cnt)
                i += 1
            elif i + 1 < len(args) and isinstance(args[i + 1], (sp.Integer, int)):
                cnt = int(args[i + 1])
                if cnt < 0 or cnt > 12:
                    raise ValueError("diff order out of safe range [0, 12]")
                total_order += cnt
                i += 2
            elif isinstance(a, (sp.Integer, int)):
                cnt = int(a)
                if cnt < 0 or cnt > 12:
                    raise ValueError("diff order out of safe range [0, 12]")
                total_order += cnt
                i += 1
            else:
                total_order += 1
                i += 1
            if total_order > 12:
                raise ValueError("diff order exceeds safe limit (12)")
        return sp.diff(expr, *args)

    def _check_finite_limits(limits: tuple[Any, ...]) -> None:
        total_iters = 1
        for lim in limits:
            if isinstance(lim, (tuple, list)) and len(lim) == 3:
                lo, hi = lim[1], lim[2]
                if (
                    getattr(lo, "is_Number", False)
                    and getattr(hi, "is_Number", False)
                    and getattr(lo, "is_finite", False)
                    and getattr(hi, "is_finite", False)
                ):
                    span = abs(float(hi) - float(lo))
                    if not math.isfinite(span) or span > 1000:
                        raise ValueError("summation/product finite span exceeds safe limit (1000)")
                    total_iters *= max(1, int(span) + 1)
                    if total_iters > 1000:
                        raise ValueError("summation/product combined finite iterations exceed safe limit (1000)")

    def _safe_summation(expr: Any, *limits: Any) -> Any:
        _check_finite_limits(limits)
        return sp.summation(expr, *limits)

    def _safe_sum(expr: Any, *limits: Any) -> Any:
        _check_finite_limits(limits)
        return sp.Sum(expr, *limits)

    def _safe_product(expr: Any, *limits: Any) -> Any:
        _check_finite_limits(limits)
        return sp.product(expr, *limits)

    def _safe_prod(expr: Any, *limits: Any) -> Any:
        _check_finite_limits(limits)
        return sp.Product(expr, *limits)

    def _safe_expand(expr: Any) -> Any:
        if isinstance(expr, (list, tuple)):
            mapped = [_safe_expand(item) for item in expr]
            return tuple(mapped) if isinstance(expr, tuple) else mapped
        if not sympy_expand_cost_safe(expr):
            raise ValueError("expression expansion complexity exceeds safe limit")
        return sp.expand(expr)

    def _safe_simplify(expr: Any) -> Any:
        if isinstance(expr, (list, tuple)):
            mapped = [_safe_simplify(item) for item in expr]
            return tuple(mapped) if isinstance(expr, tuple) else mapped
        if not sympy_expand_cost_safe(expr):
            raise ValueError("expression simplification complexity exceeds safe limit")
        return sp.simplify(expr)

    def _safe_factor(expr: Any) -> Any:
        if isinstance(expr, (list, tuple)):
            mapped = [_safe_factor(item) for item in expr]
            return tuple(mapped) if isinstance(expr, tuple) else mapped
        if not sympy_expand_cost_safe(expr):
            raise ValueError("expression factorization complexity exceeds safe limit")
        return sp.factor(expr)

    def _safe_eye(n: Any) -> Any:
        return sp.eye(_safe_matrix_dim(n))

    def _safe_zeros(rows: Any, cols: Any | None = None) -> Any:
        r = _safe_matrix_dim(rows)
        c = r if cols is None else _safe_matrix_dim(cols)
        return sp.zeros(r, c)

    def _safe_ones(rows: Any, cols: Any | None = None) -> Any:
        r = _safe_matrix_dim(rows)
        c = r if cols is None else _safe_matrix_dim(cols)
        return sp.ones(r, c)

    def _safe_float(val: Any, prec: Any | None = None) -> Any:
        if prec is not None:
            if not isinstance(prec, sp.Integer) or int(prec) < 1 or int(prec) > 100:
                raise ValueError("Float precision out of safe range [1, 100]")
            return sp.Float(val, int(prec))
        return sp.Float(val)

    def _safe_n(expr_v: Any, n: Any | None = None) -> Any:
        if isinstance(expr_v, (list, tuple)):
            mapped = [_safe_n(item, n) for item in expr_v]
            return tuple(mapped) if isinstance(expr_v, tuple) else mapped
        if n is not None:
            if not isinstance(n, sp.Integer) or int(n) < 1 or int(n) > 100:
                raise ValueError("N precision out of safe range [1, 100]")
            return sp.N(expr_v, int(n))
        return sp.N(expr_v)

    constants: dict[str, Any] = {
        "pi": sp.pi,
        "E": sp.E,
        "e": sp.E,
        "I": sp.I,
        "oo": sp.oo,
        "zoo": sp.zoo,
    }
    funcs: dict[str, Any] = {
        "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "cot": sp.cot,
        "sec": sp.sec, "csc": sp.csc,
        "asin": sp.asin, "acos": sp.acos, "atan": sp.atan, "atan2": sp.atan2, "acot": sp.acot,
        "sinh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh, "coth": sp.coth,
        "asinh": sp.asinh, "acosh": sp.acosh, "atanh": sp.atanh,
        "exp": sp.exp, "log": sp.log, "ln": sp.log, "sqrt": sp.sqrt, "cbrt": sp.cbrt, "root": sp.root,
        "Abs": sp.Abs, "abs": sp.Abs, "sign": sp.sign, "floor": sp.floor, "ceiling": sp.ceiling,
        "Mod": sp.Mod, "Pow": _safe_pow, "Max": sp.Max, "Min": sp.Min,
        "re": sp.re, "im": sp.im, "conjugate": sp.conjugate, "arg": sp.arg,
        "diff": _safe_diff, "Derivative": sp.Derivative,
        "integrate": sp.integrate, "Integral": sp.Integral,
        "limit": sp.limit, "Limit": sp.Limit,
        "series": _safe_series, "summation": _safe_summation, "Sum": _safe_sum,
        "product": _safe_product, "Product": _safe_prod,
        "simplify": _safe_simplify, "expand": _safe_expand, "factor": _safe_factor,
        "collect": sp.collect, "cancel": sp.cancel, "apart": sp.apart,
        "together": sp.together, "trigsimp": sp.trigsimp, "radsimp": sp.radsimp,
        "nsimplify": sp.nsimplify, "solve": sp.solve,
        "Eq": sp.Eq, "Ne": sp.Ne, "Lt": sp.Lt, "Le": sp.Le, "Gt": sp.Gt, "Ge": sp.Ge,
        "Rational": sp.Rational, "Integer": sp.Integer, "Float": _safe_float, "N": _safe_n,
        "factorial": _safe_factorial, "binomial": _safe_binomial,
        "gamma": _safe_gamma, "beta": sp.beta, "gcd": sp.gcd, "lcm": sp.lcm,
        "fibonacci": _safe_fibonacci,
        "Matrix": _safe_matrix, "eye": _safe_eye, "zeros": _safe_zeros, "ones": _safe_ones, "diag": _safe_diag,
        "det": _safe_det,
    }
    return constants, funcs


def _preprocess_safe_math_expr(raw: str, func_names: frozenset[str]) -> str:
    if not isinstance(raw, str):
        raise ValueError("math expression must be a string")
    s = raw.strip()
    if not s:
        raise ValueError("math expression cannot be empty")
    if len(s) > _MAX_SYMPY_EXPR_LEN:
        raise ValueError(f"math expression exceeds max length ({_MAX_SYMPY_EXPR_LEN})")
    if "\x00" in s or "__" in s or "\n" in s or "\r" in s or ";" in s:
        raise ValueError("math expression contains forbidden characters or dunder tokens")
    s = s.replace("^", "**")

    try:
        raw_tokens = [
            tok for tok in tokenize.generate_tokens(io.StringIO(s).readline)
            if tok.type not in (tokenize.ENDMARKER, tokenize.NEWLINE, tokenize.NL, tokenize.INDENT, tokenize.DEDENT, tokenize.COMMENT)
        ]
    except (tokenize.TokenError, IndentationError) as exc:
        raise ValueError(f"math expression tokenization error: {exc}") from None

    if not raw_tokens:
        raise ValueError("math expression cannot be empty")

    out_parts: list[str] = []
    prev_type: int | None = None
    prev_str: str = ""
    for tok in raw_tokens:
        ttype, tstr = tok.type, tok.string
        if ttype == tokenize.STRING:
            raise ValueError("string literals are forbidden in math expressions")
        need_mul = False
        if prev_type is not None:
            if prev_type == tokenize.NUMBER and (ttype == tokenize.NAME or (ttype == tokenize.OP and tstr == "(")):
                need_mul = True
            elif prev_type == tokenize.OP and prev_str == ")" and (
                ttype in (tokenize.NUMBER, tokenize.NAME) or (ttype == tokenize.OP and tstr == "(")
            ):
                need_mul = True
            elif prev_type == tokenize.NAME and prev_str not in func_names and ttype == tokenize.OP and tstr == "(":
                need_mul = True
        if need_mul:
            out_parts.append("*")
        out_parts.append(tstr)
        prev_type = ttype
        prev_str = tstr
    return " ".join(out_parts)


def safe_sympy_expr(expr_str: str, local_dict: dict[str, Any] | None = None) -> Any:
    """AST 白名单安全 SymPy 表达式求值器（彻底杜绝 parse_expr / eval 代码执行风险）。"""
    import sympy as sp

    constants, funcs = _build_safe_sympy_env()
    merged_locals: dict[str, Any] = dict(constants)
    if isinstance(local_dict, dict):
        for k, v in local_dict.items():
            ks = str(k or "").strip()
            if ks and not ks.startswith("_") and "__" not in ks and ks not in _SAFE_SYMPY_FORBIDDEN_NAMES:
                merged_locals[ks] = v

    preprocessed = _preprocess_safe_math_expr(expr_str, frozenset(funcs.keys()))
    try:
        tree = ast.parse(preprocessed, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"invalid math expression syntax: {exc.msg}") from None

    all_nodes = list(ast.walk(tree))
    if len(all_nodes) > _MAX_SYMPY_AST_NODES:
        raise ValueError("math expression complexity exceeds safe limit")

    def _eval(node: ast.AST, depth: int) -> Any:
        if depth > _MAX_SYMPY_AST_DEPTH:
            raise ValueError("math expression nesting depth exceeds safe limit")
        if isinstance(node, ast.Expression):
            return _eval(node.body, depth + 1)
        if isinstance(node, ast.Constant):
            val = node.value
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ValueError("only numeric constants are allowed in math expressions")
            if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
                raise ValueError("non-finite float constants are forbidden in math expressions")
            if isinstance(val, int):
                return sp.Integer(val)
            return sp.Float(val)
        if isinstance(node, ast.Name):
            if not isinstance(node.ctx, ast.Load):
                raise ValueError("assignment or deletion is forbidden")
            name = node.id
            if not name or name.startswith("_") or "__" in name or name in _SAFE_SYMPY_FORBIDDEN_NAMES:
                raise ValueError(f"forbidden identifier: {name}")
            if name in merged_locals:
                return merged_locals[name]
            if name in _SAFE_SYMPY_GREEK_SYMBOLS or _SAFE_SYMPY_SYMBOL_RE.match(name):
                return sp.Symbol(name)
            raise ValueError(f"identifier not in math allowlist: {name}")
        if isinstance(node, ast.UnaryOp):
            operand = _eval(node.operand, depth + 1)
            if isinstance(node.op, ast.UAdd):
                return +operand
            if isinstance(node.op, ast.USub):
                return -operand
            raise ValueError(f"unsupported unary operator: {type(node.op).__name__}")
        if isinstance(node, ast.BinOp):
            left = _eval(node.left, depth + 1)
            right = _eval(node.right, depth + 1)
            if isinstance(node.op, ast.Add):
                if isinstance(left, (list, tuple)) or isinstance(right, (list, tuple)):
                    if type(left) is not type(right) or (len(left) + len(right)) > 32:
                        raise ValueError("sequence concatenation exceeds safe limit (32)")
                return left + right
            if isinstance(node.op, ast.Sub):
                if isinstance(left, (list, tuple)) or isinstance(right, (list, tuple)):
                    raise ValueError("sequence subtraction is forbidden in math expressions")
                return left - right
            if isinstance(node.op, ast.Mult):
                if isinstance(left, (list, tuple)) or isinstance(right, (list, tuple)):
                    raise ValueError("sequence repetition is forbidden in math expressions")
                return left * right
            if isinstance(node.op, ast.Div):
                if isinstance(left, sp.Integer) and isinstance(right, sp.Integer):
                    if int(right) == 0:
                        raise ValueError("division by zero")
                    return sp.Rational(left, right)
                return left / right
            if isinstance(node.op, ast.FloorDiv):
                if isinstance(left, (list, tuple)) or isinstance(right, (list, tuple)):
                    raise ValueError("sequence floor division is forbidden in math expressions")
                if right == 0:
                    raise ValueError("division by zero")
                return sp.floor(left / right)
            if isinstance(node.op, ast.Mod):
                return sp.Mod(left, right)
            if isinstance(node.op, ast.Pow):
                return funcs["Pow"](left, right)
            raise ValueError(f"unsupported binary operator: {type(node.op).__name__}")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise ValueError("only direct allowlisted math function calls are permitted")
            fname = node.func.id
            if fname.startswith("_") or "__" in fname or fname not in funcs:
                raise ValueError(f"function not in math allowlist: {fname}")
            if node.keywords:
                raise ValueError("keyword arguments are not allowed in math function calls")
            if len(node.args) > 16:
                raise ValueError("too many arguments in math function call")
            eval_args = []
            for a in node.args:
                if isinstance(a, ast.Starred):
                    raise ValueError("starred argument unpacking is forbidden")
                eval_args.append(_eval(a, depth + 1))
            return funcs[fname](*eval_args)
        if isinstance(node, ast.Tuple):
            if len(node.elts) > 32:
                raise ValueError("tuple length exceeds safe limit")
            return tuple(_eval(elt, depth + 1) for elt in node.elts)
        if isinstance(node, ast.List):
            if len(node.elts) > 32:
                raise ValueError("list length exceeds safe limit")
            return [_eval(elt, depth + 1) for elt in node.elts]
        raise ValueError(f"forbidden math AST syntax: {type(node).__name__}")

    return _eval(tree, 0)


async def run_declarative_tool(tool_def: dict, args: dict, ctx: ToolContext) -> str:
    kind = tool_def.get("kind") or "template"
    defn = tool_def.get("definition") or tool_def
    safe_args = {k: str(v) for k, v in (args or {}).items()}
    if kind == "sympy":
        import sympy as sp
        tpl = defn.get("expression") or "{expression}"
        expr_str = tpl.format(**{**{"expression": "0", "x": "x"}, **safe_args})
        expr = safe_sympy_expr(expr_str, local_dict={"pi": sp.pi, "e": sp.E, "E": sp.E, "I": sp.I, "oo": sp.oo})
        res = sp.simplify(expr.doit() if hasattr(expr, "doit") else expr)
        return f"$$ {sp.latex(res)} $$"
    if kind == "http":
        import httpx
        from .. import net_guard
        url = (defn.get("url") or "").format(**safe_args)
        method = (defn.get("method") or "GET").upper()
        headers = {k: str(v).format(**safe_args) for k, v in (defn.get("headers") or {}).items()}
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            req_kw = {"params": args, "headers": headers} if method == "GET" else {"json": args, "headers": headers}
            r = await net_guard.safe_request(client, method, url, **req_kw)
            return f"HTTP {r.status_code}\n{r.text[:1800]}"
    tpl = defn.get("template") or "{input}"
    merged = {**{"input": json.dumps(args, ensure_ascii=False)}, **safe_args}
    return tpl.format(**merged)


def list_tools() -> list[dict]:
    items = [
        {"name": t.spec.name, "description": t.spec.description, "category": t.category,
         "parameters": t.spec.parameters, "policy": get_policy(n), "source": "builtin", "builtin": True, "enabled": True}
        for n, t in _TOOLS.items()
    ]
    seen = {x["name"] for x in items}
    try:
        from . import plugins
        for pt in plugins.active_plugin_tools():
            if pt["name"] in seen:
                continue
            seen.add(pt["name"])
            items.append({
                "name": pt["name"], "description": pt.get("description", ""), "category": pt.get("category", "plugin"),
                "parameters": pt.get("parameters") or {"type": "object", "properties": {}},
                "policy": get_policy(pt["name"]), "source": f"plugin:{pt['plugin_id']}", "builtin": True, "enabled": True,
            })
    except Exception:  # noqa: BLE001
        pass
    for ct in _custom_rows():
        if ct["name"] in seen:
            continue
        seen.add(ct["name"])
        items.append({
            "name": ct["name"], "description": ct["description"], "category": ct["category"],
            "parameters": ct["parameters"], "policy": get_policy(ct["name"]), "source": "custom",
            "builtin": False, "enabled": bool(ct["enabled"]), "kind": ct["kind"], "definition": ct["definition"],
        })
    try:
        from . import mcp_client
        for mt in mcp_client.list_cached_mcp_tools():
            if mt["name"] in seen:
                continue
            seen.add(mt["name"])
            items.append({
                "name": mt["name"], "description": mt.get("description", ""), "category": "mcp",
                "parameters": mt.get("parameters") or {"type": "object", "properties": {}},
                "policy": get_policy(mt["name"]), "source": f"mcp:{mt.get('server_id', '')}",
                "builtin": False, "enabled": True, "read_only": False,
            })
    except Exception:  # noqa: BLE001
        pass
    for it in items:
        it.setdefault("read_only", is_read_only(it["name"]))
    return items


def specs(names: list[str] | None = None, extra: list[ToolSpec] | None = None) -> list[ToolSpec]:
    out = [t.spec for n, t in _TOOLS.items() if (names is None or n in names) and get_policy(n) != "deny"]
    seen = {t.name for t in out}
    try:
        from . import plugins
        for pt in plugins.active_plugin_tools():
            n = pt["name"]
            if n not in seen and (names is None or n in names) and get_policy(n) != "deny":
                seen.add(n)
                out.append(ToolSpec(n, pt.get("description", ""), pt.get("parameters") or {"type": "object", "properties": {}}))
    except Exception:  # noqa: BLE001
        pass
    for ct in _custom_rows(enabled_only=True):
        n = ct["name"]
        if n not in seen and (names is None or n in names) and get_policy(n) != "deny":
            seen.add(n)
            out.append(ToolSpec(n, ct["description"], ct["parameters"]))
    try:
        from . import mcp_client
        for mt in mcp_client.list_cached_mcp_tools():
            n = mt["name"]
            if n not in seen and (names is None or n in names) and get_policy(n) != "deny":
                seen.add(n)
                out.append(ToolSpec(n, mt.get("description", ""), mt.get("parameters") or {"type": "object", "properties": {}}))
    except Exception:  # noqa: BLE001
        pass
    return out + list(extra or [])


def _finalize_tool_output(name: str, raw_out: object, ctx: ToolContext) -> str:
    """统一收口工具返回：超长输出自动溢写至 KW_DATA/tool_outputs/<spill_id>.txt 并保留头尾预览（不断尾）。"""
    from . import diagnostics

    text = raw_out if isinstance(raw_out, str) else json.dumps(raw_out, ensure_ascii=False)
    if not text or name in _NO_SPILL_TOOLS:
        return text
    tok_cnt = count_tokens(text)
    if tok_cnt <= SPILL_TOKEN_THRESHOLD and len(text) <= SPILL_CHAR_THRESHOLD:
        return text
    eff_max_tok = SPILL_TOKEN_THRESHOLD
    if tok_cnt <= SPILL_TOKEN_THRESHOLD and len(text) > SPILL_CHAR_THRESHOLD:
        eff_max_tok = max(1, int(tok_cnt * (SPILL_CHAR_THRESHOLD / max(1, len(text))) * 0.85))
    preview, spill_id = diagnostics.spill_if_large(
        text,
        run_id=ctx.run_id,
        tool_name=name,
        max_tokens=eff_max_tok,
    )
    if spill_id and isinstance(ctx.extra, dict):
        ctx.extra.setdefault("spill_ids", []).append({"spill_id": spill_id, "tool": name})
    return preview


def read_tool_spill_chunk(spill_id: str, offset: int = 0, limit: int = 3200) -> dict:
    """按 spill_id 分段无损读取溢写存盘的工具输出（严格校验 spill_id 防目录穿越）。"""
    from . import diagnostics
    from ..errors import DomainFileNotFoundError, DomainValueError

    sid = str(spill_id or "").strip()
    if not _VALID_SPILL_ID_RE.match(sid):
        raise DomainValueError("ERR_TOOL_SPILL_ID_INVALID", params={"spill_id": sid})
    start = max(0, int(offset or 0))
    span = min(6000, max(1, int(limit or 3200)))
    res = diagnostics.read_spill_output(sid, offset=start, limit=max(200, span))
    if res is None:
        raise DomainFileNotFoundError("ERR_TOOL_SPILL_NOT_FOUND", params={"spill_id": sid})
    if len(res["chunk"]) > span:
        res["chunk"] = res["chunk"][:span]
        res["end"] = start + len(res["chunk"])
        res["remaining"] = max(0, res["total"] - res["end"])
    return res


async def _execute_inner(name: str, args: dict, ctx: ToolContext) -> str:
    t = _TOOLS.get(name)
    if t is not None:
        try:
            out = await t.handler(args or {}, ctx)
            return _finalize_tool_output(name, out, ctx)
        except Exception as e:  # noqa: BLE001
            return f"工具执行出错：{e}"
    try:
        from . import plugins
        pt = next((x for x in plugins.active_plugin_tools() if x["name"] == name), None)
        if pt is not None:
            out = await plugins.run_plugin_tool(pt, args or {}, ctx)
            return _finalize_tool_output(name, out, ctx)
    except Exception as e:  # noqa: BLE001
        return f"插件工具执行出错：{e}"
    ct = next((x for x in _custom_rows(enabled_only=True) if x["name"] == name), None)
    if ct is not None:
        try:
            out = await run_declarative_tool(ct, args or {}, ctx)
            return _finalize_tool_output(name, out, ctx)
        except Exception as e:  # noqa: BLE001
            return f"自定义工具执行出错：{e}"
    if str(name or "").startswith("mcp:"):
        try:
            from . import mcp_client
            out = await mcp_client.call_mcp_tool(name, args or {})
            return _finalize_tool_output(name, out, ctx)
        except Exception as e:  # noqa: BLE001
            return f"MCP 工具执行出错：{e}"
    if ctx.strategy is not None and hasattr(ctx.strategy, "call_tool"):
        out = await ctx.strategy.call_tool(name, args or {})
        return _finalize_tool_output(name, out, ctx)
    return f"错误：未知工具 {name}"


async def execute(name: str, args: dict, ctx: ToolContext, *, timeout: float | None = None) -> str:
    import asyncio
    from . import permissions

    eff_mode = ctx.mode or (ctx.extra.get("mode") if isinstance(ctx.extra, dict) else None)
    if not eff_mode and ctx.session_id and (permissions.is_write_disk_tool(name, args) or permissions.is_project_tool(name)):
        try:
            row = db.q1("SELECT mode FROM sessions WHERE id=?", (ctx.session_id,))
            eff_mode = (row or {}).get("mode")
        except Exception:  # noqa: BLE001
            eff_mode = None
    pol, deny_reason = get_effective_policy(name, mode=eff_mode, args=args, session_id=ctx.session_id)
    if pol == "deny":
        return f"[权限拦截] {deny_reason or f'工具 `{name}` 在当前策略下已被物理禁止。'}"
    eff_timeout = float(timeout if timeout is not None else get_tool_timeout(name))
    try:
        return await asyncio.wait_for(_execute_inner(name, args, ctx), timeout=eff_timeout)
    except asyncio.TimeoutError:
        return f"工具执行超时（>{int(eff_timeout)}s）：{name} 未在限定时间内返回，请换用更轻量的检索方式或基于已有信息继续推进。"
    except Exception as e:  # noqa: BLE001
        return f"工具执行异常：{e}"


_TOOL_ERROR_PREFIXES: tuple[str, ...] = (
    "[权限拦截]",
    "错误：",
    "工具执行超时",
    "工具执行异常",
    "工具执行出错：",
    "插件工具执行出错：",
    "自定义工具执行出错：",
    "MCP 工具执行出错",
    "未找到工具：",
    "未知工具：",
)


async def run_tool_direct(name: str, args: dict | None = None) -> dict:
    import time
    ctx = ToolContext()
    t0 = time.perf_counter()
    output = await execute(name, args or {}, ctx)
    return {
        "ok": not str(output or "").startswith(_TOOL_ERROR_PREFIXES),
        "name": name,
        "output": output,
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "sources": ctx.sources,
    }


# =================================================================== 内置工具
@tool("search_notes", "在用户的笔记库中检索（全文 + 语义）。返回带编号的资料，回答时用 [n] 引用。",
      {"query": {"type": "string", "description": "检索词"}, "k": {"type": "integer", "description": "返回条数，默认 5"}},
      ["query"], "knowledge")
async def _search_notes(args, ctx):
    from ..vault import store
    hits = await store.hybrid_search(args["query"], k=int(args.get("k") or 5))
    if not hits:
        return "笔记库中没有找到相关内容。"
    lines = []
    for h in hits:
        n = ctx.add_source(h["title"], h.get("snippet", ""), "note", h["path"])
        lines.append(f"[{n}] {h['title']}（{h['path']}）：{h.get('snippet', '')}")
    return "\n".join(lines)


@tool("read_note", "读取一篇笔记的完整内容。", {"path": {"type": "string"}}, ["path"], "knowledge")
async def _read_note(args, ctx):
    from ..vault import store
    if store.is_private_path(args.get("path")):
        return "该笔记位于私密文件夹中，按隐私保护策略禁止读取。"
    note = store.read_note(args["path"])
    if not note:
        return "笔记不存在。"
    if store.is_private_path(note.get("path")):
        return "该笔记位于私密文件夹中，按隐私保护策略禁止读取。"
    n = ctx.add_source(note["title"], note["body"][:2400], "note", note["path"])
    return f"[{n}] {note['title']}\n{truncate_tokens(note['content'], 2000)}"


def _is_ai_note_write_blocked(store_mod: Any, *candidates: str | None) -> bool:
    for cand in candidates:
        s = str(cand or "").strip()
        if not s:
            continue
        if store_mod.is_private_path(s) or store_mod.is_isolated_path(s):
            return True
    return False


@tool("create_note", "在笔记库中新建一篇 Markdown 笔记。", {"title": {"type": "string"}, "body": {"type": "string"},
      "folder": {"type": "string"}}, ["title", "body"], "notes", policy="ask")
async def _create_note(args, ctx):
    from ..vault import store
    from . import checkpoints
    title = str(args["title"])
    folder = str(args.get("folder") or "")
    combined = f"{folder}/{title}" if folder else title
    if _is_ai_note_write_blocked(store, folder, title, combined):
        return "[权限拦截] 该路径位于私密或受隔离目录中，按隐私保护策略禁止 AI 创建或写入。"
    note = store.create_note(title, args.get("body", ""), folder, origin="ai")
    checkpoints.record_note_created(ctx.run_id, ctx.session_id, note["path"], "create_note")
    return f"已创建笔记：{note['path']}"


@tool("update_note", "用新内容覆盖一篇笔记。", {"path": {"type": "string"}, "content": {"type": "string"}},
      ["path", "content"], "notes", policy="ask")
async def _update_note(args, ctx):
    from ..vault import store
    from . import checkpoints
    target = str(args["path"])
    if _is_ai_note_write_blocked(store, target):
        return "[权限拦截] 该笔记位于私密或受隔离目录中，按隐私保护策略禁止 AI 修改。"
    checkpoints.record_note_before(ctx.run_id, ctx.session_id, target, "update_note")
    store.write_note(target, args["content"], origin="ai")
    return f"已更新笔记：{target}"


@tool("append_note", "在笔记末尾追加内容。", {"path": {"type": "string"}, "text": {"type": "string"}}, ["path", "text"], "notes")
async def _append_note(args, ctx):
    from ..vault import store
    from . import checkpoints
    target = str(args["path"])
    if _is_ai_note_write_blocked(store, target):
        return "[权限拦截] 该笔记位于私密或受隔离目录中，按隐私保护策略禁止 AI 追加。"
    checkpoints.record_note_before(ctx.run_id, ctx.session_id, target, "append_note")
    store.append_to_note(target, args["text"])
    return f"已追加到：{target}"


@tool(
    "search_kb",
    "在知识库（教材、资料）中检索证据。返回带编号的资料，回答时用 [n] 引用。",
    {
        "query": {"type": "string", "description": "检索查询语句"},
        "k": {"type": "integer", "description": "返回条数"},
        "kb_name": {"type": "string", "description": "可选：指定某个参考库名称或 ID 做定向检索"},
    },
    ["query"],
    "knowledge",
)
async def _search_kb(args, ctx):
    from ..rag import kb
    from ..providers import registry as _reg
    all_kbs = kb.list_kbs()
    kb_by_id = {k["id"]: k for k in all_kbs}
    target_kb_ids = list(ctx.kb_ids) if ctx.kb_ids else None
    active_model = ctx.extra.get("active_model") if isinstance(ctx.extra, dict) else None
    is_cloud_chat = _reg.is_cloud_model(active_model) if active_model is not None else _reg.is_cloud_model(_reg.llm_for("chat").model)
    if is_cloud_chat:
        allowed_ids = [k["id"] for k in all_kbs if k.get("allow_cloud", True)]
        if target_kb_ids:
            allowed_set = set(allowed_ids)
            target_kb_ids = [kid for kid in target_kb_ids if kid in allowed_set]
            if not target_kb_ids:
                return "当前挂载的知识库均设为「仅本地（禁止上云）」，已按隐私保护策略拦截云端模型检索。"
        else:
            target_kb_ids = allowed_ids
            if not target_kb_ids:
                return "当前没有允许云端访问的知识库。"
    req_kb_name = str(args.get("kb_name") or "").strip()
    if req_kb_name:
        pool_ids = target_kb_ids if target_kb_ids is not None else [k["id"] for k in all_kbs]
        low_req = req_kb_name.casefold()
        matched_ids = [
            kid for kid in pool_ids
            if kid.casefold() == low_req or low_req in str((kb_by_id.get(kid) or {}).get("name") or "").casefold()
        ]
        if not matched_ids:
            avail = "、".join((kb_by_id.get(kid) or {}).get("name", kid) for kid in pool_ids[:6]) or "无"
            return f"未找到名为「{req_kb_name}」的可用参考库（当前可用：{avail}）。"
        target_kb_ids = matched_ids
    hits = await kb.search(args["query"], target_kb_ids, k=int(args.get("k") or 5), include_notes=not (ctx.kb_ids or req_kb_name))
    if not hits:
        return "知识库中没有找到相关内容。"
    lines = []
    for h in hits:
        title = h.get("title") or h.get("kb_name") or "资料"
        if h.get("page"):
            title += f" · 第 {h['page']} 页"
        q_str = str(args.get("query") or "")
        src_type = h.get("source_type", "kb")
        kb_nm = str(h.get("kb_name") or (kb_by_id.get(h.get("kb_id") or "", {}) or {}).get("name") or "").strip()
        role_tag = f"[教材/参考库: {kb_nm}]" if (src_type == "kb" and kb_nm) else ("[教材/参考库]" if src_type == "kb" else "[个人笔记]")
        n = ctx.add_source(f"{role_tag} {title}", excerpt_around_query(h["text"], q_str, 280), src_type, h.get("id") or h.get("path", ""))
        lines.append(f"[{n}] {role_tag} {title}：{excerpt_around_query(h['text'], q_str, 220)}")
    return "\n".join(lines)


@tool("get_concept", "查询知识网中的概念：摘要、掌握度、关联概念。", {"name": {"type": "string"}}, ["name"], "graph")
async def _get_concept(args, ctx):
    from ..graph import graph
    c = graph.find_concept(args["name"])
    if not c:
        return f"知识网中没有「{args['name']}」。"
    nb = graph.neighbors(c["id"], hops=1)
    rel = "；".join(f"{x['link']['type']}:{x['concept']['name']}" for x in nb[:12])
    return f"{c['name']}（{c.get('subject') or ''}）状态={c.get('status')} 掌握度={c.get('mastery', 0):.2f}\n摘要：{c.get('summary') or '无'}\n关联：{rel or '无'}"


@tool("expand_neighbors", "展开知识网中某概念的多跳邻居（用于寻找类比、前置知识）。",
      {"name": {"type": "string"}, "hops": {"type": "integer"}}, ["name"], "graph")
async def _expand(args, ctx):
    from ..graph import graph
    c = graph.find_concept(args["name"])
    if not c:
        return "概念不存在。"
    sub = graph.subgraph([c["id"]], k=12)
    return graph.serialize_compact(sub)


@tool("learning_path", "给出从已掌握知识到目标概念的学习路径。", {"target": {"type": "string"}}, ["target"], "graph")
async def _path(args, ctx):
    from ..graph import graph
    c = graph.find_concept(args["target"])
    if not c:
        return "目标概念不存在。"
    ids = graph.learning_path(c["id"])
    names = [(graph.get_concept(i) or {}).get("name", i) for i in ids]
    return " → ".join(names) or "已掌握，无需前置。"


@tool("get_wrong_questions", "获取与某概念相关的错题（用于穿插讲解）。", {"concept": {"type": "string"}}, ["concept"], "learning")
async def _wrong(args, ctx):
    from ..learn import exercises
    items = [w for w in exercises.wrong_book() if args["concept"] in json.dumps(w, ensure_ascii=False)]
    if not items:
        return "没有相关错题。"
    return "\n".join(f"- {w.get('stem', '')}（错因：{w.get('cause', '')}，错 {w.get('count', 1)} 次）" for w in items[:5])


@tool("add_to_parking", "把超出本次学习范围的内容放入“停车场”（以后再学）。",
      {"name": {"type": "string"}, "reason": {"type": "string"}}, ["name"], "learning")
async def _parking(args, ctx):
    from ..learn import planner
    planner.add_parking(args["name"], args.get("reason", ""), ctx.session_id)
    ctx.extra["daily_plan_adjusted"] = f"已放入稍后查抽屉：{args['name']}"
    return f"已放入停车场：{args['name']}"


@tool(
    "resolve_parking",
    "当本轮对话已经讲透或解答完学习者此前暂存在“停车场/稍后查”中的问题时调用，正式将对应条目标记为已完成（parking.done=1）并从首页抽屉销账。",
    {
        "parking_id": {"type": "string", "description": "可选：待销账的停车场条目 ID"},
        "keyword": {"type": "string", "description": "可选：按名称或原因关键词匹配待销账条目"},
        "name": {"type": "string", "description": "可选：keyword 别名，待销账主题名称"},
    },
    [],
    "learning",
)
async def _resolve_parking(args, ctx):
    from ..learn import planner
    safe_args = args if isinstance(args, dict) else {}
    pid = str(safe_args.get("parking_id") or safe_args.get("id") or "").strip()
    kw = str(safe_args.get("keyword") or safe_args.get("name") or safe_args.get("target") or "").strip()
    pending = planner.list_parking(done=False)
    if not pending:
        return "当前停车场暂无待解决条目。"

    matched: list[dict] = []
    if pid:
        hit = next((p for p in pending if str(p.get("id") or "") == pid), None)
        if hit:
            matched.append(hit)
    if not matched and kw:
        kw_low = kw.casefold()
        for p in pending:
            nm = str(p.get("name") or "").strip()
            rs = str(p.get("reason") or "").strip()
            blob = f"{nm} {rs}".casefold()
            if kw_low in blob or (len(nm) >= 2 and nm.casefold() in kw_low):
                matched.append(p)
        if not matched:
            toks = [
                t for t in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9_]{2,}", kw_low)
                if t not in ("问题", "区别", "暂缓", "停车场")
            ]
            if toks:
                for p in pending:
                    blob = f"{p.get('name') or ''} {p.get('reason') or ''}".casefold()
                    if any(t in blob for t in toks):
                        matched.append(p)

    if not matched:
        names_preview = "、".join(str(p.get("name") or "") for p in pending[:6])
        return f"未找到与「{pid or kw}」匹配的待办停车场条目。当前待办：{names_preview}"

    done_names: list[str] = []
    for p in matched:
        planner.done_parking(p["id"])
        done_names.append(str(p.get("name") or p["id"]))
    summary = "已从停车场销账：" + "、".join(done_names)
    ctx.extra["daily_plan_adjusted"] = summary
    return summary


@tool(
    "adjust_today_plan",
    "仅在用户明确要求调整今日学习计划时调用（不得擅自修改长期目标）：支持置顶主题、顺延任务、插入前置补漏、调整今日预算分钟数或放入稍后查抽屉。",
    {
        "action": {
            "type": "string",
            "enum": ["prioritize", "defer", "insert_prereq", "set_budget", "add_parking"],
            "description": "调整动作类型",
        },
        "target": {"type": "string", "description": "主题/概念/任务名称（set_budget 时可省略）"},
        "minutes": {"type": "integer", "description": "预算分钟数（15-240，set_budget 或 prioritize 时使用）"},
        "reason": {"type": "string", "description": "简短调整说明"},
    },
    ["action"],
    "learning",
)
async def _adjust_today_plan(args, ctx):
    from ..learn import planner
    res = planner.adjust_plan(
        args["action"],
        target=str(args.get("target") or ""),
        minutes=args.get("minutes"),
        reason=str(args.get("reason") or ""),
        session_id=ctx.session_id,
    )
    summary = str(res.get("summary") or "已更新今日计划。")
    ctx.extra["daily_plan_adjusted"] = summary
    return summary


@tool(
    "update_learning_goal",
    "仅在学习者明确变更长期备考目标、改考科目/考纲、调整目标日期或长期每日学习时长时调用：同步更新长期目标、刷新今日计划并令冲突的旧考纲记忆失效（仅改今天安排时请改用 adjust_today_plan）。",
    {
        "title": {"type": "string", "description": "更新后的长期目标名称（如“考研408与数学二冲刺”）"},
        "target_date": {"type": "string", "description": "可选：目标截止日期（YYYY-MM-DD）"},
        "daily_minutes": {"type": "integer", "description": "可选：长期每日学习预算分钟数（15-240）"},
        "concepts": {"type": "array", "items": {"type": "string"}, "description": "可选：目标涵盖的核心知识点列表"},
        "goal_id": {"type": "string", "description": "可选：指定要更新的目标编号；省略时自动匹配对应长期目标"},
        "match": {"type": "string", "description": "可选：按旧目标关键词定位要修改的长期目标"},
        "reason": {"type": "string", "description": "可选：变更原因或考纲变动说明（如“改考数学二，不考概率论”）"},
    },
    [],
    "learning",
)
async def _update_learning_goal(args, ctx):
    from ..learn import daily_plan
    from ..memory import filters as mem_filters
    from ..memory import strategies as mem_strat

    safe_args = args if isinstance(args, dict) else {}
    gid = str(safe_args.get("goal_id") or "").strip()
    match_kw = str(safe_args.get("match") or "").strip()
    new_title = str(safe_args.get("title") or "").strip()
    target_date = str(safe_args.get("target_date") or "").strip()
    reason = str(safe_args.get("reason") or "").strip()
    daily_minutes = safe_args.get("daily_minutes")
    concepts = safe_args.get("concepts") if isinstance(safe_args.get("concepts"), list) else None

    fields: dict = {}
    if new_title:
        fields["title"] = new_title
    if target_date:
        fields["target_date"] = target_date
    if daily_minutes is not None:
        try:
            dm = int(daily_minutes)
            if 15 <= dm <= 720:
                fields["daily_minutes"] = dm
        except (TypeError, ValueError):
            log.debug("Ignoring invalid daily_minutes in update_learning_goal: %r", daily_minutes)
    if concepts is not None:
        fields["concepts"] = [str(x).strip() for x in concepts if str(x).strip()]

    active_goals = daily_plan.list_goals(active_only=True)
    target_goal = None
    if gid:
        target_goal = next((g for g in active_goals if str(g.get("id") or "") == gid), None) or daily_plan.get_goal(gid)
    if target_goal is None and match_kw:
        kw_low = match_kw.casefold()
        target_goal = next((g for g in active_goals if kw_low in str(g.get("title") or "").casefold()), None)
    if target_goal is None and active_goals:
        probe_track = mem_filters._goal_track_id(f"{new_title} {reason}")
        if probe_track:
            target_goal = next(
                (g for g in active_goals if mem_filters._goal_track_id(str(g.get("title") or "")) == probe_track),
                None,
            )
        if target_goal is None:
            target_goal = active_goals[0]

    if target_goal is not None:
        if not fields:
            return f"长期目标「{target_goal.get('title') or ''}」未检测到需要更新的字段。"
        updated = daily_plan.update_goal(target_goal["id"], fields)
        action_verb = "已更新长期学习目标"
    elif new_title:
        updated = daily_plan.create_goal(
            new_title,
            target_date=target_date or None,
            concepts=fields.get("concepts") or [],
            daily_minutes=int(fields.get("daily_minutes") or 60),
        )
        action_verb = "已新建长期学习目标"
    else:
        return "当前暂无进行中的长期目标，请提供新的目标名称后再更新。"

    # 同步令冲突的旧考纲长期记忆失效，并写入最新目标三元组避免旧考纲复燃
    syllabus_blob = f"{new_title} {reason}".strip()
    now_ts = db.now()
    expired_cnt = 0
    if syllabus_blob:
        expired_cnt = mem_strat.expire_retired_syllabus_memories(syllabus_blob, ts=now_ts)
    if new_title:
        try:
            key = f"用户|目标|{new_title}"
            desc = f"用户 目标 {new_title}"
            existing_triples = db.q(
                "SELECT id, key FROM memory_items WHERE strategy='v6' AND kind='triple' AND valid_to IS NULL"
            )
            found_same = None
            for old in existing_triples:
                os_, op_, oo_ = (old.get("key") or "||").split("|", 2)
                if old.get("key") == key:
                    found_same = old
                    continue
                if os_ == "用户" and mem_filters._is_triple_conflict("目标", op_, oo_, new_title):
                    db.update("memory_items", "id", old["id"], {"valid_to": now_ts, "updated": now_ts})
                    expired_cnt += 1
            if found_same:
                db.update("memory_items", "id", found_same["id"], {"updated": now_ts})
            else:
                mem_strat._insert_item(
                    "v6",
                    "triple",
                    desc,
                    key=key,
                    meta={"s": "用户", "p": "目标", "o": new_title},
                    importance=0.9,
                    valid_from=now_ts,
                    session_id=ctx.session_id,
                    ts=now_ts,
                )
        except Exception as exc:  # noqa: BLE001
            log.debug("Failed syncing goal triple during update_learning_goal: %s", exc)

    daily_plan.invalidate_today_plan()
    final_title = str(updated.get("title") or new_title)
    parts = [f"{action_verb}：「{final_title}」"]
    if updated.get("target_date"):
        parts.append(f"截止 {updated['target_date']}")
    if updated.get("daily_minutes"):
        parts.append(f"每日 {updated['daily_minutes']} 分钟")
    if expired_cnt > 0:
        parts.append(f"已同步清理 {expired_cnt} 条旧考纲记录")
    summary = "（" + "，".join(parts[1:]) + "）" if len(parts) > 1 else ""
    out = f"{parts[0]}{summary}，并已刷新今日计划。"
    ctx.extra["daily_plan_adjusted"] = out
    return out


@tool(
    "adapt_teaching_habit",
    "当学习者明确表达对某门学科的讲解偏好（例如“数学直接给定义再推导”“嵌入式先给寄存器和 C++ 代码”），或在多轮互动中表现出稳定偏好时，按学科记录或微调未锁定的讲解习惯。硬护栏：绝不修改用户已锁定(pinned)的习惯，单学科上限 4 条且自动去重。",
    {
        "subject": {"type": "string", "description": "所属学科名称（如 数学、嵌入式与C++、计算机科学与技术、英语；跨所有学科的底线填 global）"},
        "category": {
            "type": "string",
            "enum": ["切入顺序", "表达形式", "互动方式", "代码规范", "随堂检验", "节奏深度", "专属习惯"],
            "description": "习惯分类",
        },
        "text": {"type": "string", "description": "一句具体简洁的讲解习惯要求（≤80字）"},
        "action": {"type": "string", "enum": ["upsert", "disable"], "description": "upsert 新增/更新，disable 暂停某条未锁定习惯"},
        "reason": {"type": "string", "description": "观测依据（一句话说明为何记录该习惯，展示给用户便于透明查看与撤回）"},
    },
    ["subject", "text"],
    "learning",
)
async def _adapt_teaching_habit(args, ctx):
    from ..learn import learner
    res = learner.adapt_habit_rule(
        subject=str(args.get("subject") or "global"),
        category=str(args.get("category") or "专属习惯"),
        text=str(args.get("text") or ""),
        action=str(args.get("action") or "upsert"),
        reason=str(args.get("reason") or "对话中根据你的反馈自动记录"),
        origin="ai_observed",
        respect_auto_toggle=True,
        extra_args=args if isinstance(args, dict) else None,
    )
    if res.get("ok"):
        ctx.extra["habit_updated"] = {
            "subject": res.get("subject"),
            "subject_label": res.get("subject_label"),
            "rule": res.get("rule"),
            "summary": res.get("summary"),
        }
    return str(res.get("summary") or "已处理讲解习惯调整。")


@tool("create_quiz", "围绕概念生成练习题并暂存至草稿箱，等待学习者审阅确认后正式入题库。", {"concept": {"type": "string"}, "n": {"type": "integer"}, "style": {"type": "string", "enum": ["variant", "diagnostic", "recall"]}}, ["concept"], "learning")
async def _quiz(args, ctx):
    from ..learn import exercises
    style = (args.get("style") or "").strip()
    style_lbl = {"variant": "（变式迁移题）", "diagnostic": "（概念诊断题）", "recall": "（基础回顾题）"}.get(style, "")
    concept_arg = f"{args['concept']}{style_lbl}"
    qs = await exercises.generate_questions(concept_arg, n=int(args.get("n") or 3), stage_to_drafts=True)
    if not qs:
        return "未生成题目。"
    raw_concept = str(args.get("concept") or "").strip()
    staged_qs: list[dict] = []
    for q in qs:
        if isinstance(q, dict):
            item = dict(q)
            if not item.get("concept") and raw_concept:
                item["concept"] = raw_concept
            staged_qs.append(item)
    if staged_qs:
        ctx.extra.setdefault("generated_quizzes", []).extend(staged_qs)
    blocks = []
    for i, q in enumerate(qs, 1):
        lines = [f"{i}. 题干：{q.get('stem', '')}"]
        opts = q.get("options") or []
        if opts:
            lines.append("   选项：" + " | ".join(f"{chr(65 + idx)}. {o}" for idx, o in enumerate(opts)))
        if q.get("answer") is not None and str(q.get("answer")).strip() != "":
            lines.append(f"   参考答案：{q.get('answer')}")
        if q.get("explanation"):
            lines.append(f"   核对解析：{q.get('explanation')}")
        blocks.append("\n".join(lines))
    blocks.append(
        f"（以上 {len(qs)} 道练习题已暂存至待确认草稿箱。注意：界面不会自动弹题卡，请挑选 1 道最合适的题，"
        "用规范三行 ```quiz JSON 块呈现唯一题卡——LaTeX 反斜杠双写、JSON 字符串内禁裸英文双引号、options 不带 A. 前缀——且提交前绝不剧透答案。）"
    )
    return "\n\n".join(blocks)


_CALC_PERCENT_RE = re.compile(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)\s*%(?=\s*(?:$|[+\-*/),\]}]))")
_CALC_TIME_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*(ms|us|\u03bcs|\u00b5s|ns|ps|secs?|seconds?)(?![A-Za-z0-9_\u03bc\u00b5])"
)
_CALC_BARE_SEC_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*s(?![A-Za-z0-9_\u03bc\u00b5])"
)
_CALC_STORAGE_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*(TiB|GiB|MiB|KiB|TB|GB|MB|KB|kB|bytes?)(?![A-Za-z0-9_])"
)
_CALC_BARE_BYTE_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*B(?![A-Za-z0-9_])"
)
_CALC_FREQ_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*(GHz|MHz|kHz|Hz)(?![A-Za-z0-9_])"
)

_TIME_UNIT_FACTORS: dict[str, tuple[str, str]] = {
    "s": ("1", "s"),
    "sec": ("1", "s"),
    "secs": ("1", "s"),
    "second": ("1", "s"),
    "seconds": ("1", "s"),
    "ms": ("Rational(1, 1000)", "10^-3 s"),
    "us": ("Rational(1, 1000000)", "10^-6 s"),
    "\u03bcs": ("Rational(1, 1000000)", "10^-6 s"),
    "\u00b5s": ("Rational(1, 1000000)", "10^-6 s"),
    "ns": ("Rational(1, 1000000000)", "10^-9 s"),
    "ps": ("Rational(1, 1000000000000)", "10^-12 s"),
}
_STORAGE_UNIT_FACTORS: dict[str, tuple[str, str]] = {
    "B": ("1", "B"),
    "byte": ("1", "B"),
    "bytes": ("1", "B"),
    "kB": ("1000", "10^3 B"),
    "KB": ("1024", "2^10 B"),
    "KiB": ("1024", "2^10 B"),
    "MB": ("1048576", "2^20 B"),
    "MiB": ("1048576", "2^20 B"),
    "GB": ("1073741824", "2^30 B"),
    "GiB": ("1073741824", "2^30 B"),
    "TB": ("1099511627776", "2^40 B"),
    "TiB": ("1099511627776", "2^40 B"),
}
_FREQ_UNIT_FACTORS: dict[str, tuple[str, str]] = {
    "Hz": ("1", "Hz"),
    "kHz": ("1000", "10^3 Hz"),
    "MHz": ("1000000", "10^6 Hz"),
    "GHz": ("1000000000", "10^9 Hz"),
}


def _decimal_to_rational_expr(num_str: str, extra_pow10_denom: int = 0) -> str:
    """将十进制小数文本精确表示为 SymPy Rational 表达式，避免浮点舍入误差。"""
    s = num_str.strip()
    if "e" in s.lower():
        return f"({s} / {10 ** extra_pow10_denom})" if extra_pow10_denom else s
    if "." in s:
        whole, frac = s.split(".", 1)
        digits = (whole + frac).lstrip("0") or "0"
        denom = 10 ** (len(frac) + extra_pow10_denom)
        return f"Rational({int(digits)}, {denom})"
    if extra_pow10_denom:
        return f"Rational({int(s)}, {10 ** extra_pow10_denom})"
    return s


def _normalize_calc_units(raw_expr: str) -> tuple[str, dict[str, Any]]:
    """识别并标准化常见时间/存储/频率单位与百分数，返回 (SymPy 表达式, 单位换算元信息)。"""
    s = (
        str(raw_expr or "")
        .replace("\u00d7", "*")
        .replace("\u00f7", "/")
        .replace("\u2212", "-")
        .strip()
    )
    meta: dict[str, Any] = {
        "has_time": False,
        "has_storage": False,
        "has_freq": False,
        "has_percent": False,
        "conversions": [],
    }
    conv_seen: set[str] = set()

    def _add_conv(note: str) -> None:
        if note not in conv_seen and len(meta["conversions"]) < 8:
            conv_seen.add(note)
            meta["conversions"].append(note)

    def _repl_pct(m: re.Match) -> str:
        num = m.group(1)
        meta["has_percent"] = True
        try:
            dec_val = float(num) / 100.0
            _add_conv(f"{num}% = {dec_val:.8g}")
        except ValueError:
            _add_conv(f"{num}% = {num}/100")
        return f"({_decimal_to_rational_expr(num, extra_pow10_denom=2)})"

    s = _CALC_PERCENT_RE.sub(_repl_pct, s)

    def _repl_time(m: re.Match) -> str:
        num, unit = m.group(1), m.group(2)
        factor_expr, scale_lbl = _TIME_UNIT_FACTORS[unit]
        meta["has_time"] = True
        if unit == "ms":
            try:
                ns_val = float(num) * 1e6
                _add_conv(f"{num}ms = {num}×10^-3 s = {ns_val:.6g} ns")
            except ValueError:
                _add_conv(f"{num}ms = {num}×10^-3 s")
        elif unit != "s":
            _add_conv(f"{num}{unit} = {num}×{scale_lbl}")
        return f"({_decimal_to_rational_expr(num)} * {factor_expr})"

    s = _CALC_TIME_UNIT_RE.sub(_repl_time, s)
    if meta["has_time"]:
        def _repl_bare_sec(m: re.Match) -> str:
            num = m.group(1)
            _add_conv(f"{num}s = {num}×1 s")
            return f"({_decimal_to_rational_expr(num)} * 1)"
        s = _CALC_BARE_SEC_RE.sub(_repl_bare_sec, s)

    def _repl_storage(m: re.Match) -> str:
        num, unit = m.group(1), m.group(2)
        factor_expr, scale_lbl = _STORAGE_UNIT_FACTORS[unit]
        meta["has_storage"] = True
        _add_conv(f"{num}{unit} = {num}×{scale_lbl}")
        return f"({_decimal_to_rational_expr(num)} * {factor_expr})"

    s = _CALC_STORAGE_UNIT_RE.sub(_repl_storage, s)
    if meta["has_storage"]:
        def _repl_bare_byte(m: re.Match) -> str:
            num = m.group(1)
            _add_conv(f"{num}B = {num}×1 B")
            return f"({_decimal_to_rational_expr(num)} * 1)"
        s = _CALC_BARE_BYTE_RE.sub(_repl_bare_byte, s)

    def _repl_freq(m: re.Match) -> str:
        num, unit = m.group(1), m.group(2)
        factor_expr, scale_lbl = _FREQ_UNIT_FACTORS[unit]
        meta["has_freq"] = True
        _add_conv(f"{num}{unit} = {num}×{scale_lbl}")
        return f"({_decimal_to_rational_expr(num)} * {factor_expr})"

    s = _CALC_FREQ_UNIT_RE.sub(_repl_freq, s)
    return s, meta


def _format_unit_verification_hint(meta: dict[str, Any], num_val: float | None) -> str:
    hints: list[str] = []
    if meta.get("conversions"):
        hints.append("换算明细：" + "；".join(meta["conversions"]))
    if meta.get("has_time"):
        hints.append("时间基准换算核对：1 s = 10^3 ms = 10^6 μs = 10^9 ns（注意 1 ms = 10^6 ns，非 10^3 ns）")
        if num_val is not None and math.isfinite(num_val):
            hints.append(
                f"若结果为时间量：≈ {num_val:.6g} s = {num_val * 1e3:.6g} ms = {num_val * 1e6:.6g} μs = {num_val * 1e9:.6g} ns"
            )
    if meta.get("has_storage"):
        hints.append("存储口径核对（二进制）：1 KB = 2^10 B = 1024 B，1 MB = 2^20 B，1 GB = 2^30 B")
        if num_val is not None and math.isfinite(num_val):
            hints.append(
                f"若结果为存储容量：≈ {num_val:.6g} B = {num_val / 1024.0:.6g} KB = {num_val / 1048576.0:.6g} MB"
            )
    if meta.get("has_freq"):
        hints.append("频率基准换算核对：1 GHz = 10^3 MHz = 10^6 kHz = 10^9 Hz")
    if not hints:
        return ""
    return "\n[" + " | ".join(hints) + "]"


def _split_top_level_commas(inner: str) -> list[str]:
    """按括号深度 0 切分逗号分隔的子表达式，避免拆分 log(128, 2) 等多参函数内部逗号。"""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in inner:
        if ch in "([{":
            depth += 1
            buf.append(ch)
        elif ch in ")]}":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            item = "".join(buf).strip()
            if item:
                parts.append(item)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _unwrap_str_expr_list(s: str) -> list[str] | None:
    """识别字符串形态的表达式列表（如 "[a, b]" 或 "simplify([a, b])"），拆成独立子表达式防 list.replace 崩溃。"""
    txt = str(s or "").strip()
    if not txt:
        return None
    wrapper = ""
    inner = ""
    if txt.startswith("[") and txt.endswith("]"):
        # 验证首尾中括号是同一对最外层括号
        depth = 0
        matched = True
        for i, ch in enumerate(txt):
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0 and i < len(txt) - 1:
                    matched = False
                    break
        if matched and depth == 0:
            inner = txt[1:-1].strip()
    else:
        m = re.match(r"^(simplify|expand|factor|N)\s*\(\s*\[([\s\S]+)\]\s*\)$", txt)
        if m:
            wrapper = m.group(1)
            candidate_inner = m.group(2).strip()
            # 确认括号平衡
            depth = 0
            balanced = True
            for ch in candidate_inner:
                if ch in "([":
                    depth += 1
                elif ch in ")]":
                    depth -= 1
                    if depth < 0:
                        balanced = False
                        break
            if balanced and depth == 0:
                inner = candidate_inner
    if not inner:
        return None
    items = _split_top_level_commas(inner)
    if not items:
        return None
    if wrapper and wrapper != "simplify":
        return [f"{wrapper}({it})" for it in items[:12]]
    return items[:12]


def _coerce_calc_expr_list(raw: Any) -> list[str]:
    """容错处理模型误传 list/tuple/字符串形态列表/数字/字典的表达式参数，避免 TypeError 与 list.replace 崩溃。"""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        out: list[str] = []
        for item in raw[:12]:
            if isinstance(item, dict):
                val = item.get("expression") or item.get("expr") or ""
                s = str(val).strip()
            else:
                s = str(item).strip()
            if s:
                out.append(s)
        return out
    if isinstance(raw, dict):
        val = raw.get("expression") or raw.get("expr") or ""
        s = str(val).strip()
        if not s:
            return []
        unwrapped = _unwrap_str_expr_list(s)
        return unwrapped if unwrapped else [s]
    s = str(raw).strip()
    if not s:
        return []
    unwrapped = _unwrap_str_expr_list(s)
    return unwrapped if unwrapped else [s]


@tool(
    "calculate",
    "用 SymPy 精确计算 / 化简 / 求导 / 积分，或等价性核验；支持整除 //、表达式列表、常见时间/存储/频率单位换算（s/ms/us/μs/ns、B/KB/MB/GB、Hz/MHz/GHz）与百分数（如 0.01%）。涉及物理单位或数值计算请务必调用本工具验算。",
    {"expression": {"type": "string"}, "mode": {"type": "string", "enum": ["simplify", "verify_equal"]}, "compare_expression": {"type": "string"}},
    ["expression"],
    "math",
)
async def _calc(args, ctx):
    import sympy as sp

    safe_args = args if isinstance(args, dict) else {}
    loc = {"pi": sp.pi, "e": sp.E, "E": sp.E, "I": sp.I, "oo": sp.oo}
    expr_items = _coerce_calc_expr_list(safe_args.get("expression"))
    cmp_items = _coerce_calc_expr_list(safe_args.get("compare_expression"))
    if not expr_items:
        return "表达式为空，请提供有效的数学或单位换算表达式。"

    def _format_single_sympy(val: Any, unit_meta: dict[str, Any]) -> str:
        res = sp.simplify(val.doit() if hasattr(val, "doit") else val)
        num = ""
        num_val: float | None = None
        try:
            num_val = float(sp.N(res))
            num = f" ≈ {num_val:.6g}"
        except (TypeError, ValueError):
            num_val = None
        hint = _format_unit_verification_hint(unit_meta, num_val)
        return f"{sp.latex(res)}{num}{hint}"

    def _eval_one(raw_s: str) -> str:
        norm_s, unit_meta = _normalize_calc_units(raw_s)
        expr = safe_sympy_expr(norm_s, local_dict=loc)
        if isinstance(expr, (list, tuple)):
            parts = [_format_single_sympy(el, unit_meta) for el in expr[:12]]
            return "[" + ", ".join(parts) + "]"
        return _format_single_sympy(expr, unit_meta)

    if safe_args.get("mode") == "verify_equal" and (cmp_items or len(expr_items) == 2):
        lhs_raw = expr_items[0]
        rhs_raw = cmp_items[0] if cmp_items else expr_items[1]
        lhs_norm, lhs_meta = _normalize_calc_units(lhs_raw)
        rhs_norm, rhs_meta = _normalize_calc_units(rhs_raw)
        a = safe_sympy_expr(lhs_norm, local_dict=loc)
        b = safe_sympy_expr(rhs_norm, local_dict=loc)
        diff = sp.simplify(a - b)
        merged_meta = {
            "has_time": lhs_meta["has_time"] or rhs_meta["has_time"],
            "has_storage": lhs_meta["has_storage"] or rhs_meta["has_storage"],
            "has_freq": lhs_meta["has_freq"] or rhs_meta["has_freq"],
            "has_percent": lhs_meta["has_percent"] or rhs_meta["has_percent"],
            "conversions": list(dict.fromkeys([*lhs_meta["conversions"], *rhs_meta["conversions"]]))[:8],
        }
        hint = _format_unit_verification_hint(merged_meta, None)
        return ("等价" if diff == 0 else f"不等价（差为 {diff}）") + hint

    if len(expr_items) == 1:
        return _eval_one(expr_items[0])

    # 模型误传表达式列表时，安全逐项计算返回，避免 TypeError
    lines: list[str] = []
    for idx, item in enumerate(expr_items, 1):
        try:
            lines.append(f"{idx}. {item} => {_eval_one(item)}")
        except (TypeError, ValueError) as exc:
            lines.append(f"{idx}. {item} => 计算失败（{exc}）")
    return "\n".join(lines)


@tool("verify_math", "判断两个数学表达式是否等价（SymPy）。", {"a": {"type": "string"}, "b": {"type": "string"}}, ["a", "b"], "math")
async def _verify(args, ctx):
    import sympy as sp
    a = safe_sympy_expr(args["a"])
    b = safe_sympy_expr(args["b"])
    return "等价" if sp.simplify(a - b) == 0 else f"不等价（差为 {sp.simplify(a - b)}）"


@tool(
    "web_search",
    "多源联网搜索实时网页（默认免费多源并发可用，支持自建 SearXNG / Tavily、15 分钟缓存与域名筛选；需精读某条网页全文时再调 web_fetch）。",
    {
        "query": {"type": "string", "description": "搜索关键词或问题"},
        "max_results": {"type": "integer", "description": "返回条数（1-8，默认按设置档位）"},
        "topic": {"type": "string", "enum": ["general", "academic", "code"], "description": "检索侧重：通用 / 学术论文 / 编程文档"},
        "allowed_domains": {"type": "array", "items": {"type": "string"}, "description": "可选：仅限这些域名，如 ['docs.python.org', 'arxiv.org']"},
        "blocked_domains": {"type": "array", "items": {"type": "string"}, "description": "可选：排除这些域名"},
    },
    ["query"],
    "web",
)
async def _web(args, ctx):
    from . import web_engine
    res = await web_engine.search(
        str(args.get("query") or ""),
        max_results=args.get("max_results"),
        topic=str(args.get("topic") or "general"),
        allowed_domains=args.get("allowed_domains"),
        blocked_domains=args.get("blocked_domains"),
    )
    items = res.get("results") or []
    warnings = res.get("warnings") or []
    if not items:
        return ("；".join(warnings) if warnings else "未检索到相关网页结果，可换关键词重试或检查网络连接。")
    lines = []
    for it in items:
        title = it.get("title") or "网页"
        url = it.get("url") or ""
        snippet = (it.get("snippet") or it.get("content") or "")[:360]
        n = ctx.add_source(title, snippet, "web", url)
        lines.append(f"[{n}] {title}（{url}）：{snippet}")
    cache_tag = "，命中缓存" if res.get("cached") else ""
    meta_line = f"\n（来源：{res.get('provider_used', 'auto')}，耗时 {res.get('elapsed_ms', 0)}ms{cache_tag}；如需精读某链接正文可调用 web_fetch）"
    return "\n".join(lines) + meta_line


@tool(
    "web_fetch",
    "抓取并提纯指定公网 URL 的正文为干净 Markdown（内置 SSRF 防护与 15 分钟缓存；传入 question 可定向提炼关键内容以节省上下文）。",
    {
        "url": {"type": "string", "description": "要精读的 http/https 网页链接"},
        "question": {"type": "string", "description": "可选：希望从该页面重点提取的问题或知识点"},
    },
    ["url"],
    "web",
)
async def _web_fetch(args, ctx):
    from . import web_engine
    url = str(args.get("url") or "").strip()
    question = str(args.get("question") or "").strip()
    res = await web_engine.fetch(url, question=question)
    if res.get("error"):
        return f"网页抓取未完成：{res['error']}"
    title = res.get("title") or "网页正文"
    final_url = res.get("url") or url
    content = str(res.get("content") or "").strip()
    n = ctx.add_source(title, content[:900], "web", final_url)
    flags = []
    if res.get("cached"):
        flags.append("命中缓存")
    if res.get("compressed"):
        flags.append("已按问题定向提纯")
    flag_str = f"（{' · '.join(flags)}，耗时 {res.get('elapsed_ms', 0)}ms）" if flags else f"（耗时 {res.get('elapsed_ms', 0)}ms）"
    return f"[{n}] {title}\n来源：{final_url} {flag_str}\n\n{content}"


MAX_SUBAGENT_DEPTH = 1

SUBAGENT_ROLES = {
    "solver": (
        "严谨解题专家",
        "professor",
        "请分步严谨推导并校验关键步骤：",
        "逐条写明前提假设、关键变形与最终结果，不跳步、不省略适用条件。",
    ),
    "researcher": (
        "资料深研专家",
        "assistant",
        "请检索知识库与个人笔记，汇总带依据的结构化结论：",
        "严格依据检索证据归纳并用 [n] 标注出处；检索未覆盖之处必须在「不确定处」如实列出，严禁补编。",
    ),
    "critic": (
        "审稿与反例专家",
        "student",
        "请按严谨审查准则审视下面命题或代码的边界条件、潜在漏洞或反例：",
        "审查准则：只指出确实影响推导正确性、适用前提、复杂度/性能边界或代码安全性的实质问题；"
        "每条指出具体卡在哪一步并给出可验证的最小反例或修正动作，不泛泛而谈、不挑剔无关措辞格式。",
    ),
    "quizmaster": (
        "命题诊断专家",
        "quizmaster",
        "请围绕以下主题设计针对性诊断题并附核对要点：",
        "聚焦最易混淆的前提或边界设计题目，标明考查点与常见错因。",
    ),
}


def _normalize_subsession_sections(raw_text: str, *, role_key: str, has_evidence: bool) -> str:
    """确保专家子会话返回固定三小节（结论 / 依据 / 不确定处），便于主会话区分有据结论与待核实假设。"""
    txt = (raw_text or "").strip()
    if all(h in txt for h in ("### 结论", "### 依据", "### 不确定处")):
        return txt
    default_basis = (
        "基于本次子会话预检索的知识库/笔记资料片段核对。"
        if has_evidence
        else ("基于命题前提与边界反例推演，未引用外部资料。" if role_key == "critic" else "基于学科定义与逻辑推导，未额外命中外部资料。")
    )
    default_uncertain = "当前未检索到更多个人笔记上下文，若存在特定教材约定需在主会话进一步确认。" if not has_evidence else "无（若涉及未收录的扩展章节请补充检索）。"
    parts: list[str] = []
    if "### 结论" not in txt:
        parts.append(f"### 结论\n{txt or '暂无结论。'}")
    else:
        parts.append(txt)
    if "### 依据" not in txt:
        parts.append(f"### 依据\n- {default_basis}")
    if "### 不确定处" not in txt:
        parts.append(f"### 不确定处\n- {default_uncertain}")
    return "\n\n".join(parts)


@tool(
    "delegate_subsession",
    "开启一个独立的专家子会话（solver 解题 | researcher 检索深研 | critic 反例审视 | quizmaster 命题）处理子任务（最大深度 1），返回包含「结论 / 依据 / 不确定处」的结构化结果与子会话 ID。",
    {
        "role": {"type": "string", "enum": ["solver", "researcher", "critic", "quizmaster"]},
        "task": {"type": "string", "description": "交给子会话的具体任务描述"},
    },
    ["role", "task"],
    "harness",
)
async def _delegate_subsession(args, ctx):
    from . import sessions
    from ..providers.base import Message
    from ..providers.registry import llm_for

    cur_depth = int(ctx.extra.get("subagent_depth") or 0)
    if ctx.session_id:
        parent_sess = sessions.get_session(ctx.session_id)
        p_meta = (parent_sess or {}).get("meta") or {}
        cur_depth = max(cur_depth, int(p_meta.get("subagent_depth") or (1 if p_meta.get("subagent_role") else 0)))
    if cur_depth >= MAX_SUBAGENT_DEPTH:
        return f"子会话最大委派深度为 {MAX_SUBAGENT_DEPTH}（max_depth=1），禁止在子会话内再次嵌套委派；请直接基于当前信息完成分析。"

    role_key = args.get("role") or "solver"
    label, persona_id, prefix, role_criterion = SUBAGENT_ROLES.get(role_key, SUBAGENT_ROLES["solver"])
    task_text = (args.get("task") or "").strip()
    child = sessions.create_session(
        title=f"⊕ {label} · {task_text[:14]}",
        mode="chat",
        persona_id=persona_id,
    )
    sessions.update_session(
        child["id"],
        {"meta": {"parent_session_id": ctx.session_id, "subagent_role": role_key, "subagent_depth": cur_depth + 1}},
    )
    sessions.add_message(child["id"], "user", f"{prefix}\n{task_text}")

    # 子会话可独立检索资料，不污染父会话消息流，且固定深度为 1 不递归调工具
    sub_ctx = ToolContext(session_id=child["id"], kb_ids=ctx.kb_ids, extra={"subagent_depth": cur_depth + 1})
    pre_notes = ""
    has_evidence = False
    if role_key == "researcher":
        pre_notes = await execute("search_kb", {"query": task_text[:60], "k": 4}, sub_ctx)
        has_evidence = bool(pre_notes and "没有找到相关内容" not in pre_notes)
    from . import expression as _expr
    llm = llm_for("chat")
    sys_prompt = (
        f"你是知络中的 {label}。{role_criterion}\n"
        f"{_expr.SYSTEM_EXPRESSION_RULES}\n"
        "严格验算要求：涉及数值计算、单位换算或多步推导时，必须先在思考中完整算清每一步并核对最终数值，再填写 `### 结论`；"
        "严禁 `### 结论` 中的数值或判断与 `### 依据` 最后一步推导结果自相矛盾。\n"
        "请严格使用以下三个三级标题组织输出，供主会话区分有依据事实与待确认边界：\n"
        "### 结论\n（直接给出与下方推导完全一致、可操作的最终结论）\n"
        "### 依据\n（列出检索出处编号、定理前提或关键推导验证步骤）\n"
        "### 不确定处\n（如实说明资料未覆盖处、前提假设或边界限制；若无则写“无”）"
    )
    if pre_notes:
        sys_prompt += f"\n\n检索证据：\n{pre_notes}"
    res = await llm.complete([Message("user", f"{prefix}\n{task_text}")], system=sys_prompt, purpose="tutor", session_id=child["id"])
    structured_txt = _normalize_subsession_sections(res.text, role_key=role_key, has_evidence=has_evidence)
    structured_txt, _ = _expr.sanitize_learner_text(structured_txt, user_text=task_text)
    sessions.add_message(child["id"], "assistant", structured_txt, tokens_in=res.usage.input, tokens_out=res.usage.output)
    return f"[子会话 #{child['id']} · {label}]\n{structured_txt}"


# =================================================================== Harness 通用代码与文件工具集
@tool(
    "list_user_files",
    "列出代码练习工作区（practice/ 等，免项目模式即可调用）、当前对话上传的代码/文档附件以及最近笔记文件。",
    {},
    [],
    "workspace",
)
async def _list_user_files(args, ctx):
    from . import code_runner
    data = code_runner.list_user_files(ctx.session_id)
    lines = ["### 练习代码工作区文件"]
    if data["workspace_files"]:
        for f in data["workspace_files"]:
            lines.append(f"- {f['path']} ({f['language']}, {f['size']} bytes)")
    else:
        lines.append("- (空)")
    if data["session_attachments"]:
        lines.append("\n### 当前会话已上传附件")
        for a in data["session_attachments"]:
            lines.append(f"- {a['filename']} ({a['kind']}, {a['chars']} 字)")
    if data["recent_notes"]:
        lines.append("\n### 最近笔记文件")
        for n in data["recent_notes"][:10]:
            lines.append(f"- {n['path']} ({n['title']})")
    return "\n".join(lines)


@tool(
    "read_user_file",
    "读取代码练习工作区文件（如 practice/scratch.py，免项目模式直接可读）、当前对话上传的附件或笔记（带行号），用于代码审阅与定位 Bug。",
    {
        "path": {"type": "string", "description": "文件相对路径或附件文件名，如 practice/scratch.py 或 uploads/main.py"},
    },
    ["path"],
    "workspace",
)
async def _read_user_file(args, ctx):
    from . import code_runner
    info = code_runner.read_user_file(args["path"], session_id=ctx.session_id, with_line_numbers=True)
    n = ctx.add_source(info["path"], info["content"][:600], info["source"], info["path"])
    return f"[{n}] 文件：{info['path']}（来源：{info['source']} · 语言：{info['language']} · 共 {info['lines']} 行）\n{info['numbered']}"


@tool(
    "write_practice_file",
    "在用户的代码练习工作区创建或修改代码文件，并返回修改前后 Diff 摘要，帮助用户修改练习代码或提供可运行的示例文件。",
    {
        "path": {"type": "string", "description": "练习工作区内的文件相对路径，如 algorithms/two_sum.cpp 或 fix_demo.py"},
        "content": {"type": "string", "description": "完整的修改后代码内容"},
    },
    ["path", "content"],
    "workspace",
)
async def _write_practice_file(args, ctx):
    from . import checkpoints, code_runner
    checkpoints.record_practice_file_before(ctx.run_id, ctx.session_id, args["path"], "write_practice_file")
    res = code_runner.write_workspace_file(args["path"], args["content"])
    action = "新建" if res["created"] else "更新"
    out = f"已{action}练习代码文件：{res['path']}（共 {res['lines']} 行）"
    if res.get("diff"):
        out += f"\n变更对比：\n{res['diff']}"
    return out


@tool(
    "verify_code_snippet",
    "在本地安全沙箱中自动调用本机编译器运行检验 Python / C++17 / C11 / Java / JavaScript / TypeScript / C# / SQL / Rust / Go / Shell 代码（支持直接传 code 或指定练习工作区 file_path，以及 stdin 输入与测试用例）。",
    {
        "language": {
            "type": "string",
            "enum": ["python", "cpp", "c", "java", "javascript", "typescript", "csharp", "sql", "rust", "go", "bash", "powershell"],
            "description": "编程语言",
        },
        "code": {"type": "string", "description": "待编译运行检验的完整源码或 SQL 语句（若已提供 file_path 可省略）"},
        "file_path": {"type": "string", "description": "可选：直接指定练习工作区或会话上传的文件路径进行运行检验"},
        "stdin": {"type": "string", "description": "可选的标准输入内容"},
        "test_cases": {
            "type": "array",
            "description": "可选的输入输出断言用例列表 [{input, expected}]",
            "items": {
                "type": "object",
                "properties": {"input": {"type": "string"}, "expected": {"type": "string"}},
            },
        },
    },
    ["language"],
    "workspace",
)
async def _verify_code_snippet(args, ctx):
    import asyncio as _asyncio
    from . import code_runner
    code_txt = args.get("code", "") or ""
    lang = args.get("language", "") or ""
    if not code_txt.strip() and args.get("file_path"):
        info = code_runner.read_user_file(args["file_path"], session_id=ctx.session_id, with_line_numbers=False)
        code_txt = info["content"]
        if not lang:
            lang = info.get("language") or "python"
    res = await _asyncio.to_thread(
        code_runner.run_code_sandbox,
        lang or "python",
        code_txt,
        args.get("stdin", "") or "",
        args.get("test_cases") if isinstance(args.get("test_cases"), list) else None,
        args.get("setup_sql", "") or "",
    )
    ctx.extra["last_code_check"] = {
        "ok": bool(res.get("ok")),
        "language": res.get("language") or lang or "python",
        "stage": res.get("stage") or "",
        "stdin": args.get("stdin", "") or "",
        "test_cases": args.get("test_cases") if isinstance(args.get("test_cases"), list) else None,
    }
    status = "通过 ✓" if res.get("ok") else f"未通过 ✕（阶段：{res.get('stage')}）"
    parts = [f"代码沙箱检验 ({res.get('language')})：{status} · 耗时 {res.get('duration_ms', 0)} ms"]
    if res.get("stdout"):
        parts.append(f"标准输出：\n{res['stdout']}")
    if res.get("stderr"):
        parts.append(f"错误/告警信息：\n{res['stderr']}")
    return "\n".join(parts)


# =================================================================== 渐进披露与结构化逻辑链工具 (P0-2)
@tool(
    "load_skill",
    "按需加载指定技能的完整教学细则（渐进披露）。仅在用户意图明确匹配技能目录中的某一项时调用。",
    {"skill_id": {"type": "string", "description": "技能 ID，如 socratic / quiz_check / summary_outline / math / visual / code / exam / research"}},
    ["skill_id"],
    "harness",
)
async def _load_skill(args, ctx):
    from . import protocol
    sk = protocol.get_skill_by_id(args.get("skill_id") or "")
    if not sk:
        avail = ", ".join(s["id"] for s in protocol.list_all_enabled_skills())
        return f"未找到技能「{args.get('skill_id')}」。可用技能 ID：{avail}"
    protocol.touch_skill(sk["id"])
    loaded = ctx.extra.setdefault("loaded_skills", [])
    if not any(x.get("id") == sk["id"] for x in loaded):
        loaded.append({"id": sk["id"], "name": sk["name"]})
    return f"已激活技能「{sk['name']} ({sk['id']})」，请遵循以下规范执行本轮回复：\n{sk['instructions']}"


@tool(
    "get_logic_dag",
    "读取当前会话（或指定主题）的真实知识逻辑链节点、推导连线与未检验/薄弱点列表；总结薄弱点或基于逻辑链写笔记提纲前必须调用。",
    {
        "focus": {"type": "string", "enum": ["weakpoints_only", "all"], "description": "weakpoints_only 仅返回薄弱/待检验节点，all 返回完整逻辑链"},
        "topic": {"type": "string", "description": "可选主题筛选，查当前会话可留空"},
    },
    ["focus"],
    "knowledge",
)
async def _get_logic_dag(args, ctx):
    sid = ctx.session_id
    focus = args.get("focus") or "all"
    topic = (args.get("topic") or "").strip()
    if not sid:
        return "当前没有活跃会话，无法读取逻辑链。"
    from ..api.chat import get_session_logic_chain
    dag = get_session_logic_chain(sid)
    nodes = dag.get("nodes") or []
    edges = [e for e in (dag.get("edges") or []) if e.get("active", True)]
    if not nodes:
        return "当前会话尚未形成知识逻辑链节点，请勿编造薄弱点，先与学习者展开讨论后再整理。"
    weak_nodes = []
    for nd in nodes:
        txt = f"{nd.get('title', '')} {nd.get('summary', '')} {nd.get('stage', '')} {nd.get('relation', '')}"
        is_weak = bool(
            nd.get("weak")
            or nd.get("status") in ("weak", "unverified", "pending", "mistake")
            or nd.get("stage") in ("boundary", "warning", "pitfall", "check", "branch")
            or any(k in txt for k in ("易错", "薄弱", "边界", "负权", "陷阱", "待核验", "未掌握", "漏洞", "反例"))
        )
        if is_weak:
            weak_nodes.append(nd)
    target_nodes = weak_nodes if (focus == "weakpoints_only" and weak_nodes) else nodes
    ref_id = f"logic_dag:{sid}"
    n = ctx.add_source(f"逻辑链 · {topic or dag.get('topic') or '当前会话'}", f"共 {len(nodes)} 节点，检出薄弱/边界节点 {len(weak_nodes)} 个", "logic_dag", ref_id)
    lines = [f"[{n}] 知识逻辑链（主题：{topic or dag.get('topic') or '当前会话'} · 总节点 {len(nodes)} · 薄弱/边界节点 {len(weak_nodes)}）"]
    for idx, nd in enumerate(target_nodes[:12], 1):
        tag = "薄弱/边界" if nd in weak_nodes else (nd.get("relation") or nd.get("stage") or "主线")
        lines.append(f"{idx}. [{tag}] {nd.get('title') or '未命名节点'} — {nd.get('summary') or '无摘要'}")
    if edges and focus != "weakpoints_only":
        id2t = {x["id"]: x.get("title", x["id"]) for x in nodes}
        lines.append("推导连线：" + "；".join(f"{id2t.get(e['from'], e['from'])}→{id2t.get(e['to'], e['to'])}" for e in edges[:10]))
    return "\n".join(lines)


@tool(
    "write_note_outline",
    "将已核实的逻辑链薄弱点或学习要点结构化写入 Markdown 笔记提纲（新建或追加）。",
    {
        "action": {"type": "string", "enum": ["create", "append"], "description": "create 新建笔记 | append 追加到已有路径"},
        "title": {"type": "string", "description": "提纲标题"},
        "target_path": {"type": "string", "description": "append 时的目标笔记路径"},
        "sections": {"type": "array", "items": {"type": "string"}, "description": "结构化提纲条目列表"},
    },
    ["action", "title", "sections"],
    "notes",
)
async def _write_note_outline(args, ctx):
    from ..vault import store
    action = args.get("action") or "create"
    title = (args.get("title") or "逻辑链薄弱点提纲").strip()
    target_path = (args.get("target_path") or "").strip()
    sections = [str(x).strip() for x in (args.get("sections") or []) if str(x).strip()]
    if not sections:
        return "错误：sections 不能为空，请先检索并整理真实提纲条目。"
    body = f"## {title}\n\n" + "\n".join(f"- {s}" for s in sections) + "\n"
    if action == "append" and target_path:
        if _is_ai_note_write_blocked(store, target_path):
            return "[权限拦截] 该笔记位于私密或受隔离目录中，按隐私保护策略禁止 AI 追加。"
        if store.read_note(target_path):
            from . import checkpoints
            checkpoints.record_note_before(ctx.run_id, ctx.session_id, target_path, "write_note_outline")
            store.append_to_note(target_path, "\n" + body)
            return f"已将结构化提纲追加写入：{target_path}（共 {len(sections)} 条要点）"
    from ..graph import subjects as _subjects
    from ..learn import drafts as draft_store
    md_body = f"# {title}\n\n" + "\n".join(f"- {s}" for s in sections) + "\n"
    inferred_subj = _subjects.normalize_subject("", f"{title} {' '.join(sections[:3])}")
    if not inferred_subj or inferred_subj in _subjects.GENERIC_SUBJECTS:
        inferred_subj = "学习梳理"
    dr = draft_store.create_draft(
        kind="note",
        title=title,
        payload={
            "session_id": ctx.session_id or "",
            "title": title,
            "subject": inferred_subj,
            "folder": inferred_subj,
            "body": md_body,
            "raw_source_body": md_body,
            "style": "style:outline",
            "style_id": "outline",
            "style_name": "简明结构化大纲",
            "source": "tool_outline",
            "concepts": [],
            "cards": [],
            "links": [],
        },
        source_type="tool_outline",
        source_ref=f"session:{ctx.session_id}" if ctx.session_id else title,
    )
    return f"已将结构化提纲暂存至待确认草稿箱（草稿 ID：{dr['id']}，共 {len(sections)} 条要点），确认后正式写入笔记库。"


@tool(
    "discover_extra_tools",
    "查询或按需代理调用冷门扩展工具（联网搜索、笔记读写、知识网、停车场销账、工作区读写、专家子会话等）；仅传 tool_name 返回参数 Schema，附带 arguments 可一步调用（全程冻结 tools 列表保 KV 缓存）。",
    {
        "tool_name": {"type": "string", "description": "要查询或调用的冷门扩展工具名称"},
        "arguments": {"type": "object", "description": "可选：若已知该工具参数 Schema，直接附带 arguments 代理执行该扩展工具"},
    },
    ["tool_name"],
    "harness",
)
async def _discover_extra_tools(args, ctx):
    safe_args = args if isinstance(args, dict) else {}
    tname = (safe_args.get("tool_name") or "").strip()
    eff_pol, deny_reason = get_effective_policy(tname, mode=ctx.mode, args=safe_args.get("arguments") if isinstance(safe_args.get("arguments"), dict) else None, session_id=ctx.session_id)
    if eff_pol == "deny":
        return f"[权限拦截] {deny_reason or f'工具 `{tname}` 在当前会话策略下已被禁止解锁。'}"
    found = next((s for s in specs([tname]) if s.name == tname), None)
    if not found:
        return f"未找到扩展工具「{tname}」，可能已被禁用或不存在。"
    unlocked = ctx.extra.setdefault("unlocked_cold_tools", [])
    if not any(s.name == found.name for s in unlocked):
        unlocked.append(found)
    unlocked_names = ctx.extra.setdefault("unlocked_cold_tool_names", set())
    if isinstance(unlocked_names, set):
        unlocked_names.add(found.name)
    paired_notes: list[str] = []
    # 解锁高频配对工具（联网检索、笔记库体检与整理）时顺带返回配套工具 Schema，省去一次多轮往返
    pair_map: dict[str, tuple[str, ...]] = {
        "web_search": ("web_fetch",),
        "web_fetch": ("web_search",),
        "audit_vault": ("curate_vault", "manage_vault_folders"),
        "curate_vault": ("audit_vault", "manage_vault_folders"),
        "manage_vault_folders": ("audit_vault", "curate_vault"),
    }
    for pair_name in pair_map.get(found.name, ()):
        if get_policy(pair_name) == "deny":
            continue
        pair_spec = next((s for s in specs([pair_name]) if s.name == pair_name), None)
        if pair_spec and not any(s.name == pair_spec.name for s in unlocked):
            unlocked.append(pair_spec)
            if isinstance(unlocked_names, set):
                unlocked_names.add(pair_spec.name)
            paired_notes.append(
                f"\n同时已配套解锁 `{pair_spec.name}`（{pair_spec.description}），Schema：{json.dumps(pair_spec.parameters, ensure_ascii=False)}。"
            )
    paired_note = "".join(paired_notes)
    if isinstance(safe_args.get("arguments"), dict):
        return await execute(found.name, safe_args["arguments"], ctx)
    return (
        f"已解锁扩展工具 `{found.name}`：{found.description}\n"
        f"参数 Schema：{json.dumps(found.parameters, ensure_ascii=False)}{paired_note}\n"
        f"下一步请调用 `discover_extra_tools` 并传入 `tool_name=\"{found.name}\"` 与对应的 `arguments` 对象执行（保持工具列表冻结不破坏缓存）。"
    )


@tool(
    "invoke_extra_tool",
    "常驻冷门扩展工具代理：通过指定 tool_name 与 arguments 调用已解锁的扩展工具，无需改动顶层 tools 声明，完整复用权限审批与钩子。",
    {
        "tool_name": {"type": "string", "description": "目标扩展工具名称"},
        "arguments": {"type": "object", "description": "传给目标扩展工具的参数对象"},
    },
    ["tool_name"],
    "harness",
)
async def _invoke_extra_tool(args, ctx):
    safe_args = args if isinstance(args, dict) else {}
    tname = str(safe_args.get("tool_name") or "").strip()
    targs = safe_args.get("arguments") if isinstance(safe_args.get("arguments"), dict) else {}
    if not tname or tname in ("invoke_extra_tool", "discover_extra_tools"):
        return "错误：请提供有效的目标扩展工具名称 tool_name。"
    eff_pol, deny_reason = get_effective_policy(tname, mode=ctx.mode, args=targs, session_id=ctx.session_id)
    if eff_pol == "deny":
        return f"[权限拦截] {deny_reason or f'工具 `{tname}` 在当前会话策略下已被禁止执行。'}"
    found = next((s for s in specs([tname]) if s.name == tname), None)
    if not found:
        return f"未找到扩展工具「{tname}」，可能已被禁用或不存在。"
    return await execute(found.name, targs, ctx)


@tool(
    "search_store_packs",
    "检索知络资料广场中的开放题库、经典题型、竞赛题与开放讲义（只读查询，返回可下载包列表与许可证，不自动下载）。",
    {
        "query": {"type": "string", "description": "关键词，如 数电 / 竞赛 / 嵌入式 / 数学 / 英语"},
        "subject": {"type": "string", "description": "可选学科筛选"},
        "kind": {"type": "string", "enum": ["", "quiz", "code-practice", "notes", "worksheet", "link-only"], "description": "可选类型筛选"},
    },
    [],
    "learn",
)
async def _search_store_packs(args, ctx):
    from ..store import catalog_store
    res = await catalog_store.list_catalog(
        q=str(args.get("query") or ""),
        subject=str(args.get("subject") or ""),
        kind=str(args.get("kind") or ""),
    )
    items = res.get("items") or []
    if not items:
        return "资料广场里暂未找到完全匹配的资源包，可提醒用户调整筛选条件或导入自有题库。"
    lines = [f"资料广场共匹配 {len(items)} 项开放资源（节选前 6 项）："]
    for it in items[:6]:
        cnt = f"{it['question_count']} 题" if it.get("question_count") else (f"{it['doc_count']} 篇" if it.get("doc_count") else "外链导航")
        st = "已导入" if it.get("installed") else ("仅外链" if it.get("kind") == "link-only" else "可一键下载")
        lines.append(f"- {it['title']}（{cnt} · {it['license']} · {st}）")
    return "\n".join(lines)


@tool(
    "read_tool_output",
    "按溢写标识 (spill_id) 或会话日志定位符 (msg_id / call_id) 分段无损回读超长工具完整原始输出，避免重复调用写入类或高耗时工具。",
    {
        "spill_id": {"type": "string", "description": "超长输出溢写提示中的 spill_id"},
        "msg_id": {"type": "string", "description": "修剪提示中的 msg_id"},
        "call_id": {"type": "string", "description": "可选：修剪提示中的 call_id（与 msg_id/spill_id 任选其一）"},
        "offset": {"type": "integer", "description": "可选：起始字符偏移量，默认 0"},
        "limit": {"type": "integer", "description": "可选：读取字符数，默认 3200，上限 6000"},
    },
    [],
    "harness",
)
async def _read_tool_output(args, ctx):
    spill_id = str(args.get("spill_id") or "").strip()
    if spill_id:
        try:
            res = read_tool_spill_chunk(
                spill_id,
                offset=int(args.get("offset") or 0),
                limit=int(args.get("limit") or 3200),
            )
        except (ValueError, FileNotFoundError) as e:
            return str(e)
        header = (
            f"[工具溢写原文回读 · spill_id={res['spill_id']} · "
            f"总长={res['total']} 字 · 区间={res['start']}..{res['end']}]"
        )
        tail_hint = (
            f"\n...[后续还有 {res['remaining']} 字，可传 offset={res['end']} 继续读取]"
            if res["remaining"] > 0
            else ""
        )
        return f"{header}\n{res['chunk']}{tail_hint}"

    if not ctx.session_id:
        return "当前没有活跃会话，无法回读工具日志（若已有 spill_id 请直接传入 spill_id）。"
    msg_id = str(args.get("msg_id") or "").strip()
    call_id = str(args.get("call_id") or "").strip()
    if not msg_id and not call_id:
        return "请提供 spill_id、msg_id 或 call_id。"
    row = None
    if msg_id:
        row = db.q1(
            "SELECT id, name, tool_call_id, content FROM messages WHERE id=? AND session_id=? AND role='tool'",
            (msg_id, ctx.session_id),
        )
    if not row and call_id:
        row = db.q1(
            "SELECT id, name, tool_call_id, content FROM messages WHERE tool_call_id=? AND session_id=? AND role='tool' ORDER BY rowid DESC LIMIT 1",
            (call_id, ctx.session_id),
        )
    if not row:
        return f"未在当前会话日志中找到对应的工具输出记录（msg_id={msg_id or '-'}, call_id={call_id or '-'}）。"
    full_txt = str(row.get("content") or "")
    total = len(full_txt)
    start = max(0, int(args.get("offset") or 0))
    span = min(6000, max(1, int(args.get("limit") or 3200)))
    end = min(total, start + span)
    chunk = full_txt[start:end]
    header = f"[工具原始输出回读 · 工具={row.get('name') or 'tool'} · msg_id={row['id']} · 总长={total} 字 · 区间={start}..{end}]"
    tail_hint = f"\n...[后续还有 {total - end} 字，可传 offset={end} 继续读取]" if end < total else ""
    return f"{header}\n{chunk}{tail_hint}"


@tool(
    "read_tool_spill",
    "按 spill_id 与 offset/limit 分段无损读取落盘的超长工具原始输出。",
    {
        "spill_id": {"type": "string", "description": "超长工具输出提示中的 spill_id"},
        "offset": {"type": "integer", "description": "起始字符偏移量，默认 0"},
        "limit": {"type": "integer", "description": "读取字符数（1-6000，默认 3200）"},
    },
    ["spill_id"],
    "harness",
)
async def _read_tool_spill(args, ctx):
    return await _read_tool_output(
        {
            "spill_id": args.get("spill_id") or "",
            "offset": args.get("offset", 0),
            "limit": args.get("limit", 3200),
        },
        ctx,
    )


@tool(
    "search_visual_example",
    "检索并缓存权威科普事例实图（Wikimedia Commons 与中/英文 Wikipedia），返回本机安全图片路径 /api/media/visual-cache/<id> 及授权出处，供输出 ```figure 事例实图卡（纯断网或未找到时提示改用 plot / stepboard / mermaid，严禁编造外部图片链接）。",
    {
        "query": {"type": "string", "description": "要配图的中文或英文核心概念/实物名称（如“惠斯通电桥”“红黑树旋转”“突触结构”）"},
        "en_query": {"type": "string", "description": "可选：对应英文学术检索词（如 Wheatstone bridge / Red-black tree），有助于命中高清原理图"},
        "concept": {"type": "string", "description": "可选：关联知识点名称，便于输出 figure 卡片 concept 字段"},
        "limit": {"type": "integer", "description": "返回图片张数（1-3，默认 2）"},
    },
    ["query"],
    "harness",
)
async def _search_visual_example(args, ctx):
    from . import visual_examples

    q = str(args.get("query") or "").strip()
    en_q = str(args.get("en_query") or "").strip()
    concept_lbl = str(args.get("concept") or q).strip()[:40]
    try:
        lim = max(1, min(3, int(args.get("limit") or 2)))
    except (TypeError, ValueError):
        lim = 2
    res = await visual_examples.search_visual_examples(q, en_query=en_q, limit=lim)
    items = res.get("items") or []
    if not items:
        return str(res.get("fallback_hint") or "未检索到合适示例图，请改用 plot / stepboard / mermaid 直观展示，严禁编造外部图片链接。")
    lines = [
        f"已检索并缓存 {len(items)} 张权威示例图（请直接使用下方本机 `/api/media/visual-cache/...` 路径输出三行 ```figure 块，严禁改写为外部 URL）："
    ]
    for idx, it in enumerate(items, 1):
        lines.append(
            f"{idx}. url={it['url']} | title={it['title']} | source={it['source']} | source_url={it['source_url']}"
            + (f" | concept={concept_lbl}" if concept_lbl else "")
            + (f" | caption={it['caption']}" if it.get("caption") else "")
        )
    return "\n".join(lines)


@tool(
    "search_past_sessions",
    "跨历史会话 FTS5 全文检索过往对话原文（类似 Hermes session_search），用于按需找回几周前讨论过的推导、反例或结论，避免把历史全塞进上下文。",
    {
        "query": {"type": "string", "description": "要查找的历史对话关键词或概念"},
        "k": {"type": "integer", "description": "返回条数（1-12，默认 6）"},
        "exclude_current": {"type": "boolean", "description": "是否排除当前会话（默认 true）"},
    },
    ["query"],
    "harness",
)
async def _search_past_sessions(args, ctx):
    from .. import config as _cfg
    from . import sessions

    is_incog = sessions.is_incognito_session(getattr(ctx, "session_id", None))
    ref_hist = bool(_cfg.get_teaching_style_prefs().get("reference_chat_history", True))
    if is_incog or not ref_hist:
        return "当前已关闭「参考历史对话记录」或处于临时无痕对话模式，暂不检索过往会话记录。"
    q = str(args.get("query") or "").strip()
    if not q:
        return "请提供要检索的历史对话关键词。"
    k = max(1, min(12, int(args.get("k") or 6)))
    excl = ctx.session_id if args.get("exclude_current", True) else None
    hits = sessions.search_past_sessions(q, k=k, exclude_session_id=excl)
    if not hits:
        return f"未在历史会话中找到与「{q}」相关的原始对话记录。"
    lines = [f"在历史会话中检索到 {len(hits)} 条相关对话片段（关键词：{q}）："]
    for h in hits:
        role_lbl = "用户" if h["role"] == "user" else "导师"
        ts = (h.get("created") or "")[:16].replace("T", " ")
        ref = f"session:{h['session_id']}:{h['msg_id']}"
        n = ctx.add_source(f"历史会话 · {h['session_title']}", h["snippet"], "session", ref)
        lines.append(f"[{n}] 《{h['session_title']}》({ts} · {role_lbl})：{h['snippet']}")
    return "\n".join(lines)


@tool(
    "manage_skill",
    "程序性记忆技能管理：在总结出可复用的解题套路、错因排查清单或专属教学流程后，自主查看、创建、原地修订、归档或恢复个人技能（支持 get 查看全文与原地修订保留原编号及既有工具，受单技能 2400 字硬上限与 14/30 天老化治理约束，系统内置技能受保护不可覆写）。",
    {
        "action": {"type": "string", "enum": ["get", "create", "patch", "archive", "restore", "list"], "description": "操作类型（get 读取全文与工具，patch 原地修订保留原编号与未改动工具）"},
        "skill_id": {"type": "string", "description": "技能英文标识（2-40 位小写字母/数字/下划线/短横线）"},
        "name": {"type": "string", "description": "技能中文/可读名称"},
        "description": {"type": "string", "description": "一句话说明何时触发该技能"},
        "instructions": {"type": "string", "description": "新建或原地整段修订时的技能执行步骤（<= 2400 字）"},
        "old_str": {"type": "string", "description": "局部替换时要匹配的原文本片段"},
        "new_str": {"type": "string", "description": "局部替换后的新文本"},
        "trigger": {"type": "string", "description": "可选：触发关键词正则，用 | 分隔"},
        "tools": {"type": "array", "items": {"type": "string"}, "description": "可选：关联常用工具名列表；修订时省略则原样保留既有工具"},
    },
    ["action"],
    "harness",
)
async def _manage_skill(args, ctx):
    from . import protocol
    res = protocol.manage_skill_action(
        str(args.get("action") or ""),
        skill_id=str(args.get("skill_id") or ""),
        name=str(args.get("name") or ""),
        description=str(args.get("description") or ""),
        instructions=str(args.get("instructions") or ""),
        old_str=str(args.get("old_str") or ""),
        new_str=str(args.get("new_str") or ""),
        trigger=str(args.get("trigger") or ""),
        tools=args.get("tools") if isinstance(args.get("tools"), list) else None,
    )
    if not res.get("ok"):
        return f"技能操作失败：{res.get('error') or '未知错误'}"
    act = res["action"]
    if act in ("create", "patch", "archive", "restore") and ctx is not None and isinstance(getattr(ctx, "extra", None), dict):
        ctx.extra["skills_mutated"] = True
    if act == "list":
        sks = res.get("skills") or []
        if not sks:
            return "当前没有技能。"
        lines = [f"技能列表（共 {len(sks)} 项）："]
        for s in sks:
            tools_txt = f" · 关联工具={','.join(s.get('tools') or [])}" if s.get("tools") else ""
            lines.append(
                f"- `{s['id']}`（{s['name']}）· 状态={s['status']} · 使用={s['use_count']}次 · {s['chars']}/{protocol.SKILL_MAX_CHARS}字{tools_txt}"
            )
        return "\n".join(lines)
    if act == "get":
        sk = res.get("skill") or {}
        tools_list = sk.get("tools") or []
        tools_line = "、".join(tools_list) if tools_list else "无"
        return (
            f"技能详情：「{sk.get('name') or sk.get('id')}」（标识：{sk.get('id')}）\n"
            f"简介：{sk.get('description') or '无'}\n"
            f"触发条件：{sk.get('trigger') or '按需调用'}\n"
            f"关联工具：{tools_line}\n"
            f"状态：{sk.get('status')} · 字数：{sk.get('chars')}/{sk.get('limit')}\n"
            f"正文：\n{sk.get('instructions') or ''}"
        )
    if act == "create":
        lbl = res.get("name") or res["skill_id"]
        return f"已创建程序性技能「{lbl}」（{res['chars']}/{res['limit']} 字），后续遇到同类问题时将自动复用。"
    if act == "patch":
        lbl = res.get("name") or res["skill_id"]
        return f"已局部修补技能「{lbl}」（{res['chars']}/{res['limit']} 字，保留原有配置与关联工具）。"
    if act == "archive":
        lbl = res.get("name") or res["skill_id"]
        return f"已归档技能「{lbl}」（已暂存停用，后续可随时重新启用）。"
    if act == "restore":
        lbl = res.get("name") or res["skill_id"]
        return f"已恢复并重新激活技能「{lbl}」。"
    return json.dumps(res, ensure_ascii=False)


# =================================================================== 本地项目工作区工具（边做边教）
@tool(
    "list_project_files",
    "列出当前已关联外部本地项目中的目录与源码文件（仅限已开启项目模式的会话；代码练习工作区 practice/ 请改用 list_user_files）。",
    {
        "subdir": {"type": "string", "description": "可选：仅查看某个子目录，如 src 或 backend/app"},
        "query": {"type": "string", "description": "可选：按路径关键词过滤文件名"},
        "max_files": {"type": "integer", "description": "最多返回文件数，默认 120"},
    },
    [],
    "project",
)
async def _list_project_files(args, ctx):
    from . import project_workspace
    try:
        res = project_workspace.list_project_files(
            subdir=str(args.get("subdir") or ""),
            query=str(args.get("query") or ""),
            max_files=int(args.get("max_files") or 120),
            session_id=ctx.session_id,
        )
    except PermissionError as exc:
        if "ERR_PROJECT_MODE_REQUIRED" in str(exc):
            return "[权限拦截] ERR_PROJECT_MODE_REQUIRED — 当前非项目模式，禁止调用 `list_project_files`。若要查看代码练习工作区（practice/）或对话附件，请改用 `list_user_files`。"
        raise
    proj = res["project"]
    stack_s = " / ".join(res.get("stack") or []) or "通用项目"
    lines = [
        f"### 项目：{proj['name']}（技术栈：{stack_s} · 协作模式：{proj['teach_mode']} · 命中 {res['count']}{'+' if res.get('truncated') else ''} 个文件）"
    ]
    for f in res["files"][:120]:
        lines.append(f"- {f['path']} ({f['language']}, {f['size']} bytes)")
    if not res["files"]:
        lines.append("- （未找到匹配文件）")
    return "\n".join(lines)


@tool(
    "search_project",
    "在当前已关联本地项目的源码中按关键词或正则表达式全局检索匹配行（返回文件路径与行号），用于快速定位函数、类、报错信息或配置项。",
    {
        "query": {"type": "string", "description": "搜索关键词或正则表达式"},
        "subdir": {"type": "string", "description": "可选：限定搜索子目录"},
        "is_regex": {"type": "boolean", "description": "是否按正则匹配，默认 false"},
    },
    ["query"],
    "project",
)
async def _search_project(args, ctx):
    from . import project_workspace
    res = project_workspace.search_project(
        query=str(args.get("query") or ""),
        subdir=str(args.get("subdir") or ""),
        is_regex=bool(args.get("is_regex")),
        session_id=ctx.session_id,
    )
    matches = res.get("matches") or []
    if not matches:
        return f"在项目「{res['project']}」（扫描 {res['scanned_files']} 个文件）中未检索到「{res['query']}」。"
    lines = [f"在项目「{res['project']}」中找到 {len(matches)}{'+' if res.get('truncated') else ''} 处匹配（查询：{res['query']}）："]
    for m in matches:
        lines.append(f"- {m['path']}:{m['line']} | {m['text']}")
    return "\n".join(lines)


@tool(
    "read_project_file",
    "按行号范围读取当前已关联外部本地项目中的源码（仅限已开启项目模式的会话；代码练习工作区 practice/ 文件或附件请改用 read_user_file）。",
    {
        "path": {"type": "string", "description": "项目内相对路径，如 src/main.c 或 backend/app/main.py"},
        "start_line": {"type": "integer", "description": "起始行号（从 1 开始），默认 1"},
        "end_line": {"type": "integer", "description": "结束行号（含），默认从起始行起读 260 行"},
    },
    ["path"],
    "project",
)
async def _read_project_file(args, ctx):
    from . import project_workspace
    try:
        info = project_workspace.read_project_file(
            str(args.get("path") or ""),
            start_line=int(args.get("start_line") or 1),
            end_line=int(args["end_line"]) if args.get("end_line") else None,
            with_line_numbers=True,
            session_id=ctx.session_id,
        )
    except PermissionError as exc:
        if "ERR_PROJECT_MODE_REQUIRED" in str(exc):
            return "[权限拦截] ERR_PROJECT_MODE_REQUIRED — 当前非项目模式，禁止调用 `read_project_file`。若要读取代码练习工作区（practice/）或对话附件，请改用 `read_user_file`；若用户已内联源码，请直接点评。"
        raise
    n = ctx.add_source(f"{info['project']}/{info['path']}", info["content"][:700], "project", info["path"])
    return (
        f"[{n}] 项目文件：{info['path']}（项目：{info['project']} · 语言：{info['language']} · "
        f"第 {info['start_line']}-{info['end_line']} / 共 {info['total_lines']} 行）\n{info['numbered']}"
    )


@tool(
    "edit_project_file",
    "在当前已关联本地项目中精准局部修改（传入 target 与 replacement）或新建/覆写文件（传入 content），自动保存可一键撤回的检查点并返回 Diff。修改前请先用 read_project_file 看清原文，务必通过 reason 讲清修改理由。",
    {
        "path": {"type": "string", "description": "项目内相对路径"},
        "target": {"type": "string", "description": "推荐：要替换的原文件精确代码片段（需在文件中唯一出现，保留缩进）"},
        "replacement": {"type": "string", "description": "替换后的新代码片段"},
        "content": {"type": "string", "description": "新建文件或整文件覆写时的完整文件内容（与 target/replacement 二选一）"},
        "reason": {"type": "string", "description": "简明说明本次修改的原因与原理（展示在红绿差异审批卡片上）"},
    },
    ["path"],
    "project",
    policy="ask",
)
async def _edit_project_file(args, ctx):
    from . import project_workspace
    exp = ctx.extra.pop("expected_project_edit", None) if isinstance(ctx.extra, dict) else None
    res = project_workspace.edit_project_file(
        str(args.get("path") or ""),
        content=args.get("content"),
        target=args.get("target"),
        replacement=args.get("replacement"),
        reason=str(args.get("reason") or ""),
        run_id=ctx.run_id,
        session_id=ctx.session_id,
        tool_name="edit_project_file",
        expected_before_sha256=exp.get("before_sha256") if isinstance(exp, dict) else None,
        expected_created=exp.get("created") if isinstance(exp, dict) else None,
    )
    action = "新建" if res["created"] else "修改"
    out = f"已{action}项目文件：{res['path']}（项目：{res['project']} · 共 {res['lines']} 行 · 已自动保存可一键撤回快照）"
    if res.get("diff"):
        out += f"\n变更对比：\n```diff\n{res['diff']}\n```"
    return out


@tool(
    "run_project_check",
    "在当前已关联本地项目根目录执行编译、单测或静态检查命令（如 pytest / python / cmake / make / npm test / node / g++ / cargo check），用于验证刚修改的代码是否正确。",
    {
        "command": {"type": "string", "description": "要在项目根目录执行的命令，如 pytest -q 或 python main.py"},
        "timeout_s": {"type": "number", "description": "超时秒数（2-45，默认 20）"},
    },
    ["command"],
    "project",
    policy="ask",
)
async def _run_project_check(args, ctx):
    import asyncio as _asyncio
    from . import project_workspace
    res = await _asyncio.to_thread(
        project_workspace.run_project_check,
        str(args.get("command") or ""),
        float(args.get("timeout_s") or 20.0),
        session_id=ctx.session_id,
    )
    status = "通过 ✓" if res["ok"] else f"退出码 {res['exit_code']} ✕"
    parts = [f"项目命令检验 `{res['command']}`：{status} · 耗时 {res['duration_ms']} ms"]
    if res.get("stdout"):
        parts.append(f"标准输出：\n{res['stdout']}")
    if res.get("stderr"):
        parts.append(f"错误/告警输出：\n{res['stderr']}")
    return "\n".join(parts)


@tool(
    "update_plan_state",
    "仅在 3 步及以上复杂多步骤学习或实战任务中维护会话级任务进度清单与当前焦点（1–2 步轻巧问答严禁调用，保持隐身零开销）。",
    {
        "steps": {
            "type": "array",
            "description": "完整有序步骤列表（>=3 步激活，最多 12 步；传空数组可清空）",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "status": {"type": "string", "enum": ["pending", "in_progress", "done", "skipped", "failed"]},
                    "note": {"type": "string"},
                },
                "required": ["title", "status"],
            },
        },
        "focus": {"type": "string", "description": "可选：当前聚焦步骤名称或简短说明"},
        "step_id": {"type": "string", "description": "可选：仅更新单个步骤状态时传入该步骤 ID"},
        "status": {"type": "string", "enum": ["pending", "in_progress", "done", "skipped", "failed"], "description": "配合 step_id 使用"},
        "note": {"type": "string", "description": "配合 step_id 使用的步骤备注"},
    },
    [],
    "harness",
)
async def _update_plan_state(args, ctx):
    from . import plan_state

    if not ctx.session_id:
        return "当前没有活跃会话，无法更新计划状态。"
    step_id = str(args.get("step_id") or "").strip()
    if step_id and args.get("steps") is None:
        res = plan_state.update_step(
            ctx.session_id,
            step_id,
            status=args.get("status"),
            note=args.get("note"),
            run_id=ctx.run_id,
        )
    else:
        res = plan_state.set_plan(
            ctx.session_id,
            steps=args.get("steps"),
            focus=args.get("focus"),
            run_id=ctx.run_id,
        )
    ctx.extra["plan_state_updated"] = res
    if not res.get("active"):
        return "任务步骤少于 3 步，计划状态机保持隐身（未激活，零额外上下文开销）。"
    sm = res.get("summary") or {}
    return (
        f"已更新计划状态（完成 {sm.get('done', 0)}/{sm.get('total', 0)} · 当前焦点：{res.get('focus') or '按步骤推进'}）。"
    )


def _op_touches_blocked_vault_path(store_mod: Any, op: dict[str, Any]) -> bool:
    """检查单条笔记库治理操作是否触碰受保护的私密或隔离目录（_private / _memories / _inbox）。"""
    cands = [
        op.get("path"),
        op.get("src"),
        op.get("dst_path"),
        op.get("folder"),
        op.get("src_folder"),
        op.get("target_folder"),
        op.get("wrapper_folder"),
        op.get("drop_path"),
        op.get("keep_path"),
    ]
    return _is_ai_note_write_blocked(store_mod, *[str(c) for c in cands if c])


def _summarize_vault_folder_tree(store_mod: Any, scope_folder: str = "", max_rows: int = 35) -> list[str]:
    """统计笔记库多级目录树（每目录递归篇数与空目录标记，自动过滤受隔离/私密目录）。"""
    scope_clean = str(scope_folder or "").strip().replace("\\", "/").strip("/")
    scope_low = scope_clean.lower()
    all_folders = [
        f for f in store_mod.list_folders()
        if not _is_ai_note_write_blocked(store_mod, f)
        and (not scope_clean or f.lower() == scope_low or f.lower().startswith(scope_low + "/"))
    ]
    rows = db.q("SELECT path FROM notes")
    direct_counts: dict[str, int] = {}
    rec_counts: dict[str, int] = {}
    root_notes = 0
    for r in rows:
        rel = str(r.get("path") or "").strip().replace("\\", "/").strip("/")
        if not rel or _is_ai_note_write_blocked(store_mod, rel):
            continue
        if scope_clean and not (rel.lower() == scope_low or rel.lower().startswith(scope_low + "/")):
            continue
        if "/" not in rel:
            root_notes += 1
            continue
        parts = rel.split("/")[:-1]
        direct_f = "/".join(parts)
        direct_counts[direct_f] = direct_counts.get(direct_f, 0) + 1
        cur = ""
        for seg in parts:
            cur = f"{cur}/{seg}" if cur else seg
            rec_counts[cur] = rec_counts.get(cur, 0) + 1

    all_folder_set = sorted(set(all_folders) | set(rec_counts.keys()))
    lines: list[str] = []
    if not scope_clean:
        lines.append(f"- 根目录直属笔记：{root_notes} 篇 · 可见目录总数：{len(all_folder_set)} 个")
    shown = 0
    for f in all_folder_set:
        if shown >= max_rows:
            lines.append(f"- …（其余 {len(all_folder_set) - shown} 个子目录已省略）")
            break
        tot = rec_counts.get(f, 0)
        direct = direct_counts.get(f, 0)
        empty_mark = " [空目录]" if tot == 0 else ""
        detail = f"{tot} 篇" if tot == direct else f"共 {tot} 篇（直属 {direct} 篇）"
        lines.append(f"- `{f}/`：{detail}{empty_mark}")
        shown += 1
    return lines


@tool(
    "audit_vault",
    "只读体检用户的本地笔记库：扫描多级目录树、可自动纠偏断链、缺失目标断链、高频未链接概念提及、待入图枢纽笔记、噪点标签、缺失学科属性、空目录、套娃外层目录、逐字节重复副本以及知识网健康度。整理、修断链、补双链或清理目录前优先调用本工具。",
    {
        "scope_folder": {"type": "string", "description": "可选：仅体检指定目录（如 建模知识库）；留空表示全库体检"},
        "limit": {"type": "integer", "description": "每类诊断明细最多返回条数（1-80，默认 30）"},
        "include_folders": {"type": "boolean", "description": "是否附带当前多级目录树概览（默认 true）"},
        "use_ai": {"type": "boolean", "description": "可选：是否调用模型补充语义断链匹配与孤立概念建议（默认 false，纯确定性毫秒扫描）"},
    },
    [],
    "notes",
    policy="auto",
)
async def _audit_vault(args, ctx):
    from ..vault import curator_ops, store

    scope = str(args.get("scope_folder") or "").strip().replace("\\", "/").strip("/")
    if scope and _is_ai_note_write_blocked(store, scope):
        return "[权限拦截] 目标目录位于私密或受隔离区域，按隐私保护策略禁止读取或体检。"
    try:
        lim = max(1, min(80, int(args.get("limit") or 30)))
    except (TypeError, ValueError):
        lim = 30
    use_ai = bool(args.get("use_ai", False))
    include_folders = bool(args.get("include_folders", True))

    report = await curator_ops.audit_vault(use_ai=use_ai, scope_folder=scope, limit=lim)
    sm = report.get("summary") or {}
    scope_lbl = f"目录 `{scope}/`" if scope else "全库"
    lines: list[str] = [
        f"笔记库体检报告（范围：{scope_lbl}）：",
        (
            f"- 概览：共 {sm.get('total_notes', 0)} 篇笔记 · "
            f"有效双链 {sm.get('resolved_links', 0)} 条 · "
            f"断链 {sm.get('broken_links', 0)} 条（可自动修复 {sm.get('fixable_broken_count', 0)} / 缺失目标 {sm.get('missing_targets_count', 0)}）"
        ),
        (
            f"- 待治理项：未链接概念提及 {sm.get('unlinked_mentions_count', 0)} 处 · "
            f"高被引待入图枢纽 {sm.get('hub_tag_count', 0)} 篇 · "
            f"噪点标签 {sm.get('noise_tags_count', 0)} 篇 · "
            f"缺失学科 {sm.get('missing_subject_count', 0)} 篇"
        ),
        (
            f"- 目录与知识网：目录治理建议 {sm.get('folder_hygiene_count', 0)} 项（空目录、套娃目录与重复副本） · "
            f"散乱待归位笔记 {max(0, int(sm.get('organize_changed_count', 0)) - int(sm.get('folder_hygiene_count', 0)))} 篇 · "
            f"知识网健康度 {sm.get('graph_health_score', 0)}/100（孤立概念 {sm.get('isolated_concepts_count', 0)} 个）"
        ),
    ]

    if include_folders:
        f_lines = _summarize_vault_folder_tree(store, scope_folder=scope, max_rows=30)
        if f_lines:
            lines.append("\n目录结构概览：")
            lines.extend(f_lines)

    folder_ops = (report.get("organize") or {}).get("folder_ops") or []
    if folder_ops:
        lines.append(f"\n目录卫生与去重建议（展示前 {min(12, len(folder_ops))} / {len(folder_ops)} 项）：")
        for fop in folder_ops[:12]:
            opk = fop.get("op")
            if opk == "delete_empty_folder":
                lines.append(f"- [空目录] 删除空文件夹 `{fop.get('folder')}`")
            elif opk == "unwrap_folder":
                lines.append(f"- [套娃目录] 展开 `{fop.get('src_folder')}` → `{fop.get('target_folder')}`（{fop.get('reason') or ''}）")
            elif opk == "dedup_note":
                lines.append(f"- [重复副本] 移入回收站 `{fop.get('drop_path')}`（保留 `{fop.get('keep_path')}`）")

    fixable = (report.get("broken_links") or {}).get("fixable") or []
    if fixable:
        lines.append(f"\n可自动纠偏断链（展示前 {min(10, len(fixable))} / {len(fixable)} 项）：")
        for it in fixable[:10]:
            lines.append(f"- `{it.get('src')}`：`[[{it.get('old_target')}]]` → `[[{it.get('suggested_target')}]]`（{it.get('reason') or ''}）")

    missing = (report.get("broken_links") or {}).get("missing_targets") or []
    if missing:
        lines.append(f"\n缺失目标断链（展示前 {min(8, len(missing))} / {len(missing)} 项）：")
        for mt in missing[:8]:
            lines.append(f"- `[[{mt.get('target')}]]`（被引用 {mt.get('ref_count', 0)} 次，如 `{(mt.get('sample_sources') or [''])[0]}`）")

    unlinked = (report.get("auto_links") or {}).get("unlinked_mentions") or []
    if unlinked:
        lines.append(f"\n高频未链接概念提及（展示前 {min(10, len(unlinked))} / {len(unlinked)} 项）：")
        for ul in unlinked[:10]:
            lines.append(f"- `{ul.get('src')}` 提及“{ul.get('target_title')}” → 可补双链至 `{ul.get('dst_path')}`")

    hubs = (report.get("auto_links") or {}).get("hub_tag_candidates") or []
    if hubs:
        lines.append(f"\n高被引待入图枢纽（展示前 {min(8, len(hubs))} / {len(hubs)} 项）：")
        for hb in hubs[:8]:
            lines.append(f"- `{hb.get('path')}` → 建议加标签 `#{hb.get('suggested_tag')}`")

    noise = (report.get("corrections") or {}).get("noise_tags") or []
    if noise:
        lines.append(f"\n噪点标签待清理（展示前 {min(8, len(noise))} / {len(noise)} 项）：")
        for nt in noise[:8]:
            bad_s = ", ".join(f"#{b}" for b in (nt.get("bad_tags") or [])[:4])
            lines.append(f"- `{nt.get('path')}`：移除 {bad_s}")

    miss_subj = (report.get("corrections") or {}).get("missing_subjects") or []
    if miss_subj:
        lines.append(f"\n缺失学科待补齐（展示前 {min(8, len(miss_subj))} / {len(miss_subj)} 项）：")
        for ms in miss_subj[:8]:
            lines.append(f"- `{ms.get('path')}` → 学科“{ms.get('suggested_subject')}”")

    loose = [it for it in ((report.get("organize") or {}).get("items") or []) if it.get("changed")]
    if loose:
        lines.append(f"\n散乱笔记归位建议（展示前 {min(8, len(loose))} / {len(loose)} 项）：")
        for lo in loose[:8]:
            lines.append(f"- `{lo.get('path')}` → `{lo.get('suggested_folder')}/`")

    lines.append(
        "\n下一步：向用户简要汇报以上发现，经确认后可调用 `curate_vault` 一键批量执行修复、补链、清理与知识网同步，"
        "或调用 `manage_vault_folders` 做精细建目录、改名与批量移动笔记。"
    )
    return "\n".join(lines)


@tool(
    "curate_vault",
    "原子执行笔记库批量纠错、自动双链补全、噪点标签清理、学科补齐、高被引枢纽入图、空/套娃目录清理、重复副本去重（移入可恢复回收站）、散乱笔记归位与知识网同步。私密目录永久受保护。",
    {
        "actions": {
            "type": "array",
            "description": "一键批量治理动作列表（自动先做确定性体检并执行对应提案）",
            "items": {
                "type": "string",
                "enum": [
                    "fix_broken_links",
                    "insert_autolinks",
                    "clean_noise_tags",
                    "backfill_subjects",
                    "promote_hub_tags",
                    "clean_empty_folders",
                    "unwrap_wrapper_folders",
                    "dedup_copies",
                    "organize_loose_notes",
                    "rescan_and_sync",
                ],
            },
        },
        "scope_folder": {"type": "string", "description": "可选：仅治理指定文件夹（留空为全库）"},
        "limit": {"type": "integer", "description": "每类批量治理动作最多执行条数（1-200，默认 40）"},
        "ops": {
            "type": "array",
            "description": "可选：精确操作数组（如 fix_broken_link / insert_wikilink / clean_noise_tags / set_subject / promote_tag / move_note / delete_empty_folder / unwrap_folder / dedup_note / rescan_and_sync）",
            "items": {"type": "object"},
        },
        "sync_graph": {"type": "boolean", "description": "执行完毕后是否自动增量同步知识网（默认 true）"},
    },
    [],
    "notes",
    policy="ask",
)
async def _curate_vault(args, ctx):
    from collections import Counter
    from ..vault import curator_ops, store

    scope = str(args.get("scope_folder") or "").strip().replace("\\", "/").strip("/")
    if scope and _is_ai_note_write_blocked(store, scope):
        return "[权限拦截] 目标目录位于私密或受隔离区域，按隐私保护策略禁止 AI 修改。"

    raw_actions = [str(a).strip().lower() for a in (args.get("actions") or []) if str(a).strip()]
    raw_ops = [op for op in (args.get("ops") or []) if isinstance(op, dict)]
    if not raw_actions and not raw_ops:
        return "错误：请至少指定 `actions`（如 fix_broken_links / insert_autolinks / clean_empty_folders / unwrap_wrapper_folders / dedup_copies）或 `ops`。"

    try:
        lim = max(1, min(200, int(args.get("limit") or 40)))
    except (TypeError, ValueError):
        lim = 40
    sync_graph = bool(args.get("sync_graph", True))

    planned_ops: list[dict[str, Any]] = []
    if raw_actions:
        audit_actions = [a for a in raw_actions if a != "rescan_and_sync"]
        if audit_actions:
            rep = await curator_ops.audit_vault(use_ai=False, scope_folder=scope, limit=lim)
            act_set = set(audit_actions)
            if "fix_broken_links" in act_set:
                planned_ops.extend(((rep.get("broken_links") or {}).get("fixable") or [])[:lim])
            if "insert_autolinks" in act_set:
                planned_ops.extend(((rep.get("auto_links") or {}).get("unlinked_mentions") or [])[:lim])
            if "clean_noise_tags" in act_set:
                planned_ops.extend(((rep.get("corrections") or {}).get("noise_tags") or [])[:lim])
            if "backfill_subjects" in act_set:
                planned_ops.extend(((rep.get("corrections") or {}).get("missing_subjects") or [])[:lim])
            if "promote_hub_tags" in act_set:
                planned_ops.extend(((rep.get("auto_links") or {}).get("hub_tag_candidates") or [])[:lim])
            folder_ops = (rep.get("organize") or {}).get("folder_ops") or []
            if "unwrap_wrapper_folders" in act_set:
                planned_ops.extend([f for f in folder_ops if f.get("op") == "unwrap_folder"][:lim])
            if "dedup_copies" in act_set:
                planned_ops.extend([f for f in folder_ops if f.get("op") == "dedup_note"][:lim])
            if "clean_empty_folders" in act_set:
                planned_ops.extend([f for f in folder_ops if f.get("op") == "delete_empty_folder"][:lim])
            if "organize_loose_notes" in act_set:
                loose_items = [it for it in ((rep.get("organize") or {}).get("items") or []) if it.get("changed")]
                for it in loose_items[:lim]:
                    planned_ops.append({
                        "op": "move_note",
                        "path": it["path"],
                        "target_folder": it.get("suggested_folder") or "",
                    })
        if "rescan_and_sync" in raw_actions:
            planned_ops.append({"op": "rescan_and_sync"})

    planned_ops.extend(raw_ops)

    safe_ops: list[dict[str, Any]] = []
    blocked_cnt = 0
    for op in planned_ops:
        if _op_touches_blocked_vault_path(store, op):
            blocked_cnt += 1
            continue
        safe_ops.append(op)

    if not safe_ops:
        if blocked_cnt:
            return f"[权限拦截] 所选 {blocked_cnt} 项操作全部涉及私密或受隔离目录，已按隐私保护策略拦截。"
        return "当前范围内没有检测到需要执行的待治理条目，笔记库已是整洁状态。"

    res = await curator_ops.apply_vault_curation(safe_ops, sync_graph=sync_graph)
    applied = res.get("applied") or []
    skipped = res.get("skipped") or []
    if applied and ctx is not None and isinstance(getattr(ctx, "extra", None), dict):
        ctx.extra["vault_mutated"] = True

    op_labels = {
        "fix_broken_link": "修复断链",
        "insert_wikilink": "补全自动双链",
        "clean_noise_tags": "清理噪点标签",
        "batch_clean_noise_tags": "批量清理噪点标签",
        "set_subject": "补齐学科属性",
        "batch_set_subject": "批量补齐学科属性",
        "promote_tag": "高被引枢纽入图",
        "move_note": "整理移动笔记",
        "delete_empty_folder": "删除空文件夹",
        "unwrap_folder": "拆除套娃外层目录",
        "dedup_note": "重复副本移入回收站",
        "rescan_and_sync": "全库重扫与同步",
    }
    counts = Counter(str(x.get("op") or "other") for x in applied)
    lines = [
        f"笔记库治理完成：成功执行 {len(applied)} 项，跳过 {len(skipped)} 项"
        + (f"，隐私策略拦截 {blocked_cnt} 项" if blocked_cnt else "")
        + "。"
    ]
    for opk, cnt in counts.most_common():
        lines.append(f"- {op_labels.get(opk, opk)}：{cnt} 项")
    gs = res.get("graph_sync")
    if isinstance(gs, dict):
        lines.append(
            f"- 知识网已增量同步：新增概念 {gs.get('added_concepts', 0)}，关联连边 {gs.get('added_links', 0)}"
        )
    if skipped:
        sample_sk = "；".join(f"{x.get('op')}({x.get('reason')})" for x in skipped[:5])
        lines.append(f"- 跳过原因示例：{sample_sk}")
    return "\n".join(lines)


@tool(
    "manage_vault_folders",
    "管理本地笔记库的多级文件夹结构：列出目录树（list，纯只读免审批）、新建目录（create）、重命名/移动目录并自动更新全库双链与画布引用（rename）、批量移动笔记到指定目录（move_notes）、删除空文件夹（delete_empty，永不强删非空目录）。私密目录永久受保护。",
    {
        "action": {
            "type": "string",
            "enum": ["list", "create", "rename", "move_notes", "delete_empty"],
            "description": "目录操作类型",
        },
        "folder": {"type": "string", "description": "目标目录路径（list 时为可选过滤前缀；create/delete_empty 为目录路径；rename 为原目录路径）"},
        "new_folder": {"type": "string", "description": "rename 时的新目录路径，或 move_notes 时的目标目录（留空字符串表示移回根目录）"},
        "note_paths": {
            "type": "array",
            "items": {"type": "string"},
            "description": "move_notes 时待移动的笔记相对路径列表（最多 100 篇）",
        },
        "sync_graph": {"type": "boolean", "description": "重命名或移动笔记后是否增量同步知识网（默认 true）"},
    },
    ["action"],
    "notes",
    policy="ask",
)
async def _manage_vault_folders(args, ctx):
    from ..graph import auto_link
    from ..vault import store

    act = str(args.get("action") or "").strip().lower()
    folder = str(args.get("folder") or "").strip().replace("\\", "/").strip("/")
    new_folder = str(args.get("new_folder") or "").strip().replace("\\", "/").strip("/")
    sync_graph = bool(args.get("sync_graph", True))

    if folder and _is_ai_note_write_blocked(store, folder):
        return "[权限拦截] 目标目录位于私密或受隔离区域，按隐私保护策略禁止操作。"
    if new_folder and _is_ai_note_write_blocked(store, new_folder):
        return "[权限拦截] 新目标目录位于私密或受隔离区域，按隐私保护策略禁止操作。"

    if act == "list":
        f_lines = _summarize_vault_folder_tree(store, scope_folder=folder, max_rows=60)
        if not f_lines:
            return "当前笔记库尚无可见子目录。"
        hdr = f"笔记库目录树（过滤：`{folder}/`）：" if folder else "笔记库目录树："
        return hdr + "\n" + "\n".join(f_lines)

    if act == "create":
        if not folder:
            return "错误：创建目录需要提供 `folder` 路径（如 `运筹与建模/01-线性规划`）。"
        created = store.create_folder(folder)
        if ctx is not None and isinstance(getattr(ctx, "extra", None), dict):
            ctx.extra["vault_mutated"] = True
        return f"已创建目录：`{created}/`"

    if act == "rename":
        if not folder or not new_folder:
            return "错误：重命名/迁移目录需要同时提供 `folder`（原路径）与 `new_folder`（新路径）。"
        if folder == new_folder:
            return f"原目录与目标目录相同（`{folder}`），无需改动。"
        res = store.rename_folder(folder, new_folder)
        if ctx is not None and isinstance(getattr(ctx, "extra", None), dict):
            ctx.extra["vault_mutated"] = True
        sync_txt = ""
        if sync_graph:
            try:
                gs = await auto_link.sync_vault_and_kb_to_graph(include_kb=False)
                sync_txt = f"；知识网已同步（新增概念 {gs.get('added_concepts', 0)}，连边 {gs.get('added_links', 0)}）"
            except Exception as exc:  # noqa: BLE001
                log.debug("manage_vault_folders rename graph sync skipped: %s", exc)
        return f"已将目录 `{folder}/` 重命名为 `{res.get('folder') or new_folder}/`（共迁移 {res.get('moved_count', 0)} 篇笔记并自动更新双链引用{sync_txt}）。"

    if act == "move_notes":
        raw_paths = [str(p).strip().replace("\\", "/").lstrip("/") for p in (args.get("note_paths") or []) if str(p).strip()]
        if not raw_paths:
            return "错误：move_notes 需要提供至少一篇待移动笔记路径 `note_paths`。"
        moved: list[str] = []
        skipped: list[str] = []
        for rel in raw_paths[:100]:
            if _is_ai_note_write_blocked(store, rel):
                skipped.append(f"{rel}（私密受保护）")
                continue
            try:
                mv = store.move_note_to_folder(rel, new_folder)
                moved.append(f"`{rel}` → `{mv['path']}`")
            except Exception as exc:  # noqa: BLE001
                skipped.append(f"{rel}（{type(exc).__name__}）")
        if moved and ctx is not None and isinstance(getattr(ctx, "extra", None), dict):
            ctx.extra["vault_mutated"] = True
        sync_txt = ""
        if moved and sync_graph:
            try:
                gs = await auto_link.sync_vault_and_kb_to_graph(include_kb=False)
                sync_txt = f"\n- 知识网已增量同步（新增概念 {gs.get('added_concepts', 0)}，连边 {gs.get('added_links', 0)}）"
            except Exception as exc:  # noqa: BLE001
                log.debug("manage_vault_folders move_notes graph sync skipped: %s", exc)
        dest_lbl = f"`{new_folder}/`" if new_folder else "根目录"
        out_lines = [f"批量移动笔记完成（目标：{dest_lbl}）：成功 {len(moved)} 篇，跳过 {len(skipped)} 篇。"]
        for m_line in moved[:12]:
            out_lines.append(f"- {m_line}")
        if len(moved) > 12:
            out_lines.append(f"- …（其余 {len(moved) - 12} 篇已移动）")
        if skipped:
            out_lines.append(f"- 跳过：{'；'.join(skipped[:6])}")
        return "\n".join(out_lines) + sync_txt

    if act == "delete_empty":
        if not folder:
            return "错误：删除空目录需要提供 `folder` 路径。"
        store.delete_folder(folder, mode="empty_only")
        if ctx is not None and isinstance(getattr(ctx, "extra", None), dict):
            ctx.extra["vault_mutated"] = True
        return f"已删除空目录：`{folder}/`"

    return f"错误：不支持的目录操作 `{act}`（支持 list / create / rename / move_notes / delete_empty）。"
