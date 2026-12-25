"""Tests run on a throw-away PostgreSQL database, created for this run and dropped at the end, on the server in
TEST_DATABASE_URL (default: the `make infra` Postgres on localhost:5433). The app's own database is never touched.
The server needs pgvector for the vector-store tests (the `make infra` image has it)."""
import os
import secrets
import tempfile
import uuid

import psycopg
import pytest

_server = os.environ.get("TEST_DATABASE_URL", "postgresql://claimproof:claimproof@localhost:5433/claimproof")
_name = f"claimproof_test_{uuid.uuid4().hex[:8]}"
_admin = _server.replace("postgresql+psycopg://", "postgresql://")
with psycopg.connect(_admin, autocommit=True) as conn:
    conn.execute(f'CREATE DATABASE "{_name}"')

_d = tempfile.mkdtemp(prefix="claimproof-test-")
os.environ["DATABASE_URL"] = "postgresql+psycopg://" + _admin.split("://", 1)[1].rsplit("/", 1)[0] + f"/{_name}"
os.environ.setdefault("STORAGE_DIR", f"{_d}/files")
os.environ.setdefault("QUEUE_BACKEND", "db")
os.environ.setdefault("RUN_WORKER_IN_PROCESS", "false")
os.environ.setdefault("CORE_URL", "https://core.example.test/core")      # tests never call the real Starr core
os.environ.setdefault("CORE_USERNAME", "sandbox")
os.environ.setdefault("CORE_PASSWORD", "test-password")
# throw-away passwords, new every run: none is written in the code or the tests
os.environ["ADMIN_PASSWORD"] = "Aa1" + secrets.token_urlsafe(12)
os.environ["TEST_ADMIN_NEW_PASSWORD"] = "Bb2" + secrets.token_urlsafe(12)
os.environ["DEMO_OFFICER_PASSWORD"] = "Cc3" + secrets.token_urlsafe(8) + "{n}"


@pytest.fixture(scope="session", autouse=True)
def _drop_test_database():
    yield
    from app.db import engine
    engine.dispose()
    with psycopg.connect(_admin, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{_name}" WITH (FORCE)')
