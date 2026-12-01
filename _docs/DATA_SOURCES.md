# 데이터 소스 조사 (DATA_SOURCES)

> 조사일: 2026-11-27 / 방법: 서브에이전트가 공식 페이지를 WebFetch로 읽음(일부는 도구 요약 포함).
> **표기**: `확인` = 페이지에서 읽음, `요약` = 도구 요약 기반(원문 대조 필요), `미확인` = 읽지 못함. 법적 판단이 아님. 최종 사용 전 약관 원문 재확인 필요.
> 소스별 라이선스 태그는 `DATA_LICENSES.md`(작성 예정)로 분리 관리.

## 1. 영화·드라마

| 소스 | 요점 | 상태 |
|---|---|---|
| TMDB | 6개월 초과 캐시 금지, AI/ML 학습·검증·LLM 연동 약관 명시(상업 분류), 한국어 overview 품질 미확인 | 확인 |
| KOBIS | 결과 복제·저장 제한(약관 제6조 2항), 줄거리 필드 미확인 | 확인 |
| Wikipedia Plot | CC BY-SA 4.0, 영문 MoS 기준 400~700단어, 스포일러 포함. 한국어판 커버리지 미확인 | 확인/미확인 |
| Wikidata | CC0, 줄거리 없음. 식별자·관계용 | 확인 |
| 나무위키 | CC BY-NC-SA 2.0 KR(요약). `/Policy` 본문(사용자 제공)에는 수집·AI 조항 없음. robots.txt는 `/w/` 허용 | 요약/확인 |

## 2. 도서 — 해외

| 소스 | 요점 | 상태 |
|---|---|---|
| CMU Book Summary | 원본 사이트(cs.cmu.edu)는 도구에서 DNS 오류로 **읽지 못함**. Hugging Face 미러: 16,559행, 필드 `title/author/pub_year/summary`, 영어, parquet 26.3MB, 라이선스 표기 "cc"(세부 미확인), README 비어 있음. 사용자 제공 정보는 CC BY-SA(원문 미확인). 원본이 Wikipedia 유래라는 점은 미검증(추정) | HF 확인 / 원본 미확인 |
| UCSD Goodreads | "academic use only. Please do not redistribute them or use for commercial purposes." 2017년 말 수집. 책 2,360,655권. 필드(description, similar_books 등) 미확인 | 확인 |
| Google Books | 캐시 헤더 이상 보관·재배포 제한(ToS §5(e)), AI/ML 조항 미명시, 한국어 description 품질 미확인 | 확인 |
| Open Library | 대량 수집은 월별 덤프 권장, 식별 시 3 req/s, 데이터 라이선스·한국어 줄거리 미확인 | 확인 |

## 3. 도서 — 국내

| 소스 | 요점 | 상태 |
|---|---|---|
| 알라딘 | TTB API 문서 못 찾음. 약관(요약)에 저장·AI 조항 없음, 영리 이용 제한 조항 있음 | 요약 |
| 네이버 책 검색 | 도구에서 developers.naver.com 접근 차단. 전부 미확인 | 미확인 |
| 카카오 책 검색 | `contents`="도서 소개"(예시가 문장 중간에서 끊김, 길이 제한 설명 없음). 쿼터: 월 3,000,000건, 책 검색 일 30,000건. 저장·AI 조항 미확인 | 확인 |
| 국립중앙도서관 ISBN API | `BOOK_INTRODUCTION`(책소개), `BOOK_SUMMARY`(서평) 필드. 회원 가입·키 발급·담당자 승인 필요. 저장·AI·한도 미확인. **12-01 실측: 10권 중 줄거리로 쓸 만한 150어절 이상 0권**(대부분 비어 있고, 채워진 것은 오디오북 홍보 문구·차례·본문 발췌). 서사 소스로 부적합 (D-028 점검, `poc/DATA_SOURCE_POC.md` §6.3) | 확인(실측)/미확인(약관) |

## 4. 원문 소스

| 소스 | 요점 | 상태 |
|---|---|---|
| Project Gutenberg | 정책 페이지 503 | 미확인 |
| Gutendex | JSON API, 페이지당 32건. 라이선스·한도 미확인 | 확인 |
| Standard Ebooks | CC0 표기. 대량 다운로드는 후원 회원 혜택 문구 | 확인 |
| Wikisource | CC BY-SA 4.0(요약) | 요약 |
| 공유마당 | 개별 저작물 CCL·공공누리 기준. 대량 다운로드 신청 메뉴 있음(절차 미확인). 약관 제17조③: 서비스 자료의 상업적 사용 금지 | 확인 |

## 5. 서사 분석 사이트 (수집 대상 아님)

| 소스 | 요점 | 상태 |
|---|---|---|
| TV Tropes | robots.txt에 `Content-Signal: search=yes,ai-train=no`, GPTBot/ClaudeBot/CCBot 등 차단, EU 지침 Art.4 권리 유보. ToU는 403으로 미확인 | 확인/미확인 |
| SparkNotes / SuperSummary / LitCharts | ToU 본문 미확인(403/429/다른 호스트) | 미확인 |

## 6. 잠정 평가 (Q-004 반영 전, 확정 아님)
- 책 소개문(출판사 소개 성격)은 줄거리가 아닐 가능성이 높음 → Phase 0에서 검증할 가설.
- TV Tropes 등 서사 분석 사이트는 자동 수집 대상에서 제외하고 분류 체계 참고용으로만 사용.
- 원문 기반 서사 분석(Phase 4 원안)은 120시간 범위 밖(D-006).
