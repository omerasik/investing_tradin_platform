# Backtesting Standard

Use independent vectorized and event-driven engines. Include fees, spread, slippage, market impact, latency, corporate actions, funding, borrow, margin and currency effects as applicable. Run optimistic, base, and pessimistic scenarios; promotion relies on base and pessimistic results.

Cross-engine reports reconcile timestamps, orders, fills, position accounting, costs and corporate-action treatment. Material unexplained divergence, leakage, omitted costs, or unrealistic fills blocks promotion.

Execution degradation must be reported, not hidden: base, 1.5x, 2x and 3x
slippage plus wider-spread and higher-impact scenarios all retain return,
annualized return where valid, Sharpe/Sortino, drawdown, turnover, cost and
baseline degradation. Latency is expressed in meaningful whole bars at the
dataset frequency and retains changed/missed fills and decay. Capacity reports
multiple capital levels, participation, fill/unfilled estimates and post-impact
metrics. All are immutable evidence; OHLCV alone must be labelled an estimate.

## Performance analytics read model (`GET /operator-dashboard/experiments/{id}/performance`)

Derived on read from the reconciled equity evidence (the engine's persisted per-bar net returns, proven to be the
series the hash-verified trade ledger reconciled against). The read model owns no formula; it delegates to
`drawdown_analytics_v1`, `rolling_analytics_v1`, `calendar_analytics_v1` and `benchmark_analytics_v1`, and labels each
section `COMPLETE`, `PARTIAL`, `UNAVAILABLE` or `NOT_CONFIGURED`. A missing input disables only its own section.

Conventions: periodic simple returns, rounded half-even to 18 decimals before the modules (largest difference reported);
population estimators (ddof = 0); outputs quantized to 8 decimals.

Formulas (r = period return, rf = declared per-period risk-free rate, P = periods per year, E = compounded equity, E_0 = 1):

- total return = prod(1 + r) - 1; annualized return = (1 + total)^(P / n) - 1, unavailable below one year of periods.
- annualized volatility = std(r) * sqrt(P); Sharpe = mean(r - rf) / std(r - rf) * sqrt(P);
  Sortino = mean(r - rf) / downside deviation * sqrt(P), MAR = rf, deviation averaged over all window periods.
- window max drawdown = min(E_t / max(E_0..E_t) - 1) with the peak seeded at the window start (window-local).
- drawdown episode: starts at the last bar attaining the running peak (exact ties count; the equity summary reports the
  first such bar at the same level), ends at the first bar with E >= peak; depth = E_trough / E_peak - 1; ulcer index =
  sqrt(mean(drawdown^2)); time underwater = underwater periods / periods.
- benchmark (r_p, r_b aligned, rf = 0): active = r_p - r_b; tracking error = std(active) * sqrt(P); information ratio =
  mean(active) / std(active) * sqrt(P); beta = cov(r_p, r_b) / var(r_b); correlation = cov / (std(r_p) std(r_b));
  alpha = (mean(r_p) - beta mean(r_b)) * P (arithmetic); active return = mean(active) * P; up/down capture =
  mean(r_p | r_b > 0 or < 0) / mean(r_b | same), arithmetic. Independently re-derived in exact rational arithmetic by
  `tests/test_performance_analytics_view_v1.py`.
- calendar bucket return = prod(1 + r) - 1 over periods dated inside the month/quarter/year; year-to-date stops at the
  as-of date (the last period of the evidence); a bucket not wholly inside the evidence's coverage is `PARTIAL`.

Never invented: dates are used only through `bind_bar_calendar_v1`, which accepts a per-bar timeline only if it agrees
with the persisted count, first/last bar and every trade timestamp (necessary, never sufficient), has one bar per UTC date,
and its canonical hash equals a `sealed_timeline_hash` obtained independently from the experiment's sealed evidence. No sealed timeline hash, per-bar timeline or
benchmark is persisted today, so calendar and benchmark sections are `UNAVAILABLE` and drawdown/rolling use the bar-index
axis. Window length, valuation frequency, periods per year and risk-free rate are operator query parameters with no default;
without a verified timeline only `DAILY` is evaluated, checked solely against the necessary condition that the recorded
first-to-last span covers at least one calendar day per bar. Research evidence only; never execution authority.
