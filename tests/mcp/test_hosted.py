"""Tests for the hosted ASGI entrypoint."""

from __future__ import annotations

import importlib
import sys
from typing import TYPE_CHECKING

import pytest
from starlette.testclient import TestClient

from openschedule.asgi import InsecureBindError

if TYPE_CHECKING:
    from types import ModuleType

MODULE = "openschedule.mcp.hosted"


def _load(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.delitem(sys.modules, MODULE, raising=False)
    return importlib.import_module(MODULE)


def test_refuses_to_load_without_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENSCHEDULE_API_KEY", raising=False)
    with pytest.raises(InsecureBindError):
        _load(monkeypatch)


def test_gates_requests_with_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENSCHEDULE_API_KEY", "s3cret")
    with TestClient(_load(monkeypatch).app, base_url="https://openschedule.example") as client:
        assert client.post("/mcp", json={}).status_code == 401
        assert client.get("/healthz").status_code == 200
