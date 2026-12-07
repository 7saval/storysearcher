"""채점용 xlsx 사본 만들기·되읽기 (D-046). DB 없이 임시 파일로만 시험한다."""
import pytest
from openpyxl import load_workbook

from storysearcher.evaluation.label_xlsx import export_xlsx, import_xlsx
from storysearcher.evaluation.labels import COLUMNS, _read_rows, _write_rows


def _row(qid, cid, title, score="", mark="", memo=""):
    r = {c: "" for c in COLUMNS}
    r.update({"질의ID": qid, "작품id": str(cid), "제목": title, "줄거리 앞부분": "plot", "점수": score, "각색": mark,
              "메모": memo})
    return r


@pytest.fixture
def csv_path(tmp_path):
    p = tmp_path / "labels.csv"
    _write_rows(p, [_row("N01", 1, "Orphan Black", "3"),
                    _row("N02", 2010, "9-1-1"),
                    _row("W01", 5, "Doppelgänger"),
                    _row("W01", 6, "'Salem's Lot", memo="keep")])
    return p


def _set(xlsx, title, col, value):
    wb = load_workbook(xlsx)
    ws = wb.active
    header = [c.value for c in ws[1]]
    for row in ws.iter_rows(min_row=2):
        if row[header.index("제목")].value == title:
            row[header.index(col)].value = value
    wb.save(xlsx)


def test_export_only_blank_and_prefix(csv_path, tmp_path):
    x = tmp_path / "s.xlsx"
    assert export_xlsx(csv_path, x) == 3          # 채점된 N01은 빠진다
    assert export_xlsx(csv_path, tmp_path / "w.xlsx", "W") == 2
    ws = load_workbook(x).active
    titles = [r[COLUMNS.index("제목")] for r in ws.iter_rows(min_row=2, values_only=True)]
    assert "9-1-1" in titles and "Doppelgänger" in titles and "'Salem's Lot" in titles  # 글자 그대로


def test_import_fills_scores_and_keeps_fixed_columns(csv_path, tmp_path):
    x = tmp_path / "s.xlsx"
    export_xlsx(csv_path, x)
    _set(x, "9-1-1", "점수", 2)                    # 숫자로 들어가도 "2"로 읽는다
    _set(x, "Doppelgänger", "점수", "3")
    _set(x, "Doppelgänger", "제목", "바뀐 제목")     # 고정 칸 수정은 무시
    rep = import_xlsx(x, csv_path)
    assert rep.filled["점수"] == 2 and rep.written and rep.still_blank == 1
    rows = {r["제목"]: r for r in _read_rows(csv_path)}
    assert rows["9-1-1"]["점수"] == "2" and rows["Doppelgänger"]["점수"] == "3"
    assert rows["Orphan Black"]["점수"] == "3" and rows["'Salem's Lot"]["메모"] == "keep"  # 빈 xlsx 칸은 지우지 않음
    assert csv_path.read_bytes().startswith(b"\xef\xbb\xbf")  # UTF-8 BOM


def test_import_rejects_bad_score_without_writing(csv_path, tmp_path):
    x = tmp_path / "s.xlsx"
    export_xlsx(csv_path, x)
    _set(x, "9-1-1", "점수", "5")
    before = csv_path.read_bytes()
    with pytest.raises(ValueError, match="점수는 0~3"):
        import_xlsx(x, csv_path)
    assert csv_path.read_bytes() == before


def test_import_needs_overwrite_to_change_existing(csv_path, tmp_path):
    export_xlsx(csv_path, tmp_path / "all.xlsx", only_blank=False)  # 이미 채점된 행도 포함
    _set(tmp_path / "all.xlsx", "Orphan Black", "점수", "1")
    with pytest.raises(ValueError, match="--overwrite"):
        import_xlsx(tmp_path / "all.xlsx", csv_path)
    rep = import_xlsx(tmp_path / "all.xlsx", csv_path, overwrite=True)
    assert rep.changed == [("N01", "1", "점수", "3", "1")]


def test_export_refuses_cp949_csv(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_bytes(",".join(COLUMNS).encode("cp949") + "\r\nN01,도플갱어,1,,,,,,,,,\r\n".encode("cp949"))
    with pytest.raises(ValueError, match="UTF-8이 아니다"):
        export_xlsx(p, tmp_path / "x.xlsx")
