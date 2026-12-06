"""The schema revision this code expects - generated, do not edit.

Written by ``scripts/write_schema_head.py`` from the migration chain in
``migrations/``. Keeping it generated is what lets the application verify the
database revision at startup without importing Alembic.
"""

from __future__ import annotations

SCHEMA_HEAD = "0012_catalog_refresh_attempts"

#: Every revision in the chain, oldest first.
KNOWN_REVISIONS: tuple[str, ...] = ("72b110d04877", "0002_findings_confidence_range", "0003_engine_tasks", "0004_investigation_selected_sources", "0005_audit_and_observations", "0006_audit_guard_and_change_provenance", "0007_audit_guard_upgrade", "0008_investigation_operator", "0009_investigation_consent", "0010_audit_guard_jsonb", "0011_selfcheck_results", "0012_catalog_refresh_attempts")
