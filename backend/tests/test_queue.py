"""The Celery path end to end (eager mode: tasks run in-process, no Redis): enqueue writes the row,
the task claims it once, the handler runs, the row records the outcome."""

import io
import json
import zipfile

import pytest
from _auth import login_admin
from fastapi.testclient import TestClient
from PIL import Image

from app import worker
from app.celery_app import celery
from app.core import jobs
from app.core.jobs import ALL_QUEUES
from app.db import migrate, session
from app.main import app
from app.models import Job

calls = []


@jobs.handler("test_echo")
def _echo(payload):
    calls.append(payload["n"])


@jobs.handler("test_boom")
def _boom(payload):
    raise RuntimeError("boom")


def test_celery_dispatch_runs_job_once(monkeypatch):
    migrate()
    monkeypatch.setattr(jobs, "backend", lambda: "celery")
    celery.conf.task_always_eager = True
    jid = jobs.enqueue("test_echo", {"n": 7})
    with session() as s:
        j = s.get(Job, jid)
        assert j.status == "done" and j.attempts == 1 and calls == [7]
    assert jobs.work_job(jid, "dup-delivery") is False      # a second delivery does nothing
    assert calls == [7]
    jid2 = jobs.enqueue("test_boom", {}, max_attempts=1)
    with session() as s:
        j = s.get(Job, jid2)
        assert j.status == "failed" and "boom" in (j.error or "")
    assert jobs.queue_for("process_claim") == "claims" and jobs.queue_for("eval_case") == "evals"
    assert jobs.queue_for("policy_compile") == "policies" and jobs.queue_for("core_sync") == "starr"


def test_db_worker_queues_heartbeat_and_scheduler(monkeypatch):
    """Postgres is the queue: a worker takes only its queues' jobs, reports itself, and does the periodic work."""
    assert worker.kinds_for(list(ALL_QUEUES)) is None
    assert set(worker.kinds_for(["evals"])) == {"eval_case", "eval_ingest"}
    monkeypatch.setenv("WORKER_QUEUES", "claims,nope")
    with pytest.raises(SystemExit):
        worker.queues_from_env()
    with TestClient(app) as c:                       # starting the app creates the tables
        worker.heartbeat("claims@test-host", ["claims", "policies", "starr"])
        assert worker.scheduler_tick() is True
        login_admin(c)
        st = c.get("/api/ops/workers").json()
        assert st["backend"] == "db"
        assert any(w["name"] == "claims@test-host" and w["queues"] == ["claims", "policies", "starr"] for w in st["db_workers"])


def test_zip_import_creates_claims_and_audits():
    img = io.BytesIO()
    Image.new("RGB", (40, 40), "white").save(img, "PNG")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("claims_index.json", json.dumps([{"claim_id": "ZIP901", "policy_number": "STH0000001", "files": ["bill.png"]},
                                                    {"claim_id": "ZIP902", "policy_number": "", "files": ["x.png"]}]))
        z.writestr("claims/ZIP901/bill.png", img.getvalue())
    with TestClient(app) as c:
        login_admin(c)
        assert c.post("/api/claims/import-zip/upload-url").json()["mode"] == "direct"      # local disk: send it in the request
        r = c.post("/api/claims/import-zip", files={"file": ("pack.zip", buf.getvalue(), "application/zip")})
        assert r.status_code == 200, r.text
        assert [x["claim_id"] for x in r.json()["created"]] == ["ZIP901"]
        assert r.json()["skipped"][0]["claim_id"] == "ZIP902"
