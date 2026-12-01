"""MCP server exposing OpenSchedule primitives as tools.

Each tool is a thin wrapper that calls into ``openschedule.core``. There
is no logic here; adding a primitive means adding a function decorated
with ``@app.tool()`` whose body is one or two lines.
"""

from __future__ import annotations

from collections.abc import Sequence

from mcp.server.fastmcp import FastMCP

from openschedule import core
from openschedule.core.types import (
    AvailabilityWindow,
    BusyWindow,
    CheckResult,
    Doctrine,
    DoctrineName,
    DoctrineSummary,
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

INSTRUCTIONS = """\
Deterministic scheduling. Every tool is pure: no I/O, no clock reads. Switch
on the `code` or `reason` field of results; never parse strings.

1. plan_schedule with the user's tasks, busy windows from their calendar, the
   planning range, their timezone, and a doctrine. Write plan.blocks to the
   calendar. Relay each unplaced task's suggested_fix and let the user decide.
2. To revise, call plan_schedule again with the updated tasks and calendar,
   passing blocks that already happened or the user pinned as fixed_blocks.
3. validate_plan checks a plan edited by hand.

prepare_schedule, suggest_placements, and check_block give block-by-block
control when a plan needs hand-tuning.
"""


def build_server(*, host: str = "127.0.0.1", stateless: bool = False) -> FastMCP[None]:
    """Construct the FastMCP app with every primitive registered.

    ``host`` is the HTTP bind; loopback enables DNS-rebinding protection.
    ``stateless`` serves each HTTP request independently with a JSON body,
    which suits serverless hosts.
    """
    app: FastMCP[None] = FastMCP(
        name="openschedule",
        instructions=INSTRUCTIONS,
        host=host,
        stateless_http=stateless,
        json_response=stateless,
    )

    @app.tool()
    def list_doctrines() -> tuple[DoctrineSummary, ...]:
        """List the available scheduling doctrines."""
        return core.list_doctrines()

    @app.tool()
    def describe_doctrine(name: DoctrineName) -> Doctrine:
        """Return the full Doctrine record for ``name``."""
        return core.describe_doctrine(name)

    @app.tool()
    def derive_weekly_targets(tasks: Sequence[Task]) -> tuple[WeeklyTarget, ...]:
        """Roll up per-task minute requests into per-category weekly targets."""
        return core.derive_weekly_targets(tasks)

    @app.tool()
    def derive_policy(
        timezone: str,
        doctrine: DoctrineName = "default",
        overrides: PolicyOverrides | None = None,
        range: TimeRange | None = None,
    ) -> Policy:
        """Project a doctrine plus optional sparse overrides into a Policy."""
        return core.derive_policy(
            timezone=timezone, doctrine=doctrine, overrides=overrides, range=range
        )

    @app.tool()
    def apply_session_hints(
        tasks: Sequence[Task],
        doctrine: DoctrineName = "default",
    ) -> tuple[Task, ...]:
        """Fill in min/max/preferred block fields from doctrine defaults."""
        return core.apply_session_hints(tasks, doctrine=doctrine)

    @app.tool()
    def compute_availability_windows(
        busy: Sequence[BusyWindow],
        range: TimeRange,
        policy: Policy,
    ) -> tuple[AvailabilityWindow, ...]:
        """Return annotated free intervals inside ``range``."""
        return core.compute_availability_windows(busy, range, policy)

    @app.tool()
    def feasibility_report(
        tasks: Sequence[Task],
        availability: Sequence[AvailabilityWindow],
        policy: Policy,
    ) -> FeasibilityReport:
        """Up-front go/no-go report on whether tasks fit in availability."""
        return core.feasibility_report(tasks, availability, policy)

    @app.tool()
    def plan_schedule(
        tasks: Sequence[Task],
        busy: Sequence[BusyWindow],
        range: TimeRange,
        timezone: str,
        doctrine: DoctrineName = "default",
        overrides: PolicyOverrides | None = None,
        fixed_blocks: Sequence[ScheduleBlock] = (),
    ) -> ScheduleResult:
        """Place every task into a complete, validated plan. Returns the plan,
        tasks that didn't fit with a reason and suggested fix, the
        feasibility report, and validation. Pass blocks that already
        happened or are pinned as fixed_blocks."""
        return core.plan_schedule(
            tasks,
            busy,
            range,
            timezone,
            doctrine=doctrine,
            overrides=overrides,
            fixed_blocks=fixed_blocks,
        )

    @app.tool()
    def prepare_schedule(
        tasks: Sequence[Task],
        busy: Sequence[BusyWindow],
        range: TimeRange,
        timezone: str,
        doctrine: DoctrineName = "default",
        overrides: PolicyOverrides | None = None,
    ) -> ScheduleContext:
        """Derive policy, apply session hints, compute availability, and
        report feasibility in one call."""
        return core.prepare_schedule(
            tasks, busy, range, timezone, doctrine=doctrine, overrides=overrides
        )

    @app.tool()
    def suggest_placements(
        task: Task,
        availability: Sequence[AvailabilityWindow],
        policy: Policy,
        current_plan: Plan | None = None,
        limit: int = 10,
    ) -> tuple[RankedSlot, ...]:
        """Rank candidate slots for a single task."""
        return core.suggest_placements(
            task, availability, policy, current_plan=current_plan, limit=limit
        )

    @app.tool()
    def check_block(
        candidate: ScheduleBlock,
        current_plan: Plan,
        busy: Sequence[BusyWindow],
        policy: Policy,
        tasks: Sequence[Task] = (),
        availability: Sequence[AvailabilityWindow] = (),
    ) -> CheckResult:
        """Pre-flight check for a single candidate block."""
        return core.check_block(
            candidate=candidate,
            current_plan=current_plan,
            busy=busy,
            policy=policy,
            tasks=tasks,
            availability=availability,
        )

    @app.tool()
    def validate_plan(
        plan: Plan,
        busy: Sequence[BusyWindow],
        policy: Policy,
        tasks: Sequence[Task],
    ) -> ValidationResult:
        """Validate a draft plan and return structured issues + coverage."""
        return core.validate_plan(plan, busy, policy, tasks)

    @app.tool()
    def describe_policy(policy: Policy) -> PolicySummary:
        """Return a structured human-readable summary of a Policy."""
        return core.describe_policy(policy)

    return app
