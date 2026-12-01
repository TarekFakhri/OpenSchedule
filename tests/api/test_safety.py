"""Auth and bind-safety tests for the REST transport."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from openschedule.api import __main__ as entrypoint
from openschedule.api.app import create_app

KEY = "s3cret"


@pytest.fixture
def uvicorn_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: calls.append(kw))
    return calls


def test_routes_are_open_without_api_key() -> None:
    assert TestClient(create_app()).get("/v1/list_doctrines").status_code == 200


def test_api_key_gates_routes_but_not_healthz() -> None:
    client = TestClient(create_app(api_key=KEY))
    assert client.get("/v1/list_doctrines").status_code == 401
    assert client.get("/healthz").status_code == 200
    authorized = client.get("/v1/list_doctrines", headers={"Authorization": f"Bearer {KEY}"})
    assert authorized.status_code == 200


def test_public_bind_without_key_exits(
    monkeypatch: pytest.MonkeyPatch, uvicorn_calls: list[dict[str, Any]]
) -> None:
    monkeypatch.delenv("OPENSCHEDULE_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        entrypoint.main(["--host", "0.0.0.0"])
    assert not uvicorn_calls


def test_public_bind_with_key_serves(
    monkeypatch: pytest.MonkeyPatch, uvicorn_calls: list[dict[str, Any]]
) -> None:
    monkeypatch.setenv("OPENSCHEDULE_API_KEY", KEY)
    entrypoint.main(["--host", "0.0.0.0", "--port", "9000"])
    assert uvicorn_calls == [{"host": "0.0.0.0", "port": 9000}]


def test_defaults_to_loopback(
    monkeypatch: pytest.MonkeyPatch, uvicorn_calls: list[dict[str, Any]]
) -> None:
    monkeypatch.delenv("OPENSCHEDULE_API_KEY", raising=False)
    entrypoint.main([])
    assert uvicorn_calls == [{"host": "127.0.0.1", "port": 8000}]
