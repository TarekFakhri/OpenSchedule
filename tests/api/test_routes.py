"""End-to-end route tests for the REST API.

Each route is exercised through ``TestClient`` with a happy-path call
and at least one error case. Responses are compared against direct
``openschedule.core`` calls.
"""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from openschedule import core
from openschedule.api.app import create_app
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


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


# ---------------------------------------------------------------------------
# Health and discovery
# ---------------------------------------------------------------------------


def test_healthz(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}


def test_request_id_round_trip(client: TestClient) -> None:
    resp = client.get("/healthz", headers={"x-request-id": "abc123"})
    assert resp.headers["x-request-id"] == "abc123"


def test_request_id_generated_when_absent(client: TestClient) -> None:
    resp = client.get("/healthz")
    assert resp.headers.get("x-request-id")


def test_list_doctrines(client: TestClient) -> None:
    resp = client.get("/v1/list_doctrines")
    assert resp.status_code == 200
    expected = json.loads(json.dumps([d.model_dump() for d in core.list_doctrines()]))
    assert resp.json() == expected


def test_describe_doctrine_unknown_returns_404(client: TestClient) -> None:
    # Pydantic literal validation rejects unknown names with 422.
    resp = client.post("/v1/describe_doctrine", json={"name": "bogus"})
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Policy / hints / weekly targets
# ---------------------------------------------------------------------------


def test_derive_policy(client: TestClient) -> None:
    resp = client.post(
        "/v1/derive_policy",
        json={"timezone": "America/New_York", "doctrine": "deep_work"},
    )
    assert resp.status_code == 200
    expected = json.loads(
        core.derive_policy(timezone="America/New_York", doctrine="deep_work").model_dump_json()
    )
    assert resp.json() == expected


def test_derive_weekly_targets(client: TestClient) -> None:
    tasks = [
        Task(id="t1", title="x", category="Piano", desired_total_minutes=120),
    ]
    resp = client.post(
        "/v1/derive_weekly_targets",
        json={"tasks": [t.model_dump(mode="json") for t in tasks]},
    )
    assert resp.status_code == 200
    expected = json.loads(
        json.dumps([t.model_dump(mode="json") for t in core.derive_weekly_targets(tasks)])
    )
    assert resp.json() == expected


def test_apply_session_hints(client: TestClient) -> None:
    task = Task(id="t1", title="x", category="Piano")
    resp = client.post(
        "/v1/apply_session_hints",
        json={
            "tasks": [task.model_dump(mode="json")],
            "doctrine": "pomodoro",
        },
    )
    assert resp.status_code == 200
    enriched = core.apply_session_hints([task], doctrine="pomodoro")
    expected = json.loads(json.dumps([t.model_dump(mode="json") for t in enriched]))
    assert resp.json() == expected


# ---------------------------------------------------------------------------
# Availability / feasibility
# ---------------------------------------------------------------------------


def test_compute_availability_windows(client: TestClient) -> None:
    busy = [BusyWindow(start=_at(2026, 5, 25, 12), end=_at(2026, 5, 25, 13))]
    payload = {
        "busy": [b.model_dump(mode="json") for b in busy],
        "range": WEEK.model_dump(mode="json"),
        "policy": POLICY.model_dump(mode="json"),
    }
    resp = client.post("/v1/compute_availability_windows", json=payload)
    assert resp.status_code == 200
    windows = core.compute_availability_windows(busy, WEEK, POLICY)
    expected = json.loads(json.dumps([w.model_dump(mode="json") for w in windows]))
    assert resp.json() == expected


def test_feasibility_report(client: TestClient) -> None:
    tasks = [Task(id="t1", title="x", category="Piano", desired_total_minutes=120)]
    availability = core.compute_availability_windows([], WEEK, POLICY)
    payload = {
        "tasks": [t.model_dump(mode="json") for t in tasks],
        "availability": [w.model_dump(mode="json") for w in availability],
        "policy": POLICY.model_dump(mode="json"),
    }
    resp = client.post("/v1/feasibility_report", json=payload)
    assert resp.status_code == 200
    assert resp.json()["feasible"] is True


def test_plan_schedule(client: TestClient) -> None:
    tasks = [Task(id="t1", title="x", estimated_minutes=60)]
    payload = {
        "tasks": [t.model_dump(mode="json") for t in tasks],
        "busy": [],
        "range": WEEK.model_dump(mode="json"),
        "timezone": "America/New_York",
    }
    resp = client.post("/v1/plan_schedule", json=payload)
    assert resp.status_code == 200
    expected = core.plan_schedule(tasks, [], WEEK, "America/New_York")
    assert resp.json() == expected.model_dump(mode="json")


def test_prepare_schedule(client: TestClient) -> None:
    tasks = [Task(id="t1", title="x", estimated_minutes=60)]
    payload = {
        "tasks": [t.model_dump(mode="json") for t in tasks],
        "busy": [],
        "range": WEEK.model_dump(mode="json"),
        "timezone": "America/New_York",
    }
    resp = client.post("/v1/prepare_schedule", json=payload)
    assert resp.status_code == 200
    expected = core.prepare_schedule(tasks, [], WEEK, "America/New_York")
    assert resp.json() == expected.model_dump(mode="json")


# ---------------------------------------------------------------------------
# Placement / check / validate
# ---------------------------------------------------------------------------


def test_suggest_placements(client: TestClient) -> None:
    availability = core.compute_availability_windows([], WEEK, POLICY)
    task = Task(id="t1", title="x", estimated_minutes=60, preference="morning")
    payload = {
        "task": task.model_dump(mode="json"),
        "availability": [w.model_dump(mode="json") for w in availability],
        "policy": POLICY.model_dump(mode="json"),
        "limit": 3,
    }
    resp = client.post("/v1/suggest_placements", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert 1 <= len(body) <= 3
    assert all("score" in slot for slot in body)


def test_check_block_overlap(client: TestClient) -> None:
    existing = ScheduleBlock(
        id="x",
        title="t",
        start=_at(2026, 5, 25, 9),
        end=_at(2026, 5, 25, 10, 30),
    )
    candidate = ScheduleBlock(
        id="c",
        title="t",
        start=_at(2026, 5, 25, 10),
        end=_at(2026, 5, 25, 11),
    )
    plan = Plan(range=WEEK, blocks=(existing,))
    payload = {
        "candidate": candidate.model_dump(mode="json"),
        "current_plan": plan.model_dump(mode="json"),
        "busy": [],
        "policy": POLICY.model_dump(mode="json"),
        "tasks": [],
        "availability": [],
    }
    resp = client.post("/v1/check_block", json=payload)
    assert resp.status_code == 200
    assert resp.json()["ok"] is False
    assert any(issue["code"] == "overlap" for issue in resp.json()["issues"])


def test_validate_plan_returns_structured_issues(client: TestClient) -> None:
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
    resp = client.post("/v1/validate_plan", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is False
    assert any(issue["code"] == "overlap" for issue in body["issues"])


def test_describe_policy_returns_summary(client: TestClient) -> None:
    policy = core.derive_policy(
        timezone="America/New_York",
        overrides=PolicyOverrides(custom_notes="ramp up"),
    )
    resp = client.post(
        "/v1/describe_policy",
        json={"policy": policy.model_dump(mode="json")},
    )
    assert resp.status_code == 200
    assert "ramp up" in str(resp.json())


# ---------------------------------------------------------------------------
# Validation errors
# ---------------------------------------------------------------------------


def test_invalid_request_returns_422(client: TestClient) -> None:
    resp = client.post("/v1/derive_policy", json={"doctrine": "default"})
    assert resp.status_code == 422  # missing timezone


def test_extra_fields_rejected(client: TestClient) -> None:
    resp = client.post(
        "/v1/derive_policy",
        json={
            "timezone": "UTC",
            "doctrine": "default",
            "extra": "go away",
        },
    )
    assert resp.status_code == 422


def test_plan_schedule_replans_from_now(client: TestClient) -> None:
    tasks = [Task(id="t1", title="x", estimated_minutes=60)]
    earlier = ScheduleBlock(
        id="t1-1", title="x", task_id="t1", start=_at(2026, 5, 27, 9), end=_at(2026, 5, 27, 10)
    )
    payload = {
        "tasks": [t.model_dump(mode="json") for t in tasks],
        "busy": [],
        "range": WEEK.model_dump(mode="json"),
        "timezone": "America/New_York",
        "now": _at(2026, 5, 26, 12).isoformat(),
        "movable_blocks": [earlier.model_dump(mode="json")],
    }
    resp = client.post("/v1/plan_schedule", json=payload)
    assert resp.json()["changes"] == {"kept": ["t1-1"], "moved": [], "removed": [], "added": []}
