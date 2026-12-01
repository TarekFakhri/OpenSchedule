"""Contract tests for the MCP server.

Each tool is invoked through the FastMCP in-process API and the result
is asserted equal (after JSON round-trip) to the equivalent direct
``openschedule.core`` call. This catches drift between the transport
layer and the primitive layer.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import pytest

from openschedule import core
from openschedule.core.types import (
    BusyWindow,
    Plan,
    PolicyOverrides,
    ScheduleBlock,
    Task,
    TimeRange,
)
from openschedule.mcp.server import build_server

if TYPE_CHECKING:
    from mcp.server.fastmcp import FastMCP

NYC = ZoneInfo("America/New_York")


def _at(year: int, month: int, day: int, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=NYC)


WEEK = TimeRange(start=_at(2026, 5, 25), end=_at(2026, 6, 1))
POLICY = core.derive_policy(timezone="America/New_York")


@pytest.fixture
def server() -> FastMCP[None]:
    return build_server()


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


async def test_lists_all_primitive_tools(server: FastMCP[None]) -> None:
    tools = await server.list_tools()
    names = {tool.name for tool in tools}
    assert names == {
        "list_doctrines",
        "describe_doctrine",
        "derive_weekly_targets",
        "derive_policy",
        "apply_session_hints",
        "compute_availability_windows",
        "feasibility_report",
        "plan_schedule",
        "prepare_schedule",
        "suggest_placements",
        "check_block",
        "validate_plan",
        "describe_policy",
    }


async def test_each_tool_has_input_and_output_schema(server: FastMCP[None]) -> None:
    tools = await server.list_tools()
    for tool in tools:
        assert tool.inputSchema, f"{tool.name} missing input schema"
        assert tool.outputSchema, f"{tool.name} missing output schema"


# ---------------------------------------------------------------------------
# Tool calls: results must equal the direct core call.
# ---------------------------------------------------------------------------


async def _call(server: FastMCP[None], name: str, args: dict[str, Any]) -> Any:
    _, structured = await server.call_tool(name, args)
    return structured


async def test_list_doctrines_matches_core(server: FastMCP[None]) -> None:
    via_mcp = await _call(server, "list_doctrines", {})
    via_core = json.loads(json.dumps([d.model_dump() for d in core.list_doctrines()]))
    assert via_mcp["result"] == via_core


async def test_plan_schedule_matches_core(server: FastMCP[None]) -> None:
    tasks = [Task(id="t1", title="x", estimated_minutes=60)]
    args = {
        "tasks": [t.model_dump(mode="json") for t in tasks],
        "busy": [],
        "range": WEEK.model_dump(mode="json"),
        "timezone": "America/New_York",
    }
    via_mcp = await _call(server, "plan_schedule", args)
    via_core = core.plan_schedule(tasks, [], WEEK, "America/New_York")
    assert via_mcp == via_core.model_dump(mode="json")


async def test_prepare_schedule_matches_core(server: FastMCP[None]) -> None:
    tasks = [Task(id="t1", title="x", estimated_minutes=60)]
    args = {
        "tasks": [t.model_dump(mode="json") for t in tasks],
        "busy": [],
        "range": WEEK.model_dump(mode="json"),
        "timezone": "America/New_York",
        "doctrine": "pomodoro",
    }
    via_mcp = await _call(server, "prepare_schedule", args)
    via_core = core.prepare_schedule(tasks, [], WEEK, "America/New_York", doctrine="pomodoro")
    assert via_mcp == via_core.model_dump(mode="json")


async def test_derive_policy_matches_core(server: FastMCP[None]) -> None:
    args = {"timezone": "America/New_York", "doctrine": "deep_work"}
    via_mcp = await _call(server, "derive_policy", args)
    via_core = json.loads(
        core.derive_policy(timezone="America/New_York", doctrine="deep_work").model_dump_json()
    )
    assert via_mcp == via_core


async def test_compute_availability_windows_matches_core(server: FastMCP[None]) -> None:
    busy = [BusyWindow(start=_at(2026, 5, 25, 12), end=_at(2026, 5, 25, 13))]
    args = {
        "busy": [b.model_dump(mode="json") for b in busy],
        "range": WEEK.model_dump(mode="json"),
        "policy": POLICY.model_dump(mode="json"),
    }
    via_mcp = await _call(server, "compute_availability_windows", args)
    via_core_value = core.compute_availability_windows(busy, WEEK, POLICY)
    via_core = json.loads(json.dumps([w.model_dump(mode="json") for w in via_core_value]))
    assert via_mcp["result"] == via_core


async def test_validate_plan_round_trips_discriminated_union(server: FastMCP[None]) -> None:
    blocks = (
        ScheduleBlock(
            id="a",
            title="x",
            start=_at(2026, 5, 25, 9),
            end=_at(2026, 5, 25, 11),
        ),
        ScheduleBlock(
            id="b",
            title="x",
            start=_at(2026, 5, 25, 10),
            end=_at(2026, 5, 25, 12),
        ),
    )
    plan = Plan(range=WEEK, blocks=blocks)
    args = {
        "plan": plan.model_dump(mode="json"),
        "busy": [],
        "policy": POLICY.model_dump(mode="json"),
        "tasks": [],
    }
    via_mcp = await _call(server, "validate_plan", args)
    assert via_mcp["valid"] is False
    codes = {issue["code"] for issue in via_mcp["issues"]}
    assert "overlap" in codes


async def test_describe_doctrine_rejects_unknown_at_validation(server: FastMCP[None]) -> None:
    # The doctrine name is a Literal, so pydantic rejects unknown values
    # before they reach the tool body. This is a stronger guarantee than
    # the runtime UnknownDoctrineError our core raises.
    with pytest.raises(Exception, match="literal_error"):
        await _call(server, "describe_doctrine", {"name": "bogus"})


async def test_apply_session_hints_round_trip(server: FastMCP[None]) -> None:
    task = Task(id="t1", title="Piano warm-up", category="Piano")
    args = {"tasks": [task.model_dump(mode="json")], "doctrine": "pomodoro"}
    via_mcp = await _call(server, "apply_session_hints", args)
    enriched = core.apply_session_hints([task], doctrine="pomodoro")
    via_core = json.loads(json.dumps([t.model_dump(mode="json") for t in enriched]))
    assert via_mcp["result"] == via_core


async def test_derive_weekly_targets_matches_core(server: FastMCP[None]) -> None:
    tasks = [
        Task(id="t1", title="x", category="Piano", desired_total_minutes=120),
    ]
    args = {"tasks": [t.model_dump(mode="json") for t in tasks]}
    via_mcp = await _call(server, "derive_weekly_targets", args)
    via_core = json.loads(
        json.dumps([t.model_dump(mode="json") for t in core.derive_weekly_targets(tasks)])
    )
    assert via_mcp["result"] == via_core


async def test_describe_policy_returns_summary(server: FastMCP[None]) -> None:
    policy = core.derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(custom_notes="ramp up"),
    )
    via_mcp = await _call(server, "describe_policy", {"policy": policy.model_dump(mode="json")})
    assert "ramp up" in str(via_mcp)
