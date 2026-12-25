"""The AI agent review: run the LangGraph agent on a processed claim, store its assessment and its comparison with
the pipeline on the claim. Prompts are in prompts.py, the graph in graph.py, reply checks in validation.py."""
from __future__ import annotations

import json
import time

from sqlalchemy import select

from ..core import audit, trace
from ..core.jobs import handler
from ..db import now, session
from ..models import Claim, StepRun
from .compare import diff, pipeline_view
from .constants import MAX_TURNS, STEP
from .graph import GRAPH, NODES
from .prompts import PROMPT_VERSION

__all__ = ["MAX_TURNS", "NODES", "PROMPT_VERSION", "assess", "run", "agent_review_job"]


def assess(claim_pk: str) -> dict:
    """Run the agent graph on a processed claim and return its assessment (also the tool steps, checks, cost and time)."""
    t0 = time.time()
    st = GRAPH.invoke({"claim_pk": claim_pk}, config={"recursion_limit": 4 * MAX_TURNS + 6})
    final = st["final"]
    return {**final, "steps": [{**x, "result": json.dumps(x["result"], ensure_ascii=False, default=str)[:600]} for x in st["steps"]],
            "checks": st.get("checks") or [], "turns": st["turn"], "provider": st.get("provider"), "model": st.get("model"),
            "engine": "langgraph", "prompt_version": PROMPT_VERSION, "cost_inr": round(st["cost"], 4),
            "latency_ms": int((time.time() - t0) * 1000), "at": now().isoformat()}


def _step(s, claim_pk: str) -> StepRun:
    sr = s.execute(select(StepRun).where(StepRun.claim_pk == claim_pk, StepRun.step == STEP)).scalar_one_or_none()
    if sr is None:
        seq = (s.execute(select(StepRun.seq).where(StepRun.claim_pk == claim_pk).order_by(StepRun.seq.desc())).scalar() or 0) + 1
        sr = StepRun(claim_pk=claim_pk, seq=seq, step=STEP, status="pending")
        s.add(sr)
    return sr


def run(claim_pk: str) -> dict:
    """Assess, store the result and its comparison with the pipeline on the claim. Never raises: a failed review is
    recorded on the claim and its step, and the pipeline's result stands."""
    with session() as s:
        c = s.get(Claim, claim_pk)
        if not c or not c.result:
            return {"error": "the claim has not been processed yet"}
        sr = _step(s, claim_pk)
        sr.status, sr.started_at, sr.attempts, sr.error = "running", now(), (sr.attempts or 0) + 1, None
    t0 = time.time()
    with trace.bind(claim_pk=claim_pk, step=STEP):
        trace.log("step", "AI agent review started")
        try:
            result = assess(claim_pk)
        except Exception as e:
            result = {"error": f"{type(e).__name__}: {e}"[:500], "at": now().isoformat()}
        with session() as s:
            c = s.get(Claim, claim_pk)
            if not result.get("error"):
                result["compare"] = diff(pipeline_view(c), result)
            c.agent = result
            c.cost_inr = float(c.cost_inr or 0) + float(result.get("cost_inr") or 0)
            sr = _step(s, claim_pk)
            sr.finished_at, sr.latency_ms = now(), int((time.time() - t0) * 1000)
            if result.get("error"):
                sr.status, sr.error = "failed", result["error"]
                detail = None
            else:
                cmp = result.get("compare") or {}
                sr.status, sr.cost_inr = "done", result.get("cost_inr") or 0
                detail = (f"{result['decision']} ₹{result['payable_amount']:,.0f} · "
                          + ("agrees with the pipeline" if cmp.get("agree") else "differs from the pipeline"))
                sr.detail = detail
        if result.get("error"):
            trace.log("step", f"AI agent review failed: {result['error']}", level="error")
        else:
            trace.log("step", f"AI agent review done: {detail}", cost_inr=result.get("cost_inr") or None,
                      level="info" if (result.get("compare") or {}).get("agree") else "warn")
    audit.log("agent_review", claim_pk=claim_pk, detail={k: result.get(k) for k in ("decision", "payable_amount", "fraud_flags", "error")})
    return result


@handler("agent_review")
def agent_review_job(payload: dict) -> None:
    run(payload["claim_pk"])
