"""Append-only, hash-chained audit log of every automated and human action."""
import hashlib
import json
import threading
import time
from datetime import timezone

from sqlalchemy import select

from ..db import now, session
from ..models import AuditEvent
from .auth import switched_by

_lock = threading.Lock()


def _digest(prev: str, claim_pk, actor: str, action: str, detail, ts) -> str:
    # hash in UTC, whatever zone the timestamp comes back in
    ts = ts.replace(tzinfo=timezone.utc) if not ts.tzinfo else ts.astimezone(timezone.utc)
    body = json.dumps({"prev": prev, "claim": claim_pk, "actor": actor, "action": action, "detail": detail,
                       "ts": ts.isoformat()}, sort_keys=True, default=str)
    return hashlib.sha256(body.encode()).hexdigest()


def log(action: str, *, actor: str = "system", claim_pk: str | None = None, detail: dict | None = None) -> None:
    if (by := switched_by.get()) and actor != by:          # done by an administrator switched into this account
        detail = {**(detail or {}), "switched_by": by}
    with _lock, session() as s:
        prev = s.execute(select(AuditEvent.hash).order_by(AuditEvent.id.desc()).limit(1)).scalar() or "0" * 64
        ts = now()
        s.add(AuditEvent(claim_pk=claim_pk, actor=actor, action=action, detail=detail, prev_hash=prev,
                         hash=_digest(prev, claim_pk, actor, action, detail, ts), created_at=ts))


def verify_chain() -> dict:
    """Checks both links (a deleted or reordered row) and contents (an edited row)."""
    t0 = time.perf_counter()
    with session() as s:
        rows = s.execute(select(AuditEvent).order_by(AuditEvent.id)).scalars().all()
        prev = "0" * 64
        for r in rows:
            if r.prev_hash != prev:
                return {"ok": False, "broken_at": r.id, "reason": "link", "count": len(rows)}
            if _digest(r.prev_hash, r.claim_pk, r.actor, r.action, r.detail, r.created_at) != r.hash:
                return {"ok": False, "broken_at": r.id, "reason": "content", "count": len(rows)}
            prev = r.hash
        return {"ok": True, "count": len(rows), "head": prev, "ms": round((time.perf_counter() - t0) * 1000)}
