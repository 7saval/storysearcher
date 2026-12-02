"""⑧·⑨ 평가 도구 테스트 (Claude 작성): 질의셋 로더, 실행 저장, 라벨링 CSV, 자동 점검.

API 요청 없음. DB가 필요한 테스트는 DB에 접속할 수 없으면 건너뛰고, 만든 평가 실행은 테스트 후 지운다.
"""
import csv

import pytest
from sqlalchemy import delete, select, text

from storysearcher.db import Content, EvaluationRun, session_scope
from storysearcher.evaluation import audit as AU
from storysearcher.evaluation import labels as LB
from storysearcher.evaluation import queries as Q
from storysearcher.evaluation import runner
from storysearcher.search.vector import Hit

MD = """
| ID  | 유형  | 제목 | 메모 |
| --- | --- | --- | --- |
| W01 | 영화  | Parasite |  |
| W02 | 소설  | The Great Gatsby | 영화도 있음 |

| ID  | 언어  | 질의 | 제외  | 짝   | 메모  |
| --- | --- | --- | --- | --- | --- |
| 예1  | 한국어 | 설명용 예시 행 |     | 예2  |     |
| N01 | 한국어 | 시간을 되돌리는 이야기인데 연애는 빼고 | O | N11 |  |
| N11 | 영어  | A story about time travel |  | N01 |  |
"""


def test_parse_reads_only_w_and_n_rows():
    qs = Q.parse(MD)
    assert [q.id for q in qs] == ["W01", "W02", "N01", "N11"]           # '예1'은 건너뛴다
    assert qs[1].kind == "work" and qs[1].work_type == "book" and qs[1].text == "The Great Gatsby"
    assert qs[2].kind == "text" and qs[2].exclusion and qs[2].pair == "N11" and qs[2].lang == "한국어"
    assert not qs[3].exclusion


def test_parse_rejects_bad_rows():
    with pytest.raises(ValueError):
        Q.parse("| W01 | 만화 | Something | |")                           # 모르는 유형
    with pytest.raises(ValueError):
        Q.parse("| W01 | 영화 | A | |\n| W01 | 영화 | B | |")              # ID 중복


def test_real_query_file_parses():
    qs = Q.load()
    assert len(qs) == 50
    assert sum(q.kind == "work" for q in qs) == 30 and sum(q.exclusion for q in qs) == 4


@pytest.fixture(scope="module")
def db():
    try:
        with session_scope() as s:
            s.execute(text("SELECT 1"))
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"DB 사용 불가: {type(e).__name__}")


def test_resolve_same_title_by_type(db):
    with session_scope() as s:
        movie, book = (s.scalar(select(Content.id).where(Content.in_corpus, Content.type == t,
                                                          Content.title == "The Great Gatsby"))
                       for t in ("movie", "book"))
        [q] = Q.resolve(s, [Q.EvalQuery("W25", "work", "The Great Gatsby", work_type="book")])
        assert q.content_id == book and book != movie
        with pytest.raises(LookupError):
            Q.resolve(s, [Q.EvalQuery("W99", "work", "No Such Title 12345", work_type="movie")])


def test_save_and_load_run(db):
    with session_scope() as s:
        ids = s.scalars(select(Content.id).where(Content.in_corpus).order_by(Content.id).limit(3)).all()
    out = runner.RunOutput({"W01": [Hit(1, ids[1], "movie", "b", None, 0.1), Hit(2, ids[2], "movie", "c", None, 0.3)],
                            "N01": [Hit(1, ids[0], "movie", "a", None, 0.2)]}, query_tokens=7)
    run_id = runner.save_run(out, query_set="test", query_set_sha256="0" * 64, strategy="test", model="test-fake-4",
                             params={"k": 2})
    try:
        with session_scope() as s:
            run, ranked = runner.load_run(s, run_id)
            assert ranked == {"W01": [ids[1], ids[2]], "N01": [ids[0]]}
            assert run.query_tokens == 7 and run.params == {"k": 2}
    finally:
        with session_scope() as s:
            s.execute(delete(EvaluationRun).where(EvaluationRun.id == run_id))


def _rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def test_pool_adds_only_new_pairs_and_keeps_scores(db, tmp_path):
    path = tmp_path / "labels.csv"
    with session_scope() as s:
        ids = s.scalars(select(Content.id).where(Content.in_corpus).order_by(Content.id).limit(4)).all()
        qs = [Q.EvalQuery("N01", "text", "아무 질의"), Q.EvalQuery("N02", "text", "다른 질의")]
        assert LB.pool(s, qs, [{"N01": [ids[0], ids[1]]}], path=path) == (0, 2, 0)
        rows = _rows(path)
        assert list(rows[0]) == LB.COLUMNS
        assert "순위" not in rows[0] and "유사도" not in rows[0]             # 순위·점수는 숨긴다
        # 사용자가 채점했다고 가정
        for r in rows:
            r["점수"], r["메모"] = "3", "직접 쓴 메모"
        LB._write_rows(path, rows)
        # 두 번째 실행: 겹치는 1건은 건너뛰고 새 쌍만 추가
        assert LB.pool(s, qs, [{"N01": [ids[1], ids[2]], "N02": [ids[3]]}], path=path) == (2, 2, 0)
    rows = _rows(path)
    assert len(rows) == 4
    kept = [r for r in rows if r["점수"] == "3"]
    assert len(kept) == 2 and all(r["메모"] == "직접 쓴 메모" for r in kept)
    assert [r["질의ID"] for r in rows] == sorted(r["질의ID"] for r in rows)  # 질의별로 모여 있다


def test_pool_repairs_fixed_columns_broken_by_excel(db, tmp_path):
    """엑셀이 cp949로 저장해 글자가 '?'가 되고 제목이 날짜로 바뀐 경우: 고정 칸만 복구, 사용자 칸은 보존."""
    path = tmp_path / "labels.csv"
    with session_scope() as s:
        ids = s.scalars(select(Content.id).where(Content.in_corpus).order_by(Content.id).limit(2)).all()
        qs = [Q.EvalQuery("N11", "text", "Works featuring a doppelgänger theme")]
        LB.pool(s, qs, [{"N11": list(ids)}], path=path)
        rows = _rows(path)
        original = {r["작품id"]: (r["제목"], r["줄거리 앞부분"]) for r in rows}
        rows[0]["제목"], rows[0]["질의"], rows[0]["줄거리 앞부분"] = "2009-01-01", "Works featuring a doppelg?nger theme", "?"
        rows[0]["점수"], rows[0]["각색"], rows[0]["메모"] = "2", "", "직접 쓴 메모"
        rows[1]["점수"] = "0"
        _write_label_csv(path, rows, encoding="cp949")
        # 새 행 0, 복구 2: 0행은 직접 망가뜨렸고, 1행도 cp949 저장에서 질의의 'ä'가 '?'로 바뀌었다
        assert LB.pool(s, qs, [], path=path) == (2, 0, 2)
    fixed = _rows(path)                                                     # UTF-8(BOM)로 다시 저장됨
    assert {r["작품id"]: (r["제목"], r["줄거리 앞부분"]) for r in fixed} == original
    assert all(r["질의"] == "Works featuring a doppelgänger theme" for r in fixed)
    assert {r["작품id"]: (r["점수"], r["메모"]) for r in fixed} == {rows[0]["작품id"]: ("2", "직접 쓴 메모"),
                                                                    rows[1]["작품id"]: ("0", "")}


def test_pool_rejects_unknown_query(db, tmp_path):
    with session_scope() as s:
        with pytest.raises(ValueError):
            LB.pool(s, [Q.EvalQuery("N01", "text", "q")], [{"N99": [1]}], path=tmp_path / "x.csv")


def _write_label_csv(path, rows, encoding="utf-8-sig"):
    # errors="replace": 엑셀처럼 cp949에 없는 글자는 '?'로 바꿔 저장한다
    with open(path, "w", encoding=encoding, errors="replace", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LB.COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({c: "" for c in LB.COLUMNS} | r)


def test_read_labels_scores_adaptations_and_unscored(tmp_path):
    path = tmp_path / "labels.csv"
    _write_label_csv(path, [{"질의ID": "W25", "작품id": "387", "점수": "3", "각색": "O"},
                            {"질의ID": "W25", "작품id": "10", "점수": "1"},
                            {"질의ID": "W25", "작품id": "11", "점수": ""}], encoding="cp949")  # 엑셀이 cp949로 저장한 경우
    lab = LB.read_labels(path)
    assert lab.scores == {"W25": {387: 3, 10: 1}}
    assert lab.adaptations == {"W25": {387}}
    assert lab.unscored == 1


@pytest.mark.parametrize("bad", [{"점수": "4"}, {"점수": "2.5"}, {"점수": "1", "각색": "maybe"}])
def test_read_labels_rejects_bad_values(tmp_path, bad):
    path = tmp_path / "labels.csv"
    _write_label_csv(path, [{"질의ID": "W01", "작품id": "1"} | bad])
    with pytest.raises(ValueError):
        LB.read_labels(path)


def test_base_title():
    assert AU.base_title("The Great Gatsby (2013 film)") == AU.base_title("The Great Gatsby") == "great gatsby"
    assert AU.base_title("Les Misérables (2012 film)") == "les misérables"
    assert AU.base_title("Dune: Part Two") == "dune"
    assert AU.base_title("Memento (film)") == "memento"


def _works():
    W = AU.Work
    return {1: W(1, "book", "The Great Gatsby", ("US",), 50), 2: W(2, "movie", "The Great Gatsby (2013 film)", ("US",), 40),
            3: W(3, "movie", "Parasite", ("KR",), 90), 4: W(4, "movie", "Oldboy", ("KR",), 60),
            5: W(5, "series", "Squid Game", ("KR",), 80), 6: W(6, "movie", "Alien", ("US", "GB"), 70),
            7: W(7, "movie", "Amelie", ("FR",), 30), 8: W(8, "book", "Ulysses", ("IE",), 20)}


def test_popularity_percentile_within_type():
    pct = AU.popularity_percentiles(_works())
    # 영화 5편 sitelinks 30, 40, 60, 70, 90 → 백분위 0.2 ~ 1.0
    assert pct[7] == pytest.approx(0.2) and pct[3] == pytest.approx(1.0)
    assert pct[5] == pytest.approx(1.0)                                     # 드라마 1편


def test_audit_country_adaptation_type():
    works = _works()
    qs = [Q.EvalQuery("W01", "work", "The Great Gatsby", work_type="book", content_id=1),
          Q.EvalQuery("W02", "work", "Parasite", work_type="movie", content_id=3),
          Q.EvalQuery("N01", "text", "질의")]
    ranked = {"W01": [2, 6], "W02": [4, 5], "N01": [3, 7]}
    res = AU.audit(qs, ranked, works, k=10)
    w2 = res["country_w"]["per_query"]["W02"]
    assert w2["observed"] == 1.0                                            # 결과 2편 모두 KR
    assert w2["expected"] == pytest.approx(2 / 7)                           # 자신 뺀 7편 중 KR 2편
    assert res["country_w"]["kr_queries"]["n"] == 1
    assert res["adaptation"]["queries_with_match"] == 1                     # W01 → 2013 영화
    assert res["adaptation"]["per_query"]["W01"]["matches"][0][0] == 1      # 1위
    assert res["type"]["W_same_type_share"] == pytest.approx(1 / 4)         # W01(소설) 0/2, W02(영화) 1/2(5번은 드라마)
    assert res["country_n"]["KR"]["results"] == pytest.approx(1 / 2)
    md = AU.report_md(res, 1, "baseline_vector", "m")
    assert "## 2. 국가" in md and "W01 The Great Gatsby: 1위" in md


def test_audit_country_by_query_language_and_pairs():
    works = _works()
    qs = [Q.EvalQuery("N01", "text", "도플갱어", lang="한국어", pair="N11"),
          Q.EvalQuery("N11", "text", "doppelganger", lang="영어", pair="N01")]
    res = AU.audit(qs, {"N01": [3, 4, 5], "N11": [6, 7, 4]}, works, k=10)
    assert res["country_n_by_lang"]["한국어"]["KR"] == pytest.approx(1.0)    # 3, 4, 5 모두 KR
    assert res["country_n_by_lang"]["영어"]["KR"] == pytest.approx(1 / 3)    # 4만 KR
    [p] = res["pairs_kr"]
    assert (p["a"], p["a_kr"], p["b"], p["b_kr"]) == ("N01", 3, "N11", 1)
    assert "질의 언어별" in AU.report_md(res, 1, "s", "m")
