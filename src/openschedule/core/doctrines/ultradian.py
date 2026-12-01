"""Ultradian rhythm doctrine.

90-minute focus cycles with 20-minute recovery periods, aligned to the
body's natural ultradian rhythm. Use when the agent expects sustained
focus tasks (writing, design, research) and the user benefits from
predictable recovery.
"""

from __future__ import annotations

from openschedule.core.types import Doctrine

DOCTRINE = Doctrine(
    name="ultradian",
    description=(
        "90-minute focus cycles with 20-minute recovery breaks. Aligns with "
        "the body's natural ultradian rhythm; suits sustained focus work."
    ),
    default_min_block_minutes=75,
    default_max_block_minutes=90,
    default_preferred_block_minutes=90,
    min_break_minutes=20,
    max_consecutive_focus_minutes=90,
    transition_buffer_minutes=0,
    weekend_work_allowed=True,
    max_weekend_minutes_per_day=None,
    day_start="08:00",
    bedtime="00:00",
)
