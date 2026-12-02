"""Tests for ``describe_policy``."""

from __future__ import annotations

from openschedule.core.describe import describe_policy
from openschedule.core.policy import derive_policy
from openschedule.core.types import (
    PolicyOverrides,
    SessionHint,
    UnavailableHours,
    WeeklyTarget,
)


def test_describe_default_policy() -> None:
    summary = describe_policy(derive_policy(timezone="America/New_York"))
    assert "default" in summary.headline
    assert "America/New_York" in summary.headline
    assert summary.doctrine == "default"
    assert summary.timezone == "America/New_York"
    # No targets/hints/notes by default.
    assert all("Weekly targets" not in b for b in summary.bullets)


def test_describe_with_targets_and_hints() -> None:
    summary = describe_policy(
        derive_policy(
            timezone="UTC",
            doctrine="pomodoro",
            overrides=PolicyOverrides(
                weekly_targets=(
                    WeeklyTarget(category="Piano", target_minutes=180, priority="must"),
                ),
                session_hints=(
                    SessionHint(
                        category="Piano",
                        min_block_minutes=25,
                        preferred_block_minutes=25,
                        max_block_minutes=25,
                    ),
                ),
                custom_notes="ramp up before the recital",
            ),
        )
    )
    assert any("Weekly targets" in b for b in summary.bullets)
    assert any("Piano: 180m (must)" in b for b in summary.bullets)
    assert any("Session hints" in b for b in summary.bullets)
    assert any("ramp up before the recital" in b for b in summary.bullets)


def test_summary_round_trip_via_raw() -> None:
    policy = derive_policy(timezone="UTC", doctrine="ultradian")
    summary = describe_policy(policy)
    assert summary.raw == policy


def test_describe_lists_unavailable_hours() -> None:
    work = UnavailableHours(days=("mon", "fri"), start="09:00", end="17:00", label="work")
    policy = derive_policy(timezone="UTC", overrides=PolicyOverrides(unavailable=(work,)))
    assert "Unavailable mon, fri 09:00-17:00 (work)." in describe_policy(policy).bullets
