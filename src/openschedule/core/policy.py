"""Project a doctrine into a fully-resolved ``Policy``.

``derive_policy`` takes a doctrine plus optional sparse overrides and
returns the policy used by every other primitive. It does *not*
auto-derive weekly targets; call ``derive_weekly_targets`` explicitly
and pass the result via ``overrides.weekly_targets`` if you want them.
This keeps the agent in control of how aggressively to plan.
"""

from __future__ import annotations

from openschedule.core.doctrines import get_doctrine
from openschedule.core.types import (
    DoctrineName,
    Policy,
    PolicyOverrides,
    TimeRange,
)


def derive_policy(
    timezone: str,
    doctrine: DoctrineName = "default",
    overrides: PolicyOverrides | None = None,
    range: TimeRange | None = None,
) -> Policy:
    """Return a fully-resolved ``Policy``.

    Field-level merge rules:
    - Scalars on ``overrides`` replace the doctrine value.
    - List/tuple fields (``unavailable``, ``session_hints``,
      ``weekly_targets``) replace wholesale, with no element-level deep merge.
    """
    doc = get_doctrine(doctrine)
    o = overrides or PolicyOverrides()

    return Policy(
        timezone=timezone,
        doctrine=doctrine,
        day_start=o.day_start if o.day_start is not None else doc.day_start,
        bedtime=o.bedtime if o.bedtime is not None else doc.bedtime,
        min_break_minutes=(
            o.min_break_minutes if o.min_break_minutes is not None else doc.min_break_minutes
        ),
        max_consecutive_focus_minutes=(
            o.max_consecutive_focus_minutes
            if o.max_consecutive_focus_minutes is not None
            else doc.max_consecutive_focus_minutes
        ),
        transition_buffer_minutes=(
            o.transition_buffer_minutes
            if o.transition_buffer_minutes is not None
            else doc.transition_buffer_minutes
        ),
        weekend_work_allowed=(
            o.weekend_work_allowed
            if o.weekend_work_allowed is not None
            else doc.weekend_work_allowed
        ),
        max_weekend_minutes_per_day=(
            o.max_weekend_minutes_per_day
            if o.max_weekend_minutes_per_day is not None
            else doc.max_weekend_minutes_per_day
        ),
        unavailable=o.unavailable if o.unavailable is not None else (),
        weekly_targets=o.weekly_targets if o.weekly_targets is not None else (),
        session_hints=o.session_hints if o.session_hints is not None else doc.session_hints,
        custom_notes=o.custom_notes,
        range=range,
    )
