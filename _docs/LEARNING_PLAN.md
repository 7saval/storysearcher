# LEARNING_PLAN

> ✅ D-016: 3단계 구분(직접 작성 / AI 보조 / AI 작성+설명 가능). 아래 목록은 제안이며 사용자 조정 가능.
> 목적: AI 코딩 도구로 서비스를 완성하는 것이 학습의 전부가 되지 않도록, 각 기술의 문제·동작·대안 비교를 산출물로 남긴다.

## 1. 구현 분류
| 분류 | 항목 |
|---|---|
| **직접 작성** | 임베딩 API 호출, 코사인 유사도 공식을 코드로 구현(pgvector 결과와 일치 확인), 조각 위치 계산(`embedding/chunking.py`의 `split_into_chunks`, D-049), 정확 검색·근사 검색 결과 비교(`search/compare.py`의 `compare_topk`, D-051), nDCG/MRR/Recall 공식을 코드로 구현하고 단위 테스트로 검증, RRF, 검색 결과 병합, RAG 프롬프트 구성, 근거 문장 검증, 평가 러너(핵심 집계 `evaluation/scoring.py`의 `score_run`. 실행·저장·CSV 배관은 Claude 작성, D-040) |
| **AI 작성 + 설명 가능** | Hybrid Search SQL, pgvector 인덱스 설정, Cross-encoder 적용, LLM Gateway(캐싱·로깅) |
| **AI 보조** | FastAPI 라우터, Alembic 마이그레이션, 파서, Docker Compose, 단순 CLI(Typer) |

> **"직접 작성"의 의미**: 손으로 수학 계산을 한다는 뜻이 아니다. 라이브러리나 DB가 대신 해 주는 계산(유사도, 평가 지표, 순위 결합)을 **공식을 이해하고 직접 코드로 구현**하는 것이다. 막힐 때 AI에게 개념 설명·힌트를 받는 것은 허용되며, 핵심 로직을 본인이 작성하고 동작을 설명할 수 있어야 한다.

## 2. Phase별 학습 산출물 (완료 조건에 포함)
> ✅ D-033 (2026-12-01): AI 초안 허용. 완료 조건은 ① 주제별 "정리(내 말로)" 칸을 본인이 작성, ② "스스로 점검" 항목을 노트 없이 말로 설명, ③ 사실관계는 코드·데브로그로 확인한 것만 쓰고 나머지는 미확인 표시. §1의 "직접 작성" 코드는 해당 없음.
> 노트 위치: `_docs/learning/phaseN.md`

| Phase | 산출물(문서 또는 노트북) |
|---|---|
| 0 | 소스별 확보율·품질 비교 표와 원인 분석, 라이선스 판단 기록 |
| 1 | Python async·타입·Pydantic 정리, 중복 제거 전략 선택 이유 |
| 2 | 임베딩이 의미를 표현하는 방식, 코사인 vs 내적, **pgvector 인덱스 on/off 시간·재현율 측정**, chunking 효과 비교, API vs bge-m3 비교 |
| 3 | RRF 수식과 직접 구현 설명, Cross-encoder와 bi-encoder 차이, 근거 검증이 환각을 줄이는 정도, 각 기법의 전후 지표 |
| 4 | RAG의 구조와 검색과의 책임 분리, 인용 검증 결과, 스포일러 누출 사례 분석 |

## 3. 200일 AI 이론 스터디 연결
- 스터디의 개념(임베딩, 검색, RAG, 평가 등)이 나올 때 해당 Phase 산출물에서 "스터디 개념 ↔ 구현 위치"를 한 줄로 연결한다.
- **출처 (Q-107 해결, 2026-12-02)**: 사용자의 스터디 정리 저장소 https://github.com/7saval/ai_study (확인 시점 커밋 `438b355`). ChatGPT 대화 내보내기 대신 이 저장소를 기준으로 한다. 저장소 내용은 이 프로젝트에 복사하지 않고 일차 번호로만 가리킨다.
- **스터디 구조** (`AI_STUDY_GUIDE.md`): 40일 커리큘럼(5부)을 5회 반복하는 200일 과정. 1부 딥러닝·언어 모델(1~7), 2부 검색·근거 기반 생성(8~14), 3부 Agent·Harness(15~24), 4부 MLOps·운영(25~32), 5부 모니터링·평가(33~40).
- **진도 (2026-12-02 확인)**: 1회차 1~30일차 정리 노트가 있다(1일차는 `AI_STUDY_DAY_01.md`).
  - 노트가 있다는 것은 "설명을 받았다"는 뜻이다. 노트 스스로도 "제공은 학습 완료를 뜻하지 않는다"고 적고 있다(27일차).
  - `AI_STUDY_PROGRESS.md`의 일차별 상태(미시작/접함/설명 가능)는 2일차 이후 갱신되지 않았다. **일차별 이해도는 미확인**이다.

### 3.1 스터디 일차 ↔ 프로젝트 연결 (노트 본문 확인 후 작성)
| 일차 | 스터디 개념 | 프로젝트에서 만나는 곳 |
|---|---|---|
| 1 | 벡터, 입력 계약(개수·순서·의미·단위가 학습과 추론에서 일치) | 임베딩 1536차원 벡터. 모델이 다른 벡터를 섞어 비교하지 않는다(D-035, `cosine_similarity`의 차원 검사) |
| 4 | 데이터 누수: 평가에 쓰면 안 되는 정보가 개발에 들어감 | 질의셋을 결과를 보기 전에 고정(D-037, `queries_v1.md`) |
| 8 | 키워드 검색, 역색인, BM25 | Phase 3 Hybrid Search의 키워드 쪽 |
| 9 | 임베딩, top-k, 새 문서 추가 = 추론(재학습 아님), ANN·HNSW, 검색 결과 ≠ 근거 | Phase 2 `embed`·`search`, 인덱스 on/off 측정(D-035), Phase 4 근거 검증 |
| 10 | 코사인 유사도, RAG 전체 흐름 | `storysearcher/embedding/similarity.py`(직접 작성), Phase 4 |
| 11 | 청크, 출처 추적(Provenance), Parent-Child | chunking 비교 실험(D-036, Q-203), Phase 4 인용 |
| 12 | Hybrid Search·RRF, Reranking, Recall@k·MRR·nDCG(선형 이득), 검색 평가 vs 생성 평가 | `storysearcher/evaluation/metrics.py`(직접 작성, D-037 지표 규칙), Phase 3 RRF·Cross-encoder |
| 23 | 시간·토큰·호출·비용 예산 | `embed-plan`의 토큰·비용 추정, 시간 예산 점검(D-024) |
| 24 | 변경 전후 비교: 비교 대상만 바꾼다 | Baseline vs bge-m3 vs chunking을 같은 질의셋으로 비교(D-037) |
| 25 | 데이터 계약, 실행 환경, 재임베딩 | `embed_texts` 계약(`api.py` docstring), 모델 교체 시 재임베딩(D-035) |
| 26 | 재현성: 데이터·코드·설정·평가 데이터 기록 | Baseline 결과 저장(D-023) |
| 27 | 멱등성, Retry, Checkpoint, 완료 확인은 결과 집합으로 | Phase 1 upsert(학습 노트 phase1 §1), 임베딩 저장 upsert(`pipeline/embed.py` `save`) |

- 2~3·5~7일차(손실함수·신경망·CNN·Transformer)는 임베딩 모델 내부 원리라 직접 구현하지 않는다. 13~14(지식그래프·GraphRAG), 15~22(Agent·Harness), 28~30(배포·서빙·GPU)은 §4 "3개월 밖 학습 목표"와 맞닿는다.
- Phase별 노트(`_docs/learning/phaseN.md`)의 "스터디 연결" 절에는 그 Phase 내용과 이어지는 일차만 한 줄씩 적는다.

## 4. 3개월 밖 학습 목표 (재검토)
React Native/Expo, MLOps·Observability(Langfuse), Knowledge Graph/GraphRAG, Agent·Harness, 로컬 LLM, Celery 비동기 처리.

## 5. 점검 규칙
- 각 Phase 종료 시: "직접 작성 목록을 실제로 직접 했는가", "산출물을 본인 말로 설명할 수 있는가"를 확인하고, 아니면 다음 Phase 전에 보완한다.
- Phase 2 종료 시 학습 산출물이 형식적이라고 판단되면 규칙을 재검토 (D-016).
