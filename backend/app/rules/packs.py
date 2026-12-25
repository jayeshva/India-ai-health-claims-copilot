"""Rule versions: versioned YAML that says which rules run for a plan, stored as claim_packs/<plan>/<version>.yaml.
Versions are picked by the date the pack says it applies by, never simply the newest. One version covers every kind
of claim for its plan: a rule that applies only to some (e.g. room rent, not day-care) says so with `when: claim_type`."""
from __future__ import annotations

import hashlib
import logging
import re
import time
import uuid
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel

from ..config import get_settings
from ..core import settings_store, storage

LIVE_STATES = {"active", "retired"}   # retired: still prices claims inside its date range
# withdrawn: taken back after publishing; never selected by date (only by explicit version, e.g. replay)


class ClaimPack(BaseModel):
    plan: str
    version: str
    status: str = "active"
    effective_from: date
    effective_to: date | None = None
    applies_by: str = "admission_date"
    changelog: str = ""
    required_documents: list[str] = []
    rules: list[dict]
    decision: dict = {}
    source: dict = {}                 # set by the compile pipeline: which document and run produced it
    clauses: dict = {}                # clause text compiled with this version
    path: str = ""
    content_hash: str = ""

    @property
    def key(self) -> str:
        return f"{self.plan}@{self.version}"


def norm_key(key: str | None) -> str | None:
    """Keys before the per-plan layout had a claim type in them (smart/hospitalisation@1.1.0): read them as smart@1.1.0."""
    return re.sub(r"^([^/@]+)/[^@]+@", r"\1@", key) if key else key


def find(key: str | None) -> ClaimPack | None:
    """The rule version a key names; old-style keys stored on earlier claims still resolve."""
    k = norm_key(key)
    return next((p for p in load_all() if p.key == k), None)


def _vkey(v: str) -> tuple:
    return tuple(int(x) for x in v.split("."))


log = logging.getLogger(__name__)
STAMP_KEY = "rules:stamp"     # bumped in the settings table whenever any process changes a rule version
CHECK_EVERY = 5.0             # seconds between stamp checks: the longest a published change takes to reach a worker
_seen = {"stamp": None, "at": float("-inf")}


def _stamp() -> str | None:
    try:
        return settings_store.get(STAMP_KEY)
    except Exception:          # database not ready yet (first start, tests): keep what is loaded
        return _seen["stamp"]


def _fresh() -> None:
    """Every process caches the rule versions. The API, the workers and every Cloud Run instance are separate
    processes, so one that changes rules bumps a stamp in the database and the others reload when they see it."""
    t = time.monotonic()
    if t - _seen["at"] < CHECK_EVERY:
        return
    _seen["at"] = t
    stamp = _stamp()
    if stamp != _seen["stamp"]:
        _seen["stamp"] = stamp
        _clear()


def load_all(root: str | None = None) -> tuple[ClaimPack, ...]:
    if not root:
        _fresh()
    return _load_all(root)


@lru_cache
def _load_all(root: str | None = None) -> tuple[ClaimPack, ...]:
    base = Path(root) if root else get_settings().config_dir / "claim_packs"
    if not root:
        sync()
    packs = []
    for p in sorted(base.glob("*/*.yaml")):
        raw = p.read_bytes()
        data = yaml.safe_load(raw)
        data.pop("claim_type", None)
        data["path"] = str(p.relative_to(base))
        data["content_hash"] = "sha256:" + hashlib.sha256(raw).hexdigest()[:16]
        packs.append(ClaimPack(**data))
    return tuple(packs)


MIRROR = "rules/claim_packs"


def sync() -> None:
    """With Cloud Storage as the backend, fetch rule versions other servers wrote (and share ours). No-op on local disk."""
    base = get_settings().config_dir / "claim_packs"
    storage.sync_folder(MIRROR, base, "*/*.yaml")
    migrate_layout(base)


def migrate_layout(base: Path) -> int:
    """One-time move from <plan>/<claim type>/<version>.yaml to <plan>/<version>.yaml, here and in the bucket.
    The `claim_type:` line goes too. A version already in the new place wins. Returns how many files moved."""
    moved = 0
    shared = base.resolve() == (get_settings().config_dir / "claim_packs").resolve()   # mirrored to the bucket
    for old in sorted(base.glob("*/*/*.yaml")):
        new = base / old.parent.parent.name / old.name
        if not new.exists():
            text = re.sub(r"(?m)^claim_type:.*\n", "", old.read_text())
            text = re.sub(r"\b([a-z0-9_]+)/[a-z_]+@(\d)", r"\1@\2", text)      # old keys in the changelog
            if shared:
                write(new, text)
            else:
                new.write_text(text)
        rel = old.relative_to(base)
        old.unlink()
        if shared:
            storage.mirror_delete(f"{MIRROR}/{rel}")
        try:
            old.parent.rmdir()
        except OSError:
            pass
        moved += 1
    if moved:
        log.info("moved %s rule version(s) to the per-plan layout", moved)
    return moved


def write(path: Path, text: str) -> None:
    """Write a rule version file and copy it to the shared bucket (when configured)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    rel = path.relative_to(get_settings().config_dir / "claim_packs")
    storage.mirror_put(f"{MIRROR}/{rel}", text.encode())


def remove(path: Path) -> None:
    path.unlink(missing_ok=True)
    storage.mirror_delete(f"{MIRROR}/{path.relative_to(get_settings().config_dir / 'claim_packs')}")


def _clear() -> None:
    _load_all.cache_clear()
    load_policy.cache_clear()


def reload() -> None:
    """Reload here, and tell every other process to reload (within CHECK_EVERY seconds)."""
    _clear()
    stamp = uuid.uuid4().hex
    try:
        settings_store.put(STAMP_KEY, stamp)
        _seen["stamp"], _seen["at"] = stamp, time.monotonic()
    except Exception as e:
        log.warning("rule change not announced to other processes: %s", e)


def select(plan: str, on: date | None, *, received: date | None = None, version: str | None = None) -> ClaimPack:
    cands = [p for p in load_all() if p.plan == plan]
    if not cands:
        raise LookupError(f"no rule version for plan={plan}")
    if version:
        for p in cands:
            if p.version == version:
                return p
        raise LookupError(f"no rule version {plan}@{version}")
    live = [p for p in cands if p.status in LIVE_STATES]
    if not live:
        raise LookupError(f"no live rule version for plan={plan}")

    def day(p: ClaimPack) -> date:
        return (received if p.applies_by == "received_date" else on) or date.today()

    newest = lambda ps: max(ps, key=lambda p: (p.effective_from, _vkey(p.version)))   # noqa: E731
    in_force = [p for p in live if p.effective_from <= day(p) and (p.effective_to is None or day(p) <= p.effective_to)]
    if in_force:
        return newest(in_force)
    # nothing in force that day: the latest version that had started by then; never one that starts later
    started = [p for p in live if p.effective_from <= day(p)]
    if started:
        return newest(started)
    return min(live, key=lambda p: (p.effective_from, _vkey(p.version)))     # before every version: the oldest


@lru_cache
def load_policy(plan: str) -> dict:
    p = get_settings().config_dir / "policies" / f"{plan}.yaml"
    if not p.exists():
        return {"clauses": {}}
    return yaml.safe_load(p.read_text())


def clause_text(plan: str, clause: str | None, pack: ClaimPack | None = None) -> str | None:
    """The wording of a clause. With the rule version that priced a claim: that version's own text first, then the
    newest version that started no later than it, so a 2026 claim never quotes wording from the 2027 policy year."""
    if not clause:
        return None
    if pack and str(clause) in pack.clauses:
        return pack.clauses[str(clause)]
    # the newest live pack that carries its own clause text (published by the compile pipeline) wins
    for p in sorted((p for p in load_all() if p.plan == plan and p.status == "active" and p.clauses
                     and (pack is None or p.effective_from <= pack.effective_from)),
                    key=lambda p: (p.effective_from, _vkey(p.version)), reverse=True):
        if str(clause) in p.clauses:
            return p.clauses[str(clause)]
    return load_policy(plan).get("clauses", {}).get(str(clause))
