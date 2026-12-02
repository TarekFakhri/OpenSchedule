"""Tests for ``feasibility_report``."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from openschedule.core.availability import compute_availability_windows
from openschedule.core.feasibility import feasibility_report
from openschedule.core.planner import plan_schedule
from openschedule.core.policy import derive_policy
from openschedule.core.types import (
    BusyWindow,
    PolicyOverrides,
    Task,
    TimeRange,
    WeeklyTarget,
)

NYC = ZoneInfo("America/New_York")


def _at(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=NYC)


WEEK = TimeRange(start=_at(2026, 5, 25), end=_at(2026, 6, 1))
POLICY = derive_policy(timezone="America/New_York", doctrine="default")


def test_no_tasks_is_feasible() -> None:
    windows = compute_availability_windows([], WEEK, POLICY)
    report = feasibility_report([], windows, POLICY)
    assert report.feasible is True
    assert report.requested_minutes == 0
    assert report.gap_minutes < 0


def test_simple_feasible_case() -> None:
    windows = compute_availability_windows([], WEEK, POLICY)
    tasks = [
        Task(id="t1", title="x", category="Piano", desired_total_minutes=120),
    ]
    report = feasibility_report(tasks, windows, POLICY)
    assert report.feasible is True
    assert report.per_task[0].feasible is True


def test_total_time_insufficient_emits_reason() -> None:
    # 2 hours of free time, request 4 hours.
    busy = [
        BusyWindow(start=_at(2026, 5, 25), end=_at(2026, 5, 25, 22)),
        BusyWindow(start=_at(2026, 5, 26), end=_at(2026, 6, 1)),
    ]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    tasks = [
        Task(id="t1", title="x", desired_total_minutes=240, splittable=True),
    ]
    report = feasibility_report(tasks, windows, POLICY)
    assert report.feasible is False
    assert any(reason.code == "insufficient_total_time" for reason in report.reasons)


def test_min_block_never_fits() -> None:
    # All free intervals are 30 min; task wants min 120.
    busy = [
        BusyWindow(start=_at(2026, 5, 25), end=_at(2026, 5, 25, 9)),
        BusyWindow(start=_at(2026, 5, 25, 9, 30), end=_at(2026, 5, 25, 10)),
        BusyWindow(start=_at(2026, 5, 25, 10, 30), end=_at(2026, 6, 1)),
    ]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    tasks = [
        Task(
            id="t1",
            title="x",
            min_block_minutes=120,
            estimated_minutes=120,
        ),
    ]
    report = feasibility_report(tasks, windows, POLICY)
    assert report.feasible is False
    assert any(r.code == "min_block_never_fits" for r in report.reasons)


def test_deadline_unreachable() -> None:
    deadline = _at(2026, 5, 25, 8)  # before any window opens (busy below)
    busy = [BusyWindow(start=_at(2026, 5, 25), end=_at(2026, 5, 25, 9))]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    tasks = [
        Task(id="t1", title="x", estimated_minutes=60, deadline=deadline),
    ]
    report = feasibility_report(tasks, windows, POLICY)
    assert report.feasible is False
    assert any(r.code == "deadline_unreachable" for r in report.reasons)


def test_over_weekly_target_emits_reason() -> None:
    policy = derive_policy(
        timezone="America/New_York",
        doctrine="default",
        overrides=PolicyOverrides(
            weekly_targets=(WeeklyTarget(category="Piano", target_minutes=60),),
        ),
    )
    tasks = [
        Task(id="t1", title="x", category="Piano", desired_total_minutes=180),
    ]
    report = feasibility_report(tasks, compute_availability_windows([], WEEK, policy), policy)
    assert any(r.code == "over_weekly_target" for r in report.reasons)


def test_per_task_fitting_window_count() -> None:
    busy = [
        BusyWindow(start=_at(2026, 5, 25, 12), end=_at(2026, 5, 25, 13)),
    ]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    tasks = [Task(id="t1", title="x", min_block_minutes=60, estimated_minutes=60)]
    report = feasibility_report(tasks, windows, POLICY)
    # All 7 days' windows fit a 60-minute task.
    assert report.per_task[0].fitting_window_count >= 7


def test_weekend_time_does_not_count_when_weekend_work_is_off() -> None:
    policy = derive_policy(timezone="America/New_York", doctrine="deep_work")
    windows = compute_availability_windows([], WEEK, policy)
    weekdays = sum(w.duration_minutes for w in windows if not w.is_weekend)
    report = feasibility_report(
        [Task(id="t", title="x", estimated_minutes=weekdays + 60, splittable=True)], windows, policy
    )
    assert report.available_minutes == weekdays
    assert not report.feasible


def test_weekend_cap_limits_counted_time() -> None:
    policy = derive_policy(
        timezone="America/New_York", overrides=PolicyOverrides(max_weekend_minutes_per_day=120)
    )
    windows = compute_availability_windows([], WEEK, policy)
    weekdays = sum(w.duration_minutes for w in windows if not w.is_weekend)
    assert feasibility_report([], windows, policy).available_minutes == weekdays + 2 * 120


def test_feasibility_agrees_with_placement_on_weekends() -> None:
    policy = derive_policy(timezone="America/New_York", doctrine="deep_work")
    windows = compute_availability_windows([], WEEK, policy)
    weekdays = sum(w.duration_minutes for w in windows if not w.is_weekend)
    task = Task(id="t", title="x", estimated_minutes=weekdays + 60, splittable=True)
    result = plan_schedule([task], [], WEEK, "America/New_York", doctrine="deep_work")
    assert not result.feasibility.feasible
    assert [u.task_id for u in result.unplaced] == ["t"]


EVENING = TimeRange(start=_at(2026, 5, 25, 18), end=_at(2026, 5, 25, 20, 30))
ERRANDS = (
    Task(id="clean", title="Clean", estimated_minutes=60),
    Task(id="doc", title="Doc", estimated_minutes=30),
    Task(id="shave", title="Shave", estimated_minutes=10),
    Task(id="shower", title="Shower", estimated_minutes=10, depends_on=("shave",)),
)


def test_breaks_between_blocks_count_against_the_time_available() -> None:
    policy = derive_policy(
        timezone="America/New_York", overrides=PolicyOverrides(transition_buffer_minutes=5)
    )
    report = feasibility_report(ERRANDS, compute_availability_windows([], EVENING, policy), policy)
    assert (report.requested_minutes, report.break_minutes, report.available_minutes) == (
        110,
        45,
        150,
    )
    assert not report.feasible
    [reason] = report.reasons
    assert reason.code == "insufficient_total_time"
    assert reason.break_minutes == 45


def test_blocks_in_separate_windows_need_no_breaks() -> None:
    tasks = tuple(Task(id=f"t{i}", title="x", estimated_minutes=60) for i in range(3))
    report = feasibility_report(tasks, compute_availability_windows([], WEEK, POLICY), POLICY)
    assert report.break_minutes == 0
