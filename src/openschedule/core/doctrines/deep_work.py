"""Deep work doctrine.

Long, uninterrupted blocks (90-240 minutes) with substantial breaks and
no weekend work. Use when the user has flagged a deep-work week or the
task list is dominated by cognitively demanding work.
"""

from __future__ import annotations

from openschedule.core.types import Doctrine

DOCTRINE = Doctrine(
    name="deep_work",
    description=(
        "Long uninterrupted blocks (90-240m) with 30-minute breaks. No "
        "weekend work. For weeks dominated by cognitively demanding tasks."
    ),
    default_min_block_minutes=90,
    default_max_block_minutes=240,
    default_preferred_block_minutes=120,
    min_break_minutes=30,
    max_consecutive_focus_minutes=240,
    transition_buffer_minutes=10,
    weekend_work_allowed=False,
    max_weekend_minutes_per_day=0,
    day_start="08:00",
    bedtime="00:00",
)
