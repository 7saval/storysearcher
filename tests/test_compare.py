"""compare_topk(직접 작성, D-051)의 계약 테스트. 본문을 쓰기 전에는 모두 실패한다(NotImplementedError)."""
import pytest

from storysearcher.search.compare import TopkDiff, compare_topk


def test_docstring_example():
    d = compare_topk([10, 20, 30, 40], [20, 10, 50], k=3)
    assert d == TopkDiff(recall=2 / 3, missed=[30], added=[50], moved={10: (1, 2), 20: (2, 1)}, same=False)


def test_identical_lists():
    d = compare_topk([1, 2, 3], [1, 2, 3], k=3)
    assert d.recall == 1.0 and d.missed == [] and d.added == [] and d.moved == {} and d.same is True


def test_same_items_different_order_is_full_recall_but_not_same():
    d = compare_topk([1, 2, 3], [3, 2, 1], k=3)
    assert d.recall == 1.0
    assert d.same is False
    assert d.moved == {1: (1, 3), 3: (3, 1)}  # 2는 두 쪽 모두 2위라 moved에 없다


def test_completely_different():
    d = compare_topk([1, 2], [3, 4], k=2)
    assert d.recall == 0.0 and d.missed == [1, 2] and d.added == [3, 4] and d.moved == {}


def test_only_first_k_are_compared():
    # 11번째 이후는 비교하지 않는다: exact의 4는 approx의 3위 밖, approx의 1은 3위 밖
    d = compare_topk([1, 2, 3, 4], [2, 3, 4, 1], k=3)
    assert d.recall == 2 / 3
    assert d.missed == [1]
    assert d.added == [4]


def test_missed_keeps_exact_order_and_added_keeps_approx_order():
    d = compare_topk([5, 4, 3, 2, 1], [9, 1, 8, 7, 3], k=5)
    assert d.missed == [5, 4, 2]
    assert d.added == [9, 8, 7]


def test_approx_shorter_than_k_lowers_recall():
    # 필터 때문에 근사 검색이 덜 돌려준 경우
    d = compare_topk([1, 2, 3, 4], [1, 2], k=4)
    assert d.recall == 0.5 and d.missed == [3, 4] and d.added == [] and d.same is False


def test_exact_shorter_than_k_uses_its_own_length():
    d = compare_topk([1, 2], [1, 2, 3], k=5)
    assert d.recall == 1.0
    assert d.added == [3]
    assert d.same is False


def test_approx_empty():
    d = compare_topk([1, 2, 3], [], k=3)
    assert d.recall == 0.0 and d.missed == [1, 2, 3] and d.added == [] and d.moved == {}


def test_exact_empty_recall_is_none():
    d = compare_topk([], [1, 2], k=3)
    assert d.recall is None and d.missed == [] and d.added == [1, 2]


def test_both_empty():
    d = compare_topk([], [], k=3)
    assert d.recall is None and d.same is True


def test_ranks_start_at_one():
    d = compare_topk([7, 8], [8, 7], k=2)
    assert d.moved == {7: (1, 2), 8: (2, 1)}


def test_default_k_is_10():
    exact = list(range(1, 21))
    approx = list(range(1, 10)) + [99] + list(range(10, 21))
    d = compare_topk(exact, approx)
    assert d.recall == 0.9 and d.missed == [10] and d.added == [99]


@pytest.mark.parametrize("k", [0, -1])
def test_invalid_k(k):
    with pytest.raises(ValueError):
        compare_topk([1], [1], k=k)


@pytest.mark.parametrize("exact,approx", [([1, 1, 2], [1, 2, 3]), ([1, 2, 3], [2, 2, 3])])
def test_duplicates_within_top_k_raise(exact, approx):
    with pytest.raises(ValueError):
        compare_topk(exact, approx, k=3)


def test_duplicates_after_k_are_ignored():
    # 앞 k개 밖의 중복은 비교 대상이 아니므로 오류가 아니다
    d = compare_topk([1, 2, 3, 3], [1, 2, 4, 4], k=2)
    assert d.recall == 1.0 and d.same is True


def test_inputs_not_modified():
    exact, approx = [3, 1, 2], (2, 3, 1)
    compare_topk(exact, approx, k=2)
    assert exact == [3, 1, 2] and approx == (2, 3, 1)


def test_works_with_tuples():
    assert compare_topk((1, 2), (1, 2), k=2).same is True
