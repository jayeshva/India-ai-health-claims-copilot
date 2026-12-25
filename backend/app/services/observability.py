"""Read models for processing logs, job history, claim summaries and the latency/cost dashboard."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import timedelta, timezone

from sqlalchemy import func, select

from ..core import audit
from ..core.jobs import dispatch
from ..db import now, session, use_scope
from ..models import AICall, Claim, Decision, EvalCase, EventLog, Job, Page, StepRun
from ..pipeline.process import STEPS
from ..pipeline.summary import build_summary
from .errors import Conflict, NotFound
from .paging import page, window


def _utc(d):
    return None if d is None else (d if d.tzinfo else d.replace(tzinfo=timezone.utc))


def _iso(d):
    return _utc(d).isoformat() if d else None


def _pct(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 1)


def _dist(xs: list[float]) -> dict:
    return {"count": len(xs), "avg": round(sum(xs) / len(xs), 1) if xs else None, "p50": _pct(xs, .5), "p90": _pct(xs, .9),
            "p99": _pct(xs, .99), "max": max(xs) if xs else None}


def _event(e: EventLog) -> dict:
    return {"id": e.id, "at": _iso(e.created_at), "job_id": e.job_id, "step": e.step, "kind": e.kind, "level": e.level,
            "message": e.message, "data": e.data, "duration_ms": e.duration_ms, "cost_inr": e.cost_inr}


def _job(j: Job, full: bool = False) -> dict:
    wait = (_utc(j.started_at) - _utc(j.created_at)).total_seconds() * 1000 if j.started_at else None
    d = {"id": j.id, "kind": j.kind, "status": j.status, "subject": j.subject, "attempts": j.attempts, "max_attempts": j.max_attempts,
         "worker": j.locked_by, "created_at": _iso(j.created_at), "started_at": _iso(j.started_at), "finished_at": _iso(j.finished_at),
         "run_after": _iso(j.run_after), "duration_ms": j.duration_ms, "wait_ms": int(wait) if wait is not None else None,
         "error": (j.error or "").strip().splitlines()[0][:300] if j.error else None,   # "Type: message" line
         "claim_pk": (j.payload or {}).get("claim_pk") or (j.payload or {}).get("pk")}
    if full:
        d["payload"] = j.payload
        d["error_full"] = j.error
    return d


# ---------------------------------------------------------------- claims
_TERMINAL = re.compile(r"^(?P<step>[a-z_]+) (?P<st>done|needs officer|failed)(?::\s*(?P<rest>.*))?$", re.S)


def _run_steps(events: list, order: list[str]) -> list[dict]:
    """Rebuild one run's step results from its own step events (older runs; the step table holds only the latest)."""
    got: dict[str, dict] = {}
    for e in events:
        if e.kind != "step" or not e.step:
            continue
        r = got.setdefault(e.step, {"step": e.step, "status": "running", "attempts": 0, "started_at": None, "finished_at": None,
                                    "latency_ms": None, "detail": None, "error": None})
        if e.message.startswith(f"{e.step} started"):
            r["attempts"] += 1
            r["started_at"] = r["started_at"] or _iso(e.created_at)
            continue
        m = _TERMINAL.match(e.message)
        if m and m.group("step") == e.step:
            st = m.group("st")
            r["status"] = {"done": "done", "needs officer": "needs_officer", "failed": "failed"}[st]
            r["finished_at"], r["latency_ms"] = _iso(e.created_at), e.duration_ms
            r["error" if st == "failed" else "detail"] = (m.group("rest") or "").strip() or None
            if st != "failed":
                r["error"] = None
    out = []
    for i, step in enumerate(order):
        r = got.get(step) or {"step": step, "status": "not_run", "attempts": 0, "started_at": None, "finished_at": None,
                              "latency_ms": None, "detail": None, "error": None}
        out.append({"seq": i + 1, "cost_inr": None, **r})
    return out


def _runs(s, pk: str, c: Claim, events: list) -> list[dict]:
    """One run per process_claim job (the first is the intake; later ones are re-runs), oldest first."""
    jobs = s.execute(select(Job).where(Job.subject == f"claim:{pk}", Job.kind == "process_claim").order_by(Job.id)).scalars().all()
    runs = []
    for i, j in enumerate(jobs):
        trig = (j.payload or {}).get("trigger") or {}
        runs.append({"n": i + 1, "job_id": j.id, "status": j.status, "queued_at": _iso(j.created_at), "started_at": _iso(j.started_at),
                     "finished_at": _iso(j.finished_at), "duration_ms": j.duration_ms, "attempts": j.attempts,
                     "trigger": "received" if i == 0 else "rerun", "by": trig.get("by"), "from_step": trig.get("from_step"),
                     "_start": _utc(j.created_at) if i else None})
    if not runs:   # processed before jobs were recorded: everything is one run
        runs = [{"n": 1, "job_id": None, "status": c.status, "queued_at": _iso(c.received_at), "started_at": None, "finished_at": None,
                 "duration_ms": None, "attempts": None, "trigger": "received", "by": None, "from_step": None, "_start": None}]
    for i, r in enumerate(runs):
        r["_end"] = runs[i + 1]["_start"] if i + 1 < len(runs) else None
    by_job = {r["job_id"]: r for r in runs if r["job_id"]}
    for e in events:
        r = by_job.get(e.job_id) or next(x for x in reversed(runs) if x["_start"] is None or _utc(e.created_at) >= x["_start"])
        r.setdefault("_events", []).append(e)
    return runs


def _in(r: dict, ts) -> bool:
    t = _utc(ts)
    return (r["_start"] is None or t >= r["_start"]) and (r["_end"] is None or t < r["_end"])


def claim_logs(pk: str, run: int | None = None, limit: int = 3000):
    """The processing log of one run of the claim (default: the latest), plus the list of all runs to pick from."""
    with session() as s:
        c = s.get(Claim, pk)
        if not c:
            raise NotFound("claim not found")
        all_events = s.execute(select(EventLog).where(EventLog.claim_pk == pk).order_by(EventLog.id).limit(limit)).scalars().all()
        steps = s.execute(select(StepRun).where(StepRun.claim_pk == pk).order_by(StepRun.seq)).scalars().all()
        runs = _runs(s, pk, c, all_events)
        cur = next((r for r in runs if r["n"] == run), runs[-1])
        latest = cur is runs[-1]
        events = cur.get("_events", [])
        ai_all = s.execute(select(AICall).where(AICall.claim_pk == pk).order_by(AICall.id)).scalars().all()
        ai = [a for a in ai_all if _in(cur, a.created_at)]
        job_ids = sorted({e.job_id for e in events if e.job_id})
        jobs = s.execute(select(Job).where(Job.id.in_(job_ids))).scalars().all() if job_ids else []
        if latest:   # jobs queued for this claim that have not logged anything yet
            jobs += [j for j in s.execute(select(Job).where(Job.subject == f"claim:{pk}", Job.id.notin_(job_ids or [-1]))).scalars().all()
                     if _in(cur, j.created_at)]
        t0 = _utc(c.received_at)
        by_step = defaultdict(lambda: {"calls": 0, "cost": 0.0, "in": 0, "out": 0, "cached": 0})
        for a in ai:
            b = by_step[a.step or "other"]
            b["calls"] += 1
            b["cost"] += a.cost_inr or 0
            b["in"] += a.input_tokens or 0
            b["out"] += a.output_tokens or 0
        if latest:
            step_rows = [{"seq": r.seq, "step": r.step, "status": r.status, "attempts": r.attempts, "started_at": _iso(r.started_at),
                          "finished_at": _iso(r.finished_at), "latency_ms": r.latency_ms, "cost_inr": r.cost_inr, "detail": r.detail,
                          "error": r.error} for r in steps]
        else:
            step_rows = _run_steps(events, [r.step for r in steps])
        for r in step_rows:
            r["ai"] = by_step.get(r["step"])
            if not latest:
                r["cost_inr"] = round(by_step[r["step"]]["cost"], 4) if r["step"] in by_step else None
        summaries = []
        for r in runs:
            evs = r.get("_events", [])
            cost_r = sum(a.cost_inr or 0 for a in ai_all if _in(r, a.created_at))
            summaries.append({k: v for k, v in r.items() if not k.startswith("_")} |
                             {"events": len(evs), "errors": sum(e.level == "error" for e in evs), "cost_inr": round(cost_r, 4)})
        ends = [e.created_at for e in events]
        return {
            "claim": {"id": c.id, "claim_id": c.claim_id, "status": c.status, "received_at": _iso(c.received_at),
                      "ready_at": _iso(c.ready_at), "decided_at": _iso(c.decided_at), "cost_inr": c.cost_inr, "profile": c.profile},
            "runs": summaries,
            "run": {**summaries[cur["n"] - 1], "latest": latest},
            "steps": step_rows,
            "events": [_event(e) for e in events],
            "jobs": [_job(j) for j in sorted(jobs, key=lambda j: j.id)],
            "ai": {"calls": len(ai), "cost_inr": round(sum(a.cost_inr or 0 for a in ai), 4),
                   "input_tokens": sum(a.input_tokens or 0 for a in ai), "output_tokens": sum(a.output_tokens or 0 for a in ai),
                   "cached": 0, "errors": sum(a.status in ("error", "invalid") for a in ai),
                   "latency_ms": sum(a.latency_ms or 0 for a in ai)},
            "end_to_end_ms": (int((_utc(c.ready_at) - t0).total_seconds() * 1000) if c.ready_at else None) if latest and cur["n"] == 1
                             else (int((_utc(max(ends)) - _utc(min(ends))).total_seconds() * 1000) if ends else None),
        }


def claim_summary(pk: str):
    with session() as s:
        c = s.get(Claim, pk)
        if not c:
            raise NotFound("claim not found")
        pages = s.execute(select(Page).where(Page.claim_pk == pk).order_by(Page.file_id, Page.page_no)).scalars().all()
        decisions = s.execute(select(Decision).where(Decision.claim_pk == pk)).scalars().all()
        return build_summary(c, pages, list(c.steps), decisions)


# ---------------------------------------------------------------- jobs
def list_jobs(kind: str | None = None, status: str | None = None, q: str | None = None, since: str | None = None,
              until: str | None = None, before_id: int | None = None, limit: int = 100):
    with session() as s:
        def filt(qry, with_kind=True, with_status=True):
            qry = window(qry, Job.created_at, since, until)
            if kind and with_kind:
                qry = qry.where(Job.kind == kind)
            if status and with_status:
                qry = qry.where(Job.status == status)
            if q:
                qry = qry.where(Job.subject.contains(q) | Job.kind.contains(q) | Job.error.contains(q))
            return qry
        qry, limit = page(filt(select(Job)), Job.id, before_id, limit)
        rows = s.execute(qry).scalars().all()
        total = s.execute(filt(select(func.count(Job.id)))).scalar() or 0
        # cards count every kind in the window, so picking one never hides the others
        counts = s.execute(filt(select(Job.kind, Job.status, func.count()), with_kind=False, with_status=False)
                           .group_by(Job.kind, Job.status)).all()
        kinds = defaultdict(dict)
        for k, st, n in counts:
            kinds[k][st] = n
        pks = {(r.payload or {}).get("claim_pk") for r in rows} - {None}
        names = dict(s.execute(select(Claim.id, Claim.claim_id).where(Claim.id.in_(pks))).all()) if pks else {}
        out = []
        for r in rows:
            d = _job(r)
            d["claim_id"] = names.get(d["claim_pk"])
            out.append(d)
        return {"jobs": out, "counts": kinds, "total": total,
                "next_before": rows[-1].id if len(rows) == limit else None}


def get_job(job_id: int):
    with session() as s:
        j = s.get(Job, job_id)
        if not j:
            raise NotFound("job not found")
        d = _job(j, full=True)
        if j.kind == "eval_case":
            ec = s.get(EvalCase, (j.payload or {}).get("case_id"))
            d["claim_pk"] = ec.claim_pk if ec else None
    # an evaluation case logs into the separate eval tables
    with use_scope("eval" if j.kind == "eval_case" else "live"), session() as s:
        events = s.execute(select(EventLog).where(EventLog.job_id == job_id).order_by(EventLog.id).limit(2000)).scalars().all()
        d["events"] = [_event(e) for e in events]
        ai = [e for e in events if e.kind == "ai"]
        d["totals"] = {"events": len(events), "ai_calls": len(ai), "cost_inr": round(sum(e.cost_inr or 0 for e in events if e.kind == "ai"), 4),
                       "core_calls": sum(e.kind == "core" for e in events),
                       "errors": sum(e.level == "error" for e in events), "warnings": sum(e.level == "warn" for e in events)}
        if d["claim_pk"]:
            c = s.get(Claim, d["claim_pk"])
            d["claim_id"] = c.claim_id if c else None
        return d


def retry_job(job_id: int, x_officer: str):
    with session() as s:
        j = s.get(Job, job_id)
        if not j:
            raise NotFound("job not found")
        if j.status not in ("failed", "done"):
            raise Conflict(f"job is {j.status}")
        j.status, j.attempts, j.run_after, j.locked_by = "queued", 0, now(), None
        j.started_at = j.finished_at = j.duration_ms = None
        kind, pk = j.kind, (j.payload or {}).get("claim_pk")
    dispatch(job_id, kind)
    audit.log("job_retry", actor=x_officer, claim_pk=pk, detail={"job_id": job_id, "kind": kind})
    return {"ok": True}


# ---------------------------------------------------------------- dashboard
def dashboard(days: int = 14, include_eval: bool = True):
    since = now() - timedelta(days=days)
    with session() as s:
        cq = select(Claim).where(Claim.received_at >= since)
        if not include_eval:
            cq = cq.where(Claim.source != "eval_run")
        claims = s.execute(cq).scalars().all()
        pks = {c.id for c in claims}
        steps = [r for r in s.execute(select(StepRun).where(StepRun.started_at >= since)).scalars().all() if r.claim_pk in pks]
        ai = s.execute(select(AICall).where(AICall.created_at >= since)).scalars().all()
        if not include_eval:
            ai = [a for a in ai if a.claim_pk is None or a.claim_pk in pks]
        core = s.execute(select(EventLog).where(EventLog.kind == "core", EventLog.created_at >= since)).scalars().all()
        jobs = s.execute(select(Job).where(Job.created_at >= since)).scalars().all()
        if include_eval:      # evaluation claims live in their own tables: add them in
            with use_scope("eval"), session() as es:
                ec = es.execute(select(Claim).where(Claim.received_at >= since)).scalars().all()
                epks = {c.id for c in ec}
                claims, pks = claims + ec, pks | epks
                steps += [r for r in es.execute(select(StepRun).where(StepRun.started_at >= since)).scalars().all() if r.claim_pk in epks]
                ai = ai + es.execute(select(AICall).where(AICall.created_at >= since)).scalars().all()

        # steps
        per_step = defaultdict(list)
        fails = Counter()
        retries = Counter()
        for r in steps:
            if r.status in ("done", "needs_officer"):
                per_step[r.step].append(r.latency_ms or 0)
            if r.status == "failed":
                fails[r.step] += 1
            if (r.attempts or 0) > 1:
                retries[r.step] += 1
        order = [x[0] if isinstance(x, tuple) else x for x in STEPS]
        step_rows = [{"step": k, **_dist(per_step.get(k, [])), "failed": fails[k], "retried": retries[k],
                      "total_ms": sum(per_step.get(k, []))} for k in order if k in per_step or fails[k]]

        # end to end (wall clock, received -> ready) and work time (sum of step durations, latest run per step)
        e2e = [(_utc(c.ready_at) - _utc(c.received_at)).total_seconds() for c in claims if c.ready_at]
        work_by_claim = defaultdict(int)
        for r in steps:
            if r.status in ("done", "needs_officer"):
                work_by_claim[r.claim_pk] += r.latency_ms or 0
        work = [v for v in work_by_claim.values() if v > 0]
        # cost per claim from every model call ever made for it (a cached re-run must not zero it)
        cost_by_claim = defaultdict(float)
        by_cid = {c.claim_id: c.id for c in claims if c.source != "eval_run"}   # older calls stored only the insurer claim id
        for cpk, cid, amt in (s.execute(select(AICall.claim_pk, AICall.claim_id, AICall.cost_inr)
                                        .where((AICall.claim_pk.in_(pks)) | (AICall.claim_pk.is_(None) & AICall.claim_id.in_(list(by_cid))))).all()
                              if pks else []):
            key = cpk or by_cid.get(cid)
            if key:
                cost_by_claim[key] += amt or 0
        cost_claims = [cost_by_claim.get(c.id, 0.0) for c in claims if c.ready_at]

        # models
        mod = defaultdict(lambda: {"calls": 0, "errors": 0, "cached": 0, "lat": [], "in": 0, "out": 0, "cost": 0.0})
        task = defaultdict(lambda: {"calls": 0, "cost": 0.0, "in": 0, "out": 0})
        day = defaultdict(lambda: {"calls": 0, "cost": 0.0, "claims": 0})
        for a in ai:
            m = mod[(a.provider, a.model)]
            m["calls"] += 1
            m["errors"] += a.status in ("error", "invalid")
            m["cached"] += a.status == "cache"
            if a.status == "ok":
                m["lat"].append(a.latency_ms or 0)
            m["in"] += a.input_tokens or 0
            m["out"] += a.output_tokens or 0
            m["cost"] += a.cost_inr or 0
            t = task[a.task]
            t["calls"] += 1
            t["cost"] += a.cost_inr or 0
            t["in"] += a.input_tokens or 0
            t["out"] += a.output_tokens or 0
            dd = day[_utc(a.created_at).date().isoformat()]
            dd["calls"] += 1
            dd["cost"] += a.cost_inr or 0
        for c in claims:
            day[_utc(c.received_at).date().isoformat()]["claims"] += 1
        models = [{"provider": p, "model": m_, "calls": v["calls"], "errors": v["errors"], "cached": v["cached"],
                   "cache_rate": round(v["cached"] / v["calls"], 3) if v["calls"] else 0, "latency": _dist(v["lat"]),
                   "input_tokens": v["in"], "output_tokens": v["out"], "cost_inr": round(v["cost"], 3)}
                  for (p, m_), v in sorted(mod.items(), key=lambda x: -x[1]["cost"])]

        # core
        ops = defaultdict(lambda: {"calls": 0, "faults": Counter(), "lat": [], "retries": 0, "cache_hits": 0})
        for e in core:
            dt = e.data or {}
            op = dt.get("op") or ("GetPolicy" if dt.get("cache") else (e.step or "core"))
            o = ops[op]
            if dt.get("cache") == "hit":
                o["cache_hits"] += 1
                continue
            o["calls"] += 1
            if e.duration_ms is not None:
                o["lat"].append(e.duration_ms)
            if dt.get("fault"):
                o["faults"][dt["fault"]] += 1
            if (dt.get("attempt") or 1) > 1:
                o["retries"] += 1
        core_rows = [{"op": k, "calls": v["calls"], "latency": _dist(v["lat"]), "faults": dict(v["faults"]), "retries": v["retries"],
                      "cache_hits": v["cache_hits"]} for k, v in sorted(ops.items())]

        # queue
        q = defaultdict(lambda: {"total": 0, "status": Counter(), "wait": [], "run": []})
        for j in jobs:
            x = q[j.kind]
            x["total"] += 1
            x["status"][j.status] += 1
            if j.started_at:
                x["wait"].append((_utc(j.started_at) - _utc(j.created_at)).total_seconds() * 1000)
            if j.duration_ms is not None:
                x["run"].append(j.duration_ms)
        queue = [{"kind": k, "total": v["total"], "status": dict(v["status"]), "wait": _dist(v["wait"]), "run": _dist(v["run"])}
                 for k, v in sorted(q.items())]

        total_cost = sum(a.cost_inr or 0 for a in ai)
        return {
            "days": days,
            "totals": {"claims": len(claims), "ready": len(e2e), "failed": sum(c.status == "failed" for c in claims),
                       "ai_calls": len(ai), "ai_errors": sum(a.status in ("error", "invalid") for a in ai),
                       "cache_rate": round(sum(a.status == "cache" for a in ai) / len(ai), 3) if ai else 0,
                       "cost_inr": round(total_cost, 3),
                       "cost_per_claim": round(sum(cost_claims) / len(cost_claims), 3) if cost_claims else None,
                       "tokens": sum((a.input_tokens or 0) + (a.output_tokens or 0) for a in ai),
                       "jobs_failed": sum(j.status == "failed" for j in jobs), "jobs_queued": sum(j.status == "queued" for j in jobs)},
            "end_to_end_s": _dist(e2e),
            "work_ms": _dist(work),
            "cost_per_claim": _dist(cost_claims),
            "steps": step_rows,
            "models": models,
            "tasks": [{"task": k, "calls": v["calls"], "cost_inr": round(v["cost"], 3), "input_tokens": v["in"], "output_tokens": v["out"]}
                      for k, v in sorted(task.items(), key=lambda x: -x[1]["cost"])],
            "by_day": [{"day": k, "calls": v["calls"], "cost_inr": round(v["cost"], 3), "claims": v["claims"]} for k, v in sorted(day.items())],
            "core": core_rows,
            "queue": queue,
            "slowest": sorted(({"claim_pk": c.id, "claim_id": c.claim_id, "seconds": round((_utc(c.ready_at) - _utc(c.received_at)).total_seconds(), 1),
                                "cost_inr": c.cost_inr} for c in claims if c.ready_at), key=lambda x: -x["seconds"])[:8],
        }
