"""The officer's dashboard: what is waiting, what needs care, and their own work. No cost or system figures."""
from __future__ import annotations

from datetime import timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select

from ..core.auth import require_user
from ..db import now, session
from ..models import Claim, Decision, User

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])
LIVE = ("upload", "dataset", "eval_hook")


def _aw(d):
    return None if d is None else (d if d.tzinfo else d.replace(tzinfo=timezone.utc))


def _iso(d):
    return None if d is None else _aw(d).isoformat()


@router.get("/officer")
def officer_dashboard(u: User = Depends(require_user)):
    t = now()
    day0 = t.replace(hour=0, minute=0, second=0, microsecond=0)
    week0 = t - timedelta(days=7)
    with session() as s:
        open_ = s.execute(select(Claim).where(Claim.source.in_(LIVE), Claim.status.in_(["queued", "processing", "ready", "failed"]))).scalars().all()
        ready = [c for c in open_ if c.status == "ready"]
        mine = s.execute(select(Decision).where(Decision.actor == u.email, Decision.created_at >= week0)
                         .order_by(Decision.created_at.desc())).scalars().all()
        team_today = s.execute(select(Decision).where(Decision.actor != "system", Decision.created_at >= day0)).scalars().all()
        pks = {d.claim_pk for d in mine[:10]}
        cmap = {c.id: c for c in s.execute(select(Claim).where(Claim.id.in_(pks))).scalars()} if pks else {}

        def age_h(c):
            return round((t - _aw(c.received_at)).total_seconds() / 3600, 1)

        def row(c):
            st = c.stress or {}
            return {"id": c.id, "claim_id": c.claim_id, "patient": c.patient_name, "recommendation": c.recommendation,
                    "payable_amount": c.payable_amount, "total_billed": c.total_billed, "flags": c.flags or [],
                    "needs_checking": st.get("stable") is False, "received_at": _iso(c.received_at), "age_hours": age_h(c), "opened": bool(c.opened_at)}

        flagged = [c for c in ready if c.flags]
        unstable = [c for c in ready if (c.stress or {}).get("stable") is False]
        rec = {}
        for c in ready:
            rec[c.recommendation or "unknown"] = rec.get(c.recommendation or "unknown", 0) + 1
        mine_today = [d for d in mine if _aw(d.created_at) >= day0]
        by_kind = {}
        for d in mine:
            by_kind[d.kind] = by_kind.get(d.kind, 0) + 1
        tta = []
        for d in mine:
            c = cmap.get(d.claim_pk) or s.get(Claim, d.claim_pk)
            if c and c.received_at:
                tta.append((_aw(d.created_at) - _aw(c.received_at)).total_seconds() / 3600)
        # oldest first: fair queue order; flagged ones are highlighted, not jumped ahead
        next_up = sorted(ready, key=lambda c: _aw(c.received_at))[:8]
        return {
            "user": {"name": u.name, "email": u.email},
            "queue": {"ready": len(ready), "processing": sum(c.status in ("queued", "processing") for c in open_),
                      "failed": sum(c.status == "failed" for c in open_), "flagged": len(flagged), "needs_checking": len(unstable),
                      "oldest_hours": max((age_h(c) for c in ready), default=0), "over_24h": sum(age_h(c) > 24 for c in ready),
                      "by_recommendation": rec, "billed_waiting": round(sum(c.total_billed or 0 for c in ready), 2)},
            "mine": {"today": len(mine_today), "week": len(mine), "by_kind": by_kind,
                     "overrides_week": by_kind.get("override", 0),
                     "median_hours_to_act": round(sorted(tta)[len(tta) // 2], 1) if tta else None},
            "team_today": len(team_today),
            "next_up": [row(c) for c in next_up],
            "flagged": [row(c) for c in sorted(flagged, key=lambda c: _aw(c.received_at))[:6]],
            "recent": [{"claim_pk": d.claim_pk, "claim_id": (cmap.get(d.claim_pk).claim_id if cmap.get(d.claim_pk) else None),
                        "patient": (cmap.get(d.claim_pk).patient_name if cmap.get(d.claim_pk) else None), "kind": d.kind,
                        "decision": d.decision, "payable_amount": d.payable_amount, "reason": d.reason, "at": _iso(d.created_at)} for d in mine[:8]],
        }
