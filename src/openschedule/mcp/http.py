"""Streamable HTTP app for the MCP server, served at ``/mcp``."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.responses import JSONResponse, PlainTextResponse

from openschedule.asgi import BearerAuthMiddleware
from openschedule.mcp.server import build_server

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.types import ASGIApp, Receive, Scope, Send

HEALTH_PATH = "/healthz"
MCP_PATH = "/mcp"


async def _healthz(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def _without_event_stream(app: ASGIApp) -> ASGIApp:
    """Answer GET on the MCP path with 405, as the spec allows for servers that never
    push messages. The SDK would hold the stream open until the client gave up."""

    async def wrapped(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] == "GET" and scope["path"] == MCP_PATH:
            response = PlainTextResponse("Method Not Allowed", 405, headers={"Allow": "POST"})
            await response(scope, receive, send)
            return
        await app(scope, receive, send)

    return wrapped


def build_http_app(*, host: str = "127.0.0.1", api_key: str | None = None) -> ASGIApp:
    """Build the stateless MCP app, gated by ``api_key`` when one is given.

    A loopback ``host`` turns on DNS-rebinding protection.
    """
    server = build_server()
    server.custom_route(HEALTH_PATH, methods=["GET"])(_healthz)
    app = _without_event_stream(
        server.streamable_http_app(
            streamable_http_path=MCP_PATH, host=host, stateless_http=True, json_response=True
        )
    )
    if api_key is None:
        return app
    return BearerAuthMiddleware(app, api_key, public_paths=frozenset({HEALTH_PATH}))
