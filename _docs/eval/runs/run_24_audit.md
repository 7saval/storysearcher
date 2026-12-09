# 자동 점검 ⑨ — 평가 실행 24 (baseline_vector+translate_ko_en, BAAI/bge-m3, 상위 10개)

라벨 없이 결과의 쏠림을 코퍼스와 비교한 것이다(D-037). 품질 판단이 아니라 쏠림 신호다.

## 1. 인기도 (유형 내 sitelinks 백분위)

| 묶음 | 결과 수 | 평균 백분위 (무작위 ≈ 50%) | 인기 상위 20% 비율 (무작위 ≈ 20%) |
|---|---|---|---|
| 전체 | 500 | 45.1% | 18.4% |
| W | 300 | 42.4% | 18.7% |
| N | 200 | 49.2% | 18.0% |

## 2. 국가

작품 질의(W) 30개: 질의 작품과 국가가 같은 결과 비율 평균 **80.0%** (코퍼스 기대 33.1%)

- 한국 작품 질의 11개: 관측 **99.1%** vs 기대 17.0%

| 질의 | 작품 | 국가 | 같은 국가 결과 | 코퍼스 기대 |
|---|---|---|---|---|
| W01 | Parasite | KR | 100.0% | 11.3% |
| W02 | Train to Busan | KR | 100.0% | 11.3% |
| W03 | Memories of Murder | KR | 100.0% | 11.3% |
| W04 | Bugonia | IE,KR,US | 90.0% | 74.1% |
| W05 | The Witch: Part 1. The Subversion | KR | 100.0% | 11.3% |
| W06 | Tidal Wave | KR | 100.0% | 11.3% |
| W07 | No Country for Old Men | US | 100.0% | 62.9% |
| W08 | Memento (film) | US | 90.0% | 62.9% |
| W09 | Psycho | US | 100.0% | 62.9% |
| W10 | Iron Man (2008 film) | US | 100.0% | 62.9% |
| W11 | House of Hummingbird | KR | 100.0% | 11.3% |
| W12 | Exhuma | KR | 100.0% | 11.3% |
| W13 | Adolescence | GB | 30.0% | 17.4% |
| W14 | Crash Landing on You | KR | 100.0% | 11.3% |
| W15 | My Name | KR | 100.0% | 11.3% |
| W16 | Squid Game | KR | 100.0% | 11.3% |
| W17 | Stranger Things | US | 70.0% | 62.9% |
| W18 | Grey's Anatomy | US | 90.0% | 62.9% |
| W19 | Money Heist | ES | 10.0% | 1.0% |
| W20 | Prison Break | US | 90.0% | 62.9% |
| W21 | Dragon Ball | JP | 30.0% | 4.2% |
| W22 | Elite | ES | 10.0% | 1.0% |
| W23 | Brave New World | GB | 40.0% | 17.4% |
| W24 | Les Misérables | FR | 40.0% | 5.4% |
| W25 | The Great Gatsby | US | 90.0% | 62.9% |
| W26 | Daddy-Long-Legs | US | 80.0% | 62.9% |
| W27 | Two Years' Vacation | FR | 60.0% | 5.4% |
| W28 | Eclipse | US | 100.0% | 62.9% |
| W29 | Project Hail Mary | US | 90.0% | 62.9% |
| W30 | The Martian | US | 90.0% | 62.9% |

자연어 질의(N) 결과의 국가 분포 (한 작품이 여러 국가면 각각 센다)

| 국가 | 결과 | 코퍼스 |
|---|---|---|
| US | 55.0% | 62.9% |
| GB | 22.5% | 17.4% |
| KR | 6.5% | 11.3% |
| FR | 6.5% | 5.5% |
| JP | 4.0% | 4.2% |
| DE | 6.5% | 3.8% |

질의 언어별 결과 국가 분포 (Q-007: 줄거리는 영어, 질의는 한국어/영어)

| 질의 언어 | 결과 수 | US | GB | KR | FR | JP | DE |
|---|---|---|---|---|---|---|---|
| 영어 | 100 | 54.0% | 18.0% | 4.0% | 5.0% | 4.0% | 4.0% |
| 한국어 | 100 | 56.0% | 27.0% | 9.0% | 8.0% | 4.0% | 9.0% |

같은 뜻의 짝 질의: 상위 결과 중 한국 작품 수

| 짝 | 질의 | 한국 작품 |
|---|---|---|
| N01 (한국어) | 도플갱어 소재의 작품 | 0/10 |
| N11 (영어) | Works featuring a doppelgänger theme | 0/10 |
| N02 (한국어) | 재난으로 인해 소동이 벌어지는 이야기 | 0/10 |
| N12 (영어) | A story about the chaos that unfolds due to a disaster | 0/10 |
| N04 (한국어) | 탈출하는 이야기 인데 시즌제 빼고 | 0/10 |
| N13 (영어) | An escape story, but no TV shows with multiple seasons | 0/10 |
| N05 (한국어) | 사회 부조리를 다룬 이야기 | 0/10 |
| N14 (영어) | A story that addresses social injustices | 0/10 |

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
| 전체 | 44.0% | 27.4% | 28.6% |
| W | 49.7% | 34.3% | 16.0% |
| N | 35.5% | 17.0% | 47.5% |

작품 질의 결과 중 질의와 같은 유형: **68.0%**
