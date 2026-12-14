"""API: 서버 시작 때 미리 로드(warm-up), 번역기 타임아웃 설정 (2026-12-14 첫 번역 27초 사례 대응). DB·외부 호출 없음."""
import logging
import types

import anthropic
import pytest
from fastapi.testclient import TestClient

from storysearcher.api import deps
from storysearcher.api.app import app
from storysearcher.evaluation import translate as TR
from storysearcher.search import service


# ── 번역기 클라이언트 설정 ──────────────────────────────────────────

def test_claude_translator_passes_timeout_and_retries_only_when_given(monkeypatch):
    seen = []

    class FakeClient:
        def __init__(self, **kw):
            seen.append(kw)

    monkeypatch.setattr("anthropic.Anthropic", FakeClient)
    monkeypatch.setattr("storysearcher.config.get_settings", lambda: types.SimpleNamespace(anthropic_api_key="k"))
    TR.claude_translator()                                    # 평가용: SDK 기본값 그대로
    TR.claude_translator(timeout=30.0, max_retries=0)         # 0도 "준 값"으로 전달돼야 한다
    assert seen[0] == {"api_key": "k"}
    assert seen[1] == {"api_key": "k", "timeout": 30.0, "max_retries": 0}


def test_api_translator_uses_short_timeout_and_one_retry(monkeypatch):
    calls = []
    monkeypatch.setattr(deps.TR, "claude_translator", lambda **kw: calls.append(kw) or (lambda t: "x"))
    deps._translator.cache_clear()
    try:
        deps._translator()
    finally:
        deps._translator.cache_clear()
    [kw] = calls
    t = kw["timeout"]
    assert isinstance(t, anthropic.Timeout) and t.connect == 5.0 and t.read == 30.0   # SDK 기본(응답 600초)보다 훨씬 짧다
    assert kw["max_retries"] == 1


def test_real_sdk_accepts_the_translator_settings(monkeypatch):
    """가짜 없이 진짜 SDK로 클라이언트를 만든다(네트워크 호출 없음).

    SDK가 httpx.Timeout 같은 타입을 거부해 TypeError가 나는 문제(2026-12-14)를 가짜 객체 테스트가 놓쳤기 때문에 둔다.
    """
    monkeypatch.setattr("storysearcher.config.get_settings", lambda: types.SimpleNamespace(anthropic_api_key="k"))
    deps._translator.cache_clear()
    try:
        assert callable(deps._translator())
    finally:
        deps._translator.cache_clear()


def test_httpx_timeout_is_rejected_by_this_sdk():
    """위 문제의 원인을 고정한다. 이 테스트가 깨지면 SDK가 바뀐 것이니 deps의 타임아웃 타입을 다시 확인한다."""
    import httpx
    with pytest.raises(TypeError):
        anthropic.Anthropic(api_key="k", timeout=httpx.Timeout(30.0))


# ── warm-up ─────────────────────────────────────────────────────────

def test_warm_up_builds_translator_and_token_counter_once(monkeypatch):
    built = []
    monkeypatch.setattr(deps, "_translator", lambda: built.append("translator"))
    monkeypatch.setattr(service, "token_counter", lambda: built.append("tokens"))
    deps.warm_up()
    assert built == ["translator", "tokens"]


def test_warm_up_swallows_failures_and_never_logs_error_text(monkeypatch, caplog):
    built = []

    def no_key():
        raise RuntimeError("ANTHROPIC_API_KEY=sk-ant-secret-777")   # 키가 섞인 오류라고 가정

    monkeypatch.setattr(deps, "_translator", no_key)
    monkeypatch.setattr(service, "token_counter", lambda: built.append("tokens"))
    with caplog.at_level(logging.INFO, logger="storysearcher.api.deps"):
        deps.warm_up()                                              # 예외가 밖으로 나오면 서버가 시작되지 않는다
    assert built == ["tokens"]                                      # 한쪽이 실패해도 나머지는 계속한다
    assert "warm-up 실패(번역기): RuntimeError" in caplog.text      # 종류만 남긴다
    assert "secret" not in caplog.text and "sk-ant" not in caplog.text


def test_lifespan_runs_warm_up_once_at_server_start(monkeypatch):
    calls = []
    monkeypatch.setattr(deps, "warm_up", lambda: calls.append(1))
    TestClient(app).get("/openapi.json")                            # with 없이 쓰면 lifespan이 돌지 않는다
    assert calls == []
    with TestClient(app):                                           # with로 서버 시작·종료를 흉내 낸다
        assert calls == [1]
    assert calls == [1]


# ── 느린 번역 로그 ──────────────────────────────────────────────────

def _search_korean(monkeypatch, caplog, threshold_ms):
    """DB 없이 service.search_text만 부른다: 가짜 세션 대신 검색·임베딩 함수를 가짜로 바꾼다."""
    monkeypatch.setattr(service, "SLOW_TRANSLATE_MS", threshold_ms)
    monkeypatch.setattr(service, "_check_index", lambda s, m: None)
    monkeypatch.setattr(service.vs, "search_by_vector", lambda *a, **k: [])
    with caplog.at_level(logging.WARNING, logger="storysearcher.search.service"):
        return service.search_text(None, "형사 이야기", embed_fn=lambda t: [[0.0] * 1536], k=3,
                                   translate_fn=lambda t: "detective story")


def test_slow_translation_is_logged(monkeypatch, caplog):
    out = _search_korean(monkeypatch, caplog, threshold_ms=-1)      # 무엇이든 "느림"
    assert out.translated_query == "detective story"
    assert "질의 번역이 느렸다" in caplog.text


def test_fast_translation_is_not_logged(monkeypatch, caplog):
    _search_korean(monkeypatch, caplog, threshold_ms=10**9)
    assert "질의 번역이 느렸다" not in caplog.text


# ── 앱 로그가 터미널에 보이는가 ─────────────────────────────────────

def test_setup_logging_shows_app_info_logs_once():
    from storysearcher.api import app as app_module
    lg = logging.getLogger("storysearcher")
    app_module.setup_logging()
    app_module.setup_logging()                                        # 여러 번 불러도 핸들러가 늘지 않는다
    mine = [h for h in lg.handlers if getattr(h, "_storysearcher", False)]
    assert len(mine) == 1
    assert lg.getEffectiveLevel() <= logging.INFO                     # INFO(warm-up 소요 시간 등)가 걸러지지 않는다
    assert logging.getLogger("storysearcher.api.deps").isEnabledFor(logging.INFO)


# ── Anthropic SDK 재시도 로그 ───────────────────────────────────────

def _record(msg, level=logging.INFO, args=(), exc=False):
    import sys
    exc_info = None
    if exc:
        try:
            raise TimeoutError("secret-detail")
        except TimeoutError:
            exc_info = sys.exc_info()
    return logging.LogRecord("anthropic._base_client", level, __file__, 1, msg, args, exc_info)


def test_sdk_retry_filter_passes_only_retry_lines_and_drops_tracebacks():
    from storysearcher.api.app import SdkRetryFilter
    f = SdkRetryFilter()
    assert f.filter(_record("Retrying request to %s in %f seconds", args=("/v1/messages", 0.4)))
    assert f.filter(_record("Retrying due to status code %i", logging.DEBUG, (529,)))
    assert f.filter(_record("something went wrong", logging.WARNING))              # 경고 이상은 가리지 않는다
    for noisy in ("Sending HTTP Request: %s %s", "request_id: %s", "Request options: %s", "Not retrying"):
        assert not f.filter(_record(noisy, logging.DEBUG, ("x",)))
    timeout = _record("Encountered httpx2.TimeoutException", logging.DEBUG, exc=True)
    assert f.filter(timeout) and timeout.exc_info is None and timeout.exc_text is None   # traceback은 버린다


def _sdk_log_during(handler_fn):
    """진짜 SDK에 가짜 전송 계층을 물려 재시도를 일으키고, 필터를 거친 SDK 로그를 문자열로 돌려준다(네트워크 호출 없음)."""
    import io
    import httpx2
    from storysearcher.api.app import SdkRetryFilter

    stream = io.StringIO()
    h = logging.StreamHandler(stream)
    h.setFormatter(logging.Formatter("%(levelname)s [%(name)s] %(message)s"))
    h.addFilter(SdkRetryFilter())
    sdk = logging.getLogger("anthropic")
    old_level = sdk.level
    sdk.addHandler(h)
    sdk.setLevel(logging.DEBUG)
    try:
        client = anthropic.Anthropic(api_key="sk-ant-test-key", max_retries=1,
                                     http_client=httpx2.Client(transport=httpx2.MockTransport(handler_fn)))
        with pytest.raises(anthropic.APIError):
            client.messages.create(model="claude-haiku-5-5", max_tokens=5, messages=[{"role": "user", "content": "hi"}])
    finally:
        sdk.removeHandler(h)
        sdk.setLevel(old_level)
    return stream.getvalue()


def test_real_sdk_logs_retry_and_status_code_without_request_details():
    """SDK가 바뀌어 로그 문구가 달라지면 이 테스트가 깨져서 필터를 다시 확인하게 한다."""
    import httpx2
    out = _sdk_log_during(lambda request: httpx2.Response(529, json={"type": "error", "error": {"type": "overloaded_error", "message": "x"}}))
    assert "Retrying request to /v1/messages in" in out
    assert "Retrying due to status code 529" in out
    assert "sk-ant-test-key" not in out and "Sending HTTP Request" not in out and "request_id" not in out


def test_real_sdk_logs_timeout_retry_without_traceback():
    import httpx2

    def slow(request):
        raise httpx2.ConnectTimeout("timed out", request=request)
    out = _sdk_log_during(slow)
    assert "Encountered httpx2.TimeoutException" in out and "Retrying request to /v1/messages in" in out
    assert "Traceback" not in out


def test_setup_logging_attaches_sdk_filter_without_importing_the_sdk_level_noise():
    from storysearcher.api import app as app_module
    app_module.setup_logging()
    app_module.setup_logging()
    sdk = logging.getLogger("anthropic")
    mine = [h for h in sdk.handlers if getattr(h, "_storysearcher_sdk", False)]
    assert len(mine) == 1 and any(isinstance(f, app_module.SdkRetryFilter) for f in mine[0].filters)
    assert sdk.level == logging.DEBUG                                  # 이유(DEBUG)가 만들어지도록. 출력은 필터가 제한한다
    assert sdk.propagate is False                                      # 요청 본문 덤프(DEBUG)가 루트 핸들러로 새지 않게


def test_sdk_request_body_never_reaches_root_handlers_even_at_debug():
    """루트 로깅이 DEBUG여도 SDK의 요청 본문(사용자 질의)이 루트 핸들러에 닿지 않는다."""
    import io
    import httpx2
    from storysearcher.api import app as app_module
    app_module.setup_logging()
    root_stream = io.StringIO()
    root_h = logging.StreamHandler(root_stream)
    root = logging.getLogger()
    old = root.level
    root.addHandler(root_h)
    root.setLevel(logging.DEBUG)
    try:
        client = anthropic.Anthropic(api_key="sk-ant-test-key", max_retries=0,
                                     http_client=httpx2.Client(transport=httpx2.MockTransport(lambda r: httpx2.Response(500, json={}))))
        with pytest.raises(anthropic.APIError):
            client.messages.create(model="claude-haiku-5-5", max_tokens=5,
                                   messages=[{"role": "user", "content": "PRIVATE-QUERY-TEXT"}])
    finally:
        root.removeHandler(root_h)
        root.setLevel(old)
    assert "PRIVATE-QUERY-TEXT" not in root_stream.getvalue() and "sk-ant-test-key" not in root_stream.getvalue()
