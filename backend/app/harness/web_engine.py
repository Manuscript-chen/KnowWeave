"""知络统一免费联网搜索与网页提纯引擎。

融合设计要点：
1. 双工具解耦（Claude Code 风格）：
   - `search()` 专注快速多源发现链接与精简摘要（不盲抓整页）
   - `fetch()` 专注按需抓网页 + Trafilatura 转干净 Markdown + 问题定向压缩
2. 可插拔 Provider 路由 + 熔断降级（DeepSeek-Harness 风格）：
   - 支持自建 SearXNG / 零配置免费多源并行（Bing CN + 百度 + Wikipedia + arXiv + ddgs）/ Tavily
   - 单源超时自动跳过与短期熔断，跨源 RRF 融合去重排序
3. 15 分钟 TTL 缓存 + 上下文预算档位 + SSRF 防护（Codex & Claude Code 风格）：
   - 相同查询/URL 15 分钟内毫秒级命中，不重复消耗网络与 Token
   - `budget` 档位（low / medium / high）严格控制注入主模型的上下文长度
   - `fetch()` 对初始地址与每一跳重定向执行内网/环回 SSRF 拦截
"""
from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
from dataclasses import asdict, dataclass
import html as html_lib
import ipaddress
import logging
import re
import socket
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse
import xml.etree.ElementTree as ET

import httpx

log = logging.getLogger("knowweave.web_engine")

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

VALID_MODES = ("auto", "free", "searxng", "tavily", "off")
VALID_BUDGETS = ("low", "medium", "high")

BUDGET_SPECS: dict[str, dict[str, int]] = {
    "low": {"max_results": 3, "snippet_chars": 220, "fetch_chars": 2200},
    "medium": {"max_results": 5, "snippet_chars": 360, "fetch_chars": 3800},
    "high": {"max_results": 8, "snippet_chars": 520, "fetch_chars": 6000},
}

SOURCE_WEIGHTS: dict[str, float] = {
    "searxng": 1.25,
    "tavily": 1.20,
    "ddgs_bing": 1.06,
    "ddgs_yahoo": 1.04,
    "wikipedia": 1.00,
    "baidu": 0.96,
    "arxiv": 0.95,
    "bing": 1.02,
    "ddgs": 1.02,
}

_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "spm", "fbclid", "gclid", "msclkid", "ref", "from", "vd_source",
}

_ACADEMIC_HINT_RE = re.compile(
    r"(arxiv|paper|theorem|proof|algorithm|lstm|transformer|fft|fourier|kalman|rtos|"
    r"论文|定理|证明|文献|综述)",
    re.IGNORECASE,
)
_EXERCISE_HINT_RE = re.compile(r"(例题|习题|真题|练习题|选择题|解答题|题库|答案)", re.IGNORECASE)

_MAX_FETCH_BYTES = 1_500_000  # 1.5 MB 单页上限，避免误下大体积二进制文件
_MAX_URL_LEN = 2048


@dataclass
class SearchHit:
    title: str
    url: str
    snippet: str
    source: str
    score: float = 0.0
    content: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class WebConfig:
    mode: str = "auto"               # auto | free | searxng | tavily | off
    searxng_url: str = ""            # 可选：如 http://127.0.0.1:8080
    budget: str = "medium"           # low | medium | high
    fetch_compress: bool = True      # 长网页按问题定向压缩
    cache_ttl_sec: int = 900         # 15 分钟缓存
    tavily_api_key: str = ""         # 可选高级备选


# ---------------------------------------------------------------------------
# 1. 15 分钟内存 LRU+TTL 缓存（独立服务 search 与 fetch）
# ---------------------------------------------------------------------------
class _TTLCache:
    def __init__(self, max_size: int = 256):
        self._max_size = max_size
        self._data: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> Any | None:
        item = self._data.get(key)
        if not item:
            self.misses += 1
            return None
        exp, val = item
        if time.monotonic() > exp:
            self._data.pop(key, None)
            self.misses += 1
            return None
        self._data.move_to_end(key)
        self.hits += 1
        return val

    def set(self, key: str, val: Any, ttl_sec: int = 900) -> None:
        if ttl_sec <= 0:
            return
        self._data[key] = (time.monotonic() + ttl_sec, val)
        self._data.move_to_end(key)
        while len(self._data) > self._max_size:
            self._data.popitem(last=False)

    def clear(self) -> None:
        self._data.clear()

    def stats(self) -> dict[str, int]:
        return {"entries": len(self._data), "hits": self.hits, "misses": self.misses}


_SEARCH_CACHE = _TTLCache(max_size=256)
_FETCH_CACHE = _TTLCache(max_size=128)


def clear_cache() -> None:
    _SEARCH_CACHE.clear()
    _FETCH_CACHE.clear()


# ---------------------------------------------------------------------------
# 2. 按源熔断器：连续失败 3 次临时冷却 120 秒，避免拖慢整体响应
# ---------------------------------------------------------------------------
class _CircuitBreaker:
    def __init__(self, threshold: int = 3, cooldown_sec: float = 120.0):
        self._threshold = threshold
        self._cooldown = cooldown_sec
        self._fails: dict[str, int] = {}
        self._open_until: dict[str, float] = {}

    def is_open(self, name: str) -> bool:
        until = self._open_until.get(name, 0.0)
        if until <= 0.0:
            return False
        if time.monotonic() >= until:
            self._open_until.pop(name, None)
            self._fails[name] = max(0, self._threshold - 1)
            return False
        return True

    def record_success(self, name: str) -> None:
        self._fails.pop(name, None)
        self._open_until.pop(name, None)

    def record_failure(self, name: str) -> None:
        cnt = self._fails.get(name, 0) + 1
        self._fails[name] = cnt
        if cnt >= self._threshold:
            self._open_until[name] = time.monotonic() + self._cooldown

    def reset(self) -> None:
        self._fails.clear()
        self._open_until.clear()

    def snapshot(self) -> dict[str, str]:
        now = time.monotonic()
        return {
            k: f"open({int(v - now)}s)"
            for k, v in self._open_until.items()
            if v > now
        }


_BREAKER = _CircuitBreaker()


def reset_breakers() -> None:
    _BREAKER.reset()


# ---------------------------------------------------------------------------
# 3. 配置读取
# ---------------------------------------------------------------------------
def sanitize_searxng_url(raw: str | None) -> str:
    s = str(raw or "").strip().rstrip("/")
    if not s:
        return ""
    parsed = urlparse(s)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return s


def get_web_config() -> WebConfig:
    mode = "auto"
    searxng_url = ""
    budget = "medium"
    fetch_compress = True
    cache_ttl = 900
    tavily_key = ""
    try:
        from .. import db
        prefs = db.get_setting("user_preferences", {}) or {}
        ws = prefs.get("web_search") if isinstance(prefs, dict) else None
        if isinstance(ws, dict):
            m = str(ws.get("mode") or "auto").strip().lower()
            mode = m if m in VALID_MODES else "auto"
            searxng_url = sanitize_searxng_url(ws.get("searxng_url"))
            b = str(ws.get("budget") or "medium").strip().lower()
            budget = b if b in VALID_BUDGETS else "medium"
            if "fetch_compress" in ws:
                fetch_compress = bool(ws.get("fetch_compress"))
            if "cache_ttl_sec" in ws:
                try:
                    cache_ttl = max(60, min(3600, int(ws["cache_ttl_sec"])))
                except (TypeError, ValueError):
                    cache_ttl = 900
    except Exception:  # noqa: BLE001
        pass
    try:
        from ..api.system import secret_setting
        tavily_key = str(secret_setting("tavily_api_key") or "").strip()
    except Exception:  # noqa: BLE001
        tavily_key = ""
    return WebConfig(
        mode=mode,
        searxng_url=searxng_url,
        budget=budget,
        fetch_compress=fetch_compress,
        cache_ttl_sec=cache_ttl,
        tavily_api_key=tavily_key,
    )


def get_engine_status() -> dict[str, Any]:
    cfg = get_web_config()
    has_ddgs = False
    has_trafilatura = False
    try:
        import ddgs  # noqa: F401
        has_ddgs = True
    except Exception:  # noqa: BLE001
        pass
    try:
        import trafilatura  # noqa: F401
        has_trafilatura = True
    except Exception:  # noqa: BLE001
        pass
    return {
        "mode": cfg.mode,
        "budget": cfg.budget,
        "has_searxng": bool(cfg.searxng_url),
        "has_tavily": bool(cfg.tavily_api_key),
        "fetch_compress": cfg.fetch_compress,
        "has_ddgs": has_ddgs,
        "has_trafilatura": has_trafilatura,
        "search_cache": _SEARCH_CACHE.stats(),
        "fetch_cache": _FETCH_CACHE.stats(),
        "breakers": _BREAKER.snapshot(),
    }


# ---------------------------------------------------------------------------
# 4. URL 规范化、Bing 跳转解码与 SSRF 安全校验
# ---------------------------------------------------------------------------
def _decode_bing_redirect(url: str) -> str:
    """解码 Bing CN 常见的 `/ck/a?...&u=a1<base64url>` 跳转链接，还原真实目标 URL。"""
    try:
        p = urlparse(url)
        if "bing.com" not in (p.hostname or "").lower() or "/ck/a" not in p.path:
            return url
        u_vals = parse_qs(p.query).get("u") or []
        if not u_vals:
            return url
        raw_u = u_vals[0]
        if raw_u.startswith("a1") and len(raw_u) > 4:
            b64 = raw_u[2:]
            pad = "=" * ((4 - len(b64) % 4) % 4)
            decoded = base64.urlsafe_b64decode(b64 + pad).decode("utf-8", errors="ignore").strip()
            if decoded.startswith(("http://", "https://")):
                return decoded
    except Exception:  # noqa: BLE001
        pass
    return url


def canonicalize_url(url: str) -> str:
    u = _decode_bing_redirect(str(url or "").strip())
    if not u:
        return ""
    try:
        p = urlparse(u)
        if p.scheme not in ("http", "https") or not p.netloc:
            return u
        qs_pairs = [
            (k, v)
            for k, vals in parse_qs(p.query, keep_blank_values=False).items()
            if k.lower() not in _TRACKING_PARAMS
            for v in vals
        ]
        qs_pairs.sort()
        path = p.path.rstrip("/") or "/"
        return urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", urlencode(qs_pairs), ""))
    except Exception:  # noqa: BLE001
        return u


def _domain_matches(
    url: str,
    allowed_domains: list[str] | None = None,
    blocked_domains: list[str] | None = None,
) -> bool:
    host = (urlparse(url).hostname or "").lower().strip(".")
    if not host:
        return False
    if blocked_domains:
        for bd in blocked_domains:
            d = str(bd or "").lower().strip().lstrip(".")
            if d and (host == d or host.endswith("." + d)):
                return False
    if allowed_domains:
        clean_allowed = [str(ad or "").lower().strip().lstrip(".") for ad in allowed_domains if str(ad or "").strip()]
        if clean_allowed:
            return any(host == d or host.endswith("." + d) for d in clean_allowed)
    return True


_TUN_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")
_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")


def _is_forbidden_ip(ip_str: str, *, allow_tun_fake_ip: bool = False) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if allow_tun_fake_ip and isinstance(ip, ipaddress.IPv4Address) and ip in _TUN_FAKE_IP_NET:
        # 允许常见代理 TUN 模式为公网域名分配的 RFC2544 Fake-IP（绝不放行直接字面 IP）
        return False
    if isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT_NET:
        return True
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(url: str, *, resolve_dns: bool = True) -> tuple[bool, str]:
    """严格 SSRF 校验：仅放行公网 http/https，拦截本机/内网/保留地址。"""
    u = str(url or "").strip()
    if not u:
        return False, "URL 不能为空。"
    if len(u) > _MAX_URL_LEN:
        return False, "URL 过长，已拒绝请求。"
    p = urlparse(u)
    if p.scheme not in ("http", "https"):
        return False, "仅支持 http / https 网页链接。"
    host = (p.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False, "无效的网页主机名。"
    if host in ("localhost", "localhost.localdomain") or host.endswith((".local", ".internal", ".lan")):
        return False, "安全策略禁止抓取本机或局域网地址。"
    # 直接 IP 字面量检查（禁止所有私网/环回/Fake-IP 字面量）
    try:
        ipaddress.ip_address(host)
        if _is_forbidden_ip(host, allow_tun_fake_ip=False):
            return False, "安全策略禁止抓取私网或环回 IP 地址。"
        return True, ""
    except ValueError:
        pass
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
            ips = {info[4][0] for info in infos if info and info[4]}
            if not ips:
                return False, "无法解析该域名。"
            for ip_s in ips:
                if _is_forbidden_ip(ip_s, allow_tun_fake_ip=True):
                    return False, "目标域名解析到内网或本机地址，已拦截。"
        except socket.gaierror:
            return False, f"域名无法解析：{host}"
        except Exception:  # noqa: BLE001
            return False, "域名安全检查失败。"
    return True, ""


def _clean_text(text: str) -> str:
    s = html_lib.unescape(str(text or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s


# ---------------------------------------------------------------------------
# 5. 可插拔搜索源实现（SearXNG / Tavily / Bing CN / 百度 / 维基 / arXiv / ddgs）
# ---------------------------------------------------------------------------
async def _search_searxng(
    base_url: str,
    query: str,
    max_results: int,
    topic: str = "general",
) -> list[SearchHit]:
    if not base_url or _BREAKER.is_open("searxng"):
        return []
    cat_map = {"academic": "science", "code": "it", "general": "general"}
    params = {
        "q": query,
        "format": "json",
        "categories": cat_map.get(topic, "general"),
        "language": "auto",
    }
    try:
        async with httpx.AsyncClient(timeout=4.0, headers={"User-Agent": DEFAULT_UA}) as c:
            r = await c.get(f"{base_url}/search", params=params)
            r.raise_for_status()
            data = r.json()
        raw = data.get("results") if isinstance(data, dict) else []
        hits: list[SearchHit] = []
        for it in (raw or [])[: max_results * 2]:
            if not isinstance(it, dict):
                continue
            url = str(it.get("url") or "").strip()
            title = _clean_text(it.get("title") or "")
            snippet = _clean_text(it.get("content") or it.get("snippet") or "")
            if url.startswith(("http://", "https://")) and title:
                hits.append(SearchHit(title=title[:200], url=url, snippet=snippet[:600], source="searxng"))
        if hits:
            _BREAKER.record_success("searxng")
        return hits
    except Exception as e:  # noqa: BLE001
        log.debug("searxng search failed: %s", e)
        _BREAKER.record_failure("searxng")
        return []


async def _search_tavily(
    api_key: str,
    query: str,
    max_results: int,
    allowed_domains: list[str] | None = None,
    blocked_domains: list[str] | None = None,
) -> list[SearchHit]:
    if not api_key or _BREAKER.is_open("tavily"):
        return []
    payload: dict[str, Any] = {
        "api_key": api_key,
        "query": query,
        "max_results": max_results,
        "search_depth": "basic",
        "include_answer": False,
    }
    if allowed_domains:
        payload["include_domains"] = allowed_domains
    if blocked_domains:
        payload["exclude_domains"] = blocked_domains
    try:
        async with httpx.AsyncClient(timeout=8.0) as c:
            r = await c.post("https://api.tavily.com/search", json=payload)
            r.raise_for_status()
            data = r.json()
        hits: list[SearchHit] = []
        for it in (data.get("results") or []):
            if not isinstance(it, dict):
                continue
            url = str(it.get("url") or "").strip()
            title = _clean_text(it.get("title") or "")
            content = _clean_text(it.get("content") or "")
            if url and title:
                hits.append(SearchHit(
                    title=title[:200],
                    url=url,
                    snippet=content[:600],
                    source="tavily",
                    content=content[:1500],
                ))
        if hits:
            _BREAKER.record_success("tavily")
        return hits
    except Exception as e:  # noqa: BLE001
        log.debug("tavily search failed: %s", e)
        _BREAKER.record_failure("tavily")
        return []


async def _search_bing(query: str, max_results: int) -> list[SearchHit]:
    if _BREAKER.is_open("bing"):
        return []
    headers = {
        "User-Agent": DEFAULT_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    try:
        async with httpx.AsyncClient(timeout=3.0, follow_redirects=True, headers=headers) as c:
            r = await c.get(
                "https://www.bing.com/search",
                params={"q": query, "count": str(max(8, max_results + 3)), "setlang": "zh-Hans"},
            )
            r.raise_for_status()
            hits = _parse_bing_html(r.text, max_results * 2)
            if not hits:
                r2 = await c.get("https://cn.bing.com/search", params={"q": query, "count": str(max(8, max_results + 3))})
                if r2.status_code == 200:
                    hits = _parse_bing_html(r2.text, max_results * 2)
        if hits:
            _BREAKER.record_success("bing")
        else:
            _BREAKER.record_failure("bing")
        return hits
    except Exception as e:  # noqa: BLE001
        log.debug("bing search failed: %s", e)
        _BREAKER.record_failure("bing")
        return []


def _parse_bing_html(body: str, limit: int) -> list[SearchHit]:
    hits: list[SearchHit] = []
    try:
        from lxml import html as lxml_html
        doc = lxml_html.fromstring(body)
        for node in doc.xpath("//li[contains(@class,'b_algo')]"):
            a_nodes = node.xpath(".//h2//a[@href]")
            if not a_nodes:
                continue
            href = _decode_bing_redirect(str(a_nodes[0].get("href") or "").strip())
            title = _clean_text(a_nodes[0].text_content())
            if not href.startswith(("http://", "https://")) or not title:
                continue
            p_nodes = node.xpath(".//div[contains(@class,'b_caption')]//p | .//p[contains(@class,'b_lineclamp')]")
            snippet = _clean_text(" ".join(p.text_content() for p in p_nodes[:2])) if p_nodes else ""
            hits.append(SearchHit(title=title[:200], url=href, snippet=snippet[:500], source="bing"))
            if len(hits) >= limit:
                break
        return hits
    except Exception:  # noqa: BLE001
        # 兜底正则解析
        for m in re.finditer(r'<li[^>]*class="[^"]*b_algo[^"]*"[^>]*>(.*?)</li>', body, re.S):
            blk = m.group(1)
            am = re.search(r'<h2[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
            if not am:
                continue
            href = _decode_bing_redirect(html_lib.unescape(am.group(1)))
            title = _clean_text(re.sub(r"<[^>]+>", "", am.group(2)))
            pm = re.search(r"<p[^>]*>(.*?)</p>", blk, re.S)
            snippet = _clean_text(re.sub(r"<[^>]+>", "", pm.group(1))) if pm else ""
            if href.startswith(("http://", "https://")) and title:
                hits.append(SearchHit(title=title[:200], url=href, snippet=snippet[:500], source="bing"))
            if len(hits) >= limit:
                break
        return hits


async def _search_baidu(query: str, max_results: int) -> list[SearchHit]:
    if _BREAKER.is_open("baidu"):
        return []
    headers = {
        "User-Agent": DEFAULT_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://www.baidu.com/",
    }
    try:
        async with httpx.AsyncClient(timeout=3.4, follow_redirects=True, headers=headers) as c:
            r = await c.get("https://www.baidu.com/s", params={"wd": query, "rn": str(max(8, max_results + 3))})
            r.raise_for_status()
            body = r.text
        hits = _parse_baidu_html(body, max_results * 2)
        if hits:
            _BREAKER.record_success("baidu")
        else:
            _BREAKER.record_failure("baidu")
        return hits
    except Exception as e:  # noqa: BLE001
        log.debug("baidu search failed: %s", e)
        _BREAKER.record_failure("baidu")
        return []


def _parse_baidu_html(body: str, limit: int) -> list[SearchHit]:
    hits: list[SearchHit] = []
    if "安全验证" in body and "content_left" not in body:
        return hits
    try:
        from lxml import html as lxml_html
        doc = lxml_html.fromstring(body)
        # 仅取自然排序主结果卡片（带数字 id 的一级 c-container），过滤右侧相关推荐与广告
        cards = doc.xpath("//div[@id='content_left']/div[contains(@class,'c-container') and @id]")
        for card in cards:
            cid = str(card.get("id") or "")
            if not cid.isdigit():
                continue
            if card.xpath(".//*[contains(text(),'广告') or contains(@class,'ec_tuiguang')]"):
                continue
            a_nodes = card.xpath(".//h3//a[@href]")
            if not a_nodes:
                continue
            title = _clean_text(a_nodes[0].text_content())
            real_url = str(card.get("mu") or "").strip()
            href = real_url if real_url.startswith(("http://", "https://")) else str(a_nodes[0].get("href") or "").strip()
            if not href.startswith(("http://", "https://")) or not title:
                continue
            sn_nodes = card.xpath(
                ".//*[contains(@class,'content-right_') or contains(@class,'c-abstract') "
                "or contains(@class,'summary-text_') or contains(@class,'c-span-last')]"
            )
            snippet = _clean_text(" ".join(n.text_content() for n in sn_nodes[:2])) if sn_nodes else ""
            if not snippet:
                full = _clean_text(card.text_content())
                snippet = full[len(title):].strip()[:400]
            hits.append(SearchHit(title=title[:200], url=href, snippet=snippet[:500], source="baidu"))
            if len(hits) >= limit:
                break
        return hits
    except Exception:  # noqa: BLE001
        return hits


async def _search_wikipedia(query: str, max_results: int) -> list[SearchHit]:
    if _BREAKER.is_open("wikipedia"):
        return []
    has_zh = bool(re.search(r"[\u4e00-\u9fff]", query))
    host = "zh.wikipedia.org" if has_zh else "en.wikipedia.org"
    params = {
        "action": "query",
        "list": "search",
        "srsearch": query,
        "srlimit": str(min(4, max_results)),
        "utf8": "1",
        "format": "json",
    }
    try:
        wiki_headers = {
            "User-Agent": "KnowWeave/1.0 (https://knowweave.local; educational-study-assistant) httpx/0.27",
            "Accept": "application/json",
        }
        async with httpx.AsyncClient(timeout=2.2, headers=wiki_headers) as c:
            r = await c.get(f"https://{host}/w/api.php", params=params)
            r.raise_for_status()
            data = r.json()
        items = (data.get("query") or {}).get("search") or []
        hits: list[SearchHit] = []
        for it in items:
            title = _clean_text(it.get("title") or "")
            if not title:
                continue
            snippet = _clean_text(re.sub(r"<[^>]+>", "", str(it.get("snippet") or "")))
            url = f"https://{host}/wiki/{title.replace(' ', '_')}"
            hits.append(SearchHit(title=f"{title} - Wikipedia", url=url, snippet=snippet[:400], source="wikipedia"))
        if hits:
            _BREAKER.record_success("wikipedia")
        return hits
    except Exception as e:  # noqa: BLE001
        log.debug("wikipedia search failed: %s", e)
        _BREAKER.record_failure("wikipedia")
        return []


async def _search_arxiv(query: str, max_results: int) -> list[SearchHit]:
    if _BREAKER.is_open("arxiv"):
        return []
    params = {
        "search_query": f"all:{query}",
        "start": "0",
        "max_results": str(min(4, max_results)),
    }
    try:
        async with httpx.AsyncClient(timeout=3.0, headers={"User-Agent": "KnowWeave/1.0"}) as c:
            r = await c.get("https://export.arxiv.org/api/query", params=params)
            r.raise_for_status()
            xml_text = r.text
        root = ET.fromstring(xml_text)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        hits: list[SearchHit] = []
        for entry in root.findall("a:entry", ns):
            title = _clean_text(entry.findtext("a:title", "", ns))
            summary = _clean_text(entry.findtext("a:summary", "", ns))
            link = (entry.findtext("a:id", "", ns) or "").strip()
            if title and link.startswith(("http://", "https://")):
                hits.append(SearchHit(title=f"[arXiv] {title[:180]}", url=link, snippet=summary[:480], source="arxiv"))
        if hits:
            _BREAKER.record_success("arxiv")
        return hits
    except Exception as e:  # noqa: BLE001
        log.debug("arxiv search failed: %s", e)
        _BREAKER.record_failure("arxiv")
        return []


async def _search_ddgs_backend(backend: str, query: str, max_results: int) -> list[SearchHit]:
    """通过 ddgs（带真实浏览器 TLS 与会话 Cookie）调用指定后端，规避无 Cookie 裸抓触发的假结果页。"""
    src_name = f"ddgs_{backend}"
    if _BREAKER.is_open(src_name):
        return []

    def _run_sync() -> list[dict]:
        from ddgs import DDGS
        with DDGS(timeout=4) as client:
            return list(client.text(query, max_results=max_results, backend=backend) or [])

    try:
        raw = await asyncio.wait_for(asyncio.to_thread(_run_sync), timeout=4.2)
        hits: list[SearchHit] = []
        for it in raw:
            if not isinstance(it, dict):
                continue
            url = _decode_bing_redirect(str(it.get("href") or it.get("url") or "").strip())
            title = _clean_text(it.get("title") or "")
            snippet = _clean_text(it.get("body") or it.get("snippet") or "")
            if url.startswith(("http://", "https://")) and title:
                hits.append(SearchHit(title=title[:200], url=url, snippet=snippet[:500], source=src_name))
        if hits and _batch_matches_query(hits, query):
            _BREAKER.record_success(src_name)
            return hits
        _BREAKER.record_failure(src_name)
        return []
    except Exception as e:  # noqa: BLE001
        log.debug("ddgs(%s) search failed: %s", backend, e)
        _BREAKER.record_failure(src_name)
        return []


async def _search_ddgs(query: str, max_results: int) -> list[SearchHit]:
    hits = await _search_ddgs_backend("yahoo", query, max_results)
    if hits:
        return hits
    return await _search_ddgs_backend("bing", query, max_results)


# ---------------------------------------------------------------------------
# 6. 查询相关性校验（过滤反爬诱饵页）与跨引擎 RRF 融合去重排序
# ---------------------------------------------------------------------------
def _extract_query_tokens(query: str) -> set[str]:
    tokens = {
        t.lower()
        for t in re.findall(r"[a-zA-Z0-9_]{2,}|[\u4e00-\u9fff]{2,}", str(query or ""))
    }
    for zh in re.findall(r"[\u4e00-\u9fff]{3,}", str(query or "")):
        for i in range(len(zh) - 1):
            tokens.add(zh[i : i + 2])
    return tokens


def _hit_relevance_ratio(hit: SearchHit, query_tokens: set[str]) -> float:
    if not query_tokens:
        return 1.0
    hay = f"{hit.title} {hit.snippet} {hit.url}".lower()
    matched = sum(1 for tk in query_tokens if tk in hay)
    return matched / max(1, min(len(query_tokens), 6))


def _batch_matches_query(hits: list[SearchHit], query: str) -> bool:
    """若某免费源整批结果与查询词完全零重叠（典型反爬诱饵页/热榜页），直接丢弃整批。"""
    q_tokens = _extract_query_tokens(query)
    if not q_tokens or not hits:
        return bool(hits)
    return any(_hit_relevance_ratio(h, q_tokens) > 0.0 for h in hits[:5])


def _fuse_hits(
    source_lists: list[list[SearchHit]],
    *,
    max_results: int,
    query: str = "",
    allowed_domains: list[str] | None = None,
    blocked_domains: list[str] | None = None,
) -> list[SearchHit]:
    q_tokens = _extract_query_tokens(query)
    merged: dict[str, SearchHit] = {}
    for hits in source_lists:
        # 丢弃整批与查询零相关的反爬诱饵源
        if q_tokens and hits and not _batch_matches_query(hits, query):
            continue
        for rank, h in enumerate(hits):
            if not h.url or not _domain_matches(h.url, allowed_domains, blocked_domains):
                continue
            canon = canonicalize_url(h.url)
            if not canon:
                continue
            rel = _hit_relevance_ratio(h, q_tokens) if q_tokens else 1.0
            # 当查询有明确词项时，过滤完全不相关的离题条目
            if q_tokens and rel <= 0.0 and h.source not in ("searxng", "tavily", "arxiv"):
                continue
            w = SOURCE_WEIGHTS.get(h.source, 0.85) * (0.45 + 0.55 * min(1.0, rel))
            rrf = w / (20.0 + rank + 1.0)
            existing = merged.get(canon)
            if existing is None:
                merged[canon] = SearchHit(
                    title=h.title,
                    url=canon,
                    snippet=h.snippet,
                    source=h.source,
                    score=rrf,
                    content=h.content,
                )
            else:
                existing.score += rrf
                if len(h.snippet) > len(existing.snippet):
                    existing.snippet = h.snippet
                if len(h.content) > len(existing.content):
                    existing.content = h.content
                if h.source not in existing.source:
                    existing.source = f"{existing.source}+{h.source}"
    ranked = sorted(merged.values(), key=lambda x: x.score, reverse=True)
    return ranked[:max_results]


# ---------------------------------------------------------------------------
# 7. 网页正文提纯与问题定向压缩（Trafilatura + 可选快速模型提炼）
# ---------------------------------------------------------------------------
def _extract_markdown_from_html(raw_html: str, url: str) -> tuple[str, str]:
    """用 Trafilatura 将 HTML 提纯为干净 Markdown；提取不到时退回轻量标签剥离。"""
    title = ""
    text = ""
    try:
        import trafilatura
        meta = trafilatura.extract_metadata(raw_html, default_url=url)
        if meta and getattr(meta, "title", None):
            title = _clean_text(meta.title)[:200]
        extracted = trafilatura.extract(
            raw_html,
            url=url,
            output_format="markdown",
            include_links=False,
            include_tables=True,
            include_formatting=True,
            favor_precision=True,
        )
        if extracted:
            text = extracted.strip()
    except Exception as e:  # noqa: BLE001
        log.debug("trafilatura extract failed: %s", e)

    if not title:
        tm = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.S | re.I)
        if tm:
            title = _clean_text(re.sub(r"<[^>]+>", "", tm.group(1)))[:200]

    if not text:
        cleaned = re.sub(r"<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)
        cleaned = re.sub(r"</?(p|div|br|li|h[1-6]|tr)[^>]*>", "\n", cleaned, flags=re.I)
        cleaned = re.sub(r"<[^>]+>", " ", cleaned)
        lines = [_clean_text(ln) for ln in html_lib.unescape(cleaned).splitlines()]
        text = "\n".join(ln for ln in lines if len(ln) >= 2)
    return title or urlparse(url).netloc, text


def _select_relevant_excerpt(text: str, question: str, max_chars: int) -> str:
    """无额外模型延迟的关键词相关性分段挑选器，保持原文忠实度与上下文紧凑。"""
    if len(text) <= max_chars:
        return text
    if not question.strip():
        return text[:max_chars].rstrip() + "\n…（已按上下文预算截断）"

    tokens = [
        t.lower()
        for t in re.findall(r"[a-zA-Z0-9_]{2,}|[\u4e00-\u9fff]{2,}", question)
        if len(t) >= 2
    ]
    # 补充中文双字切词，提高中文召回
    for zh_chunk in re.findall(r"[\u4e00-\u9fff]{3,}", question):
        for i in range(len(zh_chunk) - 1):
            tokens.append(zh_chunk[i : i + 2])
    token_set = set(tokens)

    paras = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    if len(paras) <= 1:
        paras = [p.strip() for p in text.splitlines() if p.strip()]

    scored: list[tuple[float, int, str]] = []
    for idx, para in enumerate(paras):
        low = para.lower()
        hits = sum(1 for tk in token_set if tk in low)
        # 轻微保留首段定义/摘要的上下文权重
        pos_bonus = 0.6 if idx < 2 else 0.0
        scored.append((hits + pos_bonus, idx, para))

    scored.sort(key=lambda x: (-x[0], x[1]))
    chosen_idx: list[int] = []
    used = 0
    for _, idx, para in scored:
        if used + len(para) + 2 > max_chars and chosen_idx:
            continue
        chosen_idx.append(idx)
        used += len(para) + 2
        if used >= max_chars * 0.92:
            break

    chosen_idx.sort()
    out = "\n\n".join(paras[i] for i in chosen_idx)
    if len(out) > max_chars:
        out = out[:max_chars].rstrip() + "…"
    return out


async def _llm_compress_excerpt(
    title: str,
    url: str,
    excerpt: str,
    question: str,
    max_chars: int,
) -> str | None:
    """Claude Code 风格定向摘要：将长网页交由轻量快速模型按问题提纯，严格禁止编造。"""
    try:
        from ..providers.registry import llm_for
        llm = llm_for("summarize")
        if not llm or str((llm.model or {}).get("provider") or "").lower() == "mock":
            return None
        sys_prompt = (
            "你是网页资料摘录助手。请严格只依据提供的网页正文，针对用户问题提取关键事实、"
            "定义、公式、代码片段或结论。严禁补充正文未提及的内容，不要客套，控制篇幅简练清晰。"
        )
        user_prompt = (
            f"网页标题：{title}\n来源链接：{url}\n"
            f"关注问题：{question}\n\n"
            f"网页正文：\n{excerpt[:7500]}\n\n"
            f"请输出不超过 {max_chars} 字的定向摘录："
        )
        res = await asyncio.wait_for(
            llm.text(user_prompt, system=sys_prompt, purpose="web_fetch_extract", max_tokens=min(900, max_chars // 2 + 120)),
            timeout=9.0,
        )
        cleaned = str(res or "").strip()
        if len(cleaned) >= 24:
            return cleaned[:max_chars]
    except Exception as e:  # noqa: BLE001
        log.debug("llm web_fetch compress skipped: %s", e)
    return None


async def fetch(
    url: str,
    *,
    question: str = "",
    max_chars: int | None = None,
    use_llm_compress: bool | None = None,
    timeout: float = 8.0,
) -> dict[str, Any]:
    """安全抓取指定网页并提纯为干净 Markdown，带 15 分钟缓存与可选定向压缩。"""
    t0 = time.monotonic()
    cfg = get_web_config()
    budget_spec = BUDGET_SPECS[cfg.budget]
    limit = int(max_chars or budget_spec["fetch_chars"])
    do_compress = cfg.fetch_compress if use_llm_compress is None else bool(use_llm_compress)

    raw_url = _decode_bing_redirect(str(url or "").strip())
    ok, err = validate_public_url(raw_url, resolve_dns=True)
    if not ok:
        return {
            "url": raw_url, "title": "", "content": "", "raw_chars": 0,
            "compressed": False, "cached": False,
            "elapsed_ms": int((time.monotonic() - t0) * 1000),
            "error": err,
        }

    cache_key = f"fetch:{canonicalize_url(raw_url)}"
    cached_page = _FETCH_CACHE.get(cache_key)
    cached = cached_page is not None

    if cached_page is not None:
        final_url, title, full_md = cached_page
    else:
        final_url = raw_url
        headers = {
            "User-Agent": DEFAULT_UA,
            "Accept": "text/html,application/xhtml+xml,text/plain,text/markdown,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        body_bytes = bytearray()
        content_type = ""
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, headers=headers) as client:
                cur_url = raw_url
                resp = None
                for _hop in range(5):
                    hop_ok, hop_err = validate_public_url(cur_url, resolve_dns=True)
                    if not hop_ok:
                        return {
                            "url": cur_url, "title": "", "content": "", "raw_chars": 0,
                            "compressed": False, "cached": False,
                            "elapsed_ms": int((time.monotonic() - t0) * 1000),
                            "error": f"重定向拦截：{hop_err}",
                        }
                    async with client.stream("GET", cur_url) as r:
                        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                            cur_url = urljoin(cur_url, r.headers["location"])
                            continue
                        r.raise_for_status()
                        final_url = str(r.url)
                        content_type = (r.headers.get("content-type") or "").lower()
                        if any(b in content_type for b in ("image/", "video/", "audio/", "application/octet-stream", "application/zip")):
                            return {
                                "url": final_url, "title": "", "content": "", "raw_chars": 0,
                                "compressed": False, "cached": False,
                                "elapsed_ms": int((time.monotonic() - t0) * 1000),
                                "error": f"不支持抓取二进制内容（{content_type.split(';')[0]}）。",
                            }
                        async for chunk in r.aiter_bytes():
                            body_bytes.extend(chunk)
                            if len(body_bytes) >= _MAX_FETCH_BYTES:
                                break
                        resp = r
                        break
                if resp is None:
                    return {
                        "url": cur_url, "title": "", "content": "", "raw_chars": 0,
                        "compressed": False, "cached": False,
                        "elapsed_ms": int((time.monotonic() - t0) * 1000),
                        "error": "重定向次数过多，已停止抓取。",
                    }
        except httpx.HTTPStatusError as e:
            code = e.response.status_code if e.response is not None else 0
            msg = (
                f"目标网页限制直接读取（HTTP {code}），可参考搜索摘要或换另一条链接。"
                if code in (401, 403, 429, 521)
                else f"网页返回状态异常（HTTP {code}）。"
            )
            return {
                "url": final_url, "title": "", "content": "", "raw_chars": 0,
                "compressed": False, "cached": False,
                "elapsed_ms": int((time.monotonic() - t0) * 1000),
                "error": msg,
            }
        except Exception as e:  # noqa: BLE001
            return {
                "url": final_url, "title": "", "content": "", "raw_chars": 0,
                "compressed": False, "cached": False,
                "elapsed_ms": int((time.monotonic() - t0) * 1000),
                "error": f"网页请求失败：{str(e)[:120]}",
            }

        raw_text = bytes(body_bytes).decode("utf-8", errors="ignore")
        if "text/plain" in content_type or "text/markdown" in content_type or "application/json" in content_type:
            title = urlparse(final_url).netloc
            full_md = raw_text.strip()
        else:
            title, full_md = _extract_markdown_from_html(raw_text, final_url)

        if len(full_md) > 40_000:
            full_md = full_md[:40_000]
        _FETCH_CACHE.set(cache_key, (final_url, title, full_md), ttl_sec=cfg.cache_ttl_sec)

    raw_chars = len(full_md)
    if not full_md:
        return {
            "url": final_url, "title": title, "content": "", "raw_chars": 0,
            "compressed": False, "cached": cached,
            "elapsed_ms": int((time.monotonic() - t0) * 1000),
            "error": "网页正文为空（可能为纯前端动态渲染站点）。",
        }

    compressed = False
    out_content = full_md
    if raw_chars > limit:
        window = _select_relevant_excerpt(full_md, question, max(limit * 2, 6000))
        if do_compress and question.strip():
            llm_out = await _llm_compress_excerpt(title, final_url, window, question, limit)
            if llm_out:
                out_content = llm_out
                compressed = True
            else:
                out_content = _select_relevant_excerpt(full_md, question, limit)
        else:
            out_content = _select_relevant_excerpt(full_md, question, limit)

    return {
        "url": final_url,
        "title": title,
        "content": out_content,
        "raw_chars": raw_chars,
        "compressed": compressed,
        "cached": cached,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "error": None,
    }


# ---------------------------------------------------------------------------
# 8. 统一多源搜索主入口（search）
# ---------------------------------------------------------------------------
async def _run_free_multi(
    query: str,
    max_results: int,
    topic: str,
    allowed_domains: list[str] | None,
    blocked_domains: list[str] | None,
) -> tuple[list[SearchHit], list[str]]:
    """并发多源竞速检索：快速双源齐备即提前收口，彻底避免被单一慢源拖死。"""
    coro_map: dict[str, Any] = {
        "ddgs_yahoo": _search_ddgs_backend("yahoo", query, max_results),
        "ddgs_bing": _search_ddgs_backend("bing", query, max_results),
        "wikipedia": _search_wikipedia(query, max_results),
        "baidu": _search_baidu(query, max_results),
    }
    if (topic == "academic" or _ACADEMIC_HINT_RE.search(query)) and not _EXERCISE_HINT_RE.search(query):
        coro_map["arxiv"] = _search_arxiv(query, max_results)

    tasks: dict[asyncio.Task, str] = {
        asyncio.create_task(coro): name for name, coro in coro_map.items()
    }
    pending = set(tasks.keys())
    source_lists: list[list[SearchHit]] = []
    used_sources: list[str] = []
    t_start = time.monotonic()
    hard_deadline = t_start + 4.4

    try:
        while pending:
            rem = hard_deadline - time.monotonic()
            if rem <= 0:
                break
            done, pending = await asyncio.wait(pending, timeout=min(rem, 0.8), return_when=asyncio.FIRST_COMPLETED)
            for tk in done:
                name = tasks[tk]
                try:
                    out = tk.result()
                except Exception:  # noqa: BLE001
                    out = []
                if isinstance(out, list) and out and _batch_matches_query(out, query):
                    source_lists.append(out)
                    used_sources.append(name)
            elapsed = time.monotonic() - t_start
            # 已有 >= 2 个有效相关源返回且结果充足，同时已过 1.4s 竞速窗口 → 立即收口提速
            total_raw = sum(len(x) for x in source_lists)
            if len(used_sources) >= 2 and total_raw >= max_results + 2 and elapsed >= 1.4:
                break
            if len(used_sources) >= 1 and total_raw >= max_results and elapsed >= 2.6:
                break
    finally:
        for tk in pending:
            tk.cancel()

    fused = _fuse_hits(
        source_lists,
        max_results=max_results,
        query=query,
        allowed_domains=allowed_domains,
        blocked_domains=blocked_domains,
    )
    return fused, used_sources


async def search(
    query: str,
    *,
    max_results: int | None = None,
    topic: str = "general",
    allowed_domains: list[str] | None = None,
    blocked_domains: list[str] | None = None,
    mode_override: str | None = None,
    searxng_override: str | None = None,
    enrich_top: int = 0,
    bypass_cache: bool = False,
) -> dict[str, Any]:
    """知络统一异步联网搜索入口（免费默认可用 + 可选 SearXNG / Tavily + 15 分钟缓存）。"""
    t0 = time.monotonic()
    q = str(query or "").strip()
    if not q:
        return {"results": [], "provider_used": "none", "cached": False, "elapsed_ms": 0, "warnings": ["搜索词不能为空。"]}

    cfg = get_web_config()
    eff_mode = (mode_override or cfg.mode or "auto").strip().lower()
    if eff_mode not in VALID_MODES:
        eff_mode = "auto"
    if eff_mode == "off":
        return {
            "results": [],
            "provider_used": "off",
            "cached": False,
            "elapsed_ms": 0,
            "warnings": ["联网搜索已在设置中关闭。"],
        }

    searx_url = sanitize_searxng_url(searxng_override) if searxng_override is not None else cfg.searxng_url
    budget_spec = BUDGET_SPECS[cfg.budget]
    limit = max(1, min(12, int(max_results or budget_spec["max_results"])))
    snippet_cap = budget_spec["snippet_chars"]

    norm_allowed = sorted({str(d).lower().strip() for d in (allowed_domains or []) if str(d).strip()})
    norm_blocked = sorted({str(d).lower().strip() for d in (blocked_domains or []) if str(d).strip()})
    cache_key = f"s:{eff_mode}:{searx_url}:{topic}:{limit}:{enrich_top}:{','.join(norm_allowed)}:{','.join(norm_blocked)}:{q.lower()}"

    if not bypass_cache:
        cached_val = _SEARCH_CACHE.get(cache_key)
        if cached_val is not None:
            return {**cached_val, "cached": True, "elapsed_ms": int((time.monotonic() - t0) * 1000)}

    warnings: list[str] = []
    hits: list[SearchHit] = []
    provider_used = ""

    if eff_mode == "tavily":
        if not cfg.tavily_api_key:
            warnings.append("当前模式为仅使用 Tavily，但尚未配置 Tavily API Key。")
        else:
            hits = await _search_tavily(cfg.tavily_api_key, q, limit, norm_allowed, norm_blocked)
            provider_used = "tavily"
    elif eff_mode == "searxng":
        if searx_url:
            raw_sx = await _search_searxng(searx_url, q, limit, topic)
            hits = _fuse_hits([raw_sx], max_results=limit, allowed_domains=norm_allowed, blocked_domains=norm_blocked)
            if hits:
                provider_used = "searxng"
            else:
                warnings.append("自建 SearXNG 暂未返回结果，已自动回退免费多源。")
        else:
            warnings.append("尚未填自建 SearXNG 地址，已自动使用免费多源。")
        if not hits:
            hits, used = await _run_free_multi(q, limit, topic, norm_allowed, norm_blocked)
            provider_used = f"free({','.join(used)})" if used else "free(none)"
    elif eff_mode == "free":
        hits, used = await _run_free_multi(q, limit, topic, norm_allowed, norm_blocked)
        provider_used = f"free({','.join(used)})" if used else "free(none)"
    else:
        # auto 模式：优先自建 SearXNG → 零配置免费多源并行 → 已配 Tavily 兜底
        if searx_url:
            raw_sx = await _search_searxng(searx_url, q, limit, topic)
            hits = _fuse_hits([raw_sx], max_results=limit, allowed_domains=norm_allowed, blocked_domains=norm_blocked)
            if hits:
                provider_used = "searxng"
        if not hits:
            hits, used = await _run_free_multi(q, limit, topic, norm_allowed, norm_blocked)
            if hits:
                provider_used = f"free({','.join(used)})"
        if not hits and cfg.tavily_api_key:
            hits = await _search_tavily(cfg.tavily_api_key, q, limit, norm_allowed, norm_blocked)
            if hits:
                provider_used = "tavily"

    # 可选并发提纯前 N 条网页正文（用于经典题抽取等需要完整题干解析的场景）
    if hits and enrich_top > 0:
        targets = hits[: min(enrich_top, len(hits))]
        enrich_coros = [
            fetch(h.url, question=q, max_chars=1600, use_llm_compress=False, timeout=4.2)
            for h in targets
            if not h.content
        ]
        if enrich_coros:
            fetched_list = await asyncio.gather(*enrich_coros, return_exceptions=True)
            f_idx = 0
            for h in targets:
                if h.content:
                    continue
                res = fetched_list[f_idx]
                f_idx += 1
                if isinstance(res, dict) and res.get("content"):
                    h.content = str(res["content"])[:1600]

    serialized = [
        {
            "title": h.title[:200],
            "url": h.url,
            "snippet": h.snippet[:snippet_cap],
            "content": (h.content or h.snippet)[:1600],
            "source": h.source,
        }
        for h in hits[:limit]
    ]

    out = {
        "results": serialized,
        "provider_used": provider_used or "none",
        "cached": False,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "warnings": warnings,
    }
    if serialized:
        _SEARCH_CACHE.set(cache_key, out, ttl_sec=cfg.cache_ttl_sec)
    return out


async def test_connectivity(
    *,
    mode: str | None = None,
    searxng_url: str | None = None,
) -> dict[str, Any]:
    """供设置页「测试联网」按钮调用的轻量自检。"""
    res = await search(
        "傅里叶变换 定义",
        max_results=3,
        topic="general",
        mode_override=mode,
        searxng_override=searxng_url,
        bypass_cache=True,
    )
    ok = bool(res.get("results"))
    return {
        "ok": ok,
        "provider_used": res.get("provider_used", "none"),
        "count": len(res.get("results") or []),
        "elapsed_ms": res.get("elapsed_ms", 0),
        "warnings": res.get("warnings") or [],
        "sample_title": (res["results"][0]["title"] if ok else ""),
    }
