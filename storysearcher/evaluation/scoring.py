"""[직접 작성] 평가 러너의 핵심: 질의별 지표를 계산해 하나의 실행 점수로 모은다 (LEARNING_PLAN §1, D-037, D-039).

이 파일의 함수 본문은 사용자가 작성한다. Claude는 이름·입력·출력(계약)과 테스트만 정했다.
검색 실행·저장·CSV 읽기는 Claude가 만든 쪽(runner.py, labels.py, eval-score 명령)이 하고, 이 함수를 부른다.
지표 계산은 metrics.py의 세 함수(사용자 직접 작성)를 쓴다. 그래서 metrics.py를 먼저 끝낸다.

테스트: uv run pytest tests/test_scoring.py
"""
from collections.abc import Collection, Mapping, Sequence
from storysearcher.evaluation.metrics import ndcg_at_k, reciprocal_rank, recall_at_k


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
    # 0. ranked가 비어 있으면 ValueError를 일으킨다
    if not ranked:
        raise ValueError("질의 내용이 없습니다")
    # 1. 질의 ID마다 반복한다
    per_query = {}
    for q_id, work_list in ranked.items():
    #    a. 이 질의의 라벨을 꺼낸다 (질의가 labels에 없으면 빈 dict)
        query_labels = labels.get(q_id, {})
    #    b. 이 질의의 제외 묶음을 꺼낸다 (exclude가 None이거나 질의가 없으면 빈 묶음)
        exclude_works = (exclude or {}).get(q_id, set())
    #    c. 결과 목록에서 제외 작품을 뺀 새 목록을 만든다 → 뒤 순위가 자동으로 앞으로 당겨진다
        kept = [w for w in work_list if w not in exclude_works]
    #    d. 라벨에서도 제외 작품을 뺀 새 dict를 만든다 → 이상적 순위·관련 작품 수에서 빠진다
        new_labels = {w: v for w, v in query_labels.items() if w not in exclude_works}
    #    e. c의 목록을 k개로 자른다 (반드시 c 다음에. 순서가 바뀌면 당겨 올라올 작품이 이미 잘려 있다)
        top_k = kept[:k]
    #    f. metrics의 세 함수로 ndcg, rr, recall을 계산해 per_query에 담는다
        per_query[q_id] = {
            "ndcg": ndcg_at_k(top_k, new_labels, k=k),
            "rr": reciprocal_rank(top_k, new_labels),
            "recall": recall_at_k(top_k, new_labels, k=k),
        }
    # 2. 평균: ndcg와 rr(→ "mrr")은 모든 질의 평균, recall은 None인 질의를 빼고 평균 (모두 None이면 None)
    ndcg = [scores["ndcg"] for scores in per_query.values()]
    rr = [scores["rr"] for scores in per_query.values()]
    recall = [scores["recall"] for scores in per_query.values() if scores["recall"] is not None]
    avg_ndcg = sum(ndcg) / len(ndcg)
    avg_rr = sum(rr) / len(rr)
    avg_recall = sum(recall) / len(recall) if recall else None
    # 3. per_query, mean, n_queries, n_recall을 dict로 돌려준다
    return {
        "per_query": per_query,
        "mean": {
            "ndcg": avg_ndcg,
            "mrr": avg_rr,
            "recall": avg_recall
        },
        "n_queries": len(ranked),
        "n_recall": len(recall),
    }

