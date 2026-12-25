"""One storage setting for every file: locators keep old files readable after a switch; rules and reports mirror."""
import pytest
from _auth import login_admin
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.config import get_settings
from app.core import storage
from app.evals import datasets
from app.main import app

BUCKETS: dict[str, dict[str, bytes]] = {}


class FakeGCS(storage.GCSStore):
    """Cloud Storage stand-in kept in memory (no network, no credentials)."""
    backend = "gcs"

    def __init__(self, bucket: str, folder: str = ""):
        self.name, self.folder = bucket, folder.strip("/")
        self.objs = BUCKETS.setdefault(bucket, {})

    def put(self, key, data):
        self.objs[self._k(key)] = data
        return self.locator(key)

    def get(self, key):
        return self.objs[self._k(key)]

    def exists(self, key):
        return self._k(key) in self.objs

    def delete(self, key):
        self.objs.pop(self._k(key), None)

    def list(self, prefix):
        root = self._k(prefix.rstrip("/")) + "/"
        cut = len(self.folder) + 1 if self.folder else 0
        return [k[cut:] for k in self.objs if k.startswith(root)]

    def delete_prefix(self, prefix):
        root = self._k(prefix.rstrip("/")) + "/"
        for k in [k for k in self.objs if k.startswith(root)]:
            del self.objs[k]


def test_switch_backend_keeps_old_files(monkeypatch):
    monkeypatch.setattr(storage, "GCSStore", FakeGCS)
    with TestClient(app) as c:
        assert login_admin(c).status_code == 200
        r = c.get("/api/storage")
        assert r.status_code == 200 and r.json()["backend"] == "local"
        assert {x["id"] for x in r.json()["contents"]} == {"originals", "pages", "policies", "rules", "reports"}

        old = storage.put("originals/T1/a.txt", b"on disk")
        assert old == "originals/T1/a.txt"                       # local locator is the plain key

        assert c.put("/api/storage", json={"backend": "gcs", "bucket": "", "folder": ""}).status_code == 400
        r = c.put("/api/storage", json={"backend": "gcs", "bucket": "cp-test", "folder": "prod"})
        assert r.status_code == 200 and r.json()["backend"] == "gcs"
        assert r.json()["synced"]["rules"]["up"] > 0              # rule versions copied to the bucket
        assert any(k.startswith("prod/rules/claim_packs/") for k in BUCKETS["cp-test"])

        new = storage.put("originals/T1/b.txt", b"in bucket")
        assert new == "gs://cp-test/prod/originals/T1/b.txt"
        assert storage.get(old) == b"on disk" and storage.get(new) == b"in bucket"   # both still readable

        storage.delete_prefix("originals/T1", [old, new])
        assert not any("originals/T1" in k for k in BUCKETS["cp-test"])
        assert not (storage.get_settings().storage_dir / old).exists()

        storage.mirror_put("evals/reports/x.json", b"{}")
        assert BUCKETS["cp-test"]["prod/evals/reports/x.json"] == b"{}"

        assert c.post("/api/storage/test", json={"backend": "gcs", "bucket": "cp-test"}).json()["ok"] is True
        assert c.put("/api/storage", json={"backend": "local"}).json()["backend"] == "local"
        assert storage.store().backend == "local"


def test_deployed_refuses_local(monkeypatch):
    monkeypatch.setattr(storage, "GCSStore", FakeGCS)
    monkeypatch.setattr(storage.get_settings(), "app_env", "production")
    monkeypatch.setenv("CREDENTIALS_KEY", Fernet.generate_key().decode())   # a deployed server refuses to start without it
    with TestClient(app) as c:
        assert login_admin(c).status_code == 200
        assert c.get("/api/storage").json()["deployed"] is True
        r = c.put("/api/storage", json={"backend": "local"})
        assert r.status_code == 400 and "deployed" in r.json()["detail"]
        assert c.put("/api/storage", json={"backend": "gcs", "bucket": "cp-prod"}).status_code == 200
    monkeypatch.setattr(storage.get_settings(), "app_env", "local")
    storage.save("local")


def test_pack_status_says_where_to_put_it(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "dataset_dir", tmp_path / "pack")
    st = datasets.pack_status()
    assert st["present"] is False and st["where"].startswith("data/pack/") and not any(p["present"] for p in st["parts"])
    with pytest.raises(FileNotFoundError, match="claim pack"):
        datasets.load("gold-20")
    (tmp_path / "pack" / "claims").mkdir(parents=True)
    (tmp_path / "pack" / "policies").mkdir()
    (tmp_path / "pack" / "gold_set_20.json").write_text("[]")
    (tmp_path / "pack" / "claims_index.json").write_text('[{"claim_id": "CLM001", "policy_number": "P1", "files": []}]')
    st = datasets.pack_status()
    assert st["present"] is True and st["claims"] == 1
    monkeypatch.setattr(get_settings(), "app_env", "production")
    monkeypatch.setenv("PACK_SOURCE", "gs://proj-claimproof-pack")
    assert datasets.pack_status()["where"] == "gs://proj-claimproof-pack"
