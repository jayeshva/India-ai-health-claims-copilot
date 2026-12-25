"""Starr core SOAP 1.1 adapter.
- Sessions: proactive re-login before 25 calls / 5 minutes; on SESSION_EXPIRED log in and retry.
- Retries: SYSTEM_BUSY and timeouts back off exponentially with jitter, same RequestId every time.
- Idempotency: RequestId = hash(claim_id, decision_version); the core returns the first result for a repeat.
"""
from __future__ import annotations

import logging
import random
import re
import threading
import time
from datetime import date
from decimal import Decimal
from xml.dom import minidom
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import httpx

from ..core import trace
from ..core.facts import PolicyRecord
from .base import CONNECTORS, CoreError
from .starr_config import effective

log = logging.getLogger("soap")
NS = "http://starrhealth.example/core/v1"
SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
PLAN_MAP = {"SMART": "smart", "FAMILY": "family", "SENIOR": "senior"}


def _envelope(op: str, fields: dict) -> str:
    body = "".join(f"<c:{k}>{escape(str(v))}</c:{k}>" for k, v in fields.items() if v is not None)
    return (f'<?xml version="1.0" encoding="UTF-8"?><soap:Envelope xmlns:soap="{SOAP_NS}" xmlns:c="{NS}">'
            f"<soap:Body><c:{op}>{body}</c:{op}></soap:Body></soap:Envelope>")


def _parse(xml: str) -> dict:
    root = ET.fromstring(xml)
    fault = root.find(f".//{{{SOAP_NS}}}Fault")
    if fault is not None:
        code_el = fault.find(f".//{{{NS}}}ErrorCode")
        code = code_el.text if code_el is not None else "FAULT"
        msg = (fault.findtext("faultstring") or "").strip()
        raise CoreError(code, msg, retryable=code in ("SYSTEM_BUSY", "SESSION_EXPIRED"))
    out = {}
    for el in root.iter():
        if el.tag.startswith(f"{{{NS}}}") and len(el) == 0:
            out[el.tag.split("}")[1]] = (el.text or "").strip()
    return out


MAX_BODY = 20000
_SECRETS = re.compile(r"(<(?:[\w.-]+:)?(Password|SessionToken)(?:\s[^>]*)?>)(.*?)(</(?:[\w.-]+:)?\2>)", re.S)


def _mask(xml: str) -> str:
    """Never write a password or a usable session token to the log: keep the first 6 characters of a token."""
    def sub(m):
        name, val = m.group(2), m.group(3)
        return m.group(1) + ("••••••" if name == "Password" else (val[:6] + "…" if val else "")) + m.group(4)
    return _SECRETS.sub(sub, xml)


def _pretty(xml: str) -> str:
    try:
        out = minidom.parseString(xml.encode()).toprettyxml(indent="  ")
        out = "\n".join(line for line in out.splitlines() if line.strip())
    except Exception:
        out = xml
    return out if len(out) <= MAX_BODY else out[:MAX_BODY] + f"\n… ({len(out) - MAX_BODY:,} more characters)"


@CONNECTORS.register("starr_soap")
class StarrSoap:
    def __init__(self, url: str | None = None, username: str | None = None, password: str | None = None,
                 max_calls: int | None = None, max_seconds: int | None = None, max_attempts: int | None = None,
                 timeout_s: float | None = None, transport: httpx.BaseTransport | None = None):
        cfg = effective()           # Settings → Starr core (env values are the defaults)
        self.url = url or cfg["url"]
        self.username, self.password = username or cfg["username"], password or cfg["password"]
        self.max_calls = max_calls or cfg["session_max_calls"]
        self.max_seconds = max_seconds or cfg["session_max_seconds"]
        self.max_attempts = max_attempts or cfg["max_attempts"]
        timeout = float(timeout_s or cfg["timeout_s"])
        self._token: str | None = None
        self._born = 0.0
        self._calls = 0
        self._lock = threading.RLock()
        self._http = httpx.Client(timeout=httpx.Timeout(timeout, connect=min(10.0, timeout)), transport=transport)
        self._tl = threading.local()     # the last HTTP exchange on this thread, for the event log
        self.stats = {"logins": 0, "calls": 0, "retries": 0, "expired": 0, "busy": 0}

    # ---- transport ------------------------------------------------------
    def last_exchange(self) -> dict | None:
        return getattr(self._tl, "http", None)

    def _post(self, op: str, fields: dict) -> dict:
        body = _envelope(op, fields)
        headers = {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f"{NS}/{op}"}
        ex = {"method": "POST", "url": self.url, "headers": headers, "request": _pretty(_mask(body))}
        self._tl.http = ex
        t0 = time.time()
        try:
            r = self._http.post(self.url, content=body.encode(), headers=headers)
        except Exception as e:
            ex.update(error=f"{type(e).__name__}: {e}", duration_ms=int((time.time() - t0) * 1000))
            raise
        ex.update(status=r.status_code, response_headers={k: v for k, v in r.headers.items() if k.lower() in ("content-type", "content-length", "date", "server")},
                  response=_pretty(_mask(r.text)), duration_ms=int((time.time() - t0) * 1000))
        self.stats["calls"] += 1
        if r.status_code >= 500 and "Fault" not in r.text:
            raise CoreError("HTTP_" + str(r.status_code), r.text[:200], retryable=True)
        return _parse(r.text)

    def _login(self) -> None:
        try:
            d = self._post("Login", {"Username": self.username, "Password": self.password})
        except Exception as e:
            trace.log("core", f"Login failed: {e}", level="warn", data={"op": "Login", "http": self.last_exchange()})
            raise
        trace.log("core", "Login OK (new session)", data={"op": "Login", "http": self.last_exchange()},
                  duration_ms=(self.last_exchange() or {}).get("duration_ms"))
        self._token, self._born, self._calls = d["SessionToken"], time.time(), 0
        self.stats["logins"] += 1

    def _session(self) -> str:
        with self._lock:
            if (not self._token or self._calls >= self.max_calls or time.time() - self._born >= self.max_seconds):
                self._login()
            self._calls += 1
            return self._token

    def call(self, op: str, fields: dict) -> dict:
        last: Exception | None = None
        safe = {k: v for k, v in fields.items() if k not in ("Password",)}
        for attempt in range(self.max_attempts):
            t0 = time.time()
            try:
                fresh = not self._token
                out = self._post(op, {"SessionToken": self._session(), **fields})
                trace.log("core", f"{op} OK" + (f" after {attempt} retr{'y' if attempt == 1 else 'ies'}" if attempt else ""),
                          data={"op": op, "attempt": attempt + 1, "request": safe, "response": out, "new_session": fresh,
                                "session_calls": self._calls, "http": self.last_exchange()},
                          duration_ms=int((time.time() - t0) * 1000))
                return out
            except CoreError as e:
                trace.log("core", f"{op} fault {e.code}", level="warn" if e.retryable else "error",
                          data={"op": op, "attempt": attempt + 1, "fault": e.code, "message": str(e), "request": safe, "http": self.last_exchange()},
                          duration_ms=int((time.time() - t0) * 1000))
                last = e
                if e.code == "SESSION_EXPIRED":
                    self.stats["expired"] += 1
                    with self._lock:
                        self._token = None
                    continue                      # re-login immediately, same request
                if e.code == "SYSTEM_BUSY" or e.code.startswith("HTTP_"):
                    self.stats["busy"] += 1
                else:
                    raise                         # POLICY_NOT_FOUND, INVALID_REQUEST: do not retry
            except (httpx.TimeoutException, httpx.TransportError) as e:
                trace.log("core", f"{op} timeout/transport error", level="warn", data={"op": op, "attempt": attempt + 1, "error": str(e), "http": self.last_exchange()},
                          duration_ms=int((time.time() - t0) * 1000))
                last = CoreError("TIMEOUT", str(e), retryable=True)
            self.stats["retries"] += 1
            time.sleep(min(2 ** attempt, 16) * (0.5 + random.random() / 2))
        raise last or CoreError("UNKNOWN")

    # ---- operations -------------------------------------------------------
    def get_policy(self, policy_number: str) -> PolicyRecord:
        d = self.call("GetPolicy", {"PolicyNumber": policy_number})
        return PolicyRecord(
            policy_number=d.get("PolicyNumber", policy_number), plan=PLAN_MAP.get(d.get("Plan", "").upper(), d.get("Plan", "").lower()),
            plan_name=d.get("Plan", ""), member_name=d.get("MemberName", ""), age=int(d["Age"]) if d.get("Age") else None,
            gender=d.get("Gender"), date_of_birth=date.fromisoformat(d["DateOfBirth"]) if d.get("DateOfBirth") else None,
            sum_insured=Decimal(d.get("SumInsured") or 0),
            first_policy_start_date=date.fromisoformat(d["FirstPolicyStartDate"]) if d.get("FirstPolicyStartDate") else None)

    def submit_decision(self, claim_id: str, decision: str, payable: int, remarks: str, request_id: str) -> dict:
        return self.call("SubmitClaimDecision", {"ClaimId": claim_id, "Decision": decision.upper(), "PayableAmount": int(payable),
                                                 "Remarks": remarks[:500], "RequestId": request_id})

    def get_status(self, claim_id: str) -> dict:
        return self.call("GetClaimStatus", {"ClaimId": claim_id})


_core: StarrSoap | None = None
_core_sig: tuple | None = None
_core_lock = threading.Lock()


def core() -> StarrSoap:
    """The shared client; rebuilt (fresh session, stats kept) when Settings → Starr core changes."""
    global _core, _core_sig
    cfg = effective()
    sig = tuple(cfg[k] for k in ("url", "username", "password", "timeout_s", "max_attempts", "session_max_calls", "session_max_seconds"))
    with _core_lock:
        if _core is None or sig != _core_sig:
            stats = _core.stats if _core else None
            _core, _core_sig = StarrSoap(), sig
            if stats:
                _core.stats = stats
        return _core
