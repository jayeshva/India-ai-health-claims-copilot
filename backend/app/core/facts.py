"""The agreed facts a decision is made from. Readers produce readings; reconcile
produces ClaimFacts; rules and fraud detectors only ever see ClaimFacts."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Category = Literal[
    "room_rent", "icu", "nursing", "doctor_visit", "surgeon", "anaesthetist", "ot",
    "pharmacy", "implants", "consumables", "diagnostics", "procedure", "non_payable", "other",
]
CATEGORIES: tuple[str, ...] = Category.__args__  # type: ignore[attr-defined]


CLAIM_TYPES = ["inpatient", "daycare"]   # read from the documents (pipeline/claim_type.py); rules tell them apart with
# `when: claim_type`. "hospitalisation" is what claims stored before change request M7 say: read it as inpatient.
LEGACY_CLAIM_TYPES = {"hospitalisation": "inpatient"}


def norm_claim_type(v: str | None) -> str:
    v = (v or "").strip().lower().replace("-", "").replace(" ", "")
    v = LEGACY_CLAIM_TYPES.get(v, v)
    return v if v in CLAIM_TYPES else "inpatient"


class SourceRef(BaseModel):
    page_id: str | None = None
    file: str | None = None
    page_no: int | None = None          # 1-based within the file
    page_type: str | None = None
    bbox: list[float] | None = None     # [x0, y0, x1, y1] as fractions of page size
    text: str | None = None             # exactly as printed


class LineItem(BaseModel):
    id: str
    description: str
    category: str = "other"
    category_source: Literal["dictionary", "llm", "officer", "default"] = "default"
    non_payable_item: str | None = None
    quantity: Decimal | None = None
    rate: Decimal | None = None
    amount: Decimal
    source: SourceRef | None = None


class PolicyRecord(BaseModel):
    policy_number: str
    plan: str                           # smart | family | senior (normalised)
    plan_name: str = ""
    member_name: str = ""
    age: int | None = None
    gender: str | None = None
    date_of_birth: date | None = None
    sum_insured: Decimal = Decimal("0")
    first_policy_start_date: date | None = None


class DocIdentity(BaseModel):
    """Who a single document says the patient is: used by name/age checks."""
    page_id: str | None = None
    page_type: str
    name: str | None = None
    age: int | None = None
    date_of_birth: date | None = None
    source: SourceRef | None = None


class RoomInfo(BaseModel):
    room_type: Literal["normal", "icu"] = "normal"
    rate_per_day: Decimal | None = None
    days: int | None = None
    description: str | None = None


class ClaimFacts(BaseModel):
    claim_id: str
    policy_number: str
    claim_type: str = "inpatient"         # inpatient | daycare
    claim_type_reason: str | None = None  # why: "discharge summary says 'Day care'", "admitted and discharged the same day"
    network: bool | None = None           # treated at a Starr network hospital; None = unknown
    network_source: str | None = None     # intake (test hook / upload) | officer | hospital list

    patient_name: str | None = None
    patient_age: int | None = None
    gender: str | None = None
    hospital: str | None = None
    bill_number: str | None = None
    bill_date: date | None = None
    admission_date: date | None = None
    discharge_date: date | None = None
    printed_discharge_date: date | None = None
    diagnosis: str | None = None
    procedure: str | None = None
    is_accident: bool = False
    conditions: list[str] = Field(default_factory=list)
    eyes: int = 1

    room: RoomInfo = Field(default_factory=RoomInfo)
    line_items: list[LineItem] = Field(default_factory=list)
    printed_total: Decimal | None = None
    bill_dates: list[date] = Field(default_factory=list)

    identities: list[DocIdentity] = Field(default_factory=list)
    policy: PolicyRecord | None = None
    sources: dict[str, SourceRef] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)

    @property
    def line_total(self) -> Decimal:
        return sum((li.amount for li in self.line_items), Decimal("0"))

    @property
    def stay_days(self) -> int | None:
        if self.admission_date and self.discharge_date:
            return (self.discharge_date - self.admission_date).days
        return None

    @property
    def age_at_admission(self) -> int | None:
        p = self.policy
        if p and p.date_of_birth and self.admission_date:
            dob, adm = p.date_of_birth, self.admission_date
            return adm.year - dob.year - ((adm.month, adm.day) < (dob.month, dob.day))
        if p and p.age is not None:
            return p.age
        return self.patient_age


class FraudSignal(BaseModel):
    flag: Literal["duplicate_bill", "impossible_dates", "total_mismatch", "name_age_mismatch"]
    detector: str
    severity: Literal["high", "medium", "low"] = "high"
    message: str
    evidence: list[SourceRef] = Field(default_factory=list)
    linked_claim_id: str | None = None
    clause: str | None = "7.4"
