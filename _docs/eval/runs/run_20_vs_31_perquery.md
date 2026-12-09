# 실행 20 vs 31 질의별 nDCG@10 (각색 제외, 2026-12-09)

- 20 = 작품 단위 벡터 + 번역(기준선, D-043), 31 = 조각 500/50 최고점 조각 + 번역(D-049). 모델은 둘 다 text-embedding-3-small. 라벨: labels_v1.csv 1,186행(실행 31 풀링 151행 포함).
- 이긴 질의 수(부호 검정, 동점 제외): N 31 우세 10 / 20 우세 7 / 동점 3 (p≈0.63), W 31 우세 11 / 20 우세 18 / 동점 1 (p≈0.27).
- 상위 10개 중 두 실행이 겹치는 작품 평균 6.5편.

| 질의 | 질의문 | 실행20 | 실행31 | 31-20 |
|---|---|---|---|---|
| N01 | 도플갱어 소재의 작품 | 0.645 | 0.290 | -0.356 |
| N02 | 재난으로 인해 소동이 벌어지는 이야기 | 1.000 | 0.905 | -0.095 |
| N03 | 여러 인물들이 주인공으로 나오는 떼주물 | 0.355 | 0.383 | +0.028 |
| N04 | 탈출하는 이야기 인데 시즌제 빼고 | 0.377 | 0.324 | -0.053 |
| N05 | 사회 부조리를 다룬 이야기 | 0.821 | 0.943 | +0.122 |
| N06 | 사람이 많이 죽는 이야기인데 의학물 빼고 | 0.565 | 0.477 | -0.088 |
| N07 | 괴물이 나오는 작품 | 1.000 | 1.000 | +0.000 |
| N08 | 한 남자가 사랑하는 여자를 만나기 위해 매일 파티를 여는 이야기 | 0.422 | 0.449 | +0.027 |
| N09 | 기억상실증에 걸린 사람이 사건을 기억하기 위해 몸에 타투를 새기는 이 | 0.658 | 0.753 | +0.095 |
| N10 | 청소년이 주인공인 이야기인데 판타지 장르 빼고 | 0.567 | 0.576 | +0.009 |
| N11 | Works featuring a doppelgänger theme | 0.447 | 0.377 | -0.070 |
| N12 | A story about the chaos that unfolds d | 0.972 | 1.000 | +0.028 |
| N13 | An escape story, but no TV shows with  | 0.184 | 0.195 | +0.011 |
| N14 | A story that addresses social injustic | 1.000 | 1.000 | +0.000 |
| N15 | A work set in a dystopian world of the | 1.000 | 0.968 | -0.032 |
| N16 | A story about a murder taking place at | 0.700 | 0.738 | +0.038 |
| N17 | A story featuring a mentally deranged  | 0.977 | 1.000 | +0.023 |
| N18 | Superhero genre | 1.000 | 1.000 | +0.000 |
| N19 | The characters exchange letters. | 0.898 | 0.958 | +0.059 |
| N20 | A work with a female protagonist | 1.000 | 0.827 | -0.173 |
| W01 | Parasite | 0.410 | 0.245 | -0.164 |
| W02 | Train to Busan | 0.998 | 0.881 | -0.117 |
| W03 | Memories of Murder | 0.721 | 0.790 | +0.069 |
| W04 | Bugonia | 0.930 | 0.645 | -0.285 |
| W05 | The Witch: Part 1. The Subversion | 0.978 | 0.756 | -0.222 |
| W06 | Tidal Wave | 0.294 | 0.000 | -0.294 |
| W07 | No Country for Old Men | 0.785 | 0.819 | +0.034 |
| W08 | Memento (film) | 0.666 | 0.307 | -0.360 |
| W09 | Psycho | 0.793 | 0.800 | +0.007 |
| W10 | Iron Man (2008 film) | 1.000 | 0.978 | -0.022 |
| W11 | House of Hummingbird | 0.512 | 0.475 | -0.037 |
| W12 | Exhuma | 0.944 | 0.903 | -0.041 |
| W13 | Adolescence | 0.906 | 0.614 | -0.292 |
| W14 | Crash Landing on You | 0.838 | 0.601 | -0.237 |
| W15 | My Name | 0.561 | 0.502 | -0.059 |
| W16 | Squid Game | 0.387 | 0.387 | +0.000 |
| W17 | Stranger Things | 0.922 | 0.676 | -0.246 |
| W18 | Grey's Anatomy | 0.822 | 0.968 | +0.146 |
| W19 | Money Heist | 0.890 | 0.884 | -0.006 |
| W20 | Prison Break | 0.285 | 0.577 | +0.292 |
| W21 | Dragon Ball | 0.898 | 0.798 | -0.100 |
| W22 | Elite | 0.397 | 0.636 | +0.239 |
| W23 | Brave New World | 0.554 | 0.603 | +0.049 |
| W24 | Les Misérables | 0.594 | 0.632 | +0.038 |
| W25 | The Great Gatsby | 0.419 | 0.430 | +0.011 |
| W26 | Daddy-Long-Legs | 0.373 | 0.635 | +0.262 |
| W27 | Two Years' Vacation | 0.881 | 0.851 | -0.030 |
| W28 | Eclipse | 0.852 | 0.875 | +0.023 |
| W29 | Project Hail Mary | 0.793 | 0.725 | -0.068 |
| W30 | The Martian | 0.882 | 0.775 | -0.106 |
