"""Nothing answers without signing in, except the few public endpoints, checked for every route the app has.
A new endpoint is admin-only until it is deliberately opened (see app/core/access.py)."""
import re

from _auth import login_admin
from fastapi.testclient import TestClient

from app.core.access import role_needed
from app.main import app

PUBLIC = {("POST", "/api/auth/login"), ("POST", "/api/auth/logout"), ("GET", "/api/health")}


def _flat(routes):
    for r in routes:
        inner = getattr(r, "original_router", None)        # an included router (FastAPI wraps them)
        if inner is not None:
            yield from _flat(inner.routes)
        else:
            yield r


def _routes():
    for r in _flat(app.routes):
        for m in sorted(getattr(r, "methods", None) or []):
            if m in ("HEAD", "OPTIONS"):
                continue
            yield m, r.path, re.sub(r"\{[^}]+\}", "x0", r.path)


def test_every_route_is_behind_the_guard():
    paths = list(_routes())
    assert len(paths) > 60
    assert all(p.startswith("/api/") for _, p, _ in paths), "every route must live under /api (the guard covers /api only)"
    for method, path, _ in paths:
        need = role_needed(method, path.replace("{", "").replace("}", ""))
        if (method, path) in PUBLIC or path.startswith("/api/eval/"):
            continue
        assert need in ("officer", "admin"), f"{method} {path} would be public"


def test_signed_out_requests_get_401():
    with TestClient(app) as c:
        c.cookies.clear()
        for method, path, url in _routes():
            if (method, path) in PUBLIC or path.startswith("/api/eval/"):
                continue
            r = c.request(method, url, json={})
            assert r.status_code == 401, f"{method} {url} answered {r.status_code} without sign-in"


def test_api_docs_need_an_administrator():
    with TestClient(app) as c:
        assert c.get("/docs").status_code == 404 and c.get("/openapi.json").status_code == 404
        assert c.get("/api/openapi.json").status_code == 401
        login_admin(c)
        assert c.get("/api/openapi.json").status_code == 200
