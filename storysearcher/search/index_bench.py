"""pgvector 인덱스 on/off 측정 (LEARNING_PLAN §2 Phase 2 산출물, D-035).

Claude 작성 부분(AI 보조). 같은 질의로 세 가지를 비교한다.
  - 인덱스 없음: 모든 작품과 거리를 계산한다(정확한 검색). 이 결과를 정답으로 쓴다.
  - HNSW 인덱스: "가까운 이웃끼리 연결한 지도"를 따라가며 찾는다(근사 검색).
    탐색 폭 hnsw.ef_search를 바꿔 가며 속도와 재현율(정답 10편 중 찾은 비율)을 잰다.
  - SQL 두 가지: 지금 검색 SQL(거리 + 작품 id로 정렬)과 거리로만 정렬한 SQL.
    정렬 기준이 인덱스가 아는 것(거리)과 다르면 인덱스를 못 쓸 수 있어서 함께 본다.

질의는 저장된 작품 벡터를 쓴다(작품 기반 검색, 자기 자신은 제외). 외부 API를 부르지 않는다.
측정용 인덱스는 끝나면 지운다(평가 실행은 정확한 검색으로 유지, 12-07 결정).
"""
from __future__ import annotations

import json
import random
import statistics as st
import time
from dataclasses import dataclass, field

from sqlalchemy import text

from storysearcher.search.vector import build_search_sql, search_by_vector, stored_vector

INDEX_NAME = "bench_hnsw_cosine"
TIE_BREAK = ", ce.content_id\n        LIMIT"   # build_search_sql의 ORDER BY 끝부분


@dataclass
class Condition:
    label: str
    sql_variant: str                 # current / distance_only
    ef_search: int | None            # None = 인덱스 없음
    wall_ms: list[float] = field(default_factory=list)     # 파이썬에서 잰 질의당 시간(왕복 포함)
    server_ms: list[float] = field(default_factory=list)   # EXPLAIN ANALYZE의 Execution Time
    recall: list[float] = field(default_factory=list)      # 정답 대비 재현율@k
    returned: list[int] = field(default_factory=list)      # 돌려준 결과 수(k보다 적을 수 있음)
    plan_nodes: list[str] = field(default_factory=list)    # 첫 질의의 실행 계획 노드

    def summary(self) -> dict:
        def p95(xs):
            return sorted(xs)[max(0, int(round(0.95 * len(xs))) - 1)]
        return {
            "조건": self.label,
            "SQL": self.sql_variant,
            "ef_search": self.ef_search,
            "시간 중앙값 ms": round(st.median(self.wall_ms), 2),
            "시간 p95 ms": round(p95(self.wall_ms), 2),
            "DB 실행 중앙값 ms": round(st.median(self.server_ms), 2),
            "재현율@k 평균": round(st.mean(self.recall), 4),
            "재현율 1 미만 질의": sum(r < 1 for r in self.recall),
            "결과 수 평균": round(st.mean(self.returned), 2),
            "인덱스 사용": any(INDEX_NAME in n for n in self.plan_nodes),
            "계획": " > ".join(self.plan_nodes),
        }


def _variant_sql(sql: str, variant: str) -> str:
    if variant == "current":
        return sql
    assert TIE_BREAK in sql, "build_search_sql의 ORDER BY 형태가 바뀌었다"
    return sql.replace(TIE_BREAK, "\n        LIMIT")


def _plan_nodes(plan: dict) -> list[str]:
    name = plan["Node Type"] + (f"({plan['Index Name']})" if "Index Name" in plan else "")
    out = [name]
    for child in plan.get("Plans", []):
        out += _plan_nodes(child)
    return out


def sample_queries(session, model: str, n: int, seed: int) -> list[int]:
    ids = session.execute(text("""SELECT ce.content_id FROM content_embeddings ce JOIN contents c ON c.id = ce.content_id
                                  WHERE ce.model = :m AND ce.target_kind = 'work' AND c.in_corpus
                                  ORDER BY ce.content_id"""), {"m": model}).scalars().all()
    return sorted(random.Random(seed).sample(list(ids), n))


def _run(session, cond: Condition, queries: dict[int, list[float]], model: str, dim: int, k: int,
         truth: dict[int, list[int]] | None, warmup: int = 10) -> dict[int, list[int]]:
    if cond.ef_search is not None:
        session.execute(text(f"SET hnsw.ef_search = {int(cond.ef_search)}"))
    got: dict[int, list[int]] = {}
    qids = list(queries)
    for qid in qids[:warmup]:  # 캐시를 데워 첫 질의만 느린 효과를 뺀다
        sql, params = build_search_sql(queries[qid], model, dim, k, exclude_ids=[qid])
        session.execute(text(_variant_sql(sql, cond.sql_variant)), params).all()
    for i, qid in enumerate(qids):
        sql, params = build_search_sql(queries[qid], model, dim, k, exclude_ids=[qid])
        sql = _variant_sql(sql, cond.sql_variant)
        t0 = time.perf_counter()
        rows = session.execute(text(sql), params).all()
        cond.wall_ms.append((time.perf_counter() - t0) * 1000)
        got[qid] = [r.content_id for r in rows]
        cond.returned.append(len(rows))
        ex = session.execute(text("EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + sql), params).scalar()
        ex = ex if isinstance(ex, list) else json.loads(ex)
        cond.server_ms.append(float(ex[0]["Execution Time"]))
        if i == 0:
            cond.plan_nodes = _plan_nodes(ex[0]["Plan"])
        if truth is not None:
            cond.recall.append(len(set(got[qid]) & set(truth[qid])) / len(truth[qid]))
        else:
            cond.recall.append(1.0)
    if cond.ef_search is not None:
        session.execute(text("RESET hnsw.ef_search"))
    return got


def run_benchmark(session, model: str, dim: int, k: int = 10, n_queries: int = 200, seed: int = 42,
                  ef_values: tuple[int, ...] = (10, 20, 40, 100), m: int = 16, ef_construction: int = 64) -> dict:
    if not model.replace("-", "").replace(".", "").isalnum():  # 인덱스 DDL에 문자열로 들어간다
        raise ValueError(f"모델 이름 형식이 이상하다: {model}")
    session.execute(text(f"DROP INDEX IF EXISTS {INDEX_NAME}"))
    session.commit()
    existing = session.execute(text("""SELECT indexname FROM pg_indexes WHERE tablename = 'content_embeddings'
                                       AND (indexdef ILIKE '%hnsw%' OR indexdef ILIKE '%ivfflat%')""")).scalars().all()
    if existing:
        raise RuntimeError(f"이미 벡터 인덱스가 있다 {existing}. '인덱스 없음' 조건을 잴 수 없다. "
                           "D-051 상시 인덱스라면 측정 전에 alembic downgrade 588af5267086, 측정 후 upgrade head")

    ids = sample_queries(session, model, n_queries, seed)
    queries = {qid: stored_vector(session, qid, model) for qid in ids}
    total = session.execute(text("SELECT count(*) FROM content_embeddings WHERE model = :m AND target_kind = 'work'"),
                            {"m": model}).scalar()

    conds: list[Condition] = []
    exact = Condition("인덱스 없음", "current", None)
    truth = _run(session, exact, queries, model, dim, k, truth=None)
    conds.append(exact)
    exact2 = Condition("인덱스 없음", "distance_only", None)
    _run(session, exact2, queries, model, dim, k, truth=truth)
    conds.append(exact2)

    build: dict = {}
    try:
        t0 = time.perf_counter()
        session.execute(text(f"""CREATE INDEX {INDEX_NAME} ON content_embeddings
            USING hnsw ((embedding::vector({int(dim)})) vector_cosine_ops) WITH (m = {int(m)}, ef_construction = {int(ef_construction)})
            WHERE model = '{model}'"""))
        session.commit()
        build["만드는 시간 s"] = round(time.perf_counter() - t0, 2)
        build["크기"] = session.execute(text(f"SELECT pg_size_pretty(pg_relation_size('{INDEX_NAME}'))")).scalar()
        build["표 크기(참고)"] = session.execute(
            text("SELECT pg_size_pretty(pg_total_relation_size('content_embeddings'))")).scalar()
        session.execute(text(f"ANALYZE content_embeddings"))
        for ef in ef_values:
            for variant in ("current", "distance_only"):
                c = Condition("HNSW", variant, ef)
                _run(session, c, queries, model, dim, k, truth=truth)
                conds.append(c)
    finally:
        session.rollback()
        session.execute(text(f"DROP INDEX IF EXISTS {INDEX_NAME}"))
        session.commit()
    dropped = not session.execute(text("SELECT 1 FROM pg_indexes WHERE indexname = :n"), {"n": INDEX_NAME}).first()
    version = session.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")).scalar()
    return {
        "model": model, "dim": dim, "k": k, "n_queries": n_queries, "seed": seed, "corpus_vectors": total,
        "hnsw": {"m": m, "ef_construction": ef_construction}, "pgvector": version,
        "build": build, "index_dropped": dropped, "results": [c.summary() for c in conds],
    }
