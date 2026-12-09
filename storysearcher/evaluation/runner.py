"""평가 실행: 질의셋 50개를 한 검색 방식으로 돌려 결과를 evaluation_runs/results에 저장한다 (D-023, D-040).

Claude 작성 부분(배관). 결과를 지표로 모으는 핵심 로직 score_run은 사용자 직접 작성(scoring.py, LEARNING_PLAN §1).

Baseline(strategy=baseline_vector)
  - 작품 질의(W): 저장된 그 작품의 벡터로 검색, 자기 자신 제외. API 요청 없음.
  - 자연어 질의(N): 질의 문장을 그대로 임베딩해 검색. 20문장을 요청 1번에 보낸다.
    제외 조건("~빼고")도 문장 그대로 넣는다. Baseline에는 제외를 처리하는 장치가 없고, 그 한계를 재는 것이 목적이다.
"""
from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field

from storysearcher.db import EvaluationResult, EvaluationRun, session_scope
from storysearcher.evaluation.queries import EvalQuery
from storysearcher.search import vector as vs

EmbedFn = Callable[[list[str]], list[list[float]]]
STRATEGY_BASELINE = "baseline_vector"
# Q-207 실험 A: 검색은 Baseline과 같고, 한국어 자연어 질의 문장만 영어 번역문으로 바꾼다(evaluation/translate.py)
STRATEGY_TRANSLATED = "baseline_vector+translate_ko_en"
# D-049 chunking 실험: 조각 벡터로 검색, 작품 점수 = 가장 가까운 조각. 번역을 쓰면 뒤에 "+translate_ko_en"을 붙인다
STRATEGY_CHUNK = "chunk_max_vector"
TRANSLATE_SUFFIX = "+translate_ko_en"
# D-051 인덱스 측정: 검색 방식은 같고 근사 검색(HNSW)을 쓴다. 전략 이름 끝에 붙인다
HNSW_SUFFIX = "+hnsw"


@dataclass
class RunOutput:
    results: dict[str, list[vs.Hit]] = field(default_factory=dict)  # 질의 ID → 순위대로
    query_tokens: int = 0
    # D-051: HNSW로 실행할 때, 같은 질의 벡터로 낸 정확 검색 결과(작품 id 순위대로). 인덱스 효과만 떼어 보려는 것
    exact_shadow: dict[str, list[int]] = field(default_factory=dict)


def git_state() -> tuple[str | None, bool | None]:
    """(현재 커밋, 커밋하지 않은 변경이 있는가). git을 못 쓰면 (None, None)."""
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True,
                                    check=True).stdout.strip())
        return head, dirty
    except (OSError, subprocess.CalledProcessError):
        return None, None


def run_baseline(session, queries: list[EvalQuery], embed_fn: EmbedFn | None, model: str, dim: int, k: int = 10,
                 count_tokens: Callable[[str], int] | None = None, target: str = "work",
                 mode: vs.IndexMode = vs.EXACT) -> RunOutput:
    """질의를 모두 검색한다. 작품 질의는 resolve로 content_id가 채워져 있어야 한다.

    target="work": 작품 벡터 검색(Baseline). target="chunk": 조각 검색(D-049). 질의 쪽 벡터는 두 경우 모두 같다
    (자연어 질의는 질의 문장 임베딩, 작품 질의는 그 작품의 작품 벡터). 바뀌는 것은 검색 대상뿐이다.

    mode: 작품 벡터 검색의 인덱스 모드(D-051). hnsw이면 같은 질의 벡터로 정확 검색도 함께 돌려 exact_shadow에 남긴다.
    질의 문장 임베딩은 호출할 때마다 아주 조금 달라질 수 있어, 다른 실행과 비교하면 인덱스 효과와 섞이기 때문이다.
    """
    if target not in ("work", "chunk"):
        raise ValueError(f"알 수 없는 검색 대상: {target}")
    if target == "chunk" and mode.kind != "exact":
        raise ValueError("조각 검색에는 인덱스가 없다 (D-051: HNSW는 작품 벡터에만)")
    by_vec = vs.search_by_vector if target == "work" else vs.search_chunks_by_vector
    by_work = vs.search_by_work if target == "work" else vs.search_chunks_by_work
    out = RunOutput()
    texts = [q for q in queries if q.kind == "text"]
    if texts:
        if embed_fn is None:
            raise ValueError("자연어 질의가 있으면 embed_fn이 필요하다")
        vecs = embed_fn([q.text for q in texts])
        if len(vecs) != len(texts):
            raise ValueError(f"질의 벡터 {len(vecs)}개 ≠ 질의 {len(texts)}개")
        qvec = {q.id: v for q, v in zip(texts, vecs)}
        if count_tokens:
            out.query_tokens = sum(count_tokens(q.text) for q in texts)
    kw = {"mode": mode} if target == "work" else {}
    for q in queries:
        if q.kind == "work":
            if q.content_id is None:
                raise ValueError(f"{q.id}: content_id가 없다 (resolve 먼저)")
            vec, ex = vs.stored_vector(session, q.content_id, model), [q.content_id]
            if vec is None:
                raise LookupError(f"작품 {q.content_id}의 {model} 작품 벡터가 없다 (embed 먼저)")
            out.results[q.id] = by_work(session, q.content_id, model, dim, k, **kw)
        else:
            vec, ex = qvec[q.id], []
            out.results[q.id] = by_vec(session, vec, model, dim, k, **kw)
        if mode.kind != "exact":
            out.exact_shadow[q.id] = [h.content_id for h in vs.search_by_vector(session, vec, model, dim, k,
                                                                                exclude_ids=ex, mode=vs.EXACT)]
    return out


def save_run(output: RunOutput, *, query_set: str, query_set_sha256: str, strategy: str, model: str,
             params: dict, notes: str | None = None) -> int:
    """실행 기록과 결과를 한 트랜잭션으로 저장하고 run id를 돌려준다."""
    commit, dirty = git_state()
    with session_scope() as s:
        run = EvaluationRun(query_set=query_set, query_set_sha256=query_set_sha256, strategy=strategy, model=model,
                            params=params, git_commit=commit, git_dirty=dirty, query_tokens=output.query_tokens,
                            notes=notes)
        s.add(run)
        s.flush()
        s.add_all(EvaluationResult(run_id=run.id, query_id=qid, rank=h.rank, content_id=h.content_id,
                                   score=h.similarity)
                  for qid, hits in output.results.items() for h in hits)
        return run.id


def load_run(session, run_id: int) -> tuple[EvaluationRun, dict[str, list[int]]]:
    """(실행 기록, 질의 ID → 작품 id 목록(순위대로))."""
    run = session.get(EvaluationRun, run_id)
    if run is None:
        raise LookupError(f"평가 실행 {run_id}이 없다")
    rows = session.query(EvaluationResult).filter_by(run_id=run_id).order_by(
        EvaluationResult.query_id, EvaluationResult.rank).all()
    ranked: dict[str, list[int]] = {}
    for r in rows:
        ranked.setdefault(r.query_id, []).append(r.content_id)
    return run, ranked
