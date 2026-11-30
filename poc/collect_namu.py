"""Phase 0: 나무위키 줄거리 비교 실험. /w/ 문서만, 3초 간격, 로컬 캐시. 비공개 PoC 용도(D-004)."""
# ============================================================================
# 이 파일이 하는 일 (한눈에 보기)
#   한국 드라마 9편의 나무위키 문서 HTML을 받아, 줄거리 섹션의 길이를 잰다.
#   줄거리가 "X/줄거리"라는 하위 문서로 분리돼 있으면 그 문서도 따라가서 잰다.
#   결과는 data/namu_results.csv. Wikipedia 결과(collect_wiki.py)와 비교하는 실험용이다.
# 주의: 2026-11-30부터 나무위키가 자동 요청을 Cloudflare로 차단(403)한다.
#       캐시(data/namu_raw)에 없는 문서는 이제 받을 수 없다. 우회하지 않는다.
# ============================================================================

import csv, json, re, sys, time, urllib.parse  # urllib.parse: 한글 제목을 URL에 넣을 수 있게 변환(인코딩)
from pathlib import Path
import httpx
from bs4 import BeautifulSoup  # BeautifulSoup: HTML 문서를 태그 단위로 다룰 수 있게 해 주는 라이브러리
from collect_wiki import UA    # 다른 파일(collect_wiki.py)에 만들어 둔 User-Agent 값을 재사용

RAW = Path("data/namu_raw"); RAW.mkdir(parents=True, exist_ok=True)  # HTML 원본 캐시 폴더
# 튜플 ( ) : 바꿀 수 없는 리스트. 섹션 이름에 이 단어가 "들어 있으면" 해당 섹션으로 본다.
PLOT_KEYS = ("줄거리", "시놉시스", "스토리", "프로그램 소개", "내용", "개요")  # 순서=우선순위 아님, 아래서 합산
STRICT_KEYS = ("줄거리", "시놉시스", "스토리")
# 한국 드라마 9편(+영문 비교용) 후보 제목
# 딕셔너리 {키: 값}. 작품 ID → 시도할 문서 제목 목록. 앞에서부터 시도해 처음 성공한 문서를 쓴다.
# (나무위키는 동명 문서가 많아 "(드라마)"가 붙은 제목을 먼저 시도)
CANDS = {
    "D01": ["오징어 게임"], "D02": ["응답하라 1988"], "D03": ["이태원 클라쓰(드라마)", "이태원 클라쓰"],
    "D04": ["사랑의 불시착"], "D05": ["미생(드라마)", "미생"], "D06": ["시그널(드라마)", "시그널"],
    "D07": ["나의 아저씨"], "D08": ["비밀의 숲(드라마)", "비밀의 숲"], "D09": ["킹덤(한국 드라마)", "킹덤(드라마)"],
}


def get(client, title):
    # 문서 HTML을 가져온다. 캐시 파일이 있으면 그걸 쓰고, 없을 때만 실제로 요청한다.
    # 반환: (HTTP 상태 코드, HTML 문자열). 200 = 성공.
    f = RAW / (urllib.parse.quote(title, safe="") + ".html")  # 한글·/ 등을 %EC%98… 형태로 바꿔 파일 이름으로 사용
    if f.exists():
        return 200, f.read_text(encoding="utf-8")
    r = client.get("https://namu.wiki/w/" + urllib.parse.quote(title))
    time.sleep(3)  # 3초 쉼 (서버 배려, PoC 규칙)
    if r.status_code == 200:  # 성공한 응답만 캐시에 저장
        f.write_text(r.text, encoding="utf-8")
    return r.status_code, r.text


def sections(html):
    # HTML에서 섹션(큰 제목 h2 단위)별로 (섹션 이름, 본문 텍스트)를 뽑아낸다.
    s = BeautifulSoup(html, "html.parser")  # HTML 글자를 "태그 나무" 구조로 해석
    for t in s(["script", "style"]):  # 자바스크립트·CSS는 본문이 아니므로 제거
        t.decompose()
    h2s = s.find_all("h2")  # 모든 h2(섹션 제목) 태그 찾기
    out = []
    for h in h2s:
        # 제목 글자에서 "6. "같은 번호와 끝의 "[편집]"을 지워 "줄거리"만 남김
        name = re.sub(r"^\d+(\.\d+)*\.\s*|\s*\[편집\]\s*$", "", h.get_text(" ", strip=True)).strip()
        parts = []
        # next_elements: 이 제목 "다음에 오는" 모든 요소를 문서 순서대로 훑는다.
        # (나무위키는 제목과 본문이 서로 다른 div에 들어 있어서 "형제 태그"로는 본문을 못 찾았다 — 11-27 디버깅)
        for el in h.next_elements:
            if getattr(el, "name", None) == "h2":  # 다음 섹션 제목을 만나면 멈춤
                break
            if isinstance(el, str):  # 태그가 아니라 글자 조각이면 모음
                parts.append(el.strip())
        out.append((name, " ".join(p for p in parts if p)))
    return s.title.get_text() if s.title else "", out  # (페이지 제목, 섹션 목록)


def main():
    res = []
    with httpx.Client(headers={"User-Agent": UA}, timeout=30, follow_redirects=True) as c:
        for id_, cands in CANDS.items():  # .items(): (키, 값) 쌍으로 하나씩
            # 기본값으로 "못 찾음" 결과를 만들어 두고, 성공하면 덮어쓴다.
            row = {"id": id_, "status": "not_found", "title_used": "", "strict_words": 0, "broad_words": 0, "subdoc_words": 0, "sections": ""}
            for t in cands:  # 후보 제목을 순서대로 시도
                code, html = get(c, t)
                if code != 200:
                    continue  # 실패하면 다음 후보로
                title, secs = sections(html)
                if not secs:
                    continue
                # 섹션 이름에 키워드가 들어 있는 섹션들의 단어(어절) 수 합계
                # any(...) = 하나라도 참이면 참
                strict = sum(len(b.split()) for n, b in secs if any(k in n for k in STRICT_KEYS))
                broad = sum(len(b.split()) for n, b in secs if any(k in n for k in PLOT_KEYS))
                sub_words = 0
                if strict < 150:  # 줄거리 하위 문서 추적: /w/<제목>/줄거리
                    # 본문에 "자세한 내용은 X/줄거리 문서를 참고" 링크가 있는지 HTML에서 찾는다.
                    # safe="()" : 링크는 괄호를 인코딩하지 않으므로 똑같이 맞춰야 문자열 비교가 된다 (11-27 디버깅)
                    sub = urllib.parse.quote(t, safe="()") + "/" + urllib.parse.quote("줄거리")
                    if ("/w/" + sub) in html:
                        scode, shtml = get(c, t + "/줄거리")
                        if scode == 200:
                            _, ssecs = sections(shtml)
                            sub_words = sum(len(b.split()) for _, b in ssecs)  # 하위 문서는 전체 길이를 셈
                # .update(): 딕셔너리 값을 한꺼번에 바꿈
                row.update(status="ok", title_used=t, strict_words=strict, broad_words=broad, subdoc_words=sub_words,
                           sections="|".join(n for n, _ in secs[:12]))  # 앞 12개 섹션 이름을 | 로 이어 기록
                break  # 성공했으니 남은 후보는 시도하지 않음
            res.append(row); print(row["id"], row["title_used"], row["status"], row["strict_words"], row["broad_words"], row["subdoc_words"])
    # 결과 저장 (Excel 호환: BOM + CRLF)
    with open("data/namu_results.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(res[0].keys()), lineterminator="\r\n"); w.writeheader(); w.writerows(res)


if __name__ == "__main__":
    main()
