"""Plain-language summary of what the pipeline found on a claim.

Deterministic: written from the stored facts, ledger, fraud signals and stress test, never by a
model. Every sentence can be traced back to a field the officer can see in the workbench."""
from __future__ import annotations

from collections import defaultdict
from datetime import date

RULE_NAMES = {
    "waiting_period": "Waiting period", "non_payables": "Non-payable items", "room_rent_cap": "Room rent cap",
    "proportional_deduction": "Proportional deduction", "sub_limit": "Sub-limit", "co_pay": "Co-pay",
    "sum_insured_limit": "Sum insured limit", "rounding": "Rounding", "percent_cap": "Percentage cap",
    "exclude_category": "Excluded category", "initial_wait": "Initial 30-day waiting period",
    "specific_wait": "Specific-disease waiting period", "cataract_limit": "Cataract sub-limit",
}
FLAG_TEXT = {
    "duplicate_bill": "the same bill appears on another claim",
    "impossible_dates": "the dates on the documents cannot all be true",
    "total_mismatch": "the printed bill total does not match the sum of its lines",
    "name_age_mismatch": "the patient's name or age differs between documents and the policy",
}
DECISION_TEXT = {"approve": "Approve", "partial": "Approve in part", "reject": "Reject", "query": "Raise a query"}


def _inr(v) -> str:
    """₹1,39,300 style."""
    try:
        n = round(float(v or 0))
    except (TypeError, ValueError):
        return "₹—"
    sign, n = ("-" if n < 0 else ""), abs(n)
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return f"{sign}₹{s}"


def _d(v) -> str:
    if not v:
        return "unknown"
    try:
        return date.fromisoformat(str(v)[:10]).strftime("%d %b %Y")
    except ValueError:
        return str(v)


def _rule(name: str | None) -> str:
    base = (name or "").split(":")[0]
    return RULE_NAMES.get(base, base.replace("_", " ").capitalize())


def build_summary(c, pages: list, steps: list, decisions: list) -> dict:
    """c: Claim row. pages: Page rows. steps: StepRun rows. decisions: Decision rows (any order)."""
    f = c.facts or {}
    pol = c.policy or {}
    adj = c.adjudication or {}
    ledger = adj.get("ledger") or {}
    flags = c.fraud or []
    stress = c.stress or {}
    findings: list[dict] = []
    paras: list[dict] = []

    if c.status in ("queued", "processing") and not f:
        return {"ready": False, "headline": "Still processing", "paragraphs": [], "findings": [], "next_action": None,
                "stage": c.stage}

    # ---- documents ---------------------------------------------------
    types = defaultdict(int)
    hand = 0
    hindi = 0
    unread = 0
    for p in pages:
        types[p.page_type or "unread"] += 1
        r = p.reading or {}
        hand += bool(r.get("handwritten"))
        hindi += (r.get("language") or "").lower().startswith(("hi", "hindi"))
        unread += p.status not in ("done", "read")
    files = len(c.files or [])
    kinds = ", ".join(f"{n} {t.replace('_', ' ')}" for t, n in sorted(types.items(), key=lambda x: -x[1]))
    txt = f"Read {len(pages)} page(s) across {files} file(s): {kinds or 'none'}."
    if hand:
        txt += f" {hand} page(s) were handwritten" + (f", {hindi} in Hindi" if hindi else "") + "."
    if unread:
        txt += f" {unread} page(s) could not be read and need a manual look."
        findings.append({"kind": "documents", "severity": "high", "text": f"{unread} page(s) unread", "ref": "pages"})
    readers = sorted({p.reader for p in pages if p.reader})
    if readers:
        txt += f" Reader: {', '.join(readers)}."
    paras.append({"title": "Documents", "text": txt})

    # ---- patient and policy -----------------------------------------
    stay = ""
    if f.get("admission_date") and f.get("discharge_date"):
        try:
            nights = (date.fromisoformat(f["discharge_date"]) - date.fromisoformat(f["admission_date"])).days
            stay = f" ({nights} night{'s' if nights != 1 else ''})"
        except ValueError:
            pass
    txt = (f"{f.get('patient_name') or 'Unnamed patient'}"
           + (f", {f['patient_age']}" if f.get("patient_age") else "")
           + f", admitted to {f.get('hospital') or 'an unnamed hospital'} on {_d(f.get('admission_date'))}"
           + f" and discharged {_d(f.get('discharge_date'))}{stay} for {f.get('diagnosis') or 'an unrecorded diagnosis'}.")
    if f.get("is_accident"):
        txt += " The documents describe an accident, so waiting periods do not apply."
    if pol:
        txt += (f" Policy {pol.get('policy_number')} is a {pol.get('plan_name') or pol.get('plan')} plan for "
                f"{pol.get('member_name') or 'the member'} (age {pol.get('age') or '?'}), sum insured {_inr(pol.get('sum_insured'))},"
                f" first started {_d(pol.get('first_policy_start_date'))}.")
    else:
        txt += " The policy could not be fetched from the core system."
        findings.append({"kind": "policy", "severity": "high", "text": "Policy not available from core", "ref": "fetch_policy"})
    room = f.get("room") or {}
    if room.get("rate_per_day"):
        txt += f" Room: {room.get('room_type', 'normal')} at {_inr(room['rate_per_day'])}/day for {room.get('days') or '?'} day(s)."
    paras.append({"title": "Patient and policy", "text": txt})

    # ---- money path --------------------------------------------------
    billed = c.total_billed or 0
    payable = c.payable_amount or 0
    by_rule: dict[str, dict] = {}
    for e in ledger.get("entries") or []:
        k = e.get("rule") or "other"
        r = by_rule.setdefault(k, {"rule": k, "label": _rule(k), "clause": e.get("clause"), "amount": 0.0, "lines": 0, "reasons": []})
        r["amount"] += float(e.get("amount") or 0)
        r["lines"] += 1
        if e.get("reason") and len(r["reasons"]) < 3:
            r["reasons"].append(e["reason"])
    deductions = sorted((r for r in by_rule.values() if r["rule"] != "rounding" or r["amount"] >= 1), key=lambda r: -r["amount"])
    if adj:
        txt = f"Billed {_inr(billed)}."
        if deductions:
            txt += " " + "; ".join(
                f"{r['label']}{' §' + r['clause'] if r['clause'] else ''} took {_inr(r['amount'])}" for r in deductions) + "."
        else:
            txt += " No deductions applied."
        txt += f" Payable {_inr(payable)} ({adj.get('deduction_pct', 0)}% deducted) under rule pack {adj.get('pack')}."
        if ledger.get("stopped"):
            txt += " A rule stopped the whole claim, so nothing is payable."
        paras.append({"title": "Money", "text": txt})
        for r in deductions[:4]:
            if r["amount"] >= 1:
                findings.append({"kind": "deduction", "severity": "medium" if r["amount"] > 0.05 * max(billed, 1) else "low",
                                 "text": f"{r['label']}: −{_inr(r['amount'])}" + (f" (§{r['clause']})" if r["clause"] else ""),
                                 "ref": r["rule"]})
    else:
        paras.append({"title": "Money", "text": f"Billed {_inr(billed)}. The claim could not be priced, so no amount is recommended."})

    pt = f.get("printed_total")
    if pt and abs(float(pt) - float(billed)) >= 1:
        findings.append({"kind": "total", "severity": "medium",
                         "text": f"Printed total {_inr(pt)} differs from line sum {_inr(billed)}", "ref": "reconcile"})

    # ---- fraud -------------------------------------------------------
    if flags:
        txt = "Fraud checks raised " + str(len(flags)) + " signal(s): " + "; ".join(
            (FLAG_TEXT.get(x.get("flag"), x.get("flag")) + (f" ({x.get('linked_claim_id')})" if x.get("linked_claim_id") else ""))
            for x in flags) + "."
        for x in flags:
            findings.append({"kind": "fraud", "severity": x.get("severity", "high"), "text": x.get("message"), "ref": x.get("flag")})
    else:
        txt = "All four fraud checks passed: no duplicate bill, dates consistent, totals add up, names and ages match."
    paras.append({"title": "Fraud checks", "text": txt})

    # ---- notes, doubts, stress --------------------------------------
    notes = list(f.get("notes") or [])
    doubts = adj.get("doubts") or []
    open_q = []
    for n in notes:
        open_q.append(n)
        findings.append({"kind": "reading", "severity": "low", "text": n, "ref": "reconcile"})
    for d in doubts:
        open_q.append(d.replace("_", " "))
    alts = stress.get("alternatives") or []
    if alts:
        a = alts[0]
        open_q.append(f"{a.get('title', 'Please verify')}: {a['question']} {a.get('check', '')}".strip())
        findings.append({"kind": "stress", "severity": "medium",
                         "text": f"{a.get('title', 'Sensitive reading')}: changes payable by {_inr(abs(a['delta']))}" if a['delta'] else f"{a.get('title', 'Sensitive reading')}: changes the recommendation", "ref": "stress_test"})
    if stress:
        stab = ("The result held when each uncertain reading was flipped." if stress.get("stable")
                else f"{len(alts)} alternative reading(s) would change the result.")
        open_q.append(stab)
    if open_q:
        paras.append({"title": "Open questions", "text": " ".join(q if q.endswith(".") else q + "." for q in open_q)})

    # ---- officer ------------------------------------------------------
    human = [d for d in decisions if d.actor != "system"]
    if human:
        d = max(human, key=lambda x: x.version)
        verb = {"override": "overrode", "approve": "approved", "query": "queried", "reject": "rejected"}.get(d.kind, d.kind)
        paras.append({"title": "Officer", "text": f"{d.actor} {verb} on {d.created_at:%d %b %Y %H:%M}: {d.decision} {_inr(d.payable_amount)}"
                                                    + (f". Reason: {d.reason}" if d.reason else ".")})

    # ---- headline + next action ---------------------------------------
    dec = c.recommendation or "query"
    head = f"{DECISION_TEXT.get(dec, dec)}: {_inr(payable)} of {_inr(billed)}"
    if flags:
        head += f", with {len(flags)} fraud signal{'s' if len(flags) > 1 else ''}"
    elif deductions:
        head += f", mainly {deductions[0]['label'].lower()}"
    if dec == "query":
        nxt = "Resolve the flagged items with the hospital or member before paying."
    elif flags:
        nxt = "Check the fraud evidence before confirming."
    elif alts:
        nxt = "Confirm the sensitive reading on the source page, then approve."
    elif dec == "reject":
        nxt = "Confirm the stopping rule and send the rejection with the clause."
    else:
        nxt = "Check the deductions against the bill and approve."

    sev = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda x: sev.get(x["severity"], 3))
    total_ms = sum(s.latency_ms or 0 for s in steps)
    return {
        "ready": True, "headline": head, "decision": dec, "payable": payable, "billed": billed,
        "paragraphs": paras, "findings": findings, "next_action": nxt,
        "deductions": [{k: r[k] for k in ("rule", "label", "clause", "amount", "lines", "reasons")} for r in deductions],
        "processing": {"steps": len(steps), "total_ms": total_ms, "cost_inr": c.cost_inr or 0,
                       "failed": [s.step for s in steps if s.status == "failed"]},
    }
