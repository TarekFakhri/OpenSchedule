"""Frozen pydantic v2 models: the wire format for every primitive.

All public input and output data types live here. Models are frozen
(``ConfigDict(frozen=True, extra="forbid")``) so they can be hashed, safely
shared between primitives, and compared with ``==`` without surprise.

Time is always tz-aware. Durations are integers in minutes, never
``timedelta`` on the wire.

Discriminated unions (``ValidationIssue``, ``InfeasibilityReason``)
live here too. Switching on ``code`` is the agent's contract; never parse
strings.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

if TYPE_CHECKING:
    from pydantic.config import JsonDict

# ---------------------------------------------------------------------------
# Closed enums (Literal types). Adding a value is a deliberate API change.
# ---------------------------------------------------------------------------

DoctrineName = Literal["default", "pomodoro", "ultradian", "deep_work", "buffered"]
TimeOfDay = Literal["early_morning", "morning", "afternoon", "evening", "night"]
Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
Severity = Literal["info", "warn", "error"]
Priority = Literal["low", "medium", "high", "critical"]
SchedulingPreference = Literal["deep", "shallow", "flexible", "morning", "evening"]
TargetPriority = Literal["must", "should", "nice"]
BlockSource = Literal["planned", "fixed", "manual"]
UnplacedReason = Literal["no_slot", "prereq_unplaced", "dependency_cycle"]


# ---------------------------------------------------------------------------
# Frozen base
# ---------------------------------------------------------------------------


def _unwrap_description(schema: JsonDict) -> None:
    # Docstrings wrap at the code's line length; agents read them as prose.
    description = schema.get("description")
    if isinstance(description, str):
        paragraphs = description.split("\n\n")
        schema["description"] = "\n\n".join(" ".join(p.split()) for p in paragraphs)


class _Frozen(BaseModel):
    """Frozen, strict pydantic base. All public types inherit from it."""

    model_config = ConfigDict(frozen=True, extra="forbid", json_schema_extra=_unwrap_description)


def _require_tzaware(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("datetime must be timezone-aware")
    return value


def _clock_time(value: str) -> str:
    hour, sep, minute = value.partition(":")
    if not (sep and hour.isdigit() and minute.isdigit()):
        raise ValueError("must be HH:MM")
    if not (int(hour) < 24 and int(minute) < 60):
        raise ValueError("must be a valid 24h clock time")
    return f"{int(hour):02d}:{int(minute):02d}"


def _require_waking_day(day_start: str, bedtime: str) -> None:
    # A bedtime of 00:00 means midnight at the end of the day.
    if bedtime != "00:00" and day_start >= bedtime:
        raise ValueError("day_start must be before bedtime")


ClockTime = Annotated[str, AfterValidator(_clock_time)]

_BREAK = "Minimum minutes between consecutive blocks."
_BUFFER = (
    "Extra minutes added on top of min_break_minutes, so consecutive blocks sit "
    "min_break_minutes + transition_buffer_minutes apart."
)


# ---------------------------------------------------------------------------
# Calendar types
# ---------------------------------------------------------------------------


class TimeRange(_Frozen):
    """Half-open interval ``[start, end)``. Both ends are tz-aware."""

    start: datetime
    end: datetime

    @field_validator("start", "end")
    @classmethod
    def _tz_required(cls, value: datetime) -> datetime:
        return _require_tzaware(value)

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.end <= self.start:
            raise ValueError("TimeRange end must be after start")
        return self


class BusyWindow(_Frozen):
    """An external commitment that scheduling must avoid.

    ``source`` is free-form (e.g. ``"google_calendar"``, ``"manual"``) and
    informational only.
    """

    start: datetime
    end: datetime
    title: str | None = None
    source: str | None = None

    @field_validator("start", "end")
    @classmethod
    def _tz_required(cls, value: datetime) -> datetime:
        return _require_tzaware(value)

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.end <= self.start:
            raise ValueError("BusyWindow end must be after start")
        return self


# ---------------------------------------------------------------------------
# Task
# ---------------------------------------------------------------------------


class Task(_Frozen):
    """A piece of work to schedule.

    ``category`` is a free-form string. Typos surface as
    ``UnknownCategoryIssue`` from ``validate_plan`` rather than as input
    validation errors.
    """

    id: str
    title: str
    category: str | None = None
    estimated_minutes: int | None = Field(default=None, gt=0)
    min_block_minutes: int | None = Field(default=None, gt=0)
    max_block_minutes: int | None = Field(default=None, gt=0)
    splittable: bool = False
    priority: Priority = "medium"
    deadline: datetime | None = None
    earliest_start: datetime | None = None
    latest_end: datetime | None = None
    desired_total_minutes: int | None = Field(default=None, gt=0)
    desired_occurrences: int | None = Field(default=None, gt=0)
    separate_days: bool = False  # occurrences never share a day
    preference: SchedulingPreference | None = None
    depends_on: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()

    @field_validator("deadline", "earliest_start", "latest_end")
    @classmethod
    def _tz_required(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _require_tzaware(value)

    @model_validator(mode="after")
    def _check_block_bounds(self) -> Self:
        if (
            self.min_block_minutes is not None
            and self.max_block_minutes is not None
            and self.min_block_minutes > self.max_block_minutes
        ):
            raise ValueError("min_block_minutes cannot exceed max_block_minutes")
        if (
            self.earliest_start is not None
            and self.latest_end is not None
            and self.earliest_start >= self.latest_end
        ):
            raise ValueError("earliest_start must be before latest_end")
        return self


# ---------------------------------------------------------------------------
# Schedule
# ---------------------------------------------------------------------------


class ScheduleBlock(_Frozen):
    """A single scheduled time block on the agent's draft plan."""

    id: str
    title: str
    category: str | None = None
    task_id: str | None = None
    start: datetime
    end: datetime
    source: BlockSource = "planned"

    @field_validator("start", "end")
    @classmethod
    def _tz_required(cls, value: datetime) -> datetime:
        return _require_tzaware(value)

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.end <= self.start:
            raise ValueError("ScheduleBlock end must be after start")
        return self

    @property
    def duration_minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


class Plan(_Frozen):
    """A draft plan over a time range."""

    range: TimeRange
    blocks: tuple[ScheduleBlock, ...] = ()


# ---------------------------------------------------------------------------
# Policy and Doctrine
# ---------------------------------------------------------------------------


class SessionHint(_Frozen):
    """Default block sizing and timing preferences for a category."""

    category: str
    min_block_minutes: int = Field(gt=0)
    max_block_minutes: int = Field(gt=0)
    preferred_block_minutes: int = Field(gt=0)
    splittable: bool = True
    preferred_time_of_day: tuple[TimeOfDay, ...] = ()
    preferred_weekdays: tuple[Weekday, ...] = ()

    @model_validator(mode="after")
    def _check_block_bounds(self) -> Self:
        if not (self.min_block_minutes <= self.preferred_block_minutes <= self.max_block_minutes):
            raise ValueError("SessionHint requires min <= preferred <= max block minutes")
        return self


class WeeklyTarget(_Frozen):
    """A weekly minutes target for a category."""

    category: str
    target_minutes: int = Field(gt=0)
    priority: TargetPriority = "should"


class Doctrine(_Frozen):
    """A named scheduling philosophy with default block sizing and rules.

    Doctrines are frozen constants, one per file in
    ``openschedule.core.doctrines``. They're projected into a ``Policy`` by
    ``derive_policy``, which then accepts overrides.
    """

    name: DoctrineName
    description: str
    default_min_block_minutes: int = Field(gt=0)
    default_max_block_minutes: int = Field(gt=0)
    default_preferred_block_minutes: int = Field(gt=0)
    min_break_minutes: int = Field(ge=0, description=_BREAK)
    max_consecutive_focus_minutes: int = Field(gt=0)
    transition_buffer_minutes: int = Field(ge=0, description=_BUFFER)
    weekend_work_allowed: bool = True
    max_weekend_minutes_per_day: int | None = None
    day_start: ClockTime = "08:00"
    bedtime: ClockTime = "00:00"
    session_hints: tuple[SessionHint, ...] = ()

    @model_validator(mode="after")
    def _check_bounds(self) -> Self:
        if not (
            self.default_min_block_minutes
            <= self.default_preferred_block_minutes
            <= self.default_max_block_minutes
        ):
            raise ValueError("Doctrine requires default min <= preferred <= max block minutes")
        _require_waking_day(self.day_start, self.bedtime)
        return self


class UnavailableHours(_Frozen):
    """Hours that recur each week, such as work, when nothing may be scheduled.

    An ``end`` of ``00:00`` means midnight at the end of the day.
    """

    days: tuple[Weekday, ...] = Field(min_length=1)
    start: ClockTime
    end: ClockTime
    label: str | None = None

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.end != "00:00" and self.start >= self.end:
            raise ValueError("start must be before end")
        return self


class PolicyOverrides(_Frozen):
    """Sparse overrides applied on top of the doctrine projection.

    Every field is optional. Lists replace the doctrine value wholesale
    (no element-level deep merge).
    """

    day_start: ClockTime | None = None
    bedtime: ClockTime | None = None
    min_break_minutes: int | None = Field(default=None, ge=0, description=_BREAK)
    max_consecutive_focus_minutes: int | None = Field(default=None, gt=0)
    transition_buffer_minutes: int | None = Field(default=None, ge=0, description=_BUFFER)
    weekend_work_allowed: bool | None = None
    max_weekend_minutes_per_day: int | None = None
    unavailable: tuple[UnavailableHours, ...] | None = None
    session_hints: tuple[SessionHint, ...] | None = None
    weekly_targets: tuple[WeeklyTarget, ...] | None = None
    custom_notes: str | None = None


class Policy(_Frozen):
    """The fully-resolved policy used to plan and validate.

    Always tied to a specific timezone, so two agents in different zones
    can't accidentally share one.
    """

    timezone: str
    doctrine: DoctrineName
    day_start: ClockTime
    bedtime: ClockTime
    min_break_minutes: int = Field(ge=0, description=_BREAK)
    max_consecutive_focus_minutes: int = Field(gt=0)
    transition_buffer_minutes: int = Field(ge=0, description=_BUFFER)
    weekend_work_allowed: bool
    max_weekend_minutes_per_day: int | None
    unavailable: tuple[UnavailableHours, ...] = ()
    weekly_targets: tuple[WeeklyTarget, ...] = ()
    session_hints: tuple[SessionHint, ...] = ()
    custom_notes: str | None = None
    range: TimeRange | None = None

    @model_validator(mode="after")
    def _check_waking_day(self) -> Self:
        _require_waking_day(self.day_start, self.bedtime)
        return self


# ---------------------------------------------------------------------------
# Discovery / describe outputs
# ---------------------------------------------------------------------------


class DoctrineSummary(_Frozen):
    name: DoctrineName
    description: str
    one_liner: str


class PolicySummary(_Frozen):
    headline: str
    bullets: tuple[str, ...]
    doctrine: DoctrineName
    timezone: str
    raw: Policy


# ---------------------------------------------------------------------------
# Availability / placement
# ---------------------------------------------------------------------------


class AvailabilityWindow(_Frozen):
    """A free interval annotated with information the agent needs to
    decide what to put there."""

    id: str
    start: datetime
    end: datetime
    duration_minutes: int = Field(gt=0)
    weekday: Weekday
    is_weekend: bool
    time_of_day: TimeOfDay
    crosses_time_of_day: tuple[TimeOfDay, ...] = ()
    preceded_by_busy: bool = False
    succeeded_by_busy: bool = False
    fits_min_block_for: tuple[str, ...] = ()
    suggested_split_minutes: int | None = None

    @field_validator("start", "end")
    @classmethod
    def _tz_required(cls, value: datetime) -> datetime:
        return _require_tzaware(value)


class PlacementReason(_Frozen):
    """A structured explanation contributing to a ``RankedSlot``'s score."""

    code: Literal[
        "matches_preferred_time_of_day",
        "matches_preferred_weekday",
        "fits_preferred_block_size",
        "preserves_min_break",
        "before_deadline",
        "low_fragmentation",
        "deprioritized_due_to_misfit",
    ]
    detail: str
    weight: float = Field(ge=-1.0, le=1.0)


class RankedSlot(_Frozen):
    """A candidate placement for a single task."""

    start: datetime
    end: datetime
    duration_minutes: int = Field(gt=0)
    score: float = Field(ge=0.0, le=1.0)
    reasons: tuple[PlacementReason, ...] = ()
    window_id: str

    @field_validator("start", "end")
    @classmethod
    def _tz_required(cls, value: datetime) -> datetime:
        return _require_tzaware(value)


# ---------------------------------------------------------------------------
# InfeasibilityReason variants (discriminated union on ``code``)
# ---------------------------------------------------------------------------


class InsufficientTotalTime(_Frozen):
    code: Literal["insufficient_total_time"] = "insufficient_total_time"
    requested_minutes: int = Field(ge=0)
    break_minutes: int = Field(ge=0)
    available_minutes: int = Field(ge=0)
    suggested_fix: str


class TaskCannotFit(_Frozen):
    code: Literal["task_cannot_fit"] = "task_cannot_fit"
    task_id: str
    suggested_fix: str


class DeadlineUnreachable(_Frozen):
    code: Literal["deadline_unreachable"] = "deadline_unreachable"
    task_id: str
    deadline: datetime
    last_fitting_window_end: datetime | None
    suggested_fix: str

    @field_validator("deadline", "last_fitting_window_end")
    @classmethod
    def _tz_required(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _require_tzaware(value)


class MinBlockNeverFits(_Frozen):
    code: Literal["min_block_never_fits"] = "min_block_never_fits"
    task_id: str
    min_block_minutes: int = Field(gt=0)
    largest_window_minutes: int = Field(ge=0)
    suggested_fix: str


class OverWeeklyTarget(_Frozen):
    code: Literal["over_weekly_target"] = "over_weekly_target"
    category: str
    target_minutes: int = Field(ge=0)
    requested_minutes: int = Field(ge=0)
    suggested_fix: str


InfeasibilityReason = Annotated[
    InsufficientTotalTime
    | TaskCannotFit
    | DeadlineUnreachable
    | MinBlockNeverFits
    | OverWeeklyTarget,
    Field(discriminator="code"),
]


# ---------------------------------------------------------------------------
# ValidationIssue variants (discriminated union on ``code``)
# ---------------------------------------------------------------------------


class _ValidationIssueBase(_Frozen):
    severity: Severity
    details: str
    suggested_fix: str


class OverlapIssue(_ValidationIssueBase):
    code: Literal["overlap"] = "overlap"
    block_id: str
    other_block_id: str


class BusyConflictIssue(_ValidationIssueBase):
    code: Literal["busy_conflict"] = "busy_conflict"
    block_id: str
    busy_start: datetime
    busy_end: datetime

    @field_validator("busy_start", "busy_end")
    @classmethod
    def _tz_required(cls, value: datetime) -> datetime:
        return _require_tzaware(value)


class UnavailableConflictIssue(_ValidationIssueBase):
    code: Literal["unavailable_conflict"] = "unavailable_conflict"
    block_id: str
    unavailable_start: datetime
    unavailable_end: datetime
    label: str | None = None

    @field_validator("unavailable_start", "unavailable_end")
    @classmethod
    def _tz_required(cls, value: datetime) -> datetime:
        return _require_tzaware(value)


class BedtimeViolationIssue(_ValidationIssueBase):
    code: Literal["bedtime_violation"] = "bedtime_violation"
    block_id: str
    bedtime: str


class BeforeDayStartIssue(_ValidationIssueBase):
    code: Literal["before_day_start"] = "before_day_start"
    block_id: str
    day_start: str


class ShortBreakIssue(_ValidationIssueBase):
    code: Literal["short_break"] = "short_break"
    block_id: str
    other_block_id: str
    actual_minutes: int = Field(ge=0)
    required_minutes: int = Field(ge=0)


class OversizedBlockIssue(_ValidationIssueBase):
    code: Literal["oversized_block"] = "oversized_block"
    block_id: str
    actual_minutes: int = Field(gt=0)
    max_minutes: int = Field(gt=0)


class WeekendCapIssue(_ValidationIssueBase):
    code: Literal["weekend_cap"] = "weekend_cap"
    weekday: Weekday
    actual_minutes: int = Field(ge=0)
    cap_minutes: int = Field(ge=0)


class SameDayIssue(_ValidationIssueBase):
    code: Literal["same_day"] = "same_day"
    task_id: str
    block_id: str
    other_block_id: str


class WeeklyTargetExceededIssue(_ValidationIssueBase):
    code: Literal["weekly_target_exceeded"] = "weekly_target_exceeded"
    category: str
    actual_minutes: int = Field(ge=0)
    target_minutes: int = Field(ge=0)


class UnknownCategoryIssue(_ValidationIssueBase):
    code: Literal["unknown_category"] = "unknown_category"
    block_id: str
    category: str


class TaskUncoveredIssue(_ValidationIssueBase):
    code: Literal["task_uncovered"] = "task_uncovered"
    task_id: str
    scheduled_minutes: int = Field(ge=0)
    requested_minutes: int = Field(ge=0)


class DeadlineMissedIssue(_ValidationIssueBase):
    code: Literal["deadline_missed"] = "deadline_missed"
    task_id: str
    block_id: str
    deadline: datetime

    @field_validator("deadline")
    @classmethod
    def _tz_required(cls, value: datetime) -> datetime:
        return _require_tzaware(value)


class PrereqViolationIssue(_ValidationIssueBase):
    code: Literal["prereq_violation"] = "prereq_violation"
    task_id: str
    block_id: str
    prereq_task_id: str
    reason: Literal["prereq_unscheduled", "prereq_after_block"]


ValidationIssue = Annotated[
    OverlapIssue
    | BusyConflictIssue
    | UnavailableConflictIssue
    | BedtimeViolationIssue
    | BeforeDayStartIssue
    | ShortBreakIssue
    | OversizedBlockIssue
    | WeekendCapIssue
    | WeeklyTargetExceededIssue
    | UnknownCategoryIssue
    | TaskUncoveredIssue
    | DeadlineMissedIssue
    | SameDayIssue
    | PrereqViolationIssue,
    Field(discriminator="code"),
]


# ---------------------------------------------------------------------------
# Feasibility / coverage
# ---------------------------------------------------------------------------


class TaskFeasibility(_Frozen):
    task_id: str
    requested_minutes: int = Field(ge=0)
    fitting_window_count: int = Field(ge=0)
    feasible: bool


class FeasibilityReport(_Frozen):
    """Up-front go/no-go report on whether the task list fits in the
    available time."""

    requested_minutes: int = Field(ge=0)
    break_minutes: int = Field(ge=0)
    available_minutes: int = Field(ge=0)
    gap_minutes: int  # requested + break - available; negative if there's room to spare
    feasible: bool
    per_task: tuple[TaskFeasibility, ...] = ()
    reasons: tuple[InfeasibilityReason, ...] = ()


class ScheduleContext(_Frozen):
    """Everything an agent needs before placing blocks, from one call."""

    policy: Policy
    tasks: tuple[Task, ...]
    availability: tuple[AvailabilityWindow, ...]
    feasibility: FeasibilityReport


class TaskCoverage(_Frozen):
    task_id: str
    scheduled_minutes: int = Field(ge=0)
    requested_minutes: int = Field(ge=0)
    fully_covered: bool


# ---------------------------------------------------------------------------
# Check / validation results
# ---------------------------------------------------------------------------


class CheckResult(_Frozen):
    """Per-block pre-flight result returned by ``check_block``."""

    ok: bool
    candidate: ScheduleBlock
    issues: tuple[ValidationIssue, ...] = ()
    suggested_alternatives: tuple[RankedSlot, ...] = ()


class ValidationResult(_Frozen):
    """Full-plan validation result returned by ``validate_plan``.

    ``valid`` is true iff there are no error-severity issues. Severity is
    encoded on each issue, so the agent can decide what to act on.
    """

    valid: bool
    issues: tuple[ValidationIssue, ...] = ()
    coverage: tuple[TaskCoverage, ...] = ()


# ---------------------------------------------------------------------------
# Planning results
# ---------------------------------------------------------------------------


class UnplacedTask(_Frozen):
    """A task the planner could not fully place, and why."""

    task_id: str
    reason: UnplacedReason
    scheduled_minutes: int = Field(ge=0)
    requested_minutes: int = Field(ge=0)
    suggested_fix: str


class ScheduleChanges(_Frozen):
    """What to do to the calendar: create ``added``, update ``moved`` in place
    to its new times, delete ``removed``, and leave ``kept`` alone. A moved
    block keeps the id it had."""

    kept: tuple[str, ...] = ()
    moved: tuple[ScheduleBlock, ...] = ()
    removed: tuple[str, ...] = ()
    added: tuple[ScheduleBlock, ...] = ()


class ScheduleResult(_Frozen):
    """What ``plan_schedule`` decided: the calendar changes, what didn't fit,
    and the validation of the plan those changes produce."""

    changes: ScheduleChanges
    unplaced: tuple[UnplacedTask, ...] = ()
    feasibility: FeasibilityReport
    validation: ValidationResult
