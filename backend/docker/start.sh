#!/bin/sh
# One backend image, many roles. The role comes from the first argument or ROLE; everything else from env.
#   api            HTTP API (uvicorn) on $PORT (Cloud Run sets 8080; compose uses 8000)
#   worker         job worker for $WORKER_QUEUES (default: all queues). With QUEUE_BACKEND=db (the default) it
#                  takes jobs from Postgres and also does the periodic work; with celery it is a Celery worker
#   beat           only with QUEUE_BACKEND=celery: the Celery scheduler, run exactly one
#   migrate        create / upgrade the database, then exit (a Cloud Run job, or `docker compose run`)
#   all            api + worker + beat in one container (a single small VM, or a quick demo)
set -e
ROLE="${1:-${ROLE:-api}}"
PORT="${PORT:-8000}"
QUEUES="${WORKER_QUEUES:-claims,evals,policies,starr}"
NAME="${WORKER_NAME:-$(echo "$QUEUES" | cut -d, -f1)}"

case "$ROLE" in
  api)
    exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --proxy-headers --forwarded-allow-ips '*' ;;
  worker)
    if [ "${QUEUE_BACKEND:-db}" = "celery" ]; then
      export CELERY_WORKER=1
      exec celery -A app.celery_app worker -Q "$QUEUES" -n "$NAME@%h" --without-mingle --without-gossip --loglevel=INFO
    fi
    export WORKER_QUEUES="$QUEUES" WORKER_NAME="$NAME"
    exec python -m app.worker ;;
  beat)
    if [ "${QUEUE_BACKEND:-db}" != "celery" ]; then
      echo "beat is only needed with QUEUE_BACKEND=celery: the workers do the periodic work"; exit 0
    fi
    exec celery -A app.celery_app beat --loglevel=INFO -s /tmp/celerybeat-schedule ;;
  migrate)
    exec python -m app.db migrate ;;
  all)
    python -m app.db migrate
    if [ "${QUEUE_BACKEND:-db}" = "celery" ]; then
      ( export CELERY_WORKER=1; PORT= celery -A app.celery_app worker -B -Q "$QUEUES" -n "all@%h" --without-mingle --without-gossip --loglevel=INFO -s /tmp/celerybeat-schedule ) &
    else
      ( export WORKER_QUEUES="$QUEUES" WORKER_NAME=all MIGRATE_ON_START=false; PORT= python -m app.worker ) &
    fi
    exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --proxy-headers --forwarded-allow-ips '*' ;;
  *)
    echo "unknown role: $ROLE (api | worker | beat | migrate | all)" >&2; exit 2 ;;
esac
