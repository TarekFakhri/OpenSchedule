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
    BusyWindow,
    Doctrine,
    DoctrineName,
    Plan,
    PolicyOverrides,
    ScheduleBlock,
    ScheduleResult,
    Task,
    TimeRange,
    ValidationResult,
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DescribeDoctrineRequest(_Strict):
    name: DoctrineName

    def run(self) -> Doctrine:
        return core.describe_doctrine(self.name)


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
