"""Sign-in, roles, blocking and lockout."""
import pytest
from _auth import DEFAULT, TEST_PASSWORD, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.core.access import role_needed
from app.core.auth import demo_officers, ensure_demo_officers, hash_password
from app.db import session
from app.main import app
from app.models import AuditEvent, User

ADMIN = DEFAULT          # the first administrator; its password is set per test run (conftest.py)
FIRST = DEFAULT["password"]


def test_access_map():
    assert role_needed("POST", "/api/auth/login") is None
    assert role_needed("POST", "/api/eval/claims") is None           # evaluation hook stays open
    assert role_needed("GET", "/api/claims/abc") == "officer"
    assert role_needed("POST", "/api/claims/abc/review") == "officer"
    assert role_needed("POST", "/api/claims/delete") == "admin"
    assert role_needed("GET", "/api/claims/pack") == "admin"
    assert role_needed("POST", "/api/rules/reload") == "admin"
    assert role_needed("GET", "/api/costs") == "admin"
    assert role_needed("GET", "/api/brand-new-endpoint") == "admin"  # closed by default


def test_roles_block_and_lockout():
    with TestClient(app) as c:
        assert c.get("/api/claims").status_code == 401
        assert login_admin(c).status_code == 200
        r = c.post("/api/users", json={"email": "officer.t@starr.test", "name": "Officer T", "role": "officer"})
        assert r.status_code == 200
        uid, tmp = r.json()["user"]["id"], r.json()["temporary_password"]
        c.cookies.clear()
        assert c.post("/api/auth/login", json={"email": "officer.t@starr.test", "password": tmp}).status_code == 200
        r = c.get("/api/claims")                                       # temporary password: replace it first
        assert r.status_code == 403 and r.json()["code"] == "password_change_required"
        assert c.post("/api/auth/password", json={"current_password": tmp, "new_password": "Officer-T-2026"}).status_code == 200
        assert c.get("/api/claims").status_code == 200
        assert c.get("/api/dashboard/officer").status_code == 200
        assert c.get("/api/users").status_code == 403
        assert c.get("/api/costs").status_code == 403
        officer_cookie = c.cookies.get("cp_session")
        c.cookies.clear()
        login_admin(c)
        assert c.patch(f"/api/users/{uid}", json={"status": "blocked"}).status_code == 200
        c.cookies.clear()
        c.cookies.set("cp_session", officer_cookie)
        assert c.get("/api/claims").status_code == 401                 # blocked: session ended at once
        c.cookies.clear()
        for _ in range(5):
            c.post("/api/auth/login", json={"email": "officer.t@starr.test", "password": "wrong"})
        assert c.post("/api/auth/login", json={"email": "officer.t@starr.test", "password": tmp}).status_code in (403, 429)


def test_admin_switches_into_officer_and_back():
    with TestClient(app) as c:
        assert login_admin(c).status_code == 200
        me = c.get("/api/auth/me").json()["user"]
        r = c.post("/api/users", json={"email": "officer.sw@starr.test", "name": "Officer Switch", "role": "officer"})
        uid = r.json()["user"]["id"]
        other = c.post("/api/users", json={"email": "admin.sw@starr.test", "name": "Admin Two", "role": "admin"}).json()["user"]["id"]
        assert c.post(f"/api/users/{other}/switch").status_code == 400          # only officer accounts
        assert c.post(f"/api/users/{me['id']}/switch").status_code == 400       # not yourself

        r = c.post(f"/api/users/{uid}/switch")
        assert r.status_code == 200 and r.json()["user"]["switched_by"] == ADMIN["email"]
        now_me = c.get("/api/auth/me").json()["user"]
        assert now_me["email"] == "officer.sw@starr.test" and now_me["switched_by"] == ADMIN["email"]
        assert c.get("/api/users").status_code == 403                           # sees exactly what the officer sees
        assert c.get("/api/claims").status_code == 200
        assert c.post("/api/auth/password", json={"current_password": "x", "new_password": "Abcdefgh123"}).status_code == 403
        assert c.post(f"/api/users/{uid}/switch").status_code == 403

        r = c.post("/api/auth/switch-back")
        assert r.status_code == 200 and r.json()["user"]["email"] == ADMIN["email"]
        assert c.get("/api/auth/me").json()["user"]["switched_by"] is None
        assert c.get("/api/users").status_code == 200
        assert c.post("/api/auth/switch-back").status_code == 400
        with session() as s:
            acts = [a.action for a in s.execute(select(AuditEvent).where(AuditEvent.action.like("user_switch%"))).scalars()]
        assert "user_switch_started" in acts and "user_switch_ended" in acts


def test_deployed_server_needs_credentials_key(monkeypatch):
    monkeypatch.setattr(get_settings(), "app_env", "production")
    monkeypatch.delenv("CREDENTIALS_KEY", raising=False)
    with pytest.raises(RuntimeError, match="CREDENTIALS_KEY"):
        with TestClient(app):
            pass



def test_first_admin_password_must_be_replaced():
    with TestClient(app) as c:
        login_admin(c)                                                   # makes sure the password was replaced once
        with session() as s:                                             # put the default back, as an old database has it
            u = s.execute(select(User).where(User.email == ADMIN["email"])).scalar_one()
            u.password_hash, u.must_change_password = hash_password(FIRST), False
        c.cookies.clear()
        r = c.post("/api/auth/login", json=ADMIN)
        assert r.status_code == 200 and r.json()["user"]["must_change_password"] is True
        assert c.get("/api/claims").status_code == 403
        assert c.get("/api/auth/me").status_code == 200
        bad = c.post("/api/auth/password", json={"current_password": FIRST, "new_password": FIRST})
        assert bad.status_code == 400
        ok = c.post("/api/auth/password", json={"current_password": FIRST, "new_password": TEST_PASSWORD})
        assert ok.status_code == 200 and ok.json()["user"]["must_change_password"] is False
        assert c.get("/api/claims").status_code == 200


def test_demo_officers_sign_in_without_a_forced_change_and_cannot_change_it(monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_officers", True)
    ensure_demo_officers()
    ensure_demo_officers()                                   # idempotent
    email, pw = demo_officers()[0]
    with session() as s:
        assert s.query(User).filter(User.email.like("officer%@claimproof.com")).count() == 5
        s.query(User).filter_by(email=email).one().status = "blocked"
    ensure_demo_officers()                                   # a deploy puts it back as documented
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200 and not r.json().get("must_change_password")
    assert c.get("/api/claims").status_code == 200            # usable straight away
    r = c.post("/api/auth/password", json={"current_password": pw, "new_password": "Another-Pass-2026"})
    assert r.status_code == 403
