"""국내 도서 10권: 국립중앙도서관 ISBN 서지정보 API의 책소개·서평 길이 측정 (D-028 재검토 조건 확인용).

명세: https://www.nl.go.kr/NL/contents/N31101030500.do (2026-12-01 확인)
  - 요청: https://www.nl.go.kr/seoji/SearchApi.do, 인증 변수 cert_key
  - BOOK_INTRODUCTION(책소개), BOOK_SUMMARY(서평), 각 *_URL(파일 URL, "21년 2월까지 생성된 데이터 제공")
  - 이용 조건(한도·저장·AI 이용)은 명세 페이지에 없음 → 미확인. 비공개 PoC 측정 용도로만 쓴다.
키는 루트 .env의 NL_API_KEY(값은 출력하지 않는다). 1초 간격, 원본 캐시 data/books_raw/ (git 제외).
실행: poc 폴더에서  PYTHONUTF8=1 uv run python collect_nl.py
"""
# ============================================================================
# 이 파일이 하는 일 (한눈에 보기)
#   seed.csv의 국내 도서 10권에 대해
#   1) Phase 0에서 고른 판본(정보나루 대출 1순위)의 ISBN13으로 조회한다.
#   2) 제목+저자로 조회해 여러 판본 중 책소개가 가장 긴 판본을 찾는다.
#   3) 본문 필드가 비어 있고 파일 URL만 있으면 그 파일을 받아 본다.
#   4) 결과를 data/nl_results.csv에, 본문을 data/books_raw/K??.nl_*.txt에 저장한다.
# ============================================================================

import csv, hashlib, html, json, re, time
from pathlib import Path
import httpx
from collect_wiki import UA

API = "https://www.nl.go.kr/seoji/SearchApi.do"
DATA = Path("data"); RAW = DATA / "books_raw"; RAW.mkdir(parents=True, exist_ok=True)
MIN_WORDS = 150  # 한국어 어절 수 (Phase 0과 같은 기준)
AUTHORS = {
    "K01": "한강", "K02": "조남주", "K03": "박경리", "K04": "신경숙", "K05": "김려령",
    "K06": "김영하", "K07": "구병모", "K08": "김초엽", "K09": "한강", "K10": "정보라",
}
FIELDS = ("BOOK_INTRODUCTION", "BOOK_SUMMARY")
_last = [0.0]


def nl_key():
    for line in Path("../.env").read_text(encoding="utf-8").splitlines():
        if line.startswith("NL_API_KEY="):
            return line.split("=", 1)[1].strip()
    return ""


def pause():
    wait = 1.0 - (time.monotonic() - _last[0])  # 직전 요청과 1초 간격
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.monotonic()


def search(c, key, name, **params):
    """SearchApi.do 호출. 캐시가 있으면 파일에서 읽는다. 오류 응답은 저장하지 않는다."""
    f = RAW / f"{name}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    pause()
    try:
        r = c.get(API, params=dict(cert_key=key, result_style="json", page_no=1, **params))
    except httpx.HTTPError as e:  # 예외 메시지에는 키가 든 URL이 섞일 수 있어 종류만 남긴다
        return {"_error": type(e).__name__}
    try:
        j = r.json()
    except ValueError:
        return {"_error": f"http{r.status_code}:non_json"}
    if "docs" not in j:  # 오류 코드(010, 011 등)는 docs 없이 온다
        return {"_error": json.dumps(j, ensure_ascii=False)[:120]}
    f.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
    return j


def fetch_file(c, url):
    """*_URL 파일을 받는다(본문 필드가 비었을 때만). 텍스트로 읽을 수 있으면 돌려준다."""
    f = RAW / f"nlfile_{hashlib.sha256(url.encode()).hexdigest()[:16]}.bin"
    if not f.exists():
        pause()
        try:
            r = c.get(url)
        except httpx.HTTPError as e:
            return "", type(e).__name__
        if r.status_code != 200:
            return "", f"http{r.status_code}"
        f.write_bytes(r.content)
    b = f.read_bytes()
    for enc in ("utf-8", "cp949"):
        try:
            return b.decode(enc), "ok"
        except UnicodeDecodeError:
            pass
    return "", "binary"


def clean(s):
    s = html.unescape(s or "")
    s = re.sub(r"<[^>]+>", " ", s)  # HTML 태그 제거
    return re.sub(r"\s+", " ", s).strip()


def words(s):
    return len(s.split())


def measure(c, doc, rid, tag):
    """판본 1건의 책소개·서평 길이. 본문이 비고 파일 URL만 있으면 파일을 받아 본다."""
    out = {f"{tag}_isbn": doc.get("EA_ISBN", ""), f"{tag}_title": doc.get("TITLE", "")[:40],
           f"{tag}_publisher": doc.get("PUBLISHER", ""), f"{tag}_date": doc.get("PUBLISH_PREDATE", "")}
    for fld in FIELDS:
        short = "intro" if fld == "BOOK_INTRODUCTION" else "review"
        text, src = clean(doc.get(fld)), "field"
        if not text and doc.get(f"{fld}_URL"):
            raw, status = fetch_file(c, doc[f"{fld}_URL"])
            text, src = clean(raw), f"url:{status}"
        elif not text:
            src = "none"
        (RAW / f"{rid}.nl_{tag}_{short}.txt").write_text(text, encoding="utf-8")
        out[f"{tag}_{short}_words"] = words(text)
        out[f"{tag}_{short}_src"] = src
    return out


def main():
    key = nl_key()
    if not key:
        raise SystemExit("NL_API_KEY가 루트 .env에 없습니다")
    rows = [r for r in csv.DictReader(open("seed.csv", encoding="utf-8-sig")) if r["type"] == "book_ko"]
    out = []
    with httpx.Client(headers={"User-Agent": UA}, timeout=30, follow_redirects=True) as c:
        for row in rows:
            rid, title, author = row["id"], row["title"], AUTHORS[row["id"]]
            res = {"id": rid, "title": title, "author": author}
            # ① Phase 0 판본(정보나루 대출 1순위)의 ISBN13
            d4l = json.loads((RAW / f"{rid}.d4l_search.json").read_text(encoding="utf-8"))
            isbn = d4l["response"]["docs"][0]["doc"]["isbn13"]
            j = search(c, key, f"{rid}.nl_isbn", page_size=10, isbn=isbn)
            if j.get("_error"):
                res["error"] = j["_error"]; out.append(res); print(rid, title, "오류", j["_error"]); continue
            docs = j.get("docs", [])
            res["isbn_hits"] = len(docs)
            if docs:
                res.update(measure(c, docs[0], rid, "p0"))
            # ② 제목+저자: 판본 여러 개 중 책소개가 가장 긴 것
            j2 = search(c, key, f"{rid}.nl_title", page_size=50, title=title, author=author)
            docs2 = j2.get("docs", []) if not j2.get("_error") else []
            res["title_hits"] = len(docs2)
            res["editions_with_intro"] = sum(1 for d in docs2 if clean(d.get("BOOK_INTRODUCTION")))
            res["editions_with_review"] = sum(1 for d in docs2 if clean(d.get("BOOK_SUMMARY")))
            if docs2:
                best = max(docs2, key=lambda d: words(clean(d.get("BOOK_INTRODUCTION"))) + words(clean(d.get("BOOK_SUMMARY"))))
                res.update(measure(c, best, rid, "best"))
            out.append(res)
            print(rid, title, "| ISBN 판본 소개/서평:", res.get("p0_intro_words"), res.get("p0_review_words"),
                  "| 판본", res["title_hits"], "개 중 최장 소개/서평:", res.get("best_intro_words"), res.get("best_review_words"),
                  res.get("best_intro_src"), res.get("best_review_src"))
    fields = ["id", "title", "author", "error", "isbn_hits", "p0_isbn", "p0_title", "p0_publisher", "p0_date",
              "p0_intro_words", "p0_intro_src", "p0_review_words", "p0_review_src",
              "title_hits", "editions_with_intro", "editions_with_review",
              "best_isbn", "best_title", "best_publisher", "best_date",
              "best_intro_words", "best_intro_src", "best_review_words", "best_review_src"]
    with open(DATA / "nl_results.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\r\n"); w.writeheader(); w.writerows(out)


if __name__ == "__main__":
    main()
