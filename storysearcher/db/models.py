"""Phase 1 테이블: contents, content_sources, ingestion_jobs (DATA_MODEL.md §1, D-014).
Phase 2 테이블: content_embeddings(D-035), evaluation_runs·evaluation_results(D-040), search_sessions·search_results(검색 API 기록, D-023).

나머지 테이블(content_features)은 해당 Phase에서 추가한다.
평가 질의는 _docs/eval/queries_v1.md, 라벨은 _docs/eval/labels_v1.csv가 원본이라 표로 두지 않는다(D-040).
"""
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid, func,
)
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from storysearcher.db.base import Base

CONTENT_TYPES = ("movie", "series", "book")
# 작품 상태 (DATA_PIPELINE §2 상태도)
CONTENT_STATUSES = ("discovered", "fetched", "eligible", "insufficient", "failed", "excluded")  # excluded: 정책상 제외(D-030)
JOB_STATUSES = ("running", "succeeded", "failed")


class Content(Base):
    """작품 1건. 영화·드라마(시리즈 단위)·도서를 한 테이블에 type으로 구분한다 (D-014)."""
    __tablename__ = "contents"
    __table_args__ = (
        CheckConstraint(f"type IN {CONTENT_TYPES}", name="type"),
        CheckConstraint(f"status IN {CONTENT_STATUSES}", name="status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    type: Mapped[str] = mapped_column(String(16))
    # 동일 작품 판별(중복 제거)의 기준 키. Wikidata에서 발견한 작품만 넣으므로 항상 존재한다 (D-029)
    wikidata_qid: Mapped[str] = mapped_column(String(32), unique=True)
    title: Mapped[str] = mapped_column(Text)                       # 영문 제목(영문 Wikipedia 문서 제목 기준)
    title_ko: Mapped[str | None] = mapped_column(Text)             # Wikidata 한국어 라벨
    enwiki_title: Mapped[str | None] = mapped_column(Text)         # 수집할 영문 Wikipedia 문서 제목
    year: Mapped[int | None] = mapped_column(Integer)
    countries: Mapped[list[str]] = mapped_column(ARRAY(String(8)), server_default="{}")  # ISO 국가 코드. 한국 작품 비율 집계용
    sitelinks: Mapped[int | None] = mapped_column(Integer)         # 위키 언어판 수 = 인기도 대리 지표 (D-029)
    external_ids: Mapped[dict] = mapped_column(JSONB, server_default="{}")  # imdb, tmdb, isbn 등
    # 선정용 인기도·평가 신호 (enrich, D-032): imdb_rating/imdb_votes/rt_pct/views_en/views_ko 등. 화면 노출용 아님
    signals: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    status: Mapped[str] = mapped_column(String(16), server_default="discovered")
    exclusion_reason: Mapped[str | None] = mapped_column(Text)    # excluded일 때 사유 (예: children_tv)
    in_corpus: Mapped[bool] = mapped_column(Boolean, server_default="false", index=True)  # 최종 코퍼스 포함 여부 (6단계 select, D-031)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    sources: Mapped[list["ContentSource"]] = relationship(back_populates="content", cascade="all, delete-orphan")


class ContentSource(Base):
    """작품의 원본 텍스트 1건. 소스·종류별로 행을 나눈다.

    예: 드라마는 (wikipedia_en, plot)과 (wikipedia_en, episodes) 두 행을 가질 수 있다 (D-026).
    원본(raw_payload)을 보존하고, 정제한 text와 text_hash로 변경을 감지한다 (DATA_PIPELINE §3).
    """
    __tablename__ = "content_sources"
    __table_args__ = (UniqueConstraint("content_id", "source_name", "kind", name="uq_content_sources_key"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    content_id: Mapped[int] = mapped_column(ForeignKey("contents.id", ondelete="CASCADE"), index=True)
    source_name: Mapped[str] = mapped_column(String(32))           # wikipedia_en 등
    kind: Mapped[str] = mapped_column(String(16))                  # plot / episodes
    source_url: Mapped[str | None] = mapped_column(Text)
    license_tag: Mapped[str] = mapped_column(String(32))           # CC-BY-SA-4.0 등. 공개 모드 필터용 (D-004/005)
    language: Mapped[str] = mapped_column(String(8), server_default="en")
    raw_payload: Mapped[dict | None] = mapped_column(JSONB)        # API 응답 원본
    section_names: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")  # 줄거리로 사용한 섹션·문서
    text: Mapped[str | None] = mapped_column(Text)                 # 정제한 본문
    text_hash: Mapped[str | None] = mapped_column(String(64))      # sha256. 바뀌면 하위 산출물 재생성
    word_count: Mapped[int] = mapped_column(Integer, server_default="0")
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 캐시 제한이 있는 소스용(TMDB)

    content: Mapped[Content] = relationship(back_populates="sources")


class ContentEmbedding(Base):
    """작품(또는 그 조각) 텍스트 1개의 임베딩 벡터 1개 (Phase 2, D-035·D-036).

    모델마다 차원이 달라서(text-embedding-3-small 1536, bge-m3 1024) 벡터 열은 차원을 지정하지 않는다.
    대신 dim 열과 CHECK로 실제 차원을 맞추고, 검색 인덱스는 모델별 부분 인덱스로 건다
    (pgvector README FAQ "Can I store vectors with different dimensions in the same column?").
    """
    __tablename__ = "content_embeddings"
    __table_args__ = (
        # 같은 작품·모델·대상·조각 번호에는 벡터 1개만 둔다 (재실행 시 덮어쓰기)
        UniqueConstraint("content_id", "model", "target_kind", "chunk_index", name="uq_content_embeddings_key"),
        CheckConstraint("vector_dims(embedding) = dim", name="dim_match"),
        # LIKE 'feature:%'는 % 이스케이프가 드라이버·Alembic을 거치며 꼬일 수 있어 left()로 쓴다
        CheckConstraint("target_kind IN ('work', 'chunk') OR left(target_kind, 8) = 'feature:'", name="target_kind"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    content_id: Mapped[int] = mapped_column(ForeignKey("contents.id", ondelete="CASCADE"), index=True)
    # 입력 텍스트를 가져온 원본(plot/episodes). 원본이 지워져도 벡터 기록은 남긴다
    source_id: Mapped[int | None] = mapped_column(ForeignKey("content_sources.id", ondelete="SET NULL"))
    target_kind: Mapped[str] = mapped_column(String(32), server_default="work")  # work=작품 단위, chunk=조각
    chunk_index: Mapped[int] = mapped_column(Integer, server_default="0")        # work는 0
    model: Mapped[str] = mapped_column(String(64))                               # 예: text-embedding-3-small
    dim: Mapped[int] = mapped_column(Integer)
    embedding = mapped_column(Vector(), nullable=False)                          # 차원 미지정 vector
    # 실제로 모델에 넣은 텍스트(선택·자르기 후)의 sha256. 같으면 다시 임베딩하지 않는다
    input_hash: Mapped[str] = mapped_column(String(64))
    input_tokens: Mapped[int | None] = mapped_column(Integer)                    # 비용 계산·기록용
    truncated: Mapped[bool] = mapped_column(Boolean, server_default="false")     # 입력 한도 때문에 잘랐는가
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EvaluationRun(Base):
    """평가 실행 1회 (D-023 재현성, D-040). 같은 조건으로 다시 돌리거나 방식끼리 비교할 때 이 기록을 본다."""
    __tablename__ = "evaluation_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    query_set: Mapped[str] = mapped_column(String(32))              # 예: queries_v1
    query_set_sha256: Mapped[str] = mapped_column(String(64))       # 질의 파일 내용의 지문. 고정 후 바뀌지 않았음을 보인다
    strategy: Mapped[str] = mapped_column(String(64))               # 예: baseline_vector
    model: Mapped[str] = mapped_column(String(64))
    params: Mapped[dict] = mapped_column(JSONB, server_default="{}")  # k, dim 등
    git_commit: Mapped[str | None] = mapped_column(String(40))
    git_dirty: Mapped[bool | None] = mapped_column(Boolean)         # 커밋하지 않은 변경이 있었는가
    query_tokens: Mapped[int] = mapped_column(Integer, server_default="0")  # 자연어 질의 임베딩에 쓴 토큰
    metrics: Mapped[dict] = mapped_column(JSONB, server_default="{}")  # eval-score 결과(라벨링 후)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EvaluationResult(Base):
    """평가 실행 1회에서 질의 1개의 결과 1줄(순위·작품·유사도)."""
    __tablename__ = "evaluation_results"
    __table_args__ = (
        UniqueConstraint("run_id", "query_id", "rank", name="uq_evaluation_results_key"),
        CheckConstraint("rank >= 1", name="rank_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), index=True)
    query_id: Mapped[str] = mapped_column(String(8))                # W01, N01
    rank: Mapped[int] = mapped_column(Integer)                      # 1부터
    content_id: Mapped[int] = mapped_column(ForeignKey("contents.id", ondelete="CASCADE"))
    score: Mapped[float] = mapped_column(Float)                     # 코사인 유사도(1 − 거리)


class IngestionJob(Base):
    """배치 작업 1회 실행 기록. 실패 시 어디까지 했는지 보고 재개한다 (ARCHITECTURE §4)."""
    __tablename__ = "ingestion_jobs"
    __table_args__ = (CheckConstraint(f"status IN {JOB_STATUSES}", name="status"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    job_type: Mapped[str] = mapped_column(String(32))              # discover / collect / normalize
    params: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    status: Mapped[str] = mapped_column(String(16), server_default="running")
    counts: Mapped[dict] = mapped_column(JSONB, server_default="{}")  # 처리·성공·실패 건수
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


SEARCH_MODES = ("nl", "similar")  # nl=자연어 질의, similar=작품 기반 유사 검색


class SearchSession(Base):
    """검색 API 요청 1건의 기록 (D-023 재현성). 무슨 질의를 어떤 설정으로 돌렸고 구간별로 얼마나 걸렸는지 남긴다."""
    __tablename__ = "search_sessions"
    __table_args__ = (CheckConstraint(f"mode IN {SEARCH_MODES}", name="mode"),)

    # 응답의 session_id로 나간다. 번호 순서를 짐작할 수 없게 UUID를 쓴다(DB가 만든다)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    query: Mapped[str] = mapped_column(Text)                         # 사용자가 넣은 질의(작품 기반이면 기준 작품 제목)
    mode: Mapped[str] = mapped_column(String(16))                    # nl / similar
    content_id: Mapped[int | None] = mapped_column(ForeignKey("contents.id", ondelete="SET NULL"))  # similar의 기준 작품
    translated_query: Mapped[str | None] = mapped_column(Text)      # 한국어 질의를 번역한 영어 문장(번역했을 때만)
    strategy: Mapped[str] = mapped_column(String(64))                # 예: baseline
    params: Mapped[dict] = mapped_column(JSONB, server_default="{}")  # k, types, 인덱스 모드(exact/hnsw, ef_search, iterative_scan)
    model_versions: Mapped[dict] = mapped_column(JSONB, server_default="{}")  # 임베딩 모델, 번역 모델·프롬프트 버전
    timings: Mapped[dict] = mapped_column(JSONB, server_default="{}")  # translate_ms, embed_ms, search_ms, total_ms (측정 3 입력)
    tokens: Mapped[int] = mapped_column(Integer, server_default="0")  # 질의 임베딩·번역에 쓴 토큰
    cost_usd: Mapped[float] = mapped_column(Float, server_default="0")  # 추정 비용
    git_commit: Mapped[str | None] = mapped_column(String(40))       # 이 코드로 돌렸다는 표시(evaluation_runs와 같은 방식)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    results: Mapped[list["SearchResult"]] = relationship(back_populates="session", cascade="all, delete-orphan")


class SearchResult(Base):
    """검색 1건에서 결과 1줄(순위·작품·점수). stage_scores는 Phase 3 하이브리드의 단계별 점수 자리."""
    __tablename__ = "search_results"
    __table_args__ = (
        UniqueConstraint("session_id", "rank", name="uq_search_results_key"),
        CheckConstraint("rank >= 1", name="rank_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("search_sessions.id", ondelete="CASCADE"))
    rank: Mapped[int] = mapped_column(Integer)                       # 1부터
    content_id: Mapped[int] = mapped_column(ForeignKey("contents.id", ondelete="CASCADE"), index=True)
    score: Mapped[float] = mapped_column(Float)                      # 코사인 유사도(1 − 거리)
    stage_scores: Mapped[dict] = mapped_column(JSONB, server_default="{}")  # Phase 3부터 단계별 점수. 지금은 비어 있다

    session: Mapped[SearchSession] = relationship(back_populates="results")
