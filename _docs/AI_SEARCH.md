# AI_SEARCH

> ✅ 확정: D-003, D-012, D-015, D-017, D-018, D-019, D-020, D-021. 🔍 서사 축 정의·가중치·재순위 모델 선택은 Baseline 이후.

## 1. 단계적 발전 (각 단계는 D-008 평가셋으로 Baseline 대비 상대 개선 판정, D-022)

```mermaid
flowchart LR
  B0[Baseline\n작품 단위 단일 임베딩] --> B1[chunking 실험\nPhase 2]
  B0 --> B2[로컬 임베딩 비교\nbge-m3, Phase 2]
  B0 --> H[Hybrid\n키워드+벡터 RRF, Phase 3]
  H --> R[Cross-encoder Reranking\nPhase 3]
  B0 --> Q[Query Analyzer\nPhase 3]
  R --> G[RAG 설명\nPhase 4]
  F[특징 추출·특징별 임베딩\nPhase 3] --> H
```
채택 기준: Baseline 대비 개선이 없으면 채택하지 않는다. 구현 복잡도가 늘면 개선 폭 대비 비용도 기록한다.

## 2. 검색 파이프라인
1. 입력: 질의(시나리오 A) 또는 작품 ID(B). 유형 필터는 파라미터.
2. (Phase 3) Query Analyzer: `{핵심 서사 설명, 필수 조건, 제외 조건, 유형}` Structured Output. Baseline은 질의 전체 임베딩 (D-017).
3. 후보 검색: 벡터(코사인 유사도) + 키워드(PostgreSQL FTS), RRF로 결합(직접 구현, D-020). 작품 기반 검색은 대상 작품의 저장된 임베딩 사용.
4. (Phase 3) Reranking: 로컬 Cross-encoder(후보 30~50개). LLM 재순위는 선택 실험.
5. 최종 작품 선정·순위는 **검색 단계가 결정**한다. LLM은 순위를 바꾸지 않는다 (D-021).
6. (Phase 4) 작품별 RAG 설명.

## 3. 임베딩
- Baseline: OpenAI `text-embedding-3-small`(1536차원, 입력 8192토큰). 필요 시 `-large`와 비교.
- 비교: 로컬 `bge-m3`(MIT, 1024차원, 입력 8192) — RTX 3060 12GB로 실행 가능 (D-012).
- 한국어 질의 ↔ 영어 문서는 다국어 임베딩의 언어 간 정합성에 의존. 한국어/영어 질의를 같은 평가셋으로 비교한다. (Q-007)
- 모델·차원은 `content_embeddings`에 기록, 모델 교체 시 재색인.

## 4. 서사 특징 추출 (Phase 3)
- LLM Structured Output. 축은 Baseline 실패 사례에서 필요가 확인된 3개 안팎 (D-003, D-019).
- 필수: 각 항목에 원문 근거 문장, 근거가 줄거리에 실제 존재하는지 자동 검증(미충족 폐기), 근거 부족 시 `unknown`, `모델·프롬프트 버전·스키마 버전·원본 해시` 저장.
- 기본 모델 Claude Haiku 5.5 Batch. 추출 품질은 소규모 샘플(예: 50편)에서 먼저 검증 후 전체 실행해 비용을 통제 (D-012, D-018).

## 5. RAG 설명 (Phase 4, D-021)
- 입력: 질의, 후보 작품 1건의 줄거리·특징·근거 문장. 호출은 작품 1건당 1회(병렬).
- 출력(Structured): `유사점[]`, `차이점[]`, `근거 문장 인용[]`. 사용자 노출은 로그라인·유사점·차이점만, 인용은 내부 검증 전용 (D-027).
- 검증: 인용이 입력 텍스트에 존재하는지 자동 확인. 실패 시 문장 제거 또는 재생성.
- 스포일러: 프롬프트에서 결말·반전 언급 금지, 누출률 측정(로그라인 포함) (D-015, D-027).
- 출처 표기: 사용한 소스와 라이선스를 결과에 표시 (D-004/005).

## 6. 범위 외
Knowledge Graph, GraphRAG, Agentic RAG, 사용자 의도 기반 동적 전략, 프레임워크(LangChain/LlamaIndex) 비교는 3개월 이후. 프레임워크는 직접 구현을 이해한 뒤 비교 대상으로만 도입 (D-020).
