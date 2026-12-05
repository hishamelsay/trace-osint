"""Add the engine task table.

Revision ID: 0003_engine_tasks
Revises: 0002_findings_confidence_range

One row per (target, source) unit of engine work, so that a run's progress is
durable and a restart can tell what was attempted. The table is additive: no
existing investigation, target, source or finding row is touched, and the
downgrade drops only this table.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_engine_tasks"
down_revision = "0002_findings_confidence_range"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the engine task table and its indexes."""
    op.create_table(
        "engine_tasks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True, nullable=False),
        sa.Column("investigation_id", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("finding_state", sa.String(length=16), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["investigation_id"], ["investigations.id"], ondelete="CASCADE",
            name="fk_engine_tasks_investigation_id",
        ),
        sa.ForeignKeyConstraint(
            ["target_id"], ["targets.id"], ondelete="CASCADE",
            name="fk_engine_tasks_target_id",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["sources.id"], ondelete="CASCADE",
            name="fk_engine_tasks_source_id",
        ),
        sa.UniqueConstraint(
            "investigation_id", "target_id", "source_id",
            name="uq_engine_tasks_investigation_target_source",
        ),
    )
    op.create_index("ix_engine_tasks_investigation_id", "engine_tasks", ["investigation_id"])
    op.create_index("ix_engine_tasks_target_id", "engine_tasks", ["target_id"])
    op.create_index("ix_engine_tasks_source_id", "engine_tasks", ["source_id"])
    op.create_index("ix_engine_tasks_status", "engine_tasks", ["status"])
    op.create_index("ix_engine_tasks_investigation_status", "engine_tasks", ["investigation_id", "status"])


def downgrade() -> None:
    """Drop the engine task table."""
    op.drop_index("ix_engine_tasks_investigation_status", table_name="engine_tasks")
    op.drop_index("ix_engine_tasks_status", table_name="engine_tasks")
    op.drop_index("ix_engine_tasks_source_id", table_name="engine_tasks")
    op.drop_index("ix_engine_tasks_target_id", table_name="engine_tasks")
    op.drop_index("ix_engine_tasks_investigation_id", table_name="engine_tasks")
    op.drop_table("engine_tasks")
