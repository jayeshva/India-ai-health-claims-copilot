"""Evaluation claims live in their own tables (the `evals` schema) and never mix with live claims."""
from _auth import login_admin
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.db import EVAL_PREFIX, engine, move_eval_claims, now, session, use_scope
from app.main import app
from app.models import AICall, Claim, EvalCase, EvalRun, EventLog, File, Page, StepRun



def _claim(s, pk, claim_id, source):
    s.add(Claim(id=pk, claim_id=claim_id, policy_number="STH1", source=source, status="ready", received_at=now(),
                eval_run_id="run-iso" if source == "eval_run" else None))
    s.flush()
    s.add(File(id=f"{pk}-f0", claim_pk=pk, position=0, filename="a.pdf", mime="application/pdf", sha256="x" * 64, storage_key=f"originals/{pk}/a", size=1))
    s.flush()
    s.add(Page(id=f"{pk}-f0-p1", file_id=f"{pk}-f0", claim_pk=pk, page_no=1, image_key=f"pages/{pk}/p1.jpg", width=1, height=1, sha256="y", phash="z"))
    s.add(StepRun(claim_pk=pk, seq=1, step="render", status="done", latency_ms=5))
    s.add(EventLog(claim_pk=pk, kind="step", step="render", message="render done: 1 page"))
    s.add(AICall(claim_pk=pk, provider="p", model="m", profile="default", prompt_version="v1", task="read_page", status="ok", cost_inr=0.5))


def test_eval_claims_are_kept_apart():
    ev = EVAL_PREFIX + "1234567890abcd"
    with TestClient(app) as c:
        assert login_admin(c).status_code == 200
        with session() as s:
            _claim(s, "aaaaaaaaaaaaaaaa", "CLM900", "dataset")
        with use_scope("eval"), session() as s:
            _claim(s, ev, "CLM900", "eval_run")

        with session() as s:            # live tables hold only the live claim
            live_ids = [x.id for x in s.execute(select(Claim)).scalars()]
            assert "aaaaaaaaaaaaaaaa" in live_ids and ev not in live_ids
            assert s.execute(select(AICall).where(AICall.claim_pk == ev)).first() is None
        with use_scope("eval"), session() as s:
            eval_ids = [x.id for x in s.execute(select(Claim)).scalars()]
            assert ev in eval_ids and "aaaaaaaaaaaaaaaa" not in eval_ids

        ids = [x["id"] for x in c.get("/api/claims?limit=500").json()["claims"]]
        assert ev not in ids and "aaaaaaaaaaaaaaaa" in ids
        assert c.get(f"/api/claims/{ev}").json()["claim_id"] == "CLM900"          # routed by the "ev" id
        assert c.get(f"/api/claims/{ev}/logs").json()["events"][0]["message"] == "render done: 1 page"
        costs = c.get("/api/costs").json()
        assert costs["totals"]["calls"] == 2                                       # both, shown together
        assert c.get("/api/costs?source=dataset").json()["totals"]["calls"] == 1


def test_old_eval_claims_are_moved_out_of_live_tables():
    old = "bbbbbbbbbbbbbbbb"
    with session() as s:
        _claim(s, old, "CLM901", "eval_run")
        s.add(EvalRun(id="run-old", dataset="gold-20", profile="default", status="done", total=1))
        s.flush()
        s.add(EvalCase(run_id="run-old", claim_id="CLM901", claim_pk=old, expected={}))
    assert move_eval_claims() >= 1
    new = EVAL_PREFIX + old[:14]
    with session() as s:
        assert s.get(Claim, old) is None
        assert s.execute(select(EvalCase.claim_pk).where(EvalCase.run_id == "run-old")).scalar() == new
    with use_scope("eval"), session() as s:
        c = s.get(Claim, new)
        assert c and [f.id for f in c.files] == [f"{new}-f0"] and c.files[0].pages[0].id == f"{new}-f0-p1"
        assert s.execute(select(AICall).where(AICall.claim_pk == new)).first() is not None
    with engine.connect() as conn:          # nothing left behind in the live tables
        assert conn.execute(text("SELECT count(*) FROM files WHERE claim_pk = :p"), {"p": old}).scalar() == 0
    assert move_eval_claims() == 0


def test_costs_name_deleted_claims_apart_from_unlinked_calls():
    with TestClient(app) as c:
        assert login_admin(c).status_code == 200
        with session() as s:            # usage rows outlive their claim; a compile call never had one
            s.add(AICall(claim_pk="d3l3t3dd3l3t3d00", claim_id="CLM777", provider="p", model="m", profile="default",
                         prompt_version="v1", task="read_page", status="ok", cost_inr=0.25))
            s.add(AICall(claim_pk=None, provider="p", model="m", profile="default", prompt_version="v1",
                         task="compile", status="ok", cost_inr=0.1))
        d = c.get("/api/costs?view=deleted&limit=500").json()
        gone = [x for x in d["claims"] if x["key"] == "d3l3t3dd3l3t3d00"]
        assert gone and gone[0]["claim_id"] == "CLM777" and gone[0]["source"] == "deleted" and gone[0]["claim_pk"] is None
        assert d["claims_counts"]["deleted"] >= 1 and d["claims_counts"]["unlinked"] >= 1
        assert all(x["source"] == "none" for x in c.get("/api/costs?view=unlinked").json()["claims"])
        assert any(x["source"] == "deleted" for x in d["by_source"])
        assert c.get("/api/costs?source=deleted").json()["totals"]["calls"] >= 1
