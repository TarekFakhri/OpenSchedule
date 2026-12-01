"""Keep hand-written reference tables in step with the code."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from openschedule.core import DOCTRINES

if TYPE_CHECKING:
    from openschedule.core.types import Doctrine

DOCS = Path(__file__).parents[1] / "docs"
ROW = re.compile(r"^\| `(\w+)` \|(.+)\|$", re.MULTILINE)


def _weekend(doctrine: Doctrine) -> str:
    if not doctrine.weekend_work_allowed:
        return "no"
    cap = doctrine.max_weekend_minutes_per_day
    return "yes" if cap is None else f"yes ({cap // 60}h cap)"


def _row(doctrine: Doctrine) -> list[str]:
    numbers = (
        doctrine.default_min_block_minutes,
        doctrine.default_preferred_block_minutes,
        doctrine.default_max_block_minutes,
        doctrine.min_break_minutes,
        doctrine.max_consecutive_focus_minutes,
        doctrine.transition_buffer_minutes,
    )
    return [*map(str, numbers), _weekend(doctrine)]


def test_doctrine_table_matches_constants() -> None:
    table = (DOCS / "doctrines.md").read_text()
    rows = {name: [cell.strip() for cell in cells.split("|")] for name, cells in ROW.findall(table)}
    assert rows == {name: _row(doctrine) for name, doctrine in DOCTRINES.items()}
