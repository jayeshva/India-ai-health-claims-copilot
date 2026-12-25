"""Settings → Starr core: the SOAP connection, sending decisions, and the inbound hooks (admin only)."""
from __future__ import annotations

import time
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from ..connectors import starr_config
from ..connectors.base import CoreError
from ..connectors.starr_soap import StarrSoap, core
from ..core import audit
from ..db import session
from ..models import OutboxItem
from .ai import admin

router = APIRouter(prefix="/api/starr", tags=["starr"])


def _status() -> dict:
    c = core()
    with session() as s:
        counts = Counter(s.execute(select(OutboxItem.status)).scalars())
    return {"stats": c.stats, "has_session": bool(c._token), "session_calls": c._calls,
            "session_age_s": int(time.time() - c._born) if c._token else None,
            "last_sweep": starr_config.last_sweep_iso(), "outbox": dict(counts)}


@router.get("")
def get_starr():
    cfg = starr_config.public()
    base = cfg["public_base_url"].rstrip("/")
    return {"config": cfg, "status": _status(), "limits": starr_config.LIMITS,
            "hooks": {"submit_url": f"{base}/api/eval/claims", "status_url": f"{base}/api/eval/claims/{{id}}"}}


@router.put("")
def put_starr(body: dict, who: str = Depends(admin)):
    before = starr_config.public()
    try:
        cfg = starr_config.save(body)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from e
    changed = {k: {"from": before.get(k), "to": cfg.get(k)} for k in body if k != "password" and before.get(k) != cfg.get(k)}
    if body.get("password"):
        changed["password"] = "changed"
    audit.log("starr_settings_changed", actor=who, detail=changed)
    return get_starr()


@router.delete("/password")
def clear_password(who: str = Depends(admin)):
    starr_config.clear_password()
    audit.log("starr_settings_changed", actor=who, detail={"password": "reverted to environment"})
    return get_starr()


class TestIn(BaseModel):
    url: str | None = None
    username: str | None = None
    password: str | None = None        # blank: the saved one
    policy_number: str | None = None   # optional: also call GetPolicy


@router.post("/test")
def test_connection(body: TestIn):
    """Log in with the given (or saved) settings and optionally look up a policy. Nothing is saved."""
    client = StarrSoap(url=body.url or None, username=body.username or None, password=body.password or None, max_attempts=1)
    out: dict = {"url": client.url, "steps": []}
    t0 = time.time()
    try:
        client._login()
        out["steps"].append({"op": "Login", "ok": True, "ms": (client.last_exchange() or {}).get("duration_ms")})
        if body.policy_number:
            p = client.get_policy(body.policy_number.strip())
            out["steps"].append({"op": "GetPolicy", "ok": True, "ms": (client.last_exchange() or {}).get("duration_ms")})
            out["policy"] = {"policy_number": p.policy_number, "plan": p.plan_name, "member": p.member_name, "age": p.age,
                             "sum_insured": float(p.sum_insured)}
        out["ok"] = True
    except CoreError as e:
        out.update(ok=False, error=str(e)[:300])
    except Exception as e:
        out.update(ok=False, error=f"{type(e).__name__}: {e}"[:300])
    out["ms"] = int((time.time() - t0) * 1000)
    out["http"] = client.last_exchange()       # passwords and tokens are masked
    return out
