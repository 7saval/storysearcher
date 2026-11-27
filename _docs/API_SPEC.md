# API_SPEC

> ✅ D-023: 3개월 MVP의 최소 API. 🔍 필드 세부는 Phase 2 구현 시 확정. 인증은 개인 키 1개 수준(`X-API-Key`), 사용자 계정 없음.
> FastAPI + Pydantic. 자동 문서(Swagger)로 검증한다 (D-006).

## 엔드포인트
| 메서드 | 경로 | 설명 | Phase |
|---|---|---|---|
| GET | `/health` | 상태 확인 | 2 |
| POST | `/search` | 자연어 검색 | 2 (Hybrid/Rerank는 3, 설명은 4) |
| GET | `/contents/{id}/similar` | 작품 기반 유사 검색 | 2 |
| GET | `/contents/{id}` | 작품 상세 | 2 |

## POST /search (초안)
요청: `{ "query": str, "types": ["movie","series","book"]?, "k": int=10, "strategy": "baseline"|"hybrid"|"hybrid_rerank", "explain": bool=false }`
응답: `{ "session_id": str, "results": [{ "content_id", "title", "type", "year", "score", "stage_scores", "sources": [{name, url, license}], "explanation"?: {similarities[], differences[], citations[]} }] }`

## GET /contents/{id}/similar (초안)
쿼리: `k`, `types`, `strategy`. 응답 형식은 `/search`와 동일. 유사 기준 축 선택(`aspect`)은 서사 축 확정 후 🔍.

## 공통 규칙
- 모든 요청은 `search_sessions`/`search_results`에 기록(전략, 모델·프롬프트 버전, 지연, 토큰, 비용). (D-023)
- 오류 형식과 속도 제한은 Phase 2에서 정의 🔍.
- 응답의 `sources`에 소스·라이선스 표기를 포함 (D-004/005).
