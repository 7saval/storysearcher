"""D-051 인덱스 측정 보고서 (Claude 작성, 배관). 정확·근사 결과 비교의 핵심은 compare_topk(사용자 직접 작성).

측정 1 품질: HNSW 평가 실행의 결과를, 같은 질의 벡터로 낸 정확 검색 결과(params.exact_shadow)와 비교한다.
            그래서 질의 임베딩의 미세한 흔들림이 섞이지 않고 인덱스 효과만 보인다.
            정확 검색 결과는 기준선 실행(20)과도 비교해, 다르면 그 차이는 인덱스가 아니라 임베딩 흔들림이다.
측정 2 필터: 유형 필터를 걸고 exact vs hnsw(반복 스캔 off/relaxed_order/strict_order)의 결과 수·일치율을 본다.
"""
from __future__ import annotations

import statistics as st
from collections.abc import Mapping, Sequence

from storysearcher.search import vector as vs
from storysearcher.search.compare import TopkDiff, compare_topk


def compare_lists(exact: Mapping[str, Sequence[int]], approx: Mapping[str, Sequence[int]],
                  k: int = 10) -> dict[str, TopkDiff]:
    """질의 ID마다 compare_topk. 두 쪽에 모두 있는 질의만 비교한다."""
    missing = set(exact) ^ set(approx)
    if missing:
        raise ValueError(f"한쪽에만 있는 질의: {sorted(missing)}")
    return {qid: compare_topk(exact[qid], approx[qid], k) for qid in sorted(exact)}


def summarize(diffs: Mapping[str, TopkDiff]) -> dict:
    recalls = [d.recall for d in diffs.values() if d.recall is not None]
    return {
        "질의": len(diffs),
        "순서까지 같음": sum(d.same for d in diffs.values()),
        "재현율 1 미만": sum(1 for r in recalls if r < 1),
        "재현율 평균": round(st.mean(recalls), 4) if recalls else None,
        "빠진 작품 합계": sum(len(d.missed) for d in diffs.values()),
        "순위 바뀐 작품 합계": sum(len(d.moved) for d in diffs.values()),
    }


FILTERS: tuple[tuple[str, ...], ...] = (("book",), ("movie",))
FILTER_MODES: tuple[vs.IndexMode, ...] = (
    vs.IndexMode("hnsw", 40, "off"),
    vs.IndexMode("hnsw", 40, "relaxed_order"),
    vs.IndexMode("hnsw", 40, "strict_order"),
)


def filter_check(session, qvecs: Mapping[str, tuple[Sequence[float], Sequence[int]]], model: str, dim: int,
                 k: int = 10, filters=FILTERS, modes=FILTER_MODES) -> list[dict]:
    """qvecs: {질의 ID: (질의 벡터, 뺄 작품 id)}. 필터 × 모드마다 결과 수와 정확 검색 대비 일치를 잰다."""
    rows = []
    for types in filters:
        exact = {qid: [h.content_id for h in vs.search_by_vector(session, v, model, dim, k, types, ex, mode=vs.EXACT)]
                 for qid, (v, ex) in qvecs.items()}
        for mode in modes:
            approx = {qid: [h.content_id for h in vs.search_by_vector(session, v, model, dim, k, types, ex, mode=mode)]
                      for qid, (v, ex) in qvecs.items()}
            diffs = compare_lists(exact, approx, k)
            counts = [len(a) for a in approx.values()]
            short = sorted(qid for qid, a in approx.items() if len(a) < len(exact[qid]))
            rows.append({"필터": ",".join(types), "모드": mode.label(), "결과 수 평균": round(st.mean(counts), 2),
                         "결과 수 최소": min(counts), "정확보다 적게 낸 질의": len(short), "적게 낸 질의 ID": short,
                         **summarize(diffs)})
    return rows
