"""Transactional outbox: the decision and its outbox row are written together; a worker sends,
stores the reference number, and reconciles with GetClaimStatus. A sweep retries anything stuck."""
from __future__ import annotations

import hashlib
from datetime import timedelta

from sqlalchemy import select

from ..core import audit, trace
from ..core.jobs import enqueue, handler
from ..db import now, session
from ..models import OutboxItem
from .base import CoreError
from .starr_config import effective
from .starr_soap import core


def request_id(claim_id: str, version: int) -> str:
    return "CP-" + hashlib.sha256(f"{claim_id}:v{version}".encode()).hexdigest()[:24]


def add_to_outbox(s, *, claim_pk: str, claim_id: str, version: int, decision: str, payable: int, remarks: str) -> OutboxItem:
    rid = request_id(claim_id, version)
    item = OutboxItem(claim_pk=claim_pk, claim_id=claim_id, decision_version=version, request_id=rid,
                      payload={"decision": decision, "payable": int(payable), "remarks": remarks})
    s.add(item)
    return item


@handler("core_sync")
def core_sync(payload: dict) -> None:
    if not effective()["sending"]:
        trace.log("core", "Sending to Starr is paused (Settings → Starr core); the decision waits in the outbox",
                  step="core_sync", level="warn", data={"outbox_id": payload.get("outbox_id")})
        return
    with session() as s:
        item = s.get(OutboxItem, payload["outbox_id"])
        if not item or item.status in ("confirmed",):
            return
        item.attempts += 1
        p = item.payload
        try:
            if item.status in ("pending", "failed"):
                r = core().submit_decision(item.claim_id, p["decision"], p["payable"], p["remarks"], item.request_id)
                item.reference_number = r.get("ReferenceNumber")
                item.core_status = r.get("Status")
                item.status = "sent"
            st = core().get_status(item.claim_id)
            item.core_status = st.get("Status")
            core_amt = int(float(st.get("PayableAmount") or 0))
            same_ref = not item.reference_number or st.get("ReferenceNumber") == item.reference_number
            item.status = "confirmed" if core_amt == int(p["payable"]) and same_ref else "mismatch"
            item.last_error = None if item.status == "confirmed" else f"core shows {st}"
        except CoreError as e:
            item.last_error = str(e)
            if e.code in ("INVALID_REQUEST", "POLICY_NOT_FOUND"):
                item.status = "failed"
            else:
                item.next_attempt_at = now() + timedelta(seconds=min(30 * 2 ** item.attempts, 1800))
                raise
        finally:
            trace.log("core", f"Starr sync {item.request_id[:12]}: {item.status}" + (f" ({item.last_error})" if item.last_error else ""),
                      claim_pk=item.claim_pk, step="core_sync", level="info" if item.status == "confirmed" else "warn",
                      data={"reference": item.reference_number, "core_status": item.core_status, "attempt": item.attempts})
            audit.log("core_sync", claim_pk=item.claim_pk, detail={"request_id": item.request_id, "status": item.status,
                                                                    "reference": item.reference_number, "error": item.last_error})


@handler("core_sweep")
def core_sweep(payload: dict) -> None:
    """Scheduled: re-enqueue anything unsent, failed-retryable or mismatched."""
    with session() as s:
        stuck = s.execute(select(OutboxItem).where(OutboxItem.status.in_(["pending", "sent", "mismatch"]),
                                                   OutboxItem.next_attempt_at <= now())).scalars().all()
        ids = [i.id for i in stuck]
    for i in ids:
        enqueue("core_sync", {"outbox_id": i}, max_attempts=5)
