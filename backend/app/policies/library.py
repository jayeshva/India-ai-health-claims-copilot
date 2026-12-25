"""Policy library: versioned policy documents, compile runs (single or batch), their logs, publish and discard."""
from __future__ import annotations

import hashlib
import re
import uuid
from datetime import date, timezone

import pymupdf
import yaml
from sqlalchemy import func, select

from ..config import get_settings
from ..core import audit
from ..core.jobs import enqueue
from ..db import session
from ..models import CompileRun, EventLog, PolicyDocument
from ..rules import packs
from ..services.errors import BadRequest, Conflict, NotFound, ServiceError, TooLarge
from ..services.paging import window
from . import pipeline, storage, vectors

MAX_MB = 20


def _iso(d) -> str | None:
    """Stored times are UTC: say so (a bare timestamp is read as local time by browsers)."""
    if not d:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).isoformat()


def _nid() -> str:
    return uuid.uuid4().hex[:16]


def _plans() -> list[dict]:
    seen: dict[str, dict] = {}
    for p in packs.load_all():
        seen.setdefault(p.plan, {"plan": p.plan})
    for f in (get_settings().config_dir / "policies").glob("*.yaml"):
        seen.setdefault(f.stem, {"plan": f.stem})
    out = []
    for k in sorted(seen):
        out.append({"plan": k, "name": packs.load_policy(k).get("plan_name") or k.title()})
    return out


# ---- storage -------------------------------------------------------------------------------
# ---- documents -----------------------------------------------------------------------------
def _store_doc(s, *, plan: str, claim_type: str, filename: str, data: bytes, actor: str,
               effective_from: str | None = None, note: str | None = None) -> PolicyDocument:
    sha = hashlib.sha256(data).hexdigest()
    dup = s.execute(select(PolicyDocument).where(PolicyDocument.plan == plan, PolicyDocument.sha256 == sha)).scalars().first()
    if dup:
        raise Conflict(f"This file is already stored as {plan} document v{dup.doc_version}")
    try:
        pages = len(pymupdf.open(stream=data, filetype="pdf"))
    except Exception:
        raise BadRequest("Not a readable PDF") from None
    ver = (s.execute(select(func.max(PolicyDocument.doc_version)).where(PolicyDocument.plan == plan)).scalar() or 0) + 1
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", filename)[-120:] or "policy.pdf"
    backend, loc, bucket = storage.put(f"{storage.PREFIX}/{plan}/v{ver}/{safe}", data)
    doc = PolicyDocument(id=_nid(), plan=plan, claim_type=claim_type, doc_version=ver, filename=filename, sha256=sha,
                         size=len(data), pages=pages, storage_backend=backend,
                         storage_bucket=bucket if backend == "gcs" else None, storage_key=loc,
                         effective_from=effective_from or None, note=note or None, uploaded_by=actor)
    s.add(doc)
    s.flush()
    return doc


def _seed() -> None:
    """First visit: register the bundled policy wordings as version 1 of each plan."""
    with session() as s:
        if s.execute(select(func.count(PolicyDocument.id))).scalar():
            return
        folder = get_settings().dataset_dir / "policies"
        for f in sorted(folder.glob("*_policy_wording.pdf")):
            plan = f.name.split("_")[0]
            try:
                _store_doc(s, plan=plan, claim_type="hospitalisation", filename=f.name, data=f.read_bytes(), actor="system",
                           effective_from="2020-01-01", note="Bundled policy wording")
            except ServiceError:
                pass


def _doc_out(d: PolicyDocument, last: CompileRun | None, latest: bool) -> dict:
    return {"id": d.id, "plan": d.plan, "claim_type": d.claim_type, "doc_version": d.doc_version, "filename": d.filename,
            "sha256": d.sha256, "size": d.size, "pages": d.pages, "storage_backend": d.storage_backend,
            "storage_bucket": d.storage_bucket, "storage_key": d.storage_key, "effective_from": d.effective_from,
            "note": d.note, "uploaded_by": d.uploaded_by, "uploaded_at": _iso(d.uploaded_at), "latest": latest,
            "last_run": _run_brief(last) if last else None}


def list_documents():
    _seed()
    with session() as s:
        docs = s.execute(select(PolicyDocument).order_by(PolicyDocument.plan, PolicyDocument.doc_version.desc())).scalars().all()
        runs = s.execute(select(CompileRun).order_by(CompileRun.created_at.desc())).scalars().all()
        last: dict[str, CompileRun] = {}
        for r in runs:
            last.setdefault(r.document_id, r)
        top: dict[str, int] = {}
        for d in docs:
            top[d.plan] = max(top.get(d.plan, 0), d.doc_version)
        return {"plans": _plans(), "documents": [_doc_out(d, last.get(d.id), d.doc_version == top[d.plan]) for d in docs]}


def upload_document(data: bytes, filename: str, *, plan: str, claim_type: str = "hospitalisation",
                    effective_from: str | None = None, note: str | None = None, compile_now: bool = False,
                    x_officer: str) -> dict:
    """Store a new version of a plan's policy wording, and optionally compile it straight away."""
    if not re.fullmatch(r"[a-z0-9_]{2,20}", plan):
        raise BadRequest("plan must be a short lower-case id, like smart")
    if effective_from:
        try:
            date.fromisoformat(effective_from)
        except ValueError:
            raise BadRequest("effective_from must be YYYY-MM-DD") from None
    if len(data) > MAX_MB * 1024 * 1024:
        raise TooLarge(f"Policy files are limited to {MAX_MB} MB")
    with session() as s:
        doc = _store_doc(s, plan=plan, claim_type=claim_type, filename=filename or "policy.pdf", data=data,
                         actor=x_officer, effective_from=effective_from, note=note)
        out = _doc_out(doc, None, True)
    audit.log("policy_uploaded", actor=x_officer, detail={"document": out["id"], "plan": plan, "version": out["doc_version"],
                                                          "backend": out["storage_backend"], "sha256": out["sha256"][:16]})
    vectors.queue_reindex(plan)                      # the full wording becomes searchable in the vector store
    if compile_now:
        out["group"] = _start([out["id"]], "auto", x_officer)
    return out


def document_file(doc_id: str) -> tuple[bytes, str, str]:
    with session() as s:
        d = s.get(PolicyDocument, doc_id)
        if not d:
            raise NotFound("document not found")
        data = storage.read(d.storage_backend, d.storage_bucket, d.storage_key)
        return data, d.mime, d.filename


# ---- compile runs --------------------------------------------------------------------------
def _run_brief(r: CompileRun) -> dict:
    res = r.result or {}
    d = res.get("diff") or {}
    return {"id": r.id, "group_id": r.group_id, "document_id": r.document_id, "plan": r.plan, "mode": r.mode,
            "status": r.status, "error": r.error, "created_by": r.created_by, "created_at": _iso(r.created_at),
            "started_at": _iso(r.started_at),
            "finished_at": _iso(r.finished_at),
            "steps": r.steps or pipeline.blank_steps(), "draft": res.get("draft"), "base": res.get("base"),
            "compiler": res.get("compiler"),
            "summary": {"added": len(d.get("added", [])), "changed": len(d.get("changed", [])),
                        "removed": len(d.get("removed", [])), "unchanged": d.get("unchanged")} if d else None,
            "replay": {k: v for k, v in (res.get("replay") or {}).items() if k != "rows"} or None}


def _start(doc_ids: list[str], mode: str, actor: str) -> str:
    if mode not in ("auto", "pattern", "llm"):
        raise BadRequest("mode must be auto, pattern or llm")
    group = _nid()
    run_ids = []
    with session() as s:
        for did in doc_ids:
            d = s.get(PolicyDocument, did)
            if not d:
                raise NotFound(f"document {did} not found")
            r = CompileRun(id=_nid(), group_id=group, document_id=did, plan=d.plan, mode=mode, created_by=actor,
                           steps=pipeline.blank_steps())
            s.add(r)
            run_ids.append(r.id)
    # enqueue after the runs are committed, so a worker never picks up a run that is not saved yet
    for rid in run_ids:
        jid = enqueue("policy_compile", {"run_id": rid}, max_attempts=2)
        with session() as s:
            s.get(CompileRun, rid).job_id = jid
    audit.log("policy_compile_started", actor=actor, detail={"group": group, "documents": doc_ids, "mode": mode})
    return group


def compile_documents(document_ids: list[str], plans: list[str], all_latest: bool, mode: str, x_officer: str) -> dict:
    """Compile chosen documents, or the latest document of chosen plans (or of every plan)."""
    _seed()
    ids = list(dict.fromkeys(document_ids))
    if plans or all_latest:
        with session() as s:
            docs = s.execute(select(PolicyDocument)).scalars().all()
            latest: dict[str, PolicyDocument] = {}
            for d in docs:
                if d.plan not in latest or d.doc_version > latest[d.plan].doc_version:
                    latest[d.plan] = d
            for p, d in latest.items():
                if all_latest or p in plans:
                    if d.id not in ids:
                        ids.append(d.id)
    if not ids:
        raise BadRequest("choose at least one document")
    return {"group_id": _start(ids, mode, x_officer), "runs": len(ids)}


def list_runs(group: str | None = None, since: str | None = None, until: str | None = None, limit: int = 100):
    with session() as s:
        q = window(select(CompileRun), CompileRun.created_at, since, until).order_by(CompileRun.created_at.desc())
        limit = max(1, min(limit, 500))
        if group:
            q = q.where(CompileRun.group_id == group)
        runs = s.execute(q.limit(limit)).scalars().all()
        docs = {d.id: d for d in s.execute(select(PolicyDocument).where(PolicyDocument.id.in_({r.document_id for r in runs}))).scalars()}
        return [{**_run_brief(r), "document": {"filename": docs[r.document_id].filename, "doc_version": docs[r.document_id].doc_version}
                 if r.document_id in docs else None} for r in runs]


def get_run(run_id: str):
    with session() as s:
        r = s.get(CompileRun, run_id)
        if not r:
            raise NotFound("run not found")
        d = s.get(PolicyDocument, r.document_id)
        events = []
        if r.job_id:
            rows = s.execute(select(EventLog).where(EventLog.job_id == r.job_id).order_by(EventLog.id)).scalars().all()
            events = [{"id": e.id, "at": _iso(e.created_at), "step": e.step, "kind": e.kind, "level": e.level,
                       "message": e.message, "data": e.data, "duration_ms": e.duration_ms, "cost_inr": e.cost_inr} for e in rows]
        return {**_run_brief(r), "result": r.result or {}, "document": _doc_out(d, None, False) if d else None, "events": events}


def _draft_path(r: CompileRun):
    key = (r.result or {}).get("draft")
    p = packs.find(key)
    if not p:
        raise Conflict("the draft version for this run no longer exists")
    return p, get_settings().config_dir / "claim_packs" / p.path


def publish(run_id: str, actor: str) -> dict:
    with session() as s:
        r = s.get(CompileRun, run_id)
        if not r or r.status != "review":
            raise Conflict("only a run waiting for review can be published")
        p, path = _draft_path(r)
        text = path.read_text()
        head = "".join(l + "\n" for l in text.splitlines() if l.startswith("#"))
        data = yaml.safe_load(text)
        data["status"] = "active"
        packs.write(path, head + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110))
        r.status = "published"
        key = p.key
    packs.reload()
    vectors.queue_reindex(key.split("/")[0])       # the new version's wording goes into the vector store
    audit.log("policy_published", actor=actor, detail={"run": run_id, "pack": key})
    return {"ok": True, "pack": key}


def discard(run_id: str, actor: str) -> dict:
    with session() as s:
        r = s.get(CompileRun, run_id)
        if not r or r.status not in ("review", "failed", "unchanged"):
            raise Conflict("this run cannot be discarded")
        if r.status == "review":
            p, path = _draft_path(r)
            if p.status == "draft":
                packs.remove(path)
        r.status = "discarded"
    packs.reload()
    audit.log("policy_draft_discarded", actor=actor, detail={"run": run_id})
    return {"ok": True}


def retry(run_id: str, x_officer: str) -> dict:
    with session() as s:
        r = s.get(CompileRun, run_id)
        if not r:
            raise NotFound("run not found")
        doc_id, mode = r.document_id, r.mode
    return {"group_id": _start([doc_id], mode, x_officer)}
