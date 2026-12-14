# DB_SCHEMA — 현재 DB 테이블·컬럼·관계

> 2026-12-14 기준. 로컬 PostgreSQL 17 + pgvector 0.8.0(컨테이너 `storysearcher-db`, DB명 `storysearcher`)에서 `information_schema`·`pg_constraint`·`pg_indexes`를 조회해 만들었다. 설계 의도와 결정 근거는 [DATA_MODEL.md](DATA_MODEL.md)가 원본이고, 이 문서는 **실제로 DB에 있는 모양**을 기록한다. 둘이 다르면 이 문서(실제 DB)를 믿고 DATA_MODEL을 고친다.
> 모델 정의: `storysearcher/db/models.py`, 마이그레이션: `migrations/versions/`. 현재 버전(head): `d79741918850`.

## 1. 한눈에 보기

| 테이블 | 행 수(12-14) | 크기 | 한 줄 설명 | 도입 |
|---|---|---|---|---|
| `contents` | 3,141 | 3.4 MB | 작품 명부(영화·드라마·책) | Phase 1 |
| `content_sources` | 4,045 | 119 MB | 작품별 줄거리 원문과 출처·라이선스 | Phase 1 |
| `content_embeddings` | 11,583 | 106 MB | 줄거리를 숫자(벡터)로 바꾼 것. 작품 단위·조각·모델별 | Phase 2 (D-035) |
| `evaluation_runs` | 7 | 160 kB | 평가 실행 1회의 설정·점수 요약 | Phase 2 (D-040) |
| `evaluation_results` | 3,500 | 584 kB | 평가 실행별 질의 결과 순위 | Phase 2 (D-040) |
| `ingestion_jobs` | 25 | 64 kB | 수집·적재 배치 작업 이력 | Phase 1 |
| `alembic_version` | 1 | 24 kB | DB 구조 버전 표시(마이그레이션 도구용) | Phase 1 |
| **`search_sessions`** | 0 (신규) | - | **검색 API 요청 1건의 기록** | **Phase 2 API 2단계 (D-023)** |
| **`search_results`** | 0 (신규) | - | **검색 1건의 결과 1줄(순위·작품·점수)** | **Phase 2 API 2단계 (D-023)** |

- 굵게 표시한 두 테이블은 2026-12-14에 새로 만들었다(마이그레이션 `d79741918850`). 아직 API가 기록을 쓰지 않아 비어 있다(3단계에서 연결).
- 확장(extension): `vector`(pgvector), `plpgsql`.
- 아직 없는 테이블: `content_features`(Phase 3~), `content_relations`(선택). DATA_MODEL.md에 설계만 있다. `evaluation_queries`·`evaluation_judgments`는 D-040에 따라 **만들지 않는다**(질의·라벨은 파일이 원본).

## 2. 관계도 (ERD)

```mermaid
erDiagram
  contents ||--o{ content_sources : "원본 텍스트"
  contents ||--o{ content_embeddings : "벡터"
  content_sources |o--o{ content_embeddings : "입력 출처(삭제 시 NULL)"
  contents ||--o{ evaluation_results : "평가 결과에 등장"
  evaluation_runs ||--o{ evaluation_results : "실행 1회의 결과"
  contents |o--o{ search_sessions : "기준 작품(similar)"
  contents ||--o{ search_results : "검색 결과에 등장"
  search_sessions ||--o{ search_results : "요청 1건의 결과"

  contents {
    bigint id PK
    varchar type "movie / series / book"
    varchar wikidata_qid UK "중복 제거 키"
    text title
    text title_ko
    int year
    varchar status
    bool in_corpus "검색 대상 여부"
  }
  content_sources {
    bigint id PK
    bigint content_id FK
    varchar source_name "wikipedia_en 등"
    varchar kind "plot / episodes"
    varchar license_tag
    text text "정제한 줄거리"
  }
  content_embeddings {
    bigint id PK
    bigint content_id FK
    bigint source_id FK
    varchar target_kind "work / chunk"
    int chunk_index
    varchar model
    int dim
    vector embedding
  }
  evaluation_runs {
    bigint id PK
    varchar query_set
    varchar strategy
    varchar model
    jsonb params
    jsonb metrics
  }
  evaluation_results {
    bigint id PK
    bigint run_id FK
    varchar query_id "W01, N01 (파일 기준)"
    int rank
    bigint content_id FK
    float score
  }
  ingestion_jobs {
    bigint id PK
    varchar job_type
    varchar status
    jsonb counts
  }
  alembic_version {
    varchar version_num PK
  }
  search_sessions {
    uuid id PK
    text query
    varchar mode "nl / similar"
    bigint content_id FK
    text translated_query
    jsonb timings
    float cost_usd
  }
  search_results {
    bigint id PK
    uuid session_id FK
    int rank
    bigint content_id FK
    float score
    jsonb stage_scores
  }
```

- `ingestion_jobs`와 `alembic_version`은 다른 테이블과 FK로 연결되지 않는 독립 테이블이다.
- `evaluation_results.query_id`(W01, N01 …)는 FK가 아니다. 질의는 `_docs/eval/queries_v1.md` 파일이 원본이다(D-040).
- 삭제 규칙은 4절에 정리했다. 요약하면 작품(`contents`)을 지우면 그 작품의 원문·벡터·평가 결과·검색 결과가 함께 지워지지만(CASCADE), 검색 요청 기록의 기준 작품 칸은 NULL로만 바뀐다(SET NULL).

## 3. 테이블별 컬럼

표기: **PK** 기본 키, **FK** 외래 키, **UK** 유일, `NN` NULL 불가(그 외는 NULL 가능). 기본값은 DB가 채우는 값이다.

### 3.1 `contents` — 작품 명부
영화·드라마(시리즈 1건)·도서를 한 테이블에 `type`으로 구분한다(D-014). PD 비유: 작품 목록 대장.

| 컬럼 | 타입 | NN | 기본값 | 설명 |
|---|---|---|---|---|
| id | bigint | ✔ | 자동 증가 | **PK** |
| type | varchar(16) | ✔ | | movie / series / book (CHECK) |
| wikidata_qid | varchar(32) | ✔ | | **UK** 동일 작품 판별·중복 제거 키(D-029) |
| title | text | ✔ | | 영문 제목(영문 Wikipedia 제목 기준) |
| title_ko | text | | | Wikidata 한국어 라벨 |
| enwiki_title | text | | | 수집할 영문 Wikipedia 문서 제목 |
| year | int | | | 연도 |
| countries | varchar[] | ✔ | `{}` | ISO 국가 코드(한국 작품 비율 집계용) |
| sitelinks | int | | | 위키 언어판 수 = 인기도 대리 지표(D-029) |
| external_ids | jsonb | ✔ | `{}` | imdb, tmdb, isbn 등 외부 ID |
| signals | jsonb | ✔ | `{}` | 선정용 인기도·평가 신호(imdb_rating, views_en 등, D-032). 화면 노출용 아님 |
| status | varchar(16) | ✔ | `discovered` | discovered / fetched / eligible / insufficient / failed / excluded (CHECK) |
| exclusion_reason | text | | | excluded일 때 사유(예: children_tv) |
| in_corpus | bool | ✔ | false | 최종 코퍼스(검색 대상) 포함 여부(D-031). 인덱스 있음 |
| created_at | timestamptz | ✔ | now() | |
| updated_at | timestamptz | ✔ | now() | 수정 시 갱신 |

### 3.2 `content_sources` — 줄거리 원문과 출처
작품의 원본 텍스트 1건. 소스·종류별로 행을 나눈다(드라마는 plot과 episodes 두 행 가능, D-026). PD 비유: 작품별 자료 파일철, 출처 라벨 포함.

| 컬럼 | 타입 | NN | 기본값 | 설명 |
|---|---|---|---|---|
| id | bigint | ✔ | 자동 증가 | **PK** |
| content_id | bigint | ✔ | | **FK** → contents.id, 작품 삭제 시 함께 삭제 |
| source_name | varchar(32) | ✔ | | wikipedia_en 등 |
| kind | varchar(16) | ✔ | | plot / episodes |
| source_url | text | | | 원문 URL |
| license_tag | varchar(32) | ✔ | | CC-BY-SA-4.0 등. 공개 모드 필터용(D-004/005) |
| language | varchar(8) | ✔ | `en` | |
| raw_payload | jsonb | | | API 응답 원본 |
| section_names | text[] | ✔ | `{}` | 줄거리로 사용한 섹션·문서 |
| text | text | | | 정제한 본문 |
| text_hash | varchar(64) | | | sha256. 바뀌면 하위 산출물(벡터) 재생성 |
| word_count | int | ✔ | 0 | |
| fetched_at | timestamptz | | | |
| expires_at | timestamptz | | | 캐시 제한이 있는 소스용(TMDB) |

- 유일 제약: `(content_id, source_name, kind)`

### 3.3 `content_embeddings` — 벡터
작품(또는 그 조각) 텍스트 1개의 임베딩 벡터 1개(D-035, D-036). 모델마다 차원이 달라 벡터 열은 차원을 지정하지 않고 `dim`과 CHECK로 맞춘다. PD 비유: 줄거리를 "취향 좌표"로 바꿔 적은 카드.

| 컬럼 | 타입 | NN | 기본값 | 설명 |
|---|---|---|---|---|
| id | bigint | ✔ | 자동 증가 | **PK** |
| content_id | bigint | ✔ | | **FK** → contents.id, 작품 삭제 시 함께 삭제 |
| source_id | bigint | | | **FK** → content_sources.id, 원문이 지워지면 NULL(벡터 기록은 남김) |
| target_kind | varchar(32) | ✔ | `work` | work(작품 단위) / chunk(조각) / feature:*(예정) (CHECK) |
| chunk_index | int | ✔ | 0 | work는 0 |
| model | varchar(64) | ✔ | | 예: text-embedding-3-small, BAAI/bge-m3 |
| dim | int | ✔ | | 벡터 차원(1536, 1024 등). `vector_dims(embedding) = dim` CHECK |
| embedding | vector | ✔ | | 차원 미지정 벡터 |
| input_hash | varchar(64) | ✔ | | 실제 모델에 넣은 텍스트의 sha256. 같으면 다시 임베딩하지 않음 |
| input_tokens | int | | | 비용 계산·기록용 |
| truncated | bool | ✔ | false | 입력 한도 때문에 잘랐는가 |
| created_at | timestamptz | ✔ | now() | |

- 유일 제약: `(content_id, model, target_kind, chunk_index)` — 재실행 시 덮어쓰기
- 인덱스: `content_id`, 그리고 **부분 HNSW 인덱스** `ix_content_embeddings_hnsw_te3s_work`(text-embedding-3-small의 작품 단위 벡터에만, m=16, ef_construction=64, 코사인). 이 인덱스는 모델 클래스가 아니라 **마이그레이션 `577d1be9650c`로만 관리**한다(D-051). 그래서 `alembic revision --autogenerate`가 "삭제된 인덱스"로 오인해 drop 코드를 넣으니, 생성된 파일에서 그 줄을 지운다.

### 3.4 `evaluation_runs` — 평가 실행 기록
같은 조건으로 다시 돌리거나 방식끼리 비교할 때 보는 기록(D-023, D-040). 시험 1회당 1행. PD 비유: 시험 1회의 성적표 표지.

| 컬럼 | 타입 | NN | 기본값 | 설명 |
|---|---|---|---|---|
| id | bigint | ✔ | 자동 증가 | **PK** (실행 번호) |
| query_set | varchar(32) | ✔ | | 예: queries_v1 |
| query_set_sha256 | varchar(64) | ✔ | | 질의 파일 내용의 지문. 고정 후 바뀌지 않았음을 보임 |
| strategy | varchar(64) | ✔ | | 예: baseline_vector |
| model | varchar(64) | ✔ | | 임베딩 모델 |
| params | jsonb | ✔ | `{}` | k, dim, 인덱스 모드, exact_shadow 등 |
| git_commit | varchar(40) | | | 실행 시점 커밋 |
| git_dirty | bool | | | 커밋 안 한 변경이 있었는가 |
| query_tokens | int | ✔ | 0 | 자연어 질의 임베딩에 쓴 토큰 |
| metrics | jsonb | ✔ | `{}` | eval-score 결과(nDCG, MRR, Recall; 각색 포함·제외) |
| notes | text | | | 실행 메모 |
| created_at | timestamptz | ✔ | now() | |

### 3.5 `evaluation_results` — 평가 결과 순위
평가 실행 1회에서 질의 1개의 결과 1줄.

| 컬럼 | 타입 | NN | 기본값 | 설명 |
|---|---|---|---|---|
| id | bigint | ✔ | 자동 증가 | **PK** |
| run_id | bigint | ✔ | | **FK** → evaluation_runs.id, 실행 삭제 시 함께 삭제. 인덱스 있음 |
| query_id | varchar(8) | ✔ | | W01, N01 … (FK 아님, 파일 기준) |
| rank | int | ✔ | | 1부터 (CHECK rank ≥ 1) |
| content_id | bigint | ✔ | | **FK** → contents.id, 작품 삭제 시 함께 삭제 |
| score | float | ✔ | | 코사인 유사도(1 − 거리) |

- 유일 제약: `(run_id, query_id, rank)`

### 3.6 `ingestion_jobs` — 수집 작업 이력
배치 작업 1회 실행 기록. 실패 시 어디까지 했는지 보고 재개한다.

| 컬럼 | 타입 | NN | 기본값 | 설명 |
|---|---|---|---|---|
| id | bigint | ✔ | 자동 증가 | **PK** |
| job_type | varchar(32) | ✔ | | discover / collect / normalize 등 |
| params | jsonb | ✔ | `{}` | 실행 옵션 |
| status | varchar(16) | ✔ | `running` | running / succeeded / failed (CHECK) |
| counts | jsonb | ✔ | `{}` | 처리·성공·실패 건수 |
| error | text | | | 실패 사유 |
| started_at | timestamptz | ✔ | now() | |
| finished_at | timestamptz | | | |

### 3.7 `alembic_version` — 마이그레이션 버전
Alembic이 "DB 구조가 어느 버전까지 적용됐는지" 적어 두는 1행짜리 표다. 직접 수정하지 않는다.

| 컬럼 | 타입 | NN | 설명 |
|---|---|---|---|
| version_num | varchar(32) | ✔ | **PK** 현재 적용된 마이그레이션 ID (지금 `d79741918850`) |

### 3.8 `search_sessions` — 검색 요청 기록 (신규, 2026-12-14)
검색 API 요청 1건. 무슨 질의를 어떤 설정으로 돌렸고 구간별로 얼마나 걸렸는지 남긴다(D-023 재현성, 측정 3의 입력). PD 비유: 접수 대장의 요청 1줄.

| 컬럼 | 타입 | NN | 기본값 | 설명 |
|---|---|---|---|---|
| id | uuid | ✔ | gen_random_uuid() | **PK** 응답의 `session_id`로 나간다. 번호 순서를 짐작할 수 없게 UUID 사용 |
| query | text | ✔ | | 사용자가 넣은 질의(작품 기반이면 기준 작품 제목) |
| mode | varchar(16) | ✔ | | nl(자연어) / similar(작품 기반) (CHECK) |
| content_id | bigint | | | **FK** → contents.id, similar의 기준 작품. 작품 삭제 시 NULL. *DATA_MODEL 초안에 없던 추가* |
| translated_query | text | | | 한국어 질의를 번역한 영어 문장(한글이 있어 번역했을 때만). `query`는 사용자가 넣은 원문 그대로. *추가* |
| strategy | varchar(64) | ✔ | | 예: baseline |
| params | jsonb | ✔ | `{}` | k, types, 인덱스 모드(exact/hnsw, ef_search, iterative_scan) |
| model_versions | jsonb | ✔ | `{}` | `embedding`(임베딩 모델), `translation`(번역했을 때만: model, prompt_version, prompt_sha256), `git_dirty`(커밋하지 않은 변경이 있었는가, 못 구하면 null) |
| timings | jsonb | ✔ | `{}` | translate_ms, embed_ms, search_ms, total_ms. 초안의 `latency`를 구간별로 펼친 것 |
| tokens | int | ✔ | 0 | 질의 **임베딩**에 쓴 토큰(번역했으면 번역문 기준). 번역(LLM) 토큰은 사용량을 받을 수 없어 집계하지 않는다 |
| cost_usd | float | ✔ | 0 | 임베딩 추정 비용(USD, D-012 단가). **번역 비용은 포함하지 않는다** |
| git_commit | varchar(40) | | | 이 코드로 돌렸다는 표시(evaluation_runs와 같은 방식). *추가*. **서버를 시작한 시점**의 HEAD라서, 서버를 켠 채 코드를 고치거나 커밋 전 코드로 돌리면 실제 코드와 다르다. 그 여부는 `model_versions.git_dirty`로 가늠한다(시작 시점 값) |
| created_at | timestamptz | ✔ | now() | 인덱스 있음(최근 기록 조회) |

### 3.9 `search_results` — 검색 결과 1줄 (신규, 2026-12-14)

| 컬럼 | 타입 | NN | 기본값 | 설명 |
|---|---|---|---|---|
| id | bigint | ✔ | 자동 증가 | **PK** |
| session_id | uuid | ✔ | | **FK** → search_sessions.id, 요청 기록 삭제 시 함께 삭제 |
| rank | int | ✔ | | 1부터 (CHECK rank ≥ 1) |
| content_id | bigint | ✔ | | **FK** → contents.id, 작품 삭제 시 함께 삭제. 인덱스 있음 |
| score | float | ✔ | | 코사인 유사도(1 − 거리) |
| stage_scores | jsonb | ✔ | `{}` | Phase 3 하이브리드의 단계별 점수 자리. 지금은 비어 있음 |

- 유일 제약: `(session_id, rank)` — 같은 요청에서 같은 순위가 두 번 나올 수 없다.
- DATA_MODEL 초안의 `explanation`(추천 이유)은 Phase 4 기능이라 **일부러 뺐다**. 그때 컬럼 추가 마이그레이션을 만든다.

## 4. 삭제 규칙 (외래 키)

| 자식 테이블.컬럼 | 부모 | 부모 삭제 시 |
|---|---|---|
| content_sources.content_id | contents | 함께 삭제(CASCADE) |
| content_embeddings.content_id | contents | 함께 삭제(CASCADE) |
| content_embeddings.source_id | content_sources | NULL로 변경(SET NULL) — 벡터는 남김 |
| evaluation_results.run_id | evaluation_runs | 함께 삭제(CASCADE) |
| evaluation_results.content_id | contents | 함께 삭제(CASCADE) |
| search_sessions.content_id | contents | NULL로 변경(SET NULL) — 요청 기록은 남김 |
| search_results.session_id | search_sessions | 함께 삭제(CASCADE) |
| search_results.content_id | contents | 함께 삭제(CASCADE) |

- 작품을 삭제하면 그 작품이 들어 있던 과거 평가·검색 결과 줄도 함께 사라진다. 평가 점수 재현에 영향이 있으므로, 작품은 삭제하지 않고 `in_corpus`나 `status`로 제외하는 것이 안전하다(현재 운영 방식, 별도 확인은 하지 않았다).

## 5. 이 문서를 갱신하는 방법
- DB 구조가 바뀌는 마이그레이션을 적용할 때마다 이 문서의 해당 표와 ERD를 함께 고친다.
- 행 수·크기는 12-14 시점 값이다. 최신 값은 `select count(*)`로 다시 조회한다.
