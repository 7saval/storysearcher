"""5단계: 원본(raw_payload)에서 줄거리를 추출·정제하고 150단어 기준으로 판정한다 (D-011, D-026).

- plot 소스: TextExtracts 본문에서 도입부를 빼고 줄거리 성격 섹션만(narrative). Phase 0과 같은 섹션 규칙.
- episodes 소스(드라마): 회차 문서들의 ShortSummary를 문서 순서대로 이어 붙인다.
- 판정: 두 소스 중 하나라도 150단어 이상이면 eligible, 아니면 insufficient.
네트워크 요청 없이 DB 안에서만 처리한다. 원본은 그대로 두므로 규칙을 바꾸면 다시 실행하면 된다.
"""
import hashlib
import re
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from storysearcher.db import Content, session_scope
from storysearcher.sources.wikitext import narrative, short_summaries

MIN_WORDS = 150
BATCH = 200


def _clean_plot(body: str) -> str:
    """'=== 소제목 ===' 줄을 소제목 글자만 남기고, 빈 줄을 정리한다."""
    body = re.sub(r"^=+\s*(.*?)\s*=+\s*$", r"\1", body, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", body).strip()


def _finish(src, text: str, sections: list[str] | None = None) -> int:
    src.text = text
    src.text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None
    src.word_count = len(text.split())
    if sections is not None:
        src.section_names = sections
    return src.word_count


def normalize(recompute: bool, log: Callable[[str], None]) -> dict:
    statuses = ["fetched", "eligible", "insufficient"] if recompute else ["fetched"]
    with session_scope() as s:
        ids = s.scalars(select(Content.id).where(Content.status.in_(statuses)).order_by(Content.id)).all()
    counts = {"todo": len(ids), "eligible": 0, "insufficient": 0, "by_plot": 0, "by_episodes_only": 0}
    for i in range(0, len(ids), BATCH):
        with session_scope() as s:
            rows = s.scalars(select(Content).where(Content.id.in_(ids[i:i + BATCH]))
                             .options(selectinload(Content.sources))).all()
            for c in rows:
                plot_wc = ep_wc = 0
                for src in c.sources:
                    if src.kind == "plot":
                        page = ((src.raw_payload or {}).get("query", {}).get("pages") or [{}])[0]
                        body, secs = narrative(page.get("extract") or "")
                        plot_wc = _finish(src, _clean_plot(body), secs)
                    elif src.kind == "episodes":
                        pages = (src.raw_payload or {}).get("pages", [])
                        ep_wc = _finish(src, "\n\n".join(t for p in pages for t in short_summaries(p["wikitext"])))
                ok = max(plot_wc, ep_wc) >= MIN_WORDS
                c.status = "eligible" if ok else "insufficient"
                counts["eligible" if ok else "insufficient"] += 1
                if plot_wc >= MIN_WORDS:
                    counts["by_plot"] += 1
                elif ok:
                    counts["by_episodes_only"] += 1
        log(f"  정규화 {min(i + BATCH, len(ids))}/{len(ids)}")
    return counts
