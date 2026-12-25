"""Operations routes: metrics, Starr core sync health, workers and the audit trail. Queries: services/operations.py."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..connectors.starr_soap import core
from ..core.audit import verify_chain
from ..core.jobs import MAX_WORKERS, MIN_WORKERS, enqueue
from ..services import operations as svc
from .ai import admin

router = APIRouter(prefix="/api", tags=["ops"])


@router.get("/metrics")
def metrics(include_eval: bool = False):
    return svc.metrics(include_eval)


@router.get("/core/outbox")
def outbox(status: str | None = None, q: str | None = None, since: str | None = None, until: str | None = None,
           before_id: int | None = None, limit: int = 100):
    return svc.outbox_items(status, q, since, until, before_id, limit)


class WorkersIn(BaseModel):
    concurrency: int = Field(ge=MIN_WORKERS, le=MAX_WORKERS)


@router.get("/ops/workers")
def get_workers():
    return svc.workers_state()


@router.put("/ops/workers")
def put_workers(body: WorkersIn, actor: str = Depends(admin)):
    return svc.set_concurrency(body.concurrency, actor)


@router.post("/core/sweep")
def sweep():
    enqueue("core_sweep", {})
    return {"ok": True}


@router.get("/core/health")
def core_health():
    c = core()
    return {"url": c.url, "stats": c.stats, "session_calls": c._calls, "has_session": bool(c._token)}


@router.get("/audit")
def audit_log(actor: str | None = None, action: str | None = None, claim: str | None = None, q: str | None = None,
              since: str | None = None, until: str | None = None, before_id: int | None = None, limit: int = 100):
    return svc.audit_events(actor, action, claim, q, since, until, before_id, limit)


@router.get("/audit/verify")
def audit_verify():
    """Walks the whole chain. Kept apart from the listing so paging stays cheap."""
    return verify_chain()
