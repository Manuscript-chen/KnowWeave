"""题库与练习：题集 / 题目 CRUD、导入、AI 出题、经典题检索、判分、错题本、交错练习。

题型 qtype：
- choice 单选 / multi 多选 / judge 判断 / blank 填空 / numeric 数值 —— 规则判分（数值用 sympy 等价判断）
- short 简答 / proof 证明 —— LLM 判分（purpose=grade）

LLM 用途（均已注册离线模拟输出）：
gen_questions、recall_classic、extract_questions（task quiz）；grade、wrong_cause、wrong_analysis（task quiz）。
"""
from __future__ import annotations

import csv
import io
import json
import logging
import math
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

from .. import config, db
from ..errors import DomainValueError
from ..providers.mock import register_mock
from ..util import parse_json
from . import NotFound, fsrs

log = logging.getLogger("kw.learn")

QTYPES = ("choice", "multi", "judge", "blank", "numeric", "short", "proof", "programming")
RULE_TYPES = {"choice", "multi", "judge", "blank", "numeric"}
CAUSES = ("概念不清", "方法不会", "计算失误", "审题错误", "粗心")
GRADUATE_STREAK = 3
QUESTION_FIELDS = ("set_id", "stem", "qtype", "options", "answer", "explanation", "concepts", "difficulty",
                   "source", "source_url", "verified")
AI_RECALL_SOURCE = "AI 回忆（未联网核验）"


def _graph():
    """延迟导入知识网模块；不可用时返回 None。"""
    try:
        from ..graph import graph as G  # noqa: N812
        return G
    except ImportError:
        return None


def _gcall(name: str, *args: Any, default: Any = None, **kw: Any) -> Any:
    """安全调用知识网函数：模块缺失或函数异常时返回 default。"""
    G = _graph()
    fn = getattr(G, name, None) if G is not None else None
    if fn is None:
        return default
    try:
        return fn(*args, **kw)
    except Exception as e:  # noqa: BLE001
        log.warning("graph.%s 调用失败: %s", name, e)
        return default


# ================================================================ 题集 CRUD
def create_set(name: str, source: str = "custom", description: str = "") -> dict:
    name = (name or "").strip()
    if not name:
        raise DomainValueError("ERR_LEARN_SET_NAME_EMPTY")
    row = {"id": db.new_id(), "name": name[:120], "source": (source or "custom")[:40],
           "description": (description or "")[:2000], "created": db.now(), "meta": None}
    db.insert("question_sets", row)
    return get_set(row["id"]) or row


def get_set(set_id: str) -> dict | None:
    r = db.q1("SELECT s.*, (SELECT COUNT(*) FROM questions q WHERE q.set_id=s.id) AS count "
              "FROM question_sets s WHERE s.id=?", (set_id,))
    if r:
        r["meta"] = config.loads(r.get("meta"), {})
    return r


def list_sets() -> list[dict]:
    rows = db.q("SELECT s.*, (SELECT COUNT(*) FROM questions q WHERE q.set_id=s.id) AS count "
                "FROM question_sets s ORDER BY s.created DESC")
    for r in rows:
        r["meta"] = config.loads(r.get("meta"), {})
    return rows


def find_or_create_set(name: str, source: str, description: str = "") -> dict:
    """按名称与来源查找已有题集，不存在则创建并返回。"""
    r = db.q1("SELECT id FROM question_sets WHERE name=? AND source=?", (name, source))
    return get_set(r["id"]) if r else create_set(name, source, description)


_find_or_create_set = find_or_create_set


def _purge_questions(qids: list[str]) -> None:
    """删除题目及其作答、错题本条目与复习卡。"""
    for qid in qids:
        wb = db.q1("SELECT card_id FROM wrong_book WHERE question_id=?", (qid,))
        if wb and wb.get("card_id"):
            fsrs.delete_card(wb["card_id"])
        db.exec("DELETE FROM wrong_book WHERE question_id=?", (qid,))
        db.exec("DELETE FROM attempts WHERE question_id=?", (qid,))
        db.exec("DELETE FROM questions WHERE id=?", (qid,))


def delete_set(set_id: str) -> None:
    if not db.q1("SELECT id FROM question_sets WHERE id=?", (set_id,)):
        raise NotFound("ERR_LEARN_SET_NOT_FOUND", params={"set_id": set_id})
    qids = [r["id"] for r in db.q("SELECT id FROM questions WHERE set_id=?", (set_id,))]
    with db.tx():
        _purge_questions(qids)
        db.exec("DELETE FROM question_sets WHERE id=?", (set_id,))


# ================================================================ 题目 CRUD
_LETTERS = "ABCDEFGH"


def _decode_q(r: dict | None) -> dict | None:
    if r is None:
        return None
    r["options"] = config.loads(r.get("options"), []) or []
    r["concepts"] = config.loads(r.get("concepts"), []) or []
    return r


def _norm_list(v: Any, field: str) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        v = [x for x in re.split(r"[|;；,，、]", v)]
    if not isinstance(v, (list, tuple)):
        raise DomainValueError("ERR_LEARN_FIELD_NOT_LIST", params={"field": field})
    return [str(x).strip() for x in v if str(x).strip()]


def _clean_fields(fields: dict) -> dict:
    """校验并规范化题目字段（用于新增与更新），顺带清洗受损 LaTeX 控制字符。"""
    from ..util import repair_corrupted_latex_text

    out: dict[str, Any] = {}
    for k, v in fields.items():
        if k not in QUESTION_FIELDS:
            raise DomainValueError("ERR_LEARN_QUESTION_FIELD_UNKNOWN", params={"field": str(k)})
        if k == "stem":
            v = repair_corrupted_latex_text((v or "").strip())
            if not v:
                raise DomainValueError("ERR_LEARN_QUESTION_STEM_EMPTY")
            out[k] = v[:8000]
        elif k == "qtype":
            if v not in QTYPES:
                raise DomainValueError("ERR_LEARN_QUESTION_TYPE_INVALID", params={"allowed": ", ".join(QTYPES)})
            out[k] = v
        elif k in ("options", "concepts"):
            items = _norm_list(v, k)[:12 if k == "options" else 20]
            if k == "options":
                items = [repair_corrupted_latex_text(x) for x in items]
            out[k] = config.dumps(items)
        elif k == "difficulty":
            try:
                d = float(v)
            except (TypeError, ValueError):
                raise DomainValueError("ERR_LEARN_DIFFICULTY_INVALID") from None
            out[k] = max(0.0, min(1.0, d))
        elif k == "verified":
            out[k] = 1 if v else 0
        elif k == "set_id":
            if v is not None and not db.q1("SELECT id FROM question_sets WHERE id=?", (v,)):
                raise NotFound("ERR_LEARN_SET_NOT_FOUND", params={"set_id": str(v)})
            out[k] = v
        else:
            raw_s = "" if v is None else str(v)[:8000]
            if k in ("answer", "explanation"):
                raw_s = repair_corrupted_latex_text(raw_s)
            out[k] = raw_s
    return out


def add_question(set_id: str | None, stem: str, qtype: str = "short", options: list | None = None, answer: str = "",
                 explanation: str = "", concepts: list | None = None, difficulty: float = 0.5, source: str = "",
                 source_url: str = "", verified: int = 0) -> dict:
    """新增题目。选择题答案规范化为大写字母（如 "A"、"AC"）。"""
    if qtype in ("choice", "multi"):
        letters = _choice_letters(str(answer or ""), options or [])
        if letters:
            answer = letters
    fields = _clean_fields({"set_id": set_id, "stem": stem, "qtype": qtype, "options": options or [],
                            "answer": answer, "explanation": explanation, "concepts": concepts or [],
                            "difficulty": difficulty, "source": source, "source_url": source_url,
                            "verified": verified})
    row = {"id": db.new_id(), "created": db.now(), **fields}
    db.insert("questions", row)
    return get_question(row["id"])  # type: ignore[return-value]


def get_question(question_id: str) -> dict | None:
    return _decode_q(db.q1("SELECT * FROM questions WHERE id=?", (question_id,)))


def list_questions(set_id: str | None = None, concept: str | None = None) -> list[dict]:
    sql, params = "SELECT * FROM questions WHERE 1=1", []
    if set_id:
        sql += " AND set_id=?"
        params.append(set_id)
    if concept:
        sql += " AND concepts LIKE ?"
        params.append(f"%{concept}%")
    rows = [_decode_q(r) for r in db.q(sql + " ORDER BY created", params)]
    if concept:
        c = concept.strip().lower()
        rows = [r for r in rows if any(c == x.lower() or c in x.lower() for x in r["concepts"])]
    return rows  # type: ignore[return-value]


def update_question(question_id: str, fields: dict) -> dict:
    if not get_question(question_id):
        raise NotFound("ERR_LEARN_QUESTION_NOT_FOUND", params={"question_id": question_id})
    if not isinstance(fields, dict):
        raise DomainValueError("ERR_LEARN_FIELDS_NOT_OBJECT")
    fields = {k: v for k, v in fields.items() if k != "id"}
    db.update("questions", "id", question_id, _clean_fields(fields))
    return get_question(question_id)  # type: ignore[return-value]


def delete_question(question_id: str) -> None:
    if not get_question(question_id):
        raise NotFound("ERR_LEARN_QUESTION_NOT_FOUND", params={"question_id": question_id})
    with db.tx():
        _purge_questions([question_id])


# ================================================================ 导入
_OPT_RE = re.compile(r"^\s*(?:[-*]\s*)?[(（]?([A-Ha-h])[)）]?\s*[.．、:：)）]\s*(.+)$")
_ANS_RE = re.compile(r"^\s*(?:\*\*)?(?:答案|参考答案|正确答案|Answer|answer)(?:\*\*)?\s*[:：]\s*(.*)$")
_EXP_RE = re.compile(r"^\s*(?:\*\*)?(?:解析|解答|分析|Explanation|explanation)(?:\*\*)?\s*[:：]\s*(.*)$")
_CON_RE = re.compile(r"^\s*(?:知识点|概念|考点)\s*[:：]\s*(.*)$")
_DIF_RE = re.compile(r"^\s*难度\s*[:：]\s*([\d.]+)")
_NUM_RE = re.compile(r"^\s*(?:第\s*)?(\d{1,3})\s*(?:[.．、)）]|题)\s*(.*)$")
_TITLE_ONLY = re.compile(r"^(?:第?\s*\d+\s*题?|题目\s*\d*|Q\s*\d+|例\s*\d+|习题\s*\d*)[.．、:：]?$", re.I)


def _infer_qtype(stem: str, options: list[str], answer: str) -> str:
    if options:
        letters = re.sub(r"[^A-H]", "", answer.upper())
        return "multi" if len(set(letters)) >= 2 else "choice"
    a = answer.strip()
    if a in ("对", "错", "正确", "错误", "√", "×", "T", "F", "true", "false", "True", "False"):
        return "judge"
    if a and _to_sympy(a) is not None and not re.search(r"[A-Za-z]{2,}|[\u4e00-\u9fff]", a):
        return "numeric"
    if re.search(r"_{2,}|（\s*）|\(\s*\)", stem):
        return "blank"
    if re.search(r"证明|求证", stem):
        return "proof"
    return "short"


def _parse_md_block(lines: list[str]) -> dict | None:
    stem_lines, options, ans_lines, exp_lines, concepts = [], [], [], [], []
    difficulty = 0.5
    mode = "stem"
    for ln in lines:
        m_ans, m_exp = _ANS_RE.match(ln), _EXP_RE.match(ln)
        m_con, m_dif = _CON_RE.match(ln), _DIF_RE.match(ln)
        if m_ans:
            mode = "ans"
            if m_ans.group(1).strip():
                ans_lines.append(m_ans.group(1).strip())
        elif m_exp:
            mode = "exp"
            if m_exp.group(1).strip():
                exp_lines.append(m_exp.group(1).strip())
        elif m_con:
            concepts = _norm_list(m_con.group(1), "concepts")
        elif m_dif:
            try:
                difficulty = max(0.0, min(1.0, float(m_dif.group(1))))
            except ValueError:
                pass
        elif mode in ("stem", "opt") and _OPT_RE.match(ln):
            mode = "opt"
            options.append(_OPT_RE.match(ln).group(2).strip())  # type: ignore[union-attr]
        elif mode == "ans":
            ans_lines.append(ln)
        elif mode == "exp":
            exp_lines.append(ln)
        elif mode == "stem":
            stem_lines.append(ln)
        elif mode == "opt" and options and ln.strip():
            options[-1] += " " + ln.strip()
    stem = "\n".join(stem_lines).strip()
    if not stem:
        return None
    answer = "\n".join(ans_lines).strip()
    return {"stem": stem, "options": options, "answer": answer, "explanation": "\n".join(exp_lines).strip(),
            "concepts": concepts, "difficulty": difficulty, "qtype": _infer_qtype(stem, options, answer)}


def _split_markdown(text: str) -> list[list[str]]:
    """以 `## ` 标题分题；没有二级标题时按顺序递增的数字编号（1. 2、 3)）分题。"""
    lines = text.replace("\r\n", "\n").split("\n")
    blocks: list[list[str]] = []
    if any(ln.startswith("## ") for ln in lines):
        cur: list[str] | None = None
        for ln in lines:
            if ln.startswith("## "):
                cur = []
                blocks.append(cur)
                head = ln[3:].strip()
                m = _NUM_RE.match(head)
                if m and m.group(2).strip():
                    head = m.group(2).strip()
                if head and not _TITLE_ONLY.match(head):
                    cur.append(head)
            elif cur is not None:
                cur.append(ln)
        return blocks
    expect = 1
    cur = None
    for ln in lines:
        m = _NUM_RE.match(ln)
        if m and int(m.group(1)) == expect and not _ANS_RE.match(ln):
            cur = [m.group(2)] if m.group(2).strip() else []
            blocks.append(cur)
            expect += 1
        elif cur is not None:
            cur.append(ln)
    return blocks


def _rows_from_json(text: str) -> list[dict]:
    try:
        data = json.loads(text)
    except ValueError as e:
        raise DomainValueError("ERR_LEARN_JSON_PARSE_FAILED", params={"reason": str(e)}) from None
    if isinstance(data, dict):
        data = data.get("questions", [])
    if not isinstance(data, list):
        raise DomainValueError("ERR_LEARN_JSON_FORMAT_INVALID")
    return [d for d in data if isinstance(d, dict)]


def _rows_from_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames or "stem" not in [f.strip() for f in reader.fieldnames]:
        raise DomainValueError("ERR_LEARN_CSV_STEM_MISSING")
    return [{(k or "").strip(): v for k, v in row.items()} for row in reader]


def _normalize_stem_key(stem: str) -> str:
    return re.sub(r"\s+", " ", str(stem or "").strip()).lower()


def import_questions_detailed(
    set_id: str,
    text: str,
    fmt: str = "markdown",
    *,
    dedupe: bool = True,
    default_source: str = "导入",
    source_url_override: str = "",
) -> dict[str, Any]:
    """批量导入题目（支持去重与详细统计），返回 {imported, skipped, failed, errors, question_ids}。"""
    if not db.q1("SELECT id FROM question_sets WHERE id=?", (set_id,)):
        raise NotFound("ERR_LEARN_SET_NOT_FOUND", params={"set_id": set_id})
    if fmt not in ("markdown", "json", "csv"):
        raise DomainValueError("ERR_LEARN_IMPORT_FMT_INVALID")
    text = text or ""
    if len(text) > 8_000_000:
        raise DomainValueError("ERR_LEARN_IMPORT_TOO_LARGE", params={"max_mb": 8})

    errors: list[str] = []
    if fmt == "markdown":
        items = [b for b in (_parse_md_block(blk) for blk in _split_markdown(text)) if b]
    else:
        rows = _rows_from_json(text) if fmt == "json" else _rows_from_csv(text)
        items = []
        for idx, r in enumerate(rows, 1):
            if not isinstance(r, dict):
                errors.append(f"第 {idx} 条不是合法对象")
                continue
            stem = str(r.get("stem") or r.get("question") or "").strip()
            if not stem:
                errors.append(f"第 {idx} 条缺少题干")
                continue
            raw_opts = r.get("options")
            if isinstance(raw_opts, list):
                options = [str(x).strip() for x in raw_opts if str(x).strip()]
            else:   # CSV / 字符串：选项以 | 分隔
                options = [x.strip() for x in str(raw_opts or "").split("|") if x.strip()]
            answer = str(r.get("answer") or "")
            qtype = r.get("qtype") or r.get("type") or _infer_qtype(stem, options, answer)
            try:
                diff = float(r.get("difficulty") if r.get("difficulty") is not None else 0.5)
            except (TypeError, ValueError):
                diff = 0.5
            items.append({
                "stem": stem,
                "options": options,
                "answer": answer,
                "explanation": str(r.get("explanation") or ""),
                "concepts": r.get("concepts"),
                "difficulty": diff,
                "qtype": qtype if qtype in QTYPES else "short",
                "source": str(r.get("source") or default_source),
                "source_url": str(r.get("source_url") or source_url_override),
            })

    existing_keys = {_normalize_stem_key(q["stem"]) for q in list_questions(set_id=set_id)} if dedupe else set()
    imported_ids: list[str] = []
    skipped = 0
    failed = len(errors)
    for idx, it in enumerate(items, 1):
        key = _normalize_stem_key(it["stem"])
        if dedupe and key in existing_keys:
            skipped += 1
            continue
        try:
            q = add_question(
                set_id,
                it["stem"],
                it["qtype"],
                it["options"],
                it["answer"],
                it.get("explanation", ""),
                _norm_list(it.get("concepts"), "concepts"),
                it.get("difficulty", 0.5),
                it.get("source") or default_source,
                it.get("source_url") or source_url_override,
            )
            imported_ids.append(q["id"])
            if dedupe:
                existing_keys.add(key)
        except Exception as e:  # noqa: BLE001
            failed += 1
            if len(errors) < 12:
                errors.append(f"#{idx}: {e}")
    return {
        "imported": len(imported_ids),
        "skipped": skipped,
        "failed": failed,
        "errors": errors,
        "question_ids": imported_ids,
    }


def import_questions(set_id: str, text: str, fmt: str = "markdown") -> int:
    """批量导入题目，返回导入数量。fmt ∈ markdown | json | csv。"""
    res = import_questions_detailed(set_id, text, fmt, dedupe=False)
    return int(res["imported"])


# ================================================================ 数学等价判断（sympy，安全白名单）
_ALLOWED_IDENTS = {"sqrt", "sin", "cos", "tan", "cot", "asin", "acos", "atan", "log", "ln", "exp", "pi",
                   "abs", "oo", "sinh", "cosh", "tanh"}


def _latex_to_plain(t: str) -> str:
    t = t.replace("$", "")
    t = re.sub(r"\\left|\\right|\\displaystyle|\\,|\\;|\\!", "", t)
    for _ in range(5):
        t2 = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))", t)
        t2 = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", t2)
        if t2 == t:
            break
        t = t2
    t = t.replace("\\pi", "pi").replace("\\cdot", "*").replace("\\times", "*").replace("\\div", "/")
    t = re.sub(r"\\(sin|cos|tan|cot|ln|log|exp)", r"\1", t)
    return t.replace("{", "(").replace("}", ")")


def _to_sympy(s: str | None):
    """把答案字符串安全地解析为 sympy 表达式；不安全或无法解析时返回 None。

    安全措施：长度上限、字符白名单、多字母标识符白名单、禁止嵌套乘方 / 超大指数（防止计算爆炸）。
    """
    if s is None:
        return None
    t = unicodedata.normalize("NFKC", str(s)).strip()
    if not t or len(t) > 160:
        return None
    t = _latex_to_plain(t)
    t = t.replace("×", "*").replace("·", "*").replace("÷", "/").replace("π", "pi").replace("−", "-")
    t = re.sub(r"√\s*(\d+(?:\.\d+)?|[a-zA-Z]|\([^()]*\))", r"sqrt(\1)", t)
    if "=" in t:
        t = t.split("=")[-1]
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)              # 千分位
    t = re.sub(r"[\u4e00-\u9fff]+$", "", t).strip()            # 去掉末尾中文单位
    m = re.fullmatch(r"([-+]?\d+(?:\.\d+)?)\s*%", t)
    if m:
        t = f"({m.group(1)})/100"
    m = re.fullmatch(r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*(?:[a-zA-Z]{1,4}|°)", t)
    if m and t[len(m.group(1)):].strip() not in _ALLOWED_IDENTS:
        t = m.group(1)                                          # 去掉末尾英文单位（12 cm → 12）
    if not t or not re.fullmatch(r"[0-9a-zA-Z\s+\-*/^().]*", t):
        return None
    for ident in re.findall(r"[A-Za-z]+", t):
        if len(ident) > 1 and ident not in _ALLOWED_IDENTS and not re.fullmatch(r"[eE]", ident):
            # 允许 2e5 这类科学计数法中的 e，其余多字母标识符一律拒绝
            return None
    # 支持常见无括号初等函数写法（如 "sin 0", "cos pi"）
    t = re.sub(
        r"\b(sin|cos|tan|cot|sec|csc|sinh|cosh|tanh|ln|log|exp|sqrt|abs)\s+([0-9]+(?:\.[0-9]+)?|pi|e|[a-zA-Z])\b",
        r"\1(\2)",
        t,
    )
    try:
        import sympy
        from ..harness.tools import safe_sympy_expr

        expr = safe_sympy_expr(t, local_dict={"e": sympy.E, "pi": sympy.pi})
        for node in sympy.preorder_traversal(expr):
            if isinstance(node, sympy.Pow):
                ex = node.exp
                if any(isinstance(x, sympy.Pow) for x in sympy.preorder_traversal(ex)):
                    return None
                if ex.is_number and abs(float(sympy.N(ex))) > 200:
                    return None
        return expr
    except Exception:  # noqa: BLE001 - 任何解析失败都视为无法解析
        return None


def _decimals(s: str) -> int | None:
    m = re.search(r"\d\.(\d+)\s*$", unicodedata.normalize("NFKC", str(s)).strip())
    return len(m.group(1)) if m else None


def answers_equivalent(given: str, expected: str) -> bool:
    """数学等价判断：符号化简为 0，或数值在容差内相等（容差取决于小数位数）。"""
    a, b = _to_sympy(given), _to_sympy(expected)
    if a is None or b is None:
        return False
    try:
        import sympy
        from ..harness.tools import sympy_expand_cost_safe

        diff = a - b
        if diff == 0:
            return True
        if sympy_expand_cost_safe(diff):
            if sympy.expand(diff) == 0 or sympy.simplify(diff) == 0:
                return True
        if not diff.free_symbols and (a.free_symbols or b.free_symbols):
            # Free symbols canceled syntactically to a non-zero constant (e.g. P vs P + 1)
            fdiff = complex(sympy.N(diff))
            return abs(fdiff) <= 1e-9
        if not a.free_symbols and not b.free_symbols:
            fa, fb = complex(sympy.N(a)), complex(sympy.N(b))
            k = _decimals(expected)
            if k is None:
                kg = _decimals(given)
                k = kg if kg is not None and kg >= 2 else None
            tol = 0.5 * 10 ** (-k) + 1e-12 if k is not None else 1e-9
            return abs(fa - fb) <= max(tol, 1e-9 * abs(fb))
        # 含变量：在几个点上数值比较
        syms = sorted(a.free_symbols | b.free_symbols, key=str)
        for pt in (0.37, 1.13, 2.71):
            sub = {s: pt + i * 0.11 for i, s in enumerate(syms)}
            va, vb = complex(sympy.N(a.subs(sub))), complex(sympy.N(b.subs(sub)))
            if not (math.isfinite(va.real) and math.isfinite(vb.real)) or abs(va - vb) > 1e-7 * max(1, abs(vb)):
                return False
        return True
    except Exception:  # noqa: BLE001
        return False


# ================================================================ 规则判分
def _norm_text(s: str) -> str:
    t = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(r"[\s。．.,，;；:：!！?？'\"“”‘’`]+", "", t)


def _choice_letters(ans: str, options: list[str]) -> str:
    """把选择题作答规范化为排序后的大写字母串；无法识别时返回空串。"""
    a = unicodedata.normalize("NFKC", ans or "").strip()
    stripped = re.sub(r"(答案|选项|选|是|为|和|与|及|[\s,，、;；:：/|.。()（）])", "", a)
    if stripped and re.fullmatch(r"[A-Ha-h]+", stripped):
        return "".join(sorted(set(stripped.upper())))
    # 支持「A，因为…」或「选B: 思路…」格式
    m_lead = re.match(r"^(?:选|答案[:：]?)?\s*([A-Ha-h])(?:[\s,，、.。:：)\-]|$)", a)
    if m_lead:
        return m_lead.group(1).upper()
    # 作答是选项原文
    na = _norm_text(a)
    for i, opt in enumerate(options or []):
        if na and na == _norm_text(opt) and i < len(_LETTERS):
            return _LETTERS[i]
    return ""


_TRUE = {"对", "正确", "√", "✓", "t", "true", "yes", "是", "y"}
_FALSE = {"错", "错误", "×", "✗", "f", "false", "no", "否", "n", "x"}


def _judge_val(s: str) -> bool | None:
    t = _norm_text(s)
    if t in _TRUE:
        return True
    if t in _FALSE:
        return False
    return None


def _rule_grade(q: dict, answer: str) -> tuple[bool, float, str]:
    """规则判分：返回 (是否正确, 得分0-1, 反馈)。"""
    qtype, expected = q["qtype"], str(q.get("answer") or "")
    if qtype in ("choice", "multi"):
        exp = _choice_letters(expected, q["options"])
        got = _choice_letters(answer, q["options"])
        if not got:
            return False, 0.0, "未识别到选项字母"
        if got == exp:
            return True, 1.0, "回答正确"
        if qtype == "multi" and set(got) < set(exp):
            return False, round(len(got) / max(1, len(exp)) * 0.5, 2), f"少选了，正确答案为 {exp}"
        return False, 0.0, f"正确答案为 {exp}"
    if qtype == "judge":
        e, g = _judge_val(expected), _judge_val(answer)
        if g is None:
            return False, 0.0, "请回答 对/错"
        return (True, 1.0, "回答正确") if g == e else (False, 0.0, f"正确答案为 {'对' if e else '错'}")
    if qtype == "numeric":
        if _norm_text(answer) and (_norm_text(answer) == _norm_text(expected) or answers_equivalent(answer, expected)):
            return True, 1.0, "回答正确（数值等价）"
        return False, 0.0, f"正确答案为 {expected}"
    # blank：可多空（用 ; ； 分隔），单空多等价答案支持「 或 」「 / 」分隔
    exp_parts = [p.strip() for p in re.split(r"[;；]", expected) if p.strip()] or [expected]
    got_sep = r"[;；,，|]" if len(exp_parts) > 1 else r"[;；]"
    got_parts = [p.strip() for p in re.split(got_sep, answer or "") if p.strip()] or [answer or ""]
    hit = 0
    for i, ep in enumerate(exp_parts):
        gp = got_parts[i] if i < len(got_parts) else ""
        alts = [x.strip() for x in re.split(r"\s+或\s+|\s+/\s+", ep) if x.strip()] or [ep]
        if gp and any(_norm_text(gp) == _norm_text(x) or answers_equivalent(gp, x) for x in alts):
            hit += 1
    score = round(hit / len(exp_parts), 2)
    return (score >= 1.0), score, ("回答正确" if score >= 1.0 else f"正确答案为 {expected}")


# ================================================================ LLM 提示词
_QUIZ_STYLE_GUARD = (
    "表达要求：题干和解析像老师课堂口述一样清楚自然，数学公式用 LaTeX $...$；"
    "严禁出现审计/合规审计/安全审计/代码审计/门禁驳回/红队/渗透测试/风险项 R1、R2 等工单或恐吓包装（除非概念本身是审计或网安课），"
    "也不要堆砌赋能、抓手、闭环对齐、颗粒度、心智负担等空话，不要用成串 *** 或 ···。"
)

GRADE_PROMPT = f"""你是耐心且严谨的阅卷老师。请根据参考答案评判学生的作答，只输出 JSON：
{{{{"score": 0到1的小数, "correct": true或false, "feedback": "一两句平实反馈，直接指出对在哪里、缺或错在哪一步"}}}}
评分标准：要点齐全且无原则性错误判为 correct（score≥0.6）；表述不同但意思等价应给分。
{_QUIZ_STYLE_GUARD}

题型：{{qtype}}
题目：{{stem}}
参考答案：{{answer}}
学生答案：{{given}}"""

WRONG_CAUSE_PROMPT = f"""学生答错了一道题。请结合学习者背景，严格依据下方给出的选项原文、参考答案与学生思路，从以下错因中选择最主要的一个：概念不清 / 方法不会 / 计算失误 / 审题错误 / 粗心。
硬性约束：必须对照真实选项原文解释为什么学生所选选项不对以及思路卡在哪一步；严禁凭空猜测其他选项含义，严禁质疑或推翻已给定的标准答案。涉及二进制补码、最高位/低位或数值换算时，务必逐位核对 0/1 与正负号后再下结论，严禁把 1000 0000 等误称全 1。
只输出 JSON：{{{{"cause": "错因", "reason": "一两句话精准点出学生为什么会选/算出这个错误答案、究竟卡在哪一步，不要用工单编号或审计腔"}}}}

题型：{{qtype}}
题目：{{stem}}
{{options_block}}参考答案：{{expected_detail}}
学生答案：{{given_detail}}
{{student_reasoning}}"""

WRONG_ANALYSIS_PROMPT = f"""请像老师面对面讲错题一样分析下面这道错题，只输出 JSON：
{{{{"cause": "概念不清|方法不会|计算失误|审题错误|粗心", "analysis": "直接说清错在哪一步、为什么会这样想", "approach": "下次遇到这类题怎么一步步下手",
  "variant": {{{{"stem": "一道同考点、老师口述风格的变式题", "answer": "变式题答案", "explanation": "简明解析"}}}}}}}}
{_QUIZ_STYLE_GUARD}
硬性约束：必须严格对照下方给出的选项原文、参考答案与学生错选来剖析；严禁凭空猜测选项内容或把正确选项与错选说反。涉及二进制补码、最高位/低位或数值换算时，务必逐位核对 0/1 与正负号后再下结论，严禁把 1000 0000 等误称全 1。
坏例子：排查风险项 R1/R2，完成安全审计与门禁闭环。
好例子：你把带负权边的图也直接套了 Dijkstra，忽略了“已确定最短距离的点不会再变短”这个前提；下次先看边权有没有负数。

题目：{{stem}}
{{options_block}}参考答案：{{expected_detail}}
解析：{{explanation}}
学生答案：{{given_detail}}
错因：{{cause}}"""

GEN_PROMPT = f"""请围绕概念出练习题，只输出 JSON：{{{{"questions": [题目, ...]}}}}
每道题：{{{{"stem": "题干", "qtype": "choice|numeric|short|blank|judge", "options": ["选项", ...]（仅选择题）,
 "answer": "答案（选择题用字母）", "explanation": "解析", "difficulty": 0-1,
 "check": "仅数值题：可被 sympy 计算出答案的算式，如 3*4+2"}}}}
要求：题型多样；难度贴近目标难度；数值题必须给出 check 以便程序核验；选择题的每个错误干扰项必须对应真实的经典误区或易混点，不用凑数的弱智选项。
{_QUIZ_STYLE_GUARD}
坏例子：某网关遭遇红队渗透触发门禁驳回，请核查风险项 R1。
好例子：在非负权有向图中，为什么 Dijkstra 每次从优先队列弹出的最小距离顶点可以直接确定最短路？若出现一条负权边，哪一步假设会失效？

概念：{{concept}}
数量：{{n}}
难度：{{difficulty}}"""

RECALL_PROMPT = f"""请回忆与该概念相关的经典题（教材例题、考试真题、名校习题），只输出 JSON：{{{{"questions": [题目, ...]}}}}
每道题：{{{{"stem": "题干", "qtype": "choice|numeric|short|blank|judge|proof", "options": [...], "answer": "答案",
 "explanation": "解析", "difficulty": 0-1, "origin": "出处（若记得）", "check": "数值题可选：sympy 算式"}}}}
如果不确定出处请如实写"不确定"，不要编造。{_QUIZ_STYLE_GUARD}

概念：{{concept}}
数量：{{n}}"""

EXTRACT_PROMPT = """以下是网络搜索结果。请从中抽取与概念相关的题目（只抽取结果里真实出现的题目，不要编造），只输出 JSON：
{{"questions": [{{"stem": "题干", "qtype": "...", "options": [...], "answer": "答案（结果中没有则留空）",
 "explanation": "解析", "difficulty": 0-1, "source_url": "来源链接", "origin": "来源标题"}}]}}

概念：{concept}
数量：{n}
搜索结果：
{results}"""


# ================================================================ 离线模拟输出
def _field(text: str, name: str) -> str:
    """从提示词中取出字段内容（支持清晰「名称：」及兼容旧「【名称】」）。"""
    m = re.search(rf"(?m)^(?:{name}：|【{name}】)(.*?)(?=\n(?:[\u4e00-\u9fff]{{2,6}}：|【)|\Z)", text, re.S)
    return m.group(1).strip() if m else ""


def _user_text(req) -> str:
    return "\n".join(m.content or "" for m in req.messages if m.role == "user")


def _bigrams(s: str) -> set[str]:
    t = _norm_text(s)
    return {t[i:i + 2] for i in range(len(t) - 1)} or ({t} if t else set())


def _overlap(ref: str, given: str) -> float:
    a, b = _bigrams(ref), _bigrams(given)
    return len(a & b) / len(a) if a else 0.0


def _mock_grade(req) -> str:
    t = _user_text(req)
    ref, given = _field(t, "参考答案"), _field(t, "学生答案")
    score = round(min(1.0, _overlap(ref, given) * 1.15), 2) if given else 0.0
    ok = score >= 0.6
    fb = "要点基本齐全，表述清楚。" if ok else f"与参考答案要点重合度较低（{int(score * 100)}%），请补充关键要点。"
    return json.dumps({"score": score, "correct": ok, "feedback": fb}, ensure_ascii=False)


def _mock_wrong_cause(req) -> str:
    t = _user_text(req)
    qtype, ref, given = _field(t, "题型"), _field(t, "参考答案"), _field(t, "学生答案")
    cause, reason = "概念不清", "作答与核心概念不符"
    a, b = _to_sympy(given), _to_sympy(ref)
    if not given.strip():
        cause, reason = "方法不会", "没有给出作答"
    elif a is not None and b is not None and a.is_number and b.is_number:
        try:
            fa, fb = float(a), float(b)
            if fb != 0 and abs(fa + fb) < 1e-9:
                cause, reason = "粗心", "符号写反"
            elif fb != 0 and abs(fa - fb) / abs(fb) <= 0.2:
                cause, reason = "计算失误", "结果接近正确值，疑似计算过程出错"
            else:
                cause, reason = "方法不会", "数值偏差较大，解题方法可能有误"
        except (TypeError, ValueError):
            pass
    elif qtype in ("short", "proof"):
        cause, reason = ("方法不会", "思路不完整") if _overlap(ref, given) > 0.2 else ("概念不清", "要点缺失")
    elif qtype in ("choice", "multi", "judge") and len(given.strip()) > 3:
        cause, reason = "审题错误", "作答格式与题目要求不符"
    return json.dumps({"cause": cause, "reason": reason}, ensure_ascii=False)


def _mock_wrong_analysis(req) -> str:
    t = _user_text(req)
    stem, ref, cause = _field(t, "题目"), _field(t, "参考答案"), _field(t, "错因") or "概念不清"
    m = re.search(r"\d+", stem)
    if m:
        variant = stem[:m.start()] + str(int(m.group()) + 1) + stem[m.end():]
    else:
        variant = f"（变式）换一个情境：{stem[:80]}"
    return json.dumps({
        "cause": cause if cause in CAUSES else "概念不清",
        "analysis": f"本题考查「{stem[:30]}」相关要点，作答与参考答案「{ref[:30]}」不一致。",
        "approach": "1. 重读题干，圈出已知与所求；2. 回忆对应定义/公式；3. 分步计算并检验。",
        "variant": {"stem": variant, "answer": "（请按相同思路求解）", "explanation": "与原题考点相同，仅改变条件。"},
    }, ensure_ascii=False)


def _mock_questions(concept: str, n: int, difficulty: float, classic: bool = False) -> list[dict]:
    seed = sum(ord(c) for c in concept) or 7
    out = []
    for i in range(n):
        kind = i % 3
        if kind == 0:
            out.append({"stem": f"{'经典 · ' if classic else ''}关于「{concept}」，下列说法正确的是？", "qtype": "choice",
                        "options": [f"{concept}需要结合定义与例子理解", f"{concept}与其他知识完全无关",
                                    f"{concept}只能死记硬背", f"{concept}没有任何应用场景"],
                        "answer": "A", "explanation": f"理解{concept}应从定义出发并结合例子。",
                        "difficulty": difficulty})
        elif kind == 1:
            a, b = seed % 9 + 2 + i, seed % 7 + 3
            out.append({"stem": f"（{concept} 练习）计算 {a} × {b} + {i + 1} 的值。", "qtype": "numeric",
                        "answer": str(a * b + i + 1), "check": f"{a}*{b}+{i + 1}",
                        "explanation": f"{a}×{b}={a * b}，再加 {i + 1}。", "difficulty": difficulty})
        else:
            out.append({"stem": f"用自己的话解释「{concept}」，并举一个具体例子。", "qtype": "short",
                        "answer": f"{concept}的定义要点，以及一个具体例子说明。",
                        "explanation": "先说定义，再举例。", "difficulty": difficulty})
        if classic:
            out[-1]["origin"] = "不确定"
    return out


def _mock_gen(req) -> str:
    t = _user_text(req)
    concept = _field(t, "概念") or "该概念"
    try:
        n = max(1, min(20, int(_field(t, "数量") or 5)))
    except ValueError:
        n = 5
    try:
        d = float(_field(t, "难度") or 0.5)
    except ValueError:
        d = 0.5
    return json.dumps({"questions": _mock_questions(concept, n, d)}, ensure_ascii=False)


def _mock_recall(req) -> str:
    t = _user_text(req)
    concept = _field(t, "概念") or "该概念"
    try:
        n = max(1, min(20, int(_field(t, "数量") or 8)))
    except ValueError:
        n = 8
    return json.dumps({"questions": _mock_questions(concept, n, 0.6, classic=True)}, ensure_ascii=False)


def _mock_extract(req) -> str:
    t = _user_text(req)
    concept = _field(t, "概念") or "该概念"
    results = parse_json(_field(t, "搜索结果"), []) or []
    qs = []
    for r in results[:8]:
        if not isinstance(r, dict):
            continue
        snippet = (r.get("content") or r.get("title") or "")[:80]
        qs.append({"stem": f"（来自「{r.get('title', '网页')}」）{snippet}——请结合{concept}作答。", "qtype": "short",
                   "answer": "", "explanation": "", "difficulty": 0.6,
                   "source_url": r.get("url", ""), "origin": r.get("title", "")})
    return json.dumps({"questions": qs}, ensure_ascii=False)


register_mock("grade", _mock_grade)
register_mock("wrong_cause", _mock_wrong_cause)
register_mock("wrong_analysis", _mock_wrong_analysis)
register_mock("gen_questions", _mock_gen)
register_mock("recall_classic", _mock_recall)
register_mock("extract_questions", _mock_extract)


# ================================================================ AI 出题 / 经典题
def _llm(task: str = "quiz"):
    from ..providers.registry import llm_for
    return llm_for(task)


def _verify_numeric(answer: str, check: str | None) -> int:
    """数值题核验：check 算式（sympy 计算）与答案等价则 verified=1。"""
    if not check or not answer:
        return 0
    return 1 if answers_equivalent(answer, check) else 0


def _clean_study_copy(text: str, topic_hint: str = "") -> str:
    from ..harness.expression import sanitize_learner_text
    cleaned, _ = sanitize_learner_text(str(text or ""), user_text=topic_hint)
    return cleaned


def _normalize_llm_question_item(
    item: Any,
    *,
    concept: str,
    default_source: str,
    default_difficulty: float,
    force_unverified: bool = False,
) -> dict[str, Any] | None:
    if not isinstance(item, dict) or not str(item.get("stem") or "").strip():
        return None
    qtype = item.get("qtype") if item.get("qtype") in QTYPES else "short"
    options = item.get("options") if isinstance(item.get("options"), list) else []
    if qtype in ("choice", "multi") and len(options) < 2:
        qtype = "short"
        options = []
    stem_clean = _clean_study_copy(str(item["stem"]), concept)
    opts_clean = [_clean_study_copy(str(o), concept) for o in options] if qtype in ("choice", "multi") else []
    exp_clean = _clean_study_copy(str(item.get("explanation") or ""), concept)
    answer = str(item.get("answer") or "")
    if qtype in ("choice", "multi") and answer:
        letters = _choice_letters(answer, opts_clean)
        if letters:
            answer = letters
    verified = 0 if force_unverified else (_verify_numeric(answer, item.get("check")) if qtype == "numeric" else 0)
    try:
        diff = max(0.0, min(1.0, float(item.get("difficulty", default_difficulty))))
    except (TypeError, ValueError):
        diff = default_difficulty
    origin = str(item.get("origin") or "").strip()
    source = default_source if not origin or origin == "不确定" else f"{default_source} · {origin}"[:200]
    url = str(item.get("source_url") or "")
    if url and not re.match(r"^https?://", url):
        url = ""
    return {
        "stem": stem_clean,
        "qtype": qtype,
        "options": opts_clean,
        "answer": answer,
        "explanation": exp_clean,
        "concepts": [concept],
        "difficulty": diff,
        "source": source,
        "source_url": url,
        "verified": verified,
    }


def _save_llm_questions(raw: list, set_id: str, concept: str, default_source: str,
                        default_difficulty: float, n: int) -> list[dict]:
    saved: list[dict] = []
    for item in raw:
        if len(saved) >= n:
            break
        norm = _normalize_llm_question_item(
            item, concept=concept, default_source=default_source, default_difficulty=default_difficulty
        )
        if not norm:
            continue
        try:
            q = add_question(
                set_id, norm["stem"], norm["qtype"], norm["options"],
                norm["answer"], norm["explanation"], norm["concepts"],
                norm["difficulty"], norm["source"], norm["source_url"], norm["verified"],
            )
        except ValueError as e:
            log.warning("跳过非法题目: %s", e)
            continue
        saved.append(q)
    return saved


def _stage_llm_questions(
    raw: list,
    *,
    concept: str,
    default_source: str,
    default_difficulty: float,
    n: int,
    source_type: str,
    target_set_id: str | None = None,
    target_set_name: str = "",
    target_set_source: str = "ai_draft",
    force_unverified: bool = False,
) -> list[dict]:
    from . import drafts as draft_store

    staged: list[dict] = []
    for item in raw:
        if len(staged) >= n:
            break
        norm = _normalize_llm_question_item(
            item,
            concept=concept,
            default_source=default_source,
            default_difficulty=default_difficulty,
            force_unverified=force_unverified,
        )
        if not norm:
            continue
        payload = {
            **norm,
            "set_id": target_set_id,
            "target_set_name": target_set_name or f"{concept} · AI 生成",
            "target_set_source": target_set_source,
        }
        dr = draft_store.create_draft(
            kind="question",
            title=norm["stem"][:80],
            payload=payload,
            source_type=source_type,
            source_ref=norm["source_url"] or concept,
        )
        staged.append({**dr, "draft_id": dr["id"], "staged": True, **norm})
    return staged


async def generate_questions(concept: str, n: int = 5, difficulty: float = 0.5,
                             set_id: str | None = None, *, stage_to_drafts: bool = True) -> list[dict]:
    """围绕概念 AI 出题（purpose=gen_questions，task quiz）；默认暂存草稿箱等待学习者确认入库。"""
    concept = (concept or "").strip()
    if not concept:
        raise DomainValueError("ERR_LEARN_CONCEPT_EMPTY")
    n = int(n)
    if not 1 <= n <= 20:
        raise DomainValueError("ERR_LEARN_COUNT_RANGE", params={"min": 1, "max": 20})
    difficulty = max(0.0, min(1.0, float(difficulty)))
    if set_id:
        if not db.q1("SELECT id FROM question_sets WHERE id=?", (set_id,)):
            raise NotFound("ERR_LEARN_SET_NOT_FOUND", params={"set_id": set_id})
    elif not stage_to_drafts:
        set_id = _find_or_create_set(f"{concept} · AI 生成", "ai", f"围绕 {concept} 自动生成的练习")["id"]
    from ..harness import assembler
    c_obj = _gcall("get_concept", concept) or _gcall("find_concept", concept)
    c_subj = str((c_obj or {}).get("subject") or concept or "").strip()
    assembled = assembler.build_scenario_prompt(
        "exercise_gen",
        task_payload=GEN_PROMPT.format(concept=concept, n=n, difficulty=round(difficulty, 2)),
        include_learner=True,
        subject=c_subj,
    )
    data = await _llm().json(
        assembled.user_prompt,
        system=assembled.system_static,
        system_dynamic=assembled.system_dynamic,
        purpose="gen_questions",
        default={"questions": []},
    )
    raw = data.get("questions", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    if stage_to_drafts:
        return _stage_llm_questions(
            raw,
            concept=concept,
            default_source="AI 生成",
            default_difficulty=difficulty,
            n=n,
            source_type="ai_generate",
            target_set_id=set_id,
            target_set_name=f"{concept} · AI 生成",
            target_set_source="ai",
        )
    return _save_llm_questions(raw, set_id, concept, "AI 生成", difficulty, n)


async def search_classic(concept: str, n: int = 8, *, stage_to_drafts: bool = True) -> dict:
    """检索经典题：使用统一免费多源/SearXNG/Tavily 联网引擎搜索并提纯前 3 篇正文抽题；未开启或无结果时退回 AI 回忆。默认暂存草稿箱待审阅入库。"""
    concept = (concept or "").strip()
    if not concept:
        raise DomainValueError("ERR_LEARN_CONCEPT_EMPTY")
    n = int(n)
    if not 1 <= n <= 20:
        raise DomainValueError("ERR_LEARN_COUNT_RANGE", params={"min": 1, "max": 20})
    logs: list[str] = []
    questions: list[dict] = []
    qset: dict | None = None
    from ..harness import web_engine
    wcfg = web_engine.get_web_config()
    if wcfg.mode != "off":
        logs.append(f"正在联网检索「{concept} 经典例题」（模式：{wcfg.mode}）…")
        try:
            search_res = await web_engine.search(
                f"{concept} 经典例题 解析",
                max_results=6,
                topic="general",
                enrich_top=2,
            )
            results = search_res.get("results") or []
            provider_used = search_res.get("provider_used", "web")
            logs.append(f"通过 {provider_used} 检索到 {len(results)} 条结果（耗时 {search_res.get('elapsed_ms', 0)}ms）")
            if results:
                from ..harness import assembler
                assembled = assembler.build_scenario_prompt(
                    "exercise_gen",
                    task_payload=EXTRACT_PROMPT.format(concept=concept, n=n, results=json.dumps(results, ensure_ascii=False)),
                    include_learner=False,
                )
                data = await _llm().json(
                    assembled.user_prompt,
                    system=assembled.system_static,
                    system_dynamic=assembled.system_dynamic,
                    purpose="extract_questions",
                    default={"questions": []},
                )
                raw = data.get("questions", []) if isinstance(data, dict) else []
                if stage_to_drafts:
                    questions = _stage_llm_questions(
                        raw,
                        concept=concept,
                        default_source="网络搜索",
                        default_difficulty=0.6,
                        n=n,
                        source_type="classic_web",
                        target_set_name=f"{concept} · 经典题（联网）",
                        target_set_source="web",
                    )
                    logs.append(f"从联网资料中抽取 {len(questions)} 道题并暂存至草稿箱")
                else:
                    qset = _find_or_create_set(f"{concept} · 经典题（联网）", "web", f"{provider_used} 搜索 {concept} 抽取")
                    questions = _save_llm_questions(raw, qset["id"], concept, "网络搜索", 0.6, n)
                    logs.append(f"从联网资料中抽取 {len(questions)} 道题")
        except Exception as e:  # noqa: BLE001 - 联网失败时退回 AI 回忆
            logs.append(f"联网检索未命中，改用 AI 回忆：{str(e)[:120]}")
    else:
        logs.append("联网搜索已在设置中关闭，使用 AI 回忆经典题（未联网核验）")
    if not questions:
        from ..harness import assembler
        c_obj = _gcall("get_concept", concept) or _gcall("find_concept", concept)
        c_subj = str((c_obj or {}).get("subject") or concept or "").strip()
        assembled = assembler.build_scenario_prompt(
            "exercise_gen",
            task_payload=RECALL_PROMPT.format(concept=concept, n=n),
            include_learner=True,
            subject=c_subj,
        )
        data = await _llm().json(
            assembled.user_prompt,
            system=assembled.system_static,
            system_dynamic=assembled.system_dynamic,
            purpose="recall_classic",
            default={"questions": []},
        )
        raw = data.get("questions", []) if isinstance(data, dict) else []
        if stage_to_drafts:
            questions = _stage_llm_questions(
                raw,
                concept=concept,
                default_source=AI_RECALL_SOURCE,
                default_difficulty=0.6,
                n=n,
                source_type="classic_recall",
                target_set_name=f"{concept} · 经典题（AI 回忆）",
                target_set_source="classic",
                force_unverified=True,
            )
            logs.append(f"AI 回忆得到 {len(questions)} 道题并暂存至草稿箱（verified=0）")
        else:
            qset = _find_or_create_set(f"{concept} · 经典题（AI 回忆）", "classic", AI_RECALL_SOURCE)
            questions = _save_llm_questions(raw, qset["id"], concept, AI_RECALL_SOURCE, 0.6, n)
            for q in questions:
                if q.get("verified"):
                    db.update("questions", "id", q["id"], {"verified": 0})
                    q["verified"] = 0
            logs.append(f"AI 回忆得到 {len(questions)} 道题（verified=0）")
    if stage_to_drafts:
        return {
            "staged": True,
            "set": None,
            "drafts_created": len(questions),
            "drafts": questions,
            "questions": questions,
            "log": logs,
        }
    return {"staged": False, "set": get_set(qset["id"]) if qset else None, "questions": questions, "log": logs}


# ================================================================ 判分 + 错题本
_COMPOSITE_CONCEPT_SPLIT_RE = re.compile(r"[-—–：:/（）()\[\]【】·、,，|+]+")
_NORM_CONCEPT_STRIP_RE = re.compile(r"[\s\-—–：:/（）()\[\]【】·、,，|+.]+")


def _norm_concept_key(raw: str) -> str:
    return _NORM_CONCEPT_STRIP_RE.sub("", str(raw or "").strip()).casefold()


def _resolve_concept_ids(names: list[str]) -> list[str]:
    """四级概念名解析：精确匹配 → 复合词分段（如 '银行家算法-安全序列判定'）→ 归一化子串包含（len>=3 优先最长）→ 去重保序。"""
    ids: list[str] = []
    if not names:
        return ids
    all_concepts_cache: list[tuple[str, str, str]] | None = None  # (norm_key, cid, raw_name)

    def _load_all_concepts() -> list[tuple[str, str, str]]:
        nonlocal all_concepts_cache
        if all_concepts_cache is not None:
            return all_concepts_cache
        items: list[tuple[str, str, str]] = []
        for c in (_gcall("list_concepts", default=[]) or []):
            if c.get("kind") == "idea":
                continue
            cid_ = str(c.get("id") or "")
            cname_ = str(c.get("name") or "").strip()
            if not cid_ or not cname_:
                continue
            nk = _norm_concept_key(cname_)
            if len(nk) >= 3:
                items.append((nk, cid_, cname_))
            for al in (c.get("aliases") or []):
                ak = _norm_concept_key(str(al or ""))
                if len(ak) >= 3:
                    items.append((ak, cid_, str(al)))
        items.sort(key=lambda x: -len(x[0]))
        all_concepts_cache = items
        return items

    for raw_nm in names:
        nm = str(raw_nm or "").strip()
        if not nm:
            continue
        # Tier 1: 精确匹配 ID / 名称 / 别名
        c = _gcall("get_concept", nm) or _gcall("find_concept", nm)
        if c and c.get("id"):
            if c["id"] not in ids:
                ids.append(c["id"])
            continue

        # Tier 2: 复合词按分隔符拆主前缀与各子段逐段匹配
        segs = [s.strip() for s in _COMPOSITE_CONCEPT_SPLIT_RE.split(nm) if len(s.strip()) >= 2]
        seg_hits: list[str] = []
        for seg in segs:
            sc = _gcall("find_concept", seg)
            if sc and sc.get("id") and sc["id"] not in seg_hits:
                seg_hits.append(sc["id"])
                if len(seg_hits) >= 3:
                    break
        if seg_hits:
            for sid in seg_hits:
                if sid not in ids:
                    ids.append(sid)
            continue

        # Tier 3: 归一化子串包含匹配（库中概念名长度 >= 3 完整出现在题目标签中，优先取最长，最多 3 个）
        nm_key = _norm_concept_key(nm)
        if len(nm_key) >= 3:
            sub_hits: list[str] = []
            for ck, cid_, _cname in _load_all_concepts():
                if cid_ in sub_hits:
                    continue
                if ck in nm_key or (len(nm_key) >= 4 and nm_key in ck):
                    sub_hits.append(cid_)
                    if len(sub_hits) >= 3:
                        break
            for sid in sub_hits:
                if sid not in ids:
                    ids.append(sid)
    return ids


def _concept_has_active_wrong(cid: str) -> bool:
    """检查指定概念在错题本中是否仍有未毕业错题（兼容复合概念标签解析）。"""
    c = _gcall("get_concept", cid)
    if not c:
        return False
    needles = {str(cid).casefold(), str(c.get("name") or "").strip().casefold()}
    norm_needles = {_norm_concept_key(str(c.get("name") or ""))}
    for a in c.get("aliases") or []:
        s = str(a or "").strip().casefold()
        if s:
            needles.add(s)
            norm_needles.add(_norm_concept_key(s))
    norm_needles = {x for x in norm_needles if len(x) >= 3}
    rows = db.q(
        "SELECT q.concepts AS concepts FROM wrong_book w "
        "JOIN questions q ON q.id = w.question_id WHERE COALESCE(w.graduated, 0) = 0"
    )
    for r in rows:
        vals = config.loads(r.get("concepts"), []) or []
        for v in vals:
            vs = str(v or "").strip()
            if not vs:
                continue
            if vs.casefold() in needles:
                return True
            vk = _norm_concept_key(vs)
            if any(nk in vk for nk in norm_needles):
                return True
    return False


def _format_options_and_choice_text(q: dict, raw_val: str) -> tuple[str, str]:
    """将选择题的选项列表格式化为完整原文块，并把字母/下标答案解析为“字母（选项原文）”。"""
    opts = [str(o or "").strip() for o in (q.get("options") or []) if str(o or "").strip()]
    raw_s = str(raw_val or "").strip()
    if not opts:
        return "", raw_s
    lines: list[str] = ["选项原文："]
    letter_to_text: dict[str, str] = {}
    for idx, opt in enumerate(opts[:12]):
        letter = chr(ord("A") + idx)
        stripped = re.sub(r"^[A-La-l][\.\)、:：\s]+", "", opt).strip() or opt
        letter_to_text[letter] = stripped
        lines.append(f"{letter}. {stripped}")
    options_block = "\n".join(lines) + "\n"
    if not raw_s:
        return options_block, "（未作答）"
    letters = _choice_letters(raw_s, opts)
    if letters:
        resolved_parts = [f"{ch}（{letter_to_text[ch]}）" if ch in letter_to_text else ch for ch in letters]
        return options_block, "、".join(resolved_parts)
    if raw_s.isdigit():
        i_val = int(raw_s)
        if 0 <= i_val < len(opts):
            ch = chr(ord("A") + i_val)
            return options_block, f"{ch}（{letter_to_text.get(ch, opts[i_val])}）"
    return options_block, raw_s


async def _wrong_cause(q: dict, answer: str, reasoning: str = "", *, include_learner: bool = True) -> tuple[str, str]:
    from ..harness import assembler
    from ..util import repair_corrupted_latex_text

    q_first_c = (q.get("concepts") or [""])[0]
    c_obj = (_gcall("get_concept", q_first_c) or _gcall("find_concept", q_first_c)) if q_first_c else None
    q_subj = str((c_obj or {}).get("subject") or q_first_c or "").strip()
    options_block, expected_detail = _format_options_and_choice_text(q, str(q.get("answer") or ""))
    _, given_detail = _format_options_and_choice_text(q, answer)
    clean_reasoning = str(reasoning or "").strip()[:400]
    reasoning_line = f"学生解题思路：{clean_reasoning}\n" if clean_reasoning else ""
    assembled = assembler.build_scenario_prompt(
        "exercise_explain",
        task_payload=WRONG_CAUSE_PROMPT.format(
            qtype=q["qtype"],
            stem=q["stem"],
            options_block=options_block,
            expected_detail=expected_detail,
            given_detail=given_detail,
            student_reasoning=reasoning_line,
        ),
        include_learner=include_learner,
        subject=q_subj,
    )
    data = await _llm().json(
        assembled.user_prompt,
        system=assembled.system_static,
        system_dynamic=assembled.system_dynamic,
        purpose="wrong_cause",
        default={"cause": "概念不清", "reason": ""},
    )
    cause = data.get("cause") if isinstance(data, dict) else None
    if cause not in CAUSES:
        cause = "概念不清"
    raw_reason = repair_corrupted_latex_text(str((data or {}).get("reason", ""))[:300]) if isinstance(data, dict) else ""
    return cause, _clean_study_copy(raw_reason, q.get("stem", ""))


def _build_question_card_back(q: dict, expected_text: str = "") -> str:
    """构造错题复习闪卡背面内容：包含完整正确选项正文 + 简明解析，杜绝只存光秃单字母 A/B/C/D。"""
    ans_text = str(expected_text or "").strip()
    if not ans_text:
        _, ans_text = _format_options_and_choice_text(q, str(q.get("answer") or ""))
    ans_text = ans_text or str(q.get("answer") or "").strip()
    exp_brief = re.sub(r"\s+", " ", str(q.get("explanation") or "").strip())[:260]
    if ans_text:
        out = f"标准答案：{ans_text}"
        if exp_brief:
            out += f"\n\n解析：{exp_brief}"
    else:
        out = exp_brief
    return out[:800]


def _wb_upsert_wrong(
    q: dict,
    cause: str,
    reason: str = "",
    *,
    given: str = "",
    reasoning: str = "",
) -> dict:
    from ..util import repair_corrupted_latex_text

    now = db.now()
    clean_reason = repair_corrupted_latex_text(str(reason or "").strip()[:300])
    clean_given = str(given or "").strip()[:300]
    clean_reasoning = str(reasoning or "").strip()[:300]
    _, expected_text = _format_options_and_choice_text(q, str(q.get("answer") or ""))
    _, given_text = _format_options_and_choice_text(q, clean_given)
    card_back = _build_question_card_back(q, expected_text)
    wb = db.q1("SELECT * FROM wrong_book WHERE question_id=?", (q["id"],))
    existing_ana = config.loads(wb.get("analysis"), None) if wb else None
    base_extra: dict[str, Any] = {
        "question_id": q["id"],
        "cause": cause,
        "last_given": clean_given,
        "last_given_text": given_text,
        "expected_text": expected_text,
        "student_reasoning": clean_reasoning,
    }
    if isinstance(existing_ana, dict):
        ana_obj = {**existing_ana, **base_extra}
        if clean_reason:
            ana_obj["reason"] = clean_reason
            # 若尚无深度 analyze_wrong 的 approach/variant，直接用最新精准错因更新 analysis；若已有深度剖析则保留并更新 reason
            if not (ana_obj.get("approach") or ana_obj.get("variant")) or not ana_obj.get("analysis"):
                ana_obj["analysis"] = clean_reason
        analysis_json = config.dumps(ana_obj)
    elif clean_reason or clean_given or clean_reasoning:
        ana_obj = {**base_extra}
        if clean_reason:
            ana_obj["reason"] = clean_reason
            ana_obj["analysis"] = clean_reason
        analysis_json = config.dumps(ana_obj)
    else:
        analysis_json = wb.get("analysis") if wb else None

    if wb:
        card_id = wb.get("card_id")
        existing_card = fsrs.get_card(card_id) if card_id else None
        if not card_id or not existing_card:
            card_id = fsrs.new_card("question", q["id"], q["stem"][:500], card_back)["id"]
        elif card_back and existing_card.get("back") != card_back:
            db.update("review_cards", "id", card_id, {"back": card_back})
        fsrs.review(card_id, 1)
        db.update("wrong_book", "question_id", q["id"], {
            "cause": cause,
            "count": int(wb["count"] or 0) + 1,
            "last_wrong": now,
            "card_id": card_id,
            "graduated": 0,
            "streak": 0,
            "analysis": analysis_json,
        })
    else:
        card_id = fsrs.new_card("question", q["id"], q["stem"][:500], card_back)["id"]
        fsrs.review(card_id, 1)
        db.insert("wrong_book", {
            "question_id": q["id"],
            "cause": cause,
            "count": 1,
            "last_wrong": now,
            "card_id": card_id,
            "graduated": 0,
            "streak": 0,
            "analysis": analysis_json,
        })
    return db.q1("SELECT * FROM wrong_book WHERE question_id=?", (q["id"],)) or {}


def _wb_correct(qid: str) -> dict | None:
    wb = db.q1("SELECT * FROM wrong_book WHERE question_id=?", (qid,))
    if not wb or wb.get("graduated"):
        return wb
    streak = int(wb.get("streak") or 0) + 1
    if wb.get("card_id") and fsrs.get_card(wb["card_id"]):
        fsrs.review(wb["card_id"], 3)
    db.update("wrong_book", "question_id", qid, {"streak": streak, "graduated": 1 if streak >= GRADUATE_STREAK else 0})
    return db.q1("SELECT * FROM wrong_book WHERE question_id=?", (qid,))


async def grade(
    question_id: str,
    answer: str,
    session_id: str | None = None,
    reasoning: str = "",
) -> dict:
    """判分：规则题规则判、简答/证明 LLM 判；答错归因并收录错题本（建 FSRS 卡），答对累计 streak，连续 3 次毕业。"""
    q = get_question(question_id)
    if not q:
        raise NotFound("ERR_LEARN_QUESTION_NOT_FOUND", params={"question_id": question_id})
    answer = str(answer or "")
    if len(answer) > 20000:
        raise DomainValueError("ERR_LEARN_ANSWER_TOO_LONG", params={"max": 20000})
    if q["qtype"] in RULE_TYPES:
        correct, score, feedback = _rule_grade(q, answer)
    elif _norm_text(answer) and _norm_text(answer) == _norm_text(q.get("answer") or ""):
        correct, score, feedback = True, 1.0, "与参考答案一致"
    elif not answer.strip():
        correct, score, feedback = False, 0.0, "未作答"
    else:
        from ..harness import assembler
        q_first_c = (q.get("concepts") or [""])[0]
        c_obj = (_gcall("get_concept", q_first_c) or _gcall("find_concept", q_first_c)) if q_first_c else None
        q_subj = str((c_obj or {}).get("subject") or q_first_c or "").strip()
        _incog_grade = False
        if session_id:
            from ..harness import sessions as _hsess_g
            _incog_grade = _hsess_g.is_incognito_session(session_id)
        assembled = assembler.build_scenario_prompt(
            "exercise_grade",
            task_payload=GRADE_PROMPT.format(qtype=q["qtype"], stem=q["stem"], answer=q.get("answer", ""), given=answer),
            include_learner=not _incog_grade,
            subject=q_subj,
        )
        data = await _llm().json(
            assembled.user_prompt,
            system=assembled.system_static,
            system_dynamic=assembled.system_dynamic,
            purpose="grade",
            default={"score": 0, "correct": False, "feedback": "判分失败"},
        )
        try:
            score = max(0.0, min(1.0, float(data.get("score", 0))))
        except (TypeError, ValueError, AttributeError):
            score = 0.0
        correct = bool(data.get("correct")) if isinstance(data, dict) and "correct" in data else score >= 0.6
        feedback = _clean_study_copy(str(data.get("feedback", "")) if isinstance(data, dict) else "", q.get("stem", ""))

    is_incognito = False
    if session_id:
        from ..harness import sessions as _hsess
        is_incognito = _hsess.is_incognito_session(session_id)
    if is_incognito:
        cause, reason = (None, "") if correct else await _wrong_cause(q, answer, reasoning=reasoning, include_learner=False)
        return {
            "question_id": q["id"],
            "attempt_id": None,
            "correct": correct,
            "score": round(score, 3),
            "feedback": feedback,
            "expected": q.get("answer", ""),
            "explanation": q.get("explanation", ""),
            "cause": cause,
            "reason": reason,
            "cause_reason": reason,
            "concept_updates": [],
            "wrong_book": None,
            "incognito": True,
        }

    cause, reason, wb = None, "", None
    was_graduated = False
    if correct:
        wb_before = db.q1("SELECT graduated FROM wrong_book WHERE question_id=?", (q["id"],))
        was_graduated = bool(wb_before and wb_before.get("graduated"))
        wb = _wb_correct(q["id"])
    else:
        cause, reason = await _wrong_cause(q, answer, reasoning=reasoning)
        wb = _wb_upsert_wrong(q, cause, reason, given=answer, reasoning=reasoning)

    attempt_id = db.new_id()
    db.insert("attempts", {"id": attempt_id, "question_id": q["id"], "session_id": session_id, "answer": answer,
                           "correct": 1 if correct else 0, "score": score, "feedback": feedback,
                           "cause": cause, "created": db.now()})
    # 学习信号（学科能力/老虎机）+ 统一经 graph.record_concept_event 写回双轨概念掌握度与错题债务
    concept_updates: list[dict[str, Any]] = []

    def _append_concept_update(
        cid_: str,
        c_name_: str,
        ev_type: str,
        ev_res: Any,
        *,
        default_has_debt: bool,
        fallback_reason: str = "",
    ) -> None:
        if not isinstance(ev_res, dict):
            return
        req = ev_res.get("mastery_requirements") or {}
        concept_updates.append({
            "concept_id": cid_,
            "concept_name": c_name_,
            "event_type": ev_type,
            "mastery": ev_res.get("mastery"),
            "status": ev_res.get("status"),
            "has_debt": bool(req.get("has_debt", default_has_debt)),
            "reason": (req.get("decay_reason") or fallback_reason) if ev_type == "wrong_debt" else fallback_reason,
        })

    newly_graduated = bool(correct and wb and wb.get("graduated") and not was_graduated)
    try:
        from . import learner
        kind = "quiz_correct" if correct else "quiz_wrong"
        cids = _resolve_concept_ids(q["concepts"])
        if not cids:
            learner.record_signal(kind, None, q.get("difficulty", 0.5))
        for cid in cids:
            c_obj = _gcall("get_concept", cid) or {}
            c_subj = c_obj.get("subject")
            c_name = str(c_obj.get("name") or cid)
            learner.record_signal(
                kind,
                concept_id=cid,
                value=q.get("difficulty", 0.5),
                subject=c_subj,
                emit_graph_event=False,
            )
            if not correct:
                ev_res = _gcall(
                    "record_concept_event",
                    cid,
                    "wrong_debt",
                    {
                        "source": "exercise_wrong",
                        "question_id": q["id"],
                        "cause": cause or "概念不清",
                        "cause_reason": reason,
                        "graduate_streak": GRADUATE_STREAK,
                    },
                )
                _append_concept_update(cid, c_name, "wrong_debt", ev_res, default_has_debt=True)
            elif newly_graduated and not _concept_has_active_wrong(cid):
                clear_reason = f"错题连续答对 {GRADUATE_STREAK} 次已毕业，自动解除错题债务"
                ev_res = _gcall(
                    "record_concept_event",
                    cid,
                    "debt_cleared",
                    {
                        "source": "exercise_graduated",
                        "question_id": q["id"],
                        "reason": clear_reason,
                    },
                )
                _append_concept_update(
                    cid, c_name, "debt_cleared", ev_res, default_has_debt=False, fallback_reason=clear_reason
                )
            else:
                ev_res = _gcall(
                    "record_concept_event",
                    cid,
                    "quiz_passed",
                    {
                        "source": "exercise_correct",
                        "question_id": q["id"],
                        "difficulty": q.get("difficulty", 0.5),
                    },
                )
                _append_concept_update(cid, c_name, "quiz_passed", ev_res, default_has_debt=False)
    except Exception as e:  # noqa: BLE001
        log.warning("记录学习信号失败: %s", e)
    try:
        from ..harness import context as _ctxeng
        if session_id:
            _ctxeng.invalidate(session_id)
        else:
            _ctxeng.invalidate_all()
    except Exception:  # noqa: BLE001
        log.debug("Failed to invalidate context cache after exercise grading", exc_info=True)

    return {"question_id": q["id"], "attempt_id": attempt_id, "correct": correct, "score": round(score, 3),
            "feedback": feedback, "expected": q.get("answer", ""), "explanation": q.get("explanation", ""),
            "cause": cause, "reason": reason, "cause_reason": reason,
            "concept_updates": concept_updates,
            "wrong_book": ({"count": wb["count"], "streak": wb["streak"], "graduated": bool(wb["graduated"]),
                            "analysis": config.loads(wb.get("analysis"), None)}
                           if wb else None)}


_CAUSE_ALIASES: dict[str, str] = {
    "concept": "概念不清",
    "concept_gap": "概念不清",
    "concept confusion": "概念不清",
    "concept misunderstanding": "概念不清",
    "概念混淆": "概念不清",
    "概念不明": "概念不清",
    "method": "方法不会",
    "method_gap": "方法不会",
    "approach": "方法不会",
    "解法不明": "方法不会",
    "calculation": "计算失误",
    "calc": "计算失误",
    "calculation error": "计算失误",
    "計算ミス": "计算失误",
    "misread": "审题错误",
    "misreading": "审题错误",
    "読み間違い": "审题错误",
    "careless": "粗心",
    "slip": "粗心",
    "ケアレスミス": "粗心",
}


def normalize_cause(cause: str | None) -> str | None:
    if cause is None:
        return None
    s = str(cause).strip()
    if not s:
        return None
    if s in CAUSES:
        return s
    return _CAUSE_ALIASES.get(s.lower(), s)


def wrong_book(cause: str | None = None, include_graduated: bool = False) -> list[dict]:
    """错题本列表（附题目、复习卡到期时间与可提取概率）。"""
    cause = normalize_cause(cause)
    if cause is not None and cause not in CAUSES:
        raise DomainValueError("ERR_LEARN_CAUSE_INVALID", params={"allowed": ", ".join(CAUSES)})
    sql = ("SELECT w.*, c.due AS due, c.stability, c.last_review, c.state AS card_state FROM wrong_book w "
           "LEFT JOIN review_cards c ON c.id=w.card_id WHERE 1=1")
    params: list[Any] = []
    if cause:
        sql += " AND w.cause=?"
        params.append(cause)
    if not include_graduated:
        sql += " AND w.graduated=0"
    rows = db.q(sql + " ORDER BY w.last_wrong DESC", params)
    now = config.utc_now()
    out = []
    for r in rows:
        q = get_question(r["question_id"])
        if not q:
            continue
        r["graduated"] = bool(r["graduated"])
        ana = config.loads(r.get("analysis"), None)
        r["analysis"] = ana
        if isinstance(ana, dict):
            r["reason"] = str(ana.get("reason") or ana.get("analysis") or "")
            r["last_given"] = str(ana.get("last_given") or "")
            r["last_given_text"] = str(ana.get("last_given_text") or r["last_given"])
            r["student_reasoning"] = str(ana.get("student_reasoning") or "")
            r["expected_text"] = str(ana.get("expected_text") or "")
        else:
            r["reason"] = ""
            r["last_given"] = ""
            r["last_given_text"] = ""
            r["student_reasoning"] = ""
            r["expected_text"] = ""
        r["retrievability"] = fsrs.retrievability({"last_review": r.get("last_review"), "stability": r.get("stability"),
                                                   "state": r.get("card_state")}, now)
        r["question"] = q
        out.append(r)
    return out


async def analyze_wrong(question_id: str) -> dict:
    """错题深度分析：错因 + 正确思路 + 一道变式题（purpose=wrong_analysis），结果存入 wrong_book.analysis。"""
    q = get_question(question_id)
    if not q:
        raise NotFound("ERR_LEARN_QUESTION_NOT_FOUND", params={"question_id": question_id})
    wb = db.q1("SELECT * FROM wrong_book WHERE question_id=?", (question_id,))
    last = db.q1("SELECT answer, cause FROM attempts WHERE question_id=? AND correct=0 ORDER BY created DESC LIMIT 1",
                 (question_id,))
    existing_ana = config.loads(wb.get("analysis"), None) if wb else None
    cause = (wb or {}).get("cause") or (last or {}).get("cause") or "未知"
    last_given = (last or {}).get("answer") or (existing_ana.get("last_given") if isinstance(existing_ana, dict) else "") or ""
    options_block, expected_detail = _format_options_and_choice_text(q, str(q.get("answer") or ""))
    _, given_detail = _format_options_and_choice_text(q, str(last_given))
    if not last_given:
        given_detail = "（无记录）"
    from ..harness import assembler
    q_first_c = (q.get("concepts") or [""])[0]
    resolved_cids = _resolve_concept_ids([q_first_c]) if q_first_c else []
    c_obj = _gcall("get_concept", resolved_cids[0]) if resolved_cids else None
    q_subj = str((c_obj or {}).get("subject") or q_first_c or "").strip()
    assembled = assembler.build_scenario_prompt(
        "exercise_explain",
        task_payload=WRONG_ANALYSIS_PROMPT.format(
            stem=q["stem"],
            options_block=options_block,
            expected_detail=expected_detail,
            explanation=q.get("explanation", ""),
            given_detail=given_detail,
            cause=cause,
        ),
        include_learner=True,
        subject=q_subj,
        mode="tutor",
    )
    data = await _llm().json(
        assembled.user_prompt,
        system=assembled.system_static,
        system_dynamic=assembled.system_dynamic,
        purpose="wrong_analysis",
        default={},
    )
    if not isinstance(data, dict):
        data = {}
    variant = data.get("variant") if isinstance(data.get("variant"), dict) else {}
    topic_ctx = f"{q.get('stem', '')} {' '.join(q.get('concepts') or [])}"
    result = {
        **(existing_ana if isinstance(existing_ana, dict) else {}),
        "question_id": question_id,
        "cause": data.get("cause") if data.get("cause") in CAUSES else (cause if cause in CAUSES else "概念不清"),
        "expected_text": expected_detail,
        "last_given": str(last_given),
        "last_given_text": given_detail,
        "analysis": _clean_study_copy(str(data.get("analysis", "")), topic_ctx),
        "approach": _clean_study_copy(str(data.get("approach", "")), topic_ctx),
        "variant": {
            "stem": _clean_study_copy(str(variant.get("stem", "")), topic_ctx),
            "answer": str(variant.get("answer", "")),
            "explanation": _clean_study_copy(str(variant.get("explanation", "")), topic_ctx),
        },
    }
    if wb:
        db.update("wrong_book", "question_id", question_id, {"analysis": config.dumps(result)})
    return result


# ================================================================ 交错练习
RELATION_WEIGHT = {"same": 1.0, "prereq": 0.9, "similar": 0.8, "contrast": 0.8}
RELATION_LABEL = {"same": "同概念", "prereq": "前置", "similar": "相似", "contrast": "对比"}


def pick_interleave(concept_ids: list[str], k: int = 2) -> list[dict]:
    """从错题本中挑与当前概念 同概念/前置/相似/对比 的题，按 相关性 × 到期 × 错误次数 排序。"""
    if not isinstance(concept_ids, (list, tuple)):
        raise DomainValueError("ERR_LEARN_CONCEPT_IDS_NOT_LIST")
    k = max(0, min(int(k), 20))
    if k == 0 or not concept_ids:
        return []
    # 目标集合：小写 名称/ID → (关系, 权重, 关联概念名)
    targets: dict[str, tuple[str, float, str]] = {}

    def _add(key: str | None, rel: str, about: str) -> None:
        if not key:
            return
        key = str(key).strip().lower()
        w = RELATION_WEIGHT[rel]
        if key not in targets or targets[key][1] < w:
            targets[key] = (rel, w, about)

    for cid in concept_ids:
        c = _gcall("get_concept", cid) or _gcall("find_concept", cid)
        name = (c or {}).get("name") or str(cid)
        _add(cid, "same", name)
        if c:
            _add(c.get("id"), "same", name)
            _add(c.get("name"), "same", name)
            for al in (c.get("aliases") or []) if isinstance(c.get("aliases"), list) else []:
                _add(al, "same", name)
            for nb in _gcall("neighbors", c["id"], types=["prereq", "similar", "contrast"], hops=1, default=[]) or []:
                link, nc = nb.get("link") or {}, nb.get("concept") or {}
                rel = link.get("type")
                if rel not in RELATION_WEIGHT:
                    continue
                _add(nc.get("id"), rel, name)
                _add(nc.get("name"), rel, name)

    now = config.utc_now()
    scored = []
    for wb in wrong_book():
        q = wb["question"]
        best = None
        for qc in q["concepts"]:
            hit = targets.get(qc.strip().lower())
            if hit and (best is None or hit[1] > best[1]):
                best = (hit[0], hit[1], hit[2], qc)
        if not best:
            continue
        rel, w, about, qc = best
        due_dt = fsrs._parse(wb.get("due"))
        is_due = due_dt is None or due_dt <= now
        due_factor = 1.0 if is_due else 0.4 + 0.6 * (1 - float(wb.get("retrievability") or 0))
        err_factor = 1 + math.log1p(int(wb.get("count") or 1))
        score = w * due_factor * err_factor
        reason = (f"与「{about}」{'是同一概念' if rel == 'same' else '存在' + RELATION_LABEL[rel] + '关系'}（{qc}），"
                  f"曾错 {wb.get('count', 1)} 次（错因：{wb.get('cause') or '未知'}）"
                  f"{'，已到复习时间' if is_due else ''}")
        scored.append((score, q["id"], {"question": q, "reason": reason, "relation": rel, "score": round(score, 4)}))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [x[2] for x in scored[:k]]


# ================================================================ 基础跨学科精品题库与起步题包
_STARTER_EMBEDDED = [
    {
        "stem": "将 4 位自然二进制数 `1011` 转换为格雷码（Gray Code），其结果为 ____。",
        "qtype": "blank",
        "options": [],
        "answer": "1110",
        "explanation": "正确思路：二进制转格雷码满足最高位保持不变 $G_3 = B_3 = 1$，其余各位 $G_i = B_{i+1} \\oplus B_i$。依次计算：$G_2=1\\oplus 0=1$，$G_1=0\\oplus 1=1$，$G_0=1\\oplus 1=0$，结果为 `1110`。\n\n易错点：不要与格雷码转二进制（逐位累加异或）弄混，也不要漏掉最高位不变。",
        "concepts": ["Gray 码", "数字电路"],
        "difficulty": 0.4,
    },
    {
        "stem": "若 4 位格雷码为 `1011`，其对应的自然二进制码为 ____；在 4 变量卡诺图中，4 个相邻最小项合并可消去 ____ 个变量。",
        "qtype": "blank",
        "options": [],
        "answer": "1101; 2",
        "explanation": "正确思路：格雷码转二进制满足 $B_3=G_3=1$，$B_2=B_3\\oplus G_2=1$，$B_1=B_2\\oplus G_1=0$，$B_0=B_1\\oplus G_0=1$，得 `1101`；卡诺图中 $2^n$ 个相邻最小项合并可消去 $n$ 个变量，$4=2^2$ 故消去 `2` 个变量。\n\n易错点：常误以为合并 4 项消去 4 个变量，实际消去的是指数 $n=\\log_2 4 = 2$。",
        "concepts": ["卡诺图化简", "Gray 码"],
        "difficulty": 0.45,
    },
    {
        "stem": "对于由两个与非门（NAND）构成的基本 $\\overline{S}\\overline{R}$ 锁存器，当输入 $\\overline{S}=0,\\;\\overline{R}=0$ 时会发生什么现象？",
        "qtype": "choice",
        "options": [
            "输出 $Q$ 与 $\\overline{Q}$ 同时被置为 1，同时撤去低电平后次态不确定",
            "锁存器保持上一时刻原状态不变",
            "输出严格置位为 $Q=1,\\;\\overline{Q}=0$",
            "自动进入周期计数翻转状态",
        ],
        "answer": "A",
        "explanation": "正确思路：与非门任一输入为 0 则输出必为 1，故 $\\overline{S}=\\overline{R}=0$ 时 $Q=\\overline{Q}=1$，破坏互补定义；若两输入同时跳回 1，会产生竞争导致最终稳态不确定。\n\n易错点：注意区分与非门锁存器（低电平有效，禁用 00）和或非门锁存器（高电平有效，禁用 11）。",
        "concepts": ["SR 锁存器", "数字电路"],
        "difficulty": 0.45,
    },
    {
        "stem": "要使 JK 触发器在有效时钟边沿到来时实现状态翻转（即 $Q^{n+1} = \\overline{Q^n}$），输入端 $J$ 与 $K$ 应同时取值为 ____。",
        "qtype": "blank",
        "options": [],
        "answer": "1 或 J=1,K=1",
        "explanation": "正确思路：由 JK 触发器特性方程 $Q^{n+1} = J\\overline{Q^n} + \\overline{K}Q^n$，代入 $J=1, K=1$ 得 $Q^{n+1} = \\overline{Q^n}$，每来一个时钟翻转一次，常用于二分频电路。\n\n易错点：当 $J=0, K=0$ 时是保持原态而非翻转。",
        "concepts": ["触发器", "时序逻辑"],
        "difficulty": 0.4,
    },
    {
        "stem": "在 STM32 微控制器中，若按键一端接地、另一端接 GPIO 引脚，希望未按下时引脚稳定为高电平、按下时为低电平，应将该 GPIO 配置为？",
        "qtype": "choice",
        "options": [
            "上拉输入模式（Pull-up Input）",
            "推挽输出模式（Push-Pull Output）",
            "下拉输入模式（Pull-down Input）",
            "浮空输入模式（Floating Input）",
        ],
        "answer": "A",
        "explanation": "正确思路：上拉输入通过芯片内部上拉电阻在按键松开时将引脚钳位在高电平，按键按下接地时被拉低为低电平，无需额外外部上拉电阻也能可靠检测。\n\n易错点：浮空输入在未按下时引脚悬空，极易受电磁噪声干扰产生误触发。",
        "concepts": ["GPIO 配置", "嵌入式系统"],
        "difficulty": 0.4,
    },
    {
        "stem": "在嵌入式 C 语言开发中，下列关于中断服务函数（ISR）的做法哪一项是错误的？\n```c\nvoid EXTI0_IRQHandler(void) {\n    if (EXTI_GetITStatus(EXTI_Line0) != RESET) {\n        key_flag = 1;\n        EXTI_ClearITPendingBit(EXTI_Line0);\n    }\n}\n```",
        "qtype": "choice",
        "options": [
            "在 ISR 中调用耗时毫秒级的 `printf()` 和无超时阻塞延时函数",
            "ISR 尽量快进快出，只置位 `volatile` 标志位并交由主循环处理",
            "退出中断前及时清除对应的中断挂起标志位",
            "主循环与 ISR 共享的标志变量声明为 `volatile`",
        ],
        "answer": "A",
        "explanation": "正确思路：ISR 会抢占主程序和低优先级中断，调用 `printf()` 或阻塞延时不仅破坏系统实时响应，还可能因重入串口/标准库锁引发死锁。\n\n```c\nvolatile uint8_t key_flag = 0;\n\nvoid main_loop_step(void) {\n    if (key_flag) {\n        key_flag = 0;\n        printf(\"Key pressed!\\n\");\n    }\n}\n```\n\n易错点：忘记给跨中断共享变量加 `volatile`，导致编译器优化后主循环读不到更新值。",
        "concepts": ["中断系统", "嵌入式 C 语言"],
        "difficulty": 0.5,
    },
    {
        "stem": "ARM Cortex-M 内核通过 ____ 控制器统一管理中断优先级与嵌套；标准全双工 SPI 总线包含 SCLK、MOSI、MISO 和 CS 共 ____ 根信号线。",
        "qtype": "blank",
        "options": [],
        "answer": "NVIC; 4",
        "explanation": "正确思路：Cortex-M 内置嵌套向量中断控制器 NVIC（Nested Vectored Interrupt Controller）；标准 SPI 采用四线制完成同步全双工收发。\n\n易错点：注意区分两线制（SDA、SCL）半双工的 I2C 与四线制全双工的 SPI。",
        "concepts": ["NVIC 中断", "SPI 总线"],
        "difficulty": 0.45,
    },
]

_STARTER_CS = [
    {
        "stem": "在二叉树或图的层序遍历（广度优先搜索 BFS）中，为了保证先访问节点的邻接点也先被访问，应当使用的辅助数据结构是？",
        "qtype": "choice",
        "options": [
            "队列（Queue，先进先出）",
            "栈（Stack，后进先出）",
            "二叉搜索树（BST）",
            "并查集（Disjoint Set）",
        ],
        "answer": "A",
        "explanation": "正确思路：BFS 按距离起点的层数由近及远逐层推进，满足先进先出（FIFO），因此使用队列存储待扩展节点。\n\n```python\nfrom collections import deque\n\ndef bfs(adj, start):\n    visited = {start}\n    q = deque([start])\n\n    while q:\n        u = q.popleft()\n        for v in adj[u]:\n            if v not in visited:\n                visited.add(v)\n                q.append(v)\n```\n\n易错点：把栈用于遍历得到的是深度优先搜索（DFS），且入队时就应标记 `visited` 避免重复入队。",
        "concepts": ["邻接表 BFS", "数据结构"],
        "difficulty": 0.35,
    },
    {
        "stem": "一棵完全二叉树共有 700 个节点（设根节点所在深度为 1），则该完全二叉树的高度（深度）为 ____。",
        "qtype": "blank",
        "options": [],
        "answer": "10",
        "explanation": "正确思路：高度为 $h$ 的满二叉树节点总数为 $2^h - 1$。由于 $2^9 - 1 = 511 < 700 \\le 2^{10} - 1 = 1023$，可知第 10 层未满但已有节点，故高度为 $10$，等价公式为 $\\lfloor \\log_2 700 \\rfloor + 1 = 10$。\n\n易错点：注意看清根节点深度定义为 1 还是 0；本题明确根节点深度为 1。",
        "concepts": ["二叉树", "数据结构"],
        "difficulty": 0.4,
    },
    {
        "stem": "已知一棵二叉树的前序遍历序列为 `A B D E C`，中序遍历序列为 `D B E A C`，则其后序遍历序列为 ____（字母间不加空格或单空格均可）。",
        "qtype": "blank",
        "options": [],
        "answer": "DEBCA 或 D E B C A",
        "explanation": "正确思路：前序首元素 `A` 为整棵树的根；在中序 `D B E A C` 中，`A` 左侧 `D B E` 为左子树、右侧 `C` 为右子树。再看左子树前序 `B D E`，根为 `B`，`D` 在左、`E` 在右。按「左 → 右 → 根」后序输出即 `D E B C A`。\n\n易错点：切分左右子树时必须严格按中序遍历确定左右节点个数。",
        "concepts": ["二叉树遍历", "数据结构"],
        "difficulty": 0.45,
    },
    {
        "stem": "用邻接表存储含 $V$ 个顶点、$E$ 条边的图时，进行一次完整的广度优先搜索（BFS）的时间复杂度为 ____。",
        "qtype": "blank",
        "options": [],
        "answer": "O(V+E) 或 O(|V|+|E|)",
        "explanation": "正确思路：每个顶点最多入队和出队 1 次，耗时 $O(V)$；扫描所有顶点的邻接链表累计访问边数与 $E$ 成正比，耗时 $O(E)$，合计 $O(V+E)$。\n\n易错点：不要与邻接矩阵存储时的 $O(V^2)$ 混淆。",
        "concepts": ["邻接表 BFS", "图论算法"],
        "difficulty": 0.45,
    },
    {
        "stem": "在有序数组 `nums[0..n-1]` 的二分查找中，采用闭区间 `[left, right]` 写法时，正确的循环条件与左半区收缩写法是？\n```cpp\nint binarySearch(const vector<int>& nums, int target) {\n    int left = 0, right = (int)nums.size() - 1;\n    // 在此处填写循环与边界收缩\n}\n```",
        "qtype": "choice",
        "options": [
            "`while (left <= right)`，当 `nums[mid] > target` 时令 `right = mid - 1`",
            "`while (left < right)`，当 `nums[mid] > target` 时令 `right = mid - 1`",
            "`while (left <= right)`，当 `nums[mid] > target` 时令 `right = mid`",
            "`while (left < right)`，当 `nums[mid] < target` 时令 `left = mid`",
        ],
        "answer": "A",
        "explanation": "正确思路：闭区间 `[left, right]` 在 `left == right` 时仍含有一个未检元素，必须继续循环；`nums[mid]` 已比较过不等于 `target`，新区间应排除 `mid`，故 `right = mid - 1`。\n\n易错点：`while (left <= right)` 搭配 `right = mid` 会在单元素未命中时陷入死循环。",
        "concepts": ["二分查找", "算法边界"],
        "difficulty": 0.4,
    },
]

_STARTER_OS_NET = [
    {
        "stem": "在操作系统虚拟内存管理中，可能出现 Belady 异常（分配给进程的物理页框数增加，缺页率反而上升）的页面置换算法是？",
        "qtype": "choice",
        "options": [
            "FIFO（先进先出置换算法）",
            "LRU（最近最少使用置换算法）",
            "OPT（最佳置换算法）",
            "LFU 栈式理想模型",
        ],
        "answer": "A",
        "explanation": "正确思路：FIFO 只按进入内存的先后顺序淘汰页面，不满足栈式包含性质（$k$ 个页框的驻留集不一定是 $k+1$ 个页框驻留集的子集），因此会出现 Belady 异常；OPT 与 LRU 均为栈式算法，绝不会发生该异常。\n\n易错点：常误以为 FIFO 最简单所以单调性一定成立，经典反例序列为 `1,2,3,4,1,2,5,1,2,3,4,5`（3 页框缺页 9 次，4 页框反而缺页 10 次）。",
        "concepts": ["页面置换", "操作系统"],
        "difficulty": 0.45,
    },
    {
        "stem": "某页式虚拟存储系统为进程分配 3 个初始为空的物理块，页面访问序列为 `1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5`。采用 FIFO 页面置换算法时，总共发生缺页中断 ____ 次。",
        "qtype": "blank",
        "options": [],
        "answer": "9",
        "explanation": "正确思路：依次模拟队列驻留页：\n1) 访问 `1,2,3`：3 次冷启动缺页，内存 `[1,2,3]`；\n2) 访问 `4,1,2`：依次淘汰最老的 `1,2,3`，发生 3 次缺页，内存 `[4,1,2]`；\n3) 访问 `5`：淘汰 `4`，发生 1 次缺页，内存 `[5,1,2]`；\n4) 访问 `1,2`：全部命中（0 次缺页）；\n5) 访问 `3,4`：依次淘汰 `5,1`，发生 2 次缺页；最后访问 `5` 淘汰 `2`？注意第 7 步后队列顺序为 `[1,2,5]`，访问 `3` 淘汰 `1` → `[2,5,3]`，访问 `4` 淘汰 `2` → `[5,3,4]`，访问 `5` 命中！总计 $3+3+1+0+2=9$ 次。\n\n易错点：命中时不改变 FIFO 队列的进入先后顺序（这正是 FIFO 与 LRU 的本质区别）。",
        "concepts": ["FIFO 缺页计算", "操作系统"],
        "difficulty": 0.55,
    },
    {
        "stem": "同一进程内的多个线程在并发执行时，下列哪一项资源是每个线程各自独立拥有的（不与其他线程共享）？",
        "qtype": "choice",
        "options": [
            "程序计数器（PC）、寄存器上下文与线程调用栈",
            "进程的虚拟地址空间与堆区（Heap）",
            "全局变量与静态变量区",
            "进程已打开的文件描述符表",
        ],
        "answer": "A",
        "explanation": "正确思路：线程是 CPU 调度的基本单位，每个线程独立推进执行流，因此必须独享自己的程序计数器 PC、寄存器组和函数调用栈；而代码段、全局变量、堆内存与打开文件均归进程所有并被同进程线程共享。\n\n易错点：堆（Heap）是线程共享的，栈（Stack）才是线程私有的。",
        "concepts": ["进程与线程", "操作系统"],
        "difficulty": 0.4,
    },
    {
        "stem": "在 TCP 三次握手建立连接过程中，若客户端发送的首个 SYN 报文段序号为 `seq = 100`，则服务端返回的 SYN+ACK 报文段中的确认号 `ack` 应为 ____。",
        "qtype": "blank",
        "options": [],
        "answer": "101",
        "explanation": "正确思路：TCP 规定携带 `SYN` 标志的握手报文虽然不携带应用层数据，但仍消耗 1 个序号，因此服务端期望收到的下一个字节序号为 $100 + 1 = 101$，故 `ack = 101`。\n\n易错点：普通纯 ACK 报文不消耗序号，但 SYN 和 FIN 标志位各消耗 1 个序号。",
        "concepts": ["TCP 三次握手", "计算机网络"],
        "difficulty": 0.4,
    },
]

_STARTER_MATH = [
    {
        "stem": "求极限 $\\lim_{x \\to 0} \\frac{\\sin(2x)}{x}$ 的值为 ____。",
        "qtype": "blank",
        "options": [],
        "answer": "2",
        "explanation": "正确思路：利用重要极限 $\\lim_{t \\to 0}\\frac{\\sin t}{t} = 1$，将原式配凑系数得 $\\lim_{x \\to 0} 2\\cdot\\frac{\\sin(2x)}{2x} = 2 \\times 1 = 2$。\n\n易错点：切勿直接把 $\\sin(2x)$ 当成 $\\sin x$ 误填 1。",
        "concepts": ["极限计算", "高等数学"],
        "difficulty": 0.3,
    },
    {
        "stem": "设函数 $f(x) = x^3 e^x$，则它的一阶导数 $f'(x)$ 等于？",
        "qtype": "choice",
        "options": [
            "$(3x^2 + x^3)e^x$",
            "$3x^2 e^x$",
            "$3x^2 e^{x-1}$",
            "$(x^3 - 3x^2)e^x$",
        ],
        "answer": "A",
        "explanation": "正确思路：由乘积求导法则 $(uv)' = u'v + uv'$，有 $(x^3 e^x)' = (x^3)'e^x + x^3(e^x)' = 3x^2 e^x + x^3 e^x = (3x^2 + x^3)e^x$。\n\n易错点：常犯错误是误用 $(uv)' = u'v'$ 只写成 $3x^2 e^x$。",
        "concepts": ["导数法则", "高等数学"],
        "difficulty": 0.35,
    },
    {
        "stem": "计算定积分 $\\int_{-\\pi}^{\\pi} x^3 \\cos x\\,dx$ 的值为 ____。",
        "qtype": "blank",
        "options": [],
        "answer": "0",
        "explanation": "正确思路：积分区间 $[-\\pi, \\pi]$ 关于原点对称，$x^3$ 为奇函数、$\\cos x$ 为偶函数，乘积 $x^3\\cos x$ 为奇函数，对称区间上奇函数定积分恒为 0。\n\n易错点：遇到对称区间定积分应先检验奇偶性，避免直接分部积分陷入繁琐符号计算。",
        "concepts": ["定积分对称性", "高等数学"],
        "difficulty": 0.35,
    },
    {
        "stem": "关于傅里叶级数中的正交性，下面哪一项是逐项计算傅里叶系数 $a_n$ 的核心依据？",
        "qtype": "choice",
        "options": [
            "不同频率三角函数在 $[-\\pi, \\pi]$ 上乘积的积分为 0，仅同频余弦平方积分非零",
            "所有三角函数在原点处导数都等于零",
            "周期函数在任意点都一定连续可导",
            "泰勒级数展开系数与傅里叶系数恒相等",
        ],
        "answer": "A",
        "explanation": "正确思路：利用三角函数系正交关系 $\\int_{-\\pi}^{\\pi}\\cos mx\\cos nx\\,dx = \\pi\\delta_{mn}$ 与 $\\int_{-\\pi}^{\\pi}\\sin mx\\cos nx\\,dx=0$，两边同乘 $\\cos nx$ 并在一个周期上积分即可筛出单一系数 $a_n$。\n\n易错点：常数项通常写作 $a_0/2$ 以统一积分公式 $a_n = \\frac{1}{\\pi}\\int_{-\\pi}^{\\pi}f(x)\\cos nx\\,dx$。",
        "concepts": ["傅里叶级数", "高等数学"],
        "difficulty": 0.45,
    },
]

_STARTER_PYTHON_SQL = [
    {
        "stem": "在 Python 中执行以下代码后，双端队列 `q` 中剩余元素与长度分别是？\n```python\nfrom collections import deque\n\nq = deque([1, 2, 3])\nq.popleft()\nq.popleft()\n```",
        "qtype": "choice",
        "options": [
            "`deque([3])`，长度为 1",
            "`deque([1])`，长度为 1",
            "`deque([2, 3])`，长度为 2",
            "`deque([1, 2])`，长度为 2",
        ],
        "answer": "A",
        "explanation": "正确思路：`popleft()` 每次从左侧队头 O(1) 弹出一个元素：第一次弹出 `1`，第二次弹出 `2`，最终只剩 `deque([3])`，长度为 1。\n\n易错点：区分从左端弹出的 `popleft()` 与从右端弹出的 `pop()`。",
        "concepts": ["Python 数据结构", "Python 编程"],
        "difficulty": 0.3,
    },
    {
        "stem": "设有学生成绩表 `Student(S_id, S_name, Score)`，在 SQLite / MySQL / PostgreSQL 中查询分数最高的前 3 名学生，请补全 SQL：\n```sql\nSELECT S_id, S_name, Score\nFROM Student\nORDER BY Score DESC\n____;\n```",
        "qtype": "blank",
        "options": [],
        "answer": "LIMIT 3",
        "explanation": "正确思路：`ORDER BY Score DESC` 先将成绩从高到低降序排列，再用 `LIMIT 3` 截取前 3 行记录。\n\n易错点：不要漏写 `DESC`，默认的 `ASC` 是升序（会取出最低分前 3 名）。",
        "concepts": ["SQL 查询", "数据库"],
        "difficulty": 0.35,
    },
    {
        "stem": "在 SQL 聚合统计中，若要筛选「平均成绩大于等于 85 分的班级」，分组后的聚合条件过滤应当写在哪个子句中？\n```sql\nSELECT class_id, AVG(score) AS avg_score\nFROM Student\nGROUP BY class_id\n-- 在此处过滤平均分 >= 85\n```",
        "qtype": "choice",
        "options": [
            "`HAVING AVG(score) >= 85`",
            "`WHERE AVG(score) >= 85`",
            "`ORDER BY AVG(score) >= 85`",
            "`VALUES AVG(score) >= 85`",
        ],
        "answer": "A",
        "explanation": "正确思路：`WHERE` 在分组（`GROUP BY`）之前过滤原始行，不能直接使用聚合函数 `AVG()`；`HAVING` 在分组聚合之后对每个分组的结果进行筛选。\n\n易错点：在 `WHERE` 子句中直接写 `AVG(score) >= 85` 会触发 SQL 语法报错。",
        "concepts": ["GROUP BY 与 HAVING", "数据库"],
        "difficulty": 0.4,
    },
    {
        "stem": "阅读下方 Python 函数，连续调用 `append_item(1)` 和 `append_item(2)` 后，第二次调用的返回值是 ____。\n```python\ndef append_item(x, bucket=[]):\n    bucket.append(x)\n    return bucket\n```",
        "qtype": "blank",
        "options": [],
        "answer": "[1, 2] 或 [1,2]",
        "explanation": "正确思路：Python 函数的默认参数在函数定义时只求值一次，因此所有未传 `bucket` 的调用都会共享同一个可变列表对象，第二次调用后变为 `[1, 2]`。\n\n```python\ndef append_item_safe(x, bucket=None):\n    if bucket is None:\n        bucket = []\n    bucket.append(x)\n    return bucket\n```\n\n易错点：不要用可变对象（`[]` 或 `{}`）直接作为默认参数，应改用 `None` 在函数体内初始化。",
        "concepts": ["Python 可变默认参数", "Python 编程"],
        "difficulty": 0.45,
    },
]

FOUNDATION_QUESTION_BANKS: list[dict] = [
    {
        "id": "digital_embedded",
        "title": "数字逻辑与嵌入式基础题库",
        "category": "电子与嵌入式",
        "description": "涵盖格雷码、卡诺图化简、锁存器与触发器、STM32 GPIO、NVIC 中断与 SPI 总线经典真题。",
        "items": _STARTER_EMBEDDED,
    },
    {
        "id": "ds_algo",
        "title": "数据结构与算法核心题库",
        "category": "计算机与编程",
        "description": "涵盖层序遍历 BFS 队列、完全二叉树高度、前中后序还原、邻接表复杂度与二分查找边界。",
        "items": _STARTER_CS,
    },
    {
        "id": "os_network",
        "title": "操作系统与计算机网络题库",
        "category": "计算机系统",
        "description": "涵盖虚拟内存 Belady 异常、FIFO 缺页中断计算、进程线程资源模型与 TCP 三次握手序号。",
        "items": _STARTER_OS_NET,
    },
    {
        "id": "math_calculus",
        "title": "高等数学与微积分基础题库",
        "category": "数学基础",
        "description": "涵盖重要极限配凑、乘积求导法则、对称区间奇偶定积分与傅里叶级数三角正交性。",
        "items": _STARTER_MATH,
    },
    {
        "id": "python_sql",
        "title": "Python 编程与 SQL 数据查询题库",
        "category": "编程与数据",
        "description": "涵盖双端队列 deque、函数可变默认参数避坑、SQL 排序分页 LIMIT 与 GROUP BY HAVING 聚合。",
        "items": _STARTER_PYTHON_SQL,
    },
]


def list_question_banks() -> list[dict]:
    """列出内置多学科基础题库目录及当前安装状态（不限制用户专业，可自由选学任意学科）。"""
    existing_names = {s["name"]: s for s in list_sets()}
    out = []
    for b in FOUNDATION_QUESTION_BANKS:
        matched = existing_names.get(b["title"])
        out.append({
            "id": b["id"],
            "title": b["title"],
            "category": b["category"],
            "description": b["description"],
            "question_count": len(b["items"]),
            "installed": bool(matched),
            "set_id": matched["id"] if matched else None,
        })
    return out


def install_question_bank(bank_id: str | None = None) -> list[dict]:
    """导入指定学科（或全部 'all'）内置基础题库，自动按题干去重。"""
    targets = (
        FOUNDATION_QUESTION_BANKS
        if not bank_id or bank_id == "all"
        else [b for b in FOUNDATION_QUESTION_BANKS if b["id"] == bank_id]
    )
    if not targets:
        raise NotFound("ERR_LEARN_BANK_NOT_FOUND", params={"bank_id": str(bank_id)})
    installed_sets: list[dict] = []
    for b in targets:
        qset = _find_or_create_set(b["title"], b["category"], b["description"])
        cur_qs = list_questions(set_id=qset["id"])
        existing_stems = {q["stem"].strip() for q in cur_qs}
        for it in b["items"]:
            if it["stem"].strip() in existing_stems:
                continue
            add_question(
                qset["id"],
                it["stem"],
                it["qtype"],
                it.get("options") or [],
                it["answer"],
                it["explanation"],
                it.get("concepts") or [b["category"]],
                float(it.get("difficulty", 0.45)),
                source=b["title"],
            )
        installed_sets.append(get_set(qset["id"]))
    return installed_sets


def _pick_starter_pack(stage: str = "", major: str = "") -> tuple[str, list[dict]]:
    text = f"{stage} {major}".lower()
    if any(k in text for k in ("电子", "嵌入式", "数字电路", "自动化", "通信", "电气", "单片机", "硬件", "stm32")):
        return (
            f"专业起步题包 · {major or '电子与嵌入式'}",
            _STARTER_EMBEDDED + _STARTER_CS[:1],
        )
    if any(k in text for k in ("计算机", "软件", "编程", "算法", "人工智能", "ai", "信息学", "数据")):
        return (
            f"专业起步题包 · {major or '计算机与软件'}",
            _STARTER_CS + _STARTER_MATH[:1],
        )
    return (
        f"学科起步题包 · {major or stage or '核心基础'}",
        _STARTER_MATH + _STARTER_CS[:1],
    )


def ensure_starter_set(stage: str = "", major: str = "", force: bool = False) -> dict | None:
    """当题库为空（或 force=True）时，按学段与专业自动创建起步题包，避免空态死胡同。"""
    existing = list_sets()
    if existing and not force:
        return existing[0]
    name, items = _pick_starter_pack(stage, major)
    qset = _find_or_create_set(name, "starter", f"根据「{stage} {major}」自动推荐的起步检测题包")
    cur_qs = list_questions(set_id=qset["id"])
    existing_stems = {q["stem"] for q in cur_qs}
    for it in items:
        if it["stem"] in existing_stems:
            continue
        add_question(
            qset["id"],
            it["stem"],
            it["qtype"],
            it.get("options") or [],
            it["answer"],
            it["explanation"],
            it.get("concepts") or [major or "基础"],
            float(it.get("difficulty", 0.45)),
            source="起步题包",
        )
    return get_set(qset["id"])


def save_chat_quiz(
    stem: str,
    *,
    qtype: str = "choice",
    options: list[str] | None = None,
    answer: str = "",
    explanation: str = "",
    concept: str = "",
    user_answer: str = "",
    correct: bool | None = None,
    session_id: str | None = None,
    add_to_wrong: bool = False,
) -> dict:
    """将对话中的随堂检测题一键收入题库（及错题本）。"""
    stem = (stem or "").strip()
    if not stem:
        raise DomainValueError("ERR_LEARN_QUESTION_STEM_EMPTY")
    if session_id:
        from ..harness import sessions as _hsess_q
        if _hsess_q.is_incognito_session(session_id):
            return {
                "question": {
                    "id": None,
                    "stem": stem,
                    "qtype": qtype if qtype in QTYPES else ("choice" if options else "blank"),
                    "options": options or [],
                    "answer": answer,
                    "explanation": explanation,
                },
                "set": None,
                "wrong_book": None,
                "incognito": True,
                "skipped": True,
            }
    qset = _find_or_create_set("对话随堂题库", "chat", "从 AI 对话随堂检测中一键收藏与收录的题目")
    # 按题干去重
    existing = next((q for q in list_questions(set_id=qset["id"]) if q["stem"].strip() == stem), None)
    if existing:
        q = existing
    else:
        concepts = [concept.strip()] if concept and concept.strip() else []
        q = add_question(
            qset["id"],
            stem,
            qtype if qtype in QTYPES else ("choice" if options else "blank"),
            options or [],
            answer,
            explanation,
            concepts,
            0.5,
            source="对话随堂",
        )
    wb = None
    if add_to_wrong or correct is False:
        wb = _wb_upsert_wrong(q, "概念不清")
        db.insert("attempts", {
            "id": db.new_id(),
            "question_id": q["id"],
            "session_id": session_id,
            "answer": user_answer or "",
            "correct": 0,
            "score": 0.0,
            "feedback": "随堂检测收入错题本",
            "cause": "概念不清",
            "created": db.now(),
        })
    elif correct is True and user_answer:
        db.insert("attempts", {
            "id": db.new_id(),
            "question_id": q["id"],
            "session_id": session_id,
            "answer": user_answer,
            "correct": 1,
            "score": 1.0,
            "feedback": "随堂检测答对并入库",
            "cause": None,
            "created": db.now(),
        })
    return {"question": q, "set": get_set(qset["id"]), "wrong_book": wb}


__all__ = ["create_set", "get_set", "list_sets", "delete_set", "add_question", "list_questions", "get_question",
           "update_question", "delete_question", "import_questions", "import_questions_detailed", "generate_questions", "search_classic",
           "grade", "wrong_book", "analyze_wrong", "pick_interleave", "answers_equivalent",
           "ensure_starter_set", "save_chat_quiz", "list_question_banks", "install_question_bank",
           "FOUNDATION_QUESTION_BANKS", "QTYPES", "CAUSES"]
