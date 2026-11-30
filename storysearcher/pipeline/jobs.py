"""배치 작업 기록(ingestion_jobs). with track_job(...) as job: 형태로 감싸면 성공·실패와 건수가 남는다."""
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from storysearcher.db import IngestionJob, session_scope


@contextmanager
def track_job(job_type: str, params: dict) -> Iterator[dict]:
    with session_scope() as s:
        job = IngestionJob(job_type=job_type, params=params)
        s.add(job)
        s.flush()
        job_id = job.id
    counts: dict = {}
    try:
        yield counts  # 호출한 쪽이 counts에 건수를 채운다
    except BaseException as e:
        _finish(job_id, "failed", counts, f"{type(e).__name__}: {e}"[:2000])
        raise
    _finish(job_id, "succeeded", counts, None)


def _finish(job_id: int, status: str, counts: dict, error: str | None) -> None:
    with session_scope() as s:
        job = s.get(IngestionJob, job_id)
        job.status, job.counts, job.error = status, counts, error
        job.finished_at = datetime.now(timezone.utc)
