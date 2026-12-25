"""Claim type and network status: two facts change request M7 prices by.

Claim type (M7 part 1). A claim is day-care when the discharge summary says "day care" / "day-care", or the patient
was admitted and discharged on the same date. Everything else is inpatient. Code decides, from the readings; the
model only copies what the page prints (admission_type, diagnosis, procedure, notes).

Network (M7 part 2). The sender's value wins (the test hook always sends one; an upload may). Otherwise the hospital
on the bill is looked up in the network hospital list kept under Settings. If it is still unknown the officer sets it
on the claim page; until then the non-network co-pay is not applied and the stress test shows what it would change."""
from __future__ import annotations

import re

from ..core import settings_store
from ..core.facts import ClaimFacts

DAY_CARE = re.compile(r"\bday[\s\-‐–]*care\b", re.I)
TEXT_FIELDS = ("admission_type", "diagnosis", "procedure", "notes")
HOSPITALS_KEY = "network_hospitals"     # settings table: list of hospital names empanelled with Starr


def _says_day_care(page) -> str | None:
    r = page["reading"]
    for name in TEXT_FIELDS:
        v = r.notes if name == "notes" else r.get(name)
        if v and DAY_CARE.search(str(v)):
            return str(v).strip()
    return None


def detect_claim_type(facts: ClaimFacts, pages: list[dict]) -> None:
    """Sets facts.claim_type and facts.claim_type_reason. pages: [{id, reading: PageReading}]."""
    for p in pages:
        if p["reading"].page_type != "discharge":
            continue
        said = _says_day_care(p)
        if said:
            facts.claim_type, facts.claim_type_reason = "daycare", f"discharge summary says “{said[:60]}”"
            return
    # the type of admission printed on the bill counts too (the brief names the discharge summary; a bill that says
    # "Day care" is the same statement from the hospital)
    for p in pages:
        if p["reading"].page_type == "bill" and p["reading"].get("admission_type") and DAY_CARE.search(str(p["reading"].get("admission_type"))):
            facts.claim_type, facts.claim_type_reason = "daycare", f"bill says “{str(p['reading'].get('admission_type'))[:60]}”"
            return
    if facts.admission_date and facts.discharge_date and facts.admission_date == facts.discharge_date:
        facts.claim_type, facts.claim_type_reason = "daycare", "admitted and discharged on the same date"
        return
    facts.claim_type = "inpatient"
    facts.claim_type_reason = (f"{facts.stay_days}-day stay" if facts.stay_days and facts.stay_days > 0
                               else "no day-care statement and no same-day discharge")


def _norm(s: str | None) -> str:
    s = re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())
    s = re.sub(r"\b(the|pvt|private|ltd|limited|hospitals?|clinic|centre|center|medical|and|&)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def network_hospitals() -> list[str]:
    try:
        return [h for h in (settings_store.get(HOSPITALS_KEY) or []) if str(h).strip()]
    except Exception:          # database not ready (tests without a settings table): no list
        return []


def save_network_hospitals(names: list[str]) -> list[str]:
    clean = sorted({re.sub(r"\s+", " ", str(n)).strip() for n in names if str(n).strip()}, key=str.lower)
    settings_store.put(HOSPITALS_KEY, clean)
    return clean


def in_network_list(hospital: str | None, names: list[str] | None = None) -> bool | None:
    """True when the bill's hospital is on the list. None (unknown) when there is no hospital or no list: a hospital
    missing from a list is not proof it is outside the network, so the officer decides."""
    h = _norm(hospital)
    names = network_hospitals() if names is None else names
    if not h or not names:
        return None
    for n in names:
        k = _norm(n)
        if k and (k == h or k in h or h in k):
            return True
    return None


def resolve_network(facts: ClaimFacts, given: bool | None, source: str | None) -> None:
    """Sets facts.network and facts.network_source: the sender's or officer's value first, then the hospital list."""
    if given is not None:
        facts.network, facts.network_source = given, source or "intake"
        return
    hit = in_network_list(facts.hospital)
    facts.network, facts.network_source = (True, "hospital list") if hit else (None, None)
