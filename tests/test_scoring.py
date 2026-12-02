"""score_run 채점용 테스트 (Claude 작성, 구현은 사용자). 실행: uv run pytest tests/test_scoring.py
metrics.py(ndcg_at_k, reciprocal_rank, recall_at_k)를 먼저 구현해야 통과한다. 구현 전에는 실패가 정상이다.
기댓값은 손계산으로 구했다(아래 주석).
"""
import copy
import math

import pytest

from storysearcher.evaluation.scoring import score_run

L3 = math.log2(3)  # 2등 위치의 할인 분모

RANKED = {"W01": [1, 2, 3], "N01": [4, 5, 6]}
LABELS = {"W01": {1: 3, 2: 0, 3: 2}, "N01": {4: 0, 5: 1, 6: 0}}


def test_per_query_and_mean():
    out = score_run(RANKED, LABELS, k=3)
    w = out["per_query"]["W01"]
    # W01: DCG = 3 + 0 + 2/log2(4) = 4, IDCG(3, 2, 0점 순) = 3 + 2/log2(3)
    assert w["ndcg"] == pytest.approx(4 / (3 + 2 / L3))  # ≈ 0.9386
    assert w["rr"] == 1.0                                 # 1등이 3점
    assert w["recall"] == 1.0                             # 관련(2점 이상) 1, 3 둘 다 상위 3개 안
    # N01: 2점 이상이 없다 → RR 0, Recall None. 하지만 5번(1점, 2등)은 nDCG에 들어간다
    #      DCG = 1/log2(3), IDCG = 1 → nDCG = 1/log2(3) ≈ 0.6309 ("관련" 기준과 nDCG 이득은 다르다)
    n = out["per_query"]["N01"]
    assert n["ndcg"] == pytest.approx(1 / L3)
    assert n["rr"] == 0.0 and n["recall"] is None
    assert out["mean"]["ndcg"] == pytest.approx((4 / (3 + 2 / L3) + 1 / L3) / 2)
    assert out["mean"]["mrr"] == pytest.approx(0.5)
    assert out["mean"]["recall"] == 1.0                   # None인 N01은 평균에서 뺀다
    assert out["n_queries"] == 2 and out["n_recall"] == 1


def test_exclude_pulls_ranks_forward_and_drops_labels():
    # 1번(3점)을 각색작으로 빼면: 결과 [2, 3], 라벨 {2: 0, 3: 2}
    # DCG = 0 + 2/log2(3), IDCG = 2 → nDCG = 1/log2(3) ≈ 0.6309. 첫 관련 작품(3번)이 2등 → RR 0.5
    out = score_run({"W01": [1, 2, 3]}, {"W01": {1: 3, 2: 0, 3: 2}}, k=3, exclude={"W01": {1}})
    w = out["per_query"]["W01"]
    assert w["ndcg"] == pytest.approx(1 / L3)
    assert w["rr"] == pytest.approx(0.5)
    assert w["recall"] == 1.0


def test_cuts_to_k_before_all_metrics():
    # 3점인 11번이 3등. k=2면 보이지 않는다 → RR도 0 (reciprocal_rank 자체에는 k가 없다)
    out = score_run({"W01": [9, 10, 11]}, {"W01": {11: 3}}, k=2)
    assert out["per_query"]["W01"] == {"ndcg": 0.0, "rr": 0.0, "recall": 0.0}


def test_query_without_labels_counts_as_zero():
    out = score_run({"W01": [7, 8]}, {}, k=2)
    assert out["per_query"]["W01"] == {"ndcg": 0.0, "rr": 0.0, "recall": None}
    assert out["mean"]["recall"] is None and out["n_recall"] == 0


def test_inputs_not_mutated():
    ranked, labels, exclude = copy.deepcopy(RANKED), copy.deepcopy(LABELS), {"W01": {1}}
    score_run(ranked, labels, k=3, exclude=exclude)
    assert ranked == RANKED and labels == LABELS and exclude == {"W01": {1}}


def test_empty_raises():
    with pytest.raises(ValueError):
        score_run({}, {}, k=10)
