# ROADMAP

> ✅ D-006(Phase 범위), D-024(시간 배분·게이트·축소 순서). 시간은 **제 추정**이며 Phase 0·2 실측 후 재협의.

## 1. 3개월 계획 (주 10시간, 약 120시간)
| Phase | 내용 | 시간 | 완료 게이트 |
|---|---|---|---|
| 0 | 데이터 PoC 100편 | 12h | 줄거리 확보율 기준 통과(영화·드라마, 영문 소설 각 70% 이상) |
| 1 | Python 수집·정규화·PostgreSQL 적재, 코퍼스 확정 | 20h | 코퍼스 적재, 소스·라이선스 태그 완료 |
| 2 | 임베딩·pgvector·검색 API·평가셋 라벨링(약 12h)·Baseline·chunking 실험·로컬 임베딩 비교 | 35h → 약 45h(D-044, 12-07 연장, 추정) | Baseline 지표 기록 |
| 3 | 특징 추출·Query Analyzer·Hybrid/RRF·Cross-encoder Reranking | 30h | 각 기법의 상대 개선 판정 |
| 4 | RAG 설명·스포일러 누출률·생성 평가 | 18h | Faithfulness·누출률 측정 완료 |
| 합계 | | 115h | 예비 5h |

## 2. 규칙
- **게이트**: Phase 2 종료 시 실제 소요가 계획의 20% 이상 초과면 계획 재협의.
- **축소 순서(초과 시)**: ① LLM 재순위·일괄 호출 비교 → ② LLM-as-judge → ③ 로컬 임베딩 비교 → ④ chunking 실험 → ⑤ Phase 4 전체 이월. Phase 0~3 핵심(Baseline, 특징 추출, Hybrid, Reranking)은 지킨다.
- 구현 시작 조건: 사용자의 기획 최종 확인.
- 시작 전 확인: OpenAI·Anthropic API 키 보유 (OPEN_QUESTIONS).
- Phase 3 착수 시: LLM 호출부의 공급자 선택식(Gemini 무료 키 추가)을 Query Analyzer 설계와 함께 구현한다. 순서는 D-054의 구현 계획을 따른다.

## 3. Phase별 학습 단위

| Phase | 핵심 개념 | 해결할 문제 | 직접 구현 | 실험·비교 | 검증 | 다음 단계와 연결 |
|---|---|---|---|---|---|---|
| 0 | 데이터 품질, 라이선스 | 서사 텍스트를 합법·충분히 확보할 수 있는가 | 수집 스크립트, 확보율 측정 | Wikipedia vs 나무위키, 책 소개 vs 줄거리 | 통과 기준 | 코퍼스·소스 확정 |
| 1 | Python 타입·async, Pydantic, SQLAlchemy/Alembic, 정규화·중복 제거 | 이질적 소스를 단일 모델로 | Collector/Normalizer, 적재 | — | 적재 완료·정합성 | 임베딩 입력 |
| 2 | 임베딩, 코사인 유사도, pgvector 인덱스, 평가 지표, chunking | 줄거리 의미 검색의 Baseline | 임베딩 호출·유사도 계산, nDCG/MRR 계산 | 인덱스 on/off, chunk vs 작품, API vs bge-m3, 한국어 질의 번역(Q-207 A) | Baseline 지표, 국가·언어 쏠림 판정(Q-207) | 개선 기법의 비교 기준 |
| 3 | Structured Output, 환각 방지, FTS, RRF, Cross-encoder | Baseline 실패 사례 개선(국가·언어 쏠림 Q-207 포함) | RRF, 근거 검증, 평가 자동화 | 각 기법 전후, 서사 요소 임베딩 vs 줄거리 임베딩(Q-207 C) | 상대 개선 | RAG 입력 |
| 4 | RAG, 근거 기반 생성, Faithfulness, 스포일러 | 설명의 환각·누출 | 프롬프트 구성·인용 검증 | 작품별 호출 vs 일괄 | 누출률·인용 일치율 | 사이클 2(앱·운영) |

## 4. 3개월 이후 (사이클 2 이후, 범위 외)
Expo 앱, 사용자 기능, Langfuse·Celery, 로컬 LLM 비교, Knowledge Graph/GraphRAG/Agentic RAG, 시나리오 C, 원문 기반 분석.
