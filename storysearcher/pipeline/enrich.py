"""선정 신호 수집(D-032): eligible 작품에 인기도·평가 신호를 모아 contents.signals에 저장한다.

- IMDb 비상업 데이터셋: imdb_rating, imdb_votes (영화·드라마)
- Wikidata 리뷰 점수(P444): rt_pct(로튼토마토 지지율), rt_avg(평균 점수, 10점 만점), metacritic
- Wikimedia Pageviews: views_en, views_ko (최근 12개월, 사람 조회)
신호는 선정에만 쓰고 화면에 노출하지 않는다.
"""
import re
from collections.abc import Callable
from datetime import date

from sqlalchemy import select

from storysearcher.db import Content, session_scope
from storysearcher.sources.imdb import load_ratings
from storysearcher.sources.pageviews import PageviewsClient
from storysearcher.sources.wikidata import WikidataClient, kowiki_titles, review_scores


def last_12_months(today: date | None = None) -> tuple[str, str]:
    """직전 12개 '완료된' 달. 2026-11-30 실행 → 20251101~20261031."""
    t = today or date.today()
    end_y, end_m = (t.year, t.month - 1) if t.month > 1 else (t.year - 1, 12)
    start_y, start_m = (end_y - 1, end_m + 1) if end_m < 12 else (end_y, 1)
    last_day = (date(end_y + (end_m == 12), end_m % 12 + 1, 1) - date.resolution).day
    return f"{start_y}{start_m:02d}01", f"{end_y}{end_m:02d}{last_day:02d}"


def _parse_reviews(d: dict[str, list[str]]) -> dict:
    out = {}
    for v in d.get("Rotten Tomatoes", []):
        if m := re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*%\s*", v):
            out["rt_pct"] = max(out.get("rt_pct", 0), float(m.group(1)))
        elif m := re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*/\s*10\s*", v):
            out["rt_avg"] = float(m.group(1))
    for v in d.get("Metacritic", []):
        if m := re.fullmatch(r"\s*(\d+)\s*/\s*100\s*", v):
            out["metacritic"] = int(m.group(1))
    return out


def enrich(log: Callable[[str], None], refresh_imdb: bool = False) -> dict:
    with session_scope() as s:
        rows = s.execute(select(Content.id, Content.type, Content.wikidata_qid, Content.enwiki_title,
                                Content.external_ids, Content.signals)
                         .where(Content.status == "eligible").order_by(Content.id)).all()
    qids = [r.wikidata_qid for r in rows]
    log(f"대상 {len(rows)}편")

    ratings, imdb_at = load_ratings(refresh_imdb)
    wd = WikidataClient()
    try:
        ko = kowiki_titles(wd, qids)
        reviews = review_scores(wd, [r.wikidata_qid for r in rows if r.type != "book"])
    finally:
        wd.close()
    log(f"IMDb 평점 {len(ratings):,}건 로드, 한국어 문서 {len(ko)}편, 리뷰 점수 {len(reviews)}편")

    start, end = last_12_months()
    pv = PageviewsClient()
    counts = {"eligible": len(rows), "imdb": 0, "rt": 0, "kowiki": len(ko), "period": f"{start}-{end}"}
    try:
        for i, r in enumerate(rows, 1):
            sig = dict(r.signals or {})
            if (im := (r.external_ids or {}).get("imdb")) and im in ratings:
                sig["imdb_rating"], sig["imdb_votes"] = ratings[im]
                counts["imdb"] += 1
            sig.update(_parse_reviews(reviews.get(r.wikidata_qid, {})))
            counts["rt"] += "rt_pct" in sig
            if sig.get("views_period") != f"{start}-{end}":  # 같은 기간을 이미 받았으면 다시 요청하지 않음(재개)
                sig["views_en"] = pv.monthly_total("en.wikipedia", r.enwiki_title, start, end)
                sig["views_ko"] = pv.monthly_total("ko.wikipedia", ko[r.wikidata_qid], start, end) if r.wikidata_qid in ko else 0
                sig["views_period"] = f"{start}-{end}"
            sig["imdb_dataset_at"] = imdb_at
            with session_scope() as s:
                s.get(Content, r.id).signals = sig
            if i % 200 == 0 or i == len(rows):
                log(f"  신호 {i}/{len(rows)} (조회수 요청 누적 {pv.requests_sent})")
    finally:
        counts["pageview_requests"] = pv.requests_sent
        pv.close()
    return counts
