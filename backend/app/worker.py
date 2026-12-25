"""Job worker without Redis (QUEUE_BACKEND=db, the default): `python -m app.worker`.

Workers take jobs straight from the `jobs` table in Postgres (SELECT ... FOR UPDATE SKIP LOCKED), so a job runs
on exactly one worker, and they keep the four queues apart:
  WORKER_QUEUES=claims,policies,starr   only those kinds of job (default: every queue)
The pool size follows Settings → Jobs without a restart. Each worker also:
  - reports itself every 15 s (Settings → Jobs lists live workers),
  - runs the periodic work a scheduler would: the Starr retry sweep (Settings → Starr core) and returning jobs
    left running by a crashed worker. A Postgres advisory lock makes exactly one worker do it per tick, however
    many run,
  - answers health checks on $PORT when given one (Cloud Run).
On SIGTERM it stops taking jobs and lets the running ones finish.

On demand (WORKER_IDLE_EXIT=<seconds>, the Cloud Run job on Google Cloud): the worker stops by itself once no
job it takes has been due or running for that long, so it costs nothing while there is no work. The API starts
it again when a job is queued (core/wake.py), and Cloud Scheduler starts it every few minutes for the periodic
work. Before its last look at the queue it marks its heartbeat "draining", so a job queued at that moment is
either seen or starts a new worker."""
from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time
from datetime import timedelta

from sqlalchemy import func, or_, select, text

from . import models  # noqa: F401
from .agent import review as agent_review  # noqa: F401  (agent_review)
from .config import get_settings
from .connectors import outbox  # noqa: F401  (core_sync, core_sweep)
from .connectors.starr_config import sweep_due
from .core import settings_store
from .core.health import serve_if_port
from .core.jobs import ALL_QUEUES, POOL, QUEUES, enqueue, recover_stale, run_workers
from .db import engine, migrate, now, session
from .evals import runner  # noqa: F401  (eval_case)
from .models import Job, Setting
from .pipeline import (
    intake,  # noqa: F401  (eval_ingest)
    process,  # noqa: F401  (process_claim)
)
from .policies import pipeline as policy_pipeline  # noqa: F401  (policy_compile)
from .policies import vectors  # noqa: F401  (policy_index)

log = logging.getLogger("worker")
HEARTBEAT_PREFIX = "worker:"
SCHEDULER_LOCK = 727002


def queues_from_env() -> list[str]:
    raw = os.getenv("WORKER_QUEUES", "")
    qs = [q.strip() for q in raw.split(",") if q.strip()] or list(ALL_QUEUES)
    unknown = [q for q in qs if q not in ALL_QUEUES]
    if unknown:
        raise SystemExit(f"unknown queue(s) in WORKER_QUEUES: {', '.join(unknown)} (known: {', '.join(ALL_QUEUES)})")
    return qs


def kinds_for(queues: list[str]) -> list[str] | None:
    """Job kinds a worker for these queues takes; None means every kind."""
    if set(queues) >= set(ALL_QUEUES):
        return None
    return [k for k, q in QUEUES.items() if q in queues]


def heartbeat(name: str, queues: list[str], *, draining: bool = False, mode: str = "always") -> None:
    settings_store.put(HEARTBEAT_PREFIX + name[:70], {"name": name, "queues": queues, "host": POOL.get("host"),
                                                      "alive": POOL.get("alive"), "target": POOL.get("target"),
                                                      "at": time.time(), "mode": mode, "draining": draining})


def pending(kinds: list[str] | None, host: str, soon_s: int = 90) -> bool:
    """Is there work for this worker: a job it takes that is due (or due within soon_s), or one it is running."""
    with session() as s:
        q = select(func.count()).select_from(Job).where(or_(
            (Job.status == "queued") & (Job.run_after <= now() + timedelta(seconds=soon_s)),
            (Job.status == "running") & Job.locked_by.like(f"{host}-%")))
        if kinds:
            q = q.where(Job.kind.in_(kinds))
        return bool(s.execute(q).scalar())


def stop_beat(name: str) -> None:
    with session() as s:
        row = s.get(Setting, HEARTBEAT_PREFIX + name[:70])
        if row:
            s.delete(row)


def scheduler_tick() -> bool:
    """The periodic work. Returns True when this worker did it (it held the lock)."""
    conn = engine.connect()
    got = bool(conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": SCHEDULER_LOCK}).scalar())
    try:
        if not got:
            return False
        if sweep_due():
            enqueue("core_sweep", {})
        recover_stale(15)
        return True
    finally:
        if conn is not None:
            if got:
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": SCHEDULER_LOCK})
            conn.commit()
            conn.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    queues = queues_from_env()
    name = os.getenv("WORKER_NAME") or queues[0]
    name = f"{name}@{socket.gethostname()}"
    if get_settings().migrate_on_start:
        migrate()
    serve_if_port("worker")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    kinds = kinds_for(queues)
    idle_exit = int(os.getenv("WORKER_IDLE_EXIT") or 0)
    mode = "on_demand" if idle_exit else "always"
    run_workers(kinds=kinds, stop=stop)   # pool size follows Settings → Jobs
    host = POOL["host"]
    log.info("worker %s taking queues: %s%s", name, ", ".join(queues),
             f" (stops after {idle_exit}s without work)" if idle_exit else "")
    last_tick = last_beat = 0.0
    idle_since = time.time()
    while not stop.is_set():
        now = time.time()
        try:
            if now - last_beat >= 15:
                heartbeat(name, queues, mode=mode)
                last_beat = now
            if now - last_tick >= 60:
                scheduler_tick()
                last_tick = now
            if idle_exit:
                if pending(kinds, host):
                    idle_since = now
                elif now - idle_since >= idle_exit:
                    heartbeat(name, queues, draining=True, mode=mode)     # announce, then look one last time
                    if pending(kinds, host):
                        heartbeat(name, queues, mode=mode)
                        idle_since = now
                    else:
                        log.info("worker %s: no work for %ss, stopping", name, idle_exit)
                        stop.set()
                        break
        except Exception:
            log.exception("worker housekeeping")
        stop.wait(1)
    log.info("worker %s stopping: running jobs finish first", name)
    deadline = time.time() + float(os.getenv("WORKER_STOP_GRACE", "25"))
    while time.time() < deadline:
        try:
            if not pending(kinds, host, soon_s=-10**9):    # only this worker's running jobs
                break
        except Exception:
            break
        time.sleep(1)
    try:
        stop_beat(name)
    except Exception:
        pass


if __name__ == "__main__":
    main()
