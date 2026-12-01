"""6단계: eligible 작품 중 최종 코퍼스 2,000편을 고른다 (D-029, D-031, D-032).

선정 점수(D-032): 유형별로 쓸 수 있는 신호마다 백분위 순위(0~1)를 구해 평균한다. 값이 없는 신호는 평균에서 뺀다.
  - 영화:  언어판 수, IMDb 평가 수, 로튼토마토 지지율, Wikipedia 조회수
  - 드라마: 언어판 수, IMDb 평가 수, Wikipedia 조회수
  - 소설:  언어판 수, Wikipedia 조회수
  조회수 신호 = 영문판 조회수 백분위와 한국어판 조회수 백분위의 평균(한국어 문서가 없으면 영문판만).
규칙(결정적): 유형별로 ① 한국 작품 최소 할당량, ② 한국 외 비영어권 작품 최소 할당량(드라마만, D-032)을
점수 순으로 먼저 넣고, ③ 남은 자리를 점수 순으로 채운다. 동점은 id 순.
비영어권 = 제작 국가에 영어권(EN_COUNTRIES)이 하나도 없는 작품. 영어권과 공동 제작이면 포함하지 않는다.
"""
from dataclasses import dataclass

from sqlalchemy import select, update

from storysearcher.db import Content, session_scope


@dataclass(frozen=True)
class Target:
    type: str
    total: int
    korea_min: int
    intl_min: int = 0  # 한국 외 비영어권 최소 할당량


EN_COUNTRIES = {"US", "GB", "CA", "AU", "NZ", "IE"}
DEFAULT_TARGETS = [Target("movie", 1000, 150), Target("series", 500, 75, intl_min=60), Target("book", 500, 0)]


def _is_intl(countries: list[str] | None) -> bool:
    cs = set(countries or [])
    return bool(cs) and not cs & EN_COUNTRIES and "KR" not in cs
SIGNALS = {
    "movie": ["sitelinks", "imdb_votes", "rt_pct", "views"],
    "series": ["sitelinks", "imdb_votes", "views"],
    "book": ["sitelinks", "views"],
}


def _pct_rank(values: dict[int, float]) -> dict[int, float]:
    """값이 큰 쪽이 1에 가깝도록 백분위 순위. 동점은 같은 순위(평균 순위)."""
    if not values:
        return {}
    items = sorted(values.items(), key=lambda kv: kv[1])
    n, out, i = len(items), {}, 0
    while i < n:
        j = i
        while j + 1 < n and items[j + 1][1] == items[i][1]:
            j += 1
        r = ((i + j) / 2) / (n - 1) if n > 1 else 1.0
        for k in range(i, j + 1):
            out[items[k][0]] = r
        i = j + 1
    return out


def scores_for(type_: str, rows: list) -> dict[int, float]:
    """rows: (id, sitelinks, signals) 목록 → {id: 선정 점수}."""
    def collect(key):
        return {cid: float(sig[key]) for cid, _, sig in rows if sig.get(key) not in (None, 0)}
    ranks = {"sitelinks": _pct_rank({cid: float(sl) for cid, sl, _ in rows if sl})}
    if "imdb_votes" in SIGNALS[type_]:
        ranks["imdb_votes"] = _pct_rank(collect("imdb_votes"))
    if "rt_pct" in SIGNALS[type_]:
        ranks["rt_pct"] = _pct_rank(collect("rt_pct"))
    en, ko = _pct_rank(collect("views_en")), _pct_rank(collect("views_ko"))
    ranks["views"] = {cid: (en[cid] + ko[cid]) / 2 if cid in ko else en[cid] for cid in en}
    out = {}
    for cid, _, _ in rows:
        vals = [ranks[s][cid] for s in SIGNALS[type_] if cid in ranks[s]]
        out[cid] = sum(vals) / len(vals) if vals else 0.0
    return out


def select_corpus(targets: list[Target] = DEFAULT_TARGETS, apply: bool = True) -> dict:
    chosen: list[int] = []
    report: dict = {}
    with session_scope() as s:
        for t in targets:
            rows = s.execute(select(Content.id, Content.sitelinks, Content.signals, Content.countries,
                                    Content.title, Content.in_corpus)
                             .where(Content.type == t.type, Content.status == "eligible")).all()
            score = scores_for(t.type, [(r.id, r.sitelinks, r.signals or {}) for r in rows])
            order = sorted(rows, key=lambda r: (-score[r.id], r.id))
            kr = [r.id for r in order if "KR" in (r.countries or [])][:t.korea_min]
            intl = [r.id for r in order if _is_intl(r.countries)][:t.intl_min]
            first = set(kr + intl)
            rest = [r.id for r in order if r.id not in first][:t.total - len(first)]
            ids = first | set(rest)
            prev = {r.id for r in rows if r.in_corpus}
            by_id = {r.id: r for r in rows}
            report[t.type] = {
                "eligible": len(rows), "selected": len(ids), "korea_quota": len(kr),
                "korea_total": sum(1 for i in ids if "KR" in (by_id[i].countries or [])),
                "intl_quota": len(intl), "intl_total": sum(1 for i in ids if _is_intl(by_id[i].countries)),
                "changed_vs_previous": len(ids - prev),
                "added_examples": [by_id[i].title for i in sorted(ids - prev, key=lambda i: -score[i])[:8]],
                "dropped_examples": [by_id[i].title for i in sorted(prev - ids, key=lambda i: score[i])[:8]],
            }
            chosen += kr + intl + rest
        if apply:
            s.execute(update(Content).values(in_corpus=False))
            for i in range(0, len(chosen), 1000):
                s.execute(update(Content).where(Content.id.in_(chosen[i:i + 1000])).values(in_corpus=True))
    report["total"] = len(chosen)
    report["applied"] = apply
    return report
