"""Discovery campaigns from the command line: run one on recorded prices, measure how often it is wrong, and how fast it is.

    python scripts/alpha_discovery.py markets --research-root DIR
    python scripts/alpha_discovery.py run --research-root DIR --series HASH --timeframe 1h --ledger discovery.sqlite \\
        --validation-percent P --fee-percent P --half-spread-percent P --slippage-percent P --long-carry P --short-carry P \\
        --alpha A --minimum-trades N --maximum-overfit P --minimum-neighbours P --cost-stress X
    python scripts/alpha_discovery.py run --binance-root DIR --symbol BTCUSDT --first 2020-01 --last 2026-07 --timeframe 4h ...
    python scripts/alpha_discovery.py trial --binance-root DIR --market BTCUSDT 2020-01 btc.sqlite --market SOLUSDT 2020-09 sol.sqlite \\
        --last 2026-07 --first-window 2020-12-01 2024-08-22 --second-window 2024-11-08 2026-07-31 --alpha A ...
    python scripts/alpha_discovery.py evaluate --binance-root DIR --market BTCUSDT 2020-01 --market SOLUSDT 2020-09 --last 2026-07 \\
        --window 2020-12-01 2024-08-22 --risk-percent 1 --evaluation-rules rules.json --days 120 --every 5 ...
    python scripts/alpha_discovery.py calibrate --markets 40 --edges 0,0.1,0.2
    python scripts/alpha_discovery.py benchmark --sizes 1000,10000,100000

``run`` reads the catalogued research windows only, so holdout cut, hash checks and claim ceiling are those of the chart.
``--declare-only`` prints the identity of the campaign without a single result, so that it can be written down first.
Costs and gates are required: this script knows none. ``--funding FILE`` would replace the flat holding costs, which must then
be zero, by a published funding history. Since A-7 it is refused with catalogued candles: a contract that pays funding is
liquidated at its mark price, which they do not carry. The file format stays as it was: a CSV file with the columns ``at,rate,price,interval_seconds``, times in ISO 8601
with their offset. The file is yours; nothing is downloaded, and a missing payment is refused. With ``--binance-root`` the
prices and their funding come from the files that ``scripts/binance_history.py`` stored, and the holding costs must be zero
too. The ledger remembers how often a market was searched, so keep one
ledger per research effort. A file that does not exist yet also needs --new-ledger. ``--registry`` names the register that every
engine shares (``research_registry_v1``): each window is counted against all uses there and recorded before it is opened, and a
validation on time whose history it does not know is refused. A new register needs --new-registry and knows nothing before today. The report is RESEARCH_ONLY and admits nothing.

``trial`` judges the published trend rules of ``fixed_rule_trial_v1`` on daily bars, on all named markets together. Each
market names the ledger that knows its earlier campaigns. The windows are UTC days; the second one opens for survivors only.
With ``--risk-percent`` it judges ``risk_sized_rules_v1`` on hourly bars instead: rules with a stop and a fixed risk per trade.

``evaluate`` follows the same risk-sized rules through the rules of trading evaluations (``fixed_rule_evaluation_v1``). The file
is a JSON list of ``{"source": ..., "rules": ...}`` as the page "Evaluation rules" sends them. It judges no rule and opens no
ledger, so give it only a window that a trial has already used.

``calibrate`` and ``benchmark`` use generated markets and say so in their output. ``calibrate`` runs whole campaigns on
markets without an edge (every candidate is a false one) and with a planted one. ``benchmark`` measures complete campaigns,
statistics and ledger included, never the bare kernel.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime
from decimal import Decimal
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np

from trade_platform.alpha_discovery_v1 import (
    AlphaDiscoveryError,
    CampaignV1,
    DiscoveryLedgerV1,
    GatesV1,
    bars_hash_v1,
    run_campaign_v1,
    variant_indices_v1,
    warm_up_v1,
)
from trade_platform.alpha_hypotheses_v1 import HypothesisV1, library_v1
from trade_platform.binance_vision_um_history_v1 import (
    SYMBOLS_V1,
    BinanceHistoryError,
    market_history_v1,
)
from trade_platform.fixed_rule_evaluation_v1 import evaluate_fixed_rule_v1
from trade_platform.fixed_rule_trial_v1 import (
    TrialGatesV1,
    TrialMarketV1,
    declare_trial_v1,
    published_trend_rules_v1,
    risk_sized_rules_v1,
    run_trial_v1,
)
from trade_platform.funding_series_v1 import (
    FundingSeriesError,
    FundingSeriesV1,
    funding_series_v1,
)
from trade_platform.instrument_chart_v1 import (
    MAX_CHART_CANDLES_V1,
    find_research_window_series_v1,
    list_research_window_series_v1,
    read_chart_candles_v1,
)
from trade_platform.prop_firm_rulebook_v1 import PropFirmRulebookV1
from trade_platform.prop_firm_simulation_v1 import PropFirmSimulationRefused
from trade_platform.prop_firm_test_v1 import PropFirmTestRefused, parse_rulebook_v1
from trade_platform.research_registry_v1 import ResearchRegistryV1, record_documented_v1
from trade_platform.rule_strategy_engine_v1 import (
    BarSeriesV1,
    CostAssumptionsV1,
    RuleStrategyEngineError,
    measures_v1,
    parse_costs_v1,
    run_rule_strategy_v1,
)
from trade_platform.rule_strategy_kernel_v1 import RuleKernelV1
from trade_platform.rule_strategy_v1 import RuleStrategyRefused
from trade_platform.strategy_builder_v1 import bars_from_candles_v1
from trade_platform.synthetic_markets_v1 import synthetic_market_v1

# Used on generated markets only, to exercise the machinery. They are not recommendations and ``run`` never sees them.
_TEST_COSTS = CostAssumptionsV1(*map(Decimal, ("0.05", "0.01", "0.02", "0", "0")))
_TEST_GATES = GatesV1(alpha=0.1, minimum_trades=20, maximum_overfit=0.5, minimum_neighbours=0.5, cost_stress=Decimal(2))


def read_bars(root: Path, series_hash: str, timeframe: str) -> tuple[BarSeriesV1, str, int]:
    """All candles of one catalogued window, the name of its market, and how many candles lack some of their minutes."""
    series = find_research_window_series_v1(root, series_hash)
    if series is None or series.instrument is None:
        raise SystemExit("This series is not a proven research window of that directory.")
    view = read_chart_candles_v1(series, research_root=root, timeframe=timeframe, limit=MAX_CHART_CANDLES_V1)
    candles, page = list(view.candles), view
    while page.earlier_end is not None:
        page = read_chart_candles_v1(series, research_root=root, timeframe=timeframe, limit=MAX_CHART_CANDLES_V1, end=page.earlier_end)
        candles = [*page.candles, *candles]
    bars = bars_from_candles_v1(view.model_copy(update={"candles": candles}))
    return bars, series.instrument, sum(not candle.complete for candle in candles)


def read_funding(path: Path) -> FundingSeriesV1:
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != ["at", "rate", "price", "interval_seconds"]:
            raise SystemExit("The funding file needs the columns at,rate,price,interval_seconds.")
        try:
            return funding_series_v1([(datetime.fromisoformat(row["at"]), Decimal(row["rate"]), Decimal(row["price"]),
                                       int(row["interval_seconds"])) for row in reader])
        except (ArithmeticError, TypeError, ValueError) as error:
            raise SystemExit(f"The funding file cannot be used: {error}") from error


def campaign(bars: BarSeriesV1, hypotheses: tuple[HypothesisV1, ...], *, market: str, synthetic: bool, costs: CostAssumptionsV1,
             gates: GatesV1, validation_percent: Decimal, variants: int, seed: int, draws: int = 999, folds: int = 3,
             incomplete_bars: int = 0, funding: FundingSeriesV1 | None = None) -> CampaignV1:
    start = warm_up_v1(hypotheses)
    cut = bars.size - int((bars.size - start) * validation_percent / 100)
    return CampaignV1(market=market, synthetic=synthetic, bars_hash=bars_hash_v1(bars), hypotheses=hypotheses, costs=costs, gates=gates,
                      search_start=start, search_stop=cut, validation_start=cut, validation_stop=bars.size,
                      variants_per_hypothesis=variants, seed=seed, draws=draws, folds=folds, incomplete_bars=incomplete_bars,
                      funding_hash=None if funding is None else funding.content_hash)


# ---------------------------------------------------------------------------
# Calibration
# ---------------------------------------------------------------------------


def _calibration_market(task: tuple[int, float, int, int]) -> tuple[float, int, int, int]:
    seed, edge, size, variants = task
    bars = synthetic_market_v1(seed=seed, bars=size, persistence=edge)
    hypotheses = library_v1(conditions=("always",))
    declared = campaign(bars, hypotheses, market="generated", synthetic=True, costs=_TEST_COSTS, gates=_TEST_GATES,
                        validation_percent=Decimal(30), variants=variants, seed=seed)
    with tempfile.TemporaryDirectory() as folder:
        report = run_campaign_v1(bars, declared, DiscoveryLedgerV1(Path(folder) / "l.sqlite"), now=datetime.now(UTC))
    assert report is not None
    passed = sum(1 for result in report["results"] if result.get("p_search", 1.0) <= report["search"]["level"])
    return edge, report["candidates"], passed, int(report["validation"]["opened"])


def calibrate(markets: int, edges: list[float], size: int, variants: int, workers: int) -> dict[str, Any]:
    tasks = [(1_000 + seed, edge, size, variants) for edge in edges for seed in range(markets)]
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        rows = list(pool.map(_calibration_market, tasks))
    out = []
    for edge in edges:
        mine = [row for row in rows if row[0] == edge]
        out.append({"planted_persistence": edge, "markets": len(mine), "search_passed": sum(1 for r in mine if r[2]),
                    "validation_opened": sum(r[3] for r in mine), "campaigns_with_a_candidate": sum(1 for r in mine if r[1])})
    return {"data": "SYNTHETIC", "hypotheses": len(library_v1(conditions=("always",))), "bars": size, "variants_per_hypothesis": variants,
            "gates": _TEST_GATES.payload(), "costs": _TEST_COSTS.payload(), "results": out}


# ---------------------------------------------------------------------------
# Benchmark
# ---------------------------------------------------------------------------


def _budget(bars: BarSeriesV1, hypotheses: tuple[HypothesisV1, ...], total: int) -> int:
    """The number of variants per hypothesis that comes closest to ``total`` before inadmissible ones are left out."""
    sizes = [item.strategy.cardinality for item in hypotheses]
    low, high = 1, max(sizes)
    while low < high:
        middle = (low + high) // 2
        if sum(min(size, middle) for size in sizes) < total:
            low = middle + 1
        else:
            high = middle
    return low


def _parity(bars: BarSeriesV1, declared: CampaignV1, sample: int) -> dict[str, Any]:
    """Random variants of the campaign in the fast kernel and in the exact engine."""
    rng, kernel, lines = np.random.default_rng(declared.seed), RuleKernelV1(bars), {}
    worst, trades = 0.0, 0
    for at in rng.choice(len(declared.hypotheses), min(sample, len(declared.hypotheses)), replace=False):
        item = declared.hypotheses[int(at)]
        index = variant_indices_v1(declared, item)[:1]
        fast = kernel.evaluate_points(item.strategy, index, declared.costs, start=declared.search_start, stop=declared.search_stop, blocks=32)
        run = run_rule_strategy_v1(bars, item.strategy.resolve(item.strategy.point_at(int(index[0]))), declared.costs, capital=Decimal(1),
                                   start=declared.search_start, stop=declared.search_stop, lines=lines)
        exact = measures_v1(run)
        worst = max(worst, *(abs(float(exact[name] or 0) - float(getattr(fast, name)[0])) for name in ("net_return", "max_drawdown", "trades")))
        trades += len(run.trades)
    return {"variants": min(sample, len(declared.hypotheses)), "trades": trades, "largest_difference": worst}


def benchmark(sizes: list[int], bars_count: int, workers: int, instruments: int = 1) -> dict[str, Any]:
    hypotheses, rows = library_v1(), []
    markets = [synthetic_market_v1(seed=5 + number, bars=bars_count) for number in range(instruments)]
    declare = lambda bars, budget: campaign(bars, hypotheses, market="generated", synthetic=True, costs=_TEST_COSTS, gates=_TEST_GATES,
                                            validation_percent=Decimal(30), variants=budget, seed=1)
    run_campaign_v1(markets[0], declare(markets[0], 1), DiscoveryLedgerV1(Path(tempfile.mkdtemp()) / "warm.sqlite"), now=datetime.now(UTC))
    for size in sizes:
        budget = _budget(markets[0], hypotheses, size)
        with tempfile.TemporaryDirectory() as folder:
            before, started = _cpu(), time.perf_counter()
            tried, stored = 0, 0
            for number, bars in enumerate(markets):
                path = Path(folder) / f"{number}.sqlite"
                report = run_campaign_v1(bars, declare(bars, budget), DiscoveryLedgerV1(path), now=datetime.now(UTC), workers=workers)
                assert report is not None
                tried, stored = tried + report["search"]["variants_tried"], stored + path.stat().st_size
            seconds = time.perf_counter() - started
            declared = declare(markets[0], budget)
            rows.append({
                "variants": tried, "instruments": instruments, "bars_searched": declared.search_stop - declared.search_start,
                "seconds": round(seconds, 2), "variants_per_second": round(tried / seconds), "cpu_seconds": round(_cpu() - before, 1),
                "peak_memory_mb_per_process": _peak(), "ledger_mb": round(stored / 1e6, 2)})
        print(json.dumps(rows[-1]), file=sys.stderr, flush=True)
    declared = declare(markets[0], _budget(markets[0], hypotheses, sizes[0]))
    return {"data": "SYNTHETIC", "hypotheses": len(hypotheses), "workers": workers, "bars": bars_count, "rows": rows,
            "parity": _parity(markets[0], declared, 60), "resumed_equals_uninterrupted": _resumes(markets[0], declared)}


def _resumes(bars: BarSeriesV1, declared: CampaignV1) -> bool:
    now, hashes = datetime.now(UTC), []
    with tempfile.TemporaryDirectory() as folder:
        for name, stops in (("whole", ()), ("stopped", (40, 100))):
            for stop in stops:  # a new ledger object each time, as after a crash
                assert run_campaign_v1(bars, declared, DiscoveryLedgerV1(Path(folder) / name), now=now, stop_after_chunks=stop) is None
            report = run_campaign_v1(bars, declared, DiscoveryLedgerV1(Path(folder) / name), now=now)
            assert report is not None
            hashes.append(report["content_hash"])
    return hashes[0] == hashes[1]


def _usage() -> list[Any]:
    import resource  # not on Windows, where only the benchmark is unavailable

    return [resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]


def _cpu() -> float:
    return sum(use.ru_utime + use.ru_stime for use in _usage())


def _peak() -> int:
    return max(use.ru_maxrss for use in _usage()) // 1_024


# ---------------------------------------------------------------------------


CAMPAIGN_KIND, TRIAL_KIND = "alpha-discovery-v1", "fixed-rule-trial-v1"
_NEW_LEDGER = "begin a ledger that does not exist yet. It counts from one: only right if nobody has searched these prices before"


def _ledger(path: Path, begin: bool, registry: ResearchRegistryV1, kind: str) -> DiscoveryLedgerV1:
    """A lost or mistyped file must not start the count of earlier looks again without a word."""
    if not path.exists() and not begin:
        raise SystemExit(f"There is no ledger at {path}. A new one forgets every earlier use of these prices, and the limits for luck become too kind. "
                         "Name the file of the earlier searches, or add --new-ledger if there were none.")
    return DiscoveryLedgerV1(path, registry=registry, kind=kind)


def _registry(path: Path | None, begin: bool) -> ResearchRegistryV1:
    """The register of research that every engine shares (A-3). A new one knows nothing before today, so nothing before today
    can be validated with it: a lost file never makes used prices look unused."""
    if path is None:
        raise SystemExit("Name the register of research with --registry: every engine counts its uses there.")
    if not path.exists() and not begin:
        raise SystemExit(f"There is no register of research at {path}. Name the owner's register, or add --new-registry to begin one that "
                         "knows every use from today on only.")
    now = datetime.now(UTC)
    registry = ResearchRegistryV1(path, now=now)
    record_documented_v1(registry, now=now)
    return registry


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    markets = commands.add_parser("markets")
    markets.add_argument("--research-root", type=Path, required=True)
    run = commands.add_parser("run")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--research-root", type=Path)
    source.add_argument("--binance-root", type=Path)
    run.add_argument("--series", help="with --research-root")
    run.add_argument("--symbol", choices=SYMBOLS_V1, help="with --binance-root")
    for name in ("first", "last"):
        run.add_argument(f"--{name}", type=lambda text: date.fromisoformat(f"{text}-01"), help="month, with --binance-root")
    run.add_argument("--timeframe", required=True)
    run.add_argument("--ledger", type=Path, required=True)
    run.add_argument("--new-ledger", action="store_true", help=_NEW_LEDGER)
    for name in ("validation-percent", "fee-percent", "half-spread-percent", "slippage-percent", "long-carry", "short-carry", "cost-stress"):
        run.add_argument(f"--{name}", type=Decimal if name in ("validation-percent", "cost-stress") else str, required=True)
    for name in ("alpha", "maximum-overfit", "minimum-neighbours"):
        run.add_argument(f"--{name}", type=float, required=True)
    run.add_argument("--minimum-trades", type=int, required=True)
    run.add_argument("--variants", type=int, default=2_000, help="largest number of variants per hypothesis; more ranges are sampled")
    run.add_argument("--seed", type=int, default=1)
    run.add_argument("--draws", type=int, default=999, help="random draws of the test; a window that was used before needs more")
    run.add_argument("--funding", type=Path, help="published funding history as CSV, in place of the flat holding costs")
    run.add_argument("--declare-only", action="store_true", help="print the identity and the windows of the campaign and stop: nothing is tested")
    run.add_argument("--report", type=Path, help="write the full report here as JSON")
    trial, evaluation = commands.add_parser("trial"), commands.add_parser("evaluate")
    trial.add_argument("--market", action="append", nargs=3, required=True, metavar=("SYMBOL", "FIRST_MONTH", "LEDGER"), help="once for each market")
    trial.add_argument("--new-ledger", action="store_true", help=_NEW_LEDGER)
    for command in (run, trial):
        command.add_argument("--registry", type=Path, help="the register of research shared by every engine; needed for everything but --declare-only")
        command.add_argument("--new-registry", action="store_true", help="begin a register that does not exist yet; it knows nothing before today")
    trial.add_argument("--risk-percent", type=_positive, help="part of the account at risk on each trade; hourly bars and rules with a stop")
    evaluation.add_argument("--market", action="append", nargs=2, required=True, metavar=("SYMBOL", "FIRST_MONTH"), help="once for each market")
    evaluation.add_argument("--risk-percent", type=_positive, required=True, help="part of the account at risk on each trade")
    evaluation.add_argument("--evaluation-rules", type=Path, required=True)
    evaluation.add_argument("--days", type=int, required=True, help="trading days an account gets")
    evaluation.add_argument("--every", type=int, required=True, help="tries only each n-th first day")
    for command, windows in ((trial, ("first-window", "second-window")), (evaluation, ("window",))):
        command.add_argument("--binance-root", type=Path, required=True)
        command.add_argument("--last", type=lambda text: date.fromisoformat(f"{text}-01"), required=True, help="last stored month")
        for name in windows:
            command.add_argument(f"--{name}", nargs=2, required=True, metavar=("FROM", "TO"),
                                 type=lambda text: datetime.combine(date.fromisoformat(text), datetime.min.time(), UTC))
        for name in ("fee-percent", "half-spread-percent", "slippage-percent"):
            command.add_argument(f"--{name}", required=True)
    trial.add_argument("--alpha", type=float, required=True)
    trial.add_argument("--minimum-trades", type=int, required=True)
    trial.add_argument("--cost-stress", type=Decimal, required=True)
    trial.add_argument("--seed", type=int, default=1)
    trial.add_argument("--draws", type=int, default=9_999)
    trial.add_argument("--declare-only", action="store_true", help="print the identity of the trial and stop: nothing is tested")
    trial.add_argument("--report", type=Path, help="write the full report here as JSON")
    calibration = commands.add_parser("calibrate")
    calibration.add_argument("--markets", type=int, default=40)
    calibration.add_argument("--edges", default="0,0.1,0.2")
    calibration.add_argument("--variants", type=int, default=80)
    ladder = commands.add_parser("benchmark")
    ladder.add_argument("--sizes", default="1000,10000,100000")
    ladder.add_argument("--instruments", type=int, default=1)
    for command in (calibration, ladder):
        command.add_argument("--bars", type=int, default=3_700)
    for command in (run, evaluation, calibration, ladder):
        command.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)
    if args.command == "run":
        needed, other = (("series",), ("symbol", "first", "last")) if args.binance_root is None else (("symbol", "first", "last"), ("series", "funding"))
        if any(getattr(args, name) is None for name in needed) or any(getattr(args, name) is not None for name in other):
            parser.error("--research-root goes with --series, --binance-root with --symbol, --first and --last and without --funding")
    return args


def _positive(text: str) -> Decimal:
    value = Decimal(text) if text.replace(".", "", 1).isdigit() else Decimal(0)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be a positive number")
    return value


def _markets(args: argparse.Namespace, timeframe: str) -> tuple[list[TrialMarketV1], CostAssumptionsV1]:
    if len({market[0] for market in args.market}) != len(args.market) or not {market[0] for market in args.market} <= set(SYMBOLS_V1):
        raise SystemExit(f"Name each market once, with a symbol of {', '.join(SYMBOLS_V1)}.")
    costs = parse_costs_v1({"fee_percent": args.fee_percent, "half_spread_percent": args.half_spread_percent,
                            "slippage_percent": args.slippage_percent, "long_carry_percent_per_year": "0", "short_carry_percent_per_year": "0"})
    markets = []
    for symbol, month, *_ in args.market:
        history = market_history_v1(args.binance_root, symbol, date.fromisoformat(f"{month}-01"), args.last, timeframe=timeframe)
        markets.append(TrialMarketV1(_binance_name(symbol), history.bars, history.funding))
    return markets, costs


def _evaluated(task: tuple[int, Decimal, list[TrialMarketV1], CostAssumptionsV1, list[PropFirmRulebookV1], tuple[datetime, datetime], int, int]) -> list[dict[str, Any]]:
    number, risk, markets, costs, rulebooks, window, days, every = task
    return evaluate_fixed_rule_v1(risk_sized_rules_v1(len(markets), risk)[number], markets, costs, rulebooks, window=window, days=days, every=every)


def evaluate(args: argparse.Namespace) -> int:
    try:
        asked = json.loads(args.evaluation_rules.read_text(encoding="utf-8"))
        rulebooks = [parse_rulebook_v1(item["rules"], item["source"], reader="command line", today=datetime.now(UTC).date()) for item in asked]
        markets, costs = _markets(args, "1h")
        tasks = [(number, args.risk_percent, markets, costs, rulebooks, tuple(args.window), args.days, args.every)
                 for number in range(len(risk_sized_rules_v1(len(markets), args.risk_percent)))]
        with ProcessPoolExecutor(max_workers=args.workers, mp_context=get_context("spawn")) as pool:
            rows = [row for found in pool.map(_evaluated, tasks) for row in found]
    except (PropFirmTestRefused, RuleStrategyRefused) as refused:
        raise SystemExit(" ".join(reason.message for reason in refused.reasons)) from refused
    except (KeyError, TypeError, ValueError, OSError, BinanceHistoryError, FundingSeriesError, PropFirmSimulationRefused, RuleStrategyEngineError) as error:
        raise SystemExit(f"This cannot be calculated: {error}") from error
    print(json.dumps({"authority": "RESEARCH_ONLY", "is_evidence_for_a_rule": False, "risk_percent": str(args.risk_percent), "costs": costs.payload(),
                      "window": [at.isoformat() for at in args.window], "every": args.every, "results": rows}, indent=1))
    return 0


def fixed_rules(args: argparse.Namespace) -> int:
    ledgers = {symbol: ledger for symbol, _, ledger in args.market}
    try:
        markets, costs = _markets(args, "1d" if args.risk_percent is None else "1h")
        rules = published_trend_rules_v1() if args.risk_percent is None else risk_sized_rules_v1(len(markets), args.risk_percent)
        declared = declare_trial_v1(rules, markets, synthetic=False, costs=costs,
                                    gates=TrialGatesV1(args.alpha, args.minimum_trades, args.cost_stress), first=tuple(args.first_window),
                                    second=tuple(args.second_window), seed=args.seed, draws=args.draws)
        if args.declare_only:
            print(json.dumps({"trial_hash": declared.trial_hash, **declared.payload()}, indent=1))
            return 0
        registry = _registry(args.registry, args.new_registry)
        report = run_trial_v1(declared, markets, {_binance_name(symbol): _ledger(Path(path), args.new_ledger, registry, TRIAL_KIND) for symbol, path in ledgers.items()},
                              now=datetime.now(UTC))
    except RuleStrategyRefused as refused:
        raise SystemExit(" ".join(reason.message for reason in refused.reasons)) from refused
    except (AlphaDiscoveryError, BinanceHistoryError, FundingSeriesError, RuleStrategyEngineError) as error:
        raise SystemExit(f"The trial cannot start: {error}") from error
    if args.report:
        args.report.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))
    return 0


def _binance_name(symbol: str) -> str:
    return f"{symbol} perpetual, Binance"


def main(argv: list[str] | None = None) -> int:
    args = _arguments(argv)
    if args.command == "markets":
        for item in list_research_window_series_v1(args.research_root):
            print(item.manifest_hash, item.label, sep="  ")
        return 0
    if args.command == "calibrate":
        print(json.dumps(calibrate(args.markets, [float(e) for e in args.edges.split(",")], args.bars, args.variants, args.workers), indent=1))
        return 0
    if args.command == "benchmark":
        print(json.dumps(benchmark([int(s) for s in args.sizes.split(",")], args.bars, args.workers, args.instruments), indent=1))
        return 0
    if args.command == "trial":
        return fixed_rules(args)
    if args.command == "evaluate":
        return evaluate(args)
    if args.binance_root is None:
        bars, market, incomplete = read_bars(args.research_root, args.series, args.timeframe)
        funding = None if args.funding is None else read_funding(args.funding)
        if funding is not None:
            # Funding is paid on perpetual contracts, which are liquidated at their mark price; catalogued candles carry none.
            raise SystemExit("A funding file needs the mark price of the same contract (mark_price_required_with_funding). "
                             "Catalogued candles carry none; use --binance-root, whose files bring both.")
    else:
        try:
            history = market_history_v1(args.binance_root, args.symbol, args.first, args.last, timeframe=args.timeframe)
        except (BinanceHistoryError, FundingSeriesError, RuleStrategyEngineError) as error:
            raise SystemExit(f"The stored prices cannot be used: {error}") from error
        bars, market, incomplete, funding = history.bars, _binance_name(args.symbol), history.incomplete_bars, history.funding
        print(json.dumps({"files_hash": history.files_hash, "missing_hours": history.missing_hours, "odd_funding_intervals": history.odd_intervals}), file=sys.stderr)
    try:
        costs = parse_costs_v1({
            "fee_percent": args.fee_percent, "half_spread_percent": args.half_spread_percent, "slippage_percent": args.slippage_percent,
            "long_carry_percent_per_year": args.long_carry, "short_carry_percent_per_year": args.short_carry})
    except RuleStrategyRefused as refused:
        raise SystemExit(" ".join(reason.message for reason in refused.reasons)) from refused
    gates = GatesV1(args.alpha, args.minimum_trades, args.maximum_overfit, args.minimum_neighbours, args.cost_stress)
    declared = campaign(bars, library_v1(), market=market, synthetic=False, costs=costs, gates=gates,
                        validation_percent=args.validation_percent, variants=args.variants, seed=args.seed, draws=args.draws, incomplete_bars=incomplete,
                        funding=funding)
    if args.declare_only:
        out = {"market": market, "campaign_hash": declared.campaign_hash, "bars": bars.size, "hypotheses": len(declared.hypotheses),
               "search": [bars.open_at[declared.search_start].isoformat(), bars.close_at[declared.search_stop - 1].isoformat()],
               "validation": [bars.open_at[declared.validation_start].isoformat(), bars.close_at[declared.validation_stop - 1].isoformat()]}
        print(json.dumps(out, indent=1))
        return 0
    try:
        report = run_campaign_v1(bars, declared, _ledger(args.ledger, args.new_ledger, _registry(args.registry, args.new_registry), CAMPAIGN_KIND), now=datetime.now(UTC),
                                 workers=args.workers, funding=funding)
    except (FundingSeriesError, RuleStrategyEngineError) as error:
        raise SystemExit(f"The campaign cannot start: {error}") from error
    assert report is not None
    if args.report:
        args.report.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({**{key: report[key] for key in ("market", "data", "authority", "bars", "incomplete_bars", "search", "validation", "candidates", "content_hash")},
                      "best": report["results"][:5]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
