"""Isolated parity PoC: internal Decimal metrics vs empyrical-reloaded / quantstats.
Deterministic fixture (seeded LCG, no RNG library). No network, no credentials."""
import sys, time, tracemalloc, json
from decimal import Decimal, getcontext
import numpy as np, pandas as pd
getcontext().prec = 28
from trade_platform.strategy_scorecard_v2 import performance_metrics
from trade_platform.portfolio_risk import historical_var_cvar
import empyrical as ep

def fixture(n, seed=12345):
    s = seed; out = []
    for _ in range(n):
        s = (1103515245 * s + 12345) % 2**31
        out.append(Decimal(int(s % 4001) - 1900) / Decimal(100000))  # -1.9%..+2.1%
    return tuple(out)

res = {}
for n in (252, 756, 2520):
    r = fixture(n)
    tracemalloc.start(); t0 = time.perf_counter()
    m = {o.name: o.value for o in performance_metrics(r, periods_per_year=252)}
    t_int = time.perf_counter() - t0; _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
    s = pd.Series([float(x) for x in r], index=pd.bdate_range("2020-01-01", periods=n))
    t0 = time.perf_counter()
    e = {"annualized_return": ep.annual_return(s), "annualized_volatility": ep.annual_volatility(s),
         "sharpe": ep.sharpe_ratio(s), "sortino": ep.sortino_ratio(s), "calmar": ep.calmar_ratio(s),
         "max_drawdown": ep.max_drawdown(s), "total_return": ep.cum_returns_final(s)}
    t_ep = time.perf_counter() - t0
    row = {}
    for k, v in e.items():
        iv = m.get(k)
        row[k] = {"internal": None if iv is None else float(iv), "empyrical": float(v),
                  "rel_diff": None if iv is None else float(abs(float(iv) - float(v)) / max(abs(float(v)), 1e-18))}
    # ddof sensitivity: internal population std vs sample std
    row["_sharpe_ratio_internal_over_empyrical"] = float(m["sharpe"]) / float(e["sharpe"])
    row["_expected_ddof_ratio_sqrt((n-1)/n)"] = ((n - 1) / n) ** 0.5
    # VaR/CVaR vs numpy quantile-based
    v = historical_var_cvar(list(r), confidence=Decimal("0.05"))
    row["var95_internal"] = float(v.var_loss); row["cvar95_internal"] = float(v.cvar_loss)
    row["var95_empyrical"] = float(-ep.value_at_risk(s, cutoff=0.05)) if hasattr(ep, "value_at_risk") else None
    row["cvar95_empyrical"] = float(-ep.conditional_value_at_risk(s, cutoff=0.05)) if hasattr(ep, "conditional_value_at_risk") else None
    row["_perf"] = {"internal_ms": round(t_int*1e3,2), "internal_peak_kib": round(peak/1024,1), "empyrical_ms": round(t_ep*1e3,2)}
    res[n] = row
print(json.dumps(res, indent=1))
