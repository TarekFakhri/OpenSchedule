"""Tests for the shared HTTP bind and bearer-token guards."""

from __future__ import annotations

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from openschedule.asgi import (
    BearerAuthMiddleware,
    InsecureBindError,
    ensure_safe_bind,
    is_loopback,
)

KEY = "s3cret"


def _ok(_: object) -> PlainTextResponse:
    return PlainTextResponse("ok")


@pytest.fixture
def client() -> TestClient:
    inner = Starlette(routes=[Route("/private", _ok), Route("/healthz", _ok)])
    app = BearerAuthMiddleware(inner, KEY, public_paths=frozenset({"/healthz"}))
    return TestClient(app)


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "::1", "localhost"])
def test_loopback_hosts(host: str) -> None:
    assert is_loopback(host)


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "10.0.0.5", "example.com"])
def test_non_loopback_hosts(host: str) -> None:
    assert not is_loopback(host)


def test_loopback_bind_needs_no_key() -> None:
    ensure_safe_bind("127.0.0.1", None)


@pytest.mark.parametrize("host", ["0.0.0.0", "::"])
def test_public_bind_requires_key(host: str) -> None:
    with pytest.raises(InsecureBindError, match="OPENSCHEDULE_API_KEY"):
        ensure_safe_bind(host, None)
    ensure_safe_bind(host, KEY)


def test_empty_key_is_rejected() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        BearerAuthMiddleware(Starlette(), "")


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer wrong"},
        {"Authorization": f"Basic {KEY}"},
        {"Authorization": KEY},
    ],
)
def test_rejects_missing_or_wrong_credentials(client: TestClient, headers: dict[str, str]) -> None:
    response = client.get("/private", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("scheme", ["Bearer", "bearer"])
def test_accepts_matching_token(client: TestClient, scheme: str) -> None:
    response = client.get("/private", headers={"Authorization": f"{scheme} {KEY}"})
    assert response.status_code == 200


def test_public_paths_skip_auth(client: TestClient) -> None:
    assert client.get("/healthz").status_code == 200


def test_rejects_unauthenticated_websocket(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect) as excinfo, client.websocket_connect("/private"):
        pass
    assert excinfo.value.code == 1008
