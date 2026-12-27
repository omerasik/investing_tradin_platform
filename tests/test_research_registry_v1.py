import json
import multiprocessing
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from trade_platform import research_registry_v1 as rr

BEGUN = datetime(2026, 12, 1, tzinfo=UTC)
NOW = datetime(2026, 12, 27, tzinfo=UTC)


def day(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def use(experiment, start="2029-02-01", stop="2029-04-01", purpose="EVALUATED", instrument="BTCUSDT", kind="fixed-rule-trial-v1"):
    return rr.UseV1(experiment, kind, instrument, day(start), day(stop), purpose)


def _write_many(path, worker, count):
    registry = rr.ResearchRegistryV1(Path(path), now=BEGUN)
    for k in range(count):
        one = use(f"worker-{worker}-{k}", "2029-05-01", "2029-06-01")
        registry.record(one, now=NOW)
        registry.count(one, "round-1", k, now=NOW)


def _die_inside_a_write(path):
    import os

    registry = rr.ResearchRegistryV1(Path(path), now=BEGUN)
    with registry._open() as db:
        db.execute("INSERT INTO use (use_id, experiment, kind, instrument, start_at, stop_at, purpose, provenance, dataset, note, recorded_at, standing) "
                   "VALUES ('half', 'x', 'k', 'crypto-perpetual:BTC-USDT', '2029-01-01', '2029-02-01', 'EVALUATED', 'RECORDED', NULL, '', '', '{}')")
        os._exit(3)  # the process ends in the middle of the transaction


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "registry.sqlite"
        self.registry = rr.ResearchRegistryV1(self.path, now=BEGUN)

    def tearDown(self):
        self.folder.cleanup()

    def test_each_use_counts_for_the_next_and_the_level_follows_the_ordinal(self):
        first = self.registry.standing("BTCUSDT", day("2029-02-01"), day("2029-04-01"))
        self.assertEqual((first.standing, first.ordinal, first.level(0.1)), ("UNUSED", 1, 0.05))
        self.assertEqual(self.registry.record(use("a"), now=NOW).standing, "UNUSED")
        self.registry.count(use("a"), "documented", 7, now=NOW)
        # The same economic instrument under the name of another provider, a later part of the time.
        second = self.registry.record(use("b", "2029-03-01", "2029-05-01", instrument="binance-um:BTCUSDT"), now=NOW)
        self.assertEqual((second.standing, second.ordinal, second.experiments, second.evaluations), ("USED", 2, 1, 7))
        self.assertAlmostEqual(second.level(0.1), 0.1 / 6)
        self.assertEqual(second.uses[0]["overlap"], round(31 / 61, 6))  # a partial overlap is counted and measured
        third = self.registry.standing("bybit-linear:BTCUSDT", day("2029-03-15"), day("2029-03-20"))
        self.assertEqual((third.standing, third.ordinal), ("USED", 3))
        # An experiment does not count against itself, and another market is another history.
        self.assertEqual(self.registry.standing("BTCUSDT", day("2029-02-01"), day("2029-04-01"), experiment="a").ordinal, 2)
        self.assertEqual(self.registry.standing("ETHUSDT", day("2029-02-01"), day("2029-04-01")).standing, "UNUSED")
        # Time that touches without overlap is not used: periods are half-open.
        self.assertEqual(self.registry.standing("BTCUSDT", day("2029-05-01"), day("2029-06-01")).standing, "UNUSED")

    def test_searched_time_confirms_nothing_and_fetching_is_no_use(self):
        self.registry.record(use("fetch", purpose="ACQUIRED"), now=NOW)
        self.assertEqual(self.registry.standing("BTCUSDT", day("2029-02-01"), day("2029-04-01")).standing, "UNUSED")
        self.registry.record(use("search", "2029-03-01", "2029-03-02", purpose="SEARCHED", kind="auto-search-v1"), now=NOW)
        found = self.registry.standing("BTC-USDT-PERP", day("2029-02-01"), day("2029-04-01"))
        self.assertEqual((found.standing, found.ordinal, found.level(0.1)), ("SEARCHED", None, None))

    def test_time_before_the_register_is_unknown_until_attested_and_reserved_time_is_never_used(self):
        before = self.registry.standing("BTCUSDT", day("2026-05-01"), day("2026-06-15"))
        self.assertEqual((before.standing, before.level(0.1)), ("UNKNOWN", None))
        self.registry.attest_untouched("BTCUSDT", day("2026-05-01"), BEGUN, statement="never fetched", source="owner", now=NOW)
        self.assertEqual(self.registry.standing("BTCUSDT", day("2026-05-01"), day("2026-06-15")).standing, "UNUSED")
        self.assertEqual(self.registry.standing("BTCUSDT", day("2026-04-01"), day("2026-06-15")).standing, "UNKNOWN")  # a gap stays unknown
        self.registry.record(use("old", "2026-05-02", "2026-05-03"), now=NOW)
        with self.assertRaises(rr.RegistryError) as caught:
            self.registry.attest_untouched("BTCUSDT", day("2026-05-01"), day("2026-05-05"), statement="x", source="y", now=NOW)
        self.assertEqual(caught.exception.code, "time_with_uses_cannot_be_untouched")
        rr.record_documented_v1(self.registry, now=NOW)
        kept = self.registry.standing("bybit-linear:ETHUSDT", day("2026-09-01"), day("2026-10-01"))
        self.assertEqual((kept.standing, kept.level(0.1)), ("RESERVED", None))
        with self.assertRaises(rr.RegistryError) as caught:
            self.registry.record(use("peek", "2026-12-30", "2027-01-02", instrument="ETHUSDT"), now=NOW)
        self.assertEqual(caught.exception.code, "time_is_reserved")
        self.registry.record(use("fetch", "2026-12-30", "2027-01-02", instrument="ETHUSDT", purpose="ACQUIRED"), now=NOW)
        self.assertEqual(rr.strictest_v1(rr.standings_v1(self.registry, ["ETHUSDT", "BTCUSDT"], day("2026-12-01"), day("2027-02-01"))).standing, "RESERVED")

    def test_an_independent_use_is_checked_where_it_is_recorded(self):
        self.assertEqual(self.registry.standing("BTCUSDT", day("2029-02-01"), day("2029-04-01")).standing, "UNUSED")  # checked first ...
        self.registry.record(use("search", "2029-03-01", "2029-03-02", purpose="SEARCHED", kind="auto-search-v1"), now=NOW)  # ... meanwhile
        for purpose in ("EVALUATED", "CONFIRMED"):
            with self.assertRaises(rr.RegistryError) as caught:
                self.registry.record(use("test", purpose=purpose), now=NOW, independent=True)
            self.assertEqual(caught.exception.code, "time_was_searched")
        self.assertEqual([one["experiment"] for one in self.registry.uses()], ["search"])  # the refused test left nothing
        with self.assertRaises(rr.RegistryError) as caught:
            self.registry.record(use("test", "2026-05-01", "2026-06-01"), now=NOW, independent=True)
        self.assertEqual(caught.exception.code, "time_history_unknown")
        self.assertEqual(self.registry.record(use("test", "2029-06-01", "2029-07-01"), now=NOW, independent=True).standing, "UNUSED")

    def test_every_register_keeps_the_holdout_and_names_only_known_markets(self):
        with tempfile.TemporaryDirectory() as folder:
            fresh = rr.ResearchRegistryV1(Path(folder) / "fresh.sqlite", now=datetime(2020, 1, 1, tzinfo=UTC))
            self.assertEqual(fresh.standing("SOLUSDT", day("2026-09-01"), day("2026-09-02")).standing, "RESERVED")
            with self.assertRaises(rr.RegistryError) as caught:
                fresh.add_alias("okx:BTC-USDT-SWAP", "okx:BTC-USDT-SWAP")
            self.assertEqual(caught.exception.code, "instrument_unknown")
            fresh.add_alias("okx:BTC-USDT-SWAP", fresh.instrument("BTCUSDT"))
            self.assertEqual(fresh.instrument("okx:btc-usdt-swap"), fresh.instrument("bybit-linear:BTCUSDT"))

    def test_a_merge_never_makes_unknown_time_known_and_every_imported_row_is_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            early = rr.ResearchRegistryV1(Path(folder) / "early.sqlite", now=datetime(2026, 1, 1, tzinfo=UTC))
            late = rr.ResearchRegistryV1(Path(folder) / "late.sqlite", now=datetime(2026, 6, 1, tzinfo=UTC))
            early.record(use("x", "2026-03-01", "2026-04-01", instrument="SOLUSDT"), now=NOW)
            late.record(use("y", "2026-07-01", "2026-08-01", instrument="SOLUSDT"), now=NOW)
            self.assertEqual(late.standing("ETHUSDT", day("2026-02-01"), day("2026-03-01")).standing, "UNKNOWN")
            rr.import_registry_v1(early, rr.export_registry_v1(late), now=NOW)
            self.assertEqual(early.complete_since, datetime(2026, 6, 1, tzinfo=UTC))
            self.assertEqual(early.standing("ETHUSDT", day("2026-02-01"), day("2026-03-01")).standing, "UNKNOWN")
            # Rows that could not have been recorded here are refused, all of them with everything else.
            good = rr.export_registry_v1(late)
            for change in ("purpose", "window", "use_id"):
                body = json.loads(json.dumps(good))
                body.pop("content_hash")
                row = body["tables"]["use"][0]
                if change == "purpose":
                    row[6] = "evaluated"
                elif change == "use_id":
                    row[0] = "0" * 64
                else:
                    row[4], row[5] = "2026-09-01T00:00:00+00:00", "2026-09-02T00:00:00+00:00"
                    row[0] = rr._hash({"experiment": row[1], "instrument": row[3], "window": [row[4], row[5]], "purpose": row[6]})
                body["content_hash"] = rr._hash(body)
                empty = rr.ResearchRegistryV1(Path(folder) / f"{change}.sqlite", now=NOW)
                with self.assertRaises(rr.RegistryError):
                    rr.import_registry_v1(empty, body, now=NOW)
                self.assertEqual((empty.uses(), empty.complete_since), ([], NOW))

    def test_unknown_names_and_empty_times_are_refused(self):
        for given, code in ((use("a", instrument="DOGEUSDT"), "instrument_unknown"), (use("a", "2029-02-01", "2029-02-01"), "window_is_empty"),
                            (use("a", purpose="LOOKED"), "use_unknown")):
            with self.assertRaises(rr.RegistryError) as caught:
                self.registry.record(given, now=NOW)
            self.assertEqual(caught.exception.code, code)
        with self.assertRaises(rr.RegistryError):
            self.registry.add_alias("BTCUSDT", "crypto-perpetual:ETH-USDT")
        self.registry.add_alias("okx-swap:BTC-USDT-SWAP", "crypto-perpetual:BTC-USDT")
        self.assertEqual(self.registry.instrument("OKX-SWAP:btc-usdt-swap"), "crypto-perpetual:BTC-USDT")
        with self.assertRaises(rr.RegistryError) as caught:
            self.registry.record(rr.UseV1("a", "k", "BTCUSDT", datetime(2029, 1, 1), datetime(2029, 2, 1), "EVALUATED"), now=NOW)
        self.assertEqual(caught.exception.code, "time_without_zone")

    def test_the_same_record_again_changes_nothing_and_another_under_its_identity_is_kept_as_a_conflict(self):
        first = self.registry.record(use("a"), now=NOW)
        self.registry.record(use("b"), now=NOW)
        again = self.registry.record(use("a"), now=NOW + timedelta(days=1))
        self.assertEqual((again.standing, again.ordinal), (first.standing, first.ordinal))  # its standing when it was first recorded
        self.registry.count(use("a"), "round-1", 5, now=NOW)
        self.registry.count(use("a"), "round-1", 5, now=NOW)
        with self.assertRaises(rr.RegistryError) as caught:
            self.registry.count(use("a"), "round-1", 6, now=NOW)
        self.assertEqual(caught.exception.code, "count_conflicts_with_the_record")
        with self.assertRaises(rr.RegistryError) as caught:
            self.registry.record(use("a", kind="auto-search-v1"), now=NOW)
        self.assertEqual(caught.exception.code, "use_conflicts_with_the_record")
        with self.assertRaises(rr.RegistryError):
            self.registry.count(use("never"), "round-1", 1, now=NOW)
        uses = self.registry.uses()
        self.assertEqual([(row["experiment"], row["kind"], row["evaluations"]) for row in uses], [("a", "fixed-rule-trial-v1", 5), ("b", "fixed-rule-trial-v1", None)])
        self.assertEqual([row["what"] for row in self.registry.conflicts()], ["count", "use"])

    def test_writers_at_the_same_time_lose_nothing_and_an_interrupted_write_leaves_nothing(self):
        context = multiprocessing.get_context("spawn")
        workers = [context.Process(target=_write_many, args=(str(self.path), worker, 15)) for worker in range(4)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(120)
        self.assertEqual([worker.exitcode for worker in workers], [0, 0, 0, 0])
        dying = context.Process(target=_die_inside_a_write, args=(str(self.path),))
        dying.start()
        dying.join(120)
        self.assertEqual(dying.exitcode, 3)
        uses = self.registry.uses()
        self.assertEqual(len(uses), 60)
        self.assertEqual(sum(row["evaluations"] for row in uses), 4 * sum(range(15)))
        self.assertNotIn("x", {row["experiment"] for row in uses})
        last = self.registry.standing("BTCUSDT", day("2029-05-01"), day("2029-06-01"))
        self.assertEqual((last.standing, last.ordinal), ("USED", 61))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_a_new_register_cannot_reset_the_history_and_an_import_restores_it_once(self):
        rr.record_documented_v1(self.registry, now=NOW)
        self.registry.record(use("a"), now=NOW)
        self.registry.count(use("a"), "documented", 3, now=NOW)
        exported = rr.export_registry_v1(self.registry)
        # The file is lost and a new one begun: what lies before it is unknown, never unused.
        lost = rr.ResearchRegistryV1(Path(self.folder.name) / "new" / "registry.sqlite", now=datetime(2030, 1, 1, tzinfo=UTC))
        self.assertEqual(lost.standing("BTCUSDT", day("2029-02-01"), day("2029-04-01")).standing, "UNKNOWN")
        self.assertEqual(lost.standing("BTCUSDT", day("2023-05-08"), day("2024-08-22")).standing, "UNKNOWN")
        added = rr.import_registry_v1(lost, json.loads(json.dumps(exported)), now=NOW)
        self.assertEqual(added["uses"], len(rr.DOCUMENTED_V1) + 1)
        restored = lost.standing("BTCUSDT", day("2029-02-01"), day("2029-04-01"))
        self.assertEqual((restored.standing, restored.ordinal, restored.evaluations), ("USED", 2, 3))
        self.assertEqual(lost.complete_since, BEGUN)
        self.assertEqual(rr.import_registry_v1(lost, exported, now=NOW), {"uses": 0, "counts": 0, "attestations": 0, "reservations": 0, "aliases": 0})
        self.assertEqual(rr.export_registry_v1(lost)["tables"]["use"], exported["tables"]["use"])
        # The documented history: the search window of the first campaigns was searched, the forward tracking is a use.
        self.assertEqual(lost.standing("ETHUSDT", day("2022-01-01"), day("2022-02-01")).standing, "UNKNOWN")
        tracked = lost.standing("ETHUSDT", day("2027-03-01"), day("2027-04-01"))
        self.assertEqual((tracked.standing, tracked.ordinal, tracked.uses[0]["purpose"]), ("USED", 2, "TRACKED"))

    def test_a_damaged_or_conflicting_export_adds_nothing(self):
        self.registry.record(use("a"), now=NOW)
        exported = rr.export_registry_v1(self.registry)
        damaged = json.loads(json.dumps(exported))
        damaged["tables"]["use"][0][2] = "another-engine"
        other = rr.ResearchRegistryV1(Path(self.folder.name) / "other.sqlite", now=BEGUN)
        with self.assertRaises(rr.RegistryError) as caught:
            rr.import_registry_v1(other, damaged, now=NOW)
        self.assertEqual(caught.exception.code, "export_damaged")
        # The same identity with another engine, and the export sealed again: refused as a whole, recorded for a person.
        other.record(use("b"), now=NOW)
        body = {key: value for key, value in damaged.items() if key != "content_hash"}
        resealed = {**body, "content_hash": rr._hash(body)}
        self.registry.record(use("c"), now=NOW)
        conflicting = rr.export_registry_v1(self.registry)
        conflicting["tables"]["use"] = [*resealed["tables"]["use"], *[row for row in conflicting["tables"]["use"] if row[1] == "c"]]
        conflicting = {**conflicting, "content_hash": rr._hash({key: value for key, value in conflicting.items() if key != "content_hash"})}
        rr.import_registry_v1(other, resealed, now=NOW)  # "a" with another engine is new there
        with self.assertRaises(rr.RegistryError) as caught:
            rr.import_registry_v1(self.registry, conflicting, now=NOW)
        self.assertEqual(caught.exception.code, "use_conflicts_with_the_record")
        self.assertEqual({row["experiment"] for row in self.registry.uses()}, {"a", "c"})
        self.assertEqual(self.registry.uses()[0]["kind"], "fixed-rule-trial-v1")
        self.assertEqual(len(self.registry.conflicts()), 1)

    def test_documented_history_is_recorded_once(self):
        self.assertEqual(rr.record_documented_v1(self.registry, now=NOW), len(rr.DOCUMENTED_V1))
        rr.record_documented_v1(self.registry, now=NOW)
        uses = self.registry.uses()
        self.assertEqual(len(uses), len(rr.DOCUMENTED_V1))
        self.assertEqual({row["provenance"] for row in uses}, {"DOCUMENTED"})
        self.assertEqual(sum(row["evaluations"] or 0 for row in uses if row["kind"] == "alpha-discovery-v1"), 3 * 407_856)
        self.assertEqual(len(self.registry.reservations()), 3)


if __name__ == "__main__":
    unittest.main()
