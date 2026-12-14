"""Tests for RAVEN authorization and scope data models."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from raven.scope import (
    AuthorizedTarget,
    ExecutionLimits,
    Operation,
    ResourceType,
    ScopeDefinition,
    ScopeStatus,
)


@pytest.fixture
def valid_target() -> AuthorizedTarget:
    return AuthorizedTarget(
        target_id="lab-web-01",
        resource_type=ResourceType.LOCAL_SERVICE,
        identifier="localhost:8080",
        environment="isolated-test-lab",
        permitted_operations=(Operation.OBSERVE, Operation.INVENTORY),
    )


@pytest.fixture
def valid_scope(valid_target: AuthorizedTarget) -> ScopeDefinition:
    now = datetime.now(timezone.utc)

    return ScopeDefinition(
        scope_id="scope-001",
        experiment_id="experiment-001",
        authorized_targets=(valid_target,),
        permitted_operations=(Operation.OBSERVE, Operation.INVENTORY),
        limits=ExecutionLimits(),
        valid_from=now,
        expires_at=now + timedelta(hours=1),
    )


def test_valid_scope_is_created(valid_scope: ScopeDefinition) -> None:
    assert valid_scope.scope_id == "scope-001"
    assert valid_scope.status == ScopeStatus.ACTIVE
    assert len(valid_scope.authorized_targets) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_duration_seconds", 0),
        ("max_duration_seconds", 3601),
        ("max_operations", 0),
        ("max_operations", 10001),
        ("max_concurrency", 0),
        ("max_concurrency", 11),
    ],
)
def test_invalid_execution_limits_are_rejected(
    field: str,
    value: int,
) -> None:
    with pytest.raises(ValidationError):
        ExecutionLimits(**{field: value})


def test_timezone_naive_start_time_is_rejected(
    valid_target: AuthorizedTarget,
) -> None:
    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        ScopeDefinition(
            scope_id="scope-002",
            experiment_id="experiment-002",
            authorized_targets=(valid_target,),
            permitted_operations=(Operation.OBSERVE,),
            valid_from=now.replace(tzinfo=None),
            expires_at=now + timedelta(hours=1),
        )


def test_timezone_naive_expiration_time_is_rejected(
    valid_target: AuthorizedTarget,
) -> None:
    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        ScopeDefinition(
            scope_id="scope-003",
            experiment_id="experiment-003",
            authorized_targets=(valid_target,),
            permitted_operations=(Operation.OBSERVE, Operation.INVENTORY),
            valid_from=now,
            expires_at=(now + timedelta(hours=1)).replace(tzinfo=None),
        )


@pytest.mark.parametrize("expiration_offset", [0, -1])
def test_invalid_scope_expiration_is_rejected(
    valid_target: AuthorizedTarget,
    expiration_offset: int,
) -> None:
    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        ScopeDefinition(
            scope_id="scope-004",
            experiment_id="experiment-004",
            authorized_targets=(valid_target,),
            permitted_operations=(Operation.OBSERVE, Operation.INVENTORY),
            valid_from=now,
            expires_at=now + timedelta(seconds=expiration_offset),
        )


def test_duplicate_target_identifiers_are_rejected(
    valid_target: AuthorizedTarget,
) -> None:
    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        ScopeDefinition(
            scope_id="scope-005",
            experiment_id="experiment-005",
            authorized_targets=(valid_target, valid_target),
            permitted_operations=(Operation.OBSERVE, Operation.INVENTORY),
            valid_from=now,
            expires_at=now + timedelta(hours=1),
        )


def test_target_cannot_exceed_scope_permissions(
    valid_target: AuthorizedTarget,
) -> None:
    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        ScopeDefinition(
            scope_id="scope-006",
            experiment_id="experiment-006",
            authorized_targets=(valid_target,),
            permitted_operations=(Operation.OBSERVE,),
            valid_from=now,
            expires_at=now + timedelta(hours=1),
        )


def test_empty_authorized_targets_are_rejected() -> None:
    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        ScopeDefinition(
            scope_id="scope-007",
            experiment_id="experiment-007",
            authorized_targets=(),
            permitted_operations=(Operation.OBSERVE,),
            valid_from=now,
            expires_at=now + timedelta(hours=1),
        )


def test_empty_scope_operations_are_rejected(
    valid_target: AuthorizedTarget,
) -> None:
    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        ScopeDefinition(
            scope_id="scope-008",
            experiment_id="experiment-008",
            authorized_targets=(valid_target,),
            permitted_operations=(),
            valid_from=now,
            expires_at=now + timedelta(hours=1),
        )


def test_unexpected_execution_limit_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ExecutionLimits(unrestricted_execution=True)


def test_scope_models_are_immutable(valid_scope: ScopeDefinition) -> None:
    with pytest.raises(ValidationError):
        valid_scope.scope_id = "modified-scope"
