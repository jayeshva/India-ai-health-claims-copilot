"""General rule types (benefit_limit, officer_check) and the rule-change stamp that reaches every process."""
from datetime import date
from decimal import Decimal

from app.core import settings_store
from app.core.facts import ClaimFacts, LineItem, PolicyRecord
from app.db import migrate
from app.policies.compiler import validate
from app.rules import packs
from app.rules.engine import decide, run_rules
from app.rules.packs import ClaimPack


def _facts(lines, *, adm="2026-11-21", dis="2026-11-24", dob="1976-04-23", network=True, diagnosis="Dengue fever"):
    items = [LineItem(id=f"L{i + 1}", description=d, category=c, amount=Decimal(a)) for i, (d, c, a) in enumerate(lines)]
    return ClaimFacts(claim_id="T", policy_number="P", network=network, diagnosis=diagnosis, line_items=items,
                      admission_date=date.fromisoformat(adm), discharge_date=date.fromisoformat(dis),
                      policy=PolicyRecord(policy_number="P", plan="smart", sum_insured=Decimal(500000),
                                          date_of_birth=date.fromisoformat(dob), first_policy_start_date=date(2020, 1, 1)))


def _run(facts, rules):
    pack = ClaimPack(plan="test", version="9.9.9", effective_from=date(2020, 1, 1), rules=rules)
    ledger, shared = run_rules(facts, pack)
    return ledger, shared, pack


BILL = [("Room rent", "room_rent", 9000), ("Ambulance charges", "other", 3500), ("Ayurvedic therapy", "procedure", 20000),
        ("Pharmacy", "pharmacy", 6000)]


def test_benefit_limit_caps_matching_lines_only():
    ledger, _, _ = _run(_facts(BILL), [{"use": "benefit_limit", "id": "ambulance_limit", "clause": "6.4",
                                        "lines": {"match": ["ambulance"]}, "limit": {"amount": 2000}, "reason": "Ambulance limit"}])
    amb = ledger.line("L2")
    assert amb.allowed == Decimal(2000)
    assert ledger.payable == Decimal(9000 + 2000 + 20000 + 6000)
    assert ledger.entries[0].clause == "6.4" and "Ambulance limit" in ledger.entries[0].reason
    ledger.check_balance()


def test_benefit_limit_smallest_of_several_limits_and_per_day():
    # 3 days at ₹1,000/day = ₹3,000 is less than 25% of the ₹20,000 charge? No: 25% = ₹5,000, so ₹3,000 wins
    ledger, _, _ = _run(_facts(BILL), [{"use": "benefit_limit", "id": "ayush", "clause": "6.5", "lines": {"match": ["ayurved"]},
                                        "limit": {"pct": 25, "per_day": 1000}}])
    assert ledger.line("L3").allowed == Decimal(3000)


def test_benefit_limit_whole_claim_with_condition():
    rule = {"use": "benefit_limit", "id": "non_network", "clause": "8.1", "limit": {"pct": 80}, "when": {"network": False}}
    ledger, _, _ = _run(_facts(BILL, network=True), [rule])
    assert ledger.payable == Decimal(38500)                     # network hospital: not applied
    ledger, _, _ = _run(_facts(BILL, network=False), [rule])
    assert ledger.payable == Decimal(30800)                     # 80% of 38,500
    ledger.check_balance()


def test_benefit_limit_stay_condition():
    rule = {"use": "benefit_limit", "id": "short_stay", "clause": "8.2", "limit": {"amount": 10000}, "when": {"stay_days_lt": 2}}
    ledger, _, _ = _run(_facts(BILL, dis="2026-11-22"), [rule])
    assert ledger.payable == Decimal(10000)
    ledger, _, _ = _run(_facts(BILL), [rule])
    assert ledger.payable == Decimal(38500)


def test_officer_check_queries_the_claim_without_changing_money():
    rule = {"use": "officer_check", "id": "organ_donor", "clause": "6.9", "lines": {"match": ["donor"]},
            "check": "Organ donor expenses: confirm the recipient is the insured member"}
    f = _facts([*BILL, ("Donor screening", "diagnostics", 4000)])
    ledger, shared, pack = _run(f, [rule])
    assert ledger.payable == Decimal(42500)
    decision, reasons = decide(f, ledger, pack, [], shared.get("doubts", []))
    assert decision == "query"
    assert reasons == ["Needs officer: Organ donor expenses: confirm the recipient is the insured member"]
    # nothing to check on a claim without donor charges
    ledger, shared, pack = _run(_facts(BILL), [rule])
    assert decide(_facts(BILL), ledger, pack, [], shared.get("doubts", []))[0] != "query"


def test_validate_new_rule_types():
    clauses = {"6.4": "Ambulance ...", "6.9": "Organ donor ..."}
    ok = [{"use": "benefit_limit", "id": "a", "clause": "6.4", "lines": {"match": ["ambulance"]}, "limit": {"amount": 2000}},
          {"use": "officer_check", "id": "b", "clause": "6.9", "check": "Confirm the recipient"}]
    assert validate(ok, clauses)[0] == []
    bad = [{"use": "benefit_limit", "id": "a", "clause": "6.4", "limit": {"pct": 150}},
           {"use": "benefit_limit", "id": "c", "clause": "6.4", "limit": {"rupees": 5}},
           {"use": "benefit_limit", "id": "d", "clause": "6.4", "limit": {"amount": 1}, "lines": {"categories": ["taxi"]}},
           {"use": "benefit_limit", "id": "e", "clause": "6.4", "limit": {"amount": 1}, "when": {"income_gte": 5}},
           {"use": "officer_check", "id": "f", "clause": "6.9"}]
    errs = " | ".join(validate(bad, clauses)[0])
    for text in ("over 100%", "limit needs one of", "taxi not bill categories", "unknown condition income_gte", "missing check"):
        assert text in errs


def test_rule_change_reaches_other_processes(monkeypatch):
    migrate()
    first = packs.load_all()
    assert packs.load_all() is first             # cached
    # another process published: it bumped the stamp in the database
    settings_store.put(packs.STAMP_KEY, "published-elsewhere")
    packs._seen["at"] = float("-inf")           # as if CHECK_EVERY seconds have passed
    again = packs.load_all()
    assert packs._seen["stamp"] == "published-elsewhere"
    assert again is not first and [p.key for p in again] == [p.key for p in first]    # re-read the rule files
    # and a reload here announces itself
    packs.reload()
    assert settings_store.get(packs.STAMP_KEY) == packs._seen["stamp"] != "published-elsewhere"
