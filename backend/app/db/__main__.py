"""python -m app.db migrate: create or upgrade the tables, then the first administrator."""
import sys

import app.models  # noqa: F401  (every table must be registered before create_all)
from app.core.auth import bootstrap_admin, ensure_demo_officers
from app.db import migrate

if __name__ == "__main__":
    if sys.argv[1:] != ["migrate"]:
        sys.exit("usage: python -m app.db migrate")
    changes = migrate()
    bootstrap_admin()
    ensure_demo_officers()
    print("database ready" + (": " + "; ".join(changes) if changes else ", nothing to change"))
