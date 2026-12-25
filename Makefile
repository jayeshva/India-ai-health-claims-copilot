DATASET ?= gold-20
API_PORT ?= 8010

.PHONY: setup infra api worker worker-once web test lint eval up down logs gcp-setup gcp-deploy

# one-time: install backend and frontend dependencies
setup:
	cd backend && uv venv -p 3.12 .venv && VIRTUAL_ENV=.venv uv pip install -e ".[dev,aws]"
	cd frontend && npm install
	test -f .env || cp .env.example .env
	mkdir -p evals/reports storage   # local folders the app writes to (not in git)

# once per boot: Postgres on localhost:5433 (Docker). It is also the job queue: no Redis.
infra:
	docker compose up -d --build postgres

# terminal 1: API
api:
	cd backend && ENABLE_EVAL_API=true PUBLIC_BASE_URL=http://127.0.0.1:$(API_PORT) .venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port $(API_PORT)

# terminal 2: worker for every queue (jobs come from Postgres; it also runs the Starr retry sweep)
# restarts itself when backend code changes (like the API's --reload), so it never runs stale code
worker:
	cd backend && .venv/bin/watchfiles --filter python '.venv/bin/python -m app.worker' app

# same, without the restart-on-change
worker-once:
	cd backend && .venv/bin/python -m app.worker

# terminal 3: web UI on http://localhost:5173
web:
	cd frontend && API_URL=http://127.0.0.1:$(API_PORT) npx vite --port 5173

test:
	cd backend && .venv/bin/python -m pytest -q

# static checks: backend (ruff), frontend (types + oxlint)
lint:
	cd backend && (.venv/bin/ruff check app tests 2>/dev/null || uvx ruff check app tests)
	cd frontend && npx tsc -b && npm run lint

# make eval DATASET=gold-20 PROFILE=default PACK=1.1.0
eval:
	cd backend && .venv/bin/python -m app.evals --dataset $(DATASET) $(if $(PROFILE),--profile $(PROFILE)) $(if $(PACK),--pack $(PACK))

# full stack in Docker, one command (Postgres, migrate, API, workers, web on http://localhost:8080)
# the same images deploy to Google Cloud: make gcp-setup (once), then make gcp-deploy
up:
	mkdir -p evals/reports storage
	docker compose up -d --build
	@echo "ClaimProof: http://localhost:8080"

down:
	docker compose down

logs:
	docker compose logs -f --tail=100 api worker-claims worker-evals

gcp-setup:
	deploy/gcp/setup.sh

gcp-deploy:
	deploy/gcp/deploy.sh
