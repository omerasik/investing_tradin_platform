from __future__ import annotations

import math
import random
import unittest
from datetime import date, timedelta
from decimal import Decimal

from trade_platform.risk_contribution_v1 import (
    AssetSeriesV1,
    ReasonV1,
    RiskContributionError,
    compute_risk_contribution_v1,
)

D = Decimal
START = date(2026, 1, 5)


def series(values: list[str]) -> tuple[tuple[date, Decimal], ...]:
    return tuple((START + timedelta(days=i), D(v)) for i, v in enumerate(values))


def asset(asset_id: str, weight: str, values: list[str]) -> AssetSeriesV1:
    return AssetSeriesV1(asset_id, D(weight), series(values))


A = ["0.02", "-0.02", "0.02", "-0.02"]
B = ["0.01", "0.01", "-0.01", "-0.01"]
BOOK = [asset("a", "0.5", A), asset("b", "0.5", B)]


class RiskContributionTests(unittest.TestCase):
    def test_hand_computed_uncorrelated_book(self) -> None:
        r = compute_risk_contribution_v1(BOOK, periods_per_year=1)
        self.assertIsNone(r.reason)
        # sigma_p = sqrt(0.25*4e-4 + 0.25*1e-4) = sqrt(1.25e-4)
        self.assertEqual(r.portfolio_volatility_annualized, D("0.01118034"))
        a, b = r.assets
        self.assertEqual((a.asset_id, b.asset_id), ("a", "b"))
        self.assertEqual(a.component_contribution_annualized, D("0.00894427"))
        self.assertEqual(b.component_contribution_annualized, D("0.00223607"))
        self.assertEqual((a.percentage_contribution, b.percentage_contribution), (D("0.8"), D("0.2")))
        self.assertEqual((a.standalone_volatility_annualized, b.standalone_volatility_annualized), (D("0.02"), D("0.01")))
        self.assertEqual(r.diversification_ratio, D("1.34164079"))

    def test_annualization_scales_volatility_by_sqrt_periods(self) -> None:
        one = compute_risk_contribution_v1(BOOK, periods_per_year=1)
        four = compute_risk_contribution_v1(BOOK, periods_per_year=4)
        self.assertEqual(four.portfolio_volatility_annualized, one.portfolio_volatility_annualized * 2)
        self.assertEqual(four.assets[0].percentage_contribution, one.assets[0].percentage_contribution)

    def test_random_books_match_float_reference_and_identities(self) -> None:
        rng = random.Random(20261219)
        executed = 0
        for _ in range(60):
            m, n = rng.randint(2, 5), rng.randint(6, 30)
            raw = [rng.randint(1, 100) for _ in range(m)]
            weights = [D(x) / D(sum(raw)) for x in raw]
            weights = [w.quantize(D("1E-12")) for w in weights]
            weights[-1] = D(1) - sum(weights[:-1])
            rets = [[D(rng.randint(-300, 300)) / D(10000) for _ in range(n)] for _ in range(m)]
            book = [AssetSeriesV1(f"x{i}", weights[i], series([str(v) for v in rets[i]])) for i in range(m)]
            r = compute_risk_contribution_v1(book, periods_per_year=252)
            if r.reason is not None:
                continue
            executed += 1
            fw = [float(w) for w in weights]
            fr = [[float(v) for v in row] for row in rets]
            mean = [sum(row) / n for row in fr]
            cov = [[sum((fr[i][t] - mean[i]) * (fr[j][t] - mean[j]) for t in range(n)) / n for j in range(m)] for i in range(m)]
            var = sum(fw[i] * fw[j] * cov[i][j] for i in range(m) for j in range(m))
            sigma = math.sqrt(var)
            self.assertAlmostEqual(float(r.portfolio_volatility_annualized or 0), sigma * math.sqrt(252), places=6)
            for i in range(m):
                mcr = sum(cov[i][j] * fw[j] for j in range(m)) / sigma
                self.assertAlmostEqual(float(r.assets[i].percentage_contribution), fw[i] * mcr / sigma, places=6)
            self.assertAlmostEqual(float(sum(a.percentage_contribution for a in r.assets)), 1.0, places=6)
            self.assertAlmostEqual(
                float(sum(a.component_contribution_annualized for a in r.assets)), float(r.portfolio_volatility_annualized or 0), places=6,
            )
        self.assertGreaterEqual(executed, 50)

    def test_perfectly_correlated_assets_contribute_in_proportion_to_weight(self) -> None:
        book = [asset("a", "0.7", A), asset("b", "0.3", A)]
        r = compute_risk_contribution_v1(book, periods_per_year=252)
        self.assertEqual((r.assets[0].percentage_contribution, r.assets[1].percentage_contribution), (D("0.7"), D("0.3")))
        self.assertEqual(r.diversification_ratio, D(1))

    def test_diversifier_has_negative_contribution(self) -> None:
        book = [asset("a", "0.9", A), asset("h", "0.1", [str(-D(v)) for v in A])]
        r = compute_risk_contribution_v1(book, periods_per_year=1)
        self.assertLess(r.assets[1].percentage_contribution, 0)
        self.assertEqual(sum(a.percentage_contribution for a in r.assets), D(1))

    def test_unavailable_cases_have_stable_reasons(self) -> None:
        flat = compute_risk_contribution_v1([asset("a", "0.5", ["0.01"] * 4), asset("b", "0.5", ["0.02"] * 4)], periods_per_year=252)
        self.assertEqual((flat.reason, flat.portfolio_volatility_annualized, flat.assets), (ReasonV1.ZERO_PORTFOLIO_VARIANCE, None, ()))
        short = compute_risk_contribution_v1([asset("a", "1", ["0.01"])], periods_per_year=252)
        self.assertEqual((short.reason, short.diversification_ratio), (ReasonV1.INSUFFICIENT_OBSERVATIONS, None))
        # a zero-weight constant asset beside a risky one is fine
        ok = compute_risk_contribution_v1([asset("a", "1", A), asset("z", "0", ["0.00"] * 4)], periods_per_year=1)
        self.assertIsNone(ok.reason)
        self.assertEqual(ok.assets[1].percentage_contribution, D(0))

    def test_offsetting_constant_portfolio_is_zero_variance_not_arithmetic_error(self) -> None:
        a = ["0.01", "0.02", "-0.01", "0.00"]
        b = ["0.02", "-0.01", "0.00", "0.01"]
        c = [str(-(D(x) + D(y))) for x, y in zip(a, b, strict=True)]
        w = "0.333333333333333333"  # sum = 1 - 1e-18, inside the tolerance
        r = compute_risk_contribution_v1([asset("a", w, a), asset("b", w, b), asset("c", w, c)], periods_per_year=252)
        self.assertEqual(r.reason, ReasonV1.ZERO_PORTFOLIO_VARIANCE)

    def test_volatility_below_resolution_is_unavailable_not_zero(self) -> None:
        tiny = ["1E-18", "0", "1E-18", "0"]
        r = compute_risk_contribution_v1([asset("a", "1", tiny)], periods_per_year=252)
        self.assertEqual((r.reason, r.portfolio_volatility_annualized, r.diversification_ratio, r.assets),
                         (ReasonV1.VOLATILITY_BELOW_RESOLUTION, None, None, ()))

    def test_size_and_shape_limits(self) -> None:
        too_many = [asset(f"a{i}", "0.002", A) for i in range(501)]
        with self.assertRaises(RiskContributionError) as ctx:
            compute_risk_contribution_v1(too_many, periods_per_year=1)
        self.assertEqual(str(ctx.exception), "assets_required")
        with self.assertRaises(RiskContributionError) as ctx:
            compute_risk_contribution_v1([asset(f"a{i}", "0.01", ["0.01", "0.02"] * 6000) for i in range(150)], periods_per_year=1)
        self.assertEqual(str(ctx.exception), "problem_too_large")
        from datetime import datetime
        for bad, code in (
            (AssetSeriesV1("a", D(1), ((datetime(2026, 1, 5), D("0.1")), (datetime(2026, 1, 6), D("0.2")))), "period_must_be_a_date"),  # type: ignore[arg-type]
            (asset("a", "1", ["-1", "0.1"]), "return_invalid"),
            (asset("a", "1", ["1001", "0.1"]), "return_invalid"),
            (AssetSeriesV1("a", D(1), ((START, True), (START + timedelta(days=1), D("0.2")))), "return_invalid"),  # type: ignore[arg-type]
            (AssetSeriesV1("a", True, series(A)), "weight_invalid"),  # type: ignore[arg-type]
        ):
            with self.assertRaises(RiskContributionError, msg=code) as ctx:
                compute_risk_contribution_v1([bad], periods_per_year=1)
            self.assertEqual(str(ctx.exception), code)

    def test_invalid_inputs_fail_closed_with_stable_codes(self) -> None:
        bad_date = AssetSeriesV1("a", D(1), ((START, D("0.1")), (START, D("0.2"))))
        cases = {
            "assets_required": [],
            "asset_invalid": [asset("A b", "1", A)],
            "asset_id_duplicate": [asset("a", "0.5", A), asset("a", "0.5", B)],
            "weight_invalid": [AssetSeriesV1("a", 1.0, series(A))],  # type: ignore[arg-type]
            "weights_must_sum_to_one": [asset("a", "0.5", A), asset("b", "0.4", B)],
            "return_invalid": [AssetSeriesV1("a", D(1), ((START, D("NaN")), (START + timedelta(days=1), D("0.1"))))],
            "periods_must_strictly_increase": [bad_date],
            "periods_must_align_across_assets": [asset("a", "0.5", A), asset("b", "0.5", B[:3])],
            "return_precision_unsupported": [asset("a", "1", ["0.1234567890123456789", "0.1"])],
            "weight_precision_unsupported": [asset("a", "1.0000000000000000000", A)],
        }
        for code, book in cases.items():
            with self.assertRaises(RiskContributionError, msg=code) as ctx:
                compute_risk_contribution_v1(book, periods_per_year=252)
            self.assertEqual(str(ctx.exception), code)
        for ppy in (0, -1, True, 1.5, 10**9):
            with self.assertRaises(RiskContributionError):
                compute_risk_contribution_v1(BOOK, periods_per_year=ppy)  # type: ignore[arg-type]

    def test_order_independence_hash_sensitivity_and_negative_zero(self) -> None:
        a = compute_risk_contribution_v1(BOOK, periods_per_year=252)
        b = compute_risk_contribution_v1(list(reversed(BOOK)), periods_per_year=252)
        self.assertEqual((a.input_hash, a.result_hash), (b.input_hash, b.result_hash))
        tweaked = [asset("a", "0.5", ["0.02", "-0.02", "0.02", "-0.0200001"]), BOOK[1]]
        self.assertNotEqual(a.result_hash, compute_risk_contribution_v1(tweaked, periods_per_year=252).result_hash)
        self.assertNotEqual(a.result_hash, compute_risk_contribution_v1(BOOK, periods_per_year=365).result_hash)
        zero = compute_risk_contribution_v1([asset("a", "1", A), asset("z", "0", ["0", "0", "0", "0"])], periods_per_year=1)
        neg = compute_risk_contribution_v1([asset("a", "1", A), asset("z", "-0", ["-0", "-0", "-0", "-0"])], periods_per_year=1)
        self.assertEqual((zero.input_hash, zero.result_hash), (neg.input_hash, neg.result_hash))

    def test_ambient_decimal_context_cannot_change_results(self) -> None:
        import decimal
        ref = compute_risk_contribution_v1(BOOK, periods_per_year=252)
        saved = decimal.getcontext().copy()
        try:
            decimal.getcontext().prec = 5
            decimal.getcontext().traps[decimal.InvalidOperation] = False
            other = compute_risk_contribution_v1(BOOK, periods_per_year=252)
        finally:
            decimal.setcontext(saved)
        self.assertEqual(ref.result_hash, other.result_hash)


if __name__ == "__main__":
    unittest.main()
