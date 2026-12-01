"""Task-level arithmetic shared by several primitives."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from openschedule.core.types import ScheduleBlock, Task


def requested_minutes(task: Task) -> int:
    """Total minutes the task asks for across all of its blocks."""
    if task.desired_total_minutes is not None:
        return task.desired_total_minutes
    if task.desired_occurrences is not None and task.estimated_minutes is not None:
        return task.desired_occurrences * task.estimated_minutes
    return task.estimated_minutes or 0


def scheduled_minutes(task: Task, blocks: Iterable[ScheduleBlock]) -> int:
    """Minutes already placed for ``task`` in ``blocks``."""
    return sum(b.duration_minutes for b in blocks if b.task_id == task.id)


def next_block_minutes(task: Task, blocks: Iterable[ScheduleBlock]) -> int | None:
    """Length of the task's next block, or ``None`` once it is fully placed.

    Occurrence tasks repeat ``estimated_minutes``; splittable tasks take at
    most ``max_block_minutes`` at a time; anything else is a single block.
    """
    remaining = requested_minutes(task) - scheduled_minutes(task, blocks)
    if remaining <= 0:
        return None
    if task.desired_occurrences is not None and task.estimated_minutes is not None:
        return min(task.estimated_minutes, remaining)
    if (
        task.splittable
        and task.max_block_minutes is not None
        and remaining > task.max_block_minutes
    ):
        leftover = remaining - task.max_block_minutes
        if task.min_block_minutes and leftover < task.min_block_minutes:
            return max(remaining - task.min_block_minutes, task.min_block_minutes)
        return task.max_block_minutes
    return remaining
