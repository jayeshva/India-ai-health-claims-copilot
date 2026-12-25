"""Policy library routes: storage choice, versioned uploads, compile runs and their logs. Work: policies/library.py."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from ..core import audit
from ..core.auth import actor
from ..policies import library, storage, vectors
from .ai import admin

router = APIRouter(prefix="/api/policies", tags=["policies"])


@router.get("/storage")
def get_storage():
    """Read-only: where policy documents go. Changed in Settings → Storage (/api/storage)."""
    return storage.config()


@router.get("/documents")
def list_documents():
    return library.list_documents()


@router.post("/documents")
async def upload_document(file: UploadFile, plan: str = Form(...), claim_type: str = Form("hospitalisation"),
                          effective_from: str | None = Form(None), note: str | None = Form(None),
                          compile_now: bool = Form(False), x_officer: str = Depends(actor)):
    data = await file.read(library.MAX_MB * 1024 * 1024 + 1)
    return library.upload_document(data, file.filename or "policy.pdf", plan=plan, claim_type=claim_type,
                                   effective_from=effective_from, note=note, compile_now=compile_now, x_officer=x_officer)


@router.get("/documents/{doc_id}/file")
def document_file(doc_id: str):
    data, mime, filename = library.document_file(doc_id)
    return Response(data, media_type=mime, headers={"Content-Disposition": f'inline; filename="{filename}"'})


class CompileIn(BaseModel):
    document_ids: list[str] = []
    plans: list[str] = []            # compile the latest document of each plan
    all_latest: bool = False
    mode: str = "auto"               # auto | pattern | llm


@router.post("/compile")
def compile_documents(body: CompileIn, x_officer: str = Depends(actor)):
    return library.compile_documents(body.document_ids, body.plans, body.all_latest, body.mode, x_officer)


@router.get("/runs")
def list_runs(group: str | None = None, since: str | None = None, until: str | None = None, limit: int = 100):
    return library.list_runs(group, since, until, limit)


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    return library.get_run(run_id)


@router.post("/runs/{run_id}/publish")
def publish(run_id: str, actor: str = Depends(admin)):
    return library.publish(run_id, actor)


@router.post("/runs/{run_id}/discard")
def discard(run_id: str, actor: str = Depends(admin)):
    return library.discard(run_id, actor)


@router.post("/runs/{run_id}/retry")
def retry(run_id: str, x_officer: str = Depends(actor)):
    return library.retry(run_id, x_officer)


# ---- the policy vector store (pgvector) ---------------------------------------------------------------------------------
@router.get("/index")
def index_status():
    """What is in the vector store: chunks per plan, the embedding model, and whether pgvector is available."""
    return vectors.status()


class ReindexIn(BaseModel):
    plan: str | None = None


@router.post("/index")
def reindex(body: ReindexIn, x_officer: str = Depends(actor)):
    """Re-index one plan (or all) in the background. Only new or changed text is embedded again."""
    vectors.queue_reindex(body.plan)
    audit.log("policy_reindex", actor=x_officer, detail={"plan": body.plan or "all"})
    return {"queued": True}


@router.get("/search")
def search(plan: str, q: str, k: int = 5, as_of: str | None = None):
    """Semantic search over a plan's policy wording, as in force on as_of (YYYY-MM-DD)."""
    try:
        d = date.fromisoformat(as_of) if as_of else None
    except ValueError:
        raise HTTPException(422, "as_of must be YYYY-MM-DD") from None
    return {"plan": plan, "q": q, "as_of": as_of, "results": vectors.search(plan, q, max(1, min(k, 20)), as_of=d)}
