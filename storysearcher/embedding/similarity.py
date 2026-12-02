"""[직접 작성] 코사인 유사도 (LEARNING_PLAN §1: 공식을 이해하고 코드로 구현, pgvector 결과와 일치 확인).

이 파일의 함수 본문은 사용자가 작성한다. numpy 같은 라이브러리 없이 파이썬 기본 문법으로 쓴다.
테스트: uv run pytest tests/test_similarity.py
pgvector와의 일치 확인은 search 명령을 만들 때 함께 한다(pgvector의 <=>는 코사인 "거리" = 1 − 유사도).
"""
from collections.abc import Sequence
import math


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """두 벡터가 가리키는 방향이 얼마나 같은지. 결과는 -1(정반대) ~ 1(같은 방향).

    계약
      - 차원이 다르면 ValueError
      - 둘 중 하나가 영벡터(모든 값이 0)면 ValueError (방향이 정의되지 않으므로)
    """
    # 1. 차원(원소 개수)이 다르면 ValueError
    if len(a) != len(b):
        raise ValueError(f"벡터 차원이 다르다: a={len(a)}, b={len(b)}")
    # 2. 내적 구하기: 같은 자리끼리 곱해서 모두 더하기
    dotp = 0
    for x, y in zip(a, b):
        dotp += x*y
    # 3. a의 크기, b의 크기 구하기: 제곱해서 더한 뒤 제곱근
    atot, btot = 0, 0
    for n in a:
        atot += n**2
    for k in b:
        btot += k**2
    norm_a = math.sqrt(atot)
    norm_b = math.sqrt(btot)
    # 4. 둘 중 하나라도 크기가 0이면 ValueError  (← 반드시 나누기 전에!)
    if norm_a == 0:
        raise ValueError("영벡터(모든 값이 0)는 방향이 없어 비교할 수 없다: a")
    if norm_b == 0:
        raise ValueError("영벡터(모든 값이 0)는 방향이 없어 비교할 수 없다: b")
    # 5. 내적 / (a크기 × b크기) 를 return
    return dotp / (norm_a * norm_b)

