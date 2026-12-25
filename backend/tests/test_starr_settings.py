"""Settings → Starr core: saved values drive the client and the hooks; the password is encrypted and never returned."""
import functools

import httpx
from _auth import login_admin
from fastapi.testclient import TestClient

from app.api import starr as starr_api
from app.connectors import starr_config
from app.connectors.starr_soap import StarrSoap, core
from app.core import settings_store
from app.main import app

OK = ('<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>'
      '<LoginResponse xmlns="http://starrhealth.example/core/v1"><SessionToken>tok-123</SessionToken></LoginResponse>'
      '</soap:Body></soap:Envelope>')


def test_starr_settings(monkeypatch):
    seen = []

    def handler(req: httpx.Request):
        seen.append((str(req.url), req.content.decode()))
        return httpx.Response(200, text=OK, headers={"content-type": "text/xml"})

    monkeypatch.setattr(starr_api, "StarrSoap", functools.partial(StarrSoap, transport=httpx.MockTransport(handler)))
    with TestClient(app) as c:
        assert login_admin(c).status_code == 200
        r = c.get("/api/starr").json()
        assert r["config"]["password_source"] == "environment" and "password" not in r["config"]

        assert c.put("/api/starr", json={"url": "ftp://x"}).status_code == 400
        assert c.put("/api/starr", json={"sweep_minutes": 0}).status_code == 400
        r = c.put("/api/starr", json={"url": "https://core.test/soap", "username": "u1", "password": "s3cret-pass",
                                      "sending": False, "eval_hook": True, "public_base_url": "https://cp.test"}).json()
        assert r["config"]["password_source"] == "saved" and "s3cret" not in str(r)
        assert "s3cret" not in str(settings_store.get(starr_config.KEY))          # encrypted at rest
        assert r["hooks"]["submit_url"] == "https://cp.test/api/eval/claims"
        assert core().url == "https://core.test/soap" and core().password == "s3cret-pass"   # client rebuilt
        assert starr_config.sweep_due() is False                                  # sending paused: no sweep

        t = c.post("/api/starr/test", json={}).json()
        assert t["ok"] is True and seen[-1][0] == "https://core.test/soap"
        assert "s3cret-pass" in seen[-1][1] and "s3cret-pass" not in str(t)      # sent, but masked in the log

        assert c.delete("/api/starr/password").json()["config"]["password_source"] == "environment"
        settings_store.put(starr_config.KEY, {})
        starr_config.reset()
