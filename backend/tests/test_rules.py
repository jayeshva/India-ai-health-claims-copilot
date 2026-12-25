from datetime import date
from decimal import Decimal

from app.core.facts import ClaimFacts, LineItem, PolicyRecord, RoomInfo
from app.documents.categorise import categorise, conditions_for
from app.rules import engine
from app.rules.engine import adjudicate


def facts(plan, si, lines, *, dob="1976-04-23", start="2022-12-23", adm="2026-11-21", dis="2026-11-27",
          room=None, diagnosis="Dengue fever", eyes=1):
    items = []
    for i, (desc, amt) in enumerate(lines):
        cat, np = categorise(desc)
        items.append(LineItem(id=f"L{i+1}", description=desc, category=cat or "other", non_payable_item=np, amount=Decimal(amt)))
    f = ClaimFacts(claim_id="T", policy_number="P", admission_date=date.fromisoformat(adm), discharge_date=date.fromisoformat(dis),
                   diagnosis=diagnosis, line_items=items, room=room or RoomInfo(), eyes=eyes,
                   policy=PolicyRecord(policy_number="P", plan=plan, sum_insured=Decimal(si),
                                       date_of_birth=date.fromisoformat(dob), first_policy_start_date=date.fromisoformat(start)))
    f.conditions = conditions_for(diagnosis)
    return f


CLM003 = [("Room rent", 108000), ("Nursing charges", 4800), ("Doctor visit charges", 7200), ("Pharmacy", 11100),
          ("Diagnostics", 4800), ("Consumables", 1200), ("Admission kit", 1200), ("Cosmetic charges", 400), ("Attendant charges", 600)]


def test_clm003_room_rent_proportional_matches_gold():
    r = adjudicate(facts("smart", 1000000, CLM003, room=RoomInfo(rate_per_day=Decimal(18000), days=6)))
    assert r.payable_amount == Decimal(83767)
    assert r.total_billed == Decimal(139300)
    assert r.decision == "partial"
    assert set(r.clauses) == {"4.1", "4.2", "5.1"}
    r.ledger.check_balance()


def test_room_days_derived_from_stay_when_rate_missing():
    r = adjudicate(facts("smart", 1000000, CLM003))
    assert r.payable_amount == Decimal(83767)


def test_senior_cataract_sublimit_then_copay():
    lines = [("Cataract surgery package", 60000), ("Pharmacy", 4000), ("Admission kit", 500)]
    r = adjudicate(facts("senior", 300000, lines, dob="1951-02-22", diagnosis="Cataract", start="2022-01-01"))
    assert r.payable_amount == Decimal(24000)   # 30,000 sub-limit then 20% co-pay
    assert r.decision == "partial"


def test_smart_copay_only_from_61():
    lines = [("Pharmacy", 10000)]
    young = adjudicate(facts("smart", 500000, lines, dob="1970-01-01"))
    old = adjudicate(facts("smart", 500000, lines, dob="1960-01-01"))
    assert young.payable_amount == 10000 and old.payable_amount == 9000


def test_initial_waiting_period_rejects_illness_not_accident():
    lines = [("Pharmacy", 10000)]
    r = adjudicate(facts("family", 500000, lines, start="2026-11-10", adm="2026-11-21"))
    assert r.decision == "reject" and r.payable_amount == 0
    f = facts("family", 500000, lines, start="2026-11-10", adm="2026-11-21", diagnosis="Fracture of radius")
    f.is_accident = True
    assert adjudicate(f).payable_amount == 10000


def test_specific_waiting_period_cataract():
    lines = [("Cataract surgery package", 30000)]
    r = adjudicate(facts("smart", 500000, lines, diagnosis="Cataract", start="2025-06-01"))
    assert r.decision == "reject"


def test_small_non_payable_deduction_is_approve():
    lines = [("Room rent", 20000), ("Pharmacy", 31300), ("Admission kit", 650)]
    r = adjudicate(facts("smart", 500000, lines, room=RoomInfo(rate_per_day=Decimal(3333), days=6)))
    assert r.decision == "approve"


def test_higher_copay_never_increases_payment():
    f = facts("senior", 300000, [("Pharmacy", 50000)], dob="1950-01-01")
    base = adjudicate(f).payable_amount
    pack = engine.select("senior", f.admission_date).model_copy(deep=True)
    for r in pack.rules:
        if r["use"] == "co_pay":
            r["percent"] = 30
    ledger, _ = engine.run_rules(f, pack)
    assert ledger.payable <= base


def test_rule_versions_are_per_plan_and_old_keys_still_resolve():
    from app.rules import packs
    p = packs.select("smart", date(2025, 6, 1))
    assert "/" not in p.key and p.key.startswith("smart@") and p.path == f"smart/{p.version}.yaml"
    assert packs.find(f"smart/hospitalisation@{p.version}") is p        # keys stored on earlier claims
    assert packs.norm_key("senior/hospitalisation@1.0.0") == "senior@1.0.0"


def test_a_date_before_every_version_never_gets_a_later_one(monkeypatch):
    from app.rules import packs
    mk = lambda v, d: packs.ClaimPack(plan="t", version=v, effective_from=d, rules=[])   # noqa: E731
    old, new = mk("1.0.0", date(2024, 1, 1)), mk("2.0.0", date(2027, 1, 1))
    old.effective_to = date(2024, 12, 31)                                   # a gap: nothing in force in 2025-26
    monkeypatch.setattr(packs, "load_all", lambda root=None: (old, new))
    assert packs.select("t", date(2026, 6, 1)).version == "1.0.0"         # latest started, never the 2027 one
    assert packs.select("t", date(2027, 1, 1)).version == "2.0.0"
    assert packs.select("t", date(2020, 1, 1)).version == "1.0.0"


def test_old_layout_files_move_to_plan_folders(tmp_path):
    from app.rules import packs
    old = tmp_path / "gold" / "hospitalisation" / "1.0.0.yaml"
    old.parent.mkdir(parents=True)
    old.write_text("plan: gold\nclaim_type: hospitalisation\nversion: 1.0.0\nchangelog: vs gold/hospitalisation@0.9.0\n"
                   "effective_from: '2024-01-01'\nrules: []\n")
    assert packs.migrate_layout(tmp_path) == 1
    new = tmp_path / "gold" / "1.0.0.yaml"
    assert new.exists() and not old.parent.exists()
    assert "claim_type" not in new.read_text() and "vs gold@0.9.0" in new.read_text()
    assert packs.load_all(str(tmp_path))[0].key == "gold@1.0.0"


# CLM002, CLM007, CLM014 of the gold set: the bill says "Room: ICU @ Rs X/day" but prints the charge as "Room rent".
# The ICU limit applies (2% of sum insured, or the plan's ICU amount), so nothing is capped or reduced.
CLM002 = [("Room rent", 10800), ("Nursing charges", 1600), ("Doctor visit charges", 2400), ("Pharmacy", 4500),
          ("Diagnostics", 7000), ("Consumables", 3600), ("Toiletries", 1200), ("Diet charges for attendant", 1200),
          ("Attendant charges", 600)]
CLM014 = [("Room rent", 42000), ("Nursing charges", 4800), ("Doctor visit charges", 7200), ("Pharmacy", 6700),
          ("Diagnostics", 6000), ("Consumables", 3400), ("Toiletries", 400)]


def test_icu_stay_billed_as_room_rent_gets_the_icu_limit():
    icu = RoomInfo(room_type="icu", rate_per_day=Decimal(5400), days=2, description="ICU @ Rs 5,400/day x 2")
    r = adjudicate(facts("smart", 300000, CLM002, dob="1985-12-10", start="2022-06-07", adm="2026-10-02", dis="2026-10-04",
                         room=icu, diagnosis="Pneumonia"))
    assert r.payable_amount == Decimal(29900)          # gold: only the non-payables come off
    assert r.decision == "partial" and r.clauses == ["5.1"]
    r.ledger.check_balance()


def test_same_bill_in_a_normal_room_is_still_capped():
    normal = RoomInfo(room_type="normal", rate_per_day=Decimal(5400), days=2)
    r = adjudicate(facts("smart", 300000, CLM002, dob="1985-12-10", start="2022-06-07", adm="2026-10-02", dis="2026-10-04",
                         room=normal, diagnosis="Pneumonia"))
    assert r.payable_amount < Decimal(29900) and {"4.1", "4.2"} <= set(r.clauses)


def test_senior_icu_then_copay():
    icu = RoomInfo(room_type="icu", rate_per_day=Decimal(7000), days=6)
    r = adjudicate(facts("senior", 1000000, CLM014, dob="1955-01-08", start="2023-12-05", room=icu, diagnosis="Pneumonia"))
    assert r.payable_amount == Decimal(56080)          # gold: (70,500 − 400 toiletries) × 80%
    assert r.clauses == ["5.1", "6.1"]


def test_icu_read_from_the_room_text_when_the_type_is_missing():
    from app.documents.schema import validate_reading
    raw = {"page_type": "bill", "room": {"text": "ICU @ Rs 5,400/day x 2", "rate_per_day": 5400, "days": 2}}
    assert validate_reading(raw).room.type == "icu"


def test_fraud_flag_clause_is_not_cited_for_the_payable():
    from app.core.facts import FraudSignal
    r = adjudicate(facts("smart", 1000000, CLM003, room=RoomInfo(rate_per_day=Decimal(18000), days=6)),
                   [FraudSignal(flag="total_mismatch", detector="totals", message="x")])
    assert r.decision == "query" and "7.4" not in r.clauses


def test_family_icu_small_deduction_is_approve():
    lines = [("Room rent", 50400), ("Nursing charges", 4800), ("Doctor visit charges", 7200), ("Pharmacy", 11100),
             ("Diagnostics", 6400), ("Consumables", 4000), ("Toiletries", 400), ("Diet charges for attendant", 600)]
    icu = RoomInfo(room_type="icu", rate_per_day=Decimal(8400), days=6)
    r = adjudicate(facts("family", 300000, lines, dob="1970-06-13", start="2024-05-31", adm="2026-10-14", dis="2026-10-20",
                         room=icu, diagnosis="Pneumonia"))
    assert (r.decision, r.payable_amount) == ("approve", Decimal(83900))     # gold CLM007
