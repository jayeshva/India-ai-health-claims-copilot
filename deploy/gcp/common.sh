# Shared by setup.sh and deploy.sh: names of every resource, derived from config.env.
source deploy/gcp/config.env
: "${PROJECT_ID:?set PROJECT_ID in deploy/gcp/config.env}"
REGION="${REGION:-asia-south1}"
gc() { gcloud --project="$PROJECT_ID" --quiet "$@"; }
have() { "$@" >/dev/null 2>&1; }
step() { printf '\n== %s\n' "$*"; }

BUCKET="$PROJECT_ID-claimproof"                 # claim files, page images, policy PDFs, rule versions, eval reports
PACK_BUCKET="$PROJECT_ID-claimproof-pack"       # the development claim pack, mounted read-only
WEB_BUCKET="$PROJECT_ID-claimproof-web"         # the web app: static files, public, behind Cloud CDN
RELEASES="$PROJECT_ID-claimproof-releases"      # every built web app, by tag, for rollback
REPO="$REGION-docker.pkg.dev/$PROJECT_ID/claimproof"
APP_SA="claimproof-app@$PROJECT_ID.iam.gserviceaccount.com"

site_domain() {   # DOMAIN, or <ip>.nip.io when none is set
  if [ -n "${DOMAIN:-}" ]; then echo "$DOMAIN"; return; fi
  local ip; ip=$(gc compute addresses describe claimproof-ip --global --format='value(address)' 2>/dev/null || true)
  [ -n "$ip" ] && echo "$ip.nip.io"
}
