"""FastAPI 앱. 실행: uv run uvicorn storysearcher.api.app:app --reload  → 브라우저에서 /docs (Swagger)

/health는 인증 없이 열려 있고, routes.py의 검색 경로는 X-API-Key가 필요하다.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from storysearcher.api import deps
from storysearcher.api.routes import router
from storysearcher.api.schemas import HealthResponse
from storysearcher.db import session_scope

class SdkRetryFilter(logging.Filter):
    """Anthropic SDK 로그 중 **재시도와 그 이유**만 통과시킨다.

    SDK는 재시도 알림(`Retrying request to /v1/messages in 0.4 seconds`)을 INFO로, 이유(`Retrying due to status code 529`,
    `Encountered httpx2.TimeoutException`)를 DEBUG로 남긴다. DEBUG를 통째로 켜면 요청 상세까지 나오므로 이 줄들만 허용한다.
    번역이 27초 걸린 사례(2026-12-14)에서 재시도가 있었는지 알 수 없었던 문제에 대한 대응이다.
    """
    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.WARNING:    # SDK의 경고·오류는 가리지 않는다
            return True
        msg = str(record.msg)
        if msg.startswith(("Retrying request", "Retrying due to status code")):
            return True
        if msg.startswith("Encountered httpx2.TimeoutException"):
            record.exc_info = record.exc_text = None    # 원인 종류만 남기고 traceback은 버린다
            return True
        return False


_LOG_FORMAT = "%(levelname)s:     [%(name)s] %(message)s"


def setup_logging() -> None:
    """앱(storysearcher.*)의 INFO 로그와 Anthropic SDK의 재시도 로그가 터미널에 보이게 한다.

    uvicorn은 자기 로거(uvicorn.*)만 설정하고 루트 로거는 WARNING 이상만 보이는 기본 상태라서,
    warm-up 소요 시간 같은 INFO 로그가 안 나온다(2026-12-14 확인). 앱 로거에만 핸들러를 달아 라이브러리 로그는 늘리지 않는다.
    """
    lg = logging.getLogger("storysearcher")
    if not any(getattr(h, "_storysearcher", False) for h in lg.handlers):
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter(_LOG_FORMAT))
        h._storysearcher = True   # 이 함수가 단 핸들러 표시(여러 번 불려도 중복으로 달지 않는다)
        lg.addHandler(h)
    lg.setLevel(logging.INFO)

    # SDK: 재시도 이유는 DEBUG라서 로거 레벨을 DEBUG로 내리고, 핸들러의 필터로 재시도 줄만 내보낸다.
    # (로거 이름만 쓰므로 anthropic을 import하지 않는다. import는 약 3초라 warm-up에서만 치른다)
    sdk = logging.getLogger("anthropic")
    if not any(getattr(h, "_storysearcher_sdk", False) for h in sdk.handlers):
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter(_LOG_FORMAT))
        h.addFilter(SdkRetryFilter())
        h._storysearcher_sdk = True
        sdk.addHandler(h)
    sdk.setLevel(logging.DEBUG)
    # DEBUG에서는 SDK가 요청 본문(사용자 질의 포함)을 덤프하는 줄을 만든다. 나중에 루트 로깅을 DEBUG로 켜도 그 줄이
    # 필터 없이 루트 핸들러로 새지 않도록, SDK 로그는 위의 필터 달린 핸들러로만 보낸다
    sdk.propagate = False


setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """서버가 시작될 때(yield 앞)와 끝날 때(yield 뒤) 한 번씩 실행된다. 여기서는 시작 때 미리 로드만 한다."""
    deps.warm_up()
    yield


app = FastAPI(title="StorySearcher API", version="0.1.0", lifespan=lifespan,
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
