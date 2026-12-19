from __future__ import annotations

import random
import unittest
from decimal import Decimal

from trade_platform.portfolio_concentration_v1 import (
    ConcentrationError,
    HoldingWeightV1,
    compute_concentration_v1,
)

D = Decimal


def book(**weights: str) -> list[HoldingWeightV1]:
    return [HoldingWeightV1(k, D(v)) for k, v in weights.items()]


class ConcentrationTests(unittest.TestCase):
    def test_hand_computed_concentration(self) -> None:
        r = compute_concentration_v1(book(a="0.5", b="0.3", c="0.2"))
        self.assertEqual((r.holdings, r.hhi, r.effective_n), (3, D("0.38"), D("2.63157895")))
        self.assertEqual((r.max_weight, r.max_weight_asset, r.top_1, r.top_3, r.top_5), (D("0.5"), "a", D("0.5"), D(1), D(1)))
        self.assertIsNone(r.drift)
        self.assertEqual((r.total_absolute_drift, r.rebalance_turnover, r.max_drift_asset), (None, None, None))

    def test_top_n_with_many_holdings(self) -> None:
        r = compute_concentration_v1(book(a="0.3", b="0.25", c="0.2", d="0.1", e="0.1", f="0.05"))
        self.assertEqual((r.top_1, r.top_3, r.top_5), (D("0.3"), D("0.75"), D("0.95")))

    def test_equal_weights_give_effective_n_equal_to_holdings(self) -> None:
        r = compute_concentration_v1(book(a="0.25", b="0.25", c="0.25", d="0.25"))
        self.assertEqual((r.hhi, r.effective_n, r.max_weight_asset), (D("0.25"), D(4), "a"))  # tie -> smallest id
        single = compute_concentration_v1(book(a="1"))
        self.assertEqual((single.hhi, single.effective_n, single.holdings), (D(1), D(1), 1))

    def test_zero_weights_are_not_counted_as_holdings(self) -> None:
        r = compute_concentration_v1(book(a="0.6", b="0.4", z="0"))
        self.assertEqual(r.holdings, 2)

    def test_hand_computed_drift(self) -> None:
        r = compute_concentration_v1(book(a="0.5", b="0.3", c="0.2"), book(a="0.4", b="0.4", c="0.2"))
        assert r.drift is not None
        self.assertEqual([(d.asset_id, d.drift) for d in r.drift], [("a", D("0.1")), ("b", D("-0.1")), ("c", D(0))])
        self.assertEqual((r.total_absolute_drift, r.rebalance_turnover, r.max_drift_asset), (D("0.2"), D("0.1"), "a"))
        self.assertFalse(r.drift[2].drift.is_signed())

    def test_random_books_identities(self) -> None:
        rng = random.Random(20261219)
        for _ in range(100):
            n = rng.randint(1, 12)
            raw_w = [rng.randint(0, 50) for _ in range(n)]
            raw_t = [rng.randint(0, 50) for _ in range(n)]
            if sum(raw_w) == 0 or sum(raw_t) == 0:
                continue

            def norm(raw: list[int]) -> list[Decimal]:
                ws = [(D(x) / D(sum(raw))).quantize(D("1E-12")) for x in raw]
                ws[-1] += D(1) - sum(ws)
                return ws

            w, t = norm(raw_w), norm(raw_t)
            if min(w) < 0 or min(t) < 0:
                continue
            r = compute_concentration_v1(
                [HoldingWeightV1(f"x{i:02d}", w[i]) for i in range(n)], [HoldingWeightV1(f"x{i:02d}", t[i]) for i in range(n)])
            assert r.drift is not None
            self.assertAlmostEqual(float(r.hhi * r.effective_n), 1.0, places=6)
            self.assertGreaterEqual(r.hhi, D(1) / D(n) - D("1E-8"))
            self.assertLessEqual(r.hhi, D(1))
            self.assertAlmostEqual(float(sum(d.drift for d in r.drift)), 0.0, places=7)
            self.assertAlmostEqual(float(r.rebalance_turnover or 0) * 2, float(r.total_absolute_drift or 0), places=7)
            self.assertLessEqual(r.top_1, r.top_3)
            self.assertLessEqual(r.top_3, r.top_5)

    def test_invalid_inputs_fail_closed_with_stable_codes(self) -> None:
        cases = {
            "holdings_required": ([], None),
            "holdings_invalid": ([HoldingWeightV1("A b", D(1))], None),
            "holdings_asset_duplicate": (book(a="0.5") + book(a="0.5"), None),
            "holdings_weight_invalid": ([HoldingWeightV1("a", 1.0)], None),  # type: ignore[arg-type]
            "holdings_weight_out_of_range": (book(a="1.5"), None),
            "holdings_weight_precision_unsupported": (book(a="1.0000000000000000000"), None),
            "holdings_weights_must_sum_to_one": (book(a="0.5", b="0.4"), None),
            "target_required": (book(a="1"), []),
            "target_weights_must_sum_to_one": (book(a="0.5", b="0.5"), book(a="0.5", b="0.4")),
            "target_assets_must_match_holdings": (book(a="0.5", b="0.5"), book(a="0.5", c="0.5")),
        }
        for code, (h, t) in cases.items():
            with self.assertRaises(ConcentrationError, msg=code) as ctx:
                compute_concentration_v1(h, t)
            self.assertEqual(str(ctx.exception), code)
        with self.assertRaises(ConcentrationError):
            compute_concentration_v1([HoldingWeightV1("a", D("NaN"))])

    def test_order_independence_hash_sensitivity_signed_zero_and_context(self) -> None:
        import decimal
        h = book(a="0.5", b="0.3", c="0.2")
        t = book(a="0.4", b="0.4", c="0.2")
        ref = compute_concentration_v1(h, t)
        rev = compute_concentration_v1(list(reversed(h)), list(reversed(t)))
        self.assertEqual((ref.input_hash, ref.result_hash), (rev.input_hash, rev.result_hash))
        self.assertNotEqual(ref.result_hash, compute_concentration_v1(h).result_hash)
        self.assertNotEqual(ref.result_hash, compute_concentration_v1(book(a="0.5", b="0.2", c="0.3"), t).result_hash)
        z1 = compute_concentration_v1(book(a="1", z="0"))
        z2 = compute_concentration_v1(book(a="1", z="-0"))
        self.assertEqual((z1.input_hash, z1.result_hash), (z2.input_hash, z2.result_hash))
        saved = decimal.getcontext().copy()
        try:
            decimal.getcontext().prec = 5
            decimal.getcontext().traps[decimal.InvalidOperation] = False
            other = compute_concentration_v1(h, t)
        finally:
            decimal.setcontext(saved)
        self.assertEqual(ref.result_hash, other.result_hash)

    def test_renormalisation_and_limits(self) -> None:
        r = compute_concentration_v1(book(a="0.5000000000005", b="0.5"))
        self.assertEqual((r.hhi, r.max_weight_asset), (D("0.5"), "a"))
        big = [HoldingWeightV1(f"a{i:05d}", D("0.0001")) for i in range(10_001)]
        with self.assertRaises(ConcentrationError) as ctx:
            compute_concentration_v1(big)
        self.assertEqual(str(ctx.exception), "holdings_required")


if __name__ == "__main__":
    unittest.main()
