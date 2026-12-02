"""Per-block pre-flight check.

``check_block`` lets the agent test a single candidate before committing
it to the plan. It runs the same validators as ``validate_plan`` but
scopes them to issues that involve the candidate, and offers
``suggest_placements`` alternatives when the block fails so the agent
can pivot without re-prompting.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from openschedule.core.placement import suggest_placements
from openschedule.core.types import (
    CheckResult,
    Plan,
    RankedSlot,
)
from openschedule.core.validate import validate_with_policy

if TYPE_CHECKING:
    from collections.abc import Sequence

    from openschedule.core.types import (
        AvailabilityWindow,
        BusyWindow,
        Policy,
        ScheduleBlock,
        Task,
        ValidationIssue,
    )


def check_block(
    candidate: ScheduleBlock,
    current_plan: Plan,
    busy: Sequence[BusyWindow],
    policy: Policy,
    tasks: Sequence[Task] = (),
    availability: Sequence[AvailabilityWindow] = (),
) -> CheckResult:
    """Test ``candidate`` against ``current_plan`` + ``busy`` + ``policy``.

    The agent supplies ``tasks`` (and optionally ``availability``) when it
    wants the result to surface task-level issues and alternatives if the
    candidate fails.
    """
    extended = Plan(
        range=current_plan.range,
        blocks=(*current_plan.blocks, candidate),
    )
    full_result = validate_with_policy(extended, busy, policy, tasks)
    candidate_issues = _issues_about(full_result.issues, candidate.id)
    has_error = any(issue.severity == "error" for issue in candidate_issues)
    ok = not has_error

    alternatives: tuple[RankedSlot, ...] = ()
    if not ok and tasks and availability:
        task = next((t for t in tasks if t.id == candidate.task_id), None)
        if task is not None:
            alternatives = suggest_placements(
                task,
                availability,
                policy,
                current_plan=current_plan,
                limit=5,
            )

    return CheckResult(
        ok=ok,
        candidate=candidate,
        issues=candidate_issues,
        suggested_alternatives=alternatives,
    )


def _issues_about(
    issues: Sequence[ValidationIssue],
    block_id: str,
) -> tuple[ValidationIssue, ...]:
    return tuple(issue for issue in issues if _issue_mentions_block(issue, block_id))


def _issue_mentions_block(issue: ValidationIssue, block_id: str) -> bool:
    block_field = getattr(issue, "block_id", None)
    other_field = getattr(issue, "other_block_id", None)
    return block_id in (block_field, other_field)
