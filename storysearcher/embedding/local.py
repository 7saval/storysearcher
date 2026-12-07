"""로컬 임베딩 모델 (Q-207 실험 B, D-044): bge-m3를 내 GPU에서 돌린다. 외부 API 요청 없음.

Claude 작성 부분(AI 보조). 계약은 api.embed_texts와 같다.
  - 입력: 글 목록. 출력: 같은 순서·같은 개수의 벡터, 길이는 LOCAL_DIMENSIONS[model].
  - 벡터는 길이 1로 정규화한다(normalize_embeddings). 검색은 코사인 거리라 정규화 여부와 순위는 무관하다.

처음 부를 때 모델 파일(bge-m3 약 2.3GB, 추정)을 Hugging Face에서 내려받아 사용자 캐시(~/.cache/huggingface)에 둔다.
입력 텍스트는 OpenAI 실행과 같은 규칙으로 고른 것을 그대로 쓴다(inputs.py, 비교 통제).
bge-m3의 입력 한도는 8,192토큰(자기 토크나이저 기준)이고, 넘는 부분은 모델이 뒤를 자른다. 그 수는 over_limit로 센다.
"""
from __future__ import annotations

from functools import lru_cache

LOCAL_DIMENSIONS = {"BAAI/bge-m3": 1024}
MAX_SEQ_LENGTH = {"BAAI/bge-m3": 8192}
ENCODE_BATCH = 8  # GPU 1회에 넣을 글 수(RTX 3060 12GB, 긴 글 8,192토큰 기준으로 보수적으로)


@lru_cache
def _model(model: str):
    import torch
    from sentence_transformers import SentenceTransformer

    if model not in LOCAL_DIMENSIONS:
        raise ValueError(f"모르는 로컬 모델: {model}")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    kwargs = {"model_kwargs": {"torch_dtype": torch.float16}} if device == "cuda" else {}
    m = SentenceTransformer(model, device=device, **kwargs)
    m.max_seq_length = MAX_SEQ_LENGTH[model]
    return m


def embed_texts_local(texts: list[str], model: str = "BAAI/bge-m3") -> list[list[float]]:
    if not texts:
        raise ValueError("빈 입력")
    vecs = _model(model).encode(texts, batch_size=ENCODE_BATCH, normalize_embeddings=True,
                                convert_to_numpy=True, show_progress_bar=False)
    return [[float(x) for x in v] for v in vecs]


def over_limit(texts: list[str], model: str = "BAAI/bge-m3") -> int:
    """모델 자기 토크나이저 기준으로 입력 한도를 넘어 잘리게 될 글 수."""
    tok = _model(model).tokenizer
    limit = MAX_SEQ_LENGTH[model]
    return sum(len(tok(t, add_special_tokens=True, truncation=False)["input_ids"]) > limit for t in texts)
