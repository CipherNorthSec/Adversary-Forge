
"""Central authorization enforcement for RAVEN experiments."""

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, field_validator

from raven.scope.models import (
    Operation,
    ScopeDefinition,
    ScopeStatus,
)


class AuthorizationReason(str, Enum):
    """Machine-readable reasons for authorization decisions."""

    AUTHORIZED = "authorized"
    SCOPE_NOT_ACTIVE = "scope_not_active"
    SCOPE_NOT_YET_VALID = "scope_not_yet_valid"
    SCOPE_EXPIRED = "scope_expired"
    TARGET_NOT_AUTHORIZED = "target_not_authorized"
    OPERATION_NOT_AUTHORIZED = "operation_not_authorized"


class AuthorizationDecision(BaseModel):
    """Immutable record of a single authorization decision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    allowed: bool
    reason: AuthorizationReason
    scope_id: str
    target_id: str
    operation: Operation
    evaluated_at: datetime

    @field_validator("evaluated_at")
    @classmethod
    def require_timezone_aware_datetime(
        cls,
        value: datetime,
    ) -> datetime:
        """Require timezone-aware decision timestamps."""

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "Authorization decision timestamps must include a timezone."
            )

        return value


def authorize_operation(
    scope: ScopeDefinition,
    target_id: str,
    operation: Operation,
    requested_at: datetime | None = None,
) -> AuthorizationDecision:
    """
    Evaluate whether an operation is permitted by an experiment scope.

    This function makes an authorization decision only. It does not
    execute operations or interact with laboratory resources.
    """

    evaluated_at = requested_at or datetime.now(timezone.utc)

    if evaluated_at.tzinfo is None or evaluated_at.utcoffset() is None:
        raise ValueError("Requested evaluation time must be timezone-aware.")

    evaluated_at = evaluated_at.astimezone(timezone.utc)

    def deny(reason: AuthorizationReason) -> AuthorizationDecision:
        return AuthorizationDecision(
            allowed=False,
            reason=reason,
            scope_id=scope.scope_id,
            target_id=target_id,
            operation=operation,
            evaluated_at=evaluated_at,
        )

    if scope.status != ScopeStatus.ACTIVE:
        return deny(AuthorizationReason.SCOPE_NOT_ACTIVE)

    if evaluated_at < scope.valid_from:
        return deny(AuthorizationReason.SCOPE_NOT_YET_VALID)

    if evaluated_at >= scope.expires_at:
        return deny(AuthorizationReason.SCOPE_EXPIRED)

    target = next(
        (
            authorized_target
            for authorized_target in scope.authorized_targets
            if authorized_target.target_id == target_id
        ),
        None,
    )

    if target is None:
        return deny(AuthorizationReason.TARGET_NOT_AUTHORIZED)

    if operation not in scope.permitted_operations:
        return deny(AuthorizationReason.OPERATION_NOT_AUTHORIZED)

    if operation not in target.permitted_operations:
        return deny(AuthorizationReason.OPERATION_NOT_AUTHORIZED)

    return AuthorizationDecision(
        allowed=True,
        reason=AuthorizationReason.AUTHORIZED,
        scope_id=scope.scope_id,
        target_id=target_id,
        operation=operation,
        evaluated_at=evaluated_at,
    )
