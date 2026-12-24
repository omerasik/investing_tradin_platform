"""Regenerates trade-explorer.*.json from the real Python builders (fictional prices; run from the repo root).

    PYTHONPATH=src python web/e2e/support/fixtures/generate_trade_explorer_fixtures.py

The ledger, equity/drawdown and candle fixtures are the exact output of ``build_trade_ledger_v1``,
``build_equity_drawdown_v1`` and the dashboard view projections, so the browser exercises the real contract.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from uuid import UUID

from trade_platform.backtest_equity_drawdown_v1 import (
    PersistedVectorResultV1,
    build_equity_drawdown_v1,
    equity_drawdown_view_v1,
)
from trade_platform.backtest_trade_ledger_v1 import (
    AggregateExpectationV1,
    build_trade_ledger_v1,
    ledger_view_v1,
)
from trade_platform.evidence_tier_authority_v1 import EvidenceTierV1
from trade_platform.experiment_benchmark_association_v1 import (
    BenchmarkAssociationV1,
    BenchmarkInputV1,
    BenchmarkObservationV1,
)
from trade_platform.performance_analytics_view_v1 import (
    build_performance_view_v1,
    performance_unavailable_view_v1,
)
from trade_platform.research import CostModel, run_vectorized_backtest

OUT = Path(__file__).parent
BARS = 64
EXPERIMENT = UUID("11111111-1111-4111-8111-111111111111")
DATASET = UUID("33333333-3333-4333-8333-333333333333")
START = datetime(2026, 1, 1, tzinfo=UTC)
COSTS = CostModel(fixed_per_turnover=D("0.0001"), percentage_per_turnover=D("0.0005"), spread_fraction_per_turnover=D("0.0002"))

closes = [D(100 + ((i * 7) % 13) + (i // 4) - ((i * 3) % 5)) for i in range(BARS)]
pattern = [D("1"), D("1"), D("0"), D("-1"), D("-1"), D("-0.5"), D("0"), D("0"), D("1"), D("-1")]
exposures = [pattern[(i // 2) % len(pattern)] for i in range(BARS)]
exposures[-1] = D("1")  # a trade still open at the end of the data
times = [START + timedelta(days=i) for i in range(BARS)]
result = run_vectorized_backtest(list(closes), list(exposures), COSTS)
ledger = build_trade_ledger_v1(
    experiment_id=EXPERIMENT, strategy_version_id=UUID("22222222-2222-4222-8222-222222222222"), dataset_version_id=DATASET,
    strategy_version="fictional-trend-1", dataset_version="synthetic-fixture-bars-1", instrument_id="FICTIONAL-1",
    cost_model_version="fictional-cost-1", costs=COSTS, bar_times=times, closes=closes, exposures=exposures,
    evidence_tier=EvidenceTierV1.T0_SYNTHETIC, aggregate=AggregateExpectationV1.from_backtest_result(result),
)
vector = {"period_returns": [str(x) for x in result.period_returns], "equity_curve": [str(x) for x in result.equity_curve],
          "max_drawdown": str(result.max_drawdown)}
equity = equity_drawdown_view_v1(build_equity_drawdown_v1(ledger, PersistedVectorResultV1.from_wire(vector)))
view = ledger_view_v1(ledger)
evidence = build_equity_drawdown_v1(ledger, PersistedVectorResultV1.from_wire(vector))
persisted = PersistedVectorResultV1.from_wire(vector)


BENCH_CLOSES = [str(D(10000 + 130 * ((i * 5) % 11) + 25 * i + 40 * ((i * 3) % 7)) / 100) for i in range(BARS)]


def benchmark_input(shift_one_bar=False):
    """Synthetic benchmark only. ``shift_one_bar`` dates every benchmark bar one day late to exercise the refusal."""
    at = [t + timedelta(days=1) for t in times] if shift_one_bar else times
    return BenchmarkInputV1(
        association=BenchmarkAssociationV1(
            experiment_id=EXPERIMENT, benchmark_dataset_version_id=UUID("77777777-7777-4777-8777-777777777777"),
            benchmark_instrument_id="FICTIONAL-BENCH", benchmark_label="Fictional benchmark", currency="USD"),
        identity_reason=None, benchmark_quote_currency="USD", strategy_quote_currency="USD",
        observations=tuple(BenchmarkObservationV1(t, c, "1d", "RAW", 0) for t, c in zip(at, BENCH_CLOSES, strict=True)))


def performance(observed, window=None, ppy=None, rf=None, benchmark=None):
    return {**build_performance_view_v1(
        evidence=evidence, ledger=ledger, vector=persisted, observed_bar_times=observed, window_length=window,
        periods_per_year=ppy, risk_free_per_period=rf, benchmark_input=benchmark), "experiment_id": str(EXPERIMENT),
        "evidence_classification": "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY"}


# Real build_performance_view_v1 output: the sealed bar times reproduce the ledger, a gap-free daily grid.
perf_fixtures = {
    "bare": performance(times),
    "30-365-0.0001": performance(times, 30, 365, "0.0001"),
    "60-365-0": performance(times, 60, 365, "0"),
    "no-times": performance([], 30, 365, "0.0001"),
}
perf_fixtures["bench-30-365-0.0001"] = performance(times, 30, 365, "0.0001", benchmark_input())
perf_fixtures["bench-bare"] = performance(times, benchmark=benchmark_input())
perf_fixtures["bench-misaligned"] = performance(times, 30, 365, "0.0001", benchmark_input(shift_one_bar=True))
perf_fixtures["unavailable"] = {
    **performance(times), **performance_unavailable_view_v1("NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT"),
    "experiment_id": "55555555-5555-4555-8555-555555555555",
    "evidence_classification": "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY",
}

candles = []
for index, close in enumerate(closes):
    open_ = closes[index - 1] if index else close
    candles.append({
        "open_at": times[index].strftime("%Y-%m-%dT%H:%M:%SZ"), "close_at": (times[index] + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "first_bar_at": times[index].strftime("%Y-%m-%dT%H:%M:%SZ"), "last_bar_at": times[index].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bar_count": 1, "expected_bar_count": 1, "complete": True,
        "open": str(open_), "high": str(max(open_, close) + 1), "low": str(min(open_, close) - 1), "close": str(close), "volume": "1000",
    })

(OUT / "trade-explorer.ledger.json").write_text(json.dumps(view, indent=1, sort_keys=True))
(OUT / "trade-explorer.equity.json").write_text(json.dumps(equity, indent=1, sort_keys=True))
(OUT / "trade-explorer.candles.json").write_text(json.dumps(candles, indent=1, sort_keys=True))
(OUT / "trade-explorer.experiment.json").write_text(json.dumps({
    "experiment_id": str(EXPERIMENT), "strategy_id": "44444444-4444-4444-8444-444444444444",
    "strategy_version_id": "22222222-2222-4222-8222-222222222222", "strategy_version": "fictional-trend-1",
    "dataset_version_id": str(DATASET), "dataset_version": "synthetic-fixture-bars-1", "feature_versions": ["fictional-momentum-1"],
    "cost_model_version": "fictional-cost-1", "parameters": {"lookback": 5}, "created_at": "2026-03-10T00:00:00Z",
    "evidence_classification": "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY",
    "report": {"total_return": str(result.total_return), "max_drawdown": str(result.max_drawdown), "turnover": str(result.turnover)},
    "trade_ledger_materialized": True,
}, indent=1, sort_keys=True))
(OUT / "trade-explorer.performance.json").write_text(json.dumps(perf_fixtures, indent=1, sort_keys=True))
print(f"trades={len(ledger.trades)} bars={BARS}")
