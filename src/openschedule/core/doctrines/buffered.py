"""Buffered doctrine.

Modest block sizes with 30-minute breaks between blocks. Use when the
user's days are interrupt-heavy or context-switch costs are high; the
slack keeps delays from cascading.
"""

from __future__ import annotations

from openschedule.core.types import Doctrine

DOCTRINE = Doctrine(
    name="buffered",
    description=(
        "Modest blocks (30-60m) with 30-minute breaks between blocks. "
        "Prevents cascading delays in interrupt-heavy weeks."
    ),
    default_min_block_minutes=30,
    default_max_block_minutes=60,
    default_preferred_block_minutes=45,
    min_break_minutes=30,
    max_consecutive_focus_minutes=120,
    weekend_work_allowed=True,
    max_weekend_minutes_per_day=120,
    day_start="08:00",
    bedtime="00:00",
)
