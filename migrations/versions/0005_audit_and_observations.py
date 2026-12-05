"""Add the audit log, the canonical observation and the change history.

Revision ID: 0005_audit_and_observations
Revises: 0004_investigation_selected_sources

Phase 3.3 adds three tables and one nullable column, and no existing row changes
meaning:

* ``audit_log`` - one append-only entry per investigative action. Its
  ``investigation_id`` is deliberately not a foreign key, because the log has to
  outlive the investigation it describes; a deletion redacts the content and
  leaves the tombstone.
* ``finding_observations`` - the canonical answer for one (source, identifier)
  pair, shared by every run that checked it. Unique on the pair, which is what
  stops two investigations storing two different answers for the same handle.
* ``finding_changes`` - every difference between two observations of the same
  pair, with both sides kept. Nothing is overwritten.
* ``findings.observation_id`` - a nullable link from the per-investigation
  finding to the canonical observation. Rows written before this revision keep
  NULL until the next run records them, and nothing is backfilled: inventing a
  canonical observation for an old row would claim a check that was never
  compared.

The downgrade drops the column and the three tables, and refuses to run while
``audit_log`` holds rows: the log is the record of what the system did, and losing
it silently is worse than a failed rollback.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_audit_and_observations"
down_revision = "0004_investigation_selected_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the audit log, the canonical observations and the change history."""
    op.create_table(
        "finding_observations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("target_kind", sa.String(length=16), nullable=False),
        sa.Column("target_value", sa.String(length=254), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("verification_status", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("evidence_summary", sa.Text(), nullable=True),
        sa.Column("public_url", sa.String(length=512), nullable=True),
        sa.Column("first_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observation_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"], ["sources.id"], name="fk_finding_observations_source_id_sources",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_finding_observations"),
        sa.UniqueConstraint(
            "source_id", "target_kind", "target_value",
            name="uq_finding_observations_source_target",
        ),
    )
    op.create_index(
        "ix_finding_observations_source_id", "finding_observations", ["source_id"]
    )
    op.create_index(
        "ix_finding_observations_target", "finding_observations", ["target_value", "target_kind"]
    )

    op.create_table(
        "finding_changes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("observation_id", sa.Integer(), nullable=False),
        sa.Column("investigation_id", sa.String(length=32), nullable=True),
        sa.Column("previous_state", sa.String(length=16), nullable=False),
        sa.Column("previous_verification_status", sa.String(length=16), nullable=False),
        sa.Column("previous_confidence", sa.Float(), nullable=True),
        sa.Column("previous_evidence_summary", sa.Text(), nullable=True),
        sa.Column("previous_public_url", sa.String(length=512), nullable=True),
        sa.Column("previous_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("new_state", sa.String(length=16), nullable=False),
        sa.Column("new_verification_status", sa.String(length=16), nullable=False),
        sa.Column("new_confidence", sa.Float(), nullable=True),
        sa.Column("new_evidence_summary", sa.Text(), nullable=True),
        sa.Column("new_public_url", sa.String(length=512), nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["observation_id"], ["finding_observations.id"],
            name="fk_finding_changes_observation_id_finding_observations",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_finding_changes"),
    )
    op.create_index(
        "ix_finding_changes_observation_id", "finding_changes", ["observation_id"]
    )
    op.create_index(
        "ix_finding_changes_observation", "finding_changes", ["observation_id", "detected_at"]
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("investigation_id", sa.String(length=32), nullable=True),
        sa.Column("action", sa.String(length=48), nullable=False),
        sa.Column("actor", sa.String(length=32), nullable=False, server_default="system"),
        sa.Column("subject", sa.String(length=254), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.Column("redacted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("redacted_reason", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_audit_log"),
    )
    op.create_index("ix_audit_log_investigation_id", "audit_log", ["investigation_id"])
    op.create_index("ix_audit_log_action", "audit_log", ["action"])
    op.create_index(
        "ix_audit_log_investigation_created", "audit_log", ["investigation_id", "created_at"]
    )

    with op.batch_alter_table("findings") as batch:
        batch.add_column(sa.Column("observation_id", sa.Integer(), nullable=True))
        batch.create_index("ix_findings_observation_id", ["observation_id"])
        batch.create_foreign_key(
            "fk_findings_observation_id_finding_observations",
            "finding_observations",
            ["observation_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    """Drop the column and the three tables added by this revision.

    A downgrade is destructive by nature, but it must not quietly destroy the
    audit log: the log is the record of what the system did, and the rows a
    redaction left behind are the only evidence that a deleted investigation was
    ever investigated. If the log has rows, this refuses and says why. Empty the
    log deliberately - and on the record - before rolling back.
    """
    rows = int(
        op.get_bind().execute(sa.text("SELECT COUNT(*) FROM audit_log")).scalar() or 0
    )
    if rows:
        raise RuntimeError(
            f"refusing to downgrade {revision!r}: audit_log holds {rows} row(s). "
            "This downgrade drops the audit log, including the tombstones that record "
            "deleted investigations. Export or accept the loss deliberately (DELETE FROM "
            "audit_log) before rolling back."
        )
    with op.batch_alter_table("findings") as batch:
        batch.drop_constraint("fk_findings_observation_id_finding_observations", type_="foreignkey")
        batch.drop_index("ix_findings_observation_id")
        batch.drop_column("observation_id")
    op.drop_index("ix_audit_log_investigation_created", table_name="audit_log")
    op.drop_index("ix_audit_log_action", table_name="audit_log")
    op.drop_index("ix_audit_log_investigation_id", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_index("ix_finding_changes_observation", table_name="finding_changes")
    op.drop_index("ix_finding_changes_observation_id", table_name="finding_changes")
    op.drop_table("finding_changes")
    op.drop_index("ix_finding_observations_target", table_name="finding_observations")
    op.drop_index("ix_finding_observations_source_id", table_name="finding_observations")
    op.drop_table("finding_observations")
