"""Tests for the frozen pydantic domain types."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from openschedule.core.types import (
    BusyConflictIssue,
    BusyWindow,
    Doctrine,
    OverlapIssue,
    Plan,
    Policy,
    PolicyOverrides,
    ScheduleBlock,
    SessionHint,
    Task,
    TimeRange,
    UnavailableHours,
    ValidationResult,
)


def _utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Frozen / extra=forbid behavior
# ---------------------------------------------------------------------------


def test_models_are_frozen() -> None:
    block = ScheduleBlock(
        id="b1",
        title="Focus",
        start=_utc(2026, 5, 1, 9),
        end=_utc(2026, 5, 1, 10),
    )
    with pytest.raises(ValidationError):
        block.title = "Other"  # type: ignore[misc]


def test_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        Task.model_validate({"id": "t1", "title": "x", "extra": True})


# ---------------------------------------------------------------------------
# Tz-awareness validators
# ---------------------------------------------------------------------------


def test_naive_datetime_rejected_on_busy_window() -> None:
    with pytest.raises(ValidationError):
        BusyWindow(start=datetime(2026, 5, 1, 9), end=_utc(2026, 5, 1, 10))


def test_naive_datetime_rejected_on_task_deadline() -> None:
    with pytest.raises(ValidationError):
        Task(id="t1", title="x", deadline=datetime(2026, 5, 1, 9))


# ---------------------------------------------------------------------------
# Order validators
# ---------------------------------------------------------------------------


def test_time_range_requires_end_after_start() -> None:
    with pytest.raises(ValidationError):
        TimeRange(start=_utc(2026, 5, 1, 10), end=_utc(2026, 5, 1, 10))


def test_busy_window_requires_end_after_start() -> None:
    with pytest.raises(ValidationError):
        BusyWindow(start=_utc(2026, 5, 1, 10), end=_utc(2026, 5, 1, 9))


def test_schedule_block_requires_end_after_start() -> None:
    with pytest.raises(ValidationError):
        ScheduleBlock(
            id="b1",
            title="x",
            start=_utc(2026, 5, 1, 10),
            end=_utc(2026, 5, 1, 9),
        )


def test_schedule_block_duration_minutes() -> None:
    block = ScheduleBlock(
        id="b1",
        title="x",
        start=_utc(2026, 5, 1, 9),
        end=_utc(2026, 5, 1, 10, 30),
    )
    assert block.duration_minutes == 90


# ---------------------------------------------------------------------------
# Task invariants
# ---------------------------------------------------------------------------


def test_task_min_block_cannot_exceed_max() -> None:
    with pytest.raises(ValidationError):
        Task(id="t1", title="x", min_block_minutes=120, max_block_minutes=60)


def test_task_earliest_start_must_precede_latest_end() -> None:
    start = _utc(2026, 5, 1, 9)
    with pytest.raises(ValidationError):
        Task(id="t1", title="x", earliest_start=start, latest_end=start)


def test_task_default_priority_and_tags() -> None:
    task = Task(id="t1", title="x")
    assert task.priority == "medium"
    assert task.tags == ()


# ---------------------------------------------------------------------------
# SessionHint / Doctrine invariants
# ---------------------------------------------------------------------------


def test_session_hint_requires_min_le_preferred_le_max() -> None:
    with pytest.raises(ValidationError):
        SessionHint(
            category="Piano",
            min_block_minutes=60,
            preferred_block_minutes=30,
            max_block_minutes=90,
        )


def test_doctrine_requires_min_le_preferred_le_max() -> None:
    with pytest.raises(ValidationError):
        Doctrine(
            name="default",
            description="x",
            default_min_block_minutes=60,
            default_max_block_minutes=30,
            default_preferred_block_minutes=45,
            min_break_minutes=0,
            max_consecutive_focus_minutes=120,
            transition_buffer_minutes=0,
        )


def test_doctrine_rejects_malformed_bedtime() -> None:
    with pytest.raises(ValidationError):
        Doctrine(
            name="default",
            description="x",
            default_min_block_minutes=30,
            default_max_block_minutes=60,
            default_preferred_block_minutes=45,
            min_break_minutes=0,
            max_consecutive_focus_minutes=120,
            transition_buffer_minutes=0,
            bedtime="2530",
        )


# ---------------------------------------------------------------------------
# Discriminated union round-trip (the highest-stakes contract).
# ---------------------------------------------------------------------------


def test_validation_result_round_trip_preserves_discriminator() -> None:
    issues = (
        OverlapIssue(
            severity="error",
            details="A overlaps B",
            suggested_fix="Move one of them.",
            block_id="A",
            other_block_id="B",
        ),
        BusyConflictIssue(
            severity="error",
            details="C hits a busy window.",
            suggested_fix="Pick another slot.",
            block_id="C",
            busy_start=_utc(2026, 5, 1, 12),
            busy_end=_utc(2026, 5, 1, 13),
        ),
    )
    original = ValidationResult(valid=False, issues=issues)
    dumped = original.model_dump_json()
    reloaded = ValidationResult.model_validate_json(dumped)
    assert reloaded == original
    # Discriminator survives through the round-trip.
    assert reloaded.issues[0].code == "overlap"
    assert reloaded.issues[1].code == "busy_conflict"


# ---------------------------------------------------------------------------
# Plan / Policy round-trip
# ---------------------------------------------------------------------------


def test_plan_round_trip() -> None:
    plan = Plan(
        range=TimeRange(start=_utc(2026, 5, 25), end=_utc(2026, 5, 26)),
        blocks=(
            ScheduleBlock(
                id="b1",
                title="x",
                start=_utc(2026, 5, 25, 9),
                end=_utc(2026, 5, 25, 10),
            ),
        ),
    )
    assert Plan.model_validate_json(plan.model_dump_json()) == plan


def test_policy_minimal_round_trip() -> None:
    policy = Policy(
        timezone="America/New_York",
        doctrine="default",
        day_start="08:00",
        bedtime="00:00",
        min_break_minutes=10,
        max_consecutive_focus_minutes=120,
        transition_buffer_minutes=5,
        weekend_work_allowed=True,
        max_weekend_minutes_per_day=240,
    )
    assert Policy.model_validate_json(policy.model_dump_json()) == policy


# ---------------------------------------------------------------------------
# Hash / equality (frozen models should be hashable).
# ---------------------------------------------------------------------------


def test_busy_window_is_hashable() -> None:
    a = BusyWindow(start=_utc(2026, 5, 1, 9), end=_utc(2026, 5, 1, 10))
    b = BusyWindow(start=_utc(2026, 5, 1, 9), end=_utc(2026, 5, 1, 10))
    assert hash(a) == hash(b)
    assert {a, b} == {a}


def test_negative_duration_field_rejected() -> None:
    with pytest.raises(ValidationError):
        Task(id="t1", title="x", estimated_minutes=0)


def test_task_supports_long_horizons() -> None:
    deadline = _utc(2026, 12, 31, 23, 59) + timedelta(seconds=0)
    task = Task(id="t1", title="x", deadline=deadline)
    assert task.deadline == deadline


def test_unavailable_hours_require_start_before_end() -> None:
    with pytest.raises(ValidationError):
        UnavailableHours(days=("mon",), start="17:00", end="09:00")


def test_unavailable_hours_may_run_to_midnight() -> None:
    assert UnavailableHours(days=("fri",), start="18:00", end="00:00").end == "00:00"


def test_unavailable_hours_need_at_least_one_day() -> None:
    with pytest.raises(ValidationError):
        UnavailableHours(days=(), start="09:00", end="17:00")


def test_break_fields_explain_how_they_combine() -> None:
    properties = PolicyOverrides.model_json_schema()["properties"]
    assert "on top of min_break_minutes" in properties["transition_buffer_minutes"]["description"]
