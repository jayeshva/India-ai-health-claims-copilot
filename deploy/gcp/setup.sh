#!/usr/bin/env bash
# One-time: create every Google Cloud resource ClaimProof needs. Safe to re-run: existing resources are kept.
#   cp deploy/gcp/config.env.example deploy/gcp/config.env   # fill in PROJECT_ID
#   deploy/gcp/setup.sh          (or: make gcp-setup)
# Then deploy with deploy/gcp/deploy.sh. Cloud SQL and Memorystore take 10 to 15 minutes to create.
set -euo pipefail
cd "$(dirname "$0")/../.."
source deploy/gcp/common.sh
NUMBER=$(gc projects describe "$PROJECT_ID" --format='value(projectNumber)')
BUILD_SA="$NUMBER-compute@developer.gserviceaccount.com"

step "APIs"
gc services enable run.googleapis.com sqladmin.googleapis.com servicenetworking.googleapis.com \
  compute.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com secretmanager.googleapis.com \
  aiplatform.googleapis.com storage.googleapis.com iamcredentials.googleapis.com monitoring.googleapis.com logging.googleapis.com

step "Network: VPC, subnet for Cloud Run, private range for Cloud SQL"
have gc compute networks describe claimproof-vpc || gc compute networks create claimproof-vpc --subnet-mode=custom
have gc compute networks subnets describe claimproof-run --region="$REGION" || \
  gc compute networks subnets create claimproof-run --network=claimproof-vpc --region="$REGION" \
    --range=10.10.0.0/24 --enable-private-ip-google-access
have gc compute addresses describe claimproof-psa --global || \
  gc compute addresses create claimproof-psa --global --purpose=VPC_PEERING --prefix-length=16 --network=claimproof-vpc
gc services vpc-peerings connect --service=servicenetworking.googleapis.com --ranges=claimproof-psa \
  --network=claimproof-vpc 2>/dev/null || true

step "Artifact Registry (the backend image)"
have gc artifacts repositories describe claimproof --location="$REGION" || \
  gc artifacts repositories create claimproof --repository-format=docker --location="$REGION"

step "Cloud Storage"
bucket() {   # name, then extra create flags
  local b="$1"; shift
  have gcloud storage buckets describe "gs://$b" --project="$PROJECT_ID" || \
    gc storage buckets create "gs://$b" --location="$REGION" --uniform-bucket-level-access "$@"
}
bucket "$BUCKET" --public-access-prevention --soft-delete-duration=30d
gc storage buckets update "gs://$BUCKET" --versioning >/dev/null
bucket "$PACK_BUCKET" --public-access-prevention
bucket "$RELEASES" --public-access-prevention
bucket "$WEB_BUCKET"                                  # public on purpose: only the built web app goes here
gc storage buckets update "gs://$WEB_BUCKET" --web-main-page-suffix=index.html --web-error-page=index.html >/dev/null
gc storage buckets add-iam-policy-binding "gs://$WEB_BUCKET" --member=allUsers --role=roles/storage.objectViewer >/dev/null
if [ -d data/pack ]; then gc storage rsync -r data/pack "gs://$PACK_BUCKET"; else echo "data/pack not found: upload it later"; fi

step "Cloud SQL for PostgreSQL 16 (private IP only)"
if ! have gc sql instances describe claimproof-pg; then
  gc sql instances create claimproof-pg --database-version=POSTGRES_16 --edition=ENTERPRISE \
    --tier="${SQL_TIER:-db-custom-2-7680}" --region="$REGION" --availability-type="${SQL_HA:-REGIONAL}" \
    --network="projects/$PROJECT_ID/global/networks/claimproof-vpc" --no-assign-ip \
    --backup-start-time=20:30 --enable-point-in-time-recovery --retained-backups-count=14 --deletion-protection
fi
have gc sql databases describe claimproof --instance=claimproof-pg || gc sql databases create claimproof --instance=claimproof-pg

# No Redis: jobs are queued in Postgres (QUEUE_BACKEND=db). To use Celery and Redis at high volume, create a
# Memorystore instance, add a claimproof-redis-url secret and set QUEUE_BACKEND=celery in deploy.sh.

step "Secrets (generated once, never printed)"
secret() {   # name, value: create with a first version only when it does not exist yet
  gc secrets create "$1" --replication-policy=user-managed --locations="$REGION"
  printf '%s' "$2" | gc secrets versions add "$1" --data-file=-
  echo "created secret $1"
}
if ! have gc secrets describe claimproof-database-url; then
  PW=$(openssl rand -hex 24)
  gc sql users create claimproof --instance=claimproof-pg --password="$PW" 2>/dev/null || \
    gc sql users set-password claimproof --instance=claimproof-pg --password="$PW"
  SQL_IP=$(gc sql instances describe claimproof-pg --format='value(ipAddresses[0].ipAddress)')
  secret claimproof-database-url "postgresql+psycopg://claimproof:$PW@$SQL_IP:5432/claimproof"
fi
if ! have gc secrets describe claimproof-credentials-key; then
  secret claimproof-credentials-key "$(python3 -c "import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())")"
  echo "IMPORTANT: back up the credentials key outside GCP (without it saved passwords and keys cannot be read):"
  echo "  gcloud secrets versions access latest --secret=claimproof-credentials-key --project=$PROJECT_ID"
fi

if ! have gc secrets describe claimproof-admin-password; then
  # the first administrator's first password (replaced at the first sign-in); read it with:
  #   gcloud secrets versions access latest --secret=claimproof-admin-password --project=PROJECT_ID
  secret claimproof-admin-password "Aa1$(openssl rand -hex 12)"
fi

step "Service account for the API and workers (least privilege, no key files)"
have gc iam service-accounts describe "$APP_SA" || gc iam service-accounts create claimproof-app --display-name="ClaimProof app"
for i in $(seq 1 30); do    # a new service account takes a few seconds to be visible to IAM bindings
  have gc storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$APP_SA" --role=roles/storage.objectAdmin && break
  sleep 5
done
gc projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$APP_SA" --role=roles/aiplatform.user --condition=None >/dev/null
gc storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$APP_SA" --role=roles/storage.objectAdmin >/dev/null
gc storage buckets add-iam-policy-binding "gs://$PACK_BUCKET" --member="serviceAccount:$APP_SA" --role=roles/storage.objectViewer >/dev/null
for s in claimproof-database-url claimproof-credentials-key claimproof-admin-password; do
  gc secrets add-iam-policy-binding "$s" --member="serviceAccount:$APP_SA" --role=roles/secretmanager.secretAccessor >/dev/null
done
# signs short-lived upload URLs, so large ZIP imports go from the browser straight to the bucket
gc iam service-accounts add-iam-policy-binding "$APP_SA" --member="serviceAccount:$APP_SA" \
  --role=roles/iam.serviceAccountTokenCreator >/dev/null

step "Cloud Build: push the backend image, store each built web app"
gc projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$BUILD_SA" --role=roles/artifactregistry.writer --condition=None >/dev/null
gc projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$BUILD_SA" --role=roles/logging.logWriter --condition=None >/dev/null
gc storage buckets add-iam-policy-binding "gs://$RELEASES" --member="serviceAccount:$BUILD_SA" --role=roles/storage.objectAdmin >/dev/null

step "Load balancer address, certificate and Cloud Armor (deploy.sh attaches the API and the web bucket)"
have gc compute addresses describe claimproof-ip --global || gc compute addresses create claimproof-ip --global
SITE_DOMAIN=$(site_domain)
CERT="claimproof-cert-$(echo "$SITE_DOMAIN" | tr '.' '-' | cut -c1-40)"
have gc compute ssl-certificates describe "$CERT" --global || \
  gc compute ssl-certificates create "$CERT" --domains="$SITE_DOMAIN" --global
if ! have gc compute security-policies describe claimproof-armor; then
  gc compute security-policies create claimproof-armor --description="ClaimProof API"
  gc compute security-policies rules create 1000 --security-policy=claimproof-armor \
    --expression="request.path.matches('/api/auth/login')" --action=throttle \
    --rate-limit-threshold-count=10 --rate-limit-threshold-interval-sec=60 \
    --conform-action=allow --exceed-action=deny-429 --enforce-on-key=IP
  gc compute security-policies rules create 1100 --security-policy=claimproof-armor \
    --expression="request.path.matches('/api/eval/.*')" --action=throttle \
    --rate-limit-threshold-count=120 --rate-limit-threshold-interval-sec=60 \
    --conform-action=allow --exceed-action=deny-429 --enforce-on-key=IP
fi

IP=$(gc compute addresses describe claimproof-ip --global --format='value(address)')
step "Done"
echo "Site address: https://$SITE_DOMAIN"
[ -n "${DOMAIN:-}" ] && echo "Point DNS:    $DOMAIN  A  $IP"
echo "The certificate turns active 15 to 60 minutes after the address resolves to $IP."
echo "Next: deploy/gcp/deploy.sh"
