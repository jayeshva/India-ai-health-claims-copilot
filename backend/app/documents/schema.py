"""What a reader must return for one page. Lenient in, strict out: values are
validated and normalised by code before anything downstream sees them."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator

from ..core.money import D

PAGE_TYPES = ("bill", "discharge", "prescription", "id", "lab", "other")
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_date(s: Any) -> date | None:
    """Indian documents: day before month when ambiguous. Never 'fixes' an impossible date."""
    if s is None:
        return None
    if isinstance(s, date):
        return s
    t = str(s).strip().lower().replace(",", " ")
    if not t or t in ("null", "none", "n/a", "-"):
        return None
    m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", t)
    if m:
        y, mo, d = map(int, m.groups())
        return _safe(y, mo, d)
    m = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", t)
    if m:
        d, mo, y = map(int, m.groups())
        y = y + 2000 if y < 100 else y
        if mo > 12 and d <= 12:
            d, mo = mo, d
        return _safe(y, mo, d)
    m = re.search(r"(\d{1,2})\s*([a-z]{3})[a-z]*\.?\s*(\d{2,4})", t)
    if m:
        d, mon, y = int(m.group(1)), _MONTHS.get(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
        return _safe(y, mon, d) if mon else None
    m = re.search(r"([a-z]{3})[a-z]*\.?\s*(\d{1,2})\s+(\d{4})", t)
    if m:
        mon, d, y = _MONTHS.get(m.group(1)), int(m.group(2)), int(m.group(3))
        return _safe(y, mon, d) if mon else None
    return None


def _safe(y, mo, d):
    try:
        return date(y, mo, d)
    except (ValueError, TypeError):
        return None


def parse_int(v: Any) -> int | None:
    if v is None:
        return None
    m = re.search(r"\d+", str(v))
    return int(m.group()) if m else None


def parse_money(v: Any) -> Decimal | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float, Decimal)):
        return D(v)
    s = re.sub(r"[^\d.\-]", "", str(v).replace(",", ""))
    if not s or s in (".", "-"):
        return None
    return D(s)


def box_from(v: Any) -> list[float] | None:
    """Model gives [ymin, xmin, ymax, xmax] on 0..1000. We store [x0, y0, x1, y1] on 0..1."""
    if not isinstance(v, (list, tuple)) or len(v) != 4:
        return None
    try:
        y0, x0, y1, x1 = (max(0.0, min(1000.0, float(a))) / 1000 for a in v)
    except (TypeError, ValueError):
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    return [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]


class Field_(BaseModel):
    value: Any = None
    box: list[float] | None = None

    @field_validator("box", mode="before")
    @classmethod
    def _b(cls, v):
        return box_from(v)


def F(v: Any) -> Field_ | None:
    if v is None:
        return None
    if isinstance(v, dict) and ("value" in v or "box" in v):
        f = Field_(**{k: v.get(k) for k in ("value", "box")})
        return None if f.value in (None, "", "null") else f
    return Field_(value=v)


class LineReading(BaseModel):
    description: str
    quantity: Decimal | None = None
    rate: Decimal | None = None
    amount: Decimal
    box: list[float] | None = None


class RoomReading(BaseModel):
    text: str | None = None
    type: str | None = None
    rate_per_day: Decimal | None = None
    days: int | None = None
    box: list[float] | None = None


class PageReading(BaseModel):
    page_type: str = "other"
    language: str | None = None
    handwritten: bool | None = None
    fields: dict[str, Field_] = Field(default_factory=dict)
    room: RoomReading | None = None
    line_items: list[LineReading] = Field(default_factory=list)
    is_accident: bool | None = None
    eyes: int | None = None
    notes: str | None = None

    def get(self, name: str) -> Any:
        f = self.fields.get(name)
        return f.value if f else None


SCALAR_FIELDS = ["hospital", "patient_name", "patient_age", "patient_sex", "date_of_birth", "policy_number",
                 "bill_number", "bill_date", "admission_date", "discharge_date", "admission_type", "printed_total", "diagnosis",
                 "icd_code", "procedure", "doctor", "document_date", "plan", "sum_insured", "member_name"]


def validate_reading(raw: Any) -> PageReading:
    if not isinstance(raw, dict):
        raise ValueError("reading is not an object")
    pt = str(raw.get("page_type", "other")).lower().strip()
    pt = {"invoice": "bill", "final bill": "bill", "discharge summary": "discharge", "rx": "prescription",
          "id card": "id", "member id": "id", "lab report": "lab"}.get(pt, pt)
    if pt not in PAGE_TYPES:
        pt = "other"
    fields: dict[str, Field_] = {}
    for k in SCALAR_FIELDS:
        f = F(raw.get(k))
        if f is not None:
            fields[k] = f
    items = []
    for li in raw.get("line_items") or []:
        if not isinstance(li, dict):
            continue
        amt = parse_money(li.get("amount"))
        desc = str(li.get("description") or "").strip()
        if amt is None or not desc:
            continue
        items.append(LineReading(description=desc, quantity=parse_money(li.get("quantity")), rate=parse_money(li.get("rate")),
                                 amount=amt, box=box_from(li.get("box"))))
    room = None
    r = raw.get("room")
    if isinstance(r, dict) and any(r.get(k) for k in ("text", "rate_per_day", "days")):
        rt = (r.get("type") or "").lower()
        is_icu = bool(re.search(r"\bicu\b|iccu|intensive|critical care", f"{rt} {r.get('text') or ''}".lower()))
        room = RoomReading(text=r.get("text"), type="icu" if is_icu else ("normal" if rt else None),
                           rate_per_day=parse_money(r.get("rate_per_day")), days=parse_int(r.get("days")), box=box_from(r.get("box")))
    acc = raw.get("is_accident")
    return PageReading(page_type=pt, language=raw.get("language"), handwritten=raw.get("handwritten"), fields=fields,
                       room=room, line_items=items, is_accident=acc if isinstance(acc, bool) else None,
                       eyes=parse_int(raw.get("eyes")), notes=raw.get("notes"))
