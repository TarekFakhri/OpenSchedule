"""Pure datetime, interval, and clock-time helpers.

Every function here is total: same inputs always produce the same
outputs, no I/O, no clock reads. This is what makes the rest of the
library trustworthy from inside an agent loop.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import tzinfo

    from openschedule.core.types import TimeOfDay, Weekday

# Iso 8601 weekday index (Mon = 0) → our Literal alias.
_WEEKDAY_BY_INDEX: tuple[Weekday, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

# Half-open clock-time bands. A datetime falls in exactly one band based on
# the local hour of its ``start``.
_TIME_OF_DAY_BANDS: tuple[tuple[int, int, TimeOfDay], ...] = (
    (5, 8, "early_morning"),
    (8, 12, "morning"),
    (12, 17, "afternoon"),
    (17, 21, "evening"),
    # Night wraps around midnight; handled specially below.
    (21, 24, "night"),
    (0, 5, "night"),
)

BAND_START_HOURS: tuple[int, ...] = tuple(sorted({low for low, _, _ in _TIME_OF_DAY_BANDS}))


# ---------------------------------------------------------------------------
# Parsing / tz coercion
# ---------------------------------------------------------------------------


def parse_instant(value: str | datetime, tz: tzinfo | None = None) -> datetime:
    """Parse an ISO 8601 datetime or all-day date string into a tz-aware
    ``datetime``.

    - ``"YYYY-MM-DD"`` → midnight in ``tz`` (which must then be provided).
    - ISO 8601 with offset (``"...+05:00"``, ``"...Z"``) → as written.
    - Naive ISO 8601 → ``ValueError`` unless ``tz`` is given, in which case
      ``tz`` is attached.
    """
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value
        if tz is None:
            raise ValueError("naive datetime requires an explicit tz")
        return value.replace(tzinfo=tz)

    text = value.strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        if tz is None:
            raise ValueError(f"all-day date {text!r} requires an explicit tz")
        d = date.fromisoformat(text)
        return datetime(d.year, d.month, d.day, tzinfo=tz)

    normalized = text.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        if tz is None:
            raise ValueError(f"naive datetime {text!r} requires an explicit tz")
        parsed = parsed.replace(tzinfo=tz)
    return parsed


def to_tz(value: datetime, tz: tzinfo) -> datetime:
    """Convert a tz-aware ``datetime`` into ``tz``. Raises if naive."""
    if value.tzinfo is None:
        raise ValueError("cannot convert naive datetime")
    return value.astimezone(tz)


# ---------------------------------------------------------------------------
# Calendar helpers
# ---------------------------------------------------------------------------


def weekday_of(value: datetime) -> Weekday:
    """Return our 3-letter weekday literal for a tz-aware datetime."""
    if value.tzinfo is None:
        raise ValueError("weekday_of requires a tz-aware datetime")
    return _WEEKDAY_BY_INDEX[value.weekday()]


def is_weekend(value: datetime) -> bool:
    return weekday_of(value) in {"sat", "sun"}


def classify_time_of_day(value: datetime) -> TimeOfDay:
    """Classify a tz-aware datetime by local clock hour."""
    if value.tzinfo is None:
        raise ValueError("classify_time_of_day requires a tz-aware datetime")
    hour = value.hour
    for low, high, label in _TIME_OF_DAY_BANDS:
        if low <= hour < high:
            return label
    raise AssertionError(f"unreachable: hour={hour}")  # pragma: no cover


def time_of_day_bands_in(start: datetime, end: datetime) -> tuple[TimeOfDay, ...]:
    """Distinct time-of-day bands the half-open interval ``[start, end)``
    crosses, in chronological order. Always at least one element."""
    if end <= start:
        raise ValueError("end must be after start")
    bands: list[TimeOfDay] = []
    cursor = start
    seen: set[TimeOfDay] = set()
    while cursor < end:
        label = classify_time_of_day(cursor)
        if label not in seen:
            bands.append(label)
            seen.add(label)
        # Advance to the next clock-hour boundary in the same tz.
        cursor = (cursor + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    return tuple(bands)


def day_start_for(local_date: date, day_start_hhmm: str, tz: tzinfo) -> datetime:
    """Return the earliest a block may start on ``local_date``."""
    hour, minute = (int(p) for p in day_start_hhmm.split(":"))
    return datetime.combine(local_date, time(hour, minute), tzinfo=tz)


def bedtime_limit_for(local_date: date, bedtime_hhmm: str, tz: tzinfo) -> datetime:
    """Return the cutoff datetime for blocks starting on ``local_date``.

    ``00:00`` means "must finish before next midnight" (i.e. don't cross
    midnight). Otherwise the cutoff is that clock time on the same date.
    """
    hour, minute = (int(p) for p in bedtime_hhmm.split(":"))
    if hour == 0 and minute == 0:
        return datetime.combine(local_date + timedelta(days=1), time(0, 0), tzinfo=tz)
    return datetime.combine(local_date, time(hour, minute), tzinfo=tz)


# ---------------------------------------------------------------------------
# Interval algebra (half-open intervals: [start, end))
# ---------------------------------------------------------------------------


Interval = tuple[datetime, datetime]


def overlaps(a: Interval, b: Interval) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def merge_intervals(intervals: Iterable[Interval]) -> list[Interval]:
    """Merge overlapping or touching intervals. Output is sorted by start."""
    sorted_intervals = sorted(intervals, key=lambda iv: iv[0])
    merged: list[Interval] = []
    for start, end in sorted_intervals:
        if end <= start:
            raise ValueError("interval end must be after start")
        if merged and start <= merged[-1][1]:
            prev_start, prev_end = merged[-1]
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def subtract_intervals(
    base: Interval,
    subtract: Iterable[Interval],
) -> list[Interval]:
    """Return the parts of ``base`` not covered by any interval in
    ``subtract``. ``subtract`` need not be sorted or disjoint."""
    base_start, base_end = base
    if base_end <= base_start:
        raise ValueError("base interval end must be after start")

    cuts = merge_intervals(
        (max(s, base_start), min(e, base_end))
        for s, e in subtract
        if max(s, base_start) < min(e, base_end)
    )

    result: list[Interval] = []
    cursor = base_start
    for cut_start, cut_end in cuts:
        if cursor < cut_start:
            result.append((cursor, cut_start))
        cursor = max(cursor, cut_end)
    if cursor < base_end:
        result.append((cursor, base_end))
    return result


def duration_minutes(interval: Interval) -> int:
    """Whole minutes (floored) in a half-open interval."""
    start, end = interval
    if end <= start:
        return 0
    return int((end - start).total_seconds() // 60)
