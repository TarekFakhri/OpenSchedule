"""Tests for ``list_doctrines`` and ``describe_doctrine``."""

from __future__ import annotations

import pytest

from openschedule.core.discovery import describe_doctrine, list_doctrines
from openschedule.core.errors import UnknownDoctrineError

EXPECTED = {"default", "pomodoro", "ultradian", "deep_work", "buffered"}


def test_list_doctrines_covers_all_expected() -> None:
    summaries = list_doctrines()
    assert {summary.name for summary in summaries} == EXPECTED


def test_summary_one_liner_is_first_sentence() -> None:
    for summary in list_doctrines():
        assert summary.one_liner
        assert "." not in summary.one_liner.rstrip(".")
        assert summary.one_liner in summary.description


def test_describe_doctrine_returns_full_doctrine() -> None:
    pomodoro = describe_doctrine("pomodoro")
    assert pomodoro.name == "pomodoro"
    assert pomodoro.default_preferred_block_minutes == 25


def test_describe_doctrine_unknown_raises() -> None:
    with pytest.raises(UnknownDoctrineError):
        describe_doctrine("nonexistent")
