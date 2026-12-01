# DATA_LICENSES

> 조사일 2026-11-27. 서브에이전트가 공식 페이지를 읽은 결과이며 **법적 판단이 아니다**. 공개 배포(D-005 (c)) 전에 원문 재확인 필수. 상세 근거는 [DATA_SOURCES.md](DATA_SOURCES.md).
> `license_tag`는 `content_sources.license_tag`에 저장하고, 공개 모드에서 `NC` 계열·미확인 소스를 자동 제외한다. (D-004)

| 소스 | license_tag(안) | 저장·캐시 | AI/임베딩 | 비고 |
|---|---|---|---|---|
| Wikipedia Plot | `CC-BY-SA-4.0` | 기간 제한 없음 | 명시 조항 없음(해석은 법무 확인 필요) | 출처 표기 + 동일조건 공유 |
| Wikidata | `CC0` | 제한 없음 | 제한 없음 | 줄거리 없음 |
| CMU Book Summary | `미확인(cc)` | 원본 확인 필요 | 미확인 | HF 미러는 "cc"만 표시, 사용자 제공 정보는 CC BY-SA |
| TMDB | `TMDB-ToU` | 6개월 초과 캐시 금지 | 약관에 AI/ML 학습·검증, LLM 연동이 상업적 사용으로 명시 | 비공개 개인 학습용으로 제한, 상업 이용은 별도 계약 |
| KOBIS | `KOBIS-ToU` | 복제·저장 제한 | 명시 없음 | 사실상 코어 제외 |
| 나무위키 | `CC-BY-NC-SA-2.0-KR` | 약관 본문(자동 수집 조항) 미확인 | 미확인 | NC: 공개·수익 서비스 부적합. 비공개 모드 전용 |
| Google Books / Open Library | `미확인` | 캐시 헤더 준수 / 덤프 권장 | 미명시 | 도서 PoC 이후 판단 |
| 국내 도서 API(카카오·알라딘·네이버·NL) | `미확인` | 미확인 | 미확인 | PoC 전 약관 원문 확인 |
| UCSD Goodreads | `Academic-Only` | 재배포 금지 | 상업 금지 | 비공개 약한 정답만 |
| IMDb 비상업 데이터셋(title.ratings) | `IMDb-NonCommercial` | 로컬 사본 허용 | 미명시 | 개인·비상업 용도. 선정 신호로만 사용, 화면 노출 안 함 (D-032) |
| Wikimedia Pageviews | `공개 데이터` | 제한 없음 | — | 조회수. 선정 신호 (D-032) |
| 왓챠피디아 | `Excluded` | — | 사이트 고지: 크롤링·AI학습·데이터 수집 금지 | 수집 제외 (2026-12-01 확인) |
| 로튼토마토(사이트) | `Excluded` | — | Fandango 약관 §10: 자동 수집·AI 개발 목적 이용 금지 | 직접 수집 제외. Wikidata P444 수록값(CC0)만 선정 신호로 사용 (D-032) |
| TV Tropes | `Excluded` | — | robots `ai-train=no` | 수집 제외 |
| SparkNotes 등 | `Excluded` | — | 약관 미확인 | 수집 제외 |

## 공통 규칙
- 출처 표기: 결과 화면/응답에 소스명·URL·라이선스를 포함.
- 파생 데이터(임베딩, 추출 특징, 설명)는 원본의 `license_tag`를 상속한다. 서로 호환되지 않는 라이선스(CC BY-SA ↔ CC BY-NC-SA)를 섞은 파생 데이터셋을 만들지 않는다.
- 이미지(포스터·표지): 3개월 내 사용하지 않는다. 사용 조건은 앱 사이클에서 확인.
