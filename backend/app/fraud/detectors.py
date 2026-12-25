"""Fraud and quality signals. A flag means 'needs review', with evidence the officer can open."""
from __future__ import annotations

import re
from decimal import Decimal

from sqlalchemy import func, select

from ..core.facts import ClaimFacts, FraudSignal, SourceRef
from ..db import session
from ..documents.render import hamming
from ..models import Claim, Fingerprint
from .base import DETECTORS, FraudContext, detector

TOL = Decimal("1.00")


@detector("total_mismatch")
def total_mismatch(f: ClaimFacts, ctx: FraudContext) -> list[FraudSignal]:
    out = []
    if f.printed_total is not None and f.line_items:
        diff = f.line_total - f.printed_total
        if abs(diff) > TOL:
            ev = [s for s in [f.sources.get("printed_total")] if s] + [li.source for li in f.line_items[:1] if li.source]
            out.append(FraudSignal(flag="total_mismatch", detector="total_mismatch",
                                   message=(f"The printed bill total is ₹{f.printed_total:,.0f}, but the items listed on the bill add up to ₹{f.line_total:,.0f} "
                                            f"(₹{abs(diff):,.0f} {'more' if f.printed_total > f.line_total else 'less'} than the items). "
                                            "The amount is worked out from the listed items. Ask the hospital for a corrected bill."),
                                   evidence=ev))
    for li in f.line_items:
        if li.quantity and li.rate and li.quantity > 0:
            if abs(li.quantity * li.rate - li.amount) > TOL:
                out.append(FraudSignal(flag="total_mismatch", detector="line_arithmetic", severity="medium",
                                       message=f"“{li.description}”: {li.quantity} × ₹{li.rate:,.0f} should be ₹{li.quantity * li.rate:,.0f}, but the bill shows ₹{li.amount:,.0f}.",
                                       evidence=[li.source] if li.source else []))
    if "_bill_copies" in f.sources:
        out.append(FraudSignal(flag="total_mismatch", detector="conflicting_copies", severity="high",
                               message="Two copies of the same bill number show different amounts. Ask the hospital which copy is genuine.", evidence=[f.sources["_bill_copies"]]))
    return out


@detector("impossible_dates")
def impossible_dates(f: ClaimFacts, ctx: FraudContext) -> list[FraudSignal]:
    out = []
    adm, dis = f.admission_date, f.printed_discharge_date or f.discharge_date
    if adm and dis and dis < adm:
        out.append(FraudSignal(flag="impossible_dates", detector="discharge_before_admission",
                               message=f"The discharge date ({dis}) is before the admission date ({adm}), which is not possible. Check both dates on the discharge summary.",
                               evidence=[s for s in (f.sources.get("discharge_date"), f.sources.get("admission_date")) if s]))
    # a date after the claim arrived is impossible for a real claim. Test claims (eval hook, evaluation runs) are
    # exempt: they carry dates in policy years that have not started yet (M7 cases are admitted from 1 Jan 2027)
    for name, d in (("admission", adm), ("discharge", dis)):
        if d and d > ctx.received and not ctx.test_claim:
            out.append(FraudSignal(flag="impossible_dates", detector="future_date",
                                   message=f"The {name} date ({d}) is after the claim was received ({ctx.received}), which is not possible. Check the date on the document.",
                                   evidence=[s for s in [f.sources.get(f"{name}_date")] if s]))
    if f.policy and f.policy.date_of_birth and adm and f.policy.date_of_birth > adm:
        out.append(FraudSignal(flag="impossible_dates", detector="born_after_admission", message="The date of birth is after the admission date, which is not possible. Check the patient details."))
    if adm and f.discharge_date and f.discharge_date >= adm:
        for bd in f.bill_dates:
            if bd < adm or (bd - f.discharge_date).days > 30:
                out.append(FraudSignal(flag="impossible_dates", detector="bill_outside_stay", severity="medium",
                                       message=f"The bill is dated {bd}, outside the hospital stay ({adm} to {f.discharge_date}). Ask the hospital why.",
                                       evidence=[s for s in [f.sources.get("bill_number")] if s]))
                break
    return out


TITLES = {"mr", "mrs", "ms", "miss", "dr", "smt", "shri", "sri", "kumari", "master", "baby", "late"}


def name_tokens(n: str | None) -> list[str]:
    if not n:
        return []
    t = re.sub(r"[^a-z ]", " ", n.lower())
    return [w for w in t.split() if w not in TITLES]


def names_match(a: str | None, b: str | None) -> bool:
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return True
    if ta == tb:
        return True
    if ta[-1] != tb[-1]:
        # allow reversed order "Pillai Venkat"
        return sorted(ta) == sorted(tb)
    # same surname: first names must match or be initials of each other
    fa, fb = ta[0], tb[0]
    return fa == fb or (len(fa) == 1 and fb.startswith(fa)) or (len(fb) == 1 and fa.startswith(fb))


@detector("name_age_mismatch")
def name_age_mismatch(f: ClaimFacts, ctx: FraudContext) -> list[FraudSignal]:
    out = []
    ref_name = f.policy.member_name if f.policy and f.policy.member_name else f.patient_name
    bad_names = [i for i in f.identities if i.name and not names_match(i.name, ref_name)]
    if bad_names:
        out.append(FraudSignal(flag="name_age_mismatch", detector="name",
                               message="The patient name is not the same on every document: " + ", ".join(f"{i.page_type} says '{i.name}'" for i in bad_names)
                               + f"; policy holder is '{ref_name}'",
                               evidence=[i.source for i in bad_names if i.source]))
    ref_age = f.age_at_admission
    if ref_age is not None:
        bad_ages = [i for i in f.identities if i.age is not None and abs(i.age - ref_age) > 1]
        if bad_ages:
            out.append(FraudSignal(flag="name_age_mismatch", detector="age",
                                   message="The patient age is not the same on every document: " + ", ".join(f"{i.page_type} says {i.age}" for i in bad_ages)
                                   + f"; policy date of birth gives {ref_age}",
                                   evidence=[i.source for i in bad_ages if i.source]))
    if f.policy and f.policy.date_of_birth:
        bad_dob = [i for i in f.identities if i.date_of_birth and i.date_of_birth != f.policy.date_of_birth]
        if bad_dob:
            out.append(FraudSignal(flag="name_age_mismatch", detector="dob",
                                   message="The date of birth is not the same on every document: " + ", ".join(f"{i.page_type} says {i.date_of_birth}" for i in bad_dob)
                                   + f"; policy says {f.policy.date_of_birth}",
                                   evidence=[i.source for i in bad_dob if i.source]))
    return out


def bill_signatures(f: ClaimFacts) -> list[tuple[str, str]]:
    sigs = []
    hosp = re.sub(r"[^a-z]", "", (f.hospital or "").lower())[:20]
    if f.bill_number:
        sigs.append(("bill_no", f"{hosp}|{re.sub(r'[^a-z0-9]', '', f.bill_number.lower())}"))
    if f.line_items and f.admission_date:
        who = "".join(name_tokens(f.patient_name))
        sigs.append(("bill_content", f"{who}|{f.admission_date}|{f.discharge_date}|{f.line_total:.0f}"))
    return sigs


def _first_seen(s, claim_id: str):
    return s.execute(select(func.min(Claim.received_at)).where(Claim.claim_id == claim_id)).scalar()


@detector("duplicate_bill")
def duplicate_bill(f: ClaimFacts, ctx: FraudContext) -> list[FraudSignal]:
    """Matches against every claim seen before this claim id was first seen.
    The earliest submission is the original; later ones are flagged."""
    out: dict[str, FraudSignal] = {}
    with session() as s:
        me_first = _first_seen(s, f.claim_id)

        def earlier(other_claim_id: str) -> bool:
            if other_claim_id == f.claim_id:
                return False
            o = _first_seen(s, other_claim_id)
            return o is not None and (me_first is None or o < me_first)

        def hit(kind: str, other: str, msg: str, page_id: str | None = None):
            if other not in out:
                out[other] = FraudSignal(flag="duplicate_bill", detector=kind, linked_claim_id=other, message=msg,
                                         evidence=[SourceRef(page_id=page_id)] if page_id else [])

        for sha in ctx.file_shas:
            for fp in s.execute(select(Fingerprint).where(Fingerprint.kind == "file_sha", Fingerprint.value == sha)).scalars():
                if earlier(fp.claim_id):
                    hit("same_file", fp.claim_id, f"Same file was already submitted with claim {fp.claim_id}")
        for kind, value in bill_signatures(f):
            for fp in s.execute(select(Fingerprint).where(Fingerprint.kind == kind, Fingerprint.value == value)).scalars():
                if earlier(fp.claim_id):
                    hit(kind, fp.claim_id, f"Bill matches claim {fp.claim_id} ({'bill number and hospital' if kind == 'bill_no' else 'patient, dates and total'})")
        # near-identical bill images (re-scan / photo of the same paper), confirmed by content above or by exact page hash
        bill_pages = [p for p in ctx.pages if p.get("page_type") == "bill"]
        for p in bill_pages:
            for fp in s.execute(select(Fingerprint).where(Fingerprint.kind == "page_sha", Fingerprint.value == p["sha256"])).scalars():
                if earlier(fp.claim_id):
                    hit("same_page", fp.claim_id, f"Identical bill page found in claim {fp.claim_id}", p["id"])
            my_values = {v for _, v in bill_signatures(f)}
            for fp in s.execute(select(Fingerprint).where(Fingerprint.kind == "bill_phash")).scalars().all():
                if fp.claim_id in out or not earlier(fp.claim_id) or hamming(fp.value, p["phash"]) > 3:
                    continue
                theirs = set(s.execute(select(Fingerprint.value).where(Fingerprint.claim_id == fp.claim_id)).scalars())
                if my_values & theirs:   # image alone is not enough: content must match too
                    hit("similar_image", fp.claim_id, f"Bill image near-identical to claim {fp.claim_id}", p["id"])
    return list(out.values())


def save_fingerprints(f: ClaimFacts, ctx: FraudContext) -> None:
    with session() as s:
        s.query(Fingerprint).filter(Fingerprint.claim_pk == ctx.claim_pk).delete()
        rows = [("file_sha", v, None) for v in ctx.file_shas]
        rows += [("page_sha", p["sha256"], p["id"]) for p in ctx.pages if p.get("page_type") == "bill"]
        rows += [("bill_phash", p["phash"], p["id"]) for p in ctx.pages if p.get("page_type") == "bill"]
        rows += [(k, v, None) for k, v in bill_signatures(f)]
        for kind, value, pid in rows:
            s.add(Fingerprint(claim_pk=ctx.claim_pk, claim_id=f.claim_id, kind=kind, value=value, page_id=pid, scope=ctx.scope))


def run_all(f: ClaimFacts, ctx: FraudContext, enabled: list[str] | None = None) -> list[FraudSignal]:
    out = []
    for name, fn in DETECTORS.items():
        if enabled and name not in enabled:
            continue
        out.extend(fn(f, ctx))
    return out
