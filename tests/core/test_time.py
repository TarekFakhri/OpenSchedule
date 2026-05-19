"""Tests for ``openschedule.core.time``."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from openschedule.core.time import (
    bedtime_limit_for,
    classify_time_of_day,
    duration_minutes,
    is_weekend,
    merge_intervals,
    overlaps,
    parse_instant,
    subtract_intervals,
    time_of_day_bands_in,
    to_tz,
    weekday_of,
)

NYC = ZoneInfo("America/New_York")


def _at(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


# ---------------------------------------------------------------------------
# parse_instant
# ---------------------------------------------------------------------------


def test_parse_instant_z_suffix() -> None:
    assert parse_instant("2026-05-25T09:00:00Z") == datetime(2026, 5, 25, 9, tzinfo=UTC)


def test_parse_instant_with_offset() -> None:
    parsed = parse_instant("2026-05-25T09:00:00-04:00")
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == datetime(2026, 5, 25, tzinfo=NYC).utcoffset()
    # Equivalent UTC instant.
    assert parsed.astimezone(UTC) == datetime(2026, 5, 25, 13, tzinfo=UTC)


def test_parse_instant_all_day_requires_tz() -> None:
    with pytest.raises(ValueError, match="all-day"):
        parse_instant("2026-05-25")


def test_parse_instant_all_day_with_tz() -> None:
    assert parse_instant("2026-05-25", tz=NYC) == datetime(2026, 5, 25, tzinfo=NYC)


def test_parse_instant_naive_requires_tz() -> None:
    with pytest.raises(ValueError, match="naive"):
        parse_instant("2026-05-25T09:00:00")


def test_parse_instant_naive_with_tz_attaches_tz() -> None:
    assert parse_instant("2026-05-25T09:00:00", tz=NYC) == datetime(2026, 5, 25, 9, tzinfo=NYC)


def test_parse_instant_passthrough_for_aware_datetime() -> None:
    dt = _at(2026, 5, 25, 9)
    assert parse_instant(dt) is dt


def test_parse_instant_naive_datetime_requires_tz() -> None:
    naive = datetime(2026, 5, 25, 9)
    with pytest.raises(ValueError, match="naive"):
        parse_instant(naive)


def test_parse_instant_naive_datetime_with_tz_attaches_tz() -> None:
    naive = datetime(2026, 5, 25, 9)
    assert parse_instant(naive, tz=NYC).tzinfo == NYC


# ---------------------------------------------------------------------------
# to_tz / weekday / classification
# ---------------------------------------------------------------------------


def test_to_tz_round_trip() -> None:
    nyc = datetime(2026, 5, 25, 9, tzinfo=NYC)
    assert to_tz(nyc, UTC).astimezone(NYC) == nyc


def test_to_tz_rejects_naive() -> None:
    with pytest.raises(ValueError, match="naive"):
        to_tz(datetime(2026, 5, 25, 9), UTC)


def test_weekday_of() -> None:
    assert weekday_of(datetime(2026, 5, 25, tzinfo=UTC)) == "mon"
    assert weekday_of(datetime(2026, 5, 31, tzinfo=UTC)) == "sun"


def test_weekday_of_rejects_naive() -> None:
    with pytest.raises(ValueError, match="tz-aware"):
        weekday_of(datetime(2026, 5, 25))


def test_is_weekend() -> None:
    assert is_weekend(datetime(2026, 5, 30, tzinfo=UTC))  # Saturday
    assert not is_weekend(datetime(2026, 5, 25, tzinfo=UTC))  # Monday


@pytest.mark.parametrize(
    ("hour", "expected"),
    [
        (0, "night"),
        (4, "night"),
        (5, "early_morning"),
        (7, "early_morning"),
        (8, "morning"),
        (11, "morning"),
        (12, "afternoon"),
        (16, "afternoon"),
        (17, "evening"),
        (20, "evening"),
        (21, "night"),
        (23, "night"),
    ],
)
def test_classify_time_of_day(hour: int, expected: str) -> None:
    assert classify_time_of_day(datetime(2026, 5, 25, hour, tzinfo=UTC)) == expected


def test_time_of_day_bands_single() -> None:
    bands = time_of_day_bands_in(_at(2026, 5, 25, 9), _at(2026, 5, 25, 11))
    assert bands == ("morning",)


def test_time_of_day_bands_crosses_two() -> None:
    bands = time_of_day_bands_in(_at(2026, 5, 25, 11), _at(2026, 5, 25, 13))
    assert bands == ("morning", "afternoon")


def test_time_of_day_bands_rejects_non_positive() -> None:
    with pytest.raises(ValueError, match="end must be after start"):
        time_of_day_bands_in(_at(2026, 5, 25, 11), _at(2026, 5, 25, 11))


# ---------------------------------------------------------------------------
# bedtime_limit_for
# ---------------------------------------------------------------------------


def test_bedtime_limit_midnight() -> None:
    cutoff = bedtime_limit_for(datetime(2026, 5, 25).date(), "00:00", NYC)
    assert cutoff == datetime(2026, 5, 26, tzinfo=NYC)


def test_bedtime_limit_clock_time() -> None:
    cutoff = bedtime_limit_for(datetime(2026, 5, 25).date(), "22:30", NYC)
    assert cutoff == datetime(2026, 5, 25, 22, 30, tzinfo=NYC)


# ---------------------------------------------------------------------------
# Interval algebra
# ---------------------------------------------------------------------------


def test_overlaps_yes_and_no() -> None:
    a = (_at(2026, 5, 25, 9), _at(2026, 5, 25, 10))
    b = (_at(2026, 5, 25, 9, 30), _at(2026, 5, 25, 10, 30))
    c = (_at(2026, 5, 25, 11), _at(2026, 5, 25, 12))
    assert overlaps(a, b)
    assert not overlaps(a, c)


def test_merge_intervals_handles_overlap_and_touching() -> None:
    intervals = [
        (_at(2026, 5, 25, 9), _at(2026, 5, 25, 10)),
        (_at(2026, 5, 25, 10), _at(2026, 5, 25, 11)),  # touching merges
        (_at(2026, 5, 25, 11, 30), _at(2026, 5, 25, 12, 30)),
    ]
    merged = merge_intervals(intervals)
    assert merged == [
        (_at(2026, 5, 25, 9), _at(2026, 5, 25, 11)),
        (_at(2026, 5, 25, 11, 30), _at(2026, 5, 25, 12, 30)),
    ]


def test_merge_intervals_rejects_zero_length() -> None:
    with pytest.raises(ValueError, match="end must be after start"):
        merge_intervals([(_at(2026, 5, 25, 9), _at(2026, 5, 25, 9))])


def test_subtract_intervals_inside() -> None:
    base = (_at(2026, 5, 25, 9), _at(2026, 5, 25, 12))
    cut = [(_at(2026, 5, 25, 10), _at(2026, 5, 25, 11))]
    assert subtract_intervals(base, cut) == [
        (_at(2026, 5, 25, 9), _at(2026, 5, 25, 10)),
        (_at(2026, 5, 25, 11), _at(2026, 5, 25, 12)),
    ]


def test_subtract_intervals_full_cover() -> None:
    base = (_at(2026, 5, 25, 9), _at(2026, 5, 25, 10))
    cut = [(_at(2026, 5, 25, 8), _at(2026, 5, 25, 11))]
    assert subtract_intervals(base, cut) == []


def test_subtract_intervals_no_overlap() -> None:
    base = (_at(2026, 5, 25, 9), _at(2026, 5, 25, 10))
    cut = [(_at(2026, 5, 25, 12), _at(2026, 5, 25, 13))]
    assert subtract_intervals(base, cut) == [base]


def test_subtract_intervals_unsorted_overlapping_subtractions() -> None:
    base = (_at(2026, 5, 25, 9), _at(2026, 5, 25, 14))
    cut = [
        (_at(2026, 5, 25, 12), _at(2026, 5, 25, 13)),  # later first
        (_at(2026, 5, 25, 9, 30), _at(2026, 5, 25, 10)),
        (_at(2026, 5, 25, 9, 45), _at(2026, 5, 25, 10, 30)),  # overlaps prev
    ]
    assert subtract_intervals(base, cut) == [
        (_at(2026, 5, 25, 9), _at(2026, 5, 25, 9, 30)),
        (_at(2026, 5, 25, 10, 30), _at(2026, 5, 25, 12)),
        (_at(2026, 5, 25, 13), _at(2026, 5, 25, 14)),
    ]


def test_duration_minutes_floors() -> None:
    assert duration_minutes((_at(2026, 5, 25, 9), _at(2026, 5, 25, 10, 30))) == 90
    assert duration_minutes((_at(2026, 5, 25, 9), _at(2026, 5, 25, 9))) == 0
