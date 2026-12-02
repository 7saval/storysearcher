"""평가 질의셋 로더 (D-008, D-037). _docs/eval/queries_v1.md의 표를 읽는다. 파일은 읽기만 한다.

  - A표 작품 기반 W01~W30: | ID | 유형 | 제목 | 메모 |
  - B표 자연어   N01~N20: | ID | 언어 | 질의 | 제외 | 짝 | 메모 |

작품 질의는 **유형+제목**으로 코퍼스 작품 1편을 특정한다. 같은 제목의 영화와 소설이 있기 때문이다
(W24·W25·W29). 1편으로 특정하지 못하면 실행을 멈춘다(질의셋을 고칠 수 없으므로 조용히 넘어가면 안 된다).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from pathlib import Path

from sqlalchemy import select

from storysearcher.db import Content

DEFAULT_PATH = Path("_docs/eval/queries_v1.md")
TYPE_KO = {"영화": "movie", "드라마": "series", "소설": "book"}
_ROW = re.compile(r"^\|\s*([WN]\d{2})\s*\|(.*)\|\s*$")


@dataclass(frozen=True)
class EvalQuery:
    id: str                       # W01, N01
    kind: str                     # work(작품 기반) / text(자연어)
    text: str                     # 작품 질의는 제목, 자연어 질의는 문장
    work_type: str | None = None  # movie/series/book (작품 질의)
    lang: str | None = None       # 한국어/영어 (자연어 질의)
    exclusion: bool = False       # 제외 조건 질의인가 (자연어)
    pair: str | None = None       # 같은 뜻의 다른 언어 질의 ID
    content_id: int | None = None  # 작품 질의를 코퍼스에서 특정한 id (resolve 후)


def file_sha256(path: Path = DEFAULT_PATH) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse(md: str) -> list[EvalQuery]:
    """표에서 W·N 행만 읽는다(설명용 '예1' 같은 행은 건너뛴다)."""
    out: list[EvalQuery] = []
    for line in md.splitlines():
        m = _ROW.match(line.strip())
        if not m:
            continue
        qid, cells = m.group(1), [c.strip() for c in m.group(2).split("|")]
        if qid.startswith("W"):
            type_ko, title = cells[0], cells[1]
            if type_ko not in TYPE_KO or not title:
                raise ValueError(f"{qid}: 유형 또는 제목을 읽지 못했다: {cells[:2]}")
            out.append(EvalQuery(qid, "work", title, work_type=TYPE_KO[type_ko]))
        else:
            lang, text, excl, pair = cells[0], cells[1], cells[2], cells[3]
            if not text:
                raise ValueError(f"{qid}: 질의 문장이 비어 있다")
            out.append(EvalQuery(qid, "text", text, lang=lang, exclusion=excl.upper() == "O", pair=pair or None))
    ids = [q.id for q in out]
    if len(ids) != len(set(ids)):
        raise ValueError("질의 ID가 중복된다")
    return out


def load(path: Path = DEFAULT_PATH) -> list[EvalQuery]:
    return parse(path.read_text(encoding="utf-8"))


def resolve(session, queries: list[EvalQuery]) -> list[EvalQuery]:
    """작품 질의마다 코퍼스(in_corpus) 작품 id를 유형+제목으로 찾아 채운다."""
    out = []
    for q in queries:
        if q.kind != "work":
            out.append(q)
            continue
        found = session.scalars(select(Content.id).where(Content.in_corpus, Content.type == q.work_type,
                                                         Content.title == q.text)).all()
        if len(found) != 1:
            raise LookupError(f"{q.id} [{q.work_type}] '{q.text}'을 코퍼스에서 1편으로 특정하지 못했다: {found}")
        out.append(replace(q, content_id=found[0]))
    return out
