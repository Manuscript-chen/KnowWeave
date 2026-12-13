import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def kw_env(tmp_path, monkeypatch):
    """每个测试使用独立的数据目录与笔记库。"""
    monkeypatch.setenv("KW_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("KW_VAULT", str(tmp_path / "vault"))
    monkeypatch.setenv("KW_TESTING", "1")
    from app import db
    from app.providers import registry
    db.reset_connection()
    # 测试中禁用系统钥匙串，使用临时文件
    monkeypatch.setattr(registry, "set_api_key", _fake_set_key, raising=True)
    monkeypatch.setattr(registry, "get_api_key", _fake_get_key, raising=True)
    _KEYS.clear()
    registry.ensure_defaults()
    yield tmp_path
    db.reset_connection()


_KEYS: dict = {}


def _fake_set_key(model_id, key):
    if key:
        _KEYS[model_id] = key
    else:
        _KEYS.pop(model_id, None)
    return "memory"


def _fake_get_key(model_id):
    return _KEYS.get(model_id)


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c
