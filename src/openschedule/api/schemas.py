"""Request envelopes for primitives that take more than one argument."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from openschedule.core.types import (
    AvailabilityWindow,
    BusyWindow,
    DoctrineName,
    Plan,
    Policy,
    PolicyOverrides,
    ScheduleBlock,
    Task,
    TimeRange,
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DescribeDoctrineRequest(_Strict):
    name: DoctrineName


class DeriveWeeklyTargetsRequest(_Strict):
    tasks: Sequence[Task]


class DerivePolicyRequest(_Strict):
    timezone: str
    doctrine: DoctrineName = "default"
    overrides: PolicyOverrides | None = None
    range: TimeRange | None = None


class ApplySessionHintsRequest(_Strict):
    tasks: Sequence[Task]
    doctrine: DoctrineName = "default"


class ComputeAvailabilityWindowsRequest(_Strict):
    busy: Sequence[BusyWindow]
    range: TimeRange
    policy: Policy


class FeasibilityReportRequest(_Strict):
    tasks: Sequence[Task]
    availability: Sequence[AvailabilityWindow]
    policy: Policy


class PrepareScheduleRequest(_Strict):
    tasks: Sequence[Task]
    busy: Sequence[BusyWindow]
    range: TimeRange
    timezone: str
    doctrine: DoctrineName = "default"
    overrides: PolicyOverrides | None = None


class PlanScheduleRequest(PrepareScheduleRequest):
    fixed_blocks: Sequence[ScheduleBlock] = ()


class SuggestPlacementsRequest(_Strict):
    task: Task
    availability: Sequence[AvailabilityWindow]
    policy: Policy
    current_plan: Plan | None = None
    limit: int = 10


class CheckBlockRequest(_Strict):
    candidate: ScheduleBlock
    current_plan: Plan
    busy: Sequence[BusyWindow]
    policy: Policy
    tasks: Sequence[Task] = ()
    availability: Sequence[AvailabilityWindow] = ()


class ValidatePlanRequest(_Strict):
    plan: Plan
    busy: Sequence[BusyWindow]
    policy: Policy
    tasks: Sequence[Task]


class DescribePolicyRequest(_Strict):
    policy: Policy
