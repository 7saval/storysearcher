"""채점용 엑셀(.xlsx) 사본 만들기·되읽기 (D-046).

Claude 작성 부분(AI 보조). 원본은 계속 labels_v1.csv(D-040)이고, 엑셀 파일은 채점할 때만 쓰는 사본이다.
  - 이 엑셀 버전에는 "CSV UTF-8" 저장이 없어 CSV를 엑셀로 저장하면 cp949로 깨진다(12-03·12-04·12-07 4회).
    xlsx는 인코딩 문제가 없고, 모든 칸을 텍스트 서식으로 두어 9-1-1이 날짜로 바뀌는 것도 막는다.
  - export: CSV에서 채점할 행을 골라 xlsx로 쓴다(점수 0~3·각색 O 목록 제한, 머리글 고정, 필터).
  - import: xlsx의 점수·각색·메모만 읽어 CSV의 같은 (질의ID, 작품id) 행에 넣는다. 다른 칸은 무시한다.
    이미 값이 있는 칸을 다른 값으로 바꾸려면 overwrite=True가 필요하다. xlsx 칸이 비어 있으면 CSV 값을 지우지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from storysearcher.evaluation.labels import ADAPTATION_MARKS, COLUMNS, _read_rows, _write_rows

EDITABLE = ("점수", "각색", "메모")
WIDTHS = {"질의ID": 7, "질의": 40, "작품id": 7, "유형": 7, "제목": 32, "한국어 제목": 24, "연도": 7,
          "점수": 6, "각색": 6, "메모": 30, "줄거리 앞부분": 80, "Wikipedia": 40}


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _key(r: dict) -> tuple[str, str]:
    return r["질의ID"].strip(), str(r["작품id"]).strip()


def export_xlsx(csv_path: Path, xlsx_path: Path, query_prefix: str = "", only_blank: bool = True) -> int:
    """채점할 행을 xlsx로 쓴다. 반환: 행 수."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.worksheet.datavalidation import DataValidation

    raw = csv_path.read_bytes()
    try:
        raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"{csv_path}가 UTF-8이 아니다(엑셀 cp949 저장). eval-pool로 먼저 복구한다") from None
    rows = [r for r in _read_rows(csv_path)
            if r["질의ID"].startswith(query_prefix) and (not only_blank or not (r.get("점수") or "").strip())]
    if not rows:
        raise ValueError("조건에 맞는 행이 없다")
    wb = Workbook()
    ws = wb.active
    ws.title = "채점"
    ws.append(COLUMNS)
    for r in rows:
        ws.append([r.get(c, "") or "" for c in COLUMNS])
    for col_idx, name in enumerate(COLUMNS, start=1):
        letter = ws.cell(row=1, column=col_idx).column_letter
        ws.column_dimensions[letter].width = WIDTHS.get(name, 12)
        ws.cell(row=1, column=col_idx).font = Font(bold=True)
        for row in ws.iter_rows(min_row=2, min_col=col_idx, max_col=col_idx):
            row[0].number_format = "@"  # 텍스트 서식: 9-1-1 같은 값이 날짜로 바뀌지 않게
            if name == "줄거리 앞부분":
                row[0].alignment = Alignment(wrap_text=False, vertical="top")
    n = len(rows) + 1
    score_col = ws.cell(row=1, column=COLUMNS.index("점수") + 1).column_letter
    mark_col = ws.cell(row=1, column=COLUMNS.index("각색") + 1).column_letter
    dv_score = DataValidation(type="list", formula1='"0,1,2,3"', allow_blank=True,
                              error="점수는 0, 1, 2, 3 중 하나", errorTitle="점수")
    dv_mark = DataValidation(type="list", formula1='"O"', allow_blank=True,
                             error="각색은 비우거나 O", errorTitle="각색")
    ws.add_data_validation(dv_score)
    ws.add_data_validation(dv_mark)
    dv_score.add(f"{score_col}2:{score_col}{n}")
    dv_mark.add(f"{mark_col}2:{mark_col}{n}")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    xlsx_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(xlsx_path)
    return len(rows)


@dataclass
class ImportReport:
    rows: int = 0
    filled: dict[str, int] = field(default_factory=lambda: {c: 0 for c in EDITABLE})
    changed: list[tuple[str, str, str, str, str]] = field(default_factory=list)  # (질의ID, 작품id, 칸, 이전, 새 값)
    still_blank: int = 0
    written: bool = False


def import_xlsx(xlsx_path: Path, csv_path: Path, overwrite: bool = False, dry_run: bool = False) -> ImportReport:
    """xlsx의 점수·각색·메모를 CSV에 넣는다. 검증에 실패하면 CSV를 쓰지 않고 오류를 올린다."""
    from openpyxl import load_workbook

    ws = load_workbook(xlsx_path, read_only=True, data_only=True).active
    it = ws.iter_rows(values_only=True)
    header = [_cell(h) for h in next(it)]
    missing = {"질의ID", "작품id", *EDITABLE} - set(header)
    if missing:
        raise ValueError(f"{xlsx_path}: 필수 열이 없다 {missing}")
    xrows = [dict(zip(header, (_cell(v) for v in row))) for row in it]
    xrows = [r for r in xrows if r.get("질의ID")]

    csv_rows = _read_rows(csv_path)
    by_key = {_key(r): r for r in csv_rows}
    seen: set[tuple[str, str]] = set()
    errors: list[str] = []
    rep = ImportReport(rows=len(xrows))
    for line_no, x in enumerate(xrows, start=2):
        k = _key(x)
        if k in seen:
            errors.append(f"{line_no}행: 같은 (질의ID, 작품id)가 두 번 있다 {k}")
            continue
        seen.add(k)
        if k not in by_key:
            errors.append(f"{line_no}행: CSV에 없는 행 {k}")
            continue
        score, mark = x.get("점수", ""), x.get("각색", "").upper()
        if score and score not in {"0", "1", "2", "3"}:
            errors.append(f"{line_no}행 {k}: 점수는 0~3 정수 ({score!r})")
        if mark and mark not in ADAPTATION_MARKS:
            errors.append(f"{line_no}행 {k}: 각색은 비우거나 O ({mark!r})")
        if not score:
            rep.still_blank += 1
        for col, new in (("점수", score), ("각색", mark), ("메모", x.get("메모", ""))):
            old = (by_key[k].get(col) or "").strip()
            if not new or new == old:
                continue
            if old:
                rep.changed.append((*k, col, old, new))
            else:
                rep.filled[col] += 1
    if errors:
        raise ValueError("xlsx 검증 실패, CSV를 쓰지 않았다:\n" + "\n".join(errors[:30]))
    if rep.changed and not overwrite:
        lines = [f"  {q} {c} {col}: {o!r} → {n!r}" for q, c, col, o, n in rep.changed[:30]]
        raise ValueError(f"이미 값이 있는 칸 {len(rep.changed)}개를 바꾸려 한다. 의도했다면 --overwrite:\n" + "\n".join(lines))
    if dry_run:
        return rep
    for x in xrows:
        row = by_key[_key(x)]
        for col in EDITABLE:
            new = x.get(col, "").upper() if col == "각색" else x.get(col, "")
            if new:
                row[col] = new
    if sum(rep.filled.values()) or rep.changed:
        _write_rows(csv_path, csv_rows)
        rep.written = True
    return rep
