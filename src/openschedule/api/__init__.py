"""OpenSchedule REST API.

Run with ``python -m openschedule.api`` or ``openschedule-api``.
"""

from openschedule.api.app import create_app

__all__ = ["create_app"]
