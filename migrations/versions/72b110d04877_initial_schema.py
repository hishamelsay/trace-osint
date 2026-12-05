"""Initial schema: investigations, targets, sources and findings.

This is the Phase 1 baseline, generated with ``alembic revision --autogenerate``
from ``app.db.base.Base.metadata`` and then reviewed by hand. It creates exactly
the four tables the ORM models declare, with the same named constraints, so a
database built by ``alembic upgrade head`` and one built by
``Base.metadata.create_all`` are equivalent. ``tests/test_migrations.py`` asserts
that equivalence on every test run, which is what stops the two paths drifting.

Revision ID: 72b110d04877
Revises:
Create Date: 2026-12-05 01:34:23.584033+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "72b110d04877"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "investigations",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_investigations")),
    )
    op.create_index(
        op.f("ix_investigations_status"), "investigations", ["status"], unique=False
    )

    op.create_table(
        "sources",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("base_url", sa.String(length=255), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sources")),
        sa.UniqueConstraint("name", name=op.f("uq_sources_name")),
    )

    op.create_table(
        "targets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("investigation_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("value", sa.String(length=254), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            ["investigations.id"],
            name=op.f("fk_targets_investigation_id_investigations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_targets")),
        sa.UniqueConstraint(
            "investigation_id", "kind", "value", name="uq_targets_investigation_kind_value"
        ),
    )
    op.create_index(
        op.f("ix_targets_investigation_id"), "targets", ["investigation_id"], unique=False
    )
    op.create_index("ix_targets_value_kind", "targets", ["value", "kind"], unique=False)

    op.create_table(
        "findings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("investigation_id", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("verification_status", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("evidence_summary", sa.Text(), nullable=True),
        sa.Column("public_url", sa.String(length=512), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            ["investigations.id"],
            name=op.f("fk_findings_investigation_id_investigations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_findings_source_id_sources"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["target_id"],
            ["targets.id"],
            name=op.f("fk_findings_target_id_targets"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_findings")),
        sa.UniqueConstraint("target_id", "source_id", name="uq_findings_target_source"),
    )
    op.create_index(
        op.f("ix_findings_investigation_id"), "findings", ["investigation_id"], unique=False
    )
    op.create_index(
        "ix_findings_investigation_state", "findings", ["investigation_id", "state"], unique=False
    )
    op.create_index(op.f("ix_findings_source_id"), "findings", ["source_id"], unique=False)
    op.create_index(op.f("ix_findings_state"), "findings", ["state"], unique=False)
    op.create_index(op.f("ix_findings_target_id"), "findings", ["target_id"], unique=False)


def downgrade() -> None:
    """Drop everything this migration created, children first.

    This removes schema objects only. It does not touch a database file, and it
    is the documented way to undo the baseline: ``alembic downgrade base``.
    """
    op.drop_index(op.f("ix_findings_target_id"), table_name="findings")
    op.drop_index(op.f("ix_findings_state"), table_name="findings")
    op.drop_index(op.f("ix_findings_source_id"), table_name="findings")
    op.drop_index("ix_findings_investigation_state", table_name="findings")
    op.drop_index(op.f("ix_findings_investigation_id"), table_name="findings")
    op.drop_table("findings")

    op.drop_index("ix_targets_value_kind", table_name="targets")
    op.drop_index(op.f("ix_targets_investigation_id"), table_name="targets")
    op.drop_table("targets")

    op.drop_table("sources")

    op.drop_index(op.f("ix_investigations_status"), table_name="investigations")
    op.drop_table("investigations")
