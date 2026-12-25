"""What the agent may look up. Each tool takes plain JSON arguments and returns a small JSON-able answer.
Tools read only: they never change the claim, and they never show the agent the pipeline's own result."""
from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import func, select

from ..connectors.base import CoreError
from ..connectors.policy_cache import get_policy
from ..db import session
from ..fraud.detectors import name_tokens
from ..models import Claim, File, Fingerprint
from ..policies import vectors
from ..rules import packs


@dataclass
class Ctx:
    claim_pk: str
    claim_id: str
    policy_number: str
    received_at: datetime
    plan: str | None = None
    file_shas: list[str] = field(default_factory=list)
    admitted: date | None = None      # admission date as read: picks the policy wording in force (M7: 2027 wording)


def load_ctx(claim_pk: str) -> Ctx:
    with session() as s:
        c = s.get(Claim, claim_pk)
        shas = list(s.execute(select(File.sha256).where(File.claim_pk == claim_pk)).scalars())
        adm = (c.facts or {}).get("admission_date")
        return Ctx(claim_pk, c.claim_id, c.policy_number, c.received_at, (c.policy or {}).get("plan"), shas,
                   date.fromisoformat(adm) if adm else None)


# ---- policy wording ----------------------------------------------
def clauses(plan: str | None, as_of: date | None = None) -> dict[str, str]:
    """The plan's policy wording, clause number → text: each live version's text over the shipped wording, up to the
    version in force on as_of (the admission date), so a 2026 claim never reads the 2027 wording."""
    if not plan:
        return {}
    out = dict(packs.load_policy(plan).get("clauses") or {})
    for p in sorted((p for p in packs.load_all() if p.plan == plan and p.status == "active" and p.clauses
                     and (as_of is None or p.effective_from <= as_of)),
                    key=lambda p: p.effective_from):
        out.update({str(k): v for k, v in p.clauses.items()})
    return {str(k): str(v) for k, v in out.items()}


# ---- tools --------------------------------------------------------------------------------------------------------------
def t_get_policy(ctx: Ctx, args: dict) -> dict:
    try:
        p = get_policy(ctx.policy_number)
    except CoreError as e:
        return {"error": e.code or str(e)}
    ctx.plan = p.plan
    return p.model_dump(mode="json")


def t_search_policy(ctx: Ctx, args: dict) -> dict:
    """The policy vector store: passages closest in meaning to the query, as in force on the admission date."""
    if not ctx.plan:
        return {"error": "call get_policy first: the plan decides which wording applies"}
    as_of = None
    try:
        as_of = date.fromisoformat(str(args["admission_date"])[:10]) if args.get("admission_date") else None
    except ValueError:
        pass
    hits = vectors.search(ctx.plan, str(args.get("query", "")), min(8, int(args.get("k", 4) or 4)), as_of=as_of)
    return {"plan": ctx.plan, "as_of": as_of.isoformat() if as_of else None,
            "matches": [{k: h[k] for k in ("clause", "text", "effective_from", "score", "mode")} for h in hits]}


def t_get_clause(ctx: Ctx, args: dict) -> dict:
    if not ctx.plan:
        return {"error": "call get_policy first"}
    no = str(args.get("clause", "")).lstrip("§ ")
    text = clauses(ctx.plan, ctx.admitted).get(no)
    return {"clause": no, "text": text} if text else {"error": f"no clause {no} in the {ctx.plan} wording"}


def t_prior_claims(ctx: Ctx, args: dict) -> dict:
    """Earlier claims that share a file, the bill number, or the patient. Only claims first seen before this one count,
    so the original of a duplicate is never flagged."""
    out: dict[str, dict] = {}
    with session() as s:
        first = lambda cid: s.execute(select(func.min(Claim.received_at)).where(Claim.claim_id == cid)).scalar()   # noqa: E731
        mine = first(ctx.claim_id) or ctx.received_at

        def add(cid: str, why: str):
            if cid == ctx.claim_id:
                return
            seen = first(cid)
            if not seen or seen >= mine:
                return
            if cid not in out:
                c = s.execute(select(Claim).where(Claim.claim_id == cid).order_by(Claim.received_at)).scalars().first()
                f = (c.facts or {}) if c else {}
                out[cid] = {"claim_id": cid, "matched_on": [], "patient": c.patient_name if c else None,
                            "hospital": f.get("hospital"), "bill_number": f.get("bill_number"),
                            "admission_date": f.get("admission_date"), "discharge_date": f.get("discharge_date"),
                            "total_billed": c.total_billed if c else None}
            if why not in out[cid]["matched_on"]:
                out[cid]["matched_on"].append(why)

        for sha in ctx.file_shas:
            for fp in s.execute(select(Fingerprint).where(Fingerprint.kind == "file_sha", Fingerprint.value == sha)).scalars():
                add(fp.claim_id, "identical file")
        bill = re.sub(r"[^a-z0-9]", "", str(args.get("bill_number") or "").lower())
        if bill:
            for fp in s.execute(select(Fingerprint).where(Fingerprint.kind == "bill_no", Fingerprint.value.like(f"%|{bill}"))).scalars():
                add(fp.claim_id, "bill number")
        toks = name_tokens(args.get("patient_name"))
        if toks:
            q = select(Claim.claim_id)
            for t in toks:
                q = q.where(func.lower(Claim.patient_name).like(f"%{t}%"))
            for cid in s.execute(q.limit(20)).scalars():
                add(cid, "patient name")
    return {"earlier_claims": list(out.values())[:8]}


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Mod: operator.mod}


def _eval(n):
    if isinstance(n, ast.Expression):
        return _eval(n.body)
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
        return n.value
    if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
        return _OPS[type(n.op)](_eval(n.left), _eval(n.right))
    if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
        return _OPS[type(n.op)](_eval(n.operand))
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("min", "max", "round") and not n.keywords:
        return {"min": min, "max": max, "round": round}[n.func.id](*[_eval(a) for a in n.args])
    raise ValueError("only numbers, + - * / %, min, max and round are allowed")


def t_calc(ctx: Ctx, args: dict) -> dict:
    expr = str(args.get("expression", ""))[:300]
    try:
        return {"expression": expr, "value": round(float(_eval(ast.parse(expr, mode="eval"))), 2)}
    except Exception as e:
        return {"error": str(e)}


TOOLS = {
    "get_policy": (t_get_policy, "{} → the policy record from Starr core: plan, member name, age, sum insured, first policy start date"),
    "search_policy": (t_search_policy, '{"query": str, "admission_date"?: "YYYY-MM-DD"} → policy passages closest in meaning (vector search), as in force on that date'),
    "get_clause": (t_get_clause, '{"clause": "4.1"} → one clause\'s full text'),
    "prior_claims": (t_prior_claims, '{"bill_number"?: str, "patient_name"?: str} → earlier claims sharing a file, the bill number or the patient'),
    "calc": (t_calc, '{"expression": "min(2500, 0.01*300000)*3"} → arithmetic, so amounts are computed, not guessed'),
}
