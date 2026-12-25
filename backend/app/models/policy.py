"""Uploaded policy documents and the compile runs that turn them into rule versions."""
from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from ..db import Base, now


class PolicyDocument(Base):
    """An uploaded policy wording. Versioned per plan; the file is never changed after upload."""
    __tablename__ = "policy_documents"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    plan: Mapped[str] = mapped_column(String(20), index=True)
    claim_type: Mapped[str] = mapped_column(String(40), default="hospitalisation")
    doc_version: Mapped[int] = mapped_column(Integer)                       # 1, 2, 3 per plan
    filename: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(80), default="application/pdf")
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size: Mapped[int] = mapped_column(Integer, default=0)
    pages: Mapped[int] = mapped_column(Integer, default=0)
    storage_backend: Mapped[str] = mapped_column(String(20))                 # local | gcs (where this file lives)
    storage_bucket: Mapped[str | None] = mapped_column(String(200), nullable=True)
    storage_key: Mapped[str] = mapped_column(Text)
    effective_from: Mapped[str | None] = mapped_column(String(10), nullable=True)   # ISO date for the compiled pack
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    uploaded_by: Mapped[str] = mapped_column(String(80), default="system")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("plan", "doc_version"),)


class CompileRun(Base):
    """One pass of the policy compile pipeline over one document. Runs started together share a group."""
    __tablename__ = "compile_runs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("policy_documents.id", ondelete="CASCADE"), index=True)
    plan: Mapped[str] = mapped_column(String(20), index=True)
    mode: Mapped[str] = mapped_column(String(20), default="auto")           # auto | pattern | llm
    status: Mapped[str] = mapped_column(String(20), default="queued")       # queued|running|review|unchanged|published|discarded|failed
    steps: Mapped[list | None] = mapped_column(JSON, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    job_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(80), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Embedding(TypeDecorator):
    """A pgvector `vector`, read back as a list of floats. Untyped (no fixed dimension), so the embedding model can
    change: rows carry their model and are re-indexed."""
    impl = Vector
    cache_ok = True

    def process_result_value(self, value, dialect):
        return None if value is None else [float(x) for x in value]


class PolicyChunk(Base):
    """The policy vector store: every clause (or a window of a long clause) of every policy wording and rule version,
    with its embedding. Dated by the rules it belongs to, so a search can ask for what was in force on a day."""
    __tablename__ = "policy_chunks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan: Mapped[str] = mapped_column(String(20), index=True)
    source: Mapped[str] = mapped_column(String(120), index=True)            # pack key, doc:<id> or wording:<plan>
    source_kind: Mapped[str] = mapped_column(String(20))                    # pack | document | wording
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    clause: Mapped[str | None] = mapped_column(String(20), nullable=True)
    part: Mapped[int] = mapped_column(Integer, default=0)                   # window number within a long clause
    text: Mapped[str] = mapped_column(Text)
    sha: Mapped[str] = mapped_column(String(64), index=True)                # of model + text: unchanged chunks are not re-embedded
    embed_model: Mapped[str] = mapped_column(String(120), index=True)
    dims: Mapped[int] = mapped_column(Integer)
    embedding = mapped_column(Embedding)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index("ix_policy_chunks_plan_model", "plan", "embed_model"),)
