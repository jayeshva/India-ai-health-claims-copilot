"""The optional AI agent review: whether new live claims get one by default. Running it on one claim is
POST /api/claims/{pk}/agent-review; the agent itself is in app/agent."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..agent import settings
from ..agent.constants import MAX_TURNS
from ..agent.graph import NODES
from ..agent.prompts import PROMPT_VERSION
from ..agent.tools import TOOLS
from ..core import audit
from ..core.auth import actor

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.get("/settings")
def get_settings():
    return {**settings.get(), "engine": "langgraph", "nodes": NODES, "tools": list(TOOLS), "max_turns": MAX_TURNS,
            "prompt_version": PROMPT_VERSION}


class AgentSettingsIn(BaseModel):
    live_default: bool


@router.put("/settings")
def put_settings(body: AgentSettingsIn, x_officer: str = Depends(actor)):
    out = settings.put(body.live_default)
    audit.log("agent_settings_changed", actor=x_officer, detail=out)
    return out
