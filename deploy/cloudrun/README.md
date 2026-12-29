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
# expect: bootstrap_ok schema=20261021_0068 reader=SELECT_ONLY mutations=REFUSED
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
interest (no funding, no features), `2026-08-01T00:00Z..2026-08-02T00:00Z`, strictly before the untouched
holdout (2026-08-20). Modes: plan (default; no provider call, no write), `--verify` (read-only proof of
the sealed dataset), `--execute --accept-provider-terms` (the only mode that contacts the provider or
writes). **The job's stored configuration is always plan mode.** Execution is a separate, explicit
`gcloud run jobs execute --args=...` that you type after reviewing the Bybit terms; it is never persisted.

Why the owner DSN: onboarding and sealing write to many authority tables, so a per-table writer role
would be a new, unreviewed permission model. Instead the owner DSN is readable only by the isolated
`trade-acquirer` account, is used only by this job, and its access is removed after the pilot (below).
The terminal's account and its SELECT-only `lite_reader` are untouched.

**9a. Resources (once).** Needs `$IMAGE` from step 5 built from main.
```bash
read -rs OWNER_DSN; printf %s "$OWNER_DSN" | gcloud secrets create owner-dsn --data-file=-; unset OWNER_DSN
gcloud iam service-accounts create trade-acquirer
A=trade-acquirer@$PROJECT_ID.iam.gserviceaccount.com
gcloud secrets add-iam-policy-binding owner-dsn --member=serviceAccount:$A --role=roles/secretmanager.secretAccessor
gcloud storage buckets create gs://$PROJECT_ID-acquisition --location=$REGION --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://$PROJECT_ID-acquisition --retention-period=30d   # manifests cannot be overwritten or deleted for 30 days (retention buckets cannot be FUSE-mounted for writes; the job uses the Cloud Storage API directly)
gcloud storage buckets add-iam-policy-binding gs://$PROJECT_ID-acquisition --member=serviceAccount:$A --role=roles/storage.objectCreator   # create-only: no overwrite, no delete
gcloud storage buckets add-iam-policy-binding gs://$PROJECT_ID-acquisition --member=serviceAccount:$A --role=roles/storage.objectViewer
# stay inside the 6 free secret versions: disable superseded rotated versions
for n in view-token session-secret; do for v in 1 2; do gcloud secrets versions disable $v --secret=$n --quiet; done; done
```

**9b. Job in plan mode, then the non-mutating plan.**
```bash
gcloud run jobs deploy phase1b-acquire --image=$IMAGE --region=$REGION --service-account=$A --max-retries=0 \
  --task-timeout=900s --memory=768Mi --command=python --args=/app/deploy/cloudrun/acquire_phase1b.py \
  --set-secrets=OWNER_DSN=owner-dsn:latest \
  --set-env-vars=ACQUISITION_BUCKET=$PROJECT_ID-acquisition,SOURCE_GIT_SHA=$(git rev-parse HEAD)
gcloud run jobs execute phase1b-acquire --region=$REGION --wait
gcloud logging read 'resource.type=cloud_run_job AND resource.labels.job_name=phase1b-acquire' --limit=10 --format='value(textPayload)'
```
Expect `STATE source_onboarded=False dataset_already_sealed=False` and `PLAN ... provider_calls=NONE database_writes=NONE`.

**9c. Execute (only after you reviewed the Bybit terms and confirm acceptance; one-time, not persisted).**
```bash
gcloud run jobs execute phase1b-acquire --region=$REGION --wait \
  --args=/app/deploy/cloudrun/acquire_phase1b.py,--execute,--accept-provider-terms
```
Live progress is logged as `PROGRESS stage=...` lines (counts and stage names only). Normalization is
latency-bound over the remote database (about 19 round trips per row), so it runs on
`ACQUISITION_NORMALIZE_WORKERS` connections (default 8, max 16); decisions and member order are identical to the
serial path. If an execution is interrupted, every committed row is kept and the retry reuses it: run 9b's plan
first and read `STATE_PERSISTED raw={...} normalized={...}`.
Success prints `acquisition status=SUCCEEDED ... dataset_content_hash=<sha256> manifest=manifest-<fp16>-sealed.json`.
A failed attempt seals nothing (raw evidence stays immutable) and leaves a timestamped manifest.
The manifest is created through the Cloud Storage JSON API with `ifGenerationMatch=0` (create-only; HTTP 412 means it exists).
Re-running 9c is safe: the sealed dataset is replayed (`already_completed=True`) and an existing manifest is
accepted only if every identity, count and hash field is identical; any difference aborts.

**9d. Verify (read-only; no provider call).**
```bash
gcloud run jobs execute phase1b-acquire --region=$REGION --wait --args=/app/deploy/cloudrun/acquire_phase1b.py,--verify
gcloud logging read 'resource.type=cloud_run_job AND resource.labels.job_name=phase1b-acquire' --limit=5 --format='value(textPayload)'
gcloud storage ls gs://$PROJECT_ID-acquisition/
```
`--verify` requires the manifest: before a successful 9c it fails with `manifest_missing`. It compares the manifest's dataset id, content hash, counts and idempotency key with the sealed dataset.
Expect `ACQUISITION_VERIFIED sealed=true content_hash=... members={OHLCV:1440,MARK_PRICE:1440,INDEX_PRICE:1440,OPEN_INTEREST:288} last_event=... holdout_excluded=true manifest=VERIFIED`.

**9e. Remove the write access after the pilot.**
```bash
gcloud secrets delete owner-dsn --quiet
gcloud run jobs delete phase1b-acquire --region=$REGION --quiet
gcloud iam service-accounts delete $A --quiet
gcloud run jobs delete phase1b-export --region=$REGION --quiet
gcloud iam service-accounts delete trade-exporter@$PROJECT_ID.iam.gserviceaccount.com --quiet   # if an exporter account was created separately
# Keep trade-builder (the dedicated Cloud Build account). Check what remains:
gcloud iam service-accounts list --format='value(email)'; gcloud secrets list --format='value(name)'; gcloud run jobs list --region=$REGION --format='value(name)'
```
Also rotate the Neon owner password in the Neon console. The bucket keeps the manifests (read-only for 30 days).
Run this only after section 10 (it reuses the same job account and secret).

## 10. Publish the sealed dataset to the terminal (read-only exporter; no provider call)
The sealed dataset lives in Neon. `export_phase1b.py` publishes it through the existing R2B research data
plane (no new format): the sealed members become three content-addressed Parquet frames (OHLCV, mark/index
`REFERENCE_PRICE`, `OPEN_INTEREST`; 1,440 / 2,880 / 288 rows). Each frame is reconciled against PostgreSQL by an
independent digest and fully re-hashed, then objects and manifests are created in the evidence bucket
(create-only, `ifGenerationMatch=0`; an existing object must be byte-identical), and only then are immutable
`research_frame_manifests` rows written, which the terminal's SELECT-only account reads. Market knowledge stays
NULL and the source's granted tier (T1, retrospective) is recorded as is: the chart shows a claim ceiling, never a
performance claim. The acquisition acceptance (sealed, complete, holdout-excluded, manifest VERIFIED) is re-checked first.

**10a. Grant the job account create/read on the evidence bucket, create the job (plan mode).**
```bash
A=trade-acquirer@$PROJECT_ID.iam.gserviceaccount.com
gcloud storage buckets add-iam-policy-binding gs://$PROJECT_ID-evidence --member=serviceAccount:$A --role=roles/storage.objectCreator
gcloud storage buckets add-iam-policy-binding gs://$PROJECT_ID-evidence --member=serviceAccount:$A --role=roles/storage.objectViewer
gcloud run jobs deploy phase1b-export --image=$IMAGE --region=$REGION --service-account=$A --max-retries=0 \
  --task-timeout=600s --memory=1Gi --command=python --args=/app/deploy/cloudrun/export_phase1b.py \
  --set-secrets=OWNER_DSN=owner-dsn:latest \
  --set-env-vars=ACQUISITION_BUCKET=$PROJECT_ID-acquisition,EVIDENCE_BUCKET=$PROJECT_ID-evidence
gcloud run jobs execute phase1b-export --region=$REGION --wait
gcloud logging read 'resource.type=cloud_run_job AND resource.labels.job_name=phase1b-export' --limit=6 --format='value(textPayload)'
```
Expect `EXPORT_STATE acquisition_accepted=True catalogued_frames={} published_manifests=0 ... database_writes=NONE`.

**10b. Publish (writes Parquet objects to the evidence bucket and catalogue rows to Neon; one-off, not persisted).**
```bash
gcloud run jobs execute phase1b-export --region=$REGION --wait --args=/app/deploy/cloudrun/export_phase1b.py,--execute
gcloud logging read 'resource.type=cloud_run_job AND resource.labels.job_name=phase1b-export' --limit=12 --format='value(textPayload)'
```
Expect `PROGRESS stage=exported`, `stage=reconciled`, `stage=published`, then `EXPORT_COMPLETE {...}`. Safe to repeat.

**10c. Verify from the published bytes (read-only).**
```bash
gcloud run jobs execute phase1b-export --region=$REGION --wait --args=/app/deploy/cloudrun/export_phase1b.py,--verify
gcloud logging read 'resource.type=cloud_run_job AND resource.labels.job_name=phase1b-export' --limit=3 --format='value(textPayload)'
```
Expect `EXPORT_VERIFIED frames={...} rows={'OHLCV': 1440, 'REFERENCE_PRICE': 2880, 'OPEN_INTEREST': 288} reconciled=true ...`.

**10d. Show it in the hosted terminal** (new image with the per-series provenance labels, plus the display label).
```bash
gcloud run services update trade-terminal --region=$REGION --image=$IMAGE \
  --update-env-vars=TRADE_PLATFORM_REAL_SEALED_DATASET=bybit-v5-linear-btcusdt-phase1b-20260801
SMOKE_BASE_URL=$(gcloud run services describe trade-terminal --region=$REGION --format='value(status.url)') \
SMOKE_EXPECT_REAL_DATASET=bybit-v5-linear-btcusdt-phase1b-20260801 SMOKE_VIEW_TOKEN=$(gcloud secrets versions access latest --secret=view-token | tr -d '\n') \
python3 deploy/cloudrun/smoke.py
```
Expect `SMOKE_PASS`. The fixture T2 windows stay labelled SYNTHETIC; the real series is a separate, verified-provenance series
(open `/chart`, pick the series named `bybit-v5-linear-btcusdt-phase1b-20260801 (OHLCV)`). The hosted terminal still has no
studies or performance for it. When done, remove the evidence-bucket write access with 9e (deleting the account) or:
```bash
for r in objectCreator objectViewer; do gcloud storage buckets remove-iam-policy-binding gs://$PROJECT_ID-evidence --member=serviceAccount:$A --role=roles/storage.$r; done
gcloud run jobs delete phase1b-export --region=$REGION --quiet
```

## 11. Phase 2A-0 pilot: BTCUSDT 2026-08-02 UTC only (executed by the owner 2026-12-13; closed, see issue #341)
Same utilities, one new day per run. Nothing here runs without your explicit go-ahead and Bybit-terms acceptance.
The only authorized operational run is **BTCUSDT 2026-08-02**; any other day or more than one day makes `--execute`
require `--neon-project-storage-mb <console reading>`, which you must read from the Neon console first.
Admissible days are 2026-08-01 .. **2026-08-18**. 2026-08-19 is refused: mark/index events are bar *closes*, so its
last event is 2026-08-20T00:00Z, exactly the untouched-holdout boundary (not weakened).

Behaviour: an absent dataset, or a sealed dataset whose manifest is only missing, is resumable. Every other mismatch
(identity, completeness, holdout reach, member counts, any manifest field) is an `integrity_conflict:*` and fails closed.
A verified day is skipped with no provider call and no storage check. Each acquired day is re-verified (sealed dataset and
manifest) before the run advances; a failed day stops the run. `ACQUISITION_STORAGE_LIMIT_MB` (default 400, below Neon Free
512 MiB) gates each day against the larger of the database size and your Neon reading, plus the larger of
`ACQUISITION_ESTIMATE_MB_PER_DAY` (default 12, **provisional, not an upper bound**) and the growth measured earlier in the
run. If measured size passes the limit the run stops. `MEASURED` (acquisition) and `EXPORT_MEASURED` (export catalogue rows)
print real growth. Before going beyond the pilot, compare the Neon console project storage (it can exceed
`pg_database_size`) with the budget and set the estimate from the measured values.

**Build the image from the exact main commit with the dedicated Cloud Build account** (source via `git archive`, so only
tracked files are uploaded). The repo keeps no copy of your earlier `trade-builder` invocation; use yours if it differs.
```bash
export PROJECT_ID=<your-project-id> REGION=europe-west1
git fetch origin main && git checkout --detach origin/main      # the merged commit that contains this change
SHA=$(git rev-parse --short HEAD); IMAGE=$REGION-docker.pkg.dev/$PROJECT_ID/trade/terminal:$SHA
git archive --format=tar.gz -o /tmp/src-$SHA.tgz HEAD
cat > /tmp/cloudbuild.yaml <<EOF
steps:
- name: gcr.io/cloud-builders/docker
  args: [build, -f, Dockerfile.cloudrun, -t, $IMAGE, .]
images: [$IMAGE]
options: {logging: CLOUD_LOGGING_ONLY}
EOF
gcloud builds submit /tmp/src-$SHA.tgz --config=/tmp/cloudbuild.yaml --region=$REGION \
  --service-account=projects/$PROJECT_ID/serviceAccounts/trade-builder@$PROJECT_ID.iam.gserviceaccount.com
```

**Temporary write access** (recreated for the pilot, removed again by section 12). The Neon owner password was not
rotated after Phase 1B (deferred until this pilot is done), so the current owner connection string is used and rotated
afterwards. Paste it at the prompt; it is not echoed.
```bash
read -rs OWNER_DSN; printf %s "$OWNER_DSN" | gcloud secrets create owner-dsn --data-file=-; unset OWNER_DSN
gcloud iam service-accounts create trade-acquirer
A=trade-acquirer@$PROJECT_ID.iam.gserviceaccount.com
gcloud secrets add-iam-policy-binding owner-dsn --member=serviceAccount:$A --role=roles/secretmanager.secretAccessor
for B in $PROJECT_ID-acquisition $PROJECT_ID-evidence; do for R in objectCreator objectViewer; do
  gcloud storage buckets add-iam-policy-binding gs://$B --member=serviceAccount:$A --role=roles/storage.$R >/dev/null
done; done
gcloud run jobs deploy phase1b-acquire --image=$IMAGE --region=$REGION --service-account=$A --max-retries=0 \
  --task-timeout=900s --memory=768Mi --command=python --args=/app/deploy/cloudrun/acquire_phase1b.py,--day,2026-08-02 \
  --set-secrets=OWNER_DSN=owner-dsn:latest \
  --set-env-vars=ACQUISITION_BUCKET=$PROJECT_ID-acquisition,SOURCE_GIT_SHA=$(git rev-parse HEAD)
gcloud run jobs deploy phase1b-export --image=$IMAGE --region=$REGION --service-account=$A --max-retries=0 \
  --task-timeout=600s --memory=1Gi --command=python --args=/app/deploy/cloudrun/export_phase1b.py,--day,2026-08-02 \
  --set-secrets=OWNER_DSN=owner-dsn:latest \
  --set-env-vars=ACQUISITION_BUCKET=$PROJECT_ID-acquisition,EVIDENCE_BUCKET=$PROJECT_ID-evidence
J=resource.type=cloud_run_job
# 1. plan (read-only; prints STORAGE and PLAN lines)
gcloud run jobs execute phase1b-acquire --region=$REGION --wait
gcloud logging read "$J AND resource.labels.job_name=phase1b-acquire" --limit=8 --format='value(textPayload)'
# 2. execute: provider calls. ONLY after you accept the Bybit public-REST terms and authorize this run.
gcloud run jobs execute phase1b-acquire --region=$REGION --wait \
  --args=/app/deploy/cloudrun/acquire_phase1b.py,--day,2026-08-02,--execute,--accept-provider-terms
gcloud logging read "$J AND resource.labels.job_name=phase1b-acquire" --limit=14 --format='value(textPayload)'
# expect SUCCEEDED, POST_ACQUISITION_VERIFIED, MEASURED growth_bytes=...; report the MEASURED line, no secrets
# 3. independent verify, export, export verify
gcloud run jobs execute phase1b-acquire --region=$REGION --wait --args=/app/deploy/cloudrun/acquire_phase1b.py,--day,2026-08-02,--verify
gcloud run jobs execute phase1b-export --region=$REGION --wait --args=/app/deploy/cloudrun/export_phase1b.py,--day,2026-08-02,--execute
gcloud run jobs execute phase1b-export --region=$REGION --wait --args=/app/deploy/cloudrun/export_phase1b.py,--day,2026-08-02,--verify
gcloud logging read "$J AND resource.labels.job_name=phase1b-export" --limit=6 --format='value(textPayload)'
```
Then read the Neon console project storage, report it with the `MEASURED` / `EXPORT_MEASURED` lines, and run section 12
again. The hosted display stays on the single 2026-08-01 series (`TRADE_PLATFORM_REAL_SEALED_DATASET`). Retrospective T1
data is descriptive evidence only.

## 12. Credential cleanup (keeps trade-builder, trade-terminal-run and the lite_reader role)
Run only after export verification is confirmed. It deletes only the temporary write path. It does not touch
`trade-builder`, `trade-terminal-run`, the secrets `lite-reader-dsn`, `operator-token`, `view-token` and `session-secret`,
the `trade-terminal` service, the evidence objects or the acquisition manifests.
```bash
export PROJECT_ID=<your-project-id> REGION=europe-west1
gcloud run jobs list --region=$REGION --format='value(name)'
for J in phase1b-acquire phase1b-export p2a0-plan p2a0-acquire p2a0-verify p2a0-export p2a0-export-verify; do
  gcloud run jobs delete $J --region=$REGION --quiet 2>/dev/null || true
done
gcloud secrets delete owner-dsn --quiet
for SA in trade-acquirer trade-exporter; do
  E=$SA@$PROJECT_ID.iam.gserviceaccount.com
  for B in $PROJECT_ID-acquisition $PROJECT_ID-evidence; do for R in objectCreator objectViewer; do
    gcloud storage buckets remove-iam-policy-binding gs://$B --member=serviceAccount:$E --role=roles/storage.$R >/dev/null 2>&1 || true
  done; done
  gcloud iam service-accounts delete $E --quiet || true
done
history -c   # the Neon connection string was typed in this shell
```
Then, in the Neon console, reset the **owner** role password (not `lite_reader`). Do not recreate `owner-dsn` until a
pilot is authorized. Verify:
```bash
gcloud iam service-accounts list --format='value(email)'      # expect trade-builder@ and trade-terminal-run@ (and trade-deployer@ if created)
gcloud secrets list --format='value(name)'                     # expect no owner-dsn
gcloud run jobs list --region=$REGION --format='value(name)'  # expect no phase1b-* or p2a0-* job
for B in $PROJECT_ID-acquisition $PROJECT_ID-evidence; do gcloud storage buckets get-iam-policy gs://$B --format='value(bindings.members)'; done
gcloud projects get-iam-policy $PROJECT_ID --format='value(bindings.members)' | tr ';' '\n' | grep -E 'trade-(acquirer|exporter)' || echo "no project-level binding"
```

## 12a. Credential cleanup in the browser only (do this first; independent of section 8; no new API, nothing is created)
Safe to run now and again later. Deletes only the temporary write path; keeps `trade-builder`, `trade-terminal-run`,
`provider-probe`, the service and the four runtime secrets.
1. Cloud Run -> Jobs: delete every job named `phase1b-*` or `p2a0-*` (keep `provider-probe`).
2. Security -> Secret Manager: delete `owner-dsn` (keep `lite-reader-dsn`, `operator-token`, `view-token`, `session-secret`).
3. Cloud Storage -> buckets `<project>-acquisition` and `<project>-evidence` -> Permissions: remove only principals for the exact
   temporary accounts `trade-acquirer`, `trade-exporter` or `trade-job-runner`, including their "deleted" form
   (`deleted:serviceAccount:trade-acquirer@...`). Leave everything else, including deleted accounts you do not recognize.
4. IAM & Admin -> IAM: the same, only rows for those exact names. Never remove Google-managed service agents (for example the
   Cloud Run, Cloud Build or Google APIs service agents) or any other account.
5. IAM & Admin -> Service accounts: delete `trade-acquirer` and `trade-exporter`.
6. Neon console -> project -> Roles & Databases -> reset the password of the **owner** role (not `lite_reader`). Do not paste
   the new value anywhere; no secret currently uses it. Re-read Neon project storage afterwards and note it as a displayed
   reading only.
7. Evidence: once section 8 is set up, run `cloudrun-audit` `cleanup`. It prints `CLEANUP_VERIFIED_SCOPED` only if none of the exact
   temporary identities (live or deleted form), `owner-dsn` or `phase1b-*`/`p2a0-*` jobs remain in the listed resources and
   policies; unrelated entries are only counted. It does not verify the Neon password rotation or inherited policy, so those
   stay your own confirmation.

## 13. The 30-day pilot as a daily job (prepared 2026-12-29; NOT deployed, nothing below has been run in Google Cloud)

`pilot_job.py` (`pilot_hosting_v1`) takes the daily step of the pilot and stores one numbered snapshot in a bucket of its
own. The terminal mounts that bucket read-only and shows it on Strategy lab > Forward tracking, behind the same login.
No database change, no migration, no secret, no key; the Neon reader and the portfolio permissions stay as they are.

**Approvals needed (D3), each separate:** (1) run Binance Vision downloads in Google Cloud: the price files are processed
on the job's temporary disk and not kept (the reading of Dataset Terms 4.6 is in `binance_vision_um_history_v1`; reports
with derived prices are kept and shown to whoever holds a login, so give the view token to nobody else); (2) create the
bucket, two service accounts, the job and the schedule below, and accept the possible charges; (3) deploy the image of
`main` to `trade-terminal` (section 8, environment `cloudrun`) and add the read-only volume.

```bash
PILOT=$PROJECT_ID-pilot; J=pilot-job@$PROJECT_ID.iam.gserviceaccount.com; S=pilot-scheduler@$PROJECT_ID.iam.gserviceaccount.com
gcloud services enable cloudscheduler.googleapis.com
gcloud storage buckets create gs://$PILOT --location=$REGION --uniform-bucket-level-access --public-access-prevention
gcloud iam service-accounts create pilot-job; gcloud iam service-accounts create pilot-scheduler
for role in objectCreator objectViewer; do   # create and read; never replace or delete
  gcloud storage buckets add-iam-policy-binding gs://$PILOT --member=serviceAccount:$J --role=roles/storage.$role; done
gcloud storage buckets add-iam-policy-binding gs://$PILOT --role=roles/storage.objectViewer \
  --member=serviceAccount:trade-terminal-run@$PROJECT_ID.iam.gserviceaccount.com
# 3: the service. First deploy main (section 8), then take its image for the job.
IMAGE=$(gcloud run services describe trade-terminal --region=$REGION --format='value(spec.template.spec.containers[0].image)')
gcloud run services update trade-terminal --region=$REGION \
  --add-volume=name=pilot,type=cloud-storage,bucket=$PILOT,readonly=true --add-volume-mount=volume=pilot,mount-path=/pilot \
  --update-env-vars=TRADE_PLATFORM_PILOT_SNAPSHOTS=/pilot
gcloud run jobs deploy pilot-daily --image=$IMAGE --region=$REGION --service-account=$J --cpu=1 --memory=512Mi \
  --max-retries=1 --task-timeout=1800 --command=python --args=deploy/cloudrun/pilot_job.py --set-env-vars=PILOT_BUCKET=$PILOT
# Before the first day: no price is read. Expect PILOT_CHECKED terms=unchanged. Then one real run (NOT_STARTED before 2027-01-02).
gcloud run jobs execute pilot-daily --region=$REGION --args=deploy/cloudrun/pilot_job.py,--check --wait
gcloud run jobs execute pilot-daily --region=$REGION --wait
gcloud run jobs add-iam-policy-binding pilot-daily --region=$REGION --member=serviceAccount:$S --role=roles/run.invoker
gcloud scheduler jobs create http pilot-daily --location=$REGION --schedule="10 7,13,19 * * *" --time-zone=Etc/UTC \
  --uri=https://run.googleapis.com/v2/projects/$PROJECT_ID/locations/$REGION/jobs/pilot-daily:run --http-method=POST \
  --oauth-service-account-email=$S
```
Three runs a day are retries of one daily step: a repeat adds nothing, and a missed day is fetched by the next run and
counted as fetched later. Read the logs for `PILOT_RUN` / `PILOT_FAILED`; a failed step ends the execution with code 1.
A new image reaches the job only with `gcloud run jobs update pilot-daily --image=...`.

| What the page says | Meaning | Do |
| :--- | :--- | :--- |
| Daily job is late | no snapshot for 36 hours | `gcloud run jobs executions list --job=pilot-daily`; execute once by hand |
| `archive_did_not_answer`, `archive_refused` | the publisher is unreachable from the region | wait; the next run repeats |
| `terms_changed_since_the_approval` | new Dataset Terms | stop; read and approve them before any change |
| `published_file_changed` / `published_file_is_gone` | the publisher changed a file that was read | stop the schedule; the old figures stay; decide on the facts |
| Error 503 `snapshot_damaged`, `snapshot_missing`, `snapshot_chain_broken` | a stored snapshot is not what was written | `pilot_job.py --verify`; nothing is written while it fails |

**Stop or roll back** (snapshots stay):
```bash
gcloud scheduler jobs pause pilot-daily --location=$REGION            # stop; `resume` continues and recovers the gap
gcloud scheduler jobs delete pilot-daily --location=$REGION --quiet; gcloud run jobs delete pilot-daily --region=$REGION --quiet
gcloud run services update trade-terminal --region=$REGION --remove-env-vars=TRADE_PLATFORM_PILOT_SNAPSHOTS \
  --remove-volume-mount=/pilot --remove-volume=pilot
gcloud run services update-traffic trade-terminal --region=$REGION --to-revisions=<previous revision>=100   # the old image
```
Copy of the evidence: `gcloud storage cp -r gs://$PILOT ./pilot-backup`, then
`PILOT_DIR=./pilot-backup python deploy/cloudrun/pilot_job.py --verify`.

**End.** February's funding is published in early March: keep the schedule until the page no longer says funding is
incomplete, then delete the schedule. The trial ends 2027-03-11. The two-year tracking judged in 2029 is longer than this
setup was sized for.

**Expected monthly cost** (3 runs a day; prices read 2026-12-29 from cloud.google.com/run, scheduler, storage and
secret-manager pricing pages; an estimate, not a guarantee):
| Item | Use | Free allowance | Expected |
| :--- | :--- | :--- | :--- |
| Run job, 1 vCPU / 0.5 GiB, billed at least 1 minute | 90 runs; 1 to 5 minutes each (assumed: up to 720 small downloads; not measured against the archive) | 240,000 vCPU-s, 450,000 GiB-s per billing account | at most 27,000 vCPU-s: 0 |
| Scheduler | 1 job | 3 jobs per billing account | 0 (else 0.10 USD) |
| Storage, europe-west1 | about 90 snapshots of 25 to 50 KB, a few MB | none in this region | under 0.01 USD |
| Operations | about 200 writes/lists and 400 reads, plus page views | none in this region | under 0.05 USD |
| Network | inbound downloads; uploads inside the region | inbound is free | 0 |
| Secrets, database | none added | | 0 |
The terminal service and the image registry cost what they cost today (table below). Invented-data measurement: 42 days
restored and checked in 2 seconds with 128 MB of memory, without the network.

## Cost and limits (verify in Billing -> Reports; figures are the published free tiers as last known)
| Item | Setting | Expected |
| :--- | :--- | :--- |
| Cloud Run | 1 vCPU / 1 GiB, min 0, max 1, request-based CPU | idle = 0; low traffic inside the monthly free vCPU-s/GiB-s/requests allowance |
| Artifact Registry | cleanup keeps the 2 newest, deletes older than 7 days; image ~0.5 GB compressed | at or just above the 0.5 GB free tier: cents/month, covered by trial credit |
| Cloud Storage | 1 bucket, < 1 MB synthetic (<= 16 MB real) | europe-west1 is outside the Always Free US regions: negligible, covered by credit |
| Secret Manager | 4 secrets (+ `owner-dsn` during the pilot); old rotated versions disabled | within 6 free active versions |
| Cloud Storage (acquisition) | 1 private bucket, one manifest of a few KB, 30-day retention | negligible |
| Cloud Run job | `phase1b-acquire`, 768 MiB, minutes per run, max-retries 0 | inside the free monthly allowance |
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
gcloud run jobs delete phase1b-acquire --region=$REGION --quiet   # if still present
gcloud storage buckets update gs://$PROJECT_ID-acquisition --clear-retention-period; gcloud storage rm -r gs://$PROJECT_ID-acquisition
gcloud artifacts repositories delete trade --location=$REGION
gcloud storage rm -r gs://$PROJECT_ID-evidence
gcloud storage cp -r gs://$PROJECT_ID-pilot ./pilot-backup && gcloud storage rm -r gs://$PROJECT_ID-pilot   # section 13, if it ran
for n in lite-reader-dsn operator-token view-token session-secret; do gcloud secrets delete $n; done
```
The image is portable to any Docker host with the same six environment settings (see
`entrypoint.sh`); pick the next free host before the date.

## 8. GitHub automation (keyless, browser-first; deploy and read-only audit only)
Status: ACTIVE (issue #341). Audit: status run 49345385012 and scoped cleanup run 49348550208 (`CLEANUP_VERIFIED_SCOPED`,
2026-12-14). Deploy: run 49366832849 (2026-12-14 23:28 UTC), source `9d7cd8c`, revision `trade-terminal-00011-4p6`,
`SMOKE_PASS` 26/26, approval gate exercised. The actual WIF provider ID is `github-actions` (not `repo` as written in 8a/8b).
Not activated: any job-starting workflow, scoped Neon writer, Routine or Cloud Scheduler.
Two workflows, two service accounts, two protected GitHub environments. No key is stored; each run gets a short-lived token.
Deferred on purpose (separate blocked capability; design in 8c): a job-starting workflow and a scoped Neon writer. Any authorized
acquisition, export and verification stays an owner-only manual action (section 11). Before such a runner can exist it needs: a scoped
writer role instead of the owner DSN, job creation by a trusted reviewed workflow (not five hand-made jobs per day),
authorization bound to the exact image digest, day and mode, and a replay/overlap guard that covers the whole execution
(an `--async` start releases workflow concurrency immediately).

| Workflow | Service account | Environment | Can do |
| :--- | :--- | :--- | :--- |
| `deploy-cloudrun` | `trade-deployer` | `cloudrun` | build from tracked files on the GitHub runner, push to Artifact Registry, roll `trade-terminal`, smoke (the accepted real dataset is required) |
| `cloudrun-audit` | `trade-auditor` | `cloudrun-audit` | read-only: status; cleanup verification; allowlisted marker fields of one exact job execution |

Properties: manual dispatch, `main` only, deploy needs the exact main SHA, no stored credentials, tracked-only Docker
context (`git archive`), audit output restricted to allowlisted fields because the repository and its logs are public, and
cloud errors fail the run instead of reading as empty. Tests: `tests/test_cloudrun_workflows_contract.py`; also run
`actionlint` on both files.

### 8a. One-time owner setup (Google Cloud console, project selected)
Cost and API honesty: Workload Identity Federation and IAM are not billed, and Actions on a public repository is free, but
this needs three APIs that may not be enabled yet: **Security Token Service**, **IAM Service Account Credentials** and
**Cloud Resource Manager** (APIs & Services -> Library). Enabling an API is a project change that needs your approval;
confirm each shows no price before enabling, otherwise stop. The Artifact Registry image and logs stay within the trial's
existing allowances. The EUR 5 budget is an alert only, not a spending cap; keep checking Billing -> Reports.
1. **Service accounts** (IAM & Admin -> Service accounts -> Create): `trade-deployer`, `trade-auditor`. Grant nothing at creation.
2. **Workload Identity Federation** (IAM & Admin -> Workload Identity Federation -> Create pool): pool ID `github`; add an
   OIDC provider `repo`, issuer `https://token.actions.githubusercontent.com`. Attribute mappings:
   `google.subject=assertion.sub`, `attribute.workflow_ref=assertion.workflow_ref`, `attribute.environment=assertion.environment`.
   Attribute condition (immutable repository and owner IDs, not the renameable name; the exact workflow/environment pairs):
   `assertion.repository_id=='1329936202' && assertion.repository_owner_id=='183083267' && assertion.ref=='refs/heads/main' && assertion.event_name=='workflow_dispatch' && ((assertion.workflow_ref=='omerasik/investing_tradin_platform/.github/workflows/deploy-cloudrun.yml@refs/heads/main' && assertion.environment=='cloudrun') || (assertion.workflow_ref=='omerasik/investing_tradin_platform/.github/workflows/cloudrun-audit.yml@refs/heads/main' && assertion.environment=='cloudrun-audit'))`
   (`workflow_ref`, not `job_workflow_ref`: GitHub documents the latter for reusable workflows.)
3. **Per-account impersonation** (pool -> Grant access -> select the service account -> "Only identities matching": attribute
   `workflow_ref`, value exactly; this is the `roles/iam.workloadIdentityUser` grant on that account):
   - `trade-deployer`: `omerasik/investing_tradin_platform/.github/workflows/deploy-cloudrun.yml@refs/heads/main`
   - `trade-auditor`: `omerasik/investing_tradin_platform/.github/workflows/cloudrun-audit.yml@refs/heads/main`
   Exactly one workflow-specific grant per account. Do **not** add an environment-only or any second grant: IAM allow grants
   are additive (OR), so it would widen impersonation. The pairing deploy -> `cloudrun`, audit -> `cloudrun-audit` is enforced
   by the provider condition above; a token for any other pair is rejected before a grant is evaluated.
4. **Roles** (no Owner/Editor/Admin, no billing, no `jobsExecutorWithOverrides` anywhere):
   - `trade-deployer`: Artifact Registry Writer on repository `trade`; Cloud Run Developer on service `trade-terminal`;
     Service Account User on `trade-terminal-run`.
   - `trade-auditor`: custom role `tradeAuditReadOnly` (IAM & Admin -> Roles) with only `run.services.get`, `run.services.list`,
     `run.jobs.get`, `run.jobs.list`, `run.executions.get`, `run.executions.list`, `logging.logEntries.list`,
     `storage.buckets.get`, `storage.buckets.getIamPolicy`, `iam.serviceAccounts.list`, `secretmanager.secrets.list`,
     `resourcemanager.projects.getIamPolicy`; granted at project level. The console is the authority on valid permission
     names and which are allowed in custom roles: drop a rejected one (that check then fails visibly), never widen. Log read
     covers the whole project's logs, so the workflow prints only allowlisted fields.
5. **Billing**: confirm the account still reads "Free trial" with remaining credit before any run; if not verifiable, stop.

### 8b. GitHub settings (https://github.com/omerasik/investing_tradin_platform/settings)
1. Environments -> New: `cloudrun` (Required reviewers = you; deployment branches = `main`) and `cloudrun-audit`
   (deployment branches = `main`). Verify that approval is requested on the first dispatch before trusting it.
2. Variables (Secrets and variables -> Actions -> Variables; not secret): `GCP_PROJECT_ID`, `GCP_WORKLOAD_IDENTITY_PROVIDER`
   (`projects/<number>/locations/global/workloadIdentityPools/github/providers/repo`), `GCP_DEPLOY_SERVICE_ACCOUNT`,
   `GCP_AUDIT_SERVICE_ACCOUNT`. Secret `TERMINAL_VIEW_TOKEN` on environment `cloudrun` only.
3. Actions -> General: workflow permissions read-only; fork-PR approval stays on; `main` branch protection stays required. No
   Personal Access Token or key file is created for this.
4. First runs: `cloudrun-audit` `status`, then `cleanup`. Deploy only with the exact merged main SHA after review.

### 8c. Phase 2A acquisition runner (design only; not built, not activated)
Answers the prerequisites listed at the top of section 8. Nothing here is approved or built in PR #343; building it is a
separate PR, and running it still needs per-scope owner authorization and provider-terms acceptance.

1. **Scoped writer, sized from measured paths.** A Neon login `acq_writer` created by you in the Neon console: `NOINHERIT`, not a
   member of `neon_superuser` or any owner-like role, owns no object, no `CREATEDB`/`CREATEROLE`. Its grants are the exact
   tables and columns the runtime actually touches, not a schema-wide `SELECT`: the implementation PR must record them from a
   real run of acquisition, export, a resumed run after an interrupted checkpoint, and an integrity-conflict refusal (statement
   logging on a disposable database), then prove each path passes under that role and fails without each grant. Starting point
   only, from a local fixture run: inserts land in `historical_raw_observations`, `historical_normalized_observations`,
   `historical_ingestion_checkpoints`, `historical_dataset_versions`, `historical_dataset_members`,
   `historical_ohlcv_volume_semantics`, `crypto_reference_price_observations`, `open_interest_observations`, and
   `research_frame_manifests` for the export; zero updates, zero deletes, no owned sequences. No `UPDATE`, `DELETE`, `TRUNCATE`
   or DDL; onboarding and feature tables are out (onboarding a new instrument stays owner-run). Its DSN lives only in Secret
   Manager (`acq-writer-dsn`), readable only by the job's runtime account. No owner DSN or owner password in any job.
2. **Separate identities.** A new job-image updater (for example `trade-acq-updater`) with `roles/run.developer` on the two
   acquisition jobs only and Service Account User on the job runtime account only. The existing `trade-deployer` keeps exactly
   its `trade-terminal` rights and gains nothing; the terminal deployer never touches acquisition jobs and vice versa. The
   runner identity gets `roles/run.invoker` on the two jobs only, never `jobsExecutorWithOverrides`.
3. **Authorization is reviewed code, bound to an image digest.** A committed, append-only allowlist, one immutable entry per
   admitted scope (symbol, UTC day, source contract, mode, terms statement, `authorized_by`, `authorized_on`), baked into an image
   built from the exact main SHA. The job refuses to run unless its own image digest equals the digest the reviewed deploy
   recorded for that SHA. Changing a scope is a new entry, never an edit.
4. **One fixed-argument job per mode** (`p2a-acquire`, `p2a-export`). Stored args never change; the job processes the oldest
   admitted scope that is not yet verified, re-verifies it, and stops.
5. **Overlap, capacity and replay.** A single global advisory lock across all symbols (one acquisition at a time) in addition to
   the per-window lock of `scheduled_historical_acquisition_v1`. Before each scope the job reads actual database size
   (`pg_database_size`) and refuses if the measured growth budget would pass the 400 MiB ceiling; it also requires a fresh dated
   Neon console reading in the allowlist entry, and stops when either is missing or stale. Replays are no-ops through sealed
   dataset identity and the checkpoint resume; an integrity conflict fails closed. One task, `--max-retries=0`; at most one
   owner-dispatched re-run per scope after a reported failure.
6. **Results** come back through the existing `cloudrun-audit` execution read, with the `MEASURED`, `POST_ACQUISITION_VERIFIED`
   and `EXPORT_*` markers added to its allowlist. No raw data, DSN or private log leaves the project.
7. **Cost.** Manual dispatch only (no Cloud Scheduler, no Routine), minutes per run inside the Cloud Run job allowance; check
   Billing before enabling. Cloud Storage in europe-west1 is not an Always Free region, so any frame storage there draws on the
   trial credit and must be measured and bounded first.
