"""Shared helpers for log-style listings: a date window plus keyset paging on id.

Pages run newest first. The client passes ``before_id`` (the last id it holds) to
fetch the next, older page, so rows never shift or repeat as new ones arrive.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .errors import Unprocessable

MAX_PAGE = 200


def parse_ts(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        raise Unprocessable(f"bad timestamp: {v}") from None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def window(qry, col, since: str | None, until: str | None):
    a, b = parse_ts(since), parse_ts(until)
    if a:
        qry = qry.where(col >= a)
    if b:
        qry = qry.where(col < b)
    return qry


def page(qry, id_col, before_id: int | None, limit: int):
    limit = max(1, min(limit, MAX_PAGE))
    if before_id:
        qry = qry.where(id_col < before_id)
    return qry.order_by(id_col.desc()).limit(limit), limit
