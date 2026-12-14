
"""Tests for RAVEN's centralized scope authorization engine."""

from datetime import datetime, timedelta, timezone

import pytest

from raven.scope import (
    AuthorizationReason,
    AuthorizedTarget,
    Operation,
    ResourceType,
    ScopeDefinition,
    ScopeStatus,
    authorize_operation,
)


@pytest.fixture
def valid_scope() -> ScopeDefinition:
    now = datetime.now(timezone.utc)

    target = AuthorizedTarget(
        target_id="lab-web-01",
        resource_type=ResourceType.LOCAL_SERVICE,
        identifier="localhost:8080",
        environment="isolated-test-lab",
        permitted_operations=(
            Operation.OBSERVE,
            Operation.INVENTORY,
        ),
    )

    return ScopeDefinition(
        scope_id="scope-001",
        experiment_id="experiment-001",
        authorized_targets=(target,),
        permitted_operations=(
            Operation.OBSERVE,
            Operation.INVENTORY,
        ),
        valid_from=now - timedelta(minutes=5),
        expires_at=now + timedelta(hours=1),
    )


def test_authorized_operation_is_allowed(
    valid_scope: ScopeDefinition,
) -> None:
    decision = authorize_operation(
        scope=valid_scope,
        target_id="lab-web-01",
        operation=Operation.OBSERVE,
    )

    assert decision.allowed is True
    assert decision.reason == AuthorizationReason.AUTHORIZED


def test_unauthorized_target_is_denied(
    valid_scope: ScopeDefinition,
) -> None:
    decision = authorize_operation(
        scope=valid_scope,
        target_id="unregistered-target",
        operation=Operation.OBSERVE,
    )

    assert decision.allowed is False
    assert decision.reason == AuthorizationReason.TARGET_NOT_AUTHORIZED


def test_unauthorized_operation_is_denied(
    valid_scope: ScopeDefinition,
) -> None:
    decision = authorize_operation(
        scope=valid_scope,
        target_id="lab-web-01",
        operation=Operation.SIMULATE,
    )

    assert decision.allowed is False
    assert decision.reason == AuthorizationReason.OPERATION_NOT_AUTHORIZED


def test_suspended_scope_is_denied(
    valid_scope: ScopeDefinition,
) -> None:
    suspended_scope = valid_scope.model_copy(
        update={"status": ScopeStatus.SUSPENDED}
    )

    decision = authorize_operation(
        scope=suspended_scope,
        target_id="lab-web-01",
        operation=Operation.OBSERVE,
    )

    assert decision.allowed is False
    assert decision.reason == AuthorizationReason.SCOPE_NOT_ACTIVE


def test_revoked_scope_is_denied(
    valid_scope: ScopeDefinition,
) -> None:
    revoked_scope = valid_scope.model_copy(
        update={"status": ScopeStatus.REVOKED}
    )

    decision = authorize_operation(
        scope=revoked_scope,
        target_id="lab-web-01",
        operation=Operation.OBSERVE,
    )

    assert decision.allowed is False
    assert decision.reason == AuthorizationReason.SCOPE_NOT_ACTIVE


def test_scope_not_yet_valid_is_denied(
    valid_scope: ScopeDefinition,
) -> None:
    requested_at = valid_scope.valid_from - timedelta(seconds=1)

    decision = authorize_operation(
        scope=valid_scope,
        target_id="lab-web-01",
        operation=Operation.OBSERVE,
        requested_at=requested_at,
    )

    assert decision.allowed is False
    assert decision.reason == AuthorizationReason.SCOPE_NOT_YET_VALID


def test_expired_scope_is_denied(
    valid_scope: ScopeDefinition,
) -> None:
    requested_at = valid_scope.expires_at

    decision = authorize_operation(
        scope=valid_scope,
        target_id="lab-web-01",
        operation=Operation.OBSERVE,
        requested_at=requested_at,
    )

    assert decision.allowed is False
    assert decision.reason == AuthorizationReason.SCOPE_EXPIRED


def test_target_level_restriction_is_enforced() -> None:
    now = datetime.now(timezone.utc)

    target = AuthorizedTarget(
        target_id="lab-web-02",
        resource_type=ResourceType.LOCAL_SERVICE,
        identifier="localhost:9090",
        environment="isolated-test-lab",
        permitted_operations=(Operation.OBSERVE,),
    )

    scope = ScopeDefinition(
        scope_id="scope-002",
        experiment_id="experiment-002",
        authorized_targets=(target,),
        permitted_operations=(
            Operation.OBSERVE,
            Operation.INVENTORY,
        ),
        valid_from=now - timedelta(minutes=5),
        expires_at=now + timedelta(hours=1),
    )

    decision = authorize_operation(
        scope=scope,
        target_id="lab-web-02",
        operation=Operation.INVENTORY,
    )

    assert decision.allowed is False
    assert decision.reason == AuthorizationReason.OPERATION_NOT_AUTHORIZED


def test_naive_requested_time_is_rejected(
    valid_scope: ScopeDefinition,
) -> None:
    naive_time = datetime.now()

    with pytest.raises(ValueError, match="timezone-aware"):
        authorize_operation(
            scope=valid_scope,
            target_id="lab-web-01",
            operation=Operation.OBSERVE,
            requested_at=naive_time,
        )


def test_decision_records_evaluation_time(
    valid_scope: ScopeDefinition,
) -> None:
    requested_at = datetime.now(timezone.utc)

    decision = authorize_operation(
        scope=valid_scope,
        target_id="lab-web-01",
        operation=Operation.OBSERVE,
        requested_at=requested_at,
    )

    assert decision.evaluated_at == requested_at
    assert decision.scope_id == valid_scope.scope_id
    assert decision.target_id == "lab-web-01"
