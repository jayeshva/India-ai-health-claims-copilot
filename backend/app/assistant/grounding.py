"""The claim record the assistant answers from: pages P1..Pn, clauses C<no>, and the rest of the claim as JSON.
Nothing outside the claim is given to the model."""
from __future__ import annotations

import json
from datetime import date

from sqlalchemy import select

from ..models import Claim, Decision, Page
from ..policies import vectors
from ..rules import packs
from .constants import MAX_CONTEXT_CHARS


def strip(v):
    """Drop page boxes and empty values: the model needs the words, not the coordinates."""
    if isinstance(v, dict):
        if set(v) >= {"value"} and set(v) <= {"value", "box", "confidence"}:
            return v.get("value")
        return {k: strip(x) for k, x in v.items() if k not in ("box", "bbox") and x not in (None, "", [], {})}
    if isinstance(v, list):
        return [strip(x) for x in v]
    return v


def _admitted(c: Claim) -> date | None:
    try:
        return date.fromisoformat(str((c.facts or {}).get("admission_date"))[:10])
    except ValueError:
        return None


def claim_record(s, c: Claim, question: str | None = None) -> tuple[str, dict, dict]:
    """question: also retrieve the policy passages closest to it from the vector store (as in force on admission)."""
    pages = s.execute(select(Page).where(Page.claim_pk == c.id).order_by(Page.file_id, Page.page_no)).scalars().all()
    page_refs = {f"P{i + 1}": {"page_id": p.id, "page_type": p.page_type, "page_no": p.page_no} for i, p in enumerate(pages)}
    adj = c.adjudication or {}
    plan = (c.policy or {}).get("plan") or c.plan
    clause_nos = set(adj.get("clauses") or []) | {e.get("clause") for e in ((adj.get("ledger") or {}).get("entries") or []) if e.get("clause")}
    pack = packs.find(adj.get("pack"))
    all_clauses = dict((pack.clauses if pack and pack.clauses else {}) or {})
    for no in clause_nos:
        if no and no not in all_clauses:
            all_clauses[no] = packs.clause_text(plan, no, pack) or ""
    if question and plan:      # beyond the claim's own clauses: what the policy says about the question
        try:
            for h in vectors.search(plan, question, 4, as_of=_admitted(c)):
                if h["clause"] and h["clause"] not in all_clauses:
                    all_clauses[h["clause"]] = h["text"]
        except Exception:      # retrieval is a help, never a reason the assistant cannot answer
            pass
    clause_refs = {f"C{k}": {"clause": k, "text": v} for k, v in all_clauses.items() if v}
    ledger = adj.get("ledger") or {}
    decisions = s.execute(select(Decision).where(Decision.claim_pk == c.id, Decision.actor != "system").order_by(Decision.version)).scalars().all()
    record = {
        "claim": {"claim_id": c.claim_id, "policy_number": c.policy_number, "claim_type": c.claim_type, "status": c.status,
                  "hospital_network": c.network, "total_billed": c.total_billed},
        "recommendation": {"decision": adj.get("decision") or c.recommendation, "payable_amount": adj.get("payable_amount", c.payable_amount),
                           "deduction_pct": adj.get("deduction_pct"), "reasons": adj.get("reasons"), "rule_version": adj.get("pack"),
                           "doubts": adj.get("doubts")},
        "deductions": [{"amount": e.get("amount"), "rule": e.get("rule"), "clause": e.get("clause"), "reason": e.get("reason"),
                        "bill_line": e.get("line_id")} for e in ledger.get("entries", [])],
        "bill_lines": [{"id": l.get("line_id"), "description": l.get("description"), "category": l.get("category"),
                        "billed": l.get("billed"), "allowed": l.get("allowed")} for l in ledger.get("lines", [])],
        "facts": strip({k: v for k, v in (c.facts or {}).items() if k not in ("line_items", "sources", "policy")}),
        "policy_record": strip(c.policy),
        "fraud_flags": [{"flag": f.get("flag"), "message": f.get("message"), "linked_claim": f.get("linked_claim_id")} for f in (c.fraud or [])],
        "stress_test": strip(c.stress),
        "officer_decisions": [{"version": d.version, "by": d.actor, "decision": d.decision, "payable": d.payable_amount,
                               "message": d.reason} for d in decisions],
        "policy_clauses": {k: v["text"] for k, v in clause_refs.items()},
        "pages": {ref: {"type": p.page_type, "reading": strip(p.reading)} for ref, p in zip(page_refs, pages)},
    }
    text = json.dumps(record, ensure_ascii=False, default=str)
    if len(text) > MAX_CONTEXT_CHARS:          # very long claims: keep the summary, trim page readings
        record["pages"] = {k: {"type": v["type"], "reading": json.dumps(v["reading"], ensure_ascii=False, default=str)[:2500]}
                           for k, v in record["pages"].items()}
        text = json.dumps(record, ensure_ascii=False, default=str)[:MAX_CONTEXT_CHARS]
    return text, page_refs, clause_refs
