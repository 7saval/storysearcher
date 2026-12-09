"""Phase 2: 최종 코퍼스의 입력 텍스트(D-036)를 임베딩해 content_embeddings에 저장한다 (D-035).

임베딩 함수는 바꿔 끼울 수 있는 부품으로 받는다.
  - 실제 실행: storysearcher.embedding.api.embed_texts (사용자 직접 작성)
  - 테스트:    가짜 함수
이 파일이 맡는 것: 묶음(batch) 나누기, 재시도, 결과 검증, 저장, 이어서 하기, 토큰·비용 집계.

이어서 하기: 같은 작품·모델에 같은 입력(input_hash)이 이미 저장돼 있으면 건너뛴다.
중간에 멈춰도 묶음마다 저장(commit)하므로 다시 실행하면 남은 것만 처리한다.
"""
from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert

from storysearcher.config import get_settings
from storysearcher.db import ContentEmbedding, session_scope
from storysearcher.embedding.inputs import EmbeddingInput, Splitter, Tokenizer, load_chunk_inputs, load_inputs

EmbedFn = Callable[[list[str]], list[list[float]]]
# 다시 시도해도 결과가 같을 오류(코드 문제)는 재시도하지 않는다
NO_RETRY = (NotImplementedError, TypeError, ValueError, KeyError, AttributeError, AssertionError)


class EmbedError(RuntimeError):
    """임베딩 실패. 메시지에서 API 키를 가린다."""


@dataclass
class EmbedPlan:
    inputs: list[EmbeddingInput]
    todo: list[EmbeddingInput]

    @property
    def tokens(self) -> int:
        return sum(i.tokens for i in self.todo)


def plan(model: str, tok: Tokenizer, content_ids: list[int] | None = None, limit: int | None = None) -> EmbedPlan:
    """할 일 계산. 이미 같은 입력으로 저장된 작품은 todo에서 뺀다. API 요청 없음."""
    with session_scope() as s:
        inputs = load_inputs(s, tok, content_ids=content_ids)
        done = dict(s.execute(select(ContentEmbedding.content_id, ContentEmbedding.input_hash)
                              .where(ContentEmbedding.model == model, ContentEmbedding.target_kind == "work",
                                     ContentEmbedding.chunk_index == 0)).all())
    todo = [i for i in inputs if done.get(i.content_id) != i.input_hash]
    return EmbedPlan(inputs, todo[:limit] if limit else todo)


@dataclass
class ChunkPlan(EmbedPlan):
    """D-049 조각 계획. stale: DB에는 있지만 지금 규칙으로는 생기지 않는 조각 (작품 id, 조각 번호)."""
    stale: list[tuple[int, int]] = field(default_factory=list)

    @property
    def works(self) -> int:
        return len({i.content_id for i in self.inputs})

    @property
    def consistent(self) -> bool:
        """DB의 조각이 지금 규칙(크기·겹침·원본)과 정확히 같은가. 평가 실행 전에 확인한다."""
        return not self.todo and not self.stale


def chunk_plan(model: str, tok: Tokenizer, size: int, overlap: int, splitter: Splitter | None = None,
               content_ids: list[int] | None = None, limit_works: int | None = None) -> ChunkPlan:
    """조각 할 일 계산. API 요청 없음. limit_works를 주면 할 일 중 앞쪽 작품 그만큼의 조각만(시험 실행용)."""
    with session_scope() as s:
        inputs = load_chunk_inputs(s, tok, size, overlap, splitter, content_ids=content_ids)
        q = (select(ContentEmbedding.content_id, ContentEmbedding.chunk_index, ContentEmbedding.input_hash)
             .where(ContentEmbedding.model == model, ContentEmbedding.target_kind == "chunk"))
        if content_ids:
            q = q.where(ContentEmbedding.content_id.in_(content_ids))
        done = {(cid, idx): h for cid, idx, h in s.execute(q).all()}
    todo = [i for i in inputs if done.get((i.content_id, i.chunk_index)) != i.input_hash]
    stale = sorted(set(done) - {(i.content_id, i.chunk_index) for i in inputs})
    if limit_works:
        keep = set(sorted({i.content_id for i in todo})[:limit_works])
        todo = [i for i in todo if i.content_id in keep]
    return ChunkPlan(inputs, todo, stale)


def delete_stale_chunks(model: str, keys: list[tuple[int, int]]) -> int:
    """지금 규칙으로는 생기지 않는 옛 조각 벡터를 지운다(조각 수가 줄었을 때)."""
    if not keys:
        return 0
    with session_scope() as s:
        res = s.execute(delete(ContentEmbedding).where(
            ContentEmbedding.model == model, ContentEmbedding.target_kind == "chunk",
            tuple_(ContentEmbedding.content_id, ContentEmbedding.chunk_index).in_(keys)))
        return res.rowcount


def _scrub(msg: str) -> str:
    key = get_settings().openai_api_key
    return msg.replace(key, "***") if key else msg


# 기다려도 풀리지 않는 429. OpenAI는 잔액·한도 부족에도 429를 쓰고, 본문 error.type/code로 구분한다
# (2026-12-02 실측: type=insufficient_quota, code=credit_balance_exhausted)
QUOTA_CODES = {"insufficient_quota", "credit_balance_exhausted"}
RETRY_STATUS = {408, 409, 429}  # 그 밖의 4xx(400 형식 오류, 401 키 오류 등)는 다시 보내도 같다


@dataclass
class HttpFailure:
    status: int
    type: str
    code: str
    message: str

    @property
    def is_quota(self) -> bool:
        return bool({self.type, self.code} & QUOTA_CODES)

    def __str__(self) -> str:
        label = " ".join(x for x in (self.type, self.code) if x)
        return f"HTTP {self.status}" + (f" {label}" if label else "") + (f": {self.message}" if self.message else "")


def http_failure(e: Exception) -> HttpFailure | None:
    """예외에 HTTP 응답이 붙어 있으면 상태 코드와 본문의 error 필드를 꺼낸다. 없으면(네트워크 오류 등) None.

    사용자 함수(embed_texts)가 httpx의 raise_for_status()로 올린 HTTPStatusError는 .response를 갖는다.
    """
    resp = getattr(e, "response", None)
    status = getattr(resp, "status_code", None)
    if not isinstance(status, int):
        return None
    try:
        err = resp.json().get("error") or {}
    except Exception:  # noqa: BLE001 - 본문이 JSON이 아닐 수 있다
        err = {}
    return HttpFailure(status, str(err.get("type") or ""), str(err.get("code") or ""), str(err.get("message") or ""))


def call_with_retry(fn: EmbedFn, texts: list[str], attempts: int = 5,
                    sleep: Callable[[float], None] = time.sleep, log: Callable[[str], None] = print) -> list[list[float]]:
    """일시적 오류(네트워크, 408·409·429, 5xx)는 2, 4, 8…초 기다렸다 다시 시도한다.

    다시 보내도 결과가 같은 오류는 바로 멈춘다: 코드 문제(NO_RETRY), 잔액·한도 부족 429, 그 밖의 4xx.
    """
    for attempt in range(1, attempts + 1):
        try:
            return fn(texts)
        except NO_RETRY:
            raise
        except Exception as e:  # noqa: BLE001 - 사용자 함수가 어떤 라이브러리 예외를 올릴지 모른다
            http = http_failure(e)
            if http is not None and http.is_quota:
                raise EmbedError(_scrub(f"잔액·한도 부족이라 재시도하지 않는다 ({http})")[:500]) from None
            if http is not None and http.status < 500 and http.status not in RETRY_STATUS:
                raise EmbedError(_scrub(f"다시 보내도 같은 오류라 재시도하지 않는다 ({http})")[:500]) from None
            if attempt == attempts:
                detail = str(http) if http is not None else f"{type(e).__name__}: {e}"
                raise EmbedError(_scrub(detail)[:500]) from None
            wait = 2 ** attempt
            reason = f"HTTP {http.status} {http.code}".rstrip() if http is not None else type(e).__name__
            log(f"  재시도 {attempt}/{attempts - 1}: {reason} → {wait}초 대기")
            sleep(wait)
    raise AssertionError("unreachable")


def validate(vectors: Sequence[Sequence[float]], n: int, dim: int) -> None:
    """저장 전에 계약(개수·차원·숫자)을 확인한다. 틀리면 그 묶음은 저장하지 않는다."""
    if len(vectors) != n:
        raise ValueError(f"벡터 개수 {len(vectors)} ≠ 입력 개수 {n}")
    for i, v in enumerate(vectors):
        if len(v) != dim:
            raise ValueError(f"{i}번 벡터 차원 {len(v)} ≠ {dim}")
        if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in v):
            raise ValueError(f"{i}번 벡터에 숫자가 아닌 값(NaN·inf 포함)이 있다")


def save(items: list[EmbeddingInput], vectors: list[list[float]], model: str, dim: int) -> None:
    rows = [dict(content_id=i.content_id, source_id=i.source_id, target_kind=i.target_kind,
                 chunk_index=i.chunk_index, model=model,
                 dim=dim, embedding=list(map(float, v)), input_hash=i.input_hash, input_tokens=i.tokens,
                 truncated=i.truncated) for i, v in zip(items, vectors)]
    stmt = insert(ContentEmbedding).values(rows)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_content_embeddings_key",
        set_={k: stmt.excluded[k] for k in ("source_id", "dim", "embedding", "input_hash", "input_tokens", "truncated")}
        | {"created_at": func.now()},
    )
    with session_scope() as s:
        s.execute(stmt)


def run(embed_fn: EmbedFn, model: str, dim: int, work: list[EmbeddingInput], batch_size: int = 64,
        min_interval: float = 0.5, price_per_m: float = 0.02, sleep: Callable[[float], None] = time.sleep,
        log: Callable[[str], None] = print) -> dict:
    """work를 batch_size씩 임베딩해 저장한다. 반환: 집계(counts)."""
    counts = {"model": model, "dim": dim, "todo": len(work), "embedded": 0, "batches": 0, "tokens": 0,
              "truncated": sum(i.truncated for i in work)}
    last = 0.0
    for b in range(0, len(work), batch_size):
        batch = work[b:b + batch_size]
        wait = min_interval - (time.monotonic() - last)  # 요청 사이 최소 간격
        if wait > 0:
            sleep(wait)
        last = time.monotonic()
        vectors = call_with_retry(embed_fn, [i.text for i in batch], sleep=sleep, log=log)
        validate(vectors, len(batch), dim)
        save(batch, vectors, model, dim)
        counts["embedded"] += len(batch)
        counts["batches"] += 1
        counts["tokens"] += sum(i.tokens for i in batch)
        log(f"  {counts['embedded']}/{len(work)} 저장 (토큰 누적 {counts['tokens']:,})")
    counts["est_cost_usd"] = round(counts["tokens"] / 1e6 * price_per_m, 4)
    return counts
