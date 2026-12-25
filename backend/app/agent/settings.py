"""Whether new live claims get an AI agent review. Off unless an administrator turns it on: every review is extra
model calls. A claim can still ask for one on its own (upload form, the claim page, an evaluation run)."""
from __future__ import annotations

from ..core import settings_store

KEY = "agent_review"


def get() -> dict:
    try:
        saved = settings_store.get(KEY) or {}
    except Exception:          # no database yet
        saved = {}
    return {"live_default": bool(saved.get("live_default", False))}


def put(live_default: bool) -> dict:
    settings_store.put(KEY, {"live_default": bool(live_default)})
    return get()


def wanted(requested: bool | None) -> bool:
    """A claim's own choice wins; otherwise the live default."""
    return get()["live_default"] if requested is None else bool(requested)
