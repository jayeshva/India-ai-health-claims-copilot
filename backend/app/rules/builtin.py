"""Built-in rule functions. Each is deterministic and tested. No LLM here."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext

from ..core.money import ZERO, D, rupees
from .base import RuleContext, rule


def _months_between(start: date, end: date) -> int:
    m = (end.year - start.year) * 12 + (end.month - start.month)
    return m - (1 if end.day < start.day else 0)


def _has_condition(facts, wanted: str) -> bool:
    w = wanted.lower()
    hay = " ".join([*(c.lower() for c in facts.conditions), (facts.diagnosis or "").lower(), (facts.procedure or "").lower()])
    return w in hay


def _stop_all(ctx: RuleContext, reason: str) -> Decimal:
    total = ZERO
    for ln in ctx.ledger.lines:
        total += ctx.ledger.cap_line(ln.line_id, ZERO, rule=ctx.rule_id, clause=ctx.clause, reason=reason)
    ctx.ledger.stopped = True
    return total


@rule("waiting_period")
def waiting_period(ctx: RuleContext) -> None:
    f, cfg = ctx.facts, ctx.cfg
    start = f.policy.first_policy_start_date if f.policy else None
    if not start or not f.admission_date:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, "Policy start or admission date unknown; not checked")
        ctx.shared.setdefault("doubts", []).append("waiting_period_unchecked")
        return
    if "days" in cfg:
        if f.is_accident and "accident" in cfg.get("except", []):
            ctx.ledger.record(ctx.rule_id, ctx.clause, False, "Accident: initial waiting period does not apply")
            return
        days = (f.admission_date - start).days
        if days < int(cfg["days"]):
            cut = _stop_all(ctx, f"Admitted {days} days after first policy start; within {cfg['days']}-day waiting period")
            ctx.ledger.record(ctx.rule_id, ctx.clause, True, f"Day {days} of cover, waiting period {cfg['days']} days", cut)
        else:
            ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"Day {days} of cover, past the {cfg['days']}-day waiting period")
        return
    months = _months_between(start, f.admission_date)
    hit = next((c for c in cfg.get("conditions", []) if _has_condition(f, c)), None)
    if not hit:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, "Diagnosis not in the specific waiting-period list")
    elif months < int(cfg["months"]):
        cut = _stop_all(ctx, f"{hit.title()} treated after {months} months of cover; needs {cfg['months']}")
        ctx.ledger.record(ctx.rule_id, ctx.clause, True, f"{hit.title()}: {months} of {cfg['months']} months served", cut)
    else:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"{hit.title()}: {months} months of cover, past {cfg['months']}")


@rule("non_payables")
def non_payables(ctx: RuleContext) -> None:
    total = ZERO
    names = []
    for ln in ctx.ledger.by_category("non_payable"):
        total += ctx.ledger.cap_line(ln.line_id, ZERO, rule=ctx.rule_id, clause=ctx.clause,
                                     reason=f"{ln.description}: non-payable item")
        names.append(ln.description)
    ctx.ledger.record(ctx.rule_id, ctx.clause, total > 0,
                      f"Removed {', '.join(names)}" if names else "No non-payable items on the bill", total)


def _limit(spec: dict, si: Decimal) -> Decimal | None:
    if not spec:
        return None
    if "amount" in spec:
        return D(spec["amount"])
    if "pct_of_si" in spec:
        return si * D(spec["pct_of_si"]) / 100
    return None


@rule("room_rent_cap")
def room_rent_cap(ctx: RuleContext) -> None:
    f, L = ctx.facts, ctx.ledger
    si = f.policy.sum_insured if f.policy else ZERO
    total_cut = ZERO
    details = []
    # a bill that says the stay was in an ICU ("Room: ICU @ Rs 5,400/day") but prints the charge as plain "Room rent"
    # is an ICU stay: its room lines get the ICU limit, not the normal one
    icu_stay = f.room.room_type == "icu" and not L.by_category("icu")
    groups = (("normal", ()), ("icu", ("room_rent", "icu"))) if icu_stay else (("normal", ("room_rent",)), ("icu", ("icu",)))
    for kind, cats in groups:
        lines = L.by_category(*cats) if cats else []
        if not lines:
            continue
        limit = _limit(ctx.cfg.get(kind, {}), si)
        if limit is None or limit <= 0:
            details.append(f"No {kind} room limit for this plan")
            continue
        billed = sum((ln.billed for ln in lines), ZERO)
        days = None
        rate = None
        if f.room.room_type == kind or (kind == "normal" and f.room.room_type != "icu"):
            days, rate = f.room.days, f.room.rate_per_day
        if not days and rate:
            days = int((billed / rate).to_integral_value())
        if not days:
            days = f.stay_days
        if not days or days <= 0:
            ctx.shared.setdefault("doubts", []).append("room_days_unknown")
            details.append(f"{kind} room days unknown; not capped")
            continue
        if not rate:
            rate = billed / days
        allowed_total = limit * days
        if rate > limit:
            with localcontext() as c:
                c.prec = 28
                ratio = limit / rate
            ctx.shared.setdefault("proportion", ratio)
            ctx.shared["proportion_text"] = (f"room charged ₹{rate:,.0f}/day but the plan allows ₹{limit:,.0f}/day, "
                                             f"so this is paid at {limit:,.0f} ÷ {rate:,.0f} = {ratio * 100:.0f}%")
            remaining = allowed_total
            for ln in lines:
                share = min(ln.billed, remaining)
                remaining -= share
                total_cut += L.cap_line(ln.line_id, share, rule=ctx.rule_id, clause=ctx.clause,
                                        reason=f"Room limit ₹{limit:,.0f}/day × {days} days (charged ₹{rate:,.0f}/day)")
            details.append(f"{'ICU' if kind == 'icu' else 'Normal'} room ₹{rate:,.0f}/day over limit ₹{limit:,.0f}/day for {days} days")
        else:
            details.append(f"{'ICU' if kind == 'icu' else 'Normal'} room ₹{rate:,.0f}/day within limit ₹{limit:,.0f}/day")
    if not details:
        details.append("No room rent on the bill")
    L.record(ctx.rule_id, ctx.clause, total_cut > 0, "; ".join(details), total_cut)


@rule("proportional_deduction")
def proportional_deduction(ctx: RuleContext) -> None:
    ratio = ctx.shared.get("proportion")
    if ratio is None:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, "Room rent within limit; no proportionate deduction")
        return
    total = ZERO
    for ln in ctx.ledger.by_category(*ctx.cfg.get("applies_to", [])):
        # each reduced line is paid in whole rupees (half up), as the insurer's own ledger does:
        # nursing 3,200 x 6,000/10,800 = 1,777.78 -> 1,778. Summing unrounded lines is ₹1 off (CLM010, CLM015).
        total += ctx.ledger.cap_line(ln.line_id, rupees(ln.allowed * ratio), rule=ctx.rule_id, clause=ctx.clause,
                                     reason=f"Reduced because the {ctx.shared.get('proportion_text')}")
    ctx.ledger.record(ctx.rule_id, ctx.clause, total > 0,
                      f"Linked charges reduced: the {ctx.shared.get('proportion_text')}", total)


@rule("sub_limit")
def sub_limit(ctx: RuleContext) -> None:
    f, cfg = ctx.facts, ctx.cfg
    cond = cfg["condition"]
    if not _has_condition(f, cond):
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"Not a {cond} claim")
        return
    units = f.eyes if cfg.get("per") == "eye" else 1
    cap = D(cfg["amount"]) * units
    adm = ctx.ledger.admissible()
    if adm > cap:
        cut = ctx.ledger.deduct_claim(adm - cap, rule=ctx.rule_id, clause=ctx.clause,
                                      reason=f"{cond.title()} sub-limit ₹{cap:,.0f}" + (f" ({units} eye)" if cfg.get("per") == "eye" else ""))
        ctx.ledger.record(ctx.rule_id, ctx.clause, True, f"Admissible ₹{adm:,.2f} capped at ₹{cap:,.0f}", cut)
    else:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"Admissible ₹{adm:,.2f} within ₹{cap:,.0f} sub-limit")


TYPE_WORDS = {"daycare": "day-care", "inpatient": "inpatient"}


def when_ok(ctx: RuleContext, when: dict | None) -> tuple[bool, str]:
    if not when:
        return True, "applies to every claim"
    f = ctx.facts
    reasons = []
    if "age_gte" in when:
        age = f.age_at_admission
        if age is None:
            ctx.shared.setdefault("doubts", []).append("age_unknown")
            return False, "age unknown"
        if age < int(when["age_gte"]):
            return False, f"age {age} below {when['age_gte']}"
        reasons.append(f"age {age} ≥ {when['age_gte']}")
    if "age_lt" in when:
        age = f.age_at_admission
        if age is None or age >= int(when["age_lt"]):
            return False, f"age {age} not below {when['age_lt']}"
        reasons.append(f"age {age} < {when['age_lt']}")
    if "network" in when:
        if f.network is None:
            return False, "network status of the hospital unknown"
        if bool(f.network) != bool(when["network"]):
            return False, "network hospital" if f.network else "non-network hospital"
        reasons.append("network hospital" if when["network"] else "non-network hospital")
    if "claim_type" in when:
        if f.claim_type not in (when["claim_type"] if isinstance(when["claim_type"], list) else [when["claim_type"]]):
            return False, f"{TYPE_WORDS.get(f.claim_type, f.claim_type)} claim"
        reasons.append(f"{TYPE_WORDS.get(f.claim_type, f.claim_type)} claim")
    if "condition" in when:
        if not _has_condition(f, when["condition"]):
            return False, f"not {when['condition']}"
        reasons.append(when["condition"])
    if "accident" in when:
        if bool(f.is_accident) != bool(when["accident"]):
            return False, "not an accident" if when["accident"] else "accident"
        reasons.append("accident" if when["accident"] else "not an accident")
    for key, test, word in (("stay_days_gte", lambda n, v: n >= v, "≥"), ("stay_days_lt", lambda n, v: n < v, "<")):
        if key in when:
            n = f.stay_days
            if n is None:
                ctx.shared.setdefault("doubts", []).append("stay_days_unknown")
                return False, "length of stay unknown"
            if not test(n, int(when[key])):
                return False, f"stay {n} days not {word} {when[key]}"
            reasons.append(f"stay {n} days {word} {when[key]}")
    if "plan" in when:
        if not f.policy or f.policy.plan not in (when["plan"] if isinstance(when["plan"], list) else [when["plan"]]):
            return False, "plan not covered"
    return True, ", ".join(reasons)


@rule("co_pay")
def co_pay(ctx: RuleContext) -> None:
    """One co-pay (percent, optional when), or several that add up (parts) with a ceiling on the total:
        - use: co_pay
          max_total_percent: 30
          parts:
            - { id: age_co_pay, percent: 20, clause: "6.1" }
            - { id: non_network_co_pay, percent: 15, when: { network: false }, clause: "6.2" }
    Every part is a % of the same amount (what is admissible after all other deductions), so 20% + 15% is 35% of
    it, cut to 30%. The part that would go over the ceiling is the one reduced; each part cites its own clause."""
    if "parts" in ctx.cfg:
        return _co_pay_parts(ctx)
    ok, why = when_ok(ctx, ctx.cfg.get("when"))
    pct = D(ctx.cfg["percent"])
    if not ok:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"Co-pay {pct}% not applied: {why}")
        return
    adm = ctx.ledger.admissible()
    amount = adm * pct / 100
    cut = ctx.ledger.deduct_claim(amount, rule=ctx.rule_id, clause=ctx.clause, reason=f"Co-pay {pct}% ({why})")
    ctx.ledger.record(ctx.rule_id, ctx.clause, cut > 0, f"Co-pay {pct}% of ₹{adm:,.2f} ({why})", cut)


def _co_pay_parts(ctx: RuleContext) -> None:
    cfg = ctx.cfg
    ceiling = D(cfg["max_total_percent"]) if cfg.get("max_total_percent") is not None else None
    adm = ctx.ledger.admissible()           # one base for every part, taken before any of them is deducted
    used = ZERO
    for part in cfg["parts"]:
        pid, clause = part.get("id") or ctx.rule_id, part.get("clause") or ctx.clause
        pct = D(part["percent"])
        name = part.get("label") or pid.replace("_", " ")
        ok, why = when_ok(ctx, part.get("when"))
        if not ok:
            ctx.ledger.record(pid, clause, False, f"{name.capitalize()} {pct}% not applied: {why}")
            continue
        take = pct if ceiling is None else max(min(pct, ceiling - used), ZERO)
        used += take
        capped = f"; limited to {take}% so the total co-pay stays at {ceiling}%" if take < pct else ""
        if take <= 0:
            ctx.ledger.record(pid, clause, False, f"{name.capitalize()} {pct}% not applied: total co-pay already at {ceiling}%")
            continue
        cut = ctx.ledger.deduct_claim(adm * take / 100, rule=pid, clause=clause,
                                      reason=f"{name.capitalize()} {pct}% ({why}){capped}")
        ctx.ledger.record(pid, clause, cut > 0, f"{name.capitalize()} {pct}% of ₹{adm:,.2f} ({why}){capped}", cut)


@rule("sum_insured_limit")
def sum_insured_limit(ctx: RuleContext) -> None:
    si = ctx.facts.policy.sum_insured if ctx.facts.policy else ZERO
    adm = ctx.ledger.admissible()
    if si and adm > si:
        cut = ctx.ledger.deduct_claim(adm - si, rule=ctx.rule_id, clause=ctx.clause, reason=f"Capped at sum insured ₹{si:,.0f}")
        ctx.ledger.record(ctx.rule_id, ctx.clause, True, f"Capped at sum insured ₹{si:,.0f}", cut)
    else:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"Within sum insured ₹{si:,.0f}" if si else "Sum insured unknown")


@rule("percent_cap")
def percent_cap(ctx: RuleContext) -> None:
    """Generic: pay at most N% of admissible (or a flat amount) when a condition holds.
    Lets a change request add a new limit without code."""
    ok, why = when_ok(ctx, ctx.cfg.get("when"))
    if not ok:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"Not applied: {why}")
        return
    adm = ctx.ledger.admissible()
    cap = adm
    if "percent" in ctx.cfg:
        cap = min(cap, adm * D(ctx.cfg["percent"]) / 100)
    if "amount" in ctx.cfg:
        cap = min(cap, D(ctx.cfg["amount"]))
    cut = ctx.ledger.deduct_claim(adm - cap, rule=ctx.rule_id, clause=ctx.clause, reason=ctx.cfg.get("reason", f"Limit ({why})"))
    ctx.ledger.record(ctx.rule_id, ctx.clause, cut > 0, ctx.cfg.get("reason", "Limit") + f" ({why})", cut)


@rule("exclude_category")
def exclude_category(ctx: RuleContext) -> None:
    """Generic: make listed categories non-payable when a condition holds."""
    ok, why = when_ok(ctx, ctx.cfg.get("when"))
    if not ok:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"Not applied: {why}")
        return
    total = ZERO
    for ln in ctx.ledger.by_category(*ctx.cfg.get("categories", [])):
        total += ctx.ledger.cap_line(ln.line_id, ZERO, rule=ctx.rule_id, clause=ctx.clause,
                                     reason=ctx.cfg.get("reason", f"{ln.category} not payable"))
    ctx.ledger.record(ctx.rule_id, ctx.clause, total > 0, ctx.cfg.get("reason", "Excluded categories"), total)


# ---- general rules: new benefits as configuration, no code ---------------------------------------
WHEN_KEYS = {"age_gte", "age_lt", "network", "claim_type", "condition", "plan", "accident", "stay_days_gte", "stay_days_lt"}
LIMIT_KEYS = {"amount", "pct_of_si", "pct", "per_day"}


def select_lines(ctx: RuleContext, spec: dict | None):
    """Bill lines a rule is about: by category and/or words in the description ('ambulance', 'ayush').
    None means the whole claim."""
    if not spec:
        return None
    cats = set(spec.get("categories") or [])
    words = [w.lower() for w in spec.get("match") or []]
    return [ln for ln in ctx.ledger.lines
            if (not cats or ln.category in cats) and (not words or any(w in ln.description.lower() for w in words))]


def _cap_for(ctx: RuleContext, limit: dict, base: Decimal) -> tuple[Decimal, list[str]]:
    """The smallest of every limit given: a flat amount, a % of the sum insured, a % of the amount itself,
    or an amount per day of stay."""
    f = ctx.facts
    caps: list[tuple[Decimal, str]] = []
    if "amount" in limit:
        caps.append((D(limit["amount"]), f"₹{D(limit['amount']):,.0f}"))
    if "pct_of_si" in limit and f.policy and f.policy.sum_insured:
        v = f.policy.sum_insured * D(limit["pct_of_si"]) / 100
        caps.append((v, f"{limit['pct_of_si']}% of sum insured = ₹{v:,.0f}"))
    if "pct" in limit:
        caps.append((base * D(limit["pct"]) / 100, f"{limit['pct']}% of ₹{base:,.0f}"))
    if "per_day" in limit:
        days = f.stay_days
        if days is None:
            ctx.shared.setdefault("doubts", []).append("stay_days_unknown")
        else:
            days = max(days, 1)
            v = D(limit["per_day"]) * days
            caps.append((v, f"₹{D(limit['per_day']):,.0f}/day × {days} days"))
    if not caps:
        return base, []
    cap = min(c for c, _ in caps)
    return cap, [t for c, t in caps if c == cap]


@rule("benefit_limit")
def benefit_limit(ctx: RuleContext) -> None:
    """Pay at most a limit for some bill lines, or for the whole claim, when a condition holds.
    Covers most benefit wording: 'ambulance up to ₹2,000', 'AYUSH treatment up to 25% of the sum insured',
    'modern treatments paid at 50%', 'daily cash up to ₹1,000 per day', each optionally for an age, network,
    condition or length of stay."""
    cfg = ctx.cfg
    name = cfg.get("reason") or ctx.rule_id.replace("_", " ")
    ok, why = when_ok(ctx, cfg.get("when"))
    if not ok:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"{name}: not applied ({why})")
        return
    lines = select_lines(ctx, cfg.get("lines"))
    if lines is not None and not lines:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"{name}: no matching charges on the bill")
        return
    base = sum((ln.allowed for ln in lines), ZERO) if lines is not None else ctx.ledger.admissible()
    cap, how = _cap_for(ctx, cfg.get("limit") or {}, base)
    if base <= cap:
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"{name}: ₹{base:,.2f} within the limit ({', '.join(how) or 'none'})")
        return
    reason = f"{name}: limited to {', '.join(how)}"
    if lines is None:
        cut = ctx.ledger.deduct_claim(base - cap, rule=ctx.rule_id, clause=ctx.clause, reason=reason)
    else:
        cut, remaining = ZERO, cap
        for ln in lines:                       # fill the limit line by line, in bill order
            keep = min(ln.allowed, max(remaining, ZERO))
            remaining -= keep
            cut += ctx.ledger.cap_line(ln.line_id, keep, rule=ctx.rule_id, clause=ctx.clause, reason=reason)
    ctx.ledger.record(ctx.rule_id, ctx.clause, cut > 0, f"{reason} (claimed ₹{base:,.2f})", cut)


@rule("officer_check")
def officer_check(ctx: RuleContext) -> None:
    """A clause the engine cannot price: when it may apply, the claim goes to the officer with the question to
    answer instead of being priced as if the clause did not exist. Changes no amount."""
    cfg = ctx.cfg
    ok, why = when_ok(ctx, cfg.get("when"))
    lines = select_lines(ctx, cfg.get("lines"))
    if not ok or (lines is not None and not lines):
        ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"Check not needed: {why if not ok else 'no matching charges'}")
        return
    text = str(cfg["check"]).strip()
    if cfg.get("block", True):
        ctx.shared.setdefault("doubts", []).append(f"check: {text}")
    else:
        ctx.shared.setdefault("notes", []).append(text)
    ctx.ledger.record(ctx.rule_id, ctx.clause, False, f"Officer to check: {text}")
