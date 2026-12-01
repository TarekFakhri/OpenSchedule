"""Place every task into a complete, validated plan in one call."""

from __future__ import annotations

from collections import Counter
from itertools import repeat
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from openschedule.core.check import check_block
from openschedule.core.placement import suggest_placements
from openschedule.core.prepare import prepare_schedule
from openschedule.core.tasks import next_block_minutes, requested_minutes, scheduled_minutes
from openschedule.core.types import (
    Plan,
    ScheduleBlock,
    ScheduleChanges,
    ScheduleResult,
    TimeRange,
    UnplacedTask,
)
from openschedule.core.validate import validate_plan

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date, datetime

    from openschedule.core.types import (
        BusyWindow,
        DoctrineName,
        PolicyOverrides,
        RankedSlot,
        ScheduleContext,
        Task,
        UnplacedReason,
        ValidationResult,
    )

_PRIORITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}

# Candidates scanned per block, so repeated tasks can find a fresh day.
_CANDIDATES_PER_BLOCK = 50
# Kept blocks can break ordering once their prereqs move; each pass releases those.
_KEEP_PASSES = 3


def plan_schedule(
    tasks: Sequence[Task],
    busy: Sequence[BusyWindow],
    range: TimeRange,
    timezone: str,
    doctrine: DoctrineName = "default",
    overrides: PolicyOverrides | None = None,
    fixed_blocks: Sequence[ScheduleBlock] = (),
    movable_blocks: Sequence[ScheduleBlock] = (),
    now: datetime | None = None,
) -> ScheduleResult:
    """Place every task and return the plan, the calendar changes, and what didn't fit.

    Describe the calendar as it is: ``busy`` for other commitments,
    ``fixed_blocks`` for task blocks that must stay, and ``movable_blocks``
    for an earlier plan's blocks. A movable block stays put while it still
    fits and is still needed; otherwise it is removed and its time placed
    again. Nothing new starts before ``now``, and blocks already under way
    are kept.

    Tasks go in dependency order, earliest deadline first, then by priority.
    Each block takes the best ``suggest_placements`` slot, breaking ties
    toward the lightest day; repeated tasks prefer days they don't occupy.
    """
    if now is not None and now >= range.end:
        raise ValueError("now must be before the end of range")
    window = range if now is None or now <= range.start else TimeRange(start=now, end=range.end)
    context = prepare_schedule(
        tasks, busy, window, timezone, doctrine=doctrine, overrides=overrides
    )
    started = [b for b in movable_blocks if now is not None and b.start < now]
    upcoming = [b for b in movable_blocks if b not in started]
    rejected: set[str] = set()
    for _ in repeat(None, _KEEP_PASSES):
        placed = _Placement(context, busy, window, [*fixed_blocks, *started], upcoming, rejected)
        plan = Plan(range=range, blocks=tuple(sorted(placed.blocks, key=lambda b: (b.start, b.id))))
        validation = validate_plan(plan, busy, context.policy, context.tasks)
        broken = _blocks_with_errors(validation, placed.kept)
        if not broken:
            break
        rejected |= broken

    previous = {b.id for b in movable_blocks}
    kept = {b.id for b in plan.blocks} & previous
    return ScheduleResult(
        policy=context.policy,
        plan=plan,
        changes=ScheduleChanges(
            kept=tuple(sorted(kept)),
            removed=tuple(sorted(previous - kept)),
            added=tuple(b for b in plan.blocks if b.id not in previous and b not in fixed_blocks),
        ),
        unplaced=tuple(placed.unplaced),
        feasibility=context.feasibility,
        validation=validation,
    )


class _Placement:
    """One pass: keep what still fits, then place what remains."""

    def __init__(
        self,
        context: ScheduleContext,
        busy: Sequence[BusyWindow],
        window: TimeRange,
        blocks: Sequence[ScheduleBlock],
        movable: Sequence[ScheduleBlock],
        rejected: set[str],
    ) -> None:
        self.context = context
        self.busy = busy
        self.window = window
        self.tz = ZoneInfo(context.policy.timezone)
        self.blocks = list(blocks)
        self.kept: set[str] = set()
        self.unplaced: list[UnplacedTask] = []
        self.reserved = {b.id for b in movable}
        ordered, cyclic = _placement_order(context.tasks)
        # Keep every earlier block that still fits before placing anything new,
        # so new work flows around the existing plan instead of displacing it.
        for task in ordered:
            for block in sorted(movable, key=lambda b: b.start):
                if block.task_id == task.id and block.id not in rejected:
                    self._keep(task, block)
        for task in ordered:
            self._place(task)
        self.unplaced += [
            _unplaced(t, self.blocks, "dependency_cycle", "Remove the circular depends_on.")
            for t in cyclic
        ]

    def _keep(self, task: Task, block: ScheduleBlock) -> None:
        if self._still_fits(task, block):
            self.blocks.append(block)
            self.kept.add(block.id)

    def _place(self, task: Task) -> None:
        missing = [p for p in task.depends_on if p in {u.task_id for u in self.unplaced}]
        if missing:
            fix = f"Place {', '.join(missing)} first."
            self.unplaced.append(_unplaced(task, self.blocks, "prereq_unplaced", fix))
            return
        while next_block_minutes(task, self.blocks) is not None:
            plan = Plan(range=self.window, blocks=tuple(self.blocks))
            policy = self.context.policy
            slots = suggest_placements(
                task, self.context.availability, policy, plan, limit=_CANDIDATES_PER_BLOCK
            )
            if not slots:
                break
            slot = _pick(task, slots, self.blocks, self.tz)
            self.blocks.append(
                ScheduleBlock(
                    id=_next_id(task.id, [*self.blocks], self.reserved),
                    title=task.title,
                    category=task.category,
                    task_id=task.id,
                    start=slot.start,
                    end=slot.end,
                )
            )
        if next_block_minutes(task, self.blocks) is not None:
            self.unplaced.append(
                _unplaced(task, self.blocks, "no_slot", _no_slot_fix(task, self.blocks))
            )

    def _still_fits(self, task: Task, block: ScheduleBlock) -> bool:
        needed = next_block_minutes(task, self.blocks)
        if needed is None or block.duration_minutes > requested_minutes(task) - scheduled_minutes(
            task, self.blocks
        ):
            return False
        if block.start < self.window.start or block.end > self.window.end:
            return False
        plan = Plan(range=self.window, blocks=tuple(self.blocks))
        return check_block(block, plan, self.busy, self.context.policy, self.context.tasks).ok


def _blocks_with_errors(validation: ValidationResult, ids: set[str]) -> set[str]:
    flagged: set[str] = set()
    for issue in validation.issues:
        if issue.severity == "error":
            flagged |= {getattr(issue, "block_id", ""), getattr(issue, "other_block_id", "")}
    return flagged & ids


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


def _next_id(task_id: str, blocks: Sequence[ScheduleBlock], reserved: set[str]) -> str:
    taken = {b.id for b in blocks} | reserved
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
