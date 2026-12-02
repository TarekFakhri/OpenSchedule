"""MCP server: the agent-facing surface of OpenSchedule.

Agents get two tools, plan and validate, because every round trip costs
them tokens and latency. The finer-grained primitives stay available from
Python, REST, and the CLI.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from mcp.server.mcpserver import MCPServer

from openschedule import __version__, core
from openschedule.core.types import (
    BusyWindow,
    DoctrineName,
    Plan,
    PolicyOverrides,
    ScheduleBlock,
    ScheduleResult,
    Task,
    TimeRange,
    ValidationResult,
)

INSTRUCTIONS = "\n".join(
    (
        "Deterministic scheduling: no I/O, no clock reads. Switch on the `code` or `reason` "
        "field of results; never parse strings.",
        "",
        "1. Call plan_schedule with the user's tasks, the busy windows on their calendar, the "
        "planning range, their timezone, now, and a doctrine. Pass an earlier plan's blocks as "
        "movable_blocks and blocks that must stay as fixed_blocks.",
        "2. To fit something new into an existing plan, call plan_schedule again with the plan "
        "as movable_blocks. Blocks that still fit are kept, so only what has to move moves.",
        "3. Apply the result to the calendar: create changes.added, update each changes.moved "
        "event to its new times, delete changes.removed.",
        "4. When not everything fits, lower-priority tasks are left out first. Relay each "
        "unplaced task's suggested_fix and let the user decide.",
        "5. validate_plan checks a plan edited by hand. Pass it the same timezone, doctrine, and "
        "overrides as plan_schedule.",
    )
)

_PLAN_DESCRIPTION = (
    "Place every task and return the plan, the calendar changes, what didn't fit, and its "
    "validation. Doctrines:\n"
    + "\n".join(f"- {d.name}: {d.one_liner}" for d in core.list_doctrines())
)


def build_server() -> MCPServer[None]:
    """Construct the MCP server with the agent-facing tools registered."""
    app: MCPServer[None] = MCPServer(
        name="openschedule", instructions=INSTRUCTIONS, version=__version__
    )

    @app.tool(description=_PLAN_DESCRIPTION)
    def plan_schedule(
        tasks: Sequence[Task],
        busy: Sequence[BusyWindow],
        range: TimeRange,
        timezone: str,
        now: datetime | None = None,
        doctrine: DoctrineName = "default",
        overrides: PolicyOverrides | None = None,
        fixed_blocks: Sequence[ScheduleBlock] = (),
        movable_blocks: Sequence[ScheduleBlock] = (),
    ) -> ScheduleResult:
        return core.plan_schedule(
            tasks,
            busy,
            range,
            timezone,
            doctrine=doctrine,
            overrides=overrides,
            fixed_blocks=fixed_blocks,
            movable_blocks=movable_blocks,
            now=now,
        )

    @app.tool()
    def validate_plan(
        plan: Plan,
        tasks: Sequence[Task],
        busy: Sequence[BusyWindow],
        timezone: str,
        doctrine: DoctrineName = "default",
        overrides: PolicyOverrides | None = None,
    ) -> ValidationResult:
        """Check a plan against the calendar and policy, returning every problem as an issue."""
        return core.validate_plan(plan, tasks, busy, timezone, doctrine, overrides)

    return app
