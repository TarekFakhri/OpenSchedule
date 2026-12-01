"""Tests for ``plan_schedule``."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from openschedule import core
from openschedule.core.types import BusyWindow, ScheduleBlock, ScheduleResult, Task, TimeRange

TZ = "America/New_York"
NYC = ZoneInfo(TZ)


def _at(day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=NYC)


def _busy(day: int, start: int, end: int, title: str) -> BusyWindow:
    return BusyWindow(start=_at(day, start), end=_at(day, end), title=title)


WEEK = TimeRange(start=_at(7), end=_at(14))
BUSY = (
    _busy(7, 13, 14, "1:1"),
    _busy(8, 9, 12, "Workshop"),
    _busy(9, 14, 15, "Dentist"),
    _busy(10, 15, 16, "Q4 review"),
    _busy(11, 9, 17, "Offsite"),
    _busy(12, 19, 22, "Concert"),
)
TASKS = (
    Task(
        id="slides",
        title="Q4 slides",
        category="Work",
        estimated_minutes=240,
        splittable=True,
        priority="high",
        deadline=_at(10, 15),
    ),
    Task(
        id="rehearse",
        title="Rehearse",
        category="Work",
        estimated_minutes=60,
        deadline=_at(10, 15),
        depends_on=("slides",),
    ),
    Task(
        id="taxes", title="Taxes", estimated_minutes=90, priority="critical", deadline=_at(11, 17)
    ),
    Task(id="gym", title="Gym", estimated_minutes=60, desired_occurrences=3, preference="morning"),
    Task(id="mom", title="Call Mom", estimated_minutes=30),
)


def _plan(fixed_blocks: tuple[ScheduleBlock, ...] = ()) -> ScheduleResult:
    return core.plan_schedule(TASKS, BUSY, WEEK, TZ, doctrine="buffered", fixed_blocks=fixed_blocks)


def _blocks(result: ScheduleResult, task_id: str) -> list[ScheduleBlock]:
    return [b for b in result.plan.blocks if b.task_id == task_id]


def test_plans_the_whole_week_without_errors_or_warnings() -> None:
    result = _plan()
    assert result.unplaced == ()
    assert result.validation.valid
    assert [i.code for i in result.validation.issues if i.severity != "info"] == []
    assert all(c.fully_covered for c in result.validation.coverage)


def test_splits_and_orders_dependent_work() -> None:
    result = _plan()
    slides = _blocks(result, "slides")
    [rehearsal] = _blocks(result, "rehearse")
    assert sum(b.duration_minutes for b in slides) == 240
    assert max(b.duration_minutes for b in slides) <= 60
    assert rehearsal.start >= max(b.end for b in slides)
    assert rehearsal.end <= _at(10, 15)


def test_spreads_occurrences_across_days_in_the_preferred_band() -> None:
    gym = _blocks(_plan(), "gym")
    assert len({b.start.date() for b in gym}) == 3
    assert all(b.start.hour < 12 for b in gym)


def test_is_deterministic() -> None:
    assert _plan() == _plan()


def test_fixed_blocks_are_kept_and_count_toward_their_task() -> None:
    done = ScheduleBlock(
        id="slides-done", title="Q4 slides", task_id="slides", start=_at(7, 8), end=_at(7, 11)
    )
    result = _plan(fixed_blocks=(done,))
    assert done in result.plan.blocks
    assert sum(b.duration_minutes for b in _blocks(result, "slides")) == 240


def test_reports_what_does_not_fit_and_its_dependents() -> None:
    tasks = (
        Task(id="big", title="Big", estimated_minutes=600, deadline=_at(7, 12)),
        Task(id="after", title="After", estimated_minutes=30, depends_on=("big",)),
    )
    result = core.plan_schedule(tasks, BUSY, WEEK, TZ)
    reasons = {u.task_id: u.reason for u in result.unplaced}
    assert reasons == {"big": "no_slot", "after": "prereq_unplaced"}
    assert _blocks(result, "big") == []


def test_reports_dependency_cycles() -> None:
    tasks = (
        Task(id="a", title="A", estimated_minutes=30, depends_on=("b",)),
        Task(id="b", title="B", estimated_minutes=30, depends_on=("a",)),
    )
    result = core.plan_schedule(tasks, (), WEEK, TZ)
    assert {u.reason for u in result.unplaced} == {"dependency_cycle"}
