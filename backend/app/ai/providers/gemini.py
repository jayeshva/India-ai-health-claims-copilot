"""Gemini through Google Cloud (Vertex AI), pinned to asia-south1 for India residency.
(The AI Studio API-key path is still understood here for old profiles, but no connection offers it.)"""
from __future__ import annotations

import json
import os
import time

from google import genai
from google.genai import errors, types
from google.oauth2 import service_account

from .base import BaseProvider, Embeddings, ModelRequest, ModelResponse, ProviderError, adapter, parse_json


@adapter("gemini")
class Gemini(BaseProvider):
    adapter = "gemini"

    def __init__(self, name, cfg):
        super().__init__(name, cfg)
        self.vertex = bool(cfg.get("vertex", False))
        self.project = cfg.get("project") or os.getenv("GOOGLE_CLOUD_PROJECT", "")
        self.location = cfg.get("location") or os.getenv("GOOGLE_CLOUD_LOCATION", "asia-south1")
        self.api_key = cfg.get("api_key") or os.getenv(cfg.get("api_key_env", "GEMINI_API_KEY"), "")
        self._client = None

    def configured(self) -> bool:
        return bool(self.project) if self.vertex else bool(self.api_key)

    def endpoint(self) -> str:
        if self.vertex:
            return (f"https://{self.location}-aiplatform.googleapis.com/v1/projects/{self.project}/locations/{self.location}"
                    f"/publishers/google/models/{self.model}:generateContent")
        return f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"

    def client(self):
        if self._client is None:
            if self.vertex:
                creds = None
                sa = self.cfg.get("service_account_json")
                if sa:

                    creds = service_account.Credentials.from_service_account_info(
                        json.loads(sa), scopes=["https://www.googleapis.com/auth/cloud-platform"])
                self._client = genai.Client(vertexai=True, project=self.project, location=self.location, credentials=creds)
            else:
                self._client = genai.Client(api_key=self.api_key)
        return self._client

    def _thinking(self, types):
        """Gemini 3.x takes a thinking *level*; 2.5 takes a token *budget*. Extraction needs little thinking."""
        m = self.model.lower()
        if m.startswith("gemini-3"):
            level = self.cfg.get("thinking_level", "low")
            return types.ThinkingConfig(thinking_level=level) if level else None
        if m.startswith("gemini-2.5") and "thinking_budget" in self.cfg:
            return types.ThinkingConfig(thinking_budget=int(self.cfg["thinking_budget"]))
        return None

    def embed(self, texts: list[str], *, model: str, dims: int | None, kind: str) -> Embeddings:
        task = "RETRIEVAL_QUERY" if kind == "query" else "RETRIEVAL_DOCUMENT"
        try:
            r = self.client().models.embed_content(model=model, contents=texts,
                                                   config=types.EmbedContentConfig(task_type=task, output_dimensionality=dims))
        except Exception as e:
            raise ProviderError(f"{self.name}: embed: {e}") from e
        return Embeddings(vectors=[list(e.values) for e in r.embeddings], input_tokens=sum(len(t) // 4 for t in texts), model=model)

    def generate(self, req: ModelRequest) -> ModelResponse:
        parts = [types.Part.from_bytes(data=im.data, mime_type=im.mime) for im in req.images]
        parts.append(types.Part.from_text(text=req.prompt))
        cfg = types.GenerateContentConfig(
            temperature=req.temperature, max_output_tokens=req.max_tokens, system_instruction=req.system,
            response_mime_type="application/json" if req.want_json else None,
            thinking_config=self._thinking(types),
        )
        t0 = time.time()
        try:
            r = self.client().models.generate_content(model=self.model, contents=[types.Content(role="user", parts=parts)], config=cfg)
        except errors.APIError as e:
            code = getattr(e, "code", 500)
            if code == 404:
                raise ProviderError(f"{self.name}: model {self.model} is not available to this project in {self.location if self.vertex else 'AI Studio'}. "
                                    "Pick another model or location.", retryable=False) from e
            raise ProviderError(f"{self.name}: {e}", retryable=code in (408, 429, 500, 502, 503, 504)) from e
        except Exception as e:  # network
            raise ProviderError(f"{self.name}: {e}") from e
        text = r.text or ""
        finish = str(getattr(r.candidates[0], "finish_reason", "") if r.candidates else "")
        if "MAX_TOKENS" in finish and req.want_json:
            raise ProviderError(f"{self.name}: reply cut off at {req.max_tokens} output tokens (the model spent them thinking). "
                                "Raise max tokens or lower the thinking level.", retryable=False)
        if not text.strip():
            raise ProviderError(f"{self.name}: empty reply (finish reason {finish or 'unknown'})", retryable=True)
        um = r.usage_metadata
        tin = int(getattr(um, "prompt_token_count", 0) or 0)
        tout = int(getattr(um, "candidates_token_count", 0) or 0) + int(getattr(um, "thoughts_token_count", 0) or 0)
        return ModelResponse(text=text, data=parse_json(text) if req.want_json else None, input_tokens=tin, output_tokens=tout,
                             provider=self.name, model=self.model, latency_ms=int((time.time() - t0) * 1000), cost_inr=self.cost(tin, tout))
