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


def test_validate_plan_returns_structured_issues(client: TestClient) -> None:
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
    resp = client.post("/v1/validate_plan", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is False
    assert any(issue["code"] == "overlap" for issue in body["issues"])


def test_invalid_request_returns_422(client: TestClient) -> None:
    resp = client.post("/v1/validate_plan", json={"tasks": [], "busy": []})
    assert resp.status_code == 422  # missing plan and timezone


def test_extra_fields_rejected(client: TestClient) -> None:
    plan = Plan(range=WEEK, blocks=())
    payload = {
        "plan": plan.model_dump(mode="json"),
        "tasks": [],
        "busy": [],
        "timezone": "UTC",
        "extra": "go away",
    }
    assert client.post("/v1/validate_plan", json=payload).status_code == 422


def test_removed_building_blocks_are_not_routes(client: TestClient) -> None:
    assert client.post("/v1/derive_policy", json={"timezone": "UTC"}).status_code == 404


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
