"""Tests for ``derive_weekly_targets``."""

from __future__ import annotations

from openschedule.core.types import Task
from openschedule.core.weekly_targets import derive_weekly_targets


def test_no_tasks_no_targets() -> None:
    assert derive_weekly_targets([]) == ()


def test_task_without_category_produces_no_target() -> None:
    tasks = [Task(id="t1", title="x", desired_total_minutes=120)]
    assert derive_weekly_targets(tasks) == ()


def test_task_without_explicit_intent_is_skipped() -> None:
    tasks = [Task(id="t1", title="x", category="Piano")]
    assert derive_weekly_targets(tasks) == ()


def test_desired_total_minutes_is_used() -> None:
    tasks = [
        Task(id="t1", title="x", category="Piano", desired_total_minutes=180),
    ]
    targets = derive_weekly_targets(tasks)
    assert targets == (
        # default priority=medium -> "nice"
        type(targets[0])(category="Piano", target_minutes=180, priority="nice"),
    )


def test_desired_occurrences_times_estimated_minutes() -> None:
    tasks = [
        Task(
            id="t1",
            title="x",
            category="Piano",
            desired_occurrences=3,
            estimated_minutes=45,
        ),
    ]
    targets = derive_weekly_targets(tasks)
    assert len(targets) == 1
    assert targets[0].target_minutes == 135


def test_categories_aggregate() -> None:
    tasks = [
        Task(id="t1", title="x", category="Piano", desired_total_minutes=120),
        Task(id="t2", title="y", category="Piano", desired_total_minutes=60),
        Task(id="t3", title="z", category="Reading", desired_total_minutes=30),
    ]
    targets = {t.category: t for t in derive_weekly_targets(tasks)}
    assert targets["Piano"].target_minutes == 180
    assert targets["Reading"].target_minutes == 30


def test_priority_promotes_to_must() -> None:
    tasks = [
        Task(
            id="t1",
            title="x",
            category="Piano",
            desired_total_minutes=60,
            priority="medium",
        ),
        Task(
            id="t2",
            title="y",
            category="Piano",
            desired_total_minutes=60,
            priority="critical",
        ),
    ]
    target = derive_weekly_targets(tasks)[0]
    assert target.priority == "must"


def test_priority_promotes_to_should_for_high_only() -> None:
    tasks = [
        Task(
            id="t1",
            title="x",
            category="Piano",
            desired_total_minutes=60,
            priority="medium",
        ),
        Task(
            id="t2",
            title="y",
            category="Piano",
            desired_total_minutes=60,
            priority="high",
        ),
    ]
    target = derive_weekly_targets(tasks)[0]
    assert target.priority == "should"
