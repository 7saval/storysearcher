"""hnsw index on work vectors (text-embedding-3-small)

Revision ID: 577d1be9650c
Revises: 588af5267086
Create Date: 2026-12-09

D-051: 학습·측정용 HNSW 인덱스. 서비스 기본값은 정확 검색이고, 검색 코드의 exact 모드는 인덱스 스캔을 끈다
(storysearcher/search/vector.py index_mode). 부분 인덱스라 이 모델의 작품 단위 벡터에만 걸린다.
조각 벡터(chunk)와 bge-m3 벡터에는 걸지 않는다. 설정은 pgvector 기본값(m=16, ef_construction=64)으로
12-07 측정(_docs/eval/runs/index_benchmark.md)과 같다.
"""
from typing import Sequence, Union

from alembic import op

revision: str = '577d1be9650c'
down_revision: Union[str, Sequence[str], None] = '588af5267086'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX_NAME = "ix_content_embeddings_hnsw_te3s_work"


def upgrade() -> None:
    op.execute(f"""
        CREATE INDEX {INDEX_NAME} ON content_embeddings
        USING hnsw ((embedding::vector(1536)) vector_cosine_ops) WITH (m = 16, ef_construction = 64)
        WHERE model = 'text-embedding-3-small' AND target_kind = 'work'
    """)


def downgrade() -> None:
    op.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")
