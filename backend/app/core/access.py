"""Who may call what. One list, checked by middleware for every /api request, so a new endpoint is
admin-only until it is deliberately opened to officers.

- public: sign-in, health, and the evaluation hook (it has its own switch, ENABLE_EVAL_API)
- officer (and admin): claims work, the claim's processing log and summary, reading rules and policies,
  the officer dashboard, their own account
- admin: everything else (configuration, users, costs, evaluations, job logs, operations, audit, bulk import, delete)
"""
from __future__ import annotations

import re

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from .auth import switched_by, user_from_request

PUBLIC = [
    ("POST", r"/api/auth/login"), ("POST", r"/api/auth/logout"), ("GET", r"/api/health"),
    ("*", r"/api/eval/.*"),
]
OFFICER = [
    ("*", r"/api/auth/(me|password|switch-back)"),
    ("GET", r"/api/claims"), ("POST", r"/api/claims"),
    ("GET", r"/api/claims/(?!pack)[^/]+(/(progress|audit|logs|summary|chat))?"),
    ("GET", r"/api/claims/(pages/[^/]+/image|files/[^/]+/original)"),
    ("POST", r"/api/claims/(?!delete$|import-zip$|import-pack$|rerun$)[^/]+/(review|retry|chat|agent-review)"),
    ("PUT", r"/api/claims/[^/]+/network"),                         # M7: the officer sets an unknown network status
    ("GET", r"/api/agent/settings"),
    ("GET", r"/api/rules/.*"), ("POST", r"/api/rules/replay"),     # replay only calculates; it changes nothing
    ("GET", r"/api/policies/(documents|documents/[^/]+/file|runs|runs/[^/]+|storage|search|index)"),
    ("GET", r"/api/dashboard/officer"),
]


# all a user may do while their password must still be replaced (a temporary or the default password)
PASSWORD_PENDING = [("GET", r"/api/auth/me"), ("POST", r"/api/auth/password")]


def _match(rules, method: str, path: str) -> bool:
    return any((m == "*" or m == method) and re.fullmatch(p, path) for m, p in rules)


def role_needed(method: str, path: str) -> str | None:
    """None: public. 'officer': any signed-in user. 'admin': administrators only."""
    path = path.rstrip("/") or "/"
    if not path.startswith("/api/") or _match(PUBLIC, method, path):
        return None
    return "officer" if _match(OFFICER, method, path) else "admin"


class AccessMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method == "OPTIONS":
            return await call_next(request)
        need = role_needed(request.method, request.url.path)
        if need:
            u = await run_in_threadpool(user_from_request, request)
            if not u:
                return JSONResponse({"detail": "Please sign in."}, status_code=401)
            if u.must_change_password and not getattr(u, "_switched_by", None) and not _match(PASSWORD_PENDING, request.method, request.url.path.rstrip("/")):
                return JSONResponse({"detail": "Set a new password before you continue.", "code": "password_change_required"},
                                    status_code=403)
            if need == "admin" and u.role != "admin":
                return JSONResponse({"detail": "Only an administrator can do this."}, status_code=403)
            request.state.user = u
            switched_by.set(getattr(u, "_switched_by", None))   # audit entries made in this request name the admin too
        return await call_next(request)
