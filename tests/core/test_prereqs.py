"""Tests for Task.depends_on and prereq validation."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from openschedule.core.availability import compute_availability_windows
from openschedule.core.placement import suggest_placements
from openschedule.core.policy import derive_policy
from openschedule.core.types import (
    Plan,
    ScheduleBlock,
    Task,
    TimeRange,
)
from openschedule.core.validate import validate_with_policy

NYC = ZoneInfo("America/New_York")


def _at(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=NYC)


WEEK = TimeRange(start=_at(2026, 5, 25), end=_at(2026, 6, 1))
POLICY = derive_policy(timezone="America/New_York")


def _block(
    bid: str, start: datetime, end: datetime, *, task_id: str | None = None
) -> ScheduleBlock:
    return ScheduleBlock(id=bid, title=bid, start=start, end=end, task_id=task_id)


# ---------------------------------------------------------------------------
# Validate
# ---------------------------------------------------------------------------


def test_no_violation_when_prereq_finishes_before_dependent_starts() -> None:
    tasks = [
        Task(id="a", title="prereq"),
        Task(id="b", title="dependent", depends_on=("a",)),
    ]
    plan = Plan(
        range=WEEK,
        blocks=(
            _block("ba", _at(2026, 5, 25, 9), _at(2026, 5, 25, 10), task_id="a"),
            _block("bb", _at(2026, 5, 25, 11), _at(2026, 5, 25, 12), task_id="b"),
        ),
    )
    result = validate_with_policy(plan, [], POLICY, tasks)
    assert all(issue.code != "prereq_violation" for issue in result.issues)


def test_violation_when_dependent_starts_before_prereq_ends() -> None:
    tasks = [
        Task(id="a", title="prereq"),
        Task(id="b", title="dependent", depends_on=("a",)),
    ]
    plan = Plan(
        range=WEEK,
        blocks=(
            _block("ba", _at(2026, 5, 25, 11), _at(2026, 5, 25, 12), task_id="a"),
            _block("bb", _at(2026, 5, 25, 9), _at(2026, 5, 25, 10), task_id="b"),
        ),
    )
    result = validate_with_policy(plan, [], POLICY, tasks)
    [issue] = [i for i in result.issues if i.code == "prereq_violation"]
    assert issue.severity == "error"
    assert issue.task_id == "b"
    assert issue.prereq_task_id == "a"
    assert issue.reason == "prereq_after_block"
    assert not result.valid


def test_violation_when_prereq_unscheduled() -> None:
    tasks = [
        Task(id="a", title="prereq"),
        Task(id="b", title="dependent", depends_on=("a",)),
    ]
    plan = Plan(
        range=WEEK,
        blocks=(_block("bb", _at(2026, 5, 25, 9), _at(2026, 5, 25, 10), task_id="b"),),
    )
    result = validate_with_policy(plan, [], POLICY, tasks)
    [issue] = [i for i in result.issues if i.code == "prereq_violation"]
    assert issue.reason == "prereq_unscheduled"
    assert issue.task_id == "b"
    assert issue.prereq_task_id == "a"


def test_multiple_prereqs_take_max_end() -> None:
    tasks = [
        Task(id="a1", title="p1"),
        Task(id="a2", title="p2"),
        Task(id="b", title="dep", depends_on=("a1", "a2")),
    ]
    plan = Plan(
        range=WEEK,
        blocks=(
            _block("ba1", _at(2026, 5, 25, 9), _at(2026, 5, 25, 10), task_id="a1"),
            _block("ba2", _at(2026, 5, 25, 11), _at(2026, 5, 25, 12), task_id="a2"),
            # Starts at 11:30, before a2 ends at 12:00.
            _block("bb", _at(2026, 5, 25, 11, 30), _at(2026, 5, 25, 12, 30), task_id="b"),
        ),
    )
    result = validate_with_policy(plan, [], POLICY, tasks)
    violations = [i for i in result.issues if i.code == "prereq_violation"]
    assert len(violations) == 1
    assert violations[0].prereq_task_id == "a2"


def test_split_prereq_uses_latest_block_end() -> None:
    # Prereq 'a' has two blocks; the second one (later) is what counts.
    tasks = [
        Task(id="a", title="splittable prereq"),
        Task(id="b", title="dep", depends_on=("a",)),
    ]
    plan = Plan(
        range=WEEK,
        blocks=(
            _block("ba1", _at(2026, 5, 25, 9), _at(2026, 5, 25, 10), task_id="a"),
            _block("ba2", _at(2026, 5, 25, 14), _at(2026, 5, 25, 15), task_id="a"),
            _block("bb", _at(2026, 5, 25, 11), _at(2026, 5, 25, 12), task_id="b"),
        ),
    )
    result = validate_with_policy(plan, [], POLICY, tasks)
    [issue] = [i for i in result.issues if i.code == "prereq_violation"]
    assert "15:00" in issue.details


# ---------------------------------------------------------------------------
# Placement
# ---------------------------------------------------------------------------


def test_suggest_placements_filters_windows_before_prereqs() -> None:
    tasks_with_prereq = Task(id="b", title="dep", estimated_minutes=60, depends_on=("a",))
    a_block = _block("ba", _at(2026, 5, 25, 14), _at(2026, 5, 25, 15), task_id="a")
    plan = Plan(range=WEEK, blocks=(a_block,))
    windows = compute_availability_windows([], WEEK, POLICY)
    placements = suggest_placements(tasks_with_prereq, windows, POLICY, current_plan=plan, limit=20)
    for slot in placements:
        # Slot starts on Mon must start at-or-after 15:00; slots on later
        # days are unconstrained by this prereq.
        if slot.start.date() == _at(2026, 5, 25).date():
            assert slot.start >= _at(2026, 5, 25, 15)


def test_suggest_placements_no_constraint_when_no_prereq() -> None:
    """Without `depends_on`, suggest_placements should return the same
    Tuesday placements regardless of when the agent has scheduled task A."""
    task = Task(id="b", title="dep", estimated_minutes=60)  # no depends_on
    plan_with_a = Plan(
        range=WEEK,
        blocks=(_block("ba", _at(2026, 5, 25, 14), _at(2026, 5, 25, 15), task_id="a"),),
    )
    windows = compute_availability_windows([], WEEK, POLICY)
    with_a = suggest_placements(task, windows, POLICY, current_plan=plan_with_a, limit=20)
    # Tuesday and later placements are not affected by Monday's 14:00 block.
    tuesday_slots = [s for s in with_a if s.start.date() == _at(2026, 5, 26).date()]
    assert tuesday_slots, "expected at least one Tuesday placement"


def test_suggest_placements_no_constraint_when_prereq_unscheduled() -> None:
    # If the prereq has no block, we don't filter windows; the agent should
    # discover via validate_plan that the prereq is missing.
    task = Task(id="b", title="dep", estimated_minutes=60, depends_on=("a",))
    plan = Plan(range=WEEK)
    windows = compute_availability_windows([], WEEK, POLICY)
    placements = suggest_placements(task, windows, POLICY, current_plan=plan, limit=20)
    assert len(placements) > 0
