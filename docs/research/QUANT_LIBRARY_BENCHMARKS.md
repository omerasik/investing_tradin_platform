# Quant library comparison and benchmarks

Status: research, 2026-12-18. Everything numeric here was produced by the scripts in
`docs/research/poc/` (deterministic seeded fixtures, no network, no credentials, no database).
Environment: Python 3.13, numpy 2.5.5, pandas 3.1.2, scipy 1.18.1, matplotlib 3.11.2 in a
throwaway virtualenv; `empyrical-reloaded` imported from the pinned source
(`b057c73e61a2f782786dd49fedfbe84c68a7a80d`) via `PYTHONPATH`. Single run per size; timings are
indicative, not statistically characterised. Raw output: `poc/parity_metrics.result.json`,
`poc/mplfinance_report.result.json`.

## PoC 1 — numerical parity: internal Decimal metrics vs empyrical-reloaded

Internal side: `strategy_scorecard_v2.performance_metrics` and
`portfolio_risk.historical_var_cvar` imported unmodified. Fixture: seeded linear-congruential
daily returns in [-1.9 %, +2.1 %], n = 252 / 756 / 2,520, `periods_per_year = 252`.

Relative difference |internal − empyrical| / |empyrical|, n = 756 (other sizes in the JSON):

| Metric | Internal | empyrical | Rel. diff | Verdict |
|---|---|---|---|---|
| total return | 1.2120860893501588 | 1.2120860893501564 | 2.0e-15 | **match** |
| annualized return / CAGR | 0.30296877515648 | 0.30296877515648 | 1.3e-15 | **match** |
| Sortino (MAR 0) | 2.30192481687790 | 2.30192481687790 | 9.6e-16 | **match** |
| Calmar | 1.51903828567144 | 1.51903828567144 | 5.8e-15 | **match** |
| max drawdown | −0.19944775455252 | −0.19944775455252 | 4.5e-15 | **match** |
| annualized volatility | 0.18720750640767 | 0.18733144386346 | 6.6e-4 | convention (below) |
| Sharpe (rf 0) | 1.50791674303164 | 1.50691911358533 | 6.6e-4 | convention (below) |
| VaR 95 % (loss) | 0.01712 | 0.01709 | 1.8e-3 | convention (below) |
| CVaR 95 % (loss) | 0.0182389 | 0.0182389 | 0 | **match** (integral tail count 38) |

The same five exact matches (≤ 6e-15) hold at n = 252 and 2,520.

### Findings (verified)

1. **Population vs sample standard deviation.** `performance_metrics` divides variance by N
   (`variance = Σ(x−μ)² / N`, `strategy_scorecard_v2.py:170-172`); empyrical uses N−1. The ratio
   internal/empyrical Sharpe is 1.000662 at n = 756, exactly `√(n/(n−1))`; it shrinks with n
   (1.000198 at n = 2,520). Neither is wrong, but the metric table does not state the convention,
   so a reader comparing against any external tool sees a silent ~0.07 %–0.2 % gap. Action:
   document ddof = 0 in the metric definition; do not change values already bound into persisted
   scorecard hashes without a versioned `scorecard_v3`.
2. **Sharpe has an implicit zero risk-free rate and no `risk_free` input.** True of Sortino
   (MAR = 0) as well. Correct for a stated-assumption research metric, but the assumption must
   be a recorded field (never an invented default) when excess-return Sharpe is introduced.
3. **VaR quantile definition.** `historical_var_cvar` takes the k-th lowest return with
   `k = ceil(n·α)` (no interpolation); empyrical interpolates. 1.712 % vs 1.709 % at n = 756.
   CVaR agrees whenever `n·α` is an integer. The internal definition is the conservative,
   auditable one; it needs a documented name ("historical, lower order statistic") in the
   policy docs.
4. **Fail-closed CAGR is stricter than the oracle.** Internal returns `UNAVAILABLE` for CAGR when
   fewer than `periods_per_year` observations exist; empyrical always annualises. That is the
   intended behaviour (CLAUDE.md: never compute from insufficient data) and should be kept.
5. **Drawdown, Calmar, Sortino, total/annual return are numerically identical**, including the
   peak seeded with the initial equity of 1.
6. Cost: internal Decimal path 11.6 ms / 172 KiB peak at n = 756 and 38 ms / 563 KiB at
   n = 2,520 vs ~0.6 ms for float numpy. Irrelevant for one scorecard per backtest; it buys
   exact reproducibility. Not a reason to switch.

### Defect found in the oracle (verified)

`empyrical-reloaded` **0.5.9 from PyPI raises `AttributeError: np.NINF was removed in the NumPy
2.0 release`** inside `downside_risk` (hence `sortino_ratio`) on numpy 2.5.5. The pinned HEAD no
longer contains `NINF`. Therefore any parity job must install from a pinned git SHA (or pin
`numpy<2`), never "latest from PyPI".

## PoC 2 — mplfinance static report

`poc/mplfinance_report.py`: candlesticks + volume + 20/50 moving averages + entry/exit scatter
markers placed only at caller-supplied bars. Package: PyPI `mplfinance 0.12.10b0` (beta; last
upstream commit 2024-04-02).

| Bars | Wall time | Python-heap peak | PNG |
|---|---|---|---|
| 250 | 0.75 s | 7.4 MiB | 54 KiB |
| 2,500 | 4.72 s | 30.0 MiB | 102 KiB |
| 10,000 | 18.08 s | 113.4 MiB | 93 KiB |

(tracemalloc sees Python allocations only; native matplotlib memory is not included, so true RSS
is higher.) Findings: it works and invents no data; time is roughly linear in bars (≈1.8 ms/bar),
unsuitable inside a request path for long histories; `import mplfinance` fails on a clean
install because `six` is imported but not declared (`mplfinance/_utils.py:22` vs
`setup.py:26`); a missing system font produced `findfont` warnings in the headless container.
Conclusion: offline/CI report generation only, with pinned `six`, a bundled font, and a
downsampling policy (e.g. ≤ 2,500 bars per static report).

## Design comparison (source-read; no execution)

| Concern | This platform (read) | pysystemtrade (GPL-3.0, ideas only) | fastquant | ta4j |
|---|---|---|---|---|
| Arithmetic | `Decimal`, quantised, hash-bound (`backtest_equity_drawdown_v1`) | float pandas | float via backtrader | `Num` (Decimal or double) |
| Equity/drawdown reconciliation | persisted engine curve ≡ ledger-derived curve within `periods × 1e-26`; realised balance vs bar-close equity separate; intraperiod risk `UNAVAILABLE` | none comparable | none | `analysis`/`criteria` packages |
| Walk-forward / OOS | `strategy_lab_walk_forward_v1.py`, `strategy_lab_splits_v1.py` (purged splits referenced in `current-phase.yaml`) | rolling/expanding refit in accounts stage | grid search only | `walkforward/` package |
| Parameter robustness / cost fragility | `research_parameter_robustness_v1.py`, `research_cost_fragility_v1.py`, `research_cost_sensitivity_v1.py` | — | — | — |
| Vol targeting / forecast scaling | not found in the modules inspected | core feature (`forecast_scale_cap.py`, `positionsizing.py`) | — | — |
| Futures roll/carry | contract authorities (`futures_contracts.py`, `futures_term_structure.py`) but no roll-adjusted continuous-series strategy engine found | core | — | — |
| Look-ahead protection | knowledge vs effective time (`knowledge_time_doctrine_v1.py`, `pit_*`) | by construction in rule code, not enforced by data model | none | bar-by-bar |

Weaknesses identified in the platform (each traced to code or measurement above):
(a) undeclared ddof / rf conventions in metrics (PoC 1); (b) unnamed VaR quantile rule;
(c) no volatility-targeting / forecast-scaling position-sizing layer for the Strategy Lab, and
no continuous-futures roll module — the genuine capability gaps pysystemtrade highlights;
(d) `performance_metrics(..., periods_per_year=252)` takes a caller-supplied annualisation that is
never cross-checked against the dataset's bar interval or calendar. Both call sites were read:
the crypto open-to-open path passes an explicit `PRESENTATION_PERIODS_PER_YEAR = 365`
(`open_to_open_validation_orchestration_v1.py:136,1769`) — correct for a 24/7 daily series;
`trend_research_v2.py:709` relies on the 252 default for synthetic (T0) engineering data, which is
harmless today but is a latent trap if that path ever receives a crypto or non-equity series.
Recommended: make the argument required, or derive it from the declared bar calendar.

## Not performed (stated, not hidden)

* Look-ahead, survivorship, leakage, corporate-action and timestamp-alignment tests against an
  external strategy engine (vectorbt/zipline-reloaded/fastquant): none was integrated, so no
  claim is made. They are specified as Phase D acceptance tests in the roadmap.
* Provider fault-injection tests (429, timeouts, malformed, duplicate, conflicting): require an
  adapter; specified in `FINANCIAL_DATA_PROVIDER_MATRIX.md`.
* ta-lib, vectorbt, pyfolio-reloaded, quantstats runtime benchmarks; peak RSS; Docker image
  size deltas; cold-start measurement on Cloud Run (no hosted deployment authorized).
* GPL-3.0 legal opinion: this is an engineering reading of the license text, not legal advice.

## Reproduce

```bash
python3 -m venv /tmp/poc && /tmp/poc/bin/pip install --only-binary=:all: numpy pandas scipy matplotlib mplfinance six
git clone https://github.com/stefan-jansen/empyrical-reloaded /tmp/emp && git -C /tmp/emp checkout b057c73e61a2f782786dd49fedfbe84c68a7a80d
PYTHONPATH=src:/tmp/emp/src /tmp/poc/bin/python docs/research/poc/parity_metrics.py
/tmp/poc/bin/python docs/research/poc/mplfinance_report.py /tmp/out
```
