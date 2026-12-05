"""Repositories: the only place that issues queries for each aggregate."""

from app.db.repositories.findings import FindingRepository, SourceRepository
from app.db.repositories.investigations import InvestigationRepository, TargetSpec

__all__ = ["FindingRepository", "SourceRepository", "InvestigationRepository", "TargetSpec"]
