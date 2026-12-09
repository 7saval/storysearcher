"""벡터 검색 (Baseline): 질의 벡터와 코사인 거리가 가까운 작품 k개.

pgvector의 `<=>`는 코사인 "거리" = 1 − 코사인 유사도다. 0에 가까울수록 비슷하다.
content_embeddings.embedding은 차원 미지정 열이라 `embedding::vector(dim)`으로 형 변환해 비교한다.
이 형 변환 식이 모델별 부분 인덱스의 식과 같아야 인덱스가 쓰인다 (D-035, pgvector README FAQ).

두 가지 검색 (AI_SEARCH §2)
  - 시나리오 A 자연어 질의: 질의 글을 임베딩한 벡터로 검색 (API 1회)
  - 시나리오 B 작품 기반:   그 작품의 저장된 벡터로 검색, 자기 자신은 결과에서 뺀다 (API 없음)
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sqlalchemy import text

TYPES = ("movie", "series", "book")


@dataclass(frozen=True)
class Hit:
    rank: int
    content_id: int
    type: str
    title: str
    title_ko: str | None
    distance: float      # pgvector 코사인 거리
    chunk_index: int | None = None  # 조각 검색(D-049)에서 이 작품의 가장 가까운 조각 번호. 작품 벡터 검색은 None

    @property
    def similarity(self) -> float:
        return 1.0 - self.distance


def _vec_literal(vec: Sequence[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in vec) + "]"


def _dim(dim: int) -> int:
    if not isinstance(dim, int) or dim <= 0:  # SQL 문자열에 들어가므로 정수만 허용
        raise ValueError("dim은 양의 정수")
    return dim


def build_search_sql(query_vec: Sequence[float], model: str, dim: int, k: int = 10,
                     types: Sequence[str] | None = None, exclude_ids: Sequence[int] = ()) -> tuple[str, dict]:
    """search_by_vector가 실행하는 SQL과 매개변수. 인덱스 측정(bench-index)이 같은 SQL의 실행 계획을 보려고 쓴다."""
    if len(query_vec) != dim:
        raise ValueError(f"질의 벡터 차원 {len(query_vec)} ≠ {dim}")
    d = _dim(dim)
    where = ["ce.model = :model", "ce.target_kind = 'work'", "c.in_corpus"]
    params: dict = {"model": model, "q": _vec_literal(query_vec), "k": k}
    if types:
        bad = set(types) - set(TYPES)
        if bad:
            raise ValueError(f"알 수 없는 유형: {bad}")
        where.append("c.type = ANY(:types)")
        params["types"] = list(types)
    if exclude_ids:
        where.append("NOT (ce.content_id = ANY(:ex))")
        params["ex"] = list(exclude_ids)
    sql = f"""
        SELECT ce.content_id, c.type, c.title, c.title_ko,
               (ce.embedding::vector({d}) <=> CAST(:q AS vector({d}))) AS distance
        FROM content_embeddings ce JOIN contents c ON c.id = ce.content_id
        WHERE {' AND '.join(where)}
        ORDER BY ce.embedding::vector({d}) <=> CAST(:q AS vector({d})), ce.content_id
        LIMIT :k"""
    return sql, params


def search_by_vector(session, query_vec: Sequence[float], model: str, dim: int, k: int = 10,
                     types: Sequence[str] | None = None, exclude_ids: Sequence[int] = ()) -> list[Hit]:
    sql, params = build_search_sql(query_vec, model, dim, k, types, exclude_ids)
    rows = session.execute(text(sql), params).all()
    return [Hit(i + 1, r.content_id, r.type, r.title, r.title_ko, float(r.distance)) for i, r in enumerate(rows)]


def stored_vector(session, content_id: int, model: str) -> list[float] | None:
    row = session.execute(text("""SELECT embedding::text FROM content_embeddings
                                  WHERE content_id = :cid AND model = :model AND target_kind = 'work'
                                    AND chunk_index = 0"""), {"cid": content_id, "model": model}).scalar()
    return [float(x) for x in row.strip("[]").split(",")] if row else None


def search_by_work(session, content_id: int, model: str, dim: int, k: int = 10,
                   types: Sequence[str] | None = None) -> list[Hit]:
    """시나리오 B. 저장된 벡터를 질의로 쓰고 자기 자신은 뺀다."""
    vec = stored_vector(session, content_id, model)
    if vec is None:
        raise LookupError(f"작품 {content_id}의 {model} 임베딩이 없다 (embed 먼저)")
    return search_by_vector(session, vec, model, dim, k, types, exclude_ids=[content_id])


def search_by_text(session, query: str, embed_fn: Callable[[list[str]], list[list[float]]], model: str, dim: int,
                   k: int = 10, types: Sequence[str] | None = None) -> list[Hit]:
    """시나리오 A. 질의 글을 임베딩해 검색한다(API 1회)."""
    [vec] = embed_fn([query])
    return search_by_vector(session, vec, model, dim, k, types)


# ── chunking 실험 (D-049): 작품 점수 = 그 작품 조각 중 가장 가까운 조각의 거리 ──────────

def build_chunk_search_sql(query_vec: Sequence[float], model: str, dim: int, k: int = 10,
                           types: Sequence[str] | None = None, exclude_ids: Sequence[int] = ()) -> tuple[str, dict]:
    """조각 벡터 전체와 거리를 잰 뒤 작품별 최솟값(= 최고점)으로 묶어 가까운 작품 k개.

    인덱스 없이 전부 비교하는 정확 검색이다. 작품별로 묶어야 하므로 "가까운 조각 k개"만 뽑으면
    한 작품의 조각들이 자리를 차지해 작품이 k개보다 적게 나올 수 있다. 그래서 묶은 뒤 자른다.
    """
    if len(query_vec) != dim:
        raise ValueError(f"질의 벡터 차원 {len(query_vec)} ≠ {dim}")
    d = _dim(dim)
    where = ["ce.model = :model", "ce.target_kind = 'chunk'", "c.in_corpus"]
    params: dict = {"model": model, "q": _vec_literal(query_vec), "k": k}
    if types:
        bad = set(types) - set(TYPES)
        if bad:
            raise ValueError(f"알 수 없는 유형: {bad}")
        where.append("c.type = ANY(:types)")
        params["types"] = list(types)
    if exclude_ids:
        where.append("NOT (ce.content_id = ANY(:ex))")
        params["ex"] = list(exclude_ids)
    sql = f"""
        WITH d AS (
            SELECT ce.content_id, ce.chunk_index,
                   (ce.embedding::vector({d}) <=> CAST(:q AS vector({d}))) AS distance
            FROM content_embeddings ce JOIN contents c ON c.id = ce.content_id
            WHERE {' AND '.join(where)}
        )
        SELECT d.content_id, c.type, c.title, c.title_ko, min(d.distance) AS distance,
               (array_agg(d.chunk_index ORDER BY d.distance, d.chunk_index))[1] AS chunk_index
        FROM d JOIN contents c ON c.id = d.content_id
        GROUP BY d.content_id, c.type, c.title, c.title_ko
        ORDER BY min(d.distance), d.content_id
        LIMIT :k"""
    return sql, params


def search_chunks_by_vector(session, query_vec: Sequence[float], model: str, dim: int, k: int = 10,
                            types: Sequence[str] | None = None, exclude_ids: Sequence[int] = ()) -> list[Hit]:
    sql, params = build_chunk_search_sql(query_vec, model, dim, k, types, exclude_ids)
    rows = session.execute(text(sql), params).all()
    return [Hit(i + 1, r.content_id, r.type, r.title, r.title_ko, float(r.distance), int(r.chunk_index))
            for i, r in enumerate(rows)]


def search_chunks_by_work(session, content_id: int, model: str, dim: int, k: int = 10,
                          types: Sequence[str] | None = None) -> list[Hit]:
    """D-049 W 질의: 질의 작품의 작품 벡터(Baseline과 같은 것)로 조각을 검색하고, 자기 자신의 조각은 뺀다."""
    vec = stored_vector(session, content_id, model)
    if vec is None:
        raise LookupError(f"작품 {content_id}의 {model} 작품 벡터가 없다 (embed 먼저)")
    return search_chunks_by_vector(session, vec, model, dim, k, types, exclude_ids=[content_id])


def check_against_pgvector(session, query_vec: Sequence[float], hits: list[Hit], model: str,
                           cosine_fn: Callable[[Sequence[float], Sequence[float]], float]) -> float:
    """LEARNING_PLAN §1: 직접 구현한 코사인 유사도가 pgvector 결과와 같은지. 반환: 가장 큰 차이(0에 가까워야 함)."""
    worst = 0.0
    for h in hits:
        vec = stored_vector(session, h.content_id, model)
        worst = max(worst, abs(cosine_fn(query_vec, vec) - h.similarity))
    return worst
