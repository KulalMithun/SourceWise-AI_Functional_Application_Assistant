"""Add impact_analyses table for persistent impact analysis threads.

Revision ID: 0004_impact_analyses
Revises: 0003_multi_provider_llm
Create Date: 2026-12-16 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_impact_analyses"
down_revision: str | None = "0003_multi_provider_llm"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "impact_analyses" not in inspector.get_table_names():
        op.create_table(
            "impact_analyses",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "project_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("projects.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("title", sa.String(length=256), nullable=False),
            sa.Column("proposed_change", sa.Text(), nullable=False),
            sa.Column("indicative_complexity", sa.String(length=32), nullable=False),
            sa.Column("complexity_score", sa.Integer(), nullable=False),
            sa.Column("result_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_impact_analyses_project_id", "impact_analyses", ["project_id"])
        op.create_index("ix_impact_analyses_user_id", "impact_analyses", ["user_id"])
        op.create_index(
            "ix_impact_analyses_project_user_created",
            "impact_analyses",
            ["project_id", "user_id", "created_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "impact_analyses" in inspector.get_table_names():
        op.drop_index("ix_impact_analyses_project_user_created", table_name="impact_analyses")
        op.drop_index("ix_impact_analyses_user_id", table_name="impact_analyses")
        op.drop_index("ix_impact_analyses_project_id", table_name="impact_analyses")
        op.drop_table("impact_analyses")
