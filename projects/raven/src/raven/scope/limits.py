
"""Runtime execution limit enforcement for RAVEN."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock


@dataclass(frozen=True)
class ExecutionUsage:
    """Snapshot of resource usage for one experiment."""

    started_at: datetime
    operation_count: int
    active_operations: int


class ExecutionLimitExceeded(Exception):
    """Raised when an experiment exceeds an execution safety limit."""


class ExecutionLimitTracker:
    """
    Track execution usage against an experiment's configured limits.

    This tracker is intentionally independent of module execution.
    It records usage and refuses additional operations when limits
    would be exceeded.
    """

    def __init__(
        self,
        max_duration_seconds: int,
        max_operations: int,
        max_concurrency: int,
    ) -> None:
        if max_duration_seconds < 1:
            raise ValueError("Maximum duration must be at least one second.")

        if max_operations < 1:
            raise ValueError("Maximum operations must be at least one.")

        if max_concurrency < 1:
            raise ValueError("Maximum concurrency must be at least one.")

        self._max_duration = timedelta(seconds=max_duration_seconds)
        self._max_operations = max_operations
        self._max_concurrency = max_concurrency

        self._started_at: datetime | None = None
        self._operation_count = 0
        self._active_operations = 0

        self._lock = Lock()

    def start(self, started_at: datetime | None = None) -> None:
        """Start tracking an experiment exactly once."""

        timestamp = started_at or datetime.now(timezone.utc)

        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("Start timestamp must be timezone-aware.")

        with self._lock:
            if self._started_at is not None:
                raise ExecutionLimitExceeded(
                    "Execution tracking has already started."
                )

            self._started_at = timestamp.astimezone(timezone.utc)

    def begin_operation(self, requested_at: datetime | None = None) -> None:
        """Reserve capacity for one operation."""

        timestamp = requested_at or datetime.now(timezone.utc)

        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("Operation timestamp must be timezone-aware.")

        timestamp = timestamp.astimezone(timezone.utc)

        with self._lock:
            self._ensure_started(timestamp)

            if timestamp - self._started_at >= self._max_duration:
                raise ExecutionLimitExceeded(
                    "Maximum execution duration has been reached."
                )

            if self._operation_count >= self._max_operations:
                raise ExecutionLimitExceeded(
                    "Maximum operation count has been reached."
                )

            if self._active_operations >= self._max_concurrency:
                raise ExecutionLimitExceeded(
                    "Maximum concurrency has been reached."
                )

            self._operation_count += 1
            self._active_operations += 1

    def complete_operation(self) -> None:
        """Release one active operation slot."""

        with self._lock:
            if self._active_operations < 1:
                raise ExecutionLimitExceeded(
                    "No active operation exists to complete."
                )

            self._active_operations -= 1

    def get_usage(self) -> ExecutionUsage:
        """Return a consistent snapshot of execution usage."""

        with self._lock:
            if self._started_at is None:
                raise ExecutionLimitExceeded(
                    "Execution tracking has not started."
                )

            return ExecutionUsage(
                started_at=self._started_at,
                operation_count=self._operation_count,
                active_operations=self._active_operations,
            )

    def _ensure_started(self, timestamp: datetime) -> None:
        """Ensure execution tracking has started and time is valid."""

        if self._started_at is None:
            raise ExecutionLimitExceeded(
                "Execution tracking must be started before operations."
            )

        if timestamp < self._started_at:
            raise ExecutionLimitExceeded(
                "Operation timestamp cannot precede execution start."
            )
