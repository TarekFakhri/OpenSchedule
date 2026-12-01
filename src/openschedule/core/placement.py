"""Rank candidate placements for the next block of a single task.

Slots are carved from the free space each availability window leaves
after the plan's existing blocks, padded by the policy's break and
transition buffer. Each ``RankedSlot`` carries the ``PlacementReason``
codes behind its score, so the agent can explain or override the ranking.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from openschedule.core.tasks import next_block_minutes, requested_minutes, scheduled_minutes
from openschedule.core.time import (
    BAND_START_HOURS,
    Interval,
    classify_time_of_day,
    duration_minutes,
    is_weekend,
    subtract_intervals,
)
from openschedule.core.types import PlacementReason, RankedSlot, SessionHint, TimeOfDay

if TYPE_CHECKING:
    from collections.abc import Sequence

    from openschedule.core.types import (
        AvailabilityWindow,
        Plan,
        Policy,
        ScheduleBlock,
        SchedulingPreference,
        Task,
    )


# Per-reason weights. Sum of positive contributions sits in [0, 1] when
# the ideal slot stacks every positive reason. Penalties subtract.
_WEIGHTS: dict[str, float] = {
    "matches_preferred_time_of_day": 0.30,
    "matches_preferred_weekday": 0.10,
    "fits_preferred_block_size": 0.25,
    "preserves_min_break": 0.15,
    "before_deadline": 0.10,
    "low_fragmentation": 0.10,
    "deprioritized_due_to_misfit": -0.40,
}


def suggest_placements(
    task: Task,
    availability: Sequence[AvailabilityWindow],
    policy: Policy,
    current_plan: Plan | None = None,
    limit: int = 10,
) -> tuple[RankedSlot, ...]:
    """Return up to ``limit`` slots for the next block of ``task``, best first.

    Blocks of ``task`` already in ``current_plan`` count toward its request,
    so a fully placed task gets no suggestions. Every slot keeps
    ``min_break_minutes + transition_buffer_minutes`` from planned blocks and
    adjacent busy windows, starts after the task's prereqs and
    ``earliest_start``, ends by its deadline and ``latest_end``, and stays
    within the policy's weekend allowance. Each occurrence of a repeated task
    goes on a day the task doesn't already use.
    """
    blocks = current_plan.blocks if current_plan is not None else ()
    preferred = _effective_preferred_block(task, policy)
    length = next_block_minutes(task, blocks) if requested_minutes(task) else preferred
    if limit <= 0 or length is None:
        return ()
    shortest = min(length, task.min_block_minutes or length) if task.splittable else length
    remaining = requested_minutes(task) - scheduled_minutes(task, blocks)

    gap = _minutes(policy.min_break_minutes + policy.transition_buffer_minutes)
    occupied = [(b.start - gap, b.end + gap) for b in blocks]
    earliest, latest = _bounds(task, blocks)
    tz = ZoneInfo(policy.timezone)
    weekend_left = _weekend_allowance(policy, blocks, tz)

    candidates: list[RankedSlot] = []
    taken_days = (
        {b.start.astimezone(tz).date() for b in blocks if b.task_id == task.id}
        if task.desired_occurrences is not None
        else set()
    )
    for window in availability:
        if window.start.astimezone(tz).date() in taken_days:
            continue
        cap = length
        if window.is_weekend and weekend_left is not None:
            cap = min(length, weekend_left[window.start.astimezone(tz).date()])
            if cap < shortest:
                continue
        for span in _free_spans(window, occupied, gap, earliest, latest):
            for start in _candidate_starts(span, shortest, tz):
                duration = min(cap, duration_minutes((start, span[1])))
                if task.splittable:
                    duration = _leaving_a_whole_block(duration, remaining, task.min_block_minutes)
                if duration < shortest:
                    continue
                end = start + _minutes(duration)
                reasons = _explain(task, window, policy, start, preferred, duration)
                candidates.append(
                    RankedSlot(
                        start=start,
                        end=end,
                        duration_minutes=duration,
                        score=_score(reasons),
                        reasons=reasons,
                        window_id=window.id,
                    )
                )

    candidates.sort(key=lambda s: (-s.score, s.start))
    return tuple(candidates[:limit])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _effective_preferred_block(task: Task, policy: Policy) -> int:
    if task.estimated_minutes is not None:
        if task.splittable and task.max_block_minutes is not None:
            return min(task.estimated_minutes, task.max_block_minutes)
        return task.estimated_minutes
    hint = _hint_for(task, policy)
    if hint is not None:
        return hint.preferred_block_minutes
    if policy.session_hints:
        return policy.session_hints[0].preferred_block_minutes
    return 60


def _hint_for(task: Task, policy: Policy) -> SessionHint | None:
    if task.category is None:
        return None
    return next((h for h in policy.session_hints if h.category == task.category), None)


def _bounds(task: Task, blocks: Sequence[ScheduleBlock]) -> tuple[datetime | None, datetime | None]:
    prereq_ends = [b.end for b in blocks if b.task_id in task.depends_on]
    starts = [t for t in (task.earliest_start, max(prereq_ends, default=None)) if t]
    ends = [t for t in (task.deadline, task.latest_end) if t]
    return max(starts, default=None), min(ends, default=None)


def _leaving_a_whole_block(duration: int, remaining: int, min_block: int | None) -> int:
    """Shorten ``duration`` so what is left of the task is nothing or at least
    one minimum block; returns 0 when no such length exists."""
    leftover = remaining - duration
    if not min_block or leftover == 0 or leftover >= min_block:
        return duration
    shorter = remaining - min_block
    return shorter if shorter >= min_block else 0


def _weekend_allowance(
    policy: Policy, blocks: Sequence[ScheduleBlock], tz: ZoneInfo
) -> defaultdict[date, int] | None:
    """Minutes still allowed on each weekend day, or ``None`` when uncapped."""
    cap = 0 if not policy.weekend_work_allowed else policy.max_weekend_minutes_per_day
    if cap is None:
        return None
    left: defaultdict[date, int] = defaultdict(lambda: cap)
    for block in blocks:
        local = block.start.astimezone(tz)
        if is_weekend(local):
            left[local.date()] -= block.duration_minutes
    return left


def _free_spans(
    window: AvailabilityWindow,
    occupied: Sequence[Interval],
    gap: timedelta,
    earliest: datetime | None,
    latest: datetime | None,
) -> list[Interval]:
    start = window.start + gap if window.preceded_by_busy else window.start
    end = window.end - gap if window.succeeded_by_busy else window.end
    if earliest is not None:
        start = max(start, earliest)
    if latest is not None:
        end = min(end, latest)
    if end <= start:
        return []
    return subtract_intervals((start, end), occupied)


def _candidate_starts(span: Interval, shortest: int, tz: ZoneInfo) -> list[datetime]:
    """The span's start, its latest start, and each time-of-day band boundary
    in between, so long spans still offer morning, afternoon, and evening
    slots and a block can sit flush against what follows it."""
    start, end = span
    latest_start = end - _minutes(shortest)
    if latest_start < start:
        return []
    starts = [start]
    day = start.astimezone(tz).date()
    while day <= latest_start.astimezone(tz).date():
        for hour in BAND_START_HOURS:
            boundary = datetime.combine(day, time(hour), tzinfo=tz)
            if start < boundary <= latest_start:
                starts.append(boundary)
        day += timedelta(days=1)
    if latest_start > start:
        starts.append(latest_start)
    return starts


def _explain(
    task: Task,
    window: AvailabilityWindow,
    policy: Policy,
    start: datetime,
    preferred: int,
    duration: int,
) -> tuple[PlacementReason, ...]:
    reasons: list[PlacementReason] = []

    band = classify_time_of_day(start)
    if _matches_preferred_time_of_day(task.preference, band):
        reasons.append(
            PlacementReason(
                code="matches_preferred_time_of_day",
                detail=f"slot starts in the {band} band",
                weight=_WEIGHTS["matches_preferred_time_of_day"],
            )
        )

    hint = _hint_for(task, policy)
    if hint is not None and hint.preferred_weekdays and window.weekday in hint.preferred_weekdays:
        reasons.append(
            PlacementReason(
                code="matches_preferred_weekday",
                detail=f"window is on {window.weekday}",
                weight=_WEIGHTS["matches_preferred_weekday"],
            )
        )

    if duration == preferred:
        reasons.append(
            PlacementReason(
                code="fits_preferred_block_size",
                detail=f"slot length {duration}m matches preferred block size",
                weight=_WEIGHTS["fits_preferred_block_size"],
            )
        )

    if not window.preceded_by_busy and not window.succeeded_by_busy:
        reasons.append(
            PlacementReason(
                code="preserves_min_break",
                detail="window has natural breaks on both sides",
                weight=_WEIGHTS["preserves_min_break"],
            )
        )

    if task.deadline is not None:
        reasons.append(
            PlacementReason(
                code="before_deadline",
                detail="slot ends before the task deadline",
                weight=_WEIGHTS["before_deadline"],
            )
        )

    if window.duration_minutes <= preferred * 2:
        reasons.append(
            PlacementReason(
                code="low_fragmentation",
                detail="window is sized close to the placement",
                weight=_WEIGHTS["low_fragmentation"],
            )
        )

    if hint is not None and hint.max_block_minutes < duration:
        reasons.append(
            PlacementReason(
                code="deprioritized_due_to_misfit",
                detail=(f"slot {duration}m exceeds session-hint max {hint.max_block_minutes}m"),
                weight=_WEIGHTS["deprioritized_due_to_misfit"],
            )
        )

    return tuple(reasons)


def _matches_preferred_time_of_day(
    preference: SchedulingPreference | None,
    time_of_day: TimeOfDay,
) -> bool:
    if preference == "morning" and time_of_day in {"early_morning", "morning"}:
        return True
    return bool(preference == "evening" and time_of_day == "evening")


def _score(reasons: tuple[PlacementReason, ...]) -> float:
    raw = sum(r.weight for r in reasons)
    return max(0.0, min(1.0, raw))


def _minutes(value: int) -> timedelta:
    return timedelta(minutes=value)
