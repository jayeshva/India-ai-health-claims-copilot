"""Evaluation runs and their cases (the claims themselves live in the eval scope)."""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, now


class EvalRun(Base):
    __tablename__ = "eval_runs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(60))
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    profile: Mapped[str] = mapped_column(String(60))
    pack_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fresh: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=False)   # model calls bypassed the cache
    agent_review: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=False)   # also score the AI agent
    status: Mapped[str] = mapped_column(String(20), default="queued")
    total: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[int] = mapped_column(Integer, default=0)
    metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EvalCase(Base):
    __tablename__ = "eval_cases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("eval_runs.id", ondelete="CASCADE"), index=True)
    claim_id: Mapped[str] = mapped_column(String(64))
    claim_pk: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    expected: Mapped[dict] = mapped_column(JSON)
    got: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    scores: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    cost_inr: Mapped[float] = mapped_column(Float, default=0)
    agent_got: Mapped[dict | None] = mapped_column(JSON, nullable=True)      # the AI agent's answer, when the run asked for it
    agent_scores: Mapped[dict | None] = mapped_column(JSON, nullable=True)
