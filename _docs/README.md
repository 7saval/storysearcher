# StorySearcher 기획 문서

> 상태: ✅ **기획·설계 확정 (2026-11-27, 사용자 최종 확인)**. 다음 단계는 Phase 0(데이터 PoC). 확정 이후 변경은 DECISIONS에 새 ID로 기록한다.
> 마지막 갱신: 2026-11-27

AI 기반 서사 검색 엔진. 줄거리의 의미적 유사성으로 영화·드라마·도서를 매체 경계 없이 찾는다. 개인 프로젝트, 3개월(주 10시간, 약 120시간), 학습 우선(D-001).

## 읽는 순서
1. [PRD.md](PRD.md) — 무엇을, 왜, 어디까지
2. [DECISIONS.md](DECISIONS.md) — 확정 결정 D-001~D-025와 근거 (모든 문서의 기준)
3. [ROADMAP.md](ROADMAP.md) — Phase 0~4 시간 배분·게이트·축소 순서
4. [ARCHITECTURE.md](ARCHITECTURE.md) → [DATA_PIPELINE.md](DATA_PIPELINE.md) → [DATA_MODEL.md](DATA_MODEL.md)
5. [AI_SEARCH.md](AI_SEARCH.md) → [EVALUATION.md](EVALUATION.md)
6. [API_SPEC.md](API_SPEC.md)
7. [LEARNING_PLAN.md](LEARNING_PLAN.md)
8. [DATA_SOURCES.md](DATA_SOURCES.md), [DATA_LICENSES.md](DATA_LICENSES.md) — 데이터 소스 조사와 라이선스 태그
9. [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md) — 미결·미확인
10. [MOBILE_SPEC.md](MOBILE_SPEC.md) — 범위 외(다음 사이클), 골격만

## 표기 규칙
- ✅ 확정(DECISIONS에 ID 있음) / 🔍 검토 중 / 미확인 = 읽거나 검증하지 못함
- 공식 자료 기반 사실은 출처와 조사일을 병기. 법적 판단 아님.
- 문서에 API Key 등 민감 정보를 기록하지 않는다.

## 일관성 검토 결과 (2026-11-27)
- 결정 간 충돌은 없다. 긴장 관계 두 건은 해소 규칙을 두었다.
  - D-006(120h) ↔ D-007(도서 포함): Phase 0 실측 후 코퍼스 규모 조정, 도서는 영문 소설 우선(D-009).
  - D-004(영어 코어) ↔ 국내 도서: 국내 도서는 PoC 후 확장 여부 결정(D-009).
- 수치(시간 배분 115h+예비 5h, 비용 상한 약 $35)는 모두 **추정**이며 Phase 0·2 실측 후 재협의(D-024).
- 미확인 소스 약관은 OPEN_QUESTIONS에 담당 Phase와 함께 남김.
