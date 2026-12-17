
"""Controlled, simulation-only experiment orchestration for RAVEN."""

from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4

from raven.experiments.evidence import (
    EvidenceOutcome,
    EvidenceRecord,
)
from raven.experiments.models import (
    ExperimentDefinition,
    ExperimentOperationRequest,
    SyntheticObservation,
)
from raven.scope.engine import (
    AuthorizationReason,
    authorize_operation,
)
from raven.scope.limits import (
    ExecutionLimitExceeded,
    ExecutionLimitTracker,
)
from raven.scope.models import (
    Operation,
    ScopeDefinition,
)


class ExperimentExecutionError(Exception):
    """Raised when a controlled experiment cannot proceed."""


class ExperimentEngine:
    """Coordinate authorization, limits, simulation, and evidence."""

    def __init__(
        self,
        definition: ExperimentDefinition,
        scope: ScopeDefinition,
    ) -> None:
        if definition.scope_id != scope.scope_id:
            raise ValueError(
                "Experiment definition and scope identifiers must match."
            )

        if definition.experiment_id != scope.experiment_id:
            raise ValueError(
                "Experiment definition and scope experiment identifiers "
                "must match."
            )

        self._definition = definition
        self._scope = scope

        self._limits = ExecutionLimitTracker(
            max_duration_seconds=scope.limits.max_duration_seconds,
            max_operations=scope.limits.max_operations,
            max_concurrency=scope.limits.max_concurrency,
        )

        self._evidence: list[EvidenceRecord] = []
        self._started = False
        self._lock = Lock()

    @property
    def definition(self) -> ExperimentDefinition:
        """Return the experiment definition."""

        return self._definition

    @property
    def evidence(self) -> tuple[EvidenceRecord, ...]:
        """Return a thread-safe snapshot of collected evidence."""

        with self._lock:
            return tuple(self._evidence)

    def start(self, started_at: datetime | None = None) -> None:
        """Start the experiment's execution-limit tracker once."""

        with self._lock:
            if self._started:
                raise ExperimentExecutionError(
                    "Experiment has already started."
                )

            timestamp = started_at or datetime.now(timezone.utc)

            self._limits.start(timestamp)
            self._started = True

    def simulate(
        self,
        request: ExperimentOperationRequest,
    ) -> SyntheticObservation | None:
        """Authorize and simulate one operation without system interaction."""

        with self._lock:
            if not self._started:
                raise ExperimentExecutionError(
                    "Experiment must be started before simulation."
                )

        operation = request.operation

        decision = authorize_operation(
            scope=self._scope,
            target_id=request.target_id,
            operation=operation,
            requested_at=request.requested_at,
        )

        if not decision.allowed:
            self._record_evidence(
                target_id=request.target_id,
                operation=operation,
                outcome=EvidenceOutcome.DENIED,
                reason=decision.reason,
                recorded_at=decision.evaluated_at,
                details="Operation denied by the authorization engine.",
            )
            return None

        try:
            self._limits.begin_operation(request.requested_at)
        except ExecutionLimitExceeded as exc:
            self._record_evidence(
                target_id=request.target_id,
                operation=operation,
                outcome=EvidenceOutcome.FAILED,
                reason=AuthorizationReason.AUTHORIZED,
                recorded_at=request.requested_at,
                details=f"Execution limit prevented simulation: {exc}",
            )
            return None

        try:
            observation = self._create_synthetic_observation(
                target_id=request.target_id,
                operation=operation,
                observed_at=request.requested_at,
            )

            self._record_evidence(
                target_id=request.target_id,
                operation=operation,
                outcome=EvidenceOutcome.SIMULATED,
                reason=AuthorizationReason.AUTHORIZED,
                recorded_at=request.requested_at,
                details="Synthetic simulation completed successfully.",
                observation_id=observation.observation_id,
            )

            return observation

        except Exception as exc:
            self._record_evidence(
                target_id=request.target_id,
                operation=operation,
                outcome=EvidenceOutcome.FAILED,
                reason=AuthorizationReason.AUTHORIZED,
                recorded_at=request.requested_at,
                details=f"Simulation failed: {type(exc).__name__}",
            )
            raise ExperimentExecutionError(
                "Synthetic simulation failed."
            ) from exc

        finally:
            self._limits.complete_operation()

    def _create_synthetic_observation(
        self,
        target_id: str,
        operation: Operation,
        observed_at: datetime,
    ) -> SyntheticObservation:
        """Generate a fictional observation without accessing resources."""

        return SyntheticObservation(
            observation_id=str(uuid4()),
            experiment_id=self._definition.experiment_id,
            target_id=target_id,
            observation_type="synthetic_operation",
            description=(
                f"Simulated {operation.value} activity "
                "in a fictional controlled environment."
            ),
            observed_at=observed_at,
            attributes={
                "operation": operation.value,
                "source": "raven_synthetic_simulator",
                "real_system_interaction": "false",
            },
        )

    def _record_evidence(
        self,
        target_id: str,
        operation: Operation,
        outcome: EvidenceOutcome,
        reason: AuthorizationReason,
        recorded_at: datetime,
        details: str,
        observation_id: str | None = None,
    ) -> None:
        """Append an evidence record safely."""

        record = EvidenceRecord(
            evidence_id=str(uuid4()),
            experiment_id=self._definition.experiment_id,
            scope_id=self._scope.scope_id,
            target_id=target_id,
            operation=operation,
            outcome=outcome,
            authorization_reason=reason,
            recorded_at=recorded_at,
            observation_id=observation_id,
            details=details,
        )

        with self._lock:
            self._evidence.append(record)
