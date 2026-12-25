"""AI connections: where a provider lives and how to authenticate, managed from the UI.

- Secrets are encrypted at rest (Fernet) and are never returned to the browser: only a mask.
- A value saved in the UI wins over .env; .env still works for headless deployments.
- Profiles reference connections, so one credential serves every profile that uses it.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from ..config import get_settings
from ..core import settings_store

# ---- connection types: the form the UI renders, and how env vars map onto it -------------
TYPES: dict[str, dict] = {
    "vertex": {
        "label": "Google Gemini AI (via GCP)", "adapter": "gemini", "vertex": True, "default_region": "india",
        "region_from": lambda cfg: "india" if str(cfg.get("location") or "").startswith("asia-south") else "global",
        "help": "Gemini models through your Google Cloud project (Vertex AI). Keep the location on asia-south1 (Mumbai) for India residency. Leave the service-account key empty to use the server's Google credentials (Application Default Credentials).",
        "fields": [
            {"key": "project", "label": "GCP project ID", "env": "GOOGLE_CLOUD_PROJECT"},
            {"key": "location", "label": "Location", "env": "GOOGLE_CLOUD_LOCATION", "default": "asia-south1",
             "options": ["asia-south1", "asia-south2", "global", "us-central1", "europe-west4"]},
            {"key": "service_account_json", "label": "Service-account key (JSON)", "secret": True, "multiline": True, "optional": True},
        ],
    },
    "bedrock": {
        "label": "AWS Bedrock", "adapter": "bedrock", "default_region": "india",
        "help": "Use ap-south-1 with India inference profiles (ids starting 'in.'), which route only between Mumbai and Hyderabad. Leave keys empty to use the instance role.",
        "fields": [
            {"key": "aws_region", "label": "AWS region", "env": "AWS_REGION", "default": "ap-south-1", "options": ["ap-south-1", "ap-south-2", "us-east-1", "us-west-2"]},
            {"key": "access_key_id", "label": "Access key ID", "secret": True, "env": "AWS_ACCESS_KEY_ID", "optional": True},
            {"key": "secret_access_key", "label": "Secret access key", "secret": True, "env": "AWS_SECRET_ACCESS_KEY", "optional": True},
            {"key": "session_token", "label": "Session token", "secret": True, "env": "AWS_SESSION_TOKEN", "optional": True},
        ],
    },
    "openai_compatible": {
        "label": "OpenAI-compatible endpoint", "adapter": "openai_compatible", "default_region": "global", "multi": True,
        "help": "OpenAI, Azure OpenAI, vLLM, LM Studio, Together, OpenRouter or a private gateway: anything that serves /v1/chat/completions. Set the region to where the endpoint actually runs.",
        "fields": [
            {"key": "url", "label": "Base URL", "env": "OPENAI_BASE_URL", "default": "https://api.openai.com/v1"},
            {"key": "api_key", "label": "API key", "secret": True, "env": "OPENAI_API_KEY", "optional": True},
            {"key": "json_mode", "label": "Supports JSON mode", "kind": "bool", "default": True},
        ],
    },
    "sarvam": {
        "label": "Sarvam AI", "adapter": "sarvam", "default_region": "india",
        "help": "India-hosted models, strong on Hindi and other Indic languages. Used for language tasks such as item labels and officer chat.",
        "fields": [
            {"key": "url", "label": "Base URL", "env": "SARVAM_BASE_URL", "default": "https://api.sarvam.ai/v1"},
            {"key": "api_key", "label": "API subscription key", "secret": True, "env": "SARVAM_API_KEY"},
        ],
    },
    "ollama": {
        "label": "Local model (Ollama)", "adapter": "ollama", "default_region": "local", "multi": True,
        "help": "Runs on your own hardware, so no document leaves the machine. Vision models: qwen2.5vl, llama3.2-vision, gemma3.",
        "fields": [{"key": "url", "label": "Ollama URL", "env": "OLLAMA_URL", "default": "http://localhost:11434/v1"}],
    },
    "anthropic": {
        "label": "Anthropic API", "adapter": "anthropic", "default_region": "global",
        "help": "Direct Anthropic API. For India residency use Claude through AWS Bedrock India instead.",
        "fields": [{"key": "api_key", "label": "API key", "secret": True, "env": "ANTHROPIC_API_KEY"}],
    },
}
REGIONS = ["india", "local", "global"]

# One built-in connection per type, named after the type. New connections cannot be added from the UI.
# Gemini always goes through GCP (Vertex AI); the AI Studio API-key route was removed.
DEFAULT_FOR_ADAPTER = {("gemini", True): "vertex", ("gemini", False): "vertex", ("bedrock", None): "bedrock",
                       ("openai_compatible", None): "openai_compatible", ("sarvam", None): "sarvam",
                       ("ollama", None): "ollama", ("anthropic", None): "anthropic"}

_KEY = "ai_connections"


# ---- encryption ------------------------------------------------------------------------
def _fernet() -> Fernet:
    key = os.getenv("CREDENTIALS_KEY")
    if not key and get_settings().deployed:
        raise RuntimeError("CREDENTIALS_KEY must be set on a deployed server: a key file in a container is lost on restart")
    if not key:
        p: Path = get_settings().storage_dir.parent / "credentials.key"
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_bytes(Fernet.generate_key())
            os.chmod(p, 0o600)
        key = p.read_text().strip()
    return Fernet(key.encode() if isinstance(key, str) else key)


def _enc(v: str) -> str:
    return _fernet().encrypt(v.encode()).decode()


def _dec(v: str) -> str:
    try:
        return _fernet().decrypt(v.encode()).decode()
    except InvalidToken:
        return ""


def _mask(v: str) -> str:
    if not v:
        return ""
    if v.strip().startswith("{"):
        try:
            return f"service account · {json.loads(v).get('client_email', 'json')}"
        except json.JSONDecodeError:
            return "json"
    return f"••••{v[-4:]}" if len(v) > 8 else "••••"


# ---- storage ---------------------------------------------------------------------------
def _load() -> dict:
    return settings_store.get(_KEY, None) or {}


def _save(d: dict) -> None:
    settings_store.put(_KEY, d)


def all_names() -> list[str]:
    """Built-in connections, plus any extra one saved earlier whose type still exists."""
    stored = _load()
    names = list(TYPES.keys())
    names += [n for n, v in stored.items() if n not in names and v.get("type") in TYPES]
    return names


def get_type(name: str) -> str | None:
    stored = _load().get(name)
    if stored and stored.get("type") in TYPES:
        return stored["type"]
    return name if name in TYPES else None


def resolve(name: str) -> dict:
    """Plain settings for building a provider: UI value > env var > default."""
    t = get_type(name)
    if not t:
        raise KeyError(f"unknown connection {name}")
    spec = TYPES[t]
    stored = _load().get(name, {"type": t, "values": {}, "secrets": {}})
    out: dict = {"adapter": spec["adapter"], "region": stored.get("region") or spec["default_region"],
                 "_region_saved": bool(stored.get("region"))}
    derived = spec.get("region_from")
    if "vertex" in spec:
        out["vertex"] = spec["vertex"]
    use_env = name == t   # only built-in connections fall back to environment variables
    for f in spec["fields"]:
        k = f["key"]
        if f.get("secret"):
            v = _dec(stored.get("secrets", {}).get(k, "")) if stored.get("secrets", {}).get(k) else ""
        else:
            v = stored.get("values", {}).get(k)
        if (v in (None, "")) and use_env and f.get("env"):
            v = os.getenv(f["env"], "")
        if v in (None, "") and "default" in f:
            v = f["default"]
        out[k] = v
    if derived:                       # e.g. Vertex: the region label follows the chosen location, never typed by hand
        out["region"] = derived(out)
        out["_region_saved"] = True
    return out


def describe(name: str) -> dict:
    t = get_type(name)
    spec = TYPES[t]
    stored = _load().get(name, {})
    use_env = name == t
    fields = []
    for f in spec["fields"]:
        k = f["key"]
        saved = (stored.get("secrets", {}) if f.get("secret") else stored.get("values", {})).get(k)
        env_v = os.getenv(f["env"], "") if use_env and f.get("env") else ""
        if f.get("secret"):
            plain = _dec(saved) if saved else ""
            value, source = (_mask(plain), "saved") if plain else ((_mask(env_v), "environment") if env_v else ("", None))
        else:
            value, source = (saved, "saved") if saved not in (None, "") else ((env_v, "environment") if env_v else (f.get("default"), "default" if "default" in f else None))
        fields.append({**{x: f.get(x) for x in ("key", "label", "secret", "multiline", "optional", "options", "kind", "default")},
                       "value": value, "source": source, "env": f.get("env") if use_env else None})
    cfg = resolve(name)
    return {"name": name, "type": t, "label": stored.get("label") or (spec["label"] if use_env else name), "type_label": spec["label"],
            "adapter": spec["adapter"], "help": spec["help"], "region": cfg["region"], "region_saved": bool(stored.get("region")),
            "builtin": use_env, "multi": spec.get("multi", False), "region_locked": bool(spec.get("region_from")), "fields": fields, "configured": is_configured(cfg),
            "last_test": stored.get("last_test")}


def is_configured(cfg: dict) -> bool:
    a = cfg["adapter"]
    if a == "gemini":
        return bool(cfg.get("project")) if cfg.get("vertex") else bool(cfg.get("api_key"))
    if a in ("sarvam", "anthropic"):
        return bool(cfg.get("api_key"))
    if a == "openai_compatible":
        url = cfg.get("url") or ""
        return bool(cfg.get("api_key")) or any(h in url for h in ("localhost", "127.0.0.1", "host.docker.internal")) or not url.startswith("https://api.openai.com")
    if a == "bedrock":
        return bool(cfg.get("access_key_id") and cfg.get("secret_access_key")) or bool(os.getenv("AWS_PROFILE") or os.getenv("AWS_BEARER_TOKEN_BEDROCK"))
    return True


def upsert(name: str, *, type_: str | None, label: str | None, region: str | None, values: dict, secrets: dict,
           clear: list[str] | None = None) -> dict:
    if not re.fullmatch(r"[a-z0-9_\-]{2,40}", name):
        raise ValueError("name: 2-40 chars of a-z, 0-9, _ or -")
    d = _load()
    if name not in all_names():
        raise ValueError("New connections cannot be added. Configure one of the existing connections.")
    t = get_type(name)
    if t not in TYPES:
        raise ValueError(f"unknown connection type {t}")
    if region and region not in REGIONS:
        raise ValueError("region must be india, local or global")
    spec = TYPES[t]
    keys = {f["key"]: f for f in spec["fields"]}
    cur = d.get(name, {"type": t, "values": {}, "secrets": {}})
    if label is not None:
        cur["label"] = label
    if region and not spec.get("region_from"):
        cur["region"] = region
    elif spec.get("region_from"):
        cur.pop("region", None)
    for k, v in values.items():
        if k in keys and not keys[k].get("secret"):
            cur["values"][k] = v
    for k, v in secrets.items():
        if k in keys and keys[k].get("secret") and v:      # empty = keep what is stored
            if k == "service_account_json":
                json.loads(v)                                 # validate early
            cur["secrets"][k] = _enc(v)
    for k in clear or []:
        cur["secrets"].pop(k, None)
        cur["values"].pop(k, None)
    cur.pop("last_test", None)
    d[name] = cur
    _save(d)
    return describe(name)


def remove(name: str) -> None:
    d = _load()
    d.pop(name, None)
    _save(d)


def record_test(name: str, result: dict) -> None:
    d = _load()
    cur = d.get(name, {"type": get_type(name), "values": {}, "secrets": {}})
    cur["last_test"] = result
    d[name] = cur
    _save(d)


def default_for(adapter: str, vertex: bool | None) -> str:
    return DEFAULT_FOR_ADAPTER.get((adapter, bool(vertex) if adapter == "gemini" else None), adapter)
