"""영문 Wikipedia Action API 클라이언트.

Wikimedia API 정책에 따라 요청은 병렬로 보내지 않고 순서대로(1초 간격) 보낸다.
대신 wikitext는 한 요청에 최대 50개 문서를 묶어 요청 수를 줄인다.
"""
import time

import httpx

from storysearcher.config import get_settings

API = "https://en.wikipedia.org/w/api.php"
PAUSE_SEC = 1.0
BATCH = 50  # titles= 에 한 번에 넣을 수 있는 문서 수 (일반 사용자 한도)


class WikipediaClient:
    def __init__(self) -> None:
        self.http = httpx.Client(headers={"User-Agent": get_settings().user_agent}, timeout=60)
        self.requests_sent = 0
        self._last = 0.0

    def _get(self, params: dict) -> dict:
        params = {"action": "query", "format": "json", "formatversion": 2, **params}
        for attempt in range(5):
            wait = PAUSE_SEC - (time.monotonic() - self._last)  # 직전 요청과 1초 간격 유지
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                r = self.http.get(API, params=params)
            except httpx.TransportError:  # 네트워크 일시 오류
                time.sleep(2 ** (attempt + 1))
                continue
            finally:
                self.requests_sent += 1
            if r.status_code == 200:
                return r.json()
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(float(r.headers.get("Retry-After") or 0) or 2 ** (attempt + 2))
                continue
            r.raise_for_status()
        raise RuntimeError("Wikipedia 요청 재시도 초과")

    def extract(self, title: str) -> dict:
        """문서 평문(TextExtracts) + 최신 판 ID. Phase 0과 같은 파라미터."""
        return self._get({"titles": title, "redirects": 1, "prop": "extracts|info|pageprops",
                          "explaintext": 1, "exsectionformat": "wiki", "ppprop": "wikibase_item"})

    def wikitexts(self, titles: list[str]) -> dict[str, dict]:
        """여러 문서의 wikitext를 50개씩 묶어 받는다.

        반환: {요청한 제목: {"title": 실제 문서 제목, "revid": 판 ID, "wikitext": 본문 또는 None}}
        """
        out: dict[str, dict] = {}
        for i in range(0, len(titles), BATCH):
            chunk = titles[i:i + BATCH]
            j = self._get({"titles": "|".join(chunk), "redirects": 1, "prop": "revisions",
                           "rvprop": "ids|content", "rvslots": "main"})
            q = j.get("query", {})
            # 요청 제목 → 정규화 제목 → 리다이렉트 대상 제목 순으로 이어 준다
            norm = {n["from"]: n["to"] for n in q.get("normalized", [])}
            redir = {r["from"]: r["to"] for r in q.get("redirects", [])}
            pages = {p.get("title"): p for p in q.get("pages", [])}
            for t in chunk:
                final = redir.get(norm.get(t, t), norm.get(t, t))
                p = pages.get(final, {})
                rev = (p.get("revisions") or [{}])[0]
                out[t] = {"title": p.get("title", final), "revid": rev.get("revid"),
                          "wikitext": rev.get("slots", {}).get("main", {}).get("content")}
        return out

    def close(self) -> None:
        self.http.close()
