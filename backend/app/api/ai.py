import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from ..ai import catalog, connections
from ..ai.gateway import (
    CUSTOM_KEY,
    OVERRIDES_KEY,
    Gateway,
    active_profile,
    list_profiles,
    profiles_dir,
    raw_profile,
    reset_gateways,
)
from ..core import audit, settings_store
from ..core.auth import require_admin
from ..db import session, use_scope
from ..models import AICall

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/profiles")
def profiles():
    active = active_profile()
    out = []
    for p in list_profiles():
        try:
            d = Gateway(p["profile"]).describe()
        except Exception as e:
            d = {"error": str(e)}
        out.append({**p, **d, "active": p["profile"] == active})
    return {"active": active, "profiles": out}


class Activate(BaseModel):
    profile: str


@router.post("/profiles/activate")
def activate(body: Activate, u=Depends(require_admin)):
    who = u.email
    names = [p["profile"] for p in list_profiles()]
    if body.profile not in names:
        raise HTTPException(404, "unknown profile")
    settings_store.put("ai_profile", body.profile)
    reset_gateways()
    audit.log("ai_profile_activated", actor=who, detail={"profile": body.profile})
    return {"active": body.profile}


@router.get("/usage")
def usage():
    """Model usage grouped by provider, model, task and status: live and evaluation calls together."""
    q = (select(AICall.provider, AICall.model, AICall.task, AICall.status, func.count(), func.sum(AICall.cost_inr),
                func.sum(AICall.latency_ms), func.sum(AICall.input_tokens), func.sum(AICall.output_tokens))
         .group_by(AICall.provider, AICall.model, AICall.task, AICall.status))
    acc: dict = {}
    for scope in ("live", "eval"):
        with use_scope(scope), session() as s:
            for r in s.execute(q).all():
                a = acc.setdefault(r[:4], [0, 0.0, 0, 0, 0])
                for i, v in enumerate(r[4:]):
                    a[i] += v or 0
    return [{"provider": k[0], "model": k[1], "task": k[2], "status": k[3], "calls": a[0], "cost_inr": round(a[1], 2),
             "avg_latency_ms": round(a[2] / a[0]) if a[0] else 0, "input_tokens": a[3], "output_tokens": a[4]} for k, a in acc.items()]


# ======================= connections (credentials) =======================



def admin(u=Depends(require_admin)) -> str:
    """Settings changes: signed-in administrators only. Returns their email for the audit log."""
    return u.email


@router.get("/connections")
def list_connections():
    return {"types": {k: {"label": v["label"], "adapter": v["adapter"], "multi": v.get("multi", False), "default_region": v["default_region"],
                          "region_locked": bool(v.get("region_from")),
                          "help": v["help"]} for k, v in connections.TYPES.items()},
            "regions": connections.REGIONS, "admin_required": False,
            "connections": [connections.describe(n) for n in connections.all_names()]}


class ConnectionIn(BaseModel):
    type: str | None = None
    label: str | None = None
    region: str | None = None
    values: dict = {}
    secrets: dict = {}
    clear: list[str] = []


@router.put("/connections/{name}")
def save_connection(name: str, body: ConnectionIn, who: str = Depends(admin)):
    try:
        d = connections.upsert(name, type_=body.type, label=body.label, region=body.region, values=body.values,
                               secrets=body.secrets, clear=body.clear)
    except (ValueError, KeyError) as e:
        raise HTTPException(400, str(e)) from e
    reset_gateways()
    audit.log("ai_connection_saved", actor=who, detail={"connection": name, "fields": sorted([*body.values, *body.secrets]),
                                                       "cleared": body.clear, "region": body.region})   # never log secret values
    return d


@router.delete("/connections/{name}")
def delete_connection(name: str, who: str = Depends(admin)):
    connections.remove(name)
    reset_gateways()
    audit.log("ai_connection_removed", actor=who, detail={"connection": name})
    return {"ok": True}


@router.get("/connections/{name}/models")
def connection_models(name: str):
    try:
        return {"models": catalog.list_models(name)}
    except Exception as e:
        raise HTTPException(400, f"could not list models: {str(e)[:300]}") from e


class TestIn(BaseModel):
    model: str


@router.post("/connections/{name}/test")
def test_connection(name: str, body: TestIn, who: str = Depends(admin)):
    r = catalog.test(name, body.model)
    audit.log("ai_connection_tested", actor=who, detail={"connection": name, "model": body.model, "ok": r["ok"]})
    return r


# ======================= profiles: model choice and routing =======================
@router.get("/profiles/{name}")
def get_profile(name: str):
    raw, origin = raw_profile(name)
    ov = settings_store.get(OVERRIDES_KEY, None) or {}
    return {"profile": name, "origin": origin, "raw": raw, "overrides": ov.get(name, {}), "effective": Gateway(name).describe()}


class OverridesIn(BaseModel):
    providers: dict = {}          # {provider_name: {"model": "...", "connection": "..."}}
    tasks: dict = {}              # {task: {"provider": "...", "fallback": [...]}}


@router.put("/profiles/{name}/overrides")
def save_overrides(name: str, body: OverridesIn, who: str = Depends(admin)):
    raw, _ = raw_profile(name)
    for pname in body.providers:
        if pname not in raw.get("providers", {}):
            raise HTTPException(400, f"profile has no provider {pname}")
    allp = set(raw.get("providers", {}))
    for t, r in body.tasks.items():
        if r.get("provider") not in allp or any(f not in allp for f in r.get("fallback", [])):
            raise HTTPException(400, f"task {t} routes to an unknown provider")
    ov = settings_store.get(OVERRIDES_KEY, None) or {}
    ov[name] = {"providers": body.providers, "tasks": body.tasks}
    settings_store.put(OVERRIDES_KEY, ov)
    reset_gateways()
    audit.log("ai_profile_changed", actor=who, detail={"profile": name, **ov[name]})
    return get_profile(name)


class CustomProfileIn(BaseModel):
    description: str = ""
    allowed_regions: list[str] = ["india", "local"]
    providers: dict                # {name: {"connection": "...", "model": "...", "inr_per_1m_input": 0, ...}}
    tasks: dict                    # {task: {"provider": "...", "fallback": [...]}}


@router.put("/custom-profiles/{name}")
def save_custom(name: str, body: CustomProfileIn, who: str = Depends(admin)):
    if not re.fullmatch(r"[a-z0-9\-]{2,40}", name) or (profiles_dir() / f"{name}.yaml").exists():
        raise HTTPException(400, "name must be 2-40 of a-z, 0-9, - and not clash with a file profile")
    for pname, p in body.providers.items():
        if not connections.get_type(p.get("connection", "")):
            raise HTTPException(400, f"{pname}: unknown connection")
        if not p.get("model"):
            raise HTTPException(400, f"{pname}: choose a model")
    for t, r in body.tasks.items():
        if r.get("provider") not in body.providers:
            raise HTTPException(400, f"task {t}: choose a provider")
    c = settings_store.get(CUSTOM_KEY, None) or {}
    prev = c.get(name, {})
    c[name] = {"profile": name, "version": int(prev.get("version", 0)) + 1, "description": body.description,
               "allowed_regions": body.allowed_regions, "retries": 2, "providers": body.providers, "tasks": body.tasks}
    settings_store.put(CUSTOM_KEY, c)
    reset_gateways()
    audit.log("ai_custom_profile_saved", actor=who, detail={"profile": name, "version": c[name]["version"]})
    return c[name]


@router.delete("/custom-profiles/{name}")
def delete_custom(name: str, who: str = Depends(admin)):
    if active_profile() == name:
        raise HTTPException(400, "activate another profile first")
    c = settings_store.get(CUSTOM_KEY, None) or {}
    c.pop(name, None)
    settings_store.put(CUSTOM_KEY, c)
    reset_gateways()
    audit.log("ai_custom_profile_deleted", actor=who, detail={"profile": name})
    return {"ok": True}
