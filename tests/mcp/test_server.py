"""Contract tests for the MCP server.

Each tool is invoked through the MCP server in-process and the result
is asserted equal (after JSON round-trip) to the equivalent direct
``openschedule.core`` call. This catches drift between the transport
layer and the primitive layer.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import pytest
from mcp.types import CallToolResult

from openschedule import core
from openschedule.core.types import (
    BusyWindow,
    Plan,
    ScheduleBlock,
    Task,
    TimeRange,
)
from openschedule.mcp.server import INSTRUCTIONS, build_server

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

NYC = ZoneInfo("America/New_York")


def _at(year: int, month: int, day: int, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=NYC)


WEEK = TimeRange(start=_at(2026, 5, 25), end=_at(2026, 6, 1))
POLICY = core.derive_policy(timezone="America/New_York")


@pytest.fixture
def server() -> MCPServer[None]:
    return build_server()


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


async def test_exposes_only_the_agent_facing_tools(server: MCPServer[None]) -> None:
    assert {tool.name for tool in await server.list_tools()} == {"plan_schedule", "validate_plan"}


async def test_plan_description_lists_every_doctrine(server: MCPServer[None]) -> None:
    tools = {tool.name: tool for tool in await server.list_tools()}
    description = tools["plan_schedule"].description or ""
    assert all(f"- {d.name}:" in description for d in core.list_doctrines())


async def test_each_tool_has_input_and_output_schema(server: MCPServer[None]) -> None:
    tools = await server.list_tools()
    for tool in tools:
        assert tool.input_schema, f"{tool.name} missing input schema"
        assert tool.output_schema, f"{tool.name} missing output schema"


# ---------------------------------------------------------------------------
# Tool calls: results must equal the direct core call.
# ---------------------------------------------------------------------------


async def _call(server: MCPServer[None], name: str, args: dict[str, Any]) -> Any:
    result = await server.call_tool(name, args)
    assert isinstance(result, CallToolResult)
    return result.structured_content


async def test_plan_schedule_replans_from_now(server: MCPServer[None]) -> None:
    tasks = [Task(id="t1", title="x", estimated_minutes=60)]
    earlier = ScheduleBlock(
        id="t1-1", title="x", task_id="t1", start=_at(2026, 5, 27, 9), end=_at(2026, 5, 27, 10)
    )
    args = {
        "tasks": [t.model_dump(mode="json") for t in tasks],
        "busy": [],
        "range": WEEK.model_dump(mode="json"),
        "timezone": "America/New_York",
        "now": _at(2026, 5, 26, 12).isoformat(),
        "movable_blocks": [earlier.model_dump(mode="json")],
    }
    via_mcp = await _call(server, "plan_schedule", args)
    assert via_mcp["changes"] == {"kept": ["t1-1"], "moved": [], "removed": [], "added": []}


async def test_plan_schedule_matches_core(server: MCPServer[None]) -> None:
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


async def test_validate_plan_round_trips_discriminated_union(server: MCPServer[None]) -> None:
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
        "tasks": [],
        "busy": [],
        "timezone": "America/New_York",
    }
    via_mcp = await _call(server, "validate_plan", args)
    assert via_mcp["valid"] is False
    codes = {issue["code"] for issue in via_mcp["issues"]}
    assert "overlap" in codes


async def test_tool_descriptions_have_no_stray_indentation(server: MCPServer[None]) -> None:
    for tool in await server.list_tools():
        assert "\n " not in (tool.description or ""), tool.name


def test_instructions_keep_each_item_on_one_line() -> None:
    assert not any(line.startswith(" ") for line in INSTRUCTIONS.splitlines())


async def test_schema_descriptions_are_unwrapped(server: MCPServer[None]) -> None:
    descriptions: list[str] = []

    def collect(node: object) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("description"), str):
                descriptions.append(node["description"])
            for value in node.values():
                collect(value)
        elif isinstance(node, list):
            for value in node:
                collect(value)

    for tool in await server.list_tools():
        collect(tool.input_schema)
        collect(tool.output_schema)
    wrapped = [d for d in descriptions if "\n" in d.replace("\n\n", "")]
    assert descriptions
    assert wrapped == []


async def test_calls_log_counts_but_no_personal_data(
    server: MCPServer[None], caplog: pytest.LogCaptureFixture
) -> None:
    tasks = [Task(id="dentist-prep", title="Call Dr. Rivera", estimated_minutes=60)]
    busy = [BusyWindow(start=_at(2026, 5, 25, 9), end=_at(2026, 5, 25, 10), title="1:1 with Sam")]
    args = {
        "tasks": [t.model_dump(mode="json") for t in tasks],
        "busy": [b.model_dump(mode="json") for b in busy],
        "range": WEEK.model_dump(mode="json"),
        "timezone": "America/New_York",
    }
    with caplog.at_level(logging.INFO, logger="openschedule.mcp.server"):
        await _call(server, "plan_schedule", args)
    [record] = [r for r in caplog.records if r.name == "openschedule.mcp.server"]
    line = record.getMessage()
    assert line.startswith("plan_schedule doctrine=default tasks=1 busy=1 ")
    assert "added=1" in line
    assert "valid=True" in line
    for private in ("dentist", "Rivera", "Sam", "America/New_York"):
        assert private not in line
