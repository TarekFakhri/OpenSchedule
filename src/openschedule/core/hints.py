"""Apply doctrine-derived session defaults to a list of tasks.

Idempotent: explicit task fields are never clobbered. Tasks without a
``category``, or whose category isn't covered by the doctrine's
``session_hints`` plus the doctrine defaults, fall back to the doctrine's
default block sizes.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from openschedule.core.doctrines import get_doctrine

if TYPE_CHECKING:
    from collections.abc import Sequence

    from openschedule.core.types import Doctrine, DoctrineName, SessionHint, Task


def apply_session_hints(
    tasks: Sequence[Task],
    doctrine: DoctrineName = "default",
) -> tuple[Task, ...]:
    """Return ``tasks`` with min/max/preferred block fields filled in
    from the doctrine when not already set by the task itself."""
    doc = get_doctrine(doctrine)
    by_category = {hint.category: hint for hint in doc.session_hints}
    return tuple(_apply_one(task, doc, by_category) for task in tasks)


def _apply_one(
    task: Task,
    doctrine: Doctrine,
    by_category: dict[str, SessionHint],
) -> Task:
    hint = by_category.get(task.category) if task.category else None

    min_block = task.min_block_minutes or (
        hint.min_block_minutes if hint else doctrine.default_min_block_minutes
    )
    max_block = task.max_block_minutes or (
        hint.max_block_minutes if hint else doctrine.default_max_block_minutes
    )

    splittable = task.splittable
    if (
        not splittable
        and task.desired_total_minutes is not None
        and task.desired_total_minutes > max_block
    ):
        splittable = True

    desired_occurrences = task.desired_occurrences
    if desired_occurrences is None and task.desired_total_minutes is not None:
        desired_occurrences = max(1, math.ceil(task.desired_total_minutes / max_block))

    estimated = task.estimated_minutes
    if estimated is None:
        if task.desired_total_minutes is not None:
            estimated = min(task.desired_total_minutes, max_block)
        else:
            preferred = (
                hint.preferred_block_minutes if hint else doctrine.default_preferred_block_minutes
            )
            estimated = preferred

    preference = task.preference
    if (
        preference is None
        and hint
        and hint.preferred_time_of_day
        and len(hint.preferred_time_of_day) == 1
    ):
        # Promote a single preferred time-of-day band to a coarser preference
        # signal so downstream primitives can use it without parsing hint
        # internals. Multi-band hints stay None.
        band = hint.preferred_time_of_day[0]
        if band in {"early_morning", "morning"}:
            preference = "morning"
        elif band == "evening":
            preference = "evening"

    # Doctrine sizes must not contradict the task itself: a single-block
    # task's block is its estimate, and no block can exceed the total.
    total = task.desired_total_minutes or estimated
    if task.min_block_minutes is None:
        min_block = min(min_block, estimated if not splittable else total)
    if task.max_block_minutes is None and not splittable:
        max_block = max(max_block, estimated)

    return task.model_copy(
        update={
            "min_block_minutes": min_block,
            "max_block_minutes": max_block,
            "splittable": splittable,
            "desired_occurrences": desired_occurrences,
            "estimated_minutes": estimated,
            "preference": preference,
        }
    )
