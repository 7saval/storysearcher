"""Phase 0: 국내 도서 10권 — 책소개(도서관 정보나루) vs 줄거리(한국어 Wikipedia) 비교 (D-009).
1초 간격, 원본 캐시. 정보나루 키는 루트 .env의 DATA4LIBRARY_KEY(값은 출력하지 않는다).
비공개 PoC 용도. 정보나루 약관 제12조①5 해석은 미확인(Q-103)."""
import csv, json, re, time, urllib.parse
from pathlib import Path
import httpx
from collect_wiki import UA, split_sections

KO_API = "https://ko.wikipedia.org/w/api.php"
D4L = "http://data4library.kr/api"
DATA = Path("data"); RAW = DATA / "books_raw"; RAW.mkdir(parents=True, exist_ok=True)
MIN_WORDS = 150  # 한국어는 어절 수. 영어 단어 수와 직접 비교하지 않는다
PLOT_KEYS = ("줄거리", "내용", "시놉시스", "스토리", "작품 내용", "구성")
AUTHORS = {  # 동명 도서 구분용 (seed.csv에 저자 열이 없음)
    "K01": "한강", "K02": "조남주", "K03": "박경리", "K04": "신경숙", "K05": "김려령",
    "K06": "김영하", "K07": "구병모", "K08": "김초엽", "K09": "한강", "K10": "정보라",
}


def d4l_key():
    for line in Path("../.env").read_text(encoding="utf-8").splitlines():
        if line.startswith("DATA4LIBRARY_KEY="):
            return line.split("=", 1)[1].strip()
    return ""


def cached(name, fn):
    f = RAW / name
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    data = fn(); time.sleep(1)
    if data is not None and not data.get("_error"):
        f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def kowiki(c, row):
    title, author = row["title"], AUTHORS[row["id"]]
    def search():
        r = c.get(KO_API, params=dict(action="query", format="json", formatversion=2, list="search",
                                      srsearch=f"{title} {author} 소설", srlimit=5)); r.raise_for_status()
        return r.json()
    hits = [h["title"] for h in cached(f"{row['id']}.kosearch.json", search)["query"]["search"]]
    # 제목이 들어간 첫 문서. 동명 문서(영화·드라마)가 먼저 나오면 '(소설)'을 우선
    cands = [h for h in hits if title.replace(" ", "") in h.replace(" ", "")]
    cands.sort(key=lambda h: (0 if "소설" in h else 1 if h.replace(" ", "") == title.replace(" ", "") else 2))
    if not cands:
        return {"ko_title": "", "ko_status": "no_page", "ko_hits": "|".join(hits)}
    t = cands[0]
    def page():
        r = c.get(KO_API, params=dict(action="query", format="json", formatversion=2, redirects=1, titles=t,
                                      prop="extracts|pageprops", explaintext=1, exsectionformat="wiki",
                                      ppprop="wikibase_item")); r.raise_for_status()
        return r.json()
    pg = cached(f"{row['id']}.kowiki.json", page)["query"]["pages"][0]
    text = pg.get("extract", "") or ""
    lead, secs = split_sections(text)
    plot = "\n\n".join(b for n, b in secs if any(k in n for k in PLOT_KEYS))
    (RAW / f"{row['id']}.ko_plot.txt").write_text(plot, encoding="utf-8")
    w = len(plot.split())
    # 원작이 아닌 각색물 문서 방지 (예: '파과'는 2025년 영화 문서만 있음). 도입부에 '소설'이 없으면 다른 작품으로 본다
    is_novel = "소설" in lead[:300]
    status = "wrong_work" if not is_novel else ("ok" if w >= MIN_WORDS else ("insufficient" if w else "no_plot_section"))
    return {"ko_title": pg.get("title", t), "ko_qid": pg.get("pageprops", {}).get("wikibase_item", ""),
            "ko_lead_words": len(lead.split()), "ko_plot_words": w,
            "ko_sections": "|".join(n for n, _ in secs[:12]), "ko_status": status,
            "ko_hits": "|".join(hits)}


def d4l(c, row, key):
    if not key:
        return {"d4l_status": "no_key"}
    title, author = row["title"], AUTHORS[row["id"]]
    def get(ep, **p):
        r = c.get(f"{D4L}/{ep}", params=dict(authKey=key, format="json", **p))
        try:
            j = r.json()
        except ValueError:
            return {"_error": f"http{r.status_code}:non_json"}
        err = j.get("response", {}).get("error")
        return {"_error": str(err)} if err else j
    s = cached(f"{row['id']}.d4l_search.json", lambda: get("srchBooks", title=title, author=author, pageSize=10))
    if s.get("_error"):
        return {"d4l_status": "error", "d4l_error": s["_error"][:120]}
    docs = [d["doc"] for d in s.get("response", {}).get("docs", [])]
    if not docs:
        return {"d4l_status": "no_match"}
    isbn = docs[0].get("isbn13", "")  # 대출 순 정렬의 1순위 판본
    dt = cached(f"{row['id']}.d4l_detail.json", lambda: get("srchDtlList", isbn13=isbn))
    if dt.get("_error"):
        return {"d4l_status": "error", "d4l_isbn13": isbn, "d4l_error": dt["_error"][:120]}
    det = dt.get("response", {}).get("detail", [])
    book = det[0].get("book", {}) if det else {}
    desc = re.sub(r"\s+", " ", book.get("description", "") or "").strip()
    (RAW / f"{row['id']}.d4l_desc.txt").write_text(desc, encoding="utf-8")
    w = len(desc.split())
    return {"d4l_isbn13": isbn, "d4l_bookname": book.get("bookname", ""), "d4l_desc_words": w,
            "d4l_desc_tail": desc[-15:], "d4l_status": "ok" if w >= MIN_WORDS else ("short" if w else "no_desc")}


def main():
    rows = [r for r in csv.DictReader(open("seed.csv", encoding="utf-8-sig")) if r["type"] == "book_ko"]
    key = d4l_key(); out = []
    with httpx.Client(headers={"User-Agent": UA}, timeout=30, follow_redirects=True) as c:
        for row in rows:
            res = {"id": row["id"], "title": row["title"], "author": AUTHORS[row["id"]]}
            res.update(kowiki(c, row)); res.update(d4l(c, row, key))
            out.append(res)
            print(res["id"], res["title"], "| ko:", res.get("ko_title"), res.get("ko_plot_words"), res["ko_status"],
                  "| d4l:", res["d4l_status"], res.get("d4l_desc_words", ""), res.get("d4l_error", ""))
    fields = ["id", "title", "author", "ko_title", "ko_qid", "ko_lead_words", "ko_plot_words", "ko_status",
              "ko_sections", "ko_hits", "d4l_isbn13", "d4l_bookname", "d4l_desc_words", "d4l_desc_tail",
              "d4l_status", "d4l_error"]
    with open(DATA / "books_results.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\r\n"); w.writeheader(); w.writerows(out)


if __name__ == "__main__":
    main()
