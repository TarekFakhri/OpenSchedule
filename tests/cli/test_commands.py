"""Subprocess-style tests for the CLI."""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from typer.testing import CliRunner

from openschedule import core
from openschedule.cli.main import app
from openschedule.core.types import (
    BusyWindow,
    Plan,
    PolicyOverrides,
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


def test_derive_policy_via_stdin() -> None:
    payload = {"timezone": "America/New_York", "doctrine": "deep_work"}
    result = runner.invoke(app, ["derive-policy"], input=json.dumps(payload))
    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert body["doctrine"] == "deep_work"
    assert body["weekend_work_allowed"] is False


def test_derive_policy_via_file(tmp_path) -> None:  # type: ignore[no-untyped-def]
    payload = {"timezone": "UTC", "doctrine": "pomodoro"}
    p = tmp_path / "in.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    result = runner.invoke(app, ["derive-policy", "--input", str(p)])
    assert result.exit_code == 0
    assert json.loads(result.stdout)["doctrine"] == "pomodoro"


def test_derive_weekly_targets() -> None:
    tasks = [Task(id="t1", title="x", category="Piano", desired_total_minutes=120)]
    payload = {"tasks": [t.model_dump(mode="json") for t in tasks]}
    result = runner.invoke(app, ["derive-weekly-targets"], input=json.dumps(payload))
    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert body[0]["target_minutes"] == 120


def test_apply_session_hints() -> None:
    task = Task(id="t1", title="x", category="Piano")
    payload = {
        "tasks": [task.model_dump(mode="json")],
        "doctrine": "pomodoro",
    }
    result = runner.invoke(app, ["apply-session-hints"], input=json.dumps(payload))
    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert body[0]["max_block_minutes"] == 25


def test_compute_availability_windows() -> None:
    busy = [BusyWindow(start=_at(2026, 5, 25, 12), end=_at(2026, 5, 25, 13))]
    payload = {
        "busy": [b.model_dump(mode="json") for b in busy],
        "range": WEEK.model_dump(mode="json"),
        "policy": POLICY.model_dump(mode="json"),
    }
    result = runner.invoke(app, ["compute-availability-windows"], input=json.dumps(payload))
    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert len(body) > 0


def test_feasibility_report() -> None:
    tasks = [Task(id="t1", title="x", desired_total_minutes=60, category="Piano")]
    availability = core.compute_availability_windows([], WEEK, POLICY)
    payload = {
        "tasks": [t.model_dump(mode="json") for t in tasks],
        "availability": [w.model_dump(mode="json") for w in availability],
        "policy": POLICY.model_dump(mode="json"),
    }
    result = runner.invoke(app, ["feasibility-report"], input=json.dumps(payload))
    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert body["feasible"] is True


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
    assert [b["task_id"] for b in body["plan"]["blocks"]] == ["t1"]


def test_prepare_schedule() -> None:
    tasks = [Task(id="t1", title="x", estimated_minutes=60)]
    payload = {
        "tasks": [t.model_dump(mode="json") for t in tasks],
        "busy": [],
        "range": WEEK.model_dump(mode="json"),
        "timezone": "America/New_York",
    }
    result = runner.invoke(app, ["prepare-schedule"], input=json.dumps(payload))
    assert result.exit_code == 0
    assert json.loads(result.stdout)["feasibility"]["feasible"] is True


def test_suggest_placements() -> None:
    availability = core.compute_availability_windows([], WEEK, POLICY)
    task = Task(id="t1", title="x", estimated_minutes=60)
    payload = {
        "task": task.model_dump(mode="json"),
        "availability": [w.model_dump(mode="json") for w in availability],
        "policy": POLICY.model_dump(mode="json"),
        "limit": 3,
    }
    result = runner.invoke(app, ["suggest-placements"], input=json.dumps(payload))
    assert result.exit_code == 0
    assert len(json.loads(result.stdout)) <= 3


def test_check_block() -> None:
    candidate = ScheduleBlock(
        id="c",
        title="t",
        start=_at(2026, 5, 25, 9),
        end=_at(2026, 5, 25, 10),
    )
    plan = Plan(range=WEEK)
    payload = {
        "candidate": candidate.model_dump(mode="json"),
        "current_plan": plan.model_dump(mode="json"),
        "busy": [],
        "policy": POLICY.model_dump(mode="json"),
        "tasks": [],
        "availability": [],
    }
    result = runner.invoke(app, ["check-block"], input=json.dumps(payload))
    assert result.exit_code == 0
    assert json.loads(result.stdout)["ok"] is True


def test_validate_plan_returns_overlap() -> None:
    blocks = (
        ScheduleBlock(id="a", title="x", start=_at(2026, 5, 25, 9), end=_at(2026, 5, 25, 11)),
        ScheduleBlock(id="b", title="x", start=_at(2026, 5, 25, 10), end=_at(2026, 5, 25, 12)),
    )
    plan = Plan(range=WEEK, blocks=blocks)
    payload = {
        "plan": plan.model_dump(mode="json"),
        "busy": [],
        "policy": POLICY.model_dump(mode="json"),
        "tasks": [],
    }
    result = runner.invoke(app, ["validate-plan"], input=json.dumps(payload))
    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert body["valid"] is False
    assert any(issue["code"] == "overlap" for issue in body["issues"])


def test_describe_policy_rich() -> None:
    policy = core.derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(custom_notes="ramp up"),
    )
    payload = {"policy": policy.model_dump(mode="json")}
    result = runner.invoke(app, ["describe-policy", "--rich"], input=json.dumps(payload))
    assert result.exit_code == 0
    assert "ramp up" in result.stdout
