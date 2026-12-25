"""Automated test hook. Contract kept exactly as specified; enabled with ENABLE_EVAL_API=true (or from Settings).

  POST /api/eval/claims {claim_id, policy_number, files: [url, ...], network}  ->  {status_url}
  GET  <status_url>  ->  {status: queued|processing|ready|failed, result: {decision, payable_amount, fields, fraud_flags}}

The download and processing run as queued jobs (pipeline/intake.py)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..connectors.starr_config import effective
from ..pipeline.intake import hook_status, queue_from_urls

router = APIRouter(prefix="/api/eval", tags=["eval-hook"])


class EvalClaimIn(BaseModel):
    claim_id: str
    policy_number: str
    files: list[str]
    network: bool | None = None
    claim_type: str | None = None
    fresh: bool = False   # optional extra: skip the model response cache. Omitted = contract behaviour unchanged.


def _guard():
    if not effective()["eval_hook"]:
        raise HTTPException(404, "eval API disabled")


@router.post("/claims")
def submit(body: EvalClaimIn, fresh: bool = False):
    """`fresh` may also be given as a query flag (?fresh=true), so the JSON body can stay exactly as specified."""
    _guard()
    if not body.files:
        raise HTTPException(400, "files required")
    pk = queue_from_urls(body.claim_id, body.policy_number, body.files, network=body.network, claim_type=body.claim_type,
                         fresh=body.fresh or fresh)
    return {"status_url": f"{effective()['public_base_url'].rstrip('/')}/api/eval/claims/{pk}", "id": pk}


@router.get("/claims/{pk}")
def status(pk: str):
    _guard()
    out = hook_status(pk)
    if out is None:
        raise HTTPException(404)
    return out
