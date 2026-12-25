"""Anthropic Messages API, direct. Region 'global': blocked by the default residency guard."""
from __future__ import annotations

import os
import time

import httpx

from .base import BaseProvider, ModelRequest, ModelResponse, ProviderError, adapter, parse_json


@adapter("anthropic")
class Anthropic(BaseProvider):
    adapter = "anthropic"

    def __init__(self, name, cfg):
        super().__init__(name, cfg)
        self.api_key = cfg.get("api_key") or os.getenv(cfg.get("api_key_env", "ANTHROPIC_API_KEY"), "")

    def configured(self) -> bool:
        return bool(self.api_key)

    def endpoint(self) -> str:
        return "https://api.anthropic.com/v1/messages"

    def generate(self, req: ModelRequest) -> ModelResponse:
        content = [{"type": "image", "source": {"type": "base64", "media_type": im.mime, "data": im.b64()}} for im in req.images]
        content.append({"type": "text", "text": req.prompt + ("\nReturn only JSON." if req.want_json else "")})
        body = {"model": self.model, "max_tokens": req.max_tokens, "temperature": req.temperature,
                "messages": [{"role": "user", "content": content}]}
        if req.system:
            body["system"] = req.system
        t0 = time.time()
        try:
            r = httpx.post("https://api.anthropic.com/v1/messages", json=body, timeout=self.timeout,
                           headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01"})
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: {e}") from e
        if r.status_code >= 400:
            raise ProviderError(f"{self.name}: HTTP {r.status_code} {r.text[:300]}", retryable=r.status_code in (429, 500, 529))
        j = r.json()
        text = "".join(b.get("text", "") for b in j["content"] if b["type"] == "text")
        tin, tout = j["usage"]["input_tokens"], j["usage"]["output_tokens"]
        return ModelResponse(text=text, data=parse_json(text) if req.want_json else None, input_tokens=tin, output_tokens=tout,
                             provider=self.name, model=self.model, latency_ms=int((time.time() - t0) * 1000), cost_inr=self.cost(tin, tout))
