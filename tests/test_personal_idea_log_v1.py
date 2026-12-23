"""Idea log figures against hand-worked numbers, and the refusals of an idea."""

import random
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from uuid import uuid4

from trade_platform.personal_idea_log_v1 import (
    Idea,
    IdeaContent,
    IdeaRevision,
    days_written_late,
    idea_against_benchmark,
    idea_move,
    idea_statistics_v1,
    is_overdue,
)
from trade_platform.personal_revision_log_v1 import RevisionError

BASE = IdeaContent(
    instrument_name="ABC", currency="USD", direction="UP", start_date=date(2026, 1, 5), start_price=Decimal(100), expires_on=date(2026, 3, 31),
    thesis="Margins recover", evidence="Annual report, page 12", risks="Demand falls", invalidation="Margin below 20 %",
    benchmark_name="Index", benchmark_start=Decimal(5000))
END = {"end_date": date(2026, 3, 31), "end_price": Decimal(110), "end_reason": "EXPIRED", "benchmark_end": Decimal(5250)}


def idea(content: IdeaContent, first: IdeaContent | None = None, *, written: date | None = None) -> Idea:
    identifier, first = uuid4(), first or content
    at = datetime.combine(written or first.start_date, datetime.min.time(), tzinfo=UTC)
    return Idea(IdeaRevision(identifier, 2, "CLOSED" if content.closed else "OPEN", content, None, at),
                IdeaRevision(identifier, 1, "CLOSED" if first.closed else "OPEN", first, None, at))


class ResultTests(unittest.TestCase):
    def test_a_move_counts_in_the_expected_direction(self) -> None:
        up = replace(BASE, **END)
        self.assertEqual((idea_move(up), idea_against_benchmark(up)), (Fraction(1, 10), Fraction(1, 20)))
        down = replace(up, direction="DOWN")
        self.assertEqual((idea_move(down), idea_against_benchmark(down)), (Fraction(-1, 10), Fraction(-1, 20)))
        worthless = replace(down, end_price=Decimal(0))
        self.assertEqual(idea_move(worthless), 1)

    def test_a_right_idea_can_still_lag_the_benchmark(self) -> None:
        slow = replace(BASE, **(END | {"end_price": Decimal(102)}))
        self.assertGreater(idea_move(slow), 0)
        self.assertEqual(idea_against_benchmark(slow), Fraction(-3, 100))

    def test_missing_values_give_no_result(self) -> None:
        self.assertIsNone(idea_move(BASE))
        self.assertIsNone(idea_against_benchmark(replace(BASE, **(END | {"benchmark_end": None}))))

    def test_an_idea_is_overdue_only_after_its_last_day(self) -> None:
        self.assertFalse(is_overdue(BASE, date(2026, 3, 31)))
        self.assertTrue(is_overdue(BASE, date(2026, 4, 1)))
        self.assertFalse(is_overdue(replace(BASE, **END), date(2026, 4, 1)))


class RefusalTests(unittest.TestCase):
    def test_an_entry_that_contradicts_itself_is_refused(self) -> None:
        for change, code in (
            ({"evidence": " "}, "evidence_required"), ({"risks": ""}, "risks_required"), ({"invalidation": ""}, "invalidation_required"),
            ({"start_price": Decimal(0)}, "start_price_must_be_positive"), ({"expires_on": BASE.start_date}, "idea_must_expire_after_it_starts"),
            ({"benchmark_start": None}, "benchmark_needs_a_name_and_a_start_value"), ({"end_price": Decimal(1)}, "outcome_needs_a_date_a_price_and_a_reason"),
            ({"acted": False}, "review_needs_an_outcome"), ({"benchmark_end": Decimal(1)}, "review_needs_an_outcome"),
            (END | {"end_date": date(2026, 4, 1)}, "outcome_must_lie_between_start_and_expiry"),
            (END | {"end_date": date(2026, 1, 4)}, "outcome_must_lie_between_start_and_expiry"),
            (END | {"benchmark_name": None, "benchmark_start": None}, "benchmark_needs_a_name_and_a_start_value"),
            (END | {"end_price": Decimal(-1)}, "prices_must_not_be_negative"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(RevisionError, f"^{code}$"):
                replace(BASE, **change)

    def test_the_day_of_the_entry_limits_what_can_be_true(self) -> None:
        BASE.check(date(2026, 1, 5))
        with self.assertRaisesRegex(RevisionError, "future"):
            BASE.check(date(2026, 1, 4))
        early = replace(BASE, **(END | {"end_date": date(2026, 2, 1)}))
        with self.assertRaisesRegex(RevisionError, "idea_has_not_expired_yet"):
            early.check(date(2026, 3, 30))
        early.check(date(2026, 3, 31))
        replace(early, end_reason="INVALIDATED").check(date(2026, 2, 1))


class StatisticsTests(unittest.TestCase):
    def test_no_outcome_gives_no_figures(self) -> None:
        self.assertIsNone(idea_statistics_v1([]))
        self.assertIsNone(idea_statistics_v1([idea(BASE)]))

    def test_worked_example(self) -> None:
        right = replace(BASE, **END, acted=True)
        wrong = replace(BASE, **(END | {"end_price": Decimal(96), "end_reason": "INVALIDATED", "benchmark_end": None}), acted=False)
        flat = replace(BASE, **(END | {"end_price": Decimal(100)}))
        view = idea_statistics_v1([idea(right), idea(wrong), idea(flat), idea(BASE)])
        assert view is not None
        self.assertEqual((view.ideas, view.right, view.wrong, view.share_right), (3, 1, 1, "0.33333333"))
        self.assertEqual((view.average_move, view.average_right, view.average_wrong), ("0.02000000", "0.10000000", "-0.04000000"))
        # 0.05 and -0.05 over the two ideas with both benchmark values.
        self.assertEqual((view.average_against_benchmark, view.with_benchmark, view.better_than_benchmark), ("0.00000000", 2, 1))
        # Wilson interval for 1 of 3.
        self.assertEqual((view.share_right_low[:6], view.share_right_high[:6]), ("0.0614", "0.7923"))
        self.assertEqual([(g.name, g.ideas, g.right) for g in view.by_acted], [("ACTED", 1, 1), ("NOT_ACTED", 1, 0), (None, 1, 0)])
        self.assertEqual([(g.name, g.ideas) for g in view.by_end], [("EXPIRED", 2), ("INVALIDATED", 1)])

    def test_hindsight_is_counted(self) -> None:
        done = replace(BASE, **END)
        moved = idea(replace(done, expires_on=date(2026, 6, 30)), BASE)
        self.assertEqual(moved.changed_plan_fields, ("expires_on",))
        late = idea(done, BASE, written=date(2026, 1, 9))
        self.assertEqual((days_written_late(late), days_written_late(idea(done, BASE, written=date(2026, 1, 6)))), (4, 0))
        after = idea(done, written=date(2026, 4, 1))
        view = idea_statistics_v1([moved, late, after, idea(done, BASE)])
        assert view is not None
        self.assertEqual((view.changed_later, view.written_late), (1, 2))

    def test_figures_match_a_separate_calculation(self) -> None:
        source = random.Random(7)
        for _ in range(100):
            contents, moves = [], []
            for _ in range(source.randint(1, 25)):
                start, end = source.randint(1, 10**6), source.randint(0, 10**6)
                direction = source.choice(["UP", "DOWN"])
                contents.append(replace(
                    BASE, direction=direction, start_price=Decimal(start) / 100, benchmark_name=None, benchmark_start=None, end_price=Decimal(end) / 100,
                    end_date=BASE.start_date + timedelta(days=source.randint(0, 80)), end_reason="STOPPED_EARLY", acted=source.choice([True, False, None])))
                moves.append(Fraction(end - start, start) * (1 if direction == "UP" else -1))
            view = idea_statistics_v1([idea(c) for c in contents])
            assert view is not None
            self.assertEqual((view.right, view.wrong), (sum(m > 0 for m in moves), sum(m < 0 for m in moves)))
            self.assertLessEqual(abs(Fraction(view.average_move) - sum(moves) / len(moves)), Fraction(1, 2 * 10**8))
            self.assertEqual(sum(g.ideas for g in view.by_acted), view.ideas)
            self.assertEqual((view.average_against_benchmark, view.with_benchmark), (None, 0))


if __name__ == "__main__":
    unittest.main()
