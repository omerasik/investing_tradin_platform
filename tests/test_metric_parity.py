"""Numerical parity and convention pins for the performance and tail-risk metrics.

Two independent references, neither a runtime dependency:

* a float implementation written here from the textbook formulas, and
* golden values produced once by ``empyrical-reloaded`` at commit
  ``b057c73e61a2f782786dd49fedfbe84c68a7a80d`` on the same deterministic fixture
  (``docs/research/poc/parity_metrics.py``, ``n = 756``, 252 periods per year).

The pinned conventions are intentional and must not drift silently: variance and
volatility use the population estimator (ddof = 0), Sharpe has an implicit zero
risk-free rate, Sortino a zero minimum acceptable return over all N periods, and
historical VaR is the ceil(n * alpha)-th lowest return without interpolation.
"""

import unittest
from decimal import Decimal
from math import ceil, sqrt

from trade_platform.portfolio_risk import historical_var_cvar
from trade_platform.strategy_scorecard_v2 import EvidenceState, performance_metrics

PERIODS = 252
N = 756

# empyrical-reloaded b057c73e..., sample (ddof = 1) conventions where they differ.
ORACLE = {
    "total_return": 1.2120860893501564,
    "annualized_return": 0.3029687751564807,
    "sortino": 2.301924816877904,
    "calmar": 1.5190382856714368,
    "max_drawdown": -0.1994477545525221,
    "annualized_volatility": 0.1873314438634258,
    "sharpe": 1.5069191135853273,
}
ORACLE_VAR95 = 0.01709
ORACLE_CVAR95 = 0.01823894736842105


def _fixture(n: int, seed: int = 12345) -> tuple[Decimal, ...]:
    state = seed
    out = []
    for _ in range(n):
        state = (1103515245 * state + 12345) % 2**31
        out.append(Decimal(int(state % 4001) - 1900) / Decimal(100000))
    return tuple(out)


def _reference(returns: tuple[Decimal, ...]) -> dict[str, float]:
    r = [float(x) for x in returns]
    n = len(r)
    mean = sum(r) / n
    pop_var = sum((x - mean) ** 2 for x in r) / n
    equity = 1.0
    peak = 1.0
    worst = 0.0
    for x in r:
        equity *= 1 + x
        peak = max(peak, equity)
        worst = min(worst, equity / peak - 1)
    downside = sqrt(sum(min(x, 0.0) ** 2 for x in r) / n)
    annual = equity ** (PERIODS / n) - 1
    return {
        "total_return": equity - 1,
        "annualized_return": annual,
        "annualized_volatility": sqrt(pop_var) * sqrt(PERIODS),
        "sharpe": mean / sqrt(pop_var) * sqrt(PERIODS),
        "sortino": mean / downside * sqrt(PERIODS),
        "calmar": annual / abs(worst),
        "max_drawdown": worst,
    }


class MetricParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.returns = _fixture(N)
        cls.metrics = {
            item.name: item for item in performance_metrics(cls.returns, periods_per_year=PERIODS)
        }

    def _value(self, name: str) -> float:
        item = self.metrics[name]
        self.assertIs(item.state, EvidenceState.MEASURED, name)
        assert item.value is not None
        return float(item.value)

    def test_matches_independent_float_reference_to_1e_12(self) -> None:
        for name, expected in _reference(self.returns).items():
            self.assertAlmostEqual(self._value(name), expected, delta=1e-12, msg=name)

    def test_conventions_that_coincide_match_the_pinned_oracle(self) -> None:
        for name in ("total_return", "annualized_return", "sortino", "calmar", "max_drawdown"):
            self.assertAlmostEqual(self._value(name), ORACLE[name], delta=1e-12, msg=name)

    def test_volatility_and_sharpe_differ_from_sample_convention_by_exact_factor(self) -> None:
        factor = sqrt((N - 1) / N)  # population std = sample std * factor
        self.assertAlmostEqual(
            self._value("annualized_volatility"), ORACLE["annualized_volatility"] * factor, delta=1e-12
        )
        self.assertAlmostEqual(self._value("sharpe"), ORACLE["sharpe"] / factor, delta=1e-12)

    def test_historical_var_is_the_lower_order_statistic_without_interpolation(self) -> None:
        result = historical_var_cvar(list(self.returns), tail_probability=Decimal("0.05"))
        ordered = sorted(self.returns)
        k = ceil(N * 0.05)
        self.assertEqual(result.var_loss, -ordered[k - 1])
        self.assertEqual(result.cvar_loss, -sum(ordered[:k], Decimal("0")) / Decimal(k))
        # interpolating oracle differs slightly for VaR, agrees for CVaR (n * alpha = 37.8 -> k = 38)
        self.assertAlmostEqual(float(result.var_loss), ORACLE_VAR95, delta=5e-5)
        self.assertAlmostEqual(float(result.cvar_loss), ORACLE_CVAR95, delta=1e-12)

    def test_var_tail_count_uses_exact_decimal_ceiling(self) -> None:
        # float ceil(100 * 0.07) is 8; the documented rule ceil(n * alpha) is 7.
        returns = [Decimal(i) / Decimal(1000) for i in range(-50, 50)]  # n = 100, ascending
        result = historical_var_cvar(returns, tail_probability=Decimal("0.07"))
        ordered = sorted(returns)
        self.assertEqual(result.var_loss, -ordered[6])
        self.assertEqual(result.cvar_loss, -sum(ordered[:7], Decimal("0")) / Decimal(7))

    def test_cagr_is_unavailable_below_one_year_of_periods(self) -> None:
        short = {item.name: item for item in performance_metrics(self.returns[:100], periods_per_year=PERIODS)}
        self.assertIs(short["cagr"].state, EvidenceState.UNAVAILABLE)
        self.assertIsNone(short["cagr"].value)

    def test_annualisation_scales_by_sqrt_of_periods_per_year(self) -> None:
        daily = {item.name: item for item in performance_metrics(self.returns, periods_per_year=365)}
        ratio = float(daily["annualized_volatility"].value) / self._value("annualized_volatility")  # type: ignore[arg-type]
        self.assertAlmostEqual(ratio, sqrt(365 / PERIODS), delta=1e-12)


if __name__ == "__main__":
    unittest.main()
