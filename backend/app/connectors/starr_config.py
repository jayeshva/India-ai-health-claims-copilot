"""Starr core integration settings, managed in Settings → Starr core (stored in the database).

Env values (CORE_URL, CORE_USERNAME, CORE_PASSWORD, ENABLE_EVAL_API, PUBLIC_BASE_URL, ...) are only the defaults
before an admin saves anything. The password is encrypted at rest and never returned to the browser.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from ..ai.connections import _dec, _enc
from ..config import get_settings
from ..core import settings_store

KEY = "starr_core"
LAST_SWEEP = "starr_last_sweep"
TTL_S = 30


def _defaults() -> dict:
    s = get_settings()
    return {
        # connection
        "url": s.core_url, "username": s.core_username, "timeout_s": 20, "max_attempts": 5,
        "session_max_calls": s.core_session_max_calls, "session_max_seconds": s.core_session_max_seconds,
        # decisions sent to Starr
        "sending": True, "sweep_minutes": 5,
        # inbound hooks
        "eval_hook": s.enable_eval_api, "public_base_url": s.public_base_url,
        "max_download_mb": s.max_download_mb, "max_pages_per_claim": s.max_pages_per_claim,
    }


LIMITS = {"timeout_s": (3, 120), "max_attempts": (1, 10), "session_max_calls": (1, 1000),
          "session_max_seconds": (30, 3600), "sweep_minutes": (1, 1440), "max_download_mb": (1, 300),
          "max_pages_per_claim": (1, 500)}

_cache: tuple[float, dict] | None = None


def raw() -> dict:
    return settings_store.get(KEY) or {}


def effective() -> dict:
    """Saved values over env defaults, with the decrypted password. Cached briefly (workers re-read within TTL_S)."""
    global _cache
    if _cache and time.time() - _cache[0] < TTL_S:
        return _cache[1]
    try:
        saved = raw()
    except Exception:        # no database yet
        saved = {}
    cfg = {**_defaults(), **{k: v for k, v in saved.items() if k != "password_enc"}}
    cfg["password"] = _password(saved)
    _cache = (time.time(), cfg)
    return cfg


def _password(saved: dict) -> str:
    if saved.get("password_enc"):
        return _dec(saved["password_enc"])
    return get_settings().core_password


def reset() -> None:
    global _cache
    _cache = None


def public() -> dict:
    """For the browser: no password, only whether one is set and where it came from."""
    saved = raw()
    cfg = {**_defaults(), **{k: v for k, v in saved.items() if k != "password_enc"}}
    pw = _password(saved)
    cfg["password_set"] = bool(pw)
    cfg["password_source"] = "saved" if saved.get("password_enc") else "environment"
    cfg["saved_fields"] = sorted(k for k in saved if k != "password_enc")
    return cfg


def save(changes: dict) -> dict:
    saved = raw()
    out = dict(saved)
    for k, v in changes.items():
        if k == "password":
            if v:                       # blank = keep the current one
                out["password_enc"] = _enc(v)
            continue
        if k not in _defaults():
            continue
        if k in LIMITS:
            lo, hi = LIMITS[k]
            v = int(v)
            if not lo <= v <= hi:
                raise ValueError(f"{k.replace('_', ' ')} must be between {lo} and {hi}")
        if k == "url" and not str(v).startswith(("https://", "http://")):
            raise ValueError("the core URL must start with https:// (or http:// for a local mock)")
        out[k] = v
    settings_store.put(KEY, out)
    reset()
    return public()


def clear_password() -> None:
    saved = raw()
    saved.pop("password_enc", None)
    settings_store.put(KEY, saved)
    reset()


def sweep_due() -> bool:
    """True when the retry sweep should run now (every `sweep_minutes`); records the run."""
    cfg = effective()
    if not cfg["sending"]:
        return False
    last = settings_store.get(LAST_SWEEP)
    now = time.time()
    if last and now - float(last) < cfg["sweep_minutes"] * 60:
        return False
    settings_store.put(LAST_SWEEP, now)
    return True


def last_sweep_iso() -> str | None:
    last = settings_store.get(LAST_SWEEP)
    return datetime.fromtimestamp(float(last), timezone.utc).isoformat() if last else None
