"""本地笔记批量导入器：支持 .md / .markdown / .txt / .docx / .pdf / .html / .csv / .json / .canvas 及 .zip（含目录结构与图片附件重写）。"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import posixpath
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .. import config
from ..errors import AppError, DomainValueError
from ..rag import ingest
from . import parser as P
from . import store

log = logging.getLogger("kw.vault.importer")

NOTE_IMPORT_EXTS: frozenset[str] = frozenset(ingest.SUPPORTED_EXTS.keys())
CANVAS_IMPORT_EXT = ".canvas"
ALL_DIRECT_IMPORT_EXTS: frozenset[str] = NOTE_IMPORT_EXTS | {CANVAS_IMPORT_EXT}
ZIP_IMPORT_EXT = ".zip"
IMAGE_ASSET_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})

MAX_BATCH_FILES = 2000
MAX_BATCH_BYTES = 200 * 1024 * 1024
MAX_ZIP_IMAGES = 120
MAX_ASSET_BYTES = 8 * 1024 * 1024

_IGNORED_SEGMENTS: frozenset[str] = frozenset({"__macosx", "node_modules", ".git", ".obsidian", ".trash"})
_IGNORED_BASENAMES: frozenset[str] = frozenset({".ds_store", "thumbs.db", "desktop.ini"})
_BLOCKED_TARGET_ROOTS: frozenset[str] = frozenset({"_memories", "_assets"})

_MD_IMAGE_LINK_RE = re.compile(r"!\[([^\]]*)\]\(([^)\r\n]+)\)")
_OBSIDIAN_IMAGE_EMBED_RE = re.compile(r"!\[\[([^\]|\r\n]+?)(?:\|([^\]]*))?\]\]")


@dataclass
class ImportCandidate:
    """待写入 vault 的单条规范化导入候选。"""

    source_name: str
    sub_folder: str
    stem: str
    ext: str
    data: bytes
    zip_dir: str = ""
    zip_asset_map: dict[str, str] | None = None
    zip_asset_by_name: dict[str, str] | None = None


def _decode_zip_member_name(info: zipfile.ZipInfo) -> str:
    """兼容 Windows 中文 ZIP（未设置 UTF-8 flag 时以 CP437 读出的 GB18030 文件名）。"""
    name = info.filename or ""
    if info.flag_bits & 0x800:
        return name
    try:
        raw = name.encode("cp437")
    except UnicodeEncodeError:
        return name
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return name


def _should_ignore_rel_path(rel_path: str) -> bool:
    norm = str(rel_path or "").replace("\\", "/").strip("/")
    if not norm:
        return True
    parts = [seg for seg in norm.split("/") if seg]
    if not parts:
        return True
    for seg in parts:
        low = seg.lower()
        if seg.startswith(".") or low in _IGNORED_SEGMENTS:
            return True
    if parts[-1].lower() in _IGNORED_BASENAMES:
        return True
    return False


def _sanitize_rel_folder(raw_folder: str) -> str:
    """清洗并校验用户指定的目标目录（拒绝绝对路径、..、隐藏段与内部保留目录）。"""
    clean = str(raw_folder or "").strip().replace("\\", "/").strip("/")
    if not clean:
        return ""
    norm = store._norm_rel(clean, allow_empty=True)
    first_seg = norm.split("/", 1)[0].lower() if norm else ""
    if first_seg in _BLOCKED_TARGET_ROOTS:
        raise DomainValueError("ERR_VAULT_PATH_RESERVED", params={"name": first_seg})
    return norm


def _sanitize_sub_folder(raw_rel_dir: str) -> str:
    """把本地目录上传或 ZIP 内的子目录路径安全清洗为 vault 合法子目录。"""
    norm = str(raw_rel_dir or "").replace("\\", "/").strip("/")
    if not norm:
        return ""
    segs: list[str] = []
    for raw_seg in norm.split("/"):
        s = raw_seg.strip()
        if not s or s in (".", ".."):
            continue
        if s.startswith(".") or s.lower() in _IGNORED_SEGMENTS:
            continue
        safe = store.sanitize_filename(s)
        if not safe or safe.lower() in _BLOCKED_TARGET_ROOTS:
            continue
        segs.append(safe)
    if not segs:
        return ""
    return store._norm_rel("/".join(segs), allow_empty=True)


def _save_zip_image_asset(filename: str, raw: bytes) -> str | None:
    """原子保存 ZIP 中附带的本地图片到 vault/_assets，返回 Markdown 可用的相对 API URL。"""
    if not raw or len(raw) > MAX_ASSET_BYTES:
        return None
    ext = ingest.file_ext(filename)
    if ext not in IMAGE_ASSET_EXTS:
        return None
    norm_ext = ".jpg" if ext == ".jpeg" else ext
    digest = hashlib.sha256(raw).hexdigest()[:12]
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(filename or "image").stem).strip("-")[:32] or "import"
    safe_name = f"{stem}-{digest}{norm_ext}"

    assets_dir = config.vault_dir() / "_assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    target = (assets_dir / safe_name).resolve()
    if assets_dir.resolve() not in target.parents:
        return None
    if not target.exists():
        store._atomic_write(target, raw)
    return f"/api/notes/assets/{safe_name}"


def _rewrite_zip_markdown_images(
    text: str,
    zip_dir: str,
    asset_map: dict[str, str],
    asset_by_name: dict[str, str],
) -> str:
    """把 ZIP 中 Markdown 的相对图片路径 / Obsidian ![[img.png]] 改写为已入库的 /api/notes/assets/ 链接。"""
    if not text or (not asset_map and not asset_by_name):
        return text

    def _resolve_target(raw_target: str) -> str | None:
        cleaned = str(raw_target or "").strip().strip("<>").split("#", 1)[0].split("?", 1)[0].strip()
        if not cleaned or re.match(r"^(?:https?:|data:|/api/)", cleaned, re.I):
            return None
        rel = unquote(cleaned).replace("\\", "/")
        joined = posixpath.normpath(posixpath.join(zip_dir, rel) if zip_dir else rel).lstrip("/")
        if joined.lower() in asset_map:
            return asset_map[joined.lower()]
        base = posixpath.basename(joined).lower()
        return asset_by_name.get(base)

    def _repl_md(m: re.Match[str]) -> str:
        alt = m.group(1)
        raw_url = m.group(2).strip()
        # 剥离可选 Markdown 标题部分 `path "title"`
        url_only = raw_url.split(" ", 1)[0] if (" " in raw_url and not raw_url.startswith("<")) else raw_url
        mapped = _resolve_target(url_only)
        return f"![{alt}]({mapped})" if mapped else m.group(0)

    def _repl_obs(m: re.Match[str]) -> str:
        target = m.group(1).strip()
        alias = (m.group(2) or "").strip()
        mapped = _resolve_target(target)
        if not mapped:
            return m.group(0)
        alt = alias if (alias and not alias.isdigit()) else Path(target).stem
        return f"![{alt}]({mapped})"

    out = _MD_IMAGE_LINK_RE.sub(_repl_md, text)
    out = _OBSIDIAN_IMAGE_EMBED_RE.sub(_repl_obs, out)
    return out


def _convert_candidate_to_markdown(cand: ImportCandidate) -> tuple[str, str]:
    """把单个文件字节流转换为 (title, markdown_content)。"""
    raw_title = (cand.stem or "").strip() or "未命名"
    ext = cand.ext.lower()

    if ext in (".md", ".markdown"):
        text, _enc = store.decode_markdown_bytes(cand.data)
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if cand.zip_asset_map or cand.zip_asset_by_name:
            text = _rewrite_zip_markdown_images(
                text,
                cand.zip_dir,
                cand.zip_asset_map or {},
                cand.zip_asset_by_name or {},
            )
        parsed = P.parse_markdown(text, f"{raw_title}.md")
        eff_title = str(parsed.get("title") or raw_title).strip() or raw_title
        return eff_title, text

    if ext == ".txt":
        text, _enc = store.decode_markdown_bytes(cand.data)
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text:
            return raw_title, f"# {raw_title}\n\n"
        if not re.match(r"^(?:---\n|#\s)", text):
            text = f"# {raw_title}\n\n{text}\n"
        else:
            text = text + "\n"
        return raw_title, text

    pages = ingest.extract_text(cand.source_name, cand.data)
    today_iso = config.logical_today().isoformat()
    fm: dict[str, Any] = {
        "title": raw_title,
        "source_file": ingest.safe_basename(cand.source_name),
        "imported_at": today_iso,
    }
    if not pages:
        body = f"# {raw_title}\n\n（未从原文件中提取到可编辑文本内容）\n"
        return raw_title, P.render_note(fm, body)

    if ext == ".pdf" and len(pages) > 1:
        parts = [f"# {raw_title}"]
        for pg in pages:
            pno = pg.get("page")
            txt = str(pg.get("text") or "").strip()
            if not txt:
                continue
            if pno:
                parts.append(f"## 第 {pno} 页\n\n{txt}")
            else:
                parts.append(txt)
        body = "\n\n".join(parts) + "\n"
        return raw_title, P.render_note(fm, body)

    joined = "\n\n".join(str(pg.get("text") or "").strip() for pg in pages if str(pg.get("text") or "").strip()).strip()
    if not re.match(r"^#\s", joined):
        body = f"# {raw_title}\n\n{joined}\n"
    else:
        body = joined + "\n"
    return raw_title, P.render_note(fm, body)


def _expand_zip_upload(
    zip_name: str,
    raw_bytes: bytes,
    *,
    preserve_structure: bool,
    remaining_files: int,
    remaining_bytes: int,
) -> tuple[list[ImportCandidate], list[dict[str, Any]], int]:
    """安全解压 ZIP 包为导入候选列表，返回 (candidates, errors, bytes_consumed)。"""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile:
        return [], [{"source": zip_name, "error_code": "ERR_INVALID_REQUEST", "params": {"reason": "invalid_zip"}}], 0

    candidates: list[ImportCandidate] = []
    errors: list[dict[str, Any]] = []
    consumed = 0
    asset_map: dict[str, str] = {}
    asset_by_name: dict[str, str] = {}
    saved_images = 0

    with zf:
        infos = zf.infolist()
        # Pass 1: 导入 ZIP 内的配图附件（静默忽略超限/无效项）
        for info in infos:
            if info.is_dir():
                continue
            member_path = _decode_zip_member_name(info).replace("\\", "/").lstrip("/")
            if _should_ignore_rel_path(member_path) or ".." in member_path.split("/"):
                continue
            ext = ingest.file_ext(member_path)
            if ext not in IMAGE_ASSET_EXTS:
                continue
            if saved_images >= MAX_ZIP_IMAGES or info.file_size > MAX_ASSET_BYTES:
                continue
            if consumed + info.file_size > remaining_bytes:
                continue
            try:
                with zf.open(info, "r") as fp:
                    img_raw = fp.read(MAX_ASSET_BYTES + 1)
            except (zipfile.BadZipFile, RuntimeError, OSError):
                continue
            if len(img_raw) > MAX_ASSET_BYTES:
                continue
            consumed += len(img_raw)
            url = _save_zip_image_asset(posixpath.basename(member_path), img_raw)
            if url:
                saved_images += 1
                norm_key = posixpath.normpath(member_path).lstrip("/").lower()
                asset_map[norm_key] = url
                asset_by_name.setdefault(posixpath.basename(norm_key), url)

        # Pass 2: 收集可导入文档条目
        for info in infos:
            if info.is_dir():
                continue
            member_path = _decode_zip_member_name(info).replace("\\", "/").lstrip("/")
            if ".." in member_path.split("/") or re.match(r"^[A-Za-z]:", member_path):
                errors.append({"source": member_path, "error_code": "ERR_VAULT_PATH_TRAVERSAL", "params": {"path": member_path}})
                continue
            if _should_ignore_rel_path(member_path):
                continue
            ext = ingest.file_ext(member_path)
            if ext in IMAGE_ASSET_EXTS:
                continue
            if ext not in ALL_DIRECT_IMPORT_EXTS:
                continue
            if len(candidates) >= remaining_files:
                errors.append({
                    "source": member_path,
                    "error_code": "ERR_INVALID_REQUEST",
                    "params": {"reason": f"max_batch_files_{MAX_BATCH_FILES}"},
                })
                break
            if info.file_size > ingest.MAX_BYTES or (consumed + info.file_size) > remaining_bytes:
                errors.append({
                    "source": member_path,
                    "error_code": "ERR_FILE_TOO_LARGE",
                    "params": {"max_mb": ingest.MAX_BYTES // (1024 * 1024)},
                })
                continue
            try:
                with zf.open(info, "r") as fp:
                    data = fp.read(ingest.MAX_BYTES + 1)
            except (zipfile.BadZipFile, RuntimeError, OSError):
                errors.append({"source": member_path, "error_code": "ERR_INVALID_REQUEST", "params": {"reason": "zip_read_failed"}})
                continue
            if len(data) > ingest.MAX_BYTES or (consumed + len(data)) > remaining_bytes:
                errors.append({
                    "source": member_path,
                    "error_code": "ERR_FILE_TOO_LARGE",
                    "params": {"max_mb": ingest.MAX_BYTES // (1024 * 1024)},
                })
                continue
            consumed += len(data)
            rel_dir = posixpath.dirname(member_path)
            sub_folder = _sanitize_sub_folder(rel_dir) if preserve_structure else ""
            stem = ingest.title_from_filename(member_path) or "未命名"
            candidates.append(
                ImportCandidate(
                    source_name=member_path,
                    sub_folder=sub_folder,
                    stem=stem,
                    ext=ext,
                    data=data,
                    zip_dir=rel_dir,
                    zip_asset_map=asset_map,
                    zip_asset_by_name=asset_by_name,
                )
            )

    if not candidates and not errors:
        errors.append({
            "source": zip_name,
            "error_code": "ERR_INGEST_FORMAT_UNSUPPORTED",
            "params": {"ext": ZIP_IMPORT_EXT, "supported": " ".join(sorted(NOTE_IMPORT_EXTS))},
        })
    return candidates, errors, consumed


def import_uploaded_items(
    items: list[tuple[str, str, bytes]],
    *,
    target_folder: str = "",
    preserve_structure: bool = True,
    conflict: str = "rename",
    defer_relink: bool = False,
) -> dict[str, Any]:
    """批量导入本地文件到 vault 笔记库。

    参数 ``items`` 为 ``[(filename, rel_path, raw_bytes), ...]``。
    返回 ``{ok, imported, skipped, errors, count, folders}``。
    """
    if conflict not in ("rename", "skip", "overwrite"):
        raise DomainValueError("ERR_INVALID_REQUEST", params={"reason": "invalid_conflict_policy"})
    base_folder = _sanitize_rel_folder(target_folder)

    candidates: list[ImportCandidate] = []
    errors: list[dict[str, Any]] = []
    total_bytes = 0
    folder_asset_map: dict[str, str] = {}
    folder_asset_by_name: dict[str, str] = {}
    saved_folder_images = 0

    # Pass 0: 先落库文件夹批量上传附带的本地图片资源，供后续 Markdown 相对路径 / ![[img.png]] 改写
    for raw_name, raw_rel, raw_bytes in items:
        rel_clean = str(raw_rel or raw_name or "").replace("\\", "/").strip("/")
        base_name = ingest.safe_basename(raw_name or rel_clean)
        if not base_name or _should_ignore_rel_path(rel_clean or base_name):
            continue
        ext = ingest.file_ext(base_name)
        if ext not in IMAGE_ASSET_EXTS:
            continue
        if saved_folder_images >= MAX_ZIP_IMAGES or len(raw_bytes) > MAX_ASSET_BYTES:
            continue
        if total_bytes + len(raw_bytes) > MAX_BATCH_BYTES:
            continue
        url = _save_zip_image_asset(base_name, raw_bytes)
        if url:
            saved_folder_images += 1
            total_bytes += len(raw_bytes)
            norm_key = posixpath.normpath(rel_clean or base_name).lstrip("/").lower()
            folder_asset_map[norm_key] = url
            folder_asset_by_name.setdefault(posixpath.basename(norm_key), url)

    for raw_name, raw_rel, raw_bytes in items:
        rel_clean = str(raw_rel or raw_name or "").replace("\\", "/").strip("/")
        base_name = ingest.safe_basename(raw_name or rel_clean)
        if not base_name:
            continue
        if _should_ignore_rel_path(rel_clean or base_name):
            continue
        ext = ingest.file_ext(base_name)
        if ext in IMAGE_ASSET_EXTS:
            continue
        if len(raw_bytes) > ingest.MAX_BYTES:
            errors.append({
                "source": rel_clean or base_name,
                "error_code": "ERR_FILE_TOO_LARGE",
                "params": {"max_mb": ingest.MAX_BYTES // (1024 * 1024)},
            })
            continue
        if ext == ZIP_IMPORT_EXT:
            zip_cands, zip_errs, used = _expand_zip_upload(
                base_name,
                raw_bytes,
                preserve_structure=preserve_structure,
                remaining_files=max(0, MAX_BATCH_FILES - len(candidates)),
                remaining_bytes=max(0, MAX_BATCH_BYTES - total_bytes),
            )
            candidates.extend(zip_cands)
            errors.extend(zip_errs)
            total_bytes += used
            continue
        if ext not in ALL_DIRECT_IMPORT_EXTS:
            errors.append({
                "source": rel_clean or base_name,
                "error_code": "ERR_INGEST_FORMAT_UNSUPPORTED",
                "params": {"ext": ext or "(none)", "supported": " ".join(sorted(ALL_DIRECT_IMPORT_EXTS | {ZIP_IMPORT_EXT}))},
            })
            continue
        if len(candidates) >= MAX_BATCH_FILES:
            errors.append({
                "source": rel_clean or base_name,
                "error_code": "ERR_INVALID_REQUEST",
                "params": {"reason": f"max_batch_files_{MAX_BATCH_FILES}"},
            })
            continue
        if total_bytes + len(raw_bytes) > MAX_BATCH_BYTES:
            errors.append({
                "source": rel_clean or base_name,
                "error_code": "ERR_FILE_TOO_LARGE",
                "params": {"max_mb": MAX_BATCH_BYTES // (1024 * 1024)},
            })
            continue
        total_bytes += len(raw_bytes)
        rel_dir = posixpath.dirname(rel_clean) if "/" in rel_clean else ""
        sub_folder = _sanitize_sub_folder(rel_dir) if preserve_structure else ""
        stem = ingest.title_from_filename(base_name) or "未命名"
        candidates.append(
            ImportCandidate(
                source_name=rel_clean or base_name,
                sub_folder=sub_folder,
                stem=stem,
                ext=ext,
                data=raw_bytes,
                zip_dir=rel_dir,
                zip_asset_map=folder_asset_map or None,
                zip_asset_by_name=folder_asset_by_name or None,
            )
        )

    imported: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    wrote_markdown = False

    for cand in candidates:
        try:
            folder_parts = [p for p in (base_folder, cand.sub_folder) if p]
            combined_folder = store._norm_rel("/".join(folder_parts), allow_empty=True) if folder_parts else ""

            # Obsidian .canvas 原生画布导入
            if cand.ext.lower() == CANVAS_IMPORT_EXT:
                canvas_text, _enc = store.decode_markdown_bytes(cand.data)
                canvas_obj = json.loads(canvas_text or "{}")
                if not isinstance(canvas_obj, dict):
                    raise DomainValueError("ERR_INVALID_REQUEST", params={"reason": "invalid_canvas_json"})
                safe_stem = store.sanitize_filename(cand.stem or "画布")
                base_rel = f"{combined_folder}/{safe_stem}" if combined_folder else safe_stem
                target_rel = store._norm_rel(base_rel + store.CANVAS_EXT, store.CANVAS_EXT)
                existed = store._abs(target_rel).exists()
                action = "created"
                if existed:
                    if conflict == "skip":
                        skipped.append({"source": cand.source_name, "path": target_rel, "reason": "exists"})
                        continue
                    if conflict == "overwrite":
                        action = "overwritten"
                    else:
                        n = 1
                        while store._abs(target_rel).exists():
                            target_rel = store._norm_rel(f"{base_rel} {n}{store.CANVAS_EXT}", store.CANVAS_EXT)
                            n += 1
                        action = "renamed"
                store.write_canvas(target_rel, canvas_obj)
                imported.append({
                    "path": target_rel,
                    "title": safe_stem,
                    "source": cand.source_name,
                    "action": action,
                    "kind": "canvas",
                    "bytes": len(cand.data),
                })
                continue

            eff_title, md_content = _convert_candidate_to_markdown(cand)
            safe_stem = store.sanitize_filename(cand.stem or eff_title)
            base_rel = f"{combined_folder}/{safe_stem}" if combined_folder else safe_stem
            target_rel = store._norm_rel(base_rel + store.NOTE_EXT, store.NOTE_EXT)

            existed = store._exists_ci(target_rel)
            action = "created"
            if existed:
                canon_existing = store._canonical(target_rel)
                if conflict == "skip":
                    skipped.append({
                        "source": cand.source_name,
                        "path": canon_existing,
                        "reason": "exists",
                    })
                    continue
                if conflict == "overwrite":
                    action = "overwritten"
                else:
                    # 逐字节完全相同时直接判定为同一份笔记并跳过，避免重复导入刷出大量 "xxx 1.md" 冗余副本
                    same_bytes = False
                    try:
                        existing_bytes = store._abs(canon_existing).read_bytes()
                        if existing_bytes == md_content.encode("utf-8"):
                            same_bytes = True
                    except OSError as exc:
                        log.debug("Import identical-byte check skipped for %s: %s", canon_existing, exc)
                    if same_bytes:
                        skipped.append({
                            "source": cand.source_name,
                            "path": canon_existing,
                            "reason": "identical",
                        })
                        continue
                    n = 1
                    while store._exists_ci(target_rel):
                        target_rel = store._norm_rel(f"{base_rel} {n}{store.NOTE_EXT}", store.NOTE_EXT)
                        n += 1
                    action = "renamed"

            note = store.write_note(target_rel, md_content, origin="user", relink=False)
            wrote_markdown = True
            imported.append({
                "path": note["path"],
                "title": note.get("title") or eff_title,
                "source": cand.source_name,
                "action": action,
                "kind": "note",
                "bytes": len(md_content.encode("utf-8")),
            })
        except AppError as e:
            errors.append({
                "source": cand.source_name,
                "error_code": e.error_code,
                "params": dict(e.params),
            })
        except ValueError as e:
            errors.append({
                "source": cand.source_name,
                "error_code": "ERR_INVALID_REQUEST",
                "params": {"reason": str(e)},
            })

    if wrote_markdown and not defer_relink:
        store._relink(None)
    if imported:
        store._invalidate_ctx_cache()

    return {
        "ok": True,
        "imported": imported,
        "skipped": skipped,
        "errors": errors,
        "count": len(imported),
        "folders": store.list_folders(),
    }
