
"""Data models for RAVEN's authorization and scope system."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ResourceType(str, Enum):
    """Supported controlled laboratory resource types."""

    LOCAL_SERVICE = "local_service"
    CONTAINER = "container"
    VIRTUAL_MACHINE = "virtual_machine"
    SYNTHETIC_RESOURCE = "synthetic_resource"


class Operation(str, Enum):
    """Operations that RAVEN can authorize."""

    OBSERVE = "observe"
    INVENTORY = "inventory"
    SIMULATE = "simulate"
    MODIFY_SYNTHETIC_RESOURCE = "modify_synthetic_resource"


class ScopeStatus(str, Enum):
    """Authorization status of a scope."""

    ACTIVE = "active"
    SUSPENDED = "suspended"
    REVOKED = "revoked"


class ExecutionLimits(BaseModel):
    """Safety limits assigned to an experiment."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_duration_seconds: int = Field(default=300, ge=1, le=3600)
    max_operations: int = Field(default=100, ge=1, le=10000)
    max_concurrency: int = Field(default=1, ge=1, le=10)


class AuthorizedTarget(BaseModel):
    """A laboratory resource explicitly approved for an experiment."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    target_id: str = Field(min_length=1, max_length=100)
    resource_type: ResourceType
    identifier: str = Field(min_length=1, max_length=255)
    environment: str = Field(min_length=1, max_length=100)
    permitted_operations: tuple[Operation, ...] = Field(min_length=1)


class ScopeDefinition(BaseModel):
    """Authorization boundary for a single experiment."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    scope_id: str = Field(min_length=1, max_length=100)
    experiment_id: str = Field(min_length=1, max_length=100)

    authorized_targets: tuple[AuthorizedTarget, ...] = Field(min_length=1)
    permitted_operations: tuple[Operation, ...] = Field(min_length=1)

    limits: ExecutionLimits = Field(default_factory=ExecutionLimits)

    valid_from: datetime
    expires_at: datetime

    status: ScopeStatus = ScopeStatus.ACTIVE

    @field_validator("valid_from", "expires_at")
    @classmethod
    def require_timezone_aware_datetime(cls, value: datetime) -> datetime:
        """Reject timestamps without timezone information."""

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Authorization timestamps must include a timezone.")

        return value

    @model_validator(mode="after")
    def validate_scope_integrity(self) -> "ScopeDefinition":
        """Validate target uniqueness and operation permissions."""

        if self.expires_at <= self.valid_from:
            raise ValueError("Scope expiration must be later than its start time.")

        target_ids = [target.target_id for target in self.authorized_targets]

        if len(target_ids) != len(set(target_ids)):
            raise ValueError("Target identifiers must be unique within a scope.")

        scope_operations = set(self.permitted_operations)

        for target in self.authorized_targets:
            if not set(target.permitted_operations).issubset(scope_operations):
                raise ValueError(
                    f"Target '{target.target_id}' permits an operation "
                    "not authorized by the overall scope."
                )

        return self
