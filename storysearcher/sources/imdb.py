"""IMDb 비상업 데이터셋(title.ratings) — 개인·비상업 용도, 로컬 사본 보관 허용 (data.imdb.com/non-commercial-datasets).

선정 신호로만 쓰고 화면에 노출하지 않는다 (D-032). 파일은 data/imdb/에 보관(git 제외).
"""
import csv
import gzip
from datetime import datetime, timezone

import httpx

from storysearcher.config import get_settings

URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"


def load_ratings(refresh: bool = False) -> tuple[dict[str, tuple[float, int]], str]:
    """반환: ({tconst: (평균 평점, 평가 수)}, 파일 받은 시각 ISO)."""
    d = get_settings().data_dir / "imdb"
    d.mkdir(exist_ok=True)
    f = d / "title.ratings.tsv.gz"
    if refresh or not f.exists():
        with httpx.stream("GET", URL, headers={"User-Agent": get_settings().user_agent}, timeout=120) as r:
            r.raise_for_status()
            with open(f, "wb") as out:
                for chunk in r.iter_bytes():
                    out.write(chunk)
    fetched = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).isoformat()
    ratings = {}
    with gzip.open(f, "rt", encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            ratings[row["tconst"]] = (float(row["averageRating"]), int(row["numVotes"]))
    return ratings, fetched
