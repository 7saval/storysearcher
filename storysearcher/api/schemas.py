"""API 요청·응답의 모양(스키마). API_SPEC.md의 초안(D-023)을 Pydantic으로 옮긴 것.

FastAPI는 이 클래스들로 두 가지를 해 준다.
  - 요청: 들어온 JSON이 규칙(길이, 허용값, 범위)에 맞는지 입구에서 검사한다. 어기면 422 오류를 자동으로 돌려준다.
  - 응답: 돌려줄 값을 이 모양으로 걸러 Swagger 문서(/docs)에 그대로 보여 준다.
"""
from typing import Literal

from pydantic import BaseModel, Field

ContentType = Literal["movie", "series", "book"]  # search/vector.py의 TYPES와 같은 값


class SearchRequest(BaseModel):
    """POST /search 요청."""
    query: str = Field(min_length=1, max_length=500, description="자연어 질의. 한국어는 영어로 번역해 검색한다(D-043)")
    types: list[ContentType] | None = Field(None, description="결과 유형 제한. 생략하면 전체")
    k: int = Field(10, ge=1, le=50, description="결과 수")
    # Phase 3~4에서 hybrid, hybrid_rerank, explain이 붙을 자리. 지금은 baseline만 받는다
    strategy: Literal["baseline"] = "baseline"
    # D-051: 서비스 기본값은 정확 검색(exact). hnsw는 학습·측정용 옵션
    index: Literal["exact", "hnsw"] = "exact"


class SourceInfo(BaseModel):
    """결과 작품의 출처·라이선스 표기 (D-004/005). content_sources의 source_name, source_url, license_tag."""
    name: str
    url: str | None = None
    license: str


class SearchResultItem(BaseModel):
    content_id: int
    title: str
    title_ko: str | None = None
    type: ContentType
    year: int | None = None
    score: float = Field(description="코사인 유사도(1 - 거리). 클수록 비슷하다")
    sources: list[SourceInfo] = []


class Timings(BaseModel):
    """구간별 시간(ms). 측정 3(D-051)의 입력이 된다."""
    translate_ms: float | None = None   # 번역을 안 했으면 None
    embed_ms: float | None = None       # 작품 기반 검색은 임베딩을 안 하므로 None
    search_ms: float
    total_ms: float                     # 임베딩·검색을 합친 전체(기록 저장 시간은 제외)


class SearchResponse(BaseModel):
    """POST /search, GET /contents/{id}/similar 응답."""
    session_id: str | None = None  # 기록 저장에 실패하면 None(결과는 그대로 나간다)
    translated_query: str | None = None  # 한국어 질의를 번역해 검색했을 때만. 실제로 임베딩한 영어 문장
    index: Literal["exact", "hnsw"]
    results: list[SearchResultItem]
    timings: Timings


class ContentDetail(BaseModel):
    """GET /contents/{id} 응답. 줄거리 원문은 넣지 않는다(응답이 무거워지고 라이선스 표기 부담이 커서)."""
    content_id: int
    title: str
    title_ko: str | None = None
    type: ContentType
    year: int | None = None
    countries: list[str] = []
    sources: list[SourceInfo] = []


class HealthResponse(BaseModel):
    status: Literal["ok"]
    db: Literal["ok"]
