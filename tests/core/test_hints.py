"""Tests for ``apply_session_hints``."""

from __future__ import annotations

from openschedule.core.hints import apply_session_hints
from openschedule.core.types import Task


def test_unknown_category_uses_doctrine_defaults() -> None:
    task = Task(id="t1", title="x", category="Mystery")
    [enriched] = apply_session_hints([task], doctrine="default")
    assert enriched.min_block_minutes == 30
    assert enriched.max_block_minutes == 90
    assert enriched.estimated_minutes == 60


def test_explicit_fields_are_preserved() -> None:
    task = Task(
        id="t1",
        title="x",
        category="Piano",
        min_block_minutes=15,
        max_block_minutes=20,
        estimated_minutes=18,
    )
    [enriched] = apply_session_hints([task], doctrine="pomodoro")
    assert enriched.min_block_minutes == 15
    assert enriched.max_block_minutes == 20
    assert enriched.estimated_minutes == 18


def test_idempotent() -> None:
    task = Task(id="t1", title="x", category="Piano")
    once = apply_session_hints([task], doctrine="default")
    twice = apply_session_hints(once, doctrine="default")
    assert once == twice


def test_doctrine_choice_changes_block_sizes() -> None:
    task = Task(id="t1", title="x", category="Piano")
    [pom] = apply_session_hints([task], doctrine="pomodoro")
    [deep] = apply_session_hints([task], doctrine="deep_work")
    assert pom.max_block_minutes == 25
    assert deep.max_block_minutes == 240


def test_oversized_total_promotes_splittable() -> None:
    task = Task(
        id="t1",
        title="x",
        category="Piano",
        desired_total_minutes=240,
        splittable=False,
    )
    [enriched] = apply_session_hints([task], doctrine="default")
    assert enriched.splittable is True


def test_desired_total_implies_occurrences() -> None:
    task = Task(id="t1", title="x", category="Piano", desired_total_minutes=180)
    [enriched] = apply_session_hints([task], doctrine="default")
    # 180 / 90 max = 2 occurrences
    assert enriched.desired_occurrences == 2


def test_estimated_minutes_default_when_no_hints() -> None:
    task = Task(id="t1", title="x")
    [enriched] = apply_session_hints([task], doctrine="default")
    # No category → doctrine default preferred minutes (60).
    assert enriched.estimated_minutes == 60


def test_single_block_task_keeps_its_own_size() -> None:
    [task] = apply_session_hints([Task(id="t", title="Call", estimated_minutes=30)], "deep_work")
    assert task.min_block_minutes == 30
    assert task.max_block_minutes is not None
    assert task.max_block_minutes >= 30


def test_long_single_block_task_is_not_capped_below_its_estimate() -> None:
    [task] = apply_session_hints([Task(id="t", title="Taxes", estimated_minutes=90)], "buffered")
    assert task.max_block_minutes == 90
