"""Pipeline vs agent: where the two assessments of one claim agree and where they differ."""
from __future__ import annotations

from ..evals.metrics import FIELDS, field_match


def pipeline_view(c) -> dict | None:
    """The pipeline's answer in the same shape as the agent's."""
    if not c.result:
        return None
    adj = c.adjudication or {}
    return {**c.result, "clauses": [str(x) for x in adj.get("clauses") or []]}


def diff(pipeline: dict | None, agent: dict | None) -> dict | None:
    if not pipeline or not agent or agent.get("error"):
        return None
    pf, af = pipeline.get("fields") or {}, agent.get("fields") or {}
    fields = {f: {"pipeline": pf.get(f), "agent": af.get(f), "same": field_match(f, pf.get(f), af.get(f))} for f in FIELDS}
    p_flags, a_flags = set(pipeline.get("fraud_flags") or []), set(agent.get("fraud_flags") or [])
    p_cl, a_cl = set(map(str, pipeline.get("clauses") or [])), set(map(str, agent.get("clauses") or []))
    delta = float(agent.get("payable_amount") or 0) - float(pipeline.get("payable_amount") or 0)
    same_decision = agent.get("decision") == pipeline.get("decision")
    return {
        "same_decision": same_decision,
        "decision": {"pipeline": pipeline.get("decision"), "agent": agent.get("decision")},
        "payable": {"pipeline": pipeline.get("payable_amount"), "agent": agent.get("payable_amount"), "delta": round(delta, 2)},
        "same_payable": abs(delta) < 1,
        "fields": fields,
        "fields_differ": [f for f, v in fields.items() if not v["same"]],
        "flags": {"both": sorted(p_flags & a_flags), "pipeline_only": sorted(p_flags - a_flags), "agent_only": sorted(a_flags - p_flags)},
        "clauses": {"both": sorted(p_cl & a_cl), "pipeline_only": sorted(p_cl - a_cl), "agent_only": sorted(a_cl - p_cl)},
        "agree": same_decision and abs(delta) < 1 and p_flags == a_flags,
    }


def agreement(diffs: list[dict]) -> dict:
    """Across an evaluation run: how often the agent and the pipeline give the same answer."""
    d = [x for x in diffs if x]
    n = len(d)
    if not n:
        return {"n": 0}
    return {"n": n,
            "decision_rate": sum(x["same_decision"] for x in d) / n,
            "payable_rate": sum(x["same_payable"] for x in d) / n,
            "full_rate": sum(x["agree"] for x in d) / n,
            "fields_rate": sum(not x["fields_differ"] for x in d) / n,
            "mean_abs_payable_delta": sum(abs(x["payable"]["delta"]) for x in d) / n}
