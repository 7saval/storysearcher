# 작품 기반 질의 후보 (D-037)

> 2026-12-01 생성. 최종 코퍼스 2,000편에서 유형별 선정 점수(D-032) 상·중·하 구간에 고르게 뽑았다.
> 여기서 영화 12 / 드라마 10 / 소설 8편을 고른다. **줄거리를 잘 알아서 유사작을 판단할 수 있는 작품**을 고르는 것이 가장 중요하다(라벨링을 직접 하므로).
> 목록에 없는 작품도 코퍼스 안에 있으면 바꿔 넣을 수 있다.
> 드라마의 **회차 요약만** 작품은 D-036에서 회차 요약 앞부분을 잘라 쓰는 대상이다. 몇 편 넣어야 그 위험을 평가할 수 있다(2~3편 추천).
>
> ⚠️ `The Winds of Winter`(소설 중 구간)는 미출간 소설이라 **코퍼스에서 제외했다**(D-038, 12-01). 고르지 말 것. 빈자리에는 『The Pale Horse』가 들어왔다.
> 전체 코퍼스 목록은 `uv run storysearcher corpus-export` → `data/exports/corpus.csv`(엑셀)에서 본다.

## 영화 (코퍼스 1000편, 후보 24편)

| 구간 | 순위 | 제목 | 한국어 제목 | 연도 | 국가 | 텍스트(단어) |
|---|---|---|---|---|---|---|
| 상 | 2 | Parasite | 기생충 | 2019 | KR | 줄거리 689 |
| 상 | 35 | The Avengers (2012 film) | 어벤져스 | 2012 | US | 줄거리 496 |
| 상 | 101 | Taxi Driver | 택시 드라이버 | 1976 | US | 줄거리 694 |
| 상 | 132 | Seven Samurai | 7인의 사무라이 | 1954 | JP | 줄거리 691 |
| 상 | 170 | Doctor Strange (2016 film) | 닥터 스트레인지 | 2016 | US | 줄거리 610 |
| 상 | 232 | The Mummy (1999 film) | 미이라 | 1999 | US | 줄거리 591 |
| 상 | 273 | Train to Busan | 부산행 | 2016 | KR | 줄거리 741 |
| 상 | 298 | Captain Marvel (film) | 캡틴 마블 | 2019 | US | 줄거리 547 |
| 중 | 366 | Monty Python's Life of Brian | 라이프 오브 브라이언 | 1979 | GB | 줄거리 687 |
| 중 | 434 | Deadpool 2 | 데드풀 2 | 2018 | US | 줄거리 646 |
| 중 | 478 | Nausicaä of the Valley of the Wind | 바람계곡의 나우시카 | 1984 | JP | 줄거리 623 |
| 중 | 479 | Memories of Murder | 살인의 추억 | 2003 | KR | 줄거리 572 |
| 중 | 502 | Kramer vs. Kramer | 크레이머 대 크레이머 | 1979 | US | 줄거리 552 |
| 중 | 569 | The Princess Bride | 프린세스 브라이드 | 1987 | AU,US | 줄거리 655 |
| 중 | 589 | Bugonia | 부고니아 | 2025 | IE,KR,US | 줄거리 656 |
| 중 | 633 | The Fast and the Furious: Tokyo Drift | 패스트 & 퓨리어스: 도쿄 드리프트 | 2006 | DE,JP,US | 줄거리 567 |
| 하 | 683 | Angels & Demons (film) | 천사와 악마 | 2009 | IT,US | 줄거리 712 |
| 하 | 723 | Tootsie | 투씨 | 1982 | US | 줄거리 462 |
| 하 | 761 | The Conversation | 컨버세이션 | 1974 | US | 줄거리 466 |
| 하 | 783 | The Hunt | 더 헌트 | 2012 | DK,SE | 줄거리 728 |
| 하 | 804 | Good Morning, Vietnam | 굿모닝 베트남 | 1987 | US | 줄거리 752 |
| 하 | 843 | Elysium (film) | 엘리시움 | 2013 | US | 줄거리 692 |
| 하 | 895 | The Witch: Part 1. The Subversion | 마녀 | 2018 | KR | 줄거리 539 |
| 하 | 965 | Tidal Wave | 해운대 | 2009 | KR | 줄거리 779 |

## 드라마 (코퍼스 500편, 후보 21편)

| 구간 | 순위 | 제목 | 한국어 제목 | 연도 | 국가 | 텍스트(단어) |
|---|---|---|---|---|---|---|
| 상 | 6 | Squid Game | 오징어 게임 | 2021 | KR | 줄거리 377 (+회차 3996) |
| 상 | 21 | Heroes | 히어로즈 | 2006 | US | 줄거리 901 (+회차 5040) |
| 상 | 62 | Dark | 다크 | 2017 | DE | 줄거리 288 (+회차 6432) |
| 상 | 64 | Bones | 본즈 | 2005 | US | 줄거리 339 (+회차 15504) |
| 상 | 104 | Adolescence | 소년의 시간 | 2025 | GB | **회차 요약만** 894 |
| 상 | 128 | Crash Landing on You | 사랑의 불시착 | 2019 | KR | **회차 요약만** 1914 |
| 상 | 147 | Six Feet Under | 식스 핏 언더 | 2001 | US | **회차 요약만** 7437 |
| 중 | 188 | Grimm | 그림 형제 | 2011 | US | 줄거리 214 (+회차 12809) |
| 중 | 223 | Descendants of the Sun | 태양의 후예 | 2016 | KR | **회차 요약만** 1700 |
| 중 | 226 | Dawson's Creek | 도슨의 청춘일기 | 1998 | US | 줄거리 1025 (+회차 19342) |
| 중 | 264 | Derry Girls |  | 2018 | GB | **회차 요약만** 3483 |
| 중 | 296 | Puella Magi Madoka Magica | 마법소녀 마도카☆마기카 | 2011 | JP | 줄거리 513 |
| 중 | 307 | The Golden Girls | 더 골든 걸스 | 1985 | US | 줄거리 330 (+회차 14061) |
| 중 | 328 | Snowdrop | 설강화 : snowdrop | 2021 | KR | **회차 요약만** 1476 |
| 하 | 343 | The Defenders | 마블 디펜더스 | 2017 | US | **회차 요약만** 1433 |
| 하 | 358 | Taboo | 타부 | 2017 | GB | **회차 요약만** 1058 |
| 하 | 376 | The Middle | 헤크 패밀리 | 2009 | US | 줄거리 196 (+회차 14606) |
| 하 | 392 | Legacies | 레거시스 | 2018 | US | **회차 요약만** 13213 |
| 하 | 425 | My Name | 마이 네임 | 2021 | KR | **회차 요약만** 994 |
| 하 | 443 | Inspector Rex |  | 1994 | AT,DE,IT | 줄거리 253 |
| 하 | 483 | Moon Embracing the Sun | 해를 품은 달 | 2012 | KR | 줄거리 409 |

## 소설 (코퍼스 500편, 후보 18편)

| 구간 | 순위 | 제목 | 한국어 제목 | 연도 | 국가 | 텍스트(단어) |
|---|---|---|---|---|---|---|
| 상 | 16 | The Great Gatsby | 위대한 개츠비 | 1925 | US | 줄거리 698 |
| 상 | 47 | Harry Potter and the Deathly Hallows | 해리 포터와 죽음의 성물 |  | GB | 줄거리 738 |
| 상 | 81 | Harry Potter and the Prisoner of Azkaban | 해리 포터와 아즈카반의 죄수 | 1999 | GB | 줄거리 513 |
| 상 | 96 | Eugene Onegin | 예브게니 오네긴 | 1825 | RU | 줄거리 568 |
| 상 | 113 | The Secret Garden | 비밀의 화원 | 1912 |  | 줄거리 718 |
| 상 | 150 | 11/22/63 |  | 2011 | US | 줄거리 643 |
| 중 | 183 | The Winds of Winter |  |  | US | 줄거리 259 |
| 중 | 214 | The Good Soldier Švejk | 훌륭한 병사 슈베이크 | 1921 |  | 줄거리 419 |
| 중 | 246 | The Silver Chair | 은의자 | 1953 | GB | 줄거리 1155 |
| 중 | 267 | The Shadow of the Wind | 바람의 그림자 | 2001 | ES | 줄거리 812 |
| 중 | 275 | 2001: A Space Odyssey |  | 1968 | GB | 줄거리 755 |
| 중 | 311 | American Gods | 신들의 전쟁 | 2001 | GB | 줄거리 1275 |
| 하 | 354 | The Dead Zone | 죽음의 지대 | 1979 | US | 줄거리 743 |
| 하 | 380 | A Wild Sheep Chase | 양을 쫓는 모험 | 1982 | JP | 줄거리 1072 |
| 하 | 398 | Ready Player One | 레디 플레이어 원 | 2011 | US | 줄거리 1439 |
| 하 | 430 | Appointment with Death | 죽음과의 약속 | 1938 | GB | 줄거리 629 |
| 하 | 458 | The Day of the Triffids | 트리피드의 날 | 1951 | GB | 줄거리 781 |
| 하 | 486 | A Pocket Full of Rye |  | 1953 | GB | 줄거리 689 |
