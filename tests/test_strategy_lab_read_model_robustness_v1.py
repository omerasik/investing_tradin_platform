"""Strategy Lab parameter-robustness read section: gross, fail-closed, no verdict."""

from __future__ import annotations

import json
import unittest
from uuid import uuid4


class _OrderedStubCursor:
    """Answers each read with the rows of the first marker found in the query text."""

    def __init__(self, rows: list[tuple[str, list[tuple[object, ...]]]]) -> None:
        self.rows = rows
        self.pending: list[tuple[object, ...]] = []
        self.queries: list[tuple[str, tuple[object, ...]]] = []

    def execute(self, query: str, params: tuple[object, ...] = ()) -> None:
        self.queries.append((query, params))
        self.pending = next(rows for marker, rows in self.rows if marker in query)

    def fetchall(self) -> list[tuple[object, ...]]:
        return self.pending

    def fetchone(self) -> tuple[object, ...] | None:
        return self.pending[0] if self.pending else None


_SPACE = [{"kind": "INTEGER", "name": "fast", "values": ["1", "2", "3"]},
          {"kind": "CATEGORICAL", "name": "mode", "values": ["p", "q", "r"]},
          {"kind": "DECIMAL", "name": "band", "values": ["0", "0.5"]}]


def _analytics_cursor(trial_rows: list[tuple[object, ...]]) -> _OrderedStubCursor:
    identity = {"parameter_space": _SPACE, "datasets": []}
    return _OrderedStubCursor([
        ("FROM strategy_lab_studies", [("a" * 64, json.dumps(identity))]),
        ("FROM strategy_lab_study_manifests", [("m" * 64,)]),
        ("FROM strategy_lab_trial_results WHERE", [(str(uuid4()), "r" * 64)]),
        ("count(*) FROM strategy_lab_trials", [(len(trial_rows),)]),
        ("LEFT JOIN strategy_lab_trial_queue", trial_rows),
    ])


class StrategyLabParameterRobustnessTests(unittest.TestCase):
    def _read(self, rows: list[tuple[object, ...]], *, metric: str | None = "total_return"):  # type: ignore[no-untyped-def]
        from trade_platform.strategy_lab_read_model_v1 import (
            read_strategy_lab_parameter_robustness_v1,
        )

        cursor = _analytics_cursor(rows)
        return read_strategy_lab_parameter_robustness_v1(cursor, uuid4(), metric=metric), cursor  # type: ignore[arg-type]

    @staticmethod
    def _row(band: str, fast: str, mode: str, text: str | None, outcome: str | None = "EVALUATED",
             queue: str = "SUCCEEDED") -> tuple[object, ...]:
        return (outcome, queue, text, band, fast, mode)  # columns follow the name-sorted space

    def test_describes_neighbours_gross_without_verdict_and_flags_missing(self) -> None:
        rows = [self._row("0", "1", "p", "1"), self._row("0", "2", "p", "-2"), self._row("0", "3", "p", "3"),
                self._row("0.5", "2", "p", None), self._row("0.5", "1", "p", "5", None, "FAILED")]
        view, cursor = self._read(rows)
        self.assertEqual(view.state, "AVAILABLE")
        self.assertEqual((view.economics, view.verdict, view.net_profitability, view.holdout_data),
                         ("GROSS_NON_PROMOTABLE", "NONE_NO_THRESHOLD_APPROVED", "UNAVAILABLE", "NOT_READ"))
        self.assertEqual(view.assessed_axes, ["band", "fast"])
        self.assertEqual(view.unassessed_axes, ["mode"])
        self.assertEqual((view.planned_point_count, view.unrecorded_point_count, view.excluded_trial_count),
                         (18, 15, 1))
        by = {tuple(p.parameters.values()): p for p in view.points}
        middle = by["0", "2", "p"]  # band=0,fast=2: neighbours fast 1,3 and band 0.5 (unrecorded)
        self.assertEqual((middle.neighbour_count, middle.missing_neighbour_count, middle.complete),
                         (3, 1, False))
        self.assertEqual((middle.neighbour_min, middle.neighbour_max), ("1.000000000000000000",
                                                                        "3.000000000000000000"))
        self.assertEqual(middle.same_sign_neighbour_count, 0)
        self.assertEqual(len(view.robustness_hash or ""), 64)
        self.assertIn("t.parameters->>%s", cursor.queries[-1][0])
        self.assertEqual(cursor.queries[-1][1][:1], ("total_return",))

    def test_same_inputs_same_hash_and_ambiguous_point_is_not_merged(self) -> None:
        rows = [self._row("0", "1", "p", "1"), self._row("0", "2", "p", "2"), self._row("0", "2", "p", "9")]
        a, _ = self._read(rows)
        b, _ = self._read(rows)
        self.assertEqual(a.robustness_hash, b.robustness_hash)
        self.assertEqual((a.excluded_trial_count, [p.space_index for p in a.points]), (2, [a.points[0].space_index]))
        self.assertEqual(a.points[0].missing_neighbour_count, a.points[0].neighbour_count - 0)  # none imputed
        self.assertNotIn("9.000000000000000000", [p.metric for p in a.points])

    def test_fails_closed_without_inventing_values(self) -> None:
        for kwargs, reason in (({"metric": None}, "METRIC_REQUIRED"), ({"metric": "Bad-Key"}, "METRIC_KEY_MALFORMED")):
            view, _ = self._read([], **kwargs)
            self.assertEqual((view.state, view.reasons, view.points), ("UNAVAILABLE", [reason], []))
        view, _ = self._read([self._row("0", "1", "p", "NaN"), self._row("0", "2", "p", None, None, "PENDING")])
        self.assertEqual((view.state, view.reasons, view.excluded_trial_count),
                         ("UNAVAILABLE", ["NO_RECORDED_METRIC"], 1))
        view, _ = self._read([self._row("0", "7", "p", "1")])
        self.assertEqual(view.reasons, ["TRIAL_PARAMETERS_OUTSIDE_RECORDED_SPACE"])
        view, _ = self._read([self._row("0", "1", "p", "1e101")])
        self.assertEqual(view.state, "UNAVAILABLE")
        self.assertTrue(view.reasons[0].startswith("EVALUATOR_REFUSED:"))

    def test_view_cannot_claim_net_or_verdict(self) -> None:
        view, _ = self._read([self._row("0", "1", "p", "1")])
        for field, value in (("verdict", "ROBUST"), ("net_profitability", "AVAILABLE"),
                             ("economics", "NET"), ("holdout_data", "READ")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                type(view)(**{**view.model_dump(), field: value})


if __name__ == "__main__":
    unittest.main()
