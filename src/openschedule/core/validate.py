"""Validate a draft plan against busy windows, policy, and task list.

``validate_plan`` never raises; every constraint violation surfaces as
a structured :class:`ValidationIssue` with a ``code``, severity, and a
``suggested_fix``. The agent decides which severities to act on.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from openschedule.core.hints import apply_session_hints
from openschedule.core.policy import derive_policy
from openschedule.core.tasks import requested_minutes
from openschedule.core.time import (
    bedtime_limit_for,
    day_start_for,
    duration_minutes,
    is_weekend,
    unavailable_between,
    weekday_of,
)
from openschedule.core.types import (
    BedtimeViolationIssue,
    BeforeDayStartIssue,
    BusyConflictIssue,
    DeadlineMissedIssue,
    OverlapIssue,
    OversizedBlockIssue,
    PrereqViolationIssue,
    SameDayIssue,
    ShortBreakIssue,
    TaskCoverage,
    TaskUncoveredIssue,
    UnavailableConflictIssue,
    UnknownCategoryIssue,
    ValidationResult,
    WeekendCapIssue,
    WeeklyTargetExceededIssue,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date, datetime

    from openschedule.core.types import (
        BusyWindow,
        DoctrineName,
        Plan,
        Policy,
        PolicyOverrides,
        ScheduleBlock,
        Task,
        ValidationIssue,
        Weekday,
    )


def validate_plan(
    plan: Plan,
    tasks: Sequence[Task],
    busy: Sequence[BusyWindow],
    timezone: str,
    doctrine: DoctrineName = "default",
    overrides: PolicyOverrides | None = None,
) -> ValidationResult:
    """Check ``plan`` with the policy and session hints ``plan_schedule`` uses
    for the same ``timezone``, ``doctrine``, and ``overrides``."""
    policy = derive_policy(
        timezone=timezone, doctrine=doctrine, overrides=overrides, range=plan.range
    )
    return validate_with_policy(plan, busy, policy, apply_session_hints(tasks, doctrine=doctrine))


def validate_with_policy(
    plan: Plan,
    busy: Sequence[BusyWindow],
    policy: Policy,
    tasks: Sequence[Task],
) -> ValidationResult:
    """Check ``plan`` against an already resolved ``policy``."""
    issues: list[ValidationIssue] = []
    issues.extend(_overlap_issues(plan.blocks))
    issues.extend(_busy_conflict_issues(plan.blocks, busy))
    issues.extend(_unavailable_conflict_issues(plan.blocks, policy))
    issues.extend(_day_start_issues(plan.blocks, policy))
    issues.extend(_bedtime_issues(plan.blocks, policy))
    issues.extend(_short_break_issues(plan.blocks, policy))
    issues.extend(_oversized_block_issues(plan.blocks, tasks, policy))
    issues.extend(_weekend_cap_issues(plan.blocks, policy))
    issues.extend(_unknown_category_issues(plan.blocks, tasks, policy))
    issues.extend(_weekly_target_exceeded_issues(plan.blocks, policy))

    coverage = tuple(_coverage(plan.blocks, task) for task in tasks)
    issues.extend(_task_uncovered_issues(coverage))
    issues.extend(_deadline_missed_issues(plan.blocks, tasks))
    issues.extend(_prereq_violation_issues(plan.blocks, tasks))
    issues.extend(_same_day_issues(plan.blocks, tasks, policy))

    valid = not any(issue.severity == "error" for issue in issues)
    return ValidationResult(valid=valid, issues=tuple(issues), coverage=coverage)


# ---------------------------------------------------------------------------
# Overlap / busy
# ---------------------------------------------------------------------------


def _overlap_issues(blocks: Sequence[ScheduleBlock]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    sorted_blocks = sorted(blocks, key=lambda b: b.start)
    for i, b in enumerate(sorted_blocks):
        for other in sorted_blocks[i + 1 :]:
            if other.start >= b.end:
                break
            issues.append(
                OverlapIssue(
                    severity="error",
                    details=f"Block {b.id!r} overlaps block {other.id!r}.",
                    suggested_fix=(
                        f"Move {other.id!r} after {b.end.isoformat()} or shorten {b.id!r}."
                    ),
                    block_id=b.id,
                    other_block_id=other.id,
                )
            )
    return issues


def _busy_conflict_issues(
    blocks: Sequence[ScheduleBlock],
    busy: Sequence[BusyWindow],
) -> list[ValidationIssue]:
    return [
        BusyConflictIssue(
            severity="error",
            details=(
                f"Block {block.id!r} overlaps a busy window "
                f"({window.start.isoformat()} - {window.end.isoformat()})."
            ),
            suggested_fix="Move the block to a free availability window before publishing.",
            block_id=block.id,
            busy_start=window.start,
            busy_end=window.end,
        )
        for block in blocks
        for window in busy
        if block.start < window.end and window.start < block.end
    ]


# ---------------------------------------------------------------------------
# Waking day / breaks / oversize
# ---------------------------------------------------------------------------


def _unavailable_conflict_issues(
    blocks: Sequence[ScheduleBlock],
    policy: Policy,
) -> list[ValidationIssue]:
    tz = ZoneInfo(policy.timezone)
    issues: list[ValidationIssue] = []
    for block in blocks:
        for (start, end), rule in unavailable_between(
            block.start, block.end, policy.unavailable, tz
        ):
            if block.start < end and start < block.end:
                name = rule.label or "unavailable hours"
                issues.append(
                    UnavailableConflictIssue(
                        severity="error",
                        details=(
                            f"Block {block.id!r} overlaps {name} "
                            f"{start.isoformat()} to {end.isoformat()}."
                        ),
                        suggested_fix=f"Move {block.id!r} outside {rule.start}-{rule.end}.",
                        block_id=block.id,
                        unavailable_start=start,
                        unavailable_end=end,
                        label=rule.label,
                    )
                )
    return issues


def _day_start_issues(
    blocks: Sequence[ScheduleBlock],
    policy: Policy,
) -> list[ValidationIssue]:
    tz = ZoneInfo(policy.timezone)

    issues: list[ValidationIssue] = []
    for block in blocks:
        local_start = block.start.astimezone(tz)
        earliest = day_start_for(local_start.date(), policy.day_start, tz)
        if local_start < earliest:
            issues.append(
                BeforeDayStartIssue(
                    severity="error",
                    details=(
                        f"Block {block.id!r} starts {local_start.isoformat()} before the "
                        f"day starts at {earliest.isoformat()}."
                    ),
                    suggested_fix=f"Start the block at or after {policy.day_start}.",
                    block_id=block.id,
                    day_start=policy.day_start,
                )
            )
    return issues


def _bedtime_issues(
    blocks: Sequence[ScheduleBlock],
    policy: Policy,
) -> list[ValidationIssue]:
    tz = ZoneInfo(policy.timezone)

    issues: list[ValidationIssue] = []
    for block in blocks:
        local_start = block.start.astimezone(tz)
        local_end = block.end.astimezone(tz)
        cutoff = bedtime_limit_for(local_start.date(), policy.bedtime, tz)
        if local_end > cutoff:
            issues.append(
                BedtimeViolationIssue(
                    severity="error",
                    details=(
                        f"Block {block.id!r} ends {local_end.isoformat()} after the "
                        f"bedtime cutoff {cutoff.isoformat()}."
                    ),
                    suggested_fix=f"End the block before {policy.bedtime}.",
                    block_id=block.id,
                    bedtime=policy.bedtime,
                )
            )
    return issues


def _short_break_issues(
    blocks: Sequence[ScheduleBlock],
    policy: Policy,
) -> list[ValidationIssue]:
    if policy.min_break_minutes <= 0:
        return []
    issues: list[ValidationIssue] = []
    sorted_blocks = sorted(blocks, key=lambda b: b.start)
    for i in range(len(sorted_blocks) - 1):
        a, b = sorted_blocks[i], sorted_blocks[i + 1]
        if b.start < a.end:
            continue  # overlap is reported elsewhere
        gap = int((b.start - a.end).total_seconds() // 60)
        if gap < policy.min_break_minutes:
            issues.append(
                ShortBreakIssue(
                    severity="warn",
                    details=(
                        f"Only {gap}m between {a.id!r} and {b.id!r}; policy requires "
                        f"{policy.min_break_minutes}m."
                    ),
                    suggested_fix=(
                        f"Insert at least {policy.min_break_minutes - gap}m of space between"
                        " these blocks."
                    ),
                    block_id=a.id,
                    other_block_id=b.id,
                    actual_minutes=max(0, gap),
                    required_minutes=policy.min_break_minutes,
                )
            )
    return issues


def _oversized_block_issues(
    blocks: Sequence[ScheduleBlock],
    tasks: Sequence[Task],
    policy: Policy,
) -> list[ValidationIssue]:
    by_id = {t.id: t for t in tasks}
    hint_max = {h.category: h.max_block_minutes for h in policy.session_hints}
    issues: list[ValidationIssue] = []
    for block in blocks:
        cap = _max_block_for(block, by_id, hint_max)
        if cap is None:
            continue
        actual = block.duration_minutes
        if actual > cap:
            issues.append(
                OversizedBlockIssue(
                    severity="warn",
                    details=(
                        f"Block {block.id!r} is {actual}m, above the max of {cap}m for "
                        f"category {block.category!r}."
                    ),
                    suggested_fix=(
                        "Split the block into shorter sessions or raise the max for this category."
                    ),
                    block_id=block.id,
                    actual_minutes=actual,
                    max_minutes=cap,
                )
            )
    return issues


def _max_block_for(
    block: ScheduleBlock,
    tasks_by_id: dict[str, Task],
    hint_max: dict[str, int],
) -> int | None:
    if block.task_id and block.task_id in tasks_by_id:
        task_max = tasks_by_id[block.task_id].max_block_minutes
        if task_max is not None:
            return task_max
    if block.category and block.category in hint_max:
        return hint_max[block.category]
    return None


# ---------------------------------------------------------------------------
# Weekend cap / categories / weekly targets
# ---------------------------------------------------------------------------


def _weekend_cap_issues(
    blocks: Sequence[ScheduleBlock],
    policy: Policy,
) -> list[ValidationIssue]:
    if policy.max_weekend_minutes_per_day is None:
        return []
    cap = policy.max_weekend_minutes_per_day
    by_day: dict[Weekday, int] = {}
    for block in blocks:
        if not is_weekend(block.start):
            continue
        wday = weekday_of(block.start)
        by_day[wday] = by_day.get(wday, 0) + duration_minutes((block.start, block.end))
    issues: list[ValidationIssue] = []
    for wday, total in by_day.items():
        if total > cap:
            issues.append(
                WeekendCapIssue(
                    severity="warn",
                    details=(f"Weekend work on {wday} totals {total}m, above cap of {cap}m."),
                    suggested_fix="Move some weekend blocks into the week.",
                    weekday=wday,
                    actual_minutes=total,
                    cap_minutes=cap,
                )
            )
    return issues


def _unknown_category_issues(
    blocks: Sequence[ScheduleBlock],
    tasks: Sequence[Task],
    policy: Policy,
) -> list[ValidationIssue]:
    known = {task.category for task in tasks if task.category is not None}
    known |= {hint.category for hint in policy.session_hints}
    known |= {target.category for target in policy.weekly_targets}
    issues: list[ValidationIssue] = []
    for block in blocks:
        if block.category is None or block.category in known:
            continue
        issues.append(
            UnknownCategoryIssue(
                severity="warn",
                details=(
                    f"Block {block.id!r} uses category {block.category!r}, which isn't "
                    "referenced by any task, session hint, or weekly target."
                ),
                suggested_fix=(
                    "Use the same spelling as the task's category, or add a hint/target"
                    " for this category."
                ),
                block_id=block.id,
                category=block.category,
            )
        )
    return issues


def _weekly_target_exceeded_issues(
    blocks: Sequence[ScheduleBlock],
    policy: Policy,
) -> list[ValidationIssue]:
    if not policy.weekly_targets:
        return []
    by_category: dict[str, int] = {}
    for block in blocks:
        if block.category is None:
            continue
        by_category[block.category] = by_category.get(block.category, 0) + block.duration_minutes
    issues: list[ValidationIssue] = []
    for target in policy.weekly_targets:
        actual = by_category.get(target.category, 0)
        if actual > target.target_minutes:
            issues.append(
                WeeklyTargetExceededIssue(
                    severity="warn",
                    details=(
                        f"Category {target.category!r} scheduled {actual}m, exceeding "
                        f"target {target.target_minutes}m."
                    ),
                    suggested_fix=("Trim sessions in this category or raise the weekly target."),
                    category=target.category,
                    actual_minutes=actual,
                    target_minutes=target.target_minutes,
                )
            )
    return issues


# ---------------------------------------------------------------------------
# Coverage / deadlines
# ---------------------------------------------------------------------------


def _coverage(blocks: Sequence[ScheduleBlock], task: Task) -> TaskCoverage:
    requested = requested_minutes(task)
    scheduled = sum(b.duration_minutes for b in blocks if b.task_id == task.id)
    return TaskCoverage(
        task_id=task.id,
        scheduled_minutes=scheduled,
        requested_minutes=requested,
        fully_covered=requested == 0 or scheduled >= requested,
    )


def _task_uncovered_issues(coverage: Sequence[TaskCoverage]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for cov in coverage:
        if cov.fully_covered:
            continue
        issues.append(
            TaskUncoveredIssue(
                severity="info",
                details=(
                    f"Task {cov.task_id!r} scheduled {cov.scheduled_minutes}m of "
                    f"{cov.requested_minutes}m requested."
                ),
                suggested_fix=(
                    "Add another block linked to this task or accept a partial coverage."
                ),
                task_id=cov.task_id,
                scheduled_minutes=cov.scheduled_minutes,
                requested_minutes=cov.requested_minutes,
            )
        )
    return issues


def _deadline_missed_issues(
    blocks: Sequence[ScheduleBlock],
    tasks: Sequence[Task],
) -> list[ValidationIssue]:
    by_id = {t.id: t for t in tasks}
    issues: list[ValidationIssue] = []
    for block in blocks:
        task = by_id.get(block.task_id) if block.task_id else None
        if task is None or task.deadline is None:
            continue
        if block.end > task.deadline:
            issues.append(
                DeadlineMissedIssue(
                    severity="error",
                    details=(
                        f"Block {block.id!r} for task {task.id!r} ends after the "
                        f"deadline {task.deadline.isoformat()}."
                    ),
                    suggested_fix="Move this block before the deadline.",
                    task_id=task.id,
                    block_id=block.id,
                    deadline=task.deadline,
                )
            )
    return issues


def _prereq_violation_issues(
    blocks: Sequence[ScheduleBlock],
    tasks: Sequence[Task],
) -> list[ValidationIssue]:
    """Each block linked to a task with prereqs must start at or after every
    prereq task's last scheduled block ends.

    A task with prereqs but no scheduled block is not itself a violation
    (that surfaces as ``task_uncovered``). The violation fires when a
    *dependent* block lands before its prereqs finish.
    """
    by_id = {t.id: t for t in tasks}
    last_end_by_task_id: dict[str, datetime] = {}
    for block in blocks:
        if block.task_id is None:
            continue
        prev = last_end_by_task_id.get(block.task_id)
        if prev is None or block.end > prev:
            last_end_by_task_id[block.task_id] = block.end

    issues: list[ValidationIssue] = []
    for block in blocks:
        if block.task_id is None:
            continue
        task = by_id.get(block.task_id)
        if task is None or not task.depends_on:
            continue
        for prereq_id in task.depends_on:
            prereq_end = last_end_by_task_id.get(prereq_id)
            if prereq_end is None:
                issues.append(
                    PrereqViolationIssue(
                        severity="error",
                        details=(
                            f"Block {block.id!r} for task {task.id!r} has prereq "
                            f"{prereq_id!r}, which has no scheduled block."
                        ),
                        suggested_fix=(
                            f"Schedule a block for task {prereq_id!r} before this one, "
                            "or drop the prereq."
                        ),
                        task_id=task.id,
                        block_id=block.id,
                        prereq_task_id=prereq_id,
                        reason="prereq_unscheduled",
                    )
                )
                continue
            if block.start < prereq_end:
                issues.append(
                    PrereqViolationIssue(
                        severity="error",
                        details=(
                            f"Block {block.id!r} for task {task.id!r} starts "
                            f"{block.start.isoformat()}, before prereq {prereq_id!r} "
                            f"ends {prereq_end.isoformat()}."
                        ),
                        suggested_fix=(
                            f"Move {block.id!r} to start at or after {prereq_end.isoformat()}."
                        ),
                        task_id=task.id,
                        block_id=block.id,
                        prereq_task_id=prereq_id,
                        reason="prereq_after_block",
                    )
                )
    return issues


def _same_day_issues(
    blocks: Sequence[ScheduleBlock],
    tasks: Sequence[Task],
    policy: Policy,
) -> list[ValidationIssue]:
    tz = ZoneInfo(policy.timezone)
    separate = {t.id for t in tasks if t.separate_days}
    seen: dict[tuple[str | None, date], ScheduleBlock] = {}
    issues: list[ValidationIssue] = []
    for block in sorted(blocks, key=lambda b: b.start):
        if block.task_id not in separate:
            continue
        key = (block.task_id, block.start.astimezone(tz).date())
        first = seen.setdefault(key, block)
        if first is not block:
            issues.append(
                SameDayIssue(
                    severity="error",
                    details=f"{block.id!r} and {first.id!r} are both on {key[1]}.",
                    suggested_fix="Move one session to a day without one.",
                    task_id=block.task_id,
                    block_id=block.id,
                    other_block_id=first.id,
                )
            )
    return issues
