"""工具注册表与权限策略（auto / ask / deny）。

工具处理函数签名：async def handler(args: dict, ctx: ToolContext) -> str
检索类工具会把命中的资料登记到 ctx.sources，模型用 [n] 引用。
"""
from __future__ import annotations

import ast
import io
import json
import math
import re
import tokenize
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .. import db
from ..providers.base import ToolSpec
from ..util import count_tokens, excerpt_around_query, truncate_tokens
from .diagnostics import SPILL_TOKEN_THRESHOLD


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


_NOTE_WRITE_TOOLS = {"create_note", "update_note", "append_note", "write_note_outline"}

# 纯只读无副作用工具集合：单轮并发调用时可安全并行执行，显著降低多源检索延迟
READ_ONLY_TOOLS: frozenset[str] = frozenset({
    "search_notes", "read_note", "search_kb", "get_concept", "expand_neighbors",
    "learning_path", "get_wrong_questions", "get_logic_dag", "calculate",
    "verify_math", "symbolic_series", "find_isomorphism", "web_search", "web_fetch",
    "list_user_files", "read_user_file", "list_project_files", "search_project", "read_project_file",
    "search_store_packs", "read_tool_output", "read_tool_spill", "search_past_sessions",
    "load_skill", "discover_extra_tools", "export_flashcards",
})

SPILL_CHAR_THRESHOLD = 9600
_VALID_SPILL_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,64}$")
_NO_SPILL_TOOLS: frozenset[str] = frozenset({"read_tool_output", "read_tool_spill"})

TOOL_TIMEOUTS: dict[str, float] = {
    "delegate_subsession": 60.0,
    "verify_code_snippet": 20.0,
    "run_project_check": 45.0,
    "web_search": 18.0,
    "web_fetch": 18.0,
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
        except Exception:
            pass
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
        if not sympy_expand_cost_safe(expr):
            raise ValueError("expression expansion complexity exceeds safe limit")
        return sp.expand(expr)

    def _safe_simplify(expr: Any) -> Any:
        if not sympy_expand_cost_safe(expr):
            raise ValueError("expression simplification complexity exceeds safe limit")
        return sp.simplify(expr)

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
        "simplify": _safe_simplify, "expand": _safe_expand, "factor": sp.factor,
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
    blocks.append(f"（以上 {len(qs)} 道练习题已暂存至待确认草稿箱，审阅确认后正式入题库。）")
    return "\n\n".join(blocks)


@tool("calculate", "用 SymPy 精确计算 / 化简 / 求导 / 积分，或等价性核验。表达式使用 SymPy 语法。",
      {"expression": {"type": "string"}, "mode": {"type": "string", "enum": ["simplify", "verify_equal"]}, "compare_expression": {"type": "string"}},
      ["expression"], "math")
async def _calc(args, ctx):
    import sympy as sp
    loc = {"pi": sp.pi, "e": sp.E, "E": sp.E, "I": sp.I, "oo": sp.oo}
    if args.get("mode") == "verify_equal" and args.get("compare_expression"):
        a = safe_sympy_expr(args["expression"], local_dict=loc)
        b = safe_sympy_expr(args["compare_expression"], local_dict=loc)
        diff = sp.simplify(a - b)
        return "等价" if diff == 0 else f"不等价（差为 {diff}）"
    expr = safe_sympy_expr(args["expression"], local_dict=loc)
    res = sp.simplify(expr.doit() if hasattr(expr, "doit") else expr)
    num = ""
    try:
        num = f" ≈ {float(sp.N(res)):.6g}"
    except (TypeError, ValueError):
        pass
    return f"{sp.latex(res)}{num}"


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
        "请严格使用以下三个三级标题组织输出，供主会话区分有依据事实与待确认边界：\n"
        "### 结论\n（直接给出具体、可操作的结论）\n"
        "### 依据\n（列出检索出处编号、定理前提或关键推导验证步骤）\n"
        "### 不确定处\n（如实说明资料未覆盖处、前提假设或边界限制；若无则写“无”）"
    )
    if pre_notes:
        sys_prompt += f"\n\n检索证据：\n{pre_notes}"
    res = await llm.complete([Message("user", f"{prefix}\n{task_text}")], system=sys_prompt, purpose="chat", session_id=child["id"])
    structured_txt = _normalize_subsession_sections(res.text, role_key=role_key, has_evidence=has_evidence)
    structured_txt, _ = _expr.sanitize_learner_text(structured_txt, user_text=task_text)
    sessions.add_message(child["id"], "assistant", structured_txt, tokens_in=res.usage.input, tokens_out=res.usage.output)
    return f"[子会话 #{child['id']} · {label}]\n{structured_txt}"


# =================================================================== Harness 通用代码与文件工具集
@tool(
    "list_user_files",
    "列出用户的代码练习工作区文件、当前对话已上传的代码/文档附件以及最近笔记文件，帮助查看用户有哪些代码或文档可供阅读和修改。",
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
    "读取用户的代码文件、当前对话上传的附件或笔记（带行号），用于查看用户的练习代码、审阅定位 Bug 或配合讲解。",
    {
        "path": {"type": "string", "description": "文件相对路径或附件文件名，如 embedded/ring_buffer.cpp 或 uploads/main.py"},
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
    from ..learn import drafts as draft_store
    md_body = f"# {title}\n\n" + "\n".join(f"- {s}" for s in sections) + "\n"
    dr = draft_store.create_draft(
        kind="note",
        title=title,
        payload={
            "session_id": ctx.session_id or "",
            "title": title,
            "subject": "学习梳理",
            "folder": "学习梳理",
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
    "延迟加载冷门扩展工具（联网搜索、笔记目录索引、泰勒级数、跨学科同构、闪卡导出、工作区读写、专家子会话等）。",
    {"tool_name": {"type": "string", "description": "要解锁的冷门工具名称"}},
    ["tool_name"],
    "harness",
)
async def _discover_extra_tools(args, ctx):
    tname = (args.get("tool_name") or "").strip()
    eff_pol, deny_reason = get_effective_policy(tname, mode=ctx.mode, session_id=ctx.session_id)
    if eff_pol == "deny":
        return f"[权限拦截] {deny_reason or f'工具 `{tname}` 在当前会话策略下已被禁止解锁。'}"
    found = next((s for s in specs([tname]) if s.name == tname), None)
    if not found:
        return f"未找到扩展工具「{tname}」，可能已被禁用或不存在。"
    unlocked = ctx.extra.setdefault("unlocked_cold_tools", [])
    if not any(s.name == found.name for s in unlocked):
        unlocked.append(found)
    paired_note = ""
    # 解锁 web_search 时顺带解锁配套的 web_fetch（反之亦然），省去一次多轮往返
    pair_map = {"web_search": "web_fetch", "web_fetch": "web_search"}
    pair_name = pair_map.get(found.name)
    if pair_name and get_policy(pair_name) != "deny":
        pair_spec = next((s for s in specs([pair_name]) if s.name == pair_name), None)
        if pair_spec and not any(s.name == pair_spec.name for s in unlocked):
            unlocked.append(pair_spec)
            paired_note = f"\n同时已配套解锁 `{pair_spec.name}`（{pair_spec.description}）。"
    return f"已解锁工具 `{found.name}`：{found.description}\n参数 Schema：{json.dumps(found.parameters, ensure_ascii=False)}{paired_note}\n现在你可以在下一步直接调用它。"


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
    from . import sessions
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
    "程序性记忆技能管理（对标 Hermes skill_manage）：在总结出可复用的解题套路、错因排查清单或专属教学流程后，自主 create / patch / archive / restore / list 个人技能（受单技能 2400 字硬上限与 14/30 天老化治理约束，内置技能受保护不可覆写）。",
    {
        "action": {"type": "string", "enum": ["create", "patch", "archive", "restore", "list"], "description": "操作类型"},
        "skill_id": {"type": "string", "description": "技能英文 ID（2-40 位小写字母/数字/下划线/短横线）"},
        "name": {"type": "string", "description": "技能中文/可读名称"},
        "description": {"type": "string", "description": "一句话说明何时触发该技能"},
        "instructions": {"type": "string", "description": "create 时的技能执行步骤（<= 2400 字）"},
        "old_str": {"type": "string", "description": "patch 时要局部替换的原文本片段"},
        "new_str": {"type": "string", "description": "patch 时的替换后新文本"},
        "trigger": {"type": "string", "description": "可选：触发关键词正则，用 | 分隔"},
        "tools": {"type": "array", "items": {"type": "string"}, "description": "可选：关联常用工具名列表"},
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
    if act == "list":
        sks = res.get("skills") or []
        if not sks:
            return "当前没有技能。"
        lines = [f"技能列表（共 {len(sks)} 项）："]
        for s in sks:
            lines.append(
                f"- `{s['id']}` ({s['name']}) · 来源={s['origin']} · 状态={s['status']} · 使用={s['use_count']}次 · {s['chars']}/{protocol.SKILL_MAX_CHARS}字"
            )
        return "\n".join(lines)
    if act == "create":
        return f"已创建程序性技能 `{res['skill_id']}`（{res['chars']}/{res['limit']} 字），后续相关场景可通过 load_skill 按需调用。"
    if act == "patch":
        return f"已局部修补技能 `{res['skill_id']}`（{res['chars']}/{res['limit']} 字）。"
    if act == "archive":
        return f"已归档技能 `{res['skill_id']}`（停用且不再占目录预算，可随时 restore 恢复）。"
    if act == "restore":
        return f"已恢复并重新激活技能 `{res['skill_id']}`。"
    return json.dumps(res, ensure_ascii=False)


# =================================================================== 本地项目工作区工具（边做边教）
@tool(
    "list_project_files",
    "列出当前已关联本地项目中的目录与源码文件（自动过滤 .git / node_modules / __pycache__ / build 等噪声目录），用于先摸清项目结构再动手讲解或修改。",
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
    res = project_workspace.list_project_files(
        subdir=str(args.get("subdir") or ""),
        query=str(args.get("query") or ""),
        max_files=int(args.get("max_files") or 120),
        session_id=ctx.session_id,
    )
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
    "按行号范围读取当前已关联本地项目中的源码或配置文件（带行号），用于逐行阅读、定位 Bug 或边改边教。",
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
    info = project_workspace.read_project_file(
        str(args.get("path") or ""),
        start_line=int(args.get("start_line") or 1),
        end_line=int(args["end_line"]) if args.get("end_line") else None,
        with_line_numbers=True,
        session_id=ctx.session_id,
    )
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
