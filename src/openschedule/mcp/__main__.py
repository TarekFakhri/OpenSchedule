"""Entry point for ``python -m openschedule.mcp`` and the
``openschedule-mcp`` script. Speaks stdio."""

from __future__ import annotations

from openschedule.mcp.server import build_server


def main() -> None:
    build_server().run("stdio")


if __name__ == "__main__":
    main()
