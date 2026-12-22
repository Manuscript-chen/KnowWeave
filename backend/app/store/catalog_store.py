"""知络 KnowWeave · 开放学习资料与题库商城核心引擎。

职责：
1. 统一加载并合并四类目录：
   - 种子内容包（knowweave-content-packs/MANIFEST.json + licenses/，离线可用）
   - 知络现有内置基础题库（FOUNDATION_QUESTION_BANKS）、精选知识库（FOUNDATION_KBS）与本地讲义（backend/data/downloaded_kbs/）
   - 开放许可远程拉取包（OI-Wiki / Open Quiz Commons / Qwerty Learner / 中文 Wikibooks 等）
   - 仅外链来源（link-only，绝不缓存正文）+ 用户可扩展的远程目录索引地址
2. 多维筛选、关键词搜索与基于学习画像的排序推荐（绝不隐藏其他学科或学段）
3. 复用现有 exercises.import_questions_detailed 与 rag.kb / rag.ingest 实现一键下载、去重入库与纯净卸载
4. 支持跨包按需取题（类似 download_pack.py select）与用户自有题库/资料导入
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
import hashlib
import json
import logging
import random
import re
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from .. import config, db, net_guard, util
from ..errors import AppError, DomainKeyError, DomainValueError, coerce_error_code
from ..learn import exercises
from ..providers import registry as provider_registry
from ..providers.base import BudgetExceededError, Usage
from ..providers.mock import register_mock
from ..providers.registry import llm_for
from ..rag import catalog as kb_catalog, ingest, kb

log = logging.getLogger("kw.store")

INSTALLED_SETTING_KEY = "store_installed_packs_v1"
REMOTE_INDEX_SETTING_KEY = "store_remote_indexes_v1"

# Wikimedia 等开放教育源要求带项目名与用途说明的合规 User-Agent
STORE_HTTP_HEADERS = {
    "User-Agent": "KnowWeave/1.0 (https://github.com/knowweave/knowweave; local-learning-assistant) Python-httpx",
    "Accept": "application/json, text/plain, text/markdown, */*",
}


class RemoteFetchError(AppError, RuntimeError):
    """远程开放资源拉取失败异常，携带精准 HTTP 状态码与结构化英文错误码。"""

    def __init__(
        self,
        error_code: str = "ERR_STORE_REMOTE_FETCH_FAILED",
        status_code: int = 503,
        *,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
    ) -> None:
        code, det = coerce_error_code(error_code, "ERR_STORE_REMOTE_FETCH_FAILED", detail=detail)
        super().__init__(code, status_code=status_code, params=params, detail=det)


class _StoreDownloadCancelled(AppError, RuntimeError):
    """用户取消商城资源包下载或索引时触发的内部协作中断异常。"""

    def __init__(self) -> None:
        super().__init__("ERR_STORE_DOWNLOAD_CANCELLED", status_code=499, detail="ERR_STORE_DOWNLOAD_CANCELLED")


def _canonical_license(raw: str) -> str:
    """提取许可证主标识（去掉括号内的跳转/补充说明），避免将「跳转 MIT OCW」误判为 MIT 许可。"""
    s = str(raw or "").strip()
    for sep in ("（", "("):
        if sep in s:
            s = s.split(sep, 1)[0].strip()
    return s


def _license_matches(item_license: str, query: str) -> bool:
    q = _canonical_license(query).lower()
    if not q:
        return True
    canon = _canonical_license(item_license).lower()
    if not canon:
        return False
    if canon == q:
        return True
    parts = [p.strip() for p in re.split(r"[/,，、]+", canon) if p.strip()]
    for part in parts:
        if part == q or part.startswith(q + " "):
            return True
    return False


def _asset_url_for_rel(raw_url: str, pack_id: str) -> str:
    raw = str(raw_url or "").strip()
    if not raw:
        return ""
    if re.match(r"^(?:https?:|data:|/)", raw, re.I):
        return raw
    clean_rel = raw.lstrip("./").replace("\\", "/")
    encoded = "/".join(quote(seg, safe="") for seg in clean_rel.split("/") if seg not in ("", ".", ".."))
    if not encoded:
        return ""
    return f"/api/store/assets/{quote(pack_id, safe='')}/{encoded}"


def _append_question_figures(stem: str, q: dict[str, Any], pack_id: str) -> tuple[str, list[str]]:
    """读取题目 JSON 的 figure/figures/image/images 字段并转为可渲染的 Markdown 图片引用写入题干。"""
    raw_figs: list[str] = []
    for key in ("figure", "figures", "image", "images"):
        val = q.get(key)
        if isinstance(val, str) and val.strip():
            raw_figs.append(val.strip())
        elif isinstance(val, list):
            for x in val:
                if isinstance(x, str) and x.strip():
                    raw_figs.append(x.strip())
                elif isinstance(x, dict) and str(x.get("path") or x.get("url") or "").strip():
                    raw_figs.append(str(x.get("path") or x.get("url")).strip())

    asset_urls: list[str] = []
    out_stem = stem
    for rf in raw_figs:
        url = _asset_url_for_rel(rf, pack_id)
        if not url:
            continue
        if url not in asset_urls:
            asset_urls.append(url)
        if url not in out_stem:
            out_stem = f"{out_stem.rstrip()}\n\n![题目附图]({url})"
    return out_stem, asset_urls

# 现有内置 5 套基础题库的学段/学科/标签元数据补充
_BUILTIN_BANK_META: dict[str, dict[str, Any]] = {
    "digital_embedded": {
        "stages": ["大学"],
        "subjects": ["数字电路", "嵌入式", "电子信息"],
        "tags": ["中文起步", "含解析"],
        "question_types": ["choice", "blank"],
        "difficulty": ["easy", "medium"],
    },
    "ds_algo": {
        "stages": ["大学", "考研"],
        "subjects": ["数据结构与算法"],
        "tags": ["中文起步", "含解析"],
        "question_types": ["choice", "numeric", "blank"],
        "difficulty": ["easy", "medium"],
    },
    "os_network": {
        "stages": ["大学", "考研"],
        "subjects": ["计算机系统"],
        "tags": ["中文起步", "含解析"],
        "question_types": ["choice", "numeric"],
        "difficulty": ["medium"],
    },
    "math_calculus": {
        "stages": ["大学", "考研"],
        "subjects": ["数学"],
        "tags": ["中文起步", "含解析"],
        "question_types": ["numeric", "choice", "short"],
        "difficulty": ["easy", "medium"],
    },
    "python_sql": {
        "stages": ["高中", "大学", "通用与职业"],
        "subjects": ["编程", "计算机系统"],
        "tags": ["中文起步", "含解析"],
        "question_types": ["choice", "blank"],
        "difficulty": ["easy", "medium"],
    },
}

_BUILTIN_KB_META: dict[str, dict[str, Any]] = {
    "kb_embedded": {"stages": ["大学"], "subjects": ["数字电路", "嵌入式", "电子信息"], "tags": ["内置精选", "中文讲义"]},
    "kb_ds_algo": {"stages": ["大学", "考研", "竞赛"], "subjects": ["数据结构与算法"], "tags": ["内置精选", "中文讲义"]},
    "kb_math": {"stages": ["大学", "考研"], "subjects": ["数学"], "tags": ["内置精选", "中文讲义"]},
    "kb_code_sql": {"stages": ["高中", "大学", "通用与职业"], "subjects": ["编程", "计算机系统"], "tags": ["内置精选", "中文讲义"]},
}

_IMG_MD_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def _project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _seed_packs_root() -> Path:
    return _project_root() / "knowweave-content-packs"


def _tracked_index_file() -> Path:
    return _seed_packs_root() / "store_catalog_index.json"


def _index_file() -> Path:
    return config.data_dir() / "store_catalog_index.json"


def _downloaded_kbs_dir() -> Path:
    return config.data_dir() / "downloaded_kbs"


def _load_index_json() -> dict[str, Any]:
    base: dict[str, Any] = {
        "schema_version": "2.0",
        "stages": [],
        "subjects": [],
        "seed_enrichment": {},
        "curated_stage_packs": [],
        "remote_packs": [],
        "link_only_entries": [],
    }
    tracked = _tracked_index_file()
    if tracked.exists():
        loaded = json.loads(tracked.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            base.update(loaded)
    local_override = _index_file()
    if local_override.exists():
        try:
            ov = json.loads(local_override.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            ov = {}
        if isinstance(ov, dict):
            for list_key in ("stages", "subjects"):
                merged = list(base.get(list_key) or [])
                for val in ov.get(list_key) or []:
                    if val not in merged:
                        merged.append(val)
                base[list_key] = merged
            enr = dict(base.get("seed_enrichment") or {})
            for k, v in (ov.get("seed_enrichment") or {}).items():
                if k not in enr:
                    enr[k] = v
            base["seed_enrichment"] = enr
            for item_key in ("curated_stage_packs", "remote_packs", "link_only_entries"):
                existing = list(base.get(item_key) or [])
                seen = {str(x.get("id") or "") for x in existing if isinstance(x, dict)}
                for x in ov.get(item_key) or []:
                    if isinstance(x, dict) and str(x.get("id") or "") not in seen:
                        existing.append(x)
                        seen.add(str(x.get("id") or ""))
                base[item_key] = existing
    return base


def _difficulty_band(d: Any) -> str:
    try:
        v = float(d) if d is not None else 0.5
    except (TypeError, ValueError):
        v = 0.5
    if v <= 0.35:
        return "easy"
    if v <= 0.65:
        return "medium"
    return "hard"


def _rewrite_relative_images(text: str, pack_id: str) -> str:
    """将题干/讲义中的相对图片路径（figures/... / images/...）映射为安全静态访问地址。"""
    if not text or "![" not in text:
        return text

    def _rep(m: re.Match[str]) -> str:
        alt, raw_url = m.group(1), m.group(2).strip()
        if re.match(r"^(?:https?:|data:|/)", raw_url, re.I):
            return m.group(0)
        clean_rel = raw_url.lstrip("./").replace("\\", "/")
        encoded = "/".join(quote(seg, safe="") for seg in clean_rel.split("/") if seg not in ("", ".", ".."))
        if not encoded:
            return m.group(0)
        safe_alt = (alt or "").strip() or "题目附图"
        return f"![{safe_alt}](/api/store/assets/{quote(pack_id, safe='')}/{encoded})"

    return _IMG_MD_RE.sub(_rep, text)


_BACKGROUND_TASKS: set[Any] = set()


def repair_empty_asset_image_alts() -> int:
    """修复历史上已导入题库里 alt 为空的 `![](/api/store/assets/...)`，清理历史 mock_fallback=1 毒化译文缓存，并按需触发历史整篇旧包版本化拆卡升级。"""
    purge_poisoned_translation_cache()
    try:
        import asyncio
        from . import pack_splitter as _ps

        status = _ps.get_upgrade_status()
        if status.get("pending_upgrades"):
            try:
                loop = asyncio.get_running_loop()
                task = loop.create_task(_ps.upgrade_legacy_monolithic_packs())
                _BACKGROUND_TASKS.add(task)
                task.add_done_callback(_BACKGROUND_TASKS.discard)
            except RuntimeError:
                log.debug("No active event loop while scheduling legacy pack split upgrade")
    except Exception:  # noqa: BLE001
        log.debug("跳过启动期旧包版本化拆卡检查", exc_info=True)
    rows = db.q("SELECT id, stem, explanation FROM questions WHERE stem LIKE '%![](/api/store/assets/%' OR explanation LIKE '%![](/api/store/assets/%'")
    fixed = 0
    for r in rows:
        new_stem = (r.get("stem") or "").replace("![](/api/store/assets/", "![题目附图](/api/store/assets/")
        new_exp = (r.get("explanation") or "").replace("![](/api/store/assets/", "![题目附图](/api/store/assets/")
        if new_stem != r.get("stem") or new_exp != r.get("explanation"):
            db.update("questions", "id", r["id"], {"stem": new_stem, "explanation": new_exp})
            fixed += 1
    return fixed


def _wikitext_to_markdown(raw: str, title: str = "") -> str:
    """将 Wikibooks MediaWiki 源码转换为干净易读的 Markdown（严格先列表后标题，避免 ## 被误转成 1. #）。"""
    s = (raw or "").replace("\r\n", "\n")
    s = re.sub(r"<!--[\s\S]*?-->", "", s)
    s = re.sub(r"</?nowiki\s*/?>", "", s, flags=re.I)
    s = re.sub(r"<math[^>]*>([\s\S]*?)</math>", lambda m: f"${m.group(1).strip()}$", s, flags=re.I)
    s = re.sub(
        r"<syntaxhighlight[^>]*lang=[\"']?([a-zA-Z0-9_+#-]+)[\"']?[^>]*>([\s\S]*?)</syntaxhighlight>",
        lambda m: f"\n```{m.group(1).lower()}\n{m.group(2).strip()}\n```\n",
        s,
        flags=re.I,
    )
    s = re.sub(r"<source[^>]*>([\s\S]*?)</source>", lambda m: f"\n```\n{m.group(1).strip()}\n```\n", s, flags=re.I)
    s = re.sub(r"<pre[^>]*>([\s\S]*?)</pre>", lambda m: f"\n```\n{m.group(1).strip()}\n```\n", s, flags=re.I)
    s = re.sub(r"<code[^>]*>([\s\S]*?)</code>", lambda m: f"`{m.group(1).strip()}`", s, flags=re.I)
    s = re.sub(r"<ref[^>]*>[\s\S]*?</ref>", "", s, flags=re.I)
    s = re.sub(r"<ref[^/>]*/>", "", s, flags=re.I)
    s = re.sub(r"\[\[(?:Category|分类|File|Image|文件|图像):[^\]]+\]\]", "", s, flags=re.I)
    # 剥离简单模板 {{...}}（最多三层）
    for _ in range(3):
        s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    # 先转换 MediaWiki 有序/无序列表（必须在 == 标题转 # 之前，否则 ## Heading 会被误写成 1. # Heading）
    s = re.sub(r"(?m)^\*\*\s+", "  - ", s)
    s = re.sub(r"(?m)^\*\s+", "- ", s)
    s = re.sub(r"(?m)^##\s+", "  1. ", s)
    s = re.sub(r"(?m)^#\s+", "1. ", s)
    # 粗体与斜体
    s = re.sub(r"'''([^'\n]+)'''", r"**\1**", s)
    s = re.sub(r"''([^'\n]+)''", r"*\1*", s)
    # 标题转换 ====== → ###### ... == → ##（去掉标题外层多余 ** 粗体并补齐空行便于分块）
    for level in range(6, 1, -1):
        eq = "=" * level

        def _heading_repl(m: re.Match[str], lv: int = level) -> str:
            inner = m.group(1).strip()
            inner = re.sub(r"^\*\*(.+)\*\*$", r"\1", inner).strip()
            return f"\n\n{'#' * lv} {inner}\n\n"

        s = re.sub(rf"(?m)^[ \t]*{eq}[ \t]*(.+?)[ \t]*{eq}[ \t]*$", _heading_repl, s)
    # 内部与外部链接
    s = re.sub(r"\[\[[^\]|]+\|([^\]]+)\]\]", r"\1", s)
    s = re.sub(r"\[\[([^\]]+)\]\]", r"\1", s)
    s = re.sub(r"\[(https?://[^\s\]]+)\s+([^\]]+)\]", r"[\2](\1)", s)
    # 定义列表与 HTML 容器清理
    s = re.sub(r"<dt[^>]*>([\s\S]*?)</dt>", r"\n**\1**\n", s, flags=re.I)
    s = re.sub(r"<dd[^>]*>([\s\S]*?)</dd>", r"- \1\n", s, flags=re.I)
    s = re.sub(r"</?(?:div|span|center|font|small|big|table|tr|td|th|br|p|dl|ul|ol|li|hr)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    if title and not s.startswith("#"):
        s = f"# {title}\n\n{s}"
    return s


def _enrich_exercism_test_cases(pack_dir: Path, q: dict[str, Any]) -> str:
    """为 Exercism 编程题提取 canonical-data.json 中的前 5 组代表性测试用例并保留在解析中。"""
    exp = str(q.get("explanation") or "").strip()
    qid = str(q.get("id") or "")
    slug = qid.replace("exercism-", "", 1).strip() if qid.startswith("exercism-") else ""
    if not slug:
        return exp
    cand = pack_dir / slug / "canonical-data.json"
    if not cand.exists():
        return exp
    try:
        raw = json.loads(cand.read_text(encoding="utf-8"))
        flat: list[dict[str, Any]] = []

        def _collect(cases: list[Any]) -> None:
            for c in cases or []:
                if not isinstance(c, dict):
                    continue
                if isinstance(c.get("cases"), list):
                    _collect(c["cases"])
                elif "input" in c and "expected" in c:
                    flat.append(c)

        _collect(raw.get("cases") or [])
        if not flat:
            return exp
        lines = [f"参考标准测试用例（共 {len(flat)} 组，节选前 {min(5, len(flat))} 组）："]
        for i, tc in enumerate(flat[:5], 1):
            desc = str(tc.get("description") or f"用例 {i}").strip()
            inp_s = json.dumps(tc.get("input"), ensure_ascii=False)
            exp_s = json.dumps(tc.get("expected"), ensure_ascii=False)
            lines.append(f"{i}. {desc}：输入 `{inp_s[:120]}` → 期望 `{exp_s[:120]}`")
        summary = "\n".join(lines)
        return f"{exp}\n\n{summary}".strip() if exp else summary
    except Exception:  # noqa: BLE001
        return exp


def _get_installed_map() -> dict[str, dict[str, Any]]:
    raw = db.get_setting(INSTALLED_SETTING_KEY, {}) or {}
    if not isinstance(raw, dict):
        return {}
    # 与真实题库/知识库表对齐校验，防止用户手动删除后残留虚假已安装状态
    valid_sets = {s["id"]: s for s in exercises.list_sets()}
    valid_kbs = {k["id"]: k for k in kb.list_kbs()}
    cleaned: dict[str, dict[str, Any]] = {}
    dirty = False
    for pid, rec in raw.items():
        if not isinstance(rec, dict):
            dirty = True
            continue
        ttype = rec.get("target_type")
        tid = rec.get("target_id")
        if ttype == "question_set" and tid in valid_sets:
            cnt = int(valid_sets[tid].get("count", 0) or 0)
            cleaned[pid] = {**rec, "current_count": cnt, "item_count": cnt}
        elif ttype == "kb" and tid in valid_kbs:
            cnt = int(valid_kbs[tid].get("doc_count", 0) or 0)
            cleaned[pid] = {**rec, "current_count": cnt, "item_count": cnt}
        else:
            dirty = True
    if dirty:
        db.set_setting(INSTALLED_SETTING_KEY, {k: {kk: vv for kk, vv in v.items() if kk not in ("current_count", "item_count")} for k, v in cleaned.items()})
    return cleaned


def _save_installed_record(pack_id: str, rec: dict[str, Any]) -> None:
    cur = db.get_setting(INSTALLED_SETTING_KEY, {}) or {}
    if not isinstance(cur, dict):
        cur = {}
    cur[pack_id] = rec
    db.set_setting(INSTALLED_SETTING_KEY, cur)


def _delete_installed_record(pack_id: str) -> None:
    cur = db.get_setting(INSTALLED_SETTING_KEY, {}) or {}
    if isinstance(cur, dict) and pack_id in cur:
        cur.pop(pack_id, None)
        db.set_setting(INSTALLED_SETTING_KEY, cur)


def _resolve_under_seed_root(rel_path: Any, *, expect_dir: bool = False) -> Path | None:
    """Strictly contain relative seed-pack paths under _seed_packs_root() (blocks .., absolute paths, and symlink escape)."""
    raw = str(rel_path or "").strip()
    if not raw or "\x00" in raw:
        return None
    norm = raw.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        return None
    if ".." in [seg for seg in norm.split("/") if seg]:
        return None
    seed_root = _seed_packs_root().resolve()
    try:
        cand = (seed_root / norm).resolve()
    except OSError:
        return None
    if cand == seed_root or not cand.is_relative_to(seed_root):
        return None
    if expect_dir:
        return cand if cand.is_dir() else None
    return cand if cand.is_file() else None


def _seed_entries(idx_cfg: dict[str, Any]) -> list[dict[str, Any]]:
    root = _seed_packs_root()
    mf = root / "MANIFEST.json"
    if not mf.exists():
        return []
    manifest = json.loads(mf.read_text(encoding="utf-8"))
    enrich_map = idx_cfg.get("seed_enrichment") or {}
    out: list[dict[str, Any]] = []
    for p in manifest.get("packs") or []:
        pid = str(p.get("id") or "").strip()
        if not pid:
            continue
        enr = enrich_map.get(pid) or {}
        kind = str(p.get("kind") or "quiz")
        qtypes = list(p.get("question_types") or [])
        tags = list(enr.get("tags") or [])
        if pid == "competition-joi-preliminary" and "竞赛" not in tags:
            tags.append("竞赛")
        if pid in ("digital-classic-kuphaldt", "exercism-classic", "digital-logic-zh") and "经典" not in tags:
            tags.append("经典")
        # 统计非图片可导入文档数（严格限制在种子根目录内）
        doc_count = 0
        if kind in ("notes", "worksheet") and p.get("local_path"):
            pdir = _resolve_under_seed_root(p["local_path"], expect_dir=True)
            if pdir is not None:
                doc_count = sum(
                    1
                    for f in pdir.rglob("*")
                    if f.is_file()
                    and f.resolve().is_relative_to(pdir)
                    and f.suffix.lower() in (".md", ".markdown", ".txt", ".wiki", ".pdf", ".html", ".htm")
                    and f.name.upper() != "LICENSE"
                )
        out.append({
            "id": pid,
            "title": str(p.get("title") or pid),
            "description": str(enr.get("description") or p.get("license_note") or p.get("title") or ""),
            "kind": kind,
            "stages": list(enr.get("stages") or ["大学"]),
            "subjects": list(enr.get("subjects") or p.get("subjects") or ["通用"]),
            "tags": tags,
            "topics": list(p.get("topics") or []),
            "question_types": qtypes,
            "difficulty": list(p.get("difficulty") or ["easy", "medium"]),
            "language": str(p.get("language") or "zh"),
            "origin": str(p.get("origin") or "imported"),
            "delivery": "builtin-seed",
            "license": str(p.get("license") or "开放许可"),
            "license_file": str(p.get("license_file") or enr.get("license_file") or ""),
            "license_url": str(enr.get("license_url") or ""),
            "license_note": str(p.get("license_note") or ""),
            "attribution": str(p.get("attribution") or p.get("source_url") or "知络种子内容包"),
            "source_url": str(p.get("source_url") or ""),
            "local_path": str(p.get("local_path") or ""),
            "questions_file": str(p.get("questions_file") or ""),
            "import_formats": list(p.get("import_formats") or []),
            "question_count": int(p.get("question_count") or 0),
            "doc_count": int(doc_count),
            "size_bytes": int(p.get("size_bytes") or 0),
            "offline_ready": True,
        })
    return out


def _builtin_app_entries() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    # 1) FOUNDATION_QUESTION_BANKS（5 套）
    for b in exercises.FOUNDATION_QUESTION_BANKS:
        bid = b["id"]
        meta = _BUILTIN_BANK_META.get(bid) or {}
        items = b.get("items") or []
        out.append({
            "id": f"builtin-bank-{bid}",
            "builtin_bank_id": bid,
            "title": b["title"],
            "description": b.get("description") or "",
            "kind": "quiz",
            "stages": list(meta.get("stages") or ["大学"]),
            "subjects": list(meta.get("subjects") or [b.get("category") or "通用"]),
            "tags": list(meta.get("tags") or ["内置起步"]),
            "question_types": list(meta.get("question_types") or ["choice"]),
            "difficulty": list(meta.get("difficulty") or ["easy", "medium"]),
            "language": "zh",
            "origin": "authored",
            "delivery": "builtin-app",
            "license": "原创（知络内置起步题库）",
            "license_file": "",
            "license_url": "",
            "attribution": "知络 KnowWeave 内置题库",
            "source_url": "",
            "import_formats": ["json"],
            "question_count": len(items),
            "doc_count": 0,
            "size_bytes": len(json.dumps(items, ensure_ascii=False).encode("utf-8")),
            "offline_ready": True,
        })

    # 2) FOUNDATION_KBS（4 套）
    for c in kb_catalog.FOUNDATION_KBS:
        cid = c["catalog_id"]
        meta = _BUILTIN_KB_META.get(cid) or {}
        docs = c.get("docs") or []
        total_b = sum(len(str(d.get("text") or "").encode("utf-8")) for d in docs)
        out.append({
            "id": f"builtin-kb-{cid}",
            "builtin_kb_id": cid,
            "title": c["name"],
            "description": c.get("description") or "",
            "kind": "notes",
            "stages": list(meta.get("stages") or ["大学"]),
            "subjects": list(meta.get("subjects") or [c.get("category") or "通用"]),
            "tags": list(meta.get("tags") or ["内置精选"]),
            "question_types": [],
            "difficulty": ["easy", "medium"],
            "language": "zh",
            "origin": "authored",
            "delivery": "builtin-app",
            "license": "原创（知络内置精选讲义）",
            "license_file": "",
            "license_url": "",
            "attribution": "知络 KnowWeave 内置知识库",
            "source_url": "",
            "import_formats": ["kb-document"],
            "question_count": 0,
            "doc_count": len(docs),
            "size_bytes": total_b,
            "offline_ready": True,
        })

    # 3) backend/data/downloaded_kbs/ 本地已有讲义合集
    dl_dir = _downloaded_kbs_dir()
    if dl_dir.exists():
        md_files = sorted(f for f in dl_dir.rglob("*.md") if f.is_file())
        if md_files:
            total_b = sum(f.stat().st_size for f in md_files)
            out.append({
                "id": "local-kb-downloaded-cs-core",
                "title": f"本地内置讲义合集：算法图论、离散数学、OS、数据库与数学建模（{len(md_files)} 篇）",
                "description": "知络预置的本地 Markdown 核心讲义合集，覆盖图论最短路、动态规划、离散数学、操作系统、B+树数据库、TCP/IP、数电与数学建模，完全离线秒导。",
                "kind": "notes",
                "stages": ["大学", "考研", "竞赛"],
                "subjects": ["数据结构与算法", "计算机系统", "数学", "数字电路"],
                "tags": ["经典", "中文讲义", "离线可用"],
                "question_types": [],
                "difficulty": ["medium", "hard"],
                "language": "zh",
                "origin": "imported",
                "delivery": "builtin-app",
                "license": "多源开放许可（含 CC BY-SA 4.0 / CC BY-NC-SA 4.0 / GFDL 等，详见各文档头声明，仅限个人学习非商用）",
                "license_file": "",
                "license_url": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
                "attribution": "各篇讲义遵循原作者与原项目许可协议（含 OI-Wiki、Hello 算法、Datawhale 等，署名与条款详见每篇文档头部元数据）",
                "source_url": "https://oi-wiki.org/",
                "import_formats": ["kb-document"],
                "question_count": 0,
                "doc_count": len(md_files),
                "size_bytes": total_b,
                "offline_ready": True,
            })
    return out


def _normalize_remote_or_link_item(raw: dict[str, Any], default_delivery: str) -> dict[str, Any]:
    rfiles = list(raw.get("remote_files") or [])
    if raw.get("download_url") and not rfiles:
        rf_entry: dict[str, Any] = {
            "title": str(raw.get("title") or "").strip() or str(raw.get("id") or "").strip(),
            "url": str(raw["download_url"]),
            "fmt": str(raw.get("format") or "json"),
        }
        if raw.get("sha256"):
            rf_entry["sha256"] = str(raw["sha256"]).strip()
        rfiles = [rf_entry]
    return {
        "id": str(raw.get("id") or "").strip(),
        "title": str(raw.get("title") or "").strip(),
        "description": str(raw.get("description") or "").strip(),
        "kind": str(raw.get("kind") or ("link-only" if default_delivery == "link-only" else "notes")),
        "stages": list(raw.get("stages") or ["通用与职业"]),
        "subjects": list(raw.get("subjects") or ["通用"]),
        "tags": list(raw.get("tags") or []),
        "topics": list(raw.get("topics") or []),
        "question_types": list(raw.get("question_types") or []),
        "difficulty": list(raw.get("difficulty") or ["easy", "medium"]),
        "language": str(raw.get("language") or "zh"),
        "origin": str(raw.get("origin") or ("link-only" if default_delivery == "link-only" else "imported")),
        "delivery": str(raw.get("delivery") or default_delivery),
        "license": str(raw.get("license") or "未标注许可（仅外链）"),
        "license_file": str(raw.get("license_file") or ""),
        "license_url": str(raw.get("license_url") or ""),
        "attribution": str(raw.get("attribution") or ""),
        "source_url": str(raw.get("source_url") or ""),
        "import_formats": list(raw.get("import_formats") or (["link-only"] if default_delivery == "link-only" else [])),
        "question_count": int(raw.get("question_count") or 0),
        "doc_count": int(raw.get("doc_count") or len(rfiles)),
        "size_bytes": int(raw.get("size_bytes") or 0),
        "remote_files": rfiles,
        "sample_questions": list(raw.get("sample_questions") or []),
        "sample_docs": list(raw.get("sample_docs") or []),
        "offline_ready": False,
    }


def get_remote_indexes() -> list[dict[str, Any]]:
    raw = db.get_setting(REMOTE_INDEX_SETTING_KEY, []) or []
    out: list[dict[str, Any]] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, str) and item.strip():
            out.append({"url": item.strip(), "label": "", "enabled": True})
        elif isinstance(item, dict) and str(item.get("url") or "").strip():
            out.append({
                "url": str(item["url"]).strip(),
                "label": str(item.get("label") or "").strip()[:60],
                "enabled": bool(item.get("enabled", True)),
            })
    return out


def save_remote_indexes(items: list[dict[str, Any] | str]) -> list[dict[str, Any]]:
    allow_lan = net_guard.get_privacy_flags()["allow_lan_webdav"]
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for it in items or []:
        url = str(it.get("url") if isinstance(it, dict) else it or "").strip()
        if not url or url in seen:
            continue
        ok, err_code, err_params = net_guard.validate_outbound_url_detail(url, allow_lan=allow_lan)
        if not ok:
            raise DomainValueError(err_code or "ERR_SSRF_BLOCKED", params=err_params)
        seen.add(url)
        cleaned.append({
            "url": url,
            "label": str(it.get("label") or "").strip()[:60] if isinstance(it, dict) else "",
            "enabled": bool(it.get("enabled", True)) if isinstance(it, dict) else True,
        })
    db.set_setting(REMOTE_INDEX_SETTING_KEY, cleaned)
    return cleaned


async def _fetch_custom_remote_index_entries() -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    entries: list[dict[str, Any]] = []
    warnings: list[dict[str, str]] = []
    remotes = [r for r in get_remote_indexes() if r.get("enabled")]
    if not remotes:
        return entries, warnings
    flags = net_guard.get_privacy_flags()
    if flags["airgapped"]:
        return entries, [{"url": "", "error": "已开启纯断网模式，已跳过远程目录拉取"}]
    allow_lan = flags["allow_lan_webdav"]
    async with httpx.AsyncClient(timeout=8.0, follow_redirects=False, headers=STORE_HTTP_HEADERS) as cli:
        for r in remotes:
            url = r["url"]
            try:
                resp = await net_guard.safe_request(cli, "GET", url, allow_lan=allow_lan)
                resp.raise_for_status()
                data = resp.json()
                packs = data.get("packs") or data.get("remote_packs") or (data if isinstance(data, list) else [])
                for raw in packs:
                    if not isinstance(raw, dict) or not raw.get("id") or not raw.get("title"):
                        continue
                    default_del = "remote-fetch" if raw.get("remote_files") or raw.get("download_url") else "link-only"
                    item = _normalize_remote_or_link_item(raw, default_del)
                    # Untrusted remote indexes MUST NEVER escalate to builtin-seed/builtin-app or reference local files
                    if item.get("delivery") not in ("remote-fetch", "link-only"):
                        item["delivery"] = default_del
                    item["license_file"] = ""
                    item.pop("local_path", None)
                    item.pop("questions_file", None)
                    item.pop("builtin_docs", None)
                    item.pop("builtin_kb_id", None)
                    item.pop("builtin_bank_id", None)
                    item["remote_index_url"] = url
                    entries.append(item)
            except Exception as e:  # noqa: BLE001
                warnings.append({"url": url, "error": f"拉取远程目录失败：{type(e).__name__}"})
    return entries, warnings


def _load_all_entries_sync() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    idx_cfg = _load_index_json()
    entries: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _add(it: dict[str, Any]) -> None:
        pid = it.get("id")
        if pid and pid not in seen_ids:
            seen_ids.add(pid)
            entries.append(it)

    for it in _seed_entries(idx_cfg):
        _add(it)
    for it in _builtin_app_entries():
        _add(it)
    for raw in idx_cfg.get("curated_stage_packs") or []:
        if not isinstance(raw, dict) or not raw.get("id"):
            continue
        bdocs = list(raw.get("builtin_docs") or [])
        total_b = sum(len(str(d.get("text") or "").encode("utf-8")) for d in bdocs if isinstance(d, dict))
        item = _normalize_remote_or_link_item(raw, "builtin-app")
        item["delivery"] = "builtin-app"
        item["offline_ready"] = True
        item["doc_count"] = int(raw.get("doc_count") or len(bdocs))
        item["size_bytes"] = int(raw.get("size_bytes") or total_b)
        item["builtin_docs"] = bdocs
        item["pack_version"] = int(raw.get("pack_version") or 2)
        _add(item)
    for raw in idx_cfg.get("remote_packs") or []:
        _add(_normalize_remote_or_link_item(raw, "remote-fetch"))
    for raw in idx_cfg.get("link_only_entries") or []:
        _add(_normalize_remote_or_link_item(raw, "link-only"))

    return entries, idx_cfg


def _profile_keywords() -> tuple[set[str], str]:
    """提取用户学段、专业、跨科轨道与活跃目标关键词，仅用于排序加权与推荐徽标，绝不隐藏任何内容。"""
    prefs = db.get_setting("user_preferences", {}) or {}
    prof = prefs.get("profile") or {}
    tokens: list[str] = [
        str(prof.get("stage") or ""),
        str(prof.get("major") or ""),
        " ".join(str(x) for x in (prof.get("learning_tracks") or [])),
    ]
    for g in db.q("SELECT title, concepts FROM goals WHERE active=1"):
        tokens.append(str(g.get("title") or ""))
        tokens.append(str(g.get("concepts") or ""))
    joined = " ".join(tokens).lower()
    kws: set[str] = set()
    mapping = [
        (("幼儿园", "学前", "启蒙"), "幼儿园"),
        (("小学",), "小学"),
        (("初中", "中考"), "初中"),
        (("高中", "高考", "高一", "高二", "高三"), "高中"),
        (("大学", "本科", "大一", "大二", "大三", "大四"), "大学"),
        (("考研", "研究生", "408"), "考研"),
        (("竞赛", "奥赛", "oi", "acm", "蓝桥", "csp"), "竞赛"),
        (("英语", "四级", "六级", "雅思", "托福", "cet", "外语"), "英语与外语"),
        (("电子", "数电", "数字电路", "逻辑"), "数字电路"),
        (("嵌入式", "stm32", "单片机", "硬件", "mcu"), "嵌入式"),
        (("电子", "通信", "自动化", "电气"), "电子信息"),
        (("数据结构", "算法", "图论", "树", "dp"), "数据结构与算法"),
        (("编程", "python", "c++", "c语言", "sql", "代码", "软件", "计算机"), "编程"),
        (("操作系统", "计网", "计算机网络", "数据库", "组成原理", "计算机"), "计算机系统"),
        (("数学", "微积分", "高数", "线代", "概率"), "数学"),
        (("物理", "力学", "电磁"), "物理"),
        (("化学",), "化学"),
        (("生物",), "生物"),
        (("语文", "文言文"), "语文"),
        (("历史",), "历史"),
        (("地理",), "地理"),
        (("政治",), "政治"),
    ]
    for triggers, canonical in mapping:
        if any(t in joined for t in triggers):
            kws.add(canonical)
    summary = " / ".join(x for x in (prof.get("stage"), prof.get("major")) if x) or ""
    return kws, summary


def _score_relevance(item: dict[str, Any], user_kws: set[str]) -> int:
    if not user_kws:
        return 0
    score = 0
    for s in item.get("subjects") or []:
        if s in user_kws:
            score += 3
    for st in item.get("stages") or []:
        if st in user_kws:
            score += 2
    if item.get("delivery") in ("builtin-seed", "builtin-app"):
        score += 1
    return score


async def list_catalog(
    *,
    q: str = "",
    kind: str = "",
    stage: str = "",
    subject: str = "",
    difficulty: str = "",
    qtype: str = "",
    language: str = "",
    origin: str = "",
    license_q: str = "",
    installed_only: bool = False,
    sort: str = "recommended",
) -> dict[str, Any]:
    entries, idx_cfg = _load_all_entries_sync()
    remote_extra, remote_warnings = await _fetch_custom_remote_index_entries()
    seen_ids = {e["id"] for e in entries}
    for re_item in remote_extra:
        if re_item["id"] not in seen_ids:
            seen_ids.add(re_item["id"])
            entries.append(re_item)

    installed_map = _get_installed_map()
    user_kws, profile_hint = _profile_keywords()

    # 补充安装状态与推荐标记（不隐藏任何包）
    enriched: list[dict[str, Any]] = []
    for item in entries:
        pid = item["id"]
        inst = installed_map.get(pid)
        rel = _score_relevance(item, user_kws)
        enriched.append({
            **item,
            "installed": bool(inst),
            "installed_info": inst,
            "recommended": rel >= 3,
            "relevance_score": rel,
        })

    # 统计全目录维面（用于前端筛选胶囊，始终展示全目录可用选项）
    all_stages = list(idx_cfg.get("stages") or [])
    all_subjects = list(idx_cfg.get("subjects") or [])
    for e in enriched:
        for st in e.get("stages") or []:
            if st not in all_stages:
                all_stages.append(st)
        for sb in e.get("subjects") or []:
            if sb not in all_subjects:
                all_subjects.append(sb)
    all_licenses = sorted({_canonical_license(e.get("license") or "") for e in enriched if _canonical_license(e.get("license") or "")})

    # 执行用户主动筛选
    q_low = (q or "").strip().lower()
    filtered: list[dict[str, Any]] = []
    for e in enriched:
        if kind and e.get("kind") != kind:
            continue
        if stage and stage not in (e.get("stages") or []):
            continue
        if subject and subject not in (e.get("subjects") or []):
            continue
        if difficulty and difficulty not in (e.get("difficulty") or []):
            continue
        if qtype:
            tags = e.get("tags") or []
            qts = e.get("question_types") or []
            if qtype == "classic":
                if "经典" not in tags:
                    continue
            elif qtype == "competition":
                if "竞赛" not in tags and "竞赛" not in (e.get("stages") or []):
                    continue
            elif qtype not in qts:
                continue
        if language and e.get("language") != language:
            continue
        if origin and e.get("origin") != origin:
            continue
        if license_q and not _license_matches(str(e.get("license") or ""), license_q):
            continue
        if installed_only and not e.get("installed"):
            continue
        if q_low:
            hay = " ".join([
                e.get("title", ""),
                e.get("description", ""),
                " ".join(e.get("subjects") or []),
                " ".join(e.get("stages") or []),
                " ".join(e.get("tags") or []),
                " ".join(e.get("topics") or []),
                e.get("attribution", ""),
                e.get("license", ""),
            ]).lower()
            if q_low not in hay:
                continue
        filtered.append(e)

    # 排序
    if sort == "questions":
        filtered.sort(key=lambda x: (-int(x.get("question_count") or 0), -int(x.get("doc_count") or 0), x["title"]))
    elif sort == "installed":
        filtered.sort(key=lambda x: (0 if x.get("installed") else 1, -x.get("relevance_score", 0), x["title"]))
    else:
        # 默认推荐排序：用户相关学科/学段优先，其次离线可用种子包，再其次远程开放包，最后仅外链
        deliv_rank = {"builtin-seed": 0, "builtin-app": 1, "remote-fetch": 2, "link-only": 3}
        filtered.sort(
            key=lambda x: (
                0 if x.get("recommended") else 1,
                -int(x.get("relevance_score") or 0),
                deliv_rank.get(x.get("delivery", "link-only"), 9),
                -int(x.get("question_count") or 0),
                x["title"],
            )
        )

    total_seed_questions = sum(int(e.get("question_count") or 0) for e in enriched if e.get("delivery") == "builtin-seed")
    total_all_questions = sum(int(e.get("question_count") or 0) for e in enriched)
    total_all_docs = sum(int(e.get("doc_count") or 0) for e in enriched)

    return {
        "schema_version": idx_cfg.get("schema_version", "1.0"),
        "seed_available": _seed_packs_root().exists(),
        "profile_hint": profile_hint,
        "total_catalog": len(enriched),
        "filtered_count": len(filtered),
        "installed_count": sum(1 for e in enriched if e.get("installed")),
        "stats": {
            "seed_questions": total_seed_questions,
            "catalog_questions": total_all_questions,
            "catalog_docs": total_all_docs,
            "link_only_count": sum(1 for e in enriched if e.get("kind") == "link-only"),
            "reference_count": sum(1 for e in enriched if e.get("kind") == "reference"),
        },
        "facets": {
            "stages": all_stages,
            "subjects": all_subjects,
            "kinds": [
                {"id": "quiz", "label": "开放题库"},
                {"id": "code-practice", "label": "编程练习"},
                {"id": "notes", "label": "开放讲义与资料"},
                {"id": "worksheet", "label": "PDF 练习册"},
                {"id": "reference", "label": "基础文献参考箱"},
                {"id": "link-only", "label": "外部优质站点"},
            ],
            "difficulties": [
                {"id": "easy", "label": "基础入门"},
                {"id": "medium", "label": "进阶提升"},
                {"id": "hard", "label": "挑战/竞赛"},
            ],
            "question_types": [
                {"id": "classic", "label": "经典题型"},
                {"id": "competition", "label": "竞赛题"},
                {"id": "choice", "label": "选择题"},
                {"id": "short", "label": "简答/问答"},
                {"id": "programming", "label": "编程题"},
                {"id": "numeric", "label": "数值计算"},
                {"id": "blank", "label": "填空题"},
            ],
            "languages": [
                {"id": "zh", "label": "中文"},
                {"id": "en", "label": "英文"},
                {"id": "ja", "label": "日文"},
                {"id": "bilingual", "label": "双语"},
            ],
            "origins": [
                {"id": "imported", "label": "开源导入"},
                {"id": "authored", "label": "知络原创补充"},
                {"id": "link-only", "label": "仅外链导航"},
            ],
            "licenses": all_licenses,
        },
        "remote_indexes": get_remote_indexes(),
        "remote_warnings": remote_warnings,
        "items": filtered,
    }


def _find_entry_sync(pack_id: str) -> dict[str, Any] | None:
    entries, _ = _load_all_entries_sync()
    for e in entries:
        if e["id"] == pack_id:
            return e
    return None


def _load_seed_questions(item: dict[str, Any]) -> list[dict[str, Any]]:
    qf = item.get("questions_file")
    if not qf:
        return []
    full_path = _resolve_under_seed_root(qf, expect_dir=False)
    if full_path is None:
        return []
    raw = json.loads(full_path.read_text(encoding="utf-8"))
    qs = raw.get("questions") if isinstance(raw, dict) else raw
    if not isinstance(qs, list):
        return []
    pid = item["id"]
    pack_dir = _resolve_under_seed_root(item.get("local_path"), expect_dir=True)
    is_prog = pid in ("competition-joi-preliminary", "exercism-classic") or "programming" in (item.get("question_types") or [])
    out: list[dict[str, Any]] = []
    for q in qs:
        if not isinstance(q, dict):
            continue
        stem = _rewrite_relative_images(str(q.get("stem") or q.get("question") or "").strip(), pid)
        if not stem:
            continue
        stem, fig_urls = _append_question_figures(stem, q, pid)
        exp = _rewrite_relative_images(str(q.get("explanation") or "").strip(), pid)
        if pid == "exercism-classic" and pack_dir is not None:
            exp = _enrich_exercism_test_cases(pack_dir, {**q, "explanation": exp})
        qtype = "programming" if is_prog else str(q.get("qtype") or "short")
        if qtype not in exercises.QTYPES:
            qtype = "short"
        out.append({
            "stem": stem,
            "figure": fig_urls[0] if fig_urls else "",
            "figures": fig_urls,
            "qtype": qtype,
            "options": list(q.get("options") or []),
            "answer": str(q.get("answer") or ""),
            "explanation": exp,
            "concepts": list(q.get("concepts") or item.get("subjects") or []),
            "difficulty": float(q.get("difficulty") if q.get("difficulty") is not None else 0.5),
            "source": str(q.get("source") or f"{item['title']} ({item['license']})"),
            "source_url": str(q.get("source_url") or item.get("source_url") or ""),
            "_pack_id": pid,
            "_license": item.get("license", ""),
            "_attribution": item.get("attribution", ""),
            "_origin": str(q.get("origin") or item.get("origin") or "imported"),
            "_language": str(q.get("language") or item.get("language") or "zh"),
            "_subjects": list(item.get("subjects") or []),
            "_stages": list(item.get("stages") or []),
            "_tags": list(item.get("tags") or []),
        })
    return out


async def get_pack_detail(pack_id: str) -> dict[str, Any]:
    item = _find_entry_sync(pack_id)
    if not item:
        extra, _ = await _fetch_custom_remote_index_entries()
        item = next((x for x in extra if x["id"] == pack_id), None)
    if not item:
        raise DomainKeyError("ERR_STORE_PACK_NOT_FOUND", params={"pack_id": pack_id})

    installed_map = _get_installed_map()
    inst = installed_map.get(pack_id)

    license_text = ""
    if item.get("license_file"):
        lf = _resolve_under_seed_root(item["license_file"], expect_dir=False)
        if lf is not None:
            license_text = lf.read_text(encoding="utf-8", errors="replace")[:4000]
    if not license_text:
        canon_lic = _canonical_license(item.get("license") or "")
        fallback_map = {
            "CC BY-SA 4.0": "licenses/joi-md_CC-BY-SA-4.0.txt",
            "CC BY 1.0": "licenses/kuphaldt-socratic_CC-BY-1.0_notice.txt",
            "MIT": "licenses/dsh-digital-logic-lectern_MIT.txt",
        }
        for key, rel_lf in fallback_map.items():
            if _license_matches(canon_lic, key):
                cand = _seed_packs_root() / rel_lf
                if cand.exists():
                    license_text = cand.read_text(encoding="utf-8", errors="replace")[:4000]
                    break
    if not license_text:
        if item.get("origin") == "authored":
            license_text = (
                "知络 KnowWeave 原创学习内容许可说明\n\n"
                "本资源包由知络项目原创编写或结构化整理，仅供学习者在知络应用内免费学习、自测复习与个人笔记整理使用。\n"
                "内容不搬运第三方受版权保护的考试真题原卷，可自由导入、编辑与移除。"
            )
        elif item.get("origin") == "link-only":
            license_text = (
                f"外部网站合规说明（{item.get('license') or '仅外链'}）\n\n"
                "该资源受原站用户协议或非商业/再分发许可限制，知络仅提供官方入口跳转，不在本地下载、缓存或再分发其正文与题面。"
            )

    samples: list[dict[str, Any]] = []
    sample_docs: list[dict[str, str]] = []

    if item.get("delivery") == "builtin-seed":
        if item.get("questions_file"):
            qs = _load_seed_questions(item)
            for q in qs[:4]:
                samples.append({
                    "stem": q["stem"][:420],
                    "qtype": q["qtype"],
                    "options": q["options"][:6],
                    "answer": q["answer"][:180],
                    "difficulty": q["difficulty"],
                    "concepts": q["concepts"][:4],
                })
        elif item.get("local_path"):
            pdir = _resolve_under_seed_root(item["local_path"], expect_dir=True)
            if pdir is not None:
                files = sorted(
                    f for f in pdir.rglob("*")
                    if f.is_file() and f.suffix.lower() in (".md", ".markdown", ".txt", ".wiki", ".pdf", ".html")
                    and f.name.upper() != "LICENSE"
                )
                for f in files[:6]:
                    excerpt = ""
                    if f.suffix.lower() in (".md", ".markdown", ".txt", ".wiki"):
                        raw = f.read_text(encoding="utf-8", errors="replace")
                        if f.suffix.lower() == ".wiki":
                            raw = _wikitext_to_markdown(raw, f.stem)
                        excerpt = raw[:240].strip()
                    else:
                        excerpt = f"PDF 练习册文档（{round(f.stat().st_size / 1024, 1)} KB），导入时自动按页抽取全文至知识库。"
                    sample_docs.append({"title": f.stem, "filename": f.name, "excerpt": excerpt})
    elif item.get("delivery") == "builtin-app":
        if item.get("builtin_bank_id"):
            bank = next((b for b in exercises.FOUNDATION_QUESTION_BANKS if b["id"] == item["builtin_bank_id"]), None)
            if bank:
                for q in (bank.get("items") or [])[:4]:
                    samples.append({
                        "stem": q["stem"][:420],
                        "qtype": q["qtype"],
                        "options": q.get("options") or [],
                        "answer": q.get("answer") or "",
                        "difficulty": q.get("difficulty", 0.5),
                        "concepts": q.get("concepts") or [],
                    })
        elif item.get("builtin_kb_id"):
            c = next((x for x in kb_catalog.FOUNDATION_KBS if x["catalog_id"] == item["builtin_kb_id"]), None)
            if c:
                for d in (c.get("docs") or [])[:5]:
                    sample_docs.append({"title": d["title"], "filename": d["source"], "excerpt": str(d.get("text") or "")[:220]})
        elif item.get("builtin_docs"):
            for d in (item.get("builtin_docs") or [])[:5]:
                if isinstance(d, dict):
                    sample_docs.append({
                        "title": str(d.get("title") or "文档"),
                        "filename": str(d.get("source") or ""),
                        "excerpt": str(d.get("text") or "")[:220],
                    })
        elif pack_id == "local-kb-downloaded-cs-core":
            dl_dir = _downloaded_kbs_dir()
            if dl_dir.exists():
                for f in sorted(dl_dir.rglob("*.md"))[:6]:
                    sample_docs.append({"title": f.stem, "filename": f.name, "excerpt": f.read_text(encoding="utf-8", errors="replace")[:220]})
    else:
        for sq in item.get("sample_questions") or []:
            samples.append(sq)
        for sd in item.get("sample_docs") or []:
            if isinstance(sd, str):
                sample_docs.append({"title": sd, "filename": "", "excerpt": ""})
            elif isinstance(sd, dict):
                sample_docs.append(sd)

    return {
        **item,
        "installed": bool(inst),
        "installed_info": inst,
        "license_text": license_text,
        "sample_questions": samples,
        "sample_docs": sample_docs,
    }


def _parse_open_quiz_commons(raw: Any, source: str, source_url: str) -> list[dict[str, Any]]:
    rows = raw if isinstance(raw, list) else (raw.get("questions") or raw.get("data") or [] if isinstance(raw, dict) else [])
    out: list[dict[str, Any]] = []
    letters = "ABCDEFGH"
    for r in rows:
        if not isinstance(r, dict):
            continue
        stem = str(r.get("q") or r.get("question") or r.get("stem") or r.get("prompt") or "").strip()
        if not stem:
            continue
        opts = r.get("o") if r.get("o") is not None else (r.get("options") if r.get("options") is not None else r.get("choices"))
        if isinstance(opts, dict):
            opts = [str(v).strip() for v in opts.values() if str(v).strip()]
        elif isinstance(opts, list):
            opts = [str(x).strip() for x in opts if str(x).strip()]
        else:
            opts = []
        ans_raw = r.get("a")
        if ans_raw is None:
            ans_raw = r.get("answer")
        if ans_raw is None:
            ans_raw = r.get("correct")
        ans = ""
        if isinstance(ans_raw, bool):
            ans = "A" if ans_raw else "B"
        elif isinstance(ans_raw, int) and 0 <= ans_raw < len(letters):
            ans = letters[ans_raw]
        elif isinstance(ans_raw, str):
            ans = ans_raw.strip()
            if ans in opts:
                ans = letters[opts.index(ans)]
            elif ans.isdigit() and 0 <= int(ans) < len(letters):
                ans = letters[int(ans)]
        exp = str(r.get("e") or r.get("explanation") or "").strip()
        out.append({
            "stem": stem,
            "qtype": "choice" if len(opts) >= 2 else "short",
            "options": opts,
            "answer": ans,
            "explanation": exp,
            "concepts": [str(r.get("topic") or "Python")],
            "difficulty": 0.4,
            "source": source,
            "source_url": source_url,
        })
    return out


def _parse_qwerty_vocab(raw: Any, limit: int, source: str, source_url: str) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) < 4:
        return []
    valid = [x for x in raw if isinstance(x, dict) and x.get("name") and isinstance(x.get("trans"), list) and x["trans"]]
    if len(valid) < 4:
        return []
    rng = random.Random(42)
    pool = valid[: max(limit * 3, 200)]
    chosen = pool[:limit]
    all_trans = ["；".join(str(t).strip() for t in x["trans"][:2]) for x in pool]
    letters = "ABCD"
    out: list[dict[str, Any]] = []
    for idx, w in enumerate(chosen):
        word = str(w["name"]).strip()
        correct_tr = "；".join(str(t).strip() for t in w["trans"][:2])
        phonetic = str(w.get("usphone") or w.get("ukphone") or "").strip()
        distractors = [t for t in all_trans if t != correct_tr]
        rng.shuffle(distractors)
        opts = [correct_tr] + distractors[:3]
        rng.shuffle(opts)
        ans_letter = letters[opts.index(correct_tr)]
        ph_part = f"（音标：/{phonetic}/）" if phonetic else ""
        out.append({
            "stem": f"英语单词「{word}」最常见的中文释义是？{ph_part}",
            "qtype": "choice",
            "options": opts,
            "answer": ans_letter,
            "explanation": f"{word} {ph_part}：{correct_tr}",
            "concepts": ["英语词汇", "CET-4"],
            "difficulty": 0.35 if idx < limit // 2 else 0.5,
            "source": source,
            "source_url": source_url,
        })
    return out


_RAW_GH_RE = re.compile(r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.+)$", re.I)

_STORE_REMOTE_TIMEOUT = httpx.Timeout(connect=4.5, read=12.0, write=10.0, pool=6.0)
_STORE_STREAM_CHUNK_BYTES = 32 * 1024
_STORE_MAX_CONCURRENT_DOWNLOADS = 5
_MIRROR_FAIL_COOLDOWN_SEC = 300.0
_MAX_DOWNLOAD_JOBS = 40
_ACTIVE_JOB_STATUSES = frozenset({"queued", "downloading", "indexing"})

# 进程内镜像线路亲和与冷却表：{mirror_label: {"ewma_ms": float, "fail_until": float, "last_ok": float}}
_MIRROR_AFFINITY: dict[str, dict[str, float]] = {}


def _utc_iso_now() -> str:
    return config.utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def _candidate_remote_urls(url: str) -> list[str]:
    """为 raw.githubusercontent.com 自动附加 jsDelivr 开源镜像回退，提升国内网络下载成功率。"""
    u = str(url or "").strip()
    if not u:
        return []
    urls = [u]
    m = _RAW_GH_RE.match(u)
    if m:
        owner, repo, branch, path = m.groups()
        mirror = f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}"
        if mirror not in urls:
            urls.append(mirror)
    return urls


def _infer_mirror_label(url: str) -> str:
    host = (urlparse(str(url or "").strip()).hostname or "").lower()
    if host == "cdn.jsdelivr.net":
        return "jsDelivr CDN"
    if host == "fastly.jsdelivr.net":
        return "Fastly jsDelivr"
    if host == "raw.githubusercontent.com":
        return "GitHub Raw"
    if "wikibooks.org" in host:
        return "Wikibooks"
    return "直连源"


def _record_mirror_result(label: str, *, ok: bool, latency_ms: float = 0.0) -> None:
    if not label:
        return
    now_m = time.monotonic()
    rec = _MIRROR_AFFINITY.get(label)
    if rec is None:
        rec = {"ewma_ms": 0.0, "fail_until": 0.0, "last_ok": 0.0}
        _MIRROR_AFFINITY[label] = rec
    if ok:
        prev = rec.get("ewma_ms", 0.0)
        lat = max(1.0, float(latency_ms or 1.0))
        rec["ewma_ms"] = lat if prev <= 0.0 else (0.65 * prev + 0.35 * lat)
        rec["fail_until"] = 0.0
        rec["last_ok"] = now_m
    else:
        rec["fail_until"] = now_m + _MIRROR_FAIL_COOLDOWN_SEC


def _ordered_mirror_candidates(url: str) -> list[tuple[str, str]]:
    """生成国内 CDN 优先 + 会话最快线路记忆排序的候选列表 [(mirror_label, candidate_url), ...]。"""
    u = str(url or "").strip()
    if not u:
        return []
    m = _RAW_GH_RE.match(u)
    if not m:
        return [(_infer_mirror_label(u), u)]
    owner, repo, branch, path = m.groups()
    base: list[tuple[str, str]] = [
        ("jsDelivr CDN", f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}"),
        ("Fastly jsDelivr", f"https://fastly.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}"),
        ("GitHub Raw", u),
    ]
    now_m = time.monotonic()

    def _sort_key(item: tuple[int, tuple[str, str]]) -> tuple[int, float, int]:
        idx, (label, _cand_url) = item
        rec = _MIRROR_AFFINITY.get(label)
        if rec:
            fail_until = float(rec.get("fail_until") or 0.0)
            if fail_until > now_m:
                return (2, fail_until, idx)
            if float(rec.get("last_ok") or 0.0) > 0.0:
                return (0, float(rec.get("ewma_ms") or 9999.0), idx)
        return (1, float(idx), idx)

    return [pair for _, pair in sorted(enumerate(base), key=_sort_key)]


def _verify_remote_sha256(content: bytes, expected_sha: str, label: str) -> None:
    """校验远程扩展内容包可选 SHA-256 摘要，不匹配即拦截入库并返回 422。"""
    exp = str(expected_sha or "").strip().lower()
    if not exp:
        return
    actual = hashlib.sha256(content or b"").hexdigest().lower()
    if actual != exp:
        raise RemoteFetchError(
            "ERR_STORE_SHA256_MISMATCH",
            status_code=422,
            params={"title": label, "expected": exp[:12], "actual": actual[:12]},
            detail=f"SHA-256 checksum mismatch for pack '{label}' (expected {exp[:12]}..., actual {actual[:12]}...)",
        )


def _parse_content_length(headers: Any) -> int:
    if headers is None or not hasattr(headers, "get"):
        return 0
    raw = str(headers.get("content-length") or "").strip()
    if raw.isdigit():
        return int(raw)
    return 0


async def _stream_remote_with_mirror(
    cli: httpx.AsyncClient,
    url: str,
    *,
    on_chunk: Callable[[int, str], None] | None = None,
    on_file_progress: Callable[[int, int, str], None] | None = None,
    cancel_event: asyncio.Event | None = None,
) -> tuple[bytes, str, str]:
    """经 net_guard.safe_stream 按 32KB 流式拉取开放内容，CDN 优先且每镜像最多试 1 次。"""
    if cancel_event is not None and cancel_event.is_set():
        raise _StoreDownloadCancelled()
    flags = net_guard.get_privacy_flags()
    if flags["airgapped"]:
        raise net_guard.AirgappedBlockedError("ERR_AIRGAPPED_OFFLINE")
    allow_lan = flags["allow_lan_webdav"]
    candidates = _ordered_mirror_candidates(url)
    last_exc: Exception | None = None

    for label, cand_url in candidates:
        if cancel_event is not None and cancel_event.is_set():
            raise _StoreDownloadCancelled()
        if on_file_progress is not None:
            on_file_progress(0, 0, label)
        t0 = time.monotonic()
        try:
            async with net_guard.safe_stream(cli, "GET", cand_url, allow_lan=allow_lan) as resp:
                resp.raise_for_status()
                total_hint = _parse_content_length(getattr(resp, "headers", None))
                buf = bytearray()
                if on_file_progress is not None and total_hint > 0:
                    on_file_progress(0, total_hint, label)
                if hasattr(resp, "aiter_bytes"):
                    async for chunk in resp.aiter_bytes(chunk_size=_STORE_STREAM_CHUNK_BYTES):
                        if cancel_event is not None and cancel_event.is_set():
                            raise _StoreDownloadCancelled()
                        if not chunk:
                            continue
                        buf.extend(chunk)
                        if on_chunk is not None:
                            on_chunk(len(chunk), label)
                        if on_file_progress is not None:
                            on_file_progress(len(buf), total_hint, label)
                else:
                    raw_all = bytes(getattr(resp, "content", b"") or b"")
                    if raw_all:
                        buf.extend(raw_all)
                        if on_chunk is not None:
                            on_chunk(len(raw_all), label)
                        if on_file_progress is not None:
                            on_file_progress(len(buf), total_hint or len(raw_all), label)
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            _record_mirror_result(label, ok=True, latency_ms=elapsed_ms)
            return bytes(buf), label, cand_url
        except (_StoreDownloadCancelled, asyncio.CancelledError):
            raise
        except net_guard.AirgappedBlockedError:
            raise
        except net_guard.UnsafeOutboundUrlError as e:
            _record_mirror_result(label, ok=False)
            last_exc = e
            break
        except httpx.HTTPStatusError as e:
            _record_mirror_result(label, ok=False)
            last_exc = e
            continue
        except Exception as e:  # noqa: BLE001
            _record_mirror_result(label, ok=False)
            last_exc = e
            continue

    assert last_exc is not None
    raise last_exc


async def _fetch_remote_with_mirror(cli: httpx.AsyncClient, url: str) -> httpx.Response:
    """依次尝试优先线路与镜像地址拉取公开开放内容（带逐跳 Fail-Closed SSRF 防护）。"""
    flags = net_guard.get_privacy_flags()
    if flags["airgapped"]:
        raise net_guard.AirgappedBlockedError("ERR_AIRGAPPED_OFFLINE")
    allow_lan = flags["allow_lan_webdav"]
    last_exc: Exception | None = None
    for label, cand in _ordered_mirror_candidates(url):
        t0 = time.monotonic()
        try:
            resp = await net_guard.safe_request(cli, "GET", cand, allow_lan=allow_lan)
            resp.raise_for_status()
            _record_mirror_result(label, ok=True, latency_ms=(time.monotonic() - t0) * 1000.0)
            return resp
        except net_guard.UnsafeOutboundUrlError as e:
            _record_mirror_result(label, ok=False)
            last_exc = e
            break
        except httpx.HTTPStatusError as e:
            _record_mirror_result(label, ok=False)
            last_exc = e
            continue
        except Exception as e:  # noqa: BLE001
            _record_mirror_result(label, ok=False)
            last_exc = e
            continue
    assert last_exc is not None
    raise last_exc


class _StoreJobTracker:
    """单个资料商城后台下载/入库任务的状态、实时字节、EWMA 网速与取消控制器。"""

    def __init__(self, item: dict[str, Any], seq: int) -> None:
        now_iso = _utc_iso_now()
        delivery = str(item.get("delivery") or "")
        is_remote = delivery == "remote-fetch"
        rfiles = item.get("remote_files") or []
        self.seq = seq
        self.cancel_event = asyncio.Event()
        self.task: asyncio.Task[Any] | None = None
        self.is_remote = is_remote
        self._file_done: dict[int, int] = {}
        self._file_total: dict[int, int] = {}
        self._file_completed: set[int] = set()
        self._start_ts = time.monotonic()
        self._last_sample_ts = self._start_ts
        self._last_sample_bytes = 0
        self._ewma_bps = 0.0
        self.job: dict[str, Any] = {
            "job_id": f"dl_{uuid.uuid4().hex[:8]}",
            "pack_id": str(item.get("id") or ""),
            "title": str(item.get("title") or ""),
            "kind": str(item.get("kind") or ""),
            "delivery": delivery,
            "status": "queued",
            "phase": "queued",
            "pct": 0,
            "bytes_done": 0,
            "bytes_total": 0,
            "speed_bps": 0,
            "eta_sec": 0,
            "files_done": 0,
            "files_total": len(rfiles) if is_remote else 0,
            "current_file": "",
            "mirror_label": "" if is_remote else "本地内置",
            "created_at": now_iso,
            "updated_at": now_iso,
            "error_code": "",
            "error_message": "",
            "result": None,
        }

    def snapshot(self) -> dict[str, Any]:
        return dict(self.job)

    def _recompute_download_metrics(self, *, force_speed: bool = False) -> None:
        if self.job["status"] not in _ACTIVE_JOB_STATUSES:
            return
        bytes_done = sum(self._file_done.values())
        known_totals = [v for v in self._file_total.values() if v > 0]
        sum_known = sum(known_totals)
        files_total = max(1, int(self.job["files_total"] or 1))
        files_done = len(self._file_completed)

        if len(known_totals) >= files_total and sum_known > 0:
            bytes_total = max(bytes_done, sum_known)
        elif sum_known > 0:
            avg_per_file = sum_known / max(1, len(known_totals))
            bytes_total = max(bytes_done, int(round(avg_per_file * files_total)))
        else:
            bytes_total = 0

        now_m = time.monotonic()
        dt = now_m - self._last_sample_ts
        if dt >= 0.15:
            delta_b = max(0, bytes_done - self._last_sample_bytes)
            inst_bps = delta_b / dt
            self._ewma_bps = inst_bps if self._ewma_bps <= 0.0 else (0.35 * inst_bps + 0.65 * self._ewma_bps)
            self._last_sample_ts = now_m
            self._last_sample_bytes = bytes_done
        elif force_speed and self._ewma_bps <= 0.0 and bytes_done > 0:
            total_dt = max(0.01, now_m - self._start_ts)
            self._ewma_bps = bytes_done / total_dt

        speed_bps = int(round(self._ewma_bps)) if self._ewma_bps > 0.0 else 0
        eta_sec = 0
        if bytes_total > bytes_done and speed_bps > 0:
            eta_sec = max(1, int(round((bytes_total - bytes_done) / speed_bps)))
        elif files_done < files_total and files_done > 0:
            elapsed = max(0.05, now_m - self._start_ts)
            eta_sec = max(1, int(round(elapsed * (files_total - files_done) / files_done)))

        if bytes_total > 0 and len(known_totals) >= files_total:
            ratio = min(1.0, bytes_done / bytes_total)
        else:
            inflight_frac = 0.0
            for fidx, fdone in self._file_done.items():
                if fidx in self._file_completed:
                    continue
                ftot = self._file_total.get(fidx, 0)
                if ftot > 0:
                    inflight_frac += min(0.95, fdone / ftot)
                elif fdone > 0:
                    inflight_frac += 0.3
            ratio = min(1.0, (files_done + inflight_frac) / files_total)

        pct = max(int(self.job["pct"]), min(75, int(round(ratio * 75))))
        self.job.update({
            "status": "downloading",
            "phase": "downloading",
            "pct": pct,
            "bytes_done": bytes_done,
            "bytes_total": bytes_total,
            "speed_bps": speed_bps,
            "eta_sec": eta_sec,
            "files_done": files_done,
            "updated_at": _utc_iso_now(),
        })

    def set_downloading_start(self, files_total: int, first_file: str = "") -> None:
        if self.job["status"] not in _ACTIVE_JOB_STATUSES:
            return
        self._start_ts = time.monotonic()
        self._last_sample_ts = self._start_ts
        self._last_sample_bytes = 0
        self.job.update({
            "status": "downloading",
            "phase": "downloading",
            "files_total": max(1, int(files_total)),
            "current_file": first_file or self.job["current_file"],
            "updated_at": _utc_iso_now(),
        })

    def update_file_progress(self, idx: int, filename: str, done_bytes: int, total_bytes: int, mirror_label: str) -> None:
        if self.job["status"] not in _ACTIVE_JOB_STATUSES:
            return
        self._file_done[idx] = max(0, int(done_bytes))
        if total_bytes > 0:
            self._file_total[idx] = max(int(total_bytes), int(done_bytes))
        elif done_bytes == 0:
            self._file_total.pop(idx, None)
        if filename:
            self.job["current_file"] = filename
        if mirror_label:
            self.job["mirror_label"] = mirror_label
        self._recompute_download_metrics()

    def mark_file_done(self, idx: int, filename: str, final_bytes: int, mirror_label: str) -> None:
        if self.job["status"] not in _ACTIVE_JOB_STATUSES:
            return
        self._file_completed.add(idx)
        size = max(0, int(final_bytes))
        self._file_done[idx] = size
        if size > 0:
            self._file_total[idx] = size
        if filename:
            self.job["current_file"] = filename
        if mirror_label:
            self.job["mirror_label"] = mirror_label
        self._recompute_download_metrics(force_speed=True)

    def set_indexing(self, done_steps: int, total_steps: int, current_file: str = "") -> None:
        if self.job["status"] not in _ACTIVE_JOB_STATUSES:
            return
        tot = max(1, int(total_steps))
        done = max(0, min(int(done_steps), tot))
        if self.is_remote:
            pct = max(75, min(99, 75 + int(round((done / tot) * 24))))
        else:
            self.job["mirror_label"] = "本地内置"
            pct = max(10, min(99, 10 + int(round((done / tot) * 89))))
        self.job.update({
            "status": "indexing",
            "phase": "indexing",
            "pct": max(int(self.job["pct"]), pct),
            "speed_bps": 0,
            "eta_sec": 0,
            "files_done": done,
            "files_total": max(tot, int(self.job["files_total"] or 0)),
            "current_file": current_file or self.job["current_file"],
            "updated_at": _utc_iso_now(),
        })

    def mark_done(self, result: dict[str, Any]) -> None:
        if self.job["status"] == "cancelled":
            return
        self.job.update({
            "status": "done",
            "phase": "done",
            "pct": 100,
            "speed_bps": 0,
            "eta_sec": 0,
            "error_code": "",
            "error_message": "",
            "result": result,
            "updated_at": _utc_iso_now(),
        })

    def mark_cancelled(self) -> None:
        if self.job["status"] == "done":
            return
        self.job.update({
            "status": "cancelled",
            "phase": "cancelled",
            "speed_bps": 0,
            "eta_sec": 0,
            "error_code": "ERR_STORE_DOWNLOAD_CANCELLED",
            "error_message": "ERR_STORE_DOWNLOAD_CANCELLED",
            "updated_at": _utc_iso_now(),
        })

    def mark_error(self, error_code: str, error_message: str) -> None:
        if self.job["status"] in ("cancelled", "done"):
            return
        self.job.update({
            "status": "error",
            "phase": "error",
            "speed_bps": 0,
            "eta_sec": 0,
            "error_code": error_code or "ERR_STORE_REMOTE_FETCH_FAILED",
            "error_message": (error_message or error_code or "ERR_STORE_REMOTE_FETCH_FAILED")[:240],
            "updated_at": _utc_iso_now(),
        })


_DOWNLOAD_JOBS: dict[str, _StoreJobTracker] = {}
_BACKGROUND_TASKS: set[asyncio.Task[Any]] = set()
_JOB_SEQ = 0


def _prune_download_jobs() -> None:
    if len(_DOWNLOAD_JOBS) <= _MAX_DOWNLOAD_JOBS:
        return
    finished = sorted(
        (tr for tr in _DOWNLOAD_JOBS.values() if tr.job["status"] not in _ACTIVE_JOB_STATUSES),
        key=lambda tr: tr.seq,
    )
    for tr in finished:
        if len(_DOWNLOAD_JOBS) <= _MAX_DOWNLOAD_JOBS:
            break
        _DOWNLOAD_JOBS.pop(tr.job["job_id"], None)


def _check_cancelled(cancel_event: asyncio.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise _StoreDownloadCancelled()


async def _resolve_pack_entry(pack_id: str) -> dict[str, Any]:
    item = _find_entry_sync(pack_id)
    if not item:
        extra, _ = await _fetch_custom_remote_index_entries()
        item = next((x for x in extra if x["id"] == pack_id), None)
    if not item:
        raise DomainKeyError("ERR_STORE_PACK_NOT_FOUND", params={"pack_id": pack_id})
    if item.get("kind") == "link-only" or item.get("delivery") == "link-only":
        raise DomainValueError("ERR_STORE_EXTERNAL_LINK_ONLY")
    return item


async def _install_pack_impl(
    item: dict[str, Any],
    *,
    target_set_id: str | None = None,
    target_kb_id: str | None = None,
    tracker: _StoreJobTracker | None = None,
    cancel_event: asyncio.Event | None = None,
) -> dict[str, Any]:
    """商城资源包下载与入库统一内核（同步 install_pack 与异步任务队列共用）。"""
    pack_id = str(item["id"])
    installed_map = _get_installed_map()
    prev_rec = installed_map.get(pack_id)
    now = db.now()

    # ================================================================ 1. 题库 / 编程练习包
    if item["kind"] in ("quiz", "code-practice"):
        q_rows: list[dict[str, Any]] = []
        fetch_errors: list[str] = []
        if item["delivery"] == "builtin-seed":
            if tracker is not None:
                tracker.set_indexing(0, 2, current_file=item["title"])
            q_rows = _load_seed_questions(item)
            if not q_rows:
                raise DomainValueError("ERR_STORE_SEED_QUIZ_EMPTY", params={"pack_id": pack_id})
        elif item["delivery"] == "builtin-app" and item.get("builtin_bank_id"):
            if tracker is not None:
                tracker.set_indexing(0, 2, current_file=item["title"])
            bank = next((b for b in exercises.FOUNDATION_QUESTION_BANKS if b["id"] == item["builtin_bank_id"]), None)
            if not bank:
                raise DomainValueError("ERR_STORE_BUILTIN_BANK_NOT_FOUND", status_code=404)
            for it in bank.get("items") or []:
                q_rows.append({
                    "stem": it["stem"],
                    "qtype": it["qtype"],
                    "options": it.get("options") or [],
                    "answer": it["answer"],
                    "explanation": it.get("explanation") or "",
                    "concepts": it.get("concepts") or item["subjects"],
                    "difficulty": float(it.get("difficulty", 0.45)),
                    "source": bank["title"],
                    "source_url": "",
                })
        elif item["delivery"] == "remote-fetch":
            if net_guard.get_privacy_flags()["airgapped"]:
                raise RemoteFetchError(
                    "ERR_AIRGAPPED_OFFLINE",
                    status_code=503,
                )
            rfiles = item.get("remote_files") or []
            if not rfiles:
                raise DomainValueError("ERR_STORE_REMOTE_URL_MISSING")
            if tracker is not None:
                first_t = str((rfiles[0] or {}).get("title") or item["title"]).strip()
                tracker.set_downloading_start(len(rfiles), first_file=first_t)
            last_status = 503
            sem = asyncio.Semaphore(_STORE_MAX_CONCURRENT_DOWNLOADS)
            src_label = f"{item['title']}（{item['license']}）"

            async with httpx.AsyncClient(
                timeout=_STORE_REMOTE_TIMEOUT,
                follow_redirects=False,
                headers=STORE_HTTP_HEADERS,
            ) as cli:

                async def _fetch_quiz_one(idx: int, rf: dict[str, Any]) -> tuple[int, list[dict[str, Any]], str | None, int]:
                    async with sem:
                        _check_cancelled(cancel_event)
                        url = str(rf.get("url") or "").strip()
                        fmt = str(rf.get("fmt") or "json").lower()
                        rf_title = str(rf.get("title") or item["title"]).strip()
                        on_prog = (
                            (lambda done_b, tot_b, m_lbl, _i=idx, _t=rf_title: tracker.update_file_progress(_i, _t, done_b, tot_b, m_lbl))
                            if tracker is not None
                            else None
                        )
                        try:
                            raw_bytes, m_lbl, _final_u = await _stream_remote_with_mirror(
                                cli,
                                url,
                                on_file_progress=on_prog,
                                cancel_event=cancel_event,
                            )
                        except (_StoreDownloadCancelled, asyncio.CancelledError, net_guard.AirgappedBlockedError):
                            raise
                        except httpx.HTTPStatusError as e:
                            return idx, [], f"{rf_title} (HTTP {e.response.status_code})", 424
                        except Exception as e:  # noqa: BLE001
                            return idx, [], f"{rf_title} ({type(e).__name__})", 503

                        if tracker is not None:
                            tracker.mark_file_done(idx, rf_title, len(raw_bytes), m_lbl)

                        expected_sha = str(rf.get("sha256") or "").strip()
                        if expected_sha:
                            _verify_remote_sha256(raw_bytes, expected_sha, rf_title)

                        file_rows: list[dict[str, Any]] = []
                        try:
                            parsed = json.loads(raw_bytes.decode("utf-8"))
                            if fmt == "open_quiz_commons":
                                file_rows.extend(_parse_open_quiz_commons(parsed, src_label, item.get("source_url") or url))
                            elif fmt == "qwerty_vocab":
                                file_rows.extend(_parse_qwerty_vocab(parsed, int(rf.get("limit") or 80), src_label, item.get("source_url") or url))
                            elif fmt == "json":
                                rows = parsed.get("questions") if isinstance(parsed, dict) else parsed
                                for r in rows if isinstance(rows, list) else []:
                                    if isinstance(r, dict) and (r.get("stem") or r.get("question") or r.get("q")):
                                        file_rows.append({
                                            "stem": str(r.get("stem") or r.get("question") or r.get("q")),
                                            "qtype": str(r.get("qtype") or "short"),
                                            "options": r.get("options") or r.get("o") or [],
                                            "answer": str(r.get("answer") or r.get("a") or ""),
                                            "explanation": str(r.get("explanation") or r.get("e") or ""),
                                            "concepts": r.get("concepts") or item["subjects"],
                                            "difficulty": float(r.get("difficulty") or 0.5),
                                            "source": str(r.get("source") or src_label),
                                            "source_url": str(r.get("source_url") or item.get("source_url") or url),
                                        })
                        except Exception as e:  # noqa: BLE001
                            return idx, [], f"{rf_title} (parse error: {type(e).__name__})", 422
                        return idx, file_rows, None, 200

                gathered = await asyncio.gather(*(_fetch_quiz_one(i, rf) for i, rf in enumerate(rfiles)))

            for _idx, file_rows, err_msg, err_st in sorted(gathered, key=lambda x: x[0]):
                if err_msg:
                    last_status = err_st
                    fetch_errors.append(err_msg)
                elif file_rows:
                    q_rows.extend(file_rows)

            if not q_rows:
                detail_tail = "; ".join(fetch_errors[:3]) if fetch_errors else "empty upstream response"
                raise RemoteFetchError(
                    "ERR_STORE_REMOTE_FETCH_FAILED",
                    status_code=last_status if fetch_errors else 422,
                    params={"title": item["title"], "reason": detail_tail},
                    detail=f"ERR_STORE_REMOTE_FETCH_FAILED: {detail_tail}",
                )

        _check_cancelled(cancel_event)
        if tracker is not None:
            tracker.set_indexing(1, 2, current_file=item["title"])
            await asyncio.sleep(0)

        # 确定目标题集（优先复用已有同名/内置题集，绝不重复建同名题库；精确记录容器归属）
        qset = None
        created_container = False
        if target_set_id:
            qset = exercises.get_set(target_set_id)
        if not qset and prev_rec and prev_rec.get("target_type") == "question_set":
            qset = exercises.get_set(prev_rec.get("target_id"))
        if not qset:
            existing = db.q1("SELECT id FROM question_sets WHERE source=?", (f"store:{pack_id}",))
            if existing:
                qset = exercises.get_set(existing["id"])
        if not qset and item.get("builtin_bank_id"):
            existing = db.q1("SELECT id FROM question_sets WHERE source=?", (f"foundation:{item['builtin_bank_id']}",))
            if existing:
                qset = exercises.get_set(existing["id"])
        if not qset:
            existing_by_name = db.q1(
                "SELECT id FROM question_sets WHERE name=? ORDER BY created ASC LIMIT 1",
                (item["title"][:100],),
            )
            if existing_by_name:
                qset = exercises.get_set(existing_by_name["id"])
        if not qset:
            desc = f"{item['description'][:300]} | 许可：{item['license']} | 署名：{item['attribution']}"
            qset = exercises.create_set(item["title"][:100], f"store:{pack_id}", desc)
            created_container = True
        elif prev_rec and prev_rec.get("target_id") == qset["id"] and prev_rec.get("created_container"):
            created_container = True

        try:
            _check_cancelled(cancel_event)
            # 永久在题集 meta 中保留许可证、署名与原始来源，下载与翻译后均不丢失
            merged_meta = {
                **(qset.get("meta") if isinstance(qset.get("meta"), dict) else {}),
                "pack_id": pack_id,
                "license": item.get("license") or "",
                "license_url": item.get("license_url") or "",
                "attribution": item.get("attribution") or "",
                "source_url": item.get("source_url") or "",
                "language": item.get("language") or "zh",
            }
            db.update("question_sets", "id", qset["id"], {"meta": config.dumps(merged_meta)})

            payload_text = json.dumps({"questions": q_rows}, ensure_ascii=False)
            res = exercises.import_questions_detailed(
                qset["id"],
                payload_text,
                "json",
                dedupe=True,
                default_source=f"{item['title']} ({item['license']})",
                source_url_override=item.get("source_url") or "",
            )
            if cancel_event is not None and cancel_event.is_set():
                for qid in res.get("question_ids") or []:
                    exercises.delete_question(qid)
                raise _StoreDownloadCancelled()
        except (_StoreDownloadCancelled, asyncio.CancelledError):
            if created_container and not exercises.list_questions(set_id=qset["id"]):
                exercises.delete_set(qset["id"])
            raise

        if tracker is not None:
            tracker.set_indexing(2, 2, current_file=item["title"])

        prev_ids = list((prev_rec or {}).get("item_ids") or [])
        all_ids = list(dict.fromkeys(prev_ids + res["question_ids"]))
        _save_installed_record(pack_id, {
            "pack_id": pack_id,
            "title": item["title"],
            "target_type": "question_set",
            "target_id": qset["id"],
            "target_name": qset["name"],
            "created_container": created_container,
            "item_ids": all_ids,
            "imported_count": len(all_ids),
            "installed_at": now,
            "license": item["license"],
            "attribution": item["attribution"],
        })
        updated_set = exercises.get_set(qset["id"])
        return {
            "ok": True,
            "pack_id": pack_id,
            "target_type": "question_set",
            "target_id": qset["id"],
            "target_name": qset["name"],
            "imported": res["imported"],
            "skipped": res["skipped"],
            "failed": res["failed"],
            "errors": res["errors"] + (fetch_errors if item["delivery"] == "remote-fetch" else []),
            "total_in_target": (updated_set or {}).get("count", len(all_ids)),
            "license": item.get("license") or "",
            "attribution": item.get("attribution") or "",
            "source_url": item.get("source_url") or "",
        }

    # ================================================================ 2. 资料 / 讲义 / PDF 练习册包 → 知识库
    docs_to_add: list[dict[str, Any]] = []
    if item["delivery"] == "builtin-seed":
        pdir = _resolve_under_seed_root(item.get("local_path"), expect_dir=True)
        if pdir is None:
            raise DomainValueError("ERR_STORE_SEED_DIR_MISSING", params={"pack_id": pack_id})
        files = sorted(
            f for f in pdir.rglob("*")
            if f.is_file()
            and f.resolve().is_relative_to(pdir)
            and f.suffix.lower() in (".md", ".markdown", ".txt", ".wiki", ".pdf", ".html", ".htm")
            and f.name.upper() != "LICENSE"
        )
        for f in files:
            _check_cancelled(cancel_event)
            ext = f.suffix.lower()
            rel_src = f"store:{pack_id}/{f.relative_to(pdir).as_posix()}"
            if ext == ".wiki":
                md_text = _wikitext_to_markdown(f.read_text(encoding="utf-8", errors="replace"), f.stem.replace("_", " "))
                docs_to_add.append({"title": f.stem.replace("_", " "), "text": md_text, "source": rel_src, "filename": f"{f.stem}.md"})
            elif ext == ".pdf":
                data_bytes = f.read_bytes()
                pages = ingest.extract_text(f.name, data_bytes)
                combined = "\n\n".join(
                    f"## 第 {p['page']} 页\n\n{p['text']}" if p.get("page") else p["text"]
                    for p in pages
                    if (p.get("text") or "").strip()
                )
                if combined.strip():
                    docs_to_add.append({"title": f.stem, "text": combined, "source": rel_src, "filename": f.name})
            else:
                raw_txt = f.read_text(encoding="utf-8", errors="replace")
                raw_txt = _rewrite_relative_images(raw_txt, pack_id)
                if raw_txt.strip():
                    docs_to_add.append({"title": f.stem, "text": raw_txt, "source": rel_src, "filename": f.name})
    elif item["delivery"] == "builtin-app":
        if item.get("builtin_kb_id"):
            c = next((x for x in kb_catalog.FOUNDATION_KBS if x["catalog_id"] == item["builtin_kb_id"]), None)
            if not c:
                raise DomainValueError("ERR_STORE_BUILTIN_KB_NOT_FOUND", status_code=404)
            for d in c.get("docs") or []:
                docs_to_add.append({"title": d["title"], "text": d["text"], "source": d["source"]})
        elif item.get("builtin_docs"):
            for d in item.get("builtin_docs") or []:
                if isinstance(d, dict) and str(d.get("text") or "").strip():
                    docs_to_add.append({
                        "title": str(d.get("title") or item["title"]),
                        "text": str(d.get("text") or ""),
                        "source": str(d.get("source") or f"store:{pack_id}"),
                    })
        elif pack_id == "local-kb-downloaded-cs-core":
            from . import pack_splitter as _ps

            dl_dir = _downloaded_kbs_dir()
            if dl_dir.exists():
                for f in sorted(dl_dir.rglob("*.md")):
                    _check_cancelled(cancel_event)
                    txt = f.read_text(encoding="utf-8", errors="replace")
                    if not txt.strip():
                        continue
                    rel_src = f"store:{pack_id}/{f.relative_to(dl_dir).as_posix()}"
                    spdx = _ps.resolve_spdx_attribution(
                        rel_src,
                        txt,
                        fallback_license=str(item.get("license") or ""),
                        fallback_attribution=str(item.get("attribution") or ""),
                    )
                    sections = _ps.split_markdown_sections(txt, min_sections=2)
                    if len(sections) >= 2:
                        for sec in sections:
                            docs_to_add.append({
                                "title": f"{f.stem} · {sec['title']}"[:160],
                                "text": sec["body"],
                                "source": f"{rel_src}#sec-{sec['index']}",
                                "spdx_license": spdx["spdx_license"],
                                "attribution": spdx["attribution"],
                                "source_url": spdx["source_url"],
                            })
                    else:
                        docs_to_add.append({
                            "title": f.stem,
                            "text": txt,
                            "source": rel_src,
                            "spdx_license": spdx["spdx_license"],
                            "attribution": spdx["attribution"],
                            "source_url": spdx["source_url"],
                        })
    elif item["delivery"] == "remote-fetch":
        if net_guard.get_privacy_flags()["airgapped"]:
            raise RemoteFetchError(
                "ERR_AIRGAPPED_OFFLINE",
                status_code=503,
            )
        rfiles = item.get("remote_files") or []
        if not rfiles:
            raise DomainValueError("ERR_STORE_REMOTE_URL_MISSING")
        if tracker is not None:
            first_t = str((rfiles[0] or {}).get("title") or item["title"]).strip()
            tracker.set_downloading_start(len(rfiles), first_file=first_t)
        fetch_errors: list[str] = []
        last_status = 503
        sem = asyncio.Semaphore(_STORE_MAX_CONCURRENT_DOWNLOADS)

        async with httpx.AsyncClient(
            timeout=_STORE_REMOTE_TIMEOUT,
            follow_redirects=False,
            headers=STORE_HTTP_HEADERS,
        ) as cli:

            async def _fetch_note_one(idx: int, rf: dict[str, Any]) -> tuple[int, dict[str, Any] | None, str | None, int]:
                async with sem:
                    _check_cancelled(cancel_event)
                    url = str(rf.get("url") or "").strip()
                    fmt = str(rf.get("fmt") or "markdown").lower()
                    title = str(rf.get("title") or item["title"]).strip()
                    on_prog = (
                        (lambda done_b, tot_b, m_lbl, _i=idx, _t=title: tracker.update_file_progress(_i, _t, done_b, tot_b, m_lbl))
                        if tracker is not None
                        else None
                    )
                    try:
                        raw_bytes, m_lbl, _final_u = await _stream_remote_with_mirror(
                            cli,
                            url,
                            on_file_progress=on_prog,
                            cancel_event=cancel_event,
                        )
                    except (_StoreDownloadCancelled, asyncio.CancelledError, net_guard.AirgappedBlockedError):
                        raise
                    except httpx.HTTPStatusError as e:
                        return idx, None, f"{title} (HTTP {e.response.status_code})", 424
                    except Exception as e:  # noqa: BLE001
                        return idx, None, f"{title} ({type(e).__name__})", 503

                    if tracker is not None:
                        tracker.mark_file_done(idx, title, len(raw_bytes), m_lbl)

                    expected_sha = str(rf.get("sha256") or "").strip()
                    if expected_sha:
                        _verify_remote_sha256(raw_bytes, expected_sha, title)

                    if fmt == "mediawiki_api":
                        try:
                            j = json.loads(raw_bytes.decode("utf-8"))
                        except Exception as e:  # noqa: BLE001
                            return idx, None, f"{title} (non-JSON wiki response: {type(e).__name__})", 422
                        if isinstance(j, dict) and j.get("error"):
                            return idx, None, f"{title} (wiki error: {j['error'].get('code', 'unknown')})", 424
                        wt = ((j.get("parse") or {}).get("wikitext") or {}).get("*") or ""
                        md = _wikitext_to_markdown(wt, title)
                        if md.strip():
                            return idx, {"title": title, "text": md, "source": url, "filename": f"{title[:40]}.md"}, None, 200
                        return idx, None, f"{title} (empty page body)", 422

                    txt = raw_bytes.decode("utf-8", errors="replace")
                    if txt.strip():
                        return idx, {"title": title, "text": txt, "source": url, "filename": f"{title[:40]}.md"}, None, 200
                    return idx, None, f"{title} (empty document)", 422

            gathered = await asyncio.gather(*(_fetch_note_one(i, rf) for i, rf in enumerate(rfiles)))

        for _idx, doc_item, err_msg, err_st in sorted(gathered, key=lambda x: x[0]):
            if err_msg:
                last_status = err_st
                fetch_errors.append(err_msg)
            elif doc_item is not None:
                docs_to_add.append(doc_item)

        if not docs_to_add:
            detail_tail = "; ".join(fetch_errors[:3]) if fetch_errors else "empty upstream response"
            raise RemoteFetchError(
                "ERR_STORE_REMOTE_FETCH_FAILED",
                status_code=last_status if fetch_errors else 422,
                params={"title": item["title"], "reason": detail_tail},
                detail=f"ERR_STORE_REMOTE_FETCH_FAILED: {detail_tail}",
            )

    if not docs_to_add:
        raise DomainValueError("ERR_STORE_PACK_TEXT_EMPTY")

    _check_cancelled(cancel_event)
    if tracker is not None:
        tracker.set_indexing(0, len(docs_to_add), current_file=str(docs_to_add[0]["title"]).strip())

    # 确定目标知识库（保守跟踪是否由本次资料广场新建，卸载时绝不误删用户原有知识库）
    target_kb = None
    created_container = False
    if target_kb_id:
        target_kb = kb.get_kb(target_kb_id)
    if not target_kb and prev_rec and prev_rec.get("target_type") == "kb":
        target_kb = kb.get_kb(prev_rec.get("target_id"))
    if not target_kb:
        existing_kb = next((x for x in kb.list_kbs() if x["name"] == item["title"][:80]), None)
        if existing_kb:
            target_kb = existing_kb
    if not target_kb:
        kb_desc = f"{item['description'][:260]} | 许可：{item['license']} | 署名：{item['attribution']}"
        target_kb = kb.create_kb(item["title"][:80], kb_desc, allow_cloud=True, contextual=False)
        created_container = True
    elif prev_rec and prev_rec.get("target_id") == target_kb["id"] and prev_rec.get("created_container"):
        created_container = True

    existing_docs = kb.list_documents(target_kb["id"])
    existing_keys = {(str(d.get("title") or "").strip(), str(d.get("source") or "").strip()) for d in existing_docs}
    existing_titles = {str(d.get("title") or "").strip() for d in existing_docs}

    imported_doc_ids: list[str] = []
    skipped = 0
    failed = 0
    errors: list[str] = []
    try:
        for doc_idx, doc in enumerate(docs_to_add):
            _check_cancelled(cancel_event)
            t_key = str(doc["title"]).strip()
            s_key = str(doc["source"]).strip()
            if (t_key, s_key) in existing_keys or t_key in existing_titles:
                skipped += 1
                if tracker is not None:
                    tracker.set_indexing(doc_idx + 1, len(docs_to_add), current_file=t_key)
                continue
            try:
                from . import pack_splitter as _ps

                doc_text = str(doc["text"] or "")
                lic_str = str(doc.get("spdx_license") or item.get("license") or "").strip()
                attr_str = str(doc.get("attribution") or item.get("attribution") or "").strip()
                src_u = str(doc.get("source_url") or item.get("source_url") or "").strip()
                doc_text = _ps.append_spdx_footer(
                    doc_text,
                    {"spdx_license": lic_str, "attribution": attr_str, "source_url": src_u},
                )
                added = await kb.add_document(
                    target_kb["id"],
                    title=t_key[:160],
                    text=doc_text,
                    filename=doc.get("filename") or f"{t_key[:60]}.md",
                    source=s_key[:400],
                )
                if doc.get("spdx_license"):
                    doc_meta = {
                        **(added.get("meta") if isinstance(added.get("meta"), dict) else {}),
                        "spdx_license": doc["spdx_license"],
                        "attribution": attr_str,
                        "source_url": src_u,
                        "pack_id": pack_id,
                        "pack_version": 2,
                    }
                    db.update("documents", "id", added["id"], {"meta": config.dumps(doc_meta)})
                imported_doc_ids.append(added["id"])
                existing_titles.add(t_key)
            except (_StoreDownloadCancelled, asyncio.CancelledError):
                raise
            except Exception as e:  # noqa: BLE001
                failed += 1
                if len(errors) < 8:
                    errors.append(f"{t_key}：{e}")
            if tracker is not None:
                tracker.set_indexing(doc_idx + 1, len(docs_to_add), current_file=t_key)
                await asyncio.sleep(0)
        _check_cancelled(cancel_event)
    except (_StoreDownloadCancelled, asyncio.CancelledError):
        for did in imported_doc_ids:
            try:
                kb.delete_document(did)
            except Exception:  # noqa: BLE001
                log.warning("Failed rolling back partial store doc %s on cancel", did, exc_info=True)
        if created_container and not kb.list_documents(target_kb["id"]):
            try:
                kb.delete_kb(target_kb["id"])
            except Exception:  # noqa: BLE001
                log.warning("Failed deleting empty store KB %s on cancel", target_kb["id"], exc_info=True)
        raise

    prev_ids = list((prev_rec or {}).get("item_ids") or [])
    all_ids = list(dict.fromkeys(prev_ids + imported_doc_ids))
    _save_installed_record(pack_id, {
        "pack_id": pack_id,
        "title": item["title"],
        "target_type": "kb",
        "target_id": target_kb["id"],
        "target_name": target_kb["name"],
        "created_container": created_container,
        "item_ids": all_ids,
        "imported_count": len(all_ids),
        "pack_version": int(item.get("pack_version") or 2),
        "installed_at": now,
        "license": item["license"],
        "attribution": item["attribution"],
    })
    updated_kb = kb.get_kb(target_kb["id"])
    return {
        "ok": True,
        "pack_id": pack_id,
        "target_type": "kb",
        "target_id": target_kb["id"],
        "target_name": target_kb["name"],
        "imported": len(imported_doc_ids),
        "skipped": skipped,
        "failed": failed,
        "errors": errors,
        "total_in_target": (updated_kb or {}).get("doc_count", len(all_ids)),
        "license": item.get("license") or "",
        "attribution": item.get("attribution") or "",
        "source_url": item.get("source_url") or "",
    }


async def install_pack(pack_id: str, *, target_set_id: str | None = None, target_kb_id: str | None = None) -> dict[str, Any]:
    """一键下载并导入指定商城包至学习页题库或工坊知识库，严格去重且记录归属以便纯净卸载。"""
    item = await _resolve_pack_entry(pack_id)
    return await _install_pack_impl(item, target_set_id=target_set_id, target_kb_id=target_kb_id)


async def _run_install_job(
    tracker: _StoreJobTracker,
    item: dict[str, Any],
    *,
    target_set_id: str | None = None,
    target_kb_id: str | None = None,
) -> None:
    try:
        res = await _install_pack_impl(
            item,
            target_set_id=target_set_id,
            target_kb_id=target_kb_id,
            tracker=tracker,
            cancel_event=tracker.cancel_event,
        )
        tracker.mark_done(res)
    except (_StoreDownloadCancelled, asyncio.CancelledError):
        tracker.mark_cancelled()
    except AppError as exc:
        tracker.mark_error(exc.error_code, exc.detail or exc.error_code)
    except Exception as exc:  # noqa: BLE001
        log.warning("Store background download job %s failed", tracker.job["job_id"], exc_info=True)
        tracker.mark_error("ERR_STORE_REMOTE_FETCH_FAILED", str(exc) or type(exc).__name__)


async def start_install_job(
    pack_id: str,
    *,
    target_set_id: str | None = None,
    target_kb_id: str | None = None,
) -> dict[str, Any]:
    """启动异步商城资源包下载与导入任务；若同 pack_id 已有进行中任务则直接复用返回。"""
    global _JOB_SEQ
    for tr in sorted(_DOWNLOAD_JOBS.values(), key=lambda x: x.seq, reverse=True):
        if tr.job["pack_id"] == pack_id and tr.job["status"] in _ACTIVE_JOB_STATUSES:
            return {"ok": True, "job": tr.snapshot()}

    item = await _resolve_pack_entry(pack_id)
    if item.get("delivery") == "remote-fetch" and net_guard.get_privacy_flags()["airgapped"]:
        raise RemoteFetchError("ERR_AIRGAPPED_OFFLINE", status_code=503)

    _JOB_SEQ += 1
    tracker = _StoreJobTracker(item, _JOB_SEQ)
    _DOWNLOAD_JOBS[tracker.job["job_id"]] = tracker
    _prune_download_jobs()

    task = asyncio.create_task(
        _run_install_job(tracker, item, target_set_id=target_set_id, target_kb_id=target_kb_id)
    )
    tracker.task = task
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
    return {"ok": True, "job": tracker.snapshot()}


def list_download_jobs() -> dict[str, Any]:
    """按最新优先返回商城下载任务队列快照（最多 40 条）与汇总速率。"""
    ordered = sorted(_DOWNLOAD_JOBS.values(), key=lambda tr: tr.seq, reverse=True)[:_MAX_DOWNLOAD_JOBS]
    jobs = [tr.snapshot() for tr in ordered]
    active_count = sum(1 for j in jobs if j["status"] in _ACTIVE_JOB_STATUSES)
    total_speed_bps = sum(int(j.get("speed_bps") or 0) for j in jobs if j["status"] == "downloading")
    return {
        "ok": True,
        "jobs": jobs,
        "active_count": active_count,
        "total_speed_bps": total_speed_bps,
    }


def cancel_download_job(job_id: str) -> dict[str, Any]:
    """取消进行中的商城下载任务，中止流读取并回滚未提交的新建空容器。"""
    tracker = _DOWNLOAD_JOBS.get(str(job_id or "").strip())
    if tracker is None:
        raise DomainKeyError("ERR_STORE_DOWNLOAD_NOT_FOUND", status_code=404, params={"job_id": job_id})
    if tracker.job["status"] in _ACTIVE_JOB_STATUSES:
        tracker.cancel_event.set()
        tracker.mark_cancelled()
        if tracker.task is not None and not tracker.task.done():
            tracker.task.cancel()
    return {"ok": True, "job": tracker.snapshot()}


def clear_finished_download_jobs() -> dict[str, Any]:
    """清理已完成、已取消和失败记录，保留进行中任务。"""
    to_remove = [
        jid for jid, tr in _DOWNLOAD_JOBS.items()
        if tr.job["status"] not in _ACTIVE_JOB_STATUSES
    ]
    for jid in to_remove:
        _DOWNLOAD_JOBS.pop(jid, None)
    return {"ok": True, "cleared": len(to_remove)}


def remove_pack(pack_id: str) -> dict[str, Any]:
    """移除指定已安装包导入的内容（仅删该包导入的题目/文档；非本包创建的既有用户库/题集绝不误删）。"""
    installed = _get_installed_map()
    rec = installed.get(pack_id)
    if not rec:
        raise DomainKeyError("ERR_STORE_PACK_NOT_INSTALLED", params={"pack_id": pack_id})

    ttype = rec.get("target_type")
    tid = rec.get("target_id")
    item_ids = set(rec.get("item_ids") or [])
    created_container = bool(rec.get("created_container", False))
    removed_items = 0
    removed_container = False

    if ttype == "question_set" and tid:
        cur_qs = exercises.list_questions(set_id=tid)
        cur_ids = {q["id"] for q in cur_qs}
        has_foreign_items = bool(cur_ids - item_ids)
        if created_container and not has_foreign_items:
            try:
                exercises.delete_set(tid)
                removed_items = len(cur_ids & item_ids)
                removed_container = True
            except Exception:  # noqa: BLE001
                log.warning("Failed to delete question_set %s while uninstalling pack %s", tid, pack_id, exc_info=True)
        else:
            for qid in cur_ids & item_ids:
                try:
                    exercises.delete_question(qid)
                    removed_items += 1
                except Exception:  # noqa: BLE001
                    log.warning("Failed to delete question %s while uninstalling pack %s", qid, pack_id, exc_info=True)
    elif ttype == "kb" and tid:
        cur_docs = kb.list_documents(tid)
        cur_ids = {d["id"] for d in cur_docs}
        has_foreign_items = bool(cur_ids - item_ids)
        if created_container and not has_foreign_items:
            if kb.delete_kb(tid):
                removed_items = len(cur_ids & item_ids)
                removed_container = True
        else:
            for did in cur_ids & item_ids:
                if kb.delete_document(did):
                    removed_items += 1

    _delete_installed_record(pack_id)
    return {
        "ok": True,
        "pack_id": pack_id,
        "target_type": ttype,
        "removed_items": removed_items,
        "removed_container": removed_container,
    }


def select_questions(
    *,
    subject: str = "",
    stage: str = "",
    difficulty: str = "",
    qtype: str = "",
    origin: str = "",
    language: str = "",
    limit: int = 20,
    seed: int = 0,
    preview: bool = True,
    set_name: str = "",
) -> dict[str, Any]:
    """跨包按需取题：按学科 / 学段 / 难度 / 题型（含经典、竞赛）/ 来源 / 语言挑 N 题，支持预览或直接合成题库导入。"""
    limit = max(1, min(int(limit or 20), 100))
    entries, _ = _load_all_entries_sync()
    pool: list[dict[str, Any]] = []

    for item in entries:
        if item.get("kind") not in ("quiz", "code-practice"):
            continue
        if item.get("delivery") == "builtin-seed":
            qs = _load_seed_questions(item)
        elif item.get("delivery") == "builtin-app" and item.get("builtin_bank_id"):
            bank = next((b for b in exercises.FOUNDATION_QUESTION_BANKS if b["id"] == item["builtin_bank_id"]), None)
            qs = [
                {
                    "stem": it["stem"],
                    "qtype": it["qtype"],
                    "options": it.get("options") or [],
                    "answer": it["answer"],
                    "explanation": it.get("explanation") or "",
                    "concepts": it.get("concepts") or item["subjects"],
                    "difficulty": float(it.get("difficulty", 0.45)),
                    "source": bank["title"],
                    "source_url": "",
                    "_pack_id": item["id"],
                    "_license": item["license"],
                    "_attribution": item["attribution"],
                    "_origin": "authored",
                    "_language": "zh",
                    "_subjects": list(item["subjects"]),
                    "_stages": list(item["stages"]),
                    "_tags": list(item["tags"]),
                }
                for it in (bank.get("items") or [])
            ] if bank else []
        else:
            continue

        for q in qs:
            if subject and subject not in q["_subjects"]:
                continue
            if stage and stage not in q["_stages"]:
                continue
            if difficulty and _difficulty_band(q.get("difficulty")) != difficulty:
                continue
            if qtype:
                if qtype == "classic" and "经典" not in q["_tags"]:
                    continue
                if qtype == "competition" and ("竞赛" not in q["_tags"] and "竞赛" not in q["_stages"]):
                    continue
                if qtype not in ("classic", "competition") and q["qtype"] != qtype:
                    continue
            if origin and q["_origin"] != origin:
                continue
            if language and q["_language"] != language:
                continue
            pool.append(q)

    rng = random.Random(int(seed or 0))
    picked = list(pool)
    rng.shuffle(picked)
    picked = picked[:limit]

    attributions = sorted({f"{q['_attribution']}（{q['_license']}）" for q in picked if q.get("_attribution")})
    source_packs = sorted({q["_pack_id"] for q in picked})

    if preview:
        def _safe_sample_stem(raw: str, limit: int = 240) -> str:
            cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", "[附图]", str(raw or "")).strip()
            cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
            if len(cleaned) <= limit:
                return cleaned
            cut = cleaned[:limit].rstrip()
            # 不在未闭合 $ 公式或 URL 半截处截断
            if cut.count("$") % 2 == 1:
                cut = cut.rsplit("$", 1)[0].rstrip()
            cut = re.sub(r"https?://\S*$", "", cut).rstrip()
            return cut + "…"

        return {
            "matched_total": len(pool),
            "selected_count": len(picked),
            "source_packs": source_packs,
            "attributions": attributions,
            "samples": [
                {
                    "stem": _safe_sample_stem(q["stem"], 240),
                    "qtype": q["qtype"],
                    "difficulty": q["difficulty"],
                    "pack_id": q["_pack_id"],
                    "license": q["_license"],
                }
                for q in picked[:6]
            ],
        }

    if not picked:
        raise DomainValueError("ERR_STORE_SELECT_NO_MATCH")

    label_parts = [p for p in (subject or "跨学科", qtype or "", difficulty or "") if p]
    final_name = (set_name or "").strip() or f"按需选题 · {' / '.join(label_parts)}（{len(picked)} 题）"
    desc = f"由资料广场按需挑题生成，来源署名：{'；'.join(attributions[:6])}"
    qset = exercises.create_set(final_name[:100], "store:select", desc[:500])
    payload_text = json.dumps(
        {
            "questions": [
                {
                    "stem": q["stem"],
                    "qtype": q["qtype"],
                    "options": q["options"],
                    "answer": q["answer"],
                    "explanation": q["explanation"],
                    "concepts": q["concepts"],
                    "difficulty": q["difficulty"],
                    "source": q["source"],
                    "source_url": q["source_url"],
                }
                for q in picked
            ]
        },
        ensure_ascii=False,
    )
    res = exercises.import_questions_detailed(qset["id"], payload_text, "json", dedupe=True, default_source="资料广场按需选题")
    return {
        "ok": True,
        "set_id": qset["id"],
        "set_name": qset["name"],
        "matched_total": len(pool),
        "imported": res["imported"],
        "skipped": res["skipped"],
        "failed": res["failed"],
        "source_packs": source_packs,
        "attributions": attributions,
    }


def import_user_questions(
    *,
    set_name: str,
    text: str,
    fmt: str,
    set_id: str | None = None,
) -> dict[str, Any]:
    """用户自导题库（JSON / Markdown / CSV），空内容或解析零题直接抛 ValueError 返回 400 明确提示。"""
    if not str(text or "").strip():
        raise DomainValueError("ERR_STORE_IMPORT_EMPTY")

    created_new = False
    qset = exercises.get_set(set_id) if set_id else None
    if not qset:
        clean_name = (set_name or "").strip() or "我导入的题库"
        existing = db.q1("SELECT id FROM question_sets WHERE name=? ORDER BY created ASC LIMIT 1", (clean_name,))
        if existing:
            qset = exercises.get_set(existing["id"])
        else:
            qset = exercises.create_set(clean_name[:100], "user-import", "用户从资料广场自定义导入")
            created_new = True

    try:
        res = exercises.import_questions_detailed(qset["id"], text, fmt, dedupe=True, default_source=f"自导 · {qset['name']}")
    except Exception:
        if created_new:
            try:
                exercises.delete_set(qset["id"])
            except Exception:  # noqa: BLE001
                log.warning("Failed to rollback temporary question_set %s after import failure", qset["id"], exc_info=True)
        raise

    if res["imported"] == 0 and res["skipped"] == 0:
        if created_new:
            try:
                exercises.delete_set(qset["id"])
            except Exception:  # noqa: BLE001
                log.warning("Failed to cleanup empty question_set %s after zero-item import", qset["id"], exc_info=True)
        detail = "; ".join(res["errors"][:3]) if res.get("errors") else "no valid questions parsed"
        raise DomainValueError("ERR_STORE_QUESTION_IMPORT_FAILED", params={"reason": detail})

    out: dict[str, Any] = {
        "ok": True,
        "set_id": qset["id"],
        "set_name": qset["name"],
        "imported": res["imported"],
        "skipped": res["skipped"],
        "failed": res["failed"],
        "errors": res["errors"],
    }
    if res["failed"] > 0:
        out["warning"] = f"部分条目解析失败（{res['failed']} 条）：{'；'.join(res['errors'][:3])}"
    return out


async def import_user_documents(
    *,
    kb_name: str,
    files: list[tuple[str, bytes]],
    kb_id: str | None = None,
) -> dict[str, Any]:
    """用户自导学习资料（.md .txt .html .pdf .docx .csv .json）到工坊知识库；全部失败时返回 400 明确错误。"""
    if not files:
        raise DomainValueError("ERR_STORE_FILES_REQUIRED")

    created_new = False
    target_kb = kb.get_kb(kb_id) if kb_id else None
    if not target_kb:
        clean_name = (kb_name or "").strip() or "我导入的学习资料"
        existing = next((x for x in kb.list_kbs() if x["name"] == clean_name), None)
        if existing:
            target_kb = existing
        else:
            target_kb = kb.create_kb(clean_name[:80], "用户从资料广场自定义导入的学习资料", allow_cloud=True, contextual=False)
            created_new = True

    existing_titles = {str(d.get("title") or "").strip() for d in kb.list_documents(target_kb["id"])}
    imported = 0
    skipped = 0
    failed = 0
    errors: list[str] = []

    for fname, raw_bytes in files:
        safe_name = ingest.safe_basename(fname) or "未命名文档.txt"
        title = ingest.title_from_filename(safe_name) or safe_name
        if title in existing_titles:
            skipped += 1
            continue
        try:
            ext = ingest.file_ext(safe_name)
            if ext == ".wiki":
                text = _wikitext_to_markdown(ingest.decode_bytes(raw_bytes), title)
            else:
                pages = ingest.extract_text(safe_name, raw_bytes)
                text = "\n\n".join(
                    f"## 第 {p['page']} 页\n\n{p['text']}" if p.get("page") else p["text"]
                    for p in pages
                    if (p.get("text") or "").strip()
                )
            if not text.strip():
                failed += 1
                errors.append(f"{safe_name}: no extractable text")
                continue
            await kb.add_document(target_kb["id"], title=title[:160], text=text, filename=safe_name, source=f"upload:{safe_name}")
            existing_titles.add(title)
            imported += 1
        except Exception as e:  # noqa: BLE001
            failed += 1
            errors.append(f"{safe_name}: {e}")

    if imported == 0 and skipped == 0:
        if created_new:
            try:
                kb.delete_kb(target_kb["id"])
            except Exception:  # noqa: BLE001
                log.warning("Failed to cleanup empty kb %s after zero-doc import", target_kb["id"], exc_info=True)
        detail = "; ".join(errors[:3]) if errors else "no valid documents extracted"
        raise DomainValueError("ERR_STORE_DOC_IMPORT_FAILED", params={"reason": detail})

    out: dict[str, Any] = {
        "ok": True,
        "kb_id": target_kb["id"],
        "kb_name": target_kb["name"],
        "imported": imported,
        "skipped": skipped,
        "failed": failed,
        "errors": errors,
    }
    if failed > 0:
        out["warning"] = f"部分文件导入失败（{failed} 份）：{'；'.join(errors[:3])}"
    return out


def resolve_pack_asset(pack_id: str, rel_path: str) -> Path | None:
    """安全解析本地种子包配图/附件路径，严格防路径穿越。"""
    item = _find_entry_sync(pack_id)
    if not item or item.get("delivery") != "builtin-seed" or not item.get("local_path"):
        return None
    pack_dir = _resolve_under_seed_root(item["local_path"], expect_dir=True)
    if pack_dir is None:
        return None
    clean = str(rel_path or "").replace("\\", "/").lstrip("/")
    if not clean or ".." in clean.split("/"):
        return None
    target = (pack_dir / clean).resolve()
    try:
        target.relative_to(pack_dir)
    except ValueError:
        return None
    return target if target.is_file() else None


# ========================================================================= 习题翻译（按题 / 按包，缓存 + 保护公式代码图片 + 保留署名许可）
_PROT_TOKEN_PATTERNS = [
    re.compile(r"```[\s\S]*?```"),
    re.compile(r"~~~[\s\S]*?~~~"),
    re.compile(r"\$\$[\s\S]*?\$\$"),
    re.compile(r"\\\[[\s\S]*?\\\]"),
    re.compile(r"!\[[^\]]*\]\([^)]+\)"),
    re.compile(r"`[^`\n]+`"),
    re.compile(r"(?<!\$)\$(?!\$)(?:\\.|[^$\n])+?\$(?!\$)"),
    re.compile(r"\\\([\s\S]*?\\\)"),
]

# 离线演示参考译文仅作进程内临时展示缓存（绝不持久化写入 SQLite store_question_translations 表）
_MOCK_REF_MEMORY_CACHE: dict[tuple[str, str], dict[str, Any]] = {}


def purge_poisoned_translation_cache() -> int:
    """自动清理历史残留的 mock_fallback=1 毒化译文记录，确保正式译文缓存表仅存真实模型译文。"""
    try:
        return int(db.exec("DELETE FROM store_question_translations WHERE mock_fallback != 0") or 0)
    except Exception:  # noqa: BLE001
        return 0


def _ensure_translation_table() -> None:
    """Deprecated compatibility no-op: store_question_translations is managed in app.db.MIGRATIONS."""
    db.conn()


_LANG_ALIASES: dict[str, str] = {
    "zh": "zh-CN",
    "zh-cn": "zh-CN",
    "zh-hans": "zh-CN",
    "cn": "zh-CN",
    "chinese": "zh-CN",
    "中文": "zh-CN",
    "简体中文": "zh-CN",
    "zh-tw": "zh-TW",
    "zh-hant": "zh-TW",
    "繁体中文": "zh-TW",
    "繁體中文": "zh-TW",
    "en": "en",
    "en-us": "en",
    "en-gb": "en",
    "english": "en",
    "英文": "en",
    "英语": "en",
    "ja": "ja",
    "jp": "ja",
    "ja-jp": "ja",
    "japanese": "ja",
    "日文": "ja",
    "日语": "ja",
    "日本語": "ja",
    "fr": "fr",
    "fr-fr": "fr",
    "french": "fr",
    "法语": "fr",
    "法文": "fr",
    "français": "fr",
    "de": "de",
    "de-de": "de",
    "german": "de",
    "德语": "de",
    "德文": "de",
    "deutsch": "de",
    "es": "es",
    "es-es": "es",
    "spanish": "es",
    "西班牙语": "es",
    "español": "es",
    "ko": "ko",
    "ko-kr": "ko",
    "korean": "ko",
    "韩语": "ko",
    "韩文": "ko",
    "한국어": "ko",
    "ru": "ru",
    "russian": "ru",
    "俄语": "ru",
    "俄文": "ru",
    "pt": "pt",
    "portuguese": "pt",
    "葡萄牙语": "pt",
    "it": "it",
    "italian": "it",
    "意大利语": "it",
    "ar": "ar",
    "arabic": "ar",
    "阿拉伯语": "ar",
}

_LANG_DISPLAY_NAMES: dict[str, str] = {
    "zh-CN": "简体中文",
    "zh-TW": "繁體中文",
    "en": "English",
    "ja": "日本語",
    "fr": "Français（法语）",
    "de": "Deutsch（德语）",
    "es": "Español（西班牙语）",
    "ko": "한국어（韩语）",
    "ru": "Русский（俄语）",
    "pt": "Português（葡萄牙语）",
    "it": "Italiano（意大利语）",
    "ar": "العربية（阿拉伯语）",
}


def _resolve_preferred_target_lang() -> str:
    """读取用户界面偏好语言（appearance.language），默认简体中文。"""
    prefs = db.get_setting("user_preferences", {}) or {}
    app_cfg = prefs.get("appearance") if isinstance(prefs, dict) else {}
    raw = str((app_cfg or {}).get("language") or "zh-CN").strip()
    return _LANG_ALIASES.get(raw.lower(), raw or "zh-CN")


def _normalize_target_lang(lang: str | None) -> str:
    raw = re.sub(r"[\r\n\t]+", " ", str(lang or "")).strip()
    low = raw.lower()
    if not raw or low in ("auto", "preferred", "follow", "default"):
        return _resolve_preferred_target_lang()
    if low in _LANG_ALIASES:
        return _LANG_ALIASES[low]
    # 透传任意自定义目标语言（如 pt-BR / Esperanto / 古汉语 / 粤语），防注入换行且限长 40
    cleaned = re.sub(r"[^\w\-\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af\u00c0-\u024f ]+", "", raw).strip()[:40]
    return cleaned or _resolve_preferred_target_lang()


def _lang_display_name(code: str) -> str:
    return _LANG_DISPLAY_NAMES.get(code, code or "简体中文")


def _stash_protected_segments(text: str) -> tuple[str, list[str]]:
    """无损暂存代码块、公式与 Markdown 图片，防止翻译改写公式、代码或配图链接。"""
    saved: list[str] = []
    out = str(text or "")

    def _replace(m: re.Match[str]) -> str:
        idx = len(saved)
        saved.append(m.group(0))
        return f"@@KWPROT{idx}@@"

    for pat in _PROT_TOKEN_PATTERNS:
        out = pat.sub(_replace, out)
    return out, saved


def _restore_protected_segments(text: str, saved: list[str]) -> str:
    """还原受保护的公式、代码与图片片段；若模型遗漏关键占位符（尤其是图片/代码块）则补回。"""
    out = str(text or "")
    missing: list[str] = []
    for i, raw in enumerate(saved):
        tok = f"@@KWPROT{i}@@"
        if tok in out:
            out = out.replace(tok, raw)
        else:
            # 允许模型不小心在占位符外加空格的容错还原
            loose = re.compile(rf"@@\s*KWPROT\s*{i}\s*@@", re.I)
            if loose.search(out):
                out = loose.sub(lambda _m, r=raw: r, out)
            elif raw.startswith("![") or raw.startswith("```") or raw.startswith("~~~") or raw.startswith("$$"):
                missing.append(raw)
    if missing:
        out = f"{out.rstrip()}\n\n" + "\n\n".join(missing)
    return out


def _builtin_reference_translation(stem: str, explanation: str, target_lang: str) -> tuple[str, str] | None:
    """离线演示模式下，为典型日/英文竞赛与经典数电题提供准确参考中文译文（保留所有公式、配图与样例）。"""
    if target_lang != "zh-CN":
        return None
    s = str(stem or "")
    # JOI 2006 予選 C（骰子翻滚题）
    if "JOI 2006 予選 C" in s or ("サイコロ" in s and "North" in s and "East" in s and "Right" in s):
        figs = _IMG_MD_RE.findall(s)
        fig_md = [f"![{(alt or '题目附图').strip()}]({url})" for alt, url in figs]
        base_img = fig_md[0] if len(fig_md) >= 1 else ""
        op_imgs = "\n".join(fig_md[1:]) if len(fig_md) > 1 else ""
        translated_stem = (
            "JOI 2006 预选赛 C（骰子翻滚）\n\n"
            "分值：$100$ 分\n\n"
            "#### 题目描述\n\n"
            "一枚骰子按如下初始朝向放置：\n\n"
            "上面为 $1$，南面为 $2$，东面为 $3$。骰子相对两面点数之和恒为 $7$，因此看不见的三个面分别是北面 $5$、西面 $4$、底面 $6$。\n\n"
            f"{base_img}\n\n"
            "从该初始状态出发，依次按指令翻转或旋转骰子。共有 $6$ 种操作：\n\n"
            f"{op_imgs}\n\n"
            "- `North`、`East`、`South`、`West`：将骰子向指定方向滚动 $90$ 度。\n"
            "- `Right`、`Left`：保持顶面与底面不变，在水平方向顺时针/逆时针旋转 $90$ 度（注意图示旋转方向）。\n\n"
            "初始时顶面点数 $1$ 计入总和；此后每执行完 $1$ 次操作，都将当前顶面点数累加到总和中。请编写程序，在完成全部操作后输出最终总和。\n\n"
            "输入第 $1$ 行为操作总数 $n$（$n \\leqq 10\\,000$），接下来 $n$ 行每行给出 `North`、`East`、`South`、`West`、`Right`、`Left` 中的一种指令。输出最终总和并在末尾换行。\n\n"
            "---\n\n"
            "#### 样例输入 1\n\n~~~\n5\nNorth\nNorth\nEast\nSouth\nWest\n~~~\n\n"
            "#### 样例输出 1\n\n~~~\n21\n~~~\n\n---\n\n"
            "#### 样例输入 2\n\n~~~\n8\nWest\nNorth\nLeft\nSouth\nRight\nNorth\nLeft\nEast\n~~~\n\n"
            "#### 样例输出 2\n\n~~~\n34\n~~~"
        )
        return translated_stem, explanation
    if "JOI 2006 予選 A" in s or ("A と B の $2$ 人のプレーヤー" in s):
        translated_stem = (
            "JOI 2006 预选赛 A（卡牌比大小）\n\n"
            "分值：$100$ 分\n\n"
            "#### 题目描述\n\n"
            "两位玩家 A 与 B 各有 $n$ 张写有 $0$ 到 $9$ 数字的卡牌，排成一列。每轮双方同时翻开最左侧尚未翻开的 $1$ 张牌：数字较大的一方赢得这两张牌，并将两张牌数字之和计入自己得分；若数字相等则平局，各自收回自己的卡牌并加上对应数字。\n\n"
            "输入第 $1$ 行为卡牌数 $n$（$n \\leqq 10\\,000$），随后 $n$ 行每行包含两个空格分隔的整数，分别为 A 与 B 该轮翻开的卡牌数字。请在一行内输出游戏结束时 A 与 B 的最终得分（以空格分隔并换行）。\n\n"
            "---\n\n"
            "#### 样例输入 1\n\n~~~\n3\n9 1\n5 4\n0 8\n~~~\n\n"
            "#### 样例输出 1\n\n~~~\n19 8\n~~~"
        )
        return translated_stem, explanation
    if "JOI 2006 予選 B" in s or ("与えられた変換表にもとづき" in s):
        translated_stem = (
            "JOI 2006 预选赛 B（字符映射表转换）\n\n"
            "分值：$100$ 分\n\n"
            "#### 题目描述\n\n"
            "给定一张字符转换表，按表逐字符转换输入数据。字符为英文字母（区分大小写）或数字。若某字符出现在转换表左侧，则替换为右侧对应字符（每个原始字符只转换一次，不对转换结果再次映射）；不在表中的字符保持不变。最终把所有字符连成一行输出并换行。\n\n"
            "输入第 $1$ 行为转换表行数 $n$，随后 $n$ 行每行两个空格分隔的字符；接着第 $n+2$ 行为数据行数 $m$（$m < 10^8$），随后 $m$ 行每行 $1$ 个字符。\n\n"
            "---\n\n"
            "#### 样例输入 1\n\n~~~\n3\nA a\n0 5\n5 4\n10\nA\nB\nC\n0\n1\n4\n5\na\nb\nA\n~~~\n\n"
            "#### 样例输出 1\n\n~~~\naBC5144aba\n~~~"
        )
        return translated_stem, explanation
    if "JOI 2006 予選 D" in s or ("大きさが異なる $n$ 個のコップ" in s):
        figs = _IMG_MD_RE.findall(s)
        fig_line = "\n".join(f"![{(alt or '题目附图').strip()}]({url})" for alt, url in figs)
        translated_stem = (
            "JOI 2006 预选赛 D（三托盘移杯子）\n\n"
            "分值：$100$ 分\n\n"
            "#### 题目描述\n\n"
            "有 $n$ 个大小互不相同的杯子与 A、B、C 三个托盘。每个托盘上的杯子按从小到大自下而上叠放（最大杯子在最上方）。\n\n"
            f"{fig_line}\n\n"
            "规则：\n"
            "1. 每次只能移动某个托盘最上方（最大）的 $1$ 个杯子；\n"
            "2. 不能把较小的杯子放到较大的杯子上方；\n"
            "3. 只能在相邻托盘间移动（A↔B 或 B↔C），不允许 A 与 C 直接互移。\n\n"
            "给定初始状态与步数上限 $m$（$1 \\leqq n \\leqq 15$，$1 \\leqq m \\leqq 15\\,000\\,000$），判断是否能在 $m$ 步内将所有杯子全部移到 A 或 C 托盘；若可行输出最少步数，否则输出 $-1$。"
        )
        return translated_stem, explanation
    if "file 01195" in s or ("base ten" in s.lower() and "5,183" in s):
        translated_stem = (
            "Kuphaldt 经典题 01195\n\n"
            "我们日常生活中使用的计数制称为*十进制*（base ten / decimal）。“十进制”的准确含义是什么？\n\n"
            "给定下面的十进制数，请分别指出位于“个位”、“十位”、“百位”和“千位”的数字：\n\n"
            "$$5,183$$"
        )
        translated_exp = (
            "“十进制”指用 10 个基本数字符号（0、1、2、3、4、5、6、7、8、9）按位权组合表示数值。\n\n"
            "拆分 5,183：\n- 个位：**3**\n- 十位：**8**\n- 百位：**1**\n- 千位：**5**\n\n"
            "教师备注：人们往往对十进制习以为常，此题旨在帮助建立“基数与位权”意识，为学习二进制与十六进制打下基础。"
        )
        return translated_stem, translated_exp
    if "file 01198" in s or ("numeration system with a base of *two*" in s.lower()):
        translated_stem = (
            "Kuphaldt 经典题 01198\n\n"
            "数字计算机采用*二进制*（base two）而非日常习惯的十进制，因为在硬件电路上实现二进制计数要简洁得多。结合数制知识回答以下问题：\n\n"
            "- 二进制中有多少个不同的基本数字符号？\n"
            "- 二进制各位的位权分别是多少？\n"
            "- 十进制数“17”用二进制如何表示？\n"
            "- 十进制中的每一位称为“数字位（digit）”，二进制中的每一位称为什么？"
        )
        translated_exp = (
            "二进制只有两个有效符号：0 和 1；相邻高位的位权是低位的 2 倍（$1, 2, 4, 8, 16, \\dots$）；"
            "17 的二进制表示为 `10001`；二进制中的每一位称为**比特（bit）**。"
        )
        return translated_stem, translated_exp
    return None


def _mock_store_translate(req) -> str:
    txt = req.messages[-1].content if req.messages else ""
    m_lang = re.search(r"目标语言：([^\n]+)", txt)
    target = _normalize_target_lang(m_lang.group(1) if m_lang else "zh-CN")
    m_json = re.search(r"原题 JSON：\s*(\{[\s\S]*\})\s*$", txt)
    payload: dict[str, Any] = {}
    if m_json:
        try:
            payload = json.loads(m_json.group(1))
        except Exception:  # noqa: BLE001
            payload = {}
    stem = str(payload.get("stem") or "")
    options = list(payload.get("options") or [])
    explanation = str(payload.get("explanation") or "")
    return json.dumps(
        {
            "stem": stem,
            "options": options,
            "explanation": explanation,
            "mock_untranslated": True,
            "target_lang": target,
        },
        ensure_ascii=False,
    )


register_mock("store_translate", _mock_store_translate)


def _load_material_items_for_pack(catalog_item: dict[str, Any] | None, target_kb: dict[str, Any] | None, pack_meta: dict[str, Any], wanted: set[str], limit: int) -> list[dict[str, Any]]:
    """提取讲义/资料包或已导入知识库文档条目，支持与题目同一管线按目标语言翻译与缓存。"""
    docs: list[tuple[str, str, str]] = []  # (doc_id, title, body)
    if target_kb:
        for d in kb.list_documents(target_kb["id"]):
            chunks = db.q("SELECT text FROM chunks WHERE doc_id=? ORDER BY ord ASC", (d["id"],))
            body = "\n\n".join(str(c.get("text") or "") for c in chunks if str(c.get("text") or "").strip())
            if body.strip():
                docs.append((str(d["id"]), str(d.get("title") or "资料"), body))
    elif catalog_item:
        pid = catalog_item["id"]
        if catalog_item.get("delivery") == "builtin-seed" and catalog_item.get("local_path"):
            pdir = _resolve_under_seed_root(catalog_item["local_path"], expect_dir=True)
            if pdir is not None:
                files = sorted(
                    f for f in pdir.rglob("*")
                    if f.is_file()
                    and f.suffix.lower() in (".md", ".markdown", ".txt", ".wiki", ".html", ".htm")
                    and f.name.upper() != "LICENSE"
                )
                for idx, f in enumerate(files):
                    raw = f.read_text(encoding="utf-8", errors="replace")
                    if f.suffix.lower() == ".wiki":
                        raw = _wikitext_to_markdown(raw, f.stem.replace("_", " "))
                    else:
                        raw = _rewrite_relative_images(raw, pid)
                    if raw.strip():
                        docs.append((f"{pid}:doc:{idx}", f.stem.replace("_", " "), raw))
        elif catalog_item.get("builtin_kb_id"):
            c = next((x for x in kb_catalog.FOUNDATION_KBS if x["catalog_id"] == catalog_item["builtin_kb_id"]), None)
            for idx, d in enumerate((c or {}).get("docs") or []):
                if str(d.get("text") or "").strip():
                    docs.append((f"{pid}:doc:{idx}", str(d.get("title") or f"文档 {idx + 1}"), str(d.get("text") or "")))
        elif catalog_item.get("builtin_docs"):
            for idx, d in enumerate(catalog_item.get("builtin_docs") or []):
                if isinstance(d, dict) and str(d.get("text") or "").strip():
                    docs.append((f"{pid}:doc:{idx}", str(d.get("title") or f"文档 {idx + 1}"), str(d.get("text") or "")))

    out: list[dict[str, Any]] = []
    for doc_id, title, body in docs:
        if wanted and doc_id not in wanted:
            continue
        out.append({
            "id": doc_id,
            "item_kind": "material",
            "title": title,
            "stem": body[:3200],
            "qtype": "material",
            "options": [],
            "answer": "",
            "explanation": "",
            "source": pack_meta.get("attribution") or pack_meta.get("title") or "",
            "source_url": pack_meta.get("source_url") or "",
        })
        if not wanted and len(out) >= limit:
            break
    return out


def _resolve_pack_and_questions(pack_id: str, question_ids: list[str] | None, limit: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """将 pack_id 解析为已安装题集、知识库或种子/内置资料包，并提取来源许可证与署名元数据。"""
    qset = exercises.get_set(pack_id)
    target_kb = None
    catalog_item = None
    if qset:
        src = str(qset.get("source") or "")
        meta = qset.get("meta") if isinstance(qset.get("meta"), dict) else {}
        cand_pid = meta.get("pack_id") or (src[len("store:"):] if src.startswith("store:") else "")
        if cand_pid:
            catalog_item = _find_entry_sync(cand_pid)
    else:
        target_kb = kb.get_kb(pack_id)
        catalog_item = _find_entry_sync(pack_id)
        installed_map = _get_installed_map()
        inst = installed_map.get(pack_id)
        if inst and inst.get("target_type") == "question_set" and inst.get("target_id"):
            qset = exercises.get_set(inst["target_id"])
        elif inst and inst.get("target_type") == "kb" and inst.get("target_id") and not target_kb:
            target_kb = kb.get_kb(inst["target_id"])
        if not qset:
            row = db.q1("SELECT id FROM question_sets WHERE source=?", (f"store:{pack_id}",))
            if row:
                qset = exercises.get_set(row["id"])

    if not qset and not target_kb and not catalog_item:
        raise DomainKeyError("ERR_STORE_TARGET_NOT_FOUND", params={"pack_id": pack_id})

    qset_meta = (qset.get("meta") if qset and isinstance(qset.get("meta"), dict) else {}) or {}
    kb_meta = (target_kb.get("meta") if target_kb and isinstance(target_kb.get("meta"), dict) else {}) or {}
    license_str = str(qset_meta.get("license") or kb_meta.get("license") or (catalog_item or {}).get("license") or "")
    attribution_str = str(qset_meta.get("attribution") or kb_meta.get("attribution") or (catalog_item or {}).get("attribution") or "")
    source_url = str(qset_meta.get("source_url") or kb_meta.get("source_url") or (catalog_item or {}).get("source_url") or "")
    pack_meta = {
        "pack_id": str(qset_meta.get("pack_id") or kb_meta.get("pack_id") or (catalog_item or {}).get("id") or pack_id),
        "set_id": qset["id"] if qset else "",
        "kb_id": target_kb["id"] if target_kb else "",
        "content_kind": "material" if (target_kb or (catalog_item and catalog_item.get("kind") in ("notes", "worksheet", "reference"))) else "question",
        "title": (qset or target_kb or catalog_item or {}).get("name") or (catalog_item or {}).get("title") or pack_id,
        "license": license_str,
        "attribution": attribution_str,
        "source_url": source_url,
    }

    items: list[dict[str, Any]] = []
    wanted = set(question_ids or [])
    if qset:
        qs = exercises.list_questions(set_id=qset["id"])
        for q in qs:
            if wanted and q["id"] not in wanted:
                continue
            items.append({
                "id": q["id"],
                "item_kind": "question",
                "stem": str(q.get("stem") or ""),
                "qtype": str(q.get("qtype") or "short"),
                "options": list(q.get("options") or []),
                "answer": str(q.get("answer") or ""),
                "explanation": str(q.get("explanation") or ""),
                "source": str(q.get("source") or ""),
                "source_url": str(q.get("source_url") or source_url),
            })
            if not wanted and len(items) >= limit:
                break
    elif catalog_item and catalog_item.get("delivery") == "builtin-seed" and catalog_item.get("questions_file"):
        qs = _load_seed_questions(catalog_item)
        for idx, q in enumerate(qs):
            qid = f"{catalog_item['id']}:{idx}"
            if wanted and qid not in wanted:
                continue
            items.append({
                "id": qid,
                "item_kind": "question",
                "stem": str(q.get("stem") or ""),
                "qtype": str(q.get("qtype") or "short"),
                "options": list(q.get("options") or []),
                "answer": str(q.get("answer") or ""),
                "explanation": str(q.get("explanation") or ""),
                "source": str(q.get("source") or ""),
                "source_url": str(q.get("source_url") or source_url),
            })
            if not wanted and len(items) >= limit:
                break
    elif catalog_item and catalog_item.get("delivery") == "builtin-app" and catalog_item.get("builtin_bank_id"):
        bank = next((b for b in exercises.FOUNDATION_QUESTION_BANKS if b["id"] == catalog_item["builtin_bank_id"]), None)
        for idx, q in enumerate((bank or {}).get("items") or []):
            qid = f"{catalog_item['id']}:{idx}"
            if wanted and qid not in wanted:
                continue
            items.append({
                "id": qid,
                "item_kind": "question",
                "stem": str(q.get("stem") or ""),
                "qtype": str(q.get("qtype") or "short"),
                "options": list(q.get("options") or []),
                "answer": str(q.get("answer") or ""),
                "explanation": str(q.get("explanation") or ""),
                "source": str((bank or {}).get("title") or ""),
                "source_url": source_url,
            })
            if not wanted and len(items) >= limit:
                break
    else:
        items = _load_material_items_for_pack(catalog_item, target_kb, pack_meta, wanted, limit)

    if not pack_meta["license"] or not pack_meta["attribution"]:
        first_src = next((it.get("source") for it in items if it.get("source")), "")
        if first_src:
            if not pack_meta["attribution"]:
                pack_meta["attribution"] = first_src
            if not pack_meta["license"] and "CC BY-SA 4.0" in first_src:
                pack_meta["license"] = "CC BY-SA 4.0"
            elif not pack_meta["license"] and "CC BY 1.0" in first_src:
                pack_meta["license"] = "CC BY 1.0"
            elif not pack_meta["license"] and "MIT" in first_src:
                pack_meta["license"] = "MIT"
    return pack_meta, items


BATCH_TRANSLATE_CONFIRM_THRESHOLD = 5


def _resolve_translate_provider() -> tuple[provider_registry.LLM, bool]:
    """解析翻译任务模型句柄：遵循 aux_use_paid_model 与后台本地模型锁，并在已配置真实在线模型时显式暴露给双轨预算硬闸门。"""
    routes = provider_registry.get_routes()
    mid = routes.get("summarize") or "mock"
    m = provider_registry.get_model(mid)
    if not m or not m.get("enabled", 1) or m.get("provider") == "mock":
        budget = provider_registry.get_budget_status()
        if budget.get("aux_use_paid_model", True):
            for pref_t in ("chat", "tutor", "quiz"):
                cmid = routes.get(pref_t)
                if cmid and cmid != "mock":
                    cm = provider_registry.get_model(cmid)
                    if cm and cm.get("enabled", 1) and cm.get("provider") != "mock" and not provider_registry.is_local_model(cm):
                        m = cm
                        break
    if m and m.get("enabled", 1) and m.get("provider") != "mock":
        if provider_registry.is_airgapped_offline() and provider_registry.is_cloud_model(m):
            mock_m = provider_registry.get_model("mock") or {"id": "mock", "provider": "mock", "model": "mock-1"}
            return provider_registry.LLM(mock_m, "summarize"), True
        return provider_registry.LLM(m, "summarize", explicit_override=False), False
    prov = llm_for("summarize")
    return prov, (prov.model or {}).get("provider") == "mock"


def _enforce_translate_budget_gate(provider: provider_registry.LLM, is_mock: bool) -> None:
    """接入预算双轨闸门（包月/免费/本地配额轨 + 按量 USD 轨 + 辅助调用次数上限）。"""
    if is_mock:
        return
    provider_registry.check_budget_gate(provider.model, purpose="store_translate")
    st = provider_registry.get_budget_status()
    if st.get("calls_exceeded"):
        raise BudgetExceededError(
            "ERR_BUDGET_AUX_CALL_LIMIT",
            track="subscription",
            reason="aux_call_limit",
            budget_status=st,
            params={
                "used": st.get("today_aux_calls", 0),
                "limit": st.get("daily_call_limit", 0),
                "rollover_hour": f"{st['rollover_hour']:02d}:00",
            },
        )


def _compute_translation_plan(
    pack_id: str,
    *,
    target_lang: str = "",
    question_ids: list[str] | None = None,
    limit: int = 20,
    force: bool = False,
) -> dict[str, Any]:
    tlang = _normalize_target_lang(target_lang)
    lim = max(1, min(int(limit or 20), 60))
    purge_poisoned_translation_cache()
    pack_meta, questions = _resolve_pack_and_questions(pack_id, question_ids, lim)
    if not questions:
        raise DomainValueError("ERR_STORE_TRANSLATE_EMPTY")

    provider, is_mock = _resolve_translate_provider()
    db_scope = str(config.db_path())

    cached_items: dict[str, tuple[dict[str, Any], bool]] = {}  # qid -> (row, from_mem_mock)
    uncached_questions: list[dict[str, Any]] = []
    cache_keys: dict[str, tuple[str, str]] = {}  # qid -> (src_hash, cache_key)

    for q in questions:
        qid = q["id"]
        orig_stem = q["stem"]
        orig_opts = list(q["options"] or [])
        orig_exp = q["explanation"]
        src_hash = hashlib.sha256(
            json.dumps({"s": orig_stem, "o": orig_opts, "e": orig_exp}, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()[:16]
        cache_key = hashlib.sha256(f"{pack_meta['pack_id']}|{qid}|{tlang}|{src_hash}".encode("utf-8")).hexdigest()[:32]
        cache_keys[qid] = (src_hash, cache_key)

        hit = None
        from_mem = False
        if not force:
            hit = db.q1(
                "SELECT * FROM store_question_translations WHERE cache_key=? AND mock_fallback=0",
                (cache_key,),
            )
            if hit is None and is_mock and (db_scope, cache_key) in _MOCK_REF_MEMORY_CACHE:
                hit = _MOCK_REF_MEMORY_CACHE[(db_scope, cache_key)]
                from_mem = True
        if hit is not None:
            cached_items[qid] = (hit, from_mem)
        else:
            uncached_questions.append(q)

    est_in = 0
    est_out = 0
    for q in uncached_questions:
        body_toks = max(
            40,
            util.count_tokens(q["stem"])
            + sum(util.count_tokens(o) for o in (q.get("options") or []))
            + util.count_tokens(q.get("explanation") or ""),
        )
        est_in += body_toks + 160  # 含系统提示与约束指令
        est_out += max(48, int(body_toks * 1.15))

    billing_mode = provider_registry.infer_model_billing_mode(provider.model)
    billing_track = provider_registry.model_billing_track(provider.model)
    est_cost = (
        0.0
        if (is_mock or not uncached_questions)
        else round(
            provider_registry.compute_usage_cost_for_model(
                provider.model,
                Usage(input=est_in, output=est_out),
                kind="llm",
            ),
            6,
        )
    )
    budget_status = provider_registry.get_budget_status()
    budget_blocked = False
    budget_reason = ""
    if uncached_questions and not is_mock:
        try:
            _enforce_translate_budget_gate(provider, is_mock)
        except BudgetExceededError as e:
            budget_blocked = True
            budget_reason = str(e)

    uncached_count = len(uncached_questions)
    estimate = {
        "ok": True,
        "pack_id": pack_meta["pack_id"],
        "set_id": pack_meta["set_id"],
        "title": pack_meta["title"],
        "target_lang": tlang,
        "target_lang_name": _lang_display_name(tlang),
        "total": len(questions),
        "cached_count": len(cached_items),
        "uncached_count": uncached_count,
        "threshold": BATCH_TRANSLATE_CONFIRM_THRESHOLD,
        "needs_confirmation": uncached_count > BATCH_TRANSLATE_CONFIRM_THRESHOLD,
        "estimated_calls": uncached_count,
        "estimated_tokens_in": est_in,
        "estimated_tokens_out": est_out,
        "estimated_tokens_total": est_in + est_out,
        "model_id": str((provider.model or {}).get("id") or "mock"),
        "model_name": str((provider.model or {}).get("name") or (provider.model or {}).get("model") or "离线演示模型"),
        "is_mock": is_mock,
        "billing_mode": billing_mode,
        "billing_track": billing_track,
        "show_usd": billing_track == "payg" and not is_mock,
        "estimated_cost_usd": est_cost,
        "budget_blocked": budget_blocked,
        "budget_reason": budget_reason,
        "budget": budget_status,
    }
    return {
        "tlang": tlang,
        "pack_meta": pack_meta,
        "questions": questions,
        "provider": provider,
        "is_mock": is_mock,
        "db_scope": db_scope,
        "cached_items": cached_items,
        "uncached_questions": uncached_questions,
        "cache_keys": cache_keys,
        "estimate": estimate,
    }


def estimate_pack_translation(
    pack_id: str,
    *,
    target_lang: str = "",
    question_ids: list[str] | None = None,
    limit: int = 20,
    force: bool = False,
) -> dict[str, Any]:
    """预估翻译批量题目/资料的缓存命中数、未缓存调用数、Token 与双轨额度状态（零模型调用）。"""
    plan = _compute_translation_plan(
        pack_id,
        target_lang=target_lang,
        question_ids=question_ids,
        limit=limit,
        force=force,
    )
    return plan["estimate"]


async def translate_pack_questions(
    pack_id: str,
    *,
    target_lang: str = "",
    question_ids: list[str] | None = None,
    limit: int = 20,
    force: bool = False,
    confirm_batch: bool = False,
) -> dict[str, Any]:
    """按题或按包翻译外语题目/资料并缓存真实译文；支持任意目标语言、>5 未缓存额度确认与预算双轨闸门。"""
    plan = _compute_translation_plan(
        pack_id,
        target_lang=target_lang,
        question_ids=question_ids,
        limit=limit,
        force=force,
    )
    tlang = plan["tlang"]
    pack_meta = plan["pack_meta"]
    questions = plan["questions"]
    provider = plan["provider"]
    is_mock = plan["is_mock"]
    db_scope = plan["db_scope"]
    cached_items = plan["cached_items"]
    uncached_questions = plan["uncached_questions"]
    cache_keys = plan["cache_keys"]
    estimate = plan["estimate"]
    model_id = str((provider.model or {}).get("id") or "mock")
    lang_name = _lang_display_name(tlang)

    if len(uncached_questions) > BATCH_TRANSLATE_CONFIRM_THRESHOLD and not confirm_batch:
        return {
            "ok": True,
            "pack_id": pack_meta["pack_id"],
            "set_id": pack_meta["set_id"],
            "title": pack_meta["title"],
            "target_lang": tlang,
            "license": pack_meta["license"],
            "attribution": pack_meta["attribution"],
            "source_url": pack_meta["source_url"],
            "needs_confirmation": True,
            "confirmed": False,
            "threshold": BATCH_TRANSLATE_CONFIRM_THRESHOLD,
            "total": len(questions),
            "cached_count": len(cached_items),
            "uncached_count": len(uncached_questions),
            "translated_count": 0,
            "mock_fallback_count": 0,
            "untranslated_count": 0,
            "estimate": estimate,
            "budget": estimate["budget"],
            "items": [],
        }

    # 仅在存在未缓存条目且使用真实模型时触发预算双轨硬闸门（100% 缓存命中始终零调用放行）
    if uncached_questions and not is_mock:
        _enforce_translate_budget_gate(provider, is_mock)

    results: list[dict[str, Any]] = []
    cached_hits = 0
    translated_now = 0
    mock_fallback_count = 0
    untranslated_count = 0

    for q in questions:
        qid = q["id"]
        orig_stem = q["stem"]
        orig_opts = list(q["options"] or [])
        orig_exp = q["explanation"]
        src_hash, cache_key = cache_keys[qid]

        if qid in cached_items:
            cached, from_mem = cached_items[qid]
            cached_hits += 1
            if from_mem:
                mock_fallback_count += 1
                results.append({
                    "question_id": qid,
                    "target_lang": tlang,
                    "stem": cached["stem"],
                    "options": list(cached.get("options") or orig_opts),
                    "explanation": cached["explanation"],
                    "answer": q["answer"],
                    "cached": True,
                    "mock_fallback": True,
                    "untranslated": False,
                    "notice": "离线示例译文（仅内存态展示，未写入正式译文缓存）",
                    "license": pack_meta["license"],
                    "attribution": pack_meta["attribution"] or q["source"],
                    "source_url": q["source_url"] or pack_meta["source_url"],
                })
            else:
                results.append({
                    "question_id": qid,
                    "target_lang": tlang,
                    "stem": cached["stem"],
                    "options": config.loads(cached["options"], orig_opts),
                    "explanation": cached["explanation"],
                    "answer": q["answer"],
                    "cached": True,
                    "mock_fallback": False,
                    "untranslated": False,
                    "license": pack_meta["license"],
                    "attribution": pack_meta["attribution"] or q["source"],
                    "source_url": q["source_url"] or pack_meta["source_url"],
                })
            continue

        # 离线演示模式：优先命中内建高保真参考译文（仅内存态返回，绝不写入 SQLite 缓存表），其余诚实提示配置在线模型
        if is_mock:
            ref = _builtin_reference_translation(orig_stem, orig_exp, tlang)
            if ref is not None:
                tr_stem, tr_exp = ref
                mock_fallback_count += 1
                translated_now += 1
                _MOCK_REF_MEMORY_CACHE[(db_scope, cache_key)] = {
                    "stem": tr_stem,
                    "options": list(orig_opts),
                    "explanation": tr_exp,
                }
                results.append({
                    "question_id": qid,
                    "target_lang": tlang,
                    "stem": tr_stem,
                    "options": orig_opts,
                    "explanation": tr_exp,
                    "answer": q["answer"],
                    "cached": False,
                    "mock_fallback": True,
                    "untranslated": False,
                    "notice": "离线示例译文（配置在线模型后可实时翻译整包题目，不会污染正式译文缓存）",
                    "license": pack_meta["license"],
                    "attribution": pack_meta["attribution"] or q["source"],
                    "source_url": q["source_url"] or pack_meta["source_url"],
                })
                continue
            untranslated_count += 1
            results.append({
                "question_id": qid,
                "target_lang": tlang,
                "stem": orig_stem,
                "options": orig_opts,
                "explanation": orig_exp,
                "answer": q["answer"],
                "cached": False,
                "mock_fallback": True,
                "untranslated": True,
                "notice": "当前为离线演示模型，暂不支持自动翻译该项；请在「设置 → 模型服务」配置在线模型后重试。",
                "license": pack_meta["license"],
                "attribution": pack_meta["attribution"] or q["source"],
                "source_url": q["source_url"] or pack_meta["source_url"],
            })
            continue

        # 逐题发出模型请求前复检预算双轨硬闸门，防止批译中途突破 aux_daily_call_limit 或金额/配额红线
        _enforce_translate_budget_gate(provider, is_mock)

        # 在线模型翻译：无损暂存代码/公式/图片 → 严格 JSON 输出 → 校验占位符与选项数 → 写入缓存
        st_stem, saved_stem = _stash_protected_segments(orig_stem)
        st_exp, saved_exp = _stash_protected_segments(orig_exp)
        st_opts: list[str] = []
        saved_opts: list[list[str]] = []
        for opt in orig_opts:
            so, sv = _stash_protected_segments(opt)
            st_opts.append(so)
            saved_opts.append(sv)

        is_mat = q.get("item_kind") == "material"
        prompt = (
            f"请把下面这篇{'学习资料' if is_mat else '习题'}准确翻译为{lang_name}。\n"
            "严格要求：\n"
            "1. 文本中所有形如 @@KWPROT0@@、@@KWPROT1@@ 的占位符代表数学公式、代码块或配图，必须原样保留且不要改写或删除。\n"
            "2. 不要改变选项的数量、顺序或语义对错关系。\n"
            "3. 不要增删原有条件、数值或输入输出样例；译文自然清晰，不要加多余寒暄或装饰括号。\n"
            f"目标语言：{tlang}\n"
            f"{'原文' if is_mat else '原题'} JSON：\n{json.dumps({'stem': st_stem, 'options': st_opts, 'explanation': st_exp}, ensure_ascii=False)}\n"
            "只输出 JSON：{\"stem\": \"译后正文或题干\", \"options\": [\"译后选项...\"], \"explanation\": \"译后解析\"}"
        )
        sys_msg = (
            "你是严谨的学科翻译助手。只输出合法 JSON，严格保留所有 @@KWPROT*@@ 占位符，"
            "绝不改动数学公式、程序代码、配图引用与选项对错关系。"
        )
        try:
            data = await provider.json(prompt, system=sys_msg, purpose="store_translate", default={})
        except BudgetExceededError:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("在线翻译调用失败（不写入缓存）：%s", type(e).__name__)
            data = {}
        if not isinstance(data, dict) or not str(data.get("stem") or "").strip():
            tr_stem, tr_opts, tr_exp = orig_stem, orig_opts, orig_exp
            untranslated_count += 1
            results.append({
                "question_id": qid,
                "target_lang": tlang,
                "stem": tr_stem,
                "options": tr_opts,
                "explanation": tr_exp,
                "answer": q["answer"],
                "cached": False,
                "mock_fallback": False,
                "untranslated": True,
                "notice": "本次翻译响应异常，已保留原文（未写入译文缓存）。",
                "license": pack_meta["license"],
                "attribution": pack_meta["attribution"] or q["source"],
                "source_url": q["source_url"] or pack_meta["source_url"],
            })
            continue

        tr_stem = _restore_protected_segments(str(data.get("stem") or ""), saved_stem)
        tr_exp = _restore_protected_segments(str(data.get("explanation") or ""), saved_exp) if orig_exp else ""
        raw_tr_opts = data.get("options") if isinstance(data.get("options"), list) else []
        options_mismatched = bool(orig_opts) and len(raw_tr_opts) != len(orig_opts)
        if not orig_opts:
            tr_opts = []
        elif not options_mismatched:
            tr_opts = [
                _restore_protected_segments(str(ro or orig_opts[i]), saved_opts[i])
                for i, ro in enumerate(raw_tr_opts)
            ]
        else:
            tr_opts = orig_opts

        translated_now += 1
        # 仅当选项结构完全保真时才写入持久化译文缓存；选项数异常回退绝不污染缓存表
        if not options_mismatched:
            db.exec(
                """INSERT OR REPLACE INTO store_question_translations
                   (cache_key, pack_id, question_id, source_hash, target_lang, stem, options, explanation, model_id, mock_fallback, created)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (cache_key, pack_meta["pack_id"], qid, src_hash, tlang, tr_stem,
                 config.dumps(tr_opts), tr_exp, model_id, 0, db.now()),
            )
        results.append({
            "question_id": qid,
            "target_lang": tlang,
            "stem": tr_stem,
            "options": tr_opts,
            "explanation": tr_exp,
            "answer": q["answer"],
            "cached": False,
            "mock_fallback": False,
            "untranslated": False,
            "notice": "译后选项数异常已回退原选项（未写入持久译文缓存）" if options_mismatched else "",
            "license": pack_meta["license"],
            "attribution": pack_meta["attribution"] or q["source"],
            "source_url": q["source_url"] or pack_meta["source_url"],
        })

    return {
        "ok": True,
        "pack_id": pack_meta["pack_id"],
        "set_id": pack_meta["set_id"],
        "title": pack_meta["title"],
        "target_lang": tlang,
        "license": pack_meta["license"],
        "attribution": pack_meta["attribution"],
        "source_url": pack_meta["source_url"],
        "needs_confirmation": False,
        "confirmed": True,
        "threshold": BATCH_TRANSLATE_CONFIRM_THRESHOLD,
        "total": len(results),
        "cached_count": cached_hits,
        "uncached_count": len(uncached_questions),
        "translated_count": translated_now,
        "mock_fallback_count": mock_fallback_count,
        "untranslated_count": untranslated_count,
        "estimate": estimate,
        "items": results,
    }
