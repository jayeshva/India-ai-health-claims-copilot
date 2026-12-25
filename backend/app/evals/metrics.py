"""Scoring. Field comparison rules are explicit so results are reproducible."""
from __future__ import annotations

import re
from statistics import mean, median

FIELDS = ["patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed"]
FLAGS = ["duplicate_bill", "impossible_dates", "total_mismatch", "name_age_mismatch"]


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def field_match(name: str, exp, got) -> bool:
    if exp is None:
        return got is None
    if got is None:
        return False
    if name == "total_billed":
        try:
            return abs(float(exp) - float(got)) < 1
        except (TypeError, ValueError):
            return False
    if name == "diagnosis":
        e, g = _norm(exp), _norm(got)
        return e == g or (len(e) > 4 and (e in g or g in e))
    return _norm(exp) == _norm(got)


def score_case(expected: dict, got: dict | None) -> dict:
    if not got:
        return {"decision_ok": False, "amount_ok": False, "amount_err": float(expected["payable_amount"]),
                "fields": {f: False for f in FIELDS}, "flags_tp": [], "flags_fp": [], "flags_fn": list(expected.get("fraud_flags", [])),
                "clauses_ok": False, "claim_type_ok": False if expected.get("claim_type") else None}
    ef, gf = expected.get("fields", {}), got.get("fields", {})
    exp_flags, got_flags = set(expected.get("fraud_flags", [])), set(got.get("fraud_flags", []))
    exp_cl, got_cl = set(expected.get("policy_clauses", [])), set(got.get("clauses", []))
    err = abs(float(got.get("payable_amount") or 0) - float(expected["payable_amount"]))
    return {
        "decision_ok": got.get("decision") == expected["decision"],
        "amount_ok": err < 1,
        "amount_err": err,
        "fields": {f: field_match(f, ef.get(f), gf.get(f)) for f in FIELDS if f in ef},
        "flags_tp": sorted(exp_flags & got_flags), "flags_fp": sorted(got_flags - exp_flags), "flags_fn": sorted(exp_flags - got_flags),
        "clauses_ok": exp_cl == got_cl if exp_cl else None,
        "clauses_jaccard": (len(exp_cl & got_cl) / len(exp_cl | got_cl)) if (exp_cl | got_cl) else 1.0,
        # M7: scored only when the case says which type it is (the gold-20 answers predate claim types)
        "claim_type_ok": (got.get("claim_type") == expected["claim_type"]) if expected.get("claim_type") else None,
    }


def aggregate(cases: list[dict]) -> dict:
    done = [c for c in cases if c.get("scores")]
    n = len(done)
    if not n:
        return {"n": 0}
    sc = [c["scores"] for c in done]
    per_field = {}
    for f in FIELDS:
        vals = [s["fields"][f] for s in sc if f in s["fields"]]
        tp = sum(vals)
        wrong = len(vals) - tp
        per_field[f] = {"accuracy": tp / len(vals) if vals else None,
                        "f1": (2 * tp) / (2 * tp + 2 * wrong) if vals else None}   # a wrong value is both a FP and a FN
    all_tp = sum(sum(s["fields"].values()) for s in sc)
    all_n = sum(len(s["fields"]) for s in sc)
    tp = sum(len(s["flags_tp"]) for s in sc)
    fp = sum(len(s["flags_fp"]) for s in sc)
    fn = sum(len(s["flags_fn"]) for s in sc)
    errs = [s["amount_err"] for s in sc]
    exp_amounts = [float(c["expected"]["payable_amount"]) for c in done]
    lat = [c.get("latency_ms", 0) for c in done]
    cost = [c.get("cost_inr", 0) for c in done]
    cl = [s["clauses_ok"] for s in sc if s.get("clauses_ok") is not None]
    ct = [s["claim_type_ok"] for s in sc if s.get("claim_type_ok") is not None]
    by_decision: dict[str, dict] = {}
    for c in done:
        e = c["expected"]["decision"]
        g = (c.get("got") or {}).get("decision", "none")
        by_decision.setdefault(e, {}).setdefault(g, 0)
        by_decision[e][g] += 1
    return {
        "n": n,
        "decision_accuracy": sum(s["decision_ok"] for s in sc) / n,
        "amount_exact_rate": sum(s["amount_ok"] for s in sc) / n,
        "amount_mae": mean(errs),
        "amount_total_abs_error": sum(errs),
        "amount_error_pct": (sum(errs) / sum(exp_amounts) * 100) if sum(exp_amounts) else 0,
        "field_accuracy": all_tp / all_n if all_n else None,
        "field_f1_micro": all_tp / all_n if all_n else None,
        "fields": per_field,
        "fraud": {"tp": tp, "fp": fp, "fn": fn,
                  "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None},
        "citation_accuracy": sum(cl) / len(cl) if cl else None,
        "claim_type_accuracy": sum(ct) / len(ct) if ct else None,
        "cost_inr_per_claim": mean(cost),
        "latency_ms_median": median(lat), "latency_ms_max": max(lat),
        "confusion": by_decision,
    }
