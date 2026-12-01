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
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from storysearcher.config import get_settings
from storysearcher.db import ContentEmbedding, session_scope
from storysearcher.embedding.inputs import EmbeddingInput, Tokenizer, load_inputs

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


def _scrub(msg: str) -> str:
    key = get_settings().openai_api_key
    return msg.replace(key, "***") if key else msg


def call_with_retry(fn: EmbedFn, texts: list[str], attempts: int = 5,
                    sleep: Callable[[float], None] = time.sleep, log: Callable[[str], None] = print) -> list[list[float]]:
    """일시적 오류(네트워크, 429, 5xx 등)는 2, 4, 8…초 기다렸다 다시 시도한다."""
    for attempt in range(1, attempts + 1):
        try:
            return fn(texts)
        except NO_RETRY:
            raise
        except Exception as e:  # noqa: BLE001 - 사용자 함수가 어떤 라이브러리 예외를 올릴지 모른다
            if attempt == attempts:
                raise EmbedError(_scrub(f"{type(e).__name__}: {e}")[:500]) from None
            wait = 2 ** attempt
            log(f"  재시도 {attempt}/{attempts - 1}: {type(e).__name__} → {wait}초 대기")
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
    rows = [dict(content_id=i.content_id, source_id=i.source_id, target_kind="work", chunk_index=0, model=model,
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
