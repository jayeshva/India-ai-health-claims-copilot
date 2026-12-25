"""Bulk intake: a ZIP of claims (sent in the request or uploaded straight to the bucket) and the development claim
pack. Every claim goes through intake.create_claim like a single upload."""
from __future__ import annotations

import io
import json
import logging
import re
import uuid
import zipfile
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..core import audit, storage
from ..db import now, session
from ..models import Claim
from ..services.errors import BadRequest, NotFound, TooLarge
from .intake import IntakeError, create_claim

log = logging.getLogger("imports")

ZIP_MAX_BYTES = 300 * 1024 * 1024           # compressed upload
ZIP_MAX_UNPACKED = 1024 * 1024 * 1024       # sum of member sizes
ZIP_MAX_CLAIMS = 500
ZIP_MAX_FILES_PER_CLAIM = 40
UPLOADS = "uploads"                         # bucket folder for ZIPs the browser sends straight to Cloud Storage
ZIP_STRUCTURE = {
    "index": "claims_index.json",
    "layout": ["claims_index.json", "claims/<CLAIM_ID>/<file>.pdf | .jpg | .png | .tif | .webp"],
    "fields": {"claim_id": "required, e.g. CLM101", "policy_number": "required, e.g. STH2402405",
               "files": "required, file names inside claims/<CLAIM_ID>/ in reading order",
               "claim_type": "optional, default hospitalisation", "network": "optional, true | false"},
    "example": [{"claim_id": "CLM101", "policy_number": "STH2402405", "files": ["discharge.pdf", "bill.pdf", "IMG_0042.jpg"],
                 "claim_type": "hospitalisation", "network": True}],
}


def _network(v) -> bool | None:
    return None if v is None else str(v).lower() == "true"


# ---- ZIP -------------------------------------------------------------------------------------
def upload_target() -> dict:
    """How the browser should send a ZIP. With Cloud Storage: a signed URL to PUT it straight into the bucket (Cloud
    Run limits a request to 32 MiB; a bulk ZIP can be 300 MB). With local disk: in the request."""
    st = storage.store()
    if st.backend != "gcs":
        return {"mode": "direct"}
    key = f"{UPLOADS}/{uuid.uuid4().hex}.zip"
    try:
        return {"mode": "signed", "url": st.signed_put_url(key, "application/zip"), "object": key,
                "content_type": "application/zip", "max_bytes": ZIP_MAX_BYTES}
    except Exception as e:                   # cannot sign (missing IAM role): fall back to the request upload
        log.warning("could not sign an upload URL, falling back to a direct upload: %s", e)
        return {"mode": "direct", "note": "signed upload unavailable"}


def import_from_storage(obj: str, fresh: bool, actor: str) -> dict:
    """Import a ZIP the browser uploaded with the signed URL, then delete the upload."""
    if not re.fullmatch(rf"{UPLOADS}/[0-9a-f]{{32}}\.zip", obj):
        raise BadRequest("Unknown upload")
    st = storage.store()
    if st.backend != "gcs" or not st.exists(obj):
        raise NotFound("The uploaded ZIP was not found. Upload it again.")
    try:
        return import_zip(st.get(obj), fresh, actor, "uploaded to storage")
    finally:
        try:
            st.delete(obj)
        except Exception:
            pass


def import_zip(data: bytes, fresh: bool, actor: str, filename: str) -> dict:
    """claims_index.json plus claims/<CLAIM_ID>/<files>. Members are read in memory, never extracted to disk; paths
    are matched by name only. Claims whose claim_id is already in the queue are skipped."""
    if len(data) > ZIP_MAX_BYTES:
        raise TooLarge(f"ZIP is larger than {ZIP_MAX_BYTES // (1024 * 1024)} MB")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise BadRequest("Not a valid ZIP file") from None
    members = [m for m in z.infolist() if not m.is_dir() and not m.filename.startswith("__MACOSX/") and "/._" not in m.filename]
    if sum(m.file_size for m in members) > ZIP_MAX_UNPACKED:
        raise BadRequest("ZIP unpacks to more than 1 GB")
    names = {m.filename: m for m in members}
    idx_name = min((n for n in names if n.rsplit("/", 1)[-1] == "claims_index.json"), key=len, default=None)
    if not idx_name:
        raise BadRequest("claims_index.json not found in the ZIP")
    root = idx_name[: -len("claims_index.json")]        # allows one wrapping folder
    try:
        index = json.loads(z.read(names[idx_name]))
        assert isinstance(index, list)
    except Exception:
        raise BadRequest("claims_index.json must be a JSON list of claims") from None
    if len(index) > ZIP_MAX_CLAIMS:
        raise BadRequest(f"At most {ZIP_MAX_CLAIMS} claims per ZIP")

    with session() as s:
        have = set(s.execute(select(Claim.claim_id).where(Claim.source != "eval_run")).scalars())
    created, skipped = [], []
    for i, c in enumerate(index):
        c = c or {}
        cid = str(c.get("claim_id") or "").strip()
        pol = str(c.get("policy_number") or "").strip()
        files = c.get("files") or []
        why = None
        if not cid or not pol or not isinstance(files, list) or not files:
            why = "needs claim_id, policy_number and files"
        elif cid in have:
            why = "already in the queue"
        elif len(files) > ZIP_MAX_FILES_PER_CLAIM:
            why = f"more than {ZIP_MAX_FILES_PER_CLAIM} files"
        if why:
            skipped.append({"claim_id": cid or f"row {i + 1}", "reason": why})
            continue
        got, missing = [], []
        for f in map(str, files):
            m = None if ".." in f or f.startswith("/") else (names.get(f"{root}claims/{cid}/{f}") or names.get(f"{root}{cid}/{f}"))
            if m is None:
                missing.append(f)
            else:
                got.append((f.rsplit("/", 1)[-1], z.read(m), None))
        if missing:
            skipped.append({"claim_id": cid, "reason": "missing file(s): " + ", ".join(missing[:5])})
            continue
        try:
            pk = create_claim(cid, pol, got, source="upload", claim_type=c.get("claim_type") or "hospitalisation",
                              network=_network(c.get("network")), actor=actor, fresh=fresh)
        except IntakeError as e:
            skipped.append({"claim_id": cid, "reason": str(e)})
            continue
        have.add(cid)
        created.append({"claim_id": cid, "id": pk})
    audit.log("bulk_import", actor=actor, detail={"file": filename, "created": len(created), "skipped": len(skipped), "fresh": fresh})
    return {"created": created, "skipped": skipped}


# ---- development claim pack --------------------------------------------------------------------
def _index() -> list[dict] | None:
    path = get_settings().dataset_dir / "claims_index.json"
    return json.loads(path.read_text()) if path.exists() else None


def pack_listing(db: Session) -> dict:
    """The claims in the development pack, with whether each is already in the queue."""
    index = _index()
    if index is None:
        return {"available": False, "claims": [], "structure": ZIP_STRUCTURE}
    have = {c.claim_id: c for c in db.execute(select(Claim).where(Claim.source == "dataset")).scalars()}
    rows = []
    for c in index:
        q = have.get(c["claim_id"])
        rows.append({"claim_id": c["claim_id"], "policy_number": c["policy_number"], "files": c["files"],
                     "in_queue": q and {"id": q.id, "status": q.status, "recommendation": q.recommendation}})
    return {"available": True, "claims": rows, "structure": ZIP_STRUCTURE}


def sample_zip() -> bytes:
    """A two-claim ZIP in the expected layout, built from the development pack."""
    root = get_settings().dataset_dir
    index = (_index() or [])[:2]
    if not index:
        raise NotFound("The claim pack is not on this server")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("claims_index.json", json.dumps([{**c, "claim_id": c["claim_id"].replace("CLM", "SMP")} for c in index], indent=2))
        for c in index:
            for f in c["files"]:
                z.write(root / "claims" / c["claim_id"] / f, f"claims/{c['claim_id'].replace('CLM', 'SMP')}/{f}")
    return buf.getvalue()


def import_pack(db: Session, *, limit: int, claim_ids: list[str] | None, fresh: bool, actor: str) -> int:
    """Load claims from the pack in claim order (the order also decides which of two duplicate bills is the original)."""
    index = _index()
    if index is None:
        raise NotFound("The claim pack is not on this server")
    root = get_settings().dataset_dir
    have = set(db.execute(select(Claim.claim_id).where(Claim.source == "dataset")).scalars())
    base = now()
    created = 0
    for i, c in enumerate(index[:limit]):
        if c["claim_id"] in have or (claim_ids and c["claim_id"] not in claim_ids):
            continue
        folder = root / "claims" / c["claim_id"]
        files = [(f, (folder / f).read_bytes(), None) for f in c["files"]]
        create_claim(c["claim_id"], c["policy_number"], files, source="dataset", actor=actor,
                     network=_network(c.get("network")),     # the pack carries no network flag; honoured if one does
                     received_at=base - timedelta(seconds=len(index) - i), fresh=fresh)
        created += 1
    return created
