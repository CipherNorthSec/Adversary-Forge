
"""Structured evidence records for RAVEN controlled experiments."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from raven.scope.engine import AuthorizationReason
from raven.scope.models import Operation


class EvidenceOutcome(str, Enum):
    """Outcome categories for experiment evidence."""

    AUTHORIZED = "authorized"
    DENIED = "denied"
    SIMULATED = "simulated"
    FAILED = "failed"


class EvidenceRecord(BaseModel):
    """Immutable record of one experiment operation and its outcome."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1, max_length=128)
    experiment_id: str = Field(min_length=1, max_length=128)
    scope_id: str = Field(min_length=1, max_length=128)
    target_id: str = Field(min_length=1, max_length=128)

    operation: Operation
    outcome: EvidenceOutcome

    authorization_reason: AuthorizationReason
    recorded_at: datetime

    observation_id: str | None = None
    details: str = Field(min_length=1, max_length=2000)
    attributes: dict[str, str] = Field(default_factory=dict)

    @field_validator("recorded_at")
    @classmethod
    def require_timezone_aware_recorded_at(
        cls,
        value: datetime,
    ) -> datetime:
        """Require timezone-aware evidence timestamps."""

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Evidence timestamp must be timezone-aware.")

        return value
