"""Change request M7 (Starr Health, new policy year from 1 Jan 2027): day-care claims and the non-network co-pay.
Rules come from the claim packs (smart|family|senior/2.0.0.yaml), never from a prompt. No model or Starr calls here."""
from datetime import date
from decimal import Decimal

import pytest

from app.core.facts import ClaimFacts, PolicyRecord, RoomInfo, norm_claim_type
from app.documents.schema import validate_reading
from app.pipeline import claim_type as ct
from app.pipeline.reconcile import reconcile
from app.pipeline.stress import stress_test
from app.rules import packs
from app.rules.engine import adjudicate

from test_rules import facts

GENERAL = [("Room rent", 16000), ("Nursing charges", 4000), ("Doctor visit charges", 6000), ("Pharmacy", 14000),
           ("Diagnostics", 8000), ("Consumables", 2000), ("Toiletries", 500)]          # 50,500 billed, 50,000 admissible


def m7(plan, lines, *, adm="2027-01-12", dis="2027-01-16", network=None, kind="inpatient", dob="1958-03-01", **kw):
    f = facts(plan, 1000000, lines, adm=adm, dis=dis, dob=dob, **kw)
    f.network, f.claim_type = network, kind
    return f


def ledger_cut(r, rule):
    return sum((t.effect for t in r.ledger.trace if t.rule == rule and t.applied), Decimal(0))


# ---- the 1 Jan 2027 cut-off -------------------------------------------------------------------------------------
@pytest.mark.parametrize("plan", ["smart", "family", "senior"])
def test_rule_version_by_admission_date_cut_off(plan):
    assert packs.select(plan, date(2026, 12, 31)).version == "1.0.0"
    assert packs.select(plan, date(2027, 1, 1)).version == "2.0.0"
    assert packs.select(plan, date(2027, 6, 30)).version == "2.0.0"


def test_claim_admitted_before_the_cut_off_keeps_todays_rules_even_if_discharged_after():
    f = m7("senior", GENERAL, adm="2026-12-30", dis="2027-01-03", network=False)
    r = adjudicate(f)
    assert r.pack == "senior@1.0.0"
    assert r.payable_amount == Decimal(40000)             # 20% co-pay only: no non-network co-pay before 2027
    assert "6.2" not in r.clauses


# ---- non-network co-pay -------------------------------------------------------------------------------------------
def test_brief_example_senior_non_network_capped_at_30_percent():
    r = adjudicate(m7("senior", GENERAL, network=False))
    assert r.pack == "senior@2.0.0"
    assert r.payable_amount == Decimal(35000)             # 50,000 after deductions: 20% + 15% = 35%, capped at 30%
    assert ledger_cut(r, "age_co_pay") == Decimal(10000)
    assert ledger_cut(r, "non_network_co_pay") == Decimal(5000)   # the part over the ceiling is the one reduced
    assert set(r.clauses) == {"5.1", "6.1", "6.2"}
    assert r.decision == "partial"
    r.ledger.check_balance()


def test_senior_network_hospital_pays_age_co_pay_only():
    r = adjudicate(m7("senior", GENERAL, network=True))
    assert r.payable_amount == Decimal(40000)
    assert "6.2" not in r.clauses


def test_smart_61_plus_non_network_adds_up_to_25_percent():
    r = adjudicate(m7("smart", GENERAL, network=False, dob="1960-01-01"))       # 67 at admission
    assert r.payable_amount == Decimal(37500)             # 10% + 15% = 25%, under the 30% ceiling
    assert set(r.clauses) >= {"6.1", "6.2"}


def test_smart_under_61_non_network_pays_15_percent():
    r = adjudicate(m7("smart", GENERAL, network=False, dob="1980-01-01"))
    assert r.payable_amount == Decimal(42500)
    assert "6.1" not in r.clauses and "6.2" in r.clauses


def test_family_non_network_pays_15_percent_and_network_pays_nothing():
    assert adjudicate(m7("family", GENERAL, network=False)).payable_amount == Decimal(42500)
    assert adjudicate(m7("family", GENERAL, network=True)).payable_amount == Decimal(50000)


def test_co_pay_comes_after_every_other_deduction():
    lines = [("Cataract surgery package", 60000), ("Pharmacy", 4000), ("Admission kit", 500)]
    f = m7("senior", lines, network=False, diagnosis="Cataract", start="2020-01-01", adm="2027-02-01", dis="2027-02-01",
           kind="daycare")
    r = adjudicate(f)
    assert r.payable_amount == Decimal(21000)             # 30,000 cataract sub-limit, then 30% total co-pay
    assert set(r.clauses) == {"4.3", "5.1", "6.1", "6.2"}


def test_unknown_network_applies_no_network_co_pay_and_the_stress_test_asks():
    f = m7("senior", GENERAL, network=None)
    r = adjudicate(f)
    assert r.payable_amount == Decimal(40000)
    assert any("unknown" in t.detail for t in r.ledger.trace if t.rule == "non_network_co_pay")
    st = stress_test(f, r)
    alt = next(a for a in st["alternatives"] if a["label"] == "network:false")
    assert alt["payable"] == 35000 and alt["delta"] == -5000


# ---- day-care claims ------------------------------------------------------------------------------------------------
DAYCARE = [("Day care room charges", 9000), ("Nursing charges", 2000), ("Doctor visit charges", 3000),
           ("Pharmacy", 40000), ("Diagnostics", 4000), ("Consumables", 1500), ("Admission kit", 600),
           ("Documentation charges", 400)]                                     # 60,500 billed


def test_day_care_skips_room_cap_and_proportionate_deduction_but_keeps_non_payables():
    f = m7("family", DAYCARE, adm="2027-03-04", dis="2027-03-04", network=True, kind="daycare",
           room=RoomInfo(rate_per_day=Decimal(9000), days=1), diagnosis="Carcinoma breast, chemotherapy")
    r = adjudicate(f)
    assert r.payable_amount == Decimal(59500)             # only the 1,000 of non-payables
    assert set(r.clauses) == {"5.1"}
    assert r.decision == "approve"
    assert r.claim_type == "daycare" and r.reasons[0].startswith("Day-care claim")
    skipped = {t.rule: t.detail for t in r.ledger.trace if not t.applied}
    assert "day-care" in skipped["room_rent_cap"] and "day-care" in skipped["proportional_deduction"]


def test_same_bill_as_inpatient_is_still_room_capped():
    f = m7("family", DAYCARE, adm="2027-03-04", dis="2027-03-05", network=True, kind="inpatient",
           room=RoomInfo(rate_per_day=Decimal(9000), days=1))
    r = adjudicate(f)
    assert {"4.1", "4.2"} <= set(r.clauses)
    assert r.payable_amount < Decimal(59500)


def test_day_care_before_2027_keeps_the_room_cap():
    f = m7("family", DAYCARE, adm="2026-12-10", dis="2026-12-10", network=True, kind="daycare",
           room=RoomInfo(rate_per_day=Decimal(9000), days=1))
    r = adjudicate(f)
    assert r.pack == "family@1.0.0" and "4.1" in r.clauses


def test_day_care_waiting_period_still_applies():
    lines = [("Cataract surgery package", 30000)]
    f = m7("family", lines, adm="2027-02-01", dis="2027-02-01", kind="daycare", network=True, diagnosis="Cataract",
           start="2026-06-01")                                  # 8 months of cover, cataract needs 24
    assert adjudicate(f).decision == "reject"


def test_clause_text_comes_from_the_version_that_priced_the_claim():
    old = adjudicate(m7("senior", GENERAL, adm="2026-12-01", dis="2026-12-05"))
    new = adjudicate(m7("senior", GENERAL, network=False))
    q_old = next(e.quote for e in old.ledger.entries if e.clause == "6.1")
    q_new = next(e.quote for e in new.ledger.entries if e.clause == "6.1")
    assert "6.2" not in (q_old or "") and "6.2" in (q_new or "")


# ---- reading the claim type and the network from the documents -----------------------------------------------------
def page(pid, raw):
    return {"id": pid, "file": f"{pid}.pdf", "page_no": 1, "reading": validate_reading(raw)}


BILL = {"page_type": "bill", "hospital": "Sunrise Multispeciality Hospital", "bill_number": "B-77",
        "patient_name": "Naveen Das", "line_items": [{"description": "Pharmacy", "amount": "4000"}], "printed_total": "4000"}


def discharge(**kw):
    return {"page_type": "discharge", "patient_name": "Naveen Das", "admission_date": "04/03/2027",
            "discharge_date": "06/03/2027", "diagnosis": "Acute gastritis", **kw}


def test_day_care_when_the_discharge_summary_says_so():
    f, _ = reconcile("C1", "P", [page("d", discharge(admission_type="Day Care")), page("b", BILL)])
    assert f.claim_type == "daycare" and "Day Care" in f.claim_type_reason


def test_day_care_written_in_the_procedure_or_with_a_hyphen():
    f, _ = reconcile("C1", "P", [page("d", discharge(procedure="Day-care chemotherapy cycle 3")), page("b", BILL)])
    assert f.claim_type == "daycare"


def test_day_care_when_admitted_and_discharged_the_same_date():
    f, _ = reconcile("C1", "P", [page("d", discharge(discharge_date="04-03-2027")), page("b", BILL)])
    assert f.claim_type == "daycare" and f.claim_type_reason == "admitted and discharged on the same date"


def test_inpatient_otherwise():
    f, _ = reconcile("C1", "P", [page("d", discharge()), page("b", BILL)])
    assert f.claim_type == "inpatient" and f.claim_type_reason == "2-day stay"


def test_old_claim_type_reads_as_inpatient():
    assert norm_claim_type("hospitalisation") == "inpatient"
    assert norm_claim_type("Day-care") == "daycare" and norm_claim_type(None) == "inpatient"


def test_network_from_the_sender_wins_over_the_hospital_list(monkeypatch):
    monkeypatch.setattr(ct, "network_hospitals", lambda: ["Sunrise Multispeciality"])
    f, _ = reconcile("C1", "P", [page("d", discharge()), page("b", BILL)], network=False, network_source="intake")
    assert f.network is False and f.network_source == "intake"


def test_network_from_the_hospital_list_when_the_sender_did_not_say(monkeypatch):
    monkeypatch.setattr(ct, "network_hospitals", lambda: ["Sunrise Multispeciality Hospital Pvt Ltd"])
    f, _ = reconcile("C1", "P", [page("d", discharge()), page("b", BILL)])
    assert f.network is True and f.network_source == "hospital list"


def test_hospital_missing_from_the_list_stays_unknown_for_the_officer(monkeypatch):
    monkeypatch.setattr(ct, "network_hospitals", lambda: ["City Care Hospital"])
    f, _ = reconcile("C1", "P", [page("d", discharge()), page("b", BILL)])
    assert f.network is None and f.network_source is None


# ---- the test hook result -------------------------------------------------------------------------------------------
def test_hook_result_adds_claim_type_and_keeps_the_contract(monkeypatch):
    from app.db.migrate import migrate
    from app.pipeline import intake, process

    migrate()                                             # tables, when this test runs on its own
    pk = intake.create_claim("CLM-M7", "STH2401443", [("bill.png", b"\x89PNG\r\n\x1a\nfake", None)], source="eval_hook",
                             network=False, enqueue_job=False)
    pages = [page("d1", discharge(admission_type="Day Care", discharge_date="04/03/2027")), page("b1", BILL)]
    rows = [{**p, "file_sha": "x", "sha256": p["id"], "phash": "f" * 16, "page_type": p["reading"].page_type,
             "image_key": None, "status": "done", "reading": p["reading"].model_dump(mode="json")} for p in pages]
    monkeypatch.setattr(process, "step_render", lambda pk: ("2 pages", 0))
    monkeypatch.setattr(process, "step_read", lambda pk, cid, profile: ("read", 0))
    monkeypatch.setattr(process, "_load_pages", lambda pk: rows)
    monkeypatch.setattr(process, "get_policy", lambda n: PolicyRecord(
        policy_number=n, plan="family", member_name="Naveen Das", sum_insured=Decimal(500000),
        date_of_birth=date(1980, 1, 1), first_policy_start_date=date(2022, 1, 1)))
    process.process_claim(pk)
    out = intake.hook_status(pk)
    assert out["status"] == "ready"
    res = out["result"]
    assert set(res) == {"decision", "payable_amount", "fields", "fraud_flags", "claim_type"}
    assert set(res["fields"]) == {"patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed"}
    assert res["claim_type"] == "daycare"
    assert res["fraud_flags"] == []                       # a 2027 date on a test claim is not an impossible date
    assert res["payable_amount"] == 3400                  # 4,000 less the 15% non-network co-pay


def test_facts_default_is_inpatient():
    assert ClaimFacts(claim_id="x", policy_number="y").claim_type == "inpatient"
