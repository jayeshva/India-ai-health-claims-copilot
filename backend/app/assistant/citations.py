"""Citations in an answer are checked against the claim: only pages and clauses that exist are kept."""
from __future__ import annotations

import re

_REF = r"(?:P\d+|C\d[\w.]*)"
_GROUP = re.compile(r"\[\s*([\w.]+(?:\s*[,;]\s*[\w.]+)*)\s*\]")   # [P1] or a group such as [P1, C5.1]


def check(answer: str, page_refs: dict, clause_refs: dict) -> tuple[str, list[dict]]:
    """Keep only citations that exist in this claim's record. A group like [P1, C5.1] is split into [P1][C5.1];
    made-up refs (or record names such as policy_record) are removed from the text."""
    out, seen = [], set()

    def keep(m):
        tokens = [t.strip().rstrip(".") for t in re.split(r"[,;]", m.group(1))]
        if not any(re.fullmatch(_REF, t) for t in tokens) and not any(t in page_refs or t in clause_refs for t in tokens):
            return m.group(0)                      # ordinary brackets, not a citation
        kept = []
        for ref in tokens:
            if ref in page_refs or ref in clause_refs:
                kept.append(f"[{ref}]")
                if ref not in seen:
                    seen.add(ref)
                    out.append({"ref": ref, "kind": "page", **page_refs[ref]} if ref in page_refs
                               else {"ref": ref, "kind": "clause", **clause_refs[ref]})
        return "".join(kept)
    text = _GROUP.sub(keep, answer)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return re.sub(r"[ \t]+([.,;:])", r"\1", text).strip(), out


def strip_all(text: str) -> str:
    """A drafted message goes to Starr as plain remarks: no citation brackets."""
    return re.sub(r"\s*\[\s*(?:P\d+|C\d[\w.]*)(?:\s*[,;]\s*[\w.]+)*\s*\]", "", text).strip()
