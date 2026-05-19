"""Derive weekly minute targets from a task list.

Separated from ``derive_policy`` so the agent must opt in: deriving
targets is doing planning work, and the agent should be in control of
whether and how much to do.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from openschedule.core.types import Priority, TargetPriority, Task, WeeklyTarget

if TYPE_CHECKING:
    from collections.abc import Sequence

# Tasks roll up into per-category targets in priority order: a single
# critical task in a category promotes the category's target priority to
# `must`, a high task promotes to `should`, and the rest stay at `nice`.
_TARGET_PRIORITY_BY_TASK_PRIORITY: dict[Priority, TargetPriority] = {
    "critical": "must",
    "high": "should",
    "medium": "nice",
    "low": "nice",
}

_TARGET_PRIORITY_RANK: dict[TargetPriority, int] = {"must": 3, "should": 2, "nice": 1}


def derive_weekly_targets(tasks: Sequence[Task]) -> tuple[WeeklyTarget, ...]:
    """Aggregate per-task minute requests into per-category weekly targets.

    A task contributes minutes to its category's target if it has either
    ``desired_total_minutes`` or both ``desired_occurrences`` and
    ``estimated_minutes``. Tasks with no category produce no target.

    The category's target priority is the strongest individual task
    priority that appears in that category.
    """
    aggregated: dict[str, _Accumulator] = {}
    for task in tasks:
        if task.category is None:
            continue
        contribution = _task_contribution(task)
        if contribution is None:
            continue
        existing = aggregated.setdefault(task.category, _Accumulator())
        existing.add(contribution, task.priority)

    return tuple(
        WeeklyTarget(category=category, target_minutes=acc.minutes, priority=acc.priority)
        for category, acc in aggregated.items()
    )


def _task_contribution(task: Task) -> int | None:
    if task.desired_total_minutes is not None:
        return task.desired_total_minutes
    if task.desired_occurrences is not None and task.estimated_minutes is not None:
        return task.desired_occurrences * task.estimated_minutes
    return None


class _Accumulator:
    __slots__ = ("minutes", "priority")

    def __init__(self) -> None:
        self.minutes: int = 0
        self.priority: TargetPriority = "nice"

    def add(self, minutes: int, task_priority: Priority) -> None:
        self.minutes += minutes
        candidate = _TARGET_PRIORITY_BY_TASK_PRIORITY[task_priority]
        if _TARGET_PRIORITY_RANK[candidate] > _TARGET_PRIORITY_RANK[self.priority]:
            self.priority = candidate
