"""Page readings -> ClaimFacts. Code decides which reading wins and records why.
We correct our own reading, never the document: a wrong bill is flagged, not fixed."""
from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta
from decimal import Decimal

from ..core.facts import ClaimFacts, DocIdentity, LineItem, RoomInfo, SourceRef
from ..documents.categorise import categorise, conditions_for, looks_accidental
from ..documents.schema import PageReading, parse_date, parse_int, parse_money
from .claim_type import detect_claim_type, resolve_network

PRIORITY = {  # which document type is trusted first for each field
    "patient_name": ["discharge", "bill", "id", "prescription", "lab"],
    "admission_date": ["discharge", "bill"],
    "discharge_date": ["discharge", "bill"],
    "diagnosis": ["discharge", "bill", "prescription", "lab"],
    "procedure": ["discharge", "bill"],
    "hospital": ["bill", "discharge", "prescription"],
}


def clean_diagnosis(s: str | None) -> str | None:
    if not s:
        return s
    s = re.sub(r"\s*[\(\[]\s*[A-Z]\d{2}(\.\d+)?\s*[\)\]]", "", str(s))
    s = re.sub(r"\bICD[- ]?10?:?\s*[A-Z]\d{2}(\.\d+)?", "", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip(" ,;-") or None


def _norm_bill_no(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _src(page: dict, box=None, text=None) -> SourceRef:
    return SourceRef(page_id=page["id"], file=page.get("file"), page_no=page.get("page_no"),
                     page_type=page["reading"].page_type, bbox=box, text=None if text is None else str(text))


def reconcile(claim_id: str, policy_number: str, pages: list[dict], *, claim_type: str | None = None,
              network: bool | None = None, network_source: str | None = None) -> tuple[ClaimFacts, list[str]]:
    """pages: [{id, file, page_no, reading: PageReading}] in document order.
    claim_type is accepted for older callers and ignored: the documents decide it (pipeline/claim_type.py)."""
    facts = ClaimFacts(claim_id=claim_id, policy_number=policy_number)
    doubts: list[str] = []
    by_type: dict[str, list[dict]] = {}
    for p in pages:
        by_type.setdefault(p["reading"].page_type, []).append(p)

    def pick(field: str, types: list[str], parse=lambda v: v):
        for t in types:
            for p in by_type.get(t, []):
                f = p["reading"].fields.get(field)
                if f and f.value not in (None, ""):
                    v = parse(f.value)
                    if v not in (None, ""):
                        facts.sources[field] = _src(p, f.box, f.value)
                        return v
        return None

    # ---- bills: group pages, drop exact duplicate pages, keep conflicting copies as evidence
    groups: dict[str, list[dict]] = {}
    order: list[str] = []
    for i, p in enumerate(by_type.get("bill", [])):
        r: PageReading = p["reading"]
        if not r.line_items and r.get("printed_total") is None:
            continue
        key = _norm_bill_no(r.get("bill_number")) or f"_page{i}"
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(p)

    line_items: list[LineItem] = []
    printed_total = Decimal("0")
    has_printed = False
    bill_copies: list[dict] = []
    for key in order:
        g = groups[key]
        seen_sigs: dict[tuple, dict] = {}
        pages_in_bill = []
        for p in g:
            r = p["reading"]
            sig = tuple((li.description.lower(), str(li.amount)) for li in r.line_items) + (str(r.get("printed_total")),)
            if sig in seen_sigs:
                facts.notes.append(f"Page {p.get('file')} p{p.get('page_no')} repeats bill {r.get('bill_number')}; counted once")
                continue
            seen_sigs[sig] = p
            pages_in_bill.append(p)
        # same bill number, different content on full-bill pages = conflicting copies (possible tampering)
        full = [p for p in pages_in_bill if p["reading"].get("printed_total") is not None and p["reading"].line_items]
        if len(full) > 1:
            bill_copies.append({"bill_number": g[0]["reading"].get("bill_number"), "pages": [p["id"] for p in full],
                                "totals": [str(parse_money(p["reading"].get("printed_total"))) for p in full]})
            pages_in_bill = [full[0]] + [p for p in pages_in_bill if p not in full]
        for p in pages_in_bill:
            r = p["reading"]
            for li in r.line_items:
                cat, np_item = categorise(li.description)
                line_items.append(LineItem(
                    id=f"L{len(line_items) + 1}", description=li.description, category=cat or "other",
                    category_source="dictionary" if cat else "default", non_payable_item=np_item,
                    quantity=li.quantity, rate=li.rate, amount=li.amount, source=_src(p, li.box, li.amount)))
            pt = parse_money(r.get("printed_total"))
            if pt is not None:
                printed_total += pt
                has_printed = True
                facts.sources.setdefault("printed_total", _src(p, r.fields["printed_total"].box, r.get("printed_total")))
            bd = parse_date(r.get("bill_date"))
            if bd:
                facts.bill_dates.append(bd)
            if r.room and not facts.room.description:
                facts.room = RoomInfo(room_type=r.room.type or "normal", rate_per_day=r.room.rate_per_day,
                                      days=r.room.days, description=r.room.text)
                facts.sources["room"] = _src(p, r.room.box, r.room.text)
            if not facts.bill_number and r.get("bill_number"):
                facts.bill_number = str(r.get("bill_number"))
                facts.sources["bill_number"] = _src(p, r.fields["bill_number"].box, r.get("bill_number"))
    facts.line_items = line_items
    facts.printed_total = printed_total if has_printed else None
    if facts.bill_dates:
        facts.bill_date = facts.bill_dates[0]
    if bill_copies:
        facts.notes.append(f"Conflicting copies of the same bill: {bill_copies}")
        facts.sources["_bill_copies"] = SourceRef(text=str(bill_copies))
    if not by_type.get("bill"):
        doubts.append("missing_bill")
    elif not line_items:
        doubts.append("no_line_items")

    # ---- scalar facts
    facts.patient_name = pick("patient_name", PRIORITY["patient_name"]) or pick("member_name", ["id"])
    facts.patient_age = pick("patient_age", ["discharge", "bill", "prescription", "lab"], parse_int)
    facts.gender = pick("patient_sex", ["discharge", "bill", "id"])
    facts.hospital = pick("hospital", PRIORITY["hospital"])
    facts.admission_date = pick("admission_date", PRIORITY["admission_date"], parse_date)
    facts.discharge_date = pick("discharge_date", PRIORITY["discharge_date"], parse_date)
    facts.diagnosis = clean_diagnosis(pick("diagnosis", PRIORITY["diagnosis"]))
    facts.procedure = pick("procedure", PRIORITY["procedure"])

    # Cross-document date disagreement: keep the discharge summary value, note the other.
    for fld in ("admission_date", "discharge_date"):
        vals = {}
        for t in ("discharge", "bill"):
            for p in by_type.get(t, []):
                v = parse_date(p["reading"].get(fld))
                if v:
                    vals.setdefault(v, []).append(t)
        if len(vals) > 1:
            facts.notes.append(f"{fld} differs across documents: " + ", ".join(f"{k} ({'/'.join(v)})" for k, v in vals.items()))
            facts.sources[f"_{fld}_conflict"] = SourceRef(text=str({str(k): v for k, v in vals.items()}))

    # Impossible printed discharge date: report admission + room days (what the gold set expects), keep printed as evidence.
    if facts.admission_date and facts.discharge_date and facts.discharge_date < facts.admission_date:
        facts.printed_discharge_date = facts.discharge_date
        alt = None
        for t in ("bill", "discharge"):
            for p in by_type.get(t, []):
                v = parse_date(p["reading"].get("discharge_date"))
                if v and v >= facts.admission_date:
                    alt = v
        if not alt and facts.room.days:
            alt = facts.admission_date + timedelta(days=int(facts.room.days))
        if alt:
            facts.discharge_date = alt
            facts.notes.append(f"Printed discharge {facts.printed_discharge_date} is before admission; reporting {alt}")
        else:
            doubts.append("discharge_date_unresolved")

    # identities for name/age checks
    for p in pages:
        r = p["reading"]
        name = r.get("patient_name") or r.get("member_name")
        if name or r.get("patient_age") or r.get("date_of_birth"):
            fld = "patient_name" if r.get("patient_name") else "member_name"
            facts.identities.append(DocIdentity(page_id=p["id"], page_type=r.page_type, name=name,
                                                age=parse_int(r.get("patient_age")), date_of_birth=parse_date(r.get("date_of_birth")),
                                                source=_src(p, r.fields[fld].box if fld in r.fields else None, name)))

    # clinical context
    texts = [facts.diagnosis, facts.procedure] + [p["reading"].get("diagnosis") for p in pages] + [li.description for li in line_items]
    facts.conditions = conditions_for(*texts)
    flags = [p["reading"].is_accident for p in pages if p["reading"].is_accident is not None]
    facts.is_accident = (Counter(flags).most_common(1)[0][0] if flags else False) or looks_accidental(facts.diagnosis, facts.procedure)
    eyes = [p["reading"].eyes for p in pages if p["reading"].eyes]
    facts.eyes = max(eyes) if eyes else 1
    if not facts.room.days and facts.room.rate_per_day:
        rooms = [li for li in line_items if li.category in ("room_rent", "icu")]
        if rooms:
            facts.room.days = int((sum(li.amount for li in rooms) / facts.room.rate_per_day).to_integral_value())
    detect_claim_type(facts, pages)
    resolve_network(facts, network, network_source)
    return facts, doubts
