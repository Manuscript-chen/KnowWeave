"""笔记库内核测试（SPEC §1）：解析器、增量索引、双链解析、反链、重命名同步、全文/语义/混合搜索、路径安全、API。"""
import asyncio
import pytest

from app.vault import parser, store


def test_parse_markdown_features():
    md = """---
title: 傅里叶级数
tags: [数学, 信号/频域]
aliases:
  - Fourier Series
  - 三角级数
status: learning
mastery: 0.6
---
# 傅里叶级数

正文引用 [[泰勒展开#幂级数|泰勒]] 与嵌入 ![[三角函数正交性]]，还有块引用 [[欧拉公式^rot1]]。
行内标签 #微积分 #数学/级数 ，代码块内不应解析：
```python
x = "[[假链接]] #假标签"
```
这是带块标识的定理结论 ^thm-dirichlet
"""
    p = parser.parse_markdown(md, "数学/傅里叶级数.md")
    assert p["title"] == "傅里叶级数"
    assert "数学" in p["tags"] and "信号/频域" in p["tags"] and "微积分" in p["tags"] and "数学/级数" in p["tags"]
    assert "假标签" not in p["tags"]
    assert "Fourier Series" in p["aliases"]
    targets = [l["target"] for l in p["links"]]
    assert "泰勒展开" in targets and "三角函数正交性" in targets and "欧拉公式" in targets
    assert "假链接" not in targets
    assert "thm-dirichlet" in p["blocks"]


def test_store_crud_links_and_rename():
    store.write_note("数学/泰勒展开.md", frontmatter={"title": "泰勒展开", "aliases": ["Taylor"]}, body="基础级数。")
    store.write_note("数学/傅里叶级数.md", frontmatter={"title": "傅里叶级数"}, body="对比 [[Taylor]] 与 [[泰勒展开]]。")
    store.write_note("物理/简谐振动.md", frontmatter={"title": "简谐振动"}, body="复杂周期运动可用傅里叶级数分解。")

    assert store.resolve_link("Taylor") == "数学/泰勒展开.md"
    bl = store.backlinks("数学/泰勒展开.md")
    assert any(b["src"] == "数学/傅里叶级数.md" for b in bl)

    unlinked = store.unlinked_mentions("数学/傅里叶级数.md")
    assert any(u["src"] == "物理/简谐振动.md" for u in unlinked)

    store.rename_note("数学/泰勒展开.md", "数学/泰勒级数.md")
    updated = store.read_note("数学/傅里叶级数.md")
    assert "泰勒级数" in updated["content"]


def test_search_and_security():
    store.create_note("正交投影原理", "内积空间中的最小二乘逼近与傅里叶系数", folder="数学")
    store.create_note("体温稳态调节", "下丘脑负反馈控制机制", folder="生物")

    fts = store.search("傅里叶系数")
    assert fts and "正交投影原理" in fts[0]["title"]
    short = store.search("内积")
    assert short and "正交投影原理" in short[0]["title"]

    sem = asyncio.run(store.semantic_search("正交内积与傅里叶", k=2))
    assert sem and sem[0]["path"].startswith("数学/")
    hyb = asyncio.run(store.hybrid_search("傅里叶系数", k=2))
    assert hyb

    with pytest.raises(ValueError):
        store.write_note("../escape.md", "bad")


def test_notes_api_and_canvas(client):
    r = client.post("/api/notes/create", json={"title": "欧拉恒等式", "body": "$$e^{i\\pi}+1=0$$", "folder": "数学"})
    assert r.status_code == 200
    path = r.json()["path"]
    assert client.get("/api/notes/tree").json()
    assert client.get("/api/notes/read", params={"path": path}).json()["title"] == "欧拉恒等式"
    assert client.patch("/api/notes/frontmatter", json={"path": path, "changes": {"status": "mastered"}}).status_code == 200
    assert client.get("/api/notes/search", params={"q": "欧拉", "mode": "hybrid"}).status_code == 200
    assert client.put("/api/notes/canvas", json={"path": "思维白板", "data": {"nodes": [{"id": "1", "type": "text", "text": "欧拉", "x": 0, "y": 0, "width": 200, "height": 80}], "edges": []}}).status_code == 200
    assert len(client.get("/api/notes/canvas").json()["canvases"]) == 1
