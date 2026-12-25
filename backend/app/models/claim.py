"""A claim and everything read or decided about it: files, pages, step runs, decisions, duplicate-page fingerprints, the officer chat. Claim-data tables (schema DATA: live or eval scope)."""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import DATA, Base, now


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = {"schema": DATA}
    id: Mapped[str] = mapped_column(String(64), primary_key=True)          # internal id
    claim_id: Mapped[str] = mapped_column(String(64), index=True)          # insurer claim id (may repeat across eval runs)
    policy_number: Mapped[str] = mapped_column(String(64), index=True)
    claim_type: Mapped[str] = mapped_column(String(40), default="inpatient")   # inpatient | daycare, from the documents
    network: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    network_source: Mapped[str | None] = mapped_column(String(20), nullable=True)  # intake | officer | hospital list
    source: Mapped[str] = mapped_column(String(20), default="upload")       # upload | eval_hook | eval_run | dataset
    eval_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")       # queued|processing|ready|failed|decided
    stage: Mapped[str | None] = mapped_column(String(40), nullable=True)
    progress: Mapped[float] = mapped_column(Float, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    profile: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pack_version: Mapped[str | None] = mapped_column(String(40), nullable=True)  # pin a rule version (eval/replay)

    facts: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    policy: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    fraud: Mapped[list | None] = mapped_column(JSON, nullable=True)
    adjudication: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    stress: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)         # eval-hook shaped result

    recommendation: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payable_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_billed: Mapped[float | None] = mapped_column(Float, nullable=True)
    patient_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    plan: Mapped[str | None] = mapped_column(String(20), nullable=True)
    flags: Mapped[list | None] = mapped_column(JSON, nullable=True)
    cost_inr: Mapped[float] = mapped_column(Float, default=0)
    # optional AI agent review: a second, independent assessment by a tool-using model, kept beside the pipeline's
    # result for comparison. It never changes the recommendation, the payable or the eval-hook result.
    agent_review: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    agent: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    files: Mapped[list["File"]] = relationship(back_populates="claim", cascade="all, delete-orphan", order_by="File.position")
    steps: Mapped[list["StepRun"]] = relationship(cascade="all, delete-orphan", order_by="StepRun.seq")


class File(Base):
    __tablename__ = "files"
    __table_args__ = {"schema": DATA}
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    claim_pk: Mapped[str] = mapped_column(ForeignKey(f"{DATA}.claims.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    filename: Mapped[str] = mapped_column(String(255))
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    mime: Mapped[str] = mapped_column(String(80))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(Text)
    size: Mapped[int] = mapped_column(Integer, default=0)
    claim: Mapped[Claim] = relationship(back_populates="files")
    pages: Mapped[list["Page"]] = relationship(cascade="all, delete-orphan", order_by="Page.page_no")


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = {"schema": DATA}
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    file_id: Mapped[str] = mapped_column(ForeignKey(f"{DATA}.files.id", ondelete="CASCADE"), index=True)
    claim_pk: Mapped[str] = mapped_column(String(64), index=True)
    page_no: Mapped[int] = mapped_column(Integer)
    image_key: Mapped[str] = mapped_column(Text)
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    phash: Mapped[str] = mapped_column(String(32), index=True)
    page_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    reading: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reader: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class StepRun(Base):
    __tablename__ = "step_runs"
    __table_args__ = {"schema": DATA}
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_pk: Mapped[str] = mapped_column(ForeignKey(f"{DATA}.claims.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    step: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="pending")   # pending|running|done|failed|skipped|needs_officer
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    cost_inr: Mapped[float] = mapped_column(Float, default=0)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Decision(Base):
    """Versioned. An override creates a new version; nothing is erased."""
    __tablename__ = "decisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_pk: Mapped[str] = mapped_column(ForeignKey(f"{DATA}.claims.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String(80))                    # 'system' or officer id
    kind: Mapped[str] = mapped_column(String(20))                     # recommendation|approve|override|query|reject
    decision: Mapped[str] = mapped_column(String(20))
    payable_amount: Mapped[float] = mapped_column(Float)
    system_decision: Mapped[str | None] = mapped_column(String(20), nullable=True)
    system_payable: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    pack: Mapped[str | None] = mapped_column(String(80), nullable=True)
    profile: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("claim_pk", "version"), {"schema": DATA})


class Fingerprint(Base):
    """Cross-claim index used by duplicate_bill."""
    __tablename__ = "fingerprints"
    __table_args__ = {"schema": DATA}
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_pk: Mapped[str] = mapped_column(String(64), index=True)
    claim_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)          # file_sha|page_sha|page_phash|bill_no|bill_content
    value: Mapped[str] = mapped_column(String(300), index=True)
    page_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scope: Mapped[str] = mapped_column(String(64), default="live", index=True)   # live | eval run id
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ChatMessage(Base):
    """The officer assistant conversation for one claim (questions and grounded answers). Read-only help:
    it never changes a decision. Kept with the claim data, so evaluation claims keep theirs apart."""
    __tablename__ = "chat_messages"
    __table_args__ = {"schema": DATA}
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_pk: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(12))                    # user | assistant
    author: Mapped[str] = mapped_column(String(200))                 # officer email, or the model for answers
    mode: Mapped[str] = mapped_column(String(20), default="ask")     # ask | draft
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list | None] = mapped_column(JSON, nullable=True)
    draft: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # {"action", "text"} for a drafted decision message
    provider: Mapped[str | None] = mapped_column(String(60), nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    cost_inr: Mapped[float] = mapped_column(Float, default=0)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
