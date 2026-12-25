"""The policy vector store (pgvector in the app's own Postgres).

What goes in: every policy wording and every live rule version, cut into clauses (a long clause into overlapping
windows), each embedded with the active AI profile's embedding model. Uploaded policy PDFs are indexed in full, so a
wording of hundreds of pages is searchable without putting it in a prompt.

Dates: each chunk carries the effective date of the rules it belongs to. search(..., as_of=admission date) returns, per
clause, the text in force on that day: a claim admitted before a policy change is answered from the old wording.

Re-indexing is incremental: a chunk whose text and model are unchanged keeps its vector (no new embedding call).
Without pgvector (or with no embedding model configured) search falls back to keyword ranking, so nothing breaks.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from datetime import date

import pymupdf
from sqlalchemy import Float, delete, func, inspect, select

from ..ai.gateway import AIError, active_profile, get_gateway
from ..config import get_settings
from ..core.jobs import enqueue, handler
from ..db import engine, session
from ..models import PolicyChunk, PolicyDocument
from ..rules import packs
from . import compiler
from . import storage as policy_storage

log = logging.getLogger("vectors")
WINDOW = 1200          # characters per chunk for long clauses
OVERLAP = 200
STOP = {"the", "a", "an", "of", "and", "or", "to", "in", "for", "is", "are", "be", "by", "on", "with", "any", "per", "as", "at", "if"}


# ---- availability ----------------------------------------------------------------------------------------------------
_ready: dict[str, bool] = {}


def table_ready() -> bool:
    """The chunks table exists (it is skipped by migrate when Postgres has no pgvector)."""
    if "t" not in _ready:
        try:
            _ready["t"] = inspect(engine).has_table(PolicyChunk.__tablename__)
        except Exception:
            return False
    return _ready["t"]


def _gateway(profile: str | None = None):
    gw = get_gateway(profile or active_profile())
    return gw if gw.embed_config() else None


# ---- what to index ---------------------------------------------------------------------------------------------------
def _windows(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= WINDOW:
        return [text] if text else []
    out, i = [], 0
    while i < len(text):
        out.append(text[i:i + WINDOW])
        i += WINDOW - OVERLAP
    return out


def _doc_text(d: PolicyDocument) -> str:
    data = policy_storage.read(d.storage_backend, d.storage_bucket, d.storage_key)
    return "\n".join(p.get_text() for p in pymupdf.open(stream=data, filetype="pdf"))


def sources(plan: str) -> list[dict]:
    """Every (source, clause, text) to index for a plan."""
    out: list[dict] = []

    def add(source: str, kind: str, eff: date | None, clauses: dict):
        for no, text in clauses.items():
            for part, w in enumerate(_windows(str(text))):
                out.append({"plan": plan, "source": source, "source_kind": kind, "effective_from": eff,
                            "clause": str(no) if no is not None else None, "part": part, "text": w})

    add(f"wording:{plan}", "wording", None, packs.load_policy(plan).get("clauses") or {})
    for p in packs.load_all():
        if p.plan == plan and p.status in packs.LIVE_STATES and p.clauses:
            add(p.key, "pack", p.effective_from, p.clauses)
    with session() as s:
        docs = s.execute(select(PolicyDocument).where(PolicyDocument.plan == plan).order_by(PolicyDocument.doc_version)).scalars().all()
        for d in docs:
            try:
                text = _doc_text(d)
            except Exception as e:       # an unreadable file must not stop the rest of the index
                log.warning("policy document %s not indexed: %s", d.id, e)
                continue
            clauses = compiler.segment(text)
            if len(clauses) < 3:         # not numbered: index the whole text in windows
                clauses = {None: text}
            eff = date.fromisoformat(d.effective_from) if d.effective_from else None
            add(f"doc:{d.id}", "document", eff, clauses)
    return out


def plans() -> list[str]:
    found = {p.plan for p in packs.load_all()}
    found |= {f.stem for f in (get_settings().config_dir / "policies").glob("*.yaml")}
    with session() as s:
        found |= set(s.execute(select(PolicyDocument.plan).distinct()).scalars())
    return sorted(found)


# ---- index ------------------------------------------------------------------------------------------------------------
def _sha(model: str, text: str) -> str:
    return hashlib.sha256(f"{model}\n{text}".encode()).hexdigest()


def index_plan(plan: str, profile: str | None = None) -> dict:
    """Bring the plan's chunks up to date. Returns counts and the embedding cost."""
    if not table_ready():
        return {"plan": plan, "error": "the vector store is off: Postgres has no pgvector extension"}
    gw = _gateway(profile)
    if not gw:
        return {"plan": plan, "error": "the AI profile has no embedding model (embeddings: in its YAML)"}
    model, dims = gw.embed_config()["model"], gw.embed_config().get("dims")
    want = sources(plan)
    for c in want:
        c["sha"] = _sha(model, c["text"])
    with session() as s:
        have = {(r.source, r.clause, r.part, r.sha): r.id for r in s.execute(
            select(PolicyChunk).where(PolicyChunk.plan == plan, PolicyChunk.embed_model == model)).scalars()}
    keep = {(c["source"], c["clause"], c["part"], c["sha"]) for c in want}
    new = [c for c in want if (c["source"], c["clause"], c["part"], c["sha"]) not in have]
    vectors, _, cost = gw.embed([c["text"] for c in new], kind="document") if new else ([], model, 0.0)
    with session() as s:
        stale = [i for k, i in have.items() if k not in keep]
        if stale:
            s.execute(delete(PolicyChunk).where(PolicyChunk.id.in_(stale)))
        s.execute(delete(PolicyChunk).where(PolicyChunk.plan == plan, PolicyChunk.embed_model != model))   # model changed
        for c, v in zip(new, vectors):
            s.add(PolicyChunk(**c, embed_model=model, dims=len(v) or dims or 0, embedding=v))
    return {"plan": plan, "model": model, "chunks": len(want), "embedded": len(new), "removed": len(have) - (len(have.keys() & keep)),
            "cost_inr": round(cost, 4)}


def index_all(profile: str | None = None) -> list[dict]:
    return [index_plan(p, profile) for p in plans()]


@handler("policy_index")
def policy_index_job(payload: dict) -> None:
    for plan in ([payload["plan"]] if payload.get("plan") else plans()):
        r = index_plan(plan, payload.get("profile"))
        log.info("policy index %s: %s", plan, r)


def queue_reindex(plan: str | None = None) -> None:
    enqueue("policy_index", {"plan": plan} if plan else {}, max_attempts=2)


# ---- search -----------------------------------------------------------------------------------------------------------
def _in_force(rows: list[dict], as_of: date | None) -> list[dict]:
    """Per clause keep the newest text in force on as_of (undated wording is the fallback for every date)."""
    best: dict[str, dict] = {}
    for r in rows:
        eff = r["effective_from"]
        if as_of and eff and eff > as_of:
            continue
        k = f"{r['clause']}#{r['part']}" if r["clause"] else f"{r['source']}#{r['part']}"
        cur = best.get(k)
        rank = (eff or date.min, r["score"])
        if cur is None or rank > ((cur["effective_from"] or date.min), cur["score"]):
            best[k] = r
    return sorted(best.values(), key=lambda r: -r["score"])


def _words(t: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in STOP and len(w) > 1]


def keyword_search(plan: str, query: str, k: int = 4, as_of: date | None = None) -> list[dict]:
    """The fallback: idf-weighted word overlap over the same sources (no embeddings, no database table)."""
    rows = [{**c, "score": 0.0} for c in sources(plan)]
    docs = [set(_words(r["text"])) for r in rows]
    q, n = set(_words(query)), max(1, len(rows))
    hit = lambda w, d: any(x.startswith(w[:6]) for x in d)      # noqa: E731  (prefix: 'cataracts' finds 'cataract')
    for r, d in zip(rows, docs):
        r["score"] = sum(math.log(1 + n / (1 + sum(1 for x in docs if hit(w, x)))) for w in q if hit(w, d))
    return [_out(r, "keyword") for r in _in_force([r for r in rows if r["score"] > 0], as_of)[:k]]


def _out(r: dict, mode: str) -> dict:
    return {"clause": r["clause"], "text": r["text"], "source": r["source"], "source_kind": r["source_kind"],
            "effective_from": r["effective_from"].isoformat() if r["effective_from"] else None,
            "score": round(float(r["score"]), 4), "mode": mode}


def search(plan: str, query: str, k: int = 4, *, as_of: date | None = None, profile: str | None = None) -> list[dict]:
    """The k policy passages closest in meaning to the query, as in force on as_of. Vector search when the store is
    up and indexed; keyword ranking otherwise (each result says which, in 'mode')."""
    query = (query or "").strip()
    if not query:
        return []
    gw = _gateway(profile) if table_ready() else None
    if gw:
        model = gw.embed_config()["model"]
        try:
            with session() as s:
                indexed = s.execute(select(func.count()).select_from(PolicyChunk)
                                    .where(PolicyChunk.plan == plan, PolicyChunk.embed_model == model)).scalar()
            if indexed:
                qv = gw.embed([query], kind="query")[0][0]
                rows = _nearest(plan, model, qv, max(k * 6, 24))
                return [_out(r, "vector") for r in _in_force(rows, as_of)[:k]]
        except AIError as e:
            log.warning("vector search unavailable, using keywords: %s", e)
    return keyword_search(plan, query, k, as_of)


def _nearest(plan: str, model: str, qv: list[float], n: int) -> list[dict]:
    cols = (PolicyChunk.clause, PolicyChunk.part, PolicyChunk.text, PolicyChunk.source, PolicyChunk.source_kind,
            PolicyChunk.effective_from)
    dist = PolicyChunk.embedding.op("<=>", return_type=Float)(qv)     # pgvector does the ranking: <=> is cosine distance
    with session() as s:
        rows = s.execute(select(*cols, (1 - dist).label("score")).where(PolicyChunk.plan == plan, PolicyChunk.embed_model == model)
                         .order_by(dist).limit(n)).all()
    return [dict(r._mapping) for r in rows]


def status() -> dict:
    gw = None
    try:
        gw = _gateway()
    except Exception:
        pass
    out = {"available": table_ready(), "profile": active_profile(), "embeddings": gw.embed_config() if gw else None, "plans": []}
    if not out["available"]:
        return out
    with session() as s:
        rows = s.execute(select(PolicyChunk.plan, PolicyChunk.embed_model, PolicyChunk.source_kind, func.count(),
                                func.count(func.distinct(PolicyChunk.source)), func.max(PolicyChunk.created_at))
                         .group_by(PolicyChunk.plan, PolicyChunk.embed_model, PolicyChunk.source_kind)).all()
    by: dict[str, dict] = {}
    for plan, model, kind, n, nsrc, at in rows:
        p = by.setdefault(plan, {"plan": plan, "chunks": 0, "sources": 0, "models": set(), "by_kind": {}, "updated_at": None})
        p["chunks"] += n
        p["sources"] += nsrc
        p["models"].add(model)
        p["by_kind"][kind] = n
        p["updated_at"] = max(filter(None, [p["updated_at"], at.isoformat() if at else None]), default=None)
    out["plans"] = [{**p, "models": sorted(p["models"])} for p in by.values()]
    return out
