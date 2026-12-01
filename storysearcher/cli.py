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


@app.command("collect")
def collect_cmd(
    types: list[str] = typer.Option(None, "--type", help="movie/series/book (여러 번 지정 가능). 생략하면 전부"),
    limit: int = typer.Option(None, help="이번 실행에서 처리할 최대 작품 수(시험용)"),
    episodes: bool = typer.Option(True, help="드라마 회차 요약(wikitext)도 수집"),
) -> None:
    """4단계: 영문 Wikipedia 원본 수집. 중간에 멈춰도 다시 실행하면 이어서 한다."""
    import json

    from storysearcher.pipeline.collect import collect_episodes, collect_extracts
    from storysearcher.pipeline.jobs import track_job
    from storysearcher.sources.wikipedia import WikipediaClient

    client = WikipediaClient()
    try:
        with track_job("collect", {"types": types, "limit": limit, "episodes": episodes}) as counts:
            counts["extracts"] = collect_extracts(client, types, limit, typer.echo)
            if episodes and (not types or "series" in types):
                counts["episodes"] = collect_episodes(client, limit, typer.echo)
            counts["requests"] = client.requests_sent
    finally:
        client.close()
    typer.echo(json.dumps(counts, ensure_ascii=False, indent=2))


@app.command("normalize")
def normalize_cmd(
    recompute: bool = typer.Option(False, "--recompute", help="이미 판정한 작품(eligible/insufficient)도 다시 계산"),
) -> None:
    """5단계: 줄거리 추출·정제·150단어 판정 (fetched → eligible/insufficient). 네트워크 요청 없음."""
    import json

    from storysearcher.pipeline.jobs import track_job
    from storysearcher.pipeline.normalize import normalize

    with track_job("normalize", {"recompute": recompute}) as counts:
        counts.update(normalize(recompute, typer.echo))
    typer.echo(json.dumps(counts, ensure_ascii=False, indent=2))


@app.command("enrich")
def enrich_cmd(
    refresh_imdb: bool = typer.Option(False, "--refresh-imdb", help="IMDb 평점 파일을 다시 받음"),
) -> None:
    """선정 신호 수집(D-032): IMDb 평점·평가 수, 로튼토마토(Wikidata), Wikipedia 조회수(영문·한국어 12개월)."""
    import json

    from storysearcher.pipeline.enrich import enrich
    from storysearcher.pipeline.jobs import track_job

    with track_job("enrich", {"refresh_imdb": refresh_imdb}) as counts:
        counts.update(enrich(typer.echo, refresh_imdb))
    typer.echo(json.dumps(counts, ensure_ascii=False, indent=2))


@app.command("select")
def select_cmd(
    dry_run: bool = typer.Option(False, "--dry-run", help="DB를 바꾸지 않고 결과만 출력"),
) -> None:
    """6단계: eligible 중 최종 코퍼스(영화 1,000 / 드라마 500 / 소설 500)를 골라 in_corpus로 표시한다."""
    import json

    from storysearcher.pipeline.jobs import track_job
    from storysearcher.pipeline.select import DEFAULT_TARGETS, select_corpus

    with track_job("select", {"targets": [t.__dict__ for t in DEFAULT_TARGETS], "dry_run": dry_run}) as counts:
        counts.update(select_corpus(apply=not dry_run))
    typer.echo(json.dumps(counts, ensure_ascii=False, indent=2))


@app.command("exclude")
def exclude_cmd(
    apply: bool = typer.Option(False, "--apply", help="실제로 status=excluded로 표시. 생략하면 미리보기만"),
) -> None:
    """정책상 제외(D-030): 어린이 프로그램(Wikidata 장르 기준)을 excluded로 표시한다. 작품은 지우지 않는다."""
    from storysearcher.pipeline.exclude import exclude_children
    from storysearcher.pipeline.jobs import track_job

    with track_job("exclude", {"rule": "children_tv", "apply": apply}) as counts:
        r = exclude_children(apply)
        counts.update({k: v for k, v in r.items() if k != "titles"})
    typer.echo(f"드라마 {r['checked']}편 중 {r['excluded']}편 {'제외 적용' if apply else '제외 대상(미리보기)'}")
    typer.echo(", ".join(r["titles"]))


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
