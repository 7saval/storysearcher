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
            out.append({**row, "resolved_title": pg.get("title"), "qid": pg.get("pageprops", {}).get("wikibase_item", ""),
                        "plot_section": sec or "", "plot_words": words, "broad_words": bwords,
                        "status": "ok" if words >= MIN_WORDS else ("insufficient" if words else "no_plot_section")})
    fields = list(rows[0].keys()) + ["resolved_title", "qid", "plot_section", "plot_words", "broad_words", "status"]
    with open(DATA / "wiki_results.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\r\n"); w.writeheader(); w.writerows(out)
    # 요약
    for t in ("movie", "drama", "book_en"):
        g = [o for o in out if o["type"] == t]
        ok = sum(o["status"] == "ok" for o in g)
        ws = [o["plot_words"] for o in g if o.get("plot_words")]
        bk = sum(int(o.get("broad_words") or 0) >= MIN_WORDS for o in g)
        print(f"{t}: strict {ok}/{len(g)} ({ok/len(g):.0%}) | broad {bk}/{len(g)} ({bk/len(g):.0%}) | strict 평균 {sum(ws)/len(ws) if ws else 0:.0f}단어")
    for o in out:
        if o["status"] not in ("ok", "skipped_no_wiki_title"):
            print(" -", o["id"], o["title"], o["status"], o.get("plot_words", ""))


if __name__ == "__main__":
    main()
