"""Bind-safety tests."""

from __future__ import annotations

import pytest

from openschedule.api.app import _safe_host


def test_localhost_allowed() -> None:
    _safe_host("127.0.0.1")
    _safe_host("localhost")
    _safe_host(None)


def test_zero_zero_zero_zero_refused_without_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENSCHEDULE_API_AUTH", raising=False)
    with pytest.raises(RuntimeError, match="OPENSCHEDULE_API_AUTH"):
        _safe_host("0.0.0.0")


def test_zero_zero_zero_zero_allowed_with_auth_acknowledged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENSCHEDULE_API_AUTH", "behind_my_reverse_proxy")
    _safe_host("0.0.0.0")
