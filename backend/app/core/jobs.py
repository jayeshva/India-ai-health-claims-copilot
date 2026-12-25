"""Background jobs.

Every job is a row in the `jobs` table (the record behind the Logs page: status, tries, timings, worker, error).
How it reaches a worker depends on QUEUE_BACKEND:

- celery (default): the row is written, then a Celery task carrying its id is sent through Redis to the queue for
  its kind (claims, evals, policies, starr). A worker claims the row atomically before running it, so a task
  delivered twice runs once. Retries re-send the task with a delay. A periodic "maintenance" task re-sends any
  queued row whose task was lost (Redis restart) and returns rows left running by a crashed worker.
- db: workers poll the table (SELECT ... FOR UPDATE SKIP LOCKED on Postgres). Used by tests and as a fallback
  when there is no Redis.
"""
from __future__ import annotations

import logging
import os
import socket
import threading
import time
import traceback
from datetime import timedelta, timezone
from typing import Callable

from sqlalchemy import case, select, update

from ..config import get_settings
from ..db import now, session
from ..models import Job
from . import settings_store, trace
from .registry import Registry
from .wake import wake

log = logging.getLogger("jobs")
HANDLERS: Registry[Callable[[dict], None]] = Registry("job handler")
handler = HANDLERS.register
_claim_lock = threading.Lock()


def _subject(kind: str, payload: dict) -> str | None:
    for k in ("claim_pk", "pk", "case_id", "outbox_id", "run_id"):
        if k in payload:
            return f"{k.replace('_pk', '').replace('_id', '')}:{payload[k]}"
    return None


# which Celery queue each kind of job goes to (workers can be scaled per queue)
QUEUES = {"process_claim": "claims", "eval_case": "evals", "eval_ingest": "evals", "policy_compile": "policies",
          "core_sync": "starr", "core_sweep": "starr", "agent_review": "claims", "policy_index": "policies"}
ALL_QUEUES = ["claims", "evals", "policies", "starr"]


def _aware(d):
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)   # naive values are UTC


def backend() -> str:
    return get_settings().queue_backend


def queue_for(kind: str) -> str:
    return QUEUES.get(kind, "claims")


_celery_send: Callable[[int, str, float], None] | None = None


def use_celery(send: Callable[[int, str, float], None]) -> None:
    """Called by app/celery_app.py when it loads: how to send a job's task (job id, queue, delay) to Redis.
    Kept as a hook so this module does not import Celery (QUEUE_BACKEND=db never loads it)."""
    global _celery_send
    _celery_send = send


def dispatch(job_id: int, kind: str, delay_s: float = 0) -> bool:
    """Send the Celery task for a job row. A failure (Redis down) is not fatal: the row stays queued and
    the maintenance task sends it again."""
    if backend() != "celery":
        return True
    if _celery_send is None:
        log.error("QUEUE_BACKEND=celery but app.celery_app is not loaded; job %s stays queued", job_id)
        return False
    try:
        _celery_send(job_id, queue_for(kind), delay_s)
        return True
    except Exception:
        log.exception("could not send job %s (%s) to the queue; maintenance will retry", job_id, kind)
        return False


def enqueue(kind: str, payload: dict, *, delay_s: float = 0, max_attempts: int = 3) -> int:
    with session() as s:
        j = Job(kind=kind, payload=payload, max_attempts=max_attempts, run_after=now() + timedelta(seconds=delay_s),
                subject=_subject(kind, payload))
        s.add(j)
        s.flush()
        jid = j.id
    dispatch(jid, kind, delay_s)      # after commit: the worker can always see the row
    if backend() == "db" and delay_s <= 60:
        wake(kind)
    return jid


def _claim_by_id(job_id: int, worker_id: str) -> Job | None:
    """Celery path: take this exact job if it is still queued and due. Atomic, so duplicates do nothing."""
    with session() as s:
        res = s.execute(update(Job).where(Job.id == job_id, Job.status == "queued", Job.run_after <= now())
                        .values(status="running", locked_by=worker_id, attempts=Job.attempts + 1, updated_at=now(),
                                started_at=now())
                        .execution_options(synchronize_session=False))
        if res.rowcount != 1:
            return None
        job = s.get(Job, job_id)
        s.refresh(job)
        s.expunge(job)
        return job


def work_job(job_id: int, worker_id: str) -> bool:
    """Run one specific job (called by the Celery task)."""
    job = _claim_by_id(job_id, worker_id)
    if not job:
        with session() as s:
            j = s.get(Job, job_id)
            if j and j.status == "queued" and _aware(j.run_after) > now():      # early delivery: send again for later
                dispatch(job_id, j.kind, (_aware(j.run_after) - now()).total_seconds())
        return False
    _execute(job, worker_id)
    return True


def dispatch_due(grace_s: int = 60) -> int:
    """Re-send queued jobs whose time came more than grace_s ago (their task was lost)."""
    with session() as s:
        rows = s.execute(select(Job.id, Job.kind).where(Job.status == "queued", Job.run_after <= now() - timedelta(seconds=grace_s))
                         .order_by(Job.id).limit(500)).all()
    for jid, kind in rows:
        dispatch(jid, kind)
    return len(rows)


def _claim(worker_id: str, kinds: list[str] | None) -> Job | None:
    with _claim_lock, session() as s:
        q = select(Job).where(Job.status == "queued", Job.run_after <= now())
        if kinds:
            q = q.where(Job.kind.in_(kinds))
        q = q.order_by(Job.run_after, Job.id).limit(1)
        q = q.with_for_update(skip_locked=True)
        job = s.execute(q).scalars().first()
        if not job:
            return None
        res = s.execute(update(Job).where(Job.id == job.id, Job.status == "queued")
                        .values(status="running", locked_by=worker_id, attempts=Job.attempts + 1, updated_at=now(),
                                started_at=now())
                        .execution_options(synchronize_session=False))   # we bump the local copy below, once
        if res.rowcount != 1:
            return None
        s.flush()
        s.expunge(job)
        job.attempts += 1
        return job


def _finish(job_id: int, ok: bool, err: str | None, attempts: int, max_attempts: int):
    with session() as s:
        j = s.get(Job, job_id)
        j.finished_at = now()
        if j.started_at:
            st = j.started_at if j.started_at.tzinfo else j.started_at.replace(tzinfo=j.finished_at.tzinfo)
            j.duration_ms = int((j.finished_at - st).total_seconds() * 1000)
        if ok:
            j.status = "done"
        elif attempts < max_attempts:
            j.status = "queued"
            j.run_after = now() + timedelta(seconds=min(5 * 2 ** (attempts - 1), 120))
            j.error = err
        else:
            j.status = "failed"
            j.error = err
        retry_in = (_aware(j.run_after) - now()).total_seconds() if j.status == "queued" else None
        kind = j.kind
    if retry_in is not None:
        dispatch(job_id, kind, retry_in)


def work_once(worker_id: str, kinds: list[str] | None = None) -> bool:
    """Polling path (QUEUE_BACKEND=db): take the next due job of any kind."""
    job = _claim(worker_id, kinds)
    if not job:
        return False
    _execute(job, worker_id)
    return True


def _execute(job: Job, worker_id: str) -> None:
    pk = job.payload.get("claim_pk") or job.payload.get("pk")
    # "fresh" is kept on the trace for the record only: the gateway has no response cache, every call is real
    with trace.bind(job_id=job.id, claim_pk=pk, fresh=True if job.payload.get("fresh") else None):
        trace.log("job", f"Job {job.kind} #{job.id} started (attempt {job.attempts}/{job.max_attempts}) on {worker_id}",
                  data={"payload": job.payload})
        try:
            HANDLERS.get(job.kind)(dict(job.payload, _attempt=job.attempts, _max_attempts=job.max_attempts))
            _finish(job.id, True, None, job.attempts, job.max_attempts)
            trace.log("job", f"Job {job.kind} #{job.id} finished")
        except Exception as e:
            log.exception("job %s %s failed", job.id, job.kind)
            _finish(job.id, False, f"{type(e).__name__}: {e}\n{traceback.format_exc()[-3000:]}", job.attempts, job.max_attempts)
            again = job.attempts < job.max_attempts
            trace.log("job", f"Job {job.kind} #{job.id} failed: {e}" + (" (will retry)" if again else " (no attempts left)"),
                      level="warn" if again else "error", data={"error": f"{type(e).__name__}: {e}"})


def recover_stale(minutes: int = 15) -> None:
    """Jobs left 'running' by a crashed or restarted worker go back to the queue. The interrupted run
    did not fail, so it does not use up an attempt (otherwise a dev server reload shows 'attempt 5 of 3')."""
    with session() as s:
        s.execute(update(Job).where(Job.status == "running", Job.updated_at < now() - timedelta(minutes=minutes))
                  .values(status="queued", attempts=case((Job.attempts > 0, Job.attempts - 1), else_=0)))


MIN_WORKERS, MAX_WORKERS = 1, 32
POOL: dict = {"host": None, "alive": 0, "target": 0}   # this process's pool, for the Settings page


def configured_concurrency() -> int:
    """Workers per process: the value saved in Settings → Jobs, else WORKER_CONCURRENCY."""
    v = settings_store.get("worker_concurrency", None)
    try:
        n = int(v) if v is not None else get_settings().worker_concurrency
    except (TypeError, ValueError):
        n = get_settings().worker_concurrency
    return max(MIN_WORKERS, min(MAX_WORKERS, n))


def run_workers(n: int | None = None, kinds: list[str] | None = None, stop: threading.Event | None = None,
                follow_settings: bool = True) -> threading.Thread:
    """Start a worker pool. A supervisor keeps the number of worker threads equal to the configured
    concurrency (re-read every few seconds), so a change in Settings applies without a restart.
    A worker asked to stop finishes its current job first. Pass n with follow_settings=False for a fixed pool."""
    stop = stop or threading.Event()
    host = f"{socket.gethostname()}-{os.getpid()}"
    POOL["host"] = host
    workers: list[tuple[threading.Thread, threading.Event]] = []
    seq = [0]

    def loop(wid: str, mine: threading.Event):
        while not stop.is_set() and not mine.is_set():
            try:
                if not work_once(wid, kinds):
                    time.sleep(0.5)
            except Exception:
                log.exception("worker loop error")
                time.sleep(2)

    def resize(target: int):
        workers[:] = [(t, e) for t, e in workers if t.is_alive()]
        live = [(t, e) for t, e in workers if not e.is_set()]
        for _ in range(target - len(live)):
            e = threading.Event()
            t = threading.Thread(target=loop, args=(f"{host}-{seq[0]}", e), daemon=True, name=f"worker-{seq[0]}")
            seq[0] += 1
            workers.append((t, e))
            t.start()
        for t, e in live[target:]:          # newest extras finish their job, then exit
            e.set()
        if target != len(live):
            log.info("worker pool: %d -> %d", len(live), target)
        POOL["target"] = target
        POOL["alive"] = sum(1 for t, e in workers if t.is_alive() and not e.is_set())

    def supervise():
        while not stop.is_set():
            try:
                resize(configured_concurrency() if follow_settings else (n or 1))
            except Exception:
                log.exception("worker pool supervisor")
            stop.wait(5)
        for _, e in workers:
            e.set()

    resize(n if n and not follow_settings else configured_concurrency() if follow_settings else 1)
    sup = threading.Thread(target=supervise, daemon=True, name="worker-pool")
    sup.start()
    return sup
