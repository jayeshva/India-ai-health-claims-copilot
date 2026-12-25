"""Read one page through the AI gateway. The model classifies the page and fills a fixed
form, giving values exactly as printed plus a box for each; code validates the result."""
from __future__ import annotations

from ..ai.gateway import Gateway
from ..ai.providers.base import ImagePart, ModelRequest
from .prompts import LABEL_PROMPT, LABEL_PROMPT_VERSION, PROMPT, PROMPT_VERSION, SYSTEM
from .schema import PageReading, validate_reading

def read_page(gw: Gateway, image: bytes, *, mime: str = "image/jpeg", claim_id: str | None = None) -> tuple[PageReading, dict]:
    req = ModelRequest(task="read_page", system=SYSTEM, prompt=PROMPT, images=[ImagePart(image, mime)], max_tokens=8192)
    resp, reading = gw.run(req, prompt_version=PROMPT_VERSION, validate=validate_reading, claim_id=claim_id)
    meta = {"provider": resp.provider, "model": resp.model, "prompt_version": PROMPT_VERSION, "cached": resp.cached,
            "cost_inr": resp.cost_inr, "latency_ms": resp.latency_ms, "tokens": [resp.input_tokens, resp.output_tokens]}
    return reading, meta


def label_items(gw: Gateway, descriptions: list[str], categories: tuple[str, ...], claim_id: str | None = None) -> dict[int, str]:
    lines = "\n".join(f"{i}. {d}" for i, d in enumerate(descriptions))

    def validate(data):
        out = {}
        for x in data.get("labels", []):
            c = str(x.get("category", "")).strip()
            if c not in categories:
                raise ValueError(f"category {c!r} not allowed")
            out[int(x["i"])] = c
        return out

    req = ModelRequest(task="label_item", prompt=LABEL_PROMPT.format(cats=", ".join(categories), lines=lines), max_tokens=1024)
    _, labels = gw.run(req, prompt_version=LABEL_PROMPT_VERSION, validate=validate, claim_id=claim_id)
    return labels
