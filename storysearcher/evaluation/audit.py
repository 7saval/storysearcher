"""자동 점검 ⑨ (D-037, D-034): 라벨 없이 검색 결과의 쏠림을 코퍼스 전체와 비교한다.

  1. 인기도 쏠림: 결과 작품의 인기도(sitelinks) 백분위. 유형마다 인기도 규모가 달라 유형 안에서 백분위를 낸다.
     무작위라면 평균 백분위 ≈ 50%, "유형 내 인기 상위 20%" 비율 ≈ 20%.
  2. 국가 쏠림: 작품 질의(W)에서 질의 작품과 국가가 하나라도 같은 결과의 비율 vs 코퍼스에서의 같은 비율.
     자연어 질의(N)는 결과의 국가 분포를 코퍼스와 비교한다.
  3. 각색 쏠림(근사): 제목 꼬리 "(film)", "(2013 film)" 등과 부제(":" 뒤)를 떼고 질의 작품과 같은 제목인 결과를 센다.
     원작 관계(Wikidata P144)는 저장하지 않으므로(D-034) 제목이 다른 각색은 놓친다.
  4. 유형 쏠림: 결과의 영화·드라마·소설 비율. 작품 질의는 질의와 같은 유형의 비율도 본다.

출력은 숫자 요약(dict)과 사람이 읽는 markdown 보고서. 네트워크 요청 없음.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select

from storysearcher.db import Content
from storysearcher.evaluation.queries import EvalQuery

TYPE_LABEL = {"movie": "영화", "series": "드라마", "book": "소설"}
_TAIL = re.compile(r"\s*\([^)]*\)\s*$")


@dataclass(frozen=True)
class Work:
    id: int
    type: str
    title: str
    countries: tuple[str, ...]
    sitelinks: int


def base_title(title: str) -> str:
    """각색 근사 비교용 제목. 'The Great Gatsby (2013 film)' → 'great gatsby', 'Dune: Part Two' → 'dune'."""
    t = title
    while _TAIL.search(t):
        t = _TAIL.sub("", t)
    t = t.split(":")[0].strip().casefold()
    return t[4:] if t.startswith("the ") else t


def popularity_percentiles(works: dict[int, Work]) -> dict[int, float]:
    """유형 안에서 sitelinks 백분위(0~1, 높을수록 인기). 같은 값은 평균 순위."""
    out: dict[int, float] = {}
    for t in TYPE_LABEL:
        group = sorted((w for w in works.values() if w.type == t), key=lambda w: w.sitelinks)
        n = len(group)
        i = 0
        while i < n:
            j = i
            while j + 1 < n and group[j + 1].sitelinks == group[i].sitelinks:
                j += 1
            pct = ((i + j) / 2 + 1) / n
            for w in group[i:j + 1]:
                out[w.id] = pct
            i = j + 1
    return out


def load_corpus(session) -> dict[int, Work]:
    rows = session.execute(select(Content.id, Content.type, Content.title, Content.countries, Content.sitelinks)
                           .where(Content.in_corpus)).all()
    return {r.id: Work(r.id, r.type, r.title, tuple(r.countries or ()), r.sitelinks or 0) for r in rows}


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def audit(queries: list[EvalQuery], ranked: dict[str, list[int]], works: dict[int, Work], k: int = 10) -> dict:
    qmap = {q.id: q for q in queries}
    pct = popularity_percentiles(works)
    groups = {"전체": list(ranked), "W": [q for q in ranked if q.startswith("W")],
              "N": [q for q in ranked if q.startswith("N")]}
    res: dict = {"k": k, "popularity": {}, "type": {}, "country_w": {}, "country_n": {}, "adaptation": {}}

    # 1. 인기도
    for g, qids in groups.items():
        ids = [c for q in qids for c in ranked[q][:k]]
        if ids:
            res["popularity"][g] = {"n": len(ids), "mean_pct": sum(pct[c] for c in ids) / len(ids),
                                    "top20_share": sum(pct[c] > 0.8 for c in ids) / len(ids)}

    # 4. 유형
    corpus_types = Counter(w.type for w in works.values())
    res["type"]["corpus"] = {t: corpus_types[t] / len(works) for t in TYPE_LABEL}
    for g, qids in groups.items():
        ids = [c for q in qids for c in ranked[q][:k]]
        if ids:
            cnt = Counter(works[c].type for c in ids)
            res["type"][g] = {t: cnt[t] / len(ids) for t in TYPE_LABEL}
    same_type = [(works[c].type == qmap[q].work_type) for q in groups["W"] for c in ranked[q][:k]]
    if same_type:
        res["type"]["W_same_type_share"] = sum(same_type) / len(same_type)

    # 2. 국가 (W): 질의별 관측 비율 vs 코퍼스 기대 비율
    per_q = {}
    for q in groups["W"]:
        qc = set(works[qmap[q].content_id].countries) if qmap[q].content_id in works else set()
        if not qc:
            continue
        others = [w for w in works.values() if w.id != qmap[q].content_id]
        expected = sum(bool(qc & set(w.countries)) for w in others) / len(others)
        ids = ranked[q][:k]
        observed = sum(bool(qc & set(works[c].countries)) for c in ids) / len(ids)
        per_q[q] = {"title": qmap[q].text, "countries": sorted(qc), "observed": observed, "expected": expected}
    if per_q:
        res["country_w"] = {
            "per_query": per_q,
            "mean_observed": sum(v["observed"] for v in per_q.values()) / len(per_q),
            "mean_expected": sum(v["expected"] for v in per_q.values()) / len(per_q),
        }
        kr = {q: v for q, v in per_q.items() if "KR" in v["countries"]}
        if kr:
            res["country_w"]["kr_queries"] = {
                "n": len(kr), "mean_observed": sum(v["observed"] for v in kr.values()) / len(kr),
                "mean_expected": sum(v["expected"] for v in kr.values()) / len(kr)}

    # 2. 국가 (N): 결과 국가 분포 vs 코퍼스
    n_ids = [c for q in groups["N"] for c in ranked[q][:k]]
    if n_ids:
        corpus_c = Counter(c for w in works.values() for c in set(w.countries))
        result_c = Counter(c for i in n_ids for c in set(works[i].countries))
        top = [c for c, _ in (corpus_c + result_c).most_common(6)]
        res["country_n"] = {c: {"results": result_c[c] / len(n_ids), "corpus": corpus_c[c] / len(works)}
                            for c in top}
        # 질의 언어별: 한국어 질의가 한국 작품을 끌어오는지(Q-007). 짝 질의(같은 뜻, 다른 언어)는 나란히 비교
        by_lang: dict[str, list[int]] = {}
        for q in groups["N"]:
            by_lang.setdefault(qmap[q].lang or "?", []).extend(ranked[q][:k])
        res["country_n_by_lang"] = {
            lang: {"n": len(ids), **{c: sum(c in works[i].countries for i in ids) / len(ids) for c in top}}
            for lang, ids in sorted(by_lang.items())}
        kr = lambda q: sum("KR" in works[i].countries for i in ranked[q][:k])  # noqa: E731
        pairs = sorted({tuple(sorted((q, qmap[q].pair))) for q in groups["N"]
                        if qmap[q].pair and qmap[q].pair in ranked})
        res["pairs_kr"] = [{"a": a, "b": b, "a_text": qmap[a].text, "b_text": qmap[b].text,
                            "a_lang": qmap[a].lang, "b_lang": qmap[b].lang, "a_kr": kr(a), "b_kr": kr(b),
                            "a_n": len(ranked[a][:k]), "b_n": len(ranked[b][:k])} for a, b in pairs]

    # 3. 각색(근사)
    hits = {}
    for q in groups["W"]:
        qb = base_title(qmap[q].text)
        same = [(r + 1, works[c].title, TYPE_LABEL[works[c].type]) for r, c in enumerate(ranked[q][:k])
                if base_title(works[c].title) == qb]
        if same:
            hits[q] = {"query": qmap[q].text, "matches": same}
    res["adaptation"] = {"queries_with_match": len(hits), "n_w": len(groups["W"]),
                         "matches": sum(len(v["matches"]) for v in hits.values()), "per_query": hits}
    return res


def report_md(res: dict, run_id: int, strategy: str, model: str) -> str:
    k = res["k"]
    lines = [f"# 자동 점검 ⑨ — 평가 실행 {run_id} ({strategy}, {model}, 상위 {k}개)", "",
             "라벨 없이 결과의 쏠림을 코퍼스와 비교한 것이다(D-037). 품질 판단이 아니라 쏠림 신호다.", ""]
    lines += ["## 1. 인기도 (유형 내 sitelinks 백분위)", "",
              "| 묶음 | 결과 수 | 평균 백분위 (무작위 ≈ 50%) | 인기 상위 20% 비율 (무작위 ≈ 20%) |", "|---|---|---|---|"]
    for g, v in res["popularity"].items():
        lines.append(f"| {g} | {v['n']} | {_pct(v['mean_pct'])} | {_pct(v['top20_share'])} |")
    cw = res["country_w"]
    lines += ["", "## 2. 국가", ""]
    if cw:
        lines += [f"작품 질의(W) {len(cw['per_query'])}개: 질의 작품과 국가가 같은 결과 비율 "
                  f"평균 **{_pct(cw['mean_observed'])}** (코퍼스 기대 {_pct(cw['mean_expected'])})", ""]
        if "kr_queries" in cw:
            v = cw["kr_queries"]
            lines += [f"- 한국 작품 질의 {v['n']}개: 관측 **{_pct(v['mean_observed'])}** vs 기대 {_pct(v['mean_expected'])}", ""]
        lines += ["| 질의 | 작품 | 국가 | 같은 국가 결과 | 코퍼스 기대 |", "|---|---|---|---|---|"]
        for q, v in sorted(cw["per_query"].items()):
            lines.append(f"| {q} | {v['title']} | {','.join(v['countries'])} | {_pct(v['observed'])} | {_pct(v['expected'])} |")
    if res["country_n"]:
        lines += ["", "자연어 질의(N) 결과의 국가 분포 (한 작품이 여러 국가면 각각 센다)", "",
                  "| 국가 | 결과 | 코퍼스 |", "|---|---|---|"]
        for c, v in res["country_n"].items():
            lines.append(f"| {c} | {_pct(v['results'])} | {_pct(v['corpus'])} |")
    if res.get("country_n_by_lang"):
        top = list(res["country_n"])
        lines += ["", "질의 언어별 결과 국가 분포 (Q-007: 줄거리는 영어, 질의는 한국어/영어)", "",
                  "| 질의 언어 | 결과 수 | " + " | ".join(top) + " |", "|---|---|" + "---|" * len(top)]
        for lang, v in res["country_n_by_lang"].items():
            lines.append(f"| {lang} | {v['n']} | " + " | ".join(_pct(v[c]) for c in top) + " |")
    if res.get("pairs_kr"):
        lines += ["", "같은 뜻의 짝 질의: 상위 결과 중 한국 작품 수", "", "| 짝 | 질의 | 한국 작품 |", "|---|---|---|"]
        for p in res["pairs_kr"]:
            lines.append(f"| {p['a']} ({p['a_lang']}) | {p['a_text']} | {p['a_kr']}/{p['a_n']} |")
            lines.append(f"| {p['b']} ({p['b_lang']}) | {p['b_text']} | {p['b_kr']}/{p['b_n']} |")
    a = res["adaptation"]
    lines += ["", "## 3. 각색 (제목 기반 근사, D-034)", "",
              f"작품 질의 {a['n_w']}개 중 **{a['queries_with_match']}개**에서 같은 제목 계열 작품이 결과에 나왔다(합계 {a['matches']}편). "
              "제목이 다른 각색은 잡히지 않는다.", ""]
    for q, v in sorted(a["per_query"].items()):
        found = ", ".join(f"{r}위 {t}({ty})" for r, t, ty in v["matches"])
        lines.append(f"- {q} {v['query']}: {found}")
    t = res["type"]
    lines += ["", "## 4. 유형", "", "| 묶음 | 영화 | 드라마 | 소설 |", "|---|---|---|---|"]
    for g in ("corpus", "전체", "W", "N"):
        if g in t:
            name = "코퍼스" if g == "corpus" else g
            lines.append(f"| {name} | " + " | ".join(_pct(t[g][x]) for x in TYPE_LABEL) + " |")
    if "W_same_type_share" in t:
        lines += ["", f"작품 질의 결과 중 질의와 같은 유형: **{_pct(t['W_same_type_share'])}**"]
    return "\n".join(lines) + "\n"
