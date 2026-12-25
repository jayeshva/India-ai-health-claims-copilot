"""Processing logs, job history, claim summaries and the latency/cost dashboard. Queries: services/observability.py."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..core.auth import actor
from ..services import observability as svc

router = APIRouter(prefix="/api", tags=["observability"])


@router.get("/claims/{pk}/logs")
def claim_logs(pk: str, run: int | None = None, limit: int = 3000):
    """The processing log of one run of the claim (default: the latest), plus the list of all runs to pick from."""
    return svc.claim_logs(pk, run, limit)


@router.get("/claims/{pk}/summary")
def claim_summary(pk: str):
    return svc.claim_summary(pk)


@router.get("/jobs")
def list_jobs(kind: str | None = None, status: str | None = None, q: str | None = None, since: str | None = None,
              until: str | None = None, before_id: int | None = None, limit: int = 100):
    return svc.list_jobs(kind, status, q, since, until, before_id, limit)


@router.get("/jobs/{job_id}")
def get_job(job_id: int):
    return svc.get_job(job_id)


@router.post("/jobs/{job_id}/retry")
def retry_job(job_id: int, x_officer: str = Depends(actor)):
    return svc.retry_job(job_id, x_officer)


@router.get("/observability")
def observability(days: int = 14, include_eval: bool = True):
    return svc.dashboard(days, include_eval)
