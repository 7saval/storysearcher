"""[직접 작성] 평가 러너의 핵심: 질의별 지표를 계산해 하나의 실행 점수로 모은다 (LEARNING_PLAN §1, D-037, D-039).

이 파일의 함수 본문은 사용자가 작성한다. Claude는 이름·입력·출력(계약)과 테스트만 정했다.
검색 실행·저장·CSV 읽기는 Claude가 만든 쪽(runner.py, labels.py, eval-score 명령)이 하고, 이 함수를 부른다.
지표 계산은 metrics.py의 세 함수(사용자 직접 작성)를 쓴다. 그래서 metrics.py를 먼저 끝낸다.

테스트: uv run pytest tests/test_scoring.py
"""
from collections.abc import Collection, Mapping, Sequence


def score_run(ranked: Mapping[str, Sequence[int]], labels: Mapping[str, Mapping[int, int]], k: int = 10,
              exclude: Mapping[str, Collection[int]] | None = None) -> dict:
    """한 평가 실행의 질의별 지표와 평균.

    입력
      ranked:  {질의 ID: 검색 결과 작품 id 목록(1등부터)}. 이 dict에 있는 질의가 모두 채점 대상이다.
      labels:  {질의 ID: {작품 id: 0~3점}}. 질의가 없거나 작품 라벨이 없으면 0점으로 본다(D-037).
      k:       상위 몇 개까지 볼지. 결과 목록을 먼저 k개로 자른 뒤 세 지표를 계산한다.
      exclude: {질의 ID: 뺄 작품 id 묶음}. D-039 "각색 제외 버전"에 쓴다.
               그 작품들을 결과 목록에서 빼서 뒤 순위를 앞으로 당기고, 라벨에서도 뺀다(이상적 순위·관련 작품 수에서 빠짐).
               None이면 아무것도 빼지 않는다(포함 버전).

    출력 (dict)
      {
        "per_query": {질의 ID: {"ndcg": float, "rr": float, "recall": float | None}},
        "mean":      {"ndcg": float, "mrr": float, "recall": float | None},
        "n_queries": 질의 수,
        "n_recall":  Recall이 None이 아닌 질의 수,
      }
      - ndcg = ndcg_at_k(..., k), rr = reciprocal_rank(...), recall = recall_at_k(..., k). "관련"은 2점 이상(기본값).
      - 평균: ndcg와 mrr은 모든 질의의 평균. recall은 None인 질의를 빼고 평균하며, 모두 None이면 None.

    계약
      - ranked가 비어 있으면 ValueError.
      - 입력(ranked, labels, exclude)을 바꾸지 않는다(새 목록·dict를 만들어 쓴다).
    """
    raise NotImplementedError("사용자 직접 작성: 평가 러너 score_run (LEARNING_PLAN §1)")
