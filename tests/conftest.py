"""Shared pytest fixtures for OpenSchedule tests.

Fixtures live as JSON files under ``tests/fixtures/`` so they double as
documentation examples and can be loaded identically from core, MCP, REST,
and CLI test layers.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


class FixtureLoader:
    """Callable that loads a JSON fixture by its path relative to ``tests/fixtures/``."""

    def __call__(self, rel_path: str) -> Any: ...  # pragma: no cover


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    return FIXTURES_DIR


@pytest.fixture(scope="session")
def load_fixture() -> FixtureLoader:
    def _load(rel_path: str) -> Any:
        with (FIXTURES_DIR / rel_path).open(encoding="utf-8") as f:
            return json.load(f)

    return _load  # type: ignore[return-value]
