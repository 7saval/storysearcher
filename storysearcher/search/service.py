"""검색 API의 업무 로직 (Phase 2 API 3단계). FastAPI를 모르는 순수 파이썬이라 CLI·테스트에서도 쓸 수 있다.

흐름: 질의 → (임베딩) → 검색 → 시간·토큰·비용 집계 → 결과 상세(연도·출처) 붙이기 → 기록 저장.
PD 비유: 접수창구(라우터)가 받은 요청을 실제로 처리하는 실무 담당자.

검색 함수는 search/vector.py의 것을 그대로 쓴다. Hit(평가 코드도 쓰는 고정 구조)는 고치지 않고,
연도·출처는 결과 id 목록으로 따로 한 번에 조회한다(fetch_details).
"""
from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache

from sqlalchemy import select

from storysearcher.db import Content, ContentSource, SearchResult, SearchSession, session_scope
from storysearcher.embedding import registry
from storysearcher.evaluation import translate as TR
from storysearcher.search import vector as vs

log = logging.getLogger(__name__)

EmbedFn = Callable[[list[str]], list[list[float]]]
CountTokens = Callable[[str], int]
TranslateFn = Callable[[str], str]   # 한국어 질의 → 영어 질의 (evaluation/translate.py의 TranslateFn과 같은 모양)

SERVICE_MODEL = vs.HNSW_MODEL     # 서비스 검색 모델. HNSW 인덱스가 걸린 모델과 같다(D-051)
STRATEGY = "baseline"
SLOW_TRANSLATE_MS = 5000          # 번역이 이보다 오래 걸리면 경고 로그(보통 1초 안팎. 첫 호출·재시도·API 지연 원인 추적용)
PRICE_PER_M = 0.02                # USD/100만 토큰. D-012의 2026-11-27 확인 단가(CLI 기본값과 같음)
_HANGUL = re.compile("[ㄱ-ㅎㅏ-ㅣ가-힣]")


class ContentNotFound(LookupError):
    """작품이 없거나 코퍼스 밖이다."""


class EmbeddingMissing(LookupError):
    """작품은 있는데 서비스 모델의 작품 벡터가 없다."""


class IndexUnavailable(RuntimeError):
    """hnsw를 요청했는데 인덱스가 DB에 없다(alembic upgrade head 필요)."""


class TranslationFailed(RuntimeError):
    """한국어 질의 번역 호출이 실패했다(키 없음 포함). 원인 상세는 밖으로 내보내지 않는다."""


class EmbeddingFailed(RuntimeError):
    """질의 임베딩 호출이 실패했다. 원인 상세(주소·응답 등)는 밖으로 내보내지 않는다."""


def contains_hangul(text: str) -> bool:
    return bool(_HANGUL.search(text))


def index_mode_for(index: str) -> vs.IndexMode:
    """API의 index 옵션을 검색 모드로 바꾼다. 기본 exact.

    hnsw는 반복 스캔을 relaxed_order로 고정한다. 측정 2(D-052)에서 유형 필터와 함께 쓰면
    반복 스캔 없이는 결과가 10개 미만이었고, relaxed_order가 재현율이 가장 높았다.
    """
    if index == "exact":
        return vs.EXACT
    if index == "hnsw":
        return vs.IndexMode("hnsw", 40, "relaxed_order")
    raise ValueError(f"index는 exact 또는 hnsw: {index!r}")


@lru_cache
def _git() -> tuple[str | None, bool | None]:
    """(커밋, 커밋하지 않은 변경이 있는가). 처음 한 번만 git으로 확인한다.

    한계: **서버를 시작한 시점**의 값이다. 서버를 켠 채로 코드를 고치면(--reload) 실제 코드와 어긋난다.
    git을 못 쓰는 곳에서는 (None, None).
    """
    from storysearcher.evaluation.runner import git_state
    return git_state()


def current_commit() -> str | None:
    return _git()[0]


def current_dirty() -> bool | None:
    return _git()[1]


@lru_cache
def token_counter() -> Callable[[str], int]:
    """질의 토큰 수 세기(tiktoken). 비용 추정용이며, 처음 호출 때 인코딩 파일을 읽는다."""
    from storysearcher.embedding.inputs import openai_tokenizer
    tok = openai_tokenizer(SERVICE_MODEL)
    return lambda text: len(tok.encode(text))


@dataclass
class SearchOutcome:
    """검색 1건의 결과와 기록에 필요한 정보."""
    query: str
    mode: str                          # nl / similar
    hits: list[vs.Hit]
    params: dict
    timings: dict                      # translate_ms, embed_ms, search_ms, total_ms (해당 없는 구간은 None)
    index: str                         # exact / hnsw
    content_id: int | None = None      # similar의 기준 작품
    translated_query: str | None = None
    model_versions: dict = field(default_factory=lambda: {"embedding": SERVICE_MODEL})
    tokens: int = 0
    cost_usd: float = 0.0


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 2)


def _check_index(session, mode: vs.IndexMode) -> None:
    if mode.kind == "hnsw" and not vs.hnsw_index_exists(session):
        raise IndexUnavailable(f"HNSW 인덱스 {vs.HNSW_INDEX}가 없다")


def _params(k: int, types: Sequence[str] | None, mode: vs.IndexMode) -> dict:
    index = {"kind": "exact"} if mode.kind == "exact" else {
        "kind": "hnsw", "ef_search": mode.ef_search, "iterative_scan": mode.iterative_scan}
    return {"k": k, "types": list(types) if types else None, "index": index}


def search_text(session, query: str, *, embed_fn: EmbedFn, k: int = 10, types: Sequence[str] | None = None,
                index: str = "exact", count_tokens: Callable[[str], int] | None = None,
                translate_fn: TranslateFn | None = None) -> SearchOutcome:
    """자연어 질의 검색(시나리오 A). 질의 글을 임베딩해 가장 가까운 작품 k개를 찾는다.

    질의에 한글이 있으면 먼저 영어로 번역한 뒤 임베딩한다(D-043: 번역으로 한국어 질의 nDCG 0.348 → 0.771).
    영어 질의는 번역기를 부르지 않는다. 번역 비용(LLM)은 사용량을 받을 수 없어 cost_usd에 넣지 않는다.
    """
    mode = index_mode_for(index)
    _check_index(session, mode)
    dim = registry.dimension(SERVICE_MODEL)
    t_all = time.perf_counter()
    translated: str | None = None
    translate_ms: float | None = None
    if contains_hangul(query):
        if translate_fn is None:
            raise TranslationFailed("번역기가 없다")
        t0 = time.perf_counter()
        try:
            translated = translate_fn(query)
        except Exception as e:
            log.error("질의 번역 실패: %s", type(e).__name__)   # 종류만 남긴다(키·응답 원문이 섞일 수 있음)
            raise TranslationFailed(type(e).__name__) from e
        translate_ms = _ms(t0)
        if translate_ms > SLOW_TRANSLATE_MS:
            log.warning("질의 번역이 느렸다: %.1f초 (서버 시작 후 첫 번역이면 import·연결 비용이 섞였을 수 있다)", translate_ms / 1000)
    text_to_embed = translated if translated is not None else query
    t0 = time.perf_counter()
    try:
        [vec] = embed_fn([text_to_embed])
    except Exception as e:
        # 키·주소가 섞일 수 있는 원문은 버리고 예외 종류만 남긴다
        log.error("질의 임베딩 실패: %s", type(e).__name__)
        raise EmbeddingFailed(type(e).__name__) from e
    embed_ms = _ms(t0)
    t0 = time.perf_counter()
    hits = vs.search_by_vector(session, vec, SERVICE_MODEL, dim, k, list(types) if types else None, mode=mode)
    search_ms = _ms(t0)
    tokens = count_tokens(text_to_embed) if count_tokens else 0   # 임베딩에 실제로 들어간 글(번역문)의 토큰
    versions: dict = {"embedding": SERVICE_MODEL}
    if translated is not None:
        versions["translation"] = {"model": TR.DEFAULT_MODEL, "prompt_version": TR.PROMPT_VERSION,
                                   "prompt_sha256": TR.prompt_sha256()}
    return SearchOutcome(
        query=query, mode="nl", hits=hits, params=_params(k, types, mode), index=mode.kind,
        translated_query=translated, model_versions=versions,
        timings={"translate_ms": translate_ms, "embed_ms": embed_ms, "search_ms": search_ms, "total_ms": _ms(t_all)},
        tokens=tokens, cost_usd=tokens / 1e6 * PRICE_PER_M)


def search_similar(session, content_id: int, *, k: int = 10, types: Sequence[str] | None = None,
                   index: str = "exact") -> SearchOutcome:
    """작품 기반 검색(시나리오 B). 저장된 작품 벡터를 질의로 쓰고 기준 작품은 결과에서 뺀다. 임베딩 API 호출 없음."""
    mode = index_mode_for(index)
    _check_index(session, mode)
    base = session.execute(select(Content.id, Content.title).where(Content.id == content_id, Content.in_corpus)).one_or_none()
    if base is None:
        raise ContentNotFound(content_id)
    dim = registry.dimension(SERVICE_MODEL)
    t_all = time.perf_counter()
    vec = vs.stored_vector(session, content_id, SERVICE_MODEL)
    if vec is None:
        raise EmbeddingMissing(content_id)
    t0 = time.perf_counter()
    hits = vs.search_by_vector(session, vec, SERVICE_MODEL, dim, k, list(types) if types else None,
                               exclude_ids=[content_id], mode=mode)
    search_ms = _ms(t0)
    return SearchOutcome(
        query=base.title, mode="similar", content_id=content_id, hits=hits, params=_params(k, types, mode),
        index=mode.kind,
        timings={"translate_ms": None, "embed_ms": None, "search_ms": search_ms, "total_ms": _ms(t_all)})


# ── 결과 상세(연도·출처) ────────────────────────────────────────────

@dataclass(frozen=True)
class SourceRef:
    name: str
    url: str | None
    license: str


@dataclass(frozen=True)
class Detail:
    content_id: int
    type: str
    title: str
    title_ko: str | None
    year: int | None
    countries: list[str]
    sources: list[SourceRef]


def fetch_details(session, content_ids: Sequence[int]) -> dict[int, Detail]:
    """작품 id 목록의 상세를 한 번에 가져온다. 결과 하나마다 조회하면 질의가 k번 나가서 느려지므로 묶어서 2번만 조회한다."""
    ids = list(dict.fromkeys(content_ids))
    if not ids:
        return {}
    rows = session.execute(select(Content.id, Content.type, Content.title, Content.title_ko, Content.year,
                                  Content.countries).where(Content.id.in_(ids))).all()
    src: dict[int, list[SourceRef]] = {i: [] for i in ids}
    for cid, name, url, lic in session.execute(
            select(ContentSource.content_id, ContentSource.source_name, ContentSource.source_url,
                   ContentSource.license_tag).where(ContentSource.content_id.in_(ids)).order_by(
                       ContentSource.content_id, ContentSource.source_name, ContentSource.kind)):
        ref = SourceRef(name, url, lic)
        if ref not in src[cid]:   # plot·episodes가 같은 문서를 가리키면 한 번만
            src[cid].append(ref)
    return {r.id: Detail(r.id, r.type, r.title, r.title_ko, r.year, list(r.countries or []), src[r.id]) for r in rows}


def get_detail(session, content_id: int) -> Detail:
    """GET /contents/{id}용. 코퍼스 밖이거나 없으면 ContentNotFound."""
    in_corpus = session.execute(select(Content.in_corpus).where(Content.id == content_id)).scalar()
    if not in_corpus:
        raise ContentNotFound(content_id)
    return fetch_details(session, [content_id])[content_id]


# ── 기록 ────────────────────────────────────────────────────────────

def log_search(outcome: SearchOutcome) -> str | None:
    """검색 1건을 search_sessions·search_results에 저장하고 session_id를 돌려준다.

    검색에 쓴 세션과 **따로** 저장한다. 기록이 실패해도 사용자는 검색 결과를 받아야 하므로
    예외를 삼키고 None을 돌려준다(오류는 종류만 로그에 남긴다. 접속 정보가 섞일 수 있어 전체 내용은 싣지 않는다).
    """
    try:
        with session_scope() as s:
            ss = SearchSession(
                query=outcome.query, mode=outcome.mode, content_id=outcome.content_id,
                translated_query=outcome.translated_query, strategy=STRATEGY, params=outcome.params,
                model_versions={**outcome.model_versions, "git_dirty": current_dirty()}, timings=outcome.timings, tokens=outcome.tokens,
                cost_usd=outcome.cost_usd, git_commit=current_commit())
            ss.results = [SearchResult(rank=h.rank, content_id=h.content_id, score=h.similarity) for h in outcome.hits]
            s.add(ss)
            s.flush()
            return str(ss.id)
    except Exception as e:
        log.error("검색 기록 저장 실패: %s", type(e).__name__)
        return None
