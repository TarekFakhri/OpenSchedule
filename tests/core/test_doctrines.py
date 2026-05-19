"""Tests for the doctrine registry."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from openschedule.core.doctrines import DOCTRINES, get_doctrine
from openschedule.core.errors import UnknownDoctrineError
from openschedule.core.types import Doctrine, DoctrineName

EXPECTED_NAMES: set[DoctrineName] = {"default", "pomodoro", "ultradian", "deep_work", "buffered"}


def test_registry_covers_all_expected_names() -> None:
    assert set(DOCTRINES.keys()) == EXPECTED_NAMES


def test_registry_keys_match_doctrine_names() -> None:
    for name, doctrine in DOCTRINES.items():
        assert name == doctrine.name


def test_get_doctrine_resolves_each() -> None:
    for name in EXPECTED_NAMES:
        assert get_doctrine(name).name == name


def test_get_doctrine_raises_on_unknown() -> None:
    with pytest.raises(UnknownDoctrineError, match="bogus"):
        get_doctrine("bogus")


@pytest.mark.parametrize("name", sorted(EXPECTED_NAMES))
def test_doctrine_invariants(name: DoctrineName) -> None:
    doctrine = get_doctrine(name)
    assert doctrine.default_min_block_minutes <= doctrine.default_preferred_block_minutes
    assert doctrine.default_preferred_block_minutes <= doctrine.default_max_block_minutes
    assert doctrine.min_break_minutes >= 0
    assert doctrine.transition_buffer_minutes >= 0
    assert doctrine.max_consecutive_focus_minutes > 0
    assert doctrine.description.strip()


def test_doctrines_are_frozen() -> None:
    doctrine = get_doctrine("default")
    with pytest.raises(ValidationError):
        doctrine.min_break_minutes = 999  # type: ignore[misc]


def test_doctrines_are_hashable() -> None:
    assert {get_doctrine("default"), get_doctrine("default")} == {get_doctrine("default")}


def test_doctrine_requires_min_le_max() -> None:
    with pytest.raises(ValidationError):
        Doctrine(
            name="default",
            description="x",
            default_min_block_minutes=120,
            default_max_block_minutes=60,
            default_preferred_block_minutes=90,
            min_break_minutes=0,
            max_consecutive_focus_minutes=120,
            transition_buffer_minutes=0,
        )


def test_deep_work_disallows_weekends() -> None:
    deep = get_doctrine("deep_work")
    assert deep.weekend_work_allowed is False


def test_buffered_has_a_transition_buffer() -> None:
    buf = get_doctrine("buffered")
    assert buf.transition_buffer_minutes > 0
