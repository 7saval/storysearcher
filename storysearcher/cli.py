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


@app.callback()
def main() -> None:
    """Typer가 단일 명령도 하위 명령으로 다루도록 하는 콜백."""


if __name__ == "__main__":
    app()
