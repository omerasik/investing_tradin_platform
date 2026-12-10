# Cloud Run terminal (first hosted milestone)

One Cloud Run service (europe-west1, scale to zero) running the read-only Lite API on
loopback and the dashboard on `$PORT`. Database: Neon Free PostgreSQL 16. Evidence: Cloud
Storage volume mounted read-only. No live trading, broker or provider credential exists in
this deployment; the app role is SELECT-only. **Served data today is the SYNTHETIC (T0)
fixture** (3 markets x 1 day, zero studies) -- not market data.

Everything below runs in **Google Cloud Shell** (project selected, billing = the free trial;
never click "Activate"/"Upgrade"). Replace nothing but `PROJECT_ID`.

## 0. Neon (console, once)
Neon Free, region AWS Frankfurt, **PostgreSQL 16**, database name `trade_terminal_lite`, default
owner role. Copy the **direct** (non-pooler) connection string; keep it out of chat.

## 1. Project setup (Cloud Shell)
```bash
export PROJECT_ID=<your-project-id> REGION=europe-west1
gcloud config set project $PROJECT_ID
gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
gcloud artifacts repositories create trade --repository-format=docker --location=$REGION
cat > cleanup.json <<'JSON'
[
  {"name":"keep-newest-2","action":{"type":"Keep"},"mostRecentVersions":{"keepCount":2}},
  {"name":"delete-untagged-after-1d","action":{"type":"Delete"},"condition":{"tagState":"untagged","olderThan":"86400s"}},
  {"name":"delete-anything-older-than-7d","action":{"type":"Delete"},"condition":{"tagState":"any","olderThan":"604800s"}}
]
JSON
# Keep wins over Delete: the 2 newest versions always survive; everything else older than 7 days
# (untagged: 1 day) is deleted by the daily cleanup run. Dry-run first, then apply.
gcloud artifacts repositories set-cleanup-policies trade --location=$REGION --policy=cleanup.json --dry-run
gcloud artifacts repositories set-cleanup-policies trade --location=$REGION --policy=cleanup.json --no-dry-run
gcloud artifacts repositories list-cleanup-policies trade --location=$REGION --format='value(name)'
gcloud iam service-accounts create trade-terminal-run
git clone https://github.com/omerasik/investing_tradin_platform.git && cd investing_tradin_platform
```

## 2. Database bootstrap (secrets typed silently, never echoed)
```bash
python3 -m venv .venv && . .venv/bin/activate
pip install --no-deps -r requirements-runtime.txt -r requirements-lite.txt -r requirements-migrate.txt
read -rs OWNER_DSN; export OWNER_DSN        # postgresql://<owner>:<pw>@<host>/trade_terminal_lite?sslmode=require
export LITE_READER_PASSWORD=$(openssl rand -hex 24)
PYTHONPATH=src python deploy/cloudrun/bootstrap_hosted_db.py --reader-dsn-out reader.dsn
# expect: bootstrap_ok schema=20261020_0067 reader=SELECT_ONLY mutations=REFUSED
```

## 3. Secrets (4 of the 6 free active versions)
```bash
gcloud secrets create lite-reader-dsn --data-file=reader.dsn && shred -u reader.dsn
for n in operator-token view-token session-secret; do openssl rand -hex 32 | tr -d '\n' | gcloud secrets create $n --data-file=-; done
for n in lite-reader-dsn operator-token view-token session-secret; do
  gcloud secrets add-iam-policy-binding $n --member=serviceAccount:trade-terminal-run@$PROJECT_ID.iam.gserviceaccount.com --role=roles/secretmanager.secretAccessor; done
```

## 4. Synthetic evidence -> Cloud Storage
```bash
PYTHONPATH=src python deploy/cloudrun/make_synthetic_evidence.py /tmp/syn
gcloud storage buckets create gs://$PROJECT_ID-evidence --location=$REGION --uniform-bucket-level-access --public-access-prevention
gcloud storage cp -r /tmp/syn/evidence/* gs://$PROJECT_ID-evidence/
gcloud storage buckets add-iam-policy-binding gs://$PROJECT_ID-evidence --member=serviceAccount:trade-terminal-run@$PROJECT_ID.iam.gserviceaccount.com --role=roles/storage.objectViewer
```

## 5. Build, push, deploy (Docker in Cloud Shell: no Cloud Build charges)
```bash
IMAGE=$REGION-docker.pkg.dev/$PROJECT_ID/trade/terminal:$(git rev-parse --short HEAD)
gcloud auth configure-docker $REGION-docker.pkg.dev --quiet
docker build -f Dockerfile.cloudrun -t $IMAGE . && docker push $IMAGE
gcloud run deploy trade-terminal --image=$IMAGE --region=$REGION --allow-unauthenticated \
  --service-account=trade-terminal-run@$PROJECT_ID.iam.gserviceaccount.com \
  --cpu=1 --memory=1Gi --min-instances=0 --max-instances=1 --concurrency=20 --timeout=60 \
  --add-volume=name=evidence,type=cloud-storage,bucket=$PROJECT_ID-evidence,readonly=true \
  --add-volume-mount=volume=evidence,mount-path=/evidence \
  --set-env-vars=LITE_RESEARCH_ROOT=/evidence,TRADE_PLATFORM_PHASE1A_SYNTHETIC=1,TRADE_PLATFORM_DASHBOARD_ORIGIN=https://placeholder.invalid \
  --set-secrets=LITE_READ_DSN=lite-reader-dsn:latest,TRADE_PLATFORM_OPERATOR_TOKEN=operator-token:latest,TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN=view-token:latest,TRADE_PLATFORM_SESSION_SECRET=session-secret:latest
URL=$(gcloud run services describe trade-terminal --region=$REGION --format='value(status.url)')
gcloud run services update trade-terminal --region=$REGION --update-env-vars=TRADE_PLATFORM_DASHBOARD_ORIGIN=$URL
echo $URL
```
`--allow-unauthenticated` only makes the URL reachable; every page and API route is behind the
dashboard login (the `view-token` secret) and the API is loopback-only.

## 6. Verify
```bash
export SMOKE_BASE_URL=$URL SMOKE_VIEW_TOKEN=$(gcloud secrets versions access latest --secret=view-token)
python3 deploy/cloudrun/smoke.py            # expect SMOKE_PASS (includes unauthenticated-denied checks and the SYNTHETIC label)
```
Log in at `$URL/login` with the same token (read it with the command above; do not paste it in chat).

## 7. Provider connectivity from the Cloud Run runtime (read-only probe)
```bash
gcloud run jobs deploy provider-probe --image=$IMAGE --region=$REGION --command=python \
  --args=/app/deploy/cloudrun/probe_providers.py --max-retries=0 --task-timeout=120s
gcloud run jobs execute provider-probe --region=$REGION --wait
gcloud logging read 'resource.type=cloud_run_job AND resource.labels.job_name=provider-probe' --limit=10 --format='value(textPayload)'
```
Only the approved Bybit V5 public REST path is contacted: five 1-minute BTCUSDT candles at the
start of the approved 2026-08-01 UTC pilot day. The response itself is validated (retCode, symbol,
row shape, the exact five timestamps, numeric OHLCV, OHLC consistency, holdout bound), not only the
HTTP status. Success prints `PROVIDER_VERIFIED` (exit 0); `GEO_BLOCKED` (exit 2) means the provider
refuses that egress country -- do not work around it; anything else exits 1. Nothing is stored.
Other sources are not contacted: they lack an approved licence or provider decision.

## 9. Phase 1B acquisition (BTCUSDT, 2026-08-01 UTC, Bybit V5 public REST)
`acquire_phase1b.py` runs the existing `HistoricalAcquisitionService` once: OHLCV, mark, index and open
interest (no funding, no features), window `2026-08-01T00:00Z..2026-08-02T00:00Z`, strictly before the
untouched holdout. It needs a *writer* login, so it uses a separate service account that alone can read
the owner DSN; the terminal's account and its SELECT-only reader are untouched. Default mode is a plan:
no provider call, no database write. `--execute --accept-provider-terms` is the explicit authorization
and is recorded in an immutable manifest (`manifest-<fingerprint>-<status>.json`) in a private bucket.
```bash
# once: owner DSN secret (Neon owner role, direct connection, ...?sslmode=require), bucket, account
read -rs OWNER_DSN; printf %s "$OWNER_DSN" | gcloud secrets create owner-dsn --data-file=-; unset OWNER_DSN
gcloud iam service-accounts create trade-acquirer
A=trade-acquirer@$PROJECT_ID.iam.gserviceaccount.com
gcloud secrets add-iam-policy-binding owner-dsn --member=serviceAccount:$A --role=roles/secretmanager.secretAccessor
gcloud storage buckets create gs://$PROJECT_ID-acquisition --location=$REGION --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets add-iam-policy-binding gs://$PROJECT_ID-acquisition --member=serviceAccount:$A --role=roles/storage.objectUser
# keep inside the 6 free secret versions: disable the superseded rotated versions
gcloud secrets versions disable 1 --secret=view-token; gcloud secrets versions disable 2 --secret=view-token
gcloud secrets versions disable 1 --secret=session-secret; gcloud secrets versions disable 2 --secret=session-secret
# plan only (safe)
gcloud run jobs deploy phase1b-acquire --image=$IMAGE --region=$REGION --service-account=$A --max-retries=0 \
  --task-timeout=900s --memory=768Mi --command=python --args=/app/deploy/cloudrun/acquire_phase1b.py \
  --set-secrets=OWNER_DSN=owner-dsn:latest --set-env-vars=SOURCE_GIT_SHA=$(git rev-parse HEAD) \
  --add-volume=name=out,type=cloud-storage,bucket=$PROJECT_ID-acquisition --add-volume-mount=volume=out,mount-path=/out
gcloud run jobs execute phase1b-acquire --region=$REGION --wait
# ONLY after explicit owner authorization (provider terms acceptance):
gcloud run jobs update phase1b-acquire --region=$REGION \
  --args=/app/deploy/cloudrun/acquire_phase1b.py,--execute,--accept-provider-terms
gcloud run jobs execute phase1b-acquire --region=$REGION --wait
gcloud logging read 'resource.type=cloud_run_job AND resource.labels.job_name=phase1b-acquire' --limit=10 --format='value(textPayload)'
```
A re-run is an idempotent replay of the sealed dataset (the manifest records `already_completed`). The
sealed dataset lives in Neon; bridging it into the Lite terminal's evidence format is the next step and
is not part of this run.

## Cost and limits (verify in Billing -> Reports; figures are the published free tiers as last known)
| Item | Setting | Expected |
| :--- | :--- | :--- |
| Cloud Run | 1 vCPU / 1 GiB, min 0, max 1, request-based CPU | idle = 0; low traffic inside the monthly free vCPU-s/GiB-s/requests allowance |
| Artifact Registry | cleanup keeps the 2 newest, deletes older than 7 days; image ~0.5 GB compressed | at or just above the 0.5 GB free tier: cents/month, covered by trial credit |
| Cloud Storage | 1 bucket, < 1 MB synthetic (<= 16 MB real) | europe-west1 is outside the Always Free US regions: negligible, covered by credit |
| Secret Manager | 4 secrets | within 6 free active versions |
| Neon Free | 0.5 GB, autosuspend | no card required |
| Logging | default `_Default` bucket, 50 GiB/project free | no custom sinks |
| Egress | Europe internet egress not in the free allowance | a few MB/page view: negligible |
Observed locally (same image): ~165 MiB RSS idle, 1.4 GB uncompressed. Billing alert: set a
budget of EUR 5 with alerts at 50/90/100 % (Billing -> Budgets) -- alerts only; stay on the trial.

## Before the trial expires (2027-03-11)
Without an upgrade Google stops the paid-capable resources; nothing here needs one. Export
first: `gcloud storage cp -r gs://$PROJECT_ID-evidence ./evidence-backup`; the database lives in
Neon and is unaffected. Then shut down:
```bash
gcloud run services delete trade-terminal --region=$REGION
gcloud run jobs delete provider-probe --region=$REGION
gcloud artifacts repositories delete trade --location=$REGION
gcloud storage rm -r gs://$PROJECT_ID-evidence
for n in lite-reader-dsn operator-token view-token session-secret; do gcloud secrets delete $n; done
```
The image is portable to any Docker host with the same six environment settings (see
`entrypoint.sh`); pick the next free host before the date.

## 8. Optional: deploy from GitHub Actions (keyless; after the first manual deploy; not yet exercised)
```bash
NUM=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')
gcloud iam workload-identity-pools create github --location=global
gcloud iam workload-identity-pools providers create-oidc repo --location=global --workload-identity-pool=github \
  --issuer-uri=https://token.actions.githubusercontent.com \
  --attribute-mapping=google.subject=assertion.sub,attribute.repository=assertion.repository \
  --attribute-condition="assertion.repository=='omerasik/investing_tradin_platform'"
gcloud iam service-accounts create trade-deployer
D=trade-deployer@$PROJECT_ID.iam.gserviceaccount.com; R=trade-terminal-run@$PROJECT_ID.iam.gserviceaccount.com
gcloud iam service-accounts add-iam-policy-binding $D --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$NUM/locations/global/workloadIdentityPools/github/attribute.repository/omerasik/investing_tradin_platform"
gcloud iam service-accounts add-iam-policy-binding $R --member=serviceAccount:$D --role=roles/iam.serviceAccountUser
gcloud artifacts repositories add-iam-policy-binding trade --location=$REGION --member=serviceAccount:$D --role=roles/artifactregistry.writer
gcloud run services add-iam-policy-binding trade-terminal --region=$REGION --member=serviceAccount:$D --role=roles/run.developer
echo "GCP_WORKLOAD_IDENTITY_PROVIDER=projects/$NUM/locations/global/workloadIdentityPools/github/providers/repo"
echo "GCP_DEPLOY_SERVICE_ACCOUNT=$D"
```
In GitHub: environment `cloudrun`; variables `GCP_PROJECT_ID`, `GCP_WORKLOAD_IDENTITY_PROVIDER`,
`GCP_DEPLOY_SERVICE_ACCOUNT`; secret `TERMINAL_VIEW_TOKEN` (the `view-token` value, entered in the
GitHub UI). Then run the workflow with the exact main SHA.
