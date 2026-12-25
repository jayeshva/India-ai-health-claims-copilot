"""What the agent sees about a claim: the page readings, the non-payable bill lines, the plan's approve threshold."""
from __future__ import annotations

import json
from datetime import date

from sqlalchemy import select

from ..assistant.grounding import strip
from ..db import session
from ..documents.categorise import categorise
from ..models import Claim, Page
from ..rules import packs
from .constants import MAX_PAGES_CHARS
from .tools import Ctx


def pages_text(claim_pk: str) -> str:
    with session() as s:
        rows = s.execute(select(Page).where(Page.claim_pk == claim_pk).order_by(Page.file_id, Page.page_no)).scalars().all()
        pages = {f"P{i + 1}": {"type": p.page_type, "reading": strip(p.reading)} for i, p in enumerate(rows)}
    text = json.dumps(pages, ensure_ascii=False, default=str)
    if len(text) > MAX_PAGES_CHARS:
        pages = {k: {"type": v["type"], "reading": json.dumps(v["reading"], ensure_ascii=False, default=str)[:3000]} for k, v in pages.items()}
        text = json.dumps(pages, ensure_ascii=False, default=str)[:MAX_PAGES_CHARS]
    return text


def non_payable_lines(claim_pk: str) -> list[str]:
    """Bill lines that are non-payable by the fixed dictionary (clause 5.1): toiletries, attendant charges..."""
    with session() as s:
        readings = s.execute(select(Page.reading).where(Page.claim_pk == claim_pk)).scalars().all()
    out = []
    for r in readings:
        for li in (r or {}).get("line_items") or []:
            d = (li or {}).get("description")
            desc = str((d.get("value") if isinstance(d, dict) else d) or "")
            if desc and categorise(desc)[0] == "non_payable":
                out.append(desc)
    return list(dict.fromkeys(out))


def approve_below(ctx: Ctx, intake: dict) -> float:
    """The plan's approve threshold from the rule version in force (5% if unknown)."""
    try:
        with session() as s:
            c = s.get(Claim, ctx.claim_pk)
            adm = ((c.facts or {}).get("admission_date"))
        on = date.fromisoformat(str(adm)[:10]) if adm else None
        return float((packs.select(ctx.plan, on).decision or {}).get("approve_if_deduction_pct_below", 5)) if ctx.plan else 5.0
    except Exception:
        return 5.0
