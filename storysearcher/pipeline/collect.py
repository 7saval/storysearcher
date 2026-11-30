"""4단계: 영문 Wikipedia 원본 수집 → content_sources (raw만 저장, 판정은 5단계 normalize).

- A. 본문(TextExtracts): status가 discovered/failed인 작품을 1건씩. 성공하면 status=fetched.
- B. 회차 요약(wikitext): 본문을 받은 드라마 중 episodes 소스가 없는 것. 여러 작품을 묶어 50문서씩 요청.
작품마다 커밋하므로 중간에 멈춰도 다시 실행하면 남은 것부터 이어서 받는다.
"""
from collections.abc import Callable
from datetime import datetime, timezone
from urllib.parse import quote

from sqlalchemy import exists, select

from storysearcher.db import Content, ContentSource, session_scope
from storysearcher.sources.wikipedia import WikipediaClient
from storysearcher.sources.wikitext import episode_links, short_summaries, show_base

SOURCE = "wikipedia_en"
LICENSE = "CC-BY-SA-4.0"
MAX_SUBPAGES = 10   # 작품당 따라갈 시즌·목록 문서 상한 (Phase 0과 같음)
SHOW_BATCH = 25     # 회차 수집 때 한 번에 묶어 처리할 드라마 수


def _url(title: str) -> str:
    return "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_"))


def _save_source(s, content_id: int, kind: str, **fields) -> None:
    src = s.scalar(select(ContentSource).where(ContentSource.content_id == content_id,
                                               ContentSource.source_name == SOURCE, ContentSource.kind == kind))
    if src is None:
        src = ContentSource(content_id=content_id, source_name=SOURCE, kind=kind, license_tag=LICENSE)
        s.add(src)
    for k, v in fields.items():
        setattr(src, k, v)
    src.fetched_at = datetime.now(timezone.utc)
    src.text, src.text_hash, src.word_count = None, None, 0  # 원본이 바뀌면 정규화 결과는 무효 → 5단계에서 다시 계산


def collect_extracts(client: WikipediaClient, types: list[str] | None, limit: int | None,
                     log: Callable[[str], None]) -> dict:
    with session_scope() as s:
        q = select(Content.id, Content.enwiki_title).where(Content.status.in_(["discovered", "failed"]))
        if types:
            q = q.where(Content.type.in_(types))
        todo = s.execute(q.order_by(Content.id).limit(limit)).all()
    counts = {"todo": len(todo), "fetched": 0, "missing": 0, "error": 0}
    for i, (cid, title) in enumerate(todo, 1):
        try:
            j = client.extract(title)
            page = (j.get("query", {}).get("pages") or [{}])[0]
            with session_scope() as s:
                c = s.get(Content, cid)
                if c.status == "excluded":  # 수집 도중 정책상 제외된 작품(D-030)은 상태를 덮어쓰지 않는다
                    continue
                if not page or page.get("missing") or page.get("invalid"):
                    c.status = "failed"
                    counts["missing"] += 1
                else:
                    _save_source(s, cid, "plot", raw_payload=j, source_url=_url(page["title"]))
                    c.status = "fetched"
                    counts["fetched"] += 1
        except Exception as e:  # 한 작품의 실패가 전체를 멈추지 않게. 다음 실행 때 failed부터 재시도
            counts["error"] += 1
            with session_scope() as s:
                s.get(Content, cid).status = "failed"
            log(f"  ! {title}: {type(e).__name__}: {e}")
        if i % 100 == 0 or i == len(todo):
            log(f"  본문 {i}/{len(todo)} (요청 누적 {client.requests_sent})")
    return counts


def collect_episodes(client: WikipediaClient, limit: int | None, log: Callable[[str], None]) -> dict:
    has_ep = exists().where(ContentSource.content_id == Content.id, ContentSource.kind == "episodes")
    with session_scope() as s:
        todo = s.execute(select(Content.id, Content.enwiki_title)
                         .where(Content.type == "series", Content.status == "fetched", ~has_ep)
                         .order_by(Content.id).limit(limit)).all()
    counts = {"todo": len(todo), "with_summaries": 0, "subpages_fetched": 0}
    for b in range(0, len(todo), SHOW_BATCH):
        shows = todo[b:b + SHOW_BATCH]
        results = _episodes_for(client, shows, counts)
        with session_scope() as s:
            for cid, title in shows:
                pages = results[cid]
                n = sum(len(short_summaries(p["wikitext"])) for p in pages)
                counts["with_summaries"] += bool(n)
                _save_source(s, cid, "episodes", raw_payload={"pages": pages},
                             section_names=[p["title"] for p in pages], source_url=_url(title))
        log(f"  회차 {min(b + SHOW_BATCH, len(todo))}/{len(todo)} (요청 누적 {client.requests_sent})")
    return counts


def _episodes_for(client: WikipediaClient, shows: list, counts: dict) -> dict[int, list[dict]]:
    """여러 드라마의 회차 문서를 층(layer)별로 함께 따라간다. 반환: {content_id: [회차 요약이 있는 문서들]}"""
    used: dict[int, list[dict]] = {cid: [] for cid, _ in shows}
    visited = {cid: {title} for cid, title in shows}
    resolved: dict[int, set] = {cid: set() for cid, _ in shows}
    base = {cid: show_base(title) for cid, title in shows}
    frontier = {cid: [title] for cid, title in shows}   # 첫 층은 본문서
    while any(frontier.values()):
        wanted = sorted({t for ts in frontier.values() for t in ts})
        fetched = client.wikitexts(wanted)
        counts["subpages_fetched"] += len(wanted)
        nxt: dict[int, list[str]] = {cid: [] for cid, _ in shows}
        for cid, ts in frontier.items():
            for t in ts:
                p = fetched.get(t) or {}
                w = p.get("wikitext")
                if not w or p["title"] in resolved[cid]:  # 없는 문서, 또는 이름만 다른 같은 문서(리다이렉트)
                    continue
                resolved[cid].add(p["title"])
                if short_summaries(w):
                    used[cid].append({"requested": t, "title": p["title"], "revid": p["revid"], "wikitext": w})
                for link in episode_links(w):
                    if base[cid] in link.lower() and link not in visited[cid] and len(visited[cid]) <= MAX_SUBPAGES:
                        visited[cid].add(link)
                        nxt[cid].append(link)
        frontier = nxt
    return used
