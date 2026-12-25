"""Claims: the queue listing, one claim's full record, re-runs and deletes."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from ..core import audit, storage
from ..core.jobs import enqueue
from ..db import now
from ..models import AuditEvent, Claim, Decision, EventLog, File, Fingerprint, Job, OutboxItem, Page
from .errors import BadRequest, Conflict, NotFound
from .paging import parse_ts


def _age_hours(c: Claim) -> float:
    end = c.decided_at or datetime.now(timezone.utc)
    rec = c.received_at if c.received_at.tzinfo else c.received_at.replace(tzinfo=timezone.utc)
    end = end if end.tzinfo else end.replace(tzinfo=timezone.utc)
    return round((end - rec).total_seconds() / 3600, 2)


def summary(c: Claim) -> dict:
    stress = c.stress or {}
    return {"id": c.id, "claim_id": c.claim_id, "policy_number": c.policy_number, "claim_type": c.claim_type, "source": c.source,
            "status": c.status, "stage": c.stage, "progress": c.progress, "recommendation": c.recommendation,
            "payable_amount": c.payable_amount, "total_billed": c.total_billed, "patient_name": c.patient_name, "plan": c.plan,
            "flags": c.flags or [], "received_at": c.received_at.isoformat(), "decided_at": c.decided_at.isoformat() if c.decided_at else None,
            "age_hours": _age_hours(c), "stable": stress.get("stable"), "at_stake": stress.get("max_delta"),
            "error": c.error, "eval_run_id": c.eval_run_id}


def list_claims(db: Session, *, status: str | None = None, source: str | None = None, q: str | None = None,
                flagged: bool | None = None, include_eval: bool = False, limit: int = 200, since: str | None = None,
                until: str | None = None) -> dict:
    """since/until (ISO) filter on received_at: since inclusive, until exclusive."""
    stmt = select(Claim).order_by(Claim.received_at.desc()).limit(limit)
    if since:
        stmt = stmt.where(Claim.received_at >= parse_ts(since))
    if until:
        stmt = stmt.where(Claim.received_at < parse_ts(until))
    if status:
        stmt = stmt.where(Claim.status.in_(status.split(",")))
    if source:
        stmt = stmt.where(Claim.source.in_(source.split(",")))
    elif not include_eval:
        stmt = stmt.where(Claim.source != "eval_run")
    if q:
        like = f"%{q}%"
        stmt = stmt.where((Claim.claim_id.ilike(like)) | (Claim.patient_name.ilike(like)) | (Claim.policy_number.ilike(like)))
    rows = [summary(c) for c in db.execute(stmt).scalars()]
    # The officer's latest action on each decided claim, loaded in one query (shown in place of a bare "Decided").
    decided = [r["id"] for r in rows if r["status"] == "decided"]
    if decided:
        latest: dict[str, Decision] = {}
        for d in db.execute(select(Decision).where(Decision.claim_pk.in_(decided), Decision.actor != "system")
                            .order_by(Decision.version)).scalars():
            latest[d.claim_pk] = d
        for r in rows:
            d = latest.get(r["id"])
            r["action"] = d and {"kind": d.kind, "decision": d.decision, "payable_amount": d.payable_amount, "actor": d.actor,
                                 "system_decision": d.system_decision, "at": d.created_at.isoformat() if d.created_at else None}
    if flagged is not None:
        rows = [r for r in rows if bool(r["flags"]) == flagged]
    counts = dict(db.execute(select(Claim.status, func.count()).where(Claim.source != "eval_run").group_by(Claim.status)).all())
    return {"claims": rows, "counts": counts}


def get(db: Session, pk: str) -> Claim:
    c = db.get(Claim, pk)
    if not c:
        raise NotFound()
    return c


def claim_detail(db: Session, pk: str, officer: str | None) -> dict:
    """The full record of one claim. The first time an officer opens a ready claim is stamped (review time)."""
    c = get(db, pk)
    if officer and c.status == "ready" and not c.opened_at:
        # best effort: a busy database must never stop an officer from opening a claim
        try:
            stamped = db.execute(update(Claim).where(Claim.id == pk, Claim.opened_at.is_(None)).values(opened_at=now())).rowcount
            db.commit()
            if stamped:
                audit.log("opened", actor=officer, claim_pk=pk)
        except Exception:
            db.rollback()
        db.refresh(c)
    files = []
    for f in c.files:
        files.append({"id": f.id, "filename": f.filename, "mime": f.mime, "sha256": f.sha256, "size": f.size,
                      "pages": [{"id": p.id, "page_no": p.page_no, "page_type": p.page_type, "width": p.width, "height": p.height,
                                 "status": p.status, "reader": p.reader, "error": p.error, "reading": p.reading}
                                for p in sorted(f.pages, key=lambda p: p.page_no)]})
    decisions = db.execute(select(Decision).where(Decision.claim_pk == pk).order_by(Decision.version)).scalars().all()
    outbox = db.execute(select(OutboxItem).where(OutboxItem.claim_pk == pk).order_by(OutboxItem.id)).scalars().all()
    return {**summary(c), "facts": c.facts, "policy": c.policy, "fraud": c.fraud or [], "adjudication": c.adjudication,
            "stress": c.stress, "result": c.result, "agent": c.agent, "agent_review": bool(c.agent_review), "files": files, "cost_inr": c.cost_inr, "network": c.network, "network_source": c.network_source,
            "steps": [{"step": s.step, "status": s.status, "attempts": s.attempts, "latency_ms": s.latency_ms, "cost_inr": s.cost_inr,
                       "detail": s.detail, "error": s.error, "started_at": s.started_at.isoformat() if s.started_at else None}
                      for s in c.steps],
            "decisions": [{"version": d.version, "actor": d.actor, "kind": d.kind, "decision": d.decision, "payable_amount": d.payable_amount,
                           "reason": d.reason, "reason_code": d.reason_code, "pack": d.pack, "created_at": d.created_at.isoformat()}
                          for d in decisions],
            "outbox": [{"request_id": o.request_id, "version": o.decision_version, "status": o.status, "attempts": o.attempts,
                        "reference_number": o.reference_number, "core_status": o.core_status, "last_error": o.last_error}
                       for o in outbox]}


def progress(db: Session, pk: str) -> dict:
    c = get(db, pk)
    return {"status": c.status, "stage": c.stage, "progress": c.progress, "error": c.error,
            "steps": [{"step": s.step, "status": s.status, "latency_ms": s.latency_ms, "detail": s.detail, "error": s.error,
                       "attempts": s.attempts} for s in c.steps]}


def page_image(db: Session, page_id: str) -> bytes:
    p = db.get(Page, page_id)
    if not p:
        raise NotFound()
    return storage.get(p.image_key)


def original_file(db: Session, file_id: str) -> tuple[bytes, str, str]:
    f = db.get(File, file_id)
    if not f:
        raise NotFound()
    return storage.get(f.storage_key), f.mime, f.filename


def requeue(db: Session, c: Claim, from_step: str | None, fresh: bool, actor: str) -> None:
    """Reset the chosen steps to pending and queue the claim again. Page reads already done are reused unless
    from_step is read/render. (There is no model cache any more, so `fresh` is accepted for compatibility only.)"""
    pk = c.id
    for s in c.steps:
        if s.status in ("failed",) or (from_step and s.seq >= next((x.seq for x in c.steps if x.step == from_step), 99)):
            s.status = "pending"
    if from_step in ("read", "render"):
        for f in c.files:
            for p in f.pages:
                if from_step == "read" or p.status == "failed":
                    p.status = "pending"
    for f in c.files:
        for p in f.pages:
            if p.status == "failed":
                p.status = "pending"
    c.status, c.error = "queued", None
    db.commit()
    audit.log("retry", actor=actor, claim_pk=pk, detail={"from_step": from_step, "fresh": fresh})
    enqueue("process_claim", {"claim_pk": pk, "trigger": {"by": actor, "from_step": from_step}, **({"fresh": True} if fresh else {})})


def set_network(db: Session, pk: str, network: bool, actor: str) -> None:
    """The officer says whether the hospital is in Starr's network (M7: 15% co-pay outside it). The claim is priced
    again from reconcile: pages already read are reused, so no document is read twice."""
    c = get(db, pk)
    if c.status == "decided":
        raise Conflict("an officer has already decided this claim")
    if c.status in ("queued", "processing"):
        raise Conflict("the claim is being processed; try again when it is ready")
    before = c.network
    c.network, c.network_source = bool(network), "officer"
    db.commit()
    audit.log("network_set", actor=actor, claim_pk=pk, detail={"network": bool(network), "before": before})
    requeue(db, c, "reconcile", False, actor)


def request_agent_review(db: Session, pk: str, actor: str) -> dict:
    """Queue the optional AI agent review for a processed claim (again, if it already has one)."""
    c = get(db, pk)
    if not c.result:
        raise Conflict("the agent review is available once the claim has been processed")
    running = db.execute(select(Job.id).where(Job.kind == "agent_review", Job.status.in_(["queued", "running"]),
                                              Job.payload["claim_pk"].as_string() == pk)).first()
    if running:
        raise Conflict("an agent review is already running for this claim")
    c.agent_review = True
    db.commit()
    audit.log("agent_review_requested", actor=actor, claim_pk=pk)
    enqueue("agent_review", {"claim_pk": pk, "trigger": {"by": actor}}, max_attempts=1)
    return {"queued": True}


def retry(db: Session, pk: str, from_step: str | None, fresh: bool, actor: str) -> None:
    requeue(db, get(db, pk), from_step, fresh, actor)


def rerun(db: Session, ids: list[str], from_step: str, fresh: bool, actor: str) -> dict:
    """Process claims again from a step (default: re-read the documents). Claims an officer has already
    actioned, or that are being processed right now, are skipped."""
    if not ids or len(ids) > 500:
        raise BadRequest("select between 1 and 500 claims")
    done, skipped = [], []
    for pk in ids:
        c = db.get(Claim, pk)
        if not c:
            continue
        if c.status == "decided":
            skipped.append({"claim_id": c.claim_id, "reason": "an officer has already acted on it"}); continue
        if c.status in ("queued", "processing"):
            skipped.append({"claim_id": c.claim_id, "reason": "already being processed"}); continue
        requeue(db, c, from_step, fresh, actor)
        done.append(c.claim_id)
    return {"queued": done, "skipped": skipped}


def audit_trail(db: Session, pk: str) -> list[dict]:
    rows = db.execute(select(AuditEvent).where(AuditEvent.claim_pk == pk).order_by(AuditEvent.id)).scalars().all()
    return [{"id": r.id, "actor": r.actor, "action": r.action, "detail": r.detail, "hash": r.hash[:12], "prev": r.prev_hash[:12],
             "at": r.created_at.isoformat()} for r in rows]


def delete_claims(db: Session, ids: list[str], actor: str) -> dict:
    """Delete claims with their files, pages, steps, decisions, fingerprints, logs and pending jobs.
    Kept on purpose: the hash-chained audit trail (which records the deletion) and model-usage rows (spend history).
    Claims a worker is processing right now are skipped; delete them once they finish."""
    if not ids:
        raise BadRequest("no claims selected")
    if len(ids) > 500:
        raise BadRequest("delete at most 500 claims at a time")
    deleted, skipped = [], []
    for pk in dict.fromkeys(ids):
        c = db.get(Claim, pk)
        if not c:
            continue
        if c.status == "processing":
            skipped.append({"id": pk, "claim_id": c.claim_id, "reason": "processing right now"})
            continue
        info = {"claim_id": c.claim_id, "policy_number": c.policy_number, "status": c.status, "source": c.source,
                "recommendation": c.recommendation, "payable": c.payable_amount,
                "files": [{"name": f.filename, "sha256": f.sha256} for f in c.files]}
        locators = [f.storage_key for f in c.files] + list(db.execute(select(Page.image_key).where(Page.claim_pk == pk)).scalars())
        db.execute(delete(Page).where(Page.claim_pk == pk))
        for model in (Decision, Fingerprint, EventLog, OutboxItem):
            db.execute(delete(model).where(model.claim_pk == pk))
        db.execute(delete(Job).where(Job.subject == f"claim:{pk}", Job.status == "queued"))
        db.delete(c)            # files and step runs go with it (ORM cascade)
        db.commit()
        for prefix in (f"originals/{pk}", f"pages/{pk}"):
            storage.delete_prefix(prefix, locators)     # never raises: clean-up must not undo a committed delete
        audit.log("claim_deleted", actor=actor, claim_pk=pk, detail=info)
        deleted.append({"id": pk, "claim_id": c.claim_id})
    return {"deleted": deleted, "skipped": skipped}
