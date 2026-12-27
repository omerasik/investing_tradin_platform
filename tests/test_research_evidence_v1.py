import json
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from trade_platform import research_evidence_v1 as ev
from trade_platform.alpha_discovery_v1 import DiscoveryLedgerV1
from trade_platform.research_registry_v1 import (
    ResearchRegistryV1,
    UseV1,
    export_registry_v1,
    import_registry_v1,
)
from trade_platform.strategy_lab_study_v1 import identity_hash_v1

NOW = datetime(2026, 12, 27, tzinfo=UTC)


def checked(body):
    """A report as the engines write it: its schema and the hash of its content."""
    return {**body, "content_hash": sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()}


def content(path):
    if path.suffix != ".sqlite":
        return path.read_bytes()
    with closing(sqlite3.connect(path)) as db:
        return list(db.iterdump())


class _Entry:
    market, campaign_hash = "BTCUSDT", "c" * 64

    def payload(self):
        return {"market": self.market}


def working_folders(root):
    """Representative files of the engines, made by their own code where it is cheap: a registry, a ledger, reports."""
    search, campaigns, tracking = root / "auto-search", root / "campaigns", root / "forward-tracking"
    for folder in (search, campaigns, tracking, search / "prices"):
        folder.mkdir(parents=True)
    registry = ResearchRegistryV1(campaigns / "research-registry.sqlite", now=datetime(2020, 1, 1, tzinfo=UTC))
    registry.record(UseV1("c" * 64, "alpha-discovery-v1", "BTCUSDT", datetime(2028, 1, 1, tzinfo=UTC), datetime(2028, 6, 1, tzinfo=UTC), "EVALUATED"), now=NOW)
    ledger = DiscoveryLedgerV1(campaigns / "btc.sqlite")
    ledger.declare(_Entry(), NOW)
    ledger.add_chunk(_Entry(), "h", 0, b"chunk")
    trial = checked({"schema": "fixed-rule-trial-v1", "trial_hash": "t" * 64, "data": "RECORDED", "results": [{"rule": "momentum-28", "reasons": ["NOT_BETTER_THAN_LUCK"]}]})
    (campaigns / "trial.json").write_text(json.dumps(trial), encoding="utf-8")
    synthetic = checked({"schema": "alpha-discovery-v1", "campaign_hash": "s" * 64, "data": "SYNTHETIC"})
    (campaigns / "calibration.json").write_text(json.dumps(synthetic), encoding="utf-8")
    body = {"schema": "investment-trial-report-v1", "trial": "i" * 64, "verdict": "NOT_SHOWN"}
    (campaigns / "investment.json").write_text(json.dumps({**body, "content_hash": identity_hash_v1(body)}), encoding="utf-8")
    (campaigns / "registry-export.json").write_text(json.dumps(export_registry_v1(registry)), encoding="utf-8")
    with closing(sqlite3.connect(search / "search-0123456789abcdef.sqlite")) as db, db:
        for table in ("plan (plan_hash TEXT, document TEXT)", "tried (key TEXT)", "round (number INTEGER)", "state (id INTEGER)"):
            db.execute(f"CREATE TABLE {table}")
        db.execute("INSERT INTO plan VALUES ('p' || hex(randomblob(8)), '{}')")
    (search / "auto-search.json").write_text(json.dumps(checked({"schema": "auto-search-v1", "plan_hash": "q" * 64, "data": "RECORDED", "board": []})), encoding="utf-8")
    (search / "prices" / "BTCUSDT-1h-2024-08.zip").write_bytes(b"licensed prices")
    (search / "prices-complete.json").write_text("[]", encoding="utf-8")
    (search / "BTCUSDT.csv").write_text("at,price\n", encoding="utf-8")
    bad = checked({"schema": "forward-tracking-v1", "declaration_hash": "d" * 64})
    bad["p_value"] = 0.01  # changed after its hash was made
    (tracking / "forward-tracking.json").write_text(json.dumps(bad), encoding="utf-8")
    return {"auto-search": search, "campaigns": campaigns, "forward-tracking": tracking}


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.folders = working_folders(self.root / "work")
        self.vault = self.root / "vault"

    def tearDown(self):
        self.folder.cleanup()

    def collect(self):
        return ev.collect_v1(self.vault, self.folders, now=NOW, unavailable=[{"name": "P4-1 first plan, owner file", "note": "only its counts are documented"}])

    def test_every_file_is_checked_and_named_and_prices_are_never_kept(self):
        bundle = self.collect()
        kinds = {item["path"]: (item["kind"], item["provenance"]) for item in bundle["items"]}
        self.assertEqual(kinds, {
            "auto-search/auto-search.json": ("auto-search-v1", "ORIGINAL"),
            "auto-search/search-0123456789abcdef.sqlite": ("auto-search-store-v1", "ORIGINAL"),
            "campaigns/btc.sqlite": ("discovery-ledger-v1", "ORIGINAL"),
            "campaigns/calibration.json": ("alpha-discovery-v1", "SYNTHETIC_TEST"),
            "campaigns/investment.json": ("investment-trial-report-v1", "ORIGINAL"),
            "campaigns/registry-export.json": ("research-registry-export-v1", "ORIGINAL"),
            "campaigns/research-registry.sqlite": ("research-registry-v1", "ORIGINAL"),
            "campaigns/trial.json": ("fixed-rule-trial-v1", "ORIGINAL")})
        self.assertEqual({one["path"]: one["reason"] for one in bundle["left_out"]}, {
            "auto-search/BTCUSDT.csv": "provider_data", "auto-search/prices/": "provider_data",
            "auto-search/prices-complete.json": "unknown_kind", "forward-tracking/forward-tracking.json": "report_hash_is_wrong"})
        self.assertEqual(bundle["unavailable"], [{"name": "P4-1 first plan, owner file", "provenance": "PREVIOUSLY_UNAVAILABLE", "note": "only its counts are documented"}])
        self.assertEqual(next(item for item in bundle["items"] if item["kind"] == "fixed-rule-trial-v1")["experiment"], "t" * 64)
        stored = b"".join(path.read_bytes() for path in (self.vault / "objects").iterdir())
        self.assertNotIn(b"licensed prices", stored)
        self.assertTrue(ev.verify_v1(self.vault, bundle)["complete"])
        # The same files again: no new object, the same bundle.
        objects = sorted((self.vault / "objects").iterdir())
        self.assertEqual(self.collect()["items"], bundle["items"])
        self.assertEqual(sorted((self.vault / "objects").iterdir()), objects)

    def test_a_recovery_drill_on_a_clean_machine(self):
        bundle = self.collect()
        moved = self.root / "evidence.zip"
        ev.export_bundle_v1(self.vault, bundle, moved)
        originals = {path.relative_to(self.root / "work").as_posix(): content(path) for path in (self.root / "work").rglob("*") if path.is_file()}
        # The machine is gone: working folders and vault alike. Only the exported file is left.
        shutil.rmtree(self.root / "work")
        shutil.rmtree(self.vault)
        fresh, folders = self.root / "new-vault", {label: self.root / "restored" / label for label in self.folders}
        self.assertEqual(ev.import_bundle_v1(fresh, moved), {"bundle_hash": bundle["bundle_hash"], "objects_added": 8, "bundle_added": True})
        self.assertEqual(ev.import_bundle_v1(fresh, moved), {"bundle_hash": bundle["bundle_hash"], "objects_added": 0, "bundle_added": False})
        [kept] = ev.bundles_v1(fresh)
        done = ev.restore_bundle_v1(fresh, kept, folders)
        self.assertEqual(len(done["written"]), 8)
        for item in kept["items"]:
            label, _, rest = item["path"].partition("/")
            self.assertEqual(content(folders[label] / rest), originals[item["path"]])  # a database by its rows: a backup is not a byte copy
        # The restored ledger and register work, and the register's export brings every use into a new register once.
        self.assertEqual(DiscoveryLedgerV1(folders["campaigns"] / "btc.sqlite").finished_chunks(_Entry()), {("h", 0)})
        restored = ResearchRegistryV1(folders["campaigns"] / "research-registry.sqlite", now=NOW)
        self.assertEqual(restored.standing("binance-um:BTCUSDT", datetime(2028, 2, 1, tzinfo=UTC), datetime(2028, 3, 1, tzinfo=UTC)).ordinal, 2)
        empty = ResearchRegistryV1(self.root / "empty.sqlite", now=NOW)
        import_registry_v1(empty, json.loads((folders["campaigns"] / "registry-export.json").read_text()), now=NOW)
        self.assertEqual(empty.standing("BTCUSDT", datetime(2028, 2, 1, tzinfo=UTC), datetime(2028, 3, 1, tzinfo=UTC)).ordinal, 2)
        self.assertEqual(ev.restore_bundle_v1(fresh, kept, folders)["already_there"], [item["path"] for item in kept["items"]])
        summary = ev.summary_v1(fresh)
        self.assertEqual((summary["bundles"], summary["incomplete_bundles"], summary["unavailable"]), (1, [], ["P4-1 first plan, owner file"]))

    def test_damage_is_found_and_never_spreads(self):
        bundle = self.collect()
        moved = self.root / "evidence.zip"
        ev.export_bundle_v1(self.vault, bundle, moved)
        # A changed byte in the moved file: nothing enters the other vault.
        damaged = self.root / "damaged.zip"
        with zipfile.ZipFile(moved) as source, zipfile.ZipFile(damaged, "w") as out:
            for name in source.namelist():
                data = source.read(name)
                out.writestr(name, data[:-1] + bytes([data[-1] ^ 1]) if name.startswith("objects/") and not out.namelist()[1:] else data)
        other = self.root / "other"
        with self.assertRaises(ev.EvidenceError) as caught:
            ev.import_bundle_v1(other, damaged)
        self.assertEqual(caught.exception.code, "bundle_damaged")
        self.assertFalse((other / "objects").exists() and any((other / "objects").iterdir()))
        with self.assertRaises(ev.EvidenceError):
            ev.import_bundle_v1(other, self.root / "evidence-that-is-not-there.zip")
        # A changed object in the vault: the check names it, a restore leaves it out, an export is refused.
        item = next(item for item in bundle["items"] if item["kind"] == "fixed-rule-trial-v1")
        target = self.vault / "objects" / item["sha256"]
        target.write_bytes(target.read_bytes().replace(b"momentum", b"momentun"))
        self.assertEqual(ev.verify_v1(self.vault, bundle)["damaged"], [item["path"]])
        with self.assertRaises(ev.EvidenceError):
            ev.export_bundle_v1(self.vault, bundle, self.root / "again.zip")
        folders = {label: self.root / "restored" / label for label in self.folders}
        done = ev.restore_bundle_v1(self.vault, bundle, folders)
        self.assertEqual(done["damaged"], [item["path"]])
        self.assertFalse((folders["campaigns"] / "trial.json").exists())
        # Collecting the sound file again does not write over the damaged object: a person has to look.
        again = self.collect()
        self.assertIn({"path": item["path"], "reason": "vault_object_damaged"}, again["left_out"])
        # A missing object is named.
        (self.vault / "objects" / bundle["items"][0]["sha256"]).unlink()
        self.assertIn(bundle["items"][0]["path"], ev.verify_v1(self.vault, bundle)["missing"])
        # A damaged bundle file is listed as damaged, not skipped.
        path = next((self.vault / "bundles").iterdir())
        path.write_text(path.read_text().replace("RESEARCH_ONLY", "PROMOTABLE"), encoding="utf-8")
        self.assertIn(path.stem, ev.summary_v1(self.vault)["damaged_bundles"])

    def test_a_restore_never_replaces_and_never_leaves_its_folders(self):
        bundle = self.collect()
        folders = {label: self.root / "restored" / label for label in self.folders}
        (folders["campaigns"]).mkdir(parents=True)
        (folders["campaigns"] / "trial.json").write_text("newer work", encoding="utf-8")
        done = ev.restore_bundle_v1(self.vault, bundle, folders)
        self.assertEqual(done["kept_other_content"], ["campaigns/trial.json"])
        self.assertEqual((folders["campaigns"] / "trial.json").read_text(encoding="utf-8"), "newer work")
        for path in ("campaigns/../../outside.json", "campaigns/\\Users\\me\\Startup\\x.cmd", "campaigns/C:x.json", "/etc/x.json", "campaigns/.hidden.json"):
            self.assertFalse(ev.safe_path_v1(path), path)
            escaping = {**bundle, "items": [{**bundle["items"][0], "path": path}]}
            with self.assertRaises(ev.EvidenceError):  # the whole bundle is refused, not only the item
                ev.restore_bundle_v1(self.vault, escaping, folders)
        self.assertFalse((self.root / "outside.json").exists())
        # A link inside a working folder is never written through.
        (self.root / "elsewhere").mkdir()
        (folders["campaigns"] / "sub").symlink_to(self.root / "elsewhere", target_is_directory=True)
        trial = next(one for one in bundle["items"] if one["path"] == "campaigns/trial.json")
        through = {**bundle, "items": [{**trial, "path": "campaigns/sub/trial.json"}]}
        self.assertEqual(ev.restore_bundle_v1(self.vault, through, folders)["no_folder"], ["campaigns/sub/trial.json"])
        self.assertEqual(list((self.root / "elsewhere").iterdir()), [])

    def test_an_interrupted_write_leaves_the_old_file_and_no_half_one(self):
        bundle = self.collect()
        folders = {label: self.root / "restored" / label for label in self.folders}
        with patch.object(ev.os, "link", side_effect=OSError("the machine stopped")), self.assertRaises(OSError):
            ev.restore_bundle_v1(self.vault, bundle, folders)
        leftovers = [path for path in (self.root / "restored").rglob("*") if path.is_file()]
        self.assertEqual(leftovers, [])
        self.assertEqual(len(ev.restore_bundle_v1(self.vault, bundle, folders)["written"]), 8)

    def test_retention_keeps_every_object_until_a_newer_bundle_holds_it(self):
        first = self.collect()
        (self.folders["campaigns"] / "trial.json").unlink()
        second = ev.collect_v1(self.vault, self.folders, now=datetime(2026, 12, 28, tzinfo=UTC))
        self.assertEqual(ev.spare_bundles_v1(self.vault, keep=1), [])  # the first holds a file the newest lacks, and names unavailable evidence
        third = ev.collect_v1(self.vault, self.folders, now=datetime(2026, 12, 29, tzinfo=UTC))
        self.assertEqual(ev.spare_bundles_v1(self.vault, keep=1), [second["bundle_hash"]])
        self.assertTrue(ev.verify_v1(self.vault, first)["complete"])  # the vault itself deletes nothing
        self.assertEqual(len(ev.items_of_v1(ev.bundles_v1(self.vault))), 8)
        self.assertEqual(third["retention"]["rejected_settings"], ev.RETENTION_V1["rejected_settings"])


    def test_a_hand_made_bundle_is_refused_whole(self):
        bundle = self.collect()
        moved = self.root / "evidence.zip"
        ev.export_bundle_v1(self.vault, bundle, moved)
        with self.assertRaises(ev.EvidenceError) as caught:  # an export never replaces a file
            ev.export_bundle_v1(self.vault, bundle, moved)
        self.assertEqual(caught.exception.code, "target_exists")

        def forged(change, extra=None):
            with zipfile.ZipFile(moved) as source:
                body = json.loads(source.read("bundle.json"))
                members = {name: source.read(name) for name in source.namelist() if name != "bundle.json"}
            body.pop("bundle_hash")
            change(body)
            members.update(extra or {})
            body["bundle_hash"] = ev._compact(body)
            path = self.root / f"forged-{len(list(self.root.glob('forged-*')))}.zip"
            with zipfile.ZipFile(path, "w") as out:
                out.writestr("bundle.json", json.dumps(body))
                for name, data in members.items():
                    out.writestr(name, data)
            return path

        prices = b"at,price\n2024-01-01,42000\n"
        price_item = {"path": "auto-search/prices/BTCUSDT.csv", "sha256": sha256(prices).hexdigest(), "bytes": len(prices), "kind": "auto-search-v1",
                      "experiment": None, "provenance": "ORIGINAL"}
        trial = next(index for index, item in enumerate(bundle["items"]) if item["kind"] == "fixed-rule-trial-v1")
        changes = {
            "provider file": (lambda body: body["items"].append(price_item), {f"objects/{price_item['sha256']}": prices}),
            "made_at a number": (lambda body: body.update(made_at=5), None),
            "made_at in the future": (lambda body: body.update(made_at="9999-01-01T00:00:00+00:00"), None),
            "item without kind": (lambda body: body["items"][0].pop("kind"), None),
            "windows path": (lambda body: body["items"][0].update(path="campaigns\\..\\x.json"), None),
            "kind of another content": (lambda body: body["items"][trial].update(kind="auto-search-v1"), None),
            "invented prices named original": (lambda body: next(item for item in body["items"] if item["provenance"] == "SYNTHETIC_TEST").update(
                provenance="ORIGINAL"), None),
            "wrong experiment": (lambda body: body["items"][trial].update(experiment="x" * 64), None),
        }
        other = self.root / "other"
        for name, (change, extra) in changes.items():
            with self.subTest(name), self.assertRaises(ev.EvidenceError):
                ev.import_bundle_v1(other, forged(change, extra))
        self.assertFalse((other / "objects").exists() and any((other / "objects").iterdir()))
        # A member larger than its bundle says is refused before it is read.
        with zipfile.ZipFile(moved) as source:
            name = next(one for one in source.namelist() if one.startswith("objects/"))
        with self.assertRaises(ev.EvidenceError):
            ev.import_bundle_v1(other, forged(lambda body: None, {name: b"x" * 10_000_000}))
        # A damaged copy of the same bundle is made whole again by importing it; a sound one is left alone.
        self.assertTrue(ev.import_bundle_v1(other, moved)["bundle_added"])
        kept = other / "bundles" / f"{bundle['bundle_hash']}.json"
        kept.write_text("{", encoding="utf-8")
        self.assertTrue(ev.import_bundle_v1(other, moved)["bundle_repaired"])
        self.assertEqual(ev.bundles_v1(other)[0]["bundle_hash"], bundle["bundle_hash"])
        self.assertNotIn("bundle_repaired", ev.import_bundle_v1(other, moved))

    def test_odd_files_are_named_never_followed_and_never_stop_a_collection(self):
        campaigns = self.folders["campaigns"]
        (campaigns / "settings-link.json").symlink_to(self.root / "settings.json")
        (self.root / "settings.json").write_text('{"password": "secret"}', encoding="utf-8")  # pragma: allowlist secret
        body = {"schema": "investment-trial-report-v1", "trial": "j" * 64, "ratio": 0.5}
        (campaigns / "with-a-float.json").write_text(json.dumps({**body, "content_hash": "0" * 64}), encoding="utf-8")
        (campaigns / "deep.json").write_text("[" * 100_000 + "]" * 100_000, encoding="utf-8")
        (campaigns / "odd name.json").write_text(json.dumps(checked({"schema": "fixed-rule-trial-v1", "trial_hash": "k" * 64})), encoding="utf-8")
        with closing(sqlite3.connect(campaigns / "invented.sqlite")) as db, db:
            for table in ("plan (plan_hash TEXT, document TEXT)", "tried (key TEXT)", "round (number INTEGER)", "state (id INTEGER)"):
                db.execute(f"CREATE TABLE {table}")
            db.execute("""INSERT INTO plan VALUES ('e6c8e85427839c74c6905f0c5f3997f1aadf989f2fecef0fbb71d8147c475a46', '{"synthetic": true}')""")  # pragma: allowlist secret
        bundle = ev.collect_v1(self.vault, self.folders, now=NOW, unavailable=ev.KNOWN_UNAVAILABLE_V1)
        reasons = {one["path"]: one["reason"] for one in bundle["left_out"]}
        self.assertEqual((reasons["campaigns/settings-link.json"], reasons["campaigns/with-a-float.json"], reasons["campaigns/deep.json"],
                          reasons["campaigns/odd name.json"]), ("link", "report_unreadable", "not_a_report", "name_not_portable"))
        invented = next(item for item in bundle["items"] if item["path"] == "campaigns/invented.sqlite")
        self.assertEqual(invented["provenance"], "SYNTHETIC_TEST")
        # A store on invented prices that happens to carry the identity of missing evidence does not stand in for it.
        self.assertIn("Report of the first investment trial (P2-5)", [one["name"] for one in bundle["unavailable"]])
        stored = b"".join(path.read_bytes() for path in (self.vault / "objects").iterdir())
        self.assertNotIn(b"secret", stored)

    def test_the_command_line_moves_and_restores_a_bundle(self):
        import io
        import runpy
        from contextlib import redirect_stdout

        main = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "research_evidence.py"))["main"]

        def said(*command):
            with redirect_stdout(io.StringIO()) as out:
                code = main(list(command))
            return code, json.loads(out.getvalue())

        folders = [part for label, path in self.folders.items() for part in ("--folder", label, str(path))]
        code, collected = said("collect", "--vault", str(self.vault), *folders, "--known-unavailable")
        self.assertEqual((code, collected["files"], len(collected["unavailable"])), (0, 8, len(ev.KNOWN_UNAVAILABLE_V1)))
        self.assertEqual(said("verify", "--vault", str(self.vault))[0], 0)
        said("export", "--vault", str(self.vault), "--to", str(self.root / "moved.zip"))
        other = self.root / "other-vault"
        self.assertEqual(said("import", "--vault", str(other), "--from", str(self.root / "moved.zip"))[1]["objects_added"], 8)
        restored = [part for label in self.folders for part in ("--folder", label, str(self.root / "back" / label))]
        self.assertEqual(len(said("restore", "--vault", str(other), *restored)[1]["written"]), 8)
        code, status = said("status", "--vault", str(other), "--registry", str(self.root / "back" / "campaigns" / "research-registry.sqlite"))
        self.assertEqual((status["vault"]["bundles"], status["registry"]["uses"], status["registry"]["conflicts"]), (1, 1, 0))
        lines = {line["path"]: line for line in said("catalogue", "--vault", str(other))[1]["experiments"]}
        self.assertEqual(lines["campaigns/trial.json"]["data"], "RECORDED")
        self.assertEqual((lines["auto-search/auto-search.json"]["statistically_calibrated"], lines["campaigns/calibration.json"]["provenance"]),
                         (False, "SYNTHETIC_TEST"))
        self.assertEqual({line["state"] for line in lines.values()}, {"SOUND"})
        next(iter((other / "objects").iterdir())).write_bytes(b"changed")
        self.assertIn("DAMAGED", {line["state"] for line in ev.catalogue_v1(other)})
        self.assertEqual(said("verify", "--vault", str(other))[0], 1)
        with self.assertRaisesRegex(SystemExit, "not_a_bundle"):
            main(["import", "--vault", str(other), "--from", str(self.root / "work" / "campaigns" / "trial.json")])


if __name__ == "__main__":
    unittest.main()
