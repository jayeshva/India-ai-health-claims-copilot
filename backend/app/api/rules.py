"""Claim-pack versions, diff and replay: see the impact of a rule change before it goes live."""
from __future__ import annotations

import difflib
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..ai.providers.base import ADAPTERS
from ..config import get_settings
from ..core import audit
from ..core.auth import actor
from ..core.facts import CLAIM_TYPES
from ..fraud.base import DETECTORS
from ..pipeline import claim_type
from ..rules import packs
from ..rules.base import RULES
from ..rules.replay import replay as run_replay

router = APIRouter(prefix="/api/rules", tags=["rules"])


@router.get("/packs")
def list_packs():
    today = date.today()
    live = set()
    for p in packs.load_all():
        try:
            live.add(packs.select(p.plan, today).key)
        except LookupError:
            pass

    def state(p) -> str:
        if p.status == "draft":
            return "draft"
        if p.key in live:
            return "live"
        if p.status == "active" and p.effective_from > today:
            return "scheduled"
        return "superseded" if p.status in ("active", "retired") else p.status
    return [{"key": p.key, "state": state(p), "plan": p.plan, "version": p.version, "status": p.status,
             "effective_from": p.effective_from.isoformat(), "effective_to": p.effective_to.isoformat() if p.effective_to else None,
             "applies_by": p.applies_by, "changelog": p.changelog, "rules": p.rules, "decision": p.decision,
             "path": p.path, "content_hash": p.content_hash, "source": p.source or None,
             "required_documents": p.required_documents} for p in packs.load_all()]


@router.get("/registry")
def registry():
    return {"rules": RULES.names(), "fraud_detectors": DETECTORS.names(), "provider_adapters": ADAPTERS.names(),
            "claim_types": CLAIM_TYPES}


class HospitalsIn(BaseModel):
    hospitals: list[str]


@router.get("/network-hospitals")
def get_network_hospitals():
    """Hospitals empanelled with Starr. A bill from one of them is a network claim when the sender did not say (M7)."""
    return {"hospitals": claim_type.network_hospitals()}


@router.put("/network-hospitals")
def put_network_hospitals(body: HospitalsIn, x_officer: str = Depends(actor)):
    saved = claim_type.save_network_hospitals(body.hospitals)
    audit.log("network_hospitals_saved", actor=x_officer, detail={"count": len(saved)})
    return {"hospitals": saved}


@router.get("/policies/{plan}")
def policy(plan: str):
    return packs.load_policy(plan)


@router.get("/diff")
def diff(a: str, b: str):
    base = get_settings().config_dir / "claim_packs"
    pa, pb = packs.find(a), packs.find(b)
    if not pa or not pb:
        raise HTTPException(404, "pack not found")
    ta = (base / pa.path).read_text().splitlines()
    tb = (base / pb.path).read_text().splitlines()
    return {"diff": "\n".join(difflib.unified_diff(ta, tb, a, b, lineterm=""))}


@router.post("/reload")
def reload():
    packs.reload()
    audit.log("rules_reloaded", detail={"packs": [p.key for p in packs.load_all()]})
    return {"packs": len(packs.load_all())}


class Replay(BaseModel):
    version: str                     # candidate version, e.g. "1.1.0"
    plan: str | None = None
    include_eval: bool = True


@router.post("/replay")
def replay(body: Replay):
    """Re-price every assessed claim under the candidate version and list what would change."""
    return run_replay(body.version, body.plan, body.include_eval)
