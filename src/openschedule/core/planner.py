"""Place every task into a complete, validated plan in one call."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from openschedule.core.placement import suggest_placements
from openschedule.core.prepare import prepare_schedule
from openschedule.core.tasks import next_block_minutes, requested_minutes, scheduled_minutes
from openschedule.core.types import Plan, ScheduleBlock, ScheduleResult, UnplacedTask
from openschedule.core.validate import validate_plan

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date, datetime

    from openschedule.core.types import (
        BusyWindow,
        DoctrineName,
        PolicyOverrides,
        RankedSlot,
        Task,
        TimeRange,
        UnplacedReason,
    )

_PRIORITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}

# Candidates scanned per block, so repeated tasks can find a fresh day.
_CANDIDATES_PER_BLOCK = 50


def plan_schedule(
    tasks: Sequence[Task],
    busy: Sequence[BusyWindow],
    range: TimeRange,
    timezone: str,
    doctrine: DoctrineName = "default",
    overrides: PolicyOverrides | None = None,
    fixed_blocks: Sequence[ScheduleBlock] = (),
) -> ScheduleResult:
    """Place every task and return the plan, what didn't fit, and its validation.

    Tasks go in dependency order, earliest deadline first, then by priority.
    Each block takes the best slot ``suggest_placements`` offers, breaking
    ties toward the lightest day; repeated tasks prefer days they don't
    occupy yet. ``fixed_blocks``, such as
    blocks already done or pinned by the user, are kept as-is and count
    toward their tasks.
    """
    context = prepare_schedule(tasks, busy, range, timezone, doctrine=doctrine, overrides=overrides)
    tz = ZoneInfo(context.policy.timezone)
    blocks = list(fixed_blocks)
    unplaced: list[UnplacedTask] = []
    ordered, cyclic = _placement_order(context.tasks)

    for task in ordered:
        missing = [p for p in task.depends_on if p in {u.task_id for u in unplaced}]
        if missing:
            unplaced.append(
                _unplaced(task, blocks, "prereq_unplaced", f"Place {', '.join(missing)} first.")
            )
            continue
        while next_block_minutes(task, blocks) is not None:
            plan = Plan(range=range, blocks=tuple(blocks))
            slots = suggest_placements(
                task, context.availability, context.policy, plan, limit=_CANDIDATES_PER_BLOCK
            )
            if not slots:
                break
            slot = _pick(task, slots, blocks, tz)
            blocks.append(
                ScheduleBlock(
                    id=_next_id(task.id, blocks),
                    title=task.title,
                    category=task.category,
                    task_id=task.id,
                    start=slot.start,
                    end=slot.end,
                )
            )
        if next_block_minutes(task, blocks) is not None:
            unplaced.append(_unplaced(task, blocks, "no_slot", _no_slot_fix(task, blocks)))

    unplaced.extend(
        _unplaced(task, blocks, "dependency_cycle", "Remove the circular depends_on.")
        for task in cyclic
    )
    plan = Plan(range=range, blocks=tuple(sorted(blocks, key=lambda b: (b.start, b.id))))
    return ScheduleResult(
        policy=context.policy,
        plan=plan,
        unplaced=tuple(unplaced),
        feasibility=context.feasibility,
        validation=validate_plan(plan, busy, context.policy, context.tasks),
    )


def _placement_order(tasks: Sequence[Task]) -> tuple[list[Task], list[Task]]:
    """Topological order with the most urgent ready task first; returns the
    ordered tasks and any left over by a dependency cycle."""
    by_id = {t.id: t for t in tasks}
    pending = {t.id: {d for d in t.depends_on if d in by_id} for t in tasks}
    ordered: list[Task] = []
    while ready := [by_id[i] for i, deps in pending.items() if not deps]:
        task = min(ready, key=_urgency)
        ordered.append(task)
        del pending[task.id]
        for deps in pending.values():
            deps.discard(task.id)
    return ordered, [by_id[i] for i in pending]


def _urgency(task: Task) -> tuple[bool, float, int, str]:
    deadline = task.deadline.timestamp() if task.deadline else 0.0
    return (task.deadline is None, deadline, _PRIORITY_RANK[task.priority], task.id)


def _pick(
    task: Task, slots: Sequence[RankedSlot], blocks: Sequence[ScheduleBlock], tz: ZoneInfo
) -> RankedSlot:
    """Best-scoring slot, on a day the task doesn't occupy yet if it repeats,
    with ties going to the lightest day and then the earliest start."""

    def day(when: datetime) -> date:
        return when.astimezone(tz).date()

    if task.desired_occurrences is not None:
        used = {day(b.start) for b in blocks if b.task_id == task.id}
        slots = [s for s in slots if day(s.start) not in used] or slots
    load: Counter[date] = Counter()
    for block in blocks:
        load[day(block.start)] += block.duration_minutes
    best = max(s.score for s in slots)
    return min((s for s in slots if s.score == best), key=lambda s: (load[day(s.start)], s.start))


def _next_id(task_id: str, blocks: Sequence[ScheduleBlock]) -> str:
    taken = {b.id for b in blocks}
    n = 1
    while f"{task_id}-{n}" in taken:
        n += 1
    return f"{task_id}-{n}"


def _no_slot_fix(task: Task, blocks: Sequence[ScheduleBlock]) -> str:
    missing = requested_minutes(task) - scheduled_minutes(task, blocks)
    deadline = f" before {task.deadline.isoformat()}" if task.deadline else ""
    return f"Free up {missing}m{deadline}, shorten the task, or relax its constraints."


def _unplaced(
    task: Task,
    blocks: Sequence[ScheduleBlock],
    reason: UnplacedReason,
    suggested_fix: str,
) -> UnplacedTask:
    return UnplacedTask(
        task_id=task.id,
        reason=reason,
        scheduled_minutes=scheduled_minutes(task, blocks),
        requested_minutes=requested_minutes(task),
        suggested_fix=suggested_fix,
    )
