"""정책상 제외(D-030): 작품을 지우지 않고 status=excluded와 사유를 남긴다. 기준을 바꾸면 되돌릴 수 있다.

어린이 프로그램 판정(드라마만): Wikidata 장르(P136)가 children's television series(하위 분류 포함)이거나,
최초 방송 채널(P449)이 어린이 채널(KIDS_NETWORKS)인 경우.
"""
from sqlalchemy import select, update

from storysearcher.db import Content, session_scope
from storysearcher.sources.wikidata import KIDS_NETWORKS, WikidataClient, children_tv_qids, networks


def exclude_children(apply: bool) -> dict:
    """apply=False면 목록만 반환(미리보기)."""
    with session_scope() as s:
        rows = s.execute(select(Content.wikidata_qid, Content.title)
                         .where(Content.type == "series", Content.status != "excluded")).all()
    qids = [q for q, _ in rows]
    client = WikidataClient()
    try:
        by_genre = children_tv_qids(client, qids)
        by_net = {q for q, nets in networks(client, qids).items() if nets & KIDS_NETWORKS}
    finally:
        client.close()
    reason = {q: "children_tv:" + "+".join(k for k, hit in (("genre", q in by_genre), ("network", q in by_net)) if hit)
              for q in by_genre | by_net}
    if apply:
        with session_scope() as s:
            for q, r in reason.items():
                s.execute(update(Content).where(Content.wikidata_qid == q)
                          .values(status="excluded", exclusion_reason=r))
    title = dict(rows)
    return {"checked": len(rows), "excluded": len(reason), "by_genre": len(by_genre), "by_network": len(by_net),
            "applied": apply, "titles": sorted(f"{title[q]} [{r.split(':')[1]}]" for q, r in reason.items())}
