"""Provider contract. Every vendor adapter takes a ModelRequest and returns a ModelResponse,
so nothing outside ai/ can tell which model did the work."""
from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from ...core.registry import Registry


@dataclass
class ImagePart:
    data: bytes
    mime: str = "image/png"

    def b64(self) -> str:
        return base64.b64encode(self.data).decode()


@dataclass
class ModelRequest:
    task: str
    prompt: str
    system: str | None = None
    images: list[ImagePart] = field(default_factory=list)
    want_json: bool = True
    max_tokens: int = 4096
    temperature: float = 0.0


@dataclass
class ModelResponse:
    text: str
    data: Any = None
    input_tokens: int = 0
    output_tokens: int = 0
    provider: str = ""
    model: str = ""
    latency_ms: int = 0
    cost_inr: float = 0.0
    cached: bool = False


@dataclass
class Embeddings:
    vectors: list[list[float]]
    input_tokens: int = 0
    model: str = ""


class ProviderError(Exception):
    def __init__(self, msg: str, retryable: bool = True):
        super().__init__(msg)
        self.retryable = retryable


class Provider(Protocol):
    name: str
    adapter: str
    model: str
    region: str
    capabilities: set[str]

    def generate(self, req: ModelRequest) -> ModelResponse: ...


ADAPTERS: Registry[type] = Registry("provider adapter")
adapter = ADAPTERS.register


def parse_json(text: str) -> Any:
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start = min([i for i in (t.find("{"), t.find("[")) if i >= 0], default=-1)
        if start < 0:
            raise
        # the first complete JSON value, ignoring anything after it: a model sometimes sends two objects, one per line
        # ("Extra data: line 2 column 1"), or adds a sentence after the JSON
        return json.JSONDecoder().raw_decode(t[start:])[0]


class BaseProvider:
    adapter = "base"

    def __init__(self, name: str, cfg: dict):
        self.name = name
        self.cfg = cfg
        self.model = cfg.get("model", "")
        self.region = cfg.get("region", "unknown")
        self.capabilities = set(cfg.get("capabilities", ["text", "vision", "json"]))
        self.price_in = float(cfg.get("inr_per_1m_input", 0))
        self.price_out = float(cfg.get("inr_per_1m_output", 0))
        self.timeout = float(cfg.get("timeout_s", 120))

    def cost(self, tin: int, tout: int) -> float:
        return round(tin / 1e6 * self.price_in + tout / 1e6 * self.price_out, 4)

    def describe(self) -> dict:
        return {"name": self.name, "adapter": self.adapter, "model": self.model, "region": self.region,
                "capabilities": sorted(self.capabilities), "configured": self.configured()}

    def configured(self) -> bool:
        return True

    def endpoint(self) -> str:
        """The URL a call goes to, for the event log."""
        return f"{self.adapter}:{self.model}"

    def embed(self, texts: list[str], *, model: str, dims: int | None, kind: str) -> Embeddings:
        """Vectors for texts. kind is 'document' (indexing) or 'query' (searching): some models embed them differently."""
        raise ProviderError(f"{self.name}: the {self.adapter} adapter has no embeddings", retryable=False)
