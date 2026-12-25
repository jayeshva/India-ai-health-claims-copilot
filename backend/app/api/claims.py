"""Claims routes. The work is in services/claims.py, services/decisions.py and pipeline/ (intake, imports)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.auth import actor
from ..db import get_db
from ..evals.datasets import pack_status as status
from ..pipeline import imports
from ..pipeline.intake import IntakeError, create_claim
from ..services import claims as svc
from ..services.decisions import DecisionIn, record_decision

router = APIRouter(prefix="/api/claims", tags=["claims"])
summary = svc.summary            # kept for callers that list claims


@router.get("")
def list_claims(status: str | None = None, source: str | None = Query(None), q: str | None = None, flagged: bool | None = None,
                include_eval: bool = False, limit: int = 200, since: str | None = None, until: str | None = None,
                db: Session = Depends(get_db)):
    """since/until (ISO) filter on received_at: since inclusive, until exclusive."""
    return svc.list_claims(db, status=status, source=source, q=q, flagged=flagged, include_eval=include_eval, limit=limit,
                           since=since, until=until)


@router.post("")
async def upload_claim(claim_id: str = Form(...), policy_number: str = Form(...), claim_type: str | None = Form(None),
                       network: str | None = Form(None), fresh: bool = Form(False), agent_review: str | None = Form(None),
                       files: list[UploadFile] | None = None,
                       x_officer: str = Depends(actor)):
    data = [(f.filename or f"file{i}", await f.read(), None) for i, f in enumerate(files or [])]
    try:
        pk = create_claim(claim_id.strip(), policy_number.strip(), data, source="upload", claim_type=claim_type,
                          network=None if network in (None, "") else network.lower() == "true", actor=x_officer, fresh=fresh,
                          agent_review=None if agent_review in (None, "") else agent_review.lower() == "true")
    except IntakeError as e:
        raise HTTPException(400, str(e)) from e
    return {"id": pk}


# ---- bulk intake and the development pack ------------------------------------------------------
@router.get("/pack")
def dev_pack(db: Session = Depends(get_db)):
    """The claims shipped for development, with whether each is already in the queue."""
    return imports.pack_listing(db)


@router.get("/pack/status")
def pack_status():
    """Whether the development claim pack is on this server, what is missing and where to put it."""
    return status()


@router.get("/pack/sample.zip")
def sample_zip():
    """A two-claim ZIP in the expected layout, built from the development pack."""
    return Response(imports.sample_zip(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="claimproof-sample-pack.zip"'})


@router.post("/import-zip")
async def import_zip(file: UploadFile, fresh: bool = Form(False), x_officer: str = Depends(actor)):
    """Bulk intake from a ZIP sent in the request (local disk storage, or any ZIP that fits the host's request limit)."""
    data = await file.read(imports.ZIP_MAX_BYTES + 1)
    return imports.import_zip(data, fresh, x_officer, file.filename or "upload.zip")


@router.post("/import-zip/upload-url")
def import_zip_upload_url():
    """How the browser should send a ZIP: a signed URL straight to the bucket, or in the request."""
    return imports.upload_target()


class ZipObjectIn(BaseModel):
    object: str
    fresh: bool = False


@router.post("/import-zip/from-storage")
def import_zip_from_storage(body: ZipObjectIn, x_officer: str = Depends(actor)):
    """Import a ZIP the browser uploaded to the bucket with the signed URL, then delete the upload."""
    return imports.import_from_storage(body.object, body.fresh, x_officer)


class ImportPack(BaseModel):
    limit: int = 60
    claim_ids: list[str] | None = None
    fresh: bool = False


@router.post("/import-pack")
def import_pack(body: ImportPack, db: Session = Depends(get_db), x_officer: str = Depends(actor)):
    """Load claims from the development pack, in claim order."""
    return {"created": imports.import_pack(db, limit=body.limit, claim_ids=body.claim_ids, fresh=body.fresh, actor=x_officer)}


# ---- one claim ---------------------------------------------------------------------------------
class Rerun(BaseModel):
    ids: list[str]
    fresh: bool = False
    from_step: str = "read"


@router.post("/rerun")
def rerun_claims(body: Rerun, db: Session = Depends(get_db), x_officer: str = Depends(actor)):
    """Process claims again from a step (default: re-read the documents)."""
    return svc.rerun(db, body.ids, body.from_step, body.fresh, x_officer)


@router.get("/{pk}")
def get_claim(pk: str, db: Session = Depends(get_db), x_officer: str = Depends(actor)):
    return svc.claim_detail(db, pk, x_officer)


@router.get("/{pk}/progress")
def progress(pk: str, db: Session = Depends(get_db)):
    return svc.progress(db, pk)


@router.get("/pages/{page_id}/image")
def page_image(page_id: str, db: Session = Depends(get_db)):
    return Response(svc.page_image(db, page_id), media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@router.get("/files/{file_id}/original")
def original(file_id: str, db: Session = Depends(get_db)):
    data, mime, filename = svc.original_file(db, file_id)
    return Response(data, media_type=mime, headers={"Content-Disposition": f'inline; filename="{filename}"'})


class Review(BaseModel):
    action: str                         # approve | override | query | reject
    decision: str | None = None         # for override
    payable_amount: float | None = None
    reason: str | None = None           # the officer's message: required for every action, sent to Starr as the remarks
    reason_code: str | None = None
    push_to_core: bool = True


@router.post("/{pk}/review")
def review(pk: str, body: Review, db: Session = Depends(get_db), x_officer: str = Depends(actor)):
    version = record_decision(db, pk, DecisionIn(action=body.action, reason=body.reason or "", decision=body.decision,
                                                 payable_amount=body.payable_amount, reason_code=body.reason_code,
                                                 push_to_core=body.push_to_core), x_officer)
    return {"ok": True, "version": version}


class NetworkIn(BaseModel):
    network: bool


@router.put("/{pk}/network")
def set_network(pk: str, body: NetworkIn, db: Session = Depends(get_db), x_officer: str = Depends(actor)):
    """Set whether the hospital is in Starr's network when it is not known (M7), then price the claim again."""
    svc.set_network(db, pk, body.network, x_officer)
    return {"ok": True}


@router.post("/{pk}/agent-review")
def agent_review(pk: str, db: Session = Depends(get_db), x_officer: str = Depends(actor)):
    """Run the optional AI agent review: a second, independent assessment shown beside the pipeline's."""
    return svc.request_agent_review(db, pk, x_officer)


@router.post("/{pk}/retry")
def retry(pk: str, from_step: str | None = None, fresh: bool = False, db: Session = Depends(get_db), x_officer: str = Depends(actor)):
    svc.retry(db, pk, from_step, fresh, x_officer)
    return {"ok": True}


@router.get("/{pk}/audit")
def claim_audit(pk: str, db: Session = Depends(get_db)):
    return svc.audit_trail(db, pk)


class DeleteClaims(BaseModel):
    ids: list[str]


@router.post("/delete")
def delete_claims(body: DeleteClaims, db: Session = Depends(get_db), x_officer: str = Depends(actor)):
    """Delete claims with their files and records. The audit trail and model-usage rows are kept on purpose."""
    return svc.delete_claims(db, body.ids, x_officer)
