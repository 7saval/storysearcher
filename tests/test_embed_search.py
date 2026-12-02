"""embed 파이프라인·벡터 검색 틀 테스트 (Claude 작성). 실행: uv run pytest tests/test_embed_search.py

실제 API 대신 가짜 임베딩 함수를 쓴다. 로컬 DB(docker)에 모델 이름 'test-fake-4'로 쓰고, 테스트 전후에 지운다.
DB에 접속할 수 없으면 건너뛴다.
"""
import math

import httpx
import pytest
from sqlalchemy import delete, select, text

from storysearcher.db import Content, ContentEmbedding, session_scope
from storysearcher.embedding.inputs import openai_tokenizer
from storysearcher.pipeline import embed as emb
from storysearcher.search import vector as vs

MODEL, DIM = "test-fake-4", 4


@pytest.fixture(scope="module")
def ids():
    try:
        with session_scope() as s:
            s.execute(text("SELECT 1"))
            rows = s.scalars(select(Content.id).where(Content.in_corpus).order_by(Content.id).limit(3)).all()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"DB 사용 불가: {type(e).__name__}")
    return list(rows)


@pytest.fixture(autouse=True)
def clean():
    def wipe():
        try:
            with session_scope() as s:
                s.execute(delete(ContentEmbedding).where(ContentEmbedding.model == MODEL))
        except Exception:  # noqa: BLE001
            pass
    wipe()
    yield
    wipe()


@pytest.fixture(scope="module")
def tok():
    return openai_tokenizer()


def make_embedder(vectors):
    """호출될 때마다 vectors에서 차례로 꺼내 주는 가짜 임베딩 함수."""
    state = {"i": 0, "calls": 0}

    def fn(texts):
        state["calls"] += 1
        out = vectors[state["i"]:state["i"] + len(texts)]
        state["i"] += len(texts)
        return out
    fn.state = state
    return fn


E1, E2, E3 = [1.0, 0, 0, 0], [0, 1.0, 0, 0], [1.0, 1.0, 0, 0]


def test_embed_saves_and_resumes(ids, tok):
    p = emb.plan(MODEL, tok, content_ids=ids)
    assert len(p.todo) == 3
    fn = make_embedder([E1, E2, E3])
    counts = emb.run(fn, MODEL, DIM, p.todo, batch_size=2, min_interval=0, sleep=lambda s: None, log=lambda m: None)
    assert counts["embedded"] == 3 and counts["batches"] == 2 and fn.state["calls"] == 2
    with session_scope() as s:
        rows = s.execute(select(ContentEmbedding.content_id, ContentEmbedding.dim, ContentEmbedding.input_hash)
                         .where(ContentEmbedding.model == MODEL)).all()
    assert {r.content_id for r in rows} == set(ids) and all(r.dim == DIM for r in rows)
    # 다시 계획하면 같은 입력이므로 할 일 0 (이어서 하기)
    assert emb.plan(MODEL, tok, content_ids=ids).todo == []


def test_invalid_output_is_not_saved(ids, tok):
    p = emb.plan(MODEL, tok, content_ids=ids[:2])
    with pytest.raises(ValueError):  # 차원이 틀린 벡터
        emb.run(make_embedder([[1.0, 0, 0], [0, 1.0, 0]]), MODEL, DIM, p.todo, min_interval=0,
                sleep=lambda s: None, log=lambda m: None)
    with pytest.raises(ValueError):  # NaN
        emb.run(make_embedder([[math.nan, 0, 0, 0], E2]), MODEL, DIM, p.todo, min_interval=0,
                sleep=lambda s: None, log=lambda m: None)
    with session_scope() as s:
        assert s.scalar(select(ContentEmbedding.id).where(ContentEmbedding.model == MODEL)) is None


def test_retry_transient_but_not_code_errors():
    calls = {"n": 0}

    def flaky(texts):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("일시 오류")
        return [E1 for _ in texts]
    waits = []
    assert emb.call_with_retry(flaky, ["a"], sleep=waits.append, log=lambda m: None) == [E1]
    assert waits == [2]

    def todo(texts):
        raise NotImplementedError
    with pytest.raises(NotImplementedError):  # 코드 문제는 재시도하지 않는다
        emb.call_with_retry(todo, ["a"], sleep=waits.append, log=lambda m: None)

    def always_down(texts):
        raise ConnectionError("down")
    with pytest.raises(emb.EmbedError):
        emb.call_with_retry(always_down, ["a"], attempts=3, sleep=lambda s: None, log=lambda m: None)


def _http_error(status, error=None):
    """httpx의 raise_for_status()가 올리는 것과 같은 예외를 네트워크 없이 만든다."""
    req = httpx.Request("POST", "https://api.openai.com/v1/embeddings")
    resp = httpx.Response(status, json={"error": error} if error else None, request=req)
    return httpx.HTTPStatusError(f"Client error '{status}'", request=req, response=resp)


def _raiser(errors):
    """errors를 차례로 올리고, 다 쓰면 정상 결과를 돌려주는 가짜 embed 함수."""
    seq = list(errors)

    def fn(texts):
        if seq:
            raise seq.pop(0)
        return [E1 for _ in texts]
    return fn


def test_retry_rules_for_http_errors():
    quiet = {"log": lambda m: None}
    # 잔액 부족 429(2026-12-02 실측 본문): 기다려도 안 풀리므로 바로 멈추고 원인을 보여 준다
    waits = []
    quota = _http_error(429, {"message": "You have no credits remaining.", "type": "insufficient_quota",
                              "code": "credit_balance_exhausted"})
    with pytest.raises(emb.EmbedError, match="잔액·한도 부족.*credit_balance_exhausted"):
        emb.call_with_retry(_raiser([quota]), ["a"], sleep=waits.append, **quiet)
    assert waits == []

    # 진짜 요청 과다 429와 5xx는 기다렸다 다시 시도한다
    waits = []
    rate = _http_error(429, {"message": "Rate limit reached", "type": "requests", "code": "rate_limit_exceeded"})
    assert emb.call_with_retry(_raiser([rate, _http_error(503)]), ["a"], sleep=waits.append, **quiet) == [E1]
    assert waits == [2, 4]

    # 401(키 오류)·400(형식 오류)은 다시 보내도 같으므로 바로 멈춘다
    for status in (400, 401):
        waits = []
        with pytest.raises(emb.EmbedError, match=f"재시도하지 않는다.*HTTP {status}"):
            emb.call_with_retry(_raiser([_http_error(status, {"message": "bad"})]), ["a"], sleep=waits.append, **quiet)
        assert waits == []


def test_search_order_distance_and_self_exclusion(ids, tok):
    p = emb.plan(MODEL, tok, content_ids=ids)
    emb.run(make_embedder([E1, E2, E3]), MODEL, DIM, p.todo, min_interval=0, sleep=lambda s: None, log=lambda m: None)
    a, b, c = ids  # 순서대로 E1, E2, E3 (plan은 content_id 순)
    with session_scope() as s:
        hits = vs.search_by_vector(s, E1, MODEL, DIM, k=3)
        assert [h.content_id for h in hits] == [a, c, b]
        assert hits[0].distance == pytest.approx(0.0, abs=1e-6)                 # 같은 방향
        assert hits[1].similarity == pytest.approx(1 / math.sqrt(2), abs=1e-6)  # 45도
        assert hits[2].similarity == pytest.approx(0.0, abs=1e-6)               # 직각
        # 작품 기반 검색은 자기 자신을 뺀다
        assert [h.content_id for h in vs.search_by_work(s, a, MODEL, DIM, k=3)] == [c, b]
        with pytest.raises(ValueError):
            vs.search_by_vector(s, [1.0, 0], MODEL, DIM)  # 차원 불일치


def test_check_against_pgvector_reports_difference(ids, tok):
    p = emb.plan(MODEL, tok, content_ids=ids)
    emb.run(make_embedder([E1, E2, E3]), MODEL, DIM, p.todo, min_interval=0, sleep=lambda s: None, log=lambda m: None)
    with session_scope() as s:
        hits = vs.search_by_vector(s, E1, MODEL, DIM, k=3)
        # 정답을 아는 벡터들이라 정답표로 비교한다 (코사인 공식 구현은 사용자 몫)
        known = {tuple(E1): 1.0, tuple(E3): 1 / math.sqrt(2), tuple(E2): 0.0}
        assert vs.check_against_pgvector(s, E1, hits, MODEL, lambda q, v: known[tuple(v)]) < 1e-6
        assert vs.check_against_pgvector(s, E1, hits, MODEL, lambda q, v: 0.5) > 0.4  # 틀린 구현은 큰 차이
