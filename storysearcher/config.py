"""설정값. 루트 .env와 환경 변수에서 읽는다(pydantic-settings).

비밀값(API 키)은 코드·로그에 출력하지 않는다. DB 접속 정보는 docker-compose.yml과 같은 기본값을 쓴다.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent  # 저장소 루트 (storysearcher/의 부모)


class Settings(BaseSettings):
    # .env에 다른 키(OPENAI_API_KEY 등)가 있어도 오류를 내지 않도록 extra="ignore"
    # poc/.env(WIKI_CONTACT)도 읽는다. 같은 키가 있으면 뒤의 루트 .env가 우선
    model_config = SettingsConfigDict(env_file=(ROOT / "poc" / ".env", ROOT / ".env"),
                                      env_file_encoding="utf-8", extra="ignore")

    # 빈 값("POSTGRES_USER=")이면 기본값을 쓰도록 str | None 대신 or 처리는 database_url에서 한다
    postgres_user: str = ""
    postgres_password: str = ""
    postgres_db: str = ""
    postgres_host: str = "127.0.0.1"
    postgres_port: str = ""

    # 외부 요청 User-Agent에 넣을 연락처 (Wikimedia 정책). Phase 0의 poc/.env와 같은 값
    wiki_contact: str = ""

    # Phase 2 임베딩 API 키 (루트 .env의 OPENAI_API_KEY). 값은 코드·로그에 출력하지 않는다
    openai_api_key: str = ""

    # Phase 2 질의 번역 실험(Q-207 실험 A) LLM 키 (루트 .env의 ANTHROPIC_API_KEY). 값은 코드·로그에 출력하지 않는다
    anthropic_api_key: str = ""

    # 검색 API(우리 서버) 출입 키. 외부 서비스 키가 아니라 직접 정하는 비밀번호다(루트 .env의 SEARCH_API_KEY).
    # 비어 있으면 보호된 경로를 모두 거부한다(fail-closed). 값은 코드·로그에 출력하지 않는다
    search_api_key: str = ""

    @property
    def user_agent(self) -> str:
        if not self.wiki_contact:
            raise RuntimeError("WIKI_CONTACT가 없습니다. poc/.env 또는 루트 .env에 연락처 URL을 넣으세요")
        return f"StorySearcher/0.1 ({self.wiki_contact}) httpx"

    @property
    def data_dir(self) -> Path:
        """원본 응답 캐시 폴더(git 제외)."""
        d = ROOT / "data"
        d.mkdir(exist_ok=True)
        return d

    @property
    def database_url(self) -> str:
        user = self.postgres_user or "storysearcher"
        pw = self.postgres_password or "storysearcher"
        db = self.postgres_db or "storysearcher"
        port = self.postgres_port or "5432"
        # psycopg(3) 드라이버를 쓰는 SQLAlchemy URL
        return f"postgresql+psycopg://{user}:{pw}@{self.postgres_host}:{port}/{db}"


@lru_cache  # 한 번 읽은 설정을 재사용
def get_settings() -> Settings:
    return Settings()
