"""Place every task into a complete, validated plan in one call."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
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
from openschedule.core.validate import validate_with_policy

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
# Each extra pass repairs the last one: it releases kept blocks that broke
# ordering, gives prerequisites an earlier deadline so their dependents have
# room, and places tasks that found no room ahead of the rest.
_PASSES = 8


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
    When not everything fits, lower-priority work is left out first. Each
    block takes the best ``suggest_placements`` slot, breaking ties toward
    the lightest day; repeated tasks prefer days they don't occupy.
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
    due: dict[str, datetime] = {}
    first: set[str] = set()
    best: tuple[_Placement, Plan, ValidationResult] | None = None
    for _ in repeat(None, _PASSES):
        attempt = tuple(_due_by(t, due.get(t.id)) for t in context.tasks)
        placed = _Placement(
            context, attempt, busy, window, [*fixed_blocks, *started], upcoming, rejected, first
        )
        plan = Plan(range=range, blocks=tuple(sorted(placed.blocks, key=lambda b: (b.start, b.id))))
        validation = validate_with_policy(plan, busy, context.policy, context.tasks)
        broken = _blocks_with_errors(validation, placed.kept)
        if broken:
            rejected |= broken
            continue
        if best is None or placed.shortfall < best[0].shortfall:
            best = (placed, plan, validation)
        earlier = placed.prereq_deadlines()
        stuck = {u.task_id for u in placed.unplaced if u.reason == "no_slot"} - first
        if not stuck and all(due.get(k) == v for k, v in earlier.items()):
            break
        due |= earlier
        first |= stuck
    if best is not None:
        placed, plan, validation = best

    plan, changes = _diff(plan, movable_blocks, fixed_blocks)
    if changes.moved:
        validation = validate_with_policy(plan, busy, context.policy, context.tasks)
    return ScheduleResult(
        changes=changes,
        unplaced=tuple(placed.unplaced),
        feasibility=context.feasibility,
        validation=validation,
    )


class _Placement:
    """One pass: keep what still fits, then place what remains."""

    def __init__(
        self,
        context: ScheduleContext,
        tasks: Sequence[Task],
        busy: Sequence[BusyWindow],
        window: TimeRange,
        blocks: Sequence[ScheduleBlock],
        movable: Sequence[ScheduleBlock],
        rejected: set[str],
        first: set[str],
    ) -> None:
        self.context = context
        self.busy = busy
        self.window = window
        self.tz = ZoneInfo(context.policy.timezone)
        self.blocks = list(blocks)
        self.kept: set[str] = set()
        self.unplaced: list[UnplacedTask] = []
        self.reserved = {b.id for b in movable}
        self.original = {t.id: t for t in context.tasks}
        policy = context.policy
        self.gap = timedelta(minutes=policy.min_break_minutes + policy.transition_buffer_minutes)
        self.tasks = {t.id: t for t in tasks}
        ordered, cyclic = _placement_order(tasks, first)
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

    @property
    def shortfall(self) -> tuple[int, ...]:
        """Unplaced minutes per priority, most important first, so attempts
        compare by what they leave out of the highest priority."""
        missing = [0] * len(_PRIORITY_RANK)
        for u in self.unplaced:
            missing[_PRIORITY_RANK[self.tasks[u.task_id].priority]] += (
                u.requested_minutes - u.scheduled_minutes
            )
        return tuple(missing)

    def prereq_deadlines(self) -> dict[str, datetime]:
        """For each dependent that found no room, the latest its prerequisites may
        end so it can still start in its latest open slot."""
        out: dict[str, datetime] = {}
        for missing in (u for u in self.unplaced if u.reason == "no_slot"):
            task = self.tasks[missing.task_id]
            if not task.depends_on:
                continue
            others = tuple(b for b in self.blocks if b.task_id not in {task.id, *task.depends_on})
            slots = suggest_placements(
                task.model_copy(update={"depends_on": ()}),
                self.context.availability,
                self.context.policy,
                Plan(range=self.window, blocks=others),
                limit=_CANDIDATES_PER_BLOCK,
            )
            if slots:
                latest = max(s.start for s in slots) - self.gap
                for prereq in task.depends_on:
                    out[prereq] = min(out.get(prereq, latest), latest)
        return out

    def _keep(self, task: Task, block: ScheduleBlock) -> None:
        if self._still_fits(task, block):
            self.blocks.append(block)
            self.kept.add(block.id)

    def _place(self, task: Task) -> None:
        missing = [p for p in task.depends_on if p in {u.task_id for u in self.unplaced}]
        if missing:
            fix = f"Place {', '.join(missing)} first."
            self.unplaced.append(
                _unplaced(self.original[task.id], self.blocks, "prereq_unplaced", fix)
            )
            return
        task = self._before_dependents(task)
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
            original = self.original[task.id]
            self.unplaced.append(
                _unplaced(
                    original, self.blocks, "no_slot", _no_slot_fix(original, self.blocks, self.gap)
                )
            )

    def _before_dependents(self, task: Task) -> Task:
        """Due in time for the earliest kept block of any task depending on it."""
        dependents = {t.id for t in self.tasks.values() if task.id in t.depends_on}
        starts = [b.start for b in self.blocks if b.task_id in dependents]
        if not starts:
            return task
        return _due_by(task, min(starts) - self.gap)

    def _still_fits(self, task: Task, block: ScheduleBlock) -> bool:
        remaining = requested_minutes(task) - scheduled_minutes(task, self.blocks)
        if block.duration_minutes > remaining:
            return False
        if block.start < self.window.start or block.end > self.window.end:
            return False
        plan = Plan(range=self.window, blocks=tuple(self.blocks))
        check = check_block(block, plan, self.busy, self.context.policy, self.context.tasks)
        # A prerequisite displaced by the change has no blocks yet; keep the
        # dependent provisionally and let validation release it if order breaks.
        return not any(
            issue.severity == "error"
            and not (issue.code == "prereq_violation" and issue.reason == "prereq_unscheduled")
            for issue in check.issues
        )


def _diff(
    plan: Plan, movable: Sequence[ScheduleBlock], fixed: Sequence[ScheduleBlock]
) -> tuple[Plan, ScheduleChanges]:
    """Compare ``plan`` with the earlier blocks. A task's new block takes over
    the id of a block the task lost, so the calendar can move that event
    instead of deleting it and creating another."""
    earlier = {b.id for b in movable}
    lost = sorted((b for b in movable if b.id not in {p.id for p in plan.blocks}), key=_when)
    renamed: dict[str, ScheduleBlock] = {}
    for block in plan.blocks:
        if block.id in earlier or block in fixed:
            continue
        old = next((b for b in lost if b.task_id is not None and b.task_id == block.task_id), None)
        if old is not None:
            lost.remove(old)
            renamed[block.id] = block.model_copy(update={"id": old.id})
    blocks = tuple(renamed.get(b.id, b) for b in plan.blocks)
    unmoved = {b.id for b in blocks if b.id in earlier and b in movable}
    return plan.model_copy(update={"blocks": blocks}), ScheduleChanges(
        kept=tuple(sorted(unmoved)),
        moved=tuple(b for b in blocks if b.id in earlier and b.id not in unmoved),
        removed=tuple(sorted(b.id for b in lost)),
        added=tuple(b for b in blocks if b.id not in earlier and b not in fixed),
    )


def _when(block: ScheduleBlock) -> tuple[datetime, str]:
    return (block.start, block.id)


def _due_by(task: Task, deadline: datetime | None) -> Task:
    if deadline is None or (task.deadline is not None and task.deadline <= deadline):
        return task
    return task.model_copy(update={"deadline": deadline})


def _blocks_with_errors(validation: ValidationResult, ids: set[str]) -> set[str]:
    flagged: set[str] = set()
    for issue in validation.issues:
        if issue.severity == "error":
            flagged |= {getattr(issue, "block_id", ""), getattr(issue, "other_block_id", "")}
    return flagged & ids


def _placement_order(tasks: Sequence[Task], first: set[str]) -> tuple[list[Task], list[Task]]:
    """Topological order with the most urgent ready task first, tasks in
    ``first`` ahead of the rest; returns the ordered tasks and any left over
    by a dependency cycle."""
    by_id = {t.id: t for t in tasks}
    pending = {t.id: {d for d in t.depends_on if d in by_id} for t in tasks}
    ordered: list[Task] = []
    while ready := [by_id[i] for i, deps in pending.items() if not deps]:
        task = min(ready, key=lambda t: (t.id not in first, *_urgency(t)))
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
    """Best-scoring slot, on a day the task doesn't occupy yet if it repeats
    and one is offered, with ties going to the lightest day and then the
    earliest start."""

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


def _no_slot_fix(task: Task, blocks: Sequence[ScheduleBlock], gap: timedelta) -> str:
    missing = requested_minutes(task) - scheduled_minutes(task, blocks)
    deadline = f" before {task.deadline.isoformat()}" if task.deadline else ""
    breaks = f" plus the {gap // timedelta(minutes=1)}m break between blocks" if gap else ""
    return f"Free up {missing}m{deadline}{breaks}, shorten the task, or relax its constraints."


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
