"""Compute annotated availability windows from a busy list and policy.

The agent uses these windows to draft a plan. Annotations make the
agent's job easier: instead of re-deriving "is this morning?" or "does
my deep-work min-block fit here?" from raw datetimes, the agent reads
them off each window.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from openschedule.core.time import (
    classify_time_of_day,
    duration_minutes,
    is_weekend,
    merge_intervals,
    subtract_intervals,
    time_of_day_bands_in,
    weekday_of,
)
from openschedule.core.types import (
    AvailabilityWindow,
    BusyWindow,
    Policy,
    TimeRange,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from openschedule.core.time import Interval


def compute_availability_windows(
    busy: Sequence[BusyWindow],
    range: TimeRange,
    policy: Policy,
) -> tuple[AvailabilityWindow, ...]:
    """Return free intervals inside ``range`` not covered by any busy
    window, with each remaining interval annotated for the agent."""
    tz = ZoneInfo(policy.timezone)
    range_start = range.start.astimezone(tz)
    range_end = range.end.astimezone(tz)

    busy_in_tz = _busy_intervals_in_tz(busy, tz)
    free_intervals = _per_day_free_intervals(range_start, range_end, busy_in_tz, policy, tz)

    merged_busy = merge_intervals(busy_in_tz)
    fits_min_block_categories = _categories_with_min_blocks(policy)

    return tuple(
        _annotate(
            interval,
            policy=policy,
            merged_busy=merged_busy,
            fits_min_block_categories=fits_min_block_categories,
            index=index,
        )
        for index, interval in enumerate(free_intervals)
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _busy_intervals_in_tz(busy: Sequence[BusyWindow], tz: ZoneInfo) -> list[Interval]:
    return [(b.start.astimezone(tz), b.end.astimezone(tz)) for b in busy]


def _per_day_free_intervals(
    range_start: datetime,
    range_end: datetime,
    busy: Sequence[Interval],
    policy: Policy,
    tz: ZoneInfo,
) -> list[Interval]:
    free: list[Interval] = []
    cur_date = range_start.date()
    end_date = range_end.date()
    while cur_date <= end_date:
        day_start = max(range_start, datetime.combine(cur_date, time(0, 0), tzinfo=tz))
        day_end = min(range_end, _bedtime_cutoff(cur_date, policy.bedtime, tz))
        if day_end <= day_start:
            cur_date += timedelta(days=1)
            continue

        day_busy = [
            (max(b_start, day_start), min(b_end, day_end))
            for b_start, b_end in busy
            if max(b_start, day_start) < min(b_end, day_end)
        ]
        free.extend(subtract_intervals((day_start, day_end), day_busy))
        cur_date += timedelta(days=1)
    return free


def _bedtime_cutoff(local_date: date, bedtime_hhmm: str, tz: ZoneInfo) -> datetime:
    hour, minute = (int(p) for p in bedtime_hhmm.split(":"))
    if hour == 0 and minute == 0:
        return datetime.combine(local_date + timedelta(days=1), time(0, 0), tzinfo=tz)
    return datetime.combine(local_date, time(hour, minute), tzinfo=tz)


def _categories_with_min_blocks(policy: Policy) -> dict[str, int]:
    return {hint.category: hint.min_block_minutes for hint in policy.session_hints}


def _annotate(
    interval: Interval,
    policy: Policy,
    merged_busy: Sequence[Interval],
    fits_min_block_categories: dict[str, int],
    index: int,
) -> AvailabilityWindow:
    start, end = interval
    minutes = duration_minutes(interval)
    bands = time_of_day_bands_in(start, end)

    preceded = _interval_touches_busy(start, merged_busy, policy.min_break_minutes, side="before")
    succeeded = _interval_touches_busy(end, merged_busy, policy.min_break_minutes, side="after")

    fits = tuple(
        category
        for category, min_block in fits_min_block_categories.items()
        if min_block <= minutes
    )

    suggested_split = (
        policy.max_consecutive_focus_minutes
        if minutes > policy.max_consecutive_focus_minutes
        else None
    )

    return AvailabilityWindow(
        id=f"win_{index:04d}",
        start=start,
        end=end,
        duration_minutes=minutes,
        weekday=weekday_of(start),
        is_weekend=is_weekend(start),
        time_of_day=classify_time_of_day(start),
        crosses_time_of_day=bands[1:] if len(bands) > 1 else (),
        preceded_by_busy=preceded,
        succeeded_by_busy=succeeded,
        fits_min_block_for=fits,
        suggested_split_minutes=suggested_split,
    )


def _interval_touches_busy(
    boundary: datetime,
    merged_busy: Sequence[Interval],
    min_break_minutes: int,
    side: str,
) -> bool:
    """True if a busy window ends within ``min_break_minutes`` before
    ``boundary`` (``side="before"``), or starts within ``min_break_minutes``
    after it (``side="after"``)."""
    threshold = timedelta(minutes=min_break_minutes)
    for b_start, b_end in merged_busy:
        if side == "before" and b_end <= boundary and boundary - b_end <= threshold:
            return True
        if side == "after" and b_start >= boundary and b_start - boundary <= threshold:
            return True
    return False
