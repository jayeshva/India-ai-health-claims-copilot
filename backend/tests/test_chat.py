"""Officer assistant: grounded on one claim, citations checked, drafts returned, stored with the claim (no real model)."""
from types import SimpleNamespace

from _auth import login_admin
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.assistant import grounding
from app.assistant import service as chat_service
from app.assistant.citations import check as _citations
from app.db import EVAL_PREFIX, now, session, use_scope
from app.main import app
from app.models import ChatMessage, Claim, File, Page

SEEN: list[str] = []


class FakeGateway:
    def run(self, req, **kw):
        SEEN.append(req.prompt)
        assert req.task == "officer_chat"
        data = ({"answer": "Room rent was capped at the plan limit [C4.1], see the bill [P1]. Also [P99] and [C9.9].",
                 "draft": "Partial approval of ₹40,000: room rent above the plan limit deducted under clause 4.1 [C4.1]."}
                if "Draft the officer" in req.prompt else
                {"answer": "Reduced because room rent exceeded the limit [C4.1]; the bill shows the room line [P1]. Not [P7]."})
        return SimpleNamespace(provider="fake", model="m1", cost_inr=0.02), kw["validate"](data)


def _claim(pk):
    with session() as s:
        s.add(Claim(id=pk, claim_id="CLM950", policy_number="STH9", source="upload", status="ready", received_at=now(),
                    recommendation="partial", payable_amount=40000, total_billed=50000, plan="smart",
                    adjudication={"decision": "partial", "payable_amount": 40000, "clauses": ["4.1"], "pack": "none",
                                  "ledger": {"entries": [{"amount": 10000, "rule": "room_rent_cap", "clause": "4.1",
                                                          "reason": "room above limit", "line_id": "L1"}],
                                             "lines": [{"line_id": "L1", "description": "Room", "billed": 30000, "allowed": 20000}]}},
                    facts={"patient_name": "Test Patient", "sources": {"x": 1}}))
        s.flush()
        s.add(File(id=f"{pk}-f0", claim_pk=pk, position=0, filename="bill.pdf", mime="application/pdf", sha256="a" * 64, storage_key="k", size=1))
        s.flush()
        s.add(Page(id=f"{pk}-f0-p1", file_id=f"{pk}-f0", claim_pk=pk, page_no=1, image_key="i", sha256="b", phash="c",
                   page_type="bill", reading={"fields": {"hospital": {"value": "City Hospital", "box": [1, 2, 3, 4]}}}))


def test_officer_chat(monkeypatch):
    monkeypatch.setattr(chat_service, "get_gateway", lambda profile=None: FakeGateway())
    monkeypatch.setattr(grounding.packs, "clause_text", lambda plan, no, pack=None: "Room rent is limited to 1% of the sum insured per day." if no == "4.1" else None)
    pk = "cccccccccccccccc"
    _claim(pk)
    with TestClient(app) as c:
        assert login_admin(c).status_code == 200
        r = c.post(f"/api/claims/{pk}/chat", json={"question": "Why was this reduced?"}).json()
        assert r["role"] == "assistant" and r["error"] is None
        assert [x["ref"] for x in r["citations"]] == ["C4.1", "P1"]                # made-up [P7] dropped
        assert "[P7]" not in r["content"] and r["citations"][1]["page_id"] == f"{pk}-f0-p1"
        assert "City Hospital" in SEEN[-1] and '"box"' not in SEEN[-1]            # grounded on the reading, no coordinates

        d = c.post(f"/api/claims/{pk}/chat", json={"mode": "draft", "action": "approve"}).json()
        assert d["draft"]["action"] == "approve" and "[C4.1]" not in d["draft"]["text"] and "₹40,000" in d["draft"]["text"]
        assert "CONVERSATION SO FAR" in SEEN[-1]                                    # earlier turns are passed on
        assert c.post(f"/api/claims/{pk}/chat", json={"mode": "draft", "action": "nope"}).status_code == 400

        h = c.get(f"/api/claims/{pk}/chat").json()["messages"]
        assert [m["role"] for m in h] == ["user", "assistant", "user", "assistant"]


def test_chat_on_eval_claim_stays_in_eval_tables(monkeypatch):
    monkeypatch.setattr(chat_service, "get_gateway", lambda profile=None: FakeGateway())
    pk = EVAL_PREFIX + "dddddddddddddd"
    with use_scope("eval"):
        _claim(pk)
    with TestClient(app) as c:
        login_admin(c)
        assert c.post(f"/api/claims/{pk}/chat", json={"question": "Why?"}).status_code == 200
    with session() as s:
        assert s.execute(select(ChatMessage).where(ChatMessage.claim_pk == pk)).first() is None
    with use_scope("eval"), session() as s:
        assert len(s.execute(select(ChatMessage).where(ChatMessage.claim_pk == pk)).all()) == 2


def test_grouped_citations_are_split_and_unknown_names_dropped():
    pages = {"P1": {"page_id": "a"}, "P2": {"page_id": "b"}}
    clauses = {"C5.1": {"clause": "5.1", "text": "Non-payable items."}}
    text, cites = _citations("₹400 for diet [P1, C5.1]. Plan SMART [P2, policy_record]. Made up [P9] here.", pages, clauses)
    assert text == "₹400 for diet [P1][C5.1]. Plan SMART [P2]. Made up here."
    assert [c["ref"] for c in cites] == ["P1", "C5.1", "P2"]
