"""3단계: Wikidata에서 후보 작품을 찾아 contents에 넣는다 (status=discovered, D-029).

최종 2,000편은 여기서 고르지 않는다. 수집·정규화 후 150단어를 통과한 작품 중에서 비율대로 고른다.
그래서 여기서는 목표보다 넉넉한 후보를 넣는다.
"""
from dataclasses import dataclass

from sqlalchemy import func, literal_column
from sqlalchemy.dialects.postgresql import insert

from storysearcher.db import Content, session_scope
from storysearcher.sources.wikidata import Candidate, WikidataClient, fill_details, find_candidates


@dataclass(frozen=True)
class Quota:
    type: str
    limit: int
    min_sitelinks: int
    korea_only: bool = False


# 후보 할당량 (2026-11-30 조회 결과 기준). 최종 목표: 영화 1,000 / 드라마 500 / 소설 500
DEFAULT_QUOTAS = [
    Quota("movie", 1300, 20),
    Quota("movie", 250, 8, korea_only=True),
    Quota("series", 800, 15),
    Quota("series", 200, 6, korea_only=True),
    Quota("book", 650, 10),
]


def discover(quotas: list[Quota] = DEFAULT_QUOTAS) -> dict:
    client = WikidataClient()
    try:
        cands: dict[str, Candidate] = {}
        per_quota = {}
        for q in quotas:
            found = find_candidates(client, q.type, q.limit, q.min_sitelinks, q.korea_only)
            new = [c for c in found if c.qid not in cands]  # 한국 조회와 일반 조회의 중복은 먼저 나온 쪽 유지
            for c in new:
                cands[c.qid] = c
            per_quota[f"{q.type}{'_kr' if q.korea_only else ''}"] = {"found": len(found), "new": len(new)}
        fill_details(client, list(cands.values()))
        inserted = _upsert(list(cands.values()))
        return {"candidates": len(cands), "inserted": inserted, "updated": len(cands) - inserted,
                "per_quota": per_quota, "wikidata_requests": client.requests_sent}
    finally:
        client.close()


def _upsert(cands: list[Candidate]) -> int:
    """wikidata_qid 기준 upsert. 이미 있는 작품은 메타데이터만 갱신하고 status는 건드리지 않는다."""
    rows = [dict(type=c.type, wikidata_qid=c.qid, title=c.title or c.enwiki_title, title_ko=c.title_ko,
                 enwiki_title=c.enwiki_title, year=c.year, countries=c.countries, sitelinks=c.sitelinks,
                 external_ids={"imdb": c.imdb} if c.imdb else {}) for c in cands]
    inserted = 0
    with session_scope() as s:
        for i in range(0, len(rows), 500):
            stmt = insert(Content).values(rows[i:i + 500])
            stmt = stmt.on_conflict_do_update(
                index_elements=[Content.wikidata_qid],
                set_={**{k: stmt.excluded[k] for k in ("title", "title_ko", "enwiki_title", "year", "countries",
                                                       "sitelinks", "external_ids")},
                      "updated_at": func.now()},
            # PostgreSQL에서 xmax = 0 이면 이번에 새로 삽입된 행, 아니면 기존 행을 갱신한 것
            ).returning(Content.id, literal_column("xmax = 0").label("is_new"))
            inserted += sum(1 for r in s.execute(stmt) if r.is_new)
    return inserted
