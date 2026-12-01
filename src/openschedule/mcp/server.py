"""MCP server: the agent-facing surface of OpenSchedule.

Agents get two tools, plan and validate, because every round trip costs
them tokens and latency. The finer-grained primitives stay available from
Python, REST, and the CLI.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from mcp.server.fastmcp import FastMCP

from openschedule import core
from openschedule.core.types import (
    BusyWindow,
    DoctrineName,
    Plan,
    Policy,
    PolicyOverrides,
    ScheduleBlock,
    ScheduleResult,
    Task,
    TimeRange,
    ValidationResult,
)

INSTRUCTIONS = """\
Deterministic scheduling: no I/O, no clock reads. Switch on the `code` or `reason` field of
results; never parse strings.

1. Call plan_schedule with the user's tasks, the busy windows on their calendar, the
   planning range, their timezone, now, and a doctrine. Pass an earlier plan's blocks as
   movable_blocks and blocks that must stay as fixed_blocks.
2. Apply the result to the calendar: delete changes.removed, create changes.added.
3. Relay each unplaced task's suggested_fix and let the user decide.
4. validate_plan checks a plan edited by hand, using the policy plan_schedule returned.
"""

_PLAN_DESCRIPTION = (
    "Place every task and return the plan, the calendar changes, what didn't fit, and its "
    "validation. Doctrines:\n"
    + "\n".join(f"- {d.name}: {d.one_liner}" for d in core.list_doctrines())
)


def build_server(*, host: str = "127.0.0.1", stateless: bool = False) -> FastMCP[None]:
    """Construct the FastMCP app with the agent-facing tools registered.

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
        busy: Sequence[BusyWindow],
        policy: Policy,
        tasks: Sequence[Task],
    ) -> ValidationResult:
        """Check a plan against the calendar and policy. Never raises; every problem is a
        structured issue with a code, severity, and suggested fix."""
        return core.validate_plan(plan, busy, policy, tasks)

    return app
