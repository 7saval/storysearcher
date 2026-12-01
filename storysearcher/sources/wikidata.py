"""Wikidata Query Service(SPARQL) 클라이언트와 Phase 1 후보 조회 쿼리 (D-029).

- 요청마다 User-Agent에 연락처를 넣고, 쿼리 사이에 쉬며, 429·5xx는 지수 백오프로 재시도한다.
- 응답 원본은 data/wikidata/<쿼리 해시>.json에 캐시해 같은 쿼리를 다시 보내지 않는다.
"""
import hashlib
import json
import time
from dataclasses import dataclass, field
from urllib.parse import unquote

import httpx

from storysearcher.config import get_settings

ENDPOINT = "https://query.wikidata.org/sparql"
PAUSE_SEC = 2.0  # 쿼리 사이 대기 (WDQS 배려)

# Phase 0 표본 90편에서 확인한 분류 (2026-11-30)
CLASSES = {
    "movie": ["Q11424", "Q20650540"],              # film, anime film
    "series": ["Q5398426", "Q1259759", "Q63952888"],  # television series, miniseries, anime television series
}
NOVEL_CLASS, NOVEL_FORM = "Q7725634", "Q8261"     # literary work + form of creative work(P7937) = novel
KOREA = "Q884"                                    # 대한민국


@dataclass
class Candidate:
    qid: str
    type: str
    sitelinks: int
    enwiki_title: str
    title: str = ""
    title_ko: str | None = None
    year: int | None = None
    countries: list[str] = field(default_factory=list)
    imdb: str | None = None


class WikidataClient:
    def __init__(self) -> None:
        s = get_settings()
        self.cache_dir = s.data_dir / "wikidata"
        self.cache_dir.mkdir(exist_ok=True)
        self.http = httpx.Client(headers={"User-Agent": s.user_agent, "Accept": "application/sparql-results+json"},
                                 timeout=90)
        self.requests_sent = 0

    def query(self, sparql: str) -> list[dict]:
        key = hashlib.sha256(sparql.encode()).hexdigest()[:16]
        f = self.cache_dir / f"{key}.json"
        if f.exists():
            return json.loads(f.read_text(encoding="utf-8"))["results"]["bindings"]
        for attempt in range(5):
            r = self.http.post(ENDPOINT, data={"query": sparql, "format": "json"})
            self.requests_sent += 1
            time.sleep(PAUSE_SEC)
            if r.status_code == 200:
                f.write_text(r.text, encoding="utf-8")
                return r.json()["results"]["bindings"]
            if r.status_code in (429, 500, 502, 503, 504):
                wait = float(r.headers.get("Retry-After") or 0) or 2 ** (attempt + 2)
                time.sleep(wait)
                continue
            r.raise_for_status()
        raise RuntimeError(f"Wikidata 쿼리 재시도 초과 (마지막 상태 {r.status_code})")

    def close(self) -> None:
        self.http.close()


def _qid(uri: str) -> str:
    return uri.rsplit("/", 1)[1]


def top_items_sparql(type_: str, limit: int, min_sitelinks: int, korea_only: bool) -> str:
    """영문 Wikipedia 문서가 있는 작품을 언어판 수(sitelinks) 내림차순으로."""
    korea = f"?item wdt:P495 wd:{KOREA} ." if korea_only else ""
    if type_ == "book":
        cls = f"?item wdt:P31 wd:{NOVEL_CLASS} ; wdt:P7937 wd:{NOVEL_FORM} ."
    else:
        values = " ".join(f"wd:{c}" for c in CLASSES[type_])
        cls = f"VALUES ?cls {{ {values} }} ?item wdt:P31 ?cls ."
    return f"""
SELECT DISTINCT ?item ?sl ?enwiki WHERE {{
  {cls}
  {korea}
  ?item wikibase:sitelinks ?sl .
  FILTER(?sl >= {min_sitelinks})
  ?enwiki schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> .
}} ORDER BY DESC(?sl) LIMIT {limit}"""


def details_sparql(qids: list[str]) -> str:
    """후보의 영문·한국어 라벨, 연도, 제작 국가(ISO), IMDb ID."""
    values = " ".join(f"wd:{q}" for q in qids)
    return f"""
SELECT ?item ?en ?ko (MIN(YEAR(?date)) AS ?year) (GROUP_CONCAT(DISTINCT ?iso; separator=",") AS ?isos) (SAMPLE(?imdb) AS ?imdbId) WHERE {{
  VALUES ?item {{ {values} }}
  OPTIONAL {{ ?item rdfs:label ?en . FILTER(LANG(?en) = "en") }}
  OPTIONAL {{ ?item rdfs:label ?ko . FILTER(LANG(?ko) = "ko") }}
  OPTIONAL {{ ?item wdt:P577|wdt:P580 ?date . }}
  OPTIONAL {{ ?item wdt:P495/wdt:P297 ?iso . }}
  OPTIONAL {{ ?item wdt:P345 ?imdb . }}
}} GROUP BY ?item ?en ?ko"""


def find_candidates(client: WikidataClient, type_: str, limit: int, min_sitelinks: int,
                    korea_only: bool = False) -> list[Candidate]:
    rows = client.query(top_items_sparql(type_, limit, min_sitelinks, korea_only))
    out, seen = [], set()
    for b in rows:
        q = _qid(b["item"]["value"])
        if q in seen:
            continue
        seen.add(q)
        # https://en.wikipedia.org/wiki/Squid_Game → "Squid Game"
        title = unquote(b["enwiki"]["value"].rsplit("/wiki/", 1)[1]).replace("_", " ")
        out.append(Candidate(qid=q, type=type_, sitelinks=int(b["sl"]["value"]), enwiki_title=title))
    return out


def fill_details(client: WikidataClient, cands: list[Candidate], batch: int = 150) -> None:
    by = {c.qid: c for c in cands}
    qids = list(by)
    for i in range(0, len(qids), batch):
        for b in client.query(details_sparql(qids[i:i + batch])):
            c = by[_qid(b["item"]["value"])]
            c.title = b.get("en", {}).get("value") or c.enwiki_title
            c.title_ko = b.get("ko", {}).get("value")
            y = b.get("year", {}).get("value")
            c.year = int(y) if y and y.lstrip("-").isdigit() else None
            isos = b.get("isos", {}).get("value", "")
            c.countries = sorted({x for x in isos.split(",") if x})
            c.imdb = b.get("imdbId", {}).get("value")


CHILDREN_TV = "Q1273568"  # children's television series (D-030)


def children_tv_qids(client: WikidataClient, qids: list[str], batch: int = 200) -> set[str]:
    """장르(P136)가 children's television series이거나 그 하위 분류인 작품의 QID."""
    found: set[str] = set()
    for i in range(0, len(qids), batch):
        values = " ".join(f"wd:{q}" for q in qids[i:i + batch])
        rows = client.query(f"""
SELECT DISTINCT ?item WHERE {{
  VALUES ?item {{ {values} }}
  ?item wdt:P136/wdt:P279* wd:{CHILDREN_TV} .
}}""")
        found |= {_qid(b["item"]["value"]) for b in rows}
    return found


# 최초 방송 채널(P449)이 어린이 채널이면 어린이 프로그램으로 본다 (D-030). 라벨 기준(영문)
KIDS_NETWORKS = {
    "Disney Channel", "Disney XD", "Disney Junior", "Playhouse Disney", "Toon Disney", "Jetix",
    "Nickelodeon", "Nick Jr.", "Nicktoons", "TeenNick", "Cartoon Network", "Boomerang",
    "CBeebies", "CBBC", "PBS Kids", "Treehouse TV", "Discovery Kids", "Kids' WB", "Fox Kids",
}


def networks(client: WikidataClient, qids: list[str], batch: int = 150) -> dict[str, set[str]]:
    """작품별 최초 방송 채널(P449) 영문 라벨."""
    out: dict[str, set[str]] = {}
    for i in range(0, len(qids), batch):
        values = " ".join(f"wd:{q}" for q in qids[i:i + batch])
        rows = client.query(f"""
SELECT ?item ?netLabel WHERE {{
  VALUES ?item {{ {values} }}
  ?item wdt:P449 ?net .
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}""")
        for b in rows:
            out.setdefault(_qid(b["item"]["value"]), set()).add(b["netLabel"]["value"])
    return out


def kowiki_titles(client: WikidataClient, qids: list[str], batch: int = 200) -> dict[str, str]:
    """작품별 한국어 Wikipedia 문서 제목(있는 경우만)."""
    out: dict[str, str] = {}
    for i in range(0, len(qids), batch):
        values = " ".join(f"wd:{q}" for q in qids[i:i + batch])
        for b in client.query(f"""
SELECT ?item ?kowiki WHERE {{
  VALUES ?item {{ {values} }}
  ?kowiki schema:about ?item ; schema:isPartOf <https://ko.wikipedia.org/> .
}}"""):
            out[_qid(b["item"]["value"])] = unquote(b["kowiki"]["value"].rsplit("/wiki/", 1)[1]).replace("_", " ")
    return out


def review_scores(client: WikidataClient, qids: list[str], batch: int = 150) -> dict[str, dict[str, list[str]]]:
    """작품별 리뷰 점수(P444)를 출처(P447) 라벨별로. 예: {"Q..": {"Rotten Tomatoes": ["93%", "8.2/10"]}}.

    Wikidata(CC0)에 편집자가 입력한 값이라 최신 점수와 다를 수 있다.
    """
    out: dict[str, dict[str, list[str]]] = {}
    for i in range(0, len(qids), batch):
        values = " ".join(f"wd:{q}" for q in qids[i:i + batch])
        for b in client.query(f"""
SELECT ?item ?score ?byLabel WHERE {{
  VALUES ?item {{ {values} }}
  ?item p:P444 ?st . ?st ps:P444 ?score ; pq:P447 ?by .
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}"""):
            out.setdefault(_qid(b["item"]["value"]), {}).setdefault(b["byLabel"]["value"], []).append(b["score"]["value"])
    return out
