"""AWS Bedrock Converse API. Use India inference profiles (ids starting 'in.') in ap-south-1."""
from __future__ import annotations

import json
import os
import time

try:                                   # optional: pip install 'claimproof[aws]'
    import boto3
except ImportError:
    boto3 = None

from .base import BaseProvider, Embeddings, ModelRequest, ModelResponse, ProviderError, adapter, parse_json


@adapter("bedrock")
class Bedrock(BaseProvider):
    adapter = "bedrock"

    def __init__(self, name, cfg):
        super().__init__(name, cfg)
        self.aws_region = cfg.get("aws_region") or os.getenv("AWS_REGION", "ap-south-1")
        self._client = None

    def configured(self) -> bool:
        return bool(self.cfg.get("access_key_id") or os.getenv("AWS_ACCESS_KEY_ID") or os.getenv("AWS_PROFILE")
                    or os.getenv("AWS_BEARER_TOKEN_BEDROCK"))

    def session_kwargs(self) -> dict:
        kw = {"region_name": self.aws_region}
        if self.cfg.get("access_key_id") and self.cfg.get("secret_access_key"):
            kw.update(aws_access_key_id=self.cfg["access_key_id"], aws_secret_access_key=self.cfg["secret_access_key"])
            if self.cfg.get("session_token"):
                kw["aws_session_token"] = self.cfg["session_token"]
        return kw

    def client(self, service: str = "bedrock-runtime"):
        if boto3 is None:
            raise ProviderError("AWS Bedrock needs the boto3 package (pip install 'claimproof[aws]')")
        if service != "bedrock-runtime":
            return boto3.client(service, **self.session_kwargs())
        if self._client is None:
            self._client = boto3.client("bedrock-runtime", **self.session_kwargs())
        return self._client

    def endpoint(self) -> str:
        return f"https://bedrock-runtime.{self.aws_region}.amazonaws.com/model/{self.model}/converse"

    def embed(self, texts: list[str], *, model: str, dims: int | None, kind: str) -> Embeddings:
        """Amazon Titan Text Embeddings v2 (one text per call; 256, 512 or 1024 dimensions)."""
        out, tokens = [], 0
        for t in texts:
            body = {"inputText": t[:30000], **({"dimensions": dims} if dims else {}), "normalize": True}
            try:
                r = self.client().invoke_model(modelId=model, body=json.dumps(body), contentType="application/json", accept="application/json")
            except Exception as e:
                raise ProviderError(f"{self.name}: embed: {e}") from e
            j = json.loads(r["body"].read())
            out.append(j["embedding"])
            tokens += int(j.get("inputTextTokenCount", 0))
        return Embeddings(vectors=out, input_tokens=tokens, model=model)

    def generate(self, req: ModelRequest) -> ModelResponse:
        content = []
        for im in req.images:
            content.append({"image": {"format": im.mime.split("/")[-1].replace("jpg", "jpeg"), "source": {"bytes": im.data}}})
        content.append({"text": req.prompt + ("\nReturn only JSON." if req.want_json else "")})
        kw = {"modelId": self.model, "messages": [{"role": "user", "content": content}],
              "inferenceConfig": {"maxTokens": req.max_tokens, "temperature": req.temperature}}
        if req.system:
            kw["system"] = [{"text": req.system}]
        t0 = time.time()
        try:
            r = self.client().converse(**kw)
        except Exception as e:
            name = type(e).__name__
            raise ProviderError(f"{self.name}: {e}", retryable=name in ("ThrottlingException", "ServiceUnavailableException", "ModelTimeoutException", "EndpointConnectionError")) from e
        text = "".join(b.get("text", "") for b in r["output"]["message"]["content"])
        u = r.get("usage", {})
        tin, tout = int(u.get("inputTokens", 0)), int(u.get("outputTokens", 0))
        return ModelResponse(text=text, data=parse_json(text) if req.want_json else None, input_tokens=tin, output_tokens=tout,
                             provider=self.name, model=self.model, latency_ms=int((time.time() - t0) * 1000), cost_inr=self.cost(tin, tout))
