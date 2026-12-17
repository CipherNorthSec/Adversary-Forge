
"""Tests for RAVEN's controlled experiment engine."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from raven.experiments.engine import (
    ExperimentEngine,
    ExperimentExecutionError,
)
from raven.experiments.evidence import EvidenceOutcome
from raven.experiments.models import (
    ExperimentDefinition,
    ExperimentOperationRequest,
)
from raven.scope.engine import AuthorizationReason
from raven.scope.models import (
    AuthorizedTarget,
    ExecutionLimits,
    Operation,
    ResourceType,
    ScopeDefinition,
    ScopeStatus,
)


@pytest.fixture
def experiment_setup():
    """Create a valid experiment and isolated synthetic scope."""

    now = datetime.now(timezone.utc)

    target = AuthorizedTarget(
        target_id="synthetic-host-01",
        resource_type=ResourceType.SYNTHETIC_RESOURCE,
        identifier="synthetic://host-01",
        environment="isolated-test-lab",
        permitted_operations=(
            Operation.OBSERVE,
            Operation.INVENTORY,
        ),
    )

    scope = ScopeDefinition(
        scope_id="scope-test-001",
        experiment_id="experiment-test-001",
        authorized_targets=(target,),
        permitted_operations=(
            Operation.OBSERVE,
            Operation.INVENTORY,
        ),
        limits=ExecutionLimits(
            max_duration_seconds=300,
            max_operations=100,
            max_concurrency=10,
        ),
        valid_from=now - timedelta(minutes=5),
        expires_at=now + timedelta(hours=1),
    )

    definition = ExperimentDefinition(
        experiment_id="experiment-test-001",
        name="Synthetic observation test",
        description="Tests controlled synthetic experiment behavior.",
        scope_id="scope-test-001",
        created_at=now,
    )

    engine = ExperimentEngine(definition, scope)

    return engine, scope, now


def make_request(
    target_id: str = "synthetic-host-01",
    operation: Operation = Operation.OBSERVE,
    requested_at: datetime | None = None,
) -> ExperimentOperationRequest:
    """Build a valid operation request."""

    return ExperimentOperationRequest(
        target_id=target_id,
        operation=operation,
        requested_at=requested_at or datetime.now(timezone.utc),
    )


def test_experiment_starts_successfully(experiment_setup):
    engine, _, now = experiment_setup

    engine.start(now)

    assert engine._started is True


def test_experiment_cannot_start_twice(experiment_setup):
    engine, _, now = experiment_setup

    engine.start(now)

    with pytest.raises(
        ExperimentExecutionError,
        match="already started",
    ):
        engine.start(now)


def test_concurrent_startup_allows_only_one_success(experiment_setup):
    engine, _, now = experiment_setup

    def attempt_start():
        try:
            engine.start(now)
            return "started"
        except ExperimentExecutionError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: attempt_start(), range(8)))

    assert results.count("started") == 1
    assert results.count("rejected") == 7
    assert engine._started is True


def test_scope_identifier_mismatch_is_rejected(experiment_setup):
    engine, scope, _ = experiment_setup

    mismatched_definition = engine.definition.model_copy(
        update={"scope_id": "different-scope"}
    )

    with pytest.raises(
        ValueError,
        match="scope identifiers must match",
    ):
        ExperimentEngine(mismatched_definition, scope)


def test_experiment_identifier_mismatch_is_rejected(experiment_setup):
    engine, scope, _ = experiment_setup

    mismatched_definition = engine.definition.model_copy(
        update={"experiment_id": "different-experiment"}
    )

    with pytest.raises(
        ValueError,
        match="scope experiment identifiers must match",
    ):
        ExperimentEngine(mismatched_definition, scope)


def test_simulation_requires_experiment_to_start(experiment_setup):
    engine, _, now = experiment_setup

    with pytest.raises(
        ExperimentExecutionError,
        match="must be started",
    ):
        engine.simulate(make_request(requested_at=now))


def test_invalid_operation_is_rejected_by_request_model(experiment_setup):
    _, _, now = experiment_setup

    with pytest.raises(ValidationError):
        ExperimentOperationRequest(
            target_id="synthetic-host-01",
            operation="not_a_real_operation",
            requested_at=now,
        )


def test_authorized_operation_generates_synthetic_observation(
    experiment_setup,
):
    engine, _, now = experiment_setup
    engine.start(now)

    observation = engine.simulate(
        make_request(requested_at=now + timedelta(seconds=1))
    )

    assert observation is not None
    assert observation.experiment_id == "experiment-test-001"
    assert observation.target_id == "synthetic-host-01"
    assert observation.attributes["source"] == "raven_synthetic_simulator"
    assert observation.attributes["real_system_interaction"] == "false"


def test_successful_simulation_records_evidence(experiment_setup):
    engine, _, now = experiment_setup
    engine.start(now)

    engine.simulate(
        make_request(requested_at=now + timedelta(seconds=1))
    )

    assert len(engine.evidence) == 1

    record = engine.evidence[0]

    assert record.outcome == EvidenceOutcome.SIMULATED
    assert record.authorization_reason == AuthorizationReason.AUTHORIZED
    assert record.observation_id is not None


def test_unauthorized_target_is_denied_without_observation(
    experiment_setup,
):
    engine, _, now = experiment_setup
    engine.start(now)

    observation = engine.simulate(
        make_request(
            target_id="unregistered-target",
            requested_at=now + timedelta(seconds=1),
        )
    )

    assert observation is None
    assert len(engine.evidence) == 1

    record = engine.evidence[0]

    assert record.outcome == EvidenceOutcome.DENIED
    assert (
        record.authorization_reason
        == AuthorizationReason.TARGET_NOT_AUTHORIZED
    )
    assert record.observation_id is None


def test_unauthorized_operation_is_denied(experiment_setup):
    engine, _, now = experiment_setup
    engine.start(now)

    observation = engine.simulate(
        make_request(
            operation=Operation.SIMULATE,
            requested_at=now + timedelta(seconds=1),
        )
    )

    assert observation is None
    assert engine.evidence[0].outcome == EvidenceOutcome.DENIED
    assert (
        engine.evidence[0].authorization_reason
        == AuthorizationReason.OPERATION_NOT_AUTHORIZED
    )


def test_concurrent_evidence_collection_records_every_request(
    experiment_setup,
):
    engine, _, now = experiment_setup
    engine.start(now)

    request_count = 32

    def submit_unauthorized_request(index):
        return engine.simulate(
            make_request(
                target_id=f"unregistered-target-{index}",
                requested_at=now + timedelta(seconds=1),
            )
        )

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(
            executor.map(
                submit_unauthorized_request,
                range(request_count),
            )
        )

    evidence = engine.evidence

    assert results == [None] * request_count
    assert len(evidence) == request_count
    assert all(
        record.outcome == EvidenceOutcome.DENIED
        for record in evidence
    )
    assert len({record.evidence_id for record in evidence}) == request_count


def test_suspended_scope_prevents_simulation(experiment_setup):
    engine, scope, now = experiment_setup

    suspended_scope = scope.model_copy(
        update={"status": ScopeStatus.SUSPENDED}
    )

    replacement = ExperimentEngine(engine.definition, suspended_scope)
    replacement.start(now)

    observation = replacement.simulate(
        make_request(requested_at=now + timedelta(seconds=1))
    )

    assert observation is None
    assert replacement.evidence[0].outcome == EvidenceOutcome.DENIED


def test_expired_scope_prevents_simulation(experiment_setup):
    engine, scope, now = experiment_setup

    expired_scope = scope.model_copy(
        update={
            "valid_from": now - timedelta(hours=2),
            "expires_at": now - timedelta(seconds=1),
        }
    )

    replacement = ExperimentEngine(engine.definition, expired_scope)
    replacement.start(now - timedelta(minutes=1))

    observation = replacement.simulate(
        make_request(requested_at=now)
    )

    assert observation is None
    assert (
        replacement.evidence[0].authorization_reason
        == AuthorizationReason.SCOPE_EXPIRED
    )


def test_execution_limit_prevents_additional_simulations(
    experiment_setup,
):
    engine, scope, now = experiment_setup

    limited_scope = scope.model_copy(
        update={
            "limits": ExecutionLimits(
                max_duration_seconds=300,
                max_operations=1,
                max_concurrency=1,
            )
        }
    )

    replacement = ExperimentEngine(engine.definition, limited_scope)
    replacement.start(now)

    first = replacement.simulate(
        make_request(requested_at=now + timedelta(seconds=1))
    )

    second = replacement.simulate(
        make_request(requested_at=now + timedelta(seconds=2))
    )

    assert first is not None
    assert second is None
    assert len(replacement.evidence) == 2
    assert replacement.evidence[0].outcome == EvidenceOutcome.SIMULATED
    assert replacement.evidence[1].outcome == EvidenceOutcome.FAILED
    assert "Execution limit" in replacement.evidence[1].details


def test_failed_simulation_records_evidence_and_releases_capacity(
    experiment_setup,
    monkeypatch,
):
    engine, _, now = experiment_setup
    engine.start(now)

    def simulate_failure(**kwargs):
        raise RuntimeError("Synthetic test failure")

    monkeypatch.setattr(
        engine,
        "_create_synthetic_observation",
        simulate_failure,
    )

    with pytest.raises(
        ExperimentExecutionError,
        match="Synthetic simulation failed",
    ):
        engine.simulate(
            make_request(requested_at=now + timedelta(seconds=1))
        )

    assert len(engine.evidence) == 1
    assert engine.evidence[0].outcome == EvidenceOutcome.FAILED
    assert engine._limits.get_usage().active_operations == 0


def test_evidence_collection_is_read_only(experiment_setup):
    engine, _, now = experiment_setup
    engine.start(now)

    engine.simulate(
        make_request(requested_at=now + timedelta(seconds=1))
    )

    evidence_snapshot = engine.evidence

    assert isinstance(evidence_snapshot, tuple)

    with pytest.raises(AttributeError):
        evidence_snapshot.append("invalid")


