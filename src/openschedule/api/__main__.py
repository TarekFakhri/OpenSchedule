"""Entry point for ``python -m openschedule.api`` and ``openschedule-api``."""

from __future__ import annotations

import argparse
import os
from typing import TYPE_CHECKING

import uvicorn

from openschedule.api.app import create_app
from openschedule.asgi import API_KEY_ENV, InsecureBindError, ensure_safe_bind

if TYPE_CHECKING:
    from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="openschedule-api",
        description=f"Serve OpenSchedule over REST. Set {API_KEY_ENV} to require a bearer token.",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    api_key = os.environ.get(API_KEY_ENV) or None
    try:
        ensure_safe_bind(args.host, api_key)
    except InsecureBindError as exc:
        parser.error(str(exc))
    uvicorn.run(create_app(api_key=api_key), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
