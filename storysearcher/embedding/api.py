"""[직접 작성] 임베딩 API 호출 (LEARNING_PLAN §1, D-016·D-033 적용 대상 아님).

이 파일의 함수 본문은 사용자가 작성한다. Claude는 이름·입력·출력(계약)과 테스트만 정했다.
일괄 실행(embed 명령)·재시도·DB 저장·비용 기록은 Claude가 만드는 쪽에서 이 함수를 불러 처리한다.

테스트: STORYSEARCHER_LIVE=1 uv run pytest tests/test_embedding_api.py
  (실제 OpenAI API를 부른다. 짧은 문장 몇 개라 비용은 1센트 미만)
"""
import httpx

from storysearcher.config import get_settings


DEFAULT_MODEL = "text-embedding-3-small"
DIMENSIONS = {"text-embedding-3-small": 1536}


def embed_texts(texts: list[str], model: str = DEFAULT_MODEL) -> list[list[float]]:
    """글 목록을 임베딩 벡터 목록으로 바꾼다. 한 번 호출 = API 요청 1번.

    계약
      - 입력: 비어 있지 않은 글 1~64개. 각 글은 입력 한도(8,192토큰) 이하로 이미 잘려 있다.
      - 출력: 입력과 **같은 순서**, 같은 개수의 벡터. 각 벡터의 길이는 DIMENSIONS[model](1536).
      - API 키: get_settings().openai_api_key. 키 값을 print하거나 예외 메시지에 넣지 않는다.
      - 실패(네트워크 오류, 4xx/5xx)는 예외를 그대로 올린다. 재시도는 호출하는 쪽이 한다.

    힌트는 시작할 때 Claude에게 요청한다(어떤 주소로, 어떤 형식으로 보내고, 응답에서 무엇을 꺼내는지).
    """
    # 1. API 키 꺼내기 (get_settings().openai_api_key) — 절대 print하지 않는다
    api_key = get_settings().openai_api_key
    # 2. httpx.post로 요청 보내기: 주소, 헤더(Authorization), 본문(model, input), timeout
    res = httpx.post(
        "https://api.openai.com/v1/embeddings",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": model,
            "input": texts,
        },
        timeout=60,
    )
    # 3. 실패면 예외 올리기 (상태 코드가 200이 아니면)
    res.raise_for_status()
    # 4. 응답을 dict로 바꾸고, "data" 목록 꺼내기
    body = res.json()
    items = body["data"]
    # 5. data를 index 기준으로 정렬
    items.sort(key=lambda item: item["index"])
    # 6. 각 항목의 "embedding"만 모아 list로 return
    embeddings = [i["embedding"] for i in items]
    return embeddings

