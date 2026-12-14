"""FastAPI 앱. 실행: uv run uvicorn storysearcher.api.app:app --reload  → 브라우저에서 /docs (Swagger)

/health는 인증 없이 열려 있고, routes.py의 검색 경로는 X-API-Key가 필요하다.
"""
from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from storysearcher.api.routes import router
from storysearcher.api.schemas import HealthResponse
from storysearcher.db import session_scope

app = FastAPI(title="StorySearcher API", version="0.1.0",
              description="줄거리 의미 유사도 기반 영화·드라마·도서 검색 (Phase 2, 정확 검색 기본)")


app.include_router(router)  # 검색·작품 경로(인증 필요)를 앱에 꽂는다


# def (async 아님): DB 드라이버(psycopg 동기)를 쓰므로 FastAPI가 이 함수를 별도 스레드에서 돌린다.
# 그래서 DB를 기다리는 동안에도 다른 요청을 받을 수 있다.
@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    """서버와 DB 연결 확인. DB가 안 붙으면 503."""
    try:
        with session_scope() as s:
            s.execute(text("SELECT 1"))
    except Exception:
        # 접속 정보가 담긴 오류 문구를 밖으로 내보내지 않는다
        raise HTTPException(status_code=503, detail="DB에 연결할 수 없다")
    return HealthResponse(status="ok", db="ok")
