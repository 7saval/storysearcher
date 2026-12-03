> ⚠️ **대체됨 (2026-12-03, D-042)**: N13 문장 수정 전의 실행이다. Baseline은 실행 13(`run_13_audit.md`). N13 외 49개 질의의 결과는 두 실행이 같다.

# 자동 점검 ⑨ — 평가 실행 4 (baseline_vector, text-embedding-3-small, 상위 10개)

라벨 없이 결과의 쏠림을 코퍼스와 비교한 것이다(D-037). 품질 판단이 아니라 쏠림 신호다.

## 1. 인기도 (유형 내 sitelinks 백분위)

| 묶음 | 결과 수 | 평균 백분위 (무작위 ≈ 50%) | 인기 상위 20% 비율 (무작위 ≈ 20%) |
|---|---|---|---|
| 전체 | 500 | 38.5% | 16.0% |
| W | 300 | 43.6% | 20.3% |
| N | 200 | 31.0% | 9.5% |

## 2. 국가

작품 질의(W) 30개: 질의 작품과 국가가 같은 결과 비율 평균 **82.7%** (코퍼스 기대 33.1%)

- 한국 작품 질의 11개: 관측 **97.3%** vs 기대 17.0%

| 질의 | 작품 | 국가 | 같은 국가 결과 | 코퍼스 기대 |
|---|---|---|---|---|
| W01 | Parasite | KR | 100.0% | 11.3% |
| W02 | Train to Busan | KR | 90.0% | 11.3% |
| W03 | Memories of Murder | KR | 100.0% | 11.3% |
| W04 | Bugonia | IE,KR,US | 90.0% | 74.1% |
| W05 | The Witch: Part 1. The Subversion | KR | 100.0% | 11.3% |
| W06 | Tidal Wave | KR | 100.0% | 11.3% |
| W07 | No Country for Old Men | US | 80.0% | 62.9% |
| W08 | Memento (film) | US | 100.0% | 62.9% |
| W09 | Psycho | US | 100.0% | 62.9% |
| W10 | Iron Man (2008 film) | US | 100.0% | 62.9% |
| W11 | House of Hummingbird | KR | 100.0% | 11.3% |
| W12 | Exhuma | KR | 90.0% | 11.3% |
| W13 | Adolescence | GB | 60.0% | 17.4% |
| W14 | Crash Landing on You | KR | 100.0% | 11.3% |
| W15 | My Name | KR | 100.0% | 11.3% |
| W16 | Squid Game | KR | 100.0% | 11.3% |
| W17 | Stranger Things | US | 90.0% | 62.9% |
| W18 | Grey's Anatomy | US | 100.0% | 62.9% |
| W19 | Money Heist | ES | 0.0% | 1.0% |
| W20 | Prison Break | US | 100.0% | 62.9% |
| W21 | Dragon Ball | JP | 80.0% | 4.2% |
| W22 | Elite | ES | 10.0% | 1.0% |
| W23 | Brave New World | GB | 40.0% | 17.4% |
| W24 | Les Misérables | FR | 80.0% | 5.4% |
| W25 | The Great Gatsby | US | 100.0% | 62.9% |
| W26 | Daddy-Long-Legs | US | 50.0% | 62.9% |
| W27 | Two Years' Vacation | FR | 40.0% | 5.4% |
| W28 | Eclipse | US | 100.0% | 62.9% |
| W29 | Project Hail Mary | US | 80.0% | 62.9% |
| W30 | The Martian | US | 100.0% | 62.9% |

자연어 질의(N) 결과의 국가 분포 (한 작품이 여러 국가면 각각 센다)

| 국가 | 결과 | 코퍼스 |
|---|---|---|
| US | 34.5% | 62.9% |
| GB | 7.5% | 17.4% |
| KR | 50.5% | 11.3% |
| FR | 2.0% | 5.5% |
| JP | 4.5% | 4.2% |
| DE | 3.0% | 3.8% |

질의 언어별 결과 국가 분포 (Q-007: 줄거리는 영어, 질의는 한국어/영어)

| 질의 언어 | 결과 수 | US | GB | KR | FR | JP | DE |
|---|---|---|---|---|---|---|---|
| 영어 | 100 | 57.0% | 12.0% | 22.0% | 4.0% | 4.0% | 5.0% |
| 한국어 | 100 | 12.0% | 3.0% | 79.0% | 0.0% | 5.0% | 1.0% |

같은 뜻의 짝 질의: 상위 결과 중 한국 작품 수

| 짝 | 질의 | 한국 작품 |
|---|---|---|
| N01 (한국어) | 도플갱어 소재의 작품 | 10/10 |
| N11 (영어) | Works featuring a doppelgänger theme | 0/10 |
| N02 (한국어) | 재난으로 인해 소동이 벌어지는 이야기 | 10/10 |
| N12 (영어) | A story about the chaos that unfolds due to a disaster | 4/10 |
| N04 (한국어) | 탈출하는 이야기 인데 시즌제 빼고 | 10/10 |
| N13 (영어) | An escape story, but not a TV series | 1/10 |
| N05 (한국어) | 사회 부조리를 다룬 이야기 | 8/10 |
| N14 (영어) | A story that addresses social injustices | 4/10 |

## 3. 각색 (제목 기반 근사, D-034)

작품 질의 30개 중 **5개**에서 같은 제목 계열 작품이 결과에 나왔다(합계 5편). 제목이 다른 각색은 잡히지 않는다.

- W19 Money Heist: 1위 Money Heist: Korea - Joint Economic Area(드라마)
- W24 Les Misérables: 1위 Les Misérables(영화)
- W25 The Great Gatsby: 1위 The Great Gatsby(영화)
- W29 Project Hail Mary: 1위 Project Hail Mary(영화)
- W30 The Martian: 1위 The Martian (film)(영화)

## 4. 유형

| 묶음 | 영화 | 드라마 | 소설 |
|---|---|---|---|
| 코퍼스 | 50.0% | 25.0% | 25.0% |
| 전체 | 55.6% | 26.0% | 18.4% |
| W | 51.7% | 29.3% | 19.0% |
| N | 61.5% | 21.0% | 17.5% |

작품 질의 결과 중 질의와 같은 유형: **66.7%**
