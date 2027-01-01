"""One view of every research result the owner holds (A-2).

``RESEARCH_ONLY``. This module reads reports; it calculates no new verdict and changes none. The reports stay in the evidence
vault of ``research_evidence_v1`` (checked bytes, named by their hash), which is what makes them survive a restart. The live
reports of the automatic search and of the forward tracking and the searches recorded in the database are read beside them.

Every report kind has one adapter that turns it into the same shape. A value that a report does not hold is ``None`` and is
named in ``missing``; nothing is derived except what is said to be derived here: months and a yearly return are calculated
from a curve that the report holds. Classes are labels about the evidence, never a promotion: no report can give
``INDEPENDENTLY_VALIDATED``.
"""

from __future__ import annotations

import io
import json
import math
import tempfile
import zipfile
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path, PurePosixPath
from typing import Any, Final

from .research_evidence_v1 import (
    BUNDLE_SCHEMA_V1,
    REPORTS_V1,
    EvidenceError,
    bundles_v1,
    collect_v1,
    import_bundle_v1,
    report_kind_v1,
)

VAULT_VARIABLE_V1: Final = "TRADE_PLATFORM_EVIDENCE_VAULT"
#: Largest upload that the terminal takes, and the largest sum of files inside one archive.
MAX_UPLOAD_V1: Final = 64_000_000
MAX_UNPACKED_V1: Final = 512_000_000
MAX_ARCHIVE_FILES_V1: Final = 2_000
_CURVE_POINTS: Final = 600

CLASSES_V1: Final = ("EXPLORATORY", "REJECTED", "UNCALIBRATED", "SYNTHETIC", "HISTORICAL_REAL", "FORWARD_TRACKED",
                     "INDEPENDENTLY_VALIDATED", "MISSING_EVIDENCE")
KIND_TITLES_V1: Final[Mapping[str, str]] = {
    "alpha-discovery-v1": "Alpha discovery campaign",
    "fixed-rule-trial-v1": "Fixed-rule trial",
    "auto-search-v1": "Automatic search",
    "forward-tracking-v1": "Forward tracking",
    "auto-follow-v1": "Followed strategies of the automatic search",
    "investment-trial-report-v1": "Investment trial",
    "auto-search-calibration-result-v1": "Calibration of the automatic search",
    "historical-backtest-v1": "Historical backtest",
    "research-campaign-report-v1": "Research campaign",
}

CAMPAIGN_LIMITS_V1: Final = (
    "These figures are a quick look of the fast engine at many settings. The best of so many is high by chance alone; no setting is validated.",
    "Invented prices only. They say something about the software and nothing about any market.",
)
RECORDED_CAMPAIGN_LIMITS_V1: Final = (
    CAMPAIGN_LIMITS_V1[0],
    "Recorded prices of a period that research has used before. The result is exploratory and cannot confirm anything.",
)

#: Limits of every simulation of leveraged perpetual contracts here (A-7). They apply to every result that holds positions.
FUTURES_LIMITS_V1: Final = (
    "No verified maintenance margin schedule of the exchange is held. A result is only true while the lowest margin ratio it reports stays above the real requirement.",
    "A stop or target inside a candle may be filled better here than on a real market.",
    "Open positions are not valued at the mark price in every place; the value between trades can differ from the real one.",
    "How Binance liquidates a position has not been confirmed from a primary source.",
)
#: What the comparison of a backtest is, so that it is not read as buying the coin.
HOLDING_NOTE_V1: Final = (
    "Buy and hold here is a long perpetual position that pays funding and can be liquidated. It is not the same as buying the coin.")
#: Limits of the automatic search that its calibration found (A-11).
SEARCH_LIMITS_V1: Final = (
    "Its calibration failed for markets whose volatility shifts: false findings there were 9.5 percent, above the accepted limit.",
    "The search in use runs 60 rounds; the calibration ran 8.",
    "The screening step is not calibrated.",
    "It finds weak autocorrelation poorly.",
    "Its confirmation is exploratory. No strategy of this search is a validated candidate.",
)


class ResultsError(ValueError):
    """``code`` is one word."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code, self.detail = code, detail


# -- values ------------------------------------------------------------------------------------------------------------


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        return None
    return number if math.isfinite(number) else None


def _whole(value: Any) -> int | None:
    number = _number(value)
    return None if number is None else int(number)


def _of(value: float | None, whole: float) -> float | None:
    return None if value is None else value / whole


def _day(value: Any) -> str | None:
    return value[:10] if isinstance(value, str) and len(value) >= 10 else None


def _yearly(net: float | None, first: str | None, last: str | None) -> float | None:
    """A yearly rate from a total return and the days it covers. Nothing for less than a year: it would be a forecast."""
    if net is None or first is None or last is None or net <= -1:
        return None
    days = (date.fromisoformat(last) - date.fromisoformat(first)).days
    return None if days < 365 else (1 + net) ** (365 / days) - 1


def _months(curve: Sequence[Sequence[Any]], start: float) -> list[list[Any]]:
    """The return of each month, from values by day. ``start`` is the value before the first day."""
    ends: dict[str, float] = {}
    for day, value, *_ in curve:
        number = _number(value)
        if number is not None:
            ends[str(day)[:7]] = number
    out, before = [], start
    for month, value in ends.items():
        out.append([month, value / before - 1 if before else None])
        before = value
    return out


def _thin(points: list[list[Any]]) -> list[list[Any]]:
    step = max(1, -(-len(points) // _CURVE_POINTS))
    return points if step == 1 else [*points[:-1:step], points[-1]]


def _metrics(**given: Any) -> dict[str, Any]:
    names = ("net_return", "yearly_return", "max_drawdown", "sharpe", "sortino", "calmar", "win_rate", "trades", "trading_cost", "funding",
             "liquidations", "lowest_margin_ratio", "with_higher_costs", "p_value")
    out = dict.fromkeys(names)
    for name, value in given.items():
        out[name] = _whole(value) if name in ("trades", "liquidations") else _number(value)
    return out


def _strategy(key: str, name: str, **given: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"key": key, "name": name, "explanation": None, "asset": None, "timeframe": None, "from": None, "to": None,
                           "parameters": None, "verdict": None, "reasons": [], "metrics": _metrics(), "benchmarks": [], "curve": [],
                           "monthly": [], "trades": None, "markets": [], "yearly_is_calculated": False}
    out.update(given)
    metrics = out["metrics"]
    if metrics["yearly_return"] is None:
        metrics["yearly_return"] = _yearly(metrics["net_return"], out["from"], out["to"])
        out["yearly_is_calculated"] = metrics["yearly_return"] is not None
    return out


# -- one adapter for each kind -----------------------------------------------------------------------------------------


def _market_names(items: Sequence[Any]) -> str | None:
    names = [str(item[0] if isinstance(item, (list, tuple)) else item) for item in items]
    return ", ".join(names) or None


def _discovery(report: Mapping[str, Any]) -> dict[str, Any]:
    search, declaration = report.get("search", {}), report.get("declaration", {})
    asset, timeframe = report.get("market"), declaration.get("timeframe")
    strategies = []
    for item in report.get("results", []):
        validation = item.get("validation") or {}
        strategies.append(_strategy(
            str(item.get("hypothesis")), str(item.get("hypothesis")), explanation=item.get("reason_to_expect_it"), asset=asset, timeframe=timeframe,
            parameters=item.get("parameters"), verdict=item.get("verdict"), reasons=list(item.get("reasons", [])),
            **{"from": _day(search.get("from")), "to": _day(search.get("to"))},
            metrics=_metrics(net_return=item.get("net_return"), max_drawdown=item.get("max_drawdown"), sharpe=item.get("sharpe"), trades=item.get("trades"),
                             trading_cost=item.get("trading_cost"), win_rate=validation.get("win_rate"), p_value=item.get("p_search"))))
    return {"costs": declaration.get("costs"), "period": [_day(search.get("from")), _day(search.get("to"))], "strategies": strategies,
            "limitations": list(FUTURES_LIMITS_V1),
            "details": {"search": search, "validation": report.get("validation"), "candidates": report.get("candidates")}}


def _fixed_rule(report: Mapping[str, Any]) -> dict[str, Any]:
    first, declaration = report.get("first", {}), report.get("declaration", {})
    period = [_day(first.get("from")), _day(first.get("to"))]
    holding = first.get("buy_and_hold") or []
    benchmarks = [{"name": "Buy and hold", "market": item.get("market"), "net_return": _number(item.get("net_return")),
                   "max_drawdown": _number(item.get("max_drawdown"))} for item in holding if isinstance(item, Mapping)]
    strategies = []
    for item in report.get("results", []):
        markets = [{"asset": one.get("market"), **_metrics(net_return=one.get("net_return"), max_drawdown=one.get("max_drawdown"), sharpe=one.get("sharpe"),
                                                         trades=one.get("trades"), trading_cost=one.get("trading_cost"), funding=one.get("funding"))}
                   for one in item.get("markets", [])]
        falls = [one["max_drawdown"] for one in markets if one["max_drawdown"] is not None]
        strategies.append(_strategy(
            str(item.get("rule")), str(item.get("rule")), explanation=item.get("source"), asset=_market_names([one["asset"] for one in markets]),
            timeframe=declaration.get("timeframe"), verdict=item.get("verdict"), reasons=list(item.get("reasons", [])), markets=markets,
            benchmarks=benchmarks, **{"from": period[0], "to": period[1]},
            metrics={**_metrics(net_return=item.get("net_return"), with_higher_costs=item.get("net_return_with_higher_costs"), trades=item.get("trades"),
                                p_value=item.get("p_value")),
                     # A deepest fall of several markets together is not in the report; the worst single market is shown with the markets.
                     "max_drawdown": falls[0] if len(markets) == 1 and falls else None}))
    return {"costs": declaration.get("costs"), "period": period, "strategies": strategies, "limitations": list(FUTURES_LIMITS_V1),
            "details": {"first": first, "second": report.get("second"), "candidates": report.get("candidates")}}


def _auto_search(report: Mapping[str, Any]) -> dict[str, Any]:
    plan = report.get("plan", {})
    window = plan.get("window") or [None, None]
    period = [_day(window[0]), _day(window[1])]
    markets_named = _market_names(plan.get("markets", []))
    strategies = []
    for row in report.get("board", []):
        result = row.get("result") or {}
        markets = [{"asset": one.get("market"), **_metrics(net_return=one.get("net_return"), trades=one.get("trades"))} for one in result.get("markets", [])]
        wins = [_whole(one.get("wins")) for one in result.get("markets", [])]
        trades = sum(one["trades"] or 0 for one in markets)
        known = result and all(value is not None for value in wins) and trades > 0
        strategies.append(_strategy(
            str(row.get("strategy_hash"))[:16], str(row.get("strategy_hash"))[:8], explanation=row.get("reason_to_expect_it"), asset=markets_named,
            timeframe="1h", parameters={"rules": row.get("rules"), "exits": row.get("exits")}, markets=markets, verdict="NOT_VALIDATED",
            reasons=[], **{"from": period[0], "to": period[1]},
            metrics=_metrics(net_return=result.get("net_return"), with_higher_costs=result.get("with_higher_costs"), max_drawdown=result.get("max_drawdown"),
                             trades=result.get("trades"), p_value=row.get("chance_of_luck"),
                             win_rate=sum(value or 0 for value in wins) / trades if known else None)))
    return {"costs": plan.get("costs"), "period": period, "strategies": strategies, "limitations": [*SEARCH_LIMITS_V1, *FUTURES_LIMITS_V1],
            "details": {"screening": report.get("screening"), "confirmation": report.get("confirmation"),
                        "confirmation_standing": report.get("confirmation_standing"), "complete": report.get("complete")}}


def _forward(report: Mapping[str, Any]) -> dict[str, Any]:
    together = report.get("together") or {}
    curve = [[_day(point.get("day")), 1 + (_number(point.get("rule")) or 0), 1 + (_number(point.get("holding")) or 0)]
             for point in report.get("curve", []) if isinstance(point, Mapping) and _number(point.get("rule")) is not None]
    markets = [{"asset": one.get("symbol"), "position": one.get("position"),
                **_metrics(net_return=one.get("net_return"), max_drawdown=one.get("max_drawdown"), trades=one.get("closed_trades"))}
               for one in report.get("markets", [])]
    period = [curve[0][0] if curve else None, _day(report.get("through"))]
    holding = _number(together.get("holding"))
    strategies = [_strategy(
        "tracked-rule", "Tracked momentum rule", asset=_market_names([one["asset"] for one in markets]), timeframe="1h", markets=markets,
        verdict=str(report.get("state")), curve=_thin(curve), monthly=_months(curve, 1.0), **{"from": period[0], "to": period[1]},
        benchmarks=[] if holding is None else [{"name": "Buy and hold", "market": None, "net_return": holding, "max_drawdown": None}],
        metrics=_metrics(net_return=together.get("net_return"), with_higher_costs=together.get("with_double_costs"), max_drawdown=together.get("max_drawdown")))]
    return {"costs": None, "period": period, "strategies": strategies if markets else [], "limitations": list(FUTURES_LIMITS_V1),
            "details": {"state": report.get("state"), "through": report.get("through"), "settled": report.get("settled"), "judgement": report.get("judgement")}}


def _followed(report: Mapping[str, Any]) -> dict[str, Any]:
    strategies = []
    for row in report.get("followed", []):
        curve = [[_day(point.get("at")), 1 + (_number(point.get("own")) or 0), 1 + (_number(point.get("holding")) or 0)]
                 for point in row.get("curve", []) if _number(point.get("own")) is not None]
        markets = [{"asset": one.get("market"), "position": one.get("position"), **_metrics(net_return=one.get("net_return"), trades=one.get("trades"))}
                   for one in row.get("markets", [])]
        holding = _number(row.get("holding"))
        strategies.append(_strategy(
            str(row.get("strategy_hash"))[:16], str(row.get("strategy_hash"))[:8], explanation=row.get("reason_to_expect_it"),
            asset=_market_names([one["asset"] for one in markets]), timeframe="1h", parameters={"rules": row.get("rules"), "exits": row.get("exits")},
            markets=markets, verdict=row.get("state"), reasons=list(row.get("reasons", [])), curve=_thin(curve), monthly=_months(curve, 1.0),
            benchmarks=[] if holding is None else [{"name": "Buy and hold", "market": None, "net_return": holding, "max_drawdown": None}],
            **{"from": _day(row.get("starts_on")), "to": _day(row.get("through"))},
            metrics=_metrics(net_return=row.get("net_return"), with_higher_costs=row.get("with_higher_costs"), max_drawdown=row.get("max_drawdown"),
                             p_value=row.get("p_value"))))
    return {"costs": None, "period": [_day(report.get("first_day")), _day(report.get("through"))], "strategies": strategies,
            "limitations": [*SEARCH_LIMITS_V1, *FUTURES_LIMITS_V1], "details": {"places": report.get("places"), "money": report.get("money")}}


def _fall(value: Any) -> float | None:
    """An investment account names its deepest fall with its days; older reports may hold the number alone."""
    return _number(value.get("part") if isinstance(value, Mapping) else value)


def _investment(report: Mapping[str, Any]) -> dict[str, Any]:
    period = [_day(report.get("from")), _day(report.get("to"))]
    names = {"strategy": "The strategy", "eligible_equal": "Every company that could take part, in equal parts",
             "all_equal": "Every company, in equal parts", "fund": "The fund"}
    main_name = report.get("main_scenario")
    scenarios = report.get("scenarios", [])
    main = next((one for one in scenarios if one.get("name") == main_name), scenarios[0] if scenarios else None)
    strategies, costs = [], None
    if main is not None:
        accounts, costs = main.get("accounts", {}), main.get("costs")
        own = accounts.get("strategy", {})
        start = _number(own.get("start_value"))
        curve = [[day, _number(value)] for day, value in own.get("values", [])]
        others = {key: dict(accounts.get(key, {}).get("values", [])) for key in ("eligible_equal", "all_equal", "fund")}
        if start:
            curve = [[day, value / start, *(_of(_number(other.get(day)), start) for other in others.values())] for day, value in curve if value is not None]
        benchmarks = [{"name": names[key], "market": None, "net_return": _number(accounts.get(key, {}).get("net_return")),
                       "max_drawdown": _fall(accounts.get(key, {}).get("deepest_fall")), "sharpe": _number(accounts.get(key, {}).get("sharpe"))}
                      for key in ("eligible_equal", "all_equal", "fund") if key in accounts]
        companies = [name for name, _ in (report.get("contributions") or {}).get("companies", [])]
        strategies.append(_strategy(
            "investment", "Investment strategy", explanation=(report.get("declaration") or {}).get("reason_to_expect_it"),
            asset=_market_names(companies), timeframe="1d", parameters=(report.get("declaration") or {}).get("strategy"),
            verdict=report.get("verdict"), reasons=list(report.get("reasons", [])), curve=_thin(curve), monthly=list(own.get("months", [])),
            benchmarks=benchmarks, **{"from": period[0], "to": period[1]},
            metrics=_metrics(net_return=own.get("net_return"), yearly_return=own.get("yearly_return"), max_drawdown=_fall(own.get("deepest_fall")),
                             sharpe=own.get("sharpe"), sortino=own.get("sortino"), calmar=own.get("calmar"), trading_cost=own.get("trading_cost"),
                             p_value=(report.get("luck") or {}).get("chance"))))
    decisions = [{"decided_at": one.get("decided_at"), "filled_at": one.get("filled_at"), "held": one.get("held"), "bought": one.get("bought"),
                  "sold": one.get("sold")} for one in report.get("decisions", [])]
    return {"costs": costs, "period": period, "strategies": strategies, "limitations": [str(one) for one in report.get("limitations", [])],
            "details": {"kind": report.get("kind"), "luck": report.get("luck"), "scenarios": [
                {"name": one.get("name"), "costs": one.get("costs"), "net_return": (one.get("accounts", {}).get("strategy") or {}).get("net_return")}
                for one in scenarios], "contributions": report.get("contributions"), "decisions": decisions,
                "disappeared": report.get("disappeared"), "evidence": report.get("evidence"), "fund": report.get("fund")}}


def _calibration(report: Mapping[str, Any]) -> dict[str, Any]:
    kinds: dict[tuple[str, str], list[int]] = {}
    for row in report.get("rows", []):
        found = kinds.setdefault((str(row.get("stage")), str(row.get("kind"))), [0, 0])
        chance = _number(row.get("judged_p"))
        found[1] += 1
        found[0] += chance is not None and chance <= 0.05
    table = [{"stage": stage, "market": kind, "found": hits, "of": total} for (stage, kind), (hits, total) in sorted(kinds.items())]
    return {"costs": None, "period": [None, None], "strategies": [], "limitations": list(SEARCH_LIMITS_V1),
            "details": {"rows": len(report.get("rows", [])), "counts": table, "protocol_hash": report.get("protocol_hash")}}


def _backtest(report: Mapping[str, Any]) -> dict[str, Any]:
    declaration, strategy = report.get("declaration", {}), report.get("strategy", {})
    period = [_day(declaration.get("start")), _day(declaration.get("end"))]
    capital = _number(report.get("capital_per_market")) or 1.0

    def one(key: str, asset: str, source: Mapping[str, Any]) -> dict[str, Any]:
        measures, holding = source.get("measures") or {}, source.get("holding") or {}
        base = _number(source.get("capital")) or capital
        pairs = ((day, _number(value), _number(held)) for day, value, held in source.get("curve", []))
        curve = [[day, value / base, held / base] for day, value, held in pairs if value is not None and held is not None]
        return _strategy(
            key, str(strategy.get("name")), explanation=strategy.get("explanation"), asset=asset, timeframe=declaration.get("timeframe"),
            parameters=strategy.get("document"), verdict="REPLAY_ONLY", curve=_thin(curve), monthly=_months(curve, 1.0), trades=source.get("trades"),
            # The last close is midnight after the last day; the curve names the day itself.
            **{"from": _day(source.get("from")) or period[0], "to": str(curve[-1][0]) if curve else period[1]},
            benchmarks=[] if not holding else [{"name": "Buy and hold", "market": asset, "net_return": _number(holding.get("net_return")),
                                                "max_drawdown": _number(holding.get("max_drawdown")), "sharpe": _number(holding.get("sharpe"))}],
            metrics=_metrics(net_return=measures.get("net_return"), yearly_return=measures.get("yearly_return"), max_drawdown=measures.get("max_drawdown"),
                             sharpe=measures.get("sharpe"), sortino=measures.get("sortino"), calmar=measures.get("calmar"), win_rate=measures.get("win_rate"),
                             trades=measures.get("trades"), trading_cost=measures.get("trading_cost"), funding=measures.get("carry"),
                             liquidations=None if "liquidated" not in source else int(source["liquidated"]),
                             lowest_margin_ratio=source.get("lowest_margin_ratio")))

    markets = report.get("markets", [])
    strategies = [one(str(item.get("symbol")), str(item.get("symbol")), item) for item in markets]
    if report.get("together") and len(markets) > 1:
        # The combined account is only as safe as its weakest part, so the conditions of the parts are carried over.
        ratios = [value for value in (_number(item.get("lowest_margin_ratio")) for item in markets) if value is not None]
        together = {**report["together"], "capital": str(capital * len(markets)), "lowest_margin_ratio": min(ratios, default=None),
                    "liquidated": sum(bool(item.get("liquidated")) for item in markets)}
        strategies.insert(0, one("together", ", ".join(str(item.get("symbol")) for item in markets), together))
    quality = [{"asset": item.get("symbol"), **{name: item.get(name) for name in (
        "candles", "incomplete_candles", "missing_hours", "funding_payments_read", "files_hash", "liquidation_basis", "liquidated", "liquidated_at", "holding_liquidated",
        "lowest_margin_ratio", "ambiguous_bars", "ambiguous_liquidations")}} for item in markets]
    return {"costs": declaration.get("costs"), "period": period, "strategies": strategies, "limitations": [*FUTURES_LIMITS_V1, HOLDING_NOTE_V1],
            "details": {"data_quality": quality, "capital": declaration.get("capital"), "maintenance": declaration.get("maintenance"),
                        "engine": declaration.get("engine"), "source": declaration.get("source")}}


def _campaign(report: Mapping[str, Any]) -> dict[str, Any]:
    """The best settings of a large campaign. They are quick looks of the fast engine: none has a verdict but that."""
    def one(row: Mapping[str, Any]) -> dict[str, Any]:
        trades = _number(row.get("trades"))
        return _strategy(
            str(row.get("setting_id")), str(row.get("strategy")), asset=row.get("market"), timeframe=row.get("timeframe"),
            parameters=row.get("parameters"), verdict="SCREENED_ONLY",
            metrics=_metrics(net_return=row.get("net_return"), max_drawdown=row.get("max_drawdown"), sharpe=row.get("sharpe"),
                             win_rate=None if not trades else (_number(row.get("wins")) or 0.0) / trades, trades=row.get("trades"),
                             trading_cost=row.get("trading_cost"), funding=row.get("carry")))

    return {"costs": report.get("costs"), "period": [None, None], "strategies": [one(row) for row in report.get("best_net_return", [])],
            "limitations": list(CAMPAIGN_LIMITS_V1) if report.get("synthetic") is True else [*RECORDED_CAMPAIGN_LIMITS_V1, *FUTURES_LIMITS_V1],
            "details": {"counts": report.get("counts"), "rejections": report.get("rejections"), "exact_checks": report.get("exact_checks"),
                        "evidence": report.get("evidence"), "datasets": report.get("datasets")}}


_ADAPTERS: Final[Mapping[str, Callable[[Mapping[str, Any]], dict[str, Any]]]] = {
    "alpha-discovery-v1": _discovery, "fixed-rule-trial-v1": _fixed_rule, "auto-search-v1": _auto_search, "forward-tracking-v1": _forward,
    "auto-follow-v1": _followed, "investment-trial-report-v1": _investment, "auto-search-calibration-result-v1": _calibration,
    "historical-backtest-v1": _backtest, "research-campaign-report-v1": _campaign,
}


def _synthetic(report: Mapping[str, Any]) -> bool:
    declaration = report.get("declaration")
    return (report.get("data") == "SYNTHETIC" or report.get("synthetic") is True
            or (isinstance(declaration, Mapping) and declaration.get("synthetic") is True)
            or (isinstance(report.get("plan"), Mapping) and report["plan"].get("synthetic") is True))


def _classes(kind: str, report: Mapping[str, Any], shown: Mapping[str, Any], synthetic: bool) -> list[str]:
    verdicts = [str(item.get("verdict")) for item in shown["strategies"]]
    found = []
    if synthetic:
        found.append("SYNTHETIC")
    elif kind != "auto-search-calibration-result-v1":
        found.append("HISTORICAL_REAL")
    if kind in ("forward-tracking-v1", "auto-follow-v1"):
        found.append("FORWARD_TRACKED")
    else:
        found.append("EXPLORATORY")
    if kind in ("auto-search-v1", "auto-follow-v1", "auto-search-calibration-result-v1", "research-campaign-report-v1"):
        found.append("UNCALIBRATED")
    if verdicts and all(value in ("REJECTED", "NOT_SHOWN") for value in verdicts):
        found.append("REJECTED")
    if not shown["strategies"] and kind != "auto-search-calibration-result-v1":
        found.append("MISSING_EVIDENCE")
    return found


def _missing(shown: Mapping[str, Any]) -> list[str]:
    strategies = shown["strategies"]
    if not strategies:
        return ["strategies"]
    out = [name for name in ("curve", "monthly", "benchmarks") if not any(item[name] for item in strategies)]
    if all(item["trades"] is None for item in strategies):
        out.append("individual_trades")
    out += [name for name in ("sharpe", "win_rate", "trading_cost", "funding", "liquidations", "max_drawdown")
            if all(item["metrics"][name] is None for item in strategies)]
    return out


def view_v1(report: Mapping[str, Any], *, result_id: str, provenance: str) -> dict[str, Any]:
    """The common shape of one checked report. A report that its adapter cannot read is refused, never shown in part."""
    kind = str(report.get("schema"))
    adapter = _ADAPTERS.get(kind)
    if adapter is None:
        raise ResultsError("not_a_result")
    try:
        shown = adapter(report)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError, OverflowError):
        raise ResultsError("report_unreadable") from None
    synthetic = _synthetic(report) or provenance == "SYNTHETIC_TEST"
    experiment = next((str(report[key]) for key in ("campaign_hash", "trial_hash", "plan_hash", "trial", "declaration_hash", "experiment", "protocol_hash")
                       if isinstance(report.get(key), str)), None)
    return {"id": result_id, "kind": kind, "title": KIND_TITLES_V1[kind], "provenance": provenance, "authority": "RESEARCH_ONLY",
            "data": "SYNTHETIC" if synthetic else "RECORDED", "classes": _classes(kind, report, shown, synthetic), "experiment": experiment,
            "content_hash": report.get("content_hash"), "made_at": report.get("made_at"), "missing": _missing(shown), **shown}


def summary_v1(view: Mapping[str, Any]) -> dict[str, Any]:
    """What a list and a comparison need: no curves, trades or details."""
    return {**{key: view[key] for key in ("id", "kind", "title", "provenance", "data", "classes", "experiment", "made_at", "period")},
            "strategies": [{key: item[key] for key in ("key", "name", "asset", "timeframe", "from", "to", "verdict", "metrics", "yearly_is_calculated")}
                           for item in view["strategies"]]}


# -- the vault ---------------------------------------------------------------------------------------------------------


def keep_report_v1(vault: Path, report: Mapping[str, Any], *, now: datetime, label: str = "backtests") -> str:
    """Keep one checked report in the vault; its id is the hash of the stored bytes."""
    data = (json.dumps(report, sort_keys=True) + "\n").encode()
    with tempfile.TemporaryDirectory() as between:
        name = f"{sha256(data).hexdigest()}.json"
        (Path(between) / name).write_bytes(data)
        bundle = collect_v1(vault, {label: Path(between)}, now=now)
    if not bundle["items"]:
        raise ResultsError(bundle["left_out"][0]["reason"] if bundle["left_out"] else "report_unreadable")
    return str(bundle["items"][0]["sha256"])


class ResultsStoreV1:
    """The results of one vault and, where given, the live report folders and the searches recorded in the database."""

    def __init__(self, vault: Path, *, live: Mapping[str, Path] | None = None, recorded: Callable[[], Sequence[Mapping[str, Any]]] | None = None) -> None:
        self.vault, self.live, self.recorded = vault, dict(live or {}), recorded

    def _found(self) -> tuple[dict[str, tuple[dict[str, Any], str]], list[dict[str, str]]]:
        found: dict[str, tuple[dict[str, Any], str]] = {}
        problems: list[dict[str, str]] = []
        seen: set[str] = set()

        def add(data: bytes, provenance: str, name: str) -> None:
            try:
                _, report = report_kind_v1(data)
            except EvidenceError as error:
                problems.append({"name": name, "reason": error.code})
                return
            if report.get("schema") not in _ADAPTERS:
                return
            identity = str(report.get("content_hash") or sha256(data).hexdigest())
            if identity not in seen:
                seen.add(identity)
                found[sha256(data).hexdigest()] = (report, provenance)

        for name, path in self.live.items():
            if path.is_file():
                add(path.read_bytes(), "ORIGINAL", name)
        for bundle in reversed(bundles_v1(self.vault)) if (self.vault / "bundles").is_dir() else []:
            if bundle.get("damaged"):
                problems.append({"name": str(bundle["bundle_hash"])[:16], "reason": "bundle_damaged"})
                continue
            for item in bundle["items"]:
                if item["kind"] not in _ADAPTERS or item["sha256"] in found:
                    continue
                path = self.vault / "objects" / item["sha256"]
                data = path.read_bytes() if path.is_file() else b""
                if sha256(data).hexdigest() != item["sha256"]:
                    problems.append({"name": item["path"], "reason": "object_missing" if not data else "object_damaged"})
                    continue
                add(data, item["provenance"], item["path"])
        for report in self.recorded() if self.recorded else ():
            add((json.dumps(dict(report), sort_keys=True) + "\n").encode(), "ORIGINAL", "recorded search")
        return found, problems

    def listing(self) -> dict[str, Any]:
        found, problems = self._found()
        results = []
        for result_id, (report, provenance) in found.items():
            try:
                results.append(summary_v1(view_v1(report, result_id=result_id, provenance=provenance)))
            except ResultsError as error:
                problems.append({"name": result_id[:16], "reason": error.code})
        results.sort(key=lambda item: (str(item["made_at"] or item["period"][1] or ""), item["id"]), reverse=True)
        unavailable: dict[str, str] = {}
        for bundle in bundles_v1(self.vault) if (self.vault / "bundles").is_dir() else []:
            unavailable.update({one["name"]: one.get("note", "") for one in bundle.get("unavailable", [])})
        return {"authority": "RESEARCH_ONLY", "results": results, "problems": problems,
                "unavailable": [{"name": name, "note": note} for name, note in sorted(unavailable.items())]}

    def get(self, result_id: str) -> dict[str, Any]:
        found, _ = self._found()
        if result_id not in found:
            raise ResultsError("result_not_found")
        report, provenance = found[result_id]
        return view_v1(report, result_id=result_id, provenance=provenance)

    def import_upload(self, name: str, data: bytes, *, now: datetime) -> dict[str, Any]:
        """One report file, an exported evidence bundle, or a zip of report files. Only checked reports enter the vault."""
        if not data:
            raise ResultsError("file_is_empty")
        if len(data) > MAX_UPLOAD_V1:
            raise ResultsError("file_too_large")
        suffix = PurePosixPath(name.replace("\\", "/")).suffix.lower()
        if suffix in (".json", ".jsonl"):
            return self._keep_files([(PurePosixPath(name.replace("\\", "/")).name, data)], now=now)
        if suffix != ".zip" or not zipfile.is_zipfile(io.BytesIO(data)):
            raise ResultsError("file_type_not_supported", "Use a .json or .jsonl report, or a .zip of reports.")
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except (zipfile.BadZipFile, OSError):
            raise ResultsError("archive_damaged") from None
        with archive:
            members = [item for item in archive.infolist() if not item.is_dir()]
            if len(members) > MAX_ARCHIVE_FILES_V1 or sum(item.file_size for item in members) > MAX_UNPACKED_V1:
                raise ResultsError("archive_too_large")
            names = {item.filename for item in members}
            if "bundle.json" in names:
                try:
                    bundle = json.loads(archive.read("bundle.json"))
                except (zipfile.BadZipFile, RuntimeError, OSError):
                    raise ResultsError("archive_damaged") from None
                except ValueError:
                    raise ResultsError("not_a_bundle") from None
                if isinstance(bundle, dict) and bundle.get("schema") == BUNDLE_SCHEMA_V1:
                    with tempfile.TemporaryDirectory() as between:
                        source = Path(between) / "bundle.zip"
                        source.write_bytes(data)
                        try:
                            done = import_bundle_v1(self.vault, source)
                        except EvidenceError as error:
                            raise ResultsError(error.code) from None
                    return {"kept": done["objects_added"], "already": 0 if done["bundle_added"] else 1, "left_out": []}
            files = []
            for item in members:
                if PurePosixPath(item.filename).suffix.lower() in (".json", ".jsonl") and item.file_size <= MAX_UPLOAD_V1:
                    try:
                        files.append((item.filename, archive.read(item)))
                    except (zipfile.BadZipFile, RuntimeError, OSError):  # damaged or encrypted
                        raise ResultsError("archive_damaged") from None
            skipped = [{"name": item.filename, "reason": "not_a_report_file"} for item in members
                       if PurePosixPath(item.filename).suffix.lower() not in (".json", ".jsonl")]
        done = self._keep_files(files, now=now)
        done["left_out"] += skipped
        return done

    def _keep_files(self, files: Sequence[tuple[str, bytes]], *, now: datetime) -> dict[str, Any]:
        """Every file is named by the hash of its bytes, so names inside an upload can never point anywhere."""
        sound, left_out = [], []
        for name, data in files:
            try:
                kind, _report = report_kind_v1(data)
                if kind not in REPORTS_V1:
                    raise EvidenceError("unknown_kind")
            except EvidenceError as error:
                left_out.append({"name": name, "reason": error.code})
                continue
            sound.append((".jsonl" if kind == "auto-search-calibration-result-v1" else ".json", data))
        if not sound:
            raise ResultsError(left_out[0]["reason"] if len(left_out) == 1 else "no_supported_report")
        before = {item["sha256"] for bundle in bundles_v1(self.vault) for item in bundle.get("items", [])} if (self.vault / "bundles").is_dir() else set()
        with tempfile.TemporaryDirectory() as between:
            for suffix, data in sound:
                (Path(between) / f"{sha256(data).hexdigest()}{suffix}").write_bytes(data)
            bundle = collect_v1(self.vault, {"imports": Path(between)}, now=now.astimezone(UTC))
        kept = {item["sha256"] for item in bundle["items"]}
        left_out += [{"name": one["path"], "reason": one["reason"]} for one in bundle["left_out"]]
        return {"kept": len(kept - before), "already": len(kept & before), "left_out": left_out}


__all__ = ["CLASSES_V1", "FUTURES_LIMITS_V1", "MAX_UPLOAD_V1", "SEARCH_LIMITS_V1", "VAULT_VARIABLE_V1", "ResultsError", "ResultsStoreV1",
           "keep_report_v1", "summary_v1", "view_v1"]
