"""One storage setting for every file the application keeps: local disk (default) or a Cloud Storage bucket.

Chosen by the admin in Settings → Storage (saved in the database); the env (STORAGE_BACKEND / GCS_BUCKET) is only the
default before anything is saved. What goes through it:
  originals/{claim}/...     uploaded claim files
  pages/{claim}/...         page images rendered from them
  policies/{plan}/v{n}/...  policy wording PDFs
  rules/claim_packs/<plan>/<version>.yaml  rule versions (mirrored: the rules engine reads its local copy, the bucket is the shared one)
  evals/reports/...         evaluation reports (mirrored the same way)

Every stored file keeps a locator: a plain key for local disk, `gs://bucket/key` for Cloud Storage. Reads follow the
locator, not the current setting, so switching the backend later never orphans a file that is already stored.
"""
from __future__ import annotations

import logging
import shutil
import time
from datetime import timedelta
from pathlib import Path

import google.auth
from google.auth.transport.requests import Request

try:                                   # optional: pip install 'claimproof[gcs]'
    from google.cloud import storage as gcs
except ImportError:
    gcs = None

from ..config import get_settings
from . import settings_store

log = logging.getLogger("claimproof.storage")
KEY = "storage"
LEGACY_KEY = "policy_storage"          # the old policy-only setting; read once as the fallback


class LocalStore:
    backend = "local"

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def locator(self, key: str) -> str:
        return key

    def put(self, key: str, data: bytes) -> str:
        p = self.root / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return key

    def get(self, key: str) -> bytes:
        return (self.root / key).read_bytes()

    def exists(self, key: str) -> bool:
        return (self.root / key).exists()

    def delete(self, key: str) -> None:
        (self.root / key).unlink(missing_ok=True)

    def list(self, prefix: str) -> list[str]:
        base = self.root / prefix
        return [str(p.relative_to(self.root)) for p in base.rglob("*") if p.is_file()] if base.is_dir() else []

    def delete_prefix(self, prefix: str) -> None:
        p = (self.root / prefix).resolve()
        if self.root.resolve() in p.parents and p.is_dir():
            shutil.rmtree(p, ignore_errors=True)


class GCSStore:
    backend = "gcs"

    def __init__(self, bucket: str, folder: str = ""):
        if gcs is None:
            raise RuntimeError("Cloud Storage needs the google-cloud-storage package (pip install 'claimproof[gcs]')")
        self.name = bucket
        self.folder = folder.strip("/")
        self.bucket = gcs.Client().bucket(bucket)

    def _k(self, key: str) -> str:
        return f"{self.folder}/{key}" if self.folder else key

    def locator(self, key: str) -> str:
        return f"gs://{self.name}/{self._k(key)}"

    def put(self, key: str, data: bytes) -> str:
        self.bucket.blob(self._k(key)).upload_from_string(data)
        return self.locator(key)

    def get(self, key: str) -> bytes:
        return self.bucket.blob(self._k(key)).download_as_bytes()

    def exists(self, key: str) -> bool:
        return self.bucket.blob(self._k(key)).exists()

    def delete(self, key: str) -> None:
        b = self.bucket.blob(self._k(key))
        if b.exists():
            b.delete()

    def list(self, prefix: str) -> list[str]:
        root = self._k(prefix.rstrip("/")) + "/"
        cut = len(self.folder) + 1 if self.folder else 0
        return [b.name[cut:] for b in self.bucket.list_blobs(prefix=root)]

    def delete_prefix(self, prefix: str) -> None:
        for b in self.bucket.list_blobs(prefix=self._k(prefix.rstrip("/")) + "/"):
            b.delete()

    def signed_put_url(self, key: str, content_type: str, minutes: int = 15) -> str:
        """A short-lived URL the browser can PUT one file to, straight into the bucket (no size limit from the
        API's host). With a service-account key it signs locally; on Cloud Run (no key file) it signs through the
        IAM API, which needs roles/iam.serviceAccountTokenCreator on the service account itself."""
        blob = self.bucket.blob(self._k(key))
        kw = {"version": "v4", "method": "PUT", "content_type": content_type, "expiration": timedelta(minutes=minutes)}
        creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        if not hasattr(creds, "sign_bytes"):           # metadata-server credentials: sign with IAM signBlob
            creds.refresh(Request())
            kw.update(service_account_email=creds.service_account_email, access_token=creds.token)
        return blob.generate_signed_url(**kw)


# ---- the setting ---------------------------------------------------------------------------------
def config() -> dict:
    s = get_settings()
    saved = settings_store.get(KEY) or {}
    legacy = {} if saved else (settings_store.get(LEGACY_KEY) or {})
    src = saved or legacy
    return {
        "backend": src.get("backend") or s.storage_backend or "local",
        "bucket": src.get("bucket") or s.gcs_bucket or "",
        "folder": (src.get("folder") or "").strip("/"),
        "local_dir": str(s.storage_dir),
        "saved": bool(saved),
        "deployed": s.deployed,
    }


def save(backend: str, bucket: str = "", folder: str = "") -> dict:
    if backend not in ("local", "gcs"):
        raise ValueError("backend must be local or gcs")
    if backend == "local" and get_settings().deployed:
        raise ValueError("Local disk is turned off on a deployed server: files there are lost when the server is "
                         "replaced and are not shared between servers. Choose a Cloud Storage bucket.")
    if backend == "gcs" and not bucket.strip():
        raise ValueError("a bucket name is needed for Cloud Storage")
    settings_store.put(KEY, {"backend": backend, "bucket": bucket.strip() if backend == "gcs" else "",
                             "folder": folder.strip().strip("/") if backend == "gcs" else ""})
    reset()
    return config()


_cache: tuple[float, tuple, object] | None = None
TTL_S = 30          # workers in other processes pick up a changed setting within this time


def reset() -> None:
    global _cache
    _cache = None


def open_store(backend: str, bucket: str | None = None, folder: str = ""):
    if backend == "gcs":
        return GCSStore(bucket or "", folder)
    return LocalStore(get_settings().storage_dir)


def store():
    """The store new files go to, from the saved setting."""
    global _cache
    if _cache and time.time() - _cache[0] < TTL_S:
        return _cache[2]
    try:
        cfg = config()
    except Exception:       # no database yet (tests, first start): the env default
        s = get_settings()
        cfg = {"backend": s.storage_backend, "bucket": s.gcs_bucket, "folder": ""}
    ident = (cfg["backend"], cfg["bucket"], cfg["folder"])
    if _cache and _cache[1] == ident:
        st = _cache[2]
    else:
        st = open_store(*ident)
    _cache = (time.time(), ident, st)
    return st


def is_remote() -> bool:
    return store().backend == "gcs"


# ---- locator-aware helpers: use these instead of store().get for anything already stored -----------
def put(key: str, data: bytes) -> str:
    """Store under the current backend; returns the locator to save on the row."""
    return store().put(key, data)


def _resolve(locator: str):
    if locator.startswith("gs://"):
        bucket, _, key = locator[5:].partition("/")
        return GCSStore(bucket), key
    return LocalStore(get_settings().storage_dir), locator


def get(locator: str) -> bytes:
    st, key = _resolve(locator)
    return st.get(key)


def delete_prefix(prefix: str, locators: list[str] = ()) -> None:
    """Remove a folder wherever its files went: local disk, the current bucket and any bucket a locator names."""
    targets = {("local", "")}
    cur = store()
    if cur.backend == "gcs":
        targets.add(("gcs", f"{cur.name}|{cur.folder}"))
    for loc in locators:
        if loc and loc.startswith("gs://"):
            bucket, _, key = loc[5:].partition("/")
            folder = key[: key.find(prefix)].strip("/") if prefix in key else ""
            targets.add(("gcs", f"{bucket}|{folder}"))
    for backend, ref in targets:
        try:
            if backend == "local":
                LocalStore(get_settings().storage_dir).delete_prefix(prefix)
            else:
                b, _, f = ref.partition("|")
                GCSStore(b, f).delete_prefix(prefix)
        except Exception as e:     # clean-up must not undo a committed delete
            log.warning("could not delete %s on %s: %s", prefix, backend, e)


# ---- mirrored folders (rules, eval reports): the local copy is what the code reads -------------------
def mirror_put(key: str, data: bytes) -> None:
    """Copy a locally written file to the bucket when Cloud Storage is the backend. Never fatal."""
    try:
        st = store()
        if st.backend == "gcs":
            st.put(key, data)
    except Exception as e:
        log.warning("could not copy %s to Cloud Storage: %s", key, e)


def mirror_delete(key: str) -> None:
    try:
        st = store()
        if st.backend == "gcs":
            st.delete(key)
    except Exception as e:
        log.warning("could not delete %s from Cloud Storage: %s", key, e)


def sync_folder(prefix: str, local_root: Path, pattern: str = "**/*") -> dict:
    """Two-way fill between a local folder and `prefix/` in the bucket: files missing on one side are copied from
    the other; a file on both sides with different content takes the bucket's copy (the shared one). Only when
    Cloud Storage is the backend; returns counts."""
    out = {"down": 0, "up": 0}
    st = store()
    if st.backend != "gcs":
        return out
    try:
        remote = {k[len(prefix) + 1:]: k for k in st.list(prefix)}
        for rel, k in remote.items():
            p = local_root / rel
            data = st.get(k)
            if not p.exists() or p.read_bytes() != data:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
                out["down"] += 1
        for p in local_root.glob(pattern):
            rel = str(p.relative_to(local_root))
            if p.is_file() and rel not in remote:
                st.put(f"{prefix}/{rel}", p.read_bytes())
                out["up"] += 1
    except Exception as e:
        log.warning("could not sync %s with Cloud Storage: %s", prefix, e)
        out["error"] = str(e)[:200]
    return out


def probe(backend: str, bucket: str = "", folder: str = "") -> dict:
    """Write, read back and delete a small object to prove the backend works with the current credentials."""
    st = open_store(backend, bucket, folder)
    key = f"_probe/{int(time.time() * 1000)}.txt"
    t0 = time.time()
    st.put(key, b"claimproof storage probe")
    ok = st.get(key) == b"claimproof storage probe"
    st.delete_prefix("_probe")
    return {"ok": ok, "latency_ms": int((time.time() - t0) * 1000), "backend": backend, "bucket": bucket or None}
