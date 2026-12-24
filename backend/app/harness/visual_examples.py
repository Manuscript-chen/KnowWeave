"""权威科普事例实图检索与本机缓存引擎（Wikimedia Commons + 中/英文 Wikipedia + 国内百度/必应兜底）。

安全与隐私契约：
- 入口强制检查 `net_guard.get_privacy_flags()["airgapped"]`，纯断网模式零网络请求立即回退；
- 主源仅放行 4 个白名单 HTTPS 域名（commons.wikimedia.org / upload.wikimedia.org / zh.wikipedia.org / en.wikipedia.org）；
- 国内兜底（百度公开图源优先、必应中国次之）全部严格经 `httpx.AsyncClient(follow_redirects=False)` + `net_guard.safe_request(...)` 逐跳防 SSRF，并经相关性打分硬门控；
- 强制核验响应 MIME 与文件魔数（jpeg/png/webp/gif/svg+xml）、单图 <= 6 MB、SVG 零脚本/外联；
- 以内容 SHA-256 前 32 位落盘 `config.data_dir() / "visual_cache"` 并执行 200 文件 LRU 自动清理与 7 天查询缓存。
"""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
import hashlib
import html
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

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
    "image/gif": ".gif",
    "image/svg+xml": ".svg",
}
_MAX_IMAGE_BYTES = 6 * 1024 * 1024
_MIN_IMAGE_BYTES = 128
_MAX_CACHE_FILES = 200
_QUERY_CACHE_TTL_S = 7 * 86400
_QUERY_CACHE_MAX_ENTRIES = 256
_WALL_CLOCK_BUDGET_S = 10.5
_WIKI_CIRCUIT_COOLDOWN_S = 300.0
_WIKI_CIRCUIT_OPEN_UNTIL: float = 0.0
_WIKI_NET_ERRS: ContextVar[list[str] | None] = ContextVar("kw_visual_wiki_net_errs", default=None)

_USER_AGENT = "KnowWeave/0.4 (Local AI Study Workbench; https://github.com/knowweave)"
_BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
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
    "mksucai.com",
    "xmcdw.com",
    "logo800.cn",
    "canva.cn",
    "nximg.cn",
    "sj51.net",
    "iqiyipic.com",
    "51miz.com",
    "88tph.com",
    "ooopic.com",
    "qiantu.com",
    "sucai.com",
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

_REL_EN_STOPWORDS: frozenset[str] = frozenset({
    "diagram", "diagrams", "schematic", "schematics", "image", "images",
    "photo", "photos", "picture", "pictures", "chart", "charts", "graph",
    "graphs", "plot", "plots", "figure", "figures", "illustration",
    "illustrations", "example", "examples", "tutorial", "overview",
    "principle", "principles", "working", "structure", "structures",
    "architecture", "animation", "flowchart", "workflow", "step", "steps",
    "process", "concept", "concepts", "model", "models", "circuit",
    "circuits", "algorithm", "algorithms", "curve", "curves",
    "the", "and", "for", "with", "from", "into", "that", "this", "how",
    "what", "why", "of", "in", "on", "to", "by", "vs", "an", "is", "are",
    "png", "jpg", "jpeg", "svg", "gif", "webp", "wiki", "wikipedia",
    "file", "commons", "thumb", "px", "hd", "free",
})
_REL_EN_TINY_STOPWORDS: frozenset[str] = frozenset({
    "the", "and", "for", "with", "from", "into", "that", "this", "how",
    "what", "why", "of", "in", "on", "to", "by", "vs", "an", "is", "are",
    "png", "jpg", "jpeg", "svg", "gif", "webp",
})
_REL_ZH_FILLER_RE = re.compile(
    r"电路原理图|工作原理|工作过程|示意图|原理图|电路图|结构图|流程图|波形图|拓扑图|示例图|曲线图|"
    r"图解|图示|图片|照片|实图|详解|介绍|概念|分析|教程|步骤|过程|演示|高清|素材|模板|简笔画|"
    r"对比|区别|是什么|怎么|如何|基本|经典|常见|应用|模型|算法|曲线|电路"
)
_REL_ZH_GENERIC_2CHAR: frozenset[str] = frozenset({
    "比例", "问题", "方法", "原理", "结构", "系统", "理论", "分析", "规律",
    "电路", "算法", "曲线", "模型", "概念", "过程", "步骤", "关系", "特点",
    "作用", "功能", "类型", "分类", "定义", "公式", "推导", "计算", "设计",
    "实验", "装置", "器件", "元件", "信号", "参数", "特性", "状态", "控制",
    "变化", "运动", "效应", "定律", "定理", "方程", "函数", "图像", "图形",
    "演示", "示例", "案例", "教学", "学习", "基础", "核心", "关键", "详细",
    "完整", "主要", "一般", "标准", "常见", "经典", "基本", "简单", "动态",
    "相比", "以下", "以上", "之一", "之间", "其中", "可以", "进行", "使用",
})


def reset_circuit_breaker() -> None:
    """重置 Wikimedia 熔断器状态（供测试与手动恢复调用）。"""
    global _WIKI_CIRCUIT_OPEN_UNTIL
    _WIKI_CIRCUIT_OPEN_UNTIL = 0.0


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
        p = urlparse(str(url or "").strip())
        host = (p.hostname or "").lower().rstrip(".")
        query_low = (p.query or "").lower()
    except ValueError:
        return True
    if any(host == wm or host.endswith("." + wm) for wm in _BING_WATERMARK_HOSTS):
        return True
    if "x-oss-process=image/watermark" in query_low or "watermark" in query_low:
        return True
    return False


def _clean_html_text(raw: Any, max_len: int = 180) -> str:
    txt = _HTML_TAG_RE.sub(" ", str(raw or ""))
    txt = html.unescape(txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:max_len]


def _extract_relevance_tokens(query: str, en_query: str = "") -> dict[str, Any]:
    """提取中英双语核心主题锚点，剔除泛视觉/修饰词，用于严格过滤无关配图。"""
    combined_raw = f"{query or ''} {en_query or ''}".strip()

    en_anchors: list[str] = []
    seen_en: set[str] = set()

    def _add_en(tok: str) -> None:
        t = tok.strip("-_ ").lower()
        if len(t) < 2 or t in _REL_EN_STOPWORDS or t in seen_en:
            return
        if t.isdigit():
            return
        seen_en.add(t)
        en_anchors.append(t)

    for raw_tok in re.findall(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*", combined_raw):
        low = raw_tok.lower()
        _add_en(low)
        if "-" in low:
            for part in low.split("-"):
                if len(part) >= 3:
                    _add_en(part)

    zh_phrases: list[str] = []
    zh_trigrams: list[str] = []
    zh_bigrams: list[str] = []
    seen_zh_p: set[str] = set()
    seen_zh_t: set[str] = set()
    seen_zh_b: set[str] = set()

    raw_cjk_only = " ".join(re.findall(r"[\u4e00-\u9fff]+", combined_raw))
    stripped_cjk = _REL_ZH_FILLER_RE.sub(" ", raw_cjk_only)
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}", stripped_cjk):
        if len(seg) >= 3:
            if seg not in seen_zh_p:
                seen_zh_p.add(seg)
                zh_phrases.append(seg)
            if len(seg) >= 4:
                for tri in (seg[:3], seg[-3:]):
                    if tri not in seen_zh_t:
                        seen_zh_t.add(tri)
                        zh_trigrams.append(tri)
            # 非重叠 2 字核心词段（加奇数长度尾段），避免产生“相比”类跨词伪 bigram
            pairs = [seg[i : i + 2] for i in range(0, len(seg) - 1, 2)]
            if len(seg) % 2 == 1:
                pairs.append(seg[-2:])
            for bi in pairs:
                if bi not in _REL_ZH_GENERIC_2CHAR and bi not in seen_zh_b:
                    seen_zh_b.add(bi)
                    zh_bigrams.append(bi)
        elif seg not in _REL_ZH_GENERIC_2CHAR and seg not in seen_zh_b:
            seen_zh_b.add(seg)
            zh_bigrams.append(seg)

    # 极短纯泛词查询（剥离后 0 锚点）时回退保留原查询非虚词，避免误杀合法短查询
    if not en_anchors and not zh_phrases and not zh_trigrams and not zh_bigrams:
        for raw_tok in re.findall(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*", combined_raw):
            low = raw_tok.lower()
            if len(low) >= 2 and low not in _REL_EN_TINY_STOPWORDS and low not in seen_en:
                seen_en.add(low)
                en_anchors.append(low)
        for seg in re.findall(r"[\u4e00-\u9fff]{2,}", raw_cjk_only):
            clean_seg = re.sub(r"示意图|原理图|结构图|流程图|图片|照片|图解|图示", "", seg)
            if len(clean_seg) >= 2 and clean_seg not in seen_zh_p:
                seen_zh_p.add(clean_seg)
                zh_phrases.append(clean_seg)

    return {
        "en_anchors": en_anchors,
        "zh_phrases": zh_phrases,
        "zh_trigrams": zh_trigrams,
        "zh_bigrams": zh_bigrams,
    }


def _score_candidate_relevance(
    cand: dict[str, Any],
    query: str,
    en_query: str = "",
    *,
    tokens: dict[str, Any] | None = None,
) -> float:
    """确定性双语主题相关性打分（<= 0.0 表示无关噪声，必须硬拒绝）。"""
    toks = tokens if tokens is not None else _extract_relevance_tokens(query, en_query)
    title = str(cand.get("title") or "").strip()
    caption = str(cand.get("caption") or "").strip()
    img_url = str(cand.get("image_url") or "").strip()
    src_url = str(cand.get("source_url") or "").strip()

    fname = ""
    if img_url:
        try:
            fname = unquote(urlparse(img_url).path.rsplit("/", 1)[-1])
        except ValueError:
            fname = ""
    wiki_slug = ""
    if src_url and "/wiki/" in src_url:
        try:
            wiki_slug = unquote(urlparse(src_url).path.split("/wiki/", 1)[-1])
        except ValueError:
            wiki_slug = ""

    hay_low = f"{title} {caption} {fname} {wiki_slug}".casefold()
    if not hay_low.strip():
        return 0.0
    hay_compact = re.sub(r"[\s_\-·•.,;:()（）【】\[\]/]+", "", hay_low)

    score = 0.0
    for phrase in toks["zh_phrases"]:
        if phrase in hay_low or phrase in hay_compact:
            score += 4.0

    for tok in toks["en_anchors"]:
        if "-" in tok:
            parts = [re.escape(p) for p in tok.split("-") if p]
            pat = r"(?<![a-z0-9])" + r"[\s_\-]?".join(parts) + r"(?![a-z0-9])"
        else:
            pat = r"(?<![a-z0-9])" + re.escape(tok) + r"(?![a-z0-9])"
        if re.search(pat, hay_low):
            score += 2.5

    for tri in toks["zh_trigrams"]:
        if tri in hay_low or tri in hay_compact:
            score += 2.5

    for bi in toks["zh_bigrams"]:
        if bi in hay_low or bi in hay_compact:
            score += 1.2

    return round(score, 2)


def _detect_safe_image_mime(data: bytes, header_mime: str = "") -> str | None:
    """结合文件魔数与响应头核验允许的 5 种图片类型（含安全 GIF），并对 SVG 做脚本/事件安全扫描。"""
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
    elif len(data) >= 6 and data[:6] in (b"GIF87a", b"GIF89a"):
        magic_mime = "image/gif"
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


def _note_wiki_net_error(label: str) -> None:
    sink = _WIKI_NET_ERRS.get()
    if sink is not None:
        sink.append(label)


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
    except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
        _note_wiki_net_error(f"{host}:{type(exc).__name__}")
        log.debug("Wikipedia network/timeout error on %s for %r: %s", host, query, exc)
        return []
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
            "source_priority": 3,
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
    except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
        _note_wiki_net_error(f"commons:{type(exc).__name__}")
        log.debug("Wikimedia Commons network/timeout error for %r: %s", query, exc)
        return []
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
            "source_priority": 3,
        })
    return out


def _parse_baidu_json(resp: Any) -> dict[str, Any]:
    try:
        data = resp.json()
        if isinstance(data, dict):
            return data
    except ValueError:
        log.debug("Baidu JSON direct parse failed, attempting escape sanitization")
    raw_txt = resp.text if hasattr(resp, "text") else (getattr(resp, "content", b"") or b"").decode("utf-8", errors="ignore")
    if not raw_txt:
        return {}
    cleaned = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", raw_txt)
    try:
        data = json.loads(cleaned, strict=False)
        return data if isinstance(data, dict) else {}
    except ValueError:
        log.debug("Baidu JSON sanitized parse failed")
        return {}


async def _fetch_baidu_image_candidates(
    client: httpx.AsyncClient,
    query: str,
    limit: int = 8,
    *,
    allow_flag: bool = False,
) -> list[dict[str, Any]]:
    """国内直连主兜底（百度图片 JSON 接口，经 net_guard 严格防 SSRF 与断网拦截）。"""
    q = str(query or "").strip()
    if not q:
        return []
    url = "https://image.baidu.com/search/acjson"
    params = {
        "tn": "resultjson_com",
        "ipn": "rj",
        "ct": "201326592",
        "fp": "result",
        "word": q,
        "pn": "0",
        "rn": "10",
    }
    headers = {
        "User-Agent": _BROWSER_USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://image.baidu.com/",
    }
    try:
        resp = await net_guard.safe_request(
            client,
            "GET",
            url,
            params=params,
            headers=headers,
            allow_lan=False,
            allow_loopback=False,
            max_redirects=3,
            check_airgapped=True,
        )
    except (net_guard.AirgappedBlockedError, net_guard.UnsafeOutboundUrlError, httpx.HTTPError) as exc:
        log.debug("Baidu CN fallback image search failed for %r: %s", q, exc)
        return []
    if resp.status_code != 200:
        return []
    data = _parse_baidu_json(resp)
    rows = data.get("data")
    if not isinstance(rows, list):
        return []

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict) or not row:
            continue
        img_url = ""
        for key in ("middleURL", "thumbURL", "hoverURL"):
            cand_u = str(row.get(key) or "").strip()
            if cand_u and _is_safe_https_url(cand_u) and not _is_watermark_host(cand_u):
                img_url = cand_u
                break
        if not img_url or img_url in seen:
            continue
        from_host = str(row.get("fromURLHost") or "").strip().lower()
        if from_host and _is_watermark_host(f"https://{from_host}/"):
            continue
        title = _clean_html_text(row.get("fromPageTitleEnc") or row.get("fromPageTitle") or "", 80)
        if not title:
            continue
        if not allow_flag:
            fname_seg = urlparse(img_url).path.rsplit("/", 1)[-1]
            if _JUNK_FILENAME_RE.search(title) or _JUNK_FILENAME_RE.search(fname_seg):
                continue
        try:
            w = int(row.get("width") or 0)
            h = int(row.get("height") or 0)
        except (TypeError, ValueError):
            w, h = 0, 0
        if (w > 0 and w < 220) or (h > 0 and h < 160):
            continue
        if w > 0 and h > 0:
            aspect = w / float(h)
            if aspect > 4.5 or aspect < 0.22:
                continue
        src_url = f"https://{from_host}/" if (from_host and _is_safe_https_url(f"https://{from_host}/")) else "https://image.baidu.com/"
        seen.add(img_url)
        out.append({
            "image_url": img_url,
            "title": title,
            "caption": f"{title}（百度公开图源示例）",
            "source": "百度公开图源",
            "source_url": src_url,
            "license": "公开网络示例图",
            "width": w,
            "height": h,
            "require_wikimedia_host": False,
            "download_referer": "https://image.baidu.com/",
            "source_priority": 2,
        })
        if len(out) >= max(1, int(limit or 8)):
            break
    return out


async def _fetch_bing_cn_candidates(
    client: httpx.AsyncClient,
    query: str,
    limit: int = 6,
    *,
    allow_flag: bool = False,
) -> list[dict[str, Any]]:
    """国内直连次级兜底（仅在 Wikimedia 与百度图源均 0 命中时触发，严格经 net_guard 与相关性硬门控）。"""
    q = str(query or "").strip()
    if not q:
        return []
    url = "https://cn.bing.com/images/async"
    params = {
        "q": q,
        "first": "1",
        "count": "12",
        "adlt": "strict",
        "mmasync": "1",
        "qft": "+filterui:imagesize-medium",
    }
    headers = {
        "User-Agent": _BROWSER_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://cn.bing.com/images",
    }
    try:
        resp = await net_guard.safe_request(
            client,
            "GET",
            url,
            params=params,
            headers=headers,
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
        title = _clean_html_text(obj.get("t") or obj.get("desc") or "", 80)
        if not title:
            continue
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
            "download_referer": "https://cn.bing.com/",
            "source_priority": 1,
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
    dl_headers: dict[str, str] = {"User-Agent": _USER_AGENT if require_wm else _BROWSER_USER_AGENT}
    dl_ref = str(cand.get("download_referer") or "").strip()
    if dl_ref and not require_wm:
        dl_headers["Referer"] = dl_ref
    try:
        resp = await net_guard.safe_request(
            client,
            "GET",
            img_url,
            headers=dl_headers,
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


async def _download_ranked_candidates(
    client: httpx.AsyncClient,
    cands: list[dict[str, Any]],
    cache_dir: Path,
    *,
    need: int,
    seen_cids: set[str],
    deadline: float,
) -> list[dict[str, Any]]:
    """按相关性降序并发下载并缓存前若干候选图，按原排序取回有效结果。"""
    if not cands or need <= 0:
        return []
    rem = deadline - time.monotonic()
    if rem <= 0.4:
        return []
    batch = cands[: min(len(cands), max(4, need * 2))]
    dl_tasks = [asyncio.create_task(_download_and_cache_image(client, c, cache_dir)) for c in batch]
    try:
        done_list = await asyncio.wait_for(asyncio.gather(*dl_tasks, return_exceptions=True), timeout=min(4.5, rem))
    except asyncio.TimeoutError:
        for t in dl_tasks:
            if not t.done():
                t.cancel()
        done_list = [
            t.result() if (t.done() and not t.cancelled() and t.exception() is None) else None
            for t in dl_tasks
        ]
    out: list[dict[str, Any]] = []
    for res in done_list:
        if not isinstance(res, dict):
            continue
        cid = str(res.get("cache_id") or "")
        if not cid or cid in seen_cids:
            continue
        seen_cids.add(cid)
        out.append(res)
        if len(out) >= need:
            break
    return out


async def search_visual_examples(
    query: str,
    *,
    en_query: str = "",
    limit: int = 2,
) -> dict[str, Any]:
    """检索权威科普示例图并下载缓存至本机 visual_cache，返回本机安全相对路径 `/api/media/visual-cache/<id>`。"""
    global _WIKI_CIRCUIT_OPEN_UNTIL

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
    en_term = en_norm or (q_norm if not has_cjk else "")
    commons_term = en_norm or q_norm
    fallback_queries = _generate_fallback_queries(en_term, q_norm)
    rel_tokens = _extract_relevance_tokens(q_norm, en_norm)
    deadline = time.monotonic() + _WALL_CLOCK_BUDGET_S

    seen_urls: set[str] = set()

    def _filter_and_rank(raw_cands: list[dict[str, Any]]) -> list[dict[str, Any]]:
        kept: list[dict[str, Any]] = []
        for c in raw_cands:
            u = str(c.get("image_url") or "")
            if not u or u in seen_urls:
                continue
            rel = _score_candidate_relevance(c, q_norm, en_norm, tokens=rel_tokens)
            if rel <= 0.0:
                log.debug("Rejected irrelevant visual candidate %r (score=%.2f) for %r", c.get("title"), rel, q_norm)
                continue
            seen_urls.add(u)
            item_c = dict(c)
            item_c["_rel_score"] = rel
            kept.append(item_c)
        kept.sort(key=lambda x: (float(x.get("_rel_score") or 0.0), int(x.get("source_priority") or 0)), reverse=True)
        return kept

    items: list[dict[str, Any]] = []
    seen_cids: set[str] = set()

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(4.5, connect=2.5),
        follow_redirects=False,
        headers={"User-Agent": _USER_AGENT},
    ) as client:
        wiki_open = time.monotonic() < _WIKI_CIRCUIT_OPEN_UNTIL
        wiki_candidates: list[dict[str, Any]] = []
        wiki_all_net_failed = False

        if not wiki_open:
            err_sink: list[str] = []
            tok_cv = _WIKI_NET_ERRS.set(err_sink)
            try:
                primary_tasks: list[Any] = []
                if has_cjk and q_norm:
                    primary_tasks.append(_fetch_wikipedia_candidates(client, "zh.wikipedia.org", q_norm, allow_flag=allow_flag))
                if en_term:
                    primary_tasks.append(_fetch_wikipedia_candidates(client, "en.wikipedia.org", en_term, allow_flag=allow_flag))
                if commons_term:
                    primary_tasks.append(_fetch_commons_candidates(client, commons_term, allow_flag=allow_flag))

                if primary_tasks:
                    try:
                        raw_batches = await asyncio.wait_for(
                            asyncio.gather(*primary_tasks, return_exceptions=True),
                            timeout=max(1.0, min(5.0, deadline - time.monotonic())),
                        )
                    except asyncio.TimeoutError:
                        raw_batches = []
                        err_sink.extend(["timeout"] * len(primary_tasks))
                    merged: list[dict[str, Any]] = []
                    for batch in raw_batches:
                        if isinstance(batch, list):
                            merged.extend(batch)
                    wiki_candidates = _filter_and_rank(merged)
                    if len(err_sink) >= len(primary_tasks):
                        wiki_all_net_failed = True
                        _WIKI_CIRCUIT_OPEN_UNTIL = time.monotonic() + _WIKI_CIRCUIT_COOLDOWN_S
                        log.info("Wikimedia unreachable (%d/%d network errors); opening %ds circuit breaker", len(err_sink), len(primary_tasks), int(_WIKI_CIRCUIT_COOLDOWN_S))

                # 仅在 Wikimedia 可达、首次 0 命中且预算充裕时，并发运行 1 批（最多 2 个缩词）
                if not wiki_candidates and not wiki_all_net_failed and fallback_queries and time.monotonic() < deadline - 4.0:
                    fb_tasks: list[Any] = []
                    for fb_q in fallback_queries[:2]:
                        if len(fb_tasks) >= 3:
                            break
                        if re.search(r"[\u4e00-\u9fff]", fb_q):
                            fb_tasks.append(_fetch_wikipedia_candidates(client, "zh.wikipedia.org", fb_q, allow_flag=allow_flag))
                        else:
                            fb_tasks.append(_fetch_wikipedia_candidates(client, "en.wikipedia.org", fb_q, allow_flag=allow_flag))
                            if len(fb_tasks) < 3:
                                fb_tasks.append(_fetch_commons_candidates(client, fb_q, allow_flag=allow_flag))
                    if fb_tasks:
                        try:
                            fb_batches = await asyncio.wait_for(
                                asyncio.gather(*fb_tasks, return_exceptions=True),
                                timeout=max(1.0, min(4.0, deadline - time.monotonic() - 2.0)),
                            )
                        except asyncio.TimeoutError:
                            fb_batches = []
                        fb_merged: list[dict[str, Any]] = []
                        for batch in fb_batches:
                            if isinstance(batch, list):
                                fb_merged.extend(batch)
                        wiki_candidates = _filter_and_rank(fb_merged)
            finally:
                _WIKI_NET_ERRS.reset(tok_cv)

        if wiki_candidates:
            got = await _download_ranked_candidates(
                client,
                wiki_candidates,
                cache_dir,
                need=lim,
                seen_cids=seen_cids,
                deadline=deadline,
            )
            items.extend(got)

        # 国内直连主兜底：百度公开图源（需严格通过主题相关性硬门控）
        if len(items) < lim and time.monotonic() < deadline - 1.5:
            baidu_q = q_norm or en_norm
            baidu_raw = await _fetch_baidu_image_candidates(
                client,
                baidu_q,
                limit=max(8, lim * 4),
                allow_flag=allow_flag,
            )
            baidu_ranked = _filter_and_rank(baidu_raw)
            if baidu_ranked:
                got_bd = await _download_ranked_candidates(
                    client,
                    baidu_ranked,
                    cache_dir,
                    need=lim - len(items),
                    seen_cids=seen_cids,
                    deadline=deadline,
                )
                items.extend(got_bd)

        # 国内直连次级兜底：仅在 Wikimedia 与百度均 0 命中时启用必应中国（优先英文词防反爬污染，严格相关性门控）
        if not items and time.monotonic() < deadline - 1.0:
            bing_queries = [q for q in dict.fromkeys([en_norm, q_norm, *(fallback_queries[:1])]) if q]
            for bing_q in bing_queries[:2]:
                if time.monotonic() >= deadline - 0.8:
                    break
                bing_raw = await _fetch_bing_cn_candidates(
                    client,
                    bing_q,
                    limit=max(8, lim * 3),
                    allow_flag=allow_flag,
                )
                bing_ranked = _filter_and_rank(bing_raw)
                if bing_ranked:
                    got_bg = await _download_ranked_candidates(
                        client,
                        bing_ranked,
                        cache_dir,
                        need=lim - len(items),
                        seen_cids=seen_cids,
                        deadline=deadline,
                    )
                    items.extend(got_bg)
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
        "fallback_hint": "未检索到足够清晰且与主题高度匹配的科普示例图，请改用 plot / stepboard / mermaid 直观展示，切勿编造外部图片链接。",
    }
