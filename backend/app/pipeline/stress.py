"""Decision stress test: rerun adjudication with each plausible alternative reading.
If the result never changes, the doubt is harmless. If it does, the officer gets the
question with the largest rupee effect first.

Every trial is priced with the same fraud flags and doubts as the real decision, so the
only thing that differs is the one reading being tested. Each alternative carries plain
wording for the officer: what was read, what it might be instead, what would change, and
what to check."""
from __future__ import annotations

from datetime import timedelta

from ..core.facts import ClaimFacts
from ..rules.engine import adjudicate

ALT_CATEGORIES = ["non_payable", "consumables", "pharmacy", "diagnostics", "other"]
CATEGORY_NAMES = {
    "non_payable": "a non-payable item (not covered)",
    "consumables": "consumables",
    "pharmacy": "medicines",
    "diagnostics": "tests / diagnostics",
    "other": "other medical charges",
    "room_rent": "room rent",
    "nursing": "nursing",
    "doctor_visit": "doctor visits",
    "surgery": "surgery",
    "icu": "ICU",
}
DECISION_NAMES = {"approve": "Approve", "partial": "Approve in part", "query": "Raise a query", "reject": "Reject"}


def _cat(c: str) -> str:
    return CATEGORY_NAMES.get(c, c.replace("_", " "))


def _inr(v) -> str:
    return f"₹{abs(float(v)):,.0f}"


def _date(d) -> str:
    return d.strftime("%d %b %Y").lstrip("0")


def stress_test(facts: ClaimFacts, base, pack_version: str | None = None, flags=None, doubts=None) -> dict:
    alts = []

    def effect(r) -> str:
        delta = r.payable_amount - base.payable_amount
        parts = []
        if r.decision != base.decision:
            parts.append(f"the recommendation would change from “{DECISION_NAMES.get(base.decision, base.decision)}” "
                         f"to “{DECISION_NAMES.get(r.decision, r.decision)}”")
        if delta:
            parts.append(f"the payable amount would {'rise' if delta > 0 else 'fall'} by {_inr(delta)} "
                         f"(from {_inr(base.payable_amount)} to {_inr(r.payable_amount)})")
        return " and ".join(parts)

    def trial(label: str, title: str, read_as: str, mutate, check: str):
        f2 = facts.model_copy(deep=True)
        mutate(f2)
        try:
            r = adjudicate(f2, list(flags or []), extra_doubts=list(doubts or []), pack_version=pack_version)
        except Exception:
            return
        delta = r.payable_amount - base.payable_amount
        if delta == 0 and r.decision == base.decision:
            return
        question = f"{read_as} If so, {effect(r)}."
        alts.append({"label": label, "title": title, "question": question, "check": check,
                     "payable": float(r.payable_amount), "delta": float(delta), "decision": r.decision})

    # 1. Bill lines the model (or a default) classified: would another class change the money?
    for li in facts.line_items:
        if li.category_source in ("llm", "default"):
            for c in ALT_CATEGORIES:
                if c == li.category:
                    continue
                def m(f2, lid=li.id, c=c):
                    for x in f2.line_items:
                        if x.id == lid:
                            x.category = c
                trial(f"{li.id}:{c}", "Confirm the type of a bill item",
                      f"The bill line “{li.description}” ({_inr(li.amount)}) was treated as {_cat(li.category)}. "
                      f"It could instead be {_cat(c)}.", m,
                      f"Open the bill and confirm what “{li.description}” is.")

    # 2. Room days on the bill disagree with the admission/discharge dates.
    if facts.room.days and facts.stay_days and facts.room.days != facts.stay_days:
        def m(f2):
            f2.room.days = f2.stay_days
        trial("room_days", "Confirm the number of room days",
              f"The bill charges {facts.room.days} room day(s), but the admission and discharge dates give {facts.stay_days}. "
              f"The dates may be right.", m,
              "Compare the room-rent line on the bill with the admission and discharge dates.")

    # 3. Dates read one day early: shift admission AND discharge so the stay length is unchanged.
    #    Only date boundaries can then move the result (waiting periods, which rule version is in force).
    if facts.admission_date and facts.policy and facts.policy.first_policy_start_date:
        def m(f2):
            f2.admission_date = f2.admission_date + timedelta(days=1)
            if f2.discharge_date:
                f2.discharge_date = f2.discharge_date + timedelta(days=1)
        nxt = facts.admission_date + timedelta(days=1)
        trial("admission+1", "Confirm the admission date",
              f"The admission date was read as {_date(facts.admission_date)}. If the document actually says {_date(nxt)}, "
              f"a policy waiting period or rule date falls differently.", m,
              "Check the admission date printed on the discharge summary.")

    # 4. Network status unknown (M7): what the non-network co-pay would change if the hospital is outside the network.
    if facts.network is None:
        def m(f2):
            f2.network = False
        trial("network:false", "Set whether the hospital is in Starr's network",
              f"It is not known whether {facts.hospital or 'the hospital'} is in Starr's network, so no non-network "
              f"co-pay was applied. It may be outside the network.", m,
              "Check the hospital against Starr's network list, then set it on the claim page.")

    alts.sort(key=lambda a: -abs(a["delta"]))
    stable = not alts
    top = alts[0] if alts else None
    return {"stable": stable, "alternatives": alts[:8],
            "question": top["question"] if top else None,
            "title": top["title"] if top else None,
            "check": top["check"] if top else None,
            "max_delta": max((abs(a["delta"]) for a in alts), default=0)}
