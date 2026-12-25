# Running ClaimProof: one command locally, the same build on Google Cloud

The same backend image runs on a laptop and on Google Cloud. What differs is only configuration (environment
variables and secrets), never code. Locally everything is one `docker compose up`. On Google Cloud the web app is
static files in a bucket behind Cloud CDN, and the backend runs on Cloud Run, all in **asia-south1 (Mumbai)**.

| | Local | Google Cloud |
|---|---|---|
| Start | `docker compose up --build` (or `make up`) → http://localhost:8080 | `make gcp-setup` once, then `make gcp-deploy` per release |
| Web app | nginx container (`claimproof-web:local`), forwards `/api` to the API | static files in a Cloud Storage bucket + Cloud CDN, no server |
| API, workers | containers from `claimproof-backend` | Cloud Run services from the **same image** |
| Database setup | `migrate` container, runs once then exits | `claimproof-migrate` Cloud Run job, before each release |
| Database | Postgres 16 container (port 5433) | Cloud SQL for PostgreSQL 16, private IP, failover |
| Job queue | the Postgres jobs table (no Redis) | the Cloud SQL jobs table (no Redis) |
| Files | `./storage` on disk | Cloud Storage bucket (local disk is refused when deployed) |
| Secrets | `storage/credentials.key`, `.env` | Secret Manager |
| Model access | your `gcloud auth application-default login`, mounted read-only | the service account (no key) |
| Address | http://localhost:8080 | https://your-domain, or https://IP.nip.io with no domain |

No local model server (Ollama) is part of either setup. The default AI profile is Vertex AI Gemini in asia-south1,
with Bedrock India as its fallback.

---

## 1. Local: one command

```bash
gcloud auth application-default login      # once, so the containers can call Vertex AI as you
docker compose up --build                  # or: make up   (make logs to follow, make down to stop)
```

Open http://localhost:8080 and sign in as `admin@claimproof.com` with `ADMIN_PASSWORD` from `.env`, or, if that is
empty, the one-time password printed by `docker compose logs migrate`.

What starts, in order: Postgres → `migrate` (creates the tables and the first administrator, then exits)
→ `api`, `worker-claims` (claims, policies, Starr), `worker-evals` → `web`.

- `.env` is optional. Without it, set up models in Settings.
- The from-source setup (`make infra` + `make api` / `worker` / `web`) uses the same database, `./storage` and
  `./config`, so you can switch between the two.
- Scale one queue: `docker compose up -d --scale worker-claims=3`.
- On Linux, run with `APP_UID=$(id -u)` so files in `./storage` stay owned by you.

---

## 2. Google Cloud architecture

```
                          Browser / evaluation harness
                                     │ HTTPS (Google-managed certificate)
                                     ▼
              ┌─────────────────────────────────────────────────┐
              │ External Application Load Balancer, one address │
              │   /api/*  → claimproof-api   (Cloud Armor)       │
              │   /*      → web bucket       (Cloud CDN)         │
              └──────────────┬───────────────────────┬──────────┘
                             │                       │
                 ┌───────────▼──────────┐   ┌────────▼─────────────────┐
                 │ Cloud Run            │   │ Cloud Storage            │
                 │ claimproof-api       │   │ PROJECT-claimproof-web   │
                 │ min 1, max 10        │   │ index.html + /assets     │
                 └──────┬───────────────┘   └──────────────────────────┘
                        │ Direct VPC egress (private ranges)
   ┌────────────────────┼──────────────────────────────────────────────────┐
   │ VPC claimproof-vpc │                                                  │
   │   ┌────────────────▼──────────────┐                                   │
   │   │ Cloud SQL Postgres 16         │  the data and the job queue       │
   │   └────────▲──────────────────────┘  (jobs table, SKIP LOCKED)        │
   │   ┌────────┴────────────────────────────────────────────────────────┐  │
   │   │ Cloud Run JOB claimproof-worker, on demand, no public access    │  │
   │   │  every queue; runs only while there is work, then stops         │  │
   │   │  started by the API when a job is queued and none is awake,     │  │
   │   │  and by Cloud Scheduler every 10 min (Starr sweep, retries)     │  │
   │   └─────────────────────────────────────────────────────────────────┘  │
   └───────────────────────────────────────────────────────────────────────┘
     Cloud Storage PROJECT-claimproof (files, page images, policy PDFs, rule versions, eval reports)
     Cloud Storage PROJECT-claimproof-pack (dev claim pack, mounted read-only at /data/pack)
     Vertex AI Gemini asia-south1 · Starr core SOAP (outbound HTTPS) · Secret Manager · Artifact Registry
```

### Why this shape
- **Static web app on a bucket and CDN.** No web server to run or scale. Hashed asset files are cached for a year,
  `index.html` is never cached, so a release shows at once. Older assets are kept, so a page already open keeps
  working during a release.
- **One load balancer address for the web app and the API.** The browser and the API share one origin, so the
  httpOnly session cookie works with no CORS. Firebase Hosting was ruled out: when it forwards to Cloud Run it drops
  every cookie except one named `__session`, which would break sign-in.
- **The API is reachable only through the load balancer** (ingress `internal-and-cloud-load-balancing`), so Cloud
  Armor applies to every request: sign-in is limited to 10 a minute per IP, the evaluation hook to 120.
- **Postgres is also the job queue; there is no Redis.** Every job is a row in the jobs table, the record behind
  the Logs page. Workers take jobs with `SELECT ... FOR UPDATE SKIP LOCKED`, so each job runs on exactly one worker,
  and each worker takes only its own queues. One worker per minute (chosen by a Postgres advisory lock) runs the
  Starr retry sweep and returns jobs left by a crashed worker. That removes a service to run, secure and pay for.
  At high volume, `QUEUE_BACKEND=celery` with Memorystore Redis is still supported, with no code change.
- **Workers separate from the API, evaluations separate from claims.** A deploy never interrupts a claim (tasks are
  acknowledged late and redelivered), and an evaluation run cannot slow real claims.
- **Database and queue on private IPs only.** They have no public address.
- **One service account, least privilege.** Vertex AI, its own bucket objects, its own three secrets, and signing
  upload URLs. No key files.

---

## 3. What makes the same build run in both places

These are in the code now, each driven by an environment variable:

| Need | How | Variable |
|---|---|---|
| Different roles from one image | `docker/start.sh`: `api`, `worker`, `migrate`, `all` (and `beat`, only with Celery) | first argument or `ROLE` |
| Cloud Run's port | API and web listen on `$PORT` (8080 on Cloud Run, 8000 / 80 locally) | `PORT` |
| Workers on Cloud Run services | workers answer health checks on `$PORT` when one is given | `PORT` |
| Queue | Postgres by default; Celery and Redis as an option | `QUEUE_BACKEND` (`db` or `celery`) |
| Queues per worker | `WORKER_QUEUES`, `WORKER_NAME` | |
| Database setup once | a `migrate` step before the app starts; also locked with a Postgres advisory lock, so parallel starts are safe | `MIGRATE_ON_START` |
| Connection limits | pool size per process | `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` |
| Web app with or without a proxy | nginx config written at start: forwards `/api` locally, static only on GCP | `API_UPSTREAM` |
| Large ZIP imports past Cloud Run's 32 MiB request limit | with Cloud Storage the browser uploads straight to the bucket with a signed URL; with local disk, in the request | storage setting |
| Safe deployed defaults | a deployed server refuses to start without `CREDENTIALS_KEY`, warns without `COOKIE_SECURE` | `APP_ENV`, Cloud Run |
| Storage | bucket from env until set in Settings → Storage; local disk refused when deployed | `STORAGE_BACKEND`, `GCS_BUCKET` |

---

## 4. Deploying to Google Cloud

```bash
cp deploy/gcp/config.env.example deploy/gcp/config.env     # set PROJECT_ID; DOMAIN optional
gcloud auth login && gcloud auth application-default login
make gcp-setup          # once: every resource below (Cloud SQL takes 10 to 15 minutes)
make gcp-deploy         # each release: build, migrate, deploy, publish the web app
```

`deploy/gcp/setup.sh` is safe to re-run: it creates only what is missing.

| Resource | Name | Notes |
|---|---|---|
| VPC, subnet, private range | `claimproof-vpc`, `claimproof-run` (10.10.0.0/24), `claimproof-psa` | Cloud Run reaches the database privately |
| Artifact Registry | `claimproof` | the backend image |
| Buckets | `-claimproof` (files, versioned, private), `-claimproof-pack` (dev pack, private), `-claimproof-web` (public, static site), `-claimproof-releases` (every web build, for rollback) | all in asia-south1 |
| Cloud SQL | `claimproof-pg` | Postgres 16, `db-custom-2-7680`, regional HA, no public IP, PITR, 14 backups, deletion protection |
| Secrets | `claimproof-database-url`, `claimproof-credentials-key` | generated, never printed |
| Service account | `claimproof-app` | Vertex AI user, its buckets, its secrets, signs its own upload URLs |
| Load balancer | `claimproof-ip`, `claimproof-cert-*`, `claimproof-lb`, `claimproof-armor` | HTTPS, HTTP→HTTPS redirect |

`deploy/gcp/deploy.sh`, for each release:
1. Cloud Build builds the backend image and the web app (`deploy/gcp/cloudbuild.yaml`), tagged with the time.
2. Runs the `claimproof-migrate` job and waits.
3. Deploys the worker job `claimproof-worker` and its 10-minute Cloud Scheduler trigger `claimproof-worker-tick`,
   then `claimproof-api`, and removes the old always-on worker services. With `WORKER_MODE=always` it deploys the
   always-on services `claimproof-worker-claims` and `claimproof-worker-evals` instead (the latter skipped with
   `EVAL_WORKERS=0`).
4. Publishes the web app to the web bucket (assets first, then `index.html`) and clears the CDN cache.
5. Creates or updates the load balancer routes, and sets the files bucket's CORS for direct ZIP uploads.

**Rollback:** `TAG=<earlier tag> make gcp-deploy` redeploys that build, backend and web app together. Migrations only
add tables and columns, so earlier code runs against the newer schema.

**No domain yet?** Leave `DOMAIN` empty: the site is `https://<ip>.nip.io` with a real certificate. Set a domain
later, re-run `setup.sh`, point the A record at the IP, then re-run `deploy.sh`.

### After the first deploy
1. Wait until the certificate is active (15 to 60 minutes), then open `https://<site>/api/health`: it should show
   `"environment": "deployed"`.
2. Sign in as `admin@claimproof.com` with the first password from Secret Manager
   (`gcloud secrets versions access latest --secret=claimproof-admin-password`) and **choose a new one** (asked at once).
3. Settings → Starr core integration: URL, username, password, **Test connection**. The public address is already
   the site's address.
4. Settings → Storage already shows the files bucket. Press Test.
5. Rules → Policy library → **Vector index → Re-index** once, so the officer assistant and the AI agent search the
   policy wording by meaning. The migration turns on the `vector` extension in Cloud SQL (pgvector is built in); if
   it cannot, search falls back to keywords and the index card says so.
6. Optional: Settings → AI agent, to run the AI agent review on every new claim (it is off by default; officers can
   still run it on one claim, and evaluation runs can include it).
7. Back up the credentials key outside GCP:
   `gcloud secrets versions access latest --secret=claimproof-credentials-key --project=PROJECT_ID`

---

## 5. Smoke test

1. Health shows deployed, with the database and queue OK.
2. Upload one claim. It reaches *Ready for review*, its page images open, and files appear under `files/` in the bucket.
3. Ask the claim assistant a question; the citations open the right page.
4. Approve with a message and submit. The Starr exchange shows in Logs and the outbox empties.
5. Import a ZIP over 32 MB. It uploads straight to storage, then imports.
6. **Evaluation hook, as the judges call it:** `POST https://<site>/api/eval/claims` returns a `status_url` on the
   same site, and GET on it works without signing in.
7. Run a 3-claim evaluation, with **Also run the AI agent** ticked. Its claims stay out of the real claim lists,
   and the run shows Pipeline vs AI agent.
8. Press **Run agent review** on one claim. The card shows the agent's answer beside the pipeline's.
9. Redeploy while a claim is processing. It still finishes.
10. An officer account sees only the officer screens.

---

## 6. Operations

- **Logs:** Cloud Run sends output to Cloud Logging. The app's own processing log, audit trail and model costs stay
  in the database and show in the UI.
- **Alerts to set up:** uptime of `/api/health`; API 5xx over 2 %; claims waiting over 20 for 10 minutes; more than
  3 failed claims in 15 minutes; Starr decisions unsent for 30 minutes; Cloud SQL CPU or disk over 80 %; a billing
  budget at 50 / 90 / 100 %.
- **Backups:** Cloud SQL point-in-time recovery (7 days) and 14 daily backups; bucket versioning and 30-day soft
  delete; the credentials key kept offline too. Test one restore before the demo.
- **Connections:** each API instance uses up to `API_DB_POOL + API_DB_OVERFLOW`, each worker up to 15. Keep the total
  under the Cloud SQL limit (check with `SHOW max_connections;`). Lower `API_MAX` or the pool if you add workers.
- **Workers on demand (default, `WORKER_MODE=on_demand`):** the worker is a Cloud Run job, billed only while it runs.
  - **Who starts it:** the API, when a job is queued and no worker is awake. At most one start is requested every
    45 seconds, so a ZIP of 50 claims wakes one worker. Cloud Scheduler also starts it every 10 minutes
    (`WORKER_TICK`) for the Starr retry sweep, delayed retries and jobs left by a crashed worker.
  - **When it stops:** after `WORKER_IDLE_EXIT` seconds (default 30) with nothing due.
  - **The cost:** the first job after a quiet spell waits about 20 to 30 seconds for the worker to start.
  - **No job can be missed.** Before its last look at the queue, a stopping worker marks its heartbeat as
    "draining", and the API treats a draining worker as asleep. A job queued at that moment is therefore either
    seen by the stopping worker or starts a new one.
  - **Steady volume:** use `WORKER_MODE=always` (Cloud Run services with min instances) instead.
- **Saving money between demos:** `API_MIN=0` (accepts a cold start), `SQL_HA=ZONAL` for staging, and stopping
  Cloud SQL (`gcloud sql instances patch claimproof-db --activation-policy=NEVER`; `ALWAYS` to start it again).

The main monthly costs, largest first, are usually Cloud SQL with failover, model calls (shown per claim on the
Costs page), the load balancer, and always-on Cloud Run instances if `WORKER_MODE=always` or `API_MIN` > 0. Check the GCP pricing
calculator for asia-south1.
