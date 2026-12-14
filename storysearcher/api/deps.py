"""API 공통 의존성(Depends). 라우트 함수가 실행되기 전에 FastAPI가 먼저 부르는 함수들.

PD 비유: 접수창구 앞의 출입증 확인. 업무 담당자(라우트 함수)는 출입증 검사를 직접 하지 않고,
"이 창구는 출입증 필요"라고만 적어 둔다(Depends).
"""
import secrets
from collections.abc import Iterator
from functools import lru_cache

from fastapi import Depends, HTTPException
from fastapi.security import APIKeyHeader
from sqlalchemy.orm import Session

from storysearcher.config import get_settings
from storysearcher.db import session_scope
from storysearcher.embedding import registry
from storysearcher.evaluation import translate as TR
from storysearcher.search import service

# auto_error=False: 헤더가 없을 때 FastAPI 기본 오류(403)가 아니라 아래에서 직접 401로 답한다.
# 이렇게 선언하면 Swagger(/docs)에 Authorize 버튼이 생겨 키를 한 번만 넣고 여러 경로를 시험할 수 있다
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(x_api_key: str | None = Depends(api_key_header)) -> None:
    """X-API-Key 헤더가 서버 설정(SEARCH_API_KEY)과 같은지 검사한다."""
    expected = get_settings().search_api_key
    if not expected:
        # 서버에 키가 없으면 모두 거부한다. 설정을 깜빡해도 무방비로 열리지 않게 하려는 것(fail-closed)
        raise HTTPException(status_code=503, detail="서버에 API 키가 설정되지 않았다")
    # compare_digest: 글자 비교 시간이 같아 "몇 글자까지 맞았나"를 시간 차이로 알아내는 공격을 막는다.
    # bytes로 바꿔 비교하면 한글 등 ASCII가 아닌 글자가 들어와도 오류가 나지 않는다
    if not x_api_key or not secrets.compare_digest(x_api_key.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="API 키가 없거나 올바르지 않다",
                            headers={"WWW-Authenticate": "ApiKey"})


def get_session() -> Iterator[Session]:
    """요청 1건에 DB 세션 1개를 빌려주고, 끝나면 닫는다(yield 이후가 정리 단계).

    테스트에서는 app.dependency_overrides[get_session]으로 다른 세션이나 가짜로 바꿀 수 있다.
    """
    with session_scope() as s:
        yield s


def get_embed_fn() -> service.EmbedFn:
    """질의 임베딩 함수. 테스트에서 가짜(외부 호출 없음)로 바꿀 수 있게 의존성으로 뺐다."""
    return registry.embed_fn(service.SERVICE_MODEL)


def get_count_tokens() -> service.CountTokens:
    """질의 토큰 수 세기(비용 추정용). 테스트에서 가짜로 바꿀 수 있게 의존성으로 뺐다."""
    return service.token_counter()


@lru_cache
def _translator() -> service.TranslateFn:
    """번역기를 처음 필요할 때 한 번만 만든다(Anthropic 클라이언트 생성). 영어 질의만 오면 만들지 않는다."""
    return TR.claude_translator()


@lru_cache(maxsize=256)
def _translate_cached(text: str) -> str:
    """같은 한국어 질의는 번역을 다시 부르지 않는다(비용 절약, 같은 질의가 같은 번역을 받는다).

    서버가 켜져 있는 동안만 유지되는 메모리 캐시다. 실패(예외)는 캐시되지 않아 다음 요청에서 다시 시도한다.
    """
    return _translator()(text)


def get_translate_fn() -> service.TranslateFn:
    """한국어 질의 번역 함수. 테스트에서 가짜(외부 호출 없음)로 바꿀 수 있게 의존성으로 뺐다."""
    return _translate_cached
