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
from collections.abc import Mapping, Sequence


def ndcg_at_k(ranked: Sequence[int], relevance: Mapping[int, int], k: int = 10) -> float:
    """상위 k개의 순위 품질. 0~1. 라벨이 모두 0이면 0.0."""
    raise NotImplementedError("사용자 직접 작성: nDCG@k")


def reciprocal_rank(ranked: Sequence[int], relevance: Mapping[int, int], threshold: int = 2) -> float:
    """처음으로 나온 관련 작품 순위의 역수(1등이면 1, 3등이면 1/3). 없으면 0.0. 질의 평균이 MRR."""
    raise NotImplementedError("사용자 직접 작성: Reciprocal Rank")


def recall_at_k(ranked: Sequence[int], relevance: Mapping[int, int], k: int = 10,
                threshold: int = 2) -> float | None:
    """관련 작품 전체 중 상위 k개 안에 들어온 비율. 관련 작품이 없으면 None."""
    raise NotImplementedError("사용자 직접 작성: Recall@k")
