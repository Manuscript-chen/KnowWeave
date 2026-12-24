"""笔记库存储与索引（Obsidian 兼容）。

- Markdown 文件是真相来源；SQLite 中的 ``notes / note_links / notes_fts / note_embeddings`` 仅为可重建索引。
- 所有对外路径均为 **相对 vault 根目录的 POSIX 路径**（如 ``数学/傅里叶级数.md``）。
- 任何越出 vault 的路径（``..``、绝对路径、盘符、符号链接逃逸）以及隐藏目录（``.obsidian`` 等）一律以
  ``ValueError`` 拒绝。
- 笔记不存在时抛出 :class:`NoteNotFoundError`（同时是 ``FileNotFoundError`` 与 ``ValueError`` 的子类）。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import posixpath
import re
import secrets
import sqlite3
import stat
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from .. import config, db
from ..errors import AppError, DomainRuntimeError, DomainValueError, coerce_error_code
from ..util import from_blob, rrf, to_blob, top_k_cosine, truncate_tokens
from . import parser as P

log = logging.getLogger("kw.vault")

__all__ = [
    "INBOX", "MEMORIES", "NoteNotFoundError", "vault_root", "decode_markdown_bytes", "on_startup", "scan", "sync_index",
    "read_note", "write_note", "create_note", "update_frontmatter", "append_to_note",
    "delete_note", "rename_note", "list_notes", "tree", "list_folders", "create_folder",
    "rename_folder", "delete_folder", "private_folders",
    "is_private_path", "is_conflict_path", "is_isolated_path",
    "resolve_link", "backlinks", "unlinked_mentions", "outlinks", "search", "semantic_search", "hybrid_search",
    "list_canvases", "read_canvas", "write_canvas", "sanitize_filename",
]

INBOX = "_inbox"          # AI 总结草稿箱
MEMORIES = "_memories"    # V2 记忆文件目录

NOTE_EXT = ".md"
CANVAS_EXT = ".canvas"
TRASH_DIR = ".trash"      # 与 Obsidian 的"移动到 .trash"行为一致，删除可恢复

_ILLEGAL_SEG = re.compile(r'[<>:"|?*\x00-\x1f]')
_ILLEGAL_NAME = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f]')
_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_CASE_INSENSITIVE_FS = sys.platform in ("win32", "darwin")
_EMBED_BATCH = 32
_EMBED_MAX_TOKENS = 512
_SNIPPET_WIDTH = 120


class NoteNotFoundError(AppError, FileNotFoundError, ValueError):
    """笔记 / 画布不存在。"""

    def __new__(cls, *args: Any, **kwargs: Any):
        msg = args[0] if args else kwargs.get("error_code", "ERR_VAULT_NOTE_NOT_FOUND")
        return FileNotFoundError.__new__(cls, msg)

    def __init__(
        self,
        error_code: str = "ERR_VAULT_NOTE_NOT_FOUND",
        *,
        status_code: int = 404,
        params: dict[str, Any] | None = None,
        detail: str | None = None,
    ) -> None:
        code, det = coerce_error_code(error_code, "ERR_VAULT_NOTE_NOT_FOUND", detail=detail)
        AppError.__init__(self, code, status_code=status_code, params=params, detail=det)


# ================================================================ 路径安全
def vault_root() -> Path:
    """当前笔记库根目录（已解析为绝对路径）。"""
    return config.vault_dir().resolve()


def _norm_rel(path: Any, ext: str | None = None, *, allow_empty: bool = False) -> str:
    """规范化并校验相对路径，返回 POSIX 相对路径。

    规则：反斜杠转正斜杠；拒绝绝对路径/盘符/``..``/隐藏段（以 ``.`` 开头）/Windows 非法字符/
    以空格或点结尾的段；解析后必须仍位于 vault 根目录内（防符号链接逃逸）。
    ``ext`` 不为空时，若路径不以该扩展名结尾则自动补上。
    """
    if path is None:
        path = ""
    if not isinstance(path, str):
        raise DomainValueError("ERR_VAULT_PATH_NOT_STRING")
    p = path.strip().replace("\\", "/")
    if "\x00" in p:
        raise DomainValueError("ERR_VAULT_PATH_ILLEGAL_CHARS", params={"path": path})
    if p.startswith("/") or re.match(r"^[A-Za-z]:", p):
        raise DomainValueError("ERR_VAULT_PATH_ABSOLUTE", params={"path": path})
    parts: list[str] = []
    for seg in p.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            raise DomainValueError("ERR_VAULT_PATH_TRAVERSAL", params={"path": path})
        if seg.startswith("."):
            raise DomainValueError("ERR_VAULT_PATH_HIDDEN", params={"path": path})
        if _ILLEGAL_SEG.search(seg):
            raise DomainValueError("ERR_VAULT_PATH_ILLEGAL_CHARS", params={"path": path})
        if seg != seg.rstrip(" ."):
            raise DomainValueError("ERR_VAULT_PATH_TRAILING_CHAR", params={"path": path})
        stem_upper = seg.split(".", 1)[0].upper()
        if stem_upper in _WIN_RESERVED:
            raise DomainValueError("ERR_VAULT_PATH_RESERVED", params={"name": seg})
        parts.append(seg)
    if not parts:
        if allow_empty:
            return ""
        raise DomainValueError("ERR_VAULT_PATH_EMPTY")
    rel = "/".join(parts)
    if ext and not rel.lower().endswith(ext):
        rel += ext
    root = vault_root()
    full = (root / rel).resolve()
    if full != root and not full.is_relative_to(root):
        raise DomainValueError("ERR_VAULT_PATH_ESCAPE", params={"path": path})
    return rel


def _abs(rel: str) -> Path:
    return vault_root() / rel


def _canonical(rel: str) -> str:
    """大小写不敏感的文件系统上，把路径映射为索引中已存在的实际大小写形式。"""
    if not _CASE_INSENSITIVE_FS:
        return rel
    row = db.q1("SELECT path FROM notes WHERE lower(path)=lower(?)", (rel,))
    if row and row["path"] != rel and _abs(row["path"]).exists():
        return row["path"]
    return rel


def decode_markdown_bytes(data: bytes) -> tuple[str, str]:
    """无损解码外部 Markdown 字节流（支持 UTF-8 / UTF-8-BOM / GBK·GB18030 / UTF-16 LE·BE 含或不含 BOM）。

    返回 ``(text, encoding_name)``；绝不反向写盘破坏原文件。
    """
    if not data:
        return "", "utf-8"
    # 1) UTF-32 BOM 必须在 UTF-16 LE BOM (\xff\xfe) 之前判定
    if data.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        try:
            enc = "utf-32-le" if data.startswith(b"\xff\xfe\x00\x00") else "utf-32-be"
            return data[4:].decode(enc), enc
        except UnicodeDecodeError:
            pass
    # 2) UTF-16 BOM (LE / BE)
    if data.startswith(b"\xff\xfe"):
        try:
            return data[2:].decode("utf-16-le"), "utf-16-le"
        except UnicodeDecodeError:
            pass
    if data.startswith(b"\xfe\xff"):
        try:
            return data[2:].decode("utf-16-be"), "utf-16-be"
        except UnicodeDecodeError:
            pass
    # 3) UTF-8 BOM
    if data.startswith(b"\xef\xbb\xbf"):
        try:
            return data[3:].decode("utf-8"), "utf-8-sig"
        except UnicodeDecodeError:
            pass
    # 4) 无 BOM 的 UTF-16 LE / BE 启发式检测（避免 ASCII NUL 被 UTF-8/GB18030 误吞成乱码）
    if len(data) >= 2 and len(data) % 2 == 0 and b"\x00" in data:
        sample = data[: min(len(data), 4096)]
        even_zeros = sum(1 for i in range(0, len(sample), 2) if sample[i] == 0)
        odd_zeros = sum(1 for i in range(1, len(sample), 2) if sample[i] == 0)
        if odd_zeros != even_zeros:
            candidates = ("utf-16-le", "utf-16-be") if odd_zeros > even_zeros else ("utf-16-be", "utf-16-le")
            for enc in candidates:
                try:
                    decoded = data.decode(enc)
                    if "\x00" not in decoded and "\ufffd" not in decoded:
                        return (decoded[1:] if decoded.startswith("\ufeff") else decoded), enc
                except UnicodeDecodeError:
                    continue
    # 5) UTF-8（无 BOM）
    try:
        text = data.decode("utf-8")
        return (text[1:] if text.startswith("\ufeff") else text), "utf-8"
    except UnicodeDecodeError:
        pass
    # 6) 中文常见外部编码 GB18030（严格超集，无损覆盖 GBK / GB2312）与西文 CP1252
    for enc in ("gb18030", "cp1252"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    text = data.decode("utf-8", errors="replace")
    return (text[1:] if text.startswith("\ufeff") else text), "utf-8-lossy"


def _decode(data: bytes) -> str:
    return decode_markdown_bytes(data)[0]


def _read_text(full: Path) -> str:
    return _decode(full.read_bytes())


def _notify_self_write(rel: str, data: bytes) -> None:
    try:
        from . import watcher as _watcher
        _watcher.record_self_write(rel, data)
    except Exception:  # noqa: BLE001
        log.debug("Failed to record self-write for vault watcher: %s", rel, exc_info=True)


def _notify_self_delete(rel: str) -> None:
    try:
        from . import watcher as _watcher
        _watcher.record_self_delete(rel)
    except Exception:  # noqa: BLE001
        log.debug("Failed to record self-delete for vault watcher: %s", rel, exc_info=True)


def _atomic_write(full: Path, data: bytes) -> None:
    """原子写入：先写同目录临时文件（以 . 开头，扫描会忽略）再 os.replace。"""
    full.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(full.parent), prefix=".kw-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, full)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            log.warning("Failed to remove temporary vault file after atomic write error: %s", tmp, exc_info=True)
        raise


def _is_symlink_or_reparse(path: Path) -> bool:
    """Return True if path is a POSIX symlink or Windows symlink/NTFS junction (ignoring cloud placeholders)."""
    try:
        if path.is_symlink():
            return True
        if os.name == "nt":
            is_junction = getattr(os.path, "isjunction", None)
            if callable(is_junction) and is_junction(path):
                return True
            st = os.lstat(path)
            if getattr(st, "st_file_attributes", 0) & 0x0400:  # FILE_ATTRIBUTE_REPARSE_POINT
                tag = getattr(st, "st_reparse_tag", 0)
                symlink_tag = getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C)
                mount_tag = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
                if tag in (0, symlink_tag, mount_tag):
                    return True
    except OSError:
        return True
    return False


def _is_safe_vault_entry(path: Path, root: Path) -> bool:
    """Return True iff path resolves strictly inside vault root (rejecting escaping symlinks/junctions)."""
    try:
        resolved = path.resolve(strict=False)
        if resolved != root and not resolved.is_relative_to(root):
            return False
        if _is_symlink_or_reparse(path):
            real = path.resolve(strict=True)
            if real != root and not real.is_relative_to(root):
                return False
        return True
    except OSError:
        return False


def _walk(exts: tuple[str, ...]) -> list[tuple[str, Path]]:
    """遍历 vault 中指定扩展名的文件（跳过隐藏文件/目录与越界符号链接/重解析点），返回 [(相对路径, 绝对路径)]。"""
    root = vault_root()
    out: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        cur_dir = Path(dirpath)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d.startswith("."):
                continue
            dp = cur_dir / d
            if _is_symlink_or_reparse(dp) or not _is_safe_vault_entry(dp, root):
                log.warning("Skipping symlink/reparse directory in vault: %s", dp)
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs
        rel_dir = cur_dir.relative_to(root).as_posix()
        for fn in sorted(filenames):
            if fn.startswith(".") or not fn.lower().endswith(exts):
                continue
            fp = cur_dir / fn
            if not _is_safe_vault_entry(fp, root):
                log.warning("Skipping out-of-vault symlink/reparse file: %s", fp)
                continue
            rel = fn if rel_dir in ("", ".") else f"{rel_dir}/{fn}"
            out.append((rel, fp))
    return out


def _stem(rel: str) -> str:
    name = posixpath.basename(rel)
    return name[:-3] if name.lower().endswith(NOTE_EXT) else name


# ================================================================ 链接解析
def _shortest(paths: list[str]) -> str | None:
    if not paths:
        return None
    return min(paths, key=lambda p: (p.count("/"), len(p), p))


class _Resolver:
    """基于索引快照的链接解析器（批量解析时只构建一次）。"""

    def __init__(self, rows: list[dict]):
        self.paths: set[str] = set()
        self.by_lower: dict[str, list[str]] = {}
        self.by_stem: dict[str, list[str]] = {}
        self.by_alias: dict[str, list[str]] = {}
        for r in rows:
            p = r["path"]
            self.paths.add(p)
            self.by_lower.setdefault(p.lower(), []).append(p)
            self.by_stem.setdefault(_stem(p).lower(), []).append(p)
            for a in config.loads(r.get("aliases"), []) or []:
                self.by_alias.setdefault(str(a).strip().lower(), []).append(p)

    _cache: dict[bool, tuple[Any, "_Resolver"]] = {}

    @classmethod
    def load(cls, *, include_private: bool = False) -> "_Resolver":
        c = db.conn()
        priv_on = False if include_private else config.is_private_vault_enabled()
        priv_dirs = () if (include_private or not priv_on) else tuple(private_folders())
        token = (os.environ.get("KW_DATA"), id(c), c.total_changes, priv_on, priv_dirs, int(time.monotonic() * 2))
        cached = cls._cache.get(include_private)
        if cached is not None and cached[0] == token:
            return cached[1]
        rows = [
            r for r in db.q("SELECT path, aliases FROM notes")
            if not is_isolated_path(r.get("path"), include_private=include_private)
        ]
        inst = cls(rows)
        cls._cache[include_private] = (token, inst)
        return inst

    def resolve(self, target: str | None, from_path: str = "") -> tuple[str | None, str]:
        """返回 ``(路径或 None, 命中方式)``；命中方式 ∈ self / path / name / alias / none。"""
        from_path = (from_path or "").replace("\\", "/")
        t = (target or "").strip()
        # 去掉锚点与别名（允许直接传入 "目标#标题|别名"）
        t = re.split(r"[#^|]", t, maxsplit=1)[0].strip().replace("\\", "/")
        if not t:
            return (from_path, "self") if from_path in self.paths else (None, "none")
        if t.startswith("./") or t.startswith("../"):
            joined = posixpath.normpath(posixpath.join(posixpath.dirname(from_path), t))
            if joined.startswith(".."):
                return None, "none"
            t = joined
        t = t.lstrip("/")
        key = t.lower()
        key_md = key if key.endswith(NOTE_EXT) else key + NOTE_EXT
        # 1) 完整路径
        hit = _shortest(self.by_lower.get(key_md, []))
        if hit:
            return hit, "path"
        # 1b) 相对当前笔记所在目录
        base = posixpath.dirname(from_path)
        if base:
            hit = _shortest(self.by_lower.get(f"{base.lower()}/{key_md}", []))
            if hit:
                return hit, "path"
        if "/" in key:
            # 1c) 路径后缀匹配（如 [[数学/傅里叶]] 命中 课程/数学/傅里叶.md）
            hit = _shortest([p for lp, ps in self.by_lower.items() if lp.endswith("/" + key_md) for p in ps])
            if hit:
                return hit, "path"
        else:
            # 2) 文件名（不含扩展名，大小写不敏感），同名取最短路径
            stem_key = key[:-3] if key.endswith(NOTE_EXT) else key
            hit = _shortest(self.by_stem.get(stem_key, []))
            if hit:
                return hit, "name"
        # 3) 别名
        hit = _shortest(self.by_alias.get((target or "").split("|")[0].split("#")[0].strip().lower(), []))
        if hit:
            return hit, "alias"
        return None, "none"


def resolve_link(target: str, from_path: str = "") -> str | None:
    """按 Obsidian 规则解析链接目标：完整路径 > 文件名（大小写不敏感）> aliases；同名取路径最短者。"""
    return _Resolver.load().resolve(target, from_path)[0]


def _relink(srcs: list[str] | None = None) -> None:
    """重新计算 note_links.dst_path（全部或指定来源笔记）。"""
    r = _Resolver.load()
    if srcs is None:
        rows = db.q("SELECT rowid AS rid, src, target, dst_path FROM note_links")
    else:
        rows = []
        for s in srcs:
            rows += db.q("SELECT rowid AS rid, src, target, dst_path FROM note_links WHERE src=?", (s,))
    upd = []
    for row in rows:
        dst = r.resolve(row["target"], row["src"])[0]
        if dst != row["dst_path"]:
            upd.append((dst, row["rid"]))
    if upd:
        db.executemany("UPDATE note_links SET dst_path=? WHERE rowid=?", upd)


# ================================================================ 索引
def _to_float(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fm_str(v: Any) -> str | None:
    if v is None or isinstance(v, (dict, list)):
        return None
    s = str(v).strip()
    return s or None


def _index_file(rel: str, *, origin: str | None = None, data: bytes | None = None) -> dict:
    """（重新）索引单个文件。返回 ``{new, aliases_changed}``。"""
    full = _abs(rel)
    st = full.stat()
    if data is None:
        data = full.read_bytes()
    text = _decode(data)
    parsed = P.parse_markdown(text, rel)
    fm = parsed["frontmatter"]
    old = db.q1("SELECT origin, aliases FROM notes WHERE path=?", (rel,))
    aliases_json = config.dumps(parsed["aliases"])
    origin_v = _fm_str(fm.get("origin")) or origin or (old["origin"] if old else None) or "user"
    row = {
        "path": rel, "title": parsed["title"], "mtime": st.st_mtime, "size": st.st_size,
        "hash": hashlib.sha1(data).hexdigest(), "frontmatter": config.dumps(fm),
        "tags": config.dumps(parsed["tags"]), "headings": config.dumps(parsed["headings"]),
        "aliases": aliases_json, "blocks": config.dumps(parsed["blocks"]),
        "status": _fm_str(fm.get("status")), "mastery": _to_float(fm.get("mastery")),
        "origin": origin_v, "updated": db.now(),
    }
    isolated_index = is_conflict_path(rel) or _is_internal_path(rel) or is_private_path(rel)
    links = [(rel, lk["target"], None, lk["kind"], lk["anchor"], lk["alias"], lk["line"]) for lk in parsed["links"]]
    with db.tx():
        db.insert("notes", row, replace=True)
        db.exec("DELETE FROM note_links WHERE src=?", (rel,))
        db.exec("DELETE FROM notes_fts WHERE path=?", (rel,))
        if isolated_index:
            db.exec("DELETE FROM note_embeddings WHERE path=?", (rel,))
        else:
            if links:
                db.executemany("INSERT INTO note_links (src, target, dst_path, kind, anchor, alias, line) "
                               "VALUES (?,?,?,?,?,?,?)", links)
            db.exec("INSERT INTO notes_fts (path, title, body) VALUES (?,?,?)", (rel, parsed["title"], parsed["body"]))
    return {"new": old is None, "aliases_changed": old is None or old["aliases"] != aliases_json}


def _sync_note_path_refs_in_tx(path_map: dict[str, str]) -> None:
    """在事务内同步 review_cards.ref_id 与 settings.embed_backfill_queue 中的笔记路径引用，杜绝改名/移回根目录后残留旧路径。"""
    if not path_map:
        return
    clean_map = {str(k): str(v) for k, v in path_map.items() if k and v and k != v}
    if not clean_map:
        return
    for old_p, new_p in clean_map.items():
        db.exec("UPDATE review_cards SET ref_id=? WHERE ref_id=?", (new_p, old_p))
    raw_q = db.get_setting("embed_backfill_queue")
    if isinstance(raw_q, dict):
        notes_q = raw_q.get("notes")
        if isinstance(notes_q, list) and notes_q:
            changed = False
            next_notes: list[str] = []
            for item in notes_q:
                ps = str(item or "").strip()
                if not ps:
                    continue
                mapped = clean_map.get(ps)
                if mapped:
                    changed = True
                    next_notes.append(mapped)
                else:
                    next_notes.append(ps)
            if changed:
                db.set_setting(
                    "embed_backfill_queue",
                    {**raw_q, "notes": list(dict.fromkeys(next_notes))},
                )
    elif isinstance(raw_q, list) and raw_q:
        changed = False
        next_list: list[str] = []
        for item in raw_q:
            ps = str(item or "").strip()
            if not ps:
                continue
            mapped = clean_map.get(ps)
            if mapped:
                changed = True
                next_list.append(mapped)
            else:
                next_list.append(ps)
        if changed:
            db.set_setting("embed_backfill_queue", list(dict.fromkeys(next_list)))


def _remove_notes_from_backfill_queue(removed_paths: list[str]) -> None:
    """笔记删除或移入回收站时，从 settings.embed_backfill_queue 清理失效旧路径。"""
    dead = {str(p or "").strip() for p in removed_paths if str(p or "").strip()}
    if not dead:
        return
    raw_q = db.get_setting("embed_backfill_queue")
    if isinstance(raw_q, dict):
        notes_q = raw_q.get("notes")
        if isinstance(notes_q, list) and notes_q:
            filtered = [str(x).strip() for x in notes_q if str(x or "").strip() and str(x).strip() not in dead]
            if len(filtered) != len(notes_q):
                db.set_setting("embed_backfill_queue", {**raw_q, "notes": list(dict.fromkeys(filtered))})
    elif isinstance(raw_q, list) and raw_q:
        filtered = [str(x).strip() for x in raw_q if str(x or "").strip() and str(x).strip() not in dead]
        if len(filtered) != len(raw_q):
            db.set_setting("embed_backfill_queue", list(dict.fromkeys(filtered)))


def _remove_index(rel: str) -> None:
    with db.tx():
        db.exec("DELETE FROM notes WHERE path=?", (rel,))
        db.exec("DELETE FROM note_links WHERE src=?", (rel,))
        db.exec("DELETE FROM notes_fts WHERE path=?", (rel,))
        db.exec("DELETE FROM note_embeddings WHERE path=?", (rel,))
        _remove_notes_from_backfill_queue([rel])


def _purge_search_index(rel: str) -> None:
    with db.tx():
        db.exec("DELETE FROM note_links WHERE src=?", (rel,))
        db.exec("DELETE FROM notes_fts WHERE path=?", (rel,))
        db.exec("DELETE FROM note_embeddings WHERE path=?", (rel,))


def scan(full: bool = False) -> dict:
    """扫描笔记库并增量更新索引。

    增量模式下先比较 mtime/size，变化时再比较内容 hash；``full=True`` 时全部重建。
    已不存在的文件会从索引中删除；私密目录（开启保护时）、_memories/_inbox 与 .conflict- 副本不进入 FTS/向量索引。
    返回 ``{added, updated, removed}``。
    """
    existing = {r["path"]: r for r in db.q("SELECT path, mtime, size, hash FROM notes")}
    fts_paths = {r["path"] for r in db.q("SELECT path FROM notes_fts")}
    emb_paths = {r["path"] for r in db.q("SELECT path FROM note_embeddings")}
    seen: set[str] = set()
    added = updated = 0
    root = vault_root()
    walked = _walk((NOTE_EXT,))
    with db.tx():
        for rel, fullp in walked:
            if not _is_safe_vault_entry(fullp, root):
                continue
            seen.add(rel)
            isolated_index = is_conflict_path(rel) or _is_internal_path(rel) or is_private_path(rel)
            try:
                st = fullp.stat()
                row = existing.get(rel)
                if row and not full and row["mtime"] == st.st_mtime and row["size"] == st.st_size:
                    if isolated_index:
                        if rel in fts_paths or rel in emb_paths:
                            _purge_search_index(rel)
                        continue
                    if rel in fts_paths:
                        continue
                data = fullp.read_bytes()
                if row and not full and hashlib.sha1(data).hexdigest() == row["hash"]:
                    db.exec("UPDATE notes SET mtime=?, size=? WHERE path=?", (st.st_mtime, st.st_size, rel))
                    if isolated_index:
                        if rel in fts_paths or rel in emb_paths:
                            _purge_search_index(rel)
                        continue
                    if rel in fts_paths:
                        continue
                _index_file(rel, data=data)
            except (OSError, UnicodeError, sqlite3.Error) as e:
                log.warning("索引笔记失败 %s: %s", rel, e)
                continue
            if row:
                updated += 1
            else:
                added += 1
        removed = [p for p in existing if p not in seen]
        for p in removed:
            _remove_index(p)
        if added or updated or removed:
            _relink()
    return {"added": added, "updated": updated, "removed": len(removed)}


sync_index = scan


def on_startup() -> dict:
    """应用启动时调用：先迁移历史 Vault 记忆目录并清理伪向量，再执行笔记库索引。永不抛异常。"""
    try:
        mig_res = None
        try:
            from ..memory import strategies as _mem_strat
            mig_res = _mem_strat.migrate_legacy_vault_memories()
        except Exception:  # noqa: BLE001
            log.warning("Legacy vault memory migration failed during startup", exc_info=True)
        row = db.q1("SELECT COUNT(*) AS n FROM notes")
        res = scan(full=not row or row["n"] == 0)
        if mig_res is not None:
            res["memory_migration"] = mig_res
        try:
            from ..rag import kb as _kb_mod
            res["mock_embed_cleanup"] = _kb_mod.cleanup_mock_embeddings()
        except Exception:  # noqa: BLE001
            log.warning("Mock embedding cleanup failed during startup", exc_info=True)
        return res
    except Exception as e:  # noqa: BLE001 - 启动不能因笔记库问题失败
        log.exception("笔记库索引失败: %s", e)
        return {"added": 0, "updated": 0, "removed": 0, "error": str(e)}


# ================================================================ 读写
def read_note(path: str) -> dict | None:
    """读取笔记（直接读文件）。不存在返回 None；路径非法抛 ValueError。

    返回 ``{path, title, content, frontmatter, body, tags, aliases, headings, links, blocks, mtime,
    status, mastery, origin}``；links 中每项附带解析后的 ``dst_path``。
    """
    rel = _canonical(_norm_rel(path, NOTE_EXT))
    full = _abs(rel)
    if not full.is_file():
        return None
    data = full.read_bytes()
    text, encoding_name = decode_markdown_bytes(data)
    st = full.stat()
    parsed = P.parse_markdown(text, rel)
    fm = parsed["frontmatter"]
    resolver = _Resolver.load()
    links = [{**lk, "dst_path": resolver.resolve(lk["target"], rel)[0]} for lk in parsed["links"]]
    row = db.q1("SELECT origin FROM notes WHERE path=?", (rel,))
    _internal_fm = {"session_id", "session_title", "origin", "source", "last_reviewed", "next_review"}
    visible_fm = {k: v for k, v in (fm or {}).items() if k not in _internal_fm}
    return {
        "path": rel, "title": parsed["title"], "content": text, "frontmatter": fm,
        "visible_frontmatter": visible_fm, "body": parsed["body"],
        "tags": parsed["tags"], "aliases": parsed["aliases"], "headings": parsed["headings"], "links": links,
        "blocks": parsed["blocks"], "mtime": st.st_mtime,
        "sha256": hashlib.sha256(data).hexdigest(), "encoding": encoding_name,
        "status": _fm_str(fm.get("status")), "mastery": _to_float(fm.get("mastery")),
        "origin": _fm_str(fm.get("origin")) or (row["origin"] if row else None) or "user",
    }


def write_note(path: str, content: str | None = None, *, frontmatter: dict | None = None,
               body: str | None = None, origin: str = "user", relink: bool = True) -> dict:
    """写入笔记并立即重建该文件索引，返回 read_note 结果；自动创建目录。

    - 提供 ``content``：整篇覆盖写入；
    - 否则用 ``frontmatter`` / ``body`` 组合（未提供的部分沿用现有文件内容）。
    - 索引中的 origin：frontmatter.origin 优先，其次参数 ``origin``。
    - 批量导入时可传 ``relink=False``，全部写完后再统一执行一次 ``_relink(None)`` 以消除 O(N²) 放大。
    """
    rel = _canonical(_norm_rel(path, NOTE_EXT))
    full = _abs(rel)
    if content is None:
        if frontmatter is None and body is None:
            raise DomainValueError("ERR_VAULT_CONTENT_REQUIRED")
        if frontmatter is not None and not isinstance(frontmatter, dict):
            raise DomainValueError("ERR_VAULT_FRONTMATTER_NOT_DICT")
        existing = P.parse_markdown(_read_text(full), rel) if full.is_file() else None
        fm = frontmatter if frontmatter is not None else (existing["frontmatter"] if existing else {})
        bd = body if body is not None else (existing["body"] if existing else "")
        content = P.render_note(fm, bd)
    if not isinstance(content, str):
        raise DomainValueError("ERR_VAULT_CONTENT_NOT_STRING")
    if full.exists() and not full.is_file():
        raise DomainValueError("ERR_VAULT_TARGET_IS_DIR", params={"path": rel})
    raw_bytes = content.encode("utf-8")
    _notify_self_write(rel, raw_bytes)
    _atomic_write(full, raw_bytes)
    _notify_self_write(rel, raw_bytes)
    info = _index_file(rel, origin=origin or "user", data=raw_bytes)
    if relink:
        _relink(None if (info["new"] or info["aliases_changed"]) else [rel])
    note = read_note(rel)
    assert note is not None
    return note


def sanitize_filename(title: str) -> str:
    """把标题转成安全文件名（不含扩展名）：去除 Windows/Obsidian 非法字符、保留名、首尾点与空格。"""
    s = _ILLEGAL_NAME.sub(" ", title or "")
    s = re.sub(r"\s+", " ", s).strip().strip(".").strip()
    s = s[:120].rstrip(" .")
    if not s:
        s = "未命名"
    if s.split(".")[0].upper() in _WIN_RESERVED:
        s += "_"
    return s


def _exists_ci(rel: str) -> bool:
    if _abs(rel).exists():
        return True
    return db.q1("SELECT 1 AS x FROM notes WHERE lower(path)=lower(?)", (rel,)) is not None


def _normalize_note_fm_subject(fm: dict, *, title_hint: str = "", note_path: str = "") -> dict:
    """将笔记 frontmatter.subject 中的别名或杂牌容器（如外语学习/考研冲刺）收拢为标准规范学科名。"""
    if not isinstance(fm, dict):
        return fm
    raw_s = fm.get("subject")
    if not isinstance(raw_s, str) or not raw_s.strip():
        return fm
    try:
        from ..graph import subjects as _subj
        norm = _subj.normalize_subject(raw_s, title_hint, note_path=note_path)
        if norm and norm != raw_s.strip():
            fm = dict(fm)
            fm["subject"] = norm
    except Exception:  # noqa: BLE001
        log.debug("Failed normalizing note frontmatter subject %r", raw_s, exc_info=True)
    return fm


def create_note(title: str, body: str = "", folder: str = "", frontmatter: dict | None = None,
                origin: str = "user") -> dict:
    """新建笔记：文件名由标题去非法字符得到，重名自动加序号（``名称 1.md``）。

    文件名与标题不一致时把原标题写入 frontmatter.title；origin 非 user 时写入 frontmatter.origin。
    """
    if frontmatter is not None and not isinstance(frontmatter, dict):
        raise DomainValueError("ERR_VAULT_FRONTMATTER_NOT_DICT")
    title = (title or "").strip() if isinstance(title, str) else ""
    name = sanitize_filename(title)
    folder_rel = _norm_rel(folder or "", allow_empty=True)
    fm = dict(frontmatter or {})
    if title and name != title and "title" not in fm:
        fm["title"] = title
    if origin and origin != "user":
        fm.setdefault("origin", origin)
    base = f"{folder_rel}/{name}" if folder_rel else name
    rel = base + NOTE_EXT
    n = 1
    while _exists_ci(rel):
        rel = f"{base} {n}{NOTE_EXT}"
        n += 1
    fm = _normalize_note_fm_subject(fm, title_hint=title or name, note_path=rel)
    return write_note(rel, P.render_note(fm, body or ""), origin=origin or "user")


def update_frontmatter(path: str, changes: dict) -> dict:
    """合并修改 frontmatter（值为 None 表示删除该键），正文保持不变。"""
    if not isinstance(changes, dict):
        raise DomainValueError("ERR_VAULT_CHANGES_NOT_DICT")
    note = read_note(path)
    if note is None:
        raise NoteNotFoundError("ERR_VAULT_NOTE_NOT_FOUND", params={"path": path})
    fm = dict(note["frontmatter"])
    for k, v in changes.items():
        if v is None:
            fm.pop(k, None)
        else:
            fm[str(k)] = v
    if "subject" in changes and fm.get("subject"):
        fm = _normalize_note_fm_subject(fm, title_hint=str(note.get("title") or ""), note_path=note["path"])
    return write_note(note["path"], frontmatter=fm, body=note["body"], origin=note["origin"])


def archive_note(path: str, archived: bool = True) -> dict:
    """归档或取消归档笔记：写入/移除 frontmatter.archived，保留原路径与全部双链。"""
    changes: dict = {"archived": True if archived else None}
    if archived:
        changes["pinned"] = None
    return update_frontmatter(path, changes)


def pin_note(path: str, pinned: bool = True) -> dict:
    """置顶或取消置顶笔记（写入/移除 frontmatter.pinned，对齐对话侧栏置顶体验）。"""
    return update_frontmatter(path, {"pinned": True if pinned else None})


def append_to_note(path: str, text: str) -> dict:
    """在笔记末尾追加文本（与原内容空一行）；笔记不存在时新建。"""
    if not isinstance(text, str):
        raise DomainValueError("ERR_VAULT_TEXT_NOT_STRING")
    note = read_note(path)
    if note is None:
        return write_note(path, text if text.endswith("\n") else text + "\n")
    content = note["content"]
    piece = text.strip("\n")
    new = piece + "\n" if not content.strip() else content.rstrip("\r\n") + "\n\n" + piece + "\n"
    return write_note(note["path"], new, origin=note["origin"])


def delete_note(path: str) -> None:
    """永久删除笔记文件并清除索引与双链（与对话永久删除一致；若需保留请使用归档）。不存在时静默。"""
    rel = _canonical(_norm_rel(path, NOTE_EXT))
    full = _abs(rel)
    if full.is_file():
        _notify_self_delete(rel)
        try:
            full.unlink()
        except OSError:
            log.warning("Failed to unlink vault note file during delete: %s", rel, exc_info=True)
        _notify_self_delete(rel)
    _remove_index(rel)
    _relink()
    try:
        from ..graph.auto_link import reconcile_note_removal
        reconcile_note_removal(rel)
    except Exception:  # noqa: BLE001
        log.warning("Failed to reconcile graph concepts after deleting note %s", rel, exc_info=True)


def _new_link_target(orig_target: str, new_rel: str, after: _Resolver, from_path: str) -> str:
    keep_md = orig_target.lower().endswith(NOTE_EXT)
    full_noext = new_rel[:-len(NOTE_EXT)]
    stem = posixpath.basename(full_noext)
    if "/" not in orig_target.strip("/") and after.resolve(stem, from_path)[0] == new_rel:
        s = stem
    else:
        s = full_noext
    return s + (NOTE_EXT if keep_md else "")


def rename_note(old: str, new: str) -> dict:
    """重命名/移动笔记，并更新全库中指向它的 ``[[...]]`` / ``![[...]]`` 链接（保留锚点与别名）。

    通过别名命中的链接不改写（别名仍然有效）；代码块中的链接不改写。
    """
    old_rel = _canonical(_norm_rel(old, NOTE_EXT))
    new_rel = _norm_rel(new, NOTE_EXT)
    src_full = _abs(old_rel)
    if not src_full.is_file():
        raise NoteNotFoundError("ERR_VAULT_NOTE_NOT_FOUND", params={"path": old})
    if new_rel == old_rel:
        note = read_note(old_rel)
        assert note is not None
        return note
    dst_full = _abs(new_rel)
    case_only = new_rel.lower() == old_rel.lower()
    if dst_full.exists() and not case_only:
        raise DomainValueError("ERR_VAULT_TARGET_EXISTS", status_code=409, params={"path": new_rel})

    scan()  # 确保索引最新
    before = _Resolver.load()
    srcs = sorted({r["src"] for r in db.q("SELECT DISTINCT src FROM note_links WHERE dst_path=?", (old_rel,))})
    plans: dict[str, tuple[str, list[dict]]] = {}
    for src in srcs:
        try:
            text = _read_text(_abs(src))
        except OSError as exc:
            log.warning("rename_note failed to read referencing note %s for wikilink rewrite: %s", src, exc)
            continue
        spans = [s for s in P.iter_link_spans(text)
                 if before.resolve(s["target"], src) in ((old_rel, "path"), (old_rel, "name"))]
        if spans:
            plans[src] = (text, spans)

    old_origin = (db.q1("SELECT origin FROM notes WHERE path=?", (old_rel,)) or {}).get("origin")
    dst_full.parent.mkdir(parents=True, exist_ok=True)
    try:
        moved_bytes = src_full.read_bytes()
    except OSError:
        moved_bytes = b""
    _notify_self_delete(old_rel)
    _notify_self_write(new_rel, moved_bytes)
    os.replace(src_full, dst_full)
    _notify_self_write(new_rel, moved_bytes)
    with db.tx():
        db.exec("DELETE FROM note_embeddings WHERE path=?", (new_rel,))
        db.exec("UPDATE note_embeddings SET path=? WHERE path=?", (new_rel, old_rel))
        db.exec("DELETE FROM notes WHERE path=?", (old_rel,))
        db.exec("DELETE FROM note_links WHERE src=?", (old_rel,))
        db.exec("DELETE FROM notes_fts WHERE path=?", (old_rel,))
        _sync_note_path_refs_in_tx({old_rel: new_rel})
    _index_file(new_rel, origin=old_origin)

    after = _Resolver.load()
    for src, (text, spans) in plans.items():
        cur = new_rel if src == old_rel else src
        new_text = text
        for s in sorted(spans, key=lambda x: -x["target_start"]):
            repl = _new_link_target(s["target"], new_rel, after, cur)
            new_text = new_text[:s["target_start"]] + repl + new_text[s["target_end"]:]
        if new_text != text:
            rewritten = new_text.encode("utf-8")
            _notify_self_write(cur, rewritten)
            _atomic_write(_abs(cur), rewritten)
            _notify_self_write(cur, rewritten)
            _index_file(cur, data=rewritten)
    _relink()
    try:  # 同步知识网中引用该笔记的概念与 concept_notes 多对多绑定
        from ..graph.auto_link import reconcile_note_rename
        reconcile_note_rename(old_rel, new_rel)
    except Exception:  # noqa: BLE001
        log.warning("Failed to sync concept note_path after rename %s -> %s", old_rel, new_rel, exc_info=True)
    note = read_note(new_rel)
    assert note is not None
    return note


# ================================================================ 列表 / 树
_LIST_NOTES_CACHE: dict[tuple[str, bool, bool, bool], tuple[tuple[Any, ...], str]] = {}


def _vault_db_cache_token() -> tuple[Any, ...] | None:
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


def list_notes(
    folder: str | None = None,
    *,
    include_private: bool = False,
    include_internal: bool = False,
    include_conflicts: bool = False,
) -> list[dict]:
    """列出笔记（递归）。返回 ``[{path, title, tags, status, mastery, mtime, archived}]``，按路径排序。

    默认遵循 ``private_vault_enabled`` 过滤私密目录，并排除 ``_memories/``、``_inbox/`` 与 ``.conflict-`` 副本。
    显式传入 ``folder="_memories"`` 或 ``folder="_inbox"`` 时保留对应内部目录以兼容 V2 记忆。
    """
    folder_rel = _norm_rel(folder or "", allow_empty=True)
    cache_key = (folder_rel, bool(include_private), bool(include_internal), bool(include_conflicts))
    token = _vault_db_cache_token()
    if token is not None:
        hit = _LIST_NOTES_CACHE.get(cache_key)
        if hit is not None and hit[0] == token:
            return json.loads(hit[1])
    eff_internal = include_internal
    if folder_rel:
        fl = folder_rel.lower()
        if fl in (INBOX, MEMORIES) or fl.startswith((INBOX + "/", MEMORIES + "/")):
            eff_internal = True
        prefix = fl + "/"
        rows = [r for r in db.q("SELECT path, title, tags, status, mastery, mtime, frontmatter FROM notes ORDER BY path")
                if r["path"].lower().startswith(prefix)]
    else:
        rows = db.q("SELECT path, title, tags, status, mastery, mtime, frontmatter FROM notes ORDER BY path")
    filtered: list[dict] = []
    for r in rows:
        p = r.get("path")
        if not include_conflicts and is_conflict_path(p):
            continue
        if not eff_internal and _is_internal_path(p):
            continue
        if not include_private and is_private_path(p):
            continue
        r["tags"] = config.loads(r["tags"], [])
        fm = config.loads(r.pop("frontmatter", None), {}) or {}
        r["archived"] = bool(fm.get("archived"))
        r["pinned"] = bool(fm.get("pinned")) and not r["archived"]
        filtered.append(r)
    if token is not None:
        if len(_LIST_NOTES_CACHE) >= 16:
            _LIST_NOTES_CACHE.clear()
        _LIST_NOTES_CACHE[cache_key] = (token, config.dumps(filtered))
    return filtered


def tree() -> list:
    """文件树：``[{name, path, type: "folder", children: [...]} | {name, path, type: "file", ext, title?}]``。

    仅包含非隐藏目录、``.md`` 与 ``.canvas`` 文件；文件夹在前，按名称排序（大小写不敏感）。
    """
    root = vault_root()
    titles = {r["path"]: r["title"] for r in db.q("SELECT path, title FROM notes")}

    def build(d: Path, prefix: str) -> list[dict]:
        try:
            entries = list(os.scandir(d))
        except OSError:
            return []
        folders: list[dict] = []
        files: list[dict] = []
        for e in entries:
            if e.name.startswith("."):
                continue
            rel = f"{prefix}/{e.name}" if prefix else e.name
            ep = Path(e.path)
            try:
                if e.is_dir(follow_symlinks=False):
                    if _is_symlink_or_reparse(ep) or not _is_safe_vault_entry(ep, root):
                        continue
                    if _is_internal_path(rel) or is_private_path(rel):
                        continue
                    folders.append({"name": e.name, "path": rel, "type": "folder", "children": build(ep, rel)})
                elif e.is_file(follow_symlinks=True) and e.name.lower().endswith((NOTE_EXT, CANVAS_EXT)):
                    if not _is_safe_vault_entry(ep, root):
                        continue
                    if is_isolated_path(rel):
                        continue
                    ext = NOTE_EXT if e.name.lower().endswith(NOTE_EXT) else CANVAS_EXT
                    node = {"name": e.name, "path": rel, "type": "file", "ext": ext}
                    if ext == NOTE_EXT:
                        node["title"] = titles.get(rel) or _stem(rel)
                    files.append(node)
            except OSError:
                continue
        folders.sort(key=lambda x: x["name"].lower())
        files.sort(key=lambda x: x["name"].lower())
        return folders + files

    return build(root, "")


def list_folders() -> list[str]:
    """列出笔记库中所有非隐藏、非隔离的文件夹相对路径（包含空文件夹）。"""
    root = vault_root()
    out: list[str] = []
    for dirpath, dirnames, _ in os.walk(root, followlinks=False):
        cur_dir = Path(dirpath)
        rel_cur = cur_dir.relative_to(root).as_posix()
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d.startswith("."):
                continue
            cand_rel = d if rel_cur in ("", ".") else f"{rel_cur}/{d}"
            if _is_internal_path(cand_rel) or is_private_path(cand_rel):
                continue
            dp = cur_dir / d
            if _is_symlink_or_reparse(dp) or not _is_safe_vault_entry(dp, root):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs
        if rel_cur not in ("", ".") and not _is_internal_path(rel_cur) and not is_private_path(rel_cur):
            out.append(rel_cur)
    return sorted(set(out), key=lambda s: s.lower())


def create_folder(folder: str) -> dict:
    """在笔记库内创建文件夹（支持多级目录，如 嵌入式/STM32）。"""
    rel = _norm_rel(folder)
    if rel.lower().endswith((NOTE_EXT, CANVAS_EXT)):
        rel = rel.rsplit(".", 1)[0]
    full = _abs(rel)
    if full.exists() and not full.is_dir():
        raise DomainValueError("ERR_VAULT_FILE_EXISTS", status_code=409, params={"path": rel})
    full.mkdir(parents=True, exist_ok=True)
    return {"folder": rel, "folders": list_folders()}


def _is_protected_private_folder(rel: str) -> bool:
    """判断文件夹是否属于受保护的私密目录（含精确命中、子目录、内含或作为配置私密目录祖先）。"""
    if is_private_path(rel):
        return True
    clean = str(rel or "").strip().replace("\\", "/").strip("/").lower()
    if not clean:
        return False
    parts = [p for p in clean.split("/") if p]
    for pf in private_folders():
        pnorm = pf.replace("\\", "/").strip("/").lower()
        if not pnorm:
            continue
        if clean == pnorm or clean.startswith(pnorm + "/") or pnorm.startswith(clean + "/") or pnorm in parts:
            return True
    return False


def _validate_mutable_folder(folder: str, *, must_exist: bool = True) -> tuple[str, Path]:
    """校验可写文件夹路径并拦截根目录、隐藏目录、内部工作目录、私密目录与符号链接/越界逃逸。"""
    if folder is None or not isinstance(folder, str):
        raise DomainValueError("ERR_VAULT_PATH_NOT_STRING")
    raw = folder.strip()
    if raw in ("", "/", ".", "根目录"):
        raise DomainValueError("ERR_VAULT_PATH_EMPTY")
    rel = _norm_rel(raw)
    if _is_internal_path(rel):
        raise DomainValueError("ERR_FORBIDDEN", status_code=403, params={"target": rel})
    if _is_protected_private_folder(rel):
        raise DomainValueError("ERR_PRIVATE_VAULT_ISOLATED", status_code=403, params={"path": rel})

    root = vault_root()
    cur = root
    segs = rel.split("/")
    for idx, seg in enumerate(segs):
        cur = cur / seg
        if cur.exists() or cur.is_symlink():
            if _is_symlink_or_reparse(cur) or not _is_safe_vault_entry(cur, root):
                raise DomainValueError("ERR_VAULT_PATH_ESCAPE", params={"path": rel})
            if not must_exist and idx < len(segs) - 1 and not cur.is_dir():
                raise DomainValueError("ERR_VAULT_TARGET_EXISTS", status_code=409, params={"path": rel})

    full = root / rel
    if must_exist:
        if not full.exists():
            raise NoteNotFoundError("ERR_VAULT_FOLDER_NOT_FOUND", params={"path": rel})
        if not full.is_dir():
            raise DomainValueError("ERR_VAULT_NOT_A_FOLDER", params={"path": rel})
        if _CASE_INSENSITIVE_FS:
            try:
                resolved_full = full.resolve(strict=True)
                if resolved_full != root and resolved_full.is_relative_to(root):
                    rel = resolved_full.relative_to(root).as_posix()
                    full = root / rel
            except OSError:
                log.debug("Failed to resolve canonical folder casing for %s", rel, exc_info=True)
    return rel, full


def _rewrite_canvases_for_folder(
    path_map: dict[str, str],
    *,
    old_prefix: str | None = None,
    new_prefix: str | None = None,
) -> None:
    """同步更新全库 .canvas 中指向已移动/重命名笔记或附件的 file 节点路径。"""
    if not path_map and not (old_prefix and new_prefix):
        return
    lower_map = {k.lower(): v for k, v in path_map.items()}
    old_pref_low = (old_prefix.lower() + "/") if old_prefix else ""
    for c_rel in list_canvases():
        try:
            data = read_canvas(c_rel)
        except (NoteNotFoundError, DomainValueError, OSError) as exc:
            log.warning("Skipping canvas %s during folder path rewrite: %s", c_rel, exc)
            continue
        changed = False
        for node in data.get("nodes") or []:
            if not isinstance(node, dict) or node.get("type") != "file":
                continue
            raw_f = node.get("file")
            if not isinstance(raw_f, str) or not raw_f.strip():
                continue
            f_norm = raw_f.replace("\\", "/").lstrip("/")
            new_f = path_map.get(f_norm)
            if new_f is None and _CASE_INSENSITIVE_FS:
                new_f = lower_map.get(f_norm.lower())
            if new_f is None and old_pref_low and new_prefix and f_norm.lower().startswith(old_pref_low):
                new_f = new_prefix + f_norm[len(old_prefix):]
            if new_f and new_f != raw_f:
                node["file"] = new_f
                changed = True
        if changed:
            try:
                write_canvas(c_rel, data)
            except (DomainValueError, OSError) as exc:
                log.warning("Failed to rewrite canvas %s after folder mutation: %s", c_rel, exc)


def _remove_empty_dir_tree(target_dir: Path, *, rel: str, note_count: int, item_count: int) -> None:
    """自底向上清理空目录树（若残留受保护隐藏文件或非空项则拒删并抛 409）。"""
    for dirpath, _, filenames in os.walk(target_dir, topdown=False, followlinks=False):
        cur_p = Path(dirpath)
        for fn in filenames:
            if fn.startswith(".kw-") and fn.endswith(".tmp"):
                try:
                    (cur_p / fn).unlink()
                except OSError:
                    log.debug("Failed to remove leftover temp file %s", cur_p / fn, exc_info=True)
        try:
            cur_p.rmdir()
        except OSError:
            raise DomainValueError(
                "ERR_VAULT_FOLDER_NOT_EMPTY",
                status_code=409,
                params={"path": rel, "note_count": note_count, "item_count": max(item_count, 1)},
            ) from None


def rename_folder(old_folder: str, new_folder: str) -> dict:
    """原子重命名/移动笔记文件夹，并全链路同步 6 张 SQLite 表、双链引用与 .canvas 节点。"""
    old_rel, src_dir = _validate_mutable_folder(old_folder, must_exist=True)
    new_rel, dst_dir = _validate_mutable_folder(new_folder, must_exist=False)
    if new_rel == old_rel:
        return {
            "old_folder": old_rel,
            "new_folder": new_rel,
            "moved_count": 0,
            "path_map": {},
            "folders": list_folders(),
        }
    if new_rel.lower().startswith(old_rel.lower() + "/"):
        raise DomainValueError("ERR_VAULT_FOLDER_CYCLE", status_code=400, params={"old": old_rel, "new": new_rel})

    case_only = new_rel.lower() == old_rel.lower()
    if (dst_dir.exists() or dst_dir.is_symlink()) and not case_only:
        raise DomainValueError("ERR_VAULT_TARGET_EXISTS", status_code=409, params={"path": new_rel})

    scan()
    root = vault_root()
    path_map: dict[str, str] = {}
    old_origins: dict[str, str | None] = {}
    moved_bytes_map: dict[str, bytes | None] = {}
    for dirpath, dirnames, filenames in os.walk(src_dir, followlinks=False):
        cur_dir = Path(dirpath)
        kept: list[str] = []
        for d in sorted(dirnames):
            if d.startswith("."):
                continue
            dp = cur_dir / d
            if _is_symlink_or_reparse(dp) or not _is_safe_vault_entry(dp, root):
                log.warning("Skipping symlink/reparse directory inside folder rename: %s", dp)
                continue
            kept.append(d)
        dirnames[:] = kept
        for fn in sorted(filenames):
            if fn.startswith(".") or not fn.lower().endswith(NOTE_EXT):
                continue
            fp = cur_dir / fn
            if not _is_safe_vault_entry(fp, root):
                continue
            old_p = fp.relative_to(root).as_posix()
            new_p = new_rel + old_p[len(old_rel):]
            path_map[old_p] = new_p
            row = db.q1("SELECT origin FROM notes WHERE path=?", (old_p,))
            old_origins[old_p] = row.get("origin") if row else None
            try:
                moved_bytes_map[old_p] = fp.read_bytes()
            except OSError:
                moved_bytes_map[old_p] = None

    plans: dict[str, tuple[str, list[tuple[dict, str]]]] = {}
    if path_map:
        before = _Resolver.load()
        old_keys = list(path_map.keys())
        ref_srcs: set[str] = set()
        chunk_sz = 200
        for idx in range(0, len(old_keys), chunk_sz):
            batch = old_keys[idx : idx + chunk_sz]
            ph = ",".join("?" for _ in batch)
            for r in db.q(f"SELECT DISTINCT src FROM note_links WHERE dst_path IN ({ph})", batch):
                if r.get("src"):
                    ref_srcs.add(str(r["src"]))
        for src in sorted(ref_srcs):
            try:
                text = _read_text(_abs(src))
            except OSError as exc:
                log.warning("rename_folder failed to read referencing note %s: %s", src, exc)
                continue
            span_items: list[tuple[dict, str]] = []
            for s in P.iter_link_spans(text):
                resolved, hit_kind = before.resolve(s["target"], src)
                if resolved in path_map and hit_kind in ("path", "name"):
                    span_items.append((s, resolved))
            if span_items:
                plans[src] = (text, span_items)

    for old_p in path_map:
        _notify_self_delete(old_p)

    dst_dir.parent.mkdir(parents=True, exist_ok=True)
    if case_only:
        tmp_dir = src_dir.parent / f".kw-ren-{secrets.token_hex(6)}"
        while tmp_dir.exists() or tmp_dir.is_symlink():
            tmp_dir = src_dir.parent / f".kw-ren-{secrets.token_hex(6)}"
        os.replace(src_dir, tmp_dir)
        try:
            os.replace(tmp_dir, dst_dir)
        except BaseException:
            try:
                os.replace(tmp_dir, src_dir)
            except OSError:
                log.warning("Failed rolling back temporary folder rename %s -> %s", tmp_dir, src_dir, exc_info=True)
            raise
    else:
        os.replace(src_dir, dst_dir)

    for old_p, new_p in path_map.items():
        data_b = moved_bytes_map.get(old_p)
        _notify_self_write(new_p, data_b if data_b is not None else b"")

    if path_map:
        from ..graph import subjects as _subjects
        from ..graph.auto_link import reconcile_note_rename

        old_top = old_rel.split("/", 1)[0].strip()
        new_top = new_rel.split("/", 1)[0].strip()
        old_norm_subj = _subjects.normalize_subject(old_top, old_top)
        new_norm_subj = _subjects.normalize_subject(new_top, new_top)
        new_subj = new_norm_subj or new_top
        old_subj_matches = {
            s.casefold()
            for s in (old_rel, old_top, old_norm_subj)
            if s and str(s).strip()
        }
        subj_changed = bool(new_subj and new_subj.casefold() not in old_subj_matches)

        # 同步改写目录内笔记 frontmatter 中等于旧目录/旧规范学科的 subject 字段（无旧鬼影残留）
        if subj_changed:
            for old_p, new_p in path_map.items():
                raw_b = moved_bytes_map.get(old_p)
                if raw_b is None:
                    continue
                try:
                    raw_txt = raw_b.decode("utf-8", errors="replace")
                    parsed_n = P.parse_markdown(raw_txt, path=new_p)
                    fm = dict(parsed_n.get("frontmatter") or {})
                    cur_fm_subj = str(fm.get("subject") or "").strip()
                    if cur_fm_subj and cur_fm_subj.casefold() in old_subj_matches:
                        fm["subject"] = new_subj
                        updated_txt = P.render_note(fm, parsed_n.get("body") or "")
                        updated_b = updated_txt.encode("utf-8")
                        _notify_self_write(new_p, updated_b)
                        _atomic_write(_abs(new_p), updated_b)
                        _notify_self_write(new_p, updated_b)
                        moved_bytes_map[old_p] = updated_b
                        if old_p in plans:
                            # 同步刷新计划待改写文本，避免后序双链改写覆盖掉刚更新的 frontmatter
                            _, old_spans = plans[old_p]
                            new_spans = [
                                (sp, res_old)
                                for sp in P.iter_link_spans(updated_txt)
                                for res_old in (before.resolve(sp["target"], old_p)[0],)
                                if res_old in path_map and before.resolve(sp["target"], old_p)[1] in ("path", "name")
                            ]
                            plans[old_p] = (updated_txt, new_spans)
                except Exception:  # noqa: BLE001
                    log.debug("Failed updating frontmatter subject on folder rename %s -> %s", old_p, new_p, exc_info=True)

        with db.tx():
            now_ts = db.now()
            for old_p, new_p in path_map.items():
                db.exec("DELETE FROM note_embeddings WHERE path=?", (new_p,))
                db.exec("UPDATE note_embeddings SET path=? WHERE path=?", (new_p, old_p))
                db.exec("DELETE FROM notes WHERE path=?", (old_p,))
                db.exec("DELETE FROM note_links WHERE src=?", (old_p,))
                db.exec("DELETE FROM notes_fts WHERE path=?", (old_p,))
                _index_file(new_p, origin=old_origins.get(old_p), data=moved_bytes_map.get(old_p))
                reconcile_note_rename(old_p, new_p)
                if subj_changed:
                    # 同一事务内同步刷新绑定至已移动笔记的概念 subject，彻底清除旧目录名鬼影
                    bound_rows = db.q(
                        "SELECT DISTINCT c.id, c.subject FROM concepts c "
                        "WHERE lower(c.note_path)=lower(?) "
                        "UNION "
                        "SELECT DISTINCT c.id, c.subject FROM concepts c "
                        "JOIN concept_notes cn ON cn.concept_id = c.id "
                        "WHERE lower(cn.note_path)=lower(?)",
                        (new_p, new_p),
                    )
                    for cr in bound_rows:
                        c_sub = str(cr.get("subject") or "").strip()
                        if not c_sub or c_sub.casefold() in old_subj_matches:
                            db.update("concepts", "id", cr["id"], {"subject": new_subj, "updated": now_ts})
            _sync_note_path_refs_in_tx(path_map)

        after = _Resolver.load()
        for src, (text, span_items) in plans.items():
            cur = path_map.get(src, src)
            new_text = text
            for s, resolved_old in sorted(span_items, key=lambda x: -x[0]["target_start"]):
                repl = _new_link_target(s["target"], path_map[resolved_old], after, cur)
                new_text = new_text[:s["target_start"]] + repl + new_text[s["target_end"]:]
            if new_text != text:
                rewritten = new_text.encode("utf-8")
                _notify_self_write(cur, rewritten)
                _atomic_write(_abs(cur), rewritten)
                _notify_self_write(cur, rewritten)
                _index_file(cur, data=rewritten)

    _rewrite_canvases_for_folder(path_map, old_prefix=old_rel, new_prefix=new_rel)
    _relink()
    _invalidate_ctx_cache()
    return {
        "old_folder": old_rel,
        "new_folder": new_rel,
        "moved_count": len(path_map),
        "path_map": path_map,
        "folders": list_folders(),
    }


def delete_folder(folder: str, *, mode: str = "empty_only") -> dict:
    """安全删除文件夹（支持 empty_only / move_to_root / trash 三种模式）。"""
    clean_mode = str(mode or "empty_only").strip().lower()
    if clean_mode not in ("empty_only", "move_to_root", "trash"):
        raise DomainValueError("ERR_INVALID_REQUEST", status_code=400, params={"mode": clean_mode})

    rel, src_dir = _validate_mutable_folder(folder, must_exist=True)
    root = vault_root()
    md_notes: list[str] = []
    other_files: list[tuple[str, Path]] = []
    has_unexpected_hidden = False
    has_symlink_child = False

    for dirpath, dirnames, filenames in os.walk(src_dir, followlinks=False):
        cur_dir = Path(dirpath)
        kept: list[str] = []
        for d in sorted(dirnames):
            dp = cur_dir / d
            if d.startswith("."):
                has_unexpected_hidden = True
                continue
            if _is_symlink_or_reparse(dp) or not _is_safe_vault_entry(dp, root):
                has_symlink_child = True
                continue
            kept.append(d)
        dirnames[:] = kept
        for fn in sorted(filenames):
            fp = cur_dir / fn
            if fn.startswith("."):
                if not (fn.startswith(".kw-") and fn.endswith(".tmp")):
                    has_unexpected_hidden = True
                continue
            if _is_symlink_or_reparse(fp) or not _is_safe_vault_entry(fp, root):
                has_symlink_child = True
                continue
            rel_f = fp.relative_to(root).as_posix()
            if fn.lower().endswith(NOTE_EXT):
                md_notes.append(rel_f)
            else:
                other_files.append((rel_f, fp))

    if has_symlink_child:
        raise DomainValueError("ERR_VAULT_PATH_ESCAPE", status_code=400, params={"path": rel})

    note_count = len(md_notes)
    item_count = note_count + len(other_files)
    if (item_count > 0 or has_unexpected_hidden) and clean_mode == "empty_only":
        raise DomainValueError(
            "ERR_VAULT_FOLDER_NOT_EMPTY",
            status_code=409,
            params={"path": rel, "note_count": note_count, "item_count": max(item_count, 1)},
        )

    path_map: dict[str, str] = {}
    trash_paths: list[str] = []
    affected_count = 0

    if clean_mode == "empty_only":
        _remove_empty_dir_tree(src_dir, rel=rel, note_count=note_count, item_count=item_count)
        _invalidate_ctx_cache()
    elif clean_mode == "move_to_root":
        scan()
        for old_p in sorted(md_notes):
            moved = move_note_to_folder(old_p, "")
            path_map[old_p] = moved["path"]
            affected_count += 1
        for old_other_rel, fp in sorted(other_files, key=lambda x: x[0]):
            base = fp.name
            stem_part, ext_part = os.path.splitext(base)
            cand_rel = base
            idx = 2
            while _abs(cand_rel).exists():
                cand_rel = f"{stem_part}-{idx}{ext_part}"
                idx += 1
            os.replace(fp, _abs(cand_rel))
            path_map[old_other_rel] = cand_rel
            affected_count += 1
        if path_map:
            with db.tx():
                _sync_note_path_refs_in_tx(path_map)
            _rewrite_canvases_for_folder(path_map)
        _remove_empty_dir_tree(src_dir, rel=rel, note_count=note_count, item_count=item_count)
        _relink()
        _invalidate_ctx_cache()
    else:  # trash
        scan()
        troot = root / TRASH_DIR
        troot.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d%H%M%S")

        def _move_to_trash(orig_rel: str, src_fp: Path) -> str:
            dst = troot / orig_rel
            if dst.exists():
                stem_part, ext_part = os.path.splitext(orig_rel)
                cand = f"{stem_part} {stamp}{ext_part}"
                dst = troot / cand
                seq = 1
                while dst.exists():
                    ts_num = int(stamp) + seq
                    cand = f"{stem_part} {ts_num:014d}{ext_part}"
                    dst = troot / cand
                    seq += 1
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src_fp, dst)
            return dst.relative_to(troot).as_posix()

        for old_p in sorted(md_notes):
            _notify_self_delete(old_p)
            trel = _move_to_trash(old_p, _abs(old_p))
            _notify_self_delete(old_p)
            trash_paths.append(trel)
            _remove_index(old_p)
            try:
                from ..graph.auto_link import reconcile_note_removal
                reconcile_note_removal(old_p)
            except Exception:  # noqa: BLE001
                log.warning("Failed to reconcile graph concepts after trashing note %s", old_p, exc_info=True)
            affected_count += 1
        for old_other_rel, fp in sorted(other_files, key=lambda x: x[0]):
            trel = _move_to_trash(old_other_rel, fp)
            trash_paths.append(trel)
            affected_count += 1
        _remove_empty_dir_tree(src_dir, rel=rel, note_count=note_count, item_count=item_count)
        _relink()
        _invalidate_ctx_cache()

    return {
        "deleted_folder": rel,
        "mode": clean_mode,
        "affected_count": affected_count,
        "path_map": path_map,
        "trash_paths": trash_paths,
        "folders": list_folders(),
    }


def move_note_to_folder(path: str, target_folder: str = "") -> dict:
    """将指定笔记移动到目标文件夹（空字符串或 '根目录' 表示移回根目录），自动同步全库双链。"""
    old_rel = _canonical(_norm_rel(path, NOTE_EXT))
    tf = (target_folder or "").strip()
    if tf in ("", "/", ".", "根目录"):
        folder_rel = ""
    else:
        folder_rel = _norm_rel(tf)
    base_name = posixpath.basename(old_rel)
    new_rel = f"{folder_rel}/{base_name}" if folder_rel else base_name
    if new_rel.lower() == old_rel.lower():
        note = read_note(old_rel)
        if note is None:
            raise NoteNotFoundError("ERR_VAULT_NOTE_NOT_FOUND", params={"path": path})
        return note
    if _abs(new_rel).exists():
        stem = _stem(base_name)
        idx = 2
        while True:
            cand = f"{folder_rel}/{stem}-{idx}{NOTE_EXT}" if folder_rel else f"{stem}-{idx}{NOTE_EXT}"
            if not _abs(cand).exists():
                new_rel = cand
                break
            idx += 1
    return rename_note(old_rel, new_rel)


_SUBJECT_RULES: list[tuple[str, str, str]] = [
    (
        "数字电路与嵌入式",
        r"STM32|GPIO|EXTI|NVIC|UART|USART|I2C|SPI|DMA|PWM|ADC|寄存器|中断|锁存器|触发器|卡诺图|组合逻辑|时序逻辑|布尔代数|逻辑门|单片机|嵌入式|RTOS|FreeRTOS|时钟树",
        "包含嵌入式外设或数字逻辑关键词",
    ),
    (
        "数据结构与算法",
        r"链表|二叉树|红黑树|AVL|哈希表|堆栈|队列|邻接表|BFS|DFS|Dijkstra|最短路|动态规划|排序|二分查找|时间复杂度|并查集|图论|拓扑排序",
        "包含数据结构或算法设计关键词",
    ),
    (
        "编程与数据库",
        r"SQL|SELECT\b|索引|事务|B\+树|JOIN|Python|C\+\+|指针|RAII|智能指针|内存管理|模板|lambda|装饰器|生成器|Rust|JavaScript",
        "包含编程语言机制或 SQL 数据库关键词",
    ),
    (
        "高等与工程数学",
        r"傅里叶|泰勒|拉普拉斯|定积分|导数|微分方程|特征值|矩阵|行列式|线性变换|正交|概率|贝叶斯|梯度|级数|极限",
        "包含高等数学、线性代数或信号数学关键词",
    ),
    (
        "学习梳理与复盘",
        r"理解梳理|错题|复盘|周报|总结|计划",
        "属于个人理解梳理或学习复盘笔记",
    ),
]


_UNORGANIZED_FOLDERS: frozenset[str] = frozenset({
    "", "学习笔记", "通用学习笔记", "未分类", "默认", "杂项", "草稿", "我的笔记", "临时", "inbox", "uncategorized",
})
_STRUCTURED_DIR_RE = re.compile(r"^(?:\d{1,3}[\-_.、\s]|第[0-9一二三四五六七八九十]+|附件$|资源|模块|专题)")


def _is_structured_folder(cur_folder: str, structured_roots: set[str]) -> bool:
    """判断笔记是否已位于结构化多级知识库目录（如 01-xxx/02-xxx 或多子目录知识库），避免误拆原有秩序。"""
    if not cur_folder:
        return False
    low = cur_folder.strip().casefold()
    if low in _UNORGANIZED_FOLDERS:
        return False
    segs = [s for s in cur_folder.split("/") if s]
    if len(segs) >= 2:
        return True
    if segs[0] in structured_roots:
        return True
    if any(_STRUCTURED_DIR_RE.match(s) for s in segs):
        return True
    return False


def suggest_organization(only_root: bool = False) -> list[dict]:
    """扫描笔记并按内容主题、标签与现有文件夹结构生成整理收纳建议（自动保护已结构化的多级 Obsidian 目录）。"""
    notes = list_notes()
    existing_folders = list_folders()
    # 统计拥有子目录的一级根目录，视为已建立体系的结构化知识库（如 可视化知识库/、建模知识库/）
    structured_roots: set[str] = {
        ef.split("/", 1)[0] for ef in existing_folders if "/" in ef
    }
    fm_by_path: dict[str, dict] = {}
    for r in db.q("SELECT path, frontmatter FROM notes"):
        rp = str(r.get("path") or "")
        if rp:
            parsed_fm = config.loads(r.get("frontmatter"), {})
            fm_by_path[rp] = parsed_fm if isinstance(parsed_fm, dict) else {}
    body_by_path: dict[str, str] = {
        str(r["path"]): str(r.get("sample") or "")
        for r in db.q("SELECT path, substr(body, 1, 1200) AS sample FROM notes_fts")
        if r.get("path")
    }
    suggestions: list[dict] = []
    for n in notes:
        rel = n["path"]
        parts = rel.split("/")
        cur_folder = "/".join(parts[:-1]) if len(parts) > 1 else ""
        if only_root and cur_folder:
            continue
        if _is_structured_folder(cur_folder, structured_roots):
            suggestions.append({
                "path": rel,
                "title": n.get("title") or _stem(rel),
                "current_folder": cur_folder,
                "suggested_folder": cur_folder,
                "changed": False,
                "reason": "已位于结构化目录，保持原层级",
            })
            continue

        fm = fm_by_path.get(rel)
        body_sample = body_by_path.get(rel)
        if fm is None or body_sample is None:
            full_note = read_note(rel) or {}
            if fm is None:
                fm = full_note.get("frontmatter") or {}
            if body_sample is None:
                body_sample = (full_note.get("body") or "")[:1200]
        probe = f"{n.get('title') or ''} {' '.join(n.get('tags') or [])} {fm.get('subject') or ''} {fm.get('category') or ''} {body_sample}"

        target = ""
        reason = ""
        fm_subj = str(fm.get("subject") or fm.get("category") or "").strip()
        if fm_subj and fm_subj not in ("根目录", "默认"):
            matched_existing = next((ef for ef in existing_folders if ef.lower() == fm_subj.lower()), None)
            target = matched_existing or re.sub(r'[\\/:*?"<>|]+', "-", fm_subj)[:32]
            reason = f"按笔记学科属性「{fm_subj}」归档"
        if not target:
            for folder_name, pat, why in _SUBJECT_RULES:
                if re.search(pat, probe, re.I):
                    matched_existing = next((ef for ef in existing_folders if folder_name in ef or ef in folder_name), None)
                    target = matched_existing or folder_name
                    reason = why
                    break
        if not target:
            target = cur_folder or "通用学习笔记"
            reason = "归入通用学习笔记目录"

        suggestions.append({
            "path": rel,
            "title": n.get("title") or _stem(rel),
            "current_folder": cur_folder or "根目录",
            "suggested_folder": target,
            "changed": (cur_folder != target),
            "reason": reason,
        })
    return suggestions


# ================================================================ 反链 / 出链 / 未链接提及
def _file_lines(rel: str, cache: dict[str, list[str]]) -> list[str]:
    if rel not in cache:
        try:
            cache[rel] = _read_text(_abs(rel)).replace("\r\n", "\n").split("\n")
        except (OSError, ValueError):
            cache[rel] = []
    return cache[rel]


def _context(lines: list[str], line: int | None) -> str:
    if not line or line < 1 or line > len(lines):
        return ""
    s = lines[line - 1].strip()
    return s if len(s) <= 200 else s[:200] + "…"


def backlinks(path: str) -> list[dict]:
    """指向该笔记的链接（不含自引用，且排除私密/内部/冲突笔记）：``[{src, title, line, anchor, context}]``。"""
    rel = _canonical(_norm_rel(path, NOTE_EXT))
    rows = db.q("SELECT l.src, l.line, l.anchor, n.title FROM note_links l LEFT JOIN notes n ON n.path = l.src "
                "WHERE l.dst_path=? AND l.src != ? ORDER BY l.src, l.line", (rel, rel))
    cache: dict[str, list[str]] = {}
    return [{"src": r["src"], "title": r["title"] or _stem(r["src"]), "line": r["line"],
             "anchor": r["anchor"],
             "context": _context(_file_lines(r["src"], cache), r["line"])}
            for r in rows if not is_isolated_path(r.get("src"))]


def outlinks(path: str) -> list[dict]:
    """该笔记的出链：``[{target, dst_path, title, exists, kind, anchor, alias, line}]``。"""
    rel = _canonical(_norm_rel(path, NOTE_EXT))
    rows = db.q("SELECT l.target, l.dst_path, l.kind, l.anchor, l.alias, l.line, n.title FROM note_links l "
                "LEFT JOIN notes n ON n.path = l.dst_path WHERE l.src=? ORDER BY l.line", (rel,))
    return [{"target": r["target"], "dst_path": r["dst_path"], "title": r["title"],
             "exists": r["dst_path"] is not None, "kind": r["kind"], "anchor": r["anchor"],
             "alias": r["alias"], "line": r["line"]} for r in rows]


def _like_pattern(s: str) -> str:
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


_LINK_MASK_RE = re.compile(r"!?\[\[[^\[\]\n]+?\]\]")
_URL_MASK_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://\S+")


def unlinked_mentions(path: str, limit: int = 100) -> list[dict]:
    """其他笔记中提到该笔记标题/文件名/别名但未加链接的位置：``[{src, title, context, line}]``。

    名称长度 < 2 的忽略（避免单字误报）；代码块、行内代码、已有链接与 URL 内的文本不计入。
    """
    rel = _canonical(_norm_rel(path, NOTE_EXT))
    if is_isolated_path(rel):
        return []
    row = db.q1("SELECT title, aliases FROM notes WHERE path=?", (rel,))
    names = [_stem(rel)]
    if row:
        names += [row["title"] or ""] + [str(a) for a in config.loads(row["aliases"], []) or []]
    names = sorted({n.strip() for n in names if n and len(n.strip()) >= 2}, key=lambda x: -len(x))
    if not names:
        return []
    cands: dict[str, str] = {}
    for n in names:
        for r in db.q("SELECT path, title FROM notes_fts WHERE path != ? AND (body LIKE ? ESCAPE '\\')",
                      (rel, _like_pattern(n))):
            if not is_isolated_path(r.get("path")):
                cands[r["path"]] = r["title"]
    lowered = [n.lower() for n in names]
    out: list[dict] = []
    for src in sorted(cands):
        try:
            text = _read_text(_abs(src))
        except OSError:
            continue
        for lineno, _off, masked, raw in P.content_lines(text):
            scan_line = P._mask(_URL_MASK_RE, P._mask(_LINK_MASK_RE, masked)).lower()
            if any(n in scan_line for n in lowered):
                s = raw.strip()
                out.append({"src": src, "title": cands[src] or _stem(src), "line": lineno,
                            "context": s if len(s) <= 200 else s[:200] + "…"})
                if len(out) >= limit:
                    return out
    return out


# ================================================================ Obsidian #小标题 / #标签 互查索引
def _clean_tag_name(raw: str | None) -> str:
    s = str(raw or "").strip().lstrip("#").strip()
    return s


def vault_index(*, include_archived: bool = False) -> dict:
    """构建 Obsidian 风格的笔记库 #小标题 与 #标签 互查索引。"""
    rows = db.q(
        "SELECT path, title, tags, headings, frontmatter, status, mastery, mtime "
        "FROM notes ORDER BY path ASC"
    )
    tag_map: dict[str, list[dict]] = {}
    headings_by_path: dict[str, list[dict]] = {}
    all_headings: list[dict] = []
    active_paths: set[str] = set()

    for r in rows:
        rel = str(r.get("path") or "")
        if not rel or is_isolated_path(rel):
            continue
        fm = config.loads(r.get("frontmatter"), {}) or {}
        if not include_archived and fm.get("archived"):
            continue
        active_paths.add(rel)
        title = str(r.get("title") or _stem(rel))
        hs = config.loads(r.get("headings"), []) or []
        clean_hs = []
        for h in hs:
            if not isinstance(h, dict):
                continue
            htxt = str(h.get("text") or "").strip()
            if not htxt:
                continue
            item = {"level": int(h.get("level") or 1), "text": htxt, "line": int(h.get("line") or 1)}
            clean_hs.append(item)
            all_headings.append({"path": rel, "title": title, **item})
        headings_by_path[rel] = clean_hs

        tlist = config.loads(r.get("tags"), []) or []
        seen_t: set[str] = set()
        for raw_t in tlist:
            tg = _clean_tag_name(raw_t)
            if not tg or tg.casefold() in seen_t:
                continue
            seen_t.add(tg.casefold())
            tag_map.setdefault(tg, []).append({"path": rel, "title": title})

    tags_out = [
        {"tag": tg, "count": len(notes_list), "notes": notes_list}
        for tg, notes_list in sorted(tag_map.items(), key=lambda kv: (-len(kv[1]), kv[0].casefold()))
    ]

    anchor_rows = db.q(
        "SELECT src, target, dst_path, anchor, alias, line FROM note_links "
        "WHERE anchor IS NOT NULL AND anchor != '' ORDER BY src ASC, line ASC"
    )
    heading_links = [
        {
            "src": r["src"],
            "target": r["target"],
            "dst_path": r["dst_path"],
            "anchor": r["anchor"],
            "alias": r["alias"],
            "line": r["line"],
        }
        for r in anchor_rows
        if r.get("src") in active_paths
    ]
    return {
        "tags": tags_out,
        "headings": headings_by_path,
        "all_headings": all_headings[:1200],
        "heading_links": heading_links[:400],
    }


def notes_by_tag(tag: str) -> dict:
    """按 #标签 互查关联笔记（支持层级标签前缀，如查 #算法 会命中 #算法/图论）。"""
    qtag = _clean_tag_name(tag)
    if not qtag:
        return {"tag": "", "count": 0, "notes": [], "subtags": []}
    qlow = qtag.casefold()
    rows = db.q(
        "SELECT path, title, tags, headings, frontmatter, status, mastery, mtime "
        "FROM notes ORDER BY mtime DESC, path ASC"
    )
    matched_notes: list[dict] = []
    subtags: set[str] = set()
    for r in rows:
        rel = str(r.get("path") or "")
        if not rel or is_isolated_path(rel):
            continue
        fm = config.loads(r.get("frontmatter"), {}) or {}
        if fm.get("archived"):
            continue
        tlist = [_clean_tag_name(x) for x in (config.loads(r.get("tags"), []) or []) if _clean_tag_name(x)]
        hits = [t for t in tlist if t.casefold() == qlow or t.casefold().startswith(qlow + "/")]
        if not hits:
            continue
        for h in hits:
            if h.casefold() != qlow:
                subtags.add(h)
        hs = [
            {"level": int(x.get("level") or 1), "text": str(x.get("text") or "").strip(), "line": int(x.get("line") or 1)}
            for x in (config.loads(r.get("headings"), []) or [])
            if isinstance(x, dict) and str(x.get("text") or "").strip()
        ]
        matched_notes.append({
            "path": rel,
            "title": str(r.get("title") or _stem(rel)),
            "tags": tlist,
            "matched_tags": hits,
            "headings": hs[:8],
            "status": str(fm.get("status") or r.get("status") or "new"),
            "mtime": r.get("mtime"),
        })
    return {
        "tag": qtag,
        "count": len(matched_notes),
        "notes": matched_notes,
        "subtags": sorted(subtags),
    }


def related_notes_for(path: str) -> dict:
    """获取某篇笔记的 #小标题 大纲、自身 #标签，以及共享同标签的互查关联笔记。"""
    rel = _canonical(_norm_rel(path, NOTE_EXT))
    cur = db.q1("SELECT path, title, tags, headings FROM notes WHERE path=?", (rel,))
    if not cur:
        return {"headings": [], "tags": [], "same_tag_notes": []}
    headings = [
        {"level": int(x.get("level") or 1), "text": str(x.get("text") or "").strip(), "line": int(x.get("line") or 1)}
        for x in (config.loads(cur.get("headings"), []) or [])
        if isinstance(x, dict) and str(x.get("text") or "").strip()
    ]
    my_tags = [_clean_tag_name(x) for x in (config.loads(cur.get("tags"), []) or []) if _clean_tag_name(x)]
    my_tag_lows = {t.casefold() for t in my_tags}
    same_tag_notes: list[dict] = []
    if my_tag_lows:
        others = db.q(
            "SELECT path, title, tags, headings, frontmatter FROM notes WHERE path != ? ORDER BY mtime DESC",
            (rel,),
        )
        for o in others:
            op = str(o.get("path") or "")
            if not op or is_isolated_path(op):
                continue
            fm = config.loads(o.get("frontmatter"), {}) or {}
            if fm.get("archived"):
                continue
            otags = [_clean_tag_name(x) for x in (config.loads(o.get("tags"), []) or []) if _clean_tag_name(x)]
            shared = [
                t for t in otags
                if t.casefold() in my_tag_lows
                or any(t.casefold().startswith(mt + "/") or mt.startswith(t.casefold() + "/") for mt in my_tag_lows)
            ]
            if not shared:
                continue
            ohs = [
                str(x.get("text") or "").strip()
                for x in (config.loads(o.get("headings"), []) or [])[:4]
                if isinstance(x, dict) and str(x.get("text") or "").strip()
            ]
            same_tag_notes.append({
                "path": op,
                "title": str(o.get("title") or _stem(op)),
                "shared_tags": shared[:6],
                "headings": ohs,
            })
        same_tag_notes.sort(key=lambda x: (-len(x["shared_tags"]), x["title"]))
    return {
        "headings": headings,
        "tags": my_tags,
        "same_tag_notes": same_tag_notes[:24],
    }


# ================================================================ 搜索
def _snippet(body: str, terms: list[str], width: int = _SNIPPET_WIDTH) -> str:
    text = re.sub(r"\s+", " ", body or "").strip()
    low = text.lower()
    pos = -1
    for t in terms:
        i = low.find(t.lower())
        if i >= 0 and (pos < 0 or i < pos):
            pos = i
    start = max(0, pos - width // 3) if pos >= 0 else 0
    snip = text[start:start + width]
    return ("…" if start > 0 else "") + snip + ("…" if start + width < len(text) else "")


def private_folders() -> list[str]:
    """读取用户隐私配置中的私密目录列表（默认包含 _private），检索与 AI 上下文将自动排除这些目录。"""
    try:
        priv = config.get_privacy_prefs()
        raw = priv.get("private_folders") if isinstance(priv, dict) else None
        if raw is None:
            return ["_private"]
        if isinstance(raw, str):
            items = [x.strip().strip("/\\") for x in re.split(r"[,，;\n]", raw) if x.strip()]
        elif isinstance(raw, list):
            items = [str(x).strip().strip("/\\") for x in raw if str(x).strip()]
        else:
            items = ["_private"]
        return items
    except Exception:
        return ["_private"]


def is_conflict_path(rel_path: str | None) -> bool:
    """判断路径是否为同步冲突副本（文件名或路径中包含 .conflict-）。"""
    clean = str(rel_path or "").strip().replace("\\", "/").lstrip("/")
    if not clean:
        return False
    return ".conflict-" in clean.lower()


def _is_internal_path(rel_path: str | None) -> bool:
    """判断路径是否为内部工作目录（_memories/ 或 _inbox/）。"""
    clean = str(rel_path or "").strip().replace("\\", "/").lstrip("/").lower()
    if not clean:
        return False
    return clean == INBOX or clean.startswith(INBOX + "/") or clean == MEMORIES or clean.startswith(MEMORIES + "/")


def is_private_path(rel_path: str | None) -> bool:
    """判断笔记相对路径是否落入任一启用保护的私密文件夹（如 _private/Secret.md）。"""
    if not config.is_private_vault_enabled():
        return False
    clean = str(rel_path or "").strip().replace("\\", "/").lstrip("/")
    if not clean:
        return False
    parts = [p.lower() for p in clean.split("/") if p]
    if not parts:
        return False
    for pf in private_folders():
        pnorm = pf.replace("\\", "/").strip("/").lower()
        if not pnorm:
            continue
        if clean.lower() == pnorm or clean.lower().startswith(pnorm + "/") or pnorm in parts[:-1]:
            return True
    return False


def is_isolated_path(rel_path: str | None, *, include_private: bool = False, include_internal: bool = False) -> bool:
    """统一隔离判断：始终排除 .conflict- 冲突副本；默认排除 _memories/_inbox 与开启中的私密目录。"""
    if is_conflict_path(rel_path):
        return True
    if not include_internal and _is_internal_path(rel_path):
        return True
    if not include_private and is_private_path(rel_path):
        return True
    return False


def _invalidate_ctx_cache() -> None:
    try:
        from ..harness import context as _ctx
        _ctx.invalidate_cache()
    except Exception:  # noqa: BLE001
        log.debug("Failed to invalidate harness context cache after vault mutation", exc_info=True)


def search(query: str, limit: int = 20, *, include_private: bool = False) -> list[dict]:
    """全文搜索（FTS5 trigram，适合中文）。

    按空白切分查询词：长度 ≥ 3 的词用 MATCH 短语查询（bm25 排序），短于 3 的词退回 LIKE；
    全部为短词时完全使用 LIKE（标题命中加权）。返回 ``[{path, title, snippet, score}]``，score 越大越相关。
    默认排除私密文件夹（受 private_vault_enabled 控制），并始终排除 _memories/_inbox 与 .conflict- 副本。
    """
    terms = [t for t in (query or "").split() if t]
    if not terms or limit <= 0:
        return []
    limit = min(int(limit), 500)
    fetch_limit = min(500, limit * 4)
    long_terms = [t for t in terms if len(t) >= 3]
    short_terms = [t for t in terms if len(t) < 3]
    where: list[str] = []
    params: list[Any] = []
    for t in short_terms:
        where.append("(title LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\')")
        params += [_like_pattern(t)] * 2
    rows: list[dict] = []
    if long_terms:
        fts_q = " AND ".join('"' + t.replace('"', '""') + '"' for t in long_terms)
        sql = ("SELECT path, title, body, -bm25(notes_fts, 0.0, 5.0, 1.0) AS score FROM notes_fts "
               "WHERE notes_fts MATCH ?" + "".join(" AND " + w for w in where) + " ORDER BY score DESC LIMIT ?")
        try:
            rows = db.q(sql, [fts_q, *params, fetch_limit])
        except sqlite3.OperationalError as e:
            log.warning("FTS 查询失败，退回 LIKE：%s", e)
            long_terms, short_terms = [], terms
            where, params = [], []
            for t in terms:
                where.append("(title LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\')")
                params += [_like_pattern(t)] * 2
    if not long_terms:
        cand = db.q("SELECT path, title, body FROM notes_fts WHERE " + " AND ".join(where), params)
        for r in cand:
            tl, bl = (r["title"] or "").lower(), (r["body"] or "").lower()
            r["score"] = float(sum(tl.count(t.lower()) * 5 + bl.count(t.lower()) for t in terms))
        rows = sorted(cand, key=lambda r: (-r["score"], r["path"]))[:fetch_limit]
    rows = [r for r in rows if not is_isolated_path(r.get("path"), include_private=include_private)][:limit]
    return [{"path": r["path"], "title": r["title"], "snippet": _snippet(r["body"], terms),
             "score": round(float(r["score"] or 0.0), 6)} for r in rows]


def _embed_text(title: str, body: str) -> str:
    return truncate_tokens(f"{title or ''}\n{body or ''}".strip(), _EMBED_MAX_TOKENS)


_KW_STOPWORDS = frozenset({"的", "了", "和", "与", "或", "及", "在", "是", "有", "对", "把", "为", "什么", "怎么", "如何", "为什么", "请", "帮我"})


def _keyword_fallback_search(query: str, k: int = 10, *, include_private: bool = False) -> list[dict]:
    """未配置真实嵌入模型或嵌入请求失败时的本地 FTS5/BM25 多词回退检索（零伪向量写入）。"""
    exact = search(query, limit=k, include_private=include_private)
    if len(exact) >= k:
        return exact[:k]
    seen = {r["path"] for r in exact}
    tokens: list[str] = []
    for seg in re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]+|[A-Za-z0-9_+#.-]+", query or ""):
        if re.match(r"[\u3400-\u4dbf\u4e00-\u9fff]", seg):
            if len(seg) <= 2:
                if seg not in _KW_STOPWORDS:
                    tokens.append(seg)
            else:
                for i in range(len(seg) - 1):
                    bg = seg[i:i + 2]
                    if bg not in _KW_STOPWORDS:
                        tokens.append(bg)
                if len(seg) >= 3:
                    tokens.append(seg)
        else:
            if len(seg) >= 2:
                tokens.append(seg.lower())
    tokens = list(dict.fromkeys(tokens))[:24]
    if not tokens:
        return exact[:k]
    cands = db.q("SELECT path, title, body FROM notes_fts")
    scored: list[tuple[float, dict]] = []
    for r in cands:
        p = r.get("path") or ""
        if p in seen or is_isolated_path(p, include_private=include_private):
            continue
        tl = (r.get("title") or "").lower()
        bl = (r.get("body") or "").lower()
        hit_terms = 0
        score = 0.0
        for tk in tokens:
            t_low = tk.lower()
            tc = tl.count(t_low)
            bc = bl.count(t_low)
            if tc or bc:
                hit_terms += 1
                weight = 1.6 if len(t_low) >= 3 else 1.0
                score += (min(tc, 4) * 4.0 + min(bc, 8) * 1.0) * weight
        if score > 0:
            coverage = hit_terms / max(1, len(tokens))
            scored.append((score * (1.0 + coverage), r))
    scored.sort(key=lambda x: (-x[0], x[1]["path"]))
    out = list(exact)
    for sc, r in scored:
        out.append({
            "path": r["path"],
            "title": r["title"],
            "snippet": _snippet(r["body"], tokens[:6]),
            "score": round(float(sc), 6),
        })
        if len(out) >= k:
            break
    return out[:k]


def _enqueue_note_backfill(paths: list[str]) -> None:
    if not paths:
        return
    try:
        from ..rag import kb as _kb_mod
        _kb_mod.enqueue_embed_backfill(note_paths=paths)
    except Exception:  # noqa: BLE001
        log.debug("Failed to enqueue note embedding backfill for %d paths", len(paths), exc_info=True)


_SEMANTIC_QUERY_EMBED_TIMEOUT_S = 2.5


async def semantic_search(query: str, k: int = 10, *, include_private: bool = False) -> list[dict]:
    """语义搜索（非阻塞硬超时保护）：
    - 单次查询向量强加 2.5s 硬超时，超时或无真实嵌入模型时立即无感退回本地关键词检索；
    - 严禁在搜索请求内同步全库批量补算过期笔记向量，过期笔记一律异步写入待补算队列，仅对已缓存向量打分。"""
    query = (query or "").strip()
    if not query or k <= 0:
        return []
    from ..providers.registry import llm_for  # 延迟导入，避免启动时加载模型层

    hashes = {
        r["path"]: r["hash"]
        for r in db.q("SELECT path, hash FROM notes")
        if not is_isolated_path(r["path"], include_private=include_private)
    }
    docs = {r["path"]: r for r in db.q("SELECT path, title, body FROM notes_fts") if r["path"] in hashes}
    embs = {r["path"]: r for r in db.q("SELECT path, hash, embedding FROM note_embeddings")}
    # 清理孤儿嵌入及隔离路径残留嵌入
    for p in [p for p in embs if p not in hashes and (include_private or not is_private_path(p) or is_conflict_path(p) or _is_internal_path(p))]:
        db.exec("DELETE FROM note_embeddings WHERE path=?", (p,))
        embs.pop(p)
    if not include_private:
        for p in [p for p in list(embs) if is_private_path(p)]:
            db.exec("DELETE FROM note_embeddings WHERE path=?", (p,))
            embs.pop(p, None)

    llm = llm_for("embed")
    prov = str((llm.model or {}).get("provider") or "").strip().lower() if llm is not None else "mock"
    if llm is None or llm.id == "mock" or prov == "mock":
        return _keyword_fallback_search(query, k=k, include_private=include_private)

    try:
        raw_q = await asyncio.wait_for(llm.embed([query]), timeout=_SEMANTIC_QUERY_EMBED_TIMEOUT_S)
        if not raw_q:
            raise DomainRuntimeError("ERR_VAULT_EMBED_EMPTY", detail="empty query embedding")
        import numpy as np
        qv = np.asarray(raw_q[0], dtype=np.float32)
    except asyncio.TimeoutError:
        log.warning("笔记查询嵌入超时（>%.1fs），立即退回本地关键词检索", _SEMANTIC_QUERY_EMBED_TIMEOUT_S)
        missing = [p for p, h in hashes.items() if p not in embs or embs[p]["hash"] != h]
        _enqueue_note_backfill(missing)
        return _keyword_fallback_search(query, k=k, include_private=include_private)
    except Exception as e:  # noqa: BLE001
        log.warning("笔记查询嵌入失败（%s），零伪向量写入并退回本地关键词检索", e)
        missing = [p for p, h in hashes.items() if p not in embs or embs[p]["hash"] != h]
        _enqueue_note_backfill(missing)
        return _keyword_fallback_search(query, k=k, include_private=include_private)

    dim = len(qv)
    vecs: dict[str, Any] = {}
    stale: list[str] = []
    for p, h in hashes.items():
        e = embs.get(p)
        v = from_blob(e["embedding"]) if e else None
        if e is None or e["hash"] != h or v is None or len(v) != dim:
            stale.append(p)
        else:
            vecs[p] = v
    if stale:
        _enqueue_note_backfill(stale)
    if not vecs:
        return _keyword_fallback_search(query, k=k, include_private=include_private)

    paths = list(vecs)
    matrix = np.vstack([np.asarray(vecs[p], dtype=np.float32) for p in paths])
    res = []
    for idx, score in top_k_cosine(qv, matrix, k):
        p = paths[idx]
        d = docs.get(p) or {}
        res.append({"path": p, "title": d.get("title") or _stem(p),
                    "snippet": _snippet(d.get("body") or "", []), "score": round(float(score), 6)})
    return res


async def hybrid_search(query: str, k: int = 10, *, include_private: bool = False) -> list[dict]:
    """混合搜索：FTS 与语义检索结果做 RRF 融合（score 为 RRF 分数，snippet 优先取 FTS 命中片段）。"""
    if not (query or "").strip() or k <= 0:
        return []
    pool = max(k * 3, 20)
    fts = search(query, limit=pool, include_private=include_private)
    sem = await semantic_search(query, k=pool, include_private=include_private)
    info: dict[str, dict] = {r["path"]: r for r in sem}
    info.update({r["path"]: r for r in fts})
    fused = [
        (p, s) for p, s in rrf([[r["path"] for r in fts], [r["path"] for r in sem]])
        if not is_isolated_path(p, include_private=include_private)
    ]
    return [{**info[p], "score": round(s, 6)} for p, s in fused[:k]]


# ================================================================ Canvas（JSON Canvas 1.0）
_NODE_TYPES = {"text", "file", "link", "group"}
_SIDES = {"top", "right", "bottom", "left"}


def list_canvases() -> list[str]:
    """列出所有 ``.canvas`` 文件的相对路径。"""
    return [rel for rel, _ in _walk((CANVAS_EXT,))]


def read_canvas(path: str) -> dict:
    """读取 JSON Canvas 文件，返回 ``{nodes, edges, ...}``；不存在抛 NoteNotFoundError，非法 JSON 抛 ValueError。"""
    rel = _norm_rel(path, CANVAS_EXT)
    full = _abs(rel)
    if not full.is_file():
        raise NoteNotFoundError("ERR_VAULT_CANVAS_NOT_FOUND", params={"path": rel})
    text = _read_text(full).strip()
    try:
        data = json.loads(text) if text else {}
    except ValueError as e:
        raise DomainValueError("ERR_VAULT_CANVAS_INVALID_JSON", params={"reason": str(e)}) from e
    if not isinstance(data, dict):
        raise DomainValueError("ERR_VAULT_CANVAS_NOT_OBJECT")
    data.setdefault("nodes", [])
    data.setdefault("edges", [])
    return data


def _validate_canvas(data: Any) -> dict:
    if not isinstance(data, dict):
        raise DomainValueError("ERR_VAULT_CANVAS_NOT_OBJECT")
    nodes = data.get("nodes", [])
    edges = data.get("edges", [])
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise DomainValueError("ERR_VAULT_CANVAS_ARRAYS_REQUIRED")
    ids: set[str] = set()
    out_nodes = []
    for n in nodes:
        if not isinstance(n, dict) or not isinstance(n.get("id"), str) or not n["id"]:
            raise DomainValueError("ERR_VAULT_CANVAS_NODE_ID_INVALID")
        if n["id"] in ids:
            raise DomainValueError("ERR_VAULT_CANVAS_NODE_ID_DUPLICATE", params={"id": n["id"]})
        if n.get("type") not in _NODE_TYPES:
            raise DomainValueError("ERR_VAULT_CANVAS_NODE_TYPE_INVALID", params={"type": str(n.get("type"))})
        node = dict(n)
        for key, default in (("x", 0), ("y", 0), ("width", 250), ("height", 60)):
            v = node.get(key, default)
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise DomainValueError("ERR_VAULT_CANVAS_NODE_COORD_INVALID", params={"id": n["id"], "field": key})
            node[key] = int(v)
        if node["type"] == "text":
            node.setdefault("text", "")
        elif node["type"] == "file":
            if not isinstance(node.get("file"), str):
                raise DomainValueError("ERR_VAULT_CANVAS_FILE_MISSING", params={"id": n["id"]})
            node["file"] = _norm_rel(node["file"])  # 防穿越
        elif node["type"] == "link" and not isinstance(node.get("url"), str):
            raise DomainValueError("ERR_VAULT_CANVAS_URL_MISSING", params={"id": n["id"]})
        ids.add(node["id"])
        out_nodes.append(node)
    out_edges = []
    eids: set[str] = set()
    for e in edges:
        if not isinstance(e, dict) or not isinstance(e.get("id"), str) or not e["id"]:
            raise DomainValueError("ERR_VAULT_CANVAS_EDGE_ID_INVALID")
        if e["id"] in eids:
            raise DomainValueError("ERR_VAULT_CANVAS_EDGE_ID_DUPLICATE", params={"id": e["id"]})
        if e.get("fromNode") not in ids or e.get("toNode") not in ids:
            raise DomainValueError("ERR_VAULT_CANVAS_EDGE_REF_MISSING", params={"id": e["id"]})
        for side in ("fromSide", "toSide"):
            if side in e and e[side] not in _SIDES:
                raise DomainValueError("ERR_VAULT_CANVAS_EDGE_SIDE_INVALID", params={"id": e["id"], "side": side})
        eids.add(e["id"])
        out_edges.append(dict(e))
    return {**data, "nodes": out_nodes, "edges": out_edges}


def write_canvas(path: str, data: dict) -> dict:
    """校验并写入 JSON Canvas 文件（制表符缩进，与 Obsidian 一致），返回写入的数据。"""
    rel = _norm_rel(path, CANVAS_EXT)
    clean = _validate_canvas(data)
    _atomic_write(_abs(rel), json.dumps(clean, ensure_ascii=False, indent="\t").encode("utf-8"))
    return clean


# ================================================================ 回收站恢复 & Obsidian 附件资源
_SAFE_ASSET_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico",
    ".pdf", ".mp3", ".wav", ".m4a", ".ogg", ".mp4", ".webm",
}


def resolve_vault_asset(rel_path: str) -> Path | None:
    """安全解析 Obsidian 笔记内 ![[img.png]] 引用路径：支持相对路径或仅文件名查找，严格防穿越与隔离目录泄露。"""
    raw = str(rel_path or "").strip().replace("\\", "/").lstrip("/")
    if not raw or "\x00" in raw or ".." in raw.split("/"):
        return None
    root = vault_root().resolve()
    cand_raw = root / raw
    cand = cand_raw.resolve()
    if cand.is_file() and cand.is_relative_to(root) and cand.suffix.lower() in _SAFE_ASSET_EXTS:
        rel_parts = cand.relative_to(root).parts
        rel_pos = cand.relative_to(root).as_posix()
        if TRASH_DIR not in rel_parts and not any(p.startswith(".") for p in rel_parts) and not is_isolated_path(rel_pos):
            return cand
    # 按文件名在 vault 内查找（兼容 Obsidian 短名引用 ![[diagram.png]]），严格跳过隐藏/隔离/越界目录
    fname = posixpath.basename(raw).lower()
    if not fname or Path(fname).suffix.lower() not in _SAFE_ASSET_EXTS:
        return None
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        cur_dir = Path(dirpath)
        rel_dir = cur_dir.relative_to(root).as_posix()
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d.startswith(".") or d == TRASH_DIR:
                continue
            cand_rel = d if rel_dir in ("", ".") else f"{rel_dir}/{d}"
            if is_isolated_path(cand_rel):
                continue
            dp = cur_dir / d
            if _is_symlink_or_reparse(dp) or not _is_safe_vault_entry(dp, root):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs
        for fn in sorted(filenames):
            if fn.startswith("."):
                continue
            if fn.lower() == fname:
                fp = cur_dir / fn
                if not _is_safe_vault_entry(fp, root):
                    continue
                hit = fp.resolve()
                if hit.is_file() and hit.is_relative_to(root) and hit.suffix.lower() in _SAFE_ASSET_EXTS:
                    hit_parts = hit.relative_to(root).parts
                    hit_rel = hit.relative_to(root).as_posix()
                    if TRASH_DIR not in hit_parts and not any(p.startswith(".") for p in hit_parts) and not is_isolated_path(hit_rel):
                        return hit
    return None


def list_trash() -> list[dict]:
    """列出回收站（.trash/）内可恢复的已删除笔记。"""
    troot = vault_root() / TRASH_DIR
    if not troot.is_dir():
        return []
    out: list[dict] = []
    for dirpath, _, filenames in os.walk(troot):
        for fn in filenames:
            if not fn.lower().endswith(NOTE_EXT):
                continue
            fp = Path(dirpath) / fn
            try:
                rel = fp.relative_to(troot).as_posix()
                st = fp.stat()
                out.append({
                    "trash_path": rel,
                    "title": _stem(rel),
                    "size": st.st_size,
                    "deleted_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
                    "mtime": st.st_mtime,
                })
            except OSError:
                continue
    out.sort(key=lambda x: -float(x.get("mtime") or 0))
    return out


def restore_from_trash(trash_rel: str) -> dict:
    """将回收站中的笔记恢复回笔记库原路径（若目标已存在则自动加恢复后缀）并重建索引。"""
    clean = str(trash_rel or "").strip().replace("\\", "/").lstrip("/")
    if not clean or ".." in clean.split("/"):
        raise DomainValueError("ERR_VAULT_TRASH_PATH_INVALID")
    troot = (vault_root() / TRASH_DIR).resolve()
    src = (troot / clean).resolve()
    if not src.is_file() or not src.is_relative_to(troot):
        raise NoteNotFoundError("ERR_VAULT_TRASH_NOT_FOUND", params={"path": trash_rel})
    # 去掉 delete_note 冲突时可能附加的 14 位时间戳后缀
    orig_rel = re.sub(r" \d{14}(\.md)$", r"\1", clean, flags=re.I)
    dst_rel = _norm_rel(orig_rel, NOTE_EXT)
    dst = _abs(dst_rel)
    if dst.exists():
        parent_dir = posixpath.dirname(dst_rel)
        stem = dst.stem
        cand_rel = _norm_rel(f"{parent_dir}/{stem} (恢复){NOTE_EXT}".lstrip("/"), NOTE_EXT)
        idx = 2
        while _abs(cand_rel).exists():
            cand_rel = _norm_rel(f"{parent_dir}/{stem} (恢复 {idx}){NOTE_EXT}".lstrip("/"), NOTE_EXT)
            idx += 1
        dst_rel = cand_rel
        dst = _abs(dst_rel)
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        restored_bytes = src.read_bytes()
    except OSError:
        restored_bytes = b""
    _notify_self_write(dst_rel, restored_bytes)
    os.replace(src, dst)
    _notify_self_write(dst_rel, restored_bytes)
    _index_file(dst_rel)
    _relink()
    _invalidate_ctx_cache()
    return read_note(dst_rel) or {"path": dst_rel, "title": _stem(dst_rel)}
