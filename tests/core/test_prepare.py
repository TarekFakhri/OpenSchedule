"""Tests for ``prepare_schedule``."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from openschedule import core
from openschedule.core.types import BusyWindow, PolicyOverrides, Task, TimeRange

TZ = "America/New_York"
NYC = ZoneInfo(TZ)


def _at(day: int, hour: int = 0) -> datetime:
    return datetime(2026, 5, day, hour, tzinfo=NYC)


THREE_DAYS = TimeRange(start=_at(25), end=_at(28))
BUSY = (BusyWindow(start=_at(25, 9), end=_at(25, 17), title="Work"),)
TASKS = (
    Task(id="slides", title="Finish slides", category="Writing", estimated_minutes=180),
    Task(id="prep", title="Recital prep", estimated_minutes=240, depends_on=("slides",)),
)


def test_matches_calling_each_primitive_in_turn() -> None:
    overrides = PolicyOverrides(bedtime="23:00")
    context = core.prepare_schedule(
        TASKS, BUSY, THREE_DAYS, TZ, doctrine="ultradian", overrides=overrides
    )

    policy = core.derive_policy(TZ, "ultradian", overrides, THREE_DAYS)
    tasks = core.apply_session_hints(TASKS, "ultradian")
    availability = core.compute_availability_windows(BUSY, THREE_DAYS, policy)
    assert context.policy == policy
    assert context.tasks == tasks
    assert context.availability == availability
    assert context.feasibility == core.feasibility_report(tasks, availability, policy)


def test_surfaces_infeasibility() -> None:
    marathon = Task(id="thesis", title="Thesis", estimated_minutes=100 * 60)
    context = core.prepare_schedule((marathon,), BUSY, THREE_DAYS, TZ)
    assert not context.feasibility.feasible
    assert "insufficient_total_time" in {reason.code for reason in context.feasibility.reasons}
