"""OpenSchedule MCP server.

Run with ``python -m openschedule.mcp`` or ``openschedule-mcp``.
"""

from openschedule.mcp.server import build_server

__all__ = ["build_server"]
