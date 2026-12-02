"""Subprocess-style tests for the CLI."""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from typer.testing import CliRunner

from openschedule import core
from openschedule.cli.main import app
from openschedule.core.types import (
    Plan,
    ScheduleBlock,
    Task,
    TimeRange,
)

NYC = ZoneInfo("America/New_York")


def _at(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=NYC)


WEEK = TimeRange(start=_at(2026, 5, 25), end=_at(2026, 6, 1))
POLICY = core.derive_policy(timezone="America/New_York")
runner = CliRunner()


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def test_list_doctrines() -> None:
    result = runner.invoke(app, ["list-doctrines"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    names = {d["name"] for d in payload}
    assert names == {"default", "pomodoro", "ultradian", "deep_work", "buffered"}


def test_describe_doctrine_json() -> None:
    result = runner.invoke(app, ["describe-doctrine", "pomodoro"])
    assert result.exit_code == 0
    assert json.loads(result.stdout)["name"] == "pomodoro"


def test_describe_doctrine_rich() -> None:
    result = runner.invoke(app, ["describe-doctrine", "deep_work", "--rich"])
    assert result.exit_code == 0
    assert "deep_work" in result.stdout
    assert "block sizes" in result.stdout


def test_describe_doctrine_unknown_returns_nonzero() -> None:
    result = runner.invoke(app, ["describe-doctrine", "bogus"])
    assert result.exit_code != 0


# ---------------------------------------------------------------------------
# Stdin / file inputs
# ---------------------------------------------------------------------------


def test_plan_schedule() -> None:
    tasks = [Task(id="t1", title="x", estimated_minutes=60)]
    payload = {
        "tasks": [t.model_dump(mode="json") for t in tasks],
        "busy": [],
        "range": WEEK.model_dump(mode="json"),
        "timezone": "America/New_York",
    }
    result = runner.invoke(app, ["plan-schedule"], input=json.dumps(payload))
    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert body["validation"]["valid"] is True
    assert [b["task_id"] for b in body["changes"]["added"]] == ["t1"]


def test_validate_plan_returns_overlap() -> None:
    blocks = (
        ScheduleBlock(id="a", title="x", start=_at(2026, 5, 25, 9), end=_at(2026, 5, 25, 11)),
        ScheduleBlock(id="b", title="x", start=_at(2026, 5, 25, 10), end=_at(2026, 5, 25, 12)),
    )
    plan = Plan(range=WEEK, blocks=blocks)
    payload = {
        "plan": plan.model_dump(mode="json"),
        "tasks": [],
        "busy": [],
        "timezone": "America/New_York",
    }
    result = runner.invoke(app, ["validate-plan"], input=json.dumps(payload))
    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert body["valid"] is False
    assert any(issue["code"] == "overlap" for issue in body["issues"])
