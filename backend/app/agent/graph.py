"""The review agent as a LangGraph state graph. Each turn the model either calls one tool or gives its final
assessment as JSON, so it works with every provider the gateway supports. See build_graph for the shape."""
from __future__ import annotations

import json
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..ai.gateway import get_gateway
from ..ai.providers.base import ModelRequest
from ..core import trace
from ..db import session
from ..models import Claim
from .constants import MAX_TURNS, STEP
from .context import approve_below, non_payable_lines, pages_text
from .prompts import PROMPT_VERSION, SYSTEM
from .tools import TOOLS, Ctx, load_ctx
from .validation import final_problems, validate


# ---- the LangGraph agent -------------------------------------------------------------------------------------------------
#
#   START → prepare → agent ─┬─ tool call ─→ tools ─→ agent
#                            └─ final ─────→ verify ─┬─ fails a check (turns left) ─→ agent
#                                                    └─ passes ─→ finalise → END
#
# The model is reached through the app's AI gateway inside the agent node (not a LangChain chat model), so the agent
# uses whatever profile the claim runs under, keeps the India-only residency rules, and every call is costed and logged.

class State(TypedDict, total=False):
    claim_pk: str
    non_payable: list[str]     # bill lines the dictionary marks non-payable (clause 5.1), for the citation check
    approve_below: float       # the plan's approve threshold, % of the bill deducted
    ctx: Ctx
    profile: str | None
    head: str
    steps: list[dict]
    turn: int
    cost: float
    pending: dict | None       # the model's last tool call
    final: dict | None
    feedback: str | None       # what verify found wrong with the last final answer
    checks: list[str]
    provider: str | None
    model: str | None


def n_prepare(st: State) -> State:
    ctx = load_ctx(st["claim_pk"])
    with session() as s:
        c = s.get(Claim, st["claim_pk"])
        profile = c.profile
        intake = {"claim_id": c.claim_id, "policy_number": c.policy_number, "claim_type": c.claim_type,
                  "network_hospital": c.network, "received": c.received_at.date().isoformat()}
    head = f"CLAIM:\n{json.dumps(intake)}\n\nPAGES (read from the documents):\n{pages_text(st['claim_pk'])}\n"
    return {"ctx": ctx, "profile": profile, "head": head, "steps": [], "turn": 0, "cost": 0.0, "final": None,
            "pending": None, "feedback": None, "checks": [], "non_payable": non_payable_lines(st["claim_pk"]),
            "approve_below": approve_below(ctx, intake)}


def n_agent(st: State) -> State:
    gw = get_gateway(st["profile"])
    task = STEP if STEP in gw.tasks else "officer_chat"
    last = st["turn"] >= MAX_TURNS - 1
    log = "".join(f"\nTURN {i + 1}: {json.dumps({'tool': x['tool'], 'args': x['args']})}\nRESULT: {json.dumps(x['result'], default=str)[:4000]}\n"
                  for i, x in enumerate(st["steps"]))
    prompt = (st["head"] + (f"\nSO FAR:{log}" if st["steps"] else "")
              + (f"\nYOUR LAST ANSWER FAILED A CHECK: {st['feedback']}\nFix it." if st.get("feedback") else "")
              + ("\nThis is the last turn: give your final assessment now." if last else "\nYour next turn:"))
    resp, out = gw.run(ModelRequest(task=task, system=SYSTEM.replace("{approve_below}", f"{st.get('approve_below') or 5:g}"), prompt=prompt, max_tokens=2000), prompt_version=PROMPT_VERSION,
                       validate=validate, claim_id=st["ctx"].claim_id)
    upd: State = {"turn": st["turn"] + 1, "cost": st["cost"] + (resp.cost_inr or 0), "provider": resp.provider,
                  "model": resp.model, "feedback": None}
    if "final" in out:
        return {**upd, "final": out["final"], "pending": None}
    if last:
        raise ValueError(f"the agent gave no final assessment in {MAX_TURNS} turns")
    return {**upd, "pending": out}


def n_tools(st: State) -> State:
    call = st["pending"]
    try:
        result = TOOLS[call["tool"]][0](st["ctx"], call["args"])
    except Exception as e:      # a tool error is shown to the agent, not raised
        result = {"error": f"{type(e).__name__}: {e}"}
    trace.log("agent", f"{call['tool']}({json.dumps(call['args'], ensure_ascii=False)[:120]})" + (f": {call['thought']}" if call["thought"] else ""),
              level="debug", data={"tool": call["tool"], "args": call["args"]})
    return {"steps": [*st["steps"], {**call, "result": result}], "pending": None}

def n_verify(st: State) -> State:
    """Checks the final answer against facts the tools returned. A failed check goes back to the agent once per turn left."""
    problems = final_problems(st)
    if problems and st["turn"] < MAX_TURNS:
        return {"feedback": "; ".join(problems), "checks": [*st["checks"], *problems], "final": None}
    return {"checks": [*st["checks"], *problems]}



def n_finalise(st: State) -> State:
    return {}


def _after_agent(st: State) -> str:
    return "verify" if st.get("final") else "tools"


def _after_verify(st: State) -> str:
    return "finalise" if st.get("final") else "agent"


def build_graph():
    g = StateGraph(State)
    g.add_node("prepare", n_prepare)
    g.add_node("agent", n_agent)
    g.add_node("tools", n_tools)
    g.add_node("verify", n_verify)
    g.add_node("finalise", n_finalise)
    g.add_edge(START, "prepare")
    g.add_edge("prepare", "agent")
    g.add_conditional_edges("agent", _after_agent, {"tools": "tools", "verify": "verify"})
    g.add_edge("tools", "agent")
    g.add_conditional_edges("verify", _after_verify, {"agent": "agent", "finalise": "finalise"})
    g.add_edge("finalise", END)
    return g.compile()


GRAPH = build_graph()
NODES = ["prepare", "agent", "tools", "verify", "finalise"]
