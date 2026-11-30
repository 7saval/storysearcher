"""Phase 0: Wikipedia(영문) Plot 수집·확보율 측정. 읽기 전용, 저속(1req/s), 원본 JSON 캐시."""
import csv, json, re, sys, time
from datetime import datetime, timezone
from pathlib import Path
import httpx

API = "https://en.wikipedia.org/w/api.php"
def _contact():
    for line in Path(".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("WIKI_CONTACT="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(".env에 WIKI_CONTACT가 필요합니다")
UA = f"StorySearcherPoC/0.1 ({_contact()}) httpx"
DATA = Path("data"); RAW = DATA / "wiki_raw"; RAW.mkdir(parents=True, exist_ok=True)
PLOT_NAMES = {"plot", "plot summary", "synopsis", "summary", "premise", "story", "storyline", "overview", "plot synopsis"}
BROAD_NAMES = PLOT_NAMES | {"series overview", "episodes", "season summaries", "seasons", "plot overview"}
MIN_WORDS = 150  # D-011/D-019 기준


def fetch(client, title):
    p = dict(action="query", format="json", redirects=1, titles=title, prop="extracts|pageprops",
             explaintext=1, exsectionformat="wiki", ppprop="wikibase_item", formatversion=2)
    r = client.get(API, params=p); r.raise_for_status()
    return r.json()


def split_sections(text):
    """'== Heading ==' 기준 (level 2) 분리. 하위 섹션(===)은 상위에 포함."""
    parts = re.split(r"^==\s*([^=].*?)\s*==\s*$", text, flags=re.M)
    lead = parts[0]; secs = []
    for i in range(1, len(parts), 2):
        secs.append((parts[i].strip(), parts[i + 1].strip()))
    return lead, secs


def extract_plot(text):
    _, secs = split_sections(text)
    for name, body in secs:
        if name.lower() in PLOT_NAMES:
            return name, re.sub(r"^=+\s*(.*?)\s*=+\s*$", r"\1", body, flags=re.M)
    return None, ""


def extract_broad(text):
    lead, secs = split_sections(text)
    body = [b for n, b in secs if n.lower() in BROAD_NAMES]
    return "\n\n".join([lead] + body)


def extract_narrative(text):
    """도입부 제외, 줄거리 성격 섹션(BROAD_NAMES)만. 드라마 판정 기준(2026-11-27 dev-log)."""
    _, secs = split_sections(text)
    return "\n\n".join(b for n, b in secs if n.lower() in BROAD_NAMES)


# --- 회차 요약(ShortSummary): TextExtracts는 표를 버리므로 wikitext에서 직접 추출 (2026-11-30) ---
MAX_SUBPAGES = 10  # 작품당 따라갈 시즌·에피소드 목록 문서 상한


def fetch_wikitext(client, title):
    p = dict(action="query", format="json", formatversion=2, redirects=1, titles=title,
             prop="revisions", rvprop="content", rvslots="main")
    r = client.get(API, params=p); r.raise_for_status(); time.sleep(1)
    pg = r.json()["query"]["pages"][0]
    if pg.get("missing") or pg.get("invalid") or "revisions" not in pg:  # 없는 문서·잘못된 제목
        return pg.get("title", title), None
    return pg["title"], pg["revisions"][0]["slots"]["main"]["content"]


def clean_wikitext(w):
    w = re.sub(r"<ref[^>/]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", " ", w, flags=re.S)
    for _ in range(3):  # 중첩 템플릿을 안쪽부터 제거
        w = re.sub(r"\{\{[^{}]*\}\}", " ", w)
    w = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", w)
    w = re.sub(r"<[^>]+>|'{2,}", " ", w)
    return re.sub(r"\s+", " ", w).strip()


def short_summaries(w):
    raw = re.findall(r"\|\s*ShortSummary\s*=(.*?)(?=\n\s*\|\s*\w+\s*=|\n\s*\}\})", w, flags=re.S)
    return [c for c in (clean_wikitext(x) for x in raw) if c]


def episode_links(w):
    """회차 표가 다른 문서에 있을 때 따라갈 후보: {{:문서}} 전재, {{Main|...}}, [[List of ... episodes]], [[... season N]]."""
    cands = re.findall(r"\{\{\s*:([^|}]+)", w)
    cands += [t for m in re.findall(r"\{\{\s*(?:Main|Main article|Further|See also)\s*\|([^}]+)\}\}", w, flags=re.I)
              for t in m.split("|") if "=" not in t]
    cands += re.findall(r"\[\[([^|\]#]*(?:episodes|[Ss]eason \d+|[Ss]eries \d+)[^|\]#]*)", w)
    seen, out = set(), []
    for t in (re.sub(r"\s+", " ", c.split("#")[0]).strip() for c in cands):  # 앵커(#Ratings 등) 제거
        if t and t not in seen and re.search(r"episodes|season \d+|series \d+", t, re.I):
            seen.add(t); out.append(t)
    return out


def collect_episodes(client, row):
    """반환: (회차 요약 텍스트, 사용한 문서 목록). 캐시: wiki_raw/<id>.wt.json {문서: wikitext}"""
    cache = RAW / f"{row['id']}.wt.json"
    pages = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    def get(t):
        if t not in pages:
            title, w = fetch_wikitext(client, t)
            pages[t] = {"title": title, "wikitext": w}
        return pages[t]["wikitext"]
    # 다른 작품 문서로 새지 않도록 작품명(괄호 제외)이 들어간 링크만 따라간다 (예: Wednesday season 1 제외)
    base = re.sub(r"\s*\(.*?\)\s*$", "", row["wiki_title"]).lower()
    same_show = lambda t: base in t.lower()
    main_w = get(row["wiki_title"]) or ""
    texts, used = short_summaries(main_w), [row["wiki_title"]] if short_summaries(main_w) else []
    queue, visited = [x for x in episode_links(main_w) if same_show(x)], {row["wiki_title"]}
    resolved = {pages[row["wiki_title"]]["title"]}  # 리다이렉트 중복 방지: (season 1)과 season 1이 같은 문서
    while queue and len(visited) <= MAX_SUBPAGES:
        t = queue.pop(0)
        if t in visited:
            continue
        visited.add(t)
        w = get(t)
        if not w or pages[t]["title"] in resolved:
            continue
        resolved.add(pages[t]["title"])
        s = short_summaries(w)
        if s:
            texts += s; used.append(pages[t]["title"])
        queue += [x for x in episode_links(w) if x not in visited and same_show(x)]  # 목록 문서 → 시즌 문서
    cache.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    return "\n\n".join(texts), used


def main():
    rows = list(csv.DictReader(open("seed.csv", encoding="utf-8-sig")))
    out = []
    with httpx.Client(headers={"User-Agent": UA}, timeout=30, follow_redirects=True) as c:
        for row in rows:
            if not row["wiki_title"]:
                out.append({**row, "status": "skipped_no_wiki_title"}); continue
            cache = RAW / f"{row['id']}.json"
            if cache.exists():
                data = json.loads(cache.read_text(encoding="utf-8"))
            else:
                try:
                    data = fetch(c, row["wiki_title"])
                except Exception as e:
                    out.append({**row, "status": f"error:{type(e).__name__}"}); continue
                data["_fetched_at"] = datetime.now(timezone.utc).isoformat()
                cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                time.sleep(1)
            pages = data.get("query", {}).get("pages", [])
            pg = pages[0] if pages else {}
            if pg.get("missing") or not pg:
                out.append({**row, "status": "page_missing"}); continue
            text = pg.get("extract", "") or ""
            sec, plot = extract_plot(text)
            words = len(plot.split())
            broad = extract_broad(text); bwords = len(broad.split())
            (RAW / f"{row['id']}.broad.txt").write_text(broad, encoding="utf-8")
            (RAW / f"{row['id']}.plot.txt").write_text(plot, encoding="utf-8")
            nwords = len(extract_narrative(text).split())
            ewords, epages = 0, []
            if row["type"] == "drama":
                ep_text, epages = collect_episodes(c, row)
                ewords = len(ep_text.split())
                (RAW / f"{row['id']}.episodes.txt").write_text(ep_text, encoding="utf-8")
            out.append({**row, "resolved_title": pg.get("title"), "qid": pg.get("pageprops", {}).get("wikibase_item", ""),
                        "plot_section": sec or "", "plot_words": words, "broad_words": bwords,
                        "status": "ok" if words >= MIN_WORDS else ("insufficient" if words else "no_plot_section"),
                        "narrative_words": nwords, "episode_words": ewords, "episode_pages": "|".join(epages)})
    fields = list(rows[0].keys()) + ["resolved_title", "qid", "plot_section", "plot_words", "broad_words", "status",
                                     "narrative_words", "episode_words", "episode_pages"]
    with open(DATA / "wiki_results.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\r\n"); w.writeheader(); w.writerows(out)
    # 요약
    for t in ("movie", "drama", "book_en"):
        g = [o for o in out if o["type"] == t]
        ok = sum(o["status"] == "ok" for o in g)
        ws = [o["plot_words"] for o in g if o.get("plot_words")]
        bk = sum(int(o.get("broad_words") or 0) >= MIN_WORDS for o in g)
        nk = sum(int(o.get("narrative_words") or 0) >= MIN_WORDS for o in g)
        ek = sum(max(int(o.get("narrative_words") or 0), int(o.get("episode_words") or 0)) >= MIN_WORDS for o in g)
        print(f"{t}: strict {ok}/{len(g)} ({ok/len(g):.0%}) | broad {bk}/{len(g)} ({bk/len(g):.0%}) | "
              f"narrative {nk}/{len(g)} ({nk/len(g):.0%}) | narrative|episode {ek}/{len(g)} ({ek/len(g):.0%}) | "
              f"strict 평균 {sum(ws)/len(ws) if ws else 0:.0f}단어")
    for o in out:
        if o["status"] not in ("ok", "skipped_no_wiki_title"):
            print(" -", o["id"], o["title"], o["status"], o.get("plot_words", ""))


if __name__ == "__main__":
    main()
