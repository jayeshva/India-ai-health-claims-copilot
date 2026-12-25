"""Any /v1/chat/completions endpoint: OpenAI, Azure OpenAI, vLLM, LM Studio, Together,
Ollama, Sarvam. Subclasses only change defaults and auth headers."""
from __future__ import annotations

import os
import time

import httpx

from .base import BaseProvider, Embeddings, ModelRequest, ModelResponse, ProviderError, adapter, parse_json


@adapter("openai_compatible")
class OpenAICompatible(BaseProvider):
    adapter = "openai_compatible"
    default_url = "https://api.openai.com/v1"
    key_env = "OPENAI_API_KEY"

    def __init__(self, name, cfg):
        super().__init__(name, cfg)
        self.url = (cfg.get("url") or self.default_url).rstrip("/")
        self.api_key = cfg.get("api_key") or os.getenv(cfg.get("api_key_env", self.key_env), "")
        self.json_mode = cfg.get("json_mode", True)

    def configured(self) -> bool:
        return bool(self.api_key) or "localhost" in self.url or "ollama" in self.url

    def headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def endpoint(self) -> str:
        return f"{self.url}/chat/completions"

    def build_messages(self, req: ModelRequest) -> list[dict]:
        msgs = []
        if req.system:
            msgs.append({"role": "system", "content": req.system})
        if req.images:
            content = [{"type": "text", "text": req.prompt}]
            for im in req.images:
                content.append({"type": "image_url", "image_url": {"url": f"data:{im.mime};base64,{im.b64()}"}})
            msgs.append({"role": "user", "content": content})
        else:
            msgs.append({"role": "user", "content": req.prompt})
        return msgs

    def embed(self, texts: list[str], *, model: str, dims: int | None, kind: str) -> Embeddings:
        """/v1/embeddings: OpenAI, Azure OpenAI, vLLM, LM Studio, and Ollama (e.g. nomic-embed-text, fully on-prem)."""
        body = {"model": model, "input": texts}
        if dims and self.cfg.get("embed_dimensions", True):
            body["dimensions"] = dims
        try:
            r = httpx.post(f"{self.url}/embeddings", json=body, headers=self.headers(), timeout=self.timeout)
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: embed: {e}") from e
        if r.status_code >= 400:
            raise ProviderError(f"{self.name}: embed HTTP {r.status_code} {r.text[:300]}", retryable=r.status_code in (408, 429, 500, 502, 503, 504))
        j = r.json()
        rows = sorted(j.get("data") or [], key=lambda d: d.get("index", 0))
        return Embeddings(vectors=[d["embedding"] for d in rows], input_tokens=int((j.get("usage") or {}).get("prompt_tokens", 0)), model=model)

    def generate(self, req: ModelRequest) -> ModelResponse:
        body = {"model": self.model, "messages": self.build_messages(req), "temperature": req.temperature,
                "max_tokens": req.max_tokens}
        if req.want_json and self.json_mode:
            body["response_format"] = {"type": "json_object"}
        t0 = time.time()
        try:
            r = httpx.post(f"{self.url}/chat/completions", json=body, headers=self.headers(), timeout=self.timeout)
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: {e}") from e
        if r.status_code >= 400:
            raise ProviderError(f"{self.name}: HTTP {r.status_code} {r.text[:300]}", retryable=r.status_code in (408, 429, 500, 502, 503, 504))
        j = r.json()
        text = j["choices"][0]["message"].get("content") or ""
        u = j.get("usage") or {}
        tin, tout = int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0))
        return ModelResponse(text=text, data=parse_json(text) if req.want_json else None, input_tokens=tin, output_tokens=tout,
                             provider=self.name, model=self.model, latency_ms=int((time.time() - t0) * 1000), cost_inr=self.cost(tin, tout))


@adapter("ollama")
class Ollama(OpenAICompatible):
    """Local models (qwen2.5vl, llama3.2-vision, gemma3) via Ollama's OpenAI-compatible API."""
    adapter = "ollama"
    default_url = "http://localhost:11434/v1"
    key_env = "OLLAMA_API_KEY"

    def configured(self) -> bool:
        return True


@adapter("sarvam")
class Sarvam(OpenAICompatible):
    """Sarvam AI (India-hosted). Strong on Hindi and other Indic languages."""
    adapter = "sarvam"
    default_url = "https://api.sarvam.ai/v1"
    key_env = "SARVAM_API_KEY"

    def headers(self) -> dict:
        h = super().headers()
        if self.api_key:
            h["api-subscription-key"] = self.api_key
        return h
