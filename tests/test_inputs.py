"""D-036 입력 텍스트 선택 규칙 테스트 (Claude 작성). 실행: uv run pytest tests/test_inputs.py"""
import pytest

from storysearcher.embedding.inputs import Source, build_input, choose_source, fit_to_limit


class WordTokenizer:
    """테스트용 가짜 토크나이저: 단어 1개 = 토큰 1개."""
    def __init__(self):
        self.vocab: dict[str, int] = {}
        self.inv: dict[int, str] = {}

    def encode(self, text):
        out = []
        for w in text.split():
            if w not in self.vocab:
                self.vocab[w] = len(self.vocab)
                self.inv[self.vocab[w]] = w
            out.append(self.vocab[w])
        return out

    def decode(self, ids):
        return " ".join(self.inv[i] for i in ids)


def words(n, prefix="w"):
    return " ".join(f"{prefix}{i}" for i in range(n))


def test_plot_preferred_when_long_enough():
    plot = Source(1, "plot", words(200), 200)
    eps = Source(2, "episodes", words(5000, "e"), 5000)
    assert choose_source(plot, eps) is plot


def test_episodes_used_when_plot_short():
    plot = Source(1, "plot", words(100), 100)
    eps = Source(2, "episodes", words(5000, "e"), 5000)
    assert choose_source(plot, eps) is eps


def test_short_plot_kept_when_no_episodes():
    plot = Source(1, "plot", words(100), 100)
    assert choose_source(plot, None) is plot
    assert choose_source(None, None) is None


def test_no_truncation_under_limit():
    text, n, truncated = fit_to_limit(words(50), WordTokenizer(), max_tokens=100)
    assert (n, truncated) == (50, False)
    assert text == words(50)


def test_truncates_from_the_front():
    text, n, truncated = fit_to_limit(words(300), WordTokenizer(), max_tokens=100)
    assert (n, truncated) == (100, True)
    assert text == words(100)  # 앞부분이 남는다


def test_build_input_records_source_and_hash():
    tok = WordTokenizer()
    item = build_input(7, Source(1, "plot", words(100), 100), Source(2, "episodes", words(300, "e"), 300),
                       tok, max_tokens=120)
    assert (item.content_id, item.source_id, item.kind) == (7, 2, "episodes")
    assert item.truncated and item.tokens == 120
    same = build_input(7, Source(1, "plot", words(100), 100), Source(2, "episodes", words(300, "e"), 300),
                       tok, max_tokens=120)
    assert item.input_hash == same.input_hash  # 같은 입력이면 같은 해시 → 재임베딩 건너뜀


def test_real_tokenizer_respects_limit():
    """실제 tiktoken으로 한도를 지키는지. 인코딩 파일을 받을 수 없는 환경이면 건너뛴다."""
    from storysearcher.embedding.inputs import openai_tokenizer
    try:
        tok = openai_tokenizer()
    except Exception as e:  # 네트워크 없음 등
        pytest.skip(f"tiktoken 사용 불가: {type(e).__name__}")
    long_text = "The detective walks into the rain-soaked city. " * 3000
    text, n, truncated = fit_to_limit(long_text, tok, max_tokens=8000)
    assert truncated and n <= 8000
    assert len(tok.encode(text)) == n
