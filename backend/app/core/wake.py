"""Start a worker on demand (Google Cloud): the worker is a Cloud Run job that runs only while there is work.

When a job is queued and no worker is awake, start one execution of the worker job (WORKER_JOB, the job's full
name: projects/<p>/locations/<r>/jobs/<name>). Without WORKER_JOB (local, docker compose, always-on workers)
this does nothing.

No job is ever stranded. A worker about to stop announces it ("draining") in its heartbeat before its last look
at the queue, so either that last look sees the new job, or this sees the worker as stopping and starts another.
A start is requested at most once per WAKE_GAP seconds across all API instances: a burst of 50 uploads wakes one
worker, which then takes all 50."""
from __future__ import annotations

import logging
import os
import threading
import time

import google.auth
import google.auth.transport.requests
import httpx
from sqlalchemy import select

from ..core import settings_store
from ..db import session
from ..models import Setting

log = logging.getLogger(__name__)
HEARTBEAT_PREFIX = "worker:"
WAKE_KEY = "worker-wake:at"
WAKE_GAP = 45          # seconds: about the time a worker takes to start and send its first heartbeat
FRESH = 30             # a heartbeat newer than this is a worker that is up
_local = {"at": 0.0}
_lock = threading.Lock()


def job_name() -> str | None:
    return os.getenv("WORKER_JOB") or None


def worker_awake() -> bool:
    """A worker is up and not about to stop."""
    with session() as s:
        rows = s.execute(select(Setting).where(Setting.key.like(HEARTBEAT_PREFIX + "%"))).scalars().all()
    now = time.time()
    for r in rows:
        v = (r.value or {}).get("v") or {}
        if isinstance(v, dict) and now - float(v.get("at") or 0) < FRESH and not v.get("draining"):
            return True
    return False


def _claim_wake_slot() -> bool:
    """One start per WAKE_GAP seconds, across every API instance (the settings row is shared)."""
    now = time.time()
    if now - _local["at"] < WAKE_GAP:
        return False
    last = settings_store.get(WAKE_KEY, 0) or 0
    if now - float(last) < WAKE_GAP:
        _local["at"] = float(last)
        return False
    settings_store.put(WAKE_KEY, now)
    _local["at"] = now
    return True


def _run_job(name: str) -> None:
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(google.auth.transport.requests.Request())
    r = httpx.post(f"https://run.googleapis.com/v2/{name}:run", headers={"Authorization": f"Bearer {creds.token}"},
                   json={}, timeout=20)
    if r.status_code >= 300:
        raise RuntimeError(f"{r.status_code} {r.text[:300]}")
    log.info("started worker job %s", name.rsplit("/", 1)[-1])


def wake(reason: str = "") -> bool:
    """Called after a job row is committed. Returns True when a worker start was requested."""
    name = job_name()
    if not name:
        return False
    try:
        with _lock:
            if worker_awake() or not _claim_wake_slot():
                return False
        # in the request, not a thread: Cloud Run throttles the CPU of an API instance once its response is sent.
        # Costs one call (under a second) at most once per WAKE_GAP seconds.
        return _safe_run(name, reason)
    except Exception:
        log.exception("could not check whether a worker is awake")
        return False


def _safe_run(name: str, reason: str) -> bool:
    try:
        _run_job(name)
        return True
    except Exception as e:
        # not fatal: the row stays queued and the scheduled run (every few minutes) takes it
        log.warning("could not start the worker job for %s: %s", reason or "a queued job", e)
        try:
            settings_store.put(WAKE_KEY, 0)     # let the next enqueue try again straight away
        except Exception:
            pass
        return False
