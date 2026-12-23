# Cloud recovery baseline, 2026-12-03

## Position and evidence

GitHub main and merged PR 297 resolve to 14d62c46a10822f618186f822deca1f85d2d59c3. Exact-merge Verify 41032044009 and CodeQL 41032044012 succeeded. The remote currently lists 201 branches. Open dependency PRs include Next 301 and setup-uv 303; review their advisories and compatibility individually. A successful scheduled scan alone cannot close those reviews.

The October current-phase pointer describes the last Research Factory benchmark. PRs 293–297 continued on Lite image qualification and private recovery. The last delivery separates export, restore and smoke admission. None certifies a recovered private database. The source machine is inaccessible and private acceptance currently requires an admitted Windows host. Do not remove that guard to make a Linux result pass.

The modular Python API and Next dashboard share PostgreSQL authorities via Alembic. DuckDB/Arrow/Parquet serve analytics; Decimal remains the financial reference. The cloud fixture reached schema 20261020_0067. The earlier cloud build, browser auth lifecycle and 41 Python tests passed. This audit rechecked API readiness (local research, live disabled), and ran the recovery suite (11 passed, one conditional integration skipped). The active PG16 container lists only postgres and trade_platform outside templates. Empty discovery is a working UI state. It supplies no investment evidence.

## What survives

| Asset | Evidence and recovery boundary |
|---|---|
| Source, schema, strategies, test seeds, runbooks | Accessible from main. Synthetic studies can be regenerated in an isolated fixture. |
| CI results | GitHub retains run metadata and artifacts named for dependencies, containers and test shards. No releases or research backup named in the artifact inventory. A config digest or scan report cannot restore a runtime image. |
| Windows research DB, Lite subsets and private results | No corresponding research DB in this cloud container. Original dump, data plane, receipts and private operator config remain unverified. Missing access does not prove deletion. |
| OCI capture | Runbook records A1, a dedicated 100 GB volume and historical BTC/ETH/SOL partitions. Historical backup units were installed disabled. Current VM, volume, bucket contents and replay receipts require authorized tenancy visibility. No mounted capture root observed here. |
| Public archives | Re-fetch only after verifying instrument, interval, redistribution/retention terms and budget. Compare hashes against retained manifests. Changed archives and missing first-party arrival times cannot reconstruct original knowledge-time evidence. |

## Two independent tracks

- **Product development starts in Codex Cloud.** Use a disposable PostgreSQL 16
  database and data-plane root with an explicit synthetic fixture label.
  Exercise the real chart, study, storage and API contracts. If source access
  and terms permit, add one newly acquired public archive as a separate
  research-only dataset. Record its own provenance and identity. Archived
  trades cannot recover first-party arrival times or prior study receipts.
- **Historical recovery continues when a source becomes available.** The
  [private recovery runbook](../LITE_HOSTED_READINESS.md) still governs admission,
  independent restore, canonical reconciliation and smoke. Use an admitted
  host if one becomes available. Opening an old database or transferring
  private data requires the owner's separate authorization. Development and
  regenerated datasets have no dependency on that work.

On Linux/POSIX, run `python3 scripts/cloud_recovery_inventory.py /path/to/authorized-backups`
against a stable, explicitly scoped directory. Output lists candidate paths and
sizes, never payloads. Symlinks and special files are excluded, and different
filesystems must be selected independently. Bad roots and filesystem errors
return `INCOMPLETE` and exit 1, with any candidates already observed. A
`COMPLETE` scan means no traversal error was detected for eligible files. It
provides no snapshot, content or recovery assurance. Unsupported hosts fail
closed. Keep the report private.

## Minimum infrastructure and zero-cost checks

| Need | Minimum design |
|---|---|
| Develop, build, and run tests | Codex Cloud checkout, existing toolchain and disposable PG16 container. Start on demand. Retain the source and setup instructions in Git and environment settings. Treat task files and running processes as disposable. No persistent infrastructure needed for the initial fixture slice. |
| Persistent single-user terminal | One existing OCI A1 host if capacity and costs qualify. Run one Next.js dashboard, FastAPI reader and one PG16 instance on the same host. Keep DB and API private, use least-privilege reader credentials and authenticated private access such as existing SSH forwarding. Use the existing bounded CLI worker on demand, separate from the reader. Measure resource use before adding workloads beside the existing capture services. |
| Durable research and recovery | One persistent volume for PostgreSQL and immutable raw/Parquet artifacts with manifests. Keep an independent, private, checksum-verified backup of the DB and irreplaceable evidence within confirmed quota. Qualify restore before relying on it, including referenced Parquet files. Re-fetchable archives can be retained selectively where terms permit. No managed DB, extra host, or continuous collector is required for the first slice. |

**OCI owner check.** In the OCI home region, open **Compute → Instances**,
**Block Storage → Block Volumes / Boot Volumes / Backups**, **Object Storage →
Buckets**, and **Billing & Cost Management → Cost Analysis / Limits, Quotas and
Usage**. Share a sanitized summary of the existing A1 shape and state, total
boot/block provisioned GiB and attached archive volume status, private bucket and
backup sizes/dates, current A1/storage costs and remaining included allowance.
The historical limits in the [OCI runbook](../../deploy/oci/README.md) are planning
inputs. If a surviving backup is confirmed, arrange narrowly scoped read-only
access through an approved connection. No keys, URLs containing credentials,
or object payloads are needed for the inventory decision. A1 reclamation and
quota availability constrain availability. If access or capacity is absent,
continue in Codex and defer persistent hosting.

**GitHub owner check.** The repository API reports the repository as public.
GitHub documents standard hosted runners as free for public repositories.
Verify and CodeQL use standard Ubuntu runner labels, and the existing opt-in
Windows acceptance is scoped to other work. Account spending controls could
not be read via the connector (HTTP 403 on usage). Before allowing potentially
billable jobs, open **Settings → Billing & licensing → Usage** and **Budgets
and alerts**. Confirm the Actions allowance available for any metered jobs and
whether paid usage stops at the applicable budget. Share the relevant totals
and stop setting only. No PR-triggered run is needed for this phase.
[GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

## Next implementation phase

1. **One synthetic slice now.** Build from the existing Strategy Lab fixture
   generator, canonical evaluator and authenticated terminal read paths. Use
   one instrument, one bounded window and one declared breakout study. A
   disposable PG16 acceptance test already covers market-data-to-walk-forward
   identity and fail-closed gates. Extend that evidence with a browser check
   that a chart and persisted study appear together and carry the fixture
   classification and dataset identity. A restart and rerun must preserve
   study identity, result hashes, and trial counts; missing data must appear
   as unavailable.
2. **One public-data slice when accessible.** Use the existing Bybit public
   archive pipeline for one BTCUSDT UTC day in the documented Aug 1–14, 2026
   development window. Check access and retention terms first. Fix day,
   byte/disk, wall-time and worker bounds before capture; abort on overflow.
   Record archive URL, checksum, retrieval time, normalization version, gap
   counts and sealed dataset ID. Require reproducible OHLCV and strict
   time ordering. T2 publication lag stays unset unless separately admitted.
   Gross development metrics may be shown only under an already admitted
   evaluation policy; otherwise show a blocked study. Unknown costs, fees
   and slippage remain unknown. No holdout access, manufactured bars, or
   profitability claim.
3. **Acceptance.** The authenticated browser shows provenance-linked chart
   bars and results read from the canonical store for the same dataset.
   A bounded run records the planned/evaluated/rejected/failed counts and
   reproducible result hashes. Search results show tier, gross/net status and
   missing prerequisites. A result cannot open a holdout, promote a strategy
   or enable trading. Negative checks prove unauthenticated access and reader
   mutations are refused. Record runtime, peak memory and bytes; the chosen
   limits must hold. Apply the dashboard security patch in a separate PR before
   persistent exposure.

Keep the existing DuckDB, Arrow, Decimal, canonical ledger and lightweight-charts.
A replacement would need a measured advantage on identical inputs and preserve
identities, numerical parity and rollback. No new library is needed for this slice.

## Dependency exposure, 2026-12-03

Audit of the current frontend lockfile found ten advisories. The production-only
graph contained seven, all affecting Next.js 16.4.1. The repository Dependabot
alerts API returned 403; the previous push's 15-alert count cannot be mapped
one-to-one to this registry result. Audit of the exact pinned
`requirements-migrate.txt` closure found no known vulnerabilities from its
advisory source. This does not cover the Python dev/analytics environment, the
OS image layers, or undisclosed advisories.

| Priority | Evidence and action |
|---|---|
| First, before persistent dashboard access | [#301](https://github.com/omerasik/investing_tradin_platform/pull/301) bumps Next.js to 16.4.6. A re-audit of its lockfile in a temporary directory removed all seven Next.js findings. Static review found no explicit Cache Components, `use cache`, `unstable_cache` or Edge app routes. API routes reconstruct replies instead of directly forwarding upstream Response objects. This reduces known exposure, but `/_next/image` is excluded from the auth proxy matcher, so the SVG optimizer advisory is relevant to the surface. Validate patch separately with frozen install, build, auth/proxy tests and an image audit before hosting. |
| Toolchain and image hygiene | Full audit found [critical cross-spawn](https://github.com/advisories/GHSA-ghv9-86vm-4v8m) on ESLint's Windows batch-process path and two [minimatch](https://github.com/advisories/GHSA-g3hv-75wg-m249) [advisories](https://github.com/advisories/GHSA-c859-jr93-m5j4) under the ESLint config tree. None appeared in `pnpm audit --prod`. The current dashboard Dockerfile copies the full build `node_modules`, so prod-graph filtering alone does not establish image contents. Keep untrusted Windows lint inputs out of the workflow; patch to an audited compatible resolution and restrict the runtime image to required packages in a focused change. Re-auditing [#250](https://github.com/omerasik/investing_tradin_platform/pull/250)'s lockfile retained all ten findings. |
| Defer broad updates | [#303](https://github.com/omerasik/investing_tradin_platform/pull/303) changes the opt-in Windows acceptance workflow's setup-uv action, not the API/dashboard runtime. Review its pinned action changes separately. #302 (charts), #249 (React group) and the bulk version PRs have no identified fix for the findings above. Assess the exact repository alert IDs when available before prioritizing other upgrades. |

The owner can share the advisory IDs, manifest paths and state from **Security →
Dependabot alerts** if the repository-specific queue needs reconciliation. No
alert data, account credentials or billing records should be committed.
