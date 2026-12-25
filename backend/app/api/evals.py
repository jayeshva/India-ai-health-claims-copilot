from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select

from ..ai.gateway import active_profile
from ..config import get_settings
from ..core import audit, storage
from ..core.auth import actor
from ..db import get_db, session, use_scope
from ..evals import datasets, runner
from ..models import Claim, EvalCase, EvalRun, Fingerprint
from ..services.claims import delete_claims
from ..services.paging import window

router = APIRouter(prefix="/api/evals", tags=["evals"])


@router.get("/datasets")
def list_datasets():
    return datasets.list_datasets()


class StartRun(BaseModel):
    dataset: str = "gold-20"
    profile: str | None = None
    pack_version: str | None = None
    label: str | None = None
    fresh: bool = False          # skip the model response cache for every call in this run
    agent_review: bool = False   # also run the AI agent on every case and compare it with the pipeline


@router.post("/runs")
def start(body: StartRun):
    try:
        rid = runner.start_run(body.dataset, body.profile or active_profile(), body.pack_version or None, body.label, body.fresh,
                               agent_review=body.agent_review)
    except FileNotFoundError as e:
        raise HTTPException(400, str(e) if "claim pack" in str(e) else f"dataset not found: {e}") from e
    return {"id": rid}


@router.get("/runs")
def runs(since: str | None = None, until: str | None = None, limit: int = 100):
    """Newest first, within the date window (started at)."""
    with session() as s:
        q = window(select(EvalRun), EvalRun.created_at, since, until)
        rows = s.execute(q.order_by(EvalRun.created_at.desc()).limit(max(1, min(limit, 500)))).scalars().all()
        return [{"id": r.id, "dataset": r.dataset, "label": r.label, "profile": r.profile, "pack_version": r.pack_version,
                 "fresh": bool(r.fresh), "status": r.status, "total": r.total, "done": r.done, "created_at": r.created_at.isoformat(),
                 "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                 "headline": {k: (r.metrics or {}).get(k) for k in ("decision_accuracy", "amount_exact_rate", "amount_mae",
                                                                     "field_f1_micro", "cost_inr_per_claim")}} for r in rows]


@router.get("/runs/{rid}")
def get_run(rid: str):
    with session() as s:
        if not s.get(EvalRun, rid):
            raise HTTPException(404)
    return runner.run_summary(rid)


@router.post("/runs/{rid}/cancel")
def cancel(rid: str):
    with session() as s:
        r = s.get(EvalRun, rid)
        r.status = "cancelled"
        for c in s.execute(select(EvalCase).where(EvalCase.run_id == rid, EvalCase.status == "queued")).scalars():
            c.status = "cancelled"
    return {"ok": True}


@router.get("/compare")
def compare(a: str, b: str):
    ra, rb = runner.run_summary(a), runner.run_summary(b)
    cb = {c["claim_id"]: c for c in rb["cases"]}
    rows = []
    for c in ra["cases"]:
        o = cb.get(c["claim_id"])
        ga, gb = c.get("got") or {}, (o or {}).get("got") or {}
        rows.append({"claim_id": c["claim_id"], "expected": c["expected"],
                     "a": {"decision": ga.get("decision"), "payable": ga.get("payable_amount"), "ok": (c.get("scores") or {}).get("amount_ok")},
                     "b": {"decision": gb.get("decision"), "payable": gb.get("payable_amount"), "ok": ((o or {}).get("scores") or {}).get("amount_ok")},
                     "changed": ga.get("decision") != gb.get("decision") or ga.get("payable_amount") != gb.get("payable_amount")})
    return {"a": {k: ra[k] for k in ("id", "dataset", "profile", "pack_version", "metrics")},
            "b": {k: rb[k] for k in ("id", "dataset", "profile", "pack_version", "metrics")}, "rows": rows}


class DeleteRuns(BaseModel):
    ids: list[str]


@router.post("/runs/delete")
def delete_runs(body: DeleteRuns, x_officer: str = Depends(actor)):
    """Delete eval runs with their scored cases, the claim copies each run created (files, pages, logs)
    and its duplicate-check fingerprints. The audit trail records the deletion; markdown/JSON reports are removed too."""
    if not body.ids:
        raise HTTPException(400, "no runs selected")
    done, skipped = [], []
    for rid in dict.fromkeys(body.ids):
        with session() as s:
            r = s.get(EvalRun, rid)
            if not r:
                continue
            if r.status == "running":
                skipped.append({"id": rid, "reason": "still running: cancel it first"})
                continue
            info = {"dataset": r.dataset, "label": r.label, "profile": r.profile, "pack_version": r.pack_version,
                    "metrics": {k: (r.metrics or {}).get(k) for k in ("decision_accuracy", "amount_exact_rate", "field_f1_micro")}}
        removed = 0
        with use_scope("eval"):              # the run's claims live in the separate eval tables
            with session() as s:
                pks = [c for (c,) in s.execute(select(Claim.id).where(Claim.eval_run_id == rid))]
            for i in range(0, len(pks), 400):
                db = next(get_db())
                try:
                    removed += len(delete_claims(db, pks[i:i + 400], x_officer)["deleted"])
                finally:
                    db.close()
            with session() as s:
                s.execute(delete(Fingerprint).where(Fingerprint.scope == rid))
        with session() as s:
            s.execute(delete(EvalCase).where(EvalCase.run_id == rid))
            r = s.get(EvalRun, rid)
            if r:
                s.delete(r)
        for ext in ("json", "md"):
            (get_settings().reports_dir / f"{rid}.{ext}").unlink(missing_ok=True)
            storage.mirror_delete(f"evals/reports/{rid}.{ext}")
        audit.log("eval_run_deleted", actor=x_officer, detail={"run": rid, "claims_removed": removed, **info})
        done.append({"id": rid, "claims_removed": removed})
    return {"deleted": done, "skipped": skipped}
