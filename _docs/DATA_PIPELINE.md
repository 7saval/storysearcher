# DATA_PIPELINE

> ✅ 소스 전략은 D-004, D-009, D-010, D-011. 🔍 표시 항목은 Phase 0 결과로 확정.
> 소스 조사 상세: [DATA_SOURCES.md](DATA_SOURCES.md), 라이선스: [DATA_LICENSES.md](DATA_LICENSES.md)

## 1. 소스 역할
| 소스 | 역할 | 상태 |
|---|---|---|
| Wikipedia Plot (영문) | 영화·드라마·영문 소설 줄거리 코어(드라마는 회차 요약 포함) | ✅ 코어 (D-004, D-026, D-029) |
| Wikidata | 작품 식별자, 원작·각색·시리즈 관계, 다국어 라벨(한국어 제목) | ✅ |
| CMU Book Summary | 영문 소설 줄거리 후보였으나 미사용(라이선스 미확인) | ⛔ (D-029) |
| TMDB | 메타데이터(포스터·연도 등) 보강, 6개월 캐시 제한 준수 | 🔍 Phase 0에서 필요성 판단 |
| 나무위키 | 비공개 모드 전용 보조 소스, Phase 0 비교 실험 | 🔍 (D-004) |
| 국내 도서 API(도서관 정보나루) | 책 소개 vs 줄거리 비교 PoC 10권 완료. MVP 코퍼스에서 제외 | ✅ (D-009, D-028) |
| UCSD Goodreads | 비공개 약한 정답(선택) | 선택 (D-010) |
| TV Tropes 외 서사 분석 사이트 | 자동 수집 제외, 수동 참고만 | ⛔ (D-010) |
| 원문(Gutenberg 등) | 3개월 이후 | ⛔ (D-010) |

## 2. 처리 흐름

```mermaid
stateDiagram-v2
  [*] --> discovered: 작품 후보 식별
  discovered --> fetched: 소스 수집·원본 저장
  fetched --> normalized: 정규화·중복 제거·ID 매칭
  normalized --> insufficient: 줄거리 길이·품질 미달
  normalized --> eligible: 기준 통과(150단어 이상)
  eligible --> featured: 특징 추출(Phase 3)
  eligible --> embedded: 임베딩(Phase 2)
  embedded --> searchable
  featured --> searchable
  fetched --> failed
  failed --> fetched: 재시도
  insufficient --> [*]: 정보 부족 명시, 검색 제외 또는 낮은 신뢰
```

## 3. 단계별 규칙
1. **수집**: 소스별 속도 제한, User-Agent 식별, 원본(`raw_payload`)·URL·수집 시각·라이선스 태그 저장. 나무위키는 `/w/` 문서만, 낮은 속도, 로컬 캐시.
2. **정규화**: 제목·연도·유형 정규화, Wikidata QID·IMDb/TMDB ID로 동일 작품 매칭, 원문 텍스트 정제(위키 마크업 제거, 섹션 분리).
3. **중복 제거**: 작품 단위. 시즌·에피소드는 시리즈 1건으로 병합, 판본은 대표 1건. (D-014)
4. **품질 판정**: 줄거리 150단어 미만은 `insufficient`. 추측으로 채우지 않는다. (D-011, D-019)
5. **변경 감지**: `text_hash` 변경 시 하위 산출물(특징, 임베딩)을 stale 처리하고 재색인.
6. **TMDB 데이터**: 6개월 초과 캐시 금지를 위해 `expires_at`을 두고 만료 시 삭제·재수집.

## 4. Phase 0 PoC (D-011)
- 샘플 100편: 영화 40, 드라마 30, 영문 소설 20, 국내 도서 10. 대중·마이너 혼합, 한국 작품 30% 이상.
- 측정: 소스별 줄거리 확보율, 평균 길이, 매칭 성공률, 나무위키 vs Wikipedia, 책 소개 vs 줄거리 검색 품질.
- 통과 기준(잠정): 영화·드라마, 영문 소설 각각 확보율 70% 이상(150단어 이상). 미달 시 코퍼스 범위·소스 전략 재논의. 시간 상한 12h.
- 산출물: `DATA_SOURCE_POC.md`(결과 기록, Phase 0 종료 시 작성)
