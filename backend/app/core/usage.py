from ..db import session
from ..models import AICall
from . import trace


def record_ai_call(d: dict) -> None:
    c = trace.current()
    with session() as s:
        s.add(AICall(claim_pk=c.get("claim_pk"), step=c.get("step"),
                     **{k: d.get(k) for k in ("claim_id", "task", "provider", "model", "profile", "prompt_version",
                                               "input_tokens", "output_tokens", "cost_inr", "latency_ms", "status", "error")}))
    st = d.get("status")
    what = {"ok": "answered", "cache": "served from cache", "error": "call failed", "invalid": "returned invalid output"}.get(st, st)
    trace.log("ai", f"{d.get('task')} · {d.get('provider')}/{d.get('model')} {what}",
              level="info" if st in ("ok", "cache") else "warn",
              data={k: d.get(k) for k in ("provider", "model", "profile", "prompt_version", "input_tokens", "output_tokens", "status", "error")}
              | ({"page": c.get("page")} if c.get("page") else {}) | ({"http": d["http"]} if d.get("http") else {}),
              duration_ms=d.get("latency_ms"), cost_inr=d.get("cost_inr"))
