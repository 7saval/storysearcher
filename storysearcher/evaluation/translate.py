"""Q-207 실험 A: 한국어 자연어 질의를 영어로 번역한 뒤 임베딩한다 (H1 "질의 언어" 진단).

Claude 작성 부분(AI 보조). 흐름은 두 단계로 나눈다.
  1. eval-translate: 한국어 질의를 LLM(D-018: Claude Haiku 5.5)으로 번역해 JSON 파일로 저장한다.
     사람이 파일을 읽고 확인한 뒤에 실행에 쓴다. 번역 비용(API)과 평가 실행을 분리한다.
  2. eval-run --translations 파일: 그 파일의 번역문으로 질의 문장만 바꿔 평가를 실행한다.
     바꾸는 것은 한국어 자연어 질의의 문장 하나뿐이다. 모델·코퍼스·k·나머지 질의는 Baseline과 같다.

번역 파일은 실행 기록(evaluation_runs.params)에도 그대로 남겨 재현할 수 있게 한다.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from storysearcher.evaluation.queries import EvalQuery

DEFAULT_MODEL = "claude-haiku-5-5"   # D-018: 질의 분석 기본 모델
SOURCE_LANG = "한국어"
PROMPT_VERSION = "ko-en-v1"
SYSTEM_PROMPT = (
    "You translate search queries for a story search engine that finds movies, TV series and novels "
    "by plot and theme. Translate the Korean query into natural English that a native speaker would type "
    "as a search query. Keep the meaning exactly: keep every condition, including exclusions. "
    "Do not add genres, titles, or explanations that are not in the query. "
    "Reply with the English query only, on one line, without quotes."
)
DEFAULT_PATH = Path("_docs/eval/translations/ko_en_v1.json")

TranslateFn = Callable[[str], str]


def targets(queries: list[EvalQuery]) -> list[EvalQuery]:
    """번역 대상: 한국어 자연어 질의."""
    return [q for q in queries if q.kind == "text" and q.lang == SOURCE_LANG]


def prompt_sha256() -> str:
    return hashlib.sha256(f"{PROMPT_VERSION}\n{SYSTEM_PROMPT}".encode("utf-8")).hexdigest()


def claude_translator(model: str = DEFAULT_MODEL, *, timeout=None, max_retries: int | None = None) -> TranslateFn:
    """Claude로 질의 하나를 번역하는 함수를 만든다. 키는 get_settings().anthropic_api_key (출력하지 않는다).

    Haiku 5.5는 temperature 등 샘플링 값을 받지 않는다(기본값 외 400). 짧은 번역이라 effort는 low.
    SDK가 429·5xx·연결 오류를 자동 재시도한다(기본 2회, 응답 대기 600초).

    timeout, max_retries: 주면 SDK 기본값 대신 쓴다(검색 API가 사용자를 오래 기다리게 하지 않으려고 줄인다).
    주지 않으면 SDK 기본값 그대로라 평가용 eval-translate는 달라지지 않는다.
    """
    import anthropic

    from storysearcher.config import get_settings

    key = get_settings().anthropic_api_key
    if not key:
        raise RuntimeError("ANTHROPIC_API_KEY가 없습니다. 루트 .env에 넣으세요")
    opts = {k: v for k, v in (("timeout", timeout), ("max_retries", max_retries)) if v is not None}
    client = anthropic.Anthropic(api_key=key, **opts)

    def translate(text: str) -> str:
        resp = client.messages.create(
            model=model,
            max_tokens=2000,
            output_config={"effort": "low"},
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": text}],
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"번역 요청이 거절됐다: {text!r}")
        if resp.stop_reason == "max_tokens":
            raise RuntimeError(f"번역이 max_tokens에서 잘렸다: {text!r}")
        out = "".join(b.text for b in resp.content if b.type == "text").strip()
        if not out:
            raise RuntimeError(f"번역 결과가 비어 있다: {text!r}")
        return out

    return translate


def translate_queries(queries: list[EvalQuery], translate_fn: TranslateFn) -> dict[str, dict[str, str]]:
    """{질의 ID: {"source": 원문, "en": 번역문}}. 질의 하나당 요청 1번."""
    return {q.id: {"source": q.text, "en": translate_fn(q.text)} for q in targets(queries)}


def build_record(items: dict[str, dict[str, str]], model: str, query_set_sha256: str) -> dict:
    return {
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "prompt_sha256": prompt_sha256(),
        "system_prompt": SYSTEM_PROMPT,
        "query_set_sha256": query_set_sha256,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "items": items,
    }


def save(record: dict, path: Path = DEFAULT_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load(path: Path = DEFAULT_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def apply(queries: list[EvalQuery], record: dict) -> list[EvalQuery]:
    """한국어 자연어 질의의 문장만 번역문으로 바꾼 새 목록. 입력은 바꾸지 않는다.

    번역 파일의 원문이 지금 질의셋 문장과 다르면(질의셋이 바뀜) 멈춘다. 빠진 질의가 있어도 멈춘다.
    """
    items = record["items"]
    need = {q.id for q in targets(queries)}
    missing = need - items.keys()
    if missing:
        raise ValueError(f"번역 파일에 없는 한국어 질의: {sorted(missing)}")
    extra = items.keys() - need
    if extra:
        raise ValueError(f"번역 파일에만 있는 질의(질의셋과 불일치): {sorted(extra)}")
    out = []
    for q in queries:
        if q.id in need:
            it = items[q.id]
            if it["source"] != q.text:
                raise ValueError(f"{q.id}: 번역 파일의 원문이 질의셋과 다르다: {it['source']!r} ≠ {q.text!r}")
            if not it["en"].strip():
                raise ValueError(f"{q.id}: 번역문이 비어 있다")
            out.append(replace(q, text=it["en"].strip()))
        else:
            out.append(q)
    return out
