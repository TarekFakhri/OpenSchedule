"""Tests for ``suggest_placements``."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from openschedule.core.availability import compute_availability_windows
from openschedule.core.placement import suggest_placements
from openschedule.core.policy import derive_policy
from openschedule.core.types import (
    BusyWindow,
    Plan,
    PolicyOverrides,
    ScheduleBlock,
    SessionHint,
    Task,
    TimeRange,
)

NYC = ZoneInfo("America/New_York")


def _at(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=NYC)


WEEK = TimeRange(start=_at(2026, 5, 25), end=_at(2026, 6, 1))
POLICY = derive_policy(timezone="America/New_York", doctrine="default")


def test_returns_empty_when_no_eligible_windows() -> None:
    busy = [BusyWindow(start=WEEK.start, end=WEEK.end)]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    task = Task(id="t1", title="x", min_block_minutes=60, estimated_minutes=60)
    assert suggest_placements(task, windows, POLICY) == ()


def test_filters_windows_under_min_block() -> None:
    busy = [
        BusyWindow(start=_at(2026, 5, 25), end=_at(2026, 5, 25, 9)),
        BusyWindow(start=_at(2026, 5, 25, 9, 30), end=_at(2026, 6, 1)),
    ]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    task = Task(id="t1", title="x", min_block_minutes=60, estimated_minutes=60)
    assert suggest_placements(task, windows, POLICY) == ()


def test_results_are_sorted_by_score_desc_then_start() -> None:
    windows = compute_availability_windows([], WEEK, POLICY)
    task = Task(id="t1", title="x", estimated_minutes=60, preference="morning")
    placements = suggest_placements(task, windows, POLICY, limit=10)
    scores = [s.score for s in placements]
    assert scores == sorted(scores, reverse=True)


def test_morning_preference_outscores_other_times() -> None:
    windows = compute_availability_windows([], WEEK, POLICY)
    task = Task(id="t1", title="x", estimated_minutes=60, preference="morning")
    [first] = suggest_placements(task, windows, POLICY, limit=1)
    assert first.start.hour < 12
    assert any(r.code == "matches_preferred_time_of_day" for r in first.reasons)


def test_deadline_filters_out_late_windows() -> None:
    deadline = _at(2026, 5, 26, 0)
    windows = compute_availability_windows([], WEEK, POLICY)
    task = Task(
        id="t1",
        title="x",
        estimated_minutes=60,
        deadline=deadline,
    )
    placements = suggest_placements(task, windows, POLICY, limit=10)
    for slot in placements:
        assert slot.end <= deadline


def test_window_id_correlates_to_source() -> None:
    windows = compute_availability_windows([], WEEK, POLICY)
    task = Task(id="t1", title="x", estimated_minutes=60)
    [first, *_] = suggest_placements(task, windows, POLICY, limit=1)
    assert any(w.id == first.window_id for w in windows)


def test_existing_block_blocks_window() -> None:
    windows = compute_availability_windows([], WEEK, POLICY)
    task = Task(id="t1", title="x", estimated_minutes=60)
    monday = next(w for w in windows if w.weekday == "mon")
    occupant = ScheduleBlock(
        id="b0",
        title="taken",
        start=monday.start,
        end=monday.end,
    )
    plan = Plan(range=WEEK, blocks=(occupant,))
    placements = suggest_placements(task, windows, POLICY, current_plan=plan, limit=10)
    for slot in placements:
        assert not (slot.start < monday.end and monday.start < slot.end)


def test_session_hint_drives_preferred_block() -> None:
    policy = derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(
            session_hints=(
                SessionHint(
                    category="Piano",
                    min_block_minutes=45,
                    preferred_block_minutes=45,
                    max_block_minutes=45,
                    preferred_weekdays=("tue",),
                ),
            ),
        ),
    )
    windows = compute_availability_windows([], WEEK, policy)
    task = Task(id="t1", title="x", category="Piano")
    [top] = suggest_placements(task, windows, policy, limit=1)
    assert top.duration_minutes == 45
    assert any(r.code == "matches_preferred_weekday" for r in top.reasons)


def test_limit_zero_returns_empty() -> None:
    windows = compute_availability_windows([], WEEK, POLICY)
    task = Task(id="t1", title="x", estimated_minutes=60)
    assert suggest_placements(task, windows, POLICY, limit=0) == ()
