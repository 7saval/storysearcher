"""최종 코퍼스(in_corpus) 목록을 엑셀용 CSV로 내보낸다. 읽기 전용, 네트워크 요청 없음.

순위는 유형별 선정 점수(D-032) 순이다. select와 같은 함수(scores_for)로 다시 계산한다.
"""
import csv
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import select

from storysearcher.db import Content, ContentSource, session_scope
from storysearcher.embedding.inputs import MIN_PLOT_WORDS
from storysearcher.pipeline.select import scores_for

LABEL = {"movie": "영화", "series": "드라마", "book": "소설"}


def export_corpus(path: Path) -> int:
    rows_out = []
    with session_scope() as s:
        wc: dict[str, dict[int, int]] = {"plot": {}, "episodes": {}}
        for cid, kind, w in s.execute(select(ContentSource.content_id, ContentSource.kind, ContentSource.word_count)):
            wc.setdefault(kind, {})[cid] = w or 0
        for t in ("movie", "series", "book"):
            rows = s.execute(select(Content.id, Content.sitelinks, Content.signals, Content.countries, Content.title,
                                    Content.title_ko, Content.year, Content.enwiki_title, Content.in_corpus)
                             .where(Content.type == t, Content.status == "eligible")).all()
            score = scores_for(t, [(r.id, r.sitelinks, r.signals or {}) for r in rows])
            corpus = sorted([r for r in rows if r.in_corpus], key=lambda r: (-score[r.id], r.id))
            for rank, r in enumerate(corpus, 1):
                p, e = wc["plot"].get(r.id, 0), wc["episodes"].get(r.id, 0)
                rows_out.append({
                    "유형": LABEL[t], "순위": rank, "제목": r.title, "한국어 제목": r.title_ko or "",
                    "연도": r.year or "", "국가": ",".join(r.countries or []),
                    "한국": "O" if "KR" in (r.countries or []) else "",
                    "임베딩 텍스트": "줄거리" if p >= MIN_PLOT_WORDS else "회차 요약",  # D-036
                    "줄거리 단어": p, "회차 요약 단어": e or "", "선정 점수": round(score[r.id], 3), "id": r.id,
                    "Wikipedia": "https://en.wikipedia.org/wiki/" + quote((r.enwiki_title or r.title).replace(" ", "_")),
                })
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:  # BOM + CRLF: 엑셀에서 한글이 깨지지 않게
        w = csv.DictWriter(f, fieldnames=list(rows_out[0]), lineterminator="\r\n")
        w.writeheader()
        w.writerows(rows_out)
    return len(rows_out)
