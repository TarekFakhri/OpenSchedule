"""Rank candidate placements for a single task.

The agent calls this when it wants help picking a slot. The ranking is
deterministic and explicit: each ``RankedSlot`` carries the
``PlacementReason`` codes that contributed to its score, so the agent
can explain its choice or override the ranking with confidence.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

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

Interval = tuple[datetime, datetime]


# Per-reason weights. Sum of positive contributions sits in [0, 1] when
# the ideal slot stacks every positive reason. Penalties subtract.
_WEIGHTS: dict[str, float] = {
    "matches_preferred_time_of_day": 0.30,
    "matches_preferred_weekday": 0.10,
    "fits_preferred_block_size": 0.25,
    "preserves_min_break": 0.15,
    "avoids_weekend": 0.10,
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
    """Return up to ``limit`` candidate slots for ``task``, best first.

    The candidates are derived from each ``AvailabilityWindow`` whose
    duration is at least the task's effective minimum block and which
    isn't already fully consumed by ``current_plan``.
    """
    if limit <= 0:
        return ()

    blocks_in_plan = current_plan.blocks if current_plan is not None else ()
    block_intervals: list[Interval] = [(b.start, b.end) for b in blocks_in_plan]
    earliest_after_prereqs = _earliest_start_after_prereqs(task, blocks_in_plan)

    candidates: list[RankedSlot] = []
    for window in availability:
        slot = _placement_for(
            task,
            window,
            policy,
            block_intervals,
            earliest_after_prereqs=earliest_after_prereqs,
        )
        if slot is not None:
            candidates.append(slot)

    candidates.sort(key=lambda s: (-s.score, s.start))
    return tuple(candidates[:limit])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _effective_min_block(task: Task, policy: Policy) -> int:
    if task.min_block_minutes is not None:
        return task.min_block_minutes
    if task.estimated_minutes is not None:
        return task.estimated_minutes
    return _doctrine_min(policy)


def _effective_preferred_block(task: Task, policy: Policy) -> int:
    # Prefer task-level signal, then session hint match, then doctrine default.
    if task.estimated_minutes is not None:
        return task.estimated_minutes
    hint = _hint_for(task, policy)
    if hint is not None:
        return hint.preferred_block_minutes
    return _doctrine_preferred(policy)


def _hint_for(task: Task, policy: Policy) -> SessionHint | None:
    if task.category is None:
        return None
    for hint in policy.session_hints:
        if hint.category == task.category:
            return hint
    return None


def _doctrine_min(policy: Policy) -> int:
    # Use the smallest hint min_block as a doctrine proxy if any are set,
    # otherwise the policy's max_consecutive_focus_minutes is too coarse —
    # fall back to a conservative default.
    if policy.session_hints:
        return min(h.min_block_minutes for h in policy.session_hints)
    return 30


def _doctrine_preferred(policy: Policy) -> int:
    if policy.session_hints:
        return policy.session_hints[0].preferred_block_minutes
    return 60


def _placement_for(  # noqa: PLR0911 - filter chain reads better as flat returns
    task: Task,
    window: AvailabilityWindow,
    policy: Policy,
    blocks: list[Interval],
    earliest_after_prereqs: datetime | None = None,
) -> RankedSlot | None:
    min_block = _effective_min_block(task, policy)
    preferred = _effective_preferred_block(task, policy)

    if window.duration_minutes < min_block:
        return None
    if task.deadline is not None and window.end > task.deadline:
        return None
    if task.earliest_start is not None and window.end <= task.earliest_start:
        return None
    if task.latest_end is not None and window.start >= task.latest_end:
        return None
    if earliest_after_prereqs is not None and window.end <= earliest_after_prereqs:
        return None
    if _window_overlaps_existing_block(window, blocks):
        return None

    start = window.start
    if earliest_after_prereqs is not None and earliest_after_prereqs > start:
        start = earliest_after_prereqs
    available_minutes = int((window.end - start).total_seconds() // 60)
    if available_minutes < min_block:
        return None
    duration = min(available_minutes, max(preferred, min_block))
    end = start + _minutes(duration)

    reasons = _explain(task, window, policy, preferred=preferred, duration=duration)
    score = _score(reasons)

    return RankedSlot(
        start=start,
        end=end,
        duration_minutes=duration,
        score=score,
        reasons=reasons,
        window_id=window.id,
    )


def _window_overlaps_existing_block(
    window: AvailabilityWindow,
    blocks: list[Interval],
) -> bool:
    return any(window.start < b_end and b_start < window.end for b_start, b_end in blocks)


def _earliest_start_after_prereqs(
    task: Task,
    blocks_in_plan: tuple[ScheduleBlock, ...],
) -> datetime | None:
    """Return the earliest acceptable start time for ``task`` given that
    every prereq's last scheduled block must end first.

    Returns ``None`` if the task has no prereqs. Returns the maximum
    block.end across all matching prereqs that *do* have a block. If a
    prereq has no scheduled block, that's a different issue (validate_plan
    will report ``prereq_unscheduled``); we don't filter all windows here
    just because of it — letting a placement happen in parallel with an
    unscheduled prereq is at least sometimes the right move.
    """
    if not task.depends_on:
        return None
    prereqs = set(task.depends_on)
    last_end_by_id: dict[str, datetime] = {}
    for block in blocks_in_plan:
        if block.task_id in prereqs:
            prev = last_end_by_id.get(block.task_id)
            if prev is None or block.end > prev:
                last_end_by_id[block.task_id] = block.end
    if not last_end_by_id:
        return None
    return max(last_end_by_id.values())


def _explain(
    task: Task,
    window: AvailabilityWindow,
    policy: Policy,
    preferred: int,
    duration: int,
) -> tuple[PlacementReason, ...]:
    reasons: list[PlacementReason] = []

    bands = (window.time_of_day, *window.crosses_time_of_day)
    if any(_matches_preferred_time_of_day(task.preference, band) for band in bands):
        reasons.append(
            PlacementReason(
                code="matches_preferred_time_of_day",
                detail=f"window covers the {task.preference} band",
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

    if not window.is_weekend and not policy.weekend_work_allowed:
        reasons.append(
            PlacementReason(
                code="avoids_weekend",
                detail="window is on a weekday and the policy disallows weekend work",
                weight=_WEIGHTS["avoids_weekend"],
            )
        )
    elif window.is_weekend and not policy.weekend_work_allowed:
        reasons.append(
            PlacementReason(
                code="deprioritized_due_to_misfit",
                detail="weekend window penalized by policy",
                weight=_WEIGHTS["deprioritized_due_to_misfit"],
            )
        )

    if task.deadline is not None and window.end <= task.deadline:
        reasons.append(
            PlacementReason(
                code="before_deadline",
                detail="window ends before the task deadline",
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
