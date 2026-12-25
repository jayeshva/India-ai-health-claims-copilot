"""Policy documents use the one application storage setting (app.core.storage). Kept as a thin module so
older imports still work. Each document remembers where it went, so switching the backend never orphans it."""
from __future__ import annotations

from ..core import storage as core
from ..core.storage import open_store, probe  # noqa: F401  (re-exported)

PREFIX = "policies"


def config() -> dict:
    return {**core.config(), "prefix": PREFIX}


def put(key: str, data: bytes) -> tuple[str, str, str | None]:
    """Store a policy file; returns (backend, locator, bucket)."""
    st = core.store()
    loc = st.put(key, data)
    return st.backend, loc, getattr(st, "name", None)


def read(backend: str, bucket: str | None, key: str) -> bytes:
    """Read a stored policy file: by its locator, or (older rows) by the backend and bucket it recorded."""
    if key.startswith("gs://") or backend != "gcs":
        return core.get(key)
    return open_store(backend, bucket).get(key)
