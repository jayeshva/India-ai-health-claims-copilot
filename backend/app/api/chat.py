"""Officer assistant routes. The assistant itself is in app/assistant/."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..assistant import service
from ..core.auth import actor

router = APIRouter(prefix="/api/claims", tags=["chat"])


class ChatIn(BaseModel):
    question: str = ""
    mode: str = "ask"            # ask | draft
    action: str | None = None    # for a draft: approve | query | reject | override


@router.get("/{pk}/chat")
def history(pk: str):
    return service.history(pk)


@router.post("/{pk}/chat")
def ask(pk: str, body: ChatIn, who: str = Depends(actor)):
    return service.ask(pk, body.question, body.mode, body.action, who)
