"""Schema creation and upgrades: additive and idempotent, run once per release (`python -m app.db migrate`)
and, unless MIGRATE_ON_START=false, when the API starts. A Postgres advisory lock serialises parallel runs."""
import logging

from sqlalchemy import inspect, text

from .engine import DATA, EVAL_PREFIX, EVAL_SCHEMA, Base, engine, eval_engine

log = logging.getLogger("migrate")


def _data_tables():
    return [t for t in Base.metadata.sorted_tables if t.schema == DATA]


def migrate() -> list[str]:
    """Create tables (default schema, plus the claim-data tables again in the `evals` schema), then add any column a
    model has that the database lacks, then move evaluation claims still in the live tables to the eval tables.
    Additive and idempotent, so it is safe on every start. It holds a Postgres advisory lock, so several servers
    starting at once (Cloud Run, docker compose) run it one after another, never together."""
    with engine.connect() as lock:
        lock.execute(text("SELECT pg_advisory_lock(727001)"))
        try:
            return _migrate()
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(727001)"))
            lock.commit()


VECTOR_TABLE = "policy_chunks"


def _vector_extension() -> bool:
    """The policy vector store needs pgvector. Without it the app still runs: policy search falls back to keywords."""
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        return True
    except Exception as e:
        log.warning("pgvector is not available (%s): the policy vector store is off. Use the pgvector Postgres image "
                    "(docker compose build postgres) or, on Cloud SQL, it is built in.", str(e).splitlines()[0])
        return False


def _migrate() -> list[str]:
    with engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {EVAL_SCHEMA}"))
    vec = _vector_extension()
    live_tables = [t for t in Base.metadata.sorted_tables if vec or t.name != VECTOR_TABLE]
    Base.metadata.create_all(engine, tables=live_tables)
    Base.metadata.create_all(eval_engine, tables=_data_tables())
    added = []
    targets = [(t, None) for t in live_tables] + [(t, EVAL_SCHEMA) for t in _data_tables()]
    with engine.begin() as conn:
        insp = inspect(conn)
        for table, schema in targets:
            have = {c["name"] for c in insp.get_columns(table.name, schema=schema)}
            for col in table.columns:
                if col.name not in have:
                    ddl = col.type.compile(dialect=engine.dialect)
                    q = f"{schema}.{table.name}" if schema else table.name
                    conn.execute(text(f'ALTER TABLE {q} ADD COLUMN {col.name} {ddl}'))
                    added.append(f"{q}.{col.name}")
    # change request M7: claim types are inpatient | daycare. Claims stored before said "hospitalisation".
    with engine.begin() as conn:
        for q in ("claims", f"{EVAL_SCHEMA}.claims"):
            n = conn.execute(text(f"UPDATE {q} SET claim_type = 'inpatient' WHERE claim_type = 'hospitalisation'")).rowcount
            if n:
                added.append(f"{q}: {n} claim type(s) hospitalisation -> inpatient")
    moved = move_eval_claims()
    if moved:
        added.append(f"moved {moved} evaluation claim(s) to the {EVAL_SCHEMA} tables")
    return added


def move_eval_claims() -> int:
    """One-time clean-up: evaluation claims made before the split were stored with the live claims. Copy each one,
    with everything that hangs off it, into the eval tables under a new "ev" id, point its eval case at it, then
    delete the live copy. Integer ids are reassigned; string ids get the new prefix."""
    live, ev = "public", EVAL_SCHEMA
    with engine.begin() as conn:
        pks = [r[0] for r in conn.execute(text("SELECT id FROM claims WHERE source = 'eval_run'"))]
    if not pks:
        return 0
    by_name = {t.name: t for t in _data_tables()}

    def cols(name, skip=()):
        return [c.name for c in by_name[name].columns if c.name not in skip]

    def ren(expr):          # old 16-hex pk at the start of a value -> "ev" + first 14 hex
        return f"'{EVAL_PREFIX}' || substr({expr}, 1, 14) || substr({expr}, 17)"

    plans = {   # table: (where-clause on the live table, {column: new-value expression}, columns to leave out)
        "claims": ("id = :pk", {"id": ren("id")}, ()),
        "files": ("claim_pk = :pk", {"id": ren("id"), "claim_pk": ren("claim_pk")}, ()),
        "pages": ("claim_pk = :pk", {"id": ren("id"), "file_id": ren("file_id"), "claim_pk": ren("claim_pk")}, ()),
        "step_runs": ("claim_pk = :pk", {"claim_pk": ren("claim_pk")}, ("id",)),
        "decisions": ("claim_pk = :pk", {"claim_pk": ren("claim_pk")}, ("id",)),
        "fingerprints": ("claim_pk = :pk", {"claim_pk": ren("claim_pk")}, ("id",)),
        "event_logs": ("claim_pk = :pk", {"claim_pk": ren("claim_pk")}, ("id",)),
        "ai_calls": ("claim_pk = :pk", {"claim_pk": ren("claim_pk")}, ("id",)),
    }
    for name, (where, sub, skip) in plans.items():
        pk_col = by_name[name].primary_key.columns.values()[0]
        if pk_col.autoincrement is True or (pk_col.type.python_type is int and name != "claims"):
            skip = tuple(set(skip) | {pk_col.name})
        plans[name] = (where, sub, skip)
    order = ["claims", "files", "pages", "step_runs", "decisions", "fingerprints", "event_logs", "ai_calls"]
    for pk in pks:
        with engine.begin() as conn:
            for name in order:
                where, sub, skip = plans[name]
                c = cols(name, skip)
                sel = ", ".join(sub.get(x, x) for x in c)
                conn.execute(text(f"INSERT INTO {ev}.{name} ({', '.join(c)}) SELECT {sel} FROM {live}.{name} WHERE {where}"), {"pk": pk})
            new = EVAL_PREFIX + pk[:14]
            conn.execute(text("UPDATE eval_cases SET claim_pk = :new WHERE claim_pk = :pk"), {"new": new, "pk": pk})
            for name in reversed(order):
                conn.execute(text(f"DELETE FROM {live}.{name} WHERE {plans[name][0]}"), {"pk": pk})
    return len(pks)
