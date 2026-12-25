"""Rule plug-in contract. A rule is a function registered under a name used in claim packs.
It may only change money through the Ledger API, and must record what it checked."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from ..core.facts import ClaimFacts
from ..core.ledger import Ledger
from ..core.registry import Registry


@dataclass
class RuleContext:
    facts: ClaimFacts
    ledger: Ledger
    cfg: dict
    shared: dict = field(default_factory=dict)   # values passed between rules (e.g. room-rent proportion)

    @property
    def clause(self) -> str | None:
        return self.cfg.get("clause")

    @property
    def rule_id(self) -> str:
        return self.cfg.get("id") or self.cfg["use"]


RuleFn = Callable[[RuleContext], None]
RULES: Registry[RuleFn] = Registry("rule")
rule = RULES.register
