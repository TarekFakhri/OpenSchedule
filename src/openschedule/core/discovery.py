"""Doctrine discovery primitives.

These are read-only views over the doctrine registry. The agent uses
them to enumerate options before deciding which doctrine to apply.
"""

from __future__ import annotations

from openschedule.core.doctrines import DOCTRINES, get_doctrine
from openschedule.core.types import Doctrine, DoctrineName, DoctrineSummary


def list_doctrines() -> tuple[DoctrineSummary, ...]:
    """Return a summary for every registered doctrine.

    The order matches insertion order in :mod:`openschedule.core.doctrines`,
    which puts ``default`` first.
    """
    return tuple(_summarize(doctrine) for doctrine in DOCTRINES.values())


def describe_doctrine(name: DoctrineName | str) -> Doctrine:
    """Return the full ``Doctrine`` for ``name``.

    Raises ``UnknownDoctrineError`` if no doctrine with that name exists.
    """
    return get_doctrine(name)


def _summarize(doctrine: Doctrine) -> DoctrineSummary:
    one_liner = doctrine.description.split(". ", 1)[0].rstrip(".")
    return DoctrineSummary(
        name=doctrine.name,
        description=doctrine.description,
        one_liner=one_liner,
    )
