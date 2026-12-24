# Deployment Runbook

## Phase 1A synthetic browser acceptance

Run this development check on Codex Cloud (Linux) with the repository's Python
development/analytics dependencies, frozen web dependencies, Docker's local
`postgres:16-alpine` image and Chromium installed. Use the existing environment
setup for dependency installation. From the repository root:

```sh
(cd web && NEXT_TELEMETRY_DISABLED=1 pnpm exec next build)
PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium \
  .venv/bin/python -m scripts.run_phase1a_acceptance
```

Omit `PLAYWRIGHT_CHROMIUM_EXECUTABLE` if Playwright's own Chromium is installed.
The runner creates a new container, roles, test credentials, working directory
and loopback service endpoints. It never uses an existing database or historical
archive. The production dashboard build is started against an isolated synthetic
API in Lite read-only mode. The browser checks the authenticated terminal,
chart and persisted Strategy Lab results twice around a service restart. Then
the seeder repeats the same study to prove canonical identity and result parity.
SQL privilege tests run independently of the reader's read-only session default.

The JSON output is an acceptance receipt with dataset/study/manifest identities,
trial outcomes, resource measurements and replay results. Redirect stdout to
retain it locally. Services, fixture files and the disposable database are
cleaned up after the run. The single seed process is capped at 120 seconds
and checked against a 1 GiB RSS ceiling. This check covers the synthetic
engineering path only. Keep the fixture out of historical and deployment
evidence. The test does not qualify a production image.

## Phase 1B single-day replay

Status on 2026-12-04: **blocked for real data acquisition**. The predeclared
source is Bybit linear perpetual BTCUSDT for **2026-08-01 UTC**, before the
untouched holdout. The exact [archive URL](https://public.bybit.com/trading/BTCUSDT/BTCUSDT2026-08-01.csv.gz)
responded HTTP 200 to HEAD, with 18,398,916 compressed bytes, Last-Modified
2026-08-02 01:09:10 UTC and ETag `"3f78fb0f7cc9902007d701cbf6c6d2c9-3"`.
Only headers were obtained. The ETag is opaque. Last-Modified is HTTP
metadata. Neither establishes content integrity or historical publication time.

The [Bybit terms PDF](https://www.bybit.com/common-static/compliance/legal/BYBIT/50238b348662616a6b9c36dc408b0298.pdf)
linked from the official legal catalog includes restrictions on download and
retrieval in §6.3(k) and on reproductions and derivatives in §§40.1 and 40.4(a)
in the version applicable on the check date. The applicability to this archive
and the account's jurisdiction and any overriding archive grant are unresolved.
Obtain official, applicable permission covering acquisition, private cloud
retention of originals, bar derivation and authenticated personal display.
Retain the clause or provider reference with the source admission. Public
visibility and technical access alone do not authorize any of these uses.

Other sources were considered. Binance publishes daily files but no explicit
dataset license was established. Kraken's official packages are full or
quarterly and do not fit the single-day byte budget. Coin Metrics offers
CC BY-NC 4.0 datasets, but those daily datasets do not provide the required
venue-level BTCUSDT executions compatible with this contract. The official
[Coinbase market-data terms](https://www.coinbase.com/legal/market_data)
allow narrow personal/research access subject to display and manipulation
restrictions, and a Coinbase product is not this underlying venue contract.
[Deribit](https://docs.deribit.com/) offers a time-filtered public trades API,
but its instrument and exchange would change and this check did not establish
a comparable private retention and display grant. Do not silently substitute
provider, product, or date.

### Zero-cost alternative selected for admission

Tardis.dev documents keyless access to the first UTC day of each month.
The official [exchange metadata](https://api.tardis.dev/v1/exchanges/bybit)
lists Bybit Derivatives `BTCUSDT` as a perpetual instrument with trades.
The candidate keeps the original instrument, venue and date, but changes the
delivery source to a vendor recording. The API documents 404 for HEAD and
an MD5 response header for downloads. File size and byte availability remain
unproven; there has been no market-data GET. If approved, use bounded
streaming, verify the publisher digest and record an independent SHA-256.

The [Tardis data licence](https://docs.tardis.dev/legal/terms-of-service.md)
expressly applies to free samples. Permitted Use includes internal and
personal research. Clauses 9.1–9.2 allow download, storage, derivation and
viewing by the customer, with no external charting or sharing. Clause 9.4
provides continued/perpetual use subject to the agreement and upstream
restrictions. Clause 9.6 permits confidential cloud processing on behalf of
the customer. These are dataset terms, independent of any client software
license. No Belgium-specific exclusion was found in the cited license.
Applicability and any upstream restrictions still need to be confirmed for
the owner and this dataset. Keep bytes and artifacts out of public GitHub
and shared services. [Dataset documentation](https://docs.tardis.dev/downloadable-csv-files/api.md)

The earlier Tardis source contract (Phase 3D.9S.2B) authorizes schema
semantics only and expressly excludes historical acquisition. Owner
admission must accept the terms and name the exact Tardis sample, scope,
and confidential cloud use under CONTRIBUTING.md. Do not activate a
subscription or supply credentials. Retain the original direct-archive
preselection, and give any admitted Tardis input a different provider and
dataset identity. Keep exchange event and vendor recorder timestamps
separate. Neither establishes historical CSV publication timing. Use the
existing Decimal aggregation, storage and chart layers after source-specific
field/ordering and duplicate validation. Do not relabel the vendor CSV as
the Bybit archive or enable research scoring.

The offline input contract uses the original archive and canonical acquisition
manifest. Public mode currently fails closed even when given a reference.
When rights are established, qualify acquisition and the admitted real
archive separately before enabling public mode. The synthetic probe verifies
compressed and decompressed SHA-256, preserves source metadata and reports
coverage. It uses the canonical strict parser, Decimal bars and immutable
research window. From the repository root, reproduce it with the Phase 1A
toolchain and a current dashboard build:

```sh
probe=$(mktemp -d)
.venv/bin/python - "$probe" <<'PYTHON'
import json
import subprocess
import sys
from pathlib import Path
from tests.test_phase1b_replay import write_probe_input

root = Path(sys.argv[1])
raw, manifest = write_probe_input(root)
receipts = []
for name in ("first", "repeat"):
    result = subprocess.check_output(
        [sys.executable, "-m", "scripts.phase1b_replay", "--mode", "probe",
         "--archive", str(raw), "--source-manifest", str(manifest),
         "--output", str(root / name)],
        text=True, timeout=120,
    )
    receipts.append(json.loads(result))
keys = ("dataset_id", "dataset_content_hash", "chart_manifest_hash",
        "bar_logical_content_hash", "coverage", "source")
assert all(receipts[0][key] == receipts[1][key] for key in keys)
PYTHON
PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium \
  .venv/bin/python -m scripts.run_phase1b_acceptance "$probe/first"
```

The Codex probe retained 1,440 complete minutes from 2,880 generated trades in
both runs. The first run used about 0.73 seconds and 98 MiB peak RSS. The browser
accepted 24 hourly candles. These resource measurements apply to the generated
probe. The compressed input (128 MiB), expansion (1 GiB), and trade-row
(750,000) limits are conservative admission bounds and do not qualify the
publisher's file or establish its peak memory. A real archive that exceeds a
bound must be refused pending separate evidence and review.

As in Phase 1A, use a checkout without dashboard dotenv files. The browser
acceptance reads the conformed series in both direct API and authenticated UI
paths and verifies no chart fallback, study results, command submission or
live execution. The source event clock and unknown publication lag remain
separate. No decision-time, scoring or net return authority is added. Do not
put archive bytes, private permissions or credentials in Git, CI artifacts or
the dashboard. Use an admitted local input and resource budget before starting
any real replay.

## Research Terminal Lite

### Hosted readiness after the three-study phase (P0.4D.1)

Use [the hosted readiness and transfer procedure](LITE_HOSTED_READINESS.md).
Its disposition is **BLOCKED** until the admitted image/security smoke and
private export/independent restore reconciliation pass. No cloud resources or
private transfers are authorized by this readiness phase. The older one-day
bootstrap below is historical: `initialize_database` alone does **not** preserve
the three studies, 252 trials/results, events or manifests. Do not run `prepare`,
bootstrap migrations or restore against the working local Lite database.

### Three-market offline studies (P0.4C.2B)

The offline launcher now admits exactly the three verified August 1–14, 2026
datasets. It derives each study through the unchanged `strategy_lab.build_study`
and `breakout_channel` evaluator; UUIDs are never relabelled:

| Market | Dataset UUID | Canonical study UUID |
| --- | --- | --- |
| BTC | `e5942fd6-42f4-5ad2-8b34-09bae2996db6` | `020fe0da-b880-54fb-be1b-52cee81bbd7f` |
| ETH | `d3436b40-3d8b-58e1-987f-82dc0d08c95f` | `761c1b42-fb0e-53ec-aaec-6bb5931895cc` |
| SOL | `04b8964d-5053-5783-b390-93d916e0a06e` | `c187ee85-932a-535a-b147-13821a9ac24b` |

```powershell
# BTC remains the backwards-compatible default; its completed replay is a no-op.
.venv\Scripts\python scripts/terminal_lite_research.py run
.venv\Scripts\python scripts/terminal_lite_research.py run --dataset-id d3436b40-3d8b-58e1-987f-82dc0d08c95f
# Run SOL only after ETH's accepted supervisor receipt and full integrity audit.
.venv\Scripts\python scripts/terminal_lite_research.py run --dataset-id 04b8964d-5053-5783-b390-93d916e0a06e
# Repeat each invocation to verify persisted idempotence; never retry failures automatically.
node web/scripts/smoke-terminal-lite.mjs --require-three-studies
```

Before any search write, admission verifies the exact verified dataset set,
the original container/database/reader grants and **existing** cluster pin,
every persisted study identity and trial definition, every stored result hash,
full queue denominator and each existing canonical manifest. Unexpected studies,
changed identities/results/manifests and a missing/replaced pin are refused.
The original complete BTC manifest remains pinned to the hash below. Every
successor also needs its predecessors' completed manifests and accepted host
resource receipts. No automatic multi-study campaign is exposed.

Receipts under `terminal-lite/research-pilot/` include actual outcome counts,
canonical manifests, representative stored metrics, host/process measurements
and SHA-256 digests of every column in all six study/trial/queue/result/event/
manifest tables. Each invocation checks that other studies stay byte-identical;
a completed replay must preserve both counts and these complete row digests.
The 64 MiB database ceiling, 512 MiB worker caps, single core/worker and 120-second
per-study deadline remain unchanged. A host refusal is a stop, never a reason
to weaken a resource floor.

The existing authenticated Strategy Lab and symbol-scoped terminal readers
discover these studies from actual dataset catalogue bindings. The bounded
browser smoke verifies all 84 API trial identities, result hashes and metric
text per study against its completed canonical manifest. Existing comparison
contracts require frozen candidate sets: without them, all selected studies
are explicitly listed in `studies_without_frozen_set`, with no comparison rows,
ranking or composite score. This phase does not freeze candidates to populate
that view. Read the studies' stored search metrics in Strategy Lab; unsupported
candidate/cross-study ranking, validated economics and profitability remain
unavailable. All original gross/development/2-second-lag, SELECT-only API,
holdout and execution restrictions below still apply.

### First offline BTC study (P0.4C.2A)

The browser-facing Lite API remains SELECT-only and rejects every mutation.
Research is a separate, explicitly invoked local process using the existing
`lite_owner` writer; no command worker or execution authority is enabled:

```powershell
.venv\Scripts\python scripts/terminal_lite_research.py run
# Repeat the same command only to resume this study or verify its completed no-op.
# With the existing Lite API/dashboard running:
node web/scripts/smoke-terminal-lite.mjs
```

This bounded launcher currently requires Windows. It exposes no alternate DSN,
family, dataset, retry or execution arguments. It strips inherited platform/DB
settings, admits only the independently capped Lite container on loopback:5441,
re-proves the active BTC Aug01..14 dataset and canonical study declaration, then
checks the actual PostgreSQL database/user/version/address/schema, reader grants,
cluster pin, existing study identity and trial definitions before writing. It
never opens the original research database. Another study or changed dataset,
canonical SDK identity, cluster, grants or resource limits causes refusal.

The unchanged `strategy_lab.py` declaration and canonical evaluator/ledger run
the complete **84-point breakout_channel** space: **64 EVALUATED and 20
INADMISSIBLE_PARAMETERS**, zero failed/pending trials in the measured run. All
84 results retain their original ordinals and multiple-testing denominator.
The existing worker runs in the supervised process rather than spawning a pool;
other CLI/API callers keep their previous behavior. No family/domain, evaluator,
numeric/financial convention, schema, cost model or lag policy is changed.

Study `020fe0da-b880-54fb-be1b-52cee81bbd7f` binds exactly BTC dataset
`e5942fd6-42f4-5ad2-8b34-09bae2996db6`. The persisted complete manifest hash is
`67e4c918caa21cebab952f94d8829de0b164e856616b6bd6763c9b18f201b795`.
The second complete invocation preserves all study/trial/result/event/manifest
counts and the manifest hash: it performs no new evaluations. Receipts and
negative/stop logs remain outside Git under `terminal-lite/research-pilot/`.
Results and exact metric text are read from PostgreSQL through the existing
Strategy Lab list, detail, pagination, outcome filters and trial readers.
`/strategy-lab?study=020fe0da-b880-54fb-be1b-52cee81bbd7f` opens the study.

**These are SEARCH_NON_AUTHORITATIVE, gross, development-only results on a
short 14-day sample, with the existing 2-second declared research lag. Trading
costs are unverified and profitability is not validated.** No candidates are
frozen, no Decimal/validation/walk-forward/holdout result is generated, and
those unsupported results remain unavailable. Near ties retain the canonical
search diagnostics; no authority is inferred. No fees/spread/slippage/funding
amounts or execution trades are invented. Research action endpoints, paper,
brokers and live execution stay disabled.

The existing 16 MiB evidence ceiling is unchanged. The offline process has one
worker, one logical core, one numeric/Arrow I/O thread, 512 MiB process commit
and working-set caps, and a 120-second external deadline. The local host guards
retain a 24 GiB disk floor, 512 MiB physical-RAM reserve (1 GiB at admission)
and 1 GiB commit headroom; Lite database size is refused above 64 MiB. A hard
stop retains already committed queue/results and negative receipts, without
automatic retry or fabricated completion. PostgreSQL's existing 256 MiB/0.5 CPU,
connection and chart/query limits remain unchanged.

Measured complete study: 26.01 s worker wall / 24.73 s CPU, 127.8 MiB peak RSS /
145.0 MiB peak commit. Database grew from 20,347,927 to 20,823,063 bytes (about
19.86 MiB total). No source frames, previous subset or original research DB
were changed. The initial pre-write check refused PostgreSQL's CIDR address
text versus Docker's host text; comparing `host(inet_server_addr())` resolved
the representation mismatch without changing the expected server identity.
That stopped attempt registered zero studies and remains in private receipts.

### Verified multi-day window (P0.4C.1)

The explicitly selected common window is **2026-08-01 through 2026-08-14 UTC**:
**20,160 minute bars per market / 60,480 total**. The later 2026-08-05..18
candidate was refused because SOL's retained 2026-08-15 frame has 1,439 rows
and no 21:56 UTC bar. No missing minute is filled or carried forward, and
there is no automatic date-window substitution. The selected dates are before
the untouched 2026-08-20 holdout boundary.

On the already prepared Lite host, this procedure performs no database migration:

```powershell
.venv\Scripts\python scripts/terminal_lite.py prepare-window --from 2026-08-01 --to 2026-08-14
.venv\Scripts\python scripts/terminal_lite.py verify --subset subsets/2026-08-01_2026-08-14
.venv\Scripts\python scripts/terminal_lite.py activate --subset subsets/2026-08-01_2026-08-14
.venv\Scripts\python scripts/terminal_lite.py serve
# From web/, in another shell:
node scripts/smoke-terminal-lite.mjs
```

`prepare-window` requires explicit dates and 7..14 days. It reads only retained
archive/day manifests and Parquet, reuses the canonical
`build_research_bar_dataset_v1(require_continuous=True)`, and verifies every day
and the complete window's exact Decimal row hash. A complete UTC minute grid
and NULL market knowledge time are required. Startup re-proves the retained
day frames and their exact concatenation before connecting to the Lite reader.
Missing/corrupt days or objects, extra catalogue records, changed identities or
bindings, incomplete minute grids, mismatched dates, excessive size and holdout
overlap are refused. The chart ceiling stays **NO_TIMING_AUTHORITY**.

No dataset format or evaluator changes: the existing `terminal-lite-v1`
sidecar accepts the legacy `utc_day`, or explicit `first_utc_day`, `last_utc_day`,
`day_count` and original day-frame bindings. Actual dataset UUID/content hashes
come from the canonical research-window builder, and differ from the one-day
and original long-window datasets. Source metadata/hashes remain intact; raw
archives are not downloaded or copied.

The new root is fully verified in staging, then atomically published under
`~/.trade_platform/terminal-lite/subsets/2026-08-01_2026-08-14`. Existing roots
are never overwritten. `activate` verifies both roots and atomically writes
`active-subset.local.json`, pinning content hashes and recording the previous
root. Stop the serving launcher before switching, then restart: a running API
keeps its startup root. The prior `evidence/` directory remains unchanged and
is still the default when no selector exists. To recover it:

```powershell
# Stop the Lite API/dashboard launcher first (Ctrl+C).
.venv\Scripts\python scripts/terminal_lite.py activate --subset evidence
.venv\Scripts\python scripts/terminal_lite.py serve
```

If the currently selected root/selector is corrupted, add `--recover` to the
explicit `activate --subset evidence` command. This bypasses only admission of
the broken current selection; the requested recovery root must still fully
verify. There is no automatic substitution of a different historical window.

Measured preparation on 2026-10-28: **10,354,390 bytes / about 9.87 MiB** total
evidence, including retained day frames and canonical window objects; the
**16 MiB ceiling is unchanged**. Preparation took 63.91 s wall / 23.08 s CPU,
with 93,425,664 bytes peak RSS (about 89.1 MiB), admitted under one logical CPU,
one numeric/Arrow I/O thread, a 512 MiB process limit and a 120 s external wall
deadline. Windows uses the existing Job Object helper; POSIX uses an address-space
limit and requires CPU-affinity support. Actual preparation was measured on
Windows; the POSIX path is not a hosted-resource validation. Preflight found
about 5.3 GiB available RAM and 24.2 GiB free disk.
The previous root remains separate at about 0.4 MiB. PostgreSQL and chart limits
below remain unchanged; native application RSS is still measured, not OS-capped.
The 11-visit multi-day browser smoke measured API peak RSS about 169 MiB and
Next.js development server peak RSS about 718 MiB, within the existing roughly
2.5 GiB local application allowance plus Docker/OS overhead. Authentication,
all four timeframes, minute paging, provenance identities and unavailable
study/comparison states passed; no study results were generated.
Full dataset identities and measured preparation resources are retained outside
Git in `terminal-lite/preparation-2026-08-01_2026-08-14.local.json`.

`verify` runs portable isolation/provenance/chart checks and a separate real-data
acceptance harness, each with a 120 s subprocess deadline. It covers legacy
compatibility, exact multi-day identities and aggregation, all timeframes,
minute paging, corruption/missing-day/mismatch/holdout refusal and rollback.
The bounded browser smoke checks three markets, all four timeframes, an earlier
minute page, provenance identities/navigation, authentication and refusal states.
Its range and screenshots stay outside Git under
`terminal-lite/browser-smoke/<first>_<last>/`. No retained data or settings ship
in Git. Window preparation itself generates no study/trial, trades, performance
or comparison results. Only the separately invoked BTC pilot above adds genuine
search results; unsupported evidence and execution restrictions remain intact.

### Original one-day bootstrap and baseline

P0.4A provides a local read-only demonstration through the existing FastAPI,
Next.js, chart, Strategy Lab, terminal and research data-plane readers. It does
not query, dump, copy, seed, reset or migrate `trade_platform_research` or its
`0062` volume. `compose.lite.yml` owns only project `trade-terminal-lite`, database
`trade_terminal_lite`, PostgreSQL 16 and volume `trade-terminal-lite_lite_pgdata`.
The local database port is 5441; API and dashboard use 8011 and 3011 on loopback.

### Reproduce locally

Install the repository's Python dev and analytics dependencies and the existing
web dependencies. Docker Desktop must be running. Existing retained archive
day records/manifests and Parquet objects must be present; preparation does not
download anything. The default sources are `~/.trade_platform/public-archive`
and `~/.trade_platform/research-data`; explicit `--archive-root` and
`--source-root` overrides are available. Neither source is modified.

```powershell
.venv\Scripts\python scripts/terminal_lite.py prepare
.venv\Scripts\python scripts/terminal_lite.py verify
.venv\Scripts\python scripts/terminal_lite.py serve
# In another shell, from web/:
node scripts/smoke-terminal-lite.mjs
```

Open `http://127.0.0.1:3011/terminal`. Obtain `dashboard_password` from
`~/.trade_platform/terminal-lite/settings.local.json`; do not paste this file
into logs or source control. Operator, database, dashboard and session secrets
are independently generated. Ctrl+C stops this launcher's API/dashboard child
processes. `python scripts/terminal_lite.py stop` stops only the Lite PostgreSQL
service and preserves its disposable volume. Restart with `prepare` then
`serve`. Preparation re-verifies the existing subset and applies canonical
migrations only to its constructed Lite target. It strips inherited research,
test and dashboard configuration so another DSN cannot take precedence.

The smallest useful existing source granularity is a verified archive day.
The latest common retained day before the untouched holdout is **2026-08-18 UTC**.
Each market has 1,440 one-minute bars: 4,320 total. These are real historical
Bybit public archive event-time values, with **NO_TIMING_AUTHORITY** as the chart
claim ceiling. This is not a verified publication-lag, performance or profit
claim. Each original day frame is byte- and logical-hash verified; its original
archive file identity, retrieval metadata and retention record are retained.
Raw archives previously evicted under the existing retention policy are not
downloaded or re-derived. The supported `build_research_bar_dataset_v1` path
creates the one-day windows. Their Decimal row hashes must equal the source day
hashes. New window identities describe the actual subset; parent identities
are never relabelled as smaller datasets. Provenance is in
`~/.trade_platform/terminal-lite/evidence/lite-provenance.json`.

Bars remain in the content-addressed filesystem data plane; they are not
duplicated into SQL price rows. The PostgreSQL control-plane catalog is fresh.
There is no supported standalone import of the available walk-forward exports
into the complete study/trial/frozen-candidate ledger. The original full-window
study identities cannot be attached to one-day windows. Accordingly there are
zero loaded studies, trials, trades or performance results. Strategy Lab and
comparison navigation retain explicit unavailable/empty states. No synthetic
fixture is loaded. Creating new results or copying the original SQL ledger is
outside this Lite delivery.

The dedicated `lite_reader` login has SELECT grants, no schema/database CREATE,
and default read-only transactions with a 5-second statement timeout. The Lite
factory refuses another database/login, PostgreSQL major version, mismatched
subset or schema revision (v1 pins current head `20261021_0068`). It has no
command ledger, paper OMS, worker, capture root, price-source policy or broker.
Every non-GET/HEAD/OPTIONS API request is refused. The existing legacy generic
`/health/ready` reports platform build capabilities, including paper capability;
use **`/health/lite-ready`** for actual Lite readiness and disabled execution
flags. Readiness uses the canonical query lock and a database read. Browser
authentication uses the existing signed HttpOnly/SameSite session and server-only
API bearer token. Local mode is not a claim of production OIDC/RBAC readiness.

### Schema revision `20261021_0068` (backtest trade ledger) — migration runbook

Additive only: creates `backtest_trade_ledgers` and `backtest_trades` (immutable
triggers, CHECKs, FKs to existing `research_experiments`, `strategy_versions`,
`dataset_versions`). No existing table, column or row is altered. Nothing below is
performed by CI or by a pull request; every hosted step needs the owner's approval.

1. **Preflight (read-only).** On the hosted database run
   `SELECT version_num FROM alembic_version;` — it must be exactly `20261020_0067`.
   Any other value stops the procedure. Confirm the migrating role is the role named
   in `ALTER DEFAULT PRIVILEGES FOR ROLE …` at bootstrap
   (`deploy/cloudrun/bootstrap_hosted_db.py`, `scripts/terminal_lite.py`).
2. **Backup and restore readiness.** Take a logical backup (`pg_dump -Fc`), restore it
   into a separately created, safely named scratch database and run
   `scripts/verify_postgres_restore.py --profile evidence --expected-revision 20261020_0067
   --source-dsn … --restored-dsn …` (the hosted database holds no paper-OMS state, so the
   default `full` profile does not apply; at `20261020_0067` the two ledger tables are
   reported `NOT_APPLICABLE_AT_REVISION`). Proceed only when it passes. Record the backup identifier and the pre-migration revision.
3. **Migrate (owner-approved window).** Exact-main image only (digest, not a tag); run
   `alembic upgrade head` once, with the migration credential, before the new
   application image starts. The migration is forward-only in hosted environments.
4. **Post-migration verification.** `alembic_version` = `20261021_0068`; both tables
   exist with zero rows; `UPDATE`/`DELETE` on either is rejected by its trigger
   (inspect `pg_trigger`, do not test on evidence rows); re-run
   `scripts/verify_postgres_restore.py --profile evidence --expected-revision
   20261021_0068 …` against a fresh restore of the new state.
5. **Reader permissions.** The read-only reader role needs `SELECT` on the two new
   tables. It receives it through the default privileges only if the migrating role is
   the one those defaults were granted for; verify with
   `SELECT has_table_privilege('<reader>','backtest_trade_ledgers','SELECT');` (and
   `backtest_trades`) and, if false, apply `GRANT SELECT ON …` with the owner role
   under owner approval. The reader must still have no `CREATE` and no write grants.
6. **Application compatibility.** The hosted terminal and Cloud Run jobs pin the schema
   revision and fail closed on any other value: code pinned to `20261020_0067` refuses a
   `20261021_0068` database, and code pinned to `20261021_0068` refuses an unmigrated one.
   Therefore migrate first, then deploy the pinned application; do not run mixed
   versions against one database. The ledger read route returns `NOT_RECORDED` until a
   ledger is materialized; no existing read path depends on the new tables.
7. **Rollback constraints.** An application rollback does **not** roll the schema back.
   After step 3, rolling the image back to a `20261020_0067` pin makes it refuse the
   database (fail closed), so an application rollback requires either re-pinning to
   `20261021_0068` code or a restore of the step-2 backup. `alembic downgrade` is for
   disposable databases only; the empty new tables are otherwise harmless to leave.
8. **Stop conditions.** Preflight mismatch, failed restore drill, failed post-migration
   check or missing reader grant stops the rollout; no step is retried unattended.

### Schema revision `20261021_0069` (experiment benchmark associations) — migration runbook

Additive only: creates `experiment_benchmark_associations` (immutable trigger, CHECKs, FKs to `research_experiments` and
`dataset_versions`, `UNIQUE(experiment_id)`). No existing table, column or row is altered. It stores identity and declared
conventions only; no benchmark return is stored. Nothing below is performed by CI or by a pull request; every hosted step
needs the owner's approval. The sequence is strictly `20261020_0067` -> `20261021_0068` -> `20261021_0069`.

1. **Preflight (read-only).** `SELECT version_num FROM alembic_version;` must be exactly `20261021_0068`. At `20261020_0067`
   apply the 0068 procedure above first and stop; anything else stops the procedure.
2. **Backup and restore readiness.** `pg_dump -Fc`, restore into a scratch database and run
   `scripts/verify_postgres_restore.py --profile evidence --expected-revision 20261021_0068 --source-dsn … --restored-dsn …`
   (at `20261021_0068` the new table is reported `NOT_APPLICABLE_AT_REVISION`).
3. **Migrate (owner-approved window).** Exact-main image by digest; `alembic upgrade head` once with the migration credential,
   before any application image that expects `20261021_0069` starts. Forward-only in hosted environments.
4. **Post-migration verification.** `alembic_version` = `20261021_0069`; the table exists with zero rows and one
   `experiment_benchmark_associations_immutable` trigger; re-run the restore verifier with
   `--expected-revision 20261021_0069` against a fresh restore.
5. **Reader permissions.** The read-only reader needs `SELECT` on the new table
   (`SELECT has_table_privilege('<reader>','experiment_benchmark_associations','SELECT');`); grant under owner approval if
   false. The reader must still have no `CREATE` and no write grants.
6. **Application compatibility.** Old and new application versions do **not** both support both revisions. The performance
   read path of this revision queries the new table, so an image built from it needs `20261021_0069`; the Lite reader and
   Cloud Run jobs still pin `20261021_0068` exactly (`terminal_lite_v1`, `scripts/terminal_lite_research.py`,
   `deploy/cloudrun/acquire_phase1b.py`) and refuse a `20261021_0069` database. Those hosted pins are deliberately **not**
   changed by this slice: raising them is a coordinated change with the separate hosted deployment, to be made together with
   the migration window. Migrate first, then deploy the matching pinned image; never run mixed versions on one database.
7. **Associations are explicit.** Nothing populates the table. An association is written only through
   `PostgresBenchmarkAssociationStoreV1.associate` with every field explicit; a conflicting association for the same
   experiment is refused, never replaced. An experiment without one is unchanged (`NO_PERSISTED_BENCHMARK_EVIDENCE_FOR_THIS_EXPERIMENT`).
8. **Rollback constraints.** An application rollback does not roll the schema back: a `20261021_0068`-pinned image refuses a
   `20261021_0069` database. Re-pin to `20261021_0069` code or restore the step-2 backup. `alembic downgrade 20261021_0068`
   drops the table (and any association) and is for disposable databases only.
9. **Stop conditions.** Preflight mismatch, failed restore drill, failed post-migration check or missing reader grant stops
   the rollout; no step is retried unattended.

### Hosted preflight pack for `20261021_0068` (read-only until the owner authorizes)

Nothing here migrates, deploys, backs up, changes IAM, enables an API or changes billing. Run in
**Google Cloud Shell**, in order, in one session, and stop at the first stop condition.
Batches 0, A, B and C read hosted state only; the only local effects are a shell function,
session environment variables and one `umask`. Package installs, the repository clone and the backup
belong to Batch D, which is a separate authorization gate.

Secret-safety rules (they hold for every batch):
- A secret is never an argument: DSN parts travel as `PG*` environment variables of the one process
  that needs them, so they are absent from `ps`, from shell history (history stores command text, not
  output) and from error text (the parser prints fixed codes only; libpq errors name host and role, never the password).
- Never `echo`, `cat`, `set -x` or paste a DSN, token or password. Do not paste a `postgresql://` string.
- Answer `n` to any gcloud prompt that offers to enable an API (that would change the project). A prompt of
  that kind is itself a stop condition: report which API.

**Batch 0. Local session setup (read-only)**
```bash
umask 077
for t in gcloud psql python3; do command -v "$t" >/dev/null || echo "MISSING TOOL: $t"; done
dsn_env() { python3 -c '
import sys
from shlex import quote
from urllib.parse import parse_qsl, unquote, urlsplit
class Fail(Exception):
    pass
try:
    u = urlsplit(sys.stdin.read().strip())
    if u.scheme not in ("postgresql", "postgres") or not u.hostname or not u.username or not u.path[1:]:
        raise Fail("DSN_UNSUPPORTED_FORMAT")
    env = {"PGHOST": u.hostname, "PGUSER": unquote(u.username), "PGDATABASE": unquote(u.path[1:]), "PGCONNECT_TIMEOUT": "20"}
    if u.password:
        env["PGPASSWORD"] = unquote(u.password)
    if u.port:
        env["PGPORT"] = str(u.port)
    known = {"sslmode": "PGSSLMODE", "channel_binding": "PGCHANNELBINDING", "options": "PGOPTIONS"}
    for key, value in parse_qsl(u.query, keep_blank_values=True):
        if key not in known:
            raise Fail("DSN_UNSUPPORTED_PARAMETER:" + key)
        env[known[key]] = value
except Fail as error:
    sys.exit(str(error))
except Exception:
    sys.exit("DSN_PARSE_FAILED")
print("; ".join("export %s=%s" % (name, quote(value)) for name, value in env.items()))
'; }
```
Paste back: nothing, unless a `MISSING TOOL:` line appears. Stop condition: any `MISSING TOOL` (do not install anything; report it).

**A. Identify the project and inspect Cloud Run**
```bash
gcloud config get-value project 2>/dev/null          # active project (empty = none)
gcloud projects list --format='table(projectId,name)'
# If the active project is not the intended one, first run:  export PROJECT_ID=<intended-id>
export PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}" REGION=europe-west1
: "${PROJECT_ID:?PROJECT_ID is empty: set it and rerun}"
export CLOUDSDK_CORE_PROJECT="$PROJECT_ID"           # this session only; no persistent gcloud config is changed
echo "PROJECT_ID=$PROJECT_ID REGION=$REGION"
gcloud billing projects describe "$PROJECT_ID" --format='value(billingEnabled)'
gcloud run services list --region="$REGION" --format='table(metadata.name,status.url,status.latestReadyRevisionName)'
gcloud run services describe trade-terminal --region="$REGION" \
  --format='yaml(spec.template.spec.serviceAccountName,spec.template.metadata.annotations,spec.template.spec.containers[0].image,spec.template.spec.containers[0].resources,spec.traffic,status.conditions)'
gcloud run revisions list --service=trade-terminal --region="$REGION" --format='table(metadata.name,status.conditions[0].status,metadata.creationTimestamp)'
gcloud run jobs list --region="$REGION" --format='table(metadata.name,status.latestCreatedExecution.name)'
echo "-- env var names:";   gcloud run services describe trade-terminal --region="$REGION" --format='value(spec.template.spec.containers[0].env[].name)'
echo "-- secret refs (env):"; gcloud run services describe trade-terminal --region="$REGION" --format='value(spec.template.spec.containers[0].env[].valueFrom.secretKeyRef.name)'
echo "-- secret refs (volumes):"; gcloud run services describe trade-terminal --region="$REGION" --format='value(spec.template.spec.volumes[].secret.secretName)'
```
Env var **names** and secret **reference names** are printed, never values.
Paste back: everything printed (it contains no secret value).
Stop conditions: `PROJECT_ID` is not the intended project; `billingEnabled` prints `False` (if the billing command fails for permission or API reasons, report that; it is not a stop by itself); `trade-terminal` is absent or its latest revision is not `True`/Ready; `serviceAccountName` is empty (it would be the default compute account); an unexpected extra Cloud Run job or service.

**B. Database state (reader credential; SELECT-only; value never printed)**
```bash
D="$(gcloud secrets versions access latest --secret=lite-reader-dsn | dsn_env)" && eval "$D" && unset D || echo "STOP: could not read or parse the reader DSN"
[ -n "${PGHOST:-}" ] && psql -wAtX \
  -c "SELECT version_num FROM alembic_version" \
  -c "SELECT to_regclass('public.backtest_trade_ledgers') IS NULL, to_regclass('public.backtest_trades') IS NULL" \
  -c "SELECT current_user, has_database_privilege(current_user,current_database(),'CREATE'), has_schema_privilege(current_user,'public','CREATE')" \
  -c "SELECT count(*) FROM information_schema.role_table_grants WHERE grantee=current_user AND privilege_type <> 'SELECT'" \
  -c "SHOW server_version"
unset PGHOST PGPORT PGUSER PGDATABASE PGPASSWORD PGSSLMODE PGCHANNELBINDING PGOPTIONS PGCONNECT_TIMEOUT
```
Reading the secret needs `secretmanager.secretAccessor` for the owner account and is audit-logged; the value is
parsed in memory and never printed. All five queries share one connection (the Neon free compute may need a few
seconds to wake from idle; do not loop retries).

Expected output, one line each, **before** migration:
```
20261020_0067
t|t
lite_reader|f|f
0
16.x (...)
```
Paste back: those five lines exactly.
Stop conditions: any DSN or connection error (paste the one error line; it contains no password); a version other than
`20261020_0067` (if it is `20261021_0068` the migration is already applied: stop and report); `f` in either table check
(ledger tables already exist); a role other than `lite_reader`; a `t` in the privilege line (the reader can create objects);
a non-zero grants count; a server major version above the `pg_dump` you will use in D.
After migrating, the reader must hold `SELECT` on both new tables:
`SELECT has_table_privilege(current_user,'backtest_trade_ledgers','SELECT'), has_table_privilege(current_user,'backtest_trades','SELECT')` must print `t|t`. If `f`, the owner applies
`GRANT SELECT ON backtest_trade_ledgers, backtest_trades TO lite_reader;` (owner approval required).

**C. IAM and secret checks (reads names and bindings; changes nothing)**
```bash
: "${PROJECT_ID:?run Batch A first}"
SA="$(gcloud run services describe trade-terminal --region="$REGION" --format='value(spec.template.spec.serviceAccountName)')"
[ -n "$SA" ] || echo "STOP: the service has no explicit service account"
echo "runtime SA: $SA"
red() { sed -E 's/(user|group|domain):[^@,[:space:]]*@/\1:***@/g'; }   # hide personal local parts, keep service accounts
echo "-- secrets in project:"; gcloud secrets list --format='value(name.basename())'
for n in lite-reader-dsn operator-token view-token session-secret; do
  echo "== $n: enabled versions: $(gcloud secrets versions list "$n" --filter='state=ENABLED' --format='value(name)' | wc -l)"
  gcloud secrets get-iam-policy "$n" --flatten='bindings[].members' --format='value(bindings.role,bindings.members)' | red
done
echo "== project roles held by the runtime SA (direct bindings):"
gcloud projects get-iam-policy "$PROJECT_ID" --flatten='bindings[].members' --format='value(bindings.members,bindings.role)' | grep -F "serviceAccount:$SA" | cut -f2
echo "== project ancestry (inherited grants are not shown below):"; gcloud projects get-ancestors "$PROJECT_ID" --format='value(type,id)'
echo "== user-managed keys on the runtime SA (expect 0):"; gcloud iam service-accounts keys list --iam-account="$SA" --managed-by=user --format='value(name.basename())' | wc -l
echo "== who can impersonate the runtime SA:"; gcloud iam service-accounts get-iam-policy "$SA" --flatten='bindings[].members' --format='value(bindings.role,bindings.members)' | red
echo "== evidence bucket:"; gcloud storage buckets describe "gs://$PROJECT_ID-evidence" --format='value(location,uniform_bucket_level_access,public_access_prevention)'
gcloud storage buckets get-iam-policy "gs://$PROJECT_ID-evidence" --flatten='bindings[].members' --format='value(bindings.role,bindings.members)' | red
echo "== artifact repositories:"; gcloud artifacts repositories list --location="$REGION" --format='table(name.basename(),format,sizeBytes)'
```
The runtime SA is read from the Cloud Run service itself, so the check follows whichever account actually runs
`trade-terminal`. Project grants are listed as direct bindings only: folder or organization grants and IAM
conditions are not evaluated here (the ancestry line shows whether any exist).
Expected: the runtime SA holds `roles/secretmanager.secretAccessor` on each of the four secrets and
`roles/storage.objectViewer` on the evidence bucket and **no project-level role** (the project-roles section is empty,
or only roles you recognise and accept); no `owner-dsn` access unless the Phase 1B acquirer account is in use; 0 user-managed keys;
no `allUsers` / `allAuthenticatedUsers` anywhere; the evidence bucket has uniform access `True` and public access prevention `enforced`
(an empty value there means gcloud did not expose that field, which is not a failure); at most 6 enabled secret versions in total.
Paste back: the whole batch output (personal email local parts are already hidden).
Stop conditions: `STOP:` line; the runtime SA is a default compute or Editor/Owner-privileged account; any `allUsers` or `allAuthenticatedUsers`;
a project-level role such as `owner`, `editor` or `secretmanager.admin`; more than 0 user-managed keys; a version total above 6;
an API-enablement prompt (answer `n`).

**D. Backup and restore verification (separate authorization gate: needs the owner DSN, owner approval for the backup read, and local installs)**
Prerequisites, run only after that approval:
```bash
umask 077
git clone --depth 1 https://github.com/omerasik/investing_tradin_platform.git preflight && cd preflight
git rev-parse HEAD                                   # record; it must equal the exact-main commit to deploy
python3 -m pip install --user 'psycopg[binary]' alembic sqlalchemy pydantic   # the restore verifier's dependencies
pg_dump --version; docker --version                  # pg_dump major version must be >= the server's (16, from Batch B)
```
Limitation to resolve before running D: `pg_dump` and the verifier take the DSN as a command argument, so it is
visible in the process list for the duration of the command (single-user Cloud Shell; run nothing else meanwhile).
Batches 0, A, B and C do not have this limitation.
```bash
read -rs OWNER_DSN; export OWNER_DSN
umask 077                                           # the dump holds production data: owner-only file
pg_dump --format=custom --no-owner --file=pre-0068.dump "$OWNER_DSN" && sha256sum pre-0068.dump && ls -l pre-0068.dump
export PGPASSWORD=$(openssl rand -hex 12)   # throwaway password for the disposable container
docker run -d --name scratch -e POSTGRES_PASSWORD=$PGPASSWORD -p 55432:5432 postgres:16 && sleep 8
createdb -h 127.0.0.1 -p 55432 -U postgres restore_drill_scratch   # safe, disposable name
pg_restore --no-owner --exit-on-error -h 127.0.0.1 -p 55432 -U postgres -d restore_drill_scratch pre-0068.dump
PYTHONPATH=src python scripts/verify_postgres_restore.py --profile evidence --expected-revision 20261020_0067 \
  --source-dsn "$OWNER_DSN" --restored-dsn "host=127.0.0.1 port=55432 dbname=restore_drill_scratch user=postgres password=$PGPASSWORD"
docker rm -f scratch; unset OWNER_DSN PGPASSWORD
```
Paste back: the `sha256sum` line, the dump size, and the verifier's JSON (it prints table names, row counts and hashes, never a DSN).
Keep `pre-0068.dump` private (do not upload it anywhere public or commit it); delete it from Cloud Shell only after the owner has stored a copy in a location the owner controls.
Pass criteria: `reconciliation: MATCHED`, `alembic_revision: 20261020_0067`, every table `RECONCILED`
except the two ledger tables, which must read `NOT_APPLICABLE_AT_REVISION`. The Neon plan's own
point-in-time-restore window and retention are **UNVERIFIED** here (provider console only); the
dump above is the backup of record. The pg_dump version must be >= the server's (16).

**E. Migration and rollback (all owner-approved; not part of this pack)**
Forward: step 3 above, once, exact-main image digest, migration credential, before the pinned
application starts. Expect a short unavailability window between the migration and the new
revision becoming ready, because a revision pinned to `20261020_0067` refuses the migrated
database; acceptable for a single-user research terminal, and to be announced, not hidden.
Rollback: the application cannot return to the old image against a migrated database. Options:
(1) fix forward on `20261021_0068`; (2) restore `pre-0068.dump` into a new database, re-point the
`lite-reader-dsn` secret version and redeploy the old digest. `alembic downgrade 20261020_0067`
drops only the two empty ledger tables and is for disposable databases. Never retry unattended.

**F. Free-tier and cost assessment** (limits are Google's/Neon's published terms as remembered
when this was written; provider pricing pages were not reachable from the development session,
so every figure is **UNVERIFIED** and must be confirmed in the console before relying on it)

| Item | Effect of this change | Note |
| --- | --- | --- |
| Neon storage | two empty tables and indexes, a few tens of KiB until a ledger is materialized | no meaningful change; no compute change |
| Cloud Run | `min-instances=0`, `max-instances=1`; no new service or job | request/CPU/memory free quotas unchanged; one extra revision is free |
| Artifact Registry | one more image (~hundreds of MiB) | cleanup policy keeps the 2 newest versions; confirm repository size stays under the free storage allowance |
| Secret Manager | no new secret, no new version | 4 of 6 free active versions in use |
| Cloud Storage | none | note: the evidence bucket is in `europe-west1`; the Always Free storage allowance is, to the best of my knowledge, US-region only, so confirm the bucket's actual charge (expected cents) |
| Egress / logging | none beyond normal use | `gcloud billing` budget alert at EUR 1 recommended (a budget alert needs no spend) |

**G. Post-deployment smoke plan** (after the owner-approved migration and deploy)
1. `export SMOKE_BASE_URL=$(gcloud run services describe trade-terminal --region=$REGION --format='value(status.url)') SMOKE_VIEW_TOKEN=$(gcloud secrets versions access latest --secret=view-token); python3 deploy/cloudrun/smoke.py` — expect `SMOKE_PASS`; it also checks that the Trade Explorer routes deny unauthenticated access and render not-found (never a 5xx) for an unknown experiment id. If an experiment with a persisted ledger exists, add `SMOKE_EXPERIMENT_ID=<its uuid>` (read it from `/backtests` while logged in): the smoke then requires the `trade-ledger` and `equity-drawdown` authorities to answer 200 with a known `state` and the explorer page to render, which proves the web tier, reader role and `20261021_0068` tables work together. A nil-id check alone cannot prove that, because the experiment lookup precedes any ledger-table read.
2. Database: re-run section B; `alembic_version` = `20261021_0068`, ledger tables exist, reader `t|t` and still `f|f` on CREATE and 0 non-SELECT grants.
3. Logged-in browser check at `$URL/backtests`: the page loads (no 503); with the synthetic fixture no experiment or ledger exists, so the Trade Explorer link states the evidence is unavailable instead of showing numbers.
4. `gcloud run services describe … --format='value(status.conditions)'` shows `Ready`; `gcloud logging read 'resource.type=cloud_run_revision AND severity>=ERROR' --limit=20 --freshness=1h` has no schema-revision errors.
5. Re-run section D against a fresh restore at `20261021_0068`. Stop and roll back per E on any failure.

### Resource envelope and validation

Measured on the Windows host during one bounded eight-visit browser smoke on
2026-10-27, without a full historical import or repository benchmark:

| Component | Observed | Limit / planning allowance |
| --- | --- | --- |
| Evidence directory | 396,688 bytes before provenance report; under 0.4 MiB total | 16 MiB preparation/startup ceiling; at most 1,440 rows/market |
| Fresh canonical SQL database | 20,347,927 bytes; PostgreSQL data directory about 75 MiB | Independent volume; plan 1 GiB hosted storage |
| PostgreSQL container | about 42–47 MiB working memory | Enforced 256 MiB, 0.5 CPU, 12 connections, 32 MiB shared buffers, 2 MiB work memory, no parallel workers |
| API process | about 126 MiB resident, 131 MiB observed peak on final smoke | One worker, concurrency 32; plan 512 MiB container limit |
| Next.js development server | about 490 MiB resident; 1,414 MiB observed peak, plus about 68 MiB launcher peak | 512 MiB JS heap setting is **not** an RSS ceiling; allow 2 GiB for local dev |
| Chart queries | one-day scans, 24 hourly candles per market | One DuckDB thread, 128 MB memory limit, no disk spill; existing chart point/page limits |

Allow roughly 2.5 GiB for local application processes and PostgreSQL, plus the
Docker/OS overhead. API and Next.js native processes have measured working sets,
not OS-enforced RSS caps. Hosted container limits must be configured separately.
Production Next.js runtime/build memory is **not yet measured**; keep the 2 GiB
dashboard allowance until an approved isolated deployment proves a smaller cap.
Do not infer hosted load capacity or production build requirements from this
single-user development smoke.

`verify` runs only the Lite isolation/integration tests and existing chart tests
against the dedicated database. Portable checks stay in normal CI discovery;
the explicit `tests.terminal_lite_acceptance` harness requires local evidence
and fails on missing inputs rather than introducing CI skips. It checks authentication/refusal, real subset
candle counts, exact Decimal aggregation, canonical schema, empty evidence and
missing-object responses. The browser smoke checks actual canvases for all three
markets, login failure/success/logout, secret absence in HTML, evidence-to-chart
links, Strategy Lab, comparison and mutation refusal. Screenshots and its bounded
result are written outside the repository under `terminal-lite/browser-smoke`.

### Independent Railway deployment path — pending owner approval

No Railway project, service, deployment, domain, volume or data transfer was
created. Read-only account discovery returned one existing project; it was not
selected as a target. SocialOS and all existing services remain untouched.
Before provisioning, the owner must approve a **new project**, its spend/resource
cap and transfer of the specific Lite evidence directory. The following is a
reproducible configuration procedure, not evidence of a deployed service.

After approval, record the new project/environment/service IDs and use them
explicitly for all operations. Do not use a previously linked project or bare
`railway up`. Use three independent services, one replica each:

| Service | Source / configuration | Initial limit |
| --- | --- | --- |
| PostgreSQL | `postgres:16-alpine`; fresh volume; `trade_terminal_lite` / `lite_owner`; private network | 256 MiB / 0.5 CPU / 1 GiB volume |
| API | Repository root; `Dockerfile.lite`; `PORT=8000`; `/health/lite-ready` | 512 MiB |
| Dashboard | `/web`; existing Dockerfile; `PORT=3000`; `/login` | 2 GiB until measured |

`Dockerfile.lite.dockerignore` independently permits only the Lite image recipe,
locked requirements and source tree. The canonical API build-context allowlist
is unchanged; settings, local evidence and archives stay outside both images.

Bootstrap only the new database through an authenticated SSH tunnel to
`127.0.0.1:5541`, using `scripts.terminal_lite.initialize_database(dsn,
reader_password)`. This helper checks the dedicated target and PostgreSQL major
version before applying canonical migrations and SELECT-only reader grants.
Never copy/restore the original database. Supply only the new reader URL as
`LITE_READ_DSN` to the API, plus a new operator token, `TRADE_PLATFORM_LITE=1`
and `LITE_RESEARCH_ROOT=/data/evidence`. Upload only the approved evidence subset
to an independent volume with read access for UID/GID 10001; preserve and
re-verify all manifests and objects. Do not upload settings, full archives,
fixtures or the original data plane.

Set `TRADE_PLATFORM_LITE=1` on the dashboard, independent dashboard/session
secrets, the API bearer token and the approved HTTPS dashboard origin. Use the
API's authenticated **HTTPS** service domain for `TRADE_PLATFORM_API_BASE_URL`:
the existing validator rejects HTTP internal hostnames. Keep credentials at
runtime, and workers/capture/cron/brokers absent. Build/scan both images, observe
terminal deployment SUCCESS, then run the bounded authenticated chart smoke and
measure hosted resources before accepting the environment. No image build,
transfer or hosted validation is part of this integration.

Current readiness: **local Lite working; hosted deployment conditional** on
owner approval, fresh-service bootstrap/evidence upload, image build/security
validation and a bounded production-mode hosted smoke. No paid or hosted
validation was attempted, and no further research phase is started.

References checked: [Railway monorepos](https://docs.railway.com/deployments/monorepo),
[healthcheck ports](https://docs.railway.com/deployments/healthchecks),
[SSH transfers and local forwarding](https://docs.railway.com/cli/ssh),
[volume ownership/replica constraints](https://docs.railway.com/volumes/reference),
and [legacy config-as-code deprecation](https://docs.railway.com/config-as-code/reference).

---

Development is local and research-only. Future environments are development, test, paper, then production, with signed/versioned artifacts, migration checks, least-privilege secret injection, staged rollout, rollback and backup/restore evidence. No deployment may include live execution without signed readiness approval.

The repository `Dockerfile` is a narrow research API artifact, not the paper or
production deployment recipe. It pins Python 3.12.14 by tag and digest, installs
the exact `requirements-runtime.txt` resolution, copies only `src/`, and runs as
UID/GID 10001. Build it from the repository root and inject the temporary bearer
token/role only at runtime. The verified hardened invocation uses a read-only
root filesystem, `--cap-drop=ALL`, `no-new-privileges` and a bounded no-exec
`/tmp` tmpfs; `/health/live` and `/health/ready` must pass before use. CI also
requires readiness to state `local_research`, paper enabled and live disabled.
Do not relabel this SQLite-backed artifact as a PostgreSQL environment.

CI scans the built archive with digest-pinned Trivy without mounting the Docker
socket. It retains the complete JSON inventory and CycloneDX image SBOM, rejects
an EOL distribution and fails on fixable HIGH/CRITICAL findings. Do not describe
a passing gate as vulnerability-free: vendor-unfixed findings remain in the
retained report and require review on every base/scanner/database update.

CI also compresses the exact scanned image, records a portable SHA-256 checksum,
and uses commit-pinned GitHub `actions/attest` with short-lived OIDC/Sigstore
credentials to create SLSA provenance and CycloneDX SBOM attestations. It
retains both signed bundles and verifies both predicates with `gh attestation
verify`. Untrusted fork PRs receive no attestation authority. A consumer must
download the archive and checksum together, verify the checksum, then verify
both attestations against `omerasik/investing_tradin_platform` before use.

Before any staging/production use, add registry-native OCI signing/publication,
release approval and registry retention/access controls, IaC, network/TLS and resource policy,
PostgreSQL migration/restore validation, rollback and soak evidence. A mutable
tag, unsigned image, missing evidence or failed scan is not deployable.

For a PostgreSQL environment, inject the DSN through the deployment secret
manager, set `persistence_target=postgres`, and run `alembic upgrade head`
before application startup. `paper` and `production` configuration reject
SQLite. Perform the SQLite backfill dry-run and resolve every identity conflict
before any mapped write. Downgrades are permitted only for disposable schema
tests; production migrations are forward-only. A failed migration, unavailable
database, stale reconciliation or incomplete restore must leave risk increase
and paper submission fail-closed.

Serve the API and dashboard only behind an HTTPS terminator. Paper/production
API deployments suppress `/docs`, `/redoc` and `/openapi.json`; do not re-enable
them on an Internet-facing process. Verify CSP, HSTS, frame denial, MIME,
referrer, permissions, opener/resource and no-store headers after every proxy or
CDN change, because an intermediary can remove or replace them. The dashboard
CSP must contain request-unique `script-src` and `style-src` nonces, must retain
`strict-dynamic`, and must not contain `unsafe-inline`. Confirm every rendered
script nonce matches that response's policy and that a second request receives
a different nonce. Never cache, normalize, combine or statically replace this
request-bound policy at a proxy/CDN. Response headers do not provide OIDC, MFA
or RBAC.

For the temporary bearer boundary, inject `TRADE_PLATFORM_OPERATOR_TOKEN` only
through the deployment secret manager, set a non-blank
`TRADE_PLATFORM_OPERATOR_SUBJECT`, and assign exactly one
`TRADE_PLATFORM_OPERATOR_ROLE`. Omission defaults to `viewer`; an unrecognized
role fails closed with service unavailable. Use the narrowest role:

- `viewer`: authenticated evidence reads only;
- `researcher`: reads plus strategy creation and research backtest launch;
- `data_steward`: reads plus fundamental materialization and ingestion cadence;
- `risk_reviewer`: reads plus portfolio-risk evaluation and alert acknowledgement;
- `auditor`: reads plus append-only audit-event creation;
- `operator`: all currently defined permissions.

Roles are deployment-owned and never supplied by a browser/API request. Do not
represent this static one-token mapping as OIDC, MFA, production sessions or a
managed identity directory; replace it at that boundary before production.

For an external identity deployment, supply a verifier that performs signature,
trusted-key, algorithm and issuer validation before constructing a
`VerifiedExternalSession`. Register an approved immutable mapping policy with
an exact HTTPS issuer, audience, required authentication methods, maximum age
and allowlisted group-to-role mapping. Compose `ExternalSessionAuthenticator`
only with the PostgreSQL `PostgresIdentitySecurityStore` as the authorization
decision sink; startup rejects a missing/non-durable sink, and an audit write
failure blocks the request. Validate IdP key rotation, token revocation/session
termination, clock skew, group lifecycle and break-glass procedures in staging.
Never pass an unverified decoded JWT payload, client-selected role, raw token or
raw provider session ID into these contracts. This runbook does not select or
activate an IdP.

After any restore, run `scripts/verify_postgres_restore.py --source-dsn ...
--restored-dsn ...` against a separately created database. Do not release the
append-only recovery gate unless revision, critical hashes/counts, validation
manifests, OMS reconstruction, broker cursor, risk reservation, kill switch,
promotion and reconciliation checks all pass. A corrupt or incomplete dump is
a failed deployment.

Operational job policies and terminal run evidence do not, by themselves, authorize
a scheduler to run arbitrary code. Module 3E's deployment-owned scheduler
(`trade_platform.scheduler`, served by `trade_platform.worker_app`) is exactly the
"deployment-owned scheduler" this paragraph anticipated: it invokes only the
separately approved job entry points named in `scheduler.default_job_registry()`
(currently `operational_job_monitor`, `postgres_dependency_probe`, and
`retention_evaluation_sweep` — see `docs/MODULE_3E_STAGING_DEPLOYMENT_AND_SCHEDULER.md`),
and every execution appends terminal evidence with a unique idempotency key via the
existing `PostgresOperationalJobStore.append_run`. A due job policy whose name has no
registered runner is still monitored for overdue alerts but is never executed.
Register job policies for a new environment with
`scripts/seed_operational_job_policies.py --postgres-dsn ... --approved-by ...`
(idempotent when re-run with the same `--version`/`--approved-at`) before starting
the worker.

For a Docker Compose staging deployment, see `docker-compose.staging.yml` and
`docs/MODULE_3E_STAGING_DEPLOYMENT_AND_SCHEDULER.md`: it runs `postgres`, a one-shot
`migrate` step (a separate, disposable image — `Dockerfile.migrate` — that does not
share the hardened research-API image's dependency set), then `api`, `worker`, and
the `web` dashboard as four independently built and deployed services. Copy
`.env.staging.example` to `.env`, fill in real secrets, and run
`docker compose -f docker-compose.staging.yml up -d --build`. A successful staging
deployment is not, and must never be represented as, live-trading readiness.

## First BTC/ETH/SOL paper-incubation operator procedure

This is the canonical ordered handoff for M-TERMINAL-V1. Stop at an unmet
prerequisite; a successful API read or a queued command is not acceptance.
The sprint authorizes neither holdout opening nor paper start. The future write
steps below require separate owner authorization. Reuse the protected activation,
candidate lifecycle, funding, economics and risk projections; no checklist here
replaces their gate logic.

### 1. Identify runtime, evidence roots and access

Record deployment host, reviewed commit, app identity/base URL, canonical database
name/server/revision, authenticated subject/role and the capture/data root writer
map. Obtain secret injection through the deployment operator; never paste account
credentials, tokens or DSNs into files, argv or tickets. A research database is
not the paper database. Verify migrations through the normal rollout, then use
[the read-only smoke](#read-only-terminal-runtime-smoke) with the reviewed code.
Preserve its protected readiness, unauthenticated rejection and authenticated
read results plus UTC time/exit code. Runtime access is **NOT RUN / ACCESS BLOCKED**
if that authorized pair cannot be identified.

For read-only gate evidence, with the existing token injected:

```text
python scripts/terminal_command.py --api <AUTHORIZED_PAPER_API> --readiness
```

This issues GET `/operator-dashboard/research-terminal/activation` without a
command body. HTTP failures exit nonzero. Exit zero means the projection was
read, even when its answers say BLOCKED. Save `cycle_id`, `holdout_state`,
`state_hash`, each answer's `status`, `subjects`, `reasons`, `identities`,
`evidence` and `next_action`. Check the intended candidate/account subjects,
not just an aggregate READY supported by a different account or candidate.

### 2. Verify actual-account fee evidence; obtain OR-6 decisions

The owner supplies a redacted actual Bybit USDT-perpetual account fee statement
or account fee-screen record: opaque account ID, venue/product, actual VIP/tier,
exact maker and taker **bps per side**, verifier, ISO verification date, source
reference and explicit effective start/exclusive end. Keep secrets and personal
identifiers outside repository/logs. A public fee table, hypothetical rate or
current statement without historical coverage cannot establish development fees.
If full coverage is unavailable, retain UNAVAILABLE rather than extending it.

The operator constructs the existing `FeeScheduleV1` and canonical
`actual-account-fee-evidence-v1` envelope with VERIFIED /
ACTUAL_ACCOUNT_FEE_STATEMENT, validity interval and `evidence_hash =
identity_hash_v1(evidence)`. Install a reviewed `DevelopmentFeeBindingV1` through
`PostgresOperatorDashboardQueries(..., terminal_fee_bindings={study_content_hash:
binding})` in the deployment composition. It binds independent intended account,
venue/product/tier, study/frozen-set/dataset hashes, actual full observation
interval and assessment instant. There is currently **no env-file installer or
browser upload**; do not assume that putting JSON on disk installs this binding.
See [the exact envelope and binding contract](DEVELOPMENT_COST_FRAGILITY.md#actual-account-fee-integration--2026-10-23).
Read Compare for those exact identities and retain VERIFIED/UNAVAILABLE, reasons,
source/verifier/date, coverage, evidence hash and exact fee-only/scenario
remainders. Terminal server `as_of` bounds verification time. Hash consistency
does not independently prove the statement's truth.

Separately the OR-6 owner approves or rejects the prepared
CONSERVATIVE_MEDIUM 1 / 2.5 / 5 bps per-side slippage grid, or supplies a replacement
named grid with exact bps and rationale. Record the approved cost policy as
`or6-cost-policy-v2` in preregistration with the verified schedule; do not mutate
old gross study identities. The retrospective comparison binding does not
approve this policy or prove execution costs.

Historical F3 published settled funding is implemented for T2 holdout validation.
Forward paper funding remains a **technical AND owner-evidence gap**:
`paper_funding_evidence_v1` never emits ECONOMICALLY_COSTABLE and calculates no
charge. OR-6 must separately decide the settlement-price convention (trade proxy
versus venue mark is not interchangeable), whether published settlement is paper
account settlement authority, acquisition permission and fill-at-settlement
holding treatment. No option is silently selected. Existing `paper_evidence.py`
accepts explicit `LAST_TRADE_OF_MINUTE_ENDING_AT_INSTANT` proxy declarations but
those are evidence declarations, not approved economic authority; the CLI has no
venue interval store and its funding window remains IRREGULAR. Owner approval
alone does not implement missing charge/settlement logic. Preserve all economic
blockers; do not label fee-adjusted figures as complete net returns.

### 3. Complete owner packets, without executing them in this sprint

Use exact full identities from Compare; short hashes below only locate prepared
packets in [current-phase.yaml](current-phase.yaml). Owner command actor fields
must equal the authenticated subject and owner commands need REVIEW_RISK.
The input schemas are the existing Pydantic models in
`research_terminal_commands_v1.py`; validate complete JSON against those models
before submission. Use stable explicit idempotency keys and retain returned
command IDs, events and final states.

| Gate | Exact outstanding owner decision/input | Existing submission |
| --- | --- | --- |
| OR-7 | Confirm exact ETH breakout study `566bdfb8-301b-544c-93ce-ea6c9cfb5d77`, dataset and rerun; holdout end A: 2026-09-24 or B: latest admissible published archive day at opening, represented as an explicit exclusive date; minimum trades 30/50/100 (prepared 50); acceptance net return > 0 alone, plus owner drawdown cap, or plus owner daily Sharpe floor (prepared return + cap, cap missing); incubation 14/28/56 days (prepared 28); authorized_by/on and approved v2 cost policy | PREREGISTRATION_RECORD; DRAFT until all requirements resolve |
| OR-9 | Approve exact study/rerun/trial/symbol entries, watchlist ID, approved_by/on and note. Prepared core: ETH trend `01e0595f`, SOL trend `db8f92df`, ETH breakout `8813e8d1`/`e275f278`; optional diagnostic-only ETH/SOL mean reversion `a204fdbd`/`2a11033e`. Research subset does not itself authorize any watch | WATCHLIST_RECORD; no runner until separately permitted |
| OR-11 | Account ID, PERSONAL_PAPER or PROP_PAPER, display name and base currency; every policy value below and approved_by/on | ACCOUNT_REGISTER then ACCOUNT_POLICY_RECORD; PROP rules are not enforced by paper v1 and remain blocked |

OR-11 money fields use the chosen base currency: `paper_starting_capital`,
`paper_order_notional`, `daily_loss_limit`, `maximum_drawdown_limit`,
`maximum_order_notional`, `maximum_position_notional`,
`maximum_daily_order_notional`, `maximum_per_trade_loss` are strictly positive.
`maximum_leverage` is a positive multiple; `allowed_symbols` is an explicit
nonempty selection from BTCUSDT/ETHUSDT/SOLUSDT; `max_market_age_seconds` is a
positive integer. `minimum_data_quality`, `maximum_spread_fraction`,
`maximum_event_risk`, `maximum_expected_slippage_fraction` are fractions/scores
in [0,1]; `maximum_stop_distance_fraction` is (0,1] and
`stop_gap_buffer_fraction` is [0,1). No value is proposed by this procedure.
PROP_PAPER additionally needs prop_firm, prop_daily_loss_limit,
prop_max_trailing_drawdown and prop_profit_target, and stays blocked by the
existing paper ledger limitation.

For PERSONAL_PAPER only, the owner may explicitly declare these seven unsupported
controls `NOT_APPLICABLE`: minimum_data_quality, maximum_spread_fraction,
maximum_event_risk, maximum_expected_slippage_fraction, maximum_per_trade_loss,
maximum_stop_distance_fraction, stop_gap_buffer_fraction. The last three must be
all numeric or all NOT_APPLICABLE. Numeric unsupported controls still block
opening because paper v1 has no corresponding evidence source. Missing controls
are never interpreted as NOT_APPLICABLE.

After a **separate approval** to record the prepared packets, use the existing
submission command, one kind/file/key at a time:

```text
python scripts/terminal_command.py --api <AUTHORIZED_PAPER_API> --kind <APPROVED_KIND> --inputs <REVIEWED_PACKET_JSON> --key <STABLE_DECISION_KEY>
python scripts/terminal_command.py --api <AUTHORIZED_PAPER_API> --list
```

The terminal worker must be separately deployed/authorized with matching code,
DB and roots for queued preregistration/validation/runner work. A HTTP 2xx receipt
is not worker success. Verify final command events, then repeat `--readiness`.

### 4. Establish OR-1 capture and clock evidence

Identify one authoritative writer per root before any measurement. Run existing
`capture_bybit_public.py --root <IDENTIFIED_R1B_ROOT> status`, `availability`, and
`universe-hours --hours 2`. OR-1 owner must supply formal max-unproven seconds S;
60 seconds is a paging threshold, not an approved S. Only then run:

```text
python scripts/capture_bybit_public.py --root <IDENTIFIED_R1B_ROOT> universe-acceptance --max-unproven-seconds <OWNER_APPROVED_S> --required-hours 24 --verbose
python scripts/capture_bybit_public.py --root <IDENTIFIED_R1B_ROOT> universe-acceptance --max-unproven-seconds <OWNER_APPROVED_S> --required-hours 24 --verify
```

Retain joint BTC/ETH/SOL COMPLETE hours, longest/current run, evidence end,
interruptions/staleness, replay outcome and the owner's acceptance reference.
A historical MET is not proof of current continuity. See
[OCI capture/backup/clock operations](../deploy/oci/README.md) for root/writer
handoff and independent restore receipt requirements. Do not start capture or
change a host clock as part of this check.

From the smoke retain application-before/DB/application-after UTC instants,
bracket width, DB-minus-app interval and observed relation. Also record that
host's time-service state and separate bounded market-source samples at their
actual observation times. A single bracket and historical different-host samples
prove no ongoing synchronization or owner-approved tolerance. Clock/service
changes require the deployment owner.

### 5. Separately authorized opening and first paper session

Repeat the activation read and inspect candidate lifecycle/exit criteria in
Validation, Risk Preview and Paper. The projection does not include every
external operational requirement: explicitly attach the OR-1/current-clock and
runtime evidence above. Require authorized preregistration, correct cost policy,
accepted operational prerequisites and owner permission before the one-shot
HOLDOUT_OPEN command (preregistration_hash, confirm_cycle_id, opened_by). This
irreversible holdout action is **not authorized by the sprint**. After that separate
authorization, execute HOLDOUT_VALIDATE for the same preregistration hash through
the existing worker; retain every candidate/scenario/lag outcome including failure.
Acceptance uses net criteria under every approved cost scenario at the OR-5
2-second baseline and the mandatory 5/30/60-second sensitivity sweep.
Do not open another cycle or repeat selection to rescue a failed result.

Only a resulting INCUBATING candidate, its authorized watch, a usable account
policy and separately approved runtime/session can support PAPER_INCUBATION_START
with family, dataset_version_id, symbol and watchlist_id. A watch entry alone
cannot make a candidate INCUBATING. Inspect readiness subjects and funding/risk
blockers again; do not bypass the terminal worker via the lower-level unit-fill
runner. Keep cost-incomplete research diagnostics explicitly separate from any
owner-authorized incubation acceptance. Forward funding remains technically
non-costable under v1 even after packets are recorded.

Retain the start command ID; stop via PAPER_INCUBATION_STOP with
`start_command_id` after the authorized session. Read `--list`, terminal
incubation, paper-account and the selected candidate's paper-evidence response.
For stored evidence inspection, `paper_evidence.py` is dry-run by default and
`paper_incubation.py report` reports unit results; both support injected
TRADE_PLATFORM_RESEARCH_DSN so no DSN need appear in argv. Do not add `--persist`
or run a runner without separate authority.

### 6. Interpret and retain results

Strategy Lab/Compare SEARCH and walk-forward are gross development evidence,
not independent validation. Decimal reconciliation establishes numeric/selection
agreement under the recorded convention, not net profitability. Fee-only and
fee-plus-proposed-slippage remainders are sensitivity arithmetic, not compounded
net returns. Gross unit fills, hypothetical account money P&L, proven unrealized
trade references and funding evidence are distinct. A trade proxy is not a
settlement mark; EVIDENCE_COMPLETE is not ECONOMICALLY_COSTABLE. Missing funding,
parity, clock, age, price or risk inputs stay unavailable/refused. Record non-fills,
chain breaks, rejected candidates and all unresolved economic blockers.
INCUBATING is not PROFESSIONALLY_VALIDATED or execution authority.

Sprint evidence at 2026-10-23 / base `dfd4bc5`: the research ledger at 0062 has
nine studies/frozen sets/reruns, zero preregistrations, holdout openings,
watchlist versions, accounts or policies. It cannot stand in for paper readiness.
This process has no POSTGRES_DSN, POSTGRES_TEST_DSN, operator token or explicit
paper environment, so no authorized paper smoke/clock bracket was attempted.
Windows Time was stopped/Manual. OR-1 current runtime/root acceptance was not
measured. Forward funding costability is technically unimplemented. Disposition:
**not ready for genuine paper incubation**; no owner gate, holdout or paper
promotion was activated.

## Read-only terminal runtime smoke

The existing `analytics` extra is the supported local/staging analytical Python
environment: install the repository with `python -m pip install -e '.[dev,analytics]'`
in an isolated environment. `dev` supplies the in-process HTTP smoke client;
`analytics` supplies NumPy, DuckDB and PyArrow. Use the same reviewed source revision
for the smoke and the process that will serve it. This is a local/staging preparation
path, not a separately scanned analytical container or a production release artifact.
The thin API image and `requirements-runtime.txt` deliberately exclude these packages.

| Capability | Thin API | Analytical environment |
| --- | --- | --- |
| Protected PostgreSQL terminal reads and stored research reports | Available with migrated DB and authentication | Same |
| Search/rerun/columnar research tooling | Not installed | Existing analytics extra and explicit research data required |
| Sealed T4 proven-price resolution | Explicit `UNAVAILABLE` when analytical imports are absent | Requires pinned selection policy and admissible stored/raw evidence |
| Net economics, forward validation, owner authority | Existing evidence/owner gates apply | Same; dependencies confer no authority |

Run the smoke from the repository root in the intended environment. Inject
`POSTGRES_DSN` and `TRADE_PLATFORM_OPERATOR_TOKEN` through the existing local/staging
secret mechanism; do not put their values in commands, logs or policy files. Set
`TRADE_PLATFORM_ENVIRONMENT=paper` explicitly and `PYTHONPATH=src`. Apply existing
Alembic migrations separately before running the smoke. It never migrates, seeds,
fetches, starts workers or calls write endpoints.

```text
python scripts/smoke_terminal_runtime.py --profile analytical
python scripts/smoke_terminal_runtime.py --profile thin
```

Both commands test the canonical ASGI app, protected PostgreSQL readiness,
unauthenticated rejection and an authenticated terminal overview read. `thin` checks
the core path without importing analytics and reports installed modules honestly;
running it in an analytical environment does not prove the thin container's package
boundary. CI's existing hardened-container checks own that boundary. `analytical`
additionally imports all three analytics packages and the real frame/price resolver
modules. `PASS` means `RUNTIME_SMOKE_ONLY`: an empty registry, unopened holdout and
missing price policy remain explicit facts, never successful research validation.
The paper composition uses the existing temporary bearer boundary; this check makes
only read requests and makes no least-privilege or production identity claim.
After that authenticated read, the smoke samples `clock_timestamp()` once through
the canonical app's PostgreSQL connection in a read-only transaction. It reports
`app_before_utc`, `postgres_sample_utc` and `app_after_utc`, plus the application
bracket width and the possible `DB - app` offset interval in microseconds. A strictly
positive interval is observed DB-ahead; a strictly negative one is observed
DB-behind; an interval containing zero overlaps the application bracket. The bracket
width is the measurement uncertainty from this query path, including local work and
database round trip; it is not a separately measured network latency. This single
observation is diagnostic only: it is not market knowledge time, an owner-approved
tolerance, or a continuous clock-health guarantee. No timestamp is corrected and no
readiness or evidence gate is relaxed by this measurement.

Validation on 2026-10-23: the focused pure smoke tests passed locally (13/13),
and the PostgreSQL integration test passed on the disposable PostgreSQL service
in [PR #263's core CI job](https://github.com/omerasik/investing_tradin_platform/actions/runs/39837356817/job/120029048350).
The workstation had no `POSTGRES_TEST_DSN`; a separate local database was not
started because available physical memory was about 278 MB and other running
containers were not identified as disposable for this task. Its Windows Time
service was stopped (`Manual`), and no authorized application/database runtime
was available for an actual clock-offset observation. The CI pass verifies the
query and output contract, not the current deployment's clock alignment. The
next operational check is to repeat this smoke in the authorized deployment
and assess its reported interval alongside that host's time-service status and
the separate market-source clock evidence; one sample cannot establish ongoing
clock health.

Access check on 2026-10-23 from the current workspace: no explicit paper
environment, `POSTGRES_DSN`, or operator token was present in this process. No
authorized paper application and canonical PostgreSQL database could be
identified and accessed together, so the authenticated smoke was not run and
there are no application-before, PostgreSQL, application-after, bracket-width,
offset-interval, or relation observations for this runtime. No fixture or other
database substitutes for that missing observation. The local Windows Time
service was stopped with Manual startup at the read-only check; this is a
service-state observation, not proof of current host offset or synchronization.
The separate capture evidence in `docs/current-phase.yaml` records a
2026-10-05 Bybit-minus-Windows-host estimate of +64 ms +/- 126 ms after a
restart, and a 2026-10-13 OCI validation-host range of +8.6 to +11.4 ms with
about +/- 97 ms bounds. Those are RTT-bounded, historical, different-host
market-source observations; neither measures the paper application's
PostgreSQL clock or proves current market knowledge time. The operational check
remains pending until the intended paper runtime and its deployment-owned
credentials are available through the authorized secret mechanism.

For an existing, separately authorized candidate, add `--study-id <UUID> --trial-id
<UUID>` to validate its protected paper-evidence response and report its actual
unrealized availability/reasons. Add `--require-proven-price` only when testing an
installed proven-price deployment; it exits nonzero unless the returned unrealized
mark is `AVAILABLE`. Missing candidate/evidence/configuration never becomes a price.

Minimal proven-price configuration consists of all four existing environment settings:
`TRADE_PLATFORM_TERMINAL_PRICE_SELECTION_PATH`,
`TRADE_PLATFORM_TERMINAL_PRICE_SELECTION_HASH`,
`TRADE_PLATFORM_RESEARCH_DATA_ROOT` and
`TRADE_PLATFORM_UNIVERSE_CAPTURE_ARCHIVE_ROOT`. The JSON policy's canonical identity
hash must match the pin. Its schema is `terminal-paper-price-selection-v1`, with a
nonempty `policy_reference`, aware `declared_at`, and a unique candidate selection
binding `cycle_id`, `study_id`, `trial_id`, stored `entry_fill_hash`, `symbol`,
`source_id`, `session_id`, `instrument`, observation `instant`, explicit integer
`max_age_micros` and `capture_max_unproven_nanos`. These declarations select evidence;
they never contain a supplied price. Consult `terminal_paper_prices_v1.py` for the
existing contract; do not invent age/clock policy values for deployment convenience.

Both roots must contain the exact catalogued frames and independently verifiable
capture partitions referenced by the stored seal. Filesystem access, hash identity,
capture continuity, holdout scope and clock/as-of checks must all succeed. Merely
creating directories is insufficient. Server installation time is an additional
knowledge bound; restarting/reinstalling a policy does not establish its historical
availability. Inspect the smoke's application/DB time observation and retain each
market source's separate clock evidence. Without these prerequisites, keep the
truthful refusal or `UNAVAILABLE` result and leave operator/owner activation gates
closed.

Alert routing currently ends at immutable `LOCAL_OUTBOX` rows whose status is
`PENDING_EXTERNAL_DELIVERY`. Destination references are opaque allowlisted names,
not endpoints. Do not configure network delivery, credentials or a claim of
successful notification until an independently approved adapter implements
retry, current-alert recheck, delivery attempts, escalation and secret handling.

Retention evaluation is evidence-only. Register an approved immutable policy,
then a manifest containing an opaque catalog reference and independently
computed SHA-256. This application does not upload/download object bytes and
must not be given object-store credentials. `ELIGIBLE_FOR_REVIEW` never permits
automatic deletion: verify current policy, legal hold, artifact hash, backup
topology and named human authorization in a separately approved lifecycle
system. Until that system exists, retain the object and append no deletion
claim.


## Forward funding research calculation (offline, hypothetical only)

`paper_funding_calculation_v1.calculate_paper_funding_v1` adds an opt-in Python
calculation beside the unchanged v1 evidence/economics projections. It does not
install a terminal/API route, write a charge, change v1 hashes or start a runner.
Use the existing source loaders to obtain hashed paper fills and issued
`CandidateFundingEvidenceV1` from the verified forward funding store/price bridge.
Load only records available by the explicit `as_of`; retain source/recording
provenance. No acquisition is performed or authorized by this calculation.

Declare every assumption explicitly, for example this **research hypothesis**:

```python
from trade_platform.paper_funding_calculation_v1 import (
    FundingCalculationAssumptionsV1, calculate_paper_funding_v1,
)

assumptions = FundingCalculationAssumptionsV1(
    price_reference_kind="TRADE_PRICE_PROXY",
    price_convention="LAST_TRADE_OF_MINUTE_ENDING_AT_INSTANT",
    settlement_authority="PUBLISHED_RATE_HYPOTHESIS_NOT_ACCOUNT_SETTLEMENT",
    holding_at_settlement="STRICT_INTERIOR_REFUSE_FILL_INSTANT",
    position_value_basis="ONE_UNIT_ENTRY_NOTIONAL_FIXED_QUANTITY",
)
result = calculate_paper_funding_v1(
    hashed_fills, recorded_cost_policy, funding=issued_candidate_evidence,
    assumptions=assumptions, as_of=aware_reading_instant,
    # resolution=registry_issued_incubation_resolution, if one exists
)
# Retain result.payload and result.content_hash together.
```

The first-trade convention `FIRST_TRADE_OF_MINUTE_STARTING_AT_INSTANT` is also
supported when the bridge proves that exact reference; there is no fallback
between conventions. Venue marks, including EXACT ticker timestamp matches,
remain distinct unused evidence and cannot be selected as settlement prices.
Undeclared/unsupported assumptions, another candidate/symbol/validation, future
knowledge, invalid prices, missing coverage, open/broken chains, ambiguous or
unfilled signals, and any settlement exactly at an entry/exit/reversal refuse
the whole calculation. No partial total or favorable holding subset is returned.

Each signed funding contribution is `-direction * published_rate * proxy_price /
entry_price`. Quantity is fixed at one unit of entry notional divided by entry
price: the figure is a return, not account money. Positive is a receipt, negative
a payment. Decimal precision is 50; each settlement is half-even rounded to
1e-12 before summing, without compounding. Prices must be exact at 1e-18 within
NUMERIC(38,18). Zero with no settlements is possible only for a fully covered,
closed holding. Retain candidate/holding identities, entry/exit fill hashes,
raw rate text and payer rule, all settlement/knowledge instants, source window,
bridge, proxy/bar/dataset hashes and separate unused mark evidence. Verify
`identity_hash_v1(result.payload) == result.content_hash`; this proves content
consistency, not the truth of a venue/account settlement claim.

Every successful result is `HYPOTHETICAL_RESEARCH_ONLY`, `in_paper_net: false`;
net remains NOT_COSTABLE with no value. An approval boolean/object is not an
input and cannot grant authority. The existing registries issue no forward
settlement economic authorization, so there is deliberately no verified mode.
For verified costs the owner must separately decide the actual settlement-price
reference (and any nearby-mark rule/tolerance), published-settlement applicability
to the specified account, holding treatment at a simultaneous fill and acquisition
permission, with scope/effective time and registered approval evidence. Genuine
venue settlement-price authority, complete causally known published-rate/interval
and price coverage, proven fill/holding parity, applicable actual-account fees,
approved slippage and remaining account/risk gates are still required. Implemented
v1 approval contracts cannot represent all those decisions; a declaration alone
does not implement them. None of these requirements is fulfilled by this example.

## V1 hosted release checklist: `20261020_0067` → `20261101_0080` (extended 2026-12-24; nothing executed on hosted)

Extends the `20261021_0068` preflight pack and the `0068` / `0069` migration runbooks above; it does not repeat them.
Every step only adds: `0068` two ledger tables, `0069` one, `0070` four portfolio tables, `0071` `personal_watchlist_events`,
`0072` two columns and wider checks on `personal_portfolio_transactions` (empty on hosted), `0073` `personal_exchange_rates`,
`0074` `personal_trade_journal_revisions`, `0075` `personal_saved_screen_events`, `0076` `personal_idea_revisions`,
`0077` `personal_strategy_test_revisions`, `0078` `strategy_search_reports`, `0079` `personal_rulebook_revisions`,
`0080` `personal_price_alert_events`. All thirteen steps were rehearsed one by one on an empty local PostgreSQL 16 database.
The hosted revision `20261020_0067` is inferred from the last successful `deploy-cloudrun` run (49630737088,
2026-12-15, source `f22f806`, whose Lite reader required exactly that revision). Batch B re-verifies it.

### Blockers (resolve before any migration)

| # | Blocker | Evidence | Needed |
| --- | --- | --- | --- |
| 1 | Hosted composition cannot serve the personal pages | `create_lite_app` passes no personal store (portfolio, watch list, exchange rates, journal, saved screens, ideas, saved tests, searches, saved rules, price alerts: GET returns 503), its middleware refuses every non-GET (403), and `lite_reader` is SELECT-only | Code PR: writer DSN setting, store wiring, a POST exception limited to the personal routes, and a fail-closed writer-session check |
| 2 | Schema pins | `terminal_lite_v1.py`, `scripts/terminal_lite_research.py`, `deploy/cloudrun/acquire_phase1b.py` pin `20261021_0068`; head is `20261101_0080` | Re-pin in one change. **Do not dispatch `deploy-cloudrun` from current main**: it cannot become ready on `0067` or `0080` |
| 3 | No hosted data to accept against | Hosted data is the synthetic fixture and Bybit BTCUSDT: no experiment or trade ledger; Portfolio BUY needs a `COMMON_STOCK`/`ETF` master row; Fundamentals needs admitted PIT filings | Owner decision: accept "unavailable" states only, or separately authorize data loading. No hosted equity onboarding procedure exists in this runbook or `deploy/cloudrun/README.md` |
| 4 | View credential becomes a write credential | Each personal route of the dashboard (`/api/personal-portfolios` and the others) forwards any authenticated dashboard session with the server operator token | Owner acceptance, or a separate write credential, decided before blocker 1 is coded |

A migration merged after `0080` changes the target revision, pins and commands here.

### Pin and smoke updates (the code PR)

- `"20261021_0068"` → target in `src/trade_platform/terminal_lite_v1.py`, `scripts/terminal_lite_research.py`,
  `deploy/cloudrun/acquire_phase1b.py`, `tests/test_terminal_lite_research.py`, `tests/terminal_lite_acceptance.py`,
  and the expected output in `deploy/cloudrun/README.md` section 2.
- `deploy/cloudrun/smoke.py`: add the personal pages and `/instruments/<id>/fundamentals` to `PROTECTED_PAGES`, their
  dashboard routes to `PROTECTED_API`, and an authenticated `GET` of each personal route.

### Portfolio database privileges

`lite_reader` needs no new grant if the migrating role is the bootstrap owner (default privileges). It can then read
the private personal tables, so the dashboard login protects them.

The writer is a separate login. With exactly this set, the PostgreSQL tests of all six personal stores pass on a local
PostgreSQL 16; the only refusal is a migration test that creates its own database. The price alerts (`0080`) were added to the list later and not tested with this login yet. `UPDATE (name)` exists only because `SELECT … FOR UPDATE` requires it;
the immutable trigger still refuses an `UPDATE`, and `DELETE` is denied. Without it every transaction write fails.
Run after migration, with owner `PG*` variables loaded as in Batch D2 (`dsn_env`) and unset afterwards:

```bash
read -rs PORTFOLIO_WRITER_PASSWORD; export PORTFOLIO_WRITER_PASSWORD     # 24+ random characters
psql -wX -v ON_ERROR_STOP=1 <<'SQL'
\getenv pw PORTFOLIO_WRITER_PASSWORD
CREATE ROLE portfolio_writer LOGIN PASSWORD :'pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
GRANT CONNECT ON DATABASE trade_terminal_lite TO portfolio_writer;
GRANT USAGE ON SCHEMA public TO portfolio_writer;
GRANT SELECT ON personal_portfolios, personal_portfolio_transactions, personal_portfolio_transaction_voids,
  personal_portfolio_valuations, personal_watchlist_events, personal_exchange_rates, personal_trade_journal_revisions,
  personal_saved_screen_events, personal_idea_revisions, personal_price_alert_events,
  professional_instruments, professional_instrument_lifecycle_events TO portfolio_writer;
GRANT INSERT ON personal_portfolios, personal_portfolio_transactions, personal_portfolio_transaction_voids,
  personal_portfolio_valuations, personal_watchlist_events, personal_exchange_rates, personal_trade_journal_revisions,
  personal_saved_screen_events, personal_idea_revisions, personal_price_alert_events TO portfolio_writer;
GRANT UPDATE (name) ON personal_portfolios TO portfolio_writer;
ALTER ROLE portfolio_writer SET statement_timeout = '5s';
SQL
unset PORTFOLIO_WRITER_PASSWORD
```
Do not create its Secret Manager secret until the code PR names the setting; it would be the 5th of 6 free versions.

### Owner actions, in order

**Now (read-only).** Run Batches 0, A, B and C above unchanged; their `0067` expectations still apply. Then, with the
reader variables of Batch B set again, record what data exists and the size:

```bash
D="$(gcloud secrets versions access latest --secret=lite-reader-dsn | dsn_env)" && eval "$D"; unset D
psql -wAtX \
  -c "SELECT pg_size_pretty(pg_database_size(current_database()))" \
  -c "SELECT asset_class, instrument_type, quote_currency, count(*) FROM professional_instruments GROUP BY 1,2,3" \
  -c "SELECT count(*) FROM research_experiments" \
  -c "SELECT count(*) FROM pit_fundamental_filings"
unset PGHOST PGPORT PGUSER PGDATABASE PGPASSWORD PGSSLMODE PGCHANNELBINDING PGOPTIONS PGCONNECT_TIMEOUT
```
Also read Neon storage, compute hours and restore window in the console, and decide blockers 3 and 4.

**D2. Backup and restore drill (owner approval; replaces the commands of Batch D).** Batch D's restore fails as
written: the verifier requires a URL-form restored DSN, and a dump with grants does not restore into a server that
lacks the roles. These commands also keep the owner credential out of process arguments. `SHA` is the merged commit
to be deployed; `dsn_env` comes from Batch 0.

```bash
umask 077
git clone https://github.com/omerasik/investing_tradin_platform.git release && cd release && git checkout --detach "$SHA"
python3 -m venv .venv && . .venv/bin/activate
pip install --no-deps -r requirements-runtime.txt -r requirements-lite.txt -r requirements-migrate.txt
pg_dump --version; docker --version                  # pg_dump major version must be >= 16
read -rs OWNER_DSN; D="$(printf %s "$OWNER_DSN" | dsn_env)" && eval "$D"; unset D OWNER_DSN
pg_dump --format=custom --no-owner --file=pre-release.dump && sha256sum pre-release.dump
export POSTGRES_PASSWORD="$(openssl rand -hex 12)"
docker run -d --name scratch -e POSTGRES_PASSWORD -e POSTGRES_DB=restore_drill_scratch -p 127.0.0.1:55432:5432 postgres:16
until docker exec scratch pg_isready -q -h 127.0.0.1; do sleep 1; done
env -u PGSSLMODE -u PGCHANNELBINDING -u PGOPTIONS PGHOST=127.0.0.1 PGPORT=55432 PGUSER=postgres PGPASSWORD="$POSTGRES_PASSWORD" \
  pg_restore --no-owner --no-privileges --exit-on-error -d restore_drill_scratch pre-release.dump
PYTHONPATH=src python scripts/verify_postgres_restore.py --profile evidence --expected-revision 20261020_0067 \
  --source-dsn "postgresql://" \
  --restored-dsn "postgresql://postgres:$POSTGRES_PASSWORD@127.0.0.1:55432/restore_drill_scratch?sslmode=disable&channel_binding=disable"
docker rm -f scratch; unset POSTGRES_PASSWORD
unset PGHOST PGPORT PGUSER PGDATABASE PGPASSWORD PGSSLMODE PGCHANNELBINDING PGOPTIONS PGCONNECT_TIMEOUT
```
Pass: `"reconciliation": "MATCHED"`. Store the dump privately outside Cloud Shell.

**E2. Migration (separate owner approval, after blockers 1–4).** Same shell as D2. The terminal image contains no
Alembic, so run from this checkout. Run one line at a time; stop on any error or unexpected value.

```bash
read -rs POSTGRES_DSN; export POSTGRES_DSN; unset POSTGRES_TEST_DSN     # owner DSN; a test DSN would take precedence
PYTHONPATH=src python -m alembic current                                # must print 20261020_0067
PYTHONPATH=src python -m alembic upgrade 20261021_0068
PYTHONPATH=src python -m alembic upgrade 20261021_0069
PYTHONPATH=src python -m alembic upgrade 20261022_0070
PYTHONPATH=src python -m alembic upgrade 20261023_0071
PYTHONPATH=src python -m alembic upgrade 20261024_0072
PYTHONPATH=src python -m alembic upgrade 20261025_0073
PYTHONPATH=src python -m alembic upgrade 20261026_0074
PYTHONPATH=src python -m alembic upgrade 20261027_0075
PYTHONPATH=src python -m alembic upgrade 20261028_0076
PYTHONPATH=src python -m alembic upgrade 20261029_0077
PYTHONPATH=src python -m alembic upgrade 20261030_0078
PYTHONPATH=src python -m alembic upgrade 20261031_0079
PYTHONPATH=src python -m alembic upgrade 20261101_0080
unset POSTGRES_DSN
D="$(gcloud secrets versions access latest --secret=lite-reader-dsn | dsn_env)" && eval "$D"; unset D
psql -wAtX -c "SELECT version_num FROM alembic_version" \
  -c "SELECT t, has_table_privilege(current_user,t,'SELECT'), has_table_privilege(current_user,t,'INSERT'), (SELECT count(*) FROM pg_trigger g WHERE g.tgrelid=t::regclass AND NOT g.tgisinternal) FROM unnest(array['backtest_trade_ledgers','backtest_trades','experiment_benchmark_associations','personal_portfolios','personal_portfolio_transactions','personal_portfolio_transaction_voids','personal_portfolio_valuations','personal_watchlist_events','personal_exchange_rates','personal_trade_journal_revisions','personal_saved_screen_events','personal_idea_revisions','personal_strategy_test_revisions','strategy_search_reports','personal_rulebook_revisions','personal_price_alert_events']) t" \
  -c "SELECT (SELECT count(*) FROM backtest_trade_ledgers)+(SELECT count(*) FROM backtest_trades)+(SELECT count(*) FROM experiment_benchmark_associations)+(SELECT count(*) FROM personal_portfolios)+(SELECT count(*) FROM personal_portfolio_transactions)+(SELECT count(*) FROM personal_portfolio_transaction_voids)+(SELECT count(*) FROM personal_portfolio_valuations)+(SELECT count(*) FROM personal_watchlist_events)+(SELECT count(*) FROM personal_exchange_rates)+(SELECT count(*) FROM personal_trade_journal_revisions)+(SELECT count(*) FROM personal_saved_screen_events)+(SELECT count(*) FROM personal_idea_revisions)+(SELECT count(*) FROM personal_strategy_test_revisions)+(SELECT count(*) FROM strategy_search_reports)+(SELECT count(*) FROM personal_rulebook_revisions)+(SELECT count(*) FROM personal_price_alert_events)"
unset PGHOST PGPORT PGUSER PGDATABASE PGPASSWORD PGSSLMODE PGCHANNELBINDING PGOPTIONS PGCONNECT_TIMEOUT
```
Expected: `20261101_0080`, sixteen rows ending `|t|f|1`, then `0`. Then repeat the D2 drill with
`--expected-revision 20261101_0080` and the dump named `post-release.dump`; this is the fresh-restore check of the
`0068` and `0069` runbooks, at the final revision.

**After migration, in this order.** (1) Dispatch `deploy-cloudrun` with the SHA that is current main. (2) Create
`portfolio_writer` (section above). (3) Create its secret, grant the runtime service account access and attach it with
`gcloud run services update --update-secrets`; `deploy-cloudrun` changes only the image. The code PR must supply the
step 3 commands, and its image must start without the writer DSN (personal pages unavailable) for this order to work. The
old revision fails on its next database reconnect after migration, until step 1 is ready.

### Rollback prerequisites

- Record the serving revision name and image digest before migrating (Batch A). The Artifact Registry policy keeps the
  2 newest versions, so a second later push can remove the rollback image.
- A `0067` image refuses a `0079` database. Either fix forward, or restore the D2 dump into a new Neon project with an
  empty database named `trade_terminal_lite` (a branch copies the migrated database and its roles).
- The D2 restore omits roles and grants. Recreate the reader with `bootstrap_hosted_db.py` **from a checkout of
  `f22f806`**: the script runs `alembic upgrade head`, so a newer checkout would re-migrate the restored database.

Restore (owner approval; venv as in D2 inside the `f22f806` checkout; `dsn_env` from Batch 0; `REVISION` is the
recorded serving revision; `DUMP` is the path of `pre-release.dump`):

```bash
umask 077
read -rs OWNER_DSN                                   # new project's direct owner DSN, sslmode=require
D="$(printf %s "$OWNER_DSN" | dsn_env)" && eval "$D"; unset D
pg_restore --no-owner --no-privileges --exit-on-error -d "$PGDATABASE" "$DUMP"
export OWNER_DSN LITE_READER_PASSWORD="$(openssl rand -hex 24)"
PYTHONPATH=src python deploy/cloudrun/bootstrap_hosted_db.py --reader-dsn-out reader.dsn   # schema=20261020_0067
unset OWNER_DSN LITE_READER_PASSWORD PGHOST PGPORT PGUSER PGDATABASE PGPASSWORD PGSSLMODE PGCHANNELBINDING PGOPTIONS PGCONNECT_TIMEOUT
gcloud secrets versions add lite-reader-dsn --data-file=reader.dsn && shred -u reader.dsn
gcloud run services update-traffic trade-terminal --region="$REGION" --to-revisions="$REVISION=100"
```
Traffic then stays on that revision; a later deploy needs `update-traffic --to-latest`. The new secret version counts
toward the 6 free versions until the old one is disabled.
- Once personal rows exist, take a new dump before any restore; rows written after the last dump are lost.
- `alembic downgrade` from `0079` drops the personal tables with their records. Do not run it on hosted.

### Resource constraints (provider limits are unverified here; confirm in the consoles)

| Resource | Configured or recorded | Release effect |
| --- | --- | --- |
| Cloud Run | 1 vCPU, 1 GiB, min 0, max 1, concurrency 20, timeout 60 s | No new service or job |
| Neon Free | 0.5 GB, autosuspend; last recorded console reading 51.77 MB | Twelve small empty tables (about 0.4 MB with indexes); the store opens one new connection per operation |
| Secret Manager | 4 of 6 free versions | +1 for the writer DSN |
| Artifact Registry | 2 newest kept, older than 7 days deleted | One more image |
| Google Free Trial | Ends 2027-03-11; no upgrade | Plan shutdown or export before that date |

### Minimum production acceptance (after deploy)

1. `smoke.py` prints `SMOKE_PASS` (command in Batch G of the pack above).
2. **Login:** wrong credential refused; login works; `/portfolios` redirects to `/login` after logout.
3. **Fundamentals:** open from `/instruments`. With no admitted filings the page states why it is unavailable and shows
   no figures. With filings: provenance and as-of are shown; valuation stays unavailable without verified market evidence.
4. **Trade Explorer:** with no ledger, `/backtests` loads and evidence reads as unavailable. With one, rerun smoke with
   `SMOKE_EXPERIMENT_ID`.
5. **Portfolio (needs blockers 1, 3, 4):** create a portfolio, deposit, buy, sell, void with replacement, enter a price.
   Check: cash and holdings reconcile by hand; price is labelled user-provided and unverified; totals are unavailable
   while any holding lacks a price; a repeated submit does not duplicate. Rows are permanent: name it as a test.
6. **Other personal pages (same blockers):** star and unstar an instrument; save and remove a screen; enter an exchange
   rate; record, change and remove one journal trade and one idea. Each shows its history and survives a reload.
7. No `severity>=ERROR` revision logs in the following hour, and Neon storage re-read.
