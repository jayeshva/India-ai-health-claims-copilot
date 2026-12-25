"""GetPolicy is slow (2-6 s). Cache per policy number for the day, in the DB."""
from datetime import date

from ..core import settings_store, trace
from ..core.facts import PolicyRecord
from .starr_soap import core


def get_policy(policy_number: str, *, refresh: bool = False) -> PolicyRecord:
    key = f"policy:{policy_number}"
    hit = settings_store.get(key)
    if hit and not refresh and hit.get("day") == date.today().isoformat():
        trace.log("core", f"GetPolicy {policy_number} served from today's cache", data={"cache": "hit"})
        return PolicyRecord(**hit["policy"])
    p = core().get_policy(policy_number)
    settings_store.put(key, {"day": date.today().isoformat(), "policy": p.model_dump(mode="json")})
    return p
