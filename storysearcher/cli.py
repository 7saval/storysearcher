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
    rule: str = typer.Option("children", help="children: 어린이 프로그램(D-030) / manual: 수동 제외 목록(D-038)"),
) -> None:
    """정책상 제외: 대상 작품을 excluded로 표시한다. 작품은 지우지 않는다. 적용 후 select를 다시 실행해 빈자리를 채운다."""
    from storysearcher.pipeline.exclude import exclude_children, exclude_manual
    from storysearcher.pipeline.jobs import track_job

    if rule not in ("children", "manual"):
        raise typer.BadParameter("rule은 children 또는 manual")
    fn = exclude_children if rule == "children" else exclude_manual
    with track_job("exclude", {"rule": "children_tv" if rule == "children" else "manual", "apply": apply}) as counts:
        r = fn(apply)
        counts.update({k: v for k, v in r.items() if k != "titles"})
    typer.echo(f"{r['checked']}편 확인, {r['excluded']}편 {'제외 적용' if apply else '제외 대상(미리보기)'}")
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


@app.command("corpus-export")
def corpus_export_cmd(
    out: str = typer.Option("data/exports/corpus.csv", help="저장 경로(저장소 루트 기준). data/는 git 제외"),
) -> None:
    """최종 코퍼스 2,000편을 엑셀용 CSV로 내보낸다(유형별 선정 점수 순). 읽기 전용."""
    from pathlib import Path

    from storysearcher.config import ROOT
    from storysearcher.pipeline.export import export_corpus

    path = Path(out) if Path(out).is_absolute() else ROOT / out
    n = export_corpus(path)
    typer.echo(f"{n}편 → {path}")


@app.command("embed-plan")
def embed_plan_cmd(
    model: str = typer.Option("text-embedding-3-small", help="토큰 계산 기준 모델"),
    price_per_m: float = typer.Option(0.02, help="100만 토큰당 가격(USD). 기본값은 D-012의 2026-11-27 확인 단가"),
) -> None:
    """Phase 2 준비: 임베딩 입력 텍스트를 고르고(D-036) 토큰 수·잘림·예상 비용을 계산한다. API 요청 없음."""
    from collections import Counter

    from storysearcher.db import Content, session_scope
    from storysearcher.embedding.inputs import MAX_INPUT_TOKENS, load_inputs, openai_tokenizer

    tok = openai_tokenizer(model)
    with session_scope() as s:
        items = load_inputs(s, tok)
        types = dict(s.query(Content.id, Content.type).filter(Content.in_corpus).all())
    by = Counter((types[i.content_id], i.kind) for i in items)
    cut = Counter(types[i.content_id] for i in items if i.truncated)
    tokens = Counter()
    for i in items:
        tokens[types[i.content_id]] += i.tokens
    total = sum(tokens.values())
    typer.echo(f"입력 {len(items)}편 | 모델 {model} | 한도 {MAX_INPUT_TOKENS}토큰")
    for t in ("movie", "series", "book"):
        typer.echo(f"  {t:7} 줄거리 {by[(t, 'plot')]:>5} | 회차 요약 {by[(t, 'episodes')]:>4} | "
                   f"잘림 {cut[t]:>4} | 토큰 {tokens[t]:>10,}")
    typer.echo(f"  합계 토큰 {total:,} → 예상 비용 ${total / 1e6 * price_per_m:.4f} (단가 ${price_per_m}/1M, 1회 실행)")


@app.command("embed")
def embed_cmd(
    model: str = typer.Option("text-embedding-3-small", help="임베딩 모델 (D-035)"),
    limit: int = typer.Option(0, help="이번에 처리할 최대 편수(0=전부). 처음엔 10으로 시험"),
    batch_size: int = typer.Option(64, help="API 요청 1번에 넣을 글 수"),
    price_per_m: float = typer.Option(0.02, help="100만 토큰당 가격(USD, D-012 확인 단가)"),
    yes: bool = typer.Option(False, "--yes", help="실제로 API를 호출한다. 생략하면 계획만 보여 준다"),
) -> None:
    """Phase 2: 코퍼스 입력 텍스트를 임베딩해 저장한다. 같은 입력이 이미 저장된 작품은 건너뛴다(이어서 하기)."""
    import json

    from storysearcher.embedding.api import DIMENSIONS, embed_texts
    from storysearcher.embedding.inputs import openai_tokenizer
    from storysearcher.pipeline import embed as emb
    from storysearcher.pipeline.jobs import track_job

    if model not in DIMENSIONS:
        raise typer.BadParameter(f"차원을 모르는 모델: {model} (embedding/api.py의 DIMENSIONS)")
    p = emb.plan(model, openai_tokenizer(model), limit=limit or None)
    typer.echo(f"코퍼스 입력 {len(p.inputs)}편 | 이번 처리 {len(p.todo)}편 | 토큰 {p.tokens:,} | "
               f"예상 비용 ${p.tokens / 1e6 * price_per_m:.4f} | 모델 {model}")
    if not p.todo:
        typer.echo("할 일 없음 (모두 같은 입력으로 저장돼 있다)")
        return
    if not yes:
        typer.echo("계획만 출력했다. 실제로 API를 호출하려면 --yes를 붙인다.")
        return
    params = {"model": model, "limit": limit, "batch_size": batch_size}
    try:
        with track_job("embed", params) as counts:
            counts.update(emb.run(lambda texts: embed_texts(texts, model), model, DIMENSIONS[model], p.todo,
                                  batch_size=batch_size, price_per_m=price_per_m, log=typer.echo))
    except NotImplementedError:
        typer.echo("embed_texts가 아직 구현되지 않았다 (storysearcher/embedding/api.py, 사용자 직접 작성)")
        raise typer.Exit(1)
    typer.echo(json.dumps(counts, ensure_ascii=False, indent=2))


@app.command("search")
def search_cmd(
    query: str = typer.Argument("", help="자연어 질의(시나리오 A, API 1회). --work와 함께 쓰지 않는다"),
    work: str = typer.Option("", help="작품 기반 검색(시나리오 B): 코퍼스의 영문 제목 또는 id"),
    model: str = typer.Option("text-embedding-3-small", help="임베딩 모델"),
    k: int = typer.Option(10, help="결과 수"),
    type_: list[str] = typer.Option([], "--type", help="결과 유형 제한: movie / series / book (여러 번 가능)"),
    check: bool = typer.Option(False, "--check", help="직접 구현한 cosine_similarity와 pgvector 결과를 비교"),
) -> None:
    """Phase 2 Baseline 벡터 검색. 코사인 거리(pgvector <=>)가 가까운 작품 k개를 보여 준다."""
    from sqlalchemy import select

    from storysearcher.db import Content, session_scope
    from storysearcher.embedding.api import DIMENSIONS
    from storysearcher.search import vector as vs

    if bool(query) == bool(work):
        raise typer.BadParameter("질의 문장 또는 --work 중 하나만 준다")
    dim = DIMENSIONS[model]
    with session_scope() as s:
        if work:
            q = select(Content.id, Content.title).where(Content.in_corpus)
            q = q.where(Content.id == int(work)) if work.isdigit() else q.where(Content.title == work)
            found = s.execute(q).all()
            if len(found) != 1:
                raise typer.BadParameter(f"코퍼스에서 '{work}' 작품을 1편으로 특정하지 못했다: {found[:5]}")
            cid, title = found[0]
            typer.echo(f"작품 기반: {title} (id {cid})")
            qvec = vs.stored_vector(s, cid, model)
            if qvec is None:
                typer.echo(f"이 작품의 {model} 임베딩이 없다. 먼저 embed를 실행한다.")
                raise typer.Exit(1)
            hits = vs.search_by_work(s, cid, model, dim, k, type_ or None)
        else:
            from storysearcher.embedding.api import embed_texts

            try:
                [qvec] = embed_texts([query], model)
            except NotImplementedError:
                typer.echo("embed_texts가 아직 구현되지 않았다 (storysearcher/embedding/api.py, 사용자 직접 작성)")
                raise typer.Exit(1)
            hits = vs.search_by_vector(s, qvec, model, dim, k, type_ or None)
        if not hits:
            typer.echo(f"결과 없음: {model} 임베딩이 저장돼 있지 않다. 먼저 embed를 실행한다.")
            raise typer.Exit(1)
        for h in hits:
            typer.echo(f"{h.rank:>3}. {h.similarity:.4f}  {h.type:6} {h.title}" + (f" / {h.title_ko}" if h.title_ko else ""))
        if check:
            from storysearcher.embedding.similarity import cosine_similarity

            try:
                diff = vs.check_against_pgvector(s, qvec, hits, model, cosine_similarity)
            except NotImplementedError:
                typer.echo("--check: cosine_similarity가 아직 구현되지 않았다 (embedding/similarity.py)")
                return
            typer.echo(f"--check: 직접 구현 코사인 vs pgvector 최대 차이 {diff:.2e} "
                       f"({'일치' if diff < 1e-6 else '불일치 — 구현 확인 필요'})")


@app.callback()
def main() -> None:
    """Typer가 단일 명령도 하위 명령으로 다루도록 하는 콜백."""


if __name__ == "__main__":
    app()
