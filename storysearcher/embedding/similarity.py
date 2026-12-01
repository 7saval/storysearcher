"""[직접 작성] 코사인 유사도 (LEARNING_PLAN §1: 공식을 이해하고 코드로 구현, pgvector 결과와 일치 확인).

이 파일의 함수 본문은 사용자가 작성한다. numpy 같은 라이브러리 없이 파이썬 기본 문법으로 쓴다.
테스트: uv run pytest tests/test_similarity.py
pgvector와의 일치 확인은 search 명령을 만들 때 함께 한다(pgvector의 <=>는 코사인 "거리" = 1 − 유사도).
"""
from collections.abc import Sequence


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """두 벡터가 가리키는 방향이 얼마나 같은지. 결과는 -1(정반대) ~ 1(같은 방향).

    계약
      - 길이가 다르면 ValueError
      - 둘 중 하나가 영벡터(모든 값이 0)면 ValueError (방향이 정의되지 않으므로)
    """
    raise NotImplementedError("사용자 직접 작성: 코사인 유사도 (LEARNING_PLAN §1)")
