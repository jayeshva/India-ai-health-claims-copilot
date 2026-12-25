"""Claim pipeline. Each step is recorded (status, attempts, latency, cost) so the officer
sees live progress and can retry a failed step. Re-running skips work already done."""
from __future__ import annotations

import logging
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from sqlalchemy import select

from ..ai.gateway import get_gateway
from ..connectors.base import CoreError
from ..connectors.policy_cache import get_policy
from ..connectors.starr_config import effective
from ..core import audit, storage, trace
from ..core.facts import CATEGORIES, ClaimFacts, FraudSignal
from ..core.jobs import enqueue, handler
from ..db import now, session
from ..documents.reader import label_items, read_page
from ..documents.render import render
from ..documents.schema import PageReading
from ..fraud import detectors  # noqa: F401
from ..fraud.base import DETECTORS, FraudContext
from ..fraud.detectors import run_all, save_fingerprints
from ..models import Claim, Decision, File, Page, StepRun
from ..rules.engine import adjudicate
from .reconcile import reconcile
from .stress import stress_test

log = logging.getLogger("pipeline")
STEPS = ["receive", "render", "read", "reconcile", "fetch_policy", "categorise", "fraud", "adjudicate", "stress_test"]


class StepFailed(Exception):
    pass


def init_steps(s, claim: Claim) -> None:
    if not claim.steps:
        for i, st in enumerate(STEPS):
            claim.steps.append(StepRun(seq=i, step=st, status="done" if st == "receive" else "pending",
                                       detail=f"{len(claim.files)} files" if st == "receive" else None))


def _set_step(claim_pk: str, step: str, **kw) -> None:
    with session() as s:
        sr = s.execute(select(StepRun).where(StepRun.claim_pk == claim_pk, StepRun.step == step)).scalar_one()
        for k, v in kw.items():
            setattr(sr, k, v)
        c = s.get(Claim, claim_pk)
        if kw.get("status") == "running":
            c.stage = step
            c.progress = round(STEPS.index(step) / len(STEPS), 2)


def _run_step(claim_pk: str, step: str, fn):
    with session() as s:
        sr = s.execute(select(StepRun).where(StepRun.claim_pk == claim_pk, StepRun.step == step)).scalar_one()
        attempts = sr.attempts
    _set_step(claim_pk, step, status="running", started_at=now(), attempts=attempts + 1, error=None)
    t0 = time.time()
    with trace.bind(claim_pk=claim_pk, step=step):
        trace.log("step", f"{step} started" + (f" (attempt {attempts + 1})" if attempts else ""))
        try:
            detail, cost = fn()
        except Exception as e:
            ms = int((time.time() - t0) * 1000)
            _set_step(claim_pk, step, status="failed", finished_at=now(), latency_ms=ms, error=f"{type(e).__name__}: {e}")
            trace.log("step", f"{step} failed: {e}", level="error", duration_ms=ms, data={"error": f"{type(e).__name__}: {e}"})
            audit.log("step_failed", claim_pk=claim_pk, detail={"step": step, "error": str(e)[:500]})
            raise StepFailed(f"{step}: {e}") from e
        ms = int((time.time() - t0) * 1000)
        status = "needs_officer" if step == "stress_test" and detail and detail.startswith("Changes") else "done"
        _set_step(claim_pk, step, status=status, finished_at=now(), latency_ms=ms, detail=detail, cost_inr=cost or 0)
        trace.log("step", f"{step} {'needs officer' if status == 'needs_officer' else 'done'}: {detail}", duration_ms=ms,
                  cost_inr=cost or None, level="warn" if status == "needs_officer" else "info")


def _load_pages(claim_pk: str) -> list[dict]:
    with session() as s:
        rows = s.execute(select(Page, File).join(File, File.id == Page.file_id).where(Page.claim_pk == claim_pk)
                         .order_by(File.position, Page.page_no)).all()
        return [{"id": p.id, "file": f.filename, "file_sha": f.sha256, "page_no": p.page_no, "sha256": p.sha256, "phash": p.phash,
                 "page_type": p.page_type, "image_key": p.image_key, "status": p.status, "reading": p.reading} for p, f in rows]


def step_render(claim_pk: str):
    with session() as s:
        files = s.execute(select(File).where(File.claim_pk == claim_pk).order_by(File.position)).scalars().all()
        total = 0
        for f in files:
            if f.pages:
                total += len(f.pages)
                continue
            t_r = time.time()
            rendered = render(storage.get(f.storage_key), f.mime, f.filename)
            trace.log("page", f"{f.filename}: {len(rendered)} page(s) rendered", duration_ms=int((time.time() - t_r) * 1000),
                      data={"file": f.filename, "mime": f.mime, "sha256": f.sha256[:16], "bytes": f.size})
            for pg in rendered:
                pid = f"{f.id}-p{pg['page_no']}"
                key = f"pages/{claim_pk}/{pid}.jpg"
                key = storage.put(key, pg["image"])
                s.add(Page(id=pid, file_id=f.id, claim_pk=claim_pk, page_no=pg["page_no"], image_key=key,
                           width=pg["width"], height=pg["height"], sha256=pg["sha256"], phash=pg["phash"]))
                total += 1
        if total > int(effective()["max_pages_per_claim"]):
            raise ValueError(f"{total} pages exceeds limit")
    return f"{len(files)} files, {total} pages", 0


def step_read(claim_pk: str, claim_id: str, profile: str | None):
    gw = get_gateway(profile)
    pages = [p for p in _load_pages(claim_pk) if p["status"] != "done"]
    cost = 0.0
    errors = []

    def one(p):
      with trace.bind(page=f"{p['file']} p{p['page_no']}"):
        try:
            reading, meta = read_page(gw, storage.get(p["image_key"]), claim_id=claim_id)
            trace.log("page", f"{p['file']} p{p['page_no']} read as {reading.page_type}: {len(reading.fields)} fields, {len(reading.line_items)} lines",
                      data={"page_id": p["id"], "page_type": reading.page_type, "handwritten": reading.handwritten, "language": reading.language,
                            "fields": {k: v.value for k, v in reading.fields.items()}, "line_items": len(reading.line_items),
                            "reader": f"{meta['provider']}/{meta['model']}", "cached": meta["cached"]},
                      duration_ms=meta["latency_ms"], cost_inr=meta["cost_inr"])
            with session() as s:
                row = s.get(Page, p["id"])
                row.reading = reading.model_dump(mode="json")
                row.page_type = reading.page_type
                row.status = "done"
                row.reader = f"{meta['provider']}/{meta['model']}/{meta['prompt_version']}"
                row.error = None
            return meta["cost_inr"]
        except Exception as e:
            with session() as s:
                row = s.get(Page, p["id"])
                row.status, row.error = "failed", str(e)[:1000]
            errors.append(f"{p['file']} p{p['page_no']}: {e}")
            trace.log("page", f"{p['file']} p{p['page_no']} could not be read: {e}", level="error", data={"page_id": p["id"]})
            return 0.0

    trace.log("page", f"Reading {len(pages)} page(s) with profile {gw.name} v{gw.version}, 6 in parallel"
              + (f"; {len(_load_pages(claim_pk)) - len(pages)} already read" if len(_load_pages(claim_pk)) > len(pages) else ""))
    with ThreadPoolExecutor(max_workers=6) as ex:
        cost = sum(ex.map(trace.wrap(one), pages))
    if errors:
        raise RuntimeError(f"{len(errors)} page(s) unreadable: {errors[0]}")
    all_pages = _load_pages(claim_pk)
    counts: dict[str, int] = {}
    for p in all_pages:
        counts[p["page_type"] or "?"] = counts.get(p["page_type"] or "?", 0) + 1
    return ", ".join(f"{v} {k}" for k, v in sorted(counts.items())), cost


def process_claim(claim_pk: str) -> None:
    with session() as s:
        c = s.get(Claim, claim_pk)
        init_steps(s, c)
        c.status = "processing"
        claim_id, policy_number, profile, pack_version = c.claim_id, c.policy_number, c.profile, c.pack_version
        network, network_source, received, scope = c.network, c.network_source, c.received_at.date(), c.eval_run_id or "live"
        test_claim = c.source in ("eval_hook", "eval_run")
        if network_source == "hospital list":     # looked up again each time, so a change to the list applies
            network, network_source = None, None
    audit.log("processing_started", claim_pk=claim_pk)
    state: dict = {}

    def done(step):
        with session() as s:
            return s.execute(select(StepRun.status).where(StepRun.claim_pk == claim_pk, StepRun.step == step)).scalar() in ("done", "needs_officer")

    if not done("render"):
        _run_step(claim_pk, "render", lambda: step_render(claim_pk))
    if not done("read"):
        _run_step(claim_pk, "read", lambda: step_read(claim_pk, claim_id, profile))

    pages = _load_pages(claim_pk)
    page_objs = [{**p, "reading": PageReading(**p["reading"])} for p in pages if p["reading"]]

    def do_reconcile():
        facts, doubts = reconcile(claim_id, policy_number, page_objs, network=network, network_source=network_source)
        state["facts"], state["doubts"] = facts, doubts
        trace.log("step", "Agreed facts", data={"patient": facts.patient_name, "admission": str(facts.admission_date), "discharge": str(facts.discharge_date),
                                               "diagnosis": facts.diagnosis, "hospital": facts.hospital, "line_total": str(facts.line_total),
                                               "printed_total": str(facts.printed_total), "room": facts.room.model_dump(mode="json"),
                                               "conditions": facts.conditions, "accident": facts.is_accident,
                                               "claim_type": facts.claim_type, "network": facts.network,
                                               "network_source": facts.network_source})
        trace.log("step", f"Claim type {facts.claim_type}: {facts.claim_type_reason}")
        trace.log("step", "Network hospital: " + ("unknown, officer to set it" if facts.network is None
                                                  else f"{'yes' if facts.network else 'no'} (from {facts.network_source})"),
                  level="warn" if facts.network is None else "info")
        for n in facts.notes:
            trace.log("step", n, level="warn")
        for d in doubts:
            trace.log("step", f"Doubt raised: {d.replace('_', ' ')}", level="warn")
        return (f"{facts.claim_type}, {len(facts.line_items)} lines, billed ₹{facts.line_total:,.0f}"
                + (f"; {len(facts.notes)} notes" if facts.notes else "")), 0
    _run_step(claim_pk, "reconcile", do_reconcile)
    facts: ClaimFacts = state["facts"]

    def do_policy():
        try:
            facts.policy = get_policy(policy_number)
        except CoreError as e:
            if e.code == "POLICY_NOT_FOUND":
                state["doubts"].append("policy_not_found")
                return "Policy not found in core: sent to officer", 0
            raise
        return f"{facts.policy.plan_name} · SI ₹{facts.policy.sum_insured:,.0f} · since {facts.policy.first_policy_start_date}", 0
    _run_step(claim_pk, "fetch_policy", do_policy)

    def do_categorise():
        unknown = [li for li in facts.line_items if li.category_source == "default"]
        cost = 0
        if unknown:
            try:
                labels = label_items(get_gateway(profile), [li.description for li in unknown], CATEGORIES, claim_id=claim_id)
                for i, li in enumerate(unknown):
                    if i in labels:
                        li.category, li.category_source = labels[i], "llm"
            except Exception as e:  # labelling is advisory: unknown lines stay 'other' and the stress test asks
                state["doubts"].append("labelling_failed")
                return f"{len(unknown)} unknown lines left as 'other' ({e})", 0
        for li in facts.line_items:
            trace.log("rule", f"'{li.description}' ₹{li.amount:,.0f} → {li.category} ({li.category_source})", level="debug",
                      data={"line": li.id, "category": li.category, "source": li.category_source, "non_payable_item": li.non_payable_item})
        return f"{len(facts.line_items) - len(unknown)} by dictionary, {len(unknown)} by LLM", cost
    _run_step(claim_pk, "categorise", do_categorise)

    def do_fraud():
        ctx = FraudContext(claim_pk=claim_pk, received=received, scope=scope, pages=pages,
                           file_shas=sorted({p["file_sha"] for p in pages}), test_claim=test_claim)
        flags = run_all(facts, ctx)
        save_fingerprints(facts, ctx)
        state["flags"] = flags
        raised = {f.flag for f in flags}
        for name in DETECTORS.names():
            if name not in raised:
                trace.log("fraud", f"{name.replace('_', ' ')}: passed", level="debug")
        for f in flags:
            trace.log("fraud", f"{f.flag.replace('_', ' ')}: {f.message}", level="warn",
                      data={"detector": f.detector, "linked_claim": f.linked_claim_id, "evidence_pages": [e.page_id for e in f.evidence if e.page_id]})
        return (", ".join(sorted({f.flag for f in flags})) or "No flags"), 0
    _run_step(claim_pk, "fraud", do_fraud)
    flags: list[FraudSignal] = state["flags"]

    def do_adjudicate():
        if not facts.policy:
            state["adj"] = None
            return "No policy record: cannot price", 0
        state["adj"] = adjudicate(facts, flags, extra_doubts=state["doubts"], pack_version=pack_version)
        a = state["adj"]
        for t in a.ledger.trace:
            trace.log("rule", f"§{t.clause} {t.rule}: {t.detail}" + (f" (−₹{t.effect:,.2f})" if t.effect else ""),
                      level="info" if t.applied else "debug", data={"rule": t.rule, "clause": t.clause, "applied": t.applied, "effect": str(t.effect)})
        trace.log("decision", f"Recommendation {a.decision}, payable ₹{a.payable_amount:,.0f} of ₹{a.total_billed:,.0f} ({a.deduction_pct}% deducted)",
                  data={"pack": a.pack, "pack_hash": a.pack_hash, "clauses": a.clauses, "reasons": a.reasons, "doubts": a.doubts})
        return f"{a.decision} ₹{a.payable_amount:,.0f} · {a.pack}", 0
    _run_step(claim_pk, "adjudicate", do_adjudicate)
    adj = state["adj"]

    def do_stress():
        if not adj:
            state["stress"] = None
            return "Skipped", 0
        st = stress_test(facts, adj, pack_version, flags=flags, doubts=state["doubts"])
        state["stress"] = st
        for a in st["alternatives"]:
            trace.log("rule", f"What if: {a['question']} → {a['decision']} ₹{a['payable']:,.0f} ({'+' if a['delta'] > 0 else ''}{a['delta']:,.0f})", level="warn")
        return ("Stable: no doubtful reading changes the result" if st["stable"]
                else f"Changes the result: {st['question']}"), 0
    _run_step(claim_pk, "stress_test", do_stress)

    with session() as s:
        c = s.get(Claim, claim_pk)
        c.facts = facts.model_dump(mode="json")
        c.policy = facts.policy.model_dump(mode="json") if facts.policy else None
        c.fraud = [f.model_dump(mode="json") for f in flags]
        c.flags = sorted({f.flag for f in flags})
        c.adjudication = adj.model_dump(mode="json") if adj else None
        c.stress = state["stress"]
        c.patient_name = facts.patient_name
        c.claim_type = facts.claim_type
        if c.network_source != "officer":
            c.network, c.network_source = facts.network, facts.network_source
        c.plan = facts.policy.plan if facts.policy else None
        c.total_billed = float(facts.line_total)
        if adj:
            decision, payable = adj.decision, adj.payable_amount
        else:
            decision, payable = "query", Decimal(0)
        c.recommendation, c.payable_amount = decision, float(payable)
        c.result = {
            "decision": decision, "payable_amount": int(payable),
            "fields": {"patient_name": facts.patient_name,
                       "admission_date": facts.admission_date.isoformat() if facts.admission_date else None,
                       "discharge_date": facts.discharge_date.isoformat() if facts.discharge_date else None,
                       "diagnosis": facts.diagnosis, "total_billed": int(facts.line_total)},
            "fraud_flags": c.flags,
            "claim_type": facts.claim_type,      # M7: inpatient | daycare. Every other key is as the contract states
        }
        c.cost_inr = float(sum(sr.cost_inr for sr in c.steps))
        c.status, c.stage, c.progress, c.ready_at, c.error = "ready", None, 1.0, now(), None
        version = (s.execute(select(Decision.version).where(Decision.claim_pk == claim_pk).order_by(Decision.version.desc())).scalar() or 0) + 1
        s.add(Decision(claim_pk=claim_pk, version=version, actor="system", kind="recommendation", decision=decision,
                       payable_amount=float(payable), system_decision=decision, system_payable=float(payable),
                       reason="; ".join(adj.reasons)[:2000] if adj else "Could not price", pack=adj.pack if adj else None,
                       profile=profile))
    audit.log("recommendation", claim_pk=claim_pk, detail={"decision": decision, "payable": int(payable),
                                                            "flags": sorted({f.flag for f in flags}), "pack": adj.pack if adj else None})
    with session() as s:
        c = s.get(Claim, claim_pk)
        agent_wanted = c.agent_review and c.source != "eval_run"     # evaluations run the agent themselves, inline
    if agent_wanted:    # a separate job: the recommendation (and the eval-hook result) is ready without waiting for it
        enqueue("agent_review", {"claim_pk": claim_pk}, max_attempts=1)


@handler("process_claim")
def process_claim_job(payload: dict) -> None:
    pk = payload["claim_pk"]
    try:
        process_claim(pk)
    except Exception as e:
        last = payload.get("_attempt", 1) >= payload.get("_max_attempts", 3)
        with session() as s:
            c = s.get(Claim, pk)
            c.error = f"{e}"
            c.status = "failed" if last else "queued"
        if last:    # outside the session: audit.log opens its own connection
            audit.log("processing_failed", claim_pk=pk, detail={"error": str(e)[:500]})
        if not last:
            raise
        log.error("claim %s failed: %s", pk, traceback.format_exc())
