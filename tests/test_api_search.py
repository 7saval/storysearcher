"""API 3단계: 인증, /search, /contents/{id}/similar, /contents/{id}, 기록 저장.

외부 호출 없음: 질의 임베딩은 가짜 함수(DB에 저장된 작품 벡터를 돌려준다)로 바꾼다.
DB 테스트는 로컬 DB를 읽고, 테스트가 만든 검색 기록은 끝에 삭제한다. DB가 없으면 건너뛴다.
"""
import types
import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text

from storysearcher.api import deps
from storysearcher.api.app import app
from storysearcher.db import session_scope
from storysearcher.search import service
from storysearcher.search import vector as vs

KEY = "test-key-for-pytest"
HEADERS = {"X-API-Key": KEY}


# ── 단위 테스트 (DB 없음) ──────────────────────────────────────────

@pytest.mark.parametrize("q,expected", [("a story about a detective", False), ("형사 이야기", True),
                                        ("ㅋㅋ", True), ("café déjà vu", False), ("mix 한글 mix", True)])
def test_contains_hangul(q, expected):
    assert service.contains_hangul(q) is expected


def test_index_mode_defaults_and_hnsw_uses_relaxed_order():
    assert service.index_mode_for("exact") is vs.EXACT                  # 서비스 기본값은 정확 검색(D-051)
    m = service.index_mode_for("hnsw")
    assert (m.kind, m.ef_search, m.iterative_scan) == ("hnsw", 40, "relaxed_order")   # D-052
    with pytest.raises(ValueError):
        service.index_mode_for("ivfflat")


def _with_key(monkeypatch, key):
    monkeypatch.setattr(deps, "get_settings", lambda: types.SimpleNamespace(search_api_key=key))


def test_auth_rejects_missing_and_wrong_key(monkeypatch):
    _with_key(monkeypatch, KEY)
    for given in (None, "", "wrong"):
        with pytest.raises(HTTPException) as e:
            deps.require_api_key(given)
        assert e.value.status_code == 401
    assert deps.require_api_key(KEY) is None


def test_auth_non_ascii_key_does_not_crash(monkeypatch):
    _with_key(monkeypatch, KEY)
    with pytest.raises(HTTPException) as e:
        deps.require_api_key("한글키")      # compare_digest가 str로 비교하면 TypeError가 나는 경우
    assert e.value.status_code == 401


def test_auth_fails_closed_when_server_key_is_empty(monkeypatch):
    _with_key(monkeypatch, "")
    for given in (None, "", "anything"):
        with pytest.raises(HTTPException) as e:
            deps.require_api_key(given)
        assert e.value.status_code == 503


def test_protected_routes_reject_without_key_but_health_is_open(monkeypatch):
    _with_key(monkeypatch, KEY)
    c = TestClient(app)
    assert c.post("/search", json={"query": "a detective"}).status_code == 401
    assert c.get("/contents/1").status_code == 401
    assert c.get("/contents/1/similar").status_code == 401
    assert "/health" in c.get("/openapi.json").json()["paths"]          # /health는 인증 대상이 아니다


# ── DB를 읽는 테스트 ───────────────────────────────────────────────

@pytest.fixture
def work():
    """저장된 작품 벡터가 있는 코퍼스 작품 1편: (content_id, vector)."""
    try:
        with session_scope() as s:
            s.execute(text("SELECT 1 FROM search_sessions LIMIT 1"))
            cid = s.execute(text("""SELECT c.id FROM contents c JOIN content_embeddings ce ON ce.content_id = c.id
                                    WHERE c.in_corpus AND ce.model = :m AND ce.target_kind = 'work' AND ce.chunk_index = 0
                                    ORDER BY c.id LIMIT 1"""), {"m": service.SERVICE_MODEL}).scalar()
            vec = vs.stored_vector(s, cid, service.SERVICE_MODEL) if cid else None
    except Exception as e:
        pytest.skip(f"DB 사용 불가: {type(e).__name__}")
    if not vec:
        pytest.skip("저장된 벡터 없음")
    return cid, vec


@pytest.fixture
def api(monkeypatch, work):
    """인증 키, 임베딩, 토큰 수를 가짜로 바꾼 클라이언트. 만든 검색 기록은 끝에 지운다."""
    _with_key(monkeypatch, KEY)
    _, vec = work
    app.dependency_overrides[deps.get_embed_fn] = lambda: (lambda texts: [vec for _ in texts])
    app.dependency_overrides[deps.get_count_tokens] = lambda: (lambda t: 3)

    def must_not_translate(text):
        raise AssertionError(f"영어 질의에서 번역기를 불렀다: {text!r}")
    app.dependency_overrides[deps.get_translate_fn] = lambda: must_not_translate
    created: list[str] = []
    client = TestClient(app, headers=HEADERS)

    def track(res):
        sid = res.json().get("session_id") if res.status_code == 200 else None
        if sid:
            created.append(sid)
        return res

    client.track = track
    yield client
    app.dependency_overrides.clear()
    if created:
        with session_scope() as s:   # search_results는 ON DELETE CASCADE로 함께 지워진다
            s.execute(text("DELETE FROM search_sessions WHERE id = ANY(:ids)"), {"ids": [uuid.UUID(i) for i in created]})


def _session_row(sid):
    with session_scope() as s:
        row = s.execute(text("""SELECT mode, content_id, query, translated_query, tokens, cost_usd, timings, params, model_versions, git_commit,
                                       (SELECT count(*) FROM search_results r WHERE r.session_id = ss.id) AS n
                                FROM search_sessions ss WHERE id = :i"""), {"i": uuid.UUID(sid)}).one_or_none()
    return row


def test_search_returns_ranked_results_and_logs_the_request(api, work):
    cid, _ = work
    res = api.track(api.post("/search", json={"query": "pytest-api a quiet story", "k": 5}))
    assert res.status_code == 200
    body = res.json()
    r = body["results"]
    assert len(r) == 5 and body["index"] == "exact"
    assert r[0]["content_id"] == cid and r[0]["score"] > 0.999            # 질의 벡터 = 그 작품 벡터이므로 1위는 자기 자신
    assert [x["score"] for x in r] == sorted((x["score"] for x in r), reverse=True)
    assert all(x["type"] in ("movie", "series", "book") and "sources" in x for x in r)
    t = body["timings"]
    assert t["embed_ms"] is not None and t["translate_ms"] is None
    assert t["total_ms"] >= t["embed_ms"] + t["search_ms"] - 0.1        # 응답에도 전체 시간이 나간다(반올림 오차만 허용)
    row = _session_row(body["session_id"])
    assert row.mode == "nl" and row.content_id is None and row.n == 5
    assert row.tokens == 3 and row.cost_usd == pytest.approx(3 / 1e6 * service.PRICE_PER_M)
    assert row.params["index"] == {"kind": "exact"} and row.params["k"] == 5
    assert row.model_versions["embedding"] == service.SERVICE_MODEL and "git_dirty" in row.model_versions
    assert set(row.timings) == {"translate_ms", "embed_ms", "search_ms", "total_ms"}


def test_search_type_filter(api):
    res = api.track(api.post("/search", json={"query": "pytest-api a quiet story", "types": ["book"], "k": 5}))
    assert res.status_code == 200
    assert res.json()["results"] and all(x["type"] == "book" for x in res.json()["results"])


def test_korean_query_is_translated_then_embedded_and_logged(api, work):
    cid, vec = work
    embedded, asked = [], []

    def fake_embed(texts):
        embedded.extend(texts)
        return [vec for _ in texts]

    def fake_translate(t):
        asked.append(t)
        return "A detective loses his family and hunts the criminals"
    app.dependency_overrides[deps.get_embed_fn] = lambda: fake_embed
    app.dependency_overrides[deps.get_translate_fn] = lambda: fake_translate
    app.dependency_overrides[deps.get_count_tokens] = lambda: len     # 토큰 수 = 글자 수로 가짜. 어떤 글을 셌는지 구분하려는 것
    res = api.track(api.post("/search", json={"query": "가족을 잃은 형사의 복수", "k": 3}))
    assert res.status_code == 200
    body = res.json()
    en = "A detective loses his family and hunts the criminals"
    assert asked == ["가족을 잃은 형사의 복수"]
    assert embedded == [en]                                           # 임베딩에는 번역문이 들어간다
    assert body["translated_query"] == en and body["results"][0]["content_id"] == cid
    assert body["timings"]["translate_ms"] is not None and body["timings"]["embed_ms"] is not None
    row = _session_row(body["session_id"])
    assert row.query == "가족을 잃은 형사의 복수" and row.translated_query == en   # 원문과 번역문 둘 다 남는다
    assert row.tokens == len(en)                                      # 비용·토큰은 실제 임베딩한 번역문 기준
    assert row.model_versions["translation"]["prompt_version"] == "ko-en-v1"
    assert row.model_versions["translation"]["model"] and row.model_versions["translation"]["prompt_sha256"]
    assert row.timings["translate_ms"] is not None


def test_english_query_never_calls_the_translator(api):
    # api fixture의 기본 번역기는 불리면 AssertionError를 낸다 → 200이면 불리지 않은 것
    res = api.track(api.post("/search", json={"query": "pytest-api a quiet story", "k": 3}))
    assert res.status_code == 200 and res.json()["translated_query"] is None


@pytest.mark.parametrize("q", ["ㅋㅋ", "Parasite 기생충 같은 영화", "형사"])
def test_any_hangul_triggers_translation(api, q):
    app.dependency_overrides[deps.get_translate_fn] = lambda: (lambda t: "english query")
    res = api.track(api.post("/search", json={"query": q, "k": 3}))
    assert res.status_code == 200 and res.json()["translated_query"] == "english query"


def test_translation_failure_is_502_without_leaking_details_and_logs_nothing(api):
    def boom(t):
        raise RuntimeError("x-api-key: sk-ant-secret-999")
    app.dependency_overrides[deps.get_translate_fn] = lambda: boom
    with session_scope() as s:
        before = s.execute(text("SELECT count(*) FROM search_sessions")).scalar()
    res = api.post("/search", json={"query": "가족을 잃은 형사의 복수"})
    assert res.status_code == 502 and "번역" in res.json()["detail"]
    assert "secret" not in res.text and "sk-ant" not in res.text
    with session_scope() as s:
        assert s.execute(text("SELECT count(*) FROM search_sessions")).scalar() == before


def test_translation_cache_calls_translator_once_per_text(monkeypatch):
    calls = []
    monkeypatch.setattr(deps, "_translator", lambda: (lambda t: calls.append(t) or "english"))
    deps._translate_cached.cache_clear()
    try:
        fn = deps.get_translate_fn()
        assert [fn("형사"), fn("형사"), fn("복수")] == ["english"] * 3
        assert calls == ["형사", "복수"]                               # 같은 질의는 한 번만 번역한다
    finally:
        deps._translate_cached.cache_clear()


def test_translation_failure_is_not_cached(monkeypatch):
    state = {"n": 0}

    def flaky(t):
        state["n"] += 1
        if state["n"] == 1:
            raise RuntimeError("temporary")
        return "english"
    monkeypatch.setattr(deps, "_translator", lambda: flaky)
    deps._translate_cached.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            deps._translate_cached("형사")
        assert deps._translate_cached("형사") == "english"            # 실패는 캐시되지 않아 다시 시도된다
    finally:
        deps._translate_cached.cache_clear()


@pytest.mark.parametrize("body", [{"query": ""}, {"query": "a", "k": 0}, {"query": "a", "k": 51},
                                  {"query": "a", "types": ["music"]}, {"query": "a", "strategy": "hybrid"}])
def test_search_input_validation(api, body):
    assert api.post("/search", json=body).status_code == 422


def test_search_embedding_failure_is_502_without_leaking_details(api):
    def boom(texts):
        raise RuntimeError("Authorization: Bearer sk-secret-123")
    app.dependency_overrides[deps.get_embed_fn] = lambda: boom
    res = api.post("/search", json={"query": "a quiet story"})
    assert res.status_code == 502
    assert "secret" not in res.text and "Bearer" not in res.text


def test_search_still_answers_when_logging_fails(api, monkeypatch):
    def broken_scope():
        raise RuntimeError("db write failed password=secret")
    monkeypatch.setattr(service, "session_scope", broken_scope)   # 기록 저장만 망가뜨린다(검색 세션은 deps의 것)
    res = api.post("/search", json={"query": "pytest-api a quiet story", "k": 3})
    assert res.status_code == 200
    assert res.json()["session_id"] is None and len(res.json()["results"]) == 3


@pytest.mark.parametrize("git", [("a" * 40, True), ("b" * 40, False), (None, None)])
def test_log_records_git_commit_and_dirty_flag(api, monkeypatch, git):
    monkeypatch.setattr(service, "_git", lambda: git)    # 서버 시작 시점의 git 상태를 가짜로 바꾼다
    res = api.track(api.post("/search", json={"query": "pytest-api a quiet story", "k": 3}))
    row = _session_row(res.json()["session_id"])
    assert row.git_commit == git[0]
    assert row.model_versions["git_dirty"] is git[1]     # 못 구한 경우는 null로 남긴다(칸 자체는 항상 있다)


def test_search_hnsw_option(api):
    with session_scope() as s:
        if not vs.hnsw_index_exists(s):
            pytest.skip("HNSW 인덱스 없음")
    res = api.track(api.post("/search", json={"query": "pytest-api a quiet story", "index": "hnsw", "k": 5}))
    assert res.status_code == 200 and res.json()["index"] == "hnsw"
    assert _session_row(res.json()["session_id"]).params["index"] == {
        "kind": "hnsw", "ef_search": 40, "iterative_scan": "relaxed_order"}


def test_similar_excludes_base_work_and_logs_it(api, work):
    cid, _ = work
    res = api.track(api.get(f"/contents/{cid}/similar", params={"k": 5}))
    assert res.status_code == 200
    body = res.json()
    assert len(body["results"]) == 5 and cid not in [x["content_id"] for x in body["results"]]
    assert body["timings"]["embed_ms"] is None                        # 저장된 벡터를 쓰므로 임베딩 없음
    assert body["timings"]["total_ms"] >= body["timings"]["search_ms"]
    row = _session_row(body["session_id"])
    assert row.mode == "similar" and row.content_id == cid and row.tokens == 0 and row.n == 5


def test_similar_type_filter_and_unknown_work(api, work):
    cid, _ = work
    res = api.track(api.get(f"/contents/{cid}/similar", params=[("types", "movie"), ("types", "series"), ("k", 5)]))
    assert res.status_code == 200 and all(x["type"] in ("movie", "series") for x in res.json()["results"])
    assert api.get("/contents/999999999999/similar").status_code == 404
    assert api.get(f"/contents/{cid}/similar", params={"k": 0}).status_code == 422


def test_content_detail(api, work):
    cid, _ = work
    res = api.get(f"/contents/{cid}")
    assert res.status_code == 200
    d = res.json()
    assert d["content_id"] == cid and d["type"] in ("movie", "series", "book") and d["title"]
    assert d["sources"] and all(s["license"] and s["name"] for s in d["sources"])
    assert "text" not in d                                              # 줄거리 원문은 응답에 넣지 않는다
    assert api.get("/contents/999999999999").status_code == 404


def test_content_detail_hides_works_outside_corpus(api):
    with session_scope() as s:
        out = s.execute(text("SELECT id FROM contents WHERE NOT in_corpus LIMIT 1")).scalar()
    if out is None:
        pytest.skip("코퍼스 밖 작품 없음")
    assert api.get(f"/contents/{out}").status_code == 404
    assert api.get(f"/contents/{out}/similar").status_code == 404
