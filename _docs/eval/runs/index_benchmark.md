# pgvector 인덱스 on/off 측정

> `storysearcher bench-index` 자동 생성. 2026-12-07T04:22:55+00:00, 커밋 `0f9f056`

- 모델 `text-embedding-3-small` (1536차원), 코퍼스 벡터 2000개, pgvector 0.8.0
- 질의: 저장된 작품 벡터 200개(시드 42), 작품 기반 검색(자기 자신 제외), k=10
- HNSW: m=16, ef_construction=64. 만드는 시간 0.85s, 인덱스 크기 16 MB (표 전체 32 MB)
- 시간: '시간'은 파이썬에서 잰 질의당 왕복 시간, 'DB 실행'은 EXPLAIN ANALYZE의 실행 시간
- 재현율@k: '인덱스 없음 + 지금 SQL'의 상위 k편(정답) 중 찾은 비율
- SQL: current = 지금 검색 SQL(거리, 작품 id 순 정렬), distance_only = 거리로만 정렬
- 측정용 인덱스 삭제: 확인

| 조건 | SQL | ef_search | 시간 중앙값 ms | 시간 p95 ms | DB 실행 중앙값 ms | 재현율@k 평균 | 재현율 1 미만 질의 | 결과 수 평균 | 인덱스 사용 |
|---|---|---|---|---|---|---|---|---|---|
| 인덱스 없음 | current | None | 11.22 | 13.48 | 8.99 | 1.0 | 0 | 10 | False |
| 인덱스 없음 | distance_only | None | 10.88 | 12.34 | 8.9 | 1.0 | 0 | 10 | False |
| HNSW | current | 10 | 1.69 | 2.22 | 0.23 | 0.898 | 200 | 9 | True |
| HNSW | distance_only | 10 | 1.67 | 2.27 | 0.24 | 0.898 | 200 | 9 | True |
| HNSW | current | 20 | 1.97 | 2.59 | 0.36 | 0.997 | 6 | 10 | True |
| HNSW | distance_only | 20 | 1.87 | 2.41 | 0.34 | 0.997 | 6 | 10 | True |
| HNSW | current | 40 | 2.29 | 2.99 | 0.56 | 0.9975 | 5 | 10 | True |
| HNSW | distance_only | 40 | 2.03 | 2.62 | 0.48 | 0.9975 | 5 | 10 | True |
| HNSW | current | 100 | 2.71 | 3.37 | 0.96 | 0.999 | 2 | 10 | True |
| HNSW | distance_only | 100 | 2.9 | 3.74 | 1.01 | 0.999 | 2 | 10 | True |

## 실행 계획 (조건별 첫 질의)

- 인덱스 없음 / current / ef_search=None: `Limit > Sort > Hash Join > Seq Scan > Hash > Index Scan(ix_contents_in_corpus)`
- 인덱스 없음 / distance_only / ef_search=None: `Limit > Sort > Hash Join > Seq Scan > Hash > Index Scan(ix_contents_in_corpus)`
- HNSW / current / ef_search=10: `Limit > Incremental Sort > Nested Loop > Index Scan(bench_hnsw_cosine) > Index Scan(pk_contents)`
- HNSW / distance_only / ef_search=10: `Limit > Nested Loop > Index Scan(bench_hnsw_cosine) > Index Scan(pk_contents)`
- HNSW / current / ef_search=20: `Limit > Incremental Sort > Nested Loop > Index Scan(bench_hnsw_cosine) > Index Scan(pk_contents)`
- HNSW / distance_only / ef_search=20: `Limit > Nested Loop > Index Scan(bench_hnsw_cosine) > Index Scan(pk_contents)`
- HNSW / current / ef_search=40: `Limit > Incremental Sort > Nested Loop > Index Scan(bench_hnsw_cosine) > Index Scan(pk_contents)`
- HNSW / distance_only / ef_search=40: `Limit > Nested Loop > Index Scan(bench_hnsw_cosine) > Index Scan(pk_contents)`
- HNSW / current / ef_search=100: `Limit > Incremental Sort > Nested Loop > Index Scan(bench_hnsw_cosine) > Index Scan(pk_contents)`
- HNSW / distance_only / ef_search=100: `Limit > Nested Loop > Index Scan(bench_hnsw_cosine) > Index Scan(pk_contents)`
