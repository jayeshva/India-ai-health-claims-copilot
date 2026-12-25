"""Use cases called directly, without HTTP: the officer decision and the evaluation hook's intake."""
import pytest

from app.db import migrate, now, session
from app.models import Claim, Decision, Job, OutboxItem
from app.pipeline import intake
from app.services.decisions import DecisionIn, record_decision
from app.services.errors import BadRequest


def _claim(pk: str, source: str = "upload") -> str:
    migrate()
    with session() as s:
        if s.get(Claim, pk):
            return pk
        s.add(Claim(id=pk, claim_id=f"C-{pk}", policy_number="P1", source=source, status="ready", recommendation="partial",
                    payable_amount=1000.0, total_billed=1500.0, received_at=now(), adjudication={"pack": "smart/x@1", "reasons": ["Room cap"]}))
    return pk


def test_approve_records_a_decision_and_queues_it_for_starr():
    pk = _claim("svc-approve")
    with session() as db:
        v = record_decision(db, pk, DecisionIn(action="approve", reason="Checked the bill"), "officer@x")
    assert v == 1
    with session() as s:
        d = s.query(Decision).filter_by(claim_pk=pk).one()
        assert (d.decision, d.payable_amount, d.kind, d.system_decision) == ("partial", 1000.0, "approve", "partial")
        o = s.query(OutboxItem).filter_by(claim_pk=pk).one()
        assert o.decision_version == 1
        assert s.query(Job).filter(Job.kind == "core_sync").count() >= 1
        assert s.get(Claim, pk).status == "decided"


def test_each_decision_is_a_new_version_and_override_needs_an_amount():
    pk = _claim("svc-override")
    with session() as db:
        with pytest.raises(BadRequest, match="override needs"):
            record_decision(db, pk, DecisionIn(action="override", reason="Different view", decision="approve"), "o")
        assert record_decision(db, pk, DecisionIn(action="reject", reason="Not covered"), "o") == 1
        assert record_decision(db, pk, DecisionIn(action="override", reason="Covered after all", decision="approve",
                                                  payable_amount=1500), "o") == 2
    with session() as s:
        assert [(d.version, d.decision, d.payable_amount) for d in s.query(Decision).filter_by(claim_pk=pk).order_by(Decision.version)] == \
            [(1, "reject", 0.0), (2, "approve", 1500.0)]


def test_a_message_is_required_and_eval_claims_are_never_sent_to_starr():
    pk = _claim("svc-eval", source="eval_run")
    with session() as db:
        with pytest.raises(BadRequest, match="message from the officer"):
            record_decision(db, pk, DecisionIn(action="approve", reason=" "), "o")
        record_decision(db, pk, DecisionIn(action="approve", reason="Fine"), "o")
    with session() as s:
        assert s.query(OutboxItem).filter_by(claim_pk=pk).count() == 0


def test_eval_hook_intake_downloads_in_a_job_and_reports_the_contract_status(monkeypatch):
    migrate()
    pk = intake.queue_from_urls("HOOK1", "STH1", ["https://files.example/bill.pdf"], network=True)
    assert intake.hook_status(pk) == {"status": "queued"}
    with session() as s:
        job = s.query(Job).filter(Job.kind == "eval_ingest").order_by(Job.id.desc()).first()
        assert job.payload["body"]["files"] == ["https://files.example/bill.pdf"] and job.payload["pk"] == pk

    def no_network(url):
        raise intake.IntakeError("download failed")
    monkeypatch.setattr(intake, "download", no_network)
    intake.eval_ingest(job.payload)
    st = intake.hook_status(pk)
    assert st["status"] == "failed" and "download failed" in st["error"]
    with session() as s:
        c = s.get(Claim, pk)
        c.status, c.result = "decided", {"decision": "approve", "payable_amount": 10, "fields": {}, "fraud_flags": []}
    assert intake.hook_status(pk) == {"status": "ready", "result": {"decision": "approve", "payable_amount": 10, "fields": {}, "fraud_flags": []}}
    assert intake.hook_status("missing") is None


def test_eval_hook_claims_follow_the_agent_review_setting(monkeypatch):
    """The hook saves the claim before its files arrive; the "run on every new claim" setting must still apply."""
    from app.agent import settings as agent_settings
    migrate()
    monkeypatch.setattr(agent_settings, "get", lambda: {"live_default": True})
    on = intake.queue_from_urls("HOOK-A1", "STH1", ["https://files.example/a.pdf"], network=True)
    monkeypatch.setattr(agent_settings, "get", lambda: {"live_default": False})
    off = intake.queue_from_urls("HOOK-A2", "STH1", ["https://files.example/b.pdf"], network=True)
    with session() as s:
        assert s.get(Claim, on).agent_review is True
        assert s.get(Claim, off).agent_review is False
