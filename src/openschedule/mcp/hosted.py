"""ASGI app for hosted deployments. Refuses to load without an API key."""

from __future__ import annotations

import os

from openschedule.asgi import API_KEY_ENV, ensure_safe_bind
from openschedule.mcp.http import build_http_app

_HOST = "0.0.0.0"
_api_key = os.environ.get(API_KEY_ENV) or None
ensure_safe_bind(_HOST, _api_key)

app = build_http_app(host=_HOST, api_key=_api_key)
