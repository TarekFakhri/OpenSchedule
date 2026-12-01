"""Entry point for ``python -m openschedule.mcp`` and ``openschedule-mcp``."""

from __future__ import annotations

import argparse
import os
from typing import TYPE_CHECKING

import uvicorn

from openschedule.asgi import API_KEY_ENV, InsecureBindError, ensure_safe_bind
from openschedule.mcp.http import build_http_app
from openschedule.mcp.server import build_server

if TYPE_CHECKING:
    from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="openschedule-mcp",
        description=f"Serve OpenSchedule over MCP. Set {API_KEY_ENV} to require a bearer token.",
    )
    parser.add_argument("--transport", choices=("stdio", "http"), default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    if args.transport == "stdio":
        build_server().run("stdio")
        return

    api_key = os.environ.get(API_KEY_ENV) or None
    try:
        ensure_safe_bind(args.host, api_key)
    except InsecureBindError as exc:
        parser.error(str(exc))
    uvicorn.run(build_http_app(host=args.host, api_key=api_key), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
