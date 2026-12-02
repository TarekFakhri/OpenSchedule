"""Up-front go/no-go report on whether the task list fits in the
available time."""

from __future__ import annotations

import math
from datetime import timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from openschedule.core.tasks import requested_minutes
from openschedule.core.types import (
    DeadlineUnreachable,
    FeasibilityReport,
    InsufficientTotalTime,
    MinBlockNeverFits,
    OverWeeklyTarget,
    TaskCannotFit,
    TaskFeasibility,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date, datetime

    from openschedule.core.types import (
        AvailabilityWindow,
        InfeasibilityReason,
        Policy,
        Task,
    )


def feasibility_report(
    tasks: Sequence[Task],
    availability: Sequence[AvailabilityWindow],
    policy: Policy,
) -> FeasibilityReport:
    """Return a structured report on whether the given tasks can fit
    into the given availability under the given policy. Weekend time counts
    only as far as the policy allows weekend work, and the breaks between
    blocks count as time the tasks need."""
    availability = _within_weekend_rules(availability, policy)
    requested_total = sum(requested_minutes(task) for task in tasks)
    available_total = sum(window.duration_minutes for window in availability)
    break_total = _break_minutes(tasks, availability, policy)
    gap = requested_total + break_total - available_total

    per_task = tuple(_assess_task(task, availability) for task in tasks)
    reasons = _collect_reasons(
        tasks=tasks,
        availability=availability,
        policy=policy,
        per_task=per_task,
        requested_total=requested_total,
        available_total=available_total,
        break_total=break_total,
        gap=gap,
    )

    feasible = gap <= 0 and all(t.feasible for t in per_task) and not reasons

    return FeasibilityReport(
        requested_minutes=requested_total,
        break_minutes=break_total,
        available_minutes=available_total,
        gap_minutes=gap,
        feasible=feasible,
        per_task=per_task,
        reasons=reasons,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _within_weekend_rules(
    availability: Sequence[AvailabilityWindow], policy: Policy
) -> list[AvailabilityWindow]:
    """Drop or trim weekend windows to what the policy lets the user work."""
    if policy.weekend_work_allowed and policy.max_weekend_minutes_per_day is None:
        return list(availability)
    cap = policy.max_weekend_minutes_per_day if policy.weekend_work_allowed else 0
    tz = ZoneInfo(policy.timezone)
    left: dict[date, int] = {}
    usable: list[AvailabilityWindow] = []
    for window in sorted(availability, key=lambda w: w.start):
        if not window.is_weekend:
            usable.append(window)
            continue
        day = window.start.astimezone(tz).date()
        room = left.setdefault(day, cap or 0)
        minutes = min(window.duration_minutes, room)
        left[day] = room - minutes
        if minutes == window.duration_minutes:
            usable.append(window)
        elif minutes > 0:
            end = window.start + timedelta(minutes=minutes)
            usable.append(window.model_copy(update={"end": end, "duration_minutes": minutes}))
    return usable


def _break_minutes(
    tasks: Sequence[Task], availability: Sequence[AvailabilityWindow], policy: Policy
) -> int:
    """The least break time any plan needs: a window holding k blocks needs
    k - 1 breaks, so the fewest blocks the tasks allow, spread one per
    window, still leave this many breaks."""
    blocks = sum(_fewest_blocks(task) for task in tasks)
    breaks = max(0, blocks - len(availability))
    return breaks * (policy.min_break_minutes + policy.transition_buffer_minutes)


def _fewest_blocks(task: Task) -> int:
    requested = requested_minutes(task)
    if requested == 0:
        return 0
    if task.desired_occurrences is not None:
        return task.desired_occurrences
    if task.splittable and task.max_block_minutes is not None:
        return math.ceil(requested / task.max_block_minutes)
    return 1


def _min_block_for(task: Task) -> int:
    if task.min_block_minutes is not None:
        return task.min_block_minutes
    return task.estimated_minutes or 0


def _assess_task(task: Task, availability: Sequence[AvailabilityWindow]) -> TaskFeasibility:
    requested = requested_minutes(task)
    min_block = _min_block_for(task)

    eligible = [
        window
        for window in availability
        if window.duration_minutes >= max(min_block, 1)
        and (task.deadline is None or window.end <= task.deadline)
        and (task.earliest_start is None or window.end > task.earliest_start)
        and (task.latest_end is None or window.start < task.latest_end)
    ]
    fitting_count = len(eligible)

    if requested == 0:
        feasible = True
    elif task.splittable:
        feasible = sum(w.duration_minutes for w in eligible) >= requested
    else:
        feasible = any(w.duration_minutes >= max(requested, min_block) for w in eligible)

    return TaskFeasibility(
        task_id=task.id,
        requested_minutes=requested,
        fitting_window_count=fitting_count,
        feasible=feasible,
    )


def _collect_reasons(
    tasks: Sequence[Task],
    availability: Sequence[AvailabilityWindow],
    policy: Policy,
    per_task: Sequence[TaskFeasibility],
    requested_total: int,
    available_total: int,
    break_total: int,
    gap: int,
) -> tuple[InfeasibilityReason, ...]:
    reasons: list[InfeasibilityReason] = []

    if gap > 0:
        reasons.append(
            InsufficientTotalTime(
                requested_minutes=requested_total,
                break_minutes=break_total,
                available_minutes=available_total,
                suggested_fix=(
                    f"Reduce scope by ~{gap} minutes, drop a task, or expand the planning range."
                ),
            )
        )

    largest = max((w.duration_minutes for w in availability), default=0)
    feasible_by_id = {pt.task_id: pt.feasible for pt in per_task}

    for task in tasks:
        if feasible_by_id.get(task.id, True):
            continue
        min_block = _min_block_for(task)
        if min_block > 0 and largest < min_block:
            reasons.append(
                MinBlockNeverFits(
                    task_id=task.id,
                    min_block_minutes=min_block,
                    largest_window_minutes=largest,
                    suggested_fix=(
                        "Lower min_block_minutes for this task, mark it splittable, "
                        "or open up a longer availability window."
                    ),
                )
            )
        else:
            reasons.append(
                TaskCannotFit(
                    task_id=task.id,
                    suggested_fix=(
                        "Either widen the planning range, drop a competing block, or "
                        "split this task across multiple sessions."
                    ),
                )
            )
        if task.deadline is not None:
            last_eligible_end = _last_window_end_before(task.deadline, availability)
            reasons.append(
                DeadlineUnreachable(
                    task_id=task.id,
                    deadline=task.deadline,
                    last_fitting_window_end=last_eligible_end,
                    suggested_fix=(
                        "Move the deadline later, raise the task's priority so other "
                        "work yields, or drop work that competes for the same window."
                    ),
                )
            )

    if policy.weekly_targets:
        category_request: dict[str, int] = {}
        for task in tasks:
            if task.category is None:
                continue
            category_request[task.category] = category_request.get(
                task.category, 0
            ) + requested_minutes(task)
        for target in policy.weekly_targets:
            requested_for_category = category_request.get(target.category, 0)
            if requested_for_category > target.target_minutes:
                reasons.append(
                    OverWeeklyTarget(
                        category=target.category,
                        target_minutes=target.target_minutes,
                        requested_minutes=requested_for_category,
                        suggested_fix=(
                            f"Raise the weekly target for {target.category} or trim "
                            "tasks in that category."
                        ),
                    )
                )

    return tuple(reasons)


def _last_window_end_before(
    deadline: datetime,
    availability: Sequence[AvailabilityWindow],
) -> datetime | None:
    eligible = [w.end for w in availability if w.end <= deadline]
    return max(eligible) if eligible else None
