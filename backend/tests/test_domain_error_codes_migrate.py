"""Ticket 21: 核心领域与存储服务层英文错误码批量迁移与关键路径去吞错测试。"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient


def _run_node_esm(script: str) -> str:
    root = Path(__file__).resolve().parent.parent.parent
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ},
    )
    assert proc.returncode == 0, f"Node ESM failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return proc.stdout.strip()


def test_slice1_domain_exception_hierarchy_and_handler_precedence():
    """Slice 1: Domain exception subclasses preserve stdlib types AND emit structured AppError payloads."""
    from app.errors import (
        AppError,
        DomainKeyError,
        DomainNotFoundError,
        DomainRuntimeError,
        DomainTypeError,
        DomainValueError,
    )
    from app.main import register_exception_handlers

    e_val = DomainValueError("ERR_INVALID_PARAM", params={"field": "name"})
    assert isinstance(e_val, AppError) and isinstance(e_val, ValueError)
    assert e_val.error_code == "ERR_INVALID_PARAM"
    assert e_val.params == {"field": "name"}
    assert e_val.status_code == 400
    assert str(e_val) == "ERR_INVALID_PARAM"

    e_key = DomainKeyError("ERR_NOT_FOUND", params={"resource": "pack_1"})
    assert isinstance(e_key, AppError) and isinstance(e_key, KeyError)
    assert e_key.status_code == 404
    # Must NOT wrap in Python KeyError repr quotes ("'ERR_NOT_FOUND'")
    assert str(e_key) == "ERR_NOT_FOUND"

    e_nf = DomainNotFoundError("ERR_NOT_FOUND", params={"resource": "goal_1"})
    assert isinstance(e_nf, AppError) and isinstance(e_nf, ValueError)
    assert e_nf.status_code == 404

    e_type = DomainTypeError("ERR_INVALID_PARAM", params={"field": "strategy"})
    assert isinstance(e_type, AppError) and isinstance(e_type, TypeError)

    e_rt = DomainRuntimeError("ERR_INTERNAL", status_code=503, params={"reason": "db"})
    assert isinstance(e_rt, AppError) and isinstance(e_rt, RuntimeError)
    assert e_rt.status_code == 503

    # Verify FastAPI exception handler dispatch picks AppError over ValueError
    sub = FastAPI()
    register_exception_handlers(sub)

    @sub.get("/domain-val")
    def _val():
        raise DomainValueError("ERR_OUT_OF_RANGE", status_code=400, params={"field": "k", "min": 1, "max": 10})

    @sub.get("/domain-nf")
    def _nf():
        raise DomainNotFoundError("ERR_NOT_FOUND", params={"resource": "concept"})

    with TestClient(sub) as tc:
        r1 = tc.get("/domain-val")
        assert r1.status_code == 400
        assert r1.json() == {
            "detail": "ERR_OUT_OF_RANGE",
            "error_code": "ERR_OUT_OF_RANGE",
            "params": {"field": "k", "min": 1, "max": 10},
        }
        r2 = tc.get("/domain-nf")
        assert r2.status_code == 404
        assert r2.json() == {
            "detail": "ERR_NOT_FOUND",
            "error_code": "ERR_NOT_FOUND",
            "params": {"resource": "concept"},
        }


def test_slice1_frontend_format_api_error_handles_unmigrated_detail_and_pydantic_422():
    """Slice 1: formatApiError translates plain ERR_* detail strings and Pydantic 422 arrays cleanly."""
    out = _run_node_esm(
        """
        import { formatApiError } from './frontend/js/i18n_errors.js';

        const plainZh = formatApiError({ detail: 'ERR_AIRGAPPED_OFFLINE' }, 'zh-CN');
        const plainEn = formatApiError({ detail: 'ERR_AIRGAPPED_OFFLINE' }, 'en');

        const pydRangeEn = formatApiError({
          detail: [{ loc: ['body', 'sprint_config', 'rollover_hour'], msg: 'Input should be less than or equal to 12', type: 'less_than_equal', ctx: { le: 12 } }]
        }, 'en');
        const pydRangeZh = formatApiError({
          detail: [{ loc: ['body', 'sprint_config', 'rollover_hour'], msg: 'Input should be less than or equal to 12', type: 'less_than_equal', ctx: { le: 12 } }]
        }, 'zh-CN');

        const pydValCodeEn = formatApiError({
          detail: [{ loc: ['body', 'sprint_config'], msg: 'Value error, ERR_AIRGAPPED_OFFLINE', type: 'value_error' }]
        }, 'en');
        const pydValCodeZh = formatApiError({
          detail: [{ loc: ['body', 'sprint_config'], msg: 'Value error, ERR_AIRGAPPED_OFFLINE', type: 'value_error' }]
        }, 'zh-CN');

        const bareHostEn = formatApiError({ detail: 'ERR_SSRF_BLOCKED_HOST' }, 'en');
        const bareHostZh = formatApiError({ detail: 'ERR_SSRF_BLOCKED_HOST' }, 'zh-CN');
        const colonHostEn = formatApiError({ detail: 'ERR_SSRF_BLOCKED_HOST: 169.254.169.254' }, 'en');

        console.log(JSON.stringify({ plainZh, plainEn, pydRangeEn, pydRangeZh, pydValCodeEn, pydValCodeZh, bareHostEn, bareHostZh, colonHostEn }));
        """
    )
    data = json.loads(out)
    assert any("\u4e00" <= ch <= "\u9fff" for ch in data["plainZh"])
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in data["plainEn"])
    assert "ERR_AIRGAPPED_OFFLINE" not in data["plainEn"]
    assert "[object Object]" not in data["pydRangeEn"]
    assert "[object Object]" not in data["pydRangeZh"]
    assert "rollover_hour" in data["pydRangeEn"] and "12" in data["pydRangeEn"]
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in data["pydRangeEn"])
    assert "rollover_hour" in data["pydRangeZh"] and "12" in data["pydRangeZh"]
    assert "Airgapped" in data["pydValCodeEn"] or "airgapped" in data["pydValCodeEn"].lower()
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in data["pydValCodeEn"])
    assert any("\u4e00" <= ch <= "\u9fff" for ch in data["pydValCodeZh"])
    assert "ERR_SSRF_BLOCKED_HOST" not in data["bareHostEn"] and "{host}" not in data["bareHostEn"]
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in data["bareHostEn"])
    assert "ERR_SSRF_BLOCKED_HOST" not in data["bareHostZh"] and "{host}" not in data["bareHostZh"]
    assert any("\u4e00" <= ch <= "\u9fff" for ch in data["bareHostZh"])
    assert "169.254.169.254" in data["colonHostEn"] and "{host}" not in data["colonHostEn"]


def test_slice2_config_net_guard_util_structured_english_errors(client, monkeypatch):
    """Slice 2: config, net_guard, and util emit structured English error_codes with zero CJK."""
    import asyncio
    import re
    import pytest
    from pydantic import ValidationError
    from app import config, db, net_guard, util
    from app.errors import AppError

    cjk = re.compile(r"[\u4e00-\u9fff]")

    # config.py Pydantic validators must emit English error codes (zero CJK)
    with pytest.raises(ValidationError) as ei_bool_int:
        config.SprintConfigPrefs(daily_minutes=True)
    assert not cjk.search(str(ei_bool_int.value))
    assert "ERR_CONFIG_BOOL_NOT_INT" in str(ei_bool_int.value)

    with pytest.raises(ValidationError) as ei_bool_flt:
        config.ReferencePriceEntry(price_in=True)
    assert not cjk.search(str(ei_bool_flt.value))
    assert "ERR_CONFIG_BOOL_NOT_FLOAT" in str(ei_bool_flt.value)

    with pytest.raises(ValidationError) as ei_nan:
        config.ReferencePriceEntry(price_in="nan")
    assert not cjk.search(str(ei_nan.value))
    assert "ERR_CONFIG_NOT_FINITE" in str(ei_nan.value)

    with pytest.raises(ValidationError) as ei_date:
        config.SprintConfigPrefs(exam_date="not-a-date")
    assert not cjk.search(str(ei_date.value))
    assert "ERR_CONFIG_EXAM_DATE_INVALID" in str(ei_date.value)

    # net_guard.validate_outbound_url & validate_outbound_url_detail emit English codes
    ok, code, params = net_guard.validate_outbound_url_detail("http://169.254.169.254/latest/meta-data/")
    assert ok is False
    assert code == "ERR_SSRF_BLOCKED_IP"
    assert params.get("host") == "169.254.169.254"
    ok2, err2 = net_guard.validate_outbound_url("http://127.0.0.1:8765/")
    assert ok2 is False and err2.startswith("ERR_") and not cjk.search(err2)

    # util.validate_safe_external_url raises DomainValueError (AppError + ValueError)
    with pytest.raises(ValueError) as ei_url:
        util.validate_safe_external_url("http://127.0.0.1:8765/")
    assert isinstance(ei_url.value, AppError)
    assert ei_url.value.error_code == "ERR_SSRF_BLOCKED_IP"
    assert not cjk.search(str(ei_url.value))

    # net_guard.safe_request raises structured AirgappedBlockedError / UnsafeOutboundUrlError
    prefs = config.default_user_preferences()
    prefs["privacy"]["airgapped_offline"] = True
    prefs["privacy"]["local_only"] = True
    db.set_setting("user_preferences", prefs)
    try:
        with pytest.raises(net_guard.AirgappedBlockedError) as ei_air:
            asyncio.run(net_guard.safe_request(object(), "GET", "https://1.1.1.1/"))
        assert isinstance(ei_air.value, AppError)
        assert ei_air.value.error_code == "ERR_AIRGAPPED_OFFLINE"
        assert not cjk.search(str(ei_air.value))
    finally:
        prefs["privacy"]["airgapped_offline"] = False
        prefs["privacy"]["local_only"] = False
        db.set_setting("user_preferences", prefs)

    with pytest.raises(net_guard.UnsafeOutboundUrlError) as ei_ssrf:
        asyncio.run(net_guard.safe_request(object(), "GET", "http://localhost:8765/"))
    assert isinstance(ei_ssrf.value, AppError)
    assert ei_ssrf.value.error_code == "ERR_SSRF_BLOCKED_HOST"
    assert not cjk.search(str(ei_ssrf.value))


def test_slice3_vault_parser_and_store_structured_english_errors(client):
    """Slice 3: vault parser & store emit structured English error_codes preserving NoteNotFoundError/ValueError."""
    import re
    import pytest
    from app.errors import AppError
    from app.vault import parser as P, store

    cjk = re.compile(r"[\u4e00-\u9fff]")

    # parser.py public seam
    with pytest.raises(ValueError) as ei_fm:
        P.dump_frontmatter(["not", "a", "dict"])  # type: ignore[arg-type]
    assert isinstance(ei_fm.value, AppError)
    assert ei_fm.value.error_code == "ERR_VAULT_FRONTMATTER_NOT_DICT"
    assert not cjk.search(str(ei_fm.value))

    # store.py trash path validation
    with pytest.raises(ValueError) as ei_trash:
        store.restore_from_trash("../evil.md")
    assert isinstance(ei_trash.value, AppError)
    assert ei_trash.value.error_code == "ERR_VAULT_TRASH_PATH_INVALID"
    assert not cjk.search(str(ei_trash.value))

    # store.py path validation
    with pytest.raises(ValueError) as ei_trav:
        store.write_note("../escape.md", "boom")
    assert isinstance(ei_trav.value, AppError)
    assert ei_trav.value.error_code == "ERR_VAULT_PATH_TRAVERSAL"
    assert not cjk.search(str(ei_trav.value))

    with pytest.raises(ValueError) as ei_empty:
        store.write_note("", "boom")
    assert isinstance(ei_empty.value, AppError)
    assert ei_empty.value.error_code == "ERR_VAULT_PATH_EMPTY"
    assert not cjk.search(str(ei_empty.value))

    # NoteNotFoundError preserves FileNotFoundError + ValueError + AppError
    with pytest.raises(store.NoteNotFoundError) as ei_nf:
        store.update_frontmatter("missing_note_xyz.md", {"tags": ["a"]})
    assert isinstance(ei_nf.value, AppError)
    assert isinstance(ei_nf.value, FileNotFoundError)
    assert isinstance(ei_nf.value, ValueError)
    assert ei_nf.value.status_code == 404
    assert ei_nf.value.error_code == "ERR_VAULT_NOTE_NOT_FOUND"
    assert not cjk.search(str(ei_nf.value))

    # Canvas validation
    with pytest.raises(ValueError) as ei_cv:
        store.write_canvas("bad_canvas", {"nodes": [{"id": "", "type": "text"}], "edges": []})
    assert isinstance(ei_cv.value, AppError)
    assert ei_cv.value.error_code == "ERR_VAULT_CANVAS_NODE_ID_INVALID"
    assert not cjk.search(str(ei_cv.value))


def test_slice4_graph_domain_and_http_structured_english_errors(client):
    """Slice 4: graph & pyramid emit structured English error_codes over both Python and FastAPI HTTP seams."""
    import re
    import pytest
    from app.errors import AppError
    from app.graph import graph as g, pyramid as pm

    cjk = re.compile(r"[\u4e00-\u9fff]")

    # Direct HTTP seam: POST /api/graph/concepts with invalid kind emits structured {detail, error_code, params}
    r_bad_kind = client.post("/api/graph/concepts", json={"name": "Fourier", "kind": "invalid_kind"})
    assert r_bad_kind.status_code == 400
    body = r_bad_kind.json()
    assert body["error_code"] == "ERR_GRAPH_CONCEPT_KIND_INVALID"
    assert body["params"]["kind"] == "invalid_kind"
    assert not cjk.search(str(body))

    # Direct HTTP seam: POST /api/graph/concepts with empty name
    r_empty = client.post("/api/graph/concepts", json={"name": "   "})
    assert r_empty.status_code == 400
    assert r_empty.json()["error_code"] == "ERR_GRAPH_CONCEPT_NAME_EMPTY"
    assert not cjk.search(str(r_empty.json()))

    # Python domain seams
    with pytest.raises(ValueError) as ei_merge:
        g.merge_concepts("same_id", "same_id")
    assert isinstance(ei_merge.value, AppError)
    assert ei_merge.value.error_code == "ERR_GRAPH_MERGE_SELF"
    assert not cjk.search(str(ei_merge.value))

    with pytest.raises(ValueError) as ei_hops:
        g.zpd([], hops=-1)
    assert isinstance(ei_hops.value, AppError)
    assert ei_hops.value.error_code == "ERR_GRAPH_HOPS_MIN"
    assert not cjk.search(str(ei_hops.value))

    with pytest.raises(ValueError) as ei_lvl:
        pm.get_summaries(level=9)
    assert isinstance(ei_lvl.value, AppError)
    assert ei_lvl.value.error_code == "ERR_GRAPH_PYRAMID_LEVEL_INVALID"
    assert not cjk.search(str(ei_lvl.value))


def test_slice5_learn_domain_and_http_structured_english_errors(client):
    """Slice 5: learn domain (drafts, fsrs, learner, exercises, planner) emits structured English error_codes."""
    import re
    import pytest
    from app.errors import AppError
    from app.learn import NotFound, drafts, exercises, fsrs, learner, planner

    cjk = re.compile(r"[\u4e00-\u9fff]")

    # Direct HTTP seam: PUT /api/learn/profile with out-of-range daily_minutes
    r_prof = client.put("/api/learn/profile", json={"daily_minutes": 9999})
    assert r_prof.status_code == 400
    body_prof = r_prof.json()
    assert body_prof["error_code"] == "ERR_LEARN_DAILY_MINUTES_RANGE"
    assert not cjk.search(str(body_prof))

    # Direct HTTP seam: POST /api/learn/cards with empty kind
    r_card = client.post("/api/learn/cards", json={"kind": "", "ref_id": "x"})
    assert r_card.status_code == 400
    assert r_card.json()["error_code"] == "ERR_LEARN_CARD_KIND_EMPTY"
    assert not cjk.search(str(r_card.json()))

    # drafts
    with pytest.raises(ValueError) as ei_dr:
        drafts.create_draft("invalid_kind", "t", {})
    assert isinstance(ei_dr.value, AppError)
    assert ei_dr.value.error_code == "ERR_LEARN_DRAFT_KIND_INVALID"
    assert not cjk.search(str(ei_dr.value))

    # fsrs NotFound preserves ValueError + AppError
    with pytest.raises(NotFound) as ei_card:
        fsrs.review("missing_card", 3)
    assert isinstance(ei_card.value, AppError) and isinstance(ei_card.value, ValueError)
    assert ei_card.value.status_code == 404
    assert ei_card.value.error_code == "ERR_LEARN_CARD_NOT_FOUND"
    assert not cjk.search(str(ei_card.value))

    # learner
    with pytest.raises(ValueError) as ei_sig:
        learner.record_signal("unknown_signal", 0.5)
    assert isinstance(ei_sig.value, AppError)
    assert ei_sig.value.error_code == "ERR_LEARN_SIGNAL_UNKNOWN"
    assert not cjk.search(str(ei_sig.value))

    # exercises
    with pytest.raises(ValueError) as ei_set:
        exercises.create_set("")
    assert isinstance(ei_set.value, AppError)
    assert ei_set.value.error_code == "ERR_LEARN_SET_NAME_EMPTY"
    assert not cjk.search(str(ei_set.value))

    # planner
    with pytest.raises(NotFound) as ei_goal:
        planner.update_goal("missing_goal", {"title": "A"})
    assert isinstance(ei_goal.value, AppError)
    assert ei_goal.value.error_code == "ERR_LEARN_GOAL_NOT_FOUND"
    assert not cjk.search(str(ei_goal.value))


def test_slice6_store_and_public_extractor_structured_english_errors(client):
    """Slice 6: store catalog_store & public_extractor emit structured English error_codes with zero CJK."""
    import asyncio
    import re
    import pytest
    from app.errors import AppError
    from app.store import catalog_store, public_extractor

    cjk = re.compile(r"[\u4e00-\u9fff]")

    # Missing pack raises DomainKeyError (AppError + KeyError) with clean str (no repr quotes)
    with pytest.raises(KeyError) as ei_miss:
        asyncio.run(catalog_store.get_pack_detail("nonexistent-pack-xyz"))
    assert isinstance(ei_miss.value, AppError)
    assert ei_miss.value.error_code == "ERR_STORE_PACK_NOT_FOUND"
    assert str(ei_miss.value) == "ERR_STORE_PACK_NOT_FOUND"
    assert not cjk.search(str(ei_miss.value))

    # Link-only pack raises DomainValueError
    with pytest.raises(ValueError) as ei_link:
        asyncio.run(catalog_store.install_pack("link-luogu"))
    assert isinstance(ei_link.value, AppError)
    assert ei_link.value.error_code == "ERR_STORE_EXTERNAL_LINK_ONLY"
    assert not cjk.search(str(ei_link.value))

    # Empty question import raises DomainValueError
    with pytest.raises(ValueError) as ei_imp:
        catalog_store.import_user_questions(set_name="t", text="   ", fmt="json")
    assert isinstance(ei_imp.value, AppError)
    assert ei_imp.value.error_code == "ERR_STORE_IMPORT_EMPTY"
    assert not cjk.search(str(ei_imp.value))

    # SHA-256 verification failure raises RemoteFetchError (AppError + RuntimeError) with "SHA-256" in detail
    with pytest.raises(catalog_store.RemoteFetchError) as ei_sha:
        catalog_store._verify_remote_sha256(b"abc", "0" * 64, "sample-pack")
    assert isinstance(ei_sha.value, AppError)
    assert ei_sha.value.status_code == 422
    assert ei_sha.value.error_code == "ERR_STORE_SHA256_MISMATCH"
    assert "SHA-256" in str(ei_sha.value)
    assert not cjk.search(str(ei_sha.value))

    # public_extractor validation & empty PDF
    with pytest.raises(ValueError) as ei_plug:
        public_extractor.register_extractor_plugin(
            public_extractor.ExtractorPlugin(id="bad", name="bad", description="", media_types=(), no_auth_bypass=False)
        )
    assert isinstance(ei_plug.value, AppError)
    assert ei_plug.value.error_code == "ERR_EXTRACT_AUTH_BYPASS_FORBIDDEN"
    assert not cjk.search(str(ei_plug.value))

    with pytest.raises(ValueError) as ei_pdf:
        public_extractor.extract_from_public_pdf("empty.pdf", b"")
    assert isinstance(ei_pdf.value, AppError)
    assert ei_pdf.value.error_code == "ERR_EXTRACT_PDF_EMPTY"
    assert not cjk.search(str(ei_pdf.value))

    with pytest.raises(public_extractor.PublicExtractError) as ei_big:
        public_extractor.extract_from_public_pdf("big.pdf", b"x" * (public_extractor.MAX_PDF_BYTES + 1))
    assert isinstance(ei_big.value, AppError)
    assert ei_big.value.status_code == 413
    assert ei_big.value.error_code == "ERR_EXTRACT_PDF_TOO_LARGE"
    assert not cjk.search(str(ei_big.value))


def test_slice7_rag_and_memory_structured_english_errors(client):
    """Slice 7: rag (kb, catalog, ingest, verify) & memory (strategies, lab) emit structured English error_codes."""
    import asyncio
    import re
    import pytest
    from app.errors import AppError
    from app.memory import lab, strategies
    from app.rag import catalog as rag_catalog, ingest, kb, verify

    cjk = re.compile(r"[\u4e00-\u9fff]")

    # Direct HTTP seam: POST /api/kb with empty name emits structured error_code
    r_kb = client.post("/api/kb", json={"name": "   "})
    assert r_kb.status_code == 400
    assert r_kb.json()["error_code"] == "ERR_KB_NAME_EMPTY"
    assert not cjk.search(str(r_kb.json()))

    # Private vault isolation via kb.add_document
    created = kb.create_kb("Slice7 KB")
    with pytest.raises(ValueError) as ei_priv:
        asyncio.run(kb.add_document(created["id"], title="secret", text="top secret", source="vault:_private/diary.md"))
    assert isinstance(ei_priv.value, AppError)
    assert ei_priv.value.error_code == "ERR_PRIVATE_VAULT_ISOLATED"
    assert not cjk.search(str(ei_priv.value))

    # rag.catalog
    with pytest.raises(ValueError) as ei_cat:
        asyncio.run(rag_catalog.install_catalog_kb("missing_cat_xyz"))
    assert isinstance(ei_cat.value, AppError)
    assert ei_cat.value.error_code == "ERR_KB_CATALOG_NOT_FOUND"
    assert not cjk.search(str(ei_cat.value))

    # rag.ingest
    with pytest.raises(ValueError) as ei_ext:
        ingest.extract_text("evil.exe", b"MZ")
    assert isinstance(ei_ext.value, AppError)
    assert ei_ext.value.error_code == "ERR_INGEST_FORMAT_UNSUPPORTED"
    assert not cjk.search(str(ei_ext.value))

    # rag.verify
    with pytest.raises(ValueError) as ei_ver:
        verify.citation_check("answer", -1)
    assert isinstance(ei_ver.value, AppError)
    assert ei_ver.value.error_code == "ERR_RAG_VERIFY_NSOURCES_NEGATIVE"
    assert not cjk.search(str(ei_ver.value))

    # memory.strategies
    with pytest.raises(TypeError) as ei_type:
        strategies.register_strategy("not_a_strategy")  # type: ignore[arg-type]
    assert isinstance(ei_type.value, AppError)
    assert ei_type.value.error_code == "ERR_MEM_STRATEGY_TYPE_INVALID"
    assert not cjk.search(str(ei_type.value))

    with pytest.raises(ValueError) as ei_unk:
        strategies.get_strategy("unknown_mem_strat")
    assert isinstance(ei_unk.value, AppError)
    assert ei_unk.value.error_code == "ERR_MEM_STRATEGY_UNKNOWN"
    assert not cjk.search(str(ei_unk.value))

    # memory.lab
    with pytest.raises(ValueError) as ei_lab:
        asyncio.run(lab.compare("   ", "v1", "v2"))
    assert isinstance(ei_lab.value, AppError)
    assert ei_lab.value.error_code == "ERR_MEM_LAB_QUERY_EMPTY"
    assert not cjk.search(str(ei_lab.value))


def test_slice8_providers_structured_english_errors(client):
    """Slice 8: providers (base, openai_compat, anthropic, registry) emit structured English error_codes with zero CJK."""
    import asyncio
    import re
    import pytest
    from app import db
    from app.errors import AppError
    from app.providers import registry
    from app.providers.base import BudgetExceededError, Message, Provider, ProviderError

    cjk = re.compile(r"[\u4e00-\u9fff]")

    # Base Provider.embed raises structured ProviderError
    base_p = Provider({"provider": "anthropic", "id": "m1"}, None)
    with pytest.raises(ProviderError) as ei_emb:
        asyncio.run(base_p.embed(["hello"]))
    assert isinstance(ei_emb.value, AppError)
    assert ei_emb.value.error_code == "ERR_PROVIDER_EMBED_UNSUPPORTED"
    assert not cjk.search(str(ei_emb.value))

    # save_model / delete_model / set_route / save_budget_config
    with pytest.raises(ValueError) as ei_prov:
        registry.save_model({"name": "Bad", "provider": "nonexistent_prov", "model": "x"})
    assert isinstance(ei_prov.value, AppError)
    assert ei_prov.value.error_code == "ERR_PROVIDER_UNKNOWN"
    assert not cjk.search(str(ei_prov.value))

    with pytest.raises(ValueError) as ei_del:
        registry.delete_model("mock")
    assert isinstance(ei_del.value, AppError)
    assert ei_del.value.error_code == "ERR_PROVIDER_MOCK_DELETE_FORBIDDEN"
    assert not cjk.search(str(ei_del.value))

    with pytest.raises(ValueError) as ei_task:
        registry.set_route("no_such_task", "mock")
    assert isinstance(ei_task.value, AppError)
    assert ei_task.value.error_code == "ERR_PROVIDER_TASK_UNKNOWN"
    assert not cjk.search(str(ei_task.value))

    with pytest.raises(ValueError) as ei_mid:
        registry.set_route("chat", "missing_model_id")
    assert isinstance(ei_mid.value, AppError)
    assert ei_mid.value.error_code == "ERR_PROVIDER_MODEL_NOT_FOUND"
    assert not cjk.search(str(ei_mid.value))

    with pytest.raises(ValueError) as ei_pt:
        registry.save_budget_config({"price_table": "not_a_dict"})
    assert isinstance(ei_pt.value, AppError)
    assert ei_pt.value.error_code == "ERR_BUDGET_PRICE_TABLE_INVALID"
    assert not cjk.search(str(ei_pt.value))

    # Direct HTTP seam: DELETE /api/system/models/mock returns structured error_code
    r_del = client.delete("/api/system/models/mock")
    assert r_del.status_code == 400
    assert r_del.json()["error_code"] == "ERR_PROVIDER_MOCK_DELETE_FORBIDDEN"
    assert not cjk.search(str(r_del.json()))

    # Direct HTTP seam: PUT /api/system/routes with unknown task
    r_rt = client.put("/api/system/routes", json={"routes": {"unknown_task_xyz": "mock"}})
    assert r_rt.status_code == 400
    assert r_rt.json()["error_code"] == "ERR_PROVIDER_TASK_UNKNOWN"
    assert not cjk.search(str(r_rt.json()))

    # Local model lock
    local_m = registry.save_model({
        "name": "Local Ollama Test",
        "provider": "openai",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
    })
    with pytest.raises(ProviderError) as ei_lock:
        registry.check_local_model_lock(local_m, task="title", purpose="title")
    assert isinstance(ei_lock.value, AppError)
    assert ei_lock.value.error_code == "ERR_PROVIDER_LOCAL_LOCK_BG"
    assert not cjk.search(str(ei_lock.value))

    # Airgapped cloud block
    cloud_m = registry.save_model({
        "name": "Cloud Test",
        "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "api_key": "tok-test-dummy-1",
    })
    db.set_setting("user_preferences", {"privacy": {"airgapped_offline": True}})
    try:
        llm = registry.LLM(cloud_m, task="chat")
        with pytest.raises(ProviderError) as ei_ag:
            asyncio.run(llm.complete([Message("user", "hi")]))
        assert isinstance(ei_ag.value, AppError)
        assert ei_ag.value.error_code == "ERR_AIRGAPPED_CLOUD_BLOCKED"
        assert not cjk.search(str(ei_ag.value))
    finally:
        db.set_setting("user_preferences", {"privacy": {"airgapped_offline": False}})

    # Rerank mock + SSRF block
    with pytest.raises(ProviderError) as ei_rr_mock:
        asyncio.run(registry.llm_for("chat").rerank("q", ["doc1"]))
    assert isinstance(ei_rr_mock.value, AppError)
    assert ei_rr_mock.value.error_code == "ERR_PROVIDER_MOCK_RERANK_UNSUPPORTED"
    assert not cjk.search(str(ei_rr_mock.value))

    rr_ssrf = {
        "id": "ssrf_rerank_test",
        "name": "SSRF Rerank",
        "provider": "openai",
        "base_url": "http://169.254.169.254/latest",
        "model": "bge-reranker",
    }
    with pytest.raises(ValueError) as ei_save_ssrf:
        registry.save_model(rr_ssrf)
    assert isinstance(ei_save_ssrf.value, AppError)
    assert ei_save_ssrf.value.error_code == "ERR_SSRF_BLOCKED_IP"
    assert not cjk.search(str(ei_save_ssrf.value))
    with pytest.raises(ProviderError) as ei_rr_ssrf:
        asyncio.run(registry.LLM(rr_ssrf, task="rerank", explicit_override=True).rerank("q", ["doc1"]))
    assert isinstance(ei_rr_ssrf.value, AppError)
    assert ei_rr_ssrf.value.error_code == "ERR_PROVIDER_SSRF_METADATA"
    assert not cjk.search(str(ei_rr_ssrf.value))

    # Budget gate (per-model call limit)
    sub_m = registry.save_model({
        "name": "Sub Quota Model",
        "provider": "openai",
        "base_url": "https://open.bigmodel.cn/api/coding/paas/v4",
        "model": "glm-4.5-air",
        "extra": {"daily_call_limit": 1},
    })
    registry.record_trace(kind="llm", name="chat", model_id=sub_m["id"], cost=0.0)
    with pytest.raises(BudgetExceededError) as ei_bdg:
        registry.check_budget_gate(sub_m, purpose="chat")
    assert isinstance(ei_bdg.value, AppError)
    assert ei_bdg.value.error_code == "ERR_BUDGET_MODEL_CALL_LIMIT"
    assert not cjk.search(str(ei_bdg.value))


def _owned_domain_py_files():
    """Return all domain & storage service Python files covered by Ticket 21."""
    from pathlib import Path

    app_root = Path(__file__).resolve().parents[1] / "app"
    files = [
        app_root / "errors.py",
        app_root / "config.py",
        app_root / "db.py",
        app_root / "util.py",
        app_root / "net_guard.py",
    ]
    for subdir in ("vault", "graph", "learn", "store", "rag", "memory", "providers"):
        d = app_root / subdir
        if d.is_dir():
            files.extend(sorted(d.glob("*.py")))
    return [f for f in files if f.exists()]


def test_slice9_ast_zero_cjk_in_domain_raises():
    """Slice 9 Gate 1: Zero hardcoded CJK characters in any `raise` statement across all domain & storage modules."""
    import ast
    import re

    cjk = re.compile(r"[\u4e00-\u9fff]")
    violations: list[str] = []

    for path in _owned_domain_py_files():
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        rel = path.relative_to(path.parents[2] if path.parent.name != "app" else path.parents[1])
        for node in ast.walk(tree):
            if isinstance(node, ast.Raise) and node.exc is not None:
                for sub in ast.walk(node.exc):
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and cjk.search(sub.value):
                        violations.append(f"{rel}:{node.lineno}: {sub.value!r}")

    assert violations == [], f"Found hardcoded CJK in domain raise statements:\n" + "\n".join(violations)


def test_slice9_bilingual_error_dictionary_100pct_parity_and_node_rendering():
    """Slice 9 Gate 2: 100% of domain ERR_* codes exist in i18n_errors.js (zh-CN + en), zero duplicates, matching placeholders, 0 CJK in en."""
    import json
    import re
    import subprocess
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    i18n_errors_js = repo_root / "frontend" / "js" / "i18n_errors.js"
    js_src = i18n_errors_js.read_text(encoding="utf-8")

    # 1) Check zero colorful system Emoji in i18n_errors.js
    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\U0001F1E6-\U0001F1FF]")
    assert not emoji_re.search(js_src), "Colorful system Emoji found in frontend/js/i18n_errors.js"

    # 2) Static duplicate key check inside zh-CN and en sections
    def _extract_section_keys(block_text: str) -> list[str]:
        return re.findall(r"^\s{4}(ERR_[A-Z0-9_]+)\s*:", block_text, flags=re.MULTILINE)

    m_zh = re.search(r"'zh-CN':\s*\{(.*?)\n  \},", js_src, flags=re.DOTALL)
    m_en = re.search(r"\ben:\s*\{(.*?)\n  \},", js_src, flags=re.DOTALL)
    assert m_zh and m_en, "Could not locate zh-CN and en dictionaries in i18n_errors.js"

    zh_keys_list = _extract_section_keys(m_zh.group(1))
    en_keys_list = _extract_section_keys(m_en.group(1))
    zh_dups = sorted({k for k in zh_keys_list if zh_keys_list.count(k) > 1})
    en_dups = sorted({k for k in en_keys_list if en_keys_list.count(k) > 1})
    assert zh_dups == [], f"Duplicate zh-CN keys in i18n_errors.js: {zh_dups}"
    assert en_dups == [], f"Duplicate en keys in i18n_errors.js: {en_dups}"
    assert set(zh_keys_list) == set(en_keys_list), (
        f"zh-CN / en key mismatch: only_zh={sorted(set(zh_keys_list) - set(en_keys_list))}, "
        f"only_en={sorted(set(en_keys_list) - set(zh_keys_list))}"
    )

    # 3) Collect every ERR_* literal referenced across all owned domain/storage modules
    err_code_re = re.compile(r"""["'](ERR_[A-Z0-9_]+)["']""")
    domain_codes: set[str] = set()
    for path in _owned_domain_py_files():
        for code in err_code_re.findall(path.read_text(encoding="utf-8")):
            if code != "ERR_":
                domain_codes.add(code)

    assert len(domain_codes) >= 120, f"Expected broad domain error code coverage, got only {len(domain_codes)}"
    missing_zh = sorted(domain_codes - set(zh_keys_list))
    missing_en = sorted(domain_codes - set(en_keys_list))
    assert missing_zh == [], f"Domain error codes missing from zh-CN dictionary: {missing_zh}"
    assert missing_en == [], f"Domain error codes missing from en dictionary: {missing_en}"

    # 4) Execute real Node.js ESM check: placeholder parity + 0 CJK in rendered en + 0 uninterpolated placeholders
    js_url = i18n_errors_js.resolve().as_uri()
    node_script = f"""
import {{ ERROR_MESSAGES, formatErrorCode, formatApiError }} from {json.dumps(js_url)};

const zh = ERROR_MESSAGES['zh-CN'];
const en = ERROR_MESSAGES.en;
const keys = Object.keys(zh);
const phRe = /\\{{([A-Za-z0-9_.-]+)\\}}/g;
const cjkRe = /[\\u4e00-\\u9fff]/;

const placeholderMismatches = [];
const enCjk = [];
const enUnresolved = [];
const zhUnresolved = [];

for (const k of keys) {{
  const zhPh = [...new Set([...String(zh[k]).matchAll(phRe)].map(m => m[1]))].sort();
  const enPh = [...new Set([...String(en[k]).matchAll(phRe)].map(m => m[1]))].sort();
  if (JSON.stringify(zhPh) !== JSON.stringify(enPh)) {{
    placeholderMismatches.push({{ code: k, zh: zhPh, en: enPh }});
  }}
  const sampleParams = Object.fromEntries(enPh.map(p => [p, 'sample_' + p]));
  const renderedEn = formatErrorCode(k, sampleParams, 'en');
  const renderedZh = formatErrorCode(k, sampleParams, 'zh-CN');
  if (!renderedEn || cjkRe.test(renderedEn)) {{
    enCjk.push({{ code: k, rendered: renderedEn }});
  }}
  if (phRe.test(renderedEn)) {{
    enUnresolved.push({{ code: k, rendered: renderedEn }});
  }}
  phRe.lastIndex = 0;
  if (phRe.test(renderedZh)) {{
    zhUnresolved.push({{ code: k, rendered: renderedZh }});
  }}
  phRe.lastIndex = 0;
}}

const samplePydanticEn = formatApiError({{ detail: [{{ loc: ['body', 'rollover_hour'], msg: 'Input should be less than or equal to 23', type: 'less_than_equal', ctx: {{ le: 23 }} }}] }}, 'en');
const samplePydanticZh = formatApiError({{ detail: [{{ loc: ['body', 'rollover_hour'], msg: 'Input should be less than or equal to 23', type: 'less_than_equal', ctx: {{ le: 23 }} }}] }}, 'zh-CN');
const sampleLegacyEn = formatApiError({{ detail: 'ERR_PROVIDER_MOCK_DELETE_FORBIDDEN' }}, 'en');
const sampleLegacyZh = formatApiError({{ detail: 'ERR_PROVIDER_MOCK_DELETE_FORBIDDEN' }}, 'zh-CN');

console.log(JSON.stringify({{
  totalKeys: keys.length,
  placeholderMismatches,
  enCjk,
  enUnresolved,
  zhUnresolved,
  samplePydanticEn,
  samplePydanticZh,
  sampleLegacyEn,
  sampleLegacyZh,
}}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", node_script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    report = json.loads(proc.stdout)
    assert report["placeholderMismatches"] == [], f"Placeholder mismatches: {report['placeholderMismatches']}"
    assert report["enCjk"] == [], f"CJK found in rendered English messages: {report['enCjk']}"
    assert report["enUnresolved"] == [], f"Unresolved placeholders in en: {report['enUnresolved']}"
    assert report["zhUnresolved"] == [], f"Unresolved placeholders in zh-CN: {report['zhUnresolved']}"
    assert "23" in report["samplePydanticEn"] and not re.search(r"[\u4e00-\u9fff]", report["samplePydanticEn"])
    assert "23" in report["samplePydanticZh"]
    assert "mock" in report["sampleLegacyEn"].lower() and not re.search(r"[\u4e00-\u9fff]", report["sampleLegacyEn"])
    assert "模拟模型" in report["sampleLegacyZh"]


def test_slice9_ast_zero_silent_swallows_on_domain_modules():
    """Slice 9 Gate 3: Zero bare `except: pass`, `except Exception: pass`, `except sqlite3.Error: pass`, or `except OSError: pass` in domain modules."""
    import ast

    forbidden_types = {"Exception", "BaseException", "OSError", "IOError", "PermissionError", "sqlite3.Error"}
    violations: list[str] = []

    def _type_names(exc_node) -> list[str]:
        if exc_node is None:
            return ["<bare>"]
        if isinstance(exc_node, ast.Tuple):
            out = []
            for elt in exc_node.elts:
                out.extend(_type_names(elt))
            return out
        return [ast.unparse(exc_node)]

    for path in _owned_domain_py_files():
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        rel = path.relative_to(path.parents[2] if path.parent.name != "app" else path.parents[1])
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                    names = _type_names(node.type)
                    if any(n == "<bare>" or n in forbidden_types for n in names):
                        violations.append(f"{rel}:{node.lineno}: except {', '.join(names)}: pass")

    assert violations == [], "Found forbidden silent exception swallows:\n" + "\n".join(violations)


def test_slice10_review_and_verify_bugfixes(client):
    """Slice 10: regression proofs for Pydantic 422 JSON serialization, indirect CJK in params['reason'], and nested ERR_* translation."""
    import asyncio
    import re
    import pytest
    from app.errors import AppError
    from app.store import catalog_store

    cjk = re.compile(r"[\u4e00-\u9fff]")

    # 1) PUT /api/system/preferences with invalid exam_date MUST return 422 (never 500!) with ERR_CONFIG_EXAM_DATE_INVALID and 0 CJK
    r_date = client.put("/api/system/preferences", json={"sprint_config": {"exam_date": "not-a-date"}})
    assert r_date.status_code == 422, f"Expected 422, got {r_date.status_code}: {r_date.text}"
    body_date = r_date.json()
    assert "ERR_CONFIG_EXAM_DATE_INVALID" in json.dumps(body_date)
    assert not cjk.search(json.dumps(body_date, ensure_ascii=False))

    # 2) PUT /api/system/preferences with bool rollover_hour MUST return 422 (never 500!) with ERR_CONFIG_BOOL_NOT_INT and 0 CJK
    r_bool = client.put("/api/system/preferences", json={"rollover_hour": True})
    assert r_bool.status_code == 422, f"Expected 422, got {r_bool.status_code}: {r_bool.text}"
    body_bool = r_bool.json()
    assert "ERR_CONFIG_BOOL_NOT_INT" in json.dumps(body_bool)
    assert not cjk.search(json.dumps(body_bool, ensure_ascii=False))

    # 3) catalog_store.import_user_documents empty text -> params["reason"] has 0 CJK
    with pytest.raises(ValueError) as ei_doc:
        asyncio.run(catalog_store.import_user_documents(kb_name="EmptyDocTest", files=[("empty.txt", b"   ")]))
    assert isinstance(ei_doc.value, AppError)
    assert ei_doc.value.error_code == "ERR_STORE_DOC_IMPORT_FAILED"
    assert not cjk.search(json.dumps(ei_doc.value.to_payload(), ensure_ascii=False))

    # 4) catalog_store.import_user_questions invalid JSON item -> params["reason"] has 0 CJK
    with pytest.raises(ValueError) as ei_q:
        catalog_store.import_user_questions(
            set_name="BadQTest",
            text=json.dumps([{"stem": "Q1", "concepts": 123}]),
            fmt="json",
        )
    assert isinstance(ei_q.value, AppError)
    assert ei_q.value.error_code == "ERR_STORE_QUESTION_IMPORT_FAILED"
    assert not cjk.search(json.dumps(ei_q.value.to_payload(), ensure_ascii=False))

    # 5) Nested ERR_* code inside params["reason"] renders cleanly in Node.js (0 raw ERR_ and 0 CJK in en)
    out = _run_node_esm(
        """
        import { formatErrorCode } from './frontend/js/i18n_errors.js';
        const en = formatErrorCode('ERR_SSRF_REDIRECT_BLOCKED', { reason: 'ERR_PROVIDER_SSRF_METADATA', host: '169.254.169.254' }, 'en');
        const zh = formatErrorCode('ERR_SSRF_REDIRECT_BLOCKED', { reason: 'ERR_PROVIDER_SSRF_METADATA', host: '169.254.169.254' }, 'zh-CN');
        console.log(JSON.stringify({ en, zh }));
        """
    )
    rendered = json.loads(out)
    assert "ERR_" not in rendered["en"] and "169.254.169.254" in rendered["en"]
    assert not cjk.search(rendered["en"])
    assert "ERR_" not in rendered["zh"] and "169.254.169.254" in rendered["zh"]
    assert cjk.search(rendered["zh"])









