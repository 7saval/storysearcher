"""Phase 0: 나무위키 줄거리 비교 실험. /w/ 문서만, 3초 간격, 로컬 캐시. 비공개 PoC 용도(D-004)."""
import csv, json, re, sys, time, urllib.parse
from pathlib import Path
import httpx
from bs4 import BeautifulSoup
from collect_wiki import UA

RAW = Path("data/namu_raw"); RAW.mkdir(parents=True, exist_ok=True)
PLOT_KEYS = ("줄거리", "시놉시스", "스토리", "프로그램 소개", "내용", "개요")  # 순서=우선순위 아님, 아래서 합산
STRICT_KEYS = ("줄거리", "시놉시스", "스토리")
# 한국 드라마 9편(+영문 비교용) 후보 제목
CANDS = {
    "D01": ["오징어 게임"], "D02": ["응답하라 1988"], "D03": ["이태원 클라쓰(드라마)", "이태원 클라쓰"],
    "D04": ["사랑의 불시착"], "D05": ["미생(드라마)", "미생"], "D06": ["시그널(드라마)", "시그널"],
    "D07": ["나의 아저씨"], "D08": ["비밀의 숲(드라마)", "비밀의 숲"], "D09": ["킹덤(한국 드라마)", "킹덤(드라마)"],
}


def get(client, title):
    f = RAW / (urllib.parse.quote(title, safe="") + ".html")
    if f.exists():
        return 200, f.read_text(encoding="utf-8")
    r = client.get("https://namu.wiki/w/" + urllib.parse.quote(title))
    time.sleep(3)
    if r.status_code == 200:
        f.write_text(r.text, encoding="utf-8")
    return r.status_code, r.text


def sections(html):
    s = BeautifulSoup(html, "html.parser")
    for t in s(["script", "style"]):
        t.decompose()
    h2s = s.find_all("h2")
    out = []
    for h in h2s:
        name = re.sub(r"^\d+(\.\d+)*\.\s*|\s*\[편집\]\s*$", "", h.get_text(" ", strip=True)).strip()
        parts = []
        for el in h.next_elements:
            if getattr(el, "name", None) == "h2":
                break
            if isinstance(el, str):
                parts.append(el.strip())
        out.append((name, " ".join(p for p in parts if p)))
    return s.title.get_text() if s.title else "", out


def main():
    res = []
    with httpx.Client(headers={"User-Agent": UA}, timeout=30, follow_redirects=True) as c:
        for id_, cands in CANDS.items():
            row = {"id": id_, "status": "not_found", "title_used": "", "strict_words": 0, "broad_words": 0, "subdoc_words": 0, "sections": ""}
            for t in cands:
                code, html = get(c, t)
                if code != 200:
                    continue
                title, secs = sections(html)
                if not secs:
                    continue
                strict = sum(len(b.split()) for n, b in secs if any(k in n for k in STRICT_KEYS))
                broad = sum(len(b.split()) for n, b in secs if any(k in n for k in PLOT_KEYS))
                sub_words = 0
                if strict < 150:  # 줄거리 하위 문서 추적: /w/<제목>/줄거리
                    sub = urllib.parse.quote(t, safe="()") + "/" + urllib.parse.quote("줄거리")
                    if ("/w/" + sub) in html:
                        scode, shtml = get(c, t + "/줄거리")
                        if scode == 200:
                            _, ssecs = sections(shtml)
                            sub_words = sum(len(b.split()) for _, b in ssecs)
                row.update(status="ok", title_used=t, strict_words=strict, broad_words=broad, subdoc_words=sub_words,
                           sections="|".join(n for n, _ in secs[:12]))
                break
            res.append(row); print(row["id"], row["title_used"], row["status"], row["strict_words"], row["broad_words"], row["subdoc_words"])
    with open("data/namu_results.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(res[0].keys()), lineterminator="\r\n"); w.writeheader(); w.writerows(res)


if __name__ == "__main__":
    main()
