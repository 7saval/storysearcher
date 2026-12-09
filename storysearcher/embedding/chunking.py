"""[직접 작성] 조각 나누기 (D-049, Q-203, LEARNING_PLAN §1). 네트워크 요청 없음.

이 파일의 함수 본문은 사용자가 작성한다. 테스트: uv run pytest tests/test_chunking.py

긴 글을 일정한 길이의 조각으로 나눌 때, 각 조각이 글의 어디부터 어디까지인지 "위치"만 계산한다.
글 자체나 토크나이저는 다루지 않는다. 토큰 수만 받아 숫자 목록을 돌려준다.
위치를 실제 글 조각으로 바꾸는 일(토큰 → 글)은 다른 코드가 한다.

정한 규칙 (2026-12-09 사용자 확인, D-049. 바꾸면 테스트도 함께 바꾼다)
  - 조각 크기 size = 500토큰, 겹침 overlap = 50토큰 (기본값)
  - 위치는 [시작, 끝) 반열린 구간이다. 파이썬 슬라이스 tokens[start:end]와 같다
  - 다음 조각은 앞 조각 시작에서 (size - overlap)만큼 뒤에서 시작한다 → 앞 조각의 마지막 overlap개를 다시 포함
  - 마지막 조각은 짧아도 그대로 둔다
  - 마지막 조각의 끝은 반드시 글의 끝(n_tokens)이다. 끝에 닿으면 더 만들지 않는다

예: n_tokens=1200, size=500, overlap=50
  → [(0, 500), (450, 950), (900, 1200)]
"""


def split_into_chunks(n_tokens: int, size: int = 500, overlap: int = 50) -> list[tuple[int, int]]:
    """글의 토큰 수를 받아 조각별 (시작, 끝) 위치 목록을 앞에서부터 순서대로 돌려준다.

    입력
      n_tokens: 글 전체의 토큰 수 (0 이상)
      size:     조각 하나의 최대 토큰 수 (1 이상)
      overlap:  이웃한 두 조각이 겹치는 토큰 수 (0 이상, size 미만)

    출력
      [(start, end), ...]
      - 첫 조각의 start는 0, 마지막 조각의 end는 n_tokens
      - 모든 조각의 길이(end - start)는 1 이상 size 이하
      - 이웃한 조각의 start 차이는 size - overlap

    계약
      - n_tokens가 0이면 빈 목록 []
      - n_tokens가 size 이하면 조각 1개 [(0, n_tokens)]
      - n_tokens < 0, size < 1, overlap < 0, overlap >= size 이면 ValueError
        (overlap >= size면 다음 조각이 앞으로 나아가지 못해 끝나지 않는다)
    """
    # 1. 입력이 계약에 맞지 않으면 ValueError를 일으킨다
    if n_tokens < 0 or size < 1 or overlap < 0 or overlap >= size:
        raise ValueError(
            f"조각 계산 입력이 잘못됐다: n_tokens={n_tokens}, size={size}, overlap={overlap} "
            f"(n_tokens ≥ 0, size ≥ 1, 0 ≤ overlap < size 이어야 한다)"
        )
    # 2. 한 번에 앞으로 나아가는 거리(step)를 구한다
    step = size - overlap
    # 3. start = 0부터 시작해, end = min(start + size, n_tokens)인 조각을 목록에 넣는다
    # 4. end가 n_tokens에 닿으면 멈추고, 아니면 start를 step만큼 옮겨 3을 반복한다
    chunks = []
    start = 0
    while start < n_tokens:
        end = min(start + size, n_tokens)
        chunks.append((start, end))
        if end == n_tokens:
            break
        start += step
    # 5. 목록을 돌려준다
    return chunks
