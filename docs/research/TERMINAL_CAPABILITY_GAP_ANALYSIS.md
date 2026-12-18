# Bloomberg-inspired terminal capability gap analysis

Status: research, 2026-12-18. No claim of Bloomberg-equivalent data coverage or function is made
or implied; this platform is a private research and paper-trading workstation.

Basis of classification: **file/page existence plus header reading** in `src/trade_platform/` and
`web/app/(protected)/`. It is not a functional or UX audit; "IMPLEMENTED" means a purpose-built
module and an operator surface exist, not that depth or data coverage is sufficient. Data
availability for anything provider-sourced is gated by `FINANCIAL_DATA_PROVIDER_MATRIX.md`
(rights UNVERIFIED), hence BLOCKED rather than MISSING where a source decision is the true
blocker. Classes: IMPLEMENTED / PARTIAL / MISSING / BLOCKED / NOT_REQUIRED.

Operator pages present (`web/app/(protected)/*/page.tsx`): dashboard, terminal, chart, markets,
instruments, watchlist, news, investments, portfolio, risk, regimes, signals, opportunities,
features, strategies, strategy-lab, backtests, scorecards, evidence, campaign-summary,
pit-coverage, data-health, operations, paper, audit.

## Delivery state of in-flight work (read from git/GitHub)

| Item | State |
|---|---|
| PR 354 forward observation protocol | merged 2026-12-18 (`9e99db9`) |
| PR 356 trade ledger / 357 reconciled equity & drawdown | merged (`67ccb04`, `be3683a`) |
| PR 358 TRADE-EXPLORER-UX-1 | **open draft**, 29 files, +3,691, head `claude/trade-explorer-ux-1`, merge state blocked; untouched by this work |
| `main` check-runs at read time | verify, Analyze (python, JS/TS), python core/heavy, container/scan/staging/attestation, static & supply-chain: all success |

## Market intelligence

| Capability | Class | Evidence / note |
|---|---|---|
| Global market dashboard | PARTIAL | `dashboard`, `markets` pages, `market_intelligence.py` (102 lines); crypto-first data scope |
| Market movers | MISSING | no module found |
| Sector performance / heatmap | MISSING | no module; needs sector taxonomy (instrument master) + equity bars |
| Market breadth | MISSING | no module; needs a broad constituents universe (BLOCKED on data rights for equities) |
| Economic indicators | PARTIAL | `macro_data.py`, `pit_macro.py` (point-in-time macro) |
| Economic / earnings calendars | MISSING | no module; provider-sourced (BLOCKED until rights recorded) |
| Watchlists | IMPLEMENTED | `research_watchlist_v1.py`, `watchlist_alert_rules_v1.py`, `watchlist` page |
| Instrument search | PARTIAL | `instruments` page, `instruments.py`, `openfigi_identity.py`, `professional_instruments.py` |

## Equity research

| Capability | Class | Evidence / note |
|---|---|---|
| Company overview, statements, historical fundamentals | PARTIAL | `fundamentals.py` (133 lines), `pit_fundamentals.py` (two-clock PIT), `sec_edgar.py` |
| Valuation, ratios, growth/profitability, peers | MISSING | no ratio engine; deterministic Decimal formulas are in scope (Phase B) once statements are PIT-sourced |
| Analyst estimates / price targets | BLOCKED | provider rights UNVERIFIED |
| Insider transactions | MISSING | SEC Form 4 is a public, license-clear source; not built |
| US congressional trading | BLOCKED | only seen as a Finnhub client method; entitlement and terms UNVERIFIED; not a SEC primary source |
| Institutional ownership | MISSING | SEC 13F is the primary public source; not built |
| SEC filing intelligence | PARTIAL | `sec_edgar.py`; no filing text parsing/diffing/risk-factor extraction |

## Portfolio management

| Capability | Class | Evidence / note |
|---|---|---|
| Holdings, transactions | PARTIAL | `portfolio` page, `paper_account_v1.py`, `paper_*` modules (paper only; no real holdings by design) |
| Realized / unrealized P&L | PARTIAL | paper accounting (`paper_economics_v1.py`); realised-vs-mark-to-market separation exists in backtest evidence |
| Allocation, exposure, concentration | PARTIAL | `portfolio_risk.py`, `portfolio_construction_v2.py` (1,077 lines) |
| Sector / geographic exposure | MISSING | needs classification data (BLOCKED for equities) |
| Benchmark-relative performance, alpha/beta | MISSING | no benchmark engine; parity oracle exists (`empyrical`) |
| Risk analytics (VaR/CVaR, stress) | PARTIAL | `historical_var_cvar`, stress results in `portfolio_risk.py`; no rolling risk, no risk contribution |
| Allocation drift / rebalancing research | MISSING | |
| Scenario analysis | PARTIAL | stress losses in `portfolio_risk.py` only |

## Quantitative research

| Capability | Class | Evidence / note |
|---|---|---|
| Strategy Lab, backtesting | IMPLEMENTED | `strategy_lab_*` (≈ 9.1 k lines across the strategy/backtest modules), `strategy-lab`, `backtests` pages |
| Trade Explorer | PARTIAL | ledger + equity/drawdown merged; UX in open draft PR 358 |
| Parameter analysis, robustness, cost fragility | IMPLEMENTED | `research_parameter_robustness_v1.py`, `research_cost_fragility_v1.py`, `research_cost_sensitivity_v1.py` |
| Walk-forward / OOS validation | IMPLEMENTED | `strategy_lab_walk_forward_v1.py`, `strategy_lab_splits_v1.py` |
| Strategy comparison, risk-adjusted performance | IMPLEMENTED | `research_candidate_comparison_v1.py`, `strategy_scorecard_v2.py` |
| Reproducibility | IMPLEMENTED | content/dataset hashes, idempotency keys, hash-bound ledger/equity reconciliation |
| Vol targeting / forecast scaling / futures roll | MISSING | the real gap vs pysystemtrade-style research |
| Independent numerical parity suite | PARTIAL | this audit's PoC 1; not yet in CI |

## Financial AI intelligence

| Capability | Class | Evidence / note |
|---|---|---|
| Auditable AI research ledger | PARTIAL | `agent_research.py` is "a ledger and validation layer, not a model client"; output can never alter an order |
| Retrieval | PARTIAL | `research_retrieval.py` (504 lines), `agent_answer_evaluation.py` |
| News intelligence | PARTIAL | `news_event_intelligence.py` (891 lines), `social_narrative_intelligence.py`, `news` page |
| Model client / summarisation / thesis / scenarios | BLOCKED | no authorised LLM provider; no paid API; consumer subscriptions are not API access |
| SEC / earnings-call analysis, contradiction detection | MISSING | needs filing text store + citation spans |
| Freshness verification | PARTIAL | `data_health.py`, PIT coverage pages |
| Explainable signals | PARTIAL | `signal_engine.py`, `opportunity_card_v1.py` |

## Smallest, highest-value improvements (ranked by value ÷ risk)

1. **Metric convention registry + parity tests in CI** (no new runtime dependency): name ddof,
   rf, VaR quantile rule, annualisation source; assert against the pinned oracle. Addresses
   findings (a), (b), (d) in `QUANT_LIBRARY_BENCHMARKS.md`.
2. **Provider capability registry** (pure module, offline): converts UNVERIFIED rights into a
   machine-checked BLOCKED state and is the prerequisite for any provider SDK.
3. **Deterministic fundamentals ratio engine on PIT statements** from SEC primary data (public,
   no-cost): valuation, growth, profitability, peers — Decimal, quantised before hashing.
4. **Benchmark-relative and rolling analytics** (alpha/beta, rolling Sharpe/vol, monthly/yearly
   tables) reusing the reconciled equity curve; label bar-close valuation, never intraperiod.
5. **Form 4 / 13F ingestion** from EDGAR as insider/institutional evidence.
6. Market dashboard widgets (movers, breadth, sector) only after an equity source passes the
   registry; do not build UI on unlicensed data.
7. AI layer last, retrieval-first, with deterministic numbers injected by tools (see
   `EXTERNAL_INTEGRATION_ARCHITECTURE.md`).
