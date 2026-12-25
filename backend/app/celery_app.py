"""Celery application: Redis broker, one task that runs a job row, and two periodic tasks.

Run a worker (all queues, with the periodic scheduler):  celery -A app.celery_app worker -B -Q claims,evals,policies,starr
In Docker the scheduler runs as its own `beat` service and workers can be scaled per queue."""
from __future__ import annotations

import logging
import os
import socket

from celery import Celery
from celery.signals import beat_init, worker_process_init, worker_ready

from . import models  # noqa: F401
from .agent import review  # noqa: F401  (agent_review)
from .config import get_settings
from .connectors import outbox  # noqa: F401  (job handlers: core_sync, core_sweep)
from .connectors.starr_config import sweep_due
from .core.health import serve_if_port
from .core.jobs import configured_concurrency, dispatch_due, enqueue, recover_stale, use_celery, work_job
from .db import engine, migrate
from .evals import runner  # noqa: F401  (eval_case)
from .pipeline import intake, process  # noqa: F401  (eval_ingest, process_claim)
from .policies import (
    pipeline,  # noqa: F401  (policy_compile)
    vectors,  # noqa: F401  (policy_index)
)

_s = get_settings()
celery = Celery("claimproof", broker=_s.redis_url)
celery.conf.update(
    task_acks_late=True,                 # a worker that dies mid-job leaves the task for another worker
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,        # long jobs: take one at a time
    task_default_queue="claims",
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 3600},
    worker_hijack_root_logger=False,
    timezone="UTC",
    beat_schedule={
        "retry-unsent-decisions-to-starr": {"task": "claimproof.core_sweep_tick", "schedule": 60.0},   # runs every sweep_minutes (Settings → Starr core)
        "queue-maintenance": {"task": "claimproof.maintenance", "schedule": 30.0},
    },
)



def _initial_concurrency() -> int:
    try:
        return configured_concurrency()
    except Exception:          # database not reachable yet: fall back to the env value
        return _s.worker_concurrency


if os.getenv("CELERY_ALWAYS_EAGER"):   # tests: run tasks in-process, no Redis
    celery.conf.task_always_eager = True

if os.getenv("CELERY_WORKER"):  # set by `make worker` / docker: size the pool from Settings → Jobs
    celery.conf.worker_concurrency = _initial_concurrency()


@worker_process_init.connect
def _fresh_connections(**_):
    """Each forked worker process opens its own database connections."""
    engine.dispose(close=False)


@worker_ready.connect
def _ready(**_):
    if _s.migrate_on_start:
        try:
            migrate()
        except Exception:
            logging.exception("migrate on worker start")
    _health_port()


@beat_init.connect
def _beat_ready(**_):
    _health_port()


def _health_port() -> None:
    serve_if_port("celery")


@celery.task(name="claimproof.run_job", acks_late=True)
def run_job(job_id: int) -> bool:
    return work_job(int(job_id), f"{socket.gethostname()}-{os.getpid()}")


use_celery(lambda job_id, queue, delay_s: run_job.apply_async(args=[job_id], queue=queue, countdown=max(0, delay_s) or None))


@celery.task(name="claimproof.core_sweep_tick")
def core_sweep_tick() -> bool:
    if not sweep_due():
        return False
    enqueue("core_sweep", {})
    return True


@celery.task(name="claimproof.maintenance")
def maintenance() -> dict:
    """Return jobs left running by a dead worker, and re-send queued jobs whose task was lost."""
    recover_stale(15)
    return {"resent": dispatch_due(60)}
