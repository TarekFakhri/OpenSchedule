"""Streamable HTTP app for the MCP server, served at ``/mcp``."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.responses import JSONResponse

from openschedule.asgi import BearerAuthMiddleware
from openschedule.mcp.server import build_server

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.types import ASGIApp

HEALTH_PATH = "/healthz"


async def _healthz(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def build_http_app(*, host: str = "127.0.0.1", api_key: str | None = None) -> ASGIApp:
    """Build the stateless MCP app, gated by ``api_key`` when one is given.

    A loopback ``host`` turns on DNS-rebinding protection.
    """
    server = build_server()
    server.custom_route(HEALTH_PATH, methods=["GET"])(_healthz)
    app = server.streamable_http_app(host=host, stateless_http=True, json_response=True)
    if api_key is None:
        return app
    return BearerAuthMiddleware(app, api_key, public_paths=frozenset({HEALTH_PATH}))
