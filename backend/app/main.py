import logging
import os
import threading
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import celery_app, models  # noqa: F401  (celery_app: sends jobs to Redis when QUEUE_BACKEND=celery)
from .agent import review as agent_review  # noqa: F401  (agent_review handler)
from .api import agent as agent_api
from .api import ai, auth, claims, costs, dashboard, eval_hook, evals, observe, ops, policies, rules, users
from .api import chat as chat_api
from .api import starr as starr_api
from .api import storage as storage_api
from .config import get_settings
from .connectors import outbox  # noqa: F401  (job handlers)
from .connectors.starr_config import effective, sweep_due
from .core import storage
from .core.access import AccessMiddleware
from .core.auth import bootstrap_admin, ensure_demo_officers
from .core.jobs import enqueue, recover_stale, run_workers
from .core.scope import DataScopeMiddleware
from .db import migrate
from .evals import runner  # noqa: F401
from .pipeline import intake, process  # noqa: F401  (job handlers)
from .policies import pipeline as policy_pipeline  # noqa: F401  (policy_compile handler)
from .policies import vectors  # noqa: F401  (policy_index handler)
from .services.errors import ServiceError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
# The API's own documentation lives under /api, so the access guard covers it: administrators only, signed in.
app = FastAPI(title="ClaimProof", version="0.1.0", docs_url="/api/docs", redoc_url=None,
              openapi_url="/api/openapi.json", swagger_ui_oauth2_redirect_url=None)

app.add_middleware(AccessMiddleware)      # sign-in and roles for every /api request (see core/access.py)

app.add_middleware(DataScopeMiddleware)   # live vs evaluation claim data (see app/db.py)
# the web UI is served from the same origin (Vite proxy / nginx); cookies are not sent cross-origin
app.add_middleware(CORSMiddleware, allow_origins=[], allow_methods=["*"], allow_headers=["*"])



@app.exception_handler(ServiceError)
async def service_error(_: Request, e: ServiceError):
    """Use cases raise plain errors; the response is the same as an HTTPException's."""
    return JSONResponse({"detail": e.detail}, status_code=e.status)


for r in (auth.router, users.router, costs.router, dashboard.router, claims.router, eval_hook.router, evals.router, rules.router,
          ai.router, ops.router, observe.router, policies.router, storage_api.router, starr_api.router, chat_api.router, agent_api.router):
    app.include_router(r)


@app.on_event("startup")
def startup():
    s = get_settings()
    if s.deployed and not os.getenv("CREDENTIALS_KEY"):
        # a key file made inside a container is lost on restart, and with it every saved password and provider key
        raise RuntimeError("CREDENTIALS_KEY must be set on a deployed server (APP_ENV=production or Cloud Run). "
                           "Generate one: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"")
    if s.migrate_on_start:
        migrate()
        bootstrap_admin()
        ensure_demo_officers()
    if s.deployed and not s.cookie_secure:
        logging.warning("COOKIE_SECURE is false on a deployed server: set it to true when the site is served over HTTPS.")
    if not os.getenv("CREDENTIALS_KEY"):
        logging.warning("CREDENTIALS_KEY is not set: saved provider keys are encrypted with the local key file "
                        "storage/credentials.key. Set CREDENTIALS_KEY (a Fernet key) when deployed.")
    if s.queue_backend == "db" and s.run_worker_in_process:      # polling workers inside the API (no Redis)
        recover_stale(0)
        run_workers()   # follows Settings → Jobs
        threading.Thread(target=_scheduler, daemon=True).start()


def _scheduler():
    while True:
        time.sleep(60)
        try:
            if sweep_due():
                enqueue("core_sweep", {})
            recover_stale(15)
        except Exception:
            logging.exception("scheduler")


@app.get("/api/health")
def health():
    s = get_settings()
    return {"ok": True, "eval_api": effective()["eval_hook"], "storage": storage.store().backend, "queue": s.queue_backend,
            "environment": "deployed" if s.deployed else "local",
            "database": "postgres"}
