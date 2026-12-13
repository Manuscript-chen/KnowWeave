"""知识库 RAG 模块测试（全部使用离线模拟模型，不依赖其他并行模块）。"""
from __future__ import annotations

import asyncio
import io
import json
import sys
import types
import zipfile

import numpy as np
import pytest

from app import db
from app.providers import mock as mock_mod
from app.rag import ingest, kb, verify
from app.util import cosine, from_blob


# ------------------------------------------------------------------ 构造测试文件
def make_docx(paragraphs: list[tuple[str, str | None]]) -> bytes:
    """最小 docx：只含 [Content_Types].xml 与 word/document.xml。paragraphs: [(文本, 样式或 None)]"""
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = ""
    for text, style in paragraphs:
        ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        half = len(text) // 2  # 拆成两个 run，验证 run 拼接
        body += f"<w:p>{ppr}<w:r><w:t>{text[:half]}</w:t></w:r><w:r><w:t>{text[half:]}</w:t></w:r></w:p>"
    xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def make_pdf(pages: list[str]) -> bytes:
    """手工构造含 Helvetica 文本的最小 PDF（仅 ASCII）。"""
    n = len(pages)
    objs: dict[int, bytes] = {1: b"<< /Type /Catalog /Pages 2 0 R >>",
                              3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"}
    kids = []
    for i, text in enumerate(pages):
        p, c = 4 + 2 * i, 5 + 2 * i
        kids.append(f"{p} 0 R")
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
        objs[p] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                   f"/Resources << /Font << /F1 3 0 R >> >> /Contents {c} 0 R >>").encode()
        objs[c] = b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"
    objs[2] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {n} >>".encode()
    out = b"%PDF-1.4\n"
    offsets = {}
    for num in sorted(objs):
        offsets[num] = len(out)
        out += f"{num} 0 obj\n".encode() + objs[num] + b"\nendobj\n"
    xref = len(out)
    size = max(objs) + 1
    out += f"xref\n0 {size}\n0000000000 65535 f \n".encode()
    out += "".join(f"{offsets[i]:010d} 00000 n \n" for i in range(1, size)).encode()
    out += f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


FOURIER = ("# 傅里叶级数\n\n傅里叶级数把周期函数展开为正弦和余弦函数的无穷级数。"
           "系数 a_n 与 b_n 通过在一个周期上积分求得。\n\n"
           "狄利克雷条件保证了傅里叶级数在连续点收敛到函数值，在间断点收敛到左右极限的平均值。")
BIOLOGY = ("# 体温调节\n\n人体通过下丘脑调节体温。天气炎热时皮肤血管舒张、汗腺分泌增加，"
           "从而增加散热。寒冷时骨骼肌战栗产热，甲状腺激素分泌增加。")


def run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------ 抽取
def test_extract_text_formats():
    assert ingest.extract_text("a.md", "# 标题\n\n正文".encode()) == [{"text": "# 标题\n\n正文", "page": None}]
    assert ingest.extract_text("b.TXT", "你好".encode("gb18030"))[0]["text"] == "你好"
    assert ingest.extract_text("c.txt", b"") == []

    html = ("<html><head><title>T</title><style>.x{color:red}</style></head><body>"
            "<h1>标题</h1><p>第一段&amp;实体</p><script>alert(1)</script><ul><li>项一</li><li>项二</li></ul>"
            "</body></html>")
    t = ingest.extract_text("page.html", html.encode())[0]["text"]
    assert "标题" in t and "第一段&实体" in t and "项二" in t
    assert "alert" not in t and "color" not in t and "<" not in t

    docx = make_docx([("线性代数", "Heading1"), ("矩阵乘法满足结合律。", None), ("但不满足交换律。", None)])
    d = ingest.extract_text("m.docx", docx)
    assert len(d) == 1 and d[0]["page"] is None
    assert d[0]["text"].startswith("# 线性代数")
    assert "矩阵乘法满足结合律。" in d[0]["text"] and "但不满足交换律。" in d[0]["text"]

    csv_t = ingest.extract_text("s.csv", "名称,公式\n欧拉公式,e^{ix}=cos x + i sin x\n勾股定理,a²+b²=c²\n".encode())[0]["text"]
    assert "名称: 欧拉公式" in csv_t and "公式: a²+b²=c²" in csv_t

    js = json.dumps([{"name": "导数", "def": "变化率"}, {"name": "积分", "tags": ["面积", "累积"]}],
                    ensure_ascii=False).encode()
    jt = ingest.extract_text("d.json", js)[0]["text"]
    assert "name: 导数" in jt and "tags[1]: 累积" in jt
    nested = ingest.extract_text("n.json", b'{"a": {"b": 1}}')[0]["text"]
    assert nested == "a.b: 1"

    with pytest.raises(ValueError):
        ingest.extract_text("x.exe", b"MZ")
    with pytest.raises(ValueError):
        ingest.extract_text("bad.json", b"{oops")
    with pytest.raises(ValueError):
        ingest.extract_text("bad.docx", b"not a zip")
    # 路径成分被剥离，扩展名判定基于文件名
    assert ingest.safe_basename("../../etc/passwd.txt") == "passwd.txt"
    assert ingest.safe_basename("..\\..\\x.md") == "x.md"


def test_extract_pdf_pages():
    pdf = make_pdf(["Fourier series page one", "Second page about convergence"])
    try:
        pages = ingest.extract_text("book.pdf", pdf)
    except ValueError as e:  # pragma: no cover - pypdf 版本差异
        pytest.skip(f"pypdf 无法解析手工 PDF：{e}")
    if not pages:
        pytest.skip("pypdf 未从手工 PDF 中抽取到文本")
    assert [p["page"] for p in pages] == [1, 2]
    assert "Fourier" in pages[0]["text"] and "convergence" in pages[1]["text"]
    with pytest.raises(ValueError):
        ingest.extract_text("broken.pdf", b"%PDF-1.4 garbage")


# ------------------------------------------------------------------ CRUD 与入库
def test_kb_crud_and_cascade():
    a = kb.create_kb("高数教材", "教材", chunk_size=300)
    assert a["chunk_size"] == 300 and a["allow_cloud"] is True and a["contextual"] is False
    with pytest.raises(ValueError):
        kb.create_kb("  ")
    with pytest.raises(ValueError):
        kb.create_kb("x", chunk_size=10)
    b = kb.update_kb(a["id"], {"name": "高数", "contextual": True, "unknown": 1})
    assert b["name"] == "高数" and b["contextual"] is True
    with pytest.raises(ValueError):
        kb.update_kb("nope", {"name": "x"})
    with pytest.raises(ValueError):
        kb.update_kb(a["id"], {"chunk_size": 99999})

    kb.update_kb(a["id"], {"contextual": False})
    doc = run(kb.add_document(a["id"], "傅里叶", text=FOURIER))
    assert doc["chunk_count"] >= 1 and doc["kb_id"] == a["id"]
    listed = kb.list_kbs()[0]
    assert listed["doc_count"] == 1 and listed["chunk_count"] == doc["chunk_count"]
    assert kb.list_documents(a["id"])[0]["id"] == doc["id"]

    assert kb.delete_kb(a["id"]) is True
    assert kb.get_kb(a["id"]) is None
    assert db.q1("SELECT COUNT(*) n FROM documents")["n"] == 0
    assert db.q1("SELECT COUNT(*) n FROM chunks")["n"] == 0
    assert db.q1("SELECT COUNT(*) n FROM chunks_fts")["n"] == 0
    assert kb.delete_kb(a["id"]) is False


def test_add_document_chunks_and_embeddings(monkeypatch):
    a = kb.create_kb("长文", chunk_size=100)
    long_text = "\n\n".join(f"第{i}段：傅里叶变换把信号从时域变换到频域，频谱分析是其重要应用。" * 3 for i in range(12))
    doc = run(kb.add_document(a["id"], "", text=long_text, source="manual"))
    assert doc["title"].startswith("第0段")  # 未给标题时取首行
    rows = db.q("SELECT * FROM chunks WHERE doc_id=? ORDER BY ord", (doc["id"],))
    assert len(rows) > 3 and [r["ord"] for r in rows] == list(range(len(rows)))
    # 未配置真实嵌入模型时：chunks.embedding 为 NULL（零 mock_embed 伪向量写入）
    assert doc["meta"]["embed"] == "keyword_only"
    for r in rows:
        assert r["embedding"] is None
        assert r["context"] is None
    assert db.q1("SELECT COUNT(*) n FROM chunks_fts WHERE kb_id=?", (a["id"],))["n"] == len(rows)
    ch = kb.get_chunk(rows[0]["id"])
    assert ch["title"] == doc["title"] and ch["kb_name"] == "长文" and "embedding" not in ch

    # 配置真实嵌入模型时：写入真实向量
    from app.providers import registry
    real_m = registry.save_model(
        {"name": "Test Real Embed", "provider": "openai", "base_url": "https://api.openai.com/v1", "model": "text-embedding-3-small", "enabled": 1},
        model_id="rag_test_real_emb",
    )
    registry.set_route("embed", real_m["id"])

    async def _fake_embed(self, texts):
        return [[0.2, 0.4, 0.6, 0.8] for _ in texts]

    monkeypatch.setattr(registry.LLM, "embed", _fake_embed)
    d2 = run(kb.add_document(a["id"], "", filename="线代.docx", data=make_docx([("矩阵的秩等于线性无关行的个数。", None)])))
    assert d2["title"] == "线代" and d2["mime"].endswith("document") and d2["meta"]["embed"] == "route"
    d2_rows = db.q("SELECT embedding FROM chunks WHERE doc_id=?", (d2["id"],))
    assert d2_rows and len(from_blob(d2_rows[0]["embedding"])) == 4
    with pytest.raises(ValueError):
        run(kb.add_document(a["id"], "空", text="   "))
    with pytest.raises(ValueError):
        run(kb.add_document(a["id"], "缺数据", filename="a.txt"))
    with pytest.raises(ValueError):
        run(kb.add_document("missing", "x", text="abc"))

    assert kb.delete_document(doc["id"]) is True
    assert db.q1("SELECT COUNT(*) n FROM chunks WHERE doc_id=?", (doc["id"],))["n"] == 0
    assert db.q1("SELECT COUNT(*) n FROM chunks_fts WHERE kb_id=?", (a["id"],))["n"] == d2["chunk_count"]
    assert kb.delete_document(doc["id"]) is False


def test_contextual_prefix(monkeypatch):
    from app.providers import registry
    real_m = registry.save_model(
        {"name": "Test Ctx Embed", "provider": "openai", "base_url": "https://api.openai.com/v1", "model": "text-embedding-3-small", "enabled": 1},
        model_id="rag_ctx_real_emb",
    )
    registry.set_route("embed", real_m["id"])
    captured: list[str] = []

    async def _fake_embed(self, texts):
        captured.extend(texts)
        return [mock_mod.mock_embed(t) for t in texts]

    monkeypatch.setattr(registry.LLM, "embed", _fake_embed)
    a = kb.create_kb("上下文", contextual=True)
    doc = run(kb.add_document(a["id"], "傅里叶分析讲义", text=FOURIER))
    rows = db.q("SELECT * FROM chunks WHERE doc_id=?", (doc["id"],))
    assert rows and doc["meta"]["contextual"] == "ok"
    for r in rows:
        assert r["context"] and "傅里叶分析讲义" in r["context"]
        # 嵌入文本 = context + text
        expected_txt = f"{r['context']}\n{r['text']}"
        assert expected_txt in captured
        expect = mock_mod.mock_embed(expected_txt)
        assert cosine(from_blob(r["embedding"]), expect) > 0.999
    fts = db.q1("SELECT text FROM chunks_fts WHERE chunk_id=?", (rows[0]["id"],))
    assert fts["text"].startswith(rows[0]["context"])


def test_no_cloud_kb_skips_contextualize(monkeypatch):
    from app.providers import registry
    cloud_m = registry.save_model(
        {"name": "Cloud Embed", "provider": "openai", "base_url": "https://api.openai.com/v1", "model": "text-embedding-3-small", "enabled": 1},
        model_id="rag_cloud_emb_priv",
    )
    registry.set_route("embed", cloud_m["id"])
    monkeypatch.setattr(kb, "_is_cloud", lambda model: True)  # 假装路由到云端模型
    a = kb.create_kb("私密", allow_cloud=False, contextual=True)
    doc = run(kb.add_document(a["id"], "私密资料", text=BIOLOGY))
    assert doc["meta"]["contextual"] == "skipped_no_cloud" and doc["meta"]["embed"] == "deferred_no_cloud"
    assert all(r["context"] is None and r["embedding"] is None for r in db.q("SELECT context, embedding FROM chunks WHERE doc_id=?", (doc["id"],)))
    # 检索仍可用（本地 FTS5/BM25）；重排对其片段使用本地分
    res = run(kb.search("下丘脑调节体温", [a["id"]], k=3, rerank=True))
    assert res and res[0]["doc_id"] == doc["id"] and "rerank_score" in res[0]


# ------------------------------------------------------------------ 检索
def _two_doc_kb():
    a = kb.create_kb("混合")
    d1 = run(kb.add_document(a["id"], "傅里叶", text=FOURIER))
    d2 = run(kb.add_document(a["id"], "体温", text=BIOLOGY))
    return a, d1, d2


def test_hybrid_search_basic():
    a, d1, d2 = _two_doc_kb()
    res = run(kb.search("傅里叶级数的收敛条件是什么", k=5))
    assert res and res[0]["doc_id"] == d1["id"]
    top = res[0]
    for key in ("id", "kb_id", "kb_name", "doc_id", "title", "text", "page", "score"):
        assert key in top
    assert top["source_type"] == "kb" and top["kb_name"] == "混合" and top["score"] > 0
    res2 = run(kb.search("汗腺分泌与散热", [a["id"]], k=2))
    assert res2[0]["doc_id"] == d2["id"]
    # 短查询（trigram 不可用）退回 LIKE
    assert any(r["doc_id"] == d1["id"] for r in run(kb.search("系数", k=3)))
    # kb_ids=[] 不检索知识库；未知 id 被忽略
    assert run(kb.search("傅里叶", [], k=3)) == []
    assert run(kb.search("傅里叶", ["nope"], k=3)) == []
    with pytest.raises(ValueError):
        run(kb.search("  "))
    with pytest.raises(ValueError):
        run(kb.search("x", k=0))


def test_rrf_fusion(monkeypatch):
    a, d1, d2 = _two_doc_kb()
    ids = [r["id"] for r in db.q("SELECT id FROM chunks ORDER BY doc_id, ord")]
    assert len(ids) >= 2
    x, y = ids[0], ids[-1]
    others = [i for i in ids if i not in (x, y)]
    # BM25 偏好 x，向量偏好 y，二者都出现 → 两路都靠前的 y 应在只出现一路的条目之前
    monkeypatch.setattr(kb, "_bm25", lambda q, kb_ids, limit: [x, y])

    async def fake_vec(q, kb_ids, limit):
        return [y] + others

    monkeypatch.setattr(kb, "_vector", fake_vec)
    res = run(kb.search("任意", k=5))
    order = [r["id"] for r in res]
    assert order[0] == y
    assert order.index(x) < len(order)
    assert res[0]["score"] == pytest.approx(1 / 62 + 1 / 61, rel=1e-3)


def test_rerank(monkeypatch):
    a, d1, d2 = _two_doc_kb()
    res = run(kb.search("下丘脑 体温 汗腺", k=4, rerank=True))
    assert res[0]["doc_id"] == d2["id"]
    assert all("rerank_score" in r and "rrf_score" in r for r in res)
    assert res == sorted(res, key=lambda r: -r["rerank_score"])

    # 替换重排模拟：给傅里叶片段打满分 → 顺序翻转
    fourier_ids = {r["id"] for r in db.q("SELECT id FROM chunks WHERE doc_id=?", (d1["id"],))}

    def fake(req):
        import re as _re
        body = req.messages[-1].content
        scores = [{"index": int(i), "score": 10 if "傅里叶" in t else 1}
                  for i, t in _re.findall(r"^\[(\d+)\] (.*)$", body, _re.M)]
        return json.dumps({"scores": scores})

    monkeypatch.setitem(mock_mod._handlers, "rerank", fake)
    res2 = run(kb.search("傅里叶 体温 汗腺", k=4, rerank=True))
    assert res2[0]["id"] in fourier_ids and res2[0]["rerank_score"] == 10

    # 模型输出无法解析时退回本地启发式
    monkeypatch.setitem(mock_mod._handlers, "rerank", lambda req: "抱歉")
    res3 = run(kb.search("下丘脑 体温 汗腺", k=4, rerank=True))
    assert res3[0]["doc_id"] == d2["id"]


def test_include_notes(monkeypatch):
    a, d1, d2 = _two_doc_kb()
    calls = {}
    fake = types.ModuleType("app.vault.store")

    async def hybrid_search(query, k=10):
        calls["q"] = (query, k)
        return [{"path": "数学/傅里叶级数.md", "title": "傅里叶级数", "snippet": "我的笔记：傅里叶级数收敛", "score": 0.9},
                {"path": "生物/体温.md", "title": "体温", "snippet": "体温调节笔记", "score": 0.3}]

    fake.hybrid_search = hybrid_search
    monkeypatch.setitem(sys.modules, "app.vault.store", fake)

    res = run(kb.search("傅里叶级数收敛", k=6, include_notes=True))
    notes = [r for r in res if r["source_type"] == "note"]
    assert calls["q"][0] == "傅里叶级数收敛"
    assert notes and notes[0]["path"] == "数学/傅里叶级数.md" and notes[0]["kb_name"] == "笔记库"
    assert notes[0]["id"] == "note:数学/傅里叶级数.md" and notes[0]["doc_id"] is None
    assert any(r["source_type"] == "kb" for r in res)
    # 只检索笔记
    only = run(kb.search("傅里叶", [], k=5, include_notes=True))
    assert only and all(r["source_type"] == "note" for r in only)
    # 笔记模块异常时优雅降级
    async def boom(query, k=10):
        raise RuntimeError("vault down")

    fake.hybrid_search = boom
    assert all(r["source_type"] == "kb" for r in run(kb.search("傅里叶", k=3, include_notes=True)))


def test_include_notes_without_vault(monkeypatch):
    monkeypatch.setattr(kb, "_vault_store", lambda: None)
    a, d1, d2 = _two_doc_kb()
    res = run(kb.search("傅里叶", k=3, include_notes=True))
    assert res and all(r["source_type"] == "kb" for r in res)


# ------------------------------------------------------------------ 核查
SOURCES = [{"title": "傅里叶", "text": FOURIER}, {"title": "体温", "text": BIOLOGY}]


def test_verify_answer():
    answer = ("傅里叶级数把周期函数展开为正弦和余弦函数的无穷级数[1]。"
              "人体通过下丘脑调节体温[2]。"
              "量子纠缠可以实现超光速通信。")
    res = run(verify.verify_answer(answer, SOURCES))
    claims = res["claims"]
    assert len(claims) == 3
    assert claims[0]["supported"] is True and claims[0]["source_index"] == 0
    assert claims[1]["supported"] is True and claims[1]["source_index"] == 1
    assert claims[2]["supported"] is False and claims[2]["source_index"] is None
    assert res["supported_ratio"] == pytest.approx(2 / 3, rel=1e-3)
    for c in claims:
        assert set(c) >= {"text", "supported", "source_index", "note"}

    # 无来源 / 空回答
    r2 = run(verify.verify_answer("傅里叶级数用于信号分析。", []))
    assert r2["supported_ratio"] == 0 and r2["claims"][0]["supported"] is False
    assert run(verify.verify_answer("", SOURCES)) == {"claims": [], "supported_ratio": 1.0}
    with pytest.raises(ValueError):
        run(verify.verify_answer(None, SOURCES))  # type: ignore[arg-type]


def test_verify_fallback_and_normalize(monkeypatch):
    monkeypatch.setitem(mock_mod._handlers, "verify", lambda req: "无法输出 JSON")
    res = run(verify.verify_answer("人体通过下丘脑调节体温。", SOURCES))
    assert res["claims"][0]["supported"] is True and res["claims"][0]["source_index"] == 1
    # 越界来源编号被置空并判为无据
    monkeypatch.setitem(mock_mod._handlers, "verify", lambda req: json.dumps(
        {"claims": [{"text": "A", "supported": True, "source": 9, "note": ""},
                    {"text": "B", "supported": "true", "source": 1, "note": "ok"}]}))
    r = run(verify.verify_answer("人体通过下丘脑调节体温。", SOURCES))
    assert r["claims"][0] == {"text": "A", "supported": False, "source_index": None, "note": ""}
    assert r["claims"][1]["supported"] is True and r["claims"][1]["source_index"] == 0
    assert r["supported_ratio"] == 0.5


def test_citation_check():
    r = verify.citation_check("结论一[1]。结论二[3]。结论三没有引用。", 2)
    assert r["out_of_range"] == [3] and r["unused"] == [2] and not r["ok"]
    assert r["uncited_sentences"] == ["结论三没有引用。"] and r["coverage"] == pytest.approx(2 / 3, rel=1e-3)

    ok = verify.citation_check("甲[1, 2]。乙[2-3]。", 3)
    assert ok["ok"] and ok["cited"] == [1, 2, 3] and ok["unused"] == []

    missing = verify.citation_check("这里完全没有引用来源。", 2)
    assert missing["missing"] and not missing["ok"]
    # 公式与代码中的方括号不算引用
    math = verify.citation_check("区间 $[0, 1]$ 上可积[1]。代码 `a[5]` 示例。", 1)
    assert math["out_of_range"] == [] and math["cited"] == [1] and math["ok"]
    assert verify.citation_check("任意内容[1]", 0)["out_of_range"] == [1]
    assert verify.citation_check("没有来源也没有引用。", 0)["ok"]
    with pytest.raises(ValueError):
        verify.citation_check("x", -1)


# ------------------------------------------------------------------ API
@pytest.fixture
def kb_client():
    """只挂载本模块路由的独立应用，避免依赖其他并行模块。"""
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient
    from app.api import kb as kb_api

    app = FastAPI()
    app.include_router(kb_api.router)

    @app.exception_handler(ValueError)
    async def _ve(_req, exc):  # 与 main.py 一致：ValueError → 400
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    with TestClient(app) as c:
        yield c


def test_api_flow(kb_client):
    c = kb_client
    created = c.post("/api/kb", json={"name": "API 库", "chunk_size": 200}).json()
    kid = created["id"]
    assert c.get("/api/kb").json()[0]["id"] == kid
    assert c.put(f"/api/kb/{kid}", json={"description": "测试"}).json()["description"] == "测试"
    assert c.get(f"/api/kb/{kid}").json()["name"] == "API 库"
    assert c.post("/api/kb", json={"name": "x", "chunk_size": 5}).status_code == 400

    # JSON 文档
    d1 = c.post(f"/api/kb/{kid}/documents", json={"title": "傅里叶", "text": FOURIER}).json()
    assert d1["chunk_count"] >= 1
    assert c.post(f"/api/kb/{kid}/documents", json={"title": "缺正文"}).status_code == 422
    # multipart：单文件
    r = c.post(f"/api/kb/{kid}/documents", files={"file": ("体温.txt", BIOLOGY.encode(), "text/plain")},
               data={"title": "体温讲义"})
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "体温讲义"
    # multipart：多文件（含一个不支持的格式）
    r = c.post(f"/api/kb/{kid}/documents", files=[
        ("files", ("线代.docx", make_docx([("矩阵的秩等于线性无关行的个数。", None)]), "application/octet-stream")),
        ("files", ("病毒.exe", b"MZ", "application/octet-stream"))])
    body = r.json()
    assert len(body["documents"]) == 1 and body["errors"][0]["filename"] == "病毒.exe"
    # 单个不支持文件 → 400
    assert c.post(f"/api/kb/{kid}/documents", files={"file": ("a.exe", b"MZ")}).status_code == 400

    docs = c.get(f"/api/kb/{kid}/documents").json()
    assert len(docs) == 3

    res = c.post("/api/kb/search", json={"query": "下丘脑调节体温", "kb_ids": [kid], "k": 3, "rerank": True}).json()
    assert res["results"] and res["results"][0]["title"] == "体温讲义"
    chunk = c.get(f"/api/kb/chunks/{res['results'][0]['id']}").json()
    assert chunk["kb_id"] == kid
    assert c.post("/api/kb/search", json={"query": ""}).status_code == 400

    v = c.post("/api/kb/verify", json={"answer": "人体通过下丘脑调节体温[1]。", "sources": [
        {"text": BIOLOGY}]}).json()
    assert v["supported_ratio"] == 1.0 and v["citations"]["ok"]

    assert c.delete(f"/api/kb/documents/{d1['id']}").json()["ok"]
    assert c.delete(f"/api/kb/documents/{d1['id']}").status_code == 404
    assert c.delete(f"/api/kb/{kid}").json()["ok"]
    assert c.get(f"/api/kb/{kid}").status_code == 404
    assert c.get(f"/api/kb/{kid}/documents").status_code == 404
    assert c.post(f"/api/kb/{kid}/documents", json={"text": "x"}).status_code == 404


# ------------------------------------------------------------------ 零 Token 级联多库路由回归测试
def test_recommend_kbs_continuation_decay_pivot_and_fpr(kb_client):
    """覆盖续聊继承（我们继续）、多轮衰减、中途切题、闲聊/元问题零误报、代码识别、消歧、图谱 PPR 与自定义学科泛化。"""
    kb.invalidate_router_cache()
    # 空库边界
    empty_res = kb.recommend_kbs("我们继续")
    assert empty_res["source"] == "empty" and empty_res["recommendations"] == []

    # 搭建混合多库（含 CS/数学/笔记 + 全新无硬编码自定义非 CS 学科库）
    k_py = kb.create_kb("C/C++、Python 与 SQL 实战知识库", "涵盖 C/C++ RAII 指针、Python 可变默认参数与生成器、SQL B+ 树最左前缀索引")["id"]
    k_db = kb.create_kb("数据库系统与SQL教材库", "MVCC 事务并发、B+ 树索引、查询优化与 InnoDB 间隙锁")["id"]
    k_alg = kb.create_kb("抽象代数与群论教材库", "群论、Sylow 定理、环论、主理想整环 PID 与 UFD")["id"]
    k_os = kb.create_kb("操作系统与编译原理扩展库", "进程调度、死锁、虚拟内存页表与 TLB")["id"]
    k_ml = kb.create_kb("机器学习理论与现代密码学教材库", "深度学习、反向传播、注意力机制与 AES 加密")["id"]
    k_note = kb.create_kb("我的笔记知识库", "个人学习笔记：PID 控制、傅里叶级数与信息熵")["id"]
    k_chem = kb.create_kb("有机化学反应机理讲义", "亲核取代、消除反应与立体化学")["id"]
    k_pharm = kb.create_kb("临床药理学核心笔记", "药物代谢动力学、血药浓度半衰期与受体拮抗剂")["id"]

    run(kb.add_document(k_py, "Python 可变默认参数陷阱", text="Python def f(x=[]) 可变默认参数与深浅拷贝机制。"))
    run(kb.add_document(k_db, "CMU 15-445 B+树索引与事务", text="B+ 树复合索引最左前缀匹配、MVCC 快照读与间隙锁防止幻读。"))
    run(kb.add_document(k_alg, "Sylow 定理与主理想整环", text="有限群 Sylow 定理、正规子群与主理想整环 PID 必为 UFD。"))
    run(kb.add_document(k_os, "OSTEP 虚拟内存与调度", text="页表、TLB 缺失、死锁银行家算法与进程调度算法。"))
    run(kb.add_document(k_ml, "动手学深度学习 D2L", text="我们继续讨论神经网络反向传播与 Transformer 注意力机制，好的明白。"))
    run(kb.add_document(k_note, "PID控制", text="PID 控制器比例积分微分闭环调参，减小超调与稳态误差。"))
    run(kb.add_document(k_chem, "亲核取代 SN1 与 SN2 机理", text="# 亲核取代反应\nSN2 背面进攻导致瓦尔登构型翻转；SN1 经由碳正离子重排与外消旋化。"))
    run(kb.add_document(k_pharm, "药代动力学与受体作用", text="# 药物代谢动力学\n肝药酶 CYP450 诱导剂加速华法林代谢，竞争性拮抗剂使量效曲线右移。"))

    # 同步少量知识网节点以验证 HippoRAG C++17 PPR 路径
    from app.graph import graph as G
    c_py = run(G.upsert_concept("可变默认参数陷阱", subject="C/C++、Python 与 SQL 实战", summary="Python 默认参数只在定义时求值一次"))
    c_copy = run(G.upsert_concept("深浅拷贝", subject="C/C++、Python 与 SQL 实战", summary="浅拷贝共享可变子对象引用"))
    G.add_link(c_py["id"], c_copy["id"], "similar", reason="同属 Python 对象引用机制")

    # 1. 构造含 4 轮连续口语续聊的 Python 会话（验证 Logic DAG + topic + 历史回溯）
    db.insert("sessions", {
        "id": "sess_py", "title": "Python基础讲解", "mode": "chat", "topic": "Python 可变默认参数",
        "created": db.now(), "updated": db.now(),
        "summary": "讲解 Python 变量引用模型与可变默认参数陷阱。",
        "meta": json.dumps({"logic_dag_state": {"computed_active_propositions": [
            "- [核心基石] 变量与类型 · 容器（数据结构） → 控制流",
            "- [逻辑推进 #2] Python 可变默认参数陷阱与深浅拷贝",
        ]}}, ensure_ascii=False),
    })
    for idx, msg in enumerate(["请你给我讲解一下 Python 基础和可变默认参数", "好的", "再讲细一点", "举个例子", "我们继续"]):
        db.insert("messages", {"id": f"mp{idx}", "session_id": "sess_py", "role": "user", "content": msg, "created": f"2026-12-11T10:00:0{idx}+00:00"})

    # 核心回归：输入「我们继续」不能拿去搜 D2L 正文，必须回退到当前 Python 会话！
    r_cont = kb.recommend_kbs("我们继续", session_id="sess_py", limit=4, mode="recommend")
    assert r_cont["source"] == "session"
    assert "Python" in r_cont["context_label"]
    assert r_cont["recommendations"], r_cont
    assert r_cont["recommendations"][0]["id"] == k_py
    assert all(r["id"] != k_ml for r in r_cont["recommendations"])
    assert all("语义质心高相关" not in r["reason"] for r in r_cont["recommendations"])

    # 2. 中途切题：在 Python 会话里输入新学科，必须立刻切到 query 防止串台
    r_pivot = kb.recommend_kbs("顺便讲一下 Sylow 定理怎么证明", session_id="sess_py", limit=4, mode="recommend")
    assert r_pivot["source"] == "query"
    assert r_pivot["recommendations"][0]["id"] == k_alg

    # 3. 闲聊 & 元问题会话（助手回复里枚举了 Python/SQL 等词，但不能泄漏到推荐！）
    db.insert("sessions", {"id": "sess_meta", "title": "询问可搜索的内容范围", "mode": "chat", "created": db.now(), "updated": db.now()})
    db.insert("messages", {"id": "mm1", "session_id": "sess_meta", "role": "user", "content": "请问你能搜索到哪些内容？", "created": "2026-12-11T10:01:00+00:00"})
    db.insert("messages", {"id": "mm2", "session_id": "sess_meta", "role": "assistant", "content": "我可以搜 Python / C++ / SQL 知识库和个人笔记。", "created": "2026-12-11T10:01:05+00:00"})
    for bad_q, sid in [
        ("我们继续", None),
        ("你好", None),
        ("今天中午吃什么", None),
        ("哈哈哈？？？", None),
        ("   \t🚀 ", None),
        ("a", None),
        ("我们继续", "nonexistent_sid"),
        ("我们继续", "local-offline-1"),
        ("现在呢？", "sess_meta"),
        ("", "sess_meta"),
    ]:
        rr = kb.recommend_kbs(bad_q, session_id=sid, limit=4, mode="recommend")
        assert rr["source"] == "none" and rr["recommendations"] == [], f"Unexpected FP for ({bad_q!r}, {sid!r}): {rr}"

    # 4. 歧义消歧与否定从句
    r_pid_ctrl = kb.recommend_kbs("PID 控制器调参怎么减小超调和稳态误差", limit=4)
    assert r_pid_ctrl["recommendations"][0]["id"] == k_note
    assert all(r["id"] != k_alg for r in r_pid_ctrl["recommendations"][:2])

    r_pid_alg = kb.recommend_kbs("为什么主理想整环 PID 一定是 UFD", limit=4)
    assert r_pid_alg["recommendations"][0]["id"] == k_alg

    r_neg = kb.recommend_kbs("不是机器学习，我想学操作系统里的调度算法", limit=4)
    assert r_neg["recommendations"][0]["id"] == k_os
    assert all(r["id"] != k_ml for r in r_neg["recommendations"][:2])

    # 5. 代码堆栈粘贴识别
    r_tb = kb.recommend_kbs("Traceback (most recent call last):\n  File 'a.py', line 3\ndef foo(x=[]):\n    return x", limit=4)
    assert r_tb["source"] == "query" and r_tb["recommendations"][0]["id"] == k_py

    # 6. 全新非 CS 自定义库零硬编码泛化（含深正文术语：华法林、外消旋化、CYP450、瓦尔登）
    r_pharm = kb.recommend_kbs("华法林代谢变快和 CYP450 诱导剂有什么关系", limit=4)
    assert r_pharm["recommendations"] and r_pharm["recommendations"][0]["id"] == k_pharm

    r_chem = kb.recommend_kbs("为什么会出现外消旋化现象", limit=4)
    assert r_chem["recommendations"] and r_chem["recommendations"][0]["id"] == k_chem

    # 7. 搜索模式极端字符防护（FTS5 操作符/标点不崩溃、零误报） + API 往返
    for junk in ('"""%%%***((()))', "AND OR NOT NEAR"):
        rj = kb_client.post("/api/kb/recommend", json={"query": junk, "mode": "search"}).json()
        assert rj["recommendations"] == [], f"Search FP for {junk!r}: {rj}"

    r_api = kb_client.post("/api/kb/recommend", json={"query": "瓦尔登", "mode": "search"}).json()
    assert r_api["recommendations"] and r_api["recommendations"][0]["id"] == k_chem

