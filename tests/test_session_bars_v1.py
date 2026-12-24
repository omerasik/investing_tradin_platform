"""Shares on the sessions of their exchange: what a holder received, what a calendar changes, and what is refused."""

from __future__ import annotations

import random
import unittest
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from tests.rule_strategy_fixtures import costs, document
from tests.test_multi_market_engine_v1 import pair, rotation
from trade_platform.corporate_actions import CorporateAction, CorporateActionType
from trade_platform.multi_market_engine_v1 import (
    CHOSEN_AS_KNOWN_THEN,
    LIMITATIONS_V1,
    MarketV1,
    decide_v1,
    equal_parts_v1,
    market_panel_v1,
    parse_multi_market_strategy_v1,
    run_multi_market_v1,
    trade_targets_v1,
)
from trade_platform.rule_strategy_engine_v1 import (
    RuleStrategyEngineError,
    measures_v1,
    run_rule_strategy_v1,
)
from trade_platform.rule_strategy_v1 import parse_rule_strategy_v1
from trade_platform.session_bars_v1 import (
    SESSION_LIMITATIONS_V1,
    SessionCalendarV1,
    SessionPriceV1,
    session_bars_v1,
)

D = Decimal
SPLIT, DIVIDEND, END = CorporateActionType.SPLIT, CorporateActionType.CASH_DIVIDEND, CorporateActionType.DELISTING


def weekdays(count: int) -> SessionCalendarV1:
    """Monday to Friday from Monday, 1 January 2024, without a holiday, 14:30 to 21:00 UTC."""
    days = [datetime(2024, 1, 1, tzinfo=UTC) + timedelta(days=i) for i in range(count * 7 // 5 + 7)]
    days = [day for day in days if day.weekday() < 5][:count]
    return SessionCalendarV1(tuple((datetime.combine(day, time(14, 30), UTC), datetime.combine(day, time(21), UTC)) for day in days))


def price(calendar: SessionCalendarV1, index: int, opened: str, close: str) -> SessionPriceV1:
    o, c = D(opened), D(close)
    return SessionPriceV1(calendar.sessions[index][0], o, max(o, c), min(o, c), c, D(100))


def action(calendar: SessionCalendarV1, index: int, kind: CorporateActionType, value: str, **changes: Any) -> CorporateAction:
    """In force from midnight before session ``index``."""
    at = calendar.sessions[index][0].replace(hour=0, minute=0)
    names = {SPLIT: {"ratio": D(value)}, DIVIDEND: {"amount_per_share": D(value), "currency": "USD"}, END: {"cash_out_price": D(value), "currency": "USD"}}
    return CorporateAction("X", kind, at, at, at, "fixture", f"{kind}-{index}", **{**names[kind], **changes})


def first_open(calendar: SessionCalendarV1, index: int) -> datetime:
    return calendar.sessions[index][0]


def walk(calendar: SessionCalendarV1, seed: int) -> list[SessionPriceV1]:
    rng, last, out = random.Random(seed), 100.0, []
    for index in range(len(calendar.sessions)):
        opened, last = last * (1 + rng.gauss(0, 0.004)), last * (1 + rng.gauss(0, 0.02))
        out.append(price(calendar, index, f"{opened:.2f}", f"{last:.2f}"))
    return out


class SessionBarsTests(unittest.TestCase):
    def test_a_split_and_a_dividend_by_hand(self) -> None:
        days = weekdays(4)
        prices = [price(days, 0, "100", "100"), price(days, 1, "50", "60"), price(days, 2, "57", "57"), price(days, 3, "57", "38")]
        bars = session_bars_v1(days, prices, [action(days, 1, SPLIT, "2"), action(days, 2, DIVIDEND, "3")], currency="USD")
        # One share becomes two; 2 x 3 USD buy 6 / 57 more shares at the open without the dividend.
        self.assertEqual([round(value, 20) for value in bars.open], [D(100), D(100), D(120), D(120)])
        self.assertEqual([round(value, 20) for value in bars.close], [D(100), D(120), D(120), D(80)])
        self.assertEqual(bars.volume, (D(100), D(50), D(50), D(50)))
        self.assertEqual((bars.run_start, bars.close_at[0]), ((0, 0, 0, 0), days.sessions[0][1]))

    def test_the_series_is_worth_what_a_holder_has(self) -> None:
        days = weekdays(60)
        prices, actions = walk(days, 1), []
        for index, ratio in ((20, "4"), (41, "0.1")):  # a split and a reverse split, in the prices as well
            actions.append(action(days, index, SPLIT, ratio))
            prices[index:] = [SessionPriceV1(p.opened, *(v / D(ratio) for v in (p.open, p.high, p.low, p.close)), p.volume) for p in prices[index:]]
        actions += [action(days, index, DIVIDEND, "0.75") for index in (10, 30, 50)]
        bars, shares = session_bars_v1(days, prices, reversed(actions), currency="USD"), D(1)
        by_day = {item.effective_at.date(): item for item in actions}
        for index, item in enumerate(prices):
            now = by_day.get(item.opened.date())
            if now is not None:
                shares = shares * now.ratio if now.ratio else shares + shares * (now.amount_per_share or 0) / item.open
            for column, value in ((bars.open, item.open), (bars.high, item.high), (bars.low, item.low), (bars.close, item.close)):
                self.assertAlmostEqual(column[index], value * shares, 18)
        # What happens later never changes an earlier bar.
        early = [item for item in actions if item.effective_at < days.sessions[35][0]]
        cut = SessionCalendarV1(days.sessions[:35])
        self.assertEqual(session_bars_v1(cut, prices[:35], early, currency="USD").close, bars.close[:35])

    def test_a_special_dividend_next_to_the_regular_one(self) -> None:
        days = weekdays(4)
        prices = [price(days, index, "10", "10") for index in range(4)]
        two = session_bars_v1(days, prices, [action(days, 2, DIVIDEND, "1"), action(days, 2, DIVIDEND, "1.5")], currency="USD")
        self.assertEqual(two.close, (D(10), D(10), D("12.5"), D("12.5")))

    def test_only_a_missing_session_is_a_hole(self) -> None:
        days = weekdays(15)
        prices = [item for index, item in enumerate(walk(days, 2)) if index != 7]
        self.assertEqual(session_bars_v1(days, prices, currency="USD").run_start, (0,) * 7 + (7,) * 7)
        self.assertAlmostEqual(weekdays(261).bars_per_year, D(261), 0)

    def test_the_end_of_a_listing(self) -> None:
        days = weekdays(6)
        prices = [price(days, index, "10", "10") for index in range(4)]
        paid = session_bars_v1(days, prices, [action(days, 4, END, "2.5")], currency="USD")
        self.assertEqual((paid.open[-1], paid.high[-1], paid.low[-1], paid.close[-1], paid.size), (D(10), D(10), D("2.5"), D("2.5"), 5))
        self.assertEqual(paid.open_at[-1], days.sessions[4][0])
        # A payment weeks after the last price is not a hole that lets a holder out at the last price.
        self.assertEqual(session_bars_v1(days, prices[:3], [action(days, 5, END, "2.5")], currency="USD").open_at[-1], days.sessions[3][0])
        # A takeover above the last price, after one share has become two.
        bought = session_bars_v1(days, prices, [action(days, 0, SPLIT, "9"), action(days, 2, SPLIT, "1.5"), action(days, 4, END, "12")], currency="USD")
        self.assertEqual((bought.open[-1], bought.high[-1], bought.low[-1], bought.close[-1]), (D(15), D(18), D(15), D(18)))
        nothing = session_bars_v1(days, prices, [action(days, 4, END, "0")], currency="USD")
        self.assertEqual(nothing.close[-1], D("0.0000001"))

    def test_refusals(self) -> None:
        days = weekdays(6)
        full = [price(days, index, "10", "10") for index in range(6)]
        jump = [*full[:3], *(price(days, index, "5", "5") for index in range(3, 6))]
        for prices, actions, code in (
            (full[:4], [], "prices_stop_without_a_reason"), (full, [action(days, 5, END, "1")], "prices_after_the_end_of_the_listing"),
            (full[:4], [action(days, 4, END, "1"), action(days, 5, END, "1")], "two_ends"), (full[:1], [], "too_few_bars"),
            (jump, [], "unexplained_jump:2024-01-04"), ([*full[:2], full[1], *full[3:]], [], "out_of_order"),
            ([*full[:5], SessionPriceV1(full[5].opened + timedelta(days=1), *(D(10),) * 5)], [], "outside_the_calendar"),
            (full, [action(days, 2, DIVIDEND, "1", currency="EUR")], "another_currency"),
            (full, [action(days, 2, DIVIDEND, "1"), action(days, 2, SPLIT, "1.1")], "two_corporate_actions_on_one_day"),
            (full, [action(days, 2, SPLIT, "1.1"), action(days, 2, DIVIDEND, "1")], "two_corporate_actions_on_one_day"),
            (full, [action(days, 2, SPLIT, "1.1"), action(days, 2, SPLIT, "1.1")], "two_corporate_actions_on_one_day"),
            (full, [action(days, 2, SPLIT, "0")], "corporate_action_refused"), (full[:4], [action(days, 4, SPLIT, "2")], "after_the_last_price"),
            ([*full[:5], SessionPriceV1(full[5].opened, D(10), D(9), D(8), D(9), D(1))], [], "contradict"),
        ):
            with self.subTest(code), self.assertRaisesRegex(RuleStrategyEngineError, code):
                session_bars_v1(days, prices, actions, currency="USD")
        with self.assertRaisesRegex(RuleStrategyEngineError, "calendar_ends_before_the_payment"):
            late = CorporateAction("X", END, days.sessions[5][1], days.sessions[5][1], days.sessions[5][1], "fixture", "end", cash_out_price=D(1), currency="USD")
            session_bars_v1(days, full, [late], currency="USD")
        self.assertEqual(session_bars_v1(days, jump, currency="USD", confirmed_jumps=frozenset({days.sessions[3][0]})).close[-1], D(5))
        self.assertEqual(session_bars_v1(days, jump, [action(days, 3, SPLIT, "2")], currency="USD").close[-1], D(10))
        on_time = replace(action(days, 3, SPLIT, "2"), announced_at=first_open(days, 3), effective_at=first_open(days, 3), ingested_at=first_open(days, 3))
        self.assertEqual(session_bars_v1(days, jump, [on_time], currency="USD").close[-1], D(10))
        before = [action(days, 0, SPLIT, "2"), action(days, 0, DIVIDEND, "1")]  # the first price already contains them
        self.assertEqual(session_bars_v1(days, full, before, currency="USD").close, (D(10),) * 6)
        first, second = days.sessions[:2]
        for sessions, code in (((first,), "too_few"), ((second, first), "out_of_order"), ((first, (second[1], second[0])), "out_of_order"),
                               ((first, (second[0].replace(tzinfo=None), second[1])), "timezone")):
            with self.assertRaisesRegex(RuleStrategyEngineError, code):
                SessionCalendarV1(sessions)


class EngineTests(unittest.TestCase):
    def shares(self, count: int = 3, sessions: int = 80) -> tuple[SessionCalendarV1, list[MarketV1]]:
        days = weekdays(sessions)
        markets = []
        for index in range(count):
            bars = session_bars_v1(days, walk(days, index), currency="USD")
            markets.append(MarketV1(f"S{index}", bars, bars.open_at[0]))
        return days, markets

    def test_a_weekend_is_no_hole_for_one_share(self) -> None:
        _, (share, *_) = self.shares(1)
        strategy = parse_rule_strategy_v1(document(long_entry={"left": "close", "op": ">", "right": "1"}, long_exit={"left": "close", "op": "<", "right": "1"}))
        run = run_rule_strategy_v1(share.bars, strategy.resolve(strategy.point_at(0)), costs(), capital=D(1000))
        self.assertEqual((len(run.trades), run.trades[0].bars_held), (1, 79))

    def test_several_shares_on_one_calendar(self) -> None:
        days, markets = self.shares()
        with self.assertRaisesRegex(RuleStrategyEngineError, "markets_do_not_share_their_bar_times"):
            market_panel_v1(markets, chosen=CHOSEN_AS_KNOWN_THEN)
        with self.assertRaisesRegex(RuleStrategyEngineError, "markets_do_not_share_their_bar_times"):
            market_panel_v1(markets, chosen=CHOSEN_AS_KNOWN_THEN, calendar=weekdays(79))
        where = market_panel_v1(markets, chosen=CHOSEN_AS_KNOWN_THEN, calendar=days)
        self.assertEqual(where.limitations, (*LIMITATIONS_V1, *SESSION_LIMITATIONS_V1))
        strategy = parse_multi_market_strategy_v1(rotation(rebalance={"every_bars": "5", "offset_bars": "4"}))
        decided = decide_v1(where, strategy)
        self.assertEqual({where.slots[slot].weekday() for slot in decided}, {4})  # every fifth session is a Friday
        run = run_multi_market_v1(where, strategy, costs("0.1"), capital=D(1000))
        self.assertEqual((run.missed_orders, run.closed_at_holes), (0, 0))
        self.assertEqual({trade.opened_at.weekday() for trade in run.account.trades}, {0})
        self.assertEqual((run.account.times[-1], run.account.bars_per_year), (days.sessions[-1][1], days.bars_per_year))
        self.assertIsNotNone(measures_v1(run.account)["sharpe"])
        two = market_panel_v1(markets[:2], chosen=CHOSEN_AS_KNOWN_THEN, calendar=days)
        self.assertGreater(len(run_multi_market_v1(two, parse_multi_market_strategy_v1(pair(length="10", enter_at="1")), costs(), capital=D(1000)).account.trades), 4)

    def test_a_pair_looks_at_no_average_across_a_hole(self) -> None:
        days = weekdays(60)
        prices = [walk(days, seed) for seed in (1, 2)]
        for line in prices:
            del line[30]
        lines = [session_bars_v1(days, line, currency="USD") for line in prices]
        where = market_panel_v1([MarketV1(name, bars, bars.open_at[0]) for name, bars in zip("AB", lines, strict=True)],
                                chosen=CHOSEN_AS_KNOWN_THEN, calendar=days)
        decided = decide_v1(where, parse_multi_market_strategy_v1(pair(length="10", enter_at="0.01", leave_at="0")))
        # Places 30 to 38 are the first nine sessions after the hole: too few for an average of ten.
        self.assertEqual([slot for slot, parts in decided.items() if 30 <= slot < 39 and parts], [])
        self.assertTrue([slot for slot, parts in decided.items() if slot >= 39 and parts])

    def test_nights_and_weekends_cost_money(self) -> None:
        days = weekdays(8)
        flat = session_bars_v1(days, [price(days, index, "10", "10") for index in range(8)], currency="USD")
        where = market_panel_v1([MarketV1(name, flat, flat.open_at[0]) for name in "AB"], chosen=CHOSEN_AS_KNOWN_THEN, calendar=days)
        # Held from Tuesday's open: three nights, a weekend of three days, one more night and Wednesday until its close.
        run = trade_targets_v1(where, {0: {0: D(1)}}, costs(carry="36.5"), capital=D(1000), identity="t")
        paid = D(1000) * D("0.001") * (3 + 3 + 2 + D("6.5") / 24)
        self.assertAlmostEqual(run.account.trades[0].carry, paid, 9)

    def test_a_holder_bears_the_end_of_a_listing(self) -> None:
        days = weekdays(8)
        well = session_bars_v1(days, [price(days, index, "10", "10") for index in range(8)], currency="USD")
        gone = session_bars_v1(days, [price(days, index, "10", "10") for index in range(5)], [action(days, 5, END, "2")], currency="USD")
        where = market_panel_v1([MarketV1("Gone", gone, gone.open_at[0]), MarketV1("Well", well, well.open_at[0])], chosen=CHOSEN_AS_KNOWN_THEN, calendar=days)
        run = trade_targets_v1(where, {0: {0: D(1)}}, costs(), capital=D(1000), identity="t")
        self.assertEqual((run.account.equity[4], run.account.equity[5], run.account.equity[7]), (D(1000), D(200), D(200)))
        half = trade_targets_v1(where, equal_parts_v1(where, every_bars=2, offset_bars=0), costs(), capital=D(1000), identity="e")
        self.assertEqual(half.account.equity[-1], D(600))




if __name__ == "__main__":
    unittest.main()
