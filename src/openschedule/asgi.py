"""Bind and bearer-token guards shared by the HTTP transports."""

from __future__ import annotations

import hmac
import ipaddress
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Receive, Scope, Send

API_KEY_ENV = "OPENSCHEDULE_API_KEY"

_UNAUTHORIZED_HEADERS = [
    (b"content-type", b"application/json"),
    (b"www-authenticate", b"Bearer"),
]


class InsecureBindError(RuntimeError):
    """A non-loopback bind was requested without an API key."""


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def ensure_safe_bind(host: str, api_key: str | None) -> None:
    """Refuse to expose an unauthenticated listener beyond loopback."""
    if not api_key and not is_loopback(host):
        raise InsecureBindError(f"refusing to bind {host} without {API_KEY_ENV} set")


class BearerAuthMiddleware:
    """Reject requests whose ``Authorization: Bearer`` token is not ``api_key``."""

    def __init__(
        self,
        app: ASGIApp,
        api_key: str,
        *,
        public_paths: frozenset[str] = frozenset(),
    ) -> None:
        if not api_key:
            raise ValueError("api_key must be non-empty")
        self._app = app
        self._api_key = api_key.encode()
        self._public_paths = public_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan" or scope["path"] in self._public_paths:
            await self._app(scope, receive, send)
        elif not self._authorized(scope):
            await self._reject(scope, send)
        else:
            await self._app(scope, receive, send)

    def _authorized(self, scope: Scope) -> bool:
        headers: dict[bytes, bytes] = dict(scope["headers"])
        scheme, _, token = headers.get(b"authorization", b"").partition(b" ")
        return scheme.lower() == b"bearer" and hmac.compare_digest(token, self._api_key)

    @staticmethod
    async def _reject(scope: Scope, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        await send({"type": "http.response.start", "status": 401, "headers": _UNAUTHORIZED_HEADERS})
        await send({"type": "http.response.body", "body": b'{"detail":"unauthorized"}'})
