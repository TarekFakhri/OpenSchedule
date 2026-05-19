"""Entry point for ``python -m openschedule.api`` and ``openschedule-api``.

Default bind is ``127.0.0.1:8000``. To bind to ``0.0.0.0`` you must set
``OPENSCHEDULE_API_AUTH`` to acknowledge that auth is your problem.
"""

from __future__ import annotations

import os

import uvicorn

from openschedule.api.app import _safe_host


def main() -> None:
    host = os.environ.get("OPENSCHEDULE_API_HOST", "127.0.0.1")
    port = int(os.environ.get("OPENSCHEDULE_API_PORT", "8000"))
    _safe_host(host)
    uvicorn.run("openschedule.api.app:create_app", host=host, port=port, factory=True)


if __name__ == "__main__":
    main()
