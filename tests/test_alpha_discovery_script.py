"""The command line of the discovery engine: reads every page of a recorded window, and knows no cost or gate by itself."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from tests import test_binance_vision_um_history_v1 as fixtures
from tests import test_instrument_chart_v1 as chart_fixtures
from trade_platform.alpha_discovery_v1 import AlphaDiscoveryError
from trade_platform.research_data_plane_v1 import ResearchFrameStoreV1
from trade_platform.research_registry_v1 import ResearchRegistryV1, record_documented_v1

HAS_ANALYTICS = importlib.util.find_spec("numba") is not None
if HAS_ANALYTICS:
    from scripts import alpha_discovery

ASSUMPTIONS = ["--validation-percent", "30", "--fee-percent", "0.05", "--half-spread-percent", "0.01", "--slippage-percent", "0.02",
               "--long-carry", "0", "--short-carry", "0", "--alpha", "0.1", "--minimum-trades", "10", "--maximum-overfit", "0.5",
               "--minimum-neighbours", "0.5", "--cost-stress", "2"]


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class ScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        rows = [chart_fixtures._row(chart_fixtures.START + timedelta(minutes=m), (m * 7) % 11) for m in range(900)]
        self.series = chart_fixtures._write_window(
            ResearchFrameStoreV1(self.root), "BTCUSDT", "2026-08-01", "2026-08-01", rows)["bar_frame_manifest_hash"]
        # A register that has known every use since 2020; the script adds the documented history to it.
        self.registry = self.root / "registry.sqlite"
        ResearchRegistryV1(self.registry, now=datetime(2020, 1, 1, tzinfo=UTC))
        self.shared = ["--registry", str(self.registry)]
        # The invented prices carry a real market name on days that the documented history marks as searched; that refusal is
        # tested on its own below, the rest of the command line here.
        documented = patch.object(alpha_discovery, "record_documented_v1", lambda registry, now: 0)
        documented.start()
        self.addCleanup(documented.stop)

    def test_all_pages_are_read_once_and_in_order(self) -> None:
        with patch.object(alpha_discovery, "MAX_CHART_CANDLES_V1", 70):
            bars, market, incomplete = alpha_discovery.read_bars(self.root, self.series, "1m")
        self.assertEqual(incomplete, 0)
        self.assertEqual((bars.size, market, bars.open_at[0]), (900, "BTCUSDT", chart_fixtures.START))
        self.assertEqual(bars.open[:3], (Decimal(100), Decimal(107), Decimal(103)))

    def test_a_campaign_on_a_recorded_window(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            alpha_discovery.main(["run", "--research-root", str(self.root), "--series", self.series, "--timeframe", "1m", "--ledger",
                                  str(self.root / "l.sqlite"), "--new-ledger", "--variants", "2", "--workers", "1", *self.shared, *ASSUMPTIONS])
        report = json.loads(output.getvalue())
        self.assertEqual((report["data"], report["authority"], report["market"]), ("RECORDED", "RESEARCH_ONLY", "BTCUSDT"))

    def test_a_missing_ledger_is_never_begun_silently(self) -> None:
        ledger = self.root / "l.sqlite"
        command = ["run", "--research-root", str(self.root), "--series", self.series, "--timeframe", "1m", "--ledger", str(ledger),
                   "--variants", "2", "--workers", "1", *self.shared, *ASSUMPTIONS]
        with self.assertRaisesRegex(SystemExit, "There is no ledger"):
            alpha_discovery.main(command)
        self.assertFalse(ledger.exists())
        with contextlib.redirect_stdout(io.StringIO()):
            alpha_discovery.main([*command, "--new-ledger"])
            alpha_discovery.main(command)

    def test_a_funding_file_replaces_the_flat_rate(self) -> None:
        good = "at,rate,price,interval_seconds\n" + "".join(
            f"{(chart_fixtures.START + timedelta(hours=h)).isoformat()},0.0001,100,3600\n" for h in range(16))
        path, report = self.root / "funding.csv", self.root / "report.json"
        command = ["run", "--research-root", str(self.root), "--series", self.series, "--timeframe", "1m", "--ledger", str(self.root / "l.sqlite"), "--new-ledger",
                   "--variants", "2", "--workers", "1", "--funding", str(path), "--report", str(report), *self.shared, *ASSUMPTIONS]
        path.write_text(good, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            alpha_discovery.main(command)
        self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["declaration"]["funding"], alpha_discovery.read_funding(path).content_hash)
        lines = good.splitlines(keepends=True)
        for wrong, message in (("".join(lines[:5] + lines[6:]), "missing_or_out_of_order"), ("".join(lines[:5]), "funding_ends_before"),
                               (good.replace("rate", "fee", 1), "needs the columns"), (good.replace("0.0001", "x", 1), "cannot be used"),
                               (lines[0], "no_funding_records"), (lines[0] + "2026-08-01T00:00:00+00:00\n", "cannot be used")):
            path.write_text(wrong, encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, message):
                alpha_discovery.main(command)
        path.write_text(good, encoding="utf-8")
        at = command.index("--long-carry") + 1
        with self.assertRaisesRegex(SystemExit, "holding_cost_counted_twice"):
            alpha_discovery.main([*command[:at], "1", *command[at + 1:]])

    def test_stored_binance_files_bring_their_own_funding(self) -> None:
        binance = self.root / "binance"
        fixtures.store(binance, date(2026, 6, 1), date(2026, 7, 1))
        report, months = self.root / "report.json", ["--symbol", "BTCUSDT", "--first", "2026-06", "--last", "2026-07"]
        command = ["run", "--binance-root", str(binance), *months, "--timeframe", "1h", "--ledger", str(self.root / "l.sqlite"), "--new-ledger",
                   "--variants", "2", "--workers", "1", "--report", str(report), *self.shared, *ASSUMPTIONS]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            alpha_discovery.main(command)
        with contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()):
            alpha_discovery.main([*command[:-len(ASSUMPTIONS) - 2], "--declare-only", "--ledger", str(self.root / "none.sqlite"), *ASSUMPTIONS])
        self.assertFalse((self.root / "none.sqlite").exists())
        found = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(json.loads(output.getvalue())["campaign_hash"], found["campaign_hash"])
        self.assertEqual((found["market"], found["data"], found["authority"]), ("BTCUSDT perpetual, Binance", "RECORDED", "RESEARCH_ONLY"))
        self.assertEqual(found["declaration"]["funding"], fixtures.history(binance, date(2026, 6, 1), date(2026, 7, 1)).funding.content_hash)
        for wrong in ([*command, "--funding", "x.csv"], [*command, "--series", "x"], [*command, "--research-root", "x"], [c for c in command if c not in months[:2]]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                alpha_discovery.main(wrong)

    def test_a_trial_of_fixed_rules_states_its_identity_and_refuses_a_short_history(self) -> None:
        binance, ledger = self.root / "binance", self.root / "btc.sqlite"
        fixtures.store(binance, date(2026, 6, 1), date(2026, 7, 1))
        command = ["trial", "--binance-root", str(binance), "--market", "BTCUSDT", "2026-06", str(ledger), "--last", "2026-07",
                   "--first-window", "2026-06-10", "2026-06-30", "--second-window", "2026-07-01", "2026-07-30", "--fee-percent", "0.02",
                   "--half-spread-percent", "0", "--slippage-percent", "0.02", "--alpha", "0.1", "--minimum-trades", "50", "--cost-stress", "2", *self.shared]
        with contextlib.redirect_stdout(io.StringIO()) as output:
            alpha_discovery.main([*command, "--declare-only"])
        found = json.loads(output.getvalue())
        self.assertEqual((found["markets"][0][0], len(found["rules"]), found["synthetic"]), ("BTCUSDT perpetual, Binance", 5, False))
        self.assertFalse(ledger.exists())
        with contextlib.redirect_stdout(io.StringIO()) as output:
            alpha_discovery.main([*command, "--declare-only", "--risk-percent", "1"])
        self.assertEqual([key for key, _ in json.loads(output.getvalue())["rules"]],
                         ["risk-momentum-28", "risk-breakout-20-10", "risk-breakout-55-20", "risk-pullback-70"])
        with self.assertRaisesRegex(SystemExit, "There is no ledger"):
            alpha_discovery.main(command)
        self.assertFalse(ledger.exists())
        with self.assertRaisesRegex(SystemExit, "too_short"):
            alpha_discovery.main([*command, "--new-ledger"])
        with self.assertRaisesRegex(SystemExit, "each market once"):
            alpha_discovery.main([*command, "--market", "BTCUSDT", "2026-06", "other.sqlite"])

    def test_the_shared_register_refuses_a_validation_on_searched_or_unknown_time(self) -> None:
        command = ["run", "--research-root", str(self.root), "--series", self.series, "--timeframe", "1m", "--ledger", str(self.root / "l.sqlite"),
                   "--new-ledger", "--variants", "2", "--workers", "1", *ASSUMPTIONS]
        with self.assertRaisesRegex(SystemExit, "--registry"):
            alpha_discovery.main(command)
        with self.assertRaisesRegex(SystemExit, "There is no register"):
            alpha_discovery.main([*command, "--registry", str(self.root / "none.sqlite")])
        self.assertFalse((self.root / "none.sqlite").exists())
        # A new register knows nothing before today: the validation of a window in the past is refused.
        with self.assertRaisesRegex(AlphaDiscoveryError, "window_history_unknown"):
            alpha_discovery.main([*command, "--registry", str(self.root / "new.sqlite"), "--new-registry"])
        # The documented history: these days of BTCUSDT were looked at by earlier studies.
        with patch.object(alpha_discovery, "record_documented_v1", record_documented_v1), self.assertRaisesRegex(AlphaDiscoveryError, "searched"):
            alpha_discovery.main([*command, *self.shared])
        uses = ResearchRegistryV1(self.registry, now=datetime.now(UTC)).uses()
        self.assertIn(("alpha-discovery-v1", "SEARCHED"), {(row["kind"], row["purpose"]) for row in uses})

    def test_a_negative_fee_is_refused(self) -> None:
        wrong = [{"0.05": "-0.05"}.get(value, value) for value in ASSUMPTIONS]
        with self.assertRaisesRegex(SystemExit, "Fee must not be negative"):
            alpha_discovery.main(["run", "--research-root", str(self.root), "--series", self.series, "--timeframe", "1m",
                                  "--ledger", str(self.root / "l.sqlite"), *wrong])

    def test_costs_and_gates_are_required(self) -> None:
        for name in ("--fee-percent", "--alpha", "--cost-stress"):
            at = ASSUMPTIONS.index(name)
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as error:
                alpha_discovery.main(["run", "--research-root", ".", "--series", "x", "--timeframe", "1h", "--ledger", "l",
                                      *ASSUMPTIONS[:at], *ASSUMPTIONS[at + 2:]])
            self.assertIn(name, error.getvalue())


if __name__ == "__main__":
    unittest.main()
