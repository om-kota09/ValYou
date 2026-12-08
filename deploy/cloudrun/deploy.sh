#!/usr/bin/env bash
# Build ValYou with Cloud Build and deploy it to Cloud Run as one public, scale-to-zero instance.
#   gcloud auth login && gcloud config set project <project-id>
#   bash deploy/cloudrun/deploy.sh
# One instance at most: each container carries its own SQLite database and job queue.
set -euo pipefail
cd "$(dirname "$0")/../.."
PROJECT=$(gcloud config get-value project 2>/dev/null)
REGION=${REGION:-us-central1}
SERVICE=${SERVICE:-valyou}
REPO=${REPO:-valyou}
[ -n "$PROJECT" ] || { echo "set a project: gcloud config set project <id>" >&2; exit 1; }
IMAGE="$REGION-docker.pkg.dev/$PROJECT/$REPO/valyou:$(git rev-parse --short HEAD)"

gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com
# Kaggle token for the build (2024-25 onward data). Created once from VALYOU_KAGGLE_API_TOKEN;
# rotate with: printf %s "$NEW" | gcloud secrets versions add kaggle-api-token --data-file=-
if ! gcloud secrets describe kaggle-api-token >/dev/null 2>&1; then
  [ -n "${VALYOU_KAGGLE_API_TOKEN:-}" ] || { echo "set VALYOU_KAGGLE_API_TOKEN once to create the kaggle-api-token secret" >&2; exit 1; }
  gcloud secrets create kaggle-api-token --replication-policy automatic
  printf %s "$VALYOU_KAGGLE_API_TOKEN" | gcloud secrets versions add kaggle-api-token --data-file=-
fi
NUMBER=$(gcloud projects describe "$PROJECT" --format 'value(projectNumber)')
for sa in "$NUMBER@cloudbuild.gserviceaccount.com" "$NUMBER-compute@developer.gserviceaccount.com"; do
  gcloud secrets add-iam-policy-binding kaggle-api-token --member "serviceAccount:$sa" \
    --role roles/secretmanager.secretAccessor >/dev/null
done
if ! gcloud artifacts repositories describe "$REPO" --location "$REGION" >/dev/null 2>&1; then
  gcloud artifacts repositories create "$REPO" --repository-format docker --location "$REGION"
fi
# Keep only the three newest images so storage stays inside the free allowance.
printf '[{"name":"keep-3","action":{"type":"Keep"},"mostRecentVersions":{"keepCount":3}},{"name":"delete-rest","action":{"type":"Delete"},"condition":{"tagState":"any"}}]' > /tmp/valyou-cleanup.json
gcloud artifacts repositories set-cleanup-policies "$REPO" --location "$REGION" --policy /tmp/valyou-cleanup.json --no-dry-run >/dev/null

gcloud builds submit --config deploy/cloudrun/cloudbuild.yaml --substitutions "_IMAGE=$IMAGE" .
gcloud run deploy "$SERVICE" --image "$IMAGE" --region "$REGION" --allow-unauthenticated \
  --port 8080 --memory 2Gi --cpu 1 --cpu-boost --execution-environment gen2 --min-instances 0 --max-instances 1 --timeout 300
URL=$(gcloud run services describe "$SERVICE" --region "$REGION" --format 'value(status.url)')
# Keep one instance warm for free: a ping every 5 minutes stops Cloud Run from scaling to zero
# (a cold start takes ~20 s). Requests are billed only while handled, so this stays within the
# free tier (Cloud Scheduler includes 3 free jobs per billing account).
gcloud services enable cloudscheduler.googleapis.com
if ! gcloud scheduler jobs describe "$SERVICE-keep-warm" --location "$REGION" >/dev/null 2>&1; then
  gcloud scheduler jobs create http "$SERVICE-keep-warm" --location "$REGION" \
    --schedule "*/5 * * * *" --uri "$URL/api/v1/health/ready" --http-method GET \
    --attempt-deadline 60s --description "Keeps the ValYou Cloud Run instance warm"
fi

# Daily data refresh: rebuild the deployed code with fresh source data and redeploy. Each deploy
# uploads its code (tracked files at HEAD) as the refresh source, so a refresh never picks up
# unreviewed changes. The build runs as the project's default compute service account.
NUMBER=${NUMBER:-$(gcloud projects describe "$PROJECT" --format 'value(projectNumber)')}
git archive --format=tar.gz -o /tmp/valyou-latest.tgz HEAD
gcloud storage cp /tmp/valyou-latest.tgz "gs://${PROJECT}_cloudbuild/source/valyou-latest.tgz" --quiet
sed -e "s/__PROJECT__/$PROJECT/g" -e "s/__NUMBER__/$NUMBER/g" -e "s/__REGION__/$REGION/g"   -e "s/__SERVICE__/$SERVICE/g" deploy/cloudrun/refresh-build.json > /tmp/valyou-refresh.json
REFRESH=(--location "$REGION" --schedule "0 11 * * *" --time-zone "Etc/UTC"
  --uri "https://cloudbuild.googleapis.com/v1/projects/$PROJECT/builds" --http-method POST
  --message-body-from-file /tmp/valyou-refresh.json
  --oauth-service-account-email "$NUMBER-compute@developer.gserviceaccount.com"
  --oauth-token-scope "https://www.googleapis.com/auth/cloud-platform")
if gcloud scheduler jobs describe "$SERVICE-daily-refresh" --location "$REGION" >/dev/null 2>&1; then
  # update takes --update-headers; create takes --headers.
  gcloud scheduler jobs update http "$SERVICE-daily-refresh" "${REFRESH[@]}" --update-headers "Content-Type=application/json" >/dev/null
else
  gcloud scheduler jobs create http "$SERVICE-daily-refresh" "${REFRESH[@]}" --headers "Content-Type=application/json" \
    --description "Daily ValYou rebuild with fresh games, salaries, moves and photos" >/dev/null
fi
echo "$URL"
