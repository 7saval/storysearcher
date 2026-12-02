# DATA_MODEL

> ✅ 확정: `contents` 단일 테이블+`type`, 원본(`content_sources`) 분리, 시즌·에피소드·판본 제외, 임베딩에 모델·차원 기록 (D-014), 사용자 테이블 제외 (D-023), 근거·버전 메타데이터 저장 (D-019).
> ✅ Phase 1 테이블(contents, content_sources, ingestion_jobs)은 `storysearcher/db/models.py`와 Alembic `1352fa59d664`로 구현(2026-11-30). 나머지는 해당 Phase에서 확정. 벡터 차원 처리 방식은 구현 전 pgvector 문서로 재검증.

## 1. MVP 테이블

```mermaid
erDiagram
  contents ||--o{ content_sources : has
  contents ||--o{ content_features : has
  contents ||--o{ content_embeddings : has
  contents ||--o{ content_relations : from
  content_sources ||--o{ content_features : derived_from
  content_sources ||--o{ content_embeddings : derived_from
  search_sessions ||--o{ search_results : has
  contents ||--o{ search_results : ranked
  evaluation_datasets ||--o{ evaluation_queries : has
  evaluation_queries ||--o{ evaluation_judgments : has
  evaluation_runs ||--o{ evaluation_results : has
  evaluation_queries ||--o{ evaluation_results : scored
```

| 테이블 | 주요 컬럼(초안) | 비고 |
|---|---|---|
| contents | id, type(movie/series/book), **wikidata_qid(unique, 중복 제거 키)**, title, title_ko, enwiki_title, year, countries(text[]), sitelinks, external_ids(jsonb: imdb, tmdb, isbn …), status(discovered/fetched/eligible/insufficient/failed/excluded), exclusion_reason, in_corpus(최종 코퍼스, D-031), signals(jsonb: imdb_rating·imdb_votes·rt_pct·views_en·views_ko 등 선정 신호, D-032), created_at, updated_at | 시리즈는 1건 (D-014). ✅ Phase 1 구현(2026-11-30) |
| content_sources | id, content_id, source_name, **kind(plot/episodes)**, source_url, license_tag, language, raw_payload(jsonb), section_names(text[]), text, text_hash, word_count, fetched_at, expires_at. unique(content_id, source_name, kind) | 원본 보존, 라이선스 태그로 공개 모드 필터 (D-004/005). 드라마 회차 요약은 kind=episodes 별도 행 (D-026). ✅ Phase 1 구현 |
| content_features | id, content_id, source_id, schema_version, model, prompt_version, features(jsonb), evidence(jsonb), status | 근거 문장 필수·`unknown` 허용 (D-019). Phase 3부터 |
| content_embeddings | id, content_id, source_id, target_kind(work/chunk/feature:*), chunk_index, model, dim, embedding(차원 미지정 vector), input_hash, input_tokens, truncated, created_at. unique(content_id, model, target_kind, chunk_index), CHECK vector_dims(embedding)=dim | 작품·chunk 모두 저장 가능, 모델 교체 시 재색인 (D-014). ✅ Alembic `24e546600375`(2026-12-01, D-035). 검색 인덱스는 모델별 부분 HNSW로 별도 생성 |
| content_relations | from_id, to_id, relation(adaptation/series/…), source | 선택. Wikidata에서 약한 정답으로도 사용 |
| ingestion_jobs | id, job_type, params, status, counts(jsonb), error, started_at, finished_at | 배치 상태·재개 (ARCHITECTURE §5). ✅ Phase 1 구현 |
| search_sessions | id, query, mode(nl/similar), params(jsonb), strategy, model_versions(jsonb), latency, tokens, cost, created_at | 재현성 (D-023) |
| search_results | session_id, content_id, rank, score, stage_scores(jsonb), explanation(jsonb) | 단계별 점수 보존 |
| ~~evaluation_datasets / evaluation_queries / evaluation_judgments~~ | 질의·0~3점 라벨, 질의셋 버전 | 질의셋은 Baseline 전 고정 (D-008). **D-040: 표로 만들지 않는다.** 질의는 `_docs/eval/queries_v1.md`, 라벨은 `_docs/eval/labels_v1.csv`(git)가 원본. 실행 기록에 질의 파일 sha256을 남긴다 |
| evaluation_runs / evaluation_results | runs: id, query_set, query_set_sha256, strategy, model, params(jsonb), git_commit, git_dirty, query_tokens, metrics(jsonb), notes, created_at. results: run_id, query_id(W01·N01), rank, content_id, score. unique(run_id, query_id, rank) | 전후 비교. ✅ Alembic `588af5267086`(2026-12-02, D-040) |

## 2. 제외 (3개월 밖)
`users`, `favorites`, `search_feedback`, `tropes`, `content_tropes` (D-023, D-003: 서사 축·소재는 Baseline 평가 후 필요 시 도입)

## 3. 검토 중인 설계 쟁점
- **벡터 차원** ✅ D-035 (2026-12-01): `content_embeddings.embedding`은 차원 미지정 `vector`. 모델별 부분 인덱스 `((embedding::vector(N)) vector_cosine_ops) WHERE model = ...`. 인덱스 한도 `vector` 2,000차원(pgvector v0.8.0 README).
- **인덱스**: HNSW/IVFFlat on/off 비교는 학습 산출물 (LEARNING_PLAN).
- **다국어 키워드 검색**: 영어 `tsvector` 우선, 한국어는 한계 인지 (D-020).
- **재현성**: 결과 재현을 위해 색인 시점의 `text_hash`, 모델·프롬프트 버전을 세션에 기록.
