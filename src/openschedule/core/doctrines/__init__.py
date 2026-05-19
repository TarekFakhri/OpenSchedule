"""The doctrine registry.

Each doctrine is a frozen ``Doctrine`` constant exported from its own
module. Doctrines are immutable and registered here. Adding a doctrine is
a new file plus one line below.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from openschedule.core.doctrines import buffered, deep_work, default, pomodoro, ultradian
from openschedule.core.errors import UnknownDoctrineError

if TYPE_CHECKING:
    from openschedule.core.types import Doctrine, DoctrineName

DOCTRINES: dict[DoctrineName, Doctrine] = {
    default.DOCTRINE.name: default.DOCTRINE,
    pomodoro.DOCTRINE.name: pomodoro.DOCTRINE,
    ultradian.DOCTRINE.name: ultradian.DOCTRINE,
    deep_work.DOCTRINE.name: deep_work.DOCTRINE,
    buffered.DOCTRINE.name: buffered.DOCTRINE,
}


def get_doctrine(name: DoctrineName | str) -> Doctrine:
    """Resolve a doctrine by name. Raises ``UnknownDoctrineError`` if absent."""
    try:
        return DOCTRINES[name]  # type: ignore[index]
    except KeyError as exc:
        raise UnknownDoctrineError(str(name)) from exc


__all__ = ["DOCTRINES", "UnknownDoctrineError", "get_doctrine"]
