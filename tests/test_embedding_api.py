"""임베딩 API 함수 채점용 테스트 (Claude 작성, 구현은 사용자).

실제 OpenAI API를 부르므로 기본 실행에서는 건너뛴다. 실행:
  STORYSEARCHER_LIVE=1 uv run pytest tests/test_embedding_api.py
(PowerShell: $env:STORYSEARCHER_LIVE='1'; uv run pytest tests/test_embedding_api.py)
"""
import os

import pytest

from storysearcher.config import get_settings
from storysearcher.embedding.api import DEFAULT_MODEL, DIMENSIONS, embed_texts

pytestmark = pytest.mark.skipif(os.environ.get("STORYSEARCHER_LIVE") != "1",
                                reason="실제 API 호출. STORYSEARCHER_LIVE=1일 때만 실행")


def test_key_configured():
    assert get_settings().openai_api_key, "루트 .env에 OPENAI_API_KEY가 없다"


def test_shape_and_order():
    texts = ["A poor family infiltrates a wealthy household.", "Astronauts travel through a wormhole.",
             "A poor family infiltrates a wealthy household."]
    vecs = embed_texts(texts)
    assert len(vecs) == 3                                        # 개수 유지
    assert all(len(v) == DIMENSIONS[DEFAULT_MODEL] for v in vecs)  # 1536차원
    assert all(isinstance(x, float) for x in vecs[0][:10])
    # 같은 글(0번, 2번)은 거의 같은 벡터 → 순서가 섞이지 않았다는 확인
    diff_same = sum(abs(a - b) for a, b in zip(vecs[0], vecs[2]))
    diff_other = sum(abs(a - b) for a, b in zip(vecs[0], vecs[1]))
    assert diff_same < diff_other
