# 인덱스 측정 1 — 실행 34 (HNSW) vs 같은 질의 벡터의 정확 검색

> `storysearcher index-check --run 34` 자동 생성 (D-051). 전략 `baseline_vector+translate_ko_en+hnsw`, 인덱스 `{"m": 16, "kind": "hnsw", "name": "ix_content_embeddings_hnsw_te3s_work", "ef_search": 40, "iterative_scan": "off", "ef_construction": 64}`, 커밋 `c8f1e5b`

- 재현율: 정확 검색 상위 k편 중 HNSW 상위 k편에도 있는 비율(사람 채점과 무관)
- 괄호 안 숫자는 라벨 점수(0~3). nDCG 비교는 `eval-score --run`으로 따로 본다

## 요약

| 비교 | 질의 | 순서까지 같음 | 재현율 1 미만 | 재현율 평균 | 빠진 작품 합계 | 순위 바뀐 작품 합계 |
|---|---|---|---|---|---|---|
| HNSW vs 정확(같은 벡터) | 50 | 40 | 10 | 0.968 | 16 | 27 |
| 정확(이번) vs 실행 20 | 50 | 49 | 1 | 0.998 | 1 | 0 |

정확(이번) vs 실행 20이 모두 같으면 회귀 확인 통과다. 다르면 그 차이는 인덱스가 아니라 질의 임베딩의 흔들림(자연어 질의) 또는 코드 변경이다.

## HNSW가 정확 검색과 다른 질의

| 질의 | 재현율 | 빠진 작품(점수) | 대신 들어온 작품(점수) | 순위 바뀐 작품 수 |
|---|---|---|---|---|
| N01 | 0.8 | Narcissus and Goldmund(0), Orphan Black(3) | The Wailing(0), Memento (film)(0) | 1 |
| N02 | 0.7 | The Martian Chronicles(3), Blindness(3), 9-1-1(3) | Final Destination(3), Cloverfield(3), The Great Flood(3) | 4 |
| N05 | 0.8 | It's Always Sunny in Philadelphia(3), Heart(0) | Brave New World(3), The King and the Clown(3) | 6 |
| N07 | 0.9 | Darling in the Franxx(3) | The Host(3) | 1 |
| N09 | 0.9 | Philadelphia(0) | While You Were Sleeping(0) | 2 |
| N10 | 0.7 | Heart(3), Sabrina the Teenage Witch(0), Shadowhunters(0) | Stand by Me (film)(3), The Catcher in the Rye(3), The Fault in Our Stars(3) | 2 |
| N11 | 0.9 | Orphan Black(3) | Bad Guy(0) | 7 |
| N12 | 0.9 | 9-1-1(3) | The Stand(3) | 3 |
| N14 | 0.9 | Blindness(3) | Cloud Atlas(3) | 1 |
| N20 | 0.9 | Blue Is the Warmest Colour(3) | Darling in the Franxx(2) | 0 |

## 정확(이번)이 실행 20과 다른 질의

N09
