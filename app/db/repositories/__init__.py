"""Repositories: the only place that issues queries for each aggregate."""

from app.db.repositories.audit import AuditRepository
from app.db.repositories.findings import FindingRepository, SourceRepository
from app.db.repositories.investigations import (
    DeletionSummary,
    InvestigationRepository,
    TargetSpec,
)
from app.db.repositories.observations import ObservationRepository

__all__ = [
    "AuditRepository",
    "DeletionSummary",
    "FindingRepository",
    "InvestigationRepository",
    "ObservationRepository",
    "SourceRepository",
    "TargetSpec",
]
