"""MCP server: the agent-facing surface of OpenSchedule.

Agents get two tools, plan and validate, because every round trip costs
them tokens and latency. The building blocks behind them stay in Python.

Each call logs one line of counts and codes. Arguments are never logged,
since task titles and calendar events are personal and often name other
people.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from datetime import datetime
from time import perf_counter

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

logger = logging.getLogger(__name__)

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
        started = perf_counter()
        result = core.plan_schedule(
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
        changes = result.changes
        logger.info(
            "plan_schedule doctrine=%s tasks=%d busy=%d fixed=%d movable=%d added=%d moved=%d "
            "removed=%d kept=%d unplaced=%d reasons=%s feasible=%s valid=%s codes=%s ms=%d",
            doctrine,
            len(tasks),
            len(busy),
            len(fixed_blocks),
            len(movable_blocks),
            len(changes.added),
            len(changes.moved),
            len(changes.removed),
            len(changes.kept),
            len(result.unplaced),
            _codes(u.reason for u in result.unplaced),
            result.feasibility.feasible,
            result.validation.valid,
            _codes(i.code for i in result.validation.issues),
            _elapsed_ms(started),
        )
        return result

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
        started = perf_counter()
        result = core.validate_plan(plan, tasks, busy, timezone, doctrine, overrides)
        logger.info(
            "validate_plan doctrine=%s blocks=%d tasks=%d busy=%d valid=%s codes=%s ms=%d",
            doctrine,
            len(plan.blocks),
            len(tasks),
            len(busy),
            result.valid,
            _codes(i.code for i in result.issues),
            _elapsed_ms(started),
        )
        return result

    return app


def _codes(codes: Iterable[str]) -> str:
    return ",".join(sorted(set(codes))) or "-"


def _elapsed_ms(started: float) -> int:
    return round((perf_counter() - started) * 1000)
