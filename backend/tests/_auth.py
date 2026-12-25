"""Signing in as the first administrator in tests. Its first password (ADMIN_PASSWORD, random per run, set in
conftest.py) must be replaced at the first sign-in (the API refuses everything else until then), so the first test to
sign in replaces it and later ones use the new one. No password is written in the tests."""
import os

DEFAULT = {"email": "admin@claimproof.com", "password": os.environ["ADMIN_PASSWORD"]}
TEST_PASSWORD = os.environ["TEST_ADMIN_NEW_PASSWORD"]


def login_admin(c):
    r = c.post("/api/auth/login", json={"email": DEFAULT["email"], "password": TEST_PASSWORD})
    if r.status_code == 200:
        return r
    r = c.post("/api/auth/login", json=DEFAULT)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["must_change_password"] is True
    assert c.get("/api/users").status_code == 403            # nothing else works until the password is replaced
    p = c.post("/api/auth/password", json={"current_password": DEFAULT["password"], "new_password": TEST_PASSWORD})
    assert p.status_code == 200, p.text
    return r
