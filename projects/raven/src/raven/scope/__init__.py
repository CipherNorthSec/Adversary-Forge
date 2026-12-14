
"""RAVEN authorization and scope management package."""

from raven.scope.engine import (
    AuthorizationDecision,
    AuthorizationReason,
    authorize_operation,
)

from raven.scope.models import (
    AuthorizedTarget,
    ExecutionLimits,
    Operation,
    ResourceType,
    ScopeDefinition,
    ScopeStatus,
)

__all__ = [
    "AuthorizationDecision",
    "AuthorizationReason",
    "AuthorizedTarget",
    "ExecutionLimits",
    "Operation",
    "ResourceType",
    "ScopeDefinition",
    "ScopeStatus",
    "authorize_operation",
]
