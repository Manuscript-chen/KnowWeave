"""Ticket 12 TDD tests: All-stage Content Store, Custom Target-Language Non-Poisoned Translation,
Public Web/PDF Staging Extraction, and Code-Fence-Safe Versioned Pack Split Upgrade.
"""
from __future__ import annotations

import hashlib
import json
import socket
from pathlib import Path

import httpx
import pytest


REQUIRED_SEVEN_STAGES = ("幼儿园", "小学", "初中", "高中", "大学", "考研", "竞赛")


def test_slice1_all_seven_stages_reference_box_size_limit_and_sha256_integrity(client, monkeypatch):
    """Seam S1: All 7 stages + Reference Literature Box searchable/filterable, <=8MB pack dir, SHA-256 verified."""
    from app.store import catalog_store

    # Set a narrow profile to confirm zero hiding across all 7 stages + reference box
    client.put(
        "/api/system/preferences",
        json={"profile": {"stage": "大学", "major": "嵌入式系统", "learning_tracks": ["数字电路"]}},
    )

    cat_resp = client.get("/api/store/catalog")
    assert cat_resp.status_code == 200
    cat = cat_resp.json()
    assert cat["seed_available"] is True
    assert cat["stats"]["seed_questions"] == 451
    assert cat["total_catalog"] >= 50

    # All 7 canonical stages present in facets AND each returns >= 1 item when filtered
    facet_stages = cat["facets"]["stages"]
    for st in REQUIRED_SEVEN_STAGES:
        assert st in facet_stages, f"Missing stage in facets: {st}"
        st_resp = client.get("/api/store/catalog", params={"stage": st})
        assert st_resp.status_code == 200
        st_items = st_resp.json()["items"]
        assert len(st_items) >= 1, f"Stage {st} returned 0 items"
        assert all(st in (it.get("stages") or []) for it in st_items)

    # Reference Literature Box (基础文献参考箱) discoverable by kind=reference and keyword search
    ref_resp = client.get("/api/store/catalog", params={"kind": "reference"})
    assert ref_resp.status_code == 200
    ref_items = ref_resp.json()["items"]
    assert len(ref_items) >= 3
    ref_hay = " ".join(f"{it.get('title','')} {it.get('description','')} {it.get('attribution','')}" for it in ref_items).lower()
    assert "arxiv" in ref_hay
    assert "pubmed" in ref_hay or "openstax" in ref_hay
    for it in ref_items:
        assert it.get("license")
        assert it.get("attribution")

    # Lightweight seed pack budget invariant: knowweave-content-packs <= 8 MB
    packs_root = catalog_store._seed_packs_root()
    total_bytes = sum(f.stat().st_size for f in packs_root.rglob("*") if f.is_file())
    assert total_bytes <= 8 * 1024 * 1024, f"knowweave-content-packs exceeded 8 MB: {total_bytes}"

    # SHA-256 verification for remote expansion pack: mismatch -> 422, match -> 200
    good_payload = json.dumps(
        {"questions": [{"stem": "2+2=?", "qtype": "numeric", "answer": "4", "explanation": "Basic addition."}]},
        ensure_ascii=False,
    ).encode("utf-8")
    good_sha = hashlib.sha256(good_payload).hexdigest()
    bad_sha = "0" * 64

    def fake_gai(host, port, *a, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_gai)

    class ExpansionTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            u = str(request.url)
            if u.endswith("/index.json"):
                return httpx.Response(
                    200,
                    json={
                        "packs": [
                            {
                                "id": "remote-sha-bad",
                                "title": "坏哈希扩展包",
                                "kind": "quiz",
                                "stages": ["小学"],
                                "subjects": ["数学"],
                                "license": "CC BY 4.0",
                                "attribution": "Open Expansion",
                                "remote_files": [
                                    {"title": "Q", "url": "https://cdn.example/q.json", "fmt": "json", "sha256": bad_sha}
                                ],
                            },
                            {
                                "id": "remote-sha-good",
                                "title": "好哈希扩展包",
                                "kind": "quiz",
                                "stages": ["小学"],
                                "subjects": ["数学"],
                                "license": "CC BY 4.0",
                                "attribution": "Open Expansion",
                                "remote_files": [
                                    {"title": "Q", "url": "https://cdn.example/q.json", "fmt": "json", "sha256": good_sha}
                                ],
                            },
                        ]
                    },
                    request=request,
                )
            if u.endswith("/q.json"):
                return httpx.Response(200, content=good_payload, headers={"content-type": "application/json"}, request=request)
            return httpx.Response(404, request=request)

    orig_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_client(*a, **{**kw, "transport": ExpansionTransport()}),
    )
    catalog_store.save_remote_indexes([{"url": "https://cdn.example/index.json", "enabled": True}])

    r_bad = client.post("/api/store/packs/remote-sha-bad/install")
    assert r_bad.status_code == 422
    assert "哈希" in r_bad.json().get("detail", "") or "SHA-256" in r_bad.json().get("detail", "")

    r_good = client.post("/api/store/packs/remote-sha-good/install")
    assert r_good.status_code == 200
    assert r_good.json()["imported"] == 1
    catalog_store.save_remote_indexes([])


def _formal_repo_counts() -> dict[str, int]:
    from app import config, db

    vault = config.vault_dir()
    md_cnt = len(
        [
            p
            for p in vault.rglob("*.md")
            if not any(part.startswith((".", "_")) for part in p.relative_to(vault).parts)
        ]
    ) if vault.exists() else 0
    return {
        "questions": int((db.q1("SELECT COUNT(*) AS n FROM questions") or {}).get("n") or 0),
        "question_sets": int((db.q1("SELECT COUNT(*) AS n FROM question_sets") or {}).get("n") or 0),
        "review_cards": int((db.q1("SELECT COUNT(*) AS n FROM review_cards") or {}).get("n") or 0),
        "disk_notes": md_cnt,
    }


def test_slice2_public_web_and_pdf_extract_stage_100pct_to_drafts_with_ssrf_and_no_bypass(client, monkeypatch):
    """Seam S2: Public no-login web & public PDF extraction stages 100% into study_drafts; enforces SSRF, Airgapped & zero auth/captcha/paywall bypass."""
    from app.store import catalog_store

    # 1. Compliant extractor plugin registry exists and enforces no_auth_bypass
    pl_resp = client.get("/api/store/extract/plugins")
    assert pl_resp.status_code == 200
    plugins = pl_resp.json().get("plugins") or []
    assert len(plugins) >= 2
    assert all(p.get("no_auth_bypass") is True for p in plugins)

    # 2. Public educational HTML page extraction -> 100% staged in study_drafts, 0 formal writes
    sample_html = """<!doctype html>
    <html><head><title>公开高中物理练习题</title></head><body>
    <main>
      <h1>牛顿运动定律随堂练习</h1>
      <h2>1. 关于惯性的说法，下列哪一项正确？</h2>
      <p>A. 速度越大的物体惯性越大</p>
      <p>B. 质量越大的物体惯性越大</p>
      <p>C. 静止的物体没有惯性</p>
      <p>D. 受力越大的物体惯性越大</p>
      <p>答案：B</p>
      <p>解析：惯性只与物体质量有关，质量越大惯性越大。</p>
      <h2>2. 一个质量为 2 kg 的物体受到 6 N 合外力作用，其加速度大小是多少？</h2>
      <p>答案：3 m/s^2</p>
      <p>解析：由牛顿第二定律 a = F / m = 6 / 2 = 3 m/s^2。</p>
    </main></body></html>
    """
    login_wall_html = "<html><body><h1>Sign in required</h1><form><input type='password' name='pwd'><div class='g-recaptcha'>CAPTCHA</div></form></body></html>"

    requested: list[str] = []

    def fake_gai(host, port, *a, **kw):
        if host in ("open-edu.example", "paywall.example", "redir.example"):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))]
        raise socket.gaierror(11001, f"blocked {host}")

    monkeypatch.setattr(socket, "getaddrinfo", fake_gai)

    class PublicEduTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            requested.append(str(request.url))
            host = request.url.host or ""
            if host in ("127.0.0.1", "192.168.1.1", "169.254.169.254"):
                raise AssertionError(f"SSRF hit internal host: {request.url}")
            if host == "open-edu.example":
                return httpx.Response(200, text=sample_html, headers={"content-type": "text/html; charset=utf-8"}, request=request)
            if host == "paywall.example" and "401" in str(request.url):
                return httpx.Response(401, text="Unauthorized", request=request)
            if host == "paywall.example":
                return httpx.Response(200, text=login_wall_html, headers={"content-type": "text/html"}, request=request)
            if host == "redir.example":
                return httpx.Response(302, headers={"Location": "http://192.168.1.1/secret"}, request=request)
            return httpx.Response(404, request=request)

    orig_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_client(*a, **{**kw, "transport": PublicEduTransport()}),
    )

    before = _formal_repo_counts()
    r_web = client.post(
        "/api/store/extract/public-web",
        json={"url": "https://open-edu.example/physics-quiz", "stage": "高中", "subject": "物理", "max_items": 10},
    )
    assert r_web.status_code == 200
    web_d = r_web.json()
    assert web_d["ok"] is True
    assert web_d["staged"] is True
    assert web_d["formal_writes"] == 0
    assert web_d["drafts_created"] >= 2
    assert _formal_repo_counts() == before

    # Verify drafts exist in study_drafts via unified /api/learn/drafts
    pending = client.get("/api/learn/drafts?status=pending&kind=question").json()
    web_ids = {d["id"] for d in web_d["drafts"]}
    assert web_ids.issubset({x["id"] for x in pending})
    first_web_draft = next(x for x in pending if x["id"] in web_ids)
    assert first_web_draft["source_type"] == "store_public_web"
    assert "open-edu.example" in first_web_draft["source_ref"]

    # 3. Reject credentials in URL, SSRF loopback/redirect, login/captcha/401 paywall
    assert client.post("/api/store/extract/public-web", json={"url": "https://user:secret@open-edu.example/x"}).status_code == 400
    assert client.post("/api/store/extract/public-web", json={"url": "http://127.0.0.1:8765/api/health"}).status_code == 400
    assert client.post("/api/store/extract/public-web", json={"url": "http://169.254.169.254/latest/meta-data/"}).status_code == 400
    assert client.post("/api/store/extract/public-web", json={"url": "https://redir.example/start"}).status_code in (400, 422, 503)
    assert not any("192.168.1.1" in u for u in requested)
    assert client.post("/api/store/extract/public-web", json={"url": "https://paywall.example/401"}).status_code == 422
    assert client.post("/api/store/extract/public-web", json={"url": "https://paywall.example/login"}).status_code == 422

    # 4. Airgapped Offline Mode blocks public-web extraction with 0 outbound calls
    requested.clear()
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": True}})
    r_air = client.post("/api/store/extract/public-web", json={"url": "https://open-edu.example/physics-quiz"})
    assert r_air.status_code == 503
    assert requested == []
    client.put("/api/system/preferences", json={"privacy": {"airgapped_offline": False}})

    # 5. Public PDF upload extraction -> 100% staged in study_drafts, 0 formal writes until user confirms
    pdf_path = next((catalog_store._seed_packs_root() / "worksheets" / "kuphaldt-digital-cc-by").glob("*.pdf"))
    before_pdf = _formal_repo_counts()
    r_pdf = client.post(
        "/api/store/extract/public-pdf",
        data={"title": "Kuphaldt 数字逻辑公开练习册", "stage": "大学", "subject": "数字电路", "max_items": "5"},
        files={"file": (pdf_path.name, pdf_path.read_bytes(), "application/pdf")},
    )
    assert r_pdf.status_code == 200
    pdf_d = r_pdf.json()
    assert pdf_d["ok"] is True
    assert pdf_d["staged"] is True
    assert pdf_d["formal_writes"] == 0
    assert pdf_d["drafts_created"] >= 1
    assert _formal_repo_counts() == before_pdf

    # Confirming one staged question draft commits it cleanly into formal questions table
    did = pdf_d["drafts"][0]["id"]
    commit_resp = client.post(f"/api/learn/drafts/{did}/commit", json={})
    assert commit_resp.status_code == 200
    assert _formal_repo_counts()["questions"] == before_pdf["questions"] + 1


def _register_fake_online_model(client, monkeypatch, *, billing_mode: str = "payg", price_in: float = 1.0, price_out: float = 2.0):
    """Register a real non-mock model routed to 'summarize' and intercept provider.complete cleanly at boundary."""
    from app.providers import registry
    from app.providers.base import ChatResult, Usage
    from app.providers.openai_compat import OpenAICompatProvider

    calls: list[dict] = []
    fail_mode = {"mode": None}

    async def fake_complete(self, req):
        txt = req.messages[-1].content if req.messages else ""
        calls.append({"model": self.model.get("id"), "purpose": req.purpose, "prompt": txt})
        if fail_mode["mode"] == "raise":
            raise RuntimeError("Upstream 503 service unavailable")
        if fail_mode["mode"] == "empty":
            return ChatResult(text="{}", tool_calls=[], usage=Usage(input=40, output=5))
        if fail_mode["mode"] == "option_mismatch":
            return ChatResult(
                text=json.dumps({"stem": "[fr] truncated stem", "options": ["ONLY ONE OPTION"], "explanation": ""}, ensure_ascii=False),
                tool_calls=[],
                usage=Usage(input=60, output=30),
            )
        import re

        m_lang = re.search(r"目标语言：([^\n]+)", txt)
        lang_tag = (m_lang.group(1).strip() if m_lang else "zh-CN")
        m_json = re.search(r"原题 JSON：\s*(\{[\s\S]*\})\s*\n只输出 JSON", txt)
        if not m_json:
            m_json = re.search(r"原文 JSON：\s*(\{[\s\S]*\})\s*\n只输出 JSON", txt)
        payload = json.loads(m_json.group(1)) if m_json else {}
        stem = str(payload.get("stem") or "")
        opts = [f"[{lang_tag}] {o}" for o in (payload.get("options") or [])]
        exp = str(payload.get("explanation") or "")
        out = {
            "stem": f"[{lang_tag}] {stem}",
            "options": opts,
            "explanation": f"[{lang_tag}] {exp}" if exp else "",
        }
        return ChatResult(text=json.dumps(out, ensure_ascii=False), tool_calls=[], usage=Usage(input=120, output=80))

    monkeypatch.setattr(OpenAICompatProvider, "complete", fake_complete)
    saved = registry.save_model(
        {
            "name": "Test Cloud Translator",
            "provider": "openai",
            "base_url": "https://api.example.com/v1",
            "model": "gpt-4o-mini",
            "api_key": "test-key-not-a-secret",
            "price_in": price_in,
            "price_out": price_out,
            "extra": {"billing_mode": billing_mode},
        },
        model_id="test_online_tr",
    )
    registry.set_route("summarize", saved["id"])
    return saved, calls, fail_mode


def test_slice3_follow_preferred_lang_and_arbitrary_custom_target_lang_for_questions_and_materials(client, monkeypatch):
    """Seam S3: Follow preferred UI language or arbitrary custom target_lang (fr / pt-BR / Esperanto) for both questions & notes packs."""
    _model, calls, _fail = _register_fake_online_model(client, monkeypatch)

    # 1. Empty/auto target_lang follows user_preferences.appearance.language
    client.put("/api/system/preferences", json={"appearance": {"language": "en"}})
    r_pref = client.post(
        "/api/store/packs/digital-logic-zh/translate",
        json={"target_lang": "", "limit": 1},
    )
    assert r_pref.status_code == 200
    d_pref = r_pref.json()
    assert d_pref["target_lang"] == "en"
    assert d_pref["items"][0]["stem"].startswith("[en] ")
    assert d_pref["items"][0]["cached"] is False
    assert len(calls) == 1

    # 2. Arbitrary custom target languages (not collapsed to zh-CN) + independent caches
    r_fr = client.post(
        "/api/store/packs/digital-logic-zh/translate",
        json={"target_lang": "法语", "limit": 1},
    )
    assert r_fr.status_code == 200
    assert r_fr.json()["target_lang"] == "fr"
    assert r_fr.json()["items"][0]["stem"].startswith("[fr] ")

    r_eo = client.post(
        "/api/store/packs/digital-logic-zh/translate",
        json={"target_lang": "Esperanto", "limit": 1},
    )
    assert r_eo.status_code == 200
    assert r_eo.json()["target_lang"] == "Esperanto"
    assert r_eo.json()["items"][0]["stem"].startswith("[Esperanto] ")

    r_pt = client.post(
        "/api/store/packs/digital-logic-zh/translate",
        json={"target_lang": "pt-BR", "limit": 1},
    )
    assert r_pt.status_code == 200
    assert r_pt.json()["target_lang"] == "pt-BR"

    # Preserves protected image/math/options/answer/license on JOI question in custom language
    inst = client.post("/api/store/packs/competition-joi-preliminary/install").json()
    qs = client.get(f"/api/learn/sets/{inst['target_id']}").json()["questions"]
    joi_c = next(q for q in qs if "JOI 2006 予選 C" in q["stem"])
    r_joi_de = client.post(
        f"/api/store/packs/{inst['target_id']}/translate",
        json={"target_lang": "de", "question_ids": [joi_c["id"]], "limit": 1},
    )
    assert r_joi_de.status_code == 200
    it_de = r_joi_de.json()["items"][0]
    assert it_de["target_lang"] == "de"
    assert "![题目附图](/api/store/assets/competition-joi-preliminary/" in it_de["stem"]
    assert "CC BY-SA 4.0" in it_de["license"]
    assert it_de["attribution"]

    # 3. Material / notes pack translation with arbitrary custom target_lang + 100% cache hit on 2nd request
    calls_before_notes = len(calls)
    r_mat1 = client.post(
        "/api/store/packs/notes-embedded-en-les/translate",
        json={"target_lang": "es", "limit": 2},
    )
    assert r_mat1.status_code == 200
    d_mat1 = r_mat1.json()
    assert d_mat1["target_lang"] == "es"
    assert d_mat1["total"] == 2
    assert d_mat1["items"][0]["stem"].startswith("[es] ")
    assert "CC BY-SA 4.0" in d_mat1["license"]
    assert len(calls) == calls_before_notes + 2

    r_mat2 = client.post(
        "/api/store/packs/notes-embedded-en-les/translate",
        json={"target_lang": "es", "limit": 2},
    )
    assert r_mat2.status_code == 200
    assert r_mat2.json()["cached_count"] == 2
    assert len(calls) == calls_before_notes + 2  # 0 extra calls!


def test_slice4_non_poisoned_translation_cache_auto_purges_mock_fallback_and_never_persists_fallbacks(client, monkeypatch):
    """Seam S4: Offline/error fallback never persists to store_question_translations; legacy mock_fallback=1 purged; real online translation hits 100% cache."""
    from app import db

    inst = client.post("/api/store/packs/competition-joi-preliminary/install").json()
    qs = client.get(f"/api/learn/sets/{inst['target_id']}").json()["questions"]
    joi_c = next(q for q in qs if "JOI 2006 予選 C" in q["stem"])
    other_q = next(q for q in qs if q["id"] != joi_c["id"] and "2006 予選" not in q["stem"])

    # 1. Offline mock mode MUST NOT persist anything into store_question_translations
    r_mock = client.post(
        f"/api/store/packs/{inst['target_id']}/translate",
        json={"target_lang": "zh-CN", "question_ids": [joi_c["id"]], "limit": 1},
    )
    assert r_mock.status_code == 200
    assert "骰子" in r_mock.json()["items"][0]["stem"]
    rows_after_mock = db.q("SELECT * FROM store_question_translations")
    assert rows_after_mock == [], f"Offline mock fallback must NEVER persist to DB, found: {rows_after_mock}"

    # 2. Inject a legacy poisoned row (mock_fallback=1) simulating pre-upgrade DB
    src_hash = hashlib.sha256(
        json.dumps(
            {"s": joi_c["stem"], "o": list(joi_c.get("options") or []), "e": joi_c.get("explanation") or ""},
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:16]
    poison_key = hashlib.sha256(f"competition-joi-preliminary|{joi_c['id']}|zh-CN|{src_hash}".encode("utf-8")).hexdigest()[:32]
    db.exec(
        """INSERT OR REPLACE INTO store_question_translations
           (cache_key, pack_id, question_id, source_hash, target_lang, stem, options, explanation, model_id, mock_fallback, created)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (poison_key, "competition-joi-preliminary", joi_c["id"], src_hash, "zh-CN", "POISONED_MOCK_STEM", "[]", "", "mock", 1, db.now()),
    )
    assert int((db.q1("SELECT COUNT(*) AS n FROM store_question_translations WHERE mock_fallback=1") or {})["n"]) == 1

    # 3. Switch to real online model -> purges legacy mock_fallback=1, calls online model once, caches mock_fallback=0
    _model, calls, fail_mode = _register_fake_online_model(client, monkeypatch)

    r_real1 = client.post(
        f"/api/store/packs/{inst['target_id']}/translate",
        json={"target_lang": "zh-CN", "question_ids": [joi_c["id"]], "limit": 1},
    )
    assert r_real1.status_code == 200
    d1 = r_real1.json()
    assert d1["items"][0]["stem"].startswith("[zh-CN] ")
    assert "POISONED_MOCK_STEM" not in d1["items"][0]["stem"]
    assert d1["items"][0]["cached"] is False
    assert d1["items"][0]["mock_fallback"] is False
    assert len(calls) == 1
    assert int((db.q1("SELECT COUNT(*) AS n FROM store_question_translations WHERE mock_fallback != 0") or {})["n"]) == 0
    assert int((db.q1("SELECT COUNT(*) AS n FROM store_question_translations WHERE mock_fallback = 0") or {})["n"]) == 1

    # Second call -> 100% cache hit, 0 extra LLM calls
    r_real2 = client.post(
        f"/api/store/packs/{inst['target_id']}/translate",
        json={"target_lang": "zh-CN", "question_ids": [joi_c["id"]], "limit": 1},
    )
    assert r_real2.status_code == 200
    d2 = r_real2.json()
    assert d2["cached_count"] == 1
    assert d2["items"][0]["cached"] is True
    assert d2["items"][0]["stem"] == d1["items"][0]["stem"]
    assert len(calls) == 1  # ZERO extra calls!

    # 4. Online error / empty fallback MUST NOT crash and MUST NOT write to store_question_translations
    fail_mode["mode"] = "raise"
    r_err = client.post(
        f"/api/store/packs/{inst['target_id']}/translate",
        json={"target_lang": "fr", "question_ids": [other_q["id"]], "limit": 1},
    )
    assert r_err.status_code == 200
    d_err = r_err.json()
    assert d_err["untranslated_count"] == 1
    assert d_err["items"][0]["untranslated"] is True
    assert db.q("SELECT * FROM store_question_translations WHERE question_id=? AND target_lang='fr'", (other_q["id"],)) == []

    fail_mode["mode"] = "empty"
    r_emp = client.post(
        f"/api/store/packs/{inst['target_id']}/translate",
        json={"target_lang": "fr", "question_ids": [other_q["id"]], "limit": 1},
    )
    assert r_emp.status_code == 200
    assert r_emp.json()["untranslated_count"] == 1
    assert db.q("SELECT * FROM store_question_translations WHERE question_id=? AND target_lang='fr'", (other_q["id"],)) == []

    # Recover online model -> now translates and persists cleanly
    fail_mode["mode"] = None
    calls_before_rec = len(calls)
    r_ok = client.post(
        f"/api/store/packs/{inst['target_id']}/translate",
        json={"target_lang": "fr", "question_ids": [other_q["id"]], "limit": 1},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["items"][0]["stem"].startswith("[fr] ")
    assert len(calls) == calls_before_rec + 1
    assert len(db.q("SELECT * FROM store_question_translations WHERE question_id=? AND target_lang='fr' AND mock_fallback=0", (other_q["id"],))) == 1


def test_slice5_batch_over_5_quota_confirmation_and_dual_track_budget_gate(client, monkeypatch):
    """Seam S5: >5 uncached batch requires quota confirmation; <=5 uncached proceeds; dual-track budget gate blocks uncached at 429 while allowing cached."""
    from app.providers import registry
    from app.providers.base import Usage

    model, calls, _fail = _register_fake_online_model(client, monkeypatch, billing_mode="payg", price_in=2.0, price_out=8.0)

    # 1. Estimate for 8 uncached questions -> needs_confirmation=True, 0 LLM calls, positive PAYG estimate
    est = client.post(
        "/api/store/packs/digital-classic-kuphaldt/translate/estimate",
        json={"target_lang": "fr", "limit": 8},
    )
    assert est.status_code == 200
    est_d = est.json()
    assert est_d["total"] == 8
    assert est_d["cached_count"] == 0
    assert est_d["uncached_count"] == 8
    assert est_d["threshold"] == 5
    assert est_d["needs_confirmation"] is True
    assert est_d["estimated_calls"] == 8
    assert est_d["estimated_tokens_in"] > 0
    assert est_d["estimated_tokens_out"] > 0
    assert est_d["billing_track"] == "payg"
    assert est_d["estimated_cost_usd"] > 0
    assert len(calls) == 0

    # 2. Calling /translate with >5 uncached and confirm_batch=False halts for confirmation with 0 LLM calls
    r_gate = client.post(
        "/api/store/packs/digital-classic-kuphaldt/translate",
        json={"target_lang": "fr", "limit": 8, "confirm_batch": False},
    )
    assert r_gate.status_code == 200
    g_d = r_gate.json()
    assert g_d["needs_confirmation"] is True
    assert g_d["confirmed"] is False
    assert g_d["uncached_count"] == 8
    assert g_d["items"] == []
    assert len(calls) == 0

    # 3. Calling /translate with confirm_batch=True executes all 8
    r_go = client.post(
        "/api/store/packs/digital-classic-kuphaldt/translate",
        json={"target_lang": "fr", "limit": 8, "confirm_batch": True},
    )
    assert r_go.status_code == 200
    go_d = r_go.json()
    assert go_d["needs_confirmation"] is False
    assert go_d["translated_count"] == 8
    assert len(calls) == 8

    # 4. Requesting 10 items (8 cached + 2 uncached <= 5) proceeds WITHOUT extra confirmation!
    r_inc = client.post(
        "/api/store/packs/digital-classic-kuphaldt/translate",
        json={"target_lang": "fr", "limit": 10, "confirm_batch": False},
    )
    assert r_inc.status_code == 200
    inc_d = r_inc.json()
    assert inc_d["needs_confirmation"] is False
    assert inc_d["cached_count"] == 8
    assert inc_d["translated_count"] == 2
    assert len(calls) == 10

    # 5a. PAYG USD dual-track budget gate exceeded -> HTTP 429 on uncached, 200 on 100% cached
    registry.save_budget_config({"payg_daily_usd_limit": 0.001, "subscription_daily_call_limit": 0})
    registry.record_trace(
        kind="llm",
        name="store_translate",
        model_id=model["id"],
        usage=Usage(input=1000, output=1000),
        cost=0.05,
    )
    calls_before_429 = len(calls)
    r_payg_block = client.post(
        "/api/store/packs/digital-classic-kuphaldt/translate",
        json={"target_lang": "de", "limit": 2},
    )
    assert r_payg_block.status_code == 429
    assert len(calls) == calls_before_429

    # Already cached French items STILL succeed with 0 LLM calls despite exhausted budget!
    r_cached_ok = client.post(
        "/api/store/packs/digital-classic-kuphaldt/translate",
        json={"target_lang": "fr", "limit": 8},
    )
    assert r_cached_ok.status_code == 200
    assert r_cached_ok.json()["cached_count"] == 8
    assert len(calls) == calls_before_429

    # 5b. Subscription / Quota dual-track budget gate: no fake USD + blocks at 429 when call limit hit
    sub_model, sub_calls, _ = _register_fake_online_model(client, monkeypatch, billing_mode="subscription", price_in=0.0, price_out=0.0)
    registry.save_budget_config({"payg_daily_usd_limit": 0.0, "subscription_daily_call_limit": 1})
    registry.record_trace(
        kind="llm",
        name="store_translate",
        model_id=sub_model["id"],
        usage=Usage(input=500, output=300),
        cost=0.0,
    )
    est_sub = client.post(
        "/api/store/packs/digital-classic-kuphaldt/translate/estimate",
        json={"target_lang": "es", "limit": 6},
    )
    assert est_sub.status_code == 200
    est_sub_d = est_sub.json()
    assert est_sub_d["billing_track"] == "quota"
    assert est_sub_d["estimated_cost_usd"] == 0.0
    assert est_sub_d["budget_blocked"] is True

    r_sub_block = client.post(
        "/api/store/packs/digital-classic-kuphaldt/translate",
        json={"target_lang": "es", "limit": 2},
    )
    assert r_sub_block.status_code == 429
    assert len(sub_calls) == 0


def test_slice6_pack_splitter_tracks_backtick_and_tilde_code_fences():
    """Seam S6: Code-fence state (``` / ~~~ / nested fences) ensures # or ## inside code blocks never triggers a split."""
    from app.store import pack_splitter

    monolithic_md = (
        "# 计算机核心讲义合集\n\n"
        "SPDX-License-Identifier: CC-BY-SA-4.0\n\n"
        "## 1. 图论与最短路\n\n"
        "Dijkstra 算法要求边权非负。\n\n"
        "```python\n"
        "# Single-hash comment inside backtick fence\n"
        "## Fake H2 heading inside backtick fence\n"
        "def dijkstra(graph, s):\n"
        "    return {s: 0}\n"
        "```\n\n"
        "## 2. 动态规划与脚本示例\n\n"
        "状态转移满足无后效性。\n\n"
        "~~~bash\n"
        "# Bash comment inside tilde fence\n"
        "## Fake H2 heading inside tilde fence\n"
        "### Fake H3 heading inside tilde fence\n"
        "echo 'dp'\n"
        "~~~\n\n"
        "## 3. 嵌套围栏 Markdown 示例\n\n"
        "演示 4 反引号包裹 3 反引号：\n\n"
        "````markdown\n"
        "```text\n"
        "## Fake Heading Inside Nested Fence\n"
        "```\n"
        "## Still Inside Outer 4-Backtick Fence\n"
        "````\n"
    )

    sections = pack_splitter.split_markdown_sections(monolithic_md)
    assert len(sections) == 3, f"Expected exactly 3 real sections, got {len(sections)}: {[s['title'] for s in sections]}"
    assert "图论与最短路" in sections[0]["title"]
    assert "## Fake H2 heading inside backtick fence" in sections[0]["body"]
    assert "def dijkstra" in sections[0]["body"]
    assert "动态规划与脚本示例" in sections[1]["title"]
    assert "## Fake H2 heading inside tilde fence" in sections[1]["body"]
    assert "~~~bash" in sections[1]["body"]
    assert "嵌套围栏 Markdown 示例" in sections[2]["title"]
    assert "## Still Inside Outer 4-Backtick Fence" in sections[2]["body"]

    # Document with only fenced headings -> stays intact as 1 section (no false split)
    fenced_only = (
        "# 单课代码笔记\n\n"
        "```c\n"
        "#include <stdio.h>\n"
        "## Not a heading\n"
        "int main() { return 0; }\n"
        "```\n"
    )
    single_sections = pack_splitter.split_markdown_sections(fenced_only)
    assert len(single_sections) == 1


def test_slice7_versioned_pack_split_upgrade_preserves_spdx_links_and_protects_single_lessons(client):
    """Seam S7: Only legacy monolithic packs (pack_version < 2 / local-kb-downloaded-cs-core) split; SPDX, concepts, review_cards preserved; single-lesson notes intact."""
    import asyncio
    from app import config, db
    from app.rag import kb
    from app.store import catalog_store
    from app.vault import store as vault_store

    # 1. Create a structured single-lesson vault note (must NEVER be split or mutated)
    single_note_body = "# 单课讲义：泰勒展开\n\n## 一、核心直觉\n用多项式局部逼近光滑函数。\n\n## 二、例题演练\n展开 $e^x$ 到三阶。\n"
    single_note = vault_store.create_note("单课讲义_泰勒展开", single_note_body, folder="数学")

    # 2. Install a non-legacy structured KB pack (builtin-kb-kb_embedded) that must stay intact
    inst_norm = client.post("/api/store/packs/builtin-kb-kb_embedded/install").json()
    norm_kb_id = inst_norm["target_id"]
    norm_docs_before = [(d["id"], d["title"]) for d in kb.list_documents(norm_kb_id)]

    # 3. Plant a legacy monolithic compilation pack (pack_version=1 / local-kb-downloaded-cs-core structure)
    legacy_kb = kb.create_kb("本地内置讲义合集（旧版长包）", "legacy 794-doc monolithic compilation")
    doc1_text = (
        "# Hello 算法图论合集\n\n"
        "SPDX-License-Identifier: CC-BY-NC-SA-4.0\n\n"
        "## 图的表示与存储\n"
        "邻接矩阵与邻接表各有适用场景。\n\n"
        "```python\n"
        "## Fenced comment must NOT trigger split\n"
        "adj = {0: [1, 2]}\n"
        "```\n\n"
        "## 最短路 Dijkstra\n"
        "非负边权单源最短路采用优先队列松弛。\n\n"
        "## 最小生成树 Kruskal\n"
        "按边权升序并查集选边。\n"
    )
    doc2_text = (
        "# xv6 RISC-V 内核导读\n\n"
        "License: MIT\n\n"
        "## 页表与虚拟内存\n"
        "Sv39 三级页表完成虚拟地址到物理地址映射。\n\n"
        "## 中断与陷阱处理\n"
        "trampoline 保存用户寄存器并切入内核态。\n"
    )
    d1 = asyncio.run(
        kb.add_document(
            legacy_kb["id"],
            title="Hello算法_图论长篇合集",
            text=doc1_text,
            filename="chap_graph.md",
            source="store:local-kb-downloaded-cs-core/04_计算机系核心教材/Hello算法_中文数据结构与算法/chap_graph.md",
        )
    )
    d2 = asyncio.run(
        kb.add_document(
            legacy_kb["id"],
            title="xv6_内核长篇合集",
            text=doc2_text,
            filename="kernel.md",
            source="store:local-kb-downloaded-cs-core/04_计算机系核心教材/xv6_RISCV/kernel.md",
        )
    )

    # Record legacy installed state WITHOUT pack_version (or pack_version=1)
    catalog_store._save_installed_record(
        "local-kb-downloaded-cs-core",
        {
            "pack_id": "local-kb-downloaded-cs-core",
            "title": "本地内置讲义合集（794 篇旧结构）",
            "target_type": "kb",
            "target_id": legacy_kb["id"],
            "target_name": legacy_kb["name"],
            "created_container": True,
            "item_ids": [d1["id"], d2["id"]],
            "imported_count": 2,
            "pack_version": 1,
            "installed_at": db.now(),
            "license": "多源开放许可",
            "attribution": "多源开源讲义",
        },
    )

    # 4. Plant existing concept, concept_link, and review_card linked to the legacy pack/doc
    now = db.now()
    db.insert(
        "concepts",
        {
            "id": "c_dijk_t12",
            "name": "Dijkstra最短路",
            "subject": "数据结构与算法",
            "summary": "源自旧包图论讲义",
            "status": "learning",
            "mastery": 0.65,
            "note_path": single_note["path"],
            "created": now,
            "updated": now,
        },
        replace=True,
    )
    db.insert(
        "concepts",
        {
            "id": "c_vm_t12",
            "name": "Sv39页表",
            "subject": "计算机系统",
            "summary": "源自 xv6 讲义",
            "status": "learning",
            "mastery": 0.5,
            "note_path": "",
            "created": now,
            "updated": now,
        },
        replace=True,
    )
    db.insert(
        "concept_links",
        {
            "id": "cl_t12_1",
            "src": "c_dijk_t12",
            "dst": "c_vm_t12",
            "type": "related",
            "reason": "CS核心课关联",
            "confirmed": 1,
            "origin": "user",
            "confidence": 0.9,
            "created": now,
        },
        replace=True,
    )
    db.insert(
        "review_cards",
        {
            "id": "rc_t12_1",
            "kind": "kb_doc",
            "ref_id": d1["id"],
            "front": "Dijkstra 算法的边权前提是什么？",
            "back": "所有边权非负。",
            "stability": 12.5,
            "difficulty": 4.2,
            "due": now,
            "last_review": now,
            "reps": 4,
            "lapses": 0,
            "state": "review",
            "created": now,
        },
        replace=True,
    )

    # 5. Inspect pending upgrade status
    st_resp = client.get("/api/store/packs/upgrade-status")
    assert st_resp.status_code == 200
    st_data = st_resp.json()
    assert any(p["pack_id"] == "local-kb-downloaded-cs-core" for p in st_data["pending_upgrades"])

    # 6. Execute versioned pack split upgrade
    up_resp = client.post("/api/store/packs/upgrade-split", json={})
    assert up_resp.status_code == 200
    up = up_resp.json()
    assert up["ok"] is True
    assert "local-kb-downloaded-cs-core" in up["upgraded_packs"]
    assert up["cards_created"] == 5  # 3 from doc1 (fenced ## ignored) + 2 from doc2

    # Same kb_id preserved; 5 split section docs exist with exact per-book SPDX attribution
    after_docs = kb.list_documents(legacy_kb["id"])
    assert len(after_docs) == 5
    hello_cards = [d for d in after_docs if "Hello算法" in d["title"]]
    xv6_cards = [d for d in after_docs if "xv6" in d["title"]]
    assert len(hello_cards) == 3
    assert len(xv6_cards) == 2
    for hc in hello_cards:
        assert hc["meta"].get("spdx_license") == "CC-BY-NC-SA-4.0"
        assert hc["meta"].get("pack_version") == 2
        assert hc["meta"].get("attribution")
    for xc in xv6_cards:
        assert xc["meta"].get("spdx_license") == "MIT"
        assert xc["meta"].get("pack_version") == 2

    # Concept, concept_link & FSRS review_card 100% preserved (zero loss / zero FSRS reset)
    assert db.q1("SELECT * FROM concepts WHERE id='c_dijk_t12'")["mastery"] == 0.65
    assert db.q1("SELECT * FROM concept_links WHERE id='cl_t12_1'") is not None
    rc_after = db.q1("SELECT * FROM review_cards WHERE id='rc_t12_1'")
    assert rc_after is not None
    assert rc_after["reps"] == 4
    assert rc_after["stability"] == 12.5
    assert rc_after["state"] == "review"
    # Review card ref_id mapped cleanly to valid split doc ID (or tracked in kb meta legacy map)
    after_doc_ids = {d["id"] for d in after_docs}
    kb_after = kb.get_kb(legacy_kb["id"])
    assert rc_after["ref_id"] in after_doc_ids
    assert d1["id"] in (kb_after["meta"].get("legacy_doc_id_map") or {})

    # Structured single-lesson vault note & non-legacy KB pack remain 100% intact!
    assert vault_store.read_note(single_note["path"])["body"].strip() == single_note_body.strip()
    norm_docs_after = [(d["id"], d["title"]) for d in kb.list_documents(norm_kb_id)]
    assert norm_docs_after == norm_docs_before

    # 7. Idempotent: second upgrade call performs 0 splits
    up2 = client.post("/api/store/packs/upgrade-split", json={}).json()
    assert up2["upgraded_packs"] == []
    assert up2["cards_created"] == 0
    assert len(kb.list_documents(legacy_kb["id"])) == 5


def test_slice8_post_review_hardening_regressions(client, monkeypatch):
    """Regressions from Two-Axis Review: plugin dispatch, Kuphaldt PDF parser, option-mismatch cache guard, mid-batch aux limit, preamble/chapter carry-over, and download_url sha256."""
    import hashlib
    from app import db, net_guard
    from app.providers import registry
    from app.store import catalog_store, pack_splitter, public_extractor

    # 1. Custom compliant ExtractorPlugin dispatches at runtime and still stages 100% into study_drafts
    invoked = []

    def _custom_edu_parser(text: str, source_label: str, max_items: int) -> list[dict]:
        invoked.append((source_label, max_items))
        return [
            {
                "qtype": "short",
                "stem": f"插件抽取题：{source_label}",
                "options": [],
                "answer": "42",
                "explanation": "由自定义合规插件解析并暂存草稿箱。",
            }
        ]

    with pytest.raises(ValueError):
        public_extractor.register_extractor_plugin(
            public_extractor.ExtractorPlugin(
                id="bad_bypass",
                name="Bad",
                description="Must reject",
                media_types=("text/html",),
                no_auth_bypass=False,
                extractor=_custom_edu_parser,
            )
        )

    plugin_id = "test_custom_edu_html"
    public_extractor.register_extractor_plugin(
        public_extractor.ExtractorPlugin(
            id=plugin_id,
            name="Test Custom Edu HTML",
            description="Compliant test parser",
            media_types=("text/html",),
            no_auth_bypass=True,
            extractor=_custom_edu_parser,
        )
    )
    real_payload = json.dumps([{"stem": "1+1=?", "qtype": "short", "answer": "2"}]).encode("utf-8")

    def _fake_gai(host, port, *a, **kw):
        if host in ("open.example.edu", "cdn.example.org"):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))]
        raise socket.gaierror(11001, f"blocked {host}")

    monkeypatch.setattr(socket, "getaddrinfo", _fake_gai)

    class _Slice8Transport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            host = request.url.host or ""
            if host == "open.example.edu":
                return httpx.Response(
                    200,
                    text="<html><head><title>Open Edu Quiz</title></head><body><p>Public problem</p></body></html>",
                    headers={"content-type": "text/html; charset=utf-8"},
                    request=request,
                )
            if host == "cdn.example.org":
                return httpx.Response(
                    200,
                    content=real_payload,
                    headers={"content-type": "application/json"},
                    request=request,
                )
            return httpx.Response(404, request=request)

    orig_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: orig_client(*a, **{**kw, "transport": _Slice8Transport()}),
    )

    try:
        before = _formal_repo_counts()
        r_plug = client.post(
            "/api/store/extract/public-web",
            json={"url": "https://open.example.edu/public-quiz", "stage": "高中", "subject": "物理", "max_items": 3},
        )
        assert r_plug.status_code == 200
        pd = r_plug.json()
        assert pd["plugin_id"] == plugin_id
        assert pd["staged"] is True
        assert pd["formal_writes"] == 0
        assert pd["drafts_created"] == 1
        assert "插件抽取题" in pd["drafts"][0]["payload"]["stem"]
        assert len(invoked) == 1
        assert _formal_repo_counts() == before
    finally:
        public_extractor._PLUGINS.pop(plugin_id, None)

    # 2. Kuphaldt kup_gates.pdf parser extracts real logic-gate Q&As (not CC license boilerplate)
    pdf_path = catalog_store._seed_packs_root() / "worksheets" / "kuphaldt-digital-cc-by" / "kup_gates.pdf"
    r_kup = client.post(
        "/api/store/extract/public-pdf",
        data={"title": "Kuphaldt Logic Gates", "stage": "大学", "subject": "数字电路", "max_items": "5"},
        files={"file": (pdf_path.name, pdf_path.read_bytes(), "application/pdf")},
    )
    assert r_kup.status_code == 200
    kup_d = r_kup.json()
    assert kup_d["drafts_created"] >= 3
    stems = [d["payload"]["stem"] for d in kup_d["drafts"]]
    assert any("gate" in s.lower() or "boolean" in s.lower() or "logic" in s.lower() for s in stems)
    assert not any("Creative Commons Attribution" in s for s in stems)

    # 3. Option-length mismatch fallback NEVER persists to store_question_translations
    _model, _calls, fail_mode = _register_fake_online_model(client, monkeypatch, billing_mode="payg", price_in=1.0, price_out=2.0)
    inst = client.post("/api/store/packs/digital-logic-zh/install").json()
    qs = client.get(f"/api/learn/sets/{inst['target_id']}").json()["questions"]
    mc_q = next(q for q in qs if len(q.get("options") or []) >= 2)
    fail_mode["mode"] = "option_mismatch"
    r_mis = client.post(
        f"/api/store/packs/{inst['target_id']}/translate",
        json={"target_lang": "fr", "question_ids": [mc_q["id"]], "limit": 1},
    )
    assert r_mis.status_code == 200
    assert db.q("SELECT * FROM store_question_translations WHERE question_id=? AND target_lang='fr'", (mc_q["id"],)) == []
    fail_mode["mode"] = None

    # 4. Mid-batch aux_daily_call_limit halts confirmed batch at 429 before exceeding limit
    registry.save_budget_config({"payg_daily_usd_limit": 0.0, "subscription_daily_call_limit": 0, "aux_daily_call_limit": 2})
    calls_before_mid = len(_calls)
    r_mid = client.post(
        "/api/store/packs/digital-classic-kuphaldt/translate",
        json={"target_lang": "it", "limit": 6, "confirm_batch": True},
    )
    assert r_mid.status_code == 429
    # Must stop right at limit (at most 2 calls executed before 3rd item is blocked)
    assert len(_calls) - calls_before_mid <= 2
    registry.save_budget_config({"aux_daily_call_limit": 0})

    # 5. split_markdown_sections preserves preamble and carries intermediate # Chapter heading onto next ## section
    chaptered_md = (
        "# 全书总标题\n\n"
        "SPDX-License-Identifier: MIT\n\n"
        "这是开篇导言，必须保留在第一节中。\n\n"
        "## 1.1 基础概念\n"
        "第一章内容。\n\n"
        "# 第二章 进阶主题\n\n"
        "## 2.1 进阶推导\n"
        "第二章内容。\n"
    )
    secs = pack_splitter.split_markdown_sections(chaptered_md)
    assert len(secs) == 2
    assert "这是开篇导言，必须保留在第一节中。" in secs[0]["body"]
    assert "# 第二章 进阶主题" not in secs[0]["body"]
    assert "# 第二章 进阶主题" in secs[1]["body"]

    # 6. Single-URL download_url remote entry enforces top-level sha256 verification (422 on mismatch)
    wrong_sha = hashlib.sha256(b"different-bytes").hexdigest()
    fake_idx = dict(catalog_store._load_index_json())
    fake_idx["remote_packs"] = list(fake_idx.get("remote_packs") or []) + [
        {
            "id": "remote-single-sha-check-t12",
            "title": "Single URL SHA256 Check",
            "kind": "quiz",
            "stages": ["大学"],
            "subjects": ["数学"],
            "download_url": "https://cdn.example.org/packs/check.json",
            "sha256": wrong_sha,
            "license": "MIT",
        }
    ]
    monkeypatch.setattr(catalog_store, "_load_index_json", lambda: fake_idx)
    r_bad_sha = client.post("/api/store/packs/remote-single-sha-check-t12/install")
    assert r_bad_sha.status_code == 422
    assert "SHA-256" in r_bad_sha.json().get("detail", "")







