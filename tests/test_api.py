"""API 1단계: 스키마 검증과 /health. DB 없이 돌도록 session_scope를 가짜로 바꾼다."""
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from storysearcher.api import app as app_module
from storysearcher.api.schemas import SearchRequest

client = TestClient(app_module.app)


# ── 스키마 ──────────────────────────────────────────────────────────

def test_search_request_defaults():
    r = SearchRequest(query="가족을 잃은 형사가 복수하는 이야기")
    assert r.k == 10 and r.types is None
    assert r.strategy == "baseline" and r.index == "exact"   # 서비스 기본값은 정확 검색 (D-051)


@pytest.mark.parametrize("bad", [
    {"query": ""},                              # 빈 질의
    {"query": "x" * 501},                       # 너무 긴 질의
    {"query": "a", "k": 0},
    {"query": "a", "k": 51},
    {"query": "a", "types": ["music"]},         # 허용하지 않는 유형
    {"query": "a", "strategy": "hybrid"},       # 아직 없는 전략
    {"query": "a", "index": "ivfflat"},
])
def test_search_request_rejects_bad_input(bad):
    with pytest.raises(ValidationError):
        SearchRequest(**bad)


def test_search_request_accepts_all_types():
    r = SearchRequest(query="a", types=["movie", "series", "book"], k=50)
    assert r.types == ["movie", "series", "book"] and r.k == 50


# ── /health ─────────────────────────────────────────────────────────

class _FakeSession:
    def __init__(self, fail=False):
        self.fail, self.sql = fail, []

    def execute(self, stmt):
        if self.fail:
            raise RuntimeError("password=secret host=10.0.0.1")   # 접속 정보가 섞인 오류라고 가정
        self.sql.append(str(stmt))


def _patch_db(monkeypatch, fail=False):
    sess = _FakeSession(fail)

    @contextmanager
    def fake_scope():
        yield sess

    monkeypatch.setattr(app_module, "session_scope", fake_scope)
    return sess


def test_health_ok(monkeypatch):
    sess = _patch_db(monkeypatch)
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "db": "ok"}
    assert sess.sql == ["SELECT 1"]


def test_health_db_down_returns_503_without_leaking_details(monkeypatch):
    _patch_db(monkeypatch, fail=True)
    res = client.get("/health")
    assert res.status_code == 503
    assert "secret" not in res.text and "10.0.0.1" not in res.text


def test_openapi_lists_health():
    assert "/health" in client.get("/openapi.json").json()["paths"]
