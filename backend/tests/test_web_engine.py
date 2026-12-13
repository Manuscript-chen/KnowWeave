"""统一免费联网搜索与网页提纯引擎（web_engine + tools + preferences）单元测试。"""
from __future__ import annotations

import asyncio
import base64

import pytest

from app.harness import tools, web_engine


def test_bing_redirect_decode_and_canonicalize():
    real_url = "https://docs.python.org/3/library/asyncio.html?utm_source=bing&lang=zh#top"
    b64 = base64.urlsafe_b64encode(real_url.encode("utf-8")).decode("ascii").rstrip("=")
    wrapped = f"https://www.bing.com/ck/a?!&&p=123&u=a1{b64}&ntb=1"
    decoded = web_engine._decode_bing_redirect(wrapped)
    assert decoded == real_url
    canon = web_engine.canonicalize_url(wrapped)
    assert canon == "https://docs.python.org/3/library/asyncio.html?lang=zh"


def test_ssrf_guard_blocks_local_private_and_literal_fake_ip():
    blocked_urls = [
        "",
        "file:///etc/passwd",
        "ftp://example.com/a",
        "http://localhost:8765/api/system/preferences",
        "http://127.0.0.1:8765/",
        "http://[::1]:8765/",
        "http://192.168.1.10/admin",
        "http://10.0.0.1/internal",
        "http://172.16.0.5/",
        "http://169.254.169.254/latest/meta-data/",
        "http://198.18.0.10/direct-literal",
        "http://mybox.local/secret",
    ]
    for u in blocked_urls:
        ok, err = web_engine.validate_public_url(u, resolve_dns=False)
        assert not ok, f"Should block {u}"
        assert err

    # 公网 IP 字面量允许
    ok_pub, _ = web_engine.validate_public_url("https://1.1.1.1/dns-query", resolve_dns=False)
    assert ok_pub
    # 代理 TUN Fake-IP 仅允许外部域名 DNS 解析场景，禁止直接字面 IP
    assert web_engine._is_forbidden_ip("198.18.1.24", allow_tun_fake_ip=False) is True
    assert web_engine._is_forbidden_ip("198.18.1.24", allow_tun_fake_ip=True) is False
    assert web_engine._is_forbidden_ip("127.0.0.1", allow_tun_fake_ip=True) is True
    assert web_engine._is_forbidden_ip("192.168.1.2", allow_tun_fake_ip=True) is True


def test_rrf_fusion_dedup_and_domain_filters():
    a = [
        web_engine.SearchHit("Doc A", "https://docs.python.org/3/tutorial?utm_source=x", "short", "bing"),
        web_engine.SearchHit("Spam B", "https://spam.example.com/p1", "spam", "bing"),
    ]
    b = [
        web_engine.SearchHit("Doc A Full", "https://docs.python.org/3/tutorial/", "much longer rich snippet", "ddgs"),
        web_engine.SearchHit("Arxiv C", "https://arxiv.org/abs/2401.00001", "paper abstract", "arxiv"),
    ]
    fused = web_engine._fuse_hits([a, b], max_results=5, blocked_domains=["spam.example.com"])
    assert len(fused) == 2
    assert fused[0].url == "https://docs.python.org/3/tutorial"
    assert "bing" in fused[0].source and "ddgs" in fused[0].source
    assert fused[0].snippet == "much longer rich snippet"

    only_arxiv = web_engine._fuse_hits([a, b], max_results=5, allowed_domains=["arxiv.org"])
    assert [x.url for x in only_arxiv] == ["https://arxiv.org/abs/2401.00001"]

    # 诱饵页整批与查询零重叠时必须整批拦截
    decoy_batch = [
        web_engine.SearchHit("Bilibili 大会员还值得开吗", "https://zhihu.com/question/1", "视频会员折扣", "bing"),
        web_engine.SearchHit("Z-Library 镜像入口", "https://v2ex.com/t/999", "电子书下载", "bing"),
    ]
    real_batch = [
        web_engine.SearchHit("傅里叶变换 - Wikipedia", "https://zh.wikipedia.org/wiki/傅里叶变换", "傅里叶变换把时间域信号分解到频域", "wikipedia"),
    ]
    clean = web_engine._fuse_hits([decoy_batch, real_batch], max_results=5, query="傅里叶变换 定义")
    assert len(clean) == 1
    assert "傅里叶变换" in clean[0].title


def test_html_extraction_and_focused_excerpt():
    sample_html = (
        "<html><head><title>STM32 DMA 原理</title></head><body>"
        "<nav>首页 菜单 登录</nav>"
        "<article><h1>STM32 DMA 双缓冲</h1>"
        "<p>DMA 双缓冲（Double Buffer Mode）通过两个内存地址指针 M0AR 和 M1AR 交替传输，实现零拷贝连续采样。</p>"
        "<p>在 CT 位切换时硬件自动触发传输完成中断，CPU 可安心处理另一块缓冲区数据。</p>"
        "</article></body></html>"
    )
    title, md = web_engine._extract_markdown_from_html(sample_html, "https://example.org/stm32-dma")
    assert "STM32" in title
    assert "M0AR" in md and "M1AR" in md

    long_doc = "\n\n".join(
        [f"第 {i} 段无关背景介绍。" * 25 for i in range(12)]
        + ["核心机制：Dijkstra 算法要求所有边权非负，利用最小堆维护当前最短距离估计。"]
        + [f"第 {i} 段尾部补充说明。" * 25 for i in range(12)]
    )
    excerpt = web_engine._select_relevant_excerpt(long_doc, "Dijkstra 为什么要求边权非负", max_chars=450)
    assert len(excerpt) <= 460
    assert "Dijkstra" in excerpt and "非负" in excerpt


def test_search_cache_circuit_breaker_and_off_mode(monkeypatch):
    web_engine.clear_cache()
    web_engine.reset_breakers()

    calls = {"n": 0}

    async def fake_multi(query, max_results, topic, allowed_domains, blocked_domains):
        calls["n"] += 1
        return [
            web_engine.SearchHit("FFT Notes", "https://example.org/fft", "Fast Fourier Transform overview", "bing")
        ], ["bing"]

    monkeypatch.setattr(web_engine, "_run_free_multi", fake_multi)

    r1 = asyncio.run(web_engine.search("FFT 原理", mode_override="free"))
    assert len(r1["results"]) == 1
    assert r1["cached"] is False
    assert calls["n"] == 1

    # 第二次相同查询直接命中 15 分钟缓存
    r2 = asyncio.run(web_engine.search("FFT 原理", mode_override="free"))
    assert r2["cached"] is True
    assert calls["n"] == 1

    # 关闭模式不触发网络请求
    r_off = asyncio.run(web_engine.search("FFT 原理", mode_override="off"))
    assert r_off["results"] == []
    assert r_off["provider_used"] == "off"

    # 熔断器 3 次失败后开启，reset 后恢复
    for _ in range(3):
        web_engine._BREAKER.record_failure("test_src")
    assert web_engine._BREAKER.is_open("test_src") is True
    web_engine.reset_breakers()
    assert web_engine._BREAKER.is_open("test_src") is False


def test_web_tools_and_paired_discovery(monkeypatch):
    web_engine.clear_cache()

    async def fake_search(*args, **kwargs):
        return {
            "results": [
                {"title": "RTOS 指南", "url": "https://example.org/rtos", "snippet": "FreeRTOS 调度原理", "content": "", "source": "bing"}
            ],
            "provider_used": "free(bing)",
            "cached": False,
            "elapsed_ms": 120,
            "warnings": [],
        }

    async def fake_fetch(url, **kwargs):
        return {
            "url": url,
            "title": "RTOS 指南",
            "content": "FreeRTOS 使用优先级抢占式调度器。",
            "raw_chars": 300,
            "compressed": False,
            "cached": False,
            "elapsed_ms": 95,
            "error": None,
        }

    monkeypatch.setattr(web_engine, "search", fake_search)
    monkeypatch.setattr(web_engine, "fetch", fake_fetch)

    ctx = tools.ToolContext()
    # 解锁 web_search 自动连带解锁 web_fetch
    disc_out = asyncio.run(tools.execute("discover_extra_tools", {"tool_name": "web_search"}, ctx))
    assert "web_search" in disc_out and "web_fetch" in disc_out
    unlocked_names = [s.name for s in ctx.extra.get("unlocked_cold_tools", [])]
    assert "web_search" in unlocked_names and "web_fetch" in unlocked_names

    s_out = asyncio.run(tools.execute("web_search", {"query": "FreeRTOS 调度"}, ctx))
    assert "[1] RTOS 指南" in s_out
    assert "free(bing)" in s_out
    assert len(ctx.sources) == 1

    f_out = asyncio.run(tools.execute("web_fetch", {"url": "https://example.org/rtos", "question": "调度方式"}, ctx))
    assert "抢占式调度器" in f_out


def test_preferences_web_search_roundtrip(client):
    r = client.get("/api/system/preferences")
    assert r.status_code == 200
    data = r.json()
    assert data["web_search"]["mode"] == "auto"
    assert data["web_search"]["budget"] == "medium"
    assert "web_search_status" in data

    r2 = client.put(
        "/api/system/preferences",
        json={
            "web_search": {
                "mode": "searxng",
                "budget": "high",
                "searxng_url": "http://127.0.0.1:8088/",
                "fetch_compress": False,
            }
        },
    )
    assert r2.status_code == 200
    ws = r2.json()["web_search"]
    assert ws["mode"] == "searxng"
    assert ws["budget"] == "high"
    assert ws["searxng_url"] == "http://127.0.0.1:8088"
    assert ws["fetch_compress"] is False

    # 非法协议会被清理为空字符串
    r3 = client.put(
        "/api/system/preferences",
        json={"web_search": {"mode": "auto", "searxng_url": "javascript:alert(1)"}},
    )
    assert r3.status_code == 200
    assert r3.json()["web_search"]["searxng_url"] == ""

    rc = client.post("/api/system/web-search/clear-cache", json={})
    assert rc.status_code == 200
    assert rc.json()["ok"] is True
