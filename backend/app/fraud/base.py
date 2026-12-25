from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from ..core.facts import ClaimFacts, FraudSignal
from ..core.registry import Registry


@dataclass
class FraudContext:
    claim_pk: str
    received: date
    scope: str = "live"
    pages: list[dict] = field(default_factory=list)          # [{id, sha256, phash, file_sha}]
    file_shas: list[str] = field(default_factory=list)
    test_claim: bool = False      # sent by the test hook or an evaluation run: may carry dates ahead of today


DetectorFn = Callable[[ClaimFacts, FraudContext], list[FraudSignal]]
DETECTORS: Registry[DetectorFn] = Registry("fraud detector")
detector = DETECTORS.register
