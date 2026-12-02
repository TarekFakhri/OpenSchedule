"""Vercel entrypoint. Vercel resolves modules from the repo root, so this
re-exports the installed package's hosted app."""

from openschedule.mcp.hosted import app

__all__ = ["app"]
