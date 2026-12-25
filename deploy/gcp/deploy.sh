#!/usr/bin/env bash
# Build and deploy one release of ClaimProof. Re-run for every release.
#   deploy/gcp/deploy.sh               build (Cloud Build), migrate, deploy the API and workers, publish the web app
#   TAG=20261224-2130 deploy/gcp/deploy.sh   redeploy an earlier build: the rollback
#
#   https://<domain>/api/*   → Cloud Run claimproof-api          (behind Cloud Armor)
#   https://<domain>/*       → Cloud Storage web bucket + Cloud CDN (static files, no server)
# The backend image is the one docker compose runs locally; only environment variables differ.
set -euo pipefail
cd "$(dirname "$0")/../.."
source deploy/gcp/common.sh

if [ -z "${TAG:-}" ]; then
  TAG="$(date +%Y%m%d-%H%M%S)"
  step "Build release $TAG with Cloud Build"
  gc builds submit --region="$REGION" --config=deploy/gcp/cloudbuild.yaml \
    --substitutions="_REPO=$REPO,_TAG=$TAG,_RELEASES=$RELEASES" .
fi
BACKEND="$REPO/backend:$TAG"
SITE_DOMAIN=$(site_domain)
: "${SITE_DOMAIN:?run deploy/gcp/setup.sh first}"
SITE="https://$SITE_DOMAIN"

ENV="APP_ENV=production,QUEUE_BACKEND=db,STORAGE_BACKEND=gcs,GCS_BUCKET=$BUCKET"
ENV="$ENV,GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=$REGION,AI_PROFILE=${AI_PROFILE:-default}"
ENV="$ENV,GEMINI_MODEL=${GEMINI_MODEL:-gemini-3.5-flash},DATASET_DIR=/data/pack,MIGRATE_ON_START=false"
ENV="$ENV,CORE_URL=${CORE_URL:?set CORE_URL in deploy/gcp/config.env},CORE_USERNAME=${CORE_USERNAME:-},CORE_PASSWORD=${CORE_PASSWORD:-}"
ENV="$ENV,COOKIE_SECURE=true,ENABLE_EVAL_API=true,DEMO_OFFICERS=${DEMO_OFFICERS:-true},DEMO_OFFICER_PASSWORD=${DEMO_OFFICER_PASSWORD:-},PUBLIC_BASE_URL=$SITE,PACK_SOURCE=gs://$PACK_BUCKET"
SECRETS="DATABASE_URL=claimproof-database-url:latest,CREDENTIALS_KEY=claimproof-credentials-key:latest"
# the first administrator's first password, only used on an empty database (setup.sh creates the secret)
have gc secrets describe claimproof-admin-password && SECRETS="$SECRETS,ADMIN_PASSWORD=claimproof-admin-password:latest"
COMMON=(--region="$REGION" --image="$BACKEND" --service-account="$APP_SA"
  --network=claimproof-vpc --subnet=claimproof-run --vpc-egress=private-ranges-only
  --set-secrets="$SECRETS"
  --add-volume="name=pack,type=cloud-storage,bucket=$PACK_BUCKET,readonly=true"
  --add-volume-mount="volume=pack,mount-path=/data/pack")
SERVICE=("${COMMON[@]}" --execution-environment=gen2 --port=8080)

step "Database: create / upgrade tables (Cloud Run job, before any new code serves traffic)"
gc run jobs deploy claimproof-migrate "${COMMON[@]}" --set-env-vars="$ENV" --args=migrate --cpu=1 --memory=1Gi --max-retries=1 --task-timeout=600
gc run jobs execute claimproof-migrate --region="$REGION" --wait

# Workers. on_demand (default): one Cloud Run JOB that runs only while there is work. The API starts it when a job
# is queued and no worker is awake; Cloud Scheduler starts it every 10 minutes for retries and the Starr sweep;
# it stops itself after WORKER_IDLE_EXIT seconds without work. Nothing is billed while it is not running.
# always: Cloud Run services kept running (min instances), for steady volume.
WORKER_MODE="${WORKER_MODE:-on_demand}"
WORKER_JOB="projects/$PROJECT_ID/locations/$REGION/jobs/claimproof-worker"
API_ENV="$ENV"
[ "$WORKER_MODE" = on_demand ] && API_ENV="$ENV,WORKER_JOB=$WORKER_JOB"
WENV="^|^${ENV//,/|}|DB_POOL_SIZE=5|DB_MAX_OVERFLOW=10|WORKER_CONCURRENCY=${WORKER_CONCURRENCY:-4}"

if [ "$WORKER_MODE" = on_demand ]; then
  step "Worker: Cloud Run job, started on demand (${WORKER_CPU:-1} vCPU, ${WORKER_MEMORY:-2Gi})"
  gc run jobs deploy claimproof-worker "${COMMON[@]}" --args=worker --cpu="${WORKER_CPU:-1}" --memory="${WORKER_MEMORY:-2Gi}" \
    --tasks=1 --parallelism=1 --max-retries=0 --task-timeout="${WORKER_TIMEOUT:-6h}" \
    --set-env-vars="$WENV|WORKER_NAME=worker|WORKER_JOB=$WORKER_JOB|WORKER_IDLE_EXIT=${WORKER_IDLE_EXIT:-30}"
  gc run jobs add-iam-policy-binding claimproof-worker --region="$REGION" \
    --member="serviceAccount:$APP_SA" --role=roles/run.invoker >/dev/null
  gc services enable cloudscheduler.googleapis.com
  TICK=(--location="$REGION" --schedule="${WORKER_TICK:-*/10 * * * *}" --time-zone=Asia/Kolkata
    --uri="https://run.googleapis.com/v2/$WORKER_JOB:run" --http-method=POST --oauth-service-account-email="$APP_SA")
  if have gc scheduler jobs describe claimproof-worker-tick --location="$REGION"; then
    gc scheduler jobs update http claimproof-worker-tick "${TICK[@]}" >/dev/null
  else
    gc scheduler jobs create http claimproof-worker-tick "${TICK[@]}" >/dev/null
  fi
fi

step "API (reachable only through the load balancer)"
gc run deploy claimproof-api "${SERVICE[@]}" --args=api --cpu="${API_CPU:-2}" --memory="${API_MEMORY:-2Gi}" --concurrency=40 --timeout=300 \
  --min-instances="${API_MIN:-1}" --max-instances="${API_MAX:-10}" --cpu-boost \
  --ingress=internal-and-cloud-load-balancing --allow-unauthenticated \
  --set-env-vars="$API_ENV,DB_POOL_SIZE=${API_DB_POOL:-10},DB_MAX_OVERFLOW=${API_DB_OVERFLOW:-20}"

drop_service() { have gc run services describe "$1" --region="$REGION" && gc run services delete "$1" --region="$REGION" || true; }
if [ "$WORKER_MODE" = on_demand ]; then
  step "Remove always-on worker services (replaced by the on-demand job)"
  drop_service claimproof-worker-claims
  drop_service claimproof-worker-evals
else
  step "Workers (always on, no public access). Postgres is the queue; the workers also do the periodic work."
  worker() {   # service, queues, instances. "^|^" makes | the separator: the queue list itself has commas
    gc run deploy "$1" "${SERVICE[@]}" --args=worker --cpu="${WORKER_CPU:-1}" --memory="${WORKER_MEMORY:-2Gi}" --no-cpu-throttling \
      --min-instances="$3" --max-instances="$(( $3 > 0 ? $3 : 1 ))" --ingress=internal --no-allow-unauthenticated \
      --set-env-vars="$WENV|WORKER_QUEUES=$2|WORKER_NAME=${1#claimproof-}"
  }
  # EVAL_WORKERS=0: the claims worker also takes the evals queue, so nothing waits on a worker that is not running
  if [ "${EVAL_WORKERS:-1}" -gt 0 ]; then
    worker claimproof-worker-claims "claims,policies,starr" "${CLAIM_WORKERS:-1}"
    worker claimproof-worker-evals "evals" "$EVAL_WORKERS"
  else
    worker claimproof-worker-claims "claims,policies,starr,evals" "${CLAIM_WORKERS:-1}"
    drop_service claimproof-worker-evals
  fi
  have gc scheduler jobs describe claimproof-worker-tick --location="$REGION" && \
    gc scheduler jobs delete claimproof-worker-tick --location="$REGION" || true
fi
step "Web app: publish release $TAG to the static bucket"
SRC="gs://$RELEASES/web/$TAG"
have gc storage ls "$SRC/index.html" || { echo "no web build at $SRC"; exit 1; }
# hashed files first (kept from older releases, so open pages never miss one), then the page that points at them
gc storage cp -r "$SRC/assets" "gs://$WEB_BUCKET/" --cache-control="public, max-age=31536000, immutable"
for f in $(gc storage ls "$SRC/" | grep -v '/$'); do
  gc storage cp "$f" "gs://$WEB_BUCKET/" --cache-control="no-cache"
done

step "Load balancer: /api/* to the API, everything else to the web bucket (Cloud CDN)"
have gc compute network-endpoint-groups describe claimproof-api-neg --region="$REGION" || \
  gc compute network-endpoint-groups create claimproof-api-neg --region="$REGION" \
    --network-endpoint-type=serverless --cloud-run-service=claimproof-api
if ! have gc compute backend-services describe claimproof-api-be --global; then
  gc compute backend-services create claimproof-api-be --global --load-balancing-scheme=EXTERNAL_MANAGED --enable-logging
  gc compute backend-services add-backend claimproof-api-be --global \
    --network-endpoint-group=claimproof-api-neg --network-endpoint-group-region="$REGION"
  gc compute backend-services update claimproof-api-be --global --security-policy=claimproof-armor
fi
have gc compute backend-buckets describe claimproof-web-bb || \
  gc compute backend-buckets create claimproof-web-bb --gcs-bucket-name="$WEB_BUCKET" --enable-cdn
API_SVC="https://www.googleapis.com/compute/v1/projects/$PROJECT_ID/global/backendServices/claimproof-api-be"
WEB_BB="https://www.googleapis.com/compute/v1/projects/$PROJECT_ID/global/backendBuckets/claimproof-web-bb"
cat > /tmp/claimproof-urlmap.yaml <<YAML
name: claimproof-lb
defaultService: $WEB_BB
hostRules:
  - hosts: ["*"]
    pathMatcher: app
pathMatchers:
  - name: app
    defaultService: $WEB_BB
    pathRules:
      - paths: ["/api", "/api/*"]
        service: $API_SVC
YAML
gc compute url-maps import claimproof-lb --global --source=/tmp/claimproof-urlmap.yaml
CERT="claimproof-cert-$(echo "$SITE_DOMAIN" | tr '.' '-' | cut -c1-40)"
if have gc compute target-https-proxies describe claimproof-https --global; then
  gc compute target-https-proxies update claimproof-https --global --ssl-certificates="$CERT"
else
  gc compute target-https-proxies create claimproof-https --url-map=claimproof-lb --ssl-certificates="$CERT" --global
  gc compute forwarding-rules create claimproof-https-rule --global --address=claimproof-ip \
    --target-https-proxy=claimproof-https --ports=443 --load-balancing-scheme=EXTERNAL_MANAGED
  printf 'name: claimproof-redirect\ndefaultUrlRedirect:\n  httpsRedirect: true\n  redirectResponseCode: MOVED_PERMANENTLY_DEFAULT\n' \
    > /tmp/claimproof-redirect.yaml
  gc compute url-maps import claimproof-redirect --global --source=/tmp/claimproof-redirect.yaml
  gc compute target-http-proxies create claimproof-http --url-map=claimproof-redirect --global
  gc compute forwarding-rules create claimproof-http-rule --global --address=claimproof-ip \
    --target-http-proxy=claimproof-http --ports=80 --load-balancing-scheme=EXTERNAL_MANAGED
fi
gc compute url-maps invalidate-cdn-cache claimproof-lb --global --path="/*" --async >/dev/null

step "Bucket CORS: the browser uploads large ZIPs straight to the files bucket from $SITE"
printf '[{"origin":["%s"],"method":["PUT"],"responseHeader":["content-type"],"maxAgeSeconds":3600}]' "$SITE" > /tmp/claimproof-cors.json
gc storage buckets update "gs://$BUCKET" --cors-file=/tmp/claimproof-cors.json

step "Deployed release $TAG"
echo "Site:            $SITE"
echo "Health:          $SITE/api/health"
echo "Evaluation hook: POST $SITE/api/eval/claims"
echo "First deploy: sign in as admin@claimproof.com with: gcloud secrets versions access latest --secret=claimproof-admin-password, then choose a new password."
