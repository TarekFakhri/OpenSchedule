"""Exceptions raised by ``openschedule.core``.

Note: structured *issue* and *infeasibility reason* values are pydantic
models, defined in :mod:`openschedule.core.types` as discriminated unions
on ``code``. Functions return them; they are not exceptions. Switch on
``code``, never parse strings.

This module exists for the small number of operational errors that
should genuinely raise (e.g. an unknown doctrine name).
"""

from __future__ import annotations


class OpenScheduleError(Exception):
    """Base for all OpenSchedule exceptions."""


class UnknownDoctrineError(OpenScheduleError, ValueError):
    """Raised when ``get_doctrine`` is given a name that doesn't resolve."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Unknown doctrine: {name!r}")
        self.name = name
