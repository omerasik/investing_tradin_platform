"""The view of research results, on reports that the engines themselves wrote from invented data (``fixtures/research_results``)."""
import io
import json
import tempfile
import unittest
import zipfile
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.config import PlatformConfig
from trade_platform.research_evidence_v1 import bundles_v1, export_bundle_v1
from trade_platform.research_results_v1 import CLASSES_V1, ResultsError, ResultsStoreV1
from trade_platform.security import OperatorAuthenticator

NOW = datetime(2026, 12, 1, tzinfo=UTC)
FIXTURES = Path(__file__).parent / "fixtures" / "research_results"
NAMES = sorted(path.name for path in FIXTURES.glob("*.json"))


def fixture(name):
    return (FIXTURES / name).read_bytes()


def calibration():
    schema = "auto-search-calibration-result-v1"
    rows = [{"schema": schema, "protocol_hash": "a" * 64},
            *({"schema": schema, "stage": "full", "kind": "null", "index": n, "judged_p": p} for n, p in enumerate((0.01, 0.4, 0.6)))]
    return "".join(json.dumps(row) + "\n" for row in rows).encode()


def zipped(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class ResultsStoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.store = ResultsStoreV1(self.folder / "vault")

    def everything(self):
        files = {name: fixture(name) for name in NAMES}
        return self.store.import_upload("archive.zip", zipped({**files, "calibration.jsonl": calibration(), "notes.txt": b"x"}), now=NOW)

    def test_every_report_kind_opens_with_the_same_shape(self):
        done = self.everything()
        self.assertEqual(done["kept"], len(NAMES) + 1)
        self.assertEqual(done["left_out"], [{"name": "notes.txt", "reason": "not_a_report_file"}])
        listed = self.store.listing()
        self.assertEqual(listed["problems"], [])
        self.assertEqual({row["kind"] for row in listed["results"]}, {name[:-5] for name in NAMES} | {"auto-search-calibration-result-v1"})
        for row in listed["results"]:
            with self.subTest(kind=row["kind"]):
                view = self.store.get(row["id"])
                json.dumps(view, allow_nan=False)
                self.assertTrue(view["limitations"])
                self.assertTrue(set(view["classes"]) <= set(CLASSES_V1) - {"INDEPENDENTLY_VALIDATED"})
                for item in view["strategies"]:
                    self.assertTrue(item["name"])

    def test_classes_and_missing_values_are_not_made_up(self):
        self.everything()
        views = {row["kind"]: self.store.get(row["id"]) for row in self.store.listing()["results"]}
        investment = views["investment-trial-report-v1"]
        self.assertEqual(investment["classes"], ["HISTORICAL_REAL", "EXPLORATORY", "REJECTED"])
        main = investment["strategies"][0]
        self.assertTrue(main["curve"] and main["monthly"] and main["benchmarks"])
        self.assertIsNotNone(main["metrics"]["max_drawdown"])
        self.assertIsNone(main["metrics"]["win_rate"])
        self.assertIn("win_rate", investment["missing"])
        self.assertTrue(investment["details"]["decisions"])
        rejected = views["fixed-rule-trial-v1"]["strategies"][0]
        self.assertEqual((rejected["verdict"], rejected["curve"], rejected["trades"]), ("REJECTED", [], None))
        self.assertIn("individual_trades", views["fixed-rule-trial-v1"]["missing"])
        self.assertIn("UNCALIBRATED", views["auto-search-v1"]["classes"])
        self.assertEqual({item["verdict"] for item in views["auto-search-v1"]["strategies"]}, {"NOT_VALIDATED"})
        self.assertIn("FORWARD_TRACKED", views["forward-tracking-v1"]["classes"])
        self.assertEqual(views["auto-search-calibration-result-v1"]["details"]["counts"], [{"stage": "full", "market": "null", "found": 1, "of": 3}])

    def test_records_survive_a_restart_and_a_second_import_adds_nothing(self):
        self.everything()
        before = self.store.listing()["results"]
        self.assertEqual(self.everything()["kept"], 0)
        self.assertEqual(ResultsStoreV1(self.folder / "vault").listing()["results"], before)

    def test_an_exported_bundle_is_imported(self):
        self.everything()
        bundle = bundles_v1(self.folder / "vault")[0]
        export_bundle_v1(self.folder / "vault", bundle, self.folder / "out.zip")
        other = ResultsStoreV1(self.folder / "other")
        other.import_upload("out.zip", (self.folder / "out.zip").read_bytes(), now=NOW)
        self.assertEqual(len(other.listing()["results"]), len(bundle["items"]))

    def test_corrupt_and_unsupported_files_fail_with_a_reason(self):
        altered = fixture("fixed-rule-trial-v1.json").replace(b'"REJECTED"', b'"CANDIDATE"', 1)
        for name, data, code in (("a.json", altered, "report_hash_is_wrong"), ("a.json", b"{", "not_a_report"), ("a.json", b"", "file_is_empty"),
                                 ("a.json", b'{"schema": "other", "content_hash": "0"}', "unknown_kind"), ("a.csv", b"1,2", "file_type_not_supported"),
                                 ("a.zip", b"not a zip", "file_type_not_supported"), ("a.zip", zipped({"prices/a.csv": b"1"}), "no_supported_report")):
            with self.subTest(code=code):
                with self.assertRaises(ResultsError) as caught:
                    self.store.import_upload(name, data, now=NOW)
                self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.store.listing()["results"], [])

    def test_a_damaged_archive_is_refused_whatever_member_is_damaged(self):
        for name in ("bundle.json", "a.json"):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(name, b'{"a": 1}' * 50)
            damaged = bytearray(buffer.getvalue())
            damaged[30 + len(name) + 2] ^= 0xFF
            with self.subTest(name), self.assertRaises(ResultsError) as refused:
                ResultsStoreV1(self.folder / "vault").import_upload("x.zip", bytes(damaged), now=NOW)
            self.assertEqual(refused.exception.code, "archive_damaged")

    def test_names_inside_an_archive_write_nowhere(self):
        done = self.store.import_upload("a.zip", zipped({"../../escape.json": fixture("fixed-rule-trial-v1.json")}), now=NOW)
        self.assertEqual(done["kept"], 1)
        self.assertFalse((self.folder.parent / "escape.json").exists())

    def test_a_damaged_object_is_named_and_not_shown(self):
        self.store.import_upload("a.json", fixture("fixed-rule-trial-v1.json"), now=NOW)
        target = next((self.folder / "vault" / "objects").iterdir())
        target.write_bytes(b"{}")
        listed = self.store.listing()
        self.assertEqual(listed["results"], [])
        self.assertEqual(listed["problems"][0]["reason"], "object_damaged")


class ResultsRouteTests(unittest.TestCase):
    TOKEN = "results-test-operator-token-0123456789"  # pragma: allowlist secret

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        app = build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(self.TOKEN), evidence_vault=Path(folder.name) / "vault")
        self.client = TestClient(app)
        self.headers = {"Authorization": f"Bearer {self.TOKEN}"}

    def test_import_list_and_open(self):
        data = fixture("alpha-discovery-v1.json")
        self.assertEqual(self.client.post("/research-results/import?name=a.json", content=data).status_code, 401)
        added = self.client.post("/research-results/import?name=a.json", content=data, headers=self.headers)
        self.assertEqual((added.status_code, added.json()["kept"]), (200, 1))
        listed = self.client.get("/research-results", headers=self.headers).json()
        self.assertEqual(listed["results"][0]["id"], sha256(data).hexdigest())
        self.assertEqual(self.client.get(f"/research-results/{listed['results'][0]['id']}", headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get("/research-results/none", headers=self.headers).status_code, 404)
        bad = self.client.post("/research-results/import?name=a.json", content=b"{", headers=self.headers)
        self.assertEqual((bad.status_code, bad.json()["detail"]["code"]), (422, "not_a_report"))

    def test_a_backtest_request_is_bounded_and_must_be_an_object(self):
        headers = {"Authorization": f"Bearer {self.TOKEN}", "Content-Type": "application/json"}
        send = lambda body: self.client.post("/historical-backtest", content=body, headers=headers).status_code
        self.assertEqual(send(b'{"markets": "' + b"x" * 70_000 + b'"}'), 413)
        self.assertEqual(send(b"[1]"), 422)
        self.assertEqual(send(b"{"), 422)

    def test_the_backtest_says_that_no_history_is_connected(self):
        offer = self.client.get("/historical-backtest", headers=self.headers).json()
        self.assertFalse(offer["connected"])
        self.assertTrue(offer["limitations"])
        self.assertEqual(self.client.post("/historical-backtest", json={}, headers=self.headers).status_code, 503)


if __name__ == "__main__":
    unittest.main()
