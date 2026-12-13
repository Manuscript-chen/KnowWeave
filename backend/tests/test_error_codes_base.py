"""Ticket 20: 后端结构化英文错误码异常基座与前端模块化双语错误词典测试。"""
from __future__ import annotations

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.testclient import TestClient


def test_app_error_emits_structured_payload_and_preserves_http_exception(client):
    from app.errors import AppError
    from app.main import app

    orig_routes = list(app.router.routes)
    test_router = APIRouter()

    @test_router.get("/__test_errors/app_error")
    def _raise_app_error():
        raise AppError("ERR_OUT_OF_RANGE", status_code=422, params={"field": "daily_minutes", "min": 1, "max": 720})

    @test_router.get("/__test_errors/app_error_with_detail")
    def _raise_app_error_with_detail():
        raise AppError(
            "ERR_NOT_FOUND",
            status_code=404,
            params={"resource": "note"},
            detail="Note resource not found",
        )

    @test_router.get("/__test_errors/plain_http")
    def _raise_plain_http():
        raise HTTPException(status_code=404, detail="legacy plain detail")

    app.include_router(test_router)
    try:
        r1 = client.get("/__test_errors/app_error")
        assert r1.status_code == 422
        assert r1.json() == {
            "detail": "ERR_OUT_OF_RANGE",
            "error_code": "ERR_OUT_OF_RANGE",
            "params": {"field": "daily_minutes", "min": 1, "max": 720},
        }

        r2 = client.get("/__test_errors/app_error_with_detail")
        assert r2.status_code == 404
        assert r2.json() == {
            "detail": "Note resource not found",
            "error_code": "ERR_NOT_FOUND",
            "params": {"resource": "note"},
        }

        r3 = client.get("/__test_errors/plain_http")
        assert r3.status_code == 404
        assert r3.json() == {"detail": "legacy plain detail"}
    finally:
        app.router.routes[:] = orig_routes


def test_register_exception_handlers_works_on_isolated_fastapi_app():
    from app.errors import AppError, error_payload
    from app.main import register_exception_handlers

    sub = FastAPI()
    register_exception_handlers(sub)

    @sub.get("/boom")
    def _boom():
        raise AppError("ERR_QUOTA_EXCEEDED", status_code=429, params={"used": 100, "limit": 100})

    @sub.get("/legacy-dict")
    def _legacy_dict():
        raise HTTPException(
            status_code=400,
            detail={"detail": "Bad input", "error_code": "ERR_INVALID_PARAM", "params": {"field": "name"}},
        )

    with TestClient(sub) as tc:
        res = tc.get("/boom")
        assert res.status_code == 429
        assert res.json() == {
            "detail": "ERR_QUOTA_EXCEEDED",
            "error_code": "ERR_QUOTA_EXCEEDED",
            "params": {"used": 100, "limit": 100},
        }

        res2 = tc.get("/legacy-dict")
        assert res2.status_code == 400
        assert res2.json() == {
            "detail": "Bad input",
            "error_code": "ERR_INVALID_PARAM",
            "params": {"field": "name"},
        }

    assert error_payload("ERR_NETWORK_ERROR", {"host": "127.0.0.1"}, detail="connect failed") == {
        "detail": "connect failed",
        "error_code": "ERR_NETWORK_ERROR",
        "params": {"host": "127.0.0.1"},
    }


def _run_node_esm(script: str) -> str:
    import os
    import subprocess
    from pathlib import Path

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


def test_i18n_errors_dicts_no_duplicate_keys_and_phrases_frozen():
    import re
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent.parent
    err_file = root / "frontend" / "js" / "i18n_errors.js"
    assert err_file.exists(), "frontend/js/i18n_errors.js must exist"
    src = err_file.read_text(encoding="utf-8")

    # Scan raw source keys inside zh-CN and en blocks to catch duplicate object keys
    zh_match = re.search(r"['\"]zh-CN['\"]\s*:\s*\{(.*?)\n\s*\},", src, re.DOTALL)
    en_match = re.search(r"\ben\s*:\s*\{(.*?)\n\s*\},", src, re.DOTALL)
    assert zh_match and en_match, "Both zh-CN and en dictionaries must exist in i18n_errors.js"

    key_re = re.compile(r"^\s*(?:['\"]([A-Z0-9_]+)['\"]|([A-Z0-9_]+))\s*:", re.MULTILINE)
    zh_keys = [a or b for a, b in key_re.findall(zh_match.group(1))]
    en_keys = [a or b for a, b in key_re.findall(en_match.group(1))]
    assert zh_keys, "zh-CN error dictionary must not be empty"
    assert len(zh_keys) == len(set(zh_keys)), f"Duplicate zh-CN error keys: {zh_keys}"
    assert len(en_keys) == len(set(en_keys)), f"Duplicate en error keys: {en_keys}"
    assert set(zh_keys) == set(en_keys), f"Key mismatch: zh-en={set(zh_keys) - set(en_keys)}, en-zh={set(en_keys) - set(zh_keys)}"

    # Ensure frontend/js/i18n_phrases.js is completely untouched/frozen
    diff_res = subprocess.run(
        ["git", "diff", "--name-only", "frontend/js/i18n_phrases.js"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert diff_res.stdout.strip() == "", "frontend/js/i18n_phrases.js must remain frozen/untouched"


def test_frontend_error_formatting_zh_and_en_with_params():
    import json

    out = _run_node_esm(
        """
        import { formatErrorCode, formatApiError } from './frontend/js/i18n_errors.js';
        import { setUiLang, formatApiError as i18nFormatApiError } from './frontend/js/i18n.js';

        const zh = formatErrorCode('ERR_OUT_OF_RANGE', { field: 'daily_minutes', min: 1, max: 720 }, 'zh-CN');
        const en = formatErrorCode('ERR_OUT_OF_RANGE', { field: 'daily_minutes', min: 1, max: 720 }, 'en');
        const fallback = formatApiError({ error_code: 'ERR_UNMIGRATED_XYZ', detail: 'Legacy error', params: { n: 3 } }, 'en');

        setUiLang('en');
        const viaI18nEn = i18nFormatApiError({ error_code: 'ERR_QUOTA_EXCEEDED', params: { used: 10, limit: 10 } });
        setUiLang('zh-CN');
        const viaI18nZh = i18nFormatApiError({ error_code: 'ERR_QUOTA_EXCEEDED', params: { used: 10, limit: 10 } });

        console.log(JSON.stringify({ zh, en, fallback, viaI18nEn, viaI18nZh }));
        """
    )
    data = json.loads(out)
    assert "daily_minutes" in data["zh"] and "1" in data["zh"] and "720" in data["zh"]
    assert "daily_minutes" in data["en"] and "1" in data["en"] and "720" in data["en"]
    assert data["zh"] != data["en"]
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in data["en"]), f"Unexpected CJK in en: {data['en']}"
    assert data["fallback"] == "Legacy error"
    assert "10" in data["viaI18nEn"] and not any("\u4e00" <= ch <= "\u9fff" for ch in data["viaI18nEn"])
    assert "10" in data["viaI18nZh"] and any("\u4e00" <= ch <= "\u9fff" for ch in data["viaI18nZh"])


def test_api_js_decodes_http_error_and_sse_notice_in_zh_and_en():
    import json

    out = _run_node_esm(
        """
        import { api } from './frontend/js/api.js';
        import { setUiLang } from './frontend/js/i18n.js';

        const makeJsonErrRes = (status, body) => ({
          ok: false,
          status,
          headers: new Map([['content-type', 'application/json']]),
          async json() { return body; },
          async text() { return JSON.stringify(body); },
        });

        const makeSseRes = (chunks) => {
          const enc = new TextEncoder();
          let i = 0;
          return {
            ok: true,
            status: 200,
            headers: new Map([['content-type', 'text/event-stream']]),
            body: {
              getReader() {
                return {
                  async read() {
                    if (i >= chunks.length) return { done: true, value: undefined };
                    return { done: false, value: enc.encode(chunks[i++]) };
                  }
                };
              }
            }
          };
        };

        const results = {};
        for (const lang of ['zh-CN', 'en']) {
          setUiLang(lang);
          globalThis.fetch = async () => makeJsonErrRes(422, {
            detail: 'ERR_OUT_OF_RANGE',
            error_code: 'ERR_OUT_OF_RANGE',
            params: { field: 'rollover_hour', min: 0, max: 12 },
          });
          try {
            await api.put('/api/system/preferences', {});
          } catch (err) {
            results['http_' + lang] = {
              message: err.message,
              status: err.status,
              errorCode: err.errorCode,
              params: err.params,
            };
          }

          const sseEvents = [];
          globalThis.fetch = async () => makeSseRes([
            'event: notice\\ndata: {"type":"notice","notice_code":"ERR_RATE_LIMITED","params":{"seconds":15}}\\n\\n',
            'event: error\\ndata: {"type":"error","error_code":"ERR_QUOTA_EXCEEDED","params":{"used":50,"limit":50}}\\n\\n',
          ]);
          await api.streamSSE('/api/chat/stream', {}, (kind, payload) => {
            sseEvents.push({ kind, message: payload.message, error_code: payload.error_code, notice_code: payload.notice_code });
          });
          results['sse_' + lang] = sseEvents;
        }
        console.log(JSON.stringify(results));
        """
    )
    res = json.loads(out)
    for lang in ("zh-CN", "en"):
        http_r = res[f"http_{lang}"]
        assert http_r["status"] == 422
        assert http_r["errorCode"] == "ERR_OUT_OF_RANGE"
        assert http_r["params"] == {"field": "rollover_hour", "min": 0, "max": 12}
        assert "rollover_hour" in http_r["message"] and "12" in http_r["message"]
        sse_r = res[f"sse_{lang}"]
        assert len(sse_r) == 2
        assert "15" in sse_r[0]["message"]
        assert "50" in sse_r[1]["message"]
        if lang == "en":
            assert not any("\u4e00" <= ch <= "\u9fff" for ch in http_r["message"])
            assert not any("\u4e00" <= ch <= "\u9fff" for ch in sse_r[0]["message"])
            assert not any("\u4e00" <= ch <= "\u9fff" for ch in sse_r[1]["message"])
        else:
            assert any("\u4e00" <= ch <= "\u9fff" for ch in http_r["message"])
            assert any("\u4e00" <= ch <= "\u9fff" for ch in sse_r[0]["message"])
            assert any("\u4e00" <= ch <= "\u9fff" for ch in sse_r[1]["message"])

