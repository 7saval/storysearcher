"""검색 기록 테이블(search_sessions, search_results) 제약 테스트 (API 2단계, D-023).

로컬 DB에 실제로 쓰지만 끝에 전부 롤백해 흔적을 남기지 않는다.
DB나 테이블(alembic upgrade head)이 없으면 건너뛴다.
"""
import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from storysearcher.db import Content, SearchResult, SearchSession, get_engine


@pytest.fixture
def db():
    try:
        s = sessionmaker(bind=get_engine())()
        s.execute(text("SELECT 1 FROM search_sessions LIMIT 1"))
    except Exception as e:  # DB 꺼짐, 테이블 없음 등
        pytest.skip(f"DB 또는 search_sessions 사용 불가: {type(e).__name__}")
    try:
        yield s
    finally:
        s.rollback()
        s.close()


@pytest.fixture
def content_id(db):
    cid = db.execute(select(Content.id).limit(1)).scalar()
    if cid is None:
        pytest.skip("contents가 비어 있음")
    return cid


def _session(**kw):
    base = dict(query="가족을 잃은 형사의 복수", mode="nl", strategy="baseline")
    return SearchSession(**{**base, **kw})


def test_defaults_are_filled_by_db(db):
    ss = _session()
    db.add(ss)
    db.flush()
    db.refresh(ss)
    assert isinstance(ss.id, uuid.UUID)               # DB가 UUID를 만든다
    assert ss.params == {} and ss.timings == {} and ss.model_versions == {}
    assert ss.tokens == 0 and ss.cost_usd == 0
    assert ss.created_at is not None
    assert ss.content_id is None and ss.translated_query is None and ss.git_commit is None


def test_ids_are_unique_uuids(db):
    a, b = _session(), _session()
    db.add_all([a, b])
    db.flush()
    assert a.id != b.id


def test_mode_must_be_nl_or_similar(db):
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(_session(mode="keyword"))
            db.flush()


def test_similar_session_keeps_base_content(db, content_id):
    ss = _session(mode="similar", content_id=content_id, query="Breaking Bad")
    db.add(ss)
    db.flush()
    assert ss.content_id == content_id


def test_results_rank_must_be_positive(db, content_id):
    ss = _session()
    ss.results.append(SearchResult(rank=0, content_id=content_id, score=0.9))
    db.add(ss)
    with pytest.raises(IntegrityError):
        db.flush()


def test_results_rank_unique_per_session(db, content_id):
    ss = _session()
    ss.results += [SearchResult(rank=1, content_id=content_id, score=0.9),
                   SearchResult(rank=1, content_id=content_id, score=0.8)]
    db.add(ss)
    with pytest.raises(IntegrityError):
        db.flush()


def test_same_rank_allowed_in_different_sessions(db, content_id):
    a, b = _session(), _session()
    a.results.append(SearchResult(rank=1, content_id=content_id, score=0.9))
    b.results.append(SearchResult(rank=1, content_id=content_id, score=0.7))
    db.add_all([a, b])
    db.flush()  # 오류 없이 통과


def test_deleting_session_deletes_its_results(db, content_id):
    ss = _session()
    ss.results += [SearchResult(rank=r, content_id=content_id, score=1 - r / 10) for r in (1, 2, 3)]
    db.add(ss)
    db.flush()
    sid = ss.id
    assert db.execute(select(SearchResult).where(SearchResult.session_id == sid)).scalars().all().__len__() == 3
    db.execute(text("DELETE FROM search_sessions WHERE id = :i"), {"i": sid})  # DB의 ON DELETE CASCADE를 확인
    assert db.execute(text("SELECT count(*) FROM search_results WHERE session_id = :i"), {"i": sid}).scalar() == 0


def test_stage_scores_default_empty_and_accepts_json(db, content_id):
    ss = _session()
    ss.results += [SearchResult(rank=1, content_id=content_id, score=0.9),
                   SearchResult(rank=2, content_id=content_id, score=0.8, stage_scores={"vector": 0.8, "rrf": 0.03})]
    db.add(ss)
    db.flush()
    db.refresh(ss)
    by_rank = {r.rank: r for r in ss.results}
    assert by_rank[1].stage_scores == {}
    assert by_rank[2].stage_scores == {"vector": 0.8, "rrf": 0.03}
