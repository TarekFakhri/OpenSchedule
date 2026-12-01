"""Tests for ``derive_policy``."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from openschedule.core.errors import UnknownDoctrineError
from openschedule.core.policy import derive_policy
from openschedule.core.types import (
    PolicyOverrides,
    SessionHint,
    TimeRange,
    WeeklyTarget,
)


def test_default_doctrine_projection() -> None:
    policy = derive_policy(timezone="America/New_York")
    assert policy.doctrine == "default"
    assert policy.timezone == "America/New_York"
    assert policy.day_start == "08:00"
    assert policy.bedtime == "00:00"
    assert policy.min_break_minutes == 10
    assert policy.weekend_work_allowed is True
    assert policy.weekly_targets == ()
    assert policy.session_hints == ()


def test_override_clock_times_are_normalized() -> None:
    policy = derive_policy(timezone="UTC", overrides=PolicyOverrides(day_start="7:05"))
    assert policy.day_start == "07:05"


@pytest.mark.parametrize("value", ["2530", "25:00", "07:60", "7am"])
def test_override_rejects_malformed_clock_time(value: str) -> None:
    with pytest.raises(ValidationError):
        PolicyOverrides(bedtime=value)


def test_day_start_must_precede_bedtime() -> None:
    overrides = PolicyOverrides(day_start="23:00", bedtime="22:00")
    with pytest.raises(ValidationError, match="day_start must be before bedtime"):
        derive_policy(timezone="UTC", overrides=overrides)


def test_doctrine_choice_changes_fields() -> None:
    deep = derive_policy(timezone="UTC", doctrine="deep_work")
    assert deep.weekend_work_allowed is False
    assert deep.max_consecutive_focus_minutes == 240


def test_overrides_replace_doctrine_scalars() -> None:
    overrides = PolicyOverrides(
        bedtime="22:30",
        min_break_minutes=20,
        weekend_work_allowed=False,
        max_weekend_minutes_per_day=0,
        custom_notes="post-launch crunch week",
    )
    policy = derive_policy(timezone="UTC", overrides=overrides)
    assert policy.bedtime == "22:30"
    assert policy.min_break_minutes == 20
    assert policy.weekend_work_allowed is False
    assert policy.max_weekend_minutes_per_day == 0
    assert policy.custom_notes == "post-launch crunch week"


def test_overrides_replace_lists_wholesale() -> None:
    targets = (WeeklyTarget(category="Piano", target_minutes=180, priority="must"),)
    hints = (
        SessionHint(
            category="Piano",
            min_block_minutes=45,
            preferred_block_minutes=60,
            max_block_minutes=90,
        ),
    )
    policy = derive_policy(
        timezone="UTC",
        doctrine="deep_work",
        overrides=PolicyOverrides(weekly_targets=targets, session_hints=hints),
    )
    assert policy.weekly_targets == targets
    assert policy.session_hints == hints


def test_omitting_overrides_keeps_doctrine_session_hints() -> None:
    # Doctrines ship with empty session_hints today, but the rule is
    # "omitted means doctrine value", so verify the path is wired.
    policy = derive_policy(timezone="UTC")
    assert policy.session_hints == ()


def test_unknown_doctrine_raises() -> None:
    with pytest.raises(UnknownDoctrineError):
        derive_policy(timezone="UTC", doctrine="bogus")  # type: ignore[arg-type]


def test_range_passes_through() -> None:
    rng = TimeRange(start=datetime(2026, 5, 25, tzinfo=UTC), end=datetime(2026, 5, 31, tzinfo=UTC))
    policy = derive_policy(timezone="UTC", range=rng)
    assert policy.range == rng


def test_negative_min_break_override_rejected() -> None:
    with pytest.raises(ValidationError):
        PolicyOverrides(min_break_minutes=-5)
