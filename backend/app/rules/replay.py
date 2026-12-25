"""Replay: re-price every assessed claim under a candidate rule version and list what would change.
Pure computation over saved facts: no model calls, no side effects (apart from an audit entry)."""
from __future__ import annotations

from sqlalchemy import select

from ..core import audit
from ..core.facts import ClaimFacts, FraudSignal
from ..db import session, use_scope
from ..models import Claim
from .engine import adjudicate


def replay(version: str, plan: str | None = None, include_eval: bool = True) -> dict:
    rows = []
    q = select(Claim).where(Claim.facts.is_not(None), Claim.adjudication.is_not(None))
    with session() as s:
        claims = list(s.execute(q).scalars().all())
    if include_eval:            # evaluation claims are kept in their own tables
        with use_scope("eval"), session() as s:
            claims += s.execute(q).scalars().all()
    seen = set()
    for c in sorted(claims, key=lambda c: c.received_at, reverse=True):
        key = (c.claim_id, c.source == "eval_run")
        if key in seen or (not include_eval and c.source == "eval_run"):
            continue
        seen.add(key)
        facts = ClaimFacts(**c.facts)
        if not facts.policy or (plan and facts.policy.plan != plan):
            continue
        flags = [FraudSignal(**f) for f in (c.fraud or [])]
        try:
            new = adjudicate(facts, flags, pack_version=version)
        except LookupError:
            continue
        old = c.adjudication
        rows.append({"claim_pk": c.id, "claim_id": c.claim_id, "plan": facts.policy.plan, "source": c.source,
                     "old": {"decision": old["decision"], "payable": float(old["payable_amount"]), "pack": old.get("pack")},
                     "new": {"decision": new.decision, "payable": float(new.payable_amount), "pack": new.pack},
                     "delta": float(new.payable_amount) - float(old["payable_amount"]),
                     "changed": new.decision != old["decision"] or float(new.payable_amount) != float(old["payable_amount"])})
    changed = [r for r in rows if r["changed"]]
    audit.log("rules_replayed", detail={"version": version, "claims": len(rows), "changed": len(changed)})
    return {"version": version, "claims": len(rows), "changed": len(changed),
            "total_delta": sum(r["delta"] for r in changed), "rows": sorted(rows, key=lambda r: (not r["changed"], r["claim_id"]))}
