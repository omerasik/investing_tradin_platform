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

Derived on read from the reconciled equity evidence. The read model owns no formula; it delegates to
`drawdown_analytics_v1`, `rolling_analytics_v1` and `calendar_analytics_v1`. Conventions: periodic simple returns, rounded
half-even to 18 decimals before the modules (largest difference reported); population estimators (ddof = 0); outputs
quantized to 8 decimals. With r = period return, rf = declared per-period risk-free rate, P = periods per year, E = compounded
equity, E_0 = 1:

- total return = prod(1 + r) - 1; annualized return = (1 + total)^(P / n) - 1, unavailable below one year of periods.
- annualized volatility = std(r) * sqrt(P); Sharpe = mean(r - rf) / std(r - rf) * sqrt(P);
  Sortino = mean(r - rf) / downside deviation * sqrt(P), MAR = rf, deviation averaged over all window periods.
- window max drawdown = min(E_t / max(E_0..E_t) - 1) with the peak seeded at the window start (window-local).
- drawdown episode: starts at the last bar attaining the running peak (exact ties count; the equity summary reports the
  first such bar at the same level), ends at the first bar with E >= peak; depth = E_trough / E_peak - 1; ulcer index =
  sqrt(mean(drawdown^2)); time underwater = underwater periods / periods.
- calendar bucket return = prod(1 + r) - 1 over periods dated inside the month/quarter/year; year-to-date stops at the last
  period of the evidence; a bucket not wholly inside the evidence's coverage is `PARTIAL`.

Evidence separation: window length, periods per year and the risk-free rate are operator-declared (`source =
OPERATOR_DECLARED`, `verification = NOT_A_PROPERTY_OF_THE_SEALED_DATASET`) and have no default. The valuation frequency is the
only dataset property reported, and only when the recovered bar times prove a gap-free 24 h grid. Bar times are accepted only
from the members of the SEALED historical dataset whose id and content hash equal the experiment's research dataset; matching
count, first/last bar and trade-boundary times are necessary but cannot detect a substituted intermediate timestamp, so a hash
mismatch makes the time mapping, rolling and calendar sections `UNAVAILABLE`. Research evidence only; never execution
authority.

### Benchmark-relative section (`benchmark`)

A benchmark exists only if the operator persisted an explicit, immutable association (`experiment_benchmark_associations`,
migration `20261021_0069`, one per experiment, no automatic selection). It names a SEALED benchmark dataset version and
instrument and declares currency, `SIMPLE_CLOSE_TO_CLOSE`, `DAILY` and `EXACT_TIMESTAMP_MATCH_NO_FILL`. Returns are derived on
read: b_t = close_t / close_(t-1) - 1 on the sealed raw closes, rounded half-even to 18 decimals. The section is `AVAILABLE`
only if (all else gives a stable reason and no metric): the benchmark's sealed hash equals its research dataset hash; the
instrument master's quote currency of both the benchmark and the strategy instrument equals the declared currency; every
observation is `1d` with one single non-`LATEST_ADJUSTED` adjustment status; and the benchmark bar instants equal the
experiment's verified bar times exactly (same count, strictly increasing, no duplicate or revised bar, no fill, no shift).
Return j of both series is dated by the instant of bar j + 1; the first benchmark return is never assumed to match the first
strategy return. With p = strategy return, active a = p - b, P declared periods per year, population estimators and rf = 0:

- tracking error = std(a) * sqrt(P); information ratio = mean(a) / std(a) * sqrt(P); beta = cov(p, b) / var(b);
  correlation = cov(p, b) / (std(p) * std(b)); alpha = (mean(p) - beta * mean(b)) * P; active return = mean(a) * P;
  up (down) capture = mean(p | b > 0 (< 0)) / mean(b | b > 0 (< 0)). A zero denominator yields a reason, never 0.
- strategy / benchmark total return = prod(1 + r) - 1; excess total return = strategy growth - benchmark growth.
- chart: growth of 1 at the first bar for both series, compounded from the aligned returns (12 decimals).

Every exposed figure has an exact-rational reference test (`tests/test_experiment_benchmark_association_v1.py`) that does
not call the analytics module. The association currency is checked against the instrument master, not against a quoted
price series; price benchmarks ignore distributions unless the sealed series is itself total-return.
