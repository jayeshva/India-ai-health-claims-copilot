"""Runtime settings. Everything environment-specific lives here, read from env or .env."""
import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(REPO_ROOT / ".env", ".env"), extra="ignore")

    # local (developer machine) | production (deployed: local disk storage is not offered). Cloud Run is always deployed.
    app_env: str = "local"

    @property
    def deployed(self) -> bool:
        return self.app_env.lower() in ("production", "prod", "deployed") or bool(os.getenv("K_SERVICE"))

    # PostgreSQL is the only database (make infra starts one on port 5433); tests use a throw-away database on it
    database_url: str = "postgresql+psycopg://claimproof:claimproof@localhost:5433/claimproof"
    redis_url: str = "redis://localhost:6380/0"
    db_pool_size: int = 10                    # per process; keep (instances x processes x pool) under the DB connection limit
    db_max_overflow: int = 20
    migrate_on_start: bool = True             # the API creates / upgrades tables on start (locked, so safe with many)
    queue_backend: str = "db"            # db (default: Postgres is the queue, no Redis) | celery (Redis, for high volume)
    storage_backend: str = "local"            # local | gcs
    storage_dir: Path = REPO_ROOT / "storage" / "files"
    gcs_bucket: str = ""

    config_dir: Path = BACKEND_ROOT / "config"       # AI profiles, rule versions, policy wording
    dataset_dir: Path = REPO_ROOT / "data" / "pack"
    reports_dir: Path = REPO_ROOT / "evals" / "reports"

    public_base_url: str = "http://localhost:8000"
    enable_eval_api: bool = False
    # the first administrator, created on an empty database. No password in code: ADMIN_PASSWORD, or a random one
    # written once to the server log. Either way it must be replaced at the first sign-in.
    admin_email: str = "admin@claimproof.com"
    admin_password: str = ""
    # shared test logins officer1..5@claimproof.com (README): DEMO_OFFICERS=true and DEMO_OFFICER_PASSWORD, a pattern
    # where {n} is the officer's number, e.g. Officer{n}@demo
    demo_officers: bool = False
    demo_officer_password: str = ""
    run_worker_in_process: bool = False       # only for QUEUE_BACKEND=db: polling worker threads inside the API
    worker_concurrency: int = 4

    # auth: sessions are server-side; the browser holds an httpOnly cookie
    session_hours: int = 12
    cookie_secure: bool = False               # set true behind HTTPS

    ai_profile: str = "default"
    admin_token: str = ""                     # if set, settings changes need header X-Admin-Token

    # Starr core (SOAP)
    # set in .env (CORE_URL, CORE_USERNAME, CORE_PASSWORD); Settings → Starr core can override them, saved in the database
    core_url: str = ""
    core_username: str = ""
    core_password: str = ""
    core_session_max_calls: int = 22
    core_session_max_seconds: int = 270

    # eval hook download guard
    max_download_mb: int = 25
    max_pages_per_claim: int = 80


def _load_dotenv() -> None:
    """Profiles and connections read os.environ, so put .env values there too (real env vars win)."""
    p = REPO_ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.split(" #", 1)[0].strip().strip('"').strip("'")
        if v:
            os.environ.setdefault(k.strip(), v)


@lru_cache
def get_settings() -> Settings:
    _load_dotenv()
    return Settings()
