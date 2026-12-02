"""Tests guarding the MCP JSON Schema contract.

The highest-risk part of the transport is whether discriminated unions
(``ValidationIssue``, ``InfeasibilityReason``) survive JSON Schema
generation cleanly. If pydantic or the MCP SDK regress here, agents won't be
able to switch on ``code`` reliably.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from openschedule.mcp.server import build_server

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer


@pytest.fixture
def server() -> MCPServer[None]:
    return build_server()


async def test_validate_plan_output_schema_preserves_issue_discriminator(
    server: MCPServer[None],
) -> None:
    tools = {tool.name: tool for tool in await server.list_tools()}
    schema = tools["validate_plan"].output_schema
    assert schema is not None
    # The issues array should be a discriminated union; find it in $defs
    # and assert there's a ValidationIssue-style schema with discriminator.
    defs = schema.get("$defs", {})
    issue_codes = {
        prop.get("default")
        for name, definition in defs.items()
        if name.endswith("Issue")
        for prop_name, prop in definition.get("properties", {}).items()
        if prop_name == "code"
    }
    assert {
        "overlap",
        "busy_conflict",
        "unavailable_conflict",
        "bedtime_violation",
        "before_day_start",
        "short_break",
        "oversized_block",
        "weekend_cap",
        "weekly_target_exceeded",
        "unknown_category",
        "task_uncovered",
        "deadline_missed",
    }.issubset(issue_codes)


async def test_feasibility_output_schema_preserves_reason_discriminator(
    server: MCPServer[None],
) -> None:
    tools = {tool.name: tool for tool in await server.list_tools()}
    schema = tools["plan_schedule"].output_schema
    assert schema is not None
    defs = schema.get("$defs", {})
    reason_codes: set[str] = set()
    reason_prefixes = (
        "Insufficient",
        "TaskCannot",
        "DeadlineUnreachable",
        "MinBlock",
        "OverWeekly",
    )
    for name, definition in defs.items():
        if not any(prefix in name for prefix in reason_prefixes):
            continue
        for prop_name, prop in definition.get("properties", {}).items():
            if prop_name == "code":
                value = prop.get("default")
                if value is not None:
                    reason_codes.add(value)
    assert {
        "insufficient_total_time",
        "task_cannot_fit",
        "deadline_unreachable",
        "min_block_never_fits",
        "over_weekly_target",
    }.issubset(reason_codes)


async def test_every_tool_advertises_an_input_schema(
    server: MCPServer[None],
) -> None:
    for tool in await server.list_tools():
        assert tool.input_schema is not None, tool.name
        assert tool.input_schema.get("type") == "object", tool.name
