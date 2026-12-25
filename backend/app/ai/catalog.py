"""List the models a connection offers, and test that it works end to end."""
from __future__ import annotations

import time

import httpx

from . import connections
from .providers import anthropic_api, bedrock, gemini, openai_compatible  # noqa: F401  (register adapters)
from .providers.base import ADAPTERS, ModelRequest

VISION_HINTS = ("vision", "vl", "gemini", "gpt-4o", "gpt-4.1", "gpt-5", "claude", "llava", "pixtral", "gemma3", "nova", "llama-4", "qwen2.5-vl", "qwen3-vl", "o3", "o4")


# Models that cannot answer a normal generateContent request (streaming-only, media generation, embeddings)
NOT_GENERATE = ("embedding", "imagen", "veo", "tts", "aqa", "live", "native-audio", "audio", "-image", "image-generation",
                "lyria", "chirp", "computer-use", "gemma")


def _vision(model_id: str) -> bool:
    m = model_id.lower()
    return any(h in m for h in VISION_HINTS)


def build_provider(conn_name: str, model: str = ""):
    cfg = {**connections.resolve(conn_name), "model": model}
    return ADAPTERS.get(cfg["adapter"])(conn_name, cfg)


def list_models(conn_name: str) -> list[dict]:
    cfg = connections.resolve(conn_name)
    a = cfg["adapter"]
    if a == "gemini":
        p = build_provider(conn_name)
        out = []
        for m in p.client().models.list():
            mid = (m.name or "").split("/")[-1]
            actions = getattr(m, "supported_actions", None) or []
            if actions and "generateContent" not in actions:
                continue
            if not mid or any(x in mid for x in NOT_GENERATE):
                continue
            out.append({"id": mid, "label": getattr(m, "display_name", None) or mid, "vision": True})
        return sorted(out, key=lambda x: x["id"])
    if a == "bedrock":
        p = build_provider(conn_name)
        br = p.client("bedrock")
        out = []
        try:
            for prof in br.list_inference_profiles(maxResults=1000).get("inferenceProfileSummaries", []):
                out.append({"id": prof["inferenceProfileId"], "label": prof.get("inferenceProfileName", prof["inferenceProfileId"]),
                            "vision": _vision(prof["inferenceProfileId"]), "note": "inference profile"})
        except Exception:
            pass
        for m in br.list_foundation_models(byOutputModality="TEXT").get("modelSummaries", []):
            if "ON_DEMAND" in (m.get("inferenceTypesSupported") or []):
                out.append({"id": m["modelId"], "label": f"{m.get('providerName', '')} {m.get('modelName', '')}".strip(),
                            "vision": "IMAGE" in (m.get("inputModalities") or [])})
        return sorted(out, key=lambda x: (not x["id"].startswith("in."), x["id"]))
    if a in ("openai_compatible", "ollama", "sarvam"):
        p = build_provider(conn_name)
        r = httpx.get(f"{p.url}/models", headers=p.headers(), timeout=20)
        r.raise_for_status()
        data = r.json().get("data", r.json() if isinstance(r.json(), list) else [])
        out = [{"id": m["id"], "label": m["id"], "vision": _vision(m["id"])} for m in data if isinstance(m, dict) and m.get("id")]
        if a == "sarvam" and not out:
            out = [{"id": "sarvam-m", "label": "sarvam-m", "vision": False}]
        return sorted(out, key=lambda x: x["id"])
    if a == "anthropic":
        p = build_provider(conn_name)
        r = httpx.get("https://api.anthropic.com/v1/models?limit=100", headers={"x-api-key": p.api_key, "anthropic-version": "2023-06-01"}, timeout=20)
        r.raise_for_status()
        return [{"id": m["id"], "label": m.get("display_name", m["id"]), "vision": True} for m in r.json().get("data", [])]
    return []


def test(conn_name: str, model: str) -> dict:
    """A real round trip: one tiny JSON request. Costs a fraction of a paisa."""
    t0 = time.time()
    try:
        p = build_provider(conn_name, model)
        resp = p.generate(ModelRequest(task="test", prompt='Reply with exactly this JSON: {"ok": true}', max_tokens=1024))
        ok = isinstance(resp.data, dict) and resp.data.get("ok") is True
        tokens = f" · {resp.input_tokens} in / {resp.output_tokens} out tokens"
        result = {"ok": ok, "model": model, "latency_ms": int((time.time() - t0) * 1000),
                  "message": ("Connected; model answered in JSON" + tokens) if ok else f"Connected, but the reply was not the expected JSON: {resp.text[:120]}"}
    except Exception as e:
        result = {"ok": False, "model": model, "latency_ms": int((time.time() - t0) * 1000), "message": str(e)[:400]}
    result["at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    connections.record_test(conn_name, result)
    return result
