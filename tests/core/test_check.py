"""Tests for ``check_block``."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from openschedule.core.availability import compute_availability_windows
from openschedule.core.check import check_block
from openschedule.core.policy import derive_policy
from openschedule.core.types import (
    BusyWindow,
    Plan,
    ScheduleBlock,
    Task,
    TimeRange,
)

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
    task_id: str | None = None,
) -> ScheduleBlock:
    return ScheduleBlock(id=bid, title=bid, start=start, end=end, task_id=task_id)


def test_ok_when_candidate_fits() -> None:
    candidate = _block("c", _at(2026, 5, 25, 9), _at(2026, 5, 25, 10))
    plan = Plan(range=WEEK)
    result = check_block(candidate, plan, [], POLICY)
    assert result.ok
    assert result.issues == ()


def test_overlap_with_existing_block() -> None:
    existing = _block("existing", _at(2026, 5, 25, 9), _at(2026, 5, 25, 10, 30))
    candidate = _block("c", _at(2026, 5, 25, 10), _at(2026, 5, 25, 11))
    plan = Plan(range=WEEK, blocks=(existing,))
    result = check_block(candidate, plan, [], POLICY)
    assert not result.ok
    assert any(issue.code == "overlap" for issue in result.issues)


def test_busy_conflict_surfaces() -> None:
    candidate = _block("c", _at(2026, 5, 25, 9), _at(2026, 5, 25, 10))
    busy = [BusyWindow(start=_at(2026, 5, 25, 9), end=_at(2026, 5, 25, 10))]
    plan = Plan(range=WEEK)
    result = check_block(candidate, plan, busy, POLICY)
    assert not result.ok
    assert any(issue.code == "busy_conflict" for issue in result.issues)


def test_alternatives_offered_when_failure_and_task_supplied() -> None:
    busy = [BusyWindow(start=_at(2026, 5, 25, 9), end=_at(2026, 5, 25, 10))]
    candidate = _block(
        "c",
        _at(2026, 5, 25, 9),
        _at(2026, 5, 25, 10),
        task_id="t1",
    )
    task = Task(id="t1", title="x", estimated_minutes=60)
    availability = compute_availability_windows(busy, WEEK, POLICY)
    result = check_block(
        candidate,
        Plan(range=WEEK),
        busy,
        POLICY,
        tasks=[task],
        availability=availability,
    )
    assert not result.ok
    assert result.suggested_alternatives  # at least one alternative


def test_unrelated_issues_are_filtered_out() -> None:
    # An existing block with an unknown category produces an issue; check_block
    # should ignore it because it doesn't mention the candidate.
    existing = ScheduleBlock(
        id="existing",
        title="x",
        start=_at(2026, 5, 25, 9),
        end=_at(2026, 5, 25, 10),
        category="Nonexistent",
    )
    candidate = _block("c", _at(2026, 5, 25, 12), _at(2026, 5, 25, 13))
    plan = Plan(range=WEEK, blocks=(existing,))
    result = check_block(candidate, plan, [], POLICY)
    assert result.ok
    assert all(getattr(issue, "block_id", None) != "existing" for issue in result.issues)
