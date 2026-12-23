# Master Roadmap and Traceability Matrix (history)

> **Superseded on 2026-12-22 by [MASTER_ROADMAP.md](MASTER_ROADMAP.md)**, which holds the current status,
> order and acceptance gates. This file keeps the RQ requirement IDs, the earlier delivery plans and the
> per-cycle evidence unchanged. Its statuses and "next task" sections are historical.

Authoritative sources are `tmp/pdfs/platform.txt` (sections 1–35) and
`tmp/pdfs/upstream.txt` (section 36). This replaces the earlier roadmap,
which incorrectly promoted fixture contracts, a static dashboard, and partial
documentation to `VERIFIED`. Status values are limited to `NOT_STARTED`,
`PARTIAL`, `IMPLEMENTED`, `TESTED`, `VERIFIED`, `EXTERNAL_BLOCKED`, and
`REJECTED_WITH_REASON`.

`VERIFIED` means the listed behaviour has been exercised in this repository;
it does not imply a production or live-trading approval. All other work is
intentionally shown as incomplete until its end-to-end acceptance evidence
exists.

## Consolidated delivery plan (2026-12-03)

This section orders future delivery. The requirement IDs, evidence, evidence-tier
contracts, R-series definitions and owner gates below retain their original
meaning. This replaces the earlier delivery assumption that private historical
recovery or the next performance campaign must precede terminal work. It does
not authorize a new acquisition, a promotion, a holdout opening or execution.
[Cloud recovery baseline](archive/CLOUD_RECOVERY_2026_12.md) remains the evidence and
operations reference, including its access and billing checks.

### Starting position

- **Verified for planning:** GitHub main is `14d62c4` (merged #297). The
  recovery branch is `ff651d3`, with no PR or Actions run for that head.
  The previous cloud pass reported 63 passing tests and two conditional skips,
  including a disposable PG16 acceptance run. The 684-configuration benchmark
  remains historical determinism evidence on its recorded Windows workload.
- **Open gaps:** Authenticated fixtures and canonical study/storage contracts
  exist. A browser proof that chart and persisted study resolve the same
  classified dataset is missing. Available provider rights, input coverage,
  decision-time clocks, verified execution costs, sustained capacity, and
  restored private research are separate evidence gaps. Production readiness,
  capacity and economic value have no current acceptance.
- **Parallel recovery:** Keep the inventory and
  [private admission procedure](LITE_HOSTED_READINESS.md). Require authorized
  access, independent restore, canonical reconciliation and runtime proof.
  Until an accessible source qualifies, develop with isolated synthetic inputs
  and later newly acquired data with new identities.

### Product sequence and acceptance

Effort ranges are focused engineer-days, estimates for sequencing. They exclude
external approvals, provider waits, observations in calendar time and CI delays.
Advance on evidence, with an explicit scope and a request for any applicable
owner gate. A failed gate returns the phase to diagnosis or deferral.

| Phase and dependency | Slice and release criteria | Estimate |
|---|---|---|
| 1A. Synthetic chart-to-study (current next task) | One synthetic BTCUSDT window, one breakout study and one authenticated terminal journey. Prove matching dataset IDs, persisted result and manifest hashes, deterministic replay and no duplicate trials. Unknown dataset/cost states remain explicit. Reject unauthenticated reads and reader mutations. Record resource usage and limits. | 3–6 days |
| 1B. Bounded public-data replay (after 1A and source access/rights) | One predeclared BTCUSDT development day in the documented pre-holdout development window via the existing archive pipeline. Retain the source manifest, bars, gaps, byte counts and seal. Reproduce hashes and show its evidence tier in the existing chart. Keep unknown publication lag unset and rely only on an already admitted decision-time policy for scoring. Otherwise the study stays blocked. This proves ingestion and display. | 3–7 days |
| 2A. One credible research pipeline (after 1B and eligible coverage/cost inputs) | One preregistered, interpretable family and an independent baseline, first at a horizon with tractable cost and data requirements. Reconcile all trials, folds, costs and manifests. Establish a decision-time-safe Decimal reference, report net effect and uncertainty versus baseline, and keep in-sample rankings separate. Advance only if preregistered stability and materiality thresholds survive cost stress and separately authorized validation. | 8–15 days plus observation |
| 2B. Review-only opportunities and broader intelligence (after 2A) | Watchlist and opportunity cards with as-of time, thesis, supporting data, cost/risk, invalidation, confidence and expiry. Start with daily swing/position workflows. Add one instrument class at a time. Equities/ETFs need PIT corporate actions, delistings, universe history and fundamental publications. Add vintage macro before sentiment. Verify timestamp replay, asset conventions and unavailable states with representative fixtures and real admissible data. | 5–10 days for first workflow; 5–12 per new provider/class |
| 3A. Portfolio and constraints (after 2B and owner risk inputs) | Build suggestions over validated candidates, cash, currencies, exposure, liquidity, leverage and drawdown. Encode one prop firm rulebook separately with version, time zone, daily reset, equity basis, trailing drawdown and event restrictions. Test boundary examples including daylight-saving changes, gaps, funding, rejection and missing data. Intraday research waits for sufficient spread/book, latency and capacity evidence. | 10–20 days for a bounded first version |
| 3B. Paper and forward observation (after 3A and separate admission) | Shadow an approved strategy and policy prospectively. Reconcile simulated fills, cash, position and P&L with independent ledger checks. Exercise stale inputs, idempotency, operator stop, fault recovery and drawdown. Compare prospective costs, returns and coverage to thresholds defined before observation. Pause on material breaches. | 8–15 days plus the approved observation window |
| 4. Controlled execution assessment (after independently successful paper evidence) | Separate human decision and implementation scope. Require documented reconciliation, limits, monitoring, rollback and kill switch under failure with independent review. This plan carries no execution authority. Live and broker execution remain disabled. | Estimate after broker, constraints and authorization are known |

**Phase 1A status:** Cloud acceptance passed on `21d44a5` (two authenticated
browser passes around a service restart and unchanged canonical study/trial
results on replay). Integration is pending. The published branch sequence is
recovery and roadmap `8d0a9c9`, then Phase 1A `21d44a5`.

**Security and integration, 2026-12-04:** Focused main-based patch `d2ff8b3`
pins the ESLint `cross-spawn` dependency to 7.1.0, resolving CVE-2026-137198
and CVE-2026-137199. The frozen install and lint pass. Separate stacked patch
`64454d6` applies the exact Dependabot #301 dependency changes to Next.js
16.4.6. Frozen install, required high-severity audit, production-only audit,
dashboard build and Chromium authentication pass. The production audit
reports zero findings. Two moderate `minimatch` findings remain in the
development graph. Existing audit policy was retained without new exemptions.

Open the cross-spawn PR first when account billing and owner review are
admitted, then integrate the Next.js patch once (either the equivalent #301
after bringing it up to date or the prepared branch). Recheck effective heads
and protected merge eligibility. After each merge, retain exact-main Verify
and CodeQL evidence. Then integrate recovery/roadmap, Phase 1A and Phase 1B
preparation in order. Public standard runner compute is free. Verify uploads
artifacts, uses cache and pulls from Docker Hub. Current repository cache
usage is zero, but billing details for Actions/Packages and external account
terms are not readable. The owner must confirm zero incremental exposure
before PR-triggered workflows. No PR or CI was started for these patches.
The existing #301 Verify run failed, including the static and Docker jobs.
The current full Ruff command on unmodified main independently reports
SIM102 at `strategy_promotion.py:203` (Ruff 0.17.6). Review a separate
behavior-preserving cleanup under the existing protected-source rules.
Check Docker Hub secret availability for the chosen PR author and event;
the failed job step alone does not establish a credential or billing cause.

**Ruff repair, 2026-12-04:** Main-based branch
`codex/ruff-sim102`, commit `7ad048f11e220d3f5354c6f09dedf7bebc54f0ee`,
combines an equivalent nested promotion-evidence condition. Full repository
Ruff and four targeted promotion tests passed. This changes a financial
promotion file and remains subject to protected-scope exact-head owner
authorization and required CI before merge. No checks have been bypassed.

**Phase 1B status:** On `0837e09`, the bounded synthetic replay reproduces
canonical chart/window hashes and passes authenticated browser acceptance.
The predeclared date and instrument remain 2026-08-01 UTC, Bybit linear
perpetual BTCUSDT. The direct exchange archive was reachable by metadata
only; applicable acquisition and derivation rights still lack an affirmative
grant. The selected alternative for owner admission is the Tardis first-day
sample of the same exchange, instrument and day. Official terms cover free
sample retention, derived data, single-user research and conditional private
cloud use. This is a new historical source under repository policy.
Admission remains blocked until the owner accepts the applicable terms for
Belgium/EEA, confirms any upstream and confidential cloud processing
conditions, and explicitly authorizes this exact zero-cost, one-day source.
There was no market-file download. The chart remains synthetic-only, and
Phase 2A entry evidence is pending. See the [Phase 1B runbook](DEPLOYMENT_RUNBOOK.md#phase-1b-single-day-replay).

**Phase 1B admission update, 2026-12-04:** The owner explicitly accepted the
Tardis terms for the selected 2026-08-01 Bybit BTCUSDT perpetual trades sample
for personal research and processing in a suitable confidential cloud
environment (conversation confirmation). Provider metadata lists this symbol
and data type. The CSV's exchange event and vendor arrival timestamps have
distinct meanings, and daily files are partitioned by vendor arrival time.
One file cannot establish full exchange-day coverage or publication timing.

No real sample has been acquired. The actual workspace plan and its
confidentiality/secondary-use terms, applicable upstream rights, and OCI
access remain unverified. A separate Tardis CSV adapter and source identity
are required; the Bybit public-archive replay remains probe-only. Admission
must preserve both clocks, enforce byte, row, memory and elapsed-time limits,
and verify publisher digest and independent content hashes. Keep licensed data
out of public artifacts, caches and logs. Until these gates pass, do not claim
real-data acceptance, scoring readiness or Phase 2A entry.

The owner has not confirmed Actions/Packages or Docker Hub zero-cost
availability. No PR or CI was started. Owner review of protected promotion
logic and current protected-branch requirements remain outstanding.

Map these phases onto the existing data and research contracts: R2/R3 for
provenance and capture, R4/R5 for Strategy Lab and its reader, R6 for validation,
R7 for the PIT publication spine, R8 for opportunity review, R9 for sizing/risk
and R10 for paper. The R0/R1 continuity work and private recovery can proceed
independently when authorized. Research Factory optimization returns to the
critical path only when measured workloads miss a budget and a reference-parity
benchmark identifies the bottleneck.

Value comes from filtering ideas cheaply, rejecting fragile candidates sooner,
and bringing a small set of inspectable opportunities to manual review.
Technical, fundamental and macro inputs should explain different aspects of the
same thesis rather than produce a universal rank without evidence. Add AI only
after citations, freshness and contradiction handling can be tested. Keep it
to sourced summaries and counterarguments. Numerical scores and trading or
risk decisions remain with deterministic contracts and the operator.

### Research protocol and financial evidence

1. Register the hypothesis, horizon, universe, clock/economic assumptions,
   baseline, parameter budget, selection rule and failure criteria before
   evaluating. Keep the original denominator and ordinals, including invalid,
   failed and skipped trials. Record data, strategy, configuration, seed and
   code identities. Preserve untouched holdouts and the existing owner gates.
2. Keep event, knowledge, and decision time distinct. Record publication and
   revision times, exchange/calendar, symbol history, venue and quality gaps.
   An archive's download time cannot establish earlier knowledge. For later
   equities consider original SEC filings and amendments; for macro consider
   real-time vintages such as ALFRED. These are candidates pending access,
   terms, timing and coverage review.
3. Fit on chronological folds and evaluate out of sample. Purge overlapping
   labels and apply embargo where applicable. Log all comparisons and report
   the actual multiple-testing procedure. Do not equate heuristic measures
   with CSCV/PBO or deflated Sharpe. One separately approved holdout use and
   prospective paper observation follow the frozen candidate.
4. Evaluate net edge against a suitable simple baseline with fees, spread,
   slippage, funding/borrow, latency, turnover and market impact where
   applicable. Use the existing cost shocks and seeded uncertainty/stability
   checks in [the research standard](QUANT_RESEARCH_STANDARD.md). Quantify
   uncertainty, downside, capacity, and sensitivity to regimes/parameters.
   Missing authority leaves net performance unavailable. Use Decimal for
   canonical results and rerun any faster approximation against it.
   An opportunity card is review material, not an order or a return promise.

### Free-first architecture and admission

Keep one modular application boundary: Next.js and lightweight-charts for the
authenticated reader, FastAPI for access and commands, PostgreSQL 16 as the
canonical study/portfolio store, immutable raw and Parquet objects plus
DuckDB/Arrow for bounded analysis. Run the existing worker on demand with its
own permissions; keep reader and worker credentials separate. Use one identity
and manifest chain across chart, study and result.

- **Codex Cloud** handles builds, disposable PG16 and tests. The local computer
  is a client. Plan one sample worker, one numerical thread and bounded CPU,
  RSS, bytes and wall time; retain only committed code and accepted evidence.
- **GitHub Actions** remains the required verification lane. Public repo and
  standard Ubuntu labels support free routine verification, but account usage
  and any metered storage, runner or external service exposure still require
  the owner check in the recovery baseline. Keep workflows, visibility and
  required reviews intact. No CI was triggered for this plan.
- **Hosting update 2026-12-10:** the OCI A1 host is no longer operational. Hosted target is
  now Cloud Run (europe-west1, scale to zero) + Neon Free PostgreSQL 16 + a Cloud Storage
  evidence volume on the GCP free trial (ends 2027-03-11); deployment assets and owner steps
  are in `deploy/cloudrun/README.md`. Same Lite contract (read-only SELECT-only API, no
  execution authority). The OCI items below are historical. Phase 1B data admission is
  unchanged: no provider switch without owner approval.
- **Existing OCI A1** is the conditional single-host option. Start capacity
  planning at 2 OCPU and 6–8 GiB for the read stack plus one serial worker,
  an estimate to test. Lite's proposed service limits total 2.75 GiB, before
  OS, worker and any existing capture processes. Its measured bounded study
  used about 128 MiB peak RSS in 26 seconds on its original host. Oracle's
  published Always Free envelope is 1,500 A1 OCPU-hours, 9,000 GB-hours, 200 GB
  combined boot/block, five volume backups and 10 GB Standard object storage.
  The runbook records a historical 100 GB archive volume. Confirm actual tenancy entitlement, billing, other workloads
  and idle reclamation before deployment. Load-sample normal use for seven
  days and require at least 2 GiB available memory and 30-day disk runway. Budget raw data,
  Parquet, database growth, build scratch and independent backup explicitly.
- **Native ARM and durability gates:** Inspect pinned base manifests and
  wheel/SWC availability for linux/arm64. The pinned Python and Node base
  indexes include arm64 and amd64. Require native image builds and
  smoke, migration and authenticated read checks, image/SBOM review and an
  independent PG16 plus referenced-object restore. PostgreSQL and API remain
  private. Use loopback HTTP or private HTTPS as required by the existing
  Lite API URL contract and use an authenticated private connection. Keep an
  independently verified private backup within quota and measure actual RPO
  and restore time. Defer continuous capture when storage/headroom is lacking.
- **Alternatives:** Free static hosting can serve documentation but cannot
  carry this authenticated stateful stack. Free managed database/container
  options add sleep, storage, egress and restore constraints; reevaluate only
  if existing OCI cannot pass admission. No second VM, Kubernetes, managed
  warehouse or paid market-data dependency is needed for Phase 1. Hosted
  read access requires patching and requalifying the dashboard. Prior read-only
  lockfile comparison found #301 removes seven Next.js findings; #250 did not
  remove the audited findings. Treat the dev/lint dependency and runtime image
  packaging separately. Account-specific alerts and current host state are
  unverified. See [Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
  and [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

### Open source and work allocation

Reuse the existing chart, analytical formats and Decimal/canonical ledger.
Use [pinned prior upstream assessments](upstream/ADOPTION_DECISIONS.md) as
historical reference. LEAN is a candidate for corporate-action and event
simulation comparisons; NautilusTrader for fill/book behavior; Qlib for
research-workflow patterns. Keep them out of the first slice. Review a pinned
version for recent release/support activity, license and data redistribution,
dependency security/SBOM, documentation and ARM viability. Run an isolated
identical-input parity and CPU/RSS/latency comparison with rollback and no
second source of truth. Existing VectorBT and Backtesting.py licensing concerns
and FinRL dependency/runtime findings make them lower-priority references.
No new upstream adoption is justified for Phase 1.

The lead owns scope, cross-component contracts and the final acceptance record.
This planning pass used independent product/backend, quant/data, and infra/
security reviews. For Phase 1, assign the fixture/ledger path to one implementer
and browser integration to another once the fixture contract is fixed. Give a
third reviewer parity, resource and negative-path checks on the final diff.
Use separate file ownership, read-only review by default, and one integration
branch. Share only synthetic IDs, API URLs and test evidence. Require every
handoff to specify input identity, owner of writes, observed results and open
gates. Owner decisions remain with the human.

### Exact next task

Create a single bounded synthetic browser acceptance slice for
`/terminal`, `/chart` and `/strategy-lab`. Use the fixture in
`tests/test_strategy_lab_e2e_fixture.py` and the evaluator, ledger and worker
pattern in `tests/test_strategy_lab_evaluation_scope_v1_postgres.py`.
Use a fresh disposable PG16 database and isolated state root. Seed two
deterministic UTC days for one synthetic BTCUSDT instrument and one small,
declared breakout parameter space. Preserve timing semantics in the fixture
but label its origin as synthetic and keep it outside market and promotion
authorities. Use the current route and context contracts. Prefer changes to
the fixture/test harness over changes to application behavior.

Use an authenticated headless browser to verify that chart bars and persisted
study share the same dataset binding and display synthetic provenance. Repeat
after restart and check canonical identities, hashes and row counts. Exercise
unknown/stale selection, missing costs, unauthenticated access and reader
mutation refusal. Record timings and memory for a single-thread worker and
enforce the existing 120-second and 1-GiB reference ceilings or stricter
limits where the selected runner requires them. Stop at this acceptance.
Public data acquisition, persistent hosting, strategy campaigns and trading
activation are subsequent decisions.

## Authorized Research Factory performance priority (2026-10-24)

The owner's Phase 1 Performance Foundation supersedes additional narrow
BTC/ETH research campaigns as the immediate engineering priority, within the
existing R4 research architecture. It does not replace the multi-asset north
star, approve later phases, or authorize the proposed 24-fold campaign.

`scripts/research_performance.py` provides an offline, synthetic, reproducible
reference/optimized benchmark: 86,400 bars, three existing SDK families,
40 trials total, two rolling folds per family, three fresh sequential processes,
one numerical thread, a 1 GiB OS memory ceiling and a 120 s deadline per process.
It reports materialization/evaluation time, throughput, peak RSS/commit where
available, process I/O, exact study/trial/report identities and source hashes.
It does not benchmark provider/Parquet I/O or database queue throughput.

The focused implementation reuses a target-independent execution schedule
inside each bounded walk-forward call. SDK source, strategy/study/trial
identities, execution timing, near ties, Decimal authority, splits and holdout
boundaries remain unchanged; parity is checked against the unchanged SDK.
The benchmark and focused regression evidence belong to the implementation PR;
broad verification and exact-main CI remain mandatory. No 10,000/100,000-trial
capacity, multi-worker scaling, alpha, paper or production readiness is claimed.
Columnar/selective loading, Decimal materialization, existing process-local
dataset caches, repeated indicators, split construction and worker admission
remain separate measured follow-ups. The permanent zero-recurring-market-data-
subscription decision and every existing owner gate remain in force.

### P2A memory-efficient loading (owner-authorized follow-up, 2026-10-25)

Extend the same research data plane with bounded 32,768-row reading and exact
in-batch Decimal sharing via Arrow dictionaries, retaining the original
conversion for high-cardinality groups. Writer settings, schemas, manifest and
object identities, logical hashing and the SDK source remain unchanged.
`strategy_lab_data_loading_v1` routes existing CLI/search/Decimal-rerun callers
through the existing full verifier even on warm cache hits; cache retention is
limited to one root-bound dataset and an estimated 512 MiB bar-payload budget.
No second dataset authority or new numerical/execution convention is introduced.

`scripts/research_loading_performance.py` retains a pre-P2A reader/SDK reference
and an offline 86,400-bar fixture; explicit pinned ETH development mode permits
only read-only loading of the existing 524,160-bar dataset under resource guards.
Before/after receipts and stage/cache/I/O findings belong to the implementation
PR. ETH median peak commit fell 896.73 -> 693.57 MiB, working set 881.60 ->
684.96 MiB; cold time 27.3645 -> 25.0679 s. The unsafe reference warm fast path
skipped verification; the new warm path performs full revalidation (14.3492 s,
88.35 MiB process read transfers). Preserve this negative cost finding alongside
the memory gain: there is no warm-speedup or physical-disk-I/O reduction claim.
Windows transfer counters do not establish physical disk bytes or OS cache state.
Complete row materialization, per-load verification and per-worker duplication
still require measured scaling work; no next phase or large campaign is started.

## Multi-Market Foundation P3A (owner-authorized, 2026-10-25)

Following #276/#277, the immediate authorized scope is a zero-subscription US
equity/ETF historical pilot. [Current provider preflight](DATA_PROVIDER_MATRIX.md)
records official Alpaca Basic/IEX, IEX HIST and Stooq evidence. **Real sources
remain EXTERNAL_BLOCKED**: no free API tier establishes this operator's intended
research/retention rights. Alpaca IEX is a technical fixture preference only;
the prior Databento ranking is historical and cannot override the permanent
`NO_PAID_MARKET_DATA_SUBSCRIPTIONS` decision.

`alpaca_equities_pilot_v1` provides a bounded, offline-only raw-page contract for
AAPL/SPY and the existing professional identity/calendar, raw/normalization,
historical bar, PostgreSQL Data Health, sealed dataset and PIT-query authorities.
IEXG execution-feed provenance stays distinct from XNAS/ARCX listing identity;
raw-only prices and exact existing NUMERIC precision are required. No new
authority, schema, engine, provider transport, secret or runtime activation is
added. Fixtures remain T0 engineering evidence; missing sessions, corrections,
duplicates, precision loss and incomplete pages cannot silently justify research.

Rights/Belgian eligibility, immutable retention, accepted dated terms, actual
access and AAPL/SPY availability, separately authorized real transport/onboarding
and an explicitly bounded owner-approved pilot remain external gates. The matrix
lists the exact required owner actions. Fixture health/sealing is neither real
provider success nor consolidated, corporate-action-complete, survivorship-free
or professional-validation evidence. Crypto research and all owner/holdout/
operational/financial gates are unchanged. Stop after P3A; no P3B or activation.

## Research Factory P2B.2.1 — canonical distinct-configuration baseline (2026-10-26)

Owner-authorized scope: existing three SDK families and verified evaluation
infrastructure only; one single-worker offline acceptance on the same pinned
86400-bar fixture, no SDK/domain/evaluator change or alternate parameter authority.
Full canonical ParameterSpaceV1 / EXHAUSTIVE SearchPlanV1 enumeration yields
trend480 raw/380 admissible/100 rejected (fast_not_shorter_than_slow), mean
reversion240/240/0, breakout84/64/20 (exit_channel_not_shorter): **804 raw,
120 explicitly rejected, 684 genuinely distinct admissible configurations**.
Original full-study/trial identities, ordinals and space indices are retained;
planned multiple-testing denominators still include all804 points. These
full-space study identities differ legitimately from P2B.1's reduced declarations.

The existing benchmark adds an explicit distinct mode, with no modulo/repetition
or silent truncation. Four spread representatives per family (admissible list
first, thirds, last) use those same full studies for standalone parity. Existing
immutable scopes, schedule helpers, financial maths and result hashes are reused.
Hosted complete repeats, exact twelve-result representative comparison and
explicit 684 unique completions are required under unchanged512 MiB/one numerical
thread/external120 s limits and existing host-specific safeguards. No full684 reference
timing, profitability, net-return or10000-task capacity claim. Stop after P2B.2.1;
no P2B.2.2, multi-worker, new family/provider/capture/holdout/paper/broker activation.

**Acceptance PASS**, standard public Windows
[run40363915645](https://github.com/omerasik/investing_tradin_platform/actions/runs/40363915645),
source head2b383aa: three complete reference12, optimized12 and optimized684
repetitions. Every full run **684/684 distinct**, zero failures/exclusions/stops;
all twelve representative standalone calculations/input/decision/metric/identity
hashes exact. All684 full result records and chains identical across repetitions.
The other672 configurations have repeated optimized results, not a standalone
oracle comparison. Workload times20.055766/19.931741/19.001776 s; median
**19.931741 s /34.317123 configurations/s**. Median parent wall20.906 s includes
startup/planning/serialization; canonical planning median0.518068 s. Matched
representative12 medians reference25.420073 -> optimized9.017879 s. Do not
infer full684 standalone time/speedup or compare with P2B.1's different workload.

Reported evaluator peak commit median179.66/max181.09 MiB, working set
median151.12/max152.15 MiB before final JSON serialization; hard512 MiB ceilings
apply through child exit. Full684 median stages: verification3/5.947523 s;
metrics684/5.096704 s; targets trend380/1.416524 s, mean reversion240/1.268911 s,
breakout64/1.700270 s; materialization3/1.495812 s; held684/0.209894 s;
schedule3/0.010895 s. Verification is the largest fixed stage, metrics the
largest per-configuration stage. No further optimization is part of this phase.

Windows2025 AMD64/4 CPUs, ImageVersion20261021.278.1, managedCPython3.12.14,
NumPy2.5.3/PyArrow25.0.1/DuckDB1.5.5. Full-run minima available RAM14142943232,
commit17402925056, relevant-volume free33233936384 bytes. Fixture and receipts
allocate9715712 bytes, logical9696507 before summary/bootstrap metadata; system/
TEMP C: and workspace D: separately guarded. Per child process transfers read
22293168/write730371..731004 bytes; physical I/O unavailable, OS caches not
flushed. No stopped/timeout/failed run; original fixture and all immutable byte/
logical witnesses reproduced. Catalog SHA
`c39ef9c22c1dd0111776a053381318aa895b033af9de3ac0744481f23065df00`,
full result chain `61232003e1d3cd473abd5860e732f0b4b7f069669ea475f28f1b28b78fdceeb9`.
[Artifact12668339193](https://github.com/omerasik/investing_tradin_platform/actions/runs/40363915645/artifacts/12668339193)
ZIP SHA `c5d1fc00849b1d7340bb6ce84af12054f437a603aea393d0bde9e8a0325ee6f2`,
seven-day retention; full684 receipt SHA
`a4646af0abf9d228f87b6882d02fc4aa870bad690131e1102a8f5d43f0523646`.
Downloaded metadata/receipt hashes and acceptance independently revalidated;
no local benchmark. Fourteen focused enumerator/identity/guard/evidence tests
and11 SDK/scope parity tests passed. Only documentation follows accepted source;
opt-in label removed to avoid a second benchmark. Final-head CI, documented
solo-maintainer review, normal merge and exact-main evidence belong to
[PR#281](https://github.com/omerasik/investing_tradin_platform/pull/281).

## Research Factory P2B.1 — final merged acceptance (2026-10-26)

PR [#279](https://github.com/omerasik/investing_tradin_platform/pull/279) merged as
`15bca04925d384242671b75ccef68d45fba74a91`; exact-main PUSH
[verify40360709165](https://github.com/omerasik/investing_tradin_platform/actions/runs/40360709165)
and [CodeQL40360709145](https://github.com/omerasik/investing_tradin_platform/actions/runs/40360709145)
passed. Final reviewed head03a605e
[acceptance40358641365](https://github.com/omerasik/investing_tradin_platform/actions/runs/40358641365)
passed three complete ref40/opt40/opt1000 repeats, exact original fixture,
Decimal inputs, decisions, metrics and immutable identities; zero mismatches.
Matched same-VM medians ref40 -> opt40 **63.128456 -> 7.258056 s (8.70x)**,
0.633629 ->5.511118 tasks/s. Opt1000 median **31.974783 s /31.274645 tasks/s**;
max commit171.13 MiB/working set140.96 MiB. Verification3/4.784895 s,
held0.352348 s; negative materializations3 versus1 retained. Exactly1000
repeated tasks over40 unique configurations, not1000 distinct hypotheses.
[Artifact12667930847](https://github.com/omerasik/investing_tradin_platform/actions/runs/40358641365/artifacts/12667930847)
ZIP SHA256 `d73e9ce2b3067b4b5bed250fee0fe6783669a9cfce10b52f4672f3b1402ccc05`,
seven-day retention; fixture/receipt allocation2674688 bytes before summary.
Original512 MiB/120 s/single-thread/local guards unchanged. No full-reference1000
time/speedup is inferred. The earlier hosted/local results below are historical;
their draft/unproven dispositions are superseded by this final merged evidence.

### Historical first isolated 1000-task acceptance (2026-10-26)

Owner-authorized standard public windows-latest acceptance run
[40356628160](https://github.com/omerasik/investing_tradin_platform/actions/runs/40356628160)
passed all three repetitions of reference40, optimized40 and optimized1000.
The existing 86400-bar preparation reproduced exact dataset/catalog, manifest,
logical-content, Parquet object bytes/hash and recorded Windows SDK/input/result
identities. All decisions, Decimal inputs, metrics and study/trial/result hashes
match; zero failures/exclusions. The 1000 tasks repeat 40 configurations, not
1000 independent hypotheses. No new data authority or numerical engine.

Matched same-run 40-task medians reference -> optimized: 71.193229 -> 8.139306 s,
0.561851 -> 4.914424 tasks/s (8.75x); parent wall 71.640 -> 8.594 s. Peak commit
174.45 -> 170.72 MiB, working set 149.45 -> 138.10 MiB. Verification falls
40/65.793515 s -> 3/5.255977 s; held mapping 2.392297 -> 0.021876 s. Preserve
the materialization negative: 1/0.425562 s -> 3/1.253819 s. Do not compare these
matched runner results with local wall times as if they were the same host.

Optimized1000 completes 1000/1000 in every repetition: median 35.224211 s,
28.389564 tasks/s, parent wall 35.672 s. Median peak commit/working set
169.43/138.16 MiB; observed maxima 169.47/139.00 MiB. Three full verifications
cost 5.226092 s, three execution schedules 0.012222 s, 1000 held mappings
0.418376 s. Repeated result chain is identical. Old reference1000 remains
censored: no complete reference1000 time or speedup is extrapolated.

Workflow is narrowly opt-in on PR #279, read-only, no secrets/services, pinned
actions and same-repository check. Separate ephemeral policy: 4 GiB free on
workspace/TEMP/system volumes, 2 GiB RAM/commit reserves, unchanged 512 MiB child
and working-set caps, one numeric thread and external120 s deadline. Local
24 GiB disk/512 MiB reserve/1 GiB runtime commit guards are unchanged. No paid
larger runner or OCI use. Windows 2025 AMD64, 4 CPUs, managed CPython3.12.14,
NumPy2.5.3/PyArrow25.0.1/DuckDB1.5.5 are recorded. Initial setup-python failure
(no Windows installer for security-only3.12.14) is retained; pinned uv installs
the same patch. Measured fixture/receipt allocation 2674688 bytes before final
summary; environment and per-volume free space retained. Process I/O is not
physical disk I/O and OS caches were not flushed.

[Artifact 12667170928](https://github.com/omerasik/investing_tradin_platform/actions/runs/40356628160/artifacts/12667170928)
has ZIP digest 804f6ead0eb140f749872973e800690c4f92f8a0828024468c286da47d3788b4
and seven-day retention; compact metrics/digests remain in #279. Final current-head
CI/solo-maintainer review and exact-main integration evidence are recorded there.
No profitability, multi-worker/DB throughput, 10000-100000 distinct-configuration
capacity, operational approval or next phase is established. STOP after P2B.1.

### Retained local position-schedule and host-memory evidence (2026-10-26)

The owner's position-calculation/security continuation stays in P2B.1.
Independent security PR #280 exact-pins Bookworm libssl3/openssl to
3.0.22-1~deb12u2 (official Debian fixed-version/amd64/arm64 availability checked).
PR CI, image scan, SBOM/attestation and runtime checks passed; normal merge
ed223019103b162a024197f8a763b242d5fa8dbb, exact-main CI tracked in #280.
Digest, other dependency pins, runtime gates and scanner policy are unchanged.
PR #279 now includes this main base; no independent security diff is duplicated.

The real verified scope reuses the existing walk-forward target-independent
execution schedule once per verified dataset/cut/lag/study. Each trial retains
its parameter-dependent targets; the existing position-mapping helper consumes
the shared schedule. Immutable bytes backing, retained-input budget accounting
and scope/error/cancellation cleanup apply. SDK and walk-forward source remain
unchanged. Existing gap/segment/fill-collision/lag/causality/Decimal parity tests
plus focused integration tests passed (18 tests); mypy remains 117/117.

Three complete position-optimized 40-task runs match the original reference40
oracle exactly, with no failures/exclusions. Medians: earlier batch-only
16.721054 -> 8.128091 s, 2.392194 -> 4.921205 tasks/s. This shared-host recorded
comparison is not a completed reference1000 timing. Held mapping now costs
0.015217 s for 40 tasks, with three schedule builds/0.011649 s; verification
3 calls/5.164689 s. Median peak commit/working set 170.30/142.51 MiB. Each
active 86400-bar schedule retains 691200 data bytes inside the existing budget.

**Historical local-only gate was unproven; superseded by final hosted acceptance.** Initial position run
stops at host RAM guard after 11.766 s: 334 completed tasks, no mismatches,
held mapping 0.137269 s. Minimum RAM 522842112 bytes breaches the 512 MiB
reserve. After cleanup/renewed admission, final run stops at 5.000 s with
124 completed tasks; commit headroom 997707776 bytes breaches the unchanged
1 GiB runtime floor. Its verification/held costs are 1.484072/0.072639 s.
All completed task results match reference40; prefixes are not full-run times
or peaks. Both stop on host guards, not the 120-second deadline. Keep prior
781-task deadline and all new negative receipts; do not extrapolate 1000-task
throughput or retry with relaxed limits. Resources/CI must permit complete
acceptance before merge. No further research phase, campaign or OCI A1 work.

### Preserved earlier data-scope and deadline evidence


The owner-authorized bounded verified input scope is measured on the existing
86,400-bar synthetic fixture. Original full verification supplies the exact
rows for private immutable SDK inputs; independent scopes reverify persistent
evidence. Standalone loading, SDK source, data authority, Decimal authority,
strategy/study/trial/result identities, execution and holdout rules are unchanged.
The worker hook follows existing claim batches (default 8). The direct harness
uses three study scopes and registers no studies; DB/pool throughput is unmeasured.

Three fresh sequential 40-task runs/mode preserve exact input, decision, metric
and identity parity: medians reference -> optimized 108.634210 -> 16.721054 s,
0.368208 -> 2.392194 tasks/s (6.50x). Including child startup, parent wall is
109.547 -> 17.672 s (6.20x). Peak commit 191.09 -> 170.28 MiB; working set
159.88 -> 138.32 MiB. Full verification count falls 40 -> 3, cost 100.762419 ->
8.089020 s. Preserve the negative cost: materializations rise 1 -> 3 and
0.692338 -> 2.133101 s. Process read transfers 176,853,434 -> 21,055,354 bytes
are not physical disk I/O; OS caches were not flushed. All six runs have zero
failures/exclusions and identical fingerprints. Receipts/hashes belong to PR #279.

**Historical pre-schedule gate FAILED; that draft disposition was superseded by final hosted acceptance/merge.**
The workload repeats 40 unique configurations, not 1000 economic hypotheses.
Reference hits the unchanged external deadline at 120.297 s, retaining 42
completed tasks; optimized hits it at 120.062 s, retaining 781 completed tasks
whose results all match reference40. Both prefixes have zero evaluation failures
or exclusions; 219 optimized tasks remain unfinished. The snapshots at their
last completed tasks are censored evidence, not full-run times/peaks. Do not
calculate a full-1000 speedup from these different task prefixes. Optimized full
verification is 3 calls/7.579261 s; repeated held-position work is now dominant
(80.480575 s), metrics 12.487501 s and targets 9.740101 s. No new optimization
phase or resource-limit change is authorized. Requested repeated runs stop at
the first non-completion. A small tested harness correction drains Windows
stdout after guarded termination so completed prefixes survive timeout.

The Oct25 RESOURCE_BLOCKED disk receipts remain. Oct26 host admission passed:
35,575,427,072 free bytes (33.1322 GiB), 2,119,430,144 bytes available RAM and
5,208,887,296 bytes commit headroom. Limits remain 512 MiB process/working set,
512 MiB host reserve, 24 GiB disk floor, one numerical thread and 120 s/run.
Both scale stops are deadlines, not host-resource guard failures. Eight raw
receipts occupy 446,464 allocated NTFS bytes; the unchanged read-only fixture
occupies 2,060,288 bytes. Host free-space changes are not benchmark scratch.
The first reference40 timeout overlapped the read-only health audit and predates
the prefix-drain fix; preserve it separately from the three clean comparisons.

The disk floor protects host paging/capture headroom after the recorded outage,
not benchmark scratch. Only C: is a normal data volume. Windows read-only
capture check reports existing ATTENTION (R0/U2 inactive; no recent finalized
manifests); no capture, database, pagefile, external service, provider or owner
gate is changed. OCI A1 is not used. Isolated research compute is advisable but
not provisioned or capacity-proven. PR correctness/security CI and exact-head
solo-maintainer review are recorded in #279; green CI cannot replace failed
scale acceptance or justify merge/exact-main claims. No 10000-100000-task,
profitability, holdout, paper or next-phase approval is implied. STOP P2B.1.

## North star (recorded 2026-09-06, Module 3G.0)

The platform is treated from this point forward as a **Professional
Multi-Asset, Multi-Account Investment & Trading Intelligence Terminal**. The
final system must support, in addition to everything already tracked in the
RQ matrix below:

- Active long-term portfolio management.
- Medium-term/tactical investing.
- Swing trading.
- Systematic short-term trading.
- Personal broker accounts.
- Prop-firm accounts.
- Separate capital/risk policies per account (investment and trading
  capital, policy and execution authority remain separated even where
  data/intelligence is shared — see
  [RISK_MANAGEMENT_POLICY.md](RISK_MANAGEMENT_POLICY.md)).
- Robust historical backtesting and a professional Strategy Lab: long
  historical windows, corporate-action correctness, delisted securities,
  survivorship-bias handling, point-in-time correctness, immutable source
  capture, reproducible sealed datasets, multi-timeframe research, and
  transaction-cost/slippage-aware backtesting.
- Strategy research and strategy comparison.
- Global opportunity ranking/discovery across markets and horizons.
- Macro/regime intelligence.
- Fundamental/valuation intelligence.
- Deterministic, independent risk (unchanged authority boundary from every
  prior module).
- A paper → broker sandbox → shadow → separately-authorized live
  progression, with live trading remaining disabled until each stage is
  independently earned.

This section records scope, not new status claims: every RQ row below keeps
its own evidence-gated status, and nothing here promotes any capability to
`VERIFIED`. See
[MODULE_3G0_PROVIDER_SELECTION_AND_LICENSING_PREFLIGHT.md](archive/MODULE_3G0_PROVIDER_SELECTION_AND_LICENSING_PREFLIGHT.md)
for the first concrete step toward the real-data portion of this north star
(a research/documentation-only provider recommendation, pending owner
approval — no provider is activated).

Sub-module status toward the first real-data vertical slice: **3G.1a**
(disabled-by-default Databento adapter), **3G.1b** (OHLCV bridge into
`PostgresHistoricalBarStore`) and **3G.1b.1** (multi-interval Data Health
correctness) are merged and exact-main verified. **3G.1c**
([pilot readiness and activation gates](archive/MODULE_3G1C_PILOT_READINESS_AND_ACTIVATION_GATES.md))
makes that path operationally ready for a real pilot without activating
anything. **3G.1d Phase 1** (read-only cost/metadata preflight tooling),
**3G.1e**/**3G.1e.1** (pilot instrument master onboarding and its
knowledge-time correction), **3G.1f.1** (OpenFIGI current-identity enrichment)
and **3G.1f.2** (SEC EDGAR PIT fundamentals authority and the two-clock fix)
are merged. **3G.2** (corporate actions) has not started and is separately
approved only after a successful 3G.1d Phase 2.

**NEXT-01 is externally blocked, not complete.** Two real-source verifications
remain unrun because the required operator configuration does not exist in any
environment this repository has access to:

- **Databento 3G.1d Phase 2** (the bounded real historical retrieval) needs
  `DATABENTO_API_KEY` *and* a separate, explicit owner authorization of the
  exact activation packet, because it spends real money.
- **SEC EDGAR real-source probe** needs `SEC_USER_AGENT` (SEC's fair-access
  policy requires a declared contact string; the API itself is free and needs
  no key) plus owner authorization to make the outbound call. Module 3G.1f.2's
  response-shape parsing is modelled on SEC's published documentation and has
  **not** been verified against a live response.

No fixture in either path has been relabelled as real-market evidence.

## Multi-asset instrument authority (NEXT-02)

**3H.1** ([futures contract, margin and continuous-series
authority](archive/MODULE_3H1_FUTURES_CONTRACT_AUTHORITY.md)) extends the existing
`ProfessionalInstrument` master with five sibling tables (migration
`20260907_0041`) rather than adding columns to `professional_instruments` or
creating a second instrument authority. It adds series/root identity, tick
value bound to the contract multiplier by a database CHECK, settlement
semantics, the full contract date lifecycle, two-clock exchange margin, and
content-hashed versioned continuous-series roll policies whose materialized
members are immutable and non-overlapping. Open-interest-driven rolls fail
closed pending NEXT-03. All contract data is fixture data; no exchange was
contacted.

**3H.2** ([crypto instrument, funding-convention and venue-rule
authority](archive/MODULE_3H2_CRYPTO_INSTRUMENT_AUTHORITY.md)) completes NEXT-02 with
three further sibling tables (migration `20260907_0042`): first-class SPOT /
PERPETUAL / DATED_FUTURE semantics, venue as part of instrument identity,
base/quote/settlement asset separation, linear/inverse/quanto coherence
enforced in Python and by database CHECK, and a separated static-identity
versus venue-revised-state boundary (tick size, quantity step, minimum
quantity/notional live in a two-clock versioned rules table, not in static
metadata). The migration widens the currency columns from `CHAR(3)` to
`VARCHAR(12)` so `USDT`-style assets are expressible, while Python validation
stays strictly ISO-4217 three-letter for every non-crypto asset class. Funding
*conventions* are modelled; funding *rates*, mark and index prices and open
interest are explicitly deferred to NEXT-03. Margin and leverage are
deliberately excluded as account/risk-layer state (NEXT-10/NEXT-11). All venue,
asset and contract data is fixture data; no exchange was contacted and no
provider is activated.

3H.2 also replaces the shared-database instrument-discovery workaround
introduced in 3G.1f.2 (renaming fixtures so they sort last) with an enforced
`operator_dashboard.RESERVED_TEST_FIXTURE_PREFIX`: test-fixture instruments are
omitted from the unfiltered discovery page while remaining fully searchable and
readable in detail.

Exact merged-main run `34116111609` verifies Module 3H.2 on commit
`0a59f95faf6fe2d3cee4b7b830e6ca3129ce432a`: migration head `20260907_0042`
applied, all **816 tests without skips**, all **151 restore-critical tables**
reconciled after a fresh `pg_restore`, the **117/117** mypy ratchet, the
zero-error mypy slice now including `crypto_instruments.py`, and every
configured security, supply-chain, container, attestation, frontend, smoke and
browser gate. This verifies the engineering authority only — no venue was
contacted, every crypto instrument, asset, venue and rule remains fixture data,
and it grants no data or trading authority.

NEXT-02 (Multi-Asset Instrument Authority V2) is engineering-complete across
3H.1 and 3H.2.

## Multi-asset market data authority (NEXT-03)

The NEXT-03 architecture was reviewed and approved on 2026-09-07 and proceeds
incrementally, one independently reviewable authority layer per PR: **3I.1**
futures settlement + open interest, **3I.2** crypto funding + mark/index +
crypto open interest, **3I.3** deterministic futures term-structure derivation,
**3J.0** generalized Feature Authority subject identity (a prerequisite for
connecting 3I.1–3I.3 evidence to the Feature Authority; not a market-data
module itself). The **3J.1** scope proposal ([Multi-Asset
Derivatives Feature Pack](MODULE_3J1_PROPOSAL_MULTI_ASSET_DERIVATIVES_FEATURE_PACK.md))
recommended seven concrete derivatives feature definitions against
3I.1–3I.3/3J.0 evidence, with all five architecture decisions owner-decided
(`FeatureFamily` naming, open-interest scope, mark/index matching, formula
de-duplication, and the single-sealed-dataset identity rule); **all seven are
now implemented and exact-main verified** across Modules 3J.1a, 3J.1b and
3J.1c (see below), and **3J.2a** (Subject-Aware Strategy Lab Feature Binding
V2) is also implemented and exact-main verified, establishing the
generalized research-input boundary between that feature evidence and the
existing Strategy Lab research stack. A further **3J.2b** proposal ([First
Deterministic Crypto Perpetual Strategy Research
Architecture](MODULE_3J2B_PROPOSAL_CRYPTO_PERPETUAL_STRATEGY_RESEARCH.md)) —
docs-only, approved/merged (PR #116), not yet implemented — evaluates
whether that path is actually research-complete end to end for a first
crypto-perpetual strategy. Following owner review, all previously open
architecture items are **owner-decided**: pure basis mean reversion on
`crypto_mark_index_basis` alone as the sole v1 signal feature; Architecture 1
(price-return-only, funding cashflows excluded, funding sign convention
deferred to a future Architecture 2); a single sealed dataset (Option A)
spanning `MARK_PRICE`/`INDEX_PRICE`/`OHLCV` for the same instrument, read
through a new dataset-bound tradable-bar research reader; fixture-only
crypto perpetual OHLCV activation; and a new, independent, research-only
signed-exposure abstraction (`SignedResearchSignalObservationV2`/
`SignedResearchSignalSeriesV2`). See that document for the full revised
architecture and the two-stage 3J.2b.1/3J.2b.2 implementation decomposition
it recommends — no implementation PR has been opened yet. **3I.4**
(top-of-book quotes) remains planned but not
authorized — this status is unchanged by 3J.0/3J.1/3J.2a/3J.2b. **3I.5** (trade-by-trade and L2
order book) is explicitly deferred pending a separate storage-tier
architecture decision — object storage/Parquet, partitioned catalogue,
hot/cold tiers, checksummed manifests and a replay interface — and must not be
forced into the current low-cardinality immutable evidence tables.

**3I.1** ([futures settlement and open-interest
authority](archive/MODULE_3I1_FUTURES_SETTLEMENT_OPEN_INTEREST.md)) extends the
existing pipeline in place (migration `20260907_0043`): no second source
registry, dataset registry, Data Health system or observation envelope. Two new
observation kinds carry their canonical normalized value in typed payload
tables, with `normalized_value` holding only a non-financial pointer marker,
dataset sealing hashing the canonical typed values, and the backward-compatible
JSON projection synthesized at read time — one durable authority per value, and
envelope/payload kept one-to-one by a deferred constraint trigger in one
direction and a primary-key foreign key in the other. Source authorization
becomes fail-closed on two axes (`AssetScope` enum plus per-observation-kind
capabilities enforced by a composite foreign key), so OHLCV authority never
implies settlement authority. Settlement stays distinct from close/last
trade/mark; open interest always carries an explicit unit and is never
converted between units. Settlement and open interest resolve only to real
3H.1 contracts, never to a synthetic continuous series, and no
open-interest-driven roll policy is enabled. All values are fixture data; no
exchange or provider was contacted.

Exact merged-main run `34125596414` verifies Module 3I.1 on commit
`179422a7893d7450c3b87bb39a30df6e1084ffe3`: migration head `20260907_0043`
applied, all **841 tests without skips**, all **154 restore-critical tables**
reconciled after a fresh `pg_restore`, the **117/117** mypy ratchet, the
zero-error mypy slice now including `futures_market_observations.py`, and every
configured security, supply-chain, container, attestation, frontend, smoke and
browser gate. This verifies the engineering authority only — every settlement
price, open-interest figure and contract date remains fixture data, no exchange
or provider was contacted, and it grants no data or trading authority.

**3I.2** ([crypto funding, mark/index and cross-asset open-interest
authority](archive/MODULE_3I2_CRYPTO_FUNDING_MARK_INDEX_OPEN_INTEREST.md)) extends the
same pipeline again (migration `20260907_0044`), with no second source
registry, dataset registry, Data Health system, observation envelope — or
open-interest system. Four new kinds carry typed canonical payloads:
`FUNDING_RATE_REALIZED`, `FUNDING_RATE_INDICATIVE`, `MARK_PRICE` and
`INDEX_PRICE`, with `MARK_PRICE != INDEX_PRICE != OHLCV close != last trade !=
SETTLEMENT_PRICE` and no fallback between them. Realized and indicative funding
are two kinds rather than one kind with a status column, kept unable to
substitute for each other by separate per-kind source capabilities, an envelope
kind that is the sole authority (the typed table stores no discriminator), a
set-valued constraint trigger, and mutually exclusive time semantics; only
venue- or provider-published estimates are admissible, and successive estimates
for one future funding instant are all preserved with point-in-time visibility.
Funding is validated against the existing 3H.2 `crypto_funding_conventions`
authority resolved at both clocks (effective funding instant, platform
knowledge time), so a schedule the venue announced later cannot validate an
earlier replay.

**The open-interest compatibility decision:** the physical table
`futures_open_interest_observations` was renamed to
`open_interest_observations` — one cross-asset authority, no parallel crypto
pipeline — while the canonical payload identity folded into sealed dataset
content hashes and `normalized_value` markers was **frozen** at the old string.
Generalizing a storage name therefore changed the identity of zero
already-sealed datasets, and both PostgreSQL suites prove it by comparing
`seal_dataset()` against an independent re-implementation of the sealing
formula with that token written out as a literal. Crypto open interest requires
an existing 3H.2 specification, is bound to `PERPETUAL`/`DATED_FUTURE` (spot
fails closed), must name the contract's own base or quote asset for
asset-denominated units, and is never converted between units. Data Health
gained crypto checks whose completeness claims come only from an explicit
versioned funding convention; indicative funding, mark and index cadence are
never invented. All values are fixture data; no crypto venue or data provider
was contacted.

Exact merged-main run `34151658044` verifies Module 3I.2 on commit
`59a6e4931110d7c04a9dc7fdb94272e00dd8c335`: migration head `20260907_0044`
applied, all **888 tests without skips**, all **156 restore-critical tables**
reconciled after a fresh `pg_restore`, the **117/117** mypy ratchet, the
zero-error mypy slice now including `market_observation_payloads.py` and
`crypto_market_observations.py`, CodeQL run `34151658040`, and every configured
security, supply-chain, container, attestation, frontend, smoke and browser
gate. This verifies the engineering authority only — every funding rate, mark
price, index price, open-interest figure, venue name and funding schedule
remains fixture data, no crypto venue or data provider was contacted, and it
grants no data or trading authority.

**3I.3** ([deterministic futures term-structure
derivation](archive/MODULE_3I3_FUTURES_TERM_STRUCTURE.md)) is FUTURES ONLY: crypto has
`MARK_PRICE`/`INDEX_PRICE` but no first-class settlement-price authority, so a
crypto curve remains a later, separately reviewed module rather than a silent
extension. A term structure is derived evidence, not raw market data — no new
`ObservationKind`, no write into `historical_raw_observations`, no second
market-data source registry, and no mutation of the sealed `SETTLEMENT_PRICE`
observations 3I.1 already produced. Three new tables (migration `20260908_0045`)
form a separate derived-artifact authority: a versioned, content-hashed
`futures_term_structure_methods` registry whose schema makes an undeclared
classification threshold or carry day-count convention structurally impossible
(not merely application-refused); one immutable `futures_term_structure_curves`
row per exact PIT snapshot (series, sealed dataset, method, `as_of`,
`knowledge_at`), idempotent on identical replay and conflicting only on a
genuine hash mismatch; and one `futures_term_structure_points` row per real
3H.1 contract, whose `instrument_id` foreign key into
`futures_contract_specifications` makes a continuous synthetic series, an
equity or a crypto instrument mechanically impossible as a point, and whose
deferred constraint trigger proves at COMMIT that the point's frozen settlement
snapshot and its contract's series both match the canonical evidence they were
taken from. The base method reads only `SETTLEMENT_PRICE` (no OHLCV/mark/index
fallback), performs no interpolation or extrapolation, orders points by 3H.1
expiration identity rather than symbol text, and declares its own finality and
same-session/staleness policy explicitly rather than inheriting an implicit
one. All values are fixture data; no exchange was contacted.

Exact merged-main run `34188635516` verifies Module 3I.3 on commit
`05c8f427a68392299a756a5e8146d0fcc2cf0c88`: migration head `20260908_0045`
applied, all **907 tests without skips**, all **159 restore-critical tables**
reconciled after a fresh `pg_restore`, the **117/117** mypy ratchet, the
zero-error mypy slice now including `futures_term_structure.py`, CodeQL run
`34188635570`, and every configured security, supply-chain, container,
attestation, frontend, smoke and browser gate. This verifies the engineering
authority only — every settlement price, contract date and derived curve
value remains fixture data, no exchange or data provider was contacted, and
it grants no data or trading authority.

**3J.0** ([generalized Feature Authority subject
identity](archive/MODULE_3J0_FEATURE_SUBJECT_IDENTITY.md), migration `20260908_0046`)
is **identity infrastructure only** — no derivative feature (curve slope,
carry, curvature, contango/backwardation, roll yield, funding basis,
open-interest change) is computed here. The durable Feature Authority
(`feature_authority.py`) generalizes in place from an instrument-only
`FeatureMaterialization.instrument_id` to an explicit `(subject_type,
subject_id)` pair supporting `INSTRUMENT` (resolved against
`professional_instruments`) and `FUTURES_SERIES` (resolved against the
existing 3H.1 `futures_contract_series`); no second feature-materialization
table, store or subject registry is created. Every existing row backfills to
`subject_type='INSTRUMENT'`, `subject_id=instrument_id` without recomputing
any value or content hash, and a retained legacy `instrument_id` column is
kept permanently coherent with the canonical subject pair by a CHECK
constraint rather than left as a second, independently-disagreeable identity.
A `hash_version` column separates the untouched pre-3J.0 content-hash formula
(`V1`, produced by the unchanged `materialize()`/`latest_as_of()` instrument
convenience wrapper) from the new subject-aware formula (`V2`, produced by the
new `materialize_subject()`/`latest_as_of_subject()` generalized API) — the
two are structurally distinct payloads, so a V2 row can never collide with a
V1 row for the same textual identifier. A deferred constraint trigger proves
at COMMIT that a `V2` row's subject actually exists in its canonical authority
(intentionally not applied to `V1` rows, which predate any such check and
which several already-established Postgres suites rely on continuing to
accept unregistered fixture instrument identifiers). Uniqueness moved from an
instrument-keyed constraint to a subject-keyed one, with the old constraint
dropped outright so exactly one uniqueness authority exists. All values are
fixture data; no exchange or data provider was contacted, and no strategy,
signal, opportunity, order or risk authority is granted.

Module 3J.1a (Derivatives Feature Foundation + Futures Curve Feature Pack)
extends the Feature Authority in place with one new stable `FeatureFamily`
member, `DERIVATIVES` (migration `20260909_0047`, a constraint-only widening
of `feature_definition_versions`' family CHECK; zero new tables, no existing
V1/V2 row or hash touched), and a new deterministic calculator/orchestrator
module, `src/trade_platform/derivatives_features.py`, that registers and
materializes three v1 `FUTURES_SERIES` feature definitions
(`futures_front_back_normalized_spread`, `futures_annualized_calendar_spread_rate`,
`futures_curve_curvature`) over already-derived, immutable 3I.3 futures
term-structure curves — never independently re-selecting raw settlement
observations — through the unmodified
`PostgresFeatureAuthority.materialize_subject()`. `dataset_version` is always
`str(curve.dataset_version_id)`; every materialization independently
re-verifies subject/curve/dataset identity and PIT visibility before
computing a value, and every failure path (insufficient points, missing or
zero-length day-count year fraction, identity mismatch, unsealed/unknowable
dataset) fails closed with no row written. Quality is `VALIDATED` only when
every consumed curve point is `FINAL` and non-stale, `DEGRADED` when the
upstream 3I.3 method explicitly permitted and a preliminary/stale point was
actually consumed, and `REJECTED` is never produced. This is the bounded
3J.1a scope only — `open_interest_change` (3J.1b) and the crypto mark/index/
funding features (3J.1c) are explicitly out of scope for this module.

Module 3J.1b (Cross-Asset Open Interest Change Feature) adds exactly one new
v1 `INSTRUMENT` feature definition to the `DERIVATIVES` family 3J.1a
established -- `open_interest_change` (`OI[t] - OI[t-1]`) -- through a new
sibling calculator module, `src/trade_platform/open_interest_features.py`,
reusing the unmodified `PostgresFeatureAuthority.materialize_subject()`. No
new table, feature store, dataset registry, subject registry or migration is
introduced (3J.1a's own migration `20260909_0047` already widened the family
CHECK). One cross-asset definition serves both a futures contract
(`CONTRACTS`) and a crypto instrument (`CONTRACTS`/`BASE_ASSET`/`QUOTE_NOTIONAL`)
via the single canonical `open_interest_observations` authority; raw OI level
is never separately materialized. Both OI observations must be members of the
exact same sealed `historical_dataset_versions.dataset_version_id`, share
identical `unit` and `unit_asset` (never converted), and be independently
PIT-visible (`decision_at`-gated); the prior observation is the most recent
eligible one, ranked `revision DESC, ingested_at DESC` -- the same convention
the existing historical authority already uses -- and an ambiguous pairing
(two provider identifiers resolving to the same canonical instrument at the
same event instant) fails closed rather than picking arbitrarily. No eligible
prior observation means no materialization is written, not an error.
`dataset_version` is always `str(dataset_version_id)`; `knowledge_at =
max(current.normalized_at, prior.normalized_at, dataset.created_at)`; the
native `NUMERIC(38,18)` delta is quantized to `feature_materializations.value`'s
`NUMERIC(38,12)` scale before it enters the V2 content hash, reusing 3J.1a's
own quantization convention. Quality is always `VALIDATED` when a value is
produced; every fail-closed condition raises `OpenInterestFeatureError` or
(for a genuinely missing prior) silently produces no row -- `REJECTED` is
never persisted. This is the bounded 3J.1b scope only -- the crypto
mark/index/funding features (3J.1c) remain out of scope.

Module 3J.1c (Crypto Basis & Funding Feature Pack) completes 3J.1, adding the
three remaining approved `DERIVATIVES` feature definitions --
`crypto_mark_index_basis`, `crypto_realized_funding_annualized` and
`crypto_funding_forecast_error` -- through a new sibling calculator module,
`src/trade_platform/crypto_derivatives_features.py`
(`PostgresCryptoDerivativesFeatureCalculator`), again reusing the unmodified
`PostgresFeatureAuthority.materialize_subject()`. No new table, feature store,
dataset registry or convention authority is introduced, and no migration is
included. `crypto_mark_index_basis` requires an exact `event_at` match
between the `MARK_PRICE` and `INDEX_PRICE` observations (no tolerance
window), the exact same sealed dataset, the exact same price asset, and a
`MARK_AND_INDEX` instrument. `crypto_realized_funding_annualized` resolves
*exactly* the 3H.2 funding convention already bound to the observation at
ingestion -- never re-resolved "as of today" -- and declares
`annualization_basis=ACT_365_FIXED` as an explicit, immutable feature
parameter rather than an implicit assumption; it fails closed only when the
resolved interval is non-positive or not a whole number of seconds (a branch
`crypto_funding_conventions`' own `CHECK(interval_hours > 0)` makes
unreachable through Postgres for the non-positive half, proven instead by a
pure offline unit test against the extracted conversion function).
`crypto_funding_forecast_error` selects the latest eligible
`FUNDING_RATE_INDICATIVE` publication strictly before the target funding
instant, requires the identical `(convention_id, convention_version)` on both
sides, and can never become visible before the realized observation itself is
knowable. All three rank revisions `revision DESC, ingested_at DESC` per kind
and fail closed (raise) on ambiguous provider identity rather than choosing
arbitrarily; every final value is quantized to
`feature_materializations.value`'s `NUMERIC(38,12)` scale before it enters
the V2 content hash. With 3J.1c merged, all seven 3J.1 derivatives features
now exist: `futures_front_back_normalized_spread`,
`futures_annualized_calendar_spread_rate`, `futures_curve_curvature`,
`open_interest_change`, `crypto_mark_index_basis`,
`crypto_realized_funding_annualized` and `crypto_funding_forecast_error`.

Module 3J.2a (Subject-Aware Strategy Lab Feature Binding V2) introduces
`src/trade_platform/strategy_feature_binding_v2.py`: the generalized
research-input boundary between the 3J.0/3J.1 subject-aware Feature Authority
and the existing Strategy Lab research stack -- not a new Feature Authority,
strategy, signal, opportunity, order or risk authority. It reads only through
the `FeatureAuthorityReaderV2` protocol's `definition()` and
`latest_as_of_subject()`, which `PostgresFeatureAuthority` already satisfies
structurally with no adapter, and speaks only `FeatureMaterializationV2`
identified by canonical `subject_type` + `subject_id`; `trend_strategy_v2.py`
and `trend_research_v2.py` (`FeatureMaterialization` V1, `latest_as_of`) are
untouched, and V1/V2 evidence is never coerced either direction.
`ResearchFeatureRequirementV2` binds a feature_id/name/semantic_version to an
*expected* `FeatureSubjectType` but no concrete `subject_id`, keeping one
research hypothesis portable across every eligible instrument or series;
`ResearchFeatureBundleRequestV2` binds the concrete subject and dataset, and
`SubjectAwareResearchFeatureBundle.create()` produces a deterministic,
content-hashed, in-memory-only research artifact -- no new table, no
migration, no second copy of any financial value -- whose SHA-256 hash covers
a payload of `dataset_version_id`, `subject_type`, `subject_id`, `decision_at`,
`quality_policy`, and a feature list (sorted by `feature_id` for determinism)
of `{feature_id, name, semantic_version, materializations: [{materialization_id,
content_hash, quality_status}]}`. Exactly one `subject_type`/`subject_id` is
enforced structurally per bundle, so a mixed `INSTRUMENT`/`FUTURES_SERIES`
bundle, or one spanning two subjects, cannot be expressed. `VALIDATED_ONLY`
is the only quality policy in v1: a `DEGRADED` or `REJECTED` materialization
is excluded from the bundle outright, never substituted, forward-filled or
nearest-matched; `align_exact_event_feature_matrix` performs exact-timestamp
alignment only, and the feature series it aligns may remain
irregular/event-driven. This is a research-input boundary only -- no
derivatives trading strategy, alpha hypothesis, entry/exit rule, or
strategy/signal/opportunity/order/risk authority is introduced.

Module 3J.2b (Proposal: First Deterministic Crypto Perpetual Strategy
Research Architecture) is a **docs-only architecture proposal — owner
reviewed and approved (PR #116); not implemented, not started.** It
evaluates whether the 3J.1/3J.2a feature evidence is actually sufficient to
run a genuinely PIT-safe, deterministic research path — sealed data →
`FeatureMaterializationV2` → `SubjectAwareResearchFeatureBundle` → strategy
decision → strictly later tradable entry → position/accounting → exit →
returns → walk-forward/robustness/scorecard — for a first crypto `PERPETUAL`
strategy. See [MODULE_3J2B_PROPOSAL_CRYPTO_PERPETUAL_STRATEGY_RESEARCH.md](MODULE_3J2B_PROPOSAL_CRYPTO_PERPETUAL_STRATEGY_RESEARCH.md)
for the full, owner-revised evaluation: **pure basis mean reversion** —
`crypto_mark_index_basis` as the sole v1 signal feature (`open_interest_change`,
`crypto_realized_funding_annualized`, and `crypto_funding_forecast_error`
deferred to later preregistered extensions/ablation studies); **Architecture
1 only** — price-return-first accounting, funding cashflows excluded from
v1 in full (the existing backtest engines were inspected and confirmed to
model price P&L plus turnover/spread/slippage costs only, never funding),
with the funding sign-convention question explicitly deferred to a future,
separately-owner-reviewed Architecture 2 proposal, not a blocker here;
**dataset relationship Option A, decided** — one sealed dataset spanning
`MARK_PRICE`/`INDEX_PRICE`/`OHLCV` for the same instrument under one source
identity, read through a new dataset-bound tradable-bar research reader
(`TradableBarEvidenceReaderV2`); **fixture-only crypto perpetual OHLCV
activation authorized** for the implementation stage (no real venue/provider
call, no paid data); **a new, independent, research-only signed-exposure
abstraction approved** (`SignedResearchSignalObservationV2`/
`SignedResearchSignalSeriesV2`, `-cap <= exposure <= +cap`,
`0 < cap <= 1`); decisions are **feature-event-driven**, not bar-close-driven;
and a tightened bar-open-timestamp entry/exit contract with deterministic,
non-overlapping trade lifecycle semantics. No architecture item remains
REQUIRES REVIEW. No feature, strategy, migration, accounting primitive, or
API described in that document exists in the codebase, and no strategy,
signal, opportunity, order, or risk authority is granted by it; the
recommended two-stage implementation (3J.2b.1, then 3J.2b.2) has not been
opened as a separate PR.

Module 3J.2b.1 (Signed Research Exposure + Dataset-Bound Tradable Price
Evidence) implements exactly the four infrastructure capabilities the revised
3J.2b proposal (Sec 16) authorized ahead of any strategy logic -- no basis
threshold, no funding cashflow, no signal promotion, no paper order, no
broker, no risk-policy change; 3J.2b.2 has not started.
`src/trade_platform/signed_research_exposure_v2.py` introduces
`SignedResearchSignalObservationV2`/`SignedResearchSignalSeriesV2`, a
research-only `-cap <= exposure <= +cap` (`0 < cap <= 1`) signed-exposure
abstraction structurally independent of `trend_strategy_v2.py` -- Trend V2's
non-negative invariant is unchanged, and the new module grants no
`OrderSide`/leverage/margin/portfolio/risk/execution authority.
`src/trade_platform/tradable_bar_evidence_v2.py` introduces
`TradableBarEvidenceReaderV2`/`PostgresTradableBarEvidenceReaderV2`, a
read-only research boundary deriving OHLCV bars strictly through sealed
dataset membership (`historical_dataset_versions` ->
`historical_dataset_members` -> `historical_normalized_observations` ->
`historical_raw_observations`), never through Module 3F's
`PostgresHistoricalBarStore`; a bar is admitted only with an explicit
`BAR_TIMESTAMP_SEMANTICS_MARKER_V1` raw-payload marker (`bar_open_at=event_at`,
`bar_close_at=effective_at`) and fails closed on a missing/malformed marker,
an impossible bar-timestamp relationship, or ambiguous provider identity
surviving revision resolution -- never an arbitrary tie-break. v1 interval
support is bounded to `1m`. `first_eligible_bar_after()` proves the canonical
entry-bar primitive (`bar_open_at > decision_at`, never `>=`) without making
any trade decision, reserved for 3J.2b.2.
`src/trade_platform/tradable_research_evidence_v2.py` introduces
`SubjectAwareTradableResearchEvidenceV2`, an in-memory bridge pairing exactly
one `SubjectAwareResearchFeatureBundle` (3J.2a) with one
`AuthoritativeTradableBarSeriesV2` under exact UUID identity
(`dataset_version_id`, `subject_id`/`instrument_id`) -- `create()` re-invokes
each upstream artifact's own `validate()` before pairing and before hashing,
so a directly-constructed malformed bundle or series cannot be composed
merely because its identity strings match; its content hash commits to both
`feature_bundle.content_hash` and canonical tradable-bar provenance
(`dataset_content_hash`, `source_id`, `raw_payload_sha256`,
`normalized_observation_id`, `raw_observation_id`, `bar_open_at`,
`bar_close_at`, `revision`) per bar, never a raw OHLCV value. No
`FUTURES_SERIES` subject, no cross-dataset evidence, no durable table.
`src/trade_platform/signed_price_return_v2.py` introduces
`compute_signed_open_to_open_return()`, a funding-free `gross = exposure *
(exit_open/entry_open - 1)`, `net = gross - entry_cost - exit_cost`
decomposition over two `AuthoritativeTradableBarV2` bars from the same
instrument/dataset, reusing the existing `CostModel`; it never calls
`paper_execution.apply_funding()` and is never passed into
`run_vectorized_backtest()`'s close-to-close contract. Fixture-only crypto
`PERPETUAL` OHLCV is exercised end-to-end through the existing
`PostgresHistoricalMarketDataPipeline`: `ObservationKind.OHLCV` was already
`CRYPTO`-scope-eligible before this change, so only a fixture source's
declared `authorized_observation_kinds` needed widening to `{OHLCV,
MARK_PRICE, INDEX_PRICE}`; one such source seals into one
`HistoricalDatasetVersion`, with `crypto_mark_index_basis` materializing off
that exact same dataset UUID. No real venue/provider call, no Databento
change, no migration, no new durable table -- confirmed by inspection that
`seal_dataset()` still enforces only `source_id`/`normalization_version`
identity, no instrument/kind homogeneity.

Exact merged-main run `34501560545` (verify) / `34501560499` (CodeQL)
verifies Module 3J.2b.1 on commit `7750e1f526d9ec91c16d6534813cacba31472590`
-- the two-parent merge commit GitHub created for PR #118, merging branch
head `e7438caa4426b930a02d25996093e1ee6954d900` into prior main
`a24569d166a642fa8c420b0904fe3448aac00318` (itself the two-parent merge
commit for PR #117, merging branch head
`09acbde662332ebb705c0e04a0226b144b0d4269` into
`b1b8ad9ad284f693716777c9146f865894e16780`) -- not a fast-forward: no
migration (schema unchanged since `20260909_0047`), all **1067 tests without
skips** (999 carried forward + 68 new: 26 pure-unit in
`tests/test_signed_research_exposure_v2.py`, 18 pure-unit in
`tests/test_signed_price_return_v2.py`, 13 pure-unit in
`tests/test_tradable_research_evidence_v2.py` (8 from PR #117, then 5 more
from PR #118's hardening), and 11 PostgreSQL-backed in
`tests/test_tradable_bar_evidence_v2_postgres.py`), all **159
restore-critical tables** reconciled after a fresh `pg_restore` (unchanged --
zero new tables), the **117/117** mypy ratchet, the zero-error mypy slice now
including `signed_research_exposure_v2.py`, `tradable_bar_evidence_v2.py`,
`tradable_research_evidence_v2.py` and `signed_price_return_v2.py` (66 files
total), and every configured security, supply-chain, container, attestation,
frontend, smoke and browser gate. Per owner review, PR #118 hardened
`SubjectAwareTradableResearchEvidenceV2.create()` to invoke
`feature_bundle.validate()`/`bar_series.validate()` before pairing and
hashing, and strengthened its content hash to commit to canonical
tradable-bar provenance hashes (not only observation IDs and timing)
alongside `feature_bundle.content_hash`. This verifies the engineering
authority only -- every OHLCV bar, mark price, index price and provider
identifier remains fixture data, no exchange or crypto venue was contacted,
and it grants no strategy, signal, opportunity, order or risk authority, and
no alpha/performance claim.

SEC-02 (Python Bookworm Base Image Security Refresh) is a container-image
supply-chain security fix, not a numbered research module. It pins
`libpcre2-8-0` in `Dockerfile` to the Debian `bookworm-security`-patched
version `10.42-1+deb12u1`, remediating Trivy-flagged `CVE-2026-86145` and
`CVE-2026-89161` (both HIGH) surfaced by PR #120's own `verify` run
`34703275221` before this fix existed. Inspection confirmed the current
upstream `python:3.12.14-slim-bookworm` official image (pulled fresh,
`linux/amd64`, digest `sha256:782412e85d0f0984994c290652577d4018aff08145c85b262bb63dc0c7522254`)
still ships the unpatched `10.42-1` -- Debian's own `bookworm-security` repo
already carries the fix, but Docker Hub has not yet rebuilt the image with
it -- so the preferred remediation (bump only the pinned base-image digest)
was not available. Per owner direction, the exact patched package version is
pinned via one explicit `apt-get install` layer immediately after `FROM`
(never a broad `apt-get upgrade`), leaving the base image digest itself as
the sole reproducibility anchor and failing the build closed if that exact
patched version ever disappears from the security repo. Python `3.12.14`,
Bookworm, non-root UID/GID `10001`, the runtime dependency lock, existing
hardening, healthcheck and runtime composition root are all unchanged.

Exact merged-main run `34708561476` (verify) / `34708561383` (CodeQL)
verifies SEC-02 on commit `3de3633603a2ee2803ac41fb51a8896ac5f769e4` (the
merge commit for PR #121, merging branch head
`51618ad...` into prior main
`02bf0a780936e15b8ad1be436d085b2e28c6424f`): `Dockerfile`-only diff, no
migration, no test-count change, the **117/117** mypy ratchet unaffected,
and every configured security, supply-chain, container, attestation,
frontend, smoke and browser gate -- including the "Scan research API image
and generate its SBOM" step (Trivy `0.73.0`, `--severity HIGH,CRITICAL
--ignore-unfixed`), which had failed pre-fix and now reports zero
vulnerabilities.

Module 3J.2b.2a (Pure Basis Mean-Reversion Strategy Core + Deterministic
Trade Ledger) implements Hypothesis A -- pure basis mean reversion -- the
first tradable crypto-perpetual strategy, built entirely on 3J.2b.1's
infrastructure and still strictly `RESEARCH_ONLY`.
`src/trade_platform/crypto_basis_mean_reversion_v1.py` introduces
`CryptoBasisMeanReversionDefinitionV1` (canonical name
`crypto_basis_mean_reversion`, semantic version `1.0.0`, exactly three
tunable parameters -- `basis_entry_threshold`, `holding_horizon_bars`,
`maximum_absolute_exposure` -- with content-hashed identity; no fourth
parameter, no optimization). Decisions are feature-event-driven over the
sole required `crypto_mark_index_basis` v`1.0.0` materialization series:
`decision_at = max(event_at, effective_at, knowledge_at, computed_at)` per
materialization, structurally bounded by
`SubjectAwareResearchFeatureBundle.validate()`'s own PIT gate; a bundle
carrying any additional feature (`open_interest_change`, funding, or
otherwise) fails the run closed rather than being silently ignored. Direction
is a symmetric, non-fuzzy threshold rule (`basis > +threshold` -> SHORT,
`basis < -threshold` -> LONG, otherwise FLAT; exact equality at either
threshold is FLAT). Entry is
`bar_series.first_eligible_bar_after(decision_at).open` (strictly after,
never same-event/MARK/INDEX/basis price); exit is the exact bar at
`entry.bar_open_at + holding_horizon_bars * 1m`, or
`EXCLUDED_MISSING_EXIT` -- never a nearest-bar substitute or synthetic price.
Lifecycle is strictly non-overlapping: a candidate is `IGNORED_ACTIVE_TRADE`
unless `decision_at` is strictly after the previous executed trade's exit
time -- no pyramiding, no scale-in/out. Return accounting reuses
`compute_signed_open_to_open_return()` and `CostModel` unmodified; funding is
excluded in full (Architecture 1) -- the module never imports
`paper_execution` or calls `apply_funding()`. Every decision carries a
deterministic evidence-content hash (strategy-definition hash + composite
evidence hash + materialization id/hash + basis value + decision time +
exposure) fed into a reused `SignedResearchSignalObservationV2`; the run's
own content hash additionally commits to the dataset UUID, instrument,
`CostModel` values, `cost_model_version`, and every decision outcome/trade,
so identical inputs always replay to the same hash and any change to feature
content, any parameter, the cost model, or its version changes it.
`BasisMeanReversionResearchRunV1` exposes only raw `executed_trade_count` /
`flat_decision_count` / `ignored_count` / `excluded_count` / ordered
`trade_returns` -- no Sharpe, Sortino, Calmar, PBO, DSR, capacity or
paper-eligibility claim; those are reserved for the separately-reviewed
3J.2b.2b validation-orchestration module. In-memory, content-hashed evidence
only -- no persistence, no new table.

Exact merged-main run `34709515305` (verify) / `34709515325` (CodeQL)
verifies Module 3J.2b.2a on commit
`94bddf258baff3a024afc91bb3ee8475cc944fdd` (the merge commit for PR #120,
merging branch head `b37f917...` -- the module's implementation commit,
rebased onto SEC-02's patched main after PR #120's original `verify` run
first surfaced the container CVE -- into prior main
`3de3633603a2ee2803ac41fb51a8896ac5f769e4`): no migration (schema unchanged
since `20260909_0047`), all **1116 tests without skips** (1067 carried
forward + 49 new, entirely pure in-memory unit tests in
`tests/test_crypto_basis_mean_reversion_v1.py` -- no PostgreSQL fixture
needed since every input authority this module consumes is already an
in-memory dataclass), all **159 restore-critical tables** reconciled after a
fresh `pg_restore` (unchanged -- zero new tables), the **117/117** mypy
ratchet, the zero-error mypy slice now including
`crypto_basis_mean_reversion_v1.py` (67 files total), and every configured
security, supply-chain, container, attestation, frontend, smoke and browser
gate -- including the container-vulnerability-scan step, green under SEC-02's
fix. This verifies the strategy-core engineering authority only -- every
mark price, index price and OHLCV bar consumed remains fixture data (no real
crypto venue or provider was contacted), and it grants no signal,
opportunity, paper, shadow or live-trading authority, and no
alpha/performance claim; 3J.2b.2b (professional OOS/robustness validation
orchestration) has not been started.

Module 3J.2b.2b (Proposal: Professional Validation Semantics for OPEN→OPEN
Basis Research) is a **docs-only architecture proposal — owner reviewed
(PR #123); not implemented, not started.** See
[MODULE_3J2B2B_PROPOSAL_OPEN_TO_OPEN_PROFESSIONAL_VALIDATION.md](archive/MODULE_3J2B2B_PROPOSAL_OPEN_TO_OPEN_PROFESSIONAL_VALIDATION.md)
for the full audit of every existing validation primitive
(`run_purged_walk_forward`, `evaluate_capacity`,
`evaluate_slippage_sensitivity`, `evaluate_latency_sensitivity`,
`evaluate_bootstrap`, `evaluate_monte_carlo_trade_sequence`,
`evaluate_stress`, `evaluate_parameter_stability`,
`evaluate_multiple_testing`, `performance_metrics`, `tail_risk_metrics`,
`complexity_components`, `StrategyScorecardV2`, `build_validation_package`,
and the existing golden/vector reconciliation machinery) against
3J.2b.2a's OPEN→OPEN, non-overlapping, event-driven trade-ledger semantics;
the revised, owner-approved dual canonical-trade-return /
`REALIZED_EXIT_DAILY_RETURN_SERIES_V1` return-series architecture, including
a corrected non-annualized `trade_return_metrics_v1` helper for trade-level
scorecard fields; a new timestamp-aware `OpenToOpenWalkForwardProtocolV1`
fold authority (not the existing integer-only `purged_walk_forward_splits`)
with owner-approved `purge_bars`/`embargo_bars = holding_horizon_bars` and a
mechanically-derived final-20%-of-UTC-time untouched holdout; capacity
reclassified to explicit `BLOCKED`
(`MISSING_AUTHORIZED_VOLUME_UNIT_SEMANTICS`, not implemented as an adapter,
pending an authorized OHLCV volume-unit authority); a deterministic circular
time-shift as the primary synthetic no-edge null (ordinary permutation
demoted to a secondary diagnostic); a new `ResearchTrialLedgerV1` for
historical trial accounting; the finding that the existing
`backtest_overfitting_probability` and `deflated_sharpe_probability` fields
are not canonical PBO/DSR and must not be relabeled as such, with canonical
CSCV PBO now authorized for implementation (concrete `cscv_blocks=8`
eligibility gates) and canonical DSR pinned to the daily return series; and
the owner-approved 3J.2b.2b.1 (adapters + statistical evidence) /
3J.2b.2b.2 (orchestration + scorecard + validation package) implementation
split. No code, migration, parameter, or strategy change is introduced by
this proposal; the scorecard status for this module remains `BLOCKED`,
unconditionally, regardless of any apparent synthetic performance. Every
architecture item previously marked `REQUIRES REVIEW` has been resolved by
explicit owner decision; one new capacity/liquidity volume-unit
data-authority gap surfaced during review remains recorded (not resolved) in
the proposal's §24. No implementation is authorized by this revision.

Exact merged-main run `34444477527` (verify) / `34444477591` (CodeQL)
verifies Module 3J.2a on commit `31d38d18beb923ac1949120354a3dc17a83e5e06`
(the two-parent merge commit GitHub created for PR #114, merging branch head
`4432cc69d5b16db582acb7d2dc0f0fab1c67083b` into prior main
`44179c23c9c8f60cad5ab9fa73bce22a45b0ed0d` -- not a fast-forward): no
migration (schema unchanged since `20260909_0047`), all **999 tests without
skips** (964 carried forward + 35 new: 34 pure-unit in
`tests/test_strategy_feature_binding_v2.py` and 1 PostgreSQL-backed in
`tests/test_strategy_feature_binding_v2_postgres.py`), all **159
restore-critical tables** reconciled after a fresh `pg_restore` (unchanged --
zero new tables), the **117/117** mypy ratchet, the zero-error mypy slice now
including `strategy_feature_binding_v2.py`, and every configured security,
supply-chain, container, attestation, frontend, smoke and browser gate. This
verifies the engineering authority only -- every value remains fixture data,
no exchange or data provider was contacted, and it grants no strategy,
signal, opportunity, order or risk authority, and no alpha/performance claim.

Exact merged-main run `34440098376` (verify) / `34440098355` (CodeQL) verifies
Module 3J.1c on commit `f2ae9931a5373e4cccab0b0034aeac9627d2cb71`: no
migration (schema unchanged since `20260909_0047`), all **964 tests without
skips** (944 carried forward + 20 new), all **159 restore-critical tables**
reconciled after a fresh `pg_restore` (unchanged -- zero new tables), the
**117/117** mypy ratchet, the zero-error mypy slice now including
`crypto_derivatives_features.py`, and every configured security,
supply-chain, container, attestation, frontend, smoke and browser gate. This
verifies the engineering authority only -- every mark price, index price,
funding rate, provider identifier and timestamp remains fixture data, no
exchange or crypto venue was contacted, and it grants no strategy, signal,
opportunity, order or risk authority, and no alpha/performance claim.

Exact merged-main run `34372983945` (verify) / `34372983807` (CodeQL) verifies
Module 3J.1b on commit `227d429d419e0a31de86138c804fdc0556ec0df4`: no
migration (schema unchanged since `20260909_0047`), all **944 tests without
skips** (934 carried forward + 10 new), all **159 restore-critical tables**
reconciled after a fresh `pg_restore` (unchanged -- zero new tables), the
**117/117** mypy ratchet, the zero-error mypy slice now including
`open_interest_features.py`, and every configured security, supply-chain,
container, attestation, frontend, smoke and browser gate. This verifies the
engineering authority only -- every open-interest figure, provider identifier
and timestamp remains fixture data, no exchange or crypto venue was
contacted, and it grants no strategy, signal, opportunity, order or risk
authority, and no alpha/performance claim.

Exact merged-main run `34364590663` (verify) / `34364590696` (CodeQL) verifies
Module 3J.1a on commit `321738df710876bfc0d87b5b94fdcf446dddb99e`: migration
head `20260909_0047` applied, all **934 tests without skips** (917 carried
forward + 17 new), all **159 restore-critical tables** reconciled after a
fresh `pg_restore` (unchanged from 3J.0 -- zero new tables), the **117/117**
mypy ratchet, the zero-error mypy slice now including
`derivatives_features.py`, and every configured security, supply-chain,
container, attestation, frontend, smoke and browser gate. This verifies the
engineering authority only -- every value remains fixture data, no exchange or
data provider was contacted, and it grants no strategy, signal, opportunity,
order or risk authority, and no alpha/performance claim.

Exact merged-main run `34249496551` verifies Module 3J.0 on commit
`73c44e909f2bea63cdd2580b61f86f80d3d4422f`: migration head `20260908_0046`
applied, all **917 tests without skips**, all **159 restore-critical tables**
reconciled after a fresh `pg_restore`, the **117/117** mypy ratchet, CodeQL run
`34249496851`, and every configured security, supply-chain, container,
attestation, frontend, smoke and browser gate. (The first attempt at this run
failed only on the final, non-functional `actions/upload-artifact` retention
step with a transient GitHub Actions blob-storage `403 Forbidden`; every
functional/security/quality gate had already passed, and `gh run rerun
--failed` reproduced a clean, fully green run at the same commit.) This
verifies the engineering authority only — every value remains fixture data, no
exchange or data provider was contacted, and it grants no strategy, signal,
opportunity, order or risk authority.

Exact merged-main run `34109237857` verifies Module 3H.1 on commit
`b50cceee694757b886bf86478f64fc131ea3e9a6`: migration head `20260907_0041`
applied, all **779 tests without skips**, all **148 restore-critical tables**
reconciled after a fresh `pg_restore`, the **117/117** mypy ratchet, the
zero-error mypy slice now including `futures_contracts.py`, and every
configured security, supply-chain, container, attestation, frontend, smoke and
browser gate. This verifies the engineering authority only — it is not
exchange-verified reference data and grants no data or trading authority.

## 2026-08-19 Cycle 209 roadmap synchronization

Every RQ-001–RQ-030 row was re-audited against both source specifications and
merged through `main` at `51f0aa8`. The latest exact-mainline evidence is
GitHub Actions run `32278879487`: all 351 Python tests ran without skips, migration head
`20260816_0021` restored and reconciled all 91 tables, and every configured
Python, PostgreSQL, security, dependency, SBOM, secret, frontend, build, smoke
and ten-scenario browser gate passed. No fixture has been relabelled as real
market evidence, no external authorization is inferred, and live trading
remains disabled. The detailed Cycle 209 audit and ordered closure queue follow
the summary matrix. Local Cycle 209 verification also discovered all 351 tests
and passed 318; the 33 PostgreSQL-dependent skips reflect the absent disposable
local DSN and are not substituted for the no-skip hosted evidence.

| ID | PDF source / requirement | Status | Relevant implementation and tests | Executed evidence / unresolved gap / next action |
|---|---|---|---|---|
| RQ-001 | Platform §§1–3: separated active trading and investment systems; capital preservation, auditability, paper-only live gate | PARTIAL | `domain.py`, `config.py`, `risk.py`, `investments.py`, `postgres_runtime.py`; `test_config.py`, `test_risk.py`, `test_investments.py`, `test_postgres_runtime.py` | P0's paper-only, fail-closed execution/risk/audit boundary is VERIFIED by the fifteen-invariant audit and no-skip PostgreSQL CI. Active trading and investment records remain separated, but multi-account capital policies, complete investment approvals and production identity controls are incomplete. Live trading remains disabled. |
| RQ-002 | Platform §4: modular event-driven architecture, FastAPI schemas, storage, queues/workflows, Docker/IaC/CI | PARTIAL | `persistence.py`, `postgres_schema.py`, `migrations/`, `Dockerfile`, `.github/workflows/verify.yml` | Cycles 219–221 verify a hardened local-research image, retained CVE/SBOM evidence and a checksum-bound archive with Sigstore-signed SLSA/CycloneDX attestations. PostgreSQL schema/backfill/restore gates remain verified. The image is not the PostgreSQL deployment: queue/cache/actual object storage, registry-native OCI signing/publication, IaC, orchestration and production deployment remain incomplete. |
| RQ-003 | Platform §5.1: complete instrument master, calendars, identifiers, delistings, actions, mappings | PARTIAL | `professional_instruments.py`, migration `0008`, `test_professional_instruments.py` | Cycle 10's provider-neutral PostgreSQL instrument/calendar authority is VERIFIED in CI: time-bounded identifiers and symbol history, lifecycle/delisting, US/DST/holiday/early-close, FX 24x5 and crypto 24x7 conventions survive restart. It is not an authorized exchange feed. Module 3H.1 extends it with sibling futures tables (migration `20260907_0041`, `futures_contracts.py`): series/root identity, database-enforced `tick_value = tick_size × contract_multiplier`, settlement semantics, full contract date lifecycle, two-clock exchange margin and content-hashed versioned continuous-series roll policies with immutable non-overlapping members. All futures data is fixture data; no exchange was contacted. Module 3H.2 adds crypto SPOT/PERPETUAL/DATED_FUTURE semantics (migration `20260907_0042`, `crypto_instruments.py`): venue-scoped identity, base/quote/settlement asset separation, linear/inverse/quanto coherence, two-clock funding conventions and venue trading rules, with margin/leverage deferred to the account-risk layer; the funding/mark/index/OI observations it deferred to NEXT-03 arrived in Module 3I.2, which reads this authority rather than restating it. All crypto data is fixture data; no exchange was contacted. Base-currency/contract-size catalogue, broader exchanges, BIST, crypto options, open-interest-driven rolls, continuous price adjustment and corporate-action provider linkage remain incomplete. |
| RQ-004 | Platform §§5.2, 6–8: multi-asset historical/streaming market data, provider architecture, quality, provenance | PARTIAL | `historical_market_data.py`, `data_providers.py`, `data_health.py`, migrations `0009`–`0010`; `test_historical_market_data.py`, `test_data_health.py` | Cycles 11–12 VERIFIED the provider-neutral PostgreSQL raw-capture, authorization, normalization, corporate-action provenance, sealed-dataset/PIT-query and mandatory Data Health gate. Fixture transport, capability/retry/rate-limit/pagination/fallback contracts remain tested. Module 3I.1 extends the same pipeline with futures settlement-price and open-interest observation kinds (migration `20260907_0043`, `futures_market_observations.py`): typed canonical payload tables as the single normalized authority, per-observation-kind source capability authorization enforced by a composite foreign key, explicit open-interest units that are never converted, settlement kept distinct from close/last trade, resolution restricted to real 3H.1 contracts, and Data Health gaining observation-kind and source identity dimensions. Module 3I.2 adds the crypto families to the same pipeline (migration `20260907_0044`, `crypto_market_observations.py`, `market_observation_payloads.py`): a `CRYPTO` source scope, realized and venue-published indicative funding as two non-substitutable kinds validated against the 3H.2 funding convention visible at both clocks, mark and index prices bound to the contract's own `ReferencePriceRequirement`, and crypto open interest under one cross-asset open-interest authority whose physical table was generalized while its canonical serialization identity stayed frozen so no already-sealed dataset changed identity. Authorized real ingestion, streaming, quote/trade/book data, internally forecast funding, term structure and a licensed multi-provider activation remain EXTERNAL_BLOCKED or unstarted; fixture data is not real-market proof. |
| RQ-005 | Platform §5.3: point-in-time fundamental service | PARTIAL | `pit_fundamentals.py`, migration `0011`, `fundamentals.py`, `investments.py`; `test_pit_fundamentals.py`, `test_fundamentals.py`, `test_investments.py` | Cycle 14 VERIFIED the provider-neutral PostgreSQL filing/fact authority: filing/effective/ingestion timestamps, as-reported and standardized values, revision history, PIT visibility, formula provenance and restart/restore coverage. Actual SEC retrieval is EXTERNAL_BLOCKED pending operator-approved terms and identifying configuration; no real filing has been claimed. Estimates, guidance, insider/ownership catalogues and wider feature integration remain incomplete. |
| RQ-006 | Platform §5.4: versioned macro service with release/revision timing | PARTIAL | `pit_macro.py`, migration `0012`, `macro_data.py`; `test_pit_macro.py`, `test_macro_data.py` | Cycle 15 VERIFIED the provider-neutral PostgreSQL macro catalogue and immutable release/revision/ingestion semantics, including policy rate, CPI, employment, GDP, curve and liquidity-credit series. Authoritative FRED/ECB or other source activation and licensed expectations remain EXTERNAL_BLOCKED; fixture observations are not real macro evidence. Macro feature integration remains incomplete. |
| RQ-007 | Platform §5.5: news/events intelligence | PARTIAL | `market_intelligence.py`, `news_event_intelligence.py`, migration `0020`; news/event tests | Exact-merge run `31923127659` verifies a PostgreSQL-native, correction-aware, rights-gated research evidence authority with deterministic dedupe/clustering, professional-instrument links, event taxonomy, credibility/uncertainty, point-in-time replacement and confidence withdrawal. No provider is activated. |
| RQ-008 | Platform §5.6: lawful social/narrative intelligence | PARTIAL | `social_narrative_intelligence.py`, migration `0022`; focused unit/PostgreSQL tests | Cycle 210 verifies a provider-neutral, rights/privacy-gated, immutable PIT evidence core in run `32280796788`. It separates all six required discussion classes and calculates volume/acceleration, unique-author growth, bot/spam/coordination/pump/crowding risk, sentiment/change/disagreement/emotion, narrative clustering/emergence/persistence, influencer/language/geography distributions and price divergence. Evidence is synthetic, research-only, cannot be a standalone trade trigger and has no automatic/signal/order authority. No provider is activated; real corpus/classifier evaluation and feature/UI integration remain incomplete. |
| RQ-009 | Platform §5.7: versioned feature registry and feature families | PARTIAL | `feature_authority.py`, `feature_platform.py`, `research.py`; `test_feature_authority*.py`, `test_feature_platform.py`, `test_research.py` | Cycle 200 verifies PostgreSQL versioned definitions and immutable PIT materializations with dataset isolation, source manifests and content hashes. Transparent fixture-only baselines now include returns, trend, momentum, volatility and liquidity. Fundamental/macro definitions are declared but never fabricated without authorized PIT inputs; breadth, derivatives, sentiment and cross-asset families remain absent. |
| RQ-010 | Platform §9: strategy framework and representative strategy families | PARTIAL | `research.py`, `strategy_validation.py`; `test_research.py`, `test_strategy_validation.py` | Four simplistic long-only signal generators have deterministic tests. Append-only run cards now require hypothesis, datasets/features, universe, entry/exit/sizing/risk/cost/capacity policies, regimes, parameters, failure conditions and limitations. Representative factor/macro/RV/event/sentiment strategies, actual OOS evidence and promotion rules remain absent. |
| RQ-011 | Platform §§10,15: probabilistic regimes, ensembles, portfolio construction | PARTIAL | `regimes.py`, `regime_engine_v2.py`, `portfolio_construction_v2.py`, `portfolio_risk.py`, migrations `0018`–`0019`; regime/portfolio tests | Cycle 204 exact-merge run `31921534291` verifies the multidimensional regime authority. Cycle 205 exact-merge run `31922415005` verifies version-bound signal-to-sleeve normalization, risk budgets, covariance uncertainty/correlation-convergence stress, marginal/component risk, capacity/liquidity/drawdown/decay/regime reductions, aggregate hidden-leverage constraints and an independent portfolio-risk recheck. Output is review-only with no execution authority. HMM/change-point/clustering/Bayesian/tree and calibrated provider-backed covariance models remain unavailable. |
| RQ-012 | Platform §11: vectorized research and realistic validation | PARTIAL | `research.py`, `research_validation.py`, `quant_validation.py`, `trend_research_v2.py`, `strategy_promotion.py`; Trend/research/quant/promotion tests | Cycle 202 adds one feature-authority-bound Trend orchestration over the existing next-period vector engine, independent accounting, purged/embargoed walk-forward, realistic event engine, quant suite, Scorecard V2 and immutable package. Deterministic run identity binds strategy/dataset/feature materialization/cost/signal/execution evidence; missing or future features and blocked Data Health fail closed. The fixture is synthetic and review-only; no external market/order-book or provider-backed validation exists. |
| RQ-013 | Platform §§11.1–11.2: high-fidelity event simulation | PARTIAL | `event_backtest.py`, `cross_engine.py`, `trend_research_v2.py`, `paper_execution.py`, `corporate_actions.py`; event/cross-engine/Trend tests | Cycle 202 sends the exact immutable bounded Trend exposure series through synthetic spread, fee, latency, participation, impact and partial/unfilled behavior. Golden evidence binds the strategy, sealed dataset, feature versions and scenario and retains raw, explained and unexplained divergence. Funding/borrow/margin remain separate; no futures/FX/tax/queue or empirical multi-price evidence exists. |
| RQ-014 | Upstream §36.10: independent cross-engine validation | PARTIAL | `cross_engine.py`, `research.py`, `trend_research_v2.py`; cross-engine/research/Trend tests | The Cycle 202 run compares costed vector final equity and turnover with the genuinely separate iterative bar-accounting path, then reconciles the same signals through the event engine. Unexplained material event divergence produces `BLOCKED`; it is not hidden by tolerance expansion. Position-path detail remains limited and evidence is synthetic. |
| RQ-015 | Platform §12: strategy quality scorecard | PARTIAL | `strategy_scorecard.py`, `strategy_scorecard_v2.py`, `trend_research_v2.py`, migration `0015`; scorecard/Trend tests | Cycle 202 populates performance, robustness, execution, risk and data-quality evidence from the same immutable run. Real capacity, real slippage/impact, regime performance and live consistency stay `UNAVAILABLE`; synthetic capacity remains `ASSUMED`. The scorecard and exact package binding can reach only `REVIEW_REQUIRED` and grant no activation. |
| RQ-016 | Platform §13: ML baselines, model registry, explainability, drift | PARTIAL | `model_registry.py`, `model_evaluation.py`, `model_monitoring_evidence.py`, `model_historical_analogues.py`, `pretrade_context.py`, migrations `0030`, `0033`, `0036`; model registry/evaluation/monitoring/analogue/context tests | Cycle 224 provides chronological predecessor-relative holdout evaluation; Cycle 227 adds exact-evaluation-bound supplied sensitivity and eight-dimension degradation evidence. Cycle 230 adds exact evaluation/target/candidate-bound point-in-time historical-analogue ranking with diversity and divergence gates. All outcomes are non-authoritative and model-invocation/prediction/action authority is `NONE`. No trained baseline, actual perturbation/invocation, permutation/SHAP, causal explanation, production score calculation, serving or automatic submission/approval path exists. |
| RQ-017 | Platform §§13.7,21: auditable AI research agents and natural-language interface | PARTIAL | `agent_research.py`, `research_retrieval.py`, `agent_answer_evaluation.py`, `scheduled_agent_workflows.py`, `api.py`, migrations `0031`–`0032`, `0035`; agent/retrieval/evaluation/governance/API tests | Cycles 225–226 provide exact point-in-time retrieval and answer evaluation; Cycle 229 adds exact job/retrieval/answer-bound scheduled-workflow governance with purpose/role, cadence, token and estimated-cost limits. Outcomes remain blocked or human-review-only, with scheduler/tool/model/action authority `NONE`. No live model call, semantic/vector service, external ingestion, deployed scheduler, rich NL UX or external-model truthfulness/safety acceptance exists. |
| RQ-018 | Platform §14: complete signal engine and validation chain | PARTIAL | `signal_engine.py`, `postgres_decision_authorities.py`, `pretrade_assessment.py`, migration `0023`; signal/pre-trade/PostgreSQL tests | Cycle 211 adds mandatory reason/evidence metadata, monotonic immutable PostgreSQL lifecycle events, bounded idempotent expiry processing and PIT status/timeline reads to the rich nine-stage signal contract. Only a current, unexpired `VALIDATED` proposal can adapt to risk; the Signal Explorer is read-only. No continuously deployed expiry worker or real data/strategy/regime/liquidity/portfolio/risk/broker/execution/user-policy integration exists, and signals cannot construct orders. |
| RQ-019 | Platform §16: independent deterministic risk engine, limits, stress, kill switches | PARTIAL | `risk.py`, `operational_alerts.py`, `execution_evidence.py`, `quotes.py`, `portfolio_evidence.py`, `pretrade_context.py`, `pretrade_assessment.py`, `portfolio_context.py`, `portfolio_risk.py`, migration `0025`; risk/pre-trade/policy/runtime/PostgreSQL tests | Cycle 213 PR-head run `32288130114` verifies policy-bound stop/gap controls plus atomic PostgreSQL risk-violation alerts, immutable transitions, no reservation on portfolio rejection, concurrent idempotency and rollback on injected alert failure. No calibrated empirical gap/factor/correlation models, live sources, fully atomic snapshot/reconciliation read, cancellation behavior, broad alert producers or external delivery exist. |
| RQ-020 | Platform §§17–18: OMS/EMS, paper broker, lifecycle, idempotency, reconciliation, execution quality | PARTIAL | `paper_execution.py`, `paper_oms.py`, `paper_broker.py`, `broker_adapter.py`, `broker_sync.py`, `pretrade_assessment.py`, `shadow_mode.py`, `execution_quality.py`, migration `0026`, APIs/UI and related tests | The durable PostgreSQL paper OMS retains immutable order/fill/reconciliation and broker-event evidence. Cycle 214 adds policy/hash-bound terminal execution-quality observations, directional arrival/decision slippage, VWAP, fill ratio, realized filled-quantity shortfall, latency, immutable simulated shadow rehearsals and atomic local breach/divergence alerts. Run `32290318303` verifies restart, idempotency, tamper rejection, alert rollback and restore. Every new record is constrained to `SIMULATED_PAPER_REFERENCE`; no real sandbox transport, venue-ack latency, full implementation shortfall, operational Stage 3 shadow campaign or activation evidence exists. Credentials remain needed only at the separately approved sandbox boundary. |
| RQ-021 | Platform §19: investment intelligence, valuation, themes, thesis drift | PARTIAL | `investments.py`, `investment_engine_v2.py`, `pit_fundamentals.py`, `pit_macro.py`, migration `0017`, investment tests and existing provider/dashboard paths | Cycle 203 extends the existing PostgreSQL thesis/evidence authority with immutable complete thesis contracts, PIT and Data Health bindings, deterministic company-quality, transparent finite-DCF valuation, catalyst/risk/invalidation and thesis-drift evidence. Versioned policies accept only investment accounts; bounded rebalance candidates are review-only and have a database-enforced false execution-authority flag. Mainline CI run `31920718692` on merge `bd38d35` proves unavailable/future/blocked inputs fail closed, deterministic PostgreSQL replay/restart/immutability, policy limits, no order/signal creation and 54-table restore. All evidence remains fixture-only and is not a recommendation. Existing SQLite/provider/theme/dashboard capabilities remain as previously described; authorized live provider deployment and richer multi-source analysis remain incomplete. |
| RQ-022 | Platform §20: operator dashboard and all listed workflows | PARTIAL | `operator_dashboard.py`, protected routes in `api.py`, `web/app/page.tsx`, `web/app/operator-contracts.ts`, GET-only authority proxy and Playwright/Axe; API/PostgreSQL tests | Cycle 217 PR-head run `32295559967` verifies the expanded twelve-scenario protected PostgreSQL browser matrix and zero Axe WCAG A/AA violations. Risk/Model/Execution workspaces, charts, production RBAC/MFA and manual assistive-technology acceptance remain incomplete. |
| RQ-023 | Platform §22: normalized auditable database domain model | PARTIAL | `postgres_schema.py`, migrations `0001`–`0036`, research/risk/operations/security/model/retrieval/evaluation/monitoring/explanation/reporting/cost/agent-governance authorities; PostgreSQL integration/restore tests | Cycle 230 run `33337482205` verifies five exact-hash-bound immutable historical-analogue tables and all 143 restored tables. Legacy research SQLite, actual object storage/queues and production deployment remain incomplete. |
| RQ-024 | Platform §23: security | PARTIAL | `security.py`, `external_identity.py`, `config.py`, `audit.py`, migration `0029`, request-nonce dashboard proxy/CSP, `.github/workflows/verify.yml`; API/config/identity/role/browser tests | Cycle 222 run `32547343608` verifies the provider-independent external verified-session boundary and durable allow/deny evidence. Cycle 223 run `32548653129` removes dashboard `unsafe-inline`, binds rendered scripts to a rotating per-request CSP nonce and covers rejected responses. The local default remains one static token, and no IdP/JWT verifier is activated. Managed OIDC/RBAC/session lifecycle/CSRF, secret manager/KMS, SSRF hardening, encrypted off-site backups, penetration evidence and incident operations remain incomplete. Never place secrets in frontend or source. |
| RQ-025 | Platform §§24–25: observability, backup/recovery and failure injection | PARTIAL | `observability.py`, `observability_sre_v2.py`, `operational_alerts.py`, `operational_jobs.py`, `governance_reporting.py`, `scheduled_agent_workflows.py`, `retention_evidence.py`, recovery modules, migrations `0021`, `0025`–`0028`, `0034`–`0035`; related tests and restore drill | Cycles 228–229 bind supplied report and scheduled-agent review evidence to exact successful job runs. No deployed scheduler, external delivery, actual object store, approved production SLO, managed telemetry, encrypted off-site backup, provider failover, IaC/deploy/rollback or staged soak exists. |
| RQ-026 | Platform §§26–27: test strategy, CI/CD, performance/security/failure/restore tests | PARTIAL | Python tests, PostgreSQL integration/restore drill, `Dockerfile`, `.github/workflows/verify.yml`, dashboard smoke and Playwright/Axe | Cycle 236 exact-main run `33437725262` passes 464 tests, 143 restore checks, the 117/117 ratchet and a 47-file zero-error slice, including checked qlib, FinRL-Trading, NautilusTrader, VectorBT and backtesting.py static-review regressions. Load/performance, manual assistive-tech, registry-native OCI signing and production deployment testing remain incomplete. |
| RQ-027 | Platform §§29–35: phased operations, reports, cost governance, runbooks, live promotion | PARTIAL | `docs/*.md`, `operational_alerts.py`, `operational_jobs.py`, `governance_reporting.py`, `scheduled_agent_workflows.py`, `backup_recovery.py`, `strategy_promotion.py`, migrations `0034`–`0035` | Cycle 228 covers required report/cost/value contracts; Cycle 229 adds bounded human-review-only scheduled-agent governance. No scheduler, real invoice/provider ingestion, model invocation, external delivery, procurement, executed external runbooks or production operations exists. Live pilot remains `REJECTED_WITH_REASON`. |
| RQ-028 | Upstream §§36.1–36.4: isolated repository research | PARTIAL | `C:/Users/omerf/upstream-research/repositories`, `docs/upstream/*`, `identity_activity_refresh_2026-08-31.json` | Cycle 231 records all 16 local pins, branch heads, remote activity and worktree states without execution: 12 recorded remote branches advanced, four remain current, and the pre-existing partial Windows checkout remains isolated. Cycles 232–236 statically re-read current qlib, FinRL-Trading, NautilusTrader, VectorBT and backtesting.py pins without execution; no updated pin is reviewed. |
| RQ-029 | Upstream §§36.5–36.8: license/security/SBOM/adoption gates | PARTIAL | `docs/upstream/LICENSE_MATRIX.md`, `SECURITY_FINDINGS.md`, `ADOPTION_DECISIONS.md`, `QLIB_STATIC_REVIEW_2026-08-31.md`, `finrl_static_review_2026-08-31.json`, `nautilus_static_review_2026-08-31.json`, `vectorbt_static_review_2026-08-31.json`, `backtesting_static_review_2026-08-31.json` | Cycles 232–236 supply restricted qlib, FinRL-Trading, NautilusTrader, VectorBT and backtesting.py SAST/secret/dependency evidence. All remain reference-only: this is not a resolved SCA, container, malicious-package or legal review, and no upstream dependency is approved. |
| RQ-030 | Upstream §§36.9–36.14: composite architecture, POC benchmarks, cross-engine adoption decisions | NOT_STARTED | `docs/upstream/*` preliminary records | No isolated equivalent-strategy benchmarks or Lean/Nautilus/internal POC. Keep all candidates reference-only until the required evidence is produced. |

## Cycle 209 detailed RQ-001–RQ-030 audit

The summary statuses above remain canonical. “External blocker” means only the
named activation or empirical-proof boundary is blocked; provider-neutral
engineering continues. Exit criteria describe the remaining requirement exit,
not permission to enable live trading.

| ID | STATUS | CURRENT IMPLEMENTATION | VERIFIED EVIDENCE | REAL LIMITATIONS | DEPENDENCIES | EXTERNAL BLOCKERS | NEXT ENGINEERING ACTION | EXIT CRITERIA |
|---|---|---|---|---|---|---|---|---|
| RQ-001 | PARTIAL | Paper-only configuration, separated trading/investment records, deterministic risk, PostgreSQL configured paper runtime and immutable evidence. | Fifteen-invariant P0 audit plus run `32278879487`; configured runtime approval/rejection, fill, reconciliation and restart tests. | No production identity/approval system or complete multi-account capital-allocation policy. | RQ-019, RQ-021, RQ-024. | Capital allocation and any future live authorization require named owner approval. | Add immutable multi-account capital-policy and approval evidence without execution authority. | Approved policies, separation and fail-closed enforcement are tested end to end; live remains separately prohibited. |
| RQ-002 | PARTIAL | Modular Python/FastAPI/Next monolith, PostgreSQL/Alembic, append-only authorities, CI and a narrow non-root research API image. | Cycle 221 run `32302388728` proves the hardened runtime/scan plus checksum-bound retained archive, Sigstore-signed SLSA/CycloneDX attestations and independent verification. | Image is SQLite local-research only; 26 vendor-unfixed HIGH/CRITICAL findings remain, and there is no queue/cache/object-store authority, registry-native OCI signing/publication, IaC/orchestration or deployed PostgreSQL environment. | RQ-023–RQ-027. | Cloud account, region, budget and ownership are needed only for deployment. | Add a disposable PostgreSQL migration/health/rollback contract; registry publication needs an explicit deployment decision. | Reproducible staging deployment passes migration, health, rollback, security and provenance gates. |
| RQ-003 | PARTIAL | PostgreSQL instrument, identifier, lifecycle and calendar authority for representative US, FX and crypto conventions. | Restart/calendar/delisting tests pass in no-skip PostgreSQL CI. | Broader venues, derivatives, continuous futures, contract conventions and authoritative mappings are absent. | RQ-004. | Licensed exchange/reference-data rights for real mappings. | Extend provider-neutral derivative and contract metadata before activation. | Required asset/venue catalogue is PIT-correct, source-attributed and provider-verified. |
| RQ-004 | PARTIAL | Provider-neutral raw capture, normalized OHLCV/actions, checkpoints, authorization, Data Health and sealed PIT datasets. | Cycles 11–12 tests and current no-skip CI verify persistence, restart and fail-closed quality gates. | No authorized real feed, streaming quotes/trades/books, funding or open interest. | RQ-003, RQ-023. | Provider selection, terms, credentials, universe and budget. | Maintain an activation decision package; build provider-neutral realtime contracts independently. | Authorized data passes provenance, reconciliation, freshness, rights and quality acceptance with no fixture substitution. |
| RQ-005 | PARTIAL | PIT PostgreSQL filings/facts with revisions, standardization and formula provenance. | Cycle 14 restart/restore/PIT tests remain green in run `32278879487`. | No real SEC retrieval, estimates, guidance, insider or ownership feed. | RQ-003, RQ-004, RQ-009, RQ-021. | SEC identifying configuration and/or licensed-source terms. | Implement a controlled SEC-source adapter and fair-access activation package. | Authorized filings reconcile to source documents and drive PIT features/investment evidence. |
| RQ-006 | PARTIAL | PIT macro catalogue with immutable release, revision and ingestion timing. | Cycle 15 policy-rate/CPI/employment/GDP/curve/liquidity tests pass in current CI. | No authoritative ingestion, expectations calendar or feature integration. | RQ-004, RQ-009–RQ-011, RQ-021. | Approved official/licensed source and usage terms. | Add official-source adapters behind existing authorization and health gates. | Real releases/revisions reconcile and flow PIT-correctly into features and research. |
| RQ-007 | PARTIAL | Rights-gated PostgreSQL news/event authority with correction, dedupe, clustering, entities, taxonomy and confidence withdrawal. | Cycle 206 exact-mainline evidence plus current 91-table restore. | No lawful activated corpus, multilingual classifier or measured mapping quality. | RQ-003, RQ-004, RQ-009, RQ-010. | News provider rights, credentials, corpus and evaluation approval. | Prepare provider activation/evaluation package while retaining fixture-only labels. | Authorized corpus meets rights, provenance, latency, correction and labeled-quality thresholds. |
| RQ-008 | PARTIAL | Provider-neutral rights/privacy policy, sanitized content observations, deterministic narrative clusters, full metric windows, Data Health binding and PIT PostgreSQL store. | Run `32280796788` applies migration 0022, runs all 357 tests without skips, reconstructs PIT evidence after restart, enforces no authority and matches all 97 restored tables; every remaining gate passes. | No lawful real connector/corpus, measured bot/topic classifier, multilingual evaluation, production cadence, feature integration or operator workspace. | RQ-003, RQ-004, RQ-007, RQ-009, RQ-022, RQ-023. | Real-source activation needs approved terms, credentials, privacy review, universe and labeled evaluation corpus. | Expose read-only narrative evidence and integrate only authorized derived features; prepare a concise real-source decision package. | Immutable PIT aggregates distinguish all required classes/metrics, detect manipulation/crowding, preserve rights/privacy/provenance, meet labeled quality thresholds and never independently trigger a trade. |
| RQ-009 | PARTIAL | Versioned feature definitions/materializations with PIT isolation; returns, trend, momentum, volatility and liquidity fixture baselines. | Cycle 200 PostgreSQL identity/hash/restart evidence passes current CI. | Breadth, cross-asset, fundamentals, macro, social and crypto-derivative families are incomplete. | RQ-003–RQ-008, RQ-023. | Real feature validation depends on authorized source data. | Add only families supported by attributable inputs; integrate RQ-008 after its authority exists. | Required families are versioned, leakage-tested, reproducible and measured on authorized data. |
| RQ-010 | PARTIAL | Strategy run cards and four transparent long-only baseline generators; Trend V2 vertical slice. | Deterministic research/validation/Trend tests pass; Cycle 202 package is immutable. | No representative factor, macro, RV, event, sentiment or market-neutral empirical strategies. | RQ-004–RQ-009, RQ-011–RQ-015. | OOS/alpha claims require authorized datasets. | Add one transparent family only after its evidence authorities exist. | Representative families pass immutable OOS, cost, robustness and promotion gates on authorized data. |
| RQ-011 | PARTIAL | Rule/soft-probability regime evidence and review-only constrained portfolio construction with covariance stress. | Cycle 204/205 PostgreSQL restart and independent risk recheck evidence. | No empirical HMM/change-point/clustering/Bayesian/tree ensemble or calibrated covariance forecast. | RQ-004, RQ-006, RQ-009, RQ-012. | Empirical calibration requires authorized multi-market history. | Preserve review-only boundary; add calibrated methods after data activation. | Regime and covariance models pass OOS calibration/stability evidence and never bypass risk. |
| RQ-012 | PARTIAL | Vector, independent accounting, purged/embargoed walk-forward, event validation, quant suite and immutable Trend package. | Cycle 202 synthetic end-to-end validation and current regression suite. | Evidence is synthetic; no provider-backed market/order-book validation. | RQ-004, RQ-009–RQ-015. | Authorized historical and execution-context data. | Run the exact Trend protocol on approved data after activation. | Leakage-free provider-backed OOS package passes costs, robustness, capacity and governance review. |
| RQ-013 | PARTIAL | Deterministic event engine covers spread, fees, latency, participation, impact and partial/unfilled orders plus actions. | Synthetic vector/event reconciliation and golden artifact tests pass. | Funding, borrow, margin, tax, futures/FX mechanics, queue priority and empirical fills are incomplete. | RQ-003, RQ-004, RQ-012, RQ-014. | Empirical calibration requires authorized books/fills and broker rules. | Add explicit funding/borrow/margin contracts and fail-closed availability states. | Required asset mechanics and empirical execution models reconcile across engines. |
| RQ-014 | PARTIAL | Separate vector, iterative accounting and event paths with explained/unexplained divergence. | Material unexplained divergence blocks the Cycle 202 package. | Position-path diagnostics remain limited; no approved upstream-engine POC or real evidence. | RQ-012, RQ-013, RQ-029, RQ-030. | Real comparison data; upstream adoption waits for security/license gate. | Add position-path reconciliation, then a sandboxed POC only after RQ-029. | Equivalent strategies reconcile within declared tolerances across independent engines. |
| RQ-015 | PARTIAL | Immutable Scorecard V2 with measured/assumed/unavailable states and review-only outcome. | Cycle 201/202 PostgreSQL package binding and fail-closed eligibility tests. | Real capacity, execution, regime and live-consistency metrics are unavailable. | RQ-004, RQ-011–RQ-014, RQ-020. | Real/shadow metrics require authorized data and sandbox operation. | Populate fields only from attributable evidence; never infer unavailable metrics. | Complete scorecards are reproducible, reviewer-approved and bound to all required real evidence. |
| RQ-016 | PARTIAL | Immutable registry, Cycle 224 holdout/calibration/local-contribution evaluation, Cycle 227 exact-report-bound sensitivity/eight-dimension degradation, and Cycle 230 point-in-time historical analogues. | Run `33337482205` proves deterministic ranking, lookahead rejection, exact PostgreSQL restart/restore reconstruction and no-authority constraints. | No trained baseline, actual perturbation, permutation/SHAP, causal explanation, production score computation or serving workflow; analogue evidence is normalized fixture similarity only. | RQ-004, RQ-009, RQ-012, RQ-023, RQ-025. | Serious training/evaluation needs approved data and compute budget. | Preserve non-executing boundary; advance isolated upstream static review while provider-backed modeling remains blocked. | Baselines pass leakage, calibration, robustness, explainability, drift and governance acceptance. |
| RQ-017 | PARTIAL | Non-executing multi-role ledger, immutable PIT lexical retrieval, answer evaluation, and tool-free scheduled-workflow governance. | Runs `32552094284` and `32556281237` prove exact claim/retrieval/job/answer hashes, budget gates, restart, immutability and human-review-only outcomes. | No semantic/vector retrieval, semantic factuality, external-model acceptance, external ingestion, model invocation, deployed scheduler or rich UX. | RQ-004–RQ-008, RQ-022–RQ-025. | Model/source terms and credentials for actual calls. | Add external-model acceptance only after provider/legal/security approval; otherwise improve non-executing explanation evidence. | Auditable retrieval/agent workflows meet provenance, safety, evaluation and human-review gates. |
| RQ-018 | PARTIAL | Rich proposals, nine-stage validation, immutable reasoned PostgreSQL lifecycle, bounded idempotent expiry, PIT reads and risk adapter. | Exact-main run `32284687492` verifies mandatory reasons, time monotonicity, invalid/terminal/stale transitions, expiry and PostgreSQL restart/immutability. | No continuously deployed scheduler or complete authoritative stage integrations; empirical inputs are absent. | RQ-004, RQ-009–RQ-011, RQ-016, RQ-019–RQ-020, RQ-022–RQ-023. | Empirical signals require authorized inputs; scheduler deployment needs an operations environment. | Monitor expiry cadence through RQ-025 operations evidence. | Every signal is PIT-bound, auto-expires, is explainable in UI and cannot bypass risk. |
| RQ-019 | PARTIAL | Deterministic individual/portfolio risk, scoped kill switches, PG reservations/decisions, policy-bound stop/gap loss and atomic rejection/quality alerts. | Runs `32288130114` and `32290318303` verify reservation safety, concurrent replay, restart and injected alert rollback; Cycle 215 provides the local routing handoff. | Gap buffer is policy-prescribed rather than empirically calibrated; snapshot/reconciliation reads, cancellation behavior, broad producers and external delivery remain incomplete. | RQ-003–RQ-004, RQ-011, RQ-018, RQ-020, RQ-023. | Calibration/live sources only; deterministic extensions are unblocked. | Preserve local routing until an independently approved external adapter exists. | Complete limits/stress/kill switches are atomic, explainable and failure-tested under concurrency. |
| RQ-020 | PARTIAL | Paper OMS/broker abstraction, idempotent lifecycle/fills/reconciliation, checked submission, protected reads and immutable simulated quality/rehearsal evidence. | PR-head run `32290318303` verifies policy/hash binding, exact fill reconciliation, threshold/divergence alerts, rollback, restart and immutability. | No real broker sandbox, measured real execution quality, venue-ack timing, complete implementation shortfall or operational Stage 3 shadow campaign. | RQ-018, RQ-019, RQ-023–RQ-026. | Broker sandbox account, credentials, approved terms and licensed live data for Stage 3. | Preserve the simulated boundary; after explicit authorization, implement sandbox evidence without enabling live trading. | Approved sandbox completes soak, reconciliation, failure recovery and quality thresholds; live remains separately gated. |
| RQ-021 | PARTIAL | PostgreSQL thesis/evidence, company-quality, finite DCF, catalysts/risks/drift and non-executable rebalance candidates. | Cycle 203 immutability/restart/policy/no-execution tests and restore evidence. | Fixture-only valuation, incomplete reverse DCF/ownership/approvals and no real-company conclusion. | RQ-005–RQ-006, RQ-009, RQ-023–RQ-024. | Authorized fundamentals/macro and investment governance owners. | Extend reverse-DCF and approval architecture without allocating capital. | PIT multi-source evidence and approvals produce auditable non-executing recommendations. |
| RQ-022 | PARTIAL | Protected typed Command Center, seven authority workspaces and GET-only allowlisted proxy, including Cycle 211 Signal Explorer. | Cycle 217 CI verifies API/types/lint/build, all twelve configured browser scenarios and zero Axe WCAG A/AA violations. | Missing Risk/Model/Execution workspaces, interactive charts, manual assistive-tech acceptance and production auth. | RQ-017–RQ-020, RQ-024, RQ-026. | Production identity design affects final access controls only. | Add the next highest-value Risk workspace and manual accessibility acceptance plan. | All required workflows are protected, read-authoritative, accessible and browser-verified. |
| RQ-023 | PARTIAL | 36 Alembic migrations and 143-table restore allow-list; immutable operations, retention, identity, model/retrieval/answer/explanation/reporting/cost/agent-governance evidence. | Run `33337482205` proves migration 0036, exact reconstruction, immutability and all 143 restore-critical tables. | No queue/object-store byte authority, deployed scheduler/backup topology; some stores remain SQLite. | RQ-002, RQ-024–RQ-027. | Managed services and retention policy owners. | Add deployment-owned scheduling/external delivery while preserving no-delete. | Production authorities and restore are migration-managed and tested. |
| RQ-024 | PARTIAL | Development bearer auth, explicit static roles, provider-independent verified-session mapping, immutable PostgreSQL authorization decisions, signed evidence and rotating request-nonce dashboard CSP. | Cycle 222 run `32547343608` proves issuer/audience/time/MFA/group failure cases and durable audit composition; Cycle 223 run `32548653129` proves strict nonce binding/rotation, no `unsafe-inline` and protected auth failures. | No selected/activated OIDC verifier/IdP, managed RBAC/session lifecycle/CSRF, managed secrets/KMS or penetration evidence. | RQ-002, RQ-022–RQ-027. | Identity/cloud vendor decisions for final integration. | Select and independently accept an IdP/verifier, then exercise key rotation, revocation and identity lifecycle without weakening viewer default. | Threat model and production identity/secrets controls pass independent security acceptance. |
| RQ-025 | PARTIAL | Immutable SRE/alert evidence, versioned job cadence/local routing, manifest-only retention and exact job-bound report/agent-governance evidence. | Runs `32554992009` and `32556281237` verify report and scheduled-agent job/hash bindings, restart and fail-safe outcomes. | No managed telemetry, approved SLO, external paging/on-call, deployed scheduler, external delivery, actual off-site backup or soak. | RQ-002, RQ-023–RQ-027. | Cloud/on-call ownership, channels and budget. | Add a deployment-owned scheduler and separately authorized delivery adapter; retain objects until a reviewed lifecycle system exists. | Staging soak, SLOs, paging, backup/restore, rollback and failure drills meet approved targets. |
| RQ-026 | PARTIAL | 464-test suite, migration/143-table restore target and the existing full quality/security/supply-chain/frontend/browser gates. | Cycle 236 exact-main run `33437725262` proves the restricted qlib, FinRL-Trading, NautilusTrader, VectorBT and backtesting.py static-review regressions together with all 464 tests, 143 restore checks, 117/117 type ratchet and configured supply-chain/frontend/browser gates. | Load/performance, manual assistive-tech, registry-native signing and production deployment remain absent. | RQ-002, RQ-022–RQ-025. | Representative staging capacity. | Add performance budgets when Chrome DevTools MCP is available. | Required suites pass without waived fixable critical findings. |
| RQ-027 | PARTIAL | Canonical roadmap, required report/cost/value contracts, bounded scheduled-agent governance and fail-closed review-only promotion. | Evidence is traceable through Cycle 229; live pilot remains rejected. | No deployed scheduler, real report/model inputs, external delivery, procurement, executed external ops, production promotion or support model. | RQ-002, RQ-015, RQ-020, RQ-023–RQ-026. | External approvals and named operators. | Add non-executing explanation evidence while deployment remains external. | Operations are approved/exercised; live requires a new explicit decision. |
| RQ-028 | PARTIAL | Sixteen isolated local upstream clones, static manifest inventory, Cycle 231 identity/activity snapshot and restricted qlib, FinRL-Trading, NautilusTrader, VectorBT and backtesting.py reviews. | All 16 local pins, remote heads, activity timestamps and clean/partial worktree state were re-read without execution; Cycles 232–236 scanned only five current local pins without changing them. | No advanced remote head is pinned/reviewed and complete per-repository security review is not complete. | RQ-029. | None for read-only refresh. | Complete another immutable candidate's restricted review; do not fetch advanced heads. | Every candidate has reproducible identity, provenance, maintenance and architecture records. |
| RQ-029 | PARTIAL | Static license, security and adoption-decision records; restricted qlib, FinRL-Trading, NautilusTrader, VectorBT and backtesting.py records; all candidates remain reference-only. | Cycles 232–236 recorded reproducible static license, secret, SAST and manifest evidence for five frozen pins, then deferred each candidate. | No resolved SCA, transitive SBOM, container/malicious-package scan, source-level triage or legal review for any candidate; most candidates remain without a focused record. | RQ-028; gates RQ-030. | Approved isolated environment and legal review are required before any adoption. | Triage findings only after such approval; meanwhile scan another immutable candidate without execution. | Each candidate has reviewed license, SBOM, security findings and explicit accept/reject decision. |
| RQ-030 | NOT_STARTED | No upstream-engine benchmark or adopted composite architecture. | Benchmark record explicitly says execution was withheld pending RQ-029. | No equivalent-strategy Lean/Nautilus/internal POC, resource benchmark or cross-engine adoption evidence. | RQ-014, RQ-028, RQ-029. | Any eventual adoption needs legal/security approval; POC engineering is gated, not externally blocked. | After RQ-029, run a restricted-network, fixture-only POC against the internal engine. | Reproducible equivalent-strategy benchmarks and reviewed adoption decisions meet §§36.9–36.14. |

### Ordered critical-path closure queue

1. **RQ-023/RQ-025 durable operations:** add a deployment-owned scheduler and
   separately authorized external-delivery adapter; actual encrypted off-site
   object storage and deletion review remain deployment responsibilities.
2. **RQ-024/RQ-026 security and deployment quality:** compose the verified
   external-session contract with a selected IdP only after approval; preserve
   the verified nonce-based CSP and add measured performance budgets; retain manual
   assistive-technology acceptance as a deployment gate.
   Non-root runtime, CVE/SBOM evidence and signed file attestations are
   CI-verified, but 26 vendor-unfixed HIGH/CRITICAL findings remain and this is
   neither registry-native OCI signing nor a production deployment.
3. **RQ-028–RQ-030 upstream adoption:** retain Cycle 232's qlib
   `DEFER_REFERENCE_ONLY` decision, complete isolated reviews of further pins,
   then run one restricted fixture-only POC only after all RQ-029 gates pass.
4. **External activation lane:** keep RQ-003–RQ-008 provider decisions concise;
   after explicit approval, ingest/reconcile lawful real data and only then run
   real Trend, strategy, regime, portfolio, investment and sandbox evidence.

## Fresh verification of prior completion claims

| Claim in earlier roadmap/status | Fresh finding |
|---|---|
| “Repository empty” | False. The repository contains a small Python/Next prototype, documentation, tests, `tmp/pdfs` extracts and a pre-provisioned virtual environment. It is not a full platform. |
| “P1–P7 VERIFIED” | False as stated. Individual local unit-tested contracts exist, but the required production workflows, persistence, operations and browser E2E do not. All are downgraded above. |
| “P2 provider work complete” | False. Only a fixture provider and OHLCV SQLite path exist. |
| “P4 event-driven simulator complete” | False. The former state-machine helpers lacked a chronological engine. `event_backtest.py` is an incremental tested slice, still incomplete. |
| “P7 dashboard complete; browser unavailable” | False. Browser automation now rendered the dashboard. It is static content, so workflow requirements remain incomplete. |
| “Only external blockers remain” | False. The table identifies extensive locally implementable work; paid credentials/legal permission block only actual provider/broker activation. |

## Cycle 34 evidence

- Objective: replace the superficial event-simulation claim with a deterministic chronological execution slice.
- Files: `src/trade_platform/event_backtest.py`, `tests/test_event_backtest.py`.
- Acceptance evidence: 4 new event-engine tests and the full local Python suite passed: **74 tests**, plus `compileall`. Direct Next production build passed; browser verification rendered the page and exercised all seven static navigation anchors.
- Risk/security: no network path, credentials, broker client, or live-order capability was introduced.
- Next highest-priority non-external gap: integrate the event engine with durable order/accounting records and cross-engine golden reconciliation, then implement reproducible CI and browser workflow tests.

## Cycle 35 evidence

- Objective: replace fixture-only, in-memory OMS state with durable paper-order evidence and idempotent fill ingestion.
- Files: `src/trade_platform/paper_oms.py`, `tests/test_paper_oms.py`.
- Acceptance evidence: durable restart, complete lifecycle, duplicate-intent/fill safety, cancellation and reconciliation-record tests passed. Full local Python suite passed: **77 tests**, plus `compileall`.
- Risk/security: SQLite state has no broker connection or credentials; it cannot submit any real order.
- Next highest-priority non-external gap: connect the event engine and OMS accounting through golden cross-engine reconciliation, then build provider architecture and reproducible CI/browser workflows.

## Cycle 36 evidence

- Objective: make cross-engine validation reject fill-level divergence instead of checking only aggregate results.
- Files: `src/trade_platform/cross_engine.py`, `tests/test_cross_engine.py`.
- Acceptance evidence: independent tests prove timestamp, quantity, price and fee differences block reconciliation. Full local Python suite passed: **78 tests**, plus `compileall`.
- Risk/security: no execution path was added; the comparison layer can only block promotion.
- Next highest-priority non-external gap: build a capability-aware provider architecture with retry, pagination, provenance and health, then add a golden vector-to-event reconciliation run.

## Cycle 37 evidence

- Objective: implement the provider architecture up to, but not through, legal/terms activation.
- Files: `src/trade_platform/data_providers.py`, `src/trade_platform/market_data.py`, `tests/test_data_providers.py`, `pyproject.toml`.
- Acceptance evidence: fixture HTTP tests cover explicit terms gating, CSV normalization with IANA timezone data, 429 retry, pagination, fallback, cache, health and provenance-preserving ingestion. Full local Python suite passed: **82 tests**, plus `compileall`.
- Risk/security: the HTTP adapter permits only HTTPS configuration; credentials are references rather than values; no network request was made during verification. `tzdata` is an explicit dependency to avoid silently incorrect DST handling on Windows.
- External activation requirement: approve the selected provider's data-use terms and configure a symbol universe, then conduct a controlled data-quality/licensing review before enabling the adapter.

## Cycle 38 evidence

- Objective: provide revision-aware macroeconomic data semantics before adding any macro strategy.
- Files: `src/trade_platform/macro_data.py`, `tests/test_macro_data.py`.
- Acceptance evidence: tests prove historical decision timestamps select only released-and-ingested values and choose the latest available revision; invalid time semantics, duplicate revisions, persistence and full revision history are covered. Full local Python suite passed: **85 tests**, plus `compileall`.
- Risk/security: deterministic local storage only; it has no provider credential or network path.
- Next highest-priority non-external gap: add point-in-time fundamental facts and corporate-action records, then integrate macro/fundamental data into feature calculations and research run cards.

## Cycle 39 evidence

- Objective: provide source-backed fundamental fact semantics without restatement leakage.
- Files: `src/trade_platform/fundamentals.py`, `tests/test_fundamentals.py`.
- Acceptance evidence: tests cover filing/effective/ingestion timing, revisions, as-reported versus standardized values, persistence, history, duplicate protection and invalid standardization semantics. Full local Python suite passed: **88 tests**, plus `compileall`.
- Risk/security: no provider client or secret was added. Standardized values require an explicit transformation version rather than overwriting the original filing fact.
- Next highest-priority non-external gap: add append-only corporate-action records and integrate them with the event-driven simulator; then build feature computation over point-in-time data.

## Cycle 40 evidence

- Objective: make splits, dividends, symbol changes and delistings source-backed, revision-aware and safe for historical application.
- Files: `src/trade_platform/corporate_actions.py`, `tests/test_corporate_actions.py`.
- Acceptance evidence: tests cover action contracts, point-in-time revision selection, future-effective action rejection, split/dividend/symbol-change/delisting accounting and duplicate protection. Full local Python suite passed: **91 tests**, plus `compileall`.
- Risk/security: no external provider or execution connection was added. Actions cannot mutate a position before their effective time.
- Next highest-priority non-external gap: integrate actions and cash/positions into the event-driven simulator, then build feature calculations over point-in-time market, macro and fundamental records.

## Cycle 41 evidence

- Objective: integrate source-backed corporate actions into event-driven cash and position accounting.
- Files: `src/trade_platform/event_backtest.py`, `tests/test_event_backtest.py`.
- Acceptance evidence: tests cover fill-driven positions/cash, split/dividend application, one-time action idempotency and future-effective action rejection. Full local Python suite passed: **92 tests**, plus `compileall`.
- Risk/security: simulation remains local-only. Corporate actions cannot be applied before effective time and cannot duplicate their accounting effect.
- Next highest-priority non-external gap: create a versioned feature-computation pipeline over point-in-time market, macro and fundamental data, then add run cards and purged/walk-forward validation.

## Cycle 42 evidence

- Objective: replace a metadata-only feature registry with a point-in-time computation and persistence pipeline.
- Files: `src/trade_platform/feature_platform.py`, `tests/test_feature_platform.py`.
- Acceptance evidence: tests cover versioned registry fields, return/SMA/realized-volatility calculations, unavailable-input rejection, macro/fundamental features, provenance and feature-value duplicate protection. Full local Python suite passed: **94 tests**, plus `compileall`.
- Risk/security: feature calculation performs no network or execution action and rejects market data that was not effective and ingested by the decision timestamp.
- Next highest-priority non-external gap: implement strategy run cards and purged/embargoed walk-forward validation, then make strategy promotion depend on cross-engine evidence.

## Cycle 43 evidence

- Objective: require an explicit research contract for every strategy and prevent validation-window leakage.
- Files: `src/trade_platform/strategy_validation.py`, `tests/test_strategy_validation.py`.
- Acceptance evidence: tests cover run-card completeness, durable registry persistence, duplicate protection, chronological purged/embargoed split ordering, insufficient-history rejection and prefix invariance. Full local Python suite passed: **96 tests**, plus `compileall`.
- Risk/security: run cards are research metadata only; they contain no execution authority. Purge/embargo gaps are explicit rather than inferred.
- Next highest-priority non-external gap: execute baseline strategies over the walk-forward splits, add bootstrap/Monte Carlo and multiple-testing protection, and block promotion without cross-engine reports.

## Cycle 44 evidence

- Objective: execute held-out walk-forward segments and add deterministic statistical guardrails to research validation.
- Files: `src/trade_platform/research_validation.py`, `tests/test_research_validation.py`.
- Acceptance evidence: tests cover exclusive held-out returns, rejection of suffix-dependent signal output, deterministic bootstrap resampling, Benjamini-Hochberg false-discovery control and probabilistic-Sharpe confidence. Full local Python suite passed: **98 tests**, plus `compileall`.
- Risk/security: this module evaluates local historical sequences only; it neither fetches data nor has any order or broker authority. The Sharpe result is an explicitly limited diagnostic, not a promotion decision.
- Next highest-priority non-external gap: bind versioned run-card and cross-engine evidence to an explicit promotion gate, and add capacity, stress and richer performance reports before any strategy can be considered for paper-trading evaluation.

## Cycle 45 evidence

- Objective: turn research-validation findings into a durable, non-executing promotion decision.
- Files: `src/trade_platform/strategy_promotion.py`, `tests/test_strategy_promotion.py`.
- Acceptance evidence: tests prove failed cross-engine reconciliation and missing capacity/stress evidence block a decision; complete supplied evidence is durably recorded only as `REVIEW_REQUIRED`, never as execution authority. Full local Python suite passed: **100 tests**, plus `compileall`.
- Risk/security: this gate cannot submit orders and has no state that enables paper or live execution. Evidence identifiers are references; their underlying capacity, stress and data-quality reports still need substantive implementations.
- Next highest-priority non-external gap: implement and persist capacity, stress and richer performance reports, then replace manually supplied evidence identifiers with validated report artifacts.

## Cycle 46 evidence

- Objective: create an inspectable strategy quality scorecard from held-out results rather than a single opaque rank.
- Files: `src/trade_platform/strategy_scorecard.py`, `tests/test_strategy_scorecard.py`.
- Acceptance evidence: tests cover held-out compounded/annualized return, volatility, Sharpe/Sortino, drawdown, tail risk, hit/payoff/profit-factor, streak and turnover calculations. The scorecard separately displays return, Sharpe, drawdown, confidence, cost/data-quality evidence, and complexity/sample/turnover penalties. Full local Python suite passed: **102 tests**, plus `compileall`.
- Risk/security: missing evidence is displayed as unscored rather than treated as favorable. The aggregate is only a navigation aid; components and limitations remain available to the reviewer. No execution path was introduced.
- Next highest-priority non-external gap: persist scorecards and generate validated capacity/stress/data-quality report artifacts; add regime, correlation, signal-decay and live-consistency measures when the prerequisite data exists.

## Cycle 47 evidence

- Objective: make the declared CI workflow reproduce the repository's Python and dashboard verification path.
- Files: `pyproject.toml`, `.github/workflows/verify.yml`.
- Acceptance evidence: the dev extra now installs `httpx` rather than the nonexistent `httpx2`; a fresh editable dev install, `compileall`, and the full **102-test** suite passed locally. Direct Next production build passed. CI now uses the committed pnpm lockfile, builds Next, then starts the production server and checks dashboard content plus the fail-closed risk proxy.
- Verification limit: no GitHub Actions run was triggered. A local attempt to launch a background Next server for the HTTP smoke test was blocked by desktop shell policy, not recorded as a passed smoke test.
- Next highest-priority non-external gap: run CI on a hosted runner, then add lint/type/security, browser workflow, load, failure-injection and restore coverage.

## Cycle 48 evidence

- Objective: establish the required signal contract and deterministic validation chain without converting signals into orders.
- Files: `src/trade_platform/signal_engine.py`, `tests/test_signal_engine.py`.
- Acceptance evidence: tests cover all-stage completeness, data-specific blocking, valid proposal validation, append-only signal/assessment persistence, restart retrieval and duplicate protection. Full local Python suite passed: **104 tests**, plus `compileall`.
- Risk/security: `SignalEngine` has no order-construction, broker, account or execution interface. A `VALIDATED` result is only a stored proposal state and cannot bypass the independent risk engine.
- Next highest-priority non-external gap: connect each validation stage to its actual versioned data, strategy, regime, liquidity, portfolio, risk, broker, execution and user-policy evidence; then add lifecycle and operator workflows.

## Cycle 49 evidence

- Objective: make paper-risk idempotency, daily notional limits and decision records durable rather than process-local.
- Files: `src/trade_platform/risk.py`, `src/trade_platform/domain.py`, `tests/test_risk_persistence.py`.
- Acceptance evidence: tests cover SQLite idempotency across restart, atomic daily notional reservation, durable decision retrieval, limit blocking and the invariant that a rejected order does not reserve daily budget. Full local Python suite passed: **107 tests**, plus `compileall`.
- Risk/security: monetary sums remain `Decimal` from storage through comparison; the SQLite ledger does not use floating-point aggregation. Reservations are made only after all other risk checks pass. No broker or live execution capability was added.
- Next highest-priority non-external gap: persist scope-complete kill switches and bind durable risk/account reconciliation to a broker-neutral paper adapter with account-sync and order-event contracts.

## Cycle 50 evidence

- Objective: define and exercise broker-neutral paper account, order, event, replace and reconciliation contracts without enabling any network path.
- Files: `src/trade_platform/broker_adapter.py`, `tests/test_broker_adapter.py`.
- Acceptance evidence: tests prove the adapter exposes explicit capabilities with `network_connected=False`, accepts only approved paper orders, emits sequenced status/fill events, handles cancel/replace, synchronizes account state and normalizes invalid requests. Reconciliation detects cash, positions, open orders, fills, realized P&L and fees. Full local Python suite passed: **109 tests**, plus `compileall`.
- Risk/security: accepted configuration modes are paper-only; there is no live enum, broker SDK, HTTP call or credential value. A credential reference is metadata only.
- Next highest-priority non-external gap: connect the adapter event stream to durable OMS ingestion/reconciliation, then add an actual sandbox transport only after credentials, legal terms and explicit operator authorization exist.

## Cycle 51 evidence

- Objective: make the paper adapter, OMS and independent risk decision operate as one durable, idempotent local workflow.
- Files: `src/trade_platform/broker_sync.py`, `tests/test_broker_sync.py`.
- Acceptance evidence: tests prove approved risk decisions transition through the OMS before reaching the adapter; broker events get durable cursors and external IDs, a fill is ingested exactly once, matched account evidence records a complete reconciliation, and a rejected decision produces no adapter event. Full local Python suite passed: **111 tests**, plus `compileall`.
- Risk/security: the service rejects adapters that advertise a network connection. It has no live implementation and treats broker reconciliation differences as recorded, unresolved discrepancies.
- Next highest-priority non-external gap: support durable cancel/replace amendment mirroring and propagate reconciliation-complete status into concrete risk-assessment inputs; then build scoped persistent kill switches and failure notifications.

## Cycle 52 evidence

- Objective: replace process-local kill switches with explicit, auditable, scope-complete persistence.
- Files: `src/trade_platform/risk.py`, `tests/test_kill_switch_persistence.py`.
- Acceptance evidence: tests cover valid account/broker scope blocking, activation persistence across restart, append-only activation/reactivation history, explicit-approval requirement for reactivation and invalid-scope rejection. Full local Python suite passed: **113 tests**, plus `compileall`.
- Risk/security: scopes are allow-listed; arbitrary strings such as `LIVE` cannot be activated. The risk engine now passes the account scope when checking a switch. No switch can enable execution; it can only reject an intent.
- Next highest-priority non-external gap: mirror adapter cancel/replace amendments durably in the OMS, feed completed reconciliation into risk inputs automatically, and implement persistent failure notifications/drills.

## Cycle 53 evidence

- Objective: prevent broker-originated cancel/replace events from silently diverging from durable OMS state.
- Files: `src/trade_platform/paper_oms.py`, `src/trade_platform/broker_sync.py`, `tests/test_paper_oms.py`, `tests/test_broker_sync.py`.
- Acceptance evidence: tests prove that a broker-confirmed amendment keeps the original intent ID while updating quantity/limit price, rejects amended quantity below an existing fill, appends an OMS evidence event, and mirrors adapter replacement/cancellation events to the OMS. Full local Python suite passed: **115 tests**, plus `compileall`.
- Risk/security: OMS changes only after a broker event has been durably cursored. Amendment never changes the immutable internal intent ID and cannot reduce below filled quantity. No network or live path was introduced.
- Next highest-priority non-external gap: derive concrete `PortfolioState` reconciliation status from the persisted OMS record for every risk assessment, then add durable failure notifications and drills.

## Cycle 54 evidence

- Objective: make a current complete reconciliation a concrete prerequisite of the risk-assessment input, rather than a caller-provided boolean.
- Files: `src/trade_platform/portfolio_context.py`, `tests/test_portfolio_context.py`.
- Acceptance evidence: tests prove a current complete OMS reconciliation creates a risk-permitting portfolio state; a stale or incomplete record creates a blocking state that the independent risk engine rejects. Full local Python suite passed: **117 tests**, plus `compileall`.
- Risk/security: the factory defaults to a five-minute maximum reconciliation age and rejects nonpositive age configuration. It does not infer completeness from positions alone.
- Next highest-priority non-external gap: persist operational alerts/failure drills for stale reconciliation, broker errors and kill-switch activation; add broader exposure/factor/VaR/CVaR controls.

## Cycle 55 evidence

- Objective: persist actionable operational failures and drill outcomes instead of leaving them as transient logger output or test objects.
- Files: `src/trade_platform/operational_alerts.py`, `src/trade_platform/broker_sync.py`, `tests/test_operational_alerts.py`, `tests/test_broker_sync.py`.
- Acceptance evidence: tests prove active alert deduplication, durable acknowledgement/resolution transitions across reopen, durable failure-drill retrieval, and automatic critical alert creation when broker reconciliation fails. Full local Python suite passed: **120 tests**, plus `compileall`.
- Risk/security: alert storage contains no credential or execution path. External delivery channels are deliberately absent until a configured, authorized notification integration exists; failures remain locally visible rather than silently dropped.
- Next highest-priority non-external gap: add persistent backup/restore evidence and broader risk exposure/VaR/CVaR controls, then connect alerts to additional stale-data, kill-switch and broker-error cases.

## Cycle 56 evidence

- Objective: prove local paper-record recovery rather than merely document it.
- Files: `src/trade_platform/backup_recovery.py`, `tests/test_backup_recovery.py`.
- Acceptance evidence: tests create an online SQLite backup, verify its checksum and `integrity_check`, restore it to a nonexisting destination, reopen the restored OMS and verify its order state. A tampered backup and an overwrite attempt are rejected. Full local Python suite passed: **122 tests**, plus `compileall`.
- Risk/security: restore refuses an existing destination to avoid destructive overwrite. This local mechanism has no scheduler, off-site copy, encryption/key management or retention policy, so it is not yet a production backup system.
- Next highest-priority non-external gap: add persistent risk exposure/VaR/CVaR controls and more failure-alert producers; then implement scheduled/encrypted backup operations and restore-drill runbooks.

## Cycle 57 evidence

- Objective: replace a gross/concentration-only portfolio check with explicit historical-tail and grouped exposure limits.
- Files: `src/trade_platform/portfolio_risk.py`, `tests/test_portfolio_risk.py`.
- Acceptance evidence: tests cover net exposure, configurable asset/sector/country/currency/broker/exchange group totals, historical VaR, CVaR, limit blocking and missing-history blocking when a tail-risk policy is configured. Full local Python suite passed: **124 tests**, plus `compileall`.
- Risk/security: VaR/CVaR are labeled historical one-period loss estimates and return a nonnegative loss magnitude. They do not claim a distributional forecast; policies fail closed if requested tail history is absent.
- Next highest-priority non-external gap: add factor, beta, duration, correlation and drawdown controls, then bind full portfolio-risk decisions to the paper pre-trade path.

## Cycle 58 evidence

- Objective: add explicit factor, beta, duration, correlation-concentration and drawdown checks to portfolio risk rather than leaving them as roadmap labels.
- Files: `src/trade_platform/portfolio_risk.py`, `tests/test_portfolio_risk.py`.
- Acceptance evidence: tests cover factor-notional aggregation, beta-weighted exposure, correlation-cluster group limits, maximum drawdown calculation and each associated explainable block. Full local Python suite passed: **125 tests**, plus `compileall`.
- Risk/security: inputs are declared instrument metadata/factor loadings and historical returns; no calibration or unverified market inference is fabricated. A policy must supply those inputs explicitly before it can enforce the associated limit.
- Next highest-priority non-external gap: bind portfolio-risk decisions to the pre-trade paper workflow and add per-trade event/slippage/loss controls with persisted risk evidence.

## Cycle 59 evidence

- Objective: prevent a compliant order-level risk decision from bypassing portfolio-level limits before paper submission.
- Files: `src/trade_platform/broker_sync.py`, `tests/test_broker_sync.py`.
- Acceptance evidence: tests prove an approved individual decision plus approved portfolio decision submits through the paper workflow and is durably recorded, while a portfolio-risk block creates a `RISK_REJECTED` OMS state and produces no adapter event. Full local Python suite passed: **126 tests**, plus `compileall`.
- Risk/security: combined reasons retain the originating individual- versus portfolio-risk prefix. The pre-trade store is append-only and does not authorize live or network execution.
- Next highest-priority non-external gap: add per-trade event/slippage/loss/buying-power controls and durable violation notifications; then extend operational shadow-mode evidence.

## Cycle 60 evidence

- Objective: make execution-sensitive pre-trade conditions explicit inputs to the independent risk decision, with a safe default when they are absent.
- Files: `src/trade_platform/domain.py`, `src/trade_platform/risk.py`, `tests/test_risk.py`, `tests/test_risk_persistence.py`, `tests/test_portfolio_context.py`.
- Acceptance evidence: tests prove unavailable sessions/quotes, halts, excessive configured slippage or event risk, insufficient buying power, uncertain broker state, disabled strategies, unapproved models and a missing execution context all reject an intent. Existing durable risk and reconciliation tests remain green. Full local Python suite passed: **127 tests**, plus `compileall`.
- Risk/security: this only consumes caller-provided evidence; it does not claim a live calendar, halt feed, broker balance, model registry or event feed. Missing evidence fails closed, and no live/network submission path is added.
- Next highest-priority non-external gap: extend the canonical instrument master with persistent identifier/symbol history and usable session restrictions, then feed authoritative broker/calendar/model evidence into the pre-trade context.

## Cycle 61 evidence

- Objective: turn the instrument master into a persistent, time-aware authority for the most safety-relevant identifier and calendar mappings.
- Files: `src/trade_platform/domain.py`, `src/trade_platform/instruments.py`, `tests/test_instruments.py`.
- Acceptance evidence: tests prove namespace-qualified identifier uniqueness and lookup, unambiguous time-bounded symbol changes, delisting closure of active symbols, timezone-aware weekday/holiday session lookup, and persistence of identifiers, history and sessions across reopen. Full local Python suite passed: **132 tests**, plus `compileall`.
- Risk/security: historical timestamps must be timezone-aware; symbol overlaps fail rather than guessing. This is not a complete exchange calendar: half-days, overnight/24x7 sessions, futures, FX/crypto conventions, external identifier ingestion and corporate-action/provider linkage remain absent.
- Next highest-priority non-external gap: add a durable model registry and approval evidence for the existing model-approval pre-trade condition, then connect verified calendar/broker evidence into risk context construction.

## Cycle 62 evidence

- Objective: replace an ungrounded model-approval boolean with durable governance evidence that is safe to query from a later pre-trade context builder.
- Files: `src/trade_platform/model_registry.py`, `tests/test_model_registry.py`, `docs/MODEL_GOVERNANCE.md`.
- Acceptance evidence: tests prove models begin unapproved; approval requires matching persisted validation evidence; drift threshold breaches disable an approved model; reapproval is explicit; and approval events survive reopen. Full local Python suite passed: **135 tests**, plus `compileall`.
- Risk/security: this registry neither executes models nor issues orders. It does not manufacture performance claims: supplied validation metrics/evidence are stored as evidence, not independently recomputed. Registry status is not yet wired into `PreTradeExecutionContext`, so callers must not treat the boolean as authoritative.
- Next highest-priority non-external gap: construct pre-trade execution context from the durable model registry, instrument calendar and broker-account synchronization, failing closed on absent or stale evidence.

## Cycle 63 evidence

- Objective: build pre-trade context from local authorities instead of trusting a caller’s session, buying-power, broker-certainty or model-approval assertions.
- Files: `src/trade_platform/pretrade_context.py`, `tests/test_pretrade_context.py`.
- Acceptance evidence: tests prove a current matching paper-account snapshot, approved registered model and configured calendar create the corresponding risk context; stale broker state or unknown model yields zero buying power and a blocking status. Full local Python suite passed: **137 tests**, plus `compileall`.
- Risk/security: the builder is fail-closed and has no network or submission side effect. Halt, quote, expected slippage, event risk and strategy-enabled inputs remain caller evidence because local authoritative feeds and lifecycle integration do not exist.
- Next highest-priority non-external gap: add durable, point-in-time model prediction records and connect the context builder to the pre-trade submission orchestration without permitting live execution.

## Cycle 64 evidence

- Objective: preserve model prediction evidence with the complete point-in-time fields required for research and later signal validation.
- Files: `src/trade_platform/model_registry.py`, `tests/test_model_registry.py`.
- Acceptance evidence: tests prove an approved model can store and retrieve an active prediction with instrument, horizon, prediction, confidence, calibration, model/feature/data versions, regime, explanation, uncertainty and expiry; it is unavailable at expiry. Full local Python suite passed: **138 tests**, plus `compileall`.
- Risk/security: prediction creation requires a locally approved model and a matching feature version, but does not infer or validate the numerical output. Records do not create signals, orders, sizing or live execution authority.
- Next highest-priority non-external gap: enforce the complete signal lifecycle and bind only valid, unexpired signal evidence into the risk/pre-trade path.

## Cycle 65 evidence

- Objective: prevent a detailed validated signal from being treated as a free-form lifecycle label.
- Files: `src/trade_platform/signal_engine.py`, `tests/test_signal_engine.py`.
- Acceptance evidence: tests prove validation records the first transition out of `CANDIDATE`, only permitted transitions reach waiting/active/partial/fill/closed states, invalid skips and post-terminal transitions fail, and the lifecycle event trail is retained. Full local Python suite passed: **139 tests**, plus `compileall`.
- Risk/security: this is still non-executing signal evidence. It neither builds an `OrderIntent` nor authorizes paper/live orders; expiry is only a state allowed by the machine, not a background scheduler.
- Next highest-priority non-external gap: add an explicit, fail-closed adapter from a current detailed validated signal to the shared risk signal contract, including expiry and identity checks.

## Cycle 66 evidence

- Objective: prevent an arbitrary or stale detailed signal from masquerading as the shared risk-engine signal.
- Files: `src/trade_platform/signal_engine.py`, `tests/test_signal_engine.py`.
- Acceptance evidence: tests prove that only the same current, unexpired detailed `VALIDATED` proposal adapts to the shared risk contract; a progressed signal is rejected. Full local Python suite passed: **140 tests**, plus `compileall`.
- Risk/security: the adapter has no `OrderIntent`, broker or submission dependency. It preserves only the common identity/strategy/timing/confidence/direction/explanation fields; it does not certify the underlying validation evidence is real-world data.
- Next highest-priority non-external gap: combine this checked signal with durable calendar/broker/model context and portfolio risk in one non-executing pre-trade assessment coordinator before the existing paper submission boundary.

## Cycle 67 evidence

- Objective: make the paper pre-trade decision consume one checked signal, context and portfolio-risk path rather than independently caller-supplied decisions.
- Files: `src/trade_platform/pretrade_assessment.py`, `src/trade_platform/risk.py`, `src/trade_platform/signal_engine.py`, `tests/test_pretrade_assessment.py`, `tests/test_signal_engine.py`.
- Acceptance evidence: tests prove a current detailed validated signal, current broker/model/calendar context and compliant projected portfolio produce paired individual/portfolio approval without a broker call; missing detailed signal evidence produces a risk rejection before portfolio assessment. The integration test also proves the adapter transfers proposal data quality, not confidence, to risk. Full local Python suite passed: **142 tests**, plus `compileall`.
- Risk/security: the coordinator has no OMS, adapter or order-construction dependency. Callers still supply market/quote/halt/event/slippage, projected exposures and scenario inputs; these are not external authoritative feeds.
- Next highest-priority non-external gap: add an explicit paper-only bridge that submits only a successful coordinator result to the existing combined OMS gate, with repeated-assessment/idempotency coverage.

## Cycle 68 evidence

- Objective: make the checked pre-trade assessment a usable, paper-only handoff to the existing OMS/adapter gate.
- Files: `src/trade_platform/broker_sync.py`, `src/trade_platform/pretrade_assessment.py`, `tests/test_pretrade_assessment.py`, `tests/test_broker_sync.py`.
- Acceptance evidence: tests prove a successful checked assessment reaches the existing paper adapter and acknowledges exactly one broker event; prior OMS/reconciliation/rejection tests remain green. Full local Python suite passed: **143 tests**, plus `compileall`.
- Risk/security: the handoff verifies intent identity and converts a missing portfolio assessment into a blocking decision before calling the existing combined gate. Adapter construction still rejects network-connected implementations; no live path exists.
- Next highest-priority non-external gap: persist full assessment provenance and add repeated-assessment/idempotency semantics that do not consume daily risk budget or create duplicate OMS orders.

## Cycle 69 evidence

- Objective: make combined pre-trade evidence durable and retries safe before the paper adapter boundary.
- Files: `src/trade_platform/pretrade_assessment.py`, `src/trade_platform/broker_sync.py`, `tests/test_pretrade_assessment.py`, `tests/test_broker_sync.py`.
- Acceptance evidence: tests prove an intent-idempotent combined assessment is returned unchanged on repeat and survives SQLite reopen. A repeated successful paper handoff returns the existing acknowledged OMS order and leaves the adapter with one event. Full local Python suite passed: **145 tests**, plus `compileall`.
- Risk/security: stored provenance contains decision IDs/outcomes/reasons, aggregate portfolio metrics and evidence-block reason; it does not store credentials or grant authority. The coordinator still receives market/halt/event/slippage/projected-exposure inputs from its caller, so external data authority remains incomplete.
- Next highest-priority non-external gap: record input provenance and freshness for those caller-supplied market, halt, event, slippage and projected-exposure values, then reject untraceable pre-trade inputs.

## Cycle 70 evidence

- Objective: stop caller-supplied pre-trade values from entering risk assessment without attributable, current evidence.
- Files: `src/trade_platform/pretrade_assessment.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: tests prove a normal assessment requires nonblank references and fresh timezone-aware timestamps for market, halt, event, slippage and projected-exposure evidence; missing or stale inputs reject before portfolio assessment. The gate also checks the market timestamp and a stable fingerprint of the full projected exposure set. Full local Python suite passed: **146 tests**, plus `compileall`.
- Risk/security: references are caller-provided identifiers, not proof of a live source. The mechanism prevents untraceable or mismatched values from being assessed but does not yet retrieve or validate external calendar/halt/event/slippage data.
- Next highest-priority non-external gap: add durable source records for halt/event/slippage evidence and feed those stored records into the pre-trade gate instead of accepting caller reference strings.

## Cycle 71 evidence

- Objective: persist execution-sensitive observations and retrieve only the information actually available at a pre-trade decision time.
- Files: `src/trade_platform/execution_evidence.py`, `tests/test_execution_evidence.py`.
- Acceptance evidence: tests prove append-only halt, event-risk and side-specific slippage records resolve into a point-in-time snapshot and construct coordinator-compatible provenance. Future-ingested records and missing side-specific estimates are unavailable at the decision time. Full local Python suite passed: **148 tests**, plus `compileall`.
- Risk/security: this is a local evidence store with source metadata, not a live halt/event/slippage provider. It prevents future-information leakage but does not establish that a source reference is independently trustworthy.
- Next highest-priority non-external gap: make the coordinator resolve these stored snapshots itself and reject direct caller overrides of halt/event/slippage values.

## Cycle 72 evidence

- Objective: make persisted execution evidence authoritative for the local paper pre-trade path rather than optional caller assertions.
- Files: `src/trade_platform/pretrade_assessment.py`, `src/trade_platform/execution_evidence.py`, `tests/test_pretrade_assessment.py`, `tests/test_execution_evidence.py`.
- Acceptance evidence: tests prove the coordinator requires an as-of stored snapshot and rejects mismatched halt, event-risk or slippage values/references before risk assessment; normal stored evidence continues to permit a compliant paper assessment. Full local Python suite passed: **149 tests**, plus `compileall`.
- Risk/security: sources are still local records entered through an adapter boundary, not a real exchange halt feed or event/slippage service. Quote availability, market snapshot and projected exposures remain caller-provided but now require consistent provenance/freshness gates.
- Next highest-priority non-external gap: bind validated market snapshot provenance to the persistent market-data store and derive projected exposures from reconciled broker/OMS positions rather than accepting a caller list.

## Cycle 73 evidence

- Objective: make a provider-attributed, point-in-time quote observation authoritative for the local paper pre-trade market snapshot.
- Files: `src/trade_platform/quotes.py`, `src/trade_platform/pretrade_assessment.py`, `tests/test_quotes.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: tests prove append-only quotes preserve provider/source/time attributes, exclude future-ingested observations, and the coordinator requires the as-of stored quote and its derived provenance; a caller-supplied price override rejects before risk assessment. Full local Python suite passed: **152 tests**, plus `compileall`.
- Risk/security: this is local paper evidence only. It does not fetch, authenticate to, or certify a market-data provider, and it adds no live submission path. Projected exposures still arrive as a caller list, so portfolio-risk inputs are not yet independently derived.
- Next highest-priority non-external gap: derive projected exposures from reconciled broker/OMS positions and persist their as-of provenance rather than accepting a caller list.

## Cycle 74 evidence

- Objective: make a completed-reconciliation position snapshot and stored marks authoritative for projected paper portfolio exposure.
- Files: `src/trade_platform/portfolio_evidence.py`, `src/trade_platform/paper_oms.py`, `src/trade_platform/pretrade_assessment.py`, `tests/test_portfolio_evidence.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: tests prove a position snapshot cannot bind to an incomplete reconciliation, future-ingested snapshots are unavailable, existing holdings use an as-of last mark and a pending order uses the appropriate bid/ask mark. The coordinator derives the full projected set and rejects a caller override before risk assessment. Full local Python suite passed: **155 tests**, plus `compileall`.
- Risk/security: position snapshots must still be explicitly persisted after reconciliation; there is no automatic broker ingestion worker and no live provider/broker connection. Sector/factor/correlation enrichment remains absent, so derived exposures only contain canonical instrument, currency, broker and venue fields.
- Next highest-priority non-external gap: atomically persist an approved broker account snapshot with its completed reconciliation and position snapshot, then consume that one durable snapshot for both buying power and portfolio exposure.

## Cycle 75 evidence

- Objective: bind account health and buying power to the same complete-reconciliation evidence that drives portfolio exposure.
- Files: `src/trade_platform/portfolio_evidence.py`, `src/trade_platform/broker_sync.py`, `src/trade_platform/pretrade_assessment.py`, `tests/test_portfolio_evidence.py`, `tests/test_broker_sync.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: tests prove complete reconciliations persist matching account and position records with one reconciliation ID; account fields survive an evidence-store round trip; incomplete reconciliations cannot create account evidence; and caller-supplied buying power cannot override the stored snapshot. Full local Python suite passed: **158 tests**, plus `compileall`.
- Risk/security: this remains a local paper-adapter workflow. Account and position stores may use separate SQLite databases, so they are coordinated but not cross-database transactional. There is no external broker connection, credential use or live-order path.
- Next highest-priority non-external gap: provide a single local persistence unit for completed reconciliation, account and positions so the atomicity assertion survives process failure, then reuse its durable evidence in the pre-trade assessment.

## Cycle 76 evidence

- Objective: eliminate the cross-store account/position consistency gap in the paper pre-trade path.
- Files: `src/trade_platform/portfolio_evidence.py`, `src/trade_platform/broker_sync.py`, `src/trade_platform/pretrade_assessment.py`, `tests/test_portfolio_evidence.py`, `tests/test_broker_sync.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: the coordinator and paper broker-sync service now use one persisted reconciled-account record containing buying power, health and positions. Tests prove its positions derive projected exposure and its account state derives portfolio state; no independent position-store input reaches the coordinator. Full local Python suite passed: **158 tests**, plus `compileall`.
- Risk/security: the account record is atomic within its own SQLite store, but the OMS reconciliation row and account-evidence row are still committed by separate connections. If the process fails between them, the coordinator fails closed because no account evidence is present. There is no external broker connection, credential use or live-order path.
- Next highest-priority non-external gap: persist reconciliation and account evidence in the same SQLite transaction, then verify crash/restart behavior at that transaction boundary.

## Cycle 77 evidence

- Objective: introduce an atomic OMS transaction for a reconciliation and its eligible broker account snapshot.
- Files: `src/trade_platform/paper_oms.py`, `src/trade_platform/broker_sync.py`, `tests/test_paper_oms.py`, `tests/test_broker_sync.py`.
- Acceptance evidence: tests prove the new OMS transaction commits a complete reconciliation and its account payload together, makes that payload available only as-of its ingestion time, and records an incomplete reconciliation without an account payload. Broker sync invokes this transaction when account-evidence persistence is configured. Full local Python suite passed: **159 tests**, plus `compileall`.
- Risk/security: the coordinator still reads the compatibility account-evidence store, so end-to-end use of the atomic OMS record and a deliberate interruption/restart test remain unfinished. The code remains paper-only and adds no network or live-order capability.
- Next highest-priority non-external gap: replace the compatibility account-evidence reader with an OMS-backed reader and add interruption/restart coverage proving the coordinator never sees a partial snapshot.

## Cycle 78 evidence

- Objective: make the pre-trade coordinator consume the OMS-atomic account evidence rather than a separate compatibility store.
- Files: `src/trade_platform/portfolio_evidence.py`, `src/trade_platform/pretrade_assessment.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: the OMS-backed account-evidence view resolves only an as-of committed account record and derives both portfolio state and projected exposure from it. The coordinator tests now construct this view directly and continue to reject account, market, execution and projected-exposure overrides. Full local Python suite passed: **159 tests**, plus `compileall`.
- Risk/security: broker sync still mirrors its atomic OMS record into the older compatibility store when configured; that mirror is no longer needed for coordinator consumption and can fail after the atomic commit. Interruption/restart verification of the OMS transaction is still needed. No external broker or live trading path exists.
- Next highest-priority non-external gap: remove the redundant compatibility-store mirror from broker sync and add restart/interruption evidence proving the OMS view never exposes a partial account snapshot.

## Cycle 79 evidence

- Objective: finish the atomic OMS account-evidence migration and verify its durable restart behavior.
- Files: `src/trade_platform/paper_oms.py`, `src/trade_platform/broker_sync.py`, `tests/test_paper_oms.py`, `tests/test_broker_sync.py`.
- Acceptance evidence: broker sync now always writes reconciliation and eligible account evidence through the OMS transaction, with no compatibility-store mirror. Tests prove complete account evidence survives an OMS reopen and incomplete reconciliations remain without an account record. Full local Python suite passed: **160 tests**, plus `compileall`.
- Risk/security: a normal transaction rollback protects the paired OMS rows; the unit suite does not inject process termination during SQLite commit. All execution remains simulated paper-only, with no network-enabled adapter accepted.
- Next highest-priority non-external gap: enrich durable derived exposures with instrument risk classifications/factor metadata, avoiding caller-supplied sector/country/correlation fields in portfolio limits.

## Cycle 80 evidence

- Objective: make the non-price dimensions of derived portfolio exposure come from durable instrument metadata.
- Files: `src/trade_platform/instruments.py`, `src/trade_platform/portfolio_evidence.py`, `tests/test_pretrade_assessment.py`, `tests/test_portfolio_evidence.py`.
- Acceptance evidence: append-only, effective-and-ingested-as-of instrument risk profiles now contain sector, country, correlation cluster, beta, duration and factor loadings. The OMS-backed account-evidence projection consumes those fields rather than caller defaults. Full local Python suite passed: **160 tests**, plus `compileall`.
- Risk/security: profile ingestion is currently local and requires explicit completeness; no provider-fed security master, factor-model calculation or broad historical coverage exists. Missing profile evidence fails the projected-exposure derivation closed.
- Next highest-priority non-external gap: add dedicated point-in-time profile persistence/revision/reopen tests and use these authoritative classifications in portfolio-limit integration scenarios.

## Cycle 81 evidence

- Objective: verify risk-profile revisions obey point-in-time semantics and survive durable storage restart.
- Files: `tests/test_instruments.py`, `src/trade_platform/instruments.py`.
- Acceptance evidence: tests prove a later-effective profile remains unavailable until ingested, then wins the as-of query after reopening SQLite. Full local Python suite passed: **161 tests**, plus `compileall`.
- Risk/security: the profile store is durable and fail-closed when missing, but profiles are still manually supplied local evidence. Security-master/provider ingestion and independently calculated factor models are not present.
- Next highest-priority non-external gap: add an end-to-end portfolio-limit case driven by OMS-derived profile factors/groups, then broaden the instrument metadata ingestion path.

## Cycle 82 evidence

- Objective: prove a portfolio limit consumes OMS-derived, profile-backed factor exposure rather than caller data.
- Files: `tests/test_pretrade_assessment.py`, `src/trade_platform/pretrade_assessment.py`, `src/trade_platform/portfolio_evidence.py`.
- Acceptance evidence: an OMS-account-backed projected exposure with its persisted `market` factor leaves individual risk approval intact but fails the portfolio factor limit. Full local Python suite passed: **162 tests**, plus `compileall`.
- Risk/security: this proves one factor pathway with local evidence; group, beta, duration and multi-instrument limit cases still need comparable end-to-end coverage. No live broker or market data authority is claimed.
- Next highest-priority non-external gap: add multi-instrument group/beta/duration portfolio-limit scenarios from persisted profiles, then address persistent policy versioning.

## Cycle 83 evidence

- Objective: extend end-to-end profile-backed portfolio-limit coverage beyond one factor.
- Files: `tests/test_pretrade_assessment.py`, `src/trade_platform/portfolio_risk.py`, `src/trade_platform/portfolio_evidence.py`.
- Acceptance evidence: OMS-derived persisted sector, beta and duration each independently trigger their configured portfolio limits; no caller-provided exposure classifications are used. Full local Python suite passed: **163 tests**, plus `compileall`.
- Risk/security: these cases currently cover one derived instrument at a time. Multi-instrument aggregation, correlation clusters, country/currency constraints and durable policy-version attribution remain incomplete.
- Next highest-priority non-external gap: add multi-instrument OMS account scenarios proving aggregate group/factor exposure limits and then persist policy versions with every assessment.

## Cycle 84 evidence

- Objective: verify aggregate portfolio grouping uses multiple OMS account positions and persisted profiles.
- Files: `tests/test_pretrade_assessment.py`, `src/trade_platform/portfolio_evidence.py`.
- Acceptance evidence: a persisted QQQ holding and proposed SPY trade aggregate into a country-group limit breach, using OMS account positions, stored quotes and stored instrument profiles. Full local Python suite passed: **164 tests**, plus `compileall`.
- Risk/security: only a small fixture universe is covered. Durable policy versions, broader aggregation scenarios and independently sourced classifications remain incomplete.
- Next highest-priority non-external gap: persist risk and portfolio policy versions with every pre-trade assessment.

## Cycle 85 evidence

- Objective: persist policy-version attribution with durable pre-trade assessments.
- Files: `src/trade_platform/pretrade_assessment.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: assessment records now include risk and portfolio policy version fields, SQLite schema migration supplies defaults for existing stores, and normal assessment persistence/reopen coverage remains green. Full local Python suite passed: **164 tests**, plus `compileall`.
- Risk/security: version identifiers are supplied labels rather than immutable policy documents. A durable policy registry and mandatory non-default version selection remain incomplete.
- Next highest-priority non-external gap: introduce an append-only policy registry and have pre-trade assessment resolve policy versions from it rather than accepting labels.

## Cycle 86 evidence

- Objective: prove explicit policy identifiers, not only schema defaults, persist with a pre-trade decision.
- Files: `tests/test_pretrade_assessment.py`, `src/trade_platform/pretrade_assessment.py`.
- Acceptance evidence: an assessment supplied `risk:2026-01` and `portfolio:2026-01` retains both labels after a SQLite store round trip. Full local Python suite passed: **165 tests**, plus `compileall`.
- Risk/security: identifiers remain caller-supplied labels. Immutable policy documents, approval workflow and pre-trade registry resolution remain absent.
- Next highest-priority non-external gap: implement an append-only policy registry and resolve assessment policy versions from it.

## Cycle 87 evidence

- Objective: establish a durable immutable policy-document registry.
- Files: `src/trade_platform/policy_registry.py`, `tests/test_policy_registry.py`.
- Acceptance evidence: tests prove canonical content digests, duplicate-version rejection, unknown-version rejection and SQLite reopen persistence for approved risk/portfolio policy documents. Full local Python suite passed: **166 tests**, plus `compileall`.
- Risk/security: the registry is not yet wired into assessment resolution and its generic payload documents are not yet converted into executable `RiskPolicy`/`PortfolioRiskPolicy` instances. Live execution remains prohibited.
- Next highest-priority non-external gap: resolve pre-trade policy versions from this registry and fail closed for unknown versions.

## Cycle 88 evidence

- Objective: resolve a registered risk-policy version in pre-trade assessment and fail closed when it is unavailable.
- Files: `src/trade_platform/policy_registry.py`, `src/trade_platform/pretrade_assessment.py`, `tests/test_policy_registry.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: a registry document converts to an executable `RiskPolicy`; an unknown requested risk version rejects before assessment. Full local Python suite passed: **167 tests**, plus `compileall`.
- Risk/security: portfolio policy resolution is still caller-supplied, and the risk registry is optional for compatibility. Mandatory registry use and immutable portfolio-policy resolution remain incomplete.
- Next highest-priority non-external gap: implement portfolio-policy document resolution and make registry-backed policy versions mandatory on the paper pre-trade path.

## Cycle 89 evidence

- Objective: verify registry-backed risk-policy resolution remains regression-safe across the full paper workflow.
- Files: `src/trade_platform/policy_registry.py`, `src/trade_platform/pretrade_assessment.py`, `tests/test_policy_registry.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: known policy documents resolve to executable risk policies, unknown versions fail closed, and durable assessment assertions preserve decision identity and policy versions. Full local Python suite passed: **167 tests**, plus `compileall`.
- Risk/security: portfolio policies are not yet registry-resolved, and registry use remains optional for compatibility. No live execution capability was added.
- Next highest-priority non-external gap: resolve portfolio policy documents and require registry-backed versions for all coordinator decisions.

## Cycle 90 evidence

- Objective: resolve immutable portfolio-policy documents inside the paper pre-trade coordinator.
- Files: `src/trade_platform/policy_registry.py`, `src/trade_platform/pretrade_assessment.py`, `tests/test_policy_registry.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: approved portfolio documents now decode all supported gross, concentration, stress, group, factor, beta, duration, VaR/CVaR and drawdown limits into `PortfolioRiskPolicy`; malformed or incomplete documents reject. Registry-backed assessment resolves both approved policy versions before evaluating an order, while missing portfolio versions reject closed and persist their requested version attribution. Focused policy/pre-trade tests passed (**19 tests**); full local Python suite passed: **170 tests**.
- Risk/security: the registry remains optional to preserve legacy coordinator callers, so a caller can still supply a mutable `PortfolioRiskPolicy` when no registry is configured. No live execution capability was added.
- Next highest-priority non-external gap: remove mutable policy injection from the coordinator's paper-execution path by supplying a mandatory policy registry and approved policy version selection at the composition boundary.

## Cycle 91 evidence

- Objective: make immutable policy selection mandatory for every pre-trade coordinator decision.
- Files: `src/trade_platform/pretrade_assessment.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: `assess_pretrade` now requires a policy registry and explicit risk and portfolio versions, resolves both before checking other inputs, and exposes no `RiskEngine` or `PortfolioRiskPolicy` injection parameter. Unknown versions reject closed. Full local Python suite passed: **171 tests**, after `compileall`.
- Risk/security: an assessment records approved immutable version identifiers, but it does not yet persist the resolved policy-document digests alongside those identifiers. Paper-only execution remains unchanged.
- Next highest-priority non-external gap: persist policy document digests with each assessment so audit consumers can bind a decision to exact reviewed policy content.

## Cycle 92 evidence

- Objective: bind each pre-trade assessment to the exact content of its resolved policy documents.
- Files: `src/trade_platform/pretrade_assessment.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: durable assessments now record risk and portfolio policy SHA-256 digests in addition to immutable versions; schema migration supplies safe empty values to historical rows. Successful registry-backed assessment round-trips both exact digests. Focused policy/pre-trade tests passed (**20 tests**); full local Python suite passed: **171 tests**.
- Risk/security: the registry calculates document digests, but its read path has not yet independently verified the stored digest against stored payload content. All execution remains simulated paper-only.
- Next highest-priority non-external gap: verify policy-document integrity at registry read time and reject tampered payload rows.

## Cycle 93 evidence

- Objective: verify immutable policy content at read time.
- Files: `src/trade_platform/policy_registry.py`, `tests/test_policy_registry.py`.
- Acceptance evidence: registry reads now recompute canonical payload SHA-256 and reject a mismatched stored digest; direct database tampering remains rejected after a SQLite reopen. Focused policy/pre-trade tests passed (**20 tests**); full local Python suite passed: **171 tests**.
- Risk/security: a paper broker submission still receives an in-memory assessment object, so it does not yet prove that the object was durably recorded with verified policy evidence. Live execution remains impossible.
- Next highest-priority non-external gap: require paper submission to verify a durable assessment record and its immutable policy evidence before reaching the broker adapter.

## Cycle 94 evidence

- Objective: make the coordinator-to-paper-broker handoff use durable, integrity-checked policy evidence.
- Files: `src/trade_platform/broker_sync.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: `submit_after_assessment` now requires an assessment store and policy registry, reloads the durable assessment by intent, verifies its identity, and verifies both persisted document hashes against the current integrity-checked registry before using the stored decision. An unpersisted approval never reaches the adapter. Focused broker/pre-trade tests passed (**25 tests**); full local Python suite passed: **172 tests**.
- Risk/security: the older public `submit_after_pretrade` API still accepts standalone risk/portfolio decision objects for legacy callers and test fixtures, bypassing immutable policy provenance. It must be retired or constrained to the same durable assessment contract before this boundary can be considered exclusive.
- Next highest-priority non-external gap: retire the legacy standalone pre-trade submission API and migrate its tests to durable registry-backed assessments.

## Cycle 95 evidence

- Objective: make durable registry-backed assessment the only public paper-submission path.
- Files: `src/trade_platform/broker_sync.py`, `tests/test_broker_sync.py`.
- Acceptance evidence: the public standalone `submit_after_pretrade` method was removed; the OMS transition helper is private and only called after `submit_after_assessment` reloads a durable, integrity-checked assessment. Broker lifecycle, rejection, portfolio-block, amend, fill and reconciliation tests now construct durable policy-bound assessments. Source search finds no legacy submission call sites. Focused broker/pre-trade tests passed (**25 tests**); `compileall` and the full local Python suite passed: **172 tests**.
- Risk/security: durable assessment records retain policy digests but not the full validated execution/input-evidence bundle that led to the decision. Paper-only execution remains enforced.
- Next highest-priority non-external gap: persist and verify the complete pre-trade input-evidence bundle with every assessment for audit and replay.

## Cycle 96 evidence

- Objective: retain the full validated input-evidence bundle in durable pre-trade provenance.
- Files: `src/trade_platform/pretrade_assessment.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: assessments now persist every input-evidence reference, timestamp and projected-exposure digest as canonical JSON; legacy stores migrate with a nullable evidence column, and registry-backed assessment round-trips the exact bundle. `compileall` and the full local Python suite passed: **172 tests**.
- Risk/security: the paper handoff reloads policy evidence but does not yet reject a durable assessment with a missing input-evidence bundle. All execution remains simulated paper-only.
- Next highest-priority non-external gap: make complete persisted input evidence a paper-submission prerequisite.

## Cycle 97 evidence

- Objective: prevent paper submission without retained input provenance.
- Files: `src/trade_platform/broker_sync.py`, `tests/test_broker_sync.py`.
- Acceptance evidence: the paper handoff now rejects any durable assessment that has no input-evidence bundle before OMS creation or adapter submission. Broker workflow fixtures carry durable evidence, and a missing-evidence approval is proved not to reach the adapter. Focused broker/pre-trade tests passed (**26 tests**); full local Python suite passed: **173 tests**.
- Risk/security: assessment rows themselves remain ordinary SQLite data without a content digest, so a direct database modification could alter an assessment and its input references without independent detection. All execution remains simulated paper-only.
- Next highest-priority non-external gap: make durable assessment records content-addressed and reject integrity mismatches before paper submission.

## Cycle 98 evidence

- Objective: detect direct tampering of durable pre-trade assessments.
- Files: `src/trade_platform/pretrade_assessment.py`, `src/trade_platform/broker_sync.py`, `tests/test_pretrade_assessment.py`.
- Acceptance evidence: each assessment now persists a canonical SHA-256 digest across its decision, portfolio result, policy versions/digests and full input-evidence payload. Reads reject digest mismatches, and paper submission maps that failure to a durable-evidence rejection before adapter access. A direct SQLite modification of the stored risk reasons is proved to be blocked. Focused broker/pre-trade tests passed (**27 tests**); `compileall` and full local Python suite passed: **174 tests**.
- Risk/security: a database writer could still alter both an assessment row and its co-located SHA-256 value; this is tamper-evident rather than cryptographically tamper-proof. All execution remains simulated paper-only.
- Next highest-priority non-external gap: add a keyed integrity mechanism with a separately configured secret reference for pre-trade assessment records, while retaining fail-closed behavior when the key is unavailable.

## Cycle 99 evidence

- Objective: cryptographically bind assessment records to a separately supplied integrity key.
- Files: `src/trade_platform/pretrade_assessment.py`, `src/trade_platform/broker_sync.py`, `tests/test_pretrade_assessment.py`, `tests/test_broker_sync.py`.
- Acceptance evidence: the assessment store now writes an HMAC-SHA-256 over each canonical assessment digest when an integrity key is supplied; keyed verification is required at the paper handoff and a missing key fails closed. A restart with a wrong key rejects the assessment, and the broker workflow carries keyed durable evidence. Focused broker/pre-trade tests passed (**28 tests**); `compileall` and full local Python suite passed: **175 tests**.
- Risk/security: the store accepts key bytes from its composition caller, but application configuration does not yet resolve a named secret reference into that key. No key is embedded in production source, and all execution remains simulated paper-only.
- Next highest-priority non-external gap: add configuration-level secret-reference resolution for the assessment integrity key and fail closed when the reference is absent or unavailable.

## Cycle 100 evidence

- Objective: provide a configuration-backed, fail-closed assessment-integrity key path.
- Files: `src/trade_platform/config.py`, `tests/test_config.py`.
- Acceptance evidence: `PlatformConfig` accepts only an explicit `env:NAME` secret reference and creates a keyed assessment store through that reference. Missing, malformed, or empty references reject; no integrity key is stored in source or returned in diagnostics. Focused config/broker/pre-trade tests passed (**32 tests**); `compileall` and full local Python suite passed: **177 tests**.
- Risk/security: the configuration-backed factory exists, but no application composition root yet builds the complete policy registry, assessment store and paper broker service together from durable configuration. Paper-only mode remains enforced.
- Next highest-priority non-external gap: add a paper-runtime composition root that requires the configured integrity reference, durable policy registry and assessment store before exposing paper submission.

## Cycle 101 evidence

- Objective: provide one fail-closed composition root for durable paper execution dependencies.
- Files: `src/trade_platform/paper_runtime.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: `build_paper_runtime` requires a non-memory SQLite path, paper-enabled configuration, a resolvable integrity-key reference, and pre-existing approved risk/portfolio policy versions. It composes the keyed assessment store, immutable policy registry, OMS, broker-event store and guarded broker service against the same durable database; missing secret or unknown policy selection rejects before a runtime is exposed. Focused config/runtime/broker/pre-trade tests passed (**34 tests**); `compileall` and full local Python suite passed: **179 tests**.
- Risk/security: the composition root does not yet compose the full signal/model/quote/execution/account evidence coordinator, so callers still assemble that assessment dependency graph separately. All execution remains simulated paper-only.
- Next highest-priority non-external gap: add a coordinator-facing runtime entry point that binds its required durable evidence stores and selected policy versions before assessment and submission.

## Cycle 102 evidence

- Objective: replace caller-supplied strategy enablement with durable, review-backed authority.
- Files: `src/trade_platform/strategy_promotion.py`, `tests/test_strategy_promotion.py`.
- Acceptance evidence: the promotion ledger now records append-only strategy activation/deactivation events. Activation requires a matching persisted promotion decision with complete evidence and `REVIEW_REQUIRED` status; point-in-time queries use only effective-and-ingested events, and a later explicit deactivation blocks the strategy. Focused promotion tests passed (**3 tests**); `compileall` and full local Python suite passed: **180 tests**.
- Risk/security: the activation authority is now durable but not yet consumed by a coordinator runtime entry point; model selection and stress-scenario selection remain caller-composed. Paper-only execution remains enforced.
- Next highest-priority non-external gap: compose the activation, signal, model, quote, execution and reconciled-account authorities through one runtime-facing assessment path.

## Cycle 103 evidence

- Objective: compose all existing durable coordinator authorities into the paper runtime.
- Files: `src/trade_platform/paper_runtime.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: the runtime now owns the signal, instrument, model, execution-evidence, quote, promotion/activation and OMS-backed reconciled-account authorities alongside policy, assessment, broker-event and OMS stores, all against the same durable database. Focused runtime/promotion tests passed (**5 tests**); full local Python suite passed: **180 tests**.
- Risk/security: this composes the dependencies but does not yet expose an assess-and-submit API because stress scenarios and model selections are not themselves durable runtime authorities. No unsafe convenience path was introduced.
- Next highest-priority non-external gap: add immutable, policy-backed stress scenario selection and evaluate all configured scenarios before enabling a runtime assessment/submission entry point.

## Cycle 104 evidence

- Objective: replace one caller-selected stress test with an immutable reviewed stress suite.
- Files: `src/trade_platform/portfolio_risk.py`, `src/trade_platform/policy_registry.py`, `src/trade_platform/pretrade_assessment.py`, `tests/test_portfolio_risk.py`, `tests/test_policy_registry.py`.
- Acceptance evidence: portfolio policies may now carry a non-empty named `stress_scenarios` suite; the registry resolves it with typed shocks, the evaluator runs every scenario, records every contribution set, blocks each breached scenario by name, and retains the worst loss. Stress results persist inside the content-addressed assessment record. Focused portfolio/policy/pre-trade/broker tests passed (**37 tests**); `compileall` and full local Python suite passed: **181 tests**.
- Risk/security: existing direct coordinator compatibility callers can still supply a scenario; only the runtime is made policy-suite-only. Scenario shocks are manually approved local policy evidence, not calibrated historical models. Paper-only execution remains enforced.
- Next highest-priority non-external gap: bind the reviewed stress suite to runtime startup and replace caller-selected model identity with an approved immutable model selection.

## Cycle 105 evidence

- Objective: bind reviewed stress scenarios and one approved model version into paper runtime startup.
- Files: `src/trade_platform/paper_runtime.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: the runtime now refuses a portfolio policy with no reviewed stress suite and requires its selected model UUID to be present and approved in the durable model registry. Missing, unknown or unapproved model selections fail closed before a runtime is exposed. Focused runtime/portfolio/policy/pre-trade tests passed (**34 tests**); `compileall` and full local Python suite passed: **183 tests**.
- Risk/security: runtime dependencies were composed but assessment and submission still had to be separately orchestrated. Historical-return evidence remains unavailable to any policy that configures VaR/CVaR/drawdown limits, which correctly blocks such a decision. All execution remains simulated paper-only.
- Next highest-priority non-external gap: expose a runtime assessment-and-submission entry point that derives all currently available inputs from its durable authorities.

## Cycle 106 evidence

- Objective: execute the complete existing paper assessment route without caller-supplied market, portfolio, execution, strategy, model, policy or scenario values.
- Files: `src/trade_platform/paper_runtime.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: `PaperRuntime.assess_and_submit` derives provider-attributed quote, OMS-backed account/positions/equity, execution snapshot, input provenance, point-in-time strategy activation, approved startup-selected model and immutable stress suite, then persists the assessment and submits only if it is approved. A full local integration test reaches one simulated acknowledgement; explicit strategy deactivation produces a durable rejection and no additional adapter event. Focused runtime/portfolio/policy/promotion tests passed (**17 tests**); `compileall` and full local Python suite passed: **184 tests**.
- Risk/security: cross-currency equity and missing authoritative evidence fail before assessment; configured historical VaR/CVaR/drawdown limits remain fail-closed because no durable return-history service feeds the runtime yet. All execution remains simulated paper-only.
- Next highest-priority non-external gap: add a durable point-in-time return-history authority so configured historical risk limits can be evaluated rather than always blocking.

## Cycle 107 evidence

- Objective: supply historical portfolio-risk controls from durable, point-in-time evidence.
- Files: `src/trade_platform/return_history.py`, `src/trade_platform/paper_runtime.py`, `tests/test_return_history.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: append-only portfolio return observations now retain account, covered period, return, provider/source reference and ingestion time; as-of reads exclude future periods and delayed ingestion. The runtime owns this store and feeds only its derived return series to the coordinator. Its end-to-end approval test exercises a policy-configured VaR limit and verifies the returned VaR value came from durable history. Focused return-history/runtime/portfolio tests passed (**13 tests**); `compileall` and full local Python suite passed: **185 tests**.
- Risk/security: one return can still be mathematically evaluated, and policies have no explicit observation minimum yet. Return observations are locally injected evidence; no account-performance/provider ingestion adapter exists. All execution remains simulated paper-only.
- Next highest-priority non-external gap: require portfolio policy documents with historical limits to specify a minimum sample size and fail closed below it.

## Cycle 108 evidence

- Objective: prevent undersampled historical risk metrics from authorizing paper execution.
- Files: `src/trade_platform/portfolio_risk.py`, `src/trade_platform/policy_registry.py`, `tests/test_portfolio_risk.py`, `tests/test_policy_registry.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: policies with VaR, CVaR or drawdown limits must now declare `minimum_historical_observations`; malformed registry documents reject, and otherwise-valid short histories produce an explicit blocking reason. Runtime policy evidence includes its required minimum and continues to derive VaR from the durable return store. Focused return-history/runtime/portfolio/policy tests passed (**16 tests**); `compileall` and full local Python suite passed: **186 tests**.
- Risk/security: return observations are still locally injected and have no freshness/window/cadence policy or provider ingestion adapter. Cross-currency portfolio return normalisation is also unavailable and fails earlier in runtime equity derivation. All execution remains simulated paper-only.
- Next highest-priority non-external gap: add policy-bound historical-return freshness/window requirements and a provider adapter contract for account-performance return ingestion.

## Cycle 109 evidence

- Objective: make historical-risk input freshness, horizon and ingestion contract policy-bound.
- Files: `src/trade_platform/portfolio_risk.py`, `src/trade_platform/policy_registry.py`, `src/trade_platform/return_history.py`, `src/trade_platform/paper_runtime.py`, `tests/test_return_history.py`, `tests/test_policy_registry.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: portfolio policy documents with historical controls must now include sample minimum, return-history window and maximum age; incomplete documents reject. Runtime selects exactly the policy window and rejects missing/stale data before assessment. The return store exposes a typed provider ingestion protocol, verifies account/provider/range conformance, and retains append-only source-attributed observations with point-in-time visibility. Focused return-history/policy/runtime tests passed (**10 tests**); `compileall` and full local Python suite passed: **188 tests**.
- Risk/security: return observations are still locally injected or provider-fixture supplied, not connected to a real broker-performance/sandbox adapter. The assessment’s persisted input bundle does not yet bind the exact return observation identities used for VaR/CVaR/drawdown. All execution remains simulated paper-only.
- Next highest-priority non-external gap: add a content-addressed return-history evidence reference to each assessment, then implement a sandbox-compatible account-performance provider adapter.

## Cycle 110 evidence

- Objective: bind the exact historical-return observations used by portfolio risk into durable, signed assessment provenance.
- Files: `src/trade_platform/return_history.py`, `src/trade_platform/pretrade_assessment.py`, `src/trade_platform/paper_runtime.py`, `tests/test_return_history.py`, `tests/test_pretrade_assessment.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: each policy-selected return window now yields a stable SHA-256 reference over its observation IDs, account, covered periods, return values, provider/source references and ingestion timestamps. Runtime assessment binds that reference and latest covered period to the input-evidence payload; the coordinator independently re-derives the window from its durable store, rejects missing or mismatched provenance, and uses only the re-derived returns for VaR/CVaR/drawdown. The reference is persisted in the content-addressed, HMAC-protected assessment record. A caller-supplied loss series is proved unable to alter the resulting VaR, and a forged reference is rejected before assessment. Focused pre-trade/return-history/runtime tests passed (**30 tests**); `compileall` and the full local Python suite passed: **189 tests**.
- Risk/security: the exact decision window is now tamper-evident and broker handoff rechecks the HMAC-protected assessment, but observations are still locally appended or supplied by a provider fixture rather than being fetched from a sandbox broker-performance API. All execution remains simulated paper-only.
- Next highest-priority non-external gap: implement a sandbox-compatible account-performance return provider adapter with configuration, normalized error handling, pagination/retry/rate-limit behavior and provider-health evidence.

## Cycle 111 evidence

- Objective: replace fixture-only account-return construction with a sandbox-compatible account-performance provider adapter.
- Files: `src/trade_platform/return_history.py`, `tests/test_return_history.py`.
- Acceptance evidence: `SandboxAccountPerformanceProvider` is explicitly bound to validated paper-broker configuration, advertises no network capability, and accepts only attributable, timezone-aware, positive NAV marks for its configured account. It requires an exact requested-period opening mark, rejects duplicate/misaligned marks, derives deterministic consecutive return observations with stable IDs and source links, and passes the normal append-only provider-ingestion contract. Focused return-history/runtime tests passed (**9 tests**); `compileall` and the full local Python suite passed: **190 tests**.
- Risk/security: this gives the local simulated-paper adapter an actual performance-ingestion path, but it does not yet support remote provider pagination, retries, rate limiting, or persistent provider-health history. A real broker-performance adapter remains an external credential/API activation boundary; all execution remains simulated paper-only.
- Next highest-priority non-external gap: add a paginated, retrying, health-recording return-provider service with durable ingestion-run provenance and a remote-adapter configuration boundary.

## Cycle 112 evidence

- Objective: make account-return ingestion resilient, paginated and auditable instead of a one-shot provider call.
- Files: `src/trade_platform/return_history.py`, `tests/test_return_history.py`.
- Acceptance evidence: return providers may now expose paged responses; ingestion collects bounded page sequences, detects cursor loops, retries only explicitly transient failures with exponential backoff, and never retries contract/data failures. Every success or failure is recorded durably with provider, account, requested interval, timestamps, count and normalized error; provider health tracks the latest outcome and consecutive failures. The successful retry-and-pagination path is deterministically tested. Focused return-history tests passed (**5 tests**); `compileall` and the full local Python suite passed: **191 tests**.
- Risk/security: remote account-performance APIs still need a provider-specific HTTPS adapter and credential configuration; no live execution path exists. Duplicate source observations remain rejected by the append-only return store, including across ingestion retries.
- Next highest-priority non-external gap: add a credential-reference-gated HTTPS account-performance adapter with normalized HTTP/rate-limit responses, then compose scheduled ingestion into the paper runtime.

## Cycle 113 evidence

- Objective: provide the real remote account-performance adapter path up to the credential boundary.
- Files: `src/trade_platform/return_history.py`, `tests/test_return_history.py`.
- Acceptance evidence: `HttpsAccountPerformanceProvider` accepts only HTTPS provider configuration carrying an `env:` secret reference, never accepts or stores a credential value, and has no order-facing API. It requests a documented paged JSON performance endpoint, parses source-attributed timezone-aware return observations, validates every record, preserves cursors, and normalizes 429/5xx responses as explicitly retryable provider failures. Missing credentials and malformed responses fail closed. Focused return-history tests passed (**6 tests**); `compileall` and the full local Python suite passed: **192 tests**.
- External activation: set the configured environment secret and point `ProviderConfiguration.base_url` at a broker account-performance API implementing the documented paged response contract. No such credential or broker account was used during verification.
- Risk/security: the generic transport currently supports the existing read-only HTTP interface, whose credential reference is intentionally configuration evidence rather than an injected Authorization header. A provider-specific authenticated transport must be selected at deployment; all execution remains simulated paper-only.
- Next highest-priority non-external gap: compose a scheduled/explicit paper-runtime return-ingestion entry point that only accepts these provider boundaries and reports durable health evidence.

## Cycle 114 evidence

- Objective: expose controlled account-return ingestion through the durable paper runtime.
- Files: `src/trade_platform/paper_runtime.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: `PaperRuntime.ingest_return_history` is the runtime-facing, non-executing entry point for account-performance providers. It rejects unsupported capabilities and invalid timestamps, delegates only to the runtime-owned durable return store, and surfaces normalized failures without exposing an OMS transition or broker submit path. Its sandbox integration test derives an actual return from NAV marks, persists it to the shared database, and verifies provider health evidence. Focused runtime tests passed (**6 tests**); `compileall` and the full local Python suite passed: **193 tests**.
- Risk/security: this is an explicit operator/service call rather than a scheduler, so cadence and authorization remain to be bound to the operator control plane. It can only write risk-history evidence; all execution remains simulated paper-only.
- Next highest-priority non-external gap: add a durable, idempotent ingestion schedule/command ledger with operator authorization and runtime health/readiness reporting.

## Cycle 115 evidence

- Objective: make operational return-ingestion commands attributable and replay-safe.
- Files: `src/trade_platform/return_history.py`, `src/trade_platform/paper_runtime.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: runtime ingestion now requires a non-empty actor and idempotency key. The durable return store records command identity, provider/account/request interval, state, result or normalized failure; identical successful commands return their original count without re-fetching or re-writing observations, while payload conflicts and prior failures reject. The runtime integration test proves idempotent replay alongside durable provider-health evidence. Focused runtime tests passed (**6 tests**); `compileall` and the full local Python suite passed: **193 tests**.
- Risk/security: actor identity is an explicit control-plane input and must be authenticated by the API/scheduler caller; the local runtime does not impersonate an operator. Commands still only write historical-risk evidence and never submit orders; all execution remains simulated paper-only.
- Next highest-priority non-external gap: expose operator-authenticated runtime data-health and ingestion-command views through the API/dashboard control plane, then add scheduled cadence policy.

## Cycle 116 evidence

- Objective: make return-ingestion health and provenance visible through the authenticated operator control plane.
- Files: `src/trade_platform/return_history.py`, `src/trade_platform/api.py`, `tests/test_api.py`.
- Acceptance evidence: the return store now provides typed command-history reads. The local API exposes read-only, bearer-token-protected provider-health and account ingestion-evidence views; responses include only operational metadata (never credentials or order controls), and return 503 when no durable return authority is composed. API tests prove authentication is required and the response carries persisted health and actor-attributed command evidence. Focused API tests passed (**8 tests**); `compileall` and the full local Python suite passed: **194 tests**.
- Risk/security: these endpoints inspect existing durable state only. Scheduling/cadence policy and dashboard browser workflow remain separate work; all execution remains simulated paper-only.
- Next highest-priority non-external gap: implement durable cadence policy and due-run evaluation for return ingestion, then present the resulting data-health state in the dashboard with browser verification.

## Cycle 117 evidence

- Objective: make return-history freshness operationally enforceable through durable cadence policy.
- Files: `src/trade_platform/return_history.py`, `tests/test_return_history.py`.
- Acceptance evidence: approved account/provider cadence records now persist interval, grace period, approver and update timestamp. Due-run evaluation is timezone-aware, identifies never-run schedules from policy approval, uses the most recent successful ingestion for subsequent deadlines, and distinguishes merely due from overdue after grace. It only reports work; it never invokes a provider or affects OMS/broker execution. Deterministic cadence timing tests passed (**7 tests**); `compileall` and the full local Python suite passed: **195 tests**.
- Risk/security: cadence updates are durable but not yet exposed as an authenticated policy-management operation; the data-health API does not yet display due/overdue schedules. All execution remains simulated paper-only.
- Next highest-priority non-external gap: add authenticated cadence-management and due/overdue data-health API views, then surface them in the dashboard with browser verification.

## Cycle 118 evidence

- Objective: expose approved return-ingestion cadence policy and due state through the authenticated control plane.
- Files: `src/trade_platform/api.py`, `tests/test_api.py`.
- Acceptance evidence: token-protected API endpoints now create/update account/provider cadence records and return due/overdue schedules; account-specific command/run evidence lives under an unambiguous route. Inputs are bounded and validated, unavailable durable return evidence returns 503, and the endpoints report policy state only—they do not execute ingestion or any broker action. API tests prove unauthorized updates reject and authenticated operators can create a cadence and observe it as due. Focused API tests passed (**9 tests**); `compileall` and the full local Python suite passed: **196 tests**.
- Risk/security: the operator authentication layer currently authorizes a configured bearer token but does not yet map it to an immutable subject, so `approved_by` remains operator-supplied audit metadata. Dashboard presentation and browser E2E evidence remain outstanding; all execution remains simulated paper-only.
- Next highest-priority non-external gap: compose return data-health into the web dashboard and add browser-based workflow verification, while binding audit actors to authenticated identities.

## Cycle 119 evidence

- Objective: bind control-plane audit attribution to authenticated operator identity.
- Files: `src/trade_platform/security.py`, `src/trade_platform/api.py`, `tests/test_api.py`.
- Acceptance evidence: the operator authenticator now resolves a configured immutable subject after bearer-token verification. Protected API dependencies return that subject; audit writes and return-ingestion cadence approvals use it rather than caller-supplied actor/approver fields. An empty subject fails closed. API tests prove a spoofed audit actor is recorded as the authenticated local subject and cadence responses carry that same subject. Focused API tests passed (**9 tests**); `compileall` and the full local Python suite passed: **196 tests**.
- Risk/security: this local bearer-token scheme supports one configured subject; production multi-user identity federation/role mapping remains a deployment integration. Dashboard data-health workflows and browser verification remain outstanding; all execution remains simulated paper-only.
- Next highest-priority non-external gap: surface return data-health and cadence status in the dashboard, then execute browser-based authenticated workflow tests.

## Cycle 120 evidence

- Objective: add a read-only dashboard workspace for durable return-data health.
- Files: `web/app/page.tsx`, `web/app/api/data-health/route.ts`, `web/scripts/verify-dashboard.mjs`.
- Acceptance evidence: the dashboard now has a Return Data Health navigation target, summary state and provenance card. Its server-side proxy forwards only `/data-health/` reads with the server-held operator token; it rejects absent configuration and arbitrary proxy targets, so credentials never reach browser JavaScript and the UI cannot trigger imports or orders. The dashboard’s direct Next production build succeeded, and the Python suite passed (**196 tests**).
- Browser verification: attempted in the in-app browser, but the existing port-3000 process served an older production bundle whose visible DOM lacked the new workspace after reload. This is correctly recorded as **not yet verified** rather than browser evidence for this change. The browser session was finalized without changing user browser state.
- Risk/security: the UI currently shows provider state when configured and a clear unconfigured state otherwise; cadence/due detail is still API-only. A fresh dashboard server instance must be started from this worktree for the required interactive browser test. All execution remains simulated paper-only.
- Next highest-priority non-external gap: run a fresh dashboard instance, execute browser E2E checks for Return Data Health including the unconfigured failure state, then add due/overdue cadence detail to the workspace.

## Cycle 121 evidence

- Objective: obtain real browser-based verification for the Return Data Health dashboard workflow.
- Files: `web/app/page.tsx`, `web/app/api/data-health/route.ts`, `web/scripts/verify-dashboard.mjs`.
- Acceptance evidence: a fresh Next production instance was started from this worktree on port 3001. In the in-app browser, the visible DOM showed the Return Data Health navigation link, `UNCONFIGURED` summary status, explicit missing-provider state, read-only boundary and paper-only disclaimer. The test clicked the unique Data Health link and verified URL `/#data-health`, one Return Data Health heading and one READ ONLY status. The dashboard verifier also passed against that fresh instance, including fail-closed unconfigured risk/data-health proxies; full Python suite passed (**196 tests**).
- Risk/security: this confirms the unconfigured browser failure state and safe navigation. A configured backend/provider browser scenario, cadence due/overdue presentation, and the wider dashboard workflow matrix are still pending. All execution remains simulated paper-only.
- Next highest-priority non-external gap: add due/overdue cadence details to the dashboard’s Return Data Health workspace and verify both configured and failure states through the browser.

## Cycle 122 evidence

- Objective: display durable return-ingestion cadence state in the dashboard.
- Files: `src/trade_platform/return_history.py`, `src/trade_platform/api.py`, `web/app/page.tsx`.
- Acceptance evidence: the store now lists durable cadence records; the protected API returns every schedule together with computed due/overdue state from successful-ingestion evidence. The dashboard reads this only through its server-side allowlisted proxy and displays `CURRENT`, `DUE`, `OVERDUE`, or “No configured cadence,” plus last successful import. `compileall`, full Python suite (**196 tests**) and the Next production build passed. Browser verification against a fresh unconfigured dashboard confirmed the new cadence fields and safe no-schedule state.
- Browser configured-state status: a local fixture FastAPI process was started, but the separately spawned Next process did not inherit the intended runtime configuration and therefore stayed visibly unconfigured. This is **not** claimed as configured browser evidence. The API’s authenticated configured cadence path is covered by tests; the browser harness environment propagation needs correction.
- Risk/security: no dashboard route submits imports or orders. The configured-browser proof and a dashboard view of commands/runs remain incomplete; all execution remains simulated paper-only.
- Next highest-priority non-external gap: make dashboard runtime configuration explicit and testable (not implicit inherited environment), then rerun configured due/overdue browser workflows.

## Cycle 123 evidence

- Objective: make dashboard return-data settings server-runtime configuration rather than build-time values.
- Files: `web/app/page.tsx`.
- Acceptance evidence: the dashboard now reads return-data settings through Node’s server environment binding, avoiding direct build-time `process.env.NAME` substitution. The Next production build succeeded and the full Python suite passed (**196 tests**). Repeated local configured-browser harness attempts remained visibly unconfigured despite explicit detached-process environment maps, while the unconfigured fallback continued to render safely.
- Verification status: runtime-configured browser evidence is still **not achieved**. The current harness does not reliably propagate environment values into detached Next processes, so it cannot prove the configured state. This is a test-environment limitation, not a claim that the production configuration path is verified.
- Risk/security: no secret is rendered or logged, and the failure mode remains unconfigured/read-only. A deployment-controlled process supervisor or a testable configuration file/launch contract is needed to close configured-browser verification.
- Next highest-priority non-external gap: add a non-secret, deployment-managed dashboard configuration manifest or launch contract that is observable in tests, then rerun configured due/overdue browser workflows.

## Cycle 124 evidence

- Objective: replace the investment module's fixture-only thesis records with a durable, source-aware research and review workflow.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`.
- Acceptance evidence: append-only source-backed facts preserve observed, available and ingestion timing, source references and revisions; point-in-time reads exclude not-yet-available revisions. Finite-horizon DCF research records require visible source facts and retain their assumptions, while deterministic metric expectations produce explicit drift findings (including missing-data findings). Recommendations and review decisions are append-only and were verified after SQLite reopen. Focused investment tests passed (**7 tests**); `compileall` and the full local Python suite passed: **199 tests**.
- Risk/security: valuation is explicitly transparent research evidence, not a price target or an order path. It accepts no credentials and cannot interact with active-trading/OMS code. Company-fact ingestion, portfolio holdings, separate investment budgets and a read-only operator workspace remain absent.
- Next highest-priority non-external gap: add the non-secret, deployment-managed dashboard configuration manifest/launch contract and then rerun configured due/overdue browser workflows; afterward bind authoritative fundamental facts to investment research records.

## Cycle 125 evidence

- Objective: make the dashboard data-health configuration explicit, non-secret and browser-verifiable.
- Files: `web/app/dashboard-config.ts`, `web/dashboard.config.example.json`, `web/.gitignore`, `web/app/page.tsx`, `web/app/api/data-health/route.ts`.
- Acceptance evidence: the dashboard now loads a deployment-owned ignored manifest at request time. It accepts API/provider/account settings and only a token environment-name or absolute mounted-secret-file reference; it rejects malformed documents, non-local HTTP endpoints, invalid references and arbitrary proxy targets. A fresh local authenticated FastAPI fixture plus a mounted fixture-token file drove the configured browser scenario without putting a token in the manifest or browser. The in-app browser rendered `HEALTHY`, `fixture-provider`, `OVERDUE`, and the recorded last import, then clicked the unique Data Health link and confirmed `/#data-health`, one Return Data Health heading and one READ ONLY marker. Temporary fixture files/processes were removed afterward. A fresh unconfigured instance passed `verify-dashboard.mjs`, confirming the default remains fail-closed. The direct Next production build also passed.
- Risk/security: server proxy configuration never reaches browser JavaScript; unavailable/invalid configuration returns 503 and an unreachable configured backend returns 502. This verifies only the read-only return-data workspace—not dashboard authentication or operational workflows—and does not authorize imports or orders.
- Next highest-priority non-external gap: bind authoritative point-in-time fundamental facts to investment research records and expose their read-only thesis/review history; continue replacing static dashboard sections with authenticated operator workflows.

## Cycle 126 evidence

- Objective: make investment valuation and thesis-drift inputs derive from the authoritative point-in-time fundamental ledger.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`.
- Acceptance evidence: fundamental materialization selects only filing/effective/ingestion-visible records from `SQLiteFundamentalStore`, creates deterministic investment-fact identities from provider/source/revision and reporting period, and retains the original value, unit and availability timing. The integration test proves an investment workflow sees the initial filing before its revision and the revision after its ingestion; its valuation/drift consumer then uses that source-bound evidence. Focused investment tests passed (**8 tests**); `compileall` and full local Python suite passed: **200 tests**.
- Risk/security: this is an evidence-copy boundary, not a data-provider activation or order path. Replaying the same materialization currently rejects the duplicate append rather than treating it as a scheduled idempotent command; a read-only investment API/UI and richer issuer analytics remain absent.
- Next highest-priority non-external gap: expose read-only, authenticated investment thesis/review history and make fundamental materialization idempotent and operator-attributable before scheduling it.

## Cycle 127 evidence

- Objective: expose investment decision history through the protected operator control plane without adding a write or execution action.
- Files: `src/trade_platform/investments.py`, `src/trade_platform/api.py`, `tests/test_api.py`.
- Acceptance evidence: `GET /investments/theses/{thesis_id}` requires an operator bearer token, accepts a timezone-aware `as_of` timestamp, returns only the ledger's thesis, point-in-time-visible facts, transparent valuation result/provenance, bounded recommendation record, and append-only review/drift history. Unknown/unavailable evidence fails closed; no POST route exists. The API integration test exercises authenticated reading of source-bound facts, a valuation and a drift review, rejects anonymous access, and proves POST receives 405. Focused API tests passed (**10 tests**), investment tests passed (**8 tests**), and `compileall` plus the full local Python suite passed: **201 tests**.
- Risk/security: the route is operator-protected and read-only; decimal values are serialized as strings to preserve financial precision. It does not provide a dashboard UI, create recommendations, alter a thesis, trigger materialization, or interact with OMS/broker code.
- Next highest-priority non-external gap: make fundamental materialization idempotent and operator-attributable before adding any scheduler or dashboard view; then add source-backed quality/growth/balance-sheet analytics.

## Cycle 128 evidence

- Objective: make the fundamental-to-investment evidence boundary replay-safe and attributable before it can be operationalized.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`, `tests/test_pretrade_assessment.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: authorized materialization requires a non-empty operator identity, idempotency key, instrument, source fact names and timezone-aware as-of timestamp. Its durable command ledger binds actor, input payload and emitted deterministic fact IDs; an identical successful replay returns precisely those stored facts, while a changed actor/input under the same key rejects. The focused investment suite passed (**9 tests**); `compileall` and the full local Python suite passed: **202 tests**. The full-suite run also exposed existing wall-clock session assumptions, which were replaced with a fixed valid simulated timestamp so the regression result is repeatable.
- Risk/security: the command only copies point-in-time-visible fundamental evidence and never initiates a provider call, alters a thesis, creates a recommendation, or touches active-trading/OMS code. It is currently a library/service boundary rather than an authenticated API or scheduler; failed commands are rolled back and therefore not yet retained as operational error history.
- Next highest-priority non-external gap: expose this command through a protected operator API with failure evidence, then add source-backed quality/growth/balance-sheet analytics and a read-only investment workspace.

## Cycle 129 evidence

- Objective: expose attributable fundamental materialization as an authenticated operator action and retain source failures as auditable evidence.
- Files: `src/trade_platform/investments.py`, `src/trade_platform/api.py`, `tests/test_investments.py`, `tests/test_api.py`.
- Acceptance evidence: `POST /investments/fundamental-materializations` uses the authenticated subject rather than caller-supplied actor metadata, materializes only point-in-time-visible fundamental facts, and provides an idempotent replay response. `GET /investments/fundamental-materializations/{instrument_id}` exposes command state and emitted fact IDs to authenticated operators. A failing source read is retained as a `FAILED` command with local error evidence while the public endpoint returns a generic 502. API tests verify anonymous rejection, authenticated attribution, replay safety, protected history and failure behavior. Focused API tests passed (**12 tests**); `compileall` and the full local Python suite passed: **204 tests**.
- Risk/security: this is the sole protected materialization command path but still only copies existing fundamental evidence; it cannot query an external provider itself, amend research decisions or create orders. Internal error strings are held in the protected durable history rather than exposed in the 502 response.
- Next highest-priority non-external gap: calculate and persist source-backed quality, growth and balance-sheet analytics from materialized point-in-time facts, then expose them through the existing read-only investment history route.

## Cycle 130 evidence

- Objective: add durable, source-bound growth, quality and balance-sheet analytics to investment research.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`.
- Acceptance evidence: analytics require two visible revenue periods plus visible net income, free cash flow, total debt, cash and equity in one unit. They deterministically calculate revenue growth, net margin, free-cash-flow margin, debt-to-equity and net debt; every output retains all seven input fact IDs and persistence rejects unavailable source history. Focused investment tests passed (**10 tests**); `compileall` and full local Python suite passed: **205 tests**.
- Risk/security: the metrics are transparent research evidence—not ranking scores, price targets, or execution instructions. Missing/mixed-unit/zero-denominator inputs fail closed. Analytics persistence exists but is not yet included in the protected history API or operator UI.
- Next highest-priority non-external gap: expose persisted analytics through the authenticated thesis-history response, then add source-backed investment themes, macro sensitivity and portfolio holdings/budgets.

## Cycle 131 evidence

- Objective: include persisted fundamental analytics in the operator-visible thesis history without adding a write action.
- Files: `src/trade_platform/investments.py`, `src/trade_platform/api.py`, `tests/test_api.py`.
- Acceptance evidence: thesis-history reads now return every analysis available at the requested as-of time, with decimal-preserving growth, margin, leverage and net-debt fields plus all source fact IDs. The API integration test verifies analytics appear alongside the source fact, valuation and review history. Focused API tests passed (**12 tests**); `compileall` and the full local Python suite passed: **205 tests**.
- Risk/security: analytics remain read-only, point-in-time bounded research evidence. No score-based trade decision, provider call, recommendation write, broker control or order path was added.
- Next highest-priority non-external gap: build a real read-only investment workspace over the protected history endpoint, with browser verification; then add themes, macro sensitivity, holdings and separate investment budgets.

## Cycle 132 evidence

- Objective: replace the static investment card with a server-backed read-only thesis workspace.
- Files: `web/app/page.tsx`, `web/app/dashboard-config.ts`, `web/app/api/investments/route.ts`, `web/dashboard.config.example.json`.
- Acceptance evidence: a deployment manifest can now name an investment thesis UUID; the server component requests only its protected history through a separate allowlisted proxy. The workspace shows configured instrument, thesis, analytics and latest review, or an explicit “No investment thesis configured” state. It has no forms, mutations, token exposure, broker action or order path. Direct Next production build and the existing dashboard fail-closed verifier passed.
- Verification status: configured investment browser evidence remains pending. The existing browser evidence continues to cover only Return Data Health; this is not claimed as an investment E2E result.
- Next highest-priority non-external gap: run configured and unconfigured browser workflows for the investment workspace, then add themes, macro sensitivity, holdings and separately budgeted investment portfolio records.

## Cycle 133 evidence

- Objective: obtain real configured browser evidence for the investment workspace.
- Acceptance evidence: a fresh local authenticated fixture and mounted fixture-token file drove the ignored deployment manifest without exposing a token in browser code. The in-app browser clicked the unique Investments link, reached `/#investment`, and observed one Investment Workspace heading, `US:NASDAQ:ACME`, revenue growth `0.2`, and the read-only boundary. Temporary fixture/config/token files and their local processes were removed afterward.
- Risk/security: this proves only the configured read path. The workspace has no mutation or execution action; browser coverage for the wider investment workflow remains incomplete.
- Next highest-priority non-external gap: add source-backed themes, macro sensitivity, holdings and separately budgeted investment portfolio records.

## Cycle 134 evidence

- Objective: establish a distinct long-term investment holdings and budget boundary.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`.
- Acceptance evidence: investment portfolio policies record a distinct portfolio ID, base currency, total budget, single-name limit and approval. Holdings require that approved investment policy and carry a source reference and observation time; a holding cannot be recorded against an unconfigured portfolio. Focused investment tests passed (**11 tests**) and the full local Python suite passed: **206 tests**.
- Risk/security: this is a separate local investment ledger; it has no adapter, broker account, OMS, execution, or active-trading budget linkage. Current holdings are append-only snapshots and do not yet calculate aggregate exposure, performance, themes or macro sensitivity.
- Next highest-priority non-external gap: add aggregate investment exposure/rebalance checks plus source-backed theme and macro-sensitivity records, then expose the separate portfolio view read-only.

## Cycle 135 evidence

- Objective: enforce investment-only aggregate budget and single-name exposure limits.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`.
- Acceptance evidence: the investment ledger derives an as-of aggregate holding value and blocks a separate long-term portfolio when its own budget or single-name weight limit is breached. The focused investment suite passed (**11 tests**) and the full local Python suite passed: **206 tests**.
- Risk/security: this assessment reads only investment holdings and investment policy; it is not connected to paper OMS, active risk reservations, broker accounts or orders. A subsequent correction now joins every instrument to its latest eligible holding snapshot; performance reporting, themes and macro sensitivity remain absent.
- Next highest-priority non-external gap: correct historical holding selection, add source-backed themes and macro sensitivity, then expose the separate portfolio assessment read-only.

## Cycle 136 evidence

- Objective: add source-backed investment theme exposure and macro sensitivity evidence.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`.
- Acceptance evidence: append-only theme exposures require a bounded exposure, observed time and source reference; macro sensitivities require a finite value, macro-series identity, observed time and source reference. Focused investment tests passed (**12 tests**); `compileall` and the full local Python suite passed: **207 tests**.
- Risk/security: these are manually sourced evidence records, not a theme-discovery engine, causal model, allocation signal or execution control. They remain separate from active-trading assets and budget/OMS paths.
- Next highest-priority non-external gap: expose the separate portfolio, theme and macro evidence read-only, then add attributable provider adapters and richer investment performance/rebalance decision history.

## Cycle 137 evidence

- Objective: expose the separate long-term portfolio, policy assessment, theme and macro records read-only to authenticated operators.
- Files: `src/trade_platform/investments.py`, `src/trade_platform/api.py`, `tests/test_api.py`.
- Acceptance evidence: `GET /investments/portfolios/{portfolio_id}` requires the operator token and returns only the investment-specific policy, as-of assessment, theme evidence and macro sensitivities. The API test rejects anonymous access and proves a 100% holding is blocked against an 80% single-name limit while returning its source-backed theme. Focused API tests passed (**13 tests**) and the full local Python suite passed: **208 tests**.
- Risk/security: the endpoint is read-only and has no OMS, broker or execution dependency. It does not yet return holding rows, calculate performance, retain rebalance decision history, or use provider adapters for themes/macro evidence.
- Next highest-priority non-external gap: add append-only investment rebalance decision and performance records, then expose holding rows and decision history through the protected portfolio view.

## Cycle 138 evidence

- Objective: record investment rebalances as durable, evidence-bound committee decisions.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`.
- Acceptance evidence: an append-only rebalance decision requires an existing investment-only portfolio policy, timestamp, named approver, rationale, non-empty evidence list, and bounded target weights. The focused investment suite passed (**13 tests**) and the full local Python suite passed: **209 tests**.
- Risk/security: a decision records intent only; it has no order submission, broker, OMS or active-trading risk path. Performance snapshots and protected decision-history retrieval are still absent.
- Next highest-priority non-external gap: add investment performance snapshots and expose holdings/rebalance history through the protected portfolio endpoint.

## Cycle 139 evidence

- Objective: capture separate long-term investment performance without using paper-trading P&L.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`.
- Acceptance evidence: append-only performance snapshots require an existing investment-only portfolio policy and retain as-of NAV, cumulative return and source reference. Focused investment tests passed (**14 tests**); `compileall` and the full local Python suite passed: **210 tests**.
- Risk/security: snapshots are local source-attributed records only; they are not broker reconciliation or execution performance. Portfolio history does not yet expose snapshots, holdings or rebalance decisions.
- Next highest-priority non-external gap: expose holdings, rebalance decisions and performance snapshots through the protected portfolio history route.

## Cycle 140 evidence

- Objective: expose the separated investment portfolio’s holdings, committee decisions and performance history through its authenticated read-only view.
- Files: `src/trade_platform/investments.py`, `src/trade_platform/api.py`, `tests/test_api.py`.
- Acceptance evidence: `GET /investments/portfolios/{portfolio_id}` returns as-of policy assessment, latest eligible holdings, theme and macro evidence, approved rebalance decisions and source-attributed performance snapshots. The anonymous request is rejected and the operator response is asserted for all history classes. Focused API tests passed (**13 tests**) and the full local Python suite passed: **210 tests**.
- Risk/security: the route remains read-only and has no broker, OMS, order or active-trading risk dependency. It is portfolio-separated but the evidence feed is still manual and the dashboard proxy has not yet exposed this route.
- Next highest-priority non-external gap: bind rebalance targets to the approved portfolio limit, then provide attributable provider adapters and richer company research records.

## Cycle 141 evidence

- Objective: make investment committee rebalance proposals obey the approved single-name allocation limit before they can enter the decision ledger.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`.
- Acceptance evidence: an otherwise valid, evidence-bound rebalance is rejected when any target weight exceeds `InvestmentPortfolioPolicy.maximum_single_weight`; a compliant proposal persists. Focused investment tests passed (**14 tests**), `compileall` passed, and the full local Python suite passed: **210 tests**.
- Risk/security: this is a deterministic guard on investment decision records only. It does not submit orders, change holdings, bypass committee approval, or touch the paper OMS/broker paths. Cross-checking performance against custody and provider-backed investment research remain outstanding.
- Next highest-priority non-external gap: add attributable provider adapters for investment evidence, then persist complete company research cases, catalysts, invalidation conditions and replacement candidates.

## Cycle 142 evidence

- Objective: persist complete, evidence-bound company research cases alongside an existing investment thesis.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`.
- Acceptance evidence: a versioned company research record requires an existing matching thesis and records bull/base/bear cases, catalysts, invalidation conditions, position-sizing rationale, replacement candidates and evidence IDs. Focused investment tests passed (**15 tests**), `compileall` passed, and the full local Python suite passed: **211 tests**.
- Risk/security: the record is append-only local research only and cannot create an order, alter holdings or bypass investment policy. Provider ingestion, decision-history presentation and automated thesis drift remain unfinished.
- Next highest-priority non-external gap: add attributable provider adapters for investment evidence and expose company research history read-only.

## Cycle 143 evidence

- Objective: expose point-in-time company-research cases through the authenticated thesis history and existing server-side dashboard proxy.
- Files: `src/trade_platform/investments.py`, `src/trade_platform/api.py`, `web/app/page.tsx`, `tests/test_api.py`.
- Acceptance evidence: a thesis response returns only company records with `as_of` no later than the requested timestamp, including bull/base/bear cases, invalidation conditions, replacement candidates and evidence IDs. The operator dashboard renders the latest case in its read-only Investment Workspace. Focused API/investment tests passed (**28 tests**), the complete local Python suite passed (**211 tests**), compilation passed, and the direct installed Next production build passed. The package-manager wrapper remains blocked by the pre-existing ignored `sharp` build-script policy; no package policy was changed.
- Risk/security: the proxy remains allowlisted to thesis reads and keeps the operator token server-side. Company records cannot create orders or alter holdings. Browser interaction evidence is still pending.
- Next highest-priority non-external gap: add normalized provider adapters for investment source evidence, then run a configured browser workflow.

## Cycle 144 evidence

- Objective: replace manual-only investment evidence with a normalized, provenance-preserving provider ingestion architecture.
- Files: `src/trade_platform/investment_providers.py`, `src/trade_platform/investments.py`, `tests/test_investment_providers.py`.
- Acceptance evidence: the contract advertises capabilities and credential references without accepting credential values; validates fact identities/UTC timestamps; supports bounded retry, pagination, cache-aware fallback, provider health, deterministic source IDs and idempotent persistence. Tests prove retry/backoff, health degradation, cached-good-provider selection, selected-provider provenance, pagination and rejection of not-yet-available data. Focused provider/investment/API tests passed (**30 tests**) and the complete local Python suite passed (**213 tests**); compilation passed.
- Risk/security: this layer has no broker or execution access and never stores credentials. The included adapter is deterministic fixture data; production activation still needs a legally configured public or paid source transport and accepted provider terms.
- Next highest-priority non-external gap: implement a configured public/paid investment source transport, expose investment portfolio history in the dashboard, and verify the complete configured workspace through browser E2E.

## Cycle 145 evidence

- Objective: expose the separated long-term portfolio in the existing server-side, read-only operator dashboard.
- Files: `web/app/dashboard-config.ts`, `web/app/api/investments/route.ts`, `web/app/page.tsx`, `scripts/serve_dashboard_fixture.py`.
- Acceptance evidence: deployment configuration can select an investment portfolio ID; the server-only proxy strictly allowlists that portfolio ID path alongside UUID thesis paths; and the workspace renders policy state, aggregate value, latest NAV/return, holdings and latest rebalance rationale without client-side credentials. The deterministic local fixture service prepares this exact paper-safe data boundary for browser E2E. The full local Python suite passed (**213 tests**), `compileall` passed, and the direct Next production build passed.
- Risk/security: the new target grammar rejects arbitrary backend URLs and preserves the existing token-only server path. It adds no mutation route, broker path, order capability or live-trading configuration. An attempted local configured E2E launch was blocked by the desktop process policy when passing a test operator token to a spawned dashboard process; the fixture server was stopped cleanly. Browser verification remains a required open action.
- Next highest-priority non-external gap: run the configured dashboard browser E2E through an approved local launch path, and add a legally configured public/paid investment source transport beyond the fixture adapter.

## Cycle 146 evidence

- Objective: execute the configured, read-only investment workspace through a real local browser rather than a build or HTTP-only check.
- Files: `scripts/serve_dashboard_fixture.py`, `web/app/dashboard-config.ts`, `web/app/api/investments/route.ts`, `web/app/page.tsx`.
- Acceptance evidence: the browser opened the local dashboard under a disposable server-side token-file configuration, followed the **Investments** navigation link, and observed the fixture thesis’s bull/base/bear case, invalidation, replacement candidate, separately bounded portfolio assessment, holding, performance snapshot and rebalance rationale. The interactive result included `#investment`, one visible Investment Workspace heading, and the expected configured text. Fixture processes and temporary token/config files were removed afterward.
- Risk/security: the test used only a disposable local fixture token, a paper-safe API app and read-only routes; no real credential, provider, broker, order, or live-trading path was used. This E2E covers the investment read workflow only, not the remaining dashboard workflows.
- Next highest-priority non-external gap: implement a configured public/paid investment source transport and automated investment review/thesis-drift scheduling, then extend browser E2E to the remaining required workflows.

## Cycle 147 evidence

- Objective: provide a production-configurable HTTPS investment evidence adapter up to the credential boundary.
- Files: `src/trade_platform/investment_providers.py`, `tests/test_investment_providers.py`.
- Acceptance evidence: the JSON adapter requires HTTPS configuration and recorded terms acceptance, advertises only a secret reference, enforces pacing and bounded retry, follows pagination, normalizes offset timestamps to UTC, and rejects non-HTTPS source provenance. Focused provider tests passed (**4 tests**); the full local Python suite passed (**215 tests**) and compilation passed. No provider credential or network request was fabricated.
- Risk/security: a deployment-owned transport must resolve the secret reference; the adapter receives neither secret value nor broker/execution capability.

## Cycle 148 evidence

- Objective: make approved investment review cadence and deterministic thesis-drift checks durable and runnable.
- Files: `src/trade_platform/investments.py`, `tests/test_investments.py`.
- Acceptance evidence: schedules require a matching thesis, approver, cadence and bounded expectations; due schedules produce and persist a deterministic missing/breached-fact drift assessment then advance their next due time. Focused investment/provider tests passed (**20 tests**); the full local Python suite passed (**216 tests**) and compilation passed.
- Risk/security: scheduled drift is research evidence only—it cannot change a thesis, allocation, holding, order or broker state. Operator API/history exposure and alerts are still absent.

## Cycle 149 evidence

- Objective: make scheduled thesis-drift evidence auditable by authenticated operators at the same point-in-time boundary as the thesis.
- Files: `src/trade_platform/investments.py`, `src/trade_platform/api.py`, `tests/test_api.py`.
- Acceptance evidence: `GET /investments/theses/{id}` returns the approved cadence/expectations/next due time and only scheduled drift runs assessed no later than requested `as_of`, with checked fact IDs, breaches, original schedule time and deterministic detection flag. Anonymous access remains rejected. Focused API/investment tests passed (**29 tests**), the full local Python suite passed (**216 tests**) and compilation passed.
- Risk/security: this is read-only research audit evidence. Scheduled execution still has no allocation, broker, order, OMS or live-trading authority. Alert delivery and dashboard display remain absent.
- Next highest-priority non-external gap: display schedule/drift status in the read-only workspace, then add operator-safe review alerts and source activation runbook coverage.

## Cycle 150 evidence

- Objective: render the approved review cadence and latest scheduled drift result in the read-only investment workspace.
- Files: `web/app/page.tsx`.
- Acceptance evidence: the configured thesis panel now shows the next scheduled review and clearly distinguishes no scheduled assessment from detected breaches and a no-drift result. The direct installed Next production build passed.
- Risk/security: this is server-rendered presentation of the protected thesis response; it carries no client token and has no mutation/execution action. Browser re-verification should accompany the next configured dashboard fixture run.
- Next highest-priority non-external gap: add operator-safe review alert records and document/verify the configured source activation boundary.

## Cycle 151 evidence

- Objective: turn scheduled thesis drift into an auditable operator alert without granting research any execution capability.
- Files: `src/trade_platform/investments.py`, `src/trade_platform/operational_alerts.py`, `src/trade_platform/api.py`, `tests/test_investments.py`, `tests/test_api.py`.
- Acceptance evidence: a due, breached drift assessment opens a deduplicated `investment_review/THESIS_DRIFT_DETECTED` warning keyed to its thesis. `GET /alerts` is authenticated and `POST /alerts/{id}/acknowledge` records the authenticated operator transition. Focused investment/alerts/API tests passed (**33 tests**), the full local Python suite passed (**218 tests**) and compilation passed.
- Risk/security: alerts are local evidence and acknowledgement only; they cannot modify a thesis, allocation, portfolio, order, broker or active-trading risk state. External notification delivery and alert dashboard browser coverage remain unfinished.
- Next highest-priority non-external gap: document a provider activation procedure and add browser E2E for alert visibility/failure states.

## Cycle 152 evidence

- Objective: display local operator alerts through the dashboard without exposing an operator token or turning alert review into an execution action.
- Files: `web/app/api/alerts/route.ts`, `web/app/page.tsx`, `scripts/serve_dashboard_fixture.py`.
- Acceptance evidence: the server-only alerts proxy uses deployment configuration and the operator token-file resolver, fails closed when unconfigured, and calls only `/alerts`. In browser E2E with a disposable local fixture it rendered one active `WARNING: THESIS_DRIFT_DETECTED` alert, then the user-facing **Audit** navigation led to `#audit` with a visible Audit Center heading and alert text. The temporary config/token and local servers were removed after verification. Full local Python regression remained **218 tests**; direct Next build passed.
- Risk/security: dashboard alerts are read-only, with no client credential, acknowledgement mutation, broker, OMS or execution path. External alert delivery and alert acknowledgement browser UI remain absent.
- Next highest-priority non-external gap: document and verify a configured source activation boundary, then provide lawful public-data integration and broaden dashboard E2E workflows.

## Cycle 153 evidence

- Objective: provide a lawful public investment-fundamental source adapter and an exact activation/rollback procedure without supplying a credential or making unverified live-provider claims.
- Files: `src/trade_platform/investment_providers.py`, `tests/test_investment_providers.py`, `docs/INVESTMENT_EVIDENCE_PROVIDER_RUNBOOK.md`.
- Acceptance evidence: `SecCompanyFactsProvider` accepts only explicit canonical-ID-to-CIK and reviewed metric-to-GAAP-concept mappings, requires terms acceptance and an identifying User-Agent, uses the fixed HTTPS SEC Company Facts host, applies pacing/retry, and conservatively makes date-only filing data visible at the following UTC midnight. Tests prove terms gating, 429 backoff, source identity and timestamp handling; focused provider tests passed (**5 tests**) and the full local Python suite passed (**219 tests**) with compilation. The runbook records exact configuration, first-ingestion, failure/rollback and external activation checks.
- Risk/security: no external SEC request, credential, broker or execution path was used. A real deployment still needs an authorized operator to confirm current SEC conditions and provide its monitored User-Agent; paid providers additionally need licensed secret-manager transport.
- Next highest-priority non-external gap: add source-health/provider alerting, then implement attributable theme discovery and broader operator workflow E2E.

## Cycle 154 evidence

- Objective: make theme discovery transparent, deterministic and attributable rather than relying only on manually entered theme exposure.
- Files: `src/trade_platform/investments.py`, `src/trade_platform/api.py`, `web/app/page.tsx`, `tests/test_investments.py`, `tests/test_api.py`.
- Acceptance evidence: reviewed versioned theme rules match only explicit phrases in persisted company-research cases/catalysts, calculate a bounded matched-phrase score, and persist a deterministic discovery ID with source company-record ID and its evidence IDs. Reruns are idempotent. The protected thesis history and dashboard disclose theme, score, matched phrases and rule version. Focused API/investment tests passed (**32 tests**), full Python regression passed (**220 tests**), compilation passed, and the direct Next production build passed.
- Risk/security: this is a transparent keyword baseline for research navigation, not causal inference, a portfolio exposure estimate, an allocation signal or an execution control. It cannot place orders or alter investment/trading capital.
- Next highest-priority non-external gap: add provider health alerts and broaden browser E2E across remaining required operator workflows.

## Cycle 155 evidence

- Objective: make investment-provider health failures durable and operator-visible rather than retaining health only in memory.
- Files: `src/trade_platform/investment_providers.py`, `src/trade_platform/operational_alerts.py`, `tests/test_investment_providers.py`.
- Acceptance evidence: monitored provider names produce a deduplicated `investment_provider/HEALTH_UNAVAILABLE` warning for missing or failed observations, retaining checked time, reason and failure count; the alert resolves only after an explicit healthy health-registry observation. Focused provider/alert tests passed (**8 tests**), the full local Python suite passed (**221 tests**) and compilation passed.
- Risk/security: health alerts are research-operations evidence only and neither trigger fallback automatically nor influence trading, allocation, broker, order or risk limits. Health registry persistence, external delivery and real scheduled monitoring remain unfinished.
- Next highest-priority non-external gap: expose monitored health in operator workflows and broaden E2E coverage for remaining dashboard requirements.

## Cycle 156 evidence

- Objective: retain investment-provider health across process restart so failure alerting is not limited to the current process.
- Files: `src/trade_platform/investment_providers.py`, `tests/test_investment_providers.py`.
- Acceptance evidence: append-only SQLite health observations preserve provider, check time, health state, reason and failure count. A restarted monitor reads the durable latest failed observation and opens the same provider-health alert; focused provider tests passed (**7 tests**), the full local Python suite passed (**222 tests**) and compilation passed.
- Risk/security: persistence contains no provider credential or market fact. It does not run a scheduler, perform network calls, change provider selection, or affect investment/trading execution.
- Next highest-priority non-external gap: establish an explicit provider-health monitoring cadence/job contract and broaden browser E2E across remaining operator workflows.

## Cycle 157 evidence

- Objective: define approved investment-provider health cadence and overdue detection from durable observations.
- Files: `src/trade_platform/investment_providers.py`, `tests/test_investment_providers.py`.
- Acceptance evidence: SQLite persists provider interval, grace period and approver; due/overdue status derives deterministically from the latest health observation, with a distinct `HEALTH_CADENCE_OVERDUE` alert that resolves after a current observation. Focused provider tests passed (**8 tests**), the full local Python suite passed (**223 tests**) and compilation passed.
- Risk/security: cadence is a non-executing job contract only. It does not launch a process, call a provider, manage credentials, choose fallback, alter capital, or touch broker/order/risk systems.
- Next highest-priority non-external gap: wire an external scheduler/worker to this contract and broaden real browser E2E across remaining operator workflows.

## Cycle 158 evidence

- Objective: implement the non-executing provider-health monitor job behind the approved cadence contract.
- Files: `src/trade_platform/investment_providers.py`, `tests/test_investment_providers.py`.
- Acceptance evidence: the job runs checks only for due providers, captures failures as a fixed non-secret reason, persists health, opens/resolves health alerts, and skips non-due work. Tests prove failure, no premature repeat, recovery and alert resolution; focused provider tests passed (**9 tests**), the full local Python suite passed (**224 tests**) and compilation passed.
- Risk/security: the scheduler calls an injected check callback only; its deployment owns any transport/credential. The job has no broker, OMS, order, allocation, capital, or live-trading authority.
- Next highest-priority non-external gap: integrate the job with an operational scheduler and broaden browser E2E across the remaining required workflows.

## Cycle 159 evidence

- Objective: establish a non-executing, auditable AI research-agent workflow with a fail-closed final synthesis gate.
- Files: `src/trade_platform/agent_research.py`, `src/trade_platform/api.py`, `tests/test_agent_research.py`, `tests/test_api.py`.
- Acceptance evidence: the append-only SQLite ledger validates technical, fundamental, macro, news, sentiment, bull, bear, risk challenge, portfolio review and final synthesis roles. Each output requires separated facts/inferences, sources, timestamp, confidence, missing-data declarations, prompt/model versions and deduplicated contradiction references; cross-workflow contradictions are rejected and synthesis cannot arrive before all roles. `GET /research-agents/workflows/{id}` is authenticated/read-only. Focused agent/API tests passed (**17 tests**), the full local Python suite passed (**227 tests**) and compilation passed.
- Risk/security: there is no model invocation or execution interface. Research outputs cannot create/modify signals, risk decisions, allocations, broker state, OMS records or orders. Model adapters, retrieval, human review and natural-language UI remain missing.
- Next highest-priority non-external gap: add a provider-neutral structured model adapter boundary and a read-only research-query workflow, keeping deterministic systems authoritative for all calculations and risk checks.

## Cycle 160 evidence

- Objective: validate untrusted structured model responses at a source boundary and retain explicit human review of final research synthesis.
- Files: `src/trade_platform/agent_research.py`, `src/trade_platform/api.py`, `tests/test_agent_research.py`, `tests/test_api.py`.
- Acceptance evidence: a provider-neutral agent contract adds immutable provider/model provenance to the request prompt version, validates facts/inferences/sources/confidence/missing data/contradictions, and rejects any response citing a source outside the request’s allowed set. Final synthesis review requires the persisted final output and records reviewer, decision, rationale and timestamp; the authenticated workflow API returns reviews read-only. Focused agent/API tests passed (**18 tests**), the full local Python suite passed (**228 tests**) and compilation passed.
- Risk/security: this is an adapter boundary, not a live model integration. It does not expose credentials or tools to a model and cannot call/exercise risk, broker, OMS, allocation, signal or order services. Human review remains research governance only.
- Next highest-priority non-external gap: add a read-only natural-language research query parser over persisted evidence and an actual credential-configured model transport only up to its activation boundary.

## Cycle 161 evidence

- Objective: add an auditable, read-only natural-language research query workflow without using an LLM or giving a query access to operational tools.
- Files: `src/trade_platform/agent_research.py`, `src/trade_platform/api.py`, `tests/test_agent_research.py`, `tests/test_api.py`.
- Acceptance evidence: a bounded deterministic parser supports facts, inferences, missing data, contradictions and reviews, optionally scoped to one analyst role; every accepted query records workflow, actor, intent, original text and timestamp. Unsupported operational prompts are rejected. The protected query endpoint returns only persisted evidence results. Focused agent/API tests passed (**19 tests**), the full local Python suite passed (**229 tests**) and compilation passed.
- Risk/security: this is not an unrestricted chatbot or model call. It accesses only one named workflow’s persisted research records and cannot access secrets, providers, broker/OMS, orders, risk or allocation services.
- Next highest-priority non-external gap: add a credential-configured model-transport boundary and model-output safety/evaluation controls, then broaden dashboard E2E.

## Cycle 162 evidence

- Objective: provide a configuration-only HTTPS model transport boundary for structured agent research without exposing a credential or granting model access to operational systems.
- Files: `src/trade_platform/agent_research.py`, `tests/test_agent_research.py`.
- Acceptance evidence: the model configuration requires HTTPS, provider/model identity, a non-empty secret reference, positive timeout and explicit terms acceptance. An injected deployment transport receives the reference (not a credential value); the outbound request contains only instrument, analyst role, prompt version, allowed sources and the fixed `agent-research-v1` response schema. Retryable HTTP responses use bounded retry policy/backoff; a successful fixture response remains subject to the existing source-bound structured-output validation. Focused agent/API tests passed (**20 tests**), the full local Python suite passed (**230 tests**) and compilation passed.
- Risk/security: no external model request or credential resolution occurred during verification. The adapter provides no tools, broker, OMS, order, signal, risk, allocation or provider-service context. A deployment transport must resolve the named secret reference and separately authorize an actual provider; external safety evaluation, retrieval, scheduling and a rich natural-language UI remain unfinished.
- Next highest-priority non-external gap: evaluate and persist model-output safety/quality decisions before operator use, then broaden dashboard browser E2E coverage.

## Cycle 163 evidence

- Objective: retain a deterministic model-output safety decision and prevent incomplete or unsafe research workflows from being presented as operator-ready.
- Files: `src/trade_platform/agent_research.py`, `src/trade_platform/api.py`, `tests/test_agent_research.py`, `tests/test_api.py`.
- Acceptance evidence: append-only assessments retain evaluator, policy version, approved/rejected decision, reasons and timestamp against an output in the same workflow. The initial deterministic policy rejects direct OMS-like instructions (`place`, `submit`, `cancel`, `replace`, or `execute` an order); it is deliberately not represented as a truthfulness or suitability evaluator. `GET /research-agents/workflows/{id}/operator-ready` is authenticated and returns research only when all role outputs have approved safety assessments and the latest final-synthesis human review approves. Focused agent/API tests passed (**22 tests**), the full local Python suite passed (**232 tests**) and compilation passed.
- Risk/security: assessments and the operator-ready endpoint remain research-only/read-only and cannot invoke a model, provider, broker, OMS, order, signal, risk, allocation or trading action. The policy is a narrow deterministic guard; empirical model evaluation, source retrieval, scheduling and a rich natural-language UI remain unfinished.
- Next highest-priority non-external gap: broaden browser E2E coverage of the required operator workflows and add empirical model-output evaluation fixtures before any live provider activation.

## Cycle 164 evidence

- Objective: verify additional rendered dashboard operator workspaces through browser interaction, including configured evidence and an intentional failure/unconfigured state.
- Files: `web/app/page.tsx`, `web/app/dashboard-config.ts`, `scripts/serve_dashboard_fixture.py`.
- Acceptance evidence: a disposable local FastAPI fixture, mounted fixture-token file and ignored local dashboard manifest rendered investment thesis/portfolio evidence and the active thesis-drift alert without placing a token in browser code. Browser interaction followed the unique Market, Instrument, Strategy Lab, Backtests, Risk, Data Health, Investments and Audit links and confirmed their corresponding URL fragments and visible headings. It verified the configured investment instrument and the audit alert, while the missing return-provider configuration visibly remained `UNCONFIGURED`/read-only. Fixture processes, manifest and token file were removed after the test. Direct Next production build passed.
- Risk/security: the exercise used only local fixture data and a disposable token file against read-only server-side proxies. It did not create a strategy/backtest, submit a paper order, acknowledge an alert, alter risk/reconciliation state, contact a provider/broker, or enable live trading.
- Next highest-priority non-external gap: replace static dashboard sections with read-only real evidence views and add browser E2E for strategy/backtest/result, paper OMS lifecycle/reconciliation, risk limits and authentication/failure workflows.

## Cycle 165 evidence

- Objective: replace the dashboard's paper-OMS placeholder with protected persisted lifecycle and reconciliation evidence.
- Files: `src/trade_platform/api.py`, `web/app/dashboard-config.ts`, `web/app/api/paper-oms/route.ts`, `web/app/page.tsx`, `scripts/serve_dashboard_fixture.py`, `tests/test_api.py`.
- Acceptance evidence: authenticated `GET /paper-oms/orders/{intent_id}` returns only persisted paper order state, lifecycle events and fills; authenticated `GET /paper-oms/accounts/{account_id}/reconciliation` returns the latest persisted reconciliation and, when complete, its reconciled account snapshot. Missing evidence returns 404 and no mutation route exists. The dashboard proxy restricts targets to those two routes and resolves its operator token only server-side. Browser E2E with disposable fixture configuration clicked the unique Paper OMS navigation item and displayed a persisted `PARTIALLY_FILLED` lifecycle, fill, `COMPLETE` reconciliation, healthy account and buying power, with no main-content action buttons. Temporary config/token files and local fixture processes were removed after verification. Focused API/OMS tests passed (**22 tests**), the full local Python suite passed (**233 tests**), compilation passed and the direct Next production build passed.
- Risk/security: these are paper-only, authenticated, read-only evidence views. They cannot create, amend, cancel, submit, fill, reconcile or transmit an order; browser code does not receive the token. No provider/broker request or live-trading path was exercised.
- Next highest-priority non-external gap: add a real read-only risk-limit evidence view and browser failure/authentication coverage, then replace static strategy/backtest sections with persisted research artifacts.

## Cycle 166 evidence

- Objective: expose persisted deterministic risk-decision lineage safely for operator inspection.
- Files: `src/trade_platform/risk.py`, `src/trade_platform/api.py`, `tests/test_api.py`.
- Acceptance evidence: the append-only risk-decision store can retrieve all decisions for one immutable intent in deterministic timestamp/ID order. Authenticated `GET /risk/decisions/{intent_id}` returns decision ID, immutable approve/reject result, reasons and timestamp; missing evidence is 404 and no mutation/evaluation/override endpoint exists. Focused API/risk-persistence tests passed (**20 tests**), the full local Python suite passed (**234 tests**) and compilation passed.
- Risk/security: this view cannot accept market, order, portfolio, account, policy or execution inputs. It neither evaluates nor overrides deterministic risk, reserves budget, changes a kill switch, creates an OMS record or interacts with a broker.
- Next highest-priority non-external gap: display this evidence through the server-side dashboard proxy with browser authentication/failure coverage, then replace static strategy/backtest sections with persisted research artifacts.

## Cycle 167 evidence

- Objective: make immutable strategy research, experiment and promotion artifacts available for authenticated operator inspection.
- Files: `src/trade_platform/api.py`, `tests/test_api.py`.
- Acceptance evidence: authenticated `GET /research/strategies/{id}`, `GET /research/experiments/{id}` and `GET /research/promotions/{id}` return existing run-card evidence, completed versioned experiment report, and promotion decision respectively. They return 404 when the selected persisted artifact is absent and expose no mutation, launch, activation or execution route. Focused API/research/strategy tests passed (**32 tests**), the full local Python suite passed (**235 tests**) and compilation passed.
- Risk/security: these endpoints accept no market, parameter, policy, portfolio or order input, and cannot create a strategy, run/optimize a backtest, change promotion state, activate a strategy, reserve risk or submit an order.
- Next highest-priority non-external gap: add server-side dashboard proxies and browser E2E for configured research/result/promotion evidence and their unavailable states; strategy creation and backtest launch workflows remain unimplemented.

## Cycle 168 evidence

- Objective: render persisted research artifacts in the operator dashboard without turning the workspace into a strategy-control surface.
- Files: `src/trade_platform/research.py`, `web/app/dashboard-config.ts`, `web/app/api/research/route.ts`, `web/app/page.tsx`, `scripts/serve_dashboard_fixture.py`.
- Acceptance evidence: deployment configuration names exact persisted strategy, experiment and promotion IDs; the server-side proxy accepts only those three UUID-targeted research paths and resolves the operator token server-side. Browser E2E with disposable local configuration navigated to Strategy Lab and Backtests, displayed the configured `trend-v1` run card and completed experiment report, and visibly retained the promotion decision as `BLOCKED` with `missing_stress_evidence`; no main-dashboard action buttons were present. The fixture, token file and processes were removed after verification. The full local Python suite passed (**235 tests**), compilation passed and the direct Next production build passed.
- Risk/security: the UI reads durable research evidence only. It cannot create/parameterize/run a strategy or backtest, promote/activate a strategy, change policies or touch risk, OMS, broker or orders. The configurable experiment ID supports deterministic local fixture/replay IDs while retaining generated IDs by default.
- Next highest-priority non-external gap: implement authenticated strategy-creation and backtest-launch commands with versioned inputs, idempotency, durable lifecycle/results and browser E2E; do not expose promotion or execution controls.

## Cycle 169 evidence

- Objective: provide an authenticated, durable and idempotent research-only backtest launch over registered transparent baseline strategies.
- Files: `src/trade_platform/research.py`, `src/trade_platform/api.py`, `tests/test_research.py`, `tests/test_api.py`.
- Acceptance evidence: a launch names a persisted strategy run card and derives its strategy version, family, feature versions and cost-model version from that card. It accepts bounded close history, declared baseline parameters and non-negative explicit costs; supports only the existing trend-following, breakout, momentum and mean-reversion baselines; runs their signals through the existing next-period vectorized engine; and persists its performance report as a versioned experiment. The launch ledger hashes all input evidence, replays an identical idempotency key to the original experiment, and rejects changed payload reuse. Anonymous launch rejects; invalid family/parameters/costs fail closed. Focused research/API tests passed (**29 tests**), the full local Python suite passed (**237 tests**) and compilation passed.
- Risk/security: this command is research-only. It cannot create or activate a strategy, promote it, change a policy, reserve risk, create/alter an OMS order, connect a broker/provider, or enable live trading. Results remain evidence, not a performance claim or promotion decision.
- Next highest-priority non-external gap: add a separately validated strategy-run-card creation command and browser E2E for authenticated backtest launch/result inspection; preserve promotion and execution separation.

## Cycle 170 evidence

- Objective: let an authenticated operator create a complete research strategy contract without allowing activation or execution.
- Files: `src/trade_platform/strategy_validation.py`, `src/trade_platform/api.py`, `tests/test_api.py`.
- Acceptance evidence: `POST /research/strategies` requires every run-card field: hypothesis, datasets/features, universe, entry/exit, sizing/risk/cost/capacity policies, expected regimes, parameter schema, failure conditions and limitations. The append-only registry records a creation-command idempotency key, full payload digest, strategy ID, authenticated actor and timestamp; identical replay returns the original card and changed-key reuse rejects. Anonymous and invalid requests fail closed. Focused strategy/API/research tests passed (**32 tests**), the full local Python suite passed (**238 tests**) and compilation passed.
- Risk/security: created cards are research contracts only. This endpoint cannot run a backtest, approve/promotion/activate a strategy, change risk/capital/policies, access providers, modify OMS, submit paper orders or enable live trading.
- Next highest-priority non-external gap: expose the authenticated create/launch workflow through a bounded dashboard form and browser E2E, including result inspection and validation failures; keep promotion/execution absent.

## Cycle 171 evidence

- Objective: make the authenticated historical-backtest launch workflow usable in the rendered dashboard without exposing an operator token or any trading control.
- Files: `web/app/api/research/route.ts`, `web/app/research-launcher.tsx`, `web/app/page.tsx`.
- Acceptance evidence: the client form supplies dataset version, close history, baseline windows and an idempotency key; its configured strategy ID is supplied by the server-rendered dashboard configuration. `POST /api/research` accepts only the `launch_backtest` action and a UUID strategy ID, strips the action, and forwards only to the fixed authenticated `/research/backtests` backend route. Browser E2E used a disposable local fixture, clicked the unique **Launch historical backtest** button, and displayed the returned persisted experiment ID and deterministic total return. Local fixture processes/configuration/token were removed afterward. Direct Next production build passed; the prior full Python verification for the command remains **238 tests**.
- Risk/security: browser code never received the operator token. The form cannot create a promotion/activation, alter policy/risk/capital, interact with OMS/broker/provider, create an order or enable live trading; it is explicitly historical/research-only.
- Next highest-priority non-external gap: add bounded dashboard strategy-card creation with form validation and browser error-state E2E, then expand true backtest evidence with walk-forward/cross-engine/stress artifacts before any promotion workflow.

## Cycle 172 evidence

- Objective: provide a bounded dashboard strategy-contract creation workflow while retaining the research/execution separation.
- Files: `web/app/api/research/route.ts`, `web/app/strategy-creator.tsx`, `web/app/page.tsx`.
- Acceptance evidence: the server-side research proxy permits only explicit `create_strategy` and `launch_backtest` actions, mapping them only to fixed authenticated backend routes. The dashboard offers a reviewed, complete transparent momentum run-card template with editable version/idempotency key. Browser E2E clicked **Create research strategy** and observed the persisted returned strategy ID/version. No browser token was present; the temporary fixture configuration/token file was removed. Direct Next production build passed.
- Risk/security: the creation form only creates a research contract. It does not expose promotion/activation, risk, OMS, broker, provider, allocation, order or live-trading controls. The template remains a bounded baseline, not a claim of strategy quality or approval.
- Next highest-priority non-external gap: add form-level validation/failure-state browser coverage and expand backtest result evidence with walk-forward, cross-engine, cost/stress and promotion artifacts before any promotion workflow.

## Cycle 173 evidence

- Objective: make every launched transparent baseline backtest retain visible held-out and independent-accounting evidence, and make invalid dashboard input safe to inspect.
- Files: `src/trade_platform/research.py`, `src/trade_platform/cross_engine.py`, `src/trade_platform/api.py`, `web/app/research-launcher.tsx`, `web/app/strategy-creator.tsx`, `web/app/page.tsx`, `tests/test_research.py`, `tests/test_api.py`, `tests/test_pretrade_assessment.py`, `tests/test_paper_runtime.py`.
- Acceptance evidence: the launch protocol rejects partial, overlapping and insufficient purged/embargoed walk-forward geometry. A valid launch stores split/held-out period counts and compounded held-out return, plus a separate iterative accounting comparison of final equity and turnover. Focused research/API/cross-engine tests passed (**37 tests**); the full local Python suite passed (**242 tests**) with compilation; the direct installed Next production build passed. Browser E2E against a disposable local fixture created experiment `2edfc4bc-8e02-493e-813f-78cacca53aa2`, displayed **EXECUTED** with **20** held-out periods and an independent-engine reconciliation; one-price invalid history visibly returned **Invalid research backtest launch.** without a client exception.
- Risk/security: the added dashboard control remains historical research only. It cannot promote or activate a strategy, change policy/risk/capital, interact with OMS/broker/provider, create an order or enable live trading. The independent bar engine validates only simplified close-to-close accounting; it is not a third engine, fill simulation, capacity study, or execution-quality validation.
- Next highest-priority non-external gap: retain full event-engine/corporate-action reconciliation artifacts for the same strategy/data set; then add capacity, bootstrap/stress and multiple-testing artifacts to the durable backtest report before any promotion workflow.

## Cycle 174 evidence

- Objective: replace the claimed-but-missing vector-to-event bridge with durable, point-in-time golden reconciliation evidence and remove stale Cycle-33 documentation.
- Files: `src/trade_platform/cross_engine.py`, `tests/test_cross_engine.py`, `docs/CURRENT_STATUS.md`, `docs/KNOWN_LIMITATIONS.md`.
- Acceptance evidence: `run_golden_vector_event_reconciliation` accepts an immutable total-return adjusted close series, matching raw execution quotes, binary research signals and point-in-time available actions. It submits deterministic close-auction market orders through the independent event engine, records fills/positions/cash, applies a 2:1 split, compares final equity and exposure against the vector run, and persists an append-only content-addressed artifact. The exact split fixture reconciled at `1.10` final equity, `1` exposure and one fill; spread quotes and post-effective ingestion reject fail-closed. The complete local Python suite passed (**244 tests**) with compilation on 2026-08-10.
- Risk/security: this is an explicit zero-spread/zero-latency close-auction parity artifact, not a claim that the vector model has realistic execution timing. It has no provider, broker, OMS, signal-promotion or order-submission authority. Cash dividends are contract-supported but need a dedicated total-return adjustment golden fixture; symbol changes/delistings, borrow/funding/margin and multi-price execution remain open.
- Next highest-priority non-external gap: expand the same durable golden artifact to spread, fees, latency, partial fills and additional corporate actions, then add capacity/slippage sensitivity, bootstrap/stress, parameter-stability and multiple-testing artifacts before any promotion workflow.

## Cycle 175 evidence

- Objective: make the durable golden vector-to-event artifact explain realistic execution divergence and make strategy promotion depend on it.
- Files: `src/trade_platform/cross_engine.py`, `src/trade_platform/strategy_promotion.py`, `tests/test_cross_engine.py`, `tests/test_strategy_promotion.py`, `docs/CURRENT_STATUS.md`, `docs/KNOWN_LIMITATIONS.md`.
- Acceptance evidence: versioned `GoldenExecutionScenario` records latency, maximum participation, commission, fixed fees and square-root impact. The realistic artifact preserves every quote, assumption, action, fill count, partial/working order count, final equity/exposure and payload digest; it separates exact parity, raw differences, declared explanations and unexplained differences. Regression fixtures prove exact total-return parity through dividend, split and symbol change, plus deterministic, explicitly explained divergence under spread, commission, latency, participation and impact. Promotion now blocks a missing golden artifact, strategy mismatch or unexplained golden divergence; a reconciled artifact still requires human review and all other evidence. The complete local Python suite passed (**247 tests**) with compilation on 2026-08-13.
- Risk/security: declared execution assumptions explain only modelled scenario differences; they do not make a result economically validated. No strategy is automatically promoted, activated, connected to a provider/broker, or permitted to trade. Delisting, futures/perpetual funding, borrow, margin, realistic queue priority/capacity, external API exposure and real market data remain incomplete.
- Next highest-priority non-external gap: implement durable capacity and slippage/latency sensitivity artifacts, then bootstrap/stress/parameter-stability/multiple-testing evidence and bind their typed reports—not only IDs—to promotion decisions.

## Cycle 176 evidence

- Objective: complete the P0 quantitative-validation evidence layer without granting execution authority.
- Files: `src/trade_platform/quant_validation.py`, `src/trade_platform/strategy_promotion.py`, `tests/test_quant_validation.py`, `tests/test_strategy_promotion.py`, `docs/MASTER_ROADMAP.md`, `docs/CURRENT_STATUS.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/QUANT_RESEARCH_STANDARD.md`, `docs/BACKTESTING_STANDARD.md`.
- Acceptance evidence: the append-only `SQLiteValidationEvidenceStore` persists immutable, versioned, content-addressed capacity, slippage, latency, bootstrap, Monte Carlo, stress, parameter-stability, multiple-testing and complete-package reports queryable by strategy version. Tests prove high participation fails capacity, worse slippage/spread lower return, latency changes/misses fills in daily bars, deterministic resampling, fragile parameter peaks, multiple-testing penalties, absence of a complete package, and a complete package producing only `REVIEW_REQUIRED`. The local Python suite passed **255 tests** on 2026-08-13.
- Risk/security: this module has no OMS, broker, provider, signal-submission, policy-mutation, paper-order or live-trading dependency. `evaluate_promotion` no longer treats caller-supplied artifact identifiers as proof; only a persisted, version-consistent package can be reviewed, and no result auto-promotes.
- Unresolved limitations: capacity is explicitly an OHLCV/ADV estimate; stress inputs are deterministic fixtures; performance-cost inputs are model assumptions; the current package is not yet exposed via an API/dashboard nor automatically emitted by backtest launch; external order-book, empirical fill and full historical stress evidence remain absent.
- Next P0 order: PostgreSQL normalized schema/migrations, research/data/event persistence migration, CI lint/type/security/SBOM gates, then broader failure/restore/E2E verification.

## Cycle 177 evidence

- Objective: begin P0 normalized PostgreSQL persistence and quality gates without changing paper/live authority.
- Files: `alembic.ini`, `migrations/`, `src/trade_platform/postgres_schema.py`, `src/trade_platform/persistence.py`, `src/trade_platform/postgres_backfill.py`, `scripts/backfill_sqlite_to_postgres.py`, `.github/workflows/verify.yml`, `tests/test_persistence.py`, `tests/test_postgres_integration.py`, and persistence/runbook documents.
- Acceptance evidence: Alembic offline SQL generation produced the forward initial schema. Local SQLite adapter/backfill/config/schema tests passed; scoped Ruff, mypy and Bandit passed. Live PostgreSQL integration is configured for CI but was not run locally because Docker Desktop's Linux engine was unavailable.
- Risk/security: production/paper configuration cannot select SQLite; PostgreSQL DSNs are validated without logging them; the backfill cannot write legacy string-version data without explicit identity mapping; the schema uses `NUMERIC`, foreign keys, uniqueness/indexes and immutable triggers. This schema has no order/broker/live authority.
- Next highest-priority non-external gap: migrate the high-risk SQLite repositories (risk reservation/decision, paper OMS/fills/cursors/reconciliation and validation packages) to transactional PostgreSQL adapters, then execute concurrent/rollback and mapped-backfill integration evidence.

## Cycle 178 evidence

- Objective: add atomic PostgreSQL persistence operations for the highest-risk write boundaries.
- Files: `src/trade_platform/postgres_repositories.py`, `src/trade_platform/persistence.py`, `tests/test_postgres_integration.py`, `.github/workflows/verify.yml`, `docs/CURRENT_STATUS.md`, `docs/TEST_STRATEGY.md`, `docs/MASTER_ROADMAP.md`.
- Acceptance evidence: the adapter serializes same-account/day reservation checks with a transaction-scoped advisory lock; it makes reservation plus risk decision, OMS intent plus event, external fill replay/conflict handling, and validation-package/member insertion transactional. The PostgreSQL integration class seeds normalized dependencies and covers duplicate fill replay/conflict, daily-limit rejection, validation-package rollback and two concurrent reservations against one daily limit. Local unit suite passed **263 tests** with the four PostgreSQL tests skipped because no local service was available; scoped Ruff/mypy/Bandit passed.
- Risk/security: this repository does not calculate risk, construct a strategy, call a broker, submit an order or alter the paper-only/live-disabled boundary. A write failure rolls back its transaction. The concurrency test is present for CI PostgreSQL but has not yet been executed against a local/CI service in this cycle.
- Next highest-priority non-external gap: connect these PostgreSQL repositories to the existing risk/OMS/validation service paths behind configuration, add mapped SQLite-backfill writes and execute concurrency/restart/reconciliation integration tests against CI PostgreSQL.

## Cycle 179 evidence

- Objective: execute—not merely configure—the PostgreSQL and full quality-gate CI workflow.
- Files: `.github/workflows/verify.yml`, `tests/test_postgres_integration.py`.
- Acceptance evidence: GitHub Actions [`verify` run 31721923194](https://github.com/omerasik/investing_tradin_platform/actions/runs/31721923194) completed successfully on `main` at commit `7bd058f`. It provisioned PostgreSQL 16, applied `alembic upgrade head`, ran the complete Python suite including PostgreSQL migration/atomic-fill/daily-limit/concurrency/package-rollback tests, then completed Ruff, mypy, Bandit, resolved-dependency audit, SBOM generation, committed-secret guard, locked frontend install, TypeScript, Next production build and dashboard smoke verification. Earlier failed runs 31721108927, 31721451019 and 31721620709 exposed and fixed fixture-identity, editable audit and noninteractive pnpm setup defects; they are not counted as acceptance evidence.
- Risk/security: CI uses an ephemeral service and no broker/provider/live credential. The workflow installs frontend dependencies without lifecycle scripts because pnpm requires explicit approval for `sharp`; the production build is retained as a functional check. Live trading remains prohibited.
- Next highest-priority non-external gap: replace the remaining critical SQLite service paths with configured PostgreSQL adapters, then add mapped backfill application plus PostgreSQL restart/reconciliation/kill-switch/cursor recovery evidence. PostgreSQL persistence integration remains `PARTIAL` until those routes—not only repositories—are exercised.

## Cycle 180 evidence

- Objective: move the PostgreSQL runtime safety boundary from repository-only operations to event-sourced paper OMS/broker persistence and durable risk controls.
- Files: `src/trade_platform/postgres_paper_oms.py`, `src/trade_platform/risk.py`, `src/trade_platform/broker_sync.py`, `migrations/versions/20260814_0002_postgres_runtime_cutover.py`, `src/trade_platform/postgres_backfill.py`, `scripts/backfill_sqlite_to_postgres.py`, `tests/test_postgres_integration.py`.
- Acceptance evidence: PostgreSQL now records immutable order intents and reconstructs OMS status from ordered immutable lifecycle events. One broker-event transaction writes receipt de-duplication, cursor advance and fill/cancel/replace effects together; fills reject payload conflicts. Kill-switch events, account/position reconciliation evidence and the risk idempotency/reservation/decision boundary are durable PostgreSQL records; a persistence read/write failure produces a fail-closed risk outcome. The mapped backfill is dry-run by default, requires explicit account/signal/instrument mappings to apply, reports unsupported records, creates an auditable run ID and verifies destination row hashes after write. GitHub Actions [`verify` run 31815560152](https://github.com/omerasik/investing_tradin_platform/actions/runs/31815560152) passed on `main` commit `bc82ca8`: PostgreSQL 16 migration to head, the real restart test (OMS state, deduplicated fill, broker cursor, kill switch and reconciled position evidence), the complete Python suite, Ruff, mypy, Bandit, dependency audit, SBOM, TypeScript, Next build and dashboard smoke all passed.
- Risk/security: all new paths remain paper-only and have no network-connected broker permission. A duplicate external event cannot produce a second fill; failed/incomplete reconciliation has no account evidence record and therefore remains a risk-increase block. Live trading remains impossible.
- Remaining P0 exit requirements: `build_paper_runtime` and pre-trade/assessment/promotion runtime composition still select legacy SQLite stores; PostgreSQL validation-package/promotion runtime adapters, a full mapped apply fixture, database-unavailable/transaction-interruption tests, and backup/fresh-restore/reconciliation exercise are not yet present. P0 PostgreSQL remains `PARTIAL`, not verified.

## Cycle 181 evidence

- Objective: preserve and publish the completed professional audit before implementation.
- Files: docs/archive/PROFESSIONAL_PLATFORM_AUDIT_AND_MASTER_PLAN.md.
- Acceptance evidence: the document was reviewed for credentials, tokens and machine-specific paths, committed as 2cebc26, pushed to main, and GitHub Actions [verify run 31858948703](https://github.com/omerasik/investing_tradin_platform/actions/runs/31858948703) passed. The run applied PostgreSQL migrations, executed all 265 Python tests without skips, completed scoped Ruff/mypy/Bandit, dependency audit, SBOM generation, secret-file guard, TypeScript, Next production build and dashboard smoke verification.
- Risk/security: the published document contains no credential or local user path. It explicitly preserves the live-disabled boundary and does not claim alpha, profitability, P0 completion or production readiness.
- Status: VERIFIED.
- Next action: implement canonical validation-package manifest integrity and immutable membership, execute PostgreSQL restart/tamper/idempotency evidence, and do not weaken recovery verification.

## Cycle 182 evidence

- Objective: make a validation package a content-verifiable, immutable PostgreSQL evidence manifest rather than a mutable set of relational references.
- Files: `src/trade_platform/quant_validation.py`, `src/trade_platform/postgres_quant_validation.py`, `src/trade_platform/postgres_repositories.py`, `src/trade_platform/postgres_schema.py`, `src/trade_platform/persistence.py`, `migrations/versions/20260815_0003_validation_package_manifest.py`, `tests/test_quant_validation.py`, `tests/test_persistence.py`, `tests/test_postgres_integration.py`, `docs/VALIDATION_PACKAGE_MANIFEST.md`, `docs/CURRENT_STATUS.md`, `docs/KNOWN_LIMITATIONS.md`.
- Acceptance evidence: canonical UTF-8 JSON binds strategy/dataset identity and version, ordered features, cost model, required evidence IDs and SHA-256 hashes, limitations, evaluation time and metadata. The semantic UUID and package hash are recomputed on every verified write/read. Migration 0003 marks prior rows `LEGACY_UNVERIFIABLE`, enforces database-side manifest hashing for new `VERIFIED` rows and makes package membership immutable. The PostgreSQL integration fixture proves exact restart recovery, identical duplicate idempotency, conflicting duplicate rejection, manifest/projection/membership/artifact-hash tamper detection and database update/delete rejection. GitHub Actions [verify run 31859646575](https://github.com/omerasik/investing_tradin_platform/actions/runs/31859646575) passed on `main` commit `268b765`: PostgreSQL 16 migration to head, all **266 Python tests without skips**, scoped Ruff/mypy/Bandit, dependency audit, SBOM, secret guard, TypeScript, Next production build and dashboard smoke passed.
- Defect evidence: failed runs 31859463557 and 31859542257 exposed verification-order and domain-error-wrapping defects. The implementation now verifies the manifest before identity mapping and preserves exact domain rejection reasons across PostgreSQL rollback; neither failed run is acceptance evidence.
- Risk/security: the low-level relational package writer fails closed, legacy rows are never upgraded with invented canonical data, and the manifest path has no OMS, broker, provider or order authority. Live trading remains disabled.
- Status: this bounded manifest slice is VERIFIED; overall P0 PostgreSQL cutover remains PARTIAL.
- Next action: replace legacy SQLite construction in `build_paper_runtime` with explicit PostgreSQL composition and prove that paper/production configuration cannot silently fall back to SQLite.

## Cycle 183 evidence

- Objective: close the silent SQLite fallback path and establish one explicit PostgreSQL composition root for the already-migrated paper safety authorities.
- Files: `src/trade_platform/paper_runtime.py`, `src/trade_platform/postgres_runtime.py`, `tests/test_postgres_runtime.py`, `docs/POSTGRES_RUNTIME_AUTHORITY_MATRIX.md`, `.github/workflows/verify.yml`, `docs/CURRENT_STATUS.md`, `docs/KNOWN_LIMITATIONS.md`.
- Acceptance evidence: the legacy SQLite `build_paper_runtime` rejects `persistence_target=postgres` before constructing a single repository. `build_postgres_paper_core` selects one configured `PostgresDatabase` and composes only `PostgresPaperOms`, `PostgresBrokerEventStore`, OMS-backed reconciliation evidence, `PostgresKillSwitchRegistry`, `PostgresRiskStore`, `PostgresQuantValidationStore` and `PostgresPromotionLedger`; explicit semantic UUID maps are required and a network-connected broker adapter is rejected. Regression tests inspect the composed authorities and prove no SQLite class is present. The full local suite passed **269 tests** with six PostgreSQL tests skipped because no safe local DSN is configured; compileall, scoped Ruff, mypy and Bandit passed. The new files are included in the GitHub Actions quality scope.
- Safety state: the core reports `submission_ready = False`, and its broker service lacks assessment/policy stores so checked submission fails closed. The authority matrix classifies policy, signed assessment, rich instrument/signal/model evidence, execution evidence, quotes and return history as `MUST_MIGRATE`. This is an intentional intermediate cutover, not a claim that Cycle 3/P0 is complete.
- CI evidence: GitHub Actions [verify run 31860008593](https://github.com/omerasik/investing_tradin_platform/actions/runs/31860008593) passed on commit `bcc0903`, executing all **269 tests without skips** against PostgreSQL 16 plus the expanded Ruff/mypy/Bandit scope and the remaining quality gates.
- Status: this bounded no-fallback/core-composition slice is VERIFIED. Overall composition cutover remains PARTIAL until the `MUST_MIGRATE` rows are replaced.
- Next action: implement the real PostgreSQL pre-trade authority set and wire it into the configured runtime without weakening keyed assessment or policy verification.

## Cycle 184 evidence

- Objective: move reviewed policies and keyed pre-trade assessment evidence from local SQLite into immutable PostgreSQL runtime authorities.
- Files: `migrations/versions/20260815_0004_postgres_pretrade_evidence.py`, `src/trade_platform/postgres_pretrade.py`, `src/trade_platform/postgres_runtime.py`, `tests/test_postgres_integration.py`, `tests/test_postgres_runtime.py`, `docs/POSTGRES_RUNTIME_AUTHORITY_MATRIX.md`, `.github/workflows/verify.yml`.
- Implemented evidence: migration 0004 adds immutable policy-document and pre-trade-assessment tables. `PostgresPolicyRegistry` revalidates each document digest and performs typed risk/portfolio/stress decoding without inheriting or opening the SQLite repository. `PostgresPreTradeAssessmentStore` requires a non-empty configured integrity key, recomputes the full assessment digest and keyed HMAC on every read, treats an identical repeated intent as idempotent and rejects a conflicting repeat. The explicit core wires both stores into `PaperBrokerSyncService`.
- Test evidence: GitHub Actions [verify run 31860219810](https://github.com/omerasik/investing_tradin_platform/actions/runs/31860219810) passed on commit `1a31e88`: PostgreSQL 16 applied migration 0004, all **270 tests ran without skips**, including policy/assessment reopen, identical replay, wrong-key rejection and database UPDATE rejection; scoped Ruff/mypy/Bandit and all remaining gates passed.
- Safety state: the assessment store cannot approve or submit orders by itself. Remaining validated-signal, model, instrument/session, quote, execution-evidence and return-history authorities are still `MUST_MIGRATE`; `submission_ready` remains false and live trading remains disabled.
- Status: the policy/keyed-assessment slice is VERIFIED; overall PostgreSQL pre-trade authority remains PARTIAL.

## Cycle 185 evidence

- Objective: replace local quote, halt/event/slippage and portfolio-return decision inputs with immutable point-in-time PostgreSQL evidence.
- Files: `migrations/versions/20260815_0005_postgres_market_context.py`, `src/trade_platform/postgres_market_context.py`, `src/trade_platform/postgres_runtime.py`, `tests/test_postgres_integration.py`, `tests/test_postgres_runtime.py`, `docs/POSTGRES_RUNTIME_AUTHORITY_MATRIX.md`, `.github/workflows/verify.yml`.
- Implemented evidence: migration 0005 adds append-only quote, execution-evidence and portfolio-return tables with time/price/range constraints, as-of indexes and immutable triggers. PostgreSQL adapters validate domain records before writing, exclude future-observed or future-ingested rows, reconstruct exact typed observations and enforce historical-return window size/freshness. The explicit composition root owns all three stores without SQLite fallback.
- Test evidence: GitHub Actions [verify run 31860373144](https://github.com/omerasik/investing_tradin_platform/actions/runs/31860373144) passed on commit `b004887`: PostgreSQL 16 applied migration 0005 and all **271 tests ran without skips**, including the close/reopen exact point-in-time quote/execution/return-window case; scoped Ruff/mypy/Bandit and all remaining gates passed.
- Safety state: these stores are evidence-only and contain no order submission or broker transport. Managed return-provider ingestion health/cadence remains `MUST_MIGRATE`; instrument/signal/model authorities still block an approvable full composition, so `submission_ready` remains false and live trading remains disabled.
- Status: the point-in-time market-context slice is VERIFIED; overall PostgreSQL pre-trade authority remains PARTIAL.

## Cycle 186 evidence

- Objective: replace the remaining direct approval inputs—instrument/session/risk profile, validated signal and reviewed model approval—with PostgreSQL authorities.
- Files: `migrations/versions/20260815_0006_postgres_decision_authorities.py`, `src/trade_platform/postgres_decision_authorities.py`, `src/trade_platform/postgres_runtime.py`, `tests/test_postgres_integration.py`, `tests/test_postgres_runtime.py`, `docs/POSTGRES_RUNTIME_AUTHORITY_MATRIX.md`, `.github/workflows/verify.yml`.
- Implemented evidence: migration 0006 creates immutable runtime instrument, point-in-time risk-profile, trading-session, signal proposal/validation, model/validation and model-approval-event tables. Adapters validate typed domain inputs, derive signal validity only from a validation available as of the decision time, reject expired signals, resolve timezone-aware sessions and derive model approval only from reviewed validation-linked events. The explicit PostgreSQL composition owns all three authorities without SQLite inheritance or fallback.
- Test evidence: GitHub Actions [verify run 31860554820](https://github.com/omerasik/investing_tradin_platform/actions/runs/31860554820) passed on commit `ae5b872`: PostgreSQL 16 applied migration 0006 and all **272 tests ran without skips**, including instrument/profile/session, validated-signal and reviewed-model close/reopen recovery; scoped Ruff/mypy/Bandit and all remaining gates passed.
- Safety state: signal/model records have no broker or OMS access. Full managed signal lifecycle, model drift/prediction and return-provider health/cadence remain incomplete; the composition has not yet proved an atomic assessment → daily reservation → OMS handoff, so `submission_ready` remains false and live trading remains disabled.
- Status: the direct decision-authority slice is VERIFIED; managed lifecycles and the complete paper transaction remain PARTIAL.

## Cycle 187 evidence

- Objective: bind a configured PostgreSQL assessment to the durable daily-risk reservation before any OMS/broker handoff.
- Files: `src/trade_platform/paper_runtime.py`, `src/trade_platform/postgres_runtime.py`, `src/trade_platform/postgres_quant_validation.py`, `tests/test_postgres_integration.py`.
- Implemented evidence: `build_postgres_paper_runtime` validates selected policies, reviewed stress scenarios and model approval, then constructs the existing paper coordinator entirely from PostgreSQL authorities. When a durable risk store is configured, `PaperRuntime.assess` calculates without persisting an approvable assessment, calls `PostgresRiskStore.persist` for intent idempotency/daily reservation/decision, replaces a budget rejection if necessary, and only then appends the keyed assessment. Any database uncertainty raises before an approval can be returned. Identical assessment replays recover the stored evidence and the broker path reuses the unique OMS intent.
- Test evidence: GitHub Actions [verify run 31861000439](https://github.com/omerasik/investing_tradin_platform/actions/runs/31861000439) passed on commit `bbd4914` after failed runs 31860726568 and 31860798364 exposed shared calendar-fixture identity and instrument/venue binding defects. PostgreSQL 16 applied migrations through 0006 and all **273 tests ran without skips**. The configured fixture proves one approved intent produces exactly one daily reservation, keyed assessment and acknowledged OMS intent; an active PostgreSQL `GLOBAL` kill switch makes the next intent a durable rejection with no OMS row. Ruff, mypy, Bandit and all remaining gates passed.
- Safety state: the adapter is deterministic and network-disabled; the new builder still rejects every live mode through `PlatformConfig`. This is paper-only and has no credential or live-order path.
- Status: VERIFIED. The configured PostgreSQL composition and pre-trade authority cutover are complete for the paper submission path; full fill/restart E2E remains the next gate.

## Cycle 188 evidence

- Objective: execute the configured PostgreSQL paper workflow through partial fill, final fill, reconciliation and restart reconstruction.
- Files: `tests/test_postgres_integration.py`.
- Acceptance evidence: the same network-disabled deterministic broker fixture now produces a partial fill and final fill, ingests both with external-event de-duplication and atomic cursor advancement, reaches `FILLED`, records the final reconciled account, closes the runtime and rebuilds it from configuration. After restart the test verifies the unique intent, two unique fills, final OMS state, exact broker cursor, cash `9900`, position quantity `1`, the single risk reservation and persisted global kill switch. GitHub Actions [verify run 31861146050](https://github.com/omerasik/investing_tradin_platform/actions/runs/31861146050) passed on commit `3745482` with all **273 tests without skips**, PostgreSQL migrations through 0006 and every configured quality/security/frontend gate.
- Risk/security: all fills are generated by the in-memory deterministic paper adapter; no network broker, credential, live data or live-order capability exists.
- Status: VERIFIED. Full PostgreSQL paper runtime E2E and restart gate is complete; mapped migration application is next.

## Cycle 189 evidence — execution-program Cycle 6

- Objective: complete a controlled, deterministic SQLite-to-PostgreSQL mapped APPLY and prove replay, conflict and restart behavior against a real PostgreSQL service.
- Files: `src/trade_platform/postgres_backfill.py`, `src/trade_platform/legacy_migration_fixture.py`, `tests/test_postgres_backfill_integration.py`, `scripts/backfill_sqlite_to_postgres.py`, `.github/workflows/verify.yml`.
- Implemented evidence: the deterministic fixture includes explicit instrument/signal/account/version mappings, reviewed policy and model evidence, an eight-event order lifecycle, partial/final fills, exact risk reservation/decision values, kill-switch history, broker event/cursor, reconciliation plus account/position evidence, validation artifact and legacy package, promotion/activation and audit evidence. APPLY preflights every unsafe identity, rejects any nonempty unknown table, uses one transaction, records run/source/mapping fingerprints, counts, per-row/checksum material and reconciliation outcome, and reuses the completed run for an identical replay. Legacy packages are persisted only as `LEGACY_UNVERIFIABLE`, never upgraded to canonical `VERIFIED` evidence.
- Test evidence: GitHub Actions [verify run 31886409990](https://github.com/omerasik/investing_tradin_platform/actions/runs/31886409990) passed on commit `38d8143`. PostgreSQL 16 applied migrations through 0006 and all **274 Python tests ran without skips**. The migration integration test executed dry-run, mapped APPLY, identical second APPLY, exact `NUMERIC(30,12)` checks, destination report reconciliation, PostgreSQL OMS restart to final `FILLED`, legacy-package integrity classification, missing-mapping failure, conflicting replay failure and unsupported-record failure. Ruff, mypy, Bandit, dependency audit, SBOM, secret guard, locked frontend install, TypeScript, production build and dashboard smoke also passed.
- Safety state: the fixture and broker records are deterministic and offline. No credential, network broker or live-order path exists; live trading remains disabled.
- Status: VERIFIED. Execution-program Cycle 6 is complete; PostgreSQL failure injection is next.

## Cycle 190 evidence — execution-program Cycle 7

- Objective: inject failures at the real PostgreSQL transaction/runtime
  boundaries and prove fail-closed atomicity.
- Evidence: GitHub Actions run 31886670023 passed at commit `95e0209` with all
  **280 tests without skips**. Coverage terminates/unavailable connections and
  forces failures during reservation+decision, OMS intent+event, broker
  event+cursor+fill and reconciliation/account writes; it also proves an
  unknown validation package cannot promote. Existing restart, concurrency,
  fill replay/conflict and manifest-tamper tests remain active.
- Defect closed: raw psycopg connection exceptions are normalized to
  `PersistenceError("postgres_connection_failed")`; no approval/order path can
  treat database uncertainty as success.
- Status: VERIFIED. No broker credential, network broker or live order exists.

## Cycle 191 evidence — execution-program Cycle 8

- Objective: execute a fresh-database PostgreSQL backup/restore/reconstruction
  drill with a durable post-restore safety gate.
- Evidence: migration 0007 adds immutable `runtime_recovery_events`;
  `PostgresRecoveryGate` blocks risk increases until reconciliation. CI run
  31886880648 passed at commit `0af2f0f` with all **281 tests without skips**.
  The job produced a custom-format dump, rejected a truncated dump, created a
  separate database, restored it, matched Alembic revision and count+SHA-256
  content for 16 critical tables, classified validation manifests and
  reconstructed OMS, cursor, risk, kill switch, promotion and reconciliation.
- Status: VERIFIED for logical CI recovery. Encrypted off-site retention and
  production RPO/RTO remain outside this paper-only repository.

## Cycle 192 candidate — execution-program Cycle 9

- Objective: widen quality/security/repository evidence to the whole product
  surface and synchronize the architecture/runbooks.
- Implemented gates: full-tree Ruff; full-package Bandit; complete-package mypy
  file-level non-increasing ratchet (**120 known errors / 18 legacy modules**)
  plus a zero-error critical PostgreSQL slice; compile/tests/migrations/failure/
  backfill/restore; Python audit and CycloneDX SBOM; content-based tracked source/
  configuration secret scan; frozen frontend install, TypeScript, ESLint, production audit,
  build and dashboard smoke; retained frontend production-license inventory.
- Supply-chain remediation: Next.js moved from vulnerable 16.1.6 to 16.3.1 and
  transitive `nanoid` is locked to 3.3.18. Local production audit reports no
  known vulnerabilities. Actions use the current Node 24-based checkout/setup
  majors. Upstream artifacts remain reference-only with the existing license/
  attribution matrix.
- Repository/auth posture: GitHub reports the repository as **PUBLIC**;
  visibility was not changed. Current bearer auth remains development/paper
  only; the documented target is OIDC, short-lived sessions, MFA, RBAC, CSRF
  protection, auditable authorization and managed secrets.
- Acceptance: local Ruff, mypy ratchet, Bandit, 281-test suite, TypeScript,
  ESLint, production audit and Next build pass. GitHub Actions run 31887717381
  passed every expanded gate at commit `5eb098c`; its sole Node 20 deprecation
  annotation is removed by moving artifact retention to the current v7 major.
  Final VERIFIED status depends on the clean follow-up run.

## P0 exit audit — VERIFIED

Executed together on 2026-08-15, not inferred from cycle labels:

1. **PostgreSQL authoritative:** configured paper assessment/submission uses the
   PostgreSQL authority graph (runs 31861000439, 31861146050).
2. **No critical SQLite fallback:** PostgreSQL selection is rejected by the
   legacy builder and the composed graph contains no SQLite authority (run
   31860008593).
3. **Canonical manifests:** content hashes, relational projections, membership
   and evidence hashes reject mutation; legacy packages remain unverifiable
   (runs 31859646575, 31886409990).
4. **Atomic risk reservation:** advisory-locked reservation+decision rollback,
   concurrency and restart are executed (runs 31721923194, 31886670023).
5. **Durable kill switches:** state survives restart and blocks before OMS
   (runs 31861000439, 31861146050).
6. **Durable event-sourced OMS:** immutable lifecycle reconstruction reaches the
   final persisted state (runs 31815560152, 31861146050).
7. **Idempotent fills:** identical replay is a no-op and payload conflict rejects
   (runs 31815560152, 31861146050).
8. **Atomic broker cursor/events:** receipt, cursor and fill effects commit or
   roll back together (run 31886670023).
9. **Authoritative reconciliation:** account/position evidence and completeness
   gate risk increase (runs 31861146050, 31886880648).
10. **Restart reconstruction:** OMS, fills, cursor, risk, kill switch and account
    state are rebuilt from PostgreSQL (runs 31861146050, 31886409990).
11. **Mapped migration:** deterministic dry-run/APPLY/replay/conflict/unsupported
    and exact financial-value checks ran against PostgreSQL (run 31886409990).
12. **Failure injection:** connection loss and forced transaction failures prove
    fail-closed, atomic operation (run 31886670023).
13. **Fresh restore:** corrupt dump rejection, separate-database restore, 16-table
    hash/count comparison and gated reconciliation executed (run 31886880648).
14. **Unskipped PostgreSQL CI:** final expanded run 31887843535 executed all
    **281 tests without skips**, migrations through 0007, restore, full quality,
    security, dependency, frontend and artifact-evidence gates with no warning.
15. **Live trading impossible:** configuration, adapters and tests retain the
    paper-only/no-network/no-credential boundary in every cited run.

Decision: all fifteen invariants have executed evidence. **P0 is VERIFIED** for
the safety-critical paper platform. This is not approval for live trading or a
claim of production identity/security/provider readiness. Cycle 10 is now the
authorized P1 instrument/calendar foundation.

## Cycle 193 evidence — execution-program Cycle 10

- Objective: establish the first genuine P1 PostgreSQL instrument and calendar
  authority before broad provider integration.
- Schema: migration 0008 adds immutable professional instrument definitions,
  temporal symbol/provider/broker/standard mappings, append-only lifecycle
  events, versioned calendars, weekly sessions and holiday/early-close evidence.
  GiST exclusion constraints reject overlapping symbol, identifier and calendar
  validity ranges at the database boundary.
- Model: records include asset/instrument type, exchange/venue/MIC, current and
  historical symbols, lifecycle/listing, legally optional ISIN/CUSIP, currency/
  unit/precision/timezone/session fields, corporate-action link and optional
  future contract/notice/last-trade/continuous/roll metadata.
- Initial provider-neutral universe: AAPL, SPY, EURUSD spot FX, BTCUSD/ETHUSD
  spot crypto and GLD. GLD is explicitly an `ETF_PROXY`; it is not XAUUSD spot
  or GC futures.
- Calendar semantics: ARCX uses America/New_York DST and append-only holidays/
  early closes; FX uses Sunday 17:00 through Friday 17:00 New York 24x5 windows
  and rollover metadata; crypto is UTC 24x7. Historical resolution requires
  validity and ingestion availability as-of the query.
- Test evidence: PostgreSQL coverage includes symbol change, delisting, early
  close, holiday, DST, FX weekend, crypto 24x7, duplicate-provider/ambiguous-
  symbol rejection, delayed mapping visibility and restart. Restore hashing now
  covers all seven new tables (**23 critical tables total**).
- CI evidence: GitHub Actions [verify run 31888506314](https://github.com/omerasik/investing_tradin_platform/actions/runs/31888506314)
  passed on commit `083a7bf`: PostgreSQL 16 applied migrations through 0008,
  all **284 tests ran without skips**, the fresh restore compared all **23
  critical tables**, and every Ruff, mypy, Bandit, secret, dependency,
  frontend and artifact gate passed.
- Boundary: these versioned convention fixtures are not a licensed feed or a
  complete exchange schedule. No credential, broker, order or live capability
  was added. Status: **VERIFIED**.

## Cycle 194 evidence — execution-program Cycle 11 core

- Objective: establish the provider-neutral US equity/ETF historical-data path
  without falsely accepting third-party terms or claiming fixture data is real.
- Schema/module: migration 0009 and `historical_market_data.py` persist an
  explicitly authorized source, immutable raw observations, normalized values
  and quality status, sealed content-addressed dataset versions and immutable
  membership in PostgreSQL.
- PIT/leakage rules: provider identifiers resolve against temporal instrument
  mappings using separate event and knowledge timestamps; research queries are
  dataset-version-bound, revision-aware and ingestion-time filtered. Values
  marked `LATEST_ADJUSTED` are excluded by default and require an explicit
  caller override.
- Coverage evidence: OHLCV revisions, rejected impossible/negative bars,
  dividends, splits, symbol changes, delistings, raw update rejection, dataset
  sealing, pre-seal invisibility and restart reconstruction. Restore hashing is
  expanded from 23 to **28 critical tables**.
- CI evidence: GitHub Actions [verify run 31889028646](https://github.com/omerasik/investing_tradin_platform/actions/runs/31889028646)
  passed on commit `9337b8f`: PostgreSQL 16 applied migrations through 0009,
  all **288 tests ran without skips**, the fresh restore compared **28 critical
  tables**, and all quality, security, dependency, frontend and artifact gates
  passed. The provider-neutral core is **VERIFIED**.
- External boundary: no provider selection, paid credential, terms acceptance
  or legal/storage approval was provided. The integration uses attributable
  synthetic fixtures only; actual authorized-real-data ingestion is
  `EXTERNAL_BLOCKED` and this evidence is not eligible to be called the
  completed Cycle 11 real-data proof.

## Cycle 195 evidence — execution-program Cycle 12

- Objective: make persisted Data Health a mandatory operational signal gate.
- Schema/module: migration 0010 and `data_health.py` add immutable scoped
  assessments and ordered findings with policy, dataset, time, content-hash and
  summary provenance.
- Detector coverage: missing bars, duplicates, timestamp regression, impossible
  OHLC, invalid volume, staleness, gaps, corporate-action mismatch, provider
  disagreement, timezone/session mismatch and incomplete datasets. Actions are
  exactly INFO, WARN, DEGRADE_CONFIDENCE, BLOCK_INSTRUMENT, BLOCK_STRATEGY,
  BLOCK_ASSET_CLASS and GLOBAL_BLOCK.
- Fail-closed integration: latest applicable global/asset/strategy/instrument
  scope resolves as-of the proposed assessment. A block prevents `VALIDATED`
  signal persistence at both the repository and PostgreSQL trigger boundaries;
  a later clean append-only assessment reopens only its scope.
- Test evidence: every detector/action, empty/clean assessment, persistence,
  application and direct-SQL bypass rejection, clean reopen, immutability and
  restart. Restore hashing expands from 28 to **30 critical tables**.
- CI evidence: GitHub Actions [verify run 31889499296](https://github.com/omerasik/investing_tradin_platform/actions/runs/31889499296)
  passed on commit `4ab25dc`: PostgreSQL 16 applied migrations through 0010,
  all **291 tests ran without skips**, the fresh restore compared all 30
  critical tables, and every quality, security, dependency, frontend and
  artifact gate passed. Status: **VERIFIED**.

## Cycle 196 external block — execution-program Cycle 13

- Required input: an authorized real market dataset. No provider selection or
  legal/storage authorization exists, so a real-data vector/event/golden/
  robustness validation package cannot honestly run. Existing synthetic proofs
  are not alpha and are not being relabelled. Status: `EXTERNAL_BLOCKED`.

## Cycle 197 evidence — execution-program Cycle 14 core

- Objective: establish SEC-style point-in-time company fundamentals while real
  primary-source activation remains externally governed.
- Schema/module: migration 0011 and `pit_fundamentals.py` persist authorized
  source metadata, filing identity/timestamps/fiscal period/revision/provenance
  and filing-bound as-reported plus versioned standardized facts.
- PIT/analytics: a historical query cannot see a filing before both acceptance
  and ingestion and chooses the latest then-known amendment. Transparent
  formulas cover revenue, operating margin, FCF, debt, shares/dilution,
  NOPAT/invested capital/ROIC and capital allocation.
- Test evidence: pre-acceptance invisibility, ingestion delay, amendment
  selection, exact values, immutability, restart and formula failures. Restore
  hashing expands from 30 to **33 critical tables**.
- CI evidence: failed run 31889938442 revealed an untyped nullable PostgreSQL
  metric parameter. GitHub Actions [verify run 31890008661](https://github.com/omerasik/investing_tradin_platform/actions/runs/31890008661)
  passed after commit `88a76af`: migrations through 0011, all **295 tests
  without skips**, a fresh **33-table** restore and all remaining gates. The
  provider-neutral core is **VERIFIED**.
- External boundary: fixtures use a test-only authorization reference. Actual
  SEC retrieval remains `EXTERNAL_BLOCKED` until terms and identifying operator
  configuration are approved; this is not primary-source real-data evidence.

## Cycle 198 evidence — execution-program Cycle 15 core

- Migration 0012 and `pit_macro.py` persist authorized source metadata and a
  controlled policy-rate/CPI/employment/GDP/yield-curve/liquidity-credit
  catalogue. Observation period, initial release, expected/prior, revision,
  release and ingestion times are separate.
- PIT queries choose only the latest revision released and ingested by the
  historical decision time. Tests cover initial/revised values, delay,
  immutability and restart; restore expands to **35 critical tables**.
- Actual authoritative source activation and any licensed expectations are
  `EXTERNAL_BLOCKED`.
- CI evidence: GitHub Actions [verify run 31890332414](https://github.com/omerasik/investing_tradin_platform/actions/runs/31890332414)
  passed on commit `b67a35f`: migrations through 0012, all **297 tests without
  skips**, a fresh **35-table** restore and all quality, security, dependency,
  frontend and artifact gates. Provider-neutral core status: **VERIFIED**.

## Cycle 199 evidence — provider-ingestion framework

- Migration 0013 adds immutable, append-only historical-ingestion checkpoints.
  A fixture adapter records source scope, version stamp, cursor, capture count,
  and explicit `HEALTHY`, `STALE`, or `ERROR`; no fallback is implicit.
- CI [run 31916415858](https://github.com/omerasik/investing_tradin_platform/actions/runs/31916415858)
  passed on `edcefcd`: migrations through 0013, **301 tests without skips**,
  and a fresh restore of **36 critical tables**, including checkpoints. No
  provider was selected, authorized, configured, or called; activation remains
  `EXTERNAL_BLOCKED`.

## Cycle 200 evidence — Feature Platform V2

- Migration 0014 adds immutable `feature_definition_versions` and
  `feature_materializations`. Definitions retain semantic/calculation version,
  family, ownership, requirements, timing/lookback/parameters, policies, range,
  units and lifecycle; materializations retain dataset/instrument, all PIT
  times, source manifest, value/quality and content hash.
- Reads require event, effective, knowledge and computation time to be visible
  at the historical decision and are dataset-version isolated. Tests prove
  delayed visibility, revision selection, deterministic replay, direct-SQL
  immutability and restart. Offline baselines cover returns, trend, momentum,
  volatility and liquidity; unavailable fundamental/macro values are not made up.
- CI [run 31917391040](https://github.com/omerasik/investing_tradin_platform/actions/runs/31917391040)
  passed on `6d9d11b`: migrations through 0014, **304 tests without skips**,
  and a fresh **38-table** restore/reconciliation drill with all configured
  quality, security, dependency, frontend and dashboard gates.
- The official-documentation activation package selects no provider, accepts no
  terms, provisions no credential and calls no source. Real-data, SEC and macro
  activation remain `EXTERNAL_BLOCKED`; live trading remains disabled.

## Cycle 202 evidence — Professional Trend Strategy Engine V2

- Four explicit `RESEARCH_ONLY` definitions cover time-series momentum,
  breakout, multi-horizon trend and volatility-scaled trend. Each immutable
  contract binds strategy/code version, hypothesis/rationale, universe and
  dataset requirements, Cycle 200 feature IDs/versions, parameters, entry/exit/
  invalidation, sizing/exposure, horizon, cost/capacity assumptions, failure
  regimes, limitations and creation time.
- `trend_research_v2.py` resolves PostgreSQL Feature Authority materializations
  as of the decision cutoff and rejects feature/dataset/version mismatch,
  future knowledge, missing/incomplete history and blocking Data Health. Missing
  feature values produce an explicit `UNAVAILABLE` result, never an implicit
  zero. Signal tests prove deterministic future-append invariance.
- One deterministic version-bound run executes the same bounded signal sequence
  through next-period vector accounting, separate iterative accounting, the
  realistic event engine, golden raw/explained/unexplained reconciliation and
  purged/embargoed walk-forward holdout. Parameter selection is recorded before
  holdout and research trial count is retained.
- Capacity, slippage/cost, latency, bootstrap, Monte Carlo, stress, parameter
  stability and multiple-testing evidence is generated and rebound to the exact
  strategy, dataset, feature and cost versions. Scorecard V2 and the immutable
  validation package use the same run ID; real capacity/slippage/impact, regime
  performance and live consistency remain explicitly `UNAVAILABLE`.
- Migration 0016 makes existing normalized strategy definition/version rows
  immutable. PostgreSQL tests cover complete persistence, deterministic replay,
  tamper rejection, restart, package/scorecard binding and the absence of any
  activation event. The restore drill now hashes 48 critical tables, including
  strategy definitions/versions, experiments, walk-forward and golden evidence.
- Fresh PR CI [run 31919611400](https://github.com/omerasik/investing_tradin_platform/actions/runs/31919611400)
  passed on `f3bd1ec`: migration through 0016, **318 tests without skips**,
  matched **48-table** fresh restore/reconciliation, Ruff, mypy ratchet
  **120/120**, zero-error **21-file** critical mypy slice, Bandit, dependency
  audits, SBOM, secret scan, TypeScript, ESLint, Next build and dashboard smoke.
- The final documentation head passed PR CI
  [run 31919806804](https://github.com/omerasik/investing_tradin_platform/actions/runs/31919806804),
  PR #4 merged as `72c48bd`, and exact-merge mainline CI
  [run 31919886932](https://github.com/omerasik/investing_tradin_platform/actions/runs/31919886932)
  passed the same complete workflow. Cycle 202 is `VERIFIED`.
- This remains `SYNTHETIC_ENGINEERING_EVIDENCE_ONLY`. Maximum automatic state is
  `REVIEW_REQUIRED`; there is no strategy activation, paper allocation, live
  authority, provider activation or alpha claim.

## Cycle 203 evidence — Professional Long-Term Investment Engine V2 (VERIFIED)

- Migration 0017 extends the existing normalized investment thesis and evidence
  rows with complete content-addressed contracts, PIT cutoffs and typed evidence;
  it makes theses, evidence and reviews immutable and adds only the missing
  normalized investment-policy and rebalance-candidate authorities.
- `investment_engine_v2.py` reads the PostgreSQL PIT fundamental and macro
  authority contracts, independently rejects future evidence, and requires an
  explicit Data Health status plus assessment IDs. It derives transparent
  company-quality metrics and a finite DCF from exact fact IDs. Missing inputs
  remain `UNAVAILABLE`; no absent value becomes zero or an implicit default.
- Thesis versions retain catalysts, risks, invalidation rules, required metrics
  and macro series, valuation assumptions, parent version, knowledge cutoff,
  implementation version, status and limitations. Drift evidence binds exact
  fact/observation IDs and blocks review when an invalidation rule is breached.
- Investment policy publication rejects non-`INVESTMENT` accounts. Rebalance
  candidates bind policy, holdings hash and analysis IDs; enforce cash,
  concentration and turnover limits; expose only `BLOCKED` or
  `REVIEW_REQUIRED`; and have database-enforced `execution_authority = false`.
- Local verification discovered **323 tests**, passed all locally runnable tests
  with **28 PostgreSQL-only skips**, and passed compileall, Ruff, the complete
  mypy **120/120** ratchet and a zero-error **22-file** critical slice. Alembic
  reports 0017 as the sole head. Hosted PostgreSQL migration, immutability,
  restart and **54-table** restore evidence passed in PR CI
  [run 31920513640](https://github.com/omerasik/investing_tradin_platform/actions/runs/31920513640)
  on `8ed8adf`: all **323 tests without skips**, matched recovery drill, Ruff,
  mypy **120/120**, zero-error **22-file** critical slice, Bandit, dependency
  audits, SBOM, secret scan, TypeScript, ESLint, Next build and dashboard smoke.
  The final PR head passed
  [run 31920627370](https://github.com/omerasik/investing_tradin_platform/actions/runs/31920627370),
  PR #5 merged as `bd38d35`, and exact-merge mainline
  [run 31920718692](https://github.com/omerasik/investing_tradin_platform/actions/runs/31920718692)
  passed the complete workflow. Cycle 203 is `VERIFIED`.
- All Cycle 203 values are deterministic attributed fixtures and retain
  `NOT_INVESTMENT_RECOMMENDATION` and `NO_EXECUTION_AUTHORITY`. No provider,
  signal, paper OMS, broker, or real-capital authority was added.

## Cycle 204 evidence — Regime Engine V2 (VERIFIED)

- `regime_engine_v2.py` binds an immutable `RESEARCH_ONLY` model version to
  exact Feature Authority IDs/semantic versions, a sealed dataset identity/hash,
  professional instrument, per-event point-in-time materializations and Data
  Health assessments. Later feature revisions cannot enter an earlier estimate.
- Eight dimensions cover bull/bear/sideways trend; high/low and
  expanding/contracting volatility; high/low and tightening/easing liquidity;
  risk-on/off; all four growth/inflation quadrants; credit/currency/commodity
  stress, correlation breakdown and crisis. Every available output is a full
  probability distribution with uncertainty; unavailable evidence has no label,
  probability or synthetic zero.
- Rule-based and transparent probabilistic-ensemble methods are compared on
  immutable OOS labels with Brier score and accuracy. HMM, change-point,
  clustering, Bayesian-state and tree methods are explicitly unavailable until
  trained/calibrated evidence exists. Prefix tests guard real-time behavior.
- Regime-dependent risk output is a content-addressed review candidate, not an
  allocation or execution command. Reductions require review; automatic risk
  increases are blocked even within a declared maximum. No strategy activation,
  signal, order or broker route is present.
- Migration 0018 adds immutable normalized model/run, Data Health membership,
  reusable observation/evaluation plus run-membership, and risk-candidate
  authorities. The recovery allow-list expands from 54 to **62 tables**.
- Local verification discovered **328 tests**, passed all runnable tests with
  **29 PostgreSQL-only skips**, compileall, Ruff, mypy **120/120**, a zero-error
  **23-file** critical slice, and the sole Alembic head 0018. PR CI
  [run 31921339310](https://github.com/omerasik/investing_tradin_platform/actions/runs/31921339310)
  on `62a5316` applied migration 0018, ran all **328 tests without skips**,
  matched all **62 restored tables**, and passed Ruff, mypy **120/120**, the
  zero-error **23-file** critical slice, Bandit, dependency audits, SBOM,
  secret scan, TypeScript, ESLint, Next build and dashboard smoke. PR #6 merged
  as `cb3a38c`; exact-merge mainline
  [run 31921534291](https://github.com/omerasik/investing_tradin_platform/actions/runs/31921534291)
  passed the complete workflow. Cycle 204 is `VERIFIED`.
- All inputs and OOS labels are deterministic attributed fixtures. This is
  `SYNTHETIC_ENGINEERING_EVIDENCE_ONLY`, not proof of regime-prediction skill or
  permission to change risk.

## Cycle 205 evidence — Multi-Strategy Portfolio Construction (VERIFIED)

- `portfolio_construction_v2.py` binds a content-addressed `RESEARCH_ONLY`
  policy and run to exact Strategy Version, Scorecard V2, verified Validation
  Package, Regime V2 reduction candidate and Data Health identities.
- Deterministic signal normalization creates strategy sleeves, risk-budgeted
  target weights and marginal/component-risk diagnostics from a declared
  covariance matrix bound to an exact sealed return-history dataset/hash and
  Data Health assessment. Capacity, liquidity, drawdown, decay and regime
  evidence may reduce or disable a sleeve; regime and covariance uncertainty
  cannot raise risk.
- Correlations are stressed toward convergence before target-volatility scaling.
  Gross/net, sleeve, asset/sector/country/currency/broker/exchange/correlation
  cluster, factor, derivative delta, FX and pending-order exposures are checked,
  then the existing independent `portfolio_risk.evaluate_portfolio` engine
  rechecks the exact effective-notional candidate and stress scenario.
- Missing/mismatched/future/blocked evidence, a regime increase, or hidden
  leverage produces `BLOCKED`. Otherwise the maximum state is
  `REVIEW_REQUIRED`; database checks keep automatic authority false. The module
  exposes no signal, order, OMS, broker, allocation-application or activation
  interface.
- Migration 0019 adds nine immutable normalized portfolio policy/run/input,
  covariance, target, constraint and independent-risk tables. The recovery
  allow-list expands from 62 to **71 tables**.
- Local verification discovered **333 tests**, passed all runnable tests with
  **30 PostgreSQL-only skips**, compileall, Ruff, mypy **120/120**, the zero-error
  **24-file** critical slice and the sole Alembic head 0019. After failed run
  `31922120474` exposed and fixed an explicit fixture-column binding, PR CI
  [run 31922197235](https://github.com/omerasik/investing_tradin_platform/actions/runs/31922197235)
  on `6a0d82e` applied migration 0019, ran all **333 tests without skips**,
  matched all **71 restored tables**, and passed Ruff, mypy **120/120**, the
  zero-error **24-file** critical slice, Bandit, dependency audits, SBOM,
  secret scan, TypeScript, ESLint, Next build and dashboard smoke. PR #7 merged
  as `9bf966a7`; exact-merge mainline
  [run 31922415005](https://github.com/omerasik/investing_tradin_platform/actions/runs/31922415005)
  passed the complete workflow. Cycle 205 is `VERIFIED`.
- Inputs are deterministic attributed fixtures. This is
  `SYNTHETIC_ENGINEERING_EVIDENCE_ONLY`, not a portfolio-performance, alpha,
  calibrated-covariance or capital-allocation claim.

## Cycle 206 evidence — News/Event Intelligence Core (VERIFIED)

- `news_event_intelligence.py` binds each source policy to exact terms,
  authorization reference, raw-storage/derived-use rights, permitted languages
  and reliability. The source remains `CONFIGURATION_ONLY`, and the database
  enforces false provider activation.
- Immutable document revisions preserve provider/root IDs, published,
  source-updated and ingested timestamps, URLs, sanitized headlines, content/raw
  hashes, language, official/reported/rumor state and explicit correction,
  retraction or follow-up lineage. External prompt-like text is inert, sanitized
  and blocking rather than interpreted.
- Deterministic content/headline deduplication retains canonical and duplicate
  members. Professional-instrument links carry method, confidence, ambiguity and
  evidence; event extractions retain versioned taxonomy/model, novelty, urgency,
  uncertainty, horizon, facts and limitations.
- Rights, language, late ingestion, untrusted content, rumor, ambiguous links,
  future evidence and blocked Data Health all fail closed. Point-in-time reads
  select only the latest then-known revision; retraction produces `WITHDRAWN`
  with zero confidence rather than leaving the original evidence valid.
- Research output is content-addressed and limited to `BLOCKED`,
  `REVIEW_REQUIRED` or `WITHDRAWN`; confidence action can only maintain, reduce
  or withdraw. Database checks enforce research-only and false automatic
  authority. No provider acquisition, strategy activation, signal, order, OMS,
  broker or execution route exists.
- Migration 0020 adds ten immutable source/document/link/extraction/cluster/
  lineage/assessment/candidate tables. The recovery allow-list expands from 71
  to **81 tables**. Local verification discovered **340 tests**, passed all
  runnable tests with **31 PostgreSQL-only skips**, compileall, Ruff, mypy
  **120/120**, the zero-error **25-file** critical slice, Bandit and the sole
  Alembic head 0020. After failed run `31922852608` exposed and fixed only an
  invalid UUID-vs-text negative test predicate, PR CI
  [run 31922911169](https://github.com/omerasik/investing_tradin_platform/actions/runs/31922911169)
  on `275e230` applied migration 0020, ran all **340 tests without skips**,
  matched all **81 restored tables**, and passed every configured backend,
  security, dependency, frontend and dashboard gate. PR #8 merged as `8b2b3a15`;
  exact-merge mainline
  [run 31923127659](https://github.com/omerasik/investing_tradin_platform/actions/runs/31923127659)
  passed the complete workflow. Cycle 206 is `VERIFIED`.
- All documents, labels and entity mappings are deterministic attributed
  fixtures. This is `SYNTHETIC_ENGINEERING_EVIDENCE_ONLY`, not evidence of
  provider rights, mapping/classification accuracy, multilingual performance,
  strategy value or alpha.

## Cycle 207 evidence — Observability/SRE V2 (VERIFIED)

- `observability_sre_v2.py` binds telemetry and operations evidence to exact
  service version, build SHA and local/CI/staging-candidate environment labels.
  Structured log/span/metric events require trace/span correlation and reject
  secret-shaped keys or values instead of best-effort masking.
- Dependency and business-health probes distinguish healthy, degraded and
  unavailable evidence with trace, latency, reason and evidence reference. A
  generic green endpoint cannot substitute for these probes.
- SLO policy is structurally `CANDIDATE_ONLY` and unapproved. SLI windows retain
  numerator, denominator and baseline count; insufficient baseline remains
  explicit even when a ratio can be calculated. All claims are
  `ENGINEERING_EVIDENCE_ONLY`.
- Alert policies require severity, owner, runbook, escalation, deduplication
  window and condition. Alert status is reconstructed from immutable ordered
  events; incidents require owner/runbook and a post-incident review to resolve.
  Failure drills retain injected fault, expected/observed safeguard and measured
  recovery time.
- Migration 0021 adds ten immutable SRE tables and expands the recovery manifest
  from 81 to **91 tables**. Local verification discovered **346 tests**, passed
  all runnable tests with **32 PostgreSQL-only skips**, compileall, Ruff, mypy
  **120/120**, the zero-error **26-file** critical slice, Bandit and the sole
  Alembic head 0021. PR CI
  [run 31923500129](https://github.com/omerasik/investing_tradin_platform/actions/runs/31923500129)
  on `112adff` applied migration 0021, ran all **346 tests without skips**,
  matched all **91 restored tables**, and passed every configured backend,
  security, dependency, frontend and dashboard gate. Exact-merge mainline
  [run 31923709319](https://github.com/omerasik/investing_tradin_platform/actions/runs/31923709319)
  passed the complete workflow on merge `2e3b701`; Cycle 207 is `VERIFIED`.
- This is not a production deployment, approved SLO, operational on-call route,
  managed telemetry service, cloud rollback, staged soak or availability claim.

## Cycle 208 evidence — PostgreSQL-backed operator workspaces (VERIFIED)

- `operator_dashboard.py` is the single read/query projection layer over the
  existing Feature Authority, Strategy Scorecard V2, Regime V2, Portfolio
  Construction V2, News/Event V2 and SRE V2 tables. It uses read-only
  transactions, deterministic ordering, limits/offsets, bounded time filters and
  point-in-time feature predicates; FastAPI handlers contain no scattered SQL.
- Protected typed `GET` contracts expose exact definition/version, dataset,
  event/effective/knowledge/computed time, source manifest, evidence hash,
  limitation and state fields. Metric evidence (`MEASURED`, `ASSUMED`,
  `UNAVAILABLE`) remains distinct from workspace availability. Missing feature
  values remain `UNAVAILABLE` and are never replaced with zero or recomputed in
  the frontend.
- Regime output displays multidimensional probabilities/uncertainty and permits
  only maintained/reduced/blocked review evidence; it cannot increase global
  risk limits. Portfolio construction displays requested risk budgets, review
  weights, marginal/component risk, covariance classification, reductions,
  constraints and rejected sleeves without an apply/execute action. Fixture
  covariance remains `NO_REAL_PROVIDER_BACKED_COVARIANCE_EVIDENCE`.
- News source terms/rights, published/updated/ingested times, correction/
  retraction lineage, instrument links, category/novelty/credibility/
  uncertainty/urgency/horizon, fingerprint and provenance are read-only.
  Provider activation remains database-enforced false and the UI displays
  `EXTERNAL_BLOCKED`; fixtures are not presented as live news.
- SRE views distinguish candidate `TARGET` values from `MEASURED` SLI windows
  and expose dependency, PostgreSQL, freshness, reconciliation, recovery drill,
  incident and kill-switch states. The Command Center only summarizes latest
  evidence IDs and links back to these authoritative workspaces.
- The Next proxy accepts only allowlisted authority reads and resolves the
  operator credential server-side. A separate required dashboard-view bearer
  protects page/API viewing and missing configuration fails closed. API tests
  prove missing/invalid auth rejection, operator success, controlled invalid
  IDs/timestamps/ranges,
  credential/DSN omission and absent mutation verbs. No page load contacts a
  provider, runs research, changes risk or reaches broker/OMS submission.
- Local validation discovered **350 tests**: all runnable tests pass and **33
  PostgreSQL tests skip honestly** because `POSTGRES_TEST_DSN` is absent. The
  new module has zero critical mypy errors and the complete ratchet remains
  **120/120**. Compileall, Ruff, TypeScript, ESLint, Next production build,
  dashboard HTTP smoke and the local Playwright unconfigured fail-closed test
  pass. Ten configured Playwright cases cover the full exit matrix and CI runs
  them against disposable PostgreSQL evidence after the no-skip authority suite.
- Final PR #10 CI [run 32276487834](https://github.com/omerasik/investing_tradin_platform/actions/runs/32276487834)
  passed on head `39c3885`: all **351 Python tests ran without skips**, the
  **91-table** fresh restore/reconciliation matched, Ruff, mypy **120/120**, the
  zero-error **28-file** critical slice, Bandit, dependency audits, SBOM, secret
  scan, TypeScript, ESLint, Next build, dashboard smoke, pinned Chromium install
  and all **10 configured PostgreSQL browser cases** passed. PR #10 merged as
  `24eebc4`; exact-merge mainline
  [run 32276800878](https://github.com/omerasik/investing_tradin_platform/actions/runs/32276800878)
  passed the same complete workflow.
- No migration was added because Cycle 208 projects existing immutable objects.
  The 91-table restore manifest is unchanged. Cycle 208 is `VERIFIED` for this
  bounded engineering scope, and live trading remains `DISABLED`.

## Cycle 210 evidence — social/narrative intelligence core (VERIFIED)

- `social_narrative_intelligence.py` adds versioned provider-neutral policy,
  observation, deterministic cluster, metric-window and PostgreSQL store
  contracts. Rights, derived/raw use, permitted classes/languages, geographic
  processing, hashed authors, sanitized untrusted text and PIT clocks are
  explicit. Provider activation is structurally false.
- Windows separately retain retail sentiment, professional commentary, news
  amplification, automated spam, promotional activity and organic discussion.
  They calculate mention volume/acceleration, unique-author growth, bot
  likelihood, sentiment/change/disagreement/emotion, influencer concentration,
  language and lawful geography, spam/coordination/pump risk, narrative
  emergence/persistence and price/sentiment divergence.
- Missing rights, derived use, raw/geographic permission, PIT membership or Data
  Health fail closed. High pump risk is blocked. Evidence is fixed to
  `SYNTHETIC_ENGINEERING_EVIDENCE_ONLY`, research-only, false as a standalone
  trigger and false as automatic authority; no signal/order/OMS/broker path is
  imported or created.
- Migration 0022 adds six immutable tables and expands fresh-restore comparison
  from 91 to **97 tables**. The PostgreSQL test covers idempotent writes, PIT
  visibility, restart, immutable no-authority constraints and unchanged order/
  activation counts.
- Local verification discovers **357 tests**, passes **323** and explicitly
  skips **34 PostgreSQL tests**. Compileall, Ruff, the mypy **120/120** ratchet
  and a zero-error new-module slice pass. Initial PR run `32280620168` exposed
  and rejected an unsupported JSONB object-length function before tests; the
  exact-key constraint was replaced with supported key containment. Corrected
  PR run `32280796788` applied migration 0022, ran all **357 tests without
  skips**, matched all **97 restored tables** and passed every configured
  backend, security, dependency, frontend, build, smoke and browser gate.
  Real-source activation, measured classifier quality, feature integration and
  operator UI remain incomplete.
- Final PR-head run `32281204589` passed the complete workflow; PR #13 merged as
  `4606848e8fd1aae19c7dde85be4a067ecd5ea9b9`, and exact-main run
  `32281500037` passed the same complete workflow on that merge commit.

## Cycle 211 evidence — signal lifecycle operations and Explorer (VERIFIED)

- Signal lifecycle events now require actor, reason and evidence references,
  reject time regression, remain append-only and drive PIT PostgreSQL state.
  The bounded expiry batch is idempotent and uses locked/skip-locked proposal
  selection; expired evidence cannot adapt to the risk contract.
- Migration 0023 adds immutable `runtime_signal_lifecycle_events`. Proposal,
  validation and lifecycle tables are all restore-critical, raising the target
  from 97 to **100 tables**.
- The protected typed GET-only signal route and allowlisted Next proxy feed a
  read-only Signal Explorer with validation, expiry, reason, contradicting
  evidence and full timeline. There is no activation, mutation, order, OMS,
  broker or automatic authority control.
- PR-head run `32283931250` verifies migration 0023, PostgreSQL restart and
  immutability, all **358 tests without skips**, all **100 restore-critical
  tables**, compileall, Ruff, mypy ratchet and zero-error critical slice,
  Bandit, dependency audit, SBOM, secret scan, TypeScript/ESLint, production
  build, fail-closed proxy smoke and all eleven protected browser scenarios.
- PR #14 merged as `c19e32de5bb791cfb48e79c942d9221d6c64b9d9`;
  exact-main run `32284687492` passed the same complete workflow.

## Cycle 212 evidence — per-trade stop and gap-loss enforcement (VERIFIED)

- Reviewed risk policies may configure only the complete atomic control set:
  maximum per-trade loss, maximum stop-distance fraction and a conservative
  gap buffer. The composed paper runtime refuses policies that omit the set.
- Risk binds the intent to the detailed validated signal's direction, entry
  range and stop. It records entry/stop prices, distance, loss at stop,
  gap-adjusted stop/loss and policy limits, and rejects every missing, invalid,
  mismatched or breached condition before paper submission.
- Keyed SQLite and immutable PostgreSQL pre-trade payloads retain the exact
  calculation. Migration 0024 adds a validated JSON-shape constraint; it adds
  no table and no execution or broker authority.
- PR-head run `32286392247` verifies migration 0024, all **364 tests without
  skips**, all **100 restore-critical tables**, PostgreSQL restart and immutable
  calculations, compileall, Ruff, the **117/117** mypy ratchet, zero-error
  **34-file** critical slice, Bandit, dependency audit, SBOM, secret scan,
  production build, fail-closed proxy smoke and protected browser scenarios.
- PR #15 merged as `aa357de89985a62e22eec72df9def7d85f3bd211`;
  exact-main run `32287192826` passed the same complete workflow.

## Cycle 213 evidence — atomic risk-violation operations (VERIFIED)

- Migration 0025 adds immutable PostgreSQL operational-alert transition events,
  a concurrency-safe active fingerprint and a validated pre-trade rejection
  payload shape. The restore manifest expands from 100 to **102 tables**.
- The composed PostgreSQL paper runtime opens a local operator alert in the same
  transaction as every rejected final assessment. Kill-switch rejection is
  critical; other bounded risk/portfolio rejection is warning severity. Payloads
  retain only intent/account/instrument/signal/policy identifiers, notional and
  reasons; no credential, external delivery or broker authority is introduced.
- Daily notional is reserved only when both individual and portfolio decisions
  approve. Tests prove portfolio rejection creates no reservation, identical
  concurrent rejection produces one decision/alert/open event, acknowledgement
  survives restart, and injected alert-event failure rolls the decision back.
- Local verification discovers **367 tests**, passes **330** and explicitly
  skips **37 PostgreSQL-only tests**. Compileall, Ruff, Bandit, the **117/117**
  mypy ratchet and changed-file zero-error slice pass. PR-head run `32288130114`
  applies migration 0025, runs all **367 tests without skips**, matches all
  **102 restore-critical tables**, passes the widened zero-error **35-file**
  slice and every configured quality, security, supply-chain, build, smoke and
  protected browser gate.

## Cycle 214 evidence — simulated paper operations evidence (VERIFIED)

- Migration 0026 adds immutable `paper_execution_quality_evidence` and
  `paper_shadow_rehearsal_evidence`; both accept only
  `SIMULATED_PAPER_REFERENCE`. The restore manifest expands from 102 to
  **104 tables**.
- Terminal execution evidence requires exact fill quantity and VWAP
  reconciliation, a versioned policy parameter set, attributable reference
  prices, bounded 12-decimal semantics, fill IDs, timezone-aware timing and a
  canonical hash independently verified on write and read. It records fill
  ratio, VWAP, directional arrival/decision slippage, realized filled-quantity
  shortfall and intent-to-first/completion-fill latency.
- Threshold breaches and simulated primary/shadow divergence open local warning
  alerts in the same transaction. Tests prove idempotent replay, restart,
  immutable rows, alert creation and rollback when the alert event write fails.
- Limitations are persisted, not inferred: latency is not venue-ack timing,
  shortfall omits unfilled opportunity cost/fees, and the rehearsal has no live
  data or broker comparison. It satisfies no sandbox, operational-shadow,
  strategy-promotion or live-activation gate.
- Local verification discovers **372 tests**, passes **334** and explicitly
  skips **38 PostgreSQL-only tests**. PR-head run `32290318303` applies migration
  0026, runs all **372 tests without skips**, matches **104 restore-critical
  tables**, passes the **117/117** mypy ratchet, zero-error **36-file** critical
  slice and every configured quality, security, supply-chain, build, smoke and
  protected browser gate. Initial run `32290146999` exposed an integration-test
  isolation assumption about valid prior active alerts; the corrected assertion
  requires the new alerts without denying retained Cycle 213 evidence.

## Cycle 215 evidence — durable job monitoring and local routing (VERIFIED)

- Migration 0027 adds four immutable tables for versioned job policy, terminal
  run, alert-route policy and pending local-outbox evidence. The restore
  manifest expands from 104 to **108 tables**.
- Job policies bind interval, grace, owner, runbook, approver, effective time,
  enabled state and canonical hash. Terminal `SUCCEEDED`, `FAILED` or `SKIPPED`
  runs bind schedule/start/completion, idempotency key, string-only summary and
  canonical hash. Due/overdue evaluation uses only point-in-time approved policy
  and the latest successful run.
- The monitor never invokes a job. It opens/deduplicates one local overdue
  warning and appends a time-monotonic recovery transition after a successful
  run makes the schedule current.
- Versioned routes accept only `LOCAL_OUTBOX` and an opaque allowlisted
  destination name. Matching alerts enqueue one immutable
  `PENDING_EXTERNAL_DELIVERY` record. There is no endpoint, credential,
  transport, retry, attempt or delivery claim.
- PostgreSQL tests prove policy/run idempotency, restart, mutation rejection,
  overdue/open/route/recovery behavior and full rollback when outbox insertion
  fails. Local verification discovers **377 tests**, passes **338** and skips
  **39 PostgreSQL-only tests**. PR-head run `32292245989` applies migration 0027,
  runs all **377 tests without skips**, matches **108 restore-critical tables**,
  passes the **117/117** mypy ratchet, zero-error **37-file** critical slice and
  every configured quality, security, supply-chain, build, smoke and protected
  browser gate.

## Cycle 216 evidence — non-destructive retention and object manifests (VERIFIED)

- Migration 0028 adds immutable `retention_policy_versions`,
  `object_evidence_manifests` and `retention_evaluations`; restore coverage
  expands from 108 to **111 tables**.
- Policies bind classification, positive duration, legal hold, owner, approver,
  effective time, enabled state and canonical hash. The database fixes authority
  to `REVIEW_ONLY_NO_DELETE`.
- Manifests retain opaque catalog/source references, artifact kind, media type,
  byte size, SHA-256, exact policy and capture time. `MANIFEST_ONLY` is the sole
  storage state; no URI, endpoint, credential or object byte crosses this API.
- Point-in-time evaluation returns `RETAIN` for active windows, legal holds and
  disabled policies. Once a window expires it may return only
  `ELIGIBLE_FOR_REVIEW`; the schema contains no deletion disposition and the
  store exposes no deletion method.
- PostgreSQL tests prove policy/manifest replay, injected evaluation rollback,
  idempotency conflict rejection, restart, hash reconstruction and direct delete
  rejection. Local verification discovers **382 tests**, passes **342** and
  skips **40 PostgreSQL-only tests**. PR-head run `32293960662` applies migration
  0028, runs all **382 tests without skips**, matches **111 restore-critical
  tables**, passes the **117/117** mypy ratchet, zero-error **38-file** critical
  slice and every configured quality, security, supply-chain, build, smoke and
  protected browser gate.

## Cycle 217 evidence — HTTP hardening and automated accessibility (VERIFIED)

- The API applies no-store, restrictive API CSP, frame denial, MIME sniffing
  prevention, no-referrer, permissions isolation and same-origin opener/resource
  headers to success and controlled-error responses. Production also emits HSTS;
  paper/production remove `/docs`, `/redoc` and `/openapi.json`.
- Invalid bearer credentials return `WWW-Authenticate: Bearer`. This does not
  relabel development authentication as OIDC, MFA, RBAC or hardened sessions.
- The Next dashboard applies corresponding headers to `/` and `/api/*` while
  retaining its separate view-token boundary. At Cycle 217, framework hydration
  still needed inline script/style CSP allowances; Cycle 223 supersedes that
  limitation with request-bound nonces and `strict-dynamic`.
- `@axe-core/playwright` scans the complete fail-closed and configured pages for
  WCAG A/AA. CI audits development/test as well as production frontend packages.
- Local verification discovers **383 tests**, passes **343** and skips **40
  PostgreSQL-only tests**; the built fail-closed dashboard passes both browser
  tests including zero Axe violations. PR-head run `32295559967` runs all
  **383 tests without skips**, matches **111 restore-critical tables**, passes
  the **117/117** mypy ratchet, zero-error **39-file** critical slice, production
  build/smoke and all **12 configured browser scenarios**, including zero Axe
  WCAG A/AA violations.

## Cycle 218 evidence — least-privilege operator permissions (VERIFIED)

- The temporary bearer identity now binds a server-owned subject to exactly one
  deployment-owned role: viewer, researcher, data-steward, risk-reviewer,
  auditor or operator. The environment default is viewer; unknown roles fail
  closed as unavailable and no request can supply or elevate a role.
- Read evidence, research creation/backtests, fundamental/ingestion stewardship,
  portfolio-risk review, alert acknowledgement and audit writing use explicit
  permissions. Valid credentials without permission receive 403; authentication
  failure remains 401 with a bearer challenge; missing deployment identity/role
  configuration receives 503.
- Tests prove specialized roles cannot cross command boundaries, only operator
  has the complete permission set, and stored actor attribution uses the
  authenticated subject instead of request data. This static token mapping is
  not OIDC, MFA, managed RBAC, hardened sessions or durable authorization audit.
- Local verification discovers **388 tests**, passes **348** and skips **40
  PostgreSQL-only tests**. PR-head run `32297293629` runs all **388 tests without
  skips**, matches **111 restore-critical tables**, passes the **117/117** mypy
  ratchet, zero-error **39-file** critical slice and every configured quality,
  security, supply-chain, production-build, smoke and browser gate.

Exact merged-main run `32298149573` verifies Cycle 218 unchanged on commit
`6db68e7cb23d5051ca1fe75617a62fdc73e0abc3`.

## Cycle 219 evidence — hardened non-root research API container (VERIFIED)

- The research API image pins Python 3.12.11 by exact tag and multi-architecture
  digest, installs an exact runtime resolution and copies only the source tree
  through a deny-by-default Docker context. It embeds no operator token and its
  final process is UID/GID 10001.
- Hosted CI runs the actual image with a read-only root filesystem, every Linux
  capability dropped, no-new-privileges and a bounded no-exec tmpfs. Readiness
  must report `local_research`, paper trading enabled and live trading disabled.
- Runtime probes verify process UID 10001 and the authorization boundary:
  anonymous audit read 401, authenticated viewer read 200 and viewer write 403.
- Local verification discovers **393 tests**, passes **353** and skips **40
  PostgreSQL-only tests**. PR-head run `32298849742` runs all **393 tests without
  skips**, matches **111 restore-critical tables**, passes the **117/117** mypy
  ratchet, zero-error **39-file** critical slice and every configured quality,
  security, supply-chain, container, production-build, smoke and browser gate.
- This is a SQLite-backed local-research artifact, not a production/PostgreSQL
  deployment. At Cycle 219, image signing/provenance, registry policy, IaC/orchestration,
  network/TLS policy, rollback and staging soak remain open.
  The workstation's Linux Docker daemon is unavailable; hosted CI is the
  authoritative container build/runtime evidence.

Exact merged-main run `32299780980` verifies Cycle 219 unchanged on commit
`7710fbd4a9fad38f6c2a700f5695119c51434274`.

## Cycle 220 evidence — container vulnerability and SBOM gate (VERIFIED)

- The built image now uses Python 3.12.14/Debian 12.15 pinned by exact tag and
  multi-architecture digest. This replaces the stale Python 3.12.11/Debian
  12.12 base after the first hosted scan exposed 61 HIGH/CRITICAL findings,
  including fixable OpenSSL, GnuTLS, Kerberos and PAM packages.
- Trivy 0.73.0 is separately digest-pinned. It scans a saved read-only archive
  without access to the Docker socket and itself runs non-root/read-only with
  every capability dropped, no-new-privileges and bounded temporary storage.
- CI retains the complete JSON inventory and CycloneDX 1.7 image SBOM even when
  the later policy gate fails. The policy rejects an EOL base or any fixable
  HIGH/CRITICAL finding; it does not hide vendor-unfixed findings from evidence.
- PR-head run `32300815517` runs all **397 tests without skips**, matches **111
  restore-critical tables**, passes the **117/117** mypy ratchet, zero-error
  **39-file** critical slice and every configured gate. The SBOM has **124
  components**. The report has **212 total findings**, including **26
  vendor-unfixed HIGH/CRITICAL findings** and **zero fixable HIGH/CRITICAL
  findings**. This is not a vulnerability-free claim or a permanent waiver.
- Registry-native OCI signing/publication, registry policy, IaC/orchestration, deployment
  secrets/network/TLS, rollback and staging soak remain open. The workstation
  Linux Docker daemon remains unavailable; hosted CI is authoritative.

Exact merged-main run `32301746841` verifies Cycle 220 unchanged on commit
`a9ca933245512b7f207f84201691719025b79ff6`.

## Cycle 221 evidence — signed research-image archive attestations (VERIFIED)

- CI compresses the exact scanned image, writes a portable SHA-256 checksum and
  retains both files. The official GitHub `actions/attest` v4.2.1 action is
  commit-pinned and receives only OIDC plus attestation write authority.
- Separate Sigstore-signed SLSA provenance and CycloneDX SBOM attestations bind
  the retained archive. Both signed bundles are retained and `gh attestation
  verify` independently validates both predicates against this repository.
- Untrusted fork PRs receive no attestation authority. Registry publication,
  storage records and package permissions are absent; no cloud/provider/broker
  credential or execution authority is introduced.
- PR-head run `32302388728` runs all **401 tests without skips**, matches **111
  restore-critical tables**, passes the **117/117** mypy ratchet, zero-error
  **39-file** critical slice and every configured gate. The downloaded
  **56,877,312-byte** archive matches its checksum and returns one verified SLSA
  result plus one verified CycloneDX result. GitHub records attestation IDs
  `41715852` and `41715861`.
- This is signed evidence for a file artifact, not a signed/published OCI
  manifest, registry/release/deployment record or reproducible-build proof.
  Registry-native signing, artifact lifecycle policy, IaC/orchestration,
  rollback and staging soak remain open.

## Cycle 222 evidence — verified external-session boundary (VERIFIED)

- `external_identity.py` consumes only an injected verifier's already-verified
  claims. It rechecks exact HTTPS issuer, audience, timezone-aware issue/expiry,
  maximum age and required authentication methods, then maps allowlisted groups
  to exactly one server-owned role. Client requests cannot select roles.
- External-session API composition requires a durable authorization sink.
  Every protected allow/deny is content-hashed and binds subject, permission,
  outcome, role, authentication method and immutable mapping-policy UUID/version;
  only the provider session-ID hash is retained. Audit failure blocks access.
- Migration `20260822_0029` makes mapping policies and decisions append-only.
  PostgreSQL tests prove policy idempotency, exact restart reconstruction,
  database mutation rejection and content-hash tamper rejection.
- PR-head run `32547343608` runs all **408 tests without skips**, matches all
  **113 restore-critical tables**, passes the **117/117** mypy ratchet,
  zero-error **40-file** critical slice and every configured security,
  supply-chain, container, attestation, frontend and browser gate.
- No JWT decoder, IdP network call, credential, key-rotation/revocation workflow
  or production session is present. The local bearer default remains; selecting
  and independently accepting an external identity deployment is still required.

Exact merged-main run `32547868925` verifies Cycle 222 unchanged on commit
`76eb731f5abdd183b116d3d808b78e290511fd0d`.

## Cycle 223 evidence — request-nonce dashboard CSP (VERIFIED)

- `web/proxy.ts` generates a fresh 32-hex cryptographically random nonce per
  request and propagates one policy through the request CSP, `x-nonce` and
  response CSP. Script/style
  directives use that nonce, scripts require `strict-dynamic`, and
  `unsafe-inline` is absent. Authentication failures receive the same strict
  policy; the page remains explicitly dynamic.
- Source contracts prevent static Next.js headers from silently restoring the
  old policy. Production smoke checks authenticated and rejected responses.
  Protected Playwright tests bind every rendered script through its reflected
  nonce property, prove a second request rotates the nonce and retain Axe WCAG
  A/AA coverage.
- PR-head run `32548653129` runs all **411 tests without skips**, matches all
  **113 restore-critical tables**, passes the **117/117** mypy ratchet,
  zero-error **40-file** critical slice and every configured security,
  supply-chain, container, attestation, frontend, smoke and browser gate.
- This closes the known dashboard `unsafe-inline` gap. It does not provide TLS,
  OIDC, session lifecycle, managed secrets, manual assistive-technology or
  measured performance acceptance, and a deployment proxy must preserve the
  request-specific policy rather than cache or replace it.

Exact merged-main run `32549205078` verifies Cycle 223 unchanged on commit
`d728db7143934dabfb58488b9d46738deda57111`.

## Cycle 224 evidence — immutable chronological model evaluation (VERIFIED)

- `model_evaluation.py` evaluates already-produced binary predictions on a
  strictly chronological holdout. The content-addressed policy must predate the
  training cutoff, requires a minimum holdout and permits only the immediate
  successor in the declared naive-to-ensemble/RL complexity sequence.
- Every observation binds candidate/predecessor probabilities, realized outcome
  and return, source identity, explanation base and stable per-feature local
  contributions. Hash, chronology, split, uniqueness, feature consistency,
  contribution reconciliation and two-class gates fail closed.
- The deterministic report measures precision, recall, F1, ROC-AUC, PR-AUC,
  Brier, log loss, information coefficient, calibration/ECE, first/second-half
  Brier stability and economic value after cost. Pre-approved predecessor-
  relative thresholds yield only `BLOCKED` or `REVIEW_ELIGIBLE`.
- Migration `20260822_0030` retains immutable policy versions, reports and exact
  observations. Review-eligible evidence may be appended to the existing model
  registry, but manual registry approval remains a distinct operation.
- PR-head run `32549927978` runs all **417 tests without skips**, matches all
  **116 restore-critical tables**, passes the **117/117** mypy ratchet,
  zero-error **41-file** critical slice and every configured security,
  supply-chain, container, attestation, frontend, smoke and browser gate.
- The evaluator neither trains nor invokes a model and cannot serve predictions,
  create a signal/order or raise risk. Its attributed deterministic fixture is
  engineering evidence only; permutation/SHAP or causal explanations,
  historical analogues, scenario sensitivity, production degradation
  monitoring, empirical alpha and real-data acceptance remain open.

Exact merged-main run `32550384273` verifies Cycle 224 unchanged on commit
`7186d01a88d20b006c6903ee4f354feaef536423`.

## Cycle 225 evidence — point-in-time internal research retrieval (VERIFIED)

- Approved, content-addressed policies constrain source kinds, role access,
  result count, distinct-source diversity and query-term coverage.
- Evidence chunks bind source/version, instrument, title/text, observation and
  availability timestamps, invalidation time and allowed roles. Future,
  invalidated, wrong-role/instrument and disallowed evidence is excluded.
- Deterministic reports retain ranked lexical scores, matched terms, exact
  excerpts, source timestamps and chunk hashes. Only `COMPLETE` reports create
  source references accepted by the existing structured-agent request;
  `INSUFFICIENT_EVIDENCE` fails closed.
- Migration `20260822_0031` makes policies, chunks, reports and results
  immutable. Hosted tests prove replay, restart, relational/hash binding and
  direct mutation rejection. Run `32551034230` passes all **423 tests without
  skips**, all **120 restore-critical tables**, the **117/117** mypy ratchet and
  zero-error **42-file** critical slice.
- This is attributed lexical fixture evidence, not semantic truth verification,
  external ingestion, a deployed model/vector service or natural-language
  answer-quality proof. It has no tool, signal, order, risk or approval authority.

Exact merged-main run `32551428312` verifies Cycle 225 unchanged on commit
`f831791ccd6de18311aa5dc8bd6a494296d5acab`.

## Cycle 226 evidence — retrieval-bound agent answer evaluation (VERIFIED)

- `agent_answer_evaluation.py` accepts only a `COMPLETE` retrieval report and a
  matching structured agent output. Workflow, instrument, role, policy approval
  and evaluation timestamps must align; every fact and inference requires an
  exact binding to retrieved source references.
- The policy gates per-claim token overlap, aggregate support, citation
  utilization, distinct sources, declared confidence and missing-data disclosure.
  Confidence is capped by retrieval query coverage. Causal phrases fail closed
  because lexical evidence cannot validate causation.
- Migration `20260822_0032` retains immutable policy, report and per-claim rows.
  Reports bind the exact evaluation-policy content hash and the immutable
  retrieval report. PostgreSQL tests prove duplicate replay, restart
  reconstruction and direct mutation rejection; restore comparison covers all
  three new tables.
- Initial PR runs `32551944909` and `32552022891` exposed shared fixed policy and
  request identities between separately persisted retrieval fixtures. The test
  now uses unique policy and request identities. Corrected run `32552094284`
  passes all **429 tests without skips**, all **123 restore-critical tables**,
  the **117/117** mypy ratchet, zero-error **43-file** slice and every configured
  security, supply-chain, container, frontend and browser gate.
- Outcomes remain `BLOCKED` or `REVIEW_ELIGIBLE`. This is deterministic lexical
  engineering evidence, not semantic factuality, source-truth, causal-validity
  or external-model acceptance. It cannot invoke a model/tool, create a signal/
  order, alter risk, approve an action or enable live trading.

Exact merged-main run `32552654160` verifies Cycle 226 unchanged on commit
`92dfb04e685e5cb5c5e8e2e0a0f543e9ca193792`.

## Cycle 227 evidence — model sensitivity and degradation (VERIFIED)

- `model_monitoring_evidence.py` accepts only an untampered, immutable Cycle 224
  `REVIEW_ELIGIBLE` report. A pre-approved policy requires complete evaluated-
  feature scenario coverage and thresholds probability shift, confidence
  degradation and all eight specified drift dimensions.
- Scenarios bind model/feature, perturbation, baseline and perturbed probability/
  confidence, observation time and source. Degradation observations separately
  cover data, feature, prediction, calibration, performance, regime, execution
  and cost. Cross-model, missing, future and hash-tampered evidence fails closed.
- Outcomes are `NO_THRESHOLD_BREACH_OBSERVED` or
  `DEGRADED_REVIEW_REQUIRED`; neither changes registry state or risk. Migration
  `20260822_0033` binds immutable policy/report/child rows to exact policy and
  Cycle 224 report hashes. Restart reads reconstruct and re-hash every child.
- PR-head run `32553281343` applies migration 0033, runs all **435 tests without
  skips**, reconciles all **127 restore-critical tables**, passes the **117/117**
  mypy ratchet and zero-error **44-file** slice, and completes every configured
  security, supply-chain, container, frontend and browser gate.
- Supplied fixture scores are not production drift or model-quality acceptance.
  The layer does not invoke or perturb a model, calculate real monitoring scores,
  produce causal/permutation/SHAP claims, create a prediction/signal/order,
  increase risk, approve a model or enable live trading.

Exact merged-main run `32553765217` verifies Cycle 227 unchanged on commit
`8585e9c915274b79eeada1edd3879e982e30b729`.

## Cycle 228 evidence — scheduled reporting and cost governance (VERIFIED)

- `governance_reporting.py` enumerates all 13 required report types, maps them
  to daily/weekly/monthly/quarterly/on-demand cadence and binds every report to
  exact content-addressed operational-job policy and successful run evidence.
  Incompatible intervals, tampering, failed runs and generation before period
  close fail closed.
- Every report retains separate fact, model-estimate, inference, unverified and
  missing-data sections. Monthly cost reports require all 12 specified cost
  categories under one of the five required budget-mode catalogue values.
  Missing coverage blocks; total/category breaches require review.
- Dataset/model value assessments compare supplied measurable-value estimates
  with incremental cost under a pre-approved ratio. Proposed AI inference is
  not justified when deterministic code is available. Report execution and
  procurement authority are database-enforced as `NONE`.
- Migration `20260822_0034` adds seven immutable policy/evidence/report tables
  and exact composite policy/run hash foreign keys. Store writes re-derive the
  report or assessment from registered evidence; restart reads re-hash the full
  graph. Backup/restore reconciliation covers all 134 critical tables.
- Initial run `32554874033` exposed incorrect persistent-connection read usage
  and a shared job-fixture ordering collision. Both were corrected. Run
  `32554992009` applies migration 0034, runs all **444 tests without skips**,
  reconciles all **134 restore-critical tables**, passes the **117/117** mypy
  ratchet and zero-error **45-file** slice, and completes every downstream gate.
- This is supplied fixture evidence, not a deployed scheduler, real invoice or
  provider-cost feed, report delivery system, procurement decision or realized-
  value proof. Live-named budget modes are catalogue values only; live trading
  remains disabled.

Exact merged-main run `32555630655` verifies Cycle 228 unchanged on commit
`72617cb16bf9a371fea5b49ac5c1dfaf112c2e0e`.

## Cycle 229 evidence — scheduled agent workflow governance (VERIFIED)

- `scheduled_agent_workflows.py` catalogues all ten master-policy LLM purposes
  and binds a schedule to exact immutable governance and operational-job policy
  hashes. Minimum interval and purpose/role scope fail closed.
- Assessments accept only exact untampered, registered job runs, point-in-time
  retrieval reports and answer-evaluation reports. Candidate workflow/role
  identities are unique and cross-report or future evidence is rejected.
- Policies bound workflows per run, per-workflow input/output tokens, aggregate
  tokens and aggregate estimated cost. Disabled policy/job evidence,
  failed/empty/incomplete evidence and budget breaches have distinct blocked
  outcomes. The maximum state is `READY_FOR_HUMAN_REVIEW` with an explicit
  human-review requirement.
- Migration `20260822_0035` adds four immutable tables and composite exact-hash
  foreign keys for job, retrieval and answer evidence. Store insertion reloads
  registered evidence and re-derives the full assessment; restart reads verify
  candidate and assessment hashes.
- PR-head run `32556281237` applies migration 0035, runs all **451 tests without
  skips**, reconciles all **138 restore-critical tables**, passes the **117/117**
  mypy ratchet and zero-error **46-file** slice, and completes every configured
  security, supply-chain, container, frontend and browser gate.
- Scheduler, tool, model-invocation and action authority are database-enforced
  as `NONE`. This is fixture governance, not a deployed scheduler, model call,
  provider usage measurement, answer delivery, approval or trading authority.

Exact merged-main run `32556866846` verifies Cycle 229 unchanged on commit
`712720916d47fdede8d369ab9be4a5b53d06e34f`.

## Cycle 230 evidence — historical analogue explanation (PR-HEAD VERIFIED)

- `model_historical_analogues.py` accepts only an exact untampered
  `REVIEW_ELIGIBLE` Cycle 224 evaluation and identical model, dataset, feature
  and feature-name identities across the target and all candidates.
- Observation, availability and outcome-availability cutoffs reject lookahead.
  Deterministic evaluation-importance-weighted L1 distance ranks candidates;
  the complete screened graph, selected membership and ranks are retained.
- Pre-approved policy thresholds gate minimum similarity/count, regime/source
  diversity and prediction-versus-weighted-historical-outcome divergence. The
  strongest outcome is `READY_FOR_REVIEW`; divergence and incomplete evidence
  have distinct fail-closed outcomes.
- Migration `20260830_0036` adds five immutable exact-hash-bound policy, target,
  candidate, report and membership tables. Store insertion reloads registered
  evidence and re-derives reports before persistence.
- PR-head run `33337482205` applies migration 0036, runs all **458 tests without
  skips**, reconciles all **143 restore-critical tables**, passes the **117/117**
  mypy ratchet and zero-error **47-file** slice, and completes every configured
  security, supply-chain, container, frontend and browser gate.
- Normalized fixture proximity is not semantic or causal explanation and does
  not establish future quality or economic value. Model invocation, prediction
  and action authority are database-enforced as `NONE`; live trading remains
  disabled.
