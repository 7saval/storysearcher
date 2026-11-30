"""Phase 0: Wikipedia(영문) Plot 수집·확보율 측정. 읽기 전용, 저속(1req/s), 원본 JSON 캐시."""
# ============================================================================
# 이 파일이 하는 일 (한눈에 보기)
#   1) seed.csv(샘플 100편 목록)를 읽는다.
#   2) 작품마다 영문 Wikipedia API에 "이 문서의 본문을 주세요"라고 요청한다.
#   3) 본문에서 줄거리 섹션(Plot, Synopsis …)을 잘라 내고 단어 수를 센다.
#   4) 드라마는 회차 요약(에피소드 표 안의 ShortSummary)도 따로 모은다.
#   5) 결과를 data/wiki_results.csv에 저장하고, 유형별 확보율을 화면에 출력한다.
# 실행: poc 폴더에서  PYTHONUTF8=1 uv run python collect_wiki.py
# ============================================================================

# --- import: 다른 사람이 만든 기능(모듈)을 가져와 쓰겠다는 선언 ---
import csv, json, re, sys, time        # csv: 표 파일 읽기/쓰기, json: JSON 변환, re: 정규표현식(문자열 패턴 찾기), time: 잠깐 쉬기
from datetime import datetime, timezone  # 수집 시각 기록용
from pathlib import Path                 # 파일·폴더 경로를 다루는 도구
import httpx                             # 인터넷에 HTTP 요청을 보내는 외부 라이브러리 (pyproject.toml에 등록됨)

# --- 설정값(상수): 대문자 이름은 "바꾸지 않을 값"이라는 관례 ---
API = "https://en.wikipedia.org/w/api.php"  # 영문 Wikipedia API 주소


# def = 함수(재사용할 코드 묶음) 정의. _로 시작하는 이름은 "이 파일 안에서만 쓰는 함수"라는 관례.
def _contact():
    # poc/.env 파일을 한 줄씩 읽어서 WIKI_CONTACT=... 줄의 값(연락처 URL)을 돌려준다.
    for line in Path(".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("WIKI_CONTACT="):
            return line.split("=", 1)[1].strip()  # "키=값"을 = 기준으로 한 번만 나눠 값 부분만 꺼냄
    raise SystemExit(".env에 WIKI_CONTACT가 필요합니다")  # 못 찾으면 프로그램을 멈춤


# User-Agent: 요청을 보낼 때 "나는 누구다"라고 밝히는 이름표. Wikimedia는 연락처가 없으면 403으로 거절한다.
# f"...{변수}..." 는 f-문자열: 중괄호 안의 값을 문자열에 끼워 넣는다.
UA = f"StorySearcherPoC/0.1 ({_contact()}) httpx"
# 결과 폴더(data)와 원본 캐시 폴더(data/wiki_raw)를 만든다. exist_ok=True: 이미 있으면 그냥 넘어감.
DATA = Path("data"); RAW = DATA / "wiki_raw"; RAW.mkdir(parents=True, exist_ok=True)
# 줄거리로 인정할 섹션 이름들. { } 는 집합(set): 중복 없는 모음, "포함되어 있나?" 검사가 빠르다.
PLOT_NAMES = {"plot", "plot summary", "synopsis", "summary", "premise", "story", "storyline", "overview", "plot synopsis"}
# 넓게 볼 때 추가로 포함할 섹션들. | 는 두 집합을 합친다(합집합).
BROAD_NAMES = PLOT_NAMES | {"series overview", "episodes", "season summaries", "seasons", "plot overview"}
MIN_WORDS = 150  # D-011/D-019 기준  ← 150단어 이상이어야 "줄거리 확보"로 본다


def fetch(client, title):
    # Wikipedia API에 문서 하나를 요청한다.
    #   prop=extracts + explaintext=1 : 위키 문법을 뺀 "평문 본문"을 달라 (TextExtracts 기능. 단, 표는 빠진다)
    #   ppprop=wikibase_item          : Wikidata ID(QID, 예: Q1079)도 같이 달라
    #   redirects=1                   : 다른 문서로 넘겨주는 문서면 최종 문서로 따라가라
    p = dict(action="query", format="json", redirects=1, titles=title, prop="extracts|pageprops",
             explaintext=1, exsectionformat="wiki", ppprop="wikibase_item", formatversion=2)
    r = client.get(API, params=p); r.raise_for_status()  # raise_for_status: 오류 응답(4xx/5xx)이면 예외를 일으킴
    return r.json()  # 응답(JSON 글자)을 파이썬 딕셔너리로 바꿔 돌려줌


def split_sections(text):
    """'== Heading ==' 기준 (level 2) 분리. 하위 섹션(===)은 상위에 포함."""
    # 평문 본문은 "== Plot ==" 같은 줄로 섹션이 구분된다. 정규표현식으로 그 줄을 기준으로 자른다.
    # 괄호로 감싼 부분(섹션 이름)도 결과에 남으므로 parts = [도입부, 이름1, 본문1, 이름2, 본문2, ...] 모양이 된다.
    parts = re.split(r"^==\s*([^=].*?)\s*==\s*$", text, flags=re.M)
    lead = parts[0]; secs = []  # lead = 첫 섹션 제목 전까지의 도입부
    for i in range(1, len(parts), 2):  # 1, 3, 5 … 번째가 섹션 이름, 그 다음 칸이 본문
        secs.append((parts[i].strip(), parts[i + 1].strip()))  # (이름, 본문) 튜플로 모음
    return lead, secs  # 값 두 개를 한 번에 돌려줄 수 있다


def extract_plot(text):
    # [strict 지표] 이름이 PLOT_NAMES에 있는 "첫 번째" 섹션 하나만 줄거리로 본다.
    _, secs = split_sections(text)  # _ 는 "이 값은 안 쓴다"는 관례 이름
    for name, body in secs:
        if name.lower() in PLOT_NAMES:  # 대소문자 무시하고 비교
            # 본문 안의 "=== 소제목 ===" 줄에서 = 기호만 지워 제목 글자만 남긴다.
            return name, re.sub(r"^=+\s*(.*?)\s*=+\s*$", r"\1", body, flags=re.M)
    return None, ""  # 못 찾으면 (없음, 빈 문자열)


def extract_broad(text):
    # [broad 지표] 도입부 + 줄거리 성격 섹션 전부. 도입부의 방영·수상 정보 때문에 부풀려져서 판정에는 쓰지 않는다.
    lead, secs = split_sections(text)
    body = [b for n, b in secs if n.lower() in BROAD_NAMES]  # 리스트 컴프리헨션: 조건에 맞는 것만 골라 새 리스트 만들기
    return "\n\n".join([lead] + body)  # 빈 줄로 이어 붙여 한 덩어리 문자열로


def extract_narrative(text):
    """도입부 제외, 줄거리 성격 섹션(BROAD_NAMES)만. 드라마 판정 기준(2026-11-27 dev-log)."""
    # [narrative 지표] broad에서 도입부만 뺀 것.
    _, secs = split_sections(text)
    return "\n\n".join(b for n, b in secs if n.lower() in BROAD_NAMES)


# --- 회차 요약(ShortSummary): TextExtracts는 표를 버리므로 wikitext에서 직접 추출 (2026-11-30) ---
# wikitext = 위키 문서의 "원본 소스"(편집 화면에 보이는 문법 그대로). 표 안의 회차 요약도 여기엔 남아 있다.
MAX_SUBPAGES = 10  # 작품당 따라갈 시즌·에피소드 목록 문서 상한


def fetch_wikitext(client, title):
    # 문서의 wikitext(원본 소스)를 요청한다. prop=revisions + rvprop=content = "최신판 내용을 달라".
    p = dict(action="query", format="json", formatversion=2, redirects=1, titles=title,
             prop="revisions", rvprop="content", rvslots="main")
    r = client.get(API, params=p); r.raise_for_status(); time.sleep(1)  # 서버 배려: 요청 뒤 1초 쉼
    pg = r.json()["query"]["pages"][0]  # 응답 JSON 안에서 문서 정보 꺼내기
    if pg.get("missing") or pg.get("invalid") or "revisions" not in pg:  # 없는 문서·잘못된 제목
        return pg.get("title", title), None  # None = "값 없음"
    return pg["title"], pg["revisions"][0]["slots"]["main"]["content"]  # (실제 문서 제목, 원본 소스)


def clean_wikitext(w):
    # 위키 문법을 걷어 내고 사람이 읽는 문장만 남긴다.
    w = re.sub(r"<ref[^>/]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", " ", w, flags=re.S)  # 각주(<ref>)와 주석(<!-- -->) 삭제
    for _ in range(3):  # 중첩 템플릿을 안쪽부터 제거
        w = re.sub(r"\{\{[^{}]*\}\}", " ", w)  # {{템플릿}} 삭제. 안에 또 {{ }}가 있을 수 있어 3번 반복
    w = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", w)  # [[링크|보이는 글자]] → 보이는 글자
    w = re.sub(r"<[^>]+>|'{2,}", " ", w)  # 남은 HTML 태그와 굵게/기울임 표시('' ''') 삭제
    return re.sub(r"\s+", " ", w).strip()  # 연속 공백·줄바꿈을 공백 하나로


def short_summaries(w):
    # 에피소드 표의 각 행은 "| ShortSummary = 요약 내용" 형태다. 그 "요약 내용" 부분만 모두 찾는다.
    # 다음 "| 다른항목 =" 줄이나 표의 끝 "}}" 직전까지를 하나의 요약으로 본다.
    raw = re.findall(r"\|\s*ShortSummary\s*=(.*?)(?=\n\s*\|\s*\w+\s*=|\n\s*\}\})", w, flags=re.S)
    return [c for c in (clean_wikitext(x) for x in raw) if c]  # 정리 후 빈 것은 버림


def episode_links(w):
    """회차 표가 다른 문서에 있을 때 따라갈 후보: {{:문서}} 전재, {{Main|...}}, [[List of ... episodes]], [[... season N]]."""
    # 회차 표가 본문서가 아니라 "List of X episodes"나 "X season 1" 같은 별도 문서에 있는 경우가 많다.
    # 그런 문서로 가는 링크 후보를 세 가지 패턴으로 모은다.
    cands = re.findall(r"\{\{\s*:([^|}]+)", w)  # ① {{:다른문서}} — 다른 문서 내용을 통째로 끼워 넣는 문법
    cands += [t for m in re.findall(r"\{\{\s*(?:Main|Main article|Further|See also)\s*\|([^}]+)\}\}", w, flags=re.I)
              for t in m.split("|") if "=" not in t]  # ② {{Main|문서1|문서2}} — "자세한 건 여기" 안내
    cands += re.findall(r"\[\[([^|\]#]*(?:episodes|[Ss]eason \d+|[Ss]eries \d+)[^|\]#]*)", w)  # ③ 일반 링크 중 episodes/season N/series N
    seen, out = set(), []  # seen: 이미 넣은 것 기록(중복 방지), out: 결과(순서 유지)
    for t in (re.sub(r"\s+", " ", c.split("#")[0]).strip() for c in cands):  # 앵커(#Ratings 등) 제거
        if t and t not in seen and re.search(r"episodes|season \d+|series \d+", t, re.I):
            seen.add(t); out.append(t)
    return out


def collect_episodes(client, row):
    """반환: (회차 요약 텍스트, 사용한 문서 목록). 캐시: wiki_raw/<id>.wt.json {문서: wikitext}"""
    # 드라마 한 편의 회차 요약을 본문서 → 목록 문서 → 시즌 문서 순으로 따라가며 모은다.
    cache = RAW / f"{row['id']}.wt.json"
    # 캐시 파일이 있으면 읽고(다시 요청하지 않음), 없으면 빈 딕셔너리로 시작. (값 if 조건 else 값) = 한 줄 if문
    pages = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}

    def get(t):
        # 함수 안의 함수. 캐시에 없을 때만 실제로 요청하고, 결과를 pages에 저장해 둔다.
        if t not in pages:
            title, w = fetch_wikitext(client, t)
            pages[t] = {"title": title, "wikitext": w}
        return pages[t]["wikitext"]
    # 다른 작품 문서로 새지 않도록 작품명(괄호 제외)이 들어간 링크만 따라간다 (예: Wednesday season 1 제외)
    base = re.sub(r"\s*\(.*?\)\s*$", "", row["wiki_title"]).lower()  # "Signal (South Korean TV series)" → "signal"
    same_show = lambda t: base in t.lower()  # lambda = 이름 없는 한 줄짜리 함수. "제목에 작품명이 들어 있나?"
    main_w = get(row["wiki_title"]) or ""  # 본문서 소스. None이면 빈 문자열로 대체
    texts, used = short_summaries(main_w), [row["wiki_title"]] if short_summaries(main_w) else []
    # queue: 앞으로 방문할 문서 목록(대기열), visited: 이미 방문한 문서
    queue, visited = [x for x in episode_links(main_w) if same_show(x)], {row["wiki_title"]}
    resolved = {pages[row["wiki_title"]]["title"]}  # 리다이렉트 중복 방지: (season 1)과 season 1이 같은 문서
    while queue and len(visited) <= MAX_SUBPAGES:  # 대기열이 비거나 상한에 닿을 때까지 반복
        t = queue.pop(0)  # 대기열 맨 앞 하나 꺼내기
        if t in visited:
            continue  # continue = 이번 차례는 건너뛰고 다음 반복으로
        visited.add(t)
        w = get(t)
        if not w or pages[t]["title"] in resolved:  # 없는 문서거나, 이름만 다르고 이미 센 같은 문서면 건너뜀
            continue
        resolved.add(pages[t]["title"])
        s = short_summaries(w)
        if s:
            texts += s; used.append(pages[t]["title"])
        queue += [x for x in episode_links(w) if x not in visited and same_show(x)]  # 목록 문서 → 시즌 문서
    cache.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")  # 다음 실행을 위해 캐시 저장
    return "\n\n".join(texts), used


def main():
    # 프로그램의 시작점. 맨 아래 if __name__ == "__main__": 에서 호출된다.
    rows = list(csv.DictReader(open("seed.csv", encoding="utf-8-sig")))  # seed.csv의 각 행을 {열이름: 값} 딕셔너리로
    out = []  # 작품별 결과를 쌓을 리스트
    # with 문: 블록이 끝나면 연결(client)을 자동으로 닫아 준다. c = HTTP 요청을 보내는 클라이언트
    with httpx.Client(headers={"User-Agent": UA}, timeout=30, follow_redirects=True) as c:
        for row in rows:  # 작품 하나씩 처리
            if not row["wiki_title"]:  # 영문 문서 제목이 없는 작품(국내 도서)은 건너뜀
                out.append({**row, "status": "skipped_no_wiki_title"}); continue  # {**row, ...} = row를 복사하고 항목 추가
            cache = RAW / f"{row['id']}.json"
            if cache.exists():  # 캐시가 있으면 인터넷 요청 없이 파일에서 읽음 (재실행이 빠르고 서버에 부담 없음)
                data = json.loads(cache.read_text(encoding="utf-8"))
            else:
                try:  # try/except: 오류가 나도 프로그램이 죽지 않고 기록만 하고 넘어가게
                    data = fetch(c, row["wiki_title"])
                except Exception as e:
                    out.append({**row, "status": f"error:{type(e).__name__}"}); continue
                data["_fetched_at"] = datetime.now(timezone.utc).isoformat()  # 언제 받았는지 기록
                cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                time.sleep(1)  # 1초 쉼 (Wikipedia 서버 배려)
            pages = data.get("query", {}).get("pages", [])  # .get(키, 기본값): 키가 없어도 오류 대신 기본값
            pg = pages[0] if pages else {}
            if pg.get("missing") or not pg:  # 문서가 없음
                out.append({**row, "status": "page_missing"}); continue
            text = pg.get("extract", "") or ""  # 평문 본문
            sec, plot = extract_plot(text)  # strict
            words = len(plot.split())  # 공백으로 나눈 조각 수 = 단어 수
            broad = extract_broad(text); bwords = len(broad.split())  # broad
            # 나중에 사람이 읽어 볼 수 있도록 추출한 텍스트를 파일로 남김
            (RAW / f"{row['id']}.broad.txt").write_text(broad, encoding="utf-8")
            (RAW / f"{row['id']}.plot.txt").write_text(plot, encoding="utf-8")
            nwords = len(extract_narrative(text).split())  # narrative
            ewords, epages = 0, []
            if row["type"] == "drama":  # 회차 요약은 드라마만
                ep_text, epages = collect_episodes(c, row)
                ewords = len(ep_text.split())
                (RAW / f"{row['id']}.episodes.txt").write_text(ep_text, encoding="utf-8")
            out.append({**row, "resolved_title": pg.get("title"), "qid": pg.get("pageprops", {}).get("wikibase_item", ""),
                        "plot_section": sec or "", "plot_words": words, "broad_words": bwords,
                        "status": "ok" if words >= MIN_WORDS else ("insufficient" if words else "no_plot_section"),
                        "narrative_words": nwords, "episode_words": ewords, "episode_pages": "|".join(epages)})
    # CSV로 저장. utf-8-sig = BOM 포함(Excel에서 한글 안 깨짐), \r\n = Windows 줄바꿈
    fields = list(rows[0].keys()) + ["resolved_title", "qid", "plot_section", "plot_words", "broad_words", "status",
                                     "narrative_words", "episode_words", "episode_pages"]
    with open(DATA / "wiki_results.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\r\n"); w.writeheader(); w.writerows(out)
    # 요약
    # 유형별로 "150단어 이상인 작품 수 / 전체"를 지표 4개로 출력한다.
    for t in ("movie", "drama", "book_en"):
        g = [o for o in out if o["type"] == t]  # 해당 유형만 고름
        ok = sum(o["status"] == "ok" for o in g)  # True는 1, False는 0으로 더해지므로 "조건을 만족한 개수"가 된다
        ws = [o["plot_words"] for o in g if o.get("plot_words")]
        bk = sum(int(o.get("broad_words") or 0) >= MIN_WORDS for o in g)
        nk = sum(int(o.get("narrative_words") or 0) >= MIN_WORDS for o in g)
        # D-026 판정: narrative와 회차 요약 중 큰 쪽이 150 이상이면 확보
        ek = sum(max(int(o.get("narrative_words") or 0), int(o.get("episode_words") or 0)) >= MIN_WORDS for o in g)
        # {값:.0%} = 백분율로 소수점 없이, {값:.0f} = 소수점 없는 숫자
        print(f"{t}: strict {ok}/{len(g)} ({ok/len(g):.0%}) | broad {bk}/{len(g)} ({bk/len(g):.0%}) | "
              f"narrative {nk}/{len(g)} ({nk/len(g):.0%}) | narrative|episode {ek}/{len(g)} ({ek/len(g):.0%}) | "
              f"strict 평균 {sum(ws)/len(ws) if ws else 0:.0f}단어")
    for o in out:  # strict 기준 미달 작품 목록 출력
        if o["status"] not in ("ok", "skipped_no_wiki_title"):
            print(" -", o["id"], o["title"], o["status"], o.get("plot_words", ""))


# 이 파일을 직접 실행했을 때만 main()을 부른다.
# (다른 파일에서 import collect_wiki 로 함수만 가져다 쓸 때는 실행되지 않음 — collect_namu.py, collect_books.py가 그렇게 쓴다)
if __name__ == "__main__":
    main()
