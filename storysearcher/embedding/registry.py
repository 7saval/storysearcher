"""모델 이름 → 차원·임베딩 함수 (Claude 작성, AI 보조).

OpenAI(api.py, 사용자 직접 작성)와 로컬 모델(local.py)을 같은 모양으로 꺼내 쓰게 한다.
CLI(embed, eval-run, search)는 이 파일만 보고 모델을 고른다.
"""
from __future__ import annotations

from collections.abc import Callable

from storysearcher.embedding.api import DIMENSIONS as API_DIMENSIONS
from storysearcher.embedding.local import LOCAL_DIMENSIONS

EmbedFn = Callable[[list[str]], list[list[float]]]


def is_local(model: str) -> bool:
    return model in LOCAL_DIMENSIONS


def dimension(model: str) -> int:
    if model in API_DIMENSIONS:
        return API_DIMENSIONS[model]
    if model in LOCAL_DIMENSIONS:
        return LOCAL_DIMENSIONS[model]
    raise KeyError(f"차원을 모르는 모델: {model} (embedding/api.py DIMENSIONS 또는 local.py LOCAL_DIMENSIONS)")


def known_models() -> list[str]:
    return [*API_DIMENSIONS, *LOCAL_DIMENSIONS]


def embed_fn(model: str) -> EmbedFn:
    if is_local(model):
        from storysearcher.embedding.local import embed_texts_local
        return lambda texts: embed_texts_local(texts, model)
    from storysearcher.embedding.api import embed_texts
    return lambda texts: embed_texts(texts, model)
