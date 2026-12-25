"""Ask the assistant about one claim, or have it draft the officer's message. One grounded model call per question,
costed against the claim and written to the audit trail. Read-only: it never changes the claim."""
from __future__ import annotations

import time

from sqlalchemy import select

from ..ai.gateway import get_gateway
from ..ai.providers.base import ModelRequest
from ..core import audit, trace
from ..db import session
from ..models import ChatMessage, Claim
from ..services.errors import BadRequest, Conflict, NotFound
from . import citations
from .grounding import claim_record
from .constants import ACTIONS, HISTORY_TURNS
from .prompts import DRAFT, PROMPT_VERSION, SYSTEM


def message(m: ChatMessage) -> dict:
    return {"id": m.id, "role": m.role, "author": m.author, "mode": m.mode, "content": m.content, "citations": m.citations or [],
            "draft": m.draft, "provider": m.provider, "model": m.model, "cost_inr": m.cost_inr, "latency_ms": m.latency_ms,
            "error": m.error, "at": m.created_at.isoformat()}


def history(pk: str) -> dict:
    with session() as s:
        if not s.get(Claim, pk):
            raise NotFound("claim not found")
        rows = s.execute(select(ChatMessage).where(ChatMessage.claim_pk == pk).order_by(ChatMessage.id)).scalars().all()
        return {"messages": [message(m) for m in rows]}


def ask(pk: str, question: str, mode: str, action: str | None, who: str) -> dict:
    mode = "draft" if mode == "draft" else "ask"
    if mode == "draft" and action not in ACTIONS:
        raise BadRequest("choose the action to draft a message for")
    question = question.strip() if mode == "ask" else f"Draft my message to {ACTIONS[action]}."
    if mode == "ask" and not 2 <= len(question) <= 1000:
        raise BadRequest("ask a question of 2 to 1000 characters")
    with session() as s:
        c = s.get(Claim, pk)
        if not c:
            raise NotFound("claim not found")
        if not c.adjudication:
            raise Conflict("the assistant is available once the claim has been processed")
        record, page_refs, clause_refs = claim_record(s, c, question if mode == "ask" else None)
        past = s.execute(select(ChatMessage).where(ChatMessage.claim_pk == pk, ChatMessage.error.is_(None))
                         .order_by(ChatMessage.id.desc()).limit(HISTORY_TURNS * 2)).scalars().all()[::-1]
        profile, claim_id = c.profile, c.claim_id
        s.add(ChatMessage(claim_pk=pk, role="user", author=who, mode=mode, content=question,
                          draft={"action": action} if mode == "draft" else None))
    convo = "\n".join(f"{'OFFICER' if m.role == 'user' else 'ASSISTANT'}: {m.content}" for m in past)
    prompt = (f"CLAIM RECORD (JSON):\n{record}\n\n" + (f"CONVERSATION SO FAR:\n{convo}\n\n" if convo else "")
              + (f"OFFICER: {question}" if mode == "ask" else DRAFT.format(action=ACTIONS[action])))

    def validate(data):
        if not isinstance(data, dict) or not str(data.get("answer", "")).strip():
            raise ValueError("no answer")
        if mode == "draft" and not str(data.get("draft", "")).strip():
            raise ValueError("no draft")
        return data

    t0 = time.time()
    answer, cites, draft, err, resp = "", [], None, None, None
    try:
        with trace.bind(claim_pk=pk, step="chat"):
            resp, data = get_gateway(profile).run(ModelRequest(task="officer_chat", system=SYSTEM, prompt=prompt, max_tokens=1500),
                                                  prompt_version=PROMPT_VERSION, validate=validate, claim_id=claim_id)
        answer, cites = citations.check(str(data["answer"]), page_refs, clause_refs)
        if mode == "draft":
            draft = {"action": action, "text": citations.strip_all(str(data["draft"]))[:500]}
    except Exception as e:
        err = f"{type(e).__name__}: {e}"[:500]
        answer = "Sorry, the assistant could not answer just now. Try again in a moment."
    with session() as s:
        m = ChatMessage(claim_pk=pk, role="assistant", author=f"{resp.provider}/{resp.model}" if resp else "assistant", mode=mode,
                        content=answer, citations=cites, draft=draft, provider=resp.provider if resp else None,
                        model=resp.model if resp else None, cost_inr=resp.cost_inr if resp else 0,
                        latency_ms=int((time.time() - t0) * 1000), error=err)
        s.add(m)
        s.flush()
        out = message(m)
    audit.log("officer_chat", actor=who, claim_pk=pk, detail={"mode": mode, "action": action, "question": question[:300],
                                                              "citations": [x["ref"] for x in cites], "error": err})
    return out
