"""Eval datasets. Each case: claim_id, policy_number, files (paths or URLs) and expected answers."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from ..config import get_settings

HOLDOUT = {"CLM015", "CLM016", "CLM017", "CLM018", "CLM019", "CLM020"}


def _flags_from_reason(reason: str) -> list[str]:
    r = reason.lower()
    out = []
    if "does not match" in r or "total" in r and "mismatch" in r:
        out.append("total_mismatch")
    if "before admission" in r or "impossible" in r:
        out.append("impossible_dates")
    if "duplicate" in r:
        out.append("duplicate_bill")
    if "name" in r and ("mismatch" in r or "differ" in r) or "age mismatch" in r:
        out.append("name_age_mismatch")
    return out


def _gold() -> list[dict]:
    s = get_settings()
    gold = json.loads((s.dataset_dir / "gold_set_20.json").read_text())
    idx = {c["claim_id"]: c for c in json.loads((s.dataset_dir / "claims_index.json").read_text())}
    out = []
    for g in gold:
        c = idx[g["claim_id"]]
        out.append({
            "claim_id": g["claim_id"], "policy_number": c["policy_number"],
            "files": [str(s.dataset_dir / "claims" / g["claim_id"] / f) for f in c["files"]],
            "expected": {"decision": g["decision"], "payable_amount": g["payable_amount"],
                         "fields": {k: g[k] for k in ("patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed")},
                         "fraud_flags": g.get("fraud_flags", _flags_from_reason(g.get("reason", ""))),
                         "policy_clauses": g.get("policy_clauses", []), "reason": g.get("reason")},
        })
    return out


def _custom(name: str) -> list[dict]:
    p = Path(__file__).resolve().parents[3] / "evals" / "datasets" / f"{name}.json"
    data = json.loads(p.read_text())
    base = p.parent
    for c in data["cases"]:
        c["files"] = [f if re.match(r"https?://", f) else str((base / f).resolve()) for f in c["files"]]
    return data["cases"]


PACK_PARTS = [("claims_index.json", "the list of claims"), ("claims", "one folder of documents per claim"),
              ("gold_set_20.json", "expected results for the gold evaluation sets"),
              ("policies", "the policy wordings (PDF)")]


def pack_status() -> dict:
    """Is the development claim pack on this server, and where does it go if not. Locally it is a folder in the
    repository (data/pack, mounted at /data/pack in Docker); deployed it is mounted read-only from a bucket."""
    s = get_settings()
    root = s.dataset_dir
    parts = [{"name": n, "what": w, "present": (root / n).exists()} for n, w in PACK_PARTS]
    claims = len(json.loads((root / "claims_index.json").read_text())) if (root / "claims_index.json").exists() else 0
    in_docker = str(root) == "/data/pack"
    if s.deployed:
        where = os.getenv("PACK_SOURCE") or "the pack bucket mounted at " + str(root)
    else:
        where = "data/pack/ in the repository folder" + (" (mounted into the containers at /data/pack)" if in_docker else "")
    return {"present": all(p["present"] for p in parts), "claims": claims, "parts": parts, "deployed": s.deployed,
            "where": where, "path": str(root)}


def list_datasets() -> list[dict]:
    out = [{"name": "gold-20", "size": 20, "description": "All 20 gold claims from the claims pack"},
           {"name": "gold-dev-14", "size": 14, "description": "Gold claims used while building"},
           {"name": "gold-holdout-6", "size": 6, "description": "Held back: CLM015 to CLM020"}]
    d = Path(__file__).resolve().parents[3] / "evals" / "datasets"
    for p in sorted(d.glob("*.json")) if d.exists() else []:
        j = json.loads(p.read_text())
        out.append({"name": p.stem, "size": len(j["cases"]), "description": j.get("description", "")})
    return out


def load(name: str) -> list[dict]:
    if name.startswith("gold-") and not pack_status()["present"]:
        raise FileNotFoundError(f"the claim pack is not on this server: add it at {pack_status()['where']}")
    if name == "gold-20":
        return _gold()
    if name == "gold-dev-14":
        return [c for c in _gold() if c["claim_id"] not in HOLDOUT]
    if name == "gold-holdout-6":
        return [c for c in _gold() if c["claim_id"] in HOLDOUT]
    return _custom(name)
