"""라벨링 CSV (D-037 풀링, D-039 형식·각색 표시, D-040 CSV가 원본).

eval-pool: 평가 실행(들)의 상위 결과를 합쳐(풀링) 아직 없는 (질의, 작품) 쌍만 CSV에 추가한다.
  - 이미 있는 행의 점수·각색·메모는 절대 바꾸지 않는다. 나중에 다른 방식(bge-m3 등)을 풀링하면 새 작품만 늘어난다.
  - 순위·유사도·어느 방식이 찾았는지는 넣지 않고, 질의 안에서 제목순으로 정렬한다(채점 선입견 방지).
  - 줄거리는 모델에 실제로 넣은 텍스트(D-036 선택 규칙)의 앞부분이다. 전체는 Wikipedia 링크로 본다.
  - 엑셀용 UTF-8 BOM + CRLF로 쓴다. 엑셀이 cp949로 다시 저장해도 읽을 수 있게 읽을 때 두 인코딩을 시도한다.

read_labels: 채점된 CSV를 읽어 {질의 ID: {작품 id: 점수}}와 각색 표시 {질의 ID: {작품 id, ...}}를 돌려준다.
"""
from __future__ import annotations

import csv
import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import select

from storysearcher.db import Content, ContentSource
from storysearcher.embedding.inputs import Source, choose_source
from storysearcher.evaluation.queries import EvalQuery

DEFAULT_PATH = Path("_docs/eval/labels_v1.csv")
COLUMNS = ["질의ID", "질의", "작품id", "유형", "제목", "한국어 제목", "연도", "점수", "각색", "메모",
           "줄거리 앞부분", "Wikipedia"]
TYPE_LABEL = {"movie": "영화", "series": "드라마", "book": "소설"}
EXCERPT_CHARS = 1500
ADAPTATION_MARKS = {"O", "Y", "1"}


@dataclass
class Labels:
    scores: dict[str, dict[int, int]] = field(default_factory=dict)  # 채점된 것만
    adaptations: dict[str, set[int]] = field(default_factory=dict)
    unscored: int = 0


def _read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError(f"{path}: UTF-8도 CP949도 아니다")
    rows = list(csv.DictReader(text.splitlines()))
    missing = {"질의ID", "작품id", "점수", "각색"} - set(rows[0] if rows else COLUMNS)
    if missing:
        raise ValueError(f"{path}: 필수 열이 없다 {missing} (열 이름을 바꾸지 않는다)")
    return rows


def _write_rows(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\r\n")
        w.writeheader()
        w.writerows(rows)
    try:
        os.replace(tmp, path)
    except PermissionError:
        tmp.unlink(missing_ok=True)
        raise PermissionError(f"{path}를 덮어쓰지 못했다. 엑셀에서 열려 있으면 닫고 다시 실행한다") from None


def _query_label(q: EvalQuery, titles_ko: dict[int, str | None]) -> str:
    if q.kind == "work":
        ko = titles_ko.get(q.content_id or -1)
        return f"[{TYPE_LABEL[q.work_type or '']}] {q.text}" + (f" / {ko}" if ko else "")
    return q.text


def _excerpts(session, content_ids: list[int]) -> dict[int, str]:
    by: dict[int, dict[str, Source]] = {}
    q = select(ContentSource.content_id, ContentSource.id, ContentSource.kind, ContentSource.text,
               ContentSource.word_count).where(ContentSource.content_id.in_(content_ids))
    for cid, sid, kind, text, wc in session.execute(q):
        by.setdefault(cid, {})[kind] = Source(sid, kind, text or "", wc or 0)
    out = {}
    for cid, srcs in by.items():
        src = choose_source(srcs.get("plot"), srcs.get("episodes"))
        if src:
            body = " ".join(src.text.split())
            out[cid] = body[:EXCERPT_CHARS] + ("…" if len(body) > EXCERPT_CHARS else "")
    return out


USER_COLUMNS = ("점수", "각색", "메모")  # 사람이 채우는 칸. 이 칸만 기존 파일 값을 그대로 쓴다


def pool(session, queries: list[EvalQuery], ranked_lists: Iterable[dict[str, list[int]]], k: int = 10,
         path: Path = DEFAULT_PATH) -> tuple[int, int, int]:
    """실행 결과들의 상위 k개를 CSV에 합친다. 반환: (기존 행 수, 새로 추가한 행 수, 복구한 기존 행 수).

    자동 복구: 기존 행도 고정 칸(질의·제목·줄거리 등)을 DB와 질의셋에서 다시 만든다. 엑셀이 cp949로 저장해
    글자가 '?'로 바뀌거나 '9-1-1' 같은 제목을 날짜로 바꿔도 원래대로 돌아온다. 사용자 칸(점수·각색·메모)은
    파일 값을 그대로 쓴다. 바뀐 것이 없으면 파일을 다시 쓰지 않는다.
    """
    existing = _read_rows(path)
    user = {(r["질의ID"].strip(), int(r["작품id"])): {c: r.get(c) or "" for c in USER_COLUMNS} for r in existing}
    qmap = {q.id: q for q in queries}
    unknown = {q for q, _ in user} - set(qmap)
    if unknown:
        raise ValueError(f"CSV에 질의셋에 없는 질의 ID가 있다: {sorted(unknown)}")
    pairs = list(user)
    new_pairs: list[tuple[str, int]] = []
    for ranked in ranked_lists:
        for qid, ids in ranked.items():
            if qid not in qmap:
                raise ValueError(f"질의셋에 없는 질의 ID: {qid}")
            for cid in ids[:k]:
                if (qid, cid) not in user and (qid, cid) not in new_pairs:
                    new_pairs.append((qid, cid))
    pairs += new_pairs
    if not pairs and path.exists():
        return 0, 0, 0
    cids = sorted({c for _, c in pairs} | {q.content_id for q in queries if q.content_id})
    meta = {r.id: r for r in session.execute(select(Content.id, Content.type, Content.title, Content.title_ko,
                                                    Content.year, Content.enwiki_title)
                                             .where(Content.id.in_(cids)))} if cids else {}
    missing = sorted({c for _, c in pairs} - set(meta))
    if missing:
        raise LookupError(f"DB에 없는 작품 id: {missing[:10]}")
    excerpts = _excerpts(session, sorted({c for _, c in pairs})) if pairs else {}
    titles_ko = {cid: m.title_ko for cid, m in meta.items()}
    rows = []
    for qid, cid in pairs:
        m = meta[cid]
        rows.append({
            "질의ID": qid, "질의": _query_label(qmap[qid], titles_ko), "작품id": str(cid),
            "유형": TYPE_LABEL[m.type], "제목": m.title, "한국어 제목": m.title_ko or "",
            "연도": str(m.year or ""), **user.get((qid, cid), {c: "" for c in USER_COLUMNS}),
            "줄거리 앞부분": excerpts.get(cid, ""),
            "Wikipedia": "https://en.wikipedia.org/wiki/" + quote((m.enwiki_title or m.title).replace(" ", "_")),
        })
    rows.sort(key=lambda r: (r["질의ID"], r["제목"].casefold(), int(r["작품id"])))
    by_key = {(r["질의ID"].strip(), r["작품id"].strip()): r for r in existing}
    repaired = sum(1 for r in rows if (old := by_key.get((r["질의ID"], r["작품id"])))
                   and any((old.get(c) or "") != r[c] for c in COLUMNS if c not in USER_COLUMNS))
    unchanged = (not new_pairs and not repaired and path.exists() and path.read_bytes().startswith(b"\xef\xbb\xbf")
                 and [(r["질의ID"], r["작품id"]) for r in existing] == [(r["질의ID"], r["작품id"]) for r in rows])
    if not unchanged:
        _write_rows(path, rows)
    return len(existing), len(new_pairs), repaired


def read_labels(path: Path = DEFAULT_PATH) -> Labels:
    """채점 CSV를 읽는다. 점수 칸이 빈 행은 아직 채점 전으로 세기만 한다. 잘못된 값은 행 번호와 함께 오류."""
    out = Labels()
    for line_no, r in enumerate(_read_rows(path), start=2):  # 1행은 머리글
        qid, cid = r["질의ID"].strip(), int(r["작품id"])
        score, mark = (r.get("점수") or "").strip(), (r.get("각색") or "").strip().upper()
        if mark and mark not in ADAPTATION_MARKS:
            raise ValueError(f"{path}:{line_no} 각색 칸은 비우거나 O로 표시한다: {mark!r}")
        if mark:
            out.adaptations.setdefault(qid, set()).add(cid)
        if not score:
            out.unscored += 1
            continue
        if score not in {"0", "1", "2", "3"}:
            raise ValueError(f"{path}:{line_no} 점수는 0~3 정수: {score!r}")
        out.scores.setdefault(qid, {})[cid] = int(score)
    return out
