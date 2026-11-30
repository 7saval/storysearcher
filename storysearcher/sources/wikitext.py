"""Wikipedia 텍스트 파싱 함수 (순수 함수, 네트워크 없음).

poc/collect_wiki.py(Phase 0)에서 검증한 로직을 동작 그대로 옮겼다. 정규식을 바꾸면 Phase 0 지표와 달라지므로 주의.
"""
import re

# Phase 0 지표 정의 (DATA_SOURCE_POC.md §2, D-026)
PLOT_NAMES = {"plot", "plot summary", "synopsis", "summary", "premise", "story", "storyline", "overview", "plot synopsis"}
BROAD_NAMES = PLOT_NAMES | {"series overview", "episodes", "season summaries", "seasons", "plot overview"}


def split_sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    """TextExtracts 평문을 '== 제목 ==' (2단계) 기준으로 나눈다. 반환: (도입부, [(섹션 이름, 본문)])."""
    parts = re.split(r"^==\s*([^=].*?)\s*==\s*$", text, flags=re.M)
    lead, secs = parts[0], []
    for i in range(1, len(parts), 2):
        secs.append((parts[i].strip(), parts[i + 1].strip()))
    return lead, secs


def narrative(text: str) -> tuple[str, list[str]]:
    """도입부를 빼고 줄거리 성격 섹션(BROAD_NAMES)만 이어 붙인다. 반환: (본문, 사용한 섹션 이름)."""
    _, secs = split_sections(text)
    used = [(n, b) for n, b in secs if n.lower() in BROAD_NAMES]
    body = "\n\n".join(b for _, b in used)  # Phase 0 extract_narrative와 동일(소제목 '===' 줄도 그대로 둠)
    return body, [n for n, _ in used]


def clean_wikitext(w: str) -> str:
    """위키 문법(각주, 템플릿, 링크, 태그, 굵게/기울임)을 걷어 내고 문장만 남긴다."""
    w = re.sub(r"<ref[^>/]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", " ", w, flags=re.S)
    for _ in range(3):  # 중첩 템플릿을 안쪽부터 제거
        w = re.sub(r"\{\{[^{}]*\}\}", " ", w)
    w = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", w)
    w = re.sub(r"<[^>]+>|'{2,}", " ", w)
    return re.sub(r"\s+", " ", w).strip()


def short_summaries(w: str) -> list[str]:
    """에피소드 표의 '| ShortSummary = …' 값들을 정제해 반환."""
    raw = re.findall(r"\|\s*ShortSummary\s*=(.*?)(?=\n\s*\|\s*\w+\s*=|\n\s*\}\})", w, flags=re.S)
    return [c for c in (clean_wikitext(x) for x in raw) if c]


def episode_links(w: str) -> list[str]:
    """회차 표가 다른 문서에 있을 때 따라갈 후보: {{:문서}} 전재, {{Main|…}}, [[List of … episodes]], [[… season N]]."""
    cands = re.findall(r"\{\{\s*:([^|}]+)", w)
    cands += [t for m in re.findall(r"\{\{\s*(?:Main|Main article|Further|See also)\s*\|([^}]+)\}\}", w, flags=re.I)
              for t in m.split("|") if "=" not in t]
    cands += re.findall(r"\[\[([^|\]#]*(?:episodes|[Ss]eason \d+|[Ss]eries \d+)[^|\]#]*)", w)
    seen, out = set(), []
    for t in (re.sub(r"\s+", " ", c.split("#")[0]).strip() for c in cands):  # 앵커 제거
        if t and t not in seen and re.search(r"episodes|season \d+|series \d+", t, re.I):
            seen.add(t)
            out.append(t)
    return out


def show_base(title: str) -> str:
    """'Signal (South Korean TV series)' → 'signal'. 다른 작품 문서로 새지 않게 링크를 거르는 기준."""
    return re.sub(r"\s*\(.*?\)\s*$", "", title).lower()
