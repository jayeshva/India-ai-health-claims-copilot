# ClaimProof

A claims copilot for health-insurance claim officers. It reads a claim's documents (bills, discharge summaries,
prescriptions, ID cards, lab reports, including handwritten and Hindi pages). It checks them against the policy
with deterministic rules and flags fraud signals. Then it recommends a decision, with every rupee traced to a
page and a policy clause.

**The officer decides.** The decision is written together with a message to the insurer's core system (Starr,
over SOAP), which a worker delivers and retries until it is acknowledged.

**Rules decide, an AI agent can challenge, the officer resolves.** The model reads documents; code computes every
amount and the decision. An optional LangGraph agent assesses the same claim independently and shows where it
disagrees with the rules ([ARCHITECTURE.md](ARCHITECTURE.md#ai-agent-review-the-challenger)).

| Done by the model | Done by code, never the model |
|---|---|
| reading each page into a fixed form, values copied exactly as printed | choosing which reading wins (reconcile) |
| labelling a bill line the dictionary cannot place, from a fixed list | every amount: waiting periods, limits, deductions, co-pay, the payable |
| drafting rules from a policy PDF (a person publishes them) | the decision (approve / partial / reject / query) and its threshold |
| officer chat answers and decision messages (read-only) | fraud flags, date and arithmetic checks |
| the optional agent's second opinion (shown, never applied) | what is sent to Starr, and when |

Why: an amount must be reproducible, explainable clause by clause, and the same tomorrow as today. An officer can
trust a number because each one is a ledger line with its rule, its clause and the page box it came from, the
ledger always balances (billed = payable + deductions), the stress test shows any reading that could change it,
and every action is in the audit trail.

Built for the India AI Open hackathon (Round 2, FDE Scale).

- [Live demo and test logins](#live-demo-and-test-logins)
- [Feature status](#feature-status)
- [1. Run it locally](#1-run-it-locally)
- [2. Deploy to Google Cloud](#2-deploy-to-google-cloud)
- [3. Architecture](#3-architecture)
- [4. Evaluations and the eval hook](#4-evaluations-and-the-eval-hook)
- [5. Configuration](#5-configuration)
- [6. Repository layout](#6-repository-layout)
- [7. Development](#7-development)
- [8. More documentation](#8-more-documentation)
- [9. AI usage log](#9-ai-usage-log)

---

## Live demo and test logins

**https://136.81.84.225.nip.io** (Google Cloud, asia-south1). The first request after a quiet spell can take a few
seconds while the API starts.

| Sign-in | Password | Role |
|---|---|---|
| `admin@claimproof.com` | `Admin@Admin2026` | administrator: settings, users, rules, policies, evaluations, costs (**for testing only**) |
| `officer1@claimproof.com` | `Officer1@demo` | claims officer |
| `officer2@claimproof.com` | `Officer2@demo` | claims officer |
| `officer3@claimproof.com` | `Officer3@demo` | claims officer |
| `officer4@claimproof.com` | `Officer4@demo` | claims officer |
| `officer5@claimproof.com` | `Officer5@demo` | claims officer |

These are shared test accounts: no password change is asked for, and their passwords cannot be changed, so one
reviewer can never lock the others out. They are created, and put back as listed, by every deploy
(`DEMO_OFFICERS=true` and `DEMO_OFFICER_PASSWORD=Officer{n}@demo` in `deploy/gcp/config.env`; the code holds no
password). An officer sees the queue, the
claim workbench (with the assistant and the AI agent review) and their own dashboard.

**The administrator login is shared for testing and review only.** Please do not change its password, users, AI
connections or Starr settings, and keep evaluation runs small: they make real, billed model calls. It will be
changed after the review period.

**Eval hook (no sign-in):** `POST https://136.81.84.225.nip.io/api/eval/claims`, see [4.1](#41-eval-hook-automated-test-contract).

## Feature status

| Area | Status | Notes |
|---|---|---|
| Eval hook (`POST /api/eval/claims`, status URL) | ✅ done | public, queued download, exact contract |
| Page reading (Gemini vision, India region), field boxes | ✅ done | handwriting and Hindi; values exactly as printed |
| Reconcile, doubts, bill arithmetic | ✅ done | code decides which reading wins |
| Rules engine, rupee ledger, three plans | ✅ done | claim packs by plan and version, picked by admission date |
| Fraud checks (duplicate bill, impossible dates, total mismatch, name/age) | ✅ done | 100% precision and recall on gold-20 |
| Decision stress test | ✅ done | doubts ranked by rupee effect |
| Officer workbench: source highlights, overrides, audit | ✅ done | decision versions, hash-chained audit trail |
| Starr SOAP adapter: sessions, retries, idempotency, outbox | ✅ done | re-login before 25 calls / 5 min; `RequestId` per decision version |
| Policy-to-rules compiler, replay, publish, hot reload | ✅ done | a person publishes; rules reload within 5 s |
| Officer assistant (claim-scoped chat, drafts) | ✅ done | citations checked against the claim |
| Policy vector store (pgvector), search by effective date | ✅ done | keyword fallback; on Google Cloud, press Re-index once |
| AI agent review (LangGraph) and pipeline-vs-agent evals | ✅ done | prompt `agent-v2` deployed; next evaluation run measures it |
| Evaluations with reports, cost and latency per claim | ✅ done | [EVALS.md](EVALS.md) |
| Google Cloud deploy (Cloud Run, Cloud SQL, GCS, on-demand workers) | ✅ done | asia-south1 |
| ICU room-limit fix (CLM002, CLM007, CLM014) | ✅ done | unit tests from the bills; deployed, next evaluation run measures it |
| Change request M7 (day-care, non-network co-pay from 1 Jan 2027) | ✅ done | rule versions `<plan>@2.0.0` by admission date, 26 unit tests, `m7` eval dataset ([CHANGELOG.md](CHANGELOG.md)) |

## 1. Run it locally

### 1.1 One command with Docker

You need only **Docker**:

```bash
docker compose up --build                   # or: make up   (detached)
```

Open **http://localhost:8080**. Then choose where the AI models run (section 1.2). Everything except the model calls
(reading pages and the assistant) works before any model is set up.

**Google Cloud sign-in is needed only for Gemini models.** If you use the default profile (Gemini on Vertex AI),
sign in once before starting:

```bash
gcloud auth application-default login       # lets the containers call Gemini as you
```

Then, after signing in to ClaimProof, enter your GCP project ID under **Settings → AI connections → Vertex AI**. Your
`~/.config/gcloud` folder is mounted read-only into the containers, and the Google client libraries pick up your
Application Default Credentials from it. A service-account key pasted in Settings works too. See
[docs/ACCESS.md](docs/ACCESS.md). With Ollama or any other provider, skip all of this: no Google account is needed.

What `docker compose up` starts:

| Service | What it does |
|---|---|
| `postgres` | Postgres 16 on `localhost:5433`. It holds the application data **and is the job queue**, so there is no Redis |
| `migrate` | one-off: creates or updates the tables and the first admin, then exits |
| `api` | FastAPI on port 8000, inside the compose network |
| `worker-claims` | runs claim processing, policy compiles and Starr sync jobs |
| `worker-evals` | runs evaluation jobs, so a big eval run never slows live claims |
| `web` | nginx on **8080**: serves the built UI and proxies `/api/*` to `api` |

Useful commands: `make logs` follows the logs, and `make down` stops everything. Data stays in `./storage`
(files) and in the Postgres volume.

### 1.2 Choosing the AI models: cloud, other providers, or fully on-premises

Every model call goes through one AI gateway (`backend/app/ai/gateway.py`). Which provider and model runs each
task (`read_page`, `officer_chat`, and so on), with fallbacks, is set by an **AI profile** in
`backend/config/ai_profiles/`. Choose the profile under **Settings → Profiles & routing**. Provider connections,
their keys and model names are added under **Settings → AI connections**; keys are encrypted in the database. Nothing
about AI goes in `.env`.

| Profile | Where the models run | What it needs |
|---|---|---|
| `default` | Gemini on Vertex AI in asia-south1 (Mumbai), with AWS Bedrock India as fallback | Google Cloud sign-in or a service-account key |
| `bedrock-india` | Claude on AWS Bedrock, India regions only | an AWS access key and secret, saved in Settings |
| `openai-compatible` | any OpenAI-compatible endpoint: OpenAI, Azure OpenAI, vLLM, LM Studio or a private gateway | the endpoint URL, key and model, saved in Settings |
| `sarvam` | Sarvam for language and Hindi tasks, Gemini for page images | a Sarvam key saved in Settings, and Google access for Gemini |
| `local` | **fully on-premises:** a vision model on your own server through Ollama | an Ollama server, nothing else |

Settings can also connect the Anthropic API directly. One profile can mix providers (for example Sarvam for text and
Gemini for page images), and a profile can restrict where data may go (`allowed_regions`: india, local or global).

**Fully on-premises with Ollama.** No document leaves your network and no cloud account is needed:

```bash
ollama pull qwen2.5vl:7b                      # a vision model, on the host or any server you run
```

Then, in ClaimProof: **Settings → AI connections → Ollama**, set the URL to `http://host.docker.internal:11434/v1`
(Ollama on this machine, seen from the containers; `http://localhost:11434/v1` when the API runs from source), and
under **Settings → Profiles & routing** make `local` the active profile. Ollama
is not inside the ClaimProof images: run it yourself, ideally on a machine with a GPU. A local model is slower and
usually less accurate on handwriting than Gemini, so run an evaluation (section 4.2) before relying on it.

### 1.3 First sign-in

No password is written in the code. On an empty database the first administrator, `admin@claimproof.com`
(`ADMIN_EMAIL`), is created with the password in `ADMIN_PASSWORD` from `.env`. If that is empty, a random one-time
password is generated and printed once in the API log (`make api`, or `docker compose logs migrate`). Sign in with it;
you must choose a new password straight away: until you do, the server refuses every other request. On Google Cloud
the first password is generated by `setup.sh` into Secret Manager (`claimproof-admin-password`).

On the live site, use the shared test logins at the top of this file. Locally, set `DEMO_OFFICERS=true` and
`DEMO_OFFICER_PASSWORD` (a pattern such as `Officer{n}@demo`) in `.env` to get the same five officers. Otherwise create officer accounts under **Settings → Users**. An administrator can also **switch into** an officer
account to see what that officer sees. A banner then shows "switched", and every audit entry records who
switched.

### 1.4 The claim pack

The hackathon claim pack is **not in this repository**. Put it at `data/pack/`:

```
data/pack/claims_index.json      the list of claims
data/pack/claims/CLM001/...      one folder of documents per claim
data/pack/gold_set_20.json       expected results for the gold evaluation sets
data/pack/policies/*.pdf         the policy wordings
```

It is picked up at once, with no restart. Until it is there, administrators see a notice on the dashboard,
evaluations and import screens saying what is missing. Everything else works without it: uploads, ZIP imports,
the eval hook and the rules. On Google Cloud the pack lives in its own bucket (see [2](#2-deploy-to-google-cloud)).

### 1.5 From source, with hot reload

You need Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 20 or newer, and Docker (for Postgres).

```bash
make setup          # once: backend venv, frontend packages, .env from .env.example
make infra          # Postgres on localhost:5433
make api            # terminal 1: API on http://127.0.0.1:8010 (reloads on change)
make worker         # terminal 2: one worker for every queue (restarts on change)
make web            # terminal 3: UI on http://localhost:5173
```

The UI calls the API with relative paths (`/api/...`); it has no backend URL of its own. `make web` starts Vite
with `API_URL=http://127.0.0.1:$(API_PORT)` and Vite proxies `/api` there (`frontend/vite.config.ts`). Use
`make api API_PORT=8001` and `make web API_PORT=8001` to move both. Under Docker, nginx forwards `/api`
(`API_UPSTREAM`); on Google Cloud the load balancer does.

The API creates its tables on start (`MIGRATE_ON_START=true` by default). The API docs are at `/api/docs`, for
administrators only.

---

## 2. Deploy to Google Cloud

Google Cloud runs **the same backend image**, configured only by environment variables. There are no code
changes between local and cloud. Everything runs in `asia-south1` (Mumbai).

### 2.1 Commands

```bash
gcloud auth login
cp deploy/gcp/config.env.example deploy/gcp/config.env    # set PROJECT_ID; sizes are pre-set for a demo
make gcp-setup                                            # once: creates every resource (idempotent)
make gcp-deploy                                           # every release: build, migrate, roll out
```

- `make gcp-setup` does all of the following:
  - turns on the APIs;
  - creates the service account `claimproof-app` with only the roles it needs;
  - creates Cloud SQL (Postgres 16, private IP only) and the four buckets;
  - stores the secrets in Secret Manager;
  - uploads `data/pack/` to the pack bucket;
  - creates the load balancer, the managed certificate and Cloud Armor.
- `make gcp-deploy` does all of the following:
  - builds the images with Cloud Build;
  - runs the `migrate` Cloud Run job;
  - deploys the API and the worker;
  - publishes the UI to the web bucket and points the load balancer at it.

  Every release is tagged by time. To roll back, deploy an older tag: `TAG=20261224-221624 make gcp-deploy`.

The site address is `https://<load-balancer-ip>.nip.io`, so no domain is needed. The certificate takes 10 to
30 minutes to become active the first time. To use your own domain, set `DOMAIN` in `config.env`.

After the first deploy, sign in and change the admin password (section 1.3). Then set the Starr core URL and AI
connections under Settings.

### 2.2 What it creates

| Resource | Purpose |
|---|---|
| Cloud Run service `claimproof-api` | the API, scales 0 to `API_MAX` |
| Cloud Run job `claimproof-worker` | the queue worker, **on demand**: started when a job is queued, stops after 30 s without work. No cost while idle |
| Cloud Scheduler `claimproof-worker-tick` | starts the worker every 10 minutes for the Starr retry sweep and delayed retries |
| Cloud Run job `claimproof-migrate` | schema migration, run before each rollout |
| Cloud SQL Postgres 16 | data and job queue; private IP, reached over the VPC |
| Bucket `<project>-claimproof` | claim files and page images (private) |
| Bucket `<project>-claimproof-pack` | the claim pack, mounted read-only at `/data/pack` |
| Bucket `<project>-claimproof-web` | the built UI, public, behind Cloud CDN |
| Bucket `<project>-claimproof-releases` | a copy of every built UI release |
| External HTTPS load balancer | `/api/*` goes to the API (Cloud Armor rate limits); `/*` goes to the web bucket |
| Secret Manager | `claimproof-database-url`, `claimproof-credentials-key`, `claimproof-admin-password` |

### 2.3 Secrets and the database password

No production secret is in the repository or in `.env`; Cloud Run reads them from Secret Manager at start-up.

| Secret | Created by | Used as |
|---|---|---|
| `claimproof-database-url` | `setup.sh`: random password (`openssl rand -hex 24`) set on the Cloud SQL user, the full URL stored | `DATABASE_URL` |
| `claimproof-credentials-key` | `setup.sh`: a new Fernet key | `CREDENTIALS_KEY` (encrypts API keys and the Starr password saved in Settings) |
| `claimproof-admin-password` | `setup.sh`: random | `ADMIN_PASSWORD`, used only when the database is empty; replaced at the first sign-in |

`deploy.sh` mounts them with `--set-secrets`, and only the `claimproof-app` service account can read them. The
Starr sandbox settings (`CORE_URL`, `CORE_USERNAME`, `CORE_PASSWORD`) and the demo officer pattern come from
`deploy/gcp/config.env`, which is not committed.

To rotate the database password: set a new password on the Cloud SQL user
(`gcloud sql users set-password claimproof --instance=claimproof-pg --password=<new>`), add a new version of
`claimproof-database-url` with the new URL, then run `make gcp-deploy` so the new revision reads it.

Locally the database password is the compose default `claimproof`, inside `DATABASE_URL` in `.env`.

The full guide, including costs, operations and teardown, is in [docs/deploy-gcp.md](docs/deploy-gcp.md).

---

## 3. Architecture

The short version. The full design, with diagrams, the data model, trade-offs and the moving parts of every
step, is in [ARCHITECTURE.md](ARCHITECTURE.md).

```
 browser ─► web (nginx / bucket + CDN) ─► /api ─► API (FastAPI)  ── writes ──►  Postgres
                                                     │                          ├─ claims, decisions, audit, costs
                                                     │ queues jobs              ├─ jobs table (the queue)
                                                     ▼                          └─ policy vectors (pgvector)
                                             workers (same image)
              Read pages ─► Reconcile ─► Fetch policy ─► Label ─► Fraud ─► Adjudicate ─► Stress test ┄► Agent review
               (Gemini)       (code)      (Starr SOAP)   (code)  (code)    (rules)         (code)       (optional)
                                                                              │
                                     officer decides ─► outbox ─► Starr core (SOAP, retried until acknowledged)
```

| Part | In one line |
|---|---|
| **Runtime** | One backend image runs as API, worker or migrate. Locally Docker Compose; on Google Cloud, Cloud Run (API), an on-demand Cloud Run job (workers), Cloud SQL, Cloud Storage, all in asia-south1 |
| **Queue** | Postgres `jobs` table with `FOR UPDATE SKIP LOCKED`; queues `claims`, `evals`, `policies`, `starr`. No Redis needed |
| **Reading** | Gemini vision fills a fixed form per page, values copied exactly as printed, with a box for each. Code validates and reconciles; contradictions become doubts |
| **Money** | Versioned claim packs (`backend/config/claim_packs/<plan>/<version>.yaml`) picked by admission date (`1.0.0` before 1 Jan 2027, `2.0.0` from then: day-care claims, 15% non-network co-pay). Rules write a rupee ledger; each deduction cites its clause and pages |
| **Decision** | query (fraud flag or blocking doubt), reject, approve (deduction under 5%) or partial. A stress test re-runs the rules on alternative readings |
| **Agent review** | Optional LangGraph agent with read-only tools (policy, pgvector search, prior claims, calc) and fact checks; compared with the pipeline, never applied |
| **Policies** | Policy PDFs compile into draft rule versions; a person publishes; every process reloads within 5 s. Policy text is searchable by effective date (pgvector) |
| **Officer** | Workbench with page highlights, overrides and a claim-scoped assistant whose citations are checked. Each decision is versioned and sent to Starr through an outbox |
| **Access** | Denied by default: public (sign-in, health, eval hook), officer, admin. scrypt passwords, httpOnly session cookie, hash-chained audit trail |
| **Evals** | Separate `evals` schema, so evaluation runs never mix with live claims, dashboards or costs |

---

## 4. Evaluations and the eval hook

### 4.1 Eval hook (automated test contract)

The hook is public, with no sign-in, and is turned on with `ENABLE_EVAL_API=true` (or from Settings).

```
POST /api/eval/claims
  {"claim_id": "CLM001", "policy_number": "…", "files": ["https://…/bill.pdf", …], "network": true}
→ {"status_url": "<PUBLIC_BASE_URL>/api/eval/claims/<id>"}

GET <status_url>
→ {"status": "queued" | "processing" | "ready" | "failed",
   "result": {"decision": "...", "payable_amount": 12345,
              "fields": {"patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed"},
              "fraud_flags": [...],
              "claim_type": "inpatient" | "daycare"}}
```

`claim_type` was added by change request M7; every other key is exactly as specified. `network` is used as sent:
from 1 Jan 2027 a non-network hospital adds a 15% co-pay.

**Where the network status comes from, by source of the claim**

| Claim comes from | Network status | Effect |
|---|---|---|
| Starr test system (eval hook) | always sent as `"network": true \| false`; used exactly as sent | the hospital list and the officer are never needed |
| Dev claims pack (`claims_index.json`) | the pack has no network field, so it is unknown (or matched from the hospital list, if one is kept) | none: every pack claim is admitted in 2026 and priced by `1.0.0`, which has no non-network co-pay, so payables are the same either way |
| Workbench upload | chosen on the upload form, else matched from the hospital list, else unknown | unknown on a 2027 claim: no network co-pay yet; the claim page asks the officer, and the stress test shows the rupee effect |
| Our evaluation datasets (`m7`) | each case carries `network` | as the hook |

The network hospital list (Settings → Network hospitals) starts empty: neither the claims pack nor the Starr SOAP service publishes which hospitals are empanelled. In production it would be filled from Starr's provider list; it only ever marks a hospital as *in* the network, never outside it.

The files are downloaded by a queued job, which blocks private addresses. A restart therefore never loses a
submitted claim.

### 4.2 Evaluation runs

Under **Evaluations**, or with `make eval DATASET=gold-20 [PROFILE=default] [PACK=1.1.0]`, a dataset runs
through the full pipeline in the `evals` scope and is scored on:

- decision accuracy;
- payable-amount error;
- field accuracy;
- fraud-flag precision and recall;
- citation accuracy (the clause set matches the gold answer);
- cost and time.

Tick **Also run the AI agent** to score the agent the same way and see how often it agrees with the pipeline.
Each run writes a report to `evals/reports/` (JSON and a Markdown summary; the summaries are kept in the
repository). The gold sets need the claim pack. Runs make real model calls, so they cost money.

### 4.3 Results

The scores, run history, the pipeline vs agent comparison and what each miss was are in [EVALS.md](EVALS.md).
Latest gold-20 run (on Google Cloud): 95% decisions, 85% payable exact, 100% fields, 100% fraud precision and
recall, 75% citations, ₹1.53 and 9 s per claim. All three payable misses had one cause, now fixed (ICU room
limit, 4.3); the next run measures the fix.

**Change request M7, before and after.** The `m7` dataset has 7 claims of our own: day-care (M7-01, M7-06),
non-network (M7-02, M7-03), both together (M7-04, M7-05), and a cut-off control admitted on 30 Dec 2026 (M7-07).
"Before" runs them on today's rules (rules `1.0.0`); "after" on the rules in force by admission date.

| `m7` dataset (7 claims) | Before (1.0.0) | After (by date) |
|---|---|---|
| Decision accuracy | 71% (5/7) | **100% (7/7)** |
| Payable exact (±₹1) | 14% (1/7) | **100% (7/7)** |
| Payable mean error | ₹4,208 | **₹0** |
| Citation accuracy | 14% | **100%** |
| Claim type accuracy | 100% | 100% |
| Fields | 100% | 100% |
| Cost / median time per claim | ₹0.62 / 6.9 s | ₹0.61 / 9.9 s |

Runs on Google Cloud, release 20261225-102633: before [20261225-050707-9942](evals/reports/20261225-050707-9942.md),
after [20261225-050704-8bda](evals/reports/20261225-050704-8bda.md). The only claim right before the change is the
cut-off control M7-07, as it should be: it was admitted in 2026.

The gold-20 set (all admitted in 2026) is run again after the change to show nothing moved.

---

## 5. Configuration

**`.env` holds what the app needs before it can reach its database, plus the Starr core login** (`.env.example` has them all):

| Variable | Default | Meaning |
|---|---|---|
| `APP_ENV` | `local` | `production` turns off local disk storage and requires `CREDENTIALS_KEY` |
| `DATABASE_URL` | Postgres on 5433 | application database, job queue and policy vectors (Postgres only). In production it comes from Secret Manager, not `.env` (section 2.3) |
| `CREDENTIALS_KEY` | file in `storage/` locally | Fernet key that encrypts the secrets saved in Settings; required when deployed |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | `admin@claimproof.com`, empty | the first administrator on an empty database; empty password = a random one printed once in the log; replaced at the first sign-in |
| `DEMO_OFFICERS`, `DEMO_OFFICER_PASSWORD` | `false`, empty | optional shared test logins `officer1..5@claimproof.com`; `{n}` in the password is the officer's number |
| `CORE_URL`, `CORE_USERNAME`, `CORE_PASSWORD` | none (sandbox URL and username in `.env.example`; password from the hackathon sandbox page) | the Starr core SOAP endpoint and login. Settings → Starr core can override them; a value saved there wins. On Google Cloud they come from `deploy/gcp/config.env` |

**Everything else is set by an administrator in the app** and stored in the database, with secrets encrypted:

| Settings page | What |
|---|---|
| AI connections | Vertex AI project, Bedrock, OpenAI-compatible, Sarvam, Anthropic and Ollama: keys, URLs, models |
| Profiles & routing | the active AI profile, and which model runs each task (read pages, label lines, officer chat, AI agent review) |
| AI agent | whether every new claim also gets the AI agent review |
| Starr core | overrides for the URL and login from `.env`, sending decisions, the eval hook switch and its public URL |
| Storage | local disk or a GCS bucket |
| Workers | how many jobs run at once |

Advanced environment variables, for deployments only (all have working defaults): `QUEUE_BACKEND` (`db` or `celery`
with `REDIS_URL`), `WORKER_QUEUES`, `MIGRATE_ON_START`, `DATASET_DIR`, `COOKIE_SECURE`, `SESSION_HOURS`. The values
in Settings start from environment defaults, so a deployment can also preset them (`deploy/gcp/deploy.sh` does).

Versioned configuration lives in `backend/config/`:

| Folder | Contents |
|---|---|
| `ai_profiles/` | which provider and model runs each task (`read_page`, `label_item`, `officer_chat`, `agent_review`), with fallbacks, and the embedding model for the policy vector store |
| `claim_packs/<plan>/<version>.yaml` | rules, limits and decision thresholds: one version per plan covers every kind of claim (a rule limited to some says so with `when: claim_type`) |
| `policies/` | policy product definitions |

---

## 6. Repository layout

```
backend/
  app/
    api/          HTTP routes only: read the request, check access, shape the response, call the layer below
    services/     use cases behind the routes: claims, officer decisions, operations and observability queries,
                  paging, and the errors (NotFound, Conflict, …) that main.py turns into HTTP responses
    agent/        the optional AI agent review (LangGraph): graph, prompts, validation, tools, compare
    assistant/    the officer assistant: grounding record, prompts, citation checks, the chat use case
    ai/           AI gateway, provider adapters (Vertex Gemini, Bedrock, Anthropic, OpenAI-compatible, Ollama), connections
    connectors/   Starr SOAP client, policy cache, outbox and sync
    core/         access guard, auth, audit, jobs queue, storage, ledger, money, tracing, usage
    db/           engine and sessions, migrations (python -m app.db migrate)
    documents/    page rendering, the AI page reader and its prompts, reading schema, line categorisation
    evals/        datasets, metrics, runner (python -m app.evals)
    fraud/        fraud detectors
    models/       SQLAlchemy models: claim, jobs, evaluation, policy (documents, compile runs, vector chunks), auth, observability, setting
    pipeline/     intake (uploads and the eval hook), bulk imports, processing steps, reconcile, stress test, summary
    policies/     policy library, the policy-to-rules compiler and its prompts, the vector store
    rules/        rules engine, built-in rules, claim packs, replay
    worker.py     the Postgres-queue worker
  config/         AI profiles, claim packs (<plan>/<version>.yaml), policies
  docker/         container entrypoint (roles); postgres/ builds Postgres 16 with pgvector for local runs
  tests/          unit tests (make test)
frontend/src/
  pages/          one folder per large page (claim/, evals/, settings/, logs/, queue/, dashboard/): a main
                  component plus focused parts; pages/<Name>.tsx re-exports it for the router
  components/     shared UI: ui.tsx primitives, AgentReview, ClaimAssistant, ProcessLog, rules/, settings/
  hooks/          useApi (fetch and poll), useClaim, usePolicyTerms, useStuck
  constants/      label maps (steps, flags, rules, fields, tools) and page constants
  utils/          formatters (rupees, %, dates, durations, cost)
  types/          shared API types
  lib/            api() fetch helper, auth, theme (re-exports the above for older imports)
deploy/gcp/       setup.sh, deploy.sh, cloudbuild.yaml, config.env.example
docs/             ACCESS.md (credentials and access), deploy-gcp.md (Google Cloud)
evals/reports/    evaluation run summaries (.md kept; JSON not committed)
ARCHITECTURE.md   the end-to-end design      EVALS.md   evaluation results
data/pack/        the claim pack (not committed)
storage/          local files (not committed)
docker-compose.yml, Makefile, .env.example
```

Conventions: each package that calls a model keeps its prompt text and prompt version in its own `prompts.py`;
constants shared inside a package live in its `constants.py`.

---

## 7. Development

```bash
make test     # backend tests on a throw-away Postgres database (needs make infra; TEST_DATABASE_URL to use another server)
make lint     # ruff (backend), TypeScript and oxlint (frontend)
make eval     # run an evaluation dataset from the command line
```

These things are never committed:

- `.env`
- `deploy/gcp/config.env`
- `data/pack/`
- `storage/`
- evaluation output other than the Markdown run summaries in `evals/reports/`

---

## 8. More documentation

| | |
|---|---|
| [docs/ACCESS.md](docs/ACCESS.md) | credentials, Google access for local runs, giving people access |
| [docs/deploy-gcp.md](docs/deploy-gcp.md) | Google Cloud architecture, deploying, operations, costs |
| [ARCHITECTURE.md](ARCHITECTURE.md) | the end-to-end design: architecture, decisions, risks |
| [EVALS.md](EVALS.md) | evaluation results and run history |
| [CHANGELOG.md](CHANGELOG.md) | what changed, why and when (change request M7) |

---

## 9. AI usage log

How AI was used to build ClaimProof, and how ClaimProof itself uses AI.

**Building it.** The code, tests, documentation and deploy scripts were written with **Claude Code** (Anthropic),
working in this repository under the developer's direction. The developer set the requirements, made the product
and architecture decisions, reviewed the changes, ran the servers and evaluation runs, and approved every deploy.
What Claude Code did, by area:

| Area | What AI did | Checked by |
|---|---|---|
| Architecture and docs | drafted ARCHITECTURE.md, README, EVALS.md, deploy and access guides; kept them in step with the code | developer review |
| Backend | FastAPI services, pipeline steps, rules engine and ledger, SOAP adapter, AI gateway, LangGraph agent, pgvector store | unit tests (`make test`), gold-set evaluations |
| Frontend | React workbench, queue, evaluations, settings; a later split into page folders, hooks, constants and utils (two parallel agents, one per side) | `tsc -b`, `vite build`, developer use in the browser |
| Debugging | e.g. traced the three gold-set payable misses to ICU rooms billed as "Room rent" by reading the bills, then fixed the rule and added tests | unit tests with the bills' amounts; evaluation re-run |
| Deployment | Google Cloud scripts (Cloud Build, Cloud Run, Cloud SQL, load balancer), run only on the developer's go-ahead | health check, smoke tests |

Rules for that work: no secrets in the repository; no real model calls or evaluation runs without the developer's
approval (they cost money); the eval hook contract is never changed.

**Inside the product.** Every model call goes through the AI gateway and is recorded in `ai_calls` with its task,
provider, model, prompt version, tokens and cost in ₹ (Costs page, `GET /api/ai/usage`):

| Task | Model (default profile) | What it does | Can it change an amount? |
|---|---|---|---|
| `read_page` | Gemini on Vertex AI, asia-south1 (Bedrock India fallback) | reads each page into a fixed form | no |
| `label_item` | same | labels a bill line the dictionary cannot place, from a fixed list | no |
| `officer_chat` | same | answers questions about one claim, drafts decision messages | no |
| `agent_review` | same, driven by LangGraph | optional independent second opinion | no: shown beside the pipeline's result |
| embeddings | `text-multilingual-embedding-002`, asia-south1 | indexes policy text for search | no |
| policy compile | same gateway | drafts rules from a policy PDF | only after a person publishes the draft |

