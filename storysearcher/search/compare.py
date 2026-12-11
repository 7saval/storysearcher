"""[직접 작성] 정확 검색과 근사 검색(HNSW) 결과 비교 (D-051, LEARNING_PLAN §1). 네트워크·DB 없음.

이 파일의 함수 본문은 사용자가 작성한다. Claude는 이름·입력·출력(계약)과 테스트만 정했다.
테스트: uv run pytest tests/test_compare.py

정확 검색(인덱스 없음)의 상위 k개를 "정답"으로 보고, 근사 검색의 상위 k개가 그중 몇 개를 찾았는지,
무엇을 놓쳤고 무엇이 대신 들어왔는지, 둘 다 찾은 작품의 순위가 바뀌었는지를 계산한다.
여기서 재현율은 사람 채점과 무관하다. "정확 검색과 얼마나 같은가"만 본다(관련성 Recall@10과 다름).

예: k=3, exact=[10, 20, 30, 40], approx=[20, 10, 50]
  - 비교 대상: exact 앞 3개 [10, 20, 30], approx 앞 3개 [20, 10, 50]
  - recall = 2/3 (10, 20을 찾음)
  - missed = [30]          (exact 순서)
  - added  = [50]          (approx 순서)
  - moved  = {10: (1, 2), 20: (2, 1)}   (순위는 1부터)
  - same   = False
"""
from collections.abc import Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class TopkDiff:
    """compare_topk의 결과."""
    recall: float | None                     # exact 상위 k 중 approx 상위 k에도 있는 비율. exact 상위 k가 비면 None
    missed: list[int] = field(default_factory=list)    # exact 상위 k에 있고 approx 상위 k에 없는 id (exact 순서)
    added: list[int] = field(default_factory=list)     # approx 상위 k에 있고 exact 상위 k에 없는 id (approx 순서)
    moved: dict[int, tuple[int, int]] = field(default_factory=dict)  # 둘 다 있고 순위가 다른 id → (exact 순위, approx 순위), 1부터
    same: bool = False                       # 두 목록의 앞 k개가 순서까지 완전히 같은가


def compare_topk(exact: Sequence[int], approx: Sequence[int], k: int = 10) -> TopkDiff:
    """정확 검색 결과(exact)를 기준으로 근사 검색 결과(approx)의 앞 k개를 비교한다.

    입력
      exact:  정확 검색 결과 작품 id 목록(1등부터). k개보다 길거나 짧을 수 있다
      approx: 근사 검색 결과 작품 id 목록(1등부터). 필터 때문에 k개보다 짧을 수 있다
      k:      앞에서 몇 개까지 비교할지 (1 이상)

    출력: TopkDiff (필드 설명은 위 클래스 참고)
      - 두 목록 모두 먼저 앞 k개로 자른 뒤 비교한다
      - recall = (둘 다 있는 id 수) / (exact 앞 k개의 수). exact가 비면 None
      - approx가 비고 exact가 있으면 recall 0.0, missed = exact 앞 k개 전부
      - 두 목록이 모두 비면 recall None, same True

    계약
      - k < 1 이면 ValueError
      - 어느 목록이든 앞 k개 안에 같은 id가 두 번 나오면 ValueError (순위가 정해지지 않는다)
      - 입력 목록을 바꾸지 않는다
    """
    # 힌트(순서대로 써도 되고 바꿔도 된다)
    # 0. k를 검사한다
    if k < 1:
        raise ValueError("k는 양수여야 한다.")
    # 1. 두 목록을 앞 k개로 자른다
    exact_k = list(exact[:k])
    approx_k = list(approx[:k])
    # 2. 잘린 목록 안의 중복을 검사한다 (set으로 바꾼 길이와 비교)
    set_ek = set(exact_k)
    set_ak = set(approx_k)
    if len(exact_k) != len(set_ek):
        raise ValueError("exact 앞 k개 안에 같은 id가 중복돼 있어 순위를 정할 수 없다.")

    if len(approx_k) != len(set_ak):
        raise ValueError("approx 앞 k개 안에 같은 id가 중복돼 있어 순위를 정할 수 없다.")
    # 3. 둘 다 있는 id(교집합)로 recall을 계산한다
    if len(exact_k) == 0:
        recall = None
    else:
        recall = len(set_ek & set_ak) / len(exact_k)
    # 4. missed / added를 각 목록의 순서대로 만든다
    missed = [work_id for work_id in exact_k if work_id not in set_ak]
    added = [work_id for work_id in approx_k if work_id not in set_ek]
    # 5. 둘 다 있는 id마다 순위(1부터)를 비교해 moved를 만든다
    exac_rank = {work_id: rank for rank, work_id in enumerate(exact_k, start=1)}
    appr_rank = {work_id: rank for rank, work_id in enumerate(approx_k, start=1)}
    moved = {
      work_id: (exac_rank[work_id], appr_rank[work_id]) 
      for work_id in exact_k 
      if work_id in set_ak and exac_rank[work_id] != appr_rank[work_id]}
    # 6. same을 구해 TopkDiff로 돌려준다
    return TopkDiff(
      recall=recall, 
      missed=missed, 
      added=added, 
      moved=moved, 
      same=(exact_k == approx_k)
    )
