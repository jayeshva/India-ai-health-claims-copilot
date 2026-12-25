"""Settings → Storage: the one place every stored file goes (admin only, via the access list default)."""
from __future__ import annotations

import importlib.util

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from ..config import get_settings
from ..core import audit, storage
from ..db import session
from ..models import File, Page, PolicyDocument
from ..rules import packs
from .ai import admin

router = APIRouter(prefix="/api/storage", tags=["storage"])


class StorageIn(BaseModel):
    backend: str
    bucket: str = ""
    folder: str = ""


def _gcs_available() -> bool:
    try:
        return importlib.util.find_spec("google.cloud.storage") is not None
    except ModuleNotFoundError:
        return False


def _split(col):
    """Rows by where they are stored: [local, cloud]."""
    with session() as s:
        total = s.execute(select(func.count()).select_from(col.class_)).scalar() or 0
        gcs = s.execute(select(func.count()).where(col.like("gs://%"))).scalar() or 0
    return {"local": total - gcs, "cloud": gcs}


def _contents() -> list[dict]:
    s = get_settings()
    rules = list((s.config_dir / "claim_packs").glob("*/*.yaml"))
    reports = list(s.reports_dir.glob("*.*")) if s.reports_dir.is_dir() else []
    with session() as db:
        pol_total = db.execute(select(func.count(PolicyDocument.id))).scalar() or 0
        pol_gcs = db.execute(select(func.count(PolicyDocument.id)).where(PolicyDocument.storage_backend == "gcs")).scalar() or 0
    return [
        {"id": "originals", "label": "Claim files", "path": "originals/", "how": "stored", **_split(File.storage_key),
         "note": "Every uploaded or imported claim document."},
        {"id": "pages", "label": "Page images", "path": "pages/", "how": "stored", **_split(Page.image_key),
         "note": "Pages rendered from claim files, shown in the workbench."},
        {"id": "policies", "label": "Policy documents", "path": "policies/", "how": "stored",
         "local": pol_total - pol_gcs, "cloud": pol_gcs, "note": "Policy wording PDFs the rules are compiled from."},
        {"id": "rules", "label": "Rule versions", "path": "rules/claim_packs/", "how": "mirrored", "count": len(rules),
         "note": "The rules engine reads its local copy; with Cloud Storage the bucket holds the shared copy every server syncs from."},
        {"id": "reports", "label": "Evaluation reports", "path": "evals/reports/", "how": "mirrored", "count": len(reports),
         "note": "JSON and Markdown report for each run."},
    ]


LOCAL_ONLY = [
    {"label": "Development claim pack", "path": "data/pack", "note": "Read-only input shipped with the app; imported claims are copied into storage."},
    {"label": "Credentials encryption key", "path": "storage/credentials.key", "note": "A secret: kept off the bucket. Set CREDENTIALS_KEY when deployed."},
    {"label": "Application database", "path": "PostgreSQL", "note": "Claims, decisions, users, settings and the audit trail."},
]


@router.get("")
def get_storage():
    return {**storage.config(), "gcs_available": _gcs_available(), "contents": _contents(), "local_only": LOCAL_ONLY}


@router.put("")
def put_storage(body: StorageIn, who: str = Depends(admin)):
    before = storage.config()
    try:
        cfg = storage.save(body.backend, body.bucket, body.folder)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    synced = sync_mirrors() if cfg["backend"] == "gcs" else None
    audit.log("storage_changed", actor=who, detail={"from": {"backend": before["backend"], "bucket": before["bucket"] or None},
                                                     "to": {"backend": cfg["backend"], "bucket": cfg["bucket"] or None,
                                                            "folder": cfg["folder"] or None}, "synced": synced})
    return {**get_storage(), "synced": synced}


@router.post("/test")
def test_storage(body: StorageIn):
    try:
        return storage.probe(body.backend, body.bucket, body.folder)
    except Exception as e:
        name, text = type(e).__name__, str(e)
        if name == "NotFound" or "does not exist" in text:
            msg = f"Bucket “{body.bucket}” does not exist (or is in another project). Create it, or check the name."
        elif name == "Forbidden" or "403" in text:
            msg = f"The server's Google account has no access to “{body.bucket}”. Grant it Storage Object Admin on the bucket."
        elif "DefaultCredentialsError" in name or "credentials" in text.lower():
            msg = "No Google credentials on this server. Run `gcloud auth application-default login` locally, or use a service account."
        else:
            msg = f"{name}: {text}"[:300]
        return {"ok": False, "error": msg, "backend": body.backend}


def sync_mirrors() -> dict:
    s = get_settings()
    out = {"rules": storage.sync_folder("rules/claim_packs", s.config_dir / "claim_packs", "*/*.yaml"),
           "reports": storage.sync_folder("evals/reports", s.reports_dir, "*.*")}
    out["rules"]["moved_to_plan_layout"] = packs.migrate_layout(s.config_dir / "claim_packs")
    packs.reload()
    return out


@router.post("/sync")
def sync(who: str = Depends(admin)):
    out = sync_mirrors()
    audit.log("storage_synced", actor=who, detail=out)
    return out
