"""Model spend for administrators: totals, by model and task, by day, and every claim individually.
All figures are summed from the ai_calls table (one row per real model call); nothing is estimated."""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import timezone

from fastapi import APIRouter
from fastapi.responses import Response
from sqlalchemy import select

from ..db import session, use_scope
from ..models import AICall, Claim
from ..services.paging import window

router = APIRouter(prefix="/api/costs", tags=["costs"])
SOURCES = {"upload": "Uploaded", "dataset": "Development pack", "eval_hook": "Eval hook", "eval_run": "Evaluation run",
           "deleted": "Deleted claim", "none": "Not linked to a claim"}


def _source(r, claims) -> str:
    """The claim's origin; 'deleted' when the call names a claim that no longer exists (usage rows are kept
    on delete), 'none' when the call was never tied to a claim (policy compiles, embeddings)."""
    cl = claims.get(r.claim_pk)
    return cl.source if cl else ("deleted" if r.claim_pk else "none")


def _iso(d):
    return None if d is None else (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).isoformat()


def _calls_in(scope: str, since, until):
    with use_scope(scope), session() as s:
        rows = s.execute(window(select(AICall), AICall.created_at, since, until)).scalars().all()
        pks = {r.claim_pk for r in rows if r.claim_pk}
        claims = {c.id: c for c in s.execute(select(Claim).where(Claim.id.in_(pks))).scalars()} if pks else {}
    return rows, claims


def _calls(since, until, source):
    """Model calls from the live tables, plus the evaluation tables unless the source filter leaves them out."""
    rows, claims = _calls_in("live", since, until)
    if not source or "eval_run" in source.split(","):
        er, ec = _calls_in("eval", since, until)
        rows, claims = rows + er, {**claims, **ec}
    if source:
        wanted = set(source.split(","))
        rows = [r for r in rows if _source(r, claims) in wanted]
    return rows, claims


def _summary(rows, claims):
    tot = {"cost_inr": 0.0, "calls": 0, "failed": 0, "input_tokens": 0, "output_tokens": 0, "latency_ms": 0}
    by_model, by_task, by_day, by_source = defaultdict(lambda: defaultdict(float)), defaultdict(lambda: defaultdict(float)), defaultdict(float), defaultdict(float)
    per = defaultdict(lambda: {"cost_inr": 0.0, "calls": 0, "failed": 0, "input_tokens": 0, "output_tokens": 0, "latency_ms": 0,
                               "by_task": defaultdict(float), "by_step": defaultdict(float), "models": set(), "first": None, "last": None,
                               "claim_id": None})
    for r in rows:
        c = r.cost_inr or 0
        bad = r.status != "ok"
        tot["cost_inr"] += c; tot["calls"] += 1; tot["failed"] += bad
        tot["input_tokens"] += r.input_tokens or 0; tot["output_tokens"] += r.output_tokens or 0; tot["latency_ms"] += r.latency_ms or 0
        m = by_model[f"{r.provider}|{r.model}"]
        m["cost_inr"] += c; m["calls"] += 1; m["failed"] += bad; m["input_tokens"] += r.input_tokens or 0; m["output_tokens"] += r.output_tokens or 0
        t = by_task[r.task]
        t["cost_inr"] += c; t["calls"] += 1
        d = r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=timezone.utc)
        by_day[d.date().isoformat()] += c
        by_source[_source(r, claims)] += c
        p = per[r.claim_pk or "_none"]
        p["claim_id"] = p["claim_id"] or r.claim_id
        p["cost_inr"] += c; p["calls"] += 1; p["failed"] += bad; p["input_tokens"] += r.input_tokens or 0
        p["output_tokens"] += r.output_tokens or 0; p["latency_ms"] += r.latency_ms or 0
        p["by_task"][r.task] += c; p["by_step"][r.step or "other"] += c; p["models"].add(f"{r.provider}/{r.model}")
        p["first"] = min(p["first"], d) if p["first"] else d
        p["last"] = max(p["last"], d) if p["last"] else d
    claim_rows = []
    for pk, p in per.items():
        cl = claims.get(pk)
        claim_rows.append({
            "key": pk, "claim_pk": cl.id if cl else None, "claim_id": cl.claim_id if cl else p["claim_id"],
            "patient": cl.patient_name if cl else None,
            "source": cl.source if cl else ("none" if pk == "_none" else "deleted"), "status": cl.status if cl else None, "received_at": _iso(cl.received_at) if cl else None,
            "pages": None, "cost_inr": round(p["cost_inr"], 4), "calls": p["calls"], "failed": p["failed"],
            "input_tokens": p["input_tokens"], "output_tokens": p["output_tokens"],
            "avg_latency_ms": int(p["latency_ms"] / p["calls"]) if p["calls"] else 0,
            "by_task": {k: round(v, 4) for k, v in p["by_task"].items()}, "by_step": {k: round(v, 4) for k, v in p["by_step"].items()},
            "models": sorted(p["models"]), "first_call": _iso(p["first"]), "last_call": _iso(p["last"]),
        })
    claim_rows.sort(key=lambda x: -x["cost_inr"])
    linked = [x for x in claim_rows if x["claim_pk"]]
    return {
        "totals": {**{k: (round(v, 4) if isinstance(v, float) else v) for k, v in tot.items()},
                   "claims": len(linked), "avg_per_claim": round(sum(x["cost_inr"] for x in linked) / len(linked), 4) if linked else 0,
                   "avg_latency_ms": int(tot["latency_ms"] / tot["calls"]) if tot["calls"] else 0,
                   "max_claim": linked[0] if linked else None},
        "by_model": sorted([{"provider": k.split("|")[0], "model": k.split("|")[1], **{a: (round(b, 4) if a == "cost_inr" else int(b)) for a, b in v.items()}}
                            for k, v in by_model.items()], key=lambda x: -x["cost_inr"]),
        "by_task": sorted([{"task": k, "cost_inr": round(v["cost_inr"], 4), "calls": int(v["calls"])} for k, v in by_task.items()], key=lambda x: -x["cost_inr"]),
        "by_day": [{"day": k, "cost_inr": round(v, 4)} for k, v in sorted(by_day.items())],
        "by_source": [{"source": k, "label": SOURCES.get(k, k), "cost_inr": round(v, 4)} for k, v in sorted(by_source.items(), key=lambda kv: -kv[1])],
        "claims": claim_rows,
    }


VIEWS = ("all", "top", "failed", "above_avg", "deleted", "unlinked")
SORTS = ("cost_inr", "calls", "failed", "input_tokens", "received_at")


def _filter_claims(rows: list[dict], *, view: str, q: str | None, sort: str, desc: bool) -> list[dict]:
    linked = [x for x in rows if x["claim_pk"]]
    avg = sum(x["cost_inr"] for x in linked) / len(linked) if linked else 0
    if view == "failed":
        rows = [x for x in rows if x["failed"]]
    elif view == "above_avg":
        rows = [x for x in linked if x["cost_inr"] > avg]
    elif view in ("deleted", "unlinked"):
        rows = [x for x in rows if x["source"] == ("deleted" if view == "deleted" else "none")]
    elif view == "top":
        rows = sorted(linked, key=lambda x: -x["cost_inr"])[:10]
    if q:
        ql = q.strip().lower()
        rows = [x for x in rows if ql in f"{x['claim_id'] or ''} {x['patient'] or ''}".lower()]
    key = (lambda x: x["received_at"] or "") if sort == "received_at" else (lambda x: x[sort])
    return sorted(rows, key=key, reverse=desc)


def _counts(rows: list[dict]) -> dict:
    linked = [x for x in rows if x["claim_pk"]]
    avg = sum(x["cost_inr"] for x in linked) / len(linked) if linked else 0
    return {"all": len(rows), "top": min(10, len(linked)), "failed": sum(1 for x in rows if x["failed"]),
            "above_avg": sum(1 for x in linked if x["cost_inr"] > avg), "deleted": sum(1 for x in rows if x["source"] == "deleted"),
            "unlinked": sum(1 for x in rows if x["source"] == "none")}


@router.get("")
def costs(since: str | None = None, until: str | None = None, source: str | None = None, view: str = "all",
          q: str | None = None, sort: str = "cost_inr", desc: bool = True, limit: int = 50):
    """Summary for the whole window, plus one page of the per-claim table (filtered and sorted on the server)."""
    view = view if view in VIEWS else "all"
    sort = sort if sort in SORTS else "cost_inr"
    rows, claims = _calls(since, until, source)
    out = _summary(rows, claims)
    every = out.pop("claims")
    shown = _filter_claims(every, view=view, q=q, sort=sort, desc=desc)
    limit = max(1, min(limit, 500))
    return {**out, "claims": shown[:limit], "claims_total": len(shown), "claims_counts": _counts(every)}


@router.get("/claims.csv")
def costs_csv(since: str | None = None, until: str | None = None, source: str | None = None, view: str = "all",
              q: str | None = None, sort: str = "cost_inr", desc: bool = True):
    """The same rows the table shows (same window and filters), without the page limit."""
    rows, claims = _calls(since, until, source)
    data = _filter_claims(_summary(rows, claims)["claims"], view=view if view in VIEWS else "all", q=q,
                          sort=sort if sort in SORTS else "cost_inr", desc=desc)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["claim_id", "patient", "source", "status", "received_at", "cost_inr", "model_calls", "failed_calls",
                "input_tokens", "output_tokens", "read_pages_inr", "label_items_inr", "other_inr", "models"])
    for x in data:
        bt = x["by_task"]
        w.writerow([x["claim_id"] or ("(deleted claim)" if x["source"] == "deleted" else "(not linked)"), x["patient"] or "", SOURCES.get(x["source"], x["source"]), x["status"] or "", x["received_at"] or "",
                    f'{x["cost_inr"]:.4f}', x["calls"], x["failed"], x["input_tokens"], x["output_tokens"],
                    f'{bt.get("read_page", 0):.4f}', f'{bt.get("label_item", 0):.4f}',
                    f'{sum(v for k, v in bt.items() if k not in ("read_page", "label_item")):.4f}', "; ".join(x["models"])])
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="claim-costs.csv"'})
