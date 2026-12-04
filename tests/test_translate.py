"""Q-207 실험 A 번역 단계 테스트 (Claude 작성). API 요청 없음: 번역 함수는 가짜를 넣는다."""
import pytest

from storysearcher.evaluation import queries as Q
from storysearcher.evaluation import translate as TR

MD = """
| ID  | 유형  | 제목 | 메모 |
| --- | --- | --- | --- |
| W01 | 영화  | Parasite |  |

| ID  | 언어  | 질의 | 제외  | 짝   | 메모  |
| --- | --- | --- | --- | --- | --- |
| N01 | 한국어 | 도플갱어 소재의 작품 |  | N11 |  |
| N02 | 한국어 | 탈출하는 이야기인데 시즌제 빼고 | O |  |  |
| N11 | 영어  | Works featuring a doppelgänger theme |  | N01 |  |
"""
FAKE = {"도플갱어 소재의 작품": "Works about doppelgangers",
        "탈출하는 이야기인데 시즌제 빼고": "Escape stories, excluding multi-season TV series"}


def record(qs):
    items = TR.translate_queries(qs, lambda t: FAKE[t])
    return TR.build_record(items, "fake-model", "sha")


def test_targets_only_korean_text_queries():
    assert [q.id for q in TR.targets(Q.parse(MD))] == ["N01", "N02"]


def test_translate_calls_once_per_korean_query():
    calls = []
    items = TR.translate_queries(Q.parse(MD), lambda t: calls.append(t) or FAKE[t])
    assert calls == ["도플갱어 소재의 작품", "탈출하는 이야기인데 시즌제 빼고"]
    assert items["N01"] == {"source": "도플갱어 소재의 작품", "en": "Works about doppelgangers"}


def test_apply_replaces_only_korean_text_and_keeps_everything_else():
    qs = Q.parse(MD)
    out = TR.apply(qs, record(qs))
    by = {q.id: q for q in out}
    assert by["N01"].text == "Works about doppelgangers"
    assert by["N02"].text.startswith("Escape") and by["N02"].exclusion and by["N02"].lang == "한국어"
    assert by["N11"].text == "Works featuring a doppelgänger theme"   # 영어 질의는 그대로
    assert by["W01"].text == "Parasite"                               # 작품 질의는 그대로
    assert [q.id for q in out] == [q.id for q in qs]                 # 순서 유지
    assert qs[1].text == "도플갱어 소재의 작품"                        # 입력은 바뀌지 않는다


def test_apply_stops_when_source_differs_or_missing():
    qs = Q.parse(MD)
    rec = record(qs)
    rec["items"]["N01"]["source"] = "다른 문장"
    with pytest.raises(ValueError, match="원문"):
        TR.apply(qs, rec)
    rec = record(qs)
    del rec["items"]["N02"]
    with pytest.raises(ValueError, match="없는"):
        TR.apply(qs, rec)


def test_save_and_load_roundtrip(tmp_path):
    qs = Q.parse(MD)
    path = tmp_path / "t.json"
    TR.save(record(qs), path)
    loaded = TR.load(path)
    assert loaded["items"]["N02"]["en"] == FAKE["탈출하는 이야기인데 시즌제 빼고"]
    assert loaded["prompt_sha256"] == TR.prompt_sha256() and loaded["model"] == "fake-model"
