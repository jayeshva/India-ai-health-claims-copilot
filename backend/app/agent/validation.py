"""Checks on what the model returns: shape validation of each reply, and the verify-node checks of a final answer
against the facts the tools returned."""
from __future__ import annotations

from ..evals.metrics import FIELDS, FLAGS
from .constants import CONFIDENCE_LEVELS, DECISIONS
from .tools import TOOLS


def valid_final(f: dict) -> dict:
    if not isinstance(f, dict) or f.get("decision") not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}")
    pay = float(f.get("payable_amount") or 0)
    if pay < 0:
        raise ValueError("payable_amount must not be negative")
    fields = f.get("fields") or {}
    return {"decision": f["decision"], "payable_amount": round(pay),
            "fields": {k: fields.get(k) for k in FIELDS},
            "fraud_flags": sorted({x for x in (f.get("fraud_flags") or []) if x in FLAGS}),
            "clauses": [str(x).lstrip("§ ") for x in (f.get("clauses") or [])][:20],
            "reasoning": [str(x)[:400] for x in (f.get("reasoning") or [])][:15],
            "confidence": f.get("confidence") if f.get("confidence") in CONFIDENCE_LEVELS else None}


def validate(data):
    if not isinstance(data, dict):
        raise ValueError("reply with one JSON object")
    if "final" in data:
        return {"final": valid_final(data["final"])}
    if data.get("tool") not in TOOLS:
        raise ValueError(f"unknown tool {data.get('tool')!r}: use one of {list(TOOLS)} or give final")
    return {"tool": data["tool"], "args": data.get("args") or {}, "thought": str(data.get("thought") or "")[:300]}


def final_problems(st: dict) -> list[str]:
    """What is wrong with the agent's final answer, checked against facts the tools returned (empty when it passes)."""
    f, problems = st["final"], []
    fields = f.get("fields") or {}
    billed = fields.get("total_billed")
    try:
        if billed is not None and f["payable_amount"] > float(billed) + 1:
            problems.append(f"payable ₹{f['payable_amount']:,} is more than the total billed ₹{float(billed):,.0f}")
    except (TypeError, ValueError):
        problems.append("total_billed must be a number")
    pol = next((x["result"] for x in st["steps"] if x["tool"] == "get_policy" and isinstance(x["result"], dict)), None)
    if pol and pol.get("sum_insured") and f["payable_amount"] > float(pol["sum_insured"]) + 1:
        problems.append(f"payable is more than the sum insured ₹{float(pol['sum_insured']):,.0f}")
    if not pol:
        problems.append("get_policy was never called")
    a, d = fields.get("admission_date"), fields.get("discharge_date")
    if a and d and str(d) < str(a) and "impossible_dates" not in f["fraud_flags"]:
        problems.append("discharge is before admission but impossible_dates is not flagged")
    if f["fraud_flags"] and f["decision"] != "query":
        problems.append("a fraud flag is raised, so the decision must be query")
    if f["decision"] == "reject" and f["payable_amount"] > 0:
        problems.append("a rejected claim pays nothing: set payable_amount to 0 or change the decision")
    # the decision follows from the amounts (code, not judgement): under the threshold deducted is approve
    try:
        b, pay, thr = float(billed or 0), float(f["payable_amount"]), float(st.get("approve_below") or 5)
        if b > 0 and f["decision"] in ("approve", "partial") and pay > 0:
            want = "approve" if pay >= b or (b - pay) / b * 100 < thr else "partial"
            if want != f["decision"]:
                problems.append(f"₹{b - pay:,.0f} deducted is {(b - pay) / b * 100:.1f}% of ₹{b:,.0f} billed, "
                                f"so the decision is {want} (approve when under {thr:g}%)")
    except (TypeError, ValueError):
        pass
    if st.get("non_payable") and "5.1" not in f["clauses"] and f["decision"] != "reject":
        problems.append(f"the bill has non-payable items ({', '.join(st['non_payable'][:4])}): cite clause 5.1")
    return problems
