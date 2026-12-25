"""The application database.

  engine.py    engine, sessions, and the live / evaluation data scopes
  migrate.py   creating and upgrading the schema (also `python -m app.db migrate`)

Everything is re-exported here, so callers keep importing from `app.db`."""
from .engine import (
                     DATA,
                     EVAL_PREFIX,
                     EVAL_SCHEMA,
                     Base,
                     SessionLocal,
                     current_scope,
                     engine,
                     eval_engine,
                     get_db,
                     now,
                     scope_for_id,
                     session,
                     use_scope,
)
from .migrate import migrate, move_eval_claims

__all__ = ["DATA", "EVAL_PREFIX", "EVAL_SCHEMA", "Base", "SessionLocal", "current_scope", "engine",
           "eval_engine", "get_db", "migrate", "move_eval_claims", "now", "scope_for_id", "session", "use_scope"]
