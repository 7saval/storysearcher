"""chunking 배관 테스트 (Claude 작성, D-049). 실행: uv run pytest tests/test_chunk_pipeline.py

조각 위치 계산은 사용자 직접 작성(split_into_chunks)이라, 여기서는 가짜 splitter를 넣어 배관만 검사한다.
DB 테스트는 로컬 DB(docker)에 모델 이름 'test-fake-4'로 쓰고 전후에 지운다. DB에 접속할 수 없으면 건너뛴다.
"""
import pytest
from sqlalchemy import delete, select, text

from storysearcher.db import Content, ContentEmbedding, session_scope
from storysearcher.embedding.inputs import MAX_INPUT_TOKENS, Source, build_chunks, openai_tokenizer
from storysearcher.pipeline import embed as emb
from storysearcher.search import vector as vs
from tests.test_inputs import WordTokenizer, words

MODEL, DIM = "test-fake-4", 4


def fixed(spans):
    """토큰 수와 상관없이 정해진 위치를 돌려주는 가짜 splitter(끝은 글 길이로 자른다)."""
    return lambda n, size, overlap: [(s, min(e, n)) for s, e in spans if s < n]


def windows(size_):
    """겹침 없이 size_씩 자르는 가짜 splitter."""
    return lambda n, size, overlap: [(s, min(s + size_, n)) for s in range(0, n, size_)]


# ── 단위 테스트 (DB 없음) ──────────────────────────────────────────

def test_chunks_use_full_text_without_truncation():
    tok = WordTokenizer()
    long_episodes = Source(2, "episodes", words(MAX_INPUT_TOKENS + 500), MAX_INPUT_TOKENS + 500)
    out = build_chunks(7, None, long_episodes, tok, 500, 0, windows(500))
    assert len(out) == (MAX_INPUT_TOKENS + 500 + 499) // 500          # 한도 뒤쪽도 조각이 된다
    assert out[-1].text.split()[-1] == f"w{MAX_INPUT_TOKENS + 499}"
    assert all(i.target_kind == "chunk" and not i.truncated and i.source_id == 2 for i in out)
    assert [i.chunk_index for i in out] == list(range(len(out)))


def test_chunks_follow_same_source_rule_as_baseline():
    tok = WordTokenizer()
    plot = Source(1, "plot", words(200, "p"), 200)            # 150단어 이상 → 줄거리를 쓴다
    episodes = Source(2, "episodes", words(900, "e"), 900)
    out = build_chunks(7, plot, episodes, tok, 500, 0, windows(100))
    assert {i.kind for i in out} == {"plot"} and len(out) == 2
    assert out[0].text == words(100, "p") and out[0].tokens == 100


def test_chunk_text_matches_spans_and_overlap():
    tok = WordTokenizer()
    plot = Source(1, "plot", words(300), 300)
    out = build_chunks(7, plot, None, tok, 500, 50, fixed([(0, 200), (150, 300)]))
    assert out[0].text.split()[-1] == "w199" and out[1].text.split()[0] == "w150"
    assert out[0].input_hash != out[1].input_hash


def test_no_source_means_no_chunks_and_size_limit():
    tok = WordTokenizer()
    assert build_chunks(7, None, None, tok, 500, 50, windows(10)) == []
    with pytest.raises(ValueError):
        build_chunks(7, Source(1, "plot", words(10), 10), None, tok, MAX_INPUT_TOKENS + 1, 0, windows(10))


def test_real_tokenizer_boundary_does_not_leave_broken_characters():
    try:
        tok = openai_tokenizer()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"tiktoken 사용 불가: {type(e).__name__}")
    text_ = "Le Père Goriot — Balzac. " * 40 + "doppelgänger 도플갱어 " * 40
    out = build_chunks(7, Source(1, "plot", text_, 400), None, tok, 500, 0, windows(7))
    assert out and all("�" not in i.text for i in out)


# ── DB 테스트 ─────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def ids():
    try:
        with session_scope() as s:
            s.execute(text("SELECT 1"))
            rows = s.scalars(select(Content.id).where(Content.in_corpus).order_by(Content.id).limit(3)).all()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"DB 사용 불가: {type(e).__name__}")
    return list(rows)


@pytest.fixture(autouse=True)
def clean():
    def wipe():
        try:
            with session_scope() as s:
                s.execute(delete(ContentEmbedding).where(ContentEmbedding.model == MODEL))
        except Exception:  # noqa: BLE001
            pass
    wipe()
    yield
    wipe()


def vec_by_key(mapping):
    """(작품 순번, 조각 번호) → 벡터를 정해 두고, 입력 순서대로 꺼내 주는 가짜 임베딩 함수를 만든다."""
    def make(items):
        it = iter([mapping(i) for i in items])
        return lambda texts: [next(it) for _ in texts]
    return make


def test_chunk_plan_resume_stale_and_search(ids):
    tok = openai_tokenizer()
    three = fixed([(0, 20), (20, 40), (40, 60)])
    p = emb.chunk_plan(MODEL, tok, 500, 0, three, content_ids=ids)
    assert len(p.todo) == 9 and p.works == 3 and not p.stale and not p.consistent
    a, b, c = ids
    # 작품 a: 조각 2가 질의 [1,0,0,0]과 같은 방향 / 작품 b: 조각 0이 조금 비슷 / 작품 c: 모두 반대쪽
    table = {(a, 2): [1.0, 0, 0, 0], (b, 0): [1.0, 1.0, 0, 0]}
    vec = lambda i: table.get((i.content_id, i.chunk_index), [0, 0, 1.0, 0] if i.content_id != c else [-1.0, 0, 0, 0])
    emb.run(vec_by_key(vec)(p.todo), MODEL, DIM, p.todo, batch_size=4, min_interval=0,
            sleep=lambda s: None, log=lambda m: None)
    assert emb.chunk_plan(MODEL, tok, 500, 0, three, content_ids=ids).consistent      # 이어서 하기: 할 일 0

    with session_scope() as s:
        hits = vs.search_chunks_by_vector(s, [1.0, 0, 0, 0], MODEL, DIM, k=10)
        assert [h.content_id for h in hits] == [a, b, c]                  # 작품마다 한 번씩, 최고점 순
        assert [h.chunk_index for h in hits][:2] == [2, 0]                # 가장 가까운 조각 번호
        assert hits[0].distance == pytest.approx(0.0, abs=1e-6)
        assert len(vs.search_chunks_by_vector(s, [1.0, 0, 0, 0], MODEL, DIM, k=2)) == 2
        assert a not in [h.content_id for h in vs.search_chunks_by_vector(s, [1.0, 0, 0, 0], MODEL, DIM,
                                                                           exclude_ids=[a])]
        # 작품 벡터 검색(Baseline)은 조각 행을 보지 않는다
        assert vs.search_by_vector(s, [1.0, 0, 0, 0], MODEL, DIM) == []

    # 규칙이 바뀌어 조각이 2개로 줄면, 3번째 조각은 옛 조각(stale)이다
    two = fixed([(0, 20), (20, 40)])
    p2 = emb.chunk_plan(MODEL, tok, 500, 0, two, content_ids=ids)
    assert not p2.todo and sorted(p2.stale) == sorted((x, 2) for x in ids) and not p2.consistent
    assert emb.delete_stale_chunks(MODEL, p2.stale) == 3
    assert emb.chunk_plan(MODEL, tok, 500, 0, two, content_ids=ids).consistent


def test_limit_works_takes_whole_works(ids):
    p = emb.chunk_plan(MODEL, openai_tokenizer(), 500, 0, fixed([(0, 20), (20, 40)]), content_ids=ids, limit_works=2)
    assert len({i.content_id for i in p.todo}) == 2 and len(p.todo) == 4


def test_work_query_searches_chunks_and_excludes_itself(ids):
    a, b, _ = ids
    tok = openai_tokenizer()
    # 작품 a의 작품 벡터(Baseline)를 저장하고, 조각은 a·b 모두 저장
    wp = emb.plan(MODEL, tok, content_ids=[a])
    emb.run(lambda texts: [[1.0, 0, 0, 0]] * len(texts), MODEL, DIM, wp.todo, min_interval=0,
            sleep=lambda s: None, log=lambda m: None)
    cp = emb.chunk_plan(MODEL, tok, 500, 0, fixed([(0, 20)]), content_ids=[a, b])
    emb.run(lambda texts: [[1.0, 0, 0, 0]] * len(texts), MODEL, DIM, cp.todo, min_interval=0,
            sleep=lambda s: None, log=lambda m: None)
    with session_scope() as s:
        hits = vs.search_chunks_by_work(s, a, MODEL, DIM)
        assert [h.content_id for h in hits] == [b]                        # 자기 자신(a)의 조각은 빠진다
        with pytest.raises(LookupError):                                  # 작품 벡터가 없으면 멈춘다
            vs.search_chunks_by_work(s, b, MODEL, DIM)
