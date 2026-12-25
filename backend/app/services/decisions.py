"""The officer's decision on a claim: a new decision version, and the message to the Starr core system in the same
transaction (the transactional outbox). A worker then delivers it (connectors/outbox.py)."""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..connectors.outbox import add_to_outbox
from ..core import audit, trace
from ..core.jobs import enqueue
from ..db import now
from ..models import Claim, Decision
from .errors import BadRequest

ACTIONS = ("approve", "override", "query", "reject")
DECISIONS = ("approve", "partial", "reject", "query")


@dataclass
class DecisionIn:
    action: str                          # approve | override | query | reject
    reason: str                          # the officer's message: sent to Starr as the remarks
    decision: str | None = None          # override only
    payable_amount: float | None = None  # override only
    reason_code: str | None = None
    push_to_core: bool = True


def resolve(c: Claim, body: DecisionIn) -> tuple[str, float]:
    """What the action means for this claim: (decision, payable)."""
    if body.action == "approve":
        return c.recommendation, c.payable_amount or 0
    if body.action == "override":
        if body.decision not in DECISIONS or body.payable_amount is None:
            raise BadRequest("override needs decision and payable_amount")
        return body.decision, body.payable_amount
    if body.action == "reject":
        return "reject", 0
    return "query", c.payable_amount or 0


def record_decision(db: Session, pk: str, body: DecisionIn, officer: str) -> int:
    """Record the officer's decision and queue its delivery to Starr. Returns the decision version."""
    c = db.get(Claim, pk)
    if not c or c.status not in ("ready", "decided"):
        raise BadRequest("claim not ready")
    if body.action not in ACTIONS:
        raise BadRequest("bad action")
    body.reason = (body.reason or "").strip()
    if len(body.reason) < 3:
        raise BadRequest("a message from the officer is required for every decision")
    decision, payable = resolve(c, body)
    version = (db.execute(select(func.max(Decision.version)).where(Decision.claim_pk == pk)).scalar() or 0) + 1
    adj = c.adjudication or {}
    db.add(Decision(claim_pk=pk, version=version, actor=officer, kind=body.action, decision=decision, payable_amount=float(payable),
                    system_decision=c.recommendation, system_payable=c.payable_amount, reason=body.reason,
                    reason_code=body.reason_code, pack=adj.get("pack"), profile=c.profile))
    c.status, c.decided_at = "decided", now()
    outbox_id = None
    if body.push_to_core and c.source != "eval_run":
        remarks = body.reason or "; ".join(adj.get("reasons", []))[:400] or "Payable as per policy"
        item = add_to_outbox(db, claim_pk=pk, claim_id=c.claim_id, version=version, decision=decision,
                             payable=int(round(payable)), remarks=remarks)
        db.flush()
        outbox_id = item.id
    db.commit()     # decision + outbox row in ONE transaction
    system = [c.recommendation, c.payable_amount]
    audit.log(f"officer_{body.action}", actor=officer, claim_pk=pk,
              detail={"version": version, "decision": decision, "payable": payable, "system": system,
                      "reason": body.reason, "reason_code": body.reason_code})
    trace.log("decision", f"Officer {officer} {body.action}: {decision} ₹{payable:,.0f} (version {version})"
              + (f"; reason: {body.reason}" if body.reason else ""), claim_pk=pk, step="review",
              data={"officer": officer, "action": body.action, "system": system, "reason_code": body.reason_code,
                    "pushed_to_core": bool(outbox_id)})
    if outbox_id:
        enqueue("core_sync", {"outbox_id": outbox_id}, max_attempts=6)
    return version
