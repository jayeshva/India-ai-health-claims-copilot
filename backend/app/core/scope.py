"""Route each request to the live or the evaluation claim data (see app/db.py).

A request is about evaluation data when the claim, page or file id in its path starts with "ev", or when it
carries ?scope=eval. Everything else reads and writes the live tables."""
from __future__ import annotations

import re
from urllib.parse import parse_qs

from ..db import scope_for_id, use_scope

_ID = re.compile(r"^/api/claims/(?:pages/|files/)?(?P<id>[^/]+)")


class DataScopeMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        name = "live"
        m = _ID.match(scope.get("path", ""))
        if m:
            name = scope_for_id(m.group("id"))
        if parse_qs(scope.get("query_string", b"").decode()).get("scope") == ["eval"]:
            name = "eval"
        with use_scope(name):
            return await self.app(scope, receive, send)
