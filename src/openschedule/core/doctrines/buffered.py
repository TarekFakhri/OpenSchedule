"""Buffered doctrine.

Modest block sizes plus a 15-minute transition buffer between blocks.
Use when the user's days are interrupt-heavy or context-switch costs are
high; the buffer prevents cascading delays.
"""

from __future__ import annotations

from openschedule.core.types import Doctrine

DOCTRINE = Doctrine(
    name="buffered",
    description=(
        "Modest blocks (30-60m) with a 15-minute transition buffer between "
        "every block. Prevents cascading delays in interrupt-heavy weeks."
    ),
    default_min_block_minutes=30,
    default_max_block_minutes=60,
    default_preferred_block_minutes=45,
    min_break_minutes=15,
    max_consecutive_focus_minutes=120,
    transition_buffer_minutes=15,
    weekend_work_allowed=True,
    max_weekend_minutes_per_day=120,
    day_start="08:00",
    bedtime="00:00",
)
