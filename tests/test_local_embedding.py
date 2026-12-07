"""로컬 임베딩(bge-m3)과 모델 등록부.

등록부 테스트는 모델을 내려받지 않는다.
실제 모델 테스트: STORYSEARCHER_LOCAL=1 uv run pytest tests/test_local_embedding.py
  (처음 한 번 모델 약 2.3GB 다운로드, GPU 사용)
"""
import math
import os

import pytest

from storysearcher.embedding import registry


def test_dimension_lookup():
    assert registry.dimension("text-embedding-3-small") == 1536
    assert registry.dimension("BAAI/bge-m3") == 1024
    with pytest.raises(KeyError):
        registry.dimension("no-such-model")


def test_is_local():
    assert registry.is_local("BAAI/bge-m3")
    assert not registry.is_local("text-embedding-3-small")


live = pytest.mark.skipif(os.environ.get("STORYSEARCHER_LOCAL") != "1", reason="STORYSEARCHER_LOCAL=1일 때만")


@live
def test_bge_m3_contract_and_multilingual():
    fn = registry.embed_fn("BAAI/bge-m3")
    texts = ["A man throws a party every day to meet the woman he loves",
             "한 남자가 사랑하는 여자를 만나기 위해 매일 파티를 여는 이야기",
             "A giant monster attacks a city"]
    vecs = fn(texts)
    assert len(vecs) == 3 and all(len(v) == 1024 for v in vecs)
    assert all(math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, abs_tol=1e-2) for v in vecs)  # 정규화(fp16 오차 허용)
    cos = lambda a, b: sum(x * y for x, y in zip(a, b))
    # 같은 뜻의 영어·한국어 문장이 다른 뜻의 영어 문장보다 가까워야 한다
    assert cos(vecs[0], vecs[1]) > cos(vecs[0], vecs[2])
