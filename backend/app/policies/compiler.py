"""Turn policy wording into claim-pack rules.

Two compilers produce the same output, a list of rule configs for the rule engine:
  * pattern: deterministic, reads the standard Starr wording with regular expressions. Free, offline, repeatable.
  * llm:     asks the configured model, given the rule catalogue below. Handles wording the patterns do not know.
Whatever produced them, rules are validated against the catalogue before anything is written, and a person
publishes the draft. The model never sets an amount on a claim: it only proposes configuration that is reviewed."""
from __future__ import annotations

import json
import re
from typing import Any

from ..ai.providers.base import ModelRequest
from ..core.facts import CATEGORIES
from ..rules.base import RULES
from ..rules.builtin import LIMIT_KEYS, WHEN_KEYS
from .prompts import PROMPT_VERSION, SYSTEM, compile_prompt

# ---- rule catalogue: what each rule plugin accepts ---------------------------------------
RULE_SPECS: dict[str, dict[str, Any]] = {
    "waiting_period": {"required": ["id"], "one_of": [["days", "months"]], "optional": ["except", "conditions"],
                       "doc": "Deny if admission falls inside a waiting period. initial_wait: days + except [accident]. "
                              "specific_wait: months + conditions [diseases]."},
    "non_payables": {"required": ["items"], "doc": "Bill items that are never payable (list of names)."},
    "room_rent_cap": {"required": ["normal"], "optional": ["icu"],
                      "doc": "Daily room limit. normal/icu are {pct_of_si: N} or {amount: rupees}."},
    "proportional_deduction": {"required": ["applies_to"],
                               "doc": "Charges reduced in proportion when room rent is over the limit. "
                                      "applies_to uses categories: nursing, doctor_visit, surgeon, anaesthetist, ot."},
    "sub_limit": {"required": ["id", "condition", "amount"], "optional": ["per"],
                  "doc": "Maximum paid for a condition, e.g. cataract 40000 per eye."},
    "co_pay": {"required": ["percent"], "optional": ["when"],
               "doc": "Member pays a percent after other deductions. when: {age_gte: N} or omitted for every claim."},
    "sum_insured_limit": {"required": [], "doc": "Cap the total at the sum insured."},
    "percent_cap": {"required": [], "one_of": [["percent", "amount"]], "optional": ["when", "reason"],
                    "doc": "Generic limit: pay at most N% or a flat amount when a condition holds."},
    "exclude_category": {"required": ["categories"], "optional": ["when", "reason"],
                         "doc": "Generic: make bill categories non-payable when a condition holds."},
    "benefit_limit": {"required": ["id", "limit"], "optional": ["lines", "when", "reason"],
                      "doc": "Any other limit on what is paid, for some charges or the whole claim. "
                             "limit: one or more of {amount: rupees, pct_of_si: N, pct: N (pay N% of the charges), "
                             "per_day: rupees per day of stay}; the smallest applies. "
                             "lines: {categories: [...], match: [words in the bill line]}; omit for the whole claim. "
                             "reason: short plain wording, e.g. 'Ambulance limit'."},
    "officer_check": {"required": ["id", "check"], "optional": ["lines", "when", "block"],
                      "doc": "A clause that changes what is paid but that no other rule type can express: the claim "
                             "goes to the officer with this question (check) when lines/when match. Never prices."},
}
WHEN = ("when (optional, all must hold): age_gte, age_lt, network (true/false), claim_type, condition (a disease or "
        "procedure word), plan, accident (true/false), stay_days_gte, stay_days_lt.")
ORDER = ["waiting_period", "exclude_category", "non_payables", "room_rent_cap", "proportional_deduction",
         "sub_limit", "benefit_limit", "percent_cap", "co_pay", "sum_insured_limit", "officer_check"]
CATEGORY_WORDS = {"nursing": "nursing", "doctor visit": "doctor_visit", "doctor": "doctor_visit", "surgeon": "surgeon",
                  "anaesthetist": "anaesthetist", "anesthetist": "anaesthetist", "ot": "ot", "operation theatre": "ot"}


# ---- 1. segment ----------------------------------------------------------------------------
_CLAUSE = re.compile(r"(?:(?<=\s)|^)(\d{1,2}\.\d{1,2})\s+(?=[A-Z])")


def segment(text: str) -> dict[str, str]:
    """Split wording into numbered clauses: {'3.1': 'Initial waiting period. ...'}."""
    t = re.sub(r"[ \t]+", " ", text.replace("\r", ""))
    marks = list(_CLAUSE.finditer(t))
    out: dict[str, str] = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(t)
        body = t[m.end():end]
        body = re.split(r"\n\d{1,2}\.\s+[A-Z][A-Za-z ]+\n", body)[0]        # drop a following section heading
        body = re.sub(r"\s*\n\s*", " ", body).strip()
        if body and m.group(1) not in out:
            out[m.group(1)] = body
    return out


def title_of(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()[:160]
    return ""


# ---- 2a. pattern compiler ------------------------------------------------------------------
def _num(s: str) -> float:
    v = float(s.replace(",", ""))
    return int(v) if v.is_integer() else v


def _split_list(s: str) -> list[str]:
    s = re.sub(r"\s+and\s+", ", ", s.strip().rstrip("."))
    return [x.strip().lower() for x in s.split(",") if x.strip()]


def _singular(w: str) -> str:
    parts = w.split()
    last = parts[-1]
    if len(last) > 4 and last.endswith("s") and not last.endswith("ss"):
        parts[-1] = last[:-1]
    return " ".join(parts)


def _limit(txt: str) -> dict | None:
    m = re.search(r"([\d.]+)\s*%\s*of the sum insured", txt, re.I)
    if m:
        return {"pct_of_si": _num(m.group(1))}
    m = re.search(r"(?:INR|Rs\.?|₹)\s*([\d,]+)", txt, re.I)
    if m:
        return {"amount": _num(m.group(1))}
    return None


def compile_pattern(clauses: dict[str, str]) -> tuple[list[dict], list[dict]]:
    """Returns (rules, notes). notes say which clause produced which rule, or why a clause was skipped."""
    rules: list[dict] = []
    notes: list[dict] = []
    for no, body in clauses.items():
        low = body.lower()
        rule: dict | None = None
        if "initial waiting period" in low:
            m = re.search(r"within (\d+) days", low)
            if m:
                rule = {"use": "waiting_period", "id": "initial_wait", "days": int(m.group(1)), "clause": no}
                if "accident" in low and ("not apply" in low or "except" in low):
                    rule["except"] = ["accident"]
        elif "specific waiting period" in low:
            m = re.search(r"treatment of (.+?) (?:is|are) payable only after (\d+) months", low)
            if m:
                rule = {"use": "waiting_period", "id": "specific_wait", "months": int(m.group(2)), "clause": no,
                        "conditions": [_singular(x) for x in _split_list(m.group(1))]}
        elif "proportionate deduction" in low or "same proportion" in low:
            m = re.search(r"and (.+?) are paid in the same proportion", low)
            cats: list[str] = []
            for item in _split_list(m.group(1) if m else ""):
                item = re.sub(r"\b(charges|fees|fee)\b", "", item).strip()
                cat = CATEGORY_WORDS.get(item)
                if cat and cat not in cats:
                    cats.append(cat)
            if cats:
                rule = {"use": "proportional_deduction", "clause": no, "applies_to": cats}
        elif "co-payment" in low or "copayment" in low or "co-pay" in low:
            if re.search(r"\bno co-?payment\b", low):
                notes.append({"clause": no, "result": "skipped", "why": "says no co-payment applies"})
                continue
            m = re.search(r"([\d.]+)\s*%", low)
            if m:
                rule = {"use": "co_pay", "percent": _num(m.group(1)), "clause": no}
                a = re.search(r"aged (\d+) (?:years )?or (?:above|older|more)", low)
                if a:
                    rule["when"] = {"age_gte": int(a.group(1))}
        elif "room rent limit" in low or ("room rent is payable up to" in low):
            parts = re.split(r"\band\b(?=[^.]*\bicu\b)", body, maxsplit=1, flags=re.I)
            normal = _limit(parts[0])
            icu = _limit(parts[1]) if len(parts) > 1 else None
            if normal:
                rule = {"use": "room_rent_cap", "clause": no, "normal": normal}
                if icu:
                    rule["icu"] = icu
        elif "non-payable items" in low or "are not payable:" in low:
            m = re.search(r"not payable:\s*(.+)", body, re.I)
            if m:
                rule = {"use": "non_payables", "clause": no, "items": _split_list(m.group(1))}
        elif re.match(r"^[\w ]*sub-?limit", low):
            m = re.search(r"^(\w[\w ]*?) (?:surgery|treatment)? ?is paid up to (?:inr|rs\.?|₹)\s*([\d,]+)(?: per (\w+))?", low)
            m = m or re.search(r"(\w+) sub-limit.*?up to (?:inr|rs\.?|₹)\s*([\d,]+)(?: per (\w+))?", low)
            if m:
                cond = m.group(1).replace(" surgery", "").strip().split(".")[-1].strip()
                cond = re.sub(r"^.*sub-limit\.?\s*", "", cond).strip() or cond
                rule = {"use": "sub_limit", "id": f"{cond.replace(' ', '_')}_limit", "condition": cond,
                        "amount": _num(m.group(2)), "clause": no}
                if m.group(3):
                    rule["per"] = m.group(3)
        elif "sum insured is the maximum" in low:
            rule = {"use": "sum_insured_limit", "clause": no}
        if rule:
            rules.append(rule)
            notes.append({"clause": no, "result": "rule", "use": rule["use"]})
        elif any(k in low for k in ("waiting period", "co-payment", "room rent limit", "sub-limit", "not payable:", "same proportion")):
            notes.append({"clause": no, "result": "unparsed", "why": "looks like a pricing clause but the wording did not match a known pattern; check it or compile with the model"})
        else:
            notes.append({"clause": no, "result": "no rule", "why": "definition, procedure or wording the rule engine does not price"})
    return order(rules), notes


def order(rules: list[dict]) -> list[dict]:
    def k(r):
        u = r.get("use", "")
        sub = 0 if r.get("id") == "initial_wait" else 1
        return (ORDER.index(u) if u in ORDER else len(ORDER), sub)
    return sorted(rules, key=k)


# ---- 2b. model compiler --------------------------------------------------------------------
def llm_prompt(clauses: dict[str, str]) -> str:
    cat = "\n".join(f"- {k}: {v['doc']} required={v['required']}" + (f" one_of={v['one_of']}" if v.get("one_of") else "")
                    for k, v in RULE_SPECS.items())
    body = "\n".join(f"{k} {v}" for k, v in clauses.items())
    return compile_prompt(cat, WHEN, body, ', '.join(_cats()))


def _cats() -> tuple[str, ...]:
    return CATEGORIES


def compile_llm(clauses: dict[str, str], gateway) -> tuple[list[dict], list[dict], dict]:
    task = "compile_policy" if gateway.tasks.get("compile_policy") else ("label_item" if gateway.tasks.get("label_item") else "default")
    req = ModelRequest(task=task, system=SYSTEM, prompt=llm_prompt(clauses), want_json=True, max_tokens=4096)

    def check(data):
        if isinstance(data, str):
            data = json.loads(data)
        rules = data.get("rules") if isinstance(data, dict) else data
        if not isinstance(rules, list) or not rules:
            raise ValueError("no rules in model output")
        rules = normalise(rules, clauses)
        data = {"rules": rules, "skipped": data.get("skipped", []) if isinstance(data, dict) else []}
        errs = validate(rules, clauses)[0]
        if errs:
            raise ValueError("; ".join(errs[:4]))
        return data

    resp, data = gateway.run(req, prompt_version=PROMPT_VERSION, validate=check)
    notes = [{"clause": r.get("clause"), "result": "rule", "use": r.get("use")} for r in data["rules"]]
    notes += [{"clause": s.get("clause"), "result": "skipped", "why": s.get("why", "")} for s in data.get("skipped", [])]
    meta = {"provider": resp.provider, "model": resp.model, "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens, "cost_inr": resp.cost_inr, "latency_ms": resp.latency_ms, "cached": resp.cached,
            "task_route": task}
    return order(data["rules"]), notes, meta


def normalise(rules: list[dict], clauses: dict[str, str]) -> list[dict]:
    """Bring model output to the house style: canonical ids (other screens rely on them), lower-case
    singular condition names, and the 'per' unit a sub-limit clause states but the model left out."""
    out = []
    for r in rules:
        r = {k: v for k, v in r.items() if v is not None}
        if r.get("use") == "waiting_period":
            r["id"] = "initial_wait" if "days" in r and "months" not in r else "specific_wait"
            if isinstance(r.get("conditions"), list):
                r["conditions"] = list(dict.fromkeys(_singular(str(c).lower().strip()) for c in r["conditions"]))
        if r.get("use") == "sub_limit":
            r["condition"] = str(r.get("condition", "")).lower().strip()
            r.setdefault("id", f"{r['condition'].replace(' ', '_')}_limit")
            m = re.search(r"\bper (eye|day|year|claim|policy year|admission)\b", clauses.get(str(r.get("clause")), ""), re.I)
            if m and not r.get("per"):
                r["per"] = m.group(1).lower()
        if isinstance(r.get("clause"), (int, float)):
            r["clause"] = str(r["clause"])
        out.append(r)
    return out


# ---- 3. validate ---------------------------------------------------------------------------
def validate(rules: list[dict], clauses: dict[str, str]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    known = set(RULES.names())
    ids: set[str] = set()
    for i, r in enumerate(rules, 1):
        use = r.get("use")
        where = f"rule {i} ({use or '?'})"
        if use not in known or use not in RULE_SPECS:
            errors.append(f"{where}: unknown rule type")
            continue
        spec = RULE_SPECS[use]
        for k in spec["required"]:
            if r.get(k) in (None, "", []):
                errors.append(f"{where}: missing {k}")
        for group in spec.get("one_of", []):
            if not any(r.get(k) is not None for k in group):
                errors.append(f"{where}: needs one of {', '.join(group)}")
        for k in ("days", "months", "amount", "percent"):
            if k in r and (not isinstance(r[k], (int, float)) or r[k] < 0):
                errors.append(f"{where}: {k} must be a positive number")
        if use in ("exclude_category", "proportional_deduction"):
            key = "categories" if use == "exclude_category" else "applies_to"
            bad = [c for c in (r.get(key) or []) if c not in CATEGORIES]
            if bad:
                errors.append(f"{where}: {', '.join(bad)} not bill categories (use {', '.join(CATEGORIES)})")
        if use == "co_pay" and isinstance(r.get("percent"), (int, float)) and r["percent"] > 50:
            warnings.append(f"{where}: co-pay of {r['percent']}% is unusually high")
        if isinstance(r.get("when"), dict) and (bad := set(r["when"]) - WHEN_KEYS):
            errors.append(f"{where}: unknown condition {', '.join(sorted(bad))} (use {', '.join(sorted(WHEN_KEYS))})")
        if "lines" in r:
            ls = r["lines"]
            if not isinstance(ls, dict) or not (ls.get("categories") or ls.get("match")):
                errors.append(f"{where}: lines needs categories or match words")
            elif bad := [c for c in ls.get("categories") or [] if c not in CATEGORIES]:
                errors.append(f"{where}: {', '.join(bad)} not bill categories (use {', '.join(CATEGORIES)})")
        if use == "benefit_limit":
            lim = r.get("limit")
            if not isinstance(lim, dict) or not (set(lim) & LIMIT_KEYS):
                errors.append(f"{where}: limit needs one of {', '.join(sorted(LIMIT_KEYS))}")
            else:
                if bad := set(lim) - LIMIT_KEYS:
                    errors.append(f"{where}: unknown limit {', '.join(sorted(bad))}")
                for k, v in lim.items():
                    if k in LIMIT_KEYS and (not isinstance(v, (int, float)) or v <= 0):
                        errors.append(f"{where}: limit {k} must be a positive number")
                    elif k in ("pct", "pct_of_si") and v > 100:
                        errors.append(f"{where}: limit {k} over 100%")
        if use == "room_rent_cap":
            for k in ("normal", "icu"):
                v = r.get(k)
                if v is not None and not (isinstance(v, dict) and ({"pct_of_si", "amount"} & set(v))):
                    errors.append(f"{where}: {k} must be {{pct_of_si}} or {{amount}}")
        c = str(r.get("clause") or "")
        if not c:
            warnings.append(f"{where}: no clause reference")
        elif clauses and c not in clauses:
            errors.append(f"{where}: clause §{c} is not in the document")
        rid = r.get("id") or use
        if rid in ids and use not in ("percent_cap", "exclude_category"):
            errors.append(f"{where}: duplicate rule id {rid}")
        ids.add(rid)
    if not any(r.get("use") == "sum_insured_limit" for r in rules):
        warnings.append("no sum insured limit: totals will not be capped")
    return errors, warnings


# ---- 4. reconcile with the live pack -------------------------------------------------------
def _canon(r: dict) -> str:
    def c(v):
        if isinstance(v, dict):
            return {k: c(x) for k, x in sorted(v.items())}
        if isinstance(v, list):
            return sorted(c(x) for x in v) if all(isinstance(x, str) for x in v) else [c(x) for x in v]
        if isinstance(v, str):
            return v.strip().lower()
        return v
    return json.dumps(c(r), sort_keys=True)


def _rkey(r: dict) -> str:
    return f"{r.get('use')}:{r.get('id') or ''}"


def reconcile(new: list[dict], live: list[dict]) -> tuple[list[dict], list[str]]:
    """Keep the live pack's aliases where the wording only gives the long form ('hernia' next to
    'inguinal hernia'), and keep a live rule's exact form when the meaning is unchanged."""
    by = {_rkey(r): r for r in live}
    out, kept = [], []
    for r in new:
        old = by.get(_rkey(r))
        if old:
            r = dict(r)
            for k in ("conditions", "items"):
                if isinstance(r.get(k), list) and isinstance(old.get(k), list):
                    extra = [x for x in old[k] if x not in r[k] and any(x in y for y in r[k])]
                    if extra:
                        r[k] = r[k] + extra
                        kept.append(f"{_rkey(r)}: kept aliases {', '.join(extra)} from the live pack")
            if _canon(r) == _canon(old):
                r = old
        out.append(r)
    return out, kept


def diff_rules(old: list[dict], new: list[dict]) -> dict:
    ob, nb = {_rkey(r): r for r in old}, {_rkey(r): r for r in new}
    added = [nb[k] for k in nb if k not in ob]
    removed = [ob[k] for k in ob if k not in nb]
    changed = []
    for k in nb:
        if k in ob and _canon(nb[k]) != _canon(ob[k]):
            fields = sorted({f for f in set(ob[k]) | set(nb[k]) if _canon({f: ob[k].get(f)}) != _canon({f: nb[k].get(f)})})
            changed.append({"key": k, "use": nb[k].get("use"), "clause": nb[k].get("clause"), "fields": fields,
                            "old": ob[k], "new": nb[k]})
    same = [k for k in nb if k in ob and _canon(nb[k]) == _canon(ob[k])]
    return {"added": added, "removed": removed, "changed": changed, "unchanged": len(same),
            "has_changes": bool(added or removed or changed)}
