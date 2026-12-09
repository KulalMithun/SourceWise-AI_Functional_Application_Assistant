"""Add multi-provider LLM config, provenance columns, and variable pgvector dimensions.

Revision ID: 0003_multi_provider_llm
Revises: 0002_password_reset_tokens
Create Date: 2026-12-09 00:00:00.000000
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0003_multi_provider_llm"
down_revision: str | None = "0002_password_reset_tokens"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _add_column_if_missing(
    inspector: sa.Inspector,
    table_name: str,
    column: sa.Column[Any],
) -> None:
    existing = {col["name"] for col in inspector.get_columns(table_name)}
    if column.name not in existing:
        op.add_column(table_name, column)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    _add_column_if_missing(
        inspector, "projects", sa.Column("embedding_provider", sa.String(length=48), nullable=True)
    )
    _add_column_if_missing(
        inspector, "projects", sa.Column("embedding_model", sa.String(length=128), nullable=True)
    )
    _add_column_if_missing(
        inspector, "projects", sa.Column("embedding_dimensions", sa.Integer(), nullable=True)
    )

    _add_column_if_missing(
        inspector, "ingestion_runs", sa.Column("llm_provider", sa.String(length=48), nullable=True)
    )
    _add_column_if_missing(
        inspector, "ingestion_runs", sa.Column("llm_model", sa.String(length=128), nullable=True)
    )
    _add_column_if_missing(
        inspector,
        "ingestion_runs",
        sa.Column("embedding_provider", sa.String(length=48), nullable=True),
    )
    _add_column_if_missing(
        inspector,
        "ingestion_runs",
        sa.Column("embedding_model", sa.String(length=128), nullable=True),
    )

    _add_column_if_missing(
        inspector, "messages", sa.Column("llm_provider", sa.String(length=48), nullable=True)
    )
    _add_column_if_missing(
        inspector, "messages", sa.Column("llm_model", sa.String(length=128), nullable=True)
    )

    _add_column_if_missing(
        inspector,
        "generated_documents",
        sa.Column("llm_provider", sa.String(length=48), nullable=True),
    )
    _add_column_if_missing(
        inspector,
        "generated_documents",
        sa.Column("llm_model", sa.String(length=128), nullable=True),
    )

    if "llm_provider_configs" not in inspector.get_table_names():
        op.create_table(
            "llm_provider_configs",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "organization_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("organizations.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "project_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("projects.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("preset", sa.String(length=48), nullable=False),
            sa.Column("base_url", sa.String(length=512), nullable=True),
            sa.Column("encrypted_api_key", sa.Text(), nullable=True),
            sa.Column("api_key_last4", sa.String(length=16), nullable=True),
            sa.Column("bulk_model", sa.String(length=160), nullable=False),
            sa.Column("answer_model", sa.String(length=160), nullable=False),
            sa.Column(
                "embedding_provider",
                sa.String(length=48),
                nullable=False,
                server_default="local",
            ),
            sa.Column(
                "embedding_model",
                sa.String(length=160),
                nullable=False,
                server_default="local-code-384",
            ),
            sa.Column(
                "embedding_dimensions",
                sa.Integer(),
                nullable=False,
                server_default="384",
            ),
            sa.Column("embedding_base_url", sa.String(length=512), nullable=True),
            sa.Column("encrypted_embedding_api_key", sa.Text(), nullable=True),
            sa.Column("embedding_api_key_last4", sa.String(length=16), nullable=True),
            sa.Column("fallback_preset", sa.String(length=48), nullable=True),
            sa.Column("fallback_base_url", sa.String(length=512), nullable=True),
            sa.Column("fallback_encrypted_api_key", sa.Text(), nullable=True),
            sa.Column("fallback_api_key_last4", sa.String(length=16), nullable=True),
            sa.Column("fallback_model", sa.String(length=160), nullable=True),
            sa.Column("capabilities_json", sa.JSON(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_test_status", sa.String(length=32), nullable=True),
            sa.Column("last_test_latency_ms", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("llm_provider_configs")}
    if "ix_llm_provider_configs_project_id" not in existing_indexes:
        op.create_index(
            "ix_llm_provider_configs_project_id",
            "llm_provider_configs",
            ["project_id"],
            unique=False,
        )
    if "ix_llm_provider_configs_org_proj" not in existing_indexes:
        op.create_index(
            "ix_llm_provider_configs_org_proj",
            "llm_provider_configs",
            ["organization_id", "project_id"],
            unique=False,
        )

    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_chunks_embedding_hnsw")
        op.execute("ALTER TABLE chunks ALTER COLUMN embedding TYPE vector USING embedding::vector")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(1536) "
            "USING CASE WHEN vector_dims(embedding) = 1536 THEN embedding::vector(1536) ELSE NULL END"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_chunks_embedding_hnsw "
            "ON chunks USING hnsw (embedding vector_cosine_ops)"
        )

    op.drop_index("ix_llm_provider_configs_org_proj", table_name="llm_provider_configs")
    op.drop_index("ix_llm_provider_configs_project_id", table_name="llm_provider_configs")
    op.drop_table("llm_provider_configs")

    op.drop_column("generated_documents", "llm_model")
    op.drop_column("generated_documents", "llm_provider")
    op.drop_column("messages", "llm_model")
    op.drop_column("messages", "llm_provider")
    op.drop_column("ingestion_runs", "embedding_model")
    op.drop_column("ingestion_runs", "embedding_provider")
    op.drop_column("ingestion_runs", "llm_model")
    op.drop_column("ingestion_runs", "llm_provider")
    op.drop_column("projects", "embedding_dimensions")
    op.drop_column("projects", "embedding_model")
    op.drop_column("projects", "embedding_provider")
