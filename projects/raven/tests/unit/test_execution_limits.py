
"""Tests for RAVEN runtime execution limit enforcement."""

from datetime import datetime, timedelta, timezone

import pytest

from raven.scope.limits import (
    ExecutionLimitExceeded,
    ExecutionLimitTracker,
)


@pytest.fixture
def tracker() -> ExecutionLimitTracker:
    return ExecutionLimitTracker(
        max_duration_seconds=60,
        max_operations=3,
        max_concurrency=2,
    )


def test_operations_require_execution_to_start(
    tracker: ExecutionLimitTracker,
) -> None:
    with pytest.raises(
        ExecutionLimitExceeded,
        match="must be started",
    ):
        tracker.begin_operation()


def test_execution_starts_successfully(
    tracker: ExecutionLimitTracker,
) -> None:
    started_at = datetime.now(timezone.utc)

    tracker.start(started_at)

    usage = tracker.get_usage()

    assert usage.started_at == started_at
    assert usage.operation_count == 0
    assert usage.active_operations == 0


def test_execution_cannot_start_twice(
    tracker: ExecutionLimitTracker,
) -> None:
    tracker.start()

    with pytest.raises(
        ExecutionLimitExceeded,
        match="already started",
    ):
        tracker.start()


def test_naive_start_timestamp_is_rejected(
    tracker: ExecutionLimitTracker,
) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        tracker.start(datetime.now())


def test_naive_operation_timestamp_is_rejected(
    tracker: ExecutionLimitTracker,
) -> None:
    tracker.start()

    with pytest.raises(ValueError, match="timezone-aware"):
        tracker.begin_operation(datetime.now())


def test_operation_before_start_time_is_rejected(
    tracker: ExecutionLimitTracker,
) -> None:
    started_at = datetime.now(timezone.utc)
    tracker.start(started_at)

    with pytest.raises(
        ExecutionLimitExceeded,
        match="cannot precede",
    ):
        tracker.begin_operation(
            started_at - timedelta(seconds=1)
        )


def test_operation_count_limit_is_enforced(
    tracker: ExecutionLimitTracker,
) -> None:
    tracker.start()

    for _ in range(3):
        tracker.begin_operation()
        tracker.complete_operation()

    with pytest.raises(
        ExecutionLimitExceeded,
        match="operation count",
    ):
        tracker.begin_operation()


def test_concurrency_limit_is_enforced(
    tracker: ExecutionLimitTracker,
) -> None:
    tracker.start()

    tracker.begin_operation()
    tracker.begin_operation()

    with pytest.raises(
        ExecutionLimitExceeded,
        match="concurrency",
    ):
        tracker.begin_operation()


def test_completing_operation_releases_capacity(
    tracker: ExecutionLimitTracker,
) -> None:
    tracker.start()

    tracker.begin_operation()
    tracker.begin_operation()

    tracker.complete_operation()

    tracker.begin_operation()

    usage = tracker.get_usage()

    assert usage.operation_count == 3
    assert usage.active_operations == 2


def test_operation_cannot_be_completed_twice(
    tracker: ExecutionLimitTracker,
) -> None:
    tracker.start()

    tracker.begin_operation()
    tracker.complete_operation()

    with pytest.raises(
        ExecutionLimitExceeded,
        match="No active operation",
    ):
        tracker.complete_operation()


def test_execution_duration_limit_is_enforced(
    tracker: ExecutionLimitTracker,
) -> None:
    started_at = datetime.now(timezone.utc)
    tracker.start(started_at)

    with pytest.raises(
        ExecutionLimitExceeded,
        match="duration",
    ):
        tracker.begin_operation(
            started_at + timedelta(seconds=60)
        )


def test_usage_cannot_be_retrieved_before_start(
    tracker: ExecutionLimitTracker,
) -> None:
    with pytest.raises(
        ExecutionLimitExceeded,
        match="not started",
    ):
        tracker.get_usage()


def test_usage_tracks_completed_and_active_operations(
    tracker: ExecutionLimitTracker,
) -> None:
    tracker.start()

    tracker.begin_operation()
    tracker.begin_operation()
    tracker.complete_operation()

    usage = tracker.get_usage()

    assert usage.operation_count == 2
    assert usage.active_operations == 1
