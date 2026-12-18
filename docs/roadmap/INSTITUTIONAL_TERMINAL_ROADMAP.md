# Institutional terminal roadmap (proposal)

Status: proposal, 2026-12-18. Not approved, not scheduled. It does not alter
`docs/current-phase.yaml` or the consolidated delivery plan in `MASTER_ROADMAP.md`; each slice
needs owner approval and its own PR (branch → PR → CI → merge, CONTRIBUTING.md). Order revised
from the suggested A–G according to repository evidence: the metric-convention work (a Phase C/D
item) is cheaper and unblocks trust in everything else, so it is promoted to the first slice.

Standing constraints for every slice: research/paper only; no live routing; no provider call
without recorded rights and owner approval; Decimal quantised before hashing; fail closed; no
migration is edited after merge (additive migrations only); new heavy test modules registered in
`scripts/ci_test_shard.py` `HEAVY_MODULES`; no new runtime dependency without a measured
justification.

## Slice 0 — Metric conventions and parity tests (promoted)

* Scope: name conventions in the metric definitions (ddof 0, rf 0, MAR 0, VaR = lower order
  statistic `ceil(nα)`); make `periods_per_year` required or derive it from the declared calendar
  (`trend_research_v2.py:709` uses the 252 default); add parity tests against the pinned oracle.
* Modules: `strategy_scorecard_v2.py`, `portfolio_risk.py`, `trend_research_v2.py`, new
  `tests/test_metric_parity.py` (oracle job in CI only).
* Dependencies: none at runtime. CI installs `empyrical-reloaded` from commit
  `b057c73e61a2f782786dd49fedfbe84c68a7a80d` (PyPI 0.5.9 breaks on NumPy 2).
* Tests: the PoC fixtures (252/756/2,520), exact-factor assertion `√(n/(n−1))` for Sharpe/vol,
  insufficient-data → `UNAVAILABLE`, crypto 365 vs equity 252.
* Acceptance: values already hashed into persisted scorecards are unchanged (no silent
  re-versioning; any change ships as `scorecard_v3`); parity tolerance 1e-12 where conventions
  coincide; CI green; no image growth.
* Security: oracle package pinned by SHA, test-only. Resources: < 5 s CI.
* Rollback: revert the test and docstrings; no data or schema touched.

## Phase A — Provider capability registry and data quality

* Scope: pure `provider_capability_v1` contract + fixtures; complete the matrix from rendered plan tables (fetch access already granted)
  read-only access to the four provider documentation hosts; register rights as
  ALLOWED/DENIED/UNVERIFIED with evidence hashes. No SDK, no key, no call.
* Modules: new `provider_capability_v1.py`, `tests/test_provider_capability_v1.py`; read-only
  integration with `market_data_source_admission_v1.py`.
* Tests: unknown field ⇒ BLOCKED; billed ⇒ refused; adjustment/currency mismatch not joinable;
  hash stability; fault-injection fixtures (429, timeout, malformed, duplicate, conflicting).
* Acceptance: every provider cell in the matrix carries evidence URL + retrieval time + SHA-256,
  or stays UNVERIFIED and blocks; no network access in tests.
* Security: docs fetched without credentials. Resources: negligible. Rollback: delete module.

## Phase B — Fundamentals and financial intelligence

* Scope: SEC primary-source statements into PIT fundamentals; deterministic ratio engine
  (valuation, growth, profitability), peer set from instrument master; Form 4 and 13F evidence.
* Modules: `sec_edgar.py`, `pit_fundamentals.py`, new `fundamental_ratios_v1.py`; migration only
  if a table is genuinely needed (additive, with Postgres tests under `POSTGRES_TEST_DSN`).
* Tests: golden filings (offline fixtures); restated-filing PIT test (knowledge time ≠ period
  end); XBRL-unit/scale; optional `edgartools` offline parity.
* Acceptance: each ratio has a formula, units, minimum data, and `UNAVAILABLE` semantics; storage
  per filing measured and extrapolated against the 400 MiB ceiling before any bulk load.
* Security: SEC requests need a declared identity and are an external call: separate approval.
* Rollback: feature flag off, additive tables dropped via a new migration.

## Phase C — Portfolio and quantitative risk analytics

* Scope: benchmark-relative (alpha/beta, capture), rolling return/vol/Sharpe, monthly/yearly
  tables, drawdown duration/recovery, risk contribution, concentration, allocation drift — all on
  the reconciled bar-close equity curve; label valuation frequency; never present intraperiod risk
  as measured.
* Modules: new `performance_analytics_v1.py` reusing `backtest_equity_drawdown_v1.py`;
  read-model + API route + workspace panel (coordinate with PR 358 file overlap before starting).
* Tests: parity vs oracle; missing/insufficient data; benchmark with mismatched calendars
  (refuse, no forward-fill).
* Acceptance: formulas documented per metric (formula, assumptions, inputs, annualisation,
  missing-data behaviour, applicability) in the policy docs.
* Resources: pure computation. Rollback: remove read-model route.

## Phase D — Strategy validation and independent parity

* Scope: (1) clean-room volatility-targeting and forecast-scaling research layer, specified from
  the mathematics and owner-approved before coding (no pysystemtrade source consulted during
  implementation); (2) offline cross-checks of the internal engine against `vectorbt` /
  `zipline-reloaded` on deterministic fixtures (vectorbt only after the Commons Clause legal
  question); (3) look-ahead, survivorship, leakage, corporate-action, cost and timestamp-alignment
  tests.
* Acceptance: engine equity matches an independent implementation within a declared tolerance on
  ≥ 3 fixtures; each leakage test fails when a deliberate look-ahead is injected.
* Security/licence: GPL material not imported; legal review recorded. Rollback: tests only.

## Phase E — Dashboard, screener, professional research UI

* Scope: movers/breadth/sector heatmap, calendars, screener — only over sources the registry
  marks ALLOWED. Crypto-native widgets (Bybit public) can proceed first. Optional static report
  job with mplfinance (CI/offline artefact; pinned `six`; ≤ 2,500 bars).
* Tests: `tsc --noEmit`, frontend unit scripts, Playwright in CI; accessibility checks.
* Acceptance: no widget renders unlicensed data; empty/stale states are explicit.
* Rollback: route removal. Image impact measured.

## Phase F — Source-grounded AI financial intelligence

* Scope: retrieval over hashed stored documents; tool-calling to read models; structured claims
  (FACT/INTERPRETATION/FORECAST/SCENARIO); numeric-token validator; prompt-injection test corpus;
  evaluation set (including contradictory and stale-source cases); `ModelClient` stub first.
* Dependencies: Phases B and A. No hosted/paid model without owner approval and an official
  price quote; local model only after a measured memory/cold-start budget.
* Acceptance: 0 numeric tokens in outputs that are absent from tool results across the eval set;
  injection corpus yields 0 tool-permission changes; outputs recorded only in the agent research
  ledger; no path to orders.
* Rollback: disable the route; ledger is append-only evidence.

## Phase G — Performance and infrastructure efficiency

* Scope: measure first — cold start, image size, Neon growth, CI shard time — then act on
  measured hot spots only (e.g. Decimal metric paths are 11–38 ms and are not a hot spot).
* Acceptance: before/after numbers on the same workload; no new infrastructure.

## Owner decisions required

1. Done mid-session: read-only documentation fetch of the four provider hosts was allowed. Still
   needed: a browser-rendered read of the JS-only plan tables (Massive, Finnhub, Databento) and the
   Massive Individual-Use ToS clauses; the owner decides whether to accept any provider terms.
2. Legal/policy position on vectorbt's Commons Clause (offline parity use) and on a GPL
   clean-room approach for volatility targeting.
3. Whether `scorecard_v3` may state ddof/rf conventions as a versioned change.
4. Approval order for Slice 0, Phase A, Phase B (Slice 0 recommended first).
5. Whether the Databento paid-data exclusion is permanent.
