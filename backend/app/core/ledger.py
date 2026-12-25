"""The rupee ledger. The ONLY place a payable amount is calculated.

Invariant enforced on finalise:  billed == payable + sum(deductions)
Every deduction names the rule and policy clause that caused it.
"""
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from .money import ZERO, D, rupees


class LedgerEntry(BaseModel):
    line_id: str | None             # None = claim-level (sub-limit, co-pay, SI cap, rounding)
    amount: Decimal                 # positive number = amount deducted
    rule: str
    clause: str | None
    reason: str
    quote: str | None = None        # clause text, filled from backend/config/policies


class LedgerLine(BaseModel):
    line_id: str
    description: str
    category: str
    billed: Decimal
    allowed: Decimal


class RuleTrace(BaseModel):
    rule: str
    clause: str | None
    applied: bool
    detail: str
    effect: Decimal = ZERO


class LedgerError(Exception):
    pass


class Ledger(BaseModel):
    lines: list[LedgerLine] = Field(default_factory=list)
    entries: list[LedgerEntry] = Field(default_factory=list)
    trace: list[RuleTrace] = Field(default_factory=list)
    stopped: bool = False           # a rule (e.g. waiting period) made the whole claim not payable
    payable: Decimal | None = None

    # ---- construction -------------------------------------------------
    @classmethod
    def from_lines(cls, items) -> "Ledger":
        return cls(lines=[LedgerLine(line_id=i.id, description=i.description, category=i.category,
                                     billed=D(i.amount), allowed=D(i.amount)) for i in items])

    # ---- queries ------------------------------------------------------
    def line(self, line_id: str) -> LedgerLine:
        for ln in self.lines:
            if ln.line_id == line_id:
                return ln
        raise LedgerError(f"no ledger line {line_id}")

    def by_category(self, *cats: str) -> list[LedgerLine]:
        return [ln for ln in self.lines if ln.category in cats]

    @property
    def billed(self) -> Decimal:
        return sum((ln.billed for ln in self.lines), ZERO)

    def claim_level_deductions(self) -> Decimal:
        return sum((e.amount for e in self.entries if e.line_id is None), ZERO)

    def admissible(self) -> Decimal:
        return sum((ln.allowed for ln in self.lines), ZERO) - self.claim_level_deductions()

    def total_deducted(self) -> Decimal:
        return sum((e.amount for e in self.entries), ZERO)

    # ---- mutations (rules call only these) ------------------------------
    def cap_line(self, line_id: str, new_allowed: Decimal, *, rule: str, clause: str | None, reason: str) -> Decimal:
        ln = self.line(line_id)
        new_allowed = max(ZERO, min(D(new_allowed), ln.allowed))
        cut = ln.allowed - new_allowed
        if cut > 0:
            ln.allowed = new_allowed
            self.entries.append(LedgerEntry(line_id=line_id, amount=cut, rule=rule, clause=clause, reason=reason))
        return cut

    def deduct_claim(self, amount: Decimal, *, rule: str, clause: str | None, reason: str) -> Decimal:
        amount = min(D(amount), self.admissible())
        if amount > 0:
            self.entries.append(LedgerEntry(line_id=None, amount=amount, rule=rule, clause=clause, reason=reason))
        return amount

    def record(self, rule: str, clause: str | None, applied: bool, detail: str, effect: Decimal = ZERO) -> None:
        self.trace.append(RuleTrace(rule=rule, clause=clause, applied=applied, detail=detail, effect=effect))

    # ---- finalise -----------------------------------------------------
    def finalise(self) -> Decimal:
        exact = self.admissible()
        payable = rupees(exact)
        diff = exact - payable          # positive -> rounded down, recorded as a deduction
        if diff != 0:
            self.entries.append(LedgerEntry(line_id=None, amount=diff, rule="rounding", clause=None,
                                            reason=f"Rounded {exact:.2f} to whole rupees"))
        self.payable = payable
        self.check_balance()
        return payable

    def check_balance(self) -> None:
        if self.payable is None:
            raise LedgerError("ledger not finalised")
        lhs = self.billed
        rhs = self.payable + self.total_deducted()
        if abs(lhs - rhs) > Decimal("0.001"):
            raise LedgerError(f"ledger does not balance: billed {lhs} != payable {self.payable} + deductions {self.total_deducted()}")
