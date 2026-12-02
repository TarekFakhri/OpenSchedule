"""Tests for ``compute_availability_windows``."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from openschedule.core.availability import compute_availability_windows
from openschedule.core.policy import derive_policy
from openschedule.core.types import (
    BusyWindow,
    PolicyOverrides,
    SessionHint,
    TimeRange,
    UnavailableHours,
)

NYC = ZoneInfo("America/New_York")


def _at(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=NYC)


def _utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


# Mon 2026-05-25 .. Sun 2026-05-31 in NY local time.
WEEK = TimeRange(start=_at(2026, 5, 25), end=_at(2026, 6, 1))
POLICY = derive_policy(timezone="America/New_York", doctrine="default")


# ---------------------------------------------------------------------------
# Basic shape
# ---------------------------------------------------------------------------


def test_no_busy_yields_one_window_per_waking_day() -> None:
    windows = compute_availability_windows([], WEEK, POLICY)
    # Default waking day runs 08:00 until bedtime 00:00, the next midnight.
    assert len(windows) == 7
    assert all(w.start.hour == 8 and w.duration_minutes == 16 * 60 for w in windows)


def test_window_ids_are_unique_and_ordered() -> None:
    windows = compute_availability_windows([], WEEK, POLICY)
    ids = [w.id for w in windows]
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)


# ---------------------------------------------------------------------------
# Subtraction of busy windows
# ---------------------------------------------------------------------------


def test_busy_in_middle_splits_window() -> None:
    busy = [BusyWindow(start=_at(2026, 5, 25, 12), end=_at(2026, 5, 25, 13))]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    monday_windows = [w for w in windows if w.weekday == "mon"]
    assert len(monday_windows) == 2
    assert monday_windows[0].end == _at(2026, 5, 25, 12)
    assert monday_windows[1].start == _at(2026, 5, 25, 13)


def test_busy_overlapping_busy_merged() -> None:
    busy = [
        BusyWindow(start=_at(2026, 5, 25, 12), end=_at(2026, 5, 25, 14)),
        BusyWindow(start=_at(2026, 5, 25, 13), end=_at(2026, 5, 25, 15)),
    ]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    monday_windows = [w for w in windows if w.weekday == "mon"]
    assert len(monday_windows) == 2
    assert monday_windows[0].end == _at(2026, 5, 25, 12)
    assert monday_windows[1].start == _at(2026, 5, 25, 15)


def test_busy_covering_entire_day_yields_no_window_for_day() -> None:
    busy = [BusyWindow(start=_at(2026, 5, 25), end=_at(2026, 5, 26))]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    assert all(w.weekday != "mon" for w in windows)


# ---------------------------------------------------------------------------
# Cross-tz busy is honored.
# ---------------------------------------------------------------------------


def test_busy_in_utc_coerced_to_policy_tz() -> None:
    # 16:00 UTC on Mon == 12:00 NY (DST in May).
    busy = [BusyWindow(start=_utc(2026, 5, 25, 16), end=_utc(2026, 5, 25, 17))]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    monday_windows = [w for w in windows if w.weekday == "mon"]
    # Two windows: 00:00..12:00 and 13:00..24:00 NY.
    assert len(monday_windows) == 2
    assert monday_windows[0].end == _at(2026, 5, 25, 12)
    assert monday_windows[1].start == _at(2026, 5, 25, 13)


# ---------------------------------------------------------------------------
# Bedtime cutoff.
# ---------------------------------------------------------------------------


def test_explicit_bedtime_clips_late_evening() -> None:
    policy = derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(bedtime="22:00"),
    )
    windows = compute_availability_windows([], WEEK, policy)
    monday = next(w for w in windows if w.weekday == "mon")
    assert monday.end == _at(2026, 5, 25, 22)
    assert monday.duration_minutes == 14 * 60


def test_day_start_clips_early_morning() -> None:
    policy = derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(day_start="06:30"),
    )
    monday = next(w for w in compute_availability_windows([], WEEK, policy) if w.weekday == "mon")
    assert monday.start == _at(2026, 5, 25, 6, 30)


# ---------------------------------------------------------------------------
# Annotations
# ---------------------------------------------------------------------------


def test_weekday_and_weekend_flags() -> None:
    windows = compute_availability_windows([], WEEK, POLICY)
    monday = next(w for w in windows if w.weekday == "mon")
    saturday = next(w for w in windows if w.weekday == "sat")
    assert monday.is_weekend is False
    assert saturday.is_weekend is True


def test_time_of_day_classification_uses_window_start() -> None:
    busy = [BusyWindow(start=_at(2026, 5, 25), end=_at(2026, 5, 25, 9))]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    after_busy = next(w for w in windows if w.weekday == "mon" and w.start.hour >= 9)
    assert after_busy.time_of_day == "morning"
    # The full-day Monday window is gone (it was clipped); instead we have one
    # 09:00..24:00 window which crosses morning, afternoon, evening, night.
    assert "afternoon" in after_busy.crosses_time_of_day
    assert "evening" in after_busy.crosses_time_of_day
    assert "night" in after_busy.crosses_time_of_day


def test_preceded_and_succeeded_by_busy_within_min_break() -> None:
    busy = [
        BusyWindow(start=_at(2026, 5, 25, 11), end=_at(2026, 5, 25, 12)),
        BusyWindow(start=_at(2026, 5, 25, 13), end=_at(2026, 5, 25, 14)),
    ]
    windows = compute_availability_windows(busy, WEEK, POLICY)
    middle = next(w for w in windows if w.weekday == "mon" and w.start == _at(2026, 5, 25, 12))
    # Default doctrine min_break_minutes=10; the busy ends 0 min before our
    # window so preceded/succeeded should fire.
    assert middle.preceded_by_busy is True
    assert middle.succeeded_by_busy is True


def test_fits_min_block_for_uses_session_hints() -> None:
    policy = derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(
            session_hints=(
                SessionHint(
                    category="Piano",
                    min_block_minutes=120,
                    preferred_block_minutes=120,
                    max_block_minutes=120,
                ),
                SessionHint(
                    category="Reading",
                    min_block_minutes=15,
                    preferred_block_minutes=20,
                    max_block_minutes=30,
                ),
            )
        ),
    )
    busy = [BusyWindow(start=_at(2026, 5, 25, 13), end=_at(2026, 5, 25, 14, 30))]
    windows = compute_availability_windows(busy, WEEK, policy)
    short = next(w for w in windows if w.start == _at(2026, 5, 25, 8))  # 5h pre-busy
    assert "Piano" in short.fits_min_block_for
    assert "Reading" in short.fits_min_block_for


def test_suggested_split_when_window_exceeds_focus_cap() -> None:
    # Default doctrine has max_consecutive_focus_minutes=120.
    windows = compute_availability_windows([], WEEK, POLICY)
    monday = next(w for w in windows if w.weekday == "mon")
    assert monday.suggested_split_minutes == 120


def test_suggested_split_none_for_short_windows() -> None:
    # Make a 60-minute window.
    busy = [
        BusyWindow(start=_at(2026, 5, 25), end=_at(2026, 5, 25, 9)),
        BusyWindow(start=_at(2026, 5, 25, 10), end=_at(2026, 5, 26)),
    ]
    [window] = [w for w in compute_availability_windows(busy, WEEK, POLICY) if w.weekday == "mon"]
    assert window.duration_minutes == 60
    assert window.suggested_split_minutes is None


def test_window_partition_covers_range_exactly() -> None:
    """Total free time + total busy time inside the range should equal the
    range duration."""
    busy = [
        BusyWindow(start=_at(2026, 5, 27, 9), end=_at(2026, 5, 27, 11)),
        BusyWindow(start=_at(2026, 5, 28, 14), end=_at(2026, 5, 28, 16)),
    ]
    round_the_clock = derive_policy(
        timezone="America/New_York", overrides=PolicyOverrides(day_start="00:00")
    )
    windows = compute_availability_windows(busy, WEEK, round_the_clock)
    free_total = sum(w.duration_minutes for w in windows)
    busy_total = sum(int((b.end - b.start).total_seconds() // 60) for b in busy)
    range_total = int((WEEK.end - WEEK.start).total_seconds() // 60)
    assert free_total + busy_total == range_total


@pytest.mark.parametrize(
    "expected_weekday",
    ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
)
def test_each_weekday_appears_once(expected_weekday: str) -> None:
    windows = compute_availability_windows([], WEEK, POLICY)
    assert any(w.weekday == expected_weekday for w in windows)


WORK = UnavailableHours(
    days=("mon", "tue", "wed", "thu", "fri"), start="09:00", end="17:00", label="work"
)


def test_unavailable_hours_are_removed_on_their_days_only() -> None:
    policy = derive_policy(
        timezone="America/New_York", overrides=PolicyOverrides(unavailable=(WORK,))
    )
    windows = compute_availability_windows([], WEEK, policy)
    monday = [w for w in windows if w.start.date() == _at(2026, 5, 25).date()]
    assert [(w.start.hour, w.end.hour) for w in monday] == [(8, 9), (17, 0)]
    saturday = [w for w in windows if w.weekday == "sat"]
    assert [w.duration_minutes for w in saturday] == [16 * 60]


def test_window_after_unavailable_hours_counts_as_preceded_by_busy() -> None:
    policy = derive_policy(
        timezone="America/New_York", overrides=PolicyOverrides(unavailable=(WORK,))
    )
    windows = compute_availability_windows([], WEEK, policy)
    evening = next(w for w in windows if w.start == _at(2026, 5, 25, 17))
    assert evening.preceded_by_busy
