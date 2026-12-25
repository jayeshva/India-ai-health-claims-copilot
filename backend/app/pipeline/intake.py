"""Receive a claim: validate files, store originals untouched with SHA-256, queue processing."""
from __future__ import annotations

import hashlib
import ipaddress
import socket
import uuid
from datetime import datetime
from urllib.parse import urlparse

import httpx

from ..agent import settings as agent_settings
from ..connectors.starr_config import effective
from ..core import audit, storage
from ..core.jobs import enqueue, handler
from ..core.facts import norm_claim_type
from ..db import session
from ..documents.render import sniff_mime
from ..models import Claim, File
from .process import init_steps

ALLOWED = {"application/pdf", "image/jpeg", "image/png", "image/tiff", "image/webp"}


class IntakeError(Exception):
    pass


def new_pk() -> str:
    return uuid.uuid4().hex[:16]


def create_claim(claim_id: str, policy_number: str, files: list[tuple[str, bytes, str | None]], *, source: str = "upload",
                 claim_type: str | None = None, network: bool | None = None, profile: str | None = None,
                 pack_version: str | None = None, eval_run_id: str | None = None, received_at: datetime | None = None,
                 enqueue_job: bool = True, actor: str = "system", pk: str | None = None, fresh: bool = False,
                 agent_review: bool | None = None) -> str:
    """agent_review: also run the AI agent review once processed; None = the live default (Settings), off for evaluations.
    claim_type is only a starting value: the documents decide it (inpatient or daycare) when the claim is processed.
    network: given by the sender (test hook, upload); None = unknown, then looked up from the hospital."""
    if not files:
        raise IntakeError("no files")
    with session() as s:
        c = s.get(Claim, pk) if pk else None
        if c is None:
            pk = pk or new_pk()
            c = Claim(id=pk, claim_id=claim_id, policy_number=policy_number, source=source, claim_type=norm_claim_type(claim_type),
                      network=network, network_source="intake" if network is not None else None, profile=profile, pack_version=pack_version, eval_run_id=eval_run_id, status="queued",
                      agent_review=bool(agent_review) if source == "eval_run" else agent_settings.wanted(agent_review))
            if received_at:
                c.received_at = received_at
            s.add(c)
        c.status, c.stage = "queued", None
        for i, (name, data, url) in enumerate(files):
            mime = sniff_mime(data, name)
            if mime not in ALLOWED:
                raise IntakeError(f"{name}: unsupported file type")
            sha = hashlib.sha256(data).hexdigest()
            key = f"originals/{pk}/{i:02d}_{sha[:12]}_{name.replace('/', '_')[-80:]}"
            key = storage.put(key, data)
            c.files.append(File(id=f"{pk}-f{i}", position=i, filename=name, source_url=url, mime=mime, sha256=sha, storage_key=key, size=len(data)))
        s.flush()
        init_steps(s, c)
    audit.log("claim_received", actor=actor, claim_pk=pk, detail={"claim_id": claim_id, "files": len(files), "source": source})
    if enqueue_job:
        enqueue("process_claim", {"claim_pk": pk, **({"fresh": True} if fresh else {})}, max_attempts=3)
    return pk


def _check_host(url: str) -> None:
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise IntakeError(f"bad url {url}")
    for info in socket.getaddrinfo(u.hostname, None):
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise IntakeError(f"blocked address for {u.hostname}")


def download(url: str) -> tuple[str, bytes]:
    """SSRF-guarded download with size limit and retries."""
    _check_host(url)
    limit = int(effective()["max_download_mb"]) * 1024 * 1024
    last = None
    for _ in range(3):
        try:
            with httpx.stream("GET", url, timeout=60, follow_redirects=False) as r:
                if r.status_code in (301, 302, 303, 307, 308):
                    loc = r.headers.get("location", "")
                    _check_host(loc)
                    return download(loc)
                r.raise_for_status()
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > limit:
                        raise IntakeError("file too large")
                name = urlparse(url).path.rsplit("/", 1)[-1] or "file"
                return name, bytes(buf)
        except IntakeError:
            raise
        except Exception as e:
            last = e
    raise IntakeError(f"download failed {url}: {last}")


# ---- claims sent by URL (the evaluation hook) ----------------------------------------------------
def queue_from_urls(claim_id: str, policy_number: str, files: list[str], *, network: bool | None = None,
                    claim_type: str | None = None, fresh: bool = False) -> str:
    """Record the claim at once and download its files in a queued job, so a restart never loses a submitted claim."""
    if not files:
        raise IntakeError("files required")
    pk = new_pk()
    with session() as s:
        s.add(Claim(id=pk, claim_id=claim_id, policy_number=policy_number, source="eval_hook", network=network,
                    network_source="intake" if network is not None else None,
                    claim_type=norm_claim_type(claim_type), status="queued", stage="download",
                    # the row exists before the files arrive, so create_claim will not set this: follow the
                    # "Run it on every new claim" setting here. The review is its own job after the result is
                    # ready, so the hook's answer never waits for it and never changes because of it.
                    agent_review=agent_settings.wanted(None)))
    enqueue("eval_ingest", {"pk": pk, "body": {"claim_id": claim_id, "policy_number": policy_number, "files": files,
                                               "network": network, "claim_type": claim_type, "fresh": fresh}}, max_attempts=1)
    return pk


@handler("eval_ingest")
def eval_ingest(payload: dict):
    pk, b = payload["pk"], payload["body"]
    try:
        files = [(*download(u), u) for u in b["files"]]
        create_claim(b["claim_id"], b["policy_number"], files, source="eval_hook", network=b.get("network"),
                     claim_type=b.get("claim_type"), pk=pk, fresh=bool(b.get("fresh")))
    except Exception as e:
        with session() as s:
            c = s.get(Claim, pk)
            c.status, c.error = "failed", f"download/intake: {e}"


HOOK_STATUS = {"queued": "queued", "processing": "processing", "ready": "ready", "decided": "ready", "failed": "failed"}


def hook_status(pk: str) -> dict | None:
    """The evaluation hook's status document (contract: status, and result once ready). None if unknown."""
    with session() as s:
        c = s.get(Claim, pk)
        if not c:
            return None
        st = HOOK_STATUS.get(c.status, "processing")
        out = {"status": st}
        if st == "ready":
            out["result"] = c.result
        if st == "failed":
            out["error"] = c.error
        return out
