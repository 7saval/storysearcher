"""Wikimedia Pageviews REST API — 문서별 월간 조회수 (사람 조회만, agent=user).

공개 데이터. 연락처 User-Agent를 넣고 순차로 초당 약 5건만 요청한다.
"""
import time
from urllib.parse import quote

import httpx

from storysearcher.config import get_settings

BASE = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article"
PAUSE_SEC = 0.2


class PageviewsClient:
    def __init__(self) -> None:
        self.http = httpx.Client(headers={"User-Agent": get_settings().user_agent}, timeout=30)
        self.requests_sent = 0

    def monthly_total(self, project: str, title: str, start: str, end: str) -> int:
        """project 예: en.wikipedia / ko.wikipedia. start·end는 YYYYMMDD. 데이터가 없으면 0."""
        article = quote(title.replace(" ", "_"), safe="")
        url = f"{BASE}/{project}/all-access/user/{article}/monthly/{start}/{end}"
        for attempt in range(4):
            try:
                r = self.http.get(url)
            except httpx.TransportError:  # 연결 끊김 등 일시 오류 (2026-11-30 830편째에서 발생)
                self.requests_sent += 1
                time.sleep(2 ** (attempt + 1))
                continue
            self.requests_sent += 1
            time.sleep(PAUSE_SEC)
            if r.status_code == 200:
                return sum(i["views"] for i in r.json().get("items", []))
            if r.status_code == 404:  # 해당 기간 조회 기록 없음
                return 0
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(float(r.headers.get("Retry-After") or 0) or 2 ** (attempt + 1))
                continue
            r.raise_for_status()
        raise RuntimeError(f"pageviews 재시도 초과: {project} {title}")

    def close(self) -> None:
        self.http.close()
