from __future__ import annotations

from typing import Protocol

from ..core.facts import PolicyRecord
from ..core.registry import Registry


class CoreError(Exception):
    def __init__(self, code: str, message: str = "", retryable: bool = False):
        super().__init__(f"{code}: {message}")
        self.code, self.retryable = code, retryable


class CoreConnector(Protocol):
    def get_policy(self, policy_number: str) -> PolicyRecord: ...
    def submit_decision(self, claim_id: str, decision: str, payable: int, remarks: str, request_id: str) -> dict: ...
    def get_status(self, claim_id: str) -> dict: ...


CONNECTORS: Registry[type] = Registry("core connector")
