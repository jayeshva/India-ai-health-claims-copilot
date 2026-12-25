"""Operations read models: claim metrics, the Starr outbox, the audit trail and the job workers."""
import os
import time
from collections import Counter
from datetime import timezone
from statistics import median

from sqlalchemy import func, select

from ..celery_app import celery
from ..config import get_settings
from ..core import audit as audit_trail
from ..core import settings_store
from ..core.jobs import ALL_QUEUES, MAX_WORKERS, MIN_WORKERS, POOL, QUEUES, backend, configured_concurrency
from ..db import session
from ..models import AuditEvent, Claim, Decision, Job, OutboxItem, Setting
from .paging import page, window


def _iso(d):
    return None if d is None else (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).isoformat()


def _h(a, b):
    a = a if a.tzinfo else a.replace(tzinfo=timezone.utc)
    b = b if b.tzinfo else b.replace(tzinfo=timezone.utc)
    return (b - a).total_seconds() / 3600


def metrics(include_eval: bool = False):
    with session() as s:
        q = select(Claim)
        if not include_eval:
            q = q.where(Claim.source != "eval_run")
        claims = s.execute(q).scalars().all()
        decisions = s.execute(select(Decision).where(Decision.actor != "system")).scalars().all()
        outbox = s.execute(select(OutboxItem)).scalars().all()
        by_status = Counter(c.status for c in claims)
        tat = [_h(c.received_at, c.decided_at) for c in claims if c.decided_at]
        auto = [(c.ready_at - c.received_at).total_seconds() for c in claims if c.ready_at]
        review = [(_h(c.opened_at, c.decided_at) * 60) for c in claims if c.opened_at and c.decided_at]
        overrides = [d for d in decisions if d.kind == "override"]
        flags = Counter(f for c in claims for f in (c.flags or []))
        deductions: Counter = Counter()
        for c in claims:
            for e in ((c.adjudication or {}).get("ledger") or {}).get("entries", []):
                deductions[e["rule"]] += float(e["amount"])
        assessed = [c for c in claims if c.stress is not None]
        return {
            "claims": len(claims), "by_status": dict(by_status),
            "turnaround_hours": {"median": median(tat) if tat else None, "p90": sorted(tat)[int(len(tat) * 0.9)] if tat else None},
            "automation_seconds": {"median": median(auto) if auto else None},
            "officer_minutes_per_claim": median(review) if review else None,
            "stable_share": (sum(1 for c in assessed if c.stress.get("stable")) / len(assessed)) if assessed else None,
            "decided_by_officer": len(decisions), "override_rate": (len(overrides) / len(decisions)) if decisions else None,
            "override_reasons": dict(Counter(d.reason_code or "other" for d in overrides)),
            "flags": dict(flags), "deductions_by_rule": {k: round(v) for k, v in deductions.most_common()},
            "cost_inr_per_claim": (sum(c.cost_inr or 0 for c in claims) / len(claims)) if claims else 0,
            "recommendations": dict(Counter(c.recommendation for c in claims if c.recommendation)),
            "core_sync": dict(Counter(o.status for o in outbox)),
        }


def outbox_items(status: str | None = None, q: str | None = None, since: str | None = None, until: str | None = None,
           before_id: int | None = None, limit: int = 100):
    with session() as s:
        def filt(qry, with_status=True):
            qry = window(qry, OutboxItem.created_at, since, until)
            if status and with_status:
                qry = qry.where(OutboxItem.status == status)
            if q:
                qry = qry.where(OutboxItem.claim_id.contains(q) | OutboxItem.request_id.contains(q) | OutboxItem.reference_number.contains(q))
            return qry
        qry, limit = page(filt(select(OutboxItem)), OutboxItem.id, before_id, limit)
        rows = s.execute(qry).scalars().all()
        total = s.execute(filt(select(func.count(OutboxItem.id)))).scalar() or 0
        counts = dict(s.execute(filt(select(OutboxItem.status, func.count()), with_status=False).group_by(OutboxItem.status)).all())
        items = [{"id": o.id, "claim_id": o.claim_id, "claim_pk": o.claim_pk, "version": o.decision_version, "request_id": o.request_id,
                  "payload": o.payload, "status": o.status, "attempts": o.attempts, "reference_number": o.reference_number,
                  "core_status": o.core_status, "last_error": o.last_error, "created_at": _iso(o.created_at),
                  "updated_at": _iso(o.updated_at)} for o in rows]
        return {"items": items, "total": total, "counts": counts, "next_before": rows[-1].id if len(rows) == limit else None}


def _celery_workers() -> list[dict] | None:
    """Live Celery workers (pool size, busy slots, queues). None when Celery is not the backend or no reply."""
    if backend() != "celery":
        return None
    try:
        insp = celery.control.inspect(timeout=1.0)
        stats = insp.stats() or {}
        active = insp.active() or {}
        queues = insp.active_queues() or {}
    except Exception:
        return []
    return [{"name": w, "pool": (st.get("pool") or {}).get("max-concurrency"), "busy": len(active.get(w) or []),
             "queues": sorted(q["name"] for q in queues.get(w) or []), "pid": st.get("pid")} for w, st in sorted(stats.items())]


def _db_workers() -> list[dict]:
    """Workers of the Postgres queue that reported in the last minute (each writes a heartbeat every 15 s)."""
    with session() as db:
        rows = db.execute(select(Setting).where(Setting.key.like("worker:%"))).scalars().all()
        running = [w for w in db.execute(select(Job.locked_by).where(Job.status == "running")).scalars() if w]
        out, stale = [], []
        for r in rows:
            v = (r.value or {}).get("v") or {}        # settings_store keeps values as {"v": ...}
            if time.time() - float(v.get("at") or 0) > 60:
                stale.append(r)
                continue
            host = v.get("host") or ""
            out.append({"name": v.get("name"), "pool": v.get("target"), "queues": v.get("queues") or [],
                        "busy": sum(1 for w in running if host and w.startswith(host))})
        for r in stale:                       # a worker that stopped: forget it after a day
            if time.time() - float(((r.value or {}).get("v") or {}).get("at") or 0) > 86400:
                db.delete(r)
    return sorted(out, key=lambda w: w["name"] or "")


def workers_state() -> dict:
    s = get_settings()
    with session() as db:
        counts = dict(db.execute(select(Job.status, func.count()).where(Job.status.in_(["queued", "running"])).group_by(Job.status)).all())
        by_kind = db.execute(select(Job.kind, Job.status, func.count()).where(Job.status.in_(["queued", "running"])).group_by(Job.kind, Job.status)).all()
        busy = sorted({w for w in db.execute(select(Job.locked_by).where(Job.status == "running")).scalars() if w})
    per_queue = {q: {"queued": 0, "running": 0} for q in ALL_QUEUES}
    for kind, st, n in by_kind:
        per_queue.setdefault(QUEUES.get(kind, "claims"), {"queued": 0, "running": 0})[st] += n
    saved = settings_store.get("worker_concurrency", None)
    return {"backend": backend(), "concurrency": configured_concurrency(), "default": s.worker_concurrency, "saved": saved is not None,
            "min": MIN_WORKERS, "max": MAX_WORKERS, "in_process": s.run_worker_in_process and backend() == "db",
            "this_process": {"host": POOL["host"], "alive": POOL["alive"], "target": POOL["target"]} if POOL["host"] else None,
            "celery_workers": _celery_workers(), "db_workers": _db_workers() if backend() == "db" else None, "queues": per_queue,
            "worker_mode": "on_demand" if os.getenv("WORKER_JOB") else "always",
            "queued": counts.get("queued", 0), "running": counts.get("running", 0), "busy_workers": busy}


def _resize_celery(target: int) -> None:
    """Grow or shrink every live worker's pool to the target (prefork pools support this without a restart)."""
    for w in _celery_workers() or []:
        cur = w.get("pool") or 0
        try:
            if target > cur:
                celery.control.pool_grow(target - cur, destination=[w["name"]])
            elif target < cur:
                celery.control.pool_shrink(cur - target, destination=[w["name"]])
        except Exception:
            pass


def set_concurrency(target: int, actor: str) -> dict:
    """Change the worker pool size everywhere (db workers re-read it within seconds; Celery pools resize now)."""
    before = configured_concurrency()
    settings_store.put("worker_concurrency", target)
    if backend() == "celery":
        _resize_celery(target)
    audit_trail.log("worker_concurrency_changed", actor=actor, detail={"from": before, "to": target})
    return workers_state()


def audit_events(actor: str | None = None, action: str | None = None, claim: str | None = None, q: str | None = None,
              since: str | None = None, until: str | None = None, before_id: int | None = None, limit: int = 100):
    with session() as s:
        def filt(qry, facets=True):
            qry = window(qry, AuditEvent.created_at, since, until)
            if facets and actor:
                qry = qry.where(AuditEvent.actor == actor)
            if facets and action:
                qry = qry.where(AuditEvent.action == action)
            if claim:
                pks = [claim] + list(s.execute(select(Claim.id).where(Claim.claim_id == claim)).scalars())
                qry = qry.where(AuditEvent.claim_pk.in_(pks))
            if q:
                qry = qry.where(AuditEvent.action.contains(q) | AuditEvent.actor.contains(q) | AuditEvent.claim_pk.contains(q))
            return qry
        qry, limit = page(filt(select(AuditEvent)), AuditEvent.id, before_id, limit)
        rows = s.execute(qry).scalars().all()
        total = s.execute(filt(select(func.count(AuditEvent.id)))).scalar() or 0
        actions = dict(s.execute(filt(select(AuditEvent.action, func.count()), facets=False).group_by(AuditEvent.action)).all())
        actors = dict(s.execute(filt(select(AuditEvent.actor, func.count()), facets=False).group_by(AuditEvent.actor)).all())
        pks = {r.claim_pk for r in rows} - {None}
        names = dict(s.execute(select(Claim.id, Claim.claim_id).where(Claim.id.in_(pks))).all()) if pks else {}
        events = [{"id": r.id, "claim_pk": r.claim_pk, "claim_id": names.get(r.claim_pk), "actor": r.actor, "action": r.action,
                   "detail": r.detail, "hash": r.hash, "prev_hash": r.prev_hash, "at": _iso(r.created_at)} for r in rows]
        return {"events": events, "total": total, "actions": actions, "actors": actors,
                "next_before": rows[-1].id if len(rows) == limit else None}
