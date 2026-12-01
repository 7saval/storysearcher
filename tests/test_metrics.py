"""평가 지표 채점용 테스트 (Claude 작성, 구현은 사용자). 실행: uv run pytest tests/test_metrics.py
구현 전에는 실패(빨간불)가 정상이다. 기댓값은 손계산으로 구했다(아래 주석).
"""
import math

import pytest

from storysearcher.evaluation.metrics import ndcg_at_k, recall_at_k, reciprocal_rank

# 작품 ID: 1=a, 2=b, 3=c, 4=d. 검색 결과는 a, b, c 순서. d는 3점인데 검색되지 않음
RANKED = [1, 2, 3]
REL = {1: 3, 2: 0, 3: 2, 4: 3}


def test_ndcg_hand_computed():
    # DCG@3  = 3/log2(2) + 0/log2(3) + 2/log2(4) = 3 + 0 + 1 = 4
    # IDCG@3 = 3/log2(2) + 3/log2(3) + 2/log2(4) = 3 + 1.8928 + 1 = 5.8928  (이상적 순서: 3, 3, 2점)
    expected = 4 / (3 + 3 / math.log2(3) + 1)
    assert ndcg_at_k(RANKED, REL, k=3) == pytest.approx(expected)  # ≈ 0.6788


def test_ndcg_cuts_at_k():
    # DCG@2 = 3, IDCG@2 = 3 + 3/log2(3)
    assert ndcg_at_k(RANKED, REL, k=2) == pytest.approx(3 / (3 + 3 / math.log2(3)))  # ≈ 0.6131


def test_ndcg_perfect_ranking_is_one():
    assert ndcg_at_k([4, 1, 3, 2], REL, k=4) == pytest.approx(1.0)


def test_ndcg_unlabeled_counts_as_zero_and_all_zero_gives_zero():
    assert ndcg_at_k([99, 98], {99: 0}, k=2) == 0.0


def test_reciprocal_rank():
    assert reciprocal_rank(RANKED, REL) == 1.0                      # a(3점)가 1등
    assert reciprocal_rank([2, 3, 1], REL) == pytest.approx(1 / 2)  # 첫 관련 작품 c(2점)가 2등
    assert reciprocal_rank([2, 99], REL) == 0.0                      # 관련 작품 없음


def test_reciprocal_rank_threshold():
    assert reciprocal_rank([3, 1], REL, threshold=3) == pytest.approx(1 / 2)  # 3점 이상만 관련으로 보면 a가 첫 관련


def test_recall_at_k():
    # 관련(2점 이상) 작품 = a, c, d → 3개. 상위 3개 안에 a, c → 2/3
    assert recall_at_k(RANKED, REL, k=3) == pytest.approx(2 / 3)
    assert recall_at_k(RANKED, REL, k=1) == pytest.approx(1 / 3)


def test_recall_none_when_no_relevant():
    assert recall_at_k([1, 2], {1: 1, 2: 0}, k=2) is None
