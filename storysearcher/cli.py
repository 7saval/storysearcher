"""배치 CLI (Typer). 실행: uv run storysearcher --help

Phase 1 명령은 단계별로 추가한다: db-check(이번) → discover → collect → normalize → stats.
"""
import typer
from sqlalchemy import inspect, text

from storysearcher.db import get_engine

app = typer.Typer(help="StorySearcher 배치 명령", no_args_is_help=True)


@app.command("db-check")
def db_check() -> None:
    """DB 접속, pgvector 확장, 테이블 생성 여부를 확인한다."""
    engine = get_engine()
    with engine.connect() as conn:
        pg = conn.execute(text("SHOW server_version")).scalar()
        vec = conn.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")).scalar()
        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar() if inspect(conn).has_table("alembic_version") else None
    tables = sorted(inspect(engine).get_table_names())
    typer.echo(f"PostgreSQL {pg} | pgvector {vec or '미설치'} | alembic {rev or '미적용'}")
    typer.echo(f"테이블: {', '.join(tables) or '(없음)'}")


@app.command("discover")
def discover_cmd() -> None:
    """3단계: Wikidata에서 후보 작품을 찾아 DB에 넣는다(status=discovered). 응답은 data/wikidata/에 캐시."""
    import json

    from storysearcher.pipeline.discover import DEFAULT_QUOTAS, discover
    from storysearcher.pipeline.jobs import track_job

    params = {"quotas": [q.__dict__ for q in DEFAULT_QUOTAS]}
    with track_job("discover", params) as counts:
        counts.update(discover())
    typer.echo(json.dumps(counts, ensure_ascii=False, indent=2))


@app.command("stats")
def stats_cmd() -> None:
    """유형·상태별 작품 수와 한국 작품 수를 출력한다."""
    with get_engine().connect() as conn:
        rows = conn.execute(text("""
            SELECT type, status, count(*) AS n, count(*) FILTER (WHERE 'KR' = ANY(countries)) AS kr,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY sitelinks) AS med_sl
            FROM contents GROUP BY type, status ORDER BY type, status""")).all()
    typer.echo(f"{'type':8}{'status':14}{'편수':>6}{'한국':>6}{'sitelinks 중앙값':>18}")
    for r in rows:
        typer.echo(f"{r.type:8}{r.status:14}{r.n:>6}{r.kr:>6}{(r.med_sl or 0):>18.0f}")


@app.callback()
def main() -> None:
    """Typer가 단일 명령도 하위 명령으로 다루도록 하는 콜백."""


if __name__ == "__main__":
    app()
