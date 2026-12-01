"""Pomodoro doctrine.

Fixed 25-minute focus blocks separated by 5-minute breaks. Use for
shallow execution work, code review, email batches, or anywhere
consistency and momentum matter more than long uninterrupted runs.
"""

from __future__ import annotations

from openschedule.core.types import Doctrine

DOCTRINE = Doctrine(
    name="pomodoro",
    description=(
        "Fixed 25-minute focus blocks separated by 5-minute breaks. Best for "
        "shallow execution work where consistency beats deep focus."
    ),
    default_min_block_minutes=25,
    default_max_block_minutes=25,
    default_preferred_block_minutes=25,
    min_break_minutes=5,
    max_consecutive_focus_minutes=100,
    transition_buffer_minutes=0,
    weekend_work_allowed=True,
    max_weekend_minutes_per_day=None,
    day_start="08:00",
    bedtime="00:00",
)
