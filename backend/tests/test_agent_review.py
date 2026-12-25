"""The optional AI agent review (LangGraph): the graph runs tools, the verify node sends a bad answer back, and the
result is stored beside the pipeline's with a comparison. The model is a scripted fake: no real model calls."""
from datetime import date
from decimal import Decimal

from app.agent import compare, graph, prompts, review, tools
from app.agent import settings as agent_settings
from app.ai.providers.base import ModelResponse, parse_json
from app.core.facts import PolicyRecord
from app.db import migrate, now, session
from app.models import Claim, File, Page, StepRun
from app.policies import vectors


class FakeGateway:
    """Replies with the scripted turns in order and records what each prompt contained."""
    tasks = {"agent_review": {"provider": "fake"}}

    def __init__(self, turns):
        self.turns, self.prompts = list(turns), []

    def run(self, req, *, prompt_version, validate, claim_id):
        self.prompts.append(req.prompt)
        return ModelResponse(text="", provider="fake", model="fake-1", cost_inr=0.5), validate(self.turns.pop(0))


POLICY = PolicyRecord(policy_number="STH9", plan="smart", plan_name="Starr Smart Health", member_name="Asha Rao", age=40,
                      sum_insured=Decimal("300000"), first_policy_start_date=date(2022, 1, 1))
FIELDS = {"patient_name": "Asha Rao", "admission_date": "2024-03-01", "discharge_date": "2024-03-04",
          "diagnosis": "Dengue fever", "total_billed": 50000}


def _claim(pk: str, reading: dict | None = None) -> str:
    migrate()
    with session() as s:
        s.add(Claim(id=pk, claim_id=f"C-{pk}", policy_number="STH9", source="upload", status="ready", received_at=now(),
                    policy={"plan": "smart"}, recommendation="partial", payable_amount=42000.0, total_billed=50000.0,
                    adjudication={"clauses": ["4.1", "4.2"], "pack": "smart/hospitalisation@1.1.0"},
                    result={"decision": "partial", "payable_amount": 42000, "fields": FIELDS, "fraud_flags": []}))
        s.flush()
        s.add(File(id=f"{pk}-f0", claim_pk=pk, filename="bill.pdf", mime="application/pdf", sha256="f", storage_key="k", size=1))
        s.flush()
        s.add(Page(id=f"{pk}-p1", claim_pk=pk, file_id=f"{pk}-f0", page_no=1, page_type="bill", status="done", image_key="x", sha256="s", phash="0",
                   reading=reading or {"patient_name": {"value": "Asha Rao", "box": [1, 2, 3, 4]}, "total": {"value": 50000}}))
    return pk


def test_keyword_fallback_finds_the_room_rent_clause():
    hits = vectors.keyword_search("smart", "room rent limit per day ICU", k=2)
    assert hits and hits[0]["clause"] == "4.1"


def test_the_graph_uses_tools_and_verify_sends_a_bad_answer_back(monkeypatch):
    pk = _claim("agent-1")
    final = {"decision": "partial", "payable_amount": 42000, "fields": FIELDS, "fraud_flags": [], "clauses": ["4.1"],
             "reasoning": ["Room rent above 1% of SI"], "confidence": "high"}
    fake = FakeGateway([
        {"thought": "who is covered", "tool": "get_policy", "args": {}},
        {"thought": "room limit", "tool": "search_policy", "args": {"query": "room rent limit"}},
        {"tool": "calc", "args": {"expression": "min(5000, 0.01*300000)*3"}},
        {"final": {**final, "payable_amount": 60000}},      # more than billed: verify must send it back
        {"final": final},
    ])
    monkeypatch.setattr(graph, "get_gateway", lambda profile=None: fake)
    monkeypatch.setattr(tools, "get_policy", lambda n: POLICY)
    out = review.run(pk)

    assert out["engine"] == "langgraph" and out["decision"] == "partial" and out["payable_amount"] == 42000
    assert [s["tool"] for s in out["steps"]] == ["get_policy", "search_policy", "calc"]
    assert '"value": 9000.0' in out["steps"][2]["result"]
    assert any("more than the total billed" in c for c in out["checks"])
    assert "FAILED A CHECK" in fake.prompts[-1]                 # the agent was told what to fix
    assert "Asha Rao" in fake.prompts[0] and "box" not in fake.prompts[0]   # page readings, without coordinates
    assert out["turns"] == 5 and out["cost_inr"] == 2.5
    assert out["compare"]["agree"] is True and out["compare"]["clauses"]["pipeline_only"] == ["4.2"]
    with session() as s:
        c = s.get(Claim, pk)
        assert c.agent["decision"] == "partial" and c.recommendation == "partial"   # the pipeline's result is untouched
        st = s.query(StepRun).filter_by(claim_pk=pk, step="agent_review").one()
        assert st.status == "done" and "agrees with the pipeline" in st.detail


def test_a_failed_review_is_recorded_and_never_raises(monkeypatch):
    pk = _claim("agent-2")

    def boom(profile=None):
        raise RuntimeError("no provider")
    monkeypatch.setattr(graph, "get_gateway", boom)
    out = review.run(pk)
    assert "no provider" in out["error"]
    with session() as s:
        assert s.get(Claim, pk).recommendation == "partial"
        assert s.query(StepRun).filter_by(claim_pk=pk, step="agent_review").one().status == "failed"


def test_compare_lists_what_differs():
    p = {"decision": "partial", "payable_amount": 42000, "fields": FIELDS, "fraud_flags": [], "clauses": ["4.1"]}
    a = {"decision": "query", "payable_amount": 40000, "fields": {**FIELDS, "diagnosis": "Malaria"},
         "fraud_flags": ["duplicate_bill"], "clauses": ["4.1", "7.4"]}
    d = compare.diff(p, a)
    assert not d["agree"] and not d["same_decision"] and d["payable"]["delta"] == -2000
    assert d["fields_differ"] == ["diagnosis"] and d["flags"]["agent_only"] == ["duplicate_bill"]
    assert compare.agreement([d, compare.diff(p, p)])["decision_rate"] == 0.5


def test_live_default_is_off_and_a_claims_own_choice_wins():
    migrate()
    assert agent_settings.wanted(None) is False and agent_settings.wanted(True) is True
    agent_settings.put(True)
    assert agent_settings.wanted(None) is True and agent_settings.wanted(False) is False
    agent_settings.put(False)


def test_two_json_objects_on_two_lines_take_the_first():
    # prod (gold-20 run 20261225-030847): Gemini answered with two objects, one per line, and the parse failed
    text = '{"thought": "policy", "tool": "get_policy", "args": {}}\n{"thought": "room", "tool": "search_policy", "args": {}}'
    assert parse_json(text)["tool"] == "get_policy"
    assert parse_json('Here you go: {"a": 1} hope that helps')["a"] == 1


def test_verify_enforces_the_approve_threshold_and_the_non_payable_citation(monkeypatch):
    # CLM004 / CLM007 in prod: the right payable but "partial" for a ~1% deduction; and 5.1 left out of the clauses
    pk = _claim("agent-3", {"patient_name": {"value": "Asha Rao"}, "line_items": [
        {"description": "Pharmacy", "amount": 49600}, {"description": "Toiletries", "amount": 400}]})
    final = {"decision": "partial", "payable_amount": 49600, "fields": FIELDS, "fraud_flags": [], "clauses": ["4.1"],
             "reasoning": ["Toiletries removed"], "confidence": "high"}
    fake = FakeGateway([
        {"tool": "get_policy", "args": {}},
        {"final": final},
        {"final": {**final, "decision": "approve", "clauses": ["5.1"]}},
    ])
    monkeypatch.setattr(graph, "get_gateway", lambda profile=None: fake)
    monkeypatch.setattr(tools, "get_policy", lambda n: POLICY)
    out = review.run(pk)
    assert out["decision"] == "approve" and out["clauses"] == ["5.1"]
    assert any("so the decision is approve" in c for c in out["checks"])
    assert any("cite clause 5.1" in c and "Toiletries" in c for c in out["checks"])


def test_the_system_prompt_carries_the_rounding_citation_and_date_rules():
    s = prompts.SYSTEM
    assert "round EACH reduced line" in s and "ICU limit" in s
    assert "cite ONLY the clauses that changed the amount" in s and "exactly as printed" in s
