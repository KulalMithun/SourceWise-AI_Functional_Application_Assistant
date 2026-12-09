"""Initial schema with pgvector, FTS GIN index, and multi-tenant project isolation.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-07 00:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
from app.db import models  # noqa: F401
from app.db.base import Base

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    Base.metadata.create_all(bind=bind)

    if bind.dialect.name == "postgresql":
        # chunks.embedding uses variable-dimension vector() so multi-provider models
        # (384d/768d/1536d/3072d) share one column; HNSW requires fixed dimensions.
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_chunks_search_tsv_gin "
            "ON chunks USING gin (search_tsv)"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_chunks_search_tsv_gin")
        op.execute("DROP INDEX IF EXISTS ix_chunks_embedding_hnsw")
    Base.metadata.drop_all(bind=bind)
