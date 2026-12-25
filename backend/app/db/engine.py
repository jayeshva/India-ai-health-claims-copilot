"""Engine, sessions and the live / evaluation data scopes.

Two data scopes share one database:
  live   real claims (the officers' work)                  tables in the default schema
  eval   claims created by evaluation runs                  the same tables in the `evals` schema
Claim-data tables (claims, files, pages, step runs, decisions, fingerprints, event logs, model calls, audit events)
are declared with the symbolic schema DATA; each session maps it to the right real schema for the current scope.
Everything else (users, settings, jobs, eval_runs/eval_cases, policies, outbox) lives only in the default schema.
Evaluation claim ids start with "ev", so any request about one is routed to the eval scope automatically.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from ..config import get_settings

_s = get_settings()
if not _s.database_url.startswith("postgresql"):
    raise RuntimeError(f"DATABASE_URL must be a PostgreSQL URL (postgresql+psycopg://...), got {_s.database_url.split(':')[0]}:")

DATA = "claimdata"                 # symbolic schema of the claim-data tables
EVAL_SCHEMA = "evals"
EVAL_PREFIX = "ev"                 # evaluation claim ids start with this (live ids are hex, so they never do)

engine = create_engine(
    _s.database_url,
    execution_options={"schema_translate_map": {DATA: None}},
    # Postgres sessions run in UTC so timestamps read back the same everywhere (the audit hash depends on it)
    connect_args={"options": "-c timezone=UTC"},
    pool_pre_ping=True,
    # every API instance and every worker process has its own pool: size it per role (DB_POOL_SIZE / DB_MAX_OVERFLOW)
    pool_size=_s.db_pool_size, max_overflow=_s.db_max_overflow,
)

eval_engine = engine.execution_options(schema_translate_map={DATA: EVAL_SCHEMA})
SessionLocal = sessionmaker(expire_on_commit=False)

_scope: ContextVar[str] = ContextVar("data_scope", default="live")


def current_scope() -> str:
    return _scope.get()


@contextmanager
def use_scope(name: str):
    """Run a block against the live or the eval claim data."""
    tok = _scope.set(name)
    try:
        yield
    finally:
        _scope.reset(tok)


def scope_for_id(value: str | None) -> str:
    return "eval" if value and value.startswith(EVAL_PREFIX) else "live"


def _bind():
    return eval_engine if _scope.get() == "eval" else engine


class Base(DeclarativeBase):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc)


@contextmanager
def session():
    s = SessionLocal(bind=_bind())
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def get_db():
    s = SessionLocal(bind=_bind())
    try:
        yield s
    finally:
        s.close()

