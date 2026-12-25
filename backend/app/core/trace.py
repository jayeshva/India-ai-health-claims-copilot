"""Processing trace. A context (claim, job, step) is bound once; anything below it,
including the AI gateway and the SOAP connector, can log without passing ids around.

Events are queued in memory and written by one background thread in small batches. The caller never
opens a database connection, so logging from inside an open write transaction cannot deadlock against
it. Logging never breaks processing: write failures are retried, then dropped."""
from __future__ import annotations

import atexit
import contextvars
import logging
import queue
import threading
import time
from contextlib import contextmanager
from typing import Any

from ..db import now, session
from ..models import EventLog

_ctx: contextvars.ContextVar[dict] = contextvars.ContextVar("trace", default={})
_log = logging.getLogger("trace")


def current() -> dict:
    return _ctx.get()


@contextmanager
def bind(**kw):
    token = _ctx.set({**_ctx.get(), **{k: v for k, v in kw.items() if v is not None}})
    try:
        yield
    finally:
        _ctx.reset(token)


def wrap(fn):
    """Carry the current trace context into a worker thread."""
    ctx = contextvars.copy_context()
    # each call gets its own copy: one Context cannot be entered by two threads at once
    return lambda *a, **k: ctx.copy().run(fn, *a, **k)


def _safe(v: Any):
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    if isinstance(v, dict):
        return {str(k): _safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_safe(x) for x in v][:50]
    return str(v)


_q: "queue.Queue[dict]" = queue.Queue(maxsize=50000)
_writer: threading.Thread | None = None
_writer_lock = threading.Lock()


def _write(batch: list[dict]) -> None:
    for attempt in range(5):
        try:
            with session() as s:
                s.add_all([EventLog(**row) for row in batch])
            return
        except Exception:  # pragma: no cover - usually "database is locked"
            time.sleep(0.5 * (attempt + 1))
    _log.warning("dropped %d trace events after retries", len(batch))


def _run() -> None:
    while True:
        batch = [_q.get()]
        deadline = time.time() + 0.25
        while len(batch) < 200:
            try:
                batch.append(_q.get(timeout=max(0.0, deadline - time.time())))
            except queue.Empty:
                break
        try:
            _write(batch)
        finally:
            for _ in batch:
                _q.task_done()


def _ensure_writer() -> None:
    global _writer
    if _writer and _writer.is_alive():
        return
    with _writer_lock:
        if not (_writer and _writer.is_alive()):
            _writer = threading.Thread(target=_run, name="trace-writer", daemon=True)
            _writer.start()


def flush(timeout: float = 10.0) -> None:
    """Wait until queued events are written (tests, scripts, shutdown)."""
    end = time.time() + timeout
    while _q.unfinished_tasks and time.time() < end:
        time.sleep(0.02)


atexit.register(flush)


def log(kind: str, message: str, *, level: str = "info", data: dict | None = None, duration_ms: int | None = None,
        cost_inr: float | None = None, step: str | None = None, claim_pk: str | None = None) -> None:
    c = _ctx.get()
    pk = claim_pk or c.get("claim_pk")
    job = c.get("job_id")
    if not pk and not job:
        return
    try:
        _ensure_writer()
        _q.put_nowait({"claim_pk": pk, "job_id": job, "step": step or c.get("step"), "kind": kind, "level": level,
                       "message": message[:2000], "data": _safe(data) if data else None, "duration_ms": duration_ms,
                       "cost_inr": cost_inr, "created_at": now()})
    except Exception:  # pragma: no cover - queue full or similar
        _log.exception("could not queue trace log")


@contextmanager
def timed(kind: str, message: str, **data):
    t0 = time.time()
    try:
        yield
    except Exception as e:
        log(kind, f"{message}: failed: {e}", level="error", data=data, duration_ms=int((time.time() - t0) * 1000))
        raise
    log(kind, message, data=data, duration_ms=int((time.time() - t0) * 1000))
