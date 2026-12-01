"""Default scheduling doctrine.

Sensible balanced defaults for a generalist week: 60-minute preferred
blocks, weekend work allowed but capped, modest transition buffers.
Use this when the agent has no signal that any other doctrine fits better.
"""

from __future__ import annotations

from openschedule.core.types import Doctrine

DOCTRINE = Doctrine(
    name="default",
    description=(
        "Balanced defaults: 60-minute preferred blocks, weekend work allowed "
        "with a 4h cap per day. Use when no specific philosophy applies."
    ),
    default_min_block_minutes=30,
    default_max_block_minutes=90,
    default_preferred_block_minutes=60,
    min_break_minutes=10,
    max_consecutive_focus_minutes=120,
    transition_buffer_minutes=5,
    weekend_work_allowed=True,
    max_weekend_minutes_per_day=240,
    day_start="08:00",
    bedtime="00:00",
)
