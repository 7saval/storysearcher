"""Phase 1 테이블: contents, content_sources, ingestion_jobs (DATA_MODEL.md §1, D-014).

나머지 테이블(content_features, content_embeddings, search_*, evaluation_*)은 해당 Phase에서 추가한다.
"""
from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func,
)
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
