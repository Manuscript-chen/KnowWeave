"""权威科普事例实图检索与本机缓存引擎（Wikimedia Commons + 中/英文 Wikipedia）。

安全与隐私契约：
- 入口强制检查 `net_guard.get_privacy_flags()["airgapped"]`，纯断网模式零网络请求立即回退；
- 仅放行 4 个白名单 HTTPS 域名（commons.wikimedia.org / upload.wikimedia.org / zh.wikipedia.org / en.wikipedia.org）；
- 全部出网请求经 `httpx.AsyncClient(follow_redirects=False)` + `net_guard.safe_request(...)` 逐跳防 SSRF；
- 强制核验响应 MIME 与文件魔数（jpeg/png/webp/svg+xml）、单图 <= 6 MB、SVG 零脚本/外联；
- 以内容 SHA-256 前 32 位落盘 `config.data_dir() / "visual_cache"` 并执行 200 文件 LRU 自动清理与 7 天查询缓存。
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from .. import config, net_guard

log = logging.getLogger("kw.harness.visual_examples")

_ALLOWED_HOSTS: frozenset[str] = frozenset({
    "commons.wikimedia.org",
    "upload.wikimedia.org",
    "zh.wikipedia.org",
    "en.wikipedia.org",
})
_ALLOWED_MIME_EXT: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
}
_MAX_IMAGE_BYTES = 6 * 1024 * 1024
_MIN_IMAGE_BYTES = 128
_MAX_CACHE_FILES = 200
_QUERY_CACHE_TTL_S = 7 * 86400
_QUERY_CACHE_MAX_ENTRIES = 256
_USER_AGENT = "KnowWeave/0.4 (Local AI Study Workbench; https://github.com/knowweave)"
_BING_WATERMARK_HOSTS: tuple[str, ...] = (
    "istockphoto.com",
    "shutterstock.com",
    "gettyimages.com",
    "dreamstime.com",
    "alamy.com",
    "123rf.com",
    "depositphotos.com",
    "vcg.com",
    "58pic.com",
    "nipic.com",
    "699pic.com",
    "veer.com",
    "huaban.com",
    "ibaotu.com",
    "tukuppt.com",
)
_BING_M_ATTR_RE = re.compile(r'\bm="([^"]+)"|\bm=\'([^\']+)\'')

_VALID_CACHE_ID_RE = re.compile(r"^[a-f0-9]{16,64}$")
_JUNK_FILENAME_RE = re.compile(
    r"(?:flag_of|coat_of_arms|logo|icon|symbol|stub|disambig|commons[-_]logo|wiki(?:pedia|media)?[-_]logo|ambox|"
    r"edit-clear|question_book|blank_map|signature|pictogram|crystal_clear|nuvola)",
    re.I,
)
_EXPLICIT_FLAG_QUERY_RE = re.compile(r"国旗|旗帜|徽章|校徽|国徽|标志|logo|flag|coat\s+of\s+arms|emblem", re.I)
_DANGEROUS_SVG_RE = re.compile(r"<\s*script\b|javascript\s*:|<\s*foreignObject\b|\bon[a-z]+\s*=", re.I)
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def visual_cache_dir() -> Path:
    d = config.data_dir() / "visual_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def is_allowed_visual_url(url: str) -> bool:
    """仅放行白名单 4 域名的 HTTPS 地址。"""
    try:
        p = urlparse(str(url or "").strip())
    except ValueError:
        return False
    host = (p.hostname or "").strip().lower().rstrip(".")
    return p.scheme == "https" and host in _ALLOWED_HOSTS


def _is_safe_https_url(url: str) -> bool:
    """校验国内兜底图片链接必须为合法 HTTPS 地址（私网/环回 SSRF 拦截由 net_guard.safe_request 逐跳强制执行）。"""
    try:
        p = urlparse(str(url or "").strip())
    except ValueError:
        return False
    host = (p.hostname or "").strip().lower().rstrip(".")
    return p.scheme == "https" and bool(host) and "." in host


def _is_watermark_host(url: str) -> bool:
    try:
        host = (urlparse(str(url or "").strip()).hostname or "").lower().rstrip(".")
    except ValueError:
        return True
    return any(host == wm or host.endswith("." + wm) for wm in _BING_WATERMARK_HOSTS)


def _clean_html_text(raw: Any, max_len: int = 180) -> str:
    txt = _HTML_TAG_RE.sub(" ", str(raw or ""))
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:max_len]


def _detect_safe_image_mime(data: bytes, header_mime: str = "") -> str | None:
    """结合文件魔数与响应头核验允许的 4 种图片类型，并对 SVG 做脚本/事件安全扫描。"""
    if not data or len(data) < _MIN_IMAGE_BYTES or len(data) > _MAX_IMAGE_BYTES:
        return None
    norm_hdr = str(header_mime or "").split(";", 1)[0].strip().lower()
    if norm_hdr == "image/jpg":
        norm_hdr = "image/jpeg"

    magic_mime: str | None = None
    if data[:3] == b"\xff\xd8\xff":
        magic_mime = "image/jpeg"
    elif data[:8] == b"\x89PNG\r\n\x1a\n":
        magic_mime = "image/png"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        magic_mime = "image/webp"
    else:
        head_txt = data[:1024].decode("utf-8", errors="ignore").lstrip()
        if "<svg" in head_txt.lower():
            full_txt = data.decode("utf-8", errors="ignore")
            if _DANGEROUS_SVG_RE.search(full_txt):
                log.warning("Blocked unsafe SVG containing script/event/foreignObject")
                return None
            magic_mime = "image/svg+xml"

    if magic_mime not in _ALLOWED_MIME_EXT:
        return None
    if norm_hdr and norm_hdr in _ALLOWED_MIME_EXT and norm_hdr != magic_mime:
        return None
    return magic_mime


def _is_good_candidate(
    title: str,
    image_url: str,
    width: int,
    height: int,
    *,
    allow_flag: bool = False,
) -> bool:
    if not image_url or not is_allowed_visual_url(image_url):
        return False
    if not allow_flag:
        fname_seg = urlparse(image_url).path.rsplit("/", 1)[-1]
        if _JUNK_FILENAME_RE.search(title or "") or _JUNK_FILENAME_RE.search(fname_seg):
            return False
    path_low = urlparse(image_url).path.lower()
    is_svg = path_low.endswith(".svg") or ".svg/" in path_low
    min_w = 160 if is_svg else 220
    min_h = 110 if is_svg else 160
    min_aspect = 0.18 if is_svg else 0.22
    max_aspect = 5.5 if is_svg else 4.5
    if width and width < min_w:
        return False
    if height and height < min_h:
        return False
    if width > 0 and height > 0:
        aspect = width / float(height)
        if aspect > max_aspect or aspect < min_aspect:
            return False
    return True


_EN_GENERIC_VISUAL_MODIFIERS_RE = re.compile(
    r"\b(?:schematic|schematics|circuit|circuits|diagram|diagrams|"
    r"second[\s-]*order|first[\s-]*order|third[\s-]*order|"
    r"low[\s-]*pass|high[\s-]*pass|band[\s-]*pass|band[\s-]*stop|"
    r"active|passive|filter|filters|waveform|waveforms|"
    r"illustration|illustrations|example|examples|principle|working|"
    r"structure|architecture|tutorial|overview|graph|plot|chart|photo|image|picture)\b",
    re.I,
)
_EN_CIRCUIT_HINT_RE = re.compile(
    r"\b(?:schematic|circuit|filter|op[\s-]*amp|amplifier|oscillator|rectifier|converter|bridge|topology)\b",
    re.I,
)
_ZH_GENERIC_VISUAL_MODIFIERS_RE = re.compile(
    r"工作原理|工作过程|电路原理图|电路图|原理图|示意图|结构图|流程图|波形图|拓扑图|示例图|图解|"
    r"二阶|一阶|三阶|有源|无源|低通|高通|带通|滤波器"
)


def _generate_fallback_queries(en_term: str, raw_q: str) -> list[str]:
    """长专业查询自动缩词器：剥离泛修饰词并生成 2–3 级高命中核心短词，解决长短语在百科零命中问题。"""
    originals = {s.strip().casefold() for s in (en_term, raw_q) if s and s.strip()}
    out: list[str] = []
    seen: set[str] = set(originals)

    def _add(cand: str) -> None:
        c = re.sub(r"\s+", " ", str(cand or "")).strip(" ,;:-_/()（）")
        if len(c) < 2:
            return
        k = c.casefold()
        if k in seen:
            return
        seen.add(k)
        out.append(c)

    if en_term:
        stripped_en = _EN_GENERIC_VISUAL_MODIFIERS_RE.sub(" ", en_term)
        stripped_en = re.sub(r"\s+", " ", stripped_en).strip(" ,;:-_/")
        en_tokens = [t for t in stripped_en.split() if len(t) >= 2]
        if en_tokens:
            core_en = " ".join(en_tokens[:3])
            if _EN_CIRCUIT_HINT_RE.search(en_term) and "topology" not in core_en.lower() and len(en_tokens) <= 2:
                _add(f"{core_en} topology")
            _add(core_en)
            if len(en_tokens) > 2:
                _add(" ".join(en_tokens[:2]))
        else:
            raw_tokens = [t for t in re.split(r"\s+", en_term) if len(t) >= 2]
            if len(raw_tokens) > 2:
                _add(" ".join(raw_tokens[:2]))

    if raw_q and raw_q.strip().casefold() != (en_term or "").strip().casefold():
        stripped_zh = _ZH_GENERIC_VISUAL_MODIFIERS_RE.sub(" ", raw_q)
        stripped_zh = re.sub(r"\s+", " ", stripped_zh).strip(" ,;:-_/()（）")
        if stripped_zh:
            _add(stripped_zh)

    return out[:3]


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, target)


def _lru_prune_cache(cache_dir: Path, max_files: int = _MAX_CACHE_FILES) -> None:
    try:
        meta_files = [
            p for p in cache_dir.iterdir()
            if p.is_file() and p.suffix == ".json" and p.name != "_queries.json" and _VALID_CACHE_ID_RE.fullmatch(p.stem)
        ]
        if len(meta_files) <= max_files:
            return
        meta_files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for old_meta in meta_files[max_files:]:
            ext = ""
            try:
                info = json.loads(old_meta.read_text(encoding="utf-8"))
                ext = str(info.get("ext") or "")
            except (OSError, ValueError):
                log.debug("Failed reading visual cache meta before LRU eviction: %s", old_meta)
            try:
                old_meta.unlink(missing_ok=True)
            except OSError:
                log.debug("Failed unlinking evicted visual meta %s", old_meta)
            if ext and ext in _ALLOWED_MIME_EXT.values():
                img_p = cache_dir / f"{old_meta.stem}{ext}"
                try:
                    img_p.unlink(missing_ok=True)
                except OSError:
                    log.debug("Failed unlinking evicted visual image %s", img_p)
            else:
                for cand_ext in _ALLOWED_MIME_EXT.values():
                    try:
                        (cache_dir / f"{old_meta.stem}{cand_ext}").unlink(missing_ok=True)
                    except OSError:
                        log.debug("Failed unlinking evicted visual image variant %s%s", old_meta.stem, cand_ext)
    except OSError:
        log.debug("LRU prune skipped on visual_cache", exc_info=True)


def _load_query_cache(cache_dir: Path) -> dict[str, Any]:
    qpath = cache_dir / "_queries.json"
    if not qpath.is_file():
        return {}
    try:
        data = json.loads(qpath.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        log.debug("Failed loading visual query cache", exc_info=True)
        return {}


def _save_query_cache(cache_dir: Path, store_map: dict[str, Any]) -> None:
    if len(store_map) > _QUERY_CACHE_MAX_ENTRIES:
        ordered = sorted(store_map.items(), key=lambda kv: float((kv[1] or {}).get("ts") or 0), reverse=True)
        store_map = dict(ordered[:_QUERY_CACHE_MAX_ENTRIES])
    try:
        raw = json.dumps(store_map, ensure_ascii=False).encode("utf-8")
        _atomic_write_bytes(cache_dir / "_queries.json", raw)
    except OSError:
        log.debug("Failed saving visual query cache", exc_info=True)


def resolve_cached_visual(cache_id: str) -> tuple[Path, str] | None:
    """安全解析已缓存图片的磁盘路径与 MIME（不合法返回 None）。"""
    cid = str(cache_id or "").strip()
    if not _VALID_CACHE_ID_RE.fullmatch(cid):
        return None
    cache_dir = (config.data_dir() / "visual_cache").resolve()
    if not cache_dir.is_dir():
        return None
    meta_path = (cache_dir / f"{cid}.json").resolve()
    if meta_path.parent != cache_dir or not meta_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.debug("Corrupted visual cache metadata for %s", cid)
        return None
    mime = str(meta.get("mime") or "").strip().lower()
    ext = _ALLOWED_MIME_EXT.get(mime)
    if not ext:
        return None
    img_path = (cache_dir / f"{cid}{ext}").resolve()
    if img_path.parent != cache_dir or not img_path.is_file():
        return None
    return img_path, mime


async def _fetch_wikipedia_candidates(
    client: httpx.AsyncClient,
    host: str,
    query: str,
    *,
    allow_flag: bool,
) -> list[dict[str, Any]]:
    url = f"https://{host}/w/api.php"
    if not is_allowed_visual_url(url):
        return []
    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": query,
        "gsrlimit": "5",
        "prop": "pageimages|info",
        "piprop": "thumbnail|original",
        "pithumbsize": "960",
        "inprop": "url",
        "format": "json",
    }
    try:
        resp = await net_guard.safe_request(
            client,
            "GET",
            url,
            params=params,
            allow_lan=False,
            allow_loopback=False,
            max_redirects=3,
            check_airgapped=True,
        )
    except (net_guard.AirgappedBlockedError, net_guard.UnsafeOutboundUrlError, httpx.HTTPError) as exc:
        log.debug("Wikipedia search failed on %s for %r: %s", host, query, exc)
        return []
    if resp.status_code != 200:
        return []
    try:
        data = resp.json()
    except ValueError:
        return []
    pages = (data.get("query") or {}).get("pages") or {}
    if not isinstance(pages, dict):
        return []
    out: list[dict[str, Any]] = []
    ordered_pages = sorted(pages.values(), key=lambda p: int((p or {}).get("index") or 999))
    for pg in ordered_pages:
        if not isinstance(pg, dict):
            continue
        title = str(pg.get("title") or "").strip()
        thumb = pg.get("thumbnail") if isinstance(pg.get("thumbnail"), dict) else {}
        orig = pg.get("original") if isinstance(pg.get("original"), dict) else {}
        img_url = str(thumb.get("source") or orig.get("source") or "").strip()
        w = int(thumb.get("width") or orig.get("width") or 0)
        h = int(thumb.get("height") or orig.get("height") or 0)
        if not _is_good_candidate(title, img_url, w, h, allow_flag=allow_flag):
            continue
        src_url = str(pg.get("fullurl") or f"https://{host}/wiki/{title.replace(' ', '_')}").strip()
        if not is_allowed_visual_url(src_url):
            src_url = f"https://{host}/"
        src_label = "维基百科（中文）" if host.startswith("zh.") else "Wikipedia"
        out.append({
            "image_url": img_url,
            "title": title[:80],
            "caption": f"{title}（{src_label} 示例图）",
            "source": src_label,
            "source_url": src_url,
            "license": "CC BY-SA / Public Domain",
            "width": w,
            "height": h,
        })
    return out


async def _fetch_commons_candidates(
    client: httpx.AsyncClient,
    query: str,
    *,
    allow_flag: bool,
) -> list[dict[str, Any]]:
    url = "https://commons.wikimedia.org/w/api.php"
    params = {
        "action": "query",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": query,
        "gsrlimit": "8",
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": "1024",
        "format": "json",
    }
    try:
        resp = await net_guard.safe_request(
            client,
            "GET",
            url,
            params=params,
            allow_lan=False,
            allow_loopback=False,
            max_redirects=3,
            check_airgapped=True,
        )
    except (net_guard.AirgappedBlockedError, net_guard.UnsafeOutboundUrlError, httpx.HTTPError) as exc:
        log.debug("Wikimedia Commons search failed for %r: %s", query, exc)
        return []
    if resp.status_code != 200:
        return []
    try:
        data = resp.json()
    except ValueError:
        return []
    pages = (data.get("query") or {}).get("pages") or {}
    if not isinstance(pages, dict):
        return []
    out: list[dict[str, Any]] = []
    ordered_pages = sorted(pages.values(), key=lambda p: int((p or {}).get("index") or 999))
    for pg in ordered_pages:
        if not isinstance(pg, dict):
            continue
        raw_title = str(pg.get("title") or "").strip()
        clean_title = re.sub(r"^File:", "", raw_title, flags=re.I)
        clean_title = re.sub(r"\.[a-zA-Z0-9]{2,5}$", "", clean_title).replace("_", " ").strip()
        ii_list = pg.get("imageinfo")
        if not isinstance(ii_list, list) or not ii_list or not isinstance(ii_list[0], dict):
            continue
        ii = ii_list[0]
        mime = str(ii.get("mime") or "").lower()
        if mime not in _ALLOWED_MIME_EXT and mime != "image/jpg":
            continue
        # 优先取 thumburl（960-1024px 安全光栅缩略图，自动把复杂 SVG 渲染为 PNG）
        img_url = str(ii.get("thumburl") or ii.get("url") or "").strip()
        w = int(ii.get("thumbwidth") or ii.get("width") or 0)
        h = int(ii.get("thumbheight") or ii.get("height") or 0)
        if not _is_good_candidate(raw_title, img_url, w, h, allow_flag=allow_flag):
            continue
        extmeta = ii.get("extmetadata") if isinstance(ii.get("extmetadata"), dict) else {}
        desc_obj = extmeta.get("ImageDescription") if isinstance(extmeta.get("ImageDescription"), dict) else {}
        lic_obj = extmeta.get("LicenseShortName") if isinstance(extmeta.get("LicenseShortName"), dict) else {}
        caption = _clean_html_text(desc_obj.get("value"), 160) or clean_title
        lic = _clean_html_text(lic_obj.get("value"), 48) or "Wikimedia Commons"
        src_url = str(ii.get("descriptionurl") or f"https://commons.wikimedia.org/wiki/{raw_title.replace(' ', '_')}").strip()
        if not is_allowed_visual_url(src_url):
            src_url = "https://commons.wikimedia.org/"
        out.append({
            "image_url": img_url,
            "title": (clean_title or raw_title)[:80],
            "caption": caption,
            "source": f"Wikimedia Commons ({lic})" if lic and lic != "Wikimedia Commons" else "Wikimedia Commons",
            "source_url": src_url,
            "license": lic,
            "width": w,
            "height": h,
        })
    return out


async def _fetch_bing_cn_candidates(
    client: httpx.AsyncClient,
    query: str,
    limit: int = 6,
    *,
    allow_flag: bool = False,
) -> list[dict[str, Any]]:
    """国内直连图片检索兜底（仅在 Wikimedia/Wikipedia 主源 0 命中或不可达时触发，严格经 net_guard 防 SSRF 与纯断网拦截）。"""
    q = str(query or "").strip()
    if not q:
        return []
    url = "https://cn.bing.com/images/async"
    params = {
        "q": q,
        "first": "1",
        "count": "12",
        "adlt": "strict",
        "qft": "+filterui:imagesize-medium",
    }
    try:
        resp = await net_guard.safe_request(
            client,
            "GET",
            url,
            params=params,
            allow_lan=False,
            allow_loopback=False,
            max_redirects=3,
            check_airgapped=True,
        )
    except (net_guard.AirgappedBlockedError, net_guard.UnsafeOutboundUrlError, httpx.HTTPError) as exc:
        log.debug("Bing CN fallback image search failed for %r: %s", q, exc)
        return []
    if resp.status_code != 200:
        return []
    body = resp.text if hasattr(resp, "text") else (resp.content or b"").decode("utf-8", errors="ignore")
    if not body:
        return []

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in _BING_M_ATTR_RE.finditer(body):
        raw_m = match.group(1) or match.group(2) or ""
        if "murl" not in raw_m:
            continue
        try:
            obj = json.loads(html.unescape(raw_m))
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        murl = str(obj.get("murl") or "").strip()
        if not murl or murl in seen or not _is_safe_https_url(murl) or _is_watermark_host(murl):
            continue
        purl = str(obj.get("purl") or "").strip()
        if purl and _is_watermark_host(purl):
            continue
        title = _clean_html_text(obj.get("t") or obj.get("desc") or q, 80) or q[:80]
        if not allow_flag:
            fname_seg = urlparse(murl).path.rsplit("/", 1)[-1]
            if _JUNK_FILENAME_RE.search(title) or _JUNK_FILENAME_RE.search(fname_seg):
                continue
        try:
            w = int(obj.get("w") or 0)
            h = int(obj.get("h") or 0)
        except (TypeError, ValueError):
            w, h = 0, 0
        if (w > 0 and w < 220) or (h > 0 and h < 160):
            continue
        if w > 0 and h > 0:
            aspect = w / float(h)
            if aspect > 4.5 or aspect < 0.22:
                continue
        safe_purl = purl if _is_safe_https_url(purl) else "https://cn.bing.com/images"
        src_host = (urlparse(safe_purl).hostname or "cn.bing.com").lower()
        seen.add(murl)
        out.append({
            "image_url": murl,
            "title": title,
            "caption": f"{title}（科普示例图）",
            "source": f"科普图源 ({src_host})",
            "source_url": safe_purl,
            "license": "公开网络示例图",
            "width": w,
            "height": h,
            "require_wikimedia_host": False,
        })
        if len(out) >= max(1, int(limit or 6)):
            break
    return out


async def _download_and_cache_image(
    client: httpx.AsyncClient,
    cand: dict[str, Any],
    cache_dir: Path,
) -> dict[str, Any] | None:
    img_url = str(cand.get("image_url") or "").strip()
    require_wm = bool(cand.get("require_wikimedia_host", True))
    if require_wm:
        if not is_allowed_visual_url(img_url):
            return None
    elif not _is_safe_https_url(img_url) or _is_watermark_host(img_url):
        return None
    try:
        resp = await net_guard.safe_request(
            client,
            "GET",
            img_url,
            allow_lan=False,
            allow_loopback=False,
            max_redirects=3,
            check_airgapped=True,
        )
    except (net_guard.AirgappedBlockedError, net_guard.UnsafeOutboundUrlError, httpx.HTTPError) as exc:
        log.debug("Failed downloading visual example %s: %s", img_url, exc)
        return None
    if resp.status_code != 200:
        return None
    final_url = str(getattr(resp, "url", img_url) or img_url)
    if require_wm:
        if not is_allowed_visual_url(final_url):
            log.warning("Blocked visual redirect outside allowlist: %s", final_url)
            return None
    elif not _is_safe_https_url(final_url):
        log.warning("Blocked non-HTTPS visual redirect: %s", final_url)
        return None
    cl_hdr = resp.headers.get("content-length") if hasattr(resp, "headers") else None
    if cl_hdr:
        try:
            if int(cl_hdr) > _MAX_IMAGE_BYTES:
                return None
        except ValueError:
            log.debug("Ignoring non-integer Content-Length header %r", cl_hdr)
    raw_bytes = resp.content or b""
    hdr_mime = resp.headers.get("content-type", "") if hasattr(resp, "headers") else ""
    safe_mime = _detect_safe_image_mime(raw_bytes, hdr_mime)
    if not safe_mime:
        return None
    ext = _ALLOWED_MIME_EXT[safe_mime]
    cache_id = hashlib.sha256(raw_bytes).hexdigest()[:32]
    img_path = cache_dir / f"{cache_id}{ext}"
    meta_path = cache_dir / f"{cache_id}.json"
    meta_obj = {
        "cache_id": cache_id,
        "mime": safe_mime,
        "ext": ext,
        "title": str(cand.get("title") or "")[:80],
        "caption": str(cand.get("caption") or "")[:200],
        "source": str(cand.get("source") or "Wikimedia")[:80],
        "source_url": str(cand.get("source_url") or "")[:300],
        "license": str(cand.get("license") or "")[:64],
        "width": int(cand.get("width") or 0),
        "height": int(cand.get("height") or 0),
        "created": int(time.time()),
    }
    try:
        if not img_path.is_file():
            _atomic_write_bytes(img_path, raw_bytes)
        _atomic_write_bytes(meta_path, json.dumps(meta_obj, ensure_ascii=False).encode("utf-8"))
        _lru_prune_cache(cache_dir)
    except OSError:
        log.warning("Failed writing visual cache item %s", cache_id, exc_info=True)
        return None
    return {
        "cache_id": cache_id,
        "url": f"/api/media/visual-cache/{cache_id}",
        "title": meta_obj["title"],
        "caption": meta_obj["caption"],
        "source": meta_obj["source"],
        "source_url": meta_obj["source_url"],
        "license": meta_obj["license"],
        "width": meta_obj["width"],
        "height": meta_obj["height"],
        "mime": safe_mime,
    }


async def search_visual_examples(
    query: str,
    *,
    en_query: str = "",
    limit: int = 2,
) -> dict[str, Any]:
    """检索权威科普示例图并下载缓存至本机 visual_cache，返回本机安全相对路径 `/api/media/visual-cache/<id>`。"""
    q_norm = re.sub(r"\s+", " ", str(query or "")).strip()[:120]
    en_norm = re.sub(r"\s+", " ", str(en_query or "")).strip()[:120]
    lim = max(1, min(3, int(limit or 2)))
    if not q_norm and not en_norm:
        return {
            "ok": False,
            "offline": False,
            "items": [],
            "fallback_hint": "未提供检索词，请直接用 plot / stepboard / mermaid 直观展示。",
        }

    # 隐私门禁优先：纯断网模式零网络请求立即平滑回退
    if bool(net_guard.get_privacy_flags().get("airgapped")):
        return {
            "ok": False,
            "offline": True,
            "items": [],
            "fallback_hint": "当前已开启纯断网模式，无法检索线上示例图片，请改用 plot / stepboard / mermaid 直观展示。",
        }

    cache_dir = visual_cache_dir()
    q_key = hashlib.sha256(f"{q_norm.lower()}|{en_norm.lower()}|{lim}".encode("utf-8")).hexdigest()[:24]
    q_cache = _load_query_cache(cache_dir)
    hit = q_cache.get(q_key)
    now_ts = time.time()
    if isinstance(hit, dict) and (now_ts - float(hit.get("ts") or 0)) < _QUERY_CACHE_TTL_S:
        cached_items = hit.get("items") or []
        valid_cached = [
            it for it in cached_items
            if isinstance(it, dict) and resolve_cached_visual(str(it.get("cache_id") or "")) is not None
        ]
        if valid_cached:
            return {"ok": True, "offline": False, "cached": True, "items": valid_cached[:lim], "fallback_hint": ""}

    allow_flag = bool(_EXPLICIT_FLAG_QUERY_RE.search(f"{q_norm} {en_norm}"))
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", q_norm))
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    def _extend_unique(new_cands: list[dict[str, Any]]) -> None:
        for c in new_cands:
            u = str(c.get("image_url") or "")
            if u and u not in seen_urls:
                seen_urls.add(u)
                candidates.append(c)

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(12.0, connect=5.0),
        follow_redirects=False,
        headers={"User-Agent": _USER_AGENT},
    ) as client:
        if has_cjk and q_norm:
            _extend_unique(await _fetch_wikipedia_candidates(client, "zh.wikipedia.org", q_norm, allow_flag=allow_flag))
        en_term = en_norm or (q_norm if not has_cjk else "")
        if en_term and len(candidates) < lim * 2:
            _extend_unique(await _fetch_wikipedia_candidates(client, "en.wikipedia.org", en_term, allow_flag=allow_flag))
        commons_term = en_norm or q_norm
        if commons_term and len(candidates) < lim * 3:
            _extend_unique(await _fetch_commons_candidates(client, commons_term, allow_flag=allow_flag))

        # 长专业短语首次未命中时自动缩词逐级重试（严格限额 <= 4 次额外请求控制延迟）
        fallback_queries = _generate_fallback_queries(en_term, q_norm)
        if not candidates and fallback_queries:
            fb_reqs = 0
            for fb_q in fallback_queries:
                if fb_reqs >= 4 or len(candidates) >= lim * 2:
                    break
                if re.search(r"[\u4e00-\u9fff]", fb_q):
                    _extend_unique(await _fetch_wikipedia_candidates(client, "zh.wikipedia.org", fb_q, allow_flag=allow_flag))
                    fb_reqs += 1
                else:
                    _extend_unique(await _fetch_wikipedia_candidates(client, "en.wikipedia.org", fb_q, allow_flag=allow_flag))
                    fb_reqs += 1
                    if len(candidates) < lim and fb_reqs < 4:
                        _extend_unique(await _fetch_commons_candidates(client, fb_q, allow_flag=allow_flag))
                        fb_reqs += 1

        items: list[dict[str, Any]] = []
        seen_cids: set[str] = set()
        for cand in candidates[: max(6, lim * 3)]:
            saved = await _download_and_cache_image(client, cand, cache_dir)
            if not saved or saved["cache_id"] in seen_cids:
                continue
            seen_cids.add(saved["cache_id"])
            items.append(saved)
            if len(items) >= lim:
                break

        # 国内直连兜底：仅在 Wikimedia / Wikipedia 主源返回 0 张可用真图时自动启用 Bing CN 检索并本地安全缓存
        if not items:
            bing_queries = [q for q in dict.fromkeys([q_norm or en_norm, *(fallback_queries[:1])]) if q]
            for bing_q in bing_queries:
                bing_cands = await _fetch_bing_cn_candidates(
                    client,
                    bing_q,
                    limit=max(6, lim * 3),
                    allow_flag=allow_flag,
                )
                for cand in bing_cands:
                    saved = await _download_and_cache_image(client, cand, cache_dir)
                    if not saved or saved["cache_id"] in seen_cids:
                        continue
                    seen_cids.add(saved["cache_id"])
                    items.append(saved)
                    if len(items) >= lim:
                        break
                if items:
                    break

    if items:
        q_cache[q_key] = {"ts": now_ts, "items": items}
        _save_query_cache(cache_dir, q_cache)
        return {"ok": True, "offline": False, "cached": False, "items": items, "fallback_hint": ""}

    return {
        "ok": False,
        "offline": False,
        "cached": False,
        "items": [],
        "fallback_hint": "未检索到足够清晰且符合规范的科普示例图，请改用 plot / stepboard / mermaid 直观展示，切勿编造外部图片链接。",
    }
