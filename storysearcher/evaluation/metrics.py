"""[직접 작성] 검색 평가 지표 (LEARNING_PLAN §1, D-022). 라벨링 단계에서 쓴다.

이 파일의 함수 본문은 사용자가 작성한다. 테스트: uv run pytest tests/test_metrics.py

공통 입력
  ranked:    검색 결과 작품 ID 목록. 1등부터 순서대로
  relevance: 라벨 {작품 ID: 0~3점}. 라벨이 없는 작품은 0점으로 본다

정한 규칙 (2026-12-01 사용자 확인, D-037. 바꾸면 테스트도 함께 바꾼다)
  - nDCG 이득(gain)은 점수 그대로(선형): 위치 i(1부터)의 기여 = rel / log2(i + 1)
  - 이상적 순위(IDCG)는 그 질의의 라벨 전체에서 점수 높은 순으로 k개
  - "관련 있음"의 기준(threshold)은 2점 이상 (전제 또는 주제가 유사)
  - 관련 작품이 하나도 없는 질의의 Recall은 None (평균에서 뺀다)
"""
import math
from collections.abc import Mapping, Sequence


def _discounted_sum(scores):
    """점수 목록을 1등부터 순서대로 할인해 더한다: 위치 i(1부터)의 기여 = 점수 / log2(i + 1).
    자르지 않고 받은 목록 전체를 더하므로, k개로 자르는 것은 부르는 쪽이 한다. DCG·IDCG 공통."""
    total = 0
    for rank, value in enumerate(scores, start=1):
        total += value / math.log2(rank+1)
    return total

def ndcg_at_k(ranked: Sequence[int], relevance: Mapping[int, int], k: int = 10) -> float:
    """상위 k개의 순위 품질. 0~1. 라벨이 모두 0이면 0.0."""
    # 1. 검색 결과 상위 k개를 점수 목록으로 바꾸고(채점표에 없으면 0점), 할인된 합을 구한다 → DCG
    scores = [relevance.get(work_id, 0) for work_id in ranked[:k]]
    dcg = _discounted_sum(scores)
    # 2. 채점표의 점수들만 꺼내 높은 순으로 정렬한다 (= 이상적인 순서)
    top = sorted(relevance.values(), reverse=True)
    # 3. 2의 목록을 상위 k개로 잘라 같은 방식으로 할인된 합을 구한다 → IDCG
    idcg = _discounted_sum(top[:k])
    # 4. IDCG가 0이면 0.0을 돌려준다 (0으로 나누기 방지)
    if idcg == 0:
        return 0.0
    # 5. DCG / IDCG 를 돌려준다
    return dcg / idcg 



def reciprocal_rank(ranked: Sequence[int], relevance: Mapping[int, int], threshold: int = 2) -> float:
    """처음으로 나온 관련 작품 순위의 역수(1등이면 1, 3등이면 1/3). 없으면 0.0. 질의 평균이 MRR."""
    # 1. 검색 결과를 1등부터 차례로 보면서, 작품 ID와 "몇 등인지"를 함께 꺼낸다
    # 2. 그 작품의 점수를 채점표에서 찾는다 (채점표에 없으면 0점)
    # 3. 점수가 threshold 이상이면, 1 / 등수 를 바로 돌려준다 (첫 번째만 필요하므로 여기서 끝)
    # 4. 끝까지 못 찾았으면 0.0을 돌려준다
    for rank, work_id in enumerate(ranked, start=1):
        if relevance.get(work_id, 0) >= threshold:
            return 1 / rank
    return 0.0


def recall_at_k(ranked: Sequence[int], relevance: Mapping[int, int], k: int = 10,
                threshold: int = 2) -> float | None:
    """관련 작품 전체 중 상위 k개 안에 들어온 비율. 관련 작품이 없으면 None."""
    # 1. 채점표 전체에서 threshold점 이상인 작품 ID를 모은다 (= 관련 작품 전체)
    relevant = {work_id for work_id, score in relevance.items() if score >= threshold}
    # 2. 관련 작품이 하나도 없으면 None을 돌려준다 (0으로 나누기 방지, 평균에서 뺄 질의)
    if len(relevant) == 0:
        return None
    # 3. 검색 결과를 상위 k개로 자른다
    # 4. 잘린 결과 중 관련 작품에 들어 있는 것의 개수를 센다
    matched = [work_id for work_id in ranked[:k] if work_id in relevant]
    count = len(matched)
    # 5. 4의 개수 ÷ 1의 개수를 돌려준다
    return count / len(relevant)


