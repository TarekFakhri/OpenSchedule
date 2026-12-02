"""Tests for ``validate_plan``."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from openschedule.core.policy import derive_policy
from openschedule.core.types import (
    BusyWindow,
    Plan,
    PolicyOverrides,
    ScheduleBlock,
    SessionHint,
    Task,
    TimeRange,
    UnavailableHours,
    WeeklyTarget,
)
from openschedule.core.validate import validate_with_policy

NYC = ZoneInfo("America/New_York")


def _at(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=NYC)


WEEK = TimeRange(start=_at(2026, 5, 25), end=_at(2026, 6, 1))
POLICY = derive_policy(timezone="America/New_York")


def _block(
    bid: str,
    start: datetime,
    end: datetime,
    *,
    category: str | None = None,
    task_id: str | None = None,
) -> ScheduleBlock:
    return ScheduleBlock(
        id=bid,
        title=bid,
        start=start,
        end=end,
        category=category,
        task_id=task_id,
    )


# ---------------------------------------------------------------------------
# Empty plan
# ---------------------------------------------------------------------------


def test_empty_plan_is_valid() -> None:
    result = validate_with_policy(Plan(range=WEEK), [], POLICY, [])
    assert result.valid
    assert result.issues == ()


# ---------------------------------------------------------------------------
# Overlap / busy conflict
# ---------------------------------------------------------------------------


def test_overlap_detected() -> None:
    blocks = (
        _block("a", _at(2026, 5, 25, 9), _at(2026, 5, 25, 11)),
        _block("b", _at(2026, 5, 25, 10), _at(2026, 5, 25, 12)),
    )
    plan = Plan(range=WEEK, blocks=blocks)
    result = validate_with_policy(plan, [], POLICY, [])
    assert not result.valid
    assert any(issue.code == "overlap" for issue in result.issues)


def test_busy_conflict_detected() -> None:
    busy = [BusyWindow(start=_at(2026, 5, 25, 9), end=_at(2026, 5, 25, 10))]
    plan = Plan(
        range=WEEK,
        blocks=(_block("a", _at(2026, 5, 25, 9, 30), _at(2026, 5, 25, 10, 30)),),
    )
    result = validate_with_policy(plan, busy, POLICY, [])
    assert not result.valid
    assert any(issue.code == "busy_conflict" for issue in result.issues)


# ---------------------------------------------------------------------------
# Bedtime
# ---------------------------------------------------------------------------


def test_bedtime_violation_at_22_30() -> None:
    policy = derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(bedtime="22:30"),
    )
    plan = Plan(
        range=WEEK,
        blocks=(_block("a", _at(2026, 5, 25, 22), _at(2026, 5, 25, 23)),),
    )
    result = validate_with_policy(plan, [], policy, [])
    assert any(issue.code == "bedtime_violation" for issue in result.issues)


def test_no_bedtime_violation_when_block_ends_at_cutoff() -> None:
    policy = derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(bedtime="22:30"),
    )
    plan = Plan(
        range=WEEK,
        blocks=(_block("a", _at(2026, 5, 25, 21), _at(2026, 5, 25, 22, 30)),),
    )
    result = validate_with_policy(plan, [], policy, [])
    assert all(issue.code != "bedtime_violation" for issue in result.issues)


def test_block_before_day_start_is_flagged() -> None:
    plan = Plan(range=WEEK, blocks=(_block("a", _at(2026, 5, 25, 6), _at(2026, 5, 25, 9)),))
    result = validate_with_policy(plan, [], POLICY, [])
    [issue] = [i for i in result.issues if i.code == "before_day_start"]
    assert issue.severity == "error"
    assert issue.day_start == "08:00"


def test_block_at_day_start_is_allowed() -> None:
    plan = Plan(range=WEEK, blocks=(_block("a", _at(2026, 5, 25, 8), _at(2026, 5, 25, 9)),))
    result = validate_with_policy(plan, [], POLICY, [])
    assert all(i.code != "before_day_start" for i in result.issues)


# ---------------------------------------------------------------------------
# Short break
# ---------------------------------------------------------------------------


def test_short_break_warning() -> None:
    policy = derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(min_break_minutes=15),
    )
    plan = Plan(
        range=WEEK,
        blocks=(
            _block("a", _at(2026, 5, 25, 9), _at(2026, 5, 25, 10)),
            _block("b", _at(2026, 5, 25, 10, 5), _at(2026, 5, 25, 11)),
        ),
    )
    result = validate_with_policy(plan, [], policy, [])
    short = [i for i in result.issues if i.code == "short_break"]
    assert short
    assert short[0].severity == "warn"


# ---------------------------------------------------------------------------
# Oversized block
# ---------------------------------------------------------------------------


def test_oversized_block_via_session_hint() -> None:
    policy = derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(
            session_hints=(
                SessionHint(
                    category="Piano",
                    min_block_minutes=30,
                    preferred_block_minutes=45,
                    max_block_minutes=60,
                ),
            )
        ),
    )
    plan = Plan(
        range=WEEK,
        blocks=(
            _block(
                "a",
                _at(2026, 5, 25, 9),
                _at(2026, 5, 25, 11, 30),
                category="Piano",
            ),
        ),
    )
    result = validate_with_policy(plan, [], policy, [])
    assert any(issue.code == "oversized_block" for issue in result.issues)


# ---------------------------------------------------------------------------
# Weekend cap
# ---------------------------------------------------------------------------


def test_weekend_cap_warning() -> None:
    policy = derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(max_weekend_minutes_per_day=60),
    )
    blocks = (_block("a", _at(2026, 5, 30, 9), _at(2026, 5, 30, 11)),)
    plan = Plan(range=WEEK, blocks=blocks)
    result = validate_with_policy(plan, [], policy, [])
    assert any(issue.code == "weekend_cap" for issue in result.issues)


# ---------------------------------------------------------------------------
# Unknown category
# ---------------------------------------------------------------------------


def test_unknown_category_warning() -> None:
    plan = Plan(
        range=WEEK,
        blocks=(
            _block(
                "a",
                _at(2026, 5, 25, 9),
                _at(2026, 5, 25, 10),
                category="Nonexistent",
            ),
        ),
    )
    tasks = [Task(id="t1", title="x", category="Piano")]
    result = validate_with_policy(plan, [], POLICY, tasks)
    assert any(issue.code == "unknown_category" for issue in result.issues)


# ---------------------------------------------------------------------------
# Weekly target exceeded
# ---------------------------------------------------------------------------


def test_weekly_target_exceeded() -> None:
    policy = derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(
            weekly_targets=(WeeklyTarget(category="Piano", target_minutes=60),),
        ),
    )
    plan = Plan(
        range=WEEK,
        blocks=(
            _block(
                "a",
                _at(2026, 5, 25, 9),
                _at(2026, 5, 25, 11),
                category="Piano",
            ),
        ),
    )
    result = validate_with_policy(plan, [], policy, [])
    assert any(issue.code == "weekly_target_exceeded" for issue in result.issues)


# ---------------------------------------------------------------------------
# Coverage / uncovered tasks
# ---------------------------------------------------------------------------


def test_uncovered_task_emits_info_issue() -> None:
    tasks = [Task(id="t1", title="x", desired_total_minutes=60)]
    result = validate_with_policy(Plan(range=WEEK), [], POLICY, tasks)
    assert any(issue.code == "task_uncovered" for issue in result.issues)
    assert result.valid  # info-level only


def test_partial_coverage_reports_remaining_minutes() -> None:
    tasks = [Task(id="t1", title="x", desired_total_minutes=120)]
    plan = Plan(
        range=WEEK,
        blocks=(_block("a", _at(2026, 5, 25, 9), _at(2026, 5, 25, 10), task_id="t1"),),
    )
    result = validate_with_policy(plan, [], POLICY, tasks)
    [issue] = [i for i in result.issues if i.code == "task_uncovered"]
    assert issue.scheduled_minutes == 60
    assert issue.requested_minutes == 120


def test_full_coverage_no_uncovered_issue() -> None:
    tasks = [Task(id="t1", title="x", desired_total_minutes=60)]
    plan = Plan(
        range=WEEK,
        blocks=(_block("a", _at(2026, 5, 25, 9), _at(2026, 5, 25, 10), task_id="t1"),),
    )
    result = validate_with_policy(plan, [], POLICY, tasks)
    assert all(issue.code != "task_uncovered" for issue in result.issues)


# ---------------------------------------------------------------------------
# Deadline missed
# ---------------------------------------------------------------------------


def test_deadline_missed_error() -> None:
    deadline = _at(2026, 5, 25, 10)
    tasks = [
        Task(
            id="t1",
            title="x",
            desired_total_minutes=60,
            deadline=deadline,
        ),
    ]
    plan = Plan(
        range=WEEK,
        blocks=(_block("a", _at(2026, 5, 25, 11), _at(2026, 5, 25, 12), task_id="t1"),),
    )
    result = validate_with_policy(plan, [], POLICY, tasks)
    assert not result.valid
    assert any(issue.code == "deadline_missed" for issue in result.issues)


def test_separate_days_flags_two_sessions_on_one_day() -> None:
    gym = Task(
        id="gym", title="Gym", estimated_minutes=60, desired_occurrences=2, separate_days=True
    )
    blocks = (
        ScheduleBlock(
            id="a", title="Gym", task_id="gym", start=_at(2026, 5, 25, 8), end=_at(2026, 5, 25, 9)
        ),
        ScheduleBlock(
            id="b", title="Gym", task_id="gym", start=_at(2026, 5, 25, 18), end=_at(2026, 5, 25, 19)
        ),
    )
    result = validate_with_policy(Plan(range=WEEK, blocks=blocks), [], POLICY, [gym])
    [issue] = [i for i in result.issues if i.code == "same_day"]
    assert (issue.block_id, issue.other_block_id) == ("b", "a")
    assert not result.valid


WORK = UnavailableHours(
    days=("mon", "tue", "wed", "thu", "fri"), start="09:00", end="17:00", label="work"
)
WORK_POLICY = derive_policy(
    timezone="America/New_York", overrides=PolicyOverrides(unavailable=(WORK,))
)


def test_block_in_unavailable_hours_is_flagged() -> None:
    plan = Plan(range=WEEK, blocks=(_block("b1", _at(2026, 5, 25, 16), _at(2026, 5, 25, 18)),))
    [issue] = [
        i
        for i in validate_with_policy(plan, [], WORK_POLICY, []).issues
        if i.code == "unavailable_conflict"
    ]
    assert issue.severity == "error"
    assert issue.label == "work"
    assert (issue.unavailable_start, issue.unavailable_end) == (
        _at(2026, 5, 25, 9),
        _at(2026, 5, 25, 17),
    )


def test_block_outside_unavailable_hours_is_allowed() -> None:
    plan = Plan(
        range=WEEK,
        blocks=(
            _block("evening", _at(2026, 5, 25, 17), _at(2026, 5, 25, 18)),
            _block("saturday", _at(2026, 5, 30, 10), _at(2026, 5, 30, 11)),
        ),
    )
    assert validate_with_policy(plan, [], WORK_POLICY, []).valid


def test_unavailable_hours_follow_local_time_across_daylight_saving() -> None:
    # Clocks fall back on Sunday 2026-11-01, so 09:00 Monday is 14:00 UTC.
    week = TimeRange(start=_at(2026, 10, 26), end=_at(2026, 11, 7))
    plan = Plan(range=week, blocks=(_block("b1", _at(2026, 11, 2, 8), _at(2026, 11, 2, 9)),))
    assert validate_with_policy(plan, [], WORK_POLICY, []).valid
