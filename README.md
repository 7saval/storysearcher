# StorySearcher

AI 기반 서사 검색 엔진. 줄거리의 의미적 유사성으로 영화·드라마·도서를 매체 경계 없이 찾는다.
기획·설계는 2026-11-27에 확정했다. Phase 0(데이터 PoC)은 2026-11-30에 종료했고(`poc/DATA_SOURCE_POC.md`), 현재 **Phase 1(수집·정규화·적재)** 진행 중이다.

## 폴더 구조

```
storysearcher/
├── README.md            이 파일. 폴더·파일 안내
├── .gitignore           비밀값·가상환경·캐시 원본 제외
├── _docs/               기획·설계 문서와 데브로그
│   ├── dev-log/         날짜별 작업 기록 (YYYY-MM-DD.md)
│   └── learning/        Phase별 학습 노트 (phaseN.md, D-033)
└── poc/                 Phase 0 데이터 PoC (줄거리 확보율 측정)
    ├── seed.csv
    ├── collect_wiki.py
    ├── collect_namu.py
    ├── pyproject.toml / uv.lock
    ├── .env             (git 제외) 수집용 연락처
    └── data/
```

## 앱 (Phase 1~) — 루트

| 파일·폴더 | 역할 |
|---|---|
| `pyproject.toml`, `uv.lock` | 앱 의존성(SQLAlchemy, Alembic, psycopg, pgvector, Pydantic, Typer, httpx) |
| `docker-compose.yml` | 로컬 PostgreSQL 17 + pgvector 0.8.0 (127.0.0.1:5432) |
| `alembic.ini`, `migrations/` | DB 스키마 마이그레이션 |
| `storysearcher/config.py` | `.env` 기반 설정(DB 접속, 연락처) |
| `storysearcher/db/` | ORM 모델(`contents`, `content_sources`, `ingestion_jobs`, `content_embeddings`, `evaluation_runs`·`evaluation_results`), 세션 |
| `storysearcher/sources/wikidata.py` | Wikidata SPARQL 클라이언트(연락처 UA, 2초 간격, 재시도, `data/wikidata/` 캐시)와 후보 조회 쿼리 |
| `storysearcher/sources/imdb.py`, `pageviews.py` | IMDb 비상업 평점 파일(`data/imdb/`), Wikimedia 조회수 API 클라이언트 |
| `storysearcher/sources/wikipedia.py`, `wikitext.py` | 영문 Wikipedia 클라이언트(순차 1초 간격, wikitext 50문서 묶음 요청)와 파싱 함수(Phase 0 로직 이식) |
| `storysearcher/pipeline/` | 배치 단계(`discover`, `collect`, `exclude`, `normalize`, `enrich`, `select`)와 작업 기록(`jobs.py` → `ingestion_jobs`) |
| `storysearcher/embedding/` | Phase 2 임베딩: `inputs.py`(입력 텍스트 선택·토큰 한도, D-036), `api.py`·`similarity.py`(**사용자 직접 작성**, LEARNING_PLAN §1) |
| `storysearcher/pipeline/embed.py` | Phase 2 `embed`: 묶음 요청·재시도·결과 검증·저장·이어서 하기·비용 집계. 임베딩 함수는 부품으로 받는다 |
| `storysearcher/search/vector.py` | Phase 2 Baseline 벡터 검색(pgvector 코사인 거리), 작품 기반 검색, 직접 구현 코사인과의 일치 확인 |
| `storysearcher/evaluation/` | Phase 2 평가: `queries.py`(질의셋 로더, 유형+제목으로 작품 특정), `runner.py`(실행·저장, D-040), `labels.py`(라벨링 CSV 풀링·읽기, D-039), `audit.py`(자동 점검 ⑨: 인기도·국가·각색·유형 쏠림), `metrics.py`(nDCG·RR·Recall)·`scoring.py`(`score_run`, 평가 러너 핵심) **사용자 직접 작성**, `translate.py`(Q-207 실험 A: 한국어 질의 LLM 번역) |
| `tests/` | pytest. `uv run pytest`. 사용자 작성 함수의 테스트는 구현 전 실패가 정상, 실제 API 테스트는 `STORYSEARCHER_LIVE=1`일 때만 |
| `storysearcher/cli.py` | 배치 CLI: `db-check`, `discover`, `collect`, `exclude`, `normalize`, `enrich`, `select`, `stats`, `corpus-export`, `embed-plan`, `embed`, `search`, `eval-run`, `eval-translate`, `eval-pool`, `eval-audit`, `eval-score` |
| `data/` | 외부 응답 원본 캐시 (git 제외) |

### Phase 1 처리 단계
| 단계 | 명령 | 하는 일 | 작품 상태 |
|---|---|---|---|
| 3. 후보 선정 | `discover` | Wikidata에서 영문 Wikipedia 문서가 있는 영화·드라마·소설을 언어판 수(인기도) 순으로 뽑고, 한국 작품은 따로 할당량을 둔다 (D-029) | `discovered` |
| 정책 제외 | `exclude --apply` | 어린이 프로그램(Wikidata 장르·방송 채널 기준)을 제외 표시한다. 행은 지우지 않는다 (D-030). `--rule manual`은 사람이 확인한 개별 작품(`MANUAL_EXCLUSIONS`, D-038). 적용 후 `select`로 빈자리를 채운다 | `excluded` |
| 4. 원본 수집 | `collect` | 영문 Wikipedia 본문(TextExtracts)과 드라마 회차 요약용 wikitext를 받아 `content_sources`에 원본 그대로 저장한다. 순차 1초 간격이고, 중단 후 재실행하면 이어서 받는다 | `fetched` / `failed` |
| 5. 정규화 | `normalize` | 원본에서 줄거리(도입부 제외 줄거리 섹션)와 드라마 회차 요약을 추출·정제해 `text`·`text_hash`·`word_count`를 채우고, 둘 중 하나라도 150단어 이상이면 통과로 판정한다 (D-011, D-026). 네트워크 요청 없음, `--recompute`로 재판정 | `eligible` / `insufficient` |
| 신호 수집 | `enrich` | 통과작에 선정용 신호를 붙인다: IMDb 평점·평가 수(비상업 데이터셋), 로튼토마토 지지율(Wikidata 수록값), Wikipedia 최근 12개월 조회수(영문·한국어). 선정에만 쓰고 노출하지 않는다 (D-032) | `signals` 저장 |
| 6. 최종 선정 | `select` | 신호별 백분위 순위의 평균으로 점수를 매긴다. 한국 할당량(영화 150, 드라마 75)과 한국 외 비영어권 드라마 할당량(60)을 먼저 채우고, 나머지는 점수 순으로 채워 영화 1,000 / 드라마 500 / 소설 500을 고른다. 결정적이라 다시 실행해도 결과가 같다 (D-031, D-032). `--dry-run`은 현재 선정과의 차이를 보여 준다 | `in_corpus = true` |

### 실행
```
docker compose up -d              # DB 시작 (Docker Desktop 실행 필요)
uv sync                           # 의존성 설치
uv run alembic upgrade head       # 테이블 생성
uv run storysearcher db-check     # 접속·pgvector·테이블 확인
uv run storysearcher discover     # Wikidata 후보 선정 (캐시 있으면 재요청 없음)
uv run storysearcher collect      # Wikipedia 원본 수집 (중단 후 재실행하면 이어서, --type/--limit 시험용)
uv run storysearcher exclude      # 어린이 프로그램 미리보기 (--apply로 적용, D-030)
uv run storysearcher normalize    # 줄거리 추출·150단어 판정
uv run storysearcher enrich       # 선정 신호 수집 (IMDb·로튼토마토·조회수)
uv run storysearcher select       # 최종 2,000편 선정 (in_corpus)
uv run storysearcher stats        # 유형·상태별 편수
uv run storysearcher corpus-export  # 최종 코퍼스 목록 → data/exports/corpus.csv (엑셀용)
uv run storysearcher embed-plan   # Phase 2: 임베딩 입력 텍스트·토큰·예상 비용 (API 요청 없음)
uv run storysearcher embed --limit 10        # 계획만 출력. --yes를 붙여야 실제 API 호출 (embed_texts 구현 후)
uv run storysearcher search "질의 문장"       # 자연어 검색 (API 1회)
uv run storysearcher search --work Parasite --check  # 작품 기반 검색 + 직접 구현 코사인 vs pgvector 비교
uv run storysearcher eval-run                # ⑧ 평가 실행 계획(질의셋 50개). --yes로 실행(자연어 질의 임베딩 API 1회) → evaluation_runs
uv run storysearcher eval-pool --run 1       # 라벨링 CSV(_docs/eval/labels_v1.csv)에 새 (질의, 작품) 쌍만 추가. 점수는 보존
uv run storysearcher eval-audit --run 1      # ⑨ 자동 점검 보고서 → _docs/eval/runs/run_1_audit.md (라벨 불필요)
uv run storysearcher eval-score --run 1      # 라벨링 후: 지표(각색 포함/제외, D-039) → evaluation_runs.metrics
uv run pytest                     # 테스트
```

### DB 구조 (ERD)
PostgreSQL 17 관계형 DB에 pgvector(`vector` 자료형)와 JSONB를 더해 쓴다. 표끼리는 외래 키(FK)로 연결한다.
스키마 기준: 2026-12-04 로컬 DB(`information_schema`)에서 확인, 마이그레이션은 `migrations/`.

![DB ERD](_docs/images/erd.svg)

그림 원본은 `_docs/images/erd.mmd`(Mermaid, ELK 직각 배치)이다. 스키마가 바뀌면 원본을 고치고 다시 그린다:
`npx -y @mermaid-js/mermaid-cli@12.2.0 -i _docs/images/erd.mmd -o _docs/images/erd.svg -b white`

- `ingestion_jobs`는 배치 작업 기록이라 다른 표와 FK로 연결하지 않는다.
- 작품을 지우면(FK `ON DELETE CASCADE`) 그 작품의 출처·벡터·검색 결과도 함께 지워진다. 실제로는 작품을 지우지 않고 `status`로 제외 표시한다(D-030, D-038).
- 라벨(사람이 매긴 점수)은 DB가 아니라 `_docs/eval/labels_v1.csv`에 있다(D-039).

## `_docs/` — 기획·설계 문서
문서의 기준은 `DECISIONS.md`이며, 변경은 새 결정 ID로 추가한다. 읽는 순서는 `_docs/README.md`에 있다.

| 파일 | 역할 |
|---|---|
| `README.md` | 문서 목차, 표기 규칙, 일관성 검토 결과 |
| `PRD.md` | 무엇을·왜·어디까지 만드는가 |
| `DECISIONS.md` | 확정 결정 D-001~D-042와 근거 (모든 문서의 기준) |
| `ROADMAP.md` | Phase 0~4 시간 배분, 완료 게이트, 축소 순서 |
| `ARCHITECTURE.md` | 모듈형 모놀리스 구성, 모듈 책임 |
| `DATA_PIPELINE.md` | 수집→정규화→적재 흐름, Phase 0 PoC 설계와 통과 기준 |
| `DATA_MODEL.md` | DB 모델 |
| `DATA_SOURCES.md` | 데이터 소스 조사 결과 |
| `DATA_LICENSES.md` | 소스별 라이선스 태그 (법적 판단 아님) |
| `AI_SEARCH.md` | 임베딩·검색·Hybrid·Reranking·RAG 설계 |
| `EVALUATION.md` | 평가셋·지표(nDCG/MRR 등) |
| `API_SPEC.md` | 검색 API 명세 |
| `LEARNING_PLAN.md` | Phase별 학습 단위와 완료 조건 |
| `MOBILE_SPEC.md` | 모바일 앱 골격(3개월 범위 밖) |
| `OPEN_QUESTIONS.md` | 미결·미확인 항목과 기술 검증 가설 |
| `dev-log/` | 날짜별 개발 일지 |
| `learning/` | Phase별 학습 노트(LEARNING_PLAN §2 산출물). 작성 방식은 D-033 |

## `poc/` — Phase 0 데이터 PoC
샘플 100편의 줄거리를 합법적으로, 충분히(150단어 이상) 확보할 수 있는지 소스별로 측정한다. 통과 기준은 영화·드라마, 영문 소설 각 70%.

| 파일·폴더 | 역할 |
|---|---|
| `seed.csv` | 샘플 100편 목록(영화 40, 드라마 30, 영문 소설 20, 국내 도서 10). 열: id, type, title, wiki_title, year, country, tier. UTF-8 BOM(Excel용) |
| `collect_wiki.py` | 영문 Wikipedia API로 줄거리 수집. 확보율 계산(strict/broad/narrative, 드라마는 wikitext의 회차 요약 `ShortSummary`도). 1초 간격, 원본 캐시 |
| `DATA_SOURCE_POC.md` | Phase 0 결과 문서(초안): 소스별 확보율·길이·매칭·품질 샘플·국내 도서·게이트 판단 |
| `collect_books.py` | 국내 도서 10권: 한국어 Wikipedia 줄거리 + 도서관 정보나루 책소개(루트 `.env`의 `DATA4LIBRARY_KEY`). 1초 간격, 캐시 `data/books_raw/`(git 제외) |
| `collect_nl.py` | 국내 도서 10권: 국립중앙도서관 ISBN 서지정보 API의 책소개·서평 측정(루트 `.env`의 `NL_API_KEY`). 1초 간격, 캐시 `data/books_raw/`, 결과 `data/nl_results.csv` (D-028 점검, 12-01) |
| `collect_namu.py` | 나무위키 비교 실험. 한국 드라마 9편 대상, `/줄거리` 하위 문서 추적. 3초 간격, 원본 캐시 |
| `pyproject.toml`, `uv.lock` | `uv` 의존성(httpx, beautifulsoup4)과 고정 버전 |
| `.env` | `WIKI_CONTACT` (Wikimedia User-Agent용 연락처). **git에 올리지 않는다** |
| `data/wiki_results.csv` | Wikipedia 측정 결과(작품별 줄거리 단어 수, 상태) |
| `data/wiki_raw/` | Wikipedia 원본 JSON·wikitext(`.wt.json`)와 추출 텍스트(`.plot.txt`, `.broad.txt`, `.episodes.txt`). git 제외 |
| `data/namu_results.csv` | 나무위키 측정 결과 |
| `data/namu_raw/` | 나무위키 원본 HTML 캐시. git 제외, 비공개 PoC 용도 |

### 실행
```
cd poc
uv run python collect_wiki.py    # Wikipedia 수집·측정 (캐시가 있으면 재호출 안 함)
uv run python collect_namu.py    # 나무위키 비교
```
`.env`에 `WIKI_CONTACT=<연락처 URL>`이 있어야 한다. Windows 콘솔에서는 `PYTHONUTF8=1`을 붙인다.