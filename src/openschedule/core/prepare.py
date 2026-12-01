"""Compose the pre-placement primitives into a single call."""

from __future__ import annotations

from typing import TYPE_CHECKING

from openschedule.core.availability import compute_availability_windows
from openschedule.core.feasibility import feasibility_report
from openschedule.core.hints import apply_session_hints
from openschedule.core.policy import derive_policy
from openschedule.core.types import ScheduleContext

if TYPE_CHECKING:
    from collections.abc import Sequence

    from openschedule.core.types import (
        BusyWindow,
        DoctrineName,
        PolicyOverrides,
        Task,
        TimeRange,
    )


def prepare_schedule(
    tasks: Sequence[Task],
    busy: Sequence[BusyWindow],
    range: TimeRange,
    timezone: str,
    doctrine: DoctrineName = "default",
    overrides: PolicyOverrides | None = None,
) -> ScheduleContext:
    """Derive the policy, apply session hints, compute availability, and
    report feasibility, exactly as calling each primitive in turn would."""
    policy = derive_policy(timezone=timezone, doctrine=doctrine, overrides=overrides, range=range)
    hinted = apply_session_hints(tasks, doctrine=doctrine)
    availability = compute_availability_windows(busy, range, policy)
    return ScheduleContext(
        policy=policy,
        tasks=hinted,
        availability=availability,
        feasibility=feasibility_report(hinted, availability, policy),
    )
