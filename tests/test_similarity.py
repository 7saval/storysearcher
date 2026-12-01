"""코사인 유사도 채점용 테스트 (Claude 작성, 구현은 사용자). 실행: uv run pytest tests/test_similarity.py
구현 전에는 실패(빨간불)가 정상이다.
"""
import math

import pytest

from storysearcher.embedding.similarity import cosine_similarity


def test_same_direction_is_one():
    assert cosine_similarity([1, 2, 3], [2, 4, 6]) == pytest.approx(1.0)  # 길이가 달라도 방향이 같으면 1


def test_orthogonal_is_zero():
    assert cosine_similarity([1, 0], [0, 1]) == pytest.approx(0.0)


def test_opposite_is_minus_one():
    assert cosine_similarity([1, 0], [-1, 0]) == pytest.approx(-1.0)


def test_hand_computed_value():
    # (1·4 + 2·5 + 3·6) / (√14 · √77) = 32 / √1078
    assert cosine_similarity([1, 2, 3], [4, 5, 6]) == pytest.approx(32 / math.sqrt(1078))


def test_symmetric():
    a, b = [0.3, -1.2, 2.0], [1.5, 0.1, -0.4]
    assert cosine_similarity(a, b) == pytest.approx(cosine_similarity(b, a))


def test_length_mismatch_raises():
    with pytest.raises(ValueError):
        cosine_similarity([1, 2], [1, 2, 3])


def test_zero_vector_raises():
    with pytest.raises(ValueError):
        cosine_similarity([0, 0, 0], [1, 2, 3])
