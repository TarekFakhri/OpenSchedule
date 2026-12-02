"""Tests for ``plan_schedule``."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from openschedule import core
from openschedule.core.types import (
    BusyWindow,
    Plan,
    PolicyOverrides,
    ScheduleBlock,
    ScheduleResult,
    Task,
    TimeRange,
    UnavailableHours,
)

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
    return [b for b in result.changes.added if b.task_id == task_id]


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


def test_fixed_blocks_count_toward_their_task_and_never_change() -> None:
    done = ScheduleBlock(
        id="slides-done", title="Q4 slides", task_id="slides", start=_at(7, 8), end=_at(7, 11)
    )
    result = _plan(fixed_blocks=(done,))
    assert done not in result.changes.added
    assert sum(b.duration_minutes for b in _blocks(result, "slides")) == 60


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


# ---------------------------------------------------------------------------
# Re-planning from the calendar as it is
# ---------------------------------------------------------------------------

WED_NOON = _at(9, 12)


def _replan(
    tasks: tuple[Task, ...] = TASKS,
    busy: tuple[BusyWindow, ...] = BUSY,
    movable: tuple[ScheduleBlock, ...] = (),
) -> ScheduleResult:
    return core.plan_schedule(
        tasks, busy, WEEK, TZ, doctrine="buffered", movable_blocks=movable, now=WED_NOON
    )


def _earlier_plan() -> tuple[ScheduleBlock, ...]:
    return _plan().changes.added


def test_nothing_new_starts_before_now() -> None:
    result = _replan(movable=_earlier_plan())
    assert all(b.start >= WED_NOON for b in result.changes.added)


def test_unchanged_calendar_keeps_every_future_block() -> None:
    earlier = _earlier_plan()
    result = _replan(movable=earlier)
    assert result.changes.removed == ()
    assert result.changes.added == ()
    assert set(result.changes.kept) == {b.id for b in earlier}


def test_new_meeting_moves_only_the_block_it_hits() -> None:
    earlier = _earlier_plan()
    target = next(b for b in earlier if b.start > WED_NOON)
    meeting = BusyWindow(start=target.start, end=target.end, title="Escalation")
    result = _replan(busy=(*BUSY, meeting), movable=earlier)
    assert (result.changes.removed, result.changes.added) == ((), ())
    [moved] = result.changes.moved
    assert moved.id == target.id
    assert moved.start != target.start
    assert moved.duration_minutes == target.duration_minutes
    assert set(result.changes.kept) == {b.id for b in earlier} - {target.id}
    assert result.validation.valid


def test_more_time_adds_blocks_on_top_of_the_kept_ones() -> None:
    earlier = _earlier_plan()
    longer = tuple(
        t.model_copy(update={"estimated_minutes": 300}) if t.id == "slides" else t for t in TASKS
    )
    result = _replan(tasks=longer, movable=earlier)
    assert result.changes.removed == ()
    assert sum(b.duration_minutes for b in result.changes.added if b.task_id == "slides") == 60


def test_dropped_task_loses_its_future_blocks() -> None:
    earlier = _earlier_plan()
    result = _replan(tasks=tuple(t for t in TASKS if t.id != "mom"), movable=earlier)
    mom = {b.id for b in earlier if b.task_id == "mom" and b.start >= WED_NOON}
    assert mom
    assert set(result.changes.removed) == mom


def test_new_block_ids_never_reuse_earlier_ones() -> None:
    earlier = _earlier_plan()
    longer = tuple(
        t.model_copy(update={"estimated_minutes": 300}) if t.id == "slides" else t for t in TASKS
    )
    result = _replan(tasks=longer, movable=earlier)
    assert result.changes.added
    assert not {b.id for b in result.changes.added} & {b.id for b in earlier}


def test_shrinking_a_task_removes_blocks_rather_than_moving_them() -> None:
    earlier = _earlier_plan()
    shorter = tuple(
        t.model_copy(update={"estimated_minutes": 60}) if t.id == "slides" else t for t in TASKS
    )
    result = _replan(tasks=shorter, movable=earlier)
    assert result.changes.moved == ()
    assert result.changes.removed


def test_now_must_fall_inside_the_range() -> None:
    with pytest.raises(ValueError, match="now"):
        core.plan_schedule(TASKS, BUSY, WEEK, TZ, now=WEEK.end)


def test_urgent_task_flows_around_the_existing_plan() -> None:
    earlier = _earlier_plan()
    urgent = Task(
        id="hotfix", title="Hotfix", estimated_minutes=45, priority="critical", deadline=_at(9, 21)
    )
    result = _replan(tasks=(*TASKS, urgent), movable=earlier)
    assert result.changes.removed == ()
    assert [b.task_id for b in result.changes.added] == ["hotfix"]


# ---------------------------------------------------------------------------
# Regressions found by the eval's perfect-translation ceiling
# ---------------------------------------------------------------------------

MONDAY = TimeRange(start=_at(7), end=_at(8))


def test_split_tasks_never_leave_a_runt_block() -> None:
    report = Task(
        id="report",
        title="Report",
        estimated_minutes=240,
        splittable=True,
        min_block_minutes=45,
        max_block_minutes=90,
    )
    result = core.plan_schedule((report,), (), WEEK, TZ)
    assert all(45 <= b.duration_minutes <= 90 for b in result.changes.added)
    assert sum(b.duration_minutes for b in result.changes.added) == 240


def test_prerequisite_moves_earlier_to_make_room_for_its_dependent() -> None:
    evening = TimeRange(start=_at(7, 16), end=_at(7, 19))
    slides = Task(id="slides", title="Slides", estimated_minutes=90, preference="evening")
    rehearse = Task(id="rehearse", title="Rehearse", estimated_minutes=60, depends_on=("slides",))
    result = core.plan_schedule((slides, rehearse), (), evening, TZ)
    assert result.unplaced == ()
    assert result.validation.valid


def test_separate_days_never_doubles_up() -> None:
    gym = Task(
        id="gym", title="Gym", estimated_minutes=60, desired_occurrences=2, separate_days=True
    )
    result = core.plan_schedule((gym,), (), MONDAY, TZ)
    assert len(_blocks(result, "gym")) == 1
    assert [u.task_id for u in result.unplaced] == ["gym"]


def test_sessions_may_share_a_day_unless_told_otherwise() -> None:
    study = Task(id="study", title="Study", estimated_minutes=45, desired_occurrences=3)
    result = core.plan_schedule((study,), (), MONDAY, TZ)
    assert len(_blocks(result, "study")) == 3
    assert result.validation.valid


def test_sessions_spread_across_days_when_there_is_room() -> None:
    study = Task(id="study", title="Study", estimated_minutes=45, desired_occurrences=3)
    days = {b.start.date() for b in _blocks(core.plan_schedule((study,), (), WEEK, TZ), "study")}
    assert len(days) == 3


def test_dependent_stays_put_when_its_prerequisite_is_displaced() -> None:
    report = Task(id="report", title="Report", estimated_minutes=60)
    send = Task(id="send", title="Send", estimated_minutes=15, depends_on=("report",))
    earlier = (
        ScheduleBlock(id="r", title="Report", task_id="report", start=_at(9, 13), end=_at(9, 14)),
        ScheduleBlock(id="s", title="Send", task_id="send", start=_at(9, 20), end=_at(9, 20, 15)),
    )
    meeting = BusyWindow(start=_at(9, 13), end=_at(9, 14), title="Incident review")
    result = core.plan_schedule(
        (report, send), (meeting,), WEEK, TZ, movable_blocks=earlier, now=WED_NOON
    )
    assert [b.id for b in result.changes.moved] == ["r"]
    assert "s" in result.changes.kept


def test_plans_around_unavailable_hours() -> None:
    work = UnavailableHours(days=("mon", "tue", "wed", "thu", "fri"), start="09:00", end="17:00")
    result = core.plan_schedule(
        TASKS, BUSY, WEEK, TZ, overrides=PolicyOverrides(unavailable=(work,))
    )
    assert result.unplaced == ()
    assert result.validation.valid
    for block in result.changes.added:
        start, end = block.start.astimezone(NYC), block.end.astimezone(NYC)
        if start.weekday() < 5:
            assert end.hour <= 9 or start.hour >= 17, block


def test_drops_lower_priority_work_when_both_cannot_fit() -> None:
    day = TimeRange(start=_at(7, 8), end=_at(8))
    tasks = (
        Task(id="low", title="Low", estimated_minutes=600, priority="low", deadline=_at(7, 20)),
        Task(
            id="crit", title="Crit", estimated_minutes=600, priority="critical", deadline=_at(7, 23)
        ),
    )
    result = core.plan_schedule(tasks, (), day, TZ)
    assert [u.task_id for u in result.unplaced] == ["low"]


def test_validate_plan_agrees_with_plan_schedule() -> None:
    result = _plan()
    validation = core.validate_plan(
        Plan(range=WEEK, blocks=result.changes.added), TASKS, BUSY, TZ, doctrine="buffered"
    )
    assert validation == result.validation


def test_no_slot_fix_counts_the_break_the_block_needs() -> None:
    evening = TimeRange(start=_at(7, 18), end=_at(7, 20, 30))
    tasks = (
        Task(id="clean", title="Clean", estimated_minutes=60),
        Task(id="doc", title="Doc", estimated_minutes=30),
        Task(id="shave", title="Shave", estimated_minutes=10),
        Task(id="shower", title="Shower", estimated_minutes=10, depends_on=("shave",)),
    )
    overrides = PolicyOverrides(transition_buffer_minutes=5)
    result = core.plan_schedule(tasks, (), evening, TZ, overrides=overrides)
    [unplaced] = result.unplaced
    assert unplaced.task_id == "shower"
    assert "plus the 15m break between blocks" in unplaced.suggested_fix
    assert not result.feasibility.feasible
