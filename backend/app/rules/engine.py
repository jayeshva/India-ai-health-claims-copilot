"""Adjudication engine: runs a claim pack's rules over the ledger, then decides.
Deterministic. Same facts + same pack version = same result, always."""
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from ..core.facts import ClaimFacts, FraudSignal
from ..core.ledger import Ledger
from ..core.money import ZERO
from . import builtin  # noqa: F401  (registers rules)
from .base import RULES, RuleContext
from .builtin import when_ok
from .packs import ClaimPack, clause_text, select


# rules that read `when:` themselves (and word their own "not applied" line); the engine checks it for every other rule
SELF_GATED = {"co_pay", "percent_cap", "exclude_category", "benefit_limit", "officer_check"}
CLAIM_TYPE_NAMES = {"daycare": "Day-care claim", "inpatient": "Inpatient claim"}


class Adjudication(BaseModel):
    decision: str
    claim_type: str = "inpatient"
    payable_amount: Decimal
    total_billed: Decimal
    deduction_pct: Decimal
    reasons: list[str]
    clauses: list[str]
    ledger: Ledger
    pack: str
    pack_hash: str
    doubts: list[str] = Field(default_factory=list)


def run_rules(facts: ClaimFacts, pack: ClaimPack) -> tuple[Ledger, dict]:
    ledger = Ledger.from_lines(facts.line_items)
    shared: dict = {}
    for cfg in pack.rules:
        ctx = RuleContext(facts=facts, ledger=ledger, cfg=cfg, shared=shared)
        # any rule can be limited to some claims with `when:` (e.g. room rent only for inpatient claims, M7)
        ok, why = (True, "") if cfg["use"] in SELF_GATED else when_ok(ctx, cfg.get("when"))
        if not ok:
            ledger.record(ctx.rule_id, ctx.clause, False, f"Not applied: {why}")
            continue
        RULES.get(cfg["use"])(ctx)
        if ledger.stopped:
            break
    ledger.finalise()
    for e in ledger.entries:
        e.quote = clause_text(pack.plan, e.clause, pack)
    return ledger, shared


def decide(facts: ClaimFacts, ledger: Ledger, pack: ClaimPack, flags: list[FraudSignal], doubts: list[str]) -> tuple[str, list[str]]:
    cfg = pack.decision or {}
    billed = ledger.billed
    payable = ledger.payable or ZERO
    reasons: list[str] = []
    if flags and cfg.get("query_on_fraud", True):
        reasons += [f.message for f in flags]
        return "query", reasons
    blocking = [d for d in doubts if d in cfg.get("query_on_doubts", ["missing_bill", "no_line_items", "policy_not_found"])
                or d.startswith("check: ")]
    if blocking:
        return "query", [f"Needs officer: {d[7:]}" if d.startswith("check: ") else f"Needs officer: {d.replace('_', ' ')}"
                         for d in blocking]
    if ledger.stopped or (payable <= 0 and cfg.get("reject_when_nothing_payable", True)):
        reasons += [t.detail for t in ledger.trace if t.applied] or ["Nothing payable"]
        return "reject", reasons
    pct = (billed - payable) / billed * 100 if billed else ZERO
    if payable >= billed or pct < Decimal(str(cfg.get("approve_if_deduction_pct_below", 5))):
        return "approve", [t.detail for t in ledger.trace if t.applied] or ["Payable as per policy"]
    return "partial", [t.detail for t in ledger.trace if t.applied]


def adjudicate(facts: ClaimFacts, flags: list[FraudSignal] | None = None, *, extra_doubts: list[str] | None = None,
               pack_version: str | None = None) -> Adjudication:
    flags = flags or []
    if not facts.policy:
        raise ValueError("policy record required before adjudication")
    pack = select(facts.policy.plan, facts.admission_date, version=pack_version)
    ledger, shared = run_rules(facts, pack)
    doubts = list(dict.fromkeys([*(extra_doubts or []), *shared.get("doubts", [])]))
    decision, reasons = decide(facts, ledger, pack, flags, doubts)
    kind = CLAIM_TYPE_NAMES.get(facts.claim_type, facts.claim_type)
    reasons = [f"{kind}" + (f" ({facts.claim_type_reason})" if facts.claim_type_reason else ""), *reasons]
    billed = ledger.billed
    payable = ledger.payable or ZERO
    # the clauses that priced the claim. A fraud flag's clause (7.4) stays on the flag and in the reasons: it sends the
    # claim to an officer but changes no amount, so it is not cited for the payable (as in the gold answers).
    clauses = sorted({e.clause for e in ledger.entries if e.clause})
    return Adjudication(
        decision=decision, claim_type=facts.claim_type, payable_amount=payable, total_billed=billed,
        deduction_pct=((billed - payable) / billed * 100).quantize(Decimal("0.01")) if billed else ZERO,
        reasons=reasons, clauses=clauses, ledger=ledger, pack=pack.key, pack_hash=pack.content_hash, doubts=doubts,
    )
