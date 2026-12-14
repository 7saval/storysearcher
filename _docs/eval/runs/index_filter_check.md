# 인덱스 측정 2 — 유형 필터 × HNSW 반복 스캔

> `storysearcher index-check --filters --yes` 자동 생성 (D-051). 질의셋 v1 50개(한국어는 ko-en-v1 번역), k=10, 비교 기준은 같은 필터의 정확 검색

| 필터 | 모드 | 결과 수 평균 | 결과 수 최소 | 정확보다 적게 낸 질의 | 질의 | 순서까지 같음 | 재현율 1 미만 | 재현율 평균 | 빠진 작품 합계 | 순위 바뀐 작품 합계 |
|---|---|---|---|---|---|---|---|---|---|---|
| book | hnsw(ef=40, iter=off) | 5.3 | 0 | 29 | 50 | 15 | 35 | 0.51 | 245 | 35 |
| book | hnsw(ef=40, iter=relaxed_order) | 10 | 10 | 0 | 50 | 39 | 11 | 0.97 | 15 | 30 |
| book | hnsw(ef=40, iter=strict_order) | 10 | 10 | 0 | 50 | 33 | 17 | 0.946 | 27 | 77 |
| movie | hnsw(ef=40, iter=off) | 9.02 | 0 | 9 | 50 | 38 | 12 | 0.894 | 53 | 16 |
| movie | hnsw(ef=40, iter=relaxed_order) | 10 | 10 | 0 | 50 | 46 | 4 | 0.99 | 5 | 20 |
| movie | hnsw(ef=40, iter=strict_order) | 10 | 10 | 0 | 50 | 45 | 5 | 0.988 | 6 | 29 |

## 정확 검색보다 결과를 적게 낸 질의

- book / hnsw(ef=40, iter=off): N02, N03, N06, N07, N08, N11, N12, N13, N18, W01, W02, W03, W04, W05, W06, W07, W08, W10, W11, W12, W14, W15, W16, W17, W18, W19, W20, W21, W22
- book / hnsw(ef=40, iter=relaxed_order): 없음
- book / hnsw(ef=40, iter=strict_order): 없음
- movie / hnsw(ef=40, iter=off): N03, N13, N15, W17, W18, W20, W22, W24, W26
- movie / hnsw(ef=40, iter=relaxed_order): 없음
- movie / hnsw(ef=40, iter=strict_order): 없음
