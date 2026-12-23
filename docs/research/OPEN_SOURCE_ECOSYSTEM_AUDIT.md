# Open-source ecosystem audit

Status: research, 2026-12-18. Not a delivery plan, not a gate, not authorization to add any dependency.
Scope: the 9 supplied repositories + 15 additional ones. Read-only source inspection in an isolated
clone workspace outside this repository; no third-party code was installed from the clones, no
credentials or environment variables were exposed, no provider endpoint was called.

Evidence legend: **VERIFIED** = read in the pinned source or measured here. **UNVERIFIED** = not
checkable from this session (see "Not verified" below). Scores are the requested rubric applied by
the author; they are judgments, not measurements. GitHub stars were not used.

## Method and limits

* `git clone --depth 1` of each repository into a scratch workspace; HEAD SHA recorded below.
  Shallow clones give one commit, so **release cadence, issue counts and security advisories were
  not measured** (GitHub REST API for non-attached repositories is refused in this session).
  Maintenance is judged only from the date of the last commit on the default branch.
* Licenses were read from the pinned `LICENSE*` files and package metadata, not from badges.
* Test quality was judged from test-file presence and reading, **not from coverage runs**.
* Third-party code ran only in a throwaway virtualenv, from PyPI binary wheels and from the
  pinned `empyrical-reloaded` source via `PYTHONPATH` (pure Python). Nothing was executed from
  other clones.
* Provider documentation/pricing hosts (massive.com, databento.com, alphavantage.co, finnhub.io)
  were blocked by this session's network policy until the owner allowed read-only documentation
  fetches late in the session. A subset was then verified (Alpha Vantage limits/prices/terms,
  Finnhub terms, Massive partner prices and ToS structure); plan tables rendered by JavaScript
  (Massive, Finnhub, Databento pricing) were not readable and stay UNVERIFIED. Details and
  citations: `FINANCIAL_DATA_PROVIDER_MATRIX.md`.

## Pinned upstream commits

| # | Repository | HEAD SHA (default branch) | Last commit | License (read from file) |
|---|---|---|---|---|
| 1 | massive-com/client-python | ec909f43ae35b3884b175c0a274fcd54fb7ddd8a | 2026-12-17 | MIT |
| 2 | databento/databento-python | fad69e2460ecf8136f063310deed6dac9e3ab2b1 | 2026-12-10 | Apache-2.0 |
| 3 | RomelTorres/alpha_vantage | abbbe09583abbe64e204052b225b59ece82c7113 | 2026-07-26 | MIT |
| 4 | Finnhub-Stock-API/finnhub-python | e1e7eb9cc43bf7364455b1208836c2786a525219 | 2026-11-05 | Apache-2.0 (setup.py + LICENSE) |
| 5 | matplotlib/mplfinance | 493811dac9a203de7ec148fb95504e7d3f400ba5 | 2024-04-02 | Matplotlib (PSF-style) license |
| 6 | pst-group/pysystemtrade | bbf5cf823e16be1cca27493a94099eb8cf33f6e7 | 2026-11-02 | **GPL-3.0** |
| 7 | enzoampil/fastquant | df3c3676140da56d8f47d8c30821ee6a82d8e0f2 | 2026-12-12 | **Conflict**: `LICENSE` text is MIT, `setup.py` classifier says GPLv3 |
| 8 | quantopian/pyfolio | 4b901f6d73aa02ceb6d04b7d83502e5c6f2e81aa | **2020-07-15** | Apache-2.0 |
| 9 | ta4j/ta4j | 2ec0a055c57e701dbaa456c7616155a3a4ff8b80 | 2026-12-14 | MIT (SPDX header; no root LICENSE file name matched) |
| 10 | OpenBB-finance/OpenBB | 97d575ea360144bafb71e986040f27f9df5d6cef | 2026-11-29 | Apache-2.0 (per root LICENSE text) |
| 11 | microsoft/qlib | 8a165037314818e6d6b93dc165841e5582063a74 | 2026-12-07 | MIT |
| 12 | AI4Finance-Foundation/FinRL | f99a934d06d30f4816c2d06b4fcf79ce76081f60 | 2026-12-16 | MIT |
| 13 | AI4Finance-Foundation/FinGPT | f45ebb2accc4f7d60359fa4e9966cf59a910af53 | 2026-12-15 | MIT |
| 14 | polakowo/vectorbt | 16eae937db92ce990db544af5ac9434b1b1f4226 | 2026-11-28 | **Apache-2.0 with Commons Clause** |
| 15 | QuantConnect/Lean | 2f0b9b5529c817569d452e5ccac4b1aee046e0e4 | 2026-12-17 | Apache-2.0 |
| 16 | quantopian/zipline | 014f1fc339dc8b7671d29be2d85ce57d3daec343 | **2020-10-14** | Apache-2.0 |
| 17 | stefan-jansen/zipline-reloaded | bdf356fa8af4673a87fa9544d5e2040d826b78d8 | 2026-12-01 | Apache-2.0 |
| 18 | stefan-jansen/pyfolio-reloaded | fa1fee0112ac3e55272cc40e5346eb540ea574f6 | 2026-12-13 | Apache-2.0 |
| 19 | stefan-jansen/empyrical-reloaded | b057c73e61a2f782786dd49fedfbe84c68a7a80d | 2026-12-14 | Apache-2.0 |
| 20 | ranaroussi/quantstats | d1a214fb906e76f974f45cdccf923b601c67a756 | 2026-11-02 | Apache-2.0 |
| 21 | TA-Lib/ta-lib-python | 47f855c53b4174350a369e3bc4722f15a888ed29 | 2026-12-04 | BSD-2-Clause (wrapper; needs the TA-Lib C library) |
| 22 | robertmartin8/PyPortfolioOpt | a6638d2e06dae6f444fd022cfd4b3c528902a85b | 2026-07-07 | MIT |
| 23 | dcajasn/Riskfolio-Lib | 344b899eb72e5636330647f08e3c5d88a8f71a84 | 2026-11-04 | BSD-style (3-clause text) |
| 24 | dgunning/edgartools | ed06deb98588aaa418d5ce8d5ce6aff87901dd0e | 2026-12-17 | MIT |

Location checks: all supplied URLs resolved **except** `edgartools/edgartools`, which is not
readable at that address (git requested credentials, i.e. no public repository there). The
maintained project is `dgunning/edgartools`; that is the one pinned. Its shallow working tree is
~3.4 GB including a 317 MB `data/` directory, so it must never be vendored into an image.

## Per-repository findings

Scores: F functional /20, A architecture fit /20, T tests /15, M maintenance /10, S security &
supply chain /10, $ free-tier/cost /10, L license /10, R resource /5.

| # | Repo | F | A | T | M | S | $ | L | R | **Total** | Decision |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 19 | empyrical-reloaded | 13 | 10 | 9 | 8 | 6 | 10 | 10 | 5 | **71** | VALIDATION_ONLY |
| 24 | edgartools | 13 | 7 | 12 | 10 | 6 | 10 | 10 | 1 | **69** | DEFER |
| 1 | massive client-python | 12 | 12 | 8 | 9 | 7 | 3 | 10 | 4 | **65** | DEFER |
| 2 | databento-python | 12 | 12 | 11 | 8 | 8 | 0 | 10 | 4 | **65** | DEFER |
| 21 | ta-lib-python | 10 | 6 | 8 | 9 | 7 | 10 | 10 | 3 | **63** | VALIDATION_ONLY |
| 18 | pyfolio-reloaded | 11 | 6 | 8 | 8 | 6 | 10 | 10 | 3 | **62** | REFERENCE |
| 22 | PyPortfolioOpt | 10 | 8 | 8 | 6 | 7 | 10 | 10 | 3 | **62** | DEFER |
| 9 | ta4j | 11 | 2 | 11 | 9 | 8 | 10 | 10 | 0 | **61** | REFERENCE (Java blocker) |
| 10 | OpenBB | 14 | 6 | 12 | 9 | 6 | 6 | 8 | 0 | **61** | REFERENCE |
| 11 | qlib | 10 | 5 | 8 | 8 | 6 | 10 | 10 | 2 | **59** | REFERENCE |
| 6 | pysystemtrade | 15 | 6 | 10 | 7 | 7 | 10 | 0 | 3 | **58** | REFERENCE (GPL blocker) |
| 23 | Riskfolio-Lib | 11 | 6 | 5 | 8 | 6 | 10 | 10 | 2 | **58** | DEFER |
| 5 | mplfinance | 10 | 8 | 8 | 3 | 6 | 10 | 10 | 2 | **57** | DEFER |
| 15 | Lean | 10 | 2 | 10 | 9 | 6 | 10 | 10 | 0 | **57** | REJECT |
| 17 | zipline-reloaded | 9 | 4 | 9 | 7 | 6 | 10 | 10 | 2 | **57** | REFERENCE |
| 14 | vectorbt | 12 | 7 | 8 | 6 | 6 | 10 | 3 | 3 | **55** | VALIDATION_ONLY (legal gate) |
| 20 | quantstats | 11 | 6 | 5 | 7 | 4 | 8 | 10 | 3 | **54** | REFERENCE |
| 4 | finnhub-python | 9 | 7 | 2 | 6 | 6 | 4 | 10 | 5 | **49** | REFERENCE |
| 3 | alpha_vantage | 8 | 6 | 2 | 6 | 6 | 4 | 10 | 5 | **47** | REJECT |
| 8 | pyfolio (quantopian) | 8 | 4 | 6 | 0 | 4 | 10 | 10 | 3 | **45** | REJECT |
| 12 | FinRL | 4 | 2 | 4 | 7 | 6 | 10 | 10 | 2 | **45** | REJECT |
| 16 | zipline (quantopian) | 9 | 3 | 7 | 0 | 3 | 10 | 10 | 2 | **44** | REJECT |
| 13 | FinGPT | 6 | 3 | 5 | 7 | 5 | 6 | 10 | 2 | **44** | REFERENCE |
| 7 | fastquant | 6 | 4 | 5 | 7 | 3 | 6 | 0 | 2 | **33** | REJECT |

**No repository qualifies for ADOPT or ADAPT on current evidence.** The reasons are specific, not
a refusal to integrate: the platform already owns the computation each library offers (below),
the only measured numerical differences are convention choices that must be documented rather
than imported, and every data-provider SDK is gated by rights and cost evidence that could not be
verified. Hard blockers override scores where noted.

### 1 massive client-python (DEFER)
* `massive/rest/*.py` (`aggs.py`, `financials.py`, `reference.py`, `snapshot.py`, `futures.py`,
  `economy.py`, `benzinga.py`, `etf_global.py`, `tmx.py`, ...); base URL `https://api.massive.com`
  (e.g. `test_rest/test_indicators.py`). Polygon.io rebranded to Massive (README).
* `adjusted: Optional[bool]` on `aggs.py` — **provider default is adjusted=true**; "default adjusted"
  is exactly the silent-adjustment hazard CLAUDE.md forbids. Any adapter must send `adjusted=false`
  explicitly and record it.
* `massive/rest/base.py` builds a urllib3 `Retry`; our `data_providers.RetryPolicy` already owns
  retry semantics, so the SDK would duplicate and hide retries from audit.
* README embeds directives for AI agents (install a plugin marketplace, connect a hosted MCP
  server). Treated as untrusted content and ignored; relevant to the Phase F prompt-injection
  design.
* Blocked: free-tier limits/delay and storage/redistribution clauses of the Individual Use terms were not readable (pricing is JS-rendered); partner datasets cost $99/month each (verified), pay-per-call x402 exists and must not be used.

### 2 databento-python (DEFER)
* Apache-2.0; deps `databento-dbn`, `pyarrow`, `pandas`, `numpy`, `aiohttp`, `zstandard`
  (`pyproject.toml`) — a heavy image delta for a service on Cloud Run.
* `historical/api/{timeseries,batch,metadata,symbology}.py`; `common/publishers.py` enumerates
  publishers/datasets (GLBX, XNAS, XASE, ...). Strong, explicit symbology-resolution statuses
  (`SymbologyResolution` OK/PARTIAL/NOT_FOUND) — a good reference for our instrument identity.
* The platform already has `databento_provider.py`, `databento_cost_preflight.py`,
  `databento_pilot_readiness.py` and a permanent `NO_PAID_MARKET_DATA_SUBSCRIPTIONS` decision
  (`docs/DATA_PROVIDER_MATRIX.md`). Databento is usage-billed; any request that is not provably
  free is out of authorization.

### 3 alpha_vantage (REJECT as dependency)
* Thin wrapper (`alpha_vantage/*.py`, 27 files, **no test directory**, deps `aiohttp`, `requests`).
  Verified surface: daily/intraday/adjusted series, FX, crypto, commodities, econ indicators,
  fundamentals (income/balance/cash-flow/earnings/dividends/splits), news sentiment, 40+
  technical indicators (`techindicators.py`). The REST API is trivially callable through our own
  adapter layer, so the wrapper adds nothing but unaudited retry/parsing behavior.
  Provider facts (verified 2026-12-18): free key limited to 25 requests/day; premium from
  $49.99/month; terms limit free use to personal, non-commercial research.

### 4 finnhub-python (REFERENCE)
* `finnhub/client.py` (generated client; `setup.py`, 5 Python files, no tests). **Verified method
  presence** (not entitlement): `stock_insider_transactions`, `institutional_ownership`,
  `institutional_portfolio`, `congressional_trading`, `recommendation_trends`, `price_target`,
  `company_earnings`, `*_estimates`, `calendar_economic`, `earnings_calendar`, `filings`,
  `sec_sentiment_analysis`, `financials_reported`, `stock_splits`, `stock_dividends`,
  `stock_candles`, `forex_candles`, `crypto_candles`, `company_news`, `transcripts`.
  Whether each is free is UNVERIFIED; do not assume.
* Used as the endpoint taxonomy for the capability registry. **Provider terms (verified
  2026-12-18, `finnhub.io/terms-of-service`)**: no redistribution of data or derived results,
  personal-use only, and "all data must be deleted" when the subscription ends, which conflicts
  with immutable evidence retention; the SDK is Apache-2.0 but the data is not usable for
  persisted evidence.

### 5 mplfinance (DEFER)
* Last commit **2024-04-02**; PyPI release is `0.12.10b0` (beta). Declared `install_requires`
  are only `matplotlib`, `pandas` (`setup.py:26`), yet the installed package imports `six`
  (`mplfinance/_utils.py:22`) — a clean `pip install mplfinance` fails on `import` here until
  `six` is installed manually. **Measured** (this session, py3.13, matplotlib 3.11, pandas 3.1):
  see `QUANT_LIBRARY_BENCHMARKS.md` — 0.75 s / 7 MiB at 250 bars, 4.7 s / 30 MiB at 2,500,
  18 s / 113 MiB at 10,000.
* Static PNG with volume, MAs and caller-supplied entry/exit scatter markers works. It never
  invents bars; markers come only from the series the caller passes.
* Verdict: viable as an offline/CI report generator, not a runtime dependency (adds
  matplotlib+pandas to the Cloud Run image and blocks a request for seconds). Interactive default
  stays `lightweight-charts 5.2.1` (`web/package.json`).

### 6 pysystemtrade (REFERENCE; GPL-3.0 blocker)
* `LICENSE` is GPL-3.0. Importing or copying any code would make this platform a derivative work
  under GPL-3.0 conditions. **No code was copied and none may be.** Concepts (forecast scaling,
  volatility targeting, buffering) are public ideas; only a clean-room re-derivation from the
  mathematics, written without the source open, is acceptable, and needs owner/legal sign-off.
* Where the ideas live (for orientation only): `systems/forecast_scale_cap.py`
  (`get_forecast_scalar`, `get_capped_forecast`), `systems/positionsizing.py`
  (`get_subsystem_position`, `get_instrument_value_vol`, `get_daily_cash_vol_target`),
  `systems/buffering.py`, `systems/risk.py`, `systems/portfolio.py`. Futures-specific logic
  (roll, carry, instrument weights) is the main thing this platform lacks for futures research.
* Production-trading modules (`sysbrokers`, `sysexecution`, `sysproduction`) are out of the
  platform's authorization boundary entirely.

### 7 fastquant (REJECT)
* License is internally inconsistent (MIT `LICENSE` vs GPLv3 classifier in `setup.py`) and
  `python/requirements.txt` pulls `backtrader`, `tweepy`, `yfinance`, `ccxt`, `nltk`, `bs4`,
  `black`. Backtrader is, to the author's knowledge, GPL-3.0 (not read in this session,
  UNVERIFIED). yfinance scrapes Yahoo (terms-of-use risk). An abstraction over backtrader gives
  nothing our Decimal, hash-bound engine can use.

### 8 pyfolio / 16 zipline (REJECT)
* Last commits 2020-07-15 and 2020-10-14. Unmaintained; superseded by the `-reloaded` forks.

### 9 ta4j (REFERENCE; Java blocker)
* MIT, Java; `pom.xml` sets `maven.compiler.release` = 25. Adopting it means a JDK 25 runtime or
  a second service — a stated non-goal (free-tier, no Java). It has 326 indicator classes plus
  `walkforward/`, `criteria/`, `analysis/` packages. These are definitions to cross-check; the
  needed mathematics (SMA/EMA/RSI/ATR/Bollinger/MACD/drawdown criteria) is ordinary
  `numpy`/`pandas` arithmetic that does not require Java.

### 10 OpenBB (REFERENCE)
* 2,982 Python files, 897 test files, 189 MB: the Open Data Platform provider/standard-model
  design (provider-agnostic query/response standard models, per-provider "fetchers") is the best
  public reference for our capability registry. Adopting the package as a dependency would pull
  dozens of provider integrations whose own data terms differ; not justified.

### 11 qlib / 12 FinRL / 13 FinGPT
* qlib (MIT): ML-quant workflow (data handlers, model zoo, online serving). Reference for
  experiment tracking; overlaps with our Strategy Lab and evidence hashing. REFERENCE.
* FinRL (MIT): reinforcement-learning trading agents and environments that emit orders. Conflicts
  with "research evidence is never executable authority". REJECT.
* FinGPT (MIT): fine-tuning recipes and sentiment benchmarks; weights/hosted inference are not
  adopted. Datasets/benchmarks are a REFERENCE for the Phase F evaluation set.

### 14 vectorbt (VALIDATION_ONLY, legal gate)
* Apache-2.0 **plus the Commons Clause** (`LICENSE.md`): no right to "Sell" a product or service
  whose value derives substantially from the software, expressly including hosting. A private
  research platform is not obviously a sale, but the clause is a legal question for the owner. It
  may only run offline as an independent parity oracle, never be shipped or imported by runtime
  code.

### 15 Lean (REJECT) / 17 zipline-reloaded (REFERENCE)
* Lean is a C#/.NET engine with brokerage and live-trading components: wrong runtime, wrong
  boundary. zipline-reloaded (Apache-2.0) has a point-in-time bundle/corporate-action model worth
  reading but a heavy Cython/bundle stack; REFERENCE.

### 18 pyfolio-reloaded / 19 empyrical-reloaded / 20 quantstats / 21 ta-lib
* empyrical-reloaded: pure-Python metric functions (`stats.py`: `annual_return`,
  `annual_volatility`, `sharpe_ratio`, `sortino_ratio`, `calmar_ratio`, `max_drawdown`,
  `value_at_risk`, `conditional_value_at_risk`, `alpha_beta`, `capture`, ...). **Defect in the
  PyPI release 0.5.9 on NumPy 2.x: `downside_risk` uses removed `np.NINF`, so `sortino_ratio`
  raises `AttributeError`** (reproduced with numpy 2.5.5). Fixed at the pinned HEAD (no `NINF`
  occurrence in `src/`). Use only from a pinned SHA, offline, as a parity oracle.
* pyfolio-reloaded: tear-sheet plotting on matplotlib/IPython/scikit-learn; reference for report
  layout and `perf_attrib`, not a dependency.
* quantstats: hard dependency on `yfinance` (+ seaborn, matplotlib). REFERENCE only.
* TA-Lib: BSD wrapper over the C library; useful as an offline indicator-parity oracle in CI.

### 22 PyPortfolioOpt / 23 Riskfolio-Lib / 24 edgartools (DEFER)
* Optimizers need `cvxpy`/`scipy`/`scikit-learn` (heavy). `portfolio_construction_v2.py`
  (1,077 lines) already exists; DEFER until Phase C shows a missing method.
* edgartools: parses EDGAR XBRL/filings; `sec_edgar.py` (603 lines) already exists. Candidate for
  offline parser-parity tests in Phase B; SEC requests also need a declared identity and are
  external calls, so no live use.

## Additional projects not cloned

Not evaluated at source level, named for the next pass only (UNVERIFIED): FRED/ALFRED clients for
vintage macro data, SEC `data.sec.gov` bulk "Financial Statement Data Sets", `sec-api`-style
filing parsers, `FinanceBench`/`FinQA` style evaluation corpora, `sentence-transformers` +
`sqlite-vec`/`pgvector` for retrieval. No claim is made about them.

## Second pass, 2026-12-23: search, simulation and optimisation

Read from the official package registries (PyPI, npm) on 2026-12-23: version, upload date, licence field and direct
dependencies. Source code was not read again. "Learn from" means ideas only, no code. The last column is the decision for
this platform, not a judgement of the project.

| Project | Version, date | Licence | Decision | Reason |
|---|---|---|---|---|
| numba | 0.68.1, 2026-10-27 | BSD | **ADOPT** (ADR-UP-010) | Compiles the search kernel; only in the research extra, never in the hosted image |
| duckdb, pyarrow | 2.0.1, 2026-11-20; 27.0.0, 2026-12-21 | MIT; Apache-2.0 | ADOPTED before | Research frames and candle reads |
| lightweight-charts | 5.4.0, 2026-12-09 | Apache-2.0 | ADOPTED before | All price and account charts; attribution is shown |
| skfolio | 1.18.0, 2026-12-22 | BSD-3-Clause | ADAPTER, later | First choice for portfolio construction (P2-6): scikit-learn interface, purged and combinatorial cross-validation. Needs price history first |
| optuna | 5.1.0, 2026-11-16 | MIT | DEFER | Adaptive search makes "how many were tried" unclear, which the statistics need. Complete evaluation is cheap enough at the measured speed |
| ray | 2.61.0, 2026-12-05 | Apache-2.0 | DEFER | One machine is not the limit yet; see the benchmark ladder |
| polars | 2.2.0, 2026-11-24 | MIT, as published by the project | DEFER | DuckDB covers the same reads |
| ccxt | 4.5.98, 2026-12-17 | MIT | REJECT for now | Includes order placement. Public archives need no exchange client |
| yfinance | 1.9.0, 2026-12-17 | Apache-2.0 | REJECT | The licence covers the code, not the data: automated collection is barred by the source |
| gplearn; PySR | 0.4.3, 2026-01-07; 2.7.3, 2026-11-23 | BSD-3-Clause; Apache-2.0 | DEFER | Formula search multiplies trials without a reason for each. Reconsider when a campaign on real data shows that the declared hypotheses are too narrow |
| DEAP | 1.4.4, 2026-04-17 | LGPL | REJECT | Same reason, and adaptive |
| arch; statsmodels | 9.0.0, 2026-11-11; 0.15.0, 2026-08-27 | NCSA; BSD-3-Clause | VALIDATION REFERENCE | Bootstrap and reality-check functions to compare ours with, in a throwaway environment |
| nautilus_trader | 1.231.0, 2026-08-02 | LGPL-3.0-or-later | DEFER (ADR-UP-007) | Best candidate for order-book simulation once recorded depth exists |
| backtesting | 0.6.6, 2026-07-22 | AGPL-3.0 | VALIDATION REFERENCE, owner approval needed (ADR-UP-009) | See PoC 3 in `QUANT_LIBRARY_BENCHMARKS.md` |
| backtrader | 1.9.78.123, 2023-04-19 | GPLv3+ | REJECT | No release for three years |
| freqtrade | 2026.11, 2026-11-30 | GPL-3.0-only | LEARN FROM | Its look-ahead and recursive-indicator checks are the idea behind our "change later bars, compare earlier results" tests |
| hummingbot | 20261118 | Apache-2.0 | REJECT | Live market making is outside this platform |
| jesse | 3.7.7, 2026-12-18 | MIT | LEARN FROM | 40 direct dependencies and a live-trading path |
| tensortrade; FinRL | 1.0.4, 2026-02-06; see above | Apache-2.0; MIT | REJECT | Reinforcement learning needs far more independent data than one market offers |
| TradingAgents; ai-hedge-fund | GitHub only | Not confirmed; MIT by its README | LEARN FROM | Useful split into analyst, opponent and risk roles. Search results describe an opt-in live mode in newer versions of ai-hedge-fund. A language model never decides or calculates here |
| awesome-quant and similar lists | GitHub | Not confirmed | LEARN FROM | Used to find projects, never as evidence of quality |

Lean, vectorbt, qlib, OpenBB, PyPortfolioOpt, Riskfolio-Lib, quantstats and TA-Lib keep their decisions from the first pass.

## Security notes

* Untrusted-content exposure: `client-python/README.md` carries agent-directed install steps;
  `pysystemtrade` ships `AGENTS.md`, `ta4j` ships `AGENTS.md`. None were followed.
* Supply chain: `fastquant`/`quantstats` drag in scraping libraries (`yfinance`, `tweepy`);
  `empyrical-reloaded` PyPI 0.5.9 is broken on NumPy 2; `mplfinance` PyPI beta has an undeclared
  `six` import. Any future dependency must be hash-pinned (`requirements-*.txt`), covered by the
  existing `pip-audit` CI job, and justified against image growth.
* Not performed: dependency vulnerability scan of each clone (`pip-audit`/OSV against 24
  manifests) and advisory review — host/API access not available.
