"""知识网核心：概念 / 关系存储与图算法（SPEC §3）。

数据表：`concepts`、`concept_links`（见 db.SCHEMA）。

关系方向约定（与《记忆与上下文方案》§4.4 紧凑格式一致）：
- `prereq`：src 是 dst 的前置知识（「欧拉公式→前置→傅里叶级数」）。
- `extend`：dst 是 src 的拓展 / 深化（学 dst 之前应先学 src）。
- `part`：src 是 dst 的组成部分；`apply`：src 应用于 dst；`idea`：src（思想）体现于 dst。
- `similar` / `contrast` / `cross`：对称关系，存储方向无意义。

时序语义：关系失效时只设置 `valid_to`，不删除；所有图算法只使用 `valid_to IS NULL` 的有效关系。
拒绝（confirm_link ok=False）则物理删除。
"""
from __future__ import annotations

import hashlib
import heapq
import logging
import math
import re
import sqlite3
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Iterable

import numpy as np

from .. import accel, config, db
from ..errors import DomainValueError
from ..util import cosine, from_blob, to_blob
from . import subjects

log = logging.getLogger("kw.graph")

# ------------------------------------------------------------------ 常量
LINK_TYPES: list[str] = ["prereq", "extend", "similar", "contrast", "apply", "cross", "idea", "part"]
STATUSES: list[str] = ["new", "learning", "review", "mastered", "idea"]
KINDS: list[str] = ["concept", "idea"]

#: 关系类型中文名（紧凑序列化 / 前端展示）
LINK_LABELS: dict[str, str] = {
    "prereq": "前置", "extend": "拓展", "similar": "相似", "contrast": "对比",
    "apply": "应用", "cross": "跨科", "idea": "思想", "part": "组成",
}
#: 对称关系（紧凑格式用 `A~相似~B`，去重时双向视为同一条）
SYMMETRIC_TYPES: set[str] = {"similar", "contrast", "cross"}

#: PPR / 社区检测的默认边权（prereq/similar 高、idea 中）
TYPE_WEIGHTS: dict[str, float] = {
    "prereq": 1.0, "similar": 0.9, "part": 0.8, "extend": 0.7,
    "contrast": 0.6, "apply": 0.6, "cross": 0.6, "idea": 0.5,
}
UNCONFIRMED_FACTOR = 0.5        # 未确认关系的边权折扣
DEDUP_SIM_THRESHOLD = 0.92      # 嵌入相似度 ≥ 此值且同学科视为同一概念
INSIGHT_MIN_SIM = 0.35          # 跨学科洞察的最低相似度
MASTERED_AT = 0.8               # 掌握度 ≥ 此值视为已掌握
AUTO_PASSIVE_CAP = 0.72         # 被动浏览/单边无验证掌握度封顶上限
WRONG_DEBT_CAP = 0.45           # 错题债务温和回调基准上限
STATUS_DEFAULT_MASTERY: dict[str, float] = {
    "new": 0.0,
    "idea": 0.0,
    "learning": 0.35,
    "review": 0.65,
    "mastered": 0.95,
}
MAX_HOPS = 6                    # 多跳查询上限（防止全图爆炸）
_STATUS_RANK = {"new": 0, "idea": 0, "learning": 1, "review": 2, "mastered": 3}
_CONCEPT_FIELDS = [
    "name", "subject", "kind", "summary", "aliases", "status",
    "mastery", "importance", "note_path", "source_origin",
]
_INDEPENDENT_ASSET_EVENTS = (
    "dialogue_learning",
    "dialogue_understood",
    "quiz_passed",
    "card_recalled",
    "usable_verified",
    "user_manual_mastery",
    "wrong_debt",
    "debt_cleared",
)


# ------------------------------------------------------------------ 校验 / 规范化助手
def _norm(s: str | None) -> str:
    """名称比较用的规范化：去首尾空白、合并空白、大小写折叠。"""
    return " ".join(str(s or "").split()).casefold()


def _clean_name(name: Any) -> str:
    if not isinstance(name, str) or not name.strip():
        raise DomainValueError("ERR_GRAPH_CONCEPT_NAME_EMPTY")
    name = " ".join(name.split())
    if len(name) > 200:
        raise DomainValueError("ERR_GRAPH_CONCEPT_NAME_TOO_LONG", params={"max": 200})
    return name


def _clean_subject(subject: Any) -> str | None:
    if subject is None:
        return None
    s = " ".join(str(subject).split())
    if len(s) > 100:
        raise DomainValueError("ERR_GRAPH_SUBJECT_TOO_LONG", params={"max": 100})
    return s or None


def _clean_aliases(aliases: Any) -> list[str]:
    if aliases is None:
        return []
    if isinstance(aliases, str):
        aliases = [aliases]
    if not isinstance(aliases, (list, tuple, set)):
        raise DomainValueError("ERR_GRAPH_ALIASES_NOT_LIST")
    out: list[str] = []
    seen: set[str] = set()
    for a in aliases:
        a = " ".join(str(a or "").split())
        if a and _norm(a) not in seen:
            seen.add(_norm(a))
            out.append(a[:200])
    return out


def _check_kind(kind: Any) -> str:
    if kind not in KINDS:
        raise DomainValueError("ERR_GRAPH_CONCEPT_KIND_INVALID", params={"kind": str(kind), "allowed": ", ".join(KINDS)})
    return kind


def _check_status(status: Any) -> str:
    if status not in STATUSES:
        raise DomainValueError("ERR_GRAPH_STATUS_INVALID", params={"status": str(status), "allowed": ", ".join(STATUSES)})
    return status


def _check_type(t: Any) -> str:
    if t not in LINK_TYPES:
        raise DomainValueError("ERR_GRAPH_LINK_TYPE_INVALID", params={"type": str(t), "allowed": ", ".join(LINK_TYPES)})
    return t


def _clamp01(v: Any, name: str) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise DomainValueError("ERR_GRAPH_NUMBER_REQUIRED", params={"field": name}) from None
    if math.isnan(f):
        raise DomainValueError("ERR_GRAPH_NAN_FORBIDDEN", params={"field": name})
    return min(1.0, max(0.0, f))


def _safe_note_path(p: Any) -> str | None:
    """校验笔记路径：必须是 vault 内的相对 POSIX 路径（防目录穿越）。"""
    if p is None:
        return None
    s = str(p).strip().replace("\\", "/")
    if not s:
        return None
    if "\x00" in s or s.startswith("/") or re.match(r"^[A-Za-z]:", s) or s.startswith("~"):
        raise DomainValueError("ERR_GRAPH_NOTE_PATH_INVALID", params={"path": str(p)})
    parts = [x for x in s.split("/") if x not in ("", ".")]
    if not parts or any(x == ".." for x in parts):
        raise DomainValueError("ERR_GRAPH_NOTE_PATH_TRAVERSAL", params={"path": str(p)})
    return "/".join(parts)


def _embed_text(name: str, summary: str | None) -> str:
    return f"{name}\n{summary}" if summary else name


async def _embed(texts: list[str], *, allow_cloud: bool = True) -> list[np.ndarray | None]:
    """嵌入入口（仅在配置真实嵌入模型且满足 allow_cloud 策略时计算，零 mock_embed 伪向量持久化；未配置时返回等长 None 列表）。"""
    if not texts:
        return []
    from ..rag import kb as _kb
    if not _kb.has_real_embed_model(allow_cloud=allow_cloud):
        return [None] * len(texts)
    from ..providers.registry import llm_for
    try:
        return await llm_for("embed").embed(texts)
    except Exception:  # noqa: BLE001
        log.warning("Graph concept embedding failed; falling back to NULL embedding", exc_info=True)
        return [None] * len(texts)


def _chunks(seq: list, n: int = 500) -> Iterable[list]:
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


# ------------------------------------------------------------------ 行 → dict
def _concept_row(r: dict | None) -> dict | None:
    if r is None:
        return None
    d = {k: v for k, v in r.items() if k != "embedding"}
    d["aliases"] = config.loads(r.get("aliases"), []) or []
    d["mastery"] = float(r.get("mastery") or 0.0)
    d["importance"] = float(r.get("importance") or 0.0)
    return d


def _link_row(r: dict | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    d["confirmed"] = bool(r.get("confirmed"))
    d["confidence"] = float(r.get("confidence") if r.get("confidence") is not None else 0.5)
    return d


def _is_mastered(c: dict) -> bool:
    return c.get("status") == "mastered" or float(c.get("mastery") or 0) >= MASTERED_AT


def _active_links(types: Iterable[str] | None = None) -> list[dict]:
    """全部有效关系（valid_to 为空），可按类型过滤。"""
    rows = db.q("SELECT * FROM concept_links WHERE valid_to IS NULL ORDER BY created, id")
    if types is not None:
        ts = set(types)
        rows = [r for r in rows if r["type"] in ts]
    return [_link_row(r) for r in rows]


def _concept_map() -> dict[str, dict]:
    return {r["id"]: _concept_row(r) for r in db.q("SELECT * FROM concepts")}


# ------------------------------------------------------------------ 概念查询
def get_concept(id: str) -> dict | None:
    """按 id 取概念（不含 embedding 原始向量，aliases 已解码）。"""
    if not id:
        return None
    return _concept_row(db.q1("SELECT * FROM concepts WHERE id=?", (id,)))


def find_concept(name: str, subject: str | None = None) -> dict | None:
    """按名称或别名查找概念（大小写 / 空白不敏感）。

    subject 为 None 时在全部学科中查找（优先无学科者，其次最早创建者）；
    给定 subject 时只在该学科内查找。名称精确命中优先于别名命中。
    """
    key = _norm(name)
    if not key:
        return None
    subj = _clean_subject(subject)
    raw = " ".join(str(name).split())
    pat = "%" + raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    sql = "SELECT * FROM concepts WHERE (name LIKE ? ESCAPE '\\' OR aliases LIKE ? ESCAPE '\\')"
    params: list[Any] = [pat, pat]
    if subj:
        sql += " AND subject=?"
        params.append(subj)
    rows = db.q(sql + " ORDER BY (subject IS NOT NULL), created, id", params)
    by_alias = None
    for r in rows:
        if _norm(r["name"]) == key:
            return _concept_row(r)
        if by_alias is None and any(_norm(a) == key for a in (config.loads(r.get("aliases"), []) or [])):
            by_alias = r
    return _concept_row(by_alias)


def list_concepts(subject: str | None = None, status: str | None = None) -> list[dict]:
    """列出概念，可按学科 / 状态过滤，按学科、名称排序。"""
    sql, params = "SELECT * FROM concepts WHERE 1=1", []
    if subject is not None:
        sql += " AND subject=?"
        params.append(_clean_subject(subject))
    if status is not None:
        sql += " AND status=?"
        params.append(_check_status(status))
    return [_concept_row(r) for r in db.q(sql + " ORDER BY subject, name", params)]


# ------------------------------------------------------------------ 概念写入
async def ensure_embeddings(limit: int = 500) -> int:
    """为缺少 embedding 的概念补算嵌入（名称/摘要变更后会被清空）。未配置真实嵌入模型时返回 0。"""
    rows = db.q("SELECT id, name, summary FROM concepts WHERE embedding IS NULL LIMIT ?", (int(limit),))
    if not rows:
        return 0
    vecs = await _embed([_embed_text(r["name"], r["summary"]) for r in rows])
    if not vecs or len(vecs) != len(rows) or any(v is None for v in vecs):
        return 0
    for r, v in zip(rows, vecs):
        db.update("concepts", "id", r["id"], {"embedding": to_blob(v)})
    return len(rows)


_GENERIC_OR_CONTAINER_SUBJECTS: frozenset[str] = frozenset({
    "学习笔记", "未分类", "综合学习", "综合笔记", "我的笔记", "学习梳理", "核心主线", "默认", "通用", "考研408", "408",
})


def _is_generic_or_container_subject(subj: str | None) -> bool:
    s = str(subj or "").strip()
    if not s:
        return True
    return s in _GENERIC_OR_CONTAINER_SUBJECTS or s.lower() in {"uncategorized", "general", "notes"}


def _concept_shares_note_binding(concept_row: dict, note_path: str | None) -> bool:
    if not note_path:
        return False
    if str(concept_row.get("note_path") or "").strip() == note_path:
        return True
    cid = str(concept_row.get("id") or "").strip()
    if not cid:
        return False
    hit = db.q1(
        "SELECT 1 AS hit FROM concept_notes WHERE concept_id=? AND note_path=? LIMIT 1",
        (cid, note_path),
    )
    return hit is not None


async def upsert_concept(name: str, subject: str | None = None, summary: str | None = None, *,
                         kind: str = "concept", aliases: list[str] | None = None,
                         note_path: str | None = None, status: str | None = None,
                         source_origin: str | None = None,
                         allow_cloud: bool = True,
                         defer_embed: bool = False) -> dict:
    """新建或合并概念（去重）。

    去重顺序：① 名称或任一别名命中已有概念（同学科；或已有概念无学科/属泛化容器/绑定同一篇笔记）；
    ② 嵌入相似度 ≥ 0.92 且同学科 → 视为同一概念，并把 name 加入其 aliases（`defer_embed=True` 时跳过同步嵌入，交后台补算）。
    合并时：别名取并集；summary / subject / note_path 仅在原值为空或由泛化容器升级具体学科时补充；显式给出的 status 覆盖。
    返回概念 dict，额外键 `dedup` ∈ {None, "name", "alias", "embedding"} 表示命中方式。
    """
    name = _clean_name(name)
    subj = _clean_subject(subject)
    note_path = _safe_note_path(note_path)
    if subj:
        norm_subj = subjects.normalize_subject(subj, name, note_path=note_path or "")
        if norm_subj:
            subj = norm_subj
        elif subjects.is_generic_subject(subj):
            subj = None
    kind = _check_kind(kind)
    if status is not None:
        _check_status(status)
    als = [a for a in _clean_aliases(aliases) if _norm(a) != _norm(name)]
    summary = summary.strip() if isinstance(summary, str) and summary.strip() else None

    # ① 名称 / 别名命中（避免泛化容器或同笔记概念因改科分裂出双胞胎节点）
    existing: dict | None = None
    upgrade_subject = False
    for cand in [name, *als]:
        existing = find_concept(cand, subj)
        if existing is None and subj:
            c2 = find_concept(cand, None)
            if c2 is not None:
                c2_subj = c2.get("subject")
                if not c2_subj:
                    existing = c2
                elif (
                    not _is_generic_or_container_subject(subj)
                    and (_is_generic_or_container_subject(c2_subj) or _concept_shares_note_binding(c2, note_path))
                ):
                    existing = c2
                    upgrade_subject = True
        if existing is not None:
            break
    if existing is not None:
        how = "name" if _norm(existing["name"]) == _norm(name) else "alias"
        return await _merge_into(
            existing,
            how,
            name,
            subj,
            summary,
            als,
            note_path,
            status,
            allow_cloud=allow_cloud,
            upgrade_subject=upgrade_subject,
            defer_embed=defer_embed,
        )

    # ② 嵌入相似（同学科；仅在配置了真实嵌入模型且非 defer_embed 时执行向量去重与持久化）
    vec = None
    if not defer_embed:
        vecs = await _embed([_embed_text(name, summary)], allow_cloud=allow_cloud)
        vec = vecs[0] if vecs else None
    if vec is not None:
        if subj:
            cands = db.q("SELECT * FROM concepts WHERE subject=? AND embedding IS NOT NULL", (subj,))
        else:
            cands = db.q("SELECT * FROM concepts WHERE subject IS NULL AND embedding IS NOT NULL")
        best, best_sim = None, -1.0
        for r in cands:
            rv = from_blob(r["embedding"])
            if rv is None or len(rv) != len(vec):
                continue
            sim = cosine(vec, rv)
            if sim > best_sim:
                best, best_sim = r, sim
        if best is not None and best_sim >= DEDUP_SIM_THRESHOLD:
            return await _merge_into(
                _concept_row(best), "embedding", name, subj, summary, als, note_path, status,
                allow_cloud=allow_cloud, defer_embed=defer_embed,
            )

    # ③ 新建
    cid = db.new_id()
    ts = db.now()
    origin_val = str(source_origin or ("tag" if note_path else "legacy")).strip()[:32] or "legacy"
    row = {"id": cid, "name": name, "subject": subj, "kind": kind, "summary": summary,
           "aliases": config.dumps(als), "embedding": to_blob(vec) if vec is not None else None,
           "status": status or ("idea" if kind == "idea" else "new"), "mastery": 0.0, "importance": 0.0,
           "note_path": note_path, "source_origin": origin_val, "created": ts, "updated": ts}
    try:
        db.insert("concepts", row)
    except sqlite3.IntegrityError:  # 并发下同名同学科已被插入
        hit = find_concept(name, subj)
        if hit is None:
            raise
        return {**hit, "dedup": "name"}
    if note_path:
        bind_concept_note(cid, note_path, name)
    return {**get_concept(cid), "dedup": None}


async def _merge_into(existing: dict, how: str, name: str, subj: str | None, summary: str | None,
                      aliases: list[str], note_path: str | None, status: str | None,
                      *, allow_cloud: bool = True, upgrade_subject: bool = False,
                      defer_embed: bool = False) -> dict:
    """把一次 upsert 的信息合并进已有概念。"""
    fields: dict[str, Any] = {}
    cur_aliases = list(existing.get("aliases") or [])
    new_aliases = _clean_aliases(cur_aliases + aliases + [name])
    new_aliases = [a for a in new_aliases if _norm(a) != _norm(existing["name"])]
    if new_aliases != cur_aliases:
        fields["aliases"] = config.dumps(new_aliases)
    if summary and not existing.get("summary"):
        fields["summary"] = summary
    if subj and (not existing.get("subject") or (upgrade_subject and subj != existing.get("subject"))):
        fields["subject"] = subj
    if note_path and not existing.get("note_path"):
        fields["note_path"] = note_path
    if status and status != existing.get("status"):
        fields["status"] = status
    if "summary" in fields:
        if defer_embed:
            fields["embedding"] = None
        else:
            vecs = await _embed([_embed_text(existing["name"], fields["summary"])], allow_cloud=allow_cloud)
            vec = vecs[0] if vecs else None
            fields["embedding"] = to_blob(vec) if vec is not None else None
    if fields:
        fields["updated"] = db.now()
        try:
            db.update("concepts", "id", existing["id"], fields)
        except sqlite3.IntegrityError:
            fields.pop("subject", None)  # 补学科导致唯一键冲突时放弃补学科
            db.update("concepts", "id", existing["id"], fields)
    return {**get_concept(existing["id"]), "dedup": how}


def update_concept(id: str, fields: dict) -> dict:
    """更新概念字段（白名单：name subject kind summary aliases status mastery importance note_path）。

    名称或摘要变化时清空 embedding，由 `ensure_embeddings()` 惰性补算。
    概念不存在或字段非法时抛 ValueError。
    """
    cur = get_concept(id)
    if cur is None:
        raise DomainValueError("ERR_GRAPH_CONCEPT_NOT_FOUND", status_code=404, params={"id": id})
    if not isinstance(fields, dict):
        raise DomainValueError("ERR_GRAPH_FIELDS_NOT_DICT")
    unknown = set(fields) - set(_CONCEPT_FIELDS)
    if unknown:
        raise DomainValueError("ERR_GRAPH_FIELDS_IMMUTABLE", params={"fields": ", ".join(sorted(unknown))})
    upd: dict[str, Any] = {}
    for k, v in fields.items():
        if k == "name":
            upd["name"] = _clean_name(v)
        elif k == "subject":
            upd["subject"] = _clean_subject(v)
        elif k == "kind":
            upd["kind"] = _check_kind(v)
        elif k == "summary":
            upd["summary"] = (str(v).strip() or None) if v is not None else None
        elif k == "aliases":
            nm = upd.get("name", fields.get("name") or cur["name"])
            upd["aliases"] = config.dumps([a for a in _clean_aliases(v) if _norm(a) != _norm(nm)])
        elif k == "status":
            upd["status"] = _check_status(v)
        elif k in ("mastery", "importance"):
            upd[k] = _clamp01(v, k)
        elif k == "note_path":
            upd["note_path"] = _safe_note_path(v)
        elif k == "source_origin":
            upd["source_origin"] = (str(v).strip()[:32] or "legacy") if v is not None else "legacy"
    if not upd:
        return cur
    if ("name" in upd and upd["name"] != cur["name"]) or ("summary" in upd and upd["summary"] != cur["summary"]):
        upd["embedding"] = None
    upd["updated"] = db.now()
    try:
        db.update("concepts", "id", id, upd)
    except sqlite3.IntegrityError:
        raise DomainValueError("ERR_GRAPH_CONCEPT_DUPLICATE", status_code=409) from None
    return get_concept(id)


def bind_concept_note(concept_id: str, note_path: str, tag_name: str = "") -> bool:
    """在 concept_notes 表中建立概念与笔记的多对多绑定，并在概念尚未有主 note_path 时补齐。"""
    clean_p = _safe_note_path(note_path)
    if not concept_id or not clean_p:
        return False
    ts = db.now()
    with db.tx():
        db.exec(
            "INSERT INTO concept_notes (concept_id, note_path, tag_name, created) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(concept_id, note_path) DO UPDATE SET tag_name = CASE WHEN excluded.tag_name != '' THEN excluded.tag_name ELSE concept_notes.tag_name END",
            (concept_id, clean_p, str(tag_name or "").strip()[:120], ts),
        )
        cur = db.q1("SELECT note_path FROM concepts WHERE id=?", (concept_id,))
        if cur is not None and not str(cur.get("note_path") or "").strip():
            db.update("concepts", "id", concept_id, {"note_path": clean_p, "updated": ts})
    return True


def unbind_concept_note(concept_id: str, note_path: str) -> None:
    """解除单条概念-笔记绑定，并同步更新主 note_path 指向剩余有效笔记或置空。"""
    clean_p = _safe_note_path(note_path) if note_path else None
    if not concept_id or not clean_p:
        return
    with db.tx():
        db.exec("DELETE FROM concept_notes WHERE concept_id=? AND note_path=?", (concept_id, clean_p))
        cur = db.q1("SELECT note_path FROM concepts WHERE id=?", (concept_id,))
        if cur is not None and str(cur.get("note_path") or "") == clean_p:
            nxt = db.q1(
                "SELECT note_path FROM concept_notes WHERE concept_id=? ORDER BY created DESC LIMIT 1",
                (concept_id,),
            )
            db.update(
                "concepts",
                "id",
                concept_id,
                {"note_path": nxt["note_path"] if nxt else None, "updated": db.now()},
            )


def get_concept_notes(concept_id: str) -> list[dict]:
    """查询某概念/Tag 下挂载的全部笔记路径与标签元信息（按时间倒序）。"""
    if not concept_id:
        return []
    rows = db.q(
        "SELECT cn.concept_id, cn.note_path, cn.tag_name, cn.created, n.title, n.mtime, n.tags, n.status "
        "FROM concept_notes cn LEFT JOIN notes n ON n.path = cn.note_path "
        "WHERE cn.concept_id=? ORDER BY COALESCE(n.mtime, 0) DESC, cn.created DESC",
        (concept_id,),
    )
    out: list[dict] = []
    for r in rows:
        out.append({
            "concept_id": r["concept_id"],
            "path": r["note_path"],
            "tag_name": r.get("tag_name") or "",
            "title": r.get("title") or str(r["note_path"]).rsplit("/", 1)[-1].removesuffix(".md"),
            "mtime": float(r.get("mtime") or 0.0),
            "tags": config.loads(r.get("tags"), []) or [],
            "status": r.get("status") or "learning",
            "created": r.get("created") or "",
        })
    return out


def get_note_concepts(note_path: str) -> list[dict]:
    """查询某篇笔记通过 Tag / 显式绑定关联的全部概念节点。"""
    clean_p = str(note_path or "").strip().replace("\\", "/")
    if not clean_p:
        return []
    rows = db.q(
        "SELECT DISTINCT c.* FROM concepts c "
        "LEFT JOIN concept_notes cn ON cn.concept_id = c.id "
        "WHERE cn.note_path = ? OR c.note_path = ? "
        "ORDER BY c.created ASC, c.id ASC",
        (clean_p, clean_p),
    )
    return [_concept_row(r) for r in rows if r]


def has_independent_learning_assets(concept_id: str) -> bool:
    """判断概念是否拥有独立于单篇笔记之外的学习资产（决定删笔记时是回收节点还是仅解绑路径）。"""
    c = get_concept(concept_id)
    if not c:
        return False
    origin = str(c.get("source_origin") or "").strip().lower()
    if origin in ("manual", "goal", "chat", "ai_goal", "ai_gap", "skeleton"):
        return True
    ph = ",".join("?" for _ in _INDEPENDENT_ASSET_EVENTS)
    ev = db.q1(
        f"SELECT 1 AS hit FROM concept_behavior_events WHERE concept_id=? AND event_type IN ({ph}) LIMIT 1",
        (concept_id, *_INDEPENDENT_ASSET_EVENTS),
    )
    if ev:
        return True
    rc = db.q1("SELECT 1 AS hit FROM review_cards WHERE kind='concept' AND ref_id=? LIMIT 1", (concept_id,))
    if rc:
        return True
    cname_key = _norm(c.get("name"))
    for gr in db.q("SELECT concepts FROM goals WHERE active=1"):
        g_list = config.loads(gr.get("concepts"), []) or []
        for item in g_list:
            s = str(item or "").strip()
            if s == concept_id or _norm(s) == cname_key:
                return True
    wrong_map = _wrong_counts([c])
    if wrong_map.get(concept_id, 0) > 0:
        return True
    return False


def list_tag_registry() -> list[dict]:
    """返回全局知识 Tag / 概念词表（含关联笔记数、学科、掌握度与别名），供笔记端自动联想与防重复造词。"""
    counts = {
        r["concept_id"]: int(r["cnt"] or 0)
        for r in db.q("SELECT concept_id, COUNT(*) AS cnt FROM concept_notes GROUP BY concept_id")
    }
    out: list[dict] = []
    for c in list_concepts():
        if c.get("kind") == "idea":
            continue
        if str(c.get("source_origin") or "") == "kb_catalog" and float(c.get("mastery") or 0) <= 0 and c.get("status") == "new":
            continue
        nc = counts.get(c["id"], 1 if c.get("note_path") else 0)
        out.append({
            "id": c["id"],
            "name": c["name"],
            "subject": c.get("subject") or "",
            "status": c.get("status") or "new",
            "mastery": float(c.get("mastery") or 0.0),
            "note_count": nc,
            "source_origin": c.get("source_origin") or "legacy",
            "aliases": c.get("aliases") or [],
        })
    out.sort(key=lambda x: (-x["note_count"], -x["mastery"], x["name"]))
    return out


def delete_concept(id: str) -> None:
    """删除概念及其全部关系、笔记绑定、行为事件与 L1 概念卡，并失效今日计划缓存。"""
    with db.tx():
        db.exec("DELETE FROM concept_links WHERE src=? OR dst=?", (id, id))
        db.exec("DELETE FROM concept_notes WHERE concept_id=?", (id,))
        db.exec("DELETE FROM concept_behavior_events WHERE concept_id=?", (id,))
        db.exec("DELETE FROM summaries WHERE level=1 AND key=?", (id,))
        db.exec("DELETE FROM concepts WHERE id=?", (id,))
    try:
        from ..learn import daily_plan
        daily_plan.invalidate_today_plan()
    except Exception:  # noqa: BLE001
        log.debug("Failed to invalidate today plan after deleting concept %s", id, exc_info=True)


def merge_concepts(keep_id: str, drop_id: str) -> dict:
    """把 drop 合并进 keep：别名并集（含 drop 名称）、掌握度/重要度取大、状态取更进阶者，
    关系改指向 keep（自环删除，重复关系合并），最后删除 drop。返回合并后的 keep。"""
    if keep_id == drop_id:
        raise DomainValueError("ERR_GRAPH_MERGE_SELF")
    keep, drop = get_concept(keep_id), get_concept(drop_id)
    if keep is None or drop is None:
        raise DomainValueError("ERR_GRAPH_MERGE_NOT_FOUND", status_code=404)
    aliases = _clean_aliases(keep["aliases"] + [drop["name"]] + drop["aliases"])
    aliases = [a for a in aliases if _norm(a) != _norm(keep["name"])]
    mastery = max(keep["mastery"], drop["mastery"])
    status = keep["status"]
    if _STATUS_RANK.get(drop["status"], 0) > _STATUS_RANK.get(status, 0):
        status = drop["status"]
    fields: dict[str, Any] = {
        "aliases": config.dumps(aliases), "mastery": mastery, "status": status,
        "importance": max(keep["importance"], drop["importance"]),
        "subject": keep["subject"] or drop["subject"],
        "note_path": keep["note_path"] or drop["note_path"],
        "updated": db.now(),
    }
    if not keep["summary"] and drop["summary"]:
        fields["summary"] = drop["summary"]
        fields["embedding"] = None
    with db.tx():
        for l in db.q("SELECT * FROM concept_links WHERE src=? OR dst=?", (drop_id, drop_id)):
            src = keep_id if l["src"] == drop_id else l["src"]
            dst = keep_id if l["dst"] == drop_id else l["dst"]
            if src == dst:
                db.exec("DELETE FROM concept_links WHERE id=?", (l["id"],))
                continue
            dup = _find_link(src, dst, l["type"], exclude_id=l["id"]) if l["valid_to"] is None else None
            if dup:
                db.update("concept_links", "id", dup["id"], {
                    "confirmed": int(bool(dup["confirmed"]) or bool(l["confirmed"])),
                    "confidence": max(dup["confidence"], float(l["confidence"] or 0)),
                    "reason": dup["reason"] or l["reason"]})
                db.exec("DELETE FROM concept_links WHERE id=?", (l["id"],))
            else:
                db.update("concept_links", "id", l["id"], {"src": src, "dst": dst})
        db.exec("UPDATE concept_behavior_events SET concept_id=? WHERE concept_id=?", (keep_id, drop_id))
        for cn in db.q("SELECT note_path, tag_name, created FROM concept_notes WHERE concept_id=?", (drop_id,)):
            db.exec(
                "INSERT OR IGNORE INTO concept_notes (concept_id, note_path, tag_name, created) VALUES (?, ?, ?, ?)",
                (keep_id, cn["note_path"], cn.get("tag_name") or "", cn.get("created") or db.now()),
            )
        db.exec("DELETE FROM concept_notes WHERE concept_id=?", (drop_id,))
        db.exec("DELETE FROM summaries WHERE level=1 AND key=?", (drop_id,))
        db.exec("DELETE FROM concepts WHERE id=?", (drop_id,))
        try:
            db.update("concepts", "id", keep_id, fields)
        except sqlite3.IntegrityError:
            fields.pop("subject", None)
            db.update("concepts", "id", keep_id, fields)
    return get_concept(keep_id)


def _ensure_behavior_events_table() -> None:
    """Deprecated compatibility no-op: concept_behavior_events is managed in app.db.MIGRATIONS."""
    db.conn()


BEHAVIOR_EVENT_TYPES = {
    "touched",             # 接触过（卡片点击/轻量查看，不抬升掌握度与状态）
    "note_viewed",         # 打开浏览概念关联笔记（无测验/费曼验证时严格封顶 <= 0.72）
    "dialogue_learning",   # 理解中
    "dialogue_understood", # 对话/费曼口述理解完成
    "quiz_passed",         # 真题测验作答通过
    "card_recalled",       # FSRS 闪卡主动提取回忆通过（good/easy）
    "note_written",        # 已写关联笔记
    "wrong_debt",          # 有欠债（练习答错温和回调）
    "debt_cleared",        # 错题清债（连续答对毕业）
    "deferred",            # 暂挂·待后验
    "usable_verified",     # 能用/稳定
    "user_manual_mastery", # 用户显式标为学会或手动调节掌握度滑块
}


def find_primary_concept_for_note(note_path: str | None, title: str = "") -> dict | None:
    """定位笔记对应的主概念：优先匹配 concept_notes 绑定中与标题一致者或最早绑定者，其次同 note_path 概念。"""
    clean_p = str(note_path or "").strip()
    title_key = _norm(title)
    if not title_key and clean_p:
        title_key = _norm(clean_p.rsplit("/", 1)[-1].removesuffix(".md"))
    if clean_p:
        rows = db.q(
            "SELECT DISTINCT c.* FROM concepts c "
            "LEFT JOIN concept_notes cn ON cn.concept_id = c.id "
            "WHERE cn.note_path = ? OR c.note_path = ? "
            "ORDER BY c.created ASC, c.id ASC",
            (clean_p, clean_p),
        )
        if rows:
            if title_key:
                for r in rows:
                    if _norm(r["name"]) == title_key:
                        return _concept_row(r)
            return _concept_row(rows[0])
    if title:
        return find_concept(title)
    return None


def _analyze_concept_events(
    c: dict,
    evs: list[dict],
    *,
    has_note_binding: bool | None = None,
) -> dict:
    """单一真相源：从按时间倒序排列的行为事件推导双轨掌握度归因、债务态与晋升资格。"""
    types = {e["event_type"] for e in evs}
    dialogue_understood = "dialogue_understood" in types
    card_recalled = "card_recalled" in types
    quiz_passed = ("quiz_passed" in types) or ("usable_verified" in types)
    active_verified = dialogue_understood or quiz_passed or card_recalled
    has_note_path = bool(str(c.get("note_path") or "").strip())
    if has_note_binding is None and not has_note_path and c.get("id"):
        try:
            has_note_binding = db.q1(
                "SELECT 1 AS hit FROM concept_notes WHERE concept_id=? LIMIT 1",
                (str(c["id"]),),
            ) is not None
        except Exception as exc:  # noqa: BLE001
            log.debug("Failed checking concept_notes binding for %s: %s", c.get("id"), exc)
            has_note_binding = False
    note_written = ("note_written" in types) or has_note_path or bool(has_note_binding)
    dual_evidence_met = active_verified and note_written

    quiz_pass_cnt = sum(1 for e in evs if e.get("event_type") in ("quiz_passed", "usable_verified"))
    card_recall_cnt = sum(1 for e in evs if e.get("event_type") == "card_recalled")
    debt_cleared_cnt = sum(1 for e in evs if e.get("event_type") == "debt_cleared")
    multi_active_verified = (
        quiz_pass_cnt >= 2
        or (quiz_pass_cnt >= 1 and card_recall_cnt >= 2)
        or card_recall_cnt >= 3
        or (dialogue_understood and (card_recall_cnt >= 1 or quiz_pass_cnt >= 1))
        or debt_cleared_cnt >= 1
    )

    latest_manual: dict | None = None
    latest_debt: dict | None = None
    has_debt = False
    debt_resolved = False
    seen_fresh_verify = False
    passed_debt_boundary = False
    for e in evs:
        et = e["event_type"]
        pl = config.loads(e.get("payload"), {}) or {}
        if not debt_resolved:
            if et in ("debt_cleared", "user_manual_mastery"):
                has_debt = False
                debt_resolved = True
            elif et == "wrong_debt":
                has_debt = True
                debt_resolved = True
        if latest_manual is None and et == "user_manual_mastery":
            latest_manual = {
                "mastery": float(pl.get("mastery")) if pl.get("mastery") is not None else float(c.get("mastery") or 0.0),
                "status": str(pl.get("status") or c.get("status") or "learning"),
                "source": str(pl.get("source") or "ui_manual"),
                "reason": str(pl.get("reason") or ""),
                "created": e.get("created") or "",
            }
        elif latest_manual is None and not passed_debt_boundary:
            if et in ("dialogue_understood", "quiz_passed", "card_recalled", "usable_verified"):
                seen_fresh_verify = True
            elif et in ("debt_cleared", "wrong_debt"):
                passed_debt_boundary = True
        if latest_debt is None and et == "wrong_debt":
            latest_debt = {
                "cause": str(pl.get("cause") or "真题答错"),
                "reason": str(pl.get("reason") or ""),
                "question_id": str(pl.get("question_id") or ""),
                "previous_mastery": pl.get("previous_mastery"),
                "was_manual": bool(pl.get("was_manual")),
                "created": e.get("created") or "",
            }

    latest_manual_is_mastered = bool(
        latest_manual is not None
        and (latest_manual["status"] == "mastered" or float(latest_manual["mastery"]) >= MASTERED_AT)
    )
    manual_superseded = bool(seen_fresh_verify and not latest_manual_is_mastered)
    manual_override_active = bool(latest_manual is not None and not has_debt and not manual_superseded)
    if latest_manual is not None:
        latest_manual["active"] = manual_override_active
    manual_mastered = bool(manual_override_active and latest_manual_is_mastered)
    can_master_auto = (dual_evidence_met or multi_active_verified) and not has_debt
    can_master = can_master_auto or manual_mastered

    missing = []
    if not active_verified:
        missing.append("dialogue_understood")
    if not note_written and not multi_active_verified:
        missing.append("note_written")

    decay_reason = (latest_debt["reason"] if (has_debt and latest_debt) else "")
    if has_debt:
        attribution_source = "wrong_debt"
        stage_label = (
            "有欠债（手标后答错待复习）"
            if (latest_debt and (latest_debt.get("was_manual") or latest_manual is not None))
            else "有欠债"
        )
    elif manual_override_active and latest_manual is not None:
        attribution_source = latest_manual["source"]
        stage_label = "已掌握（手标）" if manual_mastered else "手动标定"
    elif can_master_auto:
        attribution_source = "dual_evidence" if dual_evidence_met else "multi_verified"
        stage_label = "已掌握"
    elif "deferred" in types and not active_verified:
        attribution_source = "auto_passive"
        stage_label = "暂挂·待后验"
    elif "dialogue_learning" in types or active_verified or note_written:
        attribution_source = "auto_passive"
        stage_label = "理解中"
    elif "note_viewed" in types or "touched" in types:
        attribution_source = "auto_passive"
        stage_label = "接触过"
    else:
        attribution_source = "none"
        stage_label = "未开始"

    return {
        "dialogue_understood": dialogue_understood,
        "card_recalled": card_recalled,
        "quiz_passed": quiz_passed,
        "active_verified": active_verified,
        "note_written": note_written,
        "has_debt": has_debt,
        "can_master": can_master,
        "can_master_auto": can_master_auto,
        "manual_override": latest_manual,
        "manual_override_active": manual_override_active,
        "attribution_source": attribution_source,
        "decay_reason": decay_reason,
        "passive_cap": AUTO_PASSIVE_CAP,
        "mastered_at": MASTERED_AT,
        "missing_requirements": missing,
        "behavior_stage": stage_label,
    }


def batch_mastery_attribution(concepts: list[dict]) -> dict[str, dict]:
    """批量读取概念双轨归因摘要（复用 _analyze_concept_events，不被海量 note_viewed 冲掉关键事件）。"""
    if not concepts:
        return {}
    by_cid: dict[str, list[dict]] = defaultdict(list)
    rows = db.q(
        "SELECT concept_id, event_type, payload, created FROM concept_behavior_events "
        "WHERE event_type != 'note_viewed' ORDER BY created DESC, rowid DESC"
    )
    for r in rows:
        cid = r.get("concept_id")
        if cid:
            by_cid[cid].append(r)
    viewed_cids = {
        r["concept_id"]
        for r in db.q("SELECT DISTINCT concept_id FROM concept_behavior_events WHERE event_type = 'note_viewed'")
        if r.get("concept_id")
    }
    for cid in viewed_cids:
        by_cid[cid].append({"concept_id": cid, "event_type": "note_viewed", "payload": "{}", "created": ""})

    note_bound_cids = {
        r["concept_id"]
        for r in db.q("SELECT DISTINCT concept_id FROM concept_notes")
        if r.get("concept_id")
    }
    out: dict[str, dict] = {}
    for c in concepts:
        cid = c.get("id")
        if not cid:
            continue
        req = _analyze_concept_events(c, by_cid.get(cid) or [], has_note_binding=(cid in note_bound_cids))
        out[cid] = {
            "has_debt": req["has_debt"],
            "attribution_source": req["attribution_source"],
            "decay_reason": req["decay_reason"],
            "manual_override_active": req["manual_override_active"],
        }
    return out


def get_concept_events(concept_id: str, limit: int = 30) -> list[dict]:
    rows = db.q(
        "SELECT id, concept_id, event_type, payload, created FROM concept_behavior_events "
        "WHERE concept_id=? ORDER BY created DESC, rowid DESC LIMIT ?",
        (concept_id, int(limit)),
    )
    out = []
    for r in rows:
        out.append({**r, "payload": config.loads(r.get("payload"), {}) or {}})
    return out


def compute_mastery_requirements(concept_id: str, cur: dict | None = None) -> dict:
    """双轨掌握度需求判定：
    - 自动轨（Dual-Evidence）：需同时具备主动验证证据（dialogue_understood 或 quiz_passed/usable_verified）与关联笔记（note_written），且无错题债务；
    - 手标轨（Manual Mastery Override）：用户显式触发 user_manual_mastery 立即生效，但仍受后续 wrong_debt 温和回调约束。
    """
    c = cur or get_concept(concept_id) or {}
    evs = db.q(
        "SELECT event_type, payload, created FROM concept_behavior_events "
        "WHERE concept_id=? AND event_type != 'note_viewed' ORDER BY created DESC, rowid DESC",
        (concept_id,),
    )
    nv = db.q1(
        "SELECT event_type, payload, created FROM concept_behavior_events "
        "WHERE concept_id=? AND event_type = 'note_viewed' ORDER BY created DESC, rowid DESC LIMIT 1",
        (concept_id,),
    )
    if nv:
        evs.append(nv)
    return _analyze_concept_events(c, evs)


def _apply_mastery_transition(
    et: str,
    cur_m: float,
    cur_st: str,
    req: dict,
    *,
    manual_m: float | None = None,
    manual_st: str | None = None,
) -> tuple[float, str]:
    """单一掌握度状态转移函数（实时记账与同步事件重放共用，确保双端零漂移）。"""
    next_m = cur_m
    next_st = cur_st

    if et == "user_manual_mastery" and manual_m is not None and manual_st is not None:
        # 显式手动标定立即生效，不受 0.72 自动上限拦截
        next_m = manual_m
        next_st = manual_st
    elif et == "wrong_debt":
        # 错题债务温和回调（对自动掌握与手标掌握均生效，不直接清零，亦不把 0 掌握度虚抬）
        if cur_m > WRONG_DEBT_CAP:
            next_m = WRONG_DEBT_CAP
        elif cur_m > 0:
            next_m = max(0.10, round(cur_m - 0.05, 3))
        else:
            next_m = 0.0
        next_st = "review"
    elif et == "debt_cleared":
        # 连续答对毕业清债：此前有手标高分则回升恢复，否则达到自动变绿条件直接回到 >= 0.80 mastered
        man = req.get("manual_override")
        if req.get("manual_override_active") and isinstance(man, dict):
            man_m = float(man.get("mastery") or 0.0)
            man_st = str(man.get("status") or "learning")
            restored_m = max(0.80, round(man_m - 0.05, 3)) if man_m >= MASTERED_AT else man_m
            next_m = max(cur_m, restored_m)
            next_st = "mastered" if (man_st == "mastered" or next_m >= MASTERED_AT) else man_st
        elif req["can_master_auto"]:
            next_m = max(cur_m, 0.80)
            next_st = "mastered"
        else:
            next_m = min(AUTO_PASSIVE_CAP, max(cur_m, 0.55))
            next_st = "learning"
    elif et == "touched":
        # 仅浏览/点击卡片记入行为日志，绝不凭空把未开始节点标成「学习中」或覆盖用户手标掌握度
        next_m = cur_m
        next_st = cur_st
    elif et == "note_viewed":
        # 被动打开/浏览概念关联笔记：严守双证据上限（<= 0.72），且绝不压低或覆写有效手标掌握度
        if req["has_debt"] or req["manual_override_active"] or cur_st == "mastered" or req["can_master"]:
            next_m = cur_m
            next_st = cur_st
        else:
            next_m = min(AUTO_PASSIVE_CAP, round(cur_m + 0.08, 3)) if cur_m < AUTO_PASSIVE_CAP else AUTO_PASSIVE_CAP
            next_st = "review" if cur_st == "review" else "learning"
    elif et == "deferred":
        if req["manual_override_active"]:
            next_m = cur_m
            next_st = cur_st
        else:
            next_st = "review" if (cur_m > 0 or cur_st == "review") else "learning"
            next_m = min(cur_m, AUTO_PASSIVE_CAP)
    elif et == "dialogue_learning":
        if req["manual_override_active"]:
            next_m = cur_m
            next_st = cur_st
        else:
            next_m = min(AUTO_PASSIVE_CAP, max(cur_m, 0.15))
            if next_st == "new":
                next_st = "learning"
    elif req["has_debt"]:
        # 存在未解除错题债务时，答对单次/回忆通过但尚未毕业保持待巩固态，不提前标为已掌握
        if et in ("quiz_passed", "card_recalled"):
            next_m = min(0.65, max(cur_m, round(cur_m + 0.06, 3)))
        else:
            next_m = min(cur_m, WRONG_DEBT_CAP)
        next_st = "review"
    elif et in ("dialogue_understood", "note_written", "quiz_passed", "card_recalled", "usable_verified"):
        if req["manual_override_active"]:
            # 手标仍生效时（如用户手标为学会或手标调低后编辑笔记）保留手标状态，不擅自回弹
            next_m = cur_m
            next_st = cur_st
        elif req["can_master_auto"]:
            next_m = max(cur_m, 0.9 if et == "usable_verified" else 0.85)
            next_st = "mastered"
        elif cur_st == "mastered":
            next_m = max(cur_m, MASTERED_AT)
            next_st = "mastered"
        else:
            # 单边完成封顶 0.72，必须同时具备主动验证与关联笔记才能自动进入 mastered
            base = (
                0.62
                if et in ("dialogue_understood", "note_written", "usable_verified")
                else min(AUTO_PASSIVE_CAP, round(cur_m + (0.08 if et == "card_recalled" else 0.12), 3))
            )
            next_m = min(AUTO_PASSIVE_CAP, max(cur_m, base))
            next_st = "learning"

    return round(next_m, 3), next_st


def recompute_concept_mastery(concept_id: str) -> dict | None:
    """按完整概念行为事件流（UTC 升序 + id 确定性断平）重算双轨掌握度与状态（唯一重放入口）。"""
    concept = get_concept(concept_id)
    if not concept:
        return None
    rows = db.q(
        "SELECT id, concept_id, event_type, payload, created FROM concept_behavior_events WHERE concept_id=?",
        (concept_id,),
    )
    if not rows:
        return concept

    epoch0 = datetime(1970, 1, 1, tzinfo=timezone.utc)
    ordered: list[tuple[datetime, str, dict]] = []
    for r in rows:
        dt = config.parse_utc_dt(r.get("created")) or epoch0
        ordered.append((dt, str(r.get("id") or ""), r))
    ordered.sort(key=lambda x: (x[0], x[1]))

    cur_m = 0.0
    cur_st = "idea" if concept.get("kind") == "idea" else "new"
    seen_desc: list[dict] = []
    note_path = concept.get("note_path")

    for _dt, _eid, ev in ordered:
        et = str(ev.get("event_type") or "").strip().lower()
        pl = config.loads(ev.get("payload"), {}) or {}
        if et == "note_written" and pl.get("note_path") and not note_path:
            note_path = str(pl["note_path"]).strip()
        seen_desc.insert(0, ev)
        snap = {**concept, "mastery": cur_m, "status": cur_st, "note_path": note_path}
        req = _analyze_concept_events(snap, seen_desc)

        manual_m: float | None = None
        manual_st: str | None = None
        if et == "user_manual_mastery":
            raw_st = str(pl.get("status") or "").strip()
            manual_st = raw_st if raw_st in STATUSES else None
            if pl.get("mastery") is not None:
                manual_m = round(max(0.0, min(1.0, float(pl["mastery"]))), 3)
            elif manual_st is not None:
                manual_m = STATUS_DEFAULT_MASTERY[manual_st]
            else:
                manual_m = STATUS_DEFAULT_MASTERY["mastered"]
            if manual_st is None:
                if manual_m >= MASTERED_AT:
                    manual_st = "mastered"
                elif manual_m > 0:
                    manual_st = "learning"
                else:
                    manual_st = "idea" if cur_st == "idea" else "new"

        cur_m, cur_st = _apply_mastery_transition(
            et, cur_m, cur_st, req, manual_m=manual_m, manual_st=manual_st,
        )

    upd: dict[str, Any] = {"mastery": round(cur_m, 3), "status": cur_st, "updated": db.now()}
    if note_path and not concept.get("note_path"):
        upd["note_path"] = note_path
    db.update("concepts", "id", concept_id, upd)
    return get_concept(concept_id)


def record_concept_event(concept_id: str, event_type: str, payload: dict | None = None) -> dict:
    """记录知识点行为事件并依据双轨规则确定性演进状态（唯一掌握度写入口）。"""
    et = str(event_type or "").strip().lower()
    if et not in BEHAVIOR_EVENT_TYPES:
        raise DomainValueError("ERR_GRAPH_EVENT_TYPE_INVALID", params={"event_type": et})
    pl = dict(payload) if isinstance(payload, dict) else {}

    with db.tx():
        cur = get_concept(concept_id)
        if cur is None:
            raise DomainValueError("ERR_GRAPH_CONCEPT_NOT_FOUND", status_code=404, params={"id": concept_id})

        # 若携带关联笔记路径，校验并同步绑定 concept_notes 与 note_path
        np_val = str(pl.get("note_path") or "").strip()
        if et == "note_written" and np_val:
            safe_np = _safe_note_path(np_val)
            if safe_np:
                db.exec(
                    "INSERT OR IGNORE INTO concept_notes (concept_id, note_path, tag_name, created) VALUES (?, ?, ?, ?)",
                    (concept_id, safe_np, str(cur.get("name") or "")[:120], db.now()),
                )
                if not cur.get("note_path"):
                    db.update("concepts", "id", concept_id, {"note_path": safe_np, "updated": db.now()})
                    cur = get_concept(concept_id) or cur

        cur_m = float(cur.get("mastery") or 0.0)
        cur_st = cur.get("status") or "new"
        before_req = compute_mastery_requirements(concept_id, cur) if et == "wrong_debt" else None
        manual_m: float | None = None
        manual_st: str | None = None
        if et == "user_manual_mastery":
            raw_st = pl.get("status")
            if raw_st is not None and str(raw_st).strip():
                manual_st = _check_status(str(raw_st).strip())
            if pl.get("mastery") is not None:
                manual_m = round(_clamp01(pl["mastery"], "mastery"), 3)
            elif manual_st is not None:
                manual_m = STATUS_DEFAULT_MASTERY[manual_st]
            else:
                manual_m = STATUS_DEFAULT_MASTERY["mastered"]
            if manual_st is None:
                if manual_m >= MASTERED_AT:
                    manual_st = "mastered"
                elif manual_m > 0:
                    manual_st = "learning"
                else:
                    manual_st = "idea" if cur_st == "idea" else "new"
            pl["mastery"] = manual_m
            pl["status"] = manual_st
            pl["source"] = str(pl.get("source") or "ui_manual").strip() or "ui_manual"
            if not str(pl.get("reason") or "").strip():
                pl["reason"] = "用户显式标为学会" if manual_st == "mastered" else "用户手动调整掌握度"
        elif et == "wrong_debt":
            cause_txt = str(pl.get("cause") or "真题答错").strip()
            grad_streak = int(pl.get("graduate_streak") or 3)
            was_man = bool((before_req or {}).get("manual_override_active")) or bool(pl.get("was_manual"))
            pl.setdefault("previous_mastery", round(cur_m, 3))
            pl.setdefault("previous_status", cur_st)
            pl["was_manual"] = was_man
            pl.setdefault("source", "exercise_wrong")
            if not str(pl.get("reason") or "").strip():
                if was_man or cur_st == "mastered":
                    pl["reason"] = (
                        f"练习答错关联真题（错因：{cause_txt}），已温和回调掌握度至待巩固；"
                        f"连续答对 {grad_streak} 次毕业后自动解除错题债务，亦可再次手动覆盖"
                    )
                else:
                    pl["reason"] = (
                        f"练习答错关联真题（错因：{cause_txt}），已记入错题债务并回调至待巩固；"
                        f"连续答对 {grad_streak} 次毕业后自动解除"
                    )

        ev_row = {
            "id": db.new_id(),
            "concept_id": concept_id,
            "event_type": et,
            "payload": config.dumps(pl),
            "created": db.now(),
        }
        db.insert("concept_behavior_events", ev_row)

        req = compute_mastery_requirements(concept_id, cur)
        next_m, next_st = _apply_mastery_transition(
            et, cur_m, cur_st, req, manual_m=manual_m, manual_st=manual_st,
        )

        db.update("concepts", "id", concept_id, {"mastery": round(next_m, 3), "status": next_st, "updated": db.now()})
        updated = get_concept(concept_id) or cur
    return {**updated, "event": ev_row, "mastery_requirements": req}


def record_event_by_name(concept_name: str, event_type: str, payload: dict | None = None) -> dict | None:
    """按概念名或标题模糊匹配记录行为事件（用于笔记保存/对话梳理自动回写）。"""
    clean = str(concept_name or "").strip()
    if not clean:
        return None
    hit = find_concept(clean)
    if not hit:
        # 去除常见后缀（如「· 理解梳理」）后再试
        short = re.split(r"[·\-—|：:]", clean)[0].strip()
        if short and short != clean:
            hit = find_concept(short)
    if not hit:
        return None
    return record_concept_event(hit["id"], event_type, payload)


def set_mastery(concept_id: str, mastery: float, status: str | None = None, *, enforce_requirements: bool = False) -> dict:
    """测试/演示种子专用掌握度写入工具（生产业务路径须一律走 record_concept_event，严禁绕过双轨账本）。"""
    cur = get_concept(concept_id)
    if cur is None:
        raise DomainValueError("ERR_GRAPH_CONCEPT_NOT_FOUND", status_code=404, params={"id": concept_id})
    m = _clamp01(mastery, "mastery")
    if status is not None:
        st = _check_status(status)
    elif m >= MASTERED_AT:
        st = "mastered"
    elif m > 0:
        st = "learning"
    else:
        st = "idea" if cur["status"] == "idea" else "new"

    req = compute_mastery_requirements(concept_id, cur)
    blocked = False
    if enforce_requirements and st == "mastered" and not req["can_master"]:
        # 可选双证据拦截：缺少「对话理解完成」或「已写关联笔记」不得直接进入 mastered
        blocked = True
        st = "review" if req["has_debt"] else "learning"
        m = min(m, 0.72)

    db.update("concepts", "id", concept_id, {"mastery": m, "status": st, "updated": db.now()})
    updated = get_concept(concept_id) or cur
    return {**updated, "mastery_blocked": blocked, "mastery_requirements": req}


# ------------------------------------------------------------------ 关系
def get_link(id: str) -> dict | None:
    return _link_row(db.q1("SELECT * FROM concept_links WHERE id=?", (id,)))


def _find_link(src: str, dst: str, type: str, exclude_id: str | None = None) -> dict | None:
    """查找有效的同 src/dst/type 关系（对称类型双向匹配）。"""
    rows = db.q("SELECT * FROM concept_links WHERE type=? AND valid_to IS NULL AND "
                "((src=? AND dst=?) OR (? AND src=? AND dst=?)) ORDER BY created",
                (type, src, dst, int(type in SYMMETRIC_TYPES), dst, src))
    for r in rows:
        if r["id"] != exclude_id:
            return _link_row(r)
    return None


def would_create_prereq_cycle(
    src_id: str,
    dst_id: str,
    *,
    extra_edges: list[tuple[str, str]] | None = None,
    removed_edges: set[tuple[str, str]] | None = None,
) -> bool:
    """DAG 无环校验（唯一真值）：判断新增 prereq 边 `src_id -> dst_id` 后是否出现有向环。"""
    if not src_id or not dst_id or src_id == dst_id:
        return True
    removed = removed_edges or set()
    adj: dict[str, list[str]] = defaultdict(list)
    for lk in db.q("SELECT src, dst FROM concept_links WHERE type='prereq' AND valid_to IS NULL"):
        u, v = str(lk.get("src") or ""), str(lk.get("dst") or "")
        if u and v and (u, v) not in removed:
            adj[u].append(v)
    for u, v in extra_edges or []:
        if u and v and (u, v) not in removed:
            adj[u].append(v)

    stack = [dst_id]
    seen = {dst_id}
    while stack:
        cur = stack.pop()
        if cur == src_id:
            return True
        for nxt in adj.get(cur, ()):
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return False


def add_link(src: str, dst: str, type: str, reason: str = "", confirmed: bool = False,
             origin: str = "ai", confidence: float = 0.5) -> dict:
    """添加关系；同 src/dst/type 的有效关系已存在则更新；对新 prereq 边强制执行 DAG 无环硬不变量。"""
    _check_type(type)
    if not src or not dst or src == dst:
        raise DomainValueError("ERR_GRAPH_LINK_SELF_OR_EMPTY")
    if get_concept(src) is None or get_concept(dst) is None:
        raise DomainValueError("ERR_GRAPH_LINK_ENDPOINT_MISSING", status_code=404)
    conf = _clamp01(confidence, "confidence")
    reason = (reason or "").strip()
    origin = (origin or "ai").strip()[:20] or "ai"
    old = _find_link(src, dst, type)
    if old:
        upd: dict[str, Any] = {"confidence": max(conf, old["confidence"]),
                               "confirmed": int(old["confirmed"] or bool(confirmed))}
        if reason:
            upd["reason"] = reason
        if origin == "user":
            upd["origin"] = "user"
        db.update("concept_links", "id", old["id"], upd)
        return get_link(old["id"])
    if type == "prereq" and would_create_prereq_cycle(src, dst):
        raise DomainValueError("ERR_GRAPH_PREREQ_CYCLE", params={"src": src, "dst": dst})
    lid = db.new_id()
    ts = db.now()
    db.insert("concept_links", {"id": lid, "src": src, "dst": dst, "type": type, "reason": reason,
                                "confirmed": int(bool(confirmed)), "origin": origin, "confidence": conf,
                                "valid_from": ts, "valid_to": None, "created": ts})
    return get_link(lid)


def confirm_link(id: str, ok: bool) -> dict | None:
    """确认（confirmed=1）或拒绝（删除）关系。确认返回关系，拒绝返回 None；不存在抛 ValueError。"""
    if get_link(id) is None:
        raise DomainValueError("ERR_GRAPH_LINK_NOT_FOUND", status_code=404, params={"id": id})
    if ok:
        db.update("concept_links", "id", id, {"confirmed": 1})
        return get_link(id)
    db.exec("DELETE FROM concept_links WHERE id=?", (id,))
    return None


def delete_link(id: str) -> None:
    db.exec("DELETE FROM concept_links WHERE id=?", (id,))


def list_links(concept_id: str | None = None, confirmed: bool | None = None) -> list[dict]:
    """列出有效关系（不含已失效的历史关系）。"""
    sql, params = "SELECT * FROM concept_links WHERE valid_to IS NULL", []
    if concept_id:
        sql += " AND (src=? OR dst=?)"
        params += [concept_id, concept_id]
    if confirmed is not None:
        sql += " AND confirmed=?"
        params.append(int(bool(confirmed)))
    return [_link_row(r) for r in db.q(sql + " ORDER BY created, id", params)]


def link_history(concept_id: str) -> list[dict]:
    """含已失效关系的完整时序历史。"""
    return [_link_row(r) for r in db.q(
        "SELECT * FROM concept_links WHERE src=? OR dst=? ORDER BY valid_from, created", (concept_id, concept_id))]


def invalidate_link(id: str) -> dict:
    """使关系失效（设置 valid_to = 现在），保留历史。"""
    l = get_link(id)
    if l is None:
        raise DomainValueError("ERR_GRAPH_LINK_NOT_FOUND", status_code=404, params={"id": id})
    if l["valid_to"] is None:
        db.update("concept_links", "id", id, {"valid_to": db.now()})
    return get_link(id)


# ------------------------------------------------------------------ 邻居
def neighbors(concept_id: str, types: list[str] | None = None, hops: int = 1) -> list[dict]:
    """多跳邻居（无向 BFS）。返回 [{concept, link, hops, via, direction}]：
    link 为到达该节点时经过的关系，via 为上一跳节点，direction 为 out（via→节点）/ in。"""
    if get_concept(concept_id) is None:
        raise DomainValueError("ERR_GRAPH_CONCEPT_NOT_FOUND", status_code=404, params={"id": concept_id})
    hops = int(hops)
    if hops < 1:
        raise DomainValueError("ERR_GRAPH_HOPS_MIN", params={"min": 1})
    hops = min(hops, MAX_HOPS)
    tset = set(_check_type(t) for t in types) if types else None
    seen = {concept_id}
    frontier = [concept_id]
    out: list[dict] = []
    for h in range(1, hops + 1):
        if not frontier:
            break
        found: list[tuple[str, dict, str, str]] = []
        for part in _chunks(sorted(frontier)):
            ph = ",".join("?" * len(part))
            rows = db.q(f"SELECT * FROM concept_links WHERE valid_to IS NULL AND (src IN ({ph}) OR dst IN ({ph}))"
                        f" ORDER BY created, id", [*part, *part])
            fset = set(part)
            for r in rows:
                if tset is not None and r["type"] not in tset:
                    continue
                for a, b, direction in ((r["src"], r["dst"], "out"), (r["dst"], r["src"], "in")):
                    if a in fset and b not in seen:
                        found.append((b, _link_row(r), a, direction))
        # 同一节点多条入边时取权重最高的那条
        best: dict[str, tuple[str, dict, str, str]] = {}
        for item in found:
            nid, link = item[0], item[1]
            w = TYPE_WEIGHTS[link["type"]] * (1 if link["confirmed"] else UNCONFIRMED_FACTOR)
            if nid not in best:
                best[nid] = item
            else:
                ol = best[nid][1]
                if w > TYPE_WEIGHTS[ol["type"]] * (1 if ol["confirmed"] else UNCONFIRMED_FACTOR):
                    best[nid] = item
        nxt = []
        level = []
        for nid, (_, link, via, direction) in best.items():
            c = get_concept(nid)
            if c is None:
                continue
            seen.add(nid)
            nxt.append(nid)
            level.append({"concept": c, "link": link, "hops": h, "via": via, "direction": direction})
        level.sort(key=lambda e: (-TYPE_WEIGHTS[e["link"]["type"]], e["concept"]["name"]))
        out.extend(level)
        frontier = nxt
    return out


# ------------------------------------------------------------------ PageRank
def _edge_weight(link: dict, weights: dict[str, float]) -> float:
    return weights.get(link["type"], 0.0) * (1.0 if link["confirmed"] else UNCONFIRMED_FACTOR)


def _pagerank(seed: dict[str, float], alpha: float, weights: dict[str, float],
              concepts: dict[str, dict] | None = None, mastery_mod: bool = True) -> dict[str, float]:
    """带重启的随机游走（幂迭代，边表 + np.add.at，复杂度 O(E) / 轮）。

    边按无向处理；u→v 的权重 = 类型权重 × 确认系数 × 掌握度调节(v)，
    掌握度调节 = 1 - 0.5·mastery(v)：已掌握节点只需点名，相关性让给学习中/薄弱节点。
    """
    concepts = concepts if concepts is not None else _concept_map()
    ids = sorted(concepts)
    if not ids:
        return {}
    idx = {cid: i for i, cid in enumerate(ids)}
    n = len(ids)
    src_l, dst_l, w_l = [], [], []
    for l in _active_links():
        if l["src"] not in idx or l["dst"] not in idx or l["src"] == l["dst"]:
            continue
        base = _edge_weight(l, weights)
        if base <= 0:
            continue
        for a, b in ((l["src"], l["dst"]), (l["dst"], l["src"])):
            mod = (1.0 - 0.5 * concepts[b]["mastery"]) if mastery_mod else 1.0
            src_l.append(idx[a])
            dst_l.append(idx[b])
            w_l.append(base * mod)
    s = np.zeros(n)
    for cid, v in seed.items():
        if cid in idx:
            s[idx[cid]] += v
    if s.sum() <= 0:
        return {}
    s /= s.sum()
    src = np.asarray(src_l, dtype=np.int32)
    dst = np.asarray(dst_l, dtype=np.int32)
    w = np.asarray(w_l, dtype=np.float64)
    r = accel.ppr_power(n, src, dst, w, s, alpha=float(alpha), max_iter=200, tol=1e-12)
    return {ids[i]: float(r[i]) for i in range(n) if r[i] > 1e-12}


def ppr(seed_ids: list[str], k: int = 15, alpha: float = 0.15,
        weights: dict | None = None) -> list[tuple[str, float]]:
    """个性化 PageRank（HippoRAG 风格）：以种子概念为重启分布在知识网上扩散。

    alpha 为重启概率；weights 可覆盖各关系类型的边权（未给出的用 TYPE_WEIGHTS）。
    返回 [(concept_id, score)]，按分数降序，最多 k 个（含种子本身）。
    """
    if not isinstance(seed_ids, (list, tuple, set)):
        raise DomainValueError("ERR_GRAPH_SEEDS_NOT_LIST")
    k = int(k)
    if k < 1:
        raise DomainValueError("ERR_GRAPH_K_MIN", params={"min": 1})
    if not (0 < float(alpha) < 1):
        raise DomainValueError("ERR_GRAPH_ALPHA_RANGE")
    w = dict(TYPE_WEIGHTS)
    for t, v in (weights or {}).items():
        _check_type(t)
        fv = float(v)
        if fv < 0 or math.isnan(fv):
            raise DomainValueError("ERR_GRAPH_WEIGHT_NEGATIVE")
        w[t] = fv
    concepts = _concept_map()
    seeds = {sid: 1.0 for sid in seed_ids if sid in concepts}
    if not seeds:
        return []
    scores = _pagerank(seeds, float(alpha), w, concepts)
    ranked = sorted(scores.items(), key=lambda x: (-x[1], concepts[x[0]]["name"], x[0]))
    return ranked[:k]


def recompute_importance() -> int:
    """用全局 PageRank（不做掌握度调节）重算 importance，归一化到最大值 = 1。返回更新数量。"""
    concepts = _concept_map()
    if not concepts:
        return 0
    scores = _pagerank({cid: 1.0 for cid in concepts}, 0.15, TYPE_WEIGHTS, concepts, mastery_mod=False)
    mx = max(scores.values()) if scores else 0.0
    with db.tx():
        for cid in concepts:
            v = round(scores.get(cid, 0.0) / mx, 4) if mx > 0 else 0.0
            db.exec("UPDATE concepts SET importance=? WHERE id=?", (v, cid))
    return len(concepts)


# ------------------------------------------------------------------ 子图与紧凑序列化
def _wrong_counts(concepts: list[dict]) -> dict[str, int]:
    """统计各概念在错题本中未毕业错题的错误次数（只读查询，题库模块缺失时返回空）。"""
    if not concepts:
        return {}
    try:
        rows = db.q("SELECT q.concepts AS concepts, w.count AS cnt FROM wrong_book w "
                    "JOIN questions q ON q.id = w.question_id WHERE COALESCE(w.graduated, 0) = 0")
    except Exception:  # noqa: BLE001
        return {}
    keys: dict[str, str] = {}
    for c in concepts:
        keys[c["id"]] = c["id"]
        keys[_norm(c["name"])] = c["id"]
        for a in c.get("aliases") or []:
            keys.setdefault(_norm(a), c["id"])
    out: dict[str, int] = defaultdict(int)
    for r in rows:
        vals = config.loads(r["concepts"], None)
        if vals is None:
            vals = re.split(r"[,，;；\s]+", r["concepts"] or "")
        if isinstance(vals, str):
            vals = [vals]
        hit = set()
        for v in vals if isinstance(vals, list) else []:
            cid = keys.get(str(v)) or keys.get(_norm(str(v)))
            if cid and cid not in hit:
                hit.add(cid)
                out[cid] += int(r["cnt"] or 1)
    return dict(out)


def subgraph(seed_ids: list[str], k: int = 15) -> dict:
    """PPR 取前 k 个节点及其间的有效关系。节点附加 score 与 wrong（未毕业错题次数）。"""
    ranked = ppr(seed_ids, k=k)
    if not ranked:
        return {"nodes": [], "links": []}
    ids = [cid for cid, _ in ranked]
    idset = set(ids)
    nodes = []
    for cid, score in ranked:
        c = get_concept(cid)
        if c:
            c["score"] = round(score, 6)
            nodes.append(c)
    wrong = _wrong_counts(nodes)
    for c in nodes:
        c["wrong"] = wrong.get(c["id"], 0)
    links = [l for l in _active_links() if l["src"] in idset and l["dst"] in idset]
    return {"nodes": nodes, "links": links}


def _compact_name(name: str) -> str:
    return re.sub(r"\s+", "_", str(name or "").strip()) or "?"


def serialize_compact(sub: dict) -> str:
    """把子图序列化为紧凑文本（《记忆与上下文方案》§4.4），例如：

        #已掌握 三角函数 复数
        #学习中 欧拉公式(0.4) 傅里叶级数(0.2)
        #薄弱 换元积分上下限(错3)
        #待学 傅里叶变换
        #关系 欧拉公式→前置→傅里叶级数 | 泰勒展开~相似~傅里叶级数

    未确认（AI 推断）的关系在关系名后加 `?`。空分组不输出。
    """
    nodes = list((sub or {}).get("nodes") or [])
    links = list((sub or {}).get("links") or [])
    groups: dict[str, list[str]] = {"已掌握": [], "学习中": [], "薄弱": [], "待学": [], "思想": []}
    names: dict[str, str] = {}
    for c in nodes:
        nm = _compact_name(c.get("name"))
        names[c.get("id")] = nm
        m = float(c.get("mastery") or 0)
        wrong = int(c.get("wrong") or 0)
        st = c.get("status") or "new"
        if wrong > 0:
            groups["薄弱"].append(f"{nm}(错{wrong})")
        elif _is_mastered(c):
            groups["已掌握"].append(nm)
        elif st == "review" and m < 0.5:
            groups["薄弱"].append(f"{nm}({m:.1f})")
        elif st in ("learning", "review") or m > 0:
            groups["学习中"].append(f"{nm}({m:.1f})")
        elif st == "idea" or c.get("kind") == "idea":
            groups["思想"].append(nm)
        else:
            groups["待学"].append(nm)
    lines = [f"#{g} " + " ".join(items) for g, items in groups.items() if items]
    rels = []
    for l in links:
        a, b = names.get(l.get("src")), names.get(l.get("dst"))
        if not a or not b:
            continue
        label = LINK_LABELS.get(l.get("type"), l.get("type") or "关联") + ("" if l.get("confirmed") else "?")
        rels.append(f"{a}~{label}~{b}" if l.get("type") in SYMMETRIC_TYPES else f"{a}→{label}→{b}")
    if rels:
        lines.append("#关系 " + " | ".join(rels))
    return "\n".join(lines)


# ------------------------------------------------------------------ 学习路径 / ZPD
def _prereq_parents(types: tuple[str, ...] = ("prereq", "extend")) -> dict[str, set[str]]:
    """dst → {必须先学的 src}（prereq：src 是前置；extend：dst 拓展自 src）。"""
    parents: dict[str, set[str]] = defaultdict(set)
    for l in _active_links(types):
        if l["src"] != l["dst"]:
            parents[l["dst"]].add(l["src"])
    return parents


def learning_path(target_id: str) -> list[str]:
    """学习路径：沿 prereq/extend 反向回溯（遇已掌握节点停止），再拓扑排序。

    返回未掌握的前置概念 id 序列，目标概念总是最后一个（即使已掌握）。
    环路时按名称顺序打破，保证总能返回。
    """
    concepts = _concept_map()
    if target_id not in concepts:
        raise DomainValueError("ERR_GRAPH_CONCEPT_NOT_FOUND", status_code=404, params={"id": target_id})
    parents = _prereq_parents()
    need = {target_id}
    dq = deque([target_id])
    while dq:
        cur = dq.popleft()
        for p in parents.get(cur, ()):
            if p in concepts and p not in need and not _is_mastered(concepts[p]):
                need.add(p)
                dq.append(p)
    # Kahn 拓扑排序（目标之外的前置子图），同层按名称确定性排序；目标固定放最后
    pre = need - {target_id}
    indeg = {n: 0 for n in pre}
    children: dict[str, list[str]] = defaultdict(list)
    for n in pre:
        for p in parents.get(n, ()):
            if p in pre:
                indeg[n] += 1
                children[p].append(n)
    key = lambda n: (concepts[n]["name"], n)  # noqa: E731
    heap = [(key(n), n) for n in pre if indeg[n] == 0]
    heapq.heapify(heap)
    order: list[str] = []
    done: set[str] = set()
    while len(done) < len(pre):
        if not heap:  # 环路：选名称最小的剩余节点强行出队
            rest = min((n for n in pre if n not in done), key=key)
            heapq.heappush(heap, (key(rest), rest))
        _, n = heapq.heappop(heap)
        if n in done:
            continue
        done.add(n)
        order.append(n)
        for ch in children.get(n, ()):
            indeg[ch] -= 1
            if indeg[ch] <= 0 and ch not in done:
                heapq.heappush(heap, (key(ch), ch))
    return order + [target_id]


def zpd(topic_ids: list[str], hops: int = 1) -> list[str]:
    """最近发展区白名单：距主题 ≤ hops（无向，任意关系）的节点中，
    本身已学（learning/review/mastered 或 mastery>0）或其 prereq 前置全部已掌握者。
    主题节点本身也按同一规则判定。顺序：先按距离，再按名称。"""
    concepts = _concept_map()
    hops = int(hops)
    if hops < 0:
        raise DomainValueError("ERR_GRAPH_HOPS_MIN", params={"min": 0})
    hops = min(hops, MAX_HOPS)
    topics = [t for t in (topic_ids or []) if t in concepts]
    if not topics:
        return []
    adj: dict[str, set[str]] = defaultdict(set)
    for l in _active_links():
        adj[l["src"]].add(l["dst"])
        adj[l["dst"]].add(l["src"])
    dist = {t: 0 for t in topics}
    dq = deque(topics)
    while dq:
        cur = dq.popleft()
        if dist[cur] >= hops:
            continue
        for nb in adj.get(cur, ()):
            if nb in concepts and nb not in dist:
                dist[nb] = dist[cur] + 1
                dq.append(nb)
    parents = _prereq_parents(("prereq",))
    out = []
    for cid, d in dist.items():
        c = concepts[cid]
        learned = c["status"] in ("learning", "review", "mastered") or c["mastery"] > 0
        ready = all(_is_mastered(concepts[p]) for p in parents.get(cid, ()) if p in concepts)
        if learned or ready:
            out.append((d, c["name"], cid))
    return [cid for _, _, cid in sorted(out)]


# ------------------------------------------------------------------ 社区 / 洞察 / 导出
def communities() -> dict[str, list[str]]:
    """加权标签传播社区检测（节点按 id 固定顺序异步更新，平局取最小标签 → 结果确定）。

    社区 id 为 `c_<锚点概念id>`，锚点为社区内加权度最大者（平局取最小 id），在图增量变化时较稳定。
    孤立概念各自成为单元素社区。返回按社区大小降序的 {community_id: [concept_id...]}。
    """
    ids = [r["id"] for r in db.q("SELECT id FROM concepts ORDER BY id")]
    if not ids:
        return {}
    adj: dict[str, dict[str, float]] = {i: defaultdict(float) for i in ids}
    for l in _active_links():
        a, b = l["src"], l["dst"]
        if a in adj and b in adj and a != b:
            w = _edge_weight(l, TYPE_WEIGHTS)
            adj[a][b] += w
            adj[b][a] += w
    labels = {i: i for i in ids}
    for _ in range(50):
        changed = False
        for i in ids:
            if not adj[i]:
                continue
            score: dict[str, float] = defaultdict(float)
            for j, w in adj[i].items():
                score[labels[j]] += w
            best = max(score.values())
            cands = sorted(lb for lb, s in score.items() if abs(s - best) < 1e-9)
            new = labels[i] if labels[i] in cands else cands[0]
            if new != labels[i]:
                labels[i] = new
                changed = True
        if not changed:
            break
    groups: dict[str, list[str]] = defaultdict(list)
    for i in ids:
        groups[labels[i]].append(i)
    result: list[tuple[str, list[str]]] = []
    for members in groups.values():
        anchor = min(members, key=lambda m: (-sum(adj[m].values()), m))
        result.append((f"c_{anchor}", sorted(members)))
    result.sort(key=lambda x: (-len(x[1]), x[0]))
    return dict(result)


def _canonical_subject_group(subj: str | None) -> str:
    s = re.sub(r"[\s·、/（）()\-_]+", "", str(subj or "")).lower()
    if not s:
        return ""
    if any(k in s for k in ("嵌入式", "数字电路", "单片机", "stm32", "微控制器", "硬件")):
        return "grp_embedded"
    if any(k in s for k in ("数据结构", "算法", "图论")):
        return "grp_algo"
    if any(k in s for k in ("数据库", "sql")):
        return "grp_db"
    if any(k in s for k in ("数学", "微积分", "线性代数", "傅里叶", "概率")):
        return "grp_math"
    if any(k in s for k in ("操作系统", "计算机网络", "系统与网络")):
        return "grp_sys"
    return s


def _are_subjects_truly_cross(sa: str | None, sb: str | None) -> bool:
    if subjects.are_subjects_cross_insight_allowed(sa, sb):
        return True
    if not sa or not sb or sa == sb:
        return False
    ga, gb = _canonical_subject_group(sa), _canonical_subject_group(sb)
    if ga == gb:
        return False
    ca = {ch for ch in str(sa) if "\u4e00" <= ch <= "\u9fff"}
    cb = {ch for ch in str(sb) if "\u4e00" <= ch <= "\u9fff"}
    if len(ca) >= 3 and len(cb) >= 3:
        overlap = len(ca & cb) / min(len(ca), len(cb))
        if overlap >= 0.5:
            return False
    return True


def _is_umbrella_or_container_pair(a: dict, b: dict) -> bool:
    na = str(a.get("name") or "").strip()
    nb = str(b.get("name") or "").strip()
    sa = str(a.get("subject") or "").strip()
    sb = str(b.get("subject") or "").strip()
    if na.endswith("知识库") or nb.endswith("知识库"):
        return True
    na_clean = re.sub(r"[\s·、/（）()]+", "", na).lower()
    nb_clean = re.sub(r"[\s·、/（）()]+", "", nb).lower()
    sa_clean = re.sub(r"[\s·、/（）()]+", "", sa).lower()
    sb_clean = re.sub(r"[\s·、/（）()]+", "", sb).lower()
    if len(na_clean) >= 3 and len(nb_clean) >= 3 and (na_clean in nb_clean or nb_clean in na_clean):
        return True
    if (sa_clean and na_clean == sa_clean) or (sb_clean and nb_clean == sb_clean):
        return True
    if (sb_clean and len(na_clean) >= 3 and na_clean in sb_clean) or (sa_clean and len(nb_clean) >= 3 and nb_clean in sa_clean):
        return True
    # 防止诸如“数据结构与算法”这一大类节点与“数据结构与核心算法”学科下的具体概念配对成伪跨学科关联
    broad_names = {"数据结构与算法", "数据结构与核心算法", "数字电路与嵌入式", "数字电路与嵌入式开发", "微控制器与外设", "高等数学", "编程与数据库"}
    if (na in broad_names and _canonical_subject_group(na) == _canonical_subject_group(sb)) or (
        nb in broad_names and _canonical_subject_group(nb) == _canonical_subject_group(sa)
    ):
        return True
    return False


def insights(limit: int = 5) -> list[dict]:
    """跨学科 / 思想节点连接发现：优先采用已有真实 embedding 跨科相似度；
    在零伪向量模式（无 embedding）或结果不足时，平滑复用三层跨学科同构引擎（笔记跨科双链 + 结构同构原型），
    严守诚实空态与“已直连不重复推荐”规则。

    返回 [{a, b, reason, kind, score, a_name, b_name, a_subject, b_subject}]，a/b 为概念 id，
    kind ∈ {"cross", "idea"}，按相似度降序。
    """
    limit = max(0, int(limit))
    if limit == 0:
        return []
    linked: set[tuple[str, str]] = set()
    for l in _active_links():
        linked.add((l["src"], l["dst"]))
        linked.add((l["dst"], l["src"]))

    rows = db.q("SELECT * FROM concepts WHERE embedding IS NOT NULL ORDER BY id")
    items, vecs = [], []
    dim = None
    for r in rows:
        v = from_blob(r["embedding"])
        if v is None:
            continue
        dim = dim or len(v)
        if len(v) != dim:
            continue
        items.append(_concept_row(r))
        vecs.append(v)

    cands: list[dict] = []
    seen_pairs: set[frozenset[str]] = set()
    if len(items) >= 2:
        m = np.vstack(vecs).astype(np.float64)
        norms = np.linalg.norm(m, axis=1)
        norms[norms == 0] = 1
        m = m / norms[:, None]
        sims = m @ m.T
        n = len(items)
        iu, ju = np.triu_indices(n, k=1)
        order = np.argsort(-sims[iu, ju], kind="stable")
        for t in order:
            i, j = int(iu[t]), int(ju[t])
            s = float(sims[i, j])
            if s < INSIGHT_MIN_SIM:
                break
            a, b = items[i], items[j]
            if (a["id"], b["id"]) in linked:
                continue
            is_idea = a["kind"] == "idea" or b["kind"] == "idea"
            if not is_idea and _is_umbrella_or_container_pair(a, b):
                continue
            sa = subjects.normalize_subject(a.get("subject"), a.get("name") or "", note_path=str(a.get("note_path") or "")) or a.get("subject")
            sb = subjects.normalize_subject(b.get("subject"), b.get("name") or "", note_path=str(b.get("note_path") or "")) or b.get("subject")
            cross = _are_subjects_truly_cross(sa, sb)
            if not (is_idea or cross):
                continue
            pct = int(round(s * 100))
            if is_idea:
                idea, other = (a, b) if a["kind"] == "idea" else (b, a)
                other_sub = f"（{other['subject']}）" if other.get("subject") else ""
                reason = f"共通思想：{idea['name']} 在 {other['name']}{other_sub} 中有对应体现 · 关联度 {pct}%"
            else:
                reason = f"{sa or a['subject']} × {sb or b['subject']} · 底层结构与思想可相互迁移印证 · 关联度 {pct}%"
            seen_pairs.add(frozenset((a["id"], b["id"])))
            cands.append({"a": a["id"], "b": b["id"], "reason": reason, "kind": "idea" if is_idea else "cross",
                          "score": round(s, 4), "a_name": a["name"], "b_name": b["name"],
                          "a_subject": sa or a["subject"], "b_subject": sb or b["subject"]})
            if len(cands) >= limit:
                break

    if len(cands) < limit:
        try:
            from ..learn import analytics
            fb_items = analytics.cross_insights(limit=max(limit * 3, 12), require_known=False)
            for it in fb_items:
                aid = str(it.get("anchor_id") or "")
                bid = str(it.get("target_id") or "")
                if not aid or not bid or aid == bid:
                    continue
                if (aid, bid) in linked:
                    continue
                pk = frozenset((aid, bid))
                if pk in seen_pairs:
                    continue
                seen_pairs.add(pk)
                cands.append({
                    "a": aid,
                    "b": bid,
                    "reason": str(it.get("bridge_insight") or ""),
                    "kind": "cross",
                    "score": round(float(it.get("score") or 0.72), 4),
                    "a_name": str(it.get("anchor_known") or ""),
                    "b_name": str(it.get("target_concept") or ""),
                    "a_subject": str(it.get("domain_a") or ""),
                    "b_subject": str(it.get("domain_b") or ""),
                })
                if len(cands) >= limit:
                    break
        except Exception as exc:  # noqa: BLE001
            log.debug("graph.insights cross_insights fallback failed: %s", exc)

    cands.sort(key=lambda x: -float(x.get("score") or 0.0))
    return cands[:limit]


def note_node_id(rel_path: str) -> str:
    """根据笔记相对路径生成稳定虚拟节点 ID（供显式并入未标 Tag 笔记与笔记叶节点投影使用）。"""
    return "note_" + hashlib.sha1(str(rel_path).encode("utf-8")).hexdigest()[:12]


def ghost_node_id(target_name: str) -> str:
    """根据未创建双链目标名生成稳定占位节点 ID。"""
    key = " ".join(str(target_name or "").strip().casefold().split())
    return "ghost_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


_GRAPH_NON_SUBJECT_FOLDERS: set[str] = {
    "我的笔记", "未分类", "默认", "通用", "杂项", "草稿", "笔记", "学习笔记", "会话", "其他",
}
_GRAPH_NON_NOTE_EXTS: tuple[str, ...] = (
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico",
    ".pdf", ".mp3", ".wav", ".m4a", ".ogg", ".mp4", ".webm", ".mov", ".zip", ".canvas",
)


def _enrich_graph_export(
    data: dict,
    *,
    include_untagged_notes: bool = False,
    raw_concept_meta: dict[str, dict] | None = None,
) -> dict:
    """为知识网导出补充多对多笔记绑定、网课关联、双轨掌握度归因、双链引用次序、同标签共现边，
    以及三级拓扑所需的全部可见笔记节点（note_nodes）、笔记双链边（note_links）与未创建双链占位（unresolved_links）。"""
    from ..vault import store as vault_store

    kb_titles = {
        str(r["t"]).strip().casefold()
        for r in db.q("SELECT replace(title, '.md', '') AS t FROM documents UNION SELECT name AS t FROM knowledge_bases")
        if r.get("t")
    }
    raw_notes = db.q("SELECT path, title, status, mastery, mtime, updated, frontmatter, tags, headings FROM notes ORDER BY mtime ASC, path ASC")
    active_notes: list[dict] = []
    note_by_path_ci: dict[str, dict] = {}
    note_titles: dict[str, str] = {}
    isolated_titles_ci: set[str] = set()
    for r in raw_notes:
        rel = str(r.get("path") or "")
        if not rel:
            continue
        if vault_store.is_isolated_path(rel):
            stem_ci = rel.rsplit("/", 1)[-1].removesuffix(".md").strip().casefold()
            title_ci = str(r.get("title") or "").strip().casefold()
            if stem_ci:
                isolated_titles_ci.add(stem_ci)
            if title_ci:
                isolated_titles_ci.add(title_ci)
            continue
        fm = config.loads(r.get("frontmatter"), {}) or {}
        if fm.get("archived"):
            continue
        raw_tags = [str(x).strip().lstrip("#") for x in (config.loads(r.get("tags"), []) or []) if str(x).strip()]
        raw_hs = [
            str(h.get("text") or "").strip()
            for h in (config.loads(r.get("headings"), []) or [])[:8]
            if isinstance(h, dict) and str(h.get("text") or "").strip()
        ]
        fm_created = str(fm.get("created") or fm.get("created_at") or fm.get("date") or "").strip()
        fm_updated = str(r.get("updated") or fm.get("updated") or fm.get("updated_at") or "").strip()
        item = {
            "path": rel,
            "title": str(r.get("title") or rel.rsplit("/", 1)[-1].removesuffix(".md")),
            "status": str(fm.get("status") or r.get("status") or "learning"),
            "mastery": float(r.get("mastery") or 0.0),
            "mtime": float(r.get("mtime") or 0.0),
            "created": fm_created,
            "updated": fm_updated,
            "fm_subject": str(fm.get("subject") or "").strip()[:60],
            "tags": raw_tags,
            "headings": raw_hs,
        }
        active_notes.append(item)
        note_by_path_ci[rel.casefold()] = item
        t_low = item["title"].strip().casefold()
        if t_low and t_low not in note_titles:
            note_titles[t_low] = rel

    cn_by_cid: dict[str, list[dict]] = {}
    earliest_cn_created_by_path_ci: dict[str, str] = {}
    for cn in db.q("SELECT concept_id, note_path, tag_name, created FROM concept_notes ORDER BY created DESC"):
        p_raw = str(cn.get("note_path") or "").strip()
        if not p_raw or vault_store.is_isolated_path(p_raw):
            continue
        p_ci_cn = p_raw.casefold()
        nt_meta = note_by_path_ci.get(p_ci_cn)
        if not nt_meta:
            continue
        cn_ts = str(cn.get("created") or "").strip()
        if cn_ts:
            prev_ts = earliest_cn_created_by_path_ci.get(p_ci_cn)
            if not prev_ts or cn_ts < prev_ts:
                earliest_cn_created_by_path_ci[p_ci_cn] = cn_ts
        cid_s = str(cn["concept_id"])
        cn_by_cid.setdefault(cid_s, []).append({
            "path": nt_meta["path"],
            "title": nt_meta["title"],
            "mtime": nt_meta["mtime"],
            "tag_name": cn.get("tag_name") or "",
            "tags": nt_meta["tags"],
        })
    for p_ci_nt, nt_obj in note_by_path_ci.items():
        cn_c = earliest_cn_created_by_path_ci.get(p_ci_nt) or ""
        fm_c = str(nt_obj.get("created") or "").strip()
        if cn_c and fm_c:
            nt_obj["created"] = min(cn_c, fm_c)
        elif cn_c:
            nt_obj["created"] = cn_c
        elif not fm_c:
            nt_obj["created"] = nt_obj.get("updated") or ""

    lessons_by_tag_ci: dict[str, list[dict]] = {}
    for ml in db.q("SELECT id, title, tags_json, duration_sec, playback_sec, chapters_json, completed_chapters_json FROM media_lessons ORDER BY updated DESC"):
        mtags = config.loads(ml.get("tags_json"), []) or []
        if not mtags:
            continue
        chs = config.loads(ml.get("chapters_json"), []) or []
        done_chs = config.loads(ml.get("completed_chapters_json"), []) or []
        dur = float(ml.get("duration_sec") or 0)
        psec = float(ml.get("playback_sec") or 0)
        if chs:
            prog_pct = min(100, round(100.0 * len([x for x in done_chs if isinstance(x, int) and 0 <= x < len(chs)]) / max(1, len(chs))))
        elif dur > 0:
            prog_pct = min(100, round(100.0 * psec / dur))
        else:
            prog_pct = 0
        l_item = {"id": ml["id"], "title": ml["title"], "progress_pct": int(prog_pct)}
        for tg in mtags:
            tg_clean = str(tg or "").strip().lstrip("#")
            if not tg_clean:
                continue
            leaf = tg_clean.rsplit("/", 1)[-1].strip().casefold()
            for key_ci in {tg_clean.casefold(), leaf}:
                if key_ci:
                    arr = lessons_by_tag_ci.setdefault(key_ci, [])
                    if not any(x["id"] == l_item["id"] for x in arr):
                        arr.append(l_item)

    nodes = [n for n in (data.get("nodes") or []) if str(n.get("name") or "").strip()]
    valid_nids = {n["id"] for n in nodes}
    links = [l for l in (data.get("links") or []) if l.get("src") in valid_nids and l.get("dst") in valid_nids]
    if raw_concept_meta is None:
        raw_concept_meta = {c["id"]: c for c in list_concepts()}
    attr_map = batch_mastery_attribution(nodes)
    path_to_node_ids: dict[str, list[str]] = {}
    for n in nodes:
        meta_c = raw_concept_meta.get(n["id"]) or {}
        if meta_c.get("note_path") is not None:
            n.setdefault("note_path", meta_c.get("note_path"))
        n.setdefault("source_origin", meta_c.get("source_origin") or "legacy")
        if meta_c.get("created"):
            n.setdefault("created", meta_c.get("created"))
        if meta_c.get("updated"):
            n.setdefault("updated", meta_c.get("updated"))
        if n["id"] in attr_map:
            n.update(attr_map[n["id"]])
        n_low = str(n.get("name") or "").strip().casefold()
        if n.get("note_path") and vault_store.is_isolated_path(str(n["note_path"])):
            n["note_path"] = None
        if n.get("note_path") and str(n["note_path"]).casefold() not in note_by_path_ci:
            n["note_path"] = None

        linked_list = list(cn_by_cid.get(n["id"]) or [])
        if n.get("note_path"):
            p_ci = str(n["note_path"]).casefold()
            if p_ci in note_by_path_ci and not any(x["path"].casefold() == p_ci for x in linked_list):
                nt_m = note_by_path_ci[p_ci]
                linked_list.insert(0, {"path": nt_m["path"], "title": nt_m["title"], "mtime": nt_m["mtime"], "tag_name": n.get("name") or "", "tags": nt_m["tags"]})
        elif linked_list:
            n["note_path"] = linked_list[0]["path"]

        n["linked_notes"] = linked_list
        n["note_count"] = len(linked_list)
        n["linked_lessons"] = list(lessons_by_tag_ci.get(n_low) or [])
        if linked_list:
            n["source_kind"] = "note"
            n["note_mtime"] = max(x["mtime"] for x in linked_list)
            merged_tags = list(dict.fromkeys(tg for x in linked_list for tg in (x.get("tags") or [])))
            n["tags"] = merged_tags
            p0_ci = linked_list[0]["path"].casefold()
            if p0_ci in note_by_path_ci:
                n["headings"] = note_by_path_ci[p0_ci]["headings"]
            for ln_item in linked_list:
                path_to_node_ids.setdefault(ln_item["path"].casefold(), []).append(n["id"])
        elif n_low in note_titles:
            n["note_path"] = note_titles[n_low]
            n["source_kind"] = "note"
            p_ci = str(n["note_path"]).casefold()
            if p_ci in note_by_path_ci:
                nt_m = note_by_path_ci[p_ci]
                n["linked_notes"] = [{"path": nt_m["path"], "title": nt_m["title"], "mtime": nt_m["mtime"], "tag_name": n.get("name") or "", "tags": nt_m["tags"]}]
                n["note_count"] = 1
                n["note_mtime"] = nt_m["mtime"]
                n["tags"] = nt_m["tags"]
                n["headings"] = nt_m["headings"]
                path_to_node_ids.setdefault(p_ci, []).append(n["id"])
        elif n_low in kb_titles or str(n.get("source_origin") or "") == "kb_catalog":
            n["source_kind"] = "kb"
        else:
            n["source_kind"] = None

    if include_untagged_notes:
        existing_ids = {n["id"] for n in nodes}
        for nt in active_notes:
            p_ci = nt["path"].casefold()
            if p_ci in path_to_node_ids:
                continue
            nid = note_node_id(nt["path"])
            if nid in existing_ids:
                path_to_node_ids.setdefault(p_ci, []).append(nid)
                continue
            folder = nt["path"].rsplit("/", 1)[0] if "/" in nt["path"] else "我的笔记"
            st = nt["status"] if nt["status"] in ("mastered", "learning", "review") else "learning"
            mastery_val = nt["mastery"] if nt["mastery"] > 0 else (0.9 if st == "mastered" else 0.6 if st == "review" else 0.3)
            nodes.append({
                "id": nid,
                "name": nt["title"],
                "subject": folder,
                "kind": "note",
                "summary": f"笔记文件：{nt['path']}",
                "aliases": [],
                "status": st,
                "mastery": mastery_val,
                "importance": 0.65,
                "note_path": nt["path"],
                "note_mtime": nt["mtime"],
                "tags": nt["tags"],
                "headings": nt["headings"],
                "linked_notes": [{"path": nt["path"], "title": nt["title"], "mtime": nt["mtime"], "tag_name": "", "tags": nt["tags"]}],
                "note_count": 1,
                "source_kind": "note",
            })
            existing_ids.add(nid)
            path_to_node_ids.setdefault(p_ci, []).append(nid)

    existing_pair_types: dict[tuple[str, str], dict] = {}
    for l in links:
        existing_pair_types[(l["src"], l["dst"])] = l
    nl_rows = db.q(
        "SELECT rowid AS ord, src, dst_path, target, anchor FROM note_links "
        "WHERE dst_path IS NOT NULL AND dst_path != '' ORDER BY src ASC, rowid ASC"
    )
    per_src_order: dict[str, int] = {}
    for row in nl_rows:
        src_p = str(row.get("src") or "").casefold()
        dst_p = str(row.get("dst_path") or "").casefold()
        if not src_p or not dst_p or src_p == dst_p:
            continue
        src_ids = list(dict.fromkeys(path_to_node_ids.get(src_p) or []))
        dst_ids = list(dict.fromkeys(path_to_node_ids.get(dst_p) or []))
        if not src_ids or not dst_ids:
            continue
        dst_set = set(dst_ids)
        src_set = set(src_ids)
        src_only = [cid for cid in src_ids if cid not in dst_set]
        dst_only = [cid for cid in dst_ids if cid not in src_set]
        src_id = src_only[0] if src_only else src_ids[0]
        dst_candidates = [cid for cid in (dst_only or dst_ids) if cid != src_id]
        if not dst_candidates:
            continue
        dst_id = dst_candidates[0]
        ord_idx = per_src_order.get(src_id, 0)
        per_src_order[src_id] = ord_idx + 1
        anchor_txt = str(row.get("anchor") or "").strip()
        pair = (src_id, dst_id)
        if pair in existing_pair_types:
            existing_pair_types[pair]["has_note_link"] = True
            existing_pair_types[pair].setdefault("order_idx", ord_idx)
            if anchor_txt and not existing_pair_types[pair].get("anchor"):
                existing_pair_types[pair]["anchor"] = anchor_txt
            continue
        target_disp = f"{row.get('target') or ''}{('#' + anchor_txt) if anchor_txt else ''}"
        link_obj = {
            "id": f"nlink_{src_id}_{dst_id}",
            "src": src_id,
            "dst": dst_id,
            "type": "note_link",
            "reason": f"笔记索引引用 [[{target_disp}]]",
            "anchor": anchor_txt or None,
            "confirmed": True,
            "origin": "note",
            "confidence": 1.0,
            "order_idx": ord_idx,
            "has_note_link": True,
        }
        links.append(link_obj)
        existing_pair_types[pair] = link_obj

    for nt in active_notes:
        cids = list(dict.fromkeys(path_to_node_ids.get(nt["path"].casefold()) or []))
        if len(cids) < 2 or len(cids) > 8:
            continue
        for i in range(len(cids)):
            for j in range(i + 1, len(cids)):
                a_id, b_id = cids[i], cids[j]
                if (a_id, b_id) in existing_pair_types or (b_id, a_id) in existing_pair_types:
                    continue
                tlink = {
                    "id": f"tlink_{a_id}_{b_id}",
                    "src": a_id,
                    "dst": b_id,
                    "type": "relates",
                    "reason": f"共现于笔记《{nt['title']}》",
                    "tag": nt["title"],
                    "confirmed": True,
                    "origin": "tag_cooccur",
                    "confidence": 0.84,
                }
                links.append(tlink)
                existing_pair_types[(a_id, b_id)] = tlink

    # 计算中间分支 Tag（part 父节点 / tag_group）的结构活跃性，避免多段层级标签中间节点被“隐藏未学”误杀
    part_parents: dict[str, list[str]] = defaultdict(list)
    part_has_children: set[str] = set()
    for l in links:
        if l.get("type") == "part" and l.get("src") and l.get("dst"):
            part_parents[l["src"]].append(l["dst"])
            part_has_children.add(l["dst"])
    direct_active_cids: set[str] = {
        n["id"]
        for n in nodes
        if n.get("kind") == "note"
        or n.get("source_kind") == "note"
        or bool(n.get("note_path"))
        or int(n.get("note_count") or 0) > 0
        or n.get("status") in ("learning", "review", "mastered")
        or float(n.get("mastery") or 0.0) > 0.0
    }
    ancestor_of_active: set[str] = set()
    bfs_q = deque(direct_active_cids)
    while bfs_q:
        cur = bfs_q.popleft()
        for parent_id in part_parents.get(cur, ()):
            if parent_id not in ancestor_of_active:
                ancestor_of_active.add(parent_id)
                bfs_q.append(parent_id)
    concept_subject_by_id: dict[str, str] = {}
    for n in nodes:
        n["is_tag_branch"] = bool(str(n.get("source_origin") or "") == "tag_group" or n["id"] in part_has_children)
        n["has_active_descendant"] = bool(n["id"] in ancestor_of_active)
        if n.get("subject"):
            concept_subject_by_id[n["id"]] = str(n["subject"])

    # 构建三级拓扑与 Obsidian 笔记视图所需的全部可见笔记叶节点、笔记双链与未创建双链占位
    note_nodes: list[dict] = []
    note_subject_by_path_ci: dict[str, str] = {}
    for nt in active_notes:
        p_ci = nt["path"].casefold()
        bound_cids = [
            cid for cid in dict.fromkeys(path_to_node_ids.get(p_ci) or [])
            if not str(cid).startswith("note_")
        ]
        folder = nt["path"].rsplit("/", 1)[0] if "/" in nt["path"] else ""
        top_folder = nt["path"].split("/", 1)[0] if "/" in nt["path"] else ""
        raw_subj = nt["fm_subject"]
        if not raw_subj and bound_cids:
            for cid in bound_cids:
                cs = concept_subject_by_id.get(cid)
                if cs and cs not in _GRAPH_NON_SUBJECT_FOLDERS:
                    raw_subj = cs
                    break
            if not raw_subj:
                raw_subj = concept_subject_by_id.get(bound_cids[0], "")
        if not raw_subj and top_folder and top_folder not in _GRAPH_NON_SUBJECT_FOLDERS:
            raw_subj = top_folder
        norm_subj = subjects.normalize_subject(raw_subj, nt["title"], note_path=nt["path"])
        subj = norm_subj or raw_subj or "未分类"
        note_subject_by_path_ci[p_ci] = subj
        st = nt["status"] if nt["status"] in ("new", "learning", "review", "mastered") else "learning"
        m_val = float(nt["mastery"] or 0.0)
        note_nodes.append({
            "id": note_node_id(nt["path"]),
            "path": nt["path"],
            "title": nt["title"],
            "folder": folder,
            "subject": subj,
            "status": st,
            "mastery": m_val,
            "mtime": nt["mtime"],
            "created": nt.get("created") or nt.get("updated") or "",
            "updated": nt["updated"],
            "tags": nt["tags"],
            "headings": nt["headings"],
            "concept_ids": bound_cids,
            "has_knowledge_tags": bool(bound_cids),
        })

    all_nl_rows = db.q(
        "SELECT rowid AS ord, src, dst_path, target, kind, anchor, alias FROM note_links ORDER BY src ASC, rowid ASC"
    )
    note_link_edges: list[dict] = []
    unresolved_by_id: dict[str, dict] = {}
    seen_note_pairs: set[tuple[str, str]] = set()
    per_note_ord: dict[str, int] = {}
    for row in all_nl_rows:
        src_p = str(row.get("src") or "").casefold()
        if not src_p or src_p not in note_by_path_ci:
            continue
        src_nt = note_by_path_ci[src_p]
        src_nid = note_node_id(src_nt["path"])
        dst_p = str(row.get("dst_path") or "").casefold()
        target_raw = str(row.get("target") or "").strip()
        kind = str(row.get("kind") or "link").strip() or "link"
        anchor_txt = str(row.get("anchor") or "").strip()
        if dst_p:
            if dst_p == src_p or dst_p not in note_by_path_ci:
                continue
            dst_nt = note_by_path_ci[dst_p]
            dst_nid = note_node_id(dst_nt["path"])
            pair = (src_nid, dst_nid)
            if pair in seen_note_pairs:
                continue
            seen_note_pairs.add(pair)
            ord_i = per_note_ord.get(src_nid, 0)
            per_note_ord[src_nid] = ord_i + 1
            note_link_edges.append({
                "id": f"nnlink_{src_nid}_{dst_nid}",
                "src": src_nid,
                "dst": dst_nid,
                "target": target_raw or dst_nt["title"],
                "anchor": anchor_txt or None,
                "kind": kind,
                "unresolved": False,
                "order_idx": ord_i,
            })
            continue

        # 未创建双链虚线占位节点（严格排除附件嵌入、路径穿越与私密目录标题）
        if kind == "embed" or not target_raw:
            continue
        if target_raw.casefold().endswith(_GRAPH_NON_NOTE_EXTS):
            continue
        clean_t = target_raw.replace("\\", "/").strip()
        if (
            clean_t.startswith((".", "/", "~"))
            or any(seg in ("..", "") or seg.startswith(".") for seg in clean_t.split("/"))
            or vault_store.is_isolated_path(clean_t)
            or vault_store.is_isolated_path(clean_t + ".md")
        ):
            continue
        disp_name = clean_t.rsplit("/", 1)[-1].removesuffix(".md").strip()
        if not disp_name or len(disp_name) > 120 or disp_name.casefold() in isolated_titles_ci:
            continue
        folder_hint = clean_t.rsplit("/", 1)[0].strip() if "/" in clean_t else ""
        top_hint = folder_hint.split("/", 1)[0] if folder_hint else ""
        raw_g_subj = (
            top_hint
            if (top_hint and top_hint not in _GRAPH_NON_SUBJECT_FOLDERS)
            else note_subject_by_path_ci.get(src_p, "未分类")
        )
        g_subj = subjects.normalize_subject(raw_g_subj, disp_name) or raw_g_subj or "未分类"
        gid = ghost_node_id(disp_name)
        g_entry = unresolved_by_id.get(gid)
        src_created = str(src_nt.get("created") or src_nt.get("updated") or "")
        src_updated = str(src_nt.get("updated") or src_created)
        if g_entry is None:
            g_entry = {
                "id": gid,
                "name": disp_name,
                "target": clean_t,
                "folder_hint": folder_hint,
                "subject": g_subj,
                "ref_count": 0,
                "referenced_by": [],
                "mtime": src_nt["mtime"],
                "created": src_created,
                "updated": src_updated,
            }
            unresolved_by_id[gid] = g_entry
        if src_nid not in g_entry["referenced_by"]:
            g_entry["referenced_by"].append(src_nid)
            g_entry["ref_count"] = len(g_entry["referenced_by"])
        if src_nt["mtime"] and (not g_entry["mtime"] or src_nt["mtime"] < g_entry["mtime"]):
            g_entry["mtime"] = src_nt["mtime"]
        if src_created and (not g_entry.get("created") or src_created < str(g_entry["created"])):
            g_entry["created"] = src_created
        if src_updated and (not g_entry.get("updated") or src_updated > str(g_entry["updated"])):
            g_entry["updated"] = src_updated
        pair = (src_nid, gid)
        if pair not in seen_note_pairs:
            seen_note_pairs.add(pair)
            ord_i = per_note_ord.get(src_nid, 0)
            per_note_ord[src_nid] = ord_i + 1
            note_link_edges.append({
                "id": f"nnlink_{src_nid}_{gid}",
                "src": src_nid,
                "dst": gid,
                "target": target_raw,
                "anchor": anchor_txt or None,
                "kind": kind,
                "unresolved": True,
                "order_idx": ord_i,
            })

    data["nodes"] = nodes
    data["links"] = links
    data["note_nodes"] = note_nodes
    data["note_links"] = note_link_edges
    data["unresolved_links"] = sorted(
        unresolved_by_id.values(),
        key=lambda x: (-int(x.get("ref_count") or 0), str(x.get("name") or "")),
    )
    return data


def confusable_pairs(limit: int = 6) -> dict:
    """识别图谱中易混概念对（similar/contrast 连边或同学科低掌握度相近概念），供成对辨析复习。"""
    concepts = [c for c in list_concepts() if c.get("kind") != "idea"]
    by_id = {c["id"]: c for c in concepts}
    links = list_links()
    pairs: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()

    for lk in links:
        if lk.get("type") in ("similar", "contrast"):
            a = by_id.get(lk["src"])
            b = by_id.get(lk["dst"])
            if not a or not b or a["id"] == b["id"]:
                continue
            key = tuple(sorted((a["id"], b["id"])))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            pairs.append({
                "id": f"cp_{a['id'][:6]}_{b['id'][:6]}",
                "a": a,
                "b": b,
                "edge_type": lk.get("type"),
                "reason": lk.get("reason") or ("概念相似，容易混淆边界条件" if lk.get("type") == "similar" else "核心对比概念，适合成对辨析"),
                "experimental": True,
            })

    by_subj: dict[str, list[dict]] = {}
    for c in concepts:
        by_subj.setdefault(c.get("subject") or "综合", []).append(c)
    for subj, arr in by_subj.items():
        if len(pairs) >= limit:
            break
        arr.sort(key=lambda x: float(x.get("mastery") or 0))
        for i in range(0, len(arr) - 1, 2):
            if len(pairs) >= limit:
                break
            a, b = arr[i], arr[i + 1]
            key = tuple(sorted((a["id"], b["id"])))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            pairs.append({
                "id": f"cp_{a['id'][:6]}_{b['id'][:6]}",
                "a": a,
                "b": b,
                "edge_type": "subject_pair",
                "reason": f"同属「{subj}」且均待巩固，建议对比两者定义、适用前提与典型差异",
                "experimental": True,
            })

    return {"experimental": True, "pairs": pairs[:limit]}


_EXPORT_GRAPH_CACHE: dict[tuple[bool, bool], tuple[tuple, str]] = {}


def _graph_export_cache_token() -> tuple | None:
    import os

    live_conn = db._conn if getattr(db, "_conn_key", None) == os.environ.get("KW_DATA") else None
    if live_conn is None:
        return None
    try:
        priv = config.get_privacy_prefs()
        priv_on = bool(priv.get("private_vault_enabled", True))
        raw_dirs = priv.get("private_folders")
        priv_dirs = tuple(sorted(str(x) for x in raw_dirs)) if isinstance(raw_dirs, list) else ()
        return (
            os.environ.get("KW_DATA") or "",
            os.environ.get("KW_VAULT") or "",
            db.q,
            id(live_conn),
            live_conn.total_changes,
            priv_on,
            priv_dirs,
        )
    except Exception:  # noqa: BLE001
        return None


def export_graph(*, enriched: bool = False, include_untagged_notes: bool = False) -> dict:
    """导出整个知识网：默认返回经典 8 字段结构；enriched=True 返回完整富图谱视图（含多笔记/网课/双轨归因/双链与共现边）。"""
    cache_key = (bool(enriched), bool(include_untagged_notes))
    token = _graph_export_cache_token()
    if token is not None:
        hit = _EXPORT_GRAPH_CACHE.get(cache_key)
        if hit is not None and hit[0] == token:
            return config.loads(hit[1], {})

    nodes = []
    valid_ids: set[str] = set()
    subj: dict[str, list[float]] = defaultdict(list)
    all_concepts = list_concepts()
    raw_concept_meta: dict[str, dict] = {}
    for c in all_concepts:
        raw_concept_meta[c["id"]] = c
        cname = str(c.get("name") or "").strip()
        if not cname:
            continue
        raw_s = c.get("subject")
        if c.get("kind") == "idea" and not raw_s:
            norm_s = None
        else:
            norm_s = subjects.normalize_subject(raw_s, cname, note_path=str(c.get("note_path") or "")) or raw_s
        node = {k: c.get(k) for k in ("id", "name", "subject", "kind", "status", "mastery",
                                      "importance", "summary")}
        node["name"] = cname
        node["subject"] = norm_s
        nodes.append(node)
        valid_ids.add(str(c["id"]))
        subj[norm_s or "未分类"].append(c["mastery"])
    links = [
        {k: l[k] for k in ("id", "src", "dst", "type", "confirmed", "reason")}
        for l in list_links()
        if str(l.get("src") or "") in valid_ids and str(l.get("dst") or "") in valid_ids
    ]
    subjects_out = [{"name": s, "count": len(ms), "mastery": round(sum(ms) / len(ms), 3) if ms else 0.0}
                    for s, ms in sorted(subj.items(), key=lambda x: (-len(x[1]), x[0]))]
    data = {"nodes": nodes, "links": links, "subjects": subjects_out}
    if enriched:
        data = _enrich_graph_export(
            data,
            include_untagged_notes=include_untagged_notes,
            raw_concept_meta=raw_concept_meta,
        )
    if token is not None:
        _EXPORT_GRAPH_CACHE[cache_key] = (token, config.dumps(data))
    return data


def export_graph_json(*, enriched: bool = False, include_untagged_notes: bool = False) -> str:
    """直接返回 UTF-8 JSON 字符串（命中事务级缓存时零拷贝免二次序列化，跳过 FastAPI jsonable_encoder 递归开销）。"""
    cache_key = (bool(enriched), bool(include_untagged_notes))
    token = _graph_export_cache_token()
    if token is not None:
        hit = _EXPORT_GRAPH_CACHE.get(cache_key)
        if hit is not None and hit[0] == token:
            return hit[1]
    data = export_graph(enriched=enriched, include_untagged_notes=include_untagged_notes)
    if token is not None:
        hit = _EXPORT_GRAPH_CACHE.get(cache_key)
        if hit is not None and hit[0] == token:
            return hit[1]
    return config.dumps(data)


__all__ = [
    "LINK_TYPES", "STATUSES", "LINK_LABELS", "TYPE_WEIGHTS", "BEHAVIOR_EVENT_TYPES",
    "get_concept", "find_concept", "list_concepts", "upsert_concept", "update_concept", "delete_concept",
    "merge_concepts", "add_link", "would_create_prereq_cycle", "confirm_link", "list_links", "invalidate_link",
    "neighbors", "ppr", "subgraph", "serialize_compact", "learning_path", "zpd", "communities", "insights",
    "export_graph", "confusable_pairs", "note_node_id", "ghost_node_id", "record_concept_event", "record_event_by_name",
    "recompute_concept_mastery", "compute_mastery_requirements", "batch_mastery_attribution",
    "set_mastery", "ensure_embeddings", "recompute_importance", "get_link", "delete_link", "link_history",
    "bind_concept_note", "unbind_concept_note", "get_concept_notes", "get_note_concepts",
    "has_independent_learning_assets", "list_tag_registry",
]
