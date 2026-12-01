"""Default scheduling doctrine.

Balanced defaults for a generalist week: 60-minute preferred blocks, the
user's break as the only spacing, and no opinion about weekends.
Use this when the agent has no signal that any other doctrine fits better.
"""

from __future__ import annotations

from openschedule.core.types import Doctrine

DOCTRINE = Doctrine(
    name="default",
    description=(
        "Balanced defaults: 60-minute preferred blocks and short breaks. "
        "Use when no specific philosophy applies."
    ),
    default_min_block_minutes=30,
    default_max_block_minutes=90,
    default_preferred_block_minutes=60,
    min_break_minutes=10,
    max_consecutive_focus_minutes=120,
    transition_buffer_minutes=0,
    weekend_work_allowed=True,
    day_start="08:00",
    bedtime="00:00",
)
