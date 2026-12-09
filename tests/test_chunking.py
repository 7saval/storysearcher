"""split_into_chunks(직접 작성, D-049)의 계약 테스트. 본문을 쓰기 전에는 모두 실패한다(NotImplementedError)."""
import pytest

from storysearcher.embedding.chunking import split_into_chunks


def test_docstring_example():
    assert split_into_chunks(1200, 500, 50) == [(0, 500), (450, 950), (900, 1200)]


def test_empty_text_has_no_chunks():
    assert split_into_chunks(0) == []


@pytest.mark.parametrize("n", [1, 300, 499, 500])
def test_short_text_is_one_chunk(n):
    assert split_into_chunks(n, 500, 50) == [(0, n)]


def test_one_token_over_size_makes_a_short_last_chunk():
    assert split_into_chunks(501, 500, 50) == [(0, 500), (450, 501)]


def test_stops_when_end_reaches_text_end():
    # (450, 950)이 이미 끝에 닿았으므로 (900, 950) 같은 조각을 더 만들지 않는다
    assert split_into_chunks(950, 500, 50) == [(0, 500), (450, 950)]
    assert split_into_chunks(951, 500, 50) == [(0, 500), (450, 950), (900, 951)]


def test_zero_overlap_means_back_to_back():
    assert split_into_chunks(1000, 500, 0) == [(0, 500), (500, 1000)]


@pytest.mark.parametrize("n,size,overlap", [(1, 1, 0), (7, 3, 1), (10_000, 500, 50), (42_652, 500, 50), (999, 10, 9)])
def test_invariants(n, size, overlap):
    chunks = split_into_chunks(n, size, overlap)
    assert chunks[0][0] == 0 and chunks[-1][1] == n                       # 처음부터 끝까지 덮는다
    assert all(1 <= e - s <= size for s, e in chunks)                     # 길이는 1~size
    assert all(b[0] - a[0] == size - overlap for a, b in zip(chunks, chunks[1:]))  # 일정하게 나아간다
    assert all(e < n for _, e in chunks[:-1])                             # 끝에 닿은 뒤로는 만들지 않는다


@pytest.mark.parametrize("n,size,overlap", [(-1, 500, 50), (10, 0, 0), (10, 500, -1), (10, 500, 500), (10, 500, 600)])
def test_invalid_input_raises(n, size, overlap):
    with pytest.raises(ValueError):
        split_into_chunks(n, size, overlap)


def test_does_not_depend_on_defaults_being_passed():
    assert split_into_chunks(1200) == split_into_chunks(1200, 500, 50)
