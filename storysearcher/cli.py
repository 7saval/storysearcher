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
    chunks: bool = typer.Option(False, "--chunks", help="D-049: 작품 대신 조각(chunk)을 임베딩한다. --limit은 작품 수"),
    chunk_size: int = typer.Option(500, help="--chunks 조각 크기(토큰, D-049)"),
    chunk_overlap: int = typer.Option(50, help="--chunks 이웃 조각 겹침(토큰, D-049)"),
) -> None:
    """Phase 2: 코퍼스 입력 텍스트를 임베딩해 저장한다. 같은 입력이 이미 저장된 작품은 건너뛴다(이어서 하기)."""
    import json

    from storysearcher.embedding import registry
    from storysearcher.embedding.inputs import openai_tokenizer
    from storysearcher.pipeline import embed as emb
    from storysearcher.pipeline.jobs import track_job

    try:
        dim = registry.dimension(model)
    except KeyError as e:
        raise typer.BadParameter(str(e))
    local = registry.is_local(model)
    if local:
        price_per_m = 0.0  # 로컬 GPU, 외부 비용 없음
    # 입력 텍스트는 모델과 상관없이 OpenAI 토크나이저 기준으로 고른다(D-036, 모델 비교 통제)
    if chunks:
        try:
            p = emb.chunk_plan(model, openai_tokenizer(), chunk_size, chunk_overlap, limit_works=limit or None)
        except NotImplementedError:
            typer.echo("split_into_chunks가 아직 구현되지 않았다 (storysearcher/embedding/chunking.py, 사용자 직접 작성)")
            raise typer.Exit(1)
        n_todo_works = len({i.content_id for i in p.todo})
        typer.echo(f"조각 규칙: 크기 {chunk_size}, 겹침 {chunk_overlap} (D-049) | 코퍼스 {p.works}편 → 조각 {len(p.inputs):,}개 "
                   f"(작품당 평균 {len(p.inputs) / max(p.works, 1):.1f}) | 전체 토큰 {sum(i.tokens for i in p.inputs):,}")
        typer.echo(f"이번 처리 {n_todo_works}편 조각 {len(p.todo):,}개 | 토큰 {p.tokens:,} | "
                   f"예상 비용 ${p.tokens / 1e6 * price_per_m:.4f} | 지울 옛 조각 {len(p.stale)}개 | 모델 {model}")
    else:
        p = emb.plan(model, openai_tokenizer(), limit=limit or None)
        typer.echo(f"코퍼스 입력 {len(p.inputs)}편 | 이번 처리 {len(p.todo)}편 | 토큰 {p.tokens:,} | "
                   f"예상 비용 ${p.tokens / 1e6 * price_per_m:.4f} | 모델 {model}")
    if not p.todo and not getattr(p, "stale", None):
        typer.echo("할 일 없음 (모두 같은 입력으로 저장돼 있다)")
        return
    if not yes:
        typer.echo("계획만 출력했다. 실제로 API를 호출하려면 --yes를 붙인다.")
        return
    params = {"model": model, "limit": limit, "batch_size": batch_size, "local": local}
    if chunks:
        params |= {"target_kind": "chunk", "chunk_size": chunk_size, "chunk_overlap": chunk_overlap}
        if p.stale:
            typer.echo(f"옛 조각 {emb.delete_stale_chunks(model, p.stale)}개를 지웠다")
    if local:
        from storysearcher.embedding.local import over_limit

        n_over = over_limit([i.text for i in p.todo], model)
        params["over_model_limit"] = n_over
        typer.echo(f"로컬 모델 자기 토크나이저 기준 입력 한도 초과(뒤가 잘림): {n_over}편")
    try:
        with track_job("embed", params) as counts:
            counts.update(emb.run(registry.embed_fn(model), model, dim, p.todo, batch_size=batch_size,
                                  min_interval=0.0 if local else 0.5, price_per_m=price_per_m, log=typer.echo))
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
    index: str = typer.Option("exact", "--index", help="D-051: exact(정확 검색, 기본) / hnsw(근사 검색, 측정용)"),
    ef_search: int = typer.Option(40, "--ef-search", help="--index hnsw 탐색 폭 (pgvector 기본 40)"),
    iterative_scan: str = typer.Option("off", "--iterative-scan", help="--index hnsw: off / relaxed_order / strict_order"),
) -> None:
    """Phase 2 Baseline 벡터 검색. 코사인 거리(pgvector <=>)가 가까운 작품 k개를 보여 준다."""
    import time

    from sqlalchemy import select

    from storysearcher.db import Content, session_scope
    from storysearcher.embedding import registry
    from storysearcher.search import vector as vs

    if bool(query) == bool(work):
        raise typer.BadParameter("질의 문장 또는 --work 중 하나만 준다")
    try:
        dim = registry.dimension(model)
        mode = vs.IndexMode(index, ef_search, iterative_scan)
    except (KeyError, ValueError) as e:
        raise typer.BadParameter(str(e))
    embed_ms = 0.0
    with session_scope() as s:
        if mode.kind == "hnsw" and not vs.hnsw_index_exists(s):
            typer.echo(f"HNSW 인덱스 {vs.HNSW_INDEX}가 없다. 먼저 uv run alembic upgrade head")
            raise typer.Exit(1)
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
            t0 = time.perf_counter()
            hits = vs.search_by_vector(s, qvec, model, dim, k, type_ or None, exclude_ids=[cid], mode=mode)
        else:
            try:
                t0 = time.perf_counter()
                [qvec] = registry.embed_fn(model)([query])
                embed_ms = (time.perf_counter() - t0) * 1000
            except NotImplementedError:
                typer.echo("embed_texts가 아직 구현되지 않았다 (storysearcher/embedding/api.py, 사용자 직접 작성)")
                raise typer.Exit(1)
            t0 = time.perf_counter()
            hits = vs.search_by_vector(s, qvec, model, dim, k, type_ or None, mode=mode)
        search_ms = (time.perf_counter() - t0) * 1000
        if not hits:
            typer.echo(f"결과 없음: {model} 임베딩이 저장돼 있지 않다. 먼저 embed를 실행한다.")
            raise typer.Exit(1)
        for h in hits:
            typer.echo(f"{h.rank:>3}. {h.similarity:.4f}  {h.type:6} {h.title}" + (f" / {h.title_ko}" if h.title_ko else ""))
        typer.echo(f"시간: 질의 임베딩 {embed_ms:.0f} ms, DB 검색 {search_ms:.1f} ms ({mode.label()})")
        if check:
            from storysearcher.embedding.similarity import cosine_similarity

            try:
                diff = vs.check_against_pgvector(s, qvec, hits, model, cosine_similarity)
            except NotImplementedError:
                typer.echo("--check: cosine_similarity가 아직 구현되지 않았다 (embedding/similarity.py)")
                return
            typer.echo(f"--check: 직접 구현 코사인 vs pgvector 최대 차이 {diff:.2e} "
                       f"({'일치' if diff < 1e-6 else '불일치 — 구현 확인 필요'})")


@app.command("eval-run")
def eval_run_cmd(
    model: str = typer.Option("text-embedding-3-small", help="임베딩 모델"),
    k: int = typer.Option(10, help="질의당 결과 수 (D-037: 10)"),
    price_per_m: float = typer.Option(0.02, help="100만 토큰당 가격(USD, D-012 확인 단가)"),
    notes: str = typer.Option("", help="실행 메모(예: Baseline 1차)"),
    translations: str = typer.Option("", "--translations",
                                     help="Q-207 실험 A: 한국어 질의를 이 번역 파일(eval-translate)의 영어 문장으로 바꿔 실행"),
    yes: bool = typer.Option(False, "--yes", help="실제로 실행한다(자연어 질의 임베딩 API 1회). 생략하면 계획만"),
    chunks: bool = typer.Option(False, "--chunks", help="D-049: 조각 검색(작품 점수 = 가장 가까운 조각)"),
    chunk_size: int = typer.Option(500, help="--chunks 조각 크기(토큰). DB의 조각이 이 규칙과 같아야 실행한다"),
    chunk_overlap: int = typer.Option(50, help="--chunks 겹침(토큰)"),
    index: str = typer.Option("exact", "--index", help="D-051: exact(정확 검색, 기본) / hnsw(근사 검색, 측정용)"),
    ef_search: int = typer.Option(40, "--ef-search", help="--index hnsw 탐색 폭 (pgvector 기본 40)"),
    iterative_scan: str = typer.Option("off", "--iterative-scan", help="--index hnsw: off / relaxed_order / strict_order"),
) -> None:
    """⑧ Baseline 평가 실행: 질의셋 50개를 검색해 evaluation_runs/results에 저장한다 (D-023, D-040)."""
    from pathlib import Path

    from storysearcher.db import session_scope
    from storysearcher.embedding import registry
    from storysearcher.embedding.inputs import openai_tokenizer
    from storysearcher.evaluation import queries as Q
    from storysearcher.evaluation import runner
    from storysearcher.evaluation import translate as TR
    from storysearcher.pipeline import embed as emb
    from storysearcher.search import vector as vs

    try:
        dim = registry.dimension(model)
        mode = vs.IndexMode(index, ef_search, iterative_scan)
    except (KeyError, ValueError) as e:
        raise typer.BadParameter(str(e))
    if mode.kind == "hnsw":
        if chunks:
            raise typer.BadParameter("조각 검색에는 인덱스가 없다 (D-051)")
        if model != vs.HNSW_MODEL:
            raise typer.BadParameter(f"HNSW 인덱스는 {vs.HNSW_MODEL} 작품 벡터에만 있다")
        with session_scope() as s:
            if not vs.hnsw_index_exists(s):
                typer.echo(f"HNSW 인덱스 {vs.HNSW_INDEX}가 없다. 먼저 uv run alembic upgrade head")
                raise typer.Exit(1)
    local = registry.is_local(model)
    if local:
        price_per_m = 0.0  # 로컬 GPU, 외부 비용 없음
    qs = Q.load()
    sha = Q.file_sha256()
    with session_scope() as s:
        qs = Q.resolve(s, qs)
    strategy, params = runner.STRATEGY_BASELINE, {"k": k, "dim": dim, "local": local}
    if translations:
        record = TR.load(Path(translations))
        if record.get("query_set_sha256") != sha:
            typer.echo("주의: 번역 파일을 만든 뒤 질의셋 파일이 바뀌었다(sha256 불일치). 원문 대조로 다시 확인한다")
        qs = TR.apply(qs, record)  # 원문이 다르거나 빠진 질의가 있으면 여기서 멈춘다
        strategy = runner.STRATEGY_TRANSLATED
        if chunks:
            strategy = runner.STRATEGY_CHUNK + runner.TRANSLATE_SUFFIX
        params["translation"] = {"file": translations, **{key: record[key] for key in
                                 ("model", "prompt_version", "prompt_sha256", "created_at", "items")}}
        typer.echo(f"번역 적용: 한국어 질의 {len(record['items'])}개 → 영어 ({record['model']}, {record['prompt_version']})")
        for qid, it in record["items"].items():
            typer.echo(f"  {qid}: {it['source']}  →  {it['en']}")
    tok = openai_tokenizer()
    if chunks:
        if not translations:
            strategy = runner.STRATEGY_CHUNK
        # 조각이 이 규칙대로 모두 저장돼 있어야 한다. 일부만 있으면 그 작품들만 유리해지므로 실행하지 않는다
        try:
            cp = emb.chunk_plan(model, tok, chunk_size, chunk_overlap)
        except NotImplementedError:
            typer.echo("split_into_chunks가 아직 구현되지 않았다 (storysearcher/embedding/chunking.py, 사용자 직접 작성)")
            raise typer.Exit(1)
        typer.echo(f"조각 검색(D-049): 크기 {chunk_size}, 겹침 {chunk_overlap} | 조각 {len(cp.inputs):,}개 / {cp.works}편 | "
                   f"미저장 {len(cp.todo)}개, 옛 조각 {len(cp.stale)}개")
        if not cp.consistent:
            typer.echo("DB의 조각이 이 규칙과 다르다. 먼저 embed --chunks (같은 크기·겹침)로 맞춘다.")
            raise typer.Exit(1)
        params |= {"target_kind": "chunk", "chunk_size": chunk_size, "chunk_overlap": chunk_overlap,
                   "n_chunks": len(cp.inputs)}
    if mode.kind == "hnsw":
        strategy += runner.HNSW_SUFFIX
        params["index"] = {"kind": "hnsw", "name": vs.HNSW_INDEX, "ef_search": mode.ef_search,
                           "iterative_scan": mode.iterative_scan, "m": 16, "ef_construction": 64}
        typer.echo(f"인덱스(D-051): {mode.label()} | 같은 질의 벡터로 정확 검색도 함께 돌려 params.exact_shadow에 남긴다")
    else:
        params["index"] = {"kind": "exact"}
    texts = [q for q in qs if q.kind == "text"]
    tokens = sum(len(tok.encode(q.text)) for q in texts)
    where = "로컬 GPU(외부 요청 없음)" if local else "API 요청 1번"
    typer.echo(f"질의셋 {Q.DEFAULT_PATH} (sha256 {sha[:12]}…) | 작품 질의 {len(qs) - len(texts)}개(API 없음) | "
               f"자연어 질의 {len(texts)}개 → {where}, 토큰 {tokens:,}, 예상 비용 ${tokens / 1e6 * price_per_m:.6f} | "
               f"모델 {model} | k={k}")
    if not yes:
        typer.echo("계획만 출력했다. 실제로 실행하려면 --yes를 붙인다.")
        return
    fn = registry.embed_fn(model)
    embed_fn = fn if local else (lambda batch: emb.call_with_retry(fn, batch, log=typer.echo))
    with session_scope() as s:
        out = runner.run_baseline(s, qs, embed_fn, model, dim, k,
                                  count_tokens=None if local else (lambda t: len(tok.encode(t))),
                                  target="chunk" if chunks else "work", mode=mode)
    if out.exact_shadow:
        params["exact_shadow"] = out.exact_shadow
    if chunks:  # 어느 조각이 맞았는지 남긴다(회차 요약 뒷부분이 맞았는가 등 Q-203 분석용)
        params["best_chunk"] = {qid: {str(h.content_id): h.chunk_index for h in hits} for qid, hits in out.results.items()}
    run_id = runner.save_run(out, query_set=Q.DEFAULT_PATH.stem, query_set_sha256=sha,
                             strategy=strategy, model=model, params=params, notes=notes or None)
    commit, dirty = runner.git_state()
    typer.echo(f"평가 실행 {run_id} 저장: 질의 {len(out.results)}개 × 상위 {k}개 | 질의 토큰 {out.query_tokens:,} | "
               f"커밋 {commit[:7] if commit else '?'}{' (미커밋 변경 있음)' if dirty else ''}")
    typer.echo(f"다음: uv run storysearcher eval-pool --run {run_id}  /  eval-audit --run {run_id}")


@app.command("eval-translate")
def eval_translate_cmd(
    model: str = typer.Option("claude-haiku-5-5", help="번역 LLM (D-018 기본: Claude Haiku 5.5)"),
    out: str = typer.Option("_docs/eval/translations/ko_en_v1.json", help="번역 파일 경로"),
    force: bool = typer.Option(False, "--force", help="이미 있는 번역 파일을 덮어쓴다"),
    yes: bool = typer.Option(False, "--yes", help="실제로 번역한다(LLM API, 질의당 요청 1번). 생략하면 계획만"),
) -> None:
    """Q-207 실험 A ①: 한국어 자연어 질의를 영어로 번역해 파일로 저장한다. 사람이 확인한 뒤 eval-run --translations에 쓴다."""
    from pathlib import Path

    from storysearcher.evaluation import queries as Q
    from storysearcher.evaluation import translate as TR

    path = Path(out)
    qs = Q.load()
    todo = TR.targets(qs)
    typer.echo(f"번역 대상: {TR.SOURCE_LANG} 자연어 질의 {len(todo)}개 → LLM 요청 {len(todo)}번 | 모델 {model} | "
               f"프롬프트 {TR.PROMPT_VERSION} (sha256 {TR.prompt_sha256()[:12]}…) | 저장 {path}")
    typer.echo("예상 비용: 질의당 입력 약 150토큰 + 출력(사고 포함) 수백 토큰. Haiku 5.5 단가(D-012)로 전체 1센트 미만")
    for q in todo:
        typer.echo(f"  {q.id}: {q.text}")
    if path.exists() and not force:
        typer.echo(f"{path}이 이미 있다. 다시 번역하려면 --force (사람이 고친 내용이 있으면 사라진다)")
        raise typer.Exit(1)
    if not yes:
        typer.echo("계획만 출력했다. 실제로 번역하려면 --yes를 붙인다.")
        return
    items = TR.translate_queries(qs, TR.claude_translator(model))
    TR.save(TR.build_record(items, model, Q.file_sha256()), path)
    for qid, it in items.items():
        typer.echo(f"  {qid}: {it['source']}  →  {it['en']}")
    typer.echo(f"저장: {path}. 번역문을 읽고 뜻이 다르면 파일의 \"en\"을 고친 뒤(고친 사실을 기록) 실행한다:")
    typer.echo(f"  uv run storysearcher eval-run --translations {path} --notes \"Q-207 실험 A\"")


@app.command("eval-pool")
def eval_pool_cmd(
    run: list[int] = typer.Option(..., "--run", help="풀링할 평가 실행 id (여러 번 가능)"),
    k: int = typer.Option(10, help="실행마다 상위 몇 개를 넣을지"),
    out: str = typer.Option("_docs/eval/labels_v1.csv", help="라벨링 CSV 경로 (D-039)"),
) -> None:
    """⑧ 라벨링 CSV에 아직 없는 (질의, 작품) 쌍만 추가한다. 이미 매긴 점수는 건드리지 않는다.

    엑셀 저장으로 깨진 고정 칸(글자 '?', 날짜로 바뀐 제목)도 DB 원본으로 복구한다. 엑셀을 닫고 실행한다.
    """
    from pathlib import Path

    from storysearcher.db import session_scope
    from storysearcher.evaluation import labels as LB
    from storysearcher.evaluation import queries as Q
    from storysearcher.evaluation import runner

    with session_scope() as s:
        qs = Q.resolve(s, Q.load())
        lists = [runner.load_run(s, r)[1] for r in run]
        before, added, repaired = LB.pool(s, qs, lists, k=k, path=Path(out))
    typer.echo(f"{out}: 기존 {before}행 + 새로 추가 {added}행 = {before + added}행 (순위는 숨기고 질의 안에서 제목순)")
    if repaired:
        typer.echo(f"  고정 칸(제목·줄거리 등)을 DB 원본으로 복구한 행: {repaired} (점수·각색·메모는 그대로, UTF-8로 저장)")


@app.command("eval-audit")
def eval_audit_cmd(
    run: int = typer.Option(..., "--run", help="평가 실행 id"),
    k: int = typer.Option(10, help="상위 몇 개를 볼지"),
    out: str = typer.Option("", help="보고서 경로 (기본: _docs/eval/runs/run_<id>_audit.md)"),
) -> None:
    """⑨ 자동 점검: 인기도·국가·각색(근사)·유형 쏠림을 코퍼스와 비교한다. 라벨 불필요, API 없음."""
    from pathlib import Path

    from storysearcher.db import session_scope
    from storysearcher.evaluation import audit as AU
    from storysearcher.evaluation import queries as Q
    from storysearcher.evaluation import runner

    with session_scope() as s:
        qs = Q.resolve(s, Q.load())
        r, ranked = runner.load_run(s, run)
        strategy, model = r.strategy, r.model
        works = AU.load_corpus(s)
    res = AU.audit(qs, ranked, works, k)
    md = AU.report_md(res, run, strategy, model)
    path = Path(out or f"_docs/eval/runs/run_{run}_audit.md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(md, encoding="utf-8")
    typer.echo(md)
    typer.echo(f"보고서 저장: {path}")


@app.command("eval-score")
def eval_score_cmd(
    run: int = typer.Option(..., "--run", help="평가 실행 id"),
    k: int = typer.Option(10, help="상위 몇 개를 볼지"),
    labels_path: str = typer.Option("_docs/eval/labels_v1.csv", "--labels", help="채점한 라벨링 CSV"),
) -> None:
    """라벨링 후: 지표를 각색 포함/제외 두 버전으로 계산해 evaluation_runs.metrics에 저장한다 (D-039)."""
    import json
    from pathlib import Path

    from storysearcher.db import EvaluationRun, session_scope
    from storysearcher.evaluation import labels as LB
    from storysearcher.evaluation import runner
    from storysearcher.evaluation.scoring import score_run

    lab = LB.read_labels(Path(labels_path))
    with session_scope() as s:
        _, ranked = runner.load_run(s, run)
    missing = sum(1 for q, ids in ranked.items() for c in ids[:k] if c not in lab.scores.get(q, {}))
    if missing:
        typer.echo(f"주의: 이 실행의 상위 {k}개 중 {missing}건이 아직 채점되지 않았다(0점으로 계산된다). "
                   f"CSV의 빈 점수 칸 {lab.unscored}개")
    groups = {"전체": ranked, "W": {q: v for q, v in ranked.items() if q.startswith("W")},
              "N": {q: v for q, v in ranked.items() if q.startswith("N")}}
    try:
        metrics = {ver: {g: score_run(r, lab.scores, k, exclude=ex) for g, r in groups.items() if r}
                   for ver, ex in (("포함", None), ("제외", lab.adaptations))}
    except NotImplementedError:
        typer.echo("score_run 또는 metrics.py가 아직 구현되지 않았다 (evaluation/scoring.py, metrics.py, 사용자 직접 작성)")
        raise typer.Exit(1)
    summary = {ver: {g: v["mean"] for g, v in m.items()} for ver, m in metrics.items()}
    with session_scope() as s:
        s.get(EvaluationRun, run).metrics = {"k": k, "labels": labels_path, "unscored_in_run": missing, **metrics}
    typer.echo(json.dumps(summary, ensure_ascii=False, indent=2))
    typer.echo("방식 비교·채택 판단은 '제외' 버전으로 한다 (D-039)")


@app.command("label-xlsx-export")
def label_xlsx_export_cmd(
    prefix: str = typer.Option("", help="질의 ID 앞부분으로 거르기 (예: W, N, N0)"),
    all_rows: bool = typer.Option(False, "--all", help="이미 채점된 행도 넣는다(기본: 점수 빈칸만)"),
    csv_path: str = typer.Option("_docs/eval/labels_v1.csv", "--csv", help="원본 라벨링 CSV"),
    out: str = typer.Option("", help="xlsx 경로(기본: _docs/eval/scoring/labels_v1_<prefix>.xlsx)"),
) -> None:
    """D-046: 채점할 행을 엑셀(.xlsx) 사본으로 만든다. 엑셀 기본 형식으로 저장하면 된다(CSV 인코딩 문제 없음)."""
    from pathlib import Path

    from storysearcher.evaluation.label_xlsx import export_xlsx

    path = Path(out or f"_docs/eval/scoring/labels_v1_{prefix or 'all'}.xlsx")
    if path.exists():
        typer.echo(f"{path}이 이미 있다. 채점 중인 파일일 수 있어 덮어쓰지 않는다(지우거나 --out으로 다른 이름)")
        raise typer.Exit(1)
    n = export_xlsx(Path(csv_path), path, prefix, only_blank=not all_rows)
    typer.echo(f"{path}: {n}행. 엑셀에서 점수·각색·메모만 채우고 '엑셀 통합 문서(.xlsx)'로 저장한다. "
               f"끝나면 엑셀을 닫고 label-xlsx-import --xlsx {path}")


@app.command("label-xlsx-import")
def label_xlsx_import_cmd(
    xlsx: str = typer.Option(..., "--xlsx", help="채점한 xlsx 경로"),
    csv_path: str = typer.Option("_docs/eval/labels_v1.csv", "--csv", help="원본 라벨링 CSV"),
    overwrite: bool = typer.Option(False, "--overwrite", help="이미 값이 있는 칸을 xlsx 값으로 바꾸는 것을 허용"),
    dry_run: bool = typer.Option(False, "--dry-run", help="CSV를 쓰지 않고 무엇이 바뀔지만 보여 준다"),
) -> None:
    """D-046: 채점한 xlsx의 점수·각색·메모를 원본 CSV에 넣는다. 다른 칸은 무시하고, 잘못된 값이 있으면 쓰지 않는다."""
    from pathlib import Path

    from storysearcher.evaluation.label_xlsx import import_xlsx

    try:
        rep = import_xlsx(Path(xlsx), Path(csv_path), overwrite=overwrite, dry_run=dry_run)
    except (ValueError, PermissionError) as e:
        typer.echo(str(e))
        raise typer.Exit(1)
    typer.echo(f"xlsx {rep.rows}행 | 새로 채운 칸: 점수 {rep.filled['점수']}, 각색 {rep.filled['각색']}, "
               f"메모 {rep.filled['메모']} | 바꾼 칸 {len(rep.changed)} | 아직 점수 빈칸 {rep.still_blank} | "
               + ("CSV 저장함" if rep.written else ("미리보기(저장 안 함)" if dry_run else "바뀐 것 없음")))


@app.command("bench-index")
def bench_index_cmd(
    model: str = typer.Option("text-embedding-3-small", help="임베딩 모델"),
    n: int = typer.Option(200, help="질의 수(저장된 작품 벡터에서 무작위)"),
    seed: int = typer.Option(42, help="질의 표본 시드"),
    k: int = typer.Option(10, help="결과 수"),
    out: str = typer.Option("_docs/eval/runs/index_benchmark.md", help="보고서 경로"),
) -> None:
    """pgvector 인덱스 on/off 측정: 인덱스 없음(정확) vs HNSW(ef_search별) 시간·재현율. 측정용 인덱스는 끝나면 지운다."""
    import json
    from datetime import datetime, timezone
    from pathlib import Path

    from storysearcher.config import ROOT
    from storysearcher.db import session_scope
    from storysearcher.embedding import registry
    from storysearcher.evaluation.runner import git_state
    from storysearcher.search.index_bench import run_benchmark

    commit, dirty = git_state()
    with session_scope() as s:
        r = run_benchmark(s, model, registry.dimension(model), k=k, n_queries=n, seed=seed)
    r["git_commit"], r["git_dirty"] = commit, dirty
    r["measured_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cols = ["조건", "SQL", "ef_search", "시간 중앙값 ms", "시간 p95 ms", "DB 실행 중앙값 ms",
            "재현율@k 평균", "재현율 1 미만 질의", "결과 수 평균", "인덱스 사용"]
    lines = [
        "# pgvector 인덱스 on/off 측정",
        "",
        f"> `storysearcher bench-index` 자동 생성. {r['measured_at']}, 커밋 `{(commit or '?')[:7]}`"
        + (" (미커밋 변경 있음)" if dirty else ""),
        "",
        f"- 모델 `{model}` ({r['dim']}차원), 코퍼스 벡터 {r['corpus_vectors']}개, pgvector {r['pgvector']}",
        f"- 질의: 저장된 작품 벡터 {n}개(시드 {seed}), 작품 기반 검색(자기 자신 제외), k={k}",
        f"- HNSW: m={r['hnsw']['m']}, ef_construction={r['hnsw']['ef_construction']}. "
        f"만드는 시간 {r['build'].get('만드는 시간 s')}s, 인덱스 크기 {r['build'].get('크기')} "
        f"(표 전체 {r['build'].get('표 크기(참고)')})",
        "- 시간: '시간'은 파이썬에서 잰 질의당 왕복 시간, 'DB 실행'은 EXPLAIN ANALYZE의 실행 시간",
        "- 재현율@k: '인덱스 없음 + 지금 SQL'의 상위 k편(정답) 중 찾은 비율",
        "- SQL: current = 지금 검색 SQL(거리, 작품 id 순 정렬), distance_only = 거리로만 정렬",
        f"- 측정용 인덱스 삭제: {'확인' if r['index_dropped'] else '⚠️ 실패'}",
        "",
        "| " + " | ".join(cols) + " |",
        "|" + "---|" * len(cols),
    ]
    for row in r["results"]:
        lines.append("| " + " | ".join(str(row[c]) for c in cols) + " |")
    lines += ["", "## 실행 계획 (조건별 첫 질의)", ""]
    for row in r["results"]:
        lines.append(f"- {row['조건']} / {row['SQL']} / ef_search={row['ef_search']}: `{row['계획']}`")
    path = ROOT / out
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    typer.echo(json.dumps(r, ensure_ascii=False, indent=1))
    typer.echo(f"보고서 저장: {Path(out)}")


@app.command("index-check")
def index_check_cmd(
    run: int = typer.Option(0, "--run", help="측정 1: --index hnsw로 만든 평가 실행 id (params.exact_shadow와 비교)"),
    baseline_run: int = typer.Option(20, "--baseline-run", help="정확 검색 결과가 이 실행과 같은지(임베딩 흔들림 확인)"),
    filters: bool = typer.Option(False, "--filters", help="측정 2: 유형 필터 × 반복 스캔 비교(자연어 질의 임베딩 API 1회)"),
    translations: str = typer.Option("_docs/eval/translations/ko_en_v1.json", "--translations", help="측정 2의 번역 파일"),
    yes: bool = typer.Option(False, "--yes", help="측정 2를 실제로 실행한다. 생략하면 계획만"),
    k: int = typer.Option(10, help="상위 몇 개를 비교할지"),
    labels_path: str = typer.Option("_docs/eval/labels_v1.csv", "--labels", help="빠진·추가된 작품의 점수 표시용"),
) -> None:
    """D-051 인덱스 측정 보고서: 정확 검색 vs HNSW. 보고서는 _docs/eval/runs/에 저장한다."""
    import json
    from pathlib import Path

    from sqlalchemy import select

    from storysearcher.config import ROOT
    from storysearcher.db import Content, session_scope
    from storysearcher.embedding import registry
    from storysearcher.evaluation import labels as LB
    from storysearcher.evaluation import queries as Q
    from storysearcher.evaluation import runner
    from storysearcher.evaluation import translate as TR
    from storysearcher.pipeline import embed as emb
    from storysearcher.search import index_check as IC
    from storysearcher.search import vector as vs

    if not run and not filters:
        raise typer.BadParameter("--run 또는 --filters 중 하나 이상을 준다")
    with session_scope() as s:
        if not vs.hnsw_index_exists(s):
            typer.echo(f"HNSW 인덱스 {vs.HNSW_INDEX}가 없다. 먼저 uv run alembic upgrade head")
            raise typer.Exit(1)
        titles = dict(s.execute(select(Content.id, Content.title)).all())
    try:
        if run:
            lab = LB.read_labels(Path(labels_path))
            with session_scope() as s:
                rec, approx = runner.load_run(s, run)
                _, base = runner.load_run(s, baseline_run)
            shadow = (rec.params or {}).get("exact_shadow")
            if not shadow:
                typer.echo(f"실행 {run}에 exact_shadow가 없다. eval-run --index hnsw로 만든 실행인지 확인한다")
                raise typer.Exit(1)
            idx = (rec.params or {}).get("index", {})
            d_index = IC.compare_lists(shadow, approx, k)
            d_base = IC.compare_lists({q: v for q, v in base.items()}, shadow, k)

            def fmt(qid, ids):
                sc = lab.scores.get(qid, {})
                return ", ".join(f"{titles.get(c, c)}({sc.get(c, '미채점')})" for c in ids) or "-"

            lines = [f"# 인덱스 측정 1 — 실행 {run} (HNSW) vs 같은 질의 벡터의 정확 검색", "",
                     f"> `storysearcher index-check --run {run}` 자동 생성 (D-051). 전략 `{rec.strategy}`, "
                     f"인덱스 `{json.dumps(idx, ensure_ascii=False)}`, 커밋 `{(rec.git_commit or '?')[:7]}`", "",
                     "- 재현율: 정확 검색 상위 k편 중 HNSW 상위 k편에도 있는 비율(사람 채점과 무관)",
                     "- 괄호 안 숫자는 라벨 점수(0~3). nDCG 비교는 `eval-score --run`으로 따로 본다", "",
                     "## 요약", "", "| 비교 | " + " | ".join(IC.summarize(d_index)) + " |",
                     "|" + "---|" * (len(IC.summarize(d_index)) + 1),
                     f"| HNSW vs 정확(같은 벡터) | " + " | ".join(str(v) for v in IC.summarize(d_index).values()) + " |",
                     f"| 정확(이번) vs 실행 {baseline_run} | " + " | ".join(str(v) for v in IC.summarize(d_base).values()) + " |",
                     "", f"정확(이번) vs 실행 {baseline_run}이 모두 같으면 회귀 확인 통과다. 다르면 그 차이는 인덱스가 아니라 "
                     "질의 임베딩의 흔들림(자연어 질의) 또는 코드 변경이다.", "",
                     "## HNSW가 정확 검색과 다른 질의", "",
                     "| 질의 | 재현율 | 빠진 작품(점수) | 대신 들어온 작품(점수) | 순위 바뀐 작품 수 |", "|---|---|---|---|---|"]
            for qid, d in d_index.items():
                if not d.same:
                    lines.append(f"| {qid} | {d.recall} | {fmt(qid, d.missed)} | {fmt(qid, d.added)} | {len(d.moved)} |")
            diff_base = [qid for qid, d in d_base.items() if not d.same]
            lines += ["", f"## 정확(이번)이 실행 {baseline_run}과 다른 질의", "", ", ".join(diff_base) or "없음"]
            out = Path(f"_docs/eval/runs/index_check_run{run}.md")
            (ROOT / out).write_text("\n".join(lines) + "\n", encoding="utf-8")
            typer.echo(f"HNSW vs 정확: {IC.summarize(d_index)}")
            typer.echo(f"정확 vs 실행 {baseline_run}: {IC.summarize(d_base)}")
            typer.echo(f"보고서 저장: {out}")
        if filters:
            model = vs.HNSW_MODEL
            dim = registry.dimension(model)
            with session_scope() as s:
                qs = Q.resolve(s, Q.load())
            qs = TR.apply(qs, TR.load(Path(translations)))
            texts = [q for q in qs if q.kind == "text"]
            typer.echo(f"측정 2: 질의 {len(qs)}개 × 필터 {[','.join(f) for f in IC.FILTERS]} × "
                       f"모드 {['exact'] + [m.label() for m in IC.FILTER_MODES]} | 자연어 질의 {len(texts)}개 임베딩 API 1번")
            if not yes:
                typer.echo("계획만 출력했다. 실제로 실행하려면 --yes를 붙인다.")
                return
            fn = registry.embed_fn(model)
            vecs = emb.call_with_retry(fn, [q.text for q in texts], log=typer.echo)
            qvecs = {q.id: (v, []) for q, v in zip(texts, vecs)}
            with session_scope() as s:
                for q in qs:
                    if q.kind == "work":
                        qvecs[q.id] = (vs.stored_vector(s, q.content_id, model), [q.content_id])
                rows = IC.filter_check(s, qvecs, model, dim, k)
            cols = [c for c in rows[0] if c != "적게 낸 질의 ID"]
            lines = ["# 인덱스 측정 2 — 유형 필터 × HNSW 반복 스캔", "",
                     "> `storysearcher index-check --filters --yes` 자동 생성 (D-051). 질의셋 v1 50개(한국어는 ko-en-v1 번역), "
                     f"k={k}, 비교 기준은 같은 필터의 정확 검색", "",
                     "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
            lines += ["| " + " | ".join(str(r[c]) for c in cols) + " |" for r in rows]
            lines += ["", "## 정확 검색보다 결과를 적게 낸 질의", ""]
            lines += [f"- {r['필터']} / {r['모드']}: {', '.join(r['적게 낸 질의 ID']) or '없음'}" for r in rows]
            out = Path("_docs/eval/runs/index_filter_check.md")
            (ROOT / out).write_text("\n".join(lines) + "\n", encoding="utf-8")
            for r in rows:
                typer.echo(json.dumps({c: r[c] for c in cols}, ensure_ascii=False))
            typer.echo(f"보고서 저장: {out}")
    except NotImplementedError:
        typer.echo("compare_topk가 아직 구현되지 않았다 (storysearcher/search/compare.py, 사용자 직접 작성)")
        raise typer.Exit(1)

@app.callback()
def main() -> None:
    """Typer가 단일 명령도 하위 명령으로 다루도록 하는 콜백."""


if __name__ == "__main__":
    app()
