"""작품마다 임베딩할 입력 텍스트를 고른다 (D-036). 네트워크 요청 없음.

규칙
  1. 줄거리 섹션(kind=plot)이 150단어 이상이면 그것을 쓴다.
  2. 아니면 회차 요약(kind=episodes)을 쓴다.
  3. 어느 쪽이든 모델 입력 한도(토큰)를 넘으면 앞에서부터 한도까지만 남긴다(truncated=True).

토큰은 모델이 글을 세는 단위다. 영어는 대략 1단어 ≈ 1.3토큰이지만, 한도를 넘으면 API가 요청을 거부하므로
어림값이 아니라 그 모델의 토크나이저로 정확히 센다.
"""
from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import select

from storysearcher.config import get_settings
from storysearcher.db import Content, ContentSource

DEFAULT_MODEL = "text-embedding-3-small"
# 모델 한도는 8,192토큰(D-012). 토크나이저 차이·특수 토큰에 대비해 조금 낮게 둔다
MAX_INPUT_TOKENS = 8000
MIN_PLOT_WORDS = 150  # 정규화 판정 기준과 같다 (D-011, D-026)


class Tokenizer(Protocol):
    """encode/decode만 있으면 된다. 실제로는 tiktoken, 테스트에서는 가짜 토크나이저를 쓴다."""
    def encode(self, text: str) -> list[int]: ...
    def decode(self, tokens: list[int]) -> str: ...


@dataclass(frozen=True)
class Source:
    """content_sources 행 1개에서 필요한 값만."""
    source_id: int
    kind: str          # plot / episodes
    text: str
    word_count: int


@dataclass(frozen=True)
class EmbeddingInput:
    """모델에 실제로 넣을 텍스트 1개."""
    content_id: int
    source_id: int
    kind: str
    text: str
    tokens: int
    truncated: bool
    input_hash: str    # sha256(text). content_embeddings.input_hash와 비교해 재임베딩 여부를 정한다
    target_kind: str = "work"   # work=작품 단위 1벡터, chunk=조각 (D-049)
    chunk_index: int = 0        # 조각 번호(0부터). work는 0


def openai_tokenizer(model: str = DEFAULT_MODEL) -> Tokenizer:
    """OpenAI 모델의 토크나이저. 처음 한 번 인코딩 파일을 내려받아 data/tiktoken/에 캐시한다."""
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(get_settings().data_dir / "tiktoken"))
    import tiktoken

    try:
        return tiktoken.encoding_for_model(model)
    except KeyError:  # tiktoken이 모르는 모델 이름이면 v3 임베딩 모델과 같은 인코딩을 쓴다
        return tiktoken.get_encoding("cl100k_base")


def choose_source(plot: Source | None, episodes: Source | None) -> Source | None:
    """D-036 규칙 1·2. 줄거리 섹션이 충분하면 줄거리, 아니면 회차 요약."""
    if plot and plot.word_count >= MIN_PLOT_WORDS:
        return plot
    if episodes and episodes.text:
        return episodes
    return plot if plot and plot.text else None


def fit_to_limit(text: str, tok: Tokenizer, max_tokens: int = MAX_INPUT_TOKENS) -> tuple[str, int, bool]:
    """규칙 3. 반환: (잘린 텍스트, 토큰 수, 잘렸는가)."""
    ids = tok.encode(text)
    if len(ids) <= max_tokens:
        return text, len(ids), False
    cut = max_tokens
    while True:  # 토큰 경계에서 자른 뒤 다시 세면 수가 조금 달라질 수 있어 한도 안에 들 때까지 줄인다
        out = tok.decode(ids[:cut]).rstrip()
        n = len(tok.encode(out))
        if n <= max_tokens:
            return out, n, True
        cut -= max(1, n - max_tokens)


def build_input(content_id: int, plot: Source | None, episodes: Source | None, tok: Tokenizer,
                max_tokens: int = MAX_INPUT_TOKENS) -> EmbeddingInput | None:
    src = choose_source(plot, episodes)
    if src is None:
        return None
    text, n, truncated = fit_to_limit(src.text, tok, max_tokens)
    return EmbeddingInput(content_id=content_id, source_id=src.source_id, kind=src.kind, text=text, tokens=n,
                          truncated=truncated, input_hash=hashlib.sha256(text.encode("utf-8")).hexdigest())


def _load_sources(session, content_ids: list[int] | None = None) -> dict[int, dict[str, Source]]:
    """최종 코퍼스(in_corpus) 작품별 원본 {작품 id: {kind: Source}}."""
    q = (select(ContentSource.content_id, ContentSource.id, ContentSource.kind, ContentSource.text,
                ContentSource.word_count)
         .join(Content, Content.id == ContentSource.content_id)
         .where(Content.in_corpus))
    if content_ids:
        q = q.where(Content.id.in_(content_ids))
    by: dict[int, dict[str, Source]] = {}
    for cid, sid, kind, text, wc in session.execute(q):
        by.setdefault(cid, {})[kind] = Source(sid, kind, text or "", wc or 0)
    return by


def load_inputs(session, tok: Tokenizer, max_tokens: int = MAX_INPUT_TOKENS,
                content_ids: list[int] | None = None) -> list[EmbeddingInput]:
    """최종 코퍼스(in_corpus)의 입력 텍스트 목록. content_ids를 주면 그 작품만."""
    by = _load_sources(session, content_ids)
    out = []
    for cid in sorted(by):
        item = build_input(cid, by[cid].get("plot"), by[cid].get("episodes"), tok, max_tokens)
        if item:
            out.append(item)
    return out


# ── chunking 실험 (D-049) ─────────────────────────────────────────────
# 조각 위치 계산 split_into_chunks(chunking.py)는 사용자 직접 작성. 여기서는 위치를 받아 글로 바꾸는 배관만 한다.
Splitter = Callable[[int, int, int], list[tuple[int, int]]]


def _decode_span(tok: Tokenizer, ids: list[int]) -> str:
    """토큰 조각 → 글. 조각 경계에서 한 글자(예: é)의 바이트가 갈리면 깨진 글자(�) 대신 그 바이트를 버린다."""
    decode_bytes = getattr(tok, "decode_bytes", None)  # tiktoken에만 있다. 테스트용 가짜 토크나이저는 decode만
    if decode_bytes is not None:
        return decode_bytes(ids).decode("utf-8", errors="ignore").strip()
    return tok.decode(ids).strip()


def build_chunks(content_id: int, plot: Source | None, episodes: Source | None, tok: Tokenizer,
                 size: int, overlap: int, splitter: Splitter) -> list[EmbeddingInput]:
    """D-049: Baseline과 같은 원본(D-036 규칙 1·2)을 자르지 않은 전체로 조각낸다. 빈 조각은 건너뛴다(번호는 위치 순서)."""
    if size > MAX_INPUT_TOKENS:
        raise ValueError(f"조각 크기 {size}가 모델 입력 한도 {MAX_INPUT_TOKENS}보다 크다")
    src = choose_source(plot, episodes)
    if src is None:
        return []
    ids = tok.encode(src.text)
    out = []
    for idx, (start, end) in enumerate(splitter(len(ids), size, overlap)):
        text = _decode_span(tok, ids[start:end])
        if not text:
            continue
        out.append(EmbeddingInput(content_id=content_id, source_id=src.source_id, kind=src.kind, text=text,
                                  tokens=len(tok.encode(text)), truncated=False,
                                  input_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                                  target_kind="chunk", chunk_index=idx))
    return out


def load_chunk_inputs(session, tok: Tokenizer, size: int, overlap: int, splitter: Splitter | None = None,
                      content_ids: list[int] | None = None) -> list[EmbeddingInput]:
    """최종 코퍼스 전체의 조각 목록(작품 id, 조각 번호 순). splitter를 주지 않으면 사용자 함수 split_into_chunks."""
    if splitter is None:
        from storysearcher.embedding.chunking import split_into_chunks
        splitter = split_into_chunks
    by = _load_sources(session, content_ids)
    out = []
    for cid in sorted(by):
        out += build_chunks(cid, by[cid].get("plot"), by[cid].get("episodes"), tok, size, overlap, splitter)
    return out
