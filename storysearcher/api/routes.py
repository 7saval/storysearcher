"""검색 API 엔드포인트 (3단계). /health는 app.py에 있고 여기 경로는 모두 X-API-Key가 필요하다.

APIRouter: 경로들을 묶어 두는 상자. app.py가 include_router로 앱에 꽂는다.
라우트 함수는 얇게 둔다 — 요청을 받아 service(실무 담당자)에 넘기고, 결과를 응답 모양으로 바꾸고, 오류를 HTTP 상태 코드로 옮길 뿐이다.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from storysearcher.api.deps import get_count_tokens, get_embed_fn, get_session, get_translate_fn, require_api_key
from storysearcher.api.schemas import (
    ContentDetail, ContentType, SearchRequest, SearchResponse, SearchResultItem, SourceInfo, Timings,
)
from storysearcher.search import service

# dependencies=[...]: 이 라우터의 모든 경로가 실행되기 전에 출입증을 검사한다
router = APIRouter(dependencies=[Depends(require_api_key)])


def _sources(refs: list[service.SourceRef]) -> list[SourceInfo]:
    return [SourceInfo(name=r.name, url=r.url, license=r.license) for r in refs]


def _response(session: Session, outcome: service.SearchOutcome) -> SearchResponse:
    details = service.fetch_details(session, [h.content_id for h in outcome.hits])
    results = []
    for h in outcome.hits:
        d = details[h.content_id]
        results.append(SearchResultItem(content_id=h.content_id, title=h.title, title_ko=h.title_ko, type=h.type,
                                        year=d.year, score=round(h.similarity, 6), sources=_sources(d.sources)))
    # 기록은 응답을 만든 뒤 따로 저장한다. 실패하면 session_id만 None이고 결과는 그대로 나간다
    return SearchResponse(session_id=service.log_search(outcome), index=outcome.index, results=results,
                          timings=Timings(**outcome.timings), translated_query=outcome.translated_query)


@router.post("/search", response_model=SearchResponse, tags=["search"],
             responses={401: {"description": "API 키 없음/틀림"}, 422: {"description": "입력 규칙 위반"},
                        502: {"description": "번역 또는 임베딩 서비스 호출 실패"}, 503: {"description": "HNSW 인덱스 없음 등"}})
def search(req: SearchRequest, session: Session = Depends(get_session), embed_fn: service.EmbedFn = Depends(get_embed_fn),
           count_tokens: service.CountTokens = Depends(get_count_tokens),
           translate_fn: service.TranslateFn = Depends(get_translate_fn)) -> SearchResponse:
    """자연어 질의로 비슷한 작품 k개를 찾는다. 한국어 질의는 영어로 번역해서 검색하고, 번역문을 `translated_query`로 알려 준다."""
    try:
        outcome = service.search_text(session, req.query, embed_fn=embed_fn, k=req.k, types=req.types,
                                      index=req.index, count_tokens=count_tokens, translate_fn=translate_fn)
    except service.IndexUnavailable:
        raise HTTPException(status_code=503, detail="HNSW 인덱스가 없다. index=exact로 요청한다")
    except service.TranslationFailed:
        raise HTTPException(status_code=502, detail="질의 번역 서비스 호출에 실패했다")
    except service.EmbeddingFailed:
        raise HTTPException(status_code=502, detail="질의 임베딩 서비스 호출에 실패했다")
    return _response(session, outcome)


@router.get("/contents/{content_id}/similar", response_model=SearchResponse, tags=["search"],
            responses={404: {"description": "작품이 없거나 코퍼스 밖"}, 409: {"description": "작품 벡터 없음"}})
def similar(content_id: int, k: int = Query(10, ge=1, le=50), types: list[ContentType] | None = Query(None),
            index: Literal["exact", "hnsw"] = "exact", session: Session = Depends(get_session)) -> SearchResponse:
    """이 작품과 줄거리가 비슷한 작품을 찾는다. 저장된 벡터를 쓰므로 임베딩 API를 부르지 않는다."""
    try:
        outcome = service.search_similar(session, content_id, k=k, types=types, index=index)
    except service.ContentNotFound:
        raise HTTPException(status_code=404, detail="작품을 찾을 수 없다")
    except service.EmbeddingMissing:
        raise HTTPException(status_code=409, detail="이 작품의 임베딩이 아직 없다")
    except service.IndexUnavailable:
        raise HTTPException(status_code=503, detail="HNSW 인덱스가 없다. index=exact로 요청한다")
    return _response(session, outcome)


@router.get("/contents/{content_id}", response_model=ContentDetail, tags=["contents"],
            responses={404: {"description": "작품이 없거나 코퍼스 밖"}})
def content_detail(content_id: int, session: Session = Depends(get_session)) -> ContentDetail:
    """작품 상세(제목, 유형, 연도, 국가, 출처·라이선스). 줄거리 원문은 포함하지 않는다."""
    try:
        d = service.get_detail(session, content_id)
    except service.ContentNotFound:
        raise HTTPException(status_code=404, detail="작품을 찾을 수 없다")
    return ContentDetail(content_id=d.content_id, title=d.title, title_ko=d.title_ko, type=d.type, year=d.year,
                         countries=d.countries, sources=_sources(d.sources))
