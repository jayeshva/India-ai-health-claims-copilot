"""Eval runner. The UI and `make eval` both use this. Each case runs through the SAME
pipeline as live claims, pinned to the chosen AI profile and rule version."""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select

from ..agent import review as agent
from ..agent.compare import agreement, diff
from ..config import get_settings
from ..core import audit, storage
from ..core.jobs import enqueue, handler
from ..db import EVAL_PREFIX, now, session, use_scope
from ..models import Claim, EvalCase, EvalRun, StepRun
from ..pipeline.intake import create_claim, download, new_pk
from ..pipeline.process import process_claim
from . import datasets
from .metrics import aggregate, score_case


def start_run(dataset: str, profile: str, pack_version: str | None = None, label: str | None = None, fresh: bool = False,
              agent_review: bool = False) -> str:
    """agent_review: also run the AI agent on every case and score it beside the pipeline."""
    cases = datasets.load(dataset)
    rid = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    with session() as s:
        s.add(EvalRun(id=rid, dataset=dataset, label=label, profile=profile, pack_version=pack_version, fresh=fresh,
                  agent_review=agent_review, status="running", total=len(cases)))
        s.flush()   # the run row first: cases reference it, and Postgres checks that foreign key
        for c in cases:
            s.add(EvalCase(run_id=rid, claim_id=c["claim_id"], expected={**c["expected"], "_policy_number": c["policy_number"],
                                                                         "_files": c["files"], "_claim_type": c.get("claim_type"),
                                                                         "_network": c.get("network")}))
    audit.log("eval_started", detail={"run": rid, "dataset": dataset, "profile": profile, "pack_version": pack_version, "fresh": fresh,
                                       "agent_review": agent_review})
    with session() as s:
        ids = s.execute(select(EvalCase.id).where(EvalCase.run_id == rid).order_by(EvalCase.id)).scalars().all()
    for cid in ids:
        enqueue("eval_case", {"case_id": cid, **({"fresh": True} if fresh else {})}, max_attempts=1)
    return rid


def _read_file(f: str) -> tuple[str, bytes, str | None]:
    if f.startswith("http://") or f.startswith("https://"):
        name, data = download(f)
        return name, data, f
    p = Path(f)
    return p.name, p.read_bytes(), None


def got_from_claim(c: Claim) -> dict | None:
    if not c.result:
        return None
    adj = c.adjudication or {}
    return {**c.result, "clauses": adj.get("clauses", []), "reasons": adj.get("reasons", []), "pack": adj.get("pack"),
            "network": c.network}


def got_from_agent(a: dict) -> dict:
    if a.get("error"):
        return {"error": a["error"]}
    return {k: a.get(k) for k in ("decision", "payable_amount", "fields", "fraud_flags", "clauses", "confidence", "checks",
                                  "turns", "cost_inr", "latency_ms", "model", "provider")} | {"reasons": a.get("reasoning") or []}


@handler("eval_case")
def eval_case(payload: dict) -> None:
    """Everything an evaluation claim creates (claim, files, pages, steps, logs, model calls, audit) goes to the
    separate eval tables; only the eval case and run rows are shared."""
    with use_scope("eval"):
        _eval_case(payload)


def _eval_case(payload: dict) -> None:
    with session() as s:
        case = s.get(EvalCase, payload["case_id"])
        run = s.get(EvalRun, case.run_id)
        if run.status == "cancelled":
            case.status = "cancelled"
            return
        exp = dict(case.expected)
        case.status = "running"
        profile, pack_version, run_id, claim_id = run.profile, run.pack_version, run.id, case.claim_id
        with_agent = bool(run.agent_review)
    t0 = time.time()
    got, pk, err, agent_got = None, None, None, None
    try:
        files = [_read_file(f) for f in exp["_files"]]
        pk = create_claim(claim_id, exp["_policy_number"], files, source="eval_run", profile=profile, pack_version=pack_version,
                          pk=EVAL_PREFIX + new_pk()[:14],
                          eval_run_id=run_id, enqueue_job=False, claim_type=exp.get("_claim_type"),
                          network=exp.get("_network"))
        with session() as s:
            s.get(EvalCase, payload["case_id"]).claim_pk = pk
        process_claim(pk)
        with session() as s:
            got = got_from_claim(s.get(Claim, pk))
        if with_agent and got:
            agent_got = got_from_agent(agent.run(pk))
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
        if pk:
            with session() as s:
                c = s.get(Claim, pk)
                c.status, c.error = "failed", err
    clean_exp = {k: v for k, v in exp.items() if not k.startswith("_")}
    with session() as s:
        case = s.get(EvalCase, payload["case_id"])
        case.got = got if got else {"error": err}
        case.scores = score_case(clean_exp, got)
        case.status = "done" if got else "failed"
        a_cost, a_ms = ((agent_got or {}).get("cost_inr") or 0), ((agent_got or {}).get("latency_ms") or 0)
        case.latency_ms = int((time.time() - t0) * 1000) - a_ms     # the pipeline's own time and cost; the agent's are kept apart
        case.cost_inr = max(0.0, ((s.get(Claim, pk).cost_inr if pk else 0) or 0) - a_cost)
        if agent_got is not None:
            case.agent_got = agent_got
            case.agent_scores = score_case(clean_exp, None if agent_got.get("error") else agent_got)
        run = s.get(EvalRun, case.run_id)
        run.done = s.execute(select(func.count()).select_from(EvalCase)
                             .where(EvalCase.run_id == run.id, EvalCase.status.in_(["done", "failed"]))).scalar()
        finished = run.done >= run.total
    if finished:
        finalise(run_id)


def run_summary(run_id: str) -> dict:
    with use_scope("eval"), session() as s:
        run = s.get(EvalRun, run_id)
        cases = s.execute(select(EvalCase).where(EvalCase.run_id == run_id).order_by(EvalCase.claim_id)).scalars().all()
        rows = [{"claim_id": c.claim_id, "claim_pk": c.claim_pk, "status": c.status,
                 "expected": {k: v for k, v in c.expected.items() if not k.startswith("_")},
                 "got": c.got, "scores": c.scores, "latency_ms": c.latency_ms, "cost_inr": c.cost_inr,
                 **({"agent_got": c.agent_got, "agent_scores": c.agent_scores,
                     "compare": diff(c.got if c.scores and not (c.got or {}).get("error") else None, c.agent_got)}
                    if run.agent_review else {})} for c in cases]
        pks = [c.claim_pk for c in cases if c.claim_pk]
        steps = s.execute(select(StepRun.step, func.avg(StepRun.latency_ms), func.max(StepRun.latency_ms))
                          .where(StepRun.claim_pk.in_(pks)).group_by(StepRun.step)).all() if pks else []
        return {"id": run.id, "dataset": run.dataset, "label": run.label, "profile": run.profile, "pack_version": run.pack_version, "fresh": bool(run.fresh),
                "agent_review": bool(run.agent_review),
                "status": run.status, "total": run.total, "done": run.done, "metrics": run.metrics, "error": run.error,
                "created_at": run.created_at.isoformat(), "finished_at": run.finished_at.isoformat() if run.finished_at else None,
                "step_latency": {st: {"avg_ms": round(avg or 0), "max_ms": mx or 0} for st, avg, mx in steps},
                "cases": rows}


def finalise(run_id: str) -> None:
    summ = run_summary(run_id)
    m = aggregate(summ["cases"])
    m["step_latency"] = summ["step_latency"]
    if summ["agent_review"]:    # the agent scored the same way, then how often it agrees with the pipeline
        ac = [{"expected": c["expected"], "scores": c["agent_scores"], "got": c.get("agent_got"), "latency_ms": (c.get("agent_got") or {}).get("latency_ms") or 0,
               "cost_inr": (c.get("agent_got") or {}).get("cost_inr") or 0} for c in summ["cases"] if c.get("agent_scores")]
        m["agent"] = aggregate(ac)
        m["agreement"] = agreement([c.get("compare") for c in summ["cases"]])
    with session() as s:
        run = s.get(EvalRun, run_id)
        run.metrics, run.status, run.finished_at = m, "done", now()
    summ = run_summary(run_id)
    write_report(summ)
    audit.log("eval_finished", detail={"run": run_id, "decision_accuracy": m.get("decision_accuracy"),
                                       "amount_exact_rate": m.get("amount_exact_rate")})


def write_report(summ: dict) -> Path:
    d = get_settings().reports_dir
    d.mkdir(parents=True, exist_ok=True)
    body = json.dumps(summ, indent=1, default=str)
    (d / f"{summ['id']}.json").write_text(body)
    storage.mirror_put(f"evals/reports/{summ['id']}.json", body.encode())
    m = summ.get("metrics") or {}
    pct = lambda v: "—" if v is None else f"{v * 100:.1f}%"
    lines = [f"# Eval {summ['id']}", "",
             f"dataset `{summ['dataset']}` · profile `{summ['profile']}` · rules `{summ['pack_version'] or 'in force'}`", "",
             "| Metric | Value |", "|---|---|",
             f"| Decision accuracy | {pct(m.get('decision_accuracy'))} |",
             f"| Payable exact (±₹1) | {pct(m.get('amount_exact_rate'))} |",
             f"| Payable MAE | ₹{m.get('amount_mae', 0):,.0f} |",
             f"| Field accuracy (micro F1) | {pct(m.get('field_f1_micro'))} |",
             f"| Fraud precision / recall | {pct((m.get('fraud') or {}).get('precision'))} / {pct((m.get('fraud') or {}).get('recall'))} |",
             f"| Citation accuracy | {pct(m.get('citation_accuracy'))} |",
             *([f"| Claim type accuracy | {pct(m.get('claim_type_accuracy'))} |"] if m.get("claim_type_accuracy") is not None else []),
             f"| Cost per claim | ₹{m.get('cost_inr_per_claim', 0):.2f} |",
             f"| Latency median | {m.get('latency_ms_median', 0) / 1000:.1f} s |", ""]
    if m.get("agent"):
        a, ag = m["agent"], m.get("agreement") or {}
        lines += ["## Pipeline vs AI agent", "", "| Metric | Pipeline | AI agent |", "|---|---|---|"]
        for name, key in (("Decision accuracy", "decision_accuracy"), ("Payable exact (±₹1)", "amount_exact_rate"), ("Field accuracy", "field_f1_micro")):
            lines.append(f"| {name} | {pct(m.get(key))} | {pct(a.get(key))} |")
        lines += [f"| Fraud recall | {pct((m.get('fraud') or {}).get('recall'))} | {pct((a.get('fraud') or {}).get('recall'))} |",
                  f"| Cost per claim | ₹{m.get('cost_inr_per_claim', 0):.2f} | ₹{a.get('cost_inr_per_claim', 0):.2f} |", "",
                  f"Agent and pipeline agree on the decision for {pct(ag.get('decision_rate'))} of claims, on the payable for "
                  f"{pct(ag.get('payable_rate'))}, on everything (decision, payable, flags) for {pct(ag.get('full_rate'))}.", ""]
    lines += [
             "| Claim | Expected | Got | Δ₹ | Fields | Type |", "|---|---|---|---|---|---|"]
    for c in summ["cases"]:
        e, g, sc = c["expected"], c.get("got") or {}, c.get("scores") or {}
        fields_ok = sum((sc.get("fields") or {}).values())
        kind = f"{g.get('claim_type') or '—'}" + ("" if sc.get("claim_type_ok") is None else (" ✓" if sc["claim_type_ok"] else f" ✗ (expected {e.get('claim_type')})"))
        lines.append(f"| {c['claim_id']} | {e['decision']} ₹{e['payable_amount']:,} | {g.get('decision', '—')} ₹{g.get('payable_amount', 0) or 0:,} "
                     f"| {sc.get('amount_err', 0):,.0f} | {fields_ok}/{len(sc.get('fields') or {})} | {kind} |")
    p = d / f"{summ['id']}.md"
    p.write_text("\n".join(lines) + "\n")
    storage.mirror_put(f"evals/reports/{summ['id']}.md", p.read_bytes())
    return p
