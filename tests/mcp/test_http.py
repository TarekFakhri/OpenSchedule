"""Streamable HTTP transport tests for the MCP server."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from starlette.testclient import TestClient

from openschedule import core
from openschedule.mcp import __main__ as entrypoint
from openschedule.mcp.http import build_http_app

if TYPE_CHECKING:
    from collections.abc import Iterator

KEY = "s3cret"
LOOPBACK = "http://127.0.0.1:8000"
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def _rpc(method: str, params: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}


INITIALIZE = _rpc(
    "initialize",
    {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "pytest", "version": "0"},
    },
)


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(build_http_app(api_key=KEY), base_url=LOOPBACK) as client:
        client.headers.update({**MCP_HEADERS, "Authorization": f"Bearer {KEY}"})
        yield client


@pytest.fixture
def uvicorn_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: calls.append(kw))
    return calls


def test_initialize_reports_server_identity(client: TestClient) -> None:
    response = client.post("/mcp", json=INITIALIZE)
    assert response.status_code == 200
    assert response.json()["result"]["serverInfo"]["name"] == "openschedule"


def test_tool_call_matches_core(client: TestClient) -> None:
    policy = core.derive_policy(timezone="UTC")
    plan = {"range": {"start": "2026-05-25T00:00:00Z", "end": "2026-05-26T00:00:00Z"}}
    arguments = {"plan": plan, "busy": [], "policy": policy.model_dump(mode="json"), "tasks": []}
    response = client.post(
        "/mcp", json=_rpc("tools/call", {"name": "validate_plan", "arguments": arguments})
    )
    assert response.json()["result"]["structuredContent"]["valid"] is True


def test_get_returns_405_instead_of_an_event_stream(client: TestClient) -> None:
    response = client.get("/mcp")
    assert response.status_code == 405
    assert response.headers["allow"] == "POST"


def test_get_still_requires_bearer_token(client: TestClient) -> None:
    assert client.get("/mcp", headers={"Authorization": ""}).status_code == 401


def test_requires_bearer_token(client: TestClient) -> None:
    response = client.post("/mcp", json=INITIALIZE, headers={"Authorization": ""})
    assert response.status_code == 401


def test_unkeyed_app_serves_without_auth() -> None:
    with TestClient(build_http_app(), base_url=LOOPBACK) as client:
        assert client.post("/mcp", json=INITIALIZE, headers=MCP_HEADERS).status_code == 200


def test_healthz_is_public(client: TestClient) -> None:
    assert client.get("/healthz", headers={"Authorization": ""}).json() == {"status": "ok"}


def test_loopback_bind_rejects_foreign_host_header(client: TestClient) -> None:
    response = client.post("/mcp", json=INITIALIZE, headers={"Host": "attacker.example"})
    assert response.status_code == 421


def test_public_bind_accepts_any_host_header() -> None:
    app = build_http_app(host="0.0.0.0", api_key=KEY)
    with TestClient(app, base_url="https://openschedule.example") as client:
        headers = {**MCP_HEADERS, "Authorization": f"Bearer {KEY}"}
        assert client.post("/mcp", json=INITIALIZE, headers=headers).status_code == 200


def test_http_public_bind_without_key_exits(
    monkeypatch: pytest.MonkeyPatch, uvicorn_calls: list[dict[str, Any]]
) -> None:
    monkeypatch.delenv("OPENSCHEDULE_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        entrypoint.main(["--transport", "http", "--host", "0.0.0.0"])
    assert not uvicorn_calls


def test_http_serves_on_requested_bind(
    monkeypatch: pytest.MonkeyPatch, uvicorn_calls: list[dict[str, Any]]
) -> None:
    monkeypatch.setenv("OPENSCHEDULE_API_KEY", KEY)
    entrypoint.main(["--transport", "http", "--host", "0.0.0.0", "--port", "9000"])
    assert uvicorn_calls == [{"host": "0.0.0.0", "port": 9000}]
