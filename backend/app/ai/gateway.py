"""AI gateway. Every model call in the system goes through here.

route   -> the active profile says which provider runs a task, and its fallbacks
guard   -> providers outside allowed_regions are refused (fallbacks included)
run     -> validate output, retry once, then fall back
record  -> provider, model, prompt version, tokens, ₹ cost, latency. No response cache: every call is a real model call.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

import yaml

from ..config import get_settings
from ..core import settings_store
from ..core.usage import record_ai_call
from . import connections
from .providers import anthropic_api, bedrock, gemini, openai_compatible  # noqa: F401  (register adapters)
from .providers.base import ADAPTERS, ModelRequest, ModelResponse, ProviderError

_ENV = re.compile(r"\$\{([A-Z0-9_]+)(?::-([^}]*))?\}")


def _expand(obj):
    if isinstance(obj, str):
        return _ENV.sub(lambda m: os.getenv(m.group(1), m.group(2) or ""), obj)
    if isinstance(obj, dict):
        return {k: _expand(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_expand(v) for v in obj]
    return obj


class ResidencyError(Exception):
    pass


class AIError(Exception):
    pass


def profiles_dir() -> Path:
    return get_settings().config_dir / "ai_profiles"


CUSTOM_KEY = "ai_custom_profiles"
OVERRIDES_KEY = "ai_profile_overrides"


def _custom() -> dict:
    return settings_store.get(CUSTOM_KEY, None) or {}


def _overrides() -> dict:
    return settings_store.get(OVERRIDES_KEY, None) or {}


def raw_profile(name: str) -> tuple[dict, str]:
    """Returns (profile dict, origin) where origin is 'file' or 'custom'."""
    c = _custom()
    if name in c:
        return json.loads(json.dumps(c[name])), "custom"
    path = profiles_dir() / f"{name}.yaml"
    if not path.exists():
        raise AIError(f"unknown profile {name}")
    return yaml.safe_load(path.read_text()), "file"


def list_profiles() -> list[dict]:
    out = []
    for p in sorted(profiles_dir().glob("*.yaml")):
        d = yaml.safe_load(p.read_text())
        out.append({"profile": d.get("profile", p.stem), "version": d.get("version", 1), "origin": "file",
                    "description": d.get("description", ""), "allowed_regions": d.get("allowed_regions", [])})
    for name, d in _custom().items():
        out.append({"profile": name, "version": d.get("version", 1), "origin": "custom",
                    "description": d.get("description", ""), "allowed_regions": d.get("allowed_regions", [])})
    return out


class Gateway:
    def __init__(self, profile_name: str):
        raw, origin = raw_profile(profile_name)
        ov = _overrides().get(profile_name, {})
        for pname, o in (ov.get("providers") or {}).items():
            if pname in raw.get("providers", {}):
                raw["providers"][pname].update({k: v for k, v in o.items() if v not in (None, "")})
        if ov.get("tasks"):
            raw["tasks"] = {**raw.get("tasks", {}), **ov["tasks"]}
        self.raw = raw
        self.origin = origin
        self.profile = _expand(raw)
        self.name = self.profile.get("profile", profile_name)
        self.version = self.profile.get("version", 1)
        self.allowed = set(self.profile.get("allowed_regions", ["india", "local"]))
        self.providers = {}
        self.provider_connection: dict[str, str] = {}
        for pname, pcfg in self.profile.get("providers", {}).items():
            conn_name = pcfg.get("connection")
            if not conn_name:
                conn_name = connections.default_for(pcfg.get("adapter", ""), pcfg.get("vertex"))
            try:
                conn = connections.resolve(conn_name)
            except KeyError:
                conn = {}
            merged = dict(pcfg)
            for k, v in conn.items():
                if k.startswith("_") or v in (None, ""):
                    continue
                if k == "region" and not conn.get("_region_saved") and pcfg.get("region"):
                    continue          # an explicit region in the profile wins over the connection default
                merged[k] = v
            if "adapter" not in merged:
                raise AIError(f"provider {pname}: no adapter (connection {conn_name} unknown)")
            self.providers[pname] = ADAPTERS.get(merged["adapter"])(pname, merged)
            self.provider_connection[pname] = conn_name
        self.tasks: dict = self.profile.get("tasks", {})
        self.on_call: Callable[[dict], None] | None = None

    # ---- introspection -------------------------------------------------
    def describe(self) -> dict:
        return {
            "profile": self.name, "version": self.version, "allowed_regions": sorted(self.allowed),
            "origin": self.origin,
            "providers": [{**p.describe(), "allowed": p.region in self.allowed, "connection": self.provider_connection.get(n)}
                          for n, p in self.providers.items()],
            "tasks": self.tasks,
        }

    def chain(self, task: str) -> list[str]:
        t = self.tasks.get(task) or self.tasks.get("default")
        if not t:
            raise AIError(f"profile {self.name} has no route for task '{task}'")
        return [t["provider"], *t.get("fallback", [])]

    def guard(self, pname: str):
        p = self.providers.get(pname)
        if p is None:
            raise AIError(f"unknown provider {pname}")
        if p.region not in self.allowed:
            raise ResidencyError(f"provider {pname} region '{p.region}' not in allowed {sorted(self.allowed)}")
        return p

    # ---- run -----------------------------------------------------------
    def run(self, req: ModelRequest, *, prompt_version: str = "v1", validate: Callable[[Any], Any] | None = None,
            claim_id: str | None = None, use_cache: bool = False) -> tuple[ModelResponse, Any]:
        """Every call goes to the model: there is no response cache, so latency, cost and answers are always real.
        (use_cache is kept only so older callers still work; it is ignored.)"""
        errors: list[str] = []
        for pname in self.chain(req.task):
            try:
                p = self.guard(pname)
            except ResidencyError as e:
                errors.append(str(e))
                continue
            if not p.configured():
                errors.append(f"{pname}: not configured (missing credentials)")
                continue
            for attempt in range(int(self.profile.get("retries", 2)) + 1):
                try:
                    t0 = time.time()
                    resp = None
                    resp = p.generate(req)
                    out = validate(resp.data) if validate else resp.data
                    self._record(req, resp, prompt_version, claim_id, "ok", http=_exchange(p, req, resp, t0))
                    return resp, out
                except ProviderError as e:
                    errors.append(f"{pname} attempt {attempt + 1}: {e}")
                    self._record(req, ModelResponse(text="", provider=pname, model=p.model), prompt_version, claim_id, "error", str(e),
                                 http=_exchange(p, req, None, t0, error=str(e)))
                    if not e.retryable:
                        break
                    time.sleep(min(2 ** attempt, 8))
                except Exception as e:  # invalid output: retry once with same provider, then fall back
                    errors.append(f"{pname} attempt {attempt + 1}: invalid output: {e}")
                    self._record(req, ModelResponse(text="", provider=pname, model=p.model), prompt_version, claim_id, "invalid", str(e),
                                 http=_exchange(p, req, resp, t0, error=f"invalid output: {e}"))
                    if attempt >= 1:
                        break
        raise AIError("; ".join(errors[-6:]) or "no provider available")

    # ---- embeddings (the policy vector store) ---------------------------
    def embed_config(self) -> dict | None:
        """The profile's `embeddings:` section: {provider, model, dims, inr_per_1m}. None if the profile has none."""
        e = self.profile.get("embeddings")
        return dict(e) if e and e.get("provider") and e.get("model") else None

    def embed(self, texts: list[str], *, kind: str = "document", batch: int = 16) -> tuple[list[list[float]], str, float]:
        """Vectors for texts with the profile's embedding model, under the same residency rules as every other call.
        Returns (vectors, model, cost in INR). Each batch is logged as an 'embed' call."""
        cfg = self.embed_config()
        if not cfg:
            raise AIError(f"profile {self.name} has no embeddings section")
        p = self.guard(cfg["provider"])
        if not p.configured():
            raise AIError(f"{cfg['provider']}: not configured (missing credentials)")
        dims, model, price = cfg.get("dims"), cfg["model"], float(cfg.get("inr_per_1m", 0))
        out: list[list[float]] = []
        cost = 0.0
        for i in range(0, len(texts), batch):
            part = texts[i:i + batch]
            t0 = time.time()
            for attempt in range(int(self.profile.get("retries", 2)) + 1):
                try:
                    e = p.embed(part, model=model, dims=dims, kind=kind)
                    break
                except ProviderError as err:
                    if not err.retryable or attempt >= int(self.profile.get("retries", 2)):
                        self._record(ModelRequest(task="embed", prompt=""), ModelResponse(text="", provider=p.name, model=model),
                                     "embed-v1", None, "error", str(err))
                        raise AIError(str(err)) from err
                    time.sleep(min(2 ** attempt, 8))
            c = round(e.input_tokens / 1e6 * price, 6)
            cost += c
            self._record(ModelRequest(task="embed", prompt=""),
                         ModelResponse(text="", provider=p.name, model=model, input_tokens=e.input_tokens, cost_inr=c,
                                       latency_ms=int((time.time() - t0) * 1000)), "embed-v1", None, "ok")
            out.extend(e.vectors)
        return out, model, cost

    def _record(self, req, resp: ModelResponse, prompt_version, claim_id, status, error=None, http=None):
        if self.on_call:
            try:
                self.on_call({"task": req.task, "provider": resp.provider, "model": resp.model, "profile": self.name,
                              "profile_version": self.version, "prompt_version": prompt_version, "claim_id": claim_id,
                              "input_tokens": resp.input_tokens, "output_tokens": resp.output_tokens, "cost_inr": resp.cost_inr,
                              "latency_ms": resp.latency_ms, "status": status, "error": error, "http": http})
            except Exception:
                pass


MAX_TEXT = 20000


def _clip(s: str | None) -> str | None:
    if s is None or len(s) <= MAX_TEXT:
        return s
    return s[:MAX_TEXT] + f"\n… ({len(s) - MAX_TEXT:,} more characters)"


def _exchange(p, req: ModelRequest, resp: ModelResponse | None, t0: float, error: str | None = None) -> dict:
    """What was sent to the model and what came back, for the event log. Images are listed by type and size,
    not stored again (the pages are kept with the claim); credentials are never included."""
    try:
        url = p.endpoint()
    except Exception:
        url = f"{getattr(p, 'adapter', '?')}:{getattr(p, 'model', '?')}"
    ex = {"method": "POST", "url": url,
          "request": {"model": p.model, "system": _clip(req.system), "prompt": _clip(req.prompt),
                      "images": [{"mime": im.mime, "size": f"{len(im.data) / 1024:,.0f} KB"} for im in req.images],
                      "max_tokens": req.max_tokens, "temperature": req.temperature, "json_output": req.want_json},
          "duration_ms": resp.latency_ms if resp and resp.latency_ms else int((time.time() - t0) * 1000)}
    if resp is not None:
        ex["status"] = "ok" if not error else "invalid"
        ex["response"] = _clip(resp.text)
        ex["usage"] = {"input_tokens": resp.input_tokens, "output_tokens": resp.output_tokens}
    if error:
        ex["error"] = _clip(error)
    return ex


_lock = threading.Lock()
_gateways: dict[str, Gateway] = {}


def active_profile() -> str:
    """The profile chosen in Settings, unless it no longer exists (e.g. the removed gemini-dev): then the default."""
    name = settings_store.get("ai_profile", None) or get_settings().ai_profile
    try:
        raw_profile(name)
        return name
    except Exception:
        return get_settings().ai_profile if name != get_settings().ai_profile else "default"


def get_gateway(profile: str | None = None) -> Gateway:
    name = profile or active_profile()
    with _lock:
        if name not in _gateways:
            _gateways[name] = Gateway(name)
            _gateways[name].on_call = record_ai_call
        return _gateways[name]


def reset_gateways():
    with _lock:
        _gateways.clear()
