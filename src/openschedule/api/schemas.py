"""Request envelopes shared by the REST API and the CLI.

Each envelope's ``run`` is the one place its fields map onto a primitive,
so every transport calls it identically.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from openschedule import core
from openschedule.core.types import (
    AvailabilityWindow,
    BusyWindow,
    CheckResult,
    Doctrine,
    DoctrineName,
    FeasibilityReport,
    Plan,
    Policy,
    PolicyOverrides,
    PolicySummary,
    RankedSlot,
    ScheduleBlock,
    ScheduleContext,
    ScheduleResult,
    Task,
    TimeRange,
    ValidationResult,
    WeeklyTarget,
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DescribeDoctrineRequest(_Strict):
    name: DoctrineName

    def run(self) -> Doctrine:
        return core.describe_doctrine(self.name)


class DeriveWeeklyTargetsRequest(_Strict):
    tasks: Sequence[Task]

    def run(self) -> tuple[WeeklyTarget, ...]:
        return core.derive_weekly_targets(self.tasks)


class DerivePolicyRequest(_Strict):
    timezone: str
    doctrine: DoctrineName = "default"
    overrides: PolicyOverrides | None = None
    range: TimeRange | None = None

    def run(self) -> Policy:
        return core.derive_policy(self.timezone, self.doctrine, self.overrides, self.range)


class ApplySessionHintsRequest(_Strict):
    tasks: Sequence[Task]
    doctrine: DoctrineName = "default"

    def run(self) -> tuple[Task, ...]:
        return core.apply_session_hints(self.tasks, self.doctrine)


class ComputeAvailabilityWindowsRequest(_Strict):
    busy: Sequence[BusyWindow]
    range: TimeRange
    policy: Policy

    def run(self) -> tuple[AvailabilityWindow, ...]:
        return core.compute_availability_windows(self.busy, self.range, self.policy)


class FeasibilityReportRequest(_Strict):
    tasks: Sequence[Task]
    availability: Sequence[AvailabilityWindow]
    policy: Policy

    def run(self) -> FeasibilityReport:
        return core.feasibility_report(self.tasks, self.availability, self.policy)


class PrepareScheduleRequest(_Strict):
    tasks: Sequence[Task]
    busy: Sequence[BusyWindow]
    range: TimeRange
    timezone: str
    doctrine: DoctrineName = "default"
    overrides: PolicyOverrides | None = None

    def run(self) -> ScheduleContext:
        return core.prepare_schedule(
            self.tasks, self.busy, self.range, self.timezone, self.doctrine, self.overrides
        )


class PlanScheduleRequest(_Strict):
    tasks: Sequence[Task]
    busy: Sequence[BusyWindow]
    range: TimeRange
    timezone: str
    doctrine: DoctrineName = "default"
    overrides: PolicyOverrides | None = None
    fixed_blocks: Sequence[ScheduleBlock] = ()
    movable_blocks: Sequence[ScheduleBlock] = ()
    now: datetime | None = None

    def run(self) -> ScheduleResult:
        return core.plan_schedule(
            self.tasks,
            self.busy,
            self.range,
            self.timezone,
            doctrine=self.doctrine,
            overrides=self.overrides,
            fixed_blocks=self.fixed_blocks,
            movable_blocks=self.movable_blocks,
            now=self.now,
        )


class SuggestPlacementsRequest(_Strict):
    task: Task
    availability: Sequence[AvailabilityWindow]
    policy: Policy
    current_plan: Plan | None = None
    limit: int = 10

    def run(self) -> tuple[RankedSlot, ...]:
        return core.suggest_placements(
            self.task, self.availability, self.policy, self.current_plan, self.limit
        )


class CheckBlockRequest(_Strict):
    candidate: ScheduleBlock
    current_plan: Plan
    busy: Sequence[BusyWindow]
    policy: Policy
    tasks: Sequence[Task] = ()
    availability: Sequence[AvailabilityWindow] = ()

    def run(self) -> CheckResult:
        return core.check_block(
            self.candidate, self.current_plan, self.busy, self.policy, self.tasks, self.availability
        )


class ValidatePlanRequest(_Strict):
    plan: Plan
    tasks: Sequence[Task]
    busy: Sequence[BusyWindow]
    timezone: str
    doctrine: DoctrineName = "default"
    overrides: PolicyOverrides | None = None

    def run(self) -> ValidationResult:
        return core.validate_plan(
            self.plan,
            self.tasks,
            self.busy,
            self.timezone,
            doctrine=self.doctrine,
            overrides=self.overrides,
        )


class DescribePolicyRequest(_Strict):
    policy: Policy

    def run(self) -> PolicySummary:
        return core.describe_policy(self.policy)
