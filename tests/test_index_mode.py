"""인덱스 모드 배관 테스트 (Claude 작성, D-051). 실행: uv run pytest tests/test_index_mode.py

핵심: HNSW 인덱스가 상시로 있어도 exact 모드는 인덱스를 쓰지 않아야 한다(평가 점수와 서비스 결과 일치).
DB 테스트는 로컬 DB의 실제 벡터를 읽기만 한다. DB나 인덱스(alembic upgrade head)가 없으면 건너뛴다.
"""
import json

import pytest
from sqlalchemy import text

from storysearcher.evaluation import runner
from storysearcher.search import index_check as IC
from storysearcher.search import vector as vs

MODEL, DIM = vs.HNSW_MODEL, 1536


# ── 단위 테스트 (DB 없음) ──────────────────────────────────────────

def test_default_mode_is_exact():
    assert vs.EXACT.kind == "exact"
    assert vs.EXACT.settings() == {"enable_indexscan": "off"}


def test_hnsw_settings():
    m = vs.IndexMode("hnsw", 100, "relaxed_order")
    assert m.settings() == {"enable_indexscan": "on", "hnsw.ef_search": "100", "hnsw.iterative_scan": "relaxed_order"}
    assert m.label() == "hnsw(ef=100, iter=relaxed_order)"


@pytest.mark.parametrize("args", [("ivfflat",), ("hnsw", 0), ("hnsw", 40, "loose")])
def test_invalid_mode(args):
    with pytest.raises(ValueError):
        vs.IndexMode(*args)


def test_hnsw_refuses_other_models():
    with pytest.raises(ValueError):
        vs.search_by_vector(None, [0.0] * 1024, "BAAI/bge-m3", 1024, mode=vs.IndexMode("hnsw"))


def test_chunk_search_has_no_index():
    with pytest.raises(ValueError):
        runner.run_baseline(None, [], None, MODEL, DIM, target="chunk", mode=vs.IndexMode("hnsw"))


def test_compare_lists_requires_same_queries():
    with pytest.raises(ValueError):
        IC.compare_lists({"N01": [1]}, {"N02": [1]})


# ── DB 테스트 ───────────────────────────────────────────────────

@pytest.fixture
def db():
    from storysearcher.db import session_scope
    try:
        with session_scope() as s:
            s.execute(text("SELECT 1"))
            if not vs.hnsw_index_exists(s):
                pytest.skip("HNSW 인덱스 없음 (alembic upgrade head)")
            cid = s.execute(text("""SELECT ce.content_id FROM content_embeddings ce JOIN contents c ON c.id = ce.content_id
                                    WHERE ce.model = :m AND ce.target_kind = 'work' AND c.in_corpus
                                    ORDER BY ce.content_id LIMIT 1"""), {"m": MODEL}).scalar()
            if cid is None:
                pytest.skip("저장된 벡터 없음")
            yield s, cid
            s.rollback()  # 읽기만 했지만 설정 변경도 남기지 않는다
    except pytest.skip.Exception:
        raise
    except Exception as e:
        pytest.skip(f"DB 사용 불가: {type(e).__name__}")


def _plan_text(s, cid, mode):
    vec = vs.stored_vector(s, cid, MODEL)
    sql, params = vs.build_search_sql(vec, MODEL, DIM, 10, exclude_ids=[cid])
    with vs.index_mode(s, mode):
        plan = s.execute(text("EXPLAIN (FORMAT JSON) " + sql), params).scalar()
    return json.dumps(plan)


def test_exact_mode_does_not_use_hnsw(db):
    s, cid = db
    assert vs.HNSW_INDEX not in _plan_text(s, cid, vs.EXACT)


def test_hnsw_mode_uses_hnsw(db):
    s, cid = db
    assert vs.HNSW_INDEX in _plan_text(s, cid, vs.IndexMode("hnsw"))


def test_settings_restored_after_block(db):
    s, cid = db
    before = s.execute(text("SELECT current_setting('enable_indexscan')")).scalar()
    with vs.index_mode(s, vs.EXACT):
        assert s.execute(text("SELECT current_setting('enable_indexscan')")).scalar() == "off"
    assert s.execute(text("SELECT current_setting('enable_indexscan')")).scalar() == before


def test_default_search_is_exact_even_with_index(db):
    """기본값 검색 = exact 모드 결과. 인덱스가 생겨도 기존 호출부의 결과가 바뀌지 않는다."""
    s, cid = db
    default = vs.search_by_work(s, cid, MODEL, DIM, 10)
    exact = vs.search_by_work(s, cid, MODEL, DIM, 10, mode=vs.EXACT)
    assert [h.content_id for h in default] == [h.content_id for h in exact]
    assert len(default) == 10
