# ARCHITECTURE

> ✅ 확정: 모듈형 모놀리스, PostgreSQL+pgvector 단일 DB, FastAPI, Python CLI 배치, Docker Compose, uv (D-013). 🔍 세부 모듈 경계는 구현 전 재확인.

## 1. 원칙
- MSA 도입 없음. 하나의 Python 패키지 안에서 모듈 경계로 분리. (D-013)
- Redis/Celery/Langfuse/Neo4j는 도입 조건 충족 전까지 넣지 않는다.
- LLM·임베딩 호출은 교체 가능한 인터페이스 뒤에 둔다. (D-018)
- 학습 핵심 모듈은 직접 작성한다. (D-016)

## 2. 구성도

```mermaid
flowchart LR
  subgraph Batch["배치 (Python CLI)"]
    COL[Collector] --> NOR[Normalizer] --> FEA[Feature Extractor\nPhase 3] --> EMB[Embedder]
  end
  subgraph Store["PostgreSQL + pgvector"]
    DB[(contents / sources / features /\nembeddings / search_* / eval_*)]
  end
  subgraph Api["FastAPI (동기 요청)"]
    QA[Query Analyzer\nPhase 3] --> RET[Retrieval\nvector + keyword + RRF] --> RR[Reranker\nPhase 3] --> GEN[RAG Generator\nPhase 4]
  end
  EXT[(Wikipedia / Wikidata / CMU /\nTMDB 메타 등)] --> COL
  EMB --> DB
  NOR --> DB
  FEA --> DB
  RET <--> DB
  GEN --> DB
  LLM[[LLM Gateway\nAnthropic / 교체 가능]] <--> FEA
  LLM <--> QA
  LLM <--> GEN
  EMBAPI[[Embedding Gateway\nOpenAI / 로컬 bge-m3]] <--> EMB
  EMBAPI <--> RET
  EVAL[Eval Runner CLI] --> DB
  EVAL --> Api
```

## 3. 모듈 책임
| 모듈 | 책임 | Phase | 처리 방식 |
|---|---|---|---|
| collector | 소스별 수집, 원본 저장, 라이선스 태그 부여 | 1 | 배치, 재시도·속도 제한 |
| normalizer | 정규화, 중복 제거, 외부 ID 매칭(Wikidata) | 1 | 배치 |
| embedder | 작품 단위(후에 chunk) 임베딩, 모델·차원 기록 | 2 | 배치, 재색인 가능 |
| retrieval | 벡터 검색, 키워드 검색, RRF(직접 구현) | 2~3 | 동기 |
| reranker | 로컬 Cross-encoder | 3 | 동기 |
| feature_extractor | LLM Structured Output, 근거 문장 검증, `unknown` 허용 | 3 | 배치(Batch API) |
| query_analyzer | 질의 → 핵심 서사·제외 조건 | 3 | 동기 |
| generator | 작품별 설명 생성·인용 검증 | 4 | 동기, 작품별 병렬 호출 |
| llm_gateway / embedding_gateway | 호출 추상화, 캐싱, 토큰·비용·지연 로깅 | 2 | 공통 |
| eval | 지표 계산, 전략 비교 | 2~4 | CLI |

## 4. 동기·비동기 정책
- 배치(수집·추출·임베딩)는 CLI로 실행하고 `ingestion_jobs`에 상태를 기록해 실패 시 재개한다.
- 사용자 요청 경로는 동기. 요청에서 LLM 호출이 5초를 넘기거나 재시도 필요한 비동기 작업이 생기면 Celery 도입을 재검토한다. (D-013)

## 5. 실패 복구
- 수집: 소스별 재시도(지수 백오프), 429 대응, 작업 단위 멱등성(`text_hash`로 변경 감지)
- LLM 호출: 응답 캐시(프롬프트 해시 키), 스키마 검증 실패 시 제한 횟수 재시도 후 `failed` 상태 기록
- 근거 검증 실패 항목은 폐기하고 `unknown` 처리 (D-019)

## 6. 환경
- 로컬 PC(RTX 3060 12GB) + Docker Compose(Postgres+pgvector). 배포는 3개월 범위 밖.
- 비밀 정보는 환경 변수/`.env`(저장소 제외)로 관리한다.
