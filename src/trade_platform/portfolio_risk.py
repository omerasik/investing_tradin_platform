"""Portfolio-level deterministic risk metrics and generalized stress scenarios.

A limit is only evaluated on inputs that exist. A non-zero exposure with no shock in a scenario, no value for
a limited group, no loading for a limited factor, or no beta/duration under such a limit is a blocking reason,
never an implicit zero. "Not affected" must be stated: an explicit zero shock, loading, beta or duration.
The VaR/CVaR tail probability is part of the policy and is repeated in the decision; it has no default.
"""

from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal


@dataclass(frozen=True, slots=True)
class PortfolioExposure:
    instrument_id: str
    notional: Decimal
    asset_class: str
    sector: str
    country: str = ""
    currency: str = ""
    broker: str = ""
    exchange: str = ""
    correlation_cluster: str = ""
    beta: Decimal | None = None
    duration: Decimal | None = None
    factors: dict[str, Decimal] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class StressScenario:
    name: str
    shocks: dict[str, Decimal]


@dataclass(frozen=True, slots=True)
class StressResult:
    scenario: str
    loss: Decimal
    contributions: dict[str, Decimal]


class PortfolioRiskPolicyError(ValueError):
    """A portfolio policy with an unusable limit, or a historical limit without its minimum history."""


@dataclass(frozen=True, slots=True)
class PortfolioRiskPolicy:
    """Portfolio limits. ``None`` states that an optional limit is not set; an infinite limit is refused."""

    maximum_gross_notional: Decimal
    maximum_single_weight: Decimal
    maximum_scenario_loss: Decimal
    maximum_net_notional: Decimal | None = None
    maximum_var_loss: Decimal | None = None
    maximum_cvar_loss: Decimal | None = None
    maximum_group_notionals: dict[str, Decimal] = field(default_factory=dict)
    maximum_factor_notionals: dict[str, Decimal] = field(default_factory=dict)
    maximum_beta_notional: Decimal | None = None
    maximum_duration_notional: Decimal | None = None
    maximum_drawdown_loss: Decimal | None = None
    minimum_historical_observations: int | None = None
    return_history_window_observations: int | None = None
    maximum_return_history_age_seconds: int | None = None
    # Tail mass behind VaR/CVaR (0.05 = worst 5 % of periods). None = not stated: no VaR/CVaR is computed.
    tail_probability: Decimal | None = None

    def __post_init__(self) -> None:
        limits: dict[str, object] = {
            name: getattr(self, name) for name in ("maximum_gross_notional", "maximum_single_weight", "maximum_scenario_loss")
        }
        for name in (
            "maximum_net_notional", "maximum_var_loss", "maximum_cvar_loss", "maximum_beta_notional",
            "maximum_duration_notional", "maximum_drawdown_loss",
        ):
            if getattr(self, name) is not None:
                limits[name] = getattr(self, name)
        limits.update({f"maximum_group_notionals:{key}": value for key, value in self.maximum_group_notionals.items()})
        limits.update({f"maximum_factor_notionals:{key}": value for key, value in self.maximum_factor_notionals.items()})
        for name, value in limits.items():
            if value is None:
                raise PortfolioRiskPolicyError(f"portfolio_policy_field_missing:{name}")
            # An infinite or NaN limit is no limit, and a float limit is not exact.
            if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
                raise PortfolioRiskPolicyError(f"portfolio_policy_field_invalid:{name}")
        for name, minimum in (("minimum_historical_observations", 1), ("return_history_window_observations", 1), ("maximum_return_history_age_seconds", 0)):
            count = getattr(self, name)
            if count is not None and (not isinstance(count, int) or isinstance(count, bool) or count < minimum):
                raise PortfolioRiskPolicyError(f"portfolio_policy_field_invalid:{name}")
        tail = self.tail_probability
        if tail is not None and (not isinstance(tail, Decimal) or not tail.is_finite() or not Decimal("0") < tail < Decimal("1")):
            raise PortfolioRiskPolicyError("portfolio_policy_field_invalid:tail_probability")
        # One observation would satisfy a historical limit: the policy must say how many are enough.
        if self.minimum_historical_observations is None and any(
            limit is not None for limit in (self.maximum_var_loss, self.maximum_cvar_loss, self.maximum_drawdown_loss)
        ):
            raise PortfolioRiskPolicyError("portfolio_policy_field_missing:minimum_historical_observations")


@dataclass(frozen=True, slots=True)
class PortfolioRiskDecision:
    approved: bool
    reasons: tuple[str, ...]
    gross: Decimal
    net: Decimal
    stress_loss: Decimal
    var_loss: Decimal | None
    cvar_loss: Decimal | None
    drawdown_loss: Decimal | None
    stress_results: tuple[StressResult, ...] = ()
    # Tail probability behind var_loss/cvar_loss; None when neither was computed or the record predates the field.
    tail_probability: Decimal | None = None


@dataclass(frozen=True, slots=True)
class HistoricalRiskResult:
    tail_probability: Decimal
    observations: int
    var_loss: Decimal
    cvar_loss: Decimal


# "UNAVAILABLE" is what portfolio construction records for a sleeve without that group.
_UNCLASSIFIED = frozenset({"", "UNAVAILABLE"})


def gross_and_net(exposures: list[PortfolioExposure]) -> tuple[Decimal, Decimal]:
    return sum((abs(item.notional) for item in exposures), Decimal("0")), sum((item.notional for item in exposures), Decimal("0"))


def uncovered_exposures(exposures: list[PortfolioExposure], scenario: StressScenario) -> tuple[str, ...]:
    """Non-zero exposures the scenario shocks neither by instrument nor by asset class."""
    return tuple(dict.fromkeys(item.instrument_id for item in exposures if item.notional != 0 and item.instrument_id not in scenario.shocks and item.asset_class not in scenario.shocks))


def _covered_stress(exposures: list[PortfolioExposure], scenario: StressScenario) -> StressResult:
    """Loss over the covered exposures only; an uncovered one is absent from ``contributions``."""
    contributions: dict[str, Decimal] = {}
    for item in exposures:
        shock = scenario.shocks.get(item.instrument_id, scenario.shocks.get(item.asset_class))
        if shock is not None:
            # Several exposures may share an instrument (two strategies, one symbol): they add up.
            contributions[item.instrument_id] = contributions.get(item.instrument_id, Decimal("0")) + item.notional * shock
    return StressResult(scenario.name, sum(contributions.values(), Decimal("0")), contributions)


def stress(exposures: list[PortfolioExposure], scenario: StressScenario) -> StressResult:
    if uncovered_exposures(exposures, scenario):
        raise ValueError("stress_scenario_incomplete_coverage")
    return _covered_stress(exposures, scenario)


def concentration_breaches(exposures: list[PortfolioExposure], equity: Decimal, maximum_single_weight: Decimal) -> tuple[str, ...]:
    if equity <= 0 or maximum_single_weight <= 0:
        raise ValueError("invalid_concentration_limits")
    return tuple(item.instrument_id for item in exposures if abs(item.notional) / equity > maximum_single_weight)


def grouped_exposures(exposures: list[PortfolioExposure], group: str) -> dict[str, Decimal]:
    if group not in {"asset_class", "sector", "country", "currency", "broker", "exchange", "correlation_cluster"}:
        raise ValueError("unsupported_exposure_group")
    totals: dict[str, Decimal] = {}
    for item in exposures:
        name = getattr(item, group)
        if name:
            totals[name] = totals.get(name, Decimal("0")) + item.notional
    return totals


def factor_exposures(exposures: list[PortfolioExposure]) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = {}
    for item in exposures:
        for factor, loading in item.factors.items():
            totals[factor] = totals.get(factor, Decimal("0")) + item.notional * loading
    return totals


def weighted_exposure(exposures: list[PortfolioExposure], field_name: str) -> Decimal:
    if field_name not in {"beta", "duration"}:
        raise ValueError("unsupported_weighted_exposure")
    total = Decimal("0")
    for item in exposures:
        value = getattr(item, field_name)
        if value is None:
            if item.notional != 0:
                raise ValueError(f"missing_{field_name}")
            continue
        total += item.notional * value
    return total


def _missing_inputs(exposures: list[PortfolioExposure], policy: PortfolioRiskPolicy) -> tuple[str, ...]:
    """Blocking reasons for configured limits that some non-zero exposure cannot be measured against."""
    held = [item for item in exposures if item.notional != 0]
    reasons: list[str] = []
    for group in dict.fromkeys(key.partition(":")[0] for key in policy.maximum_group_notionals):
        reasons.extend(f"group_exposure_unclassified:{group}:{item.instrument_id}" for item in held if getattr(item, group) in _UNCLASSIFIED)
    for factor in policy.maximum_factor_notionals:
        reasons.extend(f"missing_factor_loading:{factor}:{item.instrument_id}" for item in held if factor not in item.factors)
    if policy.maximum_beta_notional is not None:
        reasons.extend(f"missing_beta:{item.instrument_id}" for item in held if item.beta is None)
    if policy.maximum_duration_notional is not None:
        reasons.extend(f"missing_duration:{item.instrument_id}" for item in held if item.duration is None)
    return tuple(reasons)


def maximum_drawdown_loss(period_returns: list[Decimal]) -> Decimal:
    if not period_returns:
        raise ValueError("missing_drawdown_history")
    equity = peak = Decimal("1")
    drawdown = Decimal("0")
    for period_return in period_returns:
        if period_return <= Decimal("-1"):
            raise ValueError("return_below_negative_one")
        equity *= Decimal("1") + period_return
        peak = max(peak, equity)
        drawdown = max(drawdown, Decimal("1") - equity / peak)
    return drawdown


def historical_var_cvar(period_returns: list[Decimal], *, tail_probability: Decimal) -> HistoricalRiskResult:
    """Historical one-period loss estimates; results are non-negative loss magnitudes."""
    if not period_returns or not Decimal("0") < tail_probability < Decimal("1"):
        raise ValueError("invalid_historical_risk_inputs")
    ordered = sorted(period_returns)
    # Exact Decimal arithmetic: ceil(n * float(alpha)) mis-rounds some pairs (e.g. n=100, alpha=0.07 -> 8, not 7).
    tail_count = max(1, int((Decimal(len(ordered)) * tail_probability).to_integral_value(rounding=ROUND_CEILING)))
    tail = ordered[:tail_count]
    var_loss = max(Decimal("0"), -tail[-1])
    cvar_loss = max(Decimal("0"), -sum(tail, Decimal("0")) / Decimal(len(tail)))
    return HistoricalRiskResult(tail_probability, len(ordered), var_loss, cvar_loss)


def evaluate_portfolio(exposures: list[PortfolioExposure], equity: Decimal, scenarios: StressScenario | tuple[StressScenario, ...],
                       policy: PortfolioRiskPolicy, *, historical_returns: list[Decimal] | None = None) -> PortfolioRiskDecision:
    if equity <= 0:
        raise ValueError("portfolio_equity_must_be_positive")
    selected_scenarios = (scenarios,) if isinstance(scenarios, StressScenario) else scenarios
    if not selected_scenarios or any(not scenario.name.strip() for scenario in selected_scenarios) or len({scenario.name for scenario in selected_scenarios}) != len(selected_scenarios):
        raise ValueError("invalid_stress_scenarios")
    gross, net = gross_and_net(exposures)
    stress_results = tuple(_covered_stress(exposures, scenario) for scenario in selected_scenarios)
    worst_stress_loss = min(result.loss for result in stress_results)
    reasons: list[str] = []
    if gross > policy.maximum_gross_notional:
        reasons.append("gross_exposure_limit")
    reasons.extend(f"concentration:{instrument}" for instrument in concentration_breaches(exposures, equity, policy.maximum_single_weight))
    if policy.maximum_net_notional is not None and abs(net) > policy.maximum_net_notional:
        reasons.append("net_exposure_limit")
    for key, limit in policy.maximum_group_notionals.items():
        group, separator, name = key.partition(":")
        if separator != ":" or not name:
            raise ValueError("invalid_group_exposure_limit")
        if abs(grouped_exposures(exposures, group).get(name, Decimal("0"))) > limit:
            reasons.append(f"group_exposure_limit:{key}")
    for factor, limit in policy.maximum_factor_notionals.items():
        if abs(factor_exposures(exposures).get(factor, Decimal("0"))) > limit:
            reasons.append(f"factor_exposure_limit:{factor}")
    missing_inputs = _missing_inputs(exposures, policy)
    reasons.extend(missing_inputs)
    if policy.maximum_beta_notional is not None and not any(reason.startswith("missing_beta:") for reason in missing_inputs) and abs(weighted_exposure(exposures, "beta")) > policy.maximum_beta_notional:
        reasons.append("beta_exposure_limit")
    if policy.maximum_duration_notional is not None and not any(reason.startswith("missing_duration:") for reason in missing_inputs) and abs(weighted_exposure(exposures, "duration")) > policy.maximum_duration_notional:
        reasons.append("duration_exposure_limit")
    for scenario in selected_scenarios:
        reasons.extend(f"stress_scenario_uncovered:{scenario.name}:{instrument}" for instrument in uncovered_exposures(exposures, scenario))
    for result in stress_results:
        if result.loss < -policy.maximum_scenario_loss:
            reasons.append(f"scenario_loss_limit:{result.scenario}")
    insufficient_history = policy.minimum_historical_observations is not None and (historical_returns is None or len(historical_returns) < policy.minimum_historical_observations)
    metrics = None if not historical_returns or policy.tail_probability is None else historical_var_cvar(historical_returns, tail_probability=policy.tail_probability)
    if policy.maximum_var_loss is not None:
        if policy.tail_probability is None:
            reasons.append("missing_tail_probability")
        elif metrics is None:
            reasons.append("missing_var_history")
        elif insufficient_history:
            reasons.append("insufficient_historical_return_observations")
        elif metrics.var_loss > policy.maximum_var_loss:
            reasons.append("var_limit")
    if policy.maximum_cvar_loss is not None:
        if policy.tail_probability is None:
            reasons.append("missing_tail_probability")
        elif metrics is None:
            reasons.append("missing_cvar_history")
        elif insufficient_history:
            reasons.append("insufficient_historical_return_observations")
        elif metrics.cvar_loss > policy.maximum_cvar_loss:
            reasons.append("cvar_limit")
    drawdown_loss = None if historical_returns is None else maximum_drawdown_loss(historical_returns)
    if policy.maximum_drawdown_loss is not None:
        if drawdown_loss is None:
            reasons.append("missing_drawdown_history")
        elif insufficient_history:
            reasons.append("insufficient_historical_return_observations")
        elif drawdown_loss > policy.maximum_drawdown_loss:
            reasons.append("drawdown_limit")
    return PortfolioRiskDecision(not reasons, tuple(dict.fromkeys(reasons)), gross, net, worst_stress_loss, None if metrics is None else metrics.var_loss, None if metrics is None else metrics.cvar_loss, drawdown_loss, stress_results, None if metrics is None else metrics.tail_probability)
