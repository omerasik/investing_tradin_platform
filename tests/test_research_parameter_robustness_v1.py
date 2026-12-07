"""Neighbourhood description: exact Decimal, fail-closed on gaps, no verdicts."""

from __future__ import annotations

import unittest
from decimal import localcontext

from trade_platform.research_parameter_robustness_v1 import (
    ParameterRobustnessErrorV1,
    parameter_robustness_v1,
)
from trade_platform.strategy_lab_study_v1 import ParameterDomainV1, ParameterSpaceV1

SPACE = ParameterSpaceV1.of(
    ParameterDomainV1.integer_values("fast", [10, 5, 20]),
    ParameterDomainV1.categorical_set("mode", ["a"]),
)


def run(metrics, space=SPACE):
    return parameter_robustness_v1(space=space, metric_name="gross_total_return",
                                   metrics_by_space_index=metrics)


class ParameterRobustnessTests(unittest.TestCase):
    def test_neighbours_follow_numeric_order_not_declared_order(self):
        # declared 10,5,20 -> index0=10, 1=5, 2=20; numeric order 5,10,20
        result = run({0: "1", 1: "2", 2: "-3"})
        by = {p.space_index: p for p in result.points}
        self.assertEqual("-3.000000000000000000", by[0].neighbour_min)
        self.assertEqual("2.000000000000000000", by[0].neighbour_max)
        self.assertEqual(2, by[0].neighbour_count)
        self.assertEqual(1, by[0].same_sign_neighbour_count)
        self.assertEqual(1, by[1].neighbour_count)  # fast=5 is a grid edge
        self.assertEqual("1.000000000000000000", by[1].neighbour_max)
        self.assertEqual(["mode"], result.unassessed_axes)

    def test_missing_neighbour_is_flagged_not_dropped(self):
        result = run({0: "1", 1: "2"})
        by = {p.space_index: p for p in result.points}
        self.assertFalse(by[0].complete)
        self.assertEqual(1, by[0].missing_neighbour_count)
        self.assertEqual(1, result.unrecorded_point_count)

    def test_quantized_exact_and_ambient_precision_independent(self):
        with localcontext() as ctx:
            ctx.prec = 5
            a = run({0: "0.1234567890123456789", 1: "0.3", 2: "0.5"})
        b = run({0: "0.1234567890123456789", 1: "0.3", 2: "0.5"})
        self.assertEqual(a, b)
        self.assertEqual("0.123456789012345679", a.points[0].metric)
        self.assertEqual(64, len(a.identity_hash))

    def test_identity_changes_with_metric(self):
        self.assertNotEqual(run({0: "1"}).identity_hash, run({0: "2"}).identity_hash)

    def test_no_verdict_and_gross_labels(self):
        r = run({0: "1"})
        self.assertEqual("NONE_NO_THRESHOLD_APPROVED", r.verdict)
        self.assertEqual("GROSS_NON_PROMOTABLE", r.cost_mode)
        self.assertEqual("UNAVAILABLE", r.net_profitability)

    def test_refuses_bad_inputs(self):
        for bad in ({0: 1.5}, {0: "nan"}, {0: "x"}, {9: "1"}, {True: "1"}, {0: "1e101"}):
            with self.assertRaises(ParameterRobustnessErrorV1, msg=str(bad)):
                run(bad)
        with self.assertRaises(ParameterRobustnessErrorV1):
            parameter_robustness_v1(space=SPACE, metric_name=" ", metrics_by_space_index={})


if __name__ == "__main__":
    unittest.main()
