"""Phase 0: 국내 도서 10권 — 책소개(도서관 정보나루) vs 줄거리(한국어 Wikipedia) 비교 (D-009).
1초 간격, 원본 캐시. 정보나루 키는 루트 .env의 DATA4LIBRARY_KEY(값은 출력하지 않는다).
비공개 PoC 용도. 정보나루 약관 제12조①5 해석은 미확인(Q-103)."""
# ============================================================================
# 이 파일이 하는 일 (한눈에 보기)
#   seed.csv의 국내 도서 10권(type=book_ko)에 대해
#   1) 한국어 Wikipedia에서 소설 문서를 찾아 "줄거리" 섹션 길이를 잰다.
#   2) 도서관 정보나루 API로 ISBN을 찾고, 그 책의 "책소개" 글을 받는다.
#   3) 두 결과를 data/books_results.csv에 저장한다. (책소개 vs 줄거리 비교용)
# 실행: poc 폴더에서  PYTHONUTF8=1 uv run python collect_books.py
# 정보나루 키 승인 전에는 d4l_status=error("API 활성화 상태가아닙니다")로 기록된다. 승인 후 다시 실행하면 된다.
# ============================================================================

import csv, html, json, re, time, urllib.parse  # html: &lt; 같은 HTML 엔티티 변환
from pathlib import Path
import httpx
from collect_wiki import UA, split_sections  # collect_wiki.py의 User-Agent와 섹션 나누기 함수를 재사용

KO_API = "https://ko.wikipedia.org/w/api.php"  # 한국어 Wikipedia API
D4L = "http://data4library.kr/api"              # 도서관 정보나루 API (http라 키가 평문으로 전송됨에 주의)
DATA = Path("data"); RAW = DATA / "books_raw"; RAW.mkdir(parents=True, exist_ok=True)  # 원본 캐시 폴더
MIN_WORDS = 150  # 한국어는 어절 수. 영어 단어 수와 직접 비교하지 않는다
PLOT_KEYS = ("줄거리", "내용", "시놉시스", "스토리", "작품 내용", "구성")  # 이 단어가 들어간 섹션을 줄거리로 봄
AUTHORS = {  # 동명 도서 구분용 (seed.csv에 저자 열이 없음)
    "K01": "한강", "K02": "조남주", "K03": "박경리", "K04": "신경숙", "K05": "김려령",
    "K06": "김영하", "K07": "구병모", "K08": "김초엽", "K09": "한강", "K10": "정보라",
}


def d4l_key():
    # 루트 폴더의 .env(../.env)에서 DATA4LIBRARY_KEY 값을 읽어 온다. 없으면 빈 문자열.
    # 키 값은 화면에 출력하지 않는다(비밀값).
    for line in Path("../.env").read_text(encoding="utf-8").splitlines():
        if line.startswith("DATA4LIBRARY_KEY="):
            return line.split("=", 1)[1].strip()
    return ""


def cached(name, fn):
    # "캐시가 있으면 파일에서 읽고, 없으면 fn()을 실행해 받아 온 뒤 저장"하는 공용 함수.
    # fn 자리에는 실제로 요청을 보내는 함수를 넘긴다(함수도 값처럼 넘길 수 있다).
    f = RAW / name
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    data = fn(); time.sleep(1)  # 요청 후 1초 쉼
    if data is not None and not data.get("_error"):  # 오류 응답은 저장하지 않는다 → 나중에 다시 시도 가능
        f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def kowiki(c, row):
    # 한국어 Wikipedia에서 이 책의 문서를 찾아 줄거리 길이를 잰다. 결과는 딕셔너리로 돌려준다.
    title, author = row["title"], AUTHORS[row["id"]]

    def search():
        # 검색 API: "제목 저자 소설"로 검색해 상위 5개 문서 제목을 받는다.
        r = c.get(KO_API, params=dict(action="query", format="json", formatversion=2, list="search",
                                      srsearch=f"{title} {author} 소설", srlimit=5)); r.raise_for_status()
        return r.json()
    hits = [h["title"] for h in cached(f"{row['id']}.kosearch.json", search)["query"]["search"]]
    # 제목이 들어간 첫 문서. 동명 문서(영화·드라마)가 먼저 나오면 '(소설)'을 우선
    cands = [h for h in hits if title.replace(" ", "") in h.replace(" ", "")]  # 띄어쓰기 무시하고 제목 포함 여부 비교
    # sort(key=...): 정렬 기준 함수. 0이 가장 앞. "(소설)" 문서 → 제목이 정확히 같은 문서 → 나머지 순
    cands.sort(key=lambda h: (0 if "소설" in h else 1 if h.replace(" ", "") == title.replace(" ", "") else 2))
    if not cands:
        return {"ko_title": "", "ko_status": "no_page", "ko_hits": "|".join(hits)}
    t = cands[0]  # 가장 앞 후보를 사용

    def page():
        # 문서 본문(평문)과 Wikidata ID를 요청
        r = c.get(KO_API, params=dict(action="query", format="json", formatversion=2, redirects=1, titles=t,
                                      prop="extracts|pageprops", explaintext=1, exsectionformat="wiki",
                                      ppprop="wikibase_item")); r.raise_for_status()
        return r.json()
    pg = cached(f"{row['id']}.kowiki.json", page)["query"]["pages"][0]
    text = pg.get("extract", "") or ""
    lead, secs = split_sections(text)  # (도입부, [(섹션 이름, 본문), ...])
    # 이름에 PLOT_KEYS 단어가 들어간 섹션만 이어 붙여 "줄거리"로 본다. 도입부는 제외(드라마와 같은 규칙)
    plot = "\n\n".join(b for n, b in secs if any(k in n for k in PLOT_KEYS))
    (RAW / f"{row['id']}.ko_plot.txt").write_text(plot, encoding="utf-8")  # 사람이 읽어 볼 수 있게 저장
    w = len(plot.split())  # 어절 수
    # 원작이 아닌 각색물 문서 방지 (예: '파과'는 2025년 영화 문서만 있음). 도입부에 '소설'이 없으면 다른 작품으로 본다
    is_novel = "소설" in lead[:300]  # lead[:300] = 앞 300글자만
    status = "wrong_work" if not is_novel else ("ok" if w >= MIN_WORDS else ("insufficient" if w else "no_plot_section"))
    return {"ko_title": pg.get("title", t), "ko_qid": pg.get("pageprops", {}).get("wikibase_item", ""),
            "ko_lead_words": len(lead.split()), "ko_plot_words": w,
            "ko_sections": "|".join(n for n, _ in secs[:12]), "ko_status": status,
            "ko_hits": "|".join(hits)}


def d4l(c, row, key):
    # 도서관 정보나루에서 책소개를 받아 온다. 2단계: ① 도서 검색으로 ISBN13 찾기 → ② 상세 조회로 책소개 받기
    if not key:
        return {"d4l_status": "no_key"}
    title, author = row["title"], AUTHORS[row["id"]]

    def get(ep, **p):
        # ep = API 이름(srchBooks, srchDtlList). **p = 나머지 이름 붙은 인자들을 딕셔너리로 받음
        r = c.get(f"{D4L}/{ep}", params=dict(authKey=key, format="json", **p))
        try:
            j = r.json()
        except ValueError:  # JSON이 아닌 응답(HTML 오류 페이지 등)
            return {"_error": f"http{r.status_code}:non_json"}
        err = j.get("response", {}).get("error")  # 정보나루는 오류를 response.error에 담아 보낸다
        return {"_error": str(err)} if err else j
    # ① 도서 검색: 제목+저자가 동시에 맞는 책 (대출 많은 순으로 정렬돼 옴)
    s = cached(f"{row['id']}.d4l_search.json", lambda: get("srchBooks", title=title, author=author, pageSize=10))
    if s.get("_error"):
        return {"d4l_status": "error", "d4l_error": s["_error"][:120]}  # [:120] = 앞 120글자만 기록
    docs = [d["doc"] for d in s.get("response", {}).get("docs", [])]
    if not docs:
        return {"d4l_status": "no_match"}
    isbn = docs[0].get("isbn13", "")  # 대출 순 정렬의 1순위 판본
    # ② 상세 조회: ISBN13으로 책 정보(책소개 description 포함)를 받음
    dt = cached(f"{row['id']}.d4l_detail.json", lambda: get("srchDtlList", isbn13=isbn))
    if dt.get("_error"):
        return {"d4l_status": "error", "d4l_isbn13": isbn, "d4l_error": dt["_error"][:120]}
    det = dt.get("response", {}).get("detail", [])
    book = det[0].get("book", {}) if det else {}
    # 책소개. &lt; 같은 HTML 엔티티를 < 로 되돌리고(html.unescape) 공백 정리
    desc = re.sub(r"\s+", " ", html.unescape(book.get("description", "") or "")).strip()
    (RAW / f"{row['id']}.d4l_desc.txt").write_text(desc, encoding="utf-8")
    w = len(desc.split())
    # d4l_desc_tail: 책소개의 마지막 15글자. "…"로 끝나면 중간에 잘린 글인지 확인하는 용도
    return {"d4l_isbn13": isbn, "d4l_bookname": book.get("bookname", ""), "d4l_desc_words": w,
            "d4l_desc_tail": desc[-15:], "d4l_status": "ok" if w >= MIN_WORDS else ("short" if w else "no_desc")}


def main():
    rows = [r for r in csv.DictReader(open("seed.csv", encoding="utf-8-sig")) if r["type"] == "book_ko"]  # 국내 도서만
    key = d4l_key(); out = []
    with httpx.Client(headers={"User-Agent": UA}, timeout=30, follow_redirects=True) as c:
        for row in rows:
            res = {"id": row["id"], "title": row["title"], "author": AUTHORS[row["id"]]}
            res.update(kowiki(c, row)); res.update(d4l(c, row, key))  # 두 소스의 결과를 한 행에 합침
            out.append(res)
            print(res["id"], res["title"], "| ko:", res.get("ko_title"), res.get("ko_plot_words"), res["ko_status"],
                  "| d4l:", res["d4l_status"], res.get("d4l_desc_words", ""), res.get("d4l_error", ""))
    # CSV 열 순서 지정 후 저장 (Excel 호환: BOM + CRLF). 값이 없는 열은 빈칸으로 들어간다.
    fields = ["id", "title", "author", "ko_title", "ko_qid", "ko_lead_words", "ko_plot_words", "ko_status",
              "ko_sections", "ko_hits", "d4l_isbn13", "d4l_bookname", "d4l_desc_words", "d4l_desc_tail",
              "d4l_status", "d4l_error"]
    with open(DATA / "books_results.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\r\n"); w.writeheader(); w.writerows(out)


if __name__ == "__main__":
    main()
