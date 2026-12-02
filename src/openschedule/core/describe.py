"""Human-readable descriptions of resolved policies.

Presentation-only: ``describe_policy`` returns a stable structured
summary (``headline`` + bullet points) the agent can quote in chat or
log alongside its planning rationale.
"""

from __future__ import annotations

from openschedule.core.types import Policy, PolicySummary


def describe_policy(policy: Policy) -> PolicySummary:
    headline = (
        f"Doctrine `{policy.doctrine}` in {policy.timezone}, "
        f"day {policy.day_start} to {policy.bedtime}, "
        f"{'weekend work allowed' if policy.weekend_work_allowed else 'no weekend work'}."
    )

    bullets: list[str] = []
    bullets.append(
        f"Minimum break between blocks: {policy.min_break_minutes}m "
        f"(transition buffer: {policy.transition_buffer_minutes}m)."
    )
    bullets.append(f"Maximum consecutive focus minutes: {policy.max_consecutive_focus_minutes}m.")
    bullets.extend(
        f"Unavailable {', '.join(rule.days)} {rule.start}-{rule.end}"
        + (f" ({rule.label})." if rule.label else ".")
        for rule in policy.unavailable
    )
    if policy.max_weekend_minutes_per_day is not None:
        bullets.append(f"Weekend work cap: {policy.max_weekend_minutes_per_day}m per weekend day.")

    if policy.weekly_targets:
        bullets.append("Weekly targets:")
        bullets.extend(
            f"  - {target.category}: {target.target_minutes}m ({target.priority})"
            for target in policy.weekly_targets
        )

    if policy.session_hints:
        bullets.append("Session hints:")
        bullets.extend(
            f"  - {hint.category}: {hint.min_block_minutes}-{hint.max_block_minutes}m "
            f"(preferred {hint.preferred_block_minutes}m)"
            for hint in policy.session_hints
        )

    if policy.custom_notes:
        bullets.append(f"Custom notes: {policy.custom_notes}")

    return PolicySummary(
        headline=headline,
        bullets=tuple(bullets),
        doctrine=policy.doctrine,
        timezone=policy.timezone,
        raw=policy,
    )
