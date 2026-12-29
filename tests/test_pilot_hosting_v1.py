"""The hosted daily job of the pilot, on invented files. Every run starts with an empty folder, as a new container does."""
import io
import json
import pickle
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from tests.test_forward_tracking_v1 import TERMS, Archive
from trade_platform import binance_vision_um_history_v1 as bv
from trade_platform import pilot_hosting_v1 as host
from trade_platform import prospective_pilot_v1 as pp
from trade_platform.api import build_app
from trade_platform.binance_vision_um_history_v1 import BinanceHistoryError
from trade_platform.config import PlatformConfig
from trade_platform.security import OperatorAuthenticator

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "pilot-test-token"  # pragma: allowlist secret
#: A run of the job in a process of its own that dies where ``sys.argv[3]`` says, without any clean-up.
KILLED = """
import os, pickle, signal, sys, tempfile
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from tests.test_forward_tracking_v1 import TERMS, Archive
from trade_platform import binance_vision_um_history_v1 as bv, pilot_hosting_v1 as host
bv.TERMS_V1["sha256"] = sha256(TERMS).hexdigest()
store = host.DirectorySnapshotStoreV1(Path(sys.argv[1]))
archive, asked = Archive(), [0]
archive.made = pickle.loads(Path(sys.argv[4]).read_bytes())  # the bytes this publisher gave before
def die(): os.kill(os.getpid(), signal.SIGKILL)
def fetch(url):
    asked[0] += 1
    if sys.argv[3] == "while_downloading" and asked[0] > 40: die()
    return archive.fetch(url)
if sys.argv[3] == "before_the_commit": store.create = lambda *_: die()
print(host.run_pilot_job_v1(store, Path(tempfile.mkdtemp()), datetime.fromisoformat(sys.argv[2]), fetch=fetch), asked)
"""


def morning(day):
    return datetime(day.year, day.month, day.day, 9, tzinfo=UTC)


class HostedPilotTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.archive = Path(folder.name), Archive()
        self.store = host.DirectorySnapshotStoreV1(self.folder / "bucket")
        (self.folder / "bucket").mkdir()
        terms = patch.dict(bv.TERMS_V1, {"sha256": sha256(TERMS).hexdigest()})
        terms.start()
        self.addCleanup(terms.stop)

    def run_job(self, day, store=None, fetch=None):
        with tempfile.TemporaryDirectory() as work:
            return host.run_pilot_job_v1(store or self.store, Path(work), morning(day), fetch=fetch or self.archive.fetch)

    def read(self, name):
        return json.loads(host.latest_v1(self.store).members[name])

    def figures(self):
        report = self.read(pp.PILOT_REPORT_V1)
        return {key: value for key, value in report.items() if key not in ("made_at", "content_hash")}

    def test_state_lives_in_the_snapshots_and_a_new_container_continues_it(self):
        for day in (date(2027, 2, 2), date(2027, 2, 3)):
            self.assertEqual(self.run_job(day)["state"], "COMMITTED")
        stepped, uses = self.figures(), self.read("registry.json")["tables"]["use"]
        (self.folder / "other").mkdir()
        other = host.DirectorySnapshotStoreV1(self.folder / "other")
        self.run_job(date(2027, 2, 3), store=other)
        at_once = json.loads(host.latest_v1(other).members[pp.PILOT_REPORT_V1])
        self.assertEqual(stepped, {key: value for key, value in at_once.items() if key not in ("made_at", "content_hash")})
        self.assertEqual(stepped["data_through"], "2027-02-02")
        # No price file is kept: only its path and hash.
        snapshot = host.latest_v1(self.store)
        self.assertEqual(set(snapshot.members), {"forward-tracking.json", pp.PILOT_REPORT_V1, pp.OBSERVATIONS_V1, "registry.json"})
        self.assertEqual(len(snapshot.manifest["price_files"]), 33 * 3 * 2 + 3)  # 33 days of two families and one month of funding, three markets
        self.assertEqual(host.verify_chain_v1(self.store), 2)
        # A repeat changes no observation and records no use twice.
        seen = self.read(pp.OBSERVATIONS_V1)["days"]
        self.assertEqual(self.run_job(date(2027, 2, 3))["new_files"], 0)
        self.assertEqual(self.read(pp.OBSERVATIONS_V1)["days"], seen)
        self.assertEqual(len(self.read("registry.json")["tables"]["use"]), len(uses))

    def test_days_seen_in_time_are_told_from_days_fetched_later(self):
        self.run_job(date(2027, 1, 5))  # the first run: the 1st to the 3rd are old already
        self.run_job(date(2027, 1, 6))
        self.run_job(date(2027, 1, 10))  # three days were missed
        kinds = pp.observation_kinds_v1(self.read(pp.OBSERVATIONS_V1)["days"])
        self.assertEqual(kinds["contemporaneous"], ["2027-01-04", "2027-01-05", "2027-01-09"])
        self.assertEqual(kinds["recovered"], ["2027-01-01", "2027-01-02", "2027-01-03", "2027-01-06", "2027-01-07", "2027-01-08"])

    def test_a_run_that_is_killed_leaves_nothing_and_the_next_one_does_the_work(self):
        self.run_job(date(2027, 2, 2))
        published = self.folder / "published.pickle"
        published.write_bytes(pickle.dumps(self.archive.made))
        for where in ("while_downloading", "before_the_commit"):
            done = subprocess.run([sys.executable, "-c", KILLED, str(self.store.directory), morning(date(2027, 2, 3)).isoformat(), where, str(published)],
                                  check=False, cwd=ROOT, env={"PYTHONPATH": f"{ROOT / 'src'}:{ROOT}", "PATH": "/usr/bin:/bin"}, capture_output=True, text=True)
            self.assertEqual(done.returncode, -9, (where, done.stdout, done.stderr))
            self.assertEqual(host.verify_chain_v1(self.store), 1, where)
        self.assertEqual(self.run_job(date(2027, 2, 3))["state"], "COMMITTED")
        self.assertEqual((host.verify_chain_v1(self.store), self.figures()["data_through"]), (2, "2027-02-02"))

    def test_of_two_runs_at_once_only_one_commits(self):
        self.run_job(date(2027, 2, 2))

        def overtaken(url):
            if not overtaken.done:
                overtaken.done = True
                self.assertEqual(self.run_job(date(2027, 2, 3))["state"], "COMMITTED")
            return self.archive.fetch(url)

        overtaken.done = False
        self.assertEqual(self.run_job(date(2027, 2, 3), fetch=overtaken)["state"], "SUPERSEDED")
        self.assertEqual(host.verify_chain_v1(self.store), 2)
        self.assertEqual(sorted(path.name for path in self.store.directory.iterdir()), ["snapshot-000001.zip", "snapshot-000002.zip"])

    def test_a_failed_step_is_committed_with_its_reason_and_recovers(self):
        self.run_job(date(2027, 2, 2))
        before = self.figures()

        def down(url):
            raise BinanceHistoryError("archive_did_not_answer")

        outcome = self.run_job(date(2027, 2, 3), fetch=down)
        self.assertEqual((outcome["state"], outcome["problem"]), ("BLOCKED", "archive_did_not_answer"))
        self.assertEqual((self.figures()["problem"], self.figures()["days"]), ("archive_did_not_answer", before["days"]))
        self.assertEqual(self.run_job(date(2027, 2, 4))["state"], "COMMITTED")
        self.assertIsNone(self.figures()["problem"])

    def test_a_price_file_that_the_publisher_changed_stops_the_run(self):
        self.run_job(date(2027, 2, 2))
        before, uses = self.figures(), self.read("registry.json")["tables"]["use"]
        self.archive.lift, self.archive.made = 500, {}
        outcome = self.run_job(date(2027, 2, 3))
        self.assertEqual((outcome["state"], outcome["problem"]), ("BLOCKED", "published_file_changed"))
        self.assertEqual(self.figures()["days"], before["days"])
        self.assertEqual(self.read("registry.json")["tables"]["use"], uses)

    def test_damaged_or_missing_snapshots_are_refused_and_nothing_is_written(self):
        self.run_job(date(2027, 2, 2))
        self.run_job(date(2027, 2, 3))
        second = self.store.directory / "snapshot-000002.zip"
        second.write_bytes(second.read_bytes()[:-20])
        with self.assertRaisesRegex(host.PilotHostingError, "snapshot_damaged"):
            self.run_job(date(2027, 2, 4))
        (self.store.directory / "snapshot-000001.zip").unlink()
        with self.assertRaisesRegex(host.PilotHostingError, "snapshot_missing"):
            self.run_job(date(2027, 2, 4))
        self.assertEqual([path.name for path in self.store.directory.iterdir()], ["snapshot-000002.zip"])

    def test_before_2027_nothing_is_downloaded(self):
        asked = []
        outcome = self.run_job(date(2026, 12, 30), fetch=asked.append)
        self.assertEqual((outcome["state"], asked), ("COMMITTED", []))
        self.assertEqual(pp.pilot_status_v1(self.read(pp.PILOT_REPORT_V1), morning(date(2026, 12, 30))), "NOT_STARTED")

    def test_the_hosted_terminal_reads_it_behind_the_login_and_says_when_it_is_old(self):
        self.run_job(date(2027, 2, 3))
        app = build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(TOKEN), pilot_snapshot_root=self.store.directory)
        client = TestClient(app)
        self.assertEqual(client.get("/forward-tracking").status_code, 401)
        body = client.get("/forward-tracking", headers={"Authorization": f"Bearer {TOKEN}"}).json()
        self.assertEqual((body["connected"], body["hosted"]["sequence"], body["hosted"]["problem"]), (True, 1, None))
        self.assertEqual(body["pilot"]["report"]["data_through"], "2027-02-02")
        self.assertEqual(len(body["pilot"]["observations"]["recovered"]), 32)
        _, fresh = host.publication_v1(self.store, self.folder / "cache", morning(date(2027, 2, 3)) + timedelta(hours=24))
        self.assertFalse(fresh["stale"])
        _, old = host.publication_v1(self.store, self.folder / "cache", morning(date(2027, 2, 5)))
        self.assertTrue(old["stale"])

    def test_the_bucket_is_only_read_and_created_into(self):
        objects, methods = {}, []

        def opener(request, timeout):
            url = request.full_url
            if "metadata.google.internal" in url:
                return io.BytesIO(b'{"access_token":"t"}')
            methods.append(request.get_method())
            if request.data is not None:
                name = url.split("&name=")[1]
                self.assertIn("ifGenerationMatch=0", url)
                if name in objects:
                    raise urllib.error.HTTPError(url, 412, "exists", None, None)
                objects[name] = request.data
                return io.BytesIO(b"{}")
            if "?prefix=" in url:
                return io.BytesIO(json.dumps({"items": [{"name": name} for name in objects]}).encode())
            return io.BytesIO(objects[url.split("/o/")[1].split("?")[0]])

        store = host.GcsSnapshotStoreV1("bucket", opener=opener)
        self.assertEqual(self.run_job(date(2027, 1, 3), store=store)["state"], "COMMITTED")
        self.assertEqual(self.run_job(date(2027, 1, 4), store=store)["sequence"], 2)
        self.assertFalse(store.create("snapshot-000002.zip", b"other"))
        self.assertEqual((host.verify_chain_v1(store), set(methods)), (2, {"GET", "POST"}))


if __name__ == "__main__":
    unittest.main()
